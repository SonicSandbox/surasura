"""A subtitle's cues with their times, and the words in each (P1.3, the Integration Spec §4.3).

The analyzer reads a subtitle as one text and drops its times; Connect needs both — which line a word was said on,
and when — to tell Anki Miner the line to cut a card from. This reads them, by the analyzer's own rules:

- `read(path, language)` -> [Cue]: an .srt's cues and an .ass / .ssa file's Dialogue events in the file's order,
  each with its start and end (milliseconds, as the file writes them) and its text as speech — cleaned exactly as a
  Generate cleans it (`clean_subtitle_text`, `ass_dialogue_text`). A cue holding none of the language's script (an
  English line, a ♪～) is kept but not `counted`, as a Generate never reads it: Anki Miner counts it as a line, so a
  card's lines around one are counted as Anki Miner counts them. A line shown again (the same text, its times
  touching the copy before: `analyzer.shown_again`, ENGINE_REVISION 40) is kept the same way, not counted, `repeats`
  naming its first copy — a Generate reads the line once, and the cues and their order stay the file's (Anki Miner
  indexes its own). Two units are kept (R05-C12): each Cue is the event Anki Miner cuts a card
  from, and `caption` numbers the caption window a Generate reads it in (an .srt's cue is its own; an .ass file's
  events on screen together in one colour are one, `analyzer._captions`). A sung line — karaoke timing, a song
  style (`song_lines.song_style`: OPJP, EDCN, 歌, Lyrics …, the style a Generate leaves a song out by), a ♪
  (`song_lines.noted`) — is kept and marked `sung`: a card is never cut from one.
- `tokens(cues, language)` -> [Token]: each cue's words, keyed as every caller keys them — Japanese through
  `JapaneseTokenizer` (so `join_affixes`, the library's name tables, sanitized lemmas), Chinese through
  `ChineseTokenizer` (`chinese_cut` / `chinese_word`, in the `script` asked for) — each with the index of the cue it
  was said in, and `written`: the word as the file writes it (Chinese read in another script is written in the
  file's own). A Japanese token also carries its tagger node (`node`: part of speech, a joined word's parts), for
  the callers that need more than the key.
- `timeline(path, language, script)` -> Timeline: a timed file's lines and where each starts in the text a Generate
  reads (a subtitle's `read` + `_text`; a video transcript's sidecar lines), and `Timeline.line(sentence)`: the
  (start, end) of the lines a report sentence is said in — the report's line times (E5.1, ✅ D2 2026-10-07), so the
  journey, a card and a clip name one line.

Standard library only (no pysrt): the times are read here, the text by the analyzer's own functions. Nothing is
written. Haya's E2.2, Connect's pick (`app/connect/pick.py`) and the report (`static_html_generator.AnchorFinder`)
read it.
"""
import bisect
import json
import os
import re
import unicodedata
from collections import namedtuple

from app import analyzer, plan_rules, song_lines, zh_script
from app.path_utils import SIDECAR_SUFFIX, read_text

# One subtitle line: `index` its place among the cues kept (file order), `start` / `end` milliseconds as the file
# writes them (no offset), `text` the line as speech, `caption` the caption window it belongs to, `sung` a line no
# card is cut from, `counted` whether a Generate reads it (an event in karaoke timing, a line with none of the
# language's script, a line shown again: it reads none), `repeats` the index of the cue a line shown again copies
# (None for every other cue), `speakers` its lines when they are two speakers' (`analyzer.speaker_lines`: each line
# opens with a dash) — the text a Generate reads closes each one (`analyzer.close_caption`) — else None.
Cue = namedtuple("Cue", "index start end text caption sung counted repeats speakers", defaults=(None, None))


class Cues(list):
    """`read`'s answer: the cues, and `joiner` — what a Generate puts between two captions of this file ("" for an
    .srt, " " for an .ass), so `tokens` reads the file's text exactly as a Generate does; `units`: a book's or a
    text's sentences (`reading`), not a subtitle's lines."""
    joiner = ""
    units = False
    formal = None       # (Japanese) 私 / 明日 where the file's own furigana gives the formal reading; None: not read
    clues = None        # (Japanese .srt) the file's own name clues, read as a Generate reads them (names.file_clues)

