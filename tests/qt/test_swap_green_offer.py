"""SWAP-GREEN b (3.0.23, PROVISIONAL words): the cards already green when a flag alone came to mean Swap are asked
about once on *Needs you* — *Swap them* (on a worker: `review_loop.accept_offer`, then the automation's `sync_now`, so
the loop's one read swaps them with its toast and Undo) · *Leave them* (`decline_offer`). Driven as a learner does:
the card read from Connect's record, the press, the worker, the bar's line.

What a wrong answer would cost: a question the learner answers that changes nothing (the flags never read), or an
answer that runs on the window's thread and freezes it while the record is written.
"""
import threading
from types import SimpleNamespace

from app.qt import strings
from app.services import needs as service
from tests.qt.conftest import wait_until
from tests.qt.test_needs_you import button, entry_of, world  # noqa: F401  (`world`: the fixture)


def test_swap_them_asks_on_a_worker_then_a_sync_and_leave_them_declines(world, monkeypatch):
    main = threading.main_thread()
    got, synced = [], []
    connect = {"jobs": [], "gaps": [], "needs": [], "green_offer": {"cards": 12, "flag": 3, "id": "g1"}}
    _seed, win, _writer, ny = world(connect=connect)
    ny.accept_green = lambda lang: (got.append(("accept", lang, threading.current_thread() is not main)), 12)[1]
    ny.decline_green = lambda lang: got.append(("decline", lang, threading.current_thread() is not main))
    automation = getattr(win.services, "automation", None)
    if automation is not None:              # the window's own automation kept (its shutdown stops its threads)
        monkeypatch.setattr(automation, "sync_now", lambda then=None: synced.append(True))
    else:
        monkeypatch.setattr(win.services, "automation", SimpleNamespace(sync_now=lambda then=None: synced.append(True)),
                            raising=False)
    entry = entry_of(ny, service.GREEN_OFFER)
    assert entry.title == "12 cards already had a green flag: swap them too?"
    assert {b.property("action") for b in ny.cards.buttons(entry.key)} == {"swap_green", "leave_green"}
    assert button(ny, entry.key, "swap_green").text() == strings.NEEDS_ACTIONS["swap_green"][0]
    button(ny, entry.key, "swap_green").click()
    assert wait_until(lambda: got and synced, 5)
    assert got[0] == ("accept", "ja", True) and synced == [True]
    from app.services import press as press_service           # a card's answers are one press (round 8, A-5)
    monkeypatch.setattr(press_service, "LINGER_S", 0.0)
    # NEEDS-OK-LAG: the answered card leaves at once; this stand-in record still asks, so its next gather brings it back
    assert wait_until(lambda: button(ny, entry.key, "leave_green") is not None, 5)
    button(ny, entry.key, "leave_green").click()
    assert wait_until(lambda: len(got) == 2, 5)
    assert got[1] == ("decline", "ja", True)


def test_the_green_offer_card_names_the_learners_own_swap_flag_and_one_card():
    entry = service._green_entry({"cards": 1, "flag": 4, "id": "b1"}, set())
    assert entry.title == "A card already had a blue flag: swap it too?" and entry.kind == service.GREEN_OFFER
    assert entry.unseen and "blue" in entry.say and service.GREEN_OFFER in service.NO_LATER
