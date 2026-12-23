"""PRESTUDY-NEW's Connect half (3.0.27; tracks/window/work/prestudy-new/SPEC.md §5; Sonic's answers 12-10).

With *Mine only episodes I've pre-studied* on, a word that joined a pre-studied episode's list after its mark — not
looked at yet — waits: Connect makes no card for it until he steps onto it in the journey. The bug this closes (12-10,
MINED-ONE § 4): the gate asked only "is the episode marked", so a raise's top-up (`level.TOP_UP`) mined words he never
looked at. One rule, read from the store (`Store.prestudy_waiting`, written by Generate's draw):

  * the raise names no waiting word (`level.check(waiting=)`);
  * a pick for a job the switch holds leaves each waiting word out, with the reason `waiting` (`pick.REASONS`) — never
    a refusal (no outcome, no *Words it won't mine again*);
  * a press is the yes for that press only (answer 4): *Mine now* / *Mine anyway* / an ask mine them; the hold flag is
    never left on for them, and words that join later wait again (the flag is set per job);
  * a step (`episode/seen`) on a waiting word tops it up (`level.top_up_seen`) and kicks Connect; a top-up a busy
    ledger or another open job held stays owed — a job that held words looks again at its end, Connect's look too.

What a wrong answer would cost a learner: cards for words he never looked at (the thing he asked to avoid); a word he
stepped onto that never gets its card; a *Mine now* that makes fewer cards than he asked for; a held word recorded as
one Connect won't mine again.

Real Japanese and Chinese subtitles and list words; the runner tests use `FakeSteps`. Never a live Anki.
"""
import os

import pytest

from app import analyzer, cues, settings_manager
from app.connect import level, library, pick, runner
from app.connect.ledger import LEVEL, Ledger
from app.services import prestudied
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)
from tests.connect.fake_steps import FakeSteps

RESOURCES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Test Resources")
EPISODES = {"ja": os.path.join(RESOURCES, "ja", "library_episode.ass"),
            "zh": os.path.join(RESOURCES, "zh", "night_market.srt")}
# The list before and after a raise (test_level.py's words): (Word, Reading), the pick's identity
BEFORE = {("冒険", "ボウケン"), ("散歩", "サンポ"), ("図書館", "トショカン")}
RAISED = BEFORE | {("眼鏡", "メガネ"), ("老婆", "ロウバ"), ("駐車場", "チュウシャジョウ")}
KEY = "connect_prestudied_only"


def _line(n=3):
    c.library()
    with c.store() as s:
        s.bookkeeping({"mine_line": n}, copy_carries=True)
        line = library.mine_line(s)
        return [(i, os.path.basename(s.item(i)["rel_path"])) for i in line]


def _level_jobs():
    with Ledger() as ledger:
        return {j["item_id"]: ledger.job_by_id(j["id"]) for j in ledger.jobs("ja") if j["kind"] == LEVEL}


def _waiting(s):
    return {k for keys in s.prestudy_waiting().values() for k in keys}


# --- the leak: a raise on a pre-studied episode ------------------------------------------------------------------- #

def test_a_raise_names_no_word_waiting_for_a_look_in_a_pre_studied_episode():
    # why: the 12-10 bug — episode a is pre-studied and mined; 眼鏡 and 老婆 joined its list after the mark (its draw
    # wrote them waiting). The raise named them in a TOP_UP job and Connect mined words he never looked at. Now only
    # 駐車場 (in d, not pre-studied: as today, answer 5) is named; a gets no job — nothing it could make
    (a, fa), (b, fb), (d, fd) = _line()
    with c.store() as s:
        for item_id in (a, d):
            s.receipt(item_id, "2026-10-07T09:00:00Z")
        s.set_prestudied([a], True, "press")
        s.record_prestudy(seed={a: [("冒険", "ボウケン")]})
        s.record_prestudy(add={a: [("眼鏡", "メガネ"), ("老婆", "ロウバ")]})
        waiting = _waiting(s)
        files = {fa: ["眼鏡", "老婆"], fd: ["駐車場"]}
        assert level.check(s, "ja", BEFORE, "run-1", files)["first"] is True
        out = level.check(s, "ja", RAISED, "run-2", files, waiting=waiting)
    assert out["queued"] == [d]
    jobs = _level_jobs()
    assert set(jobs) == {d} and jobs[d]["words"] == [("駐車場", "チュウシャジョウ")]


