"""ANKI-PROFILE: cards go to the Anki profile the learner chooses, and nothing of the profile they leave is read as
deleted in the new one.

What a wrong answer would cost: every card made in the first profile taken for one the learner deleted (its word never
made again, *Needs you* asking why for each), and every word known from the first profile's cards taken back — the next
list then holds words the learner has known for years. A card in the wrong profile is worse than a wait, so nothing here
ever moves by itself.

Real words of tests/Test Resources/<lang>; profile names as learners type them. Anki is a stand-in in-process.
"""
import json
import re

import pytest

from app import anki_connect, anki_sync
from app.connect import anki_session, library, runner, setup
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)
from tests.connect.test_level import _line, _mine
from tests.test_anki_sync import _known_path, _sync
from tests.test_known_follow import MarkedCollection

FIRST, SECOND = "User 1", "日本語 2"
A_NOTES = {"眼鏡": 1700000000041, "老婆": 1700000000042, "冒険": 1700000000043}     # made in the first profile
B_NOTE = 1790000000001                                                          # made in the second
WORDS = {"ja": [("友達", "私は昨日駅で友達に会いました。"), ("本", "彼は本を読んでいる。")],
         "zh": [("书", "我昨天在商店买了一本书。"), ("朋友", "他是我的朋友。")]}


class TwoProfiles:
    """`find_notes("nid:…")` as Anki answers it: the notes of the profile open now."""

    def __init__(self, **notes):
        self.notes, self.open = {FIRST: set(), SECOND: set()}, FIRST
        self.notes[FIRST] |= set(notes.get("first", ()))
        self.notes[SECOND] |= set(notes.get("second", ()))

    def find_notes(self, query):
        assert query.startswith("nid:"), query
        return [n for n in map(int, query[len("nid:"):].split(",")) if n in self.notes[self.open]]


def _switch(name):
    setup.write_record(dict(setup.read_record(), anki_profile=name, anki_profile_at=setup._now()))


def _look(anki):
    steps = runner.Steps({"connect_enabled": True})
    steps._anki = lambda: anki
    return steps.notes_gone("ja")


@pytest.fixture
def made(monkeypatch):
    """Three cards made in the first profile, one look taken there; `waiting` as the real one answers it."""
    monkeypatch.delenv("SURASURA_NO_ANKI_SYNC", raising=False)
    anki = TwoProfiles(first=A_NOTES.values())
    monkeypatch.setattr(anki_session, "waiting", lambda url, settings: None if anki.open == setup.anki_profile()
                        else anki_session.OTHER_PROFILE.format(setup.anki_profile(), anki.open))
    _switch(FIRST)
    (a, _fa), _b, _d = _line()
    _mine(a)
    with c.store() as s:
        library.record_batch(s, a, {w: [n] for w, n in A_NOTES.items()}, "2026-10-29T17:49:00Z", batch="1")
    assert _look(anki) == []
    return a, anki


def _cards(item):
    with c.store() as s:
        return set(s.cards_of([item])[item])


def test_cards_left_in_the_first_profile_are_never_read_as_deleted_in_the_second(made):
    a, anki = made
    anki.open = SECOND
    _switch(SECOND)
    with c.store() as s:                                    # ... and one card is made there already
        library.record_batch(s, a, {"準備": [B_NOTE]}, "2026-12-26T12:00:00Z", batch="2")
    anki.notes[SECOND].add(B_NOTE)
    assert _look(anki) == []
    assert _cards(a) == set(A_NOTES.values()) | {B_NOTE}, "their words keep their cards"
    assert _look(anki) == [], "nor at any later look"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_words_known_from_the_first_profile_stay_known_when_another_one_is_open(language):
    first, second = MarkedCollection(), MarkedCollection()
    for col, name in ((first, FIRST), (second, SECOND)):
        real = col._answer
        col._answer = lambda p, real=real, name=name: ({"result": name, "error": None}
                                                       if p["action"] == "getActiveProfile" else real(p))
    for word, sentence in WORDS[language]:
        first.card(word, sentence)
    fields = ["Expression", "Sentence"]
    assert _sync(first, fields=fields, language=language).total_known >= 2
    before = open(_known_path(language), encoding="utf-8").read()
    result = _sync(second, fields=fields, language=language)
    assert result.error is None and result.withdrawn == 0
    assert open(_known_path(language), encoding="utf-8").read() == before, "not one row taken back"


