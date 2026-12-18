"""SWAP-ASK (Sonic 2026-12-08), retired by SWAP-KEEP (Sonic 2026-12-17): *Cards Surasura didn't make*
(`swap_not_ours`) alone decides a Swap on a card Surasura didn't make — ⏸ a new card, theirs suspended, or ✎ the same
card, new sentence (only in the note type Connect's cards are made in: the writer names its fields by that type,
AM-FIX's own rule; otherwise ⏸, said once). What SWAP-ASK left in a learner's ledger still reads right: an answer given
on its card (same / new) is honoured, and a swap still held for an answer is decided by the setting at its next look.
And: several swaps stopped by one cause are ONE *Needs you* card naming how many, dismissed and seen together, the count
falling as each one's cause clears.

What a wrong answer would cost: a learner's old card replaced by a new one with no reviews, a card rewritten in a note
type whose fields Surasura can't name, a swap stranded behind a question no card asks any more, or one failure shown as
a pile of cards. Real Japanese and Chinese lines (the simple Swap's CASES, tests/Test Resources); the ledger is real;
Anki is the full Swap's fake.
"""
import pytest

from app import settings_manager, settings_placement
from app.connect import ledger as ledger_mod, status, swap
from app.connect.ledger import SWAP
from app.services import needs as service
from tests.connect.test_full_swap import (MAPPING, Anki, _card, _flag, _job_made, _rendered, _to_job,  # noqa: F401
                                          _value)
from tests.connect.test_kantan_sl_swap import CASES, Steps, _row, ledger  # noqa: F401

NOT_OURS = swap.not_ours            # the real reader (tests below hand it the learner's settings)


def _ours(anki, ledger, lang, note=800, model="Lapis"):
    """A card Connect made earlier, of another word: the note type Connect's cards are made in (`model`)."""
    anki.add(note, "surasura::connect::x-0", "別", 1)
    anki.notes_[note]["modelName"] = model
    job = ledger.queue(lang, 2, "user", None, store_id="s1")
    ledger.end_batch(job, 1, "done", [{"word": "別", "reading": "", "outcome": "made", "note_id": note,
                                       "sentence": "別の文です。"}], deck=MAPPING.deck)
    ledger.set_state(job, "done")
    return anki


def _swap_jobs(ledger):
    return ledger.conn.execute("SELECT COUNT(*) FROM jobs WHERE kind = ?", (SWAP,)).fetchone()[0]


def _setting(monkeypatch, value):
    monkeypatch.setattr(swap, "not_ours", lambda settings=None: NOT_OURS(
        {swap.NOT_OURS: value} if settings is None else settings))


def _held(ledger, lang, anki, monkeypatch, answer):
    """The loop's green read into an ask that SWAP-ASK held, with `answer` on record (what a ledger from before the
    retire holds: still waiting — ASK / ONLY_NEW — or answered on its card, not made yet — SAME / NEW)."""
    start = swap._start
    monkeypatch.setattr(swap, "_start", lambda *a, **k: None)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    monkeypatch.setattr(swap, "_start", start)
    swap._set(ledger, row["id"], state=swap.ASKED, answer=answer)
    return _row(ledger, row["id"])


