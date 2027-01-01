"""ASK-MOVE: one word, one chosen sentence — the newest press on the journey is the one its card is made from.

The word's open ask (Swap's `swaps` row) owns the chosen line. A press on another line moves that ask, in the one
transaction of the ledger's write; Connect alone touches its own jobs. What each test holds still:
  - asked, or waiting with no line: the same ask takes the new line, never a second ask;
  - its job made but no batch sent to Anki Miner: Connect lets that job go and makes the card from the new line;
  - its card being made: it is finished, then becomes a swap to the new line (one word, one card in reviews);
  - Connect picking the ask up at the very moment of the press never writes the earlier line over it;
  - the page reads the mark back on the new line alone, at once.

What a wrong answer costs: a card from a sentence the learner moved away from, or two cards for one word. Real Japanese
and Chinese lines (tests/Test Resources); the ledger, the library store and the door are real; Anki is Kantan-SL's fake.
"""
import time

import pytest

from app import cues, door
from app.connect import door_routes, fit_check, ledger as ledger_mod, runner, swap
from app.services import journey_door
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_j_swap_door import (JourneyAnki, _asks, _connects_card, _library, _line, _press)
from tests.connect.test_kantan_sl_swap import CASES, JA, ZH, Anki, Steps, _make_the_job, _row, ledger  # noqa: F401

LANGS = pytest.mark.parametrize("lang", ["ja", "zh"])


def _steps(lang):
    return Steps(subtitle=JA if lang == "ja" else ZH)


def _third(lang, item):
    """A line of the case's file that is neither the old card's nor the case's other one -> (its id, its text)."""
    _word, old, other = CASES[lang]
    for cue in cues.read(JA if lang == "ja" else ZH, lang):
        text = cue.text or ""
        if len(text) > 6 and old not in text and other not in text and text not in (old, other):
            return swap.line_id(item, cues.seconds(cue.start)), text
    raise AssertionError("no third line")


def _look(ledger, lang, anki=None):
    swap.look(_steps(lang), ledger, lang, anki=anki or Anki(), files=5)


def _marks(lang):
    return [(a["line"], a["state"], a["why"]) for a in door_routes.swaps_state(lang, None, journey_door.App())]


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(door_routes, "_start_connect", lambda settings: None)
    monkeypatch.setattr(door_routes, "_connect_running", lambda: True)


@LANGS
@pytest.mark.parametrize("route", ["card/make", "swap/queue"])
def test_a_press_on_another_line_moves_the_words_one_ask_and_its_card_is_made_from_the_newest(ledger, lang, route,
                                                                                               monkeypatch):
    # why: the second sentence was dropped ("asked first"): the card came from the one the learner had moved away from
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, (second, text) = _line(lang, item, other)[0], _third(lang, item)
    a = _press(route, lang, word, first)
    b = _press(route, lang, word, second)
    assert (b["id"], b["already"], b["moved"], b["after"]) == (a["id"], False, True, False)
    assert len(_asks(ledger)) == 1
    assert _marks(lang) == [(second, "pending", door_routes.ASK_SOON)]          # the newest line alone
    monkeypatch.setattr(swap, "choose_line", lambda *x, **k: pytest.fail("the learner pressed a line"))
    _look(ledger, lang)
    row = _row(ledger, a["id"])
    assert (row["state"], row["line"]) == (swap.QUEUED, text)
    back = _press(route, lang, word, second)                                    # the same line again: the same ask
    assert (back["already"], back["moved"]) == (True, False)


@LANGS
def test_a_press_asks_again_for_a_word_that_waits_for_good_even_on_the_same_line(ledger, lang):
    """Why: a word Anki Miner's dictionary lacks is never looked at again by itself, so with a new dictionary the
    learner's ⇄ is all that asks: on its own sentence it was taken for a second press on an open ask, and did nothing."""
    word, _old, other = CASES[lang]
    first = _line(lang, _library(lang), other)[0]
    a = _press("swap/queue", lang, word, first)
    waits = dict(state=swap.WAITS, tried="[1, 1]", tried_at=1.0)
    swap._set(ledger, a["id"], why=swap.TRIED, **waits)
    _press("swap/queue", lang, word, first)
    assert _row(ledger, a["id"])["state"] == swap.WAITS                         # (it comes up by itself: as before)
    for press in (lambda: _press("swap/queue", lang, word, first),
                  lambda: swap.make_card(lang, word, by=swap.BY_ADD_NOW, ledger=ledger, open_ask=True)):    # (no line named)
        swap._set(ledger, a["id"], why=swap.NO_DEFINITION, **waits)
        press()
        row = _row(ledger, a["id"])
        assert (row["state"], row["why"], row["tried"], row["line_id"]) == (swap.ASKED, None, None, first)
    assert len(_asks(ledger)) == 1


