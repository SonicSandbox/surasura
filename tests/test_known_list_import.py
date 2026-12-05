"""One known-words import for a Migaku export or a list of words (MIGAKU-LIST; Sonic 2026-12-04: autodetect, ask add or
replace only when known words already exist, sentence lines left out, Migaku's Known only).

What a wrong answer would cost: a learner's known words wiped by an "add", or a list's sentences, notes or id column
written as known words; a word the learner took back to Still learning made known again by an import; a Migaku card
still learning counted known through the add path; the numbers the question states not the numbers written.
The lists are realistic samples in `tests/Test Resources/<lang>/known_lists/` (never a tester's file); the Migaku
exports are the ones `tests/test_migaku_importer.py` reads.
"""
import json
import os
import sqlite3
import sys

import pytest

from app import anki_sync, importers_view, migaku_converter
from app.migaku_converter import convert_db_to_json, read_any
from app.path_utils import get_user_files_path


def _list(res, name):
    return os.path.join(res, "known_lists", name)


def _forms(words):
    return [w["dictForm"] for w in words]


def _write_known(language, words):
    folder = get_user_files_path(language)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "KnownWord.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"exportDate": "2026-12-01T10:00:00", "source": "AnkiConnect", "words": words}, f, ensure_ascii=False)
    return path


def _read_known(language):
    with open(os.path.join(get_user_files_path(language), "KnownWord.json"), encoding="utf-8") as f:
        return json.load(f)


# What the learner holds before an add: Anki's cards, a word marked known by hand, a word taken back to Still learning
# (its Anki entry turned not known), and a word dismissed in an earlier Migaku import.
JA_CURRENT = [
    {"dictForm": "勉強", "knownStatus": "KNOWN", "hasCard": 1, "source": "AnkiConnect"},
    {"dictForm": "仲間", "knownStatus": "KNOWN", "hasCard": 0, "source": "Surasura"},
    {"dictForm": "魔法", "knownStatus": "LEARNING", "hasCard": 0, "source": "AnkiConnect",
     "notKnown": {"knownStatus": "KNOWN", "hasCard": 1, "at": "2026-12-01T09:00:00", "ms": 1764579600000}},
    {"dictForm": "えっと", "knownStatus": "IGNORED", "hasCard": 0},
]


# --- telling them apart, and reading a list ------------------------------------------------------------------------ #
def test_a_plain_japanese_list_reads_one_word_a_line_and_leaves_its_sentence_out(ja_resources_dir):
    """Blank and # lines are no words; 今日はいい天気ですね。 holds a sentence mark: left out and counted; 食べる twice is
    one word; ｶﾀｶﾅ (halfwidth) is Japanese, kept as written."""
    words, split, kind = read_any(_list(ja_resources_dir, "known_words.txt"), "ja")
    assert kind == "list"
    assert _forms(words) == ["勉強", "食べる", "冒険", "仲間", "約束", "魔法", "勇者", "ｶﾀｶﾅ", "旅"]
    assert split == migaku_converter.Split(known=9, learning=0, deleted=0, left_out=1)
    assert {w["knownStatus"] for w in words} == {"KNOWN"} and {w["hasCard"] for w in words} == {0}
    assert {w["source"] for w in words} == {migaku_converter.LIST_SOURCE} and {w["language"] for w in words} == {"ja"}


def test_a_csv_takes_the_column_its_header_names_and_skips_the_header(ja_resources_dir, zh_resources_dir):
    """Word,Reading,Meaning: the first column, by its name; 拼音,词语,释义: the second (词语), never the pinyin. A row
    whose word is a sentence is left out."""
    words, split, kind = read_any(_list(ja_resources_dir, "known_words.csv"), "ja")
    assert kind == "list" and _forms(words) == ["勉強", "宿屋", "準備", "仲間", "走る"] and split.left_out == 1
    words, split, kind = read_any(_list(zh_resources_dir, "vocab.csv"), "zh")
    assert _forms(words) == ["认真", "夜市", "小吃"] and split.left_out == 1


def test_a_tsv_without_a_header_takes_its_first_column(ja_resources_dir):
    """An Anki "notes in plain text" export: tab-separated, no header — every row's first field is the word."""
    words, split, _kind = read_any(_list(ja_resources_dir, "anki_export.tsv"), "ja")
    assert _forms(words) == ["食べる", "飲む", "学校", "先生"] and split.left_out == 0


def test_a_chinese_list_leaves_out_its_question_and_a_line_with_no_chinese(zh_resources_dir):
    words, split, kind = read_any(_list(zh_resources_dir, "known_words.txt"), "zh")
    assert kind == "list" and _forms(words) == ["认真", "商店", "关上", "夜市", "小吃"]
    assert split.left_out == 2                                 # 你吃饭了吗？ and hello


