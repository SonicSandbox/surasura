"""The set phrases' matcher (app/phrases.py) — how a sentence's words are read for the dictionary's set phrases.

The tokenizer never joins a phrase, so the list finds 気がつく, あっという間に or 腑に落ちる in the words it already has,
by their lemmas: any form counts (気がついた is 気 + が + 付く + た). At each place the longest phrase wins and the search
goes on after it; a run whose words stand on both sides of a comma the tokenizer dropped (気が、ついた) is no phrase, and
the next shorter one at that place is tried. Pure: a hand-built set of real phrases (in app/phrase_data.py's own
shape) and the app's real tokenizer, so the matcher is tested whatever the shipped data holds.
"""

import json

import pytest

from app import analyzer, phrases

# [lemmas, readings, roles, spelling, reading] — as app/phrase_data.py stores a phrase.
ROWS = [
    ["気|が|付く", "キ|ガ|ツク", "cgc", "気がつく", "キガツク"],
    ["あっ|と|言う|間", "アッ|ト|イウ|マ", "cgcb", "あっという間", "アットイウマ"],
    ["あっ|と|言う|間|に", "アッ|ト|イウ|マ|ニ", "cgcbg", "あっという間に", "アットイウマニ"],
    ["腑|に|落ちる", "フ|ニ|オチル", "bgc", "腑に落ちる", "フニオチル"],
    ["手っ取り|早い", "テットリ|ハヤイ", "bc", "手っ取り早い", "テットリバヤイ"],
    ["本題|に|入る", "ホンダイ|ニ|ハイル", "cgc", "本題に入る", "ホンダイニハイル"],
    ["若し|か|為る|た", "モシ|カ|スル|タ", "cglg", "もしかしたら", "モシカシタラ"],
    ["気|を|付ける", "キ|ヲ|ツケル", "cgc", "気をつける", "キヲツケル"],
]


@pytest.fixture(scope="module")
def tokenizer():
    analyzer.SANITIZE_JA = True
    return analyzer.JapaneseTokenizer(library=False)


@pytest.fixture(scope="module")
def found_in():
    return phrases.PhraseSet(ROWS)


def _found(found_in, tokenizer, text):
    """(sentence, [(phrase row Word, the tokens' surfaces)]) for each sentence of `text`."""
    out = []
    for sentence, tokens in tokenizer.tokenize_sentences(text):
        out += [(found_in.entry(i).word, "".join(t[2] for t in tokens[a:b]))
                for a, b, i in found_in.find(tokens, sentence)]
    return out


def test_a_phrase_is_found_by_its_lemmas_in_any_form(found_in, tokenizer):
    """気がついた and 気が付いて are both 気が付く (the list keys a phrase by its lemmas joined), written as the text
    writes it."""
    assert _found(found_in, tokenizer, "やっと気がついた。") == [("気が付く", "気がつい")]
    assert _found(found_in, tokenizer, "彼女はすぐに気が付いて振り返った。") == [("気が付く", "気が付い")]


def test_the_longest_phrase_wins_and_the_search_goes_on_after_it(found_in, tokenizer):
    """あっという間に holds あっという間: the longer phrase is the one met there, and a use of it is a use of the shorter
    one inside it too, listed right after it (ENGINE 55); then the rest of the sentence is read on."""
    assert _found(found_in, tokenizer, "夏休みはあっという間に終わり、本題に入った。") == [
        ("あっと言う間に", "あっという間に"), ("あっと言う間", "あっという間"), ("本題に入る", "本題に入っ")]


def test_a_run_across_a_dropped_comma_is_no_phrase(found_in, tokenizer):
    """The token store drops the comma of 気が、ついた — its words' lemmas still stand side by side, but they are not one
    run of the sentence, so they are no phrase there."""
    sentence, tokens = next(iter(tokenizer.tokenize_sentences("気が、ついたら朝だった。")))
    assert [t[0] for t in tokens][:3] == ["気", "が", "付く"], "the lemmas do meet"
    assert found_in.find(tokens, sentence) == []


def test_across_a_comma_the_next_shorter_phrase_at_that_place_is_tried(tokenizer):
    """あっという間、に — the five-word phrase straddles the comma; あっという間 before it is still one."""
    found_in = phrases.PhraseSet(ROWS)
    sentence, tokens = next(iter(tokenizer.tokenize_sentences("あっという間、にぎやかになった。")))
    [(a, b, index)] = found_in.find(tokens, sentence)
    assert found_in.entry(index).display == "あっという間"


# Real phrases (app/phrase_data.py's rows) that stand inside longer ones, for the inner uses below.
NESTED = [
    ["身|に|余る", "ミ|ニ|アマル", "cgc", "身に余る", "ミニアマル"],
    ["身|に|余る|光栄", "ミ|ニ|アマル|コウエイ", "cgcc", "身に余る光栄", "ミニアマルコウエイ"],
    ["と|為る|て", "ト|スル|テ", "gbg", "として", "トシテ", 0, 1],
    ["と|為る", "ト|スル", "gb", "とする", "トスル", 0, 1],
    ["断固|と|為る|て", "ダンコ|ト|スル|テ", "cglg", "断固として", "ダンコトシテ"],
    ["場合|に|因る", "バアイ|ニ|ヨル", "cgc", "場合による", "バアイニヨル"],
    ["に|因る", "ニ|ヨル", "gb", "による", "ニヨル", 0, 1],
    ["痛い|目", "イタイ|メ", "cc", "痛い目", "イタイメ"],
    ["痛い|目|に|会う", "イタイ|メ|ニ|アウ", "ccgc", "痛い目に遭う", "イタイメニアウ"],
    ["痛い|目|に|会う|せる", "イタイ|メ|ニ|アウ|セル", "ccgcg", "痛い目に遭わせる", "イタイメニアワセル"],
    ["腑|に|落ちる", "フ|ニ|オチル", "bgc", "腑に落ちる", "フニオチル"],
    ["腑|に|落ちる|ない", "フ|ニ|オチル|ナイ", "cgcg", "腑に落ちない", "フニオチナイ"],
    ["こう|言う", "コウ|イウ", "cc", "こういう", "コウイウ", 2],
]


