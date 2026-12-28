"""The dashboard's duties in the window (W3.5 rows 2, 4, 5 and the wiring; the window's spec 05 §5.2, 03, 06 E10).

What a wrong answer would cost:
  * a Generate that can't be stopped, or one stopped half-way through writing the list (the CSVs aren't atomic: a
    click after *Writing your list* must do nothing);
  * a failed Generate or update shown nowhere — or as a box (E10, ✅ G0.3-1: the bar and Needs you);
  * an update installed after the user pressed Esc or Cancel (IK-2), or *Skip this version* rewriting his settings;
  * a critical release's sheet opening again and again;
  * the bar repainting every mark on every state (S19), or a status change holding the window over 4 ms;
  * the window's close cutting the duties in the wrong order (the update's held jobs started as it quits).

Behaviour only (the looks are Sonic's to re-skin): what a click asks the services, what each state shows, what repaints.
The services are stand-ins that record what the window asks; their own rules are their suites' (tests/test_services_*).
"""
import html
import os
import pathlib
import subprocess
import sys
import threading
import time

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QEvent, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QAbstractButton, QApplication, QLabel, QPushButton

from app.qt import shell, strings
from app.services import automation as A
from app.services import chores as C
from app.services import generate as G
from app.services import jobs as J
from app.services import updates as U
from app.services.jobs import JobRegistry
from app.services.status import StatusService
from tests import services_helpers as h
from tests.qt.conftest import logos_in, wait_until


# --- stand-ins ------------------------------------------------------------------------------------------------------- #
class _Duty:
    """Records every call; `push(state)` tells the subscribers from another thread, as a service does."""

    def __init__(self, state, log):
        self._state = state
        self.subscribers = []
        self.calls = []
        self.log = log
        self.threads = {}

    def state(self):
        return self._state

    def subscribe(self, cb):
        self.subscribers.append(cb)

    def push(self, **changes):
        self._state = self._state._replace(seq=self._state.seq + 1, **changes)
        t = threading.Thread(target=lambda: [cb(self._state) for cb in list(self.subscribers)])
        t.start()
        t.join()
        return self._state

    def _record(self, name, *args):
        self.calls.append((name,) + args)
        self.log.append(name)
        self.threads[name] = threading.current_thread()

    def called(self, name):
        return [c for c in self.calls if c[0] == name]


class FakeUpdates(_Duty):
    def __init__(self, log):
        super().__init__(U.State(U.NONE, "", "NONE", "", "", False, False, None, None, (), None, None, (), None, 0),
                         log)

    def failure(self):
        return next((f.text for f in self._state.needs_you if not f.seen), None)

    def begin(self): self._record("updates.begin")
    def start(self): self._record("updates.start"); return True
    def skip(self, version=None): self._record("updates.skip", version); return True
    def stop(self, key=None): self._record("updates.stop", key); return True
    def cancel(self, start_held=True): self._record("updates.cancel"); return True
    def open_download(self): self._record("updates.open_download")
    def mark_seen(self): self._record("updates.mark_seen")
    def quit(self): self._record("updates.quit")
    def install_on_close(self): self._record("updates.install_on_close"); return "none"
    def go_back(self): self._record("updates.go_back"); return True


class FakeController(_Duty):
    def __init__(self, log):
        super().__init__(G.State(G.IDLE, None, None, None, None, None, None, 0), log)

    def check(self, settings, language, then=None): self._record("controller.check", language)
    def request(self, language, **kw): self._record("controller.request", language, kw.get("quiet", False))
    def cancel(self): self._record("controller.cancel")
    def on_end(self, cb): pass
    def unsubscribe(self, cb): pass


class FakeAutomation(_Duty):
    def __init__(self, log):
        super().__init__(A.State(A.IDLE, "ja", 0, None, None, None, 0), log)

    def started(self, session=False): self._record("automation.started", *((True,) if session else ()))
    def activated(self): self._record("automation.activated")
    def language_changed(self, language): self._record("automation.language_changed", language)
    def recheck(self): self._record("automation.recheck")
    def sync_now(self, then=None): self._record("automation.sync_now", then)
    def session_began(self, force): self._record("automation.session_began", force)
    def before_generate(self): self._record("automation.before_generate")
    def decks_changed(self): self._record("automation.decks_changed")
    def update_cancelled(self): self._record("automation.update_cancelled")
    def close(self): self._record("automation.close")


class FakeChores(_Duty):
    def __init__(self, log):
        super().__init__(C.State(None, None, 0), log)

    def on_indexed(self, cb): self.indexed = cb
    def started(self): self._record("chores.started")
    def activated(self): self._record("chores.activated")
    def language_changed(self, language): self._record("chores.language_changed", language)
    def koe_changed(self): self._record("chores.koe_changed")
    def close(self, store=True):            # as the real one: the store's close trigger too, unless store=False
        self._record("chores.close", store)
        if store:
            self.close_store()

    def close_store(self): self._record("chores.close_store")
    def halt(self): self._record("chores.halt")
    def halt(self): self._record("chores.halt")


class QuietReader:
    """No command-line events file: only the duties' failures reach the bar."""

    def changed(self):
        return False

    def newest_to_show(self):
        return None


def set_up(services):
    """A profile whose setup is finished (W3.5 part 3): `start_duties` opens no setup wizard over the bar under test
    (the wizard's own mount: tests/qt/test_shell_hookups.py)."""
    services.settings.set({"onboarding_completed": True, "setup_seen": "3.0"})


class World:
    def __init__(self, qapp, logs_folder=None, automation=None):
        self.log = []
        self.updates = FakeUpdates(self.log)
        self.controller = FakeController(self.log)
        self.automation = automation or FakeAutomation(self.log)
        self.chores = FakeChores(self.log)
        self.registry = JobRegistry()
        self.status = StatusService(self.registry, reader=QuietReader(), logs_folder=logs_folder)
        self.services = shell.Services(registry=self.registry, status=self.status, controller=self.controller,
                                       updates=self.updates, automation=self.automation, chores=self.chores)
        set_up(self.services)
        self.win = shell.open_window(qapp, self.services)
        self.win.show()
        QApplication.processEvents()
        assert logos_in(self.win.phase)                 # the strip finished opening before any test reads its paint
        self.d = self.win.duties

    def start(self):
        self.win.start_duties()
        assert wait_until(lambda: self.services.started and "chores.started" in self.log)

    def close(self):
        self.win.close()
        self.services.shutdown(0.5)


@pytest.fixture
def world(qapp, tmp_path):
    w = World(qapp, logs_folder=str(tmp_path / "logs"))
    yield w
    w.close()


# --- the header: Generate --------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("changes, text, look, enabled, bar, log", [
    (dict(state=G.IDLE), strings.GENERATE, "idle", True, False, False),
    (dict(state=G.CURRENT), strings.GENERATE_CURRENT, "current", True, False, False),
    (dict(state=G.STALE), strings.GENERATE, "stale", True, False, False),
    (dict(state=G.QUEUED, message="Waiting for another Generate to finish"), strings.GENERATE_QUEUED, "busy", True,
     False, False),
    (dict(state=G.RUNNING, step="Counting words", done=1, total=2), "Generating… 30 %", "busy", True, True, False),
    (dict(state=G.RUNNING, step="Writing your list"), "Generating… 60 %", "busy", False, True, False),
    (dict(state=G.CANCELLING, message="Stopping before your list is written"), strings.GENERATE_STOPPING, "busy",
     False, False, False),
    (dict(state=G.FAILED, message="Generate stopped (exit code 1).", log_path="gen.log"), strings.GENERATE_FAILED,
     "failed", True, False, True),
])
def test_header_generate_shows_each_state(world, changes, text, look, enabled, bar, log):
    # W3.1a: Generate lives in the level ▾'s pop; its share while it runs is the header's hairline (no bar of its own)
    world.win._d29_asked += 1                            # D29 off: the press-asking looks (L2's calm *soon*: its own test)
    world.win._d29 = False
    world.controller.push(**changes)
    g = world.d.generate
    assert wait_until(lambda: g.button.text() == text)
    assert g.button.property("look") == look
    assert g.button.isEnabled() == enabled
    assert (world.win.progress.share is not None) == bar
    if bar:
        assert world.win.progress.share == g.percent and text.endswith(f"{g.percent} %")
    assert (not g.log_button.isHidden()) == log
    assert g.button.toolTip()


def test_header_holds_the_level_help_and_the_journey_and_the_pop_holds_generate(world):
    """W3.1a (the RUNBOOK's *Level ▾*): the header holds the level ▾ and ?, no Generate of its own; Generate moved into
    the ▾'s pop (W3.1b fills the rest of it). a9.1 (Sonic: "Anything redundant we don't want"): the pop's *Open your
    journey ↗* went — the header's *Journey ↗* is the one way in."""
    header = world.win.header
    in_header = header.findChildren(QAbstractButton)
    assert world.d.level in in_header and world.d.help in in_header and world.d.journey_button in in_header
    assert world.d.generate.button not in in_header and not hasattr(world.d, "journey")
    pop = world.d.pop
    assert world.d.generate.isAncestorOf(world.d.generate.button) and pop.isAncestorOf(world.d.generate)
    links = [b for b in pop.findChildren(QAbstractButton) if "journey" in b.text().lower()]
    assert links == [] and not pop.isAncestorOf(world.d.journey_dot)
    assert header.isAncestorOf(world.d.journey_dot)                  # its dot beside *Journey ↗* (review S5)


def test_header_help_opens_the_online_guide_the_tk_dashboard_opens_too(world, monkeypatch):
    """IK-24 (RUNBOOK row 4: ? with *Online guide*, the browser's link): one constant, `path_utils.GUIDE_URL`, read
    by both windows — the Tk dashboard's Help › Tutorial and this ?; the browser opens on a worker."""
    import webbrowser
    from app import path_utils
    opened = []
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append((url, threading.current_thread())))
    help_button = world.d.help
    assert help_button.menu() is None and help_button.toolTip()      # a9.1: one item, so a button — no menu
    help_button.click()
    card = world.win._help_card                                       # help cards (HC-4): this screen's card first,
    assert card.isVisible() and card.card_id == "current"           # ... the online guide its foot's last line
    card.guide.click()
    assert wait_until(lambda: opened)
    assert opened[0][0] == path_utils.GUIDE_URL and opened[0][1] is not threading.main_thread()
    from app import main as tk_dashboard
    tk_dashboard.MasterDashboardApp.open_tutorial(None)
    assert opened[-1][0] == path_utils.GUIDE_URL


def test_header_click_during_an_automatic_generate_is_the_users_own_run(world):
    """IK-20 (the Tk `run_analyzer`: a press while a quiet run goes is the user's Generate, never a cancel of it): the
    click asks the controller for the user's run, which takes the automatic one's place — even once it writes."""
    button = world.d.generate.button
    world.controller.push(state=G.RUNNING, step="Picking sentences", done=3, total=10, quiet=True)
    assert wait_until(lambda: button.text().startswith("Generating…"))
    assert button.isEnabled()
    button.click()
    assert wait_until(lambda: world.controller.called("controller.request"))
    assert world.controller.called("controller.request")[0][1:] == ("ja", False)
    world.controller.push(state=G.RUNNING, step="Writing your list", done=None, total=None, quiet=True)
    assert wait_until(lambda: button.text() == "Generating… 60 %")
    assert button.isEnabled()
    button.click()
    assert wait_until(lambda: len(world.controller.called("controller.request")) == 2)
    assert not world.controller.called("controller.cancel")


def test_header_generate_sets_up_the_language_folders_first(world, monkeypatch):
    """IK-21 (`run_analyzer`: `ensure_data_setup(language)` before every Generate — the tier folders, the word lists,
    the 30-day .trash clean-up): on the worker, before the controller's run."""
    from app import path_utils
    monkeypatch.setattr(path_utils, "ensure_data_setup", lambda language=None: (
        world.log.append(("ensure_data_setup", language, threading.current_thread() is threading.main_thread()))))
    world.d.generate.button.click()
    assert wait_until(lambda: world.controller.called("controller.request"))
    assert ("ensure_data_setup", "ja", False) in world.log
    assert world.log.index(("ensure_data_setup", "ja", False)) < world.log.index("controller.request")


def test_header_generate_click_runs_through_the_controller(world):
    world.win._d29_asked += 1                            # D29 off (FRICTION-WINDOW L2: only then the stale glow)
    world.win._d29 = False
    world.controller.push(state=G.STALE)
    assert wait_until(lambda: world.d.generate.button.property("look") == "stale")
    world.d.generate.button.click()
    assert wait_until(lambda: world.controller.called("controller.request"))
    assert world.controller.called("controller.request")[0][1:] == ("ja", False)      # the user's: not quiet
    assert world.log.index("automation.before_generate") < world.log.index("controller.request")   # the backlog read
    assert world.controller.threads["controller.request"] is not threading.main_thread()


def test_header_click_while_running_cancels_but_never_once_writing(world):
    world.controller.push(state=G.RUNNING, step="Picking sentences", done=3, total=10)
    button = world.d.generate.button
    assert wait_until(lambda: button.text().startswith("Generating…"))
    button.click()
    assert wait_until(lambda: world.controller.called("controller.cancel"))
    assert not world.controller.called("controller.request")
    world.controller.push(state=G.RUNNING, step="Writing your list", done=None, total=None)
    assert wait_until(lambda: not button.isEnabled())
    button.click()                                       # disabled: nothing asked
    QTest.qWait(50)                                      # window: a cancel would be asked by now
    assert len(world.controller.called("controller.cancel")) == 1
    world.controller.push(state=G.QUEUED)                # still waiting its turn: a click drops it
    assert wait_until(lambda: button.isEnabled() and button.text() == strings.GENERATE_QUEUED)
    button.click()
    assert wait_until(lambda: len(world.controller.called("controller.cancel")) == 2)


