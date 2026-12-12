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
CUSTOM = {k: v for k, v in REAL.items() if k != "drama"}     # Real speech, then Drama back to Normal: what is saved
MOVIE = "LowPriority/phrases_sample.srt"     # rp2-ja's title the learner calls a movie (*What is it?*)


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
    assert wait_until(lambda: _lines_saved() == CUSTOM, 10), "Drama back to Normal is never kept in the file"
    assert levels.presets.value() == "custom" and "custom" in levels.presets.values()
    assert catalog.words_of(view.row, saved(), page.language) == "Custom"


_SET_MOVIE = r'''
import sys
from app import library_store
from app.path_utils import get_data_path, get_user_files_path
s = library_store.open_store("ja", get_data_path("ja"), get_user_files_path("ja"))
work = s.conn.execute("SELECT work_id FROM items WHERE rel_path = ?", (sys.argv[1],)).fetchone()[0]
s.set_media_type([work], "movie")
print(s.media_type(work)[0])
s.close()
'''


def _first_lines(root):
    """{word: the file of its first line} in the list a Generate wrote (Src 1, the journey's first line)."""
    with open(os.path.join(root, "results", "priority_learning_list.csv"), encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    n = sum(1 for c in rows[0] if c.startswith("Src "))
    return ({(r["Word"], r["Reading"]): r["Src 1"] for r in rows},
            {(r["Word"], r["Reading"]) for r in rows if any(r[f"Src {i}"] == MOVIE for i in range(1, n + 1))})


def test_the_lines_the_window_saved_move_a_words_first_line_to_the_movie(tmp_path):
    """The Generate half: rp2-ja Generated with every line Normal, then one title made a movie through the store and
    settings.json holding what the window wrote above (Real speech minus Drama): a word met both in that title and
    elsewhere now shows its first line from the movie, where before it showed it from another title — and no word's
    first line leaves the movie. Wrong, the setting is saved and never read (the journey unchanged)."""
    root = str(tmp_path)
    cases.build(root, "rp2-ja")
    cases.generate(root, "rp2-ja")
    before, in_movie = _first_lines(root)
    assert in_movie, "rp2-ja has words met in the movie's title"
    p = subprocess.run([sys.executable, "-c", _SET_MOVIE, MOVIE], cwd=cases.REPO, env=cases.child_env(root),
                       capture_output=True, text=True, encoding="utf-8")
    assert p.stdout.strip() == "movie", p.stderr[-1500:]
    with open(os.path.join(root, "settings.json"), "w", encoding="utf-8") as f:
        json.dump({"logic": {"sentence_sources": CUSTOM}}, f)
    cases.generate(root, "rp2-ja")
    after, _ = _first_lines(root)
    moved = {w for w in in_movie if before.get(w) != MOVIE and after.get(w) == MOVIE}
    assert moved, "Movie ▲: some word's first line moves to the movie's title"
    assert not {w for w in in_movie if before.get(w) == MOVIE and after.get(w) != MOVIE}, "▲ never pushes one away"
