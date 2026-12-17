"""SWAP-FALLBACK (the lead, 2026-12-14): a failed render is a retry, never a fallback.

A card check on the laptop found one in-place swap of thirteen made *A new card* with no why: its render's first try
failed (Anki Miner's "Media extraction failed for all words", the video on a network drive), and the in-place swap fell
back to a new card for good (`swap.fall_back(ledger, row, None)`). Now a render that gives no card it can write — Anki
Miner's refusal or crash, the word not found on its line, a note with no sentence or a clip it didn't hand over — is
a batch in doubt: the swap keeps its kind, the batch is tried again as any, and a second failure is the job's (*Try
again* renders it again, still in place). A new card stays only for the named whys (the card changed by hand, not
Connect's, its note type, Anki Miner without `render`). Real lines: the simple Swap's CASES (tests/Test Resources),
ja and zh.
"""
import json
import os

import pytest

from app.connect import anki_miner, fit_check, runner, swap
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_am_fix_swap_duplicate import Anki, _steps, _words
from tests.connect.test_full_swap import _card, _made_by_connect, _rendered, _to_job
from tests.connect.test_kantan_sl_swap import Steps, ledger  # noqa: F401

PICKED = {"video": "Toshokan - 05.mkv", "subtitle": "Toshokan - 05.ass"}
MEDIA_FAILED = "Media extraction failed for all words"      # Anki Miner's words on the laptop's failed render


def _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path):
    """A flagged card Connect made, its swap's job made as the shipped default makes it: in place."""
    monkeypatch.setattr(swap, "_swap_flag", lambda: 3)
    monkeypatch.setattr(swap, "in_place_on", lambda settings=None: True)
    monkeypatch.setattr(swap, "kept_folder", lambda: str(tmp_path / "swap-kept"))
    _made_by_connect(ledger, lang)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    assert (row["kind"], row["state"]) == (swap.IN_PLACE, swap.QUEUED)
    return row


def _renders(monkeypatch, rendered, fails, kind="failed"):
    """Anki Miner's `render`, failing the first `fails` calls as the laptop's did (its run failed: `failed`), then
    answering with the word's note. -> the calls' attempts."""
    calls = []

    def render(*a, **k):
        calls.append(k.get("attempt"))
        if len(calls) <= fails:
            raise anki_miner.AnkiMinerError(kind, MEDIA_FAILED)
        return {(a[5][0]["word"], ""): rendered}
    monkeypatch.setattr(anki_miner, "render_line", render)
    return calls


def _kept_in_place(ledger, row):
    got = swap._rows(ledger, "id = ?", (row["id"],))[-1]
    return (got["kind"], got["kind_why"]) == (swap.IN_PLACE, None)


def _no_write(anki):
    return not any(op[0] in ("add_note", "store", "update", "delete_media") for op in anki.log)


# --------------------------------------------------------------------------- #
# The step: a render with no card is a batch in doubt, the swap still in place
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_failed_render_keeps_the_swap_in_place_and_the_next_try_rewrites_the_same_card(ledger, tmp_path,
                                                                                         monkeypatch, lang):
    # Why: the render's failure is Anki Miner's (a video on a sleeping drive), not the card's: a new card for good
    # would cost the learner the card's reviews for a failure the next try may not have.
    anki = _card(Anki(), lang)
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    job = ledger.job_by_id(row["job_id"])
    steps = _steps(tmp_path, monkeypatch, anki, None)
    calls = _renders(monkeypatch, _rendered(tmp_path, lang), fails=1)
    done = steps.swap_in_place(lang, job, PICKED, _words(lang), 1, ledger, swap.in_place_row(ledger, row["job_id"]))
    assert done is not None, "a failed render never hands the swap to a new card"
    assert done["doubt"] and [o["outcome"] for o in done["outcomes"]] == ["uncertain"]
    assert done["outcomes"][0]["word"] == CASES_WORD[lang]
    assert _kept_in_place(ledger, row) and _no_write(anki)
    done = steps.swap_in_place(lang, job, PICKED, _words(lang), 2, ledger, swap.in_place_row(ledger, row["job_id"]))
    assert done["in_place"] and done["outcomes"][0]["note_id"] == 900 and calls == [1, 2]
    assert not any(op[0] == "add_note" for op in anki.log), "the same card, never a new one"