def test_connects_look_reads_the_waiting_words_only_while_the_switch_is_on(monkeypatch):
    # the switch off: the raise names them as today (only the hold needs the switch, answer 6)
    from app.cli import connect_verbs
    seen = []
    monkeypatch.setattr(connect_verbs, "_read_list", lambda lang: ("run-9", BEFORE, {}))
    monkeypatch.setattr(level, "check", lambda *a, waiting=None, **k: seen.append(waiting) or {})

    class Store:
        def prestudy_waiting(self):
            return {7: [("眼鏡", "メガネ")]}

        def prestudy_owed(self, ids=None):      # nothing owed: the look's top-up sweep reads this first
            return {}
    connect_verbs._level(Store(), "ja", {})
    connect_verbs._level(Store(), "ja", {KEY: True})
    assert seen == [None, {("眼鏡", "メガネ")}]


# --- the pick's hold ---------------------------------------------------------------------------------------------- #

@pytest.fixture(scope="module", params=["ja", "zh"])
def episode(request, tmp_path_factory):
    patch = pytest.MonkeyPatch()
    patch.setenv("SURASURA_TEST_ROOT", str(tmp_path_factory.mktemp("prestudy_pick_root")))
    analyzer.SANITIZE_JA = request.param == "ja"
    try:
        read = cues.read(EPISODES[request.param], request.param)
        tokens = cues.tokens(read, request.param)
        plain = pick.pick(read, tokens, request.param, lambda key: False, mode="unknown")
        yield request.param, read, tokens, plain
    finally:
        analyzer.SANITIZE_JA = False
        patch.undo()


def test_a_held_pick_leaves_out_each_waiting_word_with_its_reason_and_keeps_the_rest(episode):
    language, read, tokens, plain = episode
    keys = [(w["word"], w["reading"]) for w in plain["words"]]
    assert len(keys) >= 3, "the real episode offers words"
    waiting = frozenset(keys[:2])
    held = pick.pick(read, tokens, language, lambda key: False, mode="unknown", waiting=waiting)
    assert not {(w["word"], w["reading"]) for w in held["words"]} & waiting, "no waiting word is sent"
    assert {(w["word"], w["reading"]) for w in held["words"]} >= set(keys[2:]) - waiting or held["words"]
    out = {(w["word"], w["reading"]): w for w in held["not_offered"]}
    assert waiting <= set(out) and {out[k]["reason"] for k in waiting} == {"waiting"}
    assert out[keys[0]]["why"] == pick.REASONS["waiting"]
    none = pick.pick(read, tokens, language, lambda key: False, mode="unknown", waiting=frozenset())
    assert none["words"] == plain["words"], "nothing waiting: the pick as before"


def test_a_held_word_is_said_in_mine_agains_reasons_and_never_kept_as_declined():
    # (c) of the spec's checks: the reason goes to *Mine again*'s list only — the ledger's outcomes never see it
    got = {"words": [], "not_offered": [{"word": "眼鏡", "reading": "メガネ", "reason": "waiting",
                                         "why": pick.REASONS["waiting"]}]}
    assert runner._left_out(got, set(), {}, set()) == [{"word": "眼鏡", "reading": "メガネ",
                                                        "why": pick.REASONS["waiting"]}]


class _HoldSteps(FakeSteps):
    """FakeSteps that notes, at each pick, whether the job's pick holds the waiting words."""
    def pick(self, lang, job, video):
        self.log.append(("hold", job["item_id"], getattr(self, "hold_waiting", None)))
        return super().pick(lang, job, video)


def _holds(tmp_path, plan, ledger):
    steps = _HoldSteps(str(tmp_path), plan)
    runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
    return {e[1]: e[2] for e in steps.log if e[0] == "hold"}


def test_the_hold_is_set_per_job_on_connects_own_picks_and_never_on_a_press(tmp_path):
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        # on, both marked: Connect's own picks hold the waiting words
        plan = {"line": {"ja": [1, 2]}, "queue": {"ja": [1, 2]}, "prestudied_only": True, "prestudied": [1, 2]}
        assert _holds(tmp_path, plan, ledger) == {1: True, 2: True}
    with Ledger(str(tmp_path / "ledger2.sqlite")) as ledger:
        # off: nothing held (the dots still show; only the hold needs the switch)
        plan = {"line": {"ja": [1]}, "queue": {"ja": [1]}, "prestudied_only": False, "prestudied": [1]}
        assert _holds(tmp_path, plan, ledger) == {1: False}
    with Ledger(str(tmp_path / "ledger3.sqlite")) as ledger:
        # a press (*Mine now*: an ask) mines them, that press only — the next job's own pick holds again
        with ledger.transaction():
            ledger.ask("ja", 3, "2026-12-10T09:00:00.000000Z", store_id="store-1")
        plan = {"line": {"ja": [4]}, "queue": {"ja": [3, 4]}, "prestudied_only": True, "prestudied": [3, 4]}
        holds = _holds(tmp_path, plan, ledger)
        assert holds[3] is False and holds[4] is True, holds


