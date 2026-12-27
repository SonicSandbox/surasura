"""A press while Connect only waits to sync is answered at once (PRESS-WAIT).

At its end a run sends the AnkiWeb sync its cards left pending, *Sync a minute after* (`anki_sync_delay_min`) having
passed. Rules pinned, in plain words:
- a kick during that wait ends it: the run hands over to the next Connect, which mines the press; the sync stays
  pending in the sync rule's own state and goes once, after the last card;
- nothing lost: with no press the sync goes when it is due, as before;
- a kick while something stops Connect (paused, an update, the window closed) ends nothing: the sync goes as before.
  Once what stopped it is over (resumed, the window open again), the kick starts Connect;
- the wait looks no oftener than before: a kick rings the waiting process, and the mark stays the truth.

What a wrong answer would cost: every card pressed in the minute after another one comes a minute late; or the phone
never gets the cards, or AnkiWeb is asked once a card.

Real words (`FakeSteps`), the sync rule's own state in the test root, AnkiConnect and the clock stand-ins.
"""
import subprocess
import sys
import textwrap
import time

import pytest

from app import anki_sync_rule
from app.cli import connect_verbs
from app.connect import anki_session, kick, runner
from app.connect.ledger import Ledger
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_anki_session import ON, URL, anki, clock  # noqa: F401  (fixtures)


@pytest.fixture
def ledger(tmp_path):
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        yield led


class Settling(FakeSteps):
    """`FakeSteps` whose wake mark, stops and last step are the real ones, on Anki's real sync rule."""
    url, loaded = URL, ON
    kicked = runner.Steps.kicked
    _videos_again = runner.Steps._videos_again
    settle = runner.Steps.settle

    def __init__(self, folder, plan=None):
        super().__init__(folder, plan)
        self._woken = kick.wake_stamp()
        self.circles = set()

    def paused(self):
        return "miner" in self.circles

    def circle_paused(self, circle):
        return circle in self.circles

    def after_write(self, lang):
        super().after_write(lang)
        anki_session.after_write(ON, True)


@pytest.fixture
def waits(clock, monkeypatch):      # noqa: F811
    """The settle's wait on the stand-in clock: `at` {second of the wait: what happens then}; `slept` its sleeps."""
    class Waits:
        began = None

        def __init__(self):
            self.at, self.slept = {}, []

        def sleep(self, seconds):
            if self.began is None:
                self.began = clock.at
            due = sorted(t for t in self.at if self.began + t <= clock.at + seconds)
            if due:
                clock.at = self.began + due[0]
                self.at.pop(due[0])()
            else:
                clock.at += seconds
            self.slept.append(seconds)
    w = Waits()
    real = anki_session.settle

    def settle(url, settings, cancel=None, sleep=None):
        def wait(seconds):
            w.sleep(seconds)
            return cancel is not None and cancel.is_set()
        return real(url, settings, cancel=cancel, sleep=wait, clock=clock.time)
    monkeypatch.setattr(anki_session, "settle", settle)
    return w


def _run(tmp_path, ledger, item, lang="ja", steps=None, **plan):
    steps = steps or Settling(str(tmp_path), dict({"line": {lang: [item]}, "queue": {lang: [item]}}, **plan))
    return steps, runner.run(ON, [lang], steps=steps, ledger=ledger, sleep=lambda _s: None)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_press_three_seconds_into_the_wait_is_picked_up_then(tmp_path, ledger, anki, clock, waits, lang):  # noqa: F811
    # the measured fault: the second card came 63.6 s after its press (66.3 s in 3.0.27)
    waits.at[3] = kick.wake
    _steps, summary = _run(tmp_path, ledger, 1, lang)
    assert clock.at - waits.began == 3, "the wait ended at the press"
    assert connect_verbs._woken_since(summary), "and the next Connect is started for it"
    assert anki.syncs == 0 and anki_sync_rule.read_state()["front_pending"] is True, "its sync still to come"


def test_a_row_of_cards_a_few_seconds_apart_sends_one_sync_after_the_last(tmp_path, ledger, anki, clock, waits):  # noqa: F811
    # card, 3 s, card, 3 s, card: three runs, one handing over to the next, on one pending sync
    for item in (1, 2):
        waits.began, waits.at = None, {3: kick.wake}
        _run(tmp_path, ledger, item)
        assert clock.at - waits.began == 3
    waits.began = None
    steps, summary = _run(tmp_path, ledger, 3)
    assert sorted(j["state"] for j in ledger.jobs("ja")) == ["done"] * 3 and len(steps.anki.words()) >= 5
    assert anki.syncs == 1 and clock.at - waits.began == 60, "one, the whole minute after the last card"
    assert anki_sync_rule.read_state()["front_pending"] is False and not connect_verbs._woken_since(summary)


