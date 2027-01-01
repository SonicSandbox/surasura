"""The rules a Generate and the fast re-plan share (E1.1 02 §2, RUNBOOK E1.3.1): one implementation, two callers.

`app/analyzer.py` calls them with its own tables, `app/plan_engine.py` with the plan file's: the spelling a row shows
(`display_orth`), the spellings it was met in (`display_forms`), the progressive pass (`progressive_pass`) and the run
signature's digest (`signature_digest`). Pure: the standard library and the app's own data tables only — no pandas,
no tokenizer, no settings — so the engine can import it in any process (E1.3.5's guard).
"""
import base64
import bisect
import hashlib
import json
import os
import re
import sys
import unicodedata
import zlib
from array import array
from itertools import accumulate, chain
from operator import itemgetter

from app.unicode_ranges import HAN, KANA_LETTERS

# --------------------------------------------------------------------------------------------------------------- #
# Orth and Forms
# --------------------------------------------------------------------------------------------------------------- #

# A sound word's kana ending in っ / ッ (ドキッ, ぐっ): a word join_affixes joins to a と after it.
_SOKUON_ADVERB = re.compile(f"^[{KANA_LETTERS}ー]+[っッ]$")

# JMdict's readings that end in と (app/jmdict_data.py's READINGS: どきっと, ぐっと, はっと), read once — which sound words a
# dictionary writes with their と. Empty when the table can't be read: then every row shows its commonest spelling.
_TO_READINGS = []


def _jmdict_to_readings():
    if not _TO_READINGS:
        try:
            from app import jmdict_data
            readings = (line.partition("\t")[0] for line in jmdict_data.readings().split("\n"))
            _TO_READINGS.append(frozenset(reading for reading in readings if reading.endswith("と")))
        except Exception:
            _TO_READINGS.append(frozenset())
    return _TO_READINGS[0]


def _hiragana(text):
    """Katakana to hiragana, everything else as it is (anki_match.fold_kana): ドキッと -> どきっと."""
    return "".join(chr(ord(ch) - 0x60) if "ァ" <= ch <= "ヶ" else ch for ch in text)


def _said_with_to(orths):
    """{spelling: count} of a sound word said with と (ドキッと) on a row that holds it bare too (ドキッ — one row:
    join_affixes' sound word + と), when JMdict lists the word with its と (どきっと); {} for every other row — a word
    whose kana ends in と is no sound word (弟 beside おとうと keeps its commonest spelling)."""
    with_to = [orth for orth in orths if orth and orth.endswith("と") and _SOKUON_ADVERB.match(orth[:-1])]
    if not with_to:
        return {}
    bare = {_hiragana(orth) for orth in orths}
    listed = _jmdict_to_readings()
    return {orth: orths[orth] for orth in with_to if _hiragana(orth[:-1]) in bare and _hiragana(orth) in listed}


# The verbs said both ways, 〜じる and 〜ずる (信じる / 信ずる): UniDic files both under the ずる form and gives 信じて, 信じた
# and 信じない that form too, whatever the text writes. The kanji (+ ん) before the ending of every verb JMdict spells
# both ways (app/jmdict_data.py; tests/test_shown_as_written.py holds the table to it). Left out: 混じる, which is まじる,
# another word.
_JIRU = tuple("乗任便信免准判動参吟命嘆困報変奉存封崩嵩弁弾応念怨感投招按損散断昂映案歎殉減準演点焙煎献生禁肯興薫観詠談請論講転"
              "通銘長難順高") + ("先ん", "安ん", "甘ん", "疎ん", "肯ん", "諳ん", "軽ん", "重ん")

_PHRASE_PARTICLE = re.compile("[をにはが]")

# The reading people say, where UniDic gives a formal one: {(word, reading): (the spelling it is for, the reading shown)}.
# Only that spelling: a row spelled わたくし or あす reads as it is written.
_EVERYDAY = {("私", "ワタクシ"): ("私", "ワタシ"), ("明日", "アス"): ("明日", "アシタ")}


# A file's own furigana for the formal reading: 明日(あす), 私《わたくし》, or a fansub's ruby event of that kana alone.
_FORMAL = {"私": re.compile(r"私[(（《]わたくし[)）》]|[,}]わたくし\s*$", re.M),
           "明日": re.compile(r"明日[(（《]あす[)）》]|[,}]あす\s*$", re.M)}


def formal_words(content):
    """Which of 私 / 明日 a subtitle's own furigana reads わたくし / あす, as a frozenset: they keep that reading there."""
    return frozenset(word for word, written in _FORMAL.items() if written.search(content))


def is_jiru(lemma):
    """Is this word (never a set phrase: 肝に銘ずる, 措置を講ずる are named by the phrase data) a じる verb?"""
    return bool(lemma) and lemma.endswith("ずる") and lemma[:-2].endswith(_JIRU) and not _PHRASE_PARTICLE.search(lemma)


def written_orth(lemma, orth, surface):
    """One use's dictionary form as its text writes it: 信じた is 信じる, 信ずれば and 信ぜよ 信ずる. `orth` (the tagger's) for
    every other word."""
    if is_jiru(lemma) and orth and orth.endswith("ずる") and (surface or "").startswith(orth[:-2] + "じ"):
        return orth[:-2] + "じる"
    return orth


