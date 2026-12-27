"""Surasura Corpus — up to 8 of the best sentences for EVERY word in the library, as a Yomitan
dictionary (docs/agent instructions/Sentence_Dictionary_Spec.md).

Its own run, launched by Settings → Data & System → Export Sentence Dictionary as a subprocess
(`app_entry.py sentence_corpus`). It needs no analysis: the token store already holds every library
file's sentences, tokenized, and keeps itself current — so this is one pass over that cache, and the
report, the CSVs and Generate are untouched (no ENGINE_REVISION bump).

Built for laptops (spec I7): only one file's sentences are ever in memory, each word keeps at most 8
sentences plus 8 spares, and the term banks go into the zip as they fill. Holding the library in
memory instead measured 2.2 GB on a 1,924-file library; streaming it, ~230 MB.
"""

import os
import sys

# Ensure package root is in sys.path
if __name__ == "__main__" and __package__ is None:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import json
import re
import zipfile
from datetime import datetime

from app.batch_gc import without_cycle_collection
from app.unicode_ranges import HAN, KANA

SENTENCES_PER_WORD = 8
# Variety: at most this many sentences from any one file, so the eight come from different episodes —
# unless there aren't enough other files, when the best of the rest fill the remaining places.
PER_FILE = 2
# The good-length window is the user's own range (Settings → logic.context) widened by this much on
# each side — their choice of "a bit more leeway" for a dictionary (D2). At plan_rules.SENTENCE_TABLE >= 2 on the
# top side only: no line is too short (SPEC § 4.6, `length_range`).
LENGTH_LEEWAY = 5
PROGRESS_EVERY = 100
RUN_LOOK = 30               # `any_said` reads the sentences of a run's files when they are this few
TERMS_PER_BANK = 10000       # what the installed dictionaries use; Yomitan reads any number of banks
MAX_SPELLINGS = 3

_MARKERS = "①②③④⑤⑥⑦⑧"
_PRIVATE_USE = re.compile("[-]")    # invisible glyphs some subtitle tools leave behind
# Kanji and kana: Unicode's own ranges (app/unicode_ranges.py), Extension B and on included.
_KANJI = re.compile(f"[{HAN}]")
_KANA_ONLY = re.compile(f"^[{KANA}]+$")

# A verb's potential form is its own UniDic entry under the SAME lemma — 辿り着ける is filed as
# 辿り着く — so it shows up among a word's spellings. Its dictionary reading is the lemma's with the
# final u-row kana moved to the e-row plus ル (タドリツク -> タドリツケル). Yomitan de-inflects it back
# to 辿り着く on its own, so it must not become a second entry for the same sentences.
_U_TO_E = dict(zip("ウクグスツヌブムル", "エケゲセテネベメレ"))

# The divider between sentences is an INLINE style on each sentence (all but the last), so it shows
# wherever the entry is rendered — a stylesheet only applies inside Yomitan's own popup. A faint grey
# reads on light and dark themes alike.
_DIVIDER = {"borderColor": "rgba(128, 128, 128, 0.35)", "borderStyle": "solid", "borderWidth": "0 0 1px 0",
            "paddingBottom": "0.3em", "marginBottom": "0.3em"}
_SOURCE_STYLE = {"fontSize": "0.8em", "color": "var(--text-color-light3, #888)"}

# Yomitan-only touches on top (the popup applies a dictionary's styles.css; nothing else does): the
# number muted, the word in the accent colour, the source on a line of its own.
CORPUS_CSS = (
    '[data-sc-surasura="sentence"]::first-letter{color:var(--text-color-light3,#888)}\n'
    '[data-sc-surasura="target"]{color:var(--accent-color,#bb86fc)}\n'
    '[data-sc-surasura="source"]{display:block}\n'
)

# The short name shown when the user asks for sources: file names carry a lot that says nothing about
# where a sentence is from — fansub release tags, YouTube ids, CRCs, resolution and codec tags,
# subtitle language suffixes, and the timestamps a Graduate / Demote name clash appends.
_LEADING_TAGS = re.compile(r"^(?:\[[^\]]*\][\s_.-]*)+")
_RENAME_STAMPS = re.compile(r"(?:_\d{14})+$")
_TRAILING_BRACKETS = re.compile(r"[\s_.-]*\[[^\]]*\]$")
_TRAILING_PARENS = re.compile(r"[\s_.-]*\(([^)]*)\)$")
# Not \b: fansub names join tags with underscores ('1920x1080_Blu-ray_FLAC'), which \b treats as part
# of the word.
_TECHNICAL = re.compile(r"(?i)(?<![a-z0-9])(?:\d{3,4}p|\d{3,4}x\d{3,4}|x26[45]|hevc|avc|aac|flac|opus|"
                        r"web-?dl|web-?rip|bd-?rip|blu-?ray|\d+bit)(?![a-z0-9])")
# A subtitle language (with the one-digit track number an extractor adds: '.3.und') or a release tag.
_TRAILING_TOKEN = re.compile(r"(?i)(?:(?:\.\d)?[._-](?:ja|jp|jpn|jap|und|zh|chs|cht|zho|chi)|"
                             r"[._-](?:webrip|web-dl|netflix|nf|amzn|1080p|720p|x264|x265))$")
# 'Series.S01E01.Episode title' keeps 'Series.S01E01': the episode's own title is what a length cap
# would otherwise keep instead of its number.
_EPISODE_TITLE = re.compile(r"(?i)^(.+?[._ -]S\d{1,2}E\d{1,3})[._ -].+$")
LABEL_MAX = 30


def dictionary_title(language):
    return f"Surasura Corpus ({language})"


# The export as a window starts it (W3.4 row 1; the Tk dashboard's `_export_sentence_dictionary`, moved here): its
# child's command line, and whether the run made the dictionary. The child writes `<path>.tmp` and renames it whole
# only when complete, and exits 1 with nothing written on an error or no words (`main`), so a run made it when it
# **exited 0 and** the file is fresh — written since the run started (FRESH_SLACK for a coarse file clock). The Tk
# dashboard judged by the file's time alone: a crash after the rename, or an exit 1 beside a file written just before,
# read as "ready".
FRESH_SLACK = 2.0