# One word said in a cue: the analyzer's key and spellings (lemma, reading, surface, orth), the index of its cue,
# the sentence it was read in (its text, as the tokenizer yields it), and (Japanese) the tagger's node it was read
# from (None for Chinese), and `written`, the word as the file itself writes it.
Token = namedtuple("Token", "lemma reading surface orth cue sentence node written")

SUBTITLES = (".srt", ".ass", ".ssa")

# SubRip: "00:00:02,419 --> 00:00:03,628" (a full stop is read as the comma is; hours may run past two digits;
# a player's position coordinates may follow).
_SRT_TIMING_RE = re.compile(r"(\d+):(\d{1,2}):(\d{1,2})[,.](\d{1,3})\s*-->\s*(\d+):(\d{1,2}):(\d{1,2})[,.](\d{1,3})")
# ASS / SSA: "0:00:02.42" (hundredths).
_ASS_TIME_RE = re.compile(r"(\d+):(\d{1,2}):(\d{1,2})(?:[.,](\d{1,3}))?$")


def _ms(hours, minutes, seconds, fraction):
    fraction = (fraction or "0").ljust(3, "0")[:3]
    return ((int(hours) * 60 + int(minutes)) * 60 + int(seconds)) * 1000 + int(fraction)


def seconds(ms):
    """A cue time in seconds, as Anki Miner's run file takes it (millisecond precision)."""
    return round(ms / 1000.0, 3)


def _sung(text):
    """A line carrying a song's mark (♪ ♫ ♬ …) — song_lines' own test, the one a Generate leaves songs out by."""
    return song_lines.noted(text)


def _srt(content, language, counts):
    """[(start, end, text, sung, colour, counted, speakers)] of an .srt: each cue's lines holding the language's
    script, cleaned and joined as extract_text joins them (and kept apart in `speakers` when they are two speakers')."""
    out = []
    for block in re.split(r"\n\s*\n", content.strip()):
        lines = block.split("\n")
        for at, line in enumerate(lines):
            timing = _SRT_TIMING_RE.search(line)
            if timing:
                break
        else:
            continue
        g = timing.groups()
        kept = [analyzer.clean_subtitle_text(line, language) for line in lines[at + 1:]
                if counts(line)]
        kept = [line for line in kept if line]
        text = analyzer._join_lines(kept, language)
        if text:
            speakers = kept if len(kept) >= 2 and analyzer.speaker_lines(lines[at + 1:]) else None
            out.append((_ms(*g[:4]), _ms(*g[4:]), text, _sung(text), None, True, speakers))
        else:                   # a line in another script (English, ♪～): no words, but one of the file's lines
            other = " ".join(t for t in (analyzer.clean_subtitle_text(line, language) for line in lines[at + 1:]) if t)
            if other:
                out.append((_ms(*g[:4]), _ms(*g[4:]), other, _sung(other), None, False, None))
    return out


def _ass_time(value):
    match = _ASS_TIME_RE.match(value.strip())
    if not match:
        return None
    return _ms(*match.groups())             # hundredths: "42" is 420 ms (analyzer.ass_ms reads them as a Generate does)


