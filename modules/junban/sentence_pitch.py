# SPDX-License-Identifier: GPL-3.0-or-later
"""Every word of a card's sentence in its pitch colour, for Backfill (`junban_sentence_pitch`: "sentence").

Why Surasura colours it at all: the sentence's colours live in SentenceFurigana, and whoever writes that field first
wins. The AJT Japanese add-on colours it, but only as a note is added with no Anki window in front, and only into an
empty field; it leaves a word with two possible accents grey. Once the field holds plain readings (Surasura's own fill,
Anki Miner's mapping) every tool treats it as filled, and the card shows one word's colour or none.

- `words(text, tagger, copy)`: the words of a sentence whose accent is known. An accent is never guessed: a name, a
  word the dictionary lacks, a particle and a compound no source holds whole stay plain (a compound's own accent is not
  its pieces': 文化祭 is no 文化). From UniDic's `aType` (unidic-lite, already shipped), then the learner's own Kanjium
  copy where they have one (`app/own_dicts.kanjium`; read, never shipped).
- `colour(value, tagger, copy, own)`: the field with a span round each of those words. It only ever ADDS spans: a colour
  that is there stays, and `adds_only` proves it before the value is handed out — the added spans taken out again, it
  is the old value character for character, or the old value is what comes back.

The span is the shape AJT writes and its card script reads back: the class, `pitch` as KANA:pattern (a bare pattern
makes that script fail on the word), the exact `style` text the Lapis layout matches to pick its own shade. A format,
written from scratch: no code and no data of AJT's.

Standard library and the tagger handed in (fugashi), like `readings`.
"""
import html
import re
from collections import namedtuple

from modules.junban import readings

# A word of the sentence with a known accent: where it stands (`end` past the auxiliaries it takes in: 落ち + た), the
# dictionary form's accent and kana, and how these very characters are said (hiragana) for that accent to be theirs
Word = namedtuple("Word", "start end accent kana said")
_Token = namedtuple("_Token", "surface start end unknown pos1 pos2 pos3 form kana base_kana base accent lemma")

# The noun before these keeps its own accent (先生 in 先生たち): the two are no compound
_KEEPS_HEAD = frozenset(("さん", "ちゃん", "くん", "君", "様", "さま", "達", "たち", "ら", "等", "共", "ども"))
# Verbs that only help the one before them (食べている, 来てくれる): plain there; 為る always
_HELPERS = frozenset(("居る", "有る", "為る", "呉れる", "下さる", "仕舞う", "置く", "見る", "行く", "来る", "貰う", "頂く",
                      "御座る", "成る", "遣る", "上げる", "得る"))
_CRY_MORAE = 3                  # a cry shorter than this (え, おい) has no accent worth a colour


def _tokens(tagger, text):
    """The tagger's words with where each stands in `text` — read at once (fugashi reuses a node after the next call)."""
    out, cursor = [], 0
    for node in tagger(text):
        start = text.find(node.surface, cursor) if node.surface else -1
        if start < 0:
            continue
        cursor = start + len(node.surface)
        read = lambda name: readings._feature(node, name)
        out.append(_Token(node.surface, start, cursor, bool(getattr(node, "is_unk", False)), read("pos1"), read("pos2"),
                          read("pos3"), read("cForm"), read("kana"), read("kanaBase"), read("orthBase"), read("aType"),
                          read("lemma")))
    return out


def _first(positions):
    """The first accent of a source's positions — UniDic's `1,0`, Kanjium's `(副)0,(名)3` — or None."""
    found = re.search(r"\d+", re.sub(r"\([^)]*\)", "", positions or ""))
    return int(found.group()) if found else None


def _said(tokens):
    """How the characters of `tokens` are read: a kanji word by the tagger, a kana one as written."""
    return readings.hiragana("".join(t.kana if readings._KANJI.search(t.surface) else t.surface for t in tokens))


def _run_end(tokens, at):
    """Where the compound that starts at `at` ends (`at` + 1: one word): nouns, numerals, prefixes and suffixes side
    by side, or two verbs (慣れ切る)."""
    beside = lambda i: i < len(tokens) and tokens[i].start == tokens[i - 1].end
    head, end = tokens[at], at + 1
    if head.pos1 in ("名詞", "接頭辞", "形状詞"):
        while (beside(end) and not tokens[end].unknown
               and (tokens[end].pos1 in ("名詞", "接尾辞") or tokens[end - 1].pos1 == "接頭辞")):
            word = tokens[end]
            if word.surface in _KEEPS_HEAD or word.lemma in _KEEPS_HEAD:
                break
            if tokens[end - 1].pos3 == "副詞可能" and word.pos1 != "接尾辞":
                break                                   # a time word, then another word: 昨日駅で, 毎日冒険に
            end += 1
    elif head.pos1 == "動詞":
        while beside(end) and tokens[end].pos1 == "動詞" and tokens[end].pos2 == "非自立可能" \
                and tokens[end - 1].form == "連用形-一般":
            end += 1
    return end


