"""Settings' example lines are never asked while the Settings page opens (the Settings revamp S6, BUILD-PLAN § 5.2
no. 1): the chapter that shows a line asks, on a worker, after the first build turn. A read at the open would cost
the page's open time (G-SPEED) on every press of the tab."""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication

from app.services import settings_examples as E
from tests.qt.test_settings_page import ALL_ON, make_page


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_settings_page_opens_and_builds_without_asking_for_examples(qapp, monkeypatch, language):
    """A probe: the page made and its first turns run — no example asked, nothing of the library read."""
    asked = []
    monkeypatch.setattr(E, "examples", lambda lang: asked.append(("examples", lang)))
    monkeypatch.setattr(E, "_from_library", lambda lang, *_a: asked.append(("library", lang)))
    page, _store = make_page(ALL_ON, language)
    for _ in range(5):
        QApplication.processEvents()
    assert page.slabs and asked == []
