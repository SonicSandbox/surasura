"""FIX-PRESTUDY (OPEN 68 b; the lead's ruling, one entry): a pre-studied part whose stone is lit (words new since its
mark, waiting for a look) gets *⛏ Mine these N* on its ⋯ — the words all at once, as if stepped onto in the journey
(`prestudied.mine_new`) — and its stone's tip says where that is. On a mined part it is the one entry: it does *Mine
the new words*' job too, so that entry is left out while the stone is lit and comes back once it isn't. The bar says
the press at once (pending), then the answer.

What a wrong answer would cost a learner: words he pre-studied waiting for ever with nothing to press (the report); two
entries that look alike, one of which leaves the stone lit; a press that says nothing until the store answers.

The whole flow as a learner walks it, on the real window over a real migrated store (`test_removed`'s `real`): a part
mined (its receipt and one made word) and pre-studied, a Generate's list that grew (one word waiting for a look, one
gone through), the ⋯ opened, ⛏ picked, the store, Connect's ledger, the kick and the bar. Real Japanese and Chinese
words; no Anki, no Connect run (the kick recorded).
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint  # noqa: E402

from app.connect import library  # noqa: E402
from app.qt import strings  # noqa: E402
from tests.qt.conftest import wait_until  # noqa: E402
from tests.qt.test_removed import real  # noqa: E402,F401  (real: a fixture)
from tests.qt.test_rows_prestudy_new import _tip  # noqa: E402
from tests.qt.test_top_up_press import WORDS, _generate, _open, _top_ups  # noqa: E402

STAMP = "2026-11-21T10:00:00.000000Z"


def _mined_and_marked(language, mined=True):
    """`before(store)`: the first NOW item pre-studied — the made word and the third gone through, the second waiting
    for a look — and, `mined`, mined with a card for the first word -> the hook (`.ids`, `.files`)."""
    made, waits, seen = WORDS[language]

    def before(store):
        import os
        item_id = store.ids("now")[0]
        if mined:
            library.record_batch(store, item_id, {made[0]: [101]}, "2026-11-20T10:00:00Z", batch="t-0")
        store.set_prestudied([item_id], True, "press", pressed_at=STAMP)
        store.record_prestudy(seed={item_id: [made, seen]})
        store.record_prestudy(add={item_id: [waits]})
        before.ids, before.files = [item_id], [os.path.basename(store.item(item_id)["rel_path"])]
    return before


def _lit(win, item_id, n):
    """Current's row holding `item_id` once its stone reads `n` waiting -> (row, episode)."""
    lst = win.page_widgets["current"].list
    found = []

    def look():
        for _kind, row, _lines in lst.model().entries:
            ep = next((e for e in getattr(row, "episodes", None) or () if e.id == item_id), None)
            if ep is not None and (getattr(ep, "pn_new", None) or 0) == n:
                found[:] = [row, ep]
                return True
        return False
    assert wait_until(look, 15), f"the part on Current with {n} waiting"
    return found


