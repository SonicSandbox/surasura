"""Everyday words the tagger cuts in pieces (だから, ところで …), each one word where nothing else can be meant
(analyzer.py § Everyday words cut in pieces; ENGINE_REVISION 78)."""
import json

import pytest

from app import analyzer, phrases


@pytest.fixture(scope="module")
def words():
    tagger, joins = analyzer.Tagger(), analyzer.affix_joins()
    return lambda text: [analyzer.word_lemma(w) for w in analyzer.join_affixes(tagger(text), joins, library=False)]


@pytest.fixture
def known(tmp_path):
    def read(*terms):
        path = tmp_path / "KnownWord.json"
        path.write_text(json.dumps({"words": [{"dictForm": t, "knownStatus": "KNOWN"} for t in terms]},
                                   ensure_ascii=False), encoding="utf-8")
        return analyzer.load_known_words(str(path), analyzer.JapaneseTokenizer())[1]
    return read


def _phrases(text):
    """The set phrases found in `text`."""
    found = phrases.load()
    return [found.entry(i).display for sentence, tokens in analyzer.JapaneseTokenizer().tokenize_sentences(text)
            for _a, _b, i in found.find(tokens, sentence)]


# --- Counts of things, 一日 ------------------------------------------------------------------------------------------ #

@pytest.mark.parametrize("text, word", [
    ("一つください。", "一つ"), ("ひとつください。", "一つ"), ("１つだけある。", "一つ"), ("1つだけある。", "一つ"), ("リンゴを三つ買った。", "三つ"),
    ("もう一つある。", "一つ"), ("９つの指輪。", "九つ"), ("いくつですか？", "幾つ"), ("いくつかある。", "幾つ"), ("幾つある？", "幾つ"),
])
def test_a_count_of_things_is_one_word(words, text, word):
    found = words(text)
    assert word in found and "つ" not in found


@pytest.mark.parametrize("text, word", [("真っ二つに割れた。", "二つ"), ("三十一つ", "一つ"), ("1/6つ", "六つ"), ("1.5つ", "五つ"), ("五つ子が生まれた。", "五つ"),
                                        ("何一つない。", "一つ"), ("一つ一つ見る。", "一つ")])
def test_the_end_of_another_word_or_number_is_no_count(words, text, word):
    assert word not in words(text)


@pytest.mark.parametrize("text, reading", [("一日で終わる。", "イチニチ"), ("五月一日に会う。", "ツイタチ"),
                                           ("五月の一日に会う。", "ツイタチ")])
def test_one_day_is_no_first_of_the_month(text, reading):
    tokens = analyzer.JapaneseTokenizer().tokenize(text)
    assert [t[1] for t in tokens if t[0] == "一日"] == [reading]


# --- Everyday words -------------------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("text, word", [
    ("久しぶりだね。", "久しぶり"), ("お久しぶりです。", "久しぶり"), ("ひさしぶりに会った。", "久しぶり"), ("久し振りだな。", "久しぶり"),
    ("とんでもない話だ。", "とんでもない"), ("とんでもなく高い。", "とんでもない"), ("相変わらず元気だ。", "相変わらず"),
    ("少なくとも三日はかかる。", "少なくとも"), ("すくなくとも私は行く。", "少なくとも"), ("こちらこそよろしく。", "こちらこそ"),
    ("かしこまりました。", "かしこまりました"), ("いってらっしゃい。", "いってらっしゃい"), ("行ってらっしゃい、気をつけて。", "いってらっしゃい"),
    ("いただきます。", "いただきます"), ("はい、いただきます！", "いただきます"), ("では、頂きます。", "いただきます"),
])
def test_an_everyday_word_is_one_word(words, text, word):
    assert word in words(text)


@pytest.mark.parametrize("text, word", [
    ("海に行ってらっしゃい。", "いってらっしゃい"), ("何と言ってらっしゃいますか。", "いってらっしゃい"), ("水が少なくともる明かり。", "少なくとも"),
    ("こちらこそが本物だ。", "こちらこそ"), ("説明させていただきます。", "いただきます"), ("お茶をいただきます。", "いただきます"),
    ("相手が変わらず困る。", "相変わらず"), ("人が少なくて静かだ。", "少なくとも"),
])
def test_an_everyday_word_is_not_read_into_grammar(words, text, word):
    assert word not in words(text)


# --- Question and pointing words with a particle --------------------------------------------------------------------- #