def test_header_a_failed_generate_reaches_the_bar_and_needs_you_and_opens_its_log(world, monkeypatch):
    # E10, IK-7: `failed` on the button with *Open the log*, the bar's failure line, a Needs you entry — never a box.
    opened = []
    monkeypatch.setattr(os, "startfile", lambda path: opened.append((path, threading.current_thread())),
                        raising=False)
    world.controller.push(state=G.FAILED, message="Generate stopped (exit code 1).", log_path="C:/logs/gen.log")
    assert wait_until(lambda: world.win.bar_failure.isVisibleTo(world.win))
    assert "Generate stopped (exit code 1)." in world.win.bar_failure.full()
    assert wait_until(lambda: not world.win.tab_buttons["needs"].isHidden())
    assert world.win.tab_buttons["needs"].count == 1
    world.d.generate.log_button.click()
    if os.name == "nt":
        assert wait_until(lambda: opened)
        assert opened[0][0] == "C:/logs/gen.log" and opened[0][1] is not threading.main_thread()


def test_header_the_journey_waits_for_a_journey_and_opens_on_a_worker(world, monkeypatch):
    """The journey is looked for where the generator writes it (`static_html_generator.OUTPUT_FILE`), by name, without
    importing the generator (the start-light fix: its pandas → numpy cost every start ~0.6 s and a few hundred MB)."""
    from app import path_utils, static_html_generator
    assert os.path.basename(static_html_generator.OUTPUT_FILE) == shell.JOURNEY_FILE
    assert os.path.basename(os.path.dirname(static_html_generator.OUTPUT_FILE)) == "results"   # (its root: per process)
    results = path_utils.get_user_file("results")              # under this test's root
    os.makedirs(results, exist_ok=True)
    report = pathlib.Path(results) / shell.JOURNEY_FILE
    opened = []
    monkeypatch.setattr(static_html_generator, "open_report",
                        lambda app_mode=False, file=None, item=None: opened.append((app_mode, threading.current_thread())) or True)
    world.start()
    journey = world.d.journey_button
    QTest.qWait(50)                                      # window: no journey file, so nothing may enable it
    assert not journey.isEnabled() and journey.toolTip() in (strings.JOURNEY_NONE_TIP, strings.JOURNEY_NONE_TIP_AUTO)   # (D29: UX 6)
    assert journey.isHidden()                            # W3.1a: in the header only while there is one to open
    report.write_text("<html></html>", encoding="utf-8")
    world.controller.push(state=G.RUNNING, step="Writing the journey")
    world.controller.push(state=G.CURRENT)               # a run ended: the journey is looked for again
    assert wait_until(lambda: journey.isEnabled())
    assert journey.toolTip() == strings.JOURNEY_TIP and not journey.isHidden()
    journey.click()
    assert wait_until(lambda: opened)
    assert opened[0][0] is False and opened[0][1] is not threading.main_thread()


def test_header_start_asks_the_journey_and_starts_every_duty_once(world):
    world.start()
    world.win.start_duties()                             # a second first frame: nothing twice
    QTest.qWait(50)                                      # window: a second start would be logged by now
    for name in ("controller.check", "updates.begin", "automation.started", "chores.started"):
        assert world.log.count(name) == 1, name


# --- the update ---------------------------------------------------------------------------------------------------- #
def _offer(world, **more):
    offer = dict(state=U.AVAILABLE, version="99.0", cls="APP", body="A quick in-app update.",
                 notes_url="https://example.invalid/notes")
    offer.update(more)
    return world.updates.push(**offer)


def test_update_mark_says_ready_and_a_click_opens_the_sheet(world):
    mark = world.d.update_mark
    assert mark.isHidden()
    _offer(world)
    assert wait_until(lambda: mark.text() == strings.UPDATE_READY)
    assert "99.0" in mark.toolTip()
    sheet = world.d.sheet
    assert not sheet.isVisible()
    mark.click()
    assert wait_until(lambda: sheet.isVisible())
    assert "99.0" in sheet.title.text() and sheet.body.text() == "A quick in-app update."
    assert sheet.buttons["start"].isVisibleTo(sheet) and not sheet.buttons["download"].isVisibleTo(sheet)
    world.updates.push(state=U.WAITING, programs=(U.Program(1, "Content Manager", True),))
    assert wait_until(lambda: mark.text() == strings.UPDATE_WAITS_FOR.format(name="Content Manager"))


def test_update_waiting_on_ankis_reorder_says_what_it_waits_for_never_restart(world):
    """A Send report (2026-11-18): the download was in, the update waited for Anki's re-order (wait-only, no Stop), and
    the bar's chip read *Restart to update* — a press opened the sheet and restarted nothing, so it looked dead. The
    chip says what it waits for; a press shows the sheet saying Surasura restarts by itself once that finishes; with
    nothing left to wait for it reads *Restarting to update…*."""
    from app import updater
    mark, sheet = world.d.update_mark, world.d.sheet
    _offer(world)
    world.updates.push(state=U.WAITING, programs=(U.Program(7, updater.REPLAN_ROW, False),))
    assert wait_until(lambda: mark.text() == strings.UPDATE_WAITS_FOR.format(name="Re-ordering Anki's new cards"))
    assert "Restart" not in mark.text() and "99.0" in mark.toolTip()
    mark.click()
    assert wait_until(lambda: sheet.isVisible())
    assert sheet.body.text() == strings.UPDATE_WAITING_LINE and "restarts by itself" in sheet.body.text()
    names = [label.text() for row in sheet.program_rows for label in row.findChildren(QLabel)]
    assert names == [updater.REPLAN_ROW]
    assert not sheet.buttons["stop-all"].isVisibleTo(sheet), "a write to Anki is waited for, never stopped"
    assert sheet.buttons["cancel"].isVisibleTo(sheet)
    world.updates.push(state=U.WAITING, programs=())
    assert wait_until(lambda: mark.text() == strings.UPDATE_HANDING)
    world.updates.push(state=U.READY, programs=())
    assert wait_until(lambda: mark.text() == strings.UPDATE_HANDING)


def test_back_says_going_back_to_its_version_in_the_chip_and_the_sheet_never_downloading(world):
    """BETA-CHANNEL's ↩ Back (no download: the kept version's files are checked): the chip and the sheet say *going
    back to v…* at each step — its title, its progress, its wait for running jobs — never *Downloading the update* or
    *restarts to install*, which would read as a new version coming in."""
    mark, sheet = world.d.update_mark, world.d.sheet
    world.updates.push(state=U.DOWNLOADING, version="3.0.29", cls="BACK", back=True, done=40, total=100)
    assert wait_until(lambda: mark.text() == strings.UPDATE_BACK_MARK.format(pct=40))
    world.updates.push(state=U.DOWNLOADING, version="3.0.29", cls="BACK", back=True, done=None, total=None)
    assert wait_until(lambda: mark.text() == strings.UPDATE_BACK_MARK_NO_PCT)
    mark.click()
    assert wait_until(lambda: sheet.isVisible())
    assert sheet.title.text() == strings.UPDATE_BACK_TITLE.format(version="3.0.29")
    assert sheet.body.text() == strings.UPDATE_BACK_LINE_NO_PCT.format(version="3.0.29")
    world.updates.push(state=U.DOWNLOADING, version="3.0.29", cls="BACK", back=True, done=3, total=4)
    assert wait_until(lambda: sheet.body.text() == strings.UPDATE_BACK_LINE.format(pct=75, version="3.0.29"))
    world.updates.push(state=U.WAITING, version="3.0.29", cls="BACK", back=True,
                       programs=(U.Program(1, "Content Manager", True),))
    assert wait_until(lambda: sheet.body.text() == strings.UPDATE_BACK_WAITING_LINE.format(version="3.0.29"))
    assert mark.toolTip() == strings.UPDATE_BACK_MARK_WAIT_TIP.format(version="3.0.29")
    for said in (mark.text(), mark.toolTip(), sheet.title.text(), sheet.body.text()):
        assert "download" not in said.lower() and "install" not in said.lower()


def test_a_download_the_connection_let_down_offers_try_again_and_the_releases_page(world):
    """A Send report (2026-11-18): after WinError 10060 the sheet said nothing but the raw error. The release stays on
    offer: the sheet says what happened in words, its main button reads *Try again* (the same *Update now*), *Download*
    opens the releases page beside it; a new offer reads *Update now* again."""
    sheet = world.d.sheet
    _offer(world, message=U.OFFLINE, retry=True)
    assert wait_until(lambda: not world.d.update_mark.isHidden())
    world.win.open_update_sheet()
    assert wait_until(lambda: sheet.isVisible())
    start = sheet.buttons["start"]
    assert start.text() == strings.UPDATE_TRY_AGAIN and start.accessibleName() == strings.UPDATE_TRY_AGAIN
    assert start.isVisibleTo(sheet) and sheet.buttons["download"].isVisibleTo(sheet)
    assert sheet.message.text() == U.OFFLINE and sheet.message.isVisibleTo(sheet)
    card_start = [b for b in world.d.cards.findChildren(QPushButton) if b.property("action") == "start"]
    assert [b.text() for b in card_start] == [strings.UPDATE_TRY_AGAIN], "Needs you's offer card says the same"
    start.click()
    assert wait_until(lambda: world.updates.called("updates.start"))
    sheet.buttons["download"].click()
    assert wait_until(lambda: world.updates.called("updates.open_download"))
    _offer(world, message=None, retry=False)
    assert wait_until(lambda: start.text() == strings.UPDATE_NOW)
    assert not sheet.buttons["download"].isVisibleTo(sheet)


def test_update_sheet_buttons_call_the_service(world):
    _offer(world)
    assert wait_until(lambda: not world.d.update_mark.isHidden())
    sheet = world.d.sheet
    world.win.open_update_sheet()
    sheet.buttons["notes"].click()
    sheet.buttons["start"].click()
    assert wait_until(lambda: world.updates.called("updates.start") and world.updates.called("updates.open_download"))
    sheet.buttons["later"].click()                       # Later: closed, nothing cancelled
    assert wait_until(lambda: not sheet.isVisible())
    assert not world.updates.called("updates.cancel")
    world.win.open_update_sheet()
    sheet.buttons["skip"].click()
    assert wait_until(lambda: world.updates.called("updates.skip"))
    assert world.updates.called("updates.skip")[0] == ("updates.skip", None) and not sheet.isVisible()
    _offer(world, cls="FULL")                            # a manual release: Download, not Update now
    assert wait_until(lambda: sheet.buttons["download"].isVisibleTo(sheet))
    assert not sheet.buttons["start"].isVisibleTo(sheet)


def test_update_skip_writes_only_skipped_version(qapp, monkeypatch):
    """With the real update service: the sheet's *Skip this version* sends `skipped_version` alone to the settings
    service (the Tk `_skip_update`), never the whole file."""
    from app import update_checker, updater
    from app.update_checker import UpdateInfo
    monkeypatch.delenv("SURASURA_NO_UPDATE_CHECK", raising=False)
    monkeypatch.setattr(update_checker, "get_update_info", lambda *a, **k: UpdateInfo(
        version="99.0", update_type="app", runtime_baseline="0.0", sha256="a" * 64,
        app_package_url="https://example.invalid/app.zip", notes_url="https://example.invalid/notes"))
    monkeypatch.setattr(updater, "can_auto_apply", lambda info=None: True)
    log = []
    registry = JobRegistry()
    services = shell.Services(registry=registry, status=StatusService(registry, reader=QuietReader()),
                              controller=FakeController(log), automation=FakeAutomation(log), chores=FakeChores(log))
    services.updates = U.UpdateService(services.settings, registry, on_quit=lambda: None)
    services._provide()
    written = []
    real_set = services.settings.set
    monkeypatch.setattr(services.settings, "set", lambda changes, **kw: (written.append(dict(changes)),
                                                                         real_set(changes, **kw)))
    win = shell.open_window(qapp, services)
    win.show()
    try:
        assert services.updates.check(now=True)
        assert wait_until(lambda: win.duties.update_mark.text() == strings.UPDATE_READY)
        win.open_update_sheet()
        win.duties.sheet.buttons["skip"].click()
        assert wait_until(lambda: written)
        assert written == [{"skipped_version": "99.0"}]
        assert wait_until(lambda: win.duties.update_mark.isHidden())
    finally:
        win.close()
        services.shutdown(0.5)


def test_update_esc_while_waiting_only_hides_the_sheet_and_the_wait_list_repaints_only_when_it_changes(world):
    programs = (U.Program(41, "Content Manager", True), U.Program("Anki sync", "Anki sync", False))
    _offer(world)
    world.updates.push(state=U.WAITING, programs=programs)
    sheet = world.d.sheet
    assert wait_until(lambda: world.d.update_mark.text() == strings.UPDATE_WAITS_FOR_MANY.format(count=2))
    world.win.open_update_sheet()
    assert wait_until(lambda: sheet.isVisible())
    stops = [b for b in sheet.findChildren(QPushButton) if b.text() == strings.UPDATE_STOP and b.isVisibleTo(sheet)]
    assert len(stops) == 1                               # the sync is waited for, never stopped
    assert sheet.buttons["stop-all"].isVisibleTo(sheet) and sheet.buttons["cancel"].isVisibleTo(sheet)
    rows, paints = list(sheet.program_rows), sheet.paints
    world.updates.push(state=U.WAITING, programs=programs)       # the same list again (a poll): nothing repainted
    QTest.qWait(30)                                      # window: a repaint would be delivered by now
    assert sheet.paints == paints and sheet.program_rows == rows
    stops[0].click()
    assert wait_until(lambda: world.updates.called("updates.stop"))
    assert world.updates.called("updates.stop")[0] == ("updates.stop", 41)
    sheet.buttons["stop-all"].click()
    assert wait_until(lambda: ("updates.stop", None) in world.updates.calls)
    # Kantan-T (Sonic 2026-11-18, replacing IK-2): Esc while it waits only hides the sheet — the update waits on, the
    # bar's chip still says what it waits for, and the sheet opens again on the chip as it was
    QTest.keyClick(world.win, Qt.Key.Key_Escape)
    assert wait_until(lambda: not sheet.isVisible())
    assert not wait_until(lambda: world.updates.called("updates.cancel"), 0.1)          # (a cancel would come by now)
    assert not world.automation.called("automation.update_cancelled")
    assert not world.d.update_mark.isHidden()
    assert world.d.update_mark.text() == strings.UPDATE_WAITS_FOR_MANY.format(count=2)
    world.d.update_mark.click()
    assert wait_until(lambda: sheet.isVisible()) and sheet.buttons["cancel"].isVisibleTo(sheet)
    sheet.buttons["cancel"].click()                              # *Cancel* cancels
    assert wait_until(lambda: world.updates.called("updates.cancel"))
    assert not sheet.isVisible()
    assert wait_until(lambda: world.automation.called("automation.update_cancelled"))   # a held Generate asks again


