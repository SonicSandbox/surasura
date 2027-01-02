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


# --- packs whose words have moved, and chosen days made again --------------------------------------------------------- #
def _day_pack(day, *words, name=None, extra=(), **fields):
    from tests.test_piyo_phone_packs import _pack
    rounds = [{"round_id": f"r{n}", "kind": kind, "items": [{"word": w} for w in more]} for n, (kind, more) in enumerate(
        [("cloze", list(words)), ("dictation", [*words, *extra]), ("produce", ["文"]), ("review", ["R1"])])]
    return _pack(name or f"{day}-day.piyo", date=day, rounds=rounds, **fields)


def test_each_pack_s_day_says_which_words_stay_move_and_come_in(anki):
    _day_pack("2026-11-21", "準備", "冒険")                      # another order in the day: no change
    _day_pack("2026-11-22", "危険", "旅")
    _day_pack("2026-11-23")
    _day_pack("2026-11-20", "昨日")                              # over
    got = days.standing({}, now=NOW)
    assert got == {"checked": True, "days": [
        {"date": "2026-11-21", "pack": "2026-11-21-day", "stay": ["準備", "冒険"], "moved": [], "new": []},
        {"date": "2026-11-22", "pack": "2026-11-22-day", "stay": ["危険"], "moved": ["旅"], "new": ["価値"]},
        {"date": "2026-11-23", "pack": "2026-11-23-day", "stay": [], "moved": [], "new": ["有名"]}]}
    assert anki == [("ja", 3)]


def test_a_word_only_one_of_the_two_rounds_has_isn_t_the_day_s(anki):
    """(Claude Code may write one item more than it was asked for: the pack would never match again.)"""
    _day_pack("2026-11-23", "有名", extra=["余分"])
    assert days.standing({}, now=NOW)["days"][0]["moved"] == []


def test_a_word_too_long_for_a_pack_never_counts_as_come_in(anki, monkeypatch):
    monkeypatch.setattr(anki_words, "coming", lambda *_a: [["長" * 31, " 雨 "]])
    _day_pack("2026-11-21", "雨")
    day = days.standing({}, now=NOW)["days"][0]
    assert (day["stay"], day["moved"], day["new"]) == (["雨"], [], [])


def test_with_anki_closed_the_days_are_still_listed_and_why_is_said(anki, monkeypatch):
    def closed(*_a):
        raise anki_connect.AnkiError("connection refused", kind="offline")
    monkeypatch.setattr(anki_words, "coming", closed)
    _day_pack("2026-11-22", "危険")
    got = days.standing({}, now=NOW)
    assert got["days"] == [{"date": "2026-11-22", "pack": "2026-11-22-day"}]
    assert got["checked"] is False and "Open Anki" in got["why"]


def test_no_packs_ahead_asks_anki_nothing(anki):
    _day_pack("2026-11-20", "昨日")
    assert days.standing({}, now=NOW) == {"checked": True, "days": []} and not anki


def test_a_day_with_two_packs_is_the_newest_one_s(anki):
    _day_pack("2026-11-22", "旅", name="old.piyo", when=1_000_000_000)
    _day_pack("2026-11-22", "危険", "価値", when=1_000_000_100)
    assert [(d["pack"], d["moved"]) for d in days.standing({}, now=NOW)["days"]] == [("2026-11-22-day", [])]


def test_chosen_days_get_their_own_words_with_a_hole_between(anki):
    got = days.read_dates(["2026-11-23", "2026-11-21"], {}, now=NOW)
    assert [(d["date"], d["new"], len(d["reviews"])) for d in got] == [
        ("2026-11-21", ["冒険", "準備"], 8), ("2026-11-23", ["有名"], 2)]


def test_a_chosen_day_keeps_its_own_reviews_and_takes_none_of_another_s(monkeypatch):
    from tests.test_piyo_phone_packs import _pack
    monkeypatch.setattr(anki_words, "coming", lambda *_a: WEEK)
    monkeypatch.setattr(practice_reviews, "due", lambda language, now=None, limit=10: [
        {"id": f"grammar-{n}"} for n in range(3)])
    for day, review in (("2026-11-22", "grammar-0"), ("2026-11-23", "grammar-1")):
        _pack(f"{day}-day.piyo", date=day, rounds=[{"items": [{"review": review}]}])
    got = days.read_dates(["2026-11-23"], {}, now=NOW)[0]["reviews"]
    assert [r["id"] for r in got] == ["grammar-1", "grammar-2"]


@pytest.mark.parametrize("dates", [None, [], "2026-11-22", ["2026-11-20"], ["2026-11-22", "2026-11-22"], [7],
                                   ["monday"], ["9999-12-31"], [f"2026-12-{n:02}" for n in range(1, 16)]])
def test_chosen_days_that_aren_t_are_refused_before_anki_is_asked(anki, dates):
    with pytest.raises(ValueError):
        days.read_dates(dates, {}, now=NOW)
    assert not anki


def test_a_chosen_day_with_nothing_in_it_is_named_and_refused(anki, monkeypatch):
    monkeypatch.setattr(practice_reviews, "due", lambda *_a, **_k: [])
    with pytest.raises(ValueError, match="Tue 24 Nov"):
        days.read_dates(["2026-11-21", "2026-11-24"], {}, now=NOW)
