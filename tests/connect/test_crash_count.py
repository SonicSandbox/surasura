"""CRASH-COUNT (the lead, 2026-12-08, from SWAP-BOOK's register): a Connect job that stops on the same error at every
look.

What a learner saw (Send report #XWD27P, job 552): a part whose job hit an error of Connect's own (R15: not Anki
Miner's) at one look, and again at the next start, and again — *Surasura stopped on an error…* back in *Needs you*
after every *Dismiss*, the part never made and never ended: an error counted no failure (`jobs.failures` is E11's
count of Anki Miner's crashes), so the job waited and was tried once a start for ever.

Now the same error — the same kind at the same place — counts, and at the second (CRASH_TRIES) the part ends `failed`
as one Anki Miner stopped on twice does (E11, `_fail_mining`): what reached Anki read back by the job's tag and
recorded, ONE *Needs you* line (the job's *stopped on an error* line goes with it: one card a job, SWAP-BOOK's rule),
the row's *Try again* — a new job with its own count. Two different errors never add up; nor do one of Anki Miner's
and one of Connect's own.

What a wrong answer costs: a part retried at every start for ever (the bug); or a part ended on one passing error, on
two unrelated ones, or with the cards it did make unrecorded (mined again by the next try); or two *Needs you* cards
for one job.

Against `FakeSteps` and a real ledger read by the real status record; real words (ja: the anime episode's; zh: the
night-market vlog's, `Test Resources/zh/frequency_list_subtitles.csv`). No Anki, no sleeps.
"""
import pytest

from app.connect import runner, status
from app.connect.ledger import Ledger, _now
from tests.connect.fake_steps import TAG, FakeSteps

WORDS = {"ja": [("上層部", "ジョウソウブ"), ("一生懸命", "イッショウケンメイ"), ("気配", "ケハイ")],
         "zh": [("夜市", ""), ("小吃", ""), ("排队", "")]}
OTHER = {"ja": [("約束", "ヤクソク"), ("勇気", "ユウキ")], "zh": [("老板", ""), ("便宜", "")]}


@pytest.fixture
def ledger(tmp_path):
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        led.seen = set()        # the items the fake inbox queued (`_run`)
        led.db = str(tmp_path / "ledger.sqlite")
        yield led


def _plan(lang, items=(1,), **more):
    words = {"1": WORDS[lang], "2": OTHER[lang]}
    return dict({"line": {lang: list(items)}, "queue": {lang: list(items)}, "words": words}, **more)


def _run(steps, ledger, lang):
    """One start of Connect: one look (a new run, so the job waits for the next start, never twice in one). The
    inbox's queue read once across starts, as the real inbox reads each event once (the fake's set is its own)."""
    steps.queued = ledger.seen
    return runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)


def _job(ledger, lang, item=1):
    return [j for j in ledger.jobs(lang) if j["item_id"] == item][-1]


def _open(ledger, lang, item=1):
    """The item's open *Needs you* entries, dismissed ones too (a dismissed line can't pass as closed)."""
    return [n for n in ledger.needs(lang, listed=False) if n["item_id"] == item]


def _count(ledger, jid):
    row = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (f"{runner.CRASH}{jid}",)).fetchone()
    return row and row[0]


class _Faults(FakeSteps):
    """The fake steps with an error of Connect's own in a step: `faults` lists, per start, where the pick fails —
    "a" / "b" (two places raising the same kind of error) / "value" (another kind) / None (no fault)."""

    def __init__(self, folder, plan, faults):
        super().__init__(folder, plan)
        self.faults = faults

    def pick(self, lang, job, video):
        fault = self.faults.pop(0) if self.faults else None
        if fault == "a":
            self._fault_a()
        if fault == "b":
            self._fault_b()
        if fault == "value":
            raise ValueError("a pairing row this test broke")
        return super().pick(lang, job, video)

    def _fault_a(self):
        raise KeyError("a pairing row this test broke")

    def _fault_b(self):
        raise KeyError("a pairing row this test broke")


