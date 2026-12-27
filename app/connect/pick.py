"""Which of one subtitle's words become cards, and the line each is cut from (P1.3 row 1.3.3; the Integration Spec
§4.2, Sonic's G0.3-2, IS-R2, P1.5-12 and G1.6-3).

Surasura chooses the words, Anki Miner makes the cards: every word is named, with the line Surasura picked — never
Anki Miner's own selection. Word identity is Surasura's: a word is its (lemma, reading), keyed by the analyzer's own
tokenizers (`app/cues.py`), and a word only Surasura joins is sent whole (IS-R2).

Which words (`settings_manager.mine_mode`: `list`, or `unknown` with *Cards for every new word* — Kantan-MO; `i1` only
by `surasura-cli pick --words`):
- `list`    — the episode's words on your Surasura list (the last Generate's), not known, with no card yet
- `unknown` — every word Surasura reads in the episode that you don't know (Surasura's reading, ✅ G0.3-6)
- `i1`      — only words with a line whose other words you all know
With *Your word list* choosing the language's words (`mine_mode` "word_list", WHITELIST WL-3), Connect's pick runs as
`unknown` with `allowed` the list's keys read live (`word_list.live`): a word added since the last Generate is sent
though it has no row yet, a word taken off is not though it has one.
Names follow Surasura's own setting (G1.3, Sonic: "based on their setting in surasura"): sent unless Ignore names
(`logic.ignore_names`) is on — a name being whatever `names.name_lemma` says — and each name sent is marked (`name`)
so its card is tagged `surasura::name` once made (`anki_miner.tag_names`). Grammar words — and a grammar expression's row (かもしれない, として:
`phrases.Phrase.grammar`) — are sent unless `connect_send_grammar` is off (✅ G0.3-2, G1.3). A word that already has a card — in
Anki now, or in the backlog of the last sync when Anki is closed — is never sent: Anki Miner cuts media before it
checks for a duplicate.

The line (IS:256–268, ✅ P1.5-12): never a sung line; a line no other word of this batch took, unless there is no
other; a line whose card holds no other new word first — before the score's order (CONNECT-IPLUS1, 2026-12-20); a
word with no such line is still returned, its `other_new` saying how many, and the runner never sends it (it waits
for an easier sentence: `runner._pick`); then one whose audio the subtitle gives no reason to doubt (`Around`:
nobody else's line and no song on screen while the card plays, a line said at a speaking pace — a preference only,
a word with no such line is still sent); then one whose card the 8 s cap doesn't cut (else the shortest card); a
written-out occurrence over a kana-only one; then the earliest. Its start goes as written (seconds, millisecond
precision), and `line_expansion` always — the lines Anki Miner adds (card lines, Sonic 2026-11-09): the next line is
taken while this one runs on, the line before only when it runs into this one, at most 2 each side (a line's copies counting as it), with gaps up to
2 s, and never past 8 s from the first line's start to the last's end (the word's own line is never cut). Whether a
Japanese line runs on is its grammar (`Lines.runs_on`: its last word, from the analyzer's own tokens), not its
punctuation; but a card the punctuation rule (`finished`: 。？！… or a closing bracket or quote ends a line) makes in
4.5 s or less stays as it is, two speakers and all ("a pass between 2 characters"). A line shown again straight after
itself (the same text, touching times; another speaker's line at either copy's time may sit between) counts as the
line it repeats, and the card runs to its last copy, so the clip ends with the speech. Chinese keeps the punctuation
rule, capped. Lines are counted as Anki Miner counts them: since 3.10.1 it drops a line holding none of the
language's script (an English sign, a ♪～). A copy inside a card, either language, is named in `line_skip` (offsets
from the word's line; the word's own line, else a line's first showing, is the one kept): Anki Miner 3.13 leaves its
text out of the Sentence and keeps its time in the clip, so the line reads once (Z-26; `runfile.word_requests` sends
it only to 3.13 or newer).

A book's or a text's line (Z-9, Michi-BS, Mattias's report 2026-11-12) is its sentence, 。！？ inside 「」 included —
Anki Miner's own unit is a whole 「…」 speech, and it cuts that unit to the sentence named only when it holds it exactly
(0xzerolight/anki_miner#148): so the sentence goes as the book writes it (`cues.reading`), a quote mark left alone at
either end dropped (`book_line`), and one within the learner's *Length* first (PROVISIONAL; never cut).

The card front (IS:233–236): a verb, adjective or helper verb by its dictionary form as written, anything else exactly
as written; Surasura's `Word` goes as a second entry when it differs and no word in the episode is written that way
(the homograph guard: 帰る's Word is 返る); never for a set phrase, whose front is the occurrence's own words with the
last in its dictionary form (`phrases.spellings`). An Anki Miner that makes a word from its line (3.7, Z-2) gets the
card front alone, with `surface` and `front_reading` (`runfile.entries`, `runfile.word_requests`).

A word whose episode writes it another way first — with a kanji, as one dictionary entry's other spelling (かつお節
before the 鰹節 its card is cut from) — carries that spelling (`first_spelling`, KOTOBA-33): Anki Miner keeps one word
of the spellings that share a dictionary entry, the first its file writes, and never makes the others from their line,
so Connect hands it that line apart (`anki_miner._mine_held`).

Each word carries a predicted class (IS:247–255): why Anki Miner may not find it. A predicted miss is still sent: it
costs nothing (no media is cut for a word his parse doesn't hold), and a later Anki Miner may find it.

Pure: the caller hands in the cues, their words, what the learner knows and which words have cards. Nothing written.
"""
import bisect
import functools
import os
import re
import unicodedata

from app import analyzer, plan_rules
from app.connect import sentences
from app.cues import seconds
from app.unicode_ranges import KANA_LETTERS

MODES = ("list", "unknown", "i1")
SIDE = 2                # line_expansion: at most this many lines each side
WAYS = 8                # the most lines a waiting word says it waits on (`needs`), those with the fewest new words
ROOM = 30               # a book's sentences looked at each side of a word's own for `room`
GAP_MS = 2000           # ...across gaps up to this long
CAP_MS = 8000           # ...and never past this, first start to last end (Sonic: "8 second cap is wonderful")
PASS_MS = 4500          # a card the punctuation rule makes this short stays as it is ("a pass between 2 characters")
OVER_MS = 300           # another line is on screen with a card when their times share this much (`Around`)
LONG_MS = 30000         # ...and a line shown longer than this is no one speaking (a sign, a title, a song's karaoke)
# The characters a second a line is said at (its letters and digits over the time it is shown), outside which its
# timing or its audio is in doubt (PROVISIONAL, 2026-11-16: wide on purpose, a preference among a word's lines only)
PACE = {"ja": (1.5, 14.0), "zh": (1.0, 10.0)}
PACE_CHARS = 4          # ...judged only on a line of this many characters or more (はい shown 2 s is no sign)
REPEAT_MS = 10          # a line shown again: the same text, starting at most this long after the copy before ends
                        # (Generate's own window, Kotoba-R: 83 ms is the streaming gap between a line said twice)

# UniDic's parts of speech
GRAMMAR = frozenset(("助詞", "助動詞", "感動詞", "連体詞", "接続詞"))     # IS-P9 (fillers are 感動詞,フィラー)
CONJUGATED = frozenset(("動詞", "形容詞", "助動詞"))                     # the card front by its dictionary form
_PROPER, _NUMBER = "固有名詞", "数詞"
_KANA_ONLY_POS = frozenset(("名詞", "代名詞", "副詞"))

_FINISHED = frozenset("。｡．.！？!?…‥")

# Card lines (rule 1): what a Japanese line's end says about the next line
_RUNS_ON_MARKS = frozenset("➡➨→⇒➔►―—、，,")        # an arrow, a dash, a comma: the sentence goes on
_CLOSERS = frozenset("＞>")                          # a narration's closing ＞ ends it, as 》 does
_QUOTES = dict(zip("「｢『（〔［｛〈《【([{｟〝", "」｣』）〕］｝〉》】)]}｠〟"))   # Anki Miner's bracket pairs (its splitter's)
_QUOTE_ENDS = frozenset(_QUOTES.values())
_RUN_ON_TAILS = ("とはいえ", "とはいっても", "ものの", "どころか", "かどで", "ながらも",
                 "につれ", "含め")          # (never an order there, though つれ and 含め are spelled as one: `_also_order`)
_EITHER_WAY = ("せよ", "しろ")        # にせよ / にしろ: concessive after a case particle に (何にしろ, あるにせよ), runs on;
                                      # after the copula's に (勝手にしろ, 静かにせよ) it is an order, and ends
_RUN_ON_PARTICLES = frozenset(("格助詞", "接続助詞", "係助詞", "副助詞", "準体助詞"))     # に を や は ばっかり …
_ENDING_PARTICLES = frozenset(("けど", "けれど", "けれども", "けども", "のに", "し", "もん", "もの", "って", "か",
                               "の", "から", "ので"))                     # said as a whole line (言いさし)
