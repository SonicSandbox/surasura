"""Settings' row for mining that leaves the PC usable (Michi-LP, 2026-11-18; SETTINGS-PASS, 3.0.22; words PROVISIONAL).

- *While cards are made* (not shown since FRICTION-SETTINGS, its key still read): Quiet · Automatic · Fast — one row for what *Clips cut at
  once* and App's Beta *Run Anki Miner at low priority* asked (both retired, the Beta list with them: it held only the
  switch). The battery rule is in its ?, never a number on a choice ("Automatic · 1 here" read as nothing).
- A learner's old picks show as their choice before any press, and a pick writes the one key.

What a wrong answer would cost: a choice that shows Automatic for a learner who had Quiet (low priority) on; a pick that
writes the old keys back (or nothing); a switch left under a Beta name with nothing in it.
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QLabel

from tests.qt.test_settings_page import ALL_ON, EVERYTHING, Recorder, _no_direct_save, make_page  # noqa: F401


def _beta_names(page):
    return [w for w in page.findChildren(QLabel)
            if w.objectName() == "settingsgroup" and w.accessibleName() == "Beta" and w.isVisibleTo(page)]


@pytest.mark.parametrize("found", [EVERYTHING, EVERYTHING - {"modules.irodori"}])
def test_no_beta_list_is_left_with_nothing_in_it(qapp, found):
    page, _store = make_page(ALL_ON, "ja", found=found)
    assert "connect_low_priority" not in page.rows and "connect_clip_cuts" not in page.rows
    assert _beta_names(page) == []


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("saved, shown", [({}, "auto"), ({"connect_low_priority": True}, "quiet"),
                                          ({"connect_clip_cuts": 6}, "fast"), ({"connect_card_pace": "quiet"}, "quiet")])
def test_while_cards_are_made_is_not_shown_and_its_key_and_old_picks_still_read(qapp, language, saved, shown):
    # FRICTION-SETTINGS (2026-12-18): the row went (automatic already, lighter on battery by itself) — never drawn, with
    # Connect on or off, while a learner's old pick (or a hand-written settings.json value) still sets the pace
    from app import settings_manager
    from app.qt import settings_catalog
    for connect in (True, False):
        page, _store = make_page(dict(ALL_ON, connect_enabled=connect, **saved), language)
        assert "connect_card_pace" not in page.rows
    assert "connect_card_pace" in settings_catalog.NOT_SHOWN
    assert settings_manager.card_pace(dict(ALL_ON, **saved)) == shown
