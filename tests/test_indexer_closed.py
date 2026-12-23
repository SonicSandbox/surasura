"""New files are read while Surasura is closed (`indexer.wake` / `_closed`): a drop, or a window closing with indexing
left, wakes a run with no window that reads what is new and leaves.

What a wrong answer would cost: a program that never ends on a learner's laptop; two programs writing one token store;
a window that waits for one it can't see; an update that can't go in; a drop nobody ever reads. The runs here are
the real child over real Japanese and Chinese files; only its wait for a quiet computer is left out where it isn't the claim.
"""
import os
import sys
import time

import pytest

from app import indexer, locks, path_utils, token_index
from app.connect import power
from tests import cli_helpers as h
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)

NEW = {"ja": "これは新しい字幕です。図書館で本を借りました。\n", "zh": "这是新的字幕。我在图书馆借了一本书。\n"}


@pytest.fixture
def on(monkeypatch):
    monkeypatch.delenv("SURASURA_NO_AUTOINDEX", raising=False)
    monkeypatch.setenv("SURASURA_CLOSED_INDEX", "1")
    monkeypatch.setattr(power, "on_battery", lambda *a, **k: False)


@pytest.fixture(params=["ja", "zh"])
def library(request, on):
    """A library read once (its window was open), then closed."""
    lang = request.param
    h.write_settings(target_language=lang)
    folder = h.seed_library(lang, templates=False)
    indexer._index(lang)
    return lang, folder


def _drop(lang, folder, n=1):
    for i in range(n):
        with open(os.path.join(folder, f"new {i}.txt"), "w", encoding="utf-8") as f:
            f.write(NEW[lang] * (i + 1))


def _rows(lang):
    """The names of the files whose words the store holds: the learning list's and New arrivals' (kept)."""
    store = token_index.open_store(lang)
    try:
        return sorted(os.path.basename(p) for p in store.counted_files() + store.kept_files())
    finally:
        store.close()


class _Started(list):
    def __call__(self, command, **kw):
        self.append((command, kw))
        return object()


def _hold_window():
    return path_utils.try_lock(os.path.join(path_utils.get_local_data_path(), "window-1.lock"))


def test_a_drop_is_read_with_no_window_and_the_run_leaves(library):
    lang, folder = library
    _drop(lang, folder)
    proc = indexer.wake(lang, {})
    try:
        assert proc.wait(90) == 0
    finally:
        if proc.poll() is None:
            proc.kill()
    assert "new 0.txt" in _rows(lang)
    assert not indexer.owed(lang)


def test_it_starts_below_normal_and_only_when_nothing_else_reads(library, monkeypatch):
    lang, _folder = library
    started = _Started()
    indexer.wake(lang, {}, popen=started)
    (command, kw), = started
    assert command[-3:] == ["--language", lang, "--closed"]
    if sys.platform == "win32":
        assert kw["creationflags"] & power.BELOW_NORMAL_PRIORITY_CLASS
    window = _hold_window()                                             # an open window reads it itself
    try:
        assert indexer.wake(lang, {}, popen=started) is None
    finally:
        path_utils.release_lock(window)
    run = locks.take(indexer.closed_lock(lang), "test", owner="another run")
    try:
        assert indexer.wake(lang, {}, popen=started) is None            # forty drops: one run
    finally:
        run.release()
    assert indexer.wake(lang, {"paused": ["surasura"]}, popen=started) is None
    from app import library_store
    monkeypatch.setattr(library_store, "update_staged", lambda *a, **k: True)
    assert indexer.wake(lang, {}, popen=started) is None
    assert len(started) == 1 and indexer.owed(lang), "what wasn't started stays owed"


def test_a_drop_while_it_reads_is_read_before_it_leaves(library, monkeypatch):
    lang, folder = library
    _drop(lang, folder)
    indexer.owe(lang)
    real, runs = indexer._index, []

    def index(language, fills):
        real(language, fills)
        runs.append(language)
        if len(runs) == 1:                                              # a second drop finds this run at work
            _drop(lang, folder, 2)
            assert indexer.wake(lang, {}, popen=_Started()) is None
    monkeypatch.setattr(indexer, "_index", index)
    indexer._closed(lang, turn=lambda: None)
    assert "new 1.txt" in _rows(lang) and runs == [lang, lang] and not indexer.owed(lang)