def test_no_dictionary_entry_is_said_of_the_reading_it_was_answered_for():
    """Why: 生 (せい) without an entry ended an ask for 生 (なま), which has one, for good."""
    class Said:
        declined_outcomes = staticmethod(lambda _lang, _item: {("生", "セイ"): "no_definition"})
        uncardable = staticmethod(lambda _lang: {("生", "セイ")})
    why = lambda reading: swap._tried_why(Said, "ja", {"word": "生", "reading": reading}, [7])  # noqa: E731
    assert (why("なま"), why("せい"), why("")) == (swap.TRIED, swap.NO_DEFINITION, swap.NO_DEFINITION)


@LANGS
def test_a_move_after_connect_made_its_job_lets_that_job_go_and_makes_one_card_from_the_new_line(ledger, lang):
    # why: an ask is a job within seconds; until Anki Miner has it nothing is made, so the newest press still wins
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, (second, text) = _line(lang, item, other)[0], _third(lang, item)
    a = _press("card/make", lang, word, first)
    _look(ledger, lang)
    old_job = _row(ledger, a["id"])["job_id"]
    b = _press("card/make", lang, word, second)
    assert (b["moved"], b["after"]) == (True, False)
    assert ledger.job_by_id(old_job)["state"] == "queued"           # the door never writes Connect's jobs
    assert [m[0] for m in _marks(lang)] == [second]
    assert swap.due(ledger, lang)                                   # a parked job's ask moved is work to do
    _look(ledger, lang)
    row = _row(ledger, a["id"])
    assert ledger.job_by_id(old_job)["state"] == "dropped"
    assert (row["state"], row["line"], row["next_line"]) == (swap.QUEUED, text, None) and row["job_id"] != old_job
    assert len(ledger.open_jobs(lang)) == 1 and len(_asks(ledger)) == 1
    _make_the_job(ledger, row)
    _look(ledger, lang)
    assert [r["state"] for r in _asks(ledger)] == [swap.MADE]


@LANGS
def test_connects_job_checks_for_a_newer_line_before_it_starts_and_again_before_anki_miner(ledger, lang, monkeypatch):
    # why: a long job may run between Swap's look and this one, and the timing check can take minutes: neither may
    # make the card from a line the learner has moved away from
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, (second, _text) = _line(lang, item, other)[0], _third(lang, item)
    for at in ("start", "before mining"):
        a = _press("card/make", lang, word, first)
        swap.look(_steps(lang), ledger, lang, store_id="s1", anki=Anki(), files=5)
        job = [j for j in ledger.open_jobs(lang)][0]
        ran = []

        def pick(*args, **k):
            ran.append("pick")
            _press("card/make", lang, word, second)                 # the learner presses while it is picked
            return {"words": []}
        if at == "start":
            _press("card/make", lang, word, second)
        monkeypatch.setattr(runner, "_pick", pick)
        monkeypatch.setattr(runner, "_fit", lambda *x: ran.append("fit"))
        for name in ("_books_aside", "_full", "_stop_here", "_through"):        # its other waits: none here
            monkeypatch.setattr(runner, name, lambda *x, **k: None)
        monkeypatch.setattr(runner, "_mine", lambda *x, **k: pytest.fail("made from the line moved away from"))
        out = {"dropped": [], "done": [], "skipped": [], "failed": []}
        runner._job(_JobSteps(), ledger, lang, job, None, {item}, out)
        assert out["dropped"] == [item] and ran == ([] if at == "start" else ["pick", "fit"])
        row = _row(ledger, a["id"])
        assert (row["state"], row["line_id"], row["next_line"]) == (swap.ASKED, second, None)
        assert ledger.job_by_id(job["id"])["state"] == "dropped"
        swap._set(ledger, a["id"], state=swap.UNDONE)               # the next round starts clean


