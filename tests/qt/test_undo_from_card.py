"""UNDO-FROM-CARD: a swap's *Undo* pressed on its *Needs you* card holds the news back until it has answered.

- while it is at work, a message that ends never brings *「word」 has a better sentence · Undo* for the very swap being
  undone, nor another card's; refused or stopped by an error, its card is there again and no message takes it away;
- the news that waited comes once it has answered.

What a wrong answer would cost a learner: an *Undo* that does nothing, beside the line that says it is undone; or a
refused Undo whose card is gone after a few seconds, the swap then theirs for good. The real window and its real toast,
Connect's record as `needs.read_connect` returns it; Anki's undo is a stand-in.
"""
import threading

import pytest

pytest.importorskip("PyQt6")

from app import theme
from app.connect import swap
from app.qt import strings
from app.qt.needs import NeedsYou
from app.services import needs as service
from tests.qt.conftest import wait_until
from tests.qt.test_drag import open_window  # noqa: F401
from tests.qt.test_needs_swaps_card import FIRST_ID, WORDS, _connect, world  # noqa: F401  (fixtures)
from tests.qt.test_needs_you import _stones_sheet, button, closed, settle  # noqa: F401  (fixtures)
from tests.qt.test_undo_again import Anki, EDITOR, _more, _title, _up

LANGS = pytest.mark.parametrize("language", ["ja", "zh"])
A, B = FIRST_ID, FIRST_ID + 1
NAMES = {0: "undo_swap_same", 1: "undo_swap", 2: "undo_swap", 3: "undo_swap_deleted"}     # by swap (`KINDS`)


@pytest.fixture(autouse=True)
def _seen(monkeypatch):
    monkeypatch.setattr(NeedsYou, "_seen_window", lambda self: True)
    monkeypatch.setattr(theme, "MOTION", {**theme.MOTION, "toast-shown-anki": 700})


def _cards(world, monkeypatch, language, keep, **anki):
    """The Needs page with the swaps `keep` still cards (a swap's message stands, as *Older cards suspended* does), an
    *Undo* of theirs waiting at Anki -> (win, ny, anki, their card)."""
    connect = _connect(language, 0)
    undo = Anki(connect, **anki)
    monkeypatch.setattr(swap, "act_undo", undo)
    win, ny = world(language, connect)
    win.show_tab("needs")
    monkeypatch.setattr(type(win), "isActiveWindow", lambda self: False)     # (beside another: its cards aren't read yet)
    connect["swaps"]["made"] = [m for m in _connect(language, 5)["swaps"]["made"] if m["id"] - FIRST_ID in keep]
    ny._undo_up = "3"
    win.toasts.show("3", long=True)
    ny.refresh()
    settle(ny)
    card = next(e for e in ny.entries if e.kind == service.SWAPPED)
    assert _up(win) == "3" and wait_until(lambda: ny.cards.card(card.key) is not None, 5)
    undo.hold = threading.Event()
    return win, ny, undo, card


def _message_ends(win, ny):
    """The message's time runs out while the Undo is at work, and the page is read again."""
    assert wait_until(lambda: not win.toasts.alive, 5)
    ny.refresh()
    settle(ny)


@LANGS
@pytest.mark.parametrize("k", [0, 1, 3])
def test_a_swap_is_never_announced_while_its_cards_undo_is_at_work(world, monkeypatch, language, k):
    # before: *「狐狸」 has a better sentence · Undo* beside *Undone*, and that Undo said *undone already*
    win, ny, anki, card = _cards(world, monkeypatch, language, [k])
    button(ny, card.key, NAMES[k]).click()
    _message_ends(win, ny)
    assert _up(win) is None
    anki.hold.set()
    undone = {0: strings.NEEDS_SWAP_SAME_UNDONE, 1: strings.NEEDS_SWAP_UNDONE, 3: strings.NEEDS_SWAP_DELETED_UNDONE}[k]
    assert wait_until(lambda: win.bar_line.full() == undone, 5), win.bar_line.full()
    settle(ny)
    assert _up(win) is None and anki.ids() == [FIRST_ID + k]
    assert not [e for e in ny.shown_entries() if e.kind == service.SWAPPED]


@LANGS
@pytest.mark.parametrize("name", ["undo_swap_row", "undo_swap_all"])
def test_nor_are_several_while_one_of_them_or_all_are_undone(world, monkeypatch, language, name):
    win, ny, anki, card = _cards(world, monkeypatch, language, [0, 1])
    line = next(ln for ln in card.lines if ln.label == WORDS[language][0]) if name == "undo_swap_row" else None
    button(ny, card.key, name, line=line).click()
    _message_ends(win, ny)
    assert _up(win) is None
    anki.hold.set()
    want = [A] if line is not None else [A, B]
    assert wait_until(lambda: sorted(anki.ids()) == want and not ny._undoing, 5)
    settle(ny)
    assert _up(win) is None
    left = [e.data.get("id") for e in ny.shown_entries() if e.kind == service.SWAPPED]
    assert left == ([B] if line is not None else []), "the one left keeps its card: its page is open"


@LANGS
@pytest.mark.parametrize("stop", ["editor", "error"])
def test_a_refused_one_has_its_card_again_and_works_when_pressed_again(world, monkeypatch, language, stop):
    win, ny, anki, card = _cards(world, monkeypatch, language, [0], open_={A} if stop == "editor" else ())

    def full(*_a):
        anki.hold.wait(10)
        raise OSError(28, "No space left on device")
    if stop == "error":
        monkeypatch.setattr(swap, "act_undo", full)
    button(ny, card.key, "undo_swap_same").click()
    _message_ends(win, ny)
    anki.hold.set()
    said = strings.NEEDS_SWAP_NOT_UNDONE.format(why=EDITOR) if stop == "editor" else "No space left on device"
    assert wait_until(lambda: said in win.bar_line.full(), 5), win.bar_line.full()
    settle(ny)
    ny.refresh()
    settle(ny)
    assert _up(win) is None, "no message takes the card's place"
    assert not ny._undoing, "no Undo is at work any more: the next news may come"
    assert [e.key for e in ny.shown_entries() if e.kind == service.SWAPPED] == [card.key]
    monkeypatch.setattr(swap, "act_undo", anki)
    anki.open_.clear()
    anki.calls.clear()
    button(ny, card.key, "undo_swap_same").click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAP_SAME_UNDONE, 5), win.bar_line.full()
    assert anki.ids() == [A]


@LANGS
def test_another_swaps_news_waits_and_comes_once_it_has_answered(world, monkeypatch, language):
    win, ny, anki, card = _cards(world, monkeypatch, language, [0])
    button(ny, card.key, "undo_swap_same").click()
    _message_ends(win, ny)
    _more(ny, anki.connect, language, 2)
    assert _up(win) is None
    anki.hold.set()
    assert wait_until(lambda: _up(win) == _title(language, 1), 5), _up(win)
    assert anki.ids() == [A] and not ny._undoing
