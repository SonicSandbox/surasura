"""The window's link to Connect (P4.1 row 4.1.6, `app/connect/window_link.py`): after the window's change — a move into
the top 20, an ask for mining — one look, and one kick for what Connect hasn't read (the Tk row's P3.1 rule, moved
here; `status_row._maybe_kick` calls it).

What a wrong answer would cost: no kick, and an episode placed in the top 20 or a *Mine now* gets no cards until the
next start; a kick at every change starts a process each time; a kick while Connect is off or the automation is off
starts unattended Anki work the user turned off (D29); a refused kick used up leaves the change unread. Real
subtitles in a real store and a real ledger under the test's root; the kick itself is stood in for (no process).
"""
import subprocess
import sys

import pytest

from app.connect import inbox, library, window_link
from app.connect.ledger import Ledger
from tests import cli_helpers as h
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)

ON = {"connect_enabled": True}


class Kicks:
    def __init__(self):
        self.calls, self.kw, self.refuse = [], [], False

    def __call__(self, settings, **kw):
        self.calls.append(dict(settings))
        self.kw.append(kw)
        return None if self.refuse else object()      # a started kick is its process


def _library():
    """The suite's real files, a top 2, Connect's first look made (its placement reader and asks watermark)."""
    c.library()
    with c.store() as s:
        s.bookkeeping({"mine_line": 2}, copy_carries=True)
    with c.store() as s, Ledger() as ledger:
        inbox.consume(s, "ja", ledger)


def _link(kicks, settings=ON, running=False, **kw):
    return window_link.Link("ja", lambda: dict(settings), kick=kicks, running=lambda: running, **kw)


def _move_to_top():
    with c.store() as s:
        ids = s.ids("now")
        library.place(s, ids[-1], "now", before_id=ids[0], source="user")


def test_a_move_into_the_top_20_kicks_once_and_the_same_event_again_none():
    _library()
    kicks = Kicks()
    link = _link(kicks)
    assert link.after_change() == window_link.NOTHING and kicks.calls == []
    _move_to_top()
    assert link.after_change() == window_link.KICKED
    assert link.after_change() == window_link.NOTHING, "the same event: no second process"
    assert len(kicks.calls) == 1
    _move_to_top()
    assert link.after_change() == window_link.KICKED, "a newer event: one more"
    assert len(kicks.calls) == 2


def test_connect_running_is_never_kicked():
    """Running, Connect reads the log and the asks again before it exits."""
    _library()
    kicks = Kicks()
    _move_to_top()
    assert _link(kicks, running=True).after_change() == window_link.RUNNING
    assert _link(kicks).after_change(running=True) == window_link.RUNNING      # the Tk row's stamp says so
    assert kicks.calls == []


def test_a_running_connect_is_woken_once_per_new_ask_never_started():
    """Laptop round 7 #42: a *Mine now* while Connect waits at the cap must end its 2-minute pause — one wake per
    newest ask or event, no process started; nothing new, no wake."""
    _library()
    kicks, wakes = Kicks(), []
    link = window_link.Link("ja", lambda: dict(ON), kick=kicks, running=lambda: True, wake=lambda: wakes.append(1))
    assert link.after_change() == window_link.RUNNING and wakes == [], "nothing unread: no wake"
    with c.store() as s:
        s.ask_mining([s.ids("now")[-1]])                # *Mine now*
    assert link.after_change() == window_link.RUNNING
    assert link.after_change() == window_link.RUNNING
    assert wakes == [1], "one wake for that ask"
    _move_to_top()
    assert link.after_change() == window_link.RUNNING and wakes == [1, 1], "a newer event: one more"
    assert kicks.calls == [], "running: never a second process"


def test_a_wake_no_one_read_never_stops_the_next_kick():
    """Review r2 #6: woken while it was exiting, Connect never read the ask; once it isn't running, the same ask
    still starts it."""
    _library()
    kicks, wakes, running = Kicks(), [], [True]
    link = window_link.Link("ja", lambda: dict(ON), kick=kicks, running=lambda: running[0],
                            wake=lambda: wakes.append(1))
    with c.store() as s:
        s.ask_mining([s.ids("now")[-1]])
    assert link.after_change() == window_link.RUNNING and wakes == [1]
    running[0] = False
    assert link.after_change() == window_link.KICKED and len(kicks.calls) == 1


def test_an_ask_kicks_once_against_the_real_store():
    _library()
    kicks = Kicks()
    link = _link(kicks)
    with c.store() as s:
        below = s.ids("now")[-1]
        s.ask_mining([below])                          # *Mine this*
    newest = window_link.unread("ja")
    assert newest is not None and newest[0] is None and newest[1], "an ask, no placement"
    assert link.after_change() == window_link.KICKED
    assert link.after_change() == window_link.NOTHING
    with c.store() as s, Ledger() as ledger:
        assert inbox.consume(s, "ja", ledger)["asked"] == [below]
    assert window_link.unread("ja") is None, "taken by the inbox: nothing unread"
    assert len(kicks.calls) == 1


