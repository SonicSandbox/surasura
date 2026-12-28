"""The update service (`app/services/updates.py`) — W3.5 row 1: the Tk dashboard's update flow, Qt-free.

What a wrong answer would cost:
  * an install half-replaced — the helper armed while a Content Manager, a command line or an Anki write still runs, or
    after the user pressed Cancel; or a staged download left behind for the next *Update now* to trip on;
  * a stuck app — the update lock or the held children never released after a cancel or a failure, so no Generate and
    no second update ever start again;
  * a loop — a version whose in-app update failed offered in place again on every start;
  * the user's settings rewritten — *Skip this version* saving the whole file instead of its one key;
  * a freeze or a box — a network call or a lock take on the window's thread, a dialog instead of the bar's state;
  * a test going online — the release check stays off under the test switch, and every test here feeds fakes.

Each test's docstring names the Tk method (`app/main.py`) whose rule it carries over. The updater's own functions
(S3.1's) are replaced only where they would download, launch or list the machine's processes.
"""
import os
import subprocess
import sys
import threading
import time

import pytest

from app import __version__
from app import anki_connect
from app import locks
from app import path_utils
from app import update_checker
from app import updater
from app.services import jobs as J
from app.services import updates as U
from app.services.jobs import JobRegistry
from app.services.settings import SettingsService, freeze
from app.update_checker import UpdateInfo
from tests import services_helpers as h

# The real process scan, kept before any test replaces it (a test of the window's own children reads it).
REAL_RUNNING_CHILDREN = updater.running_children

NEWER = "99.0"          # newer than this build, whatever __version__ says
NOTES = "https://github.com/SonicSandbox/surasura/releases/tag/v99.0"
FAST = 0.02             # the wait list's period in these tests (the app's is U.POLL)


def _app_release(version=NEWER, critical=False):
    return UpdateInfo(version=version, update_type="app", runtime_baseline="0.0", critical=critical,
                      sha256="a" * 64, app_package_url="https://example.invalid/app_package.zip", notes_url=NOTES)


def _installer_release():
    return UpdateInfo(version=NEWER, update_type="installer", sha256="b" * 64, notes_url=NOTES,
                      installer={"asset": "Surasura-setup.exe", "sha256": "c" * 64, "args": ["/SILENT"]},
                      installer_url="https://example.invalid/Surasura-setup.exe")


class FakeSettings:
    """The settings service's two calls the update uses: `get()` (frozen) and `set(changes)` (recorded)."""

    def __init__(self, values=None):
        self.values = dict(values or {})
        self.calls = []

    def get(self):
        return freeze(self.values)

    def set(self, changes):
        self.calls.append(dict(changes))
        self.values.update(changes)


class Stage:
    """`prepare_update` / `prepare_installer` without the network: reports progress, waits for `gate`, then returns
    the staged marker (or raises `error`)."""

    def __init__(self, gate=True, error=None, marker=None):
        self.gate = threading.Event()
        if gate:
            self.gate.set()
        self.error = error
        self.marker = marker or {"target_version": NEWER, "targets": [], "from_version": __version__}
        self.calls = []
        self.finished = threading.Event()

    def __call__(self, info, progress_cb=None):
        self.calls.append(info.version)
        try:
            for done in (0, 4 * U._MB, 8 * U._MB):
                progress_cb(done, 16 * U._MB)
            assert self.gate.wait(20), "the test never opened the download's gate"
            progress_cb(16 * U._MB, 16 * U._MB)
            if self.error is not None:
                raise self.error
            return self.marker
        finally:
            self.finished.set()


class World:
    """Every updater / checker seam a test may steer, recorded in one call log."""

    def __init__(self, monkeypatch):
        self.log = []
        self.release = _app_release()
        self.children = []                       # what `running_children` lists now
        self.can_update = []                     # answers `can_update_now` gives first (then: nothing runs)
        self.library = []                        # answers `hold_library_locks` gives first (then: [])
        self.arm_error = None
        self.on_arm = None
        self.opened = []
        self.stage = Stage()
        self.installer = Stage(marker={"kind": "installer", "path": "setup.exe", "args": [],
                                       "target_version": NEWER, "from_version": __version__})
        self.quits = []
        self.sent = []
        m = monkeypatch
        m.setattr(update_checker, "get_update_info", lambda *a, **k: self._get())
        m.setattr(updater, "can_auto_apply", lambda info=None: True)
        m.setattr(updater, "prepare_update", lambda info, progress_cb=None: self.stage(info, progress_cb))
        m.setattr(updater, "prepare_installer", lambda info, progress_cb=None: self.installer(info, progress_cb))
        m.setattr(updater, "running_children", lambda active=(), images=None: self._children(active))
        m.setattr(updater, "can_update_now", lambda active=(), images=None: self._can_update(active))
        m.setattr(updater, "hold_library_locks", lambda languages=("ja", "zh"): self._hold())
        m.setattr(updater, "release_library_locks", lambda held: self.log.append(("release library", held)))
        m.setattr(updater, "arm_and_launch", self._arm)
        real_discard = updater.discard_staged
        m.setattr(updater, "discard_staged", lambda: (self.log.append("discard"), real_discard()))
        m.setattr(path_utils, "write_install_note", lambda frozen=None: self.log.append("install note"))
        from app import telemetry
        m.setattr(telemetry, "send_update_event", lambda from_version: self.sent.append(from_version))
        m.delenv("SURASURA_NO_UPDATE_CHECK", raising=False)
        self.services = []
        self.locks = []
        real_take = updater.take_update_lock
        m.setattr(updater, "take_update_lock", lambda *a, **k: self._took(real_take(*a, **k)))

    def _took(self, held):
        if held is not None:
            self.locks.append(held)
        return held

    def _get(self):
        self.log.append("check")
        if isinstance(self.release, Exception):
            raise self.release
        return self.release

    def _children(self, active):
        return [dict(c) for c in self.children] + [{"pid": p.pid, "name": p.surasura_desc, "stop": None}
                                                    for p in active]

    def _can_update(self, active):
        return self.can_update.pop(0) if self.can_update else not self._children(active)

    def _hold(self):
        self.log.append("hold library")
        return self.library.pop(0) if self.library else []

    def _arm(self, staged):
        self.log.append(("arm", staged.get("target_version"), staged.get("kind")))
        if self.on_arm is not None:
            self.on_arm()
        if self.arm_error is not None:
            raise self.arm_error

    def service(self, settings=None, busy=None, active=None, registry=None):
        svc = U.UpdateService(settings if settings is not None else FakeSettings(), registry or JobRegistry(),
                              on_quit=lambda: (self.log.append("quit"), self.quits.append(1)), busy=busy,
                              active=active, open_url=self.opened.append, poll=FAST)
        self.services.append(svc)
        return svc

    def offered(self, svc):
        """A service with the release on offer (its check run on this thread)."""
        assert svc.check(now=True)
        assert svc.state().state == U.AVAILABLE, svc.state()
        return svc


def _update_threads():
    """The service's threads still running (`update-run`, `update-download`, `update-check` …)."""
    return [t.name for t in threading.enumerate() if t.name.startswith("update-") and t.is_alive()]


def _settle(w):
    """`world`'s teardown: nothing of a test's update outlives its fakes — its threads included. An update that has
    ended can still have a thread at work: a turn of the wait list mid-scan when Cancel landed. Left running, it goes on
    after the test, its fakes and SURASURA_TEST_ROOT gone, and its real listing (`connect_pid` → `locks.in_use`) makes
    the real local data folder in whichever test runs next (#71's run on GitHub, 2026-10-14)."""
    for svc in w.services:
        svc.quit()
    w.stage.gate.set()
    w.installer.gate.set()
    assert h.until(lambda: all(svc._update is None or svc._update.handing for svc in w.services), seconds=20)
    assert h.until(lambda: not _update_threads(), seconds=20), f"still running: {_update_threads()}"
    for held in w.locks:                         # a test that handed over leaves its lock held, as the app exits
        if not held.closed:
            updater.drop_update_lock(held)
    updater.release_children(start=False)


@pytest.fixture
def world(monkeypatch):
    w = World(monkeypatch)
    yield w
    _settle(w)


def _lock_is_free():
    held = updater.take_update_lock()
    if held is None:
        return False
    updater.drop_update_lock(held)
    return True


def _states(svc):
    seen = []
    svc.subscribe(lambda s: seen.append(s))
    return seen


# --- the check ------------------------------------------------------------------------------------------------ #
def test_a_newer_in_app_release_is_offered_with_its_words(world):
    """check_updates_thread → _show_update_indicator: the release, its class and the dialog's words (_update_body)."""
    svc = world.offered(world.service())
    s = svc.state()
    assert (s.version, s.cls, s.notes_url, s.critical, s.open_now) == (NEWER, "APP", NOTES, False, False)
    assert s.body == U.body("APP", world.release) and "briefly close and reopen" in s.body


def test_effective_class_gets_the_same_inputs_as_the_tk_check(world, monkeypatch):
    """check_updates_thread: the skip, `auto_update_enabled`, `can_auto_apply(info)` and the failed version, all
    passed to `updater.effective_class` (one rule, never copied)."""
    seen = []
    real = updater.effective_class

    def spy(cls, info, **kwargs):
        seen.append((cls, info, kwargs))
        return real(cls, info, **kwargs)
    monkeypatch.setattr(updater, "effective_class", spy)
    monkeypatch.setattr(updater, "can_auto_apply", lambda info=None: info is world.release and "can-apply")
    monkeypatch.setattr(updater, "failed_version", lambda settings=None: "97.0")
    svc = world.service(FakeSettings({"skipped_version": "98.0", "auto_update_enabled": False}))
    svc.check(now=True)
    assert seen == [("APP", world.release, {"skipped_version": "98.0", "auto_enabled": False,
                                            "can_apply": "can-apply", "failed_version": "97.0"})]
    assert svc.state().cls == "FULL"                     # auto updates off: a manual download, still offered


def test_auto_update_off_offers_a_download_and_update_now_does_nothing(world):
    """check_updates_thread with `auto_update_enabled` False (the Tk default True when missing): FULL, the Download
    button's browser, and no in-app start."""
    svc = world.offered(world.service(FakeSettings({"auto_update_enabled": False})))
    assert svc.state().cls == "FULL" and "downloaded manually" in svc.state().body
    assert svc.start() is False
    svc.open_download()
    assert h.until(lambda: world.opened == [NOTES], seconds=5)
    default = world.offered(world.service(FakeSettings({})))
    assert default.state().cls == "APP"


@pytest.mark.parametrize("answer", [None, OSError("getaddrinfo failed")])
def test_offline_or_no_release_is_silent(world, answer):
    """check_updates_thread: offline, a timeout, no release — no bar state and no failure entry (E18); the next check
    still runs. Since UPDATE-SAYS a check that couldn't check is told once, for Settings' version row alone: the state
    stays `none`, with its `check_failed` (no release at all is not a failure: nothing is sent)."""
    world.release = answer
    svc = world.service()
    seen = _states(svc)
    assert svc.check(now=True)
    assert svc.state().state == U.NONE and svc.state().needs_you == ()
    if answer is None:
        assert seen == [] and svc.state().check_failed is None
    else:
        assert [(s.state, s.check_failed.why) for s in seen] == [(U.NONE, "offline")]
    world.release = _app_release()
    assert svc.check(now=True) and svc.state().state == U.AVAILABLE and svc.state().check_failed is None


