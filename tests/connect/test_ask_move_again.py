"""ASK-MOVE-2: a sentence an earlier swap moved away from, picked again, is the one its card is made from.

Swap never cuts a card by itself from a line the word was moved away from (`swap._avoid`), and no card is ever cut from
a line another word's card holds. Both rules also dropped the learner's own press on such a line: another one was used
and nothing said so. What each test holds still: the line pressed is refused only while the word's card holds it now.
Real Japanese and Chinese lines; the ledger, the library store and the door are real; Anki is Kantan-SL's fake.
"""
import pytest

from app.connect import door_routes, ledger as ledger_mod, sentences, swap
from tests.connect.test_ask_move import _look, _quiet, _third  # noqa: F401
from tests.connect.test_j_swap_door import JourneyAnki, _connects_card, _library, _line, _press, _refused
from tests.connect.test_kantan_sl_swap import CASES, MINING, _make_the_job, _read, _row, ledger  # noqa: F401

LANGS = pytest.mark.parametrize("lang", ["ja", "zh"])


def _anki(word, *notes):
    anki = JourneyAnki()
    for n, note in enumerate(notes):
        anki.add(note, "Japanese", word, n + 1, cards=[{"reps": 3, "type": 2, "queue": 2}])
    return anki


def _swapped(ledger, lang, kind):
    """The word's card made from its first line, then swapped to the other one -> (item, the first line's id, its text)."""
    word, old, other = CASES[lang]
    item = _library(lang)
    _connects_card(ledger, lang, item)
    got = _press("swap/queue", lang, word, _line(lang, item, other)[0])
    _look(ledger, lang, _anki(word, 900))
    row = _row(ledger, got["id"])
    assert row["state"] == swap.QUEUED
    note = 900 if kind == swap.IN_PLACE else 950        # in place: the same card, rewritten
    ledger.end_batch(row["job_id"], 1, "done", [{"word": word, "reading": row["reading"], "outcome": "made",
                                                 "note_id": note, "sentence": row["line"]}], deck=MINING)
    ledger.set_state(row["job_id"], "done")
    swap._set(ledger, row["id"], kind=kind)
    _look(ledger, lang, _anki(word, 900, 950))
    assert _row(ledger, got["id"])["state"] == swap.MADE
    first, text = _line(lang, item, old)
    return item, first, text


@LANGS
@pytest.mark.parametrize("kind", [swap.NEW_CARD, swap.IN_PLACE])
def test_the_first_sentence_picked_again_after_a_swap_is_the_one_used(ledger, lang, kind, monkeypatch):
    # why: A -> B -> A. The door said "already has it" (in place) or Swap took a third line, and said nothing
    word = CASES[lang][0]
    _item, first, text = _swapped(ledger, lang, kind)
    got = _press("swap/queue", lang, word, first)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: pytest.fail("the learner pressed a line"))
    _look(ledger, lang, _anki(word, 900, 950))
    row = _row(ledger, got["id"])
    assert (row["state"], row["line"]) == (swap.QUEUED, text)
    # and the pick cuts it: neither its `avoid` nor the lines cards hold keep it out
    from app.connect import pick
    read, tokens = _read(lang)
    spec = swap.spec_of(row["job_id"], lang)
    out = pick.pick(read, tokens, lang, lambda key: False, mode="unknown", listed={}, carded={word}, swap=spec,
                    used=ledger_mod.used_lines(lang, own=(word, row["reading"])))
    assert [sentences.same_line(w["line_text"], [text]) for w in out["words"]] == [True]


@LANGS
@pytest.mark.parametrize("kind", [swap.NEW_CARD, swap.IN_PLACE])
def test_the_line_its_card_holds_now_is_still_refused(ledger, lang, kind):
    word, _old, other = CASES[lang]
    item, _first, _text = _swapped(ledger, lang, kind)
    assert _refused("swap/queue", lang, word, _line(lang, item, other)[0]).message == door_routes.SAME


@LANGS
def test_swaps_own_pick_still_never_goes_back_to_a_line_it_moved_away_from(ledger, lang, monkeypatch):
    # why: only the learner's own press may; a review flag with no line keeps Kyou-DW 3's rule
    word, old, other = CASES[lang]
    _swapped(ledger, lang, swap.NEW_CARD)
    seen = []
    monkeypatch.setattr(swap, "choose_line", lambda lang_, w, avoid, *a, **k: seen.append(list(avoid)))
    swap.make_card(lang, word, old_note=950, ledger=ledger, wake=False)
    _look(ledger, lang, _anki(word, 900, 950))
    assert sentences.same_line(old, seen[0]) and sentences.same_line(other, seen[0])


@LANGS
def test_a_moved_ask_that_already_kept_its_lines_to_avoid_takes_the_first_sentence_too(ledger, lang, monkeypatch):
    # why: a started ask keeps every line to avoid as its own; moved back to the first one, that list dropped it
    word = CASES[lang][0]
    item, first, text = _swapped(ledger, lang, swap.NEW_CARD)
    got = _press("swap/queue", lang, word, _third(lang, item)[0])
    _look(ledger, lang, _anki(word, 900, 950))
    _press("swap/queue", lang, word, first)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: pytest.fail("the learner pressed a line"))
    _look(ledger, lang, _anki(word, 900, 950))
    assert (_row(ledger, got["id"])["line"], _row(ledger, got["id"])["state"]) == (text, swap.QUEUED)


@LANGS
def test_a_line_another_words_card_holds_is_still_never_this_words(ledger, lang):
    # why: one card per line stays the learner's rule; only the word's own earlier card gives its line back
    word, old, _other = CASES[lang]
    item = _library(lang)
    _connects_card(ledger, lang, item)
    assert sentences.norm_line(old) in ledger_mod.used_lines(lang)
    assert sentences.norm_line(old) not in ledger_mod.used_lines(lang, own=(word, ""))
    assert sentences.norm_line(old) in ledger_mod.used_lines(lang, own=("本", ""))