class _JobSteps:
    """Only what `runner._job` reads of a swap's job before its steps."""
    def __getattr__(self, name):
        if name.startswith("__") or name in ("in_current", "watched"):
            raise AttributeError(name)
        return lambda *a, **k: None


@LANGS
def test_a_press_while_the_card_is_being_made_finishes_it_then_swaps_that_same_card(ledger, lang):
    # why: a batch at Anki Miner can't be called back; the press is kept, never lost, and never a second card
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, (second, text) = _line(lang, item, other)[0], _third(lang, item)
    a = _press("card/make", lang, word, first)
    _look(ledger, lang)
    row = _row(ledger, a["id"])
    ledger.start_batch(row["job_id"], 1, "run")
    ledger.set_state(row["job_id"], "mining")
    b = _press("card/make", lang, word, second)
    assert (b["moved"], b["after"]) == (True, True)
    assert _marks(lang) == [(second, "pending", door_routes.ASK_AFTER)]
    _look(ledger, lang)
    assert ledger.job_by_id(row["job_id"])["state"] == "mining"     # never dropped under Anki Miner
    _make_the_job(ledger, row, note=950)
    _look(ledger, lang, _with_card(lang, 950, word))
    made, after = _asks(ledger)
    assert (made["state"], made["new_note"], made["next_line"]) == (swap.MADE, 950, None)
    assert (after["by"], after["old_note"], after["line_id"]) == (swap.BY_JOURNEY, 950, second)
    assert [(m[0], m[1]) for m in _marks(lang)] == [(first, "made"), (second, "pending")]


@LANGS
@pytest.mark.parametrize("route", ["card/make", "swap/queue"])
def test_a_press_the_page_sends_twice_makes_no_second_card(ledger, lang, route):
    # why: a page shut before Surasura's answer keeps its press and sends it again at the next opening
    word, _old, other = CASES[lang]
    line = _line(lang, _library(lang), other)[0]
    body = {"lang": lang, "word": word, "line_id": line, "at": int(time.time() * 1000) - 60_000}
    send = journey_door.routes(journey_door.App())[route]
    first = send(dict(body))
    assert send(dict(body))["already"] and len(_asks(ledger)) == 1              # still asked
    _look(ledger, lang)
    assert send(dict(body))["already"] and len(_asks(ledger)) == 1              # Connect has its job
    _make_the_job(ledger, _row(ledger, first["id"]), note=950)
    _look(ledger, lang, _with_card(lang, 950, word))
    assert _row(ledger, first["id"])["state"] == swap.MADE
    with pytest.raises(door.RouteError) as e:                                   # its card is made
        send(dict(body))
    assert e.value.kind == journey_door.STALE and len(_asks(ledger)) == 1
    again = send(dict(body, at=int(time.time() * 1000)))                        # a new press is a new ask, as ever
    assert not again["already"] and len(_asks(ledger)) == 2


def _with_card(lang, note, word):
    anki = JourneyAnki()
    anki.add(note, "Japanese", word, 1, cards=[{"reps": 0, "type": 0, "queue": 0}])
    return anki


@LANGS
def test_pressing_the_line_being_made_again_takes_the_later_choice_back(ledger, lang):
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, second = _line(lang, item, other)[0], _third(lang, item)[0]
    a = _press("card/make", lang, word, first)
    _look(ledger, lang)
    job = _row(ledger, a["id"])["job_id"]
    ledger.start_batch(job, 1, "run")
    _press("card/make", lang, word, second)
    back = _press("card/make", lang, word, first)
    assert back["moved"] and not back["after"] and _row(ledger, a["id"])["next_line"] is None
    _make_the_job(ledger, _row(ledger, a["id"]))
    _look(ledger, lang)
    assert len(_asks(ledger)) == 1


