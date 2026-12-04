"""GEN-YIELD (RR-48HWFH cause 2; Sonic's A, 2026-12-04): on a PC that runs one heavy job at a time (`power.gentle`), the
window holds an automatic Generate while Connect makes cards (`gentle._turn` against the mining job), and Connect
yielded only to a Generate already running (`runner._generate_first`, its `results` lock) — so after a remake the
journey and the level waited for Connect's whole queue (*Waits its turn: Making cards first*). Now the window marks a
Generate it holds for Connect (or one running) — `gentle.GENERATE_WAITS`, an OS lock — and Connect lets it in between
two episodes (never mid-episode, never mid-write), then goes on as soon as it is through.

What a wrong answer would cost: the journey and the level hours behind the cards (the finding); or, held the other
way, an episode cut in the middle for a Generate, a *Mine now* that waits behind an automatic Generate (a press goes
first), Connect paused 2 minutes after a 10-second Generate, or a mark a closed window left that holds Connect for
good. Against `FakeSteps` (real words, ja and zh) and the real ledger in a temp folder; the window's registry and
scheduler are the real ones with stand-in readings (`attach(watch=False)`, the test calls `tick`); the mark is a real
lock under the test's own root. Never a live Anki.
"""
import threading
import time

import pytest

from app import locks
from app.connect import power, runner
from app.connect.ledger import Ledger
from app.services import gentle as G
from app.services import jobs
from tests.connect.fake_steps import FakeSteps

# Real words by item, a language each (FakeSteps' own WORDS are Japanese): what each episode's pick finds
WORDS = {
    "ja": {"1": [("上層部", "ジョウソウブ"), ("一生懸命", "イッショウケンメイ")],
           "2": [("気配", "ケハイ"), ("溜め息", "タメイキ")],
           "3": [("約束", "ヤクソク"), ("勇気", "ユウキ")]},
    "zh": {"1": [("学习", "xuéxí"), ("努力", "nǔlì")],
           "2": [("气氛", "qìfēn"), ("叹气", "tànqì")],
           "3": [("约定", "yuēdìng"), ("勇气", "yǒngqì")]},
}


@pytest.fixture
def ledger(tmp_path):
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        yield led


@pytest.fixture(autouse=True)
def _detached():
    yield
    gentle = G._current[0]
    if gentle is not None:
        gentle.close()          # its mark let go: never one test's lock in the next
    G._current[0] = None


def _steps(tmp_path, lang, waits, **plan):
    """Three episodes in line; `waits(steps)`: the window's mark as Connect reads it between two episodes."""
    steps = FakeSteps(str(tmp_path), dict({"line": {lang: [1, 2, 3]}, "queue": {lang: [1, 2, 3]},
                                           "words": WORDS[lang], "generate_waits": waits}, **plan))
    return steps


def _mined(steps):
    return [e[1] for e in steps.log if e[0] == "mine"]


def _states(ledger, lang):
    return {j["item_id"]: (j["state"], j.get("reason")) for j in ledger.jobs(lang)}


# --- Connect's side ---------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_no_generate_waiting_means_no_pause_at_all(tmp_path, ledger, lang):
    steps = _steps(tmp_path, lang, waits=False)
    summary = runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
    assert _mined(steps) == [1, 2, 3], "one pass, every episode in its order"
    assert summary["languages"][lang]["waiting"] == {}
    assert summary["looks"] == 1


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_generate_asked_while_an_episode_mines_goes_in_after_that_episode_then_mining_goes_on(tmp_path, ledger, lang):
    # why: the finding — the journey and the level waited for 151 jobs; Sonic's A: between two episodes, never mid one
    world = {"asked": False, "through": False}

    def on_word(n, job):
        if job["item_id"] == 1 and n == 0:
            world["asked"] = True       # the window holds a Generate while episode 1's cards are being written

    steps = _steps(tmp_path, lang, waits=lambda s: world["asked"] and not world["through"], on_word=on_word)
    summary = runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
    assert _mined(steps) == [1], "episode 1 ran to its end; nothing after it while the Generate waits"
    states = _states(ledger, lang)
    assert states[1][0] == "done", "never cut mid-episode: its every step ran (record and order included)"
    assert states[2] == ("waiting", runner.GENERATE_FIRST) and states[3] == ("waiting", runner.GENERATE_FIRST), \
        "the rest wait in their places, the bar's plain words"
    assert summary["languages"][lang]["waiting"] == {2: runner.GENERATE_FIRST, 3: runner.GENERATE_FIRST}

    world["through"] = True             # the Generate ran
    assert runner._generate_through(steps, True), "the pause ends once it is through"
    runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
    assert _mined(steps) == [1, 2, 3], "mining goes on from where it stopped, in order"


