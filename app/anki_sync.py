"""Live Anki -> known words: the sync engine behind the Anki window and the dashboard's auto-sync.

Pure data, no tkinter, no tokenizer (the dashboard process imports this — spec I6). It talks to Anki
only through `app/anki_connect.py` and only ever READS from it (I7).

**Why no tokenizer:** the analyzer tokenizes every `dictForm` itself when it loads KnownWord.json and
also keeps the raw string as a known lemma (`analyzer.load_known_words`). So a synced entry's
`dictForm` is simply the word the field holds (`anki_match.card_word` for Japanese) — the user's own
spelling, no mis-tokenised isolated word.

The rules that make this safe to run silently in the background:

  * **Append-only.** A sync never removes or reorders an existing entry (D2/I3), and modifies one only to make
    it follow its card (KNOWN-COUNT, `_follow`: a card you suspended, swapped or edited withdraws the rows it no
    longer holds — kept, marked, put back when the card counts again). The only path that removes anything is the
    explicit `replace()`, which backs the file up to `.trash/` and verifies the copy byte-for-byte first (D12).
  * **Only studied notes count** (`-is:new`, D3) — the new-card backlog is exactly what Junban ranks.
  * **A file we cannot parse is never written** (I4). Every write is temp file + `os.replace` (I5).
  * **Delta by default.** The state file remembers the note ids already seen; only new ones are
    fetched — and, in the same request, those Anki says were edited since the last sync (its own
    `edited:n` search), so a card corrected after it was read is read again. A review is no edit.
    A word an edit took out is withdrawn while no other counted card holds it (`_follow`). Any change of
    decks/fields/url/suspended, or a KnownWord.json someone else rewrote (D4: its stat signature no
    longer matches the one we recorded AFTER our own write), makes the next run a full one —
    harmless, because appends are deduped.
"""

import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
import unicodedata
from collections import namedtuple
from dataclasses import dataclass, field
from datetime import datetime

from app import anki_connect
from app.anki_connect import AnkiError
from app.anki_utils import clean_field_html
from app.path_utils import decode_text, get_user_files_path, read_text
from app.token_index import kana_sentence_notes, kana_sentences_path, known_signature
from app.unicode_ranges import HAN, KANA

KNOWN_FILE = "KnownWord.json"
STATE_FILE = "anki_sync_state.json"
STATE_VERSION = 1
# Bump when a studied note's words would now be read differently: a state saved under another reading makes the next
# sync a full one, once (append-only: what was read before stays known). 2: a word field holding a sentence is read
# whole, as "Also read" reads one (`anki_match.holds_sentence`; was its first clause: でも、そんな気がする -> でも).
# Japanese only: Chinese read every line whole already. 3: a card written in kana alone keeps its sentence beside
# KnownWord.json (`_keep_sentences`, KANA-KNOWN: the known words read its word there), so the cards studied before are
# read once more for theirs.
READING_VERSION = 3
SOURCE = "AnkiConnect"
# The source of the words GraduatedList.txt held, merged once into KnownWord.json (app/graduated_merge.py): Replace
# keeps them.
GRADUATED_SOURCE = "GraduatedList"
GRADUATED_MARK = "graduated"        # an entry the merge raised to KNOWN: kept_graduated keeps it known too
# A word marked known by hand in Surasura (app/services/word_marks.py, Kotoba-K): Replace keeps it, as it keeps a past
# Graduate's word — the same kind of word, one the learner said they know.
MARKED_SOURCE = "Surasura"
NOT_KNOWN_FLAGS = "-flag:1 -flag:3"   # red (Ignore) and green (Swap): never known, suspended or not (the review loop)
TURNED = "notKnown"                   # an entry Still learning turned not known (`app/services/word_marks.py`)
KEPT_SOURCES = (GRADUATED_SOURCE, MARKED_SOURCE)
# The new-card backlog of the same decks (Junban_Backlog_Spec §5.2, WP-B7): the words waiting in Anki,
# so the report can mark them. Derived data — never the user's known words — and read-only on Anki.
BACKLOG_FILE = "anki_backlog.json"
# Bump when a note's entry would now be read differently: a backlog saved under another version is
# read again in full, once. 2: a field is read as its one word (`anki_match.card_word`: 「撒く」 -> 撒く).
# 3: in NFKC (ﾊﾞｼｯと -> バシッと). 4: a Japanese card in kana alone keeps its sentence (`_note_sentence`, Kyou-KN).
# 5: every other card keeps its sentence too, as text (`line`: the journey's "On your card" is that line, #808).
BACKLOG_VERSION = 5
# The note field a card's sentence is read from — Junban's (`modules/junban/connect.sentence_of`): a card written in
# kana alone is read in it (`anki_match.card_word_in_sentence`: まく in 水をまく is 撒く).
SENTENCE_FIELD = "Sentence"
# The young cards of the same decks (Piyo ぴよ, Sonic 2026-10-29): each studied card not yet mature, its word and its
# interval, so a practice round ranks the words still being learned first (`app/practice.py`) with Anki closed. Derived
# data, read-only on Anki; a version change reads every young note again.
YOUNG_FILE = "anki_young.json"
YOUNG_VERSION = 1
MATURE_DAYS = 21                    # Anki's own line: a card is mature from a 21-day interval

# analyzer.has_target_language, built from the same ranges (app/unicode_ranges.py) — importing the
# analyzer would load fugashi/pandas into the dashboard (I6). The copy this replaced stopped at U+9FAF,
# so a card whose word is written in CJK Extension B (𠮷, 𩸽) was dropped as "no Japanese".
_JA_TARGET_RE = re.compile(f'[{KANA}{HAN}]')  # Hiragana + Katakana + Kanji
_KANA_CHAR_RE = re.compile(f'[{KANA}]')
_HAN_CHAR_RE = re.compile(f'[{HAN}]')
_ZH_TARGET_RE = re.compile(f'[{HAN}]')        # any CJK ideograph

# The dashboard's auto-sync thread and the window's Sync button may overlap; one writer at a time.
_LOCK = threading.Lock()

# ...and across programs (P0.3 04 §2): KnownWord.json's read-modify-write holds `known-words-<lang>` (`app/locks.py`),
# taken here for every caller — the dashboard's sync, the Anki window, surasura-cli's known-sync — and by the
# known-words imports. Every caller runs on a worker, so it may wait this long for another program's write.
KNOWN_LOCK_WAIT = 10.0


def known_lock_name(language):
    return f"known-words-{language}"


def hold_known_words(language, verb, wait=None, on_wait=None, cancel=None):
    """KnownWord.json's lock for `verb` (a short user-facing phrase) -> (the held lock or None, a refusal or None).
    The refusal is a plain sentence naming the program that kept it. No lock (None, None) when this thread holds it
    already (the command line takes it first, to answer `busy`), or when it can't be used at all. `on_wait(holder)`,
    `cancel`: `locks.take`'s (called once when a wait begins; an event that ends the wait, refused)."""
    from app import locks
    name = known_lock_name(language)
    try:
        if locks.held_here(name):
            return None, None
        return locks.take(name, verb, wait=KNOWN_LOCK_WAIT if wait is None else wait, cancel=cancel,
                          on_wait=on_wait), None
    except locks.Busy as e:
        who = (e.holder or {}).get("verb") or "another Surasura program"
        return None, (f"Your known words are being updated by {who}. Nothing was changed: try again in a moment.",
                      e.holder)
    except Exception as e:
        print(f"Warning: the known-words lock can't be used ({e}).")
        return None, None


def _hold_known(language, mode):
    """`hold_known_words` for the sync -> (the held lock or None, a refusal `SyncResult` or None)."""
    held, refused = hold_known_words(language, "Anki known-words sync")
    if refused is None:
        return held, None
    return None, SyncResult(mode=mode, error=refused[0], busy=True, held_by=refused[1],
                            total_known=count_known(language))


@dataclass
class SyncResult:
    added: int = 0                 # rows appended (sync) / rows Anki gives the new file (replace), never a figure shown
    scanned: int = 0               # notes examined this run
    mode: str = "delta"            # "delta" | "full" | "replace" | "restore" | "dry-run"
    skipped_by_model: dict = field(default_factory=dict)   # {model_name: notes skipped (no usable field)}
    fields_by_model: dict = field(default_factory=dict)    # {model_name: [resolved field names]} ([] = unresolved)
    total_known: int = 0           # count_known() after the operation
    before: "int | None" = None    # sync: the same count before it (`moved`); None: not a sync that finished
    signed: "str | None" = field(default=None, repr=False, compare=False)   # sync: KnownWord.json's signature at its end
    # sync: rows follow their card (`_follow`): rows withdrawn this time, rows put back; `withdraw_undo`: the one-time
    # pass's stamp when it withdrew rows (the window's toast, with its Undo: `undo_withdrawn`), else None
    withdrawn: int = 0
    restored: int = 0
    withdraw_undo: "str | None" = None
    backup: "str | None" = None    # replace/restore: backup filename written
    error: "str | None" = None     # human-readable, shown in the UI verbatim; None on success
    busy: bool = False             # refused: another program held KnownWord.json (`held_by` is its record)
    held_by: "dict | None" = None
    # replace (and its dry run): Anki's words as every figure counts them (`known_figure`: a sentence is never a word);
    # what the new file keeps beside them, and its known total
    from_anki: int = 0
    kept_graduated: int = 0        # the old GraduatedList.txt's words (past Graduates), kept known
    dropped_ignored: int = 0       # the words dismissed (IGNORED entries) the new file drops: back on the list
    total_after: int = 0           # the known total the replace writes (`total_known`: the file now, for a dry run)
    changed: bool = False          # replace / restore with `expect`: the numbers moved since they were confirmed;
                                   # nothing was written (the numbers now are in this result)
    # sync: the notes it read (notesInfo), handed to the young cards' read beside it (`sync_all`) so a card studied
    # today isn't asked for twice; emptied there, never shown
    read: list = field(default_factory=list, repr=False, compare=False)
    # sync_all: the review loop's payoff (`review_loop.read`: {"sync", "known", "swap", "ignored"}), None when your
    # phone sent nothing this time — the window's *From your phone* toast, with its Undo
    loop: "dict | None" = field(default=None, compare=False)

    @property
    def moved(self):
        """How far the sync moved the known-words count (`known_figure`'s, the one every screen shows): up, down or 0;
        None for one that failed, a Replace or a Restore. The number a sync says: `added` counts the rows it wrote, a
        card's sentence among them."""
        return None if self.before is None or self.error else self.total_known - self.before


class _KnownFileError(Exception):
    """KnownWord.json exists but is not something we can safely append to."""


# --------------------------------------------------------------------------- #
# Paths and small file helpers
# --------------------------------------------------------------------------- #
def _known_path(language):
    return os.path.join(get_user_files_path(language), KNOWN_FILE)


def _state_path(language):
    return os.path.join(get_user_files_path(language), STATE_FILE)


def _now_iso():
    return datetime.now().isoformat(timespec="seconds")


def _atomic_write_bytes(path, data):
    """Temp file in the same folder, fsync, then os.replace — a reader never sees half a file."""
    folder = os.path.dirname(path)
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(5):            # a reader holding the file open refuses the replace for a moment (02 §8)
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if attempt == 4:
                    raise
                time.sleep(0.1)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _atomic_write_json(path, data, indent=2):
    _atomic_write_bytes(path, json.dumps(data, ensure_ascii=False, indent=indent).encode("utf-8"))


def _read_known_file(language, path=None):
    """(data, words) for the current KnownWord.json (or the one at `path`); (None, None) when it does not exist.
    Raises _KnownFileError when it exists but cannot be used — the caller must then write nothing."""
    path = path or _known_path(language)
    if not os.path.exists(path):
        return None, None
    try:
        # In the file's own encoding (path_utils.read_text) — a BOM or UTF-16 no longer refuses it —
        # strictly: this file is written back, so a byte no encoding reads stops the sync instead.
        data = json.loads(read_text(path, language, errors="strict"))
    except (OSError, ValueError, UnicodeDecodeError) as e:
        raise _KnownFileError(f"Your known words file could not be read, so nothing was changed "
                              f"({KNOWN_FILE}: {e}).")
    return _known_parts(data)


def _known_parts(data):
    """(data, words) of KnownWord.json's parsed `data`; raises _KnownFileError for a shape it doesn't know."""
    if isinstance(data, list):
        return data, data
    if isinstance(data, dict):
        words = data.get("words", [])
        if isinstance(words, list):
            return data, words
    raise _KnownFileError(f"Your known words file is not in a format Surasura recognises, so "
                          f"nothing was changed ({KNOWN_FILE}).")


_PLAIN = frozenset((str, int, float, bool, type(None)))
_ROWS = json.JSONEncoder(ensure_ascii=False, separators=(",\n      ", ": "))


def _known_bytes(data):
    """KnownWord.json's `data` as `json.dumps(data, ensure_ascii=False, indent=2)` writes it, byte for byte. With an
    indent, json writes in Python (~130 ms at 12,000 words); here its C encoder writes the word rows, 256 at a time
    (no call keeps Python's lock long), each row's own line breaks in the separator. A row that holds more than plain
    values (Still learning's), and any other shape of file, is json's own."""
    words = data.get("words") if isinstance(data, dict) else None
    if not isinstance(words, list) or not words or not all(type(key) is str for key in data):
        return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    rows = []
    for at in range(0, len(words), 256):
        some = words[at:at + 256]
        if all(type(e) is dict and e and _PLAIN.issuperset(map(type, e.values())) for e in some):
            # (a line break inside a word is written \\n, so this one is always between two rows)
            rows.append("{\n      " + _ROWS.encode(some)[2:-2].replace("},\n      {", "\n    },\n    {\n      ")
                        + "\n    }")
        else:
            rows += [json.dumps(e, ensure_ascii=False, indent=2).replace("\n", "\n    ") for e in some]
    parts = [json.dumps(key, ensure_ascii=False) + ": "
             + ("[\n    " + ",\n    ".join(rows) + "\n  ]" if value is words else
                json.dumps(value, ensure_ascii=False, indent=2).replace("\n", "\n  ")) for key, value in data.items()]
    return ("{\n  " + ",\n  ".join(parts) + "\n}").encode("utf-8")


class KnownFile:
    """KnownWord.json parsed once and handed down (DSA-SYNC, the DSA audit's G10): a known-words sync's every reader
    and writer — the sync itself, Known from Anki, the review loop's lists, its read-back and total, its Undo — read
    one parse of it (and one set of its known keys, `keys`) instead of each parsing it again (up to 9 a sync; ~0.05 s
    each at 9,000 words). Every `read` reads the file's bytes again (~1 ms) and parses only when they aren't the bytes
    it last parsed or wrote, so a write by anyone else between two reads (another program, the window's mark while
    the lock was let go) is always read, never written over; between a read and its write the known-words lock rules
    out every Surasura writer, as before. What it hands out is shared by its readers: none may change it in place
    (each writer builds new lists, as `_sync` does; a caller that adds to `keys` copies it first)."""

    def __init__(self, language, path=None):
        self.language = language
        self.path = path or _known_path(language)
        self._raw = self._parts = self._keys = None

    def read(self):
        """(data, words), as `_read_known_file` answers: (None, None) when there is no file; raises _KnownFileError
        when it exists but can't be used (the caller must then write nothing)."""
        if not os.path.exists(self.path):
            self._raw = self._parts = self._keys = None
            return None, None
        try:
            with open(self.path, "rb") as f:
                raw = f.read()
            if raw != self._raw:
                data = json.loads(decode_text(raw, self.language, "strict", name=os.path.basename(self.path)))
                self._parts, self._raw, self._keys = _known_parts(data), raw, None
        except (OSError, ValueError, UnicodeDecodeError) as e:
            raise _KnownFileError(f"Your known words file could not be read, so nothing was changed "
                                  f"({KNOWN_FILE}: {e}).")
        return self._parts

    def write(self, data):
        """`data` written whole (atomic, as `_atomic_write_json` writes it) and kept as the parse of what's there."""
        parts = _known_parts(data)                      # a shape it can't keep is refused before any write
        raw = _known_bytes(data)
        _atomic_write_bytes(self.path, raw)
        self._parts, self._raw, self._keys = parts, raw, None

    def keys(self):
        """`_known_keys` of the words `read` last answered (or `write` kept), worked out once for them: a frozenset."""
        if self._keys is None:
            self._keys = frozenset(_known_keys((self._parts or (None, None))[1] or []))
        return self._keys


