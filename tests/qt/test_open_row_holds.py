"""A row opened on Current stays under the hand (J-VIEW). Current opens one row at a time: a press on a lower row closes
the open one above it, and the list kept its scroll value, so the pressed row went up by the closed row's whole height
(588 px for a 14-episode show: off the screen). `RowsView.toggle` now holds the pressed row where it was.

What a wrong answer would cost a learner: he scrolls down, opens a show, and the list jumps to other shows; he has to look
for the one he just pressed. Where the list has nothing left to scroll the row can't be held exactly: it stays whole on
the screen, as near as the list's end or start lets it.
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, Qt                                     # noqa: E402
from PyQt6.QtTest import QTest                                          # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget                       # noqa: E402

from app.qt import rows                                                 # noqa: E402
from app.services import view_rows as vr                                # noqa: E402
from tests.test_view_rows import WORKS, _works, eps, items_of           # noqa: E402,F401

NAMES = {"ja": ("星降る街の小さな工房", "雲の上の郵便屋さん"), "zh": ("星光下的小作坊", "云上的邮递员")}


def _settle():
    for _ in range(10):
        QApplication.processEvents()


@pytest.fixture
def shows(qapp):
    """(language, parts of each show) -> a painted Current list of 14 shows of their own, none open."""
    made = []

    def make(lang="ja", parts=14, size=(1100, 700)):
        names = NAMES[lang]
        spec = [("now", 1 + k % 2, 100 + k, eps(f"{names[k % 2]}{k}", 1, parts), {}) for k in range(14)]
        view = vr.build(items_of(spec), WORKS, {"mine_line": 20},
                        pieces={100 + k: {"id": 100 + k, "title": None, "kind": "run"} for k in range(14)})
        host = QWidget()
        host.resize(*size)
        lst = rows.RowsView("Current", parent=host)
        lst.resize(*size)
        host.show()
        lst.set_entries([(rows.HERO if k == 0 else rows.ROW, r, ()) for k, r in enumerate(view.rows)])
        _settle()
        made.append(host)
        return lst
    yield make
    for host in made:
        host.close()


def _top(lst, i):
    return lst.visualRect(lst.model().index(i, 0)).top()


def _put(lst, i, y):
    """Scrolled so row `i`'s top is `y` px down the list (or as near as it scrolls). -> where it is."""
    bar = lst.verticalScrollBar()
    bar.setValue(bar.value() + _top(lst, i) - y)
    _settle()
    return _top(lst, i)


def _press(lst, i):
    r = lst.visualRect(lst.model().index(i, 0))
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=QPoint(r.center().x(), r.top() + 12))
    _settle()


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("above,pressed", [(0, 3), (1, 2), (1, 5), (3, 13)], ids=["up-next", "next-row", "mid", "last"])
def test_a_lower_row_pressed_stays_where_it_was_as_the_open_one_above_closes(shows, lang, above, pressed):
    lst = shows(lang)
    lst.toggle(lst.model().index(above, 0))
    _settle()
    was = _put(lst, pressed, 200)                        # (200: a place each can still have once the row above closed)
    _press(lst, pressed)
    assert lst.model().open_key == lst.model().entries[pressed][1].key
    assert _top(lst, pressed) == was


def test_a_row_above_the_open_one_and_the_same_row_pressed_twice_stay_too(shows):
    lst = shows()
    lst.toggle(lst.model().index(8, 0))
    _settle()
    was = _put(lst, 5, 200)
    _press(lst, 5)
    assert _top(lst, 5) == was
    _press(lst, 5)                                       # closed again
    assert lst.model().open_key is None and _top(lst, 5) == was


def test_enter_on_a_lower_row_holds_it_as_a_click_does(shows):
    lst = shows()
    lst.toggle(lst.model().index(1, 0))
    _settle()
    lst.setCurrentIndex(lst.model().index(6, 0))
    was = _put(lst, 6, 260)
    QTest.keyClick(lst, Qt.Key.Key_Return)
    _settle()
    assert lst.model().open_key == lst.model().entries[6][1].key and _top(lst, 6) == was


def test_with_nothing_left_to_scroll_the_pressed_row_is_still_whole_on_the_screen(shows):
    """The last row opened with too little under it (one-episode shows), and a row near the top whose open neighbour's
    lines were all that let the list scroll: the list stands at its end or its start, the row on the screen."""
    for parts, above, pressed, y in ((1, 0, 13, 20), (14, 0, 1, 640)):
        lst = shows(parts=parts)
        lst.toggle(lst.model().index(above, 0))
        _settle()
        _put(lst, pressed, y)
        _press(lst, pressed)
        bar, r = lst.verticalScrollBar(), lst.visualRect(lst.model().index(pressed, 0))
        assert lst.model().open_key == lst.model().entries[pressed][1].key
        assert 0 <= r.top() < lst.viewport().height() - 40, (parts, r)
        assert bar.minimum() <= bar.value() <= bar.maximum()
