"""PRESS-POWER: a journey press (⇄, *Add now*) goes ahead of the background's rules.

Nine pressed cards waited 6–32 minutes for the charger although Connect mines what you asked for on battery: the ask is a
row of `swaps`, and only `swap.look` makes it a job — after the gate that looked for an asked *job*. What each test holds:
the press alone is made on battery (and beside a Generate on a gentle PC), never the unasked episodes; it goes ahead of
its episode's own job while that one waits; its card is among the asked ones at its own job's re-order; hours of
listening still wait for the plug. Real words (fake_steps' WORDS, the Kantan-SL cases), a real ledger and Swap's own look.
"""
import sqlite3

import pytest

from app.connect import runner, sentences, swap
from app.connect.ledger import OPEN, SWAP, Ledger, stamp
from tests.connect.fake_steps import FakeSteps

LINES = {"一生懸命": (1, "一生懸命に走る"), "気配": (2, "人の気配がする"), "約束": (3, "約束を守る"), "勇気": (3, "勇気を出す"),
         "努力": (1, "努力は報われる"), "明天": (1, "我们明天见")}


class Steps(FakeSteps):
    def pick(self, lang, job, video):           # a swap job names its one word
        return super().pick(lang, dict(job, kind="level") if job.get("kind") == SWAP else job, video)

    def order(self, lang, job):
        self.asked = getattr(self, "asked", []) + [swap.asked_first(lang, db_path=self.plan["ledger"])]
        return super().order(lang, job)


@pytest.fixture()
def ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(swap, "states", lambda _l: lambda _w, _r="": None)
    monkeypatch.setattr(swap, "old_card_of", lambda *a, **k: None)
    monkeypatch.setattr(swap, "_resolve_line_id", lambda _s, _l, _id, word=None, line=None: LINES[word])
    monkeypatch.setattr(sentences, "swap_key", lambda _l, word, reading, _own: (word, reading))
    with Ledger(str(tmp_path / "ledger.sqlite")) as book:
        yield book


def _press(ledger, *words, lang="ja"):
    for word in words:
        got = swap.make_card(lang, word, line_id=f"{LINES[word][0]}:10000", by=swap.BY_ADD_NOW, ledger=ledger, wake=False)
        assert got["state"] == swap.ASKED


def _run(ledger, tmp_path, lang="ja", looks=1, **plan):
    steps = Steps(str(tmp_path), dict({"line": {lang: [1, 2, 3]}, "queue": {lang: []},
                                       "ledger": str(tmp_path / "ledger.sqlite")}, **plan))
    return steps, runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=looks)


def _mined(steps):
    return [w for e in steps.log if e[0] == "mine" for w in e[3]]


@pytest.mark.parametrize("why", [runner.ON_BATTERY, runner.GENERATE_FIRST])
@pytest.mark.parametrize("lang, word", [("ja", "気配"), ("zh", "明天")])
def test_a_press_alone_is_made_while_the_rest_waits(ledger, tmp_path, why, lang, word):
    _press(ledger, word, lang=lang)
    steps, _ = _run(ledger, tmp_path, lang, blocked=why)
    assert _mined(steps) == [word]
    assert [r["state"] for r in swap._rows(ledger, "1 = 1")] == [swap.MADE]


def test_nine_presses_are_made_on_battery_ahead_of_their_episodes_own_waiting_jobs(ledger, tmp_path):
    # why: the pre-studied episode's own job waits for the plug: one open job an item held the press behind it
    steps, _ = _run(ledger, tmp_path, queue={"ja": [1, 2, 3]}, blocked=runner.ON_BATTERY)
    assert _mined(steps) == []
    _press(ledger, "一生懸命", "努力", "気配", "約束", "勇気")
    steps, summary = _run(ledger, tmp_path, blocked=runner.ON_BATTERY)
    assert sorted(_mined(steps)) == sorted(["一生懸命", "努力", "気配", "約束", "勇気"])
    assert summary["languages"]["ja"]["waiting"] == {i: runner.ON_BATTERY for i in (1, 2, 3)}
    assert {j["item_id"] for j in ledger.open_jobs("ja") if j["kind"] != SWAP} == {1, 2, 3}, "the episodes still wait"
    steps, _ = _run(ledger, tmp_path)               # the plug back: each episode picks after them
    made = [n["word"] for n in steps.anki.notes().values()]
    assert len(made) == len(set(made)), "never a second card for a pressed word"