def test_the_test_switch_keeps_the_check_off(world, monkeypatch):
    """__init__ / _offer_skipped_again: no check under SURASURA_NO_UPDATE_CHECK (a test must never go online)."""
    monkeypatch.setenv("SURASURA_NO_UPDATE_CHECK", "1")
    svc = world.service()
    assert svc.check() is False and svc.check(now=True) is False
    svc.offer_again()
    assert "check" not in world.log and svc.state().state == U.NONE


def test_check_for_updates_off_sends_no_request_at_start_or_on_offer_again(world, monkeypatch):
    """*Check for updates* off (Settings → App, `update_check_enabled` False): no request to GitHub — not at start, not
    from *Offer this version again* — while the last update's outcome is still read (a local file, no request). The
    switch on again: the next check asks."""
    order = []
    monkeypatch.setattr(updater, "consume_result", lambda: order.append("reconcile"))
    monkeypatch.delenv("SURASURA_NO_UI_TIMERS")
    settings = FakeSettings({"update_check_enabled": False, "skipped_version": NEWER})
    svc = world.service(settings)
    svc.begin()
    assert h.until(lambda: order == ["reconcile"], seconds=10)
    assert svc.check() is False and svc.check(now=True) is False
    svc.offer_again()
    time.sleep(0.2)
    assert "check" not in world.log and svc.state().state == U.NONE
    settings.values["update_check_enabled"] = True
    world.offered(svc)
    assert world.log.count("check") == 1


def test_begin_reconciles_then_checks_and_reads_both_switches(world, monkeypatch):
    """__init__'s `after(800, reconcile_update_result)` (off under SURASURA_NO_UI_TIMERS) and the start-up check (off
    under SURASURA_NO_UPDATE_CHECK): reconcile first, so a version that just failed is never offered in place."""
    order = []
    monkeypatch.setattr(updater, "consume_result", lambda: order.append("reconcile"))
    monkeypatch.setattr(update_checker, "get_update_info", lambda *a, **k: order.append("check") or world.release)
    monkeypatch.setenv("SURASURA_NO_UPDATE_CHECK", "1")       # conftest's SURASURA_NO_UI_TIMERS is on too
    svc = world.service()
    svc.begin()
    time.sleep(0.2)
    assert order == []
    monkeypatch.delenv("SURASURA_NO_UPDATE_CHECK")
    monkeypatch.delenv("SURASURA_NO_UI_TIMERS")
    svc.begin()
    assert h.until(lambda: svc.state().state == U.AVAILABLE, seconds=10)
    assert order == ["reconcile", "check"]


def test_a_critical_release_opens_once(world):
    """_show_update_indicator: a critical release escalates once to the opened dialog; the user still chooses."""
    world.release = _app_release(critical=True)
    svc = world.service()
    svc.check(now=True)
    assert svc.state().critical and svc.state().open_now
    svc.check(now=True)
    assert svc.state().critical and not svc.state().open_now


def test_the_check_and_its_listeners_run_off_the_callers_thread(world, monkeypatch):
    """check_updates_thread is a worker: `check()` returns at once even when GitHub is slow, and the listener hears the
    state on the worker."""
    gate = threading.Event()
    monkeypatch.setattr(update_checker, "get_update_info", lambda *a, **k: gate.wait(10) and world.release)
    svc = world.service()
    threads = []
    svc.subscribe(lambda s: threads.append(threading.current_thread()))
    ok, ms = h.timed(svc.check)
    assert ok and ms <= h.AT_ONCE_MS, ms
    assert svc.check() is False                              # one check at a time
    gate.set()
    assert h.until(lambda: threads, seconds=10)
    assert threads[0] is not threading.main_thread()


# --- skip / offer again ----------------------------------------------------------------------------------------- #
def test_skip_writes_only_its_key_and_the_version_is_never_offered_again(world):
    """_skip_update: `skipped_version` alone, through the settings service (never the whole file); the offer goes, a
    check finds nothing; Settings' row names it while it is newer (_sync_skipped_row)."""
    h.write_settings({"target_language": "ja", "theme": "dark", "anki_connect_url": "http://127.0.0.1:9"})
    settings = SettingsService(delay=0.01)
    svc = world.offered(world.service(settings))
    assert svc.skip() is True
    assert svc.state().state == U.NONE
    assert settings.flush(10)
    assert h.read_settings() == {"target_language": "ja", "theme": "dark", "anki_connect_url": "http://127.0.0.1:9",
                                 "skipped_version": NEWER}
    svc.check(now=True)
    assert svc.state().state == U.NONE
    assert svc.skipped() == NEWER


def test_offer_again_forgets_the_skip_and_checks_again(world):
    """_offer_skipped_again: `skipped_version` written as '' alone, then checked: offered again in one click."""
    settings = FakeSettings({"skipped_version": NEWER, "theme": "dark"})
    svc = world.service(settings)
    svc.check(now=True)
    assert svc.state().state == U.NONE
    svc.offer_again()
    assert h.until(lambda: svc.state().state == U.AVAILABLE, seconds=10)
    assert settings.calls == [{"skipped_version": ""}] and svc.state().cls == "APP"


@pytest.mark.parametrize("skipped,shown", [(NEWER, NEWER), ("0.0.1", ""), ("", ""), (__version__, "")])
def test_the_skipped_row_shows_only_a_version_newer_than_this_one(world, skipped, shown):
    """_sync_skipped_row: after a manual update to it, or past it, there is nothing to bring back."""
    assert world.service(FakeSettings({"skipped_version": skipped})).skipped() == shown


def test_skip_from_a_failure_entry_and_never_during_an_update(world):
    """_skip_update, and the failure card's *Skip this version*: the version it names; refused while an update runs."""
    world.stage = Stage(gate=False)
    settings = FakeSettings()
    svc = world.offered(world.service(settings))
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.DOWNLOADING, seconds=10)
    assert svc.skip() is False and settings.calls == []
    svc.cancel()
    world.stage.gate.set()
    assert svc.skip("98.5") is True
    assert settings.calls == [{"skipped_version": "98.5"}]
    assert svc.state().state == U.AVAILABLE                  # another version skipped: this offer stands


# --- Update now: the happy path --------------------------------------------------------------------------------- #
def test_update_now_downloads_waits_and_hands_over(world):
    """_do_auto_update → _start_update → _update_downloaded → _update_poll → _apply_and_restart: the lock, the held
    children, the download's progress, the wait for a running program, then library locks → install note → arm →
    quit, in that order; the registry lists it as `update`."""
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: None}]
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))
    seen = _states(svc)
    assert svc.start() is True
    assert h.until(lambda: svc.state().state == U.WAITING, seconds=10)
    assert updater.children_held() and not _lock_is_free()
    assert svc.state().programs == (U.Program(4242, "Content Manager", True),)
    assert [j.kind for j in registry.live()] == ["update"]
    assert "Waiting for Content Manager" in registry.live()[0].progress.step
    progress = [(s.done, s.total) for s in seen if s.state == U.DOWNLOADING]
    assert progress[0] == (0, 0) and progress == sorted(progress)
    assert {(4 * U._MB, 16 * U._MB), (8 * U._MB, 16 * U._MB), (16 * U._MB, 16 * U._MB)} <= set(progress)
    assert world.quits == []
    world.children = []
    assert h.until(lambda: world.quits, seconds=10)
    tail = world.log[world.log.index("hold library"):]
    assert tail == ["hold library", "install note", ("arm", NEWER, None), "quit"]
    assert seen[-1].state == U.READY
    assert registry.snapshot()[-1].state == J.DONE and "discard" not in world.log


def test_the_installer_release_stages_its_installer(world, monkeypatch):
    """_do_installer_update: a frozen build stages the installer (`prepare_installer`) and hands it to `arm_and_launch`;
    a source checkout opens the release page instead."""
    world.release = _installer_release()
    monkeypatch.setattr(path_utils, "is_frozen", lambda: False)
    svc = world.offered(world.service())
    assert svc.state().cls == "INSTALLER" and "its own installer" in svc.state().body
    assert svc.start()
    assert h.until(lambda: world.opened == [NOTES], seconds=10)
    assert h.until(lambda: svc._update is None, seconds=10)
    assert world.installer.calls == [] and _lock_is_free() and not updater.children_held()
    monkeypatch.setattr(path_utils, "is_frozen", lambda: True)
    assert svc.start()
    assert h.until(lambda: world.quits, seconds=10)
    assert world.installer.calls == [NEWER] and world.stage.calls == []
    assert ("arm", NEWER, "installer") in world.log


def test_no_updater_exe_falls_back_to_the_release_page(world, monkeypatch):
    """_do_auto_update: `can_auto_apply` False at the click (no bundled updater.exe) → the browser; no lock, no hold."""
    svc = world.offered(world.service())
    monkeypatch.setattr(updater, "can_auto_apply", lambda info=None: False)
    taken = []
    monkeypatch.setattr(updater, "take_update_lock", lambda *a, **k: taken.append(1))
    assert svc.start()
    assert h.until(lambda: world.opened == [NOTES], seconds=10)
    assert h.until(lambda: svc._update is None, seconds=10)
    assert taken == [] and world.stage.calls == [] and svc.state().state == U.AVAILABLE


def test_start_returns_at_once_and_never_twice(world, monkeypatch):
    """_start_update: the lock take, the download and the listing on workers (the click returns within 4 ms); a second
    *Update now* while one runs does nothing; one registry job."""
    real = updater.take_update_lock
    monkeypatch.setattr(updater, "take_update_lock", lambda *a, **k: (time.sleep(0.3), real())[1])
    world.stage = Stage(gate=False)
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))
    ok, ms = h.timed(svc.start)
    assert ok and ms <= h.AT_ONCE_MS, ms
    assert svc.start() is False
    assert h.until(lambda: svc.state().state == U.DOWNLOADING, seconds=10)
    assert svc.start() is False
    # why (S12): the state reads DOWNLOADING before the download's own thread calls the stage — wait for that call,
    # then hold that it came once (a second *Update now* would add one)
    assert h.until(lambda: world.stage.calls == [NEWER], seconds=10)
    assert len(registry.live("update")) == 1 and world.stage.calls == [NEWER]


def test_another_update_holding_the_lock_is_said_in_the_state(world):
    """_start_update: `take_update_lock` None (another install's update) → said, nothing held, offered again."""
    other = updater.take_update_lock()
    try:
        registry = JobRegistry()
        svc = world.offered(world.service(registry=registry))
        assert svc.start()
        assert h.until(lambda: svc.state().message == "Another Surasura update is already in progress.", seconds=10)
        assert svc.state().state == U.AVAILABLE and not updater.children_held() and world.stage.calls == []
        assert h.until(lambda: registry.live("update") == (), seconds=5)
    finally:
        updater.drop_update_lock(other)


