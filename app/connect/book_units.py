"""What a book's or a text's card will really hold (CARD-SENT): Anki Miner's units of the file it is handed, and the
piece of one a sentence's card is cut to.

Surasura names a sentence (`line_text`). Anki Miner finds the unit holding it with spaces and letter forms ignored, but
cuts the unit to it only when the unit holds it **exactly**, as whole sentences (3.13 `cli/api/runs.py`
`cut_at_named_lines`): one space off, and the card takes the whole unit — a 「…」 speech with every sentence in it. So
the sentence is named by the unit's own letters (`Card.named`), which it cuts; and where it can't cut (a piece of a
sentence; an Anki Miner before 3.13) `Card.before` / `after` say how much more the card holds, for `pick` to count its
new words over that.

Mirrors Anki Miner 3.14's `services/reading` (`epub_source._walk_body`, `sentence_splitter.split_sentences`), Japanese
and Chinese: follow it when that changes. Read only; the EPUB's own documents only (Hon's `hrefs`).
"""
import bisect
from collections import namedtuple
import html
import logging
import re
import unicodedata

log = logging.getLogger(__name__)

CUTS_FROM = (3, 13, 0)              # the first Anki Miner that cuts a unit to the sentence named (its #148)
SAMPLE = 40                         # lines looked up to tell whether these units are the text's (`fits`)

# named: the sentence as its unit writes it; before / after: the letters the card holds around it (0, 0: it alone);
# led: the dots the sentence starts with that Anki Miner can't put on its card (`Units.card`, put back by `led_in`)
Card = namedtuple("Card", "named before after size led", defaults=("",))

_SKIP = frozenset(("script", "style", "head", "rt", "rp", "img"))
_BLOCKS = frozenset(("p", "div", "h1", "h2", "h3", "h4", "h5", "h6", "li", "blockquote", "section", "article", "td", "th",
                     "figure", "figcaption", "dt", "dd", "pre", "tr", "caption"))
_WRAP = re.compile(r"[ \t]*\n[ \t]*")
_TAGS = re.compile(r"<[^>]+>")
_RUBY = re.compile(r"\[[^\]]*\]")                           # a furigana field's readings: 職人[しょくにん]
_WRAPPED = re.compile(r"(?:\s*<(?:span|div)\b[^>]*>)*")      # what Anki Miner puts around a whole sentence, never its bold
_ENDS = frozenset("。｡！？!?‼⁉⁇⁈")
_RUN = _ENDS | frozenset("…‥．")
_LEADS = "…‥． \u3000"                # what a sentence may be led in by that Anki Miner gives to the one before it
_OPEN = {"ja": "「｢『（〔［｛〈《【([{｟〝", "zh": "「｢『（〔［｛〈《【([{｟〝“‘"}
_CLOSE = {"ja": "」｣』）〕］｝〉》】)]}｠〟", "zh": "」｣』）〕］｝〉》】)]}｠〟”’"}


def letters(text):
    """How many letters and digits `text` holds (as `lineup.clean` keeps them)."""
    from app.connect import lineup
    return len(lineup.clean(text))


def _paragraphs(body):
    """A document's paragraphs as Anki Miner walks them: ended by a block or a <br>, a source line wrap joined."""
    from app.extract import _local
    out, held = [], []

    def flush():
        text = _WRAP.sub("", "".join(held)).lstrip()
        held.clear()
        if text:
            out.append(text)

    def visit(el):
        name = _local(el)
        if name == "br":
            flush()
        if not name or name == "br" or name in _SKIP:
            return
        if name in _BLOCKS:
            flush()
        held.append(el.text or "")
        for child in el:
            visit(child)
            held.append(child.tail or "")
        if name in _BLOCKS:
            flush()
    visit(body)
    flush()
    return out


def _ends(run, digits):
    """Does a run of sentence marks end a sentence: a 。！？, or a ． alone (not a decimal point: `digits`)?"""
    return any(ch in _ENDS for ch in run) or (
        not digits and any(len(dots) == 1 for dots in re.findall("．+", run)))


def split(text, opens="", closes=""):
    """Anki Miner's sentences of a paragraph: ended by a run of marks outside every paired bracket."""
    paired, stack = set(), []
    for i, ch in enumerate(text):
        if ch in opens:
            stack.append(i)
        elif ch in closes and stack:
            paired.add(stack.pop())
    out, start, depth, i = [], 0, 0, 0
    while i < len(text):
        ch = text[i]
        if ch in opens:
            depth += i in paired
        elif ch in closes:
            depth = max(0, depth - 1)
        elif depth == 0 and ch in _RUN:
            j = i
            while j < len(text) and text[j] in _RUN:
                j += 1
            run = text[i:j]
            if _ends(run, run == "．" and text[i - 1:i].isdigit() and text[j:j + 1].isdigit()):
                out.append(text[start:j])
                start = j
            i = j
            continue
        i += 1
    return [s for s in (piece.strip() for piece in out + [text[start:]]) if s]


def _fold(text, skip=()):
    """(`text` with letter forms and spaces ignored, each kept character's place in it)."""
    out, places = [], []
    for i, ch in enumerate(text):
        if i not in skip:
            for c in unicodedata.normalize("NFKC", ch):
                if not c.isspace():
                    out.append(c)
                    places.append(i)
    return "".join(out), places


