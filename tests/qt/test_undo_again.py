"""UNDO-AGAIN: a swap's *Undo* lives in its toast alone, so the toast keeps it for as long as it is of use.

- an Undo Anki didn't take (the card open in its editor, a review on, Anki closed) is offered again, with why: pressed
  again it asks for that swap; one that can't ever work (*This card changed since the swap*) is a plain line;
- of several swaps, only those still to undo are asked again, and the count is of them all;
- a second swap never takes the place of a toast that stands: the button under the hand stays the same card's.

What a wrong answer would cost a learner: a swap they can't take back any more, or another card's taken back instead.
The real window and its real toast, Connect's record as `needs.read_connect` returns it; Anki's undo is a stand-in.
"""
import threading

import pytest

pytest.importorskip("PyQt6")

from app import theme
from app.connect import sentence_audio, swap, tidy
from app.qt import strings
from app.qt.needs import NeedsYou
from app.services import needs as service
from tests.qt.conftest import wait_until
from tests.qt.test_drag import open_window  # noqa: F401
from tests.qt.test_needs_swaps_card import FIRST_ID, WORDS, Undo, _connect, world  # noqa: F401  (fixtures)
from tests.qt.test_needs_you import _stones_sheet, closed, settle  # noqa: F401  (fixtures)

LANGS = pytest.mark.parametrize("language", ["ja", "zh"])
EDITOR = sentence_audio.NOT_APPLIED
A, B, C = FIRST_ID, FIRST_ID + 1, FIRST_ID + 2


class Anki(Undo):
    """`swap.act_undo`: the ids in `open_` are refused as a card open in Anki's editor is; `hold`: an Undo waits for it."""

    def __init__(self, connect, open_=(), refuse=None):
        super().__init__(connect, refuse)
        self.open_, self.hold = set(open_), None

    def __call__(self, settings, language, swap_id):
        if self.hold is not None:
            self.hold.wait(10)
        if swap_id in self.open_:
            self.calls.append((language, swap_id, True))
            return {"why": EDITOR, "again": True}
        return super().__call__(settings, language, swap_id)

    def ids(self):
        return [i for _l, i, _off in self.calls]


@pytest.fixture(autouse=True)
def _seen(monkeypatch):
    monkeypatch.setattr(NeedsYou, "_seen_window", lambda self: True)


def _start(world, monkeypatch, language, n, **anki):
    connect = _connect(language, n)
    undo = Anki(connect, **anki)
    monkeypatch.setattr(swap, "act_undo", undo)
    win, ny = world(language, connect)
    assert wait_until(lambda: win.toasts.alive, 5)
    return win, ny, undo


def _up(win):
    return win.toasts.text if win.toasts.alive else None


def _undo_button(win):
    b = win.toasts.card.buttons[0]
    assert win.toasts.alive and not b.isHidden() and b.text() == strings.TOAST_UNDO
    return b


def _title(language, k):
    return service.STRINGS["swapped_same_title" if k == 0 else "swapped_title"].format(word=WORDS[language][k])


def _more(ny, connect, language, n):
    """Connect makes the next swaps, up to `n`; the page gathers."""
    have = {m["id"] for m in connect["swaps"]["made"]}
    made = [m for m in _connect(language, n)["swaps"]["made"] if m["id"] not in have and m["id"] > max(have)]
    connect["swaps"]["made"][:0] = made
    ny.refresh()
    settle(ny)


@LANGS
def test_an_undo_anki_did_not_take_is_offered_again_and_then_works(world, monkeypatch, language):
    # before: *Not undone: …* in the bar, and no Undo left anywhere, though the record would take it
    win, _ny, anki = _start(world, monkeypatch, language, 1, open_={A})
    _undo_button(win).click()
    assert not win.toasts.alive, "the press is answered at once"
    assert wait_until(lambda: _up(win) == strings.NEEDS_SWAP_NOT_UNDONE.format(why=EDITOR), 5), _up(win)
    _undo_button(win).click()                                   # the editor still open: once more
    assert wait_until(lambda: win.toasts.alive and anki.ids() == [A, A], 5)
    anki.open_.clear()
    _undo_button(win).click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAP_SAME_UNDONE, 5), win.bar_line.full()
    assert anki.ids() == [A, A, A] and not win.toasts.alive


