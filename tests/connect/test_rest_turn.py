"""REST-TURN: on a PC that runs one heavy job at a time (`power.gentle`) the rest (New arrivals' estimates, the indexer,
covers, the grammar step, the store's upkeep, the re-order's catch-up) waits while Connect makes cards, and the window
keeps one mining job alive across episodes: with a long queue the rest waited for hours. Now a kind mining has held for
HOLD_MAX_S (the limit a busy computer already has) asks for the gap a Generate gets (`gentle.GENERATE_WAITS`, GEN-YIELD):
Connect stops between two episodes, the held kinds go one at a time, and mining goes on.

What a wrong answer would cost: cards that stop for good (a mark that never ends); two heavy jobs at once on a small
laptop (two held kinds, or one beside mining); an episode cut in the middle; a press that waits behind background work.
The registry and the scheduler are the real ones, their clock turned by the test; the mark is a real lock under the
test's own root; Connect's side runs against `FakeSteps` (real words, ja and zh). Never a live Anki, never a real wait.
"""
import queue
import sys
import threading

import pytest

from app import library_store as ls
from app import locks
from app.connect import feed, runner
from app.connect.ledger import Ledger
from app.services import arrivals, covers_online, journey, moves, window_idle
from app.services import gentle as G
from app.services import jobs
from tests.connect.test_gen_yield import _World, _marked, _mined, _states, _steps
from tests.test_arrivals_worker import _FIRST, _STEADY, _until
from tests.test_services_moves import lib, make_writer, write_plan      # (two of them fixtures)

MINING = G.TURN.format(label="Making cards")


@pytest.fixture
def ledger(tmp_path):
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        yield led


@pytest.fixture(autouse=True)
def _detached():
    yield
    gentle = G._current[0]
    if gentle is not None:
        gentle.close()
    G._current[0] = None


class World(_World):
    def ask(self, kind, label=None, automatic=True):
        """A background job asked of the registry -> (the job, the list its start fills)."""
        started = []
        job = self.registry.submit(kind, label or kind, start=started.append, automatic=automatic)
        return job, started

    def look(self, seconds, step=1.0, each=None):
        """The watcher's looks for `seconds`, one every `step` (`each()`: what happens between two)."""
        end = self.clock.now + seconds
        while self.clock.now < end:
            self.later(step)
            if each is not None:
                each()

    def held_long(self, *kinds):
        """Mining, and `kinds` held by it until they ask for a turn -> (the mining job, {kind: its job})."""
        mining = self.mining()
        held = {kind: self.ask(kind)[0] for kind in kinds}
        self.look(G.HOLD_MAX_S + 2)
        return mining, held

    def at_work(self, held):
        return [kind for kind, job in held.items() if job.state in (jobs.RUNNING, jobs.CANCELLING)]


# --- the mark ------------------------------------------------------------------------------------------------------ #
def test_a_kind_mining_held_for_the_limit_asks_for_the_gap_and_goes_only_once_connect_let_it_in():
    w = World()
    mining = w.mining()
    index, started = w.ask("indexer", "Reading your files")
    w.look(G.HOLD_MAX_S - 5)
    assert not _marked() and index.reason == MINING, "a short queue: mining is left alone"
    w.look(8)
    assert _marked(), "Connect sees it at its next episode boundary"
    w.look(1800)
    assert not started and index.state == jobs.WAITING and _marked(), "an episode takes as long as it takes: never beside it"
    mining.finish()                                 # Connect stopped between two episodes: the mirror ends its job
    w.later()
    assert started and index.state == jobs.RUNNING
    assert _marked(), "Connect starts no episode beside it"
    index.finish()
    w.look(G.REST_GRACE_S + 2)
    assert not _marked(), "through: Connect goes on"