# --- the wait ----------------------------------------------------------------------------------------------------- #
def test_the_anki_writer_lock_and_the_windows_own_work_keep_it_waiting(world):
    """_busy_threads: the window's sync and Junban's automatic reorder (from `busy()`), and the Anki writer lock held
    in this process — one entry for the automatic step, never listed twice; none of them can be stopped."""
    busy = ["Anki sync", U.JUNBAN_AUTO]
    token = object()
    held = locks.take(anki_connect.WRITER_LOCK, anki_connect.AUTOMATIC_STEP, owner=token)
    try:
        svc = world.offered(world.service(busy=lambda: list(busy)))
        assert svc.start()
        assert h.until(lambda: svc.state().state == U.WAITING, seconds=10)
        assert svc.state().programs == (U.Program("Anki sync", "Anki sync", False),
                                        U.Program(f"Writing to Anki ({anki_connect.AUTOMATIC_STEP})",
                                                  f"Writing to Anki ({anki_connect.AUTOMATIC_STEP})", False))
        assert svc.stop() is False                           # nothing here can be stopped
        busy.clear()
        assert h.until(lambda: len(svc.state().programs) == 1, seconds=10)
        time.sleep(0.15)
        assert world.quits == []                             # the writer lock alone still holds it
    finally:
        held.release()
    assert h.until(lambda: world.quits, seconds=10)


def test_junban_is_listed_when_the_writer_lock_is_someone_elses(world):
    """_busy_threads: Junban's own entry stands unless the lock is held for the automatic step."""
    held = locks.take(anki_connect.WRITER_LOCK, "Backfill", owner=object())
    try:
        svc = world.offered(world.service(busy=lambda: [U.JUNBAN_AUTO]))
        assert svc.start()
        assert h.until(lambda: svc.state().state == U.WAITING, seconds=10)
        assert [p.name for p in svc.state().programs] == [U.JUNBAN_AUTO, "Writing to Anki (Backfill)"]
        svc.cancel()
    finally:
        held.release()


def test_stop_it_stops_one_child_and_a_wait_only_row_is_only_waited_for(world):
    """_show_update_wait / _stop_update_children: *Stop it* calls that child's stop; an entry whose stop is None (the
    window's own work; Connect's row after the P3.1 take-in) is waited for, never stopped."""
    stopped = []
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: stopped.append(4242)},
                      {"pid": None, "name": "Connect: mining 12 words", "stop": None}]
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.WAITING and len(svc.state().programs) == 2, seconds=10)
    assert [p.can_stop for p in svc.state().programs] == [True, False]
    assert svc.stop("Connect: mining 12 words") is False
    assert svc.stop(4242) is True
    assert h.until(lambda: stopped == [4242], seconds=5)
    world.children = [world.children[1]]
    assert h.until(lambda: [p.name for p in svc.state().programs] == ["Connect: mining 12 words"], seconds=10)
    assert svc.stop() is False                               # Stop all: nothing left that can be stopped
    time.sleep(0.15)
    assert world.quits == []
    world.children = []
    assert h.until(lambda: world.quits, seconds=10)


def test_the_windows_own_children_are_listed_through_running_children(world):
    """_list_update_children: `running_children(active_processes)` gets the window's live children (`active()`)."""
    class Child:
        pid, surasura_desc = 5150, "Importing from Migaku"
    active = [Child()]
    svc = world.offered(world.service(active=lambda: list(active)))
    assert svc.start()
    assert h.until(lambda: svc.state().programs == (U.Program(5150, "Importing from Migaku", False),), seconds=10)
    active.clear()
    assert h.until(lambda: world.quits, seconds=10)


def test_something_started_at_the_last_moment_keeps_it_waiting(world):
    """_apply_and_restart: the last check (`can_update_now`) finds a program → nothing armed, the wait goes on."""
    world.can_update = [False, False]
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: world.quits, seconds=10)
    assert world.can_update == [] and world.log.count(("arm", NEWER, None)) == 1


def test_the_library_helper_holding_its_lock_keeps_it_waiting(world):
    """_apply_and_restart: `hold_library_locks` None (the store's helper runs) → said, nothing armed, tried again."""
    world.library = [None]
    svc = world.offered(world.service())
    seen = _states(svc)
    assert svc.start()
    assert h.until(lambda: world.quits, seconds=10)
    assert any(s.message == "Waiting for the library's upkeep to finish" for s in seen)
    assert world.log.count("hold library") == 2 and world.log.count(("arm", NEWER, None)) == 1


def test_the_wait_polls_at_the_tk_period():
    """_update_poll: `after(300, …)`."""
    assert U.POLL == 0.3


# --- W3.5 row 7 (R7c): a running Connect on the update's wait list (P3.1 row 3.1.8, K99) ------------------------- #
REAL_CAN_UPDATE_NOW = updater.can_update_now
CONNECT_PID, WINDOW_PID = 7100, 7200


def _connect_and_another_window(monkeypatch):
    """S3.1's real listing (`running_children`, `can_update_now`) over a faked process table: this install's
    Surasura.exe (another window) and its surasura-cli.exe running `connect` — the holder of Connect's lock, as
    `connect_pid` reads it. Nothing is ever ended: `stop_pid` records, and a stopped window leaves the table."""
    folder = os.path.join(h.root(), "install")
    exe, cli = os.path.join(folder, updater.EXE_NAME), os.path.join(folder, updater.CLI_EXE_NAME)
    procs, stopped = {WINDOW_PID: exe, CONNECT_PID: cli}, []

    def stop_pid(pid, grace=None, connect=None):
        stopped.append(pid)
        if connect is None or int(pid) != int(connect):
            procs.pop(pid, None)
    monkeypatch.setattr(updater, "running_children", REAL_RUNNING_CHILDREN)
    monkeypatch.setattr(updater, "can_update_now", REAL_CAN_UPDATE_NOW)
    monkeypatch.setattr(updater, "_install_images", lambda: [exe, cli])
    monkeypatch.setattr(updater, "_processes_running", lambda images: dict(procs))
    monkeypatch.setattr(updater, "_processes_in", lambda where: dict(procs))
    monkeypatch.setattr(updater, "connect_pid", lambda: CONNECT_PID if CONNECT_PID in procs else None)
    monkeypatch.setattr(updater, "stop_pid", stop_pid)
    return procs, stopped


def test_a_running_connect_is_waited_for_never_stopped_and_stop_all_skips_it(world, monkeypatch):
    """R7c: Connect mid-batch is listed by its own row (`CONNECT_ROW`, no Stop): ended, it would orphan Anki Miner. Its
    row's Stop does nothing, *Stop all* stops the other window alone, and the update can't start (`can_update_now`
    False) until Connect exits by itself — then it hands over, Connect never asked to stop."""
    procs, stopped = _connect_and_another_window(monkeypatch)
    assert updater.can_update_now() is False
    svc = world.offered(world.service())
    assert svc.start()
    # (#461's one red, FLAKES.md: the state, its programs and its message said if it fails)
    assert h.until(lambda: svc.state().state == U.WAITING and len(svc.state().programs) == 2, seconds=10), \
        svc.state()
    programs = {p.key: p for p in svc.state().programs}
    assert (programs[CONNECT_PID].name, programs[CONNECT_PID].can_stop) == (updater.CONNECT_ROW, False)
    assert (programs[WINDOW_PID].name, programs[WINDOW_PID].can_stop) == ("Another Surasura window", True)
    assert svc.stop(CONNECT_PID) is False
    assert svc.stop() is True                                # Stop all
    assert h.until(lambda: [p.key for p in svc.state().programs] == [CONNECT_PID], seconds=10)
    assert stopped == [WINDOW_PID]
    assert svc.stop() is False                               # nothing left that can be stopped
    time.sleep(0.15)                                         # several turns of the wait (FAST)
    assert world.quits == [] and updater.can_update_now() is False
    procs.pop(CONNECT_PID)                                   # its batch done, Connect exits by itself
    assert updater.can_update_now() is True
    assert h.until(lambda: world.quits, seconds=10)
    assert CONNECT_PID not in stopped


# --- cancel -------------------------------------------------------------------------------------------------------- #
def test_cancel_mid_download_frees_the_children_now_and_the_lock_when_the_download_ends(world):
    """_cancel_update / _end_update / _update_downloaded(ended): children free at once; the lock kept until the download
    ends (a new *Update now* never stages into the folder it still writes), then dropped and the staging discarded;
    nothing armed; the registry's job stopping until then."""
    world.stage = Stage(gate=False)
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.DOWNLOADING and updater.children_held(), seconds=10)
    assert svc.cancel() is True
    assert not updater.children_held()
    assert svc.state().state == U.AVAILABLE and svc.state().message == "Update cancelled."
    assert registry.live("update")[0].state == J.CANCELLING
    assert not _lock_is_free() and svc.start() is False and "discard" not in world.log
    world.stage.gate.set()
    assert h.until(lambda: "discard" in world.log and _lock_is_free(), seconds=10)
    assert h.until(lambda: registry.live("update") == (), seconds=5)
    assert registry.snapshot()[-1].cancelled and world.quits == [] and ("arm", NEWER, None) not in world.log
    assert svc.cancel() is False
    assert svc._update is None and svc.state().state == U.AVAILABLE    # offered again: it may start again


def test_cancel_mid_wait_releases_the_lock_discards_and_starts_what_was_held(world):
    """_cancel_update / _end_update: downloaded and waiting → the lock dropped now, the download discarded, the
    children asked for meanwhile started (`release_children(start=True)`)."""
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: None}]
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.WAITING, seconds=10)
    started = []
    assert updater.defer_child(lambda: started.append("Generate")) is True
    assert svc.cancel() is True
    assert _lock_is_free() and world.log.count("discard") == 1
    assert started == ["Generate"] and not updater.children_held()
    world.children = []
    time.sleep(0.15)
    assert world.quits == [] and ("arm", NEWER, None) not in world.log


def test_closing_mid_wait_cancels_without_starting_what_was_held(world):
    """on_closing → _cancel_update(start_held=False): the children asked for meanwhile are dropped (they would outlive
    the window); nothing armed."""
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: None}]
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.WAITING, seconds=10)
    started = []
    updater.defer_child(lambda: started.append("Generate"))
    svc.quit()
    assert started == [] and _lock_is_free() and not updater.children_held() and "discard" in world.log
    assert svc.start() is False                              # closing: nothing new starts


def test_a_cancel_from_the_registry_cancels_the_update(world):
    """The bar's job cancel reaches `cancel()` (the registry's cancel callback), children started as after Cancel."""
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: None}]
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.WAITING, seconds=10)
    svc._update.job.cancel()
    assert h.until(_lock_is_free, seconds=5) and svc.state().state == U.AVAILABLE


