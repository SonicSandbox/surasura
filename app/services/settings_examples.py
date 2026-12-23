"""Settings' example lines (the Settings revamp S6, BUILD-PLAN § 1.3): a few real lines for the pictures of *Which
length do you like most?*, *Which line goes on your card?* and *What are you practising?* — the learner's own once a
Generate has made the sentence table, the shipped lines (`app/assets/settings_examples/<lang>.json`, real lines from
`tests/Test Resources/<lang>/`) until then, and for any picture the library can't fill.

Qt-free; asked on a worker by the chapter that shows a line, the first time it is built — **never at Settings' open,
at Generate or at the start** (nothing here is imported by them).

What it reads, on a miss only (`examples`):
  the sentence table's head (`results/sentences.bin`: the list's rows and their places) · the blocks of the list's
  first `TOP_ROWS` rows that have lines (one file open, their groups decompressed) · the co-words' formulas (which
  other words of a line are still new when the word is taught: `sentence_score.known_at`, the score's own rule) · one
  read-only query of the library store for those lines' titles and kinds · the texts of the few lines chosen
  (`token_index.Store.some_texts`: only those sentences decoded).
Kept: `settings_examples_<lang>.json` in the local data folder (a few KB), keyed by the sentence table's and the plan
file's stamps (time, size) — a new Generate makes it stale and it is made again the next time a chapter asks; a
hit is two `stat`s and one small JSON read. In memory: the last answer per language (`_HELD`). Never exported, never
in settings.json.

A line: {"text", "word": [start, end] (the word, lit), "other": [[start, end], …] (another new word, amber), "others"
(how many other new words it holds), "title", "episode" (None when its name says none), "kind" (*Sentences from*'s,
None unknown), "sample" (a shipped line)}.
"""
import json
import os
import re
import threading

VERSION = 2                 # (2, S12: set phrases count as new; lines no picture shows skipped)
SIZES = {"short": (8, 20), "medium": (14, 30), "long": (24, 60)}    # the length tiles (r7; Medium the default)
# *What are you practising?*'s tiles and the kinds each draws its line from (`sentence_score.KINDS`); Balanced: any
FOCUS = {"speaking": ("drama", "movie", "youtube", "podcast"), "reading": ("book", "lightnovel", "text"),
         "anime": ("anime",)}
TOP_ROWS = 60               # the list's first rows read: the words a learner meets next (their blocks only)
TRIES = 4                   # the candidates a picture's texts are read for (a word the text spells otherwise: the next)
PLAN_FILE = "plan.json.gz"  # `analyzer.PLAN_FILE` (not imported: the analyzer is heavy; a test holds them equal)
RUN_STAMP_FILE = "run_signature.txt"    # `analyzer.RUN_STAMP_FILE` (the same: a table of another run is not read)
CARD_CHARS = 22             # the card line's pick: the length a line is nearest to (Medium's middle)
CARD_LEAST = 8              # a card line or a practicing line is at least this long (Short's low end)
LINE_LEAST, LINE_MOST = CARD_LEAST, max(high for _low, high in SIZES.values())    # the lines any picture may show
# A word worth lighting in a picture: two characters or more with a kanji / hanzi or katakana in them (a particle or a
# lone kana is a word of the list too, but says nothing as an example) — such words are asked first, the rest after
_WORDY = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\u30a1-\u30fa]")
_TIERS = {"highpriority", "lowpriority", "goalcontent", "graduated", "outside", "finished"}
_NUMBERED = re.compile(r"^(.*?)[\s._\-]*(?:ep(?:isode)?|e|第|#)?\s*(\d{1,4})\s*(?:話|集)?$", re.I)
_LOCK = threading.Lock()
_HELD = {}                  # language -> (key, examples)


