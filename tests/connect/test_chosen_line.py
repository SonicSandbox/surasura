"""ASK-MOVE-2: the sentence chosen on the journey for a word with no ask is kept, and is the one its card is made from.

It is a choice, never an order: no job, no wake, no card by itself. When Connect sends the word anyway, the choice becomes
the word's one ask, from exactly that line. Real Japanese and Chinese lines; the ledger and the library store are real.
"""
import pytest

from app import door
from app.connect import runner, swap
from app.services import journey_door
from tests import cli_helpers as h
from tests.connect.test_ask_move import _look, _quiet, _third  # noqa: F401
from tests.connect.test_j_swap_door import _asks, _connects_card, _library, _line
from tests.connect.test_kantan_sl_swap import CASES, _make_the_job, _row, ledger  # noqa: F401

LANGS = pytest.mark.parametrize("lang", ["ja", "zh"])


def _press(route, lang, word, line_id, at=None):
    """A press on the page: `at` its own time (ms), None: one that doesn't say."""
    body = {"lang": lang, "word": word, "line_id": line_id}
    return journey_door.routes(journey_door.App())[route](dict(body, at=at) if at is not None else body)


def _refused(route, lang, word, line_id, at=None):
    with pytest.raises(door.RouteError) as e:
        _press(route, lang, word, line_id, at)
    return e.value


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
    assert swap.chosen(lang) == [{"word": word, "line": second}]
    assert _asks(ledger) == [] and not swap.due(ledger, lang) and ledger.open_jobs(lang) == []


@LANGS
def test_a_word_connect_sends_is_made_from_the_chosen_line_by_its_own_ask(ledger, lang, monkeypatch):
    # why: Connect's own pick took its own line, so the sentence lit on the page wasn't the one on the card
    word, item, _first, (second, text) = _lines(ledger, lang)
    swap.choose(ledger, lang, word, second)
    other = {"word": "本", "reading": ""}
    kept, moved = runner._chosen_lines(ledger, lang, {"kind": "auto"}, [{"word": word, "reading": ""}, other])
    assert kept == [other] and [(m["word"], m["item_id"]) for m in moved] == [(word, item)]
    assert swap.chosen(lang) == []                          # an ask or a choice, never both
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
    assert swap.chosen(lang) == []
    assert swap.choose(ledger, lang, word, second)["moved"]
    assert _row(ledger, ask["id"])["line_id"] == second and swap.chosen(lang) == []
    assert len(_asks(ledger)) == 1 and swap.pressed_at(ledger, lang, word) > 0


@LANGS
def test_a_sentence_clicked_is_kept_and_read_back_by_the_page_with_connect_off_too(ledger, lang):
    word, _item, first, (second, _text) = _lines(ledger, lang)
    h.write_settings(target_language=lang, connect_enabled=False)       # a choice orders nothing: nothing to refuse
    assert _press("line/choose", lang, word, first) == {"chosen": True, "moved": False, "after": False}
    _press("line/choose", lang, word, second)
    state = journey_door.state({"lang": lang, "only": ["swaps", "chosen"]}, journey_door.App())
    assert (state["swaps"], state["chosen"]) == ([], [{"word": word, "line": second}])
    assert _refused("line/choose", lang, word, "1:999999999").kind == "gone"
    assert swap.chosen(lang) == [{"word": word, "line": second}]        # a refusal takes nothing away
    assert _asks(ledger) == [] and ledger.open_jobs(lang) == []


@LANGS
def test_nothing_chosen_yet_reads_as_none_and_makes_no_ledger(lang, tmp_path):
    # why: `state` is asked at every open of the page, most often before Connect ever ran
    assert swap.chosen(lang, str(tmp_path / "none.db")) == [] and not (tmp_path / "none.db").exists()


@LANGS
@pytest.mark.parametrize("newer", ["card/make", "line/choose"])
def test_a_press_kept_while_surasura_was_closed_never_writes_over_a_newer_one(ledger, lang, newer):
    # why: page 1 kept a press, page 2 (opened since) chose another line; page 1's goes out at its next open
    word, _item, first, (second, _text) = _lines(ledger, lang)
    _press(newer, lang, word, second, at=2000)
    for route in ("card/make", "swap/queue", "line/choose"):
        assert _refused(route, lang, word, first, at=1000).kind == journey_door.STALE
    assert [r["line_id"] for r in _asks(ledger)] == ([second] if newer == "card/make" else [])
    assert swap.chosen(lang) == ([] if newer == "card/make" else [{"word": word, "line": second}])
    _press("card/make", lang, word, first, at=3000)                     # a newer one goes through
    assert [r["line_id"] for r in _asks(ledger)] == [first] and swap.chosen(lang) == []


