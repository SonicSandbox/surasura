"""RR-G2HMMV (2), the window: many swaps on ONE *Needs you* card — the real window's Needs page, its presses.

- a row's *Undo* puts back its own swap only (`swap.act_undo` with that row's id), says which, and the card keeps the
  rest; the next gather draws the card with what is left;
- *Undo all* undoes each swap once and says how many; one that couldn't keeps the card and says *Undone n of N* (pressed
  again, it asks again);
- *Keep all* answers every row's own key and the card goes at the press — no swap comes back as a card of its own;
- the whole flow the way a learner walks it: five swaps, one row's Undo, then Undo all.

What a wrong answer would cost a learner: a row whose Undo takes back another word's sentence; an Undo all that skips
one (or undoes one twice: a second Anki write on a card already back); a kept swap asking again next start.
Connect's record as `needs.read_connect` returns it, newest first; real ja / zh words. Anki's undo is a stand-in.
"""
import os
import threading

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication

from app import path_utils, settings_manager
from app.connect import swap
from app.qt import press as qpress
from app.qt import strings
from app.qt.needs import NeedsYou
from app.services import needs as service
from tests.fixtures import window_seed
from tests.qt.conftest import wait_until
from tests.qt.test_drag import open_window
from tests.qt.test_needs_you import NeedsWriter, _stones_sheet, button, closed, settle  # noqa: F401  (fixtures)

WORDS = {"ja": ("冒険", "約束", "魔法", "旅立ち", "勇者"), "zh": ("冒险", "约定", "魔法", "出发", "勇气")}
KINDS = ((swap.IN_PLACE, swap.BY_SWAP), (swap.NEW_CARD, swap.BY_JOURNEY), (swap.NEW_CARD, swap.BY_ADD_NOW),
         (swap.NEW_CARD, swap.BY_BAD_CARD), (swap.IN_PLACE, swap.BY_JOURNEY))
FIRST_ID = 67


def _connect(language, n):
    """Connect's record with `n` swaps made (ids 67…), newest first, none answered."""
    made = [{"id": FIRST_ID + k, "word": WORDS[language][k], "at": f"2026-12-16T11:0{k}:00Z", "kind": KINDS[k][0],
             "kind_why": None, "by": KINDS[k][1]} for k in range(n)]
    return {"jobs": [], "gaps": [], "needs": [], "swaps": {"made": list(reversed(made)), "waits": [], "asks": []}}


_SEEN_WINDOW = NeedsYou._seen_window      # (the real rule, before `_swap_cards` stands in for it)


@pytest.fixture(autouse=True)
def _swap_cards(monkeypatch):
    # FRICTION-SETTINGS UXC 1: a swap seen is a toast, its card gone; these tests press the card's own buttons, which a
    # swap keeps while no window shows its toast (hidden, minimised) — so the window here is one no toast is seen in
    monkeypatch.setattr(NeedsYou, "_seen_window", lambda self: False)


@pytest.fixture
def world(qapp):
    """`test_needs_you`'s window, on `language`'s library (the window's language is its library's)."""
    made = []

    def make(language, connect):
        data = path_utils.get_data_path(language)
        os.makedirs(data, exist_ok=True)
        seed = window_seed.build(language=language)
        settings_manager.save_keys({"target_language": language})
        win, services = open_window(qapp, seed, NeedsWriter(seed.library))
        made.append((win, services))
        ny = win.needs_you
        ny.data_dir = data
        ny.read_settings = lambda: {"connect_enabled": True, "connect_video_folders": {}}
        ny.read_connect = lambda _lang: connect
        ny.read_asks = lambda: []
        settle(ny)
        assert ny.language == language
        return win, ny
    yield make
    for win, services in made:
        win.close()
        services.shutdown(0.5)


def _open(world, language, n):
    """The Needs page with `n` swaps -> (win, ny, connect, the card)."""
    connect = _connect(language, n)
    win, ny = world(language, connect)
    win.show_tab("needs")
    card = next(e for e in ny.entries if e.kind == service.SWAPPED)
    assert wait_until(lambda: ny.cards.card(card.key) is not None and ny.cards.card(card.key).isVisible(), 5)
    return win, ny, connect, card


class Undo:
    """`swap.act_undo` as Connect's would: the swap leaves Connect's record (`connect`), or — an id in `refuse` — it
    answers why not. Records each call's (language, id) and whether it ran off the window's thread."""

    def __init__(self, connect, refuse=None):
        self.connect, self.refuse, self.calls, self.lock = connect, dict(refuse or {}), [], threading.Lock()

    def __call__(self, _settings, language, swap_id):
        with self.lock:
            self.calls.append((language, swap_id, threading.current_thread() is not threading.main_thread()))
            if swap_id in self.refuse:
                return {"why": self.refuse[swap_id]}
            made = self.connect["swaps"]["made"]
            made[:] = [m for m in made if m["id"] != swap_id]
            return {}