def examples(language):
    """{"from": "library" | "sample", "length": {size: line}, "line": {"best": line, "nearest": line},
    "focus": {tile: line}} for `language` — every picture filled: the library's lines where it has them, the shipped
    ones (each `sample`) where it hasn't. Never raises."""
    try:
        key = _key(language)
    except Exception:
        key = None
    with _LOCK:
        held = _HELD.get(language)
        if held is not None and key is not None and held[0] == key:
            return held[1]
    own, hold = None, key is not None
    if key is not None:
        own = _read_kept(language, key)
        if own is None:
            read = {"ok": True}         # (cleared by a read that failed: a passing failure is never kept)
            try:
                own = _from_library(language, read)
            except Exception as e:      # noqa: BLE001 — a picture never breaks: the shipped lines
                _log(f"the library's lines not read ({language}): {type(e).__name__}: {e}")
                own, read["ok"] = {}, False
            if read["ok"]:
                _write_kept(language, key, own)
            hold = read["ok"]
    try:
        out = _merged(own or {}, shipped(language))
    except Exception:                   # (a kept file of another shape)
        out = _merged({}, shipped(language))
    if hold:                            # (a failed read held nowhere: the next ask reads again)
        with _LOCK:
            _HELD[language] = (key, out)
    return json.loads(json.dumps(out))  # a copy: no caller changes another's


def shipped(language):
    """The shipped lines of `language` (Japanese for a language with none), each `sample`."""
    for lang in (language, "ja"):
        # beside this package (from source, and frozen: app/assets sits under the bundle as here)
        path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets",
                            "settings_examples", f"{lang}.json")
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        return _tagged(data, True)
    return {"length": {}, "line": {}, "focus": {}}


def forget():
    """Drop what is held in memory (tests; a language's data moved)."""
    with _LOCK:
        _HELD.clear()


# --- the key, the kept file ------------------------------------------------------------------------------------- #
def _paths(language):
    from app.path_utils import get_user_file
    from app.sentence_table import TABLE_FILE
    results = get_user_file("results")
    return os.path.join(results, TABLE_FILE), os.path.join(results, PLAN_FILE)


def _key(language):
    """[VERSION, language, the table's and the plan's (time, size)] — None parts when a file is missing (no table:
    nothing of the library's, the key still says so, so a table that comes later is read)."""
    out = [VERSION, language]
    for path in _paths(language):
        try:
            st = os.stat(path)
            out.append([st.st_mtime_ns, st.st_size])
        except OSError:
            out.append(None)
    return out


def _kept_path(language):
    from app.path_utils import get_local_data_path
    return os.path.join(get_local_data_path(), f"settings_examples_{language}.json")


def _read_kept(language, key):
    try:
        with open(_kept_path(language), encoding="utf-8") as f:
            data = json.load(f)
        own = data.get("examples")
        if data.get("key") == key and isinstance(own, dict) and all(
                isinstance(g, dict) and all(isinstance(ln, dict) for ln in g.values()) for g in own.values()):
            return own
    except (OSError, ValueError, AttributeError):
        pass
    return None


def _write_kept(language, key, own):
    path = _kept_path(language)
    tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"key": key, "examples": own}, f, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception as e:              # noqa: BLE001 — not kept: read again next time
        _log(f"not kept ({language}): {e}")
        try:
            os.remove(tmp)
        except OSError:
            pass


def _log(text):
    try:
        from app import applog
        applog.log("settings", f"examples: {text}")
    except Exception:
        pass


