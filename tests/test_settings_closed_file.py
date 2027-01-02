"""settings.json held closed by another program, and two quick changes of one key (SETTINGS-KEEP).

What a wrong answer would cost:
  * every setting back to its default — a save that met the closed file read it as an empty one, wrote its one key over
    the language, the decks and all the rest, and could keep no copy, because the copy meets the same closed file;
  * a window that shows the defaults, and builds its next change on them;
  * a choice made twice that keeps the first — the older change waited for the lock, the newer one wrote before it.

The file is really closed (`services_helpers.Closed`): another handle shared with nobody.
"""
import contextlib
import json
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
    got = service.get()
    assert "show_words_per_day" in got and "show_words_per_day" not in changed, "a key that doesn't differ is not told"
    assert got["target_language"] == "zh" and got["logic"]["selection"]["band"] == "rare" and got["words_per_day"] == 7
    assert h.read_settings() == {**LEARNER, "words_per_day": 7}


def test_a_window_that_shows_its_defaults_meanwhile_does_not_wait_for_them(learner):
    """Before the first read, and once the start's own wait is over: the defaults at once, on the window's thread."""
    with h.Closed(learner):
        service = SettingsService(delay=0.0, load=False)
        with never_waits():
            assert service.get()["target_language"] == "ja"
            service._start_unread()
        assert service.unread
    assert h.until(lambda: not service.unread, 10) and service.get()["target_language"] == "zh"


def test_a_change_made_while_the_file_is_unread_joins_what_the_file_holds(monkeypatch):
    """The window shows the defaults then: a press writes a whole list or table made from them. Only what the press
    changed may reach the learner's own, whichever way it was given, and the window shows the same at once."""
    monkeypatch.setattr(service_module, "READ_WAIT", 0.1)
    learner = {**LEARNER, "paused": ["miner", "anki"], "hints_seen": ["a", "star_ask"], "words_per_day": 9,
               "placing_rules": {"hato": "now", "source": "wait"}, "known_from_anki": ["suspended"],
               "connect_video_folders": {"ja": ["D:/動画"], "zh": ["D:/影片"]}}
    h.write_settings(learner)
    with h.Closed(h.settings_path()):
        service = SettingsService(delay=0.0)
        shown = service.get()
        assert service.unread and not shown["paused"]
        service.set({"paused": ["surasura"], "words_per_day": 5})
        service.set({"paused": ["surasura", "stats"]})                         # a second press, on the first's answer
        service.set({"hints_seen": ["x"], "logic.selection.band": "common"})
        rules = dict(shown["placing_rules"])
        service.set_if(lambda _now: {"placing_rules": {**rules, "hato": "soon"}})
        service.set({"known_from_anki": [v for v in shown["known_from_anki"] if v != "suspended"] + ["buried"]})
        service.set({}, update=lambda s: s.update(connect_video_folders={"ja": ["E:/アニメ"]}),
                    keys=("connect_video_folders",))
        assert service.get()["paused"] == ["surasura", "stats"], "shown as pressed meanwhile"
    assert service.flush(10) and h.until(lambda: not service.unread, 10)
    want = {**learner, "paused": ["miner", "anki", "surasura", "stats"], "words_per_day": 5,
            "hints_seen": ["a", "star_ask", "x"], "known_from_anki": ["buried"],
            "placing_rules": {"hato": "soon", "source": "wait"},
            "connect_video_folders": {"ja": ["D:/動画", "E:/アニメ"], "zh": ["D:/影片"]},
            "logic": {"selection": {"band": "common"}}}
    assert h.read_settings() == want
    assert service.get()["paused"] == want["paused"] and service.fresh()["paused"] == want["paused"]
    service.set({"paused": ["miner"]})                                         # read now: a press is the whole answer
    assert service.flush(10) and h.read_settings()["paused"] == ["miner"]


