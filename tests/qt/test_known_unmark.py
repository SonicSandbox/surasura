"""*Your words*' Known tab, un-marking many words (KNOWN-UNMARK; `app/qt/word_lists_window.py`): every ✓ / ○ press
turns its row at once and joins the write under way or the next one (a burst of presses is at most two writes, the
numbers following once per write); rows picked with Ctrl / Shift click or Ctrl+A turn together in one write; a write of
many words holds one *Undo*.

What a wrong answer would cost a learner: a press that waits for the disk (or greys the list) before the next one
counts — the slow un-marking this lane fixes; a word pressed and never written, or written twice; fifty picked words
written one at a time (each write re-reads and rewrites the whole known words file); a refusal that leaves rows lying
(○ shown, the word still known); an Undo that puts back the wrong words, or a ○ that puts back a whole batch for one
word; the other language's file touched.
"""
import json
import os
import threading

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from app import anki_sync, path_utils
from app.qt import windows
from app.qt.word_lists_window import SOURCE, WordListsWindow
from app.services import word_marks
from tests.qt.conftest import wait_until
from tests.qt.test_mado_lt_your_words_window import JA, _click_mark, _entry, _row, _shown, _write
from tests.qt.test_word_lists_window import _fresh_session, main  # noqa: F401


def _zh_words(n):
    """`n` real Chinese words: jieba's own dictionary, its most frequent words of two characters or more."""
    import jieba
    with open(os.path.join(os.path.dirname(jieba.__file__), "dict.txt"), encoding="utf-8") as f:
        counted = [(int(parts[1]), parts[0]) for parts in (line.split() for line in f) if len(parts[0]) >= 2]
    return [word for _n, word in sorted(counted, reverse=True)[:n]]


def _known_file(language, n):
    """A known words file of `n` Anki-known words in `language`, each a minute apart -> the words, newest first."""
    if language == "ja":
        with open(os.path.join(os.path.dirname(__file__), "..", "Test Resources", "ja", "KnownWord.json"),
                  encoding="utf-8") as f:
            words = list(dict.fromkeys(e["dictForm"] for e in json.load(f)["words"]
                                       if anki_sync._is_known(e) and e.get("dictForm")))[:n]
        assert len(words) == n
    else:
        words = _zh_words(n)
    _write(language, [_entry(word, anki_sync.SOURCE, f"2026-11-{1 + i // 1440:02d}T{i // 60 % 24:02d}:{i % 60:02d}:00",
                             language=language) for i, word in enumerate(words)])
    return list(reversed(words))


def _open_in(main, language):
    if language != "ja":
        main.services.settings.set({"target_language": language})
    w = windows.show(main, "word-lists", WordListsWindow)
    assert wait_until(lambda: w.language == language and w.entries)
    return w


def _gated(main, monkeypatch):
    """`mark_words` held at a gate until the test opens it; every call recorded: (language, marks, on the window's
    thread?)."""
    gate, calls, real = threading.Event(), [], main.services.mark_words
    gui = threading.current_thread()

    def held(language, marks):
        calls.append((language, list(marks), threading.current_thread() is gui))
        gate.wait(10)
        return real(language, marks)
    monkeypatch.setattr(main.services, "mark_words", held)
    return gate, calls


def _grey(w, word):
    """Is `word`'s mark painted greyed ("not now")?"""
    from app.qt import style
    index = w.shown.index(_row(w, word), 0)
    return w.list.itemDelegate().mark_colour(None, index) == style.qcolor(style.colours()["ink-faint"])


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_burst_of_presses_turns_each_row_at_once_and_lands_every_word_in_two_writes(main, monkeypatch, language):
    """Eight ✓ pressed while the first press's write is still on its way (a slow disk, the numbers following): each
    row turns ○ at its press, no mark greys, and every word lands — the first press's write, then one write with the
    seven pressed meanwhile. The file says each word Still learning; the Anki entries are kept, turned not known."""
    words = _known_file(language, 40)[:8]
    w = _open_in(main, language)
    gate, calls = _gated(main, monkeypatch)
    for word in words:
        _click_mark(w, word)
        assert dict(_shown(w))[word] == "learning"                         # at its press, never after a write
        assert not _grey(w, word)                                          # (never "not now" for a mark)
    # the first write runs on a worker: on a loaded machine it may not have reached mark_words yet (GitHub, once)
    assert wait_until(lambda: len(calls) == 1, 5) and w.busy()
    gate.set()
    assert wait_until(lambda: not w.busy() and not w.pending and len(w.cleared) == 8, 15)
    assert len(calls) == 2 and w.writes == 2
    assert calls[0][1] == [(words[0], "learning")] and calls[1][1] == [(word, "learning") for word in words[1:]]
    assert all(language == call[0] and not call[2] for call in calls)       # on a worker, in the window's language
    assert word_marks.learning(language) >= set(words)
    assert all(dict(_shown(w))[word] == "learning" for word in words)
    assert w.status.text() == "7 words: still learning"