_REASONS = frozenset(("から", "ので"))
_POLITE = frozenset(("です", "ます"))                                   # ですから / ますから end the line…
_POLITE_STEMS = frozenset(("でし", "まし", "ませ"))                       # …as でしたから / ましたから / ませんから do
_NOUN_LINKS = frozenset(("ノチ", "アト", "ウチ", "タメ", "ホド"))          # 後 内 為 程 as nouns: のち あと うち ため ほど
_TOIU = (frozenset(("と", "って")), frozenset(("いう", "ゆう")))         # という / っていう in kana (言う: the verb "say")
_NAMED = frozenset(("名詞", "接頭辞", "連体詞", "形状詞"))                 # a line opening on what という names
_HAN = re.compile(f"[{analyzer.HAN}]")
_HIRAGANA_ONLY = re.compile(r"^[ぁ-ゟー]+$")
_KATAKANA_ONLY = re.compile(r"^[ァ-ヿー]+$")
_KANA_ONLY = re.compile(r"^[ぁ-ゟァ-ヿー]+$")

# Why a word of the episode isn't sent (`not_offered`), in plain words
REASONS = {
    "has-card": "already has a card in Anki",
    "in-backlog": "already has a card (your Anki backlog, from the last sync)",
    "name": "a name (Ignore names is on)",
    "grammar": "a grammar word (Send grammar words is off)",
    "sung": "said only in a song line",
    # Tsu-U (based on Mattias's Tsubasa-sync #2): said only where a cut in the recording leaves the timing unsure
    "unsure": "said only near a cut in the recording, where its line's timing is unsure",
    "only-line": "said only in the line its card already has",
    # CARD-SENT: the line pressed on the journey isn't one this pick can cut (its file changed since, or it isn't read as
    # saying the word now) — never another line in its place
    "line-gone": "the line you chose can't be found in its file now",
    # ...or a book's line Anki Miner splits another way, so that its card would be cut from the word's first place
    "line-uncut": "Anki Miner can't cut a card from the line you chose",
    # ONLINE-LINE: ...or an online title's line, and its video says something else there (`online.heard_at`)
    "line-unheard": "its video says something else where the line you chose is",
    # PRESTUDY-NEW (3.0.27; words PROVISIONAL): new in a pre-studied episode's list since its mark, not looked at yet
    # (*Mine only episodes I've pre-studied* is on) — held, never a refusal: it is mined once he steps onto it
    "waiting": "new since you pre-studied its episode: waiting until you step onto it in the journey",
    # LONGSENT-FIX B2 (Sonic, 12-11; his words, s7): a book's word with no sentence here within *Never longer than*
    # — held, never a refusal: nothing is kept of it, and a later file with a shorter sentence sends it
    "too-long": "All sentences in this file exceed your limit. This word waits for a shorter sentence.",
    # CARDS-1213 (the learner's ruling, 2026-12-13: one card per line): every line it is said in here is already
    # another word's card — held, never a refusal: a later file with a line of its own sends it
    "line-taken": "said here only in lines another word's card already has",
}


# Tsu-U review: a span's edges are a line's end and a line's start as tsubasa computed them, unrounded; the written
# file keeps ms (.srt) or cs (.ass), so the line on an edge can land a few ms inside. Within this of an edge: outside.
UNSURE_EDGE_S = 0.01


def finished(text):
    """Does a subtitle line end its sentence: in 。？！…, or in a closing bracket or quote (IS:262)?"""
    text = (text or "").rstrip()
    return bool(text) and (text[-1] in _FINISHED or unicodedata.category(text[-1]) in ("Pe", "Pf"))


def book_line(text):
    """A book's or a text's sentence as its card names it (`line_text`): a quote mark the split left with no partner
    in it — at its start (「おれはこれから…好い。) or its end (…黙つてゐるのだぞ。」) — dropped, with the space it
    leaves; one inside it (…かな」蕗屋は…) and a whole quote (「…知れない。」) kept. It stays an exact piece of its
    paragraph: Anki Miner cuts its unit (a 「…」 speech is one) only around a sentence it holds exactly (Mattias's
    0xzerolight/anki_miner#148), so a partner added would bring the whole speech back. Nothing left: as it was."""
    text = text or ""
    stack, lone = [], set()
    for at, ch in enumerate(text):
        if ch in _QUOTES:
            stack.append(at)
        elif ch in _QUOTE_ENDS:
            if stack and _QUOTES[text[stack[-1]]] == ch:
                stack.pop()
            else:
                lone.add(at)
    lone.update(stack)
    lo, hi = 0, len(text)
    while lo < hi and lo in lone:
        lo += 1
    while hi > lo and hi - 1 in lone:
        hi -= 1
    return text[lo:hi].strip() or text


class Lines:
    """What `window` reads of one episode's lines: the lines Anki Miner has (`kept`, cue indices in order: a line
    holding the language's script — Anki Miner drops the rest since 3.10.1), and each Japanese line's words as the
    analyzer read them (`tokens`, `cues.tokens`'s: no second tagger pass), so its grammar says whether it runs on.
    `tokens` None: read here, for a caller with none of its own."""

    def __init__(self, cues, tokens=None, language="ja"):
        self.cues, self.language = cues, language
        self.kept = [i for i, cue in enumerate(cues) if analyzer.has_target_language(cue.text or "", language)]
        self.place = {cue: n for n, cue in enumerate(self.kept)}
        self._pieces = {}                   # cue -> [(surface, UniDic feature or None)], a joined word by its parts
        if language != "ja" or getattr(cues, "units", False):
            return
        if tokens is None:
            from app import cues as cue_reader
            tokens = cue_reader.tokens(cues, language)
        for token in tokens:
            node = token.node
            pieces = self._pieces.setdefault(token.cue, [])
            if node is None:
                pieces.append((token.surface, None))
            elif isinstance(node, analyzer.JoinedWord):
                pieces.extend(node.parts)
            else:
                pieces.append((node.surface, node.feature))

    def runs_on(self, at, forward=True):
        """Does Japanese line `at` run on into the line after it (`forward`), or into the line after it when that
        line is the card's (not `forward`: is it pulled in from before)? By its end (rule 1): it runs on at a て / で
        form, a 連用形 or 仮定形 (なら, ば, たら), a case / binding / adverbial particle (に を や は ばっかり), ず, an
        adverb after other words (ずっと; なるほど alone is a reply), an arrow, dash or comma, a tail (にせよ にしろ
        とはいえ … ながらも; 勝手にしろ is an order), the nouns のち あと うち ため ほど; という / っていう when the
        next line opens on the noun it names (`_names_next`: 竜がいるという / 言い伝えが…); a plain から / ので only
        forward, into its main clause (ですから, ましたから end; a reason is never pulled in from before). It ends at
        。？！…, a closing bracket or ＞, a sentence-final particle, a plain / polite / imperative / volitional form,
        a noun or a name, an interjection, a 連用形 or 仮定形 spelled as an order too (`_also_order`: 引き抜け), and at
        けど けれど し もん もの って か の. 守り続け (`_goes_on`) runs on. のに runs on (PROVISIONAL): UniDic reads it as の + に."""
        text = (self.cues[at].text or "").rstrip()
        if not text or finished(text) or text[-1] in _CLOSERS:
            return False
        if text[-1] in _RUNS_ON_MARKS or text.endswith(_RUN_ON_TAILS):
            return True
        pieces = self._pieces.get(at) or []
        if not pieces or pieces[-1][1] is None:
            return False                    # no word the tagger read: nothing says it runs on
        surface, f = pieces[-1]
        before = [piece[0] for piece in pieces[:-1]]
        if surface in _TOIU[1] and before[-1:] and before[-1] in _TOIU[0] and f.pos1 == "動詞":
            return self._names_next(at)
        if surface in _EITHER_WAY and before[-1:] == ["に"]:
            return pieces[-2][1] is not None and pieces[-2][1].pos2 == "格助詞"
        if surface == "で" and before[-1:] == ["の"]:      # UniDic reads ので after ます as の + で
            surface, before = "ので", before[:-1]
        if surface == "ので" or (surface == "から" and f.pos2 == "接続助詞"):
            polite = bool(before) and (before[-1] in _POLITE or (len(before) > 1 and before[-2] in _POLITE_STEMS))
            return forward and not polite
        if f.pos1 == "助詞":
            if surface in _ENDING_PARTICLES and f.pos2 != "格助詞":
                return False
            return f.pos2 in _RUN_ON_PARTICLES
        if f.pos1 == "助動詞" and surface == "ず":
            return True
        if f.pos1 in CONJUGATED:
            return (f.cForm or "").startswith(("連用形", "仮定形")) and (
                self._goes_on(pieces, surface) or not _also_order(surface))
        if f.pos1 == "副詞":
            return bool(before)
        return f.pos1 == "名詞" and f.kanaBase in _NOUN_LINKS

    @staticmethod
    def _goes_on(pieces, surface):
        """Is a line's last word the 〜続け of 守り続け: 続ける after a verb's stem, whose order is 続けろ (俺に続け is 続く's)?"""
        f = pieces[-2][1] if len(pieces) > 1 else None
        return (surface in ("続け", "つづけ") and f is not None and f.pos1 in CONJUGATED
                and (f.cForm or "").startswith("連用形"))

    def _names_next(self, at):
        """Does the line after Japanese line `at` (past `at`'s own copies) open on what a という at `at`'s end names:
        a noun, a prefix, a 連体詞 (その, 大それた), a 形状詞 (立派な), an adjective before its noun (古い), a pronoun
        before の (彼の…) or the の that stands for one (…という / のは嘘だ)? A report or a name given (…という /
        だとしたら, 名をシロという / 走るのが…), or a pronoun as the next sentence's subject (私は…), is followed by a
        sentence of its own; a next line opening on a noun that starts its own sentence (毎朝…, 彼の両親が…) joins: the
        rule's known limit."""
        n = self.place.get(at)
        text = self.cues[at].text
        for cue in self.kept[n + 1:] if n is not None else ():
            if self.cues[cue].text == text:
                continue                    # `at` shown again
            pieces = [p for p in self._pieces.get(cue) or [] if p[1] is None or p[1].pos1 not in ("補助記号", "空白")]
            if not pieces or pieces[0][1] is None:
                return False
            f = pieces[0][1]
            return (f.pos1 in _NAMED or (f.pos1 == "形容詞" and (f.cForm or "").startswith("連体形"))
                    or (f.pos1 == "代名詞" and pieces[1:2] and pieces[1][0] == "の") or f.pos2 == "準体助詞")
        return False


