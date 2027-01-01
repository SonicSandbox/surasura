"""ASK-MOVE-2: the sentence chosen on the journey for a word with no ask is kept, and is the one its card is made from.

It is a choice, never an order: no job, no wake, no card by itself. When Connect sends the word anyway, the choice becomes
the word's one ask, from exactly that line. Real Japanese and Chinese lines; the ledger and the library store are real.
"""
import sqlite3

import pytest

from app import door
from app.connect import fit_check, ledger as ledger_mod, level, runner, status, swap
from app.services import journey_door
from tests import cli_helpers as h
from tests.connect.fake_steps import FakeSteps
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
    spec = swap.spec_of(row["job_id"], lang)            # CARD-DRILL: its card's text is that line alone, as a pressed one's
    assert (spec["line"], spec["pressed"]) == (text, True)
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


@LANGS
def test_a_chosen_line_that_gave_no_card_keeps_connect_from_taking_another(ledger, lang):
    # why: the ask waits and says why; the next episode's job then made the word's card from its own line, silently
    word, item, _first, (second, _text) = _lines(ledger, lang)
    swap.choose(ledger, lang, word, second)
    swap.take_chosen(ledger, lang, [(word, "")])
    swap._set(ledger, _asks(ledger)[0]["id"], state=swap.WAITS, why=swap.LINE_GONE)
    kept, left = runner._chosen_lines(ledger, lang, {"kind": "auto"}, [{"word": word, "reading": ""}])
    assert kept == [] and [(w["word"], w["item_id"]) for w in left] == [(word, item)] and len(_asks(ledger)) == 1


@LANGS
def test_a_ledger_too_busy_to_say_the_choice_makes_the_job_wait(ledger, lang, monkeypatch):
    # why: the pick went on with its own lines, so the choice was dropped in silence
    word = _lines(ledger, lang)[0]
    monkeypatch.setattr(swap, "take_chosen", _raises(sqlite3.OperationalError("database is locked")))
    with pytest.raises(runner.Wait) as e:
        runner._chosen_lines(ledger, lang, {"kind": "auto"}, [{"word": word, "reading": ""}])
    assert e.value.reason == runner.LIBRARY_BUSY


def _raises(error):
    def fn(*_a, **_k):
        raise error
    return fn


@LANGS
def test_a_sentence_chosen_after_the_pick_is_never_sent_from_the_picks_own_line(ledger, lang, tmp_path):
    # why: the timing check, or the batch before, can take minutes: the word went out from the line picked before it
    word, item, _first, (second, _text) = _lines(ledger, lang)
    steps = FakeSteps(str(tmp_path))
    job_id = ledger.queue(lang, item, "user", None, store_id="s1")
    words = [{"word": w, "reading": "", "line_start": s, "line_end": s + 1, "line_text": w} for s, w in ((1.0, word), (3.0, "本"))]
    ledger.set_state(job_id, "mining", picked={
        "video": "ep.mkv", "subtitle": "ep.ass", "profile": "p1", "words": words,
        "pairing": fit_check.version(steps.pairing(lang, ledger.job_by_id(job_id)))})
    swap.choose(ledger, lang, word, second)
    runner._mine(steps, ledger, lang, ledger.job_by_id(job_id))
    assert [w for e in steps.log if e[0] == "mine" for w in e[3]] == ["本"]
    assert [(r["line_id"], r["by"]) for r in _asks(ledger)] == [(second, swap.BY_CHOSEN)]
    picked = ledger.picked(job_id)
    assert [w["word"] for w in picked["words"]] == ["本"]
    assert picked["left"] == [{"word": word, "reading": "", "why": ledger_mod.LEFT_CHOSEN,
                               "needs": [ledger_mod.NEEDS_NO_ASK]}]


