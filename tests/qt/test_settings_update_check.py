"""UPDATE-SAYS (3.0.25): Settings › App's version row says when the update check couldn't check, with *Check again*.

A Send report (3.0.23) showed no offer after a release was published, and Settings had no way to try again but a
restart. What a wrong answer would cost: a failed check that still looks like "up to date"; a *Check again* that freezes
the window (the check is a network call: a worker's), does nothing visible when pressed (Sonic's rule: every press reacts
at once — pending → running → done), asks GitHub twice from a double click, or leaves a found release unoffered; the row
shown while *Check for updates* is off (a press that could do nothing).

The page is the real Settings page; the update service is the real one, its GitHub stood in for at
`update_checker.get_update_info` (the checker's own failures and fallback are `tests/test_update_check_says.py`'s).
"""
import threading
import time

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication

from app import update_checker
from app import updater
from app.qt import press as qpress
from app.qt import settings_strings as S
from app.services import updates as U
from app.services.jobs import JobRegistry
from tests.qt.conftest import wait_until
from tests.qt.test_settings_live import Fakes, make  # noqa: F401
from tests.qt.test_settings_page import _no_direct_save  # noqa: F401 (the autouse guard)
from tests.test_services_updates import _app_release

RESET = time.mktime((2026, 12, 5, 1, 52, 0, 0, 0, -1))


@pytest.fixture
def fakes(monkeypatch):
    return Fakes(monkeypatch)


class GitHub:
    """`get_update_info` stood in for: each answer in turn — "busy" / "offline" (a failure, told through `failure`),
    None (no release: up to date) or an UpdateInfo — each call recorded with its thread; `gate` holds an answer."""

    def __init__(self, monkeypatch):
        self.answers = []
        self.calls = []
        self.gate = threading.Event()
        self.gate.set()
        monkeypatch.setattr(update_checker, "get_update_info", self.get)
        monkeypatch.setattr(updater, "can_auto_apply", lambda info=None: True)
        monkeypatch.delenv("SURASURA_NO_UPDATE_CHECK", raising=False)

    def get(self, *args, failure=None, **kwargs):
        self.calls.append(threading.current_thread() is threading.main_thread())
        assert self.gate.wait(10)
        answer = self.answers.pop(0) if self.answers else None
        if answer in ("busy", "offline", "certificate"):
            failure.append(update_checker.CheckFailure(answer, "HTTP 403 rate limit exceeded",
                                                       RESET if answer == "busy" else None))
            return None
        return answer


def page_with(fakes, monkeypatch, answers, data=None):
    """The Settings page over the real update service, its first check already run (`answers[0]`)."""
    github = GitHub(monkeypatch)
    github.answers = list(answers)
    page, store, shell = make(fakes, data)
    page.fold("app")                                  # (S2: the version row is App's fold's)
    service = U.UpdateService(store, JobRegistry(), on_quit=lambda: None, open_url=lambda url: None)
    shell.services.updates = page.live.services.updates = service
    page.bridge.attach(updates=service)
    shell.sheets = []
    shell.open_update_sheet = lambda: shell.sheets.append(service.state().version)
    service.check(now=True)
    return page, shell, service, github


def parts(page):
    return page.live.parts["version"]


def shown(page):
    p = parts(page)
    return p["failed"].isVisibleTo(page), p["why"].isVisibleTo(page), p["again"].isVisibleTo(page)


def test_a_failed_check_shows_on_the_version_row_with_why_and_when_behind_its_question_mark(qapp, fakes, monkeypatch):
    page, shell, service, github = page_with(fakes, monkeypatch, ["busy"])
    failed = service.state().check_failed
    assert wait_until(lambda: shown(page) == (True, True, True))
    p = parts(page)
    assert p["failed"].words() == S.UPDATE_CHECK_FAILED
    at, reset = time.strftime("%H:%M", time.localtime(failed.at)), time.strftime("%H:%M", time.localtime(RESET))
    assert p["why"].toolTip() == (f"GitHub was busy and turned the check away. Tried at {at}. "
                                  f"It takes checks again from {reset}.")
    assert p["again"].toolTip() == S.UPDATE_CHECK_AGAIN_TIP and p["copy"].isVisibleTo(page)


