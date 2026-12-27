"""A じる verb is shown as the text writes it, and 私 / 明日 with the reading people say (ENGINE 77).

UniDic files 信じて, 信じた and even 信じる under 信ずる / シンズル, so the list and the cards named a spelling and a reading
the shows never use. Shown only: the row stays (Word, Reading), and what cards and word lists match by never moves.
"""
import json
import os
from collections import Counter

import pytest

from app import cues, jmdict_data, plan_rules, practice, sentence_corpus
from app.connect import pick
from app.services import word_find, word_lists, word_marks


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
    assert word["orth"] == "信じる"             # the record's spelling: what tells the card is still this word


@pytest.mark.parametrize("key, orth, kana", [(("明日", "アス"), "明日", "アシタ"), (("信ずる", "シンズル"), "信じる", "シンジル"),
                                             (("信ずる", "シンズル"), "信ずる", "")])
def test_a_replan_reads_a_word_as_the_generate_does(key, orth, kana):
    from types import SimpleNamespace
    from app import plan_engine
    engine = plan_engine.Engine.__new__(plan_engine.Engine)
    engine._display, engine.plan = {}, SimpleNamespace(keys=[key + ("",)])      # (a plan's key holds more than two fields)
    engine._ja = True
    assert engine._kana(0, orth) == kana
    engine._ja = False                          # another language's readings are never touched
    assert engine._kana(0, orth) == ""


# --- places that hold a word with no line beside it: a mark, a search, Piyo's words (`library_orth`) ---------------- #
@pytest.mark.parametrize("lemma, forms, shown", [
    ("信ずる", {"信じ", "信ずれ"}, "信じる"), ("信ずる", {"しんじ"}, "信じる"), ("信ずる", (), "信じる"),
    ("信ずる", {"信ずれ", "信ぜよ"}, "信ずる"), ("準ずる", {"じゅんずる"}, "準ずる"),       # the じ of its stem says nothing
    ("混ずる", {"混じ"}, "混ずる"), ("食べる", {"食べ"}, "食べる"), ("肝に銘ずる", {"肝に銘じ"}, "肝に銘ずる")])
def test_a_word_with_no_counts_is_shown_as_the_library_writes_it(lemma, forms, shown):
    assert plan_rules.library_orth(lemma, forms) == shown


@pytest.fixture
def library():
    """A small library, read; `known(entries)` writes KnownWord.json."""
    root = os.environ["SURASURA_TEST_ROOT"]
    now = os.path.join(root, "data", "ja", "HighPriority", "夜明けの旅団")
    os.makedirs(now, exist_ok=True)
    with open(os.path.join(now, "第1話.txt"), "w", encoding="utf-8") as f:
        f.write("彼の言葉を信じた。\n恋を論ずれば長くなる。\n私は明日学校へ行く。\n")
    folder = os.path.join(root, "User Files", "ja")
    os.makedirs(folder, exist_ok=True)

    def known(entries):
        with open(os.path.join(folder, "KnownWord.json"), "w", encoding="utf-8") as f:
            json.dump({"words": [dict({"dictForm": w, "secondary": "", "knownStatus": "KNOWN",
                                       "created": f"2026-12-{20 - i:02d}T10:00:00"}, **({"source": source} if source else {}))
                                 for i, (w, source) in enumerate(entries)]}, f, ensure_ascii=False)
    known([])
    sentence_corpus.build("ja", os.path.join(root, "c-ja.zip"), progress=lambda message: None)
    word_find._KNOWN[0] = None
    yield known
    word_find._KNOWN[0] = None


MARK = word_marks.MARKED_SOURCE


def test_your_words_shows_a_mark_as_the_library_writes_it_and_a_card_as_its_learner_did(library):
    library([("信ずる", MARK), ("論ずる", MARK), ("感ずる", "Anki"), ("私", "Anki"), ("明日", MARK)])
    entries = word_lists.read("known", "ja").entries
    assert [(e.word, e.shown, e.reading) for e in entries] == [
        ("信ずる", "信じる", "しんじる"), ("論ずる", None, "ろんずる"), ("感ずる", None, ""),       # (never said in the library)
        ("私", None, "わたし"), ("明日", None, "あした")]
    assert word_lists.remove("known", "ja", ["信ずる"]).done == ["信ずる"]                         # the key stays the identity