def test_the_held_kinds_go_one_at_a_time_and_each_gets_its_turn():
    # why: two at once is the laptop that stutters; one kind that goes again and again starves the others
    w = World()
    mining, held = w.held_long("indexer", "library-maintain", "grammar", "arrivals-ja", "ytdlp-update")
    mining.finish()
    order = []

    def each():
        now = w.at_work(held)
        assert len(now) <= 1, now
        for kind in now:
            order.append(kind)
            held[kind].finish()
    w.look(G.REST_MAX_S, each=each)
    assert sorted(order) == sorted(held), "every one, once"
    w.look(G.REST_GRACE_S + 2)
    assert not _marked()


def test_covers_have_no_job_of_their_own_and_still_take_a_turn_alone():
    # why: covers wait between two rounds (`wait_turn`), outside the registry: the scheduler must see their round
    w = World()
    mining = w.mining()
    G.hold("covers")
    w.later()
    index, _ = w.ask("indexer")
    w.look(G.HOLD_MAX_S + 2, each=lambda: G.hold("covers"))
    assert _marked()
    mining.finish()
    w.later()
    assert G.hold("covers") is None and index.state == jobs.WAITING, "held first, let go first"
    G.working("covers", True)                       # its round
    w.look(30)
    assert index.state == jobs.WAITING and _marked(), "a round of covers is a turn"
    G.working("covers", False)
    w.look(G.REST_GRACE_S + 2)
    assert index.state == jobs.RUNNING and G.hold("covers"), "never beside the indexer"


def test_the_covers_round_says_it_is_at_work(monkeypatch):
    said = []
    monkeypatch.setattr(G, "working", lambda kind, on: said.append((kind, on)))
    monkeypatch.setattr(G, "wait_turn", lambda *a, **k: False)
    service = covers_online.Fetcher.__new__(covers_online.Fetcher)
    import threading
    service._stop, service._queue, service._later, service._cond = False, {"1": None}, {}, threading.Condition()

    def run_once():
        said.append("round")
        service._stop = True
        raise OSError("no connection")              # a round that fails lets its turn go too
    service.run_once = run_once
    service._run()
    assert said == [("covers", True), "round", ("covers", False)]


def test_a_kind_with_more_work_than_the_gap_lets_the_others_go_first_the_next_time():
    w = World()
    mining, held = w.held_long("indexer", "library-maintain")
    mining.finish()
    w.later()
    first, = w.at_work(held)
    other, = set(held) - {first}
    w.look(G.REST_MAX_S + 5)
    assert w.at_work(held) == [first], "its own work past the limit: finished, and nothing new beside it"
    held[first].finish()
    w.later()
    assert not _marked()
    mining = w.mining()
    held[first], _ = w.ask(first)                   # more of it already
    w.look(G.HOLD_MAX_S + 2)
    assert _marked()
    mining.finish()
    w.later()
    assert w.at_work(held) == [other]


# --- the mark always ends -------------------------------------------------------------------------------------------- #
def test_the_gap_ends_at_its_limit_even_when_more_is_always_asked():
    # why: a mark that never ends is cards that stop for good
    w = World()
    mining, held = w.held_long("indexer")
    mining.finish()
    rounds = []

    def each():
        if held["indexer"].state == jobs.RUNNING:
            held["indexer"].finish()
            rounds.append(1)
        if held["indexer"].state == jobs.DONE:
            held["indexer"], _ = w.ask("indexer")   # files keep coming in
    w.look(G.REST_MAX_S + 2, each=each)
    assert rounds and not _marked()
    assert held["indexer"].state == jobs.WAITING, "nothing starts as Connect takes up its next episode"


def test_a_job_that_never_ends_gives_connect_its_turn_back_all_the_same():
    w = World()
    mining, held = w.held_long("indexer")
    mining.finish()
    w.look(G.REST_END_S - 5)
    assert _marked() and w.at_work(held), "past the limit the one at work may finish"
    w.look(10)
    assert not _marked(), "but never for ever"


def test_a_mining_job_the_window_never_sees_end_doesnt_hold_connect_for_good():
    # why: Connect stopped at the mark, and the window's own look at it hangs (a dead network folder)
    w = World()
    w.held_long("indexer")
    assert _marked()
    w.look(G.REST_WAIT_MAX_S, step=5)
    assert not _marked()


