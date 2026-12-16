"""A chapter's own control for a value row (the Settings revamp, S8a: `settings_page.CONTROLS`).

The chapters draw their choices as tiles, chips and flag pickers. The page still owns every write. A registered
control is only a different drawing of the same row: its change writes the row's keys through the catalog,
*Reset this chapter* puts it back, a write from elsewhere repaints it, and export still carries its key.

What a wrong answer would cost:
- a chapter's tiles that write nothing, or write past the page (no Undo toast);
- a reset that leaves the drawn value at the old choice;
- a value written in the journey's ⚙ that the tiles never show.
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication

from app.qt import settings_catalog as catalog
from app.qt import settings_controls as sc
from app.qt import settings_page as sp
from tests.qt.test_settings_page import ALL_ON, make_page

SPOILERS = (("allowed", "Any"), ("next", "Next episode"), ("none", "None"))


def _tiles(asked):
    """A chapter's factory: the row's value drawn as three tiles; `asked` keeps what it was handed."""
    def factory(row, value, settings, page):
        asked.append((row.id, value, page))
        return sc.ChoiceTiles(SPOILERS, value, tooltip=row.tip, name=row.label)
    return factory


def test_a_registered_control_draws_its_row_and_its_choice_writes_the_rows_key_through_the_catalog(qapp, monkeypatch):
    """The factory gets the row, the value as the kind's control would and the page; its choice is written once,
    as the row's own change, with *✓ Saved*'s Undo."""
    asked = []
    monkeypatch.setitem(sp.CONTROLS, "spoilers", _tiles(asked))
    page, store = make_page(dict(ALL_ON, logic={"spoilers": "next"}), "ja")
    view = page.row("spoilers")
    tiles = view.controls[0]
    assert isinstance(tiles, sc.ChoiceTiles) and tiles.value() == "next"
    assert asked == [("spoilers", "next", page)]
    calls = len(store.calls)
    tiles._choose(2)                                   # *None*
    assert store.calls[calls:] == [({"logic.spoilers": "none"}, None)]
    assert store.get()["logic"]["spoilers"] == "none"
    page.close()


def test_a_registered_control_follows_a_write_from_elsewhere_and_reset_this_chapter(qapp, monkeypatch):
    """`_show_value` sets the drawn value (no write); *Reset this chapter* writes the default and the tiles show it."""
    monkeypatch.setitem(sp.CONTROLS, "spoilers", _tiles([]))
    page, store = make_page(dict(ALL_ON, logic={"spoilers": "next"}), "ja")
    tiles = page.row("spoilers").controls[0]
    calls = len(store.calls)
    store.outside({"logic.spoilers": "allowed"})
    QApplication.processEvents()
    assert tiles.value() == "allowed" and len(store.calls) == calls      # shown, nothing written back
    default = catalog.default_value(catalog.ROW["spoilers"], "ja")
    store.outside({"logic.spoilers": "none" if default != "none" else "next"})
    page.reset_section("spoil")
    store.land()
    QApplication.processEvents()
    assert store.get()["logic"]["spoilers"] == default and tiles.value() == default
    page.close()


def test_a_factory_that_answers_none_leaves_the_kinds_own_control_and_export_still_carries_the_key(qapp, monkeypatch):
    """None: the kind's control (a chapter that draws its row only in some states); the key stays placed, so a
    settings file exported and imported still carries it."""
    from app.services import settings_io
    monkeypatch.setitem(sp.CONTROLS, "spoilers", lambda row, value, settings, page: None)
    page, _store = make_page(dict(ALL_ON, logic={"spoilers": "next"}), "ja")
    control = page.row("spoilers").controls[0]
    assert not isinstance(control, sc.ChoiceTiles) and control.value() == "next"
    assert settings_io.known("logic.spoilers")
    page.close()