def test_the_known_verb_reads_the_forms_over_a_read_only_store(library, monkeypatch):
    """`surasura-cli known` opens the store `mode=ro` alone, and really reads it: 論ずる, written so here, stays."""
    import sqlite3
    from tests import cli_helpers as h
    h.write_settings()
    library([("信ずる", MARK), ("論ずる", MARK)])
    opened, connect = [], sqlite3.connect
    monkeypatch.setattr(sqlite3, "connect", lambda path, *a, **k: opened.append(str(path)) or connect(path, *a, **k))
    code, line = h.call("known")
    assert code == 0, line
    assert {w["word"]: w["orth"] for w in line["words"]} == {"信ずる": "信じる", "論ずる": "論ずる"}
    stores = [path for path in opened if "token_store_" in path]
    assert stores and all("mode=ro" in path for path in stores), stores


def test_an_ignored_word_is_shown_so_too_and_its_line_stays(library):
    word_marks.apply("ja", [("信ずる", "ignore")])
    assert [(e.word, e.shown) for e in word_lists.read("ignore", "ja").entries if e.source == "list"] == [("信ずる", "信じる")]
    assert "信ずる" in open(word_lists.list_path("ignore", "ja"), encoding="utf-8").read().split()


@pytest.mark.parametrize("query, shown, reading", [
    ("信じる", "信じる", "しんじる"), ("しんじる", "信じる", "しんじる"), ("信ずる", "信じる", "しんじる"), ("しんずる", "信じる", "しんじる"),
    ("しんず", "信じる", "しんじる"), ("わたく", "私", "わたし"),       # half typed: no word yet, its old kana still leads to it
    ("わたし", "私", "わたし"), ("わたくし", "私", "わたし"), ("あした", "明日", "あした"), ("あす", "明日", "あした")])
def test_the_search_finds_a_known_word_by_both_its_forms(library, query, shown, reading):
    library([("信ずる", MARK), ("私", "Anki"), ("明日", "Anki")])
    (word,) = word_find.find("ja", query)[0]
    assert (word.shown, word.reading) == (shown, reading)


def test_piyos_newest_words_name_a_mark_as_the_list_does(library):
    library([("信ずる", MARK), ("感ずる", "Anki"), ("学校", MARK)])
    path = os.path.join(os.environ["SURASURA_TEST_ROOT"], "User Files", "ja", "KnownWord.json")
    assert practice.recent_terms(path, "ja") == ["信じる", "感ずる", "学校"]


def test_an_estimates_page_shows_a_word_as_its_lines_write_it():
    from app import arrivals_worker
    line = type("Cue", (), {"text": "彼の言葉を信じた。", "start": 1000})
    key, other = ("信ずる", "シンズル"), ("明日", "アス")
    view = type("View", (), {"index": {key: 0}})()
    rows = arrivals_worker.study_rows({"words": [key, other]}, {"spc": {0: ({"信ずる": 1}, {"信じ": 1})}}, view, None,
                                      [line], "第1話")
    assert [(r["Word"], r["Reading"], r["Orth"], r["Kana"]) for r in rows] == [
        ("信ずる", "シンズル", "信じる", "シンジル"), ("明日", "アス", "明日", "アシタ")]
    assert rows[0]["Context 1"] == "彼の言葉を信じた。"
    line.text = "神を信ずる者。"                       # a title that writes the ずる form keeps it
    (row,) = arrivals_worker.study_rows({"words": [key]}, {"spc": {0: ({"信ずる": 1}, {"信ずる": 1})}}, view, None, [line],
                                        "第1話")
    assert (row["Orth"], row["Kana"]) == ("信ずる", "")
