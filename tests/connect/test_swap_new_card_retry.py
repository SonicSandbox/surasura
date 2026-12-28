"""SWAP-NEW-CARD (the lead, 2026-12-17; SWAP-FALLBACK's follow-up): a failed render is a retry, never `mine`.

A simple swap whose old card is of Connect's note type gets its new card beside the old one (`Steps.swap_new_card`,
AM-FIX): Anki Miner's `mine` refuses that card as the old card's duplicate. When the swap's render gave no card — Anki
Miner's refusal or crash, the word not found on its line, a note with no sentence or a clip it didn't hand over — the
swap fell to `mine` anyway, to be refused there: a failure that looks like Anki's, a *Needs you* line about a refused
card, and no card. Now such a render is a batch in doubt, as SWAP-FALLBACK made it for the in-place swap: tried again
as any batch, a second failure the job's (the swap's own follow then asks another episode's line). `mine` stays for
the cards Anki takes: an old card of another note type, or one deleted since. Real lines: the simple Swap's CASES
(tests/Test Resources), ja and zh.
"""
import json
import os

import pytest

from app.connect import anki_miner, fit_check, runner, swap
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_am_fix_swap_duplicate import MAPPING, Anki, _simple_swap, _steps, _words
from tests.connect.test_full_swap import _card, _rendered
from tests.connect.test_kantan_sl_swap import Steps, ledger  # noqa: F401

PICKED = {"video": "Toshokan - 05.mkv", "subtitle": "Toshokan - 05.ass"}
MEDIA_FAILED = "Media extraction failed for all words"      # Anki Miner's words on the laptop's failed render


def _renders(monkeypatch, rendered, fails, kind="failed"):
    """Anki Miner's `render`, failing the first `fails` calls with `kind`, then answering with the word's note.
    -> the calls' attempts."""
    calls = []

    def render(*a, **k):
        calls.append(k.get("attempt"))
        if len(calls) <= fails:
            raise anki_miner.AnkiMinerError(kind, MEDIA_FAILED)
        return {(a[5][0]["word"], ""): rendered}
    monkeypatch.setattr(anki_miner, "render_line", render)
    return calls


def _still_new_card(ledger, row):
    got = swap._rows(ledger, "id = ?", (row["id"],))[-1]
    return got["kind"] == swap.NEW_CARD and got["new_note"] is None


def _no_write(anki):
    return not any(op[0] in ("add_note", "store", "update", "delete_media") for op in anki.log)


def _in_doubt(done, lang):
    """The batch's answer a crashed `mine` gives: every word uncertain, the batch in doubt — never None (`mine`)."""
    assert done is not None, "a failed render never sends the swap to `mine` (refused there as a duplicate)"
    assert done["doubt"] and [o["outcome"] for o in done["outcomes"]] == ["uncertain"]
    assert done["outcomes"][0]["word"] == _words(lang)[0]["word"] and done["deck"] == MAPPING.deck


# --------------------------------------------------------------------------- #
# The step: a render with no card is a batch in doubt, never handed to `mine`
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind", ["failed", "refused", "crashed", "timeout", "unreadable"])
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_every_way_render_fails_is_tried_again_never_mined_as_a_duplicate(ledger, tmp_path, monkeypatch, lang, kind):
    # Why: `mine` would refuse this card (its old card holds the word in the same note type), so handing it a failed
    # render's word only turns Anki Miner's failure into a refused card: no card, and the wrong reason said.
    anki = _card(Anki(), lang)
    row = _simple_swap(ledger, lang, anki, monkeypatch)
    steps = _steps(tmp_path, monkeypatch, anki, None)
    calls = _renders(monkeypatch, _rendered(tmp_path, lang), fails=1, kind=kind)
    job = ledger.job_by_id(row["job_id"])
    done = steps.swap_new_card(lang, job, PICKED, _words(lang), 1, ledger, swap.new_card_row(ledger, row["job_id"]))
    _in_doubt(done, lang)
    assert _still_new_card(ledger, row) and _no_write(anki)
    done = steps.swap_new_card(lang, job, PICKED, _words(lang), 2, ledger, swap.new_card_row(ledger, row["job_id"]))
    assert done["outcomes"][0]["outcome"] == "made" and calls == [1, 2], "the next try makes the card beside the old"
    assert [op[0] for op in anki.log].count("add_note") == 1


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_render_that_answers_without_the_word_is_tried_again_never_mined(ledger, tmp_path, monkeypatch, lang):
    # Why: `mine` cuts the same line with the same Anki Miner, and refuses the duplicate besides: no better off.
    anki = _card(Anki(), lang)
    row = _simple_swap(ledger, lang, anki, monkeypatch)
    steps = _steps(tmp_path, monkeypatch, anki, None)          # render answers, the word not among its notes
    done = steps.swap_new_card(lang, ledger.job_by_id(row["job_id"]), PICKED, _words(lang), 1, ledger,
                               swap.new_card_row(ledger, row["job_id"]))
    _in_doubt(done, lang)
    assert _still_new_card(ledger, row) and _no_write(anki)


