"""KNOWN-COUNT: the known-words figure counts WORDS, never sentences (Sonic, 2026-12-20).

Why: an Anki "Also read" field (Sentence) syncs each studied card's sentence as a row of KnownWord.json the shape of a
word's — on purpose: a studied sentence marks every word in it known (the i+1 premise, `analyzer.load_known_words`).
But every figure counted rows (`anki_sync.count_known`), so each card counted twice (its word, its sentence) and a
sentence counted as one "word". Now the figure is each word row once (a set phrase is one) plus the words only the
known sentences make known, each once — the sentence row itself never. The sentence words are worked out by the read
that already tokenizes the known words (the indexer's / a Generate's: `read_known_words`), kept in the token store
(`Store.cached_figure`); the count (the footer's, often) parses the file and reads that record — no tokenizer.

Real sentences from tests/Test Resources/<lang>/sentence_words.txt, ja + zh; the user's files and the store in the test
root (conftest's `_isolate_user_data_root`).
"""
import json
import os
import subprocess
import sys

import pytest

from app import analyzer, anki_sync
from app import token_index as ti
from app.path_utils import get_user_files_path

# Real lines of tests/Test Resources/ja|zh/sentence_words.txt
JA_SENTENCE = "私は昨日駅で友達に会いました。"
JA_SENTENCE_2 = "彼は本を読んでいる。"
ZH_SENTENCE = "我昨天在商店买了一本书。"


def _resources_line(resources, line):
    with open(os.path.join(resources, "sentence_words.txt"), encoding="utf-8") as f:
        assert line in f.read().splitlines(), f"{line} is a real line of the test data"


def _write(language, rows):
    """KnownWord.json in the test root: `rows`, (dictForm, created) or a dict entry; every one an Anki card's."""
    words = []
    for row in rows:
        if isinstance(row, dict):
            words.append(row)
        else:
            term, created = row if isinstance(row, tuple) else (row, "2026-12-01T10:00:00")
            words.append({"dictForm": term, "knownStatus": "KNOWN", "hasCard": 1, "source": anki_sync.SOURCE,
                          "created": created})
    folder = get_user_files_path(language)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, anki_sync.KNOWN_FILE)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"words": words}, f, ensure_ascii=False)
    return path


def _recount(language, path):
    """What the indexer does after a sync: the known words read through the language's token store (kept there)."""
    analyzer.SANITIZE_JA = language == "ja"
    tokenizer = analyzer.JapaneseTokenizer() if language == "ja" else analyzer.ChineseTokenizer()
    store = ti.open_store(language)
    try:
        signature = ti.known_signature(path, getattr(tokenizer, "script", "asis"))
        return analyzer.read_known_words(store, path, signature, tokenizer)
    finally:
        store.close()


def _sentence_words(language, sentence, covered=()):
    """The words a sentence row makes known as the analyzer reads it alone, less `covered` and itself."""
    analyzer.SANITIZE_JA = language == "ja"
    tokenizer = analyzer.JapaneseTokenizer() if language == "ja" else analyzer.ChineseTokenizer()
    folder = os.path.join(get_user_files_path(language), "alone")
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, anki_sync.KNOWN_FILE)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": sentence, "knownStatus": "KNOWN"}]}, f, ensure_ascii=False)
    _tuples, lemmas = analyzer.load_known_words(path, tokenizer)
    return {anki_sync._norm(w) for w in lemmas} - {sentence} - set(covered)


# --------------------------------------------------------------------------- #
# The rule: which row is a sentence
# --------------------------------------------------------------------------- #
def test_a_sentence_row_is_set_apart_and_a_phrase_or_word_with_a_stop_is_not(ja_resources_dir):
    # A sentence (a stop, not a dictionary entry) is one; a set phrase is a word (Sonic: "a phrase is"); a word a card
    # wrote with a stop (撒く。) is a word; kana alone can be either (そうだね。 a sentence, まく a word).
    _resources_line(ja_resources_dir, JA_SENTENCE)
    words = [{"dictForm": t, "knownStatus": "KNOWN"} for t in
             (JA_SENTENCE, "気が付く", "撒く。", "まく", "そうだね。", "", "  ")]
    word_keys, sentence_keys = anki_sync.figure_keys(words, "ja")
    assert sentence_keys == {JA_SENTENCE, "そうだね。"}
    assert word_keys == {"気が付く", "撒く。", "まく"}, "an empty dictForm is no row at all"


def test_a_chinese_sentence_is_set_apart_and_a_word_is_not(zh_resources_dir):
    _resources_line(zh_resources_dir, ZH_SENTENCE)
    word_keys, sentence_keys = anki_sync.figure_keys(
        [{"dictForm": t, "knownStatus": "KNOWN"} for t in (ZH_SENTENCE, "商店", "夜市")], "zh")
    assert sentence_keys == {ZH_SENTENCE} and word_keys == {"商店", "夜市"}


