"""REVIEW-LAG (Sonic's report #G2HMMV, 2026-12-16: six full Generates and six re-orders in 20 minutes while new known
words came in): a Generate owed only to new known words is coalesced by the journey keeper (`app/services/journey.py`).

What a wrong answer would cost:
  * a phone's one sync, or a run of looks at a focus, making more than one Generate (the laptop's fan, Anki lagging);
  * a desktop review answered by a Generate per learned word (Anki answers AnkiConnect between your reviews);
  * a steady trickle never generating at all, or the words held for ever (the list never follows);
  * a move, a mark, a level or a reader's wish held behind the known words (Sonic: those stay as they are);
  * a Generate started beside a running one for the same words.

The keeper is driven with a scripted child (the launcher records each run and the test ends it), its time scaled down:
the settle 0.2 s, the 10-minute limit 1.5 s, the review look 0.3 s. Japanese and Chinese keepers alike.
"""
import os
import threading
import time

import pytest

from app import locks
from app.services import generate as G
from app.services import journey as J
from app.services.generate import GenerateController
from app.services.jobs import JobRegistry
from tests import services_helpers as h

FAST = {"journey_settle_s": 0.2, "journey_settle_battery_s": 0.2}
EVERY = 1.5         # KNOWN_EVERY_S, scaled
LOOK = 0.3          # REVIEW_LOOK_S, scaled


class _Child:
    returncode = None

    def poll(self):
        return self.returncode


class _Launches:
    def __init__(self):
        self.runs, self.times = [], []
        self.lock = threading.Lock()

    def __call__(self, run):
        run.cancel_file = os.path.join(h.root(), f"review-lag-cancel-{len(self.runs)}.flag")
        with self.lock:
            self.runs.append(run)
            self.times.append(time.monotonic())
        run.started(_Child())

    def count(self):
        with self.lock:
            return len(self.runs)


@pytest.fixture(autouse=True)
def _scaled(monkeypatch):
    monkeypatch.setattr(J, "KNOWN_EVERY_S", EVERY)
    monkeypatch.setattr(J, "REVIEW_LOOK_S", LOOK)


def _keeper(language="ja", known=lambda: True, reviewing=lambda _s: False, pending=None):
    """A keeper whose journey is pending until a run ends after the newest known words (`state["words"]` vs the words
    the last run read), owed to the known words alone (`known`)."""
    state = {"words": 1, "read": 0}
    registry = JobRegistry()
    controller = GenerateController(registry, settle=0)
    launches = _Launches()
    keeper = J.JourneyKeeper(controller, language, settings=lambda: dict(FAST), battery=lambda: False,
                             launcher=launches, plan_path=os.path.join(h.root(), "no-plan.json.gz"),
                             pending=pending or (lambda: state["read"] < state["words"]),
                             only_moved=lambda: None, known_only=known, reviewing=reviewing)

    def end(n):
        state["read"] = state["words_at_start"][n]
        launches.runs[n].ended(0)
    original = launches.__call__

    def call(run):
        state.setdefault("words_at_start", []).append(state["words"])
        original(run)
    keeper._launcher = lambda run: call(run)
    return keeper, controller, launches, state, end


def _asked_within(keeper, controller, launches, seconds, turns, why):
    """One Generate launched within `seconds`, else a red that says who it waited on (red once in a full run, its cause
    not found: tests/FLAKES.md): the keeper, the controller, the job, the `results` lock, the longest the process stood
    still — all read as the time ran out —, and whether the Generate came after all."""
    if h.until(lambda: launches.count() == 1, seconds=seconds):
        return
    now, timer, run = time.monotonic(), keeper._timer, controller._run
    left = max(keeper._last_change + keeper._settle, keeper._rest_until) - now
    job = run.job.view() if run is not None and run.job is not None else None
    said = (f"The keeper: timer {'none' if timer is None else 'running' if timer.is_alive() else 'over'}, "
            f"armed {keeper._armed}, a look under way {keeper._looking}, reasons {keeper.reasons}, "
            f"quiet time left {left:.2f} s, held {keeper._held is not None}, asked {keeper.asked}.\n"
            f"The controller: {controller.state().state}. "
            f"The job: {'none' if job is None else f'{job.state}, reason {job.reason!r}'}. "
            f"`results` held by: {locks.read_holder('results')}.\n"
            f"The ticker's longest stop: {turns.longest:.2f} s. The threads:\n{h.where_threads_stand()}")
    came = h.until(lambda: launches.count() == 1, seconds=10)
    pytest.fail(f"{why}: {launches.count()} launched, none within {seconds} s; "
                f"{f'it came {time.monotonic() - now:.1f} s later' if came else 'nor in 10 s more'}.\n{said}",
                pytrace=False)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_phone_syncs_words_once_and_a_burst_of_focus_looks_makes_one_generate(language):
    """His phone's reviews reach the desktop in one AnkiWeb sync: the window's looks at each focus (`changed("start")`,
    five in a row) and the host's own ask make ONE Generate, and none after it once it read the words."""
    keeper, controller, launches, state, end = _keeper(language)
    state["words"] = 2
    for _ in range(5):
        keeper.changed("start")
        time.sleep(0.03)
    keeper.changed("replan: generate-first: signature")
    assert h.until(lambda: launches.count() == 1, seconds=5)
    end(0)
    assert h.until(lambda: controller.state().state == G.CURRENT, seconds=5)
    keeper.changed("start")                 # the next focus: the journey is current
    time.sleep(EVERY + 0.5)
    assert launches.count() == 1, "one sync, one Generate"
    keeper.close()


