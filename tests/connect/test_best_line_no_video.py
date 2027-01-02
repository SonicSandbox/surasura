"""A word Surasura moved to another episode's line never waits for that episode's video (VIDEO-SEASON).

A best sentence's job is Surasura's own choice, nobody asked for it: found to have no video, it waited in silence at
every start, and the word had no card though other episodes say it. Its words go to their best line that can be made
now, by themselves, a job waiting from before this too. A word the learner asked for still asks for its video.

`FakeSteps` and a real ledger; the picker's answer is a stand-in (its own tests: `test_sentences.py`).
"""
from types import SimpleNamespace

import pytest

from app.connect import level, runner, sentences
from app.connect.ledger import Ledger
from tests.connect.fake_steps import FakeSteps

WORDS = {"ja": [("血族", "ケツゾク"), ("眼鏡", "メガネ")], "zh": [("客栈", ""), ("掌柜", "")]}


@pytest.fixture
def ledger(tmp_path):
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        yield led


def _picker(monkeypatch, lines):
    asked = []

    def choose(lang, keys, reach=None, **_):
        asked.append((lang, keys))
        return {k: [SimpleNamespace(item_id=i, text="…") for i in lines.get(k, ()) if reach(i)][:1] for k in keys}
    monkeypatch.setattr(sentences, "choose", choose)
    return asked


def _queue(ledger, lang, item, words, source=level.BEST, asked_at=None):
    with ledger.transaction():
        return ledger.queue_level(lang, item, words, source=source, store_id="store-1", asked_at=asked_at)


def _run(tmp_path, ledger, lang, gone):
    steps = FakeSteps(str(tmp_path), {"line": {lang: []}, "videos": {str(i): None for i in gone}})
    runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
    return {j["item_id"]: ledger.job_by_id(j["id"]) for j in ledger.jobs(lang)}, \
        sorted(w for e in steps.log if e[0] == "mine" for w in e[3])


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_its_words_go_to_lines_that_can_be_made_and_nothing_waits(tmp_path, ledger, monkeypatch, lang):
    one, two = WORDS[lang]
    _picker(monkeypatch, {one: [13, 20, 14], two: [15]})        # 13: its own episode; 20: no video there either
    _queue(ledger, lang, 13, [one, two])
    jobs, mined = _run(tmp_path, ledger, lang, gone=(13, 20))
    assert (jobs[13]["state"], jobs[13]["reason"]) == ("skipped", runner.REHOMED)
    assert jobs[14]["words"] == [one] and jobs[15]["words"] == [two] and 20 not in jobs
    assert jobs[14]["source"] == level.BEST and jobs[14]["asked_at"] is None
    assert jobs[14]["state"] == jobs[15]["state"] == "done" and mined == sorted([one[0], two[0]])


def test_a_word_with_no_other_line_waits_as_before_and_none_of_its_job_moves(tmp_path, ledger, monkeypatch):
    one, two = WORDS["ja"]
    _picker(monkeypatch, {one: [14]})
    _queue(ledger, "ja", 13, [one, two])
    jobs, mined = _run(tmp_path, ledger, "ja", gone=(13,))
    assert (jobs[13]["state"], jobs[13]["reason"]) == ("waiting", runner.LEVEL_NO_VIDEO)
    assert list(jobs) == [13] and not mined


def test_another_level_job_and_one_the_learner_asked_for_keep_their_episode(tmp_path, ledger, monkeypatch):
    one, two = WORDS["ja"]
    asked = _picker(monkeypatch, {one: [14], two: [14]})
    _queue(ledger, "ja", 13, [one], source=level.TOP_UP)
    _queue(ledger, "ja", 16, [two], asked_at="2026-10-22T23:11:00.000000Z")
    jobs, _mined = _run(tmp_path, ledger, "ja", gone=(13, 16))
    assert jobs[13]["reason"] == runner.LEVEL_NO_VIDEO and jobs[16]["reason"] == runner.NO_VIDEO
    assert not asked and 14 not in jobs


def test_a_picker_that_fails_or_an_open_job_in_the_way_moves_nothing(tmp_path, ledger, monkeypatch):
    one, two = WORDS["ja"]
    _picker(monkeypatch, {one: [14], two: [15]})
    _queue(ledger, "ja", 13, [one, two])
    _queue(ledger, "ja", 15, [("老婆", "ロウバ")], source=level.TOP_UP)          # the raise's own: it takes no other word
    job = next(j for j in (ledger.job_by_id(x["id"]) for x in ledger.jobs("ja")) if j["item_id"] == 13)
    steps = FakeSteps(str(tmp_path), {"line": {"ja": []}, "videos": {"13": None}})
    assert runner._rehome(steps, ledger, "ja", job) is False
    assert {j["item_id"] for j in ledger.jobs("ja")} == {13, 15}, "the one that could go is taken back too"
    monkeypatch.setattr(sentences, "choose", lambda *a, **k: (_ for _ in ()).throw(OSError("busy")))
    assert runner._rehome(steps, ledger, "ja", job) is False
