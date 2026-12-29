"""Train 189, one moment two changes share: a first read paused and resumed (NEEDS-TRUE: *Getting your library ready*
stands, then asks for its step again) while the window follows a list it didn't make (FIRST-DOOR). The real window, the
real scheduler, the real run stamp; the jobs stand in.

What a wrong answer would cost a learner: a screen that never gives way to their list, *up to date* over a list that was
never made, or everything read (or made) twice, minutes each time.
"""
import os
import threading

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from app import path_utils
from app.qt import shell, strings
from app.services import gentle as G
from app.services import jobs as J
from app.services import library_reader
from app.services import phase as P
from tests.qt.conftest import wait_until
from tests.qt.test_first_start_window import World, _looks, _slab_on, fast  # noqa: F401  (`fast`: a fixture)


def _made(text):
    """A Generate's last two writes: the journey, then the run stamp."""
    for name, words in ((shell.JOURNEY_FILE, "<html></html>"), (library_reader.RUN_STAMP, text)):
        path = os.path.join(path_utils.get_user_file("results"), name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(words)


class _Moment:
    """The window at the list's step of a first read, its Generate running."""

    def __init__(self, qapp, tmp_path):
        self.w = World(qapp, "ja", tmp_path)
        self.win, self.services = self.w.win, self.w.services
        self.followed, self.asked, self.runs = [], [], []
        self.services.lists_heard.append(lambda: self.followed.append(library_reader.list_key()))
        self.services.replan = type("Replan", (), {"list_wanted": lambda _s: self._again(),
                                                   "__getattr__": lambda _s, name: lambda *a, **k: None})()
        self.w.boot()
        indexer, _ = self.w.submit("indexer")
        self.generate()
        indexer.finish(ok=True)
        assert wait_until(lambda: self.runs[0].state == J.RUNNING and self.slab.words.text() == strings.READY_LIST, 10)

    @property
    def slab(self):
        return self.win.ready_screen

    def _again(self):
        self.asked.append("list")
        self.generate()

    def generate(self):
        """The window's own run, as its controller has it: *running* once its job starts."""
        def start(_job):
            self.services.controller.push(state="running")
        self.runs.append(self.w.registry.submit("generate", "Generate", start=start, automatic=True,
                                                cancel=lambda _job: None))

    def end(self, outcome):
        """The run's end as the controller tells it: its listeners first, then its state, then its job."""
        self.services._generate_ended(None, outcome)
        self.services.controller.push(state="current" if outcome == "current" else "stale")
        self.runs[-1].finish(ok=True, cancelled=outcome != "current")

    def look(self):
        """The library reader's look at the stamp, on a thread of its own."""
        t = threading.Thread(target=self.services._list_made, args=(library_reader.list_key(),))
        t.start()
        t.join(10)

    def pause(self):
        self.win.set_paused({P.SURASURA})
        assert self.slab.words.text() == strings.READY_PAUSED.format(what=strings.READY_LIST)

    def resume(self):
        QTest.mouseClick(self.slab.resume_button, Qt.MouseButton.LeftButton)

    def close(self):
        self.services.replan = None
        self.w.close()


@pytest.fixture
def moment(qapp, tmp_path, fast):  # noqa: F811
    m = _Moment(qapp, tmp_path)
    yield m
    m.close()


def test_a_list_step_paused_and_resumed_ends_with_the_one_list_followed_once(moment):
    m = moment
    m.pause()
    m.end("dropped")
    _looks(m.w)
    assert _slab_on(m.win) and G.rereading() == G.LIST and not m.asked, "it stands for as long as the pause"
    m.resume()
    assert wait_until(lambda: len(m.runs) == 2 and m.runs[1].state == J.RUNNING, 10)
    _made("the window's own")
    m.look()                                             # (its stamp is seen before its end is told)
    assert m.followed == [], "left to its own end"
    m.end("current")
    assert wait_until(lambda: not _slab_on(m.win), 10) and G.rereading() is None
    m.look()
    _looks(m.w)
    assert m.followed == [] and m.asked == ["list"] and len(m.runs) == 2, "made once, never followed as another's"


@pytest.mark.parametrize("seen", ["while the stopped run ends", "while paused"])
def test_another_programs_list_that_lands_in_the_pause_is_followed_once_and_the_step_still_ends(moment, seen):
    m = moment
    m.pause()
    if seen == "while the stopped run ends":
        _made("Connect's")
        m.look()
        assert m.followed == [], "the stamp may be the run's own until it ends"
        m.end("dropped")
    else:
        m.end("dropped")
        _made("Connect's")
        m.look()
    connects = library_reader.list_key()
    assert m.followed == [connects]
    button = m.win.duties.journey_button
    assert wait_until(lambda: not button.isHidden(), 10), "its journey can be opened"
    _looks(m.w)
    assert _slab_on(m.win) and m.slab.words.text() == strings.READY_PAUSED.format(what=strings.READY_LIST), \
        "paused still, and it says so: the learner's own press goes on"
    m.resume()
    assert wait_until(lambda: len(m.runs) == 2 and m.runs[1].state == J.RUNNING, 10)
    m.end("current")                                     # (up to date already: it wrote nothing)
    assert wait_until(lambda: not _slab_on(m.win), 10) and G.rereading() is None
    m.look()
    _looks(m.w)
    assert m.followed == [connects] and m.asked == ["list"] and len(m.runs) == 2, "nothing twice"
