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
from types import SimpleNamespace

import pytest

from app.connect import feed, runner, status, swap, swap_queue
from app.connect.ledger import SWAP, Ledger
from app.services import view_rows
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


TOP_UP_WORDS = {"ja": [("一生懸命", "イッショウケンメイ"), ("気配", "ケハイ")],
                "zh": [("认识", "rènshi"), ("突然", "tūrán")]}
IN_ANKI = view_rows.Status("in_anki", "2", "", "ok")


def _topped_nothing(tmp_path, lang):
    """Item 1 mined (its two words' cards made), then a *Mine the new words* press naming one of them — carded by then:
    its job ends `done`, NO_WORDS, no card -> (the ledger's path, the press's job id)."""
    from app.connect import level
    db = str(tmp_path / "ledger.sqlite")
    plan = {"line": {lang: [1]}, "queue": {lang: [1]}, "words": {"1": TOP_UP_WORDS[lang]}}
    with Ledger(db) as ledger:
        runner.run({}, [lang], steps=SwapSteps(str(tmp_path), plan), ledger=ledger, sleep=lambda s: None, looks=1)
        assert ledger.mined_items(lang) == {1}
        with ledger.transaction():
            top = ledger.queue_level(lang, 1, {TOP_UP_WORDS[lang][0]}, source=level.TOP_UP_PRESS,
                                     store_id="store-1", asked_at="2026-12-03T07:19:00")
        again = SwapSteps(str(tmp_path), {"line": {lang: [1]}, "queue": {lang: []}})
        runner.run({}, [lang], steps=again, ledger=ledger, sleep=lambda s: None, looks=1)
        ended = ledger.job_by_id(top)
    assert ended["state"] == "done" and ended["reason"] == runner.NO_WORDS, ended
    return db, top


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_top_up_press_whose_words_have_cards_by_then_says_so(tmp_path, monkeypatch, lang):
    # Why: the press said "its new words' cards come next"; its job then found every word it named already carded
    # (the pick's carded set: `runner.NO_WORDS`) and ended `done` with no card. The learner saw the swaps, then nothing
    # (the mine asked for looked as if it never ran). Kura-NT's *Nothing new to mine* (`status._nothing`) leaves out
    # every `level` job and every episode that ever made a card — so the episode said nothing. Now the record names it
    # (`topped`), the feed gives it Kura-NT's kind marked as the press's, and its ✓ reads *Nothing new to mine* — on
    # the episode's line and on its row (a movie's or an episode's row is its one part), no new words.
    monkeypatch.setattr(runner, "_swap_look", lambda *a, **k: None)
    db, _top = _topped_nothing(tmp_path, lang)
    rec = status.read(languages=[lang], path=db)["languages"][lang]
    assert rec["topped"] == [1] and rec["nothing"] == [], rec
    assert status.nothing(lang, path=db) == [], "the journey's rail reads Kura-NT's list alone: unchanged"
    item = feed.build(status.read(languages=[lang], path=db), lang).items[1]
    assert (item.kind, item.source) == (feed.NOTHING, feed.TOPPED)
    st = view_rows._connected(IN_ANKI, item, "video")
    assert (st.kind, st.label, st.tip) == ("nothing", "Nothing new to mine", view_rows.STRINGS["tip_nothing"])
    one = [SimpleNamespace(id=1, cards=2, deleted=False, online=None)]
    assert view_rows._row_connected(IN_ANKI, one, {1: item}, "video").kind == "nothing"
    two = one + [SimpleNamespace(id=2, cards=3, deleted=False, online=None)]    # a show: Ep 2 has no Connect item
    assert view_rows._row_connected(IN_ANKI, two, {1: item}, "video").label == "Nothing new to mine"
    assert view_rows._row_connected(IN_ANKI, two, {1: item, 2: item}, "video").label == "Nothing new to mine · 2"


