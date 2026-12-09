"""SWAP-ASK (Sonic 2026-12-08; PROVISIONAL words): a swap on a card Surasura didn't make asks on *Needs you* — *A new
card* first, *Same card, new sentence* beside it, *Use this every time* ticked. Driven as a learner does: the card
read from Connect's record, the tick, the press, the worker, the bar's line.

What a wrong answer would cost: an answer that never reaches Connect (the swaps stranded), a default written when the
learner unticked it (or never written when ticked), or the answer run on the window's thread.
"""
import threading

from app.connect import swap
from app.qt import strings
from app.services import needs as service
from tests.qt.conftest import wait_until
from tests.qt.test_needs_you import button, entry_of, world  # noqa: F401  (`world`: the fixture)


def _world(world, monkeypatch, asks):
    connect = {"jobs": [], "gaps": [], "needs": [], "swaps": {"made": [], "waits": [], "asks": asks}}
    _seed, win, _writer, ny = world(connect=connect)
    got, written = [], []
    main = threading.main_thread()
    ny.answer_swap = lambda lang, ids, given: (got.append((lang, ids, given, threading.current_thread() is not main)),
                                               len(ids))[1]
    monkeypatch.setattr(win.services.settings, "set", lambda changes, **k: written.append(dict(changes)))
    return ny, got, written


def test_same_card_answers_every_listed_swap_on_a_worker_and_the_tick_keeps_it_as_the_default(world, monkeypatch):
    ny, got, written = _world(world, monkeypatch, [{"id": 7, "word": "借りる", "only_new": False},
                                                   {"id": 8, "word": "我们", "only_new": False}])
    entry = entry_of(ny, service.SWAP_ASK)
    names = [b.property("action") for b in ny.cards.buttons(entry.key)]
    assert names[:2] == ["swap_ask_new", "swap_ask_same"]                  # *A new card* first: preselected
    assert button(ny, entry.key, "swap_ask_same").text() == strings.NEEDS_ACTIONS["swap_ask_same"][0]
    card = next(c for c in ny.cards.findChildren(type(button(ny, entry.key, "swap_ask_new").parent()))
                if getattr(c, "every", None) is not None)
    assert card.every.isChecked() and card.every.text() == strings.NEEDS_SWAP_ASK_EVERY and card.every.toolTip()
    button(ny, entry.key, "swap_ask_same").click()
    assert wait_until(lambda: got, 5)
    assert got == [("ja", [7, 8], swap.SAME, True)] and written == [{swap.NOT_OURS: swap.SAME}]


def test_unticked_the_answer_is_for_these_swaps_only(world, monkeypatch):
    ny, got, written = _world(world, monkeypatch, [{"id": 9, "word": "借りる", "only_new": False}])
    entry = entry_of(ny, service.SWAP_ASK)
    card = next(c for c in ny.cards.findChildren(type(button(ny, entry.key, "swap_ask_new").parent()))
                if getattr(c, "every", None) is not None)
    card.every.setChecked(False)
    button(ny, entry.key, "swap_ask_new").click()
    assert wait_until(lambda: got, 5)
    assert got[0][1:3] == ([9], swap.NEW) and written == []


def test_a_card_of_another_note_type_offers_a_new_card_alone_and_never_writes_the_default(world, monkeypatch):
    # why: with one answer there is nothing chosen — a ticked *Use this every time* would make *A new card* the default
    # for every card Surasura didn't make, and the next one that could keep its reviews would never be asked
    ny, got, written = _world(world, monkeypatch, [{"id": 9, "word": "借りる", "only_new": True},
                                                   {"id": 10, "word": "我们", "only_new": True}])
    entry = entry_of(ny, service.SWAP_ASK)
    assert [b.property("action") for b in ny.cards.buttons(entry.key)][:1] == ["swap_ask_new"]
    assert not any(b.property("action") == "swap_ask_same" for b in ny.cards.buttons(entry.key))
    assert not [c for c in ny.cards.findChildren(type(button(ny, entry.key, "swap_ask_new").parent()))
                if getattr(c, "every", None) is not None]                  # no tick
    button(ny, entry.key, "swap_ask_new").click()
    assert wait_until(lambda: got, 5)
    assert got[0][1:3] == ([9, 10], swap.NEW) and written == []


def test_answered_already_the_bar_says_so_and_a_ticked_answer_is_still_kept_for_next_time(world, monkeypatch):
    # why (review, SWAP-ASK s2): the swaps answered elsewhere (the setting, another press) take nothing — the bar
    # must never say a card is being made, only that the answer is kept (ticked) or that nothing changed
    ny, got, written = _world(world, monkeypatch, [{"id": 7, "word": "借りる", "only_new": False}])
    ny.answer_swap = lambda lang, ids, given: (got.append(given), 0)[1]
    said = []
    monkeypatch.setattr(ny.win, "say", said.append)
    entry = entry_of(ny, service.SWAP_ASK)
    button(ny, entry.key, "swap_ask_new").click()
    assert wait_until(lambda: said, 5)
    assert said[-1] == strings.NEEDS_SWAP_ASK_GONE_KEPT and written == [{swap.NOT_OURS: swap.NEW}]
