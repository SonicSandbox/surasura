"""surasura-cli's first real verbs (P0.3 03, P1.2): `status`, `list`, `known`, `known-sync`, `generate`, `junban`.

Each takes the parsed arguments and returns its result's fields, or raises `contract.CliError`. The rules every verb
follows are `contract.py`'s; what each verb answers and writes is 03-verbs.md's. The window's rules they share live in
Tk-free code both call (`app/run_args.py`, `analyzer.journey_check`, `anki_sync.may_sync`, `modules/junban/auto.py`).

Light by rule (02 §5): nothing here imports Tk, Qt, pandas or requests; the quick verbs (`status`, `list`, `known` on
a fresh cache) read no text, so fugashi and jieba stay out of them too. Every import is inside the verb that needs it.
"""
import csv
import datetime
import re
import importlib.util
import json
import os
import subprocess
import sys
import time

from app.cli import contract
from app.cli.contract import CliError

LANGUAGES = ("ja", "zh")
PRIORITY_CSV = "priority_learning_list.csv"
PROGRESSIVE_CSV = "progressive_learning_list.csv"


def _han():
    from app.unicode_ranges import HAN
    return re.compile(f"[{HAN}]")


_HAN = _han()


# --------------------------------------------------------------------------- #
# Shared
# --------------------------------------------------------------------------- #
def add_language(parser):
    parser.add_argument("--lang", choices=LANGUAGES, default=None,
                        help="ja or zh (default: the language Surasura is set to)")


def add_wait(parser):
    parser.add_argument("--wait", type=float, default=0.0, metavar="SECONDS",
                        help="wait up to this long for another program's lock (default: answer busy at once)")


def settings():
    """settings.json as the window reads it, strictly: unreadable -> `settings-unreadable`, exit 3 (a fallback to the
    defaults would be a silent lie, and a later save would write it back; a half-written file is a moment's state for
    every caller, so it is "try again later", 09-hato-layer v2 Q5)."""
    from app import settings_manager
    try:
        return settings_manager.load_settings(strict=True)
    except settings_manager.SettingsError as e:
        raise CliError("settings-unreadable",
                       "Surasura's settings (settings.json) can't be read. Open Surasura, or fix the file.",
                       detail=str(e)) from None


def language(args, loaded):
    lang = getattr(args, "lang", None) or loaded.get("target_language") or "ja"
    return lang if lang in LANGUAGES else "ja"


def require_set_up(lang):
    """`not-set-up` (exit 2) until Surasura has made this language's folders."""
    from app.path_utils import get_user_files_path
    if not os.path.isdir(get_user_files_path(lang)):
        raise CliError("not-set-up", "Surasura isn't set up for this language yet. Open Surasura once to set it up.",
                       language=lang)


def read_run_stamp_here():
    from app import analyzer
    return analyzer.read_run_stamp(_results_dir())


def _results_dir():
    from app.path_utils import get_user_file
    return get_user_file("results")


def _results_language():
    """The language results/ holds now (one at a time): `library_frequency.json`'s, written by every run. None when
    it can't tell."""
    try:
        with open(os.path.join(_results_dir(), "library_frequency.json"), encoding="utf-8") as f:
            return (json.load(f).get("settings") or {}).get("language")
    except (OSError, ValueError, AttributeError):
        return None


def _iso(seconds):
    return datetime.datetime.fromtimestamp(seconds).isoformat(timespec="seconds")


def _in_use(name):
    from app import locks
    return locks.in_use(name)


def _module_present(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ValueError):
        return False


# --------------------------------------------------------------------------- #
# status
# --------------------------------------------------------------------------- #
def status_args(parser):
    add_language(parser)
    parser.add_argument("--anki", action="store_true", help="also ask whether Anki is reachable (~1 s when it's closed)")
    parser.add_argument("--words", action="store_true",
                        help="Connect's preview: each episode's words it didn't make cards for, with why")


def status(args):
    """Writes nothing: a read-only journey check (`analyzer.journey_check`), every store `mode=ro`, no disk sync, no
    store helper, no lock taken (a look at the indexer's)."""
    from app import analyzer, anki_sync, library_store, run_args
    loaded = settings()
    lang = language(args, loaded)
    require_set_up(lang)
    argv = run_args.analyzer_args(loaded, lang, headless=True)
    last_run = analyzer._token_store_meta(lang, "last_run_signature")
    stamp = analyzer.read_run_stamp(_results_dir())
    last_generate = None
    if last_run and stamp == last_run:
        try:
            last_generate = _iso(os.path.getmtime(os.path.join(_results_dir(), analyzer.RUN_STAMP_FILE)))
        except OSError:
            pass
    sync_state = anki_sync.load_state(lang)
    anki = {"last_sync": sync_state.get("last_sync"), "backlog": anki_sync.count_backlog(lang)}
    if args.anki:
        from app import anki_connect
        anki["reachable"] = bool(anki_connect.probe(anki_connect.address(loaded)).get("ok"))
    out = {
        "language": lang,
        "journey_current": analyzer.journey_check(argv, lang),
        "last_generate": last_generate,
        "run_signature": last_run,
        "known_words": anki_sync.count_known(lang),
        "anki": anki,
        "junban": "present" if _module_present("modules.junban.reposition") else "absent",
        "backfill": "present" if _module_present("modules.junban.backfill") else "absent",
        "indexer": "busy" if _in_use("indexer") else "idle",
        "update_staged": bool(library_store.update_staged(looks=library_store.PROBE_LOOKS)),
        "logs": contract.log_folder(),          # cli.log, cli-events.jsonl, generate.log: where to look when one fails
    }
    # P2.5: Connect's record (read-only; no ledger → Up to date). `connect_enabled` alone (P4.1 row 4.1.1): `connect`
    # describes your set-up, shown with the automation off too
    if loaded.get("connect_enabled"):
        from app.connect import status as connect_status
        record = connect_status.read([lang], words=getattr(args, "words", False))
        out["connect"] = dict(connect_status.language_record(record, lang), running=record["running"])
    return out


# --------------------------------------------------------------------------- #
# list
# --------------------------------------------------------------------------- #
def list_args(parser):
    add_language(parser)
    add_wait(parser)
    parser.add_argument("--file", default=None, help="only this library file's words, in the file's own order")
    parser.add_argument("--order", choices=("leverage", "encounter"), default="leverage",
                        help="leverage (the list's order, default) or encounter (the journey's order)")
    parser.add_argument("--limit", type=_count, default=None, help="at most this many words")


def _count(text):
    import argparse
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("a count can't be negative")
    return value


def shown_kana(row):
    """The reading of a list row's shown spelling (`Orth`), beside its `reading` (the row's own, its identity): the
    Generate's `Kana` for a set phrase written otherwise than its row (いい感じ イイカンジ beside ヨイカンジ, the
    journey's), a spelling in kana alone as written (`plan_rules.kana_as_written`, as Connect's card reads it: もん モン
    beside 物's モノ), else the row's reading. Results from before the `Kana` column: a phrase spelled with kanji keeps
    its row's reading. No reading (Chinese): ""."""
    from app import plan_rules
    reading = row.get("Reading", "")
    if row.get("Kana"):
        return row["Kana"]
    orth = row.get("Orth") or row.get("Word", "")
    return (reading and plan_rules.kana_as_written(orth)) or plan_rules.word_reading(row.get("Word", ""), reading, orth)


def _kinds(lang):
    """word -> kind for the rows that aren't plain words: phrase (a set phrase's row), compound (a word made of
    words), one_kanji (Japanese, one character). The tables the run itself reads; Chinese keeps every word a word."""
    if lang != "ja":
        return lambda word: "word"
    phrases, compounds = set(), set()
    try:
        from app import phrases as _phrases
        loaded = _phrases.load()
        phrases = {entry.word for entry in loaded.entries} if loaded else set()
    except Exception:
        pass
    try:
        from app import reference_data
        compounds = {lemma or form for form, (lemma, *_rest) in reference_data.compound_joins().items()}
    except Exception:
        pass

    def kind(word):
        if word in phrases:
            return "phrase"
        if word in compounds:
            return "compound"
        if len(word) == 1 and _HAN.match(word):
            return "one_kanji"
        return "word"
    return kind


