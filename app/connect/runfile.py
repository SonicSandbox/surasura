"""The run file Anki Miner's `--api mine` reads (P1.3 row 1.3.4; API.md "mine", the Integration Spec §4.2).

Anki Miner refuses a run file it can't trust, whole (`BAD_RUN_FILE`): an unknown key at any level, `"config": null`,
a value of the wrong type, more than 8 MB, and (3.6.0) a string holding an unpaired surrogate. So this writes only the
keys the version it was asked of accepts, checks every string before a byte is written, and writes the file strict
UTF-8 without a BOM (K61), replaced atomically.

`config` is Surasura's say over the run (IS:270–277): every filter of Anki Miner's off, so the words Surasura names are
the words it mines — note type and fields from Anki Miner's own settings export (`fields.py`), the deck the one
Surasura shows for new cards while it shows one (Michi-DK: `fields.for_run`; Anki Miner's own setting never changes).
Two of those keys, `deduplicate_sentences` and `use_i_plus_one_filter`, go only to a version that still needs them:
3.5 and 3.6 take them; 3.7 turns both off for every run itself (`sentence-rules-off`, Z-4) and takes them only as
false. So they're sent only when `features` doesn't say the rules are off already and the version is 3.6 or older; a
refusal naming them is answered by the caller writing the file again without them, once (a build between the two,
am-upstream D1).

What Anki Miner 3.7 adds is used only where `version`'s `features` names it (08-zero: a name, never a version number):
`bold-target` (Z-5): the target bolded in the card's sentence, `bold_target_in_sentence` in `config`; `word-from-line`
(Z-2): a named word its line holds but Anki Miner's own reading doesn't is made from that line, so each word goes as
one entry, with the word as the line writes it (`surface`) and its reading (`word_requests`); `dry-run` (Z-7): a
top-level `dry_run` that reports what the run would make, with no media, no Anki and no lock.
"""
import json
import math
import os
import re
import time
import unicodedata

SCHEMA = 1
MAX_BYTES = 8 * 1024 * 1024
RUN_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
# A job's run file is written twice, seconds apart (the pick's, then the batch's), so the second replace can land on a
# file another program is still reading (a virus check: [WinError 32], once in every eleven jobs of a timed mine) —
# waited out as the library store's replace is (`library_store.REPLACE_BACKOFF`), 1.55 s at most, then the error
REPLACE_BACKOFF = (0.05, 0.1, 0.2, 0.4, 0.8)
TAG_PREFIX = "surasura::connect::"
# Michi-NS (Q5 ✅ Sonic 2026-10-31): on every card mined from a subtitle Anki Miner made from the episode's audio
# (`no_subs`, the record's verdict "transcribed"): a misheard word can happen, so the learner can find and check them
FROM_AUDIO_TAG = "surasura::from-audio"
NAME_TAG = "surasura::name"     # on every card of a name (G1.3), added after mining: Anki Miner tags by episode
# Laptop round 8 #50 (LF4-3 = A, Sonic: "the show title it came from, and … the show that it's targeted for"): the show a
# card was mined from (fixed: Connect's run file, with the job's tag) and the show it is ordered for (Junban's, moving
# with the order: `modules/junban/show_tags.py`). Anki's tags are whitespace-separated: `show_slug` makes one tag.
# TAGS-118 (OPEN-FOR-SONIC 118, Sonic 2026-11-28; the names PROVISIONAL): clearer names, and the sentence's own
# episode as a tag — `first-met` the episode the card was first made from (written at mining, never changed; it
# replaces `from` and Swap's `surasura::learned::`), `sentence` the episode its sentence is from now (written at mining,
# rewritten by each in-place Swap, put back by its Undo), `up-next` Junban's label (it replaces `for`). The old names
# are read only by the one-time rename (`tag_names`) and by readers of cards it hasn't reached yet.
FIRST_MET_PREFIX = "Surasura::first-met::"
SENTENCE_PREFIX = "Surasura::sentence::"
UP_NEXT_PREFIX = "Surasura::up-next::"
FROM_PREFIX = "Surasura::from::"            # before TAGS-118
FOR_PREFIX = "Surasura::for::"              # before TAGS-118
LEARNED_PREFIX = "surasura::learned::"      # before TAGS-118 (Swap's, decision 15)

# The keys `config` may hold (Anki Miner 3.5.0 `cli/api/settings.py` ALLOWED_OVERLAY_KEYS; 3.7.0 adds the bold, and
# takes the two sentence keys only as false)
CONFIG_KEYS = frozenset((
    "anki_deck_name", "anki_note_type", "anki_fields", "card_type", "card_type_marker_fields",
    "allow_duplicate_cards", "merge_incomplete_cues", "max_parallel_workers", "min_frequency_rank",
    "max_frequency_rank", "use_blacklist", "use_whitelist", "max_sentence_duration_seconds", "max_sentence_chars",
    "exclude_hiragana_only_words", "exclude_katakana_only_words", "deduplicate_sentences", "use_i_plus_one_filter",
    "bold_target_in_sentence"))
