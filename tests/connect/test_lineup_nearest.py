"""LINEUP-NEAREST (3.0): a book line's cue is where the line is said, never the first cue anywhere in the book that
sits inside it.

The report (RR-5ZAX2G, found by LINEUP-CUE): six lines of a light novel's vol. 1 that hold the organisation's name all
played one cue chapters earlier — the name said alone, 2759 s in — because the line → cue look-up (`lineup._first`)
took the book's first cue inside the line, and a narrator's subtitle cut at commas leaves the name the line's only
cue MIN_CHARS or longer. Connect's card cuts (`lineup.place`) read the same look-up, so a card from such a line got
another line's audio. Now the cue whose neighbours go on saying the line wins; a line said whole somewhere still
takes the first place that says it whole; two places that each say only the same part of it are no answer (the
journey shows no ▶, the card goes as the book), never a guess.

What a wrong answer would cost a learner: a ▶ (or a card's sentence audio) that says another line — a name shouted
chapters before — while the text on screen says this one; or, the other way, no clip for a line the narrator says.

Real data: a line-up of a Japanese and a Chinese audiobook (`Test Resources/<lang>/audiobook_sync/repeated_name.srt`)
in the report's shape — a narrator's own subtitle cut at commas, the name said alone early and late, and inside a line
forty minutes in.
"""
import os

import pytest

from app.connect import add_audio, lineup

RESOURCES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Test Resources")

# The book's lines: (said alone early, said over four cues forty minutes in, in the book but never said, the second
# line's first cue MIN_CHARS or longer, its last, a word of the second line)
LINES = {
    "ja": ("「峨眉山に棲む鉄冠子！」", "しかし、なぜこの老人は『峨眉山に棲む鉄冠子』を名乗るのか。",
           "杜子春は『峨眉山に棲む鉄冠子』の弟子になりました。", 8, 8, "鉄冠子"),
    "zh": ("「终南山的铁冠道人！」", "可是，这个老人为什么自称『终南山的铁冠道人』呢？",
           "杜子春拜『终南山的铁冠道人』为师。", 7, 8, "自称"),
}


def _cues(language):
    """The line-up's cues as Connect reads them (`lineup.cues`' shape: the SRT's text cleaned, numbered from 1)."""
    path = os.path.join(RESOURCES, language, "audiobook_sync", "repeated_name.srt")
    return [lineup.Cue(path[:-4] + ".m4b", path, a, z, lineup.clean(t), n)
            for n, (a, z, t) in enumerate(lineup.srt_cues(path), 1)]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_line_holding_a_name_said_alone_earlier_plays_its_own_cues_not_the_first_anywhere(language):
    """Red before: the line forty minutes in played cue 3 (9.0 s, the name shouted alone) — the book's first cue
    inside it. Its own cues (6–9) say all of it; its clip is theirs, from its first to its last (LINEUP-CUE: the short
    ones join whole)."""
    found = _cues(language)
    book = lineup.Book(found)
    alone, line, _skipped, first, last, _word = LINES[language]
    by_n = {c.unit: c for c in found}
    assert lineup.span(line, book) == (by_n[6].audio, by_n[6].start, by_n[9].end)      # (all four: short ones too)
    assert lineup.span(line, found) == lineup.span(line, book)             # (a plain list: the same answer)
    assert lineup.span(line, book)[1] >= 2460.0                           # forty minutes in, never 9.0 s
    assert lineup.span(alone, book) == (by_n[3].audio, 9.0, 10.4)         # said alone: its first cue, as before


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_card_cut_from_that_line_takes_its_own_cue(language):
    """Connect's pick (`place`, `split`): a card of a word of that line is cut from the line's own cue, never the
    name shouted at the start of the book."""
    found = _cues(language)
    alone, line, _skipped, first, last, word = LINES[language]
    by_n = {c.unit: c for c in found}
    held = [c for c in (by_n[first], by_n[last]) if lineup.clean(word) in c.text]
    assert lineup.place(line, word, lineup.Book(found)) == held[0]
    alone_in_run = by_n[first] if first == last else None          # (no word: the run's one cue, two are no answer)
    assert lineup.place(line, None, lineup.Book(found)) == alone_in_run
    state = {"status": lineup.DONE, "files": []}
    words = [{"word": word, "surface": word, "line_text": line}]
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(lineup, "usable", lambda _s: True)
        mp.setattr(lineup, "cues", lambda _s: found)
        groups, rest = lineup.split(words, state)
    assert rest == [] and [w["line_start"] for ws in groups.values() for w in ws] == [held[0].start]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_line_the_narrator_never_says_gets_no_clip_where_two_places_say_only_its_name(language):
    """A line of the book that isn't in the audiobook (a passage skipped) holding the name: three places say the name,
    none more of the line — no answer, as for a line the line-up doesn't say (red before: cue 3's clip)."""
    found = _cues(language)
    _alone, _line, skipped, _first, _last, word = LINES[language]
    assert lineup.span(skipped, lineup.Book(found)) is None
    assert lineup.place(skipped, word, lineup.Book(found)) is None
    assert lineup.place(skipped, None, found) is None