def test_off_or_automation_off_kicks_nothing():
    _library()
    kicks = Kicks()
    _move_to_top()
    with c.store() as s:
        s.ask_mining([s.ids("now")[-1]])
    assert _link(kicks, settings={"connect_enabled": False}).after_change() == window_link.OFF
    assert _link(kicks, settings={"connect_enabled": True, "logic": {"automation": False}}).after_change() \
        == window_link.OFF, "D29: the automation off starts nothing"
    assert kicks.calls == []


def test_a_refused_kick_is_tried_again_at_the_next_change():
    """A kick refused (an update staged, Connect starting) uses nothing up."""
    _library()
    kicks = Kicks()
    link = _link(kicks)
    _move_to_top()
    kicks.refuse = True
    assert link.after_change() == window_link.REFUSED
    kicks.refuse = False
    assert link.after_change() == window_link.KICKED
    assert link.after_change() == window_link.NOTHING
    assert len(kicks.calls) == 2


def _linked_video():
    """Mattias's case (3.0.0, Michi-VF): an episode Connect waits on as *No video*, its video picked by hand — the
    store's pairing written on the existing item (`link.link`, the writer's `link_video`): no placement, no ask."""
    from app.connect import link
    _library()
    with c.store() as s:
        item = s.ids("now")[0]
        assert link.link(s, item, c.video("[NanakoRaws] Re Zero kara Hajimeru Isekai Seikatsu S4 - 12.mkv"))
    assert window_link.unread("ja") is None, "a link is nothing the placement rule sees"


def test_a_linked_video_wakes_a_running_connect_for_videos_at_every_link():
    # why: Mattias picked four episodes' videos while Connect ran for others (at the cap); nothing unread, so the
    # rule woke nothing — and even a plain wake leaves a job parked on *No video* until the next start. A link must
    # wake it with the videos mark (`runner._woken` lets those jobs go again), each time: four links, four presses
    _linked_video()
    kicks, wakes = Kicks(), []
    link = window_link.Link("ja", lambda: dict(ON), kick=kicks, running=lambda: True,
                            wake=lambda videos=False: wakes.append(videos))
    assert link.after_change() == window_link.RUNNING and wakes == [], "any other change: the rule as before"
    assert link.after_change(op=window_link.LINKED) == window_link.RUNNING and wakes == [True]
    assert link.after_change(op=window_link.LINKED) == window_link.RUNNING and wakes == [True, True]
    assert kicks.calls == [], "running: never a second process"


def test_a_linked_video_starts_connect_for_videos_when_it_isnt_running():
    # why: with Connect not running the link must start it (its first look tries the episode), never wait for
    # something else to; a refused start (an update staged) says so and the next link tries again
    _linked_video()
    kicks = Kicks()
    link = _link(kicks)
    assert link.after_change() == window_link.NOTHING and kicks.calls == []
    assert link.after_change(op=window_link.LINKED) == window_link.KICKED
    assert kicks.kw == [{"videos": True}]
    kicks.refuse = True
    assert link.after_change(op=window_link.LINKED) == window_link.REFUSED
    kicks.refuse = False
    assert link.after_change(op=window_link.LINKED) == window_link.KICKED and len(kicks.calls) == 3


def test_a_linked_video_with_connect_or_the_automation_off_starts_nothing():
    _linked_video()
    kicks, wakes = Kicks(), []
    for settings in ({"connect_enabled": False}, {"connect_enabled": True, "logic": {"automation": False}}):
        for running in (True, False):
            link = window_link.Link("ja", lambda s=settings: dict(s), kick=kicks, running=lambda r=running: r,
                                    wake=lambda videos=False: wakes.append(videos))
            assert link.after_change(op=window_link.LINKED) == window_link.OFF
    assert kicks.calls == [] and wakes == []


def test_no_library_or_no_reader_is_nothing_unread_and_an_ask_with_no_ledger_is():
    assert window_link.unread("ja") is None, "no store at all"
    c.library()
    assert window_link.unread("ja") is None, "Connect never switched on for this library"
    with c.store() as s:
        s.ask_mining([s.ids("now")[-1]])
    # F-2 (moved from "no ledger yet: its first look sets the watermark past every ask"): no ledger is no watermark,
    # so the ask is unread and the window's change kicks for it
    assert window_link.unread("ja")[1] is not None


def test_the_language_is_read_when_the_change_is_looked_at():
    """The Tk row's rule (adversary P3.1 #6): each language numbers its own log — Japanese's event 7 and Chinese's
    event 7 are two placements."""
    kicks = Kicks()
    language = ["ja"]
    link = window_link.Link(lambda: language[0], lambda: dict(ON), kick=kicks, unread=lambda lang: 7,
                            running=lambda: False)
    assert link.after_change() == window_link.KICKED
    language[0] = "zh"
    assert link.after_change() == window_link.KICKED
    assert link.after_change() == window_link.NOTHING
    assert len(kicks.calls) == 2