RUN_KEYS = frozenset(("schema", "run_dir", "profile", "language", "config", "episodes", "dry_run", "sentence_only"))
SENTENCE_KEYS = ("deduplicate_sentences", "use_i_plus_one_filter")

# The names in Anki Miner's `features` (API.md "version") the run file acts on
SENTENCE_RENDER = "sentence-render"             # render only the sentence side of a swap
SENTENCE_RULES_OFF = "sentence-rules-off"       # Z-4: the two sentence keys are no longer needed
BOLD_TARGET = "bold-target"                     # Z-5: `bold_target_in_sentence` in config
WORD_FROM_LINE = "word-from-line"               # Z-2: a named word made from its line; `surface`, `reading`
DRY_RUN = "dry-run"                             # Z-7: `dry_run` in the run file
READING = "reading"                             # Z-9 (round 2): an episode naming `reading_file`; `unit_index`
AUDIO = "audio-episodes"                        # Z-16 (round 2, 3.11): an episode naming `audio_file`

# IS:271–275: every filter off. `use_whitelist` stays the profile's own: before Z-1 the "Surasura" profile's whitelist
# is how the named words pass his name lists (N10, P1.5-14); from 3.7 every named word is whitelisted, any profile.
FILTERS_OFF = {
    "min_frequency_rank": 0, "max_frequency_rank": 0,
    "use_blacklist": False,
    "exclude_hiragana_only_words": False, "exclude_katakana_only_words": False,
    "max_sentence_duration_seconds": 0, "max_sentence_chars": 0,
    "allow_duplicate_cards": False,
}


# Zh-C (2026-11-12, CLAUDE.md §1): Anki Miner reads a Chinese card's word aloud with Google Translate's text-to-speech
# by default (3.12.0 `languages/zh/audio.py`: the word goes to Google). Surasura asks for it only while
# `connect_zh_word_audio` is on; Japanese keeps Anki Miner's own word audio (Google off there by its default)
WORD_AUDIO_ROLE = "expression_audio"
GOOGLE_WORD_AUDIO = {"zh": "connect_zh_word_audio"}


def word_audio_on(settings, language):
    """May this run's cards carry their word's audio? Always for a language whose word audio sends nothing to Google
    (Japanese); Chinese only while `connect_zh_word_audio` is on (off by default)."""
    key = GOOGLE_WORD_AUDIO.get(language)
    return key is None or (settings or {}).get(key) is True


class RunFileError(ValueError):
    """A run file Anki Miner would refuse: never written."""


def version_tuple(app):
    """'3.6.0' -> (3, 6, 0); a version that can't be read -> None."""
    parts = re.findall(r"\d+", str(app or ""))[:3]
    return tuple(int(p) for p in parts) if parts else None


def sends_sentence_keys(app, features=()):
    """Does a run file for Anki Miner `app` (with `features`) carry the two sentence keys as false (§ above)?"""
    if SENTENCE_RULES_OFF in (features or ()):
        return False
    version = version_tuple(app)
    return version is not None and version[:2] <= (3, 6)


# Z-26 (Michi-AM13's F2, Sonic's yes): Anki Miner 3.13.0 takes `line_skip` on a word — the card's lines whose text its
# Sentence leaves out, their time kept in the clip (3.13.0 `cli/api/files.py` `parse_skip`). It names no feature for
# it, and 3.12 refuses a word with an unknown key (`BAD_RUN_FILE`): sent only to the version that takes it
LINE_SKIP_FROM = (3, 13, 0)


def sends_line_skip(app):
    """Does Anki Miner `app` take a word's `line_skip` (3.13.0 or newer; a version that can't be read: no)?"""
    version = version_tuple(app)
    return version is not None and (version + (0, 0, 0))[:3] >= LINE_SKIP_FROM


def config(mapping, app, features=(), sentence_keys=None, word_audio=True, workers=None, quiet=False):
    """The run's `config`: every filter off, and the deck, note type and fields `mapping` names (fields.Mapping); the
    target bolded in its sentence where Anki Miner takes that (Z-5, 08-zero: sent per run; Junban and Backfill read
    the bold, K56). `sentence_keys` overrides the version's rule (the caller's one retry without them). `word_audio`
    False (`word_audio_on`): the word-audio field sent unmapped — Anki Miner fetches a word's audio only into a mapped
    one (3.12.0 `services/expression_audio_fetcher.py`), so nothing is asked of Google (Zh-C). `workers` (Michi-LP,
    `power.clip_cuts`): how many clips Anki Miner cuts at once in this run (`max_parallel_workers`; None: the
    profile's own). `quiet` (BOOK-CARD): the run cuts no sound (a book or a text): under the profile's audio card it
    makes the sentence card (`card_type`; "" for a note type with none: `fields.Mapping.quiet_mark`), this run only —
    every other card type, and a run with sound, sends none (the profile's own). CARD-BUILD: a profile with no card
    type sends the audio card (`mapping.card_type`, `fields.DEFAULT_CARD`: set only once the note type holds its mark),
    this run only — the profile is never written."""
    out = dict(FILTERS_OFF)
    out.update(anki_deck_name=mapping.deck, anki_note_type=mapping.note_type, anki_fields=dict(mapping.fields))
    if not word_audio:
        out["anki_fields"][WORD_AUDIO_ROLE] = ""
    if sends_sentence_keys(app, features) if sentence_keys is None else sentence_keys:
        out.update(deduplicate_sentences=False, use_i_plus_one_filter=False)
    if BOLD_TARGET in (features or ()):
        out["bold_target_in_sentence"] = True
    if workers is not None:
        out["max_parallel_workers"] = int(workers)
    own = getattr(mapping, "card_type", None)          # CARD-BUILD: Surasura's default where the profile holds none
    if own:
        out["card_type"] = own
    mark = getattr(mapping, "quiet_mark", None)
    if quiet and mark is not None:
        from app.connect.fields import SENTENCE_CARD
        out["card_type"] = SENTENCE_CARD if mark else ""
    return out


