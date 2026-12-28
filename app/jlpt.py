"""YARDSTICK: the JLPT levels measured against the learner's own library — the Stats page's JLPT tile and section.

Surasura measures the test against the library, not a deck: each level's words are the token store's own keys
(`app/jlpt_data.py`, each OpenJLPT word read once at build by the card ladder: scripts/build_jlpt_data.py), so a
word is

- `known`    — in the known set as the analyzer and the list read it (`token_index.preview_lists`: KnownWord.json's
               known and carded words, by key or lemma; tokenizer-free, so the window's worker can ask it);
- `waiting`  — not known, and the library holds it (`Store.word_counts`: the counted files, as a Generate counts
               them): it is coming up, in the order the study order meets it first;
- `aside`    — on the Ignore, Graduated or Blacklist list, or ignored in KnownWord.json: the list leaves it out, so it
               is neither known nor coming up;
- `absent`   — none of these: the library doesn't hold it yet;
- `apart`    — a word the tokenizer can't read as one word of its reading (jlpt_data's cause: a phrase, a number, a
               homograph): never counted coming up or missing — in the level's fold, *n words Surasura can't count
               yet*. ✓ there (JLPT-APART) marks that word alone, by its spelling and reading (`mark_id`, kept by
               `grammar_marks.WORDS`), and it is one of the level's known words from then on: `known` and the words the
               share is of each grow by one, so a ✓ never lowers a level.

Japanese only: `read` gives None for any other language (no tile, no section). Reads only; nothing here writes —
the grid's ✓ is the word card's (Kotoba-K, `app/services/word_marks.py`), a word counted apart's
`app/services/grammar_marks.py`'s.

Costs: the table is parsed once a process (7,811 lines); `levels` is one dict lookup a word (O(J), J = 7,811);
`cells` one level's words, sorted once; `read` one aggregate read of the store and the known lists' cached sets.
"""
import os
import re
import threading
from collections import namedtuple
from itertools import chain

LEVELS = ("N5", "N4", "N3", "N2", "N1")
STATES = ("known", "waiting", "aside", "absent")

# One OpenJLPT word: its level, spelling, reading, the store key it reaches (None when it reaches none) and how
# (jlpt_data's "." / "form" / "kana" / "L7" / "line") — or, with no key, why (a scripts/build_jlpt_data.py CAUSES key).
Word = namedtuple("Word", "level word reading key how")
# A level's counts: its words in all, and how many in each state; `apart` the words Surasura can't count yet.
Level = namedtuple("Level", "name total known waiting aside absent apart")
# One cell of a level's grid: the word, its state, its uses in the library and where the study order meets it first
# (a file's number in the study order; None when the last Generate's map doesn't place it).
Cell = namedtuple("Cell", "word reading key state uses first")
# What the Stats page reads (`read`): each level's `Level`, the library's counts and the learner's known tests,
# kept so the section's grid reads the same numbers the tile shows.
# `marked`: the words marked ✓ by their spelling and reading (`mark_id`).
Figures = namedtuple("Figures", "levels counts known aside marked", defaults=(frozenset(),))

_WORDS = []
_PLACES = []
_LOCK = threading.Lock()


def words():
    """Every OpenJLPT word (`Word`), N5 first, as the table lists them: parsed once a process."""
    with _LOCK:
        if not _WORDS:
            from app import jlpt_data
            for line in jlpt_data.VOCAB.splitlines():
                level, word, reading, lemma, key_reading, how = line.split("\t")
                _WORDS.append(Word(level, word, reading, (lemma, key_reading) if lemma else None, how))
        return list(_WORDS)


def mark_id(word):
    """What a ✓ on a word with no key is kept by: its spelling and reading (年|とし, never ねん's 年)."""
    return f"{word.word}|{word.reading}"


def apart_key(word):
    """The grid's key of a word with no key of the store's: three parts, so it is never one of those (two)."""
    return (word.word, word.reading, "apart")


def is_apart(key):
    return len(key) == 3


def places():
    """({key: the levels that list it}, {spelling: its keys}), a word's own ✓ (`apart_key`) under its own three parts:
    one word can be in two levels, and a spelling's readings (明日 あした, あす) are known together — the known words'
    own rule (`_library`'s `known`: by the lemma). Worked out once a process; read it, never change it."""
    if not _PLACES:
        levels, keys = {}, {}
        for word in words():
            levels.setdefault(apart_key(word), set()).add(word.level)
            if word.key is not None:
                levels.setdefault(word.key, set()).add(word.level)
                keys.setdefault(word.key[0], set()).add(word.key)
        _PLACES.append((levels, keys))
    return _PLACES[0]


def _own_mark(word, known, marked):
    """Is `word` known by its own ✓ alone: marked, and not known by a key. A word that gets a key in a later table
    keeps its ✓ so, as a known word of its level beside whatever else that key is — never making the key known."""
    return mark_id(word) in marked and not (word.key is not None and known(word.key))


def state(key, counts, known, aside):
    """A mapped word's state (STATES): `known(key)` and `aside(key)` the learner's tests, `counts` {key: uses}."""
    if known(key):
        return "known"
    if aside(key):
        return "aside"
    return "waiting" if counts.get(key, 0) > 0 else "absent"


