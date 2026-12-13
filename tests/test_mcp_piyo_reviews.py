"""Piyo's reviews through the AI app's client (PIYO-FLUENT s3): a missed pattern saved with a round's results becomes
a review item, every kept brief says how many are due, a review round brings them back one exercise each, and
`surasura_reviews` lists the queue — never a word (Anki has those). Real Japanese lines from the test list.

**Why it matters:** this is the loop Fluent's tutor runs on: a mistake comes back until it sticks. If the AI is never
told reviews are due, or a word slips in as a pattern, the loop either never runs or competes with Anki.
"""
import json
import os
from datetime import datetime, timedelta

import pytest

from app import practice_reviews, practice_rounds
from app.cli import mcp_server
from tests.test_mcp_server import _data, _run, _set_up, _state, _write_list

pytest.importorskip("mcp")

WA_GA = {"word": "冒険", "ok": False, "category": "particles", "severity": "yellow", "score": 5,
         "pattern": "は vs が for a new topic", "note": "冒険は始まった → 冒険が始まった"}


def _kept():
    _set_up("ja")
    _write_list()
    state = _state()
    state.keep_rounds = lambda: True
    return state


def _said(answer):
    assert answer.is_error
    return answer.content[0].text


def _miss_now(state, results=(WA_GA,)):
    async def calls(client):
        brief = _data(await client.call_tool("surasura_practice_start", {"words": 2, "kind": "produce", "source": "soon"}))
        await client.call_tool("surasura_save_round", {"round_id": brief["round_id"]})
        produce = [dict(r, error_type="morphological_error", attempt=1) for r in results]
        return brief, await client.call_tool("surasura_save_round", {"round_id": brief["round_id"],
                                                                      "results": produce})
    return _run(state, calls)


