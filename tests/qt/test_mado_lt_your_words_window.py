"""*Your words*' Known tab (Mado-LT 4; `app/qt/word_lists_window.py`): every word you know, newest first, its reading
and where it came from, and its ✓ that makes it Still learning — with the ○ that puts it back.

What a wrong answer would cost a learner: the window opening on a list they didn't ask for; a click on ✓ that waits for
the disk before anything shows (a press must react at once); the wrong word made Still learning, or every row painted
again for one; an Undo that can't find its word; a refusal that leaves the row lying (○ shown, the word still known);
the file touched from the window's thread (a freeze); the other language's words; a control with no tooltip or name.
"""
import json
import os
import shutil
import sys

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app import anki_sync, path_utils
from app.qt import windows
from app.qt import word_lists_strings as s
from app.qt.word_lists_window import FIND, KNOWN_ROW, SOURCE, WORD, WordListsWindow, _RemoveDelegate
from app.services import word_lists, word_marks
from tests.qt.conftest import wait_until
from tests.qt.test_wiring import problems
from tests.qt.test_word_lists_window import _fresh_session, main  # noqa: F401


def _write(language, words):
    path = os.path.join(path_utils.get_user_files_path(language), "KnownWord.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"source": "test", "words": words}, f, ensure_ascii=False)
    return path


def _entry(word, source, created, reading="", language="ja", has_card=1):
    return {"dictForm": word, "secondary": reading, "partOfSpeech": "", "language": language, "knownStatus": "KNOWN",
            "hasCard": has_card, "tracked": 0, "created": created, "mod": created, "isModern": 1, "source": source}


JA = [_entry("看板", anki_sync.SOURCE, "2026-11-20T09:15:00", "かんばん"),
      _entry("提灯", anki_sync.MARKED_SOURCE, "2026-11-21T18:02:11", "ちょうちん", has_card=0),
      _entry("コツン", None, 0, "こつん", has_card=0),
      _entry("灯台", anki_sync.SOURCE, "2026-11-22T07:00:00", "とうだい")]


def _open(main):
    w = windows.show(main, "word-lists", WordListsWindow)
    assert wait_until(lambda: w.entries is not None)
    return w


def _shown(w):
    return [(w.shown.index(i, 0).data(WORD), w.shown.index(i, 0).data(SOURCE)) for i in range(w.shown.rowCount())]


def _row(w, word):
    return next(i for i in range(w.shown.rowCount()) if w.shown.index(i, 0).data(WORD) == word)


def _click_mark(w, word):
    rect = w.list.visualRect(w.shown.index(_row(w, word), 0))
    QTest.mouseClick(w.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                     QPoint(rect.right() - rect.height() // 2, rect.center().y()))


def _changes(w):
    seen = {"data": [], "reset": 0, "rows": 0}
    w.model.dataChanged.connect(lambda a, b, _roles=(): seen["data"].append((a.row(), b.row())))
    w.model.modelReset.connect(lambda: seen.__setitem__("reset", seen["reset"] + 1))
    w.model.rowsInserted.connect(lambda *_a: seen.__setitem__("rows", seen["rows"] + 1))
    w.model.rowsRemoved.connect(lambda *_a: seen.__setitem__("rows", seen["rows"] + 1))
    return seen


# --- what it shows ------------------------------------------------------------------------------------------------ #
def test_it_opens_on_known_every_word_newest_first_with_its_reading_and_where_it_came_from(main):
    _write("ja", JA)
    w = _open(main)
    assert w.kind == "known" and w.kind_buttons["known"].isChecked()
    assert [b.text() for b in w.kind_buttons.values()] == ["Known", "Ignore"]
    assert _shown(w) == [("灯台", "known"), ("提灯", "known"), ("看板", "known"), ("コツン", "known")]
    texts = [w.shown.index(i, 0).data(Qt.ItemDataRole.DisplayRole) for i in range(4)]
    assert texts == ["灯台   とうだい   · Anki card", "提灯   ちょうちん   · marked in Surasura",
                     "看板   かんばん   · Anki card", "コツン   · imported"]          # a word in kana: no reading
    tips = [w.shown.index(i, 0).data(Qt.ItemDataRole.ToolTipRole) for i in range(4)]
    assert tips[2] == "看板: known since 20 Nov 2026\n• Click ✓: still learning"
    assert tips[3] == "コツン: known (no date kept)\n• Click ✓: still learning"
    assert w.count.text() == "4 words"
    assert w.list.toolTip() == s.WORD_LISTS_LIST_TIPS["known"]
    found, walked = problems(w)
    assert walked >= 4 and found == []


def test_the_search_finds_a_word_by_its_reading_too(main):
    _write("ja", JA)
    w = _open(main)
    w.search.setText("ちょうちん")
    assert _shown(w) == [("提灯", "known")] and w.count.text() == "1 of 4 words"
    w.search.setText("灯")
    assert [word for word, _s in _shown(w)] == ["灯台", "提灯"]


def test_each_rows_mark_is_a_lit_check_or_a_violet_circle_never_the_ignore_tabs_cross(main):
    _write("ja", JA)
    assert not word_marks.apply("ja", [("看板", "learning")]).error
    w = _open(main)
    assert dict(_shown(w))["看板"] == "learning"
    delegate = w.list.itemDelegate()
    assert isinstance(delegate, _RemoveDelegate)
    for word, ink in (("灯台", "accent"), ("看板", "accent-2")):
        index = w.shown.index(_row(w, word), 0)
        assert index.data(KNOWN_ROW) is True
        assert delegate.mark_glyph(index) == {"accent": "✓", "accent-2": "○"}[ink]
        from PyQt6.QtWidgets import QStyleOptionViewItem
        from app.qt import style
        assert delegate.mark_colour(QStyleOptionViewItem(), index) == style.qcolor(style.colours()[ink])
    assert w.shown.index(_row(w, "看板"), 0).data(Qt.ItemDataRole.ToolTipRole) == \
        "看板: still learning\n• Click ○: known again"
    from app.qt.word_lists_window import _Words                             # (Mado-LT 5) an Ignore tab's row: ✕
    ignore = _Words()
    ignore.fill([("冒険", "list")], ["冒険"])
    assert delegate.mark_glyph(ignore.index(0, 0)) == s.WORD_LISTS_REMOVE_MARK


# --- ✓ → Still learning, ○ → back ------------------------------------------------------------------------------- #
@pytest.mark.parametrize("by", ["click", "delete"])
def test_the_lit_check_makes_the_word_still_learning_at_once_and_its_circle_undoes_it(main, monkeypatch, by):
    """✓ (or Delete on the row): the ○ shows before the worker answers, the write is `mark_words([(word,
    "learning")])` on a worker, only that row changes; the file's Anki entry is kept, turned not known. Then ○: the
    word's own mark before written back (KNOWN-UNMARK: an Anki word's is none; never its whole write's Undo) — the word
    known again, the file's entry known again."""
    path = _write("ja", JA)
    w = _open(main)
    seen = _changes(w)
    calls = []
    real_mark, real_undo = main.services.mark_words, main.services.undo_marks
    import threading
    gui = threading.current_thread()

    def mark(language, marks):
        calls.append(("mark", language, list(marks), threading.current_thread() is gui))
        return real_mark(language, marks)

    def undo(language, undo_id=None):
        calls.append(("undo", language, undo_id, threading.current_thread() is gui))
        return real_undo(language, undo_id)
    monkeypatch.setattr(main.services, "mark_words", mark)
    monkeypatch.setattr(main.services, "undo_marks", undo)
    if by == "click":
        _click_mark(w, "看板")
    else:
        w.list.setCurrentIndex(w.shown.index(_row(w, "看板"), 0))
        QTest.keyClick(w.list, Qt.Key.Key_Delete)
    assert dict(_shown(w))["看板"] == "learning"                          # at once, before the answer
    assert wait_until(lambda: not w.busy() and calls)
    assert calls == [("mark", "ja", [("看板", "learning")], False)]
    assert wait_until(lambda: w.status.text() == "看板: still learning · its ○ puts it back")
    assert "看板" in word_marks.learning("ja") and "看板" in w.cleared
    with open(path, encoding="utf-8") as f:
        kept = [e for e in json.load(f)["words"] if e["dictForm"] == "看板"]
    assert len(kept) == 1 and not anki_sync._is_known(kept[0])              # kept, turned not known
    assert seen["reset"] == 0 and seen["rows"] == 0 and {r for pair in seen["data"] for r in pair} == {2}
    _click_mark(w, "看板")
    assert dict(_shown(w))["看板"] == "known"                              # at once
    assert wait_until(lambda: not w.busy() and len(calls) == 2)
    assert calls[1] == ("mark", "ja", [("看板", None)], False)
    assert wait_until(lambda: w.status.text() == "看板: known again")
    assert "看板" not in word_marks.learning("ja") and "看板" not in w.cleared
    with open(path, encoding="utf-8") as f:
        assert anki_sync._is_known(next(e for e in json.load(f)["words"] if e["dictForm"] == "看板"))
    assert seen["reset"] == 0 and seen["rows"] == 0


def test_a_word_still_learning_from_before_is_known_again_by_its_circle(main):
    """Still learning from an earlier session (no Undo held here): ○ marks it Known (the word card's rule)."""
    _write("ja", JA)
    assert not word_marks.apply("ja", [("看板", "learning")]).error
    w = _open(main)
    assert dict(_shown(w))["看板"] == "learning" and w.cleared == {}
    _click_mark(w, "看板")
    assert dict(_shown(w))["看板"] == "known"
    assert wait_until(lambda: not w.busy() and w.status.text() == "看板: known again")
    assert "看板" not in word_marks.learning("ja")


def test_a_refused_write_puts_the_row_back_and_says_why(main, monkeypatch):
    _write("ja", JA)
    w = _open(main)
    monkeypatch.setattr(main.services, "mark_words",
                        lambda language, marks: word_marks.Marked(error="KnownWord.json is held by another program"))
    _click_mark(w, "灯台")
    assert wait_until(lambda: not w.busy() and "held by another program" in w.status.text())
    assert dict(_shown(w))["灯台"] == "known" and "灯台" not in w.cleared
    assert w.status.text() == "Nothing was changed: KnownWord.json is held by another program"


def test_a_circle_whose_undo_is_gone_marks_the_word_known(main, monkeypatch):
    """(Mado-LT 5) ✓ here, then the main window's Undo takes that write (or later writes push it off the stack): the
    ○'s Undo finds nothing — the word is marked Known instead, the row ✓, its held Undo dropped; never "was already
    that way" over a ○ that stays."""
    _write("ja", JA)
    w = _open(main)
    _click_mark(w, "看板")
    assert wait_until(lambda: not w.busy() and "看板" in w.cleared)
    assert not word_marks.undo("ja").error                                  # the main window's Undo took it
    assert "看板" not in word_marks.learning("ja")
    assert not word_marks.apply("ja", [("看板", "learning")]).error           # and the word Still learning again
    _click_mark(w, "看板")
    assert wait_until(lambda: not w.busy() and w.status.text() == "看板: known again")
    assert dict(_shown(w))["看板"] == "known" and "看板" not in w.cleared
    assert "看板" not in word_marks.learning("ja")


def test_a_read_on_its_way_never_paints_over_a_check_just_pressed(main, monkeypatch):
    """(Mado-LT 5) A read that left before ✓ (the one after an Add, a window shown again) answers with the file as it
    was: dropped, so the row keeps its ○ — not ✓ over a word now Still learning."""
    import threading
    _write("ja", JA)
    w = _open(main)
    gate, real, answered = threading.Event(), word_lists.read, []

    def slow(kind, language):
        listing = real(kind, language)
        gate.wait(5)
        answered.append(True)
        return listing
    monkeypatch.setattr(word_lists, "read", slow)
    w.read()
    _click_mark(w, "灯台")
    assert wait_until(lambda: not w.busy() and "灯台" in w.cleared)
    gate.set()
    assert wait_until(lambda: answered)
    wait_until(lambda: False, 0.3)                                          # (its answer delivered to the window)
    assert dict(_shown(w))["灯台"] == "learning"


def test_a_break_with_no_words_still_ends_the_write_and_says_so(main, monkeypatch):
    """(Mado-LT 5) A worker that raises with an empty message (`RuntimeError()`): the row put back, the window free
    again and the line names what broke — never stuck greyed."""
    _write("ja", JA)
    w = _open(main)

    def broken(language, marks):
        raise RuntimeError()
    monkeypatch.setattr(main.services, "mark_words", broken)
    _click_mark(w, "灯台")
    assert wait_until(lambda: not w.busy() and "RuntimeError" in w.status.text())
    assert dict(_shown(w))["灯台"] == "known"


def test_a_write_that_breaks_puts_the_row_back_too(main, monkeypatch):
    _write("ja", JA)
    w = _open(main)

    def broken(language, marks):
        raise OSError("disk gone")
    monkeypatch.setattr(main.services, "mark_words", broken)
    _click_mark(w, "灯台")
    assert wait_until(lambda: not w.busy() and "disk gone" in w.status.text())
    assert dict(_shown(w))["灯台"] == "known"


def test_a_click_while_a_write_runs_turns_its_row_at_once_and_lands_in_the_next_write(main, monkeypatch):
    """(KNOWN-UNMARK; one write at a time, Mado-LT's rule, kept) A second ✓ while the first is on its way: its row
    turns at once and its mark goes in the next write — never a press that does nothing."""
    import threading
    _write("ja", JA)
    w = _open(main)
    gate = threading.Event()
    real = main.services.mark_words

    def slow(language, marks):
        gate.wait(5)
        return real(language, marks)
    monkeypatch.setattr(main.services, "mark_words", slow)
    _click_mark(w, "灯台")
    assert w.busy()
    _click_mark(w, "提灯")
    assert dict(_shown(w))["提灯"] == "learning"
    gate.set()
    assert wait_until(lambda: not w.busy() and not w.pending and "提灯" in w.cleared)
    assert dict(_shown(w))["灯台"] == "learning" and dict(_shown(w))["提灯"] == "learning"


# --- the other language, and a big list ------------------------------------------------------------------------- #
def test_a_language_change_drops_the_circles_undo_held_for_the_other_language(main, monkeypatch):
    """(Mado-LT 5) ✓ on 看板 in Japanese holds that write's Undo for its ○; the main window turned to Chinese, where
    看板 is Still learning from before, its ○ marks it Known in Chinese — never the Japanese write's Undo."""
    _write("ja", JA)
    _write("zh", [_entry("看板", None, "2026-11-19T10:00:00", "kàn bǎn", language="zh")])
    assert not word_marks.apply("zh", [("看板", "learning")]).error
    w = _open(main)
    _click_mark(w, "看板")
    assert wait_until(lambda: not w.busy() and "看板" in w.cleared)
    calls = []
    real_mark = main.services.mark_words
    monkeypatch.setattr(main.services, "undo_marks", lambda language, undo_id=None: calls.append(("undo", language)))
    monkeypatch.setattr(main.services, "mark_words",
                        lambda language, marks: calls.append(("mark", language, list(marks))) or real_mark(language, marks))
    main.services.settings.set({"target_language": "zh"})
    assert wait_until(lambda: w.language == "zh" and w.entries is not None and w.model.rowCount() == 1)
    assert w.cleared == {} and dict(_shown(w))["看板"] == "learning"
    _click_mark(w, "看板")
    assert wait_until(lambda: not w.busy() and calls)
    assert calls == [("mark", "zh", [("看板", "known")])]
    assert "看板" in word_marks.learning("ja")                              # the Japanese write left as it was


def test_a_chinese_learners_known_tab_shows_pinyin_and_writes_only_chinese(main, zh_resources_dir):
    shutil.copyfile(os.path.join(zh_resources_dir, "KnownWords.json"), _write("zh", []))
    _write("ja", JA)
    w = _open(main)
    main.services.settings.set({"target_language": "zh"})
    assert wait_until(lambda: w.language == "zh" and w.entries is not None and w.model.rowCount() == 5)
    first = w.shown.index(0, 0)
    assert first.data(WORD) == "学习" and first.data(Qt.ItemDataRole.DisplayRole) == "学习   xué xí   · imported"
    assert first.data(FIND) == "学习 xué xí"
    _click_mark(w, "学习")
    assert wait_until(lambda: not w.busy() and w.status.text() == "学习: still learning · its ○ puts it back")
    assert word_marks.learning("ja") == set()                              # the Japanese file untouched


def test_eleven_thousand_known_words_open_as_one_list(main, ja_resources_dir):
    """The Migaku export (10,020 known words): one read, every row in the model, the view's rows all one height (it
    lays out and paints only the rows in view); the count says them all."""
    shutil.copyfile(os.path.join(ja_resources_dir, "KnownWord.json"), _write("ja", []))
    w = _open(main)
    assert w.model.rowCount() == 10020 and w.count.text() == "10020 words"
    assert w.list.uniformItemSizes()
    assert w.list.indexWidget(w.shown.index(0, 0)) is None


# --- ten thousand words, every step under 4 ms (Mado-LT 6) ------------------------------------------------------ #
def _step(own_ms, fn, *args):
    t0 = own_ms()
    fn(*args)
    return own_ms() - t0


def _after(w, own_ms, paints, measure=_step):
    """The steps the event loop runs after a change, each measured alone (`_step`: the window's thread's own clock): the
    window's layout (a line shown or hidden, the count's width) and the view's delayed layout of its rows (it asks
    `index()` of every row) -> their measures; then the next paint, its own put in `paints` with the rows it drew. Then
    anything else posted, unmeasured."""
    from PyQt6.QtCore import QEvent
    steps = [measure(own_ms, QApplication.sendPostedEvents, None, QEvent.Type.LayoutRequest.value),
             measure(own_ms, w.list.doItemsLayout)]
    drawn = len(paints["rows"])
    paints["ms"].append(measure(own_ms, w.list.viewport().repaint))
    paints["drawn"].append(len(paints["rows"]) - drawn)
    QApplication.processEvents()
    return steps


ROUNDS = 3              # the windows a step is timed in (the least kept): each one's first press is a first press


def _calls(_own_ms, fn, *args):
    """How many functions `fn` calls on this thread, Python's and C's: its work, the same on any machine."""
    n = [0]

    def seen(_frame, event, _arg):
        n[0] += event in ("call", "c_call")
    before = sys.getprofile()
    sys.setprofile(seen)
    try:
        fn(*args)
    finally:
        sys.setprofile(before)
    return n[0]


def _steps(main, monkeypatch, measure, own_ms, nth):
    """A fresh window on the ten thousand words: opened, searched, one ✓ pressed (the `nth` round's own word), each step
    on the window's thread measured by `measure` -> ({moment: [each step's measure]}, the paints, the rows in view)."""
    steps = {"open": [], "keystroke": [], "press": []}
    paints = {"ms": [], "drawn": [], "rows": []}
    moment = ["open"]
    real_show, real_marked, real_paint = WordListsWindow._show, WordListsWindow._marked, _RemoveDelegate.paint

    def measured(real):
        def step(self, *a, **k):
            steps[moment[0]].append(measure(own_ms, lambda: real(self, *a, **k)))
        return step

    def paint(self, painter, option, index):
        paints["rows"].append(index.row())
        return real_paint(self, painter, option, index)
    with monkeypatch.context() as patched:
        patched.setattr(WordListsWindow, "_show", measured(real_show))
        patched.setattr(WordListsWindow, "_marked", measured(real_marked))
        patched.setattr(_RemoveDelegate, "paint", paint)
        w = _open(main)
        assert w.model.rowCount() == 10020 and len(steps["open"]) == 1      # the answer's own step, measured
        steps["open"] += _after(w, own_ms, paints, measure)
        in_view = w.list.viewport().height() // w.list.sizeHintForRow(0) + 2   # (a row cut at each edge)
        finds = [w.shown.index(i, 0).data(FIND).casefold() for i in range(10020)]

        moment[0] = "keystroke"
        for text in ("ち", "ちょ", "", "灯", "zz"):                          # narrowing, cleared, a kanji, nothing
            steps["keystroke"].append(measure(own_ms, w.search.setText, text))
            steps["keystroke"] += _after(w, own_ms, paints, measure)
            assert w.shown.rowCount() == sum(text in find for find in finds)  # every word it holds, and only those
        assert w.count.text() == "0 of 10020 words"
        w.search.clear()

        moment[0] = "press"
        row = 5000 + nth                                                   # a row deep in the list
        word = w.shown.index(row, 0).data(WORD)
        assert w.shown.index(row, 0).data(SOURCE) == "known"
        w.list.scrollTo(w.shown.index(row, 0))
        _after(w, own_ms, paints, measure)                                 # (the scroll's own: not the press)
        steps["press"].append(measure(own_ms, w.mark_known_row, word))
        assert w.shown.index(row, 0).data(SOURCE) == "learning"            # its ○ at once
        steps["press"] += _after(w, own_ms, paints, measure)
        assert wait_until(lambda: not w.busy() and word in w.cleared, 30)  # the answer's step measured …
        steps["press"] += _after(w, own_ms, paints, measure)               # … and its line
        w.close()
    assert windows.opened(main, "word-lists") is None                      # (the next round's window is its own)
    return steps, paints, in_view


def test_ten_thousand_known_words_open_search_and_mark_in_steps_under_4_ms(main, ja_resources_dir, monkeypatch):
    """A learner with a few years of Anki knows this many words: the Known tab on the Migaku export (11,582 entries,
    10,020 known) opens, answers a search keystroke and shows a ✓'s ○ each in steps under the Qt guide's 4 ms on the
    window's thread — the rows made as they come into view, never one item per word in the answer's step (~140 ms
    before). A paint draws the rows in view only, as many at 10,000 words as at 4: its time is the delegate's, the
    list's size never in it (printed, not held to the 4 ms here: under a loaded machine 15 rows' text reads up to
    ~5 ms, before this change as after).

    Held twice (FLAKES.md). **Its work, counted:** no step calls anything once per word — a count the machine never
    moves; it holds a window's first press too, where a map of every word made on this thread went over the 4 ms on
    GitHub. **Its time:** the thread's own, each step the least of ROUNDS windows' (one reading carries what else
    slowed that thread's clock; a step that grew is as slow in every window)."""
    from tests.qt.test_guide import _own_ms, _speed
    shutil.copyfile(os.path.join(ja_resources_dir, "KnownWord.json"), _write("ja", []))
    calls, _paints, _in_view = _steps(main, monkeypatch, _calls, None, 0)
    most = {name: max(took) for name, took in calls.items()}
    print("Mado-LT 6 most calls in a step:", most, calls)
    assert all(n < 10020 / 4 for n in most.values()), most

    own_ms = _own_ms()
    budget = 4.0 * _speed(own_ms)                                           # 4 ms here; scaled on a slower machine
    rounds = []
    for nth in range(1, ROUNDS + 1):
        steps, paints, in_view = _steps(main, monkeypatch, _step, own_ms, nth)
        assert 0 < max(paints["drawn"]) <= in_view, (paints["drawn"], in_view)     # only ever the rows in view
        rounds.append(steps)
    least = {name: [min(took) for took in zip(*(r[name] for r in rounds), strict=True)] for name in rounds[0]}
    worst = {name: round(max(took), 2) for name, took in least.items()}
    print("Mado-LT 6 worst step, ms:", worst, "budget", round(budget, 2), "paint, ms:", round(max(paints["ms"]), 2),
          "rows drawn", max(paints["drawn"]), "worst of any window:",
          {name: round(max(max(r[name]) for r in rounds), 2) for name in worst})
    assert all(took < budget for took in worst.values()), (worst, budget)


def test_a_check_pressed_mid_search_paints_its_own_row_and_one_hidden_by_the_next_keystroke_still_lands(main):
    """(Mado-LT 6: the window's own model shows the search's rows.) ✓ on a row the search shows: its ○ at once, that
    row alone changed; a keystroke that hides it before the answer: nothing painted for it, and the search cleared
    shows its ○ where it was — the order kept."""
    _write("ja", JA)
    w = _open(main)
    w.search.setText("提")
    assert _shown(w) == [("提灯", "known")]                                      # the list's second word, shown first
    seen = _changes(w)
    _click_mark(w, "提灯")
    assert _shown(w) == [("提灯", "learning")]                                   # at once
    assert seen["rows"] == 0 and {r for pair in seen["data"] for r in pair} == {0}
    w.search.setText("灯台")                                                     # 提灯 hidden before the answer
    assert _shown(w) == [("灯台", "known")]
    assert wait_until(lambda: not w.busy() and "提灯" in w.cleared)
    assert _shown(w) == [("灯台", "known")]
    w.search.clear()
    assert _shown(w) == [("灯台", "known"), ("提灯", "learning"), ("看板", "known"), ("コツン", "known")]
    assert w.count.text() == "4 words"


def test_the_search_typed_on_one_tab_still_narrows_the_other_tabs_rows(main):
    """(Mado-LT 6) The search stays typed when the tab changes: the other list's rows, made again, are narrowed by it
    at once — never every row under a search that says otherwise."""
    _write("ja", JA)
    with open(word_lists.list_path("ignore", "ja"), "w", encoding="utf-8") as f:
        f.write("冒険\n灯油\n毎日\n")
    w = _open(main)
    w.search.setText("灯")
    assert [word for word, _s in _shown(w)] == ["灯台", "提灯"]
    w.show_kind("ignore")
    assert wait_until(lambda: w.entries is not None and not w.busy())
    assert _shown(w) == [("灯油", "list")] and w.count.text() == "1 of 3 words"


def test_the_current_word_stays_current_through_a_search_that_still_shows_it(main):
    """(Mado-LT 6) A word picked in the list, then a search typed: while the search shows it, it stays the current row
    (Delete still takes the word the learner picked); a search that hides it leaves no row current."""
    _write("ja", JA)
    w = _open(main)
    w.list.setCurrentIndex(w.shown.index(_row(w, "提灯"), 0))
    w.search.setText("灯")
    assert w.list.currentIndex().data(WORD) == "提灯" and w.list.currentIndex().row() == 1
    w.search.setText("ちょうちん")
    assert w.list.currentIndex().data(WORD) == "提灯" and w.list.currentIndex().row() == 0
    w.search.setText("看板")
    assert not w.list.currentIndex().isValid()
    assert w.shown.index(0, 0).data(Qt.ItemDataRole.EditRole) == "看板   かんばん   · Anki card"


def test_the_delegate_reads_each_rows_mark_and_text_from_the_lists_own_model(qapp):
    """(Mado-LT 6: the delegate reads a row's entry from the list's model, not role by role through Qt.) On the Ignore
    tab a known-words entry keeps its ✕ in the row's ink (never a Known tab's ✓), a name draws no mark, and each row
    hands Qt its text to draw — through the proxy, as the window shows it."""
    from PyQt6.QtCore import QSortFilterProxyModel
    from PyQt6.QtWidgets import QListView, QStyleOptionViewItem
    from app.qt.word_lists_window import _Words
    words = _Words()
    words.fill([("冒険", "list"), ("良い", "known"), ("太郎", "names")], ["冒険", "良い", "太郎"])
    shown = QSortFilterProxyModel()
    shown.setSourceModel(words)
    view = QListView()
    view.setModel(shown)
    delegate = _RemoveDelegate(view, lambda _i: None)
    view.setItemDelegate(delegate)
    option = QStyleOptionViewItem()
    known = shown.index(1, 0)
    assert delegate.mark_glyph(known) == s.WORD_LISTS_REMOVE_MARK
    assert delegate.mark_colour(option, known) == option.palette.color(option.palette.ColorRole.Text)
    delegate.initStyleOption(option, known)
    assert option.text == known.data(Qt.ItemDataRole.DisplayRole) == s.WORD_LISTS_MARK_KNOWN.format(word="良い")
    assert option.features & QStyleOptionViewItem.ViewItemFeature.HasDisplay
    view.resize(300, 120)
    view.show()
    QApplication.processEvents()                                            # (laid out and exposed)
    marked = []
    real = delegate.mark_glyph
    delegate.mark_glyph = lambda index: marked.append(index.data(WORD)) or real(index)
    view.viewport().repaint()
    assert marked == ["冒険", "良い"]                                          # the name: no mark
    view.close()


def test_a_set_phrase_reads_as_its_spelling_and_is_found_by_it_never_shown_as_its_key(main):
    # KOTOBA-32 finds 1 + 2: a phrase marked from the journey is its key in the files (良く遣るた); the row, its tip, the
    # search and the status line say よくやった — the key is only what the window writes back
    _write("ja", JA + [_entry("良く遣るた", anki_sync.MARKED_SOURCE, "2026-11-23T08:00:00", "よくやった", has_card=0)])
    w = _open(main)
    assert _shown(w)[0] == ("良く遣るた", "known")
    index = w.shown.index(0, 0)
    assert index.data(Qt.ItemDataRole.DisplayRole) == "よくやった   · marked in Surasura"
    assert index.data(Qt.ItemDataRole.ToolTipRole).startswith("よくやった: known since")
    w.search.setText("よくやった")
    assert _shown(w) == [("良く遣るた", "known")]
    from app.qt.word_lists_window import _line, _marked_line
    assert "よくやった" in _marked_line(None, {"良く遣るた": ("learning",)}, {"良く遣るた": ("learning", False)}, w.spelled)
    assert "良く遣るた" not in _line(word_lists.Change(done=["良く遣るた"]), False, w.spelled)
