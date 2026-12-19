"""The match index — how a word on an Anki card is recognised as a word on Surasura's list.

Core since the Anki backlog became something the report shows too (Junban_Backlog_Spec §5.1): the
report's backlog badge and Junban's reorder must give the same answer, and core never imports
`modules/`. `modules/junban/match.py` re-exports every name — the `app/anki_connect.py` /
`modules/junban/ankiconnect.py` precedent — so Junban's call sites and tests read it unchanged.

Two sides that never agreed until now. anki_miner writes UniDic's **`orth_base`** onto the card for
verbs and adjectives (the surface form otherwise); Surasura's analyser writes UniDic's canonical
**`lemma`**. They disagree systematically, and not rarely — measured on the live collection, **20.6%
of mined words can only ever match through the orth**:

    引きずって  ->  lemma 引き摺る   orth 引きずる    <- the card says 引きずる
    お伽話      ->  lemma 御伽話     orth お伽話
    スドウ      ->  lemma スドウ     orth 須藤        <- the show writes 須藤

That is why `priority_learning_list.csv` grew an `Orth` column (spec §4, "D4"), and why the index
below keys **`Orth` first and `Word` second**: the orth is the spelling the user actually sees, so it
is the primary key, and the lemma catches every noun and anything unconjugated.

Scope and cost
--------------
Pure: no network, no tkinter, no writes, and deliberately **no fugashi**. `settings_manager` imports
the junban package on every settings load, and that package reaches this file, so a tokenizer must
never become reachable from it. The
tokenizer fallback described in spec §6 (tokenize the Anki word, look the lemma up against `Word`) is
therefore *not* here — it belongs to whoever already holds a tokenizer, and it is a secondary key
anyway: it mis-tokenises isolated words (`まく` -> `膜`) and 15.6% of real mined expressions are
multi-token.

The shape of `analyzer.load_known_words` is the model followed here — trust the explicit string
first, then the derived forms — because it solves the same problem from the other end.
"""

import csv
import html
import json
import os
import re
import threading
import unicodedata
from array import array
from bisect import bisect_left
from collections import namedtuple

from app.path_utils import list_reader
from app.unicode_ranges import HAN, KANA

# --- normalisation ---------------------------------------------------------------------------- #
# Ruby readings go BEFORE tags, or stripping <ruby>漢字<rt>かんじ</rt></ruby> fuses the reading onto
# the word and yields 漢字かんじ, which matches nothing on either side. Mirrors the same guard in
# `app/anki_utils.extract_field_text`.
_RUBY_RE = re.compile(r'<rp>.*?</rp>|<rt>.*?</rt>', re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r'<[^<]+?>')
# An unterminated <img (a truncated field, a hand-edited note) survives the tag pass. It is the one
# residue worth naming: a picture-only field is common on mined cards and must reduce to "".
_IMG_RE = re.compile(r'<img[^>]*>?', re.IGNORECASE)
_SOUND_RE = re.compile(r'\[sound:[^\]]*\]?', re.IGNORECASE)
# Anki furigana: a bracket binds to the token immediately before it, and each ruby segment after the
# first is introduced by a space. Consuming that separator here is what turns 日本[にほん] 語[ご]
# into 日本語 rather than "日本 語" — a mined word never contains a space.
_FURIGANA_RE = re.compile(r'\s*([^\s\[\]]+)\[[^\]]*\]')
_STRAY_BRACKET_RE = re.compile(r'\[[^\]]*\]')
# Zero-width joiners and a stray BOM ride along in copied-and-pasted fields and are invisible in the
# Anki editor, so a mismatch caused by one is impossible to see and impossible to fix by hand.
_ZERO_WIDTH_RE = re.compile('[\u200b\u200c\u200d\u2060\ufeff\u00ad]')
_WHITESPACE_RE = re.compile(r'\s+')
# Hiragana and katakana only (\u30fc included) \u2014 the words the kana fold (L4) may compare. The kana
# blocks (app/unicode_ranges.py); the template's foldKana tests the same set.
_KANA_ONLY_RE = re.compile(f'^[{KANA}]+$')

# The columns `priority_learning_list.csv` carries example sentences in, best first. Read by NAME —
# an older results folder that predates them simply offers no sentence (WP-L).
CONTEXT_COLUMNS = ("Context 1", "Context 2", "Context 3")


def normalize_word(raw):
    """The one spelling both sides agree on, or `""` when the field holds no word at all.

    Mirrors anki_miner's own known-words scan step for step (spec §5), because a normalisation the
    two sides do differently is worse than none: it produces confident, silent mismatches.

      1. drop ruby readings, then HTML tags, then `<img>` and `[sound:…]` residue
      2. unescape entities — *after* the tags, so an escaped `&lt;b&gt;` stays literal text
      3. drop zero-width characters
      4. strip Anki furigana brackets (食べる[たべる] -> 食べる)
      5. NFC, collapse whitespace, strip

    **Never lowercased.** Case carries no meaning in Japanese or Chinese, and folding it would
    quietly damage the romaji and Latin entries that do turn up in real decks.
    """
    if not isinstance(raw, str) or not raw:
        return ""

    text = _RUBY_RE.sub('', raw)
    text = _TAG_RE.sub('', text)
    text = _IMG_RE.sub('', text)
    text = _SOUND_RE.sub('', text)
    text = html.unescape(text)
    text = _ZERO_WIDTH_RE.sub('', text)
    text = _FURIGANA_RE.sub(r'\1', text)
    text = _STRAY_BRACKET_RE.sub('', text)
    text = unicodedata.normalize('NFC', text)
    # `\s` covers the no-break space `&nbsp;` just unescaped into, and CRLF from a pasted field.
    return _WHITESPACE_RE.sub(' ', text).strip()


# --- the word a card's field holds -------------------------------------------------------------- #
# A Japanese card holds ONE word — JMdict's headword, anki_miner's one note per word. A field typed or
# edited by hand carries more, none of it the word: a second line (Anki writes each line of a field as a
# <br> or a <div>), the brackets or stop it was typed in (「撒く」, 撒く。), a reading or a note in
# parentheses (仰ぐ（あおぐ）, 勉強(する)), a second word after a list separator (上層部、首脳部, 撒く・巻く).
_LINE_TAG_RE = re.compile(r'<br\s*/?>|</?(?:div|p|li)\b[^>]*>', re.IGNORECASE)
# Parentheses and the lenticular / square / tortoise-shell brackets hold annotations; no headword holds one.
_NOTE_RE = re.compile(r'[（(【［〔][^（）()【】［］〔〕]*[）)】］〕]')
# 、，, ／/ ；; and spaces part the words of a list. So does ・ — except between katakana, where it parts
# the pieces of one foreign name or word (ジョン・スミス: the 中黒 convention).
_SEPARATOR_RE = re.compile(r'[、，,／/；;\s]|(?<![ァ-ヺー])・|・(?![ァ-ヺー])')
# A Chinese field's words are parted the same way, but never at a dot: Chinese writes ・ or · between the parts of one
# foreign name (约翰・列侬, 哈利·波特 — the 间隔号), never between two words.
_ZH_SEPARATOR_RE = re.compile(r'[、，,／/；;\s]')


def _bare(text):
    """`text` without the punctuation around it (Unicode's P categories): 「撒く」 -> 撒く, 撒く。 -> 撒く."""
    start, end = 0, len(text)
    while start < end and unicodedata.category(text[start]).startswith("P"):
        start += 1
    while end > start and unicodedata.category(text[end - 1]).startswith("P"):
        end -= 1
    return text[start:end]


def card_word(raw, language=None):
    """The word a card's word field holds, "" when it holds none.

    Japanese: `normalize_word` of the field's first line, its annotations in brackets dropped, its first
    word when a separator parts several, the punctuation around it gone — 撒く<br>まく, 「撒く」, 撒く。 and
    撒く・巻く are all 撒く; 仰ぐ（あおぐ） is 仰ぐ. Chinese: the same reading, never parted at a name's dot
    (`_ZH_SEPARATOR_RE`) — 学习 (xuéxí), 学习 xuéxí, 学习 / 學習, 「学习」 and 学习<br>xuéxí are all 学习; 约翰・列侬 is
    one name. Any other language: `normalize_word` as it stands.

    The Japanese line is read in NFKC, as the tagger reads text (`analyzer.tagger_text`): a half-width field is the
    word in full width — ﾊﾞｼｯと is バシッと, ｼﾞｮﾝ･ｽﾐｽ is ジョン・スミス — the spelling the list's keys carry."""
    if language not in ("ja", "zh"):
        return normalize_word(raw)
    if not isinstance(raw, str):
        return ""
    line = next((text for text in (normalize_word(part) for part in _LINE_TAG_RE.split(raw)) if text), "")
    line = unicodedata.normalize("NFKC", line)
    line = _NOTE_RE.sub("", line) or line
    for piece in (_SEPARATOR_RE if language == "ja" else _ZH_SEPARATOR_RE).split(line):
        word = _bare(piece)
        if word:
            return word
    return ""


# --- a word field that holds a sentence ----------------------------------------------------------- #
# Some decks keep a sentence where the word goes (Sonic, alpha 9: his Word field is the card's Sentence). A sentence is
# no card's one word: the known-words sync reads it as it reads an "Also read" line — every word in it known — and the
# Anki window says so. What makes one is Japanese's own marks, never a deck's: two clauses or more with a sentence end
# (。！？: 今、何時？), or one clause with a stop or clauses parted by a comma (、，) or a space, unless every part is a
# word of its own — a word with its reading (撒く まく, 撒く、まく。) or JMdict's kanji spellings (上層部、首脳部, 撒く。).
# A list mark (・ ／ ；) parts words, never clauses. A field of one clause and no stop is read whole by `card_word`
# already (そんな気がする, 気がする): no sentence. Chinese: the same marks but never a space (学习 xuéxí is a word and its
# pinyin), no dictionary. The line is read in NFKC first, so ．！？ are . ! ? there — and . is no stop (1.5倍).
_SENTENCE_END_RE = re.compile(r'[。!?‼⁇⁈⁉]')
_CLAUSE_RE = re.compile(r'[、，,。!?‼⁇⁈⁉\s]')
_ZH_CLAUSE_RE = re.compile(r'[、，,。!?‼⁇⁈⁉]')