def test_nothing_pressed_makes_nothing_on_battery(ledger, tmp_path):
    steps, _ = _run(ledger, tmp_path, queue={"ja": [1, 2]}, blocked=runner.ON_BATTERY)
    assert not [e for e in steps.log if e[0] in ("prepare", "pick", "mine")]


def test_a_pressed_card_is_among_the_asked_ones_at_its_own_jobs_re_order(ledger, tmp_path):
    # why: the ask reads *made* only after its job ended: the last pressed card stayed at its list place in Anki
    _press(ledger, "気配", "約束")
    steps, _ = _run(ledger, tmp_path, blocked=runner.ON_BATTERY)
    notes = {n["word"]: i for i, n in steps.anki.notes().items()}
    assert len(steps.asked) == 2
    assert set(steps.asked[0]) < {notes["気配"], notes["約束"]} and len(steps.asked[0]) == 1
    assert steps.asked[1] == [notes["気配"], notes["約束"]], "in the order pressed"


def test_a_press_while_a_job_runs_goes_next_not_after_every_episode(ledger, tmp_path):
    pressed = []

    def press(_n, job):
        if not pressed:
            pressed.append(job["item_id"])
            _press(ledger, "勇気")
    steps, _ = _run(ledger, tmp_path, queue={"ja": [1, 2]}, on_word=press)
    assert [e[1] for e in steps.log if e[0] == "mine"] == [1, 3, 2]


def test_an_older_ledgers_one_open_job_lets_a_press_beside_the_episodes_job(tmp_path):
    path = str(tmp_path / "ledger.sqlite")
    with Ledger(path) as book:
        book.conn.execute("DROP INDEX one_open_job")
        book.conn.execute("CREATE UNIQUE INDEX one_open_job ON jobs (language, item_id) WHERE state IN "
                          f"({', '.join(repr(s) for s in OPEN)})")
        own = book.queue("ja", 1, "user", None, store_id="s1")
    with Ledger(path) as book:
        press = book.queue_swap("ja", 1, "努力", "", stamp())
        assert press is not None and book.queue_swap("ja", 1, "気配", "", stamp()) is None, "one swap job an item"
        with pytest.raises(sqlite3.IntegrityError):         # the episode's own job is still the only one of its kind
            book.conn.execute("INSERT INTO jobs (language, item_id, state, created_at, updated_at) VALUES "
                              "('ja', 1, 'queued', '', '')")
        with book.transaction():        # (its own time: two `stamp()`s within a clock's tick are one ask)
            assert book.ask("ja", 1, "2026-12-22T09:00:00.000001Z") == ("moved", own), "*Mine now* still reaches the episode's own job"


@pytest.mark.parametrize("kind, waits", [(SWAP, True), ("asked", False)])
def test_hours_of_listening_wait_for_the_plug_for_one_card_never_for_a_mine_now(monkeypatch, kind, waits):
    from contextlib import nullcontext
    from app.connect import anki_miner, library, lineup
    steps = runner.Steps({})
    monkeypatch.setattr(steps, "_open", lambda _l: nullcontext(None))
    monkeypatch.setattr(anki_miner, "can_now", lambda _f: True)
    monkeypatch.setattr(library, "audiobook_of_book", lambda _s, _e: {"lineup": None, "key": "k1", "item_id": 9,
                                                                      "title": "舞姫", "files": []})
    monkeypatch.setattr(lineup, "look", lambda _k: {})
    monkeypatch.setattr(lineup, "running", lambda _k: False)
    monkeypatch.setattr(lineup, "other_running", lambda _k: False)
    monkeypatch.setattr(steps, "_own_timing", lambda *a, **k: None)
    monkeypatch.setattr(steps, "on_battery", lambda: True)
    monkeypatch.setattr(steps, "_miner_profile", lambda *a: None)
    job = {"id": 1, "item_id": 3, "kind": kind, "asked_at": stamp()}
    if waits:
        with pytest.raises(runner.Wait) as e:
            steps.line_up("ja", job, "maihime.epub")
        assert e.value.reason == runner.LINING_UP_BATTERY
    else:
        assert steps.line_up("ja", job, "maihime.epub") is None
