"""A card's clip is cut from the same stretch of cues the journey's ▶ plays (LINEUP-CUT, after LINEUP-CUE).

LINEUP-CUE made `lineup.span` play `_near`'s whole stretch: a book line cut at its commas into short and long cues
plays its short first, middle and last cues too. Connect's card cut (`lineup.place`, the cue a picked word's card is
cut from) still walked the line's run of long cues from its first (`_run`): it stopped at the first short cue, so a
word said after a short middle cue got no clip and went as the book (no sentence audio), and a word in a short cue of
the line got none either. *Add audio* / *Card sound* (`add_audio.place`) looked in the stretch's long cues only.

Now both read the stretch (`lineup._stretch`): every cue of it, any length, in one audio file. B-14 holds: two of the
line's cues holding the word is no answer, never a guess.

What a wrong answer would cost a learner: a card from a book line with no sentence audio though the narrator says it
(the old answer), or a clip of another cue than the one saying the word.

Real data: the reported shape (a narrator's own subtitle cut at commas, its times as they were; the sentences our own).
"""

import pytest

from app.connect import add_audio, lineup

# A line said over five cues: a short first clause, a long one, a short one between, a long one, a short last one.
LINE = {
    "ja": ("壁は白くて、重そうな鉄の扉が正面にあり、窓は、天井の近くに小さく開いていて、光が入る。",
           ["彼女は目を閉じて、静かに息をついた。", "壁は白くて", "重そうな鉄の扉が正面にあり", "窓は",
            "天井の近くに小さく開いていて", "光が入る", "ここはどこだろうかと考えた。"]),
    "zh": ("墙壁是白的，正面有一扇看起来很结实的门，窗户，在天花板附近开着一个小口，光照进来。",
           ["她闭上酒红色的眼睛，一滴泪水落了下来。", "墙壁是白的", "正面有一扇看起来很结实的门", "窗户",
            "在天花板附近开着一个小口", "光照进来", "这里是哪里，她想了想。"]),
}
# A word of each cue of the line (as the line writes it), and one said in two of its cues.
WORDS = {
    "ja": {"before": "白く", "first": "扉", "between": "窓", "after": "天井", "last": "光", "twice": "に"},
    "zh": {"before": "白的", "first": "门", "between": "窗户", "after": "天花板", "last": "光", "twice": "一"},
}
TIMES = [(10646.078, 10652.064), (10666.686, 10668.0), (10668.0, 10670.4), (10670.5, 10671.1), (10671.1, 10673.9),
         (10673.9, 10674.8), (10675.4, 10678.0)]
CUE_OF = {"before": 1, "first": 2, "between": 3, "after": 4, "last": 5}


def _cues(language, audio=("book.m4b",) * 7):
    rows = LINE[language][1]
    return [lineup.Cue(audio[n], "book.srt", start, end, lineup.clean(text), n + 1)
            for n, (text, (start, end)) in enumerate(zip(rows, TIMES))]