# --- a step, and a held job's end ---------------------------------------------------------------------------------- #

@pytest.mark.parametrize("blocker", ["an open job", "a busy ledger"])
def test_a_step_whose_top_up_was_blocked_is_queued_by_connects_next_look(monkeypatch, blocker):
    # why (the s2 review's F1): he steps onto 眼鏡 (waiting in mined, pre-studied a) while *Mine now* on a is still open
    # (`queue_level` -> None) or while the ledger can't be written. The step turned it seen; no later raise names it
    # (the list already holds it) — its card was lost for good. Now it is owed, and Connect's next look queues it
    from app.cli import connect_verbs
    from app.connect import ledger as ledger_module
    (a, _fa), _b, _d = _line()
    with c.store() as s:
        s.receipt(a, "2026-10-07T09:00:00Z")
        s.set_prestudied([a], True, "press")
        s.record_prestudy(seed={a: [("冒険", "ボウケン")]})
        s.record_prestudy(add={a: [("眼鏡", "メガネ"), ("老婆", "ロウバ")]})
    monkeypatch.setattr(prestudied, "_kick", lambda: None)
    monkeypatch.setattr(settings_manager, "load_settings", lambda *a, **k: {KEY: True})
    asked = None
    with monkeypatch.context() as m:
        if blocker == "an open job":
            with Ledger() as ledger:
                with ledger.transaction():
                    asked = ledger.ask("ja", a, "2026-12-10T09:00:00.000000Z", store_id="store-1")[1]
        else:
            class Busy:
                def __init__(self, *a, **k):
                    raise RuntimeError("database is locked")
            m.setattr(ledger_module, "Ledger", Busy)
            m.setattr(level, "Ledger", Busy)     # the step's top-up opens its own (`level.top_up_seen(…, None, …)`)
        assert prestudied.door_seen({"lang": "ja", "id": a, "keys": [["眼鏡", "メガネ"]]})["was_waiting"] == 1
    assert _level_jobs() == {}, "the step's own top-up couldn't be queued"
    if asked is not None:
        with Ledger() as ledger:
            ledger.set_state(asked, "done", reason=None)
    monkeypatch.setattr(connect_verbs, "_read_list", lambda lang: None)     # no new list: only the look
    with c.store() as s:
        connect_verbs._level(s, "ja", {KEY: True})
    assert _level_jobs()[a]["words"] == [("眼鏡", "メガネ")], "owed, then queued: 老婆 (not stepped onto) still waits"
    with c.store() as s:
        assert s.prestudy_owed() == {} and _waiting(s) == {("老婆", "ロウバ")}


def test_a_step_on_a_waiting_word_of_a_mined_episode_queues_its_top_up_only_once_mined():
    (a, fa), (b, _fb), _d = _line()
    with c.store() as s:
        s.receipt(a, "2026-10-07T09:00:00Z")
        s.set_prestudied([a, b], True, "press")
        for item_id in (a, b):
            s.record_prestudy(seed={item_id: [("冒険", "ボウケン")]})
            s.record_prestudy(add={item_id: [("眼鏡", "メガネ"), ("老婆", "ロウバ")]})
        assert s.add_seen(a, [("眼鏡", "メガネ")]) == s.add_seen(b, [("眼鏡", "メガネ")]) == [("眼鏡", "メガネ")]
        with Ledger() as ledger:
            assert len(level.top_up_seen(s, ledger, "ja")) == 1
            assert s.prestudy_owed() == {}, "a's job queued; b not mined yet: its first mining reads the list then"
            assert level.top_up_seen(s, ledger, "ja") == [], "nothing owed: nothing queued"
    jobs = _level_jobs()
    assert set(jobs) == {a} and jobs[a]["source"] == level.TOP_UP and jobs[a]["words"] == [("眼鏡", "メガネ")]