def _ass(content, language, counts):
    """[(start, end, text, sung, colour, counted, speakers)] of an .ass / .ssa file's Dialogue events, read as
    parse_ass reads them; a karaoke event (which a Generate drops) is kept, cleaned of its timing, and marked sung."""
    out, events, fields = [], False, None
    colours, colour_index = {}, 3
    text_index, start_index, end_index, style_index = 9, 1, 2, 3
    for line in content.split("\n"):
        line = line.strip()
        if not line:
            continue
        if line == "[Events]":
            events = True
            continue
        if line.startswith("[") and line.endswith("]"):
            events = False
            continue
        if events and line.startswith("Format:"):
            fields = [f.strip() for f in line[7:].split(",")]
            try:
                text_index = fields.index("Text")
                start_index, end_index = fields.index("Start"), fields.index("End")
                style_index = fields.index("Style")
            except ValueError:
                pass
            continue
        if not events:
            if line.startswith("Format:"):
                styles = [f.strip() for f in line[7:].split(",")]
                if "PrimaryColour" in styles:
                    colour_index = styles.index("PrimaryColour")
            elif line.startswith("Style:"):
                style = line[6:].split(",")
                if len(style) > colour_index:
                    colours[style[0].strip()] = analyzer._ass_colour_value(style[colour_index])
            continue
        if not line.startswith("Dialogue:"):
            continue
        parts = line[len("Dialogue:"):].split(",", text_index)
        if len(parts) <= text_index:
            continue
        raw, style = parts[text_index], parts[style_index].strip()
        start, end = _ass_time(parts[start_index]), _ass_time(parts[end_index])
        if start is None or end is None:
            continue
        karaoke = bool(analyzer._ASS_KARAOKE_RE.search(raw))
        kept, speakers = analyzer.ass_dialogue_lines(analyzer._ASS_BLOCK_RE.sub("", raw) if karaoke else raw,
                                                     language, counts)
        text = analyzer._join_lines(kept, language)
        counted = not karaoke
        if not text:            # a line in another script (a sign in English, ♪～): one of the file's lines all the same
            text = " ".join(analyzer._ASS_BREAK_RE.sub(" ", analyzer._ass_event_text(raw)).replace("\\h", " ").split())
            counted = False
        if text:
            colour = analyzer._ass_colour(raw, colours.get(style, ""), colours)
            out.append((start, end, text, karaoke or song_lines.song_style(style) or _sung(text), colour,
                        counted, speakers if counted else None))
    return out


def read(path, language="ja", clues=True):
    """The cues of the subtitle at `path` (.srt, .ass, .ssa), in the file's order: Cues. Read through
    `path_utils.read_text` (a BOM names the encoding, CRLF and LF alike); a file that isn't a subtitle, or holds no
    line in the language's script, has none. `clues=False`: without the file's own name clues (`Cues.clues` None) —
    for a reader of the times alone (`timeline`), which never tokenizes."""
    lower = str(path).lower()
    cues = Cues()
    if not lower.endswith(SUBTITLES):
        return cues
    content = read_text(path, language)
    srt = lower.endswith(".srt")
    if language == "ja":
        cues.formal = plan_rules.formal_words(content)
    if srt and language == "ja" and clues:
        from app import names
        cues.clues = names.file_clues(content)      # as extract_text reads them: the words are the token store's
    if not srt:                             # read as a Generate reads it: TV captions cleaned (ENGINE_REVISION 31)
        from app import caption_clean
        content = caption_clean.clean(content, arrows=False)     # arrows kept: "runs on", as a Generate reads
    cues.joiner = "" if srt else " "
    captions, screen, shown = 0, {}, None
    lines = (_srt if srt else _ass)(content, language, analyzer.counted_rows(content, language))
    # A line shown again: kept, as a Generate never reads it (shown_again — the rule extract_text and parse_ass read by)
    again = analyzer.shown_again([(start, end, text) if counted else None
                                  for start, end, text, _sung, _colour, counted, _speakers in lines])
    for (start, end, text, sung, colour, counted, speakers), first in zip(lines, again):
        counted = counted and first is None
        # .srt: every cue is its own caption. .ass: the events a Generate reads that are on screen together (one
        # timing) are one caption per colour, in the order each colour first shows (analyzer._captions); an event it
        # never reads (karaoke) is a caption of its own.
        if srt or not counted:      # (a karaoke event, a line in another script)
            caption, captions = captions, captions + 1
        else:
            if (start, end) != shown:
                screen, shown = {}, (start, end)
            if colour not in screen:
                screen[colour], captions = captions, captions + 1
            caption = screen[colour]
        cues.append(Cue(len(cues), start, end, text, caption, sung, counted, first, speakers))
    return cues


