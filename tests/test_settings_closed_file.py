"""settings.json held closed by another program, and two quick changes of one key (SETTINGS-KEEP).

What a wrong answer would cost:
  * every setting back to its default — a save that met the closed file read it as an empty one, wrote its one key over
    the language, the decks and all the rest, and could keep no copy, because the copy meets the same closed file;
  * a window that shows the defaults, and builds its next change on them;
  * a choice made twice that keeps the first — the older change waited for the lock, the newer one wrote before it.

The file is really closed (`services_helpers.Closed`): another handle shared with nobody.
"""
import contextlib
import os
import threading
import time

import pytest

from app import locks, settings_manager
from app.services import settings as service_module
from app.services import settings_io
from app.services.settings import SettingsService
from tests import services_helpers as h

LEARNER = {"target_language": "zh", "anki_sync_decks": {"zh": ["挖词"], "ja": ["日本語::Mining"]},
           "connect_enabled": True, "theme": "Zen Mode", "logic": {"selection": {"band": "rare"}}}
BROKEN = '{"theme": "Zen Mode", broken'


@pytest.fixture(autouse=True)
def _nothing_left_queued():
    yield
    assert settings_manager.flush_keys(10), "a queued save outlived its test"


@pytest.fixture
def learner():
    h.write_settings(LEARNER)
    return h.settings_path()


@contextlib.contextmanager
def never_waits():
    """Nothing inside sleeps on this thread, but for a refused replace's few tries 5 ms apart: a look again at the closed
    file is a worker's. (By what it asks for, never by the clock: a loaded machine stalls a thread for 100 ms.)"""
    here, real, slept = threading.current_thread(), time.sleep, []

    def sleep(seconds):
        if threading.current_thread() is here:
            slept.append(seconds)
        real(seconds)
    time.sleep = sleep
    try:
        yield
    finally:
        time.sleep = real
    assert sum(slept) <= 0.025, slept


def _copy():
    return h.settings_path() + ".unreadable"


# --- a file that is there but can't be opened is never an empty one ----------------------------------------------- #
def test_a_change_met_by_a_closed_file_waits_and_every_other_setting_stays(learner):
    service = SettingsService(delay=0.0)
    with h.Closed(learner):
        with never_waits():
            service.set({"app_theme": "night"})
        assert not service.flush(0.6), "nothing can be written yet"
        assert service.get()["app_theme"] == "night" and service.get()["target_language"] == "zh"
        assert service.pending() == ["app_theme"]
    assert service.flush(10)
    assert h.read_settings() == {**LEARNER, "app_theme": "night"}
    assert not os.path.exists(_copy()), "a closed file is not a broken one"


@pytest.mark.parametrize("by", ["service", "the queue"])
def test_a_file_closed_for_a_moment_loses_no_setting(learner, by):
    """Closed as the save reads it, open again as it writes: the read is what made one key of the whole file."""
    service = SettingsService(delay=0.0)
    closed = h.Closed(learner)
    timer = threading.Timer(0.2, closed.release)
    timer.start()
    try:
        if by == "service":
            service.set({"words_per_day": 7})
            assert service.flush(10)
        else:
            settings_manager._QUEUED.append(({"words_per_day": 7}, None))      # as a save that met a held lock
            settings_manager._queued_writer().submit(settings_manager._build_queued)
            assert settings_manager.flush_keys(10)
    finally:
        timer.join()
        closed.release()
    assert h.read_settings() == {**LEARNER, "words_per_day": 7}


def test_a_windows_own_save_met_by_a_closed_file_waits_and_every_other_setting_stays(learner):
    """`save_keys` without the service: at once on the caller's thread, the change queued, written when it opens."""
    with h.Closed(learner):
        with never_waits():                           # (the refused replace alone slept 400 ms on this thread)
            saved = settings_manager.save_keys({"words_per_day": 7})
        assert saved["words_per_day"] == 7
    assert settings_manager.flush_keys(10)
    assert h.read_settings() == {**LEARNER, "words_per_day": 7}


def test_a_strict_save_that_waits_lands_once_the_file_opens(learner):
    closed = h.Closed(learner)
    timer = threading.Timer(0.4, closed.release)
    timer.start()
    try:
        saved = settings_manager.save_keys({"connect_enabled": False}, strict=True, wait=8.0)
    finally:
        timer.join()
        closed.release()
    assert saved["connect_enabled"] is False and saved["target_language"] == "zh"
    assert h.read_settings() == {**LEARNER, "connect_enabled": False}