def test_offline_says_offline_with_no_reset_and_up_to_date_shows_nothing(qapp, fakes, monkeypatch):
    page, shell, service, github = page_with(fakes, monkeypatch, ["offline"])
    assert wait_until(lambda: shown(page) == (True, True, True))
    assert parts(page)["why"].toolTip().startswith("Couldn't reach GitHub: are you offline? Tried at ")
    assert "It takes checks again" not in parts(page)["why"].toolTip()
    page, shell, service, github = page_with(fakes, monkeypatch, ["certificate"])
    assert wait_until(lambda: shown(page) == (True, True, True))
    said = parts(page)["why"].toolTip()                                # GitHub answered: never "are you offline?"
    assert "certificate" in said and "releases" in said and "offline" not in said and "Tried at " in said
    quiet, _shell, _service, _github = page_with(fakes, monkeypatch, [None])
    QApplication.processEvents()
    assert shown(quiet) == (False, False, False)                       # up to date: as before, the version and Copy


def test_check_for_updates_off_hides_the_row(qapp, fakes, monkeypatch):
    page, shell, service, github = page_with(fakes, monkeypatch, ["busy"], data={"update_check_enabled": False})
    service._check()                                  # (the switch is the page's: a failure from before it was off)
    QApplication.processEvents()
    assert service.state().check_failed is not None and shown(page) == (False, False, False)


def test_check_again_reacts_at_once_checks_on_a_worker_once_and_says_up_to_date(qapp, fakes, monkeypatch):
    """Pending → running → done: the press is live in the frame of the click (its arc), the check runs on a worker —
    a second click meanwhile asks nothing — and its answer ends the press: up to date, the row goes and the bar says so."""
    page, shell, service, github = page_with(fakes, monkeypatch, ["busy", None])
    assert wait_until(lambda: shown(page) == (True, True, True))
    github.gate.clear()
    again = parts(page)["again"]
    again.click()
    assert qpress.live(shell, "settings:update-check")                  # at once: before any answer
    again.click()                                                       # a second press while it runs: nothing
    assert wait_until(lambda: len(github.calls) == 2)
    github.gate.set()
    assert wait_until(lambda: not qpress.live(shell, "settings:update-check"))
    assert github.calls == [True, False]              # the start's check (run here on the test's thread), then a worker
    assert wait_until(lambda: shown(page) == (False, False, False))
    assert shell.bar_line.lines[-1] == S.UPDATE_CHECK_LINES["none"]


def test_check_again_that_fails_again_says_so_and_the_question_marks_time_moves(qapp, fakes, monkeypatch):
    page, shell, service, github = page_with(fakes, monkeypatch, ["busy", "offline"])
    assert wait_until(lambda: shown(page) == (True, True, True))
    parts(page)["again"].click()
    assert wait_until(lambda: shell.bar_line.lines and shell.bar_line.lines[-1] == S.UPDATE_CHECK_LINES["failed"])
    assert wait_until(lambda: parts(page)["why"].toolTip().startswith("Couldn't reach GitHub"))
    assert shown(page) == (True, True, True)


def test_check_again_that_finds_the_release_opens_the_usual_offer(qapp, fakes, monkeypatch):
    page, shell, service, github = page_with(fakes, monkeypatch, ["busy", _app_release()])
    assert wait_until(lambda: shown(page) == (True, True, True))
    parts(page)["again"].click()
    assert wait_until(lambda: shell.sheets == ["99.0"])
    assert service.state().state == U.AVAILABLE and service.state().cls == "APP"
    assert wait_until(lambda: shown(page) == (False, False, False))