@LANGS
def test_a_press_kept_goes_through_where_only_an_ask_naming_no_line_came_since(ledger, lang):
    # why: a green flag in Anki after the press asks a card and names no line: it answers no choice of a line
    word, _item, first, _second = _lines(ledger, lang)
    swap.make_card(lang, word, ledger=ledger, wake=False)
    assert _press("card/make", lang, word, first, at=1000)["moved"]
    assert [r["line_id"] for r in _asks(ledger)] == [first]


@LANGS
def test_a_press_that_says_a_time_ahead_of_the_clock_is_no_newer_than_now(ledger, lang):
    # why: a page's clock set wrong would make every later press of the word stale for ever
    word, _item, first, (second, _text) = _lines(ledger, lang)
    _press("line/choose", lang, word, first, at=2 ** 52)
    assert _press("line/choose", lang, word, second)["chosen"] and swap.chosen(lang)[0]["line"] == second
    assert swap.pressed_at(ledger, lang, word) <= swap._now_ms()


@LANGS
def test_a_clicked_sentence_moves_the_open_ask_but_never_to_the_line_its_card_has(ledger, lang):
    word, old, other = CASES[lang]
    item = _library(lang)
    swap.ensure(ledger)
    _connects_card(ledger, lang, item)
    asked = _press("swap/queue", lang, word, _line(lang, item, other)[0])
    third = _third(lang, item)[0]
    assert _press("line/choose", lang, word, third) == {"chosen": True, "moved": True, "after": False}
    assert _row(ledger, asked["id"])["line_id"] == third
    e = _refused("line/choose", lang, word, _line(lang, item, old)[0])
    assert "already has" in str(e) and _row(ledger, asked["id"])["line_id"] == third and len(_asks(ledger)) == 1


@LANGS
def test_add_now_on_an_ask_a_chosen_line_made_makes_it_the_learners_own(ledger, lang):
    # why: Junban puts an *Add now*'s card first, and its toast has an Undo: neither is a chosen sentence's
    word, _item, first, (second, _text) = _lines(ledger, lang)
    _press("line/choose", lang, word, first)
    swap.take_chosen(ledger, lang, [(word, "")])
    assert _asks(ledger)[0]["by"] == swap.BY_CHOSEN
    _press("line/choose", lang, word, second)
    assert _asks(ledger)[0]["by"] == swap.BY_CHOSEN                     # a click asks for no card
    _press("card/make", lang, word, first)
    assert [(r["by"], r["line_id"]) for r in _asks(ledger)] == [(swap.BY_ADD_NOW, first)]


@LANGS
def test_a_chosen_line_gone_from_its_file_waits_and_says_so_never_another_line(ledger, lang, monkeypatch):
    word, item, _first, _second = _lines(ledger, lang)
    swap.choose(ledger, lang, word, f"{item}:999999999")
    swap.take_chosen(ledger, lang, [(word, "")])
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: pytest.fail("the learner chose a line"))
    _look(ledger, lang)
    row = _asks(ledger)[0]
    assert (row["state"], row["why"]) == (swap.WAITS, swap.LINE_GONE)
    assert [a["state"] for a in swap.journey_asks(lang)] == [swap.WAITS]        # the page's mark says it


@LANGS
def test_a_line_a_swap_left_can_be_chosen_again_for_the_same_word(ledger, lang):
    # why: `_avoid` holds every line a swap moved away from, so the choice was dropped in silence
    word, old, other = CASES[lang]
    item = _library(lang)
    swap.ensure(ledger)
    _connects_card(ledger, lang, item)
    first, back = _line(lang, item, other)[0], _line(lang, item, old)
    _press("swap/queue", lang, word, first)
    _look(ledger, lang)
    _make_the_job(ledger, _asks(ledger)[-1], note=901)
    _look(ledger, lang)
    asked = _press("swap/queue", lang, word, back[0])
    _look(ledger, lang)
    row = _row(ledger, asked["id"])
    assert (row["state"], row["line"]) == (swap.QUEUED, back[1])