@pytest.mark.parametrize("wait", [0.0, 0.3])
def test_a_strict_save_of_a_file_that_stays_closed_says_so_and_queues_nothing(learner, wait):
    """The control goes back to the value the file holds, so the change must not land behind it."""
    with h.Closed(learner):
        with pytest.raises(OSError):
            settings_manager.save_keys({"connect_enabled": False}, strict=True, wait=wait)
    assert settings_manager.flush_keys(10)
    assert h.read_settings() == LEARNER


def test_a_strict_save_that_meets_the_held_lock_and_a_closed_file_is_queued_as_before(learner):
    with h.Holder("settings"), h.Closed(learner):
        settings_manager.save_keys({"words_per_day": 7}, strict=True)
    assert settings_manager.flush_keys(10)
    assert h.read_settings() == {**LEARNER, "words_per_day": 7}


def test_a_save_whose_write_is_refused_is_queued_not_dropped(learner):
    """A program that only reads the file (a backup's copy) lets it be read and refuses the replace: on Windows the
    save gave up after five tries and the change was gone."""
    with open(learner, "rb"), never_waits():
        assert settings_manager.save_keys({"words_per_day": 7})["words_per_day"] == 7
    assert settings_manager.flush_keys(10)
    assert h.read_settings() == {**LEARNER, "words_per_day": 7}


def test_a_change_that_fails_raises_to_its_caller_and_holds_back_no_other(learner):
    def broken(_settings):
        raise KeyError("a window's own fault")
    with h.Closed(learner):
        with pytest.raises(KeyError):
            settings_manager.save_keys(update=broken)
        settings_manager.save_keys({"words_per_day": 7})
        settings_manager.save_keys({"theme": object()})                       # nothing JSON can hold: never queued
    settings_manager.save_keys({"theme": object()})
    assert settings_manager.flush_keys(10)
    assert h.read_settings() == {**LEARNER, "words_per_day": 7}


# --- the file read while it is closed: never the defaults ----------------------------------------------------------- #
def test_a_window_that_starts_while_the_file_is_closed_a_moment_opens_on_the_learners_settings(learner):
    closed = h.Closed(learner)
    timer = threading.Timer(0.3, closed.release)
    timer.start()
    try:
        service = SettingsService()
    finally:
        timer.join()
        closed.release()
    assert service.get()["target_language"] == "zh"
    assert service.get()["anki_sync_decks"] == LEARNER["anki_sync_decks"]


@pytest.mark.parametrize("by", ["the start", "a worker's first reload"])
def test_a_file_closed_past_the_start_is_known_as_unread_and_read_once_it_opens(learner, monkeypatch, by):
    """The defaults stand in only until the file opens: the service knows it, says so, and tells its listeners every
    key that differs, though the learner changed nothing."""
    monkeypatch.setattr(service_module, "READ_WAIT", 0.1)
    told, heard = [], []
    with h.Closed(learner):
        service = SettingsService(delay=0.0, load=by == "the start")
        if by != "the start":
            service.reload()
        service.subscribe(told.append)
        service.on_held(heard.append)
        assert service.unread and service.held and service.get()["target_language"] == "ja"
        service.set({"words_per_day": 7})
        assert not service.flush(0.4) and service.unread and told == []
    assert h.until(lambda: not service.unread, 10) and service.flush(10)
    assert h.until(lambda: heard, 10) == [False] and not service.held
    changed = {key for keys in told for key in keys}
    assert {"target_language", "anki_sync_decks", "connect_enabled", "logic", "words_per_day"} <= changed
    assert "enable_koe" not in changed, "a key the file doesn't change is not told"
    got = service.get()
    assert got["target_language"] == "zh" and got["logic"]["selection"]["band"] == "rare" and got["words_per_day"] == 7
    assert h.read_settings() == {**LEARNER, "words_per_day": 7}


def test_a_file_read_at_the_start_or_not_there_is_never_unread(learner):
    assert not SettingsService().unread
    os.remove(learner)
    assert not SettingsService().unread


def test_a_file_closed_again_before_it_was_read_back_is_still_unread(learner, monkeypatch):
    monkeypatch.setattr(service_module, "READ_WAIT", 0.1)
    again, real = [], settings_manager.save_settings

    def save(settings, **kw):
        written = real(settings, **kw)
        if not again:
            again.append(h.Closed(learner))
        return written
    monkeypatch.setattr(settings_manager, "save_settings", save)
    first = h.Closed(learner)
    try:
        service = SettingsService(delay=0.0)
        first.release()
        assert h.until(lambda: again, 10)
        time.sleep(0.5)                               # (past its read back)
        assert service.unread and service.held and service.get()["target_language"] == "ja"
    finally:
        for closed in (first, *again):
            closed.release()
    assert h.until(lambda: not service.unread, 10)
    assert service.get()["target_language"] == "zh" and h.read_settings() == LEARNER