@pytest.mark.parametrize("kind", ["refused", "crashed", "timeout", "unreadable"])
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_every_way_render_fails_is_tried_again_never_a_new_card(ledger, tmp_path, monkeypatch, lang, kind):
    # Why: Anki Miner's refusal of the run, its crash, its time running out or a video it can't read are its failures
    # as `failed` is: none of them says the card can't keep its reviews.
    anki = _card(Anki(), lang)
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    steps = _steps(tmp_path, monkeypatch, anki, None)
    _renders(monkeypatch, _rendered(tmp_path, lang), fails=1, kind=kind)
    done = steps.swap_in_place(lang, ledger.job_by_id(row["job_id"]), PICKED, _words(lang), 1, ledger,
                               swap.in_place_row(ledger, row["job_id"]))
    assert done["doubt"] and done["outcomes"][0]["outcome"] == "uncertain"
    assert _kept_in_place(ledger, row) and _no_write(anki)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_render_that_answers_without_the_word_is_tried_again_never_a_new_card(ledger, tmp_path, monkeypatch, lang):
    # Why: a new card would be cut from the same line by the same Anki Miner: no better off, and the reviews lost.
    anki = _card(Anki(), lang)
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    job = ledger.job_by_id(row["job_id"])
    steps = _steps(tmp_path, monkeypatch, anki, None)          # render answers, the word not among its notes
    done = steps.swap_in_place(lang, job, PICKED, _words(lang), 1, ledger, swap.in_place_row(ledger, row["job_id"]))
    assert done["doubt"] and done["outcomes"][0]["outcome"] == "uncertain"
    assert _kept_in_place(ledger, row) and _no_write(anki)


@pytest.mark.parametrize("broken", ["no sentence", "a clip not handed over"])
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_rendered_note_that_cant_be_written_is_rendered_again_never_a_new_card(ledger, tmp_path, monkeypatch, lang,
                                                                                broken):
    # Why: render's note with no sentence, or naming a clip it didn't give, is a failed render too: never written over
    # the card (as before), and never a new card for it either.
    anki = _card(Anki(), lang)
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    job = ledger.job_by_id(row["job_id"])
    rendered = _rendered(tmp_path, lang)
    if broken == "no sentence":
        rendered["fields"]["Sentence"] = ""
    else:
        rendered["files"] = rendered["files"][1:]
    steps = _steps(tmp_path, monkeypatch, anki, rendered)
    done = steps.swap_in_place(lang, job, PICKED, _words(lang), 1, ledger, swap.in_place_row(ledger, row["job_id"]))
    assert done["doubt"] and done["outcomes"][0]["outcome"] == "uncertain"
    assert _kept_in_place(ledger, row) and _no_write(anki)


def test_anki_miner_without_render_still_waits_for_the_update_never_a_retry(ledger, tmp_path, monkeypatch):
    # Why: no `render` is no failure to try again: the swap waits on *Update Anki Miner* (FS-FLIP), as before.
    anki = _card(Anki(), "ja")
    row = _in_place_swap(ledger, "ja", anki, monkeypatch, tmp_path)
    steps = _steps(tmp_path, monkeypatch, anki, None)

    def no_render(*a, **k):
        raise anki_miner.AnkiMinerError("no-render", "This Anki Miner can't render a line (3.11 or later can).")
    monkeypatch.setattr(anki_miner, "render_line", no_render)
    with pytest.raises(runner.Needs) as e:
        steps.swap_in_place("ja", ledger.job_by_id(row["job_id"]), PICKED, _words("ja"), 1, ledger,
                            swap.in_place_row(ledger, row["job_id"]))
    assert e.value.kind == runner.SWAP_UPDATE_NEED and _kept_in_place(ledger, row)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_card_changed_by_hand_still_falls_back_with_its_why(ledger, tmp_path, monkeypatch, lang):
    # Why: a card changed by hand still gets a new card, its reason said (FS-1's hand-edit rule): only a failed render
    # stopped making one.
    anki = _card(Anki(), lang)
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    anki.notes_[900]["fields"]["Sentence"]["value"] = "手で書き換えた文。" if lang == "ja" else "我自己改的句子。"
    steps = _steps(tmp_path, monkeypatch, anki, _rendered(tmp_path, lang))
    assert steps.swap_in_place(lang, ledger.job_by_id(row["job_id"]), PICKED, _words(lang), 1, ledger,
                               swap.in_place_row(ledger, row["job_id"])) is None
    got = swap._rows(ledger, "id = ?", (row["id"],))[-1]
    assert (got["kind"], got["kind_why"]) == (swap.NEW_CARD, swap.HAND_EDITED)