def test_no_cancel_mid_swap(world):
    """_apply_and_restart runs as one step on the Tk thread: here a cancel during the hand-over is refused."""
    answers = []
    svc = world.offered(world.service())
    world.on_arm = lambda: answers.append(svc.cancel())
    assert svc.start()
    assert h.until(lambda: world.quits, seconds=10)
    assert answers == [False] and "discard" not in world.log


# --- failures ------------------------------------------------------------------------------------------------------ #
def test_a_failed_download_is_a_failed_state_and_a_report_never_a_dialog(world):
    """_update_downloaded(error): the update ended (lock, children), the report written (`write_report("download")`),
    the bar's `failed` state and a *Needs you* entry; nothing armed."""
    world.stage = Stage(error=updater.UpdateError("checksum mismatch — download corrupted or tampered"))
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.FAILED, seconds=10)
    s = svc.state()
    assert s.message.startswith("Couldn't download the update: checksum mismatch")
    assert s.report == updater.report_path() and "Stage: download" in open(s.report, encoding="utf-8").read()
    assert [(f.version, f.seen) for f in s.needs_you] == [(NEWER, False)]
    assert _lock_is_free() and not updater.children_held()
    assert registry.snapshot()[-1].state == J.FAILED and world.quits == [] and ("arm", NEWER, None) not in world.log
    assert svc.cancel() is False


def test_a_download_whose_certificate_was_refused_isnt_told_as_no_connection(world):
    """TLS-ROOTS: GitHub answered and this PC refused its certificate: *Check your connection* would send the learner
    looking in the wrong place. The offer stays, with the releases page as the way out."""
    import ssl
    refused = updater.DownloadError(ssl.SSLCertVerificationError(1, "certificate verify failed: certificate has expired"))
    refused.__cause__ = refused.detail
    world.stage = Stage(error=refused)
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.AVAILABLE and svc.state().retry, seconds=10)
    said = svc.state().message
    assert said.startswith(U.NOT_VERIFIED) and "releases page" in said and "connection" not in said


def test_a_download_the_connection_let_down_stays_on_offer_said_plainly_and_try_again_works(world):
    """A Send report (2026-11-18): GitHub's connection timed out (WinError 10060) on every try, and the bar said
    "Couldn't download the update: <urlopen error [WinError 10060] …>". Now: the release stays on offer (`retry`), the
    words say what happened and what to do — never the raw error, which goes to the report — a Needs you entry, the
    lock and the held jobs let go; *Try again* is *Update now*, and it goes through."""
    timeout = TimeoutError(10060, "A connection attempt failed because the connected party did not properly respond")
    world.stage = Stage(error=updater.DownloadError(timeout))
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.AVAILABLE and svc.state().retry, seconds=10)
    s = svc.state()
    assert s.message.startswith(U.OFFLINE) and "WinError" not in s.message and "urlopen" not in s.message
    assert "Try again" in s.message and "releases page" in s.message
    report = open(s.report, encoding="utf-8").read()
    assert "Stage: download" in report and "10060" in report, "the raw error is the report's"
    assert [(f.version, f.seen) for f in s.needs_you] == [(NEWER, False)] and svc.failure().startswith(U.OFFLINE)
    assert _lock_is_free() and not updater.children_held() and world.quits == []
    assert registry.snapshot()[-1].state == J.FAILED and s.version == NEWER and s.cls == "APP"
    world.stage = Stage()                                 # the connection is back
    assert svc.start() is True                            # *Try again*
    assert h.until(lambda: world.quits, seconds=10)
    assert ("arm", NEWER, None) in world.log
    assert not any(st.retry for st in [svc.state()]), "the retry mark goes with the new try"


def test_a_failure_that_isnt_the_connections_is_still_a_failed_state(world):
    """A checksum, a 404, the disk: no *Try again* offered in its place (the same press would fail the same way)."""
    world.stage = Stage(error=updater.UpdateError("GitHub answered 404 for the update's file"))
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.FAILED, seconds=10)
    assert svc.state().retry is False and svc.state().message.startswith("Couldn't download the update: GitHub answered")


def test_reconcile_clears_what_earlier_updates_left_even_when_the_result_cant_be_read(world, monkeypatch):
    """A Send report (2026-11-18): a cancelled update's stage the running program held stayed; the next start clears it
    (`updater.clean_leftovers`: never an armed update's, never one under way)."""
    cleared = []
    monkeypatch.setattr(updater, "clean_leftovers", lambda: cleared.append(1))

    def broken():
        raise OSError("the update folder is read-only")
    monkeypatch.setattr(updater, "consume_result", broken)
    assert world.service().reconcile() == "none" and cleared == [1]
    monkeypatch.setattr(updater, "consume_result", lambda: {"status": "success", "from": "2.3.1", "to": __version__})
    assert world.service().reconcile() == "ok" and cleared == [1, 1]


def test_the_updater_failing_to_start_is_reported_and_releases_everything(world):
    """_apply_and_restart(arm_and_launch raises): the library locks released, the update ended, the report
    (`write_report("start updater")`), `failed` — the app stays open."""
    world.library = [["ja-lock"]]
    world.arm_error = OSError("updater.exe is missing")
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.FAILED, seconds=10)
    assert svc.state().message.startswith("Couldn't start the updater: updater.exe is missing")
    assert "Stage: start updater" in open(svc.state().report, encoding="utf-8").read()
    assert ("release library", ["ja-lock"]) in world.log
    assert world.quits == [] and _lock_is_free() and not updater.children_held()


# --- reconcile ----------------------------------------------------------------------------------------------------- #
def test_reconcile_with_nothing_pending_says_nothing(world, monkeypatch):
    """reconcile_update_result: no result → nothing (an unreadable one is the updater's to read)."""
    svc = world.service()
    monkeypatch.setattr(updater, "consume_result", lambda: None)
    assert svc.reconcile() == "none"

    def broken():
        raise OSError("the install folder is read-only")
    monkeypatch.setattr(updater, "consume_result", broken)
    assert svc.reconcile() == "none"
    assert svc.state().state == U.NONE and world.sent == []


def test_reconcile_after_an_update_sends_the_update_event(world, monkeypatch):
    """reconcile_update_result(success): the from→to telemetry event, and the state names the version it updated to."""
    monkeypatch.setattr(updater, "consume_result", lambda: {"status": "success", "from": "2.3.1", "to": __version__})
    svc = world.service()
    assert svc.reconcile() == "ok"
    assert world.sent == ["2.3.1"] and svc.state().updated == __version__ and svc.state().needs_you == ()


def test_reconcile_after_a_failed_update_records_it_and_is_never_tried_in_place_again(world, monkeypatch):
    """reconcile_update_result(failed): `record_failed_version` (update_state.json, never settings.json), the report
    (`write_report("install")`), `failed` and a *Needs you* entry that stays listed once seen; the next check offers
    that version as a download, saying why (_update_body)."""
    monkeypatch.setattr(updater, "consume_result",
                        lambda: {"status": "failed", "from": __version__, "to": NEWER, "reason": "update did not complete"})
    settings = FakeSettings()
    svc = world.service(settings)
    assert svc.reconcile() == "failed"
    assert updater.failed_version() == NEWER and settings.calls == []
    s = svc.state()
    assert s.state == U.FAILED and s.message.startswith("The automatic update didn't finish (update did not complete).")
    assert "Stage: install" in open(s.report, encoding="utf-8").read()
    svc.mark_seen()
    assert [(f.version, f.seen) for f in svc.state().needs_you] == [(NEWER, True)]
    svc.check(now=True)
    assert svc.state().cls == "FULL" and "didn't finish last time" in svc.state().body
    assert len(svc.state().needs_you) == 1 and world.sent == []


# --- the module itself --------------------------------------------------------------------------------------------- #
def test_the_service_imports_no_qt_tk_or_pandas():
    """The services' rule (app/services/__init__.py): headless under either window."""
    code = ("import sys; import app.services.updates; "
            "print([m for m in ('PyQt6', 'tkinter', 'pandas') if m in sys.modules])")
    out = subprocess.run([sys.executable, "-c", code], cwd=h.PROJECT_ROOT, capture_output=True, text=True,
                         env=dict(os.environ, PYTHONPATH=h.PROJECT_ROOT), timeout=60)
    assert out.stdout.strip() == "[]", out.stderr


# --- the hold on new work (the Tk `hold_children` / `defer_child`) -------------------------------------------------- #
def test_no_new_job_starts_while_the_update_waits_and_it_starts_after_a_cancel(world):
    """_start_update's `hold_children` + run_command_async's `defer_child` + `_maybe_auto_generate` / `_maybe_anki_sync`'s
    `children_held()`: a Generate, a sync or the arrivals worker asked for while the update waits waits too (IK-19: the
    arrivals worker is a child process running this install's program — `app_entry.py arrivals-worker` — so it would
    hold the files the update replaces); Cancel starts what was held (`release_children(start=True)`)."""
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: None}]
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.WAITING, seconds=10)
    started = []
    generate = registry.submit("generate", "Generating", lambda job: started.append("generate"))
    sync = registry.submit("anki-sync", "Updating known words from Anki", lambda job: started.append("sync"),
                           automatic=True)
    arrivals = registry.submit("arrivals-ja", "New arrivals", lambda job: started.append("arrivals"))
    assert started == []
    assert (generate.state, generate.reason) == (J.WAITING, U.HELD_REASON) and sync.state == J.WAITING
    assert (arrivals.state, arrivals.reason) == (J.WAITING, U.HELD_REASON)
    assert svc.cancel()
    assert started == ["generate", "sync", "arrivals"]


@pytest.mark.parametrize("kind", sorted(kind for kind in J.RESOURCES if kind != "update"))
def test_every_kind_of_job_but_the_update_waits_while_the_update_waits(world, kind):
    """IK-19 (the Tk `hold_children` held every child, `children_held()` every sync and Generate): while the update
    waits, nothing but the update itself starts — whatever its kind (the indexer too: it runs this install's program)
    — and Cancel starts it."""
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: None}]
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.WAITING, seconds=10)
    started = []
    job = registry.submit(kind, "Asked for while the update waits", lambda job: started.append(kind))
    assert (job.state, job.reason, started) == (J.WAITING, U.HELD_REASON, [])
    assert svc.cancel()
    assert started == [kind]


# --- the registers' rows (W3.5 worker F) --------------------------------------------------------------------------- #
def test_anki_writing_jobs_are_only_waited_for_and_junban_is_listed_once(world):
    """IK-18 (_busy_threads: "the window's own background work that writes to Anki … Waited for; no Stop"): a registry
    job that quits with `wait` — the sync, 順, the backlog read, none of which can be cancelled — has no *Stop it*;
    and 順's own row goes while the Anki writer lock's row names the automatic step (never listed twice)."""
    registry = JobRegistry()
    sync = registry.submit("anki-sync", "Updating known words from Anki", lambda job: None, automatic=True,
                           on_quit="detach")          # read-only on Anki: never waited for at quit, still no Stop
    junban = registry.submit("junban", "Re-ordering Anki (automatic)", lambda job: None, automatic=True,
                             on_quit="wait")
    held = locks.take(anki_connect.WRITER_LOCK, anki_connect.AUTOMATIC_STEP, owner=object())
    try:
        svc = world.offered(world.service(registry=registry))
        assert svc.start()
        assert h.until(lambda: svc.state().state == U.WAITING and len(svc.state().programs) == 2, seconds=10)
        assert [(p.name, p.can_stop) for p in svc.state().programs] == [
            (f"Writing to Anki ({anki_connect.AUTOMATIC_STEP})", False), ("Updating known words from Anki", False)]
        assert svc.stop() is False                           # Stop all: nothing here can be stopped
    finally:
        held.release()
    assert h.until(lambda: [p.name for p in svc.state().programs] == ["Updating known words from Anki",
                                                                       "Re-ordering Anki (automatic)"], seconds=10)
    sync.finish()
    junban.finish()
    assert h.until(lambda: world.quits, seconds=10)