def _met(text, tokenizer, rows=NESTED):
    """[(the phrase's spelling, where it starts, where it ends)] for each sentence of `text`, in find's order."""
    found_in, out = phrases.PhraseSet(rows), []
    for sentence, tokens in tokenizer.tokenize_sentences(text):
        out += [(found_in.entry(i).display, a, b) for a, b, i in found_in.find(tokens, sentence)]
    return out


def test_a_longer_phrase_is_also_a_use_of_the_shorter_one_inside_it(tokenizer):
    """身に余る光栄 'an honour I don't deserve' holds 身に余る 'more than one deserves': the learner who meets the longer
    phrase meets the shorter one too, so its use counts for both (ENGINE 55) — the longer first, the inner one right
    after it. 身に余る alone is only itself, and a sentence with no longer phrase reads as before."""
    assert _met("身に余る光栄です。", tokenizer) == [("身に余る光栄", 0, 4), ("身に余る", 0, 3)]
    assert _met("身に余るお言葉をいただきました。", tokenizer) == [("身に余る", 0, 3)]
    assert _met("今日は晴れです。", tokenizer) == []


def test_a_phrase_later_inside_a_longer_one_is_a_use_too(tokenizer):
    """場合による 'it depends on the case' holds the grammar expression による 'depending on' from its second word; a
    negative 腑に落ちない holds 腑に落ちる from its first."""
    assert _met("それは場合によるね。", tokenizer) == [("場合による", 2, 5), ("による", 3, 5)]
    assert _met("その説明はどうも腑に落ちない。", tokenizer) == [("腑に落ちない", 4, 8), ("腑に落ちる", 4, 7)]


def test_inner_phrases_are_found_in_turn_longest_first(tokenizer):
    """痛い目に遭わせる 'make someone pay' holds 痛い目に遭う 'have a bitter experience', which holds 痛い目: each is a use
    of the next, so all three are met — each the longest at its place inside the one before."""
    assert _met("痛い目に遭わせてやる。", tokenizer) == [
        ("痛い目に遭わせる", 0, 5), ("痛い目に遭う", 0, 4), ("痛い目", 0, 2)]


def test_two_phrases_inside_one_may_overlap_and_each_counts_once(tokenizer):
    """痛い目に遭う 'have a bitter experience' holds 痛い目 'a bitter experience' and 目に遭う 'go through', which share
    目: both are inside it, so both are met — and inside 痛い目に遭わせる 'make someone pay', 目に遭う is met once, as a
    use of 痛い目に遭う (found inside an inner phrase already, it is never counted again at the outer's level)."""
    rows = NESTED + [["目|に|会う", "メ|ニ|アウ", "cgc", "目に遭う", "メニアウ"]]
    assert _met("痛い目に遭った。", tokenizer, rows) == [("痛い目に遭う", 0, 4), ("痛い目", 0, 2), ("目に遭う", 1, 4)]
    assert _met("痛い目に遭わせてやる。", tokenizer, rows) == [
        ("痛い目に遭わせる", 0, 5), ("痛い目に遭う", 0, 4), ("痛い目", 0, 2), ("目に遭う", 1, 4)]


def test_a_grammar_expression_gives_no_use_to_one_inside_it(tokenizer):
    """A grammar expression is learned as one unit (every word in it is the expression's): として 'as' is never a use
    of とする 'to suppose', nor によると 'according to' of による 'depending on' (said inside it, but grammar). Inside
    a phrase that isn't grammar, 断固として 'firmly', the longest inner phrase is として — and that gives とする nothing
    in turn."""
    assert _met("教師として働く。", tokenizer) == [("として", 1, 4)]
    assert _met("断固として拒否する。", tokenizer) == [("断固として", 0, 4), ("として", 1, 4)]
    rows = NESTED + [["に|因る|と", "ニ|ヨル|ト", "gbg", "によると", "ニヨルト", 0, 1]]
    assert _met("ニュースによると明日は雨だ。", tokenizer, rows) == [("によると", 1, 4)]


def test_an_inner_phrase_must_be_said_inside_the_longer_one(tokenizer):
    """The dictionary's どやる 'to look smug' is keyed on the words どう + やる (the tagger's reading of it), which
    どうやって 'how' also holds — but どうやって never says ドヤ: a phrase whose words stand inside a longer one is a use
    only where its reading, its last kana aside, is said in the longer one's."""
    rows = NESTED + [["どう|遣る|て", "ドウ|ヤル|テ", "ccg", "どうやって", "ドウヤッテ"],
                     ["どう|遣る", "ドウ|ヤル", "cc", "どやる", "ドヤル"]]
    assert _met("どうやって行くの？", tokenizer, rows) == [("どうやって", 0, 3)]


def test_an_inner_phrase_must_stand_there_as_the_finder_asks(tokenizer):
    """The inner phrase passes the same checks a phrase met alone does: こういう 'this kind of' is a pre-noun
    adjectival, so inside こういった人 — standing before た, never a word of its own — it is no use (`before_a_noun`);
    and the longer phrase's very span is never counted twice."""
    rows = NESTED + [["こう|言う|た", "コウ|イウ|タ", "ccg", "こういった", "コウイッタ", 2]]
    assert _met("こういった人が好きだ。", tokenizer, rows) == [("こういった", 0, 3)]
    assert _met("こういう人が好きだ。", tokenizer, rows) == [("こういう", 0, 2)]


def test_a_word_living_only_inside_a_phrase_is_given_once_however_many_stand_over_it(tokenizer):
    """あっという間に and あっという間 both stand over 間 (a word living only inside them, `bound_at`): its one use is
    given once — to the tally's taken uses, which the Rarity slider takes off the word — while each phrase counts the
    use as its own."""
    found_in = phrases.PhraseSet(ROWS)
    sentences = list(tokenizer.tokenize_sentences("あっという間に終わった。"))
    uses, taken = phrases.tally(sentences, found_in)
    assert {found_in.entry(i).display: n for i, (n, _spelled) in uses.items()} == {"あっという間に": 1, "あっという間": 1}
    assert taken == {"間|マ": 1}


