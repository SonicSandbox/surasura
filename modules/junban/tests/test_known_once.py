# SPDX-License-Identifier: GPL-3.0-or-later
"""KNOWN-AGREE Part 2 (3.0.23): Junban reads each card's known answer and each sentence once.

Part 1 read a kanji card in its own sentence, as Generate and Connect read it — right, but each known card now cost one
sentence read where it had cost only its word's. A job kept the answers (`_known_memo`, until the known-word files
change); a run with no job (2.5's preview, the command line's, every test's) read every card again at every open. Now
every run reads through the memo — and a memo that outlived a change to the learner's known words would file a word
they just marked (or unmarked) the old way, so that is tested here too, in both languages. The 順 window's §16
suggestion and the waiting-phrase count read the card's sentence and word through the placement's one reading
(`_read_once`), as its place does. Backfill asks Junban's known test with the card's sentence, as Junban places it.

Real Japanese and Chinese on Lapis fields, the analyzer's tokenizers; never a live Anki.
"""
import collections
import json
import os
import time

import pytest

from app import analyzer
from modules.junban import reposition
from modules.junban.tests.test_reposition import _mined, _patched, _results, _settings

KING = "<b>王</b>が死んだ。"                  # the noun 王 the learner knows
NAME = "<b>王</b>さんは中国人だ。"            # the surname オウ: Connect mines it, so Junban must not file it known
KING_ZH = "<b>国王</b>死了。"                 # 国王 known; read in its sentence as itself


def _setup(tmp_path, language, known):
    """A library, the learner's known words and two cards of a known word (ja: and one of the surname). -> settings,
    the fake collection, the card's word."""
    folder = os.path.join(str(tmp_path), "User Files", language)
    os.makedirs(folder, exist_ok=True)
    _write_known(tmp_path, language, known)
    if language == "ja":
        _results(tmp_path, priority=[("無関係", "無関係", 1, 1)],
                 library={"無関係|ムカンケイ": [1, 1, 0, 0, 1, 10, "無関係"]})
        return _settings(), _mined([("王", KING, 1000, ""), ("王", NAME, 1001, "")]), "王"
    _results(tmp_path, progressive=[(1, "学习", "学习", 50, 5)])
    return (_settings(junban_order="content", target_language="zh"),
            _mined([("国王", KING_ZH, 1000, ""), ("学习", "我们一起<b>学习</b>中文。", 1001, "")]), "国王")


def _write_known(tmp_path, language, words):
    with open(os.path.join(str(tmp_path), "User Files", language, "KnownWord.json"), "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": w, "knownStatus": "KNOWN"} for w in words]}, f, ensure_ascii=False)


def _known_tiers(fake, settings, word):
    with _patched(fake):
        _writes, stats = reposition.dry_run(settings)
    return [row.tier == "known" for row in stats["order"] if row.word == word]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_preview_with_no_job_answers_each_cards_known_test_once(tmp_path, monkeypatch, language):
    # the lead's bar: the window preview pays the sentence read once, not at every open (1.58 → 2.40 s at 3,000 cards)
    monkeypatch.setattr(reposition, "_KNOWN_MEMO", {})
    settings, fake, word = _setup(tmp_path, language, ["王"] if language == "ja" else ["国王"])
    asked = []
    real = reposition.is_known_word
    monkeypatch.setattr(reposition, "is_known_word", lambda *a, **k: asked.append(a[0]) or real(*a, **k))
    first = _known_tiers(fake, settings, word)
    assert asked, "the first preview never asked"
    asked.clear()
    assert _known_tiers(fake, settings, word) == first
    assert asked == [], f"the next preview asked again for {asked}"
    assert sorted(first) == ([False, True] if language == "ja" else [True]), "王 in 王さん is the surname: not known"


@pytest.mark.parametrize("store", [True, False], ids=["store", "no-store"])
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_preview_reads_the_known_words_again_the_moment_they_change(tmp_path, monkeypatch, language, store):
    # a memo that outlives a change files a word the learner just unmarked as still known (or a marked one as new).
    # The swap keeps the file's size (王 → 森, 国王 → 王国) and its clock is not moved: only the write tells them apart.
    # With no token store to be had (its known-words signature gone from the key), the files' own stats still must
    monkeypatch.setattr(reposition, "_KNOWN_MEMO", {})
    if not store:
        from app import token_index

        def no_store(*_args, **_kwargs):
            raise OSError("no token store")
        monkeypatch.setattr(token_index, "open_store", no_store)
    word, other = ("王", "森") if language == "ja" else ("国王", "王国")
    settings, fake, _word = _setup(tmp_path, language, [word])
    assert True in _known_tiers(fake, settings, word)
    _write_known(tmp_path, language, [other])
    assert True not in _known_tiers(fake, settings, word), "the preview kept the old known words"
    with open(os.path.join(str(tmp_path), "User Files", language, "IgnoreList.txt"), "w", encoding="utf-8") as f:
        f.write(word + "\n")
    assert True in _known_tiers(fake, settings, word), "the preview missed the new Ignore line"