@LANGS
def test_a_job_that_makes_no_card_goes_on_with_the_newer_line_not_another_try_of_the_old(ledger, lang):
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, (second, text) = _line(lang, item, other)[0], _third(lang, item)
    a = _press("card/make", lang, word, first)
    _look(ledger, lang)
    job = _row(ledger, a["id"])["job_id"]
    ledger.start_batch(job, 1, "run")
    _press("card/make", lang, word, second)
    ledger.set_state(job, "failed", reason="x")
    _look(ledger, lang)
    row = _row(ledger, a["id"])
    # (the same episode again: its earlier try was the other line's, so it is not left out)
    assert (row["state"], row["line"], row["item_id"]) == (swap.QUEUED, text, item)


@LANGS
def test_a_press_as_the_old_lines_try_is_counted_is_never_lost_and_starts_with_no_tries(ledger, lang, monkeypatch):
    # why: no card came, so Connect counts the try: a line pressed between its look and that write was left behind
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, second = _line(lang, item, other)[0], _third(lang, item)[0]
    a = _press("card/make", lang, word, first)
    _look(ledger, lang)
    ledger.set_state(_row(ledger, a["id"])["job_id"], "failed", reason="x")
    real, pressed = swap._set, []

    def write(ledger_, swap_id, **values):
        if values.get("tried") and not pressed:
            pressed.append(_press("card/make", lang, word, second))
        real(ledger_, swap_id, **values)
    monkeypatch.setattr(swap, "_set", write)
    swap._finish(ledger, lang, _row(ledger, a["id"]), {"made": 0, "dropped": 0, "waits": 0})
    if not pressed:
        _press("card/make", lang, word, second)                     # (one write now: the press comes after it)
    row = _row(ledger, a["id"])
    assert (row["state"], row["line_id"], row["next_line"]) == (swap.ASKED, second, None)
    assert (row["tried"], row["why"], row["job_id"]) == (None, None, None)


@LANGS
def test_an_ask_no_line_could_make_starts_again_from_the_line_pressed(ledger, lang):
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, (second, text) = _line(lang, item, other)[0], _third(lang, item)
    a = _press("card/make", lang, word, first)
    swap._set(ledger, a["id"], state=swap.WAITS, why=swap.TRIED, tried=f"[{item}]", tried_at=9e12, tried_files=5)
    b = _press("card/make", lang, word, second)
    assert b["moved"] and b["id"] == a["id"]
    _look(ledger, lang)
    assert (_row(ledger, a["id"])["state"], _row(ledger, a["id"])["line"]) == (swap.QUEUED, text)


@LANGS
@pytest.mark.parametrize("ends", ["job", "waits"])
def test_a_press_at_the_moment_connect_picks_the_ask_up_is_never_written_over(ledger, lang, monkeypatch, ends):
    # why: Connect reads the ask, chooses, then writes its job: a press between the two must survive that write
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, (second, text) = _line(lang, item, other)[0], _third(lang, item)
    a = _press("card/make", lang, word, first)
    real, pressed = swap._resolve_line_id, []

    def resolve(steps, language, line_id, *rest, **k):
        got = real(steps, language, line_id, *rest, **k)
        if isinstance(steps, Steps) and not pressed:                # Connect's look, never the press's own
            pressed.append(1)
            _press("card/make", lang, word, second)
            return got if ends == "job" else None
        return got
    monkeypatch.setattr(swap, "_resolve_line_id", resolve)
    monkeypatch.setattr(swap, "choose_line", lambda *x, **k: None)
    _look(ledger, lang)
    row = _row(ledger, a["id"])
    assert pressed and (row["state"], row["line_id"], row["job_id"]) == (swap.ASKED, second, None)
    assert ledger.open_jobs(lang) == []                             # no job of the earlier line left behind
    _look(ledger, lang)
    assert (_row(ledger, a["id"])["state"], _row(ledger, a["id"])["line"]) == (swap.QUEUED, text)


@LANGS
def test_the_old_cards_own_line_is_refused_and_the_ask_stays_where_it_is(ledger, lang):
    word, old, other = CASES[lang]
    item = _library(lang)
    _connects_card(ledger, lang, item)
    second = _line(lang, item, other)[0]
    _press("swap/queue", lang, word, second)
    with pytest.raises(door.RouteError) as e:
        _press("swap/queue", lang, word, _line(lang, item, old)[0])
    assert e.value.message == door_routes.SAME and [m[0] for m in _marks(lang)] == [second]