# --------------------------------------------------------------------------- #
# The figure: each word once, a sentence's words once, never the sentence
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("language,sentence,word", [("ja", JA_SENTENCE, "友達"), ("zh", ZH_SENTENCE, "商店")])
def test_a_card_and_its_sentence_count_the_sentences_words_once_never_the_sentence(
        language, sentence, word, ja_resources_dir, zh_resources_dir):
    _resources_line(ja_resources_dir if language == "ja" else zh_resources_dir, sentence)
    path = _write(language, [word, sentence])
    # Before the recount (a sync just wrote it): the word row alone — the sentence row is never one, even for a moment
    assert anki_sync.count_known(language) == 1
    _recount(language, path)
    expected = _sentence_words(language, sentence, covered={word})
    assert word not in expected and sentence not in expected and len(expected) >= 3, expected
    figure = anki_sync.known_figure(language, json.load(open(path, encoding="utf-8"))["words"])
    assert figure == anki_sync.Figure(1 + len(expected), 1, len(expected), 1, True)
    assert anki_sync.count_known(language) == 1 + len(expected)


def test_two_sentences_sharing_words_count_each_word_once(ja_resources_dir):
    # 私 / 彼 / は … : the second sentence adds only the words the first didn't (one set, never two counts)
    _resources_line(ja_resources_dir, JA_SENTENCE_2)
    path = _write("ja", [JA_SENTENCE, JA_SENTENCE_2])
    _recount("ja", path)
    both = _sentence_words("ja", JA_SENTENCE) | _sentence_words("ja", JA_SENTENCE_2)
    assert anki_sync.count_known("ja") == len(both)
    assert "は" in both, "a particle a sentence makes known is a word Generate marks known too"


def test_a_known_file_with_no_sentences_counts_as_it_always_did(ja_resources_dir):
    # No "Also read" field: the real Migaku file's figure is its distinct known dictForms, exactly as before
    with open(os.path.join(ja_resources_dir, "KnownWord.json"), encoding="utf-8-sig") as f:
        words = json.load(f)["words"]
    path = _write("ja", words)
    before = len(anki_sync._known_keys(words))
    assert anki_sync.count_known("ja") == before
    assert anki_sync.figure_keys(words, "ja")[1] == set(), "the real file holds no sentence"


def test_a_stale_record_keeps_the_sentence_words_until_the_indexer_reads_again(ja_resources_dir):
    # A sync appends a word: the count is the new word rows + the last read's sentence words (no tokenizer, never a
    # drop to the rows alone); `fresh` says the indexer has work, and its read makes it exact.
    path = _write("ja", ["友達", JA_SENTENCE])
    _recount("ja", path)
    extra = anki_sync.known_figure("ja", json.load(open(path, encoding="utf-8"))["words"]).sentence_words
    path = _write("ja", ["友達", JA_SENTENCE, "勘違い"])
    figure = anki_sync.known_figure("ja", json.load(open(path, encoding="utf-8"))["words"])
    assert (figure.total, figure.fresh) == (2 + extra, False)
    store = ti.open_store("ja")
    try:
        from app.services import chores
        assert chores._figure_stale(store, path), "the indexer's stat-only check sees the figure needs it"
        assert analyzer._figure_missing(store, path)
    finally:
        store.close()
    _recount("ja", path)
    assert anki_sync.known_figure("ja", json.load(open(path, encoding="utf-8"))["words"]).fresh


def test_a_store_from_before_the_record_is_read_once_more_without_tokenizing(monkeypatch, ja_resources_dir):
    # An upgraded store holds the known cache but no figure row: the next keeping read reads the file again from the
    # per-term cache — no term tokenized — and writes the row.
    path = _write("ja", ["友達", JA_SENTENCE])
    _recount("ja", path)
    store = ti.open_store("ja")
    try:
        store.conn.execute("DELETE FROM meta WHERE key='known_figure'")
        store.conn.commit()
        assert store.cached_figure(ti.known_signature(path)) is None
    finally:
        store.close()
    asked = []
    real = analyzer.JapaneseTokenizer.tokenize_sentences
    monkeypatch.setattr(analyzer.JapaneseTokenizer, "tokenize_sentences",
                        lambda self, text, *a, **k: (asked.append(text), real(self, text, *a, **k))[1])
    _recount("ja", path)
    assert asked == [], "every term came from the store's per-term cache"
    assert anki_sync.known_figure("ja", json.load(open(path, encoding="utf-8"))["words"]).fresh


def test_another_file_is_counted_without_this_languages_record(tmp_path, ja_resources_dir):
    # Replace's preview counts a file elsewhere: the language's record is never added to it
    path = _write("ja", ["友達", JA_SENTENCE])
    _recount("ja", path)
    other = tmp_path / "KnownWord.json"
    other.write_text(json.dumps({"words": [{"dictForm": "友達", "knownStatus": "KNOWN"},
                                           {"dictForm": JA_SENTENCE, "knownStatus": "KNOWN"}]},
                                ensure_ascii=False), encoding="utf-8")
    assert anki_sync.count_known("ja", str(other)) == 1


