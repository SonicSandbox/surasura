"""A pre-studied round's words each end in a card or a reason, and a waiting word is looked at again (PRESTUDY-MINE).

The gate that keeps every card i+1 (CONNECT-IPLUS1) read "known" as KnownWord.json holds it now. A round is learned in
order: 台座's only line 彼女の四肢は台座に固定されていた。 also says 四肢, a word of the same list with its own card. Junban
shows 四肢 first (its unlocking word rule), so 台座's card is i+1 when it comes, yet the gate refused it and nothing
looked again. The earlier tests handed the runner a made-up `other_new`, one word at a time, so no test ever had two
new words of one list in one line.

Real sentences through the cue reader, the tokenizer, `verbs.pick`, the runner and a real ledger, Japanese and Chinese;
Anki is a stand-in. What a wrong answer costs: half a round with no card and no word said, or a card with a second
word the learner hasn't met.
"""
import os
from types import SimpleNamespace

import pytest

from app import analyzer, anki_sync
from app.cli import verbs
from app.connect import ledger as L, level, pick, runner
from app.connect.ledger import Ledger
from tests.connect.fake_steps import FakeSteps

SHISHI, DAIZA, KIRETSU = ("四肢", "シシ"), ("台座", "ダイザ"), ("亀裂", "キレツ")
DENGLONG, YESHI = ("灯笼", ""), ("夜市", "")
JA = {1: ["壁に亀裂がある。"], 2: ["彼女の四肢は台座に固定されていた。", "四肢が動かない。"]}
ZH = {1: ["这个灯笼很漂亮。"], 2: ["我们在夜市看到了灯笼。"]}


class RealPick(FakeSteps):
    """FakeSteps whose pick is Connect's own (`verbs.pick`) over real subtitles."""

    def pick(self, lang, job, video, **_kw):
        self.log.append(("pick", lang, job["item_id"]))
        path = os.path.join(self.folder, f"{job['item_id']}.{lang}.srt")
        made = {n["word"] for n in self.anki.notes().values()}
        out = verbs.pick(SimpleNamespace(lang=lang, file=path, video=None, words="list", job=str(job["id"]), wait=0.0,
                                         made=made, listed=dict(self.plan["listed"]), reading=None))
        return {"words": out["words"], "file": path, "subtitle": path, "profile": "p1", "anki_miner": "3.7.0",
                "not_offered": out["not_offered"]}


@pytest.fixture
def rounds(monkeypatch, tmp_path):
    """run(lang, lines, new, listed, items) -> the steps, after Connect mined those items' rounds."""
    monkeypatch.setattr(verbs, "_results_dir", lambda: str(tmp_path / "results"))
    monkeypatch.setattr(verbs, "require_set_up", lambda lang: None)
    monkeypatch.setattr(verbs, "_anki_miner_setup", lambda *a, **k: None)
    monkeypatch.setattr(verbs, "_connect_folder", lambda: str(tmp_path / "connect"))
    monkeypatch.setattr(pick, "carded", lambda *a, **k: (set(), "anki"))
    monkeypatch.setattr(runner, "_best", lambda steps, ledger, lang, job, words, here: (words, []))
    path = str(tmp_path / "ledger.sqlite")
    monkeypatch.setattr(L, "path", lambda: path)

    def run(lang, lines, new, listed, items, waiting=()):
        analyzer.SANITIZE_JA = lang == "ja"
        verbs._COUNTED.clear()
        monkeypatch.setattr(verbs, "settings", lambda: {"target_language": lang})
        monkeypatch.setattr(verbs, "_known_test", lambda *a: (lambda key: key[0] not in {w for w, _r in new}))
        monkeypatch.setattr(anki_sync, "load_backlog",
                            lambda _l: {"notes": {str(n): {"word": w, "keys": [w]} for n, w in enumerate(waiting, 1)}})
        for item, texts in lines.items():
            (tmp_path / f"{item}.{lang}.srt").write_text("".join(
                f"{n}\n00:00:{n * 10:02d},000 --> 00:00:{n * 10 + 3:02d},000\n{t}\n\n"
                for n, t in enumerate(texts, 1)), encoding="utf-8")
        steps = RealPick(str(tmp_path), {"line": {lang: items}, "queue": {lang: items},
                                         "listed": {k: n for n, k in enumerate(listed)}})
        with Ledger(path) as ledger:
            runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
        return steps
    run.path = path
    return run