def _row(card, word):
    return next(ln for ln in card.lines if ln.label == word)


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("k", [0, 3])
def test_a_rows_undo_puts_back_its_own_swap_only_and_the_card_keeps_the_rest(world, monkeypatch, language, k):
    win, ny, connect, card = _open(world, language, 5)
    undo = Undo(connect)
    monkeypatch.setattr(swap, "act_undo", undo)
    word = WORDS[language][k]
    b = button(ny, card.key, "undo_swap_row", line=_row(card, word))
    assert b is not None and b.isVisible()
    b.click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAP_ROW_UNDONE.format(word=word), 5)
    assert [(lang, i) for lang, i, _off in undo.calls] == [(language, FIRST_ID + k)], "its own swap, once"
    assert all(off for _l, _i, off in undo.calls), "Anki's undo on a worker, never the window's thread"
    assert wait_until(lambda: not ny._running and any(
        e.kind == service.SWAPPED and len(e.lines) == 4 for e in ny.entries), 10), "the next gather: four rows"
    left, = [e for e in ny.entries if e.kind == service.SWAPPED]
    assert word not in {ln.label for ln in left.lines}
    assert left.title == service.STRINGS["swapped_many_title"].format(n=4)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_undo_all_undoes_each_swap_once_says_the_count_and_the_card_goes(world, monkeypatch, language):
    win, ny, connect, card = _open(world, language, 5)
    undo = Undo(connect)
    monkeypatch.setattr(swap, "act_undo", undo)
    widget = ny.cards.card(card.key)
    button(ny, card.key, "undo_swap_all").click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAPS_UNDONE.format(n=5), 5)
    assert sorted(i for _l, i, _off in undo.calls) == [FIRST_ID + k for k in range(5)], "each one once"
    assert {lang for lang, _i, _off in undo.calls} == {language}
    assert wait_until(lambda: card.key not in ny.cards.cards and closed(widget), 5)
    assert wait_until(lambda: not ny._running, 10)
    for _ in range(5):
        QApplication.processEvents()
    assert not [e for e in ny.entries if e.kind == service.SWAPPED], "nothing left to undo: no card"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_undo_all_with_one_that_couldnt_keeps_the_card_and_says_n_of_n(world, monkeypatch, language):
    win, ny, connect, card = _open(world, language, 5)
    why = "you've studied the new card since"
    undo = Undo(connect, refuse={FIRST_ID + 1: why})
    monkeypatch.setattr(swap, "act_undo", undo)
    button(ny, card.key, "undo_swap_all").click()
    said = strings.NEEDS_SWAPS_PART_UNDONE.format(n=4, total=5, why=why)
    assert wait_until(lambda: win.bar_line.full() == said, 5)
    assert len(undo.calls) == 5
    assert wait_until(lambda: not ny._running and any(
        e.kind == service.SWAPPED and e.data.get("id") == FIRST_ID + 1 for e in ny.entries), 10), \
        "the one left is its own card again"
    single = next(e for e in ny.entries if e.kind == service.SWAPPED)
    assert single.key in ny.cards.cards and ny.cards.card(single.key).isVisible()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_undo_all_that_undid_none_keeps_the_card_and_asks_again_when_pressed_again(world, monkeypatch, language):
    win, ny, connect, card = _open(world, language, 2)
    undo = Undo(connect, refuse={FIRST_ID: "Anki isn't open", FIRST_ID + 1: "Anki isn't open"})
    monkeypatch.setattr(swap, "act_undo", undo)
    b = button(ny, card.key, "undo_swap_all")
    b.click()
    said = strings.NEEDS_SWAPS_PART_UNDONE.format(n=0, total=2, why="Anki isn't open")
    assert wait_until(lambda: win.bar_line.full() == said, 5)
    for _ in range(5):
        QApplication.processEvents()
    assert card.key in ny.cards.cards and ny.cards.card(card.key).isVisible()
    b = button(ny, card.key, "undo_swap_all")
    assert qpress.arc(b) is None, "its arc off"
    b.click()
    assert wait_until(lambda: len(undo.calls) == 4, 5), "pressed again, it asks again"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_keep_all_answers_every_row_and_the_card_goes_at_the_press(world, language):
    win, ny, connect, card = _open(world, language, 5)
    rows = list(card.data["rows"])
    widget = ny.cards.card(card.key)
    button(ny, card.key, "leave_swap_all").click()
    assert card.key not in ny.cards.cards and closed(widget), "gone in the press's own frame"
    assert win.bar_line.full() == strings.NEEDS_SWAPS_LEFT
    assert wait_until(lambda: set(rows) <= service.read_answered(language), 5), "each row's own key kept"
    assert wait_until(lambda: not ny._running, 10)
    settle(ny)
    assert not [e for e in ny.entries if e.kind == service.SWAPPED], "no swap comes back as a card of its own"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_whole_flow_five_swaps_one_rows_undo_then_undo_all(world, monkeypatch, language):
    # the learner's walk: the Needs page with five swaps on one card, one word put back by its row, the rest by Undo all
    win, ny, connect, card = _open(world, language, 5)
    assert card.title == service.STRINGS["swapped_many_title"].format(n=5) and len(card.lines) == 5
    undo = Undo(connect)
    monkeypatch.setattr(swap, "act_undo", undo)
    word = WORDS[language][2]
    button(ny, card.key, "undo_swap_row", line=_row(card, word)).click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAP_ROW_UNDONE.format(word=word), 5)
    assert wait_until(lambda: not ny._running and any(
        e.kind == service.SWAPPED and len(e.lines) == 4 for e in ny.entries), 10)
    four = next(e for e in ny.entries if e.kind == service.SWAPPED)
    assert wait_until(lambda: ny.cards.card(four.key) is not None and ny.cards.card(four.key).isVisible(), 5)
    button(ny, four.key, "undo_swap_all").click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAPS_UNDONE.format(n=4), 5)
    assert sorted(i for _l, i, _off in undo.calls) == [FIRST_ID + k for k in range(5)], "each swap undone once"
    assert wait_until(lambda: four.key not in ny.cards.cards, 5)
    assert wait_until(lambda: not ny._running, 10)
    settle(ny)
    assert not [e for e in ny.entries if e.kind == service.SWAPPED]


