"""*Needs you*'s OK and Undo react at once (NEEDS-OK-LAG, 3.0.27; the memory rule *every press reacts at once*): a
press shows its result in the frame it happens in, and the work behind it — the seen file's write, Connect's record,
Anki's undo, the page's next gather — never holds the card on screen.

Before: every answer kept its card until its write had landed AND the page's whole gather had come back (Connect's
status and ledger, Anki's look — seconds on a busy computer, the indexer and a Connect run beside it), so *OK* on
*A new card for 「やたら」…* sat there with its arc turning. Now:
  * an answer that only clears its card (OK, Leave them, Not now, Dismiss…) takes it off the page at the press; the
    write goes on behind it, and a write that fails puts the card back and says why;
  * an Undo turns its arc at the press, says *Undoing…* while it waits (the bar, after the toast's 300 ms), and the
    card goes the moment the undo answers — never after the next gather; one that couldn't undo keeps its card.

Every backend here is held (an Event) the way a busy computer holds it: the write, Anki's call, the gather.

What a wrong answer would cost a learner: a button that seems dead for seconds (pressed again, or the window thought
frozen), or a card that vanished while its answer was never kept (it would ask again next start, unexplained).
"""
import threading

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication

from app.qt import press as qpress
from app.qt import strings
from app.qt.needs import NeedsYou
from app.services import needs as service
from tests.qt.conftest import wait_until
from tests.qt.test_needs_you import _stones_sheet, button, closed, world  # noqa: F401  (fixtures)

WORD, SAME_WORD, WAIT_WORDS = "やたら", "相変わらず", ("手間", "一向に")


MADE = {41: {"id": 41, "word": WORD, "at": "2026-12-07T09:10:00Z"},
        42: {"id": 42, "word": SAME_WORD, "at": "2026-12-07T09:11:00Z", "kind": "in place"}}
MADE_OF = {WORD: (41,), SAME_WORD: (42,), None: (41,)}


def _swaps(made=(41,)):
    """Connect's record as #8780YB's picture showed it: a swap that made a new card or an in-place one (`made`: one
    alone has its own card — two or more are one card since G2HMMV, `test_needs_swaps_one_card`), and two swapped
    words with no other line yet."""
    return {"made": [dict(MADE[i]) for i in made],
            "waits": [{"id": 43, "word": WAIT_WORDS[0], "why": "one line"},
                      {"id": 44, "word": WAIT_WORDS[1], "why": "one line"}]}


def _connect(made=(41,)):
    return {"jobs": [], "gaps": [], "swaps": _swaps(made),
            "needs": [{"id": 12, "kind": "not-timed", "say": "海辺の図書室 Ep 3 isn't timed to its video", "item": 3,
                       "seen_at": None, "at": "2026-12-07T09:00:00Z"}]}


_HOLDS = []                     # every Event a test holds a backend with: let go at its end (no pool thread left blocked)


@pytest.fixture(autouse=True)
def _swap_cards(monkeypatch):
    # FRICTION-SETTINGS UXC 1: a swap seen is a toast, its card gone; these tests press the card's own buttons, which a
    # swap keeps while no window shows its toast (hidden, minimised) — so the window here is one no toast is seen in
    monkeypatch.setattr(NeedsYou, "_seen_window", lambda self: False)


@pytest.fixture(autouse=True)
def _let_go_of_holds():
    yield
    while _HOLDS:
        _HOLDS.pop().set()


class Held:
    """A backend call held until `go` (a busy computer's write, a Connect run's lock, Anki busy) -> its `real` answer,
    or `fails` raised. Records each call's args and whether it ran off the window's thread."""

    def __init__(self, real=None, value=None, fails=None):
        self.go, self.calls, self.real, self.value, self.fails = threading.Event(), [], real, value, fails
        _HOLDS.append(self.go)

    def __call__(self, *args):
        self.calls.append((args, threading.current_thread() is not threading.main_thread()))
        assert self.go.wait(10)
        if self.fails is not None:
            raise self.fails
        return self.real(*args) if self.real is not None else self.value