def _int(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


# Alpha 6 try #6: results/ hold a list with no run stamp — a Generate that stopped part-way (withdrawn, or killed). A
# moment's state, as `busy` is (exit 3: try later): the next Generate's stamp ends it. `list: unfinished` tells it from
# a lock held (Connect waits for a current list, never *Needs you*)
UNFINISHED = "The last Generate didn't finish, so its list may be cut short. Generate again."
# Anki busy with a collection operation — its AnkiWeb sync (often the one Surasura asked for just before), Check
# Database (`anki_connect.is_busy`, #370): a wait that clears by itself, never "failed" or "Anki stopped answering";
# `anki: busy` tells it from a review (Connect waits on "it's busy", never "while you review")
ANKI_BUSY = "Anki is busy (syncing, or another operation). Surasura {what} once it has finished."
# A setting of the language's (Connect names it once for the language: `need`)
JUNBAN_ONE_DECK = "The automatic reorder runs for one deck only: choose one in the 順 window."
BACKFILL_ONE_DECK = "Backfill runs for one deck only: choose one in the Backfill window."


def _finished():
    """CliError `busy` (`list: unfinished`) unless the list results/ hold was stamped by the Generate that wrote it.
    Called under the `results` lock."""
    if read_run_stamp_here() is None and os.path.exists(os.path.join(_results_dir(), PRIORITY_CSV)):
        raise CliError("busy", UNFINISHED, list="unfinished")


def _read_rows(path):
    from app.path_utils import list_reader
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return list(list_reader(f))
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        raise CliError("bad-data", "Surasura's list (results) can't be read. Generate again.", detail=str(e),
                       need="list-unreadable") from None


def list_words(args):
    """The list as the last Generate left it (results/), read under the `results` lock so a Generate never hands it
    over half-written. `--file <subtitle> --order encounter` reads the subtitle itself (P1.3): the list's words it
    holds, in the order first said, each with that line's start and end."""
    loaded = settings()
    lang = language(args, loaded)
    require_set_up(lang)
    if args.file is not None and args.order == "encounter" and str(args.file).lower().endswith(SUBTITLES):
        return _file_encounter(args, loaded, lang)
    with contract.take_lock("results", "reading the list", wait=args.wait):
        holds = _results_language()
        if holds and holds != lang:
            return {"language": lang, "words": [], "skipped": f"results hold {holds}"}
        _finished()
        if args.file is not None or args.order == "encounter":
            rows = _read_rows(os.path.join(_results_dir(), PROGRESSIVE_CSV))
        else:
            rows = _read_rows(os.path.join(_results_dir(), PRIORITY_CSV))
    out = {"language": lang}
    if args.file is not None:
        name = os.path.basename(args.file)
        rel = _library_rel(lang, args.file) if rows and "Source Path" in rows[0] else None
        rows = [row for row in rows if (row.get("Source Path") == rel if rel else row.get("Source File") == name)]
        out["file"] = name
    kind = _kinds(lang)
    words, seen = [], set()
    for row in rows:
        if args.limit is not None and len(words) >= args.limit:
            break
        key = (row.get("Word", ""), row.get("Reading", ""))
        if key in seen:                     # the journey meets a word once; a file's rows are its own
            continue
        seen.add(key)
        word = {"word": key[0], "orth": row.get("Orth") or key[0], "reading": key[1], "kana": shown_kana(row),
                "score": _int(row.get("Score")),
                "occurrences": _int(row.get("Occurrences", row.get("Occurrences (Global)"))),
                "kind": kind(key[0])}
        if args.file is not None:
            word["file_order"] = len(words) + 1
            word["file_occurrences"] = _int(row.get("Occurrences (File)"))
        words.append(word)
    out["words"] = words
    return out


SUBTITLES = (".srt", ".ass", ".ssa")


def _reading(loaded, lang):
    """The analyzer's globals as a run sets them, and (tokenizer, script) for reading this language's text as a
    Generate reads it."""
    from app import analyzer, zh_script
    analyzer.SANITIZE_JA = (lang == "ja")
    analyzer.SKIP_SINGLE_CHARS = bool(loaded.get("exclude_single", True))
    analyzer.LOGIC.update(loaded.get("logic") or {})
    script = zh_script.effective(lang, loaded.get("zh_script", "asis"))
    tokenizer = analyzer.ChineseTokenizer(script=script) if lang == "zh" else analyzer.JapaneseTokenizer()
    return tokenizer, script


def _sentence_length(loaded):
    """The learner's *Length* and *Never longer than* for example sentences (logic.context min_chars /
    preferred_max_chars / max_chars; fall-backs *Length*'s default, `settings_manager.sentence_length_default`, and
    150) as a book's pick reads them -> (min, preferred max, cap); a value that isn't a whole number ≥ 0 is its default,
    a max below the min the min, a cap of 0 none. Based on the approach in #372 by Mattias."""
    context = ((loaded or {}).get("logic") or {}).get("context") or {}

    def number(key, default):
        value = context.get(key, default)
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else default
    from app.settings_manager import sentence_length_default     # *Length*'s one default (E-LENGTH)
    low, high = sentence_length_default()
    low, high, cap = number("min_chars", low), number("preferred_max_chars", high), number("max_chars", 150)
    high = max(low, high)
    return low, high, max(high, cap) if cap else 0


def _phrase_set(loaded, lang):
    if lang != "ja" or not (loaded.get("logic") or {}).get("phrase_rows", True):
        return None
    from app import phrases
    return phrases.load()


def _library_rel(lang, path):
    """`path`'s Source Path (E-NAMES: its path from the library's data folder, as the run's rows name a file), or None
    for a path outside it (or a bare name): the caller then matches the file by its name."""
    from app.path_utils import get_data_path, library_path
    try:
        rel = library_path(os.path.abspath(path), os.path.abspath(get_data_path(lang)))
    except ValueError:
        return None
    return None if rel == os.pardir or rel.startswith(os.pardir + "/") else rel


def _the_librarys_file(lang, path):
    """Is `path` the library's one file of its name (so the journey's rows for that name are its own)?"""
    from app.path_utils import get_data_path
    name, found = os.path.basename(path), []
    for folder, _dirs, files in os.walk(get_data_path(lang)):
        if name in files:
            found.append(os.path.join(folder, name))
            if len(found) > 1:
                return False
    return len(found) == 1 and os.path.normcase(os.path.abspath(found[0])) == os.path.normcase(os.path.abspath(path))


def _file_encounter(args, loaded, lang):
    """One subtitle's list words in the order first said, read from the file itself by the cue reader (so a file is
    the path given, never a file name two shows share): each with `start` / `end` (seconds) of the line it is first
    said on, how often the file says it, and `new` — whether this file is where the journey first meets it (by its
    Source Path, E-NAMES; a list from before names files by name alone: null when the file isn't the library's one
    file of its name, or not in the library)."""
    from app import cues
    from app.connect import pick as picking
    if not os.path.isfile(args.file):
        raise CliError("bad-data", f"There's no subtitle at {args.file}.")
    with contract.take_lock("results", "reading the list", wait=args.wait):
        holds = _results_language()
        if holds and holds != lang:
            return {"language": lang, "file": os.path.abspath(args.file), "words": [], "skipped": f"results hold {holds}"}
        _finished()
        rows = _read_rows(os.path.join(_results_dir(), PRIORITY_CSV))
        journey = _read_rows(os.path.join(_results_dir(), PROGRESSIVE_CSV))
    listed = {}
    for row in rows:
        listed.setdefault((row.get("Word", ""), row.get("Reading", "")), row)
    # The journey names a file by its Source Path (E-NAMES); a list from before by its name only: then `new` is told
    # only for the library's one file of that name, this one
    name = os.path.basename(args.file)
    rel = _library_rel(lang, args.file) if journey and "Source Path" in journey[0] else None
    new = None
    if rel:
        new = {(row.get("Word", ""), row.get("Reading", "")) for row in journey if row.get("Source Path") == rel}
    elif _the_librarys_file(lang, args.file):
        new = {(row.get("Word", ""), row.get("Reading", "")) for row in journey if row.get("Source File") == name}
    tokenizer, script = _reading(loaded, lang)
    try:
        read = cues.read(args.file, lang)
    except (OSError, UnicodeDecodeError) as e:
        raise CliError("bad-data", f"The subtitle can't be read: {e}") from None
    found, _new_in = picking.occurrences(read, cues.tokens(read, lang, script, tokenizer), lang, lambda key: False,
                                         bool(loaded.get("exclude_single", True)), _phrase_set(loaded, lang))
    uses, first = {}, {}
    for o in found:
        if o.key in listed:
            uses[o.key] = uses.get(o.key, 0) + 1
            first.setdefault(o.key, o)
    kind = _kinds(lang)
    words = []
    met = {key: n for n, key in enumerate(first)}
    for key, o in sorted(first.items(), key=lambda item: (item[1].cue, met[item[0]])):
        if args.limit is not None and len(words) >= args.limit:
            break
        row, cue = listed[key], read[o.cue]
        words.append({"word": key[0], "orth": row.get("Orth") or key[0], "reading": key[1], "kana": shown_kana(row),
                      "score": _int(row.get("Score")), "occurrences": _int(row.get("Occurrences")),
                      "kind": kind(key[0]), "file_order": len(words) + 1, "file_occurrences": uses[key],
                      "start": cues.seconds(cue.start), "end": cues.seconds(cue.end),
                      "new": None if new is None else key in new})
    return {"language": lang, "file": os.path.abspath(args.file), "words": words}


# --------------------------------------------------------------------------- #
# known
# --------------------------------------------------------------------------- #
def known_args(parser):
    add_language(parser)


def _read_store(lang):
    """The token store's reads over a `mode=ro` connection (a reading verb opens every store so; its caller closes
    `conn`), or None: no store, or another schema's."""
    import pathlib
    import sqlite3
    from app import token_index
    path = token_index.store_path_for(lang)
    if not os.path.isfile(path):
        return None
    try:
        conn = sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True, timeout=5.0)
    except sqlite3.Error:
        return None
    try:
        if conn.execute("PRAGMA user_version").fetchone()[0] == token_index.SCHEMA_VERSION:
            reader = token_index.Store.__new__(token_index.Store)
            reader.conn, reader.language = conn, lang
            return reader
    except sqlite3.Error:
        pass
    conn.close()
    return None


def _cached_known(lang, script, missed=None):
    """The token store's known-words cache, read `mode=ro`, when it matches KnownWord.json as it is: (tuples, lemmas)
    or None. A store of another schema is read as not built (`token_index.open_reader`): an older one passes the start
    check, and its cache was read by that schema's rules. `missed` (a list): on a miss, the store's per-term cache (G8,
    `Store.known_terms`) is appended to it, so the caller tokenizes only the terms the last read didn't (REVIEW-LAG:
    Connect's look after a Generate read every ~14k known terms again, 6-9 s on a laptop, for a word or two)."""
    import sqlite3
    from app import token_index
    from app.path_utils import get_user_files_path
    signature = token_index.known_signature(os.path.join(get_user_files_path(lang), "KnownWord.json"), script)
    reader = _read_store(lang)
    if reader is None:
        return None
    try:
        suffix = reader.known_suffix()
        cached = reader.get_cached_known(signature, suffix)
        if cached is None and missed is not None:
            try:
                missed.append(reader.known_terms(script, suffix))
            except Exception:           # a blob it can't read: the whole file is read, as before
                pass
        return cached
    except sqlite3.Error:
        return None
    finally:
        reader.conn.close()


def _spellings(lang):
    """lemma|reading -> the commonest spelling, from the last run (`library_frequency.json`), when it was this
    language's."""
    if _results_language() not in (None, lang):
        return {}
    try:
        with open(os.path.join(_results_dir(), "library_frequency.json"), encoding="utf-8") as f:
            words = json.load(f).get("words") or {}
        return {key: entry[6] for key, entry in words.items() if isinstance(entry, list) and len(entry) > 6}
    except (OSError, ValueError, AttributeError):
        return {}


def known(args):
    """The known words: always the lemma as `word` (S9), the reading, and the commonest spelling when the list knows
    it. From the token store's cache when it matches KnownWord.json; else read now (`computed`: the tokenizer loads)."""
    from app import zh_script
    from app.path_utils import get_user_files_path
    loaded = settings()
    lang = language(args, loaded)
    require_set_up(lang)
    script = zh_script.effective(lang, loaded.get("zh_script", "asis"))
    cached, source = _cached_known(lang, script), "cache"
    if cached is None:
        source = "computed"
        from app import analyzer
        tokenizer = (analyzer.ChineseTokenizer(script=script) if lang == "zh" else analyzer.JapaneseTokenizer())
        analyzer.SANITIZE_JA = (lang == "ja")
        try:
            cached = analyzer.load_known_words(os.path.join(get_user_files_path(lang), "KnownWord.json"), tokenizer)
        except (ValueError, UnicodeDecodeError) as e:
            raise CliError("bad-data", "Your known words (KnownWord.json) can't be read; nothing was changed.",
                           detail=str(e)) from None
    tuples, _lemmas = cached
    spelled = _spellings(lang)
    from app.services import word_lists
    written = word_lists.library_spellings(lang, [word for word, _reading in tuples], _read_store)    # 信ずる: 信じる, as the list
    words = [{"word": word, "reading": reading, "orth": written.get(word) or spelled.get(f"{word}|{reading}", word)}
             for word, reading in sorted(tuples)]
    return {"language": lang, "words": words, "count": len(words), "source": source}