def test_a_phrase_with_a_form_of_its_own_is_found_only_in_that_form(tokenizer):
    """そういうことなら and ここまで来たら end in grammar in a form of their own (なら, たら — never the dictionary form
    だ, た): そういうことだ and ここまで来た are other expressions, and the next shorter phrase there is tried
    (そういう). One that ends in its dictionary form (目を輝かせる) is found in any form, and named in that form."""
    found_in = phrases.PhraseSet([
        ["そう|言う|事|だ", "ソウ|イウ|コト|ダ", "cccg", "そういうことなら", "ソウイウコトナラ"],
        ["そう|言う", "ソウ|イウ", "cc", "そういう", "ソウイウ"],
        ["此処|まで|来る|た", "ココ|マデ|クル|タ", "cgcg", "ここまで来たら", "ココマデキタラ"],
        ["目|を|輝く|せる", "メ|ヲ|カガヤク|セル", "cgcg", "目を輝かせる", "メヲカガヤカセル"]])
    assert _found(found_in, tokenizer, "そういうことなら、行こう。") == [("そう言う事だ", "そういうことなら"),
                                                                  ("そう言う", "そういう")]   # the one inside it
    assert _found(found_in, tokenizer, "答えは簡単で、つまりそういうことだ。") == [("そう言う", "そういう")]
    assert _found(found_in, tokenizer, "ここまで来たら戻れない。") == [("此処まで来るた", "ここまで来たら")]
    assert _found(found_in, tokenizer, "長い旅だったが、ここまで来たんだ。") == []
    assert _found(found_in, tokenizer, "彼は目を輝かせて話した。") == [("目を輝くせる", "目を輝かせ")]
    sentence, tokens = next(tokenizer.tokenize_sentences("彼は目を輝かせて話した。"))
    ((start, end, index),) = found_in.find(tokens, sentence)
    assert phrases.spellings(tokens, start, end, found_in.entry(index)) == ("目を輝かせる", "目を輝かせ")
    assert phrases.fixed_form(found_in.entry(found_in.of_word("此処まで来るた")))
    assert not phrases.fixed_form(found_in.entry(index)) and not phrases.fixed_form(found_in.entry(1))


def test_a_phrase_ending_in_a_form_of_its_own_is_that_form_whatever_its_last_word(tokenizer):
    """MATCHER_VERSION 6: not only grammar — a phrase JMdict spells with its last word in another form than the
    dictionary's (ごめんなさい: なさる as なさい; ざまあみろ: みる as みろ; 何にせよ: する as せよ; だけでなく: ない as
    なく) is that form only. だけじゃない 'it isn't only' and 何にする 'what will you have' are other words: before, they
    were counted as だけでなく and 何にせよ. The kanji or kana before the ending is the writer's (あっち行け, あっちいけ)."""
    found_in = phrases.PhraseSet([
        ["御免|為さる", "ゴメン|ナサル", "cl", "ごめんなさい", "ゴメンナサイ"],
        ["だけ|だ|無い", "ダケ|ダ|ナイ", "ggb", "だけでなく", "ダケデナク", 0, 1],
        ["何|に|為る", "ナニ|ニ|スル", "cgl", "何にせよ", "ナンニセヨ"],
        ["彼方|行く", "アチラ|イク", "cc", "あっち行け", "アッチイケ"],
        ["気|が|付く", "キ|ガ|ツク", "cgc", "気がつく", "キガツク"]])
    assert _found(found_in, tokenizer, "遅れてごめんなさい。") == [("御免為さる", "ごめんなさい")]
    assert _found(found_in, tokenizer, "歌だけでなく、踊りも上手い。") == [("だけだ無い", "だけでなく")]
    assert _found(found_in, tokenizer, "問題はそれだけじゃない。") == []
    assert _found(found_in, tokenizer, "何にせよ、急ごう。") == [("何に為る", "何にせよ")]
    assert _found(found_in, tokenizer, "夕飯は何にする？") == []
    assert _found(found_in, tokenizer, "あっちいけ！") == [("彼方行く", "あっちいけ")]
    assert _found(found_in, tokenizer, "猫ならあっち行ったよ。") == []
    # one ending in its dictionary form is found in any form, as before
    assert _found(found_in, tokenizer, "やっと気がついた。") == [("気が付く", "気がつい")]
    assert [phrases.fixed_form(e) for e in found_in.entries] == [True, True, True, True, False]


def test_a_spelling_that_is_no_form_of_its_own_finds_every_form(tokenizer):
    """own_form's exceptions: the spelling's last kana differs from the lemma's, yet it is no form of its own — a kanji
    ends the text's word (すぐ傍 is すぐそば), a potential's dictionary form (手間が省けた: 省ける, lemma 省く), a long
    vowel written short (あっそう is あっそ), a word's last kana left off (万全を期する is 万全を期す). And a katakana
    ending is the hiragana one (ちょいマチ is ちょい待ち)."""
    found_in = phrases.PhraseSet([
        ["直ぐ|側", "スグ|ガワ", "cc", "すぐそば", "スグソバ"],
        ["手間|が|省く", "テマ|ガ|ハブク", "cgc", "手間が省ける", "テマガハブケル"],
        ["あっ|そう", "アッ|ソウ", "cc", "あっそ", "アッソウ"],
        ["万全|を|期する", "バンゼン|ヲ|キスル", "cgc", "万全を期す", "バンゼンヲキス"],
        ["ちょい|待つ", "チョイ|マツ", "cc", "ちょい待ち", "チョイマチ"]])
    assert all(phrases.fixed_form(e) for e in found_in.entries)
    assert _found(found_in, tokenizer, "駅のすぐ傍に住んでいる。") == [("直ぐ側", "すぐ傍")]
    assert _found(found_in, tokenizer, "おかげで手間が省けた。") == [("手間が省く", "手間が省け")]
    assert _found(found_in, tokenizer, "あっそう、じゃあ帰る。") == [("あっそう", "あっそう")]
    assert _found(found_in, tokenizer, "万全を期する。") == [("万全を期する", "万全を期する")]
    assert _found(found_in, tokenizer, "ちょい待ち！") == [("ちょい待つ", "ちょい待ち")]
    assert _found(found_in, tokenizer, "ちょい待って！") == []
    entry = found_in.entry(found_in.of_word("ちょい待つ"))
    assert phrases.ends_as(entry, "マチ") and not phrases.ends_as(entry, "待っ")