class HeldUndo(Undo):
    """`Undo`, each call held until `go` (Anki busy)."""

    def __init__(self, connect, refuse=None):
        super().__init__(connect, refuse)
        self.go = threading.Event()

    def __call__(self, settings, language, swap_id):
        assert self.go.wait(10)
        return super().__call__(settings, language, swap_id)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_one_answer_at_a_time_a_rows_undo_running_holds_undo_all_and_keep_all(world, monkeypatch, language):
    # review (G2HMMV): a row's Undo and Undo all each undid the same swap (a second Anki write on a card already back),
    # and Keep all kept a swap its row was taking back — the card's presses are one answer at a time (A-5)
    win, ny, connect, card = _open(world, language, 3)
    undo = HeldUndo(connect)
    monkeypatch.setattr(swap, "act_undo", undo)
    write = []
    monkeypatch.setattr(service, "answer", lambda *a: write.append(a))
    word = WORDS[language][1]
    row = button(ny, card.key, "undo_swap_row", line=_row(card, word))
    row.click()
    assert qpress.arc(row) is not None and qpress.arc(row).isVisible(), "the row's own arc"
    button(ny, card.key, "undo_swap_all").click()
    button(ny, card.key, "leave_swap_all").click()
    assert card.key in ny.cards.cards and ny.cards.card(card.key).isVisible()
    undo.go.set()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAP_ROW_UNDONE.format(word=word), 5)
    assert [i for _l, i, _off in undo.calls] == [FIRST_ID + 1], "only the row's undo ran"
    assert not write, "nothing kept while the row's undo ran"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_error_midway_through_undo_all_says_what_went_and_the_card_shows_the_rest(world, monkeypatch, language):
    # review (G2HMMV): a ledger error on the second swap lost the first's undo from the bar and left its row on the card
    win, ny, connect, card = _open(world, language, 3)
    real = Undo(connect)
    calls = []

    def undo(settings, lang, swap_id):
        calls.append(swap_id)
        if len(calls) == 2:
            raise OSError(28, "No space left on device")
        return real(settings, lang, swap_id)
    monkeypatch.setattr(swap, "act_undo", undo)
    button(ny, card.key, "undo_swap_all").click()
    assert wait_until(lambda: win.bar_line.full().startswith(
        strings.NEEDS_SWAPS_PART_UNDONE.format(n=1, total=3, why="")), 5), win.bar_line.full()
    assert "No space left on device" in win.bar_line.full()
    assert len(calls) == 2, "the rest wait: they would say the same"
    assert wait_until(lambda: not ny._running and any(
        e.kind == service.SWAPPED and len(e.lines) == 2 for e in ny.entries), 10), "the card shows the two left"
    two = next(e for e in ny.entries if e.kind == service.SWAPPED)
    assert wait_until(lambda: ny.cards.card(two.key) is not None and ny.cards.card(two.key).isVisible(), 5)
    assert qpress.arc(button(ny, two.key, "undo_swap_all")) is None, "pressed again, it asks again"