@pytest.mark.parametrize("held,after", [({"ja": 100, "zh": 80}, {"ja": 50, "zh": 80}), (100, {"ja": 50, "zh": 100})])
def test_one_languages_change_while_unread_leaves_the_others(monkeypatch, held, after):
    """A per-language row re-applies its own entry onto the file's value, whichever shape that has: over the defaults
    the other language's would be the default's."""
    from app.qt import settings_catalog as catalog
    monkeypatch.setattr(service_module, "READ_WAIT", 0.1)
    h.write_settings({**LEARNER, "connect_backlog_cap": held})
    with h.Closed(h.settings_path()):
        service = SettingsService(delay=0.0)
        row = next(r for r in catalog.ROW.values() if "connect_backlog_cap" in r.keys)
        _changes, update = catalog.change(row, service.get(), "ja", 50)
        service.set({}, update=update, keys=("connect_backlog_cap",))
    assert service.flush(10)
    assert h.read_settings() == {**LEARNER, "connect_backlog_cap": after}


def test_a_change_made_while_unread_is_shown_with_the_learners_own_before_it_is_written(learner, monkeypatch):
    """Read at last but not written yet (a program that only reads it): what is shown is already both."""
    monkeypatch.setattr(service_module, "READ_WAIT", 0.1)
    h.write_settings({**LEARNER, "paused": ["miner", "anki"]})
    closed, refused, real = h.Closed(learner), [True], settings_manager.save_settings
    monkeypatch.setattr(settings_manager, "save_settings", lambda *a, **k: False if refused else real(*a, **k))
    try:
        service = SettingsService(delay=0.0)
        service.set({"paused": ["surasura"]})
        closed.release()
        assert h.until(lambda: not service.unread, 10)
        assert service.pending() == ["paused"] and service.get()["paused"] == ["miner", "anki", "surasura"]
        assert service.fresh()["paused"] == ["miner", "anki", "surasura"]
        service.set({"paused": ["miner"]})                                     # the learner's next press, on that
        assert service.get()["paused"] == ["miner"]
    finally:
        closed.release()
        refused.clear()
    assert service.flush(10) and h.read_settings()["paused"] == ["miner"]


@pytest.mark.parametrize("contents", [json.dumps(LEARNER), BROKEN])
def test_a_file_that_opens_is_read_though_nothing_can_be_or_is_written(monkeypatch, contents):
    """`unread` ends by reading: a file that can't be replaced (read-only, or held by a reader) would hold the duties
    for the whole session; and a broken one is started afresh by a change, never by the reading."""
    monkeypatch.setattr(service_module, "READ_WAIT", 0.1)
    path = h.settings_path()
    with open(path, "w", encoding="utf-8") as f:
        f.write(contents)
    heard, writes = [], []
    with h.Closed(path):
        service = SettingsService(delay=0.0)
        service.on_held(heard.append)
        monkeypatch.setattr(settings_manager, "save_settings", lambda *a, **k: writes.append(a) or False)
    assert h.until(lambda: not service.unread, 10) and h.until(lambda: heard, 10) == [False]
    assert service.get()["target_language"] == ("ja" if contents == BROKEN else "zh")
    assert writes == [] and not os.path.exists(_copy())
    with open(path, encoding="utf-8") as f:
        assert f.read() == contents


def test_a_quit_while_unread_hands_no_indexing_over(learner, monkeypatch):
    """Which circles are paused isn't known: a windowless run would start against the learner's pause."""
    from app import indexer
    from app.services import chores
    monkeypatch.setattr(service_module, "READ_WAIT", 0.1)
    woken = []
    monkeypatch.setattr(indexer, "wake", lambda language, settings: woken.append(language))
    with h.Closed(learner):
        service = SettingsService(delay=0.0)
        chores.hand_over(service, left=("ja",))
        assert woken == []
    assert h.until(lambda: not service.unread, 10)
    chores.hand_over(service, left=("ja",))
    assert woken == ["ja"]


def test_a_file_read_at_the_start_or_not_there_is_never_unread(learner):
    assert not SettingsService().unread
    os.remove(learner)
    service = SettingsService()
    assert not service.unread and not service.started_unread