# --------------------------------------------------------------------------- #
# Connect's Anki session, for the verbs that read or write Anki (P2.3 row 2.3.5)
# --------------------------------------------------------------------------- #
def _session(loaded):
    """`app/connect/anki_session` while Connect is on (✅ Q4-1, Q4-4: the session's one sync before Connect reads what
    you studied or writes Anki; its switch and, 3.0, D29's automation — `settings_manager.connect_on`, P4.1 row
    4.1.1), else None — off, nothing of Connect's is imported and every request is as before; never under
    `SURASURA_NO_ANKI_SYNC` (the test suites, a developer's run)."""
    from app import settings_manager
    if not settings_manager.connect_on(loaded) or os.environ.get("SURASURA_NO_ANKI_SYNC"):
        return None
    from app.connect import anki_session
    return anki_session


def _sync_pending(loaded, due):
    """A writer verb left the rule's S3 sync pending (`due`, its wall time): kick Connect, whose run sends it before it
    exits (`connect` → `anki_session.settle`), so this verb never waits a minute for it."""
    if due is None:
        return
    try:
        from app.connect import kick
        kick.kick(loaded)
    except Exception:                   # Connect not started: the next Surasura program that looks sends it
        pass


# --------------------------------------------------------------------------- #
# known-sync
# --------------------------------------------------------------------------- #
def known_sync_args(parser):
    add_language(parser)
    add_wait(parser)
    parser.add_argument("--full", action="store_true", help="read every studied card again, not just the new ones")


ANKI_CLOSED = "Anki isn't open (or AnkiConnect isn't installed). Open Anki, then try again."


def known_sync(args):
    """New known words from Anki into KnownWord.json (append-only), and the decks' new cards into the backlog — the
    window's automatic sync, with its gates (`anki_sync.may_sync`), under the `known-words-<lang>` lock. Connect's
    preview on: its session's sync first, so the phone's reviews are in before what you studied is read (P2.3).
    `added` / `total` count the words Known from Anki marked too (`anki_sync.sync_all`); `known_from_anki.marked` says
    how many of `added` they were — never to be added to it again. `added` counts the entries written, a card's sentence
    one of them; `moved` = how far `total` moved, up or down: the number to say."""
    from app import anki_connect, anki_sync, torii
    loaded = settings()
    lang = language(args, loaded)
    require_set_up(lang)
    gate = anki_sync.may_sync(lang, loaded, throttle=not args.full)
    if gate is not None:
        why, words = gate
        if why in ("off", "throttled"):
            return {"language": lang, "added": 0, "moved": 0, "total": anki_sync.count_known(lang),
                    "backlog": anki_sync.count_backlog(lang), "last_sync": anki_sync.load_state(lang).get("last_sync"),
                    "skipped": words}
        raise CliError("needs-you", words, ask=words)
    decks = list((loaded.get("anki_sync_decks") or {}).get(lang) or [])
    fields = list((loaded.get("anki_sync_fields") or {}).get(lang) or [])
    url = anki_connect.address(loaded)
    session = _session(loaded)
    if session is not None:
        session.begin(url, loaded)      # S1, eagerly (Q4-1's fresh state): before the known-words lock is taken
    port = None
    # Torii here: started before the lock is taken, when Anki is closed. Never for Connect (`through`): it goes on to
    # write, so it waits for Anki as before
    if getattr(args, "through", True) and torii.find() is not None:
        port = torii.ready(anki_connect.probe(url), lang)
    with contract.take_lock(anki_sync.known_lock_name(lang), "surasura-cli known-sync", wait=args.wait):
        try:
            anki_sync._read_known_file(lang)
        except anki_sync._KnownFileError as e:
            raise CliError("bad-data", "Your known words (KnownWord.json) can't be read; nothing was changed.",
                           detail=str(e)) from None
        if port is None and not anki_connect.probe(url).get("ok"):
            raise CliError("anki-closed", ANKI_CLOSED)
        # the one sync order (`anki_sync.sync_all`): the studied words, the new cards, then Known from Anki (P2.4:
        # only with Connect on)
        with anki_connect.through(port):
            result, signal = anki_sync.sync_all(lang, url, decks, fields, loaded,
                                                include_suspended=anki_sync.counted_suspended(loaded),
                                                full=args.full, progress=contract.emit_progress)
        if result.error and port is not None and torii.stopped(port):
            raise CliError("anki-closed", ANKI_CLOSED)
        if result.error:
            raise CliError("failed", result.error)
    out = {"language": lang, "added": result.added, "moved": result.moved, "total": result.total_known,
           "backlog": anki_sync.count_backlog(lang), "last_sync": anki_sync.load_state(lang).get("last_sync")}
    if signal is not None:
        out["known_from_anki"] = {"marked": len(signal.get("marked") or ()), "offered": signal.get("offered", 0)}
    return out


# --------------------------------------------------------------------------- #
# generate
# --------------------------------------------------------------------------- #
CREATE_NO_WINDOW = 0x08000000
CHILD_WAIT = 10.0           # the analyzer's own wait for `results` (SURASURA_RESULTS_WAIT): the hand-over's moment


def generate_args(parser):
    add_language(parser)
    add_wait(parser)
    parser.add_argument("--force", action="store_true", help="run the analysis even when nothing changed")


def _backlog_read(loaded, lang, after_cards=False):
    """The Anki backlog read the window fires before Generate (WP-B7), awaited here: the report marks the cards
    waiting in Anki. Nothing without decks, with the switch off, or with Anki closed. `after_cards`: Connect's read
    once its cards landed (laptop round 5 #27: the window's count of new cards), whatever Generate's switch says."""
    if (not after_cards and not loaded.get("anki_backlog_on_generate", True)) or os.environ.get("SURASURA_NO_ANKI_SYNC"):
        return
    decks = list((loaded.get("anki_sync_decks") or {}).get(lang) or [])
    if not decks:
        return
    try:
        from app import anki_connect, anki_sync, torii
        url = anki_connect.address(loaded)
        report = anki_connect.probe(url)
        port = None if report.get("ok") else torii.ready(report, lang)      # (Anki closed: read through Torii)
        if report.get("ok") or port is not None:
            with anki_connect.through(port):
                anki_sync.sync_backlog(lang, url, decks, list((loaded.get("anki_sync_fields") or {}).get(lang) or []))
    except Exception as e:
        contract.log.warning("the Anki backlog wasn't read: %s", e)


def _nothing_changed(argv, lang):
    """The window's own "reopen, don't run" question (`_report_reusable`): the analysis is current and the report
    already shows it. Asked without pandas."""
    from app import analyzer
    return analyzer.journey_is_current(argv, lang) is True and analyzer.report_is_current(argv, lang)


def child_command(argv):
    """The analyzer child: `Surasura.exe analyzer --headless …` beside this program when frozen, else `app_entry.py`'s
    same route — `--headless` turns its crash dialog into a log line and exit 1."""
    from app.path_utils import is_frozen, program_beside
    if is_frozen():
        return [program_beside("Surasura"), "analyzer", "--headless"] + argv[1:]
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    return [sys.executable, os.path.join(root, "app_entry.py"), "analyzer", "--headless"] + argv[1:]


def _count_rows(path):
    from app.path_utils import list_reader
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            return max(0, sum(1 for _row in list_reader(f, header=False)) - 1)
    except OSError:
        return 0


def generate(args):
    """Generate as the window's button does, headless: the same argv (`run_args`, always `--no-open`, never
    `--app-mode`), `ran: false` when nothing changed (no analyzer, no pandas), else the analyzer as a child that
    holds `results` itself — so a killed command line never leaves a writer without the lock. `ran` says whether the
    analysis ran (a new run stamp): a re-render alone, or the analyzer's own "nothing changed", is `ran: false`.
    `--force` runs it anyway."""
    from app import analyzer, path_utils, run_args
    loaded = settings()
    lang = language(args, loaded)
    require_set_up(lang)
    argv = run_args.analyzer_args(loaded, lang, headless=True)
    started = time.monotonic()
    deadline = started + max(0.0, args.wait or 0.0)
    with contract.take_lock("results", "Generate (command line)", wait=args.wait):
        contract.emit_progress("reading Anki's backlog", 0, None)
        _backlog_read(loaded, lang)
        if not args.force and _nothing_changed(argv, lang):
            return {"language": lang, "ran": False, "run_signature": analyzer.read_run_stamp(_results_dir()),
                    "words": _count_rows(os.path.join(_results_dir(), PRIORITY_CSV)),
                    "seconds": round(time.monotonic() - started, 3)}
    # Let go, then start the child: it takes `results` itself, waiting for this moment what is left of --wait (never
    # less than CHILD_WAIT): a window's Generate pressed meanwhile may start first, and then this one waits its turn.
    log_path = os.path.join(contract.log_folder(), "generate.log")
    stamp = os.path.join(_results_dir(), analyzer.RUN_STAMP_FILE)
    stamped = _mtime(stamp)
    env = path_utils.build_subprocess_env(path_utils.is_frozen())
    env["SURASURA_RESULTS_WAIT"] = str(round(max(CHILD_WAIT, deadline - time.monotonic()), 3))
    if args.force:
        env["SURASURA_FORCE_RUN"] = "1"     # the analyzer runs even when its own signature says nothing changed
    contract.emit_progress("generating", 0, None)
    with open(log_path, "w", encoding="utf-8", errors="replace") as child_log:
        if sys.platform == "win32":
            detached = {"creationflags": CREATE_NO_WINDOW}
        else:
            detached = {"start_new_session": True}      # Ctrl+C in the caller's terminal never stops it mid-write
        child = subprocess.Popen(child_command(argv), stdin=subprocess.DEVNULL, stdout=child_log,
                                 stderr=subprocess.STDOUT, env=env, **detached)
        contract.log.info("generate: analyzer child pid=%s", child.pid)
        code = child.wait()
    seconds = round(time.monotonic() - started, 3)
    if code == analyzer.RESULTS_BUSY:
        from app import locks
        raise contract.busy_error("results", locks.read_holder("results"))
    if code != 0:
        raise CliError("crashed-child", f"Generate failed (the analyzer stopped with code {code}). The details are "
                                        f"in its log: {log_path}", child_exit=code, log=log_path)
    contract.emit_progress("generating", 1, 1)
    return {"language": lang, "ran": _mtime(stamp) != stamped,
            "run_signature": analyzer.read_run_stamp(_results_dir()),
            "words": _count_rows(os.path.join(_results_dir(), PRIORITY_CSV)), "seconds": seconds}


def _mtime(path):
    try:
        return os.stat(path).st_mtime_ns
    except OSError:
        return None


# --------------------------------------------------------------------------- #
# junban
# --------------------------------------------------------------------------- #
def junban_args(parser):
    add_language(parser)
    add_wait(parser)
    how = parser.add_mutually_exclusive_group(required=True)
    how.add_argument("--dry-run", action="store_true", help="the reorder the 順 window would preview; writes nothing")
    how.add_argument("--auto", action="store_true",
                     help="the automatic reorder: one deck, positions only, never while you review in Anki")


def _junban_settings(loaded, lang):
    out = dict(loaded)
    out["target_language"] = lang
    return out