def library_orth(lemma, forms):
    """The spelling to show for a word with no counts of its own (a known word, a mark), from the `forms` the library
    meets it in (`token_index.Store.forms`): a じる verb is 信じる unless every form is a ずる one (信ずれば, 信ぜよ); any other
    word is `lemma` as it is."""
    if not is_jiru(lemma) or forms and not any("じ" in form[1:] for form in forms):
        return lemma
    return lemma[:-2] + "じる"


def _jiru_orth(lemma, orths, surfaces):
    """The spelling of a じる verb's row: the stem written most (信 / しん), then じる where the text writes it with じ more
    often than with ず or ぜ (信ずる, 信ずれば, 信ぜよ), else ずる. The files' order never decides: a tie goes to the lemma's
    own stem, then to the text."""
    stems = {}
    for orth, n in orths.items():
        if orth and orth.endswith(("じる", "ずる")):
            stems[orth[:-2]] = stems.get(orth[:-2], 0) + n
    if not stems:
        return None
    stem = max(stems, key=lambda s: (stems[s], s == lemma[:-2], s))
    ji = sum(n for s, n in surfaces.items() if s.startswith(stem + "じ"))
    zu = sum(n for s, n in surfaces.items() if s.startswith((stem + "ず", stem + "ぜ")))
    return stem + ("じる" if ji > zu else "ずる")


def word_reading(word, reading, orth):
    """The reading to show beside a word's spelling `orth` (never a set phrase's: `display_reading`): シンジル for a じる
    verb shown with じる, the everyday ワタシ / アシタ for 私 / 明日 (`_EVERYDAY`), else `reading`. Display only."""
    if orth and orth.endswith("じる") and reading and reading.endswith("ズル") and is_jiru(word):
        return reading[:-2] + "ジル"
    spelling, shown = _EVERYDAY.get((word, reading), (None, None))
    return shown if spelling is not None and orth == spelling else reading


def accent_key(word, reading, kana):
    """The (word, reading) whose accent goes over the reading shown (`kana`, a row's `Kana`): an everyday reading is its
    own kana word (明日 shown あした takes あした's, never あす's); every other row its key (信じる is said as 信ずる is)."""
    return (_hiragana(kana), kana) if kana and _EVERYDAY.get((word, reading), ("", ""))[1] == kana else (word, reading)


def display_orth(lemma, orths, surfaces=None):
    """The spelling to SHOW for a word: the commonest orthBase seen for it, else the lemma.

    UniDic's lemma is a lexeme id, not a name. It deliberately merges every spelling of a word into
    one headword — which is exactly what you want for counting (いう + 言う + 言える are one verb,
    4,067 occurrences, not three words) and exactly what you do NOT want on a card, because the
    headword is frequently a form nobody writes: 有る for ある, 呉れる for くれる, and — because
    UniDic gives proper nouns a katakana lemma — スドウ for 須藤 and トットリ for 鳥取.

    Measured on the live library: 23.7% of listed words that appear in the user's own content were
    being named with a spelling that content never uses. So `Word` stays the identity and this is
    the label. Ties fall back to the lemma rather than picking arbitrarily.

    A sound word said with と and without is one row; it shows its と form whenever JMdict lists the word with its と —
    ドキッと, ぐっと, はっと, as dictionaries and the cards made from the list write it — even where the library says it
    bare more often (the user, 2026-10-01: "I want them on my cards with the と").

    `surfaces` ({as the text writes it: count}): a じる verb is shown as the text writes it, 信じる where UniDic has
    信ずる (`_jiru_orth`). Without them the tagger's own spelling: what words are matched by (the library map, a word
    list), never moved by what is shown.
    """
    if not orths:
        return lemma
    if surfaces and is_jiru(lemma):
        shown = _jiru_orth(lemma, orths, surfaces)
        if shown:
            return shown
    best, best_n = None, 0
    for orth, n in (_said_with_to(orths) or orths).items():
        if orth and (n > best_n):
            best, best_n = orth, n
    return best or lemma

# A spelling's pieces for `display_reading`: kanji runs and kana runs (the long-vowel mark with them).
_SPELLING_PIECE = re.compile(f"([{HAN}]+)|([{KANA_LETTERS}ー]+)")


def _pieces(spelling):
    """[(True, a kanji run) or (False, its kana in katakana)] for `spelling`, or None when it holds anything else (a
    letter, a digit, a mark, a counter ヶ / ヵ or an iteration mark ゝ ヽ: kana letters that read as no kana of their
    own)."""
    if any(ch in _NOT_READ_AS_WRITTEN for ch in spelling):
        return None
    pieces, at = [], 0
    for m in _SPELLING_PIECE.finditer(spelling):
        if m.start() != at:
            return None
        pieces.append((True, m.group(1)) if m.group(1) else (False, _katakana(m.group(2))))
        at = m.end()
    return pieces if at == len(spelling) and pieces else None


_NOT_READ_AS_WRITTEN = frozenset("ヶヵゝゞヽヾ")


def _katakana(text):
    return "".join(chr(ord(ch) + 0x60) if "ぁ" <= ch <= "ゖ" else ch for ch in text)


def _pattern(pieces, lazy):
    """A regex for a reading of `pieces`: each kana run as it is, each kanji run any reading (one group each)."""
    return re.compile("".join(("(.+?)" if lazy else "(.+)") if kanji else re.escape(text) for kanji, text in pieces))