def levels(counts, known, aside=lambda key: False, marked=frozenset()):
    """[`Level`] for N5 to N1. A key two words of a level share (帰る and 返る are one word to the tokenizer) counts
    once in that level; a word counted apart counts only in `apart` — or in `known`, once it is `marked`. Pure."""
    seen = {name: {} for name in LEVELS}
    apart = dict.fromkeys(LEVELS, 0)
    for word in words():
        if marked and _own_mark(word, known, marked):
            seen[word.level][apart_key(word)] = "known"
        elif word.key is None:
            apart[word.level] += 1
        elif word.key not in seen[word.level]:
            seen[word.level][word.key] = state(word.key, counts, known, aside)
    out = []
    for name in LEVELS:
        tally = dict.fromkeys(STATES, 0)
        for got in seen[name].values():
            tally[got] += 1
        out.append(Level(name, sum(tally.values()) + apart[name], tally["known"], tally["waiting"], tally["aside"],
                         tally["absent"], apart[name]))
    return out


def cells(level, counts, known, aside=lambda key: False, first=None, marked=frozenset()):
    """(the level's `Cell`s, its words counted apart as `Word`s). Cells in the grid's order: known, then coming up —
    the study order's first meeting first (`first`: {key: its first file's number}), then by uses — then set aside,
    then not in the library; each by its uses, then its spelling. A key two words share is one cell (the first
    word's). A word counted apart that is `marked` is a known cell (its key `apart_key`'s). Pure."""
    first = first or {}
    out, apart, seen = [], [], set()
    for word in words():
        if word.level != level:
            continue
        if marked and _own_mark(word, known, marked):
            out.append(Cell(word.word, word.reading, apart_key(word), "known", 0, None))
            continue
        if word.key is None:
            apart.append(word)
            continue
        if word.key in seen:
            continue
        seen.add(word.key)
        got = state(word.key, counts, known, aside)
        out.append(Cell(word.word, _said(word), word.key, got, counts.get(word.key, 0), first.get(word.key)))
    return in_order(out), apart


def in_order(cells):
    """`cells` in the grid's order (`cells`' docstring)."""
    rank = {name: n for n, name in enumerate(STATES)}
    return sorted(cells, key=lambda c: (rank[c.state], c.first if c.state == "waiting" and c.first is not None
                                        else 1 << 30, -c.uses, c.word))


def _said(word):
    """The reading a keyed word's cell shows: the one the list shows (`plan_rules.word_reading`: 私 わたし, never
    わたくし) — unless the table has a row of that reading beside it (明日 あす stays, あした is N5's own)."""
    from app import plan_rules
    kana = plan_rules.word_reading(*word.key, word.word)
    if kana == word.key[1]:
        return word.reading
    said = "".join(chr(ord(ch) - 0x60) if "ァ" <= ch <= "ヶ" else ch for ch in kana)
    return word.reading if any(w.word == word.word and w.reading == said for w in words()) else said


def first_files(language):
    """{key: the study order's first file's number} from the last Generate's library map (`library_frequency.json`,
    its words' fifth number: the journey's own sort key); {} before a Generate of `language`. Reads the disk — the map
    parsed once a Generate, one copy with its counts (`word_list.library_map`): read it, never change it."""
    from app import word_list
    found = word_list.library_map()
    return found.first if found is not None and found.language in ("", language) else {}


def read(language, settings=None, store=None, user_files=None):
    """The Stats page's JLPT read: `Figures`, or None — for a language other than Japanese, or a library with no
    token store yet (the tile then says nothing). `store`: an open `token_index.Store` (the caller's; else the
    language's own is opened and closed here); `user_files`: the language's User Files folder. Reads the disk: a
    worker's call."""
    got = _library(language, settings, store, user_files)
    if got is None:
        return None
    from app.services import grammar_marks
    counts, known, aside, _names = got
    marked = frozenset(grammar_marks.known(language, grammar_marks.WORDS, user_files))
    return Figures(levels(counts, known, aside, marked), counts, known, aside, marked)


def _library(language, settings=None, store=None, user_files=None):
    """(the library's {key: uses}, known(key), aside(key), the library's names) — or None (not Japanese, no store,
    an empty one). Known as the list and the Rarity slider read it (`token_index.preview_lists`, tokenizer-free)."""
    if language != "ja":
        return None
    from app import token_index
    from app.path_utils import get_user_files_path
    owned = store is None
    if owned:
        if not os.path.exists(token_index.store_path_for(language)):
            return None
        store = token_index.open_store(language)
    try:
        if not store.has_tokens():
            return None
        lists = token_index.preview_lists(store, language, user_files or get_user_files_path(language), "asis",
                                          settings)
        counts, _total = store.word_counts(settings)
        names = frozenset(store.names_words() or ())
    finally:
        if owned:
            store.close()
    tuples = lists["known_tuples"] or frozenset()
    lemmas = lists["known_lemmas"] or frozenset()
    ignore = lists["ignore_set"] or frozenset()

    def known(key):
        return key in tuples or key[0] in lemmas

    def aside(key):
        return key[0] in ignore

    return counts, known, aside, names