# --------------------------------------------------------------------------- #
# 1. The same error at two starts: the part ends `failed`, one line, never tried again
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_job_that_stops_on_the_same_error_at_two_starts_ends_failed_with_one_line_and_is_never_tried_again(
        tmp_path, ledger, lang):
    """Before: run 2 left item 1 `waiting` again, and every start tried it again. Now the second start ends it `failed`
    with ONE *Needs you* line (the *Try again* kind, naming the error) — the *stopped on an error* line gone with it —
    and the third start never picks it. Item 2 goes through every time: one bad part never holds the rest."""
    plan = _plan(lang, items=(1, 2), pick_error=[1])
    first = _run(FakeSteps(str(tmp_path), plan), ledger, lang)
    assert (_job(ledger, lang)["state"], _job(ledger, lang, 2)["state"]) == ("waiting", "done")
    assert [n["kind"] for n in _open(ledger, lang)] == ["error"], "the first time: it waits, the error named"
    assert first["languages"][lang]["failed"] == []

    steps = FakeSteps(str(tmp_path), plan)
    second = _run(steps, ledger, lang)
    job = _job(ledger, lang)
    assert not [r for r in steps.records if r[0] == 1], "stopped at its pick: nothing made, no store receipt written"
    assert (job["state"], job["reason"]) == ("failed", runner.CRASH_FAILED)
    assert job["failures"] == 0, "E11's count of Anki Miner's crashes is left alone"
    needs = _open(ledger, lang)
    assert [n["kind"] for n in needs] == ["mine-failed"], "one card for the job: its error line went with it"
    assert "KeyError" in needs[0]["say"] and "Example Show - 01" in needs[0]["say"]
    assert needs[0]["job_id"] == job["id"]
    assert second["languages"][lang]["failed"] == [1]
    assert _count(ledger, job["id"]) is None, "the ended job's count is forgotten"
    record = status.read(languages=[lang], path=ledger.db)["languages"][lang]
    assert [f["item"] for f in record["failed"]] == [1], "its row offers *Try again*"

    third = FakeSteps(str(tmp_path), plan)
    _run(third, ledger, lang)
    assert ("pick", 1) not in third.log, "a failed part is never tried again by itself"
    assert _job(ledger, lang)["state"] == "failed"


# --------------------------------------------------------------------------- #
# 2. Different errors never add up; the same one twice running does
# --------------------------------------------------------------------------- #
def test_two_errors_of_another_kind_or_place_never_add_up_and_the_same_one_twice_running_ends_it(tmp_path, ledger):
    """A KeyError at one place, then a KeyError at another: two different errors — the part still waits (a passing
    fault is no reason to give up). The second KeyError's place again: the second of the same, ended."""
    plan = _plan("ja")
    for n, fault in enumerate(("a", "b"), 1):
        _run(_Faults(str(tmp_path), plan, [fault]), ledger, "ja")
        assert _job(ledger, "ja")["state"] == "waiting", (n, fault)
    assert [n["kind"] for n in _open(ledger, "ja")] == ["error"], "still one line for the job, never one per error"
    _run(_Faults(str(tmp_path), plan, ["b"]), ledger, "ja")
    assert _job(ledger, "ja")["state"] == "failed"
    assert "KeyError" in _open(ledger, "ja")[0]["say"]


def test_a_look_between_that_waits_keeps_the_count(tmp_path, ledger):
    """The same error, then a start where the part only waits (Anki Miner busy: no error), then the same error again:
    the second of the same ends it — a deterministic fault comes back whatever waited between."""
    plan = _plan("ja")
    _run(_Faults(str(tmp_path), plan, ["a"]), ledger, "ja")
    _run(FakeSteps(str(tmp_path), dict(plan, miner_busy=True)), ledger, "ja")
    assert _job(ledger, "ja")["state"] == "waiting"
    _run(_Faults(str(tmp_path), plan, ["a"]), ledger, "ja")
    assert _job(ledger, "ja")["state"] == "failed"


