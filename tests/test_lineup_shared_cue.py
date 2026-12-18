"""Where a book line's clip starts and ends when its first (last) words are not a long cue of its own (LINEUP-CUE).

The journey's ▶ on a book's line plays the line's run of cues (`lineup.span`). A line whose first words are said in a
short cue of their own (the reported line: its first clause, 6 letters, a cue alone, then the rest) or in a cue that
also says the end of the sentence before (the audiobook's subtitle lumps them) used to start at its first long cue: the
learner heard it from its second half.

The default since Sonic's pick by ear (2026-12-17): the line's whole cues around its run join it with their own times
(exact, no guess) — a short head, a short tail, a short cue between two long ones; a head said in a shared cue starts
where its letters fall in that cue, moved to the pause there (the sentence's edge: the clip starts PAUSE_LEAD before
the line's first sound), else at the letters' share itself, no lead; a tail the same way, at its end.

What a wrong answer would cost a learner: the line's first (last) words missing, or a clip that opens on the sentence
before, or one that cuts into the line's own first word (a pause the snap took that is not the sentence's edge).

Real data: the reported shape (its cues' times as the audiobook's own subtitle had them; the sentences our own), and the
shared-cue shape: a cue that ends one sentence and starts the next. The pauses are a narrator's (a loudness floor with
speech over it), made here as samples: no audiobook's audio is in the repo.
"""

import array
import math
import random
import shutil
import wave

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
TAIL = {"ja": "天井の近くにある。", "zh": "在天花板附近。"}


def _guess(rows, before):
    """The letters' share: where the head starts in the shared cue (3.2–7.0 s) by its letters."""
    shared = lineup.clean(rows[1][0])
    return 3.2 + 3.8 * len(lineup.clean(before)) / len(shared)


