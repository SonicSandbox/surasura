"""The bar says a change isn't saved while another program holds settings.json closed, and stops once it is
(SETTINGS-KEEP). What a wrong answer would cost: a learner who closes Surasura on changes that were never written, told
nothing; a line that stays for good after the file opened; or, closed as Surasura starts, setup opened over a finished
profile, its recommended answers written over the learner's.
"""
import os
import threading

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication

from app.qt import first_run, shell, strings, style
from app.services import settings as settings_service
from tests import services_helpers as h
from tests.qt.conftest import wait_until
from tests.test_library_store_support import migrated
from tests.qt.test_needs_you import world  # noqa: F401 (the fixture)


def test_the_bar_says_a_change_waits_for_a_closed_file_until_it_is_written(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(settings_service, "SAY_AFTER", 0.3)
    _seed, win, _writer, _ny = world()
    settings = win.services.settings
    assert settings.flush(10)
    if not os.path.exists(h.settings_path()):
        h.write_settings({"target_language": "ja"})
    before = h.read_settings()
    with h.Closed(h.settings_path()):
        settings.set({"words_per_day": 7})
        assert wait_until(lambda: win.bar_line.full() == strings.SETTINGS_HELD, 10)
        assert settings.get()["words_per_day"] == 7
    assert wait_until(lambda: win.bar_line.full() != strings.SETTINGS_HELD, 10)
    assert h.read_settings() == {**before, "words_per_day": 7}


@pytest.mark.parametrize("opens", ["as its library is made", "before the window is made", "before its first frame", "later"])
def test_a_chinese_profiles_window_is_whole_however_late_its_file_opens(qapp, monkeypatch, opens):
    """The services are made from the defaults (Japanese, nothing paused): opened again a moment later, before the window
    listens, the file left a Chinese window on the Japanese library, empty, with the paused circles running."""
    monkeypatch.setattr(settings_service, "READ_WAIT", 0.1)
    store = migrated("zh")
    h.write_settings({**FINISHED, "text_size": "L", "known_score": "sentences"})
    made, looked = [], []
    monkeypatch.setattr(shell.Services, "make_duties", lambda self: made.append(self.language))
    monkeypatch.setattr(shell.Services, "start", lambda self: False)
    monkeypatch.setattr(shell.ShellWindow, "_attach_duties", lambda self: None)
    monkeypatch.setattr(shell.ShellWindow, "_start_looks",
                        lambda self: looked.append(self.services.settings.unread))
    closed = h.Closed(h.settings_path())
    services = win = None

    def open_it(settings=None):
        closed.release()
        assert h.until(lambda: not (settings or services.settings).unread, 10)
    real, asked = shell.library_for, []

    def library_for(language, settings, *a, **kw):
        asked.append(language)
        if opens == "as its library is made" and len(asked) == 1:
            open_it(settings)
        return real(language, settings, *a, **kw)
    monkeypatch.setattr(shell, "library_for", library_for)
    try:
        services = shell.open_services()
        assert services.settings.unread == (opens != "as its library is made") and services.language == "ja"
        if opens == "before the window is made":
            open_it()
        win = shell.open_window(qapp, services)
        win.first_frame.connect(win.start_duties)
        win.resize(1280, 800)
        if opens == "before its first frame":
            open_it()
        win.show()
        if opens == "later":
            assert wait_until(lambda: win.bar_line.full() == strings.SETTINGS_UNREAD, 10)
            assert looked == [] and made == []
            open_it()
        page = win.page_widgets["current"]
        assert wait_until(lambda: page.view_model is not None and page.view_model.state == "full", 20)
        assert (win.language, services.language, services.library.language) == ("zh", "zh", "zh")
        assert wait_until(lambda: made == ["zh"], 10), made
        assert services.paused == {"miner"} and win.phase.paused == {"miner"}
        assert style.current()[1:] == ("L", "zh") and win.words.card.score == "sentences"
        assert looked and not any(looked)
        assert win.bar_line.full() != strings.SETTINGS_UNREAD
    finally:
        closed.release()
        if win is not None:
            win.close()
        if services is not None:
            services.shutdown(2.0)
        store.close()


def test_the_re_read_check_waits_for_the_learners_settings(monkeypatch):
    """By the defaults it would answer for Japanese, or for a tokenizer the learner changed: every file read again."""
    from app import token_index
    monkeypatch.setattr(settings_service, "READ_WAIT", 0.1)
    h.write_settings({"target_language": "zh"})
    asked, signed = [], []
    monkeypatch.setattr(token_index, "build_signature",
                        lambda language, settings=None, **_kw: signed.append(settings["target_language"]) or language)
    monkeypatch.setattr(token_index, "whole_read_needed", lambda language, _sig: asked.append(language))
    with h.Closed(h.settings_path()):
        settings = settings_service.SettingsService()
        check = threading.Thread(target=shell.reread_check, args=(None, "ja", settings), daemon=True)
        check.start()
        check.join(0.6)
        assert asked == [] and check.is_alive()
    check.join(10)
    assert asked == ["zh"] and signed == ["zh"]


FINISHED = {"onboarding_completed": True, "setup_seen": "3.0", "target_language": "zh", "words_per_day": 9,
            "paused": ["miner"]}


@pytest.mark.parametrize("profile", ["finished", "unfinished"])
def test_a_file_closed_as_surasura_starts_holds_setup_and_the_duties_until_it_is_read(qapp, monkeypatch, profile):
    monkeypatch.setattr(settings_service, "READ_WAIT", 0.1)
    learner = {**FINISHED, "onboarding_completed": profile == "finished"}
    h.write_settings(learner)
    made, scanned = [], []
    monkeypatch.setattr(shell.ShellWindow, "scan_covers", lambda self: scanned.append(True))
    with h.Closed(h.settings_path()):
        services = shell.Services()
        monkeypatch.setattr(services, "make_duties", lambda: made.append(services.settings.get()["target_language"]))
        monkeypatch.setattr(shell.ShellWindow, "_attach_duties", lambda self: None)
        monkeypatch.setattr(services, "start", lambda: False)
        win = shell.open_window(qapp, services)
        win.resize(1280, 800)
        win.show()
        try:
            win.first_frame.connect(win.start_duties)          # (as `main` does)
            assert wait_until(lambda: win._first_painted, 10)
            for _ in range(5):
                QApplication.processEvents()
            assert win.bar_line.full() == strings.SETTINGS_UNREAD
            assert first_run.opened(win) is None and made == [] and not services.setup_open.is_set()
            assert scanned == [], "nothing that runs by itself, on the defaults"
        except BaseException:
            win.close()
            raise
    try:
        assert wait_until(lambda: made == ["zh"], 10), made
        assert (first_run.opened(win) is None) == (profile == "finished")
        assert services.paused == {"miner"} and scanned == [True]
        assert win.bar_line.full() != strings.SETTINGS_UNREAD
        assert h.read_settings() == learner
    finally:
        win.close()
        services.shutdown(0.5)