# --- the library's lines ---------------------------------------------------------------------------------------- #
def _from_library(language, read=None):
    """{"length": …, "line": …, "focus": …} of the library's lines, each picture only when it found one ({} with no
    table, or a table of another run than the last Generate's). `read["ok"]` is cleared when a store couldn't be read
    (busy, offline): the answer is then not kept."""
    read = {} if read is None else read
    from app import sentence_table
    from app.path_utils import get_data_path
    table_path, _plan = _paths(language)
    try:
        with open(os.path.join(os.path.dirname(table_path), RUN_STAMP_FILE), encoding="utf-8") as f:
            run = f.read().strip() or None
    except OSError:
        run = None
    tab = sentence_table.open_table(table_path, language, run_signature=run)
    if tab is None:
        return {}
    keys, places = tab.head["keys"], tab.places()
    top = sorted((k for k in tab.head["rows"] if 0 <= places[k]), key=lambda k: places[k])[:TOP_ROWS]
    if not top:
        return {}
    lines = _lines(tab, top, places)
    root = get_data_path(language)
    sources = tab.sources()
    seen = {}

    def fresh(line):
        src = line["src"]
        if src not in seen:
            seen[src] = tab.as_read(src, root)
        return seen[src]

    kinds = _kinds(language, sources, {ln["src"] for ln in lines}, read)
    for ln in lines:
        ln["kind"] = kinds.get(ln["src"], (None, None))[0]
    # each picture's candidates, best first (a few: a line whose text spells its word otherwise is passed over)
    tries = {}
    for size, (low, high) in SIZES.items():
        middle = (low + high) / 2
        pool = sorted((ln for ln in lines if low <= ln["chars"] <= high),
                      key=lambda ln: (ln["plain"], ln["others"], abs(ln["chars"] - middle), ln["place"], ln["src"],
                                      ln["number"]))
        tries[("length", size)] = [{size: ln} for ln in _fresh_first(pool, fresh)]
    tries[("line",)] = [dict(zip(("best", "nearest"), pair)) for pair in _card_pairs(lines, fresh)]
    tries[("focus",)] = _focus(lines, fresh)
    chosen = [ln for group in tries.values() for picture in group for ln in picture.values()]
    texts = _texts(language, root, sources, chosen, read)
    out, used = {}, set()
    for (name, *_size), group in tries.items():
        for picture in group:
            made = {}
            for slot, ln in picture.items():
                text = texts.get((ln["src"], ln["number"]))
                word = _span(text, keys[ln["row"]][0], ln["starts"]) if text else None
                other = _others(text, [keys[o][0] for o in ln["other_rows"]], word) if word else []
                if word is None or (name == "line" and len(other) != ln["others"]) or \
                        (ln["src"], ln["number"]) in used:
                    break               # its word not where the table says, Nearest's amber word not found: the next
                title, episode = _title(str(sources[ln["src"]][0]), kinds.get(ln["src"], (None, None))[1])
                made[slot] = {"text": text, "word": word, "other": other, "others": ln["others"], "title": title,
                              "episode": episode, "kind": ln.get("kind"), "sample": False}
            else:
                out.setdefault(name, {}).update(made)
                used.update((ln["src"], ln["number"]) for ln in picture.values())
                break
    return out


def _fresh_first(pool, fresh):
    """The first `TRIES` of `pool` whose file is the one the Generate read."""
    out = []
    for ln in pool:
        if len(out) >= TRIES:
            break
        if fresh(ln):
            out.append(ln)
    return out


def _lines(tab, top, places):
    """The top rows' lines -> [{row, place, src, number, chars, starts, others, other_rows}] — a line over *Never
    longer than*, or one no picture shows (outside `LINE_LEAST`–`LINE_MOST`), left out; `others`: its co-words and set
    phrases still new when its word is taught (the score's `known_at` over the Generate's places, and its
    `new_phrase`), `other_rows`: the co-words' rows (a co-word that is no single row, or a phrase: counted, never lit)."""
    from app import sentence_score
    from app.sentence_table import OVER, _np
    np = _np()                          # (the one door: BLAS held to one thread)
    rows = len(tab.head["keys"])
    placed = np.full(rows + 1, sentence_score.BIG, np.int64)
    for k, at in enumerate(places):
        if at >= 0:
            placed[k] = int(at)
    formulas = tab.formulas()
    known = sentence_score.known_at(formulas, placed)
    own = np.asarray(formulas[0], np.int64)
    out = []
    for k, (cols, cow, phr) in tab.blocks(top).items():
        at = pat = 0
        for i in range(len(cols["src"])):
            n, m = int(cols["ncow"][i]), int(cols["nphr"][i])
            ids, crowd = cow[at:at + n], phr[pat:pat + m]
            at, pat = at + n, pat + m
            chars = int(cols["chars"][i])
            if int(cols["marks"][i]) & OVER or not LINE_LEAST <= chars <= LINE_MOST:
                continue                # (S12, S6 #4: a line no picture shows costs no co-word work)
            new = [int(c) for c in ids if known[c] >= places[k] and own[c] != k]
            # S12 (S6 #8): a set phrase not taught before the word is new too (the score's `new_phrase`)
            phrases = sum(1 for c in crowd if int(c) != k and placed[int(c)] >= places[k])
            out.append({"row": k, "place": places[k], "src": int(cols["src"][i]), "number": int(cols["number"][i]),
                        "chars": chars, "starts": int(cols["starts"][i]), "others": len(new) + phrases,
                        "other_rows": [int(own[c]) for c in new if 0 <= own[c] < rows]})
    keys = tab.head["keys"]
    wordy = {k: _wordy(keys[k][0]) for k in top}
    for ln in out:
        ln["plain"] = not wordy[ln["row"]]
    out.sort(key=lambda ln: (ln["plain"], ln["place"], ln["src"], ln["number"]))
    return out