def holds_sentence(raw, language=None):
    """Does a card's word field hold a sentence rather than a word? Its first line is read as `card_word` reads it (in
    NFKC, its notes in brackets dropped), then parted into clauses (`_CLAUSE_RE`). Japanese: a sentence when it holds a
    sentence end or two clauses or more: always for two clauses with a stop (今、何時？), else unless its clauses are a
    word and its readings in kana (撒く まく, with no stop inside) or each a JMdict kanji spelling (上層部、首脳部,
    撒く。); with the dictionary unread, every clause counts as no word. Chinese: a sentence end or two clauses holding a
    Chinese character (`_ZH_CLAUSE_RE`). Any other language: never."""
    if language not in ("ja", "zh") or not isinstance(raw, str):
        return False
    line = next((text for text in (normalize_word(part) for part in _LINE_TAG_RE.split(raw)) if text), "")
    line = unicodedata.normalize("NFKC", line)
    line = _NOTE_RE.sub("", line) or line
    script = re.compile(f'[{HAN}]' if language == "zh" else f'[{KANA}{HAN}]')
    clauses = [c for c in (_bare(p) for p in (_ZH_CLAUSE_RE if language == "zh" else _CLAUSE_RE).split(line))
               if script.search(c)]
    stop = bool(_SENTENCE_END_RE.search(line))
    if not clauses or (len(clauses) < 2 and not stop):
        return False
    if language == "zh":
        return True
    han = re.compile(f'[{HAN}]')
    if (len(clauses) > 1 and not _SENTENCE_END_RE.search(_bare(line)) and han.search(clauses[0])
            and all(_KANA_ONLY_RE.match(c) for c in clauses[1:])):
        return False                                    # a word and its readings: 撒く まく (本当？うん、そう is none)
    if stop and len(clauses) > 1:
        return True                                     # 今、何時？ — dictionary words, and a sentence
    entries = _dictionary_entries()
    return entries is None or not all(entries[0].get(c) for c in clauses)


def fold_kana(text):
    """Katakana to hiragana, everything else as it is: スルリ -> するり, ピカピカ -> ぴかぴか.

    The same word is written in either script — a sound word in katakana on one card and in
    hiragana in the subtitles — and neither side is wrong. ー has no hiragana form and stays.
    """
    return "".join(chr(ord(ch) - 0x60) if "ァ" <= ch <= "ヶ" else ch for ch in text)


# --- WP-N: the report's own markers ✦ / ⚖ / 📖 -------------------------------------------------- #
# The three names, in the order the panel lists them. **ASCII on purpose**: these become Anki tags
# (`Surasura::star`), and a tag has to be typable in Anki's search box — `tag:Surasura::✦` is
# miserable to use and impossible to remember. The glyph belongs in the UI, never in the data.
MARKERS = ("star", "lopsided", "reading")

# The fallback thresholds, matching the shipped `settings.json` `logic.priority_markers` block
# exactly. They exist for a settings dict that has no `logic` section at all (a hand-built one, or a
# profile written before the block existed) — the live values are always read from settings, because
# these marks are a RENDER-time decision: changing a threshold re-renders the report, it does not
# force a re-analysis, and baking the marks into a CSV column would turn it into one (spec WP-N).
MARKER_DEFAULTS = {"priority_threshold": 0.5, "priority_min": 3, "lopsided_threshold": 0.85}

# `Occurrences` on the priority list, `Occurrences (Global)` on the progressive one. The same word,
# the same number, two names — and WP-M means junban now reads both files, so both are honoured
# exactly as the journey honours them (`journey_render.marks_of`).
TOTAL_COLUMNS = ("Occurrences (Global)", "Occurrences")

_LEADING_INT_RE = re.compile(r'-?\d+')


def marker_thresholds(settings):
    """`logic.priority_markers`, read defensively. Never the hardcoded numbers when settings have them.

    The report computes ✦ / ⚖ live in the browser from this same block, so a user who moves a
    threshold sees the report and the Junban preview agree without re-analysing anything. A missing
    or malformed value falls back per-key rather than wholesale: half a block is still worth half a
    block.
    """
    block = (settings or {}).get("logic")
    block = block.get("priority_markers") if isinstance(block, dict) else None
    out = dict(MARKER_DEFAULTS)
    if isinstance(block, dict):
        for key, fallback in MARKER_DEFAULTS.items():
            value = block.get(key)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                continue
            out[key] = value
    return out


def normalize_markers(value):
    """The `junban_only_markers` subset, as a stable tuple of known names in `MARKERS` order.

    Unknown names are dropped here and reported separately by `unknown_markers` — silently widening
    a filter to "everything" because of a typo would reorder cards the user asked to leave alone.
    """
    if value is None:
        return ()
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple, set, frozenset)):
        return ()
    chosen = {str(name).strip().lower() for name in value}
    return tuple(name for name in MARKERS if name in chosen)


def unknown_markers(value):
    """The names in `junban_only_markers` this version does not recognise, for preflight to refuse."""
    if value is None or isinstance(value, str):
        value = [value] if isinstance(value, str) else []
    if not isinstance(value, (list, tuple, set, frozenset)):
        return []
    return sorted({str(name).strip() for name in value
                   if str(name).strip() and str(name).strip().lower() not in MARKERS})


def _count(value):
    """`parseInt(x) || 0`, in Python — the templates' own reading of these columns.

    A blank cell, a missing column and a stray `"1,234"` all have to become a number rather than a
    traceback: this runs over every row of a 3,700-row list on the way to a collection write.
    """
    found = _LEADING_INT_RE.match(str("" if value is None else value).strip())
    return int(found.group()) if found else 0


def row_total(row):
    """The word's total occurrences, whichever of the two column names this file uses."""
    for column in TOTAL_COLUMNS:
        if column in (row or {}):
            return _count(row.get(column))
    return 0


def row_markers(row, thresholds=None):
    """`frozenset` of the markers one CSV row carries — the same rule as the journey's `journey_render.marks_of` (the
    old page's, `web_app.html`, before it retired):

    ```js
    isLopsided = pTotal > 0 && (pHigh / pTotal) >= lopsided_threshold
    isPriority = !isLopsided && pTotal >= priority_min
                 && ((pHigh + pLow) / pTotal) >= priority_threshold
    isReading  = data.Modality === 'reading'
    ```

    ⚠ **`star` requires `not lopsided`.** They are mutually exclusive: a word that is overwhelmingly
    from one tier does NOT also get a star, however good its combined ratio looks. Treating them as
    independent flags is wrong in a way that looks entirely plausible — on the live library it would
    star all 39 lopsided words, because every one of them also clears the star ratio.

    A blank `Modality` means "hearable **or** not enough evidence". It is deliberately not a claim
    either way, so it is never asserted as "not a reading word" beyond the absence of the mark.
    """
    row = row or {}
    limits = thresholds if isinstance(thresholds, dict) else MARKER_DEFAULTS
    high = _count(row.get("Count (High)"))
    low = _count(row.get("Count (Low)"))
    total = row_total(row)

    lopsided = total > 0 and (high / total) >= limits.get(
        "lopsided_threshold", MARKER_DEFAULTS["lopsided_threshold"])
    star = (not lopsided
            and total >= limits.get("priority_min", MARKER_DEFAULTS["priority_min"])
            and total > 0
            and ((high + low) / total) >= limits.get(
                "priority_threshold", MARKER_DEFAULTS["priority_threshold"]))
    reading = str(row.get("Modality") or "").strip().lower() == "reading"

    marks = set()
    if star:
        marks.add("star")
    if lopsided:
        marks.add("lopsided")
    if reading:
        marks.add("reading")
    return frozenset(marks)


# --- the index -------------------------------------------------------------------------------- #
# One pass over one list. `rank_of` is what the planner needs, `contexts_of` what WP-L's sentence
# needs, `marks_of` what WP-N's preview column and marker tags need — all three off the same read,
# because the file is 14 MB on a real library and reading it twice to answer two questions about the
# same row is work for no one. `journey_of` is each key's `(file, score, total)` — the numbers the
# journey orders by — so a word below the list's cut-off can be placed among the listed ones
# (Junban_Backlog_Spec §11.1). `words` is each row's own word (its `Word`), by rank — what the row a
# key reaches IS (`not_the_name`, `another_word`); `orths` each row's own spelling (its `Orth`), by
# rank — a card written so is that row's own (`another_word`). None for an index built by hand.
Index = namedtuple("Index", "rank_of contexts_of marks_of journey_of words orths", defaults=(None, None))


def load_rank_index(csv_path):
    """`{normalized_word: rank}` — `build_index`'s first third, and the only one the planner needs."""
    return build_index(csv_path).rank_of


def load_index(csv_path, want_contexts=False):
    """`(rank_of, contexts_of)` — the two-value view WP-L's callers already read."""
    return tuple(build_index(csv_path, want_contexts=want_contexts))[:2]