def test_a_match_is_named_as_written_when_its_form_is_its_own_and_keeps_its_voicing(tokenizer):
    """The row's spelling (Orth) is each match's dictionary form: for a phrase with a form of its own that is the form
    as written (ごめんなさい — never the made-up ごめんなさる), and a word voiced inside the phrase keeps its voicing
    (いつもどおり, 怖気づく — UniDic's dictionary forms are とおり, つく)."""
    found_in = phrases.PhraseSet([
        ["御免|為さる", "ゴメン|ナサル", "cl", "ごめんなさい", "ゴメンナサイ"],
        ["何時|も|通り", "イツ|モ|トオリ", "cgc", "いつも通り", "イツモドオリ"],
        ["怖じ気|付く", "オジケ|ツク", "bc", "怖気づく", "オジケヅク"]])

    def named(text):
        sentence, tokens = next(tokenizer.tokenize_sentences(text))
        ((start, end, index),) = found_in.find(tokens, sentence)
        return phrases.spellings(tokens, start, end, found_in.entry(index))
    assert named("本当にごめんなさい。") == ("ごめんなさい", "ごめんなさい")
    assert named("明日もいつもどおりでいい。") == ("いつもどおり", "いつもどおり")
    assert named("怖気づいたのか。") == ("怖気づく", "怖気づい")
    assert named("いつも通りでいい。") == ("いつも通り", "いつも通り")


def test_a_pre_noun_adjectival_stands_only_before_a_word_of_its_own(tokenizer):
    """ああいう, どういう and 罪なき are what JMdict classes only as pre-noun adjectivals (adj-pn; the sixth field):
    one is found only uninflected — as its spelling ends (罪なき) or in its dictionary form (どう言う) — straight before a
    word of its own or the 'one' の, a space between at most. ああ言って is the words 'say so', ああいうよ ends on
    grammar, 罪なく is another form: none of them is the phrase. A phrase without the mark is found as before."""
    found_in = phrases.PhraseSet([
        ["ああ|言う", "アア|イウ", "cc", "ああいう", "アアイウ", 1],
        ["どう|言う", "ドウ|イウ", "cc", "どういう", "ドウイウ", 1],
        ["罪|無い", "ツミ|ナイ", "cl", "罪なき", "ツミナキ", 1],
        ["気|が|付く", "キ|ガ|ツク", "cgc", "気がつく", "キガツク"]])
    assert found_in.entry(0).prenoun and not found_in.entry(3).prenoun
    assert _found(found_in, tokenizer, "ああいう人は苦手だ。") == [("ああ言う", "ああいう")]
    assert _found(found_in, tokenizer, "ああいうのが好きなんだ。") == [("ああ言う", "ああいう")]
    assert _found(found_in, tokenizer, "ああいう　建物が好きだ。") == [("ああ言う", "ああいう")]
    assert _found(found_in, tokenizer, "どう言う意味ですか。") == [("どう言う", "どう言う")]
    assert _found(found_in, tokenizer, "罪なき人々を守る。") == [("罪無い", "罪なき")]
    assert _found(found_in, tokenizer, "先生がああ言っていた。") == []
    assert _found(found_in, tokenizer, "ほら、ああいうよ。") == []
    assert _found(found_in, tokenizer, "彼は罪なく生きた。") == []
    assert _found(found_in, tokenizer, "やっと気がついた。") == [("気が付く", "気がつい")]


def test_a_pre_noun_adjectival_usually_written_in_kana_is_found_only_so(tokenizer):
    """そういった and どういう are pre-noun adjectivals JMdict says are usually written in kana (the sixth field 2):
    found only as written in kana. With the verb's kanji, そう言ったのは and そう言った途端 are 'said so' — the words,
    never そういった 'such' — and the rarer kanji-written どう言う意味 is given up with them. A mark-1 phrase (罪なき)
    is found in kanji as before, and the noun rule holds for both."""
    found_in = phrases.PhraseSet([
        ["そう|言う|た", "ソウ|イウ|タ", "ccg", "そう言った", "ソウイッタ", 2],
        ["どう|言う", "ドウ|イウ", "cc", "どういう", "ドウイウ", 2],
        ["罪|無い", "ツミ|ナイ", "cl", "罪なき", "ツミナキ", 1]])
    assert found_in.entry(0).prenoun == phrases.KANA_ONLY and found_in.entry(2).prenoun == 1
    assert _found(found_in, tokenizer, "そういった問題はよくある。") == [("そう言うた", "そういった")]
    assert _found(found_in, tokenizer, "君がそう言ったのは覚えている。") == []
    assert _found(found_in, tokenizer, "そう言った途端、彼は笑った。") == []
    assert _found(found_in, tokenizer, "それはどういう意味ですか。") == [("どう言う", "どういう")]
    assert _found(found_in, tokenizer, "それはどう言う意味ですか。") == []
    assert _found(found_in, tokenizer, "罪なき人々を守る。") == [("罪無い", "罪なき")]
    assert _found(found_in, tokenizer, "彼は確かにそういった。") == []


def test_conjugated_and_folded_uses(found_in, tokenizer):
    """もしかしたら ends in grammar and is found as written; 気をつけて is 気をつける + て — the phrase, then an ending."""
    assert _found(found_in, tokenizer, "もしかしたら雨かも。") == [("若しか為るた", "もしかしたら")]
    assert _found(found_in, tokenizer, "車に気をつけて。") == [("気を付ける", "気をつけ")]


def test_nothing_to_find(found_in, tokenizer):
    """An empty sentence, a sentence with no phrase's first word (passed over at once) and one whose first word
    starts a phrase that never comes."""
    assert found_in.find([], "") == []
    assert _found(found_in, tokenizer, "窓の外で鳥が鳴いている。") == []
    assert _found(found_in, tokenizer, "気が短い人だ。") == []


def test_a_phrase_is_at_most_five_words_and_at_least_two(found_in):
    """The trie holds nothing longer than the data does (2-5 words): a six-word run matches its longest prefix (and
    the shorter phrase inside that one)."""
    tokens = [[w, "", w, w] for w in ("あっ", "と", "言う", "間", "に", "も")]
    assert found_in.find(tokens, "あっと言う間にも") == [(0, 5, 2), (0, 4, 1)]


