"""YARDSTICK: the JLPT levels against the learner's own library (`app/jlpt_data.py`, built by
scripts/build_jlpt_data.py; read by `app/jlpt.py`) — on real Japanese: OpenJLPT's own words and an episode from
`tests/Test Resources/ja`.

What a wrong answer would cost: a level's bar that counts a word Surasura reads as another word (じゃ 'well then' as
the particle で: every で in the library would light N5), or a word the tokenizer splits guessed at instead of set
apart; a word known only by the Graduated or Ignore list shown as known; a Chinese learner shown a JLPT tile; the
table edited by hand away from its build, or shipped without OpenJLPT's licence.
"""
import json
import os
import shutil
import sys

import pytest

from app import analyzer, jlpt, jlpt_data
from app import token_index as ti

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EPISODE = "placed_episode.srt"


@pytest.fixture(autouse=True)
def _sanitized(monkeypatch):
    monkeypatch.setattr(analyzer, "SANITIZE_JA", True)     # as analyzer.main sets it


def _word(text, level=None):
    return next(w for w in jlpt.words() if w.word == text and (level is None or w.level == level))


# --- the table ------------------------------------------------------------------------------------------------- #
def test_the_table_holds_every_openjlpt_word_and_grammar_point_by_level():
    per_level = {name: sum(1 for w in jlpt.words() if w.level == name) for name in jlpt.LEVELS}
    assert per_level == {"N5": 674, "N4": 630, "N3": 1659, "N2": 1778, "N1": 3070}
    assert len(jlpt_data.GRAMMAR.splitlines()) == 526
    assert jlpt_data.OPENJLPT == "0.3.0" and jlpt_data.LEVELS == jlpt.LEVELS


def test_the_table_carries_its_licence_and_says_the_levels_are_the_communitys():
    # CC BY-SA 4.0: credit OpenJLPT and its upstreams, link the licence, share alike (its NOTICE.md)
    doc = jlpt_data.__doc__
    for needed in ("GENERATED, DO NOT EDIT", "OpenJLPT", "CC BY-SA 4.0", "creativecommons.org/licenses/by-sa/4.0",
                   "Jonathan Waller", "JMdict", "EDRDG", "no official JLPT list", "shared under the same licence"):
        assert needed in doc


@pytest.mark.parametrize("word, key", [
    ("会う", ("会う", "アウ")),            # as written
    ("する", ("為る", "スル")),            # a kana word: UniDic's lemma, by its spelling (orth first)
    ("朝ごはん", ("朝御飯", "アサゴハン")),   # the content's spelling, UniDic's lemma
    ("明日", ("明日", "アシタ")),          # read アス alone: its reading in kana reaches the word it is
    ("方", ("方", "カタ")),
    ("カメラ", ("カメラ-camera", "カメラ")),   # a loanword: UniDic's lemma names its source, as the store keeps it
])
def test_a_jlpt_word_reaches_the_store_key_the_card_ladder_gives_it(word, key):
    assert _word(word, "N5").key == key


@pytest.mark.parametrize("word, cause", [
    ("じゃ", "reading"),                   # the tokenizer's で: it would count every particle で
    ("一日", "counter"),                   # read as 日 alone
    ("三", "number"),
    ("それから", "phrase"),
    ("年", "reading"),                     # とし, read ネン
])
def test_a_word_the_tokenizer_cant_read_as_one_word_of_its_reading_is_counted_apart(word, cause):
    got = _word(word, "N5")
    assert got.key is None and got.how == cause


def test_the_table_matches_what_the_tokenizer_reads_today():
    # A tokenizer change (a parsing word rule) can move a key: these spot checks fail then, and the table is rebuilt
    # (scripts/build_jlpt_data.py). Every 25th word, so one of each kind of reading comes up.
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    try:
        import build_jlpt_data
        reader = build_jlpt_data.Reader()
        for word in jlpt.words()[::25]:
            lemma, key_reading, how = build_jlpt_data.read_word(reader, word.word, word.reading)
            assert ((lemma, key_reading) if lemma else None, how or ".") == (word.key, word.how), word
    finally:
        sys.path.remove(os.path.join(ROOT, "scripts"))