def reading(path, language="ja", script="asis", tokenizer=None):
    """A book's or a text's sentences as cues, and their words (Z-9: Anki Miner mines a reading source by each word's
    sentence, `line_text`) -> (Cues, [Token]). The file is read as a Generate reads it (`analyzer.extract_text`), each
    sentence the tokenizer yields one cue (no times: 0) whose text is the sentence as the file writes it, its ends'
    spaces out and its line breaks joined: with nothing, the indent after one out, a full-width space inside it kept
    (the tokenizer's sentence has already lost a half-width one: that sentence goes as the tokenizer gives it) —
    Japanese: Anki Miner's unit keeps a paragraph's inner spaces, and cuts a unit only around an exact sentence
    (Michi-BS, `pick.book_line`) — or with one space (Chinese). The Cues' `units` is True: a card is cut from its own
    sentence, never its neighbours (`pick.line_expansion`)."""
    if tokenizer is None:
        tokenizer = (analyzer.ChineseTokenizer(script=script) if language == "zh"
                     else analyzer.JapaneseTokenizer())
    facts = {}          # its own name clues too (Japanese), read as the token store reads them
    text = analyzer.extract_text(str(path), language, facts) or ""
    shown = zh_script.convert(text, getattr(tokenizer, "script", "asis")) if language == "zh" else text
    cues, out, last, cursor, said = Cues(), [], None, 0, 0
    cues.units = True
    cues.clues = facts.get("clues")
    for sentence, (lemma, reading_, surface, orth), node in _read(tokenizer, text, language, cues.clues):
        if sentence is not last:
            last = sentence
            found = shown.find(sentence, said) if sentence else -1
            written = text[found:found + len(sentence)] if found >= 0 else sentence
            said = found + len(sentence) if found >= 0 else said
            line = (re.sub(r"\s*\n\s*", "", written) if language == "ja" else re.sub(r"\s+", " ", written)).strip()
            cues.append(Cue(len(cues), 0, 0, line, len(cues), False, True))
            cursor = max(cursor, found) if found >= 0 else cursor
        found = shown.find(surface, cursor) if surface else -1
        at = cursor if found < 0 else found
        cursor = at + len(surface)
        out.append(Token(lemma, reading_, surface, orth, len(cues) - 1, sentence, node,
                         text[at:cursor] if found >= 0 else surface))
    return cues, out


def _text(cues, language):
    """The text a Generate reads from `cues` (extract_text / parse_ass: each caption closed, captions joined), and
    where each counted cue starts in it: (text, [(offset, cue index)])."""
    by_caption = {}
    for cue in cues:
        if cue.counted:
            by_caption.setdefault(cue.caption, []).append(cue)
    joiner = getattr(cues, "joiner", "")
    parts, starts, at = [], [], 0
    for caption in sorted(by_caption):
        members = by_caption[caption]
        closed = analyzer.close_caption([(cue.text, cue.speakers) for cue in members], language)
        if not closed:
            continue
        if parts and joiner:
            parts.append(joiner)
            at += len(joiner)
        inner = 0
        for cue in members:
            said = cue.speakers[0] if cue.speakers else cue.text       # two speakers: the first one's line
            found = closed.find(said, inner)
            if found < 0:       # its end changed in closing (an arrow taken off): find what is left of it
                found = closed.find(said.rstrip(analyzer._CUE_CONTINUATIONS).rstrip(), inner)
            found = inner if found < 0 else found
            starts.append((at + found, cue.index))
            inner = found
        parts.append(closed)
        at += len(closed)
    return "".join(parts), starts


_JAPANESE_SENTENCES = analyzer.JapaneseTokenizer.tokenize_sentences


class _Nodes(list):
    """The tokenizer's names= hook sees each line after joins and file-specific name clues."""

    def read_line(self, words):
        # A sound standing on its own is no token (analyzer § Sounds are no words).
        self.extend(node for node in words if node.__class__ is not analyzer.SoundNode)
        return ()                  # no name candidates to record in the token store


def _reread_nodes(tokenizer, text, clues):
    """Custom tokenizers need not accept the built-in tokenizer's names= hook."""
    joins = analyzer.affix_joins()
    work = None
    if clues:
        from app import names
        work = names.WorkNames(clues)
    nodes = _Nodes()
    for line in text.split("\n"):
        words = analyzer.join_affixes(tokenizer.tagger(line), joins, library=tokenizer.library)
        nodes.read_line(work.words(tokenizer, line, list(words), joins) if work is not None else words)
    return nodes