# --------------------------------------------------------------------------- #
# 3. An error mid-batch: what reached Anki read back and recorded; nothing mined twice
# --------------------------------------------------------------------------- #
class _MidBatch(FakeSteps):
    """Connect's own error in a batch, after Anki Miner made the batch's first card (the batch stays `running`)."""

    def mine(self, lang, job, picked, words, attempt):
        self.log.append(("mine", job["item_id"], attempt, [w["word"] for w in words]))
        self.anki.add(words[0]["word"], TAG + job["tag"])
        raise TypeError("expected str, bytes or os.PathLike object, not NoneType")


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_error_mid_batch_at_two_starts_ends_failed_with_the_cards_that_reached_anki_recorded(
        tmp_path, ledger, lang):
    """Start 1: batch 1 makes word 1, then the error. Start 2: batch 1 read back (word 1 made), batch 2 makes word 2,
    then the same error — the end reads batch 2 back too, so both cards are the job's and recorded in the store
    (the next try never mines them again); word 3 was never made; each word went to Anki once."""
    plan = _plan(lang)
    _run(_MidBatch(str(tmp_path), plan), ledger, lang)
    assert _job(ledger, lang)["state"] == "waiting"
    steps = _MidBatch(str(tmp_path), plan)
    _run(steps, ledger, lang)
    job = _job(ledger, lang)
    assert job["state"] == "failed"
    made = {o["word"] for o in ledger.outcomes(job["id"]) if o["outcome"] == "made"}
    assert made == {WORDS[lang][0][0], WORDS[lang][1][0]}
    assert [b["state"] for b in ledger.batches(job["id"])] == ["uncertain", "uncertain"], "no batch left running"
    assert steps.records and set(steps.records[-1][1]) >= made, "the cards it made are recorded"
    assert sorted(n["word"] for n in steps.anki.notes(TAG + job["tag"]).values()) == sorted(made)
    assert [n["kind"] for n in _open(ledger, lang)] == ["mine-failed"]
    record = status.read(languages=[lang], path=ledger.db)["languages"][lang]
    assert [(f["item"], f["made"]) for f in record["failed"]] == [(1, 2)]


def test_a_store_busy_at_the_end_waits_and_the_next_same_error_ends_it_with_its_record(tmp_path, ledger):
    """The second error, but the store can't be written then (busy): the part waits rather than end without its
    record; the third time, the store free, it ends with both cards recorded."""
    plan = _plan("ja")
    _run(_MidBatch(str(tmp_path), plan), ledger, "ja")
    busy = _MidBatch(str(tmp_path), dict(plan, library_busy=True))
    _run(busy, ledger, "ja")
    assert _job(ledger, "ja")["state"] == "waiting" and not busy.records
    free = _MidBatch(str(tmp_path), plan)
    _run(free, ledger, "ja")
    job = _job(ledger, "ja")
    assert job["state"] == "failed" and free.records
    assert [n["kind"] for n in _open(ledger, "ja")] == ["mine-failed"]


class _RecordFails(_MidBatch):
    def record(self, lang, job, made, mined_at, batch):
        raise TypeError("expected str, bytes or os.PathLike object, not NoneType")


def test_an_error_in_the_ends_own_record_still_ends_the_part(tmp_path, ledger):
    """The error may be in the record itself: the end can't write it, and the part ends all the same — never the loop
    back. Its cards stay the job's (read back), so *Try again* and the row still see them."""
    plan = _plan("ja")
    _run(_MidBatch(str(tmp_path), plan), ledger, "ja")
    _run(_RecordFails(str(tmp_path), plan), ledger, "ja")
    job = _job(ledger, "ja")
    assert job["state"] == "failed"
    assert {o["word"] for o in ledger.outcomes(job["id"]) if o["outcome"] == "made"} == {"上層部", "一生懸命"}
    assert [n["kind"] for n in _open(ledger, "ja")] == ["mine-failed"]


# --------------------------------------------------------------------------- #
# 4. Apart from E11; *Try again* starts a new count; a part that went through forgets its count
# --------------------------------------------------------------------------- #
class _FillFault(FakeSteps):
    def fill(self, lang, job, note_ids):
        raise KeyError("a Backfill row this test broke")


def test_one_anki_miner_crash_and_one_error_of_connects_own_never_end_a_part_together(tmp_path, ledger):
    """Anki Miner stops mid-batch once (E11 counts it: failures 1) and the batch is tried again and made; then Connect's
    own error at filling. Two failures of different kinds: the part waits, never `failed`."""
    plan = _plan("ja", crash_mid_batch=1)
    _run(_FillFault(str(tmp_path), plan), ledger, "ja")
    job = _job(ledger, "ja")
    assert job["failures"] == 1, "why: Anki Miner's crash must have been counted, or this proves nothing"
    assert job["state"] == "waiting"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_try_again_is_a_new_job_with_its_own_count_and_a_part_that_goes_through_forgets_its_count(
        tmp_path, ledger, lang):
    """After the part failed, *Try again* (the rows' ask: a new job) meets the error once: it waits, never ended at
    once by the old job's count. Fixed, the next start makes it; every line for the item closes by itself and no
    count is left behind."""
    plan = _plan(lang, pick_error=[1])
    _run(FakeSteps(str(tmp_path), plan), ledger, lang)
    _run(FakeSteps(str(tmp_path), plan), ledger, lang)
    old = _job(ledger, lang)
    assert old["state"] == "failed"
    with ledger.transaction():
        assert ledger.ask(lang, 1, _now(), store_id="store-1")[0] == "queued"
    _run(FakeSteps(str(tmp_path), plan), ledger, lang)
    retry = _job(ledger, lang)
    assert retry["id"] != old["id"] and retry["state"] == "waiting"
    assert _count(ledger, retry["id"]) is not None

    _run(FakeSteps(str(tmp_path), _plan(lang)), ledger, lang)
    retry = _job(ledger, lang)
    assert retry["state"] == "done"
    assert _open(ledger, lang) == [], "the error and the failed lines closed by themselves"
    assert _count(ledger, retry["id"]) is None