def _wordy(lemma):
    return len(lemma) >= 2 and bool(_WORDY.search(lemma))


def _card_pairs(lines, fresh):
    """[(Best, Nearest)], at most `TRIES`, for the first words that have both: Best a line with no other new word,
    Nearest one from another file with exactly one more (lit amber) — the two tiles' difference in one look."""
    by_row = {}
    for ln in lines:
        by_row.setdefault(ln["row"], []).append(ln)
    near = lambda ln: (abs(ln["chars"] - CARD_CHARS), ln["src"], ln["number"])     # noqa: E731
    out = []
    for row in by_row:                  # (in `lines`' order: the words worth lighting first, then by place)
        long_enough = [ln for ln in by_row[row] if ln["chars"] >= CARD_LEAST]
        best = _fresh_first(sorted((ln for ln in long_enough if not ln["others"]), key=near), fresh)[:1]
        if not best:
            continue
        nearest = _fresh_first(sorted((ln for ln in long_enough if ln["others"] == 1 and ln["other_rows"]
                                       and ln["src"] != best[0]["src"]), key=near), fresh)[:1]
        if nearest:
            out.append((best[0], nearest[0]))
            if len(out) >= TRIES:
                break
    return out


def _focus(lines, fresh):
    """[{tile: line}], at most `TRIES`, for the first words whose lines come from two or more of the tiles' kinds
    (`FOCUS`): one line per tile it has, Balanced its cleanest line."""
    by_row = {}
    for ln in lines:
        by_row.setdefault(ln["row"], []).append(ln)
    tile_of = {kind: tile for tile, kinds in FOCUS.items() for kind in kinds}
    rank = lambda ln: (ln["others"], abs(ln["chars"] - CARD_CHARS), ln["src"], ln["number"])    # noqa: E731
    out = []
    for row in by_row:                  # (in `lines`' order: the words worth lighting first, then by place)
        tiles = {}
        for ln in sorted((ln for ln in by_row[row] if ln["chars"] >= CARD_LEAST), key=rank):
            tile = tile_of.get(ln["kind"])
            if tile is not None and tile not in tiles and fresh(ln):
                tiles[tile] = ln
        if len(tiles) >= 2:
            tiles["balanced"] = min(tiles.values(), key=rank)
            out.append(tiles)
            if len(out) >= TRIES:
                break
    return out


def _kinds(language, sources, srcs, read=None):
    """{src: (its title's kind, its title)} from the library store, one read-only query over those files; {} with no
    store. A title with no stored kind: the store's own guess (`connect.sentences._kinds`, *Sentences from*'s rule)."""
    if not srcs:
        return {}
    try:
        from app.connect import library
        from app.connect.sentences import _kinds as kinds_of, item_rows
        store = library.open_store(language, role="window")
    except Exception:
        return {}
    if store is None:
        return {}
    try:
        rel_of = {}
        for src in srcs:
            rel = str(sources[src][0])
            for form in (rel.replace("\\", "/"), rel.replace("/", "\\")):
                rel_of[form] = src
        rows = item_rows(store, [str(sources[src][0]) for src in srcs], titles=True)
        kind_of = kinds_of([row[:11] for row in rows])
        return {rel_of[row[1]]: (kind_of.get(row[4]), row[11]) for row in rows if row[1] in rel_of}
    except Exception as e:              # noqa: BLE001 — no kinds: Practising keeps its shipped lines
        _log(f"kinds not read ({language}): {type(e).__name__}: {e}")
        if read is not None:
            read["ok"] = False
        return {}
    finally:
        store.close()


