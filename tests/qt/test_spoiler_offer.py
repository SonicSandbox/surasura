"""SPOILER-SAFE D2 (Q6, PROVISIONAL words): *Spoilers* switched on — the never-studied cards Connect made with a sentence
from something you haven't watched are asked about once on *Needs you*: *Swap them* (on a worker:
`spoiler_offer.accept`, one full Swap ask a card, Connect woken) · *Leave them* (`decline`). Driven as a learner does:
the card read from Connect's record, the press, the worker, the bar's line.
What a wrong answer would cost: a question that changes nothing, an answer that runs on the window's thread and freezes
it, or a count that promises a swap for cards that have no line from what you've watched.
"""
import threading

from app.qt import strings
from app.services import needs as service
from tests.qt.conftest import wait_until
from tests.qt.test_needs_you import button, entry_of, world  # noqa: F401  (`world`: the fixture)


def test_swap_them_asks_on_a_worker_and_leave_them_declines(world, monkeypatch):
    # why: the offer's two answers each react at the press (its arc) and run off the window's thread
    main = threading.main_thread()
    got = []
    connect = {"jobs": [], "gaps": [], "needs": [], "spoiler_offer": {"cards": 11, "none": 3, "id": "101,102"}}
    _seed, win, _writer, ny = world(connect=connect)
    ny.accept_spoilers = lambda lang: (got.append(("accept", lang, threading.current_thread() is not main)),
                                       (11, []))[1]
    ny.decline_spoilers = lambda lang: got.append(("decline", lang, threading.current_thread() is not main))
    said = []
    monkeypatch.setattr(ny, "_say", lambda text, *a, **k: said.append(text))
    entry = entry_of(ny, service.SPOILER_OFFER)
    assert entry.title == "14 cards waiting in Anki have a sentence from something you haven't watched"
    assert "Give 11 a sentence" in entry.say and "3 have none yet" in entry.say
    assert {b.property("action") for b in ny.cards.buttons(entry.key)} == {"swap_spoilers", "leave_spoilers"}
    assert button(ny, entry.key, "swap_spoilers").text() == strings.NEEDS_ACTIONS["swap_spoilers"][0]
    button(ny, entry.key, "swap_spoilers").click()
    assert wait_until(lambda: got and said, 5)                  # (the press done: its bar line said)
    assert got[0] == ("accept", "ja", True) and said[0] == strings.NEEDS_SPOILERS_SWAPPED.format(n=11)
    from app.services import press as press_service           # a card's answers are one press (round 8, A-5)
    monkeypatch.setattr(press_service, "LINGER_S", 0.0)
    # NEEDS-OK-LAG: the answered card leaves at once; this stand-in record still asks, so its next gather brings it back
    assert wait_until(lambda: button(ny, entry.key, "leave_spoilers") is not None, 5)
    button(ny, entry.key, "leave_spoilers").click()
    # *Leave them* only clears its card (as SWAP-GREEN's): off the page and its line said in the press's own frame
    assert said[-1] == strings.NEEDS_SPOILERS_LEFT and entry.key in ny._hidden_now
    assert wait_until(lambda: len(got) == 2, 5)
    assert got[1] == ("decline", "ja", True)


def test_the_spoiler_offer_card_says_one_card_and_never_a_later():
    # why: one card reads as one; every one swappable says no *none yet*; both answers end it (no *Not now*)
    entry = service._spoiler_entry({"cards": 1, "none": 0, "id": "7"}, frozenset())
    assert entry.title == "A card waiting in Anki has a sentence from something you haven't watched"
    assert "none yet" not in entry.say and entry.unseen and service.SPOILER_OFFER in service.NO_LATER


def test_swap_them_says_the_cards_studied_since_the_offer_were_left_as_they_are(world, monkeypatch):
    # why: CONNECT-SWEEP 1 — a card studied between the offer and the press is never swapped, and the press says so
    connect = {"jobs": [], "gaps": [], "needs": [], "spoiler_offer": {"cards": 3, "none": 0, "id": "101,102,103"}}
    _seed, _win, _writer, ny = world(connect=connect)
    ny.accept_spoilers = lambda lang: (2, ["文化祭"])
    said = []
    monkeypatch.setattr(ny, "_say", lambda text, *a, **k: said.append(text))
    entry = entry_of(ny, service.SPOILER_OFFER)
    button(ny, entry.key, "swap_spoilers").click()
    assert wait_until(lambda: said, 5)
    assert said[0] == strings.NEEDS_SPOILERS_SWAPPED.format(n=2) + strings.NEEDS_SPOILERS_STUDIED_ONE