def _read(tokenizer, text, language, clues=None):
    """[(sentence, (lemma, reading, surface, orth), node)] of `text`, as the tokenizer reads it. Keep the Japanese
    grammar nodes during that same pass, then match surfaces in order as before."""
    tokenize = tokenizer.tokenize_sentences
    nodes = None
    if language == "ja" and getattr(tokenize, "__func__", None) is _JAPANESE_SENTENCES:
        nodes = _Nodes()
        sentences = tokenize(text, names=nodes, clues=clues)
    else:
        sentences = tokenize(text, clues=clues) if clues else tokenize(text)
    read = [(sentence, token) for sentence, sentence_tokens in sentences for token in sentence_tokens]
    if language != "ja":
        return [(sentence, token, None) for sentence, token in read]
    if nodes is None:
        nodes = _reread_nodes(tokenizer, text, clues)
    out, at = [], 0
    for sentence, token in read:
        node = None
        for j in range(at, len(nodes)):
            if nodes[j].surface == token[2]:
                node, at = nodes[j], j + 1
                break
        out.append((sentence, token, node))
    return out


def tokens(cues, language="ja", script="asis", tokenizer=None):
    """Every word said in `cues`, in the file's order: [Token]. The text is read exactly as a Generate reads the file
    (`_text`: the same captions, closed and joined the same way) by the analyzer's tokenizer (`tokenizer`, made here
    when None), so the words are the token store's for the same file; each word is then placed in the cue its text
    stands in. A cue a Generate never reads (karaoke) is read on its own. Japanese tokens also carry their node."""
    if tokenizer is None:
        tokenizer = (analyzer.ChineseTokenizer(script=script) if language == "zh"
                     else analyzer.JapaneseTokenizer())
    out = []
    text, starts = _text(cues, language)
    if starts:
        # Chinese words come out in the script asked for: look for them in the text so written (length-preserving)
        shown = zh_script.convert(text, getattr(tokenizer, "script", "asis")) if language == "zh" else text
        offsets, cursor = [offset for offset, _cue in starts], 0
        for sentence, (lemma, reading, surface, orth), node in _read(tokenizer, text, language, cues.clues):
            found = shown.find(surface, cursor) if surface else -1
            at = cursor if found < 0 else found
            cursor = at + len(surface)
            cue = starts[max(bisect.bisect_right(offsets, at) - 1, 0)][1]
            written = text[at:cursor] if found >= 0 else surface     # conversion keeps length: the file's own spelling
            out.append(Token(lemma, reading, surface, orth, cue, sentence, node, written))
    for cue in cues:
        if not cue.counted and cue.sung and cue.repeats is None:   # a song a Generate never reads (karaoke): its
                                                                     # words, to say they're only sung
            for sentence, (lemma, reading, surface, orth), node in _read(tokenizer, analyzer.close_cue(cue.text),
                                                                         language):
                out.append(Token(lemma, reading, surface, orth, cue.index, sentence, node, surface))
    out.sort(key=lambda token: token.cue)       # stable: each cue's words stay in the order said
    return out


_SPACE_RE = re.compile(r"\s+")             # str.isspace's characters (sre's Unicode \s is the same test)


def _squeezed(text):
    """`text` as a sentence is searched in it: no whitespace (a sentence as the tokenizer yields it holds none of the
    spaces between a subtitle's phrases or an .ass file's captions) and no invisible format character (a direction
    mark, a zero-width space: Unicode Cf). The spaces go in one pass; a character at a time only where one that
    isn't printable is left (a Cf character never is: `isprintable`), so nearly every line is read in C (J-RENDER:
    the first journey's ▶ times squeezed every subtitle a character at a time, 0.21 s of 2,016 files)."""
    text = _SPACE_RE.sub("", text)
    if text.isprintable():
        return text
    return "".join(ch for ch in text if unicodedata.category(ch) != "Cf")