def build_index(csv_path=None, want_contexts=False, thresholds=None, only=None, language=None, rows=None):
    """`Index(rank_of, contexts_of, marks_of, journey_of)` from an ordered Surasura list.

    **From the CSV or from rows** (E1.1 02 §4): `rows`, when given, are the list's rows in order as dicts named like
    the CSV's columns — the fast re-plan's (`plan_engine.Result.rows`) — and are read by the very same code below, so
    the index from the engine's rows is the index from the CSV a Generate of that order writes.

    **Either list** (WP-M): `results/priority_learning_list.csv`, whose row order is raw leverage,
    or `results/progressive_learning_list.csv`, whose row order is file order then within-file score
    — literally "in the order you will meet it". The reader is the same for both because the two
    files name a word the same way (`Word` + `Orth`, pinned by
    `tests/test_orth_column.py::test_both_output_lists_name_a_word_the_same_way`); the only
    difference is that a word recurs across files in the progressive list, and there **first
    occurrence wins**, which the "never overwrite a lower rank" rule below already gives for free.

    **The row index IS the rank.** The file is already in learn order — row 0 is rank 0 — so no
    column is consulted for it, and a row that yields no usable key still consumes its rank rather
    than shifting every row beneath it.

    Per row, in this precedence, and **never overwriting a lower rank**: `Orth` (the spelling
    anki_miner writes onto the card), then `Word` (the lemma). A key reached from several rows keeps
    the best rank it ever had; the same rank reached by several keys is the point — that is what
    clusters a word's cards together (spec §7).

    Read as `utf-8-sig`: the CSV carries a BOM, and without this the first column name comes back as
    `\\ufeffWord` and every lookup by name misses. Columns are read by NAME, never by position —
    `Orth` is second today and was absent entirely before D4, so older result folders load fine and
    simply match on the lemma alone.

    `contexts_of` maps the same keys to that row's `Context 1..3` — the example sentences WP-L's
    optional touch-up offers the card — and is built **only** when `want_contexts` is on. Those
    three columns are the bulk of a real priority list, so a run with the sentence feature off must
    not pay to hold them. An older results folder that predates the columns simply yields no
    contexts, which is not an error: there is nothing to add, and nothing to add is fine.

    `marks_of` maps the same keys to that row's ✦ / ⚖ / 📖 (WP-N) and is built for **every** row,
    filter or no filter: the preview's marker column should show the user why a word was left out,
    not go blank on the words the filter removed.

    `only`, when non-empty, is the `junban_only_markers` subset. A row carrying none of the wanted
    markers simply **contributes no key**, so its word is unmatched — which already means "keeps its
    existing relative order, at the back" (spec §7). That is the whole implementation of the filter:
    no new ordering concept, no stranded cards, and the contiguous block from `min(due)` is
    untouched.

    Returns empty dicts for a missing, empty or unreadable file. Whether the list is present at all
    is preflight's question (spec §18.0/WP-G), not this function's, and raising here would take the
    panel down over a first run that has never been analysed.

    **The spellings the content used (L3, Junban_Backlog_Spec §5.1).** A row's `Forms` — every
    other way the word was written in the library (`|`-joined) — become keys too, but only AFTER
    every `Orth` and `Word`: a spelling that is some other row's own word belongs to that row
    (生き the noun is not 生きる's 生き). With `language="ja"` two more rules apply:

      * **one-character keys are only a row's own word.** 49 one-character `Orth` keys stood in the
        live index — surnames whose commonest spelling is one kanji (タニ -> 谷, アズマ -> 東) and
        interjections (おー -> お) — and a real 谷 card matched the surname. A one-character lemma
        (with single characters switched on) is still its own key. Chinese keeps them all: most of
        its commonest words are one character.
      * **the kana fold (L4).** Every kana-only key is also filed under its hiragana form, so スルリ
        on a card finds するり in the list; `lookup` folds the card's side. Added last, so it never
        displaces a word that is really spelled that way.
    """
    index = {}
    contexts = {}
    marks_of = {}
    journey_of = {}
    words = []                  # each row's own word, by rank
    orths = []                  # each row's own spelling, by rank
    empty = Index(index, contexts, marks_of, journey_of, words, orths)
    if rows is None and (not csv_path or not os.path.isfile(csv_path)):
        return empty

    wanted_marks = set(normalize_markers(only))
    limits = thresholds if isinstance(thresholds, dict) else MARKER_DEFAULTS
    japanese = language == "ja"
    later = []                  # (rank, [Forms keys], contexts, marks, ranked, numbers) — the L3 pass

    def _add(key, rank, row_contexts, marks, ranked, numbers):
        marks_of.setdefault(key, marks)
        if ranked and key not in index:
            index[key] = rank
            journey_of[key] = numbers
            if want_contexts and row_contexts:
                contexts[key] = row_contexts

    def _read(source):
        for rank, row in enumerate(source):
            row_contexts = None
            if want_contexts:
                # Read by NAME and in order, best first. A blank cell is skipped rather than
                # offered as an empty sentence.
                row_contexts = [str(row.get(column) or "").strip()
                                for column in CONTEXT_COLUMNS]
                row_contexts = [text for text in row_contexts if text]
            marks = row_markers(row, limits)
            ranked = not wanted_marks or bool(marks & wanted_marks)
            # The journey's own sort key for this row: its file (`Sequence`, the progressive
            # list only — 0 on the priority list), its `Score`, its total occurrences.
            numbers = (_count(row.get("Sequence")), _count(row.get("Score")), row_total(row))
            lemma = normalize_word(row.get("Word"))
            words.append(lemma)
            orths.append(normalize_word(row.get("Orth")))
            for column in ("Orth", "Word"):
                key = normalize_word(row.get(column))
                if not key or (japanese and len(key) == 1 and key != lemma):
                    continue
                _add(key, rank, row_contexts, marks, ranked, numbers)
            forms = [normalize_word(form) for form in str(row.get("Forms") or "").split("|")]
            forms = [form for form in forms if form and not (japanese and len(form) == 1)]
            if forms:
                later.append((rank, forms, row_contexts, marks, ranked, numbers))
    try:
        if rows is not None:
            _read(rows)
        else:
            with open(csv_path, "r", encoding="utf-8-sig", newline="") as handle:
                _read(list_reader(handle))
    except (OSError, UnicodeError, csv.Error):
        # A truncated or unreadable list means "no matches", which the planner already handles by
        # leaving every card where it is. It must never mean "crash on the way to a write".
        return Index({}, {}, {}, {})

    for rank, forms, row_contexts, marks, ranked, numbers in later:
        for key in forms:
            if key not in marks_of:     # a word some row IS keeps that row, marks included
                _add(key, rank, row_contexts, marks, ranked, numbers)

    if japanese:
        for key in [key for key in marks_of if _KANA_ONLY_RE.match(key)]:
            folded = fold_kana(key)
            if folded != key and folded not in marks_of:
                marks_of[folded] = marks_of[key]
                if key in index:
                    index[folded] = index[key]
                    journey_of[folded] = journey_of[key]
                    if key in contexts:
                        contexts[folded] = contexts[key]

    return Index(index, contexts, marks_of, journey_of, words, orths)


def lookup(word, rank_of, language=None):
    """The list key a card's word reaches — L1 to L4 of the match ladder — or `""` for none.

    `Orth`, `Word` and `Forms` keys all live in `rank_of`, so one exact test covers the first
    three; for Japanese, a kana-only word that misses is tried again folded to hiragana, the other
    half of `build_index`'s fold.
    """
    if not isinstance(word, str) or not word or not rank_of:
        return ""
    if word in rank_of:
        return word
    if language == "ja" and _KANA_ONLY_RE.match(word):
        folded = fold_kana(word)
        if folded in rank_of:
            return folded
    return ""


def library_floor(path):
    """The list's own cut-off — the occurrences a word needs to be on it (the run's `min_count`) —
    from the library map, or None when there is no map to read it from. What "frequent enough" means
    for a phrase the list cannot hold (Junban's "List first", 2026-09-23)."""
    try:
        with open(path, encoding="utf-8") as handle:
            floor = (json.load(handle).get("settings") or {}).get("min_count")
    except (OSError, ValueError, AttributeError, TypeError):
        return None
    return floor if isinstance(floor, (int, float)) and not isinstance(floor, bool) else None


def load_library(path, language=None):
    """`{key: (file, score, total)}` for every word in the library — below the list's cut-off
    included — from `results/library_frequency.json`, which every run writes since ENGINE_REVISION
    11 (Junban_Backlog_Spec §11.1). `file` is the word's first file in study order and `score` its
    weighted count: the journey's own sort key, so a mined word the list cut off can still be placed
    exactly where the journey would meet it.

    Keyed like `build_index`: by the word (UniDic's lemma) and by the spelling the content uses —
    the one anki_miner writes onto the card — with the same Japanese rules (a one-character key only
    for a one-character word; every kana-only key also under its hiragana form). A key two of a
    word's readings share keeps the higher-scoring one: the sense the library leans on.

    `{}` for a missing or unreadable file, or one written before revision 11 (its entries stop at
    the four counts): there is then no journey to place by, and the caller says so.
    """
    return _library_names(_library_words(path), language)


def library_keys(path, language=None):
    """`{name: ((lemma, reading), …)}`: every word of the library each name reaches, `load_library`'s
    names by its one walk (so the two can't drift), keeping EVERY reading a name has (流行 reaches
    リュウコウ and ハヤリ) where `load_library` keeps the higher-scoring one. A key is the run's own
    `(lemma, reading)`. *Your word list* reads it (`app/word_list.py`, WL-1).

    `{}` for a missing or unreadable file, or one another language's run wrote (results/ holds one
    language's run at a time: `analyzer.library_counts`'s rule)."""
    words = _library_words(path, language)
    keys = {}
    _library_names(words, language, keys)
    return keys


