"""MOVE-STOPS (3.0.25; Sonic 2026-12-04: *Move my library* should stop card making too): the move — and its Undo, the
same `library_move._held` — stops a running Connect first, the way Start over does (START-OVER, 3.0.24), instead of
waiting 5 s and refusing *Connect is still running. Close it, then try again.* (a learner can't close Connect).

One mechanism, START-OVER's: Connect reads `profile_reset.stopping_connect` at its step boundaries and in its pauses;
it now says yes for *Move my library* too (the profile-move lock held by another program for the library move's
verb), naming which move waits, so the job cut under way waits in the move's own words. The mover waits with
START-OVER's `profile_reset._wait_others` (up to CONNECT_WAIT while Connect stops; other programs keep the move's 5 s
WAIT and are named), and a Connect that doesn't stop in time is refused in START-OVER's words, REFUSED_CONNECT.

What a wrong answer would cost a learner: a library Windows blocks that can't move while Connect waits beside the
gate (the refusal asks him to close what he can't see); the other way, a Connect that stops when no move runs — for
a profile-move lock taken for something else, or a holder record a killed mover left behind.

The Connect here is the real loop (`runner.run`) in a child process (START-OVER's), real ja / zh words, the real
window look and the real stop look; the library is test_library_move's real one (both languages, their stores).
Never a live Anki.
"""
import inspect
import os
import time

import pytest

from app import library_move, locks, path_utils, profile_reset
from app.connect import runner
from tests.test_library_move import _note, _real_library, _tree, installed, profile  # noqa: F401 (profile: autouse)
from tests.test_profile_reset import _child, _end
from tests.test_start_over_connect import EPISODE_WORDS, _answer, _connect, _kill, _queue

LIBRARY_MOVE = getattr(profile_reset, "LIBRARY_MOVE", "(no LIBRARY_MOVE before MOVE-STOPS)")               # red first
STOPPED = getattr(runner, "STOPPED_FOR_LIBRARY_MOVE", "(no STOPPED_FOR_LIBRARY_MOVE before MOVE-STOPS)")


@pytest.fixture(autouse=True)
def _no_mark_of_our_own():
    yield
    while locks._mark:
        locks.release_running()


def _move(new, **kw):
    """`library_move.move`; before MOVE-STOPS it takes no `on_wait` (the red is the refusal, not a TypeError)."""
    if "on_wait" not in inspect.signature(library_move.move).parameters:
        kw.pop("on_wait", None)
    return library_move.move(new, **kw)


def _new(tmp_path):
    return str(tmp_path / "profile" / "Surasura")


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_move_my_library_stops_a_connect_waiting_beside_the_window_and_then_moves(tmp_path, monkeypatch, lang):
    # why: the card's case end to end — Connect waits in its looks because a window is open (the start gate showing
    # *Move my library* is one); the move must not refuse after its 5 s wait: it stops Connect first and moves
    old = _real_library()
    installed(monkeypatch, old, tmp_path)
    before = _tree(old)
    locks.hold_running("window")                 # the window whose start gate offers *Move my library*
    connect = _connect(tmp_path, lang)
    new = _new(tmp_path)
    try:
        time.sleep(0.6)                          # three of its 0.2 s pause steps with the window open
        assert connect.poll() is None, "with the window open Connect waits on"
        told = []
        started = time.monotonic()
        result = _move(new, on_wait=told.append)
        took = time.monotonic() - started
        assert result["status"] == "done", result
        assert told and told[0][0]["kind"] == "connect" and told[0][0]["pid"] == connect.pid, "the wait was told"
        assert told[-1] == [], "and told when it was over"
        assert took < 20, "within seconds of the press, never Connect's 10-minute look"
        got = _answer(connect, within=30)
    finally:
        _kill(connect)
    assert path_utils.installed_library() == new and _tree(old) == before, "moved; the old folder as it was"
    assert got["summary"].get("stopped") == STOPPED, "stopped in the move's own words"
    assert [j["state"] for j in got["jobs"]] == ["waiting"], "its wait kept in its ledger, never dropped"