def test_a_word_pressed_twice_before_its_write_goes_is_never_written(main, monkeypatch):
    """✓ then ○ on the same row while another write runs: back as it was, nothing left to write for it."""
    _write("ja", JA)
    w = _open_in(main, "ja")
    gate, calls = _gated(main, monkeypatch)
    _click_mark(w, "灯台")
    _click_mark(w, "看板")
    _click_mark(w, "看板")
    assert dict(_shown(w))["看板"] == "known" and w.pending == {}
    gate.set()
    assert wait_until(lambda: not w.busy() and "灯台" in w.cleared)
    assert calls == [("ja", [("灯台", "learning")], False)]
    assert "看板" not in word_marks.learning("ja")


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_fifty_picked_words_turn_together_in_one_write_and_their_undo_puts_them_back(main, monkeypatch, language):
    """Ctrl+A on a search's rows picks only those; Shift click picks a run. *Still learning · 50* turns the fifty rows
    at once and writes them in ONE `mark_words`; *Undo* (shown for a write of many words) puts all fifty back in one
    write — the file's Anki entries known again — and goes."""
    words = _known_file(language, 120)
    w = _open_in(main, language)
    first, last = w.shown.index(_row(w, words[10]), 0), w.shown.index(_row(w, words[59]), 0)
    w.list.setCurrentIndex(first)                                          # (a click: that row alone picked)
    QTest.mouseClick(w.list.viewport(), Qt.MouseButton.LeftButton, Qt.KeyboardModifier.ShiftModifier,
                     w.list.visualRect(last).center())
    assert w.picked_button.isVisible() and w.picked_button.text() == "Still learning · 50"
    calls = []
    real = main.services.mark_words
    monkeypatch.setattr(main.services, "mark_words",
                        lambda lang, marks: calls.append(list(marks)) or real(lang, marks))
    QTest.mouseClick(w.picked_button, Qt.MouseButton.LeftButton)
    assert all(dict(_shown(w))[word] == "learning" for word in words[10:60])   # at the press
    assert dict(_shown(w))[words[9]] == "known" and dict(_shown(w))[words[60]] == "known"
    assert wait_until(lambda: not w.busy() and calls and w.undo_button.isVisible(), 15)
    assert len(calls) == 1 and sorted(calls[0]) == sorted((word, "learning") for word in words[10:60])
    assert w.status.text() == "50 words: still learning" and word_marks.learning(language) == set(words[10:60])
    assert w.undo_button.toolTip() == "Put back the 50 words just marked"
    QTest.mouseClick(w.undo_button, Qt.MouseButton.LeftButton)
    assert all(dict(_shown(w))[word] == "known" for word in words[10:60]) and not w.undo_button.isVisible()
    assert wait_until(lambda: not w.busy() and len(calls) == 2, 15)
    assert sorted(calls[1]) == sorted((word, None) for word in words[10:60])   # each word's own mark before
    assert word_marks.learning(language) == set() and w.status.text() == "50 words: known again"
    with open(os.path.join(path_utils.get_user_files_path(language), "KnownWord.json"), encoding="utf-8") as f:
        assert all(anki_sync._is_known(e) and e["source"] == anki_sync.SOURCE for e in json.load(f)["words"])


