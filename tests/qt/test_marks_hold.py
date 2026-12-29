"""No ✓ the learner saw painted is lost, or lands in the other language (MARKS-HOLD; `app/services/hand_marks.py`): the
window's own presses, on real words, with the known words' file held as a sync waiting for Anki holds it.

What a wrong answer would cost: words marked, Surasura closed, and the words not marked the next day; a Japanese word in
the Chinese known words; a JLPT ✓ that goes back with no word of why.
"""
import threading

import pytest

pytest.importorskip("PyQt6")

from app import anki_sync
from app.qt import bridge, shell, strings, windows, word_peek
from app.qt.word_lists_window import WordListsWindow
from app.services import hand_marks, word_marks
from tests.qt.conftest import wait_until
from tests.qt.test_jobs_bar import _services_only
from tests.qt.test_mado_lt_your_words_window import JA, _click_mark, _entry, _write
from tests.qt.test_stats_build import _rest_on_a_waiting_word, library  # noqa: F401
from tests.qt.test_word_lists_window import _fresh_session, main  # noqa: F401
from tests.test_hand_marks import Elsewhere, _closed_with, _kept, _new_process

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


def _long(language, monkeypatch):
    """A sync that holds the known words past anything a test does: no press is refused before the close."""
    sync = Elsewhere(language, monkeypatch)
    monkeypatch.setattr(anki_sync, "KNOWN_LOCK_WAIT", 60)
    return sync


def _close(win):
    win.close()
    win.services.shutdown(0.5)
    assert bridge.wait_for_workers(10000)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_check_on_the_word_card_outlives_a_close_while_a_sync_waits_for_anki(qapp, monkeypatch, language):
    _known(language, "学校")
    win = _open(qapp, language)
    card = _card(win)
    sync = _long(language, monkeypatch)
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


def test_a_start_writes_what_the_last_close_kept(qapp):
    word = WORDS["ja"][0]
    _known("ja", "学校")
    _closed_with("ja", [(word, "known")])
    services = _services_only([])                                 # (`Services.start`, as the window's loop runs it)
    assert wait_until(lambda: _kept("ja") is None, 10)
    assert word_marks.states("ja", [word]) == {word: "known"}
    services.shutdown(0.05)


def test_a_mark_whose_write_waits_is_on_disk_and_never_written_by_a_surasura_that_closed(qapp, monkeypatch):
    # The window's own writer: on disk as its wait begins (a crash), and let go once the next start may have opened
    first, second = WORDS["ja"][:2]
    _known("ja", "学校")
    services, answers = shell.Services(), []
    asked = [services.hand_marks.asked("ja", [(word, "known")]) for word in (first, second)]
    sync = _long("ja", monkeypatch)

    def write():
        for number, word in zip(asked, (first, second)):
            answers.append(services.mark_asked(number, "ja", [(word, "known")]))
    writer = threading.Thread(target=write)
    writer.start()
    try:
        assert wait_until(lambda: _kept("ja") == [(first, "known"), (second, "known")], 10)
        services.hand_marks.window_gone()
        services.shutdown(0.05)
        writer.join(10)
        assert not writer.is_alive() and [a.busy for a in answers] == [True, True]
    finally:
        sync.ends()
    assert services.mark_asked(asked[1], "ja", [(second, "known")]).busy, "nor once the known words are free"
    assert word_marks.marks("ja") == {} and _kept("ja") == [(first, "known"), (second, "known")]


def test_a_check_refused_while_the_window_closes_is_kept(qapp, monkeypatch):
    # Why: refused after the close began, its answer reached no one: the ✓ was neither put back nor kept
    word = WORDS["ja"][0]
    _known("ja", "学校")
    win = _open(qapp, "ja")
    services = win.services
    number = services.hand_marks.asked("ja", [(word, "known")])
    win.closing.connect(lambda: services.hand_marks.answered(number, landed=False))
    _close(win)
    assert _kept("ja") == [(word, "known")]


def test_a_check_lands_in_the_language_it_was_pressed_in(qapp, monkeypatch):
    # Why: the card's queue asked which language is open when its turn came: 病気 went into the Chinese known words
    _known("ja", "学校")
    _known("zh", "学校")
    win = _open(qapp, "ja")
    card = _card(win)
    word_marks.apply("ja", [("学校", "ignore")])
    sync = _long("ja", monkeypatch)
    answers = []
    try:
        for word in WORDS["ja"][:2]:
            card._write(win._card_mark([(word, "known")]), answers.append)
        card._write(win._card_states(["学校"]), answers.append)
        win.language = "zh"
    finally:
        sync.ends()
    assert wait_until(lambda: len(answers) == 3, 30)
    assert answers[2] == {"学校": "ignore"}, "the states read are Japanese's too"
    word_marks.apply("ja", [("学校", None)])
    assert word_marks.marks("ja") == {word: "known" for word in WORDS["ja"][:2]}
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


def test_the_loanwords_marked_known_outlive_a_close(main, library, monkeypatch):  # noqa: F811
    w = windows.show(main, "word-lists", WordListsWindow)
    assert wait_until(lambda: w.entries is not None)
    w.loans_button.click()
    assert wait_until(lambda: w.loan_chips.count() > 0)
    kept, sync = w.loans_kept(), _long("ja", monkeypatch)
    try:
        w.loans_mark.click()
        w.loans_mark.click()                                      # (a second press while the first waits adds nothing)
        _close(main)
        assert _kept("ja") == [(word, "known") for word in kept]
    finally:
        sync.ends()


def test_a_jlpt_words_check_outlives_a_close(main, library, monkeypatch):  # noqa: F811
    section, cell = _rest_on_a_waiting_word(main)
    sync = _long("ja", monkeypatch)
    try:
        section.panel.know.click()
        assert cell.key in section.grid.known_now
        _close(main)
        assert _kept("ja") == [(cell.key[0], "known")]
    finally:
        sync.ends()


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
