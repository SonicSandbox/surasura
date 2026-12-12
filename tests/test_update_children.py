"""K75 (S1.1): an update waits for everything of Surasura's that holds this install's programs.

updater.exe waits only on the dashboard's own PID, so a パターン build, a Content Manager, an importer's child or a
command line hato started would hold Surasura.exe while it is swapped — the swap fails, rolls back, and that version
becomes manual-only. Since 2.5 "Update now" holds every new child, downloads meanwhile, names what still runs in a
non-modal window with *Stop it* / *Stop all and update now* / *Cancel*, and hands over only when nothing is left.

Real child processes (Python sleeping, standing in for this install's exe) and the real Windows process listing; the
real dashboard, its waiting window and its buttons. The download and the helper's launch are stubbed — what they do is
K99's (tests/test_updater_file_list.py)."""
import os
import subprocess
import sys
import time

import pytest

from app import updater
from tests import tk_on_github

backfill = pytest.importorskip("modules.junban.backfill")


_REAL_POPEN = subprocess.Popen


def _sleeper(seconds=30):
    return _REAL_POPEN([sys.executable, "-c", f"import time; time.sleep({seconds})"])


@pytest.fixture
def procs():
    started = []
    yield started
    for p in started:
        try:
            p.kill()
            p.wait(timeout=5)
        except Exception:
            pass


_CONNECT_HELD = []          # the `connect` lock, held by a test standing in for a running Connect


@pytest.fixture(autouse=True)
def _free_hold():
    yield
    while _CONNECT_HELD:
        _CONNECT_HELD.pop().release()
    with updater._DEFERRED_LOCK:
        updater._DEFERRED.clear()
    updater._HOLD.clear()


def _widgets(widget, kind):
    out = []
    for child in widget.winfo_children():
        if isinstance(child, kind):
            out.append(child)
        out.extend(_widgets(child, kind))
    return out


# --- running_children(): what holds this install's programs ----------------------------------------------------------

def test_running_children_names_the_dashboards_child_and_the_pattern_build(procs, monkeypatch):
    generate, build = _sleeper(), _sleeper()
    procs += [generate, build]
    generate.surasura_desc = "Generate"
    monkeypatch.setattr(backfill, "_PROCESS", build)
    children = updater.running_children([generate], images=[])
    assert {c["name"] for c in children} == {"Generate", "Building パターン data"}
    for c in children:
        c["stop"]()
    assert generate.wait(timeout=10) is not None and build.wait(timeout=10) is not None
    assert updater.running_children([generate], images=[]) == []


@pytest.mark.skipif(sys.platform != "win32", reason="the in-place updater (and its process listing) is Windows'")
def test_a_process_running_this_installs_program_is_found_through_the_real_listing(procs):
    """sys.executable stands in for this install's Surasura.exe: a child of nobody we track (a grandchild, a command
    line hato started) is found by its program alone."""
    stray = _sleeper()
    procs.append(stray)
    children = updater.running_children([], images=[sys.executable])
    mine = [c for c in children if c["pid"] == stray.pid]
    assert mine and mine[0]["name"] == "Another Surasura window"
    assert os.getpid() not in {c["pid"] for c in children}
    mine[0]["stop"]()                                    # stop_pid: a process we hold no Popen for
    assert stray.wait(timeout=10) is not None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' process listing")
def test_a_command_line_is_named_as_one(procs, tmp_path):
    """surasura-cli.exe gets its own name (hato's command line), found by its image like the app's."""
    cli = tmp_path / "surasura-cli.exe"
    import shutil
    shutil.copy(sys.executable, cli)
    p = subprocess.Popen([str(cli), "-c", "import time; time.sleep(30)"])
    procs.append(p)
    children = updater.running_children([], images=[str(cli)])
    assert [c["name"] for c in children if c["pid"] == p.pid] == ["Surasura's command line"]


# --- the wait ---------------------------------------------------------------------------------------------------------


def test_a_build_asked_for_by_its_window_during_the_wait_does_not_start(procs, monkeypatch):
    updater.hold_children()
    assert backfill.start_rebuild("ja") is None
    assert backfill.building() is False


# --- the auto-Generate guard and Junban's automatic steps -------------------------------------------------------------


# --- a download cancelled mid-way, and this window's own Anki writers (the adversary's findings 3 and 5) ---------------


# --- *Stop it* closes a window as its user would (the adversary's finding 7) -----------------------------------------