def test_a_header_of_other_words_is_skipped_without_counting_it(tmp_path):
    """Front,Back names no word column but holds no Japanese: a header, skipped — never "1 line left out"."""
    p = tmp_path / "deck.csv"
    p.write_text("Front,Back\n猫,ねこ\n犬,いぬ\n", encoding="utf-8")
    words, split, _kind = read_any(str(p), "ja")
    assert _forms(words) == ["猫", "犬"] and split.left_out == 0


def test_a_header_with_no_delimiter_over_tab_separated_rows_still_splits_them(tmp_path):
    """The delimiter is judged on the lines under the first: a lone `word` header over TSV rows."""
    p = tmp_path / "deck.tsv"
    p.write_text("word\n猫\tねこ\n犬\tいぬ\n", encoding="utf-8")
    words, split, _kind = read_any(str(p), "ja")
    assert _forms(words) == ["猫", "犬"] and split.left_out == 0


def test_the_delimiter_is_the_one_most_lines_hold_and_a_lone_csv_line_still_splits(tmp_path):
    """A plain list with one `word,reading` line takes its word; a CSV with one tab-holding line stays a CSV."""
    p = tmp_path / "mixed.txt"
    p.write_text("猫\n犬\n一石二鳥,いっせきにちょう\n", encoding="utf-8")
    assert _forms(read_any(str(p), "ja")[0]) == ["猫", "犬", "一石二鳥"]
    p.write_text("猫,ねこ\n犬,いぬ\n鳥,とり\t(bird)\n", encoding="utf-8")
    assert _forms(read_any(str(p), "ja")[0]) == ["猫", "犬", "鳥"]


def test_an_add_writes_each_new_word_once_and_never_ignores_a_word_the_learner_knows(tmp_path):
    """Migaku holds 夜市 twice (two readings) and ignores 认真, which the learner knows: one 夜市 added, 认真 left
    known and not ignored."""
    db = tmp_path / "MigakuDb.db"
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE WordList (dictForm TEXT, secondary TEXT, knownStatus TEXT, hasCard INTEGER, "
                 "language TEXT)")
    conn.executemany("INSERT INTO WordList VALUES (?, ?, ?, ?, ?)",
                     [("夜市", "yèshì", "KNOWN", 0, "zh"), ("夜市", "yè shì", "KNOWN", 0, "zh"),
                      ("认真", "rènzhēn", "IGNORED", 0, "zh"), ("小吃", "xiǎochī", "IGNORED", 0, "zh")])
    conn.commit()
    conn.close()
    _write_known("zh", [{"dictForm": "认真", "knownStatus": "KNOWN", "hasCard": 1, "source": "AnkiConnect"}])
    assert convert_db_to_json(str(db), language="zh", add=True, expect=(1, 2)) is True
    added = [(w["dictForm"], w["knownStatus"]) for w in _read_known("zh")["words"][1:]]
    assert added == [("夜市", "KNOWN"), ("小吃", "IGNORED")]


def test_a_list_starting_with_a_word_that_names_a_column_keeps_it(tmp_path):
    """言葉 alone on the first line is a word of the list, never a header (a header word skips only beside other cells,
    or in English)."""
    p = tmp_path / "list.txt"
    p.write_text("言葉\n約束\n", encoding="utf-8")
    assert _forms(read_any(str(p), "ja")[0]) == ["言葉", "約束"]
    p.write_text("Word\n言葉\n", encoding="utf-8")
    assert _forms(read_any(str(p), "ja")[0]) == ["言葉"]


def test_a_stray_quote_spoils_only_its_own_line_and_a_short_row_is_counted(tmp_path):
    """csv would read an unclosed quote on through the next lines: each line is its own row. A row without the word's
    column (the header named the second) is counted left out, never dropped unsaid."""
    p = tmp_path / "vocab.csv"
    p.write_text('拼音,词语\n"xiǎo,小吃\nyèshì,夜市\nrènzhēn\n', encoding="utf-8")
    words, split, _kind = read_any(str(p), "zh")
    assert _forms(words) == ["夜市"] and split.left_out == 2      # the quoted line and the short one, counted


def test_crlf_and_a_shift_jis_list_read_as_the_same_words(tmp_path, ja_resources_dir):
    """A list saved by Windows Notepad in Shift_JIS with CRLF line ends reads as the UTF-8 one does (read_text, F1)."""
    with open(_list(ja_resources_dir, "known_words.txt"), encoding="utf-8") as f:
        text = f.read()
    p = tmp_path / "sjis.txt"
    p.write_bytes(text.replace("\n", "\r\n").encode("cp932"))
    assert _forms(read_any(str(p), "ja")[0]) == _forms(read_any(_list(ja_resources_dir, "known_words.txt"), "ja")[0])