# --------------------------------------------------------------------------- #
# What SWAP-ASK left: a held swap goes on, an answer given is honoured
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("value, kind, why", [("suspend", swap.NEW_CARD, swap.NOT_CONNECTS), ("same", swap.IN_PLACE, None)])
def test_a_swap_held_for_the_retired_ask_is_made_under_the_setting_at_the_next_look(ledger, lang, monkeypatch, value,
                                                                                  kind, why):
    _setting(monkeypatch, value)
    anki = _ours(_card(Anki(), lang), ledger, lang)
    row = _held(ledger, lang, anki, monkeypatch, swap.ASK)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    row = _row(ledger, row["id"])
    assert (row["state"], row["kind"], row["kind_why"], row["answer"]) == (swap.QUEUED, kind, why, None)
    assert swap.status_of(ledger.conn, lang)["pairs"] == [] and _swap_jobs(ledger) == 1


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_answered_same_card_the_old_card_gets_its_new_sentence_in_place_keeps_its_reviews_and_undo_puts_it_back(
        ledger, lang, tmp_path, monkeypatch):
    # Why: an answer the learner gave on SWAP-ASK's card before it was retired is theirs: ✎, though the setting is ⏸
    _setting(monkeypatch, swap.SUSPEND)
    word, old, other = CASES[lang]
    anki = _ours(_card(Anki(), lang), ledger, lang)
    row = _held(ledger, lang, anki, monkeypatch, swap.SAME)
    before = dict(anki.cards_[9000])
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    row = _row(ledger, row["id"])
    assert (row["state"], row["kind"], row["kind_why"], row["answer"]) == (swap.QUEUED, swap.IN_PLACE, None, swap.SAME)
    assert swap.in_place_row(ledger, row["job_id"])["id"] == row["id"]
    kind, note = swap.write_in_place(anki, ledger, row, _rendered(tmp_path, lang), MAPPING, str(tmp_path / "kept"))
    assert (kind, note) == (swap.IN_PLACE, 900)
    assert _value(anki, "Sentence") == other.replace(word, f"<b>{word}</b>") and _value(anki, "Word") == word
    _job_made(ledger, swap.in_place_row(ledger, row["job_id"]), 900)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert (_row(ledger, row["id"])["state"], _row(ledger, row["id"])["new_note"]) == (swap.MADE, 900)
    card = anki.cards_[9000]                                            # the tester's case: the reviews stay
    assert {k: card[k] for k in ("reps", "ivl", "due", "lapses")} == {k: before[k] for k in ("reps", "ivl", "due",
                                                                                              "lapses")}
    assert swap.undo(anki, ledger, lang, row["id"])["undone"] is True
    assert _value(anki, "Sentence") == old.replace(word, f"<b>{word}</b>")


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_answered_a_new_card_it_is_the_simple_swap_as_before_said_once(ledger, lang, monkeypatch):
    _setting(monkeypatch, swap.SAME)
    anki = _ours(_card(Anki(), lang), ledger, lang)
    row = _held(ledger, lang, anki, monkeypatch, swap.NEW)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    row = _row(ledger, row["id"])
    assert (row["state"], row["kind"], row["kind_why"]) == (swap.QUEUED, swap.NEW_CARD, swap.NOT_CONNECTS)
    assert swap.in_place_row(ledger, row["job_id"]) is None and _swap_jobs(ledger) == 1


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_held_swap_that_waited_for_a_line_is_made_once_it_has_one(ledger, lang, monkeypatch):
    # why (review, SWAP-ASK s2): a held swap with no line left waits; the next look with a new file makes it — never
    # skipped for good behind its old question
    word, _old, other = CASES[lang]
    _setting(monkeypatch, swap.SUSPEND)
    anki = _ours(_card(Anki(), lang), ledger, lang)
    row = _held(ledger, lang, anki, monkeypatch, swap.ASK)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: None)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert _row(ledger, row["id"])["state"] == swap.WAITS
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: (7, other))
    swap.look(Steps(), ledger, lang, anki=anki, files=6)                # a new file: the wait is looked at again
    row = _row(ledger, row["id"])
    assert (row["state"], row["kind"], row["answer"]) == (swap.QUEUED, swap.NEW_CARD, None)


# --------------------------------------------------------------------------- #
# The learner's setting: *Cards Surasura didn't make*
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("value, kind, why", [("same", swap.IN_PLACE, None), ("suspend", swap.NEW_CARD, swap.NOT_CONNECTS),
                                              ("new", swap.NEW_CARD, swap.NOT_CONNECTS),
                                              ("ask", swap.NEW_CARD, swap.NOT_CONNECTS)])
def test_the_setting_answers_and_nothing_is_ever_held(ledger, monkeypatch, value, kind, why):
    _setting(monkeypatch, value)
    anki = _ours(_card(Anki(), "ja"), ledger, "ja")
    _entry, row = _to_job(ledger, "ja", anki, monkeypatch)
    assert (row["state"], row["kind"], row["kind_why"], row["answer"]) == (swap.QUEUED, kind, why, None)


