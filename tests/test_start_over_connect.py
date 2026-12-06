"""START-OVER (3.0.24; the 3.0.23 cut's 323f): *Start over completely* (and *Put back*) stops Connect's run first,
instead of waiting 30 s and refusing while it runs. The press is the learner's yes.

The case found on the 3.0.23 build: a ⇄ ask with Anki closed starts Connect by itself (SWAP-WHEN); it waits in its
2-minute looks while a Surasura window is open (Haya-CL) — and the restarted window's start gate, running the move, is
such a window. So the gate waited 30 s, refused (*… is still running: close it, then try again*), and *Try again*
could never succeed: Connect never ended while that screen was open. Only Quit got out.

Now: while a Start over's journal is there and its mover holds the profile-move lock (it waits for the other programs),
Connect stops at its next step boundary — in its pause within UPDATE_LOOK_S, a job under way cut as a pause cuts it
(its cards so far kept, never a Stop of yours) — and the mover waits for it up to CONNECT_WAIT, saying *Stopping card
making first…*. A Connect that doesn't stop in time is refused in words that say so, and *Try again* works. Any other
program is waited for WAIT s and refused by name, as before. Connect's own running mark is named "connect" (the
command line's call of `connect`), so the mover tells it from the other command-line calls.

What a wrong answer would cost a learner: a Start over that can't run without Quit (the finding); or the other way, a
Connect that stops when no Start over is running — after *Not now* the request stays `asked` for the next start, and a
Connect that stopped on the journal alone would stop for good. (*Move my library* stops it too since MOVE-STOPS, in its
own words: tests/test_move_stops_connect.py.)

The Connect here is the real loop (`runner.run`) in a child process with `FakeSteps` (real ja / zh words, its cap
reached: an outside wait), the real window look and the real Start over look; the window is this test process's own
running mark. Never a live Anki.
"""
import json
import os
import subprocess
import sys
import textwrap
import time

import pytest

from app import locks, path_utils, profile_reset
from app.connect import runner
from tests.test_profile_reset import _child, _end, _profile, _snapshot

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STOPPED = getattr(runner, "STOPPED_FOR_START_OVER", "(no STOPPED_FOR_START_OVER before START-OVER)")   # red first
REFUSED_CONNECT = getattr(profile_reset, "REFUSED_CONNECT", "(no REFUSED_CONNECT before START-OVER)")
WAITING = {"cap": 300, "waiting": 300}     # the learner's cap reached: "Your 300 cards are waiting" (an outside wait)


@pytest.fixture(autouse=True)
def _no_mark_of_our_own():
    yield
    while locks._mark:
        locks.release_running()
    profile_reset.cancel_request()


# The real Connect loop in a child: its running mark ("connect", as the command line names it now) and Connect's own
# lock held for its life, as `surasura-cli connect` holds them; the window look and the Start over look are the real
# ones (`runner.Steps`'), its pause asks every 0.2 s (UPDATE_LOOK_S) inside a 10-minute look
_CONNECT = textwrap.dedent("""
    import json, os, sys
    sys.path.insert(0, sys.argv[1])
    from app import locks
    from app.connect import kick, runner
    from app.connect.ledger import Ledger
    from tests.connect.test_no_window_exit import Steps
    runner.UPDATE_LOOK_S, runner.LOOK_EVERY_S = 0.2, 600
    plan = json.loads(sys.argv[2])
    locks.hold_running("connect")
    held = locks.take(kick.LOCK, "Connect")
    steps = Steps(plan["folder"], plan)
    said = []
    def window_open():                                              # the real look, at the real running marks
        if not said:
            said.append(True)
            print("looked", flush=True)                             # its first look done: the test may go on
        return runner.Steps.window_open(steps)
    steps.window_open = window_open
    real = getattr(runner.Steps, "start_over", None)                # (none before START-OVER: it never stops)
    steps.start_over = (lambda: real(steps)) if real else (lambda: False)
    with Ledger(os.path.join(plan["folder"], "ledger.sqlite")) as ledger:
        summary = runner.run({}, [plan["lang"]], steps=steps, ledger=ledger, looks=plan.get("looks", 5000))
        print(json.dumps({"summary": summary, "jobs": ledger.jobs(plan["lang"])}, default=str), flush=True)
""")


def _connect(tmp_path, lang="ja", **plan):
    plan = dict({"folder": str(tmp_path), "lang": lang, "line": {lang: [1]}, "queue": {lang: [1]}}, **WAITING, **plan)
    env = {k: v for k, v in os.environ.items() if k != "PYTEST_CURRENT_TEST"}
    proc = subprocess.Popen([sys.executable, "-c", _CONNECT, REPO, json.dumps(plan)], stdout=subprocess.PIPE,
                            stdin=subprocess.DEVNULL, text=True, encoding="utf-8", env=env)
    assert proc.stdout.readline().strip() == "looked", "its first look"
    return proc