def test_a_connect_that_doesnt_stop_in_time_refuses_the_move_in_words_that_say_so_and_try_again_moves(
        tmp_path, monkeypatch):
    # why: a Connect deaf to the look (a long unwatched step) is waited for CONNECT_WAIT, not the 5 s, then refused in
    # START-OVER's words — never *close it* (he can't); nothing moved, and *Try again* moves once it has gone
    monkeypatch.setattr(profile_reset, "CONNECT_WAIT", 0.8, raising=False)
    old = _real_library()
    installed(monkeypatch, old, tmp_path)
    before, note = _tree(old), _note()
    new = _new(tmp_path)
    connect = _child(tmp_path, 'locks.hold_running("connect")', "connect")
    try:
        started = time.monotonic()
        result = library_move.move(new, wait=0.1)
        assert time.monotonic() - started >= 0.8, "Connect gets CONNECT_WAIT to stop, not the 0.1 s"
        assert result["status"] == "refused" and result["words"] == profile_reset.REFUSED_CONNECT, result
        assert _note() == note and not os.path.exists(new) and _tree(old) == before, "nothing moved"
    finally:
        _end(connect)
    assert library_move.move(new, wait=0.1)["status"] == "done", "Try again moves"


def test_cancel_while_card_making_stops_ends_the_wait_and_moves_nothing(tmp_path, monkeypatch):
    # why: the waiting screen keeps *Cancel*; pressed during the (now longer) wait it stops at once, in the move's own
    # *Stopped* words — never a refusal naming Connect
    monkeypatch.setattr(profile_reset, "CONNECT_WAIT", 30.0, raising=False)
    old = _real_library()
    installed(monkeypatch, old, tmp_path)
    note = _note()
    new = _new(tmp_path)
    connect = _child(tmp_path, 'locks.hold_running("connect")', "connect")
    try:
        pressed = time.monotonic() + 0.5
        result = library_move.move(new, cancel=lambda: time.monotonic() >= pressed, wait=0.1)
        assert time.monotonic() - pressed < 5, "the press ends the wait"
        assert result["status"] == "cancelled" and result["words"] == library_move.CANCELLED.format(old=old), result
        assert _note() == note and not os.path.exists(new)
    finally:
        _end(connect)


def test_another_program_beside_connect_is_still_named_after_connect_has_stopped(tmp_path, monkeypatch):
    # why: Connect stops by itself; a program the learner has to close (a window in another sign-in) is the one the
    # refusal names, with the move's own 5 s for it
    monkeypatch.setattr(profile_reset, "CONNECT_WAIT", 0.5, raising=False)
    old = _real_library()
    installed(monkeypatch, old, tmp_path)
    connect = _child(tmp_path, 'locks.hold_running("connect")', "connect")
    window = _child(tmp_path, 'locks.hold_running("window")', "window")
    try:
        result = library_move.move(_new(tmp_path), wait=0.1)
        assert result["status"] == "refused"
        assert result["words"] == library_move.REFUSED_RUNNING.format(who=library_move.WHO["window"])
    finally:
        _end(connect)
        _end(window)


def test_a_program_to_close_is_named_even_when_connects_mark_is_listed_first(tmp_path, monkeypatch):
    # why: the marks' order is their file names' (pids), not who started first — the refusal must still name the
    # program the learner can close, never Connect's *didn't stop in time*
    monkeypatch.setattr(profile_reset, "CONNECT_WAIT", 0.05, raising=False)
    old = _real_library()
    installed(monkeypatch, old, tmp_path)
    monkeypatch.setattr(locks, "running_others", lambda: [{"kind": "connect", "pid": 4242}, {"kind": "mcp", "pid": 4343}])
    result = library_move.move(_new(tmp_path), wait=0.05)
    assert result["status"] == "refused"
    assert result["words"] == library_move.REFUSED_RUNNING.format(who=library_move.WHO["mcp"])


def test_connect_is_asked_to_stop_while_a_library_move_waits_and_only_then(tmp_path):
    # why: the look Connect reads — yes, naming the library move, while *Move my library* (or its Undo) holds the
    # profile-move lock; no once it has let go, no for the lock taken for anything else, no for a holder record a
    # killed mover left behind (its lock free)
    look = profile_reset.stopping_connect
    assert not look(), "nothing waits"
    mover = _child(tmp_path, f"held = locks.take(locks.PROFILE_MOVE, {library_move.VERB!r})", "mover")
    try:
        assert look() == LIBRARY_MOVE
    finally:
        _end(mover)
    assert not look(), "the move over: Connect goes on"
    other = _child(tmp_path, 'held = locks.take(locks.PROFILE_MOVE, "Something else")', "other")
    try:
        assert not look(), "the lock for no move Connect knows"
    finally:
        _end(other)
    killed = _child(tmp_path, f"held = locks.take(locks.PROFILE_MOVE, {library_move.VERB!r})", "killed")
    killed.kill()
    killed.wait(timeout=30)
    assert (locks.read_holder(locks.PROFILE_MOVE) or {}).get("verb") == library_move.VERB, "its record left behind"
    assert not look(), "a record with no holder"