@pytest.mark.parametrize("text, word", [
    ("いつかまた会おう。", "いつか"), ("いつか行きたい。", "いつか"), ("いつでも来てね。", "いつでも"), ("誰か助けて。", "誰か"), ("誰かが来た。", "誰か"),
    ("だれかいますか。", "誰か"), ("何でも食べる。", "何でも"), ("なんでも聞いてくれ。", "何でも"), ("それほど高くない。", "それほど"),
    ("それ程強くない。", "それほど"), ("他の誰かなのね。", "誰か"), ("これから出かける。", "これから"), ("今にも泣きそうだ。", "今にも"), ("少しも怖くない。", "少しも"),
    ("何だか眠い。", "何だか"), ("なんだか変だ。", "何だか"), ("何も食べなかった。", "何も"), ("なにも言わないで。", "何も"),
])
def test_a_question_word_with_its_particle_is_one_word(words, text, word):
    assert word in words(text)


@pytest.mark.parametrize("text, word", [
    ("誰か知ってる？", "誰か"), ("君が誰か分からない。", "誰か"), ("犯人は誰か。", "誰か"), ("いつか教えて。", "いつか"), ("誕生日はいつか。", "いつか"),
    ("何だか分からない。", "何だか"), ("何が何だか。", "何だか"), ("何でもない。", "何でも"), ("何でもいいよ。", "何でも"), ("いくら何でもひどい。", "何でも"),
    ("何が何でも勝つ。", "何でも"), ("何もない。", "何も"), ("何もかも失った。", "何も"), ("これから先が長い。", "これから"),
    ("これから逃げる。", "これから"), ("ほんの少しも残らない。", "少しも"), ("少しもらった。", "少しも"), ("前だれかけの人。", "誰か"),
    ("完成はいつかな？", "いつか"), ("誰かな？", "誰か"), ("君は誰かね？", "誰か"), ("何でもねえよ。", "何でも"), ("いつかそのうち分かる。", "いつか"),
    ("何もかんも正しい奴はいない。", "何も"), ("それほどでもない。", "それほど"),
])
def test_where_the_question_itself_is_meant_it_stays_in_pieces(words, text, word):
    assert word not in words(text)


@pytest.mark.parametrize("text", ["誰 かいる。", "久し ぶりだね。", "少なく とも三日はかかる。", "これ から行く。", "何 でも食べる。", "だ から言った。",
                                  "一 つください。"])
def test_no_word_is_made_over_a_space(text):
    # why: the word would be written without the space, and its line no longer found in the file
    made = analyzer.join_affixes(analyzer.Tagger()(text), analyzer.affix_joins(), library=False)
    assert all(word.surface in text for word in made)


# --- 留まる ---------------------------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("text, reading", [
    ("この町に留まることにした。", "トドマル"), ("家に留まった。", "トドマル"), ("ここに留まれ。", "トドマル"), ("現職に留まりたい。", "トドマル"),
    ("目に留まる。", "トマル"), ("手帳に目が留まった。", "トマル"), ("鳥が枝に留まっている。", "トマル"),
])
def test_to_stay_is_no_to_stop(text, reading):
    tokens = [t for t in analyzer.JapaneseTokenizer().tokenize(text) if t[2].startswith("留ま")]
    assert [t[1] for t in tokens] == [reading]


def test_to_stay_has_one_row_in_kanji_and_in_kana():
    read = analyzer.JapaneseTokenizer().tokenize
    assert read("町に留まる。")[2][:2] == read("町にとどまる。")[2][:2] == ("留まる", "トドマル")


# --- Clause openers ------------------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("text, word", [
    ("だから言ったでしょう。", "だから"), ("そうか、だから来たんだ。", "だから"), ("「だから、違うって」", "だから"), ("だから？", "だから"),
    ("ですから、もう一度説明します。", "ですから"), ("だが、誰も来なかった。", "だが"), ("だけど今日は忙しい。", "だけど"),
    ("だって眠いんだもん。", "だって"), ("だって…。", "だって"), ("だってさ、僕も行きたいよ。", "だって"),
    ("それから家に帰った。", "それから"), ("それからはずっと一人だ。", "それから"), ("ところで、明日は暇？", "ところで"),
    ("ところが、雨が降ってきた。", "ところが"), ("では始めよう。", "では"), ("それでは、始めましょう。", "それでは"),
    ("それでは皆様、こちらへ。", "それでは"), ("それなのに誰も来ない。", "それなのに"), ("しかしながら、時間がない。", "しかしながら"),
    ("したがって、結論は同じだ。", "したがって"), ("従って、結論は同じだ。", "したがって"), ("よって、無罪とする。", "よって"),
    ("または電話でもいい。", "または"), ("電話またはメールで知らせて。", "または"), ("電話又はメールで知らせて。", "または"),
])
def test_a_conjunction_made_of_grammar_is_one_word_where_it_opens_a_clause(words, text, word):
    assert word in words(text)