def test_two_jobs_with_one_label_are_stopped_one_at_a_time(world):
    """HR-4: the wait list keys a registry job by the job, never by its words — the Japanese and the Chinese arrivals
    workers share one label, and *Stop it* on one must not stop the other."""
    registry = JobRegistry()
    cancelled = []
    ja = registry.submit("arrivals-ja", "Counting new arrivals", lambda job: None,
                         cancel=lambda job: cancelled.append(job.id), automatic=True)
    registry.submit("arrivals-zh", "Counting new arrivals", lambda job: None,
                    cancel=lambda job: cancelled.append(job.id), automatic=True)
    svc = world.offered(world.service(registry=registry))
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.WAITING and len(svc.state().programs) == 2, seconds=10)
    keys = [p.key for p in svc.state().programs]
    assert len(set(keys)) == 2
    assert svc.stop(keys[0]) is True
    assert h.until(lambda: cancelled == [ja.id], seconds=5)
    time.sleep(0.1)
    assert cancelled == [ja.id]
    svc.cancel()


def test_looking_at_needs_you_with_nothing_unseen_sends_nothing(world, monkeypatch):
    """HR-8 (S19, update only what changed): `mark_seen` with no failure left to see sends no state; with one, once."""
    svc = world.service()
    seen = _states(svc)
    svc.mark_seen()
    assert seen == []
    monkeypatch.setattr(updater, "consume_result", lambda: {"status": "failed", "from": "2.5.0", "to": NEWER})
    monkeypatch.setattr(updater, "write_report", lambda *a, **k: "")
    monkeypatch.setattr(updater, "record_failed_version", lambda version: None)
    assert svc.reconcile() == "failed"
    before = len(seen)
    svc.mark_seen()
    svc.mark_seen()
    assert len(seen) == before + 1 and svc.failure() is None


@pytest.mark.parametrize("where", ["before the lock", "while it waits"])
def test_an_unexpected_fault_in_update_now_lets_go_of_everything(world, monkeypatch, where):
    """HR-14: a fault the update didn't foresee, anywhere in *Update now*'s run, never leaves it stuck — the update
    lock, the held children and its job let go, the failure said in the bar and Needs you, and *Update now* works
    again (else every job the hold kept back would wait for the rest of the session)."""
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: None}]
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))

    def boom(*_a, **_k):
        raise ValueError("path is on mount 'C:', start on mount 'D:'")
    if where == "before the lock":
        monkeypatch.setattr(updater, "can_auto_apply", boom)
    else:
        svc._wait = boom
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.FAILED, seconds=10)
    assert "mount" in svc.state().message and svc.failure()
    assert h.until(lambda: _lock_is_free() and not updater.children_held(), seconds=10)
    assert h.until(lambda: registry.live("update") == () and svc._update is None, seconds=10)
    monkeypatch.setattr(updater, "can_auto_apply", lambda info=None: True)
    svc.__dict__.pop("_wait", None)
    assert svc.start() is True
    svc.cancel()


def test_a_fault_while_it_downloads_leaves_the_lock_to_the_download(world):
    """HR-14 with the download still running (the Tk `_update_downloaded`): the fault ends the update, but the lock
    and the staging stay the download's until it ends — so a new *Update now* never stages into the folder it still
    writes — then both go."""
    world.stage = Stage(gate=False)
    svc = world.offered(world.service())

    def broken_wait(update):
        raise ValueError("the wait list broke")
    svc._wait = broken_wait
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.FAILED, seconds=10)
    assert not _lock_is_free() and "discard" not in world.log
    world.stage.gate.set()
    assert h.until(lambda: world.log.count("discard") == 1 and _lock_is_free(), seconds=10)


def test_a_fault_once_the_download_is_in_discards_it_and_starts_what_was_held(world):
    """HR-14 after the download ended (a fault in the wait's own run): this run drops the lock and the staging — never
    left for the next *Update now* to trip on — and what the update held starts, as after a failed download: the
    children asked for meanwhile and the registry's held jobs."""
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))
    go = threading.Event()

    def broken_wait(update):
        assert go.wait(10) and h.until(lambda: update.done, seconds=10)
        raise ValueError("the wait list broke")
    svc._wait = broken_wait
    assert svc.start()
    assert h.until(lambda: updater.children_held(), seconds=10)
    started = []
    assert updater.defer_child(lambda: started.append("Content Manager")) is True
    held = registry.submit("generate", "Generating", lambda job: started.append("Generating"))
    assert (held.state, held.reason) == (J.WAITING, U.HELD_REASON)
    go.set()
    assert h.until(lambda: svc.state().state == U.FAILED, seconds=10)
    assert "the wait list broke" in svc.state().message
    assert h.until(lambda: world.log.count("discard") == 1 and _lock_is_free(), seconds=10)
    assert h.until(lambda: sorted(started) == ["Content Manager", "Generating"], seconds=10)
    assert not updater.children_held()


def test_a_listing_that_fails_keeps_the_last_list(world, monkeypatch):
    """HR-16: one failed look at what runs never shows an empty wait list (nor hands over on it): the last list stands
    until the next look."""
    world.stage = Stage(gate=False)
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: None}]
    svc = world.offered(world.service())
    seen = _states(svc)
    looks = []
    listing = updater.running_children

    def flaky(active=(), images=None):
        looks.append(1)
        if len(looks) == 3:
            raise OSError("the process list couldn't be read")
        return listing(active, images)
    monkeypatch.setattr(updater, "running_children", flaky)
    assert svc.start()
    assert h.until(lambda: len(looks) >= 6, seconds=10)
    shown = [s.programs for s in seen if s.state in (U.DOWNLOADING, U.WAITING)]
    first = next(i for i, programs in enumerate(shown) if programs)          # the first look's list
    assert all(programs == (U.Program(4242, "Content Manager", True),) for programs in shown[first:]), shown
    svc.cancel()


def test_closing_mid_wait_starts_none_of_the_held_jobs(world):
    """on_closing → _cancel_update(start_held=False): a job held by the update never starts as the window closes."""
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: None}]
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.WAITING, seconds=10)
    started = []
    generate = registry.submit("generate", "Generating", lambda job: started.append("generate"))
    svc.quit()
    registry.quit(timeout=1)
    assert started == [] and generate.state == J.DONE and generate.cancelled


def test_a_running_job_is_waited_for_and_stop_it_cancels_it(world):
    """_list_update_children / _stop_update_children for the registry's jobs: a running reorder (any kind) is in the
    wait list; *Stop it* cancels it as its own Cancel does; listed until it ends; then the update hands over."""
    registry = JobRegistry()
    cancelled = []
    junban = registry.submit("junban", "Re-ordering Anki", lambda job: None, cancel=lambda job: cancelled.append(job.id))
    svc = world.offered(world.service(registry=registry))
    assert svc.start()
    key = ("job", junban.id)                                   # keyed by the job, never its words (HR-4)
    assert h.until(lambda: svc.state().programs == (U.Program(key, "Re-ordering Anki", True),), seconds=10)
    assert svc.stop(key) is True
    assert h.until(lambda: cancelled == [junban.id], seconds=5)
    time.sleep(0.15)
    assert world.quits == [] and svc.state().state == U.WAITING      # cancelling: still waited for
    junban.finish(ok=True, cancelled=True)
    assert h.until(lambda: world.quits, seconds=10)


def test_a_job_held_during_the_download_starts_at_the_cancel(world):
    """_cancel_update mid-download: `release_children(start=True)` at once — what was held starts now, never only when
    the download ends."""
    world.stage = Stage(gate=False)
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.DOWNLOADING and updater.children_held(), seconds=10)
    started = []
    registry.submit("generate", "Generating", lambda job: started.append("generate"))
    assert started == []
    assert svc.cancel()
    assert started == ["generate"] and not world.stage.finished.is_set()


def test_failures_are_a_status_provider_line_until_seen(world):
    """The bar / Needs you: `failure()` is the newest unseen failure (a StatusService provider's shape); `failures()`
    keeps every one listed after it was seen (P1.2-1)."""
    world.stage = Stage(error=updater.UpdateError("release has no app package or checksum"))
    svc = world.offered(world.service())
    assert svc.failure() is None
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.FAILED, seconds=10)
    assert svc.failure().startswith("Couldn't download the update: release has no app package")
    svc.mark_seen()
    assert svc.failure() is None and [f.seen for f in svc.failures()] == [True]


# --- W3.5 worker K: the Haiku mutant list's survivors ------------------------------------------------------------ #
def _lock_take_held(monkeypatch):
    """`take_update_lock` held until the test opens `gate` (`entered` once it is asked), and a child asked for in the
    instant the update holds the children (between `hold_children` and the release: `started` hears it if it starts)."""
    entered, gate, started = threading.Event(), threading.Event(), []
    real_take, real_hold = updater.take_update_lock, updater.hold_children

    def take(*a, **k):
        entered.set()
        gate.wait(20)
        return real_take(*a, **k)

    def hold():
        real_hold()
        updater.defer_child(lambda: started.append("Content Manager"))
    monkeypatch.setattr(updater, "take_update_lock", take)
    monkeypatch.setattr(updater, "hold_children", hold)
    return entered, gate, started


def test_a_cancel_while_the_lock_is_taken_frees_the_lock_and_starts_what_was_held(world, monkeypatch):
    """_start_update's worker, `if job["ended"]` once the lock is taken (cancelled meanwhile): the update lock dropped
    (else no *Update now* ever works again), the children released as the cancel said (`start=True`: one asked for
    meanwhile starts), nothing downloaded, the job cancelled."""
    entered, gate, started = _lock_take_held(monkeypatch)
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))
    assert svc.start()
    assert entered.wait(10)
    assert svc.cancel() is True
    gate.set()
    assert h.until(lambda: svc._update is None, seconds=10)
    assert _lock_is_free(), "the update lock taken after the cancel is dropped"
    assert not updater.children_held() and started == ["Content Manager"]
    assert world.stage.calls == [] and registry.snapshot()[-1].cancelled


