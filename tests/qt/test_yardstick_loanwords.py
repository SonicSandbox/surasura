"""YARDSTICK: *Loanwords…* in *Your words* (SPEC § 2.3) walked as a learner walks it — the real window, the presses,
the waits: open *Your words* → *Loanwords…* → the easy ones kept, the tricky ones dropped → drop one more (Space) →
*Mark N known* → KnownWord.json holds exactly the kept ones (a dated copy of it first) → *Undo* → as it was.

What a wrong answer would cost a learner: a press that marks a false friend or a dropped word known, an Undo that
takes back too much or nothing, a Chinese learner shown the button, the window's thread reading the library.
"""
import glob
import json
import os
import shutil

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from app import analyzer, path_utils
from app import token_index as ti
from app.qt import windows
from app.qt.word_lists_window import WordListsWindow
from tests.qt.conftest import wait_until
from tests.qt.test_wiring import problems
from tests.qt.test_word_lists_window import main  # noqa: F401  (the main window fixture)
from tests.test_jlpt_loans import EPISODE


@pytest.fixture
def library(monkeypatch):
    """The episode in the test root's library, read by the token store; テレビ known already."""
    monkeypatch.setattr(analyzer, "SANITIZE_JA", True)
    data = os.path.join(path_utils.get_data_path("ja"), "HighPriority")
    os.makedirs(data, exist_ok=True)
    episode = os.path.join(data, "episode.srt")
    shutil.copy(EPISODE, episode)
    ti.reconcile_language("ja", [episode]).close()
    user_files = path_utils.get_user_files_path("ja")
    os.makedirs(user_files, exist_ok=True)
    known = os.path.join(user_files, "KnownWord.json")
    with open(known, "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": "テレビ", "secondary": "", "knownStatus": "KNOWN", "language": "ja"}]}, f,
                  ensure_ascii=False)
    return known


def _known(path):
    # (polled while the worker writes it: Windows refuses a read in the moment of its temp + replace — not yet)
    try:
        with open(path, encoding="utf-8") as f:
            return {e["dictForm"] for e in json.load(f)["words"] if e.get("knownStatus") == "KNOWN"}
    except PermissionError:
        return set()


def _chips(w):
    return {w.loan_chips.item(i).text(): w.loan_chips.item(i).checkState() == Qt.CheckState.Checked
            for i in range(w.loan_chips.count())}


def test_a_learner_marks_the_easy_loanwords_known_drops_one_and_undoes_the_press(main, library):
    w = windows.show(main, "word-lists", WordListsWindow)
    assert wait_until(lambda: w.entries is not None)
    assert w.loans_button.isVisible() and not w.loan_chips.isVisible()
    assert not problems(w)[0]                                    # every control wired, tipped, named
    QTest.mouseClick(w.loans_button, Qt.MouseButton.LeftButton)
    assert wait_until(lambda: w.loan_chips.count() > 0)
    chips = _chips(w)
    assert "テレビ" not in chips                                 # known already: never offered
    assert chips["カメラ"] and chips["ケーキ"] and not chips["サラリーマン"] and not chips["アルバイト"] \
        and not chips["パン"]                                    # false friends start dropped
    assert w.loan_chips.isVisible() and w.loans_mark.isVisible()
    kept = [word for word, on in chips.items() if on]
    assert w.loans_mark.text() == f"Mark {len(kept)} known"
    at = [w.loan_chips.item(i).text() for i in range(w.loan_chips.count())].index("ノート")
    w.loan_chips.setFocus()
    w.loan_chips.setCurrentRow(at)
    QTest.keyClick(w.loan_chips, Qt.Key.Key_Space)               # the learner drops ノート
    assert not _chips(w)["ノート"]
    kept.remove("ノート")
    assert w.loans_mark.text() == f"Mark {len(kept)} known"

    QTest.mouseClick(w.loans_mark, Qt.MouseButton.LeftButton)
    assert wait_until(lambda: _known(library) == {"テレビ", *kept}, timeout=10)
    trash = glob.glob(os.path.join(os.path.dirname(library), ".trash", "KnownWord.*.json"))
    assert trash, "a dated copy of KnownWord.json before the write"
    assert wait_until(lambda: w.undo_button.isVisible())
    assert wait_until(lambda: "カメラ" not in _chips(w))         # the sheet read again: the marked ones gone
    assert "ノート" in _chips(w) and "サラリーマン" in _chips(w)

    QTest.mouseClick(w.undo_button, Qt.MouseButton.LeftButton)
    assert wait_until(lambda: _known(library) == {"テレビ"}, timeout=10)
    assert wait_until(lambda: not w.undo_button.isVisible())
    assert wait_until(lambda: "カメラ" in _chips(w))