def show_slug(title):
    """A show's title as one Anki tag's last part: in NFC (Anki keeps its tags so: a title from a macOS folder, in NFD,
    would never match its own label), whitespace runs to `_`, the hierarchy mark `::` to `:`, quotes off
    (`Hibike Euphonium 3` -> `Hibike_Euphonium_3`); "" for no title, or one that can't be written as UTF-8."""
    text = re.sub(r"\s+", "_", unicodedata.normalize("NFC", str(title or "")).strip()).replace('"', "")
    while "::" in text:
        text = text.replace("::", ":")
    text = text.strip(":_")
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:          # round 2 B8: a name holding a lone surrogate (NTFS) is no tag: none, never a refusal
        return ""
    return text


def source_tag(prefix, title, place=None):
    """TAGS-118: `<prefix><show>::s<season>e<episode>` — the show as `show_slug` writes it, the episode as Connect
    places it in its show (`library.part_of`: `s01e02`, `s01e12.5`); `<prefix><show>` alone for no place (a book, a
    channel's video, a special); "" for no title (no tag, never a wrong one)."""
    slug = show_slug(title)
    if not slug:
        return ""
    if not place:
        return prefix + slug
    season, number = place
    number = f"{int(number):02d}" if float(number).is_integer() else str(number)
    return f"{prefix}{slug}::s{int(season):02d}e{number}"


def card_tags(title, place=None):
    """TAGS-118: a card's two source tags as it is made — (first-met, sentence), both naming the episode its sentence
    is cut from (`source_tag`); () for no title."""
    first = source_tag(FIRST_MET_PREFIX, title, place)
    return (first, SENTENCE_PREFIX + first[len(FIRST_MET_PREFIX):]) if first else ()


def show_of_tags(tags):
    """TAGS-118: the show (its slug, case folded) a card's sentence is from by its tags: its `sentence` tag's, else its
    `first-met` tag's, else the old `from` tag's (a card the rename hasn't reached); None for none."""
    folded = [unicodedata.normalize("NFC", str(t)).casefold() for t in tags or ()]
    for prefix in (SENTENCE_PREFIX, FIRST_MET_PREFIX, FROM_PREFIX):
        p = prefix.casefold()
        got = next((t[len(p):] for t in folded if t.startswith(p) and len(t) > len(p)), None)
        if got is not None:
            return got.split("::", 1)[0]
    return None


def job_tag(job):
    """The tag on every note one job makes: `surasura::connect::<job>` (HC-B2: its cards are counted by it)."""
    return TAG_PREFIX + job


def from_line(features=()):
    """Does this Anki Miner make a named word from its line (Z-2, `word-from-line`)?"""
    return WORD_FROM_LINE in (features or ())


def entries(word, features=()):
    """The names one picked word goes as. Before Z-2: its card front, and Surasura's Word when pick added it (IS:235;
    the Word finds the card the front misses, else comes back `duplicate` or `not_found`). Once Anki Miner makes a
    word from its line: the card front alone. A second name could be made from the same line as a second card of the
    same word (recorded on 3.7.0: とき made from its line, and 時, the Word, found inside 時間 on the same line), and
    the front with the word as written reaches what the Word did (pick names a form Anki Miner folds, 行ける, by its
    lemma: `pick.card_front`)."""
    return list(word["sent"][:1]) if from_line(features) else list(word["sent"])


