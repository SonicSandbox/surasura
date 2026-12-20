"""Piyo's reviews (app/practice_reviews.py, PIYO-FLUENT s3): a missed pattern or grammar rule becomes an item that
FSRS-7 brings back; later results rate it, once a round with the worst grade there; a file that can't be read is left
alone. Real Japanese and Chinese mistakes (particles, politeness, measure words).

**Why it matters:** this is what makes a mistake come back until it sticks. A round that answered one pattern three
times must not count as three good days, and a broken file must never be written over.
"""
import json
import os
from datetime import datetime, timedelta

import pytest

from app import fsrs7
from app import practice_reviews as rv

NOW = datetime(2026, 12, 13, 20, 0, 0)
WA_GA = {"word": "Q1", "ok": False, "category": "particles", "pattern": "は vs が for a new topic",
         "note": "猫は来た → 猫が来た: a new topic takes が"}
KEIGO = {"word": "task 1", "ok": False, "category": "politeness", "rule": "いらっしゃる (尊敬語 of 来る)",
         "note": "来ますか → いらっしゃいますか"}


def _items(language="ja"):
    return rv.load(language)


def test_a_missed_particle_pattern_becomes_an_item_due_within_a_day():
    touched = rv.apply("ja", "20261213-200000-aaaaaaaa", [WA_GA], now=NOW)
    (item,) = _items().values()
    assert item["type"] == "pattern" and item["category"] == "particles" and item["label"] == WA_GA["pattern"]
    assert item["reviews"] == 1 and item["lapses"] == 1
    assert item["examples"][0]["text"].startswith("猫は来た")
    due = datetime.fromisoformat(item["due"])
    assert NOW < due <= NOW + timedelta(days=1)
    assert touched[0]["id"] == item["id"] and touched[0]["mastery"] == 1


def test_a_right_answer_on_a_pattern_never_missed_makes_no_item():
    assert rv.apply("ja", "20261213-200000-aaaaaaaa", [dict(WA_GA, ok=True, score=9)], now=NOW) == []
    assert _items() == {}
    assert not os.path.exists(rv.path("ja")) or _items() == {}


def test_a_result_without_pattern_rule_or_review_is_no_review():
    assert rv.apply("ja", "20261213-200000-aaaaaaaa", [{"word": "冒険", "ok": False}], now=NOW) == []
    assert not os.path.exists(rv.path("ja"))


def test_two_results_on_one_item_in_one_round_rate_it_once_with_the_worst_grade():
    rv.apply("ja", "20261210-200000-aaaaaaaa", [WA_GA], now=NOW - timedelta(days=3))
    rv.apply("ja", "20261213-200000-bbbbbbbb", [dict(WA_GA, ok=True, score=8)], now=NOW)
    rv.apply("ja", "20261213-200000-bbbbbbbb", [dict(WA_GA, ok=False)], now=NOW)
    once = _items()
    os.remove(rv.path("ja"))
    rv.apply("ja", "20261210-200000-aaaaaaaa", [WA_GA], now=NOW - timedelta(days=3))
    rv.apply("ja", "20261213-200000-bbbbbbbb", [dict(WA_GA, ok=False)], now=NOW)
    alone = _items()
    (a,), (b,) = once.values(), alone.values()
    assert a["state"] == b["state"] and a["due"] == b["due"]
    assert a["reviews"] == 2 and a["lapses"] == 2
    assert [h["round_id"] for h in a["history"]] == ["20261210-200000-aaaaaaaa", "20261213-200000-bbbbbbbb"]


def test_a_review_result_by_id_rates_the_item_and_pushes_due_later():
    rv.apply("ja", "20261210-200000-aaaaaaaa", [KEIGO], now=NOW - timedelta(days=3))
    (key,) = _items()
    first_due = datetime.fromisoformat(_items()[key]["due"])
    rv.apply("ja", "20261213-200000-bbbbbbbb", [{"word": "R1", "ok": True, "score": 9, "review": key}], now=NOW)
    item = _items()[key]
    assert item["type"] == "rule" and item["reviews"] == 2 and item["lapses"] == 1
    assert datetime.fromisoformat(item["due"]) > max(first_due, NOW)
    assert item["history"][-1]["grade"] == fsrs7.EASY


def test_a_review_id_that_isnt_one_is_passed_over():
    rv.apply("ja", "20261213-200000-aaaaaaaa", [WA_GA], now=NOW)
    before = _items()
    assert rv.apply("ja", "20261213-200000-bbbbbbbb", [{"word": "R1", "ok": True, "review": "particles-nope"}],
                    now=NOW) == []
    assert _items() == before