def test_nothing_starts_between_the_gaps_end_and_connects_next_episode():
    w = World()
    mining, held = w.held_long("indexer", "library-maintain")
    mining.finish()
    w.look(G.REST_MAX_S + 1)                        # the first one works through the whole gap
    first, = w.at_work(held)
    other, = set(held) - {first}
    held[first].finish()
    w.look(3)
    assert not _marked() and held[other].state == jobs.WAITING, "Connect is about to take up its next episode"
    mining = w.mining()
    w.look(60)
    assert held[other].state == jobs.WAITING and not _marked(), "and it is held anew, from now"
    mining.finish()                                 # its queue is through
    w.later()
    assert held[other].state == jobs.RUNNING


def test_connect_stopped_in_the_gap_lets_the_rest_go_on_by_itself():
    w = World()
    mining, held = w.held_long("indexer", "library-maintain")
    mining.finish()
    w.look(G.REST_MAX_S + 1)
    first, = w.at_work(held)
    other, = set(held) - {first}
    held[first].finish()
    w.look(G.REST_BACK_S + 3)                       # no episode comes: Connect was paused or stopped
    assert held[other].state == jobs.RUNNING and not _marked()


def test_nothing_held_any_more_unmarks():
    w = World()
    mining, held = w.held_long("indexer")
    assert _marked()
    w.registry.cancel(held["indexer"].id)
    w.look(2)
    assert not _marked() and mining.state == jobs.RUNNING


def test_a_step_that_stopped_asking_unmarks():
    w = World()
    w.mining()
    w.look(G.HOLD_MAX_S + 2, each=lambda: G.hold("covers"))
    assert _marked()
    w.look(G.REST_ASK_S + 2)                        # covers were switched off
    assert not _marked()


def test_the_window_closing_or_the_plug_back_ends_the_gap_at_once():
    w = World()
    mining, held = w.held_long("indexer")
    assert _marked()
    w.g.close()
    assert not _marked()
    mining.finish()
    assert held["indexer"].state == jobs.RUNNING, "nothing of the gap is left behind"
    w.later()
    assert not _marked(), "a look after the close never takes it again"

    w = World()
    mining, held = w.held_long("indexer", "library-maintain")
    w.g._machine = lambda: (False, None)            # plugged in: side by side again
    w.look(G.BATTERY_EVERY_S + 1)
    assert not _marked() and len(w.at_work(held)) == 2


# --- what never changes ---------------------------------------------------------------------------------------------- #
def test_a_strong_pc_is_unchanged():
    w = World(gentle=False)
    mining = w.mining()
    held = {kind: w.ask(kind)[0] for kind in ("indexer", "library-maintain", "arrivals-ja")}
    assert len(w.at_work(held)) == 3, "beside mining, at once"
    w.ask("grammar")                                # it waits for the indexer (they write one store), as ever
    w.look(G.HOLD_MAX_S * 3, step=5)
    assert not _marked() and mining.state == jobs.RUNNING
    assert not [line for line in w.lines if "turn" in line]


def test_a_kind_you_paused_never_stops_connect():
    # why: its circle paused, New arrivals can't use a turn: Connect would stop every five minutes for nothing
    w = World()
    w.registry.gate(lambda kind: "Paused" if kind == "arrivals-ja" else None, automatic=True)
    w.mining()
    w.ask("arrivals-ja")
    w.look(G.HOLD_MAX_S * 2, step=5)
    assert not _marked()


def test_another_heavy_job_at_work_is_no_reason_to_stop_connect():
    # why: an index that began before mining holds the rest itself: the gap would pass unused
    w = World()
    index, _ = w.ask("indexer")
    assert index.state == jobs.RUNNING
    mining = w.mining()
    grammar, _ = w.ask("library-maintain")
    w.look(G.HOLD_MAX_S * 2, step=5)
    assert not _marked()
    index.finish()
    w.look(2)
    assert _marked()
    mining.finish()
    w.later()
    assert grammar.state == jobs.RUNNING


