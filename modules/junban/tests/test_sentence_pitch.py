# SPDX-License-Identifier: GPL-3.0-or-later
"""Every word of a card's sentence in its pitch colour (`sentence_pitch`): the rule for a sentence, and what it writes.

What this file guards, most costly first:
  * a filled field only ever gains colour spans: take them out and it is the old value, character for character;
  * a colour that is there (AJT's, a Migaku-era class, the learner's own) stays;
  * an accent is never guessed: a compound's pieces, a name, another reading stay plain;
  * the span is the one the card's layout matches (class + exact style) and AJT's card script can read (KANA:pattern);
  * the 50 sentences, whose accents were written by hand before any tool ran: how many are coloured, how many wrong.

Real Japanese: `tests/Test Resources/ja/sentence_pitch/` (50 lines of the test library, 194 words with their accents).
The fields in AJT's shape are built here from those accents: none of AJT's own output or data is in the repo.
"""
import html
import os
import re

import pytest

from modules.junban import readings, sentence_pitch
from modules.junban.sentence_pitch import adds_only, colour, own_accent, words

RESOURCES = os.path.join(os.path.dirname(__file__), "..", "..", "..", "tests", "Test Resources", "ja", "sentence_pitch")
STYLE = {"heiban": "#3366CC", "atamadaka": "red", "nakadaka": "#eb8500", "odaka": "green"}
GREY = "#5f5f5f"


def _rows(name):
    with open(os.path.join(RESOURCES, name), encoding="utf-8") as handle:
        return [line.split("\t") for line in handle.read().replace("\r\n", "\n").split("\n")
                if line and not line.startswith("#")]


SENTENCES = [row[1] for row in _rows("sentences.tsv")]


def _expected():
    """[(line, start, end, {pattern accepted}, [(kana, accent)])] of the hand-set accents."""
    out, cursor = [], {}
    for number, surface, accepted in _rows("accents.tsv"):
        line = int(number) - 1
        start = SENTENCES[line].index(surface, cursor.get(line, 0))
        cursor[line] = start + 1
        pairs = [(kana, int(accent)) for kana, accent in (pair.split(":") for pair in accepted.split())]
        out.append((line, start, start + len(surface),
                    {readings.pattern(accent, readings.morae(kana)) for kana, accent in pairs}, pairs))
    return out


@pytest.fixture(scope="module")
def tagger():
    from app import analyzer
    return analyzer.JapaneseTokenizer().tagger


def _patterns(text, tagger, copy=None):
    """{the word as written: its pattern} of the words coloured in `text`."""
    return {text[w.start:w.end]: readings.pattern(w.accent, readings.morae(w.kana)) for w in words(text, tagger, copy)}


def _bare(value):
    return re.sub(r"</?span[^>]*>", "", value)


def _span(pattern, inner, kana):
    return f'<span class="ajt__word_info" pitch="{kana}" style="color: {STYLE[pattern]};">{inner}</span>'


def _ajt(colour_, inner, kana, part="noun"):
    """A span as AJT writes it on a real card: part_of_speech, KANA:pattern for each accent, the reading's space inside."""
    return f'<span class="ajt__word_info" part_of_speech="{part}" pitch="{kana}" style="color: {colour_};">{inner}</span>'


# --- the rule ------------------------------------------------------------------------------------------------------ #
def test_the_fifty_sentences_are_mostly_coloured_and_hardly_ever_wrong(tagger):
    """The measured line (shipped data only): 87% of the 194 words coloured, 2 wrong (もうすぐ read as two words, 気に入った
    read はいった). A rule that colours more by guessing fails on the second number."""
    found = [words(sentence, tagger) for sentence in SENTENCES]
    right, wrong = 0, []
    expected = _expected()
    assert len(SENTENCES) == 50 and len(expected) == 194
    for line, start, _end, accepted, _pairs in expected:
        word = next((w for w in found[line] if w.start <= start < w.end), None)
        if word is None:
            continue
        if readings.pattern(word.accent, readings.morae(word.kana)) in accepted:
            right += 1
        else:
            wrong.append((line + 1, SENTENCES[line][word.start:word.end]))
    assert (right + len(wrong)) / len(expected) >= 0.85
    assert len(wrong) <= 3, wrong


def test_each_word_of_a_sentence_has_its_own_pattern_and_the_particles_none(tagger):
    assert _patterns("先生の話を聞いて、やっと腑に落ちた。", tagger) == {
        "先生": "nakadaka", "話": "odaka", "聞い": "heiban", "やっと": "heiban", "腑": "heiban", "落ちた": "nakadaka"}


