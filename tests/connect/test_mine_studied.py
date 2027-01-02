"""MINE-STUDIED (3.0.29): an episode marked pre-studied gets the cards of its new words by itself.

*Mine only episodes I've pre-studied* is on, and a learner goes through an episode in the journey: he wants its cards.
Until 3.0.29 the mark only let go a job that was already waiting for it. Two kinds of episode have none:

  * one Connect mined before, whose list has new words again: a list that grows names them once, for the episodes it
    could then, and never when he marks one;
  * one never mined that is below the episodes Connect mines by itself (it never had a job, or left that line and its
    job was dropped).

So he marked seven in an evening and got nothing. Now Connect's own look asks for each mark once (`level.ask_marked`).

What a wrong answer would cost: no cards for what he studied (the report); every episode he ever marked mined at once
after the update; a second card for a word; cards for words that joined after the mark, which he hasn't looked at;
cards from an episode he watched, took out of the order, or un-marked before its turn.

The suite's real subtitles in a store built from folders; real Japanese and Chinese words; no Anki, no network.
"""
import os

import pytest

from app import settings_manager
from app.cli import connect_verbs
from app.connect import inbox, level, library, runner
from app.connect.ledger import LEFT_TOP, LEVEL, MINE, SHOW, Ledger
from app.services import prestudied
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)
from tests.connect.test_top_up import WORDS, _made

ON = {"connect_prestudied_only": True}
LONG_AGO = "2026-01-02T03:04:05.000000Z"


@pytest.fixture(params=["ja", "zh"])
def lang(request):
    return request.param


@pytest.fixture
def evening(lang, monkeypatch):
    """Four episodes, the top two Connect's own to mine; the list and its words as the last Generate left them."""
    c.library(lang)
    with c.store(lang) as s:
        s.bookkeeping({"mine_line": 2}, copy_carries=True)
        order = [(i, os.path.basename(s.item(i)["rel_path"])) for i in library.ahead(s)]
    assert len(order) >= 4
    before, added = WORDS[lang]
    held = {"read": ("run-2", dict.fromkeys(sorted(before | added), 0), {
        name: sorted(w for w, _r in before | added) for _i, name in order})}
    monkeypatch.setattr(connect_verbs, "_read_list", lambda _lang: held["read"])
    monkeypatch.setattr(settings_manager, "load_settings", lambda *a, **k: dict(ON))
    monkeypatch.setattr(prestudied, "_kick", lambda: None)
    with Ledger() as ledger, ledger.transaction():      # the list moved on long ago: nothing is newly listed tonight
        ledger.record_list(lang, "run-2", before | added)
        ledger.record_marks(lang, {})                   # and Connect has looked at the marks before
    return [i for i, _name in order[:4]], sorted(before), sorted(added), held


def _look(lang, loaded=ON):
    with c.store(lang) as s:
        return connect_verbs._level(s, lang, dict(loaded))


def _mark(lang, item_id, on=True, why="end"):
    return prestudied.door_route({"lang": lang, "id": item_id, "on": on, "why": why if on else "press"})


def _jobs(lang, item_id=None):
    with Ledger() as ledger:
        return [ledger.job_by_id(j["id"]) for j in ledger.jobs(lang) if item_id in (None, j["item_id"])]


def _mined(lang, item_id, *carded):
    with c.store(lang) as s:
        s.receipt(item_id, "2026-12-09T08:19:34Z")
    _made(lang, item_id, *[w for w, _r in carded])


def _close(lang, item_id, state="done"):
    with Ledger() as ledger:
        for job in ledger.jobs(lang):
            if job["item_id"] == item_id:
                ledger.set_state(job["id"], state, reason=None)


# --- the two causes ----------------------------------------------------------------------------------------------- #