def _texts(menu):
    out = [a.text() for a in menu.actions()]
    menu.hide()
    return out


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_lit_mined_parts_menu_has_one_mine_entry_that_does_both_jobs(real, monkeypatch, language):
    # why: the lead's ruling — a lit, mined part's ⋯ showed *Mine the new words* AND ⛏ Mine these N. Now ⛏ alone:
    # its press turns the waiting word seen (the stone goes out) and asks *Mine the new words*' job too — one job in
    # Connect's ledger naming the waiting word and the word that joined since mining, with the press's time (first,
    # past the cap), never the word its card holds; Connect kicked; the bar says it at the press, then the answer
    before = _mined_and_marked(language)
    win, kicks = _open(real, language, before, monkeypatch)
    made, waits, seen = WORDS[language]
    _generate(language, before.files, [made, waits, seen])
    row, ep = _lit(win, before.ids[0], 1)
    assert "ep-top-up" not in [e.name for e in win.mine.episode_entries(row, ep)], "lit: the older entry is left out"
    lst = win.page_widgets["current"].list
    i = next(k for k, (_kind, r, _lines) in enumerate(lst.model().entries) if r is row)
    assert "• ⋯ ⛏ Mine these 1" in _tip(lst, i, ep.id), "the stone's tip says where its words are mined"
    m = win.items.episode_menu(row, ep, QPoint(0, 0))
    mines = [a for a in m.actions() if a.text() in ("⛏ Mine these 1", strings.TOP_UP)]
    assert [a.text() for a in mines] == ["⛏ Mine these 1"], "one entry, not two"
    assert mines[0].isEnabled() and "1 new since you pre-studied" in mines[0].toolTip()
    mines[0].trigger()
    m.hide()
    assert win.bar_line.full().startswith("⛏ Mining 1 new from"), "pending at the press, before the store answers"
    assert wait_until(lambda: len(_top_ups(language)) == 1, 10)
    (job,) = _top_ups(language)
    assert job["item_id"] == ep.id and job["asked_at"] and job["state"] == "queued"
    assert job["words"] == sorted([waits, seen]), "both jobs in one: the waiting word and the new one, never `made`"
    assert wait_until(lambda: kicks, 5), "Connect kicked"
    assert wait_until(lambda: win.bar_line.full().endswith(": cards on their way"), 5), win.bar_line.full()
    row, ep = _lit(win, before.ids[0], 0)
    texts = _texts(win.items.episode_menu(row, ep, QPoint(0, 0)))
    assert strings.TOP_UP in texts and not any(t.startswith("⛏") for t in texts), "not lit: the older entry is back"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_lit_part_not_mined_yet_mines_nothing_and_its_stone_goes_out(real, monkeypatch, language):
    # why: a part not mined yet has no *Mine the new words*; ⛏ turns its waiting word seen (its first mining takes it
    # then) and asks Connect for no job — never a job for a part Connect hasn't mined
    before = _mined_and_marked(language, mined=False)
    win, kicks = _open(real, language, before, monkeypatch)
    made, waits, seen = WORDS[language]
    _generate(language, before.files, [made, waits, seen])
    row, ep = _lit(win, before.ids[0], 1)
    m = win.items.episode_menu(row, ep, QPoint(0, 0))
    assert strings.TOP_UP not in [a.text() for a in m.actions()]
    next(a for a in m.actions() if a.text() == "⛏ Mine these 1").trigger()
    m.hide()
    row, ep = _lit(win, before.ids[0], 0)
    assert _top_ups(language) == [] and kicks == [], "not mined: no job, nothing to wake"
    assert wait_until(lambda: win.bar_line.full() == strings.ITEM_EP_MINED["later"].format(n=1, ep=ep.label), 5), \
        "no job queued now: the bar never says cards are on their way"


def test_a_press_that_fails_says_so_never_that_nothing_waits(real, monkeypatch):
    # why (the review's finding): a failure (a broken store, a bug) fell back to *Nothing new waits* — a lie that
    # sends him away while his words still wait; the stone stays lit, so he can press again
    from app.services import prestudied
    before = _mined_and_marked("ja", mined=False)
    win, _kicks = _open(real, "ja", before, monkeypatch)
    row, ep = _lit(win, before.ids[0], 1)

    def broken(_lang, _item):
        raise RuntimeError("disk I/O error")
    monkeypatch.setattr(prestudied, "mine_new", broken)
    m = win.items.episode_menu(row, ep, QPoint(0, 0))
    next(a for a in m.actions() if a.text() == "⛏ Mine these 1").trigger()
    m.hide()
    assert wait_until(lambda: win.bar_line.full() == strings.ITEM_EP_MINE_FAILED.format(ep=ep.label), 5), \
        win.bar_line.full()
    assert _lit(win, before.ids[0], 1), "still lit: the press can be made again"
