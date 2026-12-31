"""Work counts on the start's small window while a new preview goes in (`app/qt/preview_start.py`; the rules in
`tests/qt/work_counts.py`): opened once, a *Not now* repaints it alone and makes nothing."""
import os

from app import path_utils
from app.qt import preview_start, strings
from tests.qt import work_counts as wc

ICON = os.path.join(os.path.dirname(preview_start.__file__), "..", "assets", "images", "app_icon.png")   # (a test root has none)


@wc.counts("app/qt/preview_start.py:Going", "open", "press", still="a heading, a line and one button: nothing in it scrolls")
def test_the_small_window_opens_once_and_not_now_makes_nothing(qapp, monkeypatch):
    monkeypatch.setattr(path_utils, "get_icon_path", lambda: ICON)
    win = preview_start.Going(qapp, "3.0.29.27")
    try:
        assert not win.windowIcon().isNull()                 # Surasura's own, on the taskbar too
        with wc.measure(win) as opened:
            win.show()
        with wc.measure(win) as pressed:
            win.button.click()
        assert win.not_now.is_set() and win.line.text() == strings.PREVIEW_FIRST_LEAVING
        assert opened.created == 0 and pressed.created == 0, opened.report() + pressed.report()
    finally:
        win._said(("ended", ("stopped", "")))