@LANGS
def test_an_undo_that_can_never_work_is_a_plain_line(world, monkeypatch, language):
    win, _ny, anki = _start(world, monkeypatch, language, 1, refuse={A: swap.CHANGED})
    _undo_button(win).click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAP_NOT_UNDONE.format(why=swap.CHANGED), 5)
    assert anki.ids() == [A] and not win.toasts.alive


@LANGS
def test_an_undo_an_error_stopped_is_offered_again(world, monkeypatch, language):
    # a full disk, the queue's file held: `swap.undo` is written so that the next press finishes it
    win, _ny, anki = _start(world, monkeypatch, language, 1)

    def full(*_a):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(swap, "act_undo", full)
    _undo_button(win).click()
    assert wait_until(lambda: "No space left on device" in (_up(win) or ""), 5)
    monkeypatch.setattr(swap, "act_undo", anki)
    _undo_button(win).click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAP_SAME_UNDONE, 5) and anki.ids() == [A]


@LANGS
def test_of_several_swaps_only_those_still_open_are_asked_again(world, monkeypatch, language):
    win, _ny, anki = _start(world, monkeypatch, language, 3, open_={A}, refuse={B: swap.CHANGED})
    _undo_button(win).click()
    said = strings.NEEDS_SWAPS_PART_UNDONE.format(n=1, total=3, why=EDITOR)
    assert wait_until(lambda: _up(win) == said, 5), _up(win)     # why: the one the Undo beside it is for
    anki.open_.clear()
    anki.calls.clear()
    _undo_button(win).click()
    left = strings.NEEDS_SWAPS_PART_UNDONE.format(n=2, total=3, why=swap.CHANGED)
    assert wait_until(lambda: win.bar_line.full() == left, 5), win.bar_line.full()
    assert anki.ids() == [A] and not win.toasts.alive


@LANGS
def test_of_several_swaps_an_error_leaves_the_rest_to_ask_again(world, monkeypatch, language):
    win, _ny, anki = _start(world, monkeypatch, language, 3)
    asked = []

    def full(settings, lang, i):
        asked.append(i)
        if len(asked) == 2:
            raise OSError(28, "No space left on device")
        return anki(settings, lang, i)
    monkeypatch.setattr(swap, "act_undo", full)
    _undo_button(win).click()
    assert wait_until(lambda: (_up(win) or "").startswith(strings.NEEDS_SWAPS_PART_UNDONE.format(n=1, total=3, why="")), 5)
    assert len(asked) == 2 and "No space left on device" in _up(win)
    _undo_button(win).click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAPS_UNDONE.format(n=3), 5), win.bar_line.full()
    assert sorted(anki.ids()) == [A, B, C]


@LANGS
@pytest.mark.parametrize("again", [True, False])
def test_a_tidys_undo_is_offered_again_only_where_it_can_work(world, monkeypatch, language, again):
    from app.cli.contract import CliError
    connect = _connect(language, 0)
    win, ny = world(language, connect)
    entry = service.Entry(key="tidied:5", kind=service.TIDIED, title="Tidied 2 cards", lines=(), actions=("undo_tidy",),
                          unseen=True, say=None, data={"id": 5})
    asked = []

    def refuse(_settings, lang, tidy_id):
        asked.append((lang, tidy_id))
        if len(asked) == 1:
            raise CliError("anki-busy" if again else "bad-data", "You're reviewing in Anki.")
        return {"back": 2, "missing": []}
    monkeypatch.setattr(tidy, "act_undo", refuse)
    assert ny._toast_news(entry)
    _undo_button(win).click()
    said = strings.NEEDS_TIDY_NOT_BACK.format(why="You're reviewing in Anki.")
    if not again:
        assert wait_until(lambda: win.bar_line.full() == said, 5) and not win.toasts.alive
        return
    assert wait_until(lambda: _up(win) == said, 5)
    _undo_button(win).click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_TIDY_BACK.format(n=2), 5)
    assert asked == [(language, 5)] * 2