def test_a_generate_waiting_before_the_first_episode_goes_first(tmp_path, ledger):
    steps = _steps(tmp_path, "ja", waits=True)
    runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
    assert _mined(steps) == []
    assert {s for s, _r in _states(ledger, "ja").values()} == {"waiting"}


def test_an_episode_you_asked_for_goes_before_the_waiting_generate_the_rest_after_it(tmp_path, ledger):
    # why: a press always goes first (gentle's rule; M-3's *Mine now* is the yes for its episode)
    steps = _steps(tmp_path, "ja", waits=True)
    runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)    # queued, all waiting
    assert _mined(steps) == []
    with ledger.transaction():
        ledger.ask("ja", 3, "2026-12-04T13:50:00.000000Z")         # *Mine now* on episode 3
    runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
    states = _states(ledger, "ja")
    assert _mined(steps) == [3], "the asked one is mined while the Generate waits"
    assert states[3][0] == "done"
    assert states[1] == ("waiting", runner.GENERATE_FIRST) and states[2] == ("waiting", runner.GENERATE_FIRST)


def test_the_pause_ends_within_seconds_of_the_generates_end_never_two_minutes_on(tmp_path, ledger, monkeypatch):
    # why: a 10-second Generate must not cost 2 minutes of mining (`_pause` asks its wakes every UPDATE_LOOK_S)
    monkeypatch.setattr(runner, "UPDATE_LOOK_S", 0.02)
    monkeypatch.setattr(runner, "LOOK_EVERY_S", 20)      # the 2-minute look, shortened: a wake missed costs 20 s
    asks = {"n": 0}

    def waits(_steps):
        asks["n"] += 1
        return asks["n"] <= 3           # waits before episode 1 and the pause's first look, then it is through

    steps = _steps(tmp_path, "ja", waits=waits)
    began = time.monotonic()
    summary = runner.run({}, ["ja"], steps=steps, ledger=ledger, cancel=threading.Event(), looks=2)
    assert time.monotonic() - began < 10, "woken by the Generate's end, not LOOK_EVERY_S"
    assert summary["looks"] == 2 and _mined(steps) == [1, 2, 3]


@pytest.mark.parametrize("waited, waits, expect", [
    (False, False, False),              # nothing waited for a Generate this pass: no wake of this kind
    (True, True, False),                # it still waits (or runs): the pause goes on
    (True, False, True),                # through: mining goes on
])
def test_the_pauses_wake_for_the_generate(tmp_path, waited, waits, expect):
    steps = _steps(tmp_path, "ja", waits=waits)
    assert runner._generate_through(steps, waited) is expect


def test_a_look_that_fails_or_a_stand_in_without_it_never_yields_nor_wakes(tmp_path, ledger):
    def broken(_steps):
        raise OSError("the locks folder can't be read")
    steps = _steps(tmp_path, "ja", waits=broken)
    runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
    assert _mined(steps) == [1, 2, 3], "a failing look is no Generate waiting"
    assert runner._generate_through(steps, True) is False, "nor a wake"

    class Old:                          # a Steps without the look (an older stand-in): as before
        pass
    assert runner._generate_through(Old(), True) is False


def test_the_real_steps_read_the_windows_mark_or_a_running_generate(monkeypatch):
    monkeypatch.setattr(power, "gentle", lambda *a, **k: (True, "8 logical CPUs"))
    steps = runner.Steps({"connect_enabled": True, "anki_connect_url": "http://127.0.0.1:8765"})
    assert steps.generate_waits() is False, "no mark, no Generate"
    with locks.take(G.GENERATE_WAITS, "Generate waiting for Connect"):
        assert steps.generate_waits() is True, "the window's mark"
    assert steps.generate_waits() is False, "let go: gone"
    monkeypatch.setattr(locks, "in_use", lambda name, *a, **k: name == "results")
    monkeypatch.setattr(locks, "read_holder", lambda name: {"verb": "Generate", "pid": 1})
    assert steps.generate_waits() is True, "a Generate running (GENERATE_FIRST's own look)"


