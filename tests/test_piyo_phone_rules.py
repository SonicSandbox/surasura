"""What the learner's Claude Code is asked for a pack (app/piyo_phone/rules.py)."""
import pytest

from app.piyo_phone import rules

REVIEW = {"id": "grammar-たら", "label": "たら vs ば", "examples": ["雨が降ったら帰る"]}


def _day(new=(), reviews=()):
    return {"date": "2026-11-22", "new": list(new), "reviews": list(reviews)}


def test_a_day_names_its_words_its_reviews_and_the_learner_s_language():
    text = rules.day_prompt(_day(["冒険", "準備"], [REVIEW]), {"explain_in": "sv", "level": "N3"})
    assert 'word_list=["冒険", "準備"]' in text and '"sv"' in text and "N3" in text
    assert '"id": "grammar-たら"' in text and '"word": "R1"' in text
    assert '{"rounds": [round, ...]}' in text and "written {} exactly once" in text      # (its braces came through)


def test_more_words_than_one_round_takes_are_split_and_none_is_lost():
    words = [f"語{n}" for n in range(27)]
    text = rules.day_prompt(_day(words), {})
    assert all(f'"{w}"' in text for w in words) and text.count('kind "cloze"') == 2


def test_a_day_with_no_new_words_still_has_something_to_do():
    text = rules.day_prompt(_day(), {})
    assert 'kind="write"' in text and "word_list" not in text and 'kind "review"' not in text


def test_a_round_now_gets_an_id_no_pack_has():
    day = rules.now_day({"kind": "dictation", "source": "known", "words": 6}, "2026-11-22", {"2026-11-22-now-1"})
    assert day["id"] == "2026-11-22-now-2" and "words=6" in rules.prompt(day, {})
    for kind in rules.KINDS:
        assert "surasura_practice_start" in rules.prompt(rules.now_day({"kind": kind}, "2026-11-22"), {})


@pytest.mark.parametrize("spec", [None, {}, {"kind": "chat"}, {"kind": "reading", "words": 0}, [],
                                  {"kind": "reading", "words": 21}, {"kind": "reading", "words": True},
                                  {"kind": "reading", "source": "x\", words=99"}, {"kind": ["reading"]}])
def test_a_round_that_can_t_be_made_is_refused(spec):
    with pytest.raises(ValueError):
        rules.now_day(spec, "2026-11-22")


def test_what_is_asked_is_what_the_check_holds_the_rounds_to():
    kinds, reviews = rules.asked(_day([f"語{n}" for n in range(8)], [REVIEW]))
    assert set(kinds) == {"cloze", "dictation", "reading", "produce"} and reviews == ["grammar-たら"]
    assert len(kinds["cloze"]) == 8 and len(kinds["produce"]) == rules.PRODUCE_WORDS and kinds["reading"] == []
    assert rules.asked(_day()) == ({"write": []}, [])
    assert rules.asked(rules.now_day({"kind": "listening"}, "2026-11-22")) == ({"dictation": []}, [])


def test_a_blank_must_settle_which_form_is_wanted():
    assert "which form is wanted" in rules.day_prompt(_day(["冒険"]), {})


def test_a_live_round_starts_as_the_phone_asked():
    asked = rules.live_prompt({"kind": "chat", "role": "senpai", "source": "struggling", "words": 7})
    assert 'surasura_practice_start(kind="chat", source="struggling", words=7, language="ja", role="senpai")' in asked
    assert 'source="known", words=5, language="ja")' in rules.live_prompt({"kind": "quiz"})