@functools.lru_cache(maxsize=4096)
def _also_order(surface):
    """Is a word's spelling an order's too (引き抜け, 待て, 見せ; Sonic's rule 2026-12-22)? The tagger reads such a word at a
    line's end as a form that goes on (引き抜ける's 連用形), and a line said as an order ends there. Any 命令形 of today's
    language its dictionary writes so, the word alone; a classical one never (れ, り's, would end every 言われ)."""
    if not _TAGGER:
        _TAGGER.append(analyzer.Tagger())
    alone = [path[0].feature for path in _TAGGER[0]._tagger.nbestToNodeList(surface, 40) if len(path) == 1]
    return any((f.cForm or "").startswith("命令形") and not (f.cType or "").startswith("文語") for f in alone)


def _spread(cues, kept, lo, hi):
    """Milliseconds from the earliest start to the latest end of Anki Miner's lines `kept[lo..hi]` (its window: the
    least start and the greatest end, as an .ass file's events needn't be in time order)."""
    held = [cues[i] for i in kept[lo:hi + 1]]
    return max(cue.end for cue in held) - min(cue.start for cue in held)


def _copy(cues, kept, earlier, later):
    """Is Anki Miner's line `kept[later]` its line `kept[earlier]` shown again: the same text, starting at most
    REPEAT_MS after it ends (and not before it starts), each line between them at one copy's time (another speaker's
    line, shown beside one of them)?"""
    a, b = cues[kept[earlier]], cues[kept[later]]
    if a.text != b.text or b.start < a.start or b.start - a.end > REPEAT_MS:
        return False
    return all((cues[i].start, cues[i].end) in ((a.start, a.end), (b.start, b.end)) for i in kept[earlier + 1:later])


def _last_copy(cues, kept, n, fits=lambda hi: True):
    """The last copy of Anki Miner's line `kept[n]` shown straight after it (`n` itself when none), while
    `fits(copy)`."""
    moved = True
    while moved:
        moved = False
        for later in range(n + 1, min(n + SIDE + 2, len(kept))):
            if _copy(cues, kept, n, later):
                if fits(later):
                    n, moved = later, True
                break
    return n


def _first_copy(cues, kept, n, fits=lambda lo: True):
    """The line Anki Miner's line `kept[n]` shows again, back to its first showing (`n` itself when none), while
    `fits(copy)`."""
    moved = True
    while moved:
        moved = False
        for earlier in range(n - 1, max(n - SIDE - 2, -1), -1):
            if _copy(cues, kept, earlier, n):
                if fits(earlier):
                    n, moved = earlier, True
                break
    return n


def _next_to(cues, earlier, later):
    """Are lines `earlier` and `later` (cue indices, in the file's order) next to each other in time: the later
    starting at most GAP_MS after it ends and at most GAP_MS before it starts (an .ass file's events needn't be in
    time order: two shown together are neighbours, a line said a minute away never is)?"""
    a, b = cues[earlier], cues[later]
    return b.start >= a.start - GAP_MS and b.start - a.end <= GAP_MS


def _ended(text):
    """Does a line end its sentence and run on only by an arrow or a dash after it (a TV caption's 。➡: the same
    speaker's next sentence follows)?"""
    text = (text or "").rstrip()
    bare = text.rstrip("".join(_RUNS_ON_MARKS - {"、", "，", ","}))
    return bare != text and finished(bare)


def _walk(cues, kept, n, runs_on, cap, repeats):
    """(lo, hi, cut): the card cut from Anki Miner's line `kept[n]` holds its lines `kept[lo..hi]`. `runs_on(cue,
    forward)` says whether a line runs on; the lines after first (Anki Miner adds those first too), then the lines
    before, at most SIDE a side; `repeats`: a line's copies count as that line (`_copy`), its grammar its first copy's
    (a later copy may hold no words). `cap`: the longest card in ms (None: none). Under it the word's own sentence
    comes first: a line past a sentence's end (`_ended`, a TV caption's 。➡ — the speaker's next or last sentence) is
    added only once the sentence is in, while it fits; `cut` True when the cap left the word's own sentence short."""
    cap = float("inf") if cap is None else cap
    at = {"lo": n, "hi": n, "after": 0, "before": 0}
    if repeats:                             # the word's line with its copies, as many as fit (the line itself always)
        at["lo"] = _first_copy(cues, kept, n, lambda lo: _spread(cues, kept, lo, n) <= cap)
        at["hi"] = _last_copy(cues, kept, n, lambda hi: _spread(cues, kept, at["lo"], hi) <= cap)
    short = repeats and (_first_copy(cues, kept, n) != at["lo"] or _last_copy(cues, kept, n) != at["hi"])
    at["judged"] = at["lo"]

    def ahead(own):
        """Add the lines after while the last runs on (`own`: within the word's sentence); False when the cap cut."""
        while at["after"] < SIDE and at["hi"] + 1 < len(kept) and runs_on(kept[at["judged"]], True) \
                and _next_to(cues, kept[at["hi"]], kept[at["hi"] + 1]):
            if own and _ended(cues[kept[at["judged"]]].text):
                return True
            reach = _last_copy(cues, kept, at["hi"] + 1) if repeats else at["hi"] + 1
            if _spread(cues, kept, at["lo"], reach) > cap:
                return False
            at.update(judged=at["hi"] + 1, hi=reach, after=at["after"] + 1)
        return True

    def behind(own):
        """Add the lines before while each runs into the next; False when the cap cut."""
        while at["before"] < SIDE and at["lo"] > 0 and _next_to(cues, kept[at["lo"] - 1], kept[at["lo"]]):
            reach = _first_copy(cues, kept, at["lo"] - 1) if repeats else at["lo"] - 1
            if not runs_on(kept[reach], False) or (own and _ended(cues[kept[reach]].text)):
                return True
            if _spread(cues, kept, reach, at["hi"]) > cap:
                return False
            at.update(lo=reach, before=at["before"] + 1)
        return True

    cut = not ahead(own=True) or short
    cut = not behind(own=True) or cut
    if not cut:                             # the sentence is in: its neighbours by the same speaker, while they fit
        ahead(own=False)
        behind(own=False)
    return at["lo"], at["hi"], cut


class Around:
    """What else the subtitle shows while a card plays, for the signs that its audio is not its sentence alone
    (the subtitle only, before anything is cut). An .ass file's events needn't be in time
    order: read by time here. A line shown longer than LONG_MS is kept apart and always looked at, so one such line
    doesn't widen every look-up to most of the file."""

    def __init__(self, cues):
        self.cues = cues
        self.long = [i for i, cue in enumerate(cues) if cue.end - cue.start > LONG_MS]
        apart = set(self.long)
        self.order = sorted((i for i in range(len(cues)) if i not in apart), key=lambda i: cues[i].start)
        self.starts = [cues[i].start for i in self.order]
        self.longest = max((cues[i].end - cues[i].start for i in self.order), default=0)

    def shown(self, lo, hi, over=OVER_MS):
        """The cues on screen for `over` ms or more of lo..hi (ms)."""
        near = range(bisect.bisect_left(self.starts, lo - self.longest), bisect.bisect_left(self.starts, hi))
        return [i for i in [self.order[n] for n in near] + self.long
                if min(self.cues[i].end, hi) - max(self.cues[i].start, lo) >= over]

    def doubts(self, at, held, language):
        """How many signs line `at`'s card (`held`: the cues it holds) gives that its audio is not its sentence
        alone, 0–3: another speaker's line on screen with it (a line of the language outside the card that isn't a
        copy of one of the card's, or any line of other text shown while line `at` itself is — for OVER_MS, or all
        of a line `at` shorter than that; never a line shown longer than LONG_MS, which no one says); a song line
        on screen with it; the line itself shown far faster or slower than speech (`paced`). Texts are compared
        spaces aside, as `analyzer.shown_again` compares them. A count to rank a word's lines by, never a reason to
        hold a word back."""
        texts = {_bare(self.cues[c].text) for c in held}
        lo, hi = min(self.cues[c].start for c in held), max(self.cues[c].end for c in held)
        own = self.cues[at]
        with_own = {c for c in self.shown(own.start, own.end, max(1, min(OVER_MS, own.end - own.start)))
                    if _bare(self.cues[c].text) != _bare(own.text)}
        shown = [c for c in set(self.shown(lo, hi)) | with_own if c != at]    # (a short line alone: all of it)
        spoken_over = any(self.cues[c].counted and not self.cues[c].sung
                          and self.cues[c].end - self.cues[c].start <= LONG_MS
                          and (c in with_own or (c not in held and _bare(self.cues[c].text) not in texts))
                          for c in shown)
        sung = any(self.cues[c].sung for c in shown)
        return int(spoken_over) + int(sung) + int(not paced(self.cues[at], language))


