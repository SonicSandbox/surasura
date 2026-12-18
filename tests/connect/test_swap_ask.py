"""SWAP-ASK (Sonic 2026-12-08, QUESTIONS.md: FS-1's decision 6 now asks; words PROVISIONAL): a Swap on a card Surasura
didn't make waits for the learner's answer on *Needs you* — *A new card* (first: preselected, as before) or *Same
card, new sentence* (the card keeps its reviews) — unless *Cards Surasura didn't make* (`swap_not_ours`) already
says which; the ask's *Use this every time* writes the answer there. *Same card* is offered only while the card is of
the note type Connect's cards are made in (the writer names its fields by that type: AM-FIX's own rule); otherwise the
ask offers *A new card* alone, and the write itself refuses another type (a new card, said once). And: several swaps
stopped by one cause are ONE *Needs you* card naming how many, dismissed and seen together, the count falling as each
one's cause clears.

What a wrong answer would cost: a learner's old card replaced by a new one with no reviews (the tester's case that
brought this ask), a card rewritten in a note type whose fields Surasura can't name, a swap stranded behind an ask that
never shows, an Anki read and a pick at every look while the answer waits, or one failure shown as a pile of cards.
Real Japanese and Chinese lines (the simple Swap's CASES, tests/Test Resources); the ledger is real; Anki is the full
Swap's fake.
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


@pytest.fixture(autouse=True)
def _asks(monkeypatch):
    """SWAP-KEEP (12-17): ⏸ is the default now; *Ask* stays a choice — these tests are the learner who picked it."""
    _setting(monkeypatch, swap.ASK)


# --------------------------------------------------------------------------- #
# The ask: held, read once, listed once
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_flagged_card_surasura_didnt_make_waits_for_the_learners_answer_with_no_job_and_no_pick_after(
        ledger, lang, monkeypatch):
    word, _old, other = CASES[lang]
    anki = _ours(_card(Anki(), lang), ledger, lang)                 # its old card: flagged green, mined by hand
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    assert (row["state"], row["answer"], row["job_id"], row["kind"]) == (swap.ASKED, swap.ASK, None, None)
    assert _swap_jobs(ledger) == 0
    assert swap.status_of(ledger.conn, lang)["asks"] == [{"id": row["id"], "word": word, "only_new": False}]
    # while the answer waits, a look picks nothing and makes nothing (no work at every look)
    picks = []
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: picks.append(1) or (7, other))
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert picks == [] and _swap_jobs(ledger) == 0 and _row(ledger, row["id"])["answer"] == swap.ASK
    # *Needs you*: ONE card, *A new card* first (preselected), *Same card* beside it; its line behind the ?
    [entry] = service._swap_entries({"swaps": swap.status_of(ledger.conn, lang)}, set())
    assert entry.kind == service.SWAP_ASK and entry.actions == ("swap_ask_new", "swap_ask_same", "swap_ask_drop")
    assert entry.title == f"Surasura didn't make 「{word}」's card: keep it, with a new sentence?"
    assert entry.data["ids"] == [row["id"]] and entry.lines == () and entry.unseen
    assert entry.say == service.STRINGS["swap_ask_say"] and service.SWAP_ASK in service.NO_LATER
    assert entry.key in {e.key for e in service.entries(None, connect={"swaps": swap.status_of(ledger.conn, lang)},
                                                        cards_on=True)}


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_answered_same_card_the_old_card_gets_its_new_sentence_in_place_keeps_its_reviews_and_undo_puts_it_back(
        ledger, lang, tmp_path, monkeypatch):
    word, old, other = CASES[lang]
    anki = _ours(_card(Anki(), lang), ledger, lang)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    before = dict(anki.cards_[9000])
    assert swap.answer(ledger, lang, [row["id"]], swap.SAME) == 1
    assert swap.answer(ledger, lang, [row["id"]], swap.NEW) == 0             # answered: a second press changes nothing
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
    anki = _ours(_card(Anki(), lang), ledger, lang)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    assert swap.answer(ledger, lang, [row["id"]], swap.NEW) == 1
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    row = _row(ledger, row["id"])
    assert (row["state"], row["kind"], row["kind_why"]) == (swap.QUEUED, swap.NEW_CARD, swap.NOT_CONNECTS)
    assert swap.in_place_row(ledger, row["job_id"]) is None and _swap_jobs(ledger) == 1


# --------------------------------------------------------------------------- #
# The learner's default: *Cards Surasura didn't make*
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("value, kind, why", [("same", swap.IN_PLACE, None), ("new", swap.NEW_CARD, swap.NOT_CONNECTS)])
def test_the_setting_answers_without_asking(ledger, monkeypatch, value, kind, why):
    _setting(monkeypatch, value)
    anki = _ours(_card(Anki(), "ja"), ledger, "ja")
    _entry, row = _to_job(ledger, "ja", anki, monkeypatch)
    assert (row["state"], row["kind"], row["kind_why"], row["answer"]) == (swap.QUEUED, kind, why, None)


def test_a_swap_already_asked_follows_the_setting_the_tick_writes_at_the_next_look(ledger, monkeypatch):
    # Why: *Use this every time* answers the ones the card lists AND every other one waiting — none stays stranded
    anki = _ours(_card(Anki(), "ja"), ledger, "ja")
    _entry, row = _to_job(ledger, "ja", anki, monkeypatch)
    assert _row(ledger, row["id"])["answer"] == swap.ASK
    _setting(monkeypatch, "new")
    swap.look(Steps(), ledger, "ja", anki=anki, files=5)
    row = _row(ledger, row["id"])
    assert (row["state"], row["kind"], row["kind_why"]) == (swap.QUEUED, swap.NEW_CARD, swap.NOT_CONNECTS)


def test_the_setting_reads_suspend_by_default_and_anything_else_as_suspend():
    # SWAP-KEEP (Sonic 12-17): ⏸ the default; SWAP-ASK's "new" was always ⏸ (SWAP-GREEN c); "ask" kept for now
    assert settings_manager.DEFAULT_SETTINGS[swap.NOT_OURS] == swap.SUSPEND == NOT_OURS({})
    assert NOT_OURS({swap.NOT_OURS: "same"}) == swap.SAME and NOT_OURS({swap.NOT_OURS: "new"}) == swap.SUSPEND
    assert NOT_OURS({swap.NOT_OURS: "ask"}) == swap.ASK
    assert NOT_OURS({swap.NOT_OURS: True}) == NOT_OURS({swap.NOT_OURS: "yes"}) == swap.SUSPEND
    # how a card is written, never what a run counts: no signature, no Generate
    assert settings_placement.PLACED[swap.NOT_OURS] == "neither"


def test_with_a_new_card_for_every_swap_nothing_is_asked(ledger, monkeypatch):
    # *Swap gives: A new card* — every swap is a new card already: nothing to ask
    monkeypatch.setattr(swap, "in_place_on", lambda settings=None: False)
    anki = _ours(_card(Anki(), "ja"), ledger, "ja")
    _entry, row = _to_job(ledger, "ja", anki, monkeypatch)
    assert (row["state"], row["kind"], row["answer"]) == (swap.QUEUED, swap.NEW_CARD, None)


# --------------------------------------------------------------------------- #
# The note type: *Same card* only where the writer can name the fields
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_card_of_another_note_type_is_offered_only_a_new_card_and_a_same_answer_still_makes_one_said_once(
        ledger, lang, monkeypatch):
    word = CASES[lang][0]
    anki = _ours(_card(Anki(), lang), ledger, lang)
    anki.notes_[900]["modelName"] = "Japanese (my own)"               # another tool's note type
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    assert (row["state"], row["answer"]) == (swap.ASKED, swap.ONLY_NEW)
    [entry] = service._swap_entries({"swaps": swap.status_of(ledger.conn, lang)}, set())
    assert entry.actions == ("swap_ask_new", "swap_ask_drop") and entry.say == service.STRINGS["swap_ask_say_only_new"]
    assert entry.title == f"Surasura didn't make 「{word}」's card: make a new one from a better sentence?"
    swap.answer(ledger, lang, [row["id"]], swap.SAME)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    row = _row(ledger, row["id"])
    assert (row["state"], row["kind"], row["kind_why"]) == (swap.QUEUED, swap.NEW_CARD, swap.NOT_FITS)
    assert service._swap_why(swap.NOT_FITS) == "swapped_why_not_fits"


def test_several_asks_are_one_card_and_a_card_of_another_type_says_so_on_its_line(ledger, monkeypatch):
    swaps = {"asks": [{"id": 3, "word": "借りる", "only_new": False}, {"id": 4, "word": "我们", "only_new": True}]}
    [entry] = service._swap_entries({"swaps": swaps}, set())
    assert entry.title.startswith("Surasura didn't make the cards of 2 words you swapped")
    assert entry.actions == ("swap_ask_new", "swap_ask_same", "swap_ask_drop") and entry.data["ids"] == [3, 4]
    assert [ln.text for ln in entry.lines] == ["「借りる」", service.STRINGS["swap_ask_line_only_new"].format(word="我们")]
    assert entry.key == f"{service.SWAP_ASK}:3,4"            # a new swap asked: a new key, asked again
    assert service._swap_entries({"swaps": {"asks": []}}, set()) == []


def test_with_no_card_connect_made_yet_both_are_offered_and_the_write_refuses_another_note_type(
        ledger, tmp_path, monkeypatch):
    # Why: before Connect's first card the note type can't be read from Anki here; the write holds the rule itself
    anki = _card(Anki(), "ja")
    anki.notes_[900]["modelName"] = "Japanese (my own)"
    _entry, row = _to_job(ledger, "ja", anki, monkeypatch)
    assert row["answer"] == swap.ASK
    swap.answer(ledger, "ja", [row["id"]], swap.SAME)
    swap.look(Steps(), ledger, "ja", anki=anki, files=5)
    row = _row(ledger, row["id"])
    assert row["kind"] == swap.IN_PLACE
    sentence = _value(anki, "Sentence")
    got = swap.write_in_place(anki, ledger, row, _rendered(tmp_path, "ja"), MAPPING, str(tmp_path / "kept"))
    assert got == (swap.NEW_CARD, swap.NOT_FITS) and _value(anki, "Sentence") == sentence
    assert not any(op[0] in ("update", "store") for op in anki.log)


def test_a_swap_that_waited_for_a_line_asks_once_it_has_one_and_its_answer_is_never_held_by_the_wait_clock(
        ledger, monkeypatch):
    word, _old, other = CASES["ja"]
    anki = _ours(_card(Anki(), "ja"), ledger, "ja")
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: None)          # no other line yet: it waits
    from tests.connect.test_kantan_sl_swap import _lists, _queued
    _lists("ja")
    _queued("ja", word, card=9000, note=900)
    swap.look(Steps(), ledger, "ja", anki=anki, files=5)
    [row] = swap._rows(ledger, "language = ?", ("ja",))
    assert row["state"] == swap.WAITS
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: (7, other))
    swap.look(Steps(), ledger, "ja", anki=anki, files=6)                # a new file: the wait is looked at again
    row = _row(ledger, row["id"])
    assert (row["state"], row["answer"], row["why"]) == (swap.ASKED, swap.ASK, None)
    swap.answer(ledger, "ja", [row["id"]], swap.NEW)
    swap.look(Steps(), ledger, "ja", anki=anki, files=6)                # no new file, no Generate: made all the same
    assert _row(ledger, row["id"])["state"] == swap.QUEUED


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_swap_that_went_to_wait_under_another_setting_is_looked_at_again_and_asks_once_it_has_a_line(
        ledger, lang, monkeypatch):
    # why (review, SWAP-ASK s2): asked, then the setting answered it but no line was left (it waits, its `answer`
    # still the ask), then the setting back to *Ask* — the look skipped it for good: a swap never made, never asked
    word, _old, other = CASES[lang]
    anki = _ours(_card(Anki(), lang), ledger, lang)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    assert row["answer"] == swap.ASK
    _setting(monkeypatch, swap.SAME)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: None)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    row = _row(ledger, row["id"])
    assert (row["state"], row["answer"]) == (swap.WAITS, swap.ASK)
    _setting(monkeypatch, swap.ASK)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: (7, other))
    swap.look(Steps(), ledger, lang, anki=anki, files=6)                # a new file: the wait is looked at again
    row = _row(ledger, row["id"])
    assert (row["state"], row["answer"], row["why"]) == (swap.ASKED, swap.ASK, None)
    assert [a["id"] for a in swap.status_of(ledger.conn, lang)["asks"]] == [row["id"]]


def test_an_answer_is_only_ever_for_its_own_languages_swaps(ledger, monkeypatch):
    # why (mutant M8): one profile's ledger holds every language's swaps (D31): *Needs you* in Chinese answers only
    # the Chinese asks, never a Japanese swap that happens to share an id list
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)
    ids = {}
    for lang in ("ja", "zh"):
        ids[lang] = swap.make_card(lang, CASES[lang][0], line_id="7:1000", ledger=ledger, wake=False,
                                   by=swap.BY_JOURNEY)["id"]
        swap._set(ledger, ids[lang], state=swap.ASKED, answer=swap.ASK)
    assert swap.answer(ledger, "zh", [ids["ja"], ids["zh"]], swap.NEW) == 1
    assert (_row(ledger, ids["ja"])["answer"], _row(ledger, ids["zh"])["answer"]) == (swap.ASK, swap.NEW)


def test_an_answer_is_only_ever_same_or_new_and_only_for_a_swap_still_asked(ledger):
    with pytest.raises(ValueError):
        swap.answer(ledger, "ja", [1], "maybe")
    assert swap.answer(ledger, "ja", [], swap.SAME) == 0
    assert swap.answer(ledger, "ja", [1], swap.SAME) == 0               # nothing asked yet (no swaps table)
    assert swap.status_of(ledger.conn, "ja") == {"made": [], "waits": [], "asks": []}   # (one shape, every reader)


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
# The journey's ⇄: a press that waits on the ask says so where it was pressed
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_journey_swap_waiting_on_the_ask_reads_back_the_question_never_a_card_on_its_way(ledger, lang, monkeypatch):
    # why: every press reacts at once and never looks stuck — a ⇄ held for *Needs you*'s answer must not tell the
    # page "Connect makes it within 2 minutes" while nothing will happen until the learner answers
    from app.connect import door_routes
    from app.services import journey_door
    word = CASES[lang][0]
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)
    monkeypatch.setattr(door_routes, "_connect_running", lambda: True)
    _setting(monkeypatch, swap.ASK)
    got = swap.make_card(lang, word, line_id="7:1000", ledger=ledger, wake=False, by=swap.BY_JOURNEY,
                         page_line="p7")
    for waiting, said in ((swap.ASK, door_routes.ASK_ANSWER), (swap.ONLY_NEW, door_routes.ASK_ANSWER_NEW)):
        swap._set(ledger, got["id"], state=swap.ASKED, answer=waiting)  # (its note type: *A new card* alone)
        (ask,) = door_routes.swaps_state(lang, None, journey_door.App())
        assert (ask["state"], ask["why"], ask["line"]) == ("pending", said, "p7")
    assert door_routes.ASK_ANSWER_NEW != door_routes.ASK_ANSWER
    # the setting answers it now: the next look takes it — Connect's own words again
    _setting(monkeypatch, swap.SAME)
    assert door_routes.swaps_state(lang, None, journey_door.App())[0]["why"] == door_routes.ASK_SOON
    # answered on *Needs you*: on its way
    _setting(monkeypatch, swap.ASK)
    assert swap.answer(ledger, lang, [got["id"]], swap.NEW) == 1
    assert door_routes.swaps_state(lang, None, journey_door.App())[0]["why"] == door_routes.ASK_SOON


# --------------------------------------------------------------------------- #
# The ask's ✕ (SWAP-ASK s3; Sonic 2026-12-09: "yes it should get the x button"): the held swaps dropped, Undo asks again
# --------------------------------------------------------------------------- #
class _Tripwire:
    """An Anki that records every touch: the ✕ and its Undo read and write nothing there."""

    def __init__(self):
        self.touched = []

    def __getattr__(self, name):
        self.touched.append(name)
        raise AssertionError(f"Anki touched: {name}")


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_asks_cross_drops_its_held_swaps_with_no_job_and_no_anki_and_undo_asks_again(ledger, lang, monkeypatch):
    # why: the learner who doesn't want the swap after all must be able to say so — nothing made, nothing written to
    # Anki, the ask gone; and a ✕ pressed by mistake must come back whole with its toast's Undo
    from app.connect import swap_queue
    word, _old, other = CASES[lang]
    anki = _ours(_card(Anki(), lang), ledger, lang)
    entry, row = _to_job(ledger, lang, anki, monkeypatch)
    _setting(monkeypatch, swap.ASK)
    before = service._swap_entries({"swaps": swap.status_of(ledger.conn, lang)}, set())[0]
    assert swap.act_drop(lang, [row["id"]]) == [row["id"]]
    got = _row(ledger, row["id"])
    assert (got["state"], got["why"], got["job_id"]) == (swap.DROPPED, swap.DISMISSED, None)
    assert swap.status_of(ledger.conn, lang)["asks"] == []
    assert service._swap_entries({"swaps": swap.status_of(ledger.conn, lang)}, set()) == []
    [queued] = [e for e in swap_queue.load(lang) if e["id"] == entry["id"]]
    assert (queued["state"], queued["why"]) == (swap_queue.DROPPED, swap.DISMISSED)   # the reader sees it gone too
    # the looks after: no pick, no job, Anki untouched
    picks, trip = [], _Tripwire()
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: picks.append(1) or (7, other))
    swap.look(Steps(), ledger, lang, anki=trip, files=5)
    assert picks == [] and trip.touched == [] and _swap_jobs(ledger) == 0
    assert _row(ledger, row["id"])["state"] == swap.DROPPED
    assert swap.act_drop(lang, [row["id"]]) == []                       # pressed twice: nothing more
    # Undo: the same ask again (its key: the same card on *Needs you*), still waiting for the answer
    assert swap.act_restore(lang, [row["id"]]) == 1
    got = _row(ledger, row["id"])
    assert (got["state"], got["why"], got["answer"], got["job_id"]) == (swap.ASKED, None, swap.ASK, None)
    [queued] = [e for e in swap_queue.load(lang) if e["id"] == entry["id"]]
    assert (queued["state"], queued["why"]) == (swap_queue.WAITING, None)
    [again] = service._swap_entries({"swaps": swap.status_of(ledger.conn, lang)}, set())
    assert again.key == before.key and again.data["ids"] == [row["id"]]
    swap.look(Steps(), ledger, lang, anki=trip, files=5)                # held again: no pick, no Anki
    assert picks == [] and trip.touched == [] and _row(ledger, row["id"])["state"] == swap.ASKED
    assert swap.act_restore(lang, [row["id"]]) == 0                     # Undo twice: nothing more
    # answered after the Undo: made as any ask
    assert swap.answer(ledger, lang, [row["id"]], swap.NEW) == 1


def test_the_cross_drops_only_its_own_languages_swaps_still_waiting_for_an_answer(ledger, monkeypatch):
    # why: a ✕ on the Japanese card must never drop a Chinese swap, nor one the setting or a press answered meanwhile
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)
    ja = swap.make_card("ja", CASES["ja"][0], ledger=ledger, wake=False)["id"]
    zh = swap.make_card("zh", CASES["zh"][0], ledger=ledger, wake=False)["id"]
    took = swap.make_card("ja", "借りる", ledger=ledger, wake=False)["id"]
    for i, answer in ((ja, swap.ASK), (zh, swap.ONLY_NEW), (took, swap.SAME)):
        swap._set(ledger, i, answer=answer)
    assert swap.act_drop("zh", [ja]) == [] and swap.act_drop("ja", [ja, zh, took]) == [ja]
    assert [_row(ledger, i)["state"] for i in (ja, zh, took)] == [swap.DROPPED, swap.ASKED, swap.ASKED]
    assert swap.act_restore("zh", [ja]) == 0
    # a swap dropped for another reason (its word known) is never brought back by this Undo
    swap._set(ledger, zh, state=swap.DROPPED, why="known")
    assert swap.act_restore("zh", [zh]) == 0 and _row(ledger, zh)["state"] == swap.DROPPED
    assert swap.act_drop("ja", []) == [] and swap.act_restore("ja", []) == 0


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_journey_swap_dropped_by_the_cross_leaves_the_line_plain_and_undo_marks_it_again(ledger, lang, monkeypatch):
    # why: the ⇄ pressed on the journey page must not stay "Card asked" once the learner dropped it on *Needs you*
    from app.connect import door_routes
    from app.services import journey_door
    monkeypatch.setattr(swap, "word_state", lambda *a, **k: None)
    monkeypatch.setattr(door_routes, "_connect_running", lambda: True)
    _setting(monkeypatch, swap.ASK)
    got = swap.make_card(lang, CASES[lang][0], line_id="7:1000", ledger=ledger, wake=False, by=swap.BY_JOURNEY,
                         page_line="p7")
    swap._set(ledger, got["id"], answer=swap.ASK)
    assert swap.act_drop(lang, [got["id"]]) == [got["id"]]
    assert door_routes.swaps_state(lang, None, journey_door.App()) == []
    assert swap.act_restore(lang, [got["id"]]) == 1
    (ask,) = door_routes.swaps_state(lang, None, journey_door.App())
    assert (ask["state"], ask["why"], ask["line"]) == ("pending", door_routes.ASK_ANSWER, "p7")


def test_an_undo_caught_half_way_by_a_look_is_never_dropped_again(ledger, monkeypatch):
    # why: the Undo writes the ledger, then the queue; Connect's look between the two must not read the queue's
    # still-dropped entry as "taken back" and drop the ask the learner just brought back
    from app.connect import swap_queue
    lang = "ja"
    anki = _ours(_card(Anki(), lang), ledger, lang)
    entry, row = _to_job(ledger, lang, anki, monkeypatch)
    _setting(monkeypatch, swap.ASK)
    swap.act_drop(lang, [row["id"]])
    swap._set(ledger, row["id"], state=swap.ASKED, why=None)            # the Undo's first write only
    swap._follow(ledger, lang, {str(e["id"]): e for e in swap_queue.load(lang)})
    assert _row(ledger, row["id"])["state"] == swap.ASKED