def word_requests(words, features=(), book=False, app=None):
    """The run file's `words` for picked words (pick.pick's): each name `entries` gives, with the line's start in
    seconds and its expansion, always sent (IS:260). Where Anki Miner makes a word from its line (Z-2), the entry also
    carries the word as this line writes it (`surface`, when it differs: 借り for 借りる, a set phrase's own words), and,
    for a word Anki Miner may not find by itself (pick's `predicted_class`: a set phrase, a word only Surasura joins, a
    kana-only word, a name, grammar, a word read as the dictionary reads it: かじ), the reading its card front is said with here (`front_reading`: hiragana, as Anki
    Miner writes readings), so a word made from its line is Surasura's word. 3.7 puts an entry's reading on a word it
    finds itself too, over its own reading and the fixes it makes to UniDic's (仏 ほとけ, not ふつ): so a word it is
    expected to find goes without one.

    `book` (Z-9, a book or a text): each entry names its sentence (`line_text`, as Anki Miner's own unit writes it —
    pick's `named`, the only way it cuts the card to it —, else as `cues.reading` does) and,
    only when the pick knows it, the unit Anki Miner numbers it by (`unit_index`, from Z-19's unit list: never
    guessed) — no time and no expansion (Zero's smaller version takes `line_text` alone).

    `app` (Anki Miner's `version`): a subtitle line's card names the copies inside it (pick's `line_skip`, Z-26) only
    for 3.13.0 or newer (`sends_line_skip`), and only when there is one."""
    out, made, skips = [], from_line(features), sends_line_skip(app)
    for word in words:
        for name in entries(word, features):
            if book:
                entry = {"word": name, "line_text": word.get("named") or word["line_text"]}    # (CARD-SENT)
                if isinstance(word.get("unit_index"), int) and not isinstance(word["unit_index"], bool):
                    entry["unit_index"] = word["unit_index"]
            else:
                entry = {"word": name, "line_start": float(word["line_start"]),
                         "line_expansion": [int(n) for n in word["line_expansion"]]}
                if skips and word.get("line_skip"):
                    entry["line_skip"] = [int(n) for n in word["line_skip"]]
            if made:
                surface, reading = word.get("surface"), word.get("front_reading")
                if surface and surface.strip() and surface != name:
                    entry["surface"] = surface
                if reading and reading.strip() and word.get("predicted_class"):
                    entry["reading"] = reading
            out.append(entry)
    return out


EXPORT = "settings-export.json"     # the profile's settings export in a job's run folder (`verbs._anki_miner_setup`)
# what a card front may hold where its line's spelling holds a character the profile's filter takes out: the same
# character, or the long-vowel mark the tagger reads a wave dash as (`analyzer.tagger_text`: ぐぐ～っと is ぐぐーっと)
_FRONT_FOR_CUT = "ー〜～~"


def line_filter(export):
    """The subtitle filter Anki Miner cleans every line with before it looks for a word (its profile's *Remove
    speaker names, sound effects and music notes*: `use_subtitle_regex_filter` and `subtitle_regex_filter`, read from
    the settings `export`), compiled — or None: the filter is off, its pattern empty or invalid, or it replaces what it
    matches with text (`subtitle_regex_replacement`: a cut can't be read off a line it rewrites, so nothing is
    guessed)."""
    settings = export.get("settings") if isinstance(export, dict) else None
    if not isinstance(settings, dict) or settings.get("use_subtitle_regex_filter") is not True:
        return None
    pattern = settings.get("subtitle_regex_filter")
    if not isinstance(pattern, str) or not pattern or settings.get("subtitle_regex_replacement") not in (None, ""):
        return None
    try:
        return re.compile(pattern)
    except (re.error, OverflowError, RecursionError):   # a repeat too large or nesting too deep: invalid all the same
        return None


def read_line_filter(run_dir):
    """`line_filter` of the settings export in `run_dir` (`EXPORT`), or None when there is none to read."""
    try:
        with open(os.path.join(run_dir, EXPORT), encoding="utf-8") as f:
            return line_filter(json.load(f))
    except (OSError, ValueError):
        return None


def through_filter(words, pattern):
    """Picked words (pick's shape) as Anki Miner will find them on their lines once its subtitle filter (`pattern`,
    `line_filter`'s; None: as they are) has cleaned the lines: a word whose spelling on its line (`surface`) holds
    characters the filter takes out goes without them — its spelling, its card front (`sent`) and its front's reading
    (`front_reading`) — so Anki Miner finds the word its line now says. A tester's ぐぐ～っと (Overlord III 11): the
    filter takes the ～ out (`(?<!\\d)[～〜]+`), the line reads ぐぐっと, and ぐぐーっと, sent as it was, was not found (no
    card: the swap waited for another sentence). A front or reading is cut only where it lines up with the spelling
    character for character (`_FRONT_FOR_CUT`); else it goes as it was. Surasura's own word (`word`, `reading`) is
    never changed: the outcome is still that word's."""
    if pattern is None:
        return list(words)
    return [_through(word, pattern) for word in words]