def test_with_no_press_the_sync_goes_when_due_and_the_wait_looks_no_oftener(tmp_path, ledger, anki, clock, waits):  # noqa: F811
    _run(tmp_path, ledger, 1)
    assert anki.syncs == 1 and clock.at - waits.began == 60
    assert waits.slept == [5.0] * 12, "a look every 5 s, as before: a sleeping laptop pays nothing for it"


def test_a_press_as_the_sync_comes_due_goes_first(tmp_path, ledger, anki, clock, waits):  # noqa: F811
    waits.at[60] = kick.wake
    _run(tmp_path, ledger, 1)
    assert clock.at - waits.began == 60 and anki.syncs == 0, "its cards first, then one sync for both"


@pytest.mark.parametrize("delay", [0, 1])
def test_a_press_before_the_wait_begins_waits_for_no_sync(tmp_path, ledger, anki, clock, waits, monkeypatch, delay):  # noqa: F811
    # *right away* too: the press came after the run's last look at its mark, so its cards come before the sync
    monkeypatch.setattr(Settling, "loaded", dict(ON, anki_sync_delay_min=delay))
    monkeypatch.setattr(Settling, "end_listening", lambda self: kick.wake(), raising=False)     # (the run's last step before it)
    _steps, summary = _run(tmp_path, ledger, 1)
    assert anki.syncs == 0 and waits.slept == [] and connect_verbs._woken_since(summary)


