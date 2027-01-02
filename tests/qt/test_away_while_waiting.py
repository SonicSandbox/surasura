"""Three rules of 2027-01-01 on one learner's cards: *Suspend* of earlier swaps' older cards (AWAY-SAYS) while another
word's swap waits for an i+1 sentence (SWAP-I1), its *Undo all* refused and offered again, and that swap made meanwhile
(UNDO-AGAIN: its news waits its turn).

Each holds cards out of reviews for its own reason. What a wrong answer would cost: *Undo all* putting a card back that
the learner's flag took out, or its button becoming another card's *Undo* under the hand, which deletes a new card.
The real ledger, sentence table, seen file, window and toast; Anki is the swap tests' stand-in. Real ja / zh lines.
"""
import os
import time

import pytest

pytest.importorskip("PyQt6")

from app import anki_connect
from app.connect import ledger as ledger_mod, sentences, swap, tidy
from app.qt import strings
from app.services import needs as service
from tests.connect.test_e_connect_score import World
from tests.connect.test_e_fast_reads import LINES
from tests.connect.test_kantan_sl_swap import MINING, Steps, _lists, _make_the_job, _old_card, _queued
from tests.connect.test_swap_waits_i1 import WORDS as WAITING, _generate, _plain  # noqa: F401  (fixture)
from tests.qt.conftest import wait_until
from tests.qt.test_away_says import N, _put_away, _undo_all, _up, away  # noqa: F401  (fixture)
from tests.qt.test_drag import open_window  # noqa: F401
from tests.qt.test_needs_swaps_card import world  # noqa: F401  (fixture)
from tests.qt.test_needs_you import _stones_sheet, closed, settle  # noqa: F401  (fixtures)

LANGS = pytest.mark.parametrize("language", ["ja", "zh"])
OLD, NEW = 700, 750                                   # the waiting word's flagged card and the one its swap makes


def _look(language, anki):
    """One of Connect's looks -> the waiting word's swap as it is then."""
    with ledger_mod.Ledger(ledger_mod.path()) as ledger:
        swap.look(Steps(), ledger, language, anki=anki, files=3)
        return swap._rows(ledger, "language = ? AND old_note = ?", (language, OLD))[0]


def _read(ny):
    ny.refresh()
    settle(ny)


@LANGS
def test_undo_all_never_brings_back_a_card_whose_swap_waits_and_that_swaps_news_waits_its_turn(away, monkeypatch, language):
    word = WAITING[language][0]
    win, ny, anki, _ids = away(language)
    w = World(monkeypatch, language)
    _generate(w, language, crowded=(2, 3))
    _lists(language)
    _old_card(anki, language, note=OLD, word=word)
    with ledger_mod.Ledger(ledger_mod.path()) as ledger:      # (Connect made it, from the first line)
        job = ledger.queue(language, 1, "user", None, store_id="s1")
        ledger.end_batch(job, 1, "done", [{"word": word, "reading": "", "outcome": "made", "note_id": OLD,
                                           "sentence": LINES[language][0]}], deck=MINING)
        ledger.set_state(job, "done")
    monkeypatch.setattr(tidy, "_made_notes", lambda open_store, ids: set(ids))     # (the library's record of its cards)
    monkeypatch.setattr(swap, "in_place_on", lambda settings=None: False)     # its swap: a new card, the old one out
    _queued(language, word, card=OLD * 10, note=OLD)
    flagged = anki.cards_[OLD * 10]
    assert (_look(language, anki)["state"], _look(language, anki)["why"]) == (swap.WAITS, sentences.NOT_I1)

    # *Suspend* takes the three older cards, and leaves the waiting swap and its card as they are
    _read(ny)
    _put_away(win, ny)
    assert anki.queues(900) == [-1] * N and (flagged["queue"], flagged["flags"]) == (-1, swap.GREEN)
    assert [e.kind for e in ny.entries].count(service.SWAP_WAITS) == 1
    assert _look(language, anki)["state"] == swap.WAITS

    # *Undo all* refused for a review; meanwhile a Generate finds an i+1 line and Connect makes that card
    monkeypatch.setattr(anki, "reviewing", lambda: True)
    _undo_all(win).click()
    assert wait_until(lambda: _up(win) == anki_connect.REVIEWING, 5), (_up(win), win.bar_line.full())
    table = _generate(w, language, crowded=(2,))
    os.utime(table, (time.time() + 2, time.time() + 2))
    row = _look(language, anki)
    assert (row["state"], row["line"]) == (swap.QUEUED, LINES[language][2])
    with ledger_mod.Ledger(ledger_mod.path()) as ledger:
        _make_the_job(ledger, row, note=NEW)
        anki.add(NEW, "surasura::connect::" + ledger.tag_id(row["job_id"]), word, 1)
    assert _look(language, anki)["state"] == swap.MADE
    _read(ny)
    assert _up(win) == anki_connect.REVIEWING, "the button under the hand still gives the older cards back"

    monkeypatch.setattr(anki, "reviewing", lambda: False)
    _undo_all(win).click()
    assert wait_until(lambda: win.bar_line.full() == strings.NEEDS_SWAP_MEND_BACK.format(n=N), 5), win.bar_line.full()
    assert anki.queues(900) == [2] * N and flagged["queue"] == -1, "only the cards *Suspend* took"

    # ... then the news of the swap that waited, once: the tag written at a later look is none
    title = service.STRINGS["swapped_title"].format(word=word)
    assert wait_until(lambda: _up(win) == title, 5), _up(win)
    assert _look(language, anki)["tagged"]
    _read(ny)
    assert _up(win) == title and not [e for e in ny.entries if e.kind == service.SWAPPED]
    win.toasts.card.buttons[0].click()
    assert wait_until(lambda: NEW not in anki.notes_, 5), win.bar_line.full()
    assert wait_until(lambda: flagged["queue"] != -1, 5)
    assert anki.queues(900) == [2] * N and anki.queues(950) == [2] * N, "its Undo is of its own card alone"