def test_update_closing_the_sheet_while_downloading_leaves_the_download_going_on_in_the_chip(world):
    """Kantan-T (Sonic 2026-11-18, replacing IK-2): the sheet's own close (Esc, Back, a click outside) only hides it —
    the download goes on, the chip shows its progress as it moves, the sheet opens again on the chip at that progress;
    *Cancel* there cancels. The window's own close still cancels (`updates.quit`, the quit tests above)."""
    _offer(world)
    world.updates.push(state=U.DOWNLOADING, done=3, total=20)
    sheet = world.d.sheet
    mark = world.d.update_mark
    assert wait_until(lambda: mark.text() == strings.UPDATE_DOWNLOADING.format(pct=15))
    world.win.open_update_sheet()
    assert wait_until(lambda: sheet.isVisible()) and sheet.progress.isVisibleTo(sheet)
    sheet.close()                                                 # the router's close (Esc / Back / outside)
    assert wait_until(lambda: not sheet.isVisible())
    assert not wait_until(lambda: world.updates.called("updates.cancel"), 0.1)          # (a cancel would come by now)
    world.updates.push(state=U.DOWNLOADING, done=10, total=20)    # it goes on with the sheet closed
    assert wait_until(lambda: mark.text() == strings.UPDATE_DOWNLOADING.format(pct=50)) and not mark.isHidden()
    mark.click()
    assert wait_until(lambda: sheet.isVisible()) and sheet.progress.value() == 50
    sheet.buttons["cancel"].click()
    assert wait_until(lambda: world.updates.called("updates.cancel")) and not sheet.isVisible()


def test_update_chip_has_no_cross_while_an_update_runs_so_a_hidden_sheet_can_always_come_back(world):
    """Kantan-T (PROVISIONAL): with the sheet only hidden, the chip is the way back to *Cancel* and *Stop it* — its ✕
    (*Later* for this run) shows with an offer only, never while the update downloads or waits."""
    cross = world.d.update_cross
    _offer(world)
    assert wait_until(lambda: not world.d.update_mark.isHidden()) and not cross.isHidden()     # an offer: *Later* ✕
    world.updates.push(state=U.DOWNLOADING, done=1, total=20)
    assert wait_until(lambda: world.d.update_mark.text() == strings.UPDATE_DOWNLOADING.format(pct=5))
    assert cross.isHidden() and not world.d.update_mark.isHidden()
    world.updates.push(state=U.WAITING, programs=(U.Program(41, "Content Manager", True),))
    assert wait_until(lambda: world.d.update_mark.text() == strings.UPDATE_WAITS_FOR.format(name="Content Manager"))
    assert cross.isHidden() and not world.d.update_mark.isHidden()


def test_update_a_critical_release_opens_the_sheet_once(world):
    _offer(world, critical=True, open_now=True)
    sheet = world.d.sheet
    assert wait_until(lambda: sheet.isVisible())
    assert "important" in sheet.title.text()
    sheet.close()                                        # Later / Esc: an offer is only closed
    assert not world.updates.called("updates.cancel")
    _offer(world, critical=True, open_now=False)         # asked again later: the service says it surfaced already
    QTest.qWait(50)                                      # window: the sheet may not open again
    assert not sheet.isVisible()