def test_the_windows_suggestion_and_phrase_count_read_each_sentence_once(tmp_path, monkeypatch):
    # §16's suggestion (`match.suggest`, `sentence_excerpt`) and the waiting-phrase count tokenized the card's
    # sentence and word again, beside the placement's one reading of them
    monkeypatch.setattr(reposition, "_KNOWN_MEMO", {})
    settings, _fake, _word = _setup(tmp_path, "ja", [])
    fake = _mined([("冒険", "仲間と<b>冒険</b>の準備をした。", 900, ""), ("手を打つ", "先に<b>手を打つ</b>。", 901, "")])
    read = collections.Counter()
    real = analyzer.JapaneseTokenizer.tokenize

    def counted(self, text, *args, **kwargs):
        read[text] += 1
        return real(self, text, *args, **kwargs)
    monkeypatch.setattr(analyzer.JapaneseTokenizer, "tokenize", counted)
    seen = []
    real_place = reposition._place_the_rest

    def place(*args, **kwargs):
        read.clear()
        answer = real_place(*args, **kwargs)
        seen.append(dict(read))
        return answer
    monkeypatch.setattr(reposition, "_place_the_rest", place)
    with _patched(fake):
        reposition.dry_run(settings)
    assert seen, "the placement never ran"
    twice = {text: n for text, n in seen[0].items() if n > 1}
    assert not twice, f"read more than once in one placement: {twice}"


def test_backfill_looks_a_card_up_on_the_list_row_junban_places_it_on_read_in_its_sentence(tmp_path):
    # Kyou-KN's gap: Backfill's 例文 key asked Junban's known test with the card's word alone. とうとう alone is
    # 蕩々 'vast', which the learner's とうとう line names known; in this line from 蜘蛛の糸 (tests/Test Resources/ja/
    # books) it is 到頭 'at last', not known — Junban places the card on the list's 到頭 row, so 例文 must search 到頭's
    # sentences, not 蕩々's (measured on the ja test data: 5 cards change key, each to its Junban row)
    from modules.junban.tests.test_backfill import _ex, _known, _sentences
    import csv
    folder = os.path.join(str(tmp_path), "results")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "progressive_learning_list.csv"), "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["Sequence", "Word", "Orth", "Forms", "Reading", "Score", "Occurrences (Global)"])
        writer.writerow((1, "到頭", "とうとう", "", "トウトウ", 60, 9))     # written in kana, as the library has it
    _known(tmp_path, ["とうとう"])
    line = "こう急に思い返して、<b>とうとう</b>その蜘蛛を殺さずに助けてやったからでございます。"
    found = {"到頭": [(0, "とうとう朝になった。", "とうとう", 0)], "蕩々": [(0, "蕩々たる大河が流れる。", "蕩々", 0)]}

    result, calls = _sentences([_ex(0, "とうとう", "とうとう", sentence=line)], found)

    assert calls[0]["wanted"] == {("到頭", "トウトウ")}, calls[0]["wanted"]
    assert list(result["by_fill"]["sentence"]) == ["fill"]


def test_backfills_known_test_reads_each_card_once_and_keeps_each_sentences_answer_apart(tmp_path, monkeypatch):
    # Backfill asks one card's known answer up to four times (its action, 例文's keys); since the sentence is read, each
    # ask was a sentence read (3.6 → 21 s for 3,000 test-data cards). One read per card — and never one answer for 王
    # in 王が死んだ (the noun, known) and 王 in 王さん (the surname, not)
    _setup(tmp_path, "ja", ["王"])
    asked = []
    real = reposition.is_known_word
    monkeypatch.setattr(reposition, "is_known_word", lambda *a, **k: asked.append(a[0]) or real(*a, **k))
    is_known = reposition.known_test("ja", _settings())
    assert [is_known("王", KING) for _ in range(4)] == [True] * 4 and len(asked) == 1
    assert not is_known("王", NAME) and not is_known("王", NAME) and len(asked) == 2
    assert is_known("王") and is_known("王", "") and len(asked) == 3


def test_the_known_memo_never_crosses_from_one_data_folder_to_another(tmp_path, monkeypatch):
    # two data folders whose known-word files match by size and clock (a copied profile, two test roots) must never
    # share answers: 王 known in one, 森 in the other
    monkeypatch.setattr(reposition, "_KNOWN_MEMO", {})
    stamp = time.time_ns() - 10 ** 9
    roots = []
    for name, word in (("one", "王"), ("two", "森")):
        root = tmp_path / name
        _setup(root, "ja", [word])
        known = os.path.join(str(root), "User Files", "ja", "KnownWord.json")
        os.utime(known, ns=(stamp, stamp))
        roots.append(str(root))
    monkeypatch.setenv("SURASURA_TEST_ROOT", roots[0])
    (_tuples, lemmas, _ignore), _answers = reposition._known_memo("ja", _settings())
    assert "王" in lemmas
    monkeypatch.setenv("SURASURA_TEST_ROOT", roots[1])
    (_tuples, lemmas, _ignore), _answers = reposition._known_memo("ja", _settings())
    assert "森" in lemmas and "王" not in lemmas, "the second folder read the first one's known words"
