"""A shared cue's variant (b): where a book line's clip starts when its first words are not a cue of its own.

The journey's ▶ on a book's line plays the cues of the line that sit wholly inside it, MIN_CHARS or longer
(`lineup.span`). A line whose first words are said in a short cue of their own (a reported line: its first clause, 6
letters, a cue alone, then the rest) or in a cue that also says the end of the sentence before
(the audiobook's subtitle lumps them) starts at the next cue: the learner hears it from its second half.

Variant (b), switchable and off by default (`lineup.SHARED_CUE`; picked by ear first): the line's short cues next to its
run join it whole (their own times: exact), and a head said in a shared cue starts where it falls in that cue by its
letters, `SHARED_LEAD` early, never before the cue's start; a tail in the next cue the same way, late. Today's
behaviour stays the default, byte for byte.

What a wrong answer would cost a learner: the line's first words missing (today), or a clip that opens on the sentence
before (an early start), or a variant that changes the default before it has been heard.

Real data: the reported shape (its cues' times as the audiobook's own subtitle had them; the sentences our own), and the
shared-cue shape: a cue that ends one sentence and starts the next.
"""

import pytest

from app.connect import lineup


def _cues(rows, audio="book.m4b"):
    return [lineup.Cue(audio, "book.srt", start, end, lineup.clean(text)) for text, start, end in rows]


# The reported shape: the line's head is a short cue of its own (fewer letters than MIN_CHARS), the times as they were.
FLAGGED = {
    "ja": ("壁は白くて、重そうな鉄の扉が正面にある。",
           [["彼女は目を閉じて、静かに息をついた。", 10646.078, 10652.064],
            ["壁は白くて", 10666.686, 10669.184], ["重そうな鉄の扉が正面にある", 10669.184, 10672.032],
            ["ここは", 10672.542, 10674.4]]),
    "zh": ("墙壁是石头砌的，正面有一扇看起来很结实的门。",
           [["她闭上酒红色的眼睛，一滴泪水落了下来。", 10646.078, 10652.064],
            ["墙壁是石头砌的", 10666.686, 10669.184], ["正面有一扇看起来很结实的门", 10669.184, 10672.032],
            ["这里是", 10672.542, 10674.4]]),
}
# The shared-cue shape: the line's head said in the cue that ends the sentence before.
SHARED = {
    "ja": ("床は冷たい板張りで、小さな窓が天井の近くにある。",
           [["目を覚ますと、知らない部屋にいた。", 0.0, 3.0], ["体は少し痛む。床は冷たい板張りで、", 3.2, 7.0],
            ["小さな窓が天井の近くにある。", 7.1, 9.5], ["扉は一つだけだった。", 9.7, 11.0]], "体は少し痛む"),
    "zh": ("地板是冰冷的木板，小窗户在天花板附近。",
           [["我醒来的时候，在一个陌生的房间里。", 0.0, 3.0], ["身体有点痛。地板是冰冷的木板，", 3.2, 7.0],
            ["小窗户在天花板附近。", 7.1, 9.5], ["门只有一扇。", 9.7, 11.0]], "身体有点痛"),
}


@pytest.fixture
def estimate(monkeypatch):
    monkeypatch.setattr(lineup, "SHARED_CUE", "estimate")


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_today_stays_the_default_and_a_shared_or_short_head_is_still_cut(language):
    """Nothing changes until one is picked: the default starts at the line's first long cue, as before."""
    assert lineup.SHARED_CUE == "today"
    line, rows = FLAGGED[language]
    assert lineup.span(line, _cues(rows)) == ("book.m4b", 10669.184, 10672.032)
    line, rows, _before = SHARED[language]
    assert lineup.span(line, _cues(rows)) == ("book.m4b", 7.1, 9.5)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_head_said_in_a_short_cue_of_its_own_joins_the_clip_at_that_cues_start(language, estimate):
    """The reported shape: the line's first words are a whole cue (too short to be looked up alone) right before the
    line's run — it joins whole, at its own start: no estimate, nothing of the sentence before."""
    line, rows = FLAGGED[language]
    assert lineup.span(line, _cues(rows)) == ("book.m4b", 10666.686, 10672.032)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_head_in_a_cue_shared_with_the_sentence_before_starts_at_its_letters_share_a_little_early(language, estimate,
                                                                                                    monkeypatch):
    """The head starts where its letters fall in the shared cue (the cue's time split by its letters), SHARED_LEAD
    early; with no lead, exactly there."""
    line, rows, before = SHARED[language]
    shared = lineup.clean(rows[1][0])
    at = 3.2 + 3.8 * len(lineup.clean(before)) / len(shared)
    where = lineup.span(line, _cues(rows))
    assert where[0] == "book.m4b" and where[2] == 9.5
    assert where[1] == pytest.approx(at - lineup.SHARED_LEAD)
    assert 3.2 < where[1] < 7.1
    monkeypatch.setattr(lineup, "SHARED_LEAD", 0.0)
    assert lineup.span(line, _cues(rows))[1] == pytest.approx(at)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_early_lead_never_starts_before_the_shared_cue(language, estimate, monkeypatch):
    """A lead longer than the sentence before's share stops at the cue's own start (never into another cue)."""
    line, rows, _before = SHARED[language]
    monkeypatch.setattr(lineup, "SHARED_LEAD", 5.0)
    assert lineup.span(line, _cues(rows))[1] == 3.2


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_tail_in_a_short_or_shared_next_cue_ends_the_clip_whole_or_a_little_late(language, estimate):
    """The same rule at the line's end: a short whole cue after the run joins at its own end; a tail said at the start
    of a cue shared with the sentence after ends where its letters fall, SHARED_LEAD late, never past the cue."""
    line, rows, _before = SHARED[language]
    # the line's last words (天井の近くにある / 在天花板附近) said at the start of a cue that goes on to the next line
    tail = {"ja": "天井の近くにある。", "zh": "在天花板附近。"}[language]
    head = lineup.clean(line)[:-len(lineup.clean(tail))]
    nxt = rows[3][0]
    mixed = [rows[0], [line[:len(line) - len(tail)], 3.2, 6.0], [tail + nxt, 6.0, 9.0]]
    shared = lineup.clean(mixed[2][0])
    at = 6.0 + 3.0 * len(lineup.clean(tail)) / len(shared)
    assert lineup.span(line, _cues(mixed)) == pytest.approx(("book.m4b", 3.2, at + lineup.SHARED_LEAD))
    assert lineup.clean(mixed[1][0]) == head
    short = [rows[0], [line[:len(line) - len(tail)], 3.2, 6.0], [tail, 6.0, 7.5], [nxt, 7.6, 9.0]]
    assert lineup.span(line, _cues(short)) == ("book.m4b", 3.2, 7.5)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_head_the_cue_before_doesnt_say_and_another_file_keep_todays_start(language, estimate):
    """No guess where the cue before doesn't end with the line's head (a passage the narrator said otherwise), and
    never into another audio file."""
    line, rows, _before = SHARED[language]
    other = [rows[0], ["まったく別の文が入っている。" if language == "ja" else "完全是另一句话。", 3.2, 7.0]] + rows[2:]
    assert lineup.span(line, _cues(other))[1] == 7.1
    split = _cues(rows[:2], "part1.m4b") + _cues(rows[2:], "part2.m4b")
    assert lineup.span(line, split) == ("part2.m4b", 7.1, 9.5)