def test_ctrl_a_picks_only_the_rows_the_search_shows_and_delete_turns_them(main, monkeypatch):
    """A search, then Ctrl+A and Delete: only the rows the search shows turn, in one write."""
    _write("ja", JA)
    w = _open_in(main, "ja")
    w.search.setText("ん")                                                  # the readings: かんばん, ちょうちん
    shown = [word for word, _source in _shown(w)]
    assert sorted(shown) == sorted(["看板", "提灯"])
    calls = []
    real = main.services.mark_words
    monkeypatch.setattr(main.services, "mark_words",
                        lambda lang, marks: calls.append(sorted(marks)) or real(lang, marks))
    w.list.setFocus()
    QTest.keyClick(w.list, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    assert w.picked_button.text() == "Still learning · 2"
    QTest.keyClick(w.list, Qt.Key.Key_Delete)
    assert wait_until(lambda: not w.busy() and calls)
    assert calls == [sorted((word, "learning") for word in shown)]
    w.search.setText("")
    assert dict(_shown(w))["灯台"] == "known"


def test_a_refused_write_of_many_puts_every_row_back_and_says_why(main, monkeypatch):
    _write("ja", JA)
    w = _open_in(main, "ja")
    monkeypatch.setattr(main.services, "mark_words",
                        lambda language, marks: word_marks.Marked(error="KnownWord.json is held by another program"))
    w.list.setFocus()
    QTest.keyClick(w.list, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QTest.mouseClick(w.picked_button, Qt.MouseButton.LeftButton)
    assert dict(_shown(w))["看板"] == "learning"                            # at once …
    assert wait_until(lambda: not w.busy() and "held by another program" in w.status.text())
    assert all(source == "known" for _word, source in _shown(w))           # … and every row back
    assert w.cleared == {} and not w.undo_button.isVisible()
    assert w.status.text() == "Nothing was changed: KnownWord.json is held by another program"


def test_a_circle_on_one_word_of_a_batch_puts_back_that_word_alone(main):
    """Three words made Still learning in one write; ○ on one of them: that word known again, the other two still
    learning — never the whole write's Undo. The ○ writes the word's own mark before (an Anki word: no mark)."""
    _write("ja", JA)
    w = _open_in(main, "ja")
    w.list.setFocus()
    QTest.keyClick(w.list, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QTest.mouseClick(w.picked_button, Qt.MouseButton.LeftButton)
    assert wait_until(lambda: not w.busy() and len(w.cleared) == 4)        # (コツン: no source; 提灯: ours)
    assert w.cleared == {"看板": None, "灯台": None, "コツン": None, "提灯": "known"}
    _click_mark(w, "灯台")
    assert wait_until(lambda: not w.busy() and w.status.text() == "灯台: known again")
    assert word_marks.learning("ja") == {"看板", "コツン"} and "提灯" not in word_marks.marks("ja")
    _click_mark(w, "提灯")
    assert wait_until(lambda: not w.busy() and w.status.text() == "提灯: known again")
    assert word_marks.marks("ja").get("提灯") == "known"                    # our own entry back, as it was


def test_a_press_during_an_add_waits_for_it_and_then_lands(main, monkeypatch):
    """✓ while *Add* writes: its row turns at once, its mark goes when the Add has answered — one write each, never
    two writers on the known words file at once."""
    from app.services import word_lists
    _write("ja", JA)
    w = _open_in(main, "ja")
    gate, real_add, order = threading.Event(), word_lists.add, []

    def slow_add(*a):
        order.append("add")
        gate.wait(10)
        return real_add(*a)
    real_mark = main.services.mark_words
    monkeypatch.setattr(word_lists, "add", slow_add)
    monkeypatch.setattr(main.services, "mark_words", lambda lang, marks: order.append("mark") or real_mark(lang, marks))
    w.add_field.setText("行灯")
    w.add_typed()
    assert wait_until(lambda: order == ["add"])
    _click_mark(w, "灯台")
    assert dict(_shown(w))["灯台"] == "learning" and w.pending
    gate.set()
    assert wait_until(lambda: not w.busy() and "灯台" in w.cleared and order == ["add", "mark"])
    assert "灯台" in word_marks.learning("ja")


def test_a_read_answering_while_marks_wait_keeps_their_rows_as_pressed(main, monkeypatch):
    """A read asked while a write of marks is out (the one after an Add) answers with the file as it still is: the
    rows waiting keep their ○."""
    _write("ja", JA)
    w = _open_in(main, "ja")
    gate, calls = _gated(main, monkeypatch)
    _click_mark(w, "灯台")
    w.read()                                                               # asked after the press: never dropped
    assert wait_until(lambda: w._asked and w.entries and dict(_shown(w))["灯台"] == "learning", 2)
    wait_until(lambda: False, 0.3)                                         # (the read's answer delivered)
    assert dict(_shown(w))["灯台"] == "learning"
    gate.set()
    assert wait_until(lambda: not w.busy() and "灯台" in w.cleared)


def test_a_press_and_fifty_picked_each_react_in_one_step_under_4_ms(main, monkeypatch):
    """The Qt guide's press bound on the window's thread (its own CPU time), on 10,000 known words: one ✓ press,
    and the action on fifty picked rows — the rows turned and the write handed to a worker, nothing waited for."""
    from tests.qt.test_guide import _own_ms, _speed
    own_ms = _own_ms()
    budget = 4.0 * _speed(own_ms)
    words = _known_file("ja", 10000)
    w = _open_in(main, "ja")
    gate, calls = _gated(main, monkeypatch)
    w.mark_known_row(words[3])                                             # (the first press: a write out, held)
    took = []
    t0 = own_ms()
    w.mark_known_row(words[5000])                                          # a row deep in the list
    took.append(own_ms() - t0)
    picked = w.list.selectionModel()
    picked.select(w.shown.index(100, 0), picked.SelectionFlag.ClearAndSelect)
    for row in range(101, 150):
        picked.select(w.shown.index(row, 0), picked.SelectionFlag.Select)
    t0 = own_ms()
    w.mark_picked()
    took.append(own_ms() - t0)
    assert dict(_shown(w))[words[5000]] == "learning"
    assert sum(1 for row in range(100, 150) if w.shown.index(row, 0).data(SOURCE) == "learning") == 50
    gate.set()
    assert wait_until(lambda: not w.busy() and not w.pending, 30)
    assert len(calls) == 2 and len(calls[1][1]) == 51
    print("KNOWN-UNMARK press, fifty picked, ms:", [round(t, 2) for t in took], "budget", round(budget, 2))
    assert max(took) < budget, (took, budget)


def test_the_other_language_never_gets_the_marks(main, monkeypatch):
    """Marks pressed in Japanese land in Japanese, even when the main window turns to Chinese while they wait: the
    switch waits for every write, the Chinese file untouched."""
    _write("ja", JA)
    _write("zh", [_entry(word, anki_sync.SOURCE, "2026-11-19T10:00:00", language="zh") for word in _zh_words(5)])
    w = _open_in(main, "ja")
    gate, calls = _gated(main, monkeypatch)
    _click_mark(w, "灯台")
    _click_mark(w, "看板")
    main.services.settings.set({"target_language": "zh"})
    gate.set()
    assert wait_until(lambda: not w.busy() and w.language == "zh" and w.entries and w.model.rowCount() == 5, 15)
    assert [call[0] for call in calls] == ["ja", "ja"]
    assert word_marks.learning("ja") == {"灯台", "看板"} and word_marks.learning("zh") == set()
    assert w.cleared == {} and w.pending == {} and not w.undo_button.isVisible()
    assert all(source == "known" for _word, source in _shown(w))


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_press_while_the_read_after_an_add_is_on_its_way_keeps_the_added_word(main, monkeypatch, language):
    """✓ pressed while the read after an *Add* is on its way: that read still lands — the added word shows at once,
    not at some later read — and the pressed row keeps its ○ (the read answers the file as it was before the press).
    A pre-existing slip the KNOWN-UNMARK review found: the press used to drop that read."""
    from app.services import word_lists
    words = _known_file(language, 5)
    added = "行灯" if language == "ja" else "灯塔"
    w = _open_in(main, language)
    gate, real, reads = threading.Event(), word_lists.read, []

    def held(kind, lang):
        listing = real(kind, lang)                         # (the file as it is now: the added word, no mark yet)
        reads.append(True)
        gate.wait(10)
        return listing
    monkeypatch.setattr(word_lists, "read", held)
    w.add_field.setText(added)
    w.add_typed()
    assert wait_until(lambda: reads)                       # the read after the Add has read the file, held
    _click_mark(w, words[2])
    assert dict(_shown(w))[words[2]] == "learning"
    assert wait_until(lambda: not w.busy() and words[2] in w.cleared)
    gate.set()
    assert wait_until(lambda: added in dict(_shown(w)), 2)
    wait_until(lambda: False, 0.3)                         # (every answer delivered)
    assert dict(_shown(w))[words[2]] == "learning" and dict(_shown(w))[added] == "known"
    assert words[2] in word_marks.learning(language)
    assert w.batch is None and not w.undo_button.isVisible()       # (one word's write: its ○ is its Undo)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_marks_pressed_while_a_write_runs_still_land_when_the_window_closes(main, monkeypatch, language):
    """✓ on one word (its write held), ✓ on two more (waiting for it), then the window closed before the first write
    answered: the waiting marks are written all the same — every press the learner saw turn lands — and the bar says
    what was done."""
    words = _known_file(language, 6)
    w = _open_in(main, language)
    gate, calls = _gated(main, monkeypatch)
    _click_mark(w, words[0])
    assert wait_until(lambda: calls)
    _click_mark(w, words[2])
    _click_mark(w, words[4])
    w.close()
    gate.set()
    assert wait_until(lambda: word_marks.learning(language) == {words[0], words[2], words[4]}, 10)
    assert [sorted(call[1]) for call in calls] == [[(words[0], "learning")],
                                                    sorted([(words[2], "learning"), (words[4], "learning")])]
    assert wait_until(lambda: main.bar_line.full() == "2 words: still learning", 5)


def test_a_search_that_hides_the_picked_rows_hides_their_action(main):
    """Rows picked, then a search that shows none of them: the picks are gone with the rows (Qt drops them on the
    list's reset), so their action goes too — never a stale *Still learning · 2* that does nothing."""
    _write("ja", JA)
    w = _open_in(main, "ja")
    w.list.setFocus()
    w.list.setCurrentIndex(w.shown.index(_row(w, "看板"), 0))
    picked = w.list.selectionModel()
    picked.select(w.shown.index(_row(w, "提灯"), 0), picked.SelectionFlag.Select)
    assert w.picked_button.text() == "Still learning · 2" and not w.picked_button.isHidden()
    w.search.setText("とうだい")                                            # 灯台 alone
    assert [word for word, _source in _shown(w)] == ["灯台"]
    assert w.picked_button.isHidden()


def test_delete_turns_the_current_row_when_one_other_row_is_picked(main, monkeypatch):
    """Delete acts on the current row (the one the keyboard is on) unless more than one row is picked: one picked row
    that is not the current one stays as it is."""
    _write("ja", JA)
    w = _open_in(main, "ja")
    w.list.setFocus()
    picked = w.list.selectionModel()
    picked.select(w.shown.index(_row(w, "提灯"), 0), picked.SelectionFlag.ClearAndSelect)
    picked.setCurrentIndex(w.shown.index(_row(w, "看板"), 0), picked.SelectionFlag.NoUpdate)
    QTest.keyClick(w.list, Qt.Key.Key_Delete)
    assert dict(_shown(w))["看板"] == "learning" and dict(_shown(w))["提灯"] == "known"
    assert wait_until(lambda: not w.busy() and not w.pending and w.sent is None)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_mark_waiting_for_an_add_still_lands_when_the_window_closes(main, monkeypatch, language):
    """✓ pressed while *Add* writes (the mark waits for it), then the window closed before the Add answered: the Add
    lands, then the mark — never dropped with the window."""
    from app.services import word_lists
    words = _known_file(language, 5)
    w = _open_in(main, language)
    gate, real_add, order = threading.Event(), word_lists.add, []

    def slow_add(*a):
        order.append("add")
        gate.wait(10)
        return real_add(*a)
    monkeypatch.setattr(word_lists, "add", slow_add)
    w.add_field.setText("行灯" if language == "ja" else "灯塔")
    w.add_typed()
    assert wait_until(lambda: order == ["add"])
    _click_mark(w, words[1])
    w.close()
    gate.set()
    assert wait_until(lambda: word_marks.learning(language) == {words[1]}, 10)
