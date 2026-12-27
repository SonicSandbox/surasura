"""Names are one word, not pieces (Settings -> Language & Parsing).

A name the dictionary lacks is cut by the tagger into pieces that are words or letters of their own — トゥー
(read ツー) + リ, グリム + ジョー, モーサ + ヤ — and the pieces then count as those words: a name's syllables fill the
head of the list, and a learner who knows ジョー meets グリムジョー as nothing new. `analyzer.join_affixes`, the one
place every Japanese caller reads words through, keeps such a name ONE word:

  Katakana names (logic.names_katakana) — Japanese-wide, no name list: a run of katakana the tagger cuts into
    pieces is ONE word when neither JPDB 2024 nor Jiten has a headword spelled like it and at least one piece is
    no common word (a name, a letter, a particle, a word the dictionary lacks: トゥー + リ, グリム + ジョー). A run
    of common words the lists don't carry as one (パーキング + スペース) stays in pieces, as a compound does; so does
    a run that is one piece repeated (ブンブン + ブンブン, アア + アッ), a stutter — a piece cut off with ッ, then
    a word starting with the same sound (バッ + バカ) — and a run made only of interjections, every piece one the
    tagger reads as an interjection (アッ + ハハ, ウワ + アア): laughter and cries, not a name. A run a headword
    spells is that dictionary word: the compound and affix joins make it one where their tables hold it; where they
    don't (a word too rare for them), it is one word as an unlisted run is, when a piece is no common word (ブ, read
    as the prefix 無, + シン: the word ブシン). A run's last piece that heads a word the text goes on writing in
    hiragana is that word's, not the name's: サクサク + ジャ + がいも is サクサク and ジャがいも (ジャガイモ, a headword).

  Names that recur in the library (logic.names_recurring) — a run of common words the katakana rule leaves in pieces
    (リム + ハイ, ヒラ + マン) is ONE word when the library keeps using it as one: its least-used piece is, as a word,
    at least 70% of the time inside this run ("stickiness"), and the run has 3+ uses. A run once joined stays joined
    until its stickiness falls below 50%, so a growing library doesn't make a name flicker in and out.

  Kanji names (logic.names_kanji) — a run of 2-5 tokens the tagger cuts (一 + 護, 赤 + 音, 巫 + 女子) whose whole
    spelling is a person's name in JMnedict (a surname or a given name) and no dictionary word, 8 characters at most,
    is ONE word where nothing says its pieces are words there: no piece is grammar (a particle, a verb, an adjective…
    — except a name's linking ノ / ヶ / 之 inside it: 卯ノ花), it doesn't start with a suffix or end with a prefix, a
    number in it comes with a person's name (夜 + 一) and none comes right before it (１０ + 円玉), it is not a name the
    tagger knows + a suffix (マリア + 様) or a plural suffix last (お光 + 達), and not a surname + a given name the
    tagger reads as such whose whole is no surname (宮崎 + 駿 is a full name, two words). JMnedict's long tail spells
    many chance meetings of two words, so the library decides too: the name joins once the library holds it 3+ times.

  A work's own kanji terms (logic.names_work_terms) — a story coins kanji words no dictionary holds (斬魄刀, 霊圧,
    写輪眼) and names the names dictionary lacks, and the tagger cuts them into single kanji (斬 + 魄 + 刀). A run of
    two or more tokens read as one kanji each (a word, a number or a kanji the tagger reads as a symbol) that the
    rules above leave in pieces is ONE word when the library keeps using it as one — the katakana gauge: its uses are
    at least 70% of the uses of its least-used kanji standing alone, with 3+ uses, and once joined it stays until that
    falls below 50% — and nothing says it is words: no piece is grammar (a name's linking 之 aside, as above), it
    doesn't end in an honorific, a plural or a position word (谷 + 君, 前), it is not numbers alone, and no
    dictionary lists the spelling — JMdict (鄭寧 is Sōseki's 丁寧), the compound and affix joins, a kanji name.
    Transcripts whose captions YouTube generated count toward nothing (the captioner misspells a word the same way
    every time), though a term joins there too.

These use the whole library, not one sentence, so they are tables: at index time each file's candidates are recorded
in the token store (`Record`); after indexing the tables are computed (`compute_tables`) and stored there; and every
caller applies the same tables — join_affixes on live text (`join_library`), the token store on its cached tokens
(`apply_spans`). Before the first index, or with an empty library, there is no table and names split as the rules
above leave them. Library-made joins never reach shared data: the パターン builder and the reference-data build read
text without them (join_affixes(..., library=False)).

A joined name is keyed as the tagger keys that spelling when it reads it whole: as that word, when the tagger reads
the spelling alone as one word it knows (so a name read whole in one sentence and cut in the next is one row); else
as a word its dictionary lacks — the spelling as the lemma, no reading (never the pieces' readings run together).

Ignore names (logic.ignore_names, off by default) — a learner still learns names, unless they choose not to: then a
name is an ignored word everywhere, off the list and never an unknown in a sentence. What is a name: a word the
tagger's dictionary knows and tags as a person's name (固有名詞 人名), a katakana name made one word above, and a kanji name
the library's table joins. Not a name: a spelling UniDic also lists as a common word said the same way (ひかり is 光
'light', 悪魔 'devil' — the tag there is the tagger's guess between two words that look and sound alike), a name keyed
as a common word is (麻衣 is keyed マイ, as マイ 'my' is: ignoring it would hide the word), a single kana, a word the
dictionary doesn't know at all (its tag is a guess), a katakana word the lists carry, one word above only because its
pieces are no words (ブシン, ハアッ, コスパ — as often a word as a name), and the katakana runs and kanji terms the library
repeats, which are as often terms, places and titles as people. The token store records each file's names as it
indexes it (`Record`), keeps the library's after indexing (`name_words`), and token_index.ignored_names is the one
reader every ignore set calls.
"""
import hashlib
import json
import os
import re
import threading
import time
from array import array
from bisect import bisect_left
from collections import Counter, namedtuple
from itertools import accumulate

from app.unicode_ranges import HAN

# Katakana letters, ー and the iteration marks ヽヾ — never ・, which separates the parts of a name.
_KATAKANA = re.compile(r"^[ァ-ヺー-ヾ]+$")
_KATAKANA_TEXT = re.compile(r"[ァ-ヺー-ヾ]+")
# Any katakana in a line's text (half-width too, which is read as katakana): most lines hold none, and skip the rest.
_ANY_KATAKANA = re.compile("[ァ-ヺー-ヾ\uff66-\uff9f]")
# What stays in pieces whatever the run: the marks the tagger leaves at a run's ends (ダメーーッ is ダメ + marks).
_MARKS = "補助記号"
# A piece the tagger reads as an interjection (アッ, ハハ): a run of nothing else is laughter or a cry, in pieces.
_INTERJECTION = "感動詞"

_katakana_headwords = []    # [Spellings] once read; [None] when the table can't be read
_person_names = []          # [PersonNames] once read (only where files are indexed); [None] when it can't be read
_whole = {}                 # spelling -> the tagger's feature for it read alone as one known word, or None
_listed = {}                # spelling -> the features of every word UniDic lists spelled so (`_listed_as`)
_tagger = []                # the tagger that reads a spelling alone, made on the first join

# Names that recur in the library.
STICKY = 0.7        # a run joins once this share of its least-used piece's uses (as a word) are inside it...
KEEP = 0.5          # ...and, joined, stays joined down to this share: a growing library doesn't flip it back and forth
FLOOR = 3           # uses in the library before a run can join (a coincidence rarely recurs)
REFRESH = 30.0      # seconds: how often a long-lived process (the dashboard, Junban) looks for newer tables

# Ignore names: how many of the tagger's best readings of a spelling alone are looked through for the words UniDic
# lists spelled so — a short spelling has only a handful.
READINGS = 10
_PROPER = "固有名詞"

# Kanji names.
SURNAME, GIVEN = 1, 2
_HAN = re.compile(f"[{HAN}]")
_NOT_IN_A_NAME = frozenset(("助詞", "助動詞", "動詞", "形容詞", "連体詞", "代名詞", "接続詞", "感動詞"))
_NAME_LINKS = frozenset(("ノ", "ヶ", "ケ", "之"))
_BREAKS = ("補助記号", "空白")
_NO_START = frozenset(_BREAKS) | _NOT_IN_A_NAME | {"接尾辞"}     # what no name starts with (kanji_name's guards)
_HIRAGANA = re.compile(r"^[ぁ-ゖー]+$")
_library = {"tables": None, "at": None, "pinned": False, "stamp": None}
# Each language's tables apart (§ Chinese below): a process reading both never applies one's to the other's text.
_libraries = {"ja": _library, "zh": {"tables": None, "at": None, "pinned": False, "stamp": None}}

# A work's own kanji terms.
_TERM_LAST = frozenset("君様殿氏達等共方内中外上下前後間")   # an honorific, a plural or a position word ends no term
_COUNTED = frozenset("cg")      # a piece's kind (term_runs): c a word, g grammar — counted; n a number, x no word
_RIDERS = []                    # [what may ride on a kanji and read as nothing], made on first use (`_riders`)
# What no reading makes a kanji, tested first on each one-character token: ASCII, punctuation, kana, the full-width
# forms (々 and 〇, U+3005 and U+3007, are Han), and anything before the CJK radicals (U+2E80).
_NO_KANJI = frozenset(map(chr, [*range(0x80), *range(0x2000, 0x2070), *range(0x3000, 0x3100),
                                *range(0xFF00, 0xFFF0)])) - {chr(0x3005), chr(0x3007)}
_RADICALS = chr(0x2E80)
_jmdict_kanji = []              # [{spelling asked: does JMdict spell it}]; [None] when the list can't be read
_JMDICT_LOCK = threading.Lock()  # one reading of the list at a time, whichever thread asks


