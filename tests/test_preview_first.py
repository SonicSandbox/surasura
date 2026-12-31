"""PREVIEW-FIRST: a new preview goes in at the start, before the library opens (`updates.install_at_start`).

A signed stand-in feed built by the packager, an installed program in a temp folder with a Japanese name, the real copy
and the real swapper (`updater_helper.run_folder`, Windows' part played by `FakeOps`). What a wrong answer would cost:
  * a loop: a start that tries, fails, opens the old version and tries again for ever;
  * a learner's ✓ or a running batch of cards lost through the swap;
  * the preview missed again and again: a late feed, a copy thrown away, a close that met a batch of cards.
"""
import dataclasses
import json
import os
import threading

import pytest

import updater_helper
from app import ed25519
from app import path_utils
from app import update_checker
from app import updater
from app.services import updates as U
from app.services.jobs import JobRegistry
from tests import services_helpers as h
from tests import update_kit as kit
from tests.test_services_updates import FakeSettings, TICK_ON

CONNECT = {"pid": 7, "name": updater.CONNECT_ROW, "stop": None}


class PC:
    """One PC: its installed program, its feed, what else of Surasura's runs, and each start of the window."""

    def __init__(self, tmp_path, monkeypatch):
        self.m, self.children, self.log, self.copied, self.launched, self.services = monkeypatch, [], [], [], [], []
        kit.isolate_registry(monkeypatch)
        self.root = kit.install(tmp_path, monkeypatch)
        monkeypatch.setattr(U, "__version__", kit.OLD)
        monkeypatch.setattr(update_checker, "PREVIEW_KEYS", (ed25519.public_key(kit.SEED),))
        self.feed = kit.build_release(tmp_path, monkeypatch)
        monkeypatch.delenv(update_checker.UPDATE_SOURCE_ENV)
        monkeypatch.setenv(update_checker.PREVIEW_FEED_ENV, str(self.feed))
        monkeypatch.delenv("SURASURA_NO_UPDATE_CHECK", raising=False)
        monkeypatch.setattr(update_checker, "get_update_info", lambda *a, **k: None)
        monkeypatch.setattr(updater, "running_children", lambda *a, **k: list(self.children))
        monkeypatch.setattr(updater, "hold_library_locks", lambda *a, **k: [])
        monkeypatch.setattr(path_utils, "write_app_log", self.log.append)
        monkeypatch.setattr(path_utils, "write_install_note", lambda *a, **k: None)
        real = updater.prepare_update
        monkeypatch.setattr(updater, "prepare_update", lambda info, progress_cb=None, window=True: (
            self.copied.append(info.version), real(info, progress_cb, window))[1])
        monkeypatch.setattr(updater, "_launch_swapper", self._launch)
        # the swapper's part: no splash on the screen, its recovery entry never written to the real RunOnce key
        monkeypatch.setattr(updater_helper, "show_splash", lambda *a, **k: None)
        monkeypatch.setattr(updater_helper, "arm_recovery", lambda *a, **k: None)
        monkeypatch.setattr(updater_helper, "forget_recovery", lambda *a, **k: None)

    def _launch(self, marker):
        self.launched.append(marker)
        updater.write_marker(marker)

    def start(self, settings=None):
        svc = U.UpdateService(settings or FakeSettings(TICK_ON), JobRegistry(), on_quit=lambda: None)
        self.services.append(svc)
        return svc

    def first(self, svc=None, **kw):
        """A start: its preview put in first when there is one -> the outcome, or None (the window opens at once)."""
        svc = svc or self.start()
        info = svc.preview_for_start()
        return None if info is None else svc.install_at_start(info, poll=0.01, **{"wait": 0.05, **kw})[0]

    def end(self, svc):
        """That start's process ends: the OS lets its locks go."""
        svc.quit()
        if svc._kept:
            updater.drop_update_lock(svc._kept[0])
            svc._kept = None

    def swap(self, **ops):
        """The swapper runs, its app gone -> what it asked of Windows."""
        ops = kit.FakeOps(**ops)
        clock = iter(range(10 ** 6))
        updater_helper.run_folder(updater.marker_path(), self.launched[-1], ops, clock=lambda: next(clock),
                                  sleep=lambda _s: None)
        with open(updater.result_path(), encoding="utf-8") as f:
            ops.result = json.load(f)
        return ops

    def copied_in_session(self):
        """A session that copies the preview quietly and is closed with nothing put in."""
        svc = self.start()
        svc._stage_for_close(svc._feed_preview())
        assert svc._ready is not None
        self.end(svc)

    def part(self):
        return next(p for p in self.feed.iterdir() if "part_app" in p.name)


