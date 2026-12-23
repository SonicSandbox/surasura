"""A real window's close, from start to finish, with files left to read (`chores.hand_over`, the last step of
`Services.shutdown`): the window goes, then a run with no window reads them and leaves.

What a wrong answer would cost: a drop that came while the window closed read by nobody; a run that starts while the
window still holds its claim (it would leave at once, the files unread) or while an update goes in; a program left
running after the learner closed Surasura.

The window is `app_entry.py`'s own, in a process of its own; it closes when the test says so.
"""
import os
import subprocess
import sys
import textwrap
import time

import pytest

from app import indexer, instance_name, library_store, locks, path_utils, token_index
from app.connect import power
from app.services import chores
from tests import cli_helpers as h
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)

ENTRY = os.path.join(h.PROJECT_ROOT, "app_entry.py")
WINDOW = textwrap.dedent(f"""
    import os, runpy, sys
    from PyQt6.QtCore import QTimer
    from app.qt import hud
    ask, finish = sys.argv[1], hud.Probe._finish

    def when_asked(probe):
        if os.path.exists(ask):
            finish(probe)
        else:
            QTimer.singleShot(20, lambda: when_asked(probe))
    hud.Probe._finish = when_asked
    from app import indexer
    wake = indexer.wake

    def told(language, settings):
        proc = wake(language, settings)
        with open(ask + "." + language, "w") as f:
            f.write("nothing" if proc is None else "started")
        return proc
    indexer.wake = told
    from app.connect import power
    power.on_battery = lambda *a, **k: False
    sys.argv = [{ENTRY!r}]
    runpy.run_path({ENTRY!r}, run_name="__main__")
""")


@pytest.fixture
def window(monkeypatch):
    """`window()` opens the real one -> its process, once its lock is held; `window.close()` asks it to close."""
    monkeypatch.delenv("SURASURA_NO_AUTOINDEX", raising=False)
    monkeypatch.setenv("SURASURA_CLOSED_INDEX", "1")
    monkeypatch.setattr(power, "on_battery", lambda *a, **k: False)
    ask, probe, opened = os.path.join(h.root(), "close"), os.path.join(h.root(), "probe.json"), []

    def start():
        env = h.child_env(SURASURA_SHELL_PROBE=probe, SURASURA_SHELL_PROBE_IDLE="0.2", SURASURA_NO_UPDATE_CHECK="1",
                          SURASURA_NO_ANKI_SYNC="1", SURASURA_NO_UI_TIMERS=None, TELEMETRY_ENV="dev", TELEMETRY_URL="")
        proc = subprocess.Popen([sys.executable, "-c", WINDOW, ask], cwd=h.root(), env=env, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        opened.append(proc)
        assert _wait_for(instance_name.window_open), "the window never opened"
        return proc
    start.close = lambda: open(ask, "w").close()
    yield start
    for proc in opened:
        if proc.poll() is None:
            proc.kill()
            proc.wait(10)
    for lang in ("ja", "zh"):
        _wait_for(lambda: not locks.in_use(indexer.closed_lock(lang)))


def _wait_for(answer, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if answer():
            return True
        time.sleep(0.02)
    return False


def _read(lang, paths):
    store = token_index.open_store(lang)
    try:
        return {token_index._norm(p) for p in paths} <= {*store.counted_files(), *store.kept_files()}
    finally:
        store.close()


def _log():
    with open(os.path.join(h.root(), "local", "logs", "app_debug_log.txt"), encoding="utf-8") as f:
        return f.read()


def test_a_drop_while_the_window_is_open_and_its_reading_cut_by_the_close_are_read_after_it(window):
    c.library("zh")
    c.library("ja")                                     # (its settings last: the window opens on Japanese)
    for lang in ("ja", "zh"):
        indexer._index(lang)
    left = [c.drop(f"Example Show - {n:02d}.ja.srt", "ja", "HighPriority") for n in range(12)]
    data, user = c.dirs("ja")
    assert library_store.maintain("ja", data, user, from_folders=True) == library_store.EXIT_DONE
    turn = locks.take("indexer", "the test: the window's reading held at its start", owner="test")
    try:
        proc = window()
        path = c.drop("Example Show - 05.zh.srt", "zh")     # hato, for the other language: this window doesn't read it
        code, lines = h.run_cli("register", "--pairing", c.write_record(c.record(path, "video-05", "zh")), "--wait",
                                "20")
        assert code == 0 and h.answer(lines)["landed"] != "skipped", lines
        assert indexer.owed("zh")
        reading = os.path.join(h.root(), "local", "logs", chores.LOG_NAME)
        assert _wait_for(lambda: os.path.exists(reading)), "the window's own reading never began"
        assert not locks.in_use(indexer.closed_lock("zh")), "a windowless run beside an open window"
        window.close()
        assert proc.wait(60) == 0
        assert "Indexing handed over" not in _log()
    finally:
        turn.release()
    for lang, paths in (("ja", left), ("zh", [path])):
        assert _wait_for(lambda: not indexer.owed(lang), 120), f"{lang}: never read"
        assert _wait_for(lambda: not locks.in_use(indexer.closed_lock(lang))), f"{lang}: the run stayed"
        assert _read(lang, paths)


def test_a_close_while_an_update_goes_in_starts_nothing_and_the_drop_waits(window):
    c.library("ja")
    indexer._index("ja")
    proc = window()
    indexer.owe("ja")                                   # (closed at once: before its background work began)
    os.makedirs(os.path.dirname(library_store.update_lock_path()), exist_ok=True)
    update = path_utils.try_lock(library_store.update_lock_path())
    try:
        window.close()
        assert proc.wait(60) == 0
        with open(os.path.join(h.root(), "close.ja"), encoding="utf-8") as f:
            assert f.read() == "nothing"
        assert indexer.owed("ja")
    finally:
        path_utils.release_lock(update)


@pytest.mark.parametrize("install, handed", [(True, 1), (False, 0)])
def test_a_restart_hands_nothing_over_the_new_window_reads_it(monkeypatch, install, handed):
    from app.qt import shell
    services, asked, order = shell.Services(), [], []           # (its duties never made: it hands over too)
    monkeypatch.setattr(chores, "hand_over", lambda settings, left=(): asked.append(list(order)))
    services.shutdown(release=lambda: order.append("claim let go"), install=install)
    assert asked == [["claim let go"]] * handed