def test_update_needs_you_cards_and_their_actions(world, monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(os, "startfile", lambda path: opened.append(path), raising=False)
    (tmp_path / "logs").mkdir()
    world.status.refresh()                               # the logs folder known to the bar
    _offer(world)
    cards = world.d.cards
    assert wait_until(lambda: len(cards.cards) == 1)
    assert not world.win.tab_buttons["needs"].isHidden()
    assert world.win.tab_buttons["needs"].count == 0     # an offer is listed, never counted (the mark says it)
    buttons = {b.text(): b for b in cards.findChildren(QPushButton)}
    buttons[strings.UPDATE_NOW].click()
    assert wait_until(lambda: world.updates.called("updates.start"))
    failure = U.Failure("The automatic update didn't finish (exit code 3).", 0.0, False, "99.0", "report.txt")
    world.updates.push(state=U.FAILED, message=failure.text, version="99.0", needs_you=(failure,))
    assert wait_until(lambda: len(cards.cards) == 1
                      and cards.cards[0].findChildren(QPushButton)[0].text() == strings.UPDATE_SKIP)
    assert not cards.isHidden()
    assert wait_until(lambda: world.win.tab_buttons["needs"].count == 1)
    assert wait_until(lambda: "didn't finish" in world.win.bar_failure.full())     # the bar's failure line too
    buttons = {b.text(): b for b in cards.cards[0].findChildren(QPushButton)}
    buttons[strings.UPDATE_SKIP].click()
    assert wait_until(lambda: ("updates.skip", "99.0") in world.updates.calls)
    buttons[strings.BAR_LOGS].click()
    if os.name == "nt":
        assert wait_until(lambda: opened == [str(tmp_path / "logs")])
    world.win.show_tab("needs")                          # looked at: it stops counting (P1.2-1)
    assert wait_until(lambda: world.updates.called("updates.mark_seen"))


# --- the bottom bar's marks ---------------------------------------------------------------------------------------- #
def test_bar_marks_show_the_automation_state_and_repaint_only_on_change(world):
    # W3.1a: the emerald — lit while Anki answers, dark when off / closed / failed, the words saying which in its
    # hover (*Anki* alone while no backlog has been saved: W31A-2's *N waiting* is tested below)
    d = world.d
    assert wait_until(lambda: d.anki.key == "off" and not d.anki.isHidden())     # anki_sync_auto off by default
    assert not d.anki.lit and strings.BAR_ANKI["off"] in d.anki.toolTip() and d.anki.text() == strings.FOOT_ANKI
    world.services.settings.set({"anki_sync_auto": True}, now=True)
    assert wait_until(lambda: d.anki.isHidden())                                  # on, nothing synced yet
    world.automation.push(sync=A.SYNCING)
    assert wait_until(lambda: d.anki.key == "syncing" and d.anki.lit)
    assert strings.BAR_ANKI["syncing"] in d.anki.toolTip()
    world.automation.push(sync=A.SYNCED, added=6, moved=3, known=12345)
    assert wait_until(lambda: d.known.text() == "12,345 known" and d.anki.key == "synced" and d.anki.lit)
    assert strings.BAR_ANKI_TIP["synced-moved"].format(moved="+3 words") in d.anki.toolTip()
    # read with Anki closed (app/torii.py): the bar says closed as ever, the count's hover says as of when
    assert strings.BAR_KNOWN_TIP in d.known.toolTip() and "as of" not in d.known.toolTip()
    at = time.mktime((2026, 12, 27, 21, 5, 0, 0, 0, -1))
    world.automation.push(sync=A.CLOSED, known=12348, read_at=("ja", at))
    assert wait_until(lambda: "as of 27 Dec 2026, 21:05" in d.known.toolTip()) and d.anki.key == "anki-closed"
    assert strings.BAR_ANKI_TIP["anki-closed-read"] in d.anki.toolTip(), "the sync didn't wait: only the re-order does"
    assert strings.BAR_ANKI_TIP["anki-closed"] not in d.anki.toolTip()
    world.automation.push(read_at=("zh", at))                                     # another library's: not this count's
    assert wait_until(lambda: "as of" not in d.known.toolTip())
    assert strings.BAR_ANKI_TIP["anki-closed"] in d.anki.toolTip()
    world.automation.push(sync=A.SYNCED, known=12345, read_at=None)
    assert wait_until(lambda: d.known.text() == "12,345 known" and d.anki.key == "synced")
    painted = (d.paints[d.known], d.paints[d.anki])
    world.automation.push(junban="順: placed 20 cards")                         # nothing the marks show changed
    QTest.qWait(30)                                      # window: a repaint would be delivered by now
    assert (d.paints[d.known], d.paints[d.anki]) == painted
    world.automation.push(sync=A.CLOSED, message="Anki is closed")
    assert wait_until(lambda: d.anki.key == "anki-closed" and not d.anki.lit)    # the dark emerald, its hover says so
    assert "Anki closed — work waits" in d.anki.toolTip()
    assert d.paints[d.known] == painted[0]                                        # the count didn't move: not repainted


@pytest.mark.parametrize("why, opens, says", [
    (None, False, None), ("running", False, strings.FOOT_KNOWN_REFUSED["running"]), ("no-decks", True, None),
    ("never-synced", True, None), ("update-staged", False, strings.FOOT_KNOWN_REFUSED["update-staged"]),
])
def test_a_click_on_the_known_count_syncs_now_or_opens_the_anki_window(world, monkeypatch, why, opens, says):
    """Q30: one click is one `sync_now` (the automation's one sync path); the answer comes back on the window's thread —
    no decks chosen yet, or the first sync not made, opens the Anki window instead; a sync started opens nothing; a
    refused one (AD-6: an update staged, one running already) says why in the bar, never nothing."""
    from app.qt import windows
    opened = []
    monkeypatch.setattr(windows, "launch", lambda shell, op: opened.append(op.name))
    world.start()
    world.automation.push(sync=A.SYNCED, added=0, known=12345)
    d = world.d
    assert wait_until(lambda: not d.known.isHidden())
    QTest.mouseClick(d.known, Qt.MouseButton.LeftButton)
    asks = world.automation.called("automation.sync_now")
    assert len(asks) == 1
    then = asks[0][1]
    t = threading.Thread(target=then, args=(why,))           # the automation's worker answers
    t.start()
    t.join()
    if opens:
        assert wait_until(lambda: opened == ["anki"])
    else:
        assert wait_until(lambda: world.win._known_answered)       # the answer is in: it opened nothing
        assert opened == []
    if says is not None:
        assert wait_until(lambda: world.win.bar_line.full() == says)
    else:
        assert world.win.bar_line.full() not in strings.FOOT_KNOWN_REFUSED.values()


def test_a_click_on_the_known_count_lights_its_hairline_at_once_fills_it_as_the_sync_goes_and_nothing_moves(world):
    """Round 8 row 45, round 2 (Sonic: "the underline glow the surasura colors as it goes, so a bar that fills up until
    it's done"): the count is the bar's button that starts work — a click lights its own hairline, painted before the
    sync is asked for (no arc, no words, never greyed); the iris fills it to the sync job's share when the registry has
    one, glints along it while none is known, and the milestone's share is back when that job ends; a click meanwhile
    asks nothing; the count and its neighbour never move. Red first: the trial showed an arc in a slot at its left
    (the count wider by that slot) and nothing on the hairline."""
    from tests.qt.test_press import Paints
    world.start()
    world.automation.push(sync=A.SYNCED, added=0, known=12345)
    d, win = world.d, world.win
    assert wait_until(lambda: not d.known.isHidden())
    QApplication.processEvents()
    rest = (d.known.geometry(), d.anki.geometry())
    assert d.known.width() == d.known.sizeHint().width() or d.known.sizeHint().width() < 140    # no slot kept
    paints = Paints(d.known)
    asked = []
    automation = win.services.automation
    real = automation.sync_now

    def sync_now(then=None):
        asked.append((d.known.working, paints.n))
        real(then=then)
    automation.sync_now = sync_now
    QTest.mouseClick(d.known, Qt.MouseButton.LeftButton)
    assert asked == [(True, asked[0][1])] and asked[0][1] >= 1      # lit and painted before the sync was asked for
    assert d.known.findChildren(QAbstractButton) == [] and d.known.isEnabled()
    assert (d.known.geometry(), d.anki.geometry()) == rest            # nothing moved
    then = world.automation.called("automation.sync_now")[0][1]
    job = world.registry.record("anki-sync", "Updating known words from Anki")      # the sync's own job runs
    t = threading.Thread(target=then, args=(None,))                    # the automation's worker: it started
    t.start()
    t.join()
    assert wait_until(lambda: win._known_answered)                     # the answer is in
    assert d.known.working and d.known.work_share is None             # no share known: the glint along it
    job.progress("Reading your decks", 3, 12)
    assert wait_until(lambda: d.known.work_share == 25.0)             # the registry's share: the iris fills to it
    QTest.mouseClick(d.known, Qt.MouseButton.LeftButton)
    assert len(asked) == 1                                            # a click meanwhile asks nothing
    job.finish(ok=True)
    assert wait_until(lambda: not d.known.working)                    # the sync ended: the milestone's hairline again
    assert (d.known.geometry(), d.anki.geometry()) == rest
    QTest.mouseClick(d.known, Qt.MouseButton.LeftButton)              # and a click asks again, with a refusal at once
    assert len(asked) == 2
    t = threading.Thread(target=world.automation.called("automation.sync_now")[1][1], args=("update-staged",))
    t.start()
    t.join()
    assert wait_until(lambda: not d.known.working and
                      win.bar_line.full() == strings.FOOT_KNOWN_REFUSED["update-staged"])


def test_a_known_count_click_whose_sync_couldnt_be_asked_for_ends_its_press_says_why_and_asks_again(world):
    """Round 8 (A-2): a sync that raised as it was asked for never answered, so the count's press (its arc then, its lit
    underline since round 2) showed and the hairline ran all session, and every later click asked nothing. Every press
    reaches done or failed: "failed" ends it, the bar says why, and the next click asks again. Red first: no line, the
    press kept showing."""
    from app.qt import press as qpress
    from app.services import press as press_service
    world.start()
    world.automation.push(sync=A.SYNCED, added=0, known=12345)
    d, win = world.d, world.win
    assert wait_until(lambda: not d.known.isHidden())
    QTest.mouseClick(d.known, Qt.MouseButton.LeftButton)
    calls = world.automation.called("automation.sync_now")
    assert len(calls) == 1 and qpress.mark(d.known) is not None and d.known.working
    t = threading.Thread(target=calls[0][1], args=("failed",))         # the automation's worker: it couldn't ask
    t.start()
    t.join()
    assert wait_until(lambda: qpress.mark(d.known) is None and not d.known.working and
                      win.bar_line.full() == strings.FOOT_KNOWN_REFUSED["failed"])
    assert win.presses.find("known:sync").state == press_service.FAILED and not win.presses.any_live()
    QTest.mouseClick(d.known, Qt.MouseButton.LeftButton)
    assert len(world.automation.called("automation.sync_now")) == 2


def test_the_known_counts_hover_names_what_a_click_does_on_each_road(world):
    """IK-7: the page's known-words road, one rule — no decks for this language yet, a click opens the Anki window and
    the hover says so; decks chosen, a click syncs; a sync running (any live `anki-sync` job: the automatic one, a
    click's, the Anki window's *Sync now*) says that. The words are the screen reader's description too."""
    world.automation.push(sync=A.SYNCED, added=0, known=40)
    d = world.d
    assert wait_until(lambda: not d.known.isHidden())
    assert d.known.toolTip().endswith(strings.FOOT_KNOWN_CLICK_ANKI)
    assert d.known.accessibleDescription() == strings.FOOT_KNOWN_CLICK_ANKI
    world.services.settings.set({"anki_sync_decks": {"ja": ["日本語::アニメ"]}})
    assert wait_until(lambda: d.known.toolTip().endswith(strings.FOOT_KNOWN_CLICK))
    assert d.known.accessibleDescription() == strings.FOOT_KNOWN_CLICK
    world.services.settings.set({"anki_sync_decks": {"ja": ["日本語::アニメ"], "zh": []}, "target_language": "zh"})
    assert wait_until(lambda: d.known.toolTip().endswith(strings.FOOT_KNOWN_CLICK_ANKI))     # the language's own
    world.services.settings.set({"target_language": "ja"})
    assert wait_until(lambda: d.known.toolTip().endswith(strings.FOOT_KNOWN_CLICK))
    job = world.registry.record("anki-sync", "Updating known words from Anki")
    assert wait_until(lambda: d.known.toolTip().endswith(strings.FOOT_KNOWN_SYNCING))
    job.finish(ok=True)
    assert wait_until(lambda: d.known.toolTip().endswith(strings.FOOT_KNOWN_CLICK))


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_bar_known_count_from_a_real_known_words_file(qapp, lang):
    """The count the real automation service reads from the test root's KnownWord.json (Japanese and Chinese)."""
    from app import anki_sync
    h.seed_library(lang)
    log = []
    controller = FakeController(log)
    registry = JobRegistry()
    services = shell.Services(registry=registry, status=StatusService(registry, reader=QuietReader()))
    set_up(services)
    automation = A.Automation(registry, controller, services.settings, lang)
    world = None
    try:
        services.controller, services.updates, services.chores = controller, FakeUpdates(log), FakeChores(log)
        services.automation = automation
        win = shell.open_window(qapp, services)
        win.show()
        world = win
        expected = anki_sync.count_known(lang)
        assert expected > 0
        win.start_duties()
        assert wait_until(lambda: win.duties.known.text() == strings.BAR_KNOWN.format(n=expected))
    finally:
        if world is not None:
            world.close()
        services.shutdown(0.5)


def test_bar_level_chip_reads_the_band_and_automatic(world):
    world.services.settings.set({"logic.selection.band": "rare"}, now=True)
    world.start()
    level = world.d.level
    assert wait_until(lambda: level.text() == "Rare")
    world.services.settings.set({"logic.selection.auto": True}, now=True)
    assert wait_until(lambda: level.text().startswith("Auto"))      # no store yet: "Auto" until a Generate
    assert level.toolTip()


def test_bar_a_status_change_takes_under_4_ms_on_the_window_thread(world):
    # 07 §7.1: no GUI-thread step over 4 ms — painting a new state is a few label sets, never a read.
    win = world.win
    _offer(world)
    assert wait_until(lambda: not world.d.update_mark.isHidden())
    states = []
    for n in range(20):
        states.append(("auto", A.State(A.SYNCED, "ja", n, 1000 + n, None, None, n)))
        states.append(("gen", G.State(G.RUNNING, "Counting words", n, 20, None, None, 1, n)))
        states.append(("upd", world.updates.state()._replace(state=U.DOWNLOADING, done=n, total=20, seq=100 + n)))
    took = []
    for kind, state in states:
        t0 = time.perf_counter()
        {"auto": win._show_automation, "gen": win._show_generate, "upd": win._show_update}[kind](state)
        took.append((time.perf_counter() - t0) * 1000)
    took.sort()
    assert took[int(len(took) * 0.9)] < 4.0, took[-5:]


# --- W3.5 row 7: the re-order host's line, Connect's line, the AnkiWeb mark, the journey dot ----------------------- #
def _provide(world, **values):
    """The window's row-7 providers as stand-ins: each answers what `values` holds now (a test changes it), and the
    poll timer is stopped so only the test asks (a tick would ask Connect / AnkiWeb on the real clock)."""
    world.win._poll.stop()
    for name in values:
        world.status.providers[name] = (lambda n=name: values[n])
    return values


def _ask(world, *names):
    world.status.refresh_soon(*names)


def test_bar_replan_line_shows_the_hosts_lines_in_order_then_up_to_date_then_goes(world):
    """R7b: the host's passing line is said while the host gives it — *placing tomorrow's 20 cards…*, then *up to
    date* — and gone once it gives none (the host let go: D29 off, a language switch). Alpha 3: it is 順's hover's
    now-line (⇅ went), and a new line repaints no circle (S19)."""
    from app import replan_preview as rp
    from app.services import phase as P
    strip = world.win.phase
    hover = lambda: strip.hover_text(P.JUNBAN)                          # noqa: E731
    assert strings.PHASE_IDLE in hover()                                # no provider yet: nothing said
    values = _provide(world, replan=None)
    painted = None
    for line in ("Anki: placing tomorrow's 20 cards…", rp.UP_TO_DATE):
        values["replan"] = line
        _ask(world, "replan")
        assert wait_until(lambda: html.escape(line) in hover())
        QApplication.processEvents()
        painted = painted or dict(strip.paints)          # (from the first line on: the next moves words alone)
    assert strip.paints == painted
    values["replan"] = None
    _ask(world, "replan")
    assert wait_until(lambda: rp.UP_TO_DATE not in hover() and strings.PHASE_IDLE in hover())


@pytest.mark.parametrize("line", ["New content or settings: Generate runs first, then Anki is re-ordered",
                                  "順 is off — switch it on to re-order Anki as you move"])
def test_bar_replan_generate_first_and_stand_aside_lines_are_shown_as_the_host_says_them(world, line):
    """The plan is stale (Generate runs first), or the host stands aside (順 off): the line is said in the bar, whole
    in its tooltip and accessible description however narrow the bar is."""
    from app import replan_preview as rp
    assert line in (rp.GENERATE_FIRST, rp.JUNBAN_OFF)
    from app.services import phase as P
    _provide(world, replan=line)
    _ask(world, "replan")
    assert wait_until(lambda: html.escape(line) in world.win.phase.hover_text(P.JUNBAN))      # 順's hover, whole


def test_bar_replan_connects_line_repaints_only_on_a_new_stamp(world):
    """Gap 9 through B's provider (`status.connect_line`): Connect's record is read only when its stamp moved, and the
    bar's label repaints only when the line moved — a snapshot where only the AnkiWeb mark changed leaves it alone."""
    from app.services import status as status_service
    world.win._poll.stop()
    stamp, reads = ["s1"], []
    making = "Making cards 2 of 5 — ぼっち・ざ・ろっく！ 第3話 (audio)"

    def read(languages):
        reads.append(stamp[0])
        line = {"s1": "Up to date · 12 cards made today", "s2": making, "s3": making}[stamp[0]]
        return {"stamp": stamp[0], "languages": {"ja": {"line": line}}}
    world.status.providers["connect"] = status_service.connect_line(
        "ja", lambda: {"connect_enabled": True}, stamp=lambda languages: stamp[0], read=read)
    values = _provide(world, ankiweb="AnkiWeb: synced 18:42")
    from app.services import phase as P
    strip = world.win.phase
    said = lambda: strip._standing.get(P.MINER)                         # noqa: E731  (alpha 3: Anki Miner's hover)
    _ask(world)
    assert wait_until(lambda: said() == "Up to date · 12 cards made today")
    assert "Up to date · 12 cards made today" in strip.hover_text(P.MINER)
    painted = dict(strip.paints)
    assert reads == ["s1"]
    values["ankiweb"] = "AnkiWeb: syncing in 45 s"                    # another mark moves; Connect's stamp doesn't
    _ask(world, "connect", "ankiweb")
    assert wait_until(lambda: world.win.anki_mark.ankiweb == "AnkiWeb: syncing in 45 s")
    assert reads == ["s1"]
    stamp[0] = "s2"
    _ask(world, "connect")
    assert wait_until(lambda: said() == making)
    assert reads == ["s1", "s2"]
    stamp[0] = "s3"                                                     # a new stamp, the same words: read, not repainted
    values["ankiweb"] = "AnkiWeb: syncing in 44 s"
    _ask(world, "connect", "ankiweb")
    assert wait_until(lambda: world.win.anki_mark.ankiweb == "AnkiWeb: syncing in 44 s")
    assert reads == ["s1", "s2", "s3"] and strip.paints == painted      # words in the hover only: no circle repainted


def test_bar_replan_ankiweb_countdown_counts_down_and_says_when_it_synced(world, monkeypatch):
    """Gap 10 through B's provider (`status.ankiweb_line` over `anki_sync_rule.status`): the countdown moves each
    second it is asked, then *synced HH:MM*; off the bar before any sync."""
    from app import anki_sync_rule
    from app.services import status as status_service
    world.win._poll.stop()
    clock, state, due = [1000.0], {}, [1045.0]
    monkeypatch.setattr(anki_sync_rule, "read_state", lambda: dict(state))
    monkeypatch.setattr(anki_sync_rule, "due_at", lambda settings, st=None: due[0])
    world.status.providers["ankiweb"] = status_service.ankiweb_line(lambda: {}, now=lambda: clock[0])
    mark = world.win.anki_mark                           # W3.1a: the AnkiWeb mark's words, in the emerald's hover
    for now, words in ((1000.0, "AnkiWeb: syncing in 45 s"), (1001.0, "AnkiWeb: syncing in 44 s")):
        clock[0] = now
        _ask(world, "ankiweb")
        assert wait_until(lambda: mark.ankiweb == words and not mark.isHidden())
        assert words in mark.toolTip()
    due[0], state["synced_at"] = None, time.mktime((2026, 10, 13, 18, 42, 0, 0, 0, -1))
    _ask(world, "ankiweb")
    assert wait_until(lambda: mark.ankiweb == "AnkiWeb: synced 18:42")
    state.clear()
    _ask(world, "ankiweb")
    assert wait_until(lambda: mark.ankiweb == "" and "AnkiWeb" not in mark.toolTip())


def _a_journey(win=None):
    """A journey on disk (the report's file in `results`): the dot shows only beside one (Fresh-U row 16). With `win`
    open, its header looks again and shows *Journey ↗*."""
    from app import path_utils
    folder = path_utils.get_user_file("results")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, shell.JOURNEY_FILE), "w", encoding="utf-8") as f:
        f.write("<html><body>旅</body></html>")
    if win is not None:
        win._check_journey()
        assert wait_until(lambda: win.duties.journey_button.isEnabled())


def test_bar_replan_journey_dot_shows_while_the_sentences_are_owed_with_its_tooltip(world):
    """02-state-model *Plan current, sentences catching up*: *Your journey ↗* shows a small dot, its tooltip in plain
    words; the store saying nothing is owed (False), or no store yet (None), shows none. *Your journey ↗* itself is
    untouched (it still opens the journey as it is: nothing waits for the sentences)."""
    win = world.win
    dot = world.d.journey_dot
    _a_journey(win)
    assert dot.isHidden()
    values = _provide(world, journey=True)
    _ask(world, "journey")
    assert wait_until(lambda: not dot.isHidden())
    assert dot.toolTip() == strings.JOURNEY_DOT_TIP and dot.accessibleName() == strings.JOURNEY_DOT_NAME
    for value in (False, True, None):
        values["journey"] = value
        _ask(world, "journey")
        assert wait_until(lambda: dot.isHidden() != bool(value))
    assert win.status_paints[dot] == 4


def test_fresh_u_no_journey_yet_no_dot_and_no_mark_on_the_level_even_while_the_store_owes_a_generate(world):
    """Fresh-U row 16: on a first start, behind setup, the store's order had moved before any Generate, so the empty
    window said *Your journey's sentences are catching up* — with no journey to catch up. The dot (and the ▾'s mark)
    shows only beside a journey; once one is written, the owed sentences show at once, with no new snapshot."""
    win = world.win
    dot = world.d.journey_dot
    _provide(world, journey=True)
    _ask(world, "journey")
    assert wait_until(lambda: world.status.snapshot().journey is True)
    QApplication.processEvents()
    assert dot.isHidden() and not world.d.journey_button.isEnabled()
    assert world.d.level.toolTip() == strings.LEVEL_TIP.format(level=world.d.level_tip)   # no catching-up words
    _a_journey(win)
    assert not dot.isHidden() and dot.text() == strings.JOURNEY_DOT
    assert strings.LEVEL_MARKS["journey"] in world.d.level.toolTip()


def test_bar_replan_journey_dot_owed_before_the_duties_attach_shows_once_they_do(qapp):
    """The snapshot can say the sentences are owed before the header's controls exist (the duties attach after the
    first paint in the real window): the dot shows as they attach, not only at the next snapshot."""
    log, registry = [], JobRegistry()
    status = StatusService(registry, reader=QuietReader(), providers={"journey": lambda: True})
    status.refresh()
    services = shell.Services(registry=registry, status=status, controller=FakeController(log),
                              updates=FakeUpdates(log), automation=FakeAutomation(log), chores=FakeChores(log))
    win = shell.open_window(qapp, services)
    try:
        assert status.snapshot().journey is True
        _a_journey(win)                                  # (Fresh-U row 16: only beside a journey)
        assert not win.duties.journey_dot.isHidden() and win.duties.journey_dot.text() == strings.JOURNEY_DOT
    finally:
        win.close()
        services.shutdown(0.5)