@pytest.fixture
def pc(tmp_path, monkeypatch):
    made = PC(tmp_path, monkeypatch)
    yield made
    for svc in made.services:
        made.end(svc)
    assert h.until(lambda: not [t for t in threading.enumerate() if t.name.startswith("update-")], seconds=15)


def _lock_free():
    held = updater.take_update_lock()
    updater.drop_update_lock(held) if held else None
    return held is not None


def test_a_new_preview_goes_in_at_the_start_and_surasura_opens_in_it(pc):
    svc = pc.start()
    assert pc.first(svc) == "installed" and pc.launched[0]["window"] is True
    assert pc.start().preview_for_start() is None        # (armed: the new version's own start never begins another)
    pc.end(svc)
    ops = pc.swap()
    assert ops.result["status"] == "success", ops.result["reason"]
    assert (pc.root / "Surasura.exe").read_bytes() == kit.program(kit.NEW)["Surasura.exe"]
    assert len(ops.started) == 1 and pc.start().preview_for_start() is None     # (its result is told first)
    assert updater.consume_result()["status"] == "success"


def test_a_copy_finished_in_an_earlier_session_goes_in_at_the_next_start_without_copying_again(pc):
    pc.copied_in_session()
    again = pc.start()
    again.reconcile()                                    # (a start that only opens leaves it there too)
    assert pc.first() == "installed" and pc.copied == [kit.NEW]


def test_a_kept_copy_a_power_cut_emptied_is_never_put_in_and_is_made_again(pc):
    pc.copied_in_session()
    exe = os.path.join(updater.kept_marker()["staged"], "Surasura.exe")
    size = os.path.getsize(exe)
    with open(exe, "wb") as f:
        f.write(b"\0" * size)
    assert pc.first() == "gone" and not pc.launched and updater.kept_marker() == {}
    assert pc.start().preview_for_start() is None and _lock_free()
    svc = pc.start()
    assert svc._stage_for_close(svc._feed_preview()) and pc.copied == [kit.NEW] * 2


def test_another_build_of_the_same_version_in_the_feed_is_copied_again(pc):
    pc.copied_in_session()
    marker = updater.kept_marker()
    marker["files"]["Surasura.exe"] = "0" * 64
    updater.keep_stage(marker)
    assert updater.kept_stage(pc.start()._feed_preview()) is None


# --- never a loop ----------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("kept", [False, True])
def test_a_swap_that_fails_opens_the_old_version_and_no_start_tries_it_again(pc, kept):
    if kept:
        pc.copied_in_session()
    svc = pc.start()
    assert pc.first(svc) == "installed"
    pc.end(svc)
    ops = pc.swap(window=None)                           # the new version never shows its window
    assert (pc.root / "Surasura.exe").read_bytes() == kit.old_program()["Surasura.exe"]
    assert ops.started[-1][0].endswith("Surasura.exe") and len(ops.started) == 2      # the old one opened again
    assert pc.first() is None
    os.remove(updater.result_path())                     # even with its result lost, and never recorded as failed
    assert pc.first() is None and len(pc.launched) == 1