def test_a_card_deleted_in_the_new_profile_is_still_noticed_there(made):
    # why: keeping the first profile's cards apart must not end the look: a card made in B and deleted in B is a delete
    a, anki = made
    anki.open = SECOND
    _switch(SECOND)
    with c.store() as s:
        library.record_batch(s, a, {"準備": [B_NOTE]}, "2026-12-26T12:00:00Z", batch="2")
    anki.notes[SECOND].add(B_NOTE)
    assert _look(anki) == []
    anki.notes[SECOND].discard(B_NOTE)
    assert _look(anki) == [B_NOTE]
    assert _cards(a) == set(A_NOTES.values())


def test_back_in_the_first_profile_its_cards_are_looked_after_again(made):
    a, anki = made
    anki.open = SECOND
    _switch(SECOND)
    assert _look(anki) == []
    anki.open = FIRST
    _switch(FIRST)
    assert _look(anki) == []
    anki.notes[FIRST].discard(A_NOTES["眼鏡"])
    assert _look(anki) == [A_NOTES["眼鏡"]], "deleted here, by the learner: seen"
    assert _cards(a) == {A_NOTES["老婆"], A_NOTES["冒険"]}


def test_a_profile_changed_before_this_version_is_told_by_the_cards_connect_made_before_it(made, monkeypatch):
    # why: `surasura-cli setup --use-anki-profile` was there in 3.0.28, with nothing kept about the profile left
    from app.connect.ledger import Ledger
    a, anki = made
    with Ledger() as ledger:
        ledger.conn.execute("DELETE FROM meta WHERE key LIKE 'notes_elsewhere:%'")
        ledger.conn.execute("INSERT INTO outcomes (job_id, word, reading, outcome, note_id, attempt) VALUES "
                            "(1, '眼鏡', 'メガネ', 'made', ?, 1)", (A_NOTES["眼鏡"],))
    anki.open = SECOND
    _switch(SECOND)
    assert _look(anki) == [] and _cards(a) == set(A_NOTES.values())


def test_the_learners_own_deleted_cards_older_than_connect_are_still_noticed_at_the_first_look(made):
    # why: the first look of this version must not take a day's deletes for another profile's cards
    from app.connect.ledger import Ledger
    a, anki = made
    with Ledger() as ledger:                    # Connect made no card before it began in this profile
        ledger.conn.execute("DELETE FROM meta WHERE key LIKE 'notes_elsewhere:%'")
    anki.notes[FIRST].discard(A_NOTES["老婆"])
    assert _look(anki) == [A_NOTES["老婆"]]


def test_a_profile_chosen_while_anki_was_answering_marks_nothing(made):
    # why: the notes were looked for in A, the press came before the answer was used: A's answer says nothing about B
    a, anki = made
    real = anki.find_notes

    def answered_as_the_learner_pressed(query):
        found = real(query)
        anki.open = SECOND
        _switch(SECOND)
        return found[:1]
    anki.find_notes = answered_as_the_learner_pressed
    assert _look(anki) == []
    anki.find_notes = real
    assert _look(anki) == [] and _cards(a) == set(A_NOTES.values())


def test_a_card_deleted_after_its_words_profile_came_back_still_takes_its_row_back():
    # why: the guard is for another profile's collection alone; in the same one a deleted card's rows go, as before
    col = MarkedCollection()
    real = col._answer
    col._answer = lambda p: {"result": FIRST, "error": None} if p["action"] == "getActiveProfile" else real(p)
    note = col.card(*WORDS["ja"][0])
    col.card(*WORDS["ja"][1])
    fields = ["Expression", "Sentence"]
    _sync(col, fields=fields)
    asked = col.actions.count("getActiveProfile")
    _sync(col, fields=fields)
    assert col.actions.count("getActiveProfile") == asked, "nothing gone: a sync asks for the profile no more"
    col.notes = [n for n in col.notes if n["noteId"] != note]
    assert _sync(col, fields=fields).withdrawn >= 1


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("moved", [True, False], ids=["another profile open", "the same one"])
def test_the_first_sync_after_an_update_knows_whose_cards_the_rows_are(language, moved):
    # why: an earlier version kept no profile with its rows; updating while another one is open must take none back,
    # and updating as ever must still notice the card deleted since
    from app.anki_sync import _read_state, _save_state
    cols = {}
    for name in (FIRST, SECOND):
        col = cols[name] = MarkedCollection()
        col._answer = lambda p, real=col._answer, name=name: ({"result": name, "error": None}
                                                              if p["action"] == "getActiveProfile" else real(p))
    notes = [cols[FIRST].card(word, sentence) for word, sentence in WORDS[language]]
    there = cols[SECOND].card(*(("準備", "準備はいいですか。") if language == "ja" else ("准备", "准备好了吗？")))
    cols[SECOND].note(there)["noteId"] = B_NOTE                 # (Anki's ids are the moment a card was made)
    fields = ["Expression", "Sentence"]
    _sync(cols[FIRST], fields=fields, language=language)
    state = _read_state(language, quarantine=False)
    state.pop("profile")
    _save_state(language, state)
    if not moved:
        cols[FIRST].notes = [n for n in cols[FIRST].notes if n["noteId"] != notes[0]]
    result = _sync(cols[SECOND if moved else FIRST], fields=fields, language=language)
    assert result.error is None and (result.withdrawn == 0 if moved else result.withdrawn >= 1)
    assert _sync(cols[SECOND if moved else FIRST], fields=fields, language=language).withdrawn == 0