# --------------------------------------------------------------------------- #
# The loop: the batch in doubt is tried again; a second failure is the job's, still in place
# --------------------------------------------------------------------------- #
class _LoopSteps(FakeSteps):
    """The runner's fake steps, the swap's batch the real one (`runner.Steps.swap_in_place`)."""

    def __init__(self, folder, real):
        os.makedirs(folder, exist_ok=True)
        super().__init__(folder)
        self.real = real

    def swap_in_place(self, *a):
        return self.real.swap_in_place(*a)

    def record(self, lang, job, made, mined_at, batch, **k):     # an in-place swap's record names its moves too
        return super().record(lang, job, made, mined_at, batch)


def _mining(ledger, lang, row, steps):
    jid = row["job_id"]
    job = ledger.job_by_id(jid)
    picked = dict(PICKED, words=_words(lang), pairing=fit_check.version(steps.pairing(lang, job)))
    ledger.set_state(jid, "mining", picked=picked)
    return ledger.job_by_id(jid)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_loop_renders_again_after_a_failed_render_and_rewrites_the_card_in_place(ledger, tmp_path, monkeypatch,
                                                                                     lang):
    # Why: the laptop's case end to end — the first render fails, the job goes on (no new card, no word lost), the
    # second rewrites the learner's card in place, its reviews kept.
    anki = _card(Anki(), lang)
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    real = _steps(tmp_path, monkeypatch, anki, None)
    calls = _renders(monkeypatch, _rendered(tmp_path, lang), fails=1)
    steps = _LoopSteps(str(tmp_path / "loop"), real)
    job = _mining(ledger, lang, row, steps)
    runner._mine(steps, ledger, lang, job)
    assert len(calls) == 2 and calls[0] != calls[1], "rendered again, as a new attempt (its own run file)"
    assert _kept_in_place(ledger, row)
    assert runner._outcome(ledger, row["job_id"], _words(lang)[0]) == "made"
    assert ledger.job_by_id(row["job_id"])["state"] == "filling"
    assert anki.notes_[900]["fields"]["Sentence"]["value"] == _rendered(tmp_path, lang)["fields"]["Sentence"]
    assert not any(op[0] == "add_note" for op in anki.log), "the same card, never a new one"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_render_that_fails_twice_fails_the_job_as_any_and_the_swap_stays_in_place(ledger, tmp_path, monkeypatch,
                                                                                     lang):
    # Why: a failure that stays (a video that can't be read) ends as any job's second failure does — named once in
    # *Needs you*, *Try again* renders it again — never as a new card made behind the learner's back.
    anki = _card(Anki(), lang)
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    real = _steps(tmp_path, monkeypatch, anki, None)
    calls = _renders(monkeypatch, _rendered(tmp_path, lang), fails=99)
    steps = _LoopSteps(str(tmp_path / "loop"), real)
    job = _mining(ledger, lang, row, steps)
    with pytest.raises(runner._Finished):
        runner._mine(steps, ledger, lang, job)
    assert len(calls) == 2, "tried twice, as a crashed batch is"
    assert ledger.job_by_id(row["job_id"])["state"] == "failed"
    assert _kept_in_place(ledger, row) and _no_write(anki)
    assert [n["kind"] for n in ledger.needs(lang) if n["job_id"] == row["job_id"]] == ["mine-failed"]
    # the swap's own follow: no card from that episode, so it asks again (another episode next look), never made
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    got = swap._rows(ledger, "id = ?", (row["id"],))[-1]
    assert got["state"] in (swap.ASKED, swap.QUEUED) and got["new_note"] is None and got["kind_why"] is None
    assert row["item_id"] in (json.loads(got["tried"] or "[]")), "the failed episode counted as tried"
    assert not any(op[0] == "add_note" for op in anki.log)


CASES_WORD = {lang: _words(lang)[0]["word"] for lang in ("ja", "zh")}