def junban(args):
    """`--dry-run`: `reposition.dry_run`, the 順 window's preview, writing nothing. `--auto`: the automatic reorder
    (`modules/junban/auto.py`) with every guard it has in the window, positions only. Junban not installed:
    `skipped` (RD-S10)."""
    loaded = settings()
    lang = language(args, loaded)
    require_set_up(lang)
    try:
        from modules.junban import auto, reposition
    except ImportError:
        return {"language": lang, "moves": 0, "unchanged": 0, "not_on_list": 0, "undo": None,
                "skipped": "junban absent"}
    junban_settings = _junban_settings(loaded, lang)
    if os.environ.get("SURASURA_NO_ANKI_SYNC"):         # the test suites, a developer's run: Anki is never reached
        return {"language": lang, "moves": 0, "unchanged": 0, "not_on_list": 0, "undo": None,
                "skipped": "Anki is switched off for this run (SURASURA_NO_ANKI_SYNC)"}
    job = numbering_job(junban_settings, lang)
    if args.dry_run:
        why = deck_aside(junban_settings, lang)
        if why is not None:
            return {"language": lang, "moves": 0, "unchanged": 0, "not_on_list": 0, "undo": None, "skipped": why}
        return _junban_dry_run(lang, junban_settings, reposition, job)[0]
    # Connect's step (P3.3) hands in its plan (`current`) and asks for your 順 actions (HY-6: `positions_only` False);
    # `junban --auto` itself has neither (no flag): positions only, from the list (P0.3 03)
    return _junban_auto(args, lang, junban_settings, auto, job, current=getattr(args, "current", None),
                        positions_only=getattr(args, "positions_only", True))[0]


def numbering_job(junban_settings, lang):
    """E2.1's one numbering rule, for every Junban writer the command line runs (`junban`, `resort`, Connect's step):
    the spaced ladder (`spaced.Job`, automatic: positions only, today's baseline), so the command line and the window
    never renumber each other's deck. 2.x-dev keeps it only while the fast re-plan's preview is on for this language
    (`replan_preview.is_on`), 2.5's dense block (None) otherwise; 3.0 (E1.1 04 §5, Haya's G2b): always, whatever the
    preview's box, D29 or the language say — the dry run and the run alike."""
    from modules.junban import spaced
    return spaced.Job(automatic=True)


def deck_aside(junban_settings, lang):
    """Why an automatic Junban write must stand aside for this language's deck, or None. 2.x-dev keeps no guard here
    (`junban_deck` written as given); 3.0 (Haya's G3: the same guard on every automatic Junban write — `junban
    --auto`, `resort`, Connect's step, and their dry runs): one deck chosen in 順 and the (language, deck) pair 順
    recorded (`replan_preview.recorded_deck`), else the host's own line, naming the deck and its language. `junban_deck`
    is one key for both languages: without it a Chinese run would re-order, and suspend in, the Japanese deck. No deck
    chosen (or All decks) is left to the run's own answer (`needs-deck`)."""
    from app import replan_preview
    scope = str(junban_settings.get("junban_scope") or "deck").strip().lower()
    if scope != "deck" or not str(junban_settings.get("junban_deck") or "").strip():
        return None
    if replan_preview.recorded_deck(junban_settings, lang) is not None:
        return None
    return replan_preview._deck_line(junban_settings, lang)


def _numbering(stats, job):
    """How the run numbered its cards, for `resort`'s answer: `dense` (2.5's block), `full` (a deck spaced out at
    once) or `delta` (only what changed)."""
    if job is None:
        return "dense"
    return str(((stats or {}).get("numbering") or {}).get("kind") or "dense").lower()


def _junban_dry_run(lang, junban_settings, reposition, job=None, unattended=False):
    from app import anki_connect
    if not anki_connect.probe(reposition._url(junban_settings)).get("ok"):
        raise CliError("anki-closed", "Anki isn't open (or AnkiConnect isn't installed). Open Anki, then try again.")
    try:
        writes, stats = reposition.dry_run(junban_settings, job=job, unattended=unattended)
    except reposition.AnkiError as e:
        raise CliError("anki-closed", f"Anki stopped answering: {e}") from None
    if stats.get("problems"):
        raise CliError("needs-you", stats["problems"][0], ask=stats["problems"][0])
    return ({"language": lang, "moves": len(writes), "unchanged": max(0, stats.get("total", 0) - len(writes)),
             "not_on_list": stats.get("unmatched", 0), "undo": None, "decks": stats.get("decks") or [],
             **({"empty_list": True} if stats.get("empty_list") else {})}, stats)      # M-W2-1: never "all in place"


def _reviewing(report):
    """Did Junban or Backfill stop because you are reviewing — asked again inside the writer's hold, or by the writer
    lock after a wait (`anki_connect.REVIEWING`)? Then it's `anki-busy`, never another program's `busy`."""
    from app import anki_connect
    return bool(report.get("reviewing")) or anki_connect.REVIEWING in (report.get("problems") or [])


def _junban_auto(args, lang, junban_settings, auto, job=None, current=None, positions_only=True):
    """The automatic reorder, headless -> (its answer, the run's stats or {}). `current` (Connect's step, P3.3: a
    `replan.Current`): with a re-plan, Junban ranks by the engine's rows (the store's order, served without a Generate)
    and, after a clean run, the store records the order planned (`record_planned`, at the versions read with that
    order: never a newer one) — the window's re-order host then owes nothing. `positions_only`: True for `junban
    --auto` and `resort` (P0.3 03); Connect's step passes False — every automatic re-order applies your 順 actions
    on 3.0 (HY-6)."""
    from app import analyzer, locks, run_args
    why = auto.blocked(junban_settings, window=False) or deck_aside(junban_settings, lang)
    if why is not None:
        return {"language": lang, "moves": 0, "unchanged": 0, "not_on_list": 0, "undo": None, "skipped": why}, {}
    # The 順 window holds `junban-window` while open: looked at (never held, so a window opened meanwhile still takes
    # it), and waited for up to --wait.
    deadline = time.monotonic() + max(0.0, args.wait or 0.0)
    while auto.window_open():
        if time.monotonic() >= deadline:
            raise contract.busy_error("junban-window", locks.read_holder("junban-window"),
                                      "The 順 window is open: Surasura leaves the order to you there. Try again once "
                                      "it's closed.")
        time.sleep(locks.POLL)
    planned = current is not None and current.result is not None
    if planned:
        # the re-plan IS the list for the store's order (parity with a full Generate on the plan columns, 05 §1)
        from modules.junban import spaced
        from app import settings_manager
        mode = settings_manager.study_order(junban_settings)       # the list's study order (Kantan-MO)
        job = spaced.Job(automatic=True, rows=current.rows(mode), places=current.places)
        list_current = True
    else:
        list_current = analyzer.journey_is_current(run_args.analyzer_args(junban_settings, lang, headless=True), lang)
    # Connect's preview (P1.4 row 1.4.2): the run keeps a snapshot of its own, never the window's Restore point.
    from modules.junban import connect, reposition, undo
    run_id = undo.new_run_id("reorder", lang) if connect.preview_on(junban_settings) else None
    session, url = _session(junban_settings), reposition._url(junban_settings)
    if session is not None:
        session.begin(url, junban_settings)     # S1 before the run reads Anki (P2.3): the phone's reviews come first
    done = auto.reorder(junban_settings, list_current=list_current, positions_only=positions_only, run_id=run_id,
                        job=job, cards_out=not positions_only)
    outcome, report = done["outcome"], done.get("report") or {}
    if not positions_only:
        _record_cards_out(lang, report)     # P4.1 L2: whatever landed, before any answer below (a stop part way too)
    _record_side(lang, report)              # Kyou-C: Junban's count, the titles side by side takes turns with
    if outcome == "needs-deck":
        raise CliError("needs-you", JUNBAN_ONE_DECK, ask="choose a deck in 順", need="junban-deck")
    if outcome == "anki-closed":
        raise CliError("anki-closed", "Anki isn't open (or AnkiConnect isn't installed). Open Anki, then try again.")
    if outcome == "reviewing" or (outcome == "busy" and _reviewing(report)):
        raise CliError("anki-busy", "You're reviewing in Anki. Surasura reorders once you've finished.")
    if outcome == "anki-busy":
        raise CliError("anki-busy", ANKI_BUSY.format(what="reorders"), anki="busy")
    if outcome == "busy":
        raise contract.busy_error("anki-writer", locks.read_holder("anki-writer"),
                                  (report.get("problems") or ["Another program is writing to Anki."])[0])
    if outcome == "list-stale":
        return {"language": lang, "moves": 0, "unchanged": 0, "not_on_list": 0, "undo": None,
                "skipped": "the list is out of date: Generate first"}, {}
    if outcome == "refused" and report.get("stands_aside"):
        # P4.1 C8 (FT-1): a put-back cleared this deck while the run waited for `anki-writer` — the user's own *Put
        # Anki back…*, so nothing was written and nothing is owed: a plain answer (exit 0, P0.3 02 §2 additive), never
        # a failure; the next run's `deck_aside` stands aside before it asks Anki anything
        aside = (report.get("problems") or ["Anki's deck was put back the way it was: pick it in 順 to re-order it "
                                            "again"])[0]
        return {"language": lang, "moves": 0, "unchanged": 0, "not_on_list": 0, "undo": None,
                "stood_aside": aside}, {}
    if outcome in ("refused", "failed"):
        problem = (report.get("problems") or [done.get("error") or "it could not finish"])[0]
        raise CliError("failed", f"Junban did not make any changes: {problem}")
    stats = report.get("stats") or {}
    written = report.get("written") or []
    snapshot = report.get("snapshot")
    if planned and report.get("ok") and not report.get("left") and not report.get("failures"):
        after = _record_planned(lang, current.versions)
        written_at = current.versions["order_version"]
        if after is not None and (after["order_version"] > written_at or after["planned_order_version"] > written_at
                                  or _plan_moved(current, after)):
            # A newer order was planned (the window's host wrote it while this run waited for `anki-writer`), you
            # moved, or a Generate landed without a move (known words, the band: the plan file or the run stamp moved)
            # meanwhile: this write may have landed over it, from rows that are no longer the list's. Connect's step
            # re-plans and, as its verdict says, orders once more (the host's own rule, `Host._replan`; review M1, the
            # final adversary's #2) — told on the namespace, as `current` came in on it
            args.newer = True
    if session is not None and written:
        # S3's clock: a spaced run (a job) told the rule itself; a dense one is read here, by the re-plan's own test
        from app import anki_sync_rule
        due = (anki_sync_rule.due_at(junban_settings) if job is not None else session.after_write(
            junban_settings, session.front_changed(report, session.per_day(url, junban_settings.get("junban_deck")))))
        _sync_pending(junban_settings, due)
    if run_id is not None:
        undo_id = run_id if snapshot else None
    else:
        undo_id = os.path.basename(snapshot) if snapshot and written else None
    return ({"language": lang, "moves": len(written), "unchanged": max(0, stats.get("total", 0) - len(written)),
             "not_on_list": stats.get("unmatched", 0), "undo": undo_id,
             **({"empty_list": True} if stats.get("empty_list") else {})}, stats)      # M-W2-1: never "all in place"