def _bare(text):
    """A line's text, spaces aside (a caption shown on two lines and on one is the same line)."""
    return "".join((text or "").split())


def paced(cue, language):
    """Is the line shown for about as long as it takes to say (`PACE`: its letters and digits a second)? True for a
    line too short to judge, one with no time, and a language with no pace given."""
    low, high = PACE.get(language, (None, None))
    chars = sum(1 for ch in cue.text or "" if unicodedata.category(ch)[0] in "LN")
    ms = cue.end - cue.start
    if low is None or chars < PACE_CHARS or ms <= 0:
        return True
    return low <= chars * 1000.0 / ms <= high


def window(cues, at, lines=None):
    """(before, after, cut, ms): the lines Anki Miner adds to line `at` so the card holds the whole sentence (§
    above), counted in Anki Miner's lines (`Lines.kept`); whether the 8 s cap cut that sentence short; the card's
    length. A book's or a text's cue is a whole sentence already (`cues.reading`, Z-9): none."""
    if getattr(cues, "units", False):
        return 0, 0, False, 0
    lines = lines if lines is not None else Lines(cues)      # Japanese, read here: for a caller with no Lines
    kept, n = lines.kept, lines.place.get(at)
    if n is None:                           # a line Anki Miner doesn't have (no script of the language)
        return 0, 0, False, max(cues[at].end - cues[at].start, 0)
    punctuated = lambda cue, forward: not finished(cues[cue].text)      # noqa: E731 — the rule before grammar
    if lines.language == "ja":
        lo, hi, cut = _walk(cues, kept, n, punctuated, None, False)
        if _spread(cues, kept, lo, hi) > PASS_MS:
            lo, hi, cut = _walk(cues, kept, n, lines.runs_on, CAP_MS, True)
        else:                               # the pass as it is, but ending with the speech: its ends' copies too
            lo = _first_copy(cues, kept, lo, lambda a: _spread(cues, kept, a, hi) <= CAP_MS)
            hi = _last_copy(cues, kept, hi, lambda b: _spread(cues, kept, lo, b) <= CAP_MS)
    else:
        lo, hi, cut = _walk(cues, kept, n, punctuated, CAP_MS, False)
    return n - lo, hi - n, cut, _spread(cues, kept, lo, hi)


def line_expansion(cues, at, lines=None):
    """[before, after]: the lines Anki Miner adds to line `at` so the card holds the whole sentence (`window`)."""
    before, after, _cut, _ms = window(cues, at, lines)
    return [before, after]


def line_skip(cues, at, lines=None):
    """[offsets from line `at`]: the lines of its card (`window`) that show another line of it again (`_copy`), whose
    text the Sentence leaves out (Anki Miner 3.13's `line_skip`, Z-26) — never `at` itself (0): of a line and its
    copies the one kept is `at` when it is among them, else the first showing. [] when there is none."""
    lines = lines if lines is not None else Lines(cues)
    before, after, _cut, _ms = window(cues, at, lines)
    n = lines.place.get(at)
    return [] if n is None else _copies(cues, lines.kept, n, n - before, n + after)


def _copies(cues, kept, n, lo, hi):
    """The offsets from `n` of Anki Miner's lines `kept[lo..hi]` that are a copy of another of them (see `line_skip`)."""
    first = {}                              # each line -> the first showing of its text in the card
    for k in range(lo, hi + 1):
        first[k] = next((first[j] for j in range(lo, k) if _copy(cues, kept, j, k)), k)
    kept_one = {line: (n if first[n] == line else line) for line in set(first.values())}
    return [k - n for k in range(lo, hi + 1) if kept_one[first[k]] != k]


def _by_lemma(token):
    """A verb or adjective form UniDic reads as another word's (its lemma's reading isn't its own dictionary form's):
    a potential, ra-nuki or classical form — 行ける, 辿り着ける, 来れる, 美しき. Anki Miner folds these to the lemma too
    (`morphology.mining_base`), so the card is the lemma's (P1.3-AM37 review #3)."""
    node = token.node
    f = node.feature if node is not None else None
    return (f is not None and f.pos1 in ("動詞", "形容詞") and bool(token.lemma) and bool(f.lForm)
            and bool(f.kanaBase) and f.kanaBase != "*" and f.lForm != f.kanaBase)


def card_front(token):
    """The word Anki Miner is named by (IS:234): a verb, adjective or helper verb by its dictionary form as the
    occurrence writes it (orthBase) — by its lemma where that form is another word's (`_by_lemma`: 行ける → 行く);
    anything else exactly as written (伯父さん, not おじさん; クソ, not くそ) — as the tagger reads it (`analyzer.tagger_text`:
    ﾗｲﾌﾞﾊｳｽ is ライブハウス), for Anki Miner asks its dictionary for the front as named (laptop round 5: a half-width
    name found its line and no definition); the file's own spelling goes as `surface`. A word drawn out with a wave dash
    no dictionary lists so goes without it (`_unstretched`: ぐぐ～っと is ぐぐっと)."""
    node = token.node
    if node is not None and node.feature.pos1 in CONJUGATED:
        shown = plan_rules.written_orth(token.lemma, token.orth, token.written)
        if shown != token.lemma and plan_rules.word_reading(token.lemma, token.reading, shown) != token.reading:
            return shown                # a じる verb as its line writes it: 信じた is 信じる, 信ずれば 信ずる
        return token.lemma if _by_lemma(token) else node.feature.orthBase or token.orth
    return analyzer.tagger_text(_unstretched(token.written) or token.written)[0]


# A wave dash between kana draws a word out (ぐぐ～っと, バイバ～イ), and the tagger reads it as ー. Where the tagger reads
# the stretched spelling as no one word, no dictionary lists it either: the card asks for the word without the dash
# (ぐぐっと, バイバイ). A stretched spelling the tagger reads as one word is a dictionary's (うーん, おーい, ずーっと: うん
# and おい are other words) and stays; a dash between digits is a range (1～2) and stays. (#817)
_WAVE_DASH = re.compile(f"(?<=[{KANA_LETTERS}ー])[～〜]+(?=[{KANA_LETTERS}ー])")
_TAGGER = []            # made the first time a front holds such a dash


def _unstretched(written):
    """`written` without the wave dashes between its kana where the tagger reads it as no one word (§ above), else
    None."""
    if not written or not _WAVE_DASH.search(written):
        return None
    if not _TAGGER:
        _TAGGER.append(analyzer.Tagger())
    if len(_TAGGER[0](analyzer.tagger_text(written)[0])) == 1:
        return None
    return _WAVE_DASH.sub("", written)


# The everyday reading of a front UniDic reads otherwise: 日本 is ニッポン in UniDic, にほん as people say it (and as
# Anki Miner 3.11 reads it; the only place name where the two differed, Michi-RD 2026-11-09).
EVERYDAY = {"日本": "にほん"}


def front_reading(occurrence, key, language, formal=None):
    """The reading the card front is said with on this line, in hiragana as Anki Miner writes readings — or None (Anki
    Miner then reads it itself). The reading of the front as the line writes it (Sonic, 2026-11-09: option A), by the
    journey's own rule for a set phrase (`plan_rules.display_reading`: kana as written, kanji as the dictionary reads
    them, so the card and the journey's Kana agree): from its row's reading (the dictionary's: キガツク; いい感じ is
    いいかんじ, not its row's よいかんじ), never the tagger's kana (気に入る is きにいる, not キニハイル). A word written in
    kana alone: itself (`plan_rules.kana_as_written`: それじゃあ, not its lemma's それじゃ; もん, not もの; not an iteration mark's
    こゝろ, which keeps こころ). Any other word: its occurrence's
    dictionary-form kana (UniDic's kanaBase, as Anki Miner reads a front it finds itself: 言っ, いう), or the lemma's
    where the front is the lemma (行ける, いく); a joined word: the reading the join gives it (日本人, にほんじん). A name
    keeps its reading (立川, たちかわ); 日本 is にほん (`EVERYDAY`); 私 and 明日 are わたし and あした, the list's (`plan_rules.
    word_reading`), unless the file's own furigana says わたくし or あす (`formal`: `Cues.formal`; None, a book's: not
    known, so the tagger's stays). Chinese keeps none."""
    if language != "ja":
        return None
    from app import anki_match
    if occurrence.front in EVERYDAY:
        return EVERYDAY[occurrence.front]
    node = occurrence.token.node
    if not occurrence.phrase and node is None:
        return None
    as_written = None if occurrence.phrase else plan_rules.kana_as_written(occurrence.front)
    if as_written:
        return anki_match.fold_kana(as_written)         # the line's own kana, voicing too (いつもどおり's どおり)
    if not occurrence.phrase and (occurrence.front.endswith("じる") or formal is not None and key[0] not in formal):
        shown = plan_rules.word_reading(key[0], key[1], occurrence.front)
        if shown != key[1]:
            return anki_match.fold_kana(shown)          # 信じる しんじる, 明日 あした: as the list shows them
    by_lemma = occurrence.phrase or _by_lemma(occurrence.token)
    reading = key[1] if by_lemma else getattr(node.feature, "kanaBase", None)
    reading = reading if isinstance(reading, str) and reading not in ("", "*") else None
    if reading and occurrence.phrase:
        reading = plan_rules.display_reading(occurrence.front, occurrence.phrase.display, reading)
    return anki_match.fold_kana(reading) if reading else None


