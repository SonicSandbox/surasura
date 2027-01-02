"""MINE-STUDIED, F1 (3.0.29): a job stopped part-way no longer keeps new words from every other episode.

The list grows, and each episode mined before gets the cards of its newly listed words (`level.check`). That look waits
while a job is under way: the list it reads may be the one just replaced. A job the learner stopped in the middle
counted as under way for as long as it stood there — one *Stop* in November, and no episode got a new word since.

What a wrong answer would cost: new words that never get a card; weeks of them asked for at once after the update; the
words of a job really under way lost; the stopped job started again though he stopped it; two jobs for one episode.

Real subtitles in a store built from folders, real Japanese and Chinese words; no Anki, no network.
"""
import pytest

from app.connect import level
from app.connect.ledger import LEVEL, Ledger, stamp
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)
from tests.connect.test_top_up import _check, _level_jobs, _line, _lists, _mine


@pytest.fixture(params=["ja", "zh"])
def shelf(request):
    """Episode a mined, b's first mining begun on words long listed; the list's three new words all in a."""
    lang = request.param
    (a, fa), (b, fb), _d = _line(lang)
    _mine(lang, a)
    before, raised, added = _lists(lang)
    return lang, a, b, before, raised, added, {fa: [w for w, _r in added], fb: [sorted(before)[0][0]]}


def _begun(lang, item_id, state="waiting", resume="mining", stopped=True):
    with Ledger() as ledger:
        with ledger.transaction():
            job = ledger.queue(lang, item_id, "user", 7, store_id="s")
        ledger.set_state(job, state, reason="Stopped" if stopped else None, resume=resume)
        if stopped:
            ledger.conn.execute("INSERT INTO meta (key, value) VALUES (?, '')", (f"stopped:{job}",))
        return job


def _old_surasura(lang):
    with Ledger() as ledger, ledger.transaction():
        ledger.conn.execute("DELETE FROM meta WHERE key = ?", (f"raise_past_stops:{lang}",))


def test_a_stopped_job_no_longer_keeps_the_new_words_from_the_other_episodes(shelf):
    lang, a, b, before, raised, added, files = shelf
    _check(lang, before, "run-1", files)
    stopped = _begun(lang, b)
    assert _check(lang, raised, "run-2", files)["queued"] == [a]
    (job,) = _level_jobs(lang)
    assert sorted(job["words"]) == added and job["source"] == level.TOP_UP and not job.get("asked_at")
    with Ledger() as ledger:
        held = ledger.job_by_id(stopped)
        assert (held["state"], held["resume"]) == ("waiting", "mining") and ledger.is_stopped(stopped), "his Stop stands"
        assert [j["item_id"] for j in ledger.jobs(lang) if j["item_id"] == b] == [b], "and no second job beside it"


def test_the_first_look_after_the_update_only_records_a_list_grown_behind_a_stopped_job(shelf):
    # the library of the report: stopped weeks ago, the list much longer since
    lang, a, b, before, raised, added, files = shelf
    early = before | {added[0]}
    _check(lang, before, "run-1", files)
    _begun(lang, b)
    _old_surasura(lang)
    out = _check(lang, early, "run-2", files)
    assert out["queued"] == [] and out["waiting"] is False and _level_jobs(lang) == []
    assert _check(lang, raised, "run-3", files)["queued"] == [a], "from then on a grown list names its new words"
    assert sorted(_level_jobs(lang)[0]["words"]) == added[1:], "only those, never the ones behind the stop"


def test_the_first_look_after_the_update_names_the_new_words_where_nothing_was_stopped(shelf):
    # its list was looked at all along: nothing to hold back; and a Stop pressed after the update costs no word
    lang, a, b, before, raised, added, files = shelf
    _check(lang, before, "run-1", files)
    _old_surasura(lang)
    assert _check(lang, before | {added[0]}, "run-2", files)["queued"] == [a]
    _old_surasura(lang)
    _check(lang, before | {added[0]}, "run-2", files)       # a look at the list it knows, then the Stop
    _begun(lang, b)
    assert _check(lang, raised, "run-3", files)["queued"] == [a]


@pytest.mark.parametrize("how", ["mining", "mining, a Stop's record left", "waits part-way", "asked again since the stop"])
def test_a_job_really_under_way_is_still_waited_for_and_no_word_is_lost(shelf, how):
    lang, a, b, before, raised, added, files = shelf
    _check(lang, before, "run-1", files)
    if how.startswith("mining"):
        job = _begun(lang, b, state="mining", resume=None, stopped=how != "mining")
    else:
        job = _begun(lang, b, stopped=how != "waits part-way")
        if how != "waits part-way":
            with Ledger() as ledger:
                ledger.conn.execute("UPDATE jobs SET asked_at = ? WHERE id = ?", (stamp(), job))
    assert _check(lang, raised, "run-2", files)["waiting"] is True and _level_jobs(lang) == []
    with Ledger() as ledger:
        ledger.set_state(job, "done", reason=None)
    assert _check(lang, raised, "run-2", files)["queued"] == [a]
    assert sorted(_level_jobs(lang)[0]["words"]) == added


def test_a_stopped_top_up_of_the_episode_itself_gets_no_second_job(shelf):
    lang, a, _b, before, raised, added, files = shelf
    _check(lang, before, "run-1", files)
    with Ledger() as ledger:
        with ledger.transaction():
            job = ledger.queue_level(lang, a, [added[0]], source=level.TOP_UP, store_id="s")
        ledger.set_state(job, "waiting", reason="Stopped", resume="mining")
        ledger.conn.execute("INSERT INTO meta (key, value) VALUES (?, '')", (f"stopped:{job}",))
    assert _check(lang, raised, "run-2", files)["queued"] == []
    assert [(j["id"], j["kind"], j["state"]) for j in _level_jobs(lang)] == [(job, LEVEL, "waiting")]