def test_readiness_waits_only_for_real_words_it_does_not_hold_alone():
    """本題に入る waits for 本題 while 本題 is new (learning both would be two new things); 腑に落ちる never waits for
    腑 — it lives only inside the phrase — nor for a one-character word; a phrase is 'all known' only when every real
    word in it is, bound ones included."""
    found_in = phrases.PhraseSet(ROWS)
    subject = found_in.entry(found_in.of_word("本題に入る"))
    assert phrases.waiting(subject, lambda key: key[0] == "入る") == ((("本題", "ホンダイ"),), False)
    assert phrases.waiting(subject, lambda key: key[0] in ("本題", "入る")) == ((), True)
    gut = found_in.entry(found_in.of_word("腑に落ちる"))
    assert phrases.waiting(gut, lambda key: key[0] == "落ちる") == ((), False), "ready, but 腑 is still new"
    notice = found_in.entry(found_in.of_word("気が付く"))
    assert phrases.waiting(notice, lambda key: key[0] == "付く") == ((), False), "気 is one character: never waited for"


def test_spellings_and_the_known_test():
    """A match's spellings: its dictionary form (the last word as the text spells its dictionary form) and as
    written; a phrase is known as a whole by its Word, its spelling, a spelling the text gives it, or its Word and
    reading together."""
    found_in = phrases.PhraseSet(ROWS)
    notice = found_in.entry(found_in.of_word("気が付く"))
    tokens = [["気", "キ", "気", "気"], ["が", "ガ", "が", "が"], ["付く", "ツク", "つい", "つく"], ["た", "タ", "た", "た"]]
    assert phrases.spellings(tokens, 0, 3, notice) == ("気がつく", "気がつい")
    assert phrases.known_whole(notice, (), set(), {"気がつく"}, set())
    assert phrases.known_whole(notice, ("気がつい",), set(), set(), {"気がつい"})
    assert phrases.known_whole(notice, (), {("気が付く", "キガツク")}, set(), set())
    assert not phrases.known_whole(notice, ("気がつい",), set(), {"気", "付く"}, set()), "its words are not it"


@pytest.mark.parametrize("last, named", [
    (["出す", "ダス", "出せ", "出せる"], "顔を出す"),          # a potential: 出せる is another word's form
    (["出す", "ダス", "だせ", "だせる"], "顔をだす"),          # in kana, still the text's own script
    (["見る", "ミル", "見れ", "見れる"], "顔を見る"),          # ra-nuki
    (["来る", "クル", "来れ", "来れる"], "顔を来る"),          # ra-nuki of 来る (shape only)
    (["言う", "イウ", "言え", "言える"], "顔を言う"),          # え → う
    (["出す", "ダス", "出し", "出す"], "顔を出す"),            # the dictionary form: as before
    (["付ける", "ツケル", "つけ", "つける"], "顔をつける"),    # an ichidan verb of its own (付ける, not 付く's potential)
    (["入れる", "イレル", "いれ", "いれる"], "顔をいれる"),    # in kana: れる is its own ending, not a potential's
    (["割れる", "ワレル", "割れ", "割れる"], "顔を割れる"),    # its lemma is 割れる itself
    (["瞑る", "ツブル", "つむる", "つむる"], "顔をつむる"),    # a spelling the lemma reads otherwise stays the text's
    (["良い", "ヨイ", "いい", "いい"], "顔をいい"),            # いい stays いい (never 良い / よい)
])
def test_a_phrase_said_in_a_potential_form_is_named_by_its_dictionary_form(last, named):
    """A set phrase whose last word the text says in a potential or ra-nuki form (顔を出せない, 面倒を見れない) is
    named by the phrase's dictionary form — the last word's own, as the text writes its stem — never by the potential
    UniDic gives as that occurrence's dictionary form (顔を出せる). Every other last word as before: its dictionary form
    as the text spells it. The second spelling (as written) never changes."""
    face = phrases.PhraseSet([["顔|を|" + last[0], "カオ|ヲ|" + last[1], "cgc", "顔を" + last[0], "カオヲ"]])
    tokens = [["顔", "カオ", "顔", "顔"], ["を", "ヲ", "を", "を"], last]
    assert phrases.spellings(tokens, 0, 3, face.entry(0)) == (named, "顔を" + last[2])


def test_a_phrase_the_dictionary_spells_in_a_potential_keeps_that_name(tokenizer):
    """手間が省ける 'save trouble' is JMdict's own spelling, in the potential (UniDic's lemma is 省く): おかげで手間が省けた
    stays 手間が省ける, never 手間が省く — while 顔を出す said 顔を出せなかった is 顔を出す."""
    found_in = phrases.PhraseSet([["手間|が|省く", "テマ|ガ|ハブク", "cgc", "手間が省ける", "テマガハブケル"],
                                  ["顔|を|出す", "カオ|ヲ|ダス", "cgc", "顔を出す", "カオヲダス"]])
    named = []
    for text in ("おかげで手間が省けた。", "ごめん、忙しくて顔を出せなかった。"):
        sentence, tokens = next(tokenizer.tokenize_sentences(text))
        ((start, end, index),) = found_in.find(tokens, sentence)
        named.append(phrases.spellings(tokens, start, end, found_in.entry(index)))
    assert named == [("手間が省ける", "手間が省け"), ("顔を出す", "顔を出せ")]


# The shipped rows (app/phrase_data.py) of set phrases JMdict spells in a godan verb's imperative, and two that end
# so without one: 万全を期す (期する written shorter) and 手間が省ける (spelled in the potential itself); and 顔を出す,
# spelled in its dictionary form (no form of its own: any form of it is a use).
IMPERATIVES = [
    ["安らか|だ|眠る", "ヤスラカ|ダ|ネムル", "cgc", "安らかに眠れ", "ヤスラカニネムレ", 0, 0],
    ["彼方|行く", "アチラ|イク", "cc", "あっち行け", "アッチイケ", 0, 0],
    ["急ぐ|ば|回る", "イソグ|バ|マワル", "cgc", "急がば回れ", "イソガバマワレ", 0, 0],
    ["元気|出す", "ゲンキ|ダス", "cc", "元気出せよ", "ゲンキダセヨ", 0, 0],
    ["善|は|急ぐ", "ゼン|ハ|イソグ", "cgc", "善は急げ", "ゼンハイソゲ", 0, 0],
    ["万全|を|期する", "バンゼン|ヲ|キスル", "cgc", "万全を期す", "バンゼンヲキス", 0, 0],
    ["手間|が|省く", "テマ|ガ|ハブク", "cgc", "手間が省ける", "テマガハブケル", 0, 0],
    ["顔|を|出す", "カオ|ヲ|ダス", "cgc", "顔を出す", "カオヲダス", 0, 0],
]