def predicted_class(token, phrase=False, neighbours=()):
    """Why Anki Miner may miss this occurrence (IS:142–152), from its own tokens — or None. Japanese only."""
    if phrase:
        return "IS-P5"
    node = token.node
    if node is None:
        return None
    f = node.feature
    if analyzer.reads_otherwise(f):
        return "READING"            # Anki Miner reads 鍛冶 as the tagger does, たんや: the card's reading goes with it
    if f.pos1 in GRAMMAR:
        return "IS-P9"
    if f.pos2 == _PROPER or _is_name(node):
        return "IS-P2"
    if isinstance(node, analyzer.JoinedWord):
        head = node.parts[0][1]
        if head.pos2 in (_PROPER, _NUMBER):
            return "IS-P4"
        return "IS-P5"
    surface = token.surface
    if f.pos1 in _KANA_ONLY_POS and _HIRAGANA_ONLY.match(surface):
        return "IS-P1"
    if _KATAKANA_ONLY.match(surface):
        if f.pos1 == "副詞" and (len(surface) <= 3 or surface.endswith("ッ")):
            return "IS-P1"
        if any(n is not None and _KATAKANA_ONLY.match(n) for n in neighbours):
            return "IS-P1"          # a katakana piece touching more katakana
    return None


def _is_name(node):
    try:
        from app import names
        return names.name_lemma(node, analyzer._sanitize_term) is not None
    except Exception:
        return False


def first_spelling(uses, best):
    """KOTOBA-33: how the episode first writes the word `best` (its chosen use; `uses` all its uses, in the episode's
    order) is cut from, where that is another spelling of it with a kanji (かつお節 before 鰹節) — else None. Anki Miner
    merges the words that share a dictionary entry and keeps the first its file writes (3.13
    `orchestration/episode_processor.py` `_phase2_collapse_duplicates`); a word it merged away is never made from its
    named line (API.md, *Choosing the line*): `not_found`. A spelling in kana alone (わかる before 分かる) is no
    dictionary entry's headword there, and stays apart. A set phrase or a part of a compound: None."""
    if best.phrase or best.inside:
        return None
    first = next((o for o in uses if not o.phrase and not o.inside), None)
    if first is None or first.front == best.front or not (_HAN.search(first.front) and _HAN.search(best.front)):
        return None
    return first.front


def _written_out(surface, lemma):
    """A written-out occurrence (kanji) of a word that has one: 1; a kana-only one of such a word: 0 (IS-P1)."""
    return 0 if _HAN.search(lemma) and not _HAN.search(surface) else 1


class _Occurrence:
    __slots__ = ("key", "cue", "front", "surface", "orth", "token", "phrase", "neighbours", "inside", "before")

    def __init__(self, key, cue, front, surface, orth, token, phrase, neighbours, inside=False, before=None):
        self.key, self.cue, self.front, self.surface, self.orth = key, cue, front, surface, orth
        self.token, self.phrase, self.neighbours = token, phrase, neighbours
        self.inside = inside        # a part of a rare compound said here (`_credited`), not the word on its own
        self.before = before        # a set phrase's name before MATCHER 10 (`phrases.named_before`), or None


class _Part:
    """A piece of a joined word, shaped as the tagger's node is (`surface`, `feature`, `is_unk`), for the card front,
    its reading and whether it is a name (`card_front`, `front_reading`, `predicted_class`, `_is_name`). A piece the
    join made from is a word the tagger's dictionary knows (`JoinedWord` keeps no piece's own `is_unk`)."""
    __slots__ = ("surface", "feature", "is_unk")

    def __init__(self, surface, feature):
        self.surface, self.feature, self.is_unk = surface, feature, False


def _credited(token, credit):
    """The Token of `credit` ((lemma, reading): a free part a rare compound's use counts for, `LearningView.credits`)
    as `token` — the compound — writes it: the joined word's own piece (its surface and the tagger's reading of it),
    else the lemma where the compound writes it so; None where the line doesn't write it at all (no card can be found
    on that line)."""
    from app.cues import Token
    lemma, reading = credit
    for surface, feature in getattr(token.node, "parts", None) or ():
        base = feature.lemma or surface
        base = analyzer._sanitize_term(base) if analyzer.SANITIZE_JA else base
        if base == lemma and (feature.lForm or "") == reading:
            return Token(lemma, reading, surface, surface, token.cue, token.sentence, _Part(surface, feature), surface)
    if lemma in (token.written or ""):
        return Token(lemma, reading, lemma, lemma, token.cue, token.sentence, None, lemma)
    return None


def _sentences(tokens):
    """[(sentence text, [token index])]: the tokens grouped by the sentence they were read in (a sentence may run
    across cues), in the order first met."""
    out = {}
    for i, token in enumerate(tokens):
        out.setdefault(id(token.sentence), (token.sentence, []))[1].append(i)
    return list(out.values())


def occurrences(cues, tokens, language, is_known, skip_single=True, phrase_set=None, readable=None,
                ignore_names=False, view=None):
    """Every use of a word the learner may be offered, in order, and each cue's new words: ([_Occurrence],
    {cue: {key}}). A word counts as the analyzer counts it — its script, a one-character word only where the list can
    offer it (`analyzer.unoffered`) — and a set phrase (Japanese, `phrase_set`) is an occurrence of its row. A new word
    is one the learner neither knows nor reads through known words (`readable`: `analyzer.LearningView`'s, the one
    learning rule), nor a name while Ignore names is on.

    `view` (Kantan-MA: an `analyzer.LearningView` with the last Generate's counts, Japanese): a compound too rare for
    the list counts toward its free parts, as the list counted it (`credits`: 大衆食堂 said once is a use of 大衆) — each
    such part is an occurrence too, marked `inside` (a line where the word stands on its own is taken first); and in its
    line the compound is its parts (`units`), as the report reads it. Without one, every word is itself."""
    found, new_in = [], {}

    def new(key):
        return not is_known(key) and not (readable is not None and readable(key))
    for text, at in _sentences(tokens):
        sentence = [tokens[i][:4] for i in at]
        skip = analyzer.unoffered(text or "", sentence) if language == "ja" and skip_single else ()
        for k, i in enumerate(at):
            token = tokens[i]
            key, cue = (token.lemma, token.reading), token.cue
            if k in skip or not token.lemma or not analyzer.has_target_language(token.lemma + token.surface, language):
                continue
            neighbours = (tokens[i - 1].surface if i > 0 and tokens[i - 1].cue == cue else None,
                          tokens[i + 1].surface if i + 1 < len(tokens) and tokens[i + 1].cue == cue else None)
            found.append(_Occurrence(key, cue, card_front(token), token.written, token.orth, token, False, neighbours))
            if ignore_names and token.node is not None and _is_name(token.node):
                continue
            fresh = [unit for unit in (view.units(key) if view is not None else (key,)) if new(unit)]
            if fresh:
                new_in.setdefault(cue, set()).update(fresh)
            for credit in view.credits(key) if view is not None else ():
                if analyzer.single_kind(credit, skip_single) == 1:
                    continue                # a one-character word the list never offers (Generate's `_never`)
                part = _credited(token, credit)
                if part is not None:
                    found.append(_Occurrence(credit, cue, card_front(part), part.written, part.orth, part, False,
                                             neighbours, inside=True))
        if phrase_set is not None and language == "ja":
            from app import phrases
            for start, end, index in phrase_set.find(sentence, text or ""):
                phrase = phrase_set.entry(index)
                front, written = phrases.spellings(sentence, start, end, phrase)
                key, first = (phrase.word, phrase.reading), tokens[at[start]]
                found.append(_Occurrence(key, first.cue, front, written, phrase.display, first, phrase, (),
                                         before=phrases.named_before(sentence, start, end, phrase)))
    return found, new_in


def card_waits(key, coming, language):
    """PRESTUDY-MINE: does the word's card wait in Anki to be learned (`coming`: card keys, `verbs.coming_words`)?"""
    if not coming:
        return False
    from app import anki_match
    return key[0] in coming or (language == "ja" and anki_match.fold_kana(key[0]) in coming)