@LANGS
def test_a_press_moves_a_review_flags_ask_too_and_its_line_is_marked(ledger, lang, monkeypatch):
    # why: a green flag's ask has no line of the page's; the learner's own press on one is the newer choice
    word, _old, other = CASES[lang]
    item = _library(lang)
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)
    flag = swap.make_card(lang, word, ledger=ledger, wake=False, by=swap.BY_SWAP, ref="e1")
    line = _line(lang, item, other)[0]
    got = _press("card/make", lang, word, line)
    row = _row(ledger, flag["id"])
    assert got["id"] == flag["id"] and got["moved"]
    assert (row["line_id"], row["by"], row["ref"]) == (line, swap.BY_SWAP, "e1") and len(_asks(ledger)) == 1
    assert [m[0] for m in _marks(lang)] == [line]


@LANGS
def test_a_press_as_the_words_other_ask_shares_the_card_just_made_is_kept(ledger, lang, monkeypatch):
    # why: two flags of one word share one card; a line pressed between the two writes was written over and lost
    word, _old, other = CASES[lang]
    item = _library(lang)
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)
    first, second = (swap.make_card(lang, word, ledger=ledger, wake=False, by=swap.BY_SWAP, ref=ref, line_id=at)["id"]
                     for ref, at in (("e1", _line(lang, item, other)[0]), ("e2", None)))
    _look(ledger, lang)
    row, line = _row(ledger, first), _third(lang, item)[0]
    assert (row["state"], _row(ledger, second)["state"]) == (swap.QUEUED, swap.ASKED)
    _make_the_job(ledger, row, note=950)
    pressed = []

    def made(language, ref, note):
        if not pressed:                                             # the first ask is made, the second not written yet
            pressed.append(_press("card/make", lang, word, line)["id"])
    monkeypatch.setattr(swap, "_queue_made", made)
    swap._finish(ledger, lang, row, {"made": 0, "dropped": 0, "waits": 0}, anki=Anki())
    assert pressed == [second]
    assert (_row(ledger, second)["state"], _row(ledger, second)["line_id"]) == (swap.ASKED, line)


@LANGS
def test_a_press_goes_to_the_ask_connect_has_a_job_for_when_a_word_has_two(ledger, lang, monkeypatch):
    # why: moved on the other one, the job goes on from the line the learner left and its card serves both
    word, _old, other = CASES[lang]
    item = _library(lang)
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)
    first = swap.make_card(lang, word, ledger=ledger, wake=False, ref="e1", line_id=_line(lang, item, other)[0])["id"]
    _look(ledger, lang)
    swap.make_card(lang, word, ledger=ledger, wake=False, ref="e2")
    got = _press("card/make", lang, word, _third(lang, item)[0])
    assert got["id"] == first and got["moved"] and _row(ledger, first)["next_line"]


@LANGS
def test_two_presses_at_one_moment_end_on_the_later_ones_line(ledger, lang, monkeypatch):
    # why: the second press looks before the first is written, so it meets the ask only inside its own write
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, second = _line(lang, item, other)[0], _third(lang, item)[0]
    a = _press("card/make", lang, word, first)
    monkeypatch.setattr(swap, "word_state", lambda *x, **k: None)
    b = swap.make_card(lang, word, ledger=ledger, wake=False, by=swap.BY_ADD_NOW, line_id=second, page_line=second,
                       open_ask=True)
    assert (b["id"], b["new"], b["moved"]) == (a["id"], False, True)
    assert [m[0] for m in _marks(lang)] == [second] and len(_asks(ledger)) == 1


def test_another_line_of_the_same_book_part_moves_the_ask(ledger, monkeypatch):
    # why: a book's lines share one id (its part's): only their text tells them apart
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)
    lines = [CASES["ja"][1], CASES["ja"][2]]
    a = swap.make_card("ja", "借りる", ledger=ledger, wake=False, by=swap.BY_ADD_NOW, line_id="b7", line=lines[0])
    assert not swap.move_ask(ledger, "ja", "借りる", "b7", lines[0])["moved"]
    assert swap.move_ask(ledger, "ja", "借りる", "b7", lines[1])["moved"]
    assert _row(ledger, a["id"])["line"] == lines[1]