# --- the counts ------------------------------------------------------------------------------------------------ #
def test_levels_count_each_state_once_and_a_shared_key_once():
    counts = {("会う", "アウ"): 3, ("青", "アオ"): 1, ("赤", "アカ"): 2}
    known = {("会う", "アウ")}
    aside = {"赤"}
    n5 = jlpt.levels(counts, lambda k: k in known, lambda k: k[0] in aside)[0]
    assert (n5.known, n5.waiting, n5.aside) == (1, 1, 1)
    assert n5.apart == sum(1 for w in jlpt.words() if w.level == "N5" and w.key is None) > 0
    keys = {w.key for w in jlpt.words() if w.level == "N5" and w.key}
    assert n5.total == len(keys) + n5.apart                      # 帰る / 返る-like pairs count once
    assert n5.absent == len(keys) - 3


def test_an_empty_library_and_no_known_words_leave_every_word_absent():
    for level in jlpt.levels({}, lambda k: False):
        assert level.known == level.waiting == level.aside == 0
        assert level.absent + level.apart == level.total


def test_the_grid_puts_known_then_coming_up_in_study_order_then_aside_then_absent():
    counts = {("会う", "アウ"): 3, ("青", "アオ"): 1, ("赤", "アカ"): 2, ("朝", "アサ"): 9}
    first = {("青", "アオ"): 4, ("朝", "アサ"): 7, ("赤", "アカ"): 1}
    grid, apart = jlpt.cells("N5", counts, lambda k: k == ("会う", "アウ"), lambda k: k[0] == "赤", first)
    assert [c.word for c in grid[:4]] == ["会う", "青", "朝", "赤"]   # 青 met before 朝, whatever the uses
    assert [c.state for c in grid[:4]] == ["known", "waiting", "waiting", "aside"]
    assert all(c.state == "absent" for c in grid[4:])
    assert {w.word for w in apart} >= {"じゃ", "一日", "それから"}
    assert len({c.key for c in grid}) == len(grid)


# --- the read, on a real store ----------------------------------------------------------------------------------- #
def _library(tmp_path, known_words, lists=None):
    data = tmp_path / "data" / "ja" / "HighPriority"
    data.mkdir(parents=True)
    episode = str(data / EPISODE)
    shutil.copy(os.path.join(ROOT, "tests", "Test Resources", "ja", EPISODE), episode)
    store = ti.reconcile_language("ja", [episode], path=str(tmp_path / "store.db"))
    user_files = tmp_path / "User Files" / "ja"
    user_files.mkdir(parents=True)
    words = [{"dictForm": w, "secondary": "", "knownStatus": "KNOWN", "language": "ja"} for w in known_words]
    (user_files / "KnownWord.json").write_text(json.dumps({"words": words}, ensure_ascii=False), encoding="utf-8")
    for name, text in (lists or {}).items():
        (user_files / name).write_text(text, encoding="utf-8")
    return ti.open_store("ja", store.path), str(user_files)


def test_the_read_counts_the_episodes_words_known_waiting_and_aside(tmp_path):
    # The episode holds 先生, 授業, 時間, 門 (N5) among others; 先生 is known, 門 graduated: never shown known.
    store, user_files = _library(tmp_path, ["先生"], {"GraduatedList.txt": "門\n"})
    try:
        got = jlpt.read("ja", store=store, user_files=user_files)
    finally:
        store.close()
    n5 = got.levels[0]
    assert got.known(("先生", "センセイ")) and not got.known(("門", "モン"))
    assert got.aside(("門", "モン"))
    assert n5.known == 1 and n5.aside == 1
    assert n5.waiting == sum(1 for k in {w.key for w in jlpt.words() if w.level == "N5" and w.key}
                             if k in got.counts and k not in (("先生", "センセイ"), ("門", "モン")))
    assert n5.waiting >= 10                                     # 授業, 時間, 聞く, 暗い …


def test_chinese_and_a_library_with_no_store_show_no_jlpt(tmp_path, monkeypatch):
    assert jlpt.read("zh") is None
    monkeypatch.setattr(ti, "store_path_for", lambda language: str(tmp_path / "none.db"))
    assert jlpt.read("ja") is None