def test_anki_gone_between_the_two_questions_takes_nothing_back():
    # why: a profile being switched closes the collection; "no such note" just before it says nothing about a delete
    col = MarkedCollection()
    real, says = col._answer, [FIRST]

    def answer(p):
        if p["action"] == "getActiveProfile":
            return {"result": says[0], "error": None if says[0] else "a collection operation is active"}
        return real(p)
    col._answer = answer
    note = col.card(*WORDS["ja"][0])
    col.card(*WORDS["ja"][1])
    fields = ["Expression", "Sentence"]
    _sync(col, fields=fields)
    col.notes = [n for n in col.notes if n["noteId"] != note]
    says[0] = None
    assert _sync(col, fields=fields).withdrawn == 0
    says[0] = FIRST
    assert _sync(col, fields=fields).withdrawn >= 1, "asked again at the next sync"


# --- the press ------------------------------------------------------------------------------------------------------ #
@pytest.fixture
def anki(monkeypatch, fake_miner):
    from tests.connect.test_setup import StandInAnki, _settings, _synced_once
    from tests.connect.fake_anki_miner import FEATURES_37
    from app.connect import kick
    fake_miner.plan(app="3.7.0", features=FEATURES_37, profiles=[{"id": "p-main", "name": "メイン", "active": True}])
    _synced_once()
    stand_in = StandInAnki(monkeypatch, profile=FIRST)
    stand_in.settings, stand_in.kicked = _settings(fake_miner), []
    stand_in.decks = ["日本語::Mining", "中文::挖掘"]
    monkeypatch.setattr(anki_connect, "deck_names", lambda url, timeout=30: list(stand_in.decks))
    monkeypatch.setattr(kick, "kick", lambda settings, videos=False: stand_in.kicked.append(setup.anki_profile()))
    setup.checks(stand_in.settings, "ja")
    assert setup.anki_profile() == FIRST
    return stand_in


def test_use_profile_moves_connect_there_and_wakes_it(anki):
    anki.profile = SECOND
    got = setup.use_profile(anki.settings, "ja", SECOND)
    assert got["ok"] and got["profile"] == SECOND and got["missing_decks"] == [] and got["miner"] is None
    assert anki.kicked == [SECOND], "Connect woken once the new profile is written, so the waiting episodes go on"
    assert setup.profiles_before() == [FIRST]
    assert {a for a, _ in anki.asked} <= {"probe", "getActiveProfile"}, "nothing in any profile is written"


def test_use_profile_says_which_decks_the_new_profile_lacks_in_each_language(anki):
    anki.profile, anki.decks = SECOND, ["中文::挖掘", "Default"]
    assert setup.use_profile(anki.settings, "zh", SECOND)["missing_decks"] == ["日本語::Mining"]


@pytest.mark.parametrize("now, open_, says", [("DevTest", True, "“日本語 2” isn't open"), (FIRST, True, "“日本語 2” isn't open"),
                                              (SECOND, False, "Anki isn't open")])
def test_use_profile_never_takes_another_profile_than_the_one_the_button_named(anki, now, open_, says):
    # why: a card in the wrong profile is worse than a wait; the learner may have switched again before pressing
    anki.profile, anki.open = now, open_
    got = setup.use_profile(anki.settings, "ja", SECOND)
    assert not got["ok"] and says in got["say"]
    assert setup.anki_profile() == FIRST and setup.profiles_before() == []
    assert anki.kicked == ([FIRST] if open_ else []), "Connect looks again, so the line names the one open now"


def test_a_look_never_chooses_a_profile_without_the_learners_decks(anki):
    # why: opening Settings runs these checks; whichever profile is open then is nobody's choice
    record = setup.read_record()
    record.pop("anki_profile")
    setup.write_record(record)
    anki.profile, anki.decks = SECOND, ["Default"]
    check = next(k for k in setup.checks(anki.settings, "ja")["checks"] if k["id"] == "anki_profile")
    assert setup.anki_profile() is None and check["state"] == "waiting" and "hasn't the decks you chose" in check["say"]
    assert setup.use_profile(anki.settings, "ja", SECOND)["ok"] and setup.anki_profile() == SECOND, "the press does"