@pytest.mark.parametrize("text", [
    "今夜は安らかに眠れるかな。",          # 'can I sleep peacefully tonight?' — never 'rest in peace'
    "安らかに眠れるよう、毎晩祈っている。",  # the potential before よう
    "あっち行けるかな。",                  # 'can I go over there?' — never 'go away'
    "善は急げるものじゃない。",            # any phrase in the imperative, not only those two
])
def test_a_potential_in_its_own_dictionary_form_is_no_use_of_a_phrase_in_the_imperative(tokenizer, text):
    """A set phrase JMdict spells in a godan verb's imperative (安らかに眠れ 'rest in peace', あっち行け 'go away',
    善は急げ) is no use where the text says that verb's potential in the potential's own dictionary form (眠れる 'can
    sleep', 行ける 'can go'): the potential's dictionary form is the imperative + る, never a shorter spelling of it
    (MATCHER_VERSION 11). Before, these lines counted as the phrase, named 安らかに眠る."""
    assert _found(phrases.PhraseSet(IMPERATIVES), tokenizer, text) == []


@pytest.mark.parametrize("text, found", [
    ("どうか安らかに眠れ。", [("安らかだ眠る", "安らかに眠れ")]),           # the imperative itself
    ("あっち行け！", [("彼方行く", "あっち行け")]),
    ("急がば回れだ。", [("急ぐば回る", "急がば回れ")]),          # the tagger reads 回れ as 回れる's stem: still a use
    ("元気出せよ、すぐ着くから。", [("元気出す", "元気出せよ")]),  # 出せよ read as 出せる's: still a use
    ("夜も安らかに眠れない。", [("安らかだ眠る", "安らかに眠れ")]),      # the potential's other forms: as before
    ("あの子もやっと安らかに眠れます。", [("安らかだ眠る", "安らかに眠れ")]),
    ("万全を期する。", [("万全を期する", "万全を期する")]),       # a word only written shorter: as before
    ("これで手間が省ける。", [("手間が省く", "手間が省ける")]),    # spelled in the potential itself: as before
    ("明日なら顔を出せる。", [("顔を出す", "顔を出せる")]),        # no form of its own: its potential is a use
])
def test_imperatives_the_tagger_reads_as_potentials_and_the_potentials_other_forms_still_count(tokenizer, text,
                                                                                                 found):
    """Only the potential's own dictionary form leaves: the imperative, an imperative the tagger reads as a
    potential's stem (急がば回れ, 元気出せよ: UniDic's dictionary form 回れる, 出せる), the potential's other forms
    (眠れない, 眠れます — named as written, as before: Sonic's V1, 2026-12-18), 万全を期す's longer spelling and a
    phrase spelled in the potential (手間が省ける) all count as they did — and a phrase spelled in its dictionary form
    (顔を出す) has no form of its own: its potential, 顔を出せる 'can show up', is a use as before."""
    assert _found(phrases.PhraseSet(IMPERATIVES), tokenizer, text) == found


def test_tally_and_table_count_what_the_list_counts():
    """One file's tally: each phrase's uses and spellings, and the uses its bound words give it; the table sums them
    under the rows' own keys, with the dictionary's spelling among the spellings."""
    found_in = phrases.PhraseSet(ROWS)
    sentences = [("手っ取り早い方法だ。", [["手っ取り", "テットリ", "手っ取り", "手っ取り"],
                                        ["早い", "ハヤイ", "早い", "早い"], ["方法", "ホウホウ", "方法", "方法"]])]
    uses, taken = phrases.tally(sentences, found_in)
    index = found_in.of_word("手っ取り早い")
    assert uses == {index: [1, ["手っ取り早い"]]} and taken == {"手っ取り|テットリ": 1}
    summed = phrases.table([(uses, taken), ({str(index): [2, ["手っ取り早く"]]}, {"手っ取り|テットリ": 2})], found_in)
    assert summed == {"rows": {"手っ取り早い|テットリバヤイ": [3, ["手っ取り早い", "手っ取り早く"]]},
                      "taken": {"手っ取り|テットリ": 3}}


def test_tally_also_gives_every_match_where_generate_reads_it():
    """The token store keeps each file's matches for Generate, four numbers each — the sentence, where the phrase
    starts and ends in its words, which phrase — in the order the sentences are searched: a sentence with none adds
    nothing, and the tally itself is the same with or without them."""
    found_in = phrases.PhraseSet(ROWS)
    quick = [["手っ取り", "テットリ", "手っ取り", "手っ取り"], ["早い", "ハヤイ", "早い", "早い"]]
    sentences = [("手っ取り早い。", quick), ("今日は雨だ。", [["今日", "キョウ", "今日", "今日"]]),
                 ("もっと手っ取り早い。", [["もっと", "モット", "もっと", "もっと"], *quick])]
    matches = []
    with_them = phrases.tally(sentences, found_in, matches)
    index = found_in.of_word("手っ取り早い")
    assert matches == [0, 0, 2, index, 2, 1, 3, index]
    assert with_them == phrases.tally(sentences, found_in)
    empty = []
    assert phrases.tally([], found_in, empty) == ({}, {}) and empty == []


def test_the_shipped_set_loads_once_per_process():
    """load() decodes app/phrase_data.py once and keeps it; the set holds the phrases the data holds."""
    first = phrases.load()
    assert first is not None and first is phrases.load()
    from app import phrase_data
    assert len(first) == phrase_data.COUNT