def test_an_update_check_that_asks_every_five_minutes_takes_no_turn():
    w = World()
    mining = w.mining()
    G.hold("covers")
    w.look(G.HOLD_MAX_S + 2, each=lambda: (G.hold("covers"), G.hold("hato-update")))
    mining.finish()
    w.later()
    assert G.hold("covers") is None                 # its round is short
    w.look(G.REST_GRACE_S + 2)
    assert not _marked(), "covers are through: Connect goes on, no turn for an update that asks again in minutes"


def test_a_press_in_the_gap_goes_at_once_and_a_generate_goes_before_the_rest():
    w = World()
    mining, held = w.held_long("indexer")
    mining.finish()
    w.later()
    G.press("arrivals-ja", True, owner=w)
    assert G.hold("arrivals-ja") is None, "a press (What if) is never held, a gap or not"
    G.press("arrivals-ja", False, owner=w)
    held["indexer"].finish()

    w.g.close()
    w = World()
    mining, held = w.held_long("indexer")
    generate, _ = w.generate()
    w.later()
    mining.finish()
    w.later()
    assert generate.state == jobs.RUNNING and held["indexer"].state == jobs.WAITING
    w.look(G.REST_MAX_S * 2)
    assert _marked()
    generate.finish()
    w.later()
    w.later()
    assert held["indexer"].state == jobs.RUNNING, "a long Generate takes nothing from the rest's turn"
    w.look(10)
    assert _marked()


def test_an_episode_you_ask_for_in_the_gap_starts_nothing_beside_it():
    w = World()
    mining, held = w.held_long("indexer", "library-maintain")
    mining.finish()
    w.later()
    first, = w.at_work(held)
    other, = set(held) - {first}
    mining = w.mining()                             # *Mine now*: Connect makes it, mark or not (a press goes first)
    held[first].finish()
    w.look(200)
    assert held[other].state == jobs.WAITING, "never beside mining"
    mining.finish()
    w.look(2)
    assert held[other].state == jobs.RUNNING, "then the gap goes on"


def test_a_busy_computer_never_spends_the_gap_on_waiting():
    # why: held five minutes already; a gap that waits for a quieter moment stops the cards for nothing
    w = World()
    mining, held = w.held_long("indexer")
    w.g._load.share = 0.99
    w.look(G.LOAD_WINDOW_S + 3)
    assert w.g.busy
    mining.finish()
    w.look(2)
    assert w.g.busy and held["indexer"].state == jobs.RUNNING


# --- Connect's side -------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_whole_turn_the_rest_between_two_episodes_then_mining_goes_on(tmp_path, ledger, lang):
    w = World()
    mining, held = w.mining(), {}

    def on_word(n, job):
        if job["item_id"] == 1 and n == 0 and not held:
            held["indexer"] = w.ask("indexer")[0]
            w.look(G.HOLD_MAX_S + 2)                # episode 1 takes a while

    steps = _steps(tmp_path, lang, waits=lambda s: runner.Steps.generate_waits(s), on_word=on_word,
                   gap_line=lambda s: runner.Steps.gap_line(s))
    summary = runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
    assert _mined(steps) == [1] and _states(ledger, lang)[1][0] == "done", "never cut in the middle"
    assert summary["languages"][lang]["waiting"] == {2: runner.REST_FIRST, 3: runner.REST_FIRST}
    mining.finish()
    w.later()
    assert held["indexer"].state == jobs.RUNNING and not runner._generate_through(steps, True)
    held["indexer"].finish()
    w.look(G.REST_GRACE_S + 2)
    assert runner._generate_through(steps, True)
    runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
    assert _mined(steps) == [1, 2, 3]