_TK_CHILD = """
import pathlib, sys, tkinter as tk
sys.path.insert(0, sys.argv[3])
from tests.quiet_windows import quiet_windows
quiet_windows()                 # on its parent's desktop: the updater's window scan sees only that one
out = pathlib.Path(sys.argv[1])
root = tk.Tk()
root.title("コンテンツマネージャー")
def close():
    out.write_text("closed by its own handler", encoding="utf-8")
    root.destroy()
root.protocol("WM_DELETE_WINDOW", close if sys.argv[2] == "closes" else (lambda: None))
root.after(200, lambda: pathlib.Path(sys.argv[1] + ".ready").write_text("1"))
root.mainloop()
"""


def _tk_child(tmp_path, behaviour):
    out = tmp_path / f"{behaviour}.txt"
    p = _REAL_POPEN([sys.executable, "-c", _TK_CHILD, str(out), behaviour,
                     os.path.dirname(os.path.dirname(os.path.abspath(__file__)))])
    end = time.monotonic() + 15
    while not os.path.exists(str(out) + ".ready") and time.monotonic() < end:
        time.sleep(0.05)
    time.sleep(0.2)
    return p, out


@pytest.mark.skipif(sys.platform != "win32", reason="WM_CLOSE is Windows'")
@pytest.mark.skipif(tk_on_github.skipping(), reason=tk_on_github.REASON)     # Tk in a child: no scan sees it
def test_stop_it_closes_a_window_through_its_own_close(procs, tmp_path):
    """A Content Manager mid-Graduate must finish its move and save: *Stop it* asks its window to close, so its own
    WM_DELETE_WINDOW handler runs — never a TerminateProcess under it."""
    p, out = _tk_child(tmp_path, "closes")
    procs.append(p)
    p.surasura_desc = "Content Manager"
    [child] = updater.running_children([p], images=[])
    child["stop"]()
    assert p.wait(timeout=15) == 0                                    # its own exit, not TerminateProcess's 1
    assert out.read_text(encoding="utf-8") == "closed by its own handler"


@pytest.mark.skipif(sys.platform != "win32", reason="WM_CLOSE is Windows'")
@pytest.mark.skipif(tk_on_github.skipping(), reason=tk_on_github.REASON)
def test_a_window_that_will_not_close_is_ended_after_the_grace(procs, tmp_path, monkeypatch):
    monkeypatch.setattr(updater, "STOP_GRACE", 1.5)
    p, out = _tk_child(tmp_path, "stays")
    procs.append(p)
    updater.stop_pid(p.pid)
    time.sleep(0.5)
    assert p.poll() is None                                           # its grace: not ended at once
    assert p.wait(timeout=15) == 1
    assert not out.exists()


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' process handles")
def test_a_program_without_a_window_is_ended_at_once(procs):
    p = _sleeper(60)
    procs.append(p)
    start = time.monotonic()
    updater.stop_pid(p.pid)
    assert p.wait(timeout=10) == 1 and time.monotonic() - start < 5


# --- Connect waits, never ended (P3.1 row 3.1.8 (b), K99) -------------------------------------------------------------
# A running Connect (`surasura-cli connect`, detached, no window) stops by itself after its batch of cards once the
# update is staged. Ended mid-batch it would orphan Anki Miner and leave a batch in doubt — so its row is named, has no
# *Stop it*, and *Stop all* waits for it. Its process is found by its lock's holder record, as the real `connect` writes
# it (a copy of Python under the CLI's name stands in for surasura-cli.exe).

def _connect_holder(pid, held=True):
    """The `connect` lock's holder record naming `pid`, as `locks.take("connect", "Connect")` writes it — and the lock
    held (by this test: a running Connect holds it), or with `held=False` a record a finished Connect left behind."""
    import json
    from app import locks
    if held and not _CONNECT_HELD:
        _CONNECT_HELD.append(locks.take("connect", "Connect", owner=object()))
    record = locks._paths("connect")[1]
    os.makedirs(os.path.dirname(record), exist_ok=True)
    with open(record, "w", encoding="utf-8") as f:
        json.dump({"program": "surasura-cli.exe", "pid": pid, "started": "2026-10-11T19:00:00", "verb": "Connect"}, f)