def _hears(*gaps):
    asked = []

    def hear(audio, start, end):
        asked.append((audio, start, end))
        return list(gaps)
    hear.asked = asked
    return hear


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_head_said_in_a_short_cue_of_its_own_joins_the_clip_at_that_cues_start(language):
    """The reported shape, by default: the line's first words are a whole cue (too short to be looked up alone) right
    before the line's run — it joins whole, at its own start: no estimate, nothing of the sentence before, no audio
    read."""
    line, rows = FLAGGED[language]
    hear = _hears((10660.0, 10666.6))
    assert lineup.span(line, _cues(rows), hear) == ("book.m4b", 10666.686, 10672.032)
    assert lineup.span(line, _cues(rows)) == ("book.m4b", 10666.686, 10672.032)
    assert hear.asked == []


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_tail_said_in_a_short_cue_of_its_own_ends_the_clip_at_that_cues_end(language):
    """The same at the line's end: its last words a short cue of their own after the run join whole."""
    line, rows, _before = SHARED[language]
    tail = {"ja": "近くにある。", "zh": "附近。"}[language]
    short = [rows[0], [line[:len(line) - len(tail)], 3.2, 6.0], [tail, 6.0, 7.5], [rows[3][0], 7.6, 9.0]]
    assert len(lineup.clean(tail)) < lineup.MIN_CHARS
    assert lineup.span(line, _cues(short)) == ("book.m4b", 3.2, 7.5)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_line_cut_at_every_comma_plays_whole_short_cues_first_between_and_last(language):
    """LINEUP-NEAREST's review (R1): `_run` takes long cues only, so a short first clause was dropped and the run
    stopped at a short clause between two long ones — the clip ended mid-line. Each short cue joins whole."""
    line = {"ja": "壁は白くて、重そうな鉄の扉が正面にあり、窓は、上にある。",
            "zh": "墙壁是白的，正面有一扇看起来很结实的门，窗户，在上面。"}[language]
    parts = {"ja": ["壁は白くて", "重そうな鉄の扉が正面にあり", "窓は", "上にある"],
             "zh": ["墙壁是白的", "正面有一扇看起来很结实的门", "窗户", "在上面"]}[language]
    rows = [FLAGGED[language][1][0], [parts[0], 20.0, 21.5], [parts[1], 21.5, 24.0], [parts[2], 24.1, 24.8],
            [parts[3], 24.8, 26.3], FLAGGED[language][1][3]]
    rows[-1] = [rows[-1][0], 26.9, 28.0]
    assert [len(lineup.clean(p)) < lineup.MIN_CHARS for p in parts] == [True, False, True, True]
    assert lineup.span(line, _cues(rows)) == ("book.m4b", 20.0, 26.3)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_head_in_a_shared_cue_starts_just_before_the_pause_nearest_its_letters(language):
    """Sonic's pick (d): the letters' share is the estimate; the longest pause near it inside the shared cue is the
    sentence's edge — the clip starts PAUSE_LEAD before the line's first sound. Only the shared cue is heard."""
    line, rows, before = SHARED[language]
    guess = _guess(rows, before)
    edge = (guess - 0.6, guess - 0.25)                          # the narrator's breath before the line, 350 ms
    hear = _hears((guess + 0.2, guess + 0.4), edge, (1.0, 2.5))   # a shorter one after, one in another cue
    assert lineup.span(line, _cues(rows), hear) == pytest.approx(("book.m4b", edge[1] - lineup.PAUSE_LEAD, 9.5))
    assert hear.asked == [("book.m4b", 3.2, 7.0)]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_shared_cue_with_no_pause_near_starts_at_the_letters_share_with_no_lead(language):
    """No pause to snap to (none heard, one too short, one too far, one with no speech after it in the cue — the cue's
    own trailing silence, which would cut the head off), or nothing to hear with (no Anki Miner: no ffmpeg; a failed
    read; a damaged answer): the letters' share itself, no lead — never before the cue, never the sentence before's
    start."""
    line, rows, before = SHARED[language]
    guess = _guess(rows, before)
    for hear in (None, _hears(), _hears((guess - 0.1, guess - 0.02)), _hears((guess - 2.5, guess - 1.6)),
                 _hears((guess + 1.6, guess + 2.0)),
                 _hears((6.0, 7.4)), lambda *a: None, lambda *a: [("x",)], lambda *a: 1 / 0):
        assert lineup.span(line, _cues(rows), hear) == pytest.approx(("book.m4b", guess, 9.5))


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_pause_from_before_the_shared_cue_counts_only_inside_it(language):
    """A pause that runs from before the cue (the gap between cues) is cut to the cue: its part inside decides (the
    narrator's breath at the cue's start), and the start never leaves the cue."""
    line, rows, _before = SHARED[language]
    assert lineup.span(line, _cues(rows), _hears((2.0, 3.4)))[1] == pytest.approx(3.4 - lineup.PAUSE_LEAD)
    assert lineup.span(line, _cues(rows), _hears((2.0, 3.3)))[1] == pytest.approx(_guess(rows, _before))


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_tail_in_a_shared_next_cue_ends_just_after_the_pause_or_at_its_letters(language):
    """The rule at the line's end: a tail said at the start of a cue that goes on to the next sentence ends PAUSE_LEAD
    after the line's last sound (the pause's start), else at its letters' share; never past the cue."""
    line, rows, _before = SHARED[language]
    tail = TAIL[language]
    mixed = [rows[0], [line[:len(line) - len(tail)], 3.2, 6.0], [tail + rows[3][0], 6.0, 9.0]]
    guess = 6.0 + 3.0 * len(lineup.clean(tail)) / len(lineup.clean(mixed[2][0]))
    assert lineup.span(line, _cues(mixed)) == pytest.approx(("book.m4b", 3.2, guess))
    edge = (guess + 0.2, guess + 0.5)
    assert lineup.span(line, _cues(mixed), _hears(edge, (6.0, 6.1))) == \
        pytest.approx(("book.m4b", 3.2, edge[0] + lineup.PAUSE_LEAD))
    assert lineup.span(line, _cues(mixed), _hears((5.0, 6.3))) == pytest.approx(("book.m4b", 3.2, guess))


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_head_the_cue_before_doesnt_say_and_another_file_keep_the_runs_start(language):
    """No guess where the cue before doesn't end with the line's head (a passage the narrator said otherwise), and
    never into another audio file."""
    line, rows, _before = SHARED[language]
    other = [rows[0], ["まったく別の文が入っている。" if language == "ja" else "完全是另一句话。", 3.2, 7.0]] + rows[2:]
    assert lineup.span(line, _cues(other), _hears((3.5, 4.0)))[1] == 7.1
    split = _cues(rows[:2], "part1.m4b") + _cues(rows[2:], "part2.m4b")
    assert lineup.span(line, split, _hears((3.5, 4.0))) == ("part2.m4b", 7.1, 9.5)


def _speech(seconds, rng, loud=6000):
    """A narrator's voice as loudness: noise over the room's floor (a recording's quiet is never zero)."""
    return [int(rng.gauss(0, loud)) for _ in range(int(seconds * lineup.RATE))]