def export_command(language, path, show_source):
    """The export's command line, as the window's child runner takes it (`app/services/tools.py`). Pure."""
    argv = ["sentence_corpus.py", "--language", language, "--output", path]
    if show_source:
        argv.append("--show-source")
    return argv


def export_result(path, started, returncode):
    """(made, summary) of a run started at `started` (time.time()) that ended with `returncode`: made only on exit 0
    with a fresh file at `path`; `summary` is the dictionary's own description (its index.json), "" when unreadable."""
    if returncode != 0:
        return False, ""
    try:
        if os.path.getmtime(path) < started - FRESH_SLACK:
            return False, ""
    except OSError:
        return False, ""
    try:
        with zipfile.ZipFile(path) as zf:
            summary = json.loads(zf.read("index.json")).get("description", "")
    except Exception:
        summary = ""
    return True, summary if isinstance(summary, str) else ""


def export_outcome(path, started, returncode, cancelled):
    """(A worker's: it reads the file.) ("made" | "stopped" | "failed", summary) of a run. Not made, the child's own
    `<path>.tmp` is removed (a run stopped part-way leaves it); the user's file at `path` is never touched here."""
    made, summary = export_result(path, started, returncode)
    if made:
        return "made", summary
    try:
        os.remove(path + ".tmp")
    except OSError:
        pass
    return ("stopped" if cancelled else "failed"), ""


def length_range(settings):
    """(lo, hi, own_lo, own_hi) in characters: the user's own `logic.context` range — read from THEIR
    settings on every export, since they may change it — widened by LENGTH_LEEWAY on each side. Never
    below 1, never past the hard cap `max_chars` (longer sentences are never examples anywhere). At
    `plan_rules.SENTENCE_TABLE` >= 2 no line is thrown out for being short (SPEC § 4.6): `lo` is 1, and `collect`
    ranks a line by how far outside the range it is."""
    from app import plan_rules
    from app.settings_manager import sentence_length_default     # *Length*'s one default (E-LENGTH)
    context = (settings.get("logic") or {}).get("context") or {}
    low, high = sentence_length_default()
    own_lo = int(context.get("min_chars", low))
    own_hi = int(context.get("preferred_max_chars", high))
    cap = int(context.get("max_chars", 150))
    lo = 1 if plan_rules.SENTENCE_TABLE >= 2 else max(1, own_lo - LENGTH_LEEWAY)
    return lo, min(cap, own_hi + LENGTH_LEEWAY), own_lo, own_hi


class _Best:
    """The best sentences for one word, kept as it streams past: at most SENTENCES_PER_WORD, at most
    PER_FILE from any one file — plus, while the list isn't full yet, the best of the ones that cap
    pushed out, so a word met in only one or two files still gets its eight.

    A candidate is (key, text, file_index, surface); a lower key is better. Both lists stay sorted, so
    the worst is always last. Adding an element and dropping the worst of whatever it overfills is the
    standard way to keep the best set under a per-group cap, so the order candidates arrive in never
    changes the result."""
    __slots__ = ("kept", "spare")

    def __init__(self):
        self.kept = []
        self.spare = []

    def offer(self, cand):
        kept = self.kept
        full = len(kept) >= SENTENCES_PER_WORD
        if full and cand[0] >= kept[-1][0]:
            return                      # no better than the worst of a full list — the common case
        text, fidx = cand[1], cand[2]
        if any(c[1] == text for c in kept) or any(c[1] == text for c in self.spare):
            return                      # the same line again (a repeated song, a re-used subtitle)
        same = [c for c in kept if c[2] == fidx]
        if len(same) >= PER_FILE:
            worst = same[-1]
            if cand[0] < worst[0]:
                kept.remove(worst)
                self._insert(kept, cand)
                self._to_spare(worst)
            else:
                self._to_spare(cand)
            return
        self._insert(kept, cand)
        if len(kept) > SENTENCES_PER_WORD:
            kept.pop()
        if len(kept) >= SENTENCES_PER_WORD:
            self.spare = []             # a full list never needs one

    def _to_spare(self, cand):
        if len(self.kept) >= SENTENCES_PER_WORD:
            return
        self._insert(self.spare, cand)
        del self.spare[SENTENCES_PER_WORD:]

    @staticmethod
    def _insert(lst, cand):
        # At most nine elements: a linear walk beats bisect (whose `key=` needs Python 3.10).
        i = len(lst)
        while i and lst[i - 1][0] > cand[0]:
            i -= 1
        lst.insert(i, cand)

    def result(self):
        best = list(self.kept)
        best.extend(self.spare[:SENTENCES_PER_WORD - len(best)])
        best.sort(key=lambda c: c[0])
        return best


class _Word:
    __slots__ = ("best", "orths", "count", "listed")

    def __init__(self, listed):
        self.best = _Best() if listed else None
        self.orths = {}
        self.count = 0
        self.listed = listed        # False: counted (so sentences know it) but never an entry


