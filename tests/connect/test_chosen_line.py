"""ASK-MOVE-2: the sentence chosen on the journey for a word with no ask is kept, and is the one its card is made from.

It is a choice, never an order: no job, no wake, no card by itself. When Connect sends the word anyway, the choice becomes
the word's one ask, from exactly that line. Real Japanese and Chinese lines; the ledger and the library store are real.
"""
import pytest

from app.connect import runner, swap
from tests.connect.test_ask_move import _look, _quiet, _third  # noqa: F401
from tests.connect.test_j_swap_door import _asks, _library, _line, _press
from tests.connect.test_kantan_sl_swap import CASES, _row, ledger  # noqa: F401

LANGS = pytest.mark.parametrize("lang", ["ja", "zh"])


def _lines(ledger, lang):
    word, _old, other = CASES[lang]
    item = _library(lang)
    swap.ensure(ledger)
    return word, item, _line(lang, item, other)[0], _third(lang, item)


@LANGS
def test_a_choice_orders_nothing_and_the_newest_one_is_kept(ledger, lang):
    word, _item, first, (second, _text) = _lines(ledger, lang)
    swap.choose(ledger, lang, word, first)
    assert swap.choose(ledger, lang, word, second) == {"chosen": True, "moved": False, "after": False}
    assert swap.chosen(ledger, lang) == [{"word": word, "line": second}]
    assert _asks(ledger) == [] and not swap.due(ledger, lang) and ledger.open_jobs(lang) == []


@LANGS
def test_a_word_connect_sends_is_made_from_the_chosen_line_by_its_own_ask(ledger, lang, monkeypatch):
    # why: Connect's own pick took its own line, so the sentence lit on the page wasn't the one on the card
    word, item, _first, (second, text) = _lines(ledger, lang)
    swap.choose(ledger, lang, word, second)
    other = {"word": "本", "reading": ""}
    kept, moved = runner._chosen_lines(ledger, lang, {"kind": "auto"}, [{"word": word, "reading": ""}, other])
    assert kept == [other] and [(m["word"], m["item_id"]) for m in moved] == [(word, item)]
    assert swap.chosen(ledger, lang) == []                          # an ask or a choice, never both
    again, still = runner._chosen_lines(ledger, lang, {"kind": "auto"}, [{"word": word, "reading": ""}])
    assert again == [] and len(still) == 1 and len(_asks(ledger)) == 1      # the job picked again: never a second card
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: pytest.fail("the learner chose a line"))
    _look(ledger, lang)
    row = _asks(ledger)[0]
    assert (row["state"], row["line"], row["by"]) == (swap.QUEUED, text, swap.BY_CHOSEN)
    assert runner._chosen_lines(ledger, lang, {"kind": "swap"}, [other]) == ([other], [])   # its own job keeps its word


@LANGS
def test_a_press_takes_the_choices_place_and_a_choice_moves_an_open_ask(ledger, lang):
    word, _item, first, (second, _text) = _lines(ledger, lang)
    swap.choose(ledger, lang, word, first)
    ask = _press("card/make", lang, word, first)
    assert swap.chosen(ledger, lang) == []
    assert swap.choose(ledger, lang, word, second)["moved"]
    assert _row(ledger, ask["id"])["line_id"] == second and swap.chosen(ledger, lang) == []
    assert len(_asks(ledger)) == 1 and swap.pressed_at(ledger, lang, word) > 0
