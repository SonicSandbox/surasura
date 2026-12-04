# SPDX-License-Identifier: GPL-3.0-or-later
"""KNOWN-AGREE Part 3 (3.0.23): a card's word as its sentence reads it is kept across known-words changes.

Part 1 read each card's word in its own sentence for Junban's known test; Part 2 kept each card's answer until the
known words change. Connect changes them at every card it writes, so the next placement read every known card's
sentence again (2.32 s at 3,000 cards, 1.76 before Part 1). What the sentence reads as doesn't depend on the known
words — only on the sentence, the card's word, the tokenizer and what it reads (the analyzer's switches, the library's
name tables), the data folder — so it is kept (`reposition._kept_reads`) while those stand, and only the answer is
worked out again. A read kept past a change it depends on would file a card by a reading its sentence no longer gives:
each part of the key is tested here.

Real Japanese and Chinese on Lapis fields, the analyzer's tokenizers; never a live Anki.
"""
import collections
import json
import os

import pytest

from app import analyzer
from modules.junban import reposition
from modules.junban.tests.test_reposition import _mined, _patched, _results, _settings

KING = "<b>王</b>が死んだ。"                  # the noun 王 the learner knows
NAME = "<b>王</b>さんは中国人だ。"            # the surname オウ: never known through the noun
BOTH = "王が森を見た。"                       # one sentence field, two cards (no bold mark): each its own word


def _setup(tmp_path, language="ja"):
    folder = os.path.join(str(tmp_path), "User Files", language)
    os.makedirs(folder, exist_ok=True)
    if language == "ja":
        _results(tmp_path, priority=[("無関係", "無関係", 1, 1)],
                 library={"無関係|ムカンケイ": [1, 1, 0, 0, 1, 10, "無関係"]})
        return _settings()
    _results(tmp_path, progressive=[(1, "学习", "学习", 50, 5)])
    return _settings(junban_order="content", target_language="zh")


def _write_known(tmp_path, words, language="ja"):
    with open(os.path.join(str(tmp_path), "User Files", language, "KnownWord.json"), "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": w, "knownStatus": "KNOWN"} for w in words]}, f, ensure_ascii=False)


def _tiers(fake, settings):
    with _patched(fake):
        _writes, stats = reposition.dry_run(settings)
    return sorted((row.word, row.tier == "known") for row in stats["order"])


@pytest.fixture
def fresh(monkeypatch):
    monkeypatch.setattr(reposition, "_KNOWN_MEMO", {})
    monkeypatch.setattr(reposition, "_TOKEN_MEMO", {}, raising=False)


def test_a_known_words_change_reads_no_known_cards_sentence_again(tmp_path, monkeypatch, fresh):
    # Connect writes a card, KnownWord.json moves, and the next placement re-answers every card: from the kept reads,
    # never a second tokenization of a known card's sentence (only by_sentence reads a card that isn't known)
    settings = _setup(tmp_path)
    _write_known(tmp_path, ["王"])
    fake = _mined([("王", KING, 1000, ""), ("王", NAME, 1001, "")])
    read = collections.Counter()
    real = analyzer.JapaneseTokenizer.tokenize

    def counted(self, text, *args, **kwargs):
        read[text] += 1
        return real(self, text, *args, **kwargs)
    monkeypatch.setattr(analyzer.JapaneseTokenizer, "tokenize", counted)
    before = _tiers(fake, settings)
    assert ("王", True) in before and ("王", False) in before, "王 in 王さん is the surname: not known"
    _write_known(tmp_path, ["王", "森"])                # a change that leaves 王 known
    read.clear()
    assert _tiers(fake, settings) == before
    assert read["王が死んだ。"] == 0, "the known card's sentence was read again after a known-words change"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_answers_follow_a_known_words_change_while_the_reads_are_kept(tmp_path, fresh, language):
    # the reads are kept; the answers never are: 王 known, then not, then known again by its Ignore line
    settings = _setup(tmp_path, language)
    word, other = ("王", "森") if language == "ja" else ("国王", "王国")
    fake = (_mined([("王", KING, 1000, ""), ("王", NAME, 1001, "")]) if language == "ja"
            else _mined([("国王", "<b>国王</b>死了。", 1000, ""), ("学习", "我们一起<b>学习</b>中文。", 1001, "")]))
    _write_known(tmp_path, [word], language)
    assert (word, True) in _tiers(fake, settings)
    _write_known(tmp_path, [other], language)
    assert (word, True) not in _tiers(fake, settings), "a kept read kept the old answer"
    with open(os.path.join(str(tmp_path), "User Files", language, "IgnoreList.txt"), "w", encoding="utf-8") as f:
        f.write(word + "\n")
    assert (word, True) in _tiers(fake, settings), "the new Ignore line was missed"