def test_pauses_finds_the_narrators_breath_between_two_sentences():
    """1.0 s speech, 0.35 s room tone, 1.2 s speech, a 50 ms dip (no pause: under 80 ms), 0.5 s speech -> one pause,
    within a frame or two of where it is, offset by the passage's start."""
    rng = random.Random(7)
    samples = array.array("h", _speech(1.0, rng) + _speech(0.35, rng, 40) + _speech(1.2, rng) + _speech(0.05, rng, 40)
                          + _speech(0.5, rng))
    found = lineup.pauses(samples, 100.0)
    assert len(found) == 1
    assert found[0][0] == pytest.approx(101.0, abs=0.03) and found[0][1] == pytest.approx(101.35, abs=0.03)
    ends = lineup.pauses(samples + array.array("h", _speech(0.3, rng, 40)), 100.0)    # (the passage ends quiet)
    assert len(ends) == 2 and ends[1][0] == pytest.approx(103.1, abs=0.03) and ends[1][1] == pytest.approx(103.4, abs=0.02)
    assert lineup.pauses(array.array("h"), 5.0) == []


def test_listener_without_anki_miner_hears_nothing_and_looks_for_ffmpeg_once(monkeypatch):
    """No Anki Miner (no ffmpeg of Surasura's own): the listener answers None (the letters' share), looks once."""
    looks = []
    monkeypatch.setattr(lineup, "_ffmpeg", lambda settings=None: looks.append(1))
    hear = lineup.listener()
    assert hear("book.m4b", 3.2, 7.0) is None and hear("book.m4b", 9.7, 11.0) is None
    assert looks == [1]


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg on this PC (the app uses Anki Miner's own)")
def test_listener_reads_the_cues_stretch_at_its_own_time_in_the_file(tmp_path, monkeypatch):
    """The listener's read through ffmpeg: a second before the cue for the floor, the pauses in the file's own time."""
    rng = random.Random(3)
    samples = _speech(4.0, rng) + _speech(0.4, rng, 40) + _speech(2.0, rng)      # the breath at 4.0–4.4 s
    path = tmp_path / "朗読.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(lineup.RATE)
        w.writeframes(array.array("h", samples).tobytes())
    monkeypatch.setattr(lineup, "_ffmpeg", lambda settings=None: shutil.which("ffmpeg"))
    found = lineup.listener()(str(path), 3.5, 5.5)
    assert any(math.isclose(a, 4.0, abs_tol=0.05) and math.isclose(b, 4.4, abs_tol=0.05) for a, b in found)
    assert lineup.listener()(str(tmp_path / "missing.m4b"), 3.5, 5.5) is None


def test_listener_reads_a_stretch_once_and_after_a_failed_read_tries_no_more(monkeypatch):
    """A cue shared by two lines (the tail of one, the head of the next) is read once; a read that fails (ffmpeg stuck
    past PAUSE_TIMEOUT) is the last: the rest of the render goes by the letters, never one timeout a line."""
    rng = random.Random(5)
    pcm = array.array("h", _speech(1.0, rng) + _speech(0.3, rng, 40) + _speech(1.0, rng)).tobytes()
    runs = []

    def run(cmd, **kw):
        runs.append(cmd)
        assert kw.get("stdin") is lineup.subprocess.DEVNULL and kw.get("timeout") == lineup.PAUSE_TIMEOUT
        if "stuck.m4b" in cmd:
            raise lineup.subprocess.TimeoutExpired(cmd, kw["timeout"])
        return lineup.subprocess.CompletedProcess(cmd, 0, pcm, b"")
    monkeypatch.setattr(lineup, "_ffmpeg", lambda settings=None: "ffmpeg.exe")
    monkeypatch.setattr(lineup.subprocess, "run", run)
    hear = lineup.listener()
    first = hear("本.m4b", 3.2, 7.0)
    assert first and hear("本.m4b", 3.2, 7.0) == first and len(runs) == 1
    assert hear("stuck.m4b", 1.0, 2.0) is None and len(runs) == 2
    assert hear("本.m4b", 9.7, 11.0) is None and len(runs) == 2


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_line_at_the_books_first_or_last_cue_never_reads_round_to_the_other_end(language):
    """The line's head before the book's first cue, its tail after the last: nothing there — the run's own edge,
    never the book's last cue (index -1) nor past the end."""
    line, rows, _before = SHARED[language]
    first = [rows[2], rows[3], [rows[1][0], 12.0, 15.0]]          # (the book's last cue ends with the line's head)
    assert lineup.span(line, _cues(first), _hears((13.0, 13.5))) == ("book.m4b", 7.1, 9.5)
    tail = TAIL[language]
    last = [rows[0], [line[:len(line) - len(tail)], 3.2, 6.0]]
    assert lineup.span(line, _cues(last), _hears((5.0, 5.5))) == ("book.m4b", 3.2, 6.0)