def test_a_later_job_of_the_episode_takes_the_nothing_away(tmp_path, monkeypatch):
    # Why: the line says what the last press did, never for ever — a raise (or *Mine again*) queued after it is the
    # episode's newest job: open, its own status; ended, the ✓ is its own again.
    from app.connect import level
    monkeypatch.setattr(runner, "_swap_look", lambda *a, **k: None)
    db, _top = _topped_nothing(tmp_path, "ja")
    with Ledger(db) as ledger:
        with ledger.transaction():
            ledger.queue_level("ja", 1, {("溜め息", "タメイキ")}, source=level.TOP_UP, store_id="store-1")
        assert status.read(languages=["ja"], path=db)["languages"]["ja"]["topped"] == [], "open: its own status"
        runner.run({}, ["ja"], steps=SwapSteps(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": []}}),
                   ledger=ledger, sleep=lambda s: None, looks=1)
    assert status.read(languages=["ja"], path=db)["languages"]["ja"]["topped"] == []


def test_a_top_up_press_that_made_a_card_or_a_raise_that_made_none_is_no_nothing(tmp_path, monkeypatch):
    # Why: only the press's own empty end is said — a press that made its card is the ✓'s; a level raise Connect
    # queued by itself that found nothing (Kura-NT: "a level raise says nothing") stays silent as before.
    from app.connect import level
    monkeypatch.setattr(runner, "_swap_look", lambda *a, **k: None)
    db = str(tmp_path / "ledger.sqlite")
    plan = {"line": {"ja": [1]}, "queue": {"ja": [1]}, "words": {"1": TOP_UP_WORDS["ja"]}}
    with Ledger(db) as ledger:
        runner.run({}, ["ja"], steps=SwapSteps(str(tmp_path), plan), ledger=ledger, sleep=lambda s: None, looks=1)
        for source, words in ((level.TOP_UP, TOP_UP_WORDS["ja"][0]), (level.TOP_UP_PRESS, ("溜め息", "タメイキ"))):
            with ledger.transaction():
                job = ledger.queue_level("ja", 1, {words}, source=source, store_id="store-1",
                                         asked_at="2026-12-03T07:19:00" if source == level.TOP_UP_PRESS else None)
            runner.run({}, ["ja"], steps=SwapSteps(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": []}}),
                       ledger=ledger, sleep=lambda s: None, looks=1)
            assert status.read(languages=["ja"], path=db)["languages"]["ja"]["topped"] == [], (source, ledger.job_by_id(job))


def test_the_feeds_mark_is_the_presses_source():
    # Why: the feed marks a NOTHING item as the press's by `level.TOP_UP_PRESS`'s own value (feed is a light module:
    # it never imports level) — one renamed without the other would say nothing again.
    from app.connect import level
    assert feed.TOPPED == level.TOP_UP_PRESS


def _waits_row(ledger, tried_at):
    """A journey *Add now* ask that found no line: `WAITS`, tried at `tried_at` (seconds since the epoch)."""
    got = swap.make_card("ja", "溜め息", line_id=None, by=swap.BY_ADD_NOW, ledger=ledger, wake=False,
                         state_of=lambda _w, _r: None)
    swap._set(ledger, got["id"], state=swap.WAITS, why=swap.TRIED, tried_at=tried_at, tried_files=40)
    return got["id"]


def test_a_swap_that_waits_and_isnt_due_keeps_the_look_idle(tmp_path, monkeypatch):
    # Why: a word with no other line waits (`WAITS`) and is tried again only after RETRY_S or a newer Generate
    # (`swap._due`). Read as work, every Connect start would prepare (a sync, maybe a Generate) for nothing (S19).
    import time
    monkeypatch.setattr(swap, "_generated_at", lambda: time.time() - 3600)     # the list written before the try
    seen = _looked(monkeypatch)
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        _waits_row(ledger, time.time() - 60)
        assert swap.due(ledger, "ja") is False
        runner.run({}, ["ja"], steps=SwapSteps(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": []}}),
                   ledger=ledger, sleep=lambda s: None, looks=1)
    assert seen == []


@pytest.mark.parametrize("why", ["generated", "retry"])
def test_a_waiting_swap_whose_time_came_is_looked_at(tmp_path, monkeypatch, why):
    # Why: NEEDS-FIX — a waiting ask is tried again after each Generate (the list may have its line now) and after
    # RETRY_S: with no episode job open that try must still come.
    import time
    now = time.time()
    monkeypatch.setattr(swap, "_generated_at", lambda: now - 5 if why == "generated" else now - 9 * 3600)
    seen = _looked(monkeypatch)
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        _waits_row(ledger, now - 60 if why == "generated" else now - swap.RETRY_S - 60)
        assert swap.due(ledger, "ja") is True
        runner.run({}, ["ja"], steps=SwapSteps(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": []}}),
                   ledger=ledger, sleep=lambda s: None, looks=1)
    assert seen == ["ja"]


def test_a_queue_entry_already_asked_is_not_new_work(tmp_path):
    # Why: the queue's entry stays `waiting` while its ask is a job or waits for a line — only an entry with no ask
    # yet is new work (else every start would read the language again for an ask already in hand).
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        entry = swap_queue.add("ja", "気配", 9002, 902, "sync-2")
        assert swap.due(ledger, "ja") is True, "a green flag the sync queued, no ask yet"
        got = swap.make_card("ja", "気配", old_note=902, old_card=9002, ref=entry["id"], ledger=ledger, wake=False,
                             state_of=lambda _w, _r: None)
        assert swap.due(ledger, "ja") is True, "asked, not started"
        swap._set(ledger, got["id"], state=swap.QUEUED)
        assert swap.due(ledger, "ja") is False, "its job is open: the open job is the work"


def test_an_unreadable_queue_is_no_work_and_no_error(tmp_path, monkeypatch):
    # Why: the gate never stops a run — a queue file that can't be read is none (the look reads it at the next job).
    import os
    os.makedirs(os.path.dirname(swap_queue.path("ja")), exist_ok=True)
    with open(swap_queue.path("ja"), "w", encoding="utf-8") as f:
        f.write("{not json")
    seen = _looked(monkeypatch)
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        assert swap.due(ledger, "ja") is False
        runner.run({}, ["ja"], steps=SwapSteps(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": []}}),
                   ledger=ledger, sleep=lambda s: None, looks=1)
    assert seen == []


@pytest.mark.parametrize("payoff, kicked", [({"sync": "1", "known": 0, "swap": 2, "ignored": 0}, True),
                                            ({"sync": "1", "known": 3, "swap": 0, "ignored": 1}, False),
                                            (None, False)], ids=["swaps-queued", "no-swap", "nothing-read"])
def test_a_sync_that_queued_a_swap_starts_connect(monkeypatch, payoff, kicked):
    # Why: the sync only queues the swap; Connect makes it. A sync that queued one starts Connect as a mine press does
    # (`kick.kick`: its own gates — Connect on, not paused, no update staged; running, a wake). A sync that queued none
    # starts nothing (S19).
    from app import anki_sync, settings_manager
    from app.connect import kick, review_loop
    calls = []
    monkeypatch.setattr(settings_manager, "connect_on", lambda s: True)
    monkeypatch.setattr(review_loop, "read", lambda *a, **k: {"marked": [], "loop": payoff} if payoff else {})
    monkeypatch.setattr(kick, "kick", lambda settings, videos=False: calls.append(settings))
    settings = {"connect_enabled": True}
    anki_sync.read_known_signal("ja", "http://127.0.0.1:8765", ["日本語"], ["Word"], settings)
    assert calls == ([settings] if kicked else [])


def test_a_sync_with_connect_off_neither_reads_nor_starts(monkeypatch):
    # Why: the loop and its start belong to Connect's switch (`connect_on`): off, nothing is asked of Anki or started.
    from app import anki_sync, settings_manager
    from app.connect import kick, review_loop
    monkeypatch.setattr(settings_manager, "connect_on", lambda s: False)
    monkeypatch.setattr(review_loop, "read", lambda *a, **k: pytest.fail("read with Connect off"))
    monkeypatch.setattr(kick, "kick", lambda *a, **k: pytest.fail("started with Connect off"))
    assert anki_sync.read_known_signal("ja", "http://127.0.0.1:8765", ["日本語"], ["Word"], {}) is None


def test_a_start_that_fails_never_fails_the_sync(monkeypatch):
    # Why: the swaps stand queued; Connect's next start makes them — the sync's own answer is returned as it was.
    from app import anki_sync, settings_manager
    from app.connect import kick, review_loop
    got = {"marked": [], "loop": {"sync": "1", "known": 0, "swap": 1, "ignored": 0}}
    monkeypatch.setattr(settings_manager, "connect_on", lambda s: True)
    monkeypatch.setattr(review_loop, "read", lambda *a, **k: got)

    def broken(*_a, **_k):
        raise OSError("surasura-cli.exe couldn't start")
    monkeypatch.setattr(kick, "kick", broken)
    assert anki_sync.read_known_signal("ja", "http://127.0.0.1:8765", ["日本語"], ["Word"], {}) is got


def test_a_swap_asked_while_the_run_looked_gets_one_more_pass(tmp_path, monkeypatch):
    # Why: an ask made during a pass (a *Bad card* answer, a journey ⇄: `make_card` wakes the running Connect) must not
    # end the run that has no episode job: the wake buys one more pass, which makes it (the end check counts a waiting
    # swap as it counts an open job).
    seen = _looked(monkeypatch)
    wakes = iter([False, True])         # the look's own read: no wake yet; the end check: the ask's wake

    def gone_look(steps, lang):         # the pass with nothing to mine: the ask comes in meanwhile
        swap_queue.add(lang, "気配", 9003, 903, "sync-3")
    monkeypatch.setattr(runner, "_gone_look", gone_look)
    monkeypatch.setattr(runner, "_woken", lambda *a: next(wakes, False))
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        summary = runner.run({}, ["ja"], steps=SwapSteps(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": []}}),
                             ledger=ledger, sleep=lambda s: None, looks=3)
    assert seen == ["ja"] and summary["looks"] == 2, summary


def test_a_new_green_beside_swaps_made_before_is_work_and_a_broken_entry_is_not(tmp_path):
    # Why: the usual case after the first swap — the ledger already holds swaps (made, here), and the sync queues a new
    # green: its entry, with no ask yet, is work. An entry with no id (a hand-edited or damaged queue) can never be
    # asked by `look` under its id: never work, or every start would read the language again for it.
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        first = swap_queue.add("ja", "一生懸命", 9001, 901, "sync-1")
        made = swap.make_card("ja", "一生懸命", old_note=901, old_card=9001, ref=first["id"], ledger=ledger, wake=False,
                              state_of=lambda _w, _r: None)
        swap._set(ledger, made["id"], state=swap.MADE, new_note=991)
        swap_queue.made("ja", first["id"], 991)
        assert swap.due(ledger, "ja") is False, "made: nothing waits"
        swap_queue._save("ja", swap_queue.load("ja") + [{"word": "気配", "card": 9002, "note": 902,
                                                         "state": swap_queue.WAITING}])
        assert swap.due(ledger, "ja") is False, "an entry with no id"
        assert swap_queue.add("ja", "溜め息", 9004, 904, "sync-4") is not None
        assert swap.due(ledger, "ja") is True, "a new green beside the made swap"