def _through(word, pattern):
    line, surface = word.get("line_text"), word.get("surface")
    if not isinstance(line, str) or not isinstance(surface, str) or not surface:
        return word
    at = line.find(surface)
    if at < 0:
        return word
    gone = set()
    for match in pattern.finditer(line):
        gone.update(range(match.start(), match.end()))
    cut = {i - at for i in gone if at <= i < at + len(surface)}
    if not cut:
        return word
    kept = "".join(c for i, c in enumerate(surface) if i not in cut)
    if not kept.strip():
        return word                     # the filter takes the whole word out: nothing on the line to find
    out = dict(word, surface=kept)

    def drop(text):
        if not isinstance(text, str) or len(text) != len(surface) or any(
                text[i] != surface[i] and text[i] not in _FRONT_FOR_CUT for i in cut):
            return text
        return "".join(c for i, c in enumerate(text) if i not in cut)
    if isinstance(word.get("sent"), list):
        out["sent"] = [drop(name) for name in word["sent"]]
    if word.get("front_reading"):
        out["front_reading"] = drop(word["front_reading"])
    return out


_CLOZE = re.compile(r"\{\{(c\d+::)", re.IGNORECASE)


def no_cloze(text):
    """Michi-RM3: text Surasura itself puts in a card (the Source's names) with an Anki cloze mark (`{{c1::`) broken
    by a zero-width space — on a note type that isn't Cloze, Anki refuses the whole note for one (AnkiConnect's
    *cannot create note for unknown reason*, proven on DevTest). Shown the same; anything else as it is."""
    return _CLOZE.sub("{\u200b{\\1", text) if isinstance(text, str) else text


TIE_S = 0.005       # two Dialogue events this close at their start are one start to Anki Miner's `line_start`


def _fold(text):
    """NFKC with every whitespace run removed: how Anki Miner compares a `line_text` with a line (API.md)."""
    return "".join(unicodedata.normalize("NFKC", text or "").split())


def _events(subtitle, language):
    """[(start s, its Text as the file writes it)] of an .ass / .ssa file's Dialogue events, in the file's order."""
    from app import cues, path_utils
    out, events, text_i, start_i = [], False, 9, 1
    for line in path_utils.read_text(subtitle, language).split("\n"):
        line = line.strip()
        if line.startswith("[") and line.endswith("]"):
            events = line == "[Events]"
        elif events and line.startswith("Format:"):
            fields = [f.strip() for f in line[7:].split(",")]
            if "Text" in fields and "Start" in fields:
                text_i, start_i = fields.index("Text"), fields.index("Start")
        elif events and line.startswith("Dialogue:"):
            parts = line[len("Dialogue:"):].split(",", text_i)
            start = cues._ass_time(parts[start_i]) if len(parts) > text_i else None
            if start is not None and parts[text_i].strip():
                out.append((cues.seconds(start), parts[text_i]))
    return out


def named_by_text(subtitle, words, features=(), language=None):
    """AM-FIX (2026-11-23): `words` (the run file's entries), each named by its event's own text where its line's
    start can't name it. A two-line caption written as two Dialogue events with one start (SubsPlease's) is one cue
    to Surasura (`cues.read`) and two lines to Anki Miner, whose `line_start` names the earlier of a tie (API.md, "A
    word"; 3.13 `cli/api/lines.py` `nearest_line`): a word on the later one came back `not_found` (FS-R: ~a third of
    an episode's lines). Such an entry goes with `line_text` (that event's Text as written: Anki Miner names the
    first line holding it, compared after its own cleaning) instead of `line_start` — only for an Anki Miner that
    makes a word from its line (Z-2, `word-from-line`: it takes `line_text` on a subtitle's word), and only when no
    earlier event holds that text too (the first line holding it is this one). Anything else as it is; a file that
    can't be read changes nothing."""
    if not from_line(features) or not str(subtitle or "").lower().endswith((".ass", ".ssa")) \
            or not any(w.get("line_start") is not None for w in words):
        return words
    try:
        events = _events(subtitle, language)
    except (OSError, ValueError, IndexError):      # (IndexError: a Format line naming Start after Text)
        return words
    from app import analyzer
    folded = [_fold(analyzer.ass_dialogue_text(text, language or "ja")) for _start, text in events]
    out = []
    for w in words:
        at = w.get("line_start")
        tied = [i for i, (start, _text) in enumerate(events) if at is not None and abs(start - at) <= TIE_S]
        wanted = [_fold(x) for x in (w.get("surface"), w.get("word")) if _fold(x)] if len(tied) > 1 else []
        holder = next((i for want in wanted for i in tied if want in folded[i]), None)
        if holder is not None and holder != tied[0] and not any(folded[holder] in f for f in folded[:holder]):
            w = {k: v for k, v in w.items() if k != "line_start"}
            w["line_text"] = events[holder][1].strip()
        out.append(w)
    return out



# CONNECT-28 s3: Anki Miner parses and filters every line of each episode it is handed before it looks for the named
# words (3.13 `orchestration/episode_processor.py` phases 1-2): ~0.9 s an episode, ~9 s of a Best call's 10 other
# episodes for their 1-14 words. Their copy keeps the lines near a named one only.
NEAR_S = 30.0       # Anki Miner's longest merged sentence (3.13 `services/cue_merge.py` MAX_MERGED_SECONDS)
NEAR_ROWS = 2       # events kept past a named line's expansion on each side, in the file's order
_SRT_TIMING = re.compile(r"(\d+):(\d{1,2}):(\d{1,2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{1,2}):(\d{1,2})[,.](\d{1,3})")
_MARKUP = re.compile(r"\{[^}]*\}|\\[nNh]|</?[A-Za-z][^<>]*>")
_ASS_TIME = re.compile(r"^\s*(\d+):(\d{1,2}):(\d{1,2})(?:[.,](\d{1,3}))?\s*$")
_OKURIGANA = re.compile(r"[\u3041-\u309f]+$")     # a word's trailing hiragana: 食べる's べる, 美しい's しい