def test_closing_while_the_lock_is_taken_drops_what_was_held(world, monkeypatch):
    """on_closing → _cancel_update(start_held=False) while the lock is being taken: once it is, the children are
    released with the close's `start=False` — a child asked for meanwhile is dropped (it would outlive the window)."""
    entered, gate, started = _lock_take_held(monkeypatch)
    svc = world.offered(world.service())
    assert svc.start()
    assert entered.wait(10)
    svc.quit()
    gate.set()
    assert h.until(lambda: svc._update is None, seconds=10)
    assert started == [] and not updater.children_held() and _lock_is_free()


def test_a_cancel_ends_the_wait_list_while_programs_still_run(world, monkeypatch):
    """_update_poll's `if job["ended"]: return`: after Cancel the wait list stops being read — no poller left listing
    the machine's programs (and the window's `active()`) for the rest of the session."""
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: None}]
    pollers = set()
    real = updater.running_children
    monkeypatch.setattr(updater, "running_children", lambda active=(), images=None: (
        pollers.add(threading.current_thread()), real(active))[1])
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.WAITING, seconds=10)
    assert svc.cancel() is True
    (poller,) = pollers
    poller.join(10)
    assert not poller.is_alive(), "the wait loop ended with the update"


def test_stop_it_reads_the_list_again_at_once(world):
    """_stop_update_children then `_update_poll()` at once: after *Stop it* the list is read again without waiting out
    the poll's period — a minute here, so only that wake can hand over in time."""
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: world.children.clear()}]
    svc = U.UpdateService(FakeSettings(), JobRegistry(), on_quit=lambda: world.quits.append(1),
                          open_url=world.opened.append, poll=60)
    world.services.append(svc)
    world.offered(svc)
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.WAITING and svc.state().programs, seconds=10)
    assert svc.stop(4242) is True
    assert h.until(lambda: world.quits, seconds=10), "handed over at once, not a poll period later"


def test_closing_after_a_cancel_holds_back_nothing(world):
    """quit() after Cancel, the cancelled download still ending: the update is over, so the close holds no job back
    (the hold is for an update still waiting) — an Anki write queued behind another (`wait` at quit) still runs."""
    world.stage = Stage(gate=False)
    registry = JobRegistry()
    svc = world.offered(world.service(registry=registry))
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.DOWNLOADING and updater.children_held(), seconds=10)
    assert svc.cancel() is True and svc._update is not None          # its download still ending
    started = []
    junban = registry.submit("junban", "Re-ordering Anki", lambda job: started.append("junban"), on_quit="wait")
    backfill = registry.submit("backfill", "Filling cards", lambda job: started.append("backfill"), on_quit="wait")
    assert started == ["junban"] and backfill.state == J.WAITING
    svc.quit()
    junban.finish()
    assert started == ["junban", "backfill"] and backfill.state == J.RUNNING


def test_needs_you_keeps_the_newest_twenty_update_failures(world, monkeypatch):
    """`NEEDS_YOU_KEPT`: *Needs you* lists the update's newest 20 failures, newest first; an older one goes."""
    svc = world.service()
    for n in range(U.NEEDS_YOU_KEPT + 1):
        monkeypatch.setattr(updater, "consume_result", lambda n=n: {
            "status": "failed", "from": __version__, "to": f"99.{n}", "reason": "update did not complete"})
        assert svc.reconcile() == "failed"
    kept = svc.failures()
    assert len(kept) == U.NEEDS_YOU_KEPT == 20 and len(svc.state().needs_you) == 20
    assert kept[0].version == "99.20" and kept[-1].version == "99.1"


def test_a_late_turn_of_the_wait_never_overwrites_the_cancel(world):
    """_update_poll after `_cancel_update`: a turn of the wait already past its ended check when Cancel lands (called
    here after the cancel, as that race would) says nothing — the bar keeps *Update cancelled.*, never a stale
    *Waiting for Content Manager*."""
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: None}]
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.WAITING, seconds=10)
    update = svc._update
    assert svc.cancel() is True
    seen = _states(svc)
    svc._say(update)
    assert (svc.state().state, svc.state().message) == (U.AVAILABLE, "Update cancelled.") and seen == []


@pytest.mark.skipif(sys.platform != "win32", reason="the process scan is Windows-only (the in-place updater)")
def test_the_windows_own_generate_is_listed_once_as_its_job_never_as_another_window(world, monkeypatch):
    """A frozen build's Generate is `Surasura.exe analyzer …`, so the scan of this install's programs finds it too: it
    was listed twice — as its job (*Stop it* asks the run, which finishes *Writing your list*) and as *Another
    Surasura window*, whose Stop ends the process at once (half-written CSVs). The window's own child is its job's row
    alone. The scan is the real one, over `images=` naming this Python as the install's program."""
    from app.services.generate import GenerateController
    monkeypatch.setattr(updater, "running_children",
                        lambda active=(), images=None: REAL_RUNNING_CHILDREN(active, images=[sys.executable]))
    registry = JobRegistry()
    controller = GenerateController(registry, settle=0)
    procs = []

    def launcher(run):
        proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL,
                                creationflags=0x08000000)          # CREATE_NO_WINDOW
        procs.append(proc)
        run.started(proc)
    try:
        controller.request("ja", argv=["analyzer.py", "--progress-json"], launcher=launcher)
        assert h.until(lambda: procs and registry.live("generate"), seconds=10)
        pid = procs[0].pid
        assert pid in [c["pid"] for c in REAL_RUNNING_CHILDREN((), images=[sys.executable])], "the scan sees it"
        svc = world.offered(world.service(registry=registry))
        assert svc.start()
        assert h.until(lambda: svc.state().state == U.WAITING and svc.state().programs, seconds=10)
        programs = svc.state().programs
        assert [p.name for p in programs].count("Generating") == 1
        assert pid not in [p.key for p in programs]
        svc.cancel()
    finally:
        for proc in procs:
            proc.kill()
            proc.wait(10)


def test_the_teardown_waits_for_a_turn_of_the_wait_list_still_scanning_after_a_cancel(world, monkeypatch):
    """The test harness, not the service (#71's flake, 2026-10-14): Cancel ends the update while a turn of the wait list
    is still in its process scan, so `_update` is None at once and the old teardown returned — the thread ran on after
    the test, its fakes and test root gone, and made the real local data folder. `_settle` returns only once it ended."""
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": None}]
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.WAITING, seconds=10)
    scanning, release = threading.Event(), threading.Event()

    def slow_scan(active=(), images=None):
        scanning.set()
        release.wait(10)
        return list(world.children)
    monkeypatch.setattr(updater, "running_children", slow_scan)
    try:
        assert scanning.wait(10)
        assert svc.cancel() is True and svc._update is None
        assert "update-run" in _update_threads()          # still in its scan, as on GitHub's runner
        settled = threading.Event()
        threading.Thread(target=lambda: (_settle(world), settled.set()), name="settle", daemon=True).start()
        assert not settled.wait(0.3), "the teardown returned while the wait list was still in its scan"
        release.set()
        assert settled.wait(30) and _update_threads() == []
    finally:
        release.set()


# --- BETA-CHANNEL: 🧪 test versions, 🔥 previews, the copy before, ↩ Back ------------------------------------------ #
from app import data_formats              # noqa: E402 (this section's own)
from app import update_snapshot           # noqa: E402

BACK_TO = "3.0.1"                         # the version kept before this one (older than any __version__ here)


def _beta(version=NEWER, channel="beta", formats=None):
    info = _app_release(version)
    info.channel, info.data_formats = channel, formats
    return info


class Snap:
    """`update_snapshot.keep` / `record` recorded in the world's log (or `keep` raising `error`)."""

    def __init__(self, world, monkeypatch, error=None):
        self.error = error
        monkeypatch.setattr(update_snapshot, "keep", self._keep)
        monkeypatch.setattr(update_snapshot, "record", lambda *a, **k: world.log.append(("record",) + a[:3]))
        monkeypatch.setattr(update_snapshot, "forget", lambda: world.log.append("forget"))
        self.world = world

    def _keep(self, from_version, to_version, channel, newer=()):
        self.world.log.append(("keep", from_version, to_version, channel, tuple(newer)))
        if self.error is not None:
            raise self.error
        return "Backups/before-" + to_version


def test_the_test_versions_tick_is_passed_to_the_check_only_with_the_check_on(world, monkeypatch):
    """🧪 *Test versions* asks the releases' list (`test_versions=True`) only while it is on; off (the default), the
    check is today's, byte for byte."""
    asked = []
    monkeypatch.setattr(update_checker, "get_update_info", lambda *a, **k: (asked.append(k.get("test_versions")),
                                                                          world.release)[1])
    world.service(FakeSettings({"update_test_versions": True})).check(now=True)
    world.service(FakeSettings({})).check(now=True)
    world.service(FakeSettings({"update_test_versions": "yes"})).check(now=True)     # only True turns it on
    assert asked == [True, False, False]


@pytest.mark.parametrize("github, preview, offered", [
    (NEWER, "99.1", "99.1"),               # the feed's newer than GitHub's: the preview
    (NEWER, "98.5", NEWER),                # GitHub's newer: GitHub's
    (None, "99.1", "99.1"),                # GitHub has nothing (or is offline): the feed still answers
    (None, "0.0.1", None),                 # a preview below this version: never offered (nothing downgrades)
    (NEWER, None, NEWER),                  # no feed (no switch, half synced, unsigned): GitHub's
    (NEWER, NEWER, NEWER),                 # the same version from both: GitHub's own release, never the feed's
])
def test_a_preview_is_offered_only_when_newer_than_both_github_and_this_version(world, monkeypatch, github, preview,
                                                                                offered):
    world.release = _app_release(github) if github else OSError("getaddrinfo failed")
    monkeypatch.setattr(update_checker, "preview_info",
                        lambda timeout=10: _beta(preview, "preview") if preview else None)
    svc = world.service()
    svc.check(now=True)
    s = svc.state()
    assert (s.version or None if s.state == U.AVAILABLE else None) == offered
    if offered is not None:
        assert s.body.startswith(U.PREVIEW_LINE) is (offered == preview and github != preview)


def test_the_sheet_names_a_test_version_and_warns_when_it_moves_a_data_format(monkeypatch):
    """The sheet's first line says what kind of version it is; a test version moving a **data** format (the library
    store's schema) says ↩ Back can't undo it instead of promising it; a cache number moving says nothing (one
    re-read); a stable release's words are today's."""
    now = {"library_store": 5, "library_copy": 1, "connect_ledger": 2, "word_store": 3, "engine": 70}
    monkeypatch.setattr(data_formats, "current", lambda: dict(now))
    plain = U.body("APP", _app_release())
    assert U.body("APP", _beta()) == U.TEST_LINE + "\n" + plain
    assert U.body("APP", _beta(channel="preview")) == U.PREVIEW_LINE + "\n" + plain
    assert U.body("APP", _beta(formats={**now, "engine": 71, "word_store": 4})) == U.TEST_LINE + "\n" + plain
    warned = U.body("APP", _beta(formats={**now, "library_store": 6}))
    assert warned == "🧪 Test version\n" + U.FORMAT_LINE + "\n" + plain and "stays one press away" not in warned
    stable = _app_release()
    stable.data_formats = {**now, "library_store": 6}
    assert U.body("APP", stable) == plain                       # (a stable release offers no ↩ Back: no warning)


