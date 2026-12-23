"""WORD-LOOK: the last Generate's word file (`results/library_frequency.json`, 3 MB at 2,000 files) is read and parsed
once a Generate, one kept copy for every reader of its counts (`word_list.library_map`).

Why: resting the pointer on a word that isn't on the learning list looks for its sentences in the whole library, and
each such word read and parsed the file again — a parse holds Python's lock, so the window stood still 50 to 62 ms at a
time. The guards count reads of the file, never a time. What the counts say is theirs to keep too: a new Generate's
file is never answered from the old copy, another language's never passed off as this one's, a failed read never kept.
"""
import builtins
import json
import os

import pytest

from app import analyzer, jlpt, sentence_corpus as sc, word_list
from app.cli import verbs
from app.services import jlpt_words

# Ten nouns, one a line, and no word list made (no Generate's rows): each is looked for in the library's own files.
WORDS = ["図書館", "花瓶", "灯台", "財布", "地図", "手紙", "時計", "帽子", "眼鏡", "切符"]
DAISHU, SHOKUDOU, DAISHU_SHOKUDOU = ("大衆", "タイシュウ"), ("食堂", "ショクドウ"), ("大衆食堂", "タイシュウショクドウ")


@pytest.fixture(autouse=True)
def _a_japanese_run():
    analyzer.SANITIZE_JA = True             # as analyzer.main sets it (conftest restores the global)


@pytest.fixture
def reads(monkeypatch):
    """The word file's path at each time it is opened to be read."""
    seen, real = [], builtins.open

    def counting(file, mode="r", *args, **kwargs):
        if str(file).endswith("library_frequency.json") and "r" in mode:
            seen.append(str(file))
        return real(file, mode, *args, **kwargs)
    monkeypatch.setattr(builtins, "open", counting)
    return seen


def _generate(words, floor=5, language="ja", at=1, **settings):
    """The word file as a Generate writes it — {(lemma, reading): (uses, first file)} — its time `at` seconds."""
    path = word_list.library_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = {"settings": {"min_count": floor, "language": language, **settings},
            "words": {f"{w}|{r}": [n, 0, 0, n, place, n * 2, w] for (w, r), (n, place) in words.items()}}
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.utime(path, ns=(at * 10 ** 9, at * 10 ** 9))
    return path


def test_ten_unlisted_words_rested_on_read_the_word_file_once(reads):
    # Why: the fault itself. Stats has read the file's first places as it opened, so the rests read nothing more.
    root = os.environ["SURASURA_TEST_ROOT"]
    now = os.path.join(root, "data", "ja", "HighPriority")
    os.makedirs(now, exist_ok=True)
    with open(os.path.join(now, "第01話.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(f"昨日の夜、{word}をそこで見つけました。" for word in WORDS) + "\n")
    sc.build("ja", os.path.join(root, "corpus-ja.zip"), progress=lambda message: None)
    tokenizer = analyzer.JapaneseTokenizer()
    keys = [tuple(tokenizer.tokenize(word)[0][:2]) for word in WORDS]
    _generate({key: (3, 4) for key in keys})
    reads.clear()
    assert jlpt.first_files("ja") == {key: 4 for key in keys}
    for word, key in zip(WORDS, keys):
        assert [line.text for line in jlpt_words.lines("ja", key, word)] == [f"昨日の夜、{word}をそこで見つけました。"]
    assert len(reads) == 1, "one Generate, one read"


def test_every_reader_of_the_counts_shares_the_one_copy(reads):
    # Why: Connect's pick, the practice chat, 順 and the sentence search each parsed the file for themselves
    path = _generate({DAISHU: (30, 1), DAISHU_SHOKUDOU: (1, 2)})
    verbs._COUNTED.clear()
    counts, floor = analyzer.library_counts(path, "ja")
    assert counts == {DAISHU: 30, DAISHU_SHOKUDOU: 1} and floor == 5
    assert sc.library_counts("ja")[0] is counts and verbs._counted("ja")[0] is counts
    reposition = pytest.importorskip("modules.junban.reposition")
    assert reposition._library_counts("ja")[0] is counts
    assert len(reads) == 1


def test_a_new_generates_word_file_is_never_answered_from_the_old_copy(reads):
    path = _generate({DAISHU: (30, 1)}, at=1)
    assert sc.library_counts("ja") == ({DAISHU: 30}, 5) and jlpt.first_files("ja") == {DAISHU: 1}
    _generate({DAISHU: (31, 2)}, at=2)                      # the same size: its time alone says it is another
    assert sc.library_counts("ja") == ({DAISHU: 31}, 5) and jlpt.first_files("ja") == {DAISHU: 2}
    _generate({DAISHU: (31, 2), SHOKUDOU: (9, 3)}, floor=6, at=2)       # the same time: its size does
    assert sc.library_counts("ja") == ({DAISHU: 31, SHOKUDOU: 9}, 6)
    assert len(reads) == 3
    os.remove(path)                                         # cleared results: as before the first Generate
    assert sc.library_counts("ja") is None and jlpt.first_files("ja") == {}


def test_another_languages_word_file_gives_nothing_and_is_not_read_at_each_word(reads):
    # Why: results/ holds one language at a time. A learner of two languages, Chinese generated last, rests on the
    # Japanese page's words: none is Chinese's to count, and the Chinese file is no reason to stutter either
    path = _generate({("灯塔", ""): (12, 1)}, language="zh")
    for _ in range(10):
        assert sc.library_counts("ja") is None and jlpt.first_files("ja") == {}
    assert analyzer.library_counts(path, "zh") == ({("灯塔", ""): 12}, 5) == analyzer.library_counts(path)
    assert len(reads) == 1


def test_a_read_that_failed_is_asked_again(monkeypatch):
    # Why: a virus scanner holding the file for a moment must not leave rare compounds unread until the next Generate
    path = _generate({DAISHU: (30, 1)})
    real = builtins.open

    def held(file, *args, **kwargs):
        if str(file) == path:
            raise PermissionError(13, "in use")
        return real(file, *args, **kwargs)
    with monkeypatch.context() as patch:
        patch.setattr(builtins, "open", held)
        assert analyzer.library_counts(path, "ja") == (None, None) and verbs._counted("ja") == (None, 0)
    assert analyzer.library_counts(path, "ja") == ({DAISHU: 30}, 5) == verbs._counted("ja")


@pytest.mark.parametrize("text", ["", "{", "[]", '{"words": []}', '{"settings": {"min_count": true}, "words": {}}'])
def test_a_damaged_word_file_counts_nothing(text):
    path = _generate({DAISHU: (30, 1)})
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    assert analyzer.library_counts(path, "ja") == (None, None) and jlpt.first_files("ja") == {}


def test_a_word_file_with_no_cut_off_still_says_where_words_come_first():
    # (as before the two reads were one: the counts need the cut-off, a word's first file doesn't)
    path = _generate({DAISHU: (30, 1)}, floor=None)
    assert analyzer.library_counts(path, "ja") == (None, None) and jlpt.first_files("ja") == {DAISHU: 1}
