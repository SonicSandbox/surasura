"""A potential that is a verb of its own (app/analyzer.py § A potential that is a verb of its own; #807).

UniDic mostly reads 近づける as 近付く's potential, "can approach" — so a line's 顔を近づける ('bring the face
near') counted 近付く, and a known 近づける card never marked the list's 近付ける known. JMdict lists 近付ける as a
transitive verb of its own and 近付く as intransitive only (app/dictionary_data.py's own_verbs(), from the reference
data build). The tokenizer reads such a potential as that verb where を is the nearest case particle before it, and
where it stands alone (a card's word, a known entry); anywhere else the tagger's reading stands. Real Japanese,
made-up sentences.
"""
import json

import pytest

from app import analyzer, dictionary_data


@pytest.fixture(scope="module")
def tokenizer():
    analyzer.SANITIZE_JA = True
    return analyzer.JapaneseTokenizer(library=False)


def _lemmas(tokenizer, text):
    """{surface: (lemma, reading)} of the words `text` is read as, after the joins (join_affixes, library-free)."""
    return {w.surface: (w.feature.lemma, w.feature.lForm)
            for w in analyzer.join_affixes(tokenizer.tagger(text), analyzer.affix_joins(), library=False)}


@pytest.mark.parametrize("text, surface, word", [
    ("顔を近づける。", "近づける", ("近付ける", "チカヅケル")),
    ("お願いだから、それを近づけないで！", "近づけ", ("近付ける", "チカヅケル")),
    ("少しは手を休めないと体がもたないよ。", "休め", ("休める", "ヤスメル")),
    ("耳をもっと近づけてごらん。", "近づけ", ("近付ける", "チカヅケル")),       # an adverb between: を still the nearest
    ("顔をそっと近づける。", "近づける", ("近付ける", "チカヅケル")),           # the tagger's potential, を two words back
])
def test_a_potential_that_takes_an_object_is_the_transitive_verb(tokenizer, text, surface, word):
    assert _lemmas(tokenizer, text)[surface] == word


@pytest.mark.parametrize("text, surface, word", [
    ("あと少しで頂上に近づける。", "近づける", ("近付く", "チカヅク")),       # に: 'can get near the top'
    ("彼女に近づけない。", "近づけ", ("近付く", "チカヅク")),
    ("今日はゆっくり休める。", "休める", ("休む", "ヤスム")),                   # no object: 'can rest'
    ("本を読んで、少し休める。", "休める", ("休む", "ヤスム")),                 # を belongs to 読む: a verb between
    ("「顔を」近づける。", "近づける", ("近付く", "チカヅク")),                 # a mark between: another clause
    ("明日は会社を休むつもりだ。", "休む", ("休む", "ヤスム")),               # the godan verb itself takes を: never 休める
])
def test_a_potential_with_no_object_keeps_the_taggers_reading(tokenizer, text, surface, word):
    assert _lemmas(tokenizer, text)[surface] == word


def test_a_potential_read_alone_is_the_transitive_verb_and_marks_its_row_known(tokenizer, tmp_path):
    # A card's word and a known entry are read alone: 近づける is 近付ける, so the list's 近付ける row (from 顔を近づける)
    # is known — and 近付く, the word it never was, isn't.
    assert _lemmas(tokenizer, "近づける") == {"近づける": ("近付ける", "チカヅケル")}
    assert _lemmas(tokenizer, "近づける。") == {"近づける": ("近付ける", "チカヅケル"), "。": ("。", "")}
    path = tmp_path / "KnownWord.json"
    path.write_text(json.dumps({"words": [{"dictForm": "近づける", "knownStatus": "KNOWN"}]}, ensure_ascii=False),
                    encoding="utf-8")
    tuples, lemmas = analyzer.load_known_words(str(path), analyzer.JapaneseTokenizer())
    assert ("近付ける", "チカヅケル") in tuples and ("近付く", "チカヅク") not in tuples
    counted = [lemma for _s, tokens in tokenizer.tokenize_sentences("顔を近づける。") for lemma, *_rest in tokens]
    assert "近付ける" in counted and "近付く" not in counted


def test_a_verb_of_its_own_spelled_in_kanji_and_an_ordinary_potential_are_untouched(tokenizer):
    # 近付ける in kanji is UniDic's own word already; 行ける is 行く's potential, and JMdict's 行ける is no transitive verb.
    assert _lemmas(tokenizer, "顔を近付ける。")["近付ける"] == ("近付ける", "チカヅケル")
    assert _lemmas(tokenizer, "車を行ける所まで運ぶ。")["行ける"][0] == "行く"
    assert _lemmas(tokenizer, "行ける")["行ける"][0] == "行く"


def test_no_table_reads_no_potential_as_a_verb_of_its_own(tokenizer, monkeypatch):
    # own_verbs={} turns the step off (the data build reads so); an unreadable table is none.
    words = analyzer.join_affixes(tokenizer.tagger("顔を近づける。"), analyzer.affix_joins(), library=False,
                                  own_verbs={})
    assert {w.surface: w.feature.lemma for w in words}["近づける"] == "近付く"
    monkeypatch.setattr(dictionary_data, "own_verbs", lambda: (_ for _ in ()).throw(ValueError("damaged")))
    assert analyzer._own_verb_table() == {}


def test_a_line_holding_no_such_verb_is_handed_back_as_it_came(tokenizer):
    # The step's gate: a line with none of the table's lemmas is the same list (one pass in C).
    words = analyzer.join_affixes(tokenizer.tagger("今日はいい天気ですね。"), analyzer.affix_joins(), library=False,
                                  own_verbs={})
    assert analyzer._own_verbs(words, analyzer.own_verb_table()) is words
