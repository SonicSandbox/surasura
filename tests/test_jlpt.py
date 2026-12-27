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
    ("カメラ", ("カメラ", "カメラ")),         # a loanword: its lemma as the store keeps it (SANITIZE_JA)
    ("一つ", ("一つ", "ヒトツ")),            # words since ENGINE 77 and 78
    ("いくつ", ("幾つ", "イクツ")),
    ("すみません", ("すみません", "スミマセン")),
    ("一日", ("一日", "イチニチ")),
])
def test_a_jlpt_word_reaches_the_store_key_the_card_ladder_gives_it(word, key):
    assert _word(word, "N5").key == key


@pytest.mark.parametrize("word, cause", [
    ("じゃ", "reading"),                   # the tokenizer's で: it would count every particle で
    ("五日", "counter"),                   # いつか, read as 日 alone
    ("三", "number"),
    ("もう一度", "phrase"),
    ("二", "number"),                      # read in に in its own example, the particle: never the word's key
    ("毎年", "reading"),                    # まいねん, read マイトシ in every line
])
def test_a_word_the_tokenizer_cant_read_as_one_word_of_its_reading_is_counted_apart(word, cause):
    got = _word(word, "N5")
    assert got.key is None and got.how == cause


@pytest.mark.parametrize("word, level, key", [
    ("金", "N3", ("金", "カネ")),            # alone the name キン; お金が is カネ
    ("年", "N5", ("年", "トシ")),            # alone ネン, 'a year'
    ("割る", "N3", ("割る", "ワル")),         # alone 割れる
    ("だます", "N2", ("騙す", "ダマス")),      # alone だ + ます
    ("大分", "N4", ("大分", "ダイブ")),        # alone the place オオイタ
])
def test_a_word_misread_alone_reaches_the_key_its_own_example_lines_give_it(word, level, key):
    got = _word(word, level)
    assert got.key == key and got.how == "line"


def test_a_homograph_in_a_words_own_examples_never_becomes_its_key():
    # one wrong key would count every に as 二, every よし! as the reed, every いる as 入る
    lent = {word.key for word in jlpt.words() if word.how == "line"}
    assert not lent & {("に", "ニ"), ("た", "タ"), ("よし", "ヨシ"), ("居る", "イル")}
    sounds = [(word.key[1], word.reading) for word in jlpt.words() if word.how == "line"]
    assert len(sounds) == 75 and all(key == "".join(chr(ord(c) + 0x60) for c in said) for key, said in sounds)


@pytest.mark.parametrize("word, reading, spellings, tokens, key", [
    # said とし once, ねん twice: the reading decides, never the spelling's count
    ("年", "とし", ["年", "歳"], [("年", "ネン", "年", "年"), ("年", "トシ", "年", "年"), ("年", "ネン", "年", "年")],
     ("年", "トシ")),
    # written and said as the word, but keyed as another (要る): not this word's key
    ("入る", "いる", ["入る"], [("要る", "イル", "入る", "入る")], None),
    # two of its own spellings keyed: the most met, wherever it comes
    ("だます", "だます", ["騙す", "瞞す"], [("瞞す", "ダマス", "だます", "だます"), ("騙す", "ダマス", "だます", "だます"),
                                      ("騙す", "ダマス", "だます", "だます")], ("騙す", "ダマス")),
    ("二", "に", ["二"], [("二", "ニ", "弐", "弐")], None),        # its key, but written as no spelling of it
    ("年", "とし", [], [], None),                               # no example at all
])
def test_a_key_from_a_line_is_the_words_own_reading_spelling_and_the_most_met(word, reading, spellings, tokens, key):
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    try:
        import build_jlpt_data
    finally:
        sys.path.remove(os.path.join(ROOT, "scripts"))

    class Lines:                            # a line a token: what the reader found in each example
        def tokens(self, text):
            return [tokens[int(text)]]

    assert build_jlpt_data.in_a_line(Lines(), word, reading, spellings, map(str, range(len(tokens)))) == key


def test_the_table_matches_what_the_tokenizer_reads_today():
    # A tokenizer change (a parsing word rule) can move a key: these spot checks fail then, and the table is rebuilt
    # (scripts/build_jlpt_data.py). Every 25th word, so one of each kind of reading comes up.
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    try:
        import build_jlpt_data
        reader = build_jlpt_data.Reader()
        for word in jlpt.words()[::25]:
            if word.how == "line":          # (read alone it reaches none: its example lines gave the key)
                assert not build_jlpt_data.read_word(reader, word.word, word.reading)[0], word
                continue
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
    assert {w.word for w in apart} >= {"じゃ", "五日", "もう一度"}
    assert len({c.key for c in grid}) == len(grid)


