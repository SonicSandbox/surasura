"""FREEZE-MEASURE (3.0.22): the window logs each time its thread is held 1 s or more, and why.

Nothing measured the window's own thread: a freeze on a laptop (11-30) left gentle's lines (its own thread) and no
word of how long the window was held or by what. Now, once the window's first frame is up, a watcher thread looks at
the window's thread while the bar's 500 ms poll (its beat) is overdue, and the beat that ends a hold of 1 s or more
leaves one line in the app's log (the one *Send report* carries): how long, the page, the jobs running, gentle's state
and where the window's thread was. A measurement only: nothing the window does changes. These tests hold the real
window's thread (a slot that sleeps) under its running timer."""
import os
import threading
import time
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QTimer  # noqa: E402

from app import path_utils  # noqa: E402
from app.services import gentle as gentle_module  # noqa: E402
from app.services import held as held_module  # noqa: E402
from tests.fixtures import window_seed  # noqa: E402
from tests.qt.conftest import wait_until  # noqa: E402
from tests.qt.test_drag import FakeWriter, _stones_sheet, open_window  # noqa: E402,F401  (the stones' sheet fixture)


def held_lines():
    """The log's held lines so far (the test's own local data folder)."""
    path = os.path.join(path_utils.get_local_data_path(), "logs", "app_debug_log.txt")
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [line for line in f if "window (held):" in line]


@pytest.fixture
def opened(qapp):
    made = []

    def make():
        seed = window_seed.build()
        win, services = open_window(qapp, seed, FakeWriter(seed.library, apply=False))
        made.append((win, services))
        return win, services
    yield make
    for win, services in made:
        win.close()
        services.shutdown(0.5)


def _hold_then_beats(win, hold):
    """Run `hold` on the window's thread (a slot, as a long one would), then wait for two more beats after it: a
    line it would leave is built by then (and written by the watcher's next look)."""
    ran = []
    QTimer.singleShot(0, lambda: (hold(), ran.append(win.held.beats)))
    assert wait_until(lambda: ran, 10)
    assert wait_until(lambda: win.held.beats >= ran[0] + 2, 5)
    win.held.flush()


def test_a_window_thread_held_1_5_s_leaves_one_line_naming_the_sleeps_place_the_page_jobs_and_machine(opened):
    win, services = opened()
    services.registry.record("generate", "Generating")        # a running job: named in the line by its kind
    machine = gentle_module.Gentle(services.registry, machine=lambda: (True, "on battery"),
                                   load=SimpleNamespace(sample=lambda: None))
    services.gentle = machine.attach(watch=False)              # (no watcher thread: the share set by hand)
    machine.busy_share = 0.72
    win.show_tab("finished")
    win.held.start()

    def hold_the_window():
        time.sleep(1.5)                                        # the window's thread held, in a slot

    _hold_then_beats(win, hold_the_window)
    lines = held_lines()
    assert len(lines) == 1, lines                              # one line per hold
    line = lines[0]
    where = f"test_held.py:{hold_the_window.__code__.co_firstlineno + 1} hold_the_window"
    assert where in line                                       # where the window's thread was: the sleep's place
    assert "page finished" in line
    assert "jobs generate" in line
    assert "on battery" in line and "CPU 72%" in line
    held_s = float(line.split("window (held): held ", 1)[1].split(" s", 1)[0])
    assert 1.0 <= held_s <= 2.5                                # the timer's lateness: 1.5 s less up to one beat


def test_a_half_second_hold_leaves_no_line(opened):
    win, _services = opened()
    win.held.start()

    def half_a_second():
        time.sleep(0.5)

    _hold_then_beats(win, half_a_second)
    assert held_lines() == []


def test_the_window_closes_cleanly_with_the_watcher_on_and_leaves_no_thread(opened):
    win, services = opened()
    win.held.start()
    assert wait_until(lambda: any(t.name == "held" for t in threading.enumerate()), 2)
    win.close()
    services.shutdown(0.5)
    assert not any(t.name == "held" and t.is_alive() for t in threading.enumerate())
    beats = win.held.beats
    _ = [win._poll_status() for _i in range(2)]                # a beat after the close is nothing
    assert win.held.beats == beats


def test_the_watcher_is_off_in_tests_until_asked(opened):
    """The harness's `SURASURA_NO_UI_TIMERS`: no watcher thread, and a beat counts nothing (a test's own long step on
    the window's thread writes no line)."""
    win, _services = opened()
    assert not any(t.name == "held" for t in threading.enumerate())
    assert win.held.beats == 0
    win._poll_status()
    assert win.held.beats == 0


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_at_most_three_lines_a_minute_and_the_next_says_how_many_were_not_logged():
    """A long busy spell can't fill the log: three lines a rolling minute, and the next line counts the rest."""
    clock, written = _Clock(), []
    held = held_module.Held(0.5, log=written.append, clock=clock, frames=lambda: {})
    held.on = True                                             # (no watcher thread: its looks played by hand)

    def hold(seconds, then=0.5):
        clock.now += seconds + 0.5                             # the beat came `seconds` late
        held.beat()
        clock.now += then
        held.beat()                                            # an on-time beat between holds
    for _ in range(5):
        hold(1.2)
    held.flush()
    assert len(written) == 3                                   # the cap: three a minute
    for _ in range(120):                                       # a minute of on-time beats: the window moves on
        clock.now += 0.5
        held.beat()
    hold(1.1)
    held.flush()
    assert len(written) == 4
    assert "2 holds before it not logged" in written[-1]
    assert "no look" in written[-1]                            # no watcher looked: it says so, never a guess


def test_a_look_during_the_hold_names_the_most_seen_place_and_the_jobs_of_the_first_look():
    clock, written = _Clock(), []

    def frame(name, line, back=None):
        return SimpleNamespace(f_code=SimpleNamespace(co_filename=os.path.join("x", "app", "qt", f"{name}.py"),
                                                      co_name=name), f_lineno=line, f_back=back)
    stacks = iter([frame("paint", 12, frame("shell", 40)), frame("decode", 7, frame("settings_live", 1030)),
                   frame("decode", 7, frame("settings_live", 1030))])
    jobs = iter([("replan",), ("generate",)])
    held = held_module.Held(0.5, log=written.append, clock=clock, ident=1,
                            frames=lambda: {1: next(stacks)}, jobs=lambda: next(jobs))
    held.on = True
    clock.now += 0.6
    held.look()                                                # not overdue enough: no look
    for _ in range(3):
        clock.now += 0.3
        held.look()
    clock.now += 0.4
    held.beat()                                                # 1.0 s late: a hold
    held.flush()
    assert len(written) == 1
    line = written[0]
    assert "where: decode.py:7 decode ← settings_live.py:1030 settings_live (2 of 3 looks, 2 places)" in line
    assert "jobs generate, replan" in line                     # the first look's and the end's, together