def test_an_over_long_line_and_a_line_of_only_symbols_are_left_out(tmp_path):
    p = tmp_path / "notes.txt"
    p.write_text("猫\n" + "猫" * 70 + "\n・・・\n犬\n", encoding="utf-8")
    words, split, _kind = read_any(str(p), "ja")
    assert _forms(words) == ["猫", "犬"] and split.left_out == 2


def test_an_empty_list_or_one_of_only_sentences_never_touches_the_known_words(tmp_path, zh_resources_dir):
    """Nothing to import: the child refuses, and the file the learner has stays byte for byte."""
    known = _write_known("zh", [{"dictForm": "认真", "knownStatus": "KNOWN", "hasCard": 1}])
    before = open(known, "rb").read()
    for text in ("", "\n\n# 只有注释\n", "你吃饭了吗？\n他把门关上了。\n"):
        p = tmp_path / "empty.txt"
        p.write_text(text, encoding="utf-8")
        assert read_any(str(p), "zh")[0] == []
        for add in (False, True):
            assert convert_db_to_json(str(p), language="zh", add=add) is False
    assert open(known, "rb").read() == before


def test_an_sqlite_file_without_a_word_list_is_still_not_migaku(tmp_path):
    p = tmp_path / "other.db"
    conn = sqlite3.connect(str(p))
    conn.execute("CREATE TABLE notes (id INTEGER)")
    conn.commit()
    conn.close()
    with pytest.raises(migaku_converter.NotMigaku):
        read_any(str(p), "ja")


def test_migaku_rows_that_are_sentences_are_left_out_and_counted(tmp_path):
    """Sonic: sentence lines left out — a Migaku row too (whatever its status)."""
    p = tmp_path / "MigakuDb.db"
    conn = sqlite3.connect(str(p))
    conn.execute("CREATE TABLE WordList (dictForm TEXT, knownStatus TEXT, hasCard INTEGER, language TEXT, del INTEGER)")
    conn.executemany("INSERT INTO WordList VALUES (?, ?, ?, ?, ?)",
                     [("夜市", "KNOWN", 0, "zh", 0), ("你吃饭了吗？", "KNOWN", 1, "zh", 0), ("小吃", "LEARNING", 1, "zh", 0)])
    conn.commit()
    conn.close()
    words, split, kind = read_any(str(p), "zh")
    assert kind == "migaku" and _forms(words) == ["夜市", "小吃"]
    assert split == migaku_converter.Split(known=1, learning=1, deleted=0, left_out=1)


# --- add ------------------------------------------------------------------------------------------------------------ #
def test_adding_a_list_keeps_every_word_the_learner_has_and_adds_only_new_ones(ja_resources_dir):
    """勉強 (Anki) and 仲間 (marked by hand) stay as they were, never written twice; 魔法, taken back to Still learning,
    stays not known (the learner's mark wins over an import); えっと stays ignored; the file's other keys stay; a dated
    backup is kept first."""
    path = _write_known("ja", JA_CURRENT)
    lst = _list(ja_resources_dir, "known_words.txt")
    words = read_any(lst, "ja")[0]
    now, after = anki_sync.add_numbers("ja", words)
    assert (now, after) == (2, 8)                              # + 食べる 冒険 約束 勇者 ｶﾀｶﾅ 旅
    assert convert_db_to_json(lst, language="ja", add=True, expect=(now, after)) is True
    data = _read_known("ja")
    assert data["source"] == "AnkiConnect"                     # the file's own keys kept; dated now, as the .apkg add
    assert data["exportDate"] != "2026-12-01T10:00:00"
    assert data["words"][:4] == JA_CURRENT
    assert _forms(data["words"][4:]) == ["食べる", "冒険", "約束", "勇者", "ｶﾀｶﾅ", "旅"]
    assert anki_sync.count_known("ja") == after
    assert os.listdir(os.path.join(os.path.dirname(path), ".trash"))


