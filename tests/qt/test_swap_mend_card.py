"""SWAP-KEEP s4 (Sonic 2026-12-17; PROVISIONAL words): earlier swaps' pairs — a new card beside an old one still in
reviews — asked about ONCE on *Needs you*: *⏸ Suspend* (each older card suspended on a worker, then a toast whose
*Undo all* gives them back) or its ✕ (both kept, never asked again; its Undo asks again). Driven as a learner does: the
card read from Connect's record, the press, the worker, the toast, the bar's line. (Retires SWAP-ASK's ask card.)

What a wrong answer would cost: the suspend run on the window's thread, a press that never reaches Connect, an Undo
all that isn't offered, a refusal (Anki closed, a review open) that hides the card as if done, or a ✕ that can't be
taken back.
"""
import threading

from app.qt import needs as qneeds, strings, style
from app.services import needs as service
from tests.qt.conftest import wait_until
from tests.qt.test_needs_you import button, entry_of, world  # noqa: F401  (`world`: the fixture)

PAIRS = [{"id": 7, "word": "借りる"}, {"id": 8, "word": "排队"}]


def _world(world, monkeypatch, pairs, mended=None):
    connect = {"jobs": [], "gaps": [], "needs": [], "swaps": {"made": [], "waits": [], "pairs": list(pairs)}}
    _seed, win, _writer, ny = world(connect=connect)
    listed = ny.read_connect("ja")["swaps"]["pairs"]
    calls, main = [], threading.main_thread()

    def mend(settings, lang, ids):
        calls.append(("mend", lang, list(ids), threading.current_thread() is not main))
        if mended is None:
            listed[:] = []                                          # Connect's record: answered
            return {"words": len(ids), "cards": len(ids) + 1}
        return mended

    def back(settings, lang):
        calls.append(("back", lang, threading.current_thread() is not main))
        return {"back": 3}

    def answer(lang, given):
        calls.append(("answer", lang, given, threading.current_thread() is not main))
        listed[:] = [] if given else list(pairs)
        return True
    ny.mend, ny.mend_back, ny.mend_answer = mend, back, answer
    return ny, calls


def test_suspend_takes_every_listed_pair_on_a_worker_and_its_toast_undoes_them_all(world, monkeypatch):
    ny, calls = _world(world, monkeypatch, PAIRS)
    said = []
    monkeypatch.setattr(ny.win, "say", said.append)
    entry = entry_of(ny, service.SWAP_MEND)
    assert entry.title == "2 words have two cards: suspend the older ones?" and service.SWAP_MEND in qneeds.ABOUT_KINDS
    assert [b.property("action") for b in ny.cards.buttons(entry.key)] == ["swap_mend", "swap_mend_drop"]
    assert button(ny, entry.key, "swap_mend").text() == strings.NEEDS_ACTIONS["swap_mend"][0]
    button(ny, entry.key, "swap_mend").click()
    assert wait_until(lambda: calls and ny.win.toasts.card.isVisible(), 5)
    assert calls == [("mend", "ja", [7, 8], True)]
    assert ny.win.toasts.card.base == strings.NEEDS_SWAP_MEND_DONE.format(n=3)
    undo = ny.win.toasts.card.buttons[0]
    assert undo.text() == strings.NEEDS_SWAP_MEND_UNDO[0]                # *Undo all*
    undo.click()
    assert wait_until(lambda: len(calls) == 2 and said, 5)
    assert calls[1] == ("back", "ja", True) and said[-1] == strings.NEEDS_SWAP_MEND_BACK.format(n=3)


def test_one_pair_names_its_word_and_a_refusal_keeps_the_card_and_says_why(world, monkeypatch):
    # why: Anki closed or a review open answers {"why"} — nothing changed, so the card stays and says so
    why = "Close the review in Anki first."
    ny, calls = _world(world, monkeypatch, PAIRS[:1], mended={"why": why})
    said = []
    monkeypatch.setattr(ny.win, "say", said.append)
    entry = entry_of(ny, service.SWAP_MEND)
    assert entry.title == "「借りる」 has two cards: suspend the older one?" and entry.lines == ()
    button(ny, entry.key, "swap_mend").click()
    assert wait_until(lambda: said, 5)
    assert said[-1] == why and entry.key in {e.key for e in ny.shown_entries()}


def test_the_cross_keeps_both_cards_at_once_never_asks_again_and_undo_asks_again(world, monkeypatch):
    ny, calls = _world(world, monkeypatch, PAIRS)
    entry = entry_of(ny, service.SWAP_MEND)
    cross = button(ny, entry.key, "swap_mend_drop")
    assert isinstance(cross, style.GlyphButton)
    assert (cross.text(), cross.accessibleName()) == ("✕", "Dismiss")
    assert strings.NEEDS_ICONS["swap_mend_drop"][0] == strings.NEEDS_ICONS["dismiss"][0]
    cross.click()
    assert entry.key not in {e.key for e in ny.shown_entries()}         # gone at the press, before the worker ends
    assert wait_until(lambda: calls and ny.win.toasts.card.isVisible(), 5)
    assert calls == [("answer", "ja", "dismissed", True)] and ny.win.toasts.card.base == strings.NEEDS_SWAP_MEND_NO
    ny.win.toasts.card.buttons[0].click()                               # its Undo
    assert wait_until(lambda: len(calls) == 2 and entry.key in {e.key for e in ny.shown_entries()}, 5)
    assert calls[1] == ("answer", "ja", None, True)


def test_a_cross_that_fails_puts_the_card_back_and_says_why(world, monkeypatch):
    # why: a ledger that can't be written now must never leave the question hidden as if answered
    ny, _calls = _world(world, monkeypatch, PAIRS)
    said = []
    monkeypatch.setattr(ny.win, "say", said.append)

    def boom(lang, given):
        raise OSError("disk")
    ny.mend_answer = boom
    entry = entry_of(ny, service.SWAP_MEND)
    button(ny, entry.key, "swap_mend_drop").click()
    assert wait_until(lambda: said and entry.key in {e.key for e in ny.shown_entries()}, 5)