def test_a_queued_saves_answer_holds_the_change_that_lands_while_it_reads(learner, monkeypatch):
    """The answer is what a window shows: an older waiting change written meanwhile is in it."""
    real, landed = settings_manager._read_file_as_is, []

    def read(*args):
        settings = real(*args)
        if threading.current_thread() is here and not landed:
            holder.release()
            landed.append(settings_manager.flush_keys(10) and h.until(lambda: not settings_manager._QUEUED, 10))
        return settings
    here, holder = threading.current_thread(), h.Holder("settings")
    settings_manager.save_keys({"words_per_day": 3})
    monkeypatch.setattr(settings_manager, "_read_file_as_is", read)
    saved = settings_manager.save_keys({"theme": "Dark Flow"})
    assert landed == [True] and saved["words_per_day"] == 3 and saved["theme"] == "Dark Flow"


def test_a_reload_of_a_closed_file_keeps_what_the_window_knows(learner, monkeypatch):
    monkeypatch.setattr(service_module, "READ_WAIT", 0.1)
    service = SettingsService(delay=0.0)
    with h.Closed(learner):
        assert service.reload()["target_language"] == "zh"
        assert service.fresh()["target_language"] == "zh"
    settings_manager.save_keys({"words_per_day": 9})
    assert service.reload()["words_per_day"] == 9


def test_a_file_closed_right_after_a_write_keeps_the_windows_settings_and_the_change(learner, monkeypatch):
    """The read-back after a write: its defaults became what the window showed and built its next change on."""
    monkeypatch.setattr(service_module, "READ_WAIT", 0.1)
    service = SettingsService(delay=0.0)
    held, real = [], settings_manager.save_settings

    def save(settings, **kw):
        written = real(settings, **kw)
        held.append(h.Closed(learner))
        return written
    monkeypatch.setattr(settings_manager, "save_settings", save)
    try:
        service.set({"logic.selection.band": "common"}, update=lambda s: s.update(words_per_day=3),
                    keys=("words_per_day",))
        assert service.flush(10)
        got = service.get()
        assert got["logic"]["selection"]["band"] == "common" and got["words_per_day"] == 3
        assert got["target_language"] == "zh" and got["connect_enabled"] is True
    finally:
        for closed in held:
            closed.release()


# --- said while it stays closed ------------------------------------------------------------------------------------- #
def test_a_file_that_stays_closed_is_said_once_and_unsaid_once_it_is_written(learner, monkeypatch):
    monkeypatch.setattr(service_module, "SAY_AFTER", 0.4)
    service = SettingsService(delay=0.0)
    heard = []
    service.on_held(heard.append)
    with h.Closed(learner):
        service.set({"words_per_day": 7})
        assert h.until(lambda: heard, 10) == [True]
        time.sleep(0.6)
        assert heard == [True]
    assert service.flush(10)
    assert h.until(lambda: len(heard) == 2, 10) and heard == [True, False]


def test_a_moments_hold_is_never_said(learner, monkeypatch):
    monkeypatch.setattr(service_module, "SAY_AFTER", 60.0)                 # (a loaded machine stretches the moment)
    service = SettingsService(delay=0.0)
    heard = []
    service.on_held(heard.append)
    with h.Closed(learner):
        service.set({"words_per_day": 7})
        time.sleep(0.4)
    assert service.flush(10)
    assert heard == []


# --- contents that can't be read as settings: a fresh start, its copy first ----------------------------------------- #
@pytest.mark.parametrize("contents", [BROKEN, "", "[1, 2]"])
@pytest.mark.parametrize("by", ["service", "save_keys"])
def test_a_broken_file_starts_afresh_with_its_copy_kept(contents, by):
    with open(h.settings_path(), "w", encoding="utf-8") as f:
        f.write(contents)
    if by == "service":
        service = SettingsService(delay=0.0)
        assert service.get()["target_language"] == "ja"
        service.set({"words_per_day": 7})
        assert service.flush(10)
    else:
        settings_manager.save_keys({"words_per_day": 7})
    assert h.read_settings()["words_per_day"] == 7
    with open(_copy(), encoding="utf-8") as f:
        assert f.read() == contents