def test_the_lines_shape_is_long_cues_with_short_ones_first_between_and_last():
    # (the shape the bug needs: short (< MIN_CHARS) cues at the line's start, between its long ones and at its end)
    for language in LINE:
        lengths = [len(lineup.clean(t)) < lineup.MIN_CHARS for t in LINE[language][1][1:6]]
        assert lengths == [True, False, True, False, True], language
        # (and the cues say the line whole, in order: `_near`'s stretch is cues 1–5)
        assert "".join(lineup.clean(t) for t in LINE[language][1][1:6]) == lineup.clean(LINE[language][0])


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_word_said_after_a_short_middle_cue_is_cut_from_its_own_cue(language):
    """The reported bug: the word's cue comes after a short cue between two long ones — the card was cut from nothing
    (it went as the book). Now it is cut from its own cue, as the ▶ plays it."""
    line, found = LINE[language][0], _cues(language)
    cue = lineup.place(line, WORDS[language]["after"], lineup.Book(found))
    assert cue == found[CUE_OF["after"]]
    assert lineup.place(line, WORDS[language]["after"], found) == found[CUE_OF["after"]]     # (a plain list too)


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("where", ["before", "first", "between", "after", "last"])
def test_every_cue_the_journey_plays_cuts_the_card_of_the_word_it_says(language, where):
    """The card cut and the ▶ read one stretch: each cue of the line — short or long, first, between or last — is the
    clip of the word it alone says, and the ▶ plays from the first to the last of them."""
    line, found = LINE[language][0], _cues(language)
    book = lineup.Book(found)
    assert lineup.place(line, WORDS[language][where], book) == found[CUE_OF[where]]
    assert add_audio.place(line, WORDS[language][where], book) == found[CUE_OF[where]]
    assert lineup.span(line, book) == ("book.m4b", TIMES[1][0], TIMES[5][1])


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_word_two_cues_of_the_line_say_is_still_no_answer(language):
    """B-14: the stretch is wider now, never a guess — a word two of the line's cues hold (one on each side of the
    short cue between: the old walk stopped there and took the first) has no clip, and a word the line doesn't say has
    none."""
    line, found = LINE[language][0], _cues(language)
    twice = WORDS[language]["twice"]
    assert sum(twice in c.text for c in found[1:6]) == 2
    assert lineup.place(line, twice, found) is None
    assert add_audio.place(line, twice, found) is None
    assert lineup.place(line, {"ja": "猫", "zh": "猫"}[language], found) is None


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_no_word_is_the_line_whole_and_its_unit_still_names_its_cue(language):
    """No spelling (`place(line, None)`): two or more cues of the stretch is no answer, as before; Anki Miner's own unit
    still names the cue first (a unit of the short cue between included)."""
    line, found = LINE[language][0], _cues(language)
    assert lineup.place(line, None, found) is None
    assert lineup.place(line, WORDS[language]["between"], found, unit=4) == found[3]
    assert lineup.place(line, WORDS[language]["after"], found, unit=4) == found[CUE_OF["after"]]  # (not its unit's)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_stretch_never_runs_into_the_next_audio_file(language):
    """A stretch is one audio file's (as the ▶'s): a line whose later cues are another file's is cut only from the
    first file's cues — a word in the other file's cue has no clip; the ▶ stops at the file's last cue too."""
    line = LINE[language][0]
    found = _cues(language, audio=("one.m4b",) * 4 + ("two.m4b",) * 3)
    book = lineup.Book(found)
    assert lineup.place(line, WORDS[language]["first"], book) == found[2]
    assert lineup.place(line, WORDS[language]["between"], book) == found[3]
    assert lineup.place(line, WORDS[language]["after"], book) is None
    assert lineup.span(line, book) == ("one.m4b", TIMES[1][0], TIMES[3][1])


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_split_sends_the_word_after_the_short_cue_with_its_cues_audio_not_as_the_book(language, tmp_path):
    """Connect's split: the word after the short middle cue now goes as its cue's audio episode, its card cut at that
    cue's times — no longer with the book's words (no sentence audio)."""
    audio, srt = tmp_path / "book.m4b", tmp_path / "book.srt"
    audio.write_bytes(b"\0")
    rows = LINE[language][1]

    def stamp(t):
        return "%02d:%02d:%02d,%03d" % (t // 3600, t % 3600 // 60, t % 60, round(t % 1 * 1000))
    srt.write_text("".join(f"{n}\n{stamp(a)} --> {stamp(b)}\n{text}\n\n"
                           for n, (text, (a, b)) in enumerate(zip(rows, TIMES), 1)), encoding="utf-8")
    state = {"status": lineup.DONE, "grade": "A",
             "files": [{"status": "synced", "audio_file": str(audio), "subtitle_file": str(srt)}]}
    word = {"line_text": LINE[language][0], "surface": WORDS[language]["after"]}
    assert lineup.usable(state)
    groups, rest = lineup.split([word], state)
    assert rest == []
    [(key, [sent])] = groups.items()
    assert key == (str(audio), str(srt))
    assert (sent["line_start"], sent["line_end"]) == pytest.approx(TIMES[CUE_OF["after"]])


# A line whose word is said in its short first clause and again in its long cue (a shape the report's census found;
# the sentences our own).
TWICE = {
    "ja": ("疲れた背中、けれどその背中が今日はとても大きく見えた。", "背中",
           ["疲れた背中", "けれどその背中が今日はとても大きく見えた"]),
    "zh": ("疲惫的背影，但那个背影今天看起来很高大。", "背影", ["疲惫的背影", "但那个背影今天看起来很高大"]),
}


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_word_its_short_clause_and_its_long_cue_both_say_is_cut_from_the_long_cue(language):
    """The stretch's long cues first: a word said in the line's short first clause and again in its long cue keeps the
    long cue's clip (as before LINEUP-CUT) — never no answer because the short one says it too; a word only the short
    clause says is cut from it."""
    line, word, rows = TWICE[language]
    found = _cues(language)[:1] + [lineup.Cue("book.m4b", "book.srt", 20.0, 21.4, lineup.clean(rows[0]), 2),
                                   lineup.Cue("book.m4b", "book.srt", 21.4, 25.0, lineup.clean(rows[1]), 3)]
    assert len(found[1].text) < lineup.MIN_CHARS <= len(found[2].text)
    book = lineup.Book(found)
    assert lineup.place(line, word, book) == found[2]
    assert add_audio.place(line, word, book) == found[2]
    only = {"ja": "疲れ", "zh": "疲惫"}[language]
    assert lineup.place(line, only, book) == found[1]
    assert add_audio.place(line, only, book) == found[1]
    assert lineup.place(line, None, book) == found[2]                  # (no word: its one long cue, as before)
    assert add_audio.place(line, None, book) == found[2]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_cue_of_exactly_min_chars_counts_as_long(language):
    """The edge of the tier: a cue of MIN_CHARS letters is a long cue (as `Book.inside` counts it) — a word it and a
    one-letter-shorter first clause both say is cut from it, never no answer."""
    line, word, short, long = {
        "ja": ("小さな白い猫が、白い猫は庭で寝る。", "猫", "小さな白い猫が", "白い猫は庭で寝る"),
        "zh": ("一只小白猫走来，白猫在院子里睡觉。", "猫", "一只小白猫走来", "白猫在院子里睡觉"),
    }[language]
    assert len(lineup.clean(short)) == lineup.MIN_CHARS - 1 and len(lineup.clean(long)) == lineup.MIN_CHARS
    found = _cues(language)[:1] + [lineup.Cue("book.m4b", "book.srt", 30.0, 31.6, lineup.clean(short), 2),
                                   lineup.Cue("book.m4b", "book.srt", 31.6, 33.5, lineup.clean(long), 3)]
    assert lineup.place(line, word, found) == found[2]
    assert add_audio.place(line, word, found) == found[2]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_line_said_twice_in_the_book_is_cut_from_its_first_place_and_add_audio_answers_none(language):
    """The line said whole in two places (a repeated passage): Connect's pick cuts from the book's first place, as its
    ▶ plays it; *Add audio* finds the word in both places' cues: no answer (B-14), as before."""
    line, word = LINE[language][0], WORDS[language]["after"]
    once = _cues(language)
    found = once + [c._replace(start=c.start + 100.0, end=c.end + 100.0, unit=c.unit + 7) for c in once]
    book = lineup.Book(found)
    assert lineup.place(line, word, book) == found[CUE_OF["after"]]
    assert lineup.span(line, book) == ("book.m4b", TIMES[1][0], TIMES[5][1])
    assert add_audio.place(line, word, book) is None