def test_an_episode_you_asked_for_goes_first(tmp_path, ledger):
    steps = _steps(tmp_path, "ja", waits=True, gap_line=runner.REST_FIRST)
    runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
    with ledger.transaction():
        ledger.ask("ja", 3, "2026-12-23T01:00:00.000000Z")
    runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda _s: None, looks=1)
    assert _mined(steps) == [3]
    assert _states(ledger, "ja")[1] == ("waiting", runner.REST_FIRST)


def test_connect_goes_on_within_seconds_of_the_gaps_end(tmp_path, ledger, monkeypatch):
    # why: the pause must know this line too, or a one-minute gap costs a two-minute look on top
    naps = []

    class Cancel:                                   # the pause's Event: each wait counted, never waited
        def wait(self, seconds):
            naps.append(seconds)
            return False

        def is_set(self):
            return False
    steps = _steps(tmp_path, "ja", waits=lambda s: not naps, gap_line=runner.REST_FIRST)
    summary = runner.run({}, ["ja"], steps=steps, ledger=ledger, cancel=Cancel(), looks=2)
    assert summary["looks"] == 2 and _mined(steps) == [1, 2, 3]
    assert naps == [runner.UPDATE_LOOK_S]


def test_connects_line_says_which_of_the_two_it_waits_for(monkeypatch):
    steps = runner.Steps({"connect_enabled": True, "anki_connect_url": "http://127.0.0.1:8765"})
    with locks.take(G.GENERATE_WAITS, G.REST_VERB):
        assert steps.generate_waits() is True and steps.gap_line() == runner.REST_FIRST
        monkeypatch.setattr(runner, "_generate_first", lambda: True)
        assert steps.gap_line() == runner.GENERATE_FIRST, "a Generate that runs now is what it waits for"
        monkeypatch.setattr(runner, "_generate_first", lambda: False)
    with locks.take(G.GENERATE_WAITS, G.GENERATE_VERB):
        assert steps.gap_line() == runner.GENERATE_FIRST
    monkeypatch.setattr(locks, "read_holder", lambda name: None)
    assert steps.gap_line() == runner.GENERATE_FIRST, "a holder that can't be read: as before"


def test_the_wait_is_a_plain_one_never_amber():
    assert runner.holds_every(runner.REST_FIRST) and not runner.anki_needs_you(runner.REST_FIRST)
    rec = {"languages": {"ja": {"jobs": [{"item": 1, "job": 1, "state": "waiting", "reason": runner.REST_FIRST}]}}}
    item = feed.build(rec, "ja").items[1]
    assert (item.kind, item.tip) == (feed.WAITING, runner.REST_FIRST)


# --- beside a paused circle (ARR-PAUSE) ------------------------------------------------------------------------------ #
FILES = {"ja": [f"HighPriority/葬送のフリーレン/第{n:02d}話 旅立ちの章.srt" for n in range(1, 4)],
         "zh": [f"HighPriority/漫长的季节/第{n:02d}集 桦林往事.srt" for n in range(1, 4)]}