@LANGS
def test_a_word_that_leans_on_one_chosen_after_the_pick_waits_with_it(ledger, lang, tmp_path):
    # why: 書く's line also says 本, whose card was coming first; 本 leaves for its chosen sentence, whose card may never come
    word, item, _first, (second, _text) = _lines(ledger, lang)
    steps, needs = FakeSteps(str(tmp_path)), [[[word, "", "above"]]]
    job_id = ledger.queue(lang, item, "user", None, store_id="s1")
    names = (word, "本", "書く", "家")
    leans = {"本": [[word, ""]], "書く": [["本", ""]]}              # (a word that leans on one that leans)
    words = [{"word": w, "reading": "", "line_start": n + 1.0, "line_end": n + 2.0, "line_text": w, "other_new": 0,
              "leans": leans.get(w, []), "needs": needs} for n, w in enumerate(names)]
    ledger.set_state(job_id, "mining", picked={
        "video": "ep.mkv", "subtitle": "ep.ass", "profile": "p1", "words": words,
        "pairing": fit_check.version(steps.pairing(lang, ledger.job_by_id(job_id)))})
    swap.choose(ledger, lang, word, second)
    runner._mine(steps, ledger, lang, ledger.job_by_id(job_id))
    assert [w for e in steps.log if e[0] == "mine" for w in e[3]] == ["家"]
    assert {w["word"]: (w["why"], w.get("needs")) for w in ledger.picked(job_id)["left"]} == {
        word: (ledger_mod.LEFT_CHOSEN, [ledger_mod.NEEDS_NO_ASK]), "本": (ledger_mod.LEFT_NOT_I1, needs), "書く": (ledger_mod.LEFT_NOT_I1, needs)}


@LANGS
@pytest.mark.parametrize("same", [False, True])
def test_a_sentence_chosen_while_its_card_was_being_made_goes_on_that_card(ledger, lang, same):
    # why: the page showed no ask, so the choice waited for a word Connect never sends again: lit, never on the card
    word, old, other = CASES[lang]
    item = _library(lang)
    swap.ensure(ledger)
    line = _line(lang, item, old if same else other)[0]
    swap.choose(ledger, lang, word, line)
    assert not swap.due(ledger, lang)
    _connects_card(ledger, lang, item, note=900)
    assert swap.due(ledger, lang)
    _look(ledger, lang)
    row, = _asks(ledger)
    assert swap.chosen(lang) == [] and row["line_id"] == line
    assert (row["state"], row["new_note"] if same else row["old_note"]) == ((swap.MADE if same else swap.QUEUED), 900)


@LANGS
def test_a_sentence_clicked_for_a_word_carded_since_the_list_says_so_and_keeps_nothing(ledger, lang):
    word, _old, other = CASES[lang]
    item = _library(lang)
    swap.ensure(ledger)
    _connects_card(ledger, lang, item)
    e = _refused("line/choose", lang, word, _line(lang, item, other)[0])
    assert e.kind == "carded" and "⇄" in str(e) and swap.chosen(lang) == [] and _asks(ledger) == []


@LANGS
def test_a_word_picked_in_two_readings_gets_one_ask_from_the_chosen_line(ledger, lang):
    word, _item, first, _second = _lines(ledger, lang)
    swap.choose(ledger, lang, word, first)
    assert len(swap.take_chosen(ledger, lang, [(word, "あ"), (word, "い")])) == 2
    assert [(r["line_id"], r["reading"]) for r in _asks(ledger)] == [(first, "")] and swap.chosen(lang) == []


@LANGS
def test_two_pages_at_one_moment_end_on_the_newest_press(ledger, lang):
    # why: the door's check comes before the write; the older press may write last
    word, _item, first, (second, _text) = _lines(ledger, lang)
    swap.choose(ledger, lang, word, second, at=2000)
    swap.choose(ledger, lang, word, first, at=1000)
    assert swap.chosen(lang) == [{"word": word, "line": second}]
    swap.take_chosen(ledger, lang, [(word, "")])
    assert not swap.choose(ledger, lang, word, first, at=1000)["moved"] and _asks(ledger)[0]["line_id"] == second


