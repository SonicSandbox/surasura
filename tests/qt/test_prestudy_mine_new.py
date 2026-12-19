"""FIX-PRESTUDY (OPEN 68 b): a pre-studied part whose stone is lit (words new since its mark, waiting for a look) gets
*⛏ Mine these N* on its ⋯ — the words all at once, as if stepped onto in the journey (`prestudied.mine_new`) — and its
stone's tip says where that is. The bar says it at the press (pending), then the answer.

What a wrong answer would cost a learner: words he pre-studied waiting for ever with nothing to press (the report), or
a press that says nothing until the store answers.

On the window's synthetic seed (invented titles; Japanese and Chinese libraries), through the stand-in store.
"""
import threading
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QPoint  # noqa: E402

from app.qt import item_menu  # noqa: E402
from app.services import prestudied  # noqa: E402
from tests.qt.conftest import wait_until  # noqa: E402
from tests.qt.test_current import _settings, _stones_sheet, current, seeded  # noqa: E402,F401 (fixtures)
from tests.qt.test_rows_prestudied import LANGUAGES, _row_with, window  # noqa: E402,F401
from tests.qt.test_rows_prestudy_new import _marked, _tip  # noqa: E402


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_lit_stones_menu_mines_its_new_words_at_once_and_says_so(window, monkeypatch, language):
    seed, win = window(language)
    lst = current(win)
    i, row, item, ep = _marked(seed, lst)
    said = []                                       # the seed's stand-in store has no writer: the bar, by hand
    monkeypatch.setattr(win, "moves", SimpleNamespace(say=said.append, refused=lambda: None))
    monkeypatch.setattr(item_menu.ItemActions, "_refused_tip", lambda self: None)
    items = item_menu.ItemActions(win)
    m = items.episode_menu(row, ep, QPoint(0, 0))
    assert not any(a.text().startswith("⛏") for a in m.actions()), "nothing waits: no ⛏ entry"
    m.hide()
    seed.library.set_waiting({ep.id: 3})
    assert wait_until(lambda: lst.model().entries[i][1] is not row)
    row = lst.model().entries[i][1]
    ep = row.episodes[item.index]
    assert _tip(lst, i, ep.id)[3] == "• ⋯ ⛏ Mine these 3", "the stone's tip says where its words are mined"
    asked, gate = [], threading.Event()

    def mine_new(lang, item_id):
        asked.append((lang, item_id))
        gate.wait(5)
        return 3
    monkeypatch.setattr(prestudied, "mine_new", mine_new)
    m = items.episode_menu(row, ep, QPoint(0, 0))
    act = next(a for a in m.actions() if a.text() == "⛏ Mine these 3")
    assert act.isEnabled() and "3 new since you pre-studied" in act.toolTip()
    act.trigger()
    m.hide()
    assert said and said[-1].startswith("⛏ Mining 3 new from"), "pending at the press, before the store answers"
    gate.set()
    assert wait_until(lambda: said[-1].endswith(": cards on their way"), 5), said
    assert asked == [(win.language, ep.id)]
