"""Kanji 一杯 as one word (app/analyzer.py § Kanji 一杯).

The tagger reads kana いっぱい as one word, 一杯 イッパイ ('full; a lot; a cupful'), but kanji 一杯 before a verb as the
number 一 + the counter 杯 — so 仕事の後に一杯飲む counted 杯, and a known いっぱい card never marked that row known.
The tokenizer reads 一 + 杯 as 一杯 イッパイ, except after a number (十一杯: eleven cups) and before 目 (一杯目: the first
cup), and a compound the dictionary lists keeps its word (精一杯, お腹一杯, 一杯機嫌). Real Japanese, made-up
sentences.
"""
import pytest

from app import analyzer


@pytest.fixture(scope="module")
def tokenizer():
    analyzer.SANITIZE_JA = True
    return analyzer.JapaneseTokenizer(library=False)


def _words(tokenizer, text, **kw):
    """[(surface, lemma, reading)] of the words `text` is read as, after the joins (join_affixes, library-free)."""
    return [(w.surface, w.feature.lemma, w.feature.lForm)
            for w in analyzer.join_affixes(tokenizer.tagger(text), analyzer.affix_joins(), library=False, **kw)]


@pytest.mark.parametrize("text", [
    "仕事の後に一杯飲むのが楽しみだ。",         # the tagger's number + counter before a verb
    "一杯",                                   # read alone: a card's word, a known entry
    "一杯。",
])
def test_kanji_ippai_is_one_word_as_kana_ippai_is(tokenizer, text):
    assert ("一杯", "一杯", "イッパイ") in _words(tokenizer, text)
    assert all(lemma != "杯" for _s, lemma, _r in _words(tokenizer, text))
    # The same word kana いっぱい is: a known いっぱい card marks this row known.
    assert _words(tokenizer, "いっぱい") == [("いっぱい", "一杯", "イッパイ")]


@pytest.mark.parametrize("text, kept", [
    ("ビールを十一杯も飲んだ。", [("十", "十", "ジュウ"), ("一", "一", "イチ"), ("杯", "杯", "ハイ")]),    # eleven cups
    ("一杯目はビールにしよう。", [("一", "一", "イチ"), ("杯", "杯", "ハイ"), ("目", "目", "メ")]),        # the first cup
    ("二杯目もどうぞ。", [("二", "二", "ニ"), ("杯", "杯", "ハイ"), ("目", "目", "メ")]),                  # no 一 at all
    ("ビールは二杯、ワインは一", [("一", "一", "イチ")]),          # 一 the line's last word, with no 杯 after it
])
def test_a_count_of_cups_stays_a_number_and_its_counter(tokenizer, text, kept):
    words = _words(tokenizer, text)
    at = words.index(kept[0])
    assert words[at:at + len(kept)] == kept


@pytest.mark.parametrize("text, word", [
    ("精一杯がんばります。", ("精一杯", "精一杯", "セイイッパイ")),
    ("もうお腹一杯で動けない。", ("お腹一杯", "お腹いっぱい", "オナカイッパイ")),
    ("一杯機嫌で帰ってきた。", ("一杯機嫌", "一杯機嫌", "イッパイキゲン")),
    ("目一杯楽しもう。", ("目一杯", "目一杯", "メイッパイ")),
])
def test_a_compound_holding_ippai_keeps_its_own_word(tokenizer, text, word):
    assert word in _words(tokenizer, text)


def test_counted_as_ippai_in_a_sentence_and_off_in_the_data_build(tokenizer):
    # The list counts 一杯, never 杯 (一 is a number: never counted) ...
    counted = [lemma for _s, tokens in tokenizer.tokenize_sentences("仕事の後に一杯飲むのが楽しみだ。")
               for lemma, *_rest in tokens]
    assert "一杯" in counted and "杯" not in counted
    # ... while the reference data build reads 一 + 杯 apart (ippai=False), so its tables stay the tagger's.
    assert [s for s, _l, _r in _words(tokenizer, "一杯", ippai=False)] == ["一", "杯"]


def test_a_line_without_the_counter_is_the_same_list():
    # Nothing to join: the step hands back the list it was given (no copy), as every other step does.
    words = analyzer.JapaneseTokenizer(library=False).tagger("今日はいい天気だ。")
    assert analyzer._ippai(words) is words