def _texts(language, root, sources, chosen, read=None):
    """{(src, number): text} of the chosen lines, one token-store read (only those sentences decoded)."""
    if not chosen:
        return {}
    from app import token_index
    store = token_index.open_reader(language)
    if store is None:
        if read is not None:
            read["ok"] = False
        return {}
    try:
        asked, at = {}, {}
        for ln in chosen:
            rel = str(sources[ln["src"]][0])
            path = rel if os.path.isabs(rel) else os.path.join(root, "") + rel.replace("/", os.sep)
            asked.setdefault(path, []).append(ln["number"])
            at[(ln["src"], ln["number"])] = path
        got = store.some_texts({p: sorted(set(n)) for p, n in asked.items()})
    finally:
        store.close()
    out = {}
    for (src, number), path in at.items():
        text = ((got.get(path) or {}).get(number) or "").strip()
        if text:
            out[(src, number)] = text
    return out


def _title(rel, stored):
    """(its title, its episode): the store's title, else the folder it sits in (a tier's folder: the file's own name);
    the episode is the last number in the file's name (None: none)."""
    parts = [p for p in re.split(r"[\\/]", rel) if p]
    stem = os.path.splitext(parts[-1])[0] if parts else ""
    if stored and parts and stored in (parts[-1], stem):
        stored = None                   # a title the store named after the file: its name without the extension
    folder = parts[-2] if len(parts) >= 2 and parts[-2].lower() not in _TIERS else ""
    try:
        from app.episode_names import identity
        episode = identity(parts[-1] if parts else "", folder or None).episode
    except Exception:
        episode = None
    if stored or folder:
        return (stored or folder), episode if isinstance(episode, int) else None
    loose = _NUMBERED.match(stem)       # a loose file: its own name, split as *Show_ep03* / *Show 第3話*
    if loose and loose.group(1):
        return loose.group(1), int(loose.group(2))
    return stem, None


def _span(text, lemma, starts):
    """[start, end] of the word in `text`: from where the table says it starts (255: past, looked for), as far as the
    text keeps the lemma's spelling (傾げる in 傾げた: 傾げ); None when the text doesn't spell it so there."""
    from app.sentence_table import STARTS_PAST
    start = starts if 0 <= starts < STARTS_PAST and starts < len(text) else _find(text, lemma)
    n = 0
    while 0 <= start and n < len(lemma) and start + n < len(text) and text[start + n] == lemma[n]:
        n += 1
    return [start, start + n] if n else None    # (spelt otherwise there — a name's reading, kana for kanji: None)


def _others(text, lemmas, word):
    """[[start, end]] of the other new words found in `text` (their spelling as far as the text keeps it, two
    characters at least, or the whole of a shorter word), never over the word's span `word`."""
    out = []
    for lemma in lemmas:
        need = min(2, len(lemma))
        for n in range(len(lemma), need - 1, -1):
            at = text.find(lemma[:n])
            if at >= 0 and not (at < word[1] and word[0] < at + n):
                out.append([at, at + n])
                break
    return sorted(out)


def _find(text, lemma):
    for n in range(len(lemma), 0, -1):
        at = text.find(lemma[:n])
        if at >= 0:
            return at
    return -1


# --- merging ---------------------------------------------------------------------------------------------------- #
def _tagged(data, sample):
    out = {}
    for name in ("length", "line", "focus"):
        out[name] = {slot: dict(line, sample=sample) for slot, line in (data.get(name) or {}).items()
                     if isinstance(line, dict) and line.get("text")}
    return out


def _merged(own, ship):
    """The library's pictures, each whole (a card pair, a practising word: never one tile of each), the shipped ones
    for the rest."""
    out = {"from": "library" if own else "sample"}
    for name in ("length", "line", "focus"):
        mine = own.get(name) or {}
        if name == "length":
            out[name] = {size: mine.get(size) or ship[name].get(size) for size in SIZES if mine.get(size)
                         or ship[name].get(size)}
        else:
            out[name] = dict(mine) if mine else dict(ship[name])
    return out