def _due_now(when=None):
    """Move every item's due to `when` (an hour ago): what a learner sees the day it comes back."""
    data = json.load(open(practice_reviews.path("ja"), encoding="utf-8"))
    for item in data["items"].values():
        item["due"] = (when or datetime.now() - timedelta(hours=1)).isoformat(timespec="seconds")
    with open(practice_reviews.path("ja"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def test_a_produce_miss_saved_with_a_pattern_shows_up_due_in_the_next_review_round():
    state = _kept()
    brief, saved = _miss_now(state)
    assert not saved.is_error, saved.content[0].text
    assert any(mcp_server.PATTERNS.strip()[:40] in r for r in brief["rules"])
    (item,) = practice_reviews.load("ja").values()
    assert item["label"] == WA_GA["pattern"] and item["examples"][0]["text"].startswith("冒険は")
    _due_now()

    async def calls(client):
        review = _data(await client.call_tool("surasura_practice_start", {"kind": "review"}))
        await client.call_tool("surasura_save_round", {"round_id": review["round_id"]})
        await client.call_tool("surasura_save_round", {"round_id": review["round_id"], "results": [
            {"word": "R1", "ok": True, "score": 9, "review": review["review_items"][0]["id"]}]})
        return review
    review = _run(state, calls)
    assert review["round"]["kind"] == "review" and review["round_words"] == []
    assert [i["label"] for i in review["review_items"]] == [WA_GA["pattern"]]
    rules = " ".join(review["rules"])
    assert "mode=\"prompt\"" in rules and "review: the item's id" in rules and "Never a word" not in rules
    after = practice_reviews.load("ja")[item["id"]]
    assert after["reviews"] == 2 and datetime.fromisoformat(after["due"]) > datetime.now()


def test_a_review_round_with_nothing_due_says_when_the_next_is():
    state = _kept()
    async def none_yet(client):
        return await client.call_tool("surasura_practice_start", {"kind": "review"})
    assert "none are kept yet" in _said(_run(state, none_yet))
    _miss_now(state)
    _due_now(datetime.now() + timedelta(days=2))
    said = _said(_run(state, none_yet))
    assert "No reviews are due today; the next comes 20" in said and "No reviews due today! Your spaced repetition is up to date." in said


def test_a_review_round_with_rounds_not_kept_is_refused_and_stores_nothing():
    _set_up("ja")
    state = _state()
    state.keep_rounds = lambda: False
    async def calls(client):
        return await client.call_tool("surasura_practice_start", {"kind": "review"})
    assert "Keeping practice rounds is off" in _said(_run(state, calls))
    assert not os.path.exists(practice_reviews.path("ja"))


def test_every_kept_brief_says_how_many_reviews_are_due_and_to_offer_them_first():
    state = _kept()
    async def chat(client):
        return _data(await client.call_tool("surasura_practice_start", {"words": 2, "kind": "chat"}))
    assert "reviews_due" not in _run(state, chat)
    _miss_now(state)
    _due_now()
    brief = _run(state, chat)
    assert brief["reviews_due"] == 1 and mcp_server.REVIEWS_DUE in brief["rules"]
    async def mix(client):
        return _data(await client.call_tool("surasura_practice_start", {"words": 2, "kind": "workout", "source": "soon"}))
    brief = _run(state, mix)
    assert brief["review_items"][0]["label"] == WA_GA["pattern"] and mcp_server.WORKOUT_REVIEWS in brief["rules"]


def test_surasura_reviews_lists_the_queue_read_only():
    state = _kept()
    _miss_now(state)
    before = open(practice_reviews.path("ja"), encoding="utf-8").read()
    async def calls(client):
        return _data(await client.call_tool("surasura_reviews", {}))
    got = _run(state, calls)
    assert got["items"] == 1 and got["today"] == 0 and got["mastered"] == 0       # a miss waits for its hours
    assert got["later_today"] + got["tomorrow"] == 1 and got["soonest"]
    assert open(practice_reviews.path("ja"), encoding="utf-8").read() == before
    _due_now()
    got = _run(state, calls)
    assert got["today"] == 1 and got["due"][0]["label"] == WA_GA["pattern"]
    assert "least remembered first" in got["how_to_read"]


def test_a_pattern_that_is_a_round_word_is_refused():
    state = _kept()
    async def calls(client):
        brief = _data(await client.call_tool("surasura_practice_start", {"words": 2, "kind": "cloze", "source": "soon"}))
        await client.call_tool("surasura_save_round", {"round_id": brief["round_id"]})
        return await client.call_tool("surasura_save_round", {"round_id": brief["round_id"], "results": [
            dict(WA_GA, pattern=brief["round_words"][0]["word"])]})
    assert "is a round word: words come back in Anki" in _said(_run(state, calls))
    assert not os.path.exists(practice_reviews.path("ja"))


def test_a_result_naming_both_a_pattern_and_a_rule_is_refused():
    state = _kept()
    _brief, saved = _miss_now(state, [dict(WA_GA, rule="〜てしまう")])
    assert "a pattern or a rule, not both" in _said(saved)


def test_progress_carries_the_review_counts():
    state = _kept()
    _miss_now(state)
    async def calls(client):
        return _data(await client.call_tool("surasura_progress", {}))
    got = _run(state, calls)
    assert got["reviews"]["items"] == 1 and set(got["reviews"]) == {"today", "tomorrow", "this_week", "later",
                                                                    "items", "mastered"}
    assert "review" in got["levels"]


def test_an_unreadable_reviews_file_never_stops_a_round_or_its_save():
    state = _kept()
    os.makedirs(practice_rounds.folder("ja"), exist_ok=True)
    with open(practice_reviews.path("ja"), "w", encoding="utf-8") as f:
        f.write("{broken")
    brief, saved = _miss_now(state)
    assert not saved.is_error and "reviews_due" not in brief
    assert open(practice_reviews.path("ja"), encoding="utf-8").read() == "{broken"
    assert practice_rounds.load("ja", brief["round_id"])["results"][0]["pattern"] == WA_GA["pattern"]