def test_one_pattern_written_two_ways_is_one_item():
    rv.apply("ja", "20261213-200000-aaaaaaaa", [WA_GA], now=NOW)
    rv.apply("ja", "20261213-210000-bbbbbbbb", [dict(WA_GA, pattern="  は VS が for a new  topic ")], now=NOW)
    assert len(_items()) == 1


def test_an_unreadable_reviews_file_is_left_as_it_is_and_says_so():
    os.makedirs(os.path.dirname(rv.path("ja")), exist_ok=True)
    with open(rv.path("ja"), "w", encoding="utf-8") as f:
        f.write("{not json")
    with pytest.raises(ValueError, match="left as they are"):
        rv.apply("ja", "20261213-200000-aaaaaaaa", [WA_GA], now=NOW)
    with open(rv.path("ja"), encoding="utf-8") as f:
        assert f.read() == "{not json"
    with open(rv.path("ja"), "w", encoding="utf-8") as f:
        json.dump({"items": {"x": {"label": "x", "state": {"stability": "a lot"}}}}, f)
    with pytest.raises(ValueError, match="shape"):
        rv.queue("ja")


def test_due_sorts_lowest_retrievability_first_and_queue_buckets_by_day():
    rv.apply("ja", "20261201-200000-aaaaaaaa", [WA_GA], now=NOW - timedelta(days=12))       # long overdue
    rv.apply("ja", "20261213-080000-bbbbbbbb", [KEIGO], now=NOW - timedelta(hours=12))       # due today
    late = dict(WA_GA, pattern="に vs で for a place", note="")
    rv.apply("ja", "20261213-200000-cccccccc", [late], now=NOW)
    items = _items()
    key = rv.item_id("particles", late["pattern"])
    tomorrow = NOW.replace(hour=0, minute=5, second=0, microsecond=0) + timedelta(days=1)      # 00:05 tomorrow
    items[key]["due"] = tomorrow.isoformat()
    with open(rv.path("ja"), "w", encoding="utf-8") as f:
        json.dump({"items": items}, f, ensure_ascii=False)
    due = rv.due("ja", now=NOW)
    assert [d["label"] for d in due] == [WA_GA["pattern"], KEIGO["rule"]]
    q = rv.queue("ja", now=NOW)
    assert (q["today"], q["tomorrow"], q["this_week"], q["later"], q["items"]) == (2, 1, 0, 0, 3)
    assert q["soonest"] == tomorrow.isoformat(timespec="minutes")


def test_chinese_measure_word_patterns_keep_their_own_folder():
    rv.apply("zh", "20261213-200000-aaaaaaaa",
             [{"word": "Q2", "ok": False, "category": "measure_words", "pattern": "张 for flat things",
               "note": "一个票 → 一张票"}], now=NOW)
    assert list(rv.load("zh").values())[0]["category"] == "measure_words"
    assert rv.load("ja") == {}


def test_grade_of_and_mastery_of_edges():
    assert rv.grade_of(False, 10) == fsrs7.AGAIN
    assert rv.grade_of(True) == fsrs7.GOOD
    assert (rv.grade_of(True, 6), rv.grade_of(True, 7), rv.grade_of(True, 8), rv.grade_of(True, 9)) == (
        fsrs7.HARD, fsrs7.GOOD, fsrs7.GOOD, fsrs7.EASY)
    assert rv.mastery_of({}) == 0
    for days, level in ((0.5, 1), (1, 2), (6.9, 2), (7, 3), (21, 4), (59, 4), (60, 5), (400, 5)):
        assert rv.mastery_of({"reviews": 3, "state": {"stability": days}}) == level, days


def test_a_zero_stability_or_a_wrong_count_is_out_of_shape():
    good = {"items": {"particles-x": {"label": "x", "state": {"stability": 1.0, "stability_fast": 1.0,
                                                             "difficulty": 5.0}, "reviews": 1, "due": None}}}
    assert rv.shape_ok(good)
    for bad in ({"stability": 0}, {"stability_fast": 0}):
        item = json.loads(json.dumps(good))
        item["items"]["particles-x"]["state"].update(bad)
        assert not rv.shape_ok(item)
    item = json.loads(json.dumps(good))
    item["items"]["particles-x"]["reviews"] = "3"
    assert not rv.shape_ok(item)
