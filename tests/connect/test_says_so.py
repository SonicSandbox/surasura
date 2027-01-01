"""SAYS-SO: what Surasura answers the journey's *Undo* and says behind a line's *!* is true, one reason at a time.

  - an Undo that comes too late says which: the card is being made, is made already, or the ask changed since — never
    *being made* of a card that is there — and names a way out that lasts: never *Needs you* (the window toasts a made
    card with its Undo and keeps no card of it there), never *delete it* of a ⇄, whose card may be the old one;
  - *No card yet* is never said over a reason that names the word's card, nor of a word that has one.

What a wrong answer costs: a learner looking in *Needs you* for an Undo that isn't there, or told at once that there is
no card and that there is one. Real Japanese and Chinese lines; the ledger and the door's routes are real.
"""
import pytest

from app import door
from app.connect import door_routes, ledger as ledger_mod, swap
from app.services import journey_door, needs
from tests.connect.test_ask_move import LANGS, _line, _library, _look, _press, _quiet, _third, _undo  # noqa: F401
from tests.connect.test_kantan_sl_swap import CASES, _make_the_job, _row, ledger  # noqa: F401


def _refused(lang, word, line):
    with pytest.raises(door.RouteError) as e:
        _undo(lang, word, line)
    return e.value.message


@LANGS
@pytest.mark.parametrize("old_note, way", [(None, door_routes.WAY_NEW), (5, door_routes.WAY_SWAP)], ids=["add-now", "swap"])
def test_an_undo_too_late_says_whether_the_card_is_being_made_is_made_or_the_ask_changed(ledger, lang, old_note, way):  # noqa: F811
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, second = _line(lang, item, other)[0], _third(lang, item)[0]
    a = _press("card/make", lang, word, first)
    _press("card/make", lang, word, second)
    assert _refused(lang, word, first) == door_routes.TOO_LATE_OVER     # (another tab's old Undo: the ask is elsewhere)
    _look(ledger, lang)
    swap._set(ledger, a["id"], old_note=old_note)
    ledger.start_batch(_row(ledger, a["id"])["job_id"], 1, "run")
    assert _refused(lang, word, second) == door_routes.TOO_LATE.format(way)
    _make_the_job(ledger, _row(ledger, a["id"]))
    _look(ledger, lang)
    assert _row(ledger, a["id"])["state"] == swap.MADE
    swap._set(ledger, a["id"], old_note=old_note)
    assert _refused(lang, word, second) == door_routes.TOO_LATE_MADE.format(way)
    swap._set(ledger, a["id"], state=swap.UNDONE)
    assert _refused(lang, word, second) == door_routes.TOO_LATE_OVER


def test_no_answer_names_an_undo_that_is_gone_when_the_learner_gets_there():
    # why: a made swap or *Add now* is toasted with its Undo and answered: *Needs you* has nothing of it to press
    for by in (swap.BY_JOURNEY, swap.BY_ADD_NOW):
        made = {"id": 1, "word": "夜市", "at": "2026-12-31T00:00:00Z", "kind": swap.NEW_CARD, "kind_why": None, "by": by}
        [entry] = needs._swap_entries({"swaps": {"made": [made]}}, set())
        assert needs.toasted(entry) == "gone"
    for said in (door_routes.TOO_LATE, door_routes.TOO_LATE_MADE, door_routes.WAY_NEW, door_routes.WAY_SWAP):
        assert "Needs you" not in said and "window" not in said


def _said(ledger, lang, why, old_note=None):  # noqa: F811
    word = CASES[lang][0]
    got = swap.make_card(lang, word, line_id="7:1000", ledger=ledger, wake=False, by=swap.BY_ADD_NOW, old_note=old_note)
    swap._set(ledger, got["id"], state=swap.WAITS, why=why)
    [row] = door_routes.swaps_state(lang, None, journey_door.App())
    return row["why"]


@LANGS
@pytest.mark.parametrize("why", [swap.line_failed(ledger_mod.LEFT_WHY["duplicate"]), swap.LINE_OWN,
                                 swap.sentences.ONE_LINE], ids=["duplicate", "own", "one-line"])
@pytest.mark.parametrize("old_note", [None, 5], ids=["add-now", "swap"])
def test_a_reason_that_names_its_card_stands_alone(ledger, lang, why, old_note, monkeypatch):  # noqa: F811
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)
    said = _said(ledger, lang, why, old_note)
    reason = needs._swap_wait_why(why)
    assert said == reason[0].upper() + reason[1:] + "."


@LANGS
@pytest.mark.parametrize("why", [*(w for w in needs.STRINGS["swap_why"] if w not in (swap.sentences.ONE_LINE, swap.LINE_OWN)),
                                 *(swap.line_failed(said) for key, said in ledger_mod.LEFT_WHY.items()
                                   if key != "duplicate")])
def test_any_other_reason_says_no_card_or_no_new_one(ledger, lang, why, monkeypatch):  # noqa: F811
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)
    reason = needs._swap_wait_why(why)
    assert _said(ledger, lang, why) == door_routes.ASK_NONE.format(reason)
    ledger.conn.execute("DELETE FROM swaps")
    assert _said(ledger, lang, why, old_note=5) == door_routes.ASK_NO_NEW.format(reason)