def test_a_kick_with_anki_miner_paused_ends_nothing_and_the_sync_goes(tmp_path, ledger, anki, clock, waits):  # noqa: F811
    steps = Settling(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": [1]}})
    waits.at.update({3: lambda: steps.circles.add("miner"), 6: kick.wake})
    _run(tmp_path, ledger, 1, steps=steps)
    assert clock.at - waits.began == 60 and anki.syncs == 1


def test_a_kick_with_an_update_staged_ends_nothing_and_the_sync_goes(tmp_path, ledger, anki, clock, waits):  # noqa: F811
    steps = Settling(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": [1]}})
    waits.at.update({3: lambda: steps.plan.update(staged=True), 6: kick.wake})
    _run(tmp_path, ledger, 1, steps=steps)
    assert clock.at - waits.began == 60 and anki.syncs == 1


def test_a_look_at_what_stops_connect_that_fails_never_costs_the_sync(tmp_path, ledger, anki, clock, waits):  # noqa: F811
    steps = Settling(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": [1]}})

    def fails():
        raise OSError("the update's folder can't be looked at")
    waits.at.update({3: lambda: setattr(steps, "update_staged", fails), 6: kick.wake})
    _run(tmp_path, ledger, 1, steps=steps)
    assert clock.at - waits.began == 60 and anki.syncs == 1


def _paused(steps, on):
    (steps.circles.add if on else steps.circles.discard)("miner")


def _closed(steps, on):
    steps.window_open, steps.window_seen = (lambda: not on), True


@pytest.mark.parametrize("stop, reason", [(_paused, runner.PAUSED), (_closed, runner.WINDOW_CLOSED)])
def test_what_stopped_the_run_over_during_the_wait_its_kick_starts_connect(tmp_path, ledger, anki, clock, waits,  # noqa: F811
                                                                           monkeypatch, stop, reason):
    # before: the resume's (the window's start's) kick only marked a Connect that had stopped, and a stopped run starts
    # no other — what it left, and the press after it, waited for some later kick
    monkeypatch.setattr(runner, "WINDOW_LOOK_S", 0)
    steps = Settling(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": [1]}})
    monkeypatch.setattr(steps, "end_listening", lambda: None, raising=False)
    anki_session.begin(URL, ON)
    anki_session.after_write(ON, True)
    before = anki.syncs
    stop(steps, True)

    def over():
        stop(steps, False)
        kick.wake()
    waits.at[3] = over
    _steps, summary = _run(tmp_path, ledger, 1, steps=steps)
    assert clock.at - waits.began == 3 and anki.syncs == before
    assert "stopped" not in summary and connect_verbs._woken_since(summary)
    # and one still stopped at the end stays a stop
    stop(steps, True)
    waits.began, waits.at = None, {}
    _steps, summary = _run(tmp_path, ledger, 1, steps=steps)
    assert summary["stopped"] == reason and anki.syncs == before + 1


def test_an_ask_left_in_the_inbox_as_the_pass_ended_is_read_in_the_same_run(tmp_path, ledger, anki, clock, waits):  # noqa: F811
    # *Mine this* while the last card's re-order runs: its kick is seen at the pass's end, its ask is still in the inbox
    steps = Settling(str(tmp_path), {"line": {"ja": [1, 2]}, "queue": {"ja": [1]}})
    steps.unread = lambda lang: 2 in steps.plan["queue"]["ja"] and ("ja", 2) not in steps.queued
    order = steps.order

    def pressed(*args, **kwargs):
        if 2 not in steps.plan["queue"]["ja"]:
            steps.plan["queue"]["ja"].append(2)
            kick.wake()
        return order(*args, **kwargs)
    steps.order = pressed
    real, seen = steps.consume, []

    def consume(lang, led):             # the read between two jobs came before the press
        seen.append(1)
        if len(seen) != 2:
            real(lang, led)
    steps.consume = consume
    _run(tmp_path, ledger, 1, steps=steps)
    assert {j["item_id"]: j["state"] for j in ledger.jobs("ja")} == {1: "done", 2: "done"}
    assert anki.syncs == 1


def test_the_real_steps_say_what_the_inbox_holds():
    from tests.connect.test_kick import _work
    _work()
    steps = runner.Steps({"connect_enabled": True})
    assert steps.unread("ja") is True
    with Ledger() as own:
        steps.consume("ja", own)
    assert steps.unread("ja") is False
    broken = type("Broken", (), {"unread": lambda self, lang: 1 / 0})()
    assert runner._unread(broken, "ja") is False and runner._unread(object(), "ja") is False


# --- the ear itself ----------------------------------------------------------------------------------------------- #
@pytest.mark.skipif(sys.platform != "win32", reason="a named Windows event; elsewhere the mark is read at each look")
def test_a_kick_from_another_process_ends_the_wait_at_once():
    child = textwrap.dedent("""
        import sys
        sys.path.insert(0, sys.argv[1])
        from app.connect import kick
        kick.wake()
    """)
    from tests.connect.test_no_window_exit import REPO
    with kick.Ear(kick.wake_stamp(), lambda: True) as ear:
        assert ear.is_set() is False and ear.wait(0.05) is False
        started = time.perf_counter()
        proc = subprocess.Popen([sys.executable, "-c", child, REPO])
        assert ear.wait(60) is True and time.perf_counter() - started < 50
        assert proc.wait(60) == 0
        assert ear.is_set(), "and stays so until the next Connect"


def test_a_ring_with_the_mark_unmoved_or_connect_stopped_is_no_wake(monkeypatch):
    free = []
    with kick.Ear(kick.wake_stamp(), lambda: bool(free)) as ear:
        kick._ring()
        assert ear.wait(0.01) is False, "only a hint: the mark is the truth"
        kick.wake()
        assert ear.wait(0.01) is False, "something stops Connect"
        free.append(1)
        assert ear.is_set() is True


def test_without_the_event_the_mark_is_read_as_each_wait_ends(monkeypatch):
    from app import library_watch
    monkeypatch.setattr(library_watch, "watchable", lambda: False)
    with kick.Ear(kick.wake_stamp(), lambda: True) as ear:
        assert ear._event is None and ear.wait(0.01) is False
        kick.wake()                         # and the kick itself never fails for want of one
        assert ear.wait(0.01) is True


def test_a_wait_that_fails_is_slept_never_a_loop_without_a_pause(monkeypatch):
    with kick.Ear(kick.wake_stamp(), lambda: True) as ear:
        if ear._event is None:
            pytest.skip("no named event here")
        broken = type("K32", (), {"WaitForMultipleObjects": lambda *a: 0xFFFFFFFF, "CloseHandle": ear._k32.CloseHandle})()
        ear._k32 = broken
        started = time.perf_counter()
        ear.wait(0.2)
        assert time.perf_counter() - started >= 0.15


def test_the_wait_lets_go_of_its_event():
    with kick.Ear(None, lambda: True) as ear:
        pass
    assert ear._event is None