def _unvoiced(kana):
    return unicodedata.normalize("NFD", kana).replace("゙", "").replace("゚", "")


def display_reading(orth, display, reading):
    """The reading to SHOW beside a set phrase's spelling (`Orth`, the library's commonest): the reading of that
    spelling — its kana as it writes them, its kanji as the dictionary's spelling (`display`, the phrase's own) reads
    them in `reading` (the row's: the dictionary's reading of `display`). いい感じ beside よい感じ's ヨイカンジ shows
    イイカンジ; ほうがいい beside ホウガヨイ shows ホウガイイ. The row's reading as it is wherever the spelling already
    reads so (気に入る キニイル, 何もない, いつの間に), where its kanji aren't the dictionary spelling's (no reading to
    take from it — 仲よい ナカイイ), where a kanji stands after other kana than in the dictionary's spelling (its
    reading there may be the neighbour's: 声 is ゴエ only inside デカ声, so でかい声 keeps デカゴエ), where the two
    spellings can't be lined up with the reading one way only, and where the two readings differ only in voicing (ト /
    ド: a spelling that dropped a voiced sound keeps the dictionary's). Display only, never the row's identity (Word,
    Reading). Strings only, no tagger and no window: Connect's card reading is to call it too, with the line's own
    spelling (3.0.1)."""
    if not orth or not reading or orth == display:
        return reading
    pieces = _pieces(orth)
    if pieces is None or _pattern(pieces, False).fullmatch(reading):
        return reading
    read_as, after = {}, {}             # a kanji run's reading in `display`, and the kana it stands after there
    if any(is_kanji for is_kanji, _text in pieces):
        own = _pieces(display or "")
        if own is None:
            return reading
        lazy, greedy = _pattern(own, True).fullmatch(reading), _pattern(own, False).fullmatch(reading)
        if lazy is None or lazy.groups() != greedy.groups():
            return reading
        for text, kana in zip((text for is_kanji, text in own if is_kanji), lazy.groups()):
            if read_as.setdefault(text, kana) != kana:
                return reading
        before = ""
        for is_kanji, text in own:
            if is_kanji and after.setdefault(text, before) != before:
                return reading
            before = "" if is_kanji else text[-1]
    shown, before = [], ""
    for is_kanji, text in pieces:
        if is_kanji:
            if text not in read_as or after[text] != before:
                return reading
            shown.append(read_as[text])
        else:
            shown.append(text)
        before = "" if is_kanji else text[-1]
    shown = "".join(shown)
    return reading if _unvoiced(shown) == _unvoiced(reading) else shown


def kana_as_written(spelling):
    """A word's spelling in kana alone, in katakana, read as it is written (それじゃあ ソレジャア, どおり ドオリ, もん モン),
    or None where it holds a kanji or a kana that reads as no kana of its own (an iteration mark: こゝろ, いすゞ; a
    counter ヶ; a letter). A word's own reading as its spelling says it: Connect's card front (`pick.front_reading`)
    and the CLI's `kana` (`verbs.shown_kana`) — never a phrase's, which `display_reading` reads against its row."""
    pieces = _pieces(spelling or "")
    if pieces is None or any(is_kanji for is_kanji, _text in pieces):
        return None
    return "".join(text for _is_kanji, text in pieces)


# How many inflected forms the `Forms` column keeps per row. The report's Search tab matches them
# as plain substrings, so a handful of the commonest is all it needs — the long tail is noise.
FORMS_LIMIT = 8

def display_forms(lemma, orths, surfaces):
    """The other spellings a word was actually met in, commonest first, joined with `|`.

    Feeds the report's Search tab: typing 食べた finds the 食べる card only because 食べた really
    occurred in the user's content, never because of a guessed de-inflection. The lemma and the
    displayed orth are left out — they are already searchable as `Word` and `Orth`. NOT named
    "Context ...": both report templates collect example sentences with startsWith('Context ').
    """
    if not surfaces:
        return ""
    shown = {lemma, display_orth(lemma, orths, surfaces)}
    forms = [s for s, _ in sorted(surfaces.items(), key=lambda kv: -kv[1]) if s and s not in shown]
    return "|".join(forms[:FORMS_LIMIT])


# --------------------------------------------------------------------------------------------------------------- #
# The run signature's digest
# --------------------------------------------------------------------------------------------------------------- #

# One encoder for every signature: sorted keys, the text as written, anything else by its str().
SIGNATURE_ENCODER = json.JSONEncoder(sort_keys=True, ensure_ascii=False, default=str)


def signature_digest(parts, order_free=False, chunked=True):
    """sha256 of the signature's parts (`run_signature_parts`) as sorted-key JSON, or None for none. `chunked`: encoded
    piece by piece into the hash (`_signature_text`) — the same text `json.dumps` writes, so the same digest, but no
    single call holds the interpreter: the journey check runs this on a worker, and one `json.dumps` of a 20,000-file
    list held the dashboard's thread 42 ms. The analyzer's own run has no other thread to wait: one call, `json.dumps`' C
    encoder (`chunked=False`).

    `order_free` (the plan file's, E1.1 01 §1): the files sorted by path, each without its label and weight — which
    tier a file is in and where, the one thing a re-plan changes; which files, their contents and everything else stay
    in it."""
    if parts is None:
        return None
    try:
        if order_free:
            parts = dict(parts, files=sorted(([fp, sig, st] for fp, sig, _l, _w, st in parts["files"]),
                                             key=lambda f: f[0]))
        if not chunked:
            return hashlib.sha256(SIGNATURE_ENCODER.encode(parts).encode("utf-8")).hexdigest()
        digest = hashlib.sha256()
        for chunk in _signature_text(parts):
            digest.update(chunk.encode("utf-8"))
        return digest.hexdigest()
    except Exception as e:
        print(f"Warning: could not compute run signature: {e}")
        return None