def _readings(text, language):
    """The places of `text` a reading in parentheses fills, which Surasura's sentence leaves out (鍛冶（かじ）)."""
    from app import analyzer
    found = analyzer._PAREN_READING_RES.get(analyzer.paren_readings()) if language == "ja" else None
    return {i for m in found.finditer(text) for i in range(*m.span())} if found else ()


class Units:
    """Anki Miner's units of `paragraphs`; `cuts`: whether it cuts one to the sentence named."""

    def __init__(self, paragraphs, language, cuts=True):
        self.language, self.cuts = language, cuts
        self._read = {}                     # a unit -> `_unit`'s reading of it (a long speech is asked for each sentence)
        self.texts = [s for p in paragraphs for s in split(p, _OPEN[language], _CLOSE[language])]
        folded = [_fold(text, _readings(text, language))[0] for text in self.texts]
        self._joined, self._starts, at = "\0".join(folded), [], 0
        for text in folded:
            self._starts.append(at)
            at += len(text) + 1

    def card(self, line):
        """The `Card` made of the sentence `line`; None when no unit holds it (Anki Miner then cuts the card from
        wherever the word comes first). One led in by dots (……職人を呼べ。) is named without them where only that is cut
        whole: Anki Miner ends the sentence before at its marks, these dots included. `led` keeps them."""
        got, bare = self._card(line), line.lstrip(_LEADS)
        if bare != line and (got is None or got.before or got.after):
            cut = self._card(bare)
            if cut is not None and not (cut.before or cut.after):
                return cut._replace(led=line[:len(line) - len(bare)])
        return got

    def _card(self, line):
        want = _fold(line)[0]
        at = self._joined.find(want) if want else -1
        if at < 0:
            return None
        k = bisect.bisect_right(self._starts, at) - 1
        text, at = self.texts[k], at - self._starts[k]
        places, starts, ends = self._unit(k)
        lo, hi = places[at], places[at + len(want) - 1] + 1
        named = text[lo:hi]
        if (lo, hi) == (0, len(text)) or (self.cuts and text.find(named) == lo and lo in starts and hi in ends):
            return Card(named, 0, 0, len(named))
        return Card(named, letters(text[:lo]), letters(text[hi:]), len(text))

    def _unit(self, k):
        """Unit `k` read once -> (each folded letter's place in it, the places its sentences start at, ... end at),
        brackets aside: whole sentences are the only piece Anki Miner cuts out."""
        if k in self._read:
            return self._read[k]
        text = self.texts[k]
        opens, closes, starts, ends, at = _OPEN[self.language], _CLOSE[self.language], set(), set(), 0
        for sentence in split(text):
            start = text.index(sentence, at)
            at = start + len(sentence)
            starts |= {start, at - len(sentence.lstrip(opens))}
            ends |= {at, start + len(sentence.rstrip(closes))}
        self._read[k] = (_fold(text, _readings(text, self.language))[1], starts, ends)
        return self._read[k]

    def fits(self, lines):
        """Are these the units of the text `lines` come from (half of a sample found, or more)?"""
        lines = [line for line in lines if letters(line)]
        sample = lines[::max(1, len(lines) // SAMPLE)]
        return bool(sample) and 2 * sum(self.card(line) is not None for line in sample) >= len(sample)


def led_in(value, led, line):
    """A card's sentence field `value` with the dots its sentence `line` starts with (`led`) put back in front of its text,
    inside the span Anki Miner may hold it in; None when it needs none: they are there, or the field says something else
    than the line (changed by hand, a longer cue)."""
    from app.connect import lineup
    text = html.unescape(_TAGS.sub("", value or ""))
    if not led or text.lstrip().startswith(led.strip()) or not letters(line) or \
            lineup.clean(line) not in (lineup.clean(text), lineup.clean(_RUBY.sub("", text))):
        return None
    at = _WRAPPED.match(value).end()
    return value[:at] + led + value[at:]


def led_fields(values, names, led, line):
    """`led_in` over a note's sentence fields `names` ({field: value} in `values`) -> {field: its value now}, those that
    change."""
    out = {name: led_in(values.get(name), led, line) for name in names if name}
    return {name: value for name, value in out.items() if value is not None}


def of(path, language, hrefs=None, app=None):
    """The `Units` of the file Anki Miner (`app`, its version) reads: an EPUB's documents (`hrefs`, a part's; else all)
    or a text's lines. None when it can't be read: the card is then taken to hold its sentence, as before."""
    from app.connect import runfile
    if language not in _OPEN:
        return None
    try:
        if str(path).lower().endswith(".epub"):
            import zipfile
            from app import extract
            if not hrefs:
                hrefs = [doc.href for doc in extract.epub_documents(path, texts=False)[0] or ()]
            paragraphs = []
            with zipfile.ZipFile(path) as zf:
                for href in hrefs:
                    body = extract._body(extract._member(zf, href) or b"")[0]
                    paragraphs += _paragraphs(body) if body is not None else []
        else:
            from app import analyzer, path_utils
            text = path_utils.read_text(str(path), language)
            if language == "ja":
                text = analyzer._RUBY_RE.sub("", analyzer._RUBY_BASE_RE.sub(r"\1", analyzer._AOZORA_NOTE_RE.sub("", text)))
            paragraphs = [line.strip() for line in text.splitlines() if line.strip()]
        version = runfile.version_tuple(app)
        return Units(paragraphs, language, cuts=version is None or version >= CUTS_FROM)
    except Exception as e:
        log.info("Connect: a book's units couldn't be read (%s: %s)", type(e).__name__, e)
        return None