def test_a_copy_that_breaks_or_a_power_cut_in_it_is_tried_at_one_start_only_then_goes_in_once_copied(pc, monkeypatch):
    real = updater.prepare_update

    def cut(*_a, **_k):
        raise SystemExit("the power went")
    monkeypatch.setattr(updater, "prepare_update", cut)
    with pytest.raises(SystemExit):
        pc.first()
    assert updater.start_tried() == (kit.NEW, updater.START_COPY)
    monkeypatch.setattr(updater, "prepare_update", real)
    assert pc.first() is None and not pc.copied          # this start opens at once; its session copies it
    pc.copied_in_session()
    assert pc.first() == "installed"


def test_a_try_that_cant_be_written_down_is_not_made(pc, monkeypatch):
    def full(**_k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(updater, "_write_state", full)
    assert pc.first() == "no note" and not pc.launched and not pc.copied and _lock_free()


def test_the_updater_that_wont_start_is_tried_at_one_start_only(pc, monkeypatch):
    def refused(_marker):
        raise OSError("blocked")
    monkeypatch.setattr(updater, "_launch_swapper", refused)
    assert pc.first() == "no updater" and _lock_free() and pc.first() is None


@pytest.mark.parametrize("left", ["marker", "result"])
def test_another_updates_swap_or_untold_result_comes_first_whatever_the_note_says(pc, left):
    """*Update now*'s, or one a power cut left: no try of a start is written down, still nothing begins beside it."""
    path = updater.marker_path() if left == "marker" else updater.result_path()
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"format": updater.FOLDER_FORMAT, "target_version": "3.9.9", "from_version": kit.OLD, "to": "3.9.9",
                   "status": "failed", "reason": "the new version did not open its window"}, f)
    assert updater.start_tried() == ("", "") and pc.first() is None and not pc.copied


def test_a_put_in_that_cant_be_written_down_is_not_made(pc, monkeypatch):
    real = updater.note_start_try
    monkeypatch.setattr(updater, "note_start_try",
                        lambda version, step: step != updater.START_PUT_IN and real(version, step))
    assert pc.first() == "no note" and not pc.launched and _lock_free()


def test_an_unsigned_release_never_takes_the_kept_copy(pc):
    pc.copied_in_session()
    assert updater.kept_stage(dataclasses.replace(pc.start()._feed_preview(), signed=False)) is None


# --- the learner's work --------------------------------------------------------------------------------------------- #
def test_a_batch_of_cards_is_waited_for_never_stopped_and_the_next_start_doesnt_wait_again(pc):
    pc.children = [CONNECT]
    told = []
    assert pc.first(waits=told.append) == "busy" and not pc.launched and _lock_free()
    assert told and told[0] == [updater.CONNECT_ROW]
    assert pc.first() is None                            # still running: this start opens at once
    pc.children = []
    assert pc.first() == "installed" and pc.copied == [kit.NEW]


def test_the_batch_ends_while_the_start_waits_and_the_preview_goes_in(pc):
    pc.children = [CONNECT]
    assert pc.first(wait=30, waits=lambda _names: pc.children.clear()) == "installed"


def test_a_batch_that_begins_after_the_second_starts_look_isnt_waited_for_again(pc):
    pc.children = [CONNECT]
    assert pc.first() == "busy"
    pc.children = []
    svc = pc.start()
    info, told = svc.preview_for_start(), []
    pc.children = [CONNECT]
    waits = lambda names: (told.append(names), pc.children.clear() if len(told) > 3 else None)      # noqa: E731
    assert svc.install_at_start(info, poll=0.01, wait=30, waits=waits)[0] == "busy" and len(told) == 1


def test_not_now_while_the_library_is_copied_opens_this_version(pc, monkeypatch):
    pressed, real = [], U.update_snapshot.keep
    monkeypatch.setattr(U.update_snapshot, "keep", lambda *a: (pressed.append(1), real(*a))[1])
    assert pc.first(stop=lambda: "not now" if pressed else "") == "stopped" and not pc.launched and _lock_free()