def test_a_file_closed_again_before_it_was_read_back_is_still_unread(learner, monkeypatch):
    monkeypatch.setattr(service_module, "READ_WAIT", 0.1)
    again, real = [], settings_manager.save_settings

    def save(settings, **kw):
        written = real(settings, **kw)
        if not again:
            again.append(h.Closed(learner))
        return written
    monkeypatch.setattr(settings_manager, "save_settings", save)
    read_late = SettingsService._read_late            # (kept out of the way: it could read the file before the write)
    monkeypatch.setattr(SettingsService, "_read_late", lambda self: None)
    first = h.Closed(learner)
    try:
        service, told = SettingsService(delay=0.0), []
        service.subscribe(told.append)
        service.set({"words_per_day": 7})
        first.release()
        assert h.until(lambda: told, 10) == [["words_per_day"]] and again      # (written, its read back over)
        assert service.unread and service.held and service.get()["target_language"] == "ja"
    finally:
        for closed in (first, *again):
            closed.release()
    read_late(service)
    assert not service.unread and not service.held
    assert service.get()["target_language"] == "zh" and h.read_settings() == {**LEARNER, "words_per_day": 7}


def test_a_read_older_than_a_write_that_lands_meanwhile_is_not_taken(learner, monkeypatch):
    """The reading thread met the file open, a change was written, and the file closed before that write was read back:
    what the thread read lacks the change, and the window would show the old value."""
    monkeypatch.setattr(service_module, "READ_WAIT", 0.1)
    read_late, real, reads = SettingsService._read_late, service_module._read, []
    monkeypatch.setattr(SettingsService, "_read_late", lambda self: None)
    with h.Closed(learner):
        service = SettingsService(delay=0.0)
    as_written = service._as_written
    monkeypatch.setattr(service, "_as_written", lambda written: (as_written(written)[0], False))

    def read(**kw):
        base = real(**kw)
        if threading.current_thread() is here:
            reads.append(True)
            if len(reads) == 1:
                service.set({"words_per_day": 7})
                assert service.flush(10) and service.unread
        return base
    here = threading.current_thread()
    monkeypatch.setattr(service_module, "_read", read)
    read_late(service)
    assert len(reads) == 2 and not service.unread and service.get()["words_per_day"] == 7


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
    read = settings_manager._read_file_as_is

    def opens_after(*args):
        try:
            return read(*args)
        except OSError:
            held[0].release()                         # open again for the write: only the unread keys may stop it
            raise
    monkeypatch.setattr(settings_io.path_utils, "backup_to_trash", backup)
    monkeypatch.setattr(settings_manager, "_read_file_as_is", opens_after)
    try:
        outcome = settings_io.apply(plan, wait=0.3)
    finally:
        for closed in held:
            closed.release()
    assert held and not outcome.ok
    assert h.read_settings() == LEARNER


# --- a learner's *no* to telemetry ------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("opens", ["never", "a moment later"])
def test_no_heartbeat_goes_out_for_a_learner_whose_no_cant_be_read(learner, monkeypatch, opens):
    """The defaults say telemetry is on: a closed file sent a normal heartbeat, their own id in it. (No address is
    reached: `requests.get` is a stand-in.)"""
    import requests
    from app import telemetry
    h.write_settings({**LEARNER, "telemetry_enabled": False})
    monkeypatch.setattr(service_module, "READ_WAIT", 0.1 if opens == "never" else 10.0)
    monkeypatch.setattr(telemetry, "TELEMETRY_ENV", "production")
    monkeypatch.setattr(telemetry, "receiver_url", lambda: "http://test.invalid")
    sent = []
    monkeypatch.setattr(requests, "get", lambda *a, **k: sent.append(k))
    closed = h.Closed(learner)
    timer = threading.Timer(0.3, closed.release)
    if opens != "never":
        timer.start()
    try:
        telemetry._send_heartbeat_thread("start", respect_optout=True)
        assert sent == []
    finally:
        timer.cancel()
        closed.release()
    os.remove(learner)                                                         # no file: the default, as before
    telemetry._send_heartbeat_thread("start", respect_optout=True)
    assert len(sent) == 1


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
