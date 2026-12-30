"""A card asked for while Anki is closed, busy or in a review starts within seconds of Anki being free (SOONER-CARDS).

Connect paused 2 minutes between looks whatever Anki did meanwhile. Rules pinned, in plain words:
- the pause ends within UPDATE_LOOK_S of Anki going from not free to free, for a job and for a journey press (no job yet);
- never a pass again and again on something that fails while Anki answers: only a change ends the pause, and a pass it
  brought that ended busy or on a failed request waits the whole pause;
- Anki is asked nothing while nothing waits on it, and a closed one is told by its port, no request sent;
- a press ends the pause as it comes, one made during the pass before it at once;
- no card during a review: the pass still asks Anki itself.

What a wrong answer would cost: two minutes of nothing after each review, or Connect working for nothing all evening,
or a card written into a review.

Real words (`FakeSteps`, ja and zh), a clock in place of the pause's sleep, AnkiConnect a stand-in. Never a live Anki.
"""
import socket
import threading
import time
from types import SimpleNamespace

import pytest

from app import anki_connect
from app.connect import anki_session, kick, runner
from app.connect.ledger import Ledger
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_anki_session import ON, URL, anki  # noqa: F401  (a fixture)

WORDS = {"ja": {1: [("洞窟", "ドウクツ")]}, "zh": {1: [("气氛", "qìfēn")]}}


@pytest.fixture
def ledger(tmp_path):
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        yield led


class Evening:
    """A made-up evening: the pause's clock (`cancel`: `wait` moves it on) and Anki's state at each second of it
    (`states`: [(from second, the reason Connect would wait with, or None: free)])."""

    def __init__(self, *states):
        self.now, self.states, self.asked, self.passes = 0, states, [], []

    def wait(self, seconds):
        self.now += seconds
        return False

    def why(self):
        return [why for since, why in self.states if since <= self.now][-1]

    def free(self):
        self.asked.append(self.now)
        return self.why() is None


def _steps(tmp_path, evening, lang="ja", blocked=None, **plan):
    steps = FakeSteps(str(tmp_path), dict({"line": {lang: [1]}, "queue": {lang: [1]}, "words": WORDS[lang]}, **plan))

    def look(_lang):
        evening.passes.append(evening.now)
        return (blocked or evening.why)()
    steps.blocked, steps.anki_free = look, evening.free
    return steps


def _run(steps, ledger, evening, lang="ja", looks=10):
    return runner.run({}, [lang], steps=steps, ledger=ledger, cancel=evening, looks=looks)