def test_two_cards_on_one_sentence_field_each_read_their_own_word(tmp_path, fresh):
    # the key holds the card's word: 森's card on 王's sentence is 森 — never the 王 read there first
    settings = _setup(tmp_path)
    _write_known(tmp_path, ["王"])
    fake = _mined([("王", BOTH, 1000, ""), ("森", BOTH, 1001, "")])
    assert _tiers(fake, settings) == [("森", False), ("王", True)]
    assert _tiers(fake, settings) == [("森", False), ("王", True)]


def test_cards_read_alone_each_keep_their_own_word(tmp_path, fresh):
    # with no sentence to place it, a card is read alone: 王's read (known) is never 森's
    settings = _setup(tmp_path)
    _write_known(tmp_path, ["王"])
    fake = _mined([("王", "", 1000, ""), ("森", "", 1001, "")])
    assert _tiers(fake, settings) == [("森", False), ("王", True)]
    _write_known(tmp_path, ["森"])
    assert _tiers(fake, settings) == [("森", True), ("王", False)]


def test_a_kept_read_follows_the_sentence(tmp_path, fresh):
    # the key holds the sentence: the same word in the surname's sentence is read there, not as the noun read before
    settings = _setup(tmp_path)
    _write_known(tmp_path, ["王"])
    assert _tiers(_mined([("王", KING, 1000, "")]), settings) == [("王", True)]
    assert _tiers(_mined([("王", NAME, 1000, "")]), settings) == [("王", False)]


def _tokenize():
    return analyzer.JapaneseTokenizer().tokenize


def _change_logic(monkeypatch):
    monkeypatch.setattr(analyzer, "LOGIC", dict(analyzer.LOGIC, names_katakana=not analyzer.LOGIC.get(
        "names_katakana", True)))


def _change_tables(monkeypatch):
    from app import names
    monkeypatch.setattr(names, "library_tables", lambda tables={"kana": {}}: tables)


def _change_folder(monkeypatch, tmp_path=None):
    monkeypatch.setenv("SURASURA_TEST_ROOT", str(tmp_path / "another"))


def _change_sanitize(monkeypatch):
    monkeypatch.setattr(analyzer, "SANITIZE_JA", not analyzer.SANITIZE_JA)


CHANGES = {
    "the analyzer's switches": lambda mp, tmp: _change_logic(mp),
    "the library's name tables": lambda mp, tmp: _change_tables(mp),
    "the data folder": lambda mp, tmp: _change_folder(mp, tmp),
    "the analyzer's cleaning": lambda mp, tmp: _change_sanitize(mp),
}


@pytest.mark.parametrize("change", list(CHANGES))
def test_the_kept_reads_start_again_when_what_they_depend_on_changes(tmp_path, monkeypatch, fresh, change):
    # each part of the key: unchanged, the reads are the same dict; changed, a new one (a kept token would otherwise
    # say how the old switches, tables or data read the sentence)
    from app import names
    monkeypatch.setattr(names, "library_tables", lambda tables={}: tables)
    settings = {"target_language": "ja"}
    tokenize = _tokenize()
    kept = reposition._kept_reads("ja", settings, tokenize)
    kept["probe"] = 1
    assert reposition._kept_reads("ja", settings, _tokenize()) is kept, "unchanged inputs started again"
    CHANGES[change](monkeypatch, tmp_path)
    assert "probe" not in reposition._kept_reads("ja", settings, tokenize), f"{change} changed, the reads were kept"