def test_bar_replan_journey_dot_promises_a_generate_by_itself_only_while_the_automation_is_on(world):
    """The dot's tooltip says a Generate brings the sentences in by itself only while D29 is on (the
    journey keeper runs one); off, it says in plain words to press Generate — and follows a D29 change made while the
    dot shows (read through the settings service)."""
    dot = world.d.journey_dot
    _a_journey(world.win)
    _provide(world, journey=True)
    _ask(world, "journey")
    assert wait_until(lambda: not dot.isHidden())
    assert dot.toolTip() == strings.JOURNEY_DOT_TIP and "by itself" in dot.toolTip()
    world.services.settings.set({"logic.automation": False}, now=True)
    assert wait_until(lambda: "by itself" not in dot.toolTip()), dot.toolTip()
    assert dot.toolTip() == strings.JOURNEY_DOT_TIP_PRESS and "press Generate" in dot.toolTip()
    assert not dot.isHidden()
    world.services.settings.set({"logic.automation": True}, now=True)
    assert wait_until(lambda: dot.toolTip() == strings.JOURNEY_DOT_TIP)


def test_bar_replan_journey_dot_made_with_the_automation_off_says_press_generate(qapp, tmp_path):
    """The dot owed before the duties attach, D29 already off: its first tooltip is the plain one."""
    w = World(qapp, logs_folder=str(tmp_path / "logs"))
    try:
        w.services.settings.set({"logic.automation": False}, now=True)
        w.win._poll.stop()
        _a_journey(w.win)
        w.status.providers["journey"] = lambda: True
        w.status.refresh_soon("journey")
        assert wait_until(lambda: not w.d.journey_dot.isHidden())
        assert w.d.journey_dot.toolTip() == strings.JOURNEY_DOT_TIP_PRESS
    finally:
        w.close()


def test_bar_replan_journey_dot_reads_the_automation_switch_as_the_duties_attach(qapp, tmp_path):
    """D29 already off in the settings file as the window opens, and never changed after: the duties' attach reads it
    (on a worker), so the dot's tooltip is the plain one from the start."""
    h.write_settings({"target_language": "ja", "logic": {"automation": False}})
    w = World(qapp, logs_folder=str(tmp_path / "logs"))
    try:
        assert wait_until(lambda: w.win._d29 is False)
        w.win._poll.stop()
        _a_journey(w.win)
        w.status.providers["journey"] = lambda: True
        w.status.refresh_soon("journey")
        assert wait_until(lambda: not w.d.journey_dot.isHidden())
        assert w.d.journey_dot.toolTip() == strings.JOURNEY_DOT_TIP_PRESS
    finally:
        w.close()


def test_bar_replan_an_older_automation_read_never_overwrites_a_newer_one(world):
    """Two reads of D29 in flight (two changes in a row): the older answer, arriving last, is dropped — the dot's
    tooltip follows the newest read."""
    win = world.win
    newest = win._d29_asked + 2
    win._d29_asked, win._d29 = newest, False             # the newest read said off
    win._d29_read((newest - 1, True))                    # the older read's answer lands after it
    assert win._d29 is False


def test_bar_replan_journey_dot_never_reads_the_settings_on_the_window_thread(world, monkeypatch):
    """Every snapshot (each second while the AnkiWeb mark counts down) repainted the dot after asking the settings
    service for D29 on the window's thread — its lock, and a deep copy after any change. D29 is read on a worker when a
    write lands (and at attach); the dot repaints from what that read."""
    settings = world.services.settings
    readers, real = [], settings.automation
    monkeypatch.setattr(settings, "automation", lambda: readers.append(threading.current_thread()) or real())
    dot = world.d.journey_dot
    _a_journey(world.win)
    _provide(world, journey=True)
    _ask(world, "journey")
    assert wait_until(lambda: not dot.isHidden())
    snap = world.status.snapshot()
    for n in range(5):
        world.win.show_status(snap._replace(ankiweb=f"AnkiWeb: syncing in {40 - n} s"))
    settings.set({"logic.automation": False}, now=True)
    assert wait_until(lambda: dot.toolTip() == strings.JOURNEY_DOT_TIP_PRESS)
    assert readers and threading.main_thread() not in readers, "D29 read on the window's thread"


def test_bar_replan_connect_switched_on_asks_the_bar_for_its_line_at_once(world):
    """Connect's tick is skipped while it is off; switched on in the window, the setting's landing asks the bar for
    Connect's line straight away."""
    asked = []
    world.status.refresh_soon = lambda *names: asked.append(names)
    world.services.settings.set({"connect_enabled": True}, now=True)
    assert wait_until(lambda: ("connect",) in asked)


@pytest.mark.parametrize("line", ["順 is off — switch it on to re-order Anki as you move",
                                  "順's deck Mining isn't recorded for Japanese — pick it in 順's window in Japanese",
                                  "It needs one deck: choose it in 順's deck list (never All decks)."])
def test_bar_replan_a_stand_aside_line_has_no_tip_saying_surasura_keeps_ankis_order(world, line):
    """Beside a line saying the re-order stands aside, the tooltip never claims "Surasura keeps Anki's new
    cards in your list's order" — it says what the line is about, neutrally, with the line whole."""
    from app.services import phase as P
    _provide(world, replan=line)
    _ask(world, "replan")
    hover = lambda: world.win.phase.hover_text(P.JUNBAN)                # noqa: E731  (alpha 3: 順's hover)
    assert wait_until(lambda: html.escape(line) in hover())
    assert "keeps Anki" not in hover(), hover()


def test_bar_replan_a_snapshot_that_changes_nothing_they_show_repaints_none_of_them(world):
    """S19: the bar's row-7 labels and the dot repaint only when their own value changed — a snapshot with only its
    time, or only a job's line, changed (the bar's status line moves) leaves every one of them as it was."""
    win = world.win
    _a_journey(win)
    _provide(world, replan="Anki: placing tomorrow's 20 cards…", connect="Up to date", ankiweb="AnkiWeb: synced 18:42",
             journey=True)
    _ask(world)
    marks = (win.anki_mark, world.d.journey_dot)                        # (⇅ ⇄ went in alpha 3: the strip's own below)
    assert wait_until(lambda: all(not m.isHidden() for m in marks))
    painted = {m: win.status_paints[m] for m in marks}
    strip_painted = dict(win.phase.paints)
    snap = world.status.snapshot()
    win.show_status(snap._replace(taken_at=snap.taken_at + 1))
    win.show_status(snap._replace(lines=("Generating · Counting words 1 / 2",), bar_lines=("Updating",)))
    assert win.bar_line.full() == "Updating"                    # (Q5: the line keeps what no phase circle shows)
    assert {m: win.status_paints[m] for m in marks} == painted
    assert win.phase.paints == strip_painted


# --- W31A-1: the footer keeps every built function, quietly: one slot, quiet marks ---------------------------------- #
def _slot(world):
    """Which part holds the footer's one slot now: "failure" · "update" · "line" (exactly one is shown)."""
    win, d = world.win, world.d
    shown = [name for name, part in (("failure", win.bar_failure), ("update", d.update_mark), ("line", win.bar_line))
             if part.isVisibleTo(win)]
    assert len(shown) == 1, shown
    return shown[0]


def test_the_footers_one_slot_is_the_failure_then_the_update_chip_then_the_status_line(world):
    """W31A-1: the update chip and the failure line take the status line's place while
    they apply — the failure first — and when they clear the status line is back as it was."""
    win, d = world.win, world.d
    # (a job no phase circle shows — the update's — keeps the status line, Q5)
    job = world.registry.record("update", "Downloading the update", automatic=True)
    try:
        assert wait_until(lambda: win.bar_line.full() == "Downloading the update")
        assert _slot(world) == "line"
        _offer(world)                                                   # an update on offer: the chip takes the slot
        assert wait_until(lambda: _slot(world) == "update")
        world.controller.push(state=G.FAILED, message="Generate stopped (exit code 1).", log_path="gen.log")
        assert wait_until(lambda: _slot(world) == "failure")            # a failure wins over the chip
        assert "exit code 1" in win.bar_failure.full()
        world.controller.push(state=G.CURRENT)                          # the failure is over: the chip again
        assert wait_until(lambda: _slot(world) == "update")
        world.updates.push(state=U.NONE)                                # nothing on offer: the status line, as it was
        assert wait_until(lambda: _slot(world) == "line")
        assert win.bar_line.full() == "Downloading the update"
    finally:
        job.finish()


def test_a_failure_with_nothing_else_takes_the_slot_and_gives_it_back(world):
    win = world.win
    world.controller.push(state=G.FAILED, message="Generate stopped (exit code 1).", log_path="gen.log")
    assert wait_until(lambda: _slot(world) == "failure")
    world.controller.push(state=G.CURRENT)
    assert wait_until(lambda: _slot(world) == "line")
    assert not win.bar_failure.isVisibleTo(win) and not win.bar_failure_cross.isVisibleTo(win)


def test_while_the_close_waits_its_one_line_holds_the_slot_over_the_chip(world):
    """E20: closing while an Anki write runs, the bar says so in one line — the chip never hides it."""
    win = world.win
    _offer(world)
    assert wait_until(lambda: _slot(world) == "update")
    win._quit = "waiting"
    win.show_status(world.status.snapshot())
    assert _slot(world) == "line" and win.bar_line.full() == strings.QUIT_FINISHING
    win._quit = None
    win.show_status(world.status.snapshot())
    assert _slot(world) == "update"


def test_the_slot_repaints_only_when_what_holds_it_changes(world):
    """S19: a snapshot whose status line moved (or only its time) shows and hides nothing — the slot's parts are
    repainted only when the part holding the slot changes."""
    win, d = world.win, world.d
    _offer(world)
    assert wait_until(lambda: _slot(world) == "update")
    parts = (win.bar_failure, win.bar_failure_cross, win.bar_line)
    before = ({p: win.status_paints.get(p, 0) for p in parts}, d.paints.get(d.update_mark, 0))
    snap = world.status.snapshot()
    win.show_status(snap._replace(taken_at=snap.taken_at + 1))
    win.show_status(snap._replace(lines=("Generating · Counting words 1 / 2",), bar_lines=("Updating",)))
    assert ({p: win.status_paints.get(p, 0) for p in parts}, d.paints.get(d.update_mark, 0)) == before
    assert win.bar_line.full() == "Updating"            # kept for when the slot is the line's again


def test_the_re_order_and_connect_lines_are_junban_and_anki_miners_hovers_and_go_with_nothing_to_say(world):
    """Alpha 3 (Sonic 2026-10-24: ⇅ ⇄ "doesn't make any sense to me"): no mark of their own — the re-order's line is
    順's hover's now-line, Connect's Anki Miner's, each only in its own circle; gone when they have nothing to say."""
    from app.services import phase as P
    win = world.win
    replan = html.escape("Anki: placing tomorrow's 20 cards…")        # (as the hover says it: text, never markup)
    connect = "Making cards 2 of 5 — ぼっち・ざ・ろっく！ 第3話 (audio)"
    values = _provide(world, replan=html.unescape(replan), connect=connect)
    _ask(world)
    assert wait_until(lambda: replan in win.phase.hover_text(P.JUNBAN) and connect in win.phase.hover_text(P.MINER))
    assert replan not in win.phase.hover_text(P.MINER) and connect not in win.phase.hover_text(P.JUNBAN)
    values.update(replan=None, connect=None)
    _ask(world)
    assert wait_until(lambda: replan not in win.phase.hover_text(P.JUNBAN)
                      and connect not in win.phase.hover_text(P.MINER))


# --- W31A-2: *Anki · N waiting* — the new cards waiting in Anki (the sync's saved backlog) ------------------------- #
def _write_backlog(notes, language="ja"):
    import json
    from app import anki_sync
    path = anki_sync._backlog_path(language)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": anki_sync.BACKLOG_VERSION, "synced_at": "2026-10-14T21:05:00", "decks": ["日本語::Mining"],
                   "fields": ["Word"], "notes": notes}, f, ensure_ascii=False)
    return path


WORDS = ("撒く", "上層部", "一生懸命", "走り出す", "二十歳", "可能性", "新幹線", "母さん")


def test_anki_says_n_waiting_from_the_syncs_backlog_and_just_anki_before_one(world):
    """The emerald's words: *Anki* while no backlog file exists, *Anki · N waiting* (thousands separated) once one is
    read, *Anki · 0 waiting* for a read one with no notes; its hover keeps the sync's words."""
    from app.services import status as status_service
    world.win._poll.stop()
    mark = world.win.anki_mark
    world.status.providers["backlog"] = status_service.anki_backlog("ja")
    _ask(world, "backlog")
    assert wait_until(lambda: not world.status._refreshing)
    assert mark.text() == strings.FOOT_ANKI and mark.waiting is None             # never synced: just *Anki*
    notes = {str(1700000000000 + i): {"word": WORDS[i % len(WORDS)], "keys": [WORDS[i % len(WORDS)]],
                                      "source": "日本語::Mining", "freqsort": 1000 + i} for i in range(1234)}
    path = _write_backlog(notes)
    _ask(world, "backlog")
    assert wait_until(lambda: mark.text() == "Anki · 1,234 waiting" and not mark.isHidden())
    assert strings.FOOT_ANKI_WAITING_TIP.format(n=1234) in mark.toolTip()
    world.services.settings.set({"anki_sync_auto": True}, now=True)
    world.automation.push(sync=A.SYNCED, added=3, known=12345)
    assert wait_until(lambda: mark.key == "synced")
    assert strings.BAR_ANKI["synced"] in mark.toolTip() and "1,234" in mark.toolTip()     # the hover keeps its words
    _write_backlog({})
    st = os.stat(path)
    os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    _ask(world, "backlog")
    assert wait_until(lambda: mark.text() == "Anki · 0 waiting")
    painted = world.win.status_paints.get(mark, 0)
    _ask(world, "backlog")                                                       # unchanged: not repainted
    assert wait_until(lambda: not world.status._refreshing)
    QTest.qWait(30)                                      # window: the refresh's repaint, if any, is delivered by now
    assert world.win.status_paints.get(mark, 0) == painted
    os.remove(path)
    _ask(world, "backlog")
    assert wait_until(lambda: mark.text() == strings.FOOT_ANKI)


# --- the duties' wiring: activation, settings, quit --------------------------------------------------------------- #
def test_chores_koe_switch_and_activation_reach_the_duties(world, monkeypatch):
    world.start()
    world.services.settings.set({"enable_koe": True}, now=True)
    assert wait_until(lambda: world.chores.called("chores.koe_changed"))
    monkeypatch.setattr(world.win, "isActiveWindow", lambda: True)
    world.win.changeEvent(QEvent(QEvent.Type.ActivationChange))
    assert wait_until(lambda: world.automation.called("automation.activated") and world.chores.called(
        "chores.activated"))
    assert world.automation.threads["automation.activated"] is not threading.main_thread()