def collect(files, file_tokens, language, known, window, progress=None, wanted=None, young=None,
            phrases=None, prefer=None, library=None, singles=True, spelled=None):
    """The streaming pass. `files` are the library's paths in library order; `file_tokens(path)` returns
    that file's cached sentences [(text, [[lemma, reading, surface, orth], ...]), ...] — called once per
    file, and nothing of a file outlives its turn except the few sentences a word keeps (I7).

    `known` = (known_tuples, known_lemmas, ignore), the analyzer's own sets; `window` = length_range().
    `wanted`, a set of (lemma, reading), keeps sentences for those words only — the same ranking, a
    fraction of the memory (`best_for`). `young`, a set of keys the learner is still learning, puts a
    sentence with more of them first among equally easy ones of a good length (the user, 2026-09-24:
    "even better if the words are NOT mature"); without it the order is as it always was. A mapping instead ({key or lemma: weight}, the sentence dial's)
    weighs each young word: the younger, the more. `phrases`,
    {name: (lemma, …)}, finds several-word targets (当事者, 気を取り直す) as that run of lemmas, however
    inflected — never across a mark the tokenizer dropped (気が、付いた) — ranked the same with their own words
    not counted against them, except, with Settings' "Idioms and set phrases on your list" on, the words a set
    phrase waits for (本題 in 本題に入る, app/phrases.py): they are as new as any; they come back under their
    name. A one-word target is found as its name is written — a word whose lemma or dictionary
    spelling IS the name: 揚げる 'deep-fry', which UniDic files under 上げる, in the sentences that write it
    揚げる, never those of 上げる. `prefer`, {(lemma, reading): [(lemma, …), …]}, puts a sentence holding one of a word's
    runs first among equally easy ones of a good length — its top pairing or form, 啓示を受ける for 啓示
    (Patterns_Quality_Spec.md Part D); without it every rank is exactly what it always was. `library` — (uses per
    word, the list's cut-off) as the last Generate counted them (analyzer.library_counts) — says which compounds are
    too rare for the list: one of those counts as its parts in how hard a sentence is, as in the report, though a
    sentence is still an example only for the words standing in it (never for a part) and a word is never taken
    apart against itself. Without it (before the first Generate) every word is itself. `singles` is Settings' "List
    one-kanji words only when they're dictionary words" (exclude_single): on, a Japanese one-character word counts as
    the list counts it (analyzer § One-character words) — a one-kanji dictionary word is an entry, its sentences only
    those where it stands on its own, and nothing else of one character is an entry or an unknown in a sentence (a
    card that wants one the list never offers — 簪, 例文 — still gets the sentences it stands on its own in); off,
    every one-character word counts, as it always has. `spelled`, {name: how it is written}, finds a word with no key
    of its own (年 とし, 一つ, それから) where the sentence writes it (`spelled_at`), ranked as a phrase is. Returns {(lemma, reading) or name: _Word}."""
    from app import plan_rules
    from app.analyzer import (LearningView, affix_joins, bound_uses, compound_parts, has_target_language, single_kind,
                              unoffered)

    known_tuples, known_lemmas, ignore = known
    lo, hi, own_lo, own_hi = window
    zone = plan_rules.SENTENCE_TABLE >= 2     # each character outside the range counts (SPEC § 4.2's zone, its order)
    words = {}
    lang_ok = {}                # memo: a string -> has target-language characters
    known_memo = {}             # memo: (lemma, reading) -> known / ignored / read already (below)

    def _known(key):
        return key[0] in ignore or key[0] in known_lemmas or key in known_tuples
    # 利用者 when 利用 is known, 上層部 when 上層 and 部 are: no unknown in a sentence, as in the report; the tagger is
    # made on the first joined word (LearningView.readable).
    japanese = language == "ja"
    rule = japanese and singles             # the list's rule for one-character words (above)
    view = LearningView(*(library or (None, 0)), known=_known, parts=compound_parts() if japanese else {},
                        joins=affix_joins() if japanese else {})
    compounds = view.parts

    def _offered(key):
        """Can the list offer `key` — any word, or a one-character word under the rule (analyzer.single_kind)?"""
        return single_kind(key, rule) != 1

    def _is_known(key):
        found = known_memo.get(key)
        if found is None:
            found = known_memo[key] = _known(key) or view.readable(key)
        return found
    starts = {}                 # a phrase's first lemma -> [(name, lemmas)]
    written = {}                # a one-word target, found as written: its name -> itself
    for name, lemmas in (phrases or {}).items():
        if len(lemmas) > 1:
            starts.setdefault(lemmas[0], []).append((name, tuple(lemmas)))
        elif lemmas:
            written[name] = name
    waits = {}                  # a set phrase's name -> the words it waits for (the list's rule, app/phrases.py)
    if starts and japanese:
        from app import token_index
        if token_index.phrase_rows_on(language):
            from app import phrases as phrase_rules
            found = phrase_rules.load()
            for name, lemmas in (phrases or {}).items():
                index = found.of_word("".join(lemmas)) if found is not None and len(lemmas) > 1 else None
                if index is not None:
                    waits[name] = {lemma for lemma, _reading
                                   in phrase_rules.waiting(found.entry(index), _is_known, _offered)[0]}

    def _lang(text):
        ok = lang_ok.get(text)
        if ok is None:
            ok = lang_ok[text] = has_target_language(text, language)
        return ok

    total = len(files)
    # Kantan-SD (speed): with only `wanted` words asked for (no phrase, no word found as written), a sentence holding
    # none of them is no word's sentence — skipped before its words are weighed (the wanted words' counts, orths and
    # ranks are the same: only sentences holding one of them ever touched them)
    only = wanted is not None and not starts and not written
    spelled = {name: (word, _stem(word)) for name, word in (spelled or {}).items()}
    for fidx, path in enumerate(files):
        for sidx, (text, tokens) in enumerate(file_tokens(path)):
            here = {}           # a word asked as it is written -> its tokens in THIS sentence
            for name, (word, stem) in spelled.items():
                at = spelled_at(text, tokens, word) if stem in text else None
                if at is not None:
                    here[name] = at[2]
            if only and not here and not any((t[0], t[1]) in wanted for t in tokens):
                continue
            present = {}        # (lemma, reading) -> the surface it has in THIS sentence
            shown = {}          # a one-word target written here -> (its key, its surface)
            alone = {}          # a wanted word the list never offers, standing on its own here -> its surface
            unknown = 0
            rare = None         # the compounds here too rare for the list, when there are any
            # The one-character words the list can't offer here — no entry of their own, no unknown (above).
            skip = unoffered(text, tokens) if rule else ()
            pieces = None       # those standing as pieces of something else, asked only for a card that wants one
            for t_no, (lemma, reading, surface, orth) in enumerate(tokens):
                if not (_lang(lemma) or _lang(surface)):
                    continue    # markup, numbers, ASCII — never a word (the analyzer skips them too)
                key = (lemma, reading)
                if t_no in skip:
                    # Still the sentence of a card that wants it where it stands on its own (a 簪 card's 例文).
                    if wanted is not None or written:
                        if pieces is None:
                            pieces = bound_uses(text, tokens)
                        if t_no not in pieces:
                            name = (written.get(lemma) or written.get(orth)) if written else None
                            if name is not None and name not in shown:
                                shown[name] = (key, surface)
                            if wanted is not None and key in wanted and key not in alone:
                                alone[key] = surface
                    continue
                if written:
                    name = written.get(lemma) or written.get(orth)
                    if name is not None and name not in shown:
                        shown[name] = (key, surface)
                word = words.get(key)
                if word is None:
                    # With the rule off, one-character kana in Japanese are particles and endings — never an
                    # entry, but still words a sentence can be hard for (on, they never get here). Chinese keeps
                    # single characters, as the analyzer does (most of its common words are one character).
                    listed = not (language == "ja" and len(lemma) == 1 and _KANA_ONLY.match(lemma)) \
                        and (wanted is None or key in wanted)
                    word = words[key] = _Word(listed)
                word.count += 1
                word.orths[orth] = word.orths.get(orth, 0) + 1
                if key not in present:
                    present[key] = surface
                    if not _is_known(key):
                        unknown += 1
                    if key in compounds and view.rare(key):
                        rare = rare or set()
                        rare.add(key)

            size = len(text)
            if not (lo <= size <= hi) or not (present or alone or shown or here):
                continue
            unknown_units = None
            if rare:
                # How hard the sentence is, counted in the list's own units: a rare compound is its parts when all
                # are free. For the compound itself it stays whole — never its own parts against it.
                def unknowns(keep=None):
                    return {unit for key in present for unit in view.units(key, keep)
                            if not _is_known(unit) and _offered(unit)}
                unknown_units = unknowns()
                unknown = len(unknown_units)
            if zone:
                margin = own_lo - size if size < own_lo else max(0, size - own_hi)
            else:
                margin = 0 if own_lo <= size <= own_hi else 1
            fresh = sum(_young(young, key) for key in present) if young else 0
            lemmas = [t[0] for t in tokens] if prefer else None
            for key, surface in alone.items():
                word = words.get(key)
                if word is None:
                    word = words[key] = _Word(True)
                word.count += 1
                word.orths[surface] = word.orths.get(surface, 0) + 1
            for key, surface in (*present.items(), *alone.items()):
                word = words[key]
                if not word.listed:
                    continue
                if rare and key in rare:
                    others = len(unknowns(key) - {key})
                else:
                    # Its own use never counts against it (and one the list never offers never counted).
                    others = unknown - (0 if known_memo.get(key, True) else 1)
                # Its own word never counts toward the young words it practises.
                recent = fresh - (_young(young, key) if young else 0)
                if prefer:
                    shows = any(_has_run(lemmas, run) for run in prefer.get(key, ()))
                    rank = (others, margin, -shows, -recent, fidx, sidx)
                else:
                    rank = (others, margin, -recent, fidx, sidx)
                word.best.offer((rank, text, fidx, surface))
            for name, (key, surface) in shown.items():
                # Ranked as the word's own key is (above): its own use never counts against it.
                if rare and key in rare:
                    others = len(unknowns(key) - {key})
                else:
                    others = unknown - (0 if known_memo.get(key, True) else 1)
                recent = fresh - (_young(young, key) if young else 0)
                word = words.get(name)
                if word is None:
                    word = words[name] = _Word(True)
                word.best.offer(((others, margin, -recent, fidx, sidx), text, fidx, surface))
            if starts or here:
                for name, span in (*(_phrases_in(tokens, starts, text) if starts else ()), *here.items()):
                    # Its own words are not against it — but the words a set phrase waits for are new ones.
                    waiting = waits.get(name, ())
                    inside = {(t[0], t[1]) for t in span if t[0] not in waiting}
                    if unknown_units is not None:
                        others = len(unknown_units.difference(unit for k in inside for unit in view.units(k)))
                    else:
                        others = unknown - sum(1 for k in inside if known_memo.get(k) is False)
                    recent = fresh - (sum(_young(young, k) for k in inside) if young else 0)
                    word = words.get(name)
                    if word is None:
                        word = words[name] = _Word(True)
                    word.best.offer(((others, margin, -recent, fidx, sidx), text, fidx,
                                     "".join(t[2] for t in span)))

        if progress and ((fidx + 1) % PROGRESS_EVERY == 0 or fidx + 1 == total):
            progress(f"Reading your library: {fidx + 1:,} / {total:,} files…")
    return words


