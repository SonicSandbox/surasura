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
    """A probe: the page made with the sentences chapters attached as the shell attaches them (S12, S6 #14: the
    chapter that imports the service is in the page, so the probe can fail) — its open's first turn asks nothing and
    opens no sentence table or token store; the chapter asks later, through the service only, on a worker."""
    import threading
    from app import sentence_table, token_index
    from app.qt import settings_ch_sentences as sent
    from app.qt import settings_page as sp
    from tests.qt.conftest import wait_until
    main = threading.current_thread()
    asked = []
    monkeypatch.setattr(E, "examples", lambda lang: asked.append(("examples", threading.current_thread() is main)))
    monkeypatch.setattr(E, "_from_library", lambda lang, *_a: asked.append(("library", lang)))
    monkeypatch.setattr(sentence_table, "open_table", lambda *a, **k: asked.append(("open_table", a)))
    monkeypatch.setattr(token_index, "open_reader", lambda *a, **k: asked.append(("open_reader", a)))
    monkeypatch.setattr(sp, "CONTROLS", dict(sp.CONTROLS))
    real = sp.SettingsPage.__init__

    def init(self, *a, **k):
        real(self, *a, **k)
        self.attach_later(sent.attach, (sent.FOCUS_ID,))
    monkeypatch.setattr(sp.SettingsPage, "__init__", init)
    page, _store = make_page(ALL_ON, language, wait=False)
    QApplication.processEvents()                        # the open's first turn: the frame
    assert asked == []
    assert wait_until(lambda: page.built, 20) and wait_until(lambda: bool(asked), 5)
    assert set(asked) == {("examples", False)}          # the service alone, never on the window's thread