def test_an_episode_mined_before_gets_the_cards_of_its_new_words_when_it_is_marked(lang, evening):
    # cause 1: mined in December, three words joined its list since; the mark asks for those three, never for the
    # ones Connect made — whether the episode is among the ones it mines by itself or far below
    (top, _b, _c, low), before, added, _held = evening
    for item_id in (top, low):
        _mined(lang, item_id, *before)
        assert _mark(lang, item_id)["on"] is True
    _look(lang)
    for item_id in (top, low):
        (job,) = _jobs(lang, item_id)
        assert (job["kind"], job["source"], job["state"]) == (LEVEL, level.TOP_UP, "queued")
        assert sorted(job["words"]) == added and not job.get("asked_at"), "*Keep up to* still holds it"


def test_an_episode_never_mined_is_mined_when_it_is_marked_whatever_its_place(lang, evening):
    # cause 2: below the top two it never had a job, or had one dropped as it left them
    (_a, _b, never, dropped), _before, _added, _held = evening
    with Ledger() as ledger:
        with ledger.transaction():
            ledger.queue(lang, dropped, "user", 7, store_id="s")
        ledger.drop(lang, dropped, LEFT_TOP)
    for item_id in (never, dropped):
        _mark(lang, item_id)
    _look(lang)
    for item_id in (never, dropped):
        job = _jobs(lang, item_id)[-1] if item_id == never else next(
            j for j in _jobs(lang, item_id) if j["state"] == "queued")
        assert (job["kind"], job["source"], job["state"]) == (MINE, level.PRESTUDIED, "queued")
        assert inbox.keeps(job) and inbox.keeps(job, "left_mine_line"), "its place never drops it"
        assert not inbox.keeps(job, "removed") and not inbox.keeps(job, "finished")


# --- once a mark, and never the whole library ---------------------------------------------------------------------- #

def test_each_mark_is_asked_once_and_a_look_with_nothing_new_writes_nothing(lang, evening):
    (top, *_rest), before, _added, _held = evening
    _mined(lang, top, *before)
    _mark(lang, top)
    _look(lang)
    _close(lang, top)
    with Ledger() as ledger:
        kept, moves = ledger.marks_asked(lang), ledger.conn.execute("PRAGMA data_version").fetchone()
        _look(lang)
        assert ledger.conn.execute("PRAGMA data_version").fetchone() == moves, "an idle look writes nothing"
        assert ledger.marks_asked(lang) == kept and set(kept) == {top}
    assert len(_jobs(lang, top)) == 1, "never asked again and again for words Anki Miner can't make"


def test_the_first_look_after_the_update_asks_for_the_last_days_marks_only(lang, evening):
    # an old library: marks of a year ago stay as they are; the evening he reported gets its cards
    (old, _b, _c, new), before, added, _held = evening
    for item_id in (old, new):
        _mined(lang, item_id, *before)
        _mark(lang, item_id)
    with Ledger() as ledger, ledger.transaction():
        ledger.forget_marks(lang)                       # as an older Surasura left it
    with c.store(lang) as s, s._writing():
        s.conn.execute("UPDATE items SET prestudied_at = ? WHERE id = ?", (LONG_AGO, old))
    _look(lang)
    assert [j["item_id"] for j in _jobs(lang)] == [new] and sorted(_jobs(lang, new)[0]["words"]) == added
    _close(lang, new)
    _look(lang)
    assert len(_jobs(lang)) == 1, "the old one is never asked for later either"


def test_marks_made_while_the_switch_was_off_are_not_all_mined_when_it_comes_on(lang, evening):
    (old, *_rest), before, _added, _held = evening
    _mined(lang, old, *before)
    _mark(lang, old)
    with c.store(lang) as s, s._writing():
        s.conn.execute("UPDATE items SET prestudied_at = ? WHERE id = ?", (LONG_AGO, old))
    _look(lang, {})
    assert _jobs(lang) == [], "off: the mark asks Connect for nothing, as before"
    _look(lang)
    assert _jobs(lang) == []


def test_an_episode_marked_again_after_an_un_mark_is_asked_again(lang, evening):
    (_a, _b, low, *_rest), _before, _added, _held = evening
    _mark(lang, low, why="press")
    _look(lang)
    _close(lang, low, "dropped")
    _mark(lang, low, on=False)
    _look(lang)
    _mark(lang, low, why="press")
    _look(lang)
    assert [j["state"] for j in _jobs(lang, low)].count("queued") == 1


