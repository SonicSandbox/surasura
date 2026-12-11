"""Settings › Level › *Choose words by* · *Your word list* (WHITELIST WL-4), driven the way a learner walks it in the
real window: Settings opened from the tab, *Word list* clicked on the choice, the picker cancelled, a file the app
can't take refused, the list chosen, its numbers read, *Change ›* on the readout, *Copy* and *See ›* pressed, the list
changed for another file, *Remove…* asked twice (No, then Yes) — Japanese and Chinese, each language its own choice
and its own list (the other language's are on file the whole time and never touched).

What a wrong answer would cost: a cancelled picker that leaves *Word list* lit over nothing (or writes it); a refused
file that still writes the choice; a choice written to the top-level key an older build reads; the level slider,
Automatic's floor, the minimum count or *Mine every word* left lit while the list picks (a learner tuning what does
nothing); the bar's chip still naming a band; numbers from another language; *Remove…* that leaves the choice on a
list that is gone, or moves the other language's list or choice.

The window is `test_jobs_bar`'s real one over the test root's settings.json, the list files and the library maps are
the real idol-story / night-market ones (`tests/Test Resources/<lang>/word_list/`); only the file picker (a native
dialog) and the bands' numbers (the token store's) are stood in for.
"""
import os
import shutil

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app import path_utils, word_list
from app.qt import settings_live, strings
from app.qt import settings_strings as S
from tests.qt.conftest import wait_until
from tests.qt.test_level_menu import PREVIEWS

LISTS = {"ja": "idol.txt", "zh": "night_market.txt"}
OTHER = {"ja": "zh", "zh": "ja"}


def _resource(language, name):
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Test Resources", language,
                        "word_list", name)


@pytest.fixture
def world(qapp, tmp_path, monkeypatch):
    """The real window over a learner whose window is in `language` (set by the test before it starts), the bands'
    numbers stood in for the token store."""
    monkeypatch.setattr(settings_live, "read_previews", lambda settings, language: PREVIEWS)
    made = []

    def make(language):
        other = OTHER[language]
        # the other language already reads by its own list: its file and its choice must never move
        word_list.add(_resource(other, LISTS[other]), other)
        settings_path = path_utils.get_settings_path()
        os.makedirs(os.path.dirname(settings_path), exist_ok=True)
        import json
        with open(settings_path, "w", encoding="utf-8") as f:
            json.dump({"target_language": language, "connect_enabled": True,
                       "strategy_by_language": {other: "list"}, "logic": {"selection": {"min_count": 3}}}, f,
                      ensure_ascii=False)
        dest = word_list.library_path()                  # the last Generate's library map: this language's
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(_resource(language, "library_frequency.json"), dest)
        from tests.qt.test_jobs_bar import World
        w = World(qapp, logs_folder=str(tmp_path / "logs"))
        made.append(w)
        w.start()
        return w
    yield make
    for w in made:
        w.close()


def _settings(world):
    return world.services.settings.get()


def _open_level(world):
    """Settings from its tab, the look answered (the lists found), the Level section in sight."""
    win = world.win
    win.show_tab("settings")
    page = win.settings_page
    assert wait_until(lambda: page.built, 20)
    assert wait_until(lambda: "looked" in page._ctx(), 10)
    page.reveal("strategy")
    QApplication.processEvents()
    return page


def _click_choice(page, value):
    """A learner's click on `value`'s segment of *Choose words by*."""
    control = page.row("strategy").controls[0]
    i = control.values().index(value)
    QTest.mouseClick(control, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     control._rects()[i].center().toPoint())
    QApplication.processEvents()
    return control


def _click(widget):
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
    QApplication.processEvents()


def _lit(page, row_id):
    return all(c.isEnabled() for c in page.row(row_id).controls)