def test_a_conjugated_word_wears_its_dictionary_forms_pattern(tagger):
    assert _patterns("おい、起きろ。もうすぐ夜が明けるぞ。", tagger)["起きろ"] == "nakadaka"
    assert _patterns("だめだ。今日中に峠を越えないと、次の町に着けない。", tagger)["越えない"] == "heiban"
    assert _patterns("何を食べればいいの？", tagger)["食べれ"] == "nakadaka", "ば is a particle: outside"
    assert _patterns("間に合ってよかった。", tagger)["よかった"] == "atamadaka"
    assert "食べられない" in _patterns("もう食べられないよ。", tagger), "every auxiliary after it is in the span"


def test_a_compound_is_coloured_whole_or_not_at_all(tagger):
    line = "文化祭まで、あと三日しかないよ。"
    plain = _patterns(line, tagger)
    assert not [w for w in plain if set(w) & set("文化祭三日")], "文化 is not 文化祭's accent"
    copy = {"文化祭": {"ぶんかさい": "3"}, "三日": {"みっか": "0"}}
    held = _patterns(line, tagger, copy)
    assert held["文化祭"] == "nakadaka" and held["三日"] == "heiban"
    assert not {"文化", "祭", "三", "日"} & set(held)
    assert "文化祭" not in _patterns(line, tagger, {"文化祭": {"ぶんかまつり": "4", "ぶんかさいー": "1"}}), \
        "the copy holds it read another way: another word"


def test_a_suffix_makes_a_compound_and_san_does_not(tagger):
    assert "科学" not in _patterns("それは科学的な話だ。", tagger), "科学 (1) is not 科学的 (0)"
    assert _patterns("先生たちはもう帰った。", tagger)["先生"] == "nakadaka"


def test_a_time_word_and_the_noun_after_it_are_two_words(tagger):
    got = _patterns("私は昨日駅で友達に会いました。", tagger)
    assert got["昨日"] and got["駅"] == "atamadaka" and got["会いました"] == "atamadaka"


def test_names_stay_plain(tagger):
    assert _patterns("ジョン・スミスは医者だ。", tagger) == {"医者": "heiban"}


def test_no_piece_of_a_word_the_dictionary_lacks_is_coloured(tagger):
    line = "そこで犍陀多は大きな声を出して"
    found = words(line, tagger)
    assert not [w for w in found if w.start < line.index("は") and w.end > line.index("犍")], "多 is no word there"
    assert _patterns(line, tagger)["声"] == "atamadaka"


def test_a_helping_verb_is_plain_and_the_word_before_it_is_not(tagger):
    got = _patterns("友達が来てくれるから、勉強している。", tagger)
    assert "来" in got and "勉強" in got
    assert not [w for w in got if w.startswith(("くれ", "し", "いる"))]


def test_a_damaged_copy_entry_is_no_accent_and_never_an_error(tagger):
    line = "文化祭まで、あと三日しかないよ。"
    for positions in ("", "?", "(名)", "なし"):
        assert "文化祭" not in _patterns(line, tagger, {"文化祭": {"ぶんかさい": positions}})
    assert _patterns(line, tagger, {"文化祭": {"ぶんかさい": "(副)3,(名)0"}})["文化祭"] == "nakadaka"


# --- the writer ---------------------------------------------------------------------------------------------------- #
def _in_ajts_shape(line, expected, grey=False):
    """Sentence `line` as AJT writes it: a span with its real attributes round each word, every third grey."""
    text, out, at = SENTENCES[line], [], 0
    for i, (_line, start, end, patterns, pairs) in enumerate(e for e in expected if e[0] == line):
        if start < at or not pairs:
            continue
        kana, accent = pairs[0]
        pattern = readings.pattern(accent, readings.morae(kana))
        out.append(html.escape(text[at:start], quote=False))
        shade = GREY if grey or i % 3 == 0 else STYLE[pattern]
        out.append(_ajt(shade, html.escape(text[start:end], quote=False), f"{kana}:{pattern}"))
        at = end
    return "".join(out) + html.escape(text[at:], quote=False)


def test_the_fifty_come_back_the_same_once_the_added_spans_are_out(tagger):
    """Plain, with readings, and in AJT's shape (coloured, and all grey): the text, the readings and the markup of a
    filled field are what they were, and a second run finds nothing to add."""
    expected, changed = _expected(), 0
    for line, sentence in enumerate(SENTENCES):
        plain = html.escape(sentence, quote=False)
        for value in (plain, readings.sentence_furigana(plain, tagger), _in_ajts_shape(line, expected),
                      _in_ajts_shape(line, expected, grey=True)):
            new = colour(value, tagger)
            assert adds_only(value, new), new
            assert _bare(new) == _bare(value)
            assert new.count("<span") == new.count("</span>")
            assert colour(new, tagger) == new, "a second run changes nothing"
            changed += new != value
    assert changed > 150