def test_a_drop_during_the_reading_itself_stays_owed(library, monkeypatch):
    """The run answers for what was asked before it listed the files, never for an ask that came while it read."""
    lang, folder = library
    _drop(lang, folder)
    indexer.owe(lang)
    real = token_index.Store.reconcile

    def reconcile(self, *a, **k):
        done = real(self, *a, **k)
        _drop(lang, folder, 2)
        indexer.owe(lang)
        return done
    monkeypatch.setattr(token_index.Store, "reconcile", reconcile)
    indexer._index(lang)
    assert "new 1.txt" not in _rows(lang) and indexer.owed(lang)


def test_a_run_that_cannot_read_now_leaves_and_the_ask_stays(library, monkeypatch):
    lang, folder = library
    _drop(lang, folder)
    indexer.owe(lang)

    def full(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(token_index.Store, "reconcile", full)
    indexer._closed(lang, turn=lambda: None)                            # (a loop of tries would never return)
    assert indexer.owed(lang)


def test_on_battery_a_few_files_go_and_a_big_batch_waits(library, monkeypatch):
    lang, folder = library
    monkeypatch.setattr(power, "on_battery", lambda *a, **k: True)
    _drop(lang, folder, 3)
    assert indexer._closed_can(lang)
    _drop(lang, folder, token_index.POOL_MIN_FILES)
    assert not indexer._closed_can(lang)
    monkeypatch.setattr(power, "on_battery", lambda *a, **k: False)
    assert indexer._closed_can(lang)


def test_on_battery_an_older_stores_back_fills_wait(library, monkeypatch):
    lang, folder = library
    _drop(lang, folder)
    filled = []
    for name in ("retry_unread", "backfill_lengths", "backfill_sieves"):
        real = getattr(token_index.Store, name)
        monkeypatch.setattr(token_index.Store, name,
                            lambda self, *a, _name=name, _real=real, **k: filled.append(_name) or _real(self, *a, **k))
    monkeypatch.setattr(power, "on_battery", lambda *a, **k: True)
    indexer.owe(lang)
    indexer._closed(lang, turn=lambda: None)
    assert "new 0.txt" in _rows(lang) and not indexer.owed(lang)
    assert filled == []
    monkeypatch.setattr(power, "on_battery", lambda *a, **k: False)
    indexer.owe(lang)
    indexer._closed(lang, turn=lambda: None)
    assert set(filled) == {"retry_unread", "backfill_lengths", "backfill_sieves"}


def test_a_whole_re_read_after_an_update_is_the_windows(library, monkeypatch):
    lang, _folder = library
    monkeypatch.setattr(token_index, "SCHEMA_VERSION", token_index.SCHEMA_VERSION + 1)
    assert not indexer._closed_can(lang)


@pytest.mark.parametrize("why", ["a window opens", "an update waits", "killed"])
def test_it_steps_aside_and_what_it_left_is_read_later(library, why):
    """The run is waiting its turn (its first 5 s) or reading: either way it is gone in moments, the store whole."""
    lang, folder = library
    _drop(lang, folder)
    before = _rows(lang)
    proc = indexer.wake(lang, {})
    held = None
    try:
        time.sleep(1.0)
        if why == "a window opens":
            held = _hold_window()
        elif why == "an update waits":
            held = path_utils.try_lock(os.path.join(path_utils.get_local_data_path(), "locks", "update.lock"))
        else:
            proc.kill()
        proc.wait(20)                                                   # (an update waits 45 s)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(10)
        if held is not None:
            path_utils.release_lock(held)
    assert _rows(lang) == before and indexer.owed(lang)
    indexer._closed(lang, turn=lambda: None)
    assert "new 0.txt" in _rows(lang) and not indexer.owed(lang)


def _gone(lang, seconds=60):
    """Waits until no windowless run is left -> whether it went."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if not locks.in_use(indexer.closed_lock(lang)):
            return True
        time.sleep(0.1)
    return False


def _wait_for(answer, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if answer():
            return True
        time.sleep(0.02)
    return False


def test_killed_while_it_reads_the_store_stays_whole_and_the_files_are_read_later(library):
    """The kill lands inside the reading (the `indexer` lock is held only then), its pool of workers at work."""
    lang, folder = library
    n = 3 * token_index.POOL_MIN_FILES
    _drop(lang, folder, n)
    before = _rows(lang)
    proc = indexer.wake(lang, {})
    try:
        assert _wait_for(lambda: locks.in_use("indexer", looks=2)), "it never came to its reading"
    finally:
        proc.kill()
        proc.wait(10)
    assert _rows(lang) == before and indexer.owed(lang)
    indexer._closed(lang, turn=lambda: None)
    assert len(_rows(lang)) == len(before) + n and not indexer.owed(lang)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_two_real_drops_at_once_are_both_read_and_nothing_stays_running(on, lang):
    c.library(lang)
    indexer._index(lang)
    paths = [c.drop(f"Example Show - {n:02d}.{lang}.srt", lang) for n in (5, 6)]
    records = [c.write_record(c.record(path, f"video-{i}", lang), f"record {i}.json") for i, path in enumerate(paths)]
    calls = [h.start_cli("register", "--pairing", record, "--wait", "20") for record in records]
    for call in calls:
        out, err = call.communicate(timeout=60)
        assert call.returncode == 0 and b'"landed":"skipped"' not in out, (out, err)
    assert indexer.owed(lang)
    assert _wait_for(lambda: not indexer.owed(lang)), "a drop was never read"
    assert _gone(lang)
    assert {os.path.basename(token_index._norm(p)) for p in paths} <= set(_rows(lang))


def test_hatos_drop_asks_for_its_own_language(on, monkeypatch):
    c.library(connect=True)
    asked = []
    monkeypatch.setattr(indexer, "wake", lambda lang, settings, popen=None: asked.append(lang))
    path = c.drop("Example Show - 05.ja.srt")
    code, _line = h.call("register", "--pairing", c.write_record(c.record(path, "video-05")))
    assert code == 0 and asked == ["ja"]


@pytest.mark.parametrize("switched", [False, True])
def test_a_close_hands_over_what_it_cut_and_a_drop_that_came_meanwhile(on, monkeypatch, switched):
    from app.services import chores as C
    from app.services.jobs import JobRegistry
    from tests.test_services_chores import _Popen, _Settings
    h.write_settings()
    asked = []
    chores = C.Chores(JobRegistry(), _Settings(), "ja", update_staged=lambda: False, popen=_Popen(),
                      needed=lambda *a: True)
    try:
        chores.index(force=True)
        if switched:                                                    # the learner switched library, then closed
            chores.language_changed("zh")
        chores.halt()
        if not switched:
            indexer.owe("zh")                                           # a Chinese drop, the window open on Japanese
        monkeypatch.setattr(indexer, "wake", lambda lang, settings, popen=None: asked.append(lang))
        C.hand_over(_Settings(), chores.left)
    finally:
        chores.registry.quit(5)
        chores.close(store=False)
    assert asked == ["ja", "zh"]


def test_a_close_with_nothing_left_starts_nothing(on, monkeypatch):
    from app.services import chores as C
    from app.services.jobs import JobRegistry
    from tests.test_services_chores import _Settings
    chores = C.Chores(JobRegistry(), _Settings(), "ja", update_staged=lambda: False)
    monkeypatch.setattr(indexer, "wake", lambda *a, **k: pytest.fail("woken for nothing"))
    chores.halt()
    C.hand_over(_Settings(), chores.left)
    chores.close(store=False)


def test_with_no_window_a_busy_computer_is_waited_for_but_never_for_ever():
    from app.services import gentle

    class Load:
        def __init__(self, shares):
            self.shares = iter(shares)

        def sample(self):
            return next(self.shares, 0.95)
    now = [0.0]

    def sleep(s):
        now[0] += s
    gentle.alone(small=False, load=Load([None, 0.9, 0.6, 0.3]), clock=lambda: now[0], sleep=sleep)
    assert now[0] == 3 * gentle.LOAD_WINDOW_S                           # 0.6 is still busy: quiet only under QUIET
    now[0] = 0.0
    gentle.alone(small=False, load=Load([None]), clock=lambda: now[0], sleep=sleep)
    assert now[0] == gentle.HOLD_MAX_S


def test_with_no_window_a_small_computer_makes_its_cards_first():
    from app.services import gentle

    class Quiet:
        def sample(self):
            return 0.0
    now = [0.0]
    held = [locks.take("connect-mining", "making cards", owner="connect")]

    def sleep(s):
        now[0] += s
        if now[0] >= 4 * gentle.LOAD_WINDOW_S and held:
            held.pop().release()
    try:
        gentle.alone(small=False, load=Quiet(), clock=lambda: now[0], sleep=sleep)
        assert now[0] == gentle.LOAD_WINDOW_S                           # a big one reads beside them
        now[0] = 0.0
        gentle.alone(small=True, load=Quiet(), clock=lambda: now[0], sleep=sleep)
        assert now[0] == 4 * gentle.LOAD_WINDOW_S
    finally:
        for lock in held:
            lock.release()