def test_the_link_imports_neither_tk_nor_qt():
    """Qt- and Tk-free (the Qt window and the Tk row both hold one; `app/connect/` stays light)."""
    code = ("import sys; import app.connect.window_link; "
            "bad = [m for m in ('tkinter', 'PyQt6', 'pandas') if m in sys.modules]; "
            "print(bad); sys.exit(1 if bad else 0)")
    proc = subprocess.run([sys.executable, "-c", code], cwd=h.PROJECT_ROOT, env=h.child_env(), capture_output=True,
                          text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_the_windows_own_link_wakes_through_connects_wake_mark(monkeypatch):
    """The window builds its Link with no `wake` of its own (`shell.connect_after_commit`): the wake must be
    `kick.wake`, the mark a running Connect's pause looks at (mutant LF-b3 M5)."""
    from app.connect import kick
    _library()
    woke = []
    monkeypatch.setattr(kick, "wake", lambda: woke.append(1))
    link = window_link.Link("ja", lambda: dict(ON), kick=Kicks(), running=lambda: True)
    with c.store() as s:
        s.ask_mining([s.ids("now")[-1]])
    assert link.after_change() == window_link.RUNNING and woke == [1]


def test_the_windows_own_link_wakes_for_videos_through_the_real_wake_mark(monkeypatch):
    """A link's wake is `kick.wake(videos=True)` itself: the mark a running Connect reads as videos (`Steps.kicked`)."""
    from app.connect import kick, runner
    _linked_video()
    steps = runner.Steps({})                        # the running Connect's own look at its mark
    link = window_link.Link("ja", lambda: dict(ON), kick=Kicks(), running=lambda: True)
    assert link.after_change(op=window_link.LINKED) == window_link.RUNNING
    assert steps.kicked() == kick.VIDEOS


def test_a_link_while_connect_settles_and_exits_starts_the_next_connect(monkeypatch):
    # why (Michi-VF review r2): between Connect's last look at its wake mark and its lock's release it sends a pending
    # Anki sync (seconds); a link then wakes a Connect that is going, and puts nothing in the inbox. The run hands on
    # the last mark it read, and the verb starts the next Connect when the mark moved since; unmoved, none
    from app.cli import connect_verbs
    from app.connect import kick, runner
    started = []
    monkeypatch.setattr(connect_verbs, "_pending", lambda lang: False)
    monkeypatch.setattr(connect_verbs, "_kick", lambda loaded: started.append(loaded))

    def run_then_link(loaded, languages, looks=None):
        seen = kick.wake_stamp()
        kick.wake(videos=True)                          # the link, as the run settles
        return {"languages": {}, "wake_seen": seen}
    monkeypatch.setattr(runner, "run", run_then_link)
    connect_verbs._loop(ON, ["ja"])
    assert started == [ON]
    monkeypatch.setattr(runner, "run", lambda loaded, languages, looks=None: {"wake_seen": kick.wake_stamp()})
    connect_verbs._loop(ON, ["ja"])
    assert started == [ON], "nothing written since its last look: no second start"


def test_the_run_hands_on_the_last_wake_mark_it_read(tmp_path):
    from app.connect import kick, runner
    from tests.connect.fake_steps import FakeSteps
    steps = FakeSteps(str(tmp_path), {})
    steps._woken = "1-2-3"                              # the real steps' mark, as `Steps.kicked` keeps it
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        summary = runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
        assert summary["wake_seen"] == "1-2-3"
        bare = runner.run({}, ["ja"], steps=FakeSteps(str(tmp_path), {}), ledger=ledger, sleep=lambda s: None, looks=1)
    assert "wake_seen" not in bare, "a stand-in with no mark: nothing handed on"
    assert kick.wake_stamp() is None, "nothing kicked here"


@pytest.mark.parametrize("op", window_link.PAIRED)
def test_an_audiobook_joined_to_its_book_by_hand_starts_or_wakes_connect_never_for_videos(op):
    """NEEDS-LATE: *Yes, the same book* / *Find its book…* put nothing in the inbox, yet Connect asks about that book's
    earlier cards at its next look."""
    from app.services import moves
    writer = object.__new__(moves.Writer)
    writer._put = lambda command: command["op"]
    assert (writer.answer_audiobook(1, True), writer.pick_audiobook(1, "x.epub")) == window_link.PAIRED
    _library()
    kicks, wakes = Kicks(), []
    assert _link(kicks).after_change(op=op) == window_link.KICKED and kicks.kw == [{"videos": False}]
    link = _link(kicks, running=True, wake=lambda **kw: wakes.append(kw))
    assert link.after_change(op=op) == window_link.RUNNING and wakes == [{"videos": False}]
    assert _link(kicks, settings={}).after_change(op=op) == window_link.OFF and len(kicks.calls) == 1
