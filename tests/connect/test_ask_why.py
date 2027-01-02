"""A sentence picked on the journey that gives no card says why (ASK-WHY).

The line's ring (*No card yet*) and *Needs you* said *no card could be made from the sentence you picked* for seventeen
different causes: only seven passed their own on. The reasons are the ones the rest of Connect says already
(`pick.REASONS`, `ledger.LEFT_WHY`, the job's own end): no second list here either.

What a wrong answer costs: a learner who can't tell a sound that couldn't be cut from a word they skipped themselves, or a
reason that isn't true. The reported Japanese line, a real Chinese one; the ledger is real.
"""
import pytest

from app.connect import door_routes, pick, runner, swap
from app.connect.ledger import LEFT_WHY
from app.services import needs
from tests.connect.test_card_sent import ledger  # noqa: F401

LINES = {"ja": ("無防備", "そんなに無防備だと　お触りしちゃうぞ～。"), "zh": ("夜市", "今天我们要去台北的夜市吃东西。")}
VAGUE = needs.STRINGS["swap_why"][swap.LINE_FAILED]


def _press(ledger, tmp_path, lang):  # noqa: F811
    """The line pressed and its job made -> (Connect's next look, the ask's row)."""
    from tests.connect import test_kantan_sl_swap as sl
    word, line = LINES[lang]
    srt = tmp_path / f"episode.{lang}.srt"
    srt.write_text(f"1\n00:00:20,000 --> 00:00:23,000\n{line}\n\n", encoding="utf-8")
    sl._lists(lang)
    steps = sl.Steps(subtitle=str(srt))
    got = swap.make_card(lang, word, line_id="3:20000", ledger=ledger, wake=False, by=swap.BY_ADD_NOW)

    def look():
        swap.look(steps, ledger, lang, anki=sl.Anki(), files=5)
        return swap._rows(ledger, "id = ?", (got["id"],))[0]
    row = look()
    assert row["state"] == swap.QUEUED and row["line"] == line, "the line itself is never the reason"
    return look, row


def _ring(lang):
    [shown] = door_routes.swaps_state(lang, None, None)
    assert shown["state"] == "waits"
    return shown["why"]


def _left(ledger, row, why):  # noqa: F811
    ledger.set_state(row["job_id"], "done", picked={"words": [], "left": [
        {"word": row["word"], "reading": row["reading"], "why": why}]})


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("reason", ["unsure", "sung", "name", "grammar", "line-uncut"])
def test_what_the_pick_said_of_the_line_is_what_the_ring_says(ledger, tmp_path, lang, reason):  # noqa: F811
    look, row = _press(ledger, tmp_path, lang)
    _left(ledger, row, pick.REASONS[reason])
    assert look()["state"] == swap.WAITS
    assert _ring(lang) == door_routes.ASK_NONE.format(pick.REASONS[reason])


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("outcome", ["duplicate", "media_failed", "refused", "skipped"])
def test_what_anki_miner_answered_is_what_the_ring_says(ledger, tmp_path, lang, outcome):  # noqa: F811
    look, row = _press(ledger, tmp_path, lang)
    ledger.end_batch(row["job_id"], 1, "done", [{"word": row["word"], "reading": row["reading"], "outcome": outcome,
                                                 "note_id": None, "sentence": row["line"]}], deck="Mining")
    ledger.set_state(row["job_id"], "done")
    assert look()["state"] == swap.WAITS
    # (SAYS-SO: Anki Miner's own card for it is never said under *No card yet*)
    assert _ring(lang) == (f"{LEFT_WHY[outcome]}." if outcome == "duplicate" else door_routes.ASK_NONE.format(LEFT_WHY[outcome]))


@pytest.mark.parametrize("state, reason", [("failed", runner.MINE_FAILED), ("failed", runner.CRASH_FAILED),
                                           ("skipped", runner.MINER_ABSENT)])
def test_a_job_that_stopped_says_what_stopped_it(ledger, tmp_path, state, reason):  # noqa: F811
    look, row = _press(ledger, tmp_path, "ja")
    ledger.set_state(row["job_id"], state, reason=reason)
    assert look()["state"] == swap.WAITS
    assert _ring("ja") == door_routes.ASK_NONE.format(reason)


def test_another_words_job_on_the_same_line_never_gives_this_one_its_reason(ledger, tmp_path):  # noqa: F811
    # why: two words pressed on one line are two jobs of one episode, and the newest one's end was read for both
    look, row = _press(ledger, tmp_path, "ja")
    _left(ledger, row, pick.REASONS["unsure"])
    other = ledger.queue_swap("ja", 3, "触る", "サワル", "2026-12-30T00:00:00Z")
    ledger.set_state(other, "failed", reason=runner.MINE_FAILED)
    look()
    assert _ring("ja") == door_routes.ASK_NONE.format(pick.REASONS["unsure"])


def test_with_no_reason_on_record_the_plain_one_stands_never_a_guess(ledger, tmp_path):  # noqa: F811
    look, row = _press(ledger, tmp_path, "ja")
    ledger.set_state(row["job_id"], "done", reason=runner.NO_WORDS, picked={"words": [], "left": [
        {"word": "触る", "reading": "サワル", "why": pick.REASONS["unsure"]}]})
    assert look()["why"] == swap.LINE_FAILED, "another word's reason is never this one's"
    assert _ring("ja") == door_routes.ASK_NONE.format(VAGUE)


def test_needs_you_says_the_same_reason_and_a_failed_jobs_card_says_it_once(ledger, tmp_path):  # noqa: F811
    look, row = _press(ledger, tmp_path, "ja")
    _left(ledger, row, pick.REASONS["unsure"])
    why = look()["why"]
    [wait] = swap.status_of(ledger.conn, "ja")["waits"]
    [card] = needs._swap_entries({"swaps": {"waits": [wait]}}, set(), set())
    assert [ln.text for ln in card.lines] == [needs.STRINGS["swap_waits_line"].format(word="無防備", why=pick.REASONS["unsure"])]
    failed = {"id": 1, "word": "無防備", "picked": True}
    assert len(needs._failed_swap("Ep 1: stopped", dict(failed, why=why))[1]) == 1
    assert needs._failed_swap("Ep 1: stopped", dict(failed, why=swap.line_failed(runner.MINE_FAILED)))[1] == ()