def _clock(h, m, s, frac):
    return int(h) * 3600 + int(m) * 60 + int(s) + (int(frac.ljust(3, "0")) / 1000.0 if frac else 0.0)


def _units(lines, srt):
    """Each cue of a subtitle's `lines` (split at "\n", each as the file writes it) -> [(first line, last line + 1,
    start s, end s, its Text as written)], in the file's order: an .srt's blocks (a block from its number row, if any,
    to the next block's), an .ass / .ssa's Dialogue and Comment events (Text None for a Comment). Everything else
    (the header, the styles, a blank row before the first block) belongs to no cue."""
    out = []
    if srt:
        at = [i for i, line in enumerate(lines) if _SRT_TIMING.search(line)]
        starts = [i - 1 if i and lines[i - 1].strip().isdigit() else i for i in at]
        for n, (i, first) in enumerate(zip(at, starts)):
            m = _SRT_TIMING.search(lines[i])
            out.append((first, starts[n + 1] if n + 1 < len(at) else len(lines), _clock(*m.groups()[:4]),
                        _clock(*m.groups()[4:]), "\n".join(lines[i + 1:starts[n + 1] if n + 1 < len(at) else None])))
        return out
    events, fields = False, None
    for i, line in enumerate(lines):
        bare = line.strip()
        if bare.startswith("[") and bare.endswith("]"):
            events = bare == "[Events]"
        elif events and bare.startswith("Format:"):
            fields = [f.strip() for f in bare[7:].split(",")]
        elif events and fields and bare.startswith(("Dialogue:", "Comment:")):
            if not {"Start", "End", "Text"} <= set(fields):
                raise ValueError("an [Events] Format without Start, End and Text")
            parts = bare.split(":", 1)[1].split(",", len(fields) - 1)
            if len(parts) < len(fields):
                raise ValueError(f"an event that can't be read: {bare[:60]!r}")
            a, b = (_ASS_TIME.match(parts[fields.index(k)]) for k in ("Start", "End"))
            if a is None or b is None:
                raise ValueError(f"an event that can't be read: {bare[:60]!r}")
            text = parts[fields.index("Text")] if bare.startswith("Dialogue:") else None
            out.append((i, i + 1, _clock(*a.groups()), _clock(*b.groups()), text))
    return out