def _signature_text(parts):
    """`SIGNATURE_ENCODER`'s text of `parts` (a dict keyed by str), in pieces: a list's items 256 at a time through the
    C encoder (well under 1 ms a call, where `iterencode`'s Python took ~150 ms for 20,000 files)."""
    encode = SIGNATURE_ENCODER.encode
    before = "{"
    for name in sorted(parts):
        yield before + encode(name) + ": "
        before, value = ", ", parts[name]
        if isinstance(value, list) and value:
            for at in range(0, len(value), 256):
                yield ("[" if at == 0 else ", ") + encode(value[at:at + 256])[1:-1]
            yield "]"
        else:
            yield encode(value)
    yield "}" if parts else "{}"


def part_digests(parts):
    """{part: sha256} of the run signature's parts in their order-free form (`signature_digest`'s): what the plan file
    keeps so a re-plan can name which part of the library moved since (02 §1: known words, the word lists, files).
    `files` is digested whole here; `file_digest` gives each file's own."""
    parts = dict(parts, files=sorted(([fp, sig, st] for fp, sig, _l, _w, st in parts["files"]), key=lambda f: f[0]))
    return {name: hashlib.sha256(SIGNATURE_ENCODER.encode(value).encode("utf-8")).hexdigest()
            for name, value in parts.items()}


def file_digest(entry):
    """A file's own digest from its run-signature entry `[path, (mtime, size), label, weight, type]`: its path, its
    stat and its type — never its tier or place, which a move changes."""
    fp, sig, _l, _w, st = entry
    return hashlib.sha256(SIGNATURE_ENCODER.encode([fp, sig, st]).encode("utf-8")).hexdigest()[:16]


# --------------------------------------------------------------------------------------------------------------- #
# The progressive pass
# --------------------------------------------------------------------------------------------------------------- #

def progressive_pass(files, known, lemmas, lemma_of, keep, rank):
    """The progressive list, file by file in the order given: the words met there not yet known, learned in the file
    where they are met, most useful first, until the file is read. `analyzer.main()` runs
    it over its caches, the re-plan over the plan file's per-file records (E1.1 01 §7).

    `files`: per file, in the order, `(total, baseline, tokens, siblings, credits, phrases)` —
      total      the file's tokens (Total Count); baseline the ones known before any file (the known words, the
                 ignored ones, a one-character word the list never offers, a word's uses as a piece of another);
      tokens     `(keys, counts, bounds)`, three parallel sequences: every other word met here, in the file's order —
                 its count after its pieces, and the uses a set phrase took of it (a word met here only inside its
                 phrase is no new word);
      siblings   `[(lemma, count), …]`: words met here that only their lemma makes known (the plan's: words not on
                 the list whose lemma is a list word's; the analyzer hands every word in `tokens` instead);
      credits    `[(key, n), …]`: list words met here inside a rarer compound (ignored and never-offered left out) —
                 a row here, but learning one makes none of this file's tokens known;
      phrases    `[(key, n), …]`: set phrases on a row met here — likewise.
    `known` / `lemmas`: the session's known keys and lemmas; updated in place as each file's words are learned.
    `lemma_of(key)`, `keep(key)` (a listed word), `rank(key)` (the sort key, highest first: Score, Occurrences).

    Yields per file `(rows, Baseline %, Total Count)`, rows `[(key, Occurrences (File), Known Count, Current %, New %),
    …]`."""
    for total, baseline, tokens, siblings, credits, phrases in files:
        current = baseline
        unknown, credited = {}, {}
        for key, count, bound in zip(*tokens):
            if key in known or lemma_of(key) in lemmas:
                current += count
            elif bound < count:
                unknown[key] = unknown.get(key, 0) + count
        for lemma, count in siblings:
            if lemma in lemmas:
                current += count
        for key, count in credits:
            if not (key in known or lemma_of(key) in lemmas):
                credited[key] = credited.get(key, 0) + count
                unknown[key] = unknown.get(key, 0) + count
        for key, count in phrases:
            if key not in known:
                credited[key] = credited.get(key, 0) + count
                unknown[key] = unknown.get(key, 0) + count

        listed = [key for key in unknown if keep(key)]
        listed.sort(key=rank, reverse=True)             # stable: equal ranks keep the order met
        rows = []
        for key in listed:
            start_pct = (current / total * 100) if total > 0 else 0
            count = unknown[key]
            current += count - credited.get(key, 0)
            end_pct = (current / total * 100) if total > 0 else 0
            rows.append((key, count, current, round(start_pct, 2), round(end_pct, 2)))
        for row in rows:
            known.add(row[0])
            lemmas.add(lemma_of(row[0]))
        yield rows, round((baseline / total * 100) if total > 0 else 0, 2), total