def _plan_moved(current, versions):
    """Did the plan Connect wrote from move since it was read (`replan.key` at `versions`, the store's read after the
    write: the plan file or the run stamp, the store's epoch, its order or pins)? The planned versions are no part of
    the key, so Connect's own `record_planned` never counts. A key that can't be read counts as moved."""
    from app.connect import replan
    try:
        return replan.key(None, versions) != current.key
    except Exception:
        return True


# --- P4.1 L2: *Take its new cards out* (05 §5.7, D14) — the record Put back restores from ------------------------ #
def _record_cards_out(lang, report):
    """The run's *Take its new cards out* changes into the store's `anki_changes`, and the records its Put back
    restored closed (`pins.record`; Junban's own store handle is read-only, as for `_record_planned`). Read first: the
    store is opened only when the run changed something. A store that can't be written now is only logged."""
    if not (report or {}).get("cards_out") and not (report or {}).get("put_back"):
        return
    try:
        from app.connect import library
        from modules.junban import pins
        store = library.open_store(lang)
        if store is None:
            return
        with store:
            pins.record(store, report)
    except Exception as e:
        contract.log.warning("the cards Junban took out of the order weren't recorded: %s", e)
# --- end P4.1 L2 ---


def _record_side(lang, report):
    """Kyou-C: the run's count of each side-by-side title's still-new cards into the store (`pins.record_side`; Junban's
    own store handle is read-only), so the window and Connect's top N pick the titles Anki weaves. Opened only when the
    run counted any. A store that can't be written now is only logged: the next run counts again."""
    try:
        if not ((report or {}).get("stats") or {}).get("side_cards"):
            return
        from app.connect import library
        from modules.junban import pins
        store = library.open_store(lang)
        if store is None:
            return
        with store:
            pins.record_side(store, report)
    except Exception as e:
        contract.log.warning("Junban's count of the titles side by side wasn't recorded: %s", e)


def _record_planned(lang, versions):
    """Anki holds the order the store had at `versions` (a clean run from its re-plan): recorded, so the window's
    re-order host owes nothing for it -> the store's versions after (None: no store, or it couldn't be read). Read
    first: the write lock is taken only when the record raises a value (review H3). A store that can't be written now
    is only logged: the host re-orders once more, never wrongly."""
    try:
        from app.connect import library
        store = library.open_store(lang)
        if store is None:
            return None
        with store:
            now = store.versions()
            if (now["planned_order_version"] < versions["order_version"]
                    or now["planned_pins_version"] < versions["pins_version"]):
                store.record_planned(versions["order_version"], versions["pins_version"])
                now = store.versions()
            return now
    except Exception as e:
        contract.log.warning("the order Connect wrote wasn't recorded as planned: %s", e)
        return None


# --------------------------------------------------------------------------- #
# resort (P2.2; P0.3 03-verbs: "Junban pins on spaced numbers"; HC-N7 as amended)
# --------------------------------------------------------------------------- #
def resort_args(parser):
    add_language(parser)
    add_wait(parser)
    parser.add_argument("--dry-run", action="store_true",
                        help="the re-sort the 順 window would preview, numbered as the run would; writes nothing")


def resort(args):
    """Re-sort Anki's new cards now: one Junban run over its one deck — the cards of the items you chose *Study its
    cards first* for go first (3.0; none in 2.x, ✅ E1.3-3), then Junban's order — positions only, numbered by the one
    rule every writer follows (`numbering_job`). Un-pinning is the store's `unpin`, never this (HC-N7 as amended:
    nothing pins or un-pins by itself). The automatic reorder's body (`junban --auto`): every guard, and its own run
    snapshot while the Connect preview is on. 2.x: only while that preview is on (P0.3 04 §5)."""
    loaded = settings()
    lang = language(args, loaded)
    require_set_up(lang)
    idle = {"language": lang, "moves": 0, "unchanged": 0, "not_on_list": 0, "pinned_first": 0, "numbering": None,
            "undo": None}
    if loaded.get("connect_enabled") is not True:
        return dict(idle, skipped="the Connect preview is off")
    try:
        from modules.junban import auto, reposition
    except ImportError:
        return dict(idle, skipped="junban absent")
    junban_settings = _junban_settings(loaded, lang)
    if os.environ.get("SURASURA_NO_ANKI_SYNC"):
        return dict(idle, skipped="Anki is switched off for this run (SURASURA_NO_ANKI_SYNC)")
    job = numbering_job(junban_settings, lang)
    if args.dry_run:
        # What the run would do, no more: its guards and its list check first, then planned as that unattended run
        why = auto.blocked(junban_settings, window=False) or deck_aside(junban_settings, lang)
        if why is not None:
            return dict(idle, skipped=why)
        from app import analyzer, run_args
        argv = run_args.analyzer_args(junban_settings, lang, headless=True)
        current = analyzer.journey_is_current(argv, lang)
        if current is False or (current is None and reposition.list_is_stale(
                lang, reposition.order_csv_path(junban_settings))):
            return dict(idle, skipped="the list is out of date: Generate first")
        answer, stats = _junban_dry_run(lang, junban_settings, reposition, job, unattended=True)
    else:
        answer, stats = _junban_auto(args, lang, junban_settings, auto, job)
    if answer.get("skipped") or answer.get("stood_aside"):     # P4.1 C8: a put-back's deck, nothing numbered
        return dict(idle, **answer)
    answer.update(pinned_first=int((stats or {}).get("pinned") or 0), numbering=_numbering(stats, job))
    return answer