@LANGS
def test_a_second_swap_waits_while_the_firsts_toast_stands(world, monkeypatch, language):
    # before: the second's toast took the first's spot, and the press under the hand undid the other card
    win, ny, anki = _start(world, monkeypatch, language, 1)
    first = _up(win)
    assert first == _title(language, 0)
    assert wait_until(lambda: service.read_answered(language), 5)
    _more(ny, anki.connect, language, 2)
    assert _up(win) == first, "the button under the hand is still the first card's"
    _undo_button(win).click()
    assert wait_until(lambda: anki.ids() == [A], 5)
    assert wait_until(lambda: _up(win) == _title(language, 1), 5), _up(win)
    _undo_button(win).click()
    assert wait_until(lambda: anki.ids() == [A, B], 5)


@LANGS
def test_the_swaps_that_waited_come_by_themselves_as_one_toast(world, monkeypatch, language):
    monkeypatch.setattr(theme, "MOTION", {**theme.MOTION, "toast-shown-anki": 900})
    win, ny, anki = _start(world, monkeypatch, language, 1)
    assert wait_until(lambda: service.read_answered(language), 5)
    _more(ny, anki.connect, language, 2)
    _more(ny, anki.connect, language, 3)
    assert _up(win) == _title(language, 0)
    both = service.STRINGS["swapped_many_title"].format(n=2)
    assert wait_until(lambda: _up(win) == both, 5), _up(win)     # nothing pressed: the first's time ran out
    _undo_button(win).click()
    assert wait_until(lambda: sorted(anki.ids()) == [B, C], 5), anki.ids()


@LANGS
def test_a_swap_made_while_an_undo_is_at_work_never_covers_its_answer(world, monkeypatch, language):
    win, ny, anki = _start(world, monkeypatch, language, 1, open_={A})
    assert wait_until(lambda: service.read_answered(language), 5)
    anki.hold = threading.Event()
    _undo_button(win).click()
    _more(ny, anki.connect, language, 2)
    assert not win.toasts.alive
    anki.hold.set()
    refused = strings.NEEDS_SWAP_NOT_UNDONE.format(why=EDITOR)
    assert wait_until(lambda: _up(win) == refused, 5), _up(win)
    settle(ny)
    assert _up(win) == refused, "the first card's Undo, offered again, is not covered either"
    anki.open_.clear()
    _undo_button(win).click()
    assert wait_until(lambda: anki.ids() == [A, A], 5)
    assert wait_until(lambda: _up(win) == _title(language, 1), 5), _up(win)


@LANGS
def test_a_toast_of_your_own_press_ends_the_wait(world, monkeypatch, language):
    # a move's toast takes the place, as it always did: the swap that waited comes at the next look, never stuck
    win, ny, anki = _start(world, monkeypatch, language, 1)
    assert wait_until(lambda: service.read_answered(language), 5)
    win.toasts.show("Moved")
    _more(ny, anki.connect, language, 2)
    assert wait_until(lambda: _up(win) == _title(language, 1), 5), _up(win)


def _switch(win, ny, language):
    win.language = language                                      # (`ShellWindow._library_switched`, as its page hears it)
    ny._switched()


@LANGS
@pytest.mark.parametrize("n", [1, 3])
@pytest.mark.parametrize("when", ["refused", "before the press"])
def test_an_undo_is_of_its_own_library_whichever_language_the_window_shows_by_now(world, monkeypatch, language, n, when):
    # before (UNDO-OTHER-LANGUAGE): asked of the library shown, which has no such swap — *That swap can't be undone
    # now.*, the offer gone and the card swapped for good
    win, ny, anki = _start(world, monkeypatch, language, n, open_={A} if when == "refused" else ())
    other = "zh" if language == "ja" else "ja"
    if when == "refused":
        _undo_button(win).click()
        assert wait_until(lambda: EDITOR in (_up(win) or ""), 5), _up(win)
    _switch(win, ny, other)
    anki.open_.clear()
    _undo_button(win).click()
    done = strings.NEEDS_SWAP_SAME_UNDONE if n == 1 else strings.NEEDS_SWAPS_UNDONE.format(n=n)
    assert wait_until(lambda: win.bar_line.full() == done, 5), win.bar_line.full()
    assert {lang for lang, _i, _off in anki.calls} == {language} and not win.toasts.alive
    assert set(anki.ids()) == {A, B, C} if n == 3 else set(anki.ids()) == {A}