def test_the_setting_reads_suspend_by_default_and_anything_else_as_suspend():
    # SWAP-KEEP (Sonic 12-17): ⏸ the default; SWAP-ASK's "new" was always ⏸ (SWAP-GREEN c); its "ask" is retired
    assert settings_manager.DEFAULT_SETTINGS[swap.NOT_OURS] == swap.SUSPEND == NOT_OURS({})
    assert NOT_OURS({swap.NOT_OURS: "same"}) == swap.SAME and NOT_OURS({swap.NOT_OURS: "new"}) == swap.SUSPEND
    assert NOT_OURS({swap.NOT_OURS: "ask"}) == swap.SUSPEND and swap.ASK not in swap.NOT_OURS_CHOICES
    assert NOT_OURS({swap.NOT_OURS: True}) == NOT_OURS({swap.NOT_OURS: "yes"}) == swap.SUSPEND
    # how a card is written, never what a run counts: no signature, no Generate
    assert settings_placement.PLACED[swap.NOT_OURS] == "neither"


def test_with_a_new_card_for_every_swap_the_setting_is_never_read(ledger, monkeypatch):
    # *Swap gives: A new card* — every swap is a new card already
    monkeypatch.setattr(swap, "in_place_on", lambda settings=None: False)
    _setting(monkeypatch, swap.SAME)
    anki = _ours(_card(Anki(), "ja"), ledger, "ja")
    _entry, row = _to_job(ledger, "ja", anki, monkeypatch)
    assert (row["state"], row["kind"], row["answer"]) == (swap.QUEUED, swap.NEW_CARD, None)


# --------------------------------------------------------------------------- #
# The note type: ✎ only where the writer can name the fields
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_card_of_another_note_type_gets_a_new_card_under_edit_it_said_once(ledger, lang, monkeypatch):
    _setting(monkeypatch, swap.SAME)
    anki = _ours(_card(Anki(), lang), ledger, lang)
    anki.notes_[900]["modelName"] = "Japanese (my own)"               # another tool's note type
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    assert (row["state"], row["kind"], row["kind_why"]) == (swap.QUEUED, swap.NEW_CARD, swap.NOT_FITS)
    assert service._swap_why(swap.NOT_FITS) == "swapped_why_not_fits"


def test_with_no_card_connect_made_yet_the_write_refuses_another_note_type(ledger, tmp_path, monkeypatch):
    # Why: before Connect's first card the note type can't be read from Anki here; the write holds the rule itself
    _setting(monkeypatch, swap.SAME)
    anki = _card(Anki(), "ja")
    anki.notes_[900]["modelName"] = "Japanese (my own)"
    _entry, row = _to_job(ledger, "ja", anki, monkeypatch)
    assert row["kind"] == swap.IN_PLACE
    sentence = _value(anki, "Sentence")
    got = swap.write_in_place(anki, ledger, row, _rendered(tmp_path, "ja"), MAPPING, str(tmp_path / "kept"))
    assert got == (swap.NEW_CARD, swap.NOT_FITS) and _value(anki, "Sentence") == sentence
    assert not any(op[0] in ("update", "store") for op in anki.log)


# --------------------------------------------------------------------------- #
# One *Needs you* card per cause
# --------------------------------------------------------------------------- #
SAY = "Surasura stopped on an error while making an episode's cards (TypeError): expected str, not NoneType"


def _need(i, say=SAY, swap_=True, kind="error", seen=None):
    return {"id": i, "kind": kind, "say": say, "item": 100 + i, "at": f"2026-12-08T10:0{i}:00Z", "seen_at": seen,
            "swap": swap_}