# --- what it never asks for ---------------------------------------------------------------------------------------- #

def test_words_that_joined_after_the_mark_wait_and_watched_or_left_out_episodes_get_none(lang, evening):
    (top, watched, out, low), before, added, _held = evening
    for item_id in (top, watched, out, low):
        _mined(lang, item_id, *before)
        _mark(lang, item_id)
    _made(lang, low, added[0][0])                       # a word carded from any episode is never made twice
    with c.store(lang) as s:
        s.record_prestudy(seed={top: before}, add={top: [added[1]]})
        with s._writing():
            s.conn.execute("UPDATE items SET watched = 1 WHERE id = ?", (watched,))
            s.conn.execute("UPDATE items SET in_learning_order = 0 WHERE id = ?", (out,))
    _look(lang)
    assert {j["item_id"]: sorted(j["words"]) for j in _jobs(lang)} == {top: [added[2]], low: added[1:]}


def test_an_episode_whose_job_is_under_way_keeps_its_mark_for_later(lang, evening):
    # a sentence's own job on the episode is open: its new words can't join it, so the mark is asked at a later look
    (top, *_rest), before, added, _held = evening
    _mined(lang, top, *before)
    with Ledger() as ledger, ledger.transaction():
        ledger.queue_level(lang, top, [added[0]], source=level.BEST, store_id="s")
    _mark(lang, top)
    _look(lang)
    assert [j["source"] for j in _jobs(lang, top)] == [level.BEST]
    _close(lang, top)
    _look(lang)
    assert [j["source"] for j in _jobs(lang, top) if j["state"] == "queued"] == [level.TOP_UP]


def test_a_waiting_job_of_a_marked_episode_is_no_longer_dropped_for_its_place(lang, evening):
    # its first mining already stood in line: marked, it stays though the episode leaves the top (a show's part too)
    (a, b, *_rest), _before, _added, _held = evening
    with Ledger() as ledger, ledger.transaction():
        ledger.queue(lang, a, "user", 7, store_id="s")
        ledger.queue(lang, b, "user", 7, store_id="s", kind=SHOW)
    _mark(lang, a)
    _mark(lang, b)
    _look(lang)
    jobs = _jobs(lang)
    assert len(jobs) == 2 and all(inbox.keeps(j, "left_mine_line", current=False) for j in jobs)


@pytest.mark.parametrize("why", ["its file is gone", "the first run waits for a yes"])
def test_a_mark_connect_cant_serve_yet_is_kept_for_a_later_look(lang, evening, monkeypatch, why):
    (_a, _b, low, *_rest), _before, _added, _held = evening
    _mark(lang, low)
    with monkeypatch.context() as m:
        if why == "its file is gone":
            with c.store(lang) as s, s._writing():
                s.conn.execute("UPDATE items SET availability = 'missing' WHERE id = ?", (low,))
        else:
            m.setattr(inbox, "first_run_waits", lambda *_a: True)
        _look(lang)
    assert _jobs(lang) == []
    with c.store(lang) as s, s._writing():
        s.conn.execute("UPDATE items SET availability = 'available' WHERE id = ?", (low,))
    _look(lang)
    assert [j["item_id"] for j in _jobs(lang)] == [low]


# --- a Generate writing the list ------------------------------------------------------------------------------------ #

def test_while_a_generate_writes_the_list_the_mark_waits_and_connect_looks_again(lang, evening, monkeypatch):
    # an evening of marks: a Generate runs at nearly every one. The mark is never used up, and the run stays for it
    from app import locks
    (top, _b, low, *_rest), before, added, held = evening
    _mined(lang, top, *before)
    _mark(lang, top)
    _mark(lang, low)
    read, held["read"] = held["read"], None
    steps = runner.Steps(dict(ON), live=False)
    with Ledger() as ledger:
        with locks.take("results", "a Generate"):
            assert runner._consume(steps, ledger, lang) is True, "looked at again, never left for the next start"
        assert [j["item_id"] for j in _jobs(lang)] == [low], "a first mining needs no list to be asked for"
        assert runner._consume(steps, ledger, lang) is False, "no list and no Generate: nothing to wait for"
        held["read"] = read
        assert runner._consume(steps, ledger, lang) is False
    assert sorted(_jobs(lang, top)[0]["words"]) == added