def known_file_refusal(language, path=None):
    """Why a replacing import must write nothing over KnownWord.json (or the one at `path`): it exists but can't be
    read, so its past Graduates' words can't be kept and its known words can't be counted (AD2-1: the
    rule the .apkg merge follows). -> that plain sentence, or None (missing or usable)."""
    try:
        _read_known_file(language, path)
    except _KnownFileError as e:
        return str(e)
    return None


def _norm(term):
    return unicodedata.normalize("NFKC", str(term or "")).strip()


def _is_known(entry):
    """Same rule as analyzer.load_known_words."""
    return isinstance(entry, dict) and (entry.get("knownStatus", "") == "KNOWN"
                                        or entry.get("hasCard", 0) == 1)


def _known_keys(words):
    return {key for key in (_norm(w.get("dictForm")) for w in words if _is_known(w)) if key}


def count_known(language, path=None, known=None):
    """The known WORDS of KnownWord.json (or the one at `path`): every figure's one count (the footer, Settings › Known
    words, Stats, the Anki window, Your words; a sync's end: `SyncResult.total_known`) — `known_figure`'s total, the
    one owner: never `len` of the known keys, which counts sentence rows. 0 when the file is missing or unreadable.
    The answer is kept while the file's bytes and the record are the ones it was made from (`_COUNTED`): every
    Generate's end asks again, and parsing 9,000 words is one call that keeps Python's lock ~40 ms, the window with it.
    `known`: a caller's `KnownFile` of the file: its parse is the one counted while the file's bytes are still its."""
    file = path or _known_path(language)
    try:
        with open(file, "rb") as f:
            raw = f.read()
    except FileNotFoundError:
        return known_figure(language, [], path).total
    except OSError:
        return 0
    record = _own_record(language, path)                # (after the file: a sync's end writes the file, then the record)
    made_from = (language, hashlib.blake2b(raw).digest(), record and record[0])
    kept = _COUNTED.get(file)
    if kept is not None and kept[0] == made_from:
        return kept[1]
    try:
        _data, words = (known._parts if known is not None and known.path == file and known._raw == raw else
                        _known_parts(json.loads(decode_text(raw, language, "strict", name=os.path.basename(file)))))
    except (_KnownFileError, ValueError):               # (UnicodeDecodeError is a ValueError)
        return 0
    total = known_figure(language, words, path, record).total
    _COUNTED[file] = (made_from, total)
    return total


_COUNTED = {}                   # KnownWord.json's path -> ((language, its bytes' digest, the figure's record), the count)


# --- The known-words figure counts words, never sentences (KNOWN-COUNT; Sonic 2026-12-20) --------------------------- #
# A sentence an "Also read" field synced is a row of KnownWord.json the shape of a word's (it is there so Generate marks
# every word in it known: the i+1 premise), so counting rows counted each card twice. The figure is the distinct WORDS
# the known words hold: each word row once (a set phrase is one: 気が付く), and the words only the known sentences
# make known, each once — never the sentence row itself. Which row is a sentence: `anki_match.holds_sentence`, the
# sync's own rule for a word field holding one. A sentence's words are the lemmas `analyzer.load_known_words` reads
# it as (its tokens, set phrases, a joined word's pieces: what Generate marks known through it), less every word a
# word row already makes known; worked out by that read — the indexer's, after every sync, or a Generate's (tier 2) —
# and kept in the token store beside the known cache (`Store.cached_figure`). The count itself (tier 1) parses the file
# as it always did and reads that record: no tokenizer.
Figure = namedtuple("Figure", "total words sentence_words sentences fresh folded", defaults=(frozenset(),))
_SENTENCE_KEYS = {}             # (language, key) -> is that key a sentence (`_sentence_key`): the figure reads it often
_SENTENCE_KEYS_KEPT = 200000
# A row the sync wrote from a sentence — an "Also read" line, or a word field holding a sentence — carries this mark
# (its provenance: a fragment such as 日本や日本文化との接点は is no set phrase, whatever its shape); rows from before it
# are marked by the first pass over every studied card (`_stamp`). Unmarked rows go by their shape (`_sentence_key`).
SENTENCE = "sentence"


def _sentence_key(key, language):
    """Is the known row keyed `key` (its NFKC dictForm) a sentence rather than a word (`anki_match.holds_sentence`)?"""
    found = _SENTENCE_KEYS.get((language, key))
    if found is None:
        from app import anki_match
        try:
            found = bool(anki_match.holds_sentence(key, language))
        except Exception:
            found = False
        if len(_SENTENCE_KEYS) >= _SENTENCE_KEYS_KEPT:
            _SENTENCE_KEYS.clear()
        _SENTENCE_KEYS[(language, key)] = found
    return found


def marked_sentences(words):
    """The keys of the known rows of `words` the sync marked as from a sentence (`SENTENCE`)."""
    return {_norm(w.get("dictForm")) for w in words if _is_known(w) and w.get(SENTENCE)} - {""}


def figure_keys(words, language):
    """(the word rows' keys, the sentence rows' keys) of KnownWord.json's known `words`, each its NFKC dictForm: a
    sentence by its mark (`SENTENCE`) or its shape. One pass over the rows (the footer reads it often)."""
    keys, marked = set(), set()
    for w in words:
        if _is_known(w):
            key = _norm(w.get("dictForm"))
            if key:
                keys.add(key)
                if w.get(SENTENCE):
                    marked.add(key)
    sentences = marked | {key for key in keys - marked if _sentence_key(key, language)}
    return keys - sentences, sentences


def sentence_bare(key):
    """A sentence row's key without the punctuation around it: an Anki card's word field gives its sentence bare and
    its "Also read" field the same sentence with its stop (…ゼロに / …ゼロに。) — one sentence."""
    from app import anki_match
    return anki_match._bare(key).strip()


# --- One word written two ways counts once (Sonic, QUESTIONS § ~01:0x local, item 1) ----------------------------- #
# いじめ / 虐め and 近づく / 近付く are one word; 速い / 早い, 上手い / 旨い, 歳 / 年, 推す / 押す, 斬る / 切る are two, though
# JMdict files several of them in one entry (同訓異字). Two word rows are one word when all hold: (1) the same reading
# (the analyzer's, the longest its read gives the row); (2) one dictionary entry where the bundled JMdict has one
# (`anki_match._dictionary_entries`) — a kana form it lacks (いじめ) when its letters are the kanji form's reading; (3)
# they differ only in writing kanji or kana: one is kana alone, or the kanji of one are the other's, in order, with
# fewer written in kana (近づく / 近付く). Two forms with different kanji are never one. The figure only: Generate's
# known set is as it was. Japanese only (Chinese has no kana).
def _twin_shape(key):
    return bool(key) and all(_KANA_CHAR_RE.match(c) or _HAN_CHAR_RE.match(c) for c in key)


def _kanji_of(key):
    found = _KANJI_OF.get(key)
    if found is None:
        if len(_KANJI_OF) >= _SENTENCE_KEYS_KEPT:
            _KANJI_OF.clear()
        found = _KANJI_OF[key] = "".join(c for c in key if _HAN_CHAR_RE.match(c))
    return found


_KANJI_OF = {}                  # key -> its kanji, in order (`twins` asks each row's against many)


def _written_alike(a, b):
    """Rule (3): `a` and `b` differ only in which of their parts are written in kana."""
    if a == b:
        return False
    ka, kb = _kanji_of(a), _kanji_of(b)
    if not ka or not kb:
        return bool(ka or kb)               # one in kana alone (two in kana alone: no kanji to tell them by)
    short, long = (ka, kb) if len(ka) <= len(kb) else (kb, ka)
    rest = iter(long)
    return all(c in rest for c in short)    # (in order: 近 of 近付)


def _one_entry(a, b, reading_a, reading_b):
    """Rule (2): `a` and `b` are one JMdict entry (kanji spellings by their entries; a kana form by its reading's
    entries, or — a kana form JMdict lacks — by being the kanji form's reading). False when it can't be read."""
    from app import anki_match
    entries = anki_match._dictionary_entries()
    if entries is None:
        return False
    kanji, readings = entries
    if _kanji_of(a) and _kanji_of(b):
        return not kanji.get(a).isdisjoint(kanji.get(b))
    kana, kan, kan_reading = (a, b, reading_b) if not _kanji_of(a) else (b, a, reading_a)
    ids = kanji.get(kan)
    if not ids:
        return False
    kana = anki_match.fold_kana(kana)
    own = readings.get(kana)
    return not ids.isdisjoint(own) if own else kana in kan_reading


def _whole_readings(tuples):
    """The readings (in hiragana) of a row's whole: the longest its read gave it (its pieces' are shorter)."""
    from app import anki_match
    said = [r for _, r in tuples or () if isinstance(r, str) and r]
    if not said:
        return frozenset()
    most = max(len(r) for r in said)
    return frozenset(anki_match.fold_kana(r) for r in said if len(r) == most)


def twins(rows, language):
    """[[a word row's key, the key of the earlier row it is one word with], …] of `rows`, [(key, its (lemma,
    reading)s)] in the file's order (word rows only). A row joins a group only when it is one word with every row of
    it (みる never makes 見る and 観る one)."""
    if language != "ja":
        return []
    readings, groups, by_reading, out = {}, [], {}, []
    for key, tuples in rows:
        if not key or key in readings or not _twin_shape(key):
            continue
        said = readings[key] = _whole_readings(tuples)
        joined = None
        found = by_reading.get(next(iter(said)), ()) if len(said) == 1 else sorted(
            {id(g): g for r in said for g in by_reading.get(r, ())}.values(), key=lambda g: g[0][1])
        for group in found:             # (one reading: its groups are in the file's order already)
            if all(_written_alike(key, other) and _one_entry(key, other, said, readings[other])
                   for other, _ in group):
                joined = group
                break
        if joined is None:
            joined = []
            groups.append(joined)
            for r in said:
                by_reading.setdefault(r, []).append(joined)
        else:
            out.append([key, joined[0][0]])
        joined.append((key, len(readings)))
    return out


def twin_pairs(record):
    """The record's twins, [(folded, kept)], each two keys (a record of another shape: none)."""
    pairs = record.get("twins") if isinstance(record, dict) else None
    return [(p[0], p[1]) for p in pairs if isinstance(p, (list, tuple)) and len(p) == 2
            and isinstance(p[0], str) and isinstance(p[1], str) and p[0] != p[1]] if isinstance(pairs, list) else []


def _folded(record, word_keys):
    """The word keys the record's twins fold into an earlier word still known (`twins`)."""
    return frozenset(a for a, b in twin_pairs(record) if a in word_keys and b in word_keys)


def figure_record(rows, language, per_sentence=False):
    """The figure's record from one read of the known words: `rows`, [(a known row's NFKC dictForm, the lemmas the
    analyzer read it as, its `created`[, marked a sentence (`SENTENCE`)[, its (lemma, reading)s]])] in the file's order
    -> {"words": the words only sentence rows make known, "first": [[a sentence row's `created`, how many of them it
    was first to make known], …] (Stats' months: each such word from the first sentence that holds it; the file is
    append-only, so its order is the order they came), "only": those words themselves, a list beside each of "first"
    (`taught`: one that has become a word row since is counted there), "twins": the word rows that are one word with an
    earlier one (`twins`)}. A sentence row whose read gives nothing but itself is one word (an "Also read" line holding a word).
    `per_sentence`: also "own", {a sentence row's key: [the words only it makes known]} (CONNECT-IPLUS1: what a
    sentence taught that no word row and no other sentence holds)."""
    covered, sentences, word_rows = set(), [], []
    marked = {row[0] for row in rows if len(row) > 3 and row[3] and row[0]}
    for row in rows:
        key, lemmas, created = row[:3]
        if not key:
            continue
        if key in marked or _sentence_key(key, language):
            sentences.append((created, key, lemmas))
        else:
            covered.add(key)
            covered.update(_norm(lemma) for lemma in lemmas or ())
            word_rows.append((key, row[4] if len(row) > 4 else ()))
    only, first, listed, holders = set(), [], [], {}
    for created, key, lemmas in sentences:
        added = []
        words = {_norm(lemma) for lemma in lemmas or ()} - {""}
        own = words - {key} or words      # (a sentence's words, never itself — unless it is one word)
        for word in own:
            # (nor a lemma that is a sentence: a Chinese sentence converted to the run's script)
            if word in covered or not _has_target(word, language) or (word != key and _sentence_key(word, language)):
                continue
            if per_sentence:
                holders.setdefault(word, set()).add(key)
            if word in only:
                continue
            only.add(word)
            added.append(word)
        if added:
            first.append([created if isinstance(created, (str, int, float)) else None, len(added)])
            listed.append(added)
    record = {"words": len(only), "first": first, "only": listed, "twins": twins(word_rows, language)}
    if per_sentence:
        mine = {}
        for word, keys in holders.items():
            if len(keys) == 1:
                mine.setdefault(next(iter(keys)), []).append(word)
        record["own"] = {key: sorted(words) for key, words in mine.items()}
    return record


def taught(record, word_keys):
    """[(a sentence row's `created`, how many words it was first to make known), …] of the figure's record — less those
    that are word rows (`word_keys`) by now: a record waiting to be read again never counts a word twice (a synced card
    of a word an earlier sentence taught: up, then down again). A record from before "only": as it stands."""
    first = record.get("first") if isinstance(record, dict) else None
    if not isinstance(first, list):
        return []
    only = record.get("only")
    listed = isinstance(only, list) and len(only) == len(first) and all(isinstance(o, list) for o in only)
    out = []
    for i, row in enumerate(first):
        if not isinstance(row, (list, tuple)) or len(row) != 2 or not isinstance(row[1], int):
            continue
        n = sum(1 for word in only[i] if isinstance(word, str) and word not in word_keys) if listed else row[1]
        if n > 0:
            out.append((row[0], n))
    return out


def _own_record(language, path=None):
    """`token_index.known_figure_record` for the language's own KnownWord.json (`path`: None, or that file); None for
    another file, or before the first read."""
    own = _known_path(language)
    if path is None or os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(own)):
        try:
            from app import token_index
            return token_index.known_figure_record(language, own)
        except Exception:
            pass
    return None