# --------------------------------------------------------------------------- #
# backfill (P1.4 row 1.4.7)
# --------------------------------------------------------------------------- #
def backfill_args(parser):
    add_language(parser)
    add_wait(parser)
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--tag", help="the notes carrying this tag (a Connect job's: surasura::connect::<job>)")
    which.add_argument("--notes", help="note ids, comma-separated")
    parser.add_argument("--dry-run", action="store_true", help="what it would fill; writes nothing")


def _note_ids(text):
    ids = []
    for part in str(text or "").split(","):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit():
            raise CliError("usage", f"--notes takes note ids, comma-separated: {part!r} isn't one.")
        ids.append(int(part))
    if not ids:
        raise CliError("usage", "--notes names no note.")
    return ids


def _job_source(tag, lang):
    """`(source text, note type, field)` for a Connect job's notes (K40), read from the job's own run folder: the video
    its run file names (the show is its folder, the episode its name) and the source field Anki Miner's settings export
    maps — or None when the tag is no job's, or the folder doesn't say."""
    from app.connect import fields, runfile
    if not str(tag or "").lower().startswith(runfile.TAG_PREFIX):
        return None
    job = tag[len(runfile.TAG_PREFIX):]
    if not job or not all(ch.isalnum() or ch in "-_" for ch in job):
        return None
    run_dir = os.path.join(_connect_folder(), "runs", job)
    try:
        with open(os.path.join(run_dir, "run-1.json"), "r", encoding="utf-8") as f:
            video = (json.load(f).get("episodes") or [{}])[0].get("video_file")
        with open(os.path.join(run_dir, "settings-export.json"), "r", encoding="utf-8") as f:
            export = json.load(f)
        mapping = fields.from_export(export, lang)
    except (OSError, ValueError, AttributeError, IndexError, fields.NeedsYou):
        return None
    from modules.junban import backfill as filling
    text = filling.source_text(video)
    return (text, mapping.note_type, mapping.source) if text and mapping.source else None


def backfill(args):
    """Backfill for the notes a Connect job made (`--tag`) or named ones (`--notes`): new cards only, empty fields
    only, Backfill's one deck, the source field (K40); its own undo snapshot. Only while the Connect preview is on;
    never while the Backfill window is open, on "All decks" or while you review; each note re-read before it's written
    (§7.2). Junban not installed: `skipped` (RD-S10)."""
    loaded = settings()
    lang = language(args, loaded)
    require_set_up(lang)
    out = {"language": lang, "notes": 0, "filled": 0, "undo": None}
    try:
        from modules.junban import backfill as filling, connect, undo
    except ImportError:
        return dict(out, skipped="backfill absent")
    if not connect.preview_on(loaded):
        return dict(out, skipped="the Connect preview is off")
    if os.environ.get("SURASURA_NO_ANKI_SYNC"):         # the test suites, a developer's run: Anki is never reached
        return dict(out, skipped="Anki is switched off for this run (SURASURA_NO_ANKI_SYNC)")
    ids = _note_ids(args.notes) if args.notes is not None else None
    fill_settings = _junban_settings(loaded, lang)
    if not filling._deck(fill_settings):
        raise CliError("needs-you", BACKFILL_ONE_DECK, ask="choose a deck in Backfill", need="backfill-deck")
    from app import anki_connect, locks
    deadline = time.monotonic() + max(0.0, args.wait or 0.0)
    while locks.in_use("backfill-window"):
        if time.monotonic() >= deadline:
            raise contract.busy_error("backfill-window", locks.read_holder("backfill-window"),
                                      "The Backfill window is open: Surasura leaves the fill to you there. Try again "
                                      "once it's closed.")
        time.sleep(locks.POLL)
    url = filling._url(fill_settings)
    if not anki_connect.probe(url).get("ok"):
        raise CliError("anki-closed", "Anki isn't open (or AnkiConnect isn't installed). Open Anki, then try again.")
    anki_session = None if args.dry_run else _session(fill_settings)
    if anki_session is not None:
        anki_session.begin(url, fill_settings)       # S1 before the notes are read (P2.3; a dry run never syncs)
    try:
        if anki_connect.reviewing(url, errors=True):     # the one review check (its busy error as before)
            raise CliError("anki-busy", "You're reviewing in Anki. Surasura fills once you've finished.")
        if ids is None:
            ids = anki_connect.find_notes(url, f'"tag:{anki_connect.escape_query(args.tag)}"')
    except anki_connect.AnkiError as e:
        if anki_connect.is_busy(e):
            raise CliError("anki-busy", ANKI_BUSY.format(what="fills"), anki="busy") from None
        raise CliError("anki-closed", f"Anki stopped answering: {e}") from None
    out["notes"] = len(ids)
    if not ids:
        return dict(out, skipped={})
    source = _job_source(args.tag, lang) if args.tag else None
    run_id = None if args.dry_run else undo.new_run_id("backfill", lang)
    session = filling.Session(fill_settings)
    try:
        report = filling.run_named(fill_settings, session, ids, source=source, dry_run=args.dry_run, run_id=run_id,
                                   wait=args.wait or 0.0, verb="surasura-cli backfill",
                                   **({"rewritten": args.rewritten} if getattr(args, "rewritten", None) else {}))
    finally:
        session.close()
    if report.get("reviewing") or (report.get("busy") and _reviewing(report)):
        raise CliError("anki-busy", "You're reviewing in Anki. Surasura fills once you've finished.")
    if report.get("busy"):
        raise contract.busy_error("anki-writer", locks.read_holder("anki-writer"),
                                  (report.get("problems") or ["Another program is writing to Anki."])[0])
    if report.get("anki_busy"):
        raise CliError("anki-busy", ANKI_BUSY.format(what="fills"), anki="busy")
    if report.get("stands_aside"):
        # P4.1 N2 (FT-1): you put this deck's fields back — nothing filled, a plain line (Connect's step names it)
        return dict(out, skipped=(report.get("problems") or ["Backfill stands aside for this deck."])[0])
    if not report.get("ok"):
        problem = (report.get("problems") or ["it could not finish"])[0]
        raise CliError("failed", f"Nothing was filled: {problem}")
    if args.dry_run:
        return dict(out, filled=report.get("planned", 0), skipped=report.get("skipped") or {}, dry_run=True)
    if anki_session is not None and report.get("filled"):
        # The session's last write; fields never change tomorrow's cards (an S3 already pending still kicks Connect)
        _sync_pending(fill_settings, anki_session.after_write(fill_settings, False))
    return dict(out, filled=len(report.get("filled") or []), skipped=report.get("skipped") or {},
                undo=report.get("undo"))



# --------------------------------------------------------------------------- #
# pick (P1.3)
# --------------------------------------------------------------------------- #
MINE_WORDS = ("list", "unknown", "i1")

# The caller's kinds of failure (app/connect/anki_miner.py) -> the contract's codes (02 §3)
_MINER_CODES = {"busy": "anki-miner-busy", "writer-busy": "busy", "reviewing": "anki-busy",
                "anki-closed": "anki-closed", "quarantined": "needs-you",
                "unknown-version": "needs-you", "too-old": "needs-you", "needs-you": "needs-you",
                "setup": "needs-you", "reimport": "needs-you",
                "refused": "failed", "crashed": "failed", "timeout": "failed", "failed": "failed",
                "unreadable": "bad-data", "cancelled": "failed", "absent": "failed"}


def pick_args(parser):
    import argparse
    add_language(parser)
    add_wait(parser)
    parser.add_argument("--file", required=True, help="the subtitle (.srt, .ass, .ssa)")
    parser.add_argument("--video", default=None,
                        help="the episode's video: with it, the run file for Anki Miner is written too")
    parser.add_argument("--words", choices=MINE_WORDS, default=None,
                        help="list (your list's words), unknown (every word you don't know) or i1 (only words with a "
                             "line whose other words you know); default: Surasura's setting")
    parser.add_argument("--job", default=None, help=argparse.SUPPRESS)     # Connect names its jobs (P2.4)


def _miner_error(e):
    code = _MINER_CODES.get(e.kind, "failed")
    # Anki Miner's own state (blocked, too old, its setup): the language's need, never one episode's (alpha 6 #6)
    return CliError(code, e.message, anki_miner=e.kind,
                    **({"ask": e.message, "need": f"anki-miner-{e.kind}"} if code == "needs-you" else {}))


def _listed(args, lang):
    """{(Word, Reading): its place on the list} from the last Generate's list, read under `results`; None when
    results/ hold no list of this language."""
    with contract.take_lock("results", "reading the list", wait=args.wait):
        holds = _results_language()
        path = os.path.join(_results_dir(), PRIORITY_CSV)
        if (holds and holds != lang) or not os.path.exists(path):
            return None
        _finished()
        rows = _read_rows(path)
    out = {}
    for row in rows:
        out.setdefault((row.get("Word", ""), row.get("Reading", "")), len(out))
    return out


def _word_list_live(lang, loaded):
    """*Your word list* as Connect's pick reads it (`word_list.live`: its keys in the last Generate's library map,
    kept until a file changes), or None when it can't be matched just now — no map of this language, or the list
    unreadable (gone mid-pick, over 50 MB: the pick falls back to the list's rows, never to every word)."""
    from app import word_list
    try:
        return word_list.live(lang, loaded)
    except (OSError, ValueError) as e:
        contract.log.warning("the word list wasn't read: %s", e)
        return None


_COUNTED = {}      # the last Generate's counts, kept while its library_frequency.json is the same file (`_counted`)


def _counted(lang):
    """(uses per word, the list's cut-off) the last Generate counted (`analyzer.library_counts`), so Connect's pick
    reads a rare compound as the list did (Kantan-MA: 大衆 counted only in 大衆食堂) — (None, 0) for Chinese, before
    the first Generate, for another language's results, or a file that can't be read now (each word is then itself).
    Read once while the file is unchanged: a run's every episode asks."""
    if lang != "ja":
        return None, 0
    from app import analyzer
    path = os.path.join(_results_dir(), "library_frequency.json")
    try:
        st = os.stat(path)
    except OSError:
        return None, 0
    stamp = (lang, path, st.st_mtime_ns, st.st_size)
    held = _COUNTED.get("now")                          # one (stamp, answer) pair, replaced whole: two threads safe
    if held is None or held[0] != stamp:
        counts, floor = analyzer.library_counts(path, lang)
        if counts is None:
            return None, 0                              # (never kept: a read that failed is asked again)
        held = _COUNTED["now"] = (stamp, (counts, floor or 0))
    return held[1]


def _known_test(lang, tokenizer, script):
    """`is_known((lemma, reading))` by the analyzer's rule (the retired YouTube preview's): known, or on an ignore
    list."""
    from app import analyzer
    from app.path_utils import get_user_files_path
    folder = get_user_files_path(lang)
    missed = []
    cached = _cached_known(lang, script, missed)
    if cached is None:
        try:
            cached = analyzer.load_known_words(os.path.join(folder, "KnownWord.json"), tokenizer,
                                               missed[0] if missed else None)
        except (ValueError, UnicodeDecodeError) as e:
            raise CliError("bad-data", "Your known words (KnownWord.json) can't be read; nothing was changed.",
                           detail=str(e), need="known-words-unreadable") from None
    return _is_known(lang, script, cached)


def _is_known(lang, script, cached):
    """`_known_test`'s rule over the known words already read (`cached`: (tuples, lemmas))."""
    from app import analyzer
    from app.path_utils import get_user_files_path
    folder = get_user_files_path(lang)
    tuples, lemmas = cached
    ignore = _ignored(lang, script) | analyzer.load_simple_list(os.path.join(folder, "GraduatedList.txt"), script, lang)
    return lambda key: key in tuples or key[0] in lemmas or key[0] in ignore


def _ignored(lang, script):
    """The words the learner left out (the Ignore list, an old Blacklist, the ignored entries) — `_known_test`'s, and
    Swap's *why* a swap is dropped (Kantan-SL: "ignored" over "known")."""
    from app import analyzer
    from app.path_utils import get_user_files_path
    folder = get_user_files_path(lang)
    ignore = set()
    for name in ("IgnoreList.txt", "Blacklist.txt"):
        ignore |= analyzer.load_simple_list(os.path.join(folder, name), script, lang)
    return ignore | analyzer.load_ignored_entries(folder, script, lang)


def coming_words(lang):
    """PRESTUDY-MINE: the card keys of the words whose card waits in Anki to be learned — the last sync's backlog (new,
    not suspended) and what Connect made since it (a note's id is its time)."""
    from app import anki_sync
    from app.connect import ledger
    saved = anki_sync.load_backlog(lang)
    notes = saved.get("notes") if isinstance(saved.get("notes"), dict) else {}
    newest = max((int(n) for n in notes if str(n).isdigit()), default=0)
    try:
        newest = max(newest, int(datetime.datetime.fromisoformat(saved.get("synced_at")).timestamp() * 1000))
    except (TypeError, ValueError, OSError, OverflowError):
        pass                            # never synced
    return anki_sync.backlog_keys(lang, saved) | ledger.made_since(lang, newest)


def relook_stamp(loaded, lang, signature, ledger):
    """PRESTUDY-MINE: what `level.relook` decides on, as one text: the list (its run `signature`), the known words, the
    last sync's waiting cards, the cards made and gone and the jobs ended (`Ledger.look_moves`). File times and counts
    alone: no file is opened."""
    from app import anki_sync, token_index, zh_script
    from app.path_utils import get_user_files_path
    script = zh_script.effective(lang, loaded.get("zh_script", "asis"))
    try:
        st = os.stat(anki_sync._backlog_path(lang))
        backlog = [st.st_mtime_ns, st.st_size]
    except OSError:
        backlog = None
    known_words = token_index.known_signature(os.path.join(get_user_files_path(lang), "KnownWord.json"), script)
    return json.dumps([signature, known_words, backlog, ledger.look_moves(lang)], ensure_ascii=False, default=str)


def relook_facts(loaded, lang):
    """PRESTUDY-MINE -> (learned(key), has_card(key), whether one above comes first) for `level.relook`, by the pick's
    own rules (`_known_test` and the learning rule's `readable`; `pick.card_waits`; `_card_order`) — or None while the last
    Generate's known words aren't today's file's (no tokenizer is loaded for a look)."""
    from app import analyzer, zh_script
    from app.connect import pick as picking
    script = zh_script.effective(lang, loaded.get("zh_script", "asis"))
    cached = _cached_known(lang, script)
    if cached is None:
        return None
    analyzer.SANITIZE_JA = (lang == "ja")
    known_word, coming = _is_known(lang, script, cached), coming_words(lang)
    readable = analyzer.LearningView(known=known_word).readable if lang == "ja" else (lambda key: False)
    return ((lambda key: known_word(key) or readable(key)), (lambda key: picking.card_waits(key, coming, lang)),
            _card_order(loaded, lang)[0])


def _card_order(loaded, lang):
    """PRESTUDY-MINE -> (is a word above another on the list, its card made, shown before it in Anki?, does Junban
    bring a card's unlocking word right before it: `reposition.first_applies`). *As I'll meet it* places a card by the
    episode its word is first met in, not by the list, so there only the unlocking word makes it sure (Japanese).
    Without Junban's re-order Anki shows what was made first."""
    from app import settings_manager
    try:
        from modules.junban import reposition
    except ImportError:
        return True, False
    if loaded.get("junban_auto_reorder") is not True:
        return True, False
    unlock = bool(reposition.first_applies(loaded, lang))
    return unlock or settings_manager.study_order(loaded) == "priority", unlock


def _job_id(args):
    from app.connect import runfile
    job = args.job or datetime.datetime.now().strftime("pick-%Y%m%d-%H%M%S")
    if not runfile.RUN_ID.fullmatch(f"{job}-9999"):           # room for any attempt's run id
        raise CliError("usage", "A job name may hold only letters, digits, - and _ (at most 60).")
    return job


def _swap_spec(job, lang):
    """Kantan-SL: the swap a `--job` names (Connect's ledger id of a job of kind `swap`) -> `pick`'s `swap`, else None.
    Read-only; a ledger that can't be read is refused, as `_level_job` refuses it."""
    if not job or not str(job).isdigit():
        return None
    import sqlite3
    from app.connect import swap
    try:
        return swap.spec_of(int(job), lang)
    except sqlite3.Error as e:
        raise CliError("failed", f"Connect's ledger can't be read for job {job}: {e}") from None


def _level_job(job, lang):
    """Connect's ledger job a `--job` names (its id), when it is a level job of this language (P2.2) -> its row; else
    None. Never creates the ledger."""
    if not job or not str(job).isdigit():
        return None
    import sqlite3
    from app.connect import ledger
    if not os.path.exists(ledger.path()):
        return None
    try:            # read only: a pick never writes (nor upgrades) Connect's ledger
        conn = sqlite3.connect(f"file:{ledger.path()}?mode=ro", uri=True, timeout=5.0)
        try:
            cur = conn.execute("SELECT * FROM jobs WHERE id = ?", (int(job),))
            row = cur.fetchone()
            row = None if row is None else dict(zip([d[0] for d in cur.description], row))
        finally:
            conn.close()
    except sqlite3.Error as e:
        # A job named by its ledger id that can't be read is never mined as the whole list: refused
        raise CliError("failed", f"Connect's ledger can't be read for job {job}: {e}") from None
    if row is None or row.get("kind") != ledger.LEVEL or row.get("language") != lang:
        return None
    row["words"] = ledger._words(row.get("words"))
    return row


def _connect_folder():
    from app.path_utils import get_local_data_path
    return os.path.join(get_local_data_path(), "connect")


SETUP_FOR_S = 15 * 60      # a kept set of Anki Miner look-ups is read again once this old (LF-mining row 25)


def _anki_miner_setup(loaded, lang, run_dir, held=None):
    """(Anki Miner's version answer, the profile's id, its field mapping) for the run file — or None when Anki Miner
    isn't installed (E7: the mine step is skipped, never an error).

    `held`: Connect's run's set for this language (a dict, `runner.Steps._anki_miner_held`; LF-mining row 25). Holding
    one younger than SETUP_FOR_S, Anki Miner isn't started: the kept export is written to `run_dir`'s
    settings-export.json (a run after a kill reads the job's mapping there) and the note type still checked. Else
    Anki Miner is read as always and the set kept in it; any failure here leaves it empty. This amends E10's "read
    before every batch, never cached" to "once a run, again after any failure and every 15 min" (PROVISIONAL,
    Michi's technical rule). The set is kept only while Anki Miner's files are as they were (`anki_miner.stamp`: its
    program, gui_config.json — the active profile and the mapping — and its profiles): a profile switched, a mapping
    edited or Anki Miner updated mid-run reads it all again, and the pick-to-mine guard sees the new profile
    (P1.3-AM37 #5; IK-r2-3, R2-7). The command line's own `pick` holds none: read every call, as before.

    DSA-CONNECT 2: the set's `version` and `profiles` are also kept for the next run (`anki_miner.kept_look_ups`:
    the same program, home, installed version and stamp), so a run's first look starts Anki Miner once, for the export
    (which may hold a key: never kept on disk), where it started it three times. An export naming another version than
    the kept one reads them again; a failure drops both (`drop_anki_miner_held`), as Surasura's own writes to Anki Miner
    do (*Finish its setup*: `anki_miner.DROPS`)."""
    from app.connect import anki_miner, fields
    miner = anki_miner.find(loaded)
    if miner is None:
        return None
    export_path = os.path.join(run_dir, "settings-export.json")
    was = dict(held) if held else {}    # one look at the set: a press and Connect's pass share Card sound's (AM-START 2)
    read_at = was.get("at")
    now = anki_miner.stamp(miner) if held is not None else None    # taken before the reads: a save meanwhile shows
    kept = (was.get("set") if was and time.monotonic() - read_at < SETUP_FOR_S and now is not None
            and was.get("stamp") == now else None)
    # DSA-CONNECT 2: a run's first look (its set never filled; a failure's drop took the kept answers too) may take
    # Anki Miner's `version` and `profiles` from the run before (`anki_miner.kept_look_ups`): one start, the export
    looked = anki_miner.kept_look_ups(miner, now) if held is not None and not held else None
    if held is not None:
        held.clear()                    # filled again only once every look-up and the note type's check answered
    if kept is not None:
        try:
            os.makedirs(run_dir, exist_ok=True)
            with open(export_path, "w", encoding="utf-8") as f:
                json.dump(kept[3], f, ensure_ascii=False)
        except OSError:
            kept = None                 # read from Anki Miner, which writes the file itself
    if kept is not None:
        info, profile, mapping, export = kept
        anki_miner.card_program(miner, info)
    else:
        name = loaded.get("connect_anki_miner_profile") or "Surasura"
        try:
            while True:
                info, listed = looked or (anki_miner.version(miner), anki_miner.profiles(miner))
                anki_miner.card_program(miner, info)
                try:
                    profile = anki_miner.choose_profile(info, listed, name)    # 3.7: else your active one
                    os.makedirs(run_dir, exist_ok=True)
                    if "settings-export-no-keys" in (info.get("features") or ()):
                        export = anki_miner.settings_export(miner, lang, export_path, profile, no_keys=True)
                    else:
                        export = anki_miner.settings_export(miner, lang, export_path, profile)
                except anki_miner.AnkiMinerError:
                    if looked is None:
                        raise
                    looked = None       # never a kept answer's failure: read again, and say only that one's
                    continue
                said = export.get("app_version") if isinstance(export, dict) else None
                if looked is None or said in (None, info.get("app")):
                    break
                looked = None           # the kept answers are another version's (an update they missed): read again
            mapping = fields.from_export(export, lang, fields.pointer(info))     # A5F3: a pointer it can act on
        except anki_miner.AnkiMinerError as e:
            drop_anki_miner_held(held)
            raise _miner_error(e) from None
        except fields.NeedsYou as e:
            drop_anki_miner_held(held)
            raise CliError("needs-you", e.message, ask=e.message, need="anki-miner-setup") from None
    try:
        checked = _check_note_type(loaded, mapping, info)   # (the set keeps the export's: asked each call)
    except CliError:
        drop_anki_miner_held(held)
        raise
    if held is not None:
        held.update(set=(info, profile, mapping, export), stamp=now,
                    at=read_at if kept is not None else time.monotonic())
        if kept is None and looked is None:
            anki_miner.keep_look_ups(miner, now, info, listed)
    if kept is None:                    # Michi-DK: Anki Miner's own deck, for Settings' line (never a reason to stop)
        from app.connect import setup
        setup.note_miner_deck(lang, mapping.deck)
    return info, profile, _run_mapping(loaded, lang, checked)


def drop_anki_miner_held(held):
    """Row 25's "read again after any failure", for the run's set (`held`, None: the command line's) and the answers
    kept for the next run (DSA-CONNECT 2) alike."""
    from app.connect import anki_miner
    if held is not None:
        held.clear()
    anki_miner.drop_look_ups()


def _run_mapping(loaded, lang, mapping):
    """Michi-DK: `mapping` with the deck Surasura shows for new cards (`fields.for_run`) — the deck 順 keeps in order,
    named in this run's file alone. Anki's decks are read first (a deck Anki lacks: Anki Miner's own, as before);
    Anki not answering: Surasura's deck all the same (Anki Miner's own check then says what's wrong)."""
    from app import anki_connect
    from app.connect import fields
    deck = fields.surasura_deck(loaded, lang)
    if not deck or deck == mapping.deck:
        return mapping
    decks = None
    if not os.environ.get("SURASURA_NO_ANKI_SYNC"):
        try:                            # one call, never long (an episode's pick and its mine each ask)
            decks = anki_connect.invoke("deckNames", anki_connect.address(loaded), timeout=2)
        except anki_connect.AnkiError:
            decks = None
    return fields.for_run(mapping, loaded, lang, decks if isinstance(decks, list) else None)


# CARD-BUILD: each note type's fields as Anki last answered them, by (address, note type) — so a run while Anki is
# busy or closed keeps the card type the run before it made (the audio card by default: `fields.with_note_fields`)
_NOTE_FIELDS = {}


def _check_note_type(loaded, mapping, info=None):
    """The note type Anki Miner fills must take its mapping (the word field first): asked of Anki when it answers;
    when it doesn't, Anki Miner's own `check` asks again before it mines. `info`: Anki Miner's version answer (where
    it's set right: `fields.pointer`, A5F3). -> `mapping`, its sentence card's mark none when the note type has no
    field for it (BOOK-CARD: `fields.with_note_fields`), the audio card where the profile holds no type and the note
    type has its mark (CARD-BUILD) — Anki busy or closed: as the note type's fields were last answered."""
    from app import anki_connect
    from app.connect import fields
    if os.environ.get("SURASURA_NO_ANKI_SYNC"):
        return mapping
    url = anki_connect.address(loaded)
    known = (url, mapping.note_type)
    if not anki_connect.probe(url, timeout=2).get("ok"):
        return fields.with_note_fields(mapping, _NOTE_FIELDS.get(known))
    try:            # busy with a collection operation (the last episode's cards going in): asked again for a while
        model_fields = anki_connect.patient("modelFieldNames", url, modelName=mapping.note_type)
    except anki_connect.AnkiError as e:
        if e.kind != "action" or e.busy:
            return fields.with_note_fields(mapping, _NOTE_FIELDS.get(known))
            #                     busy, timed out, not answering: unknown, never a missing note type (2026-12-04:
            #                     Mine again's next episodes stopped on *no note type "Kiku"* with Kiku there) —
            #                     Anki Miner's own `check` asks again before it mines, as with Anki closed
        model_fields = None     # Anki's own answer: no such note type
    _NOTE_FIELDS.pop(known, None)   # (Anki answered: an older answer never stands in for a check that fails now)
    try:
        fields.check_note_type(mapping, model_fields, fields.pointer(info))
    except fields.NeedsYou as e:
        raise CliError("needs-you", e.message, ask=e.message, need="anki-miner-setup") from None
    _NOTE_FIELDS[known] = list(model_fields)
    return fields.with_note_fields(mapping, model_fields)


def pick(args):
    """The words of one subtitle to make cards from, each with its line (start + end), the words left out and why,
    and — given the video and an installed Anki Miner — the run file for its `--api mine` (P1.3 row 1.3.3). Writes
    only the run file, under local data (`connect/runs/<job>/`). Connect's book or text (Z-9, never on the command
    line: `reading`, the file Anki Miner reads): the words of the item's text (`file`), each with its sentence."""
    from app import cues
    from app.connect import pick as picking, runfile, sentences
    # DSA-CONNECT (G6): Connect's runner hands in one pick context a job (`context`, a dict; never on the command
    # line): what an episode's own pick reads once — settings, the tokenizer, the known test, the phrases, Anki
    # Miner's look-ups and the note type, the carded set, the learning view, the young words — is the same for every
    # other episode Best cuts a line from in that job (`runner._borrow`), so those picks read none of it again
    context = getattr(args, "context", None)
    kept = context if isinstance(context, dict) else {}
    if kept.get("job") != args.job or "loaded" not in kept:
        kept.clear()                    # another job's (or none yet): this pick reads its own
        kept.update(job=args.job, loaded=settings())
    loaded = kept["loaded"]
    lang = language(args, loaded)
    if kept.get("lang") != lang:
        require_set_up(lang)
        for name in [k for k in kept if k not in ("job", "loaded")]:
            del kept[name]
        kept["lang"] = lang
    # Kantan-MO: the list (Level) decides, and *Cards for every new word* (`connect_every_word`) adds the rest;
    # `--words` still names any of pick's modes
    from app import settings_manager
    mode = args.words or settings_manager.mine_mode(loaded, lang)
    allowed = None
    if mode == "word_list":
        # WL-3: *Your word list* decides, read live — every new word of the episode that is on the list now, a row of
        # the last Generate's or not (`pick`'s `allowed`); while the map can't match it (another language's run in
        # results/, none yet), the list as the last Generate read it: its rows (Generate picks by the list)
        live = _word_list_live(lang, loaded)
        mode, allowed = ("unknown", live.keys) if live is not None else ("list", None)
    if mode not in MINE_WORDS:
        raise CliError("bad-data", f"--words is {mode!r}: it must be list, unknown or i1.", need="mine-words-setting")
    if not os.path.isfile(args.file):
        raise CliError("bad-data", f"There's no subtitle at {args.file}.")
    if args.video is not None and not os.path.isfile(args.video):
        raise CliError("bad-data", f"There's no video at {args.video}.")
    job = _job_id(args)
    # Connect's pick (P3.3) hands in the re-plan's ranks (`listed`, as `made`: never on the command line): no list read
    listed = getattr(args, "listed", None)
    if listed is None:
        listed = _listed(args, lang)
    # Kantan-SD 6 (Connect's runner, never on the command line): the words a job cuts from this episode's lines though
    # it mines another (`runner._borrow`) — picked as a Best sentence's own job picked them, by name (the ledger's row
    # isn't read for it: these words are the job, DSA-CONNECT)
    only = getattr(args, "only", None)
    level_job = None if only else _level_job(args.job, lang)
    if only:
        from app.connect import level
        level_job = {"kind": "level", "source": level.BEST, "words": [tuple(key) for key in only]}
    places = listed                 # PRESTUDY-MINE: the whole list's places, also for a job naming a few of its words
    if level_job is not None:
        # P2.2, a level raise (HC-N38): the job names the newly listed words; only they go to Anki Miner, by the list
        from app.connect import level
        mode, listed = "list", (level.restrict(listed, level_job) if listed is not None else None)
    swap = None if level_job is not None else _swap_spec(args.job, lang)
    if swap is not None:
        mode, allowed = "unknown", None     # Kantan-SL: a swap's one word, whatever the list holds (`pick`'s `swap`)
    if mode == "list" and listed is None:
        raise CliError("not-set-up", f"There's no {lang} list yet: Generate first, then pick again.", language=lang)

    # The episode's words, read as a Generate reads them (the cue reader cleans TV captions as it does); Anki Miner is
    # handed the job's copy (row 1.3.2: reading rows and arrows off) — the same lines at the same times
    from app import caption_clean
    if "reading" not in kept:
        kept["reading"] = _reading(loaded, lang)
    tokenizer, script = kept["reading"]
    book = getattr(args, "reading", None)
    contract.emit_progress("reading the text" if book else "reading the subtitle", 0, 3)
    run_dir = os.path.join(_connect_folder(), "runs", job)
    try:
        if book:
            subtitle = None
            read, tokens = cues.reading(args.file, lang, script, tokenizer)
        else:
            # (another episode's copy in a folder of its own: two shows' subtitles can share one file name)
            aside = getattr(args, "aside", None)
            subtitle = caption_clean.copy_for(args.file, os.path.join(run_dir, aside) if aside else run_dir, lang)
            read = cues.read(args.file, lang)
    except (OSError, UnicodeDecodeError, ValueError) as e:
        raise CliError("bad-data", f"The {'text' if book else 'subtitle'} can't be read: {e}") from None
    if not book:
        tokens = cues.tokens(read, lang, script, tokenizer)
    if "known" not in kept:
        kept["known"] = (_known_test(lang, tokenizer, script), _phrase_set(loaded, lang))
    is_known, phrase_set = kept["known"]

    out = {"language": lang, "file": os.path.abspath(args.file), "subtitle": subtitle and os.path.abspath(subtitle),
           "mode": "word_list" if allowed is not None and mode == "unknown" else mode, "job": job, "run_file": None}
    setup = None
    if args.video is not None or book:
        contract.emit_progress("asking Anki Miner", 1, 3)
        # Connect's run hands in its set of look-ups (`held`, row 25: never on the command line)
        if "setup" not in kept:
            kept["setup"] = _anki_miner_setup(loaded, lang, run_dir, held=getattr(args, "held", None))
        setup = kept["setup"]
        if setup is None:
            out["skipped"] = "anki miner absent"

    contract.emit_progress("choosing the words and their lines", 2, 3)
    decks = tuple(d for d in (setup[2].deck, setup[2].own_deck) if d) if setup else ()
    if kept.get("carded", (None,))[0] != decks:         # (the decks it was read for: Anki Miner's, once set up)
        kept["carded"] = (decks, picking.carded(lang, loaded, list(decks)))
    keys, source = kept["carded"][1]
    # Connect's runner (P2.4): every word it has made a card for, whatever became of the card (G1.3-4: a card you
    # deleted is never made again unless you ask), counted as carded — never on the command line (no flag)
    keys = set(keys) | set(getattr(args, "made", None) or ())
    from app import analyzer
    # the one learning rule, with the list's own counts (Kantan-MA): a rare compound counts toward its free parts
    if "view" not in kept:
        kept["view"] = (analyzer.LearningView(*_counted(lang), known=is_known), sentences.young_weights(lang))
    view, young = kept["view"]
    # ONE-LINE (Sonic, 2026-12-17): the lines Connect's cards hold now, read once a job (the ledger's one query), and
    # this job's own picks as it picks ({line: its word}) — so `_borrow`'s picks in other episodes never give another
    # word a line it took (the word asked there may say its own line again)
    if "used" not in kept:
        from app.connect import ledger as ledger_mod
        kept["used"], kept["mine"] = ledger_mod.used_lines(lang, own=swap and (swap["word"], swap["reading"])), {}
    asked = {tuple(key) for key in only or ()}
    used = kept["used"] | {line for line, key in kept["mine"].items() if key not in asked}
    if "coming" not in kept:
        first, unlock = _card_order(loaded, lang)
        kept["coming"] = (coming_words(lang) if first else None, unlock)
    coming, unlock = kept["coming"] if swap is None else (None, False)     # (a swap is the learner's own press)
    units = None
    if book and setup is not None:      # CARD-SENT: what a book's card will really hold, as this Anki Miner cuts it
        from app.connect import book_units
        units = book_units.of(book, lang, getattr(args, "part", None), setup[0].get("app"))
    unheard = False
    if swap is not None and swap.get("pressed") and swap.get("at") is not None and getattr(args, "own_captions", False):
        # ONLINE-LINE: a pressed line of an online title is its card's whole text, over the time its video says it; said
        # otherwise there: no card, never the video's words in its place
        from app.connect import online
        heard = online.heard_at(read, lang, swap["line"], swap["at"], tokenizer)
        unheard = heard is None
        if heard is not None:
            try:
                subtitle = online.line_alone(subtitle, swap["line"], heard, os.path.join(run_dir, "line"))
                read = cues.read(subtitle, lang)
            except OSError as e:
                raise CliError("bad-data", f"The line picked couldn't be written for Anki Miner: {e}") from None
            tokens = cues.tokens(read, lang, script, tokenizer)
            out["subtitle"] = os.path.abspath(subtitle)
    chosen = {"words": [], "not_offered": [{
        "word": swap["word"], "reading": swap["reading"], "orth": swap["word"], "reason": "line-unheard",
        "why": picking.REASONS["line-unheard"]}]} if unheard else picking.pick(read, tokens, lang, is_known, mode=mode, listed=listed, carded=keys, carded_source=source,
                          allowed=allowed, units=units,
                          readable=view.readable if lang == "ja" else None,
                          ignore_names=bool((loaded.get("logic") or {}).get("ignore_names", False)),
                          send_grammar=bool(loaded.get("connect_send_grammar", True)),
                          skip_single=bool(loaded.get("exclude_single", True)), phrase_set=phrase_set,
                          # Tsu-U: Connect's pick hands in tsubasa's undetermined spans of a copy it had re-timed in
                          # parts (never on the command line): no card from a line inside one
                          unsure=getattr(args, "unsure", None) or (),
                          sentence_length=_sentence_length(loaded) if book else None,
                          view=view if lang == "ja" else None,
                          # Kantan-SD: the young words break a last tie; `never` (Swap's old card's sentence, never on
                          # the command line) is a line the word isn't cut from again; Kantan-SL: a swap's one word
                          # (its old card's lines join `never`)
                          young=young, never=getattr(args, "never", None), swap=swap,
                          # PRESTUDY-NEW: the words waiting for a look, held (never on the command line: Connect's)
                          waiting=getattr(args, "waiting", None), used=used,
                          coming=coming, places=places, unlock=unlock,
                          # the sentence choice (level >= 1): the score's lines of the words in this file, which the
                          # cut takes first (None at level 0: the cut's own rule)
                          ranked=lambda asked: sentences.lines_in(lang, asked, args.file, young=young))
    kept["mine"].update((sentences.norm_line(w["line_text"]), (w["word"], w["reading"])) for w in chosen["words"]
                        if w.get("line_text"))
    out.update(chosen, cards_from=source)
    if setup is not None:
        info, profile, mapping = setup
        named = info.get("features") or []
        out["anki_miner"] = {"app": info.get("app"), "features": named, "profile": profile}
        if not book:                    # a subtitle's words as its lines read once the profile's filter cleaned them
            chosen["words"][:] = runfile.through_filter(chosen["words"], runfile.read_line_filter(run_dir))
        for word in chosen["words"]:
            word["sent"] = runfile.entries(word, named)         # the names the run file carries (Z-2: one a word)
        if not chosen["words"]:
            out["skipped"] = "no words to make cards from"
        elif not only:      # (the runner writes the one run file of a job whose lines come from several episodes)
            if book:
                episode = runfile.reading_episode(f"{job}-1", book, runfile.word_requests(chosen["words"], named,
                                                                                         book=True),
                                                  tags=runfile.job_tag(job))
            else:
                episode = runfile.episode(f"{job}-1", args.video, subtitle,
                                          runfile.word_requests(chosen["words"], named, app=info.get("app")),
                                          tags=runfile.job_tag(job), features=named, language=lang)
            data = runfile.build(run_dir, lang, [episode], profile=profile,
                                 run_config=runfile.config(mapping, info.get("app"), named,
                                                           word_audio=runfile.word_audio_on(loaded, lang),
                                                           quiet=bool(book)))      # BOOK-CARD: no sound
            try:
                out["run_file"] = runfile.write(os.path.join(run_dir, "run-1.json"), data)
            except runfile.RunFileError as e:
                raise CliError("bad-data", f"The run file for Anki Miner couldn't be written: {e}") from None
    contract.emit_progress("done", 3, 3)
    return out