def near_lines(subtitle, words, folder, tight=False):
    """CONNECT-28 s3: the subtitle a Best sentence's other episode (`anki_miner.mine_batch`'s `more`) is sent -> its
    path: a copy in `folder` (its own name, its own bytes: encoding, BOM, line ends) holding only the cues near a line
    `words` (that episode's run file entries, named by `episode`) name — every cue within NEAR_S of it (any merge
    Anki Miner can make of it, ties at one start included) and NEAR_ROWS past its `line_expansion` in the file's
    order — and the first cue writing a word (its `surface` or `word`): Anki Miner makes an episode's cards in the
    order their words first appear in the file it is handed (3.13 `strict_card_order`, on by default), so the new
    cards' order and their media files' names stay the same. Each kept cue as the file writes it, every other line
    (header, styles) kept. Anki Miner then reads the same lines at the same times for every named word, so it names,
    merges and cuts the same: the same cards. Named
    on the whole file first (`named_by_text`), so a `line_text` names the first event holding it there too. `subtitle`
    itself (sent whole, as before: slower, never another card) when anything is unsure: an entry naming no line by its
    `line_start` or `line_text` (Anki Miner then chooses among the whole episode's lines), a `line_text` no event
    writes, a file that isn't an .ass / .ssa / .srt in UTF-8, one that can't be read or written, or nothing to leave
    out.

    `tight` (KOTOBA-33, a word handed its line apart: `pick.first_spelling`): only each named line, the lines its
    `line_expansion` adds and the cues its time overlaps (a tie at one start) — no line before or after them, nor the
    first one writing the word: Anki Miner then meets no other spelling of the word before its own."""
    srt = str(subtitle).lower().endswith(".srt")
    if not (srt or str(subtitle).lower().endswith((".ass", ".ssa"))) or not words:
        return subtitle
    try:
        with open(subtitle, "rb") as f:
            data = f.read()
        bom = data.startswith(b"\xef\xbb\xbf")
        lines = data[3 if bom else 0:].decode("utf-8").split("\n")
        units = _units(lines, srt)
    except (OSError, UnicodeError, ValueError):
        return subtitle
    cues = [u for u in units if u[4] is not None]
    if not cues:
        return subtitle
    # (each cue's text without its markup, as Anki Miner reads it; a sung line too — a Generate's reader drops those)
    shown = [_fold(_MARKUP.sub("", c[4].replace("\r", ""))) for c in cues]
    keep, rows = set(), 0 if tight else NEAR_ROWS
    try:
        for w in words:
            forms = [f for f in (_fold(w.get("surface")), _fold(w.get("word"))) if f]
            first = None if tight else next((i for i, text in enumerate(shown) if any(f in text for f in forms)), None)
            if first is not None:
                keep.add(first)
            # Anki Miner orders by the first line its tokenizer reads the word on, inflected too (`mined_form`: 食べた
            # for 食べる): a word led by a kanji keeps every line writing its stem (the word without its trailing
            # hiragana, in every form it inflects to) up to its first exact form
            stem = "" if tight else _OKURIGANA.sub("", _fold(w.get("word")) or "")
            if stem and stem != _fold(w.get("word")):
                keep.update(i for i, text in enumerate(shown[:len(shown) if first is None else first]) if stem in text)
            if w.get("line_start") is not None:
                at = float(w["line_start"])
                named = min(range(len(cues)), key=lambda i: abs(cues[i][2] - at))  # vet: ok — one pass a word (1-14)
            elif w.get("line_text") is not None and not srt:
                text = w["line_text"].strip()
                named = next((i for i, c in enumerate(cues) if c[4].strip() == text), None)  # vet: ok — one a word
                if named is None:
                    return subtitle
            else:
                return subtitle
            before, after = (list(w.get("line_expansion") or ()) + [0, 0])[:2]
            start, end = cues[named][2], cues[named][3]
            keep.update(i for i, c in enumerate(cues) if ((c[2] == start or c[3] > start and c[2] < end) if tight
                                                           else (c[3] >= start - NEAR_S and c[2] <= end + NEAR_S)))
            keep.add(named)                 # the named line itself, whatever its length or expansion
            keep.update(range(max(0, named - int(before) - rows), min(len(cues), named + int(after) + rows + 1)))
    except (TypeError, ValueError, AttributeError):      # an entry this can't read: the whole file, as before
        return subtitle
    drop = {line for i, c in enumerate(cues) if i not in keep for line in range(c[0], c[1])}
    drop.update(line for u in units if u[4] is None for line in range(u[0], u[1]))     # (a Comment: no line to Anki Miner)
    if not drop:
        return subtitle
    dest = os.path.join(folder, os.path.basename(subtitle))
    if os.path.abspath(dest) == os.path.abspath(subtitle):
        return subtitle
    tmp = f"{dest}.{os.getpid()}.tmp"
    try:
        os.makedirs(folder, exist_ok=True)
        with open(tmp, "wb") as f:
            f.write((b"\xef\xbb\xbf" if bom else b"")
                    + "\n".join(line for i, line in enumerate(lines) if i not in drop).encode("utf-8"))
        return replace_held(tmp, dest)
    except (OSError, ValueError):
        try:
            os.remove(tmp)
        except OSError:
            pass
        return subtitle

def episode(run_id, video, subtitle, words, tags="", subtitle_offset=0.0, audio=False, names=None, features=(),
            language=None):
    """One episode of a run: its video and subtitle (absolute paths), the words, the job's tags, and the subtitle's
    offset from the fit check (0 until tsubasa's check is wired, P2.4) — always sent (IS:269). `audio` (Z-16): `video`
    is an audio file (`audio_file`, the clips cut from it), and the cards' Source names it as a video's does —
    `<its folder> — <its name>` (`series_name_override`: Anki Miner's own series for audio, `Audio`, names no show,
    so 順's one source-name rule couldn't tie the card to its file). `names` (Michi-YT): [folder, name] the Source
    names instead — an online title's video, fetched into Connect's own folder, carries its transcript's (each set
    only when it holds a letter). `features` (`version`'s) and `language`: a word on a caption's later event of one
    start is named by its text (`named_by_text`)."""
    out = {"run_id": run_id, ("audio_file" if audio else "video_file"): os.path.abspath(video),
           "subtitle_file": os.path.abspath(subtitle), "subtitle_offset": float(subtitle_offset), "tags": tags,
           "words": named_by_text(subtitle, list(words), features, language)}
    folder = os.path.basename(os.path.dirname(os.path.abspath(video))) if audio else ""
    if names:
        folder, name = (str(n or "") for n in names)
        if name.strip():
            out["episode_name_override"] = no_cloze(name)
    if folder.strip():
        out["series_name_override"] = no_cloze(folder)
    return out


def reading_episode(run_id, reading_file, words, tags=""):
    """One episode of a book or a text (Z-9): the reading source Surasura names (absolute path), the words (each by
    its sentence: `word_requests(..., book=True)`) and the job's tags. No video, subtitle or offset."""
    return {"run_id": run_id, "reading_file": os.path.abspath(reading_file), "tags": tags, "words": list(words)}