def test_the_span_is_the_one_the_card_and_ajts_script_read(tagger):
    """The layout matches the class and the exact style text; AJT's card script splits `pitch` at the colon (a bare
    pattern makes it fail on the word) and reads where a nakadaka falls after its dash. The reading's space is inside."""
    value = readings.sentence_furigana("先生の話を聞いて、", tagger)
    assert value == "先生[せんせい]の 話[はなし]を 聞[き]いて、"
    assert colour(value, tagger) == (_span("nakadaka", "先生[せんせい]", "センセイ:nakadaka-3") + "の"
                                     + _span("odaka", " 話[はなし]", "ハナシ:odaka") + "を"
                                     + _span("heiban", " 聞[き]い", "キク:heiban") + "て、")


def test_ajts_colours_stay_and_its_grey_words_get_one(tagger):
    """A real card's field: AJT's own spans with part_of_speech and KANA:pattern; the grey ones (several accents, or
    several readings) get a span inside, the coloured one is left alone — its colour argued with or not."""
    kept = _ajt("#3366CC", " 漆黒[しっこく]", "シッコク:heiban")
    argued = _ajt("green", " 声[こえ]", "コエ:odaka")                       # 声 is atamadaka: AJT's say stands
    hair = _ajt(GREY, " 髪[かみ]", "カミ:odaka ハツ:atamadaka")
    train = _ajt(GREY, " 列車[れっしゃ]", "レッシャ:heiban レッシャ:atamadaka")
    moon = _ajt(GREY, " 月[つき,げつ]", "ツキ:odaka ゲツ:atamadaka")
    value = f"{kept}の{hair}と{argued}と{train}と{moon}"
    new = colour(value, tagger)
    assert kept in new and argued in new
    assert hair.replace(" 髪[かみ]", _span("odaka", " 髪[かみ]", "カミ:odaka")) in new
    assert _span("odaka", " 月[つき,げつ]", "ツキ:odaka") in new
    assert re.search(r'レッシャ:atamadaka" style="color: #5f5f5f;"><span class="ajt__word_info" pitch="レッシャ:heiban"', new)
    assert new.count("<span") == value.count("<span") + 3
    assert colour(new, tagger) == new


def test_a_migaku_era_class_and_the_learners_own_colour_stay(tagger):
    era = '<span class="ajt__word_info pt-o"> 話[はなし]</span>を<span class="pt-h"> 聞[き]い</span>て'
    assert colour(era, tagger) == era
    own = '<span style="color: rgb(255, 0, 0);">話</span>を<font color="#00ff00">聞い</font>て、<b style="color:blue">先生</b>'
    assert colour(own, tagger) == own
    lit = '<span style="background-color: yellow;">話</span>を聞いて'       # a marker pen is no text colour
    assert colour(lit, tagger).startswith('<span style="background-color: yellow;"><span class="ajt__word_info"')


def test_a_span_never_crosses_a_tag(tagger):
    value = "距離[きょり]を <b>取[と]</b>った。"
    new = colour(value, tagger)
    assert '<b><span class="ajt__word_info" pitch="トル:atamadaka" style="color: red;">取[と]</span></b>' \
           '<span class="ajt__word_info" pitch="トル:atamadaka" style="color: red;">った</span>。' in new
    assert adds_only(value, new)


@pytest.mark.parametrize("value", [
    "試合[しあい]に 勝[か]って、<br>大手[おおて]を 振[ふ]って 帰[かえ]れますね。",
    "試合[しあい] &amp; 駅[えき] &lt;本[ほん]&gt;&nbsp;だ",
    "試合&#91;注&#93;に 勝[か]って",
    "[ナレーション] 本日[ほんじつ]も 星屑[ほしくず]ステーションを",
    "　或[ある] 春[はる]の 日暮[ひぐれ]です。",
    "先生[せんせい]の\r\n話[はなし]を\r\n聞[き]いて",
    "先生[せんせい]の <i>話[はなし]</i>を <b><i>聞[き]</i>い</b>て[sound:line.mp3]",
    "3日[みっか]と 1[いち]と <div>店[みせ]</div>",
    "先生[せんせい]の 話[はなし]を</span> 聞[き]いて<b>",
], ids=["br", "entities", "escaped-bracket", "bracketed-label", "full-width-space", "crlf", "nested",
        "digits", "unbalanced"])
def test_markup_escapes_and_line_ends_come_through_whole(tagger, value):
    new = colour(value, tagger)
    assert adds_only(value, new) and _bare(new) == _bare(value)
    assert new != value, "and the words it knows are coloured"
    assert not re.search(r"\[[^\]]*<", new), "never a span inside a reading"
    assert not re.search(r"&[^;]*<span", new), "nor inside an escape"


