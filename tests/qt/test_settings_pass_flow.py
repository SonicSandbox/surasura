"""Settings › Anki & mining as a learner walks it (SETTINGS-PASS, 3.0.22; words PROVISIONAL): the real window, its
settings service writing settings.json, the presses and keys a person uses.

The learner looks for *video folders* and finds *Videos kept elsewhere*; clears the search, opens More options,
switches *Trust my subtitles' timing* on with the keyboard; a window opened after shows it on. (*While cards are made*
is not shown since FRICTION-SETTINGS: the old *clips* words find nothing, and the old key is left as it was.) What a wrong answer would cost: a row the old words no longer find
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


def test_a_learner_finds_a_fold_row_by_its_words_switches_it_by_keyboard_and_a_new_window_shows_it(world):
    # FRICTION-SETTINGS (2026-12-18): *While cards are made* is not shown — the old words find no row for it, and the
    # old file's pace key is left as it was; the walk is the fold's *Trust my subtitles' timing* now
    seed, win, _writer = world()
    win.services.settings.set({"connect_enabled": True, "connect_clip_cuts": 3})    # an old file: 3 clips = Automatic
    assert win.services.settings.flush(10)
    page = open_settings(win)
    search = page.search.edit

    QTest.keyClicks(search, "clips")
    assert wait_until(lambda: page._query == "clips", 5)              # (typed: answered once the typing pauses)
    QApplication.processEvents()
    assert "connect_card_pace" not in page.rows and "connect_card_pace" not in shown(page)
    search.clear()
    QTest.keyClicks(search, "video folders")
    # (S11 Q4: a chapter with a row found brings its picture — S10's Ahead has one)
    assert wait_until(lambda: shown(page) == {"ahead_picture", "connect_video_folders"}, 5)
    search.clear()
    assert wait_until(lambda: "connect_trust_timing" not in shown(page), 5), "back under the closed More options"

    open_more(page)
    view = page.rows["connect_trust_timing"]
    assert wait_until(lambda: view.isVisibleTo(page), 5)
    switch = view.controls[0]
    assert switch.value() is False
    switch.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(switch, Qt.Key.Key_Space)
    assert switch.value() is True
    assert wait_until(lambda: (saved() or {}).get("connect_trust_timing") is True, 10), "the press reaches settings.json"
    on_disk = []
    assert wait_until(lambda: on_disk.append(saved()) or on_disk[-1] is not None, 5)
    assert on_disk[-1].get("connect_clip_cuts") == 3, "the old key is left as it was"
    assert settings_manager.card_pace(on_disk[-1]) == "auto"

    _seed2, win2, _w2 = world()
    page2 = open_settings(win2)
    open_more(page2)
    assert wait_until(lambda: page2.rows["connect_trust_timing"].isVisibleTo(page2), 5)
    assert page2.rows["connect_trust_timing"].controls[0].value() is True
