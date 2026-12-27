"""JLPT-APART: the JLPT words Surasura can't count (no key of the token store's: 毎年 まいねん, 一つ, それから) marked known one
by one, and the learner's own lines found for them as they are written.

What a wrong answer would cost a learner: a ✓ on 年 (とし) that makes 年 (ねん) known, or one on 一つ that makes つ known; a
level that drops because a word was marked; a mark lost when a later table finds the word a key; 今年's line shown for 年.
"""
import json
import os

import pytest

from app import analyzer, jlpt, path_utils, token_index
from app.services import grammar_marks as G
from app.services import jlpt_words
from app.sentence_corpus import spelled_at


@pytest.fixture(autouse=True)
def _own_undo_stack(monkeypatch):
    monkeypatch.setattr(G, "_UNDO", {})


def _word(text, reading):
    return next(w for w in jlpt.words() if (w.word, w.reading) == (text, reading))


def _none(_key):
    return False


# --- the mark: this word alone --------------------------------------------------------------------------------- #
def test_a_marked_word_is_known_in_its_level_and_no_other_word_is():
    # Why: 開く is あく (N5, no key) and ひらく (N4, a key): the ✓ on あく must leave ひらく coming up
    aku, hiraku = _word("開く", "あく"), _word("開く", "ひらく")
    assert aku.key is None and hiraku.key is not None
    counts = {hiraku.key: 7}
    before, after = jlpt.levels(counts, _none), jlpt.levels(counts, _none, marked={jlpt.mark_id(aku)})
    n5, n5_after = before[0], after[0]
    assert (n5_after.known, n5_after.apart, n5_after.total) == (n5.known + 1, n5.apart - 1, n5.total)
    assert after[1:] == before[1:], "no other level moved"
    grid, apart = jlpt.cells("N5", counts, _none, marked={jlpt.mark_id(aku)})
    cell, = [c for c in grid if c.state == "known"]
    assert (cell.word, cell.reading) == ("開く", "あく") and jlpt.is_apart(cell.key)
    assert aku not in apart and len(apart) == n5.apart - 1
    assert next(c for c in jlpt.cells("N4", counts, _none, marked={jlpt.mark_id(aku)})[0]
                if c.key == hiraku.key).state == "waiting"


def test_a_check_never_lowers_a_levels_share():
    # Why: the share leaves out the words Surasura can't count; a marked one joins both sides, so N5 goes up
    from app.qt.stats_board import LevelBars
    apart = [jlpt.mark_id(w) for w in jlpt.words() if w.level == "N5" and w.key is None]
    shares = [LevelBars.figures(list(jlpt.levels({}, _none, marked=frozenset(apart[:n]))[0]))[0]
              for n in (0, 1, 10, len(apart))]
    assert shares == sorted(set(shares)), "each ✓ more known, never less"


def test_a_word_that_gets_a_key_later_keeps_its_check_and_the_key_stays_as_it_was(monkeypatch):
    # Why: JLPT-PARSE may give 開く (あく) a key — the same one as ひらく's at worst: the ✓ is still a known word of N5,
    # and the key (every other word it stands for) is not known by it
    aku, hiraku = _word("開く", "あく"), _word("開く", "ひらく")
    keyed = [w._replace(key=hiraku.key, how="kana") if w == aku else w for w in jlpt.words()]
    monkeypatch.setattr(jlpt, "words", lambda: keyed)
    marked = {jlpt.mark_id(aku)}
    n5, n4 = jlpt.levels({hiraku.key: 3}, _none, marked=marked)[:2]
    assert (n5.known, n5.waiting) == (1, 0) and (n4.known, n4.waiting) == (0, 1)
    grid, _apart = jlpt.cells("N5", {hiraku.key: 3}, _none, marked=marked)
    assert [(c.word, c.reading) for c in grid if c.state == "known"] == [("開く", "あく")]
    assert not [c for c in grid if c.key == hiraku.key], "never the same word twice"
    known = jlpt.levels({}, lambda key: key == hiraku.key, marked=marked)[0]
    assert known.known == 1, "known by its key too: counted once"