def _book_of(*texts, audio=None):
    return [lineup.Cue((audio or {}).get(k, "a.m4b"), "a.srt", float(k), k + 0.9, lineup.clean(t))
            for k, t in enumerate(texts)]


def near_walk(found, want):
    """`lineup._near` as a plain walk over every cue — the reference the index's answers are checked against
    (tests/connect/test_book_once.py, test_add_audio.py): for each cue inside `want` (MIN_CHARS or longer), the
    neighbours in its audio file that go on saying `want` around each place its letters sit; the places saying the
    most -> [(a, b, [its cues inside `want`], its first cue, its last)], by their first cue."""
    places = {}
    for k, cue in enumerate(found):
        if not cue.text or len(cue.text) < lineup.MIN_CHARS or cue.text not in want:
            continue
        top = None
        for at in [i for i in range(len(want)) if want.startswith(cue.text, i)]:
            a, b, lo, hi = at, at + len(cue.text), k, k
            while lo > 0 and found[lo - 1].audio == cue.audio and found[lo - 1].text and \
                    want[:a].endswith(found[lo - 1].text):
                lo -= 1
                a -= len(found[lo].text)
            while hi + 1 < len(found) and found[hi + 1].audio == cue.audio and found[hi + 1].text and \
                    want[b:].startswith(found[hi + 1].text):
                hi += 1
                b += len(found[hi].text)
            if top is None or b - a > top[1] - top[0]:
                top = (a, b, lo, hi)
        places.setdefault(top[2:], (top[0], top[1], [], top[2], top[3]))[2].append(k)
    most = max((b - a for a, b, *_rest in places.values()), default=0)
    return sorted((p for p in places.values() if p[1] - p[0] == most), key=lambda p: p[2][0])