@LANGS
def test_an_undo_too_late_for_anki_miner_asks_for_no_second_card(ledger, lang):
    # why: taken back a moment before the batch went: the card is made, and that is the end of it
    word, _old, other = CASES[lang]
    line = _line(lang, _library(lang), other)[0]
    a = _press("card/make", lang, word, line)
    _look(ledger, lang)
    assert _undo(lang, word, line)["undone"]
    _make_the_job(ledger, _row(ledger, a["id"]), note=950)
    _look(ledger, lang, _with_card(lang, 950, word))
    assert [(r["state"], r["new_note"]) for r in _asks(ledger)] == [(swap.MADE, 950)]


@LANGS
def test_a_press_as_connect_finds_the_word_already_has_a_card_is_kept(ledger, lang, monkeypatch):
    # why: the ask's own line is on a card made meanwhile, so it is closed as done: never over a newer press
    word, old, _other = CASES[lang]
    item = _library(lang)
    first, second = _line(lang, item, old)[0], _third(lang, item)[0]
    a = _press("card/make", lang, word, first)
    _connects_card(ledger, lang, item)
    real, pressed = swap._resolve_line_id, []

    def resolve(steps, *rest, **k):
        got = real(steps, *rest, **k)
        if isinstance(steps, Steps) and not pressed:
            pressed.append(1)
            swap.move_ask(ledger, lang, word, second, page_line=second)
        return got
    monkeypatch.setattr(swap, "_resolve_line_id", resolve)
    row = _row(ledger, a["id"])
    assert swap._carded_since(_steps(lang), ledger, lang, row, Anki(), {"made": 0}) is None and pressed
    assert (_row(ledger, a["id"])["state"], _row(ledger, a["id"])["line_id"]) == (swap.ASKED, second)


def test_an_ask_with_no_line_of_its_own_never_moves_the_one_the_learner_chose(ledger, monkeypatch):
    # why: the JLPT page's ⛏ asks for a card from any line (no line id): the chosen sentence stays
    word, _old, other = CASES["ja"]
    line = _line("ja", _library("ja"), other)[0]
    _press("card/make", "ja", word, line)
    got = swap.make_card("ja", word, ledger=ledger, wake=False, by=swap.BY_ADD_NOW, open_ask=True)
    assert not got["new"] and _asks(ledger)[0]["line_id"] == line


def test_a_ledger_from_before_reads_its_asks_back(ledger, monkeypatch):
    # why: the page reads the record before anything writes to it: a column not there yet is no error
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)
    swap.make_card("ja", "借りる", line_id="7:1000", ledger=ledger, wake=False, by=swap.BY_ADD_NOW, page_line="7:1000")
    ledger.conn.execute("ALTER TABLE swaps DROP COLUMN next_line")
    assert [a["line"] for a in swap.journey_asks("ja")] == ["7:1000"]
    swap.ensure(ledger)
    assert _asks(ledger)[0]["next_line"] is None and ledger_mod.SCHEMA


def _undo(lang, word, line_id):
    return journey_door.routes(journey_door.App())["card/make"]({"lang": lang, "word": word, "line_id": line_id,
                                                                "undo": True})


@LANGS
@pytest.mark.parametrize("when", ["asked", "queued", "waits"])
def test_undo_takes_an_ask_back_while_its_card_is_not_made(ledger, lang, when):
    # why: a card asked by mistake could only be undone after it was made; ✓, ⊘ and ✧ all have Undo at once
    word, _old, other = CASES[lang]
    line = _line(lang, _library(lang), other)[0]
    a = _press("card/make", lang, word, line)
    if when == "queued":
        _look(ledger, lang)
    if when == "waits":
        swap._set(ledger, a["id"], state=swap.WAITS, why=swap.TRIED)
    assert _undo(lang, word, line)["undone"]
    assert _marks(lang) == []                                       # gone from the page at once
    _look(ledger, lang)
    assert (_row(ledger, a["id"])["state"], _row(ledger, a["id"])["why"]) == (swap.DROPPED, swap.TAKEN_BACK)
    assert ledger.open_jobs(lang) == []
    again = _press("card/make", lang, word, line)                   # and the word can be asked again
    assert not again["already"] and [m[0] for m in _marks(lang)] == [line]