def test_chores_settings_that_stale_the_journey_ask_it_again(world):
    world.start()
    world.services.settings.set({"exclude_single": False}, now=True)
    assert wait_until(lambda: world.automation.called("automation.recheck"))


def test_quit_cancels_the_update_before_the_jobs_and_closes_the_duties_off_the_window_thread(qapp, monkeypatch):
    w = World(qapp)
    w.start()
    real_quit = w.registry.quit
    monkeypatch.setattr(w.registry, "quit", lambda timeout=2.0, **kw: (w.log.append("registry.quit"),
                                                                        real_quit(timeout, **kw)))
    w.win.close()
    w.services.shutdown(0.5)
    assert w.log.index("updates.quit") < w.log.index("registry.quit")
    assert "automation.close" in w.log and "chores.close" in w.log and "chores.close_store" in w.log
    assert w.automation.threads["automation.close"] is not threading.main_thread()
    assert w.chores.threads["chores.close"] is not threading.main_thread()
    assert w.chores.threads["chores.close_store"] is not threading.main_thread()


def test_quit_lets_an_anki_write_finish_and_runs_the_close_chores_to_the_end(qapp, monkeypatch):
    """IK-22 / HR-22 (E20: "an Anki write finishes its batch first"; the Tk `on_closing` ran Koe's stop, Connect's
    `at_close` and the store's close trigger to their end): the window's short quit timeout never cuts them — nor
    does the quit when the window didn't wait for the write itself (the update's hand-over closes at once)."""
    w = World(qapp)
    w.start()
    finished = []
    job = w.registry.submit("junban", "Re-ordering Anki (automatic)",
                            lambda j: threading.Timer(0.6, j.finish).start(), automatic=True, on_quit="wait")
    monkeypatch.setattr(w.chores, "close_store", lambda: (time.sleep(0.6), finished.append("chores.close_store")))
    monkeypatch.setattr(QApplication, "quit", staticmethod(lambda: None))
    assert wait_until(lambda: _bar_names(w.win, A.JUNBAN_LABEL))
    w.win._quit_for_update()                                    # the update hands over: the window goes at once
    assert not w.win.isVisible()
    w.services.shutdown(0.1)
    assert job.state == "done" and not job.cancelled
    assert finished == ["chores.close_store"]


# --- W3.5: quitting while an Anki write runs (E20), and no unbounded wait at exit ------------------------------- #
def _anki_write(registry):
    """順's automatic reorder under way (`wait` at quit: an Anki write finishes its batch), ended when the test says."""
    return registry.submit("junban", A.JUNBAN_LABEL, lambda j: None, automatic=True, on_quit="wait")


def _quit_past_the_sheet(world):
    """Row 35: with a `detach` job under way the close names it first (the sheet); *Quit* closes as it always did."""
    card = world.win._detached_card
    assert card is not None and card.isVisible()
    card.no.click()
    assert wait_until(lambda: world.win._detached_card is None and (world.win._quit is not None
                                                                      or not world.win.isVisible()))


def _bar_shows(world, text):
    """The bar names it: in its status line, or (a job a circle shows: the phase strip, Q5) in that circle's hover."""
    return wait_until(lambda: _bar_names(world.win, text))


def _bar_names(win, text):
    return text in win.bar_line.full() or any(text in line for st in win.phase.states.values() for line in st.lines)


def test_closing_while_an_anki_write_runs_keeps_the_window_with_one_line_until_it_ends(world):
    """E20 (W1.2 06: "an Anki write finishes its batch first (≤ a few seconds, a line says so)"; the Tk
    `_replan_finishing`, which kept the window with *Finishing the re-order in Anki…*): the close leaves the window up
    with one line in the bar; Generate is cancelled at once and Connect's job goes on (`detach`); a second close and
    Esc change nothing; the window closes by itself when the write ends — the registry's own signal, no poll."""
    world.start()
    gen = world.registry.submit("generate", "Generating", lambda j: None, cancel=lambda j: j.finish(cancelled=True),
                                on_quit="cancel")
    connect = world.registry.submit("arrivals-ja", "New arrivals", lambda j: None, on_quit="detach")
    write = _anki_write(world.registry)
    assert _bar_shows(world, A.JUNBAN_LABEL)
    world.win.close()
    assert world.win.isVisible()
    assert world.win.bar_line.full() == strings.QUIT_FINISHING                  # one line, the jobs' lines behind it
    assert wait_until(lambda: gen.state == "done" and gen.cancelled)            # Generate: cancelled at once
    assert connect.state == "running" and write.state == "running"
    world.win.close()                                                           # a second close: nothing changes
    QTest.keyClick(world.win, Qt.Key.Key_Escape)                                # nor Esc
    QTest.qWait(60)                                      # window: a close or a second quit would come by now
    assert world.win.isVisible() and world.log.count("updates.quit") == 1
    assert world.win.bar_line.full() == strings.QUIT_FINISHING
    write.finish()
    assert wait_until(lambda: not world.win.isVisible())


def test_nothing_new_starts_while_the_window_waits_for_an_anki_write(world, monkeypatch):
    """E20: while the window waits for the write, the header's Generate, the window's activation (the sync, 順, the
    indexer, the store's helper) and any duty's job start nothing — a job asked for is held, with its reason."""
    world.start()
    monkeypatch.setattr(world.win, "isActiveWindow", lambda: True)
    write = _anki_write(world.registry)
    assert _bar_shows(world, A.JUNBAN_LABEL)
    activated = len(world.automation.called("automation.activated")), len(world.chores.called("chores.activated"))
    world.win.close()
    assert wait_until(lambda: world.services.closing.is_set())
    world.d.generate.button.click()
    world.win.changeEvent(QEvent(QEvent.Type.ActivationChange))
    started = []
    held = world.registry.submit("indexer", C.INDEX_LABEL, lambda j: started.append(j), automatic=True)
    QTest.qWait(100)                                     # window: nothing asked may start
    assert not world.controller.called("controller.request")
    assert (len(world.automation.called("automation.activated")),
            len(world.chores.called("chores.activated"))) == activated
    assert held.state == "waiting" and held.reason == strings.QUIT_HELD and started == []
    write.finish()
    assert wait_until(lambda: not world.win.isVisible())
    assert started == []


def test_closing_with_an_anki_write_that_never_started_closes_at_once(world):
    """E20: a `wait` job still waiting for its turn (behind Connect's miner on Anki's writer) has nothing to finish —
    the window closes at once, and the quit drops it."""
    world.start()
    world.registry.submit("mine", "Mining", lambda j: None, on_quit="detach")
    queued = _anki_write(world.registry)
    assert _bar_shows(world, "Mining") and queued.state == "waiting"
    world.win.close()
    _quit_past_the_sheet(world)                                                 # row 35: Connect's miner named first
    assert wait_until(lambda: not world.win.isVisible())


def test_the_window_closes_by_itself_at_the_cap_and_the_quit_waits_no_longer(world, monkeypatch):
    """E20's bound (`QUIT_FINISH_WAIT`: a hung Anki): the window closes by itself at the
    cap, and the quit after it doesn't wait the cap a second time."""
    monkeypatch.setattr(shell, "QUIT_FINISH_WAIT", 1.0)
    world.start()
    write = _anki_write(world.registry)                                       # never ends by itself
    assert _bar_shows(world, A.JUNBAN_LABEL)
    t0 = time.monotonic()
    world.win.close()
    assert world.win.isVisible()
    assert wait_until(lambda: not world.win.isVisible(), 5)
    assert time.monotonic() - t0 >= 0.9
    t1 = time.monotonic()
    world.services.shutdown(0.1)
    assert time.monotonic() - t1 < 0.6 and write.state == "running"         # its time was spent with the window up
    assert world.log.count("updates.quit") == 1                               # the quit began once, at the close
    write.finish()


# --- row 35: closing while helpers go on without the window (Sonic: "surasura-cli … still have something running") -- #
# What a wrong answer would cost: a sheet at every close; a helper ended that the window never started (another
# program's process) or Connect cut mid-batch; *Quit* quietly ending what the user asked to finish; two cards taking
# focus from each other until the process dies (R35-1); a logoff the sheet holds up.
def _sleeper():
    return subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@pytest.fixture
def children():
    """Every child a test starts, ended afterwards whatever the test did."""
    started = []
    yield started
    for proc in started:
        if proc.poll() is None:
            proc.kill()
        proc.wait(10)


MAKING_CARDS = "Making cards"         # Connect's mining as the window lists it (another branch records it; no pid)


def _helper_running(world, children, connect=True):
    """The library's upkeep as `chores._watch` records it (detach, its pid, a cancel that ends its own Popen) around a
    real child, Connect making cards (kind `mine`, no cancel) and a sync on the window's own thread (never named);
    the window has heard them."""
    proc = _sleeper()
    children.append(proc)
    upkeep = world.registry.record("library-maintain", C.MAINTAIN_LABEL,
                                   cancel=lambda j: proc.poll() is None and proc.kill(), on_quit="detach")
    upkeep.started_process(proc.pid)
    sync = world.registry.submit("anki-sync", A.SYNC_LABEL, lambda j: None, on_quit="detach")
    jobs = [upkeep, sync]
    if connect:
        jobs.append(world.registry.record(J.CONNECT_KIND, MAKING_CARDS, on_quit="detach"))
    assert wait_until(lambda: len(J.detached_at_quit(world.win._jobs)) == len(jobs) - 1)
    return proc, jobs


def _end(jobs):
    for job in jobs:
        job.finish()


def _sheet(world):
    card = world.win._detached_card
    assert card is not None and card.isVisible()
    return card


def test_closing_with_helpers_under_way_names_them_and_quit_leaves_them_running(world, children):
    """The sheet names what outlives the window in the user's words (never the sync: it ends with the window), says
    Connect finishes by itself; *Quit* (the default) closes as before and the helper's process goes on; both buttons
    say what they do."""
    world.start()
    proc, jobs = _helper_running(world, children)
    world.win.close()
    card = _sheet(world)
    assert world.win.isVisible()
    assert card.title.text() == f"Still finishing: {C.MAINTAIN_LABEL} · {MAKING_CARDS}"
    assert card.body.text() == "They finish by themselves. Surasura finishes the cards it's making for you by itself."
    assert (card.no.text(), card.yes.text()) == ("Quit", "Stop and quit")
    assert card.no.toolTip() == strings.QUIT_DETACHED_QUIT_TIP and card.yes.toolTip() == strings.QUIT_DETACHED_STOP_TIP
    assert card.default is card.no
    card.no.click()
    assert wait_until(lambda: not world.win.isVisible())
    QTest.qWait(200)                                     # window: a stop would reach the helper by now
    assert proc.poll() is None, "Quit leaves the helper running"
    _end(jobs)


def test_stop_and_quit_ends_the_helper_through_its_owner_and_never_another_nor_connect(world, children):
    world.start()
    bystander = _sleeper()                                    # a live child the registry doesn't hold
    children.append(bystander)
    proc, jobs = _helper_running(world, children)
    world.win.close()
    _sheet(world).yes.click()
    assert wait_until(lambda: not world.win.isVisible())
    assert proc.wait(10) is not None, "Stop and quit ends the helper"
    assert jobs[0].state == "cancelling" and jobs[0].cancelled
    assert bystander.poll() is None, "never a process the registry doesn't hold"
    assert jobs[-1].state == "running", "Connect is left making its cards"
    _end(jobs)


def test_esc_on_the_sheet_is_quit(world, children):
    world.start()
    proc, jobs = _helper_running(world, children)
    world.win.close()
    _sheet(world)
    assert wait_until(lambda: QApplication.focusWidget() is world.win._detached_card.no)
    QTest.keyClick(QApplication.focusWidget(), Qt.Key.Key_Escape)
    assert wait_until(lambda: not world.win.isVisible())
    QTest.qWait(200)                                     # window: a stop would reach the helper by now
    assert proc.poll() is None
    _end(jobs)


def test_a_second_close_while_the_sheet_asks_is_quit(world, children):
    world.start()
    proc, jobs = _helper_running(world, children, connect=False)
    world.win.close()
    card = _sheet(world)
    assert card.body.text() == strings.QUIT_DETACHED_BODY                  # no Connect: its sentence isn't said
    world.win.close()                                         # the close button again
    assert wait_until(lambda: not world.win.isVisible())
    assert proc.poll() is None
    _end(jobs)


def test_the_sheet_goes_once_what_it_names_has_ended_and_the_window_closes_by_itself(world, children):
    """A close in the open's first seconds lands while the store's helper tidies the library (it runs ~1 s at a 20k
    open): the sheet names it, and the helper ends a moment later. The question no longer stands — the sheet goes and
    the close goes on as Quit (its default) without the user pressing anything and with nothing stopped, within its
    bound (the window answers Quit for them: `_detached_answered`, unlike the update's hand-over); never a window that
    waits on a question about nothing (the quit that never returned). While one job it names still runs, it asks on."""
    world.start()
    proc, jobs = _helper_running(world, children)             # the upkeep, a sync (never named), Connect
    world.win.close()
    card = _sheet(world)
    jobs[0].finish()                                          # the upkeep ends; Connect still makes its cards
    assert wait_until(lambda: [j.kind for j in J.detached_at_quit(world.win._jobs)] == [J.CONNECT_KIND])
    assert world.win.isVisible() and world.win._detached_card is card and card.isVisible()
    began = time.monotonic()
    jobs[-1].finish()                                         # nothing it names goes on any more
    assert wait_until(lambda: not world.win.isVisible(), 2.0), "the close goes on by itself"
    assert time.monotonic() - began < 2.0
    assert world.win._detached_card is None and card.answer is False
    assert world.win._detached_answered and world.win._quit is None
    assert proc.poll() is None, "nothing was stopped"
    _end(jobs)