def pick(cues, tokens, language, is_known, mode="list", listed=None, carded=None, carded_source="anki",
         ignore_names=False, send_grammar=True, skip_single=True, phrase_set=None, readable=None, unsure=(),
         sentence_length=None, view=None, young=None, never=None, swap=None, ranked=None, allowed=None, waiting=None,
         used=None, units=None, coming=None, places=None, unlock=False):
    """The words of one subtitle to make cards from, and why the rest of its new words aren't sent:
    {"words": [...], "not_offered": [...]} (row 1.3.3's shapes). `is_known((lemma, reading))`: known or ignored, by the
    analyzer's rule; `readable(key)`: a word read through known words (`analyzer.LearningView`), no new word in a line.
    `listed` ({(lemma, reading): list position}): the list's rows, for `list` (and the order of every mode: the list's
    first). `allowed` (a set of keys, WHITELIST WL-3: *Your word list*'s, `word_list.live`): only these may be sent,
    in any mode — a key outside it never is, on the list's rows or not; None: no such limit. Swap ignores it.
    `carded`: the card keys (a card's word, its kana fold) of the words with a card. A line's other new words
    are counted over what its card holds — the line and the lines its expansion adds (IS:268). `unsure` ([(lo, hi)]
    seconds, Tsu-U): tsubasa's `undetermined` spans of a subtitle it re-timed in parts — no card holds a line starting
    inside one (it may sit on the wrong side of the cut: Mattias's Tsubasa-sync #2); the word takes another line, or
    waits (`unsure`).

    A book's or a text's sentences (`cues.units`, Michi-BS): each word's `line_text` is `book_line`'s, and
    `sentence_length` ((min, preferred max, never longer than) characters: the learner's *Length* and *Never longer
    than*, logic.context min_chars / preferred_max_chars / max_chars; PROVISIONAL lean, 2026-11-12: cards honour them
    too) ranks its sentences (`length`) where the 8 s cap ranks a video's lines — Length a preference only, never cut;
    but *Never longer than* goes first of every rule (LONGSENT-FIX, 12-11): a word with a sentence within it never gets
    one past it, though another word took that one, and a word with none within it is not sent (`too-long`, B2, Sonic
    12-11: it stays new, and a later file with a shorter sentence sends it; a Swap's own chosen line excepted). A
    video's lines never read it.

    `view` (Kantan-MA): the list's own `analyzer.LearningView` (the last Generate's counts), so a word the list counted
    only inside a rare compound of this episode (大衆 in 大衆食堂) is found there (`occurrences`).

    The sentence dial (Kantan-SD, `app/connect/sentences.py`): `young` ({lemma: weight}, `sentences.young_weights`)
    breaks the last tie toward the line whose card also holds words you are still learning, the younger the more —
    after every other rule; `never` ({key: {line text}}: Swap's old card's sentence) is a line the word is never cut
    from again — a word with no other line is not sent (`only-line`).

    `swap` (Kantan-SL, Swap's simple version: `app/connect/swap.py`): {"word", "reading" ("" for any), "avoid": [line
    texts], "line": a line text or None, "pressed": the learner's own press — that line or none (`line-gone`), its card
    the page's sentence alone (CARD-SENT) —, "known": send it though known (`swap.swaps_known`)} — only that word is sent,
    whatever the mode, the list or its old card (it has one: that's the card being swapped), never a known one unless
    `known`; its `avoid` lines join `never` for it (the picker's one rule,
    `sentences.same_line`); from `line` when the episode says it there (the learner's pick), else as any word.

    `ranked` (the sentence choice at `plan_rules.SENTENCE_TABLE` >= 1: `sentences.lines_in` for this file): called once
    with the words it may send -> {key: [line text, …]} the score's lines of each inside this file, best first, or
    None; never for a Swap with its `line` (chosen already). The score weighs the Length and the cap itself, so its
    order goes before `length`'s preferences and `fits` here (a book's *Never longer than* alone before it). The score chooses the line and the cut refuses what it can't make (SPEC § 11, overlap 78): of the lines its
    refusals leave (sung, inside tsubasa's undetermined spans, Swap's old card's), of those whose card holds no other
    new word when there are any (CONNECT-IPLUS1), the score's first it holds whose
    card fits the 8 s cap uncut (`CAP_MS`), else its first (SPEC §§ 11-12) — its line, or one inside the other (Swap's
    `same_line`), the same line first — after a book's *Never longer than* only; none of them there, or a word the
    score holds no line of, and its own rule below, as today.

    One card per line (CARDS-1213, the learner's ruling 2026-12-13; it was a preference): a line a card of this pick
    already holds — its own or its expansion — is never another word's sentence. A word whose every line here is
    taken waits (`line-taken`: ギブ, アンド and テイク were three cards of 「ギブアンドテイクだ」); a word whose free
    lines are all past *Never longer than* waits as `too-long`, never taking the shorter taken one. A Swap's word is
    the pick's only word: nothing is taken before it. ONE-LINE (Sonic, 2026-12-17: in any job, any step, any mode,
    swaps included): `used` (a set of `sentences.norm_line` texts, `ledger.used_lines`: the lines Connect's cards hold
    now, plus the job's own earlier picks) is taken too — a line said here that another card was cut from is never
    this word's sentence; and *Every new word* (`unknown`) keeps the rule as every other mode does (it was a
    preference there).

    `units` (CARD-SENT, a book's or a text's: `book_units.Units`): what each sentence's card will really hold — Anki
    Miner's whole unit where it can't cut it to the sentence —, so its new words and its length are counted over that;
    a sentence no unit holds is never i+1 (its card would be cut from another place). Each word then carries `named`,
    the sentence as its unit writes it (sent in place of `line_text` when they differ), `room` and `sides`.

    Learned by the time the card comes (PRESTUDY-MINE; PROVISIONAL): a line's other new word is none when its own card
    comes before this one — it stands above this word in the study order (`places`, the whole list's; `listed` without
    it) and its card waits in Anki (`coming`: card keys; None: the order can't promise it, nothing counts) or is made in
    this very pick; with `unlock` (Junban orders: it brings a card's unlocking word right before it,
    `reposition._ready_first_pass`) one below it too, when that word's own card needs nothing placed after this word (no
    chains, no loops: Junban's rule). Each word says the words of this pick it counts on (`leans`: the runner's gate
    takes it back when one of them is not sent after all), and one that may wait (not i+1, or leaning) or is left out
    for its lines (`line-taken`) says `needs`: the ways its wait can end, any one of them enough (`level.relook`) — a
    line's new words, all of them ([[word, reading, "above" | "below" | "" off
    the list], …]), or the line (a text) of the card that holds one of its lines. [] : nothing here can end it."""
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    found, new_in = occurrences(cues, tokens, language, is_known, skip_single, phrase_set, readable, ignore_names,
                                view)
    on_list = listed is not None                   # Michi-CK2: each word says whether it is on the list (None: no list)
    listed = listed or {}
    carded = carded or set()
    from app import anki_match
    # The homograph guard: every way a word of the episode can be named — as written, its dictionary form as written
    # (Anki Miner's card front, which it matches first) and its spelling. Word named a second time where any of them
    # is Word would cut a second card from that occurrence (帰る's Word 返る, the card front of 返って on another line)
    spelled = {name for o in found for name in (o.front, o.orth, o.surface)}

    by_key = {}                                     # key -> its uses, keys in the order first met
    for o in found:
        by_key.setdefault(o.key, []).append(o)
    met = {key: n for n, key in enumerate(by_key)}

    lines = Lines(cues, tokens, language)
    cards = {}

    books = bool(getattr(cues, "units", False))
    units = units if books and units is not None and units.fits([cue.text or "" for cue in cues]) else None
    real = {}

    def unit_card(at):
        """CARD-SENT: what Anki Miner makes of a book's sentence (`book_units.Card`); None: no unit holds it."""
        if at not in real:
            real[at] = units.card(line_of(at))
        return real[at]

    def around_line(at, step, wanted):
        """The book's sentences next to `at` (`step` -1 before, 1 after) that `wanted` more letters reach into."""
        from app.connect import book_units
        out, n = [], at + step
        while wanted > 0 and 0 <= n < len(cues):
            out.append(n)
            wanted -= book_units.letters(cues[n].text)
            n += step
        return out

    def room(at, key):
        """[before, after]: the letters around a book's sentence up to the nearest one with another new word (ROOM
        sentences looked at): what an audiobook's cue may hold beside it and stay i+1 (`lineup.split`)."""
        from app.connect import book_units
        out = []
        for step in (-1, 1):
            n, free = at + step, 0
            while 0 <= n < len(cues) and abs(n - at) <= ROOM and not set(new_in.get(n, ())) - {key}:
                free += book_units.letters(cues[n].text)
                n += step
            out.append(free)
        return out

    def sides(at):
        """SHORT-LINE: the text's letters [before, after] a book's sentence, `lineup.BESIDE` a side (fewer at the text's
        ends): how its place in an audiobook's line-up is known (`lineup.place`)."""
        from app.connect import lineup
        out = []
        for step in (-1, 1):
            n, said = at + step, ""
            while 0 <= n < len(cues) and len(said) < lineup.BESIDE:
                text = lineup.clean(cues[n].text)
                said = text + said if step < 0 else said + text
                n += step
            out.append(said[-lineup.BESIDE:] if step < 0 else said[:lineup.BESIDE])
        return out

    pressed = {}

    def shown_with(o):
        """CARD-SENT: [before, after], Anki Miner's lines that say the rest of the sentence the page shows for `o` (the
        tokenizer's, `Token.sentence`: one object a sentence): a pressed line's card holds that, whatever `window`
        takes for its sentence (引き抜け, an order, read as a 連用形 that runs on)."""
        n = lines.place.get(o.cue)
        if n is None:
            return [0, 0]
        said = [lines.place[t.cue] for t in tokens if t.sentence is o.token.sentence and t.cue in lines.place]
        return [n - min(said + [n]), max(said + [n]) - n]

    def card(at):
        """A card cut from line `at`: (the cues it holds — the line and its expansion —, [before, after], whether the
        cap cut it, its length in ms, the offsets of its lines that show another of them again: `line_skip`)."""
        if at not in cards:
            before, after, cut, ms = window(cues, at, lines)
            n = lines.place.get(at)
            if at in pressed and n is not None:
                (before, after), cut = pressed[at], False
                ms = _spread(cues, lines.kept, n - before, n + after)
            held = lines.kept[n - before:n + after + 1] if n is not None else [at]
            skip = _copies(cues, lines.kept, n, n - before, n + after) if n is not None else []
            unit = unit_card(at) if units is not None else None
            if unit is not None and (unit.before or unit.after):    # CARD-SENT: Anki Miner's whole unit
                held = around_line(at, -1, unit.before)[::-1] + [at] + around_line(at, 1, unit.after)
            cards[at] = (held, [before, after], cut, ms, skip)
        return cards[at]

    def span(at):
        """The lines a card cut from line `at` holds."""
        return card(at)[0]

    def fits(at):
        """Does the card cut from line `at` hold its whole sentence within the cap (rule 4)?"""
        return not card(at)[2] and card(at)[3] <= CAP_MS

    places, ready = (listed if places is None else places), {}
    off = len(places) + 1

    def crowd(o):
        """The other new words a card cut from `o` holds, against what you know now."""
        return set().union(*(new_in.get(c, ()) for c in span(o.cue))) - {o.key}

    def has_card(key):
        return coming is not None and (key in ready or card_waits(key, coming, language))

    def blocking(o, has=has_card):
        """Those of `crowd(o)` you won't have learned when its card comes (`ready`: this pick's i+1 cards so far)."""
        mine = places.get(o.key, off)
        return {k for k in crowd(o) if not (places.get(k, off) < mine and has(k))}

    def lost(o):
        """CARD-SENT: a book's sentence no unit holds: its card would hold another place's."""
        return units is not None and unit_card(o.cue) is None

    def others(o):
        return len(blocking(o)) + int(lost(o))

    def ways(key, uses):
        """PRESTUDY-MINE: what can make a card of `key` from one of `uses` later (`needs`), the shortest wait first:
        this pick's own cards don't count (one may be turned down yet, and a line that is clear without it is a way open
        now: []); a line that needs all another needs is left out, and one past *Never longer than* is no way."""
        def place(k):
            return "" if k not in places else "above" if places[k] < places.get(key, off) else "below"

        held, sets = set(), []
        for o in uses:
            if o.cue in taken or spent(o.cue):
                held.add(norm(taken.get(o.cue, o.cue)))
            elif not lost(o) and not length(o.cue)[0]:
                sets.append(frozenset(blocking(o, lambda k: card_waits(k, coming, language))))
        kept = []
        for need in sorted(set(sets), key=lambda need: (len(need), sorted(need))):      # vet: ok (`kept` holds WAYS)
            if len(kept) < WAYS and not any(one <= need for one in kept):
                kept.append(need)
        return sorted(held) + [[[*k, place(k)] for k in sorted(need)] for need in kept]

    spans = [(float(lo) + UNSURE_EDGE_S, float(hi) - UNSURE_EDGE_S) for lo, hi in unsure or ()]

    def timed(o):
        """Is every line a card cut from `o` holds outside tsubasa's undetermined spans? An edge is not inside: a span
        runs from a line's end to a line's start (tsubasa 0.1.12), give or take the file's own rounding."""
        return not any(lo < seconds(cues[c].start) < hi for c in span(o.cue) for lo, hi in spans)

    named, book = {}, None
    around, doubted = (None if books else Around(cues)), {}

    def doubts(at):
        """The signs that the audio of a card cut from line `at` is not its sentence alone (`Around.doubts`); a
        book's sentence has no audio of its own: 0."""
        if around is None:
            return 0
        if at not in doubted:
            doubted[at] = around.doubts(at, span(at), language)
        return doubted[at]

    def line_of(at):
        """The sentence a book's card names (`book_line`), its lone mark kept where without it the sentence sits in
        more places of the book than with it (畜生め。 inside an earlier 「なるほど、畜生め。」…: Anki Miner takes the
        first unit holding it — adversary SHOULD 1); a video's line as the subtitle writes it."""
        nonlocal book
        if not books:
            return cues[at].text
        if at not in named:
            text = cues[at].text or ""
            line = book_line(text)
            if line != text:
                book = book if book is not None else "\0".join(c.text or "" for c in cues)
                if book.count(line) > book.count(text):
                    line = text
            named[at] = line
        return named[at]

    def length(at):
        """A book's sentence against the learner's Length (`sentence_length`: (min, preferred max, never longer than)
        characters) -> (past the cap, too short, too long): inside it first, then longer up to the cap, then shorter,
        then past the cap — the report's examples' order ("past the cap" goes first of the pick's every rule, and a
        word with only such sentences is not sent: LONGSENT-FIX); (0, 0, 0) for a video's line or with no
        Length handed in. Based on the approach in #372 by Mattias."""
        if not books or not sentence_length:
            return (0, 0, 0)
        low, high, cap = sentence_length
        unit = unit_card(at) if units is not None else None
        n = unit.size if unit is not None and (unit.before or unit.after) else len(line_of(at))
        return (int(bool(cap) and n > cap), int(n < low), int(n > high))

    young = young or {}
    never = {tuple(k): v for k, v in (never or {}).items() if v}
    lemmas_in = {}
    if young:
        for t in tokens:
            if t.lemma:
                lemmas_in.setdefault(t.cue, set()).add(t.lemma)

    def fresh(o):
        """The young words a card cut from `o` holds besides its own, weighed (`young`); 0 without them."""
        if not young:
            return 0
        held = set().union(*(lemmas_in.get(c, ()) for c in span(o.cue))) - {o.key[0]}
        return sum(young.get(lemma, 0) for lemma in held)

    wanted = None
    if swap and swap.get("line"):
        wanted = lambda o: sentences.same_line(line_of(o.cue), [swap["line"]])                # noqa: E731
        chosen_line = sentences.norm_line(swap["line"])
        if swap.get("pressed"):             # CARD-SENT: that line itself, never one that only holds it or sits inside it
            wanted = lambda o: sentences.norm_line(line_of(o.cue)) == chosen_line             # noqa: E731
        if swap.get("pressed") and not books:
            pressed.update({o.cue: shown_with(o) for o in found if o.key[0] == swap["word"] and wanted(o)})
    candidates = []
    for key, uses in by_key.items():
        if swap:
            if key[0] == swap["word"] and (not swap.get("reading") or key[1] == swap["reading"]) and (
                    swap.get("known") or not is_known(key)):    # SWAP-FIX: a ⇄ Swap kept though known (`swaps_known`)
                candidates.append(key)
                if swap.get("avoid"):
                    never[key] = set(never.get(key) or ()) | set(swap["avoid"])
            continue
        phrase = uses[0].phrase
        if is_known(key) or (phrase and key not in listed):
            continue
        if allowed is not None and key not in allowed:
            continue
        if mode == "list" and key not in listed:
            continue
        if mode == "i1" and not any(others(o) == 0 and not cues[o.cue].sung for o in uses):
            continue
        candidates.append(key)
    candidates.sort(key=lambda k: (listed.get(k, len(listed)), met[k]))

    order = None
    if ranked is not None and candidates and not wanted:     # (Swap's line is chosen already: the learner's or the score's)
        try:
            order = ranked(candidates)
        except Exception:                   # never the cut's fault: its own rule
            order = None
    order = order or {}
    normed, said = {}, {}       # a cue's line, a score's text: each normalised once a pick

    def norm(at):
        if at not in normed:
            normed[at] = sentences.norm_line(line_of(at))
        return normed[at]

    def scored(key):
        """The score's lines of `key` (`norm_line`'s, best first) and {line: its first place}."""
        texts = []
        for t in order.get(key) or ():
            if t not in said:
                said[t] = sentences.norm_line(t)
            texts.append(said[t])
        at = {}
        for n, text in enumerate(texts):
            at.setdefault(text, n)
        return texts, at

    def placed(o, texts, at):
        """Where the cue of `o` stands among the score's lines `texts` (best first): (n, 0) the nth is its line, (n, 1)
        one is inside the other (the token store may keep a cue as two sentences), the earlier place first; (len, 0)
        none of them — for every use alike without `texts` (the cut's own rule)."""
        if not texts:
            return (0, 0)
        line = norm(o.cue)
        exact = at.get(line) if line else None
        for n in range(len(texts) if exact is None else exact):
            text = texts[n]
            if min(len(text), len(line)) >= 2 and (text in line or line in text):    # (`same_line`'s two at least)
                return (n, 1)
        return (len(texts), 0) if exact is None else (exact, 0)

    def chosen(o, texts, at):
        """Where the score puts the cue of `o`: (a line it didn't name, its card past the 8 s cap, `placed`) — of its
        lines, those whose card fits uncut first (one past the cap only when none of them fits), then a line it didn't
        name (the cut's own rule below); every use alike without `texts`."""
        place = placed(o, texts, at)
        if not texts:
            return (0, 0, place)
        if place[0] >= len(texts):
            return (1, 0, place)
        return (0, 0 if fits(o.cue) else 1, place)

    used = used or frozenset()

    def spent(at):
        """ONE-LINE: is line `at` one a card Connect made already holds (`used`)?"""
        return bool(used) and norm(at) in used

    # taken: {a line a card of this pick holds: the line that card is cut from}; below: {a word: what blocks its card}
    words, not_offered, taken, below = [], [], {}, {}
    for key in candidates:
        uses = by_key[key]
        first = uses[0]
        reason = None
        name = language == "ja" and not first.phrase and first.token.node is not None and _is_name(first.token.node)
        if name and ignore_names:
            reason = "name"
        elif not send_grammar and (first.phrase.grammar if first.phrase else (
                first.token.node is not None and first.token.node.feature.pos1 in GRAMMAR)):
            reason = "grammar"      # a grammar word, or a grammar expression's row (かもしれない: phrases.Phrase.grammar)
        if reason is None and not swap:
            spellings = {first.front, key[0], first.orth, first.surface}
            spellings |= {o.before for o in uses if o.before}   # a phrase card named by a potential before (顔を出せる)
            spellings |= {anki_match.fold_kana(s) for s in spellings if s} if language == "ja" else set()
            if not carded.isdisjoint(spellings):
                reason = "has-card" if carded_source == "anki" else "in-backlog"
        if reason is None and waiting and key in waiting:
            reason = "waiting"      # PRESTUDY-NEW: `waiting`, the store's words waiting for a look (Connect's hold)
        if wanted and swap.get("pressed"):
            uses = [o for o in uses if wanted(o)]
            if reason is None and not uses:
                reason = "line-gone"
            elif reason is None and units is not None and all(unit_card(o.cue) is None for o in uses):
                reason = "line-uncut"
        heard = [o for o in uses if not cues[o.cue].sung and (mode != "i1" or others(o) == 0)]
        usable = [o for o in heard if timed(o)]
        old = never.get(key)
        other = [o for o in usable if not sentences.same_line(line_of(o.cue), old)] if old else usable
        if reason is None and not heard:
            reason = "sung"
        elif reason is None and not usable:
            reason = "unsure"
        elif reason is None and not other:
            reason = "only-line"
        own_line = bool(wanted) and any(wanted(o) for o in other)     # a Swap onto the line the learner chose
        # the chosen line itself before one that only holds it or sits inside it (「冒険！」 inside 「冒険の準備は…」,
        # with fewer new words, took its place: BOOK-LINE)
        usable = ([o for o in other if sentences.norm_line(line_of(o.cue)) == chosen_line]
                  or [o for o in other if wanted(o)] or other) if wanted else other
        # CARDS-1213 + ONE-LINE: one card per line — in this pick, and a line another card was cut from (`used`)
        free = [o for o in usable if o.cue not in taken and not spent(o.cue)]
        said_in = usable                # PRESTUDY-MINE: every line it could have its card from (`ways`)
        if reason is None and usable and not free:
            reason = "line-taken"
        usable = free
        if reason is None and not own_line and all(length(o.cue)[0] for o in usable):
            reason = "too-long"     # LONGSENT-FIX B2: no sentence here within *Never longer than*: it waits
        if reason is not None:
            not_offered.append({"word": key[0], "reading": key[1], "orth": plan_rules.written_orth(key[0], first.orth, first.surface), "reason": reason,
                                "why": REASONS[reason],
                                **({"needs": ways(key, said_in)} if reason == "line-taken" else {})})
            continue
        # a book's sentence within *Never longer than* (LONGSENT-FIX: the learner's own cap goes before every rule
        # below; one past it only on a Swap's own chosen line, B2); a card with no other new word — counted over what it
        # holds, the line and its expansion, against what you'll know when it comes (CONNECT-IPLUS1: a rule over the
        # score, which counts the line alone; only such a card is ever made: PRESTUDY-MINE put it before the next one,
        # which cost the word its card); a card that shows no line another card was cut from; the
        # score's line (`ranked`) — of its lines, the best that fits the 8 s cap uncut,
        # else its first (SPEC §§ 11-12); the word on its own (not inside a rare compound, Kantan-MA); audio the
        # subtitle gives no reason to doubt; a card that fits the cap uncut (else the shortest); written out
        texts, at = scored(key)
        best = min(usable, key=lambda o: (length(o.cue)[0],
                                          others(o) > 0,
                                          any(c in taken or spent(c) for c in span(o.cue)),
                                          chosen(o, texts, at), o.inside, doubts(o.cue),
                                          not fits(o.cue),
                                          length(o.cue), 0 if fits(o.cue) else card(o.cue)[3],
                                          -_written_out(o.surface, key[0]), others(o), -fresh(o), o.cue))
        blocked = blocking(best)
        learned = crowd(best) - blocked
        leans = sorted(k for k in learned if k in ready)
        needs = ways(key, said_in) if others(best) or leans else None
        if not others(best):
            ready[key] = learned
        taken.update(dict.fromkeys(span(best.cue), best.cue))
        cue = cues[best.cue]
        sent = [best.front]
        if (language == "ja" and not best.phrase and key[0] != best.front and (
                key[0] not in spelled or plan_rules.written_orth(key[0], key[0], best.surface) == best.front)):
            sent.append(key[0])     # Surasura's Word as well, where no word here is written so (IS:235)
        words.append({
            "word": key[0], "reading": key[1], "orth": plan_rules.written_orth(key[0], best.orth, best.surface), "surface": best.surface, "sent": sent,
            "front_reading": front_reading(best, key, language, getattr(cues, "formal", None)),
            "kind": "phrase" if best.phrase else "word", "name": bool(name),
            "line_start": seconds(cue.start), "line_end": seconds(cue.end),
            "line_text": line_of(best.cue),
            "line_expansion": list(card(best.cue)[1]),
            "line_skip": list(card(best.cue)[4]),
            "predicted_class": (predicted_class(best.token, best.phrase, best.neighbours) if language == "ja"
                                else None),
            "other_new": others(best),
            "leans": [list(k) for k in leans],
            "young": round(fresh(best), 4),     # Kantan-SD: the line's young words, weighed (the runner's Best: its own line)
            # Michi-CK2 (Sonic's lean A, 2026-11-18): on the list (at your level) or an i+1 word below it — the ✓
            # chip's hover counts each kind honestly (`card_chip`, from the job's `picked`)
            "listed": (key in listed) if on_list else None,
            "first_spelling": first_spelling(uses, best),
        })
        if needs is not None:
            words[-1]["needs"] = needs
        if blocked and not lost(best):
            below[key] = blocked
        if books:
            unit = unit_card(best.cue) if units is not None else None
            words[-1].update(named=unit.named if unit is not None else None, room=room(best.cue, key),
                             sides=sides(best.cue))
            if unit is not None and unit.led:
                words[-1]["led"] = unit.led     # the dots its sentence starts with: put back on the card (`book_units.led_in`)
            if swap and swap.get("pressed"):
                words[-1]["pressed"] = True     # CARD-DRILL: its card's text is that line alone (`lineup.split`)
    for w in words if unlock else ():       # Junban brings a card's unlocking word (a listed one) right before it
        key = (w["word"], w["reading"])
        mine, blocked = places.get(key, off), below.get(key)
        if blocked and all(k in ready and k in places and all(places.get(x, off) < mine for x in ready[k])
                           for k in blocked):
            w["leans"], w["other_new"] = w["leans"] + [list(k) for k in sorted(blocked)], 0
    return {"words": words, "not_offered": not_offered}