def test_a_library_move_is_named_even_with_a_start_over_request_kept_for_the_next_start(tmp_path):
    # why: *Not now* keeps a Start over's request `asked`; a *Move my library* pressed meanwhile is the move waiting,
    # and Connect's job must say so — never "Stopped for Start over"
    profile_reset.request(profile_reset.START_OVER)
    mover = _child(tmp_path, f"held = locks.take(locks.PROFILE_MOVE, {library_move.VERB!r})", "mover")
    try:
        assert profile_reset.stopping_connect() == LIBRARY_MOVE
    finally:
        _end(mover)
        profile_reset.cancel_request()


def test_a_start_over_still_names_itself(tmp_path):
    # why: the two moves' words differ; the journal there (a Start over's mover) says Start over, as before
    profile_reset.request(profile_reset.START_OVER)
    mover = _child(tmp_path, 'held = locks.take(locks.PROFILE_MOVE, "Setting your old Surasura aside")', "mover")
    try:
        assert profile_reset.stopping_connect() == profile_reset.START_OVER
    finally:
        _end(mover)
        profile_reset.cancel_request()


# --- Connect's side, against FakeSteps (real words, ja and zh) ---------------------------------------------------- #

@pytest.fixture
def ledger(tmp_path):
    from app.connect.ledger import Ledger
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        yield led


def _fake(tmp_path, lang, items=(1,)):
    from tests.connect.fake_steps import FakeSteps

    class Steps(FakeSteps):
        asked = False               # the stop look's answer (the test asks mid-run)

        def start_over(self):
            return self.asked
    words = {str(i): EPISODE_WORDS[lang] for i in items}
    return Steps(str(tmp_path), {"line": {lang: list(items)}, "words": words})


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_library_move_asked_mid_batch_cuts_the_job_in_its_own_words_and_the_next_start_finishes_it(
        tmp_path, ledger, lang):
    # why: as for Start over — Connect ends within seconds even mid-episode, keeps every card it made, never reads the
    # cut as your Stop — but the job's line says a library move stopped it, not a Start over
    job_id = _queue(ledger, lang, 1)
    steps = _fake(tmp_path, lang)

    def ask(n, _job):
        if n == 1:
            steps.asked = LIBRARY_MOVE           # the press came after the batch's first card
    steps.plan["on_word"] = ask
    summary = runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=3)
    job = ledger.job_by_id(job_id)
    assert (job["state"], job["reason"], job["resume"]) == ("waiting", STOPPED, "mining")
    assert not ledger.is_stopped(job_id) and not ledger.held_by_stop(job), "no Stop of yours"
    assert steps.anki.words() == [EPISODE_WORDS[lang][0][0]], "the card made before the press is kept"
    assert summary.get("stopped") == STOPPED
    after = _fake(tmp_path, lang)                # the next start (on the moved library) finishes the episode
    runner.run({}, [lang], steps=after, ledger=ledger, sleep=lambda s: None, looks=1)
    assert ledger.job_by_id(job_id)["state"] == "done"
    assert [e[3] for e in after.log if e[0] == "mine"] == [[w for w, _r in EPISODE_WORDS[lang][1:]]]


def test_a_library_move_waiting_before_a_look_starts_no_job(tmp_path, ledger):
    job_id = _queue(ledger, "zh", 1)
    steps = _fake(tmp_path, "zh")
    steps.asked = LIBRARY_MOVE
    summary = runner.run({}, ["zh"], steps=steps, ledger=ledger, sleep=lambda s: None, looks=3)
    assert summary.get("stopped") == STOPPED and not [e for e in steps.log if e[0] == "mine"]
    assert ledger.job_by_id(job_id)["state"] == "queued", "untouched for the next start"


def test_a_run_stopped_for_a_library_move_starts_no_connect_again_and_waits_for_no_release_check(monkeypatch):
    # why: the mover waits on this process's exit, as for Start over: no Connect started again, no wait for Anki
    # Miner's release check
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