# --- FRICTION-SETTINGS UXC 1 (PROVISIONAL; LEAN TAKEN s4): a swap is news — a toast with its Undo, then no card ------ #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_swap_is_a_toast_with_its_undo_and_then_no_card(world, language, monkeypatch):
    # The learner asked for the swap and it worked: nothing to decide. The toast says it with an Undo (once, on the
    # longer time: its one home) and the card goes, answered, so it never comes back after a restart
    from app.qt import toast
    monkeypatch.setattr(NeedsYou, "_seen_window", lambda self: True)          # (a window the learner sees)
    told = []
    monkeypatch.setattr(toast.ToastHost, "show", lambda self, message, undo=None, **k: told.append((message, undo, k)))
    undo = Undo(_connect(language, 1))
    monkeypatch.setattr(swap, "act_undo", undo)
    win, ny = world(language, undo.connect)
    word = WORDS[language][0]
    assert wait_until(lambda: told, 5)
    assert [m for m, _u, _k in told] == [f"「{word}」 has a better sentence, on the same card."]
    assert told[0][2].get("long") is True, "a swap's Undo gets the longer time"
    assert not any(e.kind == service.SWAPPED for e in ny.entries), "no card"
    key = f"{service.SWAPPED}:{FIRST_ID}:{undo.connect['swaps']['made'][0]['at']}"
    assert wait_until(lambda: key in service.read_answered(language), 5)
    ny.refresh()
    settle(ny)
    assert len(told) == 1, "once"
    said = []
    win.say = said.append
    told[0][1]()                                                   # the toast's Undo: that swap, off the thread
    assert wait_until(lambda: said, 5)
    assert undo.calls == [(language, FIRST_ID, True)] and said == [strings.NEEDS_SWAP_SAME_UNDONE]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_swap_no_window_showed_stays_its_counted_card_and_is_toasted_once_the_window_is_seen(world, language,
                                                                                               monkeypatch):
    # A toast said to a hidden or minimised window is an Undo lost: the swap stays its card (counted, as before) until
    # a gather sees the window; then the toast, and the card goes
    from app.qt import toast
    seen = [False]
    monkeypatch.setattr(NeedsYou, "_seen_window", lambda self: seen[0])
    told = []
    monkeypatch.setattr(toast.ToastHost, "show", lambda self, message, **k: told.append(message))
    _win, ny = world(language, _connect(language, 1))
    card = next(e for e in ny.entries if e.kind == service.SWAPPED)
    others = tuple(e for e in ny.shown_entries() if e.key != card.key)
    assert card.unseen and ny.counts()[1] > service.badge(others) and told == []
    seen[0] = True
    ny.refresh()
    assert wait_until(lambda: told, 5) and len(told) == 1
    assert not any(e.kind == service.SWAPPED for e in ny.entries)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_swap_card_seen_before_is_never_toasted_and_keeps_its_card(world, language, monkeypatch):
    # Looked at as a card (an older version's, or a window no toast showed in): its Undo's one home is that card, so
    # it stays (a Tidy seen before goes: Put back… keeps its Undo)
    from app.qt import toast
    monkeypatch.setattr(NeedsYou, "_seen_window", lambda self: True)
    told = []
    monkeypatch.setattr(toast.ToastHost, "show", lambda self, message, **k: told.append(message))
    connect = _connect(language, 1)
    service.mark_seen(language, [f"{service.SWAPPED}:{FIRST_ID}:{connect['swaps']['made'][0]['at']}"])
    _win, ny = world(language, connect)
    card = next(e for e in ny.entries if e.kind == service.SWAPPED)
    assert not card.unseen and told == []


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_swap_that_fell_back_with_its_reason_is_still_a_counted_card_and_no_toast(world, language, monkeypatch):
    from app.qt import toast
    told = []
    monkeypatch.setattr(toast.ToastHost, "show", lambda self, message, **k: told.append(message))
    connect = _connect(language, 1)
    connect["swaps"]["made"][0].update(kind=swap.NEW_CARD, by=swap.BY_SWAP, kind_why=swap.HAND_EDITED)
    _win, ny = world(language, connect)
    card = next(e for e in ny.entries if e.kind == service.SWAPPED)
    others = tuple(e for e in ny.shown_entries() if e.key != card.key)
    assert card.unseen and ny.counts()[1] > service.badge(others) and told == []


def test_a_toast_is_seen_only_in_a_shown_window_never_a_minimised_or_hidden_one(world):
    # (C5) the rule a news toast waits on: a minimised or hidden window would say an Undo to no one
    win, ny = world("ja", _connect("ja", 1))
    win.showNormal()
    settle(ny)
    assert _SEEN_WINDOW(ny) is True
    win.showMinimized()
    settle(ny)
    assert _SEEN_WINDOW(ny) is False
    win.showNormal()
    win.hide()
    settle(ny)
    assert _SEEN_WINDOW(ny) is False