def carded(language, settings, decks=()):
    """(card keys, where they came from) — every word that has a card, as a card's word and its kana fold: from Anki
    itself when it answers ("anki": the known sync's decks and `decks`, suspended cards too — a card is a card), else
    from the backlog the last sync saved ("backlog"). Read-only on Anki. Only the notes no sync has read yet are
    fetched: the known words' (KnownWord.json names their notes) and the backlog's are keyed already."""
    from app import anki_connect, anki_sync
    backlog = anki_sync.load_backlog(language)                  # one parse: its notes and its keys
    saved = backlog.get("notes")
    saved = saved if isinstance(saved, dict) else {}
    keys = anki_sync.backlog_keys(language, backlog)
    scope = [d for d in list((settings.get("anki_sync_decks") or {}).get(language) or []) + list(decks) if d]
    fields = list((settings.get("anki_sync_fields") or {}).get(language) or [])
    url = anki_connect.address(settings)
    if not scope or os.environ.get("SURASURA_NO_ANKI_SYNC") or not anki_connect.probe(url, timeout=2).get("ok"):
        return keys, "backlog"
    try:
        query = " OR ".join(f'deck:"{anki_connect.escape_query(d)}"' for d in dict.fromkeys(scope))
        ids = anki_connect.find_notes(url, f"({query})")
        # Anki answers: only cards still there count — a card deleted since the last sync no longer blocks its word
        live = {str(n) for n in ids}
        keys = {str(k) for n, entry in saved.items() if n in live and isinstance(entry, dict)
                for k in entry.get("keys") or () if k}
        read = set(saved)
        try:
            _data, words = anki_sync._read_known_file(language)
        except anki_sync._KnownFileError:
            words = None
        read |= {str(w.get("ankiNoteId")) for w in words or () if isinstance(w, dict) and w.get("ankiNoteId")}
        todo = [n for n in ids if str(n) not in read]
        for note in anki_connect.notes_info(url, todo) if todo else ():
            entry = anki_sync._backlog_entry(note, fields, language)
            if entry is not None:
                keys.update(entry["keys"])
    except anki_connect.AnkiError:
        return keys, "backlog"
    return keys, "anki"