def _young(young, key):
    """How much a word counts toward a sentence's young words: 1 for a key in a set of keys (例文's); a mapping's
    weight for the key, else for its lemma (the sentence dial's {lemma: weight}, `app/connect/sentences.py`)."""
    if isinstance(young, dict):
        weight = young.get(key)
        return weight if weight is not None else young.get(key[0], 0)
    return 1 if key in young else 0


def _has_run(lemmas, run):
    """Does the sentence's run of `lemmas` hold `run` (啓示 を 受ける), however each word is inflected?"""
    n = len(run)
    return bool(n) and any(lemmas[i:i + n] == list(run) for i, lemma in enumerate(lemmas) if lemma == run[0])


def _phrases_in(tokens, starts, text=None):
    """Each phrase of `starts` found in a sentence's tokens, once: (name, its tokens there) — never words that
    stand on both sides of a mark the tokenizer dropped (their surfaces are no one run of `text`)."""
    found = set()
    for i, token in enumerate(tokens):
        for name, lemmas in starts.get(token[0], ()):
            if name not in found and tuple(t[0] for t in tokens[i:i + len(lemmas)]) == lemmas and (
                    text is None or "".join(t[2] for t in tokens[i:i + len(lemmas)]) in text):
                found.add(name)
                yield name, tokens[i:i + len(lemmas)]


WRITTEN_LOOK = 3000     # the files whose texts are looked through for a word as it is written (≈ 1 ms a file)
_NUMERALS = frozenset("〇零一二三四五六七八九十百千万億兆0123456789０１２３４５６７８９")


def _stem(word):
    """What every form of `word` as it is written begins with: all but the kana a verb or an adjective changes (開く:
    開; 役に立つ: 役に立; 煩い: 煩) — any other word whole (それから, 一つ)."""
    changes = len(word) > 1 and word[-1] in "うくぐすつぬぶむるい" and word[0] not in _NUMERALS
    return word[:-1] if changes else word