def test_switching_back_and_forth_keeps_each_name_left_once_and_the_same_one_pressed_again_changes_nothing(anki):
    for name in (SECOND, FIRST, SECOND):
        anki.profile = name
        assert setup.use_profile(anki.settings, "ja", name)["ok"]
    assert setup.profiles_before() == [FIRST]
    at = setup.read_record()["anki_profile_at"]
    record = dict(setup.read_record(), anki_profile_at="2026-01-01T00:00:00")
    setup.write_record(record)
    assert setup.use_profile(anki.settings, "ja", SECOND)["ok"] and at
    assert setup.read_record()["anki_profile_at"] == "2026-01-01T00:00:00", "since when it works there: kept"


def test_the_names_left_are_scrubbed_from_a_report(anki, monkeypatch):
    from app import scrub
    anki.profile = SECOND
    record = dict(setup.read_record(), anki_profile="家族")
    setup.write_record(record)
    setup.use_profile(anki.settings, "ja", SECOND)
    assert {"家族", SECOND} <= set(scrub._profiles())


def test_a_wait_for_another_profile_is_read_back_as_its_two_names():
    for mine, open_now in ((FIRST, SECOND), ("家族", '中文 "学习"')):
        assert anki_session.other_profile(anki_session.OTHER_PROFILE.format(mine, open_now)) == (mine, open_now)
    for other in (anki_session.CLOSED, anki_session.NO_PROFILE_YET, None, ""):
        assert anki_session.other_profile(other) is None


# --- the wait's line ------------------------------------------------------------------------------------------------ #
def _entries(*reasons, **connect):
    from app.services import needs
    jobs = [{"item": 100 + n, "job": n, "state": "waiting", "reason": r, "kind": "mine"} for n, r in enumerate(reasons)]
    rec = dict({"jobs": jobs, "needs": [], "gaps": []}, **connect)
    return [e for e in needs.entries(None, connect=rec, cards_on=True) if e.kind == needs.ANKI_WAIT]


def test_the_waits_go_everywhere_once_the_other_profile_is_chosen():
    # why: one press answers every waiting episode; its row, the strip and the line must not keep the profile left
    from app.connect import status
    from app.connect.ledger import Ledger
    wait, closed = anki_session.OTHER_PROFILE.format(FIRST, SECOND), anki_session.CLOSED
    items = _line()
    with Ledger() as ledger:
        for (item, _file), reason in zip(items, (wait, wait, closed)):
            ledger.set_state(ledger.queue("ja", item, "hato", None, store_id="s"), "waiting", reason=reason)

    def reasons():
        rec = status.language_record(status.read(["ja"]), "ja")
        return [j["reason"] for j in rec["jobs"]], rec["line"]
    _switch(FIRST)
    got, line = reasons()
    assert got == [wait, wait, closed] and line == wait
    _switch(SECOND)
    got, line = reasons()
    assert got == [None, None, closed], "another wait stays"
    assert FIRST not in line
    entry, = _entries(wait, wait)
    assert entry.actions == ("use_profile",) and entry.data["use_profile"] == SECOND


def test_undo_of_a_batch_made_in_the_profile_left_says_so_and_never_that_you_deleted_it(made):
    from app.connect import undo
    from app.connect.ledger import Ledger
    a, anki = made
    anki.open = SECOND
    setup.write_record(dict(setup.read_record(), anki_profile=SECOND, anki_profiles_before=[FIRST]))
    assert _look(anki) == []

    class Notes:
        def notes(self, ids):
            return [{} for _ in ids]
    with Ledger() as ledger:
        ledger.conn.execute("INSERT INTO jobs (language, item_id, state, created_at, updated_at) VALUES "
                            "('ja', ?, 'done', '2026-10-29T17:49:00Z', '2026-10-29T17:49:00Z')", (a,))
        job, = [j for j in ledger.jobs("ja") if j["item_id"] == a]
        ledger.conn.execute("INSERT OR REPLACE INTO outcomes (job_id, word, reading, outcome, note_id, attempt) VALUES "
                            "(?, '眼鏡', 'メガネ', 'made', ?, 1)", (job["id"], A_NOTES["眼鏡"]))
        with pytest.raises(undo.Refused) as said:
            undo.plan(Notes(), ledger, job["id"])
    assert "User 1" in said.value.say and "another Anki profile" in said.value.say