# --------------------------------------------------------------------------------------------------------------- #
# The sentence table (the sentence choice): one switch for the whole build
# --------------------------------------------------------------------------------------------------------------- #
# 0 off: Generate writes no table, every reader takes today's path, every file in results/ the same bytes as before.
# 1 release 1: Generate writes the table beside today's tables; the card, Swap and Bad card ask the score.
# 2 release 2: Generate writes the table alone; the list, the journey and the word card read it too.
# Code asks `SENTENCE_TABLE >= 1` or `>= 2`, nothing finer. A flip is one commit: this number and the analyzer's
# ENGINE_REVISION together (without the bump an unchanged library would reuse its old run and never get a table).
# A child process (a Generate is one) takes it from SURASURA_SENTENCE_TABLE=0|1|2, read here once, at import: the
# test harness's way to run a level; any other value is the tree's.
# 2 since 3.0.19 (E-JOURNEY's flip, 0 → 2 directly: level 1 never ships).
SENTENCE_TABLE_LEVELS = (0, 1, 2)
SENTENCE_TABLE = 2


def sentence_table_level(environ=None, default=SENTENCE_TABLE):
    """The switch's level for a process: SURASURA_SENTENCE_TABLE when it names a level, else `default` (the tree's)."""
    raw = (os.environ if environ is None else environ).get("SURASURA_SENTENCE_TABLE", "").strip()
    return int(raw) if raw in {str(level) for level in SENTENCE_TABLE_LEVELS} else default


SENTENCE_TABLE = sentence_table_level()


# --------------------------------------------------------------------------------------------------------------- #
# Example sentences (F7, RP-11; Sonic 2026-11-06: "build it with the new version only. 60 is fine.")
# --------------------------------------------------------------------------------------------------------------- #
# A word's candidate sentences never depend on the order: the walk keeps, per list row, its first sentence in every
# file that holds it (Context 1 wherever the file goes, and — NEAR_FILES of them after its first meeting — the
# sentences right after that meeting, whatever the order), an order-free shortlist of POOL sentences (the whole library's counts, then a hash of the text — `order_free_key`; at most PER_FILE from one
# file, so a very common word's shortlist is spread across the library), an audio shortlist of AUDIO_POOL and up to
# FINISHED_POOL sentences from Finished content (newest finished first among equally easy ones). Which three of them
# a row shows is the order's: `ContextPicker`, down the list, against the words learned above it — the analyzer's
# selection pass and the plan engine's re-pick call this one implementation.
POOL = 60
AUDIO_POOL = 24
FINISHED_POOL = 15
PER_FILE = 2
NEAR_FILES = 10                 # the pick also weighs a row's first sentence in each of the next 10 files holding it
NOT_FINISHED = 1 << 30          # a sentence's finish rank when it isn't from Finished content (0 = finished last)
# *Sentences per word* (`logic.context.max_contexts`) 0 is All (J-SET, Sonic's "up to all you have"): a row shows every
# sentence the list keeps for it — its first, the shortlist, Finished, the nearest files' — never none.
ALL_CONTEXTS = 0


def context_limit(max_contexts):
    """The most sentences a row is given for *Sentences per word* `max_contexts`: the number itself, or under All
    (`ALL_CONTEXTS`, or a hand-edited number below it) every candidate the list keeps (`ContextPicker.pick` stops at
    its pool's end)."""
    return max_contexts if max_contexts > ALL_CONTEXTS else 1 + POOL + FINISHED_POOL + NEAR_FILES + 1


def context_columns(max_contexts, counts):
    """How many Context / Src column pairs a list has: `max_contexts`, or under All as many as the row given the most
    sentences has (`counts`: each row's number of sentences)."""
    return max_contexts if max_contexts > ALL_CONTEXTS else max(counts, default=0)


def order_free_key(short, long, cost, unknowns, text, where, text_hash=None):
    """How a shortlist ranks a candidate, the same in any order of the library: too short, too long, the co-words
    rarer than the word by the whole library's counts (`cost`), every unknown co-word (`unknowns`), then a hash of
    the text (`text_hash`, `text_hash_of`; worked out when not given) — never the text itself first (a text order
    picked "..."-led lines: Haya-D, 2026-11-06) — and the text and its file's path (`where`) last, so no two
    candidates tie."""
    return (short, long, cost, unknowns, text_hash_of(text) if text_hash is None else text_hash, text, where)


def text_hash_of(text):
    """The hash `order_free_key` ranks a text by (CRC-32 of its UTF-8: the same in every process and run)."""
    return zlib.crc32(text.encode("utf-8"))


def keep_best(pool, ctx, size, key_at, src_at, per_file=PER_FILE, text_at=None):
    """Offer `ctx` to `pool` (kept sorted by `ctx[key_at]`): the best `size` candidates with at most `per_file` from
    one source (`ctx[src_at]`), each key once. The result is the same set whatever order the candidates come in (the
    best `per_file` of each file, then the best `size` of those), which is what makes the shortlist order-free.
    `text_at` (a pool with no cap a file): each text once, its best copy (a line said in every episode — a show's
    song — would fill the pool with one sentence); the same in any order too (a text's best copy only gets better)."""
    key = ctx[key_at]
    if len(pool) >= size and key >= pool[-1][key_at]:
        return
    if text_at is not None:
        text = ctx[text_at]
        for i, c in enumerate(pool):
            if c[text_at] == text:
                if c[key_at] <= key:
                    return                          # a copy as good or better, kept already
                del pool[i]
                break
    src = ctx[src_at]
    same = [i for i, c in enumerate(pool) if c[src_at] == src]
    for i in same:
        if pool[i][key_at] == key:
            return                                  # this very sentence, kept already
    if len(same) >= per_file:
        worst = same[-1]                            # the pool is sorted: the file's last is its worst
        if key >= pool[worst][key_at]:
            return
        del pool[worst]
    at = bisect.bisect_left([c[key_at] for c in pool], key)
    pool.insert(at, ctx)
    del pool[size:]


