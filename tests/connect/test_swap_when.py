"""SWAP-WHEN (findings first, 3.0.23): when a swap the review loop queued is made, and what a mine press does beside it.

The review loop only *queues* a swap at the known-words sync (`review_loop.read` -> `swap_queue.add`); the queue's
entries become Connect jobs only in `runner._swap_look` (`swap.look`), which `runner._language` calls — and the loop
calls `_language` only for a language with an open job (`runner.run`: `if not _open_jobs(...): continue`). So a
green flag read at a sync with no episode to mine waits until something else gives Connect a job (a tester: the swaps
were made only after a mine press on an episode already mined).

What each test holds still:
- **a queued swap is made with no other job** (RED at 5dbb9c8e: the swap queue is never looked at while no job is open);
- **a mine press beside waiting swaps still runs** (green: the asked episode's job is mined after the swaps' jobs, in
  the same pass — the press is never dropped by the swaps).

Real words (fake_steps' WORDS, real Japanese) and a real ledger; Anki and Anki Miner are the fake steps.
"""
import pytest

from app.connect import runner, swap, swap_queue
from app.connect.ledger import SWAP, Ledger
from tests.connect.fake_steps import FakeSteps


class SwapSteps(FakeSteps):
    def pick(self, lang, job, video):           # a swap job names its one word (as `verbs.pick` reads it for the job)
        if job.get("kind") == SWAP:
            job = dict(job, kind="level")
        return super().pick(lang, job, video)


def _looked(monkeypatch, then=None):
    """`runner._swap_look` spied on: the languages it was called for (and `then`, the look's own work, run once)."""
    seen = []

    def look(steps, ledger, lang, store_now):
        seen.append(lang)
        if then is not None and len(seen) == 1:
            then(ledger, lang, store_now)
    monkeypatch.setattr(runner, "_swap_look", look)
    return seen


@pytest.mark.parametrize("by", ["loop", "journey"])
def test_a_waiting_swap_is_looked_at_with_no_episode_to_mine(tmp_path, monkeypatch, by):
    # Why: the tester's case — every episode mined, cards suspended + green on the phone, a sync. The swap queue holds
    # the ask; nothing else is open. Connect's run must turn it into a job (swap.look), never leave it until a mine
    # press happens to open one. RED today: `run` skips the language before `_language` (and its swap look) is reached.
    # The journey's ⇄ / *Add now* and *Bad card* ask through `swap.make_card` (a `swaps` row, asked, and a wake): the
    # same look turns it into a job, so the same gate holds it.
    seen = _looked(monkeypatch)
    steps = SwapSteps(str(tmp_path), {"line": {"ja": [1, 2, 3]}, "queue": {"ja": []}})
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        if by == "loop":
            assert swap_queue.add("ja", "一生懸命", 9001, 901, "sync-1") is not None
        else:
            got = swap.make_card("ja", "一生懸命", line_id="2:10000", by=swap.BY_ADD_NOW, ledger=ledger, wake=False,
                                 state_of=lambda _w, _r: None)
            assert got["state"] == swap.ASKED, got
        assert ledger.open_jobs("ja") == []
        runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
    assert seen == ["ja"], "a waiting swap is looked at by the run even when no episode job is open"


def test_no_waiting_swap_and_no_job_is_an_idle_look(tmp_path, monkeypatch):
    # Why: the fix must stay cheap — with nothing queued and nothing to mine the look stays idle (charter S19).
    seen = _looked(monkeypatch)
    steps = SwapSteps(str(tmp_path), {"line": {"ja": [1, 2, 3]}, "queue": {"ja": []}})
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
        assert ledger.open_jobs("ja") == []
    assert seen == []


