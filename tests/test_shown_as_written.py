"""A じる verb is shown as the text writes it, and 私 / 明日 with the reading people say (ENGINE 77).

UniDic files 信じて, 信じた and even 信じる under 信ずる / シンズル, so the list and the cards named a spelling and a reading
the shows never use. Shown only: the row stays (Word, Reading), and what cards and word lists match by never moves.
"""
from collections import Counter

import pytest

from app import cues, jmdict_data, plan_rules
from app.connect import pick


@pytest.mark.parametrize("lemma, orths, surfaces, shown", [
    ("信ずる", {"信ずる": 5, "信じる": 1}, {"信じ": 5, "信じる": 1}, "信じる"),
    ("感ずる", {"感ずる": 3}, {"感じ": 3}, "感じる"),
    ("先んずる", {"先んずる": 1}, {"先んじ": 1}, "先んじる"),
    ("信ずる", {"しんずる": 4, "信ずる": 1}, {"しんじ": 4, "信じ": 1}, "しんじる"),
    # a text that writes the ずる form keeps it, also where the two are even
    ("準ずる", {"準ずる": 2}, {"準ずる": 2}, "準ずる"),
    ("信ずる", {"信ずる": 3}, {"信ぜよ": 1, "信ずれ": 1, "信じ": 1}, "信ずる"),
    ("案ずる", {"案ずる": 2}, {"案ずる": 1, "案じ": 1}, "案ずる"),
    # other words: 混じる is まじる, 引きずる and 上ずる have no じる form, a set phrase is the phrase data's
    ("混ずる", {"混ずる": 2}, {"混じ": 2}, "混ずる"),
    ("引き摺る", {"引きずる": 2}, {"引きずっ": 2}, "引きずる"),
    ("肝に銘ずる", {"肝に銘ずる": 2}, {"肝に銘じ": 2}, "肝に銘ずる"),
])
def test_a_jiru_verb_is_shown_as_its_text_writes_it(lemma, orths, surfaces, shown):
    assert plan_rules.display_orth(lemma, Counter(orths), Counter(surfaces)) == shown
    # the files' order never decides it
    back = Counter(dict(reversed(list(orths.items()))))
    assert plan_rules.display_orth(lemma, back, Counter(dict(reversed(list(surfaces.items()))))) == shown
    # what words are matched by (the library map, a word list) asks without the surfaces, and stays the tagger's
    assert plan_rules.display_orth(lemma, Counter(orths)) == max(orths, key=orths.get)


def test_the_table_is_the_verbs_jmdict_spells_both_ways():
    forms = {form for line in jmdict_data.kanji_forms().split("\n") for form in line.split("\t")}
    assert all(stem + "じる" in forms and stem + "ずる" in forms for stem in plan_rules._JIRU)
    assert "混" not in plan_rules._JIRU


@pytest.mark.parametrize("word, reading, orth, shown", [
    ("信ずる", "シンズル", "信じる", "シンジル"), ("信ずる", "シンズル", "信ずる", "シンズル"),
    ("私", "ワタクシ", "私", "ワタシ"), ("私", "ワタクシ", "わたくし", "ワタクシ"),
    ("明日", "アス", "明日", "アシタ"), ("明日", "アス", "あす", "アス"), ("明日", "ミョウニチ", "明日", "ミョウニチ"),
    ("閉じる", "トジル", "閉じる", "トジル"), ("混ずる", "コンズル", "混じる", "コンズル"),
])
def test_the_reading_shown_is_the_one_people_say(word, reading, orth, shown):
    assert plan_rules.word_reading(word, reading, orth) == shown


def _sent(tmp_path, lines, name="S01E01.srt"):
    path = tmp_path / name
    path.write_text("\n".join(f"{i + 1}\n00:00:{i * 4:02d},000 --> 00:00:{i * 4 + 3:02d},000\n{line}\n"
                              for i, line in enumerate(lines)), encoding="utf-8")
    read = cues.read(str(path), "ja")
    found, _new = pick.occurrences(read, cues.tokens(read, "ja"), "ja", lambda key: False)
    return [(o.front, pick.front_reading(o, o.key, "ja", read.formal)) for o in found
            if o.key[0] in ("信ずる", "明日", "混ずる", "混じる")]


def test_a_card_is_named_as_its_line_writes_the_word(tmp_path):
    assert _sent(tmp_path, ["彼の言葉を信じてる。", "私も信じる。", "信ずる者は救われる。", "明日学校へ行く。", "あすの天気は雨だ。"]) == [
        ("信じる", "しんじる"), ("信じる", "しんじる"), ("信ずる", "しんずる"), ("明日", "あした"), ("あす", "あす")]


def test_a_line_whose_own_furigana_says_asu_keeps_it(tmp_path):
    assert _sent(tmp_path, ["明日(あす)の会議に出る。"]) == [("明日", "あす")]
    assert _sent(tmp_path, ["また明日（あした）の会議に出る。"]) == [("明日", "あした")]


def test_a_reader_that_never_saw_the_furigana_keeps_the_taggers_reading(tmp_path):
    # a book's sentences come without their ruby: 明日 stays as it was, never guessed
    read = cues.Cues()
    assert read.formal is None


def test_the_accent_drawn_is_the_shown_readings_own():
    # why: あす falls after its second mora, あした after its third: あす's accent over あした's kana is a wrong word's
    from app import journey_render
    assert plan_rules.accent_key("明日", "アス", "アシタ") == ("あした", "アシタ")
    assert plan_rules.accent_key("明日", "アス", "") == ("明日", "アス")
    assert plan_rules.accent_key("信ずる", "シンズル", "シンジル") == ("信ずる", "シンズル")
    pytest.importorskip("modules.junban.readings")
    pitch = journey_render.Pitch("ja", kanjium={})
    assert pitch.of(*plan_rules.accent_key("明日", "アス", "アシタ")).split(",")[0] == "3"
    assert pitch.of(*plan_rules.accent_key("私", "ワタクシ", "ワタシ")).split(",")[0] == "0"


def test_the_named_word_keeps_its_old_name_beside_the_new_one(tmp_path):
    path = tmp_path / "S01E01.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:03,000\n彼の言葉を信じた。\n", encoding="utf-8")
    read = cues.read(str(path), "ja")
    got = pick.pick(read, cues.tokens(read, "ja"), "ja", lambda key: key[0] != "信ずる", mode="unknown")
    (word,) = got["words"]
    assert (word["word"], word["reading"]) == ("信ずる", "シンズル")          # the key never moves
    assert (word["sent"], word["front_reading"]) == (["信じる", "信ずる"], "しんじる")