# --- the window's side -------------------------------------------------------------------------------------------- #
class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class _Load:
    share = 0.1

    def sample(self):
        return self.share


class _World:
    """One window's registry and scheduler (the real ones), every reading a stand-in."""

    def __init__(self, gentle=True):
        self.registry = jobs.JobRegistry()
        self.clock = _Clock()
        self.lines = []
        self.g = G.Gentle(self.registry, machine=lambda: (gentle, "8 logical CPUs" if gentle else None),
                          load=_Load(), clock=self.clock, log=self.lines.append).attach(watch=False)
        self.g.ready()
        self.later(G.SETTLE_S + 1)

    def later(self, seconds=G.TICK_S):
        self.clock.now += seconds
        self.g.tick()

    def mining(self):
        return self.registry.record(jobs.CONNECT_KIND, "Making cards", automatic=True, on_quit="detach")

    def generate(self, automatic=True):
        started = []
        job = self.registry.submit("generate", "Generating (automatic)", start=started.append, automatic=automatic)
        return job, started


def _marked():
    return locks.in_use(G.GENERATE_WAITS)


def test_the_window_marks_a_generate_it_holds_for_connect_until_that_generate_is_over():
    w = _World(gentle=True)
    mining = w.mining()
    generate, started = w.generate()
    assert (generate.state, generate.reason) == (jobs.WAITING, G.TURN.format(label="Making cards"))
    assert not _marked(), "marked at the watcher's next look, never under the registry's lock"
    w.later()
    assert _marked(), "Connect sees it at its next episode boundary"
    mining.finish()                                 # Connect let it in: its mining job ends (the mirror's)
    assert generate.state == jobs.RUNNING and started
    w.later()
    assert _marked(), "still marked while it runs: Connect never starts an episode beside it"
    generate.finish()
    w.later()
    assert not _marked(), "through: Connect goes on"
    assert any("Connect lets it in" in line for line in w.lines) and any("goes on" in line for line in w.lines)


def test_a_strong_pc_never_marks_and_mines_beside_the_generate_as_before():
    w = _World(gentle=False)
    w.mining()
    generate, _ = w.generate()
    w.later()
    assert generate.state == jobs.RUNNING and not _marked()


def test_a_generate_waiting_for_something_else_is_no_mark():
    # why: only Connect's own hold is Connect's to end; a Generate held for the window's boot is not
    w = _World(gentle=True)
    w.g._ready_at = None                            # the window not booted yet
    w.g._started_at = w.clock.now
    w.mining()
    generate, _ = w.generate()
    w.later()
    assert generate.reason == G.WINDOW_FIRST and not _marked()


def test_a_stop_during_the_yielded_generate_lets_connect_go_on():
    w = _World(gentle=True)
    mining = w.mining()
    generate, _ = w.generate()
    w.later()
    mining.finish()
    assert generate.state == jobs.RUNNING
    w.registry.cancel(generate.id)                  # the bar's Stop
    w.later()
    assert _marked(), "still ending (cancelling): never an episode beside it"
    generate.finish(cancelled=True)
    w.later()
    assert not _marked()


def test_a_held_generate_stopped_before_it_ran_unmarks_too():
    w = _World(gentle=True)
    w.mining()
    generate, started = w.generate()
    w.later()
    assert _marked()
    w.registry.cancel(generate.id)
    w.later()
    assert not _marked() and not started


def test_the_window_closing_mid_yield_lets_the_mark_go_at_once():
    w = _World(gentle=True)
    w.mining()
    w.generate()
    w.later()
    assert _marked()
    w.g.close()
    assert not _marked(), "a closed window never holds Connect (a crash: the OS lets the lock go)"
    w.later()
    assert not _marked(), "and a look after the close never takes it again"


