"""No ✓ the learner saw painted is lost, or lands in the other language (MARKS-HOLD; `app/services/hand_marks.py`): the
window's own presses, on real words, with the known words' file held as a sync waiting for Anki holds it.

What a wrong answer would cost: words marked, Surasura closed, and the words not marked the next day; a Japanese word in
the Chinese known words; a JLPT ✓ that goes back with no word of why.
"""
import json
import os

import pytest

pytest.importorskip("PyQt6")

from app import anki_sync, path_utils
from app.qt import bridge, shell, strings, windows, word_peek
from app.qt.word_lists_window import WordListsWindow
from app.services import hand_marks, word_lists, word_marks
from tests.qt.conftest import wait_until
from tests.qt.test_mado_lt_your_words_window import JA, _click_mark, _entry, _write
from tests.qt.test_stats_build import _rest_on_a_waiting_word, library  # noqa: F401
from tests.qt.test_word_lists_window import _fresh_session, main  # noqa: F401
from tests.test_hand_marks import Elsewhere, _kept, _new_process

WORDS = {"ja": ("幽霊", "病気", "約束"), "zh": ("风筝", "鲁迅", "百草园")}


@pytest.fixture(autouse=True)
def _session():
    _new_process()
    yield
    _new_process()


def _known(language, *words):
    _write(language, [_entry(word, anki_sync.SOURCE, "2026-11-01T10:00:00", language=language) for word in words])


def _open(qapp, language):
    services = shell.Services()
    services.settings.set({"target_language": language})
    services.settings.flush(5)
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.show()
    return win


def _card(win):
    """The word card of a window with no library on screen, wired as the window wires its own."""
    return word_peek.PeekHost(win, None, None, mark=win._card_mark, undo=win._card_undo, states=win._card_states)


def _close(win):
    win.close()
    win.services.shutdown(0.5)
    assert bridge.wait_for_workers(10000)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_check_on_the_word_card_outlives_a_close_while_a_sync_waits_for_anki(qapp, monkeypatch, language):
    _known(language, "学校")
    win = _open(qapp, language)
    card = _card(win)
    sync = Elsewhere(language, monkeypatch)
    try:
        for word in WORDS[language]:
            card._mark([(word, "known", None)])
        _close(win)
        assert _kept(language) == [(word, "known") for word in WORDS[language]]
    finally:
        sync.ends()
    assert card._writes.idle(10)
    _new_process()
    again = hand_marks.HandMarks()
    assert again.write_kept()
    assert word_marks.states(language, WORDS[language]) == {word: "known" for word in WORDS[language]}


def test_a_check_lands_in_the_language_it_was_pressed_in(qapp, monkeypatch):
    # Why: the card's queue asked which language is open when its turn came: 病気 went into the Chinese known words
    _known("ja", "学校")
    _known("zh", "学校")
    win = _open(qapp, "ja")
    card = _card(win)
    sync = Elsewhere("ja", monkeypatch)
    monkeypatch.setattr(anki_sync, "KNOWN_LOCK_WAIT", 20)
    answers = []
    try:
        for word in WORDS["ja"][:2]:
            card._write(win._card_mark([(word, "known")]), answers.append)
        card._write(win._card_states(["学校"]), answers.append)
        win.language = "zh"
    finally:
        sync.ends()
    assert wait_until(lambda: len(answers) == 3, 30)
    assert {w: m for w, m in word_marks.marks("ja").items()} == {word: "known" for word in WORDS["ja"][:2]}
    assert word_marks.marks("zh") == {}
    win.language = "ja"
    undo = win._card_undo(answers[0].undo_id)
    win.language = "zh"
    assert undo().done and set(word_marks.marks("ja")) == {WORDS["ja"][1]}
    win.language = "ja"
    _close(win)