@pytest.mark.parametrize("broken", ["no sentence", "a clip not handed over"])
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_rendered_note_that_cant_be_added_is_rendered_again_never_mined(ledger, tmp_path, monkeypatch, lang,
                                                                         broken):
    # Why: render's note with no sentence, or naming a clip it didn't give, is a failed render too: never half added
    # (as before), and never handed to `mine` to be refused either.
    anki = _card(Anki(), lang)
    row = _simple_swap(ledger, lang, anki, monkeypatch)
    rendered = _rendered(tmp_path, lang)
    if broken == "no sentence":
        rendered["fields"]["Sentence"] = ""
    else:
        os.remove(rendered["files"][0])
    steps = _steps(tmp_path, monkeypatch, anki, rendered)
    monkeypatch.setattr(steps, "_media_key", lambda lang, job: None)        # render's own names kept
    done = steps.swap_new_card(lang, ledger.job_by_id(row["job_id"]), PICKED, _words(lang), 1, ledger,
                               swap.new_card_row(ledger, row["job_id"]))
    _in_doubt(done, lang)
    assert _still_new_card(ledger, row) and _no_write(anki)


@pytest.mark.parametrize("why", ["another note type", "deleted"])
def test_a_card_anki_would_take_is_still_mined_as_before(ledger, tmp_path, monkeypatch, why):
    # Why: only the old card of Connect's note type is `mine`'s duplicate: any other is mined as before (nothing
    # rendered), the retry is for the duplicate's render alone.
    anki = _card(Anki(), "zh")
    row = _simple_swap(ledger, "zh", anki, monkeypatch)
    renders = []
    steps = _steps(tmp_path, monkeypatch, anki, _rendered(tmp_path, "zh"), renders)
    if why == "another note type":
        anki.notes_[900]["modelName"] = "Chinese (recognition)"
    else:
        del anki.notes_[900]
    assert steps.swap_new_card("zh", ledger.job_by_id(row["job_id"]), PICKED, _words("zh"), 1, ledger, row) is None
    assert renders == [] and _no_write(anki)


def test_anki_miner_without_render_still_waits_for_the_update_never_a_retry(ledger, tmp_path, monkeypatch):
    # Why: no `render` is no failure to try again: the swap waits on *Update Anki Miner* (AM-FIX 2), as before.
    anki = _card(Anki(), "zh")
    row = _simple_swap(ledger, "zh", anki, monkeypatch)
    steps = _steps(tmp_path, monkeypatch, anki, None)
    _renders(monkeypatch, None, fails=1, kind="no-render")
    with pytest.raises(runner.Needs) as e:
        steps.swap_new_card("zh", ledger.job_by_id(row["job_id"]), PICKED, _words("zh"), 1, ledger, row)
    assert e.value.kind == runner.SWAP_UPDATE_NEED and _no_write(anki)