class Timeline:
    """A timed file's lines and the text a Generate reads from it (`timeline`), kept as `line` needs it: the text
    squeezed (`_squeezed`), where each line starts in it (ascending) and that line's start and end (ms). `script`
    ("s" / "t"): a Chinese report's sentences are in that script, so they are looked for in the text so converted
    (length-preserving). `removed`: a pattern of what a Generate takes out of the text, left out of the search too (a
    video transcript's timestamps and sound cues: its text is the file's own)."""

    def __init__(self, cues=None, text="", starts=(), script="asis", language="ja", removed=None):
        cues = cues if cues is not None else Cues()
        if script in ("s", "t") and text:
            text = zh_script.convert(text, script)
        if removed is not None and starts:
            text = removed.sub(lambda m: " " * len(m.group()), text)       # blanked: every offset stays
        # A line shown again is said from its first copy's start to its last copy's end (SPEC card-lines rule 5: the
        # clip runs to the speech's end; a copy written later in the file may start before the line it copies)
        until = {}
        for cue in cues:
            if cue.repeats is not None:
                first = until.get(cue.repeats, (cues[cue.repeats].start, cues[cue.repeats].end))
                until[cue.repeats] = (min(first[0], cue.start), max(first[1], cue.end))
        # The squeezed text a piece at a time, between two lines' starts, noting where each line starts in it
        pieces, kept, self._lines, self._times, at = [], 0, [], [], 0
        for offset, cue in starts:
            piece = _squeezed(text[at:offset])
            pieces.append(piece)
            kept, at = kept + len(piece), max(at, offset)
            self._lines.append(kept)
            self._times.append(until.get(cue, (cues[cue].start, cues[cue].end)))
        pieces.append(_squeezed(text[at:]) if starts else "")
        self._squeezed = "".join(pieces)
        self._line_starts = set(self._lines)
        self._closers = frozenset(analyzer.LOGIC.get("sentence_boundaries", {}).get(language, "。｡．！？!?")) | {"。"}

    def _starts_sentence(self, at):
        """Does the character at `at` (in the squeezed text) start a sentence: the text's or a line's start, or after
        what ends one — a sentence end of the language's (`sentence_boundaries`), a closing bracket or quote, the 。 a
        Generate closes a caption with."""
        if at == 0 or at in self._line_starts:
            return True
        before = self._squeezed[at - 1]
        return before in self._closers or unicodedata.category(before) in ("Pe", "Pf")

    def _cue(self, at):
        """The line the character at `at` (in the squeezed text) is said in; None before the first (a transcript's
        title and header)."""
        i = bisect.bisect_right(self._lines, at) - 1
        return i if i >= 0 else None

    def around(self, sentence):
        """PLAY-PLACE: (the text, start, end) of the first place `sentence` stands as a sentence of its own in it, the
        text squeezed — what is written before and after it (`lineup.letters_beside`) — or None (only inside other
        words, or not in the text). A straight quote (") before it is left off, as the tokenizer leaves it off."""
        needle, text = _squeezed(sentence or ""), self._squeezed
        at = text.find(needle) if needle else -1
        while at >= 0:
            start, end = at, at + len(needle)
            while start and text[start - 1] in "\"'":
                start -= 1
            if (start < at or self._starts_sentence(at)) and (end == len(text) or self._starts_sentence(end)):
                return text, at, end
            at = text.find(needle, at + 1)
        return None

    def line(self, sentence):
        """(start, end) in milliseconds of the lines `sentence` is said in — its first line's start, its last line's
        end — or None (no timed lines, or the sentence isn't in the text). A sentence said more than once is its first
        time (as the pick takes the earliest of equal lines)."""
        found = self._found(sentence)
        first = None if found is None else self._cue(found[0])
        if first is None:
            return None
        start, _end = self._times[first]
        return start, max(self._times[self._cue(found[1])][1], start)

    def ends(self, sentence):
        """LINE-SOUND: where `sentence` starts and ends in the lines `line` finds it in -> ((the line's place in
        `starts`, the letters of it before the sentence), (the same of its last letter)), the text squeezed; None as
        `line`."""
        found = self._found(sentence)
        if found is None or self._cue(found[0]) is None:
            return None
        first, last = (self._cue(at) for at in found)
        return (first, found[0] - self._lines[first]), (last, found[1] - self._lines[last])

    def _found(self, sentence):
        """Where `sentence` stands in the squeezed text -> (its first letter's place, its last one's), or None."""
        needle = _squeezed(sentence or "")
        if not needle or not self._squeezed:
            return None
        found = self._squeezed.find(needle)
        if found < 0:
            return None
        # Where it is a sentence of its own, starting and ending one: a short one (うん｡, 大丈夫｡, うっ…) also stands
        # inside or at the start of longer ones said before it (そうかうん｡, うっ…うわああっ！). Where the tokenizer
        # keeps a ！ inside a sentence (はい！と言った: its quotation rule, which needs the tagger) a line ending there
        # can still be taken: the same words, said as a sentence by its punctuation.
        at = found
        while at >= 0 and not (self._starts_sentence(at) and (at + len(needle) == len(self._squeezed)
                                                              or self._starts_sentence(at + len(needle)))):
            at = self._squeezed.find(needle, at + 1)
        found = found if at < 0 else at
        return found, found + len(needle) - 1


