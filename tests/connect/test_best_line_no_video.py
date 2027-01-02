"""A word Surasura moved to another episode's line never waits for that episode's video (VIDEO-SEASON).

A best sentence's job is Surasura's own choice, nobody asked for it: found to have no video, it waited in silence at
every start, and the word had no card though other episodes say it. Each word goes to its best line that can be made
now, by itself, a job waiting from before this too; one with none waits alone. A word the learner asked for still asks for its video.

`FakeSteps` and a real ledger; the picker's answer is a stand-in (its own tests: `test_sentences.py`).
"""
from types import SimpleNamespace

import pytest

from app import library_store
from app.connect import level, runner, sentences
from app.connect.ledger import Ledger
from tests.connect.fake_steps import FakeSteps

WORDS = {"ja": [("血族", "ケツゾク"), ("眼鏡", "メガネ")], "zh": [("客栈", ""), ("掌柜", "")]}


@pytest.fixture
def ledger(tmp_path):
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        yield led


def _picker(monkeypatch, lines, crowded=()):
    # (`crowded`: the episodes whose line holds another new word)
    asked = []

    def choose(lang, keys, reach=None, clean=False, **_):
        asked.append((lang, keys))
        assert clean, "only an i+1 line is asked for: one more line of the word is looked at, never none"
        assert library_store._span() is not None, "every episode asked for its video in one open of the store"
        return {k: [SimpleNamespace(item_id=i, text="…", others=int(i in crowded))
                    for i in lines.get(k, ()) if reach(i)][:1] for k in keys}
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


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_word_with_no_other_line_waits_as_before_and_never_holds_the_others_back(tmp_path, ledger, monkeypatch, lang):
    one, two = WORDS[lang]
    _picker(monkeypatch, {one: [14]})
    _queue(ledger, lang, 13, [one, two])
    jobs, mined = _run(tmp_path, ledger, lang, gone=(13,))
    assert (jobs[13]["state"], jobs[13]["reason"]) == ("waiting", runner.LEVEL_NO_VIDEO)
    assert jobs[13]["words"] == [two] and jobs[14]["words"] == [one] and mined == [one[0]]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_line_with_another_new_word_is_none_a_card_can_be_made_from(tmp_path, ledger, monkeypatch, lang):
    # why: the gate refuses it there (every card i+1), so the word left its own good line for no card at all
    one, _two = WORDS[lang]
    _picker(monkeypatch, {one: [14]}, crowded=(14,))
    _queue(ledger, lang, 13, [one])
    jobs, mined = _run(tmp_path, ledger, lang, gone=(13,))
    assert list(jobs) == [13] and jobs[13]["state"] == "waiting" and not mined


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_real_picker_passes_over_a_crowded_line_and_asks_for_each_video_once(tmp_path, ledger, monkeypatch, lang):
    from app import sentence_score
    from tests.connect.test_e_connect_score import World
    from tests.connect.test_e_fast_reads import LINES
    from tests.test_sentence_score import L as Line
    word = {"ja": ("文化祭", "ぶんかさい"), "zh": ("夜市", "yèshì")}[lang]
    monkeypatch.setattr(sentences, "young_weights", lambda language, read=None: {})
    w = World(monkeypatch, lang)
    episodes = [(f"ep{n:02d}", [text]) for n, text in enumerate(LINES[lang][:3], 1)]
    tab = w.lib.table([word, ("老婆", "")], episodes, lambda f, n, t: Line(
        0, f, n, t, word[0], cow=(0,) if f == 1 else ()), cowords=[(-1, [])], folder="HighPriority/show")
    monkeypatch.setattr(sentence_score, "_table", lambda language: tab)
    for n, (name, texts) in enumerate(episodes, 1):
        w.tokens[w.path(name)] = [(t, []) for t in texts]
        w.place(name, 12 + n, ctx=1.0 - n / 10)         # 13: its own; 14: the next best, crowded; 15: clean
    _queue(ledger, lang, 13, [word])
    asked, steps = [], FakeSteps(str(tmp_path), {"line": {lang: []}, "videos": {"13": None}})
    real = steps.video
    monkeypatch.setattr(steps, "video", lambda la, job: asked.append(job["item_id"]) or real(la, job))
    job = ledger.job_by_id(ledger.jobs(lang)[0]["id"])
    assert runner._rehome(steps, ledger, lang, job) is True
    assert {j["item_id"]: j["state"] for j in ledger.jobs(lang)} == {13: "skipped", 15: "queued"}
    assert len(asked) == len(set(asked)) and 13 not in asked


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_word_that_got_its_card_meanwhile_gets_no_second_one_and_its_job_ends(tmp_path, ledger, monkeypatch, lang):
    # why: a job waiting since weeks; its word made elsewhere, or swapped to another line since
    one, two = WORDS[lang]
    _picker(monkeypatch, {one: [14], two: [14]})
    _queue(ledger, lang, 13, [one, two])
    steps = FakeSteps(str(tmp_path), {"line": {lang: []}, "videos": {"13": None}})
    steps.anki.add(one[0], "the learner's own")
    runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
    assert [w for e in steps.log if e[0] == "mine" for w in e[3]] == [two[0]]
    assert {j["item_id"]: j["state"] for j in ledger.jobs(lang)} == {13: "skipped", 14: "done"}