def test_a_broken_file_whose_copy_cant_be_made_is_left_alone(monkeypatch):
    with open(h.settings_path(), "w", encoding="utf-8") as f:
        f.write(BROKEN)
    real, refused = settings_manager.shutil.copy2, [True]

    def copy2(src, dst, **kw):
        if refused:
            raise PermissionError(13, "in use", dst)
        return real(src, dst, **kw)
    monkeypatch.setattr(settings_manager.shutil, "copy2", copy2)
    service = SettingsService(delay=0.0)
    service.set({"words_per_day": 7})
    settings_manager.save_keys({"theme": "Dark Flow"})
    assert not service.flush(0.5)
    with open(h.settings_path(), encoding="utf-8") as f:
        assert f.read() == BROKEN
    refused.clear()
    assert service.flush(10) and settings_manager.flush_keys(10)
    after = h.read_settings()
    assert after["words_per_day"] == 7 and after["theme"] == "Dark Flow"
    with open(_copy(), encoding="utf-8") as f:
        assert f.read() == BROKEN


def test_the_first_start_with_no_file_is_as_it_was():
    """No file: the service writes its keys alone, `save_keys` the loaded defaults with them; no copy of nothing."""
    path = h.settings_path()
    if os.path.exists(path):
        os.remove(path)
    with never_waits():                               # a missing file is not waited for
        service = SettingsService(delay=0.0)
    service.set({"theme": "Zen Mode"})
    assert service.flush(10)
    assert h.read_settings() == {"theme": "Zen Mode"}
    os.remove(path)
    settings_manager.save_keys({"theme": "Zen Mode"})
    assert h.read_settings() == {**settings_manager.load_settings(), "theme": "Zen Mode"}
    assert not os.path.exists(_copy())


# --- export and import ----------------------------------------------------------------------------------------------- #
def test_an_export_of_a_closed_file_says_so_and_writes_no_empty_one(learner, tmp_path):
    out = str(tmp_path / "設定.json")
    with h.Closed(learner):
        assert not settings_io.export(out).ok
    assert not os.path.exists(out)


def test_an_import_onto_a_file_closed_after_its_backup_changes_nothing(learner, tmp_path, monkeypatch):
    out = str(tmp_path / "設定.json")
    assert settings_io.export(out).ok
    plan = settings_io.read(out)
    held, real = [], settings_io.path_utils.backup_to_trash

    def backup(path, *a, **kw):
        kept = real(path, *a, **kw)
        held.append(h.Closed(learner))
        return kept
    monkeypatch.setattr(settings_io.path_utils, "backup_to_trash", backup)
    try:
        outcome = settings_io.apply(plan)
    finally:
        for closed in held:
            closed.release()
    assert held and not outcome.ok
    assert h.read_settings() == LEARNER


# --- the newest of two changes wins ----------------------------------------------------------------------------------- #
def _meet_a_held_lock(save):
    """`save()` while another thread holds the `settings` lock, let go right after it."""
    taken, let_go = threading.Event(), threading.Event()

    def other():
        with locks.take("settings", "saving settings"):
            taken.set()
            let_go.wait(10)
    thread = threading.Thread(target=other)
    thread.start()
    assert taken.wait(10)
    save()
    let_go.set()
    thread.join()


@pytest.mark.parametrize("how", [{}, {"strict": True}, {"wait": 5.0}, {"strict": True, "wait": 5.0}])
def test_a_change_made_after_a_waiting_one_lands_after_it(learner, how):
    """The first press met a held lock and waits; the second finds the lock free. The second is the learner's choice."""
    for _ in range(5):
        _meet_a_held_lock(lambda: settings_manager.save_keys({"theme": "Dark Flow", "words_per_day": 3}))
        saved = settings_manager.save_keys({"theme": "Modern Light"}, **how)
        if how.get("wait"):
            assert h.read_settings()["theme"] == "Modern Light", "a save that waits is on disk when it returns"
        assert settings_manager.flush_keys(10)
        assert h.read_settings() == {**LEARNER, "theme": "Modern Light", "words_per_day": 3}
        assert saved["theme"] == "Modern Light" and saved["words_per_day"] == 3
        h.write_settings(LEARNER)


def test_a_strict_save_that_cant_pass_the_waiting_one_says_so_and_queues_nothing(learner):
    with h.Holder("settings"):
        settings_manager.save_keys({"theme": "Dark Flow"})
        with pytest.raises(OSError):
            settings_manager.save_keys({"theme": "Modern Light"}, strict=True, wait=0.3)
    assert settings_manager.flush_keys(10)
    assert h.read_settings() == {**LEARNER, "theme": "Dark Flow"}


def test_changes_made_while_the_file_is_closed_and_just_after_land_in_the_order_pressed(learner):
    with h.Closed(learner):
        settings_manager.save_keys({"theme": "Dark Flow"})
        settings_manager.save_keys({"theme": "Modern Light"})
    settings_manager.save_keys({"theme": "Midnight"})
    assert settings_manager.flush_keys(10)
    assert h.read_settings() == {**LEARNER, "theme": "Midnight"}