# --- loanwords: *Mark loanwords as known…* (the word lists' action; Setup offers it once) ----------------------- #
# One katakana loanword of the library the learner may know by sight: its spelling (what the Known mark writes), the
# store key, its uses in the library and "easy" (ticked to start) or "tricky" (made-in-Japan English, another source
# language: unticked).
Loan = namedtuple("Loan", "word key uses kind")
_LOANS = {}


def _loan_table():
    with _LOCK:
        if not _LOANS:
            from app import jlpt_data
            for line in jlpt_data.LOANWORDS.splitlines():
                spelling, kind = line.split("\t")
                _LOANS[spelling] = kind
        return _LOANS


_KATAKANA_WORD = re.compile("^[\u30a1-\u30fa\u30fc-\u30ff]+$")     # (analyzer's own range: letters and ー)


def _katakana(text):
    return bool(_KATAKANA_WORD.match(text or ""))


def loans(counts, known, aside=lambda key: False, names=frozenset()):
    """[`Loan`] — the library's words (`counts`, {key: uses}) whose spelling is one of the table's loanwords (JMdict:
    no kanji form, common across Japanese, 2 kana or more), not known, not set aside, and no name of the library
    (`names`: ジェダイ, ルーク stay off) — most used first, then by spelling. A key's spelling is its lemma's own
    letters (UniDic writes a loanword's lemma with its source: カメラ-camera) or, a katakana lemma's, its reading. Pure."""
    table = _loan_table()
    out = []
    for key, uses in counts.items():
        if uses <= 0 or known(key) or aside(key):
            continue
        lemma, reading = key
        spelling = lemma.split("-", 1)[0]
        kind = table.get(spelling)
        if kind is None and _katakana(spelling):        # (never a hiragana word by its reading: うん is no ウン)
            spelling, kind = reading, table.get(reading)
        if kind is None or spelling in names or lemma in names:
            continue
        out.append(Loan(spelling, key, uses, kind))
    out.sort(key=lambda loan: (-loan.uses, loan.word))
    return out


def read_loans(language, settings=None, store=None, user_files=None):
    """The loanword sheet's list (`loans`) for `language`'s library, or None (not Japanese, no store yet). Reads the
    disk: a worker's call."""
    got = _library(language, settings, store, user_files)
    if got is None:
        return None
    counts, known, aside, names = got
    return loans(counts, known, aside, names)


# --- grammar: found in the library's own lines (2.2) ------------------------------------------------------------ #
# A point's forms (jlpt_data.GRAMMAR_FORMS, compiled at build from its pattern and checked against its own examples):
# each form is pieces in order (a pattern's 〜 between them: anything may stand there, in the same sentence), each
# piece tokens in a row, each token (lemma, surface) — surface None when any form of the word counts (ことにした is
# 〜ことにする: 為る in any form), else the written form it must have where the grammar IS the form (なら, ましょう,
# たら: Sonic, 2026-12-18 § 9 Q6). `plain`: the point is also a plain word (もの 'thing', うち 'home', ところ, わけ,
# こと: Q7) — its count is shown with ≈ and only a sure line (the point last but sentence-final particles) is its
# example. `found`: the point matched its own examples at build; one that didn't is counted apart, never ranked.
Point = namedtuple("Point", "index id level pattern meaning formation plain found forms")
_POINTS = []
GRAMMAR_TAIL = frozenset()      # lemmas that may follow a plain-word point on a sure line (sentence-final grammar)


def points():
    """Every OpenJLPT grammar point (`Point`), in the table's order (its `index`): parsed once a process."""
    global GRAMMAR_TAIL
    with _LOCK:
        if not _POINTS:
            from app import jlpt_data
            forms = {}
            for line in jlpt_data.GRAMMAR_FORMS.splitlines():
                index, form = line.split("\t")
                pieces = tuple(tuple((tok.split("|") + [None])[:2] if "|" in tok else (tok, None)
                                     for tok in piece.split(" ")) for piece in form.split(" 〜 "))
                forms.setdefault(int(index), []).append(tuple(tuple(tuple(t) for t in p) for p in pieces))
            for n, line in enumerate(jlpt_data.GRAMMAR.splitlines()):
                pid, level, pattern, meaning, formation, flags = line.split("\t")
                _POINTS.append(Point(n, pid, level, pattern, meaning, formation, "≈" in flags, "?" not in flags,
                                     tuple(forms.get(n, ()))))
            GRAMMAR_TAIL = frozenset(jlpt_data.GRAMMAR_TAIL.split())
        return list(_POINTS)


def _form_at(tokens, form, where=None):
    """The token positions where `form` stands in one sentence's `tokens` (lemma, reading, surface, orth) — its pieces
    in order, each one's tokens in a row, the earliest such places — or None. `where`: {lemma: [positions, rising]}
    of `tokens` (`_positions`), so a piece is tried only where its first lemma stands (the matcher's hot loop)."""
    if where is None:
        where = _positions(tokens)
    at, spots, end = 0, [], len(tokens)
    for piece in form:
        n, found = len(piece), -1
        for j in where.get(piece[0][0], ()):
            if j < at:
                continue
            if j + n > end:
                break
            for k in range(n):
                lemma, surface = piece[k]
                tok = tokens[j + k]
                if tok[0] != lemma or (surface is not None and tok[2] != surface):
                    break
            else:
                found = j
                break
        if found < 0:
            return None
        spots.extend(range(found, found + n))
        at = found + n
    return spots