def test_a_line_said_whole_later_beats_a_part_of_it_said_earlier_ja_and_zh():
    """Before: a cue inside the line earlier in the book answered before the line's own cue (the old walk's edge). The
    line said whole — its own cue, or its cues in a row — is where it is said."""
    for whole, part, other in (("本当にありがとうございました", "ありがとうございました", "全然関係のない別の話です"),
                               ("今天真的非常感谢你的帮助", "非常感谢你的帮助", "跟这件事完全没有关系")):
        found = _book_of(part, other, whole)
        assert lineup.place(whole, None, lineup.Book(found)) == found[2]
        assert lineup.span(whole, found) == ("a.m4b", 2.0, 2.9)
        head, tail = whole[:len(whole) - len(part)], part          # the line said over two cues, later
        found = _book_of(part, other, head, tail)
        assert lineup.span(whole, found) == ("a.m4b", 2.0, 3.9)     # (its short head joins: LINEUP-CUE)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_line_that_is_its_own_cue_never_plays_an_earlier_line_holding_its_words(language):
    """The report's vol. 2 (found while re-placing its lines): a short line that is a cue of its own 22 minutes in
    played an earlier line that holds its words (a name inside a longer greeting) — the first cue holding it came first
    in the book. The line's own cue, or its own cues in a row, come before a cue holding it with another line's words;
    *Add audio* the same (a card cut from the sentence's own cues, never the other line's)."""
    holder, own = {"ja": ("「あなたが洛陽一の大金持ち、杜子春さんですか？」", "「洛陽一の大金持ち、杜子春。」"),
                   "zh": ("「您就是洛阳第一的大财主杜子春先生吗？」", "「洛阳第一的大财主杜子春。」")}[language]
    assert len(lineup.clean(own)) >= lineup.MIN_CHARS                      # (a shorter line is only ever its own cue)
    other = {"ja": "まったく関係のない文章です", "zh": "跟这件事完全没有关系"}[language]
    found = _book_of(holder, other, own)
    assert lineup.span(own, found) == ("a.m4b", 2.0, 2.9)
    assert lineup.place(own, None, lineup.Book(found)) == found[2]
    head, tail, form = {"ja": ("峨眉山に棲む仙人の一番弟子", "杜子春だ", "一番弟子"),
                        "zh": ("峨眉山上仙人的大弟子", "杜子春", "大弟子")}[language]
    earlier = {"ja": "おれこそが、峨眉山に棲む仙人の一番弟子、杜子春だ", "zh": "我就是峨眉山上仙人的大弟子杜子春"}[language]
    line = "「" + head + "、" + tail + "。」"
    found = _book_of(earlier, other, head, tail)
    assert lineup.span(line, found) == ("a.m4b", 2.0, 3.9)             # (its short tail joins: LINEUP-CUE)
    assert add_audio.place(line, form, found) == found[2]                    # red before: the earlier line's cue
    assert add_audio.place(line, tail, found) == found[3]       # (LINEUP-CUT: its short cue, the ▶'s, says it alone)


def test_the_same_line_said_twice_whole_plays_the_first_and_a_part_said_twice_none():
    """Ties: a line said whole in two places (a repeated line: the same words) takes the first, as before; two places
    saying the same part of it, each with neighbours that say no more, are no answer; a neighbour in the next audio
    file never counts as saying the rest (a run never crosses a file), before the line's cue or after it."""
    head, name, tail = "しかし", "峨眉山に棲む鉄冠子", "を名乗るのか"
    line = head + name + tail
    found = _book_of(head, name, tail, "まったく関係のない文章です", head, name, tail)
    assert lineup.span(line, found) == ("a.m4b", 0.0, 2.9)       # (its short cues join: LINEUP-CUE)
    found = _book_of("おれは", name, "まったく関係のない文章です", "ええ", name, "了解です")
    assert lineup.span(line, found) is None and lineup.place(line, name, found) is None
    found = _book_of(head, name, "まったく関係のない文章です", name, tail, audio={0: "b.m4b"})
    assert lineup.span(line, found) == ("a.m4b", 3.0, 4.9)       # (cue 0, the head, is in another file: 3 says more)
    found = _book_of(name, tail, "まったく関係のない文章です", name, audio={1: "b.m4b"})
    assert lineup.span(line, found) is None                       # (cue 1's tail is in another file: a tie)
    found = _book_of(name, "まったく関係のない文章です")
    assert lineup.span(line, found) == ("a.m4b", 0.0, 0.9)        # one place says part of it: as before
    twice = name + "ああ" + name + tail                              # the name twice in the line: its cue is
    found = _book_of("まったく関係のない文章です", "ああ", name, tail, "全然別の話をしよう", name)   # the second
    assert lineup.span(twice, found) == ("a.m4b", 1.0, 3.9)       # (where its neighbours go on with the line)


def test_of_two_places_saying_the_line_whole_the_first_in_the_book_answers_its_own_cue_or_its_cues():
    """A line that is a cue of its own in one place and said over its cues in a row in another: the first in the book,
    whichever kind (the same words in both)."""
    head, rest = "しかし", "峨眉山に棲む鉄冠子を名乗るのか"
    line = head + rest
    found = _book_of(head, rest, "まったく関係のない文章です", line)
    assert lineup.span(line, found) == ("a.m4b", 0.0, 1.9)       # (its short head joins: LINEUP-CUE)
    found = _book_of(line, "まったく関係のない文章です", head, rest)
    assert lineup.span(line, found) == ("a.m4b", 0.0, 0.9)