def _library_words(path, language=None):
    """The `words` of `library_frequency.json` at `path`, or {} (missing, unreadable, not a dict — or, with
    `language`, another language's map)."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        words = data.get("words") or {}
        if language is not None and (data.get("settings") or {}).get("language", language) != language:
            return {}
    except (OSError, ValueError, AttributeError, TypeError):
        return {}
    return words if isinstance(words, dict) else {}


def _library_names(words, language, keys=None):
    """`load_library`'s one walk over the map's `words`: {name: numbers}; with `keys` (a dict), it also fills
    {name: (key, …)} — every word each name reaches, by the same names and the same Japanese rules."""
    japanese = language == "ja"
    out = {}
    # The names are the analyzer's own lemma and spelling, never a card field, so NFC is all the
    # cleaning they need — `normalize_word` on every one of ~25k entries was half a preview.
    nfc = unicodedata.normalize

    def number(value):          # the map holds plain ints; anything else is read the careful way
        return value if type(value) is int else _count(value)

    for key, entry in words.items():
        if not isinstance(key, str) or not isinstance(entry, list) or len(entry) < 7:
            continue
        lemma = nfc("NFC", key.split("|")[0]).strip()
        numbers = (number(entry[4]), number(entry[5]), number(entry[0]))
        spelling = nfc("NFC", entry[6]).strip() if isinstance(entry[6], str) else ""
        word = tuple(key.split("|", 1)) if "|" in key else (key, "")      # the run's (lemma, reading)
        for name in (spelling, lemma):
            if not name or (japanese and len(name) == 1 and name != lemma):
                continue
            held = out.get(name)
            if held is None or numbers[1] > held[1]:
                out[name] = numbers
            if keys is not None:
                reached = keys.setdefault(name, [])
                if not reached or reached[-1] != word:      # a spelling that is the lemma: one key, not two
                    reached.append(word)
    if japanese:
        for name in [name for name in out if _KANA_ONLY_RE.match(name)]:
            folded = fold_kana(name)
            if folded != name and folded not in out:
                out[folded] = out[name]
                if keys is not None:
                    keys[folded] = keys[name]
    if keys is not None:
        for name, reached in keys.items():
            keys[name] = tuple(reached)
    return out


# --- the card's own sentence (Junban_Backlog_Spec §5.4: i+1 and multi-unknown) ------------------ #
_BOLD_OPEN, _BOLD_CLOSE = "\x01", "\x02"
_BOLD_RE = re.compile(r'<b\b[^>]*>(.*?)</b>', re.IGNORECASE | re.DOTALL)


def sentence_span(raw, word):
    """`(text, start, end)`: a card's sentence field as plain text, and where the card's word sits
    in it — the `<b>` span anki_miner marks (268 of 376 real cards carry one; it holds the word as
    conjugated: <b>多すぎます</b>), else the word's first occurrence. `None` when the field is empty
    or the word cannot be found, rather than a guess."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    marked = _BOLD_RE.sub(lambda m: _BOLD_OPEN + m.group(1) + _BOLD_CLOSE, raw, count=1)
    text = normalize_word(marked)
    if not text:
        return None
    start = text.find(_BOLD_OPEN)
    if start >= 0:
        end = text.find(_BOLD_CLOSE, start)
        plain = text.replace(_BOLD_OPEN, "").replace(_BOLD_CLOSE, "")
        if end > start + 1:
            return plain, start, end - 1
        text = plain
    text = text.replace(_BOLD_OPEN, "").replace(_BOLD_CLOSE, "")
    at = text.find(word) if isinstance(word, str) and word else -1
    return (text, at, at + len(word)) if at >= 0 else None


def unknowns_beside(word, raw, tokenize, unknown, units=None, skip=None, words=None):
    """How many words of the card's sentence the learner does not know yet OUTSIDE the card's own
    word: 0 makes the card i+1 — the one new thing in its sentence is the card (a phrase made of
    known words counts, D1). `None` when there is no sentence to read or no word to find in it.

    `tokenize(text)` yields the analyzer's `(lemma, reading, surface, orth)`; `unknown(token)` is
    the caller's verdict on one token — its known words, ignore lists and skips — so this stays
    free of them. Tokens are located by their surfaces in order, since the tokenizer drops
    punctuation.

    The card's own word said again elsewhere in the sentence is still the card's word — a token with
    the `(lemma, reading)` of one inside the span is never an unknown beside it, as the analyzer never
    counts its target's own key (2026-09-27): 撒け、撒け、撒くんだ！ on a 撒く card (the span is the
    first 撒く WRITTEN) had two unknowns, and an i+1 card dropped to "multi".

    `units(token)`, when given, is what one token counts as for learning — the list's own rule: a compound too rare
    for the list is its parts when all of them are free (analyzer.LearningView). Each is judged by `unknown`.
    `skip(text, tokens)`, when given, names the tokens that are no word to learn THERE — a one-kanji word standing as
    a piece of something else, 年 in 三年 (analyzer.unoffered) — never an unknown beside the card.
    `words` (Kyou-A), when given, a list: each unknown counted is appended to it as its lemma (the side-by-side weave's
    "this sentence is i+1 once those words are picked").
    """
    found = sentence_span(raw, word)
    if found is None:
        return None
    text, start, end = found
    tokens = list(tokenize(text))
    skipped = skip(text, tokens) if skip is not None else ()
    placed, at = [], 0
    for n, token in enumerate(tokens):
        surface = token[2]
        pos = text.find(surface, at) if surface else -1
        if pos < 0:
            continue
        at = pos + len(surface)
        if n in skipped:
            continue
        placed.append((token, pos < end and at > start))       # inside the card's own word?
    own = {(token[0], token[1]) for token, inside in placed if inside}
    if words is not None:
        found = [unit for token, inside in placed if not inside
                 for unit in (units(token) if units else (token,))
                 if (unit[0], unit[1]) not in own and unknown(unit)]
        words.extend(unit[0] for unit in found)
        return len(found)
    return sum(1 for token, inside in placed if not inside
               for unit in (units(token) if units else (token,))
               if (unit[0], unit[1]) not in own and unknown(unit))


# --- Check matches (Junban_Backlog_Spec §16): the same word, spelled another way ------------------ #
# A suggestion, never a match: the user ticks it or it moves nothing (§16.1 — the user reversed I6).
Suggestion = namedtuple("Suggestion", "key via evidence reading")
# A kanji: Unicode's Han ranges (app/unicode_ranges.py) — Extension B and on (𠮟, 𩸽) included.
_KANJI_RE = re.compile(f'[{HAN}]')


def suggest(word, raw_sentence, tokenize, rank_of, language):
    """The list word a card's word may be, when the exact keys (L1–L4) found none — or None.

    **L6, the sentence bridge.** The card's word is found in its own sentence (the `<b>` span, else
    its first occurrence) and tokenized there, exactly as the library was: the token that IS the
    card's word (its orthBase or surface equals it) gives its dictionary spelling and UniDic lemma,
    and either may be on the list — 見とれる -> 見惚れる, なり代わる -> 成り代わる. With no sentence to
    read it in, the word is tokenized alone, but only when it holds a kanji: a kana word alone is
    read wrong too often (まく -> 膜, §8 gotcha 2).

    **L7, affixes.** 同行する / 過熱する -> the noun on the list; きゅっと -> きゅっ (Yomitan cards;
    real と-adverbs — ずっと, やっと — are single tokens and match exactly first).

    Japanese only; nothing for a word the list already has. `tokenize(text)` yields the analyzer's
    `(lemma, reading, surface, orth)`. `reading` is the matched word's, in hiragana, for the user to
    check at a glance. Deliberately absent (§4.4, §16.1): reading-only matches, containment either
    way, a compound's parts (伊勢海老 is not 伊勢), and a word the dictionary keeps apart from the card's
    (`two_words`: 揚げる is no 上げる, 心する no 心 + する — the dictionary has answered that question).
    """
    if language != "ja" or not tokenize or not isinstance(word, str) or not word or not rank_of:
        return None
    if lookup(word, rank_of, language):
        return None
    located = _in_sentence(raw_sentence, word, tokenize)
    token = located[3] if located else None
    if token is None and _KANJI_RE.search(word):
        alone = list(tokenize(word))
        if len(alone) == 1 and word in (alone[0][3], alone[0][2]):
            token = alone[0]
    if token is not None and not two_words(word, token[0]):
        for name in (token[3], token[0]):      # the dictionary spelling, then the lemma
            key = lookup(name, rank_of, language)
            if key and key != word:
                return Suggestion(key, "L6", "same word, other spelling", fold_kana(token[1] or ""))
    for ending, evidence in (("する", "+ する"), ("と", "+ と")):
        stem = word[:-len(ending)]
        if word.endswith(ending) and stem and not two_words(word, stem):
            key = lookup(stem, rank_of, language)
            if key:
                alone = list(tokenize(stem))
                reading = fold_kana(alone[0][1] or "") if len(alone) == 1 else ""
                return Suggestion(key, "L7", evidence, reading)
    return None


def _in_sentence(raw, word, tokenize):
    """`(text, start, end, token)` — the token of the card's sentence that IS the card's word (its
    orthBase or surface equals it), inside the `<b>` span when there is one, else anywhere: a
    sentence without bold may still say なり代わろう for なり代わる. None when no token is the word."""
    found = sentence_span(raw, word)
    if found is not None:
        text, start, end = found
    else:
        text = normalize_word(raw) if isinstance(raw, str) else ""
        start, end = 0, len(text)
    if not text or not tokenize:
        return None
    at = 0
    for candidate in tokenize(text):
        surface = candidate[2]
        pos = text.find(surface, at) if surface else -1
        if pos < 0:
            continue
        at = pos + len(surface)
        if pos < end and at > start and word in (candidate[3], surface):
            return text, pos, at, candidate
    return None


# Names what `card_word_in_sentence` finds, in the known words' per-term cache key (`analyzer.load_known_words`, G8):
# bump it with any change to what it places, or a kana card's known word read before is kept.
KANA_CARD_RULE = 1


