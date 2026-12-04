# SPDX-License-Identifier: GPL-3.0-or-later
"""KNOWN-AGREE (3.0.23): Junban's known test reads a card not written in kana alone in its own sentence too, as
Generate and Connect read it.

A tester's 王 card sat in 順's *known* tier right after Connect had mined it as a new word. Both read the same known
words by the same rule; they read different WORDS. Connect (and Generate) take the word as the tagger reads it in its
line — in 王さんは中国人だ the surname, lemma オウ — while Junban read the card's 王 alone, the noun 王 the learner
knows. The other way round, 容子 in 地獄の容子 is 様子 written the old way, alone the name ヨウコ: Connect knows it, Junban
filed it new. Kyou-KN (3.0.18) moved only kana cards into the sentence; a kanji card is now read there
too, where a token of the sentence IS the card's word by its forms (never the longer word that only holds it: a 王 cut
from 海賊王 is the 王 Connect credited, read alone as before).

What a wrong answer costs: a card the learner still needs filed as known (sent to the back, or deleted as Junban's
"known" by a tester), or one they know put in front of them. Real Japanese on Lapis fields, the analyzer's tokenizer
and Connect's own known test; never a live Anki.
"""
import os

from modules.junban import reposition
from modules.junban.tests.test_reposition import _known, _mined, _patched, _results, _settings

NAME = "<b>王</b>さんは中国人だ。"            # UniDic: the surname, lemma オウ (alone, 王 is the noun 王 オウ)
NAME_UNMARKED = "王さんは中国人だ。"
KING = "<b>王</b>が死んだ。"                  # the noun 王, in the sentence as alone
BOUND = "次の列車は、月の裏側<b>行き</b>でございます。"   # tests/Test Resources/ja/airing (Hoshikuzu S01E01): 行き イキ
FAR = "新しい靴で<b>遠く</b>まで歩いた。"     # tests/Test Resources/ja/phrases_sample.srt: 遠く トオク (alone 遠い)
PIRATE = "海賊王に俺はなる！"                 # 海賊王 one word: a 王 card from it is Connect's credited part
STATE = "御釈迦様は地獄の<b>容子</b>を御覧になりながら"   # tests/Test Resources/ja/books/split_2x/蜘蛛の糸_01.txt


def _library(tmp_path):
    _results(tmp_path, priority=[("無関係", "無関係", 1, 1)], library={"無関係|ムカンケイ": [1, 1, 0, 0, 1, 10, "無関係"]})


def _connect_known(word, sentence):
    """Connect's answer for the word a card was cut for: its pick's `is_known` (`verbs._known_test`) on the sentence
    token the card's front names — the analyzer's (lemma, reading) there."""
    from app import analyzer
    from app.anki_match import normalize_word
    from app.cli import verbs
    tokenizer = analyzer.JapaneseTokenizer()
    token = next(t for t in tokenizer.tokenize(normalize_word(sentence)) if t[2] == word)
    return verbs._known_test("ja", tokenizer, "asis")((token[0], token[1]))


def test_a_kanji_card_cut_for_a_name_is_not_known_through_the_noun_it_reads_alone(tmp_path):
    # the tester's case: 王 known (the noun); Connect mined a 王 card from 王さん, the surname オウ it doesn't know
    _library(tmp_path)
    _known(tmp_path, ["王"])
    is_known = reposition.known_test("ja", _settings())
    assert not _connect_known("王", NAME), "Connect reads the surname: not known, so it mines it"
    assert not is_known("王", NAME), "Junban must give Connect's answer for the same card"
    assert not is_known("王", NAME_UNMARKED), "no bold mark: the token that is the word, still the surname"
    # …the same word as the noun, and the card with no sentence, keep the answer they had
    assert _connect_known("王", KING) and is_known("王", KING)
    assert is_known("王") and is_known("王", "") and is_known("王", None)


def test_a_card_its_sentence_reads_as_a_known_word_is_known_as_connect_says(tmp_path):
    # the other way round: 容子 in 蜘蛛の糸's 地獄の容子 is 様子 'state' written the old way (lemma 様子), but read alone the
    # tagger makes it the name ヨウコ — 様子 known, Connect never mines it, and Junban no longer files it as new
    _library(tmp_path)
    _known(tmp_path, ["様子"])
    is_known = reposition.known_test("ja", _settings())
    assert _connect_known("容子", STATE)
    assert is_known("容子", STATE)
    assert not is_known("容子"), "with no sentence: read alone (the name), as before"


def test_a_verbs_noun_form_gives_connects_answer_in_its_sentence(tmp_path):
    # 行き in 裏側行き and 遠く in 遠くまで are nouns, each its own lemma; alone the tagger reads 行く and 遠い, which the
    # dictionary already keeps apart (word_of_its_own) — so known as the verb, they stay unknown both ways; known as
    # themselves, they are known in their sentences, as Connect says
    _library(tmp_path)
    for known in (["行く", "遠い"], ["行き", "遠く"]):
        _known(tmp_path, known)
        is_known = reposition.known_test("ja", _settings())
        for word, sentence in (("行き", BOUND), ("遠く", FAR)):
            assert is_known(word, sentence) == _connect_known(word, sentence) == (word in known), (known, word)