def _tail(tokens, end):
    """The end of a word's span: a verb or an adjective takes in the auxiliaries after it, never だ / です."""
    if tokens[end - 1].pos1 in ("動詞", "形容詞"):
        while (end < len(tokens) and tokens[end].start == tokens[end - 1].end and tokens[end].pos1 == "助動詞"
               and tokens[end].lemma not in ("だ", "です")):
            end += 1
    return end


def _torn(tokens, at, end):
    """Is `tokens[at:end]` a piece of a kanji word the dictionary lacks (犍陀多: 多 beside two unknowns)?"""
    kanji = readings._KANJI
    before, after = tokens[at - 1] if at else None, tokens[end] if end < len(tokens) else None
    return bool(before and before.unknown and before.end == tokens[at].start and kanji.search(before.surface[-1])
                and kanji.match(tokens[at].surface)
                or after and after.unknown and after.start == tokens[end - 1].end and kanji.match(after.surface)
                and kanji.search(tokens[end - 1].surface[-1]))


def _compound(run, copy):
    """A compound's (accent, kana, its own reading in the sentence) from the learner's copy, which must hold the whole
    word; else None: its pieces are never coloured. A noun the copy reads one way only is that word even where the
    tagger, reading its pieces apart, says it another way (三日: さんにち for みっか) — the field's own reading decides."""
    verb = run[-1].pos1 == "動詞"
    held = copy.get("".join(t.surface for t in run[:-1]) + (run[-1].base if verb else run[-1].surface)) or {}
    kana = readings.hiragana("".join(t.kana for t in run[:-1]) + (run[-1].base_kana if verb else run[-1].kana))
    said = _said(run)
    if kana not in held:
        if verb or len(held) != 1:
            return None
        kana = said = next(iter(held))
    accent = _first(held[kana])
    return None if accent is None else (accent, kana, said)


def _one(token, copy):
    """One word's (accent, kana) by its dictionary form: UniDic first (right more often), then the learner's copy."""
    kana = token.base_kana or token.kana
    if not kana:
        return None
    accent = _first(token.accent) if readings._DIGITS.fullmatch(token.accent) else None
    if accent is None:
        accent = _first((copy.get(token.base or token.surface) or {}).get(readings.hiragana(kana)))
    return None if accent is None else (accent, kana)


def _helps(tokens, at):
    """Is this verb one that only helps the word before it (ている, てくれる, 勉強する)?"""
    verb = tokens[at]
    if verb.pos1 != "動詞" or verb.pos2 != "非自立可能" or verb.lemma not in _HELPERS:
        return False
    before = tokens[at - 1] if at and tokens[at - 1].end == verb.start else None
    return verb.lemma == "為る" or bool(before and (before.surface in ("て", "で") or before.pos1 == "助動詞"
                                                    or before.form.startswith("連用形")))


def words(text, tagger, copy=None):
    """The words of `text` (plain, no markup) whose accent is known -> [Word], in order, never overlapping.
    `copy`: the learner's Kanjium copy, `{word: {hiragana reading: positions}}`."""
    copy, tokens, out, at = copy or {}, _tokens(tagger, text), [], 0
    while at < len(tokens):
        token, end = tokens[at], at + 1
        if not token.unknown and (token.pos1 == "接頭辞" or token.pos1 not in readings.NO_PITCH_POS1
                                  or token.pos1 == "感動詞" and readings.morae(token.kana) >= _CRY_MORAE):
            end = _run_end(tokens, at)
            found = None
            if _torn(tokens, at, end):
                pass
            elif end > at + 1:
                found = _compound(tokens[at:end], copy)
            elif token.pos1 != "接頭辞" and token.pos2 != readings.NAME_POS2 and not _helps(tokens, at):
                found = _one(token, copy)
            if found:
                last = _tail(tokens, end)
                said = found[2] + _said(tokens[end:last]) if len(found) == 3 else _said(tokens[at:last])
                out.append(Word(token.start, tokens[last - 1].end, found[0], found[1], said))
        at = end
    return out