def test_the_grid_reads_a_word_as_the_list_does():
    # Why: 私 わたし on the list and わたくし here were one word shown as two; 明日 あす is a row of its own beside あした
    said = {(c.word, c.reading) for level in jlpt.LEVELS for c in jlpt.cells(level, {}, lambda k: False)[0]}
    assert ("私", "わたし") in said and ("私", "わたくし") not in said
    assert {("明日", "あした"), ("明日", "あす")} <= said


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


# --- grammar: Sonic's rules (2026-12-18, SPEC § 9 Q4–Q7) ------------------------------------------------------- #
@pytest.fixture(scope="module")
def read_line():
    tokenizer = analyzer.JapaneseTokenizer()
    by_pattern = {p.pattern: p.index for p in jlpt.points()}

    def read(text):
        analyzer.SANITIZE_JA = True
        tokens = [t for sentence in tokenizer.tokenize_sentences(text) for t in sentence[1]]
        got = jlpt.file_points([tokens])
        return {pattern: bool(got[i][1]) for pattern, i in by_pattern.items() if i in got}
    return read


@pytest.mark.parametrize("line", ["走ることにした", "毎朝走ることにします", "明日から走ることにしよう"])
def test_grammar_is_found_by_the_words_dictionary_forms_in_every_conjugation(read_line, line):
    assert "〜ことにする" in read_line(line)                      # Q4: 為る in any form


def test_the_longest_grammar_wins_a_line_spoken_じゃ_too(read_line):
    for line in ("これは高いわけではない", "これは高いわけじゃない"):
        got = read_line(line)
        assert "〜わけではない" in got and "〜わけだ" not in got   # Q5
    assert "〜わけだ" in read_line("寒いわけだ")


def test_where_the_grammar_is_the_form_the_form_is_checked(read_line):
    got = read_line("そんなことしようものなら")                   # Q6: ものなら is no ものだ
    assert "〜ものなら" in got and "〜ものだ" not in got
    assert "〜ましょう" in read_line("もう帰りましょう")
    assert "〜ましょう" not in read_line("もう帰ります")           # not every ます


def test_a_grammar_point_that_is_also_a_plain_word_is_sure_only_at_the_lines_end(read_line):
    assert read_line("子供は遊ぶものだ")["〜ものだ"] is True       # Q7: last, a sure line (its example)
    assert read_line("今夜うちに来て")["〜うちに"] is False        # うち 'home': counted ≈, never the example
    assert all(p.plain for p in jlpt.points() if p.pattern in ("〜ものだ", "〜うちに", "〜わけだ"))
    assert not any(p.plain for p in jlpt.points() if p.pattern in ("〜ことにする", "〜ましょう"))


def test_a_point_its_own_examples_never_show_is_never_matched():
    unfound = [p for p in jlpt.points() if not p.found]
    assert 0 < len(unfound) < 60                                    # counted apart: one folded row
    sentences = [[(lemma, "", surface or lemma, surface or lemma) for piece in form for lemma, surface in piece]
                 for p in unfound for form in p.forms]
    assert not set(jlpt.file_points(sentences)) & {p.index for p in unfound}


def test_a_file_with_no_lines_or_no_grammar_finds_nothing():
    assert jlpt.file_points([]) == {}
    assert jlpt.file_points([[("ＡＢＣ", "", "ＡＢＣ", "ＡＢＣ")]]) == {}


def test_the_indexer_keeps_each_files_grammar_once_and_only_while_the_file_reads_the_same(tmp_path):
    # The grammar is found once a file on the indexer (`Store.update_grammar`), never at every Generate; a file that
    # changes is read again, one that goes leaves no row, and a row of an older stamp is never handed out.
    store, _user_files = _library(tmp_path, [])
    try:
        path = store.conn.execute("SELECT path FROM files").fetchone()[0]
        assert store.grammar_hits([path]) == {}                    # not found yet: left out
        assert store.update_grammar() == 1
        assert store.update_grammar() == 0                         # the same file: nothing read again
        hits = store.grammar_hits([path])[path]
        sentences = [tokens for _text, tokens in store.file_tokens(path)]
        assert hits == {k: tuple(v) for k, v in jlpt.file_points(sentences).items()}
        assert hits                                                # an episode's lines hold grammar
        store.conn.execute("UPDATE files SET mtime = mtime + 1")
        store.conn.commit()
        assert store.grammar_hits([path]) == {}                    # an older stamp is never read as this one
        store.conn.execute("DELETE FROM files")
        store.conn.commit()
        store.update_grammar()
        assert store.conn.execute("SELECT COUNT(*) FROM grammar").fetchone()[0] == 0
    finally:
        store.close()