def _positions(tokens):
    """{lemma: [its positions in `tokens`, rising]} — one pass a sentence, read by every form `_form_at` tries."""
    where = {}
    for j, tok in enumerate(tokens):
        where.setdefault(tok[0], []).append(j)
    return where


def sentence_points(tokens, candidates):
    """{point index: sure} for one sentence: each of `candidates` ([`Point`], those whose lemmas the sentence holds)
    found in it in one of its forms — but never a point whose every token is a longer point's on this line (わけじゃない
    is 〜わけではない's, not also 〜わけだ's: Q5), a tie going to the point with more written forms checked (〜ものなら
    over 〜ものだ). `sure`: for a plain-word point, the point stands last but sentence-final grammar; True for the
    rest. Pure."""
    found = []
    where = _positions(tokens)
    for point in candidates:
        best = None
        for form in point.forms:
            spots = _form_at(tokens, form, where)
            if spots is not None:
                weight = (len(spots), sum(1 for piece in form for _l, s in piece if s is not None))
                if best is None or weight > best[1]:
                    best = (frozenset(spots), weight)
        if best is not None:
            found.append((point, best[0], best[1]))
    beaten = set()                  # heaviest first: only a heavier point can cover a lighter one's tokens
    heavy = sorted(found, key=lambda f: f[2], reverse=True)
    for i, (point, spots, weight) in enumerate(heavy):
        for _o, s, w in heavy[:i]:
            if w > weight and spots <= s:
                beaten.add(point.index)
                break
    out = {}
    for point, spots, weight in found:
        if point.index in beaten:
            continue
        sure = True
        if point.plain:
            last = max(spots)
            sure = all(tok[0] in GRAMMAR_TAIL for tok in tokens[last + 1:])
        out[point.index] = sure
    return out


def file_points(sentences):
    """{point index: ([sentence numbers], [sure sentence numbers])} for one file's `sentences` ([tokens] each, the
    token store's own, `WalkFile` order): each point's lines, found once per file on the indexer (a cache: a wipe
    finds them again). A point is tried only on the sentences holding every lemma of one of its forms (one set
    intersection a form): the in-order check runs on those alone. Pure."""
    where = {}
    for no, tokens in enumerate(sentences):
        for tok in tokens:
            where.setdefault(tok[0], set()).add(no)
    tried = {}
    for point in points():
        if not point.found:
            continue
        for form in point.forms:
            lemmas = {lemma for piece in form for lemma, _s in piece}
            sets = [where.get(lemma) for lemma in lemmas]
            if not all(sets):
                continue
            for no in set.intersection(*sorted(sets, key=len)):
                tried.setdefault(no, set()).add(point.index)
    every = points()
    out = {}
    for no in sorted(tried):
        for index, sure in sentence_points(sentences[no], [every[i] for i in sorted(tried[no])]).items():
            lines, sure_lines = out.setdefault(index, ([], []))
            lines.append(no)
            if sure:
                sure_lines.append(no)
    return out


# --- Generate's grammar table (SPEC § 2.2, § 3: `results/grammar_ja.json`) --------------------------------------- #
GRAMMAR_FILE = "grammar_ja.json"
GRAMMAR_VERSION = 3     # 2: folded off the Generate from its clear lines (`clear`: their file's digest; `range`)
#                         3: each point keeps up to EXAMPLES lines (`examples`: the Stats grammar card, 2A)
CLEAR_FILE = "grammar_clear_ja.bin"     # the Generate's part: each counted file's clear lines, one bit a sentence
_CLEAR_MAGIC = b"SURASURA-CLEAR 1\n"
BASICS = 0.05           # a point on more than this share of the library's lines is a basic (its folded row)
EXAMPLES = 6            # candidate example lines a point keeps: one a file, the study order's first files
_BATCH = 256            # counted files whose kept grammar is read in one store query


def _np():
    """numpy, at first use only (the token store's door to it: `token_index._np`)."""
    from app import token_index
    return token_index._np()