def _left(lang, items, path):
    return {w["word"]: w["why"] for words in L.left_of(lang, items, path).values() for w in words}


@pytest.mark.parametrize("listed", [[KIRETSU, SHISHI, DAIZA], [KIRETSU, DAIZA, SHISHI]], ids=["before", "after"])
def test_two_rounds_every_word_gets_its_card_though_one_line_holds_two_words_of_the_list(rounds, listed):
    # why: the learner's own case; whichever of the two the list puts first, Junban shows 四肢 before 台座
    steps = rounds("ja", JA, [KIRETSU, SHISHI, DAIZA], listed, [1, 2])
    assert sorted(steps.anki.words()) == sorted(["亀裂", "四肢", "台座"])
    assert _left("ja", [1, 2], rounds.path) == {}


def test_a_neighbour_carded_in_an_earlier_round_and_placed_above_counts_as_learned_zh(rounds):
    # why: the round before gave 灯笼 its card; it waits in Anki, not known yet, and comes before 夜市
    steps = rounds("zh", ZH, [DENGLONG, YESHI], [DENGLONG, YESHI], [1, 2])
    assert sorted(steps.anki.words()) == sorted(["灯笼", "夜市"])


@pytest.mark.parametrize("lang, lines, listed", [
    ("ja", {2: JA[2][:1]}, [DAIZA]), ("zh", {2: ZH[2]}, [YESHI])])
def test_a_neighbour_with_no_card_coming_still_holds_the_word_and_every_word_is_accounted_for(rounds, lang, lines,
                                                                                              listed):
    # why: the i+1 rule stands: 四肢 is on no list and has no card, so nothing teaches it before 台座
    new = [SHISHI, DAIZA] if lang == "ja" else [DENGLONG, YESHI]
    steps = rounds(lang, lines, new, listed, [2])
    assert steps.anki.words() == []
    assert _left(lang, [2], rounds.path) == {listed[0][0]: L.LEFT_NOT_I1}


def test_two_words_that_need_each_other_wait(rounds):
    # why: a loop: neither card can come first, so neither counts for the other
    rounds("ja", {2: JA[2][:1]}, [SHISHI, DAIZA], [SHISHI, DAIZA], [2])
    assert _left("ja", [2], rounds.path).get("四肢") == L.LEFT_NOT_I1
    assert "台座" in _left("ja", [2], rounds.path)


def test_a_neighbour_refused_after_the_pick_takes_its_word_back_to_waiting():
    # why: 台座 leaned on 四肢's card; 四肢 was turned down (declined), so 台座 isn't i+1 any more
    word = {"word": "台座", "reading": "ダイザ", "other_new": 0, "leans": [list(SHISHI)]}
    assert runner._gate([word]) == ([], [word])
    first = {"word": "四肢", "reading": "シシ", "other_new": 0}
    assert runner._gate([word, first]) == ([word, first], [])


class _Store:
    def journey_pending(self):
        return False

    def meta(self):
        return {"store_id": "store-1"}

    def item(self, item_id):
        return {"id": item_id, "in_learning_order": 1}


def test_a_waiting_word_is_queued_again_once_its_blocker_is_learned_and_only_once(rounds):
    # why: nothing looked again (the wait had no end); a look whose list still holds the blocker queues nothing
    rounds("ja", {2: JA[2][:1]}, [SHISHI, DAIZA], [DAIZA, SHISHI], [2])
    with Ledger(rounds.path) as ledger:
        listed = {DAIZA, SHISHI}
        assert level.relook(_Store(), "ja", ledger, listed) == []
        assert level.relook(_Store(), "ja", ledger, {DAIZA}) == [2], "四肢 left the list: learned"
        (job,) = [ledger.job_by_id(j["id"]) for j in ledger.jobs("ja") if j["kind"] == L.LEVEL]
        assert job["words"] == [DAIZA]
        assert level.relook(_Store(), "ja", ledger, {DAIZA}) == [], "its job is open"
