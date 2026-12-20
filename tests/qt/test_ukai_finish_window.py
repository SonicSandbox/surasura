"""鵜 Ukai's finish through the real window (UKAI-WATCH-FIRST B; `modules/ukai/qt_youtube.finished`): the job the door's
`study.finished_route` hands the window's thread, on a real migrated store with the real writer, the real drag
controller (`win.moves`) and its toast — ja and zh.

What a wrong answer would cost a learner:
  * a video he studied and watched to its end left un-marked, or marked ✓ Done with its cards not first;
  * the toast's Undo taking back only the ✓ Done and leaving the pin (or the reverse): one Undo, both back;
  * 🃏 *Mine it too* offered on a title that has cards (or missing on one that has none);
  * a video he followed but never studied not reaching 🏁 Finished, or its Undo not bringing it back.
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication

from app.qt import drag, strings
from modules.ukai import qt_youtube, study
from tests.qt.conftest import wait_until
from tests.qt.test_drag import real  # noqa: F401 (a fixture)


def _button(win, text):
    """The toast's button named `text` (its Undo, 🃏 *Mine it too*), or None."""
    QApplication.processEvents()
    return next((b for b in win.toasts.card.buttons if b.text() == text), None)


def _now_row(win, i=2):
    return win.page_widgets["current"].view_model.rows[i]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_studied_video_finished_is_done_and_first_with_one_toast_and_its_undo_takes_both_back(real, language):
    store, win, _writer = real(language)
    row = _now_row(win)
    item = drag.ids_of(row)[0]
    tier = store.item(item)["tier"]
    job = {"kind": "studied", "item": item, "title": row.title, "watch": True, "pin": True, "mine": True,
           "closed": False}
    qt_youtube.finished(win, job)
    assert wait_until(lambda: store.item(item)["watched"] and store.item(item)["pinned"] is not None, 10)
    # one toast, the watch's words, with *Mine it too* (no card made or asked) and Undo
    assert wait_until(lambda: win.toasts.card.base == study.FINISHED_DONE.format(title=row.title), 5)
    assert _button(win, study.MINE_TOO) is not None
    assert wait_until(lambda: not win.moves.tickets, 5)
    _button(win, strings.TOAST_UNDO).click()                                # the toast's one Undo
    assert wait_until(lambda: not store.item(item)["watched"] and store.item(item)["pinned"] is None, 10)
    assert store.item(item)["tier"] == tier                                 # where it was, untouched otherwise


def test_a_studied_video_watched_already_gets_its_pin_alone_and_no_mine_button_with_cards(real):
    store, win, writer = real("ja")
    row = _now_row(win)
    item = drag.ids_of(row)[0]
    job = {"kind": "studied", "item": item, "title": row.title, "watch": False, "pin": True, "mine": False,
           "closed": True}
    qt_youtube.finished(win, job)
    assert wait_until(lambda: store.item(item)["pinned"] is not None, 10)
    assert wait_until(lambda: win.toasts.card.base == study.FINISHED_PIN.format(title=row.title), 5)
    assert _button(win, study.MINE_TOO) is None                             # (it has cards, or they were asked)
    assert not store.item(item)["watched"]
    assert wait_until(lambda: not win.moves.tickets, 5)
    _button(win, strings.TOAST_UNDO).click()
    assert wait_until(lambda: store.item(item)["pinned"] is None, 10)


def test_a_video_followed_not_studied_goes_to_finished_and_its_undo_brings_it_back(real):
    store, win, _writer = real("ja")
    row = _now_row(win)
    item = drag.ids_of(row)[0]
    tier = store.item(item)["tier"]
    job = {"kind": "watched", "item": item, "title": row.title, "finish": True, "closed": False}
    qt_youtube.finished(win, job)
    assert wait_until(lambda: store.item(item)["tier"] == "graduated", 10)
    assert wait_until(lambda: win.toasts.card.base == study.TO_FINISHED.format(title=row.title), 5)
    assert wait_until(lambda: not win.moves.tickets, 5)
    _button(win, strings.TOAST_UNDO).click()
    assert wait_until(lambda: store.item(item)["tier"] == tier, 10)


def test_a_refused_watch_mark_writes_no_pin_alone(real, monkeypatch):
    # the writer refuses ✓ Done (a read-only store meanwhile, a writer let go at a switch): the pin never goes alone —
    # half the pair, with no toast whose Undo could take it back
    store, win, writer = real("ja")
    row = _now_row(win)
    item = drag.ids_of(row)[0]
    pins = []
    monkeypatch.setattr(writer, "set_watched", lambda *a, **k: None)
    real_pin = writer.pin
    monkeypatch.setattr(writer, "pin", lambda *a, **k: pins.append(a) or real_pin(*a, **k))
    qt_youtube.finished(win, {"kind": "studied", "item": item, "title": row.title, "watch": True, "pin": True,
                              "mine": True, "closed": False})
    for _ in range(50):
        QApplication.processEvents()
    assert pins == [] and store.item(item)["pinned"] is None and not store.item(item)["watched"]


def test_a_finish_for_the_library_that_was_open_never_writes_into_the_one_open_now(real):
    # the door read the library open then; the window switched libraries before the job reached its thread: the item
    # id is that library's, never this one's — nothing written here
    store, win, writer = real("ja")
    row = _now_row(win)
    item = drag.ids_of(row)[0]
    qt_youtube.finished(win, {"kind": "studied", "item": item, "title": row.title, "watch": True, "pin": True,
                              "mine": True, "closed": False, "data_dir": writer.opener.data_dir + "-other"})
    for _ in range(50):
        QApplication.processEvents()
    assert wait_until(lambda: writer.idle(0.5), 5)                       # (anything given has been written)
    QApplication.processEvents()
    assert not store.item(item)["watched"] and store.item(item)["pinned"] is None
    # the library it came from (this one): written as before
    qt_youtube.finished(win, {"kind": "studied", "item": item, "title": row.title, "watch": True, "pin": True,
                              "mine": True, "closed": False, "data_dir": writer.opener.data_dir})
    assert wait_until(lambda: store.item(item)["watched"] and store.item(item)["pinned"] is not None, 10)