def spelled_at(text, tokens, word):
    """Where the sentence writes `word`, and its tokens there -> (start, end, [token, …]), or None. As written, in any
    form of its last word (開く in 開いた: that token's own dictionary spelling is 開く), and standing for itself: never
    a piece of a longer token (年 in 今年, 一 in 一緒) or of a longer number (五日 in 十五日). For a word the
    tokenizer gives no key (`app/jlpt.py`'s words counted apart): its reading is not told apart, only its writing."""
    stem = _stem(word)
    first = text.find(stem)
    if first < 0:
        return None
    spans, at = [], 0
    for token in tokens:                    # each token's place (a mark or a number between two has none)
        start = text.find(token[2], at) if token[2] else -1
        if start >= 0:
            at = start + len(token[2])
            spans.append((start, at, token))
    while first >= 0:
        end = first + len(word)
        inside = [s for s in spans if s[1] > first and s[0] < first + len(stem)]
        last = inside[-1] if inside else None
        if inside and inside[0][0] < first:
            end = None                      # begins inside a longer token
        elif text[first:end] == word and not any(s[0] < end < s[1] for s in spans):
            pass
        elif last is not None and text[first:last[0]] + (last[2][3] or "") == word:
            end = last[1]                   # its last word in another form
        else:
            end = None
        if end is not None and not (word[0] in _NUMERALS and first and text[first - 1] in _NUMERALS
                                    or word[-1] in _NUMERALS and text[end:end + 1] and text[end] in _NUMERALS):
            return first, end, [s[2] for s in spans if s[0] >= first and s[1] <= end]
        first = text.find(stem, first + 1)
    return None


# --------------------------------------------------------------------------------------------- #
# The dictionary
# --------------------------------------------------------------------------------------------- #
def _clean(text):
    """A sentence or label as it can be shown: Yomitan keeps line breaks, and private-use glyphs are
    invisible boxes."""
    return _PRIVATE_USE.sub("", str(text).replace("\r", " ").replace("\n", " ")).strip()


def _short_label(stem):
    """'[NanakoRaws] Seihantai na Kimi to Boku - 09 (WEBRip 1080p AAC)' -> 'Seihantai na Kimi to Boku
    - 09'. Long names lose their MIDDLE, not their end, so an episode number survives
    ('The Irregular at M…hool.S01E25'). Nothing left -> the original name, cut the same way."""
    label = _LEADING_TAGS.sub("", _RENAME_STAMPS.sub("", stem))
    while True:
        before = label
        label = _TRAILING_BRACKETS.sub("", label)
        paren = _TRAILING_PARENS.search(label)
        if paren and _TECHNICAL.search(paren.group(1)):
            label = label[:paren.start()]
        label = _TRAILING_TOKEN.sub("", label)
        if label == before:
            break
    label = _EPISODE_TITLE.sub(r"\1", label)
    label = " ".join(label.strip(" _.-").split()) or stem
    if len(label) > LABEL_MAX:
        label = label[:18] + "…" + label[-(LABEL_MAX - 19):]
    return label


def short_name(stem):
    """A file's short name as the dictionary shows it — release tags, video ids and quality tags
    trimmed (`_short_label`) — for anyone else naming a library file in a few words (Junban's
    "why" column)."""
    return _short_label(_clean(stem))


def _hiragana(kana):
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in kana)


def _rules(ctype, spelling):
    """Yomitan's de-inflection class from UniDic's conjugation type, so 辿り着いた finds 辿り着く. Taken
    from cType rather than the part of speech: やがる is an auxiliary that conjugates like 五段."""
    if not ctype:
        return ""
    if ctype.startswith("五段"):
        return "v5"
    if ctype.startswith(("上一段", "下一段")):
        return "v1"
    if ctype.startswith("カ行変格"):
        return "vk"
    if ctype.startswith("サ行変格"):
        return "vz" if spelling.endswith("ずる") else "vs"
    if ctype == "形容詞":
        return "adj-i"
    return ""


def _japanese_terms(lemma, lform, orths, tag):
    """[(term, reading, rules)] for one word: the spellings the content uses, most common first.

    Each spelling is tagged ALONE (`tag(text)` -> (lemma, lForm, kanaBase, cType), or None when it
    doesn't come back as one word), because a spelling can read differently from its lemma: 感じる is
    filed under 感ずる, so its own reading (かんじる) and class (v1) are what group it with JMdict's
    感じる. The tag is trusted only when it is the SAME word — same lemma and lemma reading — since a
    homograph tagged alone comes back as its commonest reading (上手 -> ジョウズ even for the カミテ one).
    Anything else (スドウ splits into symbols) keeps the word's own reading and no rules."""
    from app.analyzer import _sanitize_term, has_target_language

    ordered = [o for o, _n in sorted(orths.items(), key=lambda kv: (-kv[1], kv[0]))
               if o and has_target_language(o, "ja")] or [lemma]
    terms = []
    for orth in ordered:
        info = tag(orth)
        if info and _sanitize_term(info[0]) == lemma and info[1] == lform:
            base, ctype = info[2], info[3]
            if lform and lform[-1] in _U_TO_E and base == lform[:-1] + _U_TO_E[lform[-1]] + "ル" \
                    and ctype.startswith("下一段"):
                continue        # the potential form (辿り着ける) — Yomitan finds it via 辿り着く
            reading, rules = base or lform, _rules(ctype, orth)
        else:
            reading, rules = lform, ""
        terms.append((orth, reading, rules))
    # Hovering kana already finds the kanji entry by its reading, so a kana-only spelling is only
    # worth an entry when there is no kanji one.
    if any(_KANJI.search(t) for t, _r, _x in terms):
        terms = [t for t in terms if not _KANA_ONLY.match(t[0])]
    if not terms and ordered:
        terms = [(ordered[0], lform, "")]
    return [(t, "" if _KANA_ONLY.match(t) else _hiragana(r), x) for t, r, x in terms[:MAX_SPELLINGS]]