class Spellings:
    """A set of spellings kept as the sorted hashes of their text, looked up by bisection: a few MB for hundreds of
    thousands of spellings where a set of strings takes tens. The hashes are this process's own (made as the table is
    read), so nothing is stored but the spellings. Kept in PARTS parts by the hash's last bits, each sorted alone: one
    sort of a whole table is one call that holds the interpreter's lock, and the window's thread, through it
    (WORD-LOOK)."""
    __slots__ = ("_parts",)
    PARTS = 64              # a power of two

    def __init__(self, spellings):
        parts, last = [[] for _ in range(self.PARTS)], self.PARTS - 1
        for key in map(hash, spellings):
            parts[key & last].append(key)
        self._parts = [array("q", sorted(part)) for part in parts]

    def __contains__(self, text):
        key = hash(text)
        keys = self._parts[key & (self.PARTS - 1)]
        at = bisect_left(keys, key)
        return at < len(keys) and keys[at] == key

    def __len__(self):
        return sum(map(len, self._parts))


class PersonNames:
    """JMnedict's surnames and given names: `get(spelling)` -> its bits (1 a surname, 2 a given name), 0 for none."""
    __slots__ = ("_surnames", "_given")

    def __init__(self, surnames, given):
        self._surnames, self._given = Spellings(surnames), Spellings(given)

    def starts(self, text):
        return True             # a name can start with anything: the search leans on the guards instead

    def get(self, text):
        return (SURNAME if text in self._surnames else 0) | (GIVEN if text in self._given else 0)


class _Names(dict):
    """A library table's kanji names ({spelling: bits}) with every shorter start of one (0), for live text: a run whose
    spelling so far starts no name stops there; `get` is None for such a spelling."""

    def starts(self, text):
        return text in self


def katakana_headwords():
    """Every kana headword of JPDB 2024 and Jiten, in katakana (app/katakana_data.py), as `Spellings` — or None when
    the table can't be read: then no katakana run is joined (a missing table must never make every run a name)."""
    if not _katakana_headwords:
        try:
            from app import katakana_data
            _katakana_headwords.append(Spellings(katakana_data.katakana_headwords()))
        except Exception:
            _katakana_headwords.append(None)
    return _katakana_headwords[0]


def person_names():
    """JMnedict's surnames and given names with a kanji that are no dictionary word (app/name_data.py), as
    `PersonNames` — read only where files are indexed (the token store records the candidates; a process that only
    applies a library's tables never reads it); None when the table can't be read: no kanji run is then a
    candidate."""
    if not _person_names:
        try:
            from app import name_data
            _person_names.append(PersonNames(name_data.surnames(), name_data.given_names()))
        except Exception:
            _person_names.append(None)
    return _person_names[0]


def jmdict_words(spellings):
    """Which of `spellings` JMdict spells — a kanji form of one of its entries (app/jmdict_data.py) — a frozenset: a
    run of kanji spelled as one is a dictionary word, never a work's own term. Asked only where the library's tables
    are computed, and only of spellings that could be a term: the list is read for a spelling not asked before, and
    only the answers are kept — never the list's 233,000 forms, for a few dozen answers. None when the list can't be
    read (or holds nothing): then no run is a term — an unreadable list must never pass every spelling."""
    with _JMDICT_LOCK:
        if not _jmdict_kanji:
            _jmdict_kanji.append({})
        answers = _jmdict_kanji[0]
        if answers is None:
            return None
        new = set(spellings).difference(answers)
        if new:
            found = _jmdict_find(new)
            if found is None:
                _jmdict_kanji[0] = None
                return None
            answers.update((spelling, spelling in found) for spelling in new)
        return frozenset(spelling for spelling in spellings if answers[spelling])


def _jmdict_find(spellings):
    """Those of `spellings` (a set) that are a kanji form in app/jmdict_data.py's list, read now — None when the list
    can't be read or holds nothing."""
    try:
        from app import jmdict_data
        forms = jmdict_data.kanji_forms().replace("\t", "\n").split("\n")
    except Exception:
        return None
    return spellings.intersection(forms) if any(forms) else None


def _read(word):
    """A node's text as the tagger read it (analyzer._read): ﾄｩｰﾘ is read トゥーリ."""
    return word.feature.orth or word.surface


def _katakana(text):
    """ひらがな in カタカナ: one spelling for a headword lookup (the headwords are kept in katakana)."""
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in text)


def _heads_a_kana_word(words, last):
    """Does words[last] — a katakana run's last piece — head a word the text goes on writing in hiragana? ジャ +
    がい + も (or ジャ + が + いも) is ジャがいも, the headword ジャガイモ written half in each script: two or more tokens
    of the hiragana right after it, up to the next break, spell a headword with it — the tagger cutting that hiragana
    too, as it cuts no particle or suffix that follows a name — ending where a word can end (never on a prefix: お
    belongs to the 話 after it). Never one token alone, and never grammar alone: a name's own particle or honorific
    (トゥーリは, ミロナイと, ダンさん) makes no word with its last piece, though リハ, ナイト and ダンサン are words."""
    nxt = last + 1
    if nxt >= len(words) or getattr(words[nxt], "white_space", "") or not _HIRAGANA.match(_read(words[nxt])):
        return False
    listed = katakana_headwords()
    spelling, content = _read(words[last]), False
    for k in range(nxt, len(words)):
        w = words[k]
        text = _read(w)
        if not _HIRAGANA.match(text) or (k > nxt and getattr(w, "white_space", "")):
            break
        spelling += _katakana(text)
        content = content or w.feature.pos1 not in _NOT_IN_A_NAME
        if k > nxt and content and w.feature.pos1 != "接頭辞" and spelling in listed:
            return True
    return False


def katakana_runs(words):
    """(start, end) of every run of two or more tokens written only in katakana with nothing between them, trimmed of
    the marks the tagger leaves at its ends — and of a last piece that heads a word the text goes on writing in
    hiragana (`_heads_a_kana_word`). Found in the line's text as read, then mapped back to its tokens: the tokens
    wholly inside a stretch of katakana."""
    texts = [w.feature.orth or w.surface for w in words]
    line = "".join(texts)
    if not _KATAKANA_TEXT.search(line):
        return
    ends = list(accumulate(map(len, texts)))
    for m in _KATAKANA_TEXT.finditer(line):
        start, end = m.span()
        i = bisect_left(ends, start + 1)                # the token the stretch starts in...
        if ends[i] - len(texts[i]) < start:
            i += 1                                      # ...only in part: not a katakana token
        j = bisect_left(ends, end)                      # the token it ends in
        if j >= len(ends) or ends[j] > end:
            j -= 1                                      # ...only in part
        while i <= j:                                   # tokens i..j are katakana; a space keeps two apart
            k = i + 1
            while k <= j and not getattr(words[k], "white_space", ""):
                k += 1
            a, b = i, k
            while a < b and words[a].feature.pos1 == _MARKS:
                a += 1
            while b > a and words[b - 1].feature.pos1 == _MARKS:
                b -= 1
            if b - a >= 2 and _heads_a_kana_word(words, b - 1):
                b -= 1
            if b - a >= 2:
                yield a, b
            i = k


def _common_word(word, listed):
    """A piece the tagger reads as a common word: a 普通名詞 or a な-word its dictionary knows, two letters or more,
    spelled as a headword of the lists (パーキング, スペース) — not a name (グリム), a letter (リ), a particle, a symbol
    or a word the dictionary lacks."""
    f = word.feature
    text = _read(word)
    return (((f.pos1 == "名詞" and f.pos2 == "普通名詞") or f.pos1 == "形状詞") and not word.is_unk
            and len(text) >= 2 and text in listed)