def test_a_kanji_card_inside_a_longer_word_is_read_alone_as_before(tmp_path):
    # 海賊王 / 女王 are one token each: no token there IS 王, so the card is the 王 Connect credited (its key (王, オウ)) —
    # answered as the card read alone, never as the longer word that holds it, bold mark or not (the longer word known
    # or not: a known 海賊王 makes its piece 王 known to every reader alike, analyzer.load_known_words)
    _library(tmp_path)
    queen = "女王が来た。"
    for known in (["女王"], ["海賊王"], ["王"], ["王様"]):
        _known(tmp_path, known)
        is_known = reposition.known_test("ja", _settings())
        alone = is_known("王")
        for sentence in (PIRATE, "海賊<b>王</b>に俺はなる！", queen, "<b>女王</b>が来た。"):
            assert is_known("王", sentence) == alone, (known, sentence)
    _known(tmp_path, ["女王"])
    assert not reposition.known_test("ja", _settings())("王", queen), "女王 known says nothing of 王"


def test_a_kanji_card_the_dictionary_keeps_apart_from_its_sentence_word_is_not_known_through_it(tmp_path):
    # 生き 'freshness' in 生きていく is written as the verb 生きる's stem — the dictionary keeps the two apart
    # (word_of_its_own, the rule a kana card follows: ことに is never 事 + に), so knowing 生きる says nothing of the card
    _library(tmp_path)
    _known(tmp_path, ["生きる"])
    is_known = reposition.known_test("ja", _settings())
    assert not is_known("生き", "これからも<b>生き</b>ていく。") and not is_known("生き", "これからも生きていく。")
    assert not is_known("生き"), "alone, as before"


def test_an_ignore_line_holding_the_kanji_cards_own_word_still_files_it_known(tmp_path):
    # the learner's own Ignore line for 王 is about this card's word, whatever its sentence reads (as Kyou-KN's kana)
    _library(tmp_path)
    _known(tmp_path, [])
    with open(os.path.join(str(tmp_path), "User Files", "ja", "IgnoreList.txt"), "w", encoding="utf-8") as handle:
        handle.write("王\n")
    assert reposition.known_test("ja", _settings())("王", NAME)


def test_junbans_known_tier_reads_each_kanji_card_in_its_own_sentence(tmp_path):
    # D3 (known first, for every card) through the whole placement: the 王 card from 王さん is placed by its sentence,
    # the 王 card from 王が死んだ and the one with no sentence go to the known tier
    _library(tmp_path)
    _known(tmp_path, ["王"])
    fake = _mined([("王", NAME, 1000, ""), ("王", KING, 1001, ""), ("王", "", 1002, "")])
    with _patched(fake):
        _writes, stats = reposition.dry_run(_settings())
    tiers = sorted(row.tier == "known" for row in stats["order"] if row.word == "王")
    assert tiers == [False, True, True], [(row.word, row.tier) for row in stats["order"]]


def test_a_jobs_memo_keeps_each_kanji_cards_sentence_answer_apart(tmp_path):
    # the fast re-plan's memo kept a kanji card's answer by its word alone: the 王 in 王さん (not known) and the 王 in
    # 王が死んだ (known) must never share one answer, in either order
    _library(tmp_path)
    _known(tmp_path, ["王"])
    memo = reposition._known_memo("ja", _settings())
    notes = {1: {"fields": {"Sentence": KING}}, 2: {"fields": {"Sentence": NAME}}}
    cards = [{"card_id": 1, "note": 1, "word": "王"}, {"card_id": 2, "note": 2, "word": "王"}]
    reposition._place_the_rest(cards, notes, "ja", _settings(), known_memo=memo)
    assert [card.get("tier") == "known" for card in cards] == [True, False]
    again = [{"card_id": 3, "note": 2, "word": "王"}, {"card_id": 4, "note": 1, "word": "王"}]
    reposition._place_the_rest(again, notes, "ja", _settings(), known_memo=memo)
    assert [card.get("tier") == "known" for card in again] == [False, True], "the memo answered by the word alone"


def test_chinese_cards_are_still_read_as_themselves(tmp_path):
    # Chinese has no lemma apart from its word: a sentence that segments the card's word otherwise changes nothing
    folder = os.path.join(str(tmp_path), "User Files", "zh")
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, "KnownWord.json"), "w", encoding="utf-8") as handle:
        handle.write('{"words": [{"dictForm": "国王", "knownStatus": "KNOWN"}]}')
    is_known = reposition.known_test("zh", {"target_language": "zh", "zh_script": "s"})
    assert is_known("国王") and is_known("国王", "<b>国王</b>死了。") and is_known("国王", "那位国王陛下来了。")
    assert not is_known("王", "<b>国王</b>死了。")