def test_the_switch_turned_while_connect_runs_reaches_its_next_look_at_the_marks(lang, evening):
    # why: Connect can run for hours (waiting at *Keep up to*). Its jobs asked the switch as it is now, its look at the
    # marks as it was when Connect started: an evening's marks asked for nothing; switched off, they went on asking
    (_a, _b, low, later), _before, _added, _held = evening
    for began, now, item_id, asked in (({}, ON, low, True), (ON, {}, later, False)):
        _mark(lang, item_id)
        steps = runner.Steps(dict(began), live=True)
        steps._settings = lambda _lang, now=now: dict(now)
        with Ledger() as ledger:
            steps.consume(lang, ledger)
        assert bool(_jobs(lang, item_id)) is asked


# --- its turn in the run ------------------------------------------------------------------------------------------- #

def _run(tmp_path, item_id, marked, line=()):
    from tests.connect.fake_steps import FakeSteps
    with Ledger(str(tmp_path / "run.sqlite")) as ledger:
        with ledger.transaction():
            ledger.queue("ja", item_id, level.PRESTUDIED, None, store_id="store-1")
        steps = FakeSteps(str(tmp_path), {"line": {"ja": list(line)}, "prestudied_only": True,
                                          "prestudied": [item_id] if marked else []})
        out = runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)["languages"]["ja"]
        return out, [e[1] for e in steps.log if e[0] == "mine"]


def test_its_turn_mines_it_below_the_line_and_an_un_mark_before_that_lets_it_go(tmp_path):
    out, mined = _run(tmp_path, 3, marked=True)
    assert out["done"] == [3] and mined == [3]
    for n, line in enumerate(((), (3,))):
        folder = tmp_path / str(n)
        folder.mkdir()
        out, mined = _run(folder, 3, marked=False, line=line)
        assert mined == []
        assert (out["waiting"] if line else out["dropped"]), "in the line it waits for a mark as any; below it, it goes"


# --- the evening, whole -------------------------------------------------------------------------------------------- #

def test_the_evening_of_marks_makes_every_card_once_and_a_second_run_none(lang, evening, tmp_path):
    # the report played again through the run itself: two episodes mined before (one in the line, one far below) and
    # one never mined, marked one after the other at the door; Connect's own look asks, its run mines, Anki holds each
    # new word once and no older card moved
    from tests.connect.fake_steps import FakeSteps
    (top, other, low, never), before, added, _held = evening
    for item_id, words in ((top, before), (low, before)):
        _mined(lang, item_id, *words)
    _made(lang, low, added[0][0])                       # one of its words has its card already
    for item_id in (top, low, never):
        _mark(lang, item_id)

    class Steps(FakeSteps):
        def consume(self, language, ledger):
            return runner.Steps.consume(self, language, ledger)

        def store_id(self, _lang):
            with c.store(lang) as s:
                return library.store_id(s)
    plan = {"line": {lang: [top, other]}, "prestudied_only": True, "prestudied": [top, low, never],
            "words": {str(never): [("夜市", "ヤイチ")]}}
    for run in range(2):
        steps = Steps(str(tmp_path), plan)
        steps.loaded = dict(ON)
        with Ledger() as ledger:
            out = runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)["languages"][lang]
        assert sorted(out["done"]) == (sorted([top, low, never]) if run == 0 else []), out
        cards = steps.anki.words()
        assert sorted(set(cards)) == sorted({w for w, _r in added[1:]} | {"夜市"}) and len(cards) == len(set(cards))
    assert all(j["item_id"] != other for j in _jobs(lang)), "the one not marked gets nothing"