@pytest.mark.parametrize("text, word", [
    ("猫だから寝ている。", "だから"), ("「猫」だから寝ている。", "だから"), ('"猫"だから寝ている。', "だから"), ("学生…だから。", "だから"),
    ("だからこそ行く。", "だから"), ("だからって泣くな。", "だから"), ("だからと言って泣くな。", "だから"), ("お願いですから。", "ですから"),
    ("俺は学生だが、暇だ。", "だが"), ("猫だけど賢い。", "だけど"), ("子供だって知ってる。", "だって"), ("何だって？", "だって"),
    ("だって？", "だって"), ("だってよ。", "だって"), ("だってさ。", "だって"), ("だって思ってるんだ。", "だって"), ("確率は85%だって言われた。", "だって"),
    ("今では誰もいない。", "では"), ("ではない。", "では"), ("ではまた。", "では"), ("37%では足りない。", "では"),
    ("それでは意味がない。", "それでは"), ("それでは、無理だ。", "それでは"), ("それでは、効率が良くない。", "それでは"), ("それではまた。", "それでは"),
    ("話はそれからだ。", "それから"), ("それから離れろ。", "それから"), ("それからは逃げられない。", "それから"), ("それからの日々。", "それから"),
    ("静かなところで話そう。", "ところで"), ("読んだところで同じだ。", "ところで"), ("ところがどっこい。", "ところが"), ("ところがある。", "ところが"),
    ("法によって守る。", "よって"), ("よって守られた。", "よって"), ("私に従ってください。", "したがって"), ("従ってます。", "したがって"),
    ("またはるかに遠い。", "または"),
])
def test_where_its_pieces_can_be_meant_they_stay(words, text, word):
    assert word not in words(text)


@pytest.mark.parametrize("text, phrase", [("ではまた明日。", "ではまた"), ("それではまた明日。", "ではまた"), ("それについて話そう。", "について"),
                                          ("それによって変わる。", "による")])
def test_the_set_phrases_beside_them_are_found(text, phrase):
    assert phrase in _phrases(text)


@pytest.mark.parametrize("text", ["それに乗る。", "それに触らないで。", "それに気づいた。", "それについて話そう。", "それに比べて楽だ。"])
def test_that_before_a_verb_that_takes_ni_is_no_besides(words, text):
    found = words(text)
    assert "それに" not in found and found[:2] == ["其れ", "に"]


@pytest.mark.parametrize("text", ["それに、雨も降っている。", "それに彼は若い。", "それに言いたいことがある。", "それに疲れたわ。"])
def test_besides_stays_besides(words, text):
    assert words(text)[0] == "それに"


@pytest.mark.parametrize("card, pieces", [("だから", {"だ", "から"}), ("それから", {"其れ", "から"}), ("ところで", {"所", "で"})])
def test_a_card_made_before_knows_the_word_and_what_it_knew_then(known, card, pieces):
    assert {card} | pieces <= known(card)


def test_knowing_the_pieces_is_not_knowing_the_word(known):
    lemmas = known("だ", "から", "それ", "ところ")
    assert "から" in lemmas and not {"だから", "それから", "ところで"} & lemmas


# --- The example sentences' count of other words -------------------------------------------------------------------- #

@pytest.mark.parametrize("text, others", [("だから猫が好きだ。", 1), ("では猫が寝る。", 1), ("猫が一つ選ぶ。", 1), ("それから猫が寝る。", 2)])
def test_a_line_is_no_longer_for_a_word_made_of_grammar_or_a_number(text, others):
    # why: "fewer than two other words" picks a word's example; だ + から and 一 + つ counted as none, それ + から as one
    from app import sentence_table
    tokens = [t for _s, found in analyzer.JapaneseTokenizer().tokenize_sentences(text) for t in found]
    line = sentence_table.LineWords(tokens, text, "ja")
    assert line.of_word(("猫", "ネコ"))[0] == others
    assert not {"だから", "一つ"} & sentence_table.grammar_words("ja")