def _answer(proc, within):
    try:
        out, _ = proc.communicate(timeout=within)
    except subprocess.TimeoutExpired:
        proc.kill()                 # still waiting: never a leaked child
        proc.communicate(timeout=10)
        raise AssertionError(f"Connect still running {within} s on") from None
    assert proc.returncode == 0, out
    return json.loads(out.strip().splitlines()[-1])


def _kill(proc):
    if proc.poll() is None:
        proc.kill()
        proc.communicate(timeout=10)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_start_over_stops_a_connect_waiting_beside_the_window_and_then_runs(tmp_path, lang):
    # why: the finding end to end — Connect waits in its looks because a window is open (the restarted window's gate
    # is one); Start over must not refuse after its 30 s wait, it stops Connect first and runs
    _profile()
    settings = path_utils.get_settings_path()
    locks.hold_running("window")                 # the restarted window, whose start gate runs the move
    connect = _connect(tmp_path, lang)
    try:
        time.sleep(0.6)                          # three of its 0.2 s pause steps with the window open
        assert connect.poll() is None, "with the window open Connect waits on (the 323f state)"
        profile_reset.request(profile_reset.START_OVER)
        told = []
        started = time.monotonic()
        answer = profile_reset.run(wait=0.3, on_wait=told.append)
        took = time.monotonic() - started
        assert answer["status"] == "done", answer
        assert told and told[0][0]["kind"] == "connect" and told[0][0]["pid"] == connect.pid
        assert took < 20, "within seconds of the press, never Connect's 10-minute look"
        assert not os.path.exists(settings), "the profile was set aside"
        got = _answer(connect, within=30)
    finally:
        _kill(connect)
    assert got["summary"].get("stopped") == STOPPED
    assert [j["state"] for j in got["jobs"]] == ["waiting"], "its wait kept in its ledger, never dropped"


def test_a_connect_that_doesnt_stop_in_time_is_refused_in_words_that_say_so_and_try_again_runs(tmp_path,
                                                                                                monkeypatch):
    # why: a Connect stuck in a step that never reaches a boundary (or an older Connect) must not hang the gate: it is
    # waited for CONNECT_WAIT (not WAIT), refused with words that don't ask the learner to close what he can't see,
    # the request kept — and *Try again* runs once it has ended
    monkeypatch.setattr(profile_reset, "CONNECT_WAIT", 0.8, raising=False)
    _profile()
    before = _snapshot()
    proc = _child(tmp_path, 'locks.hold_running("connect")', "connect")
    try:
        profile_reset.request(profile_reset.START_OVER)
        told = []
        started = time.monotonic()
        answer = profile_reset.run(wait=0.1, on_wait=told.append)
        assert time.monotonic() - started >= 0.8, "Connect gets CONNECT_WAIT to stop, not the 0.1 s"
        assert answer["status"] == "refused" and answer["reason"] == "running"
        assert answer["words"] == REFUSED_CONNECT and answer["holder"]["kind"] == "connect"
        assert len(told) == 1 and _snapshot() == before
        assert profile_reset.pending()["status"] == profile_reset.ASKED      # kept for *Try again*
    finally:
        _end(proc)
    assert profile_reset.run(wait=0)["status"] == "done", "Try again, Connect gone: it runs"


def test_any_other_program_is_still_waited_for_its_30_s_only_and_named(tmp_path, monkeypatch):
    # why: only Connect stops by itself; Piyo's helper or a window in another sign-in is the learner's to close, so the
    # longer wait is Connect's alone
    monkeypatch.setattr(profile_reset, "CONNECT_WAIT", 30.0, raising=False)
    _profile()
    proc = _child(tmp_path, 'locks.hold_running("mcp")', "piyo")
    try:
        profile_reset.request(profile_reset.START_OVER)
        started = time.monotonic()
        answer = profile_reset.run(wait=0.3)
        assert time.monotonic() - started < 10
        assert answer["status"] == "refused" and answer["words"] == profile_reset.REFUSED_RUNNING.format(
            who=profile_reset.WHO["mcp"])
    finally:
        _end(proc)


def test_connect_is_asked_to_stop_only_while_a_start_over_waits_for_it(tmp_path):
    # why: the look Connect reads at its step boundaries — never on the journal alone (after *Not now* it stays
    # `asked` until the next start), never for the profile-move lock alone (*Move my library* writes no journal)
    look = profile_reset.stopping_connect
    assert look() is False, "no journal, no mover"
    profile_reset.request(profile_reset.START_OVER)
    assert look() is False, "an asked request with no mover running (Not now): Connect goes on"
    mover = _child(tmp_path, 'held = locks.take(locks.PROFILE_MOVE, "Setting your old Surasura aside")', "mover")
    try:
        assert look() == profile_reset.START_OVER, "the mover waits for the others: Connect stops"
        profile_reset.cancel_request()
        assert look() is False, "the profile-move lock alone, for no library move, is no Start over"
    finally:
        _end(mover)