@LANGS
def test_connects_own_pick_leaves_a_word_with_a_chosen_sentence_to_its_ask(ledger, lang, tmp_path):
    word, item, _first, (second, _text) = _lines(ledger, lang)
    steps = FakeSteps(str(tmp_path), {"words": {str(item): [[word, ""], ["本", ""]]}})
    job_id = ledger.queue(lang, item, "user", None, store_id="s1")
    swap.choose(ledger, lang, word, second)
    runner._pick(steps, ledger, lang, ledger.job_by_id(job_id))
    picked = ledger.picked(job_id)
    assert [w["word"] for w in picked["words"]] == ["本"] and [(w["word"], w["item_id"]) for w in picked["elsewhere"]] == [(word, item)]
    assert [(r["line_id"], r["by"]) for r in _asks(ledger)] == [(second, swap.BY_CHOSEN)]


@LANGS
def test_a_swaps_own_job_keeps_its_word_whatever_is_asked(ledger, lang):
    # why: its ask is the one the job is for: left to it, the job would wait for itself
    word, _item, first, _second = _lines(ledger, lang)
    swap.make_card(lang, word, line_id=first, by=swap.BY_ADD_NOW, ledger=ledger, wake=False)
    words = [{"word": word, "reading": ""}]
    assert runner._chosen_lines(ledger, lang, {"kind": "swap"}, words) == (words, [])


@LANGS
def test_an_ask_a_later_click_moved_is_never_moved_back_by_an_older_press(ledger, lang):
    word, _item, first, (second, _text) = _lines(ledger, lang)
    _press("card/make", lang, word, first, at=1000)
    _press("line/choose", lang, word, second, at=3000)
    assert _refused("card/make", lang, word, first, at=2000).kind == journey_door.STALE
    assert [r["line_id"] for r in _asks(ledger)] == [second]


@LANGS
def test_an_episode_whose_only_word_left_for_its_chosen_sentence_is_mined_all_the_same(ledger, lang, tmp_path):
    # why: a press's card is no mining of its episode; this one was mined, its one word made by its own ask
    word, item, _first, (second, _text) = _lines(ledger, lang)
    steps = FakeSteps(str(tmp_path), {"words": {str(item): [[word, ""]]}})
    job_id = ledger.queue(lang, item, "user", None, store_id="s1")
    swap.choose(ledger, lang, word, second)
    assert runner._pick(steps, ledger, lang, ledger.job_by_id(job_id)) is None
    _look(ledger, lang)
    row, = _asks(ledger)
    ledger.end_batch(row["job_id"], 1, "done", [{"word": word, "reading": "", "outcome": "made", "note_id": 901,
                                                 "sentence": row["line"]}])
    ledger.set_state(row["job_id"], "done")
    assert ledger.mined(lang, item) and ledger.held_back(lang, [item]) == []
    assert status._pressed(ledger.conn, lang) == [] and status._nothing(ledger.conn, lang) == []


class _Store:
    def journey_pending(self):
        return False

    def meta(self):
        return {"store_id": "store-1"}

    def item(self, item_id):
        return {"id": item_id, "in_learning_order": 1}


@LANGS
@pytest.mark.parametrize("asked_before", [False, True])
def test_a_waiting_word_looked_at_again_is_made_by_its_chosen_sentences_ask_alone(ledger, lang, tmp_path, asked_before):
    # why: the look over the left-out words would send it from the pick's own line, beside the ask: a second card
    word, item, _first, (second, _text) = _lines(ledger, lang)
    job_id = ledger.queue(lang, item, "user", None, store_id="s1")
    ledger.set_state(job_id, "done", picked={"words": [], "left": [
        {"word": word, "reading": "", "why": ledger_mod.LEFT_NOT_I1}]})
    swap.choose(ledger, lang, word, second)
    if asked_before:
        swap.take_chosen(ledger, lang, [(word, "")])

    def look(stamp):
        return level.relook(_Store(), lang, ledger, {(word, ""): 0}, stamp, lambda: (
            (lambda key: False), (lambda key: False), True))
    assert look("s1") == [item]
    again, = [j for j in map(ledger.job_by_id, [j["id"] for j in ledger.jobs(lang)]) if j["kind"] == ledger_mod.LEVEL]
    steps = FakeSteps(str(tmp_path), {"words": {str(item): [[word, ""]]}})
    assert runner._pick(steps, ledger, lang, again) is None
    assert [(r["line_id"], r["by"]) for r in _asks(ledger)] == [(second, swap.BY_CHOSEN)]
    assert look("s2") == [] and ledger.waiting_words(lang, (ledger_mod.LEFT_NOT_I1,), needs=True) == {}