@pytest.mark.parametrize("when", ["at work", "waiting"])
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_new_arrivals_paused_in_the_gap_ends_it_and_the_resume_brings_every_number(monkeypatch, lang, when):
    # why: a pause and the gap that each wait for the other would stop the cards for good; and a number the pause cut
    # off that is answered with an error stays a dash. Paused while its files are counted in the gap, or while they
    # wait behind the kind whose turn it is
    monkeypatch.setattr(arrivals, "GRACE", 0.3)
    w, held, got = World(), [], queue.Queue()
    w.registry.gate(lambda kind: "paused" if held and kind == f"arrivals-{lang}" else None, automatic=True, pause=True)
    client = arrivals.ArrivalsWorker(w.registry, lang, command=[sys.executable, "-c", _FIRST])

    def counting():
        return [job for job in w.registry.live() if job.kind == f"arrivals-{lang}"]
    try:
        mining = w.mining()
        index = w.ask("indexer")[0] if when == "waiting" else None
        w.later()
        for path in FILES[lang]:
            client.estimate(path, callback=got.put)
        w.look(G.HOLD_MAX_S + 2)
        assert _marked() and not client.running and got.empty()
        mining.finish()                             # Connect stopped between two episodes
        w.later()
        answers = []
        if when == "at work":
            answers.append(got.get(timeout=30))
            assert _until(lambda: client._attempt and len(client._attempt.sent) == 2, 30), "in the middle of the next"
        else:
            assert index.state == jobs.RUNNING and not client.running
        held.append(True)                           # the circle's click: its gate, then its live job cancelled
        for job in counting():
            w.registry.cancel(job.id)
        assert _until(lambda: not client.running and [job.state for job in counting()] == [jobs.WAITING], 30), "kept"
        if index is not None:
            index.finish()
        spent = w.g._gap_spent
        w.look(G.REST_ASK_S + G.REST_GRACE_S + 2)
        assert not _marked() and w.g._gap_spent - spent < G.REST_MAX_S / 2, "the gap ends by itself, not at its limit"
        assert got.empty() and not client.running, "no number, and no dash either"

        mining = w.mining()                         # cards again, the circle still paused
        w.look(G.HOLD_MAX_S * 2, step=5)
        assert not _marked() and mining.state == jobs.RUNNING, "a paused circle asks for no turn"
        client._command = [sys.executable, "-c", _STEADY]
        held.clear()                                # the second click
        w.registry.reschedule()
        w.look(G.HOLD_MAX_S - 5)
        assert not _marked() and got.empty() and not client.running, "never beside mining"
        w.look(10)
        assert _marked(), "held again as long, it asks again"
        mining.finish()
        w.later()
        while len(answers) < 3:
            answers.append(got.get(timeout=30))
        assert [(a.get("path"), a.get("error")) for a in answers] == [(path, None) for path in FILES[lang]]
        assert got.empty(), "each once"
    finally:
        client.stop()
        w.registry.quit(timeout=5)


# --- beside a save and a new plan's read (HOLD-LANDING) ---------------------------------------------------------------- #
def _placed(store):
    """The rows a Generate counts, in their order -> [(id, tier, its file)]."""
    return [(i, tier, store.item(i)["rel_path"]) for tier in ("now", "soon", "goal") for i in store.ids(tier)]