@pytest.mark.parametrize("taller", [0, 26])
def test_the_loanword_sheet_grows_the_window_and_keeps_the_word_list_its_room(main, library, taller):
    # Why: at 150 % the sheet opened inside the window's first height and squeezed the list to three rows above the
    # chips (s6's shot). The window grows to hold what it shows (as Library folders and Sources grow), up to the
    # screen's room, and never shrinks back. `taller`: the list holding more than its own hint when the sheet is asked
    # for — a learner made the window taller, or (GitHub, FLAKE-YARDSTICK) the window opened while *Reading…* showed
    # and that line's 26 px went to the list once it hid: the window grew only to its hint, the list 218 px back to 192
    w = windows.show(main, "word-lists", WordListsWindow)
    assert wait_until(lambda: w.entries is not None)
    area = w.screen().availableGeometry()
    w.move(area.topLeft())                                      # room below it to grow into
    w.resize(w.width(), w.height() + taller)
    w.layout().activate()                                       # (laid out now: the *Reading…* line's room is the list's)
    list_h, window_h = w.list.height(), w.height()
    assert list_h >= w.list.sizeHint().height() + taller       # (the case is the one named: the list has the room)
    QTest.mouseClick(w.loans_button, Qt.MouseButton.LeftButton)
    assert wait_until(lambda: w.loan_chips.isVisible() and w.loan_chips.count() > 0)
    w.layout().activate()
    assert w.height() > window_h
    # the list keeps the room it had — or the window filled the screen's room below it (a small screen: then it scrolls)
    assert w.list.height() >= list_h or w.frameGeometry().bottom() >= area.bottom() - 1, \
        (w.list.height(), list_h, w.frameGeometry().bottom(), area.bottom())
    grown, kept = w.height(), w.list.height()
    QTest.mouseClick(w.loans_button, Qt.MouseButton.LeftButton)  # the sheet closed: the window keeps its size
    assert not w.loan_chips.isVisible() and w.height() == grown
    QTest.mouseClick(w.loans_button, Qt.MouseButton.LeftButton)  # opened again: the window has its room already
    assert wait_until(lambda: w.loan_chips.isVisible() and not w.status.isVisible())   # (read again: its line gone)
    w.layout().activate()
    assert w.height() == grown and w.list.height() == kept     # (never grown again by each open: taken once)


def test_a_sheet_opened_while_maximised_never_grows_the_window_set_back_to_the_screens_bottom(main, library):
    # Why: the list's room is taken once, at the first sheet's press; taken while maximised (the whole screen's
    # height), the next press after the learner set the window back would grow it to the screen's bottom
    w = windows.show(main, "word-lists", WordListsWindow)
    assert wait_until(lambda: w.entries is not None)
    area = w.screen().availableGeometry()
    w.move(area.topLeft())
    normal = w.height()
    w.showMaximized()
    assert wait_until(lambda: w.isMaximized() and w.height() > normal)
    QTest.mouseClick(w.loans_button, Qt.MouseButton.LeftButton)
    assert wait_until(lambda: w.loan_chips.isVisible() and not w.status.isVisible())
    QTest.mouseClick(w.loans_button, Qt.MouseButton.LeftButton)
    w.showNormal()
    w.resize(w.width(), normal)
    w.move(area.topLeft())
    assert wait_until(lambda: not w.isMaximized() and w.height() == normal)
    QTest.mouseClick(w.paste_button, Qt.MouseButton.LeftButton)  # the next sheet, the window as the learner set it
    w.layout().activate()
    assert w.frameGeometry().bottom() < area.bottom() - 1, (w.frameGeometry(), area)


def test_chinese_shows_no_loanwords_button(main):
    w = windows.show(main, "word-lists", WordListsWindow)
    assert wait_until(lambda: w.entries is not None)
    w.language = "zh"
    w._loans_shown()
    assert not w.loans_button.isVisible() and not w.loan_chips.isVisible() and not w.loans_mark.isVisible()


def test_setup_offers_the_loanword_sheet_on_its_known_words_page(qapp, library):
    # Why: Setup is where a new learner says what they know: the sheet is offered there once (SPEC § 2.3), opening
    # Your words on it — the press writes through the list's Known mark as before, never on Setup's own
    from PyQt6.QtWidgets import QApplication

    from app.qt import first_run, shell
    from app.qt import wizard_strings as WS
    from tests.qt.test_wizard import FakeApi, FakeMiner, go_to, miner_look
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.resize(1280, 800)
    win.show()
    QApplication.processEvents()
    try:
        wiz = first_run.host(win, api=FakeApi(), miner=FakeMiner(miner_look("missing")))
        go_to(wiz, "known")                         # the language page (its pick) → the known words page
        assert wiz.page.id == "known"
        page = wiz.page
        assert wiz.language == "ja" and page.loans.isVisible() and page.loans.text() == WS.KNOWN_LOANS
        assert not problems(page)[0]
        QTest.mouseClick(page.loans, Qt.MouseButton.LeftButton)
        assert wait_until(lambda: any(isinstance(t, WordListsWindow) and t.isVisible()
                                      for t in QApplication.topLevelWidgets()))
        w = next(t for t in QApplication.topLevelWidgets() if isinstance(t, WordListsWindow) and t.isVisible())
        assert w.loans_button.isChecked()
        assert wait_until(lambda: w.loan_chips.count() > 0)
        assert "カメラ" in _chips(w) and _known(library) == {"テレビ"}, "offered, nothing written yet"
        w.close()
    finally:
        win.close()
        services.shutdown(0.5)
