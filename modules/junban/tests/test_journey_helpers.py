# SPDX-License-Identifier: GPL-3.0-or-later
"""順's record of its unlocking words for the journey (JOURNEY-STUDY-ORDER s2): a successful re-order writes
{the word it brought forward: the word whose card needs it} and the plan's stamp it was made from, whole, to
`<local data>/connect/junban-helpers-<lang>.json`; a kept card (i+2: its other word can't come first) is never in it;
a failed run leaves the last record. The scene is §17's own (`test_reposition`'s), against the fake collection."""
import gzip
import json
import os

from app.path_utils import get_local_data_path
from modules.junban import reposition, undo
from modules.junban.tests.test_reposition import (FakeCollection, _card, _known, _lapis_note, _patched,
                                                  _sentence_list, _settings, FIRST_CARD, FIRST_NOTE)

PLAN = "run-2026-12-16-a"


def _plan(tmp_path, run=PLAN):
    """results/plan.json.gz with its header (the first line), as the analyzer writes it."""
    path = os.path.join(str(tmp_path), "results", "plan.json.gz")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with gzip.open(path, "wb") as f:
        f.write((json.dumps({"run_signature": "run-1", "order_free_signature": run}) + "\n").encode("utf-8"))


def _scene(entries):
    """One Lapis card per (word, its sentence), writable."""
    cards, notes = [], []
    for index, (word, sentence) in enumerate(entries):
        notes.append(_lapis_note(FIRST_NOTE + index, word, sentence=sentence))
        cards.append(_card(FIRST_CARD + index, FIRST_NOTE + index, 2900 - index))
    return FakeCollection(cards, notes, actions=("setSpecificValueOfCard", "multi"))


def _the_scene(tmp_path):
    # 散歩's sentence needs 眼鏡, whose own card is i+1 there: 眼鏡 is brought forward, for 散歩. 冒険 needs 財布,
    # which has no card: 冒険 keeps its place (i+2) and nothing is brought for it
    _known(tmp_path, ["持つ", "行く", "毎日"])
    _sentence_list(tmp_path, [("冒険", 100, []), ("散歩", 90, []), ("手紙", 85, []), ("眼鏡", 80, []),
                              ("財布", 70, [])])
    _plan(tmp_path)
    return _scene([("冒険", "冒険で財布を落とした。"), ("散歩", "散歩に眼鏡を持って行く。"),
                   ("手紙", "手紙に眼鏡の絵を描く。"), ("眼鏡", "眼鏡を毎日かける。")])


def test_a_reorder_records_the_pulled_word_and_names_the_word_it_helps(tmp_path):
    fake = _the_scene(tmp_path)
    with _patched(fake):
        report = reposition.run(_settings())
    assert report["ok"], report["problems"]
    assert undo.helpers_path("ja") == os.path.join(get_local_data_path(), "connect", "junban-helpers-ja.json")
    assert undo.load_helpers("ja") == (PLAN, {"眼鏡": "散歩"})
    assert "冒険" not in undo.load_helpers("ja")[1] and "財布" not in undo.load_helpers("ja")[1]   # the kept card


def test_a_failed_reorder_leaves_the_last_record(tmp_path):
    undo.save_helpers("ja", {"眼鏡": "散歩"}, "an-older-plan")
    fake = _the_scene(tmp_path)
    fake.actions = ()                                     # Anki refuses every write: the run fails
    with _patched(fake):
        report = reposition.run(_settings())
    assert not report["ok"]
    assert undo.load_helpers("ja") == ("an-older-plan", {"眼鏡": "散歩"})


def test_nothing_pulled_writes_an_empty_record_so_older_marks_go(tmp_path):
    undo.save_helpers("ja", {"眼鏡": "散歩"}, PLAN)
    _known(tmp_path, ["持つ", "行く"])
    _sentence_list(tmp_path, [("散歩", 90, []), ("眼鏡", 80, [])])     # a loop: neither comes first
    _plan(tmp_path)
    fake = _scene([("散歩", "散歩に眼鏡を持って行く。"), ("眼鏡", "眼鏡をかけて散歩に行く。")])
    with _patched(fake):
        report = reposition.run(_settings())
    assert report["ok"], report["problems"]
    assert undo.load_helpers("ja") == (PLAN, {})


def test_a_chinese_record_is_its_own_file(tmp_path):
    undo.save_helpers("zh", {"眼镜": "散步"}, PLAN)
    assert undo.load_helpers("zh") == (PLAN, {"眼镜": "散步"})
    assert undo.load_helpers("ja") is None                # language-isolated: no Japanese record from it


def test_a_broken_or_missing_record_reads_as_none(tmp_path):
    assert undo.load_helpers("ja") is None
    os.makedirs(os.path.dirname(undo.helpers_path("ja")), exist_ok=True)
    for text in ("{not json", '["a list"]', '{"plan": 3, "helps": {}}', '{"plan": "p", "helps": []}'):
        with open(undo.helpers_path("ja"), "w", encoding="utf-8") as f:
            f.write(text)
        assert undo.load_helpers("ja") is None, text


def test_the_record_never_lands_in_the_runs_folder(tmp_path):
    # `undo.runs` reads every .json in Connect's runs folder as a run snapshot and `prune_runs` deletes the old ones
    assert os.path.dirname(undo.helpers_path("ja")) != undo.runs_folder("ja")
    undo.save_helpers("ja", {"眼鏡": "散歩"}, PLAN)
    assert undo.runs("ja") == []


def test_a_restore_clears_the_record(tmp_path):
    # Undo the last reorder puts the cards back: no word comes early in Anki any more, so the journey's marks go
    fake = _the_scene(tmp_path)
    with _patched(fake):
        assert reposition.run(_settings())["ok"]
        assert undo.load_helpers("ja") == (PLAN, {"眼鏡": "散歩"})
        report = reposition.restore(_settings())
    assert report["ok"], report["problems"]
    assert undo.load_helpers("ja") == (PLAN, {})


def test_a_run_with_no_plan_file_writes_a_record_no_page_reads(tmp_path):
    undo.save_helpers("ja", {"眼鏡": "散歩"}, None)
    assert undo.load_helpers("ja") == ("", {"眼鏡": "散歩"})     # "" is no page's plan: the door's answer clears