def offer_spread(spread, best, ctx, size, key_at, src_at, text_at, per_file=PER_FILE):
    """Offer `ctx` to a shortlist kept in two parts (`shortlist` joins them): `spread`, the best `size` with at most
    `per_file` from one file, and `best`, the best `size` texts from any (each text once). Both are the same sets in
    any order."""
    keep_best(spread, ctx, size, key_at, src_at, per_file)
    keep_best(best, ctx, size, key_at, src_at, size, text_at)


FOLD = 64                       # offers a shortlist takes in at once (`offer_spread_later`)


def offer_spread_later(spread, best, offers, ctx, size, key_at, src_at, text_at, per_file=PER_FILE):
    """`offer_spread`, put off: `ctx` waits in `offers` (unless neither full part could take it now) and every FOLD
    of them are taken in at once (`fold_spread`) — one sort for many offers, where `keep_best` searched its pool for
    each. The caller folds what is left before it reads the parts."""
    if len(spread) >= size and len(best) >= size:
        key = ctx[key_at]
        if key >= spread[-1][key_at] and key >= best[-1][key_at]:
            return                                  # worse than both parts' worst: neither would ever take it
    offers.append(ctx)
    if len(offers) >= FOLD:
        fold_spread(spread, best, offers, size, key_at, src_at, text_at, per_file)


def fold_spread(spread, best, offers, size, key_at, src_at, text_at, per_file=PER_FILE):
    """Take `offers` (in the order they were offered) into both parts at once: the parts `offer_spread` would keep
    after offering each of them in turn — each the same set in any order (`keep_best`), and among candidates with the
    same key the one offered first (the sort is stable, a part's own before the new ones). A key names its file
    (`order_free_key`'s `where`, one source a path), so two candidates of one key are the same line again in the same
    file. (Not so only for a legacy manifest naming one file twice in two spellings — a file it counts twice already:
    `keep_best` kept both copies there, the fold keeps one.) `offers` is emptied."""
    if not offers:
        return
    by_key = itemgetter(key_at)
    merged = spread + offers
    merged.sort(key=by_key)
    out, per, last = [], {}, None
    for c in merged:
        key = c[key_at]
        if key == last:
            continue                                # this very sentence again: the first offered is kept
        last = key
        src = c[src_at]
        n = per.get(src, 0)
        if n < per_file:
            per[src] = n + 1
            out.append(c)
            if len(out) == size:
                break
    spread[:] = out
    merged = best + offers
    merged.sort(key=by_key)
    out, texts = [], set()
    for c in merged:                                # each text once, its best copy (the first: sorted by key)
        text = c[text_at]
        if text not in texts:
            texts.add(text)
            out.append(c)
            if len(out) == size:
                break
    best[:] = out
    offers.clear()


def shortlist(spread, best, size, key_at, text_at):
    """The shortlist from its two parts (`offer_spread`): every spread candidate first, then the best of the rest —
    the best `size` texts of all, each text once (its first copy here), a file's candidates past its `per_file` best
    taken only when the spread can't fill the shortlist (a word met in a few files keeps every good sentence it has;
    a common one's come from many files)."""
    out, texts = [], set()
    for c in list(spread) + list(best):
        if c[text_at] not in texts:
            texts.add(c[text_at])
            out.append(c)
            if len(out) == size:
                break
    return out


# Known-when formulas: a co-word stops being an unknown once ANY of its clauses has every one of its rows learned
# above the word (a clause: a tuple of list rows). TRUE (known from the start): one empty clause; FALSE: none.
TRUE = ((),)
FALSE = ()


def clauses_or(*parts):
    """The clauses of either formula, each kept once and none that holds another (it adds nothing)."""
    found = sorted({tuple(sorted(set(c))) for part in parts for c in part}, key=len)
    out = []
    for c in found:
        s = set(c)
        if not any(s.issuperset(o) for o in out):
            out.append(c)
    return tuple(out)


def clauses_and(*parts):
    """The clauses of both formulas (every pair of clauses joined)."""
    out = TRUE
    for part in parts:
        if not part:
            return FALSE
        out = clauses_or([a + b for a in out for b in part])
    return out


# A sentence as the pick reads it: [text, shown (None: the text), too short, too long, source, co-words, set-phrase
# rows, its number in its file, the hash of its text (what two sentences are told apart by), its length]. A row's
# first sentence in each file is kept without its text (`Firsts`: text and shown None) — the plan holds every file's,
# most of a large library's sentences — and only the few a pick shows are read (the caller's token store).
TEXT, SHOWN, SHORT, LONG, SRC, COWORDS, CROWD, NUMBER, HASH, CHARS = range(10)
_FIRSTS_INTS = ("src", "number", "chars", "cow_at", "cow", "crowd_at", "crowd")