def _content(best, sources, language, show_source=False):
    """One word's sentences as ONE structured-content block, text first (spec §5.2, I8): each sentence
    a div (a line of its own everywhere), the marker ①–⑧ plain text (CSS mutes it via ::first-letter —
    a span would cost a space in Yomitan's plain-text conversion), and the word the one inline span
    inside the sentence. A thin divider line runs between sentences.

    Where each sentence came from is always its hover text (the file's path). With `show_source` it is
    also written after it — a span at the end, '　（short name）', the full-width space being the gap —
    which Yomitan puts on a small grey line of its own."""
    lines = []
    for n, (_key, text, fidx, surface) in enumerate(best):
        text = _clean(text)
        label, rel = sources[fidx]
        at = text.find(surface) if surface else -1
        if at >= 0:
            parts = [_MARKERS[n] + " " + text[:at],
                     {"tag": "span", "data": {"surasura": "target"}, "style": {"fontWeight": "bold"},
                      "content": surface}]
            if text[at + len(surface):]:
                parts.append(text[at + len(surface):])
        else:
            parts = [_MARKERS[n] + " " + text]      # not found as written — never guess a highlight
        if show_source:
            parts.append({"tag": "span", "data": {"surasura": "source"}, "style": dict(_SOURCE_STYLE),
                          "content": f"　（{label}）"})
        line = {"tag": "div", "data": {"surasura": "sentence"}, "title": rel, "content": parts}
        if n < len(best) - 1:
            line["style"] = dict(_DIVIDER)
        lines.append(line)
    return {"tag": "div", "lang": language, "data": {"surasura": "sentences"}, "content": lines}


def _default_tagger():
    """tag(text) -> (lemma, lForm, kanaBase, cType) when `text` is exactly one Japanese word, else
    None. A word with its prefix or suffix (可能性, 不自然) is one word, read as the dictionary reads it."""
    from app.analyzer import Tagger, affix_joins, join_affixes
    tagger = Tagger()   # loads fugashi: only a Japanese export pays this import
    joins = affix_joins()

    def tag(text):
        tokens = join_affixes(tagger(text), joins)
        if len(tokens) != 1:
            return None
        f = tokens[0].feature
        return (f.lemma or text, f.lForm or "", f.kanaBase or "",
                f.cType if f.cType and f.cType != "*" else "")
    return tag