@LANGS
def test_a_line_pressed_after_an_undo_connect_has_not_read_yet_is_asked(ledger, lang):
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, (second, text) = _line(lang, item, other)[0], _third(lang, item)
    a = _press("card/make", lang, word, first)
    _look(ledger, lang)
    _undo(lang, word, first)
    b = _press("card/make", lang, word, second)
    _look(ledger, lang)
    assert _row(ledger, a["id"])["state"] == swap.DROPPED
    assert (_row(ledger, b["id"])["state"], _row(ledger, b["id"])["line"]) == (swap.QUEUED, text)


def test_undo_is_refused_once_its_card_is_being_made_after_a_move_or_for_a_review_flags_ask(ledger, monkeypatch):
    lang, (word, _old, other) = "ja", CASES["ja"]
    item = _library(lang)
    first, second = _line(lang, item, other)[0], _third(lang, item)[0]
    a = _press("card/make", lang, word, first)
    _press("card/make", lang, word, second)
    with pytest.raises(door.RouteError):
        _undo(lang, word, first)                                    # another window moved it: not this line's any more
    _look(ledger, lang)
    ledger.start_batch(_row(ledger, a["id"])["job_id"], 1, "run")
    with pytest.raises(door.RouteError) as e:
        _undo(lang, word, second)
    assert e.value.message == door_routes.TOO_LATE.format(door_routes.WAY_NEW) and _row(ledger, a["id"])["next_line"] is None
    swap._set(ledger, a["id"], state=swap.UNDONE)
    monkeypatch.setattr(swap, "word_state", lambda *x, **k: None)
    flag = swap.make_card(lang, word, ledger=ledger, wake=False, by=swap.BY_SWAP, ref="e1", line_id=first)
    with pytest.raises(door.RouteError):
        _undo(lang, word, first)
    assert _row(ledger, flag["id"])["state"] == swap.ASKED


@LANGS
@pytest.mark.parametrize("press_state", ["queued", "picking"])
def test_a_press_moved_or_taken_back_leaves_the_episodes_own_waiting_job_and_its_question(ledger, lang, press_state):
    # why: a press goes ahead of its episode's own waiting job (two open jobs of one item): letting the press's job go
    # dropped the episode's too, and none of its cards were ever made
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, (second, text) = _line(lang, item, other)[0], _third(lang, item)
    own = ledger.queue(lang, item, "user", None, store_id="s1")
    ledger.set_state(own, "waiting", reason="not timed")
    ledger.need(lang, "not-timed", "not timed", item_id=item, job_id=own)
    a = _press("card/make", lang, word, first)
    _look(ledger, lang)
    press = _row(ledger, a["id"])["job_id"]
    assert press is not None, "the press goes beside the episode's waiting job"
    ledger.set_state(press, press_state)
    _press("card/make", lang, word, second)
    _look(ledger, lang)
    row = _row(ledger, a["id"])
    assert [ledger.job_by_id(i)["state"] for i in (own, press)] == ["waiting", "dropped"]
    assert (row["state"], row["line"]) == (swap.QUEUED, text) and row["job_id"] not in (own, press)
    assert _undo(lang, word, second)["undone"]
    _look(ledger, lang)
    assert ledger.job_by_id(row["job_id"])["state"] == "dropped"
    assert [j["id"] for j in ledger.open_jobs(lang)] == [own]
    assert [n["say"] for n in ledger.needs(lang, listed=False)] == ["not timed"]