def test_the_kept_reads_are_each_tokenizers_own(tmp_path, monkeypatch, fresh):
    # another tokenizer (a library-free one: the token store's), another function, another Chinese script: never shared
    settings = {"target_language": "ja"}
    kept = reposition._kept_reads("ja", settings, _tokenize())
    kept["probe"] = 1
    assert "probe" not in reposition._kept_reads("ja", settings, analyzer.JapaneseTokenizer(library=False).tokenize)
    reposition._kept_reads("ja", settings, _tokenize())["probe"] = 1
    assert "probe" not in reposition._kept_reads("ja", settings, lambda text: [])
    reposition._kept_reads("ja", settings, lambda text: [])["probe"] = 1
    assert "probe" not in reposition._kept_reads("ja", settings, lambda text: [("x", "x", "x", "x")])
    zh = analyzer.ChineseTokenizer(script="asis").tokenize
    reposition._kept_reads("zh", {"target_language": "zh", "zh_script": "asis"}, zh)["probe"] = 1
    assert "probe" not in reposition._kept_reads("zh", {"target_language": "zh", "zh_script": "s"}, zh)
    assert reposition._kept_reads("ja", settings, None) is None


def test_the_kept_reads_are_bounded(tmp_path, monkeypatch, fresh):
    # past the cap they start again: a long session's edited and deleted cards never grow them without end
    monkeypatch.setattr(reposition, "_KEPT_CAP", 2)
    settings = {"target_language": "ja"}
    tokenize = _tokenize()
    kept = reposition._kept_reads("ja", settings, tokenize)
    kept.update(a=1, b=2)
    assert reposition._kept_reads("ja", settings, tokenize) is kept
    kept["c"] = 3
    assert reposition._kept_reads("ja", settings, tokenize) == {}


def test_backfills_known_test_reads_through_the_kept_reads(tmp_path, monkeypatch, fresh):
    # Backfill opens its known test afresh at every open: after a known-words change it re-answers from the reads the
    # placements kept, and its answers follow the change
    settings = _setup(tmp_path)
    _write_known(tmp_path, ["王"])
    words = analyzer.JapaneseTokenizer()
    assert reposition.known_test("ja", settings, tokenizer=words)("王", KING) is True
    asked = []
    real = reposition._token_in_sentence
    monkeypatch.setattr(reposition, "_token_in_sentence", lambda *a: asked.append(a) or real(*a))
    _write_known(tmp_path, ["森"])
    test = reposition.known_test("ja", settings, tokenizer=words)
    assert test("王", KING) is False
    assert test("王", NAME) is False
    assert [a[1] for a in asked] == [NAME], "KING's read was not kept across the change"
    # what the reads depend on changes while Backfill stays open (a Generate's new name tables, a switch): an answer it
    # hasn't given yet is read afresh, never served from the reads kept before the change
    other = "<b>王</b>は笑った。"
    reposition.known_test("ja", settings, tokenizer=words)("王", other)      # another window kept its read
    _change_logic(monkeypatch)
    asked.clear()
    assert test("王", other) is False
    assert [a[1] for a in asked] == [other], "read by the switches before the change"


def test_a_sentence_field_that_is_not_text_is_read_as_none(tmp_path, fresh):
    # a damaged note's field (a list from a bad export) is no sentence: answered as before, never a TypeError
    settings = _setup(tmp_path)
    _write_known(tmp_path, ["王"])
    test = reposition.known_test("ja", settings)
    assert test("王", ["<b>王</b>"]) is True