@pytest.mark.parametrize("when", ["copy", "wait"])
def test_not_now_opens_this_version_and_the_next_start_puts_it_in(pc, when):
    pc.children = [CONNECT] if when == "wait" else []
    pressed = []
    waits = (lambda _n: pressed.append(1)) if when == "wait" else None
    progress = (lambda *_a: pressed.append(1)) if when == "copy" else None
    assert pc.first(wait=30, waits=waits, progress=progress, stop=lambda: "not now" if pressed else "") == "stopped"
    assert not pc.launched and _lock_free() and bool(updater.kept_marker()) == (when == "wait")
    pc.children = []
    assert pc.first() == "installed"


def test_marks_kept_at_the_close_are_there_whole_after_the_swap(pc):
    marks = os.path.join(path_utils.get_local_data_path(), "window_marks_ja.json")
    said = json.dumps({"version": 1, "marks": [{"word": "一生懸命", "mark": "known", "was": ""}]}, ensure_ascii=False)
    with open(marks, "w", encoding="utf-8") as f:
        f.write(said)
    svc = pc.start()
    assert pc.first(svc) == "installed"
    pc.end(svc)
    pc.swap()
    with open(marks, encoding="utf-8") as f:
        assert f.read() == said


def test_a_close_that_waits_on_a_batch_gives_way_to_a_new_start(pc, monkeypatch):
    from app import instance_name
    pc.copied_in_session()
    svc = pc.start()
    svc._stage_for_close(svc._feed_preview())
    pc.children = [CONNECT]
    opened = []
    monkeypatch.setattr(instance_name, "window_open", lambda: bool(opened))
    assert svc.install_on_close(wait=60, poll=0.01, sleep=lambda _s: opened.append(1)) == "stopped"
    pc.children = []
    assert _lock_free() and pc.first() == "installed"


# --- closed and opened again at once: a start meets the swap a close (or a start) handed over -------------------- #
class Waiting:
    """A swapper that runs beside the starts, as Windows shows it: alive until it ends, then its real run's result."""

    def __init__(self, pc, monkeypatch):
        self.pc, self.alive, self.looks = pc, True, 0
        monkeypatch.setattr(updater, "_processes_in", lambda folder: (
            {4321: os.path.join(folder, "updater.exe")} if self.alive and folder == updater.swapper_dir() else {}))

    def blocked(self, moving=False):
        """It ends as it does with Surasura open again: seen before the first move, or (`moving`) met by the moves."""
        if moving:
            real = updater_helper._move

            def held(_names, _src, _dst, _moves, _sleep):
                raise PermissionError(13, "in use")
            updater_helper._move = held
            try:
                self.pc.swap()
            finally:
                updater_helper._move = real
        else:
            self.pc.swap(running=[99])
        self.alive = False

    def ends_after(self, looks, **kw):
        """-> a `sleep` during which it ends."""
        def sleep(_s):
            self.looks += 1
            if self.looks == looks:
                self.blocked(**kw)
        return sleep


def _closed_with_a_swap(pc):
    svc = pc.start()
    svc._stage_for_close(svc._feed_preview())
    assert svc.install_on_close(wait=0, poll=0) == "installed" and pc.launched[-1]["window"] is False
    pc.end(svc)


def _untouched(pc):
    """The preview is no failure: nothing recorded, nothing on the *Needs you* list, still one that goes in by itself."""
    return updater.failed_version() == "" and pc.start()._feed_preview() is not None


@pytest.mark.parametrize("moving", [False, True])
def test_opened_again_while_the_closes_swap_waits_that_start_puts_the_preview_in(pc, monkeypatch, moving):
    _closed_with_a_swap(pc)
    swapper = Waiting(pc, monkeypatch)
    svc = pc.start()
    assert pc.first(svc, sleep=swapper.ends_after(3, moving=moving)) == "installed"
    assert pc.launched[-1]["window"] is True and pc.copied == [kit.NEW] and _untouched(pc)
    pc.end(svc)
    assert pc.swap().result["status"] == "success"