def pack_firsts(rows):
    """The per-file first sentences as the plan file keeps them: one dict of base64 columns (fast to read whole: the
    plan's largest table). `rows`: [(source, number, too short, too long, co-words, set-phrase rows, hash, length)]."""
    cols = {"src": array("i", [row[0] for row in rows]), "number": array("i", [row[1] for row in rows]),
            "chars": array("i", [row[7] for row in rows]),
            "cow_at": array("i", [0, *accumulate(len(row[4]) for row in rows)]),
            "cow": array("i", list(chain.from_iterable(row[4] for row in rows))),
            "crowd_at": array("i", [0, *accumulate(len(row[5]) for row in rows)]),
            "crowd": array("i", list(chain.from_iterable(row[5] for row in rows)))}
    flags = array("b", [row[2] | (row[3] << 1) for row in rows])
    hashes = array("I", [row[6] for row in rows])
    out = {"n": len(rows), "order": sys.byteorder}
    for name, arr in list(cols.items()) + [("flags", flags), ("hash", hashes)]:
        out[name] = base64.b64encode(arr.tobytes()).decode("ascii")
    return out


class Firsts:
    """The per-file first sentences read back (`pack_firsts`): `firsts[j]` a sentence row with no text. ValueError
    when the columns don't fit together."""

    def __init__(self, packed, deep=True):
        if not isinstance(packed, dict) or packed.get("order") != sys.byteorder or type(packed.get("n")) is not int:
            raise ValueError("the first sentences are damaged")
        n = packed["n"]
        cols = {}
        for name, code in [(name, "i") for name in _FIRSTS_INTS] + [("flags", "b"), ("hash", "I")]:
            arr = array(code)
            try:
                arr.frombytes(base64.b64decode(packed[name], validate=True))
            except (KeyError, TypeError, ValueError):
                raise ValueError("the first sentences are damaged") from None
            cols[name] = arr
        for name in ("src", "number", "chars", "flags", "hash"):
            if len(cols[name]) != n:
                raise ValueError("the first sentences are damaged")
        for at, flat in (("cow_at", "cow"), ("crowd_at", "crowd")):
            offsets = cols[at]
            if len(offsets) != n + 1 or (n and (offsets[0] != 0 or offsets[-1] != len(cols[flat]))) or (deep and any(
                    a > b for a, b in zip(offsets, offsets[1:]))):
                raise ValueError("the first sentences are damaged")
        self.n, self.cols = n, cols

    def __len__(self):
        return self.n

    def __getitem__(self, j):
        c = self.cols
        flags = c["flags"][j]
        return (None, None, flags & 1, (flags >> 1) & 1, c["src"][j], tuple(c["cow"][c["cow_at"][j]:c["cow_at"][j + 1]]),
                tuple(c["crowd"][c["crowd_at"][j]:c["crowd_at"][j + 1]]), c["number"][j], c["hash"][j], c["chars"][j])


class SentenceView:
    """The pick's sentences: a table of them with their text, then (ids from `len(table)` on) the `Firsts`."""

    def __init__(self, table, firsts=None):
        self.table, self.firsts, self.n = table, firsts, len(table)
        self._cache = {}

    def __len__(self):
        return self.n + (len(self.firsts) if self.firsts is not None else 0)

    def __getitem__(self, s):
        if s < self.n:
            return self.table[s]
        found = self._cache.get(s)
        if found is None:
            found = self._cache[s] = self.firsts[s - self.n]
        return found