def known_figure(language, words, path=None, record=False):
    """The known-words figure of KnownWord.json's `words` (parsed; the file at `path`, else the language's own):
    Figure(total, words: the word rows' words (twins once), sentence_words, sentences: sentence rows, fresh, folded:
    the word rows that are an earlier one's twin). The sentence words and twins are the record's (`figure_record`)
    from the last read of this language's own file — fresh while the file is the one it read, else as near as the last
    read (the indexer reads it again after a sync: until then the last read's, `taught`, never the word rows
    alone); none for another file, or before the first read. `record`: read already (`_own_record`)."""
    word_keys, sentence_keys = figure_keys(words, language)
    if record is False:
        record = _own_record(language, path)
    extra, fresh, folded = 0, record is not None and record[1], frozenset()
    if record is not None and isinstance(record[0], dict):
        folded = _folded(record[0], word_keys)
        if sentence_keys:
            extra = sum(n for _created, n in taught(record[0], word_keys))
    words_n = len(word_keys) - len(folded)
    return Figure(words_n + extra, words_n, extra, len(sentence_keys), fresh, folded)


# --------------------------------------------------------------------------- #
# State
# --------------------------------------------------------------------------- #
def _read_state(language, quarantine):
    path = _state_path(language)
    if not os.path.exists(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            state = json.load(f)
        if isinstance(state, dict):
            return state
    except (OSError, ValueError, UnicodeDecodeError):
        pass
    if quarantine:
        # The Junban/Reels precedent: keep the evidence, start clean. A full sync follows, which is
        # harmless because appends are deduped.
        try:
            os.replace(path, f"{path}.corrupt-{time.strftime('%Y%m%d%H%M%S')}")
        except OSError:
            pass
    return {}


def load_state(language):
    """The saved sync state, or {} when missing or corrupt. Keys: version, url, decks, fields, reading,
    include_suspended, note_ids, known_sig, last_sync (ISO), last_added (rows, never a figure shown:
    `moved_since_sync`), last_backup."""
    return _read_state(language, quarantine=False)


# The automatic sync runs at most this often (seconds). The dashboard counts its own presses; another program
# (surasura-cli known-sync) counts from the last sync on disk, so the limit holds across programs.
SYNC_EVERY = 300


def may_sync(language, settings, throttle=True, now=None):
    """May a sync of `language`'s known words start now? None when it may; else `(why, plain words)`. The gates the
    dashboard's automatic sync and `surasura-cli known-sync` share (P1.2), in order:

      * "off" — `SURASURA_NO_ANKI_SYNC` (the test suites, a developer's run): Anki is never reached;
      * "no-decks" — no decks chosen for this language in the Anki window;
      * "never-synced" — the FIRST sync is always the user's own "Sync now" (Anki_Known_Sync_Spec §5.6): the Anki
        window pre-picks every studied deck the moment it opens, and until the user has reviewed that pick and synced
        once, nothing may be read into their known words behind their back (appends can't be taken back);
      * "throttled" (only with `throttle`) — the last sync on disk is under SYNC_EVERY seconds old.
    """
    if os.environ.get("SURASURA_NO_ANKI_SYNC"):
        return "off", "Anki is switched off for this run (SURASURA_NO_ANKI_SYNC)."
    if not list(((settings or {}).get("anki_sync_decks") or {}).get(language) or []):
        return "no-decks", "Choose your Anki decks in Surasura's Anki window first."
    last = load_state(language).get("last_sync")
    if not last:
        return "never-synced", "Sync once from Surasura's Anki window first."
    if throttle:
        try:
            age = ((now or datetime.now()) - datetime.fromisoformat(str(last))).total_seconds()
        except ValueError:
            age = None
        if age is not None and 0 <= age < SYNC_EVERY:
            return "throttled", f"synced {int(age)} s ago"
    return None


def follow_known_write(language, before_sig):
    """A writer that only added or took its own entries of KnownWord.json (a word marked known by hand,
    `app/services/word_marks.py`) moves the sync's recorded signature with its write — when the state recorded the
    file as it was just before (`before_sig`), the sync's view of it still holds, so the next sync stays a delta
    instead of a full one (D4). Never raises: a state it can't write leaves the next sync a full one (harmless)."""
    try:
        state = _read_state(language, quarantine=False)
        if state and state.get("known_sig") == before_sig:
            state["known_sig"] = known_signature(_known_path(language))
            _save_state(language, state)
    except Exception as e:
        print(f"Warning: the sync's state didn't follow the known words' write ({e}).")


def moved_since_sync(language, total=None, state=None):
    """How far the last sync moved the known-words count, for whoever says it after the sync's own end (the bar's hover,
    the Anki window's *Last synced*): the count now (`total`, else read) less the count before that sync, so the words
    of a new sentence are in it once they are read. None when something else wrote KnownWord.json since (a word marked
    by hand is no sync's), or the state is from before this was kept."""
    before, signed = _moved(language) if state is None else (state.get("moved_from"), state.get("moved_sig"))
    if not isinstance(before, int) or signed != known_signature(_known_path(language)):
        return None
    return (count_known(language) if total is None else total) - before


_MOVED = {}                     # the state's path -> (its bytes' digest, its moved_from, its moved_sig)


def _moved(language):
    """(moved_from, moved_sig) of the state on disk, parsed only when its bytes aren't the ones last saved or read here
    (what each card holds makes it megabytes; asked after every mark): a sync by another program is always read."""
    path = _state_path(language)
    try:
        with open(path, "rb") as f:
            raw = f.read()
    except OSError:
        return None, None
    digest, kept = hashlib.blake2b(raw).digest(), _MOVED.get(path)
    if kept is None or kept[0] != digest:
        try:
            state = json.loads(raw.decode("utf-8"))
        except ValueError:
            state = None
        state = state if isinstance(state, dict) else {}
        kept = _MOVED[path] = (digest, state.get("moved_from"), state.get("moved_sig"))
    return kept[1:]


def _sign_moved(language, signed):
    """The rest of one sync (Known from Anki, the review loop) wrote KnownWord.json after `_sync` signed it (`signed`):
    its number covers that write too (`moved_since_sync`). With a state it can't write, no number is said later."""
    with _LOCK:
        held, refused = hold_known_words(language, "Anki known-words sync")
        if refused is not None:
            return
        try:
            state = _read_state(language, quarantine=False)
            if state.get("moved_sig") == signed:
                state["moved_sig"] = known_signature(_known_path(language))
                _save_state(language, state)
        except OSError as e:
            print(f"Anki sync: the last sync's number wasn't kept ({e}).")
        finally:
            if held is not None:
                held.release()


def _save_state(language, state):
    state = dict(state)
    state["version"] = STATE_VERSION
    path, raw = _state_path(language), json.dumps(state, ensure_ascii=False).encode("utf-8")
    _atomic_write_bytes(path, raw)                      # compact: it holds what each card holds
    _MOVED[path] = (hashlib.blake2b(raw).digest(), state.get("moved_from"), state.get("moved_sig"))


# --------------------------------------------------------------------------- #
# Queries
# --------------------------------------------------------------------------- #
def _clean_decks(decks):
    return [str(d) for d in (decks or []) if str(d or "").strip()]


def scope_query(decks, include_suspended=False):
    """'(deck:"A" OR deck:"B") -is:new [-is:suspended]'. `deck:"A"` includes A's subdecks. `include_suspended`: False
    (no suspended card), True (every studied one), or the search terms a suspended card must carry to count
    (`counted_suspended`: *Count as known in Anki*'s picks)."""
    terms = " OR ".join(f'deck:"{anki_connect.escape_query(d)}"' for d in _clean_decks(decks))
    query = f"({terms}) -is:new"
    if isinstance(include_suspended, str):
        return f"{query} (-is:suspended OR (is:suspended {include_suspended}))"
    return query if include_suspended else query + " -is:suspended"


def known_query(decks, include_suspended=False, settings=None):
    """The studied cards whose words count known (the sync and Replace): `scope_query`'s, never a card with the review
    loop's Ignore or Swap flag, suspended or not (red and green, `NOT_KNOWN_FLAGS`, unless the learner picked others on
    Settings' move cards — `known_signal.not_known_flags`, read from `settings`, else the saved settings; Kyou-LR,
    Kotoba-WS2's note b, Mado-LT). The decks' counts, note types and sentences keep `scope_query` (a deck of flagged
    cards is still a deck you study)."""
    try:
        from app.connect import known_signal
        if settings is None:
            from app import settings_manager
            settings = settings_manager.load_settings()
        never = " ".join(f"-{f}" for f in known_signal.not_known_flags(settings))
    except Exception as e:                      # the settings can't be read: the defaults, never a wider count
        print(f"The review loop's flags couldn't be read ({e}): red and green stay out of the known words.")
        never = NOT_KNOWN_FLAGS
    return f"{scope_query(decks, include_suspended)} {never}"


def counted_suspended(settings):
    """Which studied cards you suspended the known-words sync counts (Kotoba-WS2: *Count suspended cards as known*
    folded into *Count as known in Anki*; Sonic 2026-11-19) -> `scope_query`'s `include_suspended`: the search terms
    of a card in every state *Count as known in Anki* picks (default Suspended + Marked; never a card Surasura
    suspended, a leech, or one flagged red or green: `known_signal.carries`), or False — while Connect's signal reads
    every suspended card itself (`settings_manager.connect_on`: new ones too, with its offer and undo), or with
    nothing picked. One rule for the window's sync, the automatic one and `surasura-cli known-sync`."""
    from app import settings_manager
    if settings_manager.connect_on(settings):
        return False
    try:
        from app.connect import known_signal
        terms = known_signal.terms(settings)
        return known_signal.carries(terms, settings) if terms else False
    except Exception as e:                   # never a wider count than the picks: no suspended card, this time
        print(f"Anki sync: Count as known in Anki couldn't be read ({e}); suspended cards aren't counted.")
        return False


def _multi_found(url, queries):
    """One `multi` of findNotes; per-slot list of ids (a failed slot finds none)."""
    replies = anki_connect.multi([{"action": "findNotes", "params": {"query": q}} for q in queries], url)
    found = []
    for reply in list(replies) + [None] * (len(queries) - len(replies)):
        result = reply.get("result") if isinstance(reply, dict) and reply.get("error") is None else None
        found.append(result if isinstance(result, list) else [])
    return found


def _multi_ids(url, queries):
    """`_multi_found`, per-slot count of ids."""
    return [len(ids) for ids in _multi_found(url, queries)]


def _edited_days(since):
    """The n of Anki's `edited:n` that covers every edit since `since` (an ISO time): whole days back, plus one for
    Anki's day boundary. None without a usable `since` (a first read)."""
    try:
        elapsed = (datetime.now() - datetime.fromisoformat(str(since))).total_seconds()
    except (TypeError, ValueError):
        return None
    return int(max(0.0, elapsed) // 86400) + 2


def _ids_and_edits(url, query, since):
    """(the note ids `query` finds, those among them whose text was edited since `since`) in ONE request.

    The edits are Anki's own `edited:n` search: notes whose fields changed in the last n days — n whole
    days back to `since` (an ISO time) plus one for Anki's day boundary, so a day's edits are read again
    once more at most, harmlessly. A review never counts, only an edit. No usable `since` (a first read)
    asks the one question; an Anki too old for `edited:` fails the second slot, and no edits is the answer.
    Raises AnkiError as `find_notes` does when the first slot fails."""
    days = _edited_days(since)
    if days is None:
        return anki_connect.find_notes(url, query), set()
    replies = anki_connect.multi([{"action": "findNotes", "params": {"query": query}},
                                  {"action": "findNotes", "params": {"query": f"({query}) edited:{days}"}}], url)
    found, edits = (list(replies) + [None, None])[:2]
    if not isinstance(found, dict) or found.get("error") is not None or not isinstance(found.get("result"), list):
        error = found.get("error") if isinstance(found, dict) else None
        raise AnkiError(f"Anki could not search your decks: {error or 'no answer'}", kind="action")
    edited = edits.get("result") if isinstance(edits, dict) and edits.get("error") is None else None
    return anki_connect._int_ids(found["result"]), set(anki_connect._int_ids(edited or []))


def deck_study_counts(url, decks, include_suspended=False):
    """{deck: studied note count} in ONE request. Raises AnkiError (offline etc.)."""
    decks = _clean_decks(decks)
    if not decks:
        return {}
    counts = _multi_ids(url, [scope_query([d], include_suspended) for d in decks])
    return dict(zip(decks, counts))


def models_in_scope(url, decks, include_suspended=False, found=None):
    """{model_name: [field names in field order]} for the note types that have studied notes in the
    chosen decks. Three cheap requests: modelNames, one multi of findNotes, one multi of
    modelFieldNames. `found` (a dict): each note type's studied note ids kept in it, for `word_field_sentences`
    (the same search, never asked twice for one look). Raises AnkiError."""
    decks = _clean_decks(decks)
    if not decks:
        return {}
    names = anki_connect.invoke("modelNames", url)
    names = [str(n) for n in names] if isinstance(names, list) else []
    if not names:
        return {}
    scope = scope_query(decks, include_suspended)
    ids = _multi_found(url, [f'{scope} note:"{anki_connect.escape_query(m)}"' for m in names])
    used = [m for m, some in zip(names, ids) if some]
    if found is not None:
        found.update((m, some) for m, some in zip(names, ids) if some)
    replies = anki_connect.multi([{"action": "modelFieldNames", "params": {"modelName": m}}
                                  for m in used], url)
    out = {}
    for model, reply in zip(used, replies):
        result = reply.get("result") if isinstance(reply, dict) and reply.get("error") is None else None
        out[model] = [str(f) for f in result] if isinstance(result, list) else []
    return out


SENTENCE_SAMPLE = 10                # each note type's newest studied notes the Anki window looks at for sentences


def word_field_sentences(url, decks, include_suspended, fields, language, models=(), sample=SENTENCE_SAMPLE,
                         found=None):
    """[the note types (of `models`, those in scope) whose WORD field holds sentences] (`anki_match.holds_sentence`,
    read as `_terms_from_notes` reads it: every word in it known), sorted — a note type counts when most of its newest
    `sample` studied notes hold one. Two requests (one multi of findNotes, one notesInfo), one with `found`
    (`models_in_scope`'s ids of these note types, just read); [] when Anki can't answer:
    the window's line is only a word to the user, never a reason to fail its read."""
    from app import anki_match
    decks, models = _clean_decks(decks), [str(m) for m in models or ()]
    if not decks or not models:
        return []
    scope = scope_query(decks, include_suspended)
    try:
        per_model = ([found.get(m) or [] for m in models] if found is not None else
                     _multi_found(url, [f'{scope} note:"{anki_connect.escape_query(m)}"' for m in models]))
        ids = [i for some in per_model for i in sorted(anki_connect._int_ids(some))[-sample:]]
        notes = anki_connect.notes_info(url, ids) if ids else []
    except AnkiError:
        return []
    seen, held = {}, {}
    for note in notes:
        model = str(note.get("modelName", ""))
        note_fields = note.get("fields") if isinstance(note.get("fields"), dict) else {}
        word = word_field(sorted(note_fields, key=lambda name: _field_order(note_fields[name])), fields)
        if not word:
            continue
        value = note_fields.get(word[0])
        seen[model] = seen.get(model, 0) + 1
        if anki_match.holds_sentence(value.get("value", "") if isinstance(value, dict) else "", language):
            held[model] = held.get(model, 0) + 1
    return sorted(m for m, n in held.items() if 2 * n > seen[m])


def resolve_fields(model_fields, chosen):
    """Which of a note type's fields to read. `chosen == []` means Auto: the first field. Otherwise
    each chosen name present on the model (exact, then case-insensitive), in the chosen order.
    [] when none resolve — the caller skips and reports that note type."""
    model_fields = [str(f) for f in (model_fields or [])]
    chosen = [str(c) for c in (chosen or []) if str(c or "").strip()]
    if not chosen:
        return model_fields[:1]
    resolved = []
    for name in chosen:
        match = name if name in model_fields else next(
            (f for f in model_fields if f.lower() == name.lower()), None)
        if match is not None and match not in resolved:
            resolved.append(match)
    return resolved


def word_field(model_fields, chosen):
    """[the note type's WORD field] — `chosen[0]`, or Auto's first field when `chosen == []` — or [] when the note
    type lacks it. Roles go by the chosen index, never by position in `resolve_fields`' answer: where the word field
    is missing, the "Also read" field (`chosen[1]`) is still no word field."""
    return resolve_fields(model_fields, list(chosen or [])[:1])


# --------------------------------------------------------------------------- #
# Notes -> terms
# --------------------------------------------------------------------------- #
def _has_target(text, language):
    pattern = _ZH_TARGET_RE if language == "zh" else _JA_TARGET_RE
    return bool(pattern.search(text))


def _field_order(value):
    try:
        return int(value.get("order", 0)) if isinstance(value, dict) else 0
    except (TypeError, ValueError):
        return 0


def _terms_from_notes(notes, fields, language, result, newest=None, named=None, sentences=None, word_only=()):
    """[(term, note_id)] from notesInfo entries, in note order, deduped within the batch.
    Fills result.fields_by_model and result.skipped_by_model. `newest` (a dict): filled {term key: the newest note id
    naming it} — a word Still learning holds back counts from a note made after the mark, whichever note named it
    first (`_not_held`). `named` (a dict): filled {note id: [every term key it names]}, each note read with a usable
    field (none named: []) — what each studied card holds now (`_follow`: rows follow their card). `sentences` (a set):
    filled with the keys read from a sentence — an "Also read" line, or a word field holding one (`SENTENCE`, their
    provenance). A sentence a note gives twice, bare and with its stop (word field and "Also read"), is one term
    (`sentence_bare`). `word_only`: the note ids whose word counts and whose sentence doesn't yet (`_unstudied_swaps`'
    `worded`): the sentence goes into `named` alone."""
    from app import anki_match
    out = []
    seen, said, as_word = set(), set(), set()
    for note in notes:
        model = str(note.get("modelName", ""))
        note_fields = note.get("fields") if isinstance(note.get("fields"), dict) else {}
        # Field order is the `order` value, never dict order (spec gotcha 9).
        ordered = sorted(note_fields, key=lambda name: _field_order(note_fields[name]))
        resolved = resolve_fields(ordered, fields)
        result.fields_by_model.setdefault(model, resolved)
        holds = None
        if named is not None:
            try:
                holds = named.setdefault(int(note.get("noteId")), [])
            except (TypeError, ValueError):
                holds = None
        if not resolved:
            result.skipped_by_model[model] = result.skipped_by_model.get(model, 0) + 1
            continue
        only = bool(word_only) and _note_id(note) in word_only
        words = word_field(ordered, fields) if language == "ja" else []
        word_names = words if language == "ja" else word_field(ordered, fields)
        for name in resolved:
            value = note_fields.get(name)
            raw = value.get("value", "") if isinstance(value, dict) else ""
            # The Japanese WORD field: the one word it holds, read as Junban and the report read it
            # (`anki_match.card_word`): 撒く<br>まく and 撒く<div>まく</div> are 撒く — never 撒くまく, and never
            # まく, the reading on its second line, known as a word of its own. The "Also read" field, and
            # Chinese: one term per line — a sentence field marks every word of its sentence known (the analyzer
            # tokenizes each term); a <br> or a <div> between two lines parts them (in Japanese an opening <div>
            # too, as Anki writes a second line), never fuses them. A word field that holds a sentence
            # (`anki_match.holds_sentence`: でも、そんな気がする) is read as "Also read" reads one — never its first
            # clause alone (でも) — each line without the punctuation around it, as `card_word` reads a word: a word
            # typed with a stop (ありがとう！) is the entry it was (ありがとう), never a second one beside it.
            sentence = name in words and anki_match.holds_sentence(raw, "ja")
            if name in words and not sentence:
                lines = [anki_match.card_word(raw, "ja")]
            elif sentence:
                lines = [anki_match._bare(line.strip())
                         for line in clean_field_html(anki_match._LINE_TAG_RE.sub("\n", raw)).split("\n")]
            else:
                lines = clean_field_html(anki_match._LINE_TAG_RE.sub("\n", raw) if language == "ja" else raw).split("\n")
            from_sentence = sentence or name not in word_names
            for line in lines:
                term = line.strip()
                key = _norm(term)
                if not key or not _has_target(term, language):
                    continue
                if holds is not None and key not in holds:
                    holds.append(key)
                if only and from_sentence:
                    continue
                (said if from_sentence else as_word).add(key)
                if newest is not None:
                    try:
                        newest[key] = max(int(note.get("noteId")), newest.get(key, 0))
                    except (TypeError, ValueError):
                        pass
                once = ("\x00" + sentence_bare(key)) if from_sentence else key   # (a sentence never dedupes a word)
                if once in seen:
                    continue
                seen.add(once)
                out.append((term, note.get("noteId")))
    if sentences is not None:           # (a key some card gives as its word is a word: never marked a sentence)
        sentences.update(said - as_word)
    return out


def turned_since(words, known=None):
    """{word key: the newest time (ms) Still learning turned one of its entries not known} for every word none of whose
    entries is known now (`app/services/word_marks.py`). The sync never reads such a word known again from a note made
    before that time — the same card, or another older one whose sentence holds it (Kyou-LR, WL ⑦: it never re-reads
    as Known from the same card); a new card for it (a note made after) counts as any studied card does."""
    known = _known_keys(words) if known is None else known
    out = {}
    for w in words:
        mark = w.get(TURNED) if isinstance(w, dict) else None
        if not isinstance(mark, dict) or _is_known(w):
            continue
        key = _norm(w.get("dictForm"))
        try:
            ms = int(mark.get("ms"))
        except (TypeError, ValueError):
            continue
        if key and key not in known:
            out[key] = max(ms, out.get(key, 0))
    return out


def _turned(entry):
    """An entry Still learning turned not known (`app/services/word_marks.py`), not made known since."""
    return isinstance(entry, dict) and isinstance(entry.get(TURNED), dict) and not _is_known(entry)


def _swaps_in_place(language):
    """{note: (its word's key, its card or None, when it was written, ms)} for the cards Swap wrote a new sentence on
    (*Same card, new sentence*), whoever asked it: a flag, or ⇄ on the journey page. Swap's own record says
    (`swap.in_place_cards`; the swap queue holds only the flags'). {} when it can't be read."""
    try:
        from app.connect import ledger
        if not os.path.exists(ledger.path()):
            return {}
        from app.connect import swap
        return {n: (_norm(word), card, ms) for n, (word, card, ms) in swap.in_place_cards(language).items()}
    except Exception as e:
        print(f"Anki sync: the swaps couldn't be read ({e}).")
        return {}


def _unstudied_swaps(url, language, counted, studied=None):
    """A card swapped in place: its word counts at once when the card was studied before the swap (it still is that
    word's card, its reviews kept), its new sentence at the next review after the swap (SWAP-KNOWN; Sonic 2026-12-22).
    One never answered yet counts at its first review, word and sentence. -> (the notes of `counted` whose sentence
    waits for that review, {note: (word key, card or None, ms)} of those reviewed since, the same of the waiting ones
    whose word counts already). `studied` ({note: ms}): the swaps an earlier sync saw reviewed, never asked about
    again. One request, one more for the cards of those that name none (the journey's); Anki unable to say: they
    wait, word and sentence."""
    ask = {n: s for n, s in _swaps_in_place(language).items() if n in counted and (studied or {}).get(n) != s[2]}
    if not ask:
        return set(), {}, {}
    cards = {n: [s[1]] for n, s in ask.items() if s[1] is not None}
    try:
        unnamed = sorted(set(ask) - set(cards))
        for info in anki_connect.notes_info(url, unnamed) if unnamed else ():
            cards[_note_id(info)] = anki_connect._int_ids(info.get("cards") or ())
        log = anki_connect.invoke("getReviewsOfCards", url, cards=sorted({c for of in cards.values() for c in of}))
    except AnkiError as e:
        print(f"Anki sync: the swapped cards' reviews couldn't be read ({e}).")
        log = None
    log = log if isinstance(log, dict) else {}

    def last(note):                             # its newest answer, ms (ease 0 is a day set by hand or a reset: none)
        newest = None
        for card in cards.get(note, ()):
            lines = log.get(str(card))
            for r in lines if isinstance(lines, list) else ():
                try:
                    if int(r.get("ease") or 0) > 0:
                        newest = max(int(r["id"]), newest or 0)
                except (AttributeError, KeyError, TypeError, ValueError):
                    continue
        return newest
    answered = {n: last(n) for n in ask}
    # (a swap's `ms` is kept to the second: its own second is before it)
    done = {n: s for n, s in ask.items() if answered[n] is not None and answered[n] >= s[2] + 1000}
    waiting = set(ask) - set(done)
    return waiting, done, {n: ask[n] for n in waiting if answered[n] is not None}


def _studied(value):
    """The state's `swaps_studied` or `swaps_worded` ({note id: ms}) as {int: int}; {} when missing or not so."""
    try:
        return {int(n): int(ms) for n, ms in value.items()} if isinstance(value, dict) else {}
    except (TypeError, ValueError):
        return {}


def _let_go(held, reviewed, worded=None):
    """`held` (`turned_since`'s) without the words whose swapped card counts again (`_unstudied_swaps`): the Still
    learning from before the swap is over, one set after it stands. `reviewed` since: whoever set it (its flag, or the
    learner before a ⇄: as a new card's study ends it). `worded`, not reviewed since: only a flag's swap, which set it
    itself; a ⇄ (it names no card) takes no word back, so that Still learning is the learner's own: it waits for the
    review."""
    swaps = list(reviewed.values()) + [s for s in (worded or {}).values() if s[1] is not None]
    over = {key for key, _card, ms in swaps if key in held and held[key] < ms + 1000}
    return {k: ms for k, ms in held.items() if k not in over}


def _note_id(note):
    try:
        return int(note.get("noteId"))
    except (TypeError, ValueError):
        return None


def held_learning(path, language, words, newest=None, swaps=({}, {})):
    """Anki's Replace keeps Still learning (Kyou-LR, WL ⑦): the start-over never reads a word known again from a note
    made before the learner took it back (`turned_since` over the KnownWord.json at `path`), and the entries Still
    learning turned are carried over as they are, so the mark holds at every later sync. `newest`: the newest note
    naming each word (`_terms_from_notes`); `swaps`: the swapped cards reviewed since and those whose word counts
    already (`_let_go`). -> (the entries of `words` to write, those turned entries). A file missing or unreadable holds
    none."""
    try:
        data = json.loads(read_text(path, language, errors="strict"))
    except (OSError, ValueError, UnicodeDecodeError):
        return words, []
    current = data.get("words") if isinstance(data, dict) else data
    if not isinstance(current, list):
        return words, []
    current = [e for e in current if isinstance(e, dict)]
    held = _let_go(turned_since(current), *swaps)
    if not held:
        return words, []
    newest = newest or {}
    keep = []
    for w in words:
        key = _norm(w.get("dictForm"))
        if key in held:
            note_id = newest.get(key, w.get("ankiNoteId"))
            if _made_before(note_id, held[key]):
                continue
            w = dict(w, ankiNoteId=note_id)             # the new card that makes it known again
        keep.append(w)
    again = {_norm(w.get("dictForm")) for w in keep if _is_known(w)}
    return keep, [e for e in current if _turned(e) and _norm(e.get("dictForm")) in held.keys() - again]


def _not_held(terms, newest, held):
    """`terms` without those Still learning holds back (`turned_since`'s `held`): a held word counts only from a note
    made after the mark — its newest note (`newest`, `_terms_from_notes`), which the entry then names."""
    out = []
    for term, note_id in terms:
        ms = held.get(_norm(term))
        if ms is not None:
            note_id = newest.get(_norm(term), note_id)
            if _made_before(note_id, ms):
                continue
        out.append((term, note_id))
    return out


def _made_before(note_id, ms):
    """Was the note made before `ms` (Anki's note id is its creation time in ms)? A note without an id counts as old."""
    if ms is None:
        return False
    try:
        return int(note_id) <= ms
    except (TypeError, ValueError):
        return True


def _entry(term, note_id, language, now, sentence=False):
    # `created` is the date the word became known (*Your words*, newest first; `recently_known` read it). Still
    # learning, then known again, needs no other date: a new card's sync or a fresh Known move appends a new entry
    # (its own `created`), and clearing the mark puts the same entry back as it was (known since then).
    entry = {"dictForm": term, "secondary": "", "partOfSpeech": "", "language": language,
             "knownStatus": "KNOWN", "hasCard": 1, "tracked": 0,
             "created": now, "mod": now, "isModern": 1, "source": SOURCE}
    try:
        entry["ankiNoteId"] = int(note_id)
    except (TypeError, ValueError):
        pass
    if sentence:
        entry[SENTENCE] = 1
    return entry


def _stamp(words, sentences):
    """The first pass marks the rows the sync wrote before `SENTENCE` came, whose key a studied card holds as a
    sentence (`sentences`, read from every studied card) -> (the rows, how many it marked)."""
    out, n = [], 0
    for w in words:
        if (isinstance(w, dict) and w.get("source") == SOURCE and _is_known(w) and not w.get(SENTENCE)
                and _norm(w.get("dictForm")) in sentences):
            w = dict(w)
            w[SENTENCE] = 1
            n += 1
        out.append(w)
    return out, n


def _new_sentence(term, words, language, sentences, bare):
    """Is `term` a sentence a known sentence row already holds but for the punctuation around it (…ゼロに / …ゼロに。)?
    Never a word row: はい。 on an "Also read" line is a sentence of its own beside the word はい. `bare` (a dict):
    {"keys": the known sentence rows' bare forms}, made at the first ask."""
    key = _norm(term)
    if key not in sentences:
        return False
    if "keys" not in bare:
        bare["keys"] = {sentence_bare(k) for k in figure_keys(words, language)[1]}
    return sentence_bare(key) in bare["keys"]


def _fresh_file(words):
    return {"exportDate": _now_iso(), "source": SOURCE, "statistics": {}, "words": words}


# --- Rows follow their card (KNOWN-COUNT; Sonic 2026-12-20, QUESTIONS.md § ~01:0x) ---------------------------------- #
# A studied card's word and every word of its sentence count known (the i+1 premise). His marks in Anki take that back:
# a plain suspend (no flag) = a bad sentence / not i+1 -> the card's rows withdrawn, even rows synced before he
# suspended it; the review loop's Swap flag (green, suspended or not: green wins) -> its rows withdrawn (its word is
# Still learning already; the swapped-in sentence counts once studied); a card whose text was edited -> the rows it no
# longer holds (its old sentence) withdrawn. A row is withdrawn only while no counted card holds its word or sentence
# (the state's `note_terms`: what each counted card holds, read as the sync reads it), and kept in the file, turned not
# known as Still learning turns one (`knownStatus` WITHDRAWN, `hasCard` 0, what it was under `withdrawn` with why and
# when), so every reader — older versions too — reads it as not known; any counted card holding it again (un-suspend,
# un-flag) puts it back as it was. Never withdrawn: a row another source wrote, Count as known in Anki's (`knownBy`),
# one the pass's Undo kept (`withdrawKept`), one whose card was deleted or left the decks (append-only, as before), a
# card Surasura suspended, a leech, or one carrying Count as known in Anki's signal. The first time (no `withdraw_pass`
# in the state: today's stale rows) KnownWord.json is backed up first (`path_utils.backup_to_trash`) and the pass has
# one Undo (`undo_withdrawn`).
WITHDRAWN = "withdrawn"
WITHDRAWN_STATUS = "WITHDRAWN"
# The state's part of it: what each counted card holds; the pass made; the cards no longer counted that Anki said
# carry no mark of his (deleted, out of the decks, Surasura's or Anki's suspension): never asked again
_FOLLOW_STATE = ("note_terms", "withdraw_pass", "unmarked", "sentence_pass", "swaps_studied", "swaps_worded")
WITHDRAW_KEPT = "withdrawKept"
PASS_ROW = "pass"               # in a row's `withdrawn`: the one-time pass withdrew it (its Undo's rows)
SUSPENDED, SWAPPED, EDITED, DELETED = "suspended", "swap", "edited", "deleted"
_EXISTS_CHUNK = 500             # note ids per `nid:` search (`_marked_in_anki`: a deleted card is one Anki no longer has)


def _withdrawn(entry):
    """A row the sync withdrew (its card suspended, swapped or edited), not made known since."""
    return isinstance(entry, dict) and isinstance(entry.get(WITHDRAWN), dict) and not _is_known(entry)


def _withdraw(entry, why, now):
    """`entry` withdrawn (`why`: SUSPENDED · SWAPPED · EDITED), what it was kept under WITHDRAWN."""
    was = {k: entry[k] for k in ("knownStatus", "hasCard") if k in entry}
    return dict(entry, knownStatus=WITHDRAWN_STATUS, hasCard=0, **{WITHDRAWN: {"why": why, "at": now, "was": was}})


def _restored(entry, note_id=None):
    """A withdrawn row put back as it was (`note_id`: the counted card that holds it now)."""
    was = (entry.get(WITHDRAWN) or {}).get("was")
    out = {k: v for k, v in entry.items() if k not in (WITHDRAWN, "knownStatus", "hasCard")}
    out.update(was if isinstance(was, dict) and was else {"knownStatus": "KNOWN", "hasCard": 1})
    if note_id is not None:
        out["ankiNoteId"] = int(note_id)
    return out


def _note_terms(value):
    """The state's `note_terms` ({note id: [term keys]}) as {int: [str]}; {} when missing or not that shape."""
    out = {}
    for note_id, keys in (value.items() if isinstance(value, dict) else ()):
        try:
            out[int(note_id)] = [str(k) for k in keys] if isinstance(keys, list) else []
        except (TypeError, ValueError):
            continue
    return out


def _open_profile(url):
    """The name of the Anki profile open now, or None when Anki doesn't say (one request); raises AnkiError when Anki
    is gone or busy (a profile being switched)."""
    try:
        name = anki_connect.invoke("getActiveProfile", url, timeout=5)
    except AnkiError as e:
        if e.kind == "offline" or e.busy:
            raise
        return None
    return name if isinstance(name, str) and name else None


def _profile_now(url):
    """`_open_profile`, None when Anki is gone or busy too: asked again at the next sync."""
    try:
        return _open_profile(url)
    except AnkiError:
        return None


def _marked_in_anki(url, decks, settings, ids):
    """{note id: why} for those of `ids` (notes no longer counted) the learner marked in Anki: SWAPPED (the review
    loop's Swap flag, suspended or not: green wins), SUSPENDED (suspended, no flag; never a card Surasura suspended,
    a leech, or one carrying Count as known in Anki's signal, `known_signal.carries`) or DELETED (a note Anki no longer
    has; one only out of the decks is kept). One request; raises AnkiError when Anki couldn't answer one of its
    searches (then nothing is withdrawn)."""
    from app.connect import known_signal, review_loop
    if settings is None:
        from app import settings_manager
        settings = settings_manager.load_settings()
    scope = scope_query(decks, True)
    swap = review_loop.move_flags(settings)[review_loop.SWAP]
    tags = " ".join(t for t in known_signal._never(settings) if t.startswith("-tag:"))
    queries = [f"{scope} flag:{swap}", f"{scope} is:suspended flag:0 {tags}"]
    terms = known_signal.terms(settings)
    if terms:
        queries.append(f"{scope} {known_signal.carries(terms, settings)}")
    asked = sorted(set(ids))
    chunks = [asked[at:at + _EXISTS_CHUNK] for at in range(0, len(asked), _EXISTS_CHUNK)]
    queries += ["nid:" + ",".join(str(n) for n in chunk) for chunk in chunks]
    replies = list(anki_connect.multi([{"action": "findNotes", "params": {"query": q}} for q in queries], url))
    found = []
    for reply in replies + [None] * (len(queries) - len(replies)):
        result = reply.get("result") if isinstance(reply, dict) and reply.get("error") is None else None
        if not isinstance(result, list):
            raise AnkiError("Anki could not say which cards you suspended or swapped", kind="action")
        found.append(set(anki_connect._int_ids(result)))
    swapped = found[0]
    plain = found[1] - swapped - (found[2] if terms else set())
    exists = set().union(*found[len(found) - len(chunks):]) if chunks else set()
    ids = set(ids)
    out = {n: DELETED for n in ids - exists}
    out.update({n: SUSPENDED for n in plain & ids})
    out.update({n: SWAPPED for n in swapped & ids})
    return out


def _follow(words, note_terms, reread, may_edit, newest, held, now, ask, withdraw=True, unmarked=(), waiting=(),
            waiting_words=()):
    """Rows follow their card: `words` (KnownWord.json's) -> (the words to write, rows withdrawn, rows put back, the
    keys put back, the notes no longer counted Anki said carry no mark). `note_terms` {counted note: the keys it
    holds}; `reread`: the notes read this time (an EDITED row's card was read again, `may_edit`: under the fields and
    reading its rows were read with); `newest` {key: the newest note naming it}; `held`: Still learning's
    (`turned_since`): a word held back is put back only from a note made after the mark. `ask(note ids)` -> {note id:
    why} for notes no longer counted (`_marked_in_anki`), None when Anki couldn't say; a note in `unmarked` is never
    asked again. `withdraw` False (a read that missed a counted card): rows are only put back. `waiting`: the notes
    swapped in place, not reviewed since (`_unstudied_swaps`): they keep the rows they hold and put none back but
    `waiting_words`, the word keys of those studied before the swap."""
    live, counts = set(), set(waiting_words)
    for n, keys in note_terms.items():
        live.update(keys)
        if n not in waiting:
            counts.update(keys)
    back, maybe = {}, {}
    for i, e in enumerate(words):
        if not isinstance(e, dict):
            continue
        key = _norm(e.get("dictForm"))
        if not key:
            continue
        if _withdrawn(e):                       # a counted card holds it again (Still learning's mark still holds)
            if key in counts and not (key in held and _made_before(newest.get(key), held[key])):
                back[i] = key
            continue
        if (key in live or not _is_known(e) or e.get("source") != SOURCE or e.get("knownBy")
                or e.get(WITHDRAW_KEPT)):
            continue
        try:
            maybe[i] = int(e.get("ankiNoteId"))
        except (TypeError, ValueError):
            continue
    why, unmarked = {}, set(unmarked)
    gone = {n for n in maybe.values() if n not in note_terms} if withdraw else set()
    unmarked &= gone
    if gone - unmarked:
        answer = ask(gone - unmarked)
        if answer is not None:
            unmarked |= gone - unmarked - set(answer)
            why = dict(answer)
    if not withdraw:
        maybe = {}
    elif may_edit:
        why.update({n: EDITED for n in maybe.values() if n in note_terms and n in reread})
    out, withdrew = list(words), 0
    for i, note_id in maybe.items():
        if why.get(note_id):
            out[i] = _withdraw(words[i], why[note_id], now)
            withdrew += 1
    for i, key in back.items():
        out[i] = _restored(words[i], newest.get(key))
    return out, withdrew, len(back), set(back.values()), unmarked


def undo_withdrawn(language, at):
    """The one-time pass's Undo (the window's toast): every row it withdrew (its `withdrawn` stamped `at`) put back as
    it was and kept from now on (`withdrawKept`: never withdrawn again). Under the known-words lock; the next sync stays
    a delta (`follow_known_write`). -> how many came back, or None when the file couldn't be read or was held."""
    with _LOCK:
        held, refused = hold_known_words(language, "the known words' Undo")
        if refused is not None:
            return None
        try:
            file = KnownFile(language)
            try:
                data, words = file.read()
            except _KnownFileError as e:
                print(f"Anki sync: the Undo changed nothing ({e})")
                return None
            now, out, back = _now_iso(), [], 0
            for e in words or []:
                mark = e.get(WITHDRAWN) if isinstance(e, dict) else None
                if _withdrawn(e) and isinstance(mark, dict) and mark.get("at") == at and mark.get(PASS_ROW):
                    e = dict(_restored(e), **{WITHDRAW_KEPT: {"at": now}})
                    back += 1
                out.append(e)
            if back:
                before_sig = known_signature(file.path)
                file.write(out if isinstance(data, list) else dict(data, words=out))
                follow_known_write(language, before_sig)
            return back
        finally:
            if held is not None:
                held.release()


# --------------------------------------------------------------------------- #
# Sync (append-only)
# --------------------------------------------------------------------------- #
def sync(language, url, decks, fields, include_suspended=False, full=False, settings=None, known=None):
    """Append the words of newly studied notes to KnownWord.json. Never raises; errors come back in
    `SyncResult.error` with nothing written. `settings`: for the review loop's flags (`known_query`; None: the saved
    settings). `known`: the `KnownFile` the rest of the sync reads after it (`sync_all`)."""
    with _LOCK:
        held, refused = _hold_known(language, "full" if full else "delta")
        if refused is not None:
            return refused
        try:
            return _sync(language, url or anki_connect.DEFAULT_URL, _clean_decks(decks),
                         [str(f) for f in (fields or [])], _suspended_value(include_suspended), full, settings,
                         known)
        except AnkiError as e:
            return SyncResult(mode="full" if full else "delta", error=str(e),
                              total_known=count_known(language))
        except OSError as e:
            return SyncResult(mode="full" if full else "delta",
                              error=f"Could not save your known words: {e}",
                              total_known=count_known(language))
        finally:
            if held is not None:
                held.release()


def _sync(language, url, decks, fields, include_suspended, full, settings=None, known=None):
    if not decks:
        return SyncResult(mode="full" if full else "delta", error="Choose at least one deck first.",
                          total_known=count_known(language))

    state = _read_state(language, quarantine=True)
    known_path = _known_path(language)
    changed = (not state
               or state.get("url") != url
               or sorted(state.get("decks") or []) != sorted(decks)
               or list(state.get("fields") or []) != fields
               or _suspended_value(state.get("include_suspended")) != include_suspended
               or (language == "ja" and state.get("reading", 1) != READING_VERSION)
               or state.get("known_sig") != known_signature(known_path))
    full = bool(full or changed)
    result = SyncResult(mode="full" if full else "delta")

    query = known_query(decks, include_suspended, settings)
    # A delta asks, in one request, for the studied notes and for those edited since the last sync — an edited
    # card's text is read again (its new words are appended; a row the edit took out is withdrawn: `_follow`).
    note_ids, edited = ((anki_connect.find_notes(url, query), set()) if full
                        else _ids_and_edits(url, query, state.get("last_sync")))
    seen = set() if full else set(_int_list(state.get("note_ids")))
    # What each counted card holds (rows follow their card, `_follow`): a note the state doesn't hold yet is read too
    # (the first sync since: every studied note once).
    # (the sentence mark's pass, `_stamp`, reads every studied note once: what each holds as a word or a sentence)
    before = {} if full or not state.get("sentence_pass") else _note_terms(state.get("note_terms"))
    counted = set(note_ids)
    # A card swapped in place: its word counts at once if it was studied, its new sentence from its next review (read
    # again at each); a full sync asks about every one again.
    studied = {} if full else _studied(state.get("swaps_studied"))
    word_read = {} if full else _studied(state.get("swaps_worded"))
    waiting, reviewed, worded = _unstudied_swaps(url, language, counted, studied)
    todo = [n for n in note_ids if n not in seen or n in edited or n not in before or n in reviewed
            or (n in worded and word_read.get(n) != worded[n][2])]
    notes = anki_connect.notes_info(url, todo)
    result.scanned = len(notes)
    result.read = notes
    newest, named, sentences = {}, {}, set()
    none_yet = waiting - set(worded)
    terms = _terms_from_notes([n for n in notes if _note_id(n) not in none_yet] if none_yet else notes, fields,
                              language, result, newest, named, sentences, worded)
    if none_yet:                               # what they hold, for the rows an edit took out: no word of theirs counts
        _terms_from_notes([n for n in notes if _note_id(n) in none_yet], fields, language, result, named=named)
    reviewed = {n: s for n, s in reviewed.items() if n in named}        # (one Anki didn't answer: at the next sync)
    worded = {n: s for n, s in worded.items() if n in named or word_read.get(n) == s[2]}
    note_terms = {n: before[n] for n in note_ids if n in before and n not in named}
    note_terms.update({n: keys for n, keys in named.items() if n in counted})
    complete = len(note_terms) == len(counted)

    # Re-read right before writing: never append to a stale in-memory copy.
    file = known if known is not None else KnownFile(language)
    try:
        data, words = file.read()
    except _KnownFileError as e:
        result.error = str(e)
        result.total_known = 0
        return result

    known = file.keys()
    now = _now_iso()
    held_back = _let_go(turned_since(words or [], known), reviewed, worded)
    were = words = list(words or [])
    withdrew = back = stamped = 0
    put_back, first, unsafe = set(), None, False
    stamping = not state.get("sentence_pass") and counted <= set(named)    # (every counted card read now)
    unmarked = set(_int_list(state.get("unmarked")))
    # The Anki profile the rows were read from (ANKI-PROFILE), asked only with rows to ask about once it is known. An
    # earlier version kept none: this one's when it counts most of the rows' cards (a shared deck's are in both).
    profile, same = state.get("profile"), True
    if not profile:
        profile = _profile_now(url) if full or "profile" not in state else None     # (Anki didn't say: with the rows)
        rows = {e["ankiNoteId"] for e in words or () if isinstance(e, dict) and isinstance(e.get("ankiNoteId"), int)}
        same = not state or 2 * len(rows & counted) >= len(rows)
    if words:
        may_edit = (bool(state) and isinstance(state.get("fields"), list) and list(state["fields"]) == fields
                    and (language != "ja" or state.get("reading", 1) == READING_VERSION))

        def ask(ids):
            nonlocal profile
            try:
                marked = _marked_in_anki(url, decks, settings, ids)
                here, was = _open_profile(url), profile
                profile = here or was
                if not same or (was and here and here != was):     # another profile's collection has none of the notes
                    marked = {n: why for n, why in marked.items() if why != DELETED}    # read before: none is deleted
                return marked
            except Exception as e:              # nothing withdrawn this time; asked again at the next sync
                print(f"Anki sync: rows weren't checked against their cards ({e}).")
                return None
        followed, withdrew, back, put_back, unmarked = _follow(words, note_terms, set(named), may_edit, newest,
                                                               held_back, now, ask, complete, unmarked, waiting,
                                                               {_norm(t) for t, n in terms if n in worded})
        if stamping:
            followed, stamped = _stamp(followed, sentences)
        if (withdrew and not state.get("withdraw_pass")) or stamped:
            try:                                # the one-time pass over today's stale rows: a dated copy first
                from app.path_utils import backup_to_trash
                first = backup_to_trash(known_path)
            except OSError as e:
                print(f"Anki sync: no rows withdrawn: the backup couldn't be made ({e}).")
                unsafe = True                   # the pass waits for a sync whose backup works
                followed, withdrew, stamped = [
                    o if (_withdrawn(w) and not _withdrawn(o)) or (isinstance(w, dict) and w.get(SENTENCE)
                                                                   and not o.get(SENTENCE)) else w
                    for w, o in zip(followed, words)], 0, 0
        if withdrew and not state.get("withdraw_pass") and not unsafe:
            # (the pass's own rows: its Undo takes back these, never a later withdrawal made in the same second)
            followed = [dict(w, **{WITHDRAWN: dict(w[WITHDRAWN], **{PASS_ROW: 1})})
                        if _withdrawn(w) and not _withdrawn(o) and isinstance(w.get(WITHDRAWN), dict) else w
                        for w, o in zip(followed, words)]
        words = followed
    bare = {}
    new_entries = [_entry(t, nid, language, now, _norm(t) in sentences)
                   for t, nid in _not_held(terms, newest, held_back)
                   if _norm(t) not in known and _norm(t) not in put_back
                   and not _new_sentence(t, words, language, sentences, bare)]

    if new_entries or withdrew or back or stamped:
        if data is None:
            data = _fresh_file(new_entries)
        elif isinstance(data, list):
            data = words + new_entries
        else:
            data = dict(data)      # every other top-level key (e.g. databaseFile) kept untouched
            data["words"] = words + new_entries
        result.before = known_figure(language, were).total      # (read with the same record as the total after)
        file.write(data)
        words = data if isinstance(data, list) else data["words"]

    result.added = len(new_entries)
    result.withdrawn, result.restored = withdrew, back
    passed = state.get("withdraw_pass")
    if complete and not passed and not unsafe:  # the pass is made once: later withdrawals are marks, each reversible
        passed = {"at": now, "withdrew": withdrew, "backup": os.path.basename(first) if first else None}
        if withdrew:
            result.withdraw_undo = now
    result.total_known = known_figure(language, words).total     # (never the rows: the bar shows it as it is)
    if result.before is None:                   # nothing written: nothing moved
        result.before = result.total_known
    # Before the state: its known_sig signs the sentences too. Unreadable in a delta: the next sync reads in full.
    kept = _keep_sentences(language, notes, fields, full=full)
    result.signed = known_signature(known_path)
    studied = {n: ms for n, ms in studied.items() if n in counted and n not in waiting}
    studied.update({n: s[2] for n, s in reviewed.items()})
    _save_state(language, {
        "url": url, "decks": decks, "fields": fields, "include_suspended": include_suspended,
        "reading": READING_VERSION if kept else None,
        "note_ids": sorted(note_ids),                       # N, not a union (spec gotcha 8)
        "known_sig": result.signed,                         # AFTER our own write (gotcha 7)
        "last_sync": now, "last_added": result.added,
        "moved_from": result.before, "moved_sig": result.signed,        # (`moved_since_sync`)
        "swaps_studied": {str(n): ms for n, ms in sorted(studied.items())},
        "swaps_worded": {str(n): s[2] for n, s in sorted(worded.items())},
        "last_backup": state.get("last_backup"),
        "note_terms": {str(n): keys for n, keys in sorted(note_terms.items())},
        "withdraw_pass": passed,
        "sentence_pass": state.get("sentence_pass") or ({"at": now, "marked": stamped} if stamping and not unsafe
                                                         else None),
        "unmarked": sorted(unmarked),
        "profile": profile,
    })
    return result


def _suspended_value(value):
    """`include_suspended` as the sync keeps it: the search terms (a str, `counted_suspended`), else a bool."""
    return value if isinstance(value, str) else bool(value)


def _int_list(values):
    out = []
    for value in values or []:
        try:
            out.append(int(value))
        except (TypeError, ValueError):
            continue
    return out


# --------------------------------------------------------------------------- #
# The backlog (Junban_Backlog_Spec §5.2 / WP-B7) — the NEW cards of the same decks
# --------------------------------------------------------------------------- #
def _backlog_path(language):
    return os.path.join(get_user_files_path(language), BACKLOG_FILE)


# Connect's own notes (P2.5 row 2.5.7): with its preview on, its waiting cards count as backlogged in any deck
CONNECT_TAG_QUERY = '"tag:surasura::connect::*"'


def backlog_query(decks, connect=False):
    """'(deck:"A" OR deck:"B") is:new -is:suspended' — the cards waiting to be learned (D6: the known
    sync's own decks); with `connect`, Connect's waiting cards too, whatever their deck (P2.5 row 2.5.7: the
    report's *In Anki* mark and Junban see what Connect made)."""
    terms = [f'deck:"{anki_connect.escape_query(d)}"' for d in _clean_decks(decks)]
    if connect:
        terms.append(CONNECT_TAG_QUERY)     # no deck chosen: Connect's cards alone (Connect's count, laptop row 41)
    return f"({' OR '.join(terms)}) is:new -is:suspended"


def _connect_on():
    """Connect's preview, as settings.json holds it now (one place for every caller of `sync_backlog`, so the
    window's and the command line's reads never disagree about the scope). Off when it can't be read. `connect_enabled`
    alone, never `connect_on` (P4.1 row 4.1.1): it describes your set-up — the cards Connect made are in Anki with the
    automation off too, and the report's *In Anki* mark still sees them."""
    try:
        from app import settings_manager
        return bool(settings_manager.load_settings().get("connect_enabled"))
    except Exception:
        return False


def load_backlog(language):
    """The saved backlog, or {} when there is none or it cannot be read."""
    try:
        with open(_backlog_path(language), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, UnicodeDecodeError):
        return {}


def count_backlog(language):
    """How many notes wait in the saved backlog — 0 when none has been read yet."""
    notes = load_backlog(language).get("notes")
    return len(notes) if isinstance(notes, dict) else 0


def backlog_keys(language, saved=None):
    """Every key a report word can match a backlog card by — its word and, for Japanese kana, the
    hiragana fold (`anki_match`). An empty set for anyone who never synced. `saved`: the backlog the caller already
    read (`load_backlog`), so one render parses the file once."""
    notes = (saved if isinstance(saved, dict) else load_backlog(language)).get("notes")
    keys = set()
    for entry in (notes.values() if isinstance(notes, dict) else ()):
        if isinstance(entry, dict):
            keys.update(str(k) for k in entry.get("keys") or [] if k)
    return keys


def note_words(language):
    """{note id: its card's word as the last sync read it} — the new cards' (the backlog) and the young cards' (Piyo's
    record), each read again by the sync once edited in Anki (`edited:n`), so a card the learner corrected (棘 → 毒棘)
    is its new word here. Connect's record names a card by the word it was made for; this is what it is now
    (`connect.deleted._newer_cards`). Read-only, no Anki call: {} for anyone who never synced, or a file unreadable."""
    out = {}
    for notes in (load_young(language).get("notes"), load_backlog(language).get("notes")):    # (a new card's last)
        for note_id, entry in (notes.items() if isinstance(notes, dict) else ()):
            word = entry.get("word") if isinstance(entry, dict) else None
            if isinstance(word, str) and word:
                try:
                    out[int(note_id)] = word
                except (TypeError, ValueError):
                    continue
    return out


def card_words(language):
    """{note id: {every word the last sync read its card to hold}} — the studied cards' (the state's `note_terms`: the
    mature ones too, which `note_words` doesn't name), the young ones' and the new ones'. More than one: the records
    disagree, or the card holds several. Read-only, no Anki call; {} for anyone who never synced."""
    out = {n: {k for k in keys if k} for n, keys in _note_terms(load_state(language).get("note_terms")).items()}
    for n, word in note_words(language).items():
        out.setdefault(n, set()).add(word)
    return out


def _note_word(note, fields, language):
    """A notesInfo note's word, or None when it holds none: the known sync's WORD field (`word_field`: Auto = the
    first; never the "Also read" field, even on a note type that lacks the word field), read the way Junban reads it
    (`anki_match.card_word`: 「撒く」 and 撒く<br>まく are 撒く). The backlog and the young cards both read it here."""
    from app import anki_match
    note_fields = note.get("fields") if isinstance(note.get("fields"), dict) else {}
    ordered = sorted(note_fields, key=lambda name: _field_order(note_fields[name]))
    resolved = word_field(ordered, fields)
    if not resolved:
        return None
    value = note_fields.get(resolved[0])
    word = anki_match.card_word(value.get("value", "") if isinstance(value, dict) else "", language)
    if not word or not _has_target(word, language):
        return None
    return word


def _note_sentence(note, word, language):
    """A notesInfo note's sentence field, raw (its bold mark kept), for a Japanese card whose word is written in kana
    alone (two kana or more) — the ✓ chip reads that card's word in it, by Junban's rule
    (`anki_match.card_word_in_sentence`); "" for any other card, or a note with no sentence."""
    from app import anki_match
    if language != "ja" or not isinstance(word, str) or len(word) < 2 or not anki_match._KANA_ONLY_RE.match(word):
        return ""
    note_fields = note.get("fields") if isinstance(note.get("fields"), dict) else {}
    value = note_fields.get(SENTENCE_FIELD)
    raw = value.get("value", "") if isinstance(value, dict) else ""
    return raw if isinstance(raw, str) and raw.strip() else ""


def _keep_sentences(language, notes, fields, fresh=False, full=True):
    """Keep each studied note's word and raw sentence, for a Japanese card written in kana alone (`_note_sentence`),
    in KANA_SENTENCES_FILE beside KnownWord.json — the known words read its word there (KANA-KNOWN,
    `analyzer.load_known_words`), as Junban and the ✓ chip do; KnownWord.json stays append-only. A note read again (an
    edit) is kept as it reads now, or dropped once it is no such card; one not read stays. `fresh` (Replace): only the
    notes read now. Written only when it changed (atomic), under the caller's known-words lock; raises OSError.
    -> False when a delta (`full` False) finds the file there but unreadable: nothing written over the other cards'
    sentences — the caller makes the next sync a full one, which reads them all again."""
    if language != "ja":
        return True
    path = kana_sentences_path(_known_path(language))
    try:
        kept = {} if fresh else kana_sentence_notes(_known_path(language), strict=not full)
    except ValueError:
        return False
    before = dict(kept)
    for note in notes or ():
        if note.get("noteId") is None:
            continue
        pair = kana_said(note, fields, language)
        if pair:
            kept[str(note["noteId"])] = pair
        else:
            kept.pop(str(note["noteId"]), None)
    if kept != before or (fresh and os.path.exists(path) and not kept):
        _atomic_write_json(path, {"version": 1, "notes": kept}, indent=None)
    return True


def kana_said(note, fields, language):
    """`_keep_sentences`' pair for one notesInfo note -> [word, raw sentence] (a Japanese card in kana alone with a
    sentence), else None — the one rule the sync and Connect's signal keep a card by."""
    word = _note_word(note, fields, language)
    sentence = _note_sentence(note, word, language) if word else ""
    return [word, sentence] if sentence else None


def keep_signal_sentences(language, said):
    """KANA-KNOWN through Connect's signal (`known_signal._mark`): {note id: [word, raw sentence]} (`kana_said`) of the
    kana cards it marked known, kept in KANA_SENTENCES_FILE beside the sync's — while Connect is on the sync reads no
    suspended card (`counted_suspended`), so a never-studied one suspended and marked is known by the signal alone.
    Added or rewritten, never one dropped; written only when it changed (atomic), under the caller's known-words lock;
    raises OSError. -> True when it wrote; False when nothing changed, or the file is there but can't be read (never
    written over: the next full sync keeps the sync's cards again)."""
    if language != "ja" or not said:
        return False
    try:
        kept = kana_sentence_notes(_known_path(language), strict=True)
    except ValueError:
        return False
    before = dict(kept)
    kept.update({str(note): list(pair) for note, pair in said.items()})
    if kept == before:
        return False
    _atomic_write_json(kana_sentences_path(_known_path(language)), {"version": 1, "notes": kept}, indent=None)
    return True


def _backlog_entry(note, fields, language):
    """{word, keys, source, freqsort[, sentence | line]} for one backlog note, or None when it holds no usable word. The
    word comes from the known sync's WORD field (`word_field`: Auto = the first; never the "Also read"
    field, even on a note type that lacks the word field), read the way Junban reads it
    (`anki_match.card_word`: 「撒く」 and 撒く<br>まく are 撒く), so the report and the reorder agree on a
    card's word. Its sentence: a Japanese card in kana alone keeps it raw (`sentence`, the ✓ chip reads its word
    there); every other card keeps it as text (`line`, #808: the journey tags the line the card holds) — the one copy
    each, read as `line or sentence`."""
    from app import anki_match
    word = _note_word(note, fields, language)
    if word is None:
        return None
    note_fields = note.get("fields") if isinstance(note.get("fields"), dict) else {}
    keys = [word]
    folded = anki_match.fold_kana(word) if language == "ja" else word
    if folded != word:
        keys.append(folded)

    def text(name):
        # HTML out, text kept whole — `normalize_word` would drop "[SubsPlease]" as furigana.
        field_value = note_fields.get(name)
        raw = field_value.get("value", "") if isinstance(field_value, dict) else ""
        return " ".join(clean_field_html(raw).split())

    freq = text("FreqSort")
    entry = {"word": word, "keys": keys, "source": text("MiscInfo").split(" @ ")[0].strip(),
             "freqsort": int(freq) if freq.isdigit() else None}
    sentence = _note_sentence(note, word, language)
    if sentence:
        entry["sentence"] = sentence            # Kyou-KN: a kana card's word is read in it (the ✓ chip)
    else:
        line = text(SENTENCE_FIELD)
        if line:
            entry["line"] = line                # #808: the line the card holds (the journey's "On your card")
    return entry


def sync_all(language, url, decks, fields, settings, include_suspended=False, full=False, progress=None):
    """Every known-words sync, in one order (the window's automatic sync and *Sync now*, the Tk dashboard's,
    `surasura-cli known-sync`): the studied words (`sync`), the same decks' new cards (`sync_backlog`, for the report's
    backlog marks), their young cards (`sync_young`, for Piyo's practice rounds), then Known from Anki
    (`read_known_signal`: your suspended or marked cards) -> `(result, signal)`.
    Before, the 3.0 window's sync stopped after the backlog, so the signal was read only by Connect's own known-sync
    — which the window's 5-minute sync nearly always throttled — and a card you suspended and marked never counted
    (laptop round 7 #43). The words the signal marks are words this sync made known: they join its `added` and
    `total_known`, so whoever acts on a sync that added words (the window's automatic Generate) acts on them too. A
    sync that failed reads neither the new cards nor the signal (`signal` None): KnownWord.json or Anki can't be
    trusted this time. The total is the figure of the file as it stands at the end (`known_figure`), whoever wrote it.
    `progress(what, done, total)`: the command line's progress lines. Never raises (each part keeps its own rule)."""
    if progress is not None:
        progress("reading Anki", 0, 3)
    known = KnownFile(language)             # parsed once: the sync's, the signal's and the loop's reads (DSA-SYNC)
    result = sync(language, url, decks, fields, include_suspended=include_suspended, full=full, settings=settings,
                  known=known)
    if getattr(result, "error", None):
        return result, None                 # Anki or KnownWord.json can't be trusted this time: nothing more read
    if progress is not None:
        progress("reading Anki's new cards", 1, 3)
    try:
        sync_backlog(language, url, decks, fields)
    except Exception as e:                  # a backlog read that fails never costs the sync its result
        print(f"Anki sync: the backlog read failed ({e})")
    if progress is not None:
        progress("reading Anki's young cards", 2, 3)
    try:
        sync_young(language, url, decks, fields, read=getattr(result, "read", None))
    except Exception as e:                  # nor does the young cards' read
        print(f"Anki sync: the young cards' read failed ({e})")
    if isinstance(getattr(result, "read", None), list):
        result.read = []                    # read: the notes aren't kept past the sync
    ours = known_signature(_known_path(language))       # (a word marked by hand while Anki was read: not this sync's)
    signal = read_known_signal(language, url, decks, fields, settings, known=known)
    marked = len((signal or {}).get("marked") or ())
    if result is not None:
        result.added += marked
        result.loop = (signal or {}).get("loop") or None
        # Known from Anki's words, those Ignore / Swap took out (the move rule) and a swap taken back's: counted from
        # the file, where a marked word a sentence had already made known is no new one
        signed = getattr(result, "signed", None)
        wrote = signed is not None and signed != known_signature(_known_path(language))
        if wrote or marked or (result.loop and result.loop.get("unknown")):
            try:
                result.total_known = known_figure(language, known.read()[1] or []).total
            except _KnownFileError:
                pass                        # (unreadable just now: the sync's own count stands)
        if wrote and ours == signed:
            _sign_moved(language, signed)
    return result, signal


def read_known_signal(language, url, decks, fields, settings, known=None):
    """The review loop's reader (Kyou-LR: `app/connect/review_loop.py`), beside this sync, in the same decks: Known
    from Anki first (P2.4 row 2.4.15: cards you suspended and marked, or the signal you chose, `known_from_anki`, mark
    their words known — `app/connect/known_signal.py`), then Suspend + Red (Ignore) and Green (Swap). Only
    while Connect is on (its switch and, 3.0, D29's automation: `settings_manager.connect_on`, P4.1 row 4.1.1): off,
    nothing is imported or asked (None). Never raises: a read that fails is tried at the next sync. `known`: the sync's
    `KnownFile` (`sync_all`), read instead of parsing the file again."""
    from app import settings_manager
    if not settings_manager.connect_on(settings):
        return None
    try:
        from app.connect import review_loop
        got = review_loop.read(language, url, _clean_decks(decks), [str(f) for f in (fields or [])], settings,
                               known=known)
    except Exception as e:
        print(f"Count as known in Anki skipped: {e}")
        return None
    if ((got or {}).get("loop") or {}).get("swap"):
        _start_connect(settings)
    return got


def _start_connect(settings):
    """SWAP-WHEN: the loop queued a swap (a green flag read): Connect starts to make it, as a mine press starts it
    (`kick.kick`: only while Connect is on, never paused or with an update staged; a running one looks now), never
    left until some episode's job opens Connect. Never raises: its next start makes it."""
    try:
        from app.connect import kick
        kick.kick(settings)
    except Exception as e:
        print(f"Connect wasn't started for the swaps (its next start makes them): {e}")


def clear_backlog(language):
    """No deck chosen for `language` any more: the saved backlog says no card waits (0 waiting, no decks) — a deck list
    emptied kept the last decks' count, as a deck taken out did (#SYQF6C; PROVISIONAL). Reads Anki for nothing; a
    backlog that holds no note is left as it is. Never raises: True when it wrote."""
    with _LOCK:
        notes = load_backlog(language).get("notes")
        if not (isinstance(notes, dict) and notes):
            return False
        record = {"version": BACKLOG_VERSION, "synced_at": _now_iso(), "decks": [], "fields": [], "notes": {}}
        try:
            _atomic_write_json(_backlog_path(language), record, indent=None)
        except OSError as e:
            print(f"Could not save your Anki backlog: {e}")
            return False
        return True


def sync_backlog(language, url, decks, fields):
    """Read the new-card backlog of `decks` into `User Files/<lang>/anki_backlog.json`.

    Read-only on Anki; delta by note id (a note already read keeps its entry — unless Anki says it was
    edited since the backlog was written, when it is read again, so a corrected card's word is the new
    one; the decks, the fields or `BACKLOG_VERSION` changing reads everything again). Never raises:
    returns `(count, error)`.
    A failed read, or an empty answer for the same scope where there was a backlog, keeps the previous file (the
    "refuse to write when the input can't be trusted" rule); for a new scope (other decks, fields or version) the
    empty answer is the truth: a deck taken out takes its cards' count with it. The file is written only when what it
    holds changed — its notes, decks, fields or version: its (mtime, size) is in the report's render
    signature, and a rewrite for a new `synced_at` alone (which nothing reads) made the next Generate
    re-render the report instead of opening it.
    """
    decks = _clean_decks(decks)
    fields = [str(f) for f in (fields or [])]
    if not decks:
        return 0, "Choose at least one deck first."
    url = url or anki_connect.DEFAULT_URL
    connect = _connect_on()
    with _LOCK:
        old = load_backlog(language)
        same_scope = (old.get("version") == BACKLOG_VERSION and old.get("decks") == sorted(decks)
                      and old.get("fields") == fields and bool(old.get("connect")) == connect)
        cached = old.get("notes") if same_scope and isinstance(old.get("notes"), dict) else {}
        query = backlog_query(decks, connect)
        try:
            note_ids, edited = (_ids_and_edits(url, query, old.get("synced_at")) if cached
                                else (anki_connect.find_notes(url, query), set()))
            todo = [n for n in note_ids if str(n) not in cached or n in edited]
            notes = anki_connect.notes_info(url, todo) if todo else []
        except AnkiError as e:
            return count_backlog(language), str(e)
        entries = {str(n): cached[str(n)] for n in note_ids if str(n) in cached and n not in edited}
        for note in notes:
            entry = _backlog_entry(note, fields, language)
            if entry is not None and note.get("noteId") is not None:
                entries[str(note["noteId"])] = entry
        if not entries and same_scope and isinstance(old.get("notes"), dict) and old["notes"]:
            return len(old["notes"]), ("Anki answered with an empty backlog, so the last one "
                                       "was kept.")
        if same_scope and old.get("notes") == entries:
            return len(entries), None       # nothing it holds changed: the file stays as it is
        record = {"version": BACKLOG_VERSION, "synced_at": _now_iso(), "decks": sorted(decks),
                  "fields": fields, "notes": entries}
        if connect:
            record["connect"] = True        # the scope read Connect's cards too (absent: as before P2.5)
        try:
            _atomic_write_json(_backlog_path(language), record, indent=None)
        except OSError as e:
            return count_backlog(language), f"Could not save your Anki backlog: {e}"
        return len(entries), None


# --------------------------------------------------------------------------- #
# The young cards (Piyo ぴよ's practice words) — the studied cards of the same decks not yet mature
# --------------------------------------------------------------------------- #
def _young_path(language):
    return os.path.join(get_user_files_path(language), YOUNG_FILE)


def young_lock_name(language):
    return f"anki-young-{language}"


def young_query(decks, interval=None):
    """'(deck:"A" OR deck:"B") -is:new -is:suspended prop:ivl=<interval>': the notes with a studied card of that
    interval in days (0 while it is in its first learning steps); without `interval`, every young one
    (`prop:ivl<MATURE_DAYS`). A suspended card is put away, never being learned."""
    terms = " OR ".join(f'deck:"{anki_connect.escape_query(d)}"' for d in _clean_decks(decks))
    ivl = f"prop:ivl<{MATURE_DAYS}" if interval is None else f"prop:ivl={int(interval)}"
    return f"({terms}) -is:new -is:suspended {ivl}"


def load_young(language, path=None):
    """The saved young cards' record (or the one at `path`), or {} when there is none or it cannot be read."""
    try:
        with open(path or _young_path(language), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, UnicodeDecodeError):
        return {}


def young_words(language, path=None):
    """[(word, interval)] of the saved young cards (or the record at `path`), the least settled first (the shortest
    interval; among equals the newest note), each word once. [] for anyone who never synced, or once every young card
    has grown mature."""
    notes = load_young(language, path).get("notes")
    rows = []
    for note_id, entry in (notes.items() if isinstance(notes, dict) else ()):
        if not isinstance(entry, dict) or not isinstance(entry.get("word"), str) or not entry["word"]:
            continue
        interval = entry.get("interval")
        if isinstance(interval, bool) or not isinstance(interval, int):
            continue
        try:
            newest = -int(note_id)
        except ValueError:
            newest = 0
        rows.append((interval, newest, entry["word"]))
    out, seen = [], set()
    for interval, _newest, word in sorted(rows):
        if word not in seen:
            seen.add(word)
            out.append((word, interval))
    return out


def count_young(language):
    """How many young notes with a word the saved record holds — 0 when none has been read yet."""
    notes = load_young(language).get("notes")
    return sum(1 for e in (notes.values() if isinstance(notes, dict) else ())
               if isinstance(e, dict) and isinstance(e.get("word"), str) and e["word"])


def _young_notes(url, decks, since):
    """({note id: the shortest interval of its young cards}, the young notes edited since `since`, whether the decks
    hold any studied note) in ONE request: a findNotes per interval, 0 to MATURE_DAYS - 1 days, shortest first; the
    decks' studied notes (`scope_query`: an empty answer there is Anki open on another profile, or the decks renamed —
    not every card grown mature); and with `since` Anki's `edited:n` over the young ones (`_edited_days`; an Anki too
    old for it fails that slot, and no edits is the answer). Raises AnkiError when an interval's or the decks' search
    fails: a record missing some intervals would rank words wrongly."""
    actions = [{"action": "findNotes", "params": {"query": young_query(decks, days)}} for days in range(MATURE_DAYS)]
    actions.append({"action": "findNotes", "params": {"query": scope_query(decks)}})
    days = _edited_days(since)
    if days is not None:
        actions.append({"action": "findNotes", "params": {"query": f"({young_query(decks)}) edited:{days}"}})
    replies = list(anki_connect.multi(actions, url)) + [None] * len(actions)
    intervals = {}
    for interval, reply in zip(range(MATURE_DAYS + 1), replies):
        if not isinstance(reply, dict) or reply.get("error") is not None or not isinstance(reply.get("result"), list):
            error = reply.get("error") if isinstance(reply, dict) else None
            raise AnkiError(f"Anki could not search your decks: {error or 'no answer'}", kind="action")
        if interval < MATURE_DAYS:
            for note_id in anki_connect._int_ids(reply["result"]):
                intervals.setdefault(note_id, interval)
    studied = bool(replies[MATURE_DAYS]["result"])
    edits = replies[MATURE_DAYS + 1] if days is not None else None
    edited = edits.get("result") if isinstance(edits, dict) and edits.get("error") is None else None
    return intervals, set(anki_connect._int_ids(edited if isinstance(edited, list) else [])), studied


def sync_young(language, url, decks, fields, read=None):
    """Read the young cards of `decks` into `User Files/<lang>/anki_young.json`: each note with a studied card not yet
    mature (an interval under MATURE_DAYS; never a new or suspended card), its word (`_note_word`, as the backlog reads
    it) and the shortest interval of those cards — what Piyo's practice rounds rank first (`app/practice.py`), read
    from this file with Anki closed.

    Read-only on Anki, and two requests at most beside the sync's own (notesInfo in chunks of 250): notesInfo carries no interval and the known
    sync reads only new or edited notes, while every review moves an interval with no edit — so one request asks the
    notes of each interval (Anki's `prop:ivl=n` searches, 0 to 20 days, in one `multi`: no card is rendered, unlike
    cardsInfo, and no search per card, unlike getIntervals) with the young notes edited since the last read. A note
    the record doesn't hold yet, or one edited, takes its word from `read` (the notes the known sync read a moment
    before: a card studied today, an edit) and only otherwise from a second request, notesInfo (a first read, a
    mature card forgotten back to young, other decks or fields).
    Written under its lock (`anki-young-<lang>`: two programs' syncs never interleave a read and a write) with a temp
    file and os.replace, and only when what it holds changed. A failed read keeps the previous file; no young card at
    all, in decks that still hold studied notes, writes an empty record (every card grew mature); none studied at all
    keeps the last one (another profile open, the decks renamed). Never raises: returns `(count, error)`."""
    decks = _clean_decks(decks)
    fields = [str(f) for f in (fields or [])]
    if not decks:
        return 0, "Choose at least one deck first."
    url = url or anki_connect.DEFAULT_URL
    try:
        from app import locks
        held = locks.take(young_lock_name(language), "reading Anki's young cards", wait=KNOWN_LOCK_WAIT)
    except Exception as e:                  # Busy: another program reads them right now; nothing written here
        return count_young(language), f"Anki's young cards weren't read this time ({e})."
    try:
        return _sync_young(language, url, decks, fields, read)
    finally:
        held.release()


def _sync_young(language, url, decks, fields, read=None):
    old = load_young(language)
    same_scope = (old.get("version") == YOUNG_VERSION and old.get("decks") == sorted(decks)
                  and old.get("fields") == fields)
    cached = old.get("notes") if same_scope and isinstance(old.get("notes"), dict) else {}
    try:
        intervals, edited, studied = _young_notes(url, decks, old.get("synced_at") if cached else None)
        todo = [n for n in intervals if str(n) not in cached or n in edited]
        fresh = {n.get("noteId"): n for n in read or () if isinstance(n, dict)}
        ask = [n for n in todo if n not in fresh]
        notes = [fresh[n] for n in todo if n in fresh] + (anki_connect.notes_info(url, ask) if ask else [])
    except AnkiError as e:
        return count_young(language), str(e)
    if not studied and cached:
        return count_young(language), ("Anki found no studied card in your decks (another profile open, or the decks "
                                       "renamed?), so the last young cards were kept.")
    entries = {}
    for note_id, interval in intervals.items():
        entry = cached.get(str(note_id))
        if note_id not in edited and isinstance(entry, dict) and isinstance(entry.get("word"), str):
            entries[str(note_id)] = {"word": entry["word"], "interval": interval}
    for note in notes:
        note_id = note.get("noteId")
        if note_id in intervals:
            # a note with no usable word is kept with "" so it isn't read again at every sync
            entries[str(note_id)] = {"word": _note_word(note, fields, language) or "", "interval": intervals[note_id]}
    # Nothing it holds changed: the file stays as it is — unless edits were read and its time (the edits' cursor) is a
    # day old, so a note edited without a new word (a Hint, a Meaning) isn't read again at every sync for days.
    if same_scope and old.get("notes") == entries and not (edited and _edited_days(old.get("synced_at")) > 2):
        return count_young(language), None
    record = {"version": YOUNG_VERSION, "synced_at": _now_iso(), "decks": sorted(decks), "fields": fields,
              "notes": entries}
    try:
        _atomic_write_json(_young_path(language), record, indent=None)
    except OSError as e:
        return count_young(language), f"Could not save your Anki young cards: {e}"
    return count_young(language), None


# --------------------------------------------------------------------------- #
# Replace / restore (D12) — the only paths that remove entries, always backed up first
# --------------------------------------------------------------------------- #
def _backup_current(language):
    """Copy KnownWord.json to .trash/KnownWord.<YYYYMMDD-HHMMSS>.json, whole and verified or not at all
    (`path_utils.backup_to_trash`). Returns the backup filename, or None when there is no file. Raises
    OSError when the backup can't be made."""
    from app.path_utils import backup_to_trash
    dst = backup_to_trash(_known_path(language))
    return os.path.basename(dst) if dst else None


def confirmed(result):
    """The numbers Anki's Replace confirmation shows (from its dry run): what Anki brings, the past Graduates' words
    kept, the dismissed words dropped, the known total now and after. `replace(..., expect=)` writes only while they
    still hold."""
    return (result.added, result.kept_graduated, result.dropped_ignored, result.total_known, result.total_after)


def replace(language, url, decks, fields, include_suspended=False, dry_run=False, expect=None):
    """Rebuild KnownWord.json from Anki only — keeping the words the old GraduatedList.txt gave it (`kept_graduated`);
    the dismissed words are dropped (`replaced_words`: the one rule of every replacing import, a clean slate).
    Backs up the current file first and verifies it.
    Offline, an empty result, a KnownWord.json that can't be read (its kept words and its count would be false:
    AD3-2), or a failed backup => nothing written. `dry_run` writes nothing and
    returns the numbers the confirmation dialog shows. `expect` (`confirmed` of the confirmed dry run): when
    the numbers differ by the time the write would start (Anki or the file changed meanwhile), nothing is written and
    the result says `changed`, with the numbers now — the window asks again."""
    with _LOCK:
        mode = "dry-run" if dry_run else "replace"
        url = url or anki_connect.DEFAULT_URL
        decks = _clean_decks(decks)
        fields = [str(f) for f in (fields or [])]
        include_suspended = _suspended_value(include_suspended)
        result = SyncResult(mode=mode)
        if not decks:
            result.error = "Choose at least one deck first."
            result.total_known = count_known(language)
            return result
        try:
            note_ids = anki_connect.find_notes(url, known_query(decks, include_suspended))
            notes = anki_connect.notes_info(url, note_ids)
        except AnkiError as e:
            result.error = str(e)
            result.total_known = count_known(language)
            return result
        result.scanned = len(notes)
        newest, sentences = {}, set()
        waiting, *swaps = _unstudied_swaps(url, language, set(note_ids))
        none_yet = waiting - set(swaps[1])
        terms = _terms_from_notes([n for n in notes if _note_id(n) not in none_yet] if none_yet else notes, fields,
                                  language, result, newest, sentences=sentences, word_only=swaps[1])
        now = _now_iso()
        words = [_entry(t, nid, language, now, _norm(t) in sentences) for t, nid in terms]
        result.added = len(words)

        if not words:
            # An empty replace would wipe the file — never allowed.
            result.error = ("Anki returned no words for these decks and fields, so nothing was "
                            "changed.")
            result.total_known = count_known(language)
            return result
        known_path = _known_path(language)
        refusal = known_file_refusal(language)
        if refusal is not None:
            result.error = refusal
            return result
        if dry_run:
            _count_replacement(result, known_path, language, words, newest, swaps)
            return result

        held, refused = _hold_known(language, mode)
        if refused is not None:
            return refused
        try:
            return _replace_held(language, result, known_path, words, url, decks, fields, include_suspended,
                                 note_ids, now, expect, newest, notes, swaps)
        finally:
            if held is not None:
                held.release()


def _count_replacement(result, path, language, words, newest=None, swaps=({}, {})):
    """`result`'s numbers for a replace of `path` with `words`: the totals now and after, the words kept. -> the words
    to write."""
    words, learning = held_learning(path, language, words, newest, swaps)
    result.added, result.from_anki = len(words), known_figure(language, words).total
    final, result.kept_graduated, result.dropped_ignored = replaced_words(path, language, words + learning)
    result.total_known = count_known(language)
    result.total_after = known_figure(language, final).total     # (in the figure's words, as the total now)
    return final


def _replace_held(language, result, known_path, words, url, decks, fields, include_suspended, note_ids, now,
                  expect=None, newest=None, notes=(), swaps=({}, {})):
    """`replace`'s write, holding KnownWord.json's lock: the numbers checked against the confirmed ones, the backup,
    then the write."""
    refusal = known_file_refusal(language)                # changed since the dry run: still never written over
    if refusal is not None:
        result.error = refusal
        return result
    words = _count_replacement(result, known_path, language, words, newest, swaps)
    if expect is not None and tuple(confirmed(result)) != tuple(expect):
        result.mode, result.changed = "dry-run", True       # nothing written: the window asks again
        return result
    try:
        result.backup = _backup_current(language)
    except OSError as e:
        result.error = f"Nothing was replaced: your current list could not be backed up ({e})."
        result.total_known = count_known(language)
        return result
    try:
        _atomic_write_json(known_path, _fresh_file(words))
        _keep_sentences(language, notes, fields, fresh=True)       # a clean slate: only the cards read now
        state = load_state(language)
        state.update({
            "url": url, "decks": decks, "fields": fields, "include_suspended": include_suspended,
            "reading": READING_VERSION,
            "note_ids": sorted(note_ids), "known_sig": known_signature(known_path),
            "last_sync": now, "last_added": result.added, "last_backup": result.backup,
        })
        for key in _FOLLOW_STATE:                   # a new file: what each card holds read again, the pass made again
            state.pop(key, None)
        _save_state(language, state)
    except OSError as e:
        result.error = f"Replace failed: {e}"
    result.total_known = count_known(language)
    return result


def kept_graduated(path, language, words):
    """The old GraduatedList.txt's words (merged once, app/graduated_merge.py: entries of `source: "GraduatedList"`,
    or raised and marked GRADUATED_MARK) in the KnownWord.json at `path`, kept known by every import that replaces
    the file — Anki's Replace, the Jiten and Migaku imports (S3.1 D13, Q4-10): -> those `words` doesn't name, to add,
    known (one the user also dismissed, a marked IGNORED entry, is added KNOWN, `previousStatus: IGNORED`: AD-1); and
    an UNKNOWN / LEARNING entry of `words` one of them names is made KNOWN in place (marked too), an IGNORED one only
    marked. A word the learner took back to Still learning (`_turned`) stays not known: its entry is kept as it is,
    never raised (Kyou-LR). A file that is missing or can't be read keeps none (the replacer's backup holds them)."""
    try:
        data = json.loads(read_text(path, language, errors="strict"))
    except (OSError, ValueError, UnicodeDecodeError):
        return []
    current = data.get("words") if isinstance(data, dict) else data
    if not isinstance(current, list):
        return []
    graduated = {}
    for entry in current:
        if isinstance(entry, dict) and (entry.get("source") in KEPT_SOURCES or entry.get(GRADUATED_MARK) is True):
            key = _norm(entry.get("dictForm"))
            if key:
                graduated.setdefault(key, entry)
    taken = set()
    for w in words:
        if isinstance(w, dict):
            key = _norm(w.get("dictForm"))
            taken.add(key)
            if key in graduated and w.get("knownStatus") in ("UNKNOWN", "LEARNING") and not _turned(w):
                w["previousStatus"] = w["knownStatus"]
                w["knownStatus"] = "KNOWN"
                w[GRADUATED_MARK] = True
            elif key in graduated and w.get("knownStatus") == "IGNORED":
                w[GRADUATED_MARK] = True        # dismissed again by the import: ignored, still a past Graduate's word
    kept = []
    for key, entry in graduated.items():
        if key not in taken:
            taken.add(key)
            if not _is_known(entry) and not _turned(entry):     # a past Graduate's word dismissed: known (AD-1)
                entry = dict(entry, previousStatus=entry.get("knownStatus"), knownStatus="KNOWN")
            kept.append(entry)
    return kept


def dismissed_words(path, language, words):
    """The IGNORED entries of the KnownWord.json at `path` — words the user dismissed in Migaku (an earlier import) —
    that `words` doesn't hold known or IGNORED: what a replacing import drops (`replaced_words` counts them: they come
    back on the list, the backup keeps them; one `words` names UNKNOWN / LEARNING comes back too, AD-3). -> those
    entries, first per word, in the file's order. A file missing or unreadable has none."""
    try:
        data = json.loads(read_text(path, language, errors="strict"))
    except (OSError, ValueError, UnicodeDecodeError):
        return []
    current = data.get("words") if isinstance(data, dict) else data
    if not isinstance(current, list):
        return []
    taken = {_norm(w.get("dictForm")) for w in words
             if _is_known(w) or (isinstance(w, dict) and w.get("knownStatus") == "IGNORED")}
    kept = []
    for entry in current:
        if isinstance(entry, dict) and entry.get("knownStatus") == "IGNORED":
            key = _norm(entry.get("dictForm"))
            if key and key not in taken:
                taken.add(key)
                kept.append(entry)
    return kept


def replaced_words(path, language, words):
    """What a replacing import writes over the KnownWord.json at `path` — one rule for Anki's Replace, Migaku's and
    Jiten's (IK-40): `words`, then the past Graduates' words kept known (`kept_graduated`, which may raise an entry of
    `words` in place). Nothing else of the old file: the words the user dismissed are dropped (a clean slate from the
    source; the replacer's backup keeps them). -> (those words, how many Graduates' kept, how many dismissed words
    dropped — `dismissed_words`: back on the list)."""
    graduated = kept_graduated(path, language, words)
    dropped = dismissed_words(path, language, words + graduated)
    return words + graduated, len(graduated), len(dropped)


def replace_numbers(language, words, path=None):
    """What a replacing import's confirmation states, before it runs (IK-18): (known words now, known words after,
    past Graduates' words kept, dismissed words dropped) — `replaced_words` over the language's KnownWord.json (or the
    one at `path`), on a copy. Reads only; `words` is left as it is."""
    import copy
    path = path or _known_path(language)
    trial = copy.deepcopy([w for w in words if isinstance(w, dict)])
    final, graduated, ignored = replaced_words(path, language, trial)
    return count_known(language, path), known_figure(language, final, path).total, graduated, ignored


def _added(current, words):
    """`added_words`' rule over the file's parsed `current` words -> (current + the words added, how many)."""
    known = _known_keys(current)
    turned = {_norm(w.get("dictForm")) for w in current if _turned(w)}
    ignored = {_norm(w.get("dictForm")) for w in current if isinstance(w, dict) and w.get("knownStatus") == "IGNORED"}
    added = []
    for w in words:
        if not isinstance(w, dict):
            continue
        key = _norm(w.get("dictForm"))
        if not key:
            continue
        if _is_known(w):
            if key in known or key in turned:
                continue
            known.add(key)
        elif w.get("knownStatus") == "IGNORED":
            if key in known or key in ignored:
                continue
            ignored.add(key)
        else:
            continue                                    # not known, not ignored: it changes nothing
        added.append(w)
    return current + added, len(added)


def added_words(path, language, words):
    """What an import that ADDS writes over the KnownWord.json at `path` (MIGAKU-LIST; Sonic 2026-12-04: Migaku's or a
    list's import asks add or replace once known words exist): every entry the file holds, kept as it is, then each of
    `words` that changes something — a known entry for a word the file holds neither known nor Still learning (`_turned`:
    the learner's own mark wins), an IGNORED entry (Migaku's) for a word the file holds neither known nor ignored; each
    word once. Nothing is dropped, so no past Graduate's word needs keeping. -> (the file's parsed data — None when
    there is no file —, those words, how many were added). Raises _KnownFileError when the file can't be used."""
    data, current = _read_known_file(language, path)
    final, added = _added(list(current or []), words)
    return data, final, added


def add_numbers(language, words, path=None):
    """What an adding import's confirmation states, before it runs: (known words now, known words after) — one read
    of the language's KnownWord.json (or the one at `path`). Reads only. A file that can't be read: (0, 0)."""
    try:
        _data, current = _read_known_file(language, path or _known_path(language))
    except _KnownFileError:
        return 0, 0
    current = list(current or [])
    final, _added_n = _added(current, words)
    return known_figure(language, current, path).total, known_figure(language, final, path).total


# A replacing import's child (Migaku's, Jiten's) given the numbers its confirmation stated (`--expect now,after,
# graduated,ignored`) counts them again holding the lock; moved meanwhile (a sync appended words), it writes nothing and
# exits EXIT_CHANGED, and the window reads again and asks again — the rule Anki's Replace follows (`expect=`).
EXIT_CHANGED = 4


class NumbersChanged(Exception):
    """The known words changed since the user confirmed the replace: nothing was written."""


def parse_expect(text):
    """`--expect`'s "now,after,graduated,ignored" -> the four numbers (a tuple), or None when not given."""
    if not text:
        return None
    return tuple(int(n) for n in str(text).split(","))


def check_numbers(language, words, path, expect, add=False):
    """Raises NumbersChanged when `replace_numbers` (`add_numbers` when `add`) for `words` over the file at `path` is no
    longer `expect` (the numbers the user confirmed). The caller holds KnownWord.json's lock. `expect` None: nothing
    checked."""
    if expect is None:
        return
    numbers = add_numbers(language, words, path) if add else replace_numbers(language, words, path)
    if tuple(numbers) != tuple(expect):
        raise NumbersChanged("Your known words changed since you confirmed, so nothing was "
                             + ("added." if add else "replaced."))


def restore_previous(language, expect=None, now=None):
    """Undo the last replace: back up the CURRENT file the same way (so this is undoable too), copy
    the backup back atomically, and clear the seen note ids so the next sync re-evaluates cleanly.
    `expect`: the backup the user confirmed putting back, and `now` the known total they saw; another backup by now
    (a Replace meanwhile) or another total (a sync meanwhile) restores nothing and the result says `changed`."""
    with _LOCK:
        held, refused = _hold_known(language, "restore")
        if refused is not None:
            return refused
        try:
            return _restore_held(language, expect, now)
        finally:
            if held is not None:
                held.release()


def _restore_held(language, expect=None, now=None):
    """`restore_previous`, holding KnownWord.json's lock."""
    result = SyncResult(mode="restore")
    state = load_state(language)
    name = state.get("last_backup")
    if (expect is not None and name != expect) or (now is not None and count_known(language) != now):
        result.changed = True
        result.total_known = count_known(language)
        return result
    backup_path = os.path.join(get_user_files_path(language), ".trash", str(name or ""))
    if not name or not os.path.isfile(backup_path):
        result.error = "There is no previous list to restore."
        result.total_known = count_known(language)
        return result
    known_path = _known_path(language)
    try:
        with open(backup_path, "rb") as f:
            payload = f.read()
        result.backup = _backup_current(language)
        _atomic_write_bytes(known_path, payload)
        state.update({"note_ids": [], "known_sig": None,   # full resync next time
                      "last_backup": result.backup})
        for key in _FOLLOW_STATE:                   # an older file back: its stale rows get the pass (backup, Undo)
            state.pop(key, None)
        _save_state(language, state)
    except OSError as e:
        result.error = f"Restore failed, nothing was changed: {e}"
    result.total_known = count_known(language)
    return result