def test_connect_alone_going_on_is_named_with_quit_the_one_button(world):
    """Nothing the window may stop: no *Stop and quit*; Quit (here Enter) closes as before, Connect goes on."""
    world.start()
    mine = world.registry.record(J.CONNECT_KIND, MAKING_CARDS, on_quit="detach")
    assert wait_until(lambda: J.detached_at_quit(world.win._jobs))
    world.win.close()
    card = _sheet(world)
    assert card.title.text() == f"Still finishing: {MAKING_CARDS}"
    assert card.body.text() == strings.QUIT_DETACHED_CONNECT                # Connect alone: its sentence alone
    assert card.yes is None and card.default is card.no and card.no.text() == "Quit"
    assert wait_until(lambda: QApplication.focusWidget() is card.no)
    QTest.keyClick(card.no, Qt.Key.Key_Return)
    assert wait_until(lambda: not world.win.isVisible())
    assert mine.state == "running"
    mine.finish()


def test_closing_with_nothing_that_outlives_the_window_asks_nothing(world):
    """Generate (cancelled by the quit), a sync on the window's own thread, a Content Manager child with a pid, a
    helper that already ended, the update (the quit cancels it): the window closes at once, as before."""
    world.start()
    world.registry.submit("generate", "Generating", lambda j: None, cancel=lambda j: j.finish(cancelled=True),
                          on_quit="cancel")
    sync = world.registry.submit("anki-sync", A.SYNC_LABEL, lambda j: None, on_quit="detach")
    manager = world.registry.record("child", "Content Manager", on_quit="detach")
    manager.started_process(4321)
    ended = world.registry.record("library-maintain", C.MAINTAIN_LABEL, on_quit="detach")
    ended.finish()
    world.registry.submit("update", "Downloading the update", lambda j: None, on_quit="detach")
    assert wait_until(lambda: any(v.kind == "update" for v in world.win._jobs))
    world.win.close()
    assert world.win._detached_card is None
    assert not world.win.isVisible()
    sync.finish()
    manager.finish()


def test_the_sheet_never_stacks_on_a_card_already_open(world, children):
    """R35-1: a card open in the window (a *Remove…*) when the title bar's ✕ comes: it is dropped (No, no callback) and
    the sheet is the one card — before, two cards took focus from each other until the stack ran out."""
    from app.qt import confirm
    world.start()
    proc, jobs = _helper_running(world, children)
    answers = []
    first = confirm.ask(world.win, "Remove 2 lists?", "They move to the trash folder.", "Remove", "Remove them",
                        default_no=True, on_answer=answers.append)
    QApplication.processEvents()
    world.win.close()
    card = _sheet(world)
    assert wait_until(lambda: first.answer is not None)               # dropped (its callback would come with it)
    assert first.answer is False and answers == []
    assert [c for c in world.win.findChildren(confirm.Confirm) if c.answer is None] == [card]
    assert wait_until(lambda: QApplication.focusWidget() is card.no)
    card.no.click()
    assert wait_until(lambda: not world.win.isVisible())
    assert proc.poll() is None
    _end(jobs)


def test_nothing_new_starts_while_the_sheet_asks(world, children):
    """R35-10: every answer quits, so while it asks a job asked for is held (the quit's reason) and the chores' timers
    are taken back — no new upkeep helper *Stop and quit* wouldn't know of; the quit itself hasn't begun (E20's wait
    counts from the answer)."""
    world.start()
    proc, jobs = _helper_running(world, children)
    world.win.close()
    _sheet(world)
    held = world.registry.submit("indexer", C.INDEX_LABEL, lambda j: None, automatic=True)
    assert held.state == "waiting" and held.reason == strings.QUIT_HELD
    assert "chores.halt" in world.log and "updates.quit" not in world.log
    assert world.services._quit_began is None
    _sheet(world).no.click()
    assert wait_until(lambda: not world.win.isVisible())
    _end(jobs)


def test_the_update_handing_over_while_the_sheet_asks_closes_without_an_answer(world, children, monkeypatch):
    """R35-13: the update's hand-over drops the question (no answer, nothing stopped) and the window closes."""
    quits = []
    monkeypatch.setattr(QApplication, "quit", staticmethod(lambda: quits.append(True)))
    world.start()
    proc, jobs = _helper_running(world, children)
    world.win.close()
    card = _sheet(world)
    threading.Thread(target=world.services._ask_quit).start()
    assert wait_until(lambda: quits and not world.win.isVisible())
    assert card.answer is False and not world.win._detached_answered
    assert proc.poll() is None and jobs[0].state == "running"
    _end(jobs)


def test_restart_and_a_logoff_never_wait_on_the_sheet(world, children, monkeypatch):
    """R35-13 / R35-9: *Restart now* closes the quit's way with no sheet; so does a close while Windows logs off (a
    sheet would hold the logoff up)."""
    world.start()
    proc, jobs = _helper_running(world, children)
    monkeypatch.setattr(shell, "_session_ending", lambda: True)
    world.win.close()
    assert world.win._detached_card is None and not world.win.isVisible()
    world.win.show()
    monkeypatch.setattr(shell, "_session_ending", lambda: False)
    world.win.restart()
    assert world.win._detached_card is None and not world.win.isVisible()
    assert proc.poll() is None
    _end(jobs)


def _services_only(log):
    """The window's services with stand-in duties, started, and no window: what `main` runs once the window's loop
    ended."""
    registry = JobRegistry()
    services = shell.Services(registry=registry, status=StatusService(registry, reader=QuietReader()),
                              controller=FakeController(log), updates=FakeUpdates(log),
                              automation=FakeAutomation(log), chores=FakeChores(log))
    assert services.start()
    return services


def test_the_quit_waits_for_an_anki_write_past_its_short_timeout(qapp):
    """IK-22 / HR-22 (E20): with no wait of the window's before it (the update's hand-over closes at once), `shutdown`
    still lets a running Anki write finish its batch — up to `QUIT_FINISH_WAIT`, past the short `timeout` it gives the
    rest — before the process goes on to end."""
    log = []
    services = _services_only(log)
    write = services.registry.submit("junban", A.JUNBAN_LABEL, lambda j: threading.Timer(0.5, j.finish).start(),
                                     automatic=True, on_quit="wait")
    services.shutdown(0.05)
    assert write.state == "done" and not write.cancelled


def test_quit_never_waits_on_a_close_chore_that_never_returns(qapp, monkeypatch):
    """F.md (`shutdown` joined the duties' close with no bound): a chore of the close that hangs (Koe's stop, Connect's
    `at_close`) would keep a windowless process — and the single-instance claim — for ever. The quit goes on at
    `QUIT_CLOSE_WAIT`, and the claim still goes."""
    monkeypatch.setattr(shell, "QUIT_CLOSE_WAIT", 0.3)
    log, never, released = [], threading.Event(), []
    services = _services_only(log)
    monkeypatch.setattr(services.chores, "close", lambda *a, **k: never.wait())
    quitting = threading.Thread(target=services.shutdown, args=(0.1,), kwargs={"release": lambda: released.append(1)},
                                daemon=True)
    quitting.start()
    quitting.join(3.0)
    hung = quitting.is_alive()
    never.set()
    assert not hung and released == [1]


def test_the_close_chores_cap_counts_from_the_quits_start(qapp, monkeypatch):
    """The quit's close cap (`QUIT_CLOSE_WAIT` from the quit's start): the duties' close runs beside the wait for an Anki write, so a hung
    close chore and a write finishing its batch keep the claim for the longer of the two — never their sum.

    Checked by the deadline the quit gives the duties' close (when it joins them, and for how long), never by the release's wall
    time: beside other test runs a 1 s timer ended up to 1 s late and once the whole quit stalled 15 s, and a 1.6 s bound read
    either as the sum. The cap counted from the quit's start ends by the closer's start + the cap; the sum would give the closer a
    whole cap again after the write's end."""
    cap = 2.0
    monkeypatch.setattr(shell, "QUIT_CLOSE_WAIT", cap)
    log, never, released, ended, joins, starts = [], threading.Event(), [], [], [], []
    services = _services_only(log)
    monkeypatch.setattr(services.chores, "close", lambda *a, **k: never.wait())
    real_start, real_join = threading.Thread.start, threading.Thread.join

    def start(thread):
        if thread.name == "duties-close":
            starts.append(time.monotonic())
        return real_start(thread)

    def join(thread, timeout=None):
        if thread.name == "duties-close":
            joins.append((time.monotonic(), timeout))
        return real_join(thread, timeout)
    monkeypatch.setattr(threading.Thread, "start", start)
    monkeypatch.setattr(threading.Thread, "join", join)

    def end(job):
        ended.append(time.monotonic())
        job.finish()
    write = services.registry.submit("junban", A.JUNBAN_LABEL, lambda j: threading.Timer(cap, end, (j,)).start(),
                                     automatic=True, on_quit="wait")
    t0 = time.monotonic()
    try:
        services.shutdown(0.05, release=lambda: released.append(time.monotonic()))
    finally:
        never.set()
    assert write.state == "done" and len(released) == 1 and len(ended) == 1 and len(starts) == 1 and len(joins) == 1
    (joined_at, timeout), = joins
    assert joined_at >= ended[0], "the duties' close was joined before the Anki write ended"
    # Correct code works the timeout out after the write ended, from a start no later than the closer's: so it is at most
    # what was left of the cap then — by cause, no clock slack (the clock steps 15.6 ms here). The sum gives a whole cap.
    assert timeout is not None and timeout <= max(0.0, starts[0] + cap - ended[0]) + 1e-6, \
        ("the duties' close got its cap again after the write: the sum", joined_at - t0, timeout)
    assert released[0] >= ended[0], "the claim went while the Anki write still ran"
    assert released[0] >= t0 + cap - 0.05, "the claim went before the close cap with a close chore still running"


def test_quit_lets_the_claim_go_before_the_stores_close_and_never_waits_on_a_hung_one(qapp, monkeypatch):
    """F.md: the store's close trigger (`maintain_at_close`, as the Tk `on_closing` runs it: an export took 6.7–14.5 s
    at 100k items) ran with the single-instance claim held, so a start meanwhile waited for it and gave up after 10 s
    with no window. The claim goes once the settings are written, before that trigger; a trigger that never returns
    keeps the process `QUIT_STORE_WAIT` at most."""
    from app import path_utils
    from app.qt import single
    monkeypatch.setattr(shell, "QUIT_STORE_WAIT", 0.5)
    log, free, never = [], [], threading.Event()
    services = _services_only(log)
    first = single.SingleInstance()
    assert first.claim([])

    def hung_store_close():
        log.append("store close")
        lock = path_utils.try_lock(first.lock_file)                     # what a new start takes to become the first
        free.append(lock is not None)
        path_utils.release_lock(lock)
        never.wait()

    monkeypatch.setattr(services.chores, "close_store", hung_store_close)
    monkeypatch.setattr(services.settings, "flush", lambda timeout=None: log.append("settings") or True)
    t0 = time.monotonic()
    try:
        services.shutdown(0.1, release=lambda: (log.append("release"), first.release()))
        took = time.monotonic() - t0
    finally:
        never.set()
        first.release()
    assert free == [True]
    assert log.index("settings") < log.index("release") < log.index("store close")
    assert took < 3.0


@pytest.mark.parametrize("restart", [False, True])
def test_main_hands_its_claim_to_the_quit_before_the_stores_close_trigger(qapp, monkeypatch, restart):
    """Main's order: `main` gives its single-instance claim to `shutdown`, which lets it go once the settings are
    written and before the store's close trigger (seconds at 100k items) — so a start meanwhile opens its window
    instead of giving up after `WAIT_FOR_FIRST_S` with none."""
    import sys
    from app import path_utils
    from app.qt import single
    made, free, installs = [], [], []

    class Claim(single.SingleInstance):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            made.append(self)

    class QuittingServices:
        def shutdown(self, timeout=2.0, release=None, install=True):
            installs.append(install)                        # BETA-AUTO: a close (no *Restart now*) may put a 🔥 in
            if release is not None:
                release()                                   # the settings written: the claim goes here
            lock = path_utils.try_lock(made[0].lock_file)   # the store's close trigger: what a new start takes
            free.append(lock is not None)
            path_utils.release_lock(lock)

        def load_numbers(self):                             # (W3.2 P0: main connects it to the first frame)
            pass

    class Window:
        restart_asked = restart                         # as the real window: *Restart now* asked or not (text size)
        restart_move = False

        class first_frame:
            @staticmethod
            def connect(_slot): pass

        def start_duties(self): pass
        def show_first(self): pass
        def deleteLater(self): pass                     # the quit's last step deletes the window

    monkeypatch.setattr(single, "SingleInstance", Claim)
    monkeypatch.setattr(shell, "Services", QuittingServices)
    monkeypatch.setattr(shell, "open_services", lambda **_kw: QuittingServices())   # (W3.2 P0: main's way in)
    monkeypatch.setattr(shell, "open_window", lambda app, services: Window())
    monkeypatch.setattr(shell, "connect_instance", lambda window, instance: None)
    monkeypatch.setattr(QApplication, "exec", lambda self: 0)
    monkeypatch.setattr(shell, "relaunch", lambda argv, move=False: None)
    monkeypatch.delenv("SURASURA_SHELL_PROBE", raising=False)
    monkeypatch.delenv("SURASURA_HUD", raising=False)
    hook, interval = sys.excepthook, sys.getswitchinterval()
    try:
        assert shell.main(["claim-test"]) == 0
    finally:
        sys.excepthook, _ = hook, sys.setswitchinterval(interval)
        for claim in made:
            claim.release()
    assert len(made) == 1 and free == [True]
    assert installs == [not restart]                    # BETA-AUTO: a close may put a 🔥 preview in, a restart never


def test_junbans_line_and_the_update_that_landed_are_said_once(world, monkeypatch):
    """IK-23 (the Tk `_on_junban_auto`: never the same line twice running; `reconcile_update_result`: *Updated to
    v… ✓*): one toast each, never repeated by a state that didn't change them."""
    said = []
    monkeypatch.setattr(world.win.toasts, "show", lambda message, **kw: said.append(message))
    world.automation.push(junban="順 (automatic): 12 cards moved")
    assert wait_until(lambda: said == ["順 (automatic): 12 cards moved"])
    world.automation.push(sync=A.SYNCED, known=40)                 # the same line in a newer state: not again
    world.updates.push(updated="99.0")
    assert wait_until(lambda: len(said) == 2)
    assert said[1] == strings.UPDATED.format(version="99.0")
    world.updates.push(state=U.NONE)
    world.automation.push(junban="順 (automatic): choose one deck")
    assert wait_until(lambda: len(said) == 3)
    QTest.qWait(30)                                      # window: no fourth toast
    assert said[2] == "順 (automatic): choose one deck" and len(said) == 3