def test_a_test_update_keeps_a_copy_of_the_library_after_its_locks_and_before_the_hand_over(world, monkeypatch):
    """The copy is made with the library's locks held (nothing writes the stores) and before the install note and the
    swap; the way back is recorded with what moved."""
    now = {"library_store": 5, "engine": 70}
    monkeypatch.setattr(data_formats, "current", lambda: dict(now))
    world.release = _beta(formats={"library_store": 6, "engine": 71})
    Snap(world, monkeypatch)
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: world.quits, seconds=10)
    tail = world.log[world.log.index("hold library"):]
    assert tail == ["hold library", ("keep", __version__, NEWER, "beta", (("library_store", 5, 6),)),
                    ("record", __version__, NEWER, "beta"), "install note", ("arm", NEWER, None), "quit"]


def test_a_stable_update_keeps_no_copy(world, monkeypatch):
    Snap(world, monkeypatch)
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: world.quits, seconds=10)
    assert not [e for e in world.log if isinstance(e, tuple) and e[0] in ("keep", "record")]


def test_a_stable_update_forgets_the_old_way_back_only_once_armed(world, monkeypatch):
    """A stable update (or ↩ Back) makes the beta's way back stale, so back.json goes — but only once the swap is
    armed: one that fails to arm leaves the learner on the beta, and its ↩ Back must still be there (review s3)."""
    Snap(world, monkeypatch)                              # (its forget is logged)
    world.arm_error = OSError("the updater couldn't be started")
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.FAILED, seconds=10)
    assert "forget" not in world.log and not world.quits and _lock_is_free()
    world.arm_error = None
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: world.quits, seconds=10)
    assert world.log.count("forget") == 1


def test_a_copy_that_cant_be_made_stops_the_update_and_lets_go_of_everything(world, monkeypatch):
    """Disk full (or a locked file) while the copy is made: no swap, the library's locks, the update lock and the held
    children all let go, the download discarded, and the sheet says nothing changed."""
    world.release = _beta()
    Snap(world, monkeypatch, error=OSError("No space left on device"))
    held = object()
    world.library = [held]
    svc = world.offered(world.service())
    assert svc.start()
    assert h.until(lambda: svc.state().state == U.FAILED, seconds=10)
    s = svc.state()
    assert s.message.startswith("Couldn't keep a copy of your library first: No space left on device. Nothing changed.")
    assert ("release library", held) in world.log and "discard" in world.log
    assert not [e for e in world.log if isinstance(e, tuple) and e[0] in ("arm", "record")] and world.quits == []
    assert _lock_is_free() and not updater.children_held()
    assert svc.failures()[0].text == s.message


def _back_world(world, monkeypatch, marker=None):
    monkeypatch.setattr(updater, "previous_version", lambda: BACK_TO)
    monkeypatch.setattr(update_snapshot, "back_version", lambda current, previous: previous)
    stage = Stage(marker=marker or {"target_version": BACK_TO, "targets": [], "from_version": __version__})
    monkeypatch.setattr(updater, "prepare_go_back", lambda progress_cb=None, window=True: stage(
        UpdateInfo(version=BACK_TO), progress_cb))
    Snap(world, monkeypatch)
    return stage


def test_back_goes_the_updates_own_way_and_skips_the_version_it_leaves(world, monkeypatch):
    """↩ Back: the updater's Go back staged (never a download), the wait list, the library's locks, then this version
    skipped (so the older one never offers it again by itself) and the hand-over; no copy is made for it."""
    _back_world(world, monkeypatch)
    world.children = [{"pid": 4242, "name": "Content Manager", "stop": lambda: None}]
    settings = FakeSettings({"skipped_version": "2.0"})
    registry = JobRegistry()
    svc = world.service(settings, registry=registry)
    assert svc.back_version() == BACK_TO
    seen = _states(svc)
    assert svc.go_back() is True
    assert svc.go_back() is False                               # never twice
    assert svc.start() is False                                 # nor *Update now* beside it
    assert h.until(lambda: svc.state().state == U.WAITING, seconds=10)
    s = svc.state()
    assert (s.back, s.version, s.cls, s.body) == (True, BACK_TO, "BACK", "")
    assert [j.kind for j in registry.live()] == ["update"] and "v" + BACK_TO in registry.live()[0].label
    world.children = []
    assert h.until(lambda: world.quits, seconds=10)
    tail = world.log[world.log.index("hold library"):]
    assert tail == ["hold library", "install note", ("arm", BACK_TO, None), "forget", "quit"]   # (armed: forgotten)
    assert settings.calls == [{"skipped_version": __version__}] and "check" not in world.log
    assert all(x.back for x in seen if x.state in (U.DOWNLOADING, U.WAITING, U.READY))


def test_back_that_cant_start_the_swapper_puts_the_skip_back(world, monkeypatch):
    _back_world(world, monkeypatch)
    world.arm_error = OSError("access denied")
    settings = FakeSettings({"skipped_version": "2.0"})
    svc = world.service(settings)
    assert svc.go_back()
    assert h.until(lambda: svc.state().state == U.FAILED, seconds=10)
    assert settings.calls == [{"skipped_version": __version__}, {"skipped_version": "2.0"}]
    assert _lock_is_free() and not updater.children_held()


def test_back_whose_kept_version_cant_be_staged_says_so_and_lets_go(world, monkeypatch):
    stage = _back_world(world, monkeypatch)
    stage.error = updater.UpdateError("there is no earlier version to go back to")
    svc = world.service()
    assert svc.go_back()
    assert h.until(lambda: svc.state().state == U.FAILED, seconds=10)
    assert svc.state().message.startswith("Couldn't go back: there is no earlier version to go back to. Nothing "
                                          "changed.")
    assert _lock_is_free() and not updater.children_held() and world.quits == []


def test_no_way_back_no_go_back_and_a_cancel_returns_to_the_offer(world, monkeypatch):
    """No record (a stable update, a data format moved, the kept version gone): no door, `go_back` False. A cancelled
    ↩ Back gives the offer that was on the sheet its words back."""
    monkeypatch.setattr(updater, "previous_version", lambda: None)
    svc = world.offered(world.service())
    assert svc.back_version() == "" and svc.go_back() is False
    stage = _back_world(world, monkeypatch)
    stage.gate.clear()
    assert svc.go_back()
    assert h.until(lambda: svc.state().state == U.DOWNLOADING, seconds=10)
    assert svc.cancel()
    s = svc.state()
    assert (s.state, s.version, s.back) == (U.AVAILABLE, NEWER, False)
    stage.gate.set()


def test_back_version_never_raises(world, monkeypatch):
    def broken():
        raise OSError("the update folder is gone")
    monkeypatch.setattr(updater, "previous_version", broken)
    assert world.service().back_version() == ""


# --- BETA-AUTO: with 🧪 on, a 🔥 preview is copied quietly and goes in when the window closes ------------------------ #
# What a wrong answer would cost: a stable release installed unasked; an install armed while a program still runs, or
# with no copy of the library first; a closing window stuck on Piyo's MCP server (the laptop's alpha waited on one), or
# one that ends a program that isn't Piyo's; a failure that loops, or leaves the update lock held for the next start.
PREVIEW = "99.1"


class QuietStage:
    """`updater.prepare_update` for the quiet copy: records `window`, returns a marker whose stage is a real folder
    (`install_on_close` arms only a stage still there), or raises `error`."""

    def __init__(self, folder, error=None):
        self.folder, self.error, self.windows = folder, error, []

    def __call__(self, info, progress_cb=None, window=True):
        self.windows.append(window)
        if self.error is not None:
            raise self.error
        staged = os.path.join(self.folder, "stage-" + info.version)
        os.makedirs(staged, exist_ok=True)
        return {"format": updater.FOLDER_FORMAT, "target_version": info.version, "kind": "folder", "staged": staged,
                "window": window}


@pytest.fixture
def quiet(world, monkeypatch, tmp_path):
    """The world with the feed's 🔥 PREVIEW newer than GitHub's answer (none), the quiet stage, the snapshot recorded."""
    world.release = None
    monkeypatch.setattr(update_checker, "preview_info", lambda timeout=10: _beta(PREVIEW, "preview"))
    world.quiet = QuietStage(str(tmp_path))
    monkeypatch.setattr(updater, "prepare_update", world.quiet)
    world.snap = Snap(world, monkeypatch)
    return world


TICK_ON = {"update_test_versions": True}


def _quiet_threads_done():
    return h.until(lambda: not [n for n in _update_threads() if n == "update-stage-quiet"], seconds=10)


def test_a_preview_with_test_versions_on_is_copied_quietly_never_offered_and_goes_in_at_the_close(quiet):
    """(a)(b): no offer, no sheet, no click — the copy made headless (no splash, no new window after the swap), then
    at the close: the library's locks, the copy kept first, the swapper armed with that stage; the window's own
    `on_quit` never called (it is closing already) and the update lock left held until the process ends."""
    svc = quiet.service(FakeSettings(TICK_ON))
    seen = _states(svc)
    assert svc.check(now=True)
    assert _quiet_threads_done() and svc._ready is not None
    assert svc.state().state == U.NONE and not any(s.state == U.AVAILABLE for s in seen)
    assert quiet.quiet.windows == [False]
    assert svc.install_on_close(wait=1.0, poll=FAST) == "installed"
    log = [e for e in quiet.log if e != "check"]
    assert log == ["hold library", ("keep", __version__, PREVIEW, "preview", ()),
                   ("record", __version__, PREVIEW, "preview"), "install note", ("arm", PREVIEW, "folder")]
    assert not quiet.quits
    quiet.locks.clear()                          # (the world's own list let go: only the service may keep it held)
    import gc
    gc.collect()
    assert not _lock_is_free()                   # held until this process ends: the swap comes after
    lock, _held = svc._kept
    quiet.locks.append(lock)                     # (the teardown lets it go)
    assert svc._ready is None and svc.install_on_close(wait=0.1, poll=FAST) == "none"


@pytest.mark.parametrize("channel", ["stable", "beta"])
def test_a_stable_release_or_a_github_beta_still_asks_with_test_versions_on(quiet, monkeypatch, channel):
    """(c): the stable channel asks first, as today — and a 🧪 beta from GitHub too (only previews go in by
    themselves, PROVISIONAL); nothing is copied and the close puts nothing in."""
    monkeypatch.setattr(update_checker, "preview_info", lambda timeout=10: None)
    quiet.release = _beta(NEWER, channel)
    svc = quiet.offered(quiet.service(FakeSettings(TICK_ON)))
    assert svc.state().version == NEWER
    assert _quiet_threads_done() and svc._ready is None and quiet.quiet.windows == []
    assert svc.install_on_close(wait=0.1, poll=FAST) == "none"
    assert not any(isinstance(e, tuple) and e[0] in ("arm", "keep") for e in quiet.log) and _lock_is_free()