@pytest.mark.parametrize("ended", ["still waiting", "already"])
def test_a_start_that_opens_this_version_over_a_waiting_swap_never_marks_the_preview_failed(pc, monkeypatch, ended):
    """A start with words of its own, or *Not now*: the window is open in the old version, its update thread runs."""
    _closed_with_a_swap(pc)
    swapper = Waiting(pc, monkeypatch)
    if ended == "already":
        swapper.blocked()
    svc = pc.start()
    monkeypatch.setattr(U.time, "sleep", swapper.ends_after(2))
    assert svc.reconcile() == "none" and not os.path.exists(updater.marker_path())
    assert _untouched(pc) and not svc.state().needs_you
    assert svc._stage_for_close(svc._feed_preview()) and pc.copied == [kit.NEW]       # and goes in at its close
    assert svc.install_on_close(wait=0, poll=0) == "installed"


def test_a_start_over_a_starts_own_swap_leaves_and_surasura_opens_in_the_new_version(pc, monkeypatch):
    svc = pc.start()
    assert pc.first(svc) == "installed"
    pc.end(svc)
    swapper = Waiting(pc, monkeypatch)
    assert pc.start().steps_aside()
    monkeypatch.setattr(updater.os, "getppid", lambda: 4321)          # the old version its swapper opens again
    assert not pc.start().steps_aside()                               # stays: nobody else would open Surasura
    assert pc.start().preview_for_start() is None
    monkeypatch.setattr(updater.os, "getppid", lambda: 1)
    swapper.alive = False
    assert not pc.start().steps_aside()                               # nor for a swapper that is gone


def test_a_swapper_that_never_ends_keeps_nobody_out(pc, monkeypatch):
    svc = pc.start()
    assert pc.first(svc) == "installed"
    pc.end(svc)
    Waiting(pc, monkeypatch)
    old = os.path.getmtime(updater.marker_path()) - 3600
    os.utime(updater.marker_path(), (old, old))
    assert not pc.start().steps_aside() and pc.start().preview_for_start() is None


def test_a_swap_that_really_failed_is_still_a_failure(pc, monkeypatch):
    """The new version that doesn't start is recorded, whoever is open meanwhile: never tried in place again."""
    _closed_with_a_swap(pc)
    pc.swap(version="3.0.0")
    svc = pc.start()
    assert svc.reconcile() == "failed" and updater.failed_version() == kit.NEW


@pytest.mark.parametrize("to, reason, touched, before_us, goes", [
    (kit.NEW, updater.STILL_RUNNING + ", so nothing was changed", False, True, True),
    (kit.NEW, updater.NOT_MOVED + " (PermissionError)", True, False, True),          # this process held its files
    (kit.NEW, updater.NOT_MOVED + " (PermissionError)", True, True, False),          # nobody here did: a real failure
    (kit.NEW, updater.NOT_MOVED + " (PermissionError) -- and 1 item(s) could not be put back", True, False, False),
    ("3.9.9", updater.STILL_RUNNING + ", so nothing was changed", False, True, False),   # *Update now*'s: told as ever
    (kit.NEW, "the new version did not open its window", True, False, False),
])
def test_only_a_swap_an_open_surasura_kept_from_happening_is_no_failure(pc, to, reason, touched, before_us, goes):
    updater._write_state(quiet_swap=kit.NEW)
    with open(updater.result_path(), "w", encoding="utf-8") as f:
        json.dump({"status": "failed", "from": kit.OLD, "to": to, "reason": reason, "touched": touched}, f)
    if before_us:
        os.utime(updater.result_path(), (updater._BEGAN - 60,) * 2)
    assert updater.forget_blocked() is goes and os.path.exists(updater.result_path()) is not goes


def test_the_words_a_blocked_swap_is_known_by_are_the_swappers_own():
    with open(updater_helper.__file__, encoding="utf-8") as f:
        text = f.read()
    assert f'"{updater.STILL_RUNNING}' in text and f'"{updater.NOT_MOVED}' in text