def _transcript(path, language):
    """A video transcript's lines (a .txt the YouTube downloader wrote, its sidecar `<stem>.surasura.json` holding
    [[text, whole seconds]]): each found in the file in order — one cleaned otherwise than the file writes it is
    left out — from its second until the next line's. (Cues, file text, starts); none without a sidecar."""
    try:
        with open(os.path.splitext(str(path))[0] + SIDECAR_SUFFIX, "r", encoding="utf-8") as f:
            entries = json.load(f).get("cues") or []
        if not isinstance(entries, list):
            return Cues(), "", []
    except Exception:
        return Cues(), "", []
    try:
        text = read_text(path, language)
    except OSError:
        return Cues(), "", []
    body = analyzer.transcript_body(text)
    found, pos = [], 0 if body is None else len(text) - len(body)        # the lines are the body's, never the title
    for entry in entries:
        try:
            line, sec = entry[0], int(entry[1])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if not isinstance(line, str) or not line:
            continue            # a hand-edited or truncated sidecar never stops a report
        at = text.find(line, pos)
        if at == -1:
            continue
        found.append((at, sec * 1000, line))
        pos = at + len(line)
    cues = Cues()
    for n, (at, start, line) in enumerate(found):
        end = found[n + 1][1] if n + 1 < len(found) else start
        cues.append(Cue(n, start, max(end, start), line, n, False, True))
    return cues, text, [(at, n) for n, (at, _start, _line) in enumerate(found)]


def timeline(path, language="ja", script="asis"):
    """The timed lines of the file at `path` and the text a Generate reads from it: Timeline. A subtitle (.srt, .ass,
    .ssa): `read` and the text `tokens` reads (`_text`), so a sentence's lines are the cues Connect cuts a card from.
    A video transcript: its sidecar's lines (`_transcript`), searched without what a Generate takes out of it (its
    timestamps, sound cues, groups in parentheses: `analyzer.strip_text_conventions`). Anything else has none (every `line`
    is None)."""
    if str(path).lower().endswith(SUBTITLES):
        cues = read(path, language, clues=False)
        text, starts = _text(cues, language)
        return Timeline(cues, text, starts, script, language)
    cues, text, starts = _transcript(path, language)
    return Timeline(cues, text, starts, script, language, _transcript_removed())


def written(path, language="ja"):
    """PLAY-PLACE: a book's or a text's own text as a Generate reads it (`analyzer.extract_text`), a sentence starting
    at each of its rows: Timeline — with no times, for `around` alone. Raises OSError for a file that can't be read."""
    text = analyzer.extract_text(str(path), language) or ""
    rows, at = [], 0
    for row in text.split("\n"):
        rows.append((at, 0))
        at += len(row) + 1
    return Timeline(Cues([Cue(0, 0, 0, "", 0, False, True)]), text, rows, language=language)


_TRANSCRIPT_REMOVED = []


def _transcript_removed():
    """What a Generate takes out of a video transcript's text — its timestamps, the captions' sound cues, its groups in
    parentheses (`analyzer._TRANSCRIPT_GROUP_RE`), what the reader removes inside a line (`analyzer.REMOVED_INLINE`)
    — as one pattern, made once."""
    if not _TRANSCRIPT_REMOVED:
        _TRANSCRIPT_REMOVED.append(re.compile("|".join((analyzer._TRANSCRIPT_TIME_RE.pattern,
                                                        analyzer._SOUND_CUE_RE.pattern,
                                                        analyzer._TRANSCRIPT_GROUP_RE.pattern, analyzer.REMOVED_INLINE)),
                                              re.M))
    return _TRANSCRIPT_REMOVED[0]