def test_a_preview_with_test_versions_off_is_offered_as_before(quiet):
    """🧪 off: the feed's preview is asked about (BETA-CHANNEL's sheet), never copied quietly."""
    svc = quiet.offered(quiet.service(FakeSettings({})))
    assert svc.state().version == PREVIEW and svc.state().body.startswith(U.PREVIEW_LINE)
    assert _quiet_threads_done() and quiet.quiet.windows == [] and svc.install_on_close(wait=0.1) == "none"


def test_a_preview_whose_install_failed_before_is_asked_about_never_tried_quietly_again(quiet, monkeypatch):
    """Never a loop: a version whose in-place update failed is a download (FULL) — asked about, not copied again."""
    monkeypatch.setattr(updater, "failed_version", lambda settings=None: PREVIEW)
    svc = quiet.offered(quiet.service(FakeSettings(TICK_ON)))
    assert svc.state().cls == "FULL"
    assert _quiet_threads_done() and quiet.quiet.windows == []


def test_a_failed_copy_is_logged_leaves_this_version_and_the_next_check_tries_again(quiet, monkeypatch):
    """A copy that fails (a part missing mid-sync, a full disk) changes nothing and holds nothing: the close puts
    nothing in; the next check copies it again."""
    logged = []
    monkeypatch.setattr(path_utils, "write_app_log", logged.append)
    quiet.quiet.error = updater.UpdateError("checksum mismatch — the app part is corrupted or tampered")
    svc = quiet.service(FakeSettings(TICK_ON))
    svc.check(now=True)
    assert _quiet_threads_done() and svc._ready is None and _lock_is_free()
    assert any("couldn't be copied for the close" in line for line in logged)
    assert svc.install_on_close(wait=0.1, poll=FAST) == "none"
    quiet.quiet.error = None
    svc.check(now=True)
    assert _quiet_threads_done() and svc._ready is not None
    assert quiet.quiet.windows == [False, False]


def test_check_again_on_a_quiet_preview_says_so_and_never_opens_a_sheet(quiet):
    """Settings' *Check again* opens the update's sheet on "found": a preview that goes in at the close is "quiet"."""
    svc = quiet.service(FakeSettings(TICK_ON))
    assert svc.check_again() == "quiet"
    assert _quiet_threads_done() and svc.state().state == U.NONE
    from app.qt import settings_strings
    assert settings_strings.UPDATE_CHECK_LINES["quiet"]


def test_a_newer_preview_still_copying_at_the_close_puts_nothing_in(quiet, monkeypatch):
    """A second check found a newer preview while the first one's copy was ready: the newer copy discards the older
    folder first, so the close never arms either until the copy is whole (the next close)."""
    svc = quiet.service(FakeSettings(TICK_ON))
    svc.check(now=True)
    assert _quiet_threads_done() and svc._ready is not None
    gate, entered = threading.Event(), threading.Event()
    real = quiet.quiet

    def slow(info, progress_cb=None, window=True):
        entered.set()
        assert gate.wait(10)
        return real(info, progress_cb, window)
    monkeypatch.setattr(updater, "prepare_update", slow)
    monkeypatch.setattr(update_checker, "preview_info", lambda timeout=10: _beta("99.2", "preview"))
    svc.check(now=True)
    assert entered.wait(10) and svc._ready is None
    assert svc.install_on_close(wait=0.1, poll=FAST) == "staging" and _lock_is_free()
    gate.set()
    assert _quiet_threads_done() and svc._ready[0].version == "99.2"
    assert svc.install_on_close(wait=0.1, poll=FAST) == "installed"


def test_test_versions_turned_off_after_the_copy_puts_nothing_in(quiet):
    settings = FakeSettings(TICK_ON)
    svc = quiet.service(settings)
    svc.check(now=True)
    assert _quiet_threads_done() and svc._ready is not None
    settings.values["update_test_versions"] = False
    assert svc.install_on_close(wait=0.1, poll=FAST) == "off" and _lock_is_free() and svc._ready is None


def test_a_version_already_copied_is_not_copied_again(quiet):
    svc = quiet.service(FakeSettings(TICK_ON))
    svc.check(now=True)
    assert _quiet_threads_done()
    svc.check(now=True)
    assert _quiet_threads_done() and quiet.quiet.windows == [False]


def test_a_program_still_running_at_the_close_is_never_stopped_and_the_second_close_installs(quiet):
    """Another Surasura window (or a command line hato started) still running after the wait: this close gives up —
    nothing stopped, nothing armed, every lock let go — and the next close puts it in."""
    stopped = []
    quiet.children = [{"pid": 4242, "name": "Another Surasura window", "stop": lambda: stopped.append(4242)}]
    svc = quiet.service(FakeSettings(TICK_ON))
    svc.check(now=True)
    assert _quiet_threads_done() and svc._ready is not None
    assert svc.install_on_close(wait=0.1, poll=FAST) == "busy"
    assert not stopped and _lock_is_free() and not any(isinstance(e, tuple) and e[0] == "arm" for e in quiet.log)
    quiet.children = []
    assert svc.install_on_close(wait=0.1, poll=FAST) == "installed"


def test_the_copy_failing_at_the_close_changes_nothing_and_the_second_close_tries_again(quiet, monkeypatch):
    """User data is sacred: no copy, no install — the library's locks and the update lock let go."""
    quiet.snap.error = OSError(28, "No space left on device")
    monkeypatch.setattr(updater, "write_report", lambda *a, **k: "report.txt")
    svc = quiet.service(FakeSettings(TICK_ON))
    svc.check(now=True)
    assert _quiet_threads_done()
    quiet.library = [["library lock"]]
    assert svc.install_on_close(wait=0.1, poll=FAST) == "no copy"
    assert ("release library", ["library lock"]) in quiet.log and _lock_is_free()
    assert not any(isinstance(e, tuple) and e[0] in ("arm", "record") for e in quiet.log)
    quiet.snap.error = None
    assert svc.install_on_close(wait=0.1, poll=FAST) == "installed"


def test_the_updater_failing_to_start_at_the_close_lets_everything_go(quiet, monkeypatch):
    quiet.arm_error = OSError("updater.exe is missing")
    monkeypatch.setattr(updater, "write_report", lambda *a, **k: "report.txt")
    svc = quiet.service(FakeSettings(TICK_ON))
    svc.check(now=True)
    assert _quiet_threads_done()
    quiet.library = [["library lock"]]
    assert svc.install_on_close(wait=0.1, poll=FAST) == "no updater"
    assert ("release library", ["library lock"]) in quiet.log and _lock_is_free() and svc._ready is not None


def test_the_librarys_upkeep_at_the_close_waits_for_the_next_one(quiet):
    svc = quiet.service(FakeSettings(TICK_ON))
    svc.check(now=True)
    assert _quiet_threads_done()
    quiet.library = [None]
    assert svc.install_on_close(wait=0.1, poll=FAST) == "upkeep" and _lock_is_free()
    assert not any(isinstance(e, tuple) and e[0] == "keep" for e in quiet.log)


def test_a_stage_gone_before_the_close_is_never_armed(quiet):
    import shutil
    svc = quiet.service(FakeSettings(TICK_ON))
    svc.check(now=True)
    assert _quiet_threads_done()
    shutil.rmtree(svc._ready[1]["staged"])
    assert svc.install_on_close(wait=0.1, poll=FAST) == "gone" and _lock_is_free() and svc._ready is None


def test_update_now_or_back_drops_the_quiet_copy_and_an_armed_update_is_left_alone(quiet, monkeypatch):
    """↩ Back (or *Update now*) under way: its own path hands over; the close never arms the quiet copy over it."""
    svc = quiet.service(FakeSettings(TICK_ON))
    svc.check(now=True)
    assert _quiet_threads_done() and svc._ready is not None
    monkeypatch.setattr(update_snapshot, "back_version", lambda current, previous: BACK_TO)
    monkeypatch.setattr(updater, "prepare_go_back", lambda progress_cb=None, window=True: {"target_version": BACK_TO})
    assert svc.go_back()
    assert svc._ready is None
    assert svc.install_on_close(wait=0.1, poll=FAST) in ("none", "another update")


def test_a_fault_nobody_foresaw_at_the_close_never_raises(quiet, monkeypatch):
    svc = quiet.service(FakeSettings(TICK_ON))
    svc.check(now=True)
    assert _quiet_threads_done()
    monkeypatch.setattr(updater, "hold_library_locks", lambda languages=("ja", "zh"): 1 / 0)
    assert svc.install_on_close(wait=0.1, poll=FAST) == "broke" and _lock_is_free()


def test_piyos_mcp_server_steps_aside_by_itself_once_the_close_holds_the_update_lock(quiet):
    """The laptop's finding: a Claude thread's `surasura-cli mcp` held the install. The close takes the update lock;
    the server's own look (`mcp_server.step_aside` with its real `why_step_aside`: `library_store.update_staged`)
    sees it, finishes, and ends — the close never stops it and is never stuck on it."""
    from app.cli import mcp_server
    gone, stopped = threading.Event(), []
    mcp = {"pid": 5150, "name": "Surasura's command line", "stop": lambda: stopped.append(5150)}
    quiet.children = []
    real = quiet._children
    quiet._children = lambda active: ([] if gone.is_set() else [dict(mcp)]) + real(active)
    svc = quiet.service(FakeSettings(TICK_ON))
    svc.check(now=True)
    assert _quiet_threads_done() and svc._ready is not None
    calls, over = mcp_server.Calls(), threading.Event()
    # The server's real look, until the test is over (a red never leaves it looking after the test root is gone).
    why = lambda: "the test is over" if over.is_set() else mcp_server.why_step_aside()   # noqa: E731
    server = threading.Thread(target=mcp_server.step_aside,
                              kwargs={"why": why, "calls": calls, "every": 0.05,
                                      "sleep": lambda s: time.sleep(min(s, 0.05)), "end": gone.set},
                              name="mcp-step-aside-test", daemon=True)
    server.start()
    try:
        assert not gone.wait(0.3)                # no update yet: Piyo serves on (several looks)
        assert svc.install_on_close(wait=10.0, poll=FAST) == "installed"
        assert gone.is_set() and calls.leaving and not stopped
    finally:
        over.set()
        server.join(5)


@pytest.mark.parametrize("back", [BACK_TO, ""])
def test_an_update_that_landed_carries_back_s_version_for_the_next_starts_toast(world, monkeypatch, back):
    """The 🔥 toast's ↩ Back (BETA-AUTO) needs the version without a file read on the window's thread: `reconcile`
    reads it on its worker and the state carries it (`back_to`), kept through later states; none → ""."""
    monkeypatch.setattr(updater, "consume_result", lambda: {"status": "success", "from": BACK_TO, "to": __version__})
    monkeypatch.setattr(update_snapshot, "back_version", lambda current, previous: back)
    svc = world.service()
    assert svc.reconcile() == "ok"
    assert svc.state().back_to == back and svc.state().updated == __version__
    svc.check(now=True)                                  # a later state (an offer) keeps it
    assert svc.state().back_to == back