@LANGS
@pytest.mark.parametrize("picked", [False, True], ids=["asked", "its job picked"])
def test_a_word_whose_ask_is_taken_back_gets_its_card_from_its_episodes_own_job(ledger, lang, tmp_path, picked):
    # why: the round was mined while the ask was open, so it left the word to it; Undo then left the word with no card,
    # no ask, and "its card comes from the sentence you chose"
    word, item, first, _second = _lines(ledger, lang)
    ask = _press("card/make", lang, word, first)
    job_id = ledger.queue(lang, item, "user", None, store_id="s1")
    steps = FakeSteps(str(tmp_path), {"words": {str(item): [[word, ""]]}})
    assert runner._pick(steps, ledger, lang, ledger.job_by_id(job_id)) is None
    assert [w["why"] for w in ledger.picked(job_id)["left"]] == [ledger_mod.LEFT_CHOSEN]

    def look():
        return level.relook(_Store(), lang, ledger, {(word, ""): 0}, str(ledger.look_moves(lang)), lambda: (
            (lambda key: False), (lambda key: False), True))
    assert look() == [], "its own ask makes it"
    if picked:                          # its job stood at its timing check: nothing was sent, so its pick ends no wait
        _look(ledger, lang)
        own = _asks(ledger)[0]["job_id"]
        ledger.set_state(own, "fit-check", picked={"words": [{"word": word, "reading": ""}]})
    assert journey_door.routes(journey_door.App())["card/make"](
        {"lang": lang, "word": word, "line_id": first, "undo": True}) == {"undone": True}
    if picked:
        assert swap.take_next(ledger, ledger.job_by_id(own))
    assert _row(ledger, ask["id"])["state"] == swap.DROPPED
    assert look() == [item], "taken back: nothing else would make its card"
    again, = [j for j in map(ledger.job_by_id, [j["id"] for j in ledger.jobs(lang)]) if j["kind"] == ledger_mod.LEVEL]
    assert again["words"] == [(word, "")]
    assert [w["word"] for w in runner._pick(steps, ledger, lang, again)["words"]] == [word]


@LANGS
@pytest.mark.parametrize("lit", [True, False], ids=["a sentence lit", "none lit"])
def test_an_episode_sent_while_an_undo_is_not_read_yet_makes_the_words_card_as_if_never_asked(ledger, lang, lit):
    # why: the ask taken back still held its word: the episode's job left the word to it, and the sentence lit again
    # after the Undo was thrown away with it
    word, item, first, (second, _text) = _lines(ledger, lang)
    ask = _press("card/make", lang, word, first)
    _look(ledger, lang)
    assert journey_door.routes(journey_door.App())["card/make"](
        {"lang": lang, "word": word, "line_id": first, "undo": True}) == {"undone": True}
    if lit:
        _press("line/choose", lang, word, second)
    kept, moved = runner._chosen_lines(ledger, lang, {"kind": "auto"}, [{"word": word, "reading": ""}])
    if not lit:
        assert [w["word"] for w in kept] == [word] and moved == []      # its episode's own job makes it
        return
    assert kept == [] and [(m["word"], m["item_id"]) for m in moved] == [(word, item)]
    old, new = _asks(ledger)
    assert old["id"] == ask["id"] and (new["line_id"], new["by"], new["state"]) == (second, swap.BY_CHOSEN, swap.ASKED)