def test_new_words_during_a_running_generate_make_one_more_after_the_limit_never_two_at_once():
    """A real sync while a Generate runs (that run read the old words): never a second beside it; once it ends, ONE
    more — the 10-minute limit after the last Generate (the trailing one), however many looks came."""
    keeper, controller, launches, state, end = _keeper()
    state["words"] = 2
    keeper.changed("start")
    assert h.until(lambda: launches.count() == 1, seconds=5)
    for _ in range(10):                     # the words of one sync land while it runs; focus looks meanwhile
        state["words"] = 3
        keeper.changed("start")
        time.sleep(0.02)
    assert controller.state().state == G.RUNNING and launches.count() == 1
    end(0)
    ended = time.monotonic()
    assert h.until(lambda: launches.count() == 2, seconds=EVERY + 3)
    assert launches.times[1] - ended >= EVERY - 0.1, "the second waited the limit after the first ended"
    end(1)
    time.sleep(EVERY + 0.5)
    assert launches.count() == 2, "the second read every word: nothing more"
    keeper.close()


def test_a_desktop_review_learning_a_word_every_few_seconds_makes_one_generate_after_it_ends():
    """Another learner reviews in desktop Anki, a word learned every ~30 s (scaled: every 0.15 s), each reaching the
    known words and a focus look: nothing runs while the reviewer is open; one Generate shortly after it closes."""
    reviewing = {"on": True}
    asked = []
    keeper, controller, launches, state, end = _keeper(reviewing=lambda _s: asked.append(1) or reviewing["on"])
    for word in range(12):
        state["words"] = 2 + word
        keeper.changed("start")
        time.sleep(0.15)
    time.sleep(LOOK * 2)
    assert launches.count() == 0 and asked, "held while the review is on (Anki was asked)"
    reviewing["on"] = False
    closed = time.monotonic()
    assert h.until(lambda: launches.count() == 1, seconds=5)
    assert launches.times[0] - closed <= LOOK + 1.0, "shortly after the review ended"
    end(0)
    time.sleep(EVERY + 0.5)
    assert launches.count() == 1, "the whole review: one Generate"
    keeper.close()


def test_a_steady_trickle_generates_at_most_once_per_limit_and_once_after_it_stops():
    """The backstop: a word every 0.6 s (longer than the first look's quiet time, as ~30 s is beside 3-10 s) for four
    limits' time — at most one Generate per KNOWN_EVERY_S, never two at once, and one more after the trickle stops,
    which reads the last word."""
    keeper, controller, launches, state, end = _keeper()
    stop = time.monotonic() + EVERY * 4
    while time.monotonic() < stop:
        state["words"] += 1
        keeper.changed("start")
        if launches.count() and controller.state().state == G.RUNNING:
            end(launches.count() - 1)       # each run takes a moment
        time.sleep(0.6)
    trickle_end = state["words"]
    while True:
        if controller.state().state == G.RUNNING:
            end(launches.count() - 1)
        if state["read"] >= trickle_end and controller.state().state != G.RUNNING:
            break
        time.sleep(0.05)
        assert time.monotonic() < stop + EVERY * 3, "the trailing Generate came"
    gaps = [b - a for a, b in zip(launches.times, launches.times[1:])]
    assert all(gap >= EVERY - 0.15 for gap in gaps), gaps
    assert 2 <= launches.count() <= 6, launches.times
    keeper.close()


@pytest.mark.parametrize("reason", ["store", "level", "marked"])
def test_a_learners_change_is_never_held_behind_the_known_words(reason):
    """Moves, levels and marks stay as they are: within the limit, with the reviewer open, such a change still Generates
    after the quiet time."""
    keeper, controller, launches, state, end = _keeper(reviewing=lambda _s: True)
    keeper._full_at = time.monotonic()      # a Generate just finished: the limit runs
    state["words"] = 2
    keeper.changed(reason)
    assert h.until(lambda: launches.count() == 1, seconds=2)
    end(0)
    keeper.close()