def _greyed(page, row_id):
    return not any(c.isEnabled() for c in page.row(row_id).controls)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_learner_chooses_their_word_list_reads_it_changes_it_and_removes_it(world, language, tmp_path):
    other = OTHER[language]
    w = world(language)
    page = _open_level(w)
    row = page.takes["strategy"].__self__                  # *Your word list* (`settings_word_list.attach`)
    answers = []                                           # what the picker hands back, in turn ("" = Cancel)
    asked = []
    row.open_file = lambda title: asked.append(title) or answers.pop(0)
    other_list = word_list.path(other)
    assert page.row("strategy").controls[0].value() == "freq" and _lit(page, "level")

    # 1. *Word list* with no list yet: the picker first — Cancel puts the choice back, nothing written
    answers.append("")
    control = _click_choice(page, "list")
    assert asked == [S.WL_PICK_TITLE]
    assert control.value() == "freq"
    assert language not in (_settings(w).get("strategy_by_language") or {})
    assert word_list.path(language) is None and not page.row("word_list").isVisibleTo(page)

    # 2. a file the app can't take: said in the bar, the choice back, nothing copied or written
    refused = tmp_path / "単語.pdf"
    refused.write_bytes(b"%PDF-1.7")
    answers.append(str(refused))
    _click_choice(page, "list")
    assert wait_until(lambda: any(t.startswith(S.WL_CANT_READ.split("{")[0]) for t in row.said), 10)
    assert wait_until(lambda: control.value() == "freq")
    assert language not in (_settings(w).get("strategy_by_language") or {}) and word_list.path(language) is None

    # 3. the list chosen: copied in, then the choice written — this language's entry only
    answers.append(_resource(language, LISTS[language]))
    _click_choice(page, "list")
    assert wait_until(lambda: (_settings(w).get("strategy_by_language") or {}).get(language) == "list", 10)
    assert _settings(w)["strategy_by_language"][other] == "list"                # the other language's own, kept
    assert _settings(w).get("strategy") != "list"                               # what an older build reads: never
    assert word_list.path(language) is not None and word_list.path(other) == other_list
    line = word_list.line(language, _settings(w))
    assert line.cells is not None                                               # this language's map: its numbers
    assert wait_until(lambda: page.row("word_list").isVisibleTo(page) and row.grid.isVisibleTo(page), 10)
    assert not page.row("target_coverage").isVisibleTo(page)
    assert row.name.text() == line.name and row.size.text() == S.WL_WORDS.format(n=line.entries)
    assert row.caution.isVisibleTo(page) and row.caution.text() == S.WL_CAUTION and row.about.isVisibleTo(page)
    assert {cell: row.cells[cell][0].text() for cell in row.cells} == \
        {cell: f"{len(getattr(line.cells, cell)):,}" for cell in row.cells}
    # the rows the list overrides go quiet in place, their values kept
    assert _greyed(page, "level") and _greyed(page, "min_count") and _greyed(page, "connect_every_word")
    assert page.row("min_count").help.text() == S.QUIET["list"]
    assert page.row("min_count").controls[0].value() == 3
    # the readout, Your setup, the bar's chip and its menu all say the list picks, with its count
    learn = len(line.cells.learn)
    assert wait_until(lambda: page.row("level").help.text().startswith(S.READOUT_BY["list"].format(n=learn)), 10)
    assert wait_until(lambda: page.row("setup_level").help.text() == S.SETUP_BY["list"].format(n=learn), 10)
    assert wait_until(lambda: w.d.level_text == strings.BAR_LEVEL_LIST, 10)
    assert strings.BAR_LEVEL_LIST_TIP.format(n=learn).split("\n")[0] in w.d.level_tip
    assert wait_until(lambda: w.d.pop.word_list == learn, 10)
    assert not w.d.pop.slider.isEnabled() and not w.d.pop.auto_toggle.isEnabled()

    # 4. *Change ›* on the readout goes to the list's own row
    revealed = []
    real_reveal = page.reveal
    page.reveal = lambda target: revealed.append(target) or real_reveal(target)
    page.row("level").help.linkActivated.emit("change")
    assert revealed == ["word_list"]

    # 5. *Copy*: the words not in the library on the clipboard; *See ›*: those only inside longer words, under the cells
    copy = row.cells["missing"][2]
    if line.cells.missing:
        _click(copy)
        assert QGuiApplication.clipboard().text() == "\n".join(line.cells.missing)
        assert row.said[-1] == S.WL_COPIED.format(n=len(line.cells.missing))
    else:
        assert not copy.isEnabled()
    see = row.cells["inside"][2]
    if line.cells.inside:
        _click(see)
        assert row.inside.isVisibleTo(page)
        assert all(longer in row.inside.text() for _word, longer in line.cells.inside)
        _click(see)
        assert not row.inside.isVisibleTo(page)
    else:
        assert not see.isEnabled()

    # 6. *Change…*: another file for this language's list (a name in the language's own script); the choice stays
    renamed = tmp_path / ("アイドル単語.txt" if language == "ja" else "夜市词汇.txt")
    shutil.copyfile(_resource(language, LISTS[language]), renamed)
    answers.append("")                                                       # Cancel first: nothing moves
    _click(row.change)
    assert row.name.text() == line.name
    answers.append(str(renamed))
    _click(row.change)
    assert wait_until(lambda: row.name.text() == renamed.stem, 10)
    assert _settings(w)["strategy_by_language"][language] == "list"

    # Coverage % for a while: its target's row instead of the list's, only the level and Automatic's floor quiet; then
    # *Word list* again with the list there — written at once, no picker
    _click_choice(page, "coverage")
    assert wait_until(lambda: _settings(w)["strategy_by_language"][language] == "coverage", 10)
    assert wait_until(lambda: page.row("target_coverage").isVisibleTo(page), 5)
    assert not page.row("word_list").isVisibleTo(page)
    assert _greyed(page, "level") and _lit(page, "min_count") and _lit(page, "connect_every_word")
    assert page.row("auto_max_words").help.text() == S.QUIET["coverage"]
    assert wait_until(lambda: page.row("setup_level").help.text() == S.SETUP_BY["coverage"].format(n=80), 10)   # (COVERAGE-SENT: 80 % of sentences)
    picked = len(asked)
    _click_choice(page, "list")
    assert wait_until(lambda: _settings(w)["strategy_by_language"][language] == "list", 10)
    assert len(asked) == picked and wait_until(lambda: row.grid.isVisibleTo(page), 10)
    # *Your setup*'s mining line is repainted from the worker's choice a moment after the settings write: wait for it
    assert wait_until(lambda: page.row("setup_mining").help.text().startswith(S.SETUP_MINE_WORDS["list"]), 10)

    # 7. the list's file deleted outside the app, then a Generate ends: the row says so and offers *Choose a list…*,
    # the choice shows the level (what a run reads now), the rows it silenced are lit; the choice on file stays
    from app.services import generate
    os.remove(word_list.path(language))
    page.bridge.generate_changed.emit(generate.State("running", "Reading", 1, 4, "", None, 7, 1))
    page.bridge.generate_changed.emit(generate.State("done", "", 4, 4, "", None, 7, 2))
    assert wait_until(lambda: row.gone.isVisibleTo(page) and row.choose.isVisibleTo(page), 10)
    assert row.gone.text() == S.WL_GONE and not row.grid.isVisibleTo(page) and not row.remove.isVisibleTo(page)
    assert control.value() == "freq" and _lit(page, "level") and _lit(page, "min_count")
    assert _settings(w)["strategy_by_language"][language] == "list"
    answers.append(str(renamed))
    _click(row.choose)
    assert wait_until(lambda: row.name.text() == renamed.stem and row.grid.isVisibleTo(page), 10)
    assert not row.gone.isVisibleTo(page)
    assert wait_until(lambda: control.value() == "list" and _greyed(page, "level"), 10)

    # 8. *Remove…*: No keeps it all; Yes puts the file in the trash and the level back, everything lit as it was
    _click(row.remove)
    assert wait_until(lambda: row.asking is not None and row.asking.isVisible(), 5)
    _click(row.asking.no)
    assert wait_until(lambda: row.asking is None, 5)
    assert word_list.path(language) is not None and _settings(w)["strategy_by_language"][language] == "list"
    _click(row.remove)
    assert wait_until(lambda: row.asking is not None and row.asking.isVisible(), 5)
    _click(row.asking.yes)
    assert wait_until(lambda: _settings(w)["strategy_by_language"][language] == "freq", 10)
    assert word_list.path(language) is None
    trash = os.path.join(path_utils.get_user_files_path(language), ".trash")
    assert any(name.startswith(word_list.PREFIX) for name in os.listdir(trash))      # kept, never deleted
    assert wait_until(lambda: control.value() == "freq" and not page.row("word_list").isVisibleTo(page), 10)
    assert _lit(page, "level") and _lit(page, "min_count") and _lit(page, "connect_every_word")
    assert page.row("min_count").help.text() != S.QUIET["list"] and page.row("min_count").controls[0].value() == 3
    assert wait_until(lambda: w.d.level_text != strings.BAR_LEVEL_LIST, 10)
    assert wait_until(lambda: w.d.pop.word_list is None and w.d.pop.slider.isEnabled(), 10)
    # the other language: its list and its choice exactly as they were
    assert word_list.path(other) == other_list and _settings(w)["strategy_by_language"][other] == "list"
    # *Word list* again after Remove: no list now, so the picker first (Cancel: the level stays)
    picked = len(asked)
    answers.append("")
    _click_choice(page, "list")
    assert len(asked) == picked + 1 and control.value() == "freq"
    assert _settings(w)["strategy_by_language"][language] == "freq"


def test_copy_and_see_are_off_for_an_empty_cell_and_see_shows_a_long_list_cut_short(world):
    w = world("ja")
    page = _open_level(w)
    row = page.takes["strategy"].__self__
    cells = word_list.Coverage(learn=("学校",), known=(), missing=(), inside=())
    row._show(word_list.Line("idol", 1, cells))
    # (the row hides under Level, its page greys what it hides: the buttons' own state, under the grid)
    assert not row.cells["missing"][2].isEnabledTo(row.grid) and not row.cells["inside"][2].isEnabledTo(row.grid)
    assert row.cells["learn"][1].text() == S.WL_SHARE.format(p=100)
    inside = tuple((f"語{i}", f"語{i}彙") for i in range(250))     # a big list's words met only inside longer ones
    row._show(word_list.Line("idol", 250, word_list.Coverage(learn=(), known=(), inside=inside, missing=())))
    assert row.cells["inside"][2].isEnabledTo(row.grid)
    row.see_inside()
    lines = row.inside.text().split("\n")
    from app.qt import settings_word_list
    assert len(lines) == settings_word_list.SEE_MAX + 1
    assert lines[-1] == S.WL_INSIDE_MORE.format(n=250 - settings_word_list.SEE_MAX)