# --------------------------------------------------------------------------- #
# The field
# --------------------------------------------------------------------------- #
# The exact text the Lapis layout matches: never another spelling of the same colour. 起伏 (kifuku) only ever comes
# from the card's own PitchCategories
STYLES = {"heiban": "color: #3366CC;", "atamadaka": "color: red;", "nakadaka": "color: #eb8500;",
          "odaka": "color: green;", "kifuku": "color: purple;"}
GREY = "#5f5f5f"                # AJT's "more than one accent": the layout draws it as plain text
_CATEGORIES = {"平板": "heiban", "頭高": "atamadaka", "中高": "nakadaka", "尾高": "odaka", "起伏": "kifuku"}
_PIECES = re.compile(r"<[^<>]*>|&#?\w+;|\[[^\[\]<>]*\]|.", re.S)
_COLOUR = re.compile(r"""(?<![\w-])color\s*[:=]\s*["']?\s*([^;"'\s>]+)|\bpt-[hanok]\b""", re.I)
_ADDED = re.compile(r'<span class="ajt__word_info"(?: pitch="[^"<>]*")? style="color: [#\w]+;">([^<]+)</span>')
_HOLDERS = frozenset(("span", "font", "b", "strong", "i", "em", "u", "div", "p"))      # tags a colour can sit on
_BOLD = re.compile(r"<(/?)b\b[^>]*>", re.I)


class _Piece:
    """One piece of the field: a tag, a reading `[…]`, the space before a reading's kanji, or a character."""
    __slots__ = ("kind", "raw", "text", "coloured", "bold", "ruby")

    def __init__(self, kind, raw, text, coloured, bold):
        self.kind, self.raw, self.text, self.coloured, self.bold = kind, raw, text, coloured, bold
        self.ruby = None                # a character under a reading: that reading's place among the pieces


def _is_coloured(tag):
    """Does `tag` colour what is in it — anyone's colour, a Migaku-era `pt-h` class too — but AJT's grey?"""
    found = _COLOUR.search(tag)
    return bool(found) and (found.group(1) or "").lower() != GREY


def _parse(value):
    """The field as pieces: `漢字[かんじ]` read as Anki's furigana filter reads it, the reading over the run since the
    last space or tag. A bracket is never the sentence's text, over a kanji or not."""
    pieces, inside, bold = [], {}, 0        # inside: tag name -> its open tags, each "does it colour?"
    for match in _PIECES.finditer(value):
        raw = match.group()
        if raw[0] == "<" and len(raw) > 1:
            name = re.match(r"</?\s*(\w*)", raw).group(1).lower()
            if name in _HOLDERS:
                held = inside.setdefault(name, [])
                if raw[1] != "/":
                    held.append(_is_coloured(raw))
                elif held:
                    held.pop()
            mark = _BOLD.fullmatch(raw)
            if mark:
                bold = max(0, bold - 1) if mark.group(1) else bold + 1
            pieces.append(_Piece("tag", raw, "", False, False))
            continue
        piece = _Piece("text", raw, html.unescape(raw), any(map(any, inside.values())), bold > 0)
        if raw[0] == "[" and len(raw) > 1:
            piece.kind, piece.text = "reading", ""
            at = len(pieces) - 1
            while at >= 0 and pieces[at].kind == "text" and pieces[at].raw != " ":
                pieces[at].ruby = len(pieces)
                at -= 1
            if 0 <= at < len(pieces) - 1 and pieces[at].kind == "text":
                pieces[at].kind, pieces[at].text = "space", ""      # Anki's own, not the sentence's
        pieces.append(piece)
    return pieces


def _reads(pieces, first, last):
    """The ways the field itself reads its pieces `first`..`last` (hiragana): AJT may write several (月[つき,げつ]).
    None: no reading there."""
    ways, at, any_reading = {""}, first, False
    while at <= last:
        piece = pieces[at]
        if piece.ruby is not None:
            over, any_reading = pieces[piece.ruby].raw[1:-1], True
            ways = {way + html.unescape(one).strip() for way in ways for one in re.split("[,、]", over)}
            at = piece.ruby
        elif piece.kind == "text":
            ways = {way + piece.text for way in ways}
        at += 1
    return {readings.hiragana(way) for way in ways} if any_reading else None


