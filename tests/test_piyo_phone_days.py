"""Which words and reviews each day's pack gets (app/piyo_phone/days.py). A wrong day practises words the learner meets
next week, or none at all."""
from datetime import date, datetime

import pytest

from app import anki_connect, anki_words, practice_reviews
from app.piyo_phone import days, packs

NOW = datetime(2026, 11, 21, 20, 0, 0)
WEEK = [["冒険", "準備"], ["危険", "価値"], ["有名"], []]


@pytest.fixture
def anki(monkeypatch):
    asked = []

    def coming(language, settings, n):
        asked.append((language, n))
        return (WEEK + [[]] * n)[:n]
    monkeypatch.setattr(anki_words, "coming", coming)
    monkeypatch.setattr(packs, "reviews_from", lambda day, but=(): set())
    monkeypatch.setattr(practice_reviews, "due", lambda language, now=None, limit=10: [
        {"id": f"grammar-{n}", "label": f"mistake {n}", "mastery": 1, "due": "2026-11-20"} for n in range(10)][:limit])
    return asked


def test_anki_s_day_turns_at_four():
    assert days.anki_day(datetime(2026, 11, 21, 3, 59)) == date(2026, 11, 20)
    assert days.anki_day(datetime(2026, 11, 21, 4, 0)) == date(2026, 11, 21)


def test_a_later_start_passes_over_the_words_of_the_days_before_it(anki):
    got = days.read(2, "2026-11-22", {}, now=NOW)
    assert [(d["date"], d["new"]) for d in got] == [("2026-11-22", ["危険", "価値"]), ("2026-11-23", ["有名"])]
    assert anki == [("ja", 3)]
    assert days.read(1, "2026-11-21", {}, now=NOW)[0]["new"] == ["冒険", "準備"]
    assert days.read(1, "", {}, now=NOW)[0]["date"] == "2026-11-22"


def test_the_reviews_due_are_spread_over_the_days_each_once(anki):
    got = days.read(3, "2026-11-21", {}, now=NOW)
    assert [len(d["reviews"]) for d in got] == [8, 2, 0]
    assert got[1]["reviews"][0] == {"id": "grammar-8", "label": "mistake 8"}


@pytest.mark.parametrize("n, start", [(0, ""), (15, ""), ("x", ""), (None, ""), (1, "2026-11-20"), (1, "monday"),
                                      (1, "9999-12-31")])
def test_days_that_aren_t_are_refused_before_anki_is_asked(anki, n, start):
    with pytest.raises(ValueError):
        days.read(n, start, {}, now=NOW)
    assert not anki


def test_an_anki_that_can_t_be_read_is_said_in_words(anki, monkeypatch):
    def closed(*_a):
        raise anki_connect.AnkiError("connection refused", kind="offline")
    monkeypatch.setattr(anki_words, "coming", closed)
    with pytest.raises(ValueError, match="Open Anki"):
        days.read(1, "", {}, now=NOW)

    def none(*_a):
        raise anki_words.NoDecks("none")
    monkeypatch.setattr(anki_words, "coming", none)
    with pytest.raises(ValueError, match="Known words"):
        days.read(1, "", {}, now=NOW)


def test_a_review_in_a_pack_still_to_be_played_isn_t_given_twice(monkeypatch):
    from tests.test_piyo_phone_packs import _pack
    for name, day, review in (("a", "2026-11-22", "grammar-0"), ("b", "2026-11-20", "grammar-1"),
                              ("c", "2026-11-23", "grammar-2")):
        _pack(f"{name}.piyo", id=name, date=day, rounds=[{"items": [{"review": review}, {"review": 3}, "x"]}, 4])
    assert packs.reviews_from("2026-11-21", but={"2026-11-23"}) == {"grammar-0"}
    monkeypatch.setattr(anki_words, "coming", lambda *_a: WEEK)
    monkeypatch.setattr(practice_reviews, "due", lambda language, now=None, limit=10: [
        {"id": f"grammar-{n}"} for n in range(3)])
    assert [r["id"] for r in days.read(1, "2026-11-23", {}, now=NOW)[0]["reviews"]] == ["grammar-1", "grammar-2"]


def test_a_word_too_long_to_name_a_result_is_left_out(anki, monkeypatch):
    monkeypatch.setattr(anki_words, "coming", lambda *_a: [[], ["長" * 31, "雨"]])
    assert days.read(1, "", {}, now=NOW)[0]["new"] == ["雨"]