def _known(tmp_path, monkeypatch, found_in, terms, on=True):
    """load_known_words over a KnownWord.json of `terms`, every one KNOWN, with these phrases -> the known lemmas."""
    path = tmp_path / "KnownWord.json"
    path.write_text(json.dumps({"words": [{"dictForm": t, "knownStatus": "KNOWN"} for t in terms]}, ensure_ascii=False),
                    encoding="utf-8")
    monkeypatch.setitem(analyzer.LOGIC, "phrase_rows", on)
    monkeypatch.setattr(phrases, "load", lambda: found_in if on else pytest.fail("the phrases were read with it off"))
    analyzer.SANITIZE_JA = True
    return analyzer.load_known_words(str(path), analyzer.JapaneseTokenizer(library=False))[1]


def test_a_known_sentence_marks_the_set_phrases_in_it_known(found_in, tmp_path, monkeypatch):
    """A sentence synced from an Anki card's sentence field says every word in it is known — its set phrases too:
    found by Generate's own finder, in any form (気が付いて is 気が付く), one per sentence of a two-line entry
    (the second line's もしかしたら too). A card that IS a phrase is still known as it was."""
    lemmas = _known(tmp_path, monkeypatch, found_in, [
        "彼女はすぐに気が付いて振り返った。", "手っ取り早い方法を教えてくれ。\nもしかしたら明日は晴れるかもしれない。",
        "気をつける"])
    assert {"気が付く", "手っ取り早い", "若しか為るた", "気を付ける"} <= lemmas
    assert {"彼女", "振り返る", "方法"} <= lemmas, "its words, as before"


def test_a_known_sentence_marks_the_phrases_inside_its_phrases_known(found_in, tmp_path, monkeypatch):
    """PROVISIONAL (ENGINE 55, listed for Sonic): a known sentence's set phrases are known, and a use of a longer phrase
    is a use of each one inside it — so あっという間に known marks あっという間 known too (as a known お気に入り
    'favourite' marks 気に入る 'to like')."""
    lemmas = _known(tmp_path, monkeypatch, found_in, ["あっという間に終わった。"])
    assert {"あっと言う間に", "あっと言う間"} <= lemmas


def test_a_known_sentence_marks_only_what_the_finder_finds_there(found_in, tmp_path, monkeypatch):
    """The finder's own rules, never a second matcher's: words on both sides of a comma are no phrase (気が、ついた),
    a phrase with a form of its own is that form only (もしかして is not もしかしたら), and a sentence holding none
    marks none."""
    lemmas = _known(tmp_path, monkeypatch, found_in, [
        "気が、ついたら朝だった。", "もしかして、あなたが先生ですか。", "駅までは歩くのが一番近い。"])
    assert lemmas.isdisjoint({"気が付く", "若しか為るた"}) and "気" in lemmas and "付く" in lemmas
    assert not {entry.word for entry in found_in.entries} & lemmas


def test_off_a_known_sentence_marks_its_words_only(found_in, tmp_path, monkeypatch):
    """Idioms and set phrases off: no phrase is read, and a sentence marks only its words, as before."""
    lemmas = _known(tmp_path, monkeypatch, found_in, ["彼女はすぐに気が付いて振り返った。"], on=False)
    assert "気が付く" not in lemmas and {"気", "付く"} <= lemmas


def test_an_empty_known_file_marks_nothing(found_in, tmp_path, monkeypatch):
    """No words, an empty term and a term with no Japanese: nothing known, nothing raised."""
    assert _known(tmp_path, monkeypatch, found_in, []) == set()
    assert not {entry.word for entry in found_in.entries} & _known(tmp_path, monkeypatch, found_in, ["", "OK!"])


def test_a_phrase_ending_in_its_grammar_words_kanji_form_also_ends_in_that_form_in_kana(tokenizer):
    """The proverb 鴨が葱を背負って来る (7 words; its last, 来る after て, grammar): its spelling ends in 来る, which is no
    reading of くる — so it ends in a form of its own, and the text's kana spelling of that same dictionary form (しょって
    くる) is that form too (MATCHER_VERSION 8). Another form (きた) is not."""
    found_in = phrases.PhraseSet([["鴨|が|葱|を|背負う|て|来る", "カモ|ガ|ネギ|ヲ|ショウ|テ|クル", "cgcgcgg",
                                   "鴨が葱を背負って来る", "カモガネギヲショッテクル"]])
    assert [w for w, _ in _found(found_in, tokenizer, "カモがネギをしょってくることなんてないんだよ。")] == [
        "鴨が葱を背負うて来る"]
    assert _found(found_in, tokenizer, "カモがネギをしょってきた。") == []


def test_a_grammar_expression_never_starts_inside_another_phrase_found_inside(tokenizer):
    """それはそうとして holds それはそうと, whose と is the quote's: no use of として 'as' (MATCHER_VERSION 8). Inside 主
    として, standing alone, として is one."""
    found_in = phrases.PhraseSet([["其れ|は|そう|と|為る|て", "ソレ|ハ|ソウ|ト|スル|テ", "cgcglg", "それはそうとして",
                                   "ソレハソウトシテ"],
                                  ["其れ|は|そう|と", "ソレ|ハ|ソウ|ト", "cgcg", "それはそうと", "ソレハソウト"],
                                  ["と|為る|て", "ト|スル|テ", "gbg", "として", "トシテ", 0, 1],
                                  ["主|と|為る|て", "オモ|ト|スル|テ", "cglg", "主として", "オモトシテ"]])
    assert [w for w, _ in _found(found_in, tokenizer, "それはそうとして、明日はどうする？")] == [
        "其れはそうと為るて", "其れはそうと"]
    assert [w for w, _ in _found(found_in, tokenizer, "主として学生が使う。")] == ["主と為るて", "と為るて"]


# Real rows of app/phrase_data.py whose dictionary spelling writes an inner 無い in its classical 〜き (亡き, なき, 無き —
# the tagger's lemma 無い, as for the modern ない / なく), and とうの昔, which 亡き父 hid in じゃなきゃとうの昔.
NAKI_ROWS = [
    ["無い|父", "ナイ|チチ", "lc", "亡き父", "ナキチチ"],
    ["無い|者", "ナイ|モノ", "lc", "亡き者", "ナキモノ"],
    ["無い|者|に|為る", "ナイ|モノ|ニ|スル", "lcgl", "亡き者にする", "ナキモノニスル"],
    ["無い|後", "ナイ|アト", "lc", "亡き後", "ナキアト"],
    ["完膚|無い|まで", "カンプ|ナイ|マデ", "blg", "完膚なきまで", "カンプナキマデ"],
    ["事|無い|を|得る", "コト|ナイ|ヲ|エル", "clgc", "事なきを得る", "コトナキヲエル"],
    ["無い|物|強請り", "ナイ|モノ|ネダリ", "lcb", "ないものねだり", "ナイモノネダリ"],
    ["父|の|昔", "トウ|ノ|ムカシ", "cgc", "とうの昔", "トウノムカシ"],
]


