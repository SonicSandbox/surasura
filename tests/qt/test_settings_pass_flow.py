"""Settings › Anki & mining as a learner walks it (SETTINGS-PASS, 3.0.22; words PROVISIONAL): the real window, its
settings service writing settings.json, the presses and keys a person uses.

The learner looks for the old *Clips cut at once* by its words and finds *While cards are made*; looks for *video
folders* and finds *Videos kept elsewhere*; clears the search, opens More options, moves to *Fast* with the keyboard
and chooses it; a window opened after shows Fast. What a wrong answer would cost: a row the old words no longer find
(the learner thinks the setting is gone), a pick that never reaches settings.json, or one written under the old keys
that the next start reads back as Automatic.
"""
import json

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app import settings_manager
from app.qt import settings_catalog as catalog
from tests.qt.conftest import wait_until
from tests.qt.test_drag import _stones_sheet, world  # noqa: F401  (the stones' sheet, the window)


def open_settings(win):
    win.show_tab("settings")
    page = win.settings_page
    assert wait_until(lambda: page.built, 20)
    QApplication.processEvents()
    return page


def shown(page):
    return {row_id for row_id, view in page.rows.items() if view.isVisibleTo(page)}


def open_more(page):
    if "ahead" not in page.folds():                   # S2: *While cards are made* is Ahead's fold's
        page.slabs["ahead"].more.click()


def saved():
    """settings.json as written, or None while it can't be read: on Windows a file `os.replace` just named can still
    refuse an open (PermissionError) while the rename's own handle closes (FLAKES 2026-11-05 #7), so callers wait on it."""
    try:
        with open(settings_manager.get_settings_path(), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def test_a_learner_finds_the_moved_rows_by_their_words_picks_fast_by_keyboard_and_a_new_window_shows_it(world):
    seed, win, _writer = world()
    win.services.settings.set({"connect_enabled": True, "connect_clip_cuts": 3})    # an old file: 3 clips = Automatic
    assert win.services.settings.flush(10)
    page = open_settings(win)
    search = page.search.edit

    QTest.keyClicks(search, "clips")
    assert wait_until(lambda: "connect_card_pace" in shown(page), 5), "the old words find the new row"
    assert shown(page) == set(catalog.find("clips", win.services.settings.get(), page.language, page._found))
    search.clear()
    QTest.keyClicks(search, "video folders")
    # (S11 Q4: a chapter with a row found brings its picture — S10's Ahead has one)
    assert wait_until(lambda: shown(page) == {"ahead_picture", "connect_video_folders"}, 5)
    search.clear()
    assert wait_until(lambda: "connect_card_pace" not in shown(page), 5), "back under the closed More options"

    open_more(page)
    view = page.rows["connect_card_pace"]
    assert wait_until(lambda: view.isVisibleTo(page), 5)
    choice = view.controls[0]
    assert choice.value() == "auto", "the old pick shows as its choice before any press"
    choice.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(choice, Qt.Key.Key_Right)
    QTest.keyClick(choice, Qt.Key.Key_Space)
    assert choice.value() == "fast"
    assert wait_until(lambda: (saved() or {}).get("connect_card_pace") == "fast", 10), "the pick reaches settings.json"
    on_disk = []
    assert wait_until(lambda: on_disk.append(saved()) or on_disk[-1] is not None, 5)
    assert on_disk[-1].get("connect_clip_cuts") == 3, "the old key is left as it was: only the new one written"

    _seed2, win2, _w2 = world()
    page2 = open_settings(win2)
    open_more(page2)
    assert wait_until(lambda: page2.rows["connect_card_pace"].isVisibleTo(page2), 5)
    assert page2.rows["connect_card_pace"].controls[0].value() == "fast"