def test_the_look_says_no_when_the_journal_cant_be_looked_at(monkeypatch):
    # why: a look that fails must never stop Connect (nor raise into its loop)
    def broken():
        raise OSError("the local data folder is unreachable")
    with monkeypatch.context() as m:            # undone before the fixture's own clean-up reads the journal
        m.setattr(profile_reset, "journal_path", broken)
        assert profile_reset.stopping_connect() is False


def test_the_command_lines_connect_call_holds_a_connect_mark_and_every_other_call_a_cli_mark(monkeypatch):
    # why: the mover tells Connect apart by its mark's kind; every other call stays "cli" (named *Surasura's command
    # line* in a refusal)
    import io
    from app.cli import __main__ as cli
    seen = []
    real = locks.hold_running
    monkeypatch.setattr(locks, "hold_running", lambda kind, **kw: seen.append(kind) or real(kind, **kw))
    verb = cli.VERBS["connect"]
    monkeypatch.setitem(cli.VERBS, "connect", (verb[0], lambda args: {"skipped": "a stand-in"}, verb[2]))
    cli.main(["connect"], out=io.StringIO())
    cli.main(["status"], out=io.StringIO())
    assert seen == ["connect", "cli"] and not locks._mark


# --- Connect's side, against FakeSteps (real words, ja and zh) ---------------------------------------------------- #

EPISODE_WORDS = {
    "ja": [("上層部", "ジョウソウブ"), ("一生懸命", "イッショウケンメイ"), ("走り出す", "ハシリダス")],
    "zh": [("认真", "ren4 zhen1"), ("约定", "yue1 ding4"), ("勇气", "yong3 qi4")],
}


@pytest.fixture
def ledger(tmp_path):
    from app.connect.ledger import Ledger
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        yield led


def _fake(tmp_path, lang, items=(1,)):
    from tests.connect.fake_steps import FakeSteps

    class Steps(FakeSteps):
        asked = False               # the Start over look's answer (the test asks mid-run)

        def start_over(self):
            return self.asked
    words = {str(i): EPISODE_WORDS[lang] for i in items}
    return Steps(str(tmp_path), {"line": {lang: list(items)}, "words": words})


def _queue(ledger, lang, item_id):
    with ledger.transaction():
        return ledger.queue(lang, item_id, "user", None, store_id="store-1")


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_start_over_asked_mid_batch_cuts_the_job_keeps_its_cards_and_the_next_start_finishes_it(
        tmp_path, ledger, lang):
    # why: Connect must end within seconds even mid-episode, but never lose a card it made nor read the cut as your
    # Stop (a Start over refused or *Not now* goes on from the step at the next start)
    job_id = _queue(ledger, lang, 1)
    steps = _fake(tmp_path, lang)

    def ask(n, _job):
        if n == 1:
            steps.asked = True                  # the press came after the batch's first card
    steps.plan["on_word"] = ask
    summary = runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=3)
    job = ledger.job_by_id(job_id)
    assert (job["state"], job["reason"], job["resume"]) == ("waiting", STOPPED, "mining")
    assert not ledger.is_stopped(job_id) and not ledger.held_by_stop(job), "no Stop of yours"
    assert steps.anki.words() == [EPISODE_WORDS[lang][0][0]], "the card made before the press is kept"
    assert summary.get("stopped") == STOPPED
    after = _fake(tmp_path, lang)                # Start over didn't run: the next start finishes the episode
    runner.run({}, [lang], steps=after, ledger=ledger, sleep=lambda s: None, looks=1)
    assert ledger.job_by_id(job_id)["state"] == "done"
    assert [e[3] for e in after.log if e[0] == "mine"] == [[w for w, _r in EPISODE_WORDS[lang][1:]]]


def test_a_start_over_waiting_before_a_look_starts_no_job(tmp_path, ledger):
    job_id = _queue(ledger, "ja", 1)
    steps = _fake(tmp_path, "ja")
    steps.asked = True
    summary = runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda s: None, looks=3)
    assert summary.get("stopped") == STOPPED and not [e for e in steps.log if e[0] == "mine"]
    assert ledger.job_by_id(job_id)["state"] == "queued", "untouched for the next start"


def test_no_start_over_changes_nothing(tmp_path, ledger):
    job_id = _queue(ledger, "zh", 1)
    summary = runner.run({}, ["zh"], steps=_fake(tmp_path, "zh"), ledger=ledger, sleep=lambda s: None, looks=3)
    assert ledger.job_by_id(job_id)["state"] == "done" and "stopped" not in summary