def _hold_gathers(ny, connect):
    """Every gather from now on waits at Connect's read until the returned Event is set (the gather the old code
    waited for before a card could go)."""
    gate = threading.Event()
    _HOLDS.append(gate)

    def read(_lang):
        assert gate.wait(10)
        return connect
    ny.read_connect = read
    return gate


def _swap_key(ny, kind, word=None):
    return next(e.key for e in ny.entries if e.kind == kind and (word is None or word in e.title))


def _card_gone(ny, key, widget):
    return key not in ny.cards.cards and closed(widget)


# --- OK: off the page in the press's frame ------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind,word,action,left", [
    (service.SWAPPED, WORD, "leave_swap", strings.NEEDS_SWAP_LEFT),
    (service.SWAPPED, SAME_WORD, "leave_swap_same", strings.NEEDS_SWAP_SAME_LEFT),
    (service.SWAP_WAITS, None, "leave_swap_wait", strings.NEEDS_SWAP_WAIT_LEFT),
])
def test_ok_takes_its_card_off_in_the_press_frame_while_the_write_and_the_gather_are_held(world, monkeypatch, kind,
                                                                                         word, action, left):
    # #8780YB: *OK* on a swap's card — the seen file's write held (a busy disk, a virus scan) and the gather held (a
    # Connect run): the card is gone, its line in the bar, before click() even returns; the answer is still kept
    connect = _connect(MADE_OF[word])
    seed, win, writer, ny = world(connect=connect)
    win.show_tab("needs")
    key = _swap_key(ny, kind, word)
    card = ny.cards.card(key)
    b = button(ny, key, action)
    assert card is not None and b is not None and wait_until(lambda: b.isVisible(), 5)
    keys = service.answer_keys(next(e for e in ny.entries if e.key == key))
    write = Held(real=service.answer)
    monkeypatch.setattr(service, "answer", write)
    gate = _hold_gathers(ny, connect)
    b.click()
    assert _card_gone(ny, key, card), "the card goes in the press's own frame, never after the write or a gather"
    assert win.bar_line.full() == left
    assert key not in {e.key for e in ny.shown_entries()}       # the tab's count follows at once (`counts`)
    write.go.set()
    assert wait_until(lambda: set(keys) <= service.read_answered("ja"), 5)
    assert write.calls and all(off for _a, off in write.calls)  # the write on a worker, never the window's thread
    n = ny.gathers
    gate.set()
    assert wait_until(lambda: ny.gathers > n and not ny._running, 10)
    for _ in range(5):
        QApplication.processEvents()
    assert key not in ny.cards.cards and all(e.key != key for e in ny.entries)   # the gather agrees: kept, not back


def test_dismiss_takes_its_card_off_at_the_press_while_connects_record_is_locked(world):
    # *Dismiss* writes Connect's ledger, which a Connect run may hold for seconds: the card goes at the press anyway
    dismiss = Held(value=True)
    connect = _connect()
    seed, win, writer, ny = world(connect=connect, connect_calls={"dismiss": dismiss})
    win.show_tab("needs")
    key = next(e.key for e in ny.entries if (e.data or {}).get("need_id") == 12)
    card = ny.cards.card(key)
    b = button(ny, key, "dismiss")
    assert card is not None and b is not None and wait_until(lambda: card.isVisible(), 5)
    _hold_gathers(ny, connect)
    b.click()
    assert _card_gone(ny, key, card)
    assert win.bar_line.full() == strings.NEEDS_DISMISSED
    dismiss.go.set()
    assert wait_until(lambda: dismiss.calls, 5)
    assert dismiss.calls[0] == ((12,), True)


def test_an_ok_whose_write_fails_puts_its_card_back_and_says_why(world, monkeypatch):
    # the write behind the press failed (a full disk): the card comes back, the bar says why — never an answer that
    # vanished unkept
    connect = _connect()
    seed, win, writer, ny = world(connect=connect)
    win.show_tab("needs")
    key = _swap_key(ny, service.SWAPPED, WORD)
    write = Held(fails=OSError(28, "No space left on device"))
    monkeypatch.setattr(service, "answer", write)
    _hold_gathers(ny, connect)
    button(ny, key, "leave_swap").click()
    assert key not in ny.cards.cards
    write.go.set()
    assert wait_until(lambda: key in ny.cards.cards and ny.cards.card(key).isVisible(), 5)
    assert "No space left on device" in win.bar_line.full()
    assert button(ny, key, "leave_swap") is not None             # pressed again, it asks again