def own_accent(categories, position, reading):
    """The card's own word, as its front shows it -> (pattern, accent or None), or None: its PitchCategories (romaji
    or 平板 …), else its PitchPosition's first number over the reading's morae."""
    numbers = re.search(r"\d+", re.sub(r"<[^<>]*>", "", position or ""))
    accent = int(numbers.group()) if numbers else None
    first = re.split("[,、]", re.sub(r"<[^<>]*>", "", categories or ""))[0].strip().lower()
    named = _CATEGORIES.get(first, first)
    if named in STYLES:
        return named, accent
    count = readings.morae(reading or "")
    return (readings.pattern(accent, count), accent) if accent is not None and count else None


def _open(pattern, accent, kana):
    """The span's opening tag. `pitch` is what AJT's card script draws its pop-up from: KANA:pattern, a nakadaka with
    where it falls; left out when that isn't known (the script then shows none)."""
    said = "".join(chr(ord(ch) + 0x60) if "ぁ" <= ch <= "ゖ" else ch for ch in kana)
    if pattern in ("nakadaka", "kifuku"):
        falls = accent is not None and 1 <= accent <= readings.morae(kana)
        said = f"{said}:{pattern}-{accent}" if falls else ""
    else:
        said = f"{said}:{pattern}"
    pitch = f' pitch="{html.escape(said)}"' if said else ""
    return f'<span class="ajt__word_info"{pitch} style="{STYLES[pattern]}">'


def adds_only(before, after):
    """Is `after` exactly `before` with colour spans of ours round some of its words? Every span `before` doesn't hold
    at that place is taken out again; what is left must be `before`, character for character."""
    out, at, length = [], 0, 0
    for match in _ADDED.finditer(after):
        out.append(after[at:match.start()])
        length += match.start() - at
        kept = match.group() if before.startswith(match.group(), length) else match.group(1)
        out.append(kept)
        length += len(kept)
        at = match.end()
    out.append(after[at:])
    return "".join(out) == before


def is_coloured(value):
    """Does `value` hold a colour span of the shape written here?"""
    return bool(_ADDED.search(value or ""))


def colour(value, tagger, copy=None, own=None):
    """`value` (a SentenceFurigana, or a sentence with no readings) with each word of known accent in its colour, or
    `value` itself when there is nothing to add. A word already coloured is left alone; one the field reads another way
    than the accent's own reading is left plain. `own` (`own_accent`): what the bold word wears, as its front does."""
    if not value or "<ruby" in value.lower():       # HTML ruby (not Anki's brackets): its readings would read as text
        return value
    pieces = _parse(value)
    if any(piece.raw == "[" for piece in pieces):   # a bracket never closed, or with markup inside: where Anki sees a
        return value                                # reading there can't be told, and a span could change it
    plain, places = [], []                          # the sentence, and the piece each of its characters came from
    for at, piece in enumerate(pieces):
        plain.append(piece.text)
        places.extend([at] * len(piece.text))
    opens, closes = {}, set()
    for word in words("".join(plain), tagger, copy):
        first, last = places[word.start], places[word.end - 1]
        if any(piece.coloured for piece in pieces[first:last + 1]):
            continue
        ruby = pieces[first].ruby
        if ruby is not None and word.start and pieces[places[word.start - 1]].ruby == ruby:
            continue                                # it starts inside a reading's kanji: the reading is not cut
        ruby = pieces[last].ruby
        if ruby is not None:
            if word.end < len(places) and pieces[places[word.end]].ruby == ruby:
                continue                            # it ends inside one
            last = ruby
        reads = _reads(pieces, first, last)
        if reads is not None and word.said not in reads:
            continue                                # another word's accent: 明日 read あす
        accent, kana = word.accent, readings.hiragana(word.kana)
        pattern = readings.pattern(accent, readings.morae(kana))
        if own and any(piece.bold for piece in pieces[first:last + 1]) and own[0] != pattern:
            pattern, accent = own
        if first and pieces[first - 1].kind == "space":
            first -= 1                              # inside the span, as AJT writes it: the reading's own space
        start = None
        for at in range(first, last + 2):           # a span never crosses a tag: one on each side
            text = at <= last and pieces[at].kind != "tag"
            if text and start is None:
                start = at
            elif not text and start is not None:
                opens[start] = _open(pattern, accent, kana)
                closes.add(at - 1)
                start = None
    if not opens:
        return value
    out = []
    for at, piece in enumerate(pieces):
        out.append(opens.get(at, ""))
        out.append(piece.raw)
        if at in closes:
            out.append("</span>")
    new = "".join(out)
    return new if adds_only(value, new) else value