def test_a_ledger_that_cant_answer_as_the_error_ends_the_part_never_ends_the_run(tmp_path, ledger, monkeypatch):
    """R15: the end's own reads may fail too (a locked ledger as the second error ends the part). The run never
    stops on it: the part waits with its error named, item 2 still goes through, and the next same error ends it."""
    import sqlite3
    import sys
    plan = _plan("ja", items=(1, 2), pick_error=[1])
    _run(FakeSteps(str(tmp_path), plan), ledger, "ja")
    real = runner._started

    def locked(*a, **k):
        if sys._getframe(1).f_code.co_name == "_crashed":     # only the end's own read (R15's `_wait` reads it too)
            raise sqlite3.OperationalError("database is locked")
        return real(*a, **k)
    monkeypatch.setattr(runner, "_started", locked)
    summary = _run(FakeSteps(str(tmp_path), plan), ledger, "ja")
    assert _job(ledger, "ja")["state"] == "waiting" and _job(ledger, "ja", 2)["state"] == "done"
    assert summary["languages"]["ja"]["failed"] == []
    assert [n["kind"] for n in _open(ledger, "ja")] == ["error"]
    monkeypatch.setattr(runner, "_started", real)
    _run(FakeSteps(str(tmp_path), plan), ledger, "ja")
    assert _job(ledger, "ja")["state"] == "failed"


# --------------------------------------------------------------------------- #
# 5. The any-kind cap: three errors in a row of any kind end it too (A, B, A, B never ended)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_three_errors_in_a_row_of_different_kinds_end_the_part_the_same_way(tmp_path, ledger, lang):
    """A, B, A: never the same twice running, so the same-error count never reaches 2 — before, A, B, A, B… was tried
    once a start for ever. The third error in a row (CRASH_ANY) ends it as the same error twice does: `failed`, ONE
    line, never tried again."""
    plan = _plan(lang)
    for fault in ("a", "b"):
        _run(_Faults(str(tmp_path), plan, [fault]), ledger, lang)
        assert _job(ledger, lang)["state"] == "waiting", fault
    _run(_Faults(str(tmp_path), plan, ["a"]), ledger, lang)
    job = _job(ledger, lang)
    assert (job["state"], job["reason"]) == ("failed", runner.CRASH_FAILED)
    assert [n["kind"] for n in _open(ledger, lang)] == ["mine-failed"]
    assert _count(ledger, job["id"]) is None
    after = _Faults(str(tmp_path), plan, [])
    _run(after, ledger, lang)
    assert ("pick", 1) not in after.log


def test_a_part_that_goes_through_carries_no_error_into_its_next_try(tmp_path, ledger):
    """The any-kind count is the job's: a part that went through forgets it, and *Try again*'s new job starts at 0 —
    two errors on the old job and one on the new are never three."""
    plan = _plan("ja")
    _run(_Faults(str(tmp_path), plan, ["a"]), ledger, "ja")
    _run(_Faults(str(tmp_path), plan, ["b"]), ledger, "ja")
    _run(FakeSteps(str(tmp_path), plan), ledger, "ja")
    assert _job(ledger, "ja")["state"] == "done"
    with ledger.transaction():
        ledger.ask("ja", 1, _now(), store_id="store-1")
    _run(_Faults(str(tmp_path), plan, ["value"]), ledger, "ja")
    assert _job(ledger, "ja")["state"] == "waiting"


def test_try_again_says_what_it_does_whichever_way_the_part_ended():
    """One *Try again* for both ends — Anki Miner stopped twice (E11) or Surasura's own error (CRASH-COUNT): its
    tooltip names neither (PROVISIONAL words)."""
    from app.qt import strings
    label, tip = strings.NEEDS_ACTIONS["try_again"]
    assert label == "Try again"
    assert tip == "Make the cards this part didn't get: the ones it made are kept"
    assert "Anki Miner" not in tip