def test_a_preview_that_went_in_at_the_close_says_its_number_once_with_whats_new_one_press_away(world, monkeypatch):
    """BETA-AUTO: the start after a 🔥 preview went in by itself says `🔥 .N — what's new` once (never the plain
    *Updated to* line), its one button opening the guide's own What's new (each line's *Show me*)."""
    said = []
    monkeypatch.setattr(world.win.toasts, "show", lambda message, **kw: said.append((message, kw)))
    opened = []
    monkeypatch.setattr(world.win.duties.guide_panel, "open", lambda: opened.append(1))
    world.updates.push(updated="99.0.0.3")
    assert wait_until(lambda: len(said) == 1)
    message, kw = said[0]
    assert message == strings.PREVIEW_UPDATED.format(n="3") and kw.get("long") is True
    (label, _tip, press), = kw["buttons"]
    assert label == strings.PREVIEW_UPDATED_OPEN
    press()
    assert opened == [1]


def test_the_preview_toast_offers_back_when_there_is_a_way_back_and_its_press_goes_back_off_the_window_thread(
        world, monkeypatch):
    """BETA-AUTO (the ruling's *Go back*): with ↩ Back's version in the state, the 🔥 toast's second button names it;
    its press runs BETA-CHANNEL's `go_back` on a worker, never on the window's thread."""
    said = []
    monkeypatch.setattr(world.win.toasts, "show", lambda message, **kw: said.append((message, kw)))
    world.updates.push(updated="99.0.0.3", back_to="99.0.0.2")
    assert wait_until(lambda: len(said) == 1)
    (_open, _t1, _p1), (label, _tip, press) = said[0][1]["buttons"]
    assert label == strings.PREVIEW_UPDATED_BACK.format(version="99.0.0.2")
    press()
    assert wait_until(lambda: world.updates.called("updates.go_back"))
    assert world.updates.threads["updates.go_back"] is not threading.main_thread()


def test_the_level_is_read_again_only_after_what_it_reads(world, monkeypatch):
    """IK-28 (S19): a `logic` write the level doesn't read (the example sentences) never reads the token store again;
    the selection does — and (BRIDGE-2) Ignore names and the phrase rows, which the band previews behind Automatic's
    band read, each once."""
    reads = []
    monkeypatch.setattr(world.services, "level", lambda: reads.append(1) or ("rare", False))
    world.start()
    assert wait_until(lambda: reads)
    before = len(reads)
    world.services.settings.set({"logic.context": {"count": 3}}, now=True)
    QTest.qWait(80)                                      # window: a write the level doesn't read reads nothing
    assert len(reads) == before
    world.services.settings.set({"logic.selection.band": "rare"}, now=True)
    assert wait_until(lambda: len(reads) == before + 1)
    world.services.settings.set({"logic.ignore_names": True}, now=True)
    assert wait_until(lambda: len(reads) == before + 2)
    world.services.settings.set({"logic.phrase_rows": False}, now=True)
    assert wait_until(lambda: len(reads) == before + 3)
    wait_until(lambda: len(reads) > before + 3, 0.08)
    assert len(reads) == before + 3                                    # once each


def test_a_duty_failure_leaves_the_bar_once_it_is_over(world):
    """HR-23 (E10: `failed` in the bar while it is): a Generate that runs cleanly again, and an update failure looked
    at in Needs you, take their line off the bar (both stay listed)."""
    world.controller.push(state=G.FAILED, message="Generate stopped (exit code 1).", log_path="gen.log")
    assert wait_until(lambda: world.win.bar_failure.isVisibleTo(world.win))
    world.controller.push(state=G.RUNNING, step="Reading your files")
    world.controller.push(state=G.CURRENT)
    assert wait_until(lambda: not world.win.bar_failure.isVisibleTo(world.win))
    failure = U.Failure("The automatic update didn't finish.", 0.0, False, "99.0", "")
    world.updates.push(state=U.FAILED, message=failure.text, version="99.0", needs_you=(failure,))
    assert wait_until(lambda: "didn't finish" in world.win.bar_failure.full())
    world.updates.push(needs_you=(failure._replace(seen=True),))      # looked at (`mark_seen`)
    assert wait_until(lambda: not world.win.bar_failure.isVisibleTo(world.win))


def test_the_update_hands_over_and_the_window_closes(world, monkeypatch):
    quits = []
    monkeypatch.setattr(QApplication, "quit", staticmethod(lambda: quits.append(True)))
    threading.Thread(target=world.services._ask_quit).start()      # the service's on_quit, on its worker
    assert wait_until(lambda: quits and not world.win.isVisible())


# --- the final review's fixes: the quit, Needs you, the bridge ---------------------------------------------------- #
class _Analyzer:
    """A scripted analyzer child for a real Generate controller: the test feeds its lines and ends it."""
    returncode = None

    def poll(self):
        return self.returncode


def _line(record):
    import json
    return json.dumps(record) + "\n"


def _writing_generate(registry):
    """A real Generate controller on `registry` whose run has told it *Writing your list* (past its cancel point)."""
    controller = G.GenerateController(registry, settle=0)
    holder = {}

    def launcher(run):
        holder["run"] = run
        run.started(_Analyzer())
    controller.request("ja", argv=["analyzer.py", "--progress-json"], launcher=launcher)
    assert wait_until(lambda: "run" in holder)
    holder["run"].feed(_line({"type": "progress", "step": "Writing your list", "done": None, "total": None}))
    return holder["run"]


def test_closing_while_generate_writes_your_list_keeps_the_window_until_it_ends(world):
    """E20 ("Generate is cancelled cleanly (the last good journey kept)"): a Generate past its cancel point can't stop,
    and the process's exit would cut it between the list and the journey (its output pipe closes). The window stays
    with one line, as for an Anki write, and closes by itself when the run ends."""
    world.start()
    run = _writing_generate(world.registry)
    assert _bar_shows(world, "Writing your list")
    world.win.close()
    assert world.win.isVisible()
    assert world.win.bar_line.full() == strings.QUIT_FINISHING_LIST
    QTest.qWait(60)                                      # window: the close may not cancel the writing run
    assert not run.job.cancelled and run.job.state == "running"
    run.feed(_line({"type": "result", "contract": 1, "ok": True, "ran": True}))
    run.ended(0)
    assert wait_until(lambda: not world.win.isVisible())


def test_while_the_window_waits_at_quit_generate_and_the_update_sheet_are_off(world):
    """No control that does nothing: while the window waits for a write to end, Generate's click and *Update now*
    are refused (nothing new starts) — so the header's Generate and the update sheet's actions are disabled."""
    world.start()
    _offer(world)
    assert wait_until(lambda: not world.d.update_mark.isHidden())
    world.win.open_update_sheet()
    assert wait_until(lambda: world.d.sheet.isVisible())
    write = _anki_write(world.registry)
    assert _bar_shows(world, A.JUNBAN_LABEL)
    assert world.d.generate.button.isEnabled() and world.d.sheet.buttons["start"].isEnabled()
    card_starts = [b for b in world.d.cards.findChildren(QPushButton) if b.property("action") == "start"]
    assert card_starts and all(b.isEnabled() for b in card_starts)      # Needs you's *Install the update*
    world.win.close()
    assert world.win.isVisible()
    assert not world.d.generate.button.isEnabled()
    assert not world.d.sheet.buttons["start"].isEnabled() and not world.d.sheet.buttons["skip"].isEnabled()
    assert not any(b.isEnabled() for b in card_starts)
    world.controller.push(state=G.STALE)                             # a new state never turns it back on
    QTest.qWait(30)                                      # window: the new state is delivered by now
    assert not world.d.generate.button.isEnabled()
    write.finish()
    assert wait_until(lambda: not world.win.isVisible())


def test_opening_needs_you_marks_a_generate_failure_seen_and_keeps_it_listed(world):
    """P1.2-1 (E10): a failure looked at stops counting. Opening Needs you marks the bar's failures seen — Generate's
    and the command line's, not only the update's — so the badge goes to 0 while the entry stays listed."""
    world.controller.push(state=G.FAILED, message="Generate stopped (exit code 1).", log_path="gen.log")
    needs = world.win.tab_buttons["needs"]
    assert wait_until(lambda: needs.count == 1)
    world.win.show_tab("needs")
    assert wait_until(lambda: needs.count == 0)
    assert not needs.isHidden()
    assert [e.text for e in world.status.snapshot().needs_you] == ["Generate stopped (exit code 1)."]


def test_an_update_failures_logs_button_opens_the_folder_its_report_is_in(world, monkeypatch, tmp_path):
    """The update's report is written beside the install (`updater.report_path`), not in the logs folder: *Open the
    logs folder* on its Needs you card opens the report's folder (a9.1: the bar's own chip went)."""
    opened = []
    monkeypatch.setattr(os, "startfile", lambda path: opened.append(path), raising=False)
    (tmp_path / "logs").mkdir()
    world.status.refresh()
    report = tmp_path / "debug" / "update_report.txt"
    failure = U.Failure("The automatic update didn't finish (exit code 3).", 0.0, False, "99.0", str(report))
    world.updates.push(state=U.FAILED, message=failure.text, version="99.0", needs_you=(failure,))
    cards = world.d.cards
    assert wait_until(lambda: len(cards.cards) == 1 and "didn't finish" in world.win.bar_failure.full())
    buttons = {b.text(): b for b in cards.cards[0].findChildren(QPushButton)}
    buttons[strings.BAR_LOGS].click()
    if os.name == "nt":                                         # (one press at a time: the first open ends first —
        assert wait_until(lambda: len(opened) == 1)             # opened on its worker, ended back on the window's thread)
    assert wait_until(lambda: not world.win.presses.any_live())
    if os.name == "nt":
        assert opened == [str(tmp_path / "debug")]


def test_after_the_window_closed_a_duty_change_reaches_none_of_its_slots(world, monkeypatch):
    """At quit `shutdown` runs on the window's thread after its loop ended, so a service's callback then reaches the
    window's slots directly: a Generate dropped at quit would start a journey look and a token-store read as the
    process exits. Once the window is closed, nothing a service says reaches it."""
    reads = []
    monkeypatch.setattr(world.services, "journey_exists", lambda: reads.append("journey") or False)
    monkeypatch.setattr(world.services, "level", lambda: reads.append("level") or ("rare", False))
    world.win.close()
    assert not world.win.isVisible()
    for state in (G.State(G.RUNNING, "Counting words", 1, 2, None, None, 1, 50),
                  G.State(G.STALE, None, None, None, None, None, None, 51)):
        for callback in list(world.controller.subscribers):
            callback(state)                                         # on this (the window's) thread, as at quit
    QTest.qWait(80)                                      # window: a look or a read would be asked by now
    assert reads == []


def test_the_quit_wait_ends_before_a_new_start_stops_waiting_for_the_claim():
    """A start while the window waits at quit finds the claim free in time: the wait's cap is under the next start's
    `WAIT_FOR_FIRST_S`, and within E20's "a few seconds"."""
    from app.qt import single
    assert shell.QUIT_FINISH_WAIT <= 8.0 and shell.QUIT_FINISH_WAIT < single.WAIT_FOR_FIRST_S


def test_a_start_after_the_quit_began_starts_no_duty(qapp):
    """A close in the moment the duties are being made: the window's `ready` asks `start()` after the quit began —
    nothing starts (the update's last outcome isn't consumed, no chore's timer is armed)."""
    log = []
    registry = JobRegistry()
    services = shell.Services(registry=registry, status=StatusService(registry, reader=QuietReader()),
                              controller=FakeController(log), updates=FakeUpdates(log),
                              automation=FakeAutomation(log), chores=FakeChores(log))
    assert services.begin_quit()
    assert services.start() is False
    assert not [n for n in log if n in ("updates.begin", "automation.started", "chores.started", "controller.check")]
    services.shutdown(0.1)
    assert "chores.close" not in log


class _Timer:
    def __init__(self, delay, call):
        self.delay, self.call, self.cancelled = delay, call, False

    def cancel(self):
        self.cancelled = True


def test_a_close_in_the_first_seconds_spawns_nothing(qapp, monkeypatch, tmp_path):
    """The chores' start-up timers (the store's helper at 1.5 s, Connect's notice at 2.5 s) are taken back as the quit
    begins — the window may stay up a while for a write — and one already ringing does nothing: no helper is spawned
    for a window that is closing."""
    import sys
    from app import library_store, path_utils, token_index
    monkeypatch.delenv("SURASURA_NO_UI_TIMERS", raising=False)
    monkeypatch.setitem(sys.modules, "modules.koe", None)
    monkeypatch.setattr(path_utils, "write_install_note", lambda *a, **k: None)
    monkeypatch.setattr(token_index, "prepare_preview", lambda *a, **k: None)
    looked = []
    monkeypatch.setattr(library_store, "check_mode", lambda *a, **k: looked.append(1) or ("none", ""))
    monkeypatch.setattr(library_store, "maintain_at_close", lambda language: None)
    timers, log = [], []
    registry = JobRegistry()
    services = shell.Services(registry=registry, status=StatusService(registry, reader=QuietReader()),
                              controller=FakeController(log), updates=FakeUpdates(log),
                              automation=FakeAutomation(log))
    services.chores = C.Chores(registry, services.settings, "ja", update_staged=lambda: False,
                               timer=lambda delay, call: timers.append(_Timer(delay, call)) or timers[-1],
                               log_folder=str(tmp_path / "logs"))
    assert services.start()
    armed = list(timers)
    assert C.START_MAINTAIN in [t.delay for t in armed]
    services.begin_quit()
    assert all(t.cancelled for t in armed)
    for t in armed:
        t.call()                                                    # one that rang just as the quit began
    assert services.chores.worker.idle(5)
    assert looked == []
    services.shutdown(0.1)


def test_a_language_switch_after_the_quit_began_reaches_no_duty(qapp):
    """E20: once the quit began (the window may still be up), a language switch asks no duty for anything."""
    log = []
    services = _services_only(log)
    services.begin_quit()
    services.language_changed("zh")
    assert "automation.language_changed" not in log and "chores.language_changed" not in log
    services.shutdown(0.1)