def _connect_process(tmp_path, procs):
    """surasura-cli.exe running until the test writes `go` (Connect finishing its batch) -> (process, its exe, go)."""
    import shutil
    install = tmp_path / "スラスラ 本番"
    install.mkdir(exist_ok=True)
    cli = install / "surasura-cli.exe"
    shutil.copy(sys.executable, cli)
    go = tmp_path / "go"
    p = subprocess.Popen([str(cli), "-c", "import os, time; "
                          f"[time.sleep(0.05) for _ in iter(lambda: os.path.exists({str(go)!r}), True)]"])
    procs.append(p)
    _connect_holder(p.pid)
    return p, cli, go


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' process listing")
def test_connect_is_named_by_its_lock_and_has_no_stop(procs, tmp_path):
    p, cli, _go = _connect_process(tmp_path, procs)
    other = subprocess.Popen([str(cli), "-c", "import time; time.sleep(30)"])     # hato's command line, say
    procs.append(other)
    children = {c["pid"]: c for c in updater.running_children([], images=[str(cli)])}
    assert children[p.pid]["name"] == "Cards made for you — stops after this batch of cards"
    assert children[p.pid]["stop"] is None, "Connect's row has no stop"
    assert children[other.pid]["name"] == "Surasura's command line" and children[other.pid]["stop"] is not None


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' process listing")
def test_the_replan_previews_helper_is_waited_for_and_has_no_stop(procs, tmp_path, monkeypatch):
    """Mado's W3.5 ask (S3.1 F10): the re-plan preview's helper (`replan_preview.open_host`'s process, frozen
    `Surasura.exe replan_helper`) was listed as *Another Surasura window* with a *Stop it* that ends it — mid-way
    through an Anki re-order, maybe. The window stops its host before the wait list is read and the helper ends after
    the job in hand, so its row is wait-only, as Connect's. Another program from the same exe keeps its row and stop;
    a helper that has ended is no row."""
    import shutil
    from app import replan_preview
    install = tmp_path / "スラスラ 本番"
    install.mkdir()
    exe = install / "Surasura.exe"
    shutil.copy(sys.executable, exe)
    helper = subprocess.Popen([str(exe), "-c", "import time; time.sleep(30)"])     # Surasura.exe replan_helper, say
    other = subprocess.Popen([str(exe), "-c", "import time; time.sleep(30)"])      # another Surasura window
    procs.extend([helper, other])
    monkeypatch.setattr(replan_preview, "_HELPERS", [helper])
    children = {c["pid"]: c for c in updater.running_children([], images=[str(exe)])}
    assert children[helper.pid] == {"pid": helper.pid, "name": updater.REPLAN_ROW, "stop": None}
    assert children[other.pid]["name"] == "Another Surasura window" and children[other.pid]["stop"] is not None
    helper.kill()
    helper.wait(timeout=10)
    assert helper.pid not in {c["pid"] for c in updater.running_children([], images=[str(exe)])}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' process handles")
def test_stop_pid_never_ends_connect(procs):
    connect = _sleeper(60)
    procs.append(connect)
    _connect_holder(connect.pid)
    updater.stop_pid(connect.pid, connect=updater.connect_pid())     # as the listing passes it
    time.sleep(1.0)
    assert connect.poll() is None, "Connect is never ended: it stops after its batch by itself"
    other = _sleeper(60)
    procs.append(other)
    updater.stop_pid(other.pid)
    assert other.wait(timeout=10) == 1, "another program without a window is still ended at once"


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' process listing and handles")
def test_a_stale_connect_record_names_an_ordinary_program_and_stop_reads_nothing_again(procs, tmp_path, monkeypatch):
    """Adversary #4: a record a finished Connect left (its lock free) may name a process id Windows has given another
    program since — that program is listed as itself, with its *Stop it*, and stopped like any other. With Connect
    running, the listing's worker reads its id once and hands it to each stop: a click reads nothing again."""
    import shutil
    from app import locks
    install = tmp_path / "スラスラ 本番"
    install.mkdir()
    cli = install / "surasura-cli.exe"
    shutil.copy(sys.executable, cli)
    reused = subprocess.Popen([str(cli), "-c", "import time; time.sleep(60)"])      # hato's command line, say
    procs.append(reused)
    _connect_holder(reused.pid, held=False)                                         # the stale record names it
    assert updater.connect_pid() is None, "the lock is free: the record names nobody"
    [row] = [c for c in updater.running_children([], images=[str(cli)]) if c["pid"] == reused.pid]
    assert row["name"] == "Surasura's command line" and row["stop"] is not None
    row["stop"]()
    assert reused.wait(timeout=10) == 1, "an ordinary program without a window: ended at once"

    p, cli, _go = _connect_process(tmp_path, procs)                                 # Connect running, its lock held
    other = subprocess.Popen([str(cli), "-c", "import time; time.sleep(60)"])
    procs.append(other)
    children = {c["pid"]: c for c in updater.running_children([], images=[str(cli)])}
    assert children[p.pid]["stop"] is None
    looks = []
    monkeypatch.setattr(locks, "read_holder", lambda name: looks.append(name))
    monkeypatch.setattr(locks, "in_use", lambda name, **k: looks.append(name))
    children[other.pid]["stop"]()
    assert other.wait(timeout=10) == 1 and looks == [], "the stop used the listing's id: nothing read on the click"
    assert p.poll() is None