def test_a_step_on_a_word_connect_already_made_a_card_for_settles_it_and_queues_nothing():
    # why (mutant C6): 眼鏡 already has its card from another episode (b's; G1.3-4: a word made once is never made
    # again automatically). Stepped onto in pre-studied a, it is owed; the top-up must leave it out and settle it —
    # else he gets a second card for a word he already has
    (a, _fa), (b, _fb), _d = _line()
    with c.store() as s:
        s.receipt(a, "2026-10-07T09:00:00Z")
        s.set_prestudied([a], True, "press")
        s.record_prestudy(seed={a: [("冒険", "ボウケン")]})
        s.record_prestudy(add={a: [("眼鏡", "メガネ"), ("老婆", "ロウバ")]})
        s.record_made(b, [("眼鏡", [1789712000001])], batch="job-7")
        assert s.add_seen(a, [("眼鏡", "メガネ")]) == [("眼鏡", "メガネ")]
        with Ledger() as ledger:
            assert level.top_up_seen(s, ledger, "ja") == [], "its card is made: nothing to queue"
        assert s.prestudy_owed() == {}, "settled: no later look tries it again"
        s.add_seen(a, [("老婆", "ロウバ")])
        with Ledger() as ledger:
            assert len(level.top_up_seen(s, ledger, "ja")) == 1
    assert _level_jobs()[a]["words"] == [("老婆", "ロウバ")]


def test_the_door_turns_the_words_seen_tops_up_and_kicks_only_with_the_switch_on(monkeypatch):
    (a, _fa), _b, _d = _line()
    with c.store() as s:
        s.receipt(a, "2026-10-07T09:00:00Z")
        s.set_prestudied([a], True, "press")
        s.record_prestudy(seed={a: [("冒険", "ボウケン")]})
        s.record_prestudy(add={a: [("眼鏡", "メガネ"), ("老婆", "ロウバ")]})
    kicks = []
    monkeypatch.setattr(prestudied, "_kick", lambda: kicks.append(1))
    monkeypatch.setattr(settings_manager, "load_settings", lambda *a, **k: {})
    assert prestudied.door_seen({"lang": "ja", "id": a, "keys": [["老婆", "ロウバ"], ["散歩", "サンポ"]]}) == \
        {"seen": 2, "was_waiting": 1}
    assert kicks == [] and _level_jobs() == {}, "switch off: kept seen (owed), nothing mined"
    monkeypatch.setattr(settings_manager, "load_settings", lambda *a, **k: {KEY: True})
    assert prestudied.door_seen({"lang": "ja", "id": a, "keys": [["眼鏡", "メガネ"]]})["was_waiting"] == 1
    assert kicks == [1] and _level_jobs()[a]["words"] == [("眼鏡", "メガネ"), ("老婆", "ロウバ")], \
        "switch on: this step's word and the one stepped onto while it was off"
    state = prestudied.door_state("ja")
    assert state[a]["at"] and "wait" not in state[a], "nothing waits now"
    for bad in ({"lang": "ja", "id": a, "keys": "眼鏡"}, {"lang": "ja", "id": True, "keys": []},
                {"lang": "ja", "id": a, "keys": [["眼鏡"]]}, {"lang": "ja", "id": a, "keys": [["眼鏡", "メ"]] * 1001}):
        with pytest.raises(Exception) as caught:
            prestudied.door_seen(bad)
        assert getattr(caught.value, "kind", None) == "refused"


def test_the_state_answer_names_each_marked_episodes_waiting_words():
    (a, _fa), (b, _fb), _d = _line()
    with c.store() as s:
        s.set_prestudied([a, b], True, "press")
        s.record_prestudy(seed={a: [("冒険", "ボウケン")], b: [("冒険", "ボウケン")]})
        s.record_prestudy(add={a: [("眼鏡", "メガネ")]})
    state = prestudied.door_state("ja")
    assert state[a]["wait"] == [["眼鏡", "メガネ"]] and "wait" not in state[b]


def test_a_held_jobs_end_tops_up_the_words_stepped_onto_while_it_was_open():
    # a step while the job was open: `queue_level` found it open (None). At its end the held words no longer waiting
    # are topped up; the ones still waiting stay held
    (a, _fa), _b, _d = _line()
    with c.store() as s:
        s.receipt(a, "2026-10-07T09:00:00Z")
        s.set_prestudied([a], True, "press")
        s.record_prestudy(seed={a: [("冒険", "ボウケン")]})
        s.record_prestudy(add={a: [("眼鏡", "メガネ"), ("老婆", "ロウバ")]})
        s.add_seen(a, [("眼鏡", "メガネ")])

    class Picked:
        def picked(self, job_id):
            return {"held": [["眼鏡", "メガネ"], ["老婆", "ロウバ"]]}
    steps = runner.Steps({KEY: True}, live=False)
    with Ledger() as ledger:
        ledger.picked = Picked().picked
        runner._held_seen(steps, ledger, "ja", {"id": 1, "item_id": a})
    assert _level_jobs()[a]["words"] == [("眼鏡", "メガネ")]
