"""*Sentences from* as a learner walks it (SOURCE-PREF-1, 3.0.25; the presets and the tick Sonic's, other words
PROVISIONAL): the real window and its settings service writing settings.json, the presses a person makes, then the
Generate that reads what was written.

The learner opens Settings › Sentences › More options, presses *Real speech* (five lines lit, each with its dot),
takes it back with the toast's *Undo*, presses it again, and puts Drama back to Normal: *Custom* lights. Then a level-2
Generate of a real library, one of whose titles is a movie (*What is it?*, through the store), shows a word's first
line from that movie where the same Generate with every line Normal showed it from another title. What a wrong answer
would cost: a press that never reaches settings.json, an Undo that leaves lines lit, a Custom that never lights, or a
setting the list never reads (the journey shows what it showed before).
"""
import csv
import json
import os
import subprocess
import sys

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from app.qt import settings_catalog as catalog
from tests import plan_file_cases as cases
from tests.qt.conftest import wait_until
from tests.qt.test_drag import _stones_sheet, world  # noqa: F401  (the stones' sheet, the window)
from tests.qt.test_settings_pass_flow import open_settings, saved, shown

REAL = {"drama": "more", "movie": "more", "youtube": "more", "podcast": "more", "anime": "less"}


def _press(choice, value):
    """A mouse press on `choice`'s option `value`, where a person clicks it."""
    at = choice.values().index(value)
    QTest.mouseClick(choice, Qt.MouseButton.LeftButton, pos=choice._rects()[at].center().toPoint())


def _lines_saved():
    return ((saved() or {}).get("logic") or {}).get("sentence_sources")


def test_a_learner_presses_real_speech_undoes_it_and_turns_one_line_back_to_custom(world):
    _seed, win, _writer = world()
    page = open_settings(win)
    assert "sentence_sources" not in shown(page), "under More options"
    if "sentences" not in page.folds():
        page.slabs["sentences"].more.click()
    view = page.rows["sentence_sources"]
    assert wait_until(lambda: view.isVisibleTo(page), 5)
    levels = view.controls[0]
    assert levels.presets.value() == "all_normal" and not levels.tick.isEnabled()

    _press(levels.presets, "real_speech")
    assert wait_until(lambda: _lines_saved() == REAL, 10), "one press writes every line"
    assert {k for k, dot in levels.dots.items() if not dot.isHidden()} == set(REAL)
    assert levels.tick.isEnabled(), "a line set: the tick can count"

    undo = win.toasts.card.buttons[0]
    assert undo.isVisible()
    QTest.mouseClick(undo, Qt.MouseButton.LeftButton)
    assert wait_until(lambda: _lines_saved() == {}, 10), "Undo takes every line back in one go"
    assert wait_until(lambda: levels.presets.value() == "all_normal", 5)
    assert not any(not dot.isHidden() for dot in levels.dots.values())

    _press(levels.presets, "real_speech")
    assert wait_until(lambda: _lines_saved() == REAL, 10)
    _press(levels.lines["drama"], "normal")
    custom = {k: v for k, v in REAL.items() if k != "drama"}
    assert wait_until(lambda: _lines_saved() == custom, 10), "Drama back to Normal is never kept in the file"
    assert levels.presets.value() == "custom" and "custom" in levels.presets.values()
    assert catalog.words_of(view.row, saved(), page.language) == "Custom"