def test_several_swaps_stopped_by_one_cause_are_one_card_naming_how_many():
    connect = {"needs": [_need(3), _need(2, seen="x"), _need(1), _need(4, say="another error"),
                         _need(5, swap_=False)]}
    got = [e for e in service.entries(None, connect=connect) if (e.data or {}).get("connect")]
    folded = next(e for e in got if e.data.get("need_ids"))
    assert folded.title == f"3 swaps stopped: {SAY}" and folded.data["need_ids"] == (3, 2, 1)
    assert folded.unseen and folded.data["need_id"] == 3 and "dismiss" in folded.actions
    # another cause, and a mining job's failure with the same words, stay their own cards
    assert [e.title for e in got if not e.data.get("need_ids")] == ["another error", SAY]
    # each one's cause cleared: the count falls; the last one left is its own card again
    two = [e for e in service.entries(None, connect={"needs": [_need(3), _need(1)]}) if e.data.get("connect")]
    assert [e.title for e in two] == [f"2 swaps stopped: {SAY}"]
    one = [e for e in service.entries(None, connect={"needs": [_need(1)]}) if e.data.get("connect")]
    assert [e.title for e in one] == [SAY] and "need_ids" not in one[0].data
    # all seen: the folded card is seen
    seen = service._one_per_cause([_need(3, seen="x"), _need(1, seen="x")])
    assert seen[0]["seen_at"] == "x"
    # the first seen, a later one not: the card is new (the badge counts it) — mutant M11
    assert service._one_per_cause([_need(3, seen="x"), _need(1)])[0]["seen_at"] is None


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_record_names_swap_jobs_needs_and_one_dismiss_and_one_look_take_every_one_of_them(ledger, lang):
    word = CASES[lang][0]
    jobs = [ledger.queue_swap(lang, 10 + i, word, "", "2026-12-08T10:00:00Z") for i in range(3)]
    mine = ledger.queue(lang, 20, "user", None)
    for i, job in enumerate(jobs):
        ledger.need(lang, "error", SAY, item_id=10 + i, job_id=job)
    ledger.need(lang, "error", SAY, item_id=20, job_id=mine)
    other = ledger.queue_swap(lang, 13, word, "", "2026-12-08T10:00:00Z")
    ledger.need(lang, "repick", "another kind", item_id=13, job_id=other)     # a swap job's need of another kind
    rec = status.language_record(status.read([lang], path=ledger_mod.path()), lang)
    assert sorted(n["swap"] for n in rec["needs"] if n["kind"] == "error") == [False, True, True, True]
    assert [n["swap"] for n in rec["needs"] if n["kind"] != "error"] == [False]  # (only errors fold: not looked up)
    [folded] = [e for e in service.entries(None, connect=rec) if (e.data or {}).get("need_ids")]
    assert len(folded.data["need_ids"]) == 3 and folded.title.startswith("3 swaps stopped:")
    # *Needs you* shown: every one of them seen (the badge counts none of them again)
    service.mark_all_seen(lang, [folded], connect_path=ledger_mod.path())
    assert not [n for n in ledger.needs(lang, unseen=True) if n["job_id"] in jobs]
    # *Dismiss*: every one of them leaves the list; the mining job's stays
    assert status.dismiss(list(folded.data["need_ids"]), path=ledger_mod.path()) is True
    assert sorted(n["job_id"] for n in ledger.needs(lang)) == sorted([mine, other])


# --------------------------------------------------------------------------- #
# The journey's ⇄: a press held by the retired ask says Connect's own words
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_journey_swap_held_by_the_retired_ask_reads_back_as_on_its_way(ledger, lang, monkeypatch):
    # why: every press reacts at once and never looks stuck — a ⇄ SWAP-ASK held is decided at the next look, so the
    # page says what Connect does next, never a question no card asks any more
    from app.connect import door_routes
    from app.services import journey_door
    word = CASES[lang][0]
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)
    monkeypatch.setattr(door_routes, "_connect_running", lambda: True)
    got = swap.make_card(lang, word, line_id="7:1000", ledger=ledger, wake=False, by=swap.BY_JOURNEY,
                         page_line="p7")
    for held in (swap.ASK, swap.ONLY_NEW):
        swap._set(ledger, got["id"], state=swap.ASKED, answer=held)
        (ask,) = door_routes.swaps_state(lang, None, journey_door.App())
        assert (ask["state"], ask["why"], ask["line"]) == ("pending", door_routes.ASK_SOON, "p7")
    assert not hasattr(door_routes, "ASK_ANSWER")