class ContextPicker:
    """The example sentences of each list row, down the list (one rule, the analyzer's and the plan engine's).

    `sentences`: rows (`TEXT` … `CHARS`, above), indexable — the text (stripped; None for one kept without it; its
    hash is what two sentences are told apart by), what Context shows (None: the text), the lengths (0 / 1), the caller's source id, the sentence's unknown
    co-words (ids into `cowords`) and the set phrases in it that are list rows (row ids). `cowords`: [(its own row or
    -1, its clauses)]. `place(src)`: (finish rank — 0 the last finished, `NOT_FINISHED` for counted content —, the
    file's place in the study order); `audio(src)`: 0 YouTube, 1 other audio, 2 text. `recency_files`: a co-word
    learned in the word's own file or up to this many files before it counts as recently learned (< 0: off).

    For each row, in list order: `pick(row, seq, first, pool, audio_pool)` -> the sentence ids chosen (None: *Only
    i+1* has no sentence for it, so it is skipped and never learned), then `learn(row, is_phrase, seq)` once it is."""

    def __init__(self, sentences, cowords, max_contexts, place, audio, only_i_plus_one=False, ensure_audio=False,
                 recency_files=1):
        self.sentences, self.max, self.place, self.audio = sentences, max_contexts, place, audio
        self.only, self.ensure, self.recency = bool(only_i_plus_one), bool(ensure_audio), recency_files
        self._own = [own for own, _clauses in cowords]
        self._known = [False] * len(cowords)
        self._left = []
        self._by_row = {}
        for c, (_own, clauses) in enumerate(cowords):
            self._left.append([len(clause) for clause in clauses])
            for i, clause in enumerate(clauses):
                for r in clause:
                    self._by_row.setdefault(r, []).append((c, i))
        self._learned = {}              # row -> the file it is learned in (its first file's place)
        self._phrases = set()           # the phrase rows learned

    def learn(self, row, is_phrase, seq):
        """`row` is learned (its sentences are chosen): a phrase row only takes the sentences it is in out of the
        crowd; a word's row makes known every co-word one of whose clauses it completes."""
        if is_phrase:
            self._phrases.add(row)
            return
        self._learned[row] = seq
        left, known = self._left, self._known
        for c, i in self._by_row.get(row, ()):
            left[c][i] -= 1
            if not left[c][i]:
                known[c] = True

    def _weigh(self, row, seq, s):
        """(unknown co-words, the crowd of new set phrases, the co-words learned recently) of sentence `s` for `row`
        here; the unknowns stop at 1 under *Only i+1*."""
        sentence = self.sentences[s]
        cowords, crowd = sentence[COWORDS], sentence[CROWD]
        unknown = recent = 0
        own, known, learned, window = self._own, self._known, self._learned, self.recency
        for c in cowords:
            r = own[c]
            if r == row:
                continue                            # the word itself
            if not known[c]:
                unknown += 1
                if self.only:
                    break
            elif window >= 0 and r in learned and 0 <= seq - learned[r] <= window:
                recent += 1
        phrases = self._phrases
        n_crowd = sum(1 for r in set(crowd) if r != row and r not in phrases) if crowd else 0
        return unknown, n_crowd, recent

    def _key(self, s, unknown, crowd, recent, i):
        sentence = self.sentences[s]
        short, long, src = sentence[2], sentence[3], sentence[4]
        finished, seq = self.place(src)
        return (unknown, crowd, self.audio(src) if self.ensure else 0, short, long, finished, -recent, seq, i)

    def pick(self, row, seq, first, pool, audio_pool=()):
        """The sentences for `row` (first met in the file at `seq`), best first. `first`: its first sentence (Context
        1 outside *Only i+1*, whatever it holds; under it, one more candidate), or None; `pool`: its shortlist then its
        Finished sentences; `audio_pool`: its audio shortlist (with *Ensure an audio example*). Among sentences of equal
        ease (unknowns, a new set phrase, the audio rule, the lengths): Finished content first, the newest finished
        first, then the sentences that reinforce what was just learned, then the files nearest after the word's first
        meeting, then the shortlist's own order."""
        sentences = self.sentences
        seen, candidates = set(), []
        pinned = None
        if first is not None and sentences[first][TEXT] == "":
            first = None
        if first is not None and not self.only:
            pinned = first
            seen.add(sentences[first][HASH])
        elif first is not None and first not in pool:
            pool = [first] + list(pool)              # (`Only i+1`: a candidate like the rest, at the front)
        for i, s in enumerate(pool):
            sentence = sentences[s]
            if sentence[TEXT] == "" or sentence[HASH] in seen:
                continue
            seen.add(sentence[HASH])
            unknown, crowd, recent = self._weigh(row, seq, s)
            if self.only and unknown:
                continue
            candidates.append((self._key(s, unknown, crowd, recent, i), s))
        if self.only and not candidates:
            return None
        candidates.sort()
        chosen = [] if pinned is None else [pinned]
        for _key, s in candidates:
            if len(chosen) >= self.max:
                break
            chosen.append(s)
        if self.ensure and self.max >= 2 and chosen and not any(self.audio(sentences[s][4]) < 2 for s in chosen):
            # One example the learner can hear: the best audio candidate (re-weighed here, against the words learned
            # above) takes the last slot — the free one, else the last one filled — and never under Only i+1 unless
            # it is i+1 itself.
            texts = {sentences[s][HASH] for s in chosen}
            best = None
            for i, s in enumerate(audio_pool):
                sentence = sentences[s]
                short, long, src = sentence[SHORT], sentence[LONG], sentence[SRC]
                if sentence[TEXT] == "" or sentence[HASH] in texts:
                    continue
                unknown = self._weigh(row, seq, s)[0]
                if self.only and unknown:
                    continue
                key = (unknown, self.audio(src), short, long) + self.place(src) + (i,)
                if best is None or key < best[0]:
                    best = (key, s)
            if best is not None:
                if len(chosen) < self.max:
                    chosen.append(best[1])
                else:
                    chosen[-1] = best[1]
        return chosen

    def shown(self, s):
        """What Context shows for sentence `s` (None for one kept without its text: the caller reads it)."""
        text, display = self.sentences[s][TEXT], self.sentences[s][SHOWN]
        return text if display is None else display


# --------------------------------------------------------------------------------------------------------------- #
# Pins (E1.1 02 §7, 03 §8)
# --------------------------------------------------------------------------------------------------------------- #

def pin_groups(pins, place):
    """The pinned items ("Study its cards first"), in the order their cards go first: groups of item ids, the oldest
    pin first — one `pin` command stamps one time, so a title pinned at once is one group. `pins`: [(item_id,
    pinned_at)] (the store's `pinned()`); `place(item_id)`: the sort key listing a group's items (display only: a
    group's cards go in Junban's own order). The engine's `Result.pinned` and every Junban writer call this one rule."""
    groups = {}
    for item, at in pins:
        groups.setdefault(at, []).append(item)
    return [sorted(groups[at], key=place) for at in sorted(groups)]