def test_the_start_over_look_is_no_for_a_stand_in_without_it_or_a_look_that_fails():
    class Bare:
        pass

    class Failing:
        def start_over(self):
            raise OSError("the journal can't be looked at")
    assert runner._start_over(Bare()) is False and runner._start_over(Failing()) is False
    assert runner._cut_now(Failing()) is None


def test_a_run_stopped_for_start_over_starts_no_connect_again_and_waits_for_no_release_check(monkeypatch):
    # why: the mover waits on this process's exit: no Connect started again, no wait for Anki Miner's release check
    from app.cli import connect_verbs
    from app.connect import am_release, kick
    kicked, finished = [], []
    monkeypatch.setattr(connect_verbs, "_kick", lambda loaded: kicked.append(loaded))
    monkeypatch.setattr(connect_verbs, "_woken_since", lambda summary: True)
    monkeypatch.setattr(runner, "run", lambda loaded, languages, looks=None: {"stopped": STOPPED})
    monkeypatch.setattr(am_release, "running", lambda: True)
    monkeypatch.setattr(am_release, "finish", lambda: finished.append(True))
    if locks.in_use(kick.LOCK):
        pytest.skip("another Connect holds this test root's lock")
    connect_verbs._loop({}, ["ja"])
    assert kicked == [] and finished == []


def test_connect_and_a_window_in_another_sign_in_the_refusal_names_the_window(tmp_path, monkeypatch):
    # why: Connect stops by itself; the program the learner has to close is the one the refusal must name
    monkeypatch.setattr(profile_reset, "CONNECT_WAIT", 0.5, raising=False)
    _profile()
    connect = _child(tmp_path, 'locks.hold_running("connect")', "connect")
    window = _child(tmp_path, 'locks.hold_running("window")', "window")
    try:
        profile_reset.request(profile_reset.START_OVER)
        answer = profile_reset.run(wait=0.1)
        assert answer["status"] == "refused" and answer["holder"]["kind"] == "window"
        assert answer["words"] == profile_reset.REFUSED_RUNNING.format(who=profile_reset.WHO["window"])
    finally:
        _end(connect)
        _end(window)


def test_the_wait_is_told_again_when_the_programs_waited_for_change_and_ends_once_none_is_left(monkeypatch):
    # why: the gate's words follow the wait (*Stopping card making first…* → a window's name, or the move running)
    turns = [[{"kind": "connect", "pid": 1}], [{"kind": "connect", "pid": 1}],
             [{"kind": "connect", "pid": 1}, {"kind": "window", "pid": 2}], [{"kind": "window", "pid": 2}], []]
    monkeypatch.setattr(locks, "running_others", lambda: turns.pop(0) if len(turns) > 1 else turns[0])
    monkeypatch.setattr(locks, "POLL", 0)
    monkeypatch.setattr(profile_reset, "CONNECT_WAIT", 30.0, raising=False)
    told = []
    assert profile_reset._wait_others(5, lambda others: told.append([o["kind"] for o in others]), None) == []
    assert told == [["connect"], ["connect", "window"], ["window"]]


def test_with_connect_gone_the_rest_get_only_the_ordinary_wait(monkeypatch):
    # why: the longer wait is Connect's while its mark is there, never carried over to the program left after it
    turns = [[{"kind": "connect", "pid": 1}], [{"kind": "mcp", "pid": 3}]]
    monkeypatch.setattr(locks, "running_others", lambda: turns.pop(0) if len(turns) > 1 else turns[0])
    monkeypatch.setattr(locks, "POLL", 0.05)
    monkeypatch.setattr(profile_reset, "CONNECT_WAIT", 30.0, raising=False)
    started = time.monotonic()
    left = profile_reset._wait_others(0.3, None, None)
    assert [o["kind"] for o in left] == ["mcp"] and time.monotonic() - started < 5


def test_a_program_left_after_a_slow_connect_still_gets_its_own_ordinary_wait(monkeypatch):
    # why (review, two lenses): Connect leaving after longer than `wait` must not leave the program after it refused
    # at once — it gets the ordinary wait from Connect's end
    monkeypatch.setattr(locks, "POLL", 0.02)
    monkeypatch.setattr(profile_reset, "CONNECT_WAIT", 30.0, raising=False)
    began = time.monotonic()
    gone = {}

    def others():
        if time.monotonic() - began < 0.5:
            return [{"kind": "connect", "pid": 1}, {"kind": "mcp", "pid": 3}]
        gone.setdefault("at", time.monotonic())
        return [{"kind": "mcp", "pid": 3}]
    monkeypatch.setattr(locks, "running_others", others)
    left = profile_reset._wait_others(0.3, None, None)
    assert [o["kind"] for o in left] == ["mcp"]
    assert time.monotonic() - gone["at"] >= 0.25, "the 0.3 s wait counted from Connect's end"