def export_dictionary(words, sources, save_path, language, tag=None, progress=None, show_source=False):
    """Write the Yomitan dictionary for `words` (from collect()) to `save_path`. `sources[i]` is
    (short name, relative path) of the i-th library file; `show_source` writes the short name after
    each sentence (the path is always its hover text). Returns the number of words written; writes
    NOTHING when there are none. Built in `<save_path>.tmp` and renamed, so a failed run can never
    leave half a dictionary where the user expects one."""
    listed = [(key, w) for key, w in words.items() if w.listed and w.best.kept]
    if not listed:
        return 0
    if language == "ja" and tag is None:
        tag = _default_tagger()
    # A word's rank by library count is its sequence: every spelling of it shares one number, the
    # way 大辞林 and JMdict group alternate spellings.
    listed.sort(key=lambda kw: (-kw[1].count, kw[0]))

    def _json(value):
        return json.dumps(value, ensure_ascii=False)

    tmp = save_path + ".tmp"
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
            # Each bank is STREAMED into the zip one entry at a time — nothing bank-sized is ever held
            # (I7). Building a bank first measured 413 MB of private memory at peak against 102 MB for
            # the whole pass: 10,000 entries of text, joined, then encoded, and a single emoji in a
            # video title makes Python store the entire joined text at four bytes a character. The
            # sentences are serialized once per word and shared by all of its spellings.
            banks, in_bank, handle = 0, 0, None
            try:
                for rank, ((lemma, reading), word) in enumerate(listed, 1):
                    glossary = _json([{"type": "structured-content",
                                       "content": _content(word.best.result(), sources, language,
                                                           show_source)}])
                    if language == "ja":
                        terms = _japanese_terms(lemma, reading, word.orths, tag)
                    else:
                        terms = [(max(word.orths, key=word.orths.get) if word.orths else lemma, "", "")]
                    for term, term_reading, rules in terms:
                        if handle is None:
                            banks += 1
                            handle = zf.open(f"term_bank_{banks}.json", "w")
                            handle.write(b"[")
                            in_bank = 0
                        entry = (f'[{_json(term)},{_json(term_reading)},"",{_json(rules)},0,'
                                 f'{glossary},{rank},""]')
                        handle.write((b"," if in_bank else b"") + entry.encode("utf-8"))
                        in_bank += 1
                        if in_bank >= TERMS_PER_BANK:
                            handle.write(b"]")
                            handle.close()
                            handle = None
            finally:
                if handle is not None:
                    handle.write(b"]")
                    handle.close()
            index = {
                "title": dictionary_title(language),
                "format": 3,
                "revision": datetime.now().strftime("%Y%m%d"),
                "sequenced": True,
                "author": "SonicSandbox",
                "description": (f"Example sentences from your own immersion library — {len(listed):,} "
                                f"words, best first. Generated by Surasura ({language})."),
                "attribution": "Sentences quoted from your personal library, for personal study only.",
                "sourceLanguage": language,
                "targetLanguage": language,
            }
            zf.writestr("index.json", json.dumps(index, ensure_ascii=False, indent=2))
            zf.writestr("styles.css", CORPUS_CSS)
        os.replace(tmp, save_path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    if progress:
        progress(f"Wrote {len(listed):,} words in {banks} term bank(s).")
    return len(listed)


# --------------------------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------------------------- #
def known_sets(language, store, settings):
    """(known_tuples, known_lemmas, ignore): the analyzer's own sets — the known words as the token
    store caches them (by KnownWord.json's signature; changed, through the store's per-term cache as Generate reads
    them, `analyzer.read_known_words`: only the terms not read before are tokenized — a card Connect writes moves the
    file, and every ~10k terms were read again at each one, #ZGBCD9), and the Ignore, Blacklist and Graduated lists with
    KnownWord.json's IGNORED entries (`analyzer.load_ignored_entries`, as the list and the slider read them)."""
    from app import analyzer, token_index
    from app.path_utils import get_user_files_path
    from app.zh_script import effective

    reinforce = bool(settings.get("reinforce_segmentation", False))
    script = effective(language, settings.get("zh_script", "asis"))
    user_files = get_user_files_path(language)
    known_file = os.path.join(user_files, "KnownWord.json")
    signature = token_index.known_signature(known_file, script)
    suffix = store.known_suffix(settings)   # the key, once for the miss (STORE-KEY), with the caller's settings (ONE-READ)
    cached = store.get_cached_known(signature, suffix)
    if cached is None:
        tok = (analyzer.ChineseTokenizer(reinforce_segmentation=reinforce, script=script)
               if language == "zh" else analyzer.JapaneseTokenizer())
        cached = analyzer.read_known_words(store, known_file, signature, tok, missed=suffix)    # (kept, as before)
    ignore = set()
    for name in ("IgnoreList.txt", "Blacklist.txt", "GraduatedList.txt"):
        ignore |= analyzer.load_simple_list(os.path.join(user_files, name), script, language)
    ignore |= analyzer.load_ignored_entries(user_files, script, language, settings, store)   # (the caller's switch, store)
    return cached[0], cached[1], ignore


def library_counts(language):
    """What the last Generate counted — (uses per word, the list's cut-off), analyzer.library_counts — so the
    dictionary and 例文 read rare compounds as the report does; None before the first Generate (or when its results
    are another language's), and for Chinese, which has no compounds to give back."""
    if language != "ja":
        return None
    from app import analyzer
    from app.path_utils import get_user_file
    counts, floor = analyzer.library_counts(get_user_file(os.path.join("results", "library_frequency.json")), language)
    return (counts, floor) if counts is not None else None


def has_sources(language):
    """Whether the library gives sentences to build from — Generate's files or the set-aside ones
    (`analyzer.resolve_sentence_files`): a library whose every show is Finished still has its sentences. The sentence
    dictionary's "Add content first" check, Qt's and Tk's. Stats every file: a worker's call."""
    from app import analyzer
    counted, aside = analyzer.resolve_sentence_files(language)
    return bool(counted or aside)


def library_files(language):
    """The library as `build` lists it, in order: Generate's files (a missing item still counts, its cached
    sentences), then what is set aside as reference (Finished, watched episodes). Stats every file: a worker's call.
    Only the files the learner's *Spoilers* lets a sentence come from (`connect.sentences.spoiler_filter`; at Allowed,
    every one): the library search, Piyo and Backfill's 例文 read it here."""
    from app import analyzer
    from app.connect.sentences import spoiler_filter
    counted, aside = analyzer.resolve_sentence_files(language)
    return spoiler_filter(language, counted + (aside or []))


def any_said(language, wanted, runs=()):
    """May any file of the library hold a sentence for one of `wanted` ((lemma, reading)) or of `runs`? False: a pass
    over whatever files (`files_holding`, then `collect`) would find none — asked before the library is listed. A word
    no file ever said (`TokenStore.said`), or none holds now; a run whose words no one sentence has together, when the
    files holding them all are few (RUN_LOOK) — more: True, unread, as the pass reads its first files anyway."""
    from app import token_index
    store = token_index.open_store(language)
    try:
        keys, runs = store.said(wanted, runs)
        if store.counted(keys):
            return True
        if not keys and not runs:
            return False
        if len(keys) + len(runs) >= token_index.HOLDING_SET_AT:
            return True                     # (many: this look would be as long as the pass's own)
        held = store.holding(store.files(), keys=keys, runs=runs, most=RUN_LOOK + 1)
        if not held or keys or len(held) > RUN_LOOK or any(len(run) == 1 for run in runs):
            return bool(held)
        starts = {}
        for n, run in enumerate(runs):
            starts.setdefault(run[0], []).append((n, tuple(run)))
        return any(True for path in held for text, tokens in store.file_tokens(path)
                   for _found in _phrases_in(tokens, starts, text))
    finally:
        store.close()


def files_holding(language, files, wanted, runs=(), most=None):
    """The `files` (in their order) whose words, as the token store counted them, hold one of `wanted` ((lemma,
    reading)) or every word of one of `runs` (a phrase's lemmas) — `TokenStore.holding`, a look at each file's counts:
    a pass of `best_for` over only these finds the same sentences, its ranking being each sentence's own. `most`: each
    word's or run's first `most` such files only (the library's order: what the learner reads now first), so its
    lines are the best of those. A file not indexed yet holds nothing here. A word no file ever said is left out first
    (`TokenStore.said`): looked for, it would open every file, and keep the others' `most` from ending the look."""
    from app import token_index
    if not files or not (wanted or runs):
        return []
    store = token_index.open_store(language)
    try:
        keys, runs = store.said(set(wanted or ()), runs or ())
        return store.holding(files, keys=keys, runs=runs, most=most) if keys or runs else []
    finally:
        store.close()


def files_writing(language, files, words, most):
    """The `files` (in their order) whose sentences write one of `words`, each word's first `most` as it is written and
    its first `most` with what its forms begin with (`_stem`: うな is in many a file without うなる): the texts alone are
    read (`Store.file_texts`), WRITTEN_LOOK files' at most, and none after every word has its `most`. A one-kanji word
    is looked for between no two kanji (年, never 今年's: those would be all of its files)."""
    from app import token_index
    left = {form: most for word in words if word for form in (word, _stem(word))}
    alone = {form: re.compile(f"(?<![{HAN}]){form}(?![{HAN}])") for form in left
             if re.fullmatch(f"[{HAN}]", form) and form not in _NUMERALS}
    out = []
    store = token_index.open_store(language)
    try:
        for path in (files or ())[:WRITTEN_LOOK]:
            if not left:
                break
            texts = store.file_texts(path)
            if texts is None:                       # (a row whose texts can't be read alone)
                texts = [text for text, _tokens in store.file_tokens(path)]
            whole = "\n".join(texts)
            found = [form for form in left if form in whole and (form not in alone or alone[form].search(whole))]
            for form in found:
                left[form] -= 1
                if not left[form]:
                    del left[form]
            if found:
                out.append(path)
    finally:
        store.close()
    return out


def best_for(language, wanted, progress=None, young=None, phrases=None, prefer=None, files=None):
    """The best sentences of the words in `wanted` — {(lemma, reading)} — ranked as the dictionary ranks
    them (`collect`), so a card's added sentence is the one the Surasura Corpus shows first; `young`
    (keys still being learned) breaks ties toward sentences that practise them; `phrases` ({name:
    lemmas}) finds several-word targets too, under their name; `prefer` ({key: [lemmas, …]}) puts one
    that shows the word's top pairing or form first among equally easy ones. For Anki Backfill's 例文
    (`modules/junban/backfill.py`) — the Yomitan export never passes `prefer`. Reads the token store as it
    stands and never tokenizes the library: the background indexer keeps it current.

    -> {key or name: [(others, text, surface, file)]}, best first — `others` is how many words besides
    the target's own the learner doesn't know; `file` tells two sentences' episodes apart. A target
    with no sentence of a good length is absent. `files`: the library's paths to read, in their order (default:
    `library_files`) — a caller that passes them can name a sentence's file, as `file` is
    its place among them (Piyo's rounds from Anki, app/cli/mcp_server.py)."""
    from app import analyzer, settings_manager, token_index

    if not wanted and not phrases:
        return {}
    settings = settings_manager.load_settings()
    # As every run sets it, before the known words are read (a new cache is tokenized with it).
    analyzer.SANITIZE_JA = (language == "ja")
    if files is None:
        files = library_files(language)
    if not files:
        return {}
    store = token_index.open_store(language)
    try:
        # *Spoilers*: the dictionary's sentences only from what the learner lets in (the indexer's lists above are
        # the whole library's: a file not let in is still indexed, never shown)
        from app.connect.sentences import spoiler_filter
        files = spoiler_filter(language, files, settings)
        words = collect(files, store.file_tokens, language, known_sets(language, store, settings),
                        length_range(settings), progress=progress, wanted=set(wanted or ()),
                        young=set(young or ()), phrases=phrases, prefer=prefer, library=library_counts(language),
                        singles=bool(settings.get("exclude_single", True)))
    finally:
        store.close()
    found = {}
    for key, word in words.items():
        best = word.best.result() if word.best is not None else []
        if best:
            found[key] = [(rank[0], text, surface, fidx) for rank, text, fidx, surface in best]
    return found


def build(language, save_path, progress=print, show_source=False):
    """Library -> token store (only new or changed files tokenized) -> one pass -> the dictionary.
    Returns the number of words written (0: nothing to export, nothing written)."""
    import sqlite3
    from app import analyzer, plan_rules, settings_manager, token_index
    from app.path_utils import get_data_path
    from app.zh_script import effective

    settings = settings_manager.load_settings()
    reinforce = bool(settings.get("reinforce_segmentation", False))
    script = effective(language, settings.get("zh_script", "asis"))
    window = length_range(settings)
    # The same normalization a run uses, before anything is tokenized or any list is read.
    analyzer.SANITIZE_JA = (language == "ja")

    # A missing item keeps counting (9b), as Generate lists it — its row and sentences stay; what is set aside as
    # reference (Finished, a watched episode) still gives sentences, its row kept aside.
    counted, aside, lists = analyzer.resolve_sentence_files(language, with_lists=True)
    files = counted + (aside or [])
    if not files:
        progress("Your library is empty — add content first.")
        return 0
    progress(f"Sentences of {window[0]}–{window[1]} characters "
             f"(your {window[2]}–{window[3]}, {'+' if plan_rules.SENTENCE_TABLE >= 2 else '±'}{LENGTH_LEEWAY}), "
             f"up to {SENTENCES_PER_WORD} per word.")

    store = token_index.open_store(language)
    try:
        progress("Checking your library for new or changed files…")
        try:
            # The indexer's lists (a Finished item removed since its last pass stays kept, never dropped and read again)
            store.reconcile(counted, token_index.make_tokenizer(language, reinforce=reinforce, script=script),
                            build_signature=token_index.build_signature(language, reinforce, script),
                            data_dir=get_data_path(language), **(lists or {"aside": aside}))
            if language == "ja":
                from app import names
                names.use_library_tables(store.names_tables())   # the known words read with them
        except sqlite3.OperationalError as e:
            # Another process (the background indexer, a Generate) holds the store. What is cached is
            # still whole; only the newest files may be missing — never block on it, and never fall
            # back to tokenizing the whole library here.
            progress(f"Your library is being indexed right now ({e}); using what is ready — files "
                     "added in the last few minutes may be missing.")

        # *Spoilers*: the dictionary's sentences only from what the learner lets in (the indexer's lists above are
        # the whole library's: a file not let in is still indexed, never shown)
        from app.connect.sentences import spoiler_filter
        files = spoiler_filter(language, files, settings)
        words = collect(files, store.file_tokens, language, known_sets(language, store, settings),
                        window, progress=progress, library=library_counts(language),
                        singles=bool(settings.get("exclude_single", True)))
    finally:
        store.close()

    data_dir = get_data_path(language)
    sources = [(_short_label(_clean(os.path.splitext(os.path.basename(p))[0])),
                _clean(os.path.relpath(p, data_dir).replace("\\", "/"))) for p in files]
    progress("Writing the dictionary…")
    written = export_dictionary(words, sources, save_path, language, progress=progress,
                                show_source=show_source)
    if not written:
        progress("No sentences of a good length were found, so there is nothing to export.")
    return written


@without_cycle_collection
def main():
    import argparse
    parser = argparse.ArgumentParser(description="Surasura sentence dictionary (Yomitan) export")
    parser.add_argument("--language", default="ja")
    parser.add_argument("--output", required=True, help="the .zip to write")
    parser.add_argument("--show-source", action="store_true",
                        help="write a short file name after each sentence (it is always the hover text)")
    args, _unknown = parser.parse_known_args()
    try:
        written = build(args.language, args.output, show_source=args.show_source)
    except Exception as e:
        print(f"Error: the sentence dictionary could not be made: {e}")
        sys.exit(1)
    if not written:
        sys.exit(1)
    print(f"Saved {dictionary_title(args.language)} — {written:,} words — to {args.output}")


if __name__ == "__main__":
    main()