def test_adding_migakus_export_adds_its_known_and_new_ignored_words_and_nothing_still_learning(zh_resources_dir):
    """Known only through the add path too: a row still learning or on a card adds nothing; an ignored word the
    learner doesn't have yet comes in ignored; one they know stays known."""
    db = os.path.join(zh_resources_dir, "MigakuDb.db")
    exported, split, _kind = read_any(db, "zh")
    known_forms = {anki_sync._norm(w["dictForm"]) for w in exported if w["knownStatus"] == "KNOWN"}
    ignored = [w for w in exported if w["knownStatus"] == "IGNORED"]
    first = sorted(known_forms)[0]
    _write_known("zh", [{"dictForm": first, "knownStatus": "KNOWN", "hasCard": 1, "source": "AnkiConnect"},
                        {"dictForm": "夜市", "knownStatus": "KNOWN", "hasCard": 0, "source": "Surasura"}])
    now, after = anki_sync.add_numbers("zh", exported)
    assert (now, after) == (2, 2 + len(known_forms - {first}))
    assert convert_db_to_json(db, language="zh", add=True, expect=(now, after)) is True
    written = _read_known("zh")["words"]
    added = written[2:]
    assert {w["knownStatus"] for w in added} <= {"KNOWN", "IGNORED"}
    assert len([w for w in added if w["knownStatus"] == "IGNORED"]) == len(ignored)
    assert [w["dictForm"] for w in written].count(first) == 1
    assert anki_sync.count_known("zh") == after and split.known == 16


def test_an_add_refuses_when_the_numbers_moved_since_the_question(ja_resources_dir):
    _write_known("ja", JA_CURRENT)
    lst = _list(ja_resources_dir, "known_words.txt")
    before = _read_known("ja")
    with pytest.raises(anki_sync.NumbersChanged):
        convert_db_to_json(lst, language="ja", add=True, expect=(2, 7))
    assert _read_known("ja") == before


def test_adding_to_a_known_words_file_in_the_old_list_shape_keeps_its_shape(ja_resources_dir):
    """A KnownWord.json that is a bare list (an older writer's) is added to as a list."""
    folder = get_user_files_path("ja")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "KnownWord.json"), "w", encoding="utf-8") as f:
        json.dump(JA_CURRENT[:1], f, ensure_ascii=False)
    assert convert_db_to_json(_list(ja_resources_dir, "anki_export.tsv"), language="ja", add=True) is True
    data = _read_known("ja")
    assert isinstance(data, list) and _forms(data) == ["勉強", "食べる", "飲む", "学校", "先生"]


# --- replace with a list, and the plan ------------------------------------------------------------------------------ #
def test_replacing_with_a_list_keeps_past_graduates_and_drops_the_rest(zh_resources_dir):
    """A replace from a list follows every replace's rule (IK-40): the list's words + past Graduates' words."""
    _write_known("zh", [{"dictForm": "城南", "knownStatus": "KNOWN", "hasCard": 0, "source": "GraduatedList"},
                        {"dictForm": "纪念", "knownStatus": "KNOWN", "hasCard": 1, "source": "AnkiConnect"}])
    lst = _list(zh_resources_dir, "known_words.txt")
    plan = importers_view.migaku_plan(lst, "zh")
    assert (plan.kind, plan.now, plan.after, plan.graduated, plan.added) == ("list", 2, 6, 1, 7)
    assert convert_db_to_json(lst, language="zh", expect=tuple(int(n) for n in importers_view.expect_arg(plan).split(",")))
    assert set(_forms(_read_known("zh")["words"])) == {"认真", "商店", "关上", "夜市", "小吃", "城南"}


def test_the_plan_asks_nothing_but_the_import_when_there_are_no_known_words(ja_resources_dir, zh_resources_dir):
    """Sonic: ask add or replace only if known words already exist — none: `added` is None and the import replaces
    (with nothing to lose). ja + zh."""
    for res, lang, name in ((ja_resources_dir, "ja", "known_words.txt"), (zh_resources_dir, "zh", "vocab.csv")):
        plan = importers_view.migaku_plan(_list(res, name), lang)
        assert plan.kind == "list" and plan.now == 0 and plan.added is None and plan.after == plan.words
    plan = importers_view.migaku_plan(os.path.join(zh_resources_dir, "MigakuDb.db"), "zh")
    assert plan.kind == "migaku" and plan.added is None


def test_an_add_whose_words_are_all_known_already_adds_nothing(ja_resources_dir):
    _write_known("ja", [{"dictForm": w, "knownStatus": "KNOWN", "hasCard": 1}
                        for w in ("食べる", "飲む", "学校", "先生")])
    plan = importers_view.migaku_plan(_list(ja_resources_dir, "anki_export.tsv"), "ja")
    assert (plan.now, plan.added) == (4, 4) and importers_view.expect_arg(plan, add=True) == "4,4"


def test_the_child_takes_add_from_its_command_line(ja_resources_dir, monkeypatch):
    """The window's argv: `--add --expect now,after`; the exit code says it worked."""
    _write_known("ja", JA_CURRENT)
    lst = _list(ja_resources_dir, "anki_export.tsv")
    monkeypatch.setattr(sys, "argv", ["migaku_converter.py", lst, "--language", "ja", "--expect", "2,6", "--add"])
    with pytest.raises(SystemExit) as end:
        migaku_converter.main()
    assert end.value.code == 0 and anki_sync.count_known("ja") == 6