def card_word_in_sentence(word, raw_sentence, tokenize):
    """The token a card written in kana alone IS in its own sentence, read as Generate reads that sentence — the one
    rule for a kana card's word (Kyou-KN, 2026-11-20): Junban's known test (`reposition.is_known_word`), the ✓
    chip's count (`services/card_chip`) and the known words every run reads (`analyzer.load_known_words`, KANA-KNOWN)
    all read it here. Alone, kana is the tagger's guess (まく is 膜); in 水をまく
    the card is 撒く, in 泥まみれ 泥塗れ. -> the analyzer's `(lemma, reading, surface, orth)`, or None: no tokenizer,
    a word not in kana alone or of one kana, no sentence that places it (`_word_in_sentence`), or a card the dictionary
    keeps apart from the sentence's word (`word_of_its_own`: ことに read 事 + に) — each then read as itself."""
    if (not tokenize or not isinstance(word, str) or len(word) < 2 or not _KANA_ONLY_RE.match(word)
            or not isinstance(raw_sentence, str) or not raw_sentence):
        return None
    placed = _word_in_sentence(word, raw_sentence, tokenize)
    if placed is None or word_of_its_own(word, *placed):
        return None
    return placed[1]


def card_written_in_sentence(word, raw_sentence, tokenize):
    """The token a card NOT in kana alone IS in its own sentence, read as Generate and Connect read that sentence —
    Junban's known test (`reposition.is_known_word`; KNOWN-AGREE, 2026-12-03): alone, the tagger reads 王 as the noun,
    in 王さんは… Connect counts the surname (オウ); alone 容子 is the name ヨウコ, in 地獄の容子 様子. Only a token that is the
    card's word by its forms (lemma, dictionary spelling or surface; `_word_in_sentence`'s placement) — never the one
    token that only holds it (王 in 海賊王: the part Connect credited, read alone), nor one the dictionary keeps apart
    from the card (`word_of_its_own`, as for a kana card: 生き in 生きて is 生きる). -> the analyzer's `(lemma, reading,
    surface, orth)`, or None (no tokenizer, a kana word — `card_word_in_sentence`'s —, no sentence placing it)."""
    if (not tokenize or not isinstance(word, str) or not word or _KANA_ONLY_RE.match(word)
            or not isinstance(raw_sentence, str) or not raw_sentence):
        return None
    placed = _word_in_sentence(word, raw_sentence, tokenize)
    if placed is None:
        return None
    token = placed[1]
    wanted = fold_kana(word)
    forms = (token[0], token[3] if len(token) > 3 else token[2], token[2])
    if wanted not in {fold_kana(form or "") for form in forms} or word_of_its_own(word, *placed):
        return None
    return token


def _word_in_sentence(word, sentence, tokenize):
    """Where a card's kana `word` sits in its `sentence` field, read as Generate reads that sentence ->
    `(the tokens in its span, the token that is the card's word)`, or None when the sentence doesn't place it.

    A token is the word by its forms — its lemma, dictionary spelling, surface or reading, kana as kana (撒い of まいた:
    撒く, マク), as K56 finds a word (`connect.find_by_forms`). With a bold mark that holds the word: the token in its
    span that is the word, else the ONE token holding the word as written there (泥まみれ for a まみれ marked inside it;
    a card of several words — ちょうどいい, という — is no one token: not placed, the card read as itself). With
    none, or a mark on another word (<b>庭</b>にまく): the token of the sentence that is the word (まくらを庭にまく: 撒く,
    never the 枕 the letters start) — two different words that each could be, never guessed between — else the one
    token holding the word as written (泥まみれ; several: not placed). One read of the sentence."""
    bold = _BOLD_RE.search(sentence)
    marked = bool(bold and normalize_word(bold.group(1)))
    found = sentence_span(sentence, word) if marked else None
    text = found[0] if found else normalize_word(sentence)
    if not text:
        return None
    placed, at = [], 0
    for token in tokenize(text):
        surface = token[2]
        pos = text.find(surface, at) if surface else -1
        if pos < 0:
            continue
        at = pos + len(surface)
        placed.append((token, pos, at))
    wanted = fold_kana(word)

    def is_the_word(token):
        orth = token[3] if len(token) > 3 else token[2]
        return wanted in {fold_kana(name or "") for name in (token[0], orth, token[2], token[1])}

    def holding(start, end):
        return [token for token, pos, after in placed if pos < end and after > start]
    if found:
        _text, start, end = found
        inside = holding(start, end)
        named = next((token for token in inside if is_the_word(token)), None)
        if named is not None:
            return inside, named
        written = text.find(word, start, end)
        if written >= 0:
            inside = holding(written, written + len(word))
            return (inside, inside[0]) if len(inside) == 1 else None
    named = [token for token, _pos, _after in placed if is_the_word(token)]
    if len({(token[0], token[1]) for token in named}) > 1:
        return None
    if named:
        return [named[0]], named[0]
    written = text.find(word)
    inside = holding(written, written + len(word)) if written >= 0 else []
    return (inside, inside[0]) if len(inside) == 1 else None