# --------------------------------------------------------------------------- #
# The loop: the batch in doubt is tried again; a second failure is the job's, `mine` never asked
# --------------------------------------------------------------------------- #
class _LoopSteps(FakeSteps):
    """The runner's fake steps, the swap's batch the real one (`runner.Steps.swap_new_card`); the fake `mine` refuses
    the swap's word, as Anki Miner refuses the old card's duplicate."""

    def __init__(self, folder, real, word):
        os.makedirs(folder, exist_ok=True)
        super().__init__(folder)
        self.real = real
        self.plan["refuse_words"] = [word]

    def swap_new_card(self, *a):
        return self.real.swap_new_card(*a)

    def record(self, lang, job, made, mined_at, batch, **k):
        return super().record(lang, job, made, mined_at, batch)


def _mining(ledger, lang, row, steps):
    jid = row["job_id"]
    job = ledger.job_by_id(jid)
    picked = dict(PICKED, words=_words(lang), pairing=fit_check.version(steps.pairing(lang, job)),
                  profile="p1")             # the fake `mine` reaches its refusal (no re-pick) if it is ever asked
    ledger.set_state(jid, "mining", picked=picked)
    return ledger.job_by_id(jid)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_loop_renders_again_after_a_failed_render_and_adds_the_card_beside_the_old_one(ledger, tmp_path,
                                                                                          monkeypatch, lang):
    # Why: the failure end to end — the first render fails, the job goes on (never `mine`, no word lost), the second
    # adds the new card beside the learner's old one.
    anki = _card(Anki(), lang)
    row = _simple_swap(ledger, lang, anki, monkeypatch)
    real = _steps(tmp_path, monkeypatch, anki, None)
    calls = _renders(monkeypatch, _rendered(tmp_path, lang), fails=1)
    steps = _LoopSteps(str(tmp_path / "loop"), real, _words(lang)[0]["word"])
    job = _mining(ledger, lang, row, steps)
    runner._mine(steps, ledger, lang, job)
    assert len(calls) == 2 and calls[0] != calls[1], "rendered again, as a new attempt (its own run file)"
    assert not [e for e in steps.log if e[0] == "mine"], "never handed to `mine`"
    assert runner._outcome(ledger, row["job_id"], _words(lang)[0]) == "made"
    assert ledger.job_by_id(row["job_id"])["state"] == "filling"
    assert [op[0] for op in anki.log].count("add_note") == 1, "one new card, beside the old one"
    new = ledger.conn.execute("SELECT note_id FROM outcomes WHERE job_id = ?", (row["job_id"],)).fetchone()[0]
    assert new != 900
    assert anki.notes_[new]["fields"]["Sentence"]["value"] == _rendered(tmp_path, lang)["fields"]["Sentence"]
    assert anki.notes_[900]["fields"]["Sentence"]["value"] != _rendered(tmp_path, lang)["fields"]["Sentence"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_render_that_fails_twice_fails_the_job_as_any_and_never_mines(ledger, tmp_path, monkeypatch, lang):
    # Why: a failure that stays (a video that can't be read) ends as any job's second failure does — named once in
    # *Needs you* (its word's line: UKAI-FOLLOW), *Try again* renders again — never as `mine`'s refused duplicate.
    anki = _card(Anki(), lang)
    row = _simple_swap(ledger, lang, anki, monkeypatch)
    real = _steps(tmp_path, monkeypatch, anki, None)
    calls = _renders(monkeypatch, _rendered(tmp_path, lang), fails=99)
    steps = _LoopSteps(str(tmp_path / "loop"), real, _words(lang)[0]["word"])
    job = _mining(ledger, lang, row, steps)
    with pytest.raises(runner._Finished):
        runner._mine(steps, ledger, lang, job)
    assert len(calls) == 2, "tried twice, as a crashed batch is"
    assert not [e for e in steps.log if e[0] == "mine"], "never handed to `mine`"
    assert ledger.job_by_id(row["job_id"])["state"] == "failed"
    assert _still_new_card(ledger, row) and _no_write(anki)
    assert [n["kind"] for n in ledger.needs(lang) if n["job_id"] == row["job_id"]] == ["mine-failed"]
    # the swap's own follow: no card from that episode, so it asks again (another episode next look), never made
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    got = swap._rows(ledger, "id = ?", (row["id"],))[-1]
    assert got["state"] in (swap.ASKED, swap.QUEUED) and got["new_note"] is None
    assert row["item_id"] in json.loads(got["tried"] or "[]"), "the failed episode counted as tried"
    assert not any(op[0] == "add_note" for op in anki.log)


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("named", [True, False])
def test_a_swap_failed_twice_names_its_word_and_the_next_episode_in_needs_you(ledger, tmp_path, monkeypatch, lang,
                                                                              named):
    # Why: a swap's second failure is not an episode's cards stopped half way (*Try again makes the rest*): it is one
    # word's new sentence, and the swap asks another episode next by itself — the line says which word and what comes
    # next (UKAI-FOLLOW item 4; PROVISIONAL words). A pick that kept no word reads "Its".
    anki = _card(Anki(), lang)
    row = _simple_swap(ledger, lang, anki, monkeypatch)
    real = _steps(tmp_path, monkeypatch, anki, None)
    _renders(monkeypatch, _rendered(tmp_path, lang), fails=99)
    word = _words(lang)[0]["word"]
    steps = _LoopSteps(str(tmp_path / "loop"), real, word)
    job = _mining(ledger, lang, row, steps)
    if not named:
        ledger.set_state(job["id"], "mining", picked=dict(ledger.picked(job["id"]), words=[]))
        job = ledger.job_by_id(job["id"])
    with pytest.raises(runner._Finished):
        runner._fail_mining(steps, ledger, lang, job)
    [need] = [n for n in ledger.needs(lang) if n["job_id"] == row["job_id"]]
    title = steps.title(lang, job) or "An episode"
    assert need["kind"] == "mine-failed", "Try again stays the row's way on"
    assert need["say"] == runner.SWAP_FAILED_SAY.format(
        title=title, whose=f"「{word}」's" if named else "Its", next=runner.SWAP_NEXT["other"])
    assert (word in need["say"]) is named and "episode" not in need["say"]
    assert "Anki Miner stopped" not in need["say"], "a word its dictionary lacks fails the same way: nothing stopped"


@pytest.mark.parametrize("by, line_id, tried, after", [
    ("flag", None, [], "other"), ("flag", None, [1, 2], "none"), ("journey", "7:1000", [], "same"),
    ("journey", "7:1000", ["it", "it"], "none")])
def test_what_a_failed_swap_says_comes_next_is_what_the_swap_does(ledger, tmp_path, monkeypatch, by, line_id, tried,
                                                                  after):
    """Why: *another episode is tried next* was said of a line the learner had pressed, which never gives way to
    another, and of a swap that had tried all it may."""
    row = _simple_swap(ledger, "ja", _card(Anki(), "ja"), monkeypatch)
    item = ledger.job_by_id(row["job_id"])["item_id"]
    swap._set(ledger, row["id"], by=getattr(swap, "BY_JOURNEY") if by == "journey" else row["by"], line_id=line_id,
              tried=json.dumps([item if t == "it" else t for t in tried]))
    assert swap.after_failed(ledger, ledger.job_by_id(row["job_id"])) == after
    swap._set(ledger, row["id"], next_line=json.dumps({"line_id": "8:2000"}))      # a newer line pressed meanwhile
    assert swap.after_failed(ledger, ledger.job_by_id(row["job_id"])) == "other"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_episodes_job_failed_twice_keeps_anki_miners_own_line(ledger, tmp_path, lang):
    # Why: only a swap's job reads as a word's new sentence; any other episode's second failure keeps its line.
    steps = FakeSteps(str(tmp_path))
    job = ledger.job_by_id(ledger.queue(lang, 7, "user", None, store_id="store-1"))
    ledger.set_state(job["id"], "mining", picked=dict(PICKED, words=_words(lang)))
    job = ledger.job_by_id(job["id"])
    with pytest.raises(runner._Finished):
        runner._fail_mining(steps, ledger, lang, job)
    [need] = [n for n in ledger.needs(lang) if n["job_id"] == job["id"]]
    assert need["say"] == runner.MINE_FAILED_SAY.format(title=steps.title(lang, job) or "An episode")
