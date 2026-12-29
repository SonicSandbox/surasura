"""Marks kept by the last close, and settings.json still held closed by another program as Surasura starts.

Two changes meet here: the kept marks are written at the start (`hand_marks.start`), and a start on a closed settings file
waits for it (`shell.start_duties`), its window made from the defaults meanwhile (Japanese). Each has its own tests;
these hold both, with the real window, services and files.

What a wrong answer costs a learner of Chinese: the words they marked before the close written into the Japanese known
words, written twice, written while Surasura doesn't know yet whose they are — or lost because the file opened late.
"""
import json

import pytest

pytest.importorskip("PyQt6")

from app import anki_sync
from app.qt import shell, strings
from app.services import settings as settings_service
from app.services import word_marks
from tests import services_helpers as h
from tests.qt.conftest import wait_until
from tests.qt.test_jobs_bar import FakeAutomation, FakeChores, FakeController, FakeUpdates
from tests.qt.test_marks_hold import WORDS, _known, _session  # noqa: F401 (_session: each test a Surasura of its own)
from tests.test_hand_marks import _closed_with, _kept, _new_process
from tests.test_library_store_support import migrated

LEARNER = {"onboarding_completed": True, "setup_seen": "3.0", "target_language": "zh"}


@pytest.fixture
def closed(qapp, monkeypatch):
    """A Chinese learner's finished profile, marks of both languages kept by the last close, and Surasura opened while
    settings.json is held -> (window, services, the hold, what was written: [(language, marks)])."""
    monkeypatch.setattr(settings_service, "READ_WAIT", 0.1)
    store = migrated("zh")
    for language in ("ja", "zh"):
        _known(language, "学校")
        _closed_with(language, [(WORDS[language][0], "known")], [(WORDS[language][1], "ignore")])
    h.write_settings(LEARNER)

    def make_duties(self):
        self.updates, self.controller, self.automation, self.chores = (
            FakeUpdates([]), FakeController([]), FakeAutomation([]), FakeChores([]))
    monkeypatch.setattr(shell.Services, "make_duties", make_duties)
    monkeypatch.setattr(shell.ShellWindow, "_start_looks", lambda self: None)
    written, real = [], word_marks.apply

    def apply(language, marks, **kw):
        marks = list(marks)
        written.append((language, marks))
        return real(language, marks, **kw)
    monkeypatch.setattr(word_marks, "apply", apply)
    hold = h.Closed(h.settings_path())
    services = shell.open_services()                       # (its library the defaults': Japanese)
    win = shell.open_window(qapp, services)
    win.first_frame.connect(win.start_duties)              # (as `main` does)
    win.resize(1280, 800)
    win.show()
    yield win, services, hold, written
    hold.release()
    win.close()
    services.shutdown(2.0)
    store.close()


def _pressed(language):
    return [(WORDS[language][0], "known"), (WORDS[language][1], "ignore")]


def _marked(language):
    return word_marks.states(language, WORDS[language])


BOTH = {language: dict(_pressed(language) + [(WORDS[language][2], None)]) for language in WORDS}


def test_marks_kept_by_the_last_close_wait_for_a_closed_settings_file_then_land_once_each_in_its_language(closed):
    win, services, hold, written = closed
    assert wait_until(lambda: win.bar_line.full() == strings.SETTINGS_UNREAD, 10)
    wait_until(lambda: False, 1.0)
    assert not services.started and written == [], "nothing by itself, on the defaults"
    assert [_kept(language) for language in ("ja", "zh")] == [_pressed("ja"), _pressed("zh")], "and none is lost"
    hold.release()
    assert wait_until(lambda: services.started and _kept("ja") is None and _kept("zh") is None, 20)
    assert services.language == "zh" and wait_until(lambda: win.language == "zh", 10), "the learner's own language, late"
    assert {language: _marked(language) for language in ("ja", "zh")} == BOTH
    assert sorted((language, sorted(marks)) for language, marks in written) == \
        [(language, sorted(_pressed(language))) for language in ("ja", "zh")], "each once"
    with open(anki_sync._known_path("zh"), encoding="utf-8") as f:
        assert WORDS["ja"][0] not in json.dumps(json.load(f), ensure_ascii=False)


def test_closed_again_before_the_file_opened_the_marks_are_the_next_starts(closed):
    win, services, hold, written = closed
    assert wait_until(lambda: win.bar_line.full() == strings.SETTINGS_UNREAD, 10)
    win.close()
    services.shutdown(0.5)
    assert written == [] and [_kept(language) for language in ("ja", "zh")] == [_pressed("ja"), _pressed("zh")]
    hold.release()
    _new_process()
    from app.services import hand_marks
    assert hand_marks.HandMarks().write_kept()
    assert {language: _marked(language) for language in ("ja", "zh")} == BOTH
    assert _kept("ja") is None and _kept("zh") is None