def _mined(steps):
    return [e[1] for e in steps.log if e[0] == "mine"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("why", [anki_session.CLOSED, anki_session.REVIEWING, anki_session.BUSY,
                                 anki_session.OTHER_PROFILE.format("日本語", "DevTest")])
def test_the_card_starts_within_seconds_of_anki_being_free(tmp_path, ledger, lang, why):
    evening = Evening((0, why), (22, None))
    steps = _steps(tmp_path, evening, lang)
    _run(steps, ledger, evening, lang)
    assert _mined(steps) == [1]
    assert evening.passes[:2] == [0, 25], "2 minutes before: free at 22 s, looked at again at 120 s"


def test_a_journey_press_during_a_review_goes_too(tmp_path, ledger, monkeypatch):
    # why: a ⇄ or *Add now* is no job until a pass gets past Anki, so the held pass names nothing waiting
    evening, due = Evening((0, anki_session.REVIEWING), (22, None)), [True]
    steps = _steps(tmp_path, evening, queue={})
    monkeypatch.setattr(runner, "_swap_due", lambda _ledger, _lang: bool(due))
    taken = []
    monkeypatch.setattr(runner, "_swap_look", lambda *_a: due and taken.append(evening.now) or due.clear())
    summary = _run(steps, ledger, evening)
    assert taken == [25]
    assert "held" not in summary["languages"]["ja"], "the run's own note, never in its answer"


def test_a_review_begun_again_before_the_pass_gets_no_card(tmp_path, ledger):
    # why: the pause's look is only a wake; the pass asks Anki itself, and the review holds it
    evening = Evening((0, anki_session.REVIEWING), (22, None), (26, anki_session.REVIEWING), (300, None))
    seen = iter([anki_session.REVIEWING] * 2)
    steps = _steps(tmp_path, evening, blocked=lambda: next(seen, None) or evening.why())
    made = []
    mine, steps.mine = steps.mine, lambda *a, **k: made.append(evening.now) or mine(*a, **k)
    _run(steps, ledger, evening)
    assert evening.passes[:5] == [0, 25, 145, 265, 300], "woken at 25 s; the second review's end heard too"
    assert set(made) == {300}, "nothing written before it"


def _failing(steps, evening, why):
    """The episode's own request ends in `why` each time it is mined -> when."""
    tries = []

    def mine(*_a, **_k):
        tries.append(evening.now)
        raise runner.Wait(why, resume="mining")
    steps.mine = mine
    return tries


@pytest.mark.parametrize("why", [runner.ANKI_SLOW, runner.WRITER_BUSY, anki_session.BUSY, anki_session.REVIEWING,
                                 anki_session.CLOSED])
def test_a_request_that_fails_while_anki_answers_is_never_tried_every_few_seconds(tmp_path, ledger, why):
    evening = Evening((0, None))
    steps = _steps(tmp_path, evening)
    tries = _failing(steps, evening, why)
    _run(steps, ledger, evening, looks=8)
    # one look sooner at the most, after a wait that said Anki wasn't free; from then on every pause its whole length
    gaps = [b - a for a, b in zip(tries, tries[1:])]
    assert gaps[1:] == [runner.LOOK_EVERY_S] * 6 and gaps[0] in (runner.UPDATE_LOOK_S, runner.LOOK_EVERY_S), gaps
    assert len(evening.asked) <= 7, "one question a pause, then none"


@pytest.mark.parametrize("why", [runner.ANKI_SLOW, anki_session.BUSY])
def test_a_pass_that_makes_anki_busy_itself_doesnt_bring_the_next(tmp_path, ledger, why):
    # why: its own request hangs Anki for 12 s, so every pause sees Anki go from busy to free: a change each time
    evening = Evening((0, None))
    steps = _steps(tmp_path, evening)
    tries = _failing(steps, evening, why)
    evening.why = lambda: anki_session.BUSY if tries and evening.now - tries[-1] < 12 else None
    _run(steps, ledger, evening, looks=8)
    gaps = [b - a for a, b in zip(tries, tries[1:])]
    assert gaps[1:] == [runner.LOOK_EVERY_S] * 6, gaps


def test_a_door_that_stays_shut_beside_a_free_anki_isnt_tried_for_ever(tmp_path, ledger):
    # why: the two looks are one rule, so they can't differ for long; were they to, never a pass every 5 s all evening
    evening = Evening((0, None))
    steps = _steps(tmp_path, evening, blocked=lambda: anki_session.BUSY)
    _run(steps, ledger, evening, looks=8)
    assert evening.passes == [0, 5, 10, 15, 135, 255, 375, 495]


def test_a_sync_right_after_the_review_costs_seconds_too(tmp_path, ledger):
    # why: finish, then Sync, is how many end a review: the pass the review's end brings finds Anki busy, and the sync
    # is over before the pause's first look. Nothing failed, so no 2 minutes
    evening = Evening((0, anki_session.REVIEWING), (22, None), (28, None))
    doors = iter([anki_session.REVIEWING, anki_session.BUSY])
    steps = _steps(tmp_path, evening, blocked=lambda: next(doors, None))
    _run(steps, ledger, evening)
    assert evening.passes[:3] == [0, 25, 30] and _mined(steps) == [1]


def test_the_tenth_review_of_an_evening_is_heard_as_the_first(tmp_path):
    # why: the door's word stands only a few times in a row; each review seen starts that count again
    early = 0
    for _review in range(10):
        answers = iter([False, True])
        look = runner._AnkiFree(SimpleNamespace(anki_free=lambda: next(answers)), True, [], early)
        assert not look() and look()
        early = look.early
    assert early < runner.EARLY_MAX


@pytest.mark.parametrize("why", [runner.ON_BATTERY, runner.GENERATE_FIRST, runner.ANKI_MINER_OPEN])
def test_anki_is_asked_nothing_while_nothing_waits_on_it(tmp_path, ledger, why):
    evening = Evening((0, why))
    steps = _steps(tmp_path, evening, generate_waits=True)
    steps.on_battery = lambda: True
    _run(steps, ledger, evening, looks=3)
    assert evening.asked == [] and evening.now == 2 * runner.LOOK_EVERY_S


def test_a_look_that_fails_ends_no_run(tmp_path, ledger):
    evening = Evening((0, anki_session.CLOSED))
    steps = _steps(tmp_path, evening)
    asked = []

    def broken():
        asked.append(1)
        raise OSError("no socket")
    steps.anki_free = broken
    assert _run(steps, ledger, evening, looks=2)["looks"] == 2
    assert evening.now == runner.LOOK_EVERY_S and len(asked) == 1


# --- a press ------------------------------------------------------------------------------------------------------ #
class Listening(FakeSteps):
    """`FakeSteps` with the real wake mark."""
    kicked, _videos_again = runner.Steps.kicked, runner.Steps._videos_again

    def __init__(self, folder, plan):
        super().__init__(folder, plan)
        self._woken = kick.wake_stamp()


def test_a_press_in_the_pause_is_heard_at_once(tmp_path, ledger, monkeypatch):
    monkeypatch.setattr(runner, "UPDATE_LOOK_S", 20)        # the step it was seen at before, made long
    steps = Listening(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": [1]}, "blocked": anki_session.CLOSED})
    looked, pressed = [], []

    def blocked(_lang):
        looked.append(time.monotonic())
        if len(looked) == 1:
            threading.Timer(0.5, lambda: (pressed.append(time.monotonic()), kick.wake())).start()
        return anki_session.CLOSED
    steps.blocked = blocked
    runner.run({}, ["ja"], steps=steps, ledger=ledger, looks=2)
    assert looked[1] - pressed[0] < 10, "at the press, never at the pause's next step"


def test_a_press_during_the_pass_isnt_left_for_the_pause(tmp_path, ledger):
    steps = Listening(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": [1]}})
    evening, passes = Evening((0, None)), []

    def blocked(_lang):
        passes.append(evening.now)
        if len(passes) == 1:
            kick.wake()                         # pressed while the pass runs, after it looked at the mark
        return anki_session.CLOSED
    steps.blocked = blocked
    runner.run({}, ["ja"], steps=steps, ledger=ledger, cancel=evening, looks=3)
    assert passes == [0, 0, runner.LOOK_EVERY_S], "one press, one look at once; then the pause as before"


# --- the offers' clock ------------------------------------------------------------------------------------------- #
def test_early_looks_dont_bring_the_audiobook_question_sooner(tmp_path, ledger, monkeypatch):
    # why: it was asked at every fifth look; looks that come early would have asked it every half minute
    evening = Evening((0, anki_session.REVIEWING))
    evening.why = lambda: None if evening.now % 20 == 10 else anki_session.REVIEWING        # a review ends every 20 s
    steps = _steps(tmp_path, evening, blocked=lambda: anki_session.REVIEWING)
    monkeypatch.setattr(runner, "_clock", lambda: evening.now)
    offers = []
    monkeypatch.setattr(runner, "_add_audio_offers", lambda *_a: offers.append(evening.now))
    _run(steps, ledger, evening, looks=100)
    assert len(evening.passes) >= 100 and evening.now > 1200, "the looks did come early"
    assert all(b - a >= runner.OFFER_EVERY_S for a, b in zip(offers, offers[1:])) and len(offers) >= 3, offers


# --- the question itself ----------------------------------------------------------------------------------------- #
@pytest.fixture
def listens(monkeypatch):
    state = {"on": True}
    monkeypatch.setattr(anki_connect, "listening", lambda _url: state["on"])
    return state


def test_free_answers_as_waiting_does(anki, listens):  # noqa: F811
    assert anki_session.waiting(URL, ON) is None and anki_session.free(URL, ON)     # (日本語 recorded as Connect's)
    anki.actions.clear()
    anki.reviewing = True
    assert not anki_session.free(URL, ON)
    assert anki.actions == ["guiReviewActive", "guiCurrentCard"], "a review: its own question, nothing more"
    anki.reviewing, anki.profile = False, "DevTest"
    assert not anki_session.free(URL, ON), "another profile's Anki isn't free for these cards"
    anki.profile, anki.slow = "日本語", True
    assert not anki_session.free(URL, ON)
    anki.slow = False
    anki.actions.clear()
    assert anki_session.free(URL, ON)
    assert anki.actions == ["guiReviewActive", "requestPermission", "getActiveProfile"], "each once"


def test_a_closed_anki_is_sent_no_request(anki, listens):  # noqa: F811
    listens["on"] = False
    assert not anki_session.free(URL, ON) and anki.actions == []


def test_a_busy_anki_is_an_answer_never_waited_out(anki, listens, monkeypatch):  # noqa: F811
    # why: `patient` waits a sync out for up to 20 s; the pause must still see the window close
    monkeypatch.setattr(anki_connect.time, "sleep", lambda _s: pytest.fail("the pause's question waited"))
    real = anki.answer
    monkeypatch.setattr(anki, "answer", lambda action, params: (None, anki_connect.BUSY_REPLIES[0])
                        if action == "guiReviewActive" else real(action, params))
    assert not anki_session.free(URL, ON)


def test_a_port_is_told_open_or_closed_in_a_moment(monkeypatch):
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen(5)
        url = "http://127.0.0.1:%d" % server.getsockname()[1]
        assert anki_connect.listening(url)
        monkeypatch.setenv(anki_connect.CLOSED_ENV, url.rsplit(":", 1)[1])
        assert not anki_connect.listening(url), "a port closed for the run is never reached"
        monkeypatch.delenv(anki_connect.CLOSED_ENV)
    assert not anki_connect.listening(url), "nothing listens there now"
    assert not anki_connect.listening("http://example.com:80") and not anki_connect.listening("http://127.0.0.1:x")