def test_the_marks_waiting_in_the_known_words_list_outlive_a_close(main):  # noqa: F811
    """Three ✓ turned to Still learning one right after the other, then the main window closed: the first is on its
    way, the two others wait in the list for its answer — which a close drops."""
    _write("ja", JA)
    w = windows.show(main, "word-lists", WordListsWindow)
    assert wait_until(lambda: w.entries)
    pressed = [e[0] for e in w.entries if e[1] == "known"][:3]
    for word in pressed:
        _click_mark(w, word)
    assert len(w.pending) == 2
    _close(main)
    _new_process()
    assert hand_marks.HandMarks().write_kept() and _kept("ja") is None
    known = anki_sync._known_keys(anki_sync._read_known_file("ja")[1])
    assert not known & set(pressed), "each no longer known (one marked by hand has its own entry gone)"


def test_a_mark_that_landed_leaves_nothing_kept(main):  # noqa: F811
    _write("ja", JA)
    w = windows.show(main, "word-lists", WordListsWindow)
    assert wait_until(lambda: w.entries)
    _click_mark(w, next(e[0] for e in w.entries if e[1] == "known"))
    assert wait_until(lambda: not w.busy() and w.cleared, 10)
    assert main.services.hand_marks._asks == {} and _kept("ja") is None


# --- a JLPT ✓ that couldn't be written says why ----------------------------------------------------------------------- #
WHY = "Your known words are being updated by Anki known-words sync."


@pytest.fixture
def said(main, monkeypatch):  # noqa: F811
    lines = []
    monkeypatch.setattr(main, "say", lambda text, hold=None: lines.append(text))
    return lines


def _toasts(main, monkeypatch):  # noqa: F811
    shown = []
    monkeypatch.setattr(main.toasts, "show", lambda message, undo=None, **_k: shown.append((message, undo)))
    return shown


@pytest.mark.parametrize("breaks", [False, True], ids=["refused", "broke"])
def test_a_jlpt_words_check_and_its_undo_say_why_they_failed(main, library, monkeypatch, said, breaks):  # noqa: F811
    def refused(*_a, **_k):
        if breaks:
            raise OSError(WHY)
        return word_marks.Marked(error=WHY, busy=True)
    toasts = _toasts(main, monkeypatch)
    section, cell = _rest_on_a_waiting_word(main)
    with monkeypatch.context() as held:
        held.setattr(word_marks, "apply", refused)
        section.panel.know.click()
        assert wait_until(lambda: said, 10) and said == [strings.WORDS_MARK_FAILED.format(why=WHY)]
        assert cell.key not in section.grid.known_now and toasts == [] and main.services.hand_marks._asks == {}
    section.panel.know.click()
    assert wait_until(lambda: toasts, 10)
    monkeypatch.setattr(word_marks, "undo", refused)
    toasts[0][1]()
    assert wait_until(lambda: len(said) == 2, 10) and said[1] == said[0]
    assert cell.key in section.grid.known_now, "still known: the Undo changed nothing"


@pytest.mark.parametrize("breaks", [False, True], ids=["refused", "broke"])
def test_a_grammar_points_check_and_its_undo_say_why_they_failed(main, library, monkeypatch, said, breaks):  # noqa: F811
    from app import jlpt
    from app.services import grammar_marks

    def refused(*_a, **_k):
        if breaks:
            raise OSError(WHY)
        return grammar_marks.Marked(error=WHY)
    toasts = _toasts(main, monkeypatch)
    section, _cell = _rest_on_a_waiting_word(main)
    point = jlpt.points()[0].id
    with monkeypatch.context() as held:
        held.setattr(grammar_marks, "apply", refused)
        section._know(point)
        assert wait_until(lambda: said, 10) and said == [strings.WORDS_MARK_FAILED.format(why=WHY)]
        assert section.point_marks[point] is False
    section._know(point)
    assert wait_until(lambda: toasts, 10)
    monkeypatch.setattr(grammar_marks, "undo", refused)
    toasts[0][1]()
    assert wait_until(lambda: len(said) == 2, 10) and said[1] == said[0] and section.point_marks[point] is True