@LANGS
@pytest.mark.parametrize("chosen", ["another line", "the line asked"])
def test_an_ask_taken_back_stays_so_when_the_sentence_chosen_before_is_chosen_again(ledger, lang, chosen):
    # why: Connect had a job for it, so the Undo was only a note on the ask; the page then chooses the sentence lit before,
    # which was written over that note: "no card asked", and the card came anyway
    word, _old, other = CASES[lang]
    item = _library(lang)
    asked, another = _line(lang, item, other)[0], _third(lang, item)[0]
    lit = another if chosen == "another line" else asked
    a = _press("card/make", lang, word, asked)
    _look(ledger, lang)
    job = _row(ledger, a["id"])["job_id"]
    assert _undo(lang, word, asked)["undone"]
    assert _press("line/choose", lang, word, lit) == {"chosen": True, "moved": False, "after": False}
    assert swap.chosen(lang) == [{"word": word, "line": lit}] and _marks(lang) == []   # lit again, and asks nothing
    _look(ledger, lang)
    assert (_row(ledger, a["id"])["state"], _row(ledger, a["id"])["why"]) == (swap.DROPPED, swap.TAKEN_BACK)
    assert ledger.job_by_id(job)["state"] == "dropped" and ledger.open_jobs(lang) == [] and len(_asks(ledger)) == 1
    assert swap.chosen(lang) == [{"word": word, "line": lit}] and not swap.due(ledger, lang)


@LANGS
@pytest.mark.parametrize("line", ["the same", "another"])
def test_a_new_press_after_an_undo_is_a_new_ask_and_its_own_undo_holds(ledger, lang, line):
    # why: an ask brought back to life said "moved", and Undo of a moved ask is a press on the line before: a card again.
    # The sentence chosen in between is the press's now: left beside it, the card would be swapped to it once made
    word, _old, other = CASES[lang]
    item = _library(lang)
    first, second = _line(lang, item, other)[0], _third(lang, item)[0]
    pressed = first if line == "the same" else second
    _press("card/make", lang, word, first)
    _look(ledger, lang)
    _undo(lang, word, first)
    _press("line/choose", lang, word, second)
    b = _press("card/make", lang, word, pressed)
    assert (b["already"], b["moved"], b["after"]) == (False, False, False)
    assert swap.chosen(lang) == [] and [m[0] for m in _marks(lang)] == [pressed]
    _look(ledger, lang)
    assert (_row(ledger, b["id"])["state"], _row(ledger, b["id"])["line_id"]) == (swap.QUEUED, pressed)
    assert len(ledger.open_jobs(lang)) == 1                         # the job taken back is let go, this one's stands
    assert _undo(lang, word, pressed)["undone"]
    _press("line/choose", lang, word, second)
    _look(ledger, lang)
    assert {r["state"] for r in _asks(ledger)} == {swap.DROPPED} and ledger.open_jobs(lang) == []


@LANGS
def test_an_undo_in_connects_last_moment_before_anki_miner_still_holds(ledger, lang, tmp_path, monkeypatch):
    # why: Connect asks Anki a few things between its last look at the ask and the batch: an Undo then was answered "no
    # card asked" and the card was made. Once the batch is begun the Undo is refused, as before
    word, _old, other = CASES[lang]
    line = _line(lang, _library(lang), other)[0]
    a = _press("card/make", lang, word, line)
    _look(ledger, lang)
    job = ledger.job_by_id(_row(ledger, a["id"])["job_id"])
    steps = FakeSteps(str(tmp_path))
    ledger.set_state(job["id"], "mining", picked={
        "video": "ep.mkv", "subtitle": "ep.ass", "profile": "p1",
        "words": [{"word": word, "reading": "", "line_start": 1.0, "line_end": 2.0, "line_text": word}],
        "pairing": fit_check.version(steps.pairing(lang, job))})
    start = ledger.start_batch

    def undo_then_start(*args):
        assert _undo(lang, word, line)["undone"]
        start(*args)
        with pytest.raises(door.RouteError):
            _undo(lang, word, line)
    monkeypatch.setattr(ledger, "start_batch", undo_then_start)
    out = {"dropped": [], "done": [], "skipped": [], "failed": []}
    runner._job(steps, ledger, lang, ledger.job_by_id(job["id"]), None, {job["item_id"]}, out)
    assert out == {"dropped": [job["item_id"]], "done": [], "skipped": [], "failed": []}
    assert not [s for s in steps.log if s[0] == "mine"]
    assert ledger.job_by_id(job["id"])["state"] == "dropped"
    assert (_row(ledger, a["id"])["state"], _row(ledger, a["id"])["why"]) == (swap.DROPPED, swap.TAKEN_BACK)