@pytest.mark.parametrize("first", ["the move", "the landing"])
def test_a_row_moved_as_a_generate_lands_in_the_gap_beside_a_paused_circle_is_saved_and_nobody_waits_for_another(
        monkeypatch, tmp_path, lib, make_writer, first):
    # why: three things wait here, each for its own: the new plan's reads for the save, the paused circle for its click,
    # Connect for the gap's end. Two that waited for each other: a move never saved, cards that stop for good, numbers
    # that never come. No limit may end a wait: the reads' is far off, so only the save's end lets them go on
    lang = lib.language
    monkeypatch.setattr(arrivals, "GRACE", 0.3)
    monkeypatch.setattr(window_idle, "SAVE_SPAN_S", 300.0)
    free, asked, aside, ordered, reading, read_on = (threading.Event() for _ in range(6))
    real_lock, real_wait, real_pacer = ls._WriteLock.acquire, window_idle._saved.wait, window_idle.pacer

    def acquire(self, timeout=ls.LOCK_TIMEOUT):     # the store answers a writer only once `free`
        asked.set()
        assert free.wait(200)
        return real_lock(self, timeout)

    def wait(timeout=None):
        aside.set()
        return real_wait(timeout)

    def pacer(*most):                               # the numbers' read held in its middle until `read_on`: it has taken
        step = real_pacer(*most)                    # the library's order, and works on it

        def stop():
            if ordered.is_set() and threading.current_thread() is not keeper:
                reading.set()
                assert read_on.wait(200)
            step()
        return stop
    w, held, got = World(), [], queue.Queue()
    w.registry.gate(lambda kind: "paused" if held and kind == f"arrivals-{lang}" else None, automatic=True, pause=True)
    client = arrivals.ArrivalsWorker(w.registry, lang, command=[sys.executable, "-c", _STEADY])
    plan, kept = str(tmp_path / "plan.json.gz"), []
    numbers, after = (moves.Numbers(lib.opener(), lang, plan_file=plan) for _ in range(2))
    writer, heard = make_writer(numbers=numbers)
    keeper = threading.Thread(target=lambda: kept.append(journey._load_plan(plan)))
    row, (top, *_rest) = lib.ids("goal")[-1], lib.ids("now")
    placed = _placed(lib.store)

    def write(seed):
        write_plan(plan, [rel for _i, _t, rel in placed], [tier for _i, tier, _r in placed], language=lang, seed=seed,
                   n_words=400)

    def resumed():
        """The second click: every number comes, once each, with whatever else still waits."""
        held.clear()
        w.registry.reschedule()
        for _ in range(60):
            w.later()
        answers = [got.get(timeout=60) for _ in FILES[lang]]
        assert [(a.get("path"), a.get("error")) for a in answers] == [(path, None) for path in FILES[lang]]
        assert got.empty()
    try:
        write(3)                                    # the last Generate's plan: its numbers stand on the rows
        numbers.load()
        assert numbers.idle(60) and numbers.why() is None
        mining = w.mining()
        generate, _ = w.generate()
        for path in FILES[lang]:
            client.estimate(path, callback=got.put)
        w.look(G.HOLD_MAX_S + 2)
        assert _marked() and generate.state == jobs.WAITING
        mining.finish()                             # Connect stopped between two episodes: the Generate goes in
        w.later()
        assert generate.state == jobs.RUNNING
        held.append(True)                           # the circle's click
        for job in [job for job in w.registry.live() if job.kind == f"arrivals-{lang}"]:
            w.registry.cancel(job.id)
        write(4)
        old = numbers._plan_key

        def land():
            generate.finish()                       # its end: the numbers and the journey's keeper read the new plan
            numbers.resync()
            keeper.start()

        if first == "the move":
            monkeypatch.setattr(ls._WriteLock, "acquire", acquire)
            monkeypatch.setattr(window_idle._saved, "wait", wait)
            writer.move([row], "now", before_id=top)
            assert asked.wait(30)
            land()
            assert aside.wait(30), "the reads let the save go first"
            w.look(G.REST_GRACE_S + G.REST_BACK_S + 5)
            assert not _marked(), "the gap ends by itself: not at the save's end, nor at the resume"
            assert got.empty() and not client.running, "still paused: no number, no dash"
            resumed()
            assert not heard.saved and numbers._plan_key == old and keeper.is_alive(), "only now may the save end"
            free.set()
        else:
            monkeypatch.setattr(window_idle, "pacer", pacer)
            real_order = numbers._order
            monkeypatch.setattr(numbers, "_order", lambda store: (real_order(store), ordered.set())[0])
            land()
            assert reading.wait(30)
            writer.move([row], "now", before_id=top)
            assert _until(lambda: heard.saved, 30), "saved in the middle of the read, the gap still on"
            assert _marked() and not numbers.idle(0)
            w.look(G.REST_GRACE_S + G.REST_BACK_S + 5)
            assert not _marked(), "the gap waits for no read"
            read_on.set()
        assert _until(lambda: heard.saved, 60) and lib.ids("now")[0] == row and not heard.notes
        assert _until(lambda: numbers._plan_key != old, 60) and numbers.idle(60) and numbers.why() is None
        keeper.join(60)
        assert kept and kept[0] is not None
        after.load()                                # the same plan, read when all is done
        assert after.idle(60) and numbers()[1] == after()[1] and numbers._engine._order == after._engine._order
        if first == "the landing":
            assert got.empty() and not client.running
            resumed()
        mining = w.mining()                         # Connect goes on, and nothing of all this asks for its turn
        w.look(G.HOLD_MAX_S * 2, step=5)
        assert not _marked() and mining.state == jobs.RUNNING
    finally:
        free.set()
        read_on.set()
        client.stop()
        w.registry.quit(timeout=30)
        numbers.close()
        after.close()
