"""PRESS-POWER part 3: an episode with two open jobs — its own, waiting, and a press's one word ahead of it.

Until the press went first an item never had two, and everything that asked for "the item's job" got its own. Held here:
it still does (*Check again*, the top 20's drop), the press outlives its episode's leaving the top 20, the row shows the
card being made and one episode counts once, and one job's end never closes the other's question or its record. A real
ledger, status and feed; real words (fake_steps' WORDS).
"""
import pytest

from app.connect import actions, feed, inbox, runner, status
from app.connect import ledger as book
from app.connect.ledger import ASKED, SWAP, Ledger, stamp
from tests.connect import test_press_power as pp

REFUSED = "「努力」 wasn't taken by Anki: its card wasn't made."


@pytest.fixture()
def ledger(tmp_path):
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        yield led


def _stand_ins(monkeypatch):
    monkeypatch.setattr(pp.swap, "states", lambda _l: lambda _w, _r="": None)
    monkeypatch.setattr(pp.swap, "old_card_of", lambda *a, **k: None)
    monkeypatch.setattr(pp.swap, "_resolve_line_id", lambda _s, _l, _id, word=None, line=None: pp.LINES[word])
    monkeypatch.setattr(pp.sentences, "swap_key", lambda _l, word, reading, _own: (word, reading))


def _two(ledger, own_state="waiting", reason=runner.ON_BATTERY, press_state="queued", kind=book.MINE):
    own = ledger.queue("ja", 1, "user", None, store_id="s1", kind=kind)
    ledger.set_state(own, own_state, reason=reason)
    press = ledger.queue_swap("ja", 1, "努力", "", stamp(), store_id="s1")
    if press_state != "queued":
        ledger.set_state(press, press_state)
    return own, press


@pytest.mark.parametrize("press_state", ["queued", "waiting", "mining", "done"])
def test_the_episodes_job_is_its_own_while_that_one_is_open(ledger, press_state):
    own, press = _two(ledger, press_state=press_state)
    assert ledger.job("ja", 1)["id"] == own
    ledger.set_state(own, "done")
    assert ledger.job("ja", 1)["id"] == press, "its own over: the latest, as before"


def test_check_again_reaches_the_episode_after_a_press_made_its_card(ledger, tmp_path):
    own, _press = _two(ledger, reason="not timed", press_state="done")
    ledger.need("ja", "not-timed", "not timed", item_id=1, job_id=own)
    assert actions.check_again("ja", 1, path=str(tmp_path / "ledger.sqlite")) is True
    assert ledger.job_by_id(own)["state"] == "queued"


@pytest.mark.parametrize("press_state", ["queued", "done"])
def test_a_mine_now_stays_though_its_episode_left_the_top_20_with_a_press_made_beside_it(ledger, press_state):
    own, press = _two(ledger, kind=ASKED, press_state=press_state)
    with ledger.transaction():
        assert inbox._drop(ledger, "ja", 1, "left_mine_line") is False
    assert [ledger.job_by_id(i)["state"] for i in (own, press)] == ["waiting", press_state]


@pytest.mark.parametrize("event, press_state", [("left_mine_line", "queued"), (None, "queued"), ("removed", "dropped")])
def test_an_episode_leaving_the_top_20_takes_its_own_job_never_the_press(ledger, event, press_state):
    # why: the press names its line, not the top 20; only a removed episode has no line left to cut it from
    own, press = _two(ledger)
    with ledger.transaction():
        assert inbox._drop(ledger, "ja", 1, event) is True
    assert [ledger.job_by_id(i)["state"] for i in (own, press)] == ["dropped", press_state]


def test_the_row_shows_the_card_being_made_and_the_episode_counts_once(ledger, monkeypatch):
    own, press = _two(ledger, own_state="queued", reason=None)
    line = status._language(ledger.conn, "ja", True, False)["line"]
    assert line.startswith("1 episode waits for their cards"), line
    ledger.set_state(own, "waiting", reason=runner.ON_BATTERY)
    ledger.set_state(press, "mining")
    shown = feed.build({"running": True, "languages": {"ja": status._language(ledger.conn, "ja", True, False)}}, "ja")
    assert shown.mining == {1} and shown.items[1].kind == feed.MINING and shown.items[1].job == press


def test_an_anki_refusal_of_the_episodes_own_words_outlives_the_press(ledger, tmp_path, monkeypatch):
    # why: `alone:` sends the episode's words one at a time after Anki refused a batch: the press tried none of them
    _stand_ins(monkeypatch)
    pp._run(ledger, tmp_path, queue={"ja": [1]}, blocked=runner.ON_BATTERY)
    own = ledger.job("ja", 1)["id"]
    runner._keep_alone(ledger, own, REFUSED, ["一生懸命"])
    ledger.need("ja", runner.FAILED_KINDS[0], REFUSED, item_id=1, job_id=own)
    pp._press(ledger, "努力")
    steps, _ = pp._run(ledger, tmp_path, blocked=runner.ON_BATTERY)
    assert pp._mined(steps) == ["努力"]
    assert runner._alone(ledger, own)["words"] == ["一生懸命"]
    assert [n["say"] for n in ledger.needs("ja", listed=False)] == [REFUSED]


def test_the_episodes_own_end_leaves_the_presss_question_open(ledger, tmp_path, monkeypatch):
    class Asks(pp.Steps):
        def pick(self, lang, job, video):
            if job.get("kind") == SWAP:
                raise runner.Needs("swap-line", REFUSED)
            return super().pick(lang, job, video)
    monkeypatch.setattr(pp, "Steps", Asks)
    _stand_ins(monkeypatch)
    pp._press(ledger, "努力")
    pp._run(ledger, tmp_path, queue={"ja": [1]})
    assert {j["kind"]: j["state"] for j in ledger.jobs("ja")} == {"mine": "done", SWAP: "waiting"}
    assert REFUSED in [n["say"] for n in ledger.needs("ja", listed=False)]


def test_a_not_timed_questions_play_finds_the_episodes_pick_beside_a_newer_press(ledger, tmp_path):
    own, _press = _two(ledger, reason="not timed")
    ledger.set_state(own, "waiting", reason="not timed", picked={"video": "D:/a.mkv", "file": "D:/a.ja.srt"})
    assert book.timing_pick(str(tmp_path / "ledger.sqlite"), "ja", 1) == ("D:/a.mkv", "D:/a.ja.srt")


def test_the_episodes_job_dropped_leaves_the_presss_question_open(ledger):
    own, press = _two(ledger, reason="not timed")
    ledger.set_state(press, "waiting", reason=REFUSED)
    ledger.need("ja", "not-timed", "not timed", item_id=1, job_id=own)
    ledger.need("ja", "swap-line", REFUSED, item_id=1, job_id=press)
    with ledger.transaction():
        assert inbox._drop(ledger, "ja", 1, "left_mine_line") is True
    assert [n["say"] for n in ledger.needs("ja", listed=False)] == [REFUSED]


def test_a_mine_now_undone_leaves_the_press_beside_it(ledger):
    # why: the undo is of the episode's ask alone; the press named its own line
    own, press = _two(ledger, reason="not timed", kind=ASKED)
    with ledger.transaction():
        assert ledger.unask(own) == "dropped"
    assert [ledger.job_by_id(i)["state"] for i in (own, press)] == ["dropped", "queued"]