def test_a_phrase_whose_inner_word_the_dictionary_writes_naki_is_never_found_in_the_modern_nai(tokenizer):
    """亡き父 'my late father', 亡き者 'the dead', 亡き後 'after one's death' (MATCHER_VERSION 9, decision
    PHRASE-INNER-FORM): their 亡き is 無い's classical form, and the tagger gives the modern ない / なく the same lemma —
    so 'a father who isn't me' (僕じゃない父) and 'not you but mother' (ではなく) were counted as the late father. A phrase
    whose dictionary spelling writes its inner 無い as 〜き is that 〜き only; one written as the dictionary writes it
    stays (亡き父の断絶, ガンダルフ亡き後, 完膚なきまで: no 亡 in its spelling, so なき in kana is it), and so does the
    shorter phrase inside it (亡き者にする holds 亡き者). Lines from the 2,000-file test library."""
    found_in = phrases.PhraseSet(NAKI_ROWS)
    assert _found(found_in, tokenizer, "僕じゃない父のためだ。") == []
    assert _found(found_in, tokenizer, "人間ではない者に全未来を委ねてください。") == []
    assert _found(found_in, tokenizer, "人は、家族タイプに生まれついた者とそうじゃない者が居ると。") == []
    assert _found(found_in, tokenizer, "ああそんなに重要じゃないあとでかけ直すよ。") == []
    assert _found(found_in, tokenizer, "拝啓伯父上と亡き父の断絶は不幸な出来事でした。") == [("無い父", "亡き父")]
    assert _found(found_in, tokenizer, "ガンダルフ亡き後希望はないだろう。") == [("無い後", "亡き後")]
    assert _found(found_in, tokenizer, "いかなる建物も中の人間ごと完膚なきまでにぶちのめす。") == [
        ("完膚無いまで", "完膚なきまで")]
    assert _found(found_in, tokenizer, "ドン・マロニを亡き者にしたい。") == [
        ("無い者に為る", "亡き者にし"), ("無い者", "亡き者")]
    # the word judged is the phrase's 無い, wherever it stands (事 written こと before it is no 〜き to judge), and a
    # phrase the dictionary itself writes with the modern ない is found as before
    assert _found(found_in, tokenizer, "幸い、ことなきを得た。") == [("事無いを得る", "ことなきを得")]
    assert _found(found_in, tokenizer, "それはないものねだりだよ。") == [("無い物強請り", "ないものねだり")]


def test_a_phrase_the_dictionary_writes_with_naki_in_kanji_needs_that_kanji(tokenizer):
    """Where the dictionary writes 亡き (亡き者, 亡き後), the text writes 亡 too: 穢れ無き者 'the Unsullied' and 剣なき者
    'those without a sword' are 'without', never 'the dead'. The price (accepted, PHRASE-INNER-FORM): 亡き後 written in
    kana (我々なき後) is lost too."""
    found_in = phrases.PhraseSet(NAKI_ROWS)
    assert _found(found_in, tokenizer, "一万の穢れ無き者たちです。") == []
    assert _found(found_in, tokenizer, "剣なき者はただ殺されるだけ。") == []
    assert _found(found_in, tokenizer, "我々なき後誰を頼る気だ？") == []
    assert [phrases.classical_naki(entry) for entry in found_in.entries] == [
        (0, True), (0, True), (0, True), (0, True), (1, False), (1, False), None, None]
    # the spelling's own 〜き decides: a 亡 in another word of it asks nothing, and なきゃ is no 〜き
    assert phrases.classical_naki(phrases.Phrase(("亡国", "無い", "者"), ("ボウコク", "ナイ", "モノ"), "clc",
                                                 "亡国無き者", "亡国無い者", "ボウコクナキモノ")) == (1, False)
    assert phrases.classical_naki(phrases.Phrase(("為る", "無い", "ゃ", "行く", "ない"), ("スル", "ナイ", "ャ", "イク", "ナイ"),
                                                 "lggcg", "しなきゃいけない", "為る無いゃ行くない", "シナキャイケナイ")) is None


def test_a_phrase_the_wrong_naki_match_hid_is_found_again(tokenizer):
    """じゃなきゃとうの昔に: なきゃ (無い) + とう (父, read トウ) was found as 亡き父 and hid とうの昔 'long ago', which
    starts on とう; with 亡き父 refused there, the search goes on and finds it."""
    found_in = phrases.PhraseSet(NAKI_ROWS)
    assert _found(found_in, tokenizer, "本当だ分かってるじゃなきゃとうの昔に申請してる。") == [("父の昔", "とうの昔")]


def test_a_second_thread_searching_while_the_first_builds_the_trie_finds_the_same(tokenizer):
    """The trie is built on the first search (`_search`), and `find` takes a built trie as the sign that everything
    else it reads is built too — so the list of the words a phrase starts with (`firsts`) must be set before it. One
    shared set (`phrases.load()`, one per process) is searched from more than one thread; here a second thread searches
    at the very moment the first one publishes the trie, and must find what one thread alone finds (before the fix it
    met `firsts` still None and failed)."""
    import threading

    sentence, words = next(iter(tokenizer.tokenize_sentences("やっと気がついた。")))
    alone = phrases.PhraseSet(ROWS).find(words, sentence)
    seen = []

    class Racing(phrases.PhraseSet):
        def __setattr__(self, name, value):
            super().__setattr__(name, value)
            if name == "_trie" and value is not None and not seen:
                def search():
                    try:
                        seen.append(self.find(words, sentence))
                    except Exception as error:      # the race's failure, reported by the assert below
                        seen.append(error)
                other = threading.Thread(target=search, daemon=True)
                other.start()
                other.join(timeout=30)

    first = Racing(ROWS)
    assert first.find(words, sentence) == alone == [(1, 4, 0)]
    assert seen == [alone]