def test_a_mark_that_cant_be_taken_is_logged_and_tried_again(monkeypatch):
    w = _World(gentle=True)
    w.mining()
    w.generate()
    real = locks.take

    def refused(*a, **k):
        raise OSError("the locks folder can't be written")
    monkeypatch.setattr(locks, "take", refused)
    w.later()
    assert not _marked() and any("mark" in line for line in w.lines), "never a dead watcher"
    w.later()
    assert len([line for line in w.lines if "couldn't be set" in line]) == 1, "said once, never every second"
    monkeypatch.setattr(locks, "take", real)
    w.later()
    assert _marked()


# --- both sides together ------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_whole_turn_the_generate_between_two_episodes_then_the_rest(tmp_path, ledger, lang):
    w = _World(gentle=True)
    mining = w.mining()
    held = {}

    def on_word(n, job):
        if job["item_id"] == 1 and n == 0 and not held:
            held["job"], held["started"] = w.generate()     # the journey asks while episode 1 mines
            held["again"], _ = w.generate()                 # and the level, a moment later
            w.later()

    steps = _steps(tmp_path, lang, waits=lambda s: runner.Steps.generate_waits(s), on_word=on_word)
    runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
    assert _mined(steps) == [1] and _states(ledger, lang)[2] == ("waiting", runner.GENERATE_FIRST)
    mining.finish()                                         # Connect is between episodes: the mirror ends its job
    assert held["job"].state == jobs.RUNNING and held["started"]
    assert held["again"].state == jobs.WAITING, "never two Generates at once"
    assert not runner._generate_through(steps, True), "it runs: Connect still waits"
    held["job"].finish()
    held["again"].finish()
    w.later()
    assert runner._generate_through(steps, True)
    runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
    assert _mined(steps) == [1, 2, 3]


def test_a_generate_asked_twice_while_an_episode_mines_runs_once_after_it(tmp_path):
    # why: the journey and the level both ask while Connect mines; held for Connect's turn, the second ask is the same
    # Generate (the keeper asks again only after a run's end, and a run that read the change asks nothing) — one run
    import os
    from app.services import generate as generate_module
    from app.services import journey as journey_module
    from tests import services_helpers as h

    class _Child:
        returncode = None

        def poll(self):
            return self.returncode

    launched = []

    def launcher(run):
        run.cancel_file = os.path.join(str(tmp_path), f"cancel-{len(launched)}.flag")
        launched.append(run)
        run.started(_Child())

    w = _World(gentle=True)
    mining = w.mining()
    controller = generate_module.GenerateController(w.registry, settle=0)
    current = {"now": False}
    keeper = journey_module.JourneyKeeper(
        controller, "ja", settings=lambda: {"journey_settle_s": 0.2, "journey_settle_battery_s": 0.8},
        pending=lambda: not current["now"], battery=lambda: False, launcher=launcher,
        plan_path=os.path.join(str(tmp_path), "no-plan.json.gz"))
    try:
        keeper.changed("move")                      # the journey: *updating sentences*
        assert h.until(lambda: w.registry.live("generate"), seconds=5)
        keeper.changed("level")                     # the level moved too, a moment later
        time.sleep(0.5)                             # past the keeper's quiet time
        held = w.registry.live("generate")
        assert len(held) == 1 and held[0].reason == G.TURN.format(label="Making cards") and not launched
        w.later()
        assert _marked(), "Connect sees it at its next episode boundary"
        mining.finish()                             # Connect let it in
        assert h.until(lambda: len(launched) == 1, seconds=5)
        current["now"] = True                       # the run read both changes as it started
        launched[0].ended(0)
        assert h.until(lambda: controller.state().state == generate_module.CURRENT, seconds=5)
        time.sleep(0.5)
        assert len(launched) == 1 and keeper.asked == 1, "asked twice, run once"
        w.later()
        assert not _marked()
    finally:
        keeper.close()


def test_a_scheduler_a_test_leaves_behind_never_holds_the_next_tests_connect():
    # why: the conftest's let-go (`_gentle_mark_let_go`) — the mark is this process's lock; one left held would make
    # every later Connect loop in a shard wait (this test is its first half; the conftest's teardown the second)
    w = _World(gentle=True)
    w.mining()
    w.generate()
    w.later()
    assert _marked()
    G._current[0] = None                            # left behind as an older test file's fixture leaves it


def test_the_next_tests_connect_reads_no_mark_left_behind(tmp_path):
    # runs after the one above (file order): the scheduler it left is still referenced by nothing, never closed
    assert not _marked()