def build(run_dir, language, episodes, profile=None, run_config=None, dry_run=False):
    """The whole run file. `run_dir` must exist when Anki Miner reads it (write() makes it). No `profile`: Anki Miner's
    active one. `dry_run` (Z-7, only to a build naming `dry-run`): what the run would make; nothing is made."""
    data = {"schema": SCHEMA, "run_dir": os.path.abspath(run_dir), "language": language, "episodes": list(episodes)}
    if profile:
        data["profile"] = profile
    if run_config is not None:
        data["config"] = run_config
    if dry_run:
        data["dry_run"] = True
    return data


def check(data):
    """Raise RunFileError for what Anki Miner would refuse before it mines: a key it doesn't take, an empty word
    list, a run id it can't name a folder by, two episodes with one id, a time that isn't a finite number of 0 or
    more, an empty `surface`, `reading` or `line_text` (3.7.0), a `dry_run` that isn't true or false, and any string
    holding an unpaired surrogate (3.6.0)."""
    unknown = set(data) - RUN_KEYS
    if unknown:
        raise RunFileError(f"the run file has unknown keys: {sorted(unknown)}")
    for flag in ("dry_run", "sentence_only"):
        if flag in data and not isinstance(data[flag], bool):
            raise RunFileError(f"{flag} must be true or false")
    if "config" in data:
        if not isinstance(data["config"], dict):
            raise RunFileError("config must be an object")
        bad = set(data["config"]) - CONFIG_KEYS
        if bad:
            raise RunFileError(f"config has keys Anki Miner doesn't take: {sorted(bad)}")
    episodes = data.get("episodes")
    if not isinstance(episodes, list) or not episodes:
        raise RunFileError("a run file names at least one episode")
    ids = [e.get("run_id") for e in episodes]
    if len(set(ids)) != len(ids):
        raise RunFileError("two episodes share a run_id")
    for e in episodes:
        if not isinstance(e.get("run_id"), str) or not RUN_ID.fullmatch(e["run_id"]):
            raise RunFileError(f"a run_id may hold only letters, digits, - and _ (at most 64): {e.get('run_id')!r}")
        if not e.get("words"):
            raise RunFileError(f"episode {e['run_id']} names no word (there is no 'all')")
        for w in e["words"]:
            start = w.get("line_start")
            if start is not None and (isinstance(start, bool) or not isinstance(start, (int, float))
                                      or not math.isfinite(start) or start < 0):
                raise RunFileError(f"line_start must be a finite number of 0 or more: {start!r}")
            if not str(w.get("word", "")).strip():
                raise RunFileError("a word is empty")
            unit = w.get("unit_index")
            if "unit_index" in w and (isinstance(unit, bool) or not isinstance(unit, int) or unit < 0):
                raise RunFileError(f"unit_index must be a whole number of 0 or more: {unit!r}")
            for key in ("surface", "reading", "line_text"):
                if key in w and (not isinstance(w[key], str) or not w[key].strip()):
                    raise RunFileError(f"a word's {key} is empty")
    _strings(data)


def _strings(value, where="run file"):
    if isinstance(value, str):
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise RunFileError(f"{where} holds an unpaired surrogate: {value!r}") from None
    elif isinstance(value, dict):
        for key, item in value.items():
            _strings(key, where)
            _strings(item, f"{where}.{key}")
    elif isinstance(value, list):
        for item in value:
            _strings(item, where)


def write(path, data):
    """Check `data`, then write it to `path` as strict UTF-8 without a BOM (K61), atomically (a temp file, then
    os.replace); the folders it names (`run_dir`, the file's own) are made. Returns the path. The replace is tried
    again while another program holds the file open (`REPLACE_BACKOFF`); still held after the last wait: the
    PermissionError, the file there before left as it was and no temp file behind."""
    check(data)
    raw = json.dumps(data, ensure_ascii=False, indent=1).encode("utf-8")      # strict: a surrogate raises above
    if len(raw) > MAX_BYTES:
        raise RunFileError(f"the run file would be {len(raw)} bytes; Anki Miner reads at most {MAX_BYTES}")
    os.makedirs(data["run_dir"], exist_ok=True)
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    return replace_held(tmp, path)


def replace_held(tmp, path):
    """os.replace(tmp, path), tried again while another program holds `path` open (a virus check reading a file just
    written: `REPLACE_BACKOFF`) -> `path`. Still held after the last wait: the PermissionError, the file there before
    left as it was and `tmp` removed. The run file's write and a subtitle's cleaned copy (`caption_clean.copy_for`)."""
    for wait in REPLACE_BACKOFF + (None,):
        try:
            os.replace(tmp, path)
            return path
        except PermissionError:
            if wait is None:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise
            time.sleep(wait)


def without_sentence_keys(data):
    """`data` with the two sentence keys taken out of its config (the caller's one retry after a refusal)."""
    out = dict(data)
    if isinstance(out.get("config"), dict):
        out["config"] = {k: v for k, v in out["config"].items() if k not in SENTENCE_KEYS}
    return out