def test_the_count_loads_no_tokenizer(tmp_path):
    # The dashboard and the window's workers count often (I6): fugashi / jieba are never imported by it
    root = tmp_path / "root"
    env = dict(os.environ, SURASURA_TEST_ROOT=str(root))
    code = ("import sys, json, os\n"
            "from app import anki_sync\n"
            "from app.path_utils import get_user_files_path\n"
            "f = get_user_files_path('ja'); os.makedirs(f, exist_ok=True)\n"
            "json.dump({'words': [{'dictForm': '友達', 'knownStatus': 'KNOWN'},"
            " {'dictForm': %r, 'knownStatus': 'KNOWN'}]}, open(os.path.join(f, 'KnownWord.json'), 'w',"
            " encoding='utf-8'), ensure_ascii=False)\n"
            "print(anki_sync.count_known('ja'), 'fugashi' in sys.modules, 'jieba' in sys.modules)\n") % JA_SENTENCE
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, encoding="utf-8", env=env,
                         cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))), timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.split()[-3:] == ["1", "False", "False"], out.stdout


# --------------------------------------------------------------------------- #
# Every figure reads it: Settings' split, Stats' months
# --------------------------------------------------------------------------- #
def test_settings_split_counts_the_sentence_words_on_ankis_side(ja_resources_dir):
    from app.qt.settings_ch_words import read_known_split
    path = _write("ja", ["友達", JA_SENTENCE, {"dictForm": "勘違い", "knownStatus": "KNOWN", "source": "Surasura"}])
    _recount("ja", path)
    total, head_start = read_known_split("ja")
    assert total == anki_sync.count_known("ja") and total > 3
    assert head_start == 1, "only the word marked by hand is the head start; the sentence's words are Anki's"


def test_stats_months_count_a_sentences_words_at_its_date_and_never_the_sentence(ja_resources_dir):
    from app.services import stats
    path = _write("ja", [("友達", "2026-10-03T09:00:00"), (JA_SENTENCE, "2026-11-20T09:00:00")])
    _recount("ja", path)
    entries = json.load(open(path, encoding="utf-8"))["words"]
    record = stats._figure_record(get_user_files_path("ja"), "ja")
    out = stats.known_over_time(entries, "ja", record)
    extra = anki_sync.count_known("ja") - 1
    assert out["total"] == anki_sync.count_known("ja")
    assert out["months"] == [["2026-10", 1], ["2026-11", 1 + extra]]
    # Without the record (a store not read yet): the word row alone, the sentence never one
    assert stats.known_over_time(entries, "ja", None)["total"] == 1


def test_a_file_whose_sentence_rows_are_gone_never_adds_an_older_records_sentence_words(ja_resources_dir):
    # Why: the record answers while stale (the indexer reads again later) — but a file with no sentence rows left has
    # no sentence words to add: its figure is its word rows, never the old record's extra.
    _resources_line(ja_resources_dir, JA_SENTENCE)
    path = _write("ja", ["友達", JA_SENTENCE])
    _recount("ja", path)
    assert anki_sync.count_known("ja") > 1
    _write("ja", ["友達", "駅"])
    assert anki_sync.count_known("ja") == 2


@pytest.mark.parametrize("language, word, sentence, more", [("ja", "友達", JA_SENTENCE, "勘違い"),
                                                            ("zh", "夜市", ZH_SENTENCE, "小吃")])
def test_an_unchanged_file_is_counted_without_parsing_it_and_any_change_is_counted_at_once(
        monkeypatch, language, word, sentence, more):
    # Every Generate's end asks for the count again: parsing the file is one call that keeps Python's lock (~40 ms at
    # 9,000 words), and the window stood still with it. The kept answer goes by the bytes, never by the file's time.
    path = _write(language, [word, sentence])
    parsed = []
    real = anki_sync.decode_text                               # (nothing is parsed that wasn't decoded)
    monkeypatch.setattr(anki_sync, "decode_text", lambda *a, **k: (parsed.append(1), real(*a, **k))[1])
    first = anki_sync.count_known(language)
    assert [anki_sync.count_known(language) for _ in range(3)] == [first] * 3 and len(parsed) == 1
    _recount(language, path)                                   # the sentence's own words are known now: another record
    del parsed[:]
    taught = anki_sync.count_known(language)
    words = json.load(open(path, encoding="utf-8"))["words"]
    assert taught == anki_sync.known_figure(language, words).total > first and len(parsed) == 1
    with open(path, "rb") as f:
        before, times = f.read(), os.stat(path)
    _write(language, [word, sentence, more])
    os.utime(path, ns=(times.st_atime_ns, times.st_mtime_ns))  # (a clock that didn't move hides no write)
    assert anki_sync.count_known(language) == taught + 1
    with open(path, "wb") as f:                                # an Undo puts the old bytes back
        f.write(before)
    assert anki_sync.count_known(language) == taught
    with open(path, "wb") as f:
        f.write(before[:-2])                                   # damaged: 0, as ever, and never the kept answer
    assert anki_sync.count_known(language) == 0
    os.remove(path)
    assert anki_sync.count_known(language) == 0