def clear_bits(sentences, counted, unclear):
    """A file's clear lines as `ClearLines` keeps them: one bit a sentence, set where the walk counted a word and left
    none to learn (`counted` − `unclear`), `np.packbits`' order (bytes)."""
    np = _np()
    bits = np.zeros((sentences + 7) // 8 * 8, dtype=bool)
    counted = np.asarray(counted, dtype=np.int64)
    bits[counted[counted < sentences]] = True
    unclear = np.asarray(unclear, dtype=np.int64)
    bits[unclear[unclear < sentences]] = False
    return np.packbits(bits).tobytes()


class ClearLines:
    """The Generate's part of the grammar table (option D, the lead's ruling 2026-12-18 19:2x): each counted file's
    **clear** lines (the walk's *Known sentences* none of whose words is left to learn) as one bit a sentence, in the
    study order, and the set-aside files' paths — written beside the list (`write`: `CLEAR_FILE`, temp + replace), a
    few numpy steps a batch of files (≈ 1 bit a sentence: lib20k ≈ 1 MB). The table itself is folded from it OFF the
    Generate (`refresh`: the window's background step after it, or the Grammar view's first open), so a Generate reads
    no kept grammar and finds none. The same input writes the same bytes (the plan-file hash list)."""

    def __init__(self):
        self.files = []         # [its row path (`Source Path`: from the data folder), study place, sentences]
        self.pending = []       # (sentences, counted, unclear) not packed yet
        self.chunks = []        # packed bits, a batch at a time
        self.met = []           # the set-aside files' row paths
        self.failed = None      # what stopped the packing (then nothing is written: never the learner's Generate)

    def file(self, path, rel, place, sentences, counted, unclear):
        """One counted file as the walk passed it (as `GrammarTally.file`), named `rel` as the run's rows name it."""
        if self.failed is not None:
            return
        self.files.append([rel, place, sentences])          # (never `path`: the bytes name no folder)
        self.pending.append((sentences, counted, unclear))
        if len(self.pending) >= _BATCH:
            try:
                self._pack()
            except Exception as e:
                self.failed = e
                print(f"Warning: could not keep the grammar table's lines: {e}")

    def _pack(self):
        if not self.pending:
            return
        np = _np()
        sizes = np.array([b[0] for b in self.pending], dtype=np.int64)
        room = (sizes + 7) // 8 * 8                                     # a file's bits end on a byte
        base = np.cumsum(room) - room
        bits = np.zeros(int(room.sum()), dtype=bool)
        for at, want in ((1, True), (2, False)):                       # counted, then the unclear taken out
            lens = [len(b[at]) for b in self.pending]
            got = np.fromiter(chain.from_iterable(b[at] for b in self.pending), dtype=np.int64, count=sum(lens))
            keep = got < np.repeat(sizes, lens)                         # (a line past the file's count: never clear)
            bits[(got + np.repeat(base, lens))[keep]] = want
        self.chunks.append(np.packbits(bits).tobytes())
        self.pending = []

    def write(self, path):
        """The file at `path` (temp + replace): a magic line, the head's length, its JSON (lines, files, met), the
        bits."""
        import json
        if self.failed is None:
            self._pack()
        if self.failed is not None:
            raise RuntimeError(f"its lines weren't kept: {self.failed}")
        head = json.dumps({"version": 1, "lines": sum(f[2] for f in self.files), "files": self.files,
                           "met": self.met}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        with open(path + ".tmp", "wb") as f:
            f.write(_CLEAR_MAGIC + b"%d\n" % len(head) + head)
            for chunk in self.chunks:
                f.write(chunk)
        os.replace(path + ".tmp", path)
        return len(self.files)


def clear_places(results_dir):
    """{study place: the file's row path} of the last Japanese Generate's counted files — the clear lines' head only
    (`ClearLines.write`: its bits never read), or {} (none, another format, damaged). The Stats grid's groups (3B)
    name the show each place is in."""
    import json
    try:
        with open(os.path.join(results_dir, CLEAR_FILE), "rb") as f:
            first = f.read(len(_CLEAR_MAGIC) + 24)
            if not first.startswith(_CLEAR_MAGIC):
                return {}
            at = first.index(b"\n", len(_CLEAR_MAGIC))
            size = int(first[len(_CLEAR_MAGIC):at])
            f.seek(at + 1)
            head = json.loads(f.read(size))
        if head.get("version") != 1:
            return {}
        return {place: row for row, place, _sentences in head["files"] if type(place) is int}
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        return {}


def read_clear(results_dir):
    """The last Japanese Generate's clear lines (`ClearLines.write`): (head, bits, digest) — the digest names these
    bytes (the table folded from them carries it) — or None (none, another format, damaged)."""
    import hashlib
    import json
    try:
        with open(os.path.join(results_dir, CLEAR_FILE), "rb") as f:
            data = f.read()
        if not data.startswith(_CLEAR_MAGIC):
            return None
        at = data.index(b"\n", len(_CLEAR_MAGIC))
        size = int(data[len(_CLEAR_MAGIC):at])
        head = json.loads(data[at + 1:at + 1 + size])
        bits = data[at + 1 + size:]
        if head.get("version") != 1 or sum((f[2] + 7) // 8 for f in head["files"]) != len(bits):
            return None
        return head, bits, hashlib.blake2b(data, digest_size=16).hexdigest()
    except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError):
        return None


class GrammarTally:
    """The grammar table, summed over the counted files in the study order (`refresh` feeds it a Generate's clear
    lines, `file_bits`; `file` takes a walk's numbers): the file's kept grammar (`Store.grammar_hits`, found once a file by `Store.update_grammar`) read a batch of files at
    a time and folded into one row a point — its lines, its **clear** lines (the walk's *Known sentences*: holding a
    counted word, none left to learn — the lines where the point is the one new thing), its files, the study order's
    first file holding it and a few sure lines to choose its example from. The set-aside files (watched, Finished)
    only say a point was met (`met`). Holds one batch's lines, never every file's: O(the hits) a Generate, one query a
    batch. `write` picks each example by the length window 例文 reads (`sentence_corpus.length_range`) from one
    `some_texts` read and writes the table (temp + replace)."""

    def __init__(self, store):
        self.store = store
        self.pending = []       # [(path, study place, sentences, its clear lines' bits — `clear_bits`)]
        self.sums = None        # per point: lines, clear, files, first place, examples kept — numpy, at the first fold
        self.examples = {}      # point index -> [clear sure (path, line)], the study order's first files, EXAMPLES at most
        self.sure = {}          # point index -> [sure (path, line)], the same way (the example when it has no clear one)
        self.lines = 0          # the counted files' sentences (the basics' share)
        self.files = self.unread = 0
        self.seen = set()       # points met in a set-aside file

    def file(self, path, place, sentences, counted, unclear):
        """One counted file as the walk passed it: its `sentences` (all), `counted` (`WalkFile.counted_lines`) and
        `unclear` (the sentence numbers the walk left with a word to learn, ascending)."""
        self.file_bits(path, place, sentences, clear_bits(sentences, counted, unclear))

    def file_bits(self, path, place, sentences, bits):
        """One counted file, its clear lines as `ClearLines` kept them (`clear_bits`' bytes)."""
        self.lines += sentences
        self.files += 1
        self.pending.append((path, place, sentences, bits))
        if len(self.pending) >= _BATCH:
            self.flush()

    def flush(self):
        """The pending files folded in at once: a file's kept grammar is three arrays (`Store.grammar_arrays`), so the
        batch is one row of segments (a point in a file) over one mask of its clear lines — every point's lines, clear
        lines, files and first place a few numpy steps a batch, never a Python step a line or a point. Python runs only
        for the example lines a point still lacks (EXAMPLES each at most: O(points) a Generate)."""
        if not self.pending:
            return
        try:
            kept = self.store.grammar_arrays([path for path, *_rest in self.pending])
        except Exception as e:      # a store that can't be read: the batch counts as unread, the Generate goes on
            print(f"Warning: could not read the kept grammar: {e}")
            kept = {}
        batch = []
        for path, place, sentences, bits in self.pending:
            found = kept.get(path)
            if found is None:
                self.unread += 1            # not found yet (a store that couldn't be read for it): counted next time
            elif len(found[0]):
                batch.append((path, place, sentences, bits, None, found))
        self.pending = []
        if batch:
            try:
                self._fold(batch)
            except Exception as e:  # a kept row that doesn't read as arrays: the batch unread, the Generate goes on
                print(f"Warning: could not count the kept grammar: {e}")
                self.unread += len(batch)

    def _fold(self, batch):
        from app.token_index import GRAMMAR_SURE, _np
        np = _np()
        if self.sums is None:   # lines, clear, files, first place (-1: none yet), examples, sure lines kept
            self.sums = np.zeros((6, len(points())), dtype=np.int64)
            self.sums[3] = -1
        n_pts = len(self.sums[0])
        paths = [b[0] for b in batch]
        k = np.array([len(b[5][0]) for b in batch])                     # each file's points
        m = np.array([len(b[5][2]) for b in batch])                     # ... and their lines
        n = np.array([b[2] for b in batch], dtype=np.int64)             # ... and its sentences
        pts = np.concatenate([b[5][0] for b in batch]).astype(np.intp)
        vals = np.concatenate([b[5][2] for b in batch])
        lines = (vals & (GRAMMAR_SURE - 1)).astype(np.int32)
        sure = vals >= GRAMMAR_SURE
        starts = (np.concatenate([b[5][1][:-1] for b in batch]).astype(np.int64)
                  + np.repeat(np.cumsum(m) - m, k))                    # each segment's first line in `lines`
        ends = np.append(starts[1:], len(vals))
        last = np.maximum.reduceat(lines[ends - 1], np.cumsum(k) - k)  # each file's last point line (a segment's last
        nbits = np.array([len(b[3]) * 8 for b in batch], dtype=np.int64)    # is its highest): a line past the walk's
        n = np.maximum(np.maximum(n, nbits), last + 1)                  # own count lands in the file's never-clear room
        base = np.cumsum(n) - n
        clear = np.zeros(int(n.sum()), dtype=bool)                      # clear = counted − unclear: the file's bits
        bits = np.unpackbits(np.frombuffer(b"".join(b[3] for b in batch), dtype=np.uint8)).astype(bool)
        clear[np.arange(len(bits)) + np.repeat(base - (np.cumsum(nbits) - nbits), nbits)] = bits
        hit = clear[lines + np.repeat(base, m)]
        seg_lines = ends - starts
        lines_at, clear_at, files_at, first_at, ex_at, sure_at = self.sums
        lines_at += np.bincount(pts, weights=seg_lines, minlength=n_pts).astype(np.int64)
        clear_at += np.bincount(pts, weights=np.add.reduceat(hit, starts, dtype=np.int64),
                                minlength=n_pts).astype(np.int64)
        files_at += np.bincount(pts, minlength=n_pts)
        place = np.repeat(np.array([b[1] for b in batch], dtype=np.int64), k)
        first, first_seg = np.unique(pts, return_index=True)            # the batch's earliest file a point (in order)
        new = first_at[first] < 0
        first_at[first[new]] = place[first_seg[new]]
        file_of = np.repeat(np.arange(len(batch)), k)
        # The example lines: a point's first clear sure line a file (`examples`), and its first sure line a file (`sure`,
        # read only while it has no clear one), the study order's first files, EXAMPLES each.
        for want, count, held in ((hit & sure, ex_at, self.examples), (sure, sure_at, self.sure)):
            segs = np.flatnonzero(count[pts] < EXAMPLES)               # the points still short of them, alone
            if not len(segs):
                continue
            size = seg_lines[segs]
            head = np.cumsum(size) - size
            at = np.arange(int(size.sum())) - np.repeat(head - starts[segs], size)     # their lines in `lines`
            first_line = np.minimum.reduceat(np.where(want[at], at, len(vals)), head)  # each one's first wanted
            found = first_line < len(vals)
            segs, first_line = segs[found], first_line[found]
            if not len(segs):
                continue
            cand = pts[segs]
            order = np.argsort(cand, kind="stable")                     # a point's candidates in file order ...
            ranked = cand[order]
            group = np.flatnonzero(np.r_[True, ranked[1:] != ranked[:-1]])
            rank = np.empty(len(cand), dtype=np.int64)
            rank[order] = np.arange(len(cand)) - np.repeat(group, np.diff(np.r_[group, len(cand)]))
            keep = np.flatnonzero(rank < EXAMPLES - count[cand])        # ... as many as it lacks
            for index, f, no in zip(cand[keep].tolist(), file_of[segs[keep]].tolist(),
                                    lines[first_line[keep]].tolist()):
                held.setdefault(index, []).append((paths[f], no))
            count += np.bincount(cand[keep], minlength=n_pts)

    def met(self, paths):
        """The set-aside files' points: met (watched or Finished), whatever their lines."""
        paths = list(paths)
        for at in range(0, len(paths), _BATCH):
            for pts, _offs, _lines in self.store.grammar_arrays(paths[at:at + _BATCH]).values():
                self.seen.update(pts.tolist())

    def table(self, settings, rel):
        """The table as `write` writes it (a dict): every point with a line in the counted files (table order), the
        points met in set-aside files, the library's lines and the files whose grammar wasn't found yet."""
        from app import sentence_corpus
        self.flush()
        every = points()
        lo, hi, own_lo, own_hi = sentence_corpus.length_range(settings)
        held = [] if self.sums is None else self.sums[2].nonzero()[0].tolist()     # the points with a line
        candidates = {index: self.examples.get(index) or self.sure.get(index) or [] for index in held}
        texts = {}

        def read(pairs):            # the texts of (path, line) pairs not read yet, one `some_texts`
            asked = {}
            for path, no in pairs:
                if no not in texts.get(path, ()):
                    asked.setdefault(path, set()).add(no)
            for path, got in (self.store.some_texts({p: sorted(n) for p, n in asked.items()}) if asked else {}).items():
                texts.setdefault(path, {}).update(got or {})
        # Each point's first candidate first, then the rest (EXAMPLES a point at most, all of them written).
        read(found[0] for found in candidates.values() if found)
        # (since GRAMMAR_VERSION 3 every candidate is written, so the rest are read too: one `some_texts`, off the
        # Generate — the window's background step folds the table)
        read(pair for found in candidates.values() if found for pair in found[1:])

        def examples(index):
            """The point's lines, its example (`example`'s rule) first, then the rest of its candidates in the
            study order: up to EXAMPLES, each one a file (the Stats grammar card shows them; no read at its hover)."""
            cands = [(path, no, ((texts.get(path) or {}).get(no) or "")) for path, no in candidates[index]]
            cands = [c for c in cands if c[2] and len(c[2]) <= hi]
            pick = (next((c for c in cands if own_lo <= len(c[2]) <= own_hi), None)
                    or next((c for c in cands if lo <= len(c[2])), None) or (cands[0] if cands else None))
            if pick is None:
                return []
            return [[rel(c[0]), c[1], c[2]] for c in [pick] + [c for c in cands if c is not pick]][:EXAMPLES]

        out = []
        for index in held:
            lines, clear, files, first = self.sums[:4, index].tolist()
            point = every[index]
            shown = examples(index)
            out.append({"id": point.id, "level": point.level, "lines": lines, "clear": clear, "files": files,
                        "first": first, "basic": bool(self.lines) and lines > BASICS * self.lines,
                        "example": shown[0] if shown else None, "examples": shown})
        from app import jlpt_data
        return {"version": GRAMMAR_VERSION, "openjlpt": jlpt_data.OPENJLPT, "lines": self.lines, "files": self.files,
                "unread": self.unread, "points": out,
                "met": [every[i].id for i in sorted(self.seen)]}

    def write(self, path, settings, rel, stamp=None, keep=None):
        """`table` written to `path` (temp + replace) with `stamp`'s keys — unless `keep()` says False just before —
        `rel(path)` names a file as the run's rows do (`Source Path`)."""
        import json
        payload = {**self.table(settings, rel), **(stamp or {})}
        if keep is not None and not keep():
            return payload
        temp = f"{path}.{os.getpid()}-{threading.get_ident()}.tmp"     # the window's fold and the step's never share one
        try:
            with open(temp, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
            os.replace(temp, path)
        finally:
            if os.path.exists(temp):
                os.remove(temp)
        return payload


def fold(results_dir, store, settings, clear=None, keep=None, data_dir=None):
    """The grammar table folded from the last Generate's clear lines (`read_clear`, or `clear` as read) and the store's
    kept grammar, written to `GRAMMAR_FILE` (`GrammarTally.write`) with the clear lines' digest and the length window
    it picked its examples by (`range`: what makes it current, `current`) -> its dict, or None (no clear lines: no
    Japanese Generate yet). `keep()`: asked just before the write, False leaves the file there (the view's fold: the
    step wrote a current table meanwhile). Reads the store only (`grammar_arrays`, `some_texts`): ≈ 0.3 s lib2k,
    ≈ 3 s lib20k."""
    from app import sentence_corpus
    clear = clear if clear is not None else read_clear(results_dir)
    if clear is None:
        return None
    head, bits, digest = clear
    if data_dir is None:
        from app.path_utils import get_data_path
        data_dir = get_data_path("ja")

    def where(row):             # a row path from the data folder (one off its drive: whole, with "/")
        return os.path.normpath(os.path.join(data_dir, row))
    tally = GrammarTally(store)
    rel, at = {}, 0
    for row, place, sentences in head["files"]:
        path = where(row)
        size = (sentences + 7) // 8
        tally.file_bits(path, place, sentences, bits[at:at + size])
        at += size
        rel[path] = row
    try:
        tally.met([where(row) for row in head["met"]])     # the grammar met in what was watched
    except Exception as e:
        print(f"Warning: could not read the grammar of what you watched: {e}")
    return tally.write(os.path.join(results_dir, GRAMMAR_FILE), settings,
                       lambda path: rel.get(path) or path.replace("\\", "/"),
                       stamp={"clear": digest, "range": list(sentence_corpus.length_range(settings))}, keep=keep)


def current(table, clear, settings):
    """Was `table` folded from these clear lines (`read_clear`'s) at the length window `settings` name now?"""
    from app import sentence_corpus
    return (table is not None and clear is not None and table.get("clear") == clear[2]
            and table.get("range") == list(sentence_corpus.length_range(settings)))


def grammar_now(settings, results_dir=None, path=None, data_dir=None):
    """The Grammar view's read (a worker's): the table, folded at once when the last Generate's clear lines are newer
    than it (the view opened before the background step ran: the lead's ruling, option D) from the store read only,
    and kept unless the step wrote a current one meanwhile; with no clear lines, the table there as it is (None:
    none). Its `unread` > 0: the one-time grammar fill is still under way (the view says it is getting ready). Never
    raises: a fold that fails returns the table there (or None)."""
    from app.path_utils import get_user_file
    results_dir = results_dir or get_user_file("results")
    table = read_grammar(results_dir)
    try:
        clear = read_clear(results_dir)
        if clear is None or current(table, clear, settings):
            return table
        from app import token_index
        store = token_index.open_reader("ja", path)
        if store is None:
            return table
        try:
            return fold(results_dir, store, settings, clear, data_dir=data_dir, keep=lambda: _keep(results_dir, clear,
                                                                                                    settings))
        finally:
            store.close()
    except Exception as e:
        print(f"Warning: could not fold the grammar table: {e}")
        return table


def _keep(results_dir, clear, settings):
    """The view's fold of `clear` may be written: those are still the newest clear lines (a newer Generate's step
    writes its own) and the table there isn't already current for them (the step's, written meanwhile)."""
    now = read_clear(results_dir)
    return now is not None and now[2] == clear[2] and not current(read_grammar(results_dir), now, settings)


FILL_BATCH = 64         # files whose grammar the background step finds a transaction (a kill loses one batch at most)


def refresh(language, settings, results_dir=None, path=None, store=None, data_dir=None):
    """The background step after a Japanese Generate (the window's `grammar` job, below normal priority, never beside
    a Generate: `chores`): the one-time grammar fill — each file's JLPT grammar found once, `FILL_BATCH` files a
    transaction, so a stop keeps what it found and the next step goes on from there — then the table folded from the
    Generate's clear lines (`fold`) unless it is current with nothing left unread. -> (files filled, the table or
    None). Japanese only."""
    if language != "ja":
        return 0, None
    from app.path_utils import get_user_file
    from app import token_index
    results_dir = results_dir or get_user_file("results")
    own = store is None
    store = token_index.open_store("ja", path) if own else store
    try:
        filled = store.update_grammar(batch=FILL_BATCH)
        clear, table = read_clear(results_dir), read_grammar(results_dir)
        if clear is None:
            return filled, None
        if not filled and current(table, clear, settings) and not table.get("unread"):
            return 0, table
        return filled, fold(results_dir, store, settings, clear, data_dir=data_dir)
    finally:
        if own:
            store.close()


def read_grammar(results_dir):
    """The last Japanese Generate's grammar table (`GrammarTally.table`'s dict), None when there is none or it can't be
    read (another version: none)."""
    import json
    try:
        with open(os.path.join(results_dir, GRAMMAR_FILE), encoding="utf-8") as f:
            got = json.load(f)
        return got if got.get("version") == GRAMMAR_VERSION else None
    except (OSError, ValueError, AttributeError):
        return None