def test_a_closes_swap_that_really_failed_is_told_and_not_tried_over(pc, monkeypatch):
    _closed_with_a_swap(pc)
    swapper = Waiting(pc, monkeypatch)

    def sleep(_s):
        pc.swap(version="3.0.0")
        swapper.alive = False
    assert pc.first(sleep=sleep) == "told" and len(pc.launched) == 1 and _lock_free()
    assert pc.start().reconcile() == "failed"


def test_a_previews_swap_gives_up_soon_when_surasura_is_open_again(pc):
    assert pc.first() == "installed"
    assert pc.launched[0]["quiet"] is True and pc.launched[0]["wait_timeout"] == updater.QUIET_WAIT <= 15


def test_not_now_while_the_closes_swap_still_waits_opens_this_version(pc, monkeypatch):
    _closed_with_a_swap(pc)
    Waiting(pc, monkeypatch)
    assert pc.first(stop=lambda: "not now") == "stopped" and len(pc.launched) == 1
    assert _lock_free() and updater.start_tried() == ("", "")


# --- seen, and said ------------------------------------------------------------------------------------------------- #
def test_a_feed_that_becomes_whole_after_the_start_is_copied_in_that_session(pc, monkeypatch):
    data = pc.part().read_bytes()
    pc.part().write_bytes(data[:-1])
    svc, seen, reads = pc.start(), [], []
    svc.subscribe(lambda s: seen.append(s.quiet))
    real = update_checker.preview_info
    monkeypatch.setattr(update_checker, "preview_info", lambda *a, **k: (reads.append(1), real(*a, **k))[1])
    assert svc.preview_for_start() is None and not svc.look_at_feed() and not svc.look_at_feed()
    assert len(reads) == 2                               # (unchanged: its files' list only, nothing read)
    pc.part().write_bytes(data)
    assert svc.look_at_feed() and svc._ready is not None
    assert seen == [("copying", kit.NEW), ("ready", kit.NEW)]


@pytest.mark.parametrize("newer", [True, False])
def test_an_ordinary_start_with_nothing_new_in_the_feed_checks_no_signature(pc, monkeypatch, newer):
    # every start of a PC with a feed pays for this look: the check takes 100 ms and more, only a newer preview is worth it
    checked, real = [], ed25519.verify
    monkeypatch.setattr(ed25519, "verify", lambda *a: (checked.append(1), real(*a))[1])
    if not newer:
        monkeypatch.setattr(U, "__version__", kit.NEW)
    info = pc.start().preview_for_start()
    assert (info is not None and info.signed and bool(checked)) if newer else (info is None and not checked)


def test_the_looks_go_on_until_the_window_closes(pc, monkeypatch):
    looked = threading.Event()
    monkeypatch.setattr(U, "FEED_EVERY", 0.01)
    monkeypatch.delenv("SURASURA_NO_UI_TIMERS", raising=False)
    svc = pc.start()
    monkeypatch.setattr(svc, "look_at_feed", looked.set)
    svc.begin()
    assert looked.wait(15)                               # (the fixture's end: the thread ends with the window)


@pytest.mark.parametrize("off", ["no feed", "test versions", "check", "skipped", "failed", "unread"])
def test_nothing_goes_in_at_a_start_where_previews_dont_go_in_by_themselves(pc, monkeypatch, off):
    settings = FakeSettings(dict(TICK_ON, **{"test versions": {"update_test_versions": False},
                                             "check": {"update_check_enabled": False},
                                             "skipped": {"skipped_version": kit.NEW}}.get(off, {})))
    settings.unread = off == "unread"
    if off == "no feed":
        monkeypatch.delenv(update_checker.PREVIEW_FEED_ENV)
    if off == "check":
        monkeypatch.setenv("SURASURA_NO_UPDATE_CHECK", "1")
    if off == "failed":
        updater.record_failed_version(kit.NEW)
    assert pc.start(settings).preview_for_start() is None
