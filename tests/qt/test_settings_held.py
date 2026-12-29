"""The bar says a change isn't saved while another program holds settings.json closed, and stops once it is
(SETTINGS-KEEP). What a wrong answer would cost: a learner who closes Surasura on changes that were never written, told
nothing; a line that stays for good after the file opened; or, closed as Surasura starts, setup opened over a finished
profile, its recommended answers written over the learner's.
"""
import os

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication

from app.qt import first_run, shell, strings
from app.services import settings as settings_service
from tests import services_helpers as h
from tests.qt.conftest import wait_until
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


FINISHED = {"onboarding_completed": True, "setup_seen": "3.0", "target_language": "zh", "words_per_day": 9,
            "paused": ["miner"]}


@pytest.mark.parametrize("profile", ["finished", "unfinished"])
def test_a_file_closed_as_surasura_starts_holds_setup_and_the_duties_until_it_is_read(qapp, monkeypatch, profile):
    monkeypatch.setattr(settings_service, "READ_WAIT", 0.1)
    learner = {**FINISHED, "onboarding_completed": profile == "finished"}
    h.write_settings(learner)
    made = []
    with h.Closed(h.settings_path()):
        services = shell.Services()
        monkeypatch.setattr(services, "make_duties", lambda: made.append(services.settings.get()["target_language"]))
        monkeypatch.setattr(shell.ShellWindow, "_attach_duties", lambda self: None)
        monkeypatch.setattr(services, "start", lambda: False)
        win = shell.open_window(qapp, services)
        win.resize(1280, 800)
        win.show()
        try:
            win.start_duties()
            QApplication.processEvents()
            assert win.bar_line.full() == strings.SETTINGS_UNREAD
            assert first_run.opened(win) is None and made == [] and not services.setup_open.is_set()
        except BaseException:
            win.close()
            raise
    try:
        assert wait_until(lambda: made == ["zh"], 10), made
        assert (first_run.opened(win) is None) == (profile == "finished")
        assert services.paused == {"miner"}
        assert win.bar_line.full() != strings.SETTINGS_UNREAD
        assert h.read_settings() == learner
    finally:
        win.close()
        services.shutdown(0.5)