def test_a_check_given_before_the_table_had_its_key_still_shows_that_word_known_in_its_level():
    # Why: 73 words were counted apart until their own example lines gave them a key (年 とし, 金 かね): a ✓ kept by
    # spelling and reading before that must not vanish with the update, nor mark the key's other words (止まる / 留まる)
    keyed = [w for w in jlpt.words() if w.how == "line"]
    assert {("年", "とし"), ("金", "かね")} <= {(w.word, w.reading) for w in keyed}
    G.apply("ja", [jlpt.mark_id(w) for w in keyed], True, G.WORDS)      # the file as the older table left it
    marked, counts = G.known("ja", G.WORDS), {w.key: 3 for w in keyed}
    for level in jlpt.levels(counts, _none, marked=marked):
        mine = {(w.word, w.reading) for w in keyed if w.level == level.name}
        grid, apart = jlpt.cells(level.name, counts, _none, marked=marked)
        assert {(c.word, c.reading) for c in grid if c.state == "known"} == mine, level.name
        assert level.known == len(mine) and not mine & {(w.word, w.reading) for w in apart}
        assert level.waiting == sum(c.state == "waiting" for c in grid)
    alone = {jlpt.mark_id(_word("留まる", "とどまる"))}
    other = _word("止まる", "とどまる")
    assert other.key == _word("留まる", "とどまる").key
    grid, _apart = jlpt.cells(other.level, counts, _none, marked=alone)
    assert [c.state for c in grid if c.key == other.key] == ["waiting"], "the key isn't known by the ✓"


def test_the_marks_are_a_file_of_their_own_and_the_other_files_stay_as_they_were():
    folder = path_utils.get_user_files_path("ja")
    os.makedirs(folder, exist_ok=True)
    known = os.path.join(folder, "KnownWord.json")
    with open(known, "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": "先生", "knownStatus": "KNOWN", "language": "ja"}]}, f, ensure_ascii=False)
    with open(known, "rb") as f:
        raw = f.read()
    G.apply("ja", ["koto-ni-suru"])
    toshi, hitotsu = (jlpt.mark_id(_word(*w)) for w in (("年", "とし"), ("一つ", "ひとつ")))
    first = G.apply("ja", [toshi], True, G.WORDS)
    second = G.apply("ja", [hitotsu], True, G.WORDS)
    assert G.known("ja", G.WORDS) == {"年|とし", "一つ|ひとつ"} and G.known("ja") == {"koto-ni-suru"}
    assert os.path.basename(G.path("ja", G.WORDS)) == "KnownJlptWords.json"
    assert second.backups and os.path.exists(second.backups[0]), "a dated copy before the file changes"
    assert [d[0] for d in G.undo("ja", first.undo_id, G.WORDS).done] == [toshi]
    assert G.known("ja", G.WORDS) == {hitotsu} and G.known("ja") == {"koto-ni-suru"}, "that press alone"
    with open(known, "rb") as f:
        assert f.read() == raw


# --- the lines: the word as it is written ------------------------------------------------------------------------ #
@pytest.fixture(scope="module")
def tokenize():
    was, analyzer.SANITIZE_JA = analyzer.SANITIZE_JA, True
    yield analyzer.JapaneseTokenizer().tokenize
    analyzer.SANITIZE_JA = was


@pytest.mark.parametrize("text,word,found", [
    ("この年になって、初めて海を見た。", "年", "年"),
    ("今年もよろしくお願いします。", "年", None),                    # a piece of 今年
    ("ドアが開いたら、すぐに入ってください。", "開く", "開い"),        # its form
    ("りんごを一つください。", "一つ", "一つ"),
    ("みんな一緒に帰ろう。", "一", None),                          # a piece of 一緒
    ("十五日に会いましょう。", "五日", None),                       # a piece of a longer number
    ("それから、駅まで走った。", "それから", "それから"),
    ("この本はきっと役に立ったと思う。", "役に立つ", "役に立っ"),
    ("雨が降りそうだ。", "それから", None),
    ("", "年", None),
])
def test_a_word_is_found_where_the_sentence_writes_it_and_never_inside_another(tokenize, text, word, found):
    got = spelled_at(text, tokenize(text), word)
    assert (text[got[0]:got[1]] if got else None) == found


def test_the_panels_lines_for_a_word_with_no_key_are_the_learners_own(monkeypatch):
    # Why: "None of your lines holds it" beside an episode that says 一つ would be a lie
    monkeypatch.setattr(analyzer, "SANITIZE_JA", True)
    data = os.path.join(path_utils.get_data_path("ja"), "HighPriority")
    os.makedirs(data, exist_ok=True)
    episode = os.path.join(data, "夜市の味 01.txt")
    with open(episode, "w", encoding="utf-8") as f:
        f.write("すみません、りんごを一つください。\r\n今年の夏は本当に暑いですね。\r\nそれから、二人で駅まで走ったんだ。\r\n")
    token_index.reconcile_language("ja", [episode]).close()

    def lines(text, reading):
        word = _word(text, reading)
        return [line.text for line in jlpt_words.lines("ja", jlpt.apart_key(word), word.word)]
    assert [t for t in lines("一つ", "ひとつ") if "一つ" in t] and len(lines("一つ", "ひとつ")) == 1
    assert len(lines("それから", "それから")) == 1
    assert lines("年", "とし") == [], "今年 is no 年"
    look = jlpt_words.look("ja", jlpt.apart_key(_word("年", "とし")), "年", True, {"journey_meanings": "en"})
    assert look.meaning and look.lines == []
