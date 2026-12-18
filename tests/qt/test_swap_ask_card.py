"""SWAP-ASK (Sonic 2026-12-08; PROVISIONAL words): a swap on a card Surasura didn't make asks on *Needs you* — *A new
card* first, *Same card, new sentence* beside it, *Use this every time* ticked. Driven as a learner does: the card
read from Connect's record, the tick, the press, the worker, the bar's line.

What a wrong answer would cost: an answer that never reaches Connect (the swaps stranded), a default written when the
learner unticked it (or never written when ticked), or the answer run on the window's thread.
"""
import threading

from app.connect import swap
from app.qt import strings, style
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
    # SWAP-KEEP: *A new card*, kept for next time, is ⏸ *Suspend it* (the setting's own value)
    assert said[-1] == strings.NEEDS_SWAP_ASK_GONE_KEPT and written == [{swap.NOT_OURS: swap.SUSPEND}]


def _crossed(world, monkeypatch, asks):
    ny, got, written = _world(world, monkeypatch, asks)
    listed = ny.read_connect("ja")["swaps"]["asks"]
    calls, main = [], threading.main_thread()

    def drop(lang, ids):
        calls.append(("drop", lang, list(ids), threading.current_thread() is not main))
        listed[:] = [a for a in listed if a["id"] not in ids]           # Connect's record: the asks gone
        return list(ids)

    def restore(lang, ids):
        calls.append(("restore", lang, list(ids), threading.current_thread() is not main))
        listed[:] = list(asks)
        return len(ids)
    ny.drop_swaps, ny.restore_swaps = drop, restore
    return ny, got, written, calls


def test_the_asks_cross_drops_the_held_swaps_at_once_and_undo_asks_again(world, monkeypatch):
    # why (Sonic 2026-12-09): the ask gets a ✕ — the held swaps dropped, nothing answered and no default written;
    # the card goes at the press (every press reacts at once), and the toast's Undo brings the same ask back
    asks = [{"id": 7, "word": "借りる", "only_new": False}, {"id": 8, "word": "我们", "only_new": False}]
    ny, got, written, calls = _crossed(world, monkeypatch, asks)
    entry = entry_of(ny, service.SWAP_ASK)
    cross = button(ny, entry.key, "swap_ask_drop")
    assert cross.text() == "✕" and cross.accessibleName() == "Dismiss" and cross.toolTip().startswith("Dismiss")
    assert [b.property("action") for b in ny.cards.buttons(entry.key)][:2] == ["swap_ask_new", "swap_ask_same"]
    cross.click()
    assert entry.key not in {e.key for e in ny.shown_entries()}         # gone at the press, before the worker ends
    assert wait_until(lambda: calls and ny.win.toasts.card.isVisible(), 5)
    assert calls == [("drop", "ja", [7, 8], True)] and got == [] and written == []
    assert ny.win.toasts.card.base == strings.NEEDS_SWAP_ASK_DROPPED_N.format(n=2)
    ny.win.toasts.card.buttons[0].click()                               # its Undo
    assert wait_until(lambda: len(calls) == 2 and entry.key in {e.key for e in ny.shown_entries()}, 5)
    assert calls[1] == ("restore", "ja", [7, 8], True)


def test_the_asks_cross_is_the_same_glyph_button_as_every_cards_dismiss(world, monkeypatch):
    # one ✕ (NEEDS-PLAY's glyph button, the lead's fold): the ask's ✕ is drawn as every *Needs you* card's Dismiss —
    # one ink height on the button's middle — its words *Dismiss* its name and its tip's first word
    ny, got, written, calls = _crossed(world, monkeypatch, [{"id": 7, "word": "借りる", "only_new": False}])
    cross = button(ny, entry_of(ny, service.SWAP_ASK).key, "swap_ask_drop")
    assert isinstance(cross, style.GlyphButton)
    assert (cross.text(), cross.accessibleName(), cross.toolTip()) == ("✕", "Dismiss",
                                                                       strings.NEEDS_ICONS["swap_ask_drop"][1])
    assert strings.NEEDS_ICONS["swap_ask_drop"][0] == strings.NEEDS_ICONS["dismiss"][0]


def test_the_other_note_type_ask_has_the_cross_too_and_one_swap_says_its_word(world, monkeypatch):
    ny, got, written, calls = _crossed(world, monkeypatch, [{"id": 9, "word": "借りる", "only_new": True}])
    entry = entry_of(ny, service.SWAP_ASK)
    button(ny, entry.key, "swap_ask_drop").click()
    assert wait_until(lambda: calls and ny.win.toasts.card.isVisible(), 5)
    assert ny.win.toasts.card.base == strings.NEEDS_SWAP_ASK_DROPPED.format(word="借りる")
    assert calls == [("drop", "ja", [9], True)] and got == [] and written == []


def test_a_cross_that_fails_puts_the_ask_back_and_says_why(world, monkeypatch):
    # why: a ledger that can't be written now must never leave the ask hidden with the swaps still held
    ny, _got, _written, calls = _crossed(world, monkeypatch, [{"id": 9, "word": "我们", "only_new": False}])
    said = []
    monkeypatch.setattr(ny.win, "say", said.append)

    def boom(lang, ids):
        raise OSError("disk")
    ny.drop_swaps = boom
    entry = entry_of(ny, service.SWAP_ASK)
    button(ny, entry.key, "swap_ask_drop").click()
    assert wait_until(lambda: said and entry.key in {e.key for e in ny.shown_entries()}, 5)
