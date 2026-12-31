"""SMALL-24: *✓ Saved* is never said of a change that isn't in the file yet, and no chapter of Settings is cut at the
right in the smallest window. What a wrong answer would cost: a learner who believes the toast and closes, the change
lost; choices (*Large* of *Word size*) that can't be reached at text size L."""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QApplication

from app import theme
from app.qt import settings_strings as S
from app.qt import style
from tests import services_helpers as h
from tests.qt.conftest import wait_until
from tests.qt.test_drag import world  # noqa: F401 (a fixture)

SIZE = "journey_word_size"


def _settings(world, language, size=(1280, 900)):     # noqa: F811
    """The real window on its Settings tab, every chapter built, its settings written."""
    h.write_settings({"target_language": language, "text_size": "M"})
    _seed, win, _writer = world(language=language, size=size)
    win.services.settings.set({SIZE: "m"})
    assert win.services.settings.flush(10)
    win.show_tab("settings")
    page = win.mount_settings()
    assert wait_until(lambda: page.built, 30)
    return win, page


def _pick(page, value):
    page.rows[SIZE].controls[0].changed.emit(value)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_toast_says_saving_until_the_closed_file_is_written_then_saved(world, language):     # noqa: F811
    win, page = _settings(world, language)
    toasts = win.toasts
    with h.Closed(h.settings_path()):
        _pick(page, "l")
        assert toasts.alive and toasts.text == S.SAVING                       # at the press, never a wait
        undo = toasts.card.buttons[0]
        at = undo.mapTo(win, QPoint(0, 0))
        assert not wait_until(lambda: toasts.text != S.SAVING, 1.0)           # (held: the claim never comes)
    assert wait_until(lambda: toasts.text == S.SAVED, 10)
    assert h.read_settings()[SIZE] == "l"
    assert undo.isVisible() and undo.mapTo(win, QPoint(0, 0)) == at           # its Undo didn't move under the pointer


def test_undo_pressed_while_the_file_is_closed_puts_the_setting_back(world):     # noqa: F811
    win, page = _settings(world, "ja")
    with h.Closed(h.settings_path()):
        _pick(page, "l")
        assert win.toasts.text == S.SAVING
        win.toasts.card.buttons[0].click()
        assert not win.toasts.alive and win.services.settings.get()[SIZE] == "m"
        assert page.rows[SIZE].controls[0].value() == "m"
    assert win.services.settings.flush(10) and h.read_settings()[SIZE] == "m"
    QApplication.processEvents()
    assert not win.toasts.alive                                               # no late *Saved* of what was undone


def test_a_newer_toast_is_not_reworded_and_an_older_landing_never_says_saved_of_a_newer_change(world):     # noqa: F811
    win, page = _settings(world, "ja")
    with h.Closed(h.settings_path()):
        _pick(page, "l")
        page._say_saved()                                                     # a landing heard while a change waits
        assert win.toasts.text == S.SAVING
        win.toasts.show("進撃の巨人 · Ep 3 is in Current")
    assert win.services.settings.flush(10)
    assert not wait_until(lambda: win.toasts.text == S.SAVED, 0.3)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_spoilers_three_tiles_fit_the_smallest_window_at_text_size_large(world, language, qapp):     # noqa: F811
    """One control wider than the view widens the page's one column, and every chapter with it. Offscreen has no real
    fonts, so the tiles are asked without their words: the stones and the paddings alone were 87 px too wide (every
    chapter with real fonts, at S, M and L: the register's probe)."""
    win, page = _settings(world, language, theme.WINDOW_MIN)
    style.apply(qapp, style.current()[0], "L", language)
    page.restyle()
    page._settle()
    QApplication.processEvents()
    row = page.rows["spoilers"]
    tiles = row.controls[0]
    least = sum(t.slot.minimumSizeHint().width() + t.layout().contentsMargins().left() + t.layout().contentsMargins().right()
                for t in tiles.tiles) + tiles.layout().spacing() * (len(tiles.tiles) - 1)
    room = page.scroll.viewport().width()
    for box in (page.body.layout(), page.slabs["spoil"].main_box, row.layout()):
        m = box.contentsMargins()
        room -= m.left() + m.right()
    assert len(tiles.tiles) == 3 and least <= room, (least, room)


def test_library_folders_door_goes_under_its_part_when_narrow_and_back_beside_it_when_wide(world):     # noqa: F811
    _win, page = _settings(world, "ja")
    row = page.rows["library_folders"]
    part, door = page.custom_row("library_folders"), next(iter(row.doors.values()))
    m = row.layout().contentsMargins()
    room = m.left() + m.right() + row._across()
    for width, under in ((room - 4, True), (room + 4, False), (room - 4, True)):
        row.arrange(width)
        row.slot.adjustSize()
        row.slot.layout().activate()
        assert (door.y() >= part.geometry().bottom()) is under and (door.x() > part.x()) is not under, width
        assert row.minimumSizeHint().width() < room                           # it never holds the page that wide
    assert door.width() < part.width()                                        # its own size, not stretched