def test_another_level_job_and_one_the_learner_asked_for_keep_their_episode(tmp_path, ledger, monkeypatch):
    one, two = WORDS["ja"]
    asked = _picker(monkeypatch, {one: [14], two: [14]})
    _queue(ledger, "ja", 13, [one], source=level.TOP_UP)
    _queue(ledger, "ja", 16, [two], asked_at="2026-10-22T23:11:00.000000Z")
    jobs, _mined = _run(tmp_path, ledger, "ja", gone=(13, 16))
    assert jobs[13]["reason"] == runner.LEVEL_NO_VIDEO and jobs[16]["reason"] == runner.NO_VIDEO
    assert not asked and 14 not in jobs


def test_a_picker_or_a_ledger_that_fails_moves_nothing_and_an_open_job_keeps_only_its_own_word(
        tmp_path, ledger, monkeypatch):
    one, two = WORDS["ja"]
    _picker(monkeypatch, {one: [14], two: [15]})
    _queue(ledger, "ja", 13, [one, two])
    _queue(ledger, "ja", 15, [("老婆", "ロウバ")], source=level.TOP_UP)          # the raise's own: it takes no other word
    job = next(j for j in (ledger.job_by_id(x["id"]) for x in ledger.jobs("ja")) if j["item_id"] == 13)
    steps = FakeSteps(str(tmp_path), {"line": {"ja": []}, "videos": {"13": None}})
    def words():
        return {j["item_id"]: ledger.job_by_id(j["id"])["words"] for j in ledger.jobs("ja")}
    was = words()
    with monkeypatch.context() as m:        # the ledger fails at the last write: the move is undone whole
        m.setattr(ledger, "keep_words", lambda *a: (_ for _ in ()).throw(OSError("disk")), raising=False)
        assert runner._rehome(steps, ledger, "ja", job) is False and words() == was
    with monkeypatch.context() as m:
        m.setattr(sentences, "choose", lambda *a, **k: (_ for _ in ()).throw(OSError("busy")))
        assert runner._rehome(steps, ledger, "ja", job) is False and words() == was
    assert runner._rehome(steps, ledger, "ja", job) is False, "one still waits"
    assert words() == {13: [two], 14: [one], 15: [("老婆", "ロウバ")]}


@pytest.mark.parametrize("gone_too", [False, True], ids=["every word moved", "one left behind"])
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_word_moved_to_another_episode_no_longer_waits_on_the_one_it_left(tmp_path, ledger, monkeypatch, lang, gone_too):
    # why: a word that waited until you watched its episode gets a job there at the next look; moved away and still
    # waiting there, every look (one after each job) asked again, for ever: Connect never came to its end
    from app.connect.ledger import LEFT_ELSEWHERE, LEFT_WAITS, waiting_of
    from tests.test_library_store_support import migrated
    from tests.test_spoiler_safe import _episodes, _generated, _left, _mined
    one, two = WORDS[lang]
    _picker(monkeypatch, {one: [901], **({} if gone_too else {two: [902]})})
    store = migrated(lang, shows=1, episodes=3, loose=0, tiers=("now",))
    with store:
        item = _episodes(store)[0][1]
        _generated(store)
        mined = _mined(ledger, lang, item, [_left(one, LEFT_WAITS), _left(two, LEFT_WAITS)])
        look = lambda: level.unwait(store, lang, ledger, {one, two}, None)      # noqa: E731
        assert look() == [item]
        job = ledger.job_by_id(ledger.job(lang, item)["id"])
        steps = FakeSteps(str(tmp_path), {"line": {lang: []}, "videos": {str(item): None}})
        assert runner._rehome(steps, ledger, lang, job) is not gone_too
        ledger.set_state(job["id"], "skipped")                  # (the one left behind: its job ends one day too)
        assert waiting_of(ledger.conn, lang) == ({item: [two]} if gone_too else {})
        assert look() == ([item] if gone_too else []), "only a word still there is asked for there again"
        if gone_too:
            assert ledger.job_by_id(ledger.job(lang, item)["id"])["words"] == [two]
        assert next(w["why"] for w in ledger.picked(mined)["left"] if w["word"] == one[0]) == LEFT_ELSEWHERE