def test_the_cards_own_word_wears_the_cards_own_pitch(tagger):
    """Its front and its sentence never disagree: PitchCategories first, then PitchPosition by the reading's morae, then
    the dictionary's."""
    value = "この <b>店[みせ]</b>、すごく"
    inside = lambda own: re.search(r'<b><span class="ajt__word_info"([^>]*)>', colour(value, tagger, own=own)).group(1)
    assert "ミセ:odaka" in inside(own_accent("", "", "みせ")), "an empty PitchPosition: the dictionary's"
    assert 'pitch="ミセ:heiban" style="color: #3366CC;"' in inside(own_accent("heiban", "2", "みせ"))
    assert "color: red;" in inside(own_accent("", "1,2", "みせ"))
    assert "color: red;" in inside(own_accent("頭高,平板", "", "みせ"))
    assert "color: purple;" in inside(own_accent("kifuku", "", "みせ")) and "pitch=" not in inside(
        own_accent("kifuku", "", "みせ")), "where it falls isn't known: AJT's script gets nothing to misread"
    other = colour(value, tagger, own=own_accent("heiban", "", "みせ"))
    assert 'pitch="スゴイ:nakadaka-2"' in other, "only the bold word"


def test_own_accent_reads_every_miners_position():
    assert own_accent("", "0,1", "しあい") == ("heiban", 0)
    assert own_accent("", '<span class="pitch_number">3</span>', "はなし") == ("odaka", 3)
    assert own_accent("", "2", "すごい") == ("nakadaka", 2)
    assert own_accent("", "1", "きょう") == ("atamadaka", 1)
    assert own_accent("", "", "きょう") is None and own_accent("?", "-", "きょう") is None
    assert own_accent("", "2", "") is None, "no reading: its morae can't be counted"


def test_a_word_the_field_reads_another_way_is_left_plain(tagger):
    """The accent belongs to a reading: the dictionary here has 私 as わたくし, 明日 as あす, 店 as みせ; read another way
    they are other words."""
    for value, word in (("私[わたし]は 医者[いしゃ]だ", "私"), ("明日[あした]は 医者[いしゃ]だ", "明日"),
                        ("店[てん]は 医者[いしゃ]だ", "店")):
        new = colour(value, tagger)
        assert f"{word}[" in new and not re.search(r'">\s?' + word, new), new
        assert "イシャ:heiban" in new
    assert colour("店[みせ]は", tagger) != "店[みせ]は" and colour("私[わたくし]は", tagger) != "私[わたくし]は"


def test_a_compound_takes_the_copys_reading_only_where_the_field_says_so(tagger):
    copy = {"三日": {"みっか": "0"}}
    assert 'pitch="ミッカ:heiban"' in colour("あと 三日[みっか]しかない", tagger, copy)
    assert "三日" not in "".join(re.findall(r'">([^<]*)</span>', colour("あと 三日[さんにち]しかない", tagger, copy)))


def test_a_reading_over_more_than_the_word_is_never_cut(tagger):
    value = "先生の話[せんせいのはなし]を 聞[き]いて"            # no space before 話: Anki reads it over the whole run
    new = colour(value, tagger)
    assert new.startswith("先生の話[せんせいのはなし]を") and "キク:heiban" in new


@pytest.mark.parametrize("value", ["", None, "   ", "<br>", "……！？", "♪", "[sound:line.mp3]", "&nbsp;",
                                   "試合[注に 勝[か]って", "試合[<b>しあい</b>]に 勝[か]って",
                                   "<ruby>話<rt>はなし</rt></ruby>を<ruby>聞<rt>き</rt></ruby>いて"])
def test_nothing_to_colour_gives_the_value_back(tagger, value):
    assert colour(value, tagger) == value


def test_adds_only_refuses_any_other_change():
    """The check behind every write into a filled field."""
    before = "この 店[みせ]、" + _ajt("#3366CC", " 試合[しあい]", "シアイ:heiban")
    shop = _span("odaka", " 店[みせ]", "ミセ:odaka")
    after = before.replace(" 店[みせ]", shop)
    assert adds_only(before, after) and adds_only(before, before)
    assert adds_only(after, after.replace("この", _span("heiban", "この", "コノ:heiban"))), "beside an earlier run's"
    for broken in (after.replace("この", "その"), after.replace("[みせ]", "[てん]"), after + " ", after[:-1],
                   after.replace("#3366CC", "red"), after.replace(" 試合", "試合"), "", shop):
        assert not adds_only(before, broken), broken
    assert not adds_only(after, before), "an earlier colour taken off is a change too"


def test_a_value_that_would_not_come_back_whole_is_not_handed_out(tagger, monkeypatch):
    monkeypatch.setattr(sentence_pitch, "adds_only", lambda before, after: False)
    assert colour("先生の話を", tagger) == "先生の話を"