def sentence_excerpt(raw, word, width=48, tokenize=None):
    """The card's sentence as one line, its word in 【】 — what the user reads to judge a suggestion:
    the `<b>` span or the word as written, else (with `tokenize`) the word as conjugated there. Cut to
    about `width` characters around the word; "" when there is no sentence to show."""
    found = sentence_span(raw, word)
    if found is None and tokenize:
        located = _in_sentence(raw, word, tokenize)
        found = located[:3] if located else None
    if found is None:
        text = normalize_word(raw) if isinstance(raw, str) else ""
        return text if len(text) <= width else text[:width - 1] + "…"
    text, start, end = found
    marked = text[:start] + "【" + text[start:end] + "】" + text[end:]
    if len(marked) <= width:
        return marked
    left = max(0, start - (width - (end - start) - 2) // 2)
    piece = marked[left:left + width - 2]
    return ("…" if left else "") + piece + ("…" if left + width - 2 < len(marked) else "")


# --- a word written with its tail (Patterns_Quality_Spec §7) ------------------------------------ #
# A card writes some words with what follows them attached — 同行する, 斬新な, 一気に — where the list
# has 同行, 斬新, 一気. Read on its own such a word is two tokens, and the second is the tail. Known by
# its LEMMA, because the analyzer's tokens carry no part of speech: 為る is する, だ the copula's な / に,
# に the particle — the same three tails パターン's lookup drops (`modules/junban/patterns.py`).
ATTACHED_TAILS = frozenset(("為る", "だ", "に"))


def is_attached_tail(lemma):
    """True when a token with this lemma, second in a word read on its own, is written ONTO the word
    rather than being a word of its own: する (為る), the copula's な / に (だ), the particle に."""
    return lemma in ATTACHED_TAILS


# A card's word ending: the tails above, and the と Yomitan and anki_miner mine an adverb WITH —
# バシッと, ひょいと are the word + と to UniDic (a real と-adverb, ずっと or ちゃんと, is one token and never
# meets this). ONE ending, never two: 楽しみにする and クビにする stay phrases, their meaning moves.
# Junban places such a card as the word, and the report labels the word (Anki_Match_Consistency_Scope.md).
CARD_ENDINGS = ATTACHED_TAILS | {"と"}
# A Chinese card's word ending: 的 after a word does な's job (漂亮的 'pretty'), 地 does に's (认真地 'seriously'). ONE
# ending, as for Japanese; a word that ends in either character is one token to the tokenizer (目的, 土地) and keeps it.
ZH_CARD_ENDINGS = frozenset(("的", "地"))
# And an aspect marker after ONE verb — 吃了, 去过, 看着: the verb's paradigm, no word of its own (as 取り消した is 取り消す).
# Told by jieba's tag, handed in (`verb`, analyzer.chinese_verb: this file stays pure); a word CC-CEDICT lists whole (为了,
# 不过, 接着, 睡着) is one token to the tokenizer and never meets this.
ZH_ASPECTS = frozenset(("了", "过", "着"))

# A word's paradigm, which no dictionary lists as words of their own (JMdict's headword is the dictionary
# form): the past た (だ, たら), the polite ます, the negatives ない / ず (ぬ, ん) / まい, the desire たい,
# the te-, ba- and tari-forms, and the aspect contractions UniDic files as auxiliaries (ちゃう, てる, とく).
# By their UniDic lemmas, because the analyzer's tokens carry no part of speech (as ATTACHED_TAILS). Voice
# and derivation make words JMdict does list, so they are no inflection here: 待たせる, 知らせる (せる). (優しさ's さ
# is the adjective's own grammar — `affixes_off` below.)
INFLECTIONS = frozenset(("た", "ます", "ない", "ず", "まい", "たい", "て", "ば", "たり", "ちゃう", "てる", "とく"))


def _inflected(tokens):
    """Is this ONE word in a conjugated form (its surface is not its dictionary form: 取り消し, 読ん, 美しかっ)
    followed only by its paradigm (`INFLECTIONS`: 取り消した, 行きません, 飲んじゃう)? A word written in kana
    alone never is: its dictionary form would be the tagger's guess (かった: 買う, 勝つ or 刈る), as a bare
    kana card's word would (まく -> 膜)."""
    if len(tokens) < 2 or not tokens[0][2] or tokens[0][2] == tokens[0][3] or _KANA_ONLY_RE.match(tokens[0][2]):
        return False
    return all(token[0] in INFLECTIONS for token in tokens[1:])


def _suru_inflected(tokens):
    """Is this ONE word + する, the する in a form of its own paradigm (`INFLECTIONS`)? 勉強した, 勉強しません,
    勉強してる are 勉強する in the past, the polite negative, the progressive — する conjugates, the word before
    it does not, so the card is still the word + one ending. Two endings stay a phrase (楽しみにした, クビにした:
    に then する), and voice is no inflection (勉強させる)."""
    return len(tokens) >= 3 and tokens[1][0] == "為る" and all(token[0] in INFLECTIONS for token in tokens[2:])


# The copula's own forms after its word: its paradigm (`INFLECTIONS`), and what grammars give as the copula's negative
# and written forms — the ない after で / じゃ (UniDic's adjective 無い), the は of では, the ある of である / ではありません.
COPULA_FORMS = INFLECTIONS | {"無い", "は", "有る"}

# A word's own grammar, which the tokenizer keeps apart and the list counts toward the word — never a word to learn on
# its own: the polite お / ご before it, a plural or collective suffix after it (俺たち, お前ら, 私ども), and the さ / み
# that makes a noun of an adjective or a な-word (優しさ, 静かさ). A card written so is its word, in 順, the "In Anki"
# mark, パターン and 例文 alike. By UniDic lemma and reading, as the analyzer's tokens carry no part of speech: 方 is left
# out (UniDic reads the plural がた of 先生方 as 方, as it reads the 方 of 見方), and 御 only as お / ご (御心's ミ is kept).
POLITE_PREFIXES = frozenset((("御", "オ"), ("御", "ゴ")))
PLURALS = frozenset((("達", "タチ"), ("等", "ラ"), ("共", "ドモ")))
NOMINALIZERS = frozenset((("さ", "サ"), ("味", "ミ")))    # the み of 新鮮み is 味 ミ to UniDic
# How a kana card writes that grammar (and the inflected する / copula a card may end in: べんきょうした, しずかだった) —
# what the report's mark lets through to be read by the tokenizer; change it with the sets above.
AFFIX_SPELLINGS = (("お", "ご"), ("たち", "ら", "ども", "た", "て", "ない", "ます", "ません", "てる"))


def affixes_off(tokens, kana=False):
    """`tokens` — any tuples that start (lemma, reading, …): the analyzer's or パターン's — with the word's own grammar
    taken off (above): a polite prefix first; then a plural last, or a さ / み last when exactly one word stands before
    it and the card is not written in kana alone (`kana`: its stem would be the tagger's guess — やさしさ could be 優しさ
    or 易しさ). At least one token always stays; nothing else changes."""
    tokens = list(tokens or ())
    if len(tokens) >= 2 and tuple(tokens[0][:2]) in POLITE_PREFIXES:
        tokens = tokens[1:]
    if len(tokens) >= 2 and tuple(tokens[-1][:2]) in PLURALS:
        tokens = tokens[:-1]
    elif len(tokens) == 2 and not kana and tuple(tokens[-1][:2]) in NOMINALIZERS:
        tokens = tokens[:1]
    return tokens


def _in_kana(tokens):
    """Is a card's word, read alone into `tokens`, written in kana alone (`affixes_off`'s `kana`)?"""
    return bool(tokens) and all(isinstance(t[2], str) and _KANA_ONLY_RE.match(t[2]) for t in tokens)


def _grammar_off(tokens):
    """Does the word's own grammar come off a card read alone into `tokens` (`affixes_off`: お部屋, 俺たち, 優しさ)?"""
    tokens = list(tokens or ())
    return len(affixes_off(tokens, kana=_in_kana(tokens))) < len(tokens)


def _nominalized(tokens, token):
    """Did a さ / み come off after `token`, the word `one_word` found in `tokens`?"""
    return len(tokens) >= 2 and token is tokens[-2] and tuple(tokens[-1][:2]) in NOMINALIZERS


def _copula_inflected(tokens):
    """Is this ONE word + the copula (だ, or the polite です) in any of its forms? 静かだった, 静かでした, 静かじゃない
    and 静かではない are 静か, 学生だった is 学生 — the word before the copula does not conjugate, so the card is still
    the word + one ending, as 勉強した is 勉強 (`_suru_inflected`). A particle before the copula keeps a phrase
    (気のせいだった), and UniDic reads 只者ではない's で as a particle, so it stays one too."""
    return (len(tokens) >= 2 and tokens[1][0] in ("だ", "です")
            and all(token[0] in COPULA_FORMS for token in tokens[2:]))


def one_word(tokens, language="ja", verb=None):
    """The token a card's word IS, read alone: its only token; the first of two when the second is an
    ending written onto it (`CARD_ENDINGS`: 努力する -> 努力, バシッと -> バシッ); the first of any number when
    it is a conjugated word and the rest its inflection (`_inflected`: 取り消した -> 取り消す, a card is its
    dictionary form), or when the ending is a conjugated する (`_suru_inflected`: 勉強した -> 勉強) or copula
    (`_copula_inflected`: 静かだった -> 静か) — else None, a phrase or a compound being no one word. The word's own
    grammar comes off first (`affixes_off`: お部屋 -> 部屋, 俺たち -> 俺, 優しさ -> 優しい). `tokens` are the analyzer's
    `(lemma, reading, surface, orth)`. Chinese ("zh"): its only token, or the first of two when the second is 的
    or 地 (`ZH_CARD_ENDINGS`: 认真地 -> 认真, 漂亮的 -> 漂亮), or 了 / 过 / 着 after a verb (`ZH_ASPECTS`, with `verb`:
    吃了 -> 吃)."""
    if language == "zh":
        tokens = list(tokens or ())
        if len(tokens) == 2 and (tokens[1][0] in ZH_CARD_ENDINGS
                                 or (tokens[1][0] in ZH_ASPECTS and verb is not None and verb(tokens[0][0]))):
            tokens = tokens[:1]
        return tokens[0] if len(tokens) == 1 else None
    tokens = list(tokens or ())
    tokens = affixes_off(tokens, kana=_in_kana(tokens))
    if (len(tokens) == 2 and tokens[1][0] in CARD_ENDINGS) or _inflected(tokens) or _suru_inflected(tokens):
        tokens = tokens[:1]
    if _copula_inflected(tokens):
        tokens = tokens[:1]
    return tokens[0] if len(tokens) == 1 else None


def whole_word_alone(word, tokens):
    """Is a card's word, read alone, ONE word of the dictionary — `tokens` (the analyzer's, of `word` alone) a single
    token that is the whole word, which holds a kanji and more than one character? 逃げだす is then 逃げ出す (UniDic's
    own lemma). A kana word alone is read wrong too often (まく -> 膜); a one-character word alone is a stem or a
    piece as often as a word (見 is 見る's), and a one-character card is never another row's; 1人 is not 人. The one
    test for Junban's placement (`card_key`) and the report's "In Anki" label alike."""
    return (len(tokens) == 1 and len(word) > 1 and tokens[0][2] == word and bool(_KANJI_RE.search(word)))


# A sound word ending in っ said with と — バシッと, ドキッと, コトッと — is ONE token to the tokenizer: the sound
# word's own lemma and reading, written with its と (analyzer.join_affixes). A card mined with that と is still the
# sound word + the ending と, as when the tokenizer cut the と off, so a list that only writes バシッ places a
# バシッと card there with no question, as it does ひょいと. Told by the token alone: written with っと while its
# reading, the sound word's, does not end in ット — ずっと, ちょっと and はっと are と-adverbs of their own (ズット).
def ending_apart(tokens):
    """A card's word read alone (the analyzer's `(lemma, reading, surface, orth)`), with a sound word said with と
    — its only token — read as the sound word + と again (above); any other tokens as they are."""
    tokens = list(tokens or ())
    if len(tokens) == 1:
        lemma, reading, surface, orth = tokens[0][:4]
        if (isinstance(orth, str) and orth.endswith(("っと", "ッと")) and isinstance(surface, str)
                and surface.endswith("と") and reading and not reading.endswith("ット")):
            return [(lemma, reading, surface[:-1], orth[:-1]), ("と", "ト", "と", "と")]
    return tokens


# --- one word or two: the dictionary decides ---------------------------------------------------- #
# A card holds a dictionary word — anki_miner and Yomitan mine JMdict's headwords — and the tokenizer reads it as
# UniDic's: 揚げる 'deep-fry' as 上げる, 心する 'take heed' as 心 + する, ことに 'especially' (殊に) as 事 + に, and a list
# whose 集う row was written 集い in the library holds 集い 'a gathering' among that verb's spellings. Where JMdict gives
# the card's word an entry of its own, apart from the word it is read as, the card is a word of its own (the user,
# 2026-09-30: "I would let the dictionary decide"): never that word's row, known status, パターン or 例文. Where JMdict
# files it in that word's entry (逃げだす in 逃げ出す's), it is that word, as before. app/jmdict_data.py holds the
# entries: every kanji spelling, and the readings a card written in kana alone can end in.
_dictionary = []                # [(kanji spellings, {kana reading: entries})] once read; [None] when it can't be
_DICTIONARY_LOCK = threading.Lock()     # one reading at a time, whichever thread asks (Junban's preview has its own)


class _KanjiEntries:
    """JMdict's kanji spellings, each with the entries it is a form of (their app/jmdict_data.py ids), kept as the
    sorted hashes of their text beside those ids: a few MB for 233,000 spellings, where a dict of strings takes tens.
    The hashes are this process's own (made as the table is read), so nothing is stored but the spellings. Spellings
    are compared in NFKC, as a card's word is read (`card_word`): JMdict's ２０世紀 is a 20世紀 card's."""
    __slots__ = ("_keys", "_ids")

    def __init__(self, text):
        keys, ids = array("q"), array("l")
        nfkc = unicodedata.normalize
        for number, line in enumerate(text.split("\n")):
            for spelling in line.split("\t"):
                if spelling:
                    keys.append(hash(nfkc("NFKC", spelling)))
                    ids.append(number)
        order = sorted(range(len(keys)), key=keys.__getitem__)
        self._keys = array("q", (keys[at] for at in order))
        self._ids = array("l", (ids[at] for at in order))

    def get(self, spelling):
        keys, key = self._keys, hash(unicodedata.normalize("NFKC", spelling))
        at, found = bisect_left(keys, key), set()
        while at < len(keys) and keys[at] == key:
            found.add(self._ids[at])
            at += 1
        return frozenset(found)


def _dictionary_entries():
    """(kanji spellings, {reading: (entry id, …)}) from app/jmdict_data.py, read once — or None when it can't be
    read (or holds nothing): then no card is set apart, and every card matches as it did before."""
    with _DICTIONARY_LOCK:
        if not _dictionary:
            try:
                from app import jmdict_data
                kanji = _KanjiEntries(jmdict_data.kanji_forms())
                readings = {}
                for line in jmdict_data.readings().split("\n"):
                    reading, _, ids = line.partition("\t")
                    if reading and ids:
                        readings[reading] = tuple(int(number) for number in ids.split(","))
                _dictionary.append((kanji, readings) if len(kanji._keys) else None)
            except Exception:
                _dictionary.append(None)
        return _dictionary[0]


def two_words(word, lexeme):
    """Are a card's word and `lexeme` — the word the tokenizer or the list reads it as (UniDic's lemma, a row's Word)
    — two words of the dictionary? True when JMdict has an entry for each and none holds both: 揚げる and 上げる, 心する
    and 心, 集い and 集う, 堪らない and 堪る, ことに (the reading of 殊に) and 事. The card's word is looked up by its
    kanji spelling, or — written in kana alone — among the readings a kana card can end in; `lexeme` by a kanji
    spelling only: a kana word matches too many by its sound alone (UniDic's すっ of すっと is no 素っ 'very'), so it
    is never set apart. A じる verb and its ずる form are one verb, conjugated two ways: UniDic files 信じる under
    信ずる, and JMdict gives each form an entry of its own with the same meanings. False — one word, as before — when
    either has no entry (努力する, バシッと's ばし), when one entry holds both (逃げだす, 逃げ出す), or when the
    dictionary can't be read."""
    if not isinstance(word, str) or not isinstance(lexeme, str) or not word or word == lexeme:
        return False
    if not _KANJI_RE.search(lexeme):
        return False
    if word[:-2] == lexeme[:-2] and {word[-2:], lexeme[-2:]} == {"じる", "ずる"}:
        return False
    entries = _dictionary_entries()
    if entries is None:
        return False
    kanji, readings = entries
    if _KANJI_RE.search(word):
        own = kanji.get(word)
    elif _KANA_ONLY_RE.match(word):
        own = readings.get(fold_kana(word), ())
    else:
        return False
    other = kanji.get(lexeme) if own else frozenset()
    return bool(other) and other.isdisjoint(own)


def word_of_its_own(word, tokens, token):
    """Is a card's word a dictionary word of its own, apart from `token` — the word it is read as alone (`tokens`, the
    analyzer's `(lemma, reading, …)` of the card read alone; `token`, the one `one_word` found or its only token)?
    `two_words` of the card's word and the token's lemma — but never when the word's own grammar came off it
    (`affixes_off`): お部屋, 俺たち and 優しさ are 部屋, 俺 and 優しい, whatever entries JMdict gives them (the user,
    2026-09-29: known through each other)."""
    if token is None or _grammar_off(tokens):
        return False
    return two_words(word, token[0])


def another_word(word, key, rank_of, words=None, orths=None):
    """Does a card's word reach the list row `key` only as a spelling of another dictionary word — the row's own
    word (its Word) and the card's two words (`two_words`), and the card not written as the row itself is (its Word
    or Orth: a row carrying the card's own spelling is its row)? 生き in 生きる's Forms, 集い in 集う's. `words` and
    `orths` are each row's Word and Orth by rank (`Index`; Backfill's words are `(Word, Reading)` pairs); without
    them — a hand-made index, the library map — the key itself is the row's word."""
    rank = (rank_of or {}).get(key)
    own = []
    if isinstance(rank, int) and not isinstance(rank, bool):
        for table in (words, orths):
            if table and 0 <= rank < len(table):
                row = table[rank]
                own.append(row[0] if isinstance(row, (tuple, list)) else row)
    own = [name for name in own if name] or [key]
    return word not in own and two_words(word, own[0])


# A card written in hiragana alone reaches a list row by its letters (L1–L4). When that row's own word is those letters
# in katakana — the lemma UniDic gives a person's name (ヒカリ, read from ひかりさん) or a loanword (ダイブ 'dive') —
# while the card, read alone, is ONE word spelled with a kanji (ひかり is 光 'light', だいぶ 大分 'considerably'), the
# card is that word, not the row's (the user, 2026-09-30: a hiragana ひかり card is the word 光): it lands on that
# word's own row when the list has one, else on none, and the report marks the row it lands on. A card written in
# katakana (ヒカリ) is written the way the name is, and still reaches it.
_HIRAGANA_ONLY_RE = re.compile("^[ぁ-ゖゝゞー]+$")


def _katakana(text):
    """Hiragana to katakana, everything else as it is — `fold_kana` the other way."""
    return "".join(chr(ord(ch) + 0x60) if "ぁ" <= ch <= "ゖ" else ch for ch in text)


def not_the_name(word, key, rank_of, words, tokenize):
    """For a hiragana card whose letters reach the row `key`: None when the card is that row's word; else — the row is
    a name or a loanword the card is not (above) — the key of the word the card IS, when the list has a row of its
    own for it, or "". `words` is each row's own word by rank (`Index.words`, or Backfill's `(Word, Reading)` pairs);
    `tokenize` reads the card alone, asked only when that row's word is the card's letters in katakana. The one test
    for Junban's placement (`card_key`) and the report's "In Anki" label."""
    if not words or not tokenize or not isinstance(word, str) or not _HIRAGANA_ONLY_RE.match(word):
        return None
    rank = (rank_of or {}).get(key)
    if rank is None or not 0 <= rank < len(words):
        return None
    row = words[rank]
    if (row[0] if isinstance(row, (tuple, list)) else row) != _katakana(word):
        return None
    tokens = list(tokenize(word))
    if len(tokens) != 1 or not _KANJI_RE.search(str(tokens[0][0] or "")):
        return None
    other = lookup(tokens[0][0], rank_of, "ja")
    return other if other and rank_of[other] != rank else ""


def connect_row(row, key, via, word, rank_of, answers=None, words=None):
    """Alpha 4 M3: where a card Connect made goes — `row`, the list's word Connect's record says it was made for
    (`connect.library.made_notes_of`), when that row is on the list: never over a card whose own word IS another
    row's word (`words`, each row's own word by rank: one you corrected to a listed word), your "yes" (`via` "yes"),
    or your "no" to that row (`answers`).
    Any other reading of the card gives way (round 2 R2-4: ひとり may be one of 一人's spellings — Connect mined it
    for ヒトリ). ヒトリ's card, mined as ひとり, is ヒトリ's. -> (key, via), via "connect" when the record placed it. One
    rule for Junban's placement and the report's "In Anki" label."""
    rank_of = rank_of or {}
    if row is None or row not in rank_of or via == "yes":
        return key, via
    at = rank_of.get(word)
    if words and at is not None and at != rank_of[row] and 0 <= at < len(words):
        own = words[at]
        if (own[0] if isinstance(own, (tuple, list)) else own) == word:
            return key, via
    said = (answers or {}).get(word)
    if isinstance(said, dict) and said.get("answer") == "no" and said.get("target") == row:
        return key, via
    return row, "connect"


def card_key(word, rank_of, language=None, answers=None, tokenize=None, words=None, orths=None, phrases=False,
             verb=None):
    """Where a card's word lands on the list with no question asked: `(key, via)`, or `("", "")`.

    L1–L4 (`lookup`; via "exact") — but a hiragana card that is a common word never takes a name's or a loanword's
    row by its letters (`not_the_name`, with `words`: ひかり is 光, not ヒカリ); else the user's "yes" to "Same word
    as one on your list?" (`answers`, `junban_pairs.json`; via "yes"); else the word such a hiragana card IS, on a row
    of its own (via "L6"); else — Japanese, with a tokenizer — the word read alone as ONE word with an ending on it
    or in an inflected form (`one_word`; via "L7"): 努力する -> 努力, バシッと -> バシッ (`ending_apart`), 取り消した
    -> 取り消す. A kana word is otherwise looked up by the letters it is written in, never by the lemma the tagger
    guesses for it (まく -> 膜), and nothing is taken against the user's "no" to that very pair. A word with a kanji
    read alone as ONE word is placed too (via "L6": 逃げだす -> 逃げ出す); a kana word read alone, or one only its
    sentence reads as a list word, is `suggest`'s L6 — a question. With `phrases` (Settings' "Idioms and set phrases
    on your list"), a card read alone as several words that are no one word is looked up by those words' lemmas
    joined — a set phrase's row is its lemmas joined, so 興味をもつ lands on the row 興味を持つ however either is
    spelled (via "phrase"). Shared by Junban's placement and the report's label.

    The dictionary decides whether the card is that word at all (`two_words`): a Japanese card whose word JMdict
    gives an entry of its own, apart from the row's word (`another_word`, with `words` and `orths`: 生き in 生きる's
    Forms) or from the word it is read as (`word_of_its_own`: 心する is no 心 + する, 揚げる no 上げる), lands on no row
    of that word — unless a row carries the card's own spelling, or the user said "yes".

    Chinese, with a tokenizer (the analyzer's Chinese one, in the list's script): after the exact keys and the
    user's "yes", the card read alone as ONE word, a 的 or 地 written on it taken off (`one_word`: 认真地 -> 认真) — or
    a 了 / 过 / 着 after a verb, with `verb` (analyzer.chinese_verb: 吃了 -> 吃) — or a doubled form at its word
    (开开心心 -> 开心) — via "L7", never against the user's "no"."""
    key = lookup(word, rank_of, language)
    if key and language == "ja" and another_word(word, key, rank_of, words, orths):
        key = ""                # its spelling is another dictionary word's there: not that row
    instead = not_the_name(word, key, rank_of, words, tokenize) if key and language == "ja" else None
    if key and instead is None:
        return key, "exact"
    answer = (answers or {}).get(word) or {}
    if answer.get("answer") == "yes" and answer.get("target") in (rank_of or {}):
        return answer["target"], "yes"
    if instead is not None:
        refused = answer.get("answer") == "no" and answer.get("target") == instead
        return (instead, "L6") if instead and not refused else ("", "")
    if language == "zh" and tokenize and isinstance(word, str) and word and rank_of:
        token = one_word(tokenize(word), "zh", verb)
        key = lookup(token[0], rank_of, language) if token else ""
        if key and not (answer.get("answer") == "no" and answer.get("target") == key):
            return key, "L7"
        return "", ""
    if language != "ja" or not tokenize or not isinstance(word, str) or not word or not rank_of:
        return "", ""
    tokens = ending_apart(tokenize(word))
    token = one_word(tokens) if len(tokens) >= 2 else None
    # A word with a kanji, read alone as ONE word, is that word (`whole_word_alone`): 逃げだす is 逃げ出す, the row the
    # report's "In Anki" label marks for it. A kana word read alone stays `suggest`'s question (まく -> 膜), as does a
    # word only its sentence shows as a list word.
    alone = token is None and whole_word_alone(word, tokens)
    if alone:
        token = tokens[0]
    if token is None or word_of_its_own(word, tokens, token):
        if token is None and phrases and len(tokens) >= 2:
            key = lookup("".join(t[0] for t in tokens), rank_of, language)
            if key and not (answer.get("answer") == "no" and answer.get("target") == key):
                return key, "phrase"
        return "", ""
    if _KANA_ONLY_RE.match(word):
        names = (token[2],)
    elif _inflected(affixes_off(tokens)) or _nominalized(tokens, token):
        names = (token[3], token[0])   # the stem 考え of 考えた is the verb's, never the noun 考え; 優し of 優しさ 優しい's
    else:
        names = (token[3], token[0], token[2])
    sensed = not _grammar_off(tokens)   # お部屋, 俺たち, 優しさ: their word, whatever the dictionary lists
    for name in names:
        key = lookup(name, rank_of, language)
        if (key and not (answer.get("answer") == "no" and answer.get("target") == key)
                and not (sensed and another_word(word, key, rank_of, words, orths))):
            return key, "L6" if alone else "L7"
    return "", ""


# --- phrases (L9, Junban_Backlog_Spec §11.1 item 2) --------------------------------------------- #
# Half of a real backlog is phrases and compounds — 気がつく, 俺たち, 騎士団. anki_miner and the
# analyzer produce the SAME tokens; anki_miner then glues them into one card word when the result is
# a headword in the user's dictionary, and Surasura counts the parts. So a phrase card is looked up
# as the run of words it is made of, in the library's own cached tokens: measured on the real
# library, 207 of 221 phrase cards occur that way, and one pass over 1,987 files took 3.6 s — fine
# in the background, too slow to repeat, hence the cache below.
def phrase_lemmas(words, tokenize):
    """`{word: (lemma, ...)}` for the card words `tokenize` splits into two or more words.

    `tokenize(text)` yields the analyzer's `(lemma, reading, surface, orth)` tuples — the same
    tokenizer a run uses, so a phrase's lemmas are the ones the library's tokens carry.
    """
    out = {}
    for word in words:
        if not isinstance(word, str) or not word:
            continue
        lemmas = tuple(token[0] for token in tokenize(word))
        if len(lemmas) >= 2:
            out[word] = lemmas
    return out


def find_phrases(phrases, files, file_tokens, progress=None):
    """`{word: (file, score, total)}` for the phrases met in the library — the journey's own key,
    from one pass over `files` (`[(path, weight)]` in study order) with every phrase checked at once.

    `file_tokens(path)` returns a file's cached sentences `[(text, [[lemma, lemma reading, surface, ...], ...])]`,
    as the token store keeps them. `file` is 1-based like the progressive list's `Sequence`; `score` adds the
    file's weight per occurrence, as the analyzer's does. A phrase never met is simply absent. A run whose words
    stand on both sides of a mark the tokenizer dropped (気が、付いた — its surfaces are no one run of the sentence)
    is no use of the phrase.
    """
    by_first = {}
    for word, lemmas in phrases.items():
        by_first.setdefault(lemmas[0], []).append((word, lemmas))
    found = {}
    total_files = len(files)
    for number, (path, weight) in enumerate(files, 1):
        for text, tokens in file_tokens(path):
            lemmas = [token[0] for token in tokens]
            for start, lemma in enumerate(lemmas):
                for word, sequence in by_first.get(lemma, ()):
                    if tuple(lemmas[start:start + len(sequence)]) == sequence and "".join(
                            token[2] for token in tokens[start:start + len(sequence)]) in text:
                        entry = found.setdefault(word, [number, 0, 0])
                        entry[1] += weight
                        entry[2] += 1
        if progress and (number % 100 == 0 or number == total_files):
            progress(number, total_files)
    return {word: tuple(entry) for word, entry in found.items()}


def _fingerprint(path):
    try:
        stat = os.stat(path)
    except OSError:
        return None
    return [stat.st_mtime, stat.st_size]


def phrase_places(words, language, cache_path, library_path, progress=None):
    """`{word: (file, score, total)}` for the multi-token card `words` the library holds — L9.

    Cached in `cache_path` against the library map's fingerprint: every Generate rewrites that map,
    and the files, their order and their weights can only change through one. So a preview pays for
    the pass once per Generate, and only when a phrase it has not seen turns up. Japanese only (the
    tokenizer is fugashi's, imported here and nowhere at import time — spec I4); `{}` for Chinese,
    for no map, and whenever the store or the tokenizer cannot be had — a phrase card then simply
    stays where it is.
    """
    if language != "ja":
        return {}
    library = _fingerprint(library_path)
    if library is None:
        return {}
    wanted = sorted({word for word in words if isinstance(word, str) and word})
    cache = {}
    try:
        with open(cache_path, encoding="utf-8") as handle:
            cache = json.load(handle)
    except (OSError, ValueError):
        cache = {}
    if not isinstance(cache, dict) or cache.get("library") != library:
        cache = {"library": library, "checked": [], "places": {}}
    checked = set(cache.get("checked") or [])
    places = cache.get("places") or {}
    fresh = [word for word in wanted if word not in checked]
    if fresh:
        try:
            from app import analyzer, token_index
            analyzer.SANITIZE_JA = True
            tokenizer = analyzer.JapaneseTokenizer()
            phrases = phrase_lemmas(fresh, tokenizer.tokenize)
            if phrases:
                files = [(path, weight) for path, _label, weight, _type
                         in analyzer.resolve_found_files(language, verbose=False)]
                store = token_index.open_store(language)
                try:
                    for word, numbers in find_phrases(phrases, files, store.file_tokens,
                                                      progress=progress).items():
                        places[word] = list(numbers)
                finally:
                    store.close()
        except Exception:
            return {word: tuple(places[word]) for word in wanted if word in places}
        checked.update(fresh)
        cache = {"library": library, "checked": sorted(checked), "places": places}
        tmp = cache_path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as handle:
                json.dump(cache, handle, ensure_ascii=False)
            os.replace(tmp, cache_path)
        except OSError:
            pass
    return {word: tuple(places[word]) for word in wanted if word in places}


# --- reading the word off a note ---------------------------------------------------------------- #
def resolve_word_field(model_name, field_names, overrides):
    """Which field of `model_name` holds the target word. `field_names` is in Anki's own field order.

    1. an explicit override for this note type, if it names a field the type actually has;
    2. otherwise **field 0**.

    Field 0 is an **anki_miner** invariant, not an Anki one — its preflight refuses any other layout
    because Anki dedups on field 0 — so it is the right default and the wrong assumption. Verified on
    the live collection: `Lapis` and `Kiku` put `Expression` at 0 and `Senren` puts `word` at 0, but
    `Migaku Japanese` has `Sentence` at 0 while its word lives in `Target Word`. Ordering a backlog
    by whole sentences would match nothing and look like the feature is broken.

    A stale or misspelled override falls back to field 0 rather than resolving to a field that does
    not exist. That is not silent: the panel shows the resolved field per note type before any write,
    so an override that is being ignored reads as the wrong field name on screen.
    """
    names = [name for name in (field_names or []) if isinstance(name, str)]
    if not names:
        return ""

    wanted = (overrides or {}).get(model_name)
    if isinstance(wanted, str) and wanted.strip():
        wanted = wanted.strip()
        if wanted in names:
            return wanted
        # Anki's own field lookup is case-insensitive in practice, and a user typing an override by
        # hand should not lose to "expression" vs "Expression".
        lowered = wanted.lower()
        for name in names:
            if name.lower() == lowered:
                return name

    return names[0]


def target_word(note, overrides, language=None):
    """The target word of one `notesInfo` note (`card_word` in the note's `language`), or `""` when
    there isn't one.

    `""` is an ordinary answer, not a failure: an image-only field, an empty note, a note type with
    no fields at all. The planner treats such a card as unmatched and leaves its position alone,
    which is exactly right — better a card that does not move than a card moved by a guess.

    Everything is read with `.get()`: `cardsInfo`/`notesInfo` payloads are version-dependent, and a
    missing key here must not become a traceback in front of a collection write.
    """
    if not isinstance(note, dict):
        return ""

    fields = note.get("fields")
    if not isinstance(fields, dict) or not fields:
        return ""

    # Anki's field ORDER is the `order` value, not the dict's insertion order — JSON round-trips have
    # no obligation to preserve it, and "field 0" is meaningless if we trust the wrong one. An entry
    # missing its order sorts last rather than pretending to be field 0.
    def _order(name):
        value = fields.get(name)
        if isinstance(value, dict) and isinstance(value.get("order"), int):
            return value["order"]
        return len(fields)

    names = sorted(fields.keys(), key=lambda name: (_order(name), name))
    chosen = resolve_word_field(note.get("modelName", ""), names, overrides)
    if not chosen:
        return ""

    value = fields.get(chosen)
    if isinstance(value, dict):
        value = value.get("value")
    return card_word(value, language)