# --- Undo: the arc at the press, *Undoing…* while it waits, the card gone the moment it answers --------------------- #
@pytest.mark.parametrize("kind,word,action,undone", [
    (service.SWAPPED, WORD, "undo_swap", strings.NEEDS_SWAP_UNDONE),
    (service.SWAPPED, SAME_WORD, "undo_swap_same", strings.NEEDS_SWAP_SAME_UNDONE),
])
def test_undo_turns_at_the_press_says_undoing_and_its_card_goes_as_the_undo_answers_not_after_the_gather(
        world, monkeypatch, kind, word, action, undone):
    from app.connect import swap
    connect = _connect(MADE_OF[word])
    seed, win, writer, ny = world(connect=connect)
    win.show_tab("needs")
    key = _swap_key(ny, kind, word)
    card = ny.cards.card(key)
    b = button(ny, key, action)
    assert card is not None and b is not None and wait_until(lambda: b.isVisible(), 5)
    undo = Held(value={})
    monkeypatch.setattr(swap, "act_undo", undo)
    gate = _hold_gathers(ny, connect)
    b.click()
    arc = qpress.arc(b)
    assert arc is not None and arc.isVisible()                  # the press's frame: its arc, painted before the work
    assert wait_until(lambda: win.bar_line.full() == strings.UNDOING, 5), "Anki busy: the bar says it is undoing"
    assert key in ny.cards.cards                                # ... the card stays until the undo answers
    undo.go.set()
    assert wait_until(lambda: _card_gone(ny, key, card), 5), "gone as the undo answers, the gather still held"
    assert win.bar_line.full() == undone
    assert undo.calls and undo.calls[0][0][1:] == ("ja", next(e for e in ny.entries if e.key == key).data["id"])
    gate.set()


def test_an_undo_that_couldnt_keeps_its_card_and_says_why(world, monkeypatch):
    from app.connect import swap
    connect = _connect()
    seed, win, writer, ny = world(connect=connect)
    win.show_tab("needs")
    key = _swap_key(ny, service.SWAPPED, WORD)
    why = "you've studied the new card since"
    undo = Held(value={"why": why})
    monkeypatch.setattr(swap, "act_undo", undo)
    _hold_gathers(ny, connect)
    button(ny, key, "undo_swap").click()
    undo.go.set()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAP_NOT_UNDONE.format(why=why), 5)
    for _ in range(5):
        QApplication.processEvents()
    assert key in ny.cards.cards and ny.cards.card(key).isVisible()
    assert qpress.arc(button(ny, key, "undo_swap")) is None     # its arc off: pressed again, it asks again


def test_ok_pressed_while_its_cards_undo_runs_does_nothing_one_answer_at_a_time(world, monkeypatch):
    # A-5: one card, one answer at a time — *OK* pressed while *Undo* still waits on Anki neither hides the card nor
    # keeps an answer the undo is taking back; the undo's own end decides
    from app.connect import swap
    connect = _connect()
    seed, win, writer, ny = world(connect=connect)
    win.show_tab("needs")
    key = _swap_key(ny, service.SWAPPED, WORD)
    undo = Held(value={})
    monkeypatch.setattr(swap, "act_undo", undo)
    write = Held(real=service.answer)
    monkeypatch.setattr(service, "answer", write)
    _hold_gathers(ny, connect)
    button(ny, key, "undo_swap").click()
    assert wait_until(lambda: undo.calls, 5)
    button(ny, key, "leave_swap").click()
    assert key in ny.cards.cards and ny.cards.card(key).isVisible()
    assert win.bar_line.full() != strings.NEEDS_SWAP_LEFT
    undo.go.set()
    assert wait_until(lambda: key not in ny.cards.cards, 5)
    assert win.bar_line.full() == strings.NEEDS_SWAP_UNDONE
    assert not write.calls                                      # no answer kept for a card being undone