@pytest.mark.parametrize("swap_item", [2, 1], ids=["swap-on-another-episode", "swap-on-the-asked-episode"])
def test_a_mine_press_beside_waiting_swaps_is_mined_after_them_in_the_same_run(tmp_path, monkeypatch, swap_item):
    # Why: the tester's second point — the press that let the swaps go must still be mined. The press is an ask
    # (*Mine again*: `Ledger.ask`, a job of kind `asked`); the look turns the waiting green into a swap job (as
    # `swap.look` does, its ask time after the press: it goes first). Both must end done in the same run; a swap
    # whose line is in the asked episode itself waits for it (one open job an item), never takes the ask's place.
    assert swap_queue.add("ja", "一生懸命", 9001, 901, "sync-1") is not None
    queued = {}

    def make(ledger, lang, store_now):
        with ledger.transaction():
            queued["swap"] = ledger.queue_swap(lang, swap_item, "一生懸命", "イッショウケンメイ", "2026-12-03T07:20:00",
                                               store_id=store_now)
    seen = _looked(monkeypatch, then=make)
    steps = SwapSteps(str(tmp_path), {"line": {"ja": [1, 2, 3]}, "queue": {"ja": []}})
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        with ledger.transaction():
            got = ledger.ask("ja", 1, "2026-12-03T07:19:00", store_id="store-1")
        assert got is not None and got[0] == "queued"
        asked = got[1]
        runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda s: None, looks=2)
        jobs = {j["id"]: j for j in ledger.jobs("ja")}
    assert "ja" in seen
    assert jobs[asked]["state"] == "done", jobs[asked]
    if swap_item == 1:
        assert queued["swap"] is None, "the asked episode's open job holds it: the swap waits for the next look"
    else:
        assert jobs[queued["swap"]]["state"] == "done", jobs[queued["swap"]]


def test_a_top_up_press_beside_waiting_swaps_is_mined_after_them(tmp_path, monkeypatch):
    # Why: the tester's press was the episode's ⋯ *Mine the new words* (`actions.top_up`: a `level` job of source
    # `top-up-press` with the press's time). The swaps the press let go (their ask newer: first) must not take its
    # place: it is mined in the same run.
    from app.connect import level
    assert swap_queue.add("ja", "気配", 9001, 901, "sync-1") is not None
    queued = {}

    def make(ledger, lang, store_now):
        with ledger.transaction():
            queued["swap"] = ledger.queue_swap(lang, 2, "気配", "ケハイ", "2026-12-03T07:20:00", store_id=store_now)
    _looked(monkeypatch, then=make)
    steps = SwapSteps(str(tmp_path), {"line": {"ja": [1, 2, 3]}, "queue": {"ja": []}})
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        with ledger.transaction():
            top = ledger.queue_level("ja", 1, {("走り出す", "ハシリダス")}, source=level.TOP_UP_PRESS,
                                     store_id="store-1", asked_at="2026-12-03T07:19:00")
        runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda s: None, looks=2)
        jobs = {j["id"]: j for j in ledger.jobs("ja")}
    assert jobs[queued["swap"]]["state"] == "done"
    assert jobs[top]["state"] == "done" and jobs[top].get("reason") != runner.NO_WORDS, jobs[top]
    assert ("pick", 1) in steps.log, "the pressed episode's job was picked, not only the swap's"


def test_a_top_up_press_whose_words_have_cards_by_then_says_so(tmp_path, monkeypatch):
    # Why: the press said "its new words' cards come next"; its job then found every word it named already carded
    # (the pick's carded set: `runner.NO_WORDS`) and ended `done` with no card. The learner saw the swaps, then nothing:
    # (the mine asked for looked as if it never ran). Kura-NT's *Nothing new to mine* (`status._nothing`) leaves out every `level` job and
    # every episode that ever made a card — so a mined episode's top-up that made nothing is said nowhere.
    # RED at 5dbb9c8e. (The words and where they show are Sonic's: this test pins only that the record says it.)
    from app.connect import level, status
    monkeypatch.setattr(runner, "_swap_look", lambda *a, **k: None)
    db = str(tmp_path / "ledger.sqlite")
    with Ledger(db) as ledger:
        first = SwapSteps(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": [1]}})
        runner.run({}, ["ja"], steps=first, ledger=ledger, sleep=lambda s: None, looks=1)     # its first mining
        assert ledger.mined_items("ja") == {1}
        with ledger.transaction():
            top = ledger.queue_level("ja", 1, {("一生懸命", "イッショウケンメイ")}, source=level.TOP_UP_PRESS,
                                     store_id="store-1", asked_at="2026-12-03T07:19:00")
        again = SwapSteps(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": []}})
        runner.run({}, ["ja"], steps=again, ledger=ledger, sleep=lambda s: None, looks=1)
        ended = ledger.job_by_id(top)
    assert ended["state"] == "done" and ended["reason"] == runner.NO_WORDS, ended
    assert 1 in status.nothing("ja", path=db), "the press that made nothing is said on its episode"