def repeated(pieces):
    """One piece repeated — ブンブン + ブンブン, ワン + ワン + ワン, アア + アッ: the run, less a final ッ or ー, is one
    unit written twice or more. A sound, not a name."""
    spelling = "".join(pieces).rstrip("ッー")
    n = len(spelling)
    return n >= 2 and any(n % k == 0 and spelling == spelling[:k] * (n // k) for k in range(1, n // 2 + 1))


def stutter(pieces):
    """A stutter: a piece cut off with ッ, then a word starting with the same sound — バッ + バカ, ヤッ + ヤバイ, or the
    ッ a token of its own (バ + ッ + バカ)."""
    for k in range(len(pieces) - 1):
        piece = pieces[k]
        if piece.endswith("ッ") and len(piece) > 1:
            stem = piece[:-1]
        elif piece == "ッ" and k:
            stem = pieces[k - 1]
        else:
            continue
        if stem and pieces[k + 1].startswith(stem):
            return True
    return False


def _joined_by_the_dictionary(spelling):
    """Is `spelling` the compound or affix joins' own — a word their tables hold (joined there, or kept apart by their
    guards and switches)? True too when the compound table can't be read: without it, a headword stays as the tagger
    cuts it."""
    from app.analyzer import affix_joins, compound_joins
    compounds = compound_joins()
    return not compounds or spelling in compounds or spelling in affix_joins()


def katakana_kind(run, listed):
    """What a katakana run is: "listed" (a headword spells it: the word it is, the dictionary joins' to make), "common"
    (only common words the lists don't carry as one: a compound, in pieces), "sound" (one piece repeated, a stutter,
    or only interjections: in pieces) or "name" (one word). A run with any piece that is no interjection — a name, a
    letter, a mark — may still be a name (ハイ + ミロ). A headword the dictionary joins don't hold, with a piece that
    is no common word (ブ, read as the prefix 無, + シン), is one word as an unlisted run is: its pieces are no words."""
    pieces = [_read(t) for t in run]
    common = [_common_word(t, listed) for t in run]
    spelling = "".join(pieces)
    if spelling in listed and (all(common) or _joined_by_the_dictionary(spelling)):
        return "listed"
    if all(common):
        return "common"
    if repeated(pieces) or stutter(pieces) or all(t.feature.pos1 == _INTERJECTION for t in run):
        return "sound"
    return "name"


def _read_whole(spelling):
    """The tagger's feature for `spelling` read alone, when it reads it as ONE word its dictionary knows — else None.
    Asked once per spelling."""
    if spelling not in _whole:
        from app.analyzer import Tagger, word_lemma
        if not _tagger:
            _tagger.append(Tagger())
        nodes = _tagger[0](spelling)
        _whole[spelling] = (nodes[0].feature if len(nodes) == 1 and not nodes[0].is_unk
                            and word_lemma(nodes[0]) is not None else None)
    return _whole[spelling]


def one_word(run):
    """`run` (its tokens) as ONE word (§ above): the word the tagger reads the spelling as alone, or — when it cuts it
    alone too, or doesn't know it — a word its dictionary lacks: the spelling (as read) is the lemma, there is no
    reading, it is unknown."""
    from app.analyzer import JoinedWord, _joined
    spelling = "".join(_read(t) for t in run)
    whole = _read_whole(spelling)
    if whole is not None:
        return JoinedWord("".join(t.surface for t in run), whole, tuple((t.surface, t.feature) for t in run),
                          getattr(run[0], "white_space", ""))
    word = _joined(run, spelling, "名詞", (spelling, ""))
    word.is_unk = True
    return word


def _has_katakana(words, surfaces=None):
    """Any katakana in the line — `surfaces`, its tokens' text as written, when the caller already has it."""
    return _ANY_KATAKANA.search("".join([w.surface for w in words] if surfaces is None else surfaces)) is not None


def join_katakana(words):
    """`words` — one tagger call's tokens, after the affix joins — with every katakana name made one word (§ above)."""
    listed = katakana_headwords()
    if not listed or not _has_katakana(words):
        return words
    out, last = [], 0
    for a, b in katakana_runs(words):
        if katakana_kind(words[a:b], listed) != "name":
            continue
        out.extend(words[last:a])
        out.append(one_word(words[a:b]))
        last = b
    if not last:
        return words
    out.extend(words[last:])
    return out


# --- Ignore names: which words are names ------------------------------------------------------------------------- #
def _listed_as(spelling):
    """The features of every word UniDic's dictionary lists spelled `spelling`: each reading of the spelling alone as
    ONE word the tagger knows, among its best READINGS. Asked once per spelling."""
    found = _listed.get(spelling)
    if found is None:
        from app.analyzer import Tagger
        if not _tagger:
            _tagger.append(Tagger())
        found = _listed[spelling] = tuple(
            path[0].feature for path in _tagger[0]._tagger.nbestToNodeList(spelling, READINGS)
            if len(path) == 1 and not path[0].is_unk and path[0].feature.lemma)
    return found


def _said(f):
    """How a word is said: UniDic's pronunciation of its dictionary form — シャドウ and シャドー alike are シャドー."""
    return f.pronBase or f.lForm or f.kana or ""


def _common_word_listed(spelling, said=None, lemma=None, sanitize=None):
    """Does UniDic list a common word — no proper noun — spelled `spelling`, said `said` (`_said`) and with the lemma
    `lemma` (each when given; `sanitize` cleans UniDic's lemma as the tokenizer does)?"""
    for f in _listed_as(spelling):
        if f.pos2 == _PROPER:
            continue
        if said is not None and _said(f) != said:
            continue
        if lemma is not None and (sanitize(f.lemma) if sanitize else f.lemma) != lemma:
            continue
        return True
    return False


def name_lemma(word, sanitize=None):
    """The lemma under which `word` — one of join_affixes' words, read without the library's tables, as the token store
    reads a file — is a person's name, or None (§ Ignore names). A katakana name made one word here is one, keyed as
    a word its dictionary lacks — unless the lists carry its spelling as a word (ブシン: one word only because its
    pieces are no words) — never an unknown kanji word the analyzer made one (犍陀多: no tag says it is a name, as for
    the word it was cut into); so is a word the tagger's dictionary knows and tags as a person's name, two characters
    or more — unless UniDic lists a common word spelled and said the same (ひかり is 光 'light') or keyed the same
    (麻衣 is keyed マイ, as マイ 'my' is). `sanitize` is the analyzer's lemma cleaning, as the tokenizer applies it."""
    f = word.feature
    if word.__class__.__name__ == "WorkName":
        return f.lemma                      # a name the file itself says it holds (§ A show's own name clues)
    if word.is_unk:
        from app.analyzer import JoinedWord
        if not isinstance(word, JoinedWord) or not f.lemma:
            return None                     # a word the dictionary doesn't know: its tag is the tagger's guess
        if f.lemma in (katakana_headwords() or ()):
            return None                     # a word the lists carry, one word because its pieces are no words
        if _HAN.search(word.surface):
            return None                     # an unknown kanji word made one (analyzer._unknown_kanji): still a guess
        return sanitize(f.lemma) if sanitize else f.lemma
    if f.pos3 != "人名" or f.pos2 != _PROPER:
        return None
    from app.analyzer import word_lemma
    lemma = word_lemma(word)
    lemma = sanitize(lemma) if sanitize and lemma else lemma
    if (not lemma or len(lemma) < 2
            or _common_word_listed(f.orthBase or word.surface, said=_said(f))
            or _common_word_listed(lemma, lemma=lemma, sanitize=sanitize)):
        return None
    return lemma


# --- Names from the whole library: the tables ----------------------------------------------------------------------- #
Candidate = namedtuple("Candidate", "i j kind spelling pieces")     # kind: "k" katakana, "j" kanji, "w" a work's term


def _number(word):
    return word.feature.pos2 == "数詞" or word.surface.isdigit()


def kanji_name(run, bits):
    """Is `run` (2-5 tokens spelling a person's name, `bits` its lists) ONE name here? The guards (§ above)."""
    first, last = run[0].feature, run[-1].feature
    if first.pos1 == "接尾辞" or last.pos1 == "接頭辞":
        return False
    for k, t in enumerate(run):
        if t.feature.pos1 in _NOT_IN_A_NAME and not (0 < k < len(run) - 1 and t.surface in _NAME_LINKS):
            return False
    if any(t.feature.pos2 == "数詞" for t in run) and not any(t.feature.pos3 == "人名" for t in run):
        return False
    if last.pos1 == "接尾辞":
        from app.analyzer import _NEVER_JOINED
        if all(t.feature.pos3 == "人名" for t in run[:-1]) or run[-1].surface in _NEVER_JOINED:
            return False
    if (first.pos3 == "人名" and first.pos4 == "姓" and not bits & SURNAME
            and any(t.feature.pos3 == "人名" and t.feature.pos4 == "名" for t in run[1:])):
        return False
    return True


def kanji_candidates(words, table):
    """Every run of 2-5 of `words` (8 characters at most, a kanji in it) that `table` (JMnedict's `PersonNames`, or a
    library table's `_Names`) spells and the guards let be one name — every one, overlapping ones too: `choose` takes
    the longest from the left. The guards' cheap tests come first, so only a run that can still be a name is looked
    up: no run starts at grammar or a suffix, or after a number, and none goes on through grammar but a name's
    linking ノ / ヶ / 之."""
    out, n = [], len(words)
    features = [w.feature for w in words]
    pos1s = [f.pos1 for f in features]
    starts = table.starts
    for i in range(n):
        if pos1s[i] in _NO_START or (i and _number(words[i - 1])):
            continue
        spelling = features[i].orth or words[i].surface
        if not starts(spelling):
            continue
        for j in range(i + 1, min(n, i + 5)):
            t, pos1 = words[j], pos1s[j]
            link = pos1 in _NOT_IN_A_NAME
            if pos1 in _BREAKS or (link and t.surface not in _NAME_LINKS) or getattr(t, "white_space", ""):
                break
            spelling += features[j].orth or t.surface
            if len(spelling) > 8:
                break
            if link or not _HAN.search(spelling):   # not a name yet (a link ends none; a name holds a kanji)
                if not table.starts(spelling):
                    break
                continue
            bits = table.get(spelling)
            if bits is None:
                break                               # no name starts so: no longer run is one either
            if bits and kanji_name(words[i:j + 1], bits):
                out.append(Candidate(i, j + 1, "j", spelling, None))
    return out


def candidates(words, kanji=None, terms=False, surfaces=None):
    """Every run in one tagger call's tokens (after the katakana rule) that a library table could make one word: each
    katakana run of common words the rule leaves in pieces, — with `kanji`, a names table (`kanji_candidates`) —
    each kanji run spelled as one of its names, and — with `terms` — each run of one-kanji tokens (`term_runs`).
    `surfaces`: the tokens' text as written, when the caller already has it."""
    out = []
    listed = katakana_headwords()
    if surfaces is None:
        surfaces = [w.surface for w in words]
    if listed and _has_katakana(words, surfaces):
        for a, b in katakana_runs(words):
            run = words[a:b]
            if katakana_kind(run, listed) == "common":
                pieces = tuple(_read(t) for t in run)
                out.append(Candidate(a, b, "k", "".join(pieces), pieces))
    if kanji:
        out.extend(kanji_candidates(words, kanji))
    if terms:
        out.extend(term_runs(words, surfaces=surfaces))
    return out


def term_runs(words, lone=None, surfaces=None):
    """Every run of two or more tokens each read as exactly one kanji — a word, a number or a kanji the tagger reads as
    a symbol, never a joined word — with no space inside (斬 + 魄 + 刀): a work's term may be one. As candidates of
    kind "w", `pieces` each token's kind: "n" a number, "x" no word (a symbol), "g" grammar, "c" a word — the last
    two counted. `lone`, a Counter, also receives every such kanji token, in a run or alone: how often each kanji
    stands on its own. `surfaces`: the tokens' text as written, when the caller already has it."""
    from app.analyzer import JoinedWord, word_lemma
    if surfaces is None:
        surfaces = [w.surface for w in words]
    pieces, riders = [], _RIDERS[0] if _RIDERS else _riders()
    # Most tokens are longer than one character, or kana or punctuation — no reading makes those a kanji — and pass in
    # one sweep on their text as written (a kanji may carry what is read as nothing: a variation selector, a
    # zero-width space); each one left is read.
    for k in [k for k, s in enumerate(surfaces) if len(s) == 1 and s not in _NO_KANJI and s >= _RADICALS
              or len(s) > 1 and s[1] in riders]:
        w = words[k]
        text = w.feature.orth or w.surface
        if len(text) == 1 and _HAN.match(text) is not None and not isinstance(w, JoinedWord):
            pieces.append(k)
            if lone is not None:
                lone[text] += 1
    out, i, n = [], 0, len(pieces)
    while i < n:
        j = i + 1
        while j < n and pieces[j] == pieces[j - 1] + 1 and not getattr(words[pieces[j]], "white_space", ""):
            j += 1
        if j - i >= 2:
            run = words[pieces[i]:pieces[j - 1] + 1]
            out.append(Candidate(pieces[i], pieces[j - 1] + 1, "w", "".join(_read(t) for t in run),
                                 "".join(_term_kind(t, word_lemma) for t in run)))
        i = j
    return out


def _riders():
    """What may follow a kanji inside its token yet be read as nothing (analyzer.tagger_text): a default-ignorable
    character — a variation selector, a zero-width space, a soft hyphen — or a stretched vowel's mark."""
    if not _RIDERS:
        from app.analyzer import _IGNORABLE
        _RIDERS.append(frozenset([chr(p) for first, last in _IGNORABLE for p in range(first, last + 1)]
                                 + ["\u30fc", "\u301c", "\uff5e"]))
    return _RIDERS[0]


def _term_kind(word, word_lemma):
    """A one-kanji piece's kind, one letter (term_runs): a number, no word, grammar or a word."""
    f = word.feature
    if f.pos2 == "数詞":
        return "n"
    if word_lemma(word) is None:
        return "x"
    return "g" if f.pos1 in _NOT_IN_A_NAME else "c"


def _term_shape(spelling, kinds):
    """May a stretch of one-kanji pieces (`spelling`, their `kinds`) be a work's term at all? Not when a piece is
    grammar — a name's linking 之 inside it aside (星之宮), as a kanji name's — nor numbers alone, nor ending in an
    honorific, a plural or a position word (谷 + 君, 三 + 年 + 前)."""
    if spelling[-1] in _TERM_LAST or all(k == "n" for k in kinds):
        return False
    return all(k != "g" or (0 < m < len(kinds) - 1 and spelling[m] in _NAME_LINKS) for m, k in enumerate(kinds))


def _stretches(i, j, taken):
    """(start, end), offsets into the run [i, j), of each stretch of it that no (a, b) in `taken` covers."""
    out, start = [], None
    for k in range(i, j + 1):
        free = k < j and not any(a <= k < b for a, b in taken)
        if free and start is None:
            start = k
        elif not free and start is not None:
            out.append((start - i, k - i))
            start = None
    return out


def _terms(runs, taken, table, inside=False):
    """The work's terms in `runs` (kind "w" candidates): each stretch of 2+ pieces the joins in `taken` ((start, end)
    pairs) leave that `table` holds, as a candidate whose pieces are (the run, start, end). `inside` (a Chinese table:
    § Chinese): every part of a stretch the table holds, the longest from the left — a Chinese run holds the words
    around a name too (是 + 阿 / 兹 / 克)."""
    out = []
    for c in runs:
        for start, end in _stretches(c.i, c.j, taken):
            if inside:
                for a, b in _inside(c.spelling, start, end, table):
                    out.append(Candidate(c.i + a, c.i + b, "w", c.spelling[a:b], (c, a, b)))
            elif end - start >= 2 and c.spelling[start:end] in table:
                out.append(Candidate(c.i + start, c.i + end, "w", c.spelling[start:end], (c, start, end)))
    return out


def _inside(spelling, start, end, table):
    """(a, b) of each part of spelling[start:end] that `table` holds, 2..ZH_LONGEST characters, the longest from the
    left, none overlapping."""
    out, a = [], start
    while a < end - 1:
        for b in range(min(end, a + ZH_LONGEST), a + 1, -1):
            if spelling[a:b] in table:
                out.append((a, b))
                a = b
                break
        else:
            a += 1
    return out


def _longest_from_left(cands, taken=()):
    """Of kanji candidates, the ones read as names: at each start the longest, then on past its end — none
    overlapping a run in `taken` ((start, end) pairs)."""
    out, end = [], 0
    for c in sorted(cands, key=lambda c: (c.i, -c.j)):
        if c.i < end or any(c.i < b and a < c.j for a, b in taken):
            continue
        out.append(c)
        end = c.j
    return out


def choose(cands, tables, recurring=True, kanji=True, terms=True):
    """The candidates the tables make one word, in order: every katakana run the recurring table holds, then the
    kanji runs the kanji table holds, the longest from the left, overlapping none of those, then the work's terms the
    terms table holds in what those leave of each run of one-kanji tokens (a term is a candidate whose pieces are
    (its run, start, end))."""
    chosen = [c for c in cands if c.kind == "k" and recurring and c.spelling in tables.get("k", ())]
    if kanji and tables.get("j"):
        chosen += _longest_from_left([c for c in cands if c.kind == "j" and c.spelling in tables["j"]],
                                     [(c.i, c.j) for c in chosen])
    if terms and tables.get("w"):
        chosen += _terms([c for c in cands if c.kind == "w"], [(c.i, c.j) for c in chosen], tables["w"],
                         tables.get("lang") == "zh")
    return sorted(chosen, key=lambda c: (c.i, c.j))


_gates = {}


def _gate(tables):
    """The kanji table's names, searchable, for live text — made once per table."""
    key = (tables.get("stamp"), id(tables["j"]))
    if key not in _gates:
        _gates.clear()
        names = _Names((spelling, entry[0]) for spelling, entry in tables["j"].items())
        for spelling in tables["j"]:
            for k in range(1, len(spelling)):
                names.setdefault(spelling[:k], 0)
        _gates[key] = names
    return _gates[key]


_term_starts = {}


def _term_starts_of(tables):
    """The first two kanji of each of the terms table's words, as a pattern, and the analyzer's test for a line read
    otherwise than it is written — made once per table."""
    key = (tables.get("stamp"), id(tables["w"]))
    if key not in _term_starts:
        _term_starts.clear()
        from app.analyzer import _reads_differently
        starts = re.compile("|".join(sorted({re.escape(spelling[:2]) for spelling in tables["w"]})))
        _term_starts[key] = (starts, _reads_differently)
    return _term_starts[key]


def _may_hold_a_term(tables, line):
    """Can `line` (one tagger call's text as written) hold one of the terms table's words? Only where the first two
    kanji of one stand side by side — each piece is a one-character token, its own text — or where the line reads
    otherwise than it is written (a compatibility ideograph, a character read as nothing): then every line is looked
    at. The same joins as looking at every line; most lines hold no term and skip the search for runs."""
    starts, reads_differently = _term_starts_of(tables)
    return starts.search(line) is not None or reads_differently(line)


def join_library(words, recurring=True, kanji=True, terms=True):
    """`words` with every run the library's tables name made one word (§ above) — as they are when there is no table
    yet, or every switch is off."""
    tables = library_tables()
    if not tables or not ((recurring and tables.get("k")) or (kanji and tables.get("j"))
                          or (terms and tables.get("w"))):
        return words
    gate = _gate(tables) if kanji and tables.get("j") else None
    surfaces = [w.surface for w in words]
    runs = bool(terms and tables.get("w")) and _may_hold_a_term(tables, "".join(surfaces))
    chosen = choose(candidates(words, gate, runs, surfaces), tables, recurring, kanji, terms)
    if not chosen:
        return words
    out, last = [], 0
    for c in chosen:
        out.extend(words[last:c.i])
        out.append(one_word(words[c.i:c.j]))
        last = c.j
    out.extend(words[last:])
    return out


def key_of(spelling, sanitize=None):
    """(lemma, reading, orth) of `spelling` made one word (`one_word`), as the tokenizer keys it — for the token
    store's cached tokens, which hold no tagger nodes. `sanitize` is the analyzer's lemma cleaning (a Japanese run)."""
    whole = _read_whole(spelling)
    if whole is None:
        lemma, reading, orth = spelling, "", spelling
    else:
        lemma, reading, orth = whole.lemma or spelling, whole.lForm or whole.kana or "", whole.orthBase or spelling
    return (sanitize(lemma), reading, sanitize(orth)) if sanitize else (lemma, reading, orth)


class Record:
    """What one file tells the library's tables, gathered as the token store tokenizes it (JapaneseTokenizer with
    `names=`): every candidate run with where it sits among its sentence's counted tokens ("s"), how often each
    katakana run is used in pieces and by which pieces ("ks") and whole ("k1"), how often each katakana word of two
    letters or more is used as a token ("p") — a piece's uses as a word — how often each kanji name is read, the
    longest from the left ("jc", with its lists' bits in "jb"), how often each word is a person's name there ("n", by
    lemma: `name_lemma`), how often each kanji stands as a token of its own ("q": the gauge of a work's terms), and
    whether the file is a transcript of auto-generated captions ("a", set by the token store from what the file
    says of itself: `auto`)."""

    def __init__(self):
        self.spans, self.ks, self.k1, self.p = [], {}, Counter(), Counter()
        self.jc, self.jb, self.q, self.auto = Counter(), {}, Counter(), False
        self.n, self.c = Counter(), Counter()
        self.l = {}                 # Chinese: each run's lines (song_lines.line_key; FLOOR at most), a set a spelling
        self.clues = None           # the file's own name clues (file_clues), kept with its record ("w")

    def read_line(self, words):
        """The candidates of one tagger call's tokens (after the katakana rule), counted."""
        from app import analyzer
        from app.analyzer import JoinedWord
        sanitize = analyzer._sanitize_term if analyzer.SANITIZE_JA else None
        for w in words:
            if w.is_unk or w.feature.pos3 == "人名":
                lemma = name_lemma(w, sanitize)
                if lemma:
                    self.n[lemma] += 1
        surfaces = [w.surface for w in words]
        if _has_katakana(words, surfaces):
            p, k1, katakana = self.p, self.k1, _KATAKANA.match
            for w in words:
                text = w.feature.orth or w.surface
                if len(text) >= 2 and katakana(text):
                    p[text] += 1
                    if isinstance(w, JoinedWord):
                        k1[text] += 1
        persons = person_names()
        cands = candidates(words, persons, surfaces=surfaces)
        for c in cands:
            if c.kind == "k":
                self.ks.setdefault(c.spelling, Counter())["|".join(c.pieces)] += 1
        for c in _longest_from_left([c for c in cands if c.kind == "j"]):
            self.jc[c.spelling] += 1
            self.jb[c.spelling] = persons.get(c.spelling)
        return cands + term_runs(words, self.q, surfaces)

    def span(self, sentence, cand, a, b, surfaces):
        """Candidate `cand` sits in yielded sentence `sentence`, over its counted tokens [a, b), written as `surfaces`
        (each token's text as written). A run of one-kanji tokens keeps its pieces' kinds, and each piece's text
        where the run is written otherwise than it reads (a compatibility ideograph), so any stretch of it can be
        cut out."""
        surface = "".join(surfaces)
        if cand.kind == "w":
            self.spans.append([sentence, cand.i, cand.j, a, b, "w", cand.spelling,
                               list(surfaces) if surface != cand.spelling else 0, cand.pieces])
        else:
            self.spans.append([sentence, cand.i, cand.j, a, b, cand.kind, cand.spelling,
                               surface if surface != cand.spelling else 0])

    def data(self):
        data = {"s": self.spans, "ks": self.ks, "k1": self.k1, "p": self.p, "jc": self.jc, "jb": self.jb,
                "n": self.n, "q": self.q}
        if self.auto:
            data["a"] = 1
        if self.c:
            data["c"] = self.c          # Chinese: the names the address cue joined (§ Chinese)
        if self.l:
            data["l"] = {spelling: sorted(keys) for spelling, keys in self.l.items()}  # Chinese: each run's lines
        if self.clues:
            data["w"] = self.clues      # the file's own name clues: a file read back from its sentences reads with them
        return data


def compute_tables(records, previous=None, sanitize=None):
    """The library's tables from every file's `Record` data (`records`, an iterable of dicts): {"k": {spelling:
    [stickiness, lemma, reading, orth]}, "j": {spelling: [bits, lemma, reading, orth]}, "w": {spelling: [stickiness,
    lemma, reading, orth]}, "stamp": …} — a katakana run joins at STICKY with FLOOR uses, and a run in `previous` (the
    last tables) stays while its stickiness is KEEP or more; a kanji name joins with FLOOR uses; a work's term as a
    katakana run does (`_terms_table`). The sums (`TableSums`, `TermSums`) and the choices (`tables_from`,
    `_terms_table`) are apart so E2.2's gate on the tables (`arrivals.Gates`) can add one file's record to sums it keeps
    and decide again only the spellings that record touches — the same rule, one implementation."""
    records = list(records)
    tables = tables_from(TableSums(records), previous, sanitize)
    tables["w"] = _terms_table(TermSums(records, tables), tables, (previous or {}).get("w", {}), sanitize)
    tables["stamp"] = stamp_of(tables)
    return tables


def tables_from(sums, previous=None, sanitize=None, only=None):
    """{"k": …, "j": …}: the katakana runs and kanji names `sums` join (`compute_tables`); `only` (katakana spellings,
    kanji spellings): decide those alone."""
    return {"k": _katakana_joins(sums, (previous or {}).get("k", {}), sanitize, only and only[0]),
            "j": _kanji_joins(sums, sanitize, only and only[1])}


def stamp_of(tables):
    """The tables' stamp: a digest of everything they hold."""
    return hashlib.sha1(json.dumps(tables, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:12]


def name_words(records, tables=None, sanitize=None):
    """The library's names, as the lemmas Ignore names ignores (§ Ignore names), sorted: every word the files' records
    name ("n") and each kanji name the library's table joins — keyed as that table keys it — that no common word shares
    (`_common_word_listed`). Never the katakana runs the library repeats: as many are terms, places and titles."""
    words = set()
    for data in records:
        words.update(data.get("n", ()))
    for entry in ((tables or {}).get("j") or {}).values():
        lemma = entry[1]
        if lemma and not _common_word_listed(lemma, lemma=lemma, sanitize=sanitize):
            words.add(lemma)
    return sorted(words)


def _cut(spans, runs=True):
    """A record's recorded spans as candidates, by sentence ({sentence: [Candidate]}), each keeping (a, b, its text as
    written, a run's kinds) as its pieces. `runs`: which runs of one-kanji pieces to keep — True every run, False
    none, or a test of a run's spelling."""
    by_sentence = {}
    for span in spans:
        s, i, j, a, b, kind, spelling, surface = span[:8]
        if kind == "w" and runs is not True and not (runs and runs(spelling)):
            continue
        by_sentence.setdefault(s, []).append(
            Candidate(i, j, kind, spelling, (a, b, surface or spelling, span[8] if kind == "w" else None)))
    return by_sentence


class TableSums:
    """What `compute_tables` sums over the files' records for the katakana runs and the kanji names: each katakana
    spelling's uses as one, its ways of being cut ("ks"), each piece's uses as a word ("p"), each kanji name's uses and
    bits. `add(data, sign)` adds (or, -1, takes back) one record; `touched(data)` names the spellings whose choice it can
    change (a spelling's own counts, or a piece of one of its ways)."""

    def __init__(self, records=()):
        self.uses, self.ways, self.pieces = Counter(), {}, Counter()
        self.kanji_uses, self.kanji_bits = Counter(), {}      # bits: the last record's (each record names the same)
        self.by_piece = {}                          # piece -> the katakana spellings one of whose ways holds it
        for data in records:
            self.add(data)

    def add(self, data, sign=1):
        for name, counts in (("p", self.pieces), ("k1", self.uses), ("jc", self.kanji_uses)):
            for spelling, n in data.get(name, {}).items():
                counts[spelling] += sign * n
        if sign > 0:
            self.kanji_bits.update(data.get("jb", {}))
        for spelling, by_pieces in data.get("ks", {}).items():
            ways = self.ways.get(spelling)
            if ways is None:
                ways = self.ways[spelling] = Counter()
            for joined_pieces, n in by_pieces.items():
                self.uses[spelling] += sign * n
                ways[joined_pieces] += sign
                if sign > 0:
                    for piece in joined_pieces.split("|"):
                        self.by_piece.setdefault(piece, set()).add(spelling)
        if sign < 0:
            # What only this record held goes again, so the sums are as they were (a gate adds and takes back).
            for name, counts in (("p", self.pieces), ("k1", self.uses), ("jc", self.kanji_uses)):
                for spelling in data.get(name, {}):
                    if spelling in counts and not counts[spelling]:
                        del counts[spelling]
            for spelling in data.get("jb", {}):
                if spelling not in self.kanji_uses:
                    self.kanji_bits.pop(spelling, None)
            for spelling, by_pieces in data.get("ks", {}).items():
                ways = self.ways[spelling]
                for joined_pieces in by_pieces:
                    if not ways[joined_pieces]:
                        del ways[joined_pieces]
                if not ways:
                    del self.ways[spelling]
                if spelling in self.uses and not self.uses[spelling]:
                    del self.uses[spelling]

    def touched(self, data):
        """(katakana spellings, kanji spellings) whose choice adding `data` can change."""
        katakana = set(data.get("ks", ())) | set(data.get("k1", ()))
        pieces = set(data.get("p", ()))
        for joined in data.get("ks", {}).values():
            for way in joined:
                pieces.update(way.split("|"))
        for piece in pieces:
            katakana.update(self.by_piece.get(piece, ()))
        return katakana, set(data.get("jc", ())) | set(data.get("jb", ()))


def _katakana_joins(sums, before, sanitize, only=None):
    """The katakana runs that join: at STICKY with FLOOR uses, or held in `before` while KEEP."""
    katakana = {}
    for spelling in (sums.ways if only is None else [s for s in only if s in sums.ways]):
        stick = 0.0
        for way, n in sums.ways[spelling].items():
            if n <= 0:
                continue
            least = min(sums.pieces[p] for p in way.split("|"))
            if least > 0:
                stick = max(stick, min(1.0, sums.uses[spelling] / least))
        if (stick >= STICKY and sums.uses[spelling] >= FLOOR) or (spelling in before and stick >= KEEP):
            katakana[spelling] = [round(stick, 3), *key_of(spelling, sanitize)]
    return katakana


def _kanji_joins(sums, sanitize, only=None):
    """The kanji names that join: FLOOR uses."""
    items = sums.kanji_uses.items() if only is None else [(s, sums.kanji_uses[s]) for s in only
                                                          if s in sums.kanji_uses]
    return {spelling: [sums.kanji_bits.get(spelling, 0), *key_of(spelling, sanitize)]
            for spelling, n in items if n >= FLOOR}


class TermSums:
    """What the terms table sums over the records, cut by `tables`' katakana runs and kanji names: each stretch's uses
    and readings, each kanji's lone uses ("q") and its uses inside a kanji name taken in a run. `add(data, sign)` and
    `touched(data)` as `TableSums`'."""

    def __init__(self, records=(), tables=None):
        self.uses, self.kinds, self.lone, self.gone = Counter(), {}, Counter(), Counter()
        self.taken_tables = {"k": (tables or {}).get("k", {}), "j": (tables or {}).get("j", {})}
        self.by_char = {}                           # kanji -> the stretch spellings holding it
        for data in records:
            self.add(data)

    def _stretches(self, data):
        """(the stretches of 2+ pieces this record's runs hold, with their readings; the kanji taken in a name)."""
        stretches, gone = [], []
        spans = data.get("s", ())
        if not any(span[5] == "w" for span in spans):
            return stretches, gone
        for cands in _cut(spans).values():
            runs = [c for c in cands if c.kind == "w"]
            if not runs:
                continue
            taken = [(c.i, c.j) for c in choose(cands, self.taken_tables, True, True, False)]
            for c in runs:
                run_kinds = c.pieces[3]
                for start, end in _stretches(c.i, c.j, taken):
                    if end - start >= 2:
                        stretches.append((c.spelling[start:end], run_kinds[start:end]))
                for k in range(c.i, c.j):
                    if any(a <= k < b for a, b in taken):
                        gone.append(c.spelling[k - c.i])
        return stretches, gone

    def add(self, data, sign=1):
        if data.get("a"):
            return                                  # auto-generated captions count toward nothing
        for c, n in data.get("q", {}).items():
            self.lone[c] += sign * n
        stretches, gone = self._stretches(data)
        for spelling, kinds in stretches:
            self.uses[spelling] += sign
            found = self.kinds.get(spelling)
            if found is None:
                found = self.kinds[spelling] = Counter()
            found[kinds] += sign
            if sign > 0:
                for c in spelling:
                    self.by_char.setdefault(c, set()).add(spelling)
        for c in gone:
            self.gone[c] += sign
        if sign < 0:
            for c in data.get("q", {}):
                if c in self.lone and not self.lone[c]:
                    del self.lone[c]
            for spelling, kinds in stretches:
                if spelling in self.kinds:
                    if kinds in self.kinds[spelling] and not self.kinds[spelling][kinds]:
                        del self.kinds[spelling][kinds]
                    if not self.kinds[spelling]:
                        del self.kinds[spelling]
                if spelling in self.uses and not self.uses[spelling]:
                    del self.uses[spelling]
            for c in gone:
                if c in self.gone and not self.gone[c]:
                    del self.gone[c]

    def touched(self, data):
        """The stretch spellings whose choice adding `data` can change: its own, and every one holding a kanji whose
        lone or taken uses it moves."""
        if data.get("a"):
            return set()
        stretches, gone = self._stretches(data)
        spellings = {spelling for spelling, _kinds in stretches}
        for c in set(data.get("q", ())) | set(gone):
            spellings.update(self.by_char.get(c, ()))
        return spellings


def _terms_table(sums, tables, before, sanitize, only=None):
    """The terms table ({spelling: [stickiness, lemma, reading, orth]}) from `sums` (`TermSums`, cut by `tables`): each
    run of one-kanji tokens is cut by what layers 2-3 take there (`tables`' katakana runs and kanji names, both
    applied); every stretch of 2+ pieces left is a use of that spelling. Its stickiness is its uses over the lone uses
    ("q") of its least-used kanji, less that kanji's uses inside the kanji names taken in runs. A spelling joins at
    STICKY with FLOOR uses, or stays while KEEP when `before` (the last terms table) holds it — when its shape, as the
    tagger reads it in most of its uses, may be a term (`_term_shape`) and no dictionary spells it (a kanji name, the
    compound and affix joins, JMdict). A record of auto-generated captions ("a") counts toward nothing. Empty when
    JMdict's spellings can't be read. `only`: decide those spellings alone."""
    uses, kinds, lone, gone = sums.uses, sums.kinds, sums.lone, sums.gone
    passed = {}
    for spelling in (uses if only is None else [s for s in only if s in uses]):
        n = uses[spelling]
        ways = [way for way in kinds.get(spelling, {}).items() if way[1] > 0]
        if n <= 0 or not ways:
            continue
        read = max(ways, key=lambda way: (way[1], way[0]))[0]     # its most common reading
        if spelling in tables["j"] or not _term_shape(spelling, read):
            continue
        least = min(lone[c] - gone[c] for c in spelling)
        if least <= 0:
            continue
        stick = min(1.0, n / least)
        if (stick >= STICKY and n >= FLOOR) or (spelling in before and stick >= KEEP):
            passed[spelling] = stick
    if not passed:
        return {}
    dictionary = jmdict_words(passed)           # asked only of the spellings that got this far
    if dictionary is None:
        return {}
    from app.analyzer import affix_joins, compound_joins
    joins, compounds = affix_joins(), compound_joins()
    return {spelling: [round(stick, 3), *key_of(spelling, sanitize)] for spelling, stick in passed.items()
            if spelling not in dictionary and spelling not in joins and spelling not in compounds}


def _counted(kinds):
    """How many of a run's pieces (`kinds`, their letters) the tokenizer counts as words."""
    return sum(k in _COUNTED for k in kinds)


def chosen(sentences, spans, tables, recurring=True, kanji=True, terms=True):
    """The joins `apply_spans` makes, without making them: (sentence, a, b, [lemma, reading, surface, orth]) for every
    recorded span the tables choose — tokens a..b of that sentence become the one token (a == b: every piece was
    dropped as no word, and the term goes in there). Each sentence's joins come in order and never overlap. A run of
    one-kanji pieces in which no term starts is left out first: it can hold none (most runs are counts: 一度, 十番隊)."""
    runs = _term_starts_of(tables)[0].search if terms and tables.get("w") else False
    for s, cands in _cut(spans, runs).items():
        if s >= len(sentences):
            continue
        for c in choose(cands, tables, recurring, kanji, terms):
            if c.kind == "w":                   # a stretch of a run: its counted tokens and text, cut out of the run's
                run, start, end = c.pieces
                a, _b, written, run_kinds = run.pieces
                a += _counted(run_kinds[:start])
                b, surface = a + _counted(run_kinds[start:end]), "".join(written[start:end])
            else:
                a, b, surface, _kinds = c.pieces
            lemma, reading, orth = tables[c.kind][c.spelling][1:]
            yield s, a, b, [lemma, reading, surface, orth]


def apply_spans(sentences, spans, tables, recurring=True, kanji=True, terms=True, joined=None):
    """The token store's cached `sentences` ([text, [[lemma, reading, surface, orth], …]], as recorded) with every
    recorded span the tables choose made one token — the same choice `join_library` makes on live text. `joined`, a
    set: receives the number of each sentence a join changed."""
    for s, a, b, token in reversed(list(chosen(sentences, spans, tables, recurring, kanji, terms))):
        sentences[s][1][a:b] = [token]
        if joined is not None:
            joined.add(s)
    return sentences


def library_tables(language="ja"):
    """The library's tables this process applies to `language`'s text: those the last index stored in that language's
    token store (looked for again every REFRESH seconds, so a window open across a Generate picks up the new ones), or
    those a caller set (`use_library_tables`). None before the first index. The look is two stats (`_store_stamp`):
    the store is read again only when its files moved since the tables were read from it (ONE-READ 3: a connection and
    a parse every 30 s a process, the tables unchanged almost always)."""
    library = _libraries[language]
    if not library["pinned"]:
        now = time.monotonic()
        if library["at"] is None or now - library["at"] > REFRESH:
            library["at"] = now
            try:
                from app import token_index
                stamp = _store_stamp(token_index.store_path_for(language))
                if stamp is None or stamp != library["stamp"]:      # (taken before the read: a write between the
                    tables = token_index.read_names_tables(language)    # two is read again next time; so is a
                    library.update(tables=tables, stamp=stamp if tables is not None else None)   # failed read)
            except Exception:
                library.update(tables=None, stamp=None)
    return library["tables"]


def _store_stamp(path):
    """The token store's database and its `-wal` as they stand on disk — (file id, mtime, size) each, None for one
    that isn't there (an empty `-wal` too: a reader's open makes one, and it holds no write); None when neither is.
    Every write moves one of them (a WAL write, a checkpoint, a store made again and put in its place), so the tables
    read under one stamp are still the store's under the same stamp."""
    out = []
    for name in (path, path + "-wal"):
        try:
            st = os.stat(name)
            out.append((st.st_ino, st.st_mtime_ns, st.st_size) if st.st_size or name == path else None)
        except OSError:
            out.append(None)
    return tuple(out) if out[0] is not None or out[1] is not None else None


def use_library_tables(tables, pin=False, language="ja"):
    """Apply `tables` to `language`'s text in this process from now on — the ones an index just computed; `pin`: never
    read the store for newer ones (a measurement that must not move). Not the store's read: the next look reads the
    store."""
    _libraries[language].update(tables=tables, at=time.monotonic(), pinned=pin, stamp=None)


def let_go_library_tables():
    """A pin let go (`use_library_tables(…, pin=True)`: a run's own tables, ONE-READ 5): the tables stay the ones
    applied, and the store is looked at again after REFRESH, as for tables set unpinned. Nothing when none is pinned."""
    for language, library in _libraries.items():
        if library["pinned"]:
            use_library_tables(library["tables"], language=language)


def forget_library_tables():
    """Back to reading the tables from the token stores on next use."""
    for library in _libraries.values():
        library.update(tables=None, at=None, pinned=False, stamp=None)


# --- A show's own name clues ---------------------------------------------------------------------------------------- #
# (Kotoba-NM, 3.0.17.) A subtitle tells who speaks — （平野）, （爽子） at the start of a line — and gives a name its
# reading (風早(かぜはや); a Netflix item's sidecar keeps the ruby its player showed: SIDECAR_READINGS). Those are names
# in THAT file, whatever the dictionary says the spelling is elsewhere (平野 'plain', 龍 'dragon', くるみ 'walnut'), and
# the tagger often cuts them (爽 + 子, あ + やね, 城 + ノ + 内). Per file only, never the library's: `file_clues` reads a
# file's raw text and its sidecar once, as the file is read (analyzer.extract_text's facts "clues", JSON); `WorkNames`
# makes ONE word of each run of tokens a clue spells, read as a person's name (WorkName), in that file's lines alone.
#   - a speaker label names a person only when JMnedict spells a person so and neither JPDB 2024 nor Jiten ranks the
#     spelling among their commonest (name_data SHOW_NAMES' common mark): a label names a role as often (（先生）,
#     （母）, （女子生徒）), and every role JMnedict also lists was among those — unless the file gives it a reading
#     JMnedict has for it; only a label that starts a line someone says (a group alone on its line is a sound); its
#     parts (（遠藤･平野）), a plural たち off, never one holding の or a number (（爽子の母）, （２人）);
#   - a reading the file gives a run of 2+ kanji (the sidecar's, or （かな） right after it) is a name's when JMnedict
#     reads that spelling so as a person and the tagger reads it otherwise (爽子 さわこ, the tagger そうし);
#   - a name's reading + ちん / っち written in hiragana (やの + ちん) is one name, cut out of the line before the tagger
#     reads the rest (爽子もやのちんも: the tagger read もや | の | ちん) — the reading a reading the file gives, a label's
#     own, or one JMnedict has for a kanji spelling the file writes (矢野);
#   - never right after お / ご: お人形 is a doll, whatever the label said (PROVISIONAL, Sonic's call pending).
# A name is keyed as UniDic keys a person's name, by its reading in katakana (平野 ヒラノ, as the tagger keys 平野 read as
# a surname) — never a key a common word has (`_common_word_listed`): Ignore names ignores lemmas, library-wide, and
# must never hide 平野 'plain' in another show. A file that gives no clue pays one label search and nothing else.
SIDECAR_READINGS = "readings"   # in an item's <stem>.surasura.json: {spelling: its reading in kana}
_LABEL_RE = re.compile(r"^[ \t　]*[（(]([^（）()\n]{1,20})[）)][ 　]*(?=[^\s（(])", re.M)
_LABEL_PARTS = re.compile("[･・]")
_NOT_A_NAME_LABEL = re.compile(r"[の：:0-9０-９]")
_GIVEN_READING_RE = re.compile(f"([{HAN}]{{2,8}})[（(]([ぁ-ゖー]{{2,12}})[）)]")
_NICK_RE = re.compile(r"([ぁ-ゖ]{2,6})(ちん|っち)")
_KANJI_RUN_RE = re.compile(f"[{HAN}]{{2,8}}")
_PREFIXES = frozenset(("お", "ご", "御"))
_show_names = []                # [SHOW_NAMES' sorted lines]; [None] when the table can't be read


def _show_entry(spelling):
    """(common word, readings in hiragana) of a person's name JMnedict spells so (name_data SHOW_NAMES), or None."""
    if not _show_names:
        try:
            from app import name_data
            _show_names.append(name_data.show_names())
        except Exception:
            _show_names.append(None)
    lines = _show_names[0]
    if not lines:
        return None
    key = spelling + "\t"
    at = bisect_left(lines, key)
    if at == len(lines) or not lines[at].startswith(key):
        return None
    _spelling, common, readings = lines[at].split("\t")
    return common == "1", tuple(readings.split())


def _hira(text):
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def _kata(text):
    return "".join(chr(ord(c) + 0x60) if "ぁ" <= c <= "ゖ" else c for c in text)


def _common_start(a, b):
    n = 0
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    return n


def _told(spelling):
    """How the tagger reads `spelling` alone, in hiragana."""
    from app.analyzer import Tagger
    if not _tagger:
        _tagger.append(Tagger())
    return _hira("".join(w.feature.kana for w in _tagger[0](spelling) if w.feature.kana not in (None, "*")))


def file_clues(raw, readings=None):
    """The names a file says it holds — {"n": {spelling: reading in katakana, "" when it gives none}, "k": [the
    readings a nickname may start with]} — or None (§ A show's own name clues). `raw`: the file's text as written
    (its labels and readings still in it); `readings`: its sidecar's {spelling: reading}, if any."""
    labels = []
    for group in _LABEL_RE.findall(raw or ""):
        for part in _LABEL_PARTS.split(group):
            part = part.strip()
            if part.endswith("たち"):
                part = part[:-2]
            if part and not _NOT_A_NAME_LABEL.search(part):
                labels.append(part)
    given = {}
    if isinstance(readings, dict):
        given.update((str(k), _hira(str(v))) for k, v in readings.items() if k and v)
    for kanji, reading in _GIVEN_READING_RE.findall(raw or ""):
        # the reading is the name's at the run's end (東京爽子(さわこ): 爽子's): the longest end JMnedict reads so
        spelling = next((kanji[at:] for at in range(len(kanji) - 1)
                         if reading in (_show_entry(kanji[at:]) or ((), ()))[1]), kanji)
        given.setdefault(spelling, reading)
    if not labels and not given:
        return None
    names, nick = {}, set()
    for spelling, reading in given.items():
        entry = _show_entry(spelling)
        if entry is None or reading not in entry[1]:
            continue
        nick.add(reading)
        if len(spelling) >= 2 and _HAN.search(spelling) and reading != _told(spelling):
            names[spelling] = _kata(reading)
    for spelling in dict.fromkeys(labels):
        entry = _show_entry(spelling)
        if entry is None:
            continue
        reading = given.get(spelling)
        if entry[0] and not (reading and reading in entry[1]):
            continue                    # a common word first (先生, 人形), the file giving it no name's reading
        if not (reading and reading in entry[1]):
            told = _told(spelling)          # read alone, as a name is (平野 ひらの: in a line the tagger may say へいや)
            # one JMnedict has, else the one of its readings that starts most like the tagger's (柚葉: ゆずよう -> ゆずは)
            reading = told if told in entry[1] else max(entry[1], key=lambda r: (_common_start(r, told), -len(r)))
        names.setdefault(spelling, _kata(reading))
        if _HIRAGANA.match(_hira(spelling)):
            nick.add(_hira(spelling))
    # what may end a name before ちん / っち: every end of the kana run there (もやの: やの too — the run need not start it)
    candidates = {m.group(1)[at:] for m in _NICK_RE.finditer(raw or "") for at in range(len(m.group(1)) - 1)} - nick
    if candidates:
        written = set()
        spellings = {run[at:at + size] for run in set(_KANJI_RUN_RE.findall(raw))
                     for size in range(2, 5) for at in range(len(run) - size + 1)}     # 東京矢野 holds 矢野
        for spelling in spellings:
            entry = _show_entry(spelling)
            if entry:
                written.update(entry[1])
        nick |= candidates & written
    if not names and not nick:
        return None
    return {"n": names, "k": sorted(nick)}


class WorkNames:
    """A file's clues (`file_clues`) applied to its lines: `words` — one line's tokens after join_affixes — with every
    run they spell as one name, and a nickname cut out of the line first (`line`)."""
    __slots__ = ("names", "longest", "gate", "nick")

    def __init__(self, clues):
        self.names = dict((clues or {}).get("n") or {})
        self.longest = max(map(len, self.names), default=0)
        self.gate = re.compile("|".join(map(re.escape, sorted(self.names, key=len, reverse=True)))) \
            if self.names else None
        readings = (clues or {}).get("k") or ()
        self.nick = re.compile("(?:%s)(?:ちん|っち)" % "|".join(map(re.escape, sorted(readings, key=len, reverse=True)))) \
            if readings else None

    def words(self, tokenizer, line, words, joins):
        """The line's words with the file's names made one word each (the tagger's words otherwise). A line's first
        nickname is cut out (a second in the same line stays as the tagger reads it — never met in a measured
        season)."""
        from app.analyzer import join_affixes
        nick = self.nick.search(line) if self.nick is not None else None
        if nick is not None and not (nick.start() and line[nick.start() - 1] in "おご御"):   # never after お / ご
            recut = getattr(tokenizer, "_recut", None)
            if recut is None:
                from app.analyzer import Tagger
                recut = tokenizer._recut = (Tagger(), Tagger())
            a, b = nick.span()
            spelled = nick.group()
            name = self._name(list(recut[1](spelled)), spelled, _kata(spelled))
            if name is not None:        # no key a common word hasn't: the line as the tagger read it
                before = list(join_affixes(recut[0](line[:a]), joins, library=tokenizer.library)) if a else []
                after = list(join_affixes(recut[1](line[b:]), joins, library=tokenizer.library)) \
                    if b < len(line) else []
                name.white_space = line[:a][len(line[:a].rstrip()):]       # the space before it, as a node keeps
                return self.apply(before) + [name] + self.apply(after)
        return self.apply(words)

    def apply(self, words):
        if self.gate is None or not words or not self.gate.search("".join(w.surface for w in words)):
            return words
        out, i, n = [], 0, len(words)
        while i < n:
            hit = None
            for j in range(min(n, i + 6), i, -1):
                spelled = "".join(w.surface for w in words[i:j])
                if len(spelled) <= self.longest and spelled in self.names \
                        and not any(words[k].white_space for k in range(i + 1, j)):
                    hit = (j, spelled)
                    break
            if hit is not None and not (i and words[i - 1].surface in _PREFIXES
                                        and words[i - 1].feature.pos1 == "接頭辞") \
                    and not (hit[0] == i + 1 and name_lemma(words[i])):
                name = self._name(words[i:hit[0]], hit[1], self.names[hit[1]])
                if name is not None:
                    out.append(name)
                    i = hit[0]
                    continue
            out.append(words[i])
            i += 1
        return out

    @staticmethod
    def _name(run, spelled, reading):
        """`run` as ONE person's name spelled `spelled`, keyed by its reading in katakana (the run's own when the file
        gives none) — or by its spelling when a common word is keyed so; None when both are a common word's."""
        from app import analyzer
        from app.analyzer import WorkName, _joined
        sanitize = analyzer._sanitize_term if analyzer.SANITIZE_JA else None
        reading = reading or _kata("".join(w.feature.kana if w.feature.kana not in (None, "*") else w.surface
                                           for w in run))
        key = next((k for k in (reading, spelled)
                    if k and not _common_word_listed(k, lemma=k, sanitize=sanitize)), None)
        if key is None:
            return None
        base = _joined(run, spelled, "名詞", (key, reading))
        return WorkName(base.surface, base.feature._replace(pos2=_PROPER, pos3="人名", pos4="名"), base.parts,
                        base.white_space)


# --- Chinese: a show's own names and terms (NAMES-ZH-1) ----------------------------------------------------------- #
# (Sonic, 2026-12-04: "2 yes, on".) jieba's dictionary cuts a name it lacks into single characters that count as words
# (阿兹克 is 阿 / 兹 / 克 'gram'; 莫雷蒂 holds 雷 'thunder'), and a show's own terms too (魔药 is 魔 / 药). The Chinese twin
# of the work's own terms above (logic.names_zh_terms, on): a run of single characters the library keeps using together
# is ONE word in its files — its uses at least STICKY of the lone uses of its least-used character, FLOOR uses, KEEP to
# stay — when no dictionary spells it (jieba's, CC-CEDICT). Unlike a Japanese run, a Chinese one holds the words around
# a name (是 + 阿 / 兹 / 克), so every part of a run, 2..ZH_LONGEST characters, is weighed, and the longest the table
# holds is joined from the left (`_inside`). A run is cut one character at a time by jieba's dictionary and never holds
# a number, a sound or a pronoun / preposition / conjunction / particle character (`analyzer._zh_run_piece`), nor a
# measure word right after a number or 这 / 那 … (`analyzer._zh_counted`: 十九个钱 makes no 个钱), and no part made only of
# characters jieba tags a verb or an adverb joins (还欠, 都如) — NAMES-ZH-1 15a, Sonic 2026-12-05.
# A part joins only from FLOOR distinct lines (ZH-CUT-2, the lead's call on NAMES-ZH-1's For the lead 8): a show's name
# or term is said in many lines, while a line said again and again (a recap, a catchphrase, a bench's repeated line:
# 记得带伞 in 100 files made 带伞 a word) is one context, however often — so the floor counts lines, not uses.
# The same tables as Japanese's: the token store records each file's runs (`Record`, kind "w"; "l": the lines each run
# was said in, `song_lines.line_key`; "c": each name the address cue joined, analyzer._address_names, counted as a run —
# a name met only before 先生 joins without it too, each join a line of its own: the cue is its evidence;
# "q": each of their characters' uses) as it indexes it, computes the table after indexing (`zh_tables`), applies it
# as its cache is read (`apply_spans`), and live text joins through `join_zh` (analyzer.ChineseTokenizer). Shared data
# never sees it.
# Ignore names (logic.ignore_names, off by default) reads Chinese too: `zh_name_words`.
ZH_LONGEST = 6          # characters: the longest part of a run weighed as a name or a term


def zh_tables(records, previous=None, unsettled=None):
    """The Chinese library's table from every file's `Record` data: {"w": {spelling: [stickiness, spelling, "",
    spelling]}, "lang": "zh", "stamp": …} — each part of a recorded run, 2..ZH_LONGEST characters, joins at STICKY with
    FLOOR uses, or stays while KEEP when `previous` holds it; a part nearly always used inside a longer one that joins
    (阿兹 in 阿兹克: STICKY of its uses) is left to that one; no spelling jieba's dictionary or CC-CEDICT holds, and none
    made only of characters jieba tags a verb or an adverb (还欠, 有念, 都如: NAMES-ZH-1 15a, Sonic 2026-12-05). A name
    the address cue joined ("c") counts as its run, and one that joins is listed a person's ("p": `zh_name_words`). A
    record of auto-generated captions ("a") counts toward nothing. Every part, held or new, needs FLOOR distinct lines
    ("l": a run said in one line in 100 files is one; a record kept before lines were — no "l" — counts each use as a
    line, and so does each cue join).
    `unsettled`, a list: receives the spellings that passed only by being in `previous` and are not in these tables —
    with none, the same records and these tables give these tables again (`Store._update_names_tables`).
    One pass over the records' runs and cue names: O((runs + names) × ZH_LONGEST), each part's lines kept up to FLOOR."""
    uses, lone, cued = Counter(), Counter(), set()
    lines, unlined = {}, Counter()      # a part -> its distinct lines (up to FLOOR); uses no line is known for
    for data in records:
        if data.get("a"):
            continue
        for c, n in data.get("q", {}).items():
            lone[c] += n
        said = data.get("l")
        for span in data.get("s", ()):
            if span[5] != "w":
                continue
            spelling = span[6]
            size = len(spelling)
            for a in range(size - 1):
                for b in range(a + 2, min(size, a + ZH_LONGEST) + 1):
                    uses[spelling[a:b]] += 1
                    if said is None:
                        unlined[spelling[a:b]] += 1
        for spelling, keys in (said or {}).items():         # each run's lines: once a spelling, not once a use
            size = len(spelling)
            for a in range(size - 1):
                for b in range(a + 2, min(size, a + ZH_LONGEST) + 1):
                    held = lines.get(spelling[a:b])
                    if held is None:
                        held = lines[spelling[a:b]] = set()
                    if len(held) < FLOOR:
                        held.update(keys[:FLOOR])
        for spelling, n in data.get("c", {}).items():       # a name the address cue joined: its run, n times
            cued.add(spelling)
            size = len(spelling)
            for a in range(size - 1):
                for b in range(a + 2, min(size, a + ZH_LONGEST) + 1):
                    uses[spelling[a:b]] += n
                    unlined[spelling[a:b]] += n
    before = (previous or {}).get("w", {})
    passed = {}
    for spelling, n in uses.items():
        if n < FLOOR and spelling not in before:
            continue
        if len(lines.get(spelling, ())) + unlined[spelling] < FLOOR:
            continue                # one line said again and again is one context: no name, held or new
        least = min(lone[c] for c in spelling)
        if least <= 0:
            continue
        stick = min(1.0, n / least)
        if (stick >= STICKY and n >= FLOOR) or (spelling in before and stick >= KEEP):
            passed[spelling] = stick
    held = [spelling for spelling, stick in passed.items() if stick < STICKY or uses[spelling] < FLOOR]
    if passed:
        holders = {}                                # a part -> the longer passed spellings holding it
        for longer in passed:
            for a in range(len(longer) - 1):
                for b in range(a + 2, len(longer) + 1):
                    if b - a < len(longer):
                        holders.setdefault(longer[a:b], []).append(longer)
        passed = {spelling: stick for spelling, stick in passed.items()
                  if not any(uses[longer] >= STICKY * uses[spelling] for longer in holders.get(spelling, ()))}
    if passed:
        from app import zh_script
        from app.analyzer import _zh_tags
        import jieba
        jieba.initialize()          # its dictionary (FREQ) is empty until loaded: a reconcile may tokenize nothing
        freq = jieba.dt.FREQ
        simple = {spelling: zh_script.to_simplified(spelling) for spelling in passed}
        listed = cedict_kinds(simple.values())
        tags = _zh_tags()
        passed = {} if listed is None else {      # CC-CEDICT unreadable: no spelling can be shown to be no word
            spelling: stick for spelling, stick in passed.items()
            if not freq.get(simple[spelling]) and simple[spelling] not in listed
            and not all(str(tags.get(c) or "")[:1] in ("v", "d") for c in simple[spelling])}
    if unsettled is not None:
        unsettled += [spelling for spelling in held if spelling not in passed]
    tables = {"w": {spelling: [round(stick, 3), spelling, "", spelling] for spelling, stick in sorted(passed.items())},
              "lang": "zh"}
    people = sorted(cued.intersection(passed))
    if people:
        tables["p"] = people        # the ones the address cue joined: people's names, which Ignore names may hide
    tables["stamp"] = stamp_of(tables)
    return tables


def join_zh(pieces, words, table, starts=None):
    """`pieces` (analyzer.chinese_cut's, in Simplified) with each part of a run of single characters that `table` (the
    Chinese library's "w") holds made one piece, the longest from the left — `words`, the text the pieces spell as the
    tokenizer keys it (its script), is what the table is keyed by. `starts`, a pattern of the table's spellings' first
    two characters: a line holding none is passed over."""
    from app.analyzer import _zh_counted, _zh_run_piece
    if starts is not None and starts.search(words) is None:
        return pieces
    out, run, pos, at, before = [], [], 0, 0, ""

    def close():
        if len(run) >= 2:
            spelling = words[at:at + len(run)]
            last = 0
            for a, b in _inside(spelling, 0, len(spelling), table):
                out.extend(run[last:a])
                out.append("".join(run[a:b]))
                last = b
            out.extend(run[last:])
        else:
            out.extend(run)
        run.clear()

    for piece in pieces:
        if _zh_run_piece(piece) and not _zh_counted(before, piece):
            if not run:
                at = pos
            run.append(piece)
        else:
            if run:
                close()
            out.append(piece)
        pos += len(piece)
        before = piece
    if run:
        close()
    return out


def zh_starts(tables):
    """The Chinese table's first-two-characters pattern (`_term_starts_of`), or None without a table."""
    return _term_starts_of(tables)[0] if tables and tables.get("w") else None


def zh_name_words(lemmas, tables=None):
    """Ignore names for Chinese (§ Ignore names; NAMES-ZH-1, Sonic 2026-12-04 "1 yes"): of the store's words
    (`lemmas`), the ones that are people's names, sorted — a word of 2+ characters that jieba's dictionary tags as a
    person (nr, nrfg, nrt) or doesn't hold at all (a name its model guessed: 李明, 班森; one the address term showed:
    阿兹克), that CC-CEDICT lists as no common word (谢谢 and 小姐 are tagged nr, and are words), that holds no common word
    of 2+ characters (a phrase), and that ends in no grammar character (`analyzer._zh_grammar_char`: a
    name may end in 克 or 特, which jieba tags a numeral and an adverb). Never a part the library's table joins
    (`tables`: as often a term as a person — 魔药) unless the address cue joined it ("p": 阿兹克先生), nor a common word a
    show uses as a name (愚者): ignoring a lemma hides it everywhere. One pass over the words with set lookups; CC-CEDICT is asked only of the person-tagged and unknown
    ones."""
    from app import analyzer, zh_script
    import jieba
    jieba.initialize()
    freq, tags = jieba.dt.FREQ, analyzer._zh_tags()
    joined = set(((tables or {}).get("w") or {})).difference((tables or {}).get("p") or ())
    persons = {}
    for lemma in lemmas:
        if len(lemma) < 2 or lemma in joined or not analyzer.chinese_word(lemma):
            continue
        simple = zh_script.to_simplified(lemma)
        if analyzer._zh_grammar_char(simple[-1]):
            continue
        if not freq.get(simple) or str(tags.get(simple) or "") in ("nr", "nrfg", "nrt"):
            persons[lemma] = simple
    if not persons:
        return []
    asked = set()
    for simple in persons.values():
        asked.update(simple[a:b] for a in range(len(simple) - 1) for b in range(a + 2, len(simple) + 1))
    kinds = cedict_kinds(asked)
    if kinds is None:               # CC-CEDICT unreadable: no word can be shown to be no common word
        return []
    common = {spelling for spelling, (word, _proper) in kinds.items() if word}
    return sorted(lemma for lemma, simple in persons.items()
                  if not any(simple[a:b] in common for a in range(len(simple) - 1)
                             for b in range(a + 2, len(simple) + 1)))


def cedict_kinds(spellings):
    """{spelling (Simplified): (a common word, a proper noun)} of each of `spellings` CC-CEDICT lists — read from the
    shipped meanings table (app/gloss_zh_data.py, all 125k entries with their pinyin: a proper noun's is capitalised),
    only the blocks that may hold them. None when the table can't be read: the callers then join and ignore
    nothing, never treating every spelling as no word."""
    wanted = {spelling.encode("utf-8") for spelling in spellings}
    if not wanted:
        return {}
    out = {}
    try:
        from app import gloss_zh_data
        from app.journey_render import _gloss_lines
        for line in _gloss_lines(gloss_zh_data, wanted):
            fields = line.split(b"\t", 3)
            if len(fields) < 3 or fields[0] not in wanted:
                continue
            key = fields[0].decode("utf-8")
            word, proper = out.get(key, (False, False))
            if fields[2][:1].isupper():
                proper = True
            else:
                word = True
            out[key] = (word, proper)
    except Exception:
        return None
    return out