def test_a_readers_want_and_anything_beyond_the_known_words_go_at_once():
    """*Journey ↗* skips the hold; so does a journey owed to more than the known words (`known_only` False)."""
    keeper, controller, launches, state, end = _keeper(reviewing=lambda _s: True)
    keeper._full_at = time.monotonic()
    state["words"] = 2
    keeper.changed("start")
    time.sleep(0.4)
    assert launches.count() == 0, "held: the limit"
    with h.Turns() as turns:
        keeper.want("journey")
        _asked_within(keeper, controller, launches, 2, turns, "a reader's want")
    end(0)
    keeper.close()
    other, controller2, launches2, state2, _e = _keeper(known=lambda: False, reviewing=lambda _s: True)
    other._full_at = time.monotonic()
    state2["words"] = 2
    with h.Turns() as turns:
        other.changed("start")
        _asked_within(other, controller2, launches2, 2, turns, "a file or a setting moved too: as before")
    other.close()


def test_a_generate_that_doesnt_come_says_who_it_waited_on():
    """Another program's Generate holds `results`: the red names the controller's state, the job and that holder."""
    keeper, controller, launches, state, end = _keeper(known=lambda: False)
    try:
        with h.Holder("results", "another program's Generate") as holder, h.Turns() as turns:
            keeper.changed("start")
            assert h.until(lambda: controller.state().message, seconds=5)       # (it waits for that holder)
            real = locks.read_holder
            with pytest.MonkeyPatch.context() as patch:
                patch.setattr(locks, "read_holder", lambda name: (real(name), holder.release())[0])   # (read, let go)
                with pytest.raises(pytest.fail.Exception) as red:
                    _asked_within(keeper, controller, launches, 0.1, turns, "a Generate")
        said = str(red.value)
        assert "The controller: queued. The job: running" in said and "another program's Generate" in said, said
        assert "it came" in said and "generate-wait: " in said and "longest stop" in said, said
    finally:
        keeper.close()


def test_the_apps_own_end_of_run_work_starts_no_second_generate():
    """No self-trigger: a Generate's end hands the plan on (`on_done`: the re-order host's job, New arrivals), and the
    window's looks after it (focus, the host's ask) find the journey current — nothing more runs, however long."""
    done = []
    keeper, controller, launches, state, end = _keeper()
    keeper._on_done = lambda path: done.append(path) or keeper.changed("replan: generate-first: signature")
    state["words"] = 2
    keeper.changed("start")
    assert h.until(lambda: launches.count() == 1, seconds=5)
    end(0)
    for _ in range(3):
        keeper.changed("start")
        time.sleep(0.1)
    time.sleep(EVERY + 0.5)
    assert launches.count() == 1
    keeper.close()


def test_reviewing_fails_open_when_anki_cant_say(monkeypatch):
    """`anki_reviewing`: Anki closed, an address that can't be used, an answer that raises — False (the Generate goes)."""
    from app import anki_connect

    def boom(*_a, **_k):
        raise RuntimeError("no Anki")
    monkeypatch.setattr(anki_connect, "reviewing", boom)
    assert J.anki_reviewing({}) is False
    monkeypatch.setattr(anki_connect, "reviewing", lambda *_a, **_k: True)
    assert J.anki_reviewing({"anki_connect_url": "http://127.0.0.1:8765"}) is True


def test_known_only_cant_tell_without_a_plan_and_says_false():
    """No plan file (a first run, results deleted): never held — the Generate goes as before."""
    assert J.known_only({}, "ja", os.path.join(h.root(), "none.json.gz")) is False
    assert J.known_only({}, "zh", os.path.join(h.root(), "none.json.gz")) is False


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_hold_writes_one_line_as_it_begins_and_one_as_it_ends_with_no_words_in_them(language, capsys):
    """The next Send report shows the keeper held the known words and when it let them go: one line as a hold begins
    (its looks every few seconds say nothing more) and one as it ends — and never the words themselves."""
    reviewing = {"on": True}
    keeper, controller, launches, state, end = _keeper(language, reviewing=lambda _s: reviewing["on"])
    for word in range(6):
        state["words"] = 2 + word
        keeper.changed("start")
        time.sleep(0.1)
    time.sleep(LOOK * 3)                    # several looks of the hold
    assert launches.count() == 0
    reviewing["on"] = False
    assert h.until(lambda: launches.count() == 1, seconds=5)
    keeper.close()
    out = capsys.readouterr().out
    held = [line for line in out.splitlines() if "new known words held" in line]
    released = [line for line in out.splitlines() if "known words released" in line]
    assert len(held) == 1 and "you review in Anki" in held[0] and f"({language})" in held[0], out
    assert len(released) == 1 and "a Generate asked" in released[0], out
    assert out.index(held[0]) < out.index(released[0])


def test_no_hold_writes_no_line(capsys):
    """A Generate owed to anything but new known words goes at once and says nothing of a hold."""
    keeper, controller, launches, state, end = _keeper(known=lambda: False, reviewing=lambda _s: True)
    keeper.changed("start")
    assert h.until(lambda: launches.count() == 1, seconds=5)
    keeper.close()
    out = capsys.readouterr().out
    assert "known words held" not in out and "known words released" not in out, out
