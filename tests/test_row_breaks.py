"""A row break cuts the Japanese tagger's reading (analyzer § A row break; KOTOBA-ROWBREAK, ENGINE 68 / SCHEMA 43).

MeCab skips an ASCII space or tab and reads on as if the text were glued, so a caption's two rows — which
`_join_lines` joins with a space — were read across the break: ケン␣君の番だ took 君 as the suffix クン, 準備はできた␣さあ
read さ + あ. The tagger now cuts at a space before kanji, katakana, でも or a cry and sets each piece against the
glued read with five rules and a guard; before any other start the line reads glued, as before. Each rule below has a
line it decides, so a mutant of any branch fails here. The transcript splitter keeps the glued read, and Chinese
never reaches the tagger.

The lines are written for these tests in the shapes the rule was measured on (the measured lines stay in the local
parsing suite); the whole flow reads a two-row caption from an .srt and the TV captions in Test Resources.
"""
import os

import pytest

from app import analyzer


@pytest.fixture(autouse=True)
def _sanitized():
    analyzer.SANITIZE_JA = True         # as every Japanese run sets it (conftest restores the global)


@pytest.fixture(scope="module")
def tagger():
    return analyzer.Tagger()


def _shown(nodes):
    return " | ".join(f"{n.surface}[{n.feature.lemma},{n.feature.pron}]" for n in nodes)


def _built(tagger, line):
    return _shown(tagger(line))


def _glued(tagger, line):
    """The line as MeCab reads it across its spaces — every line's reading before 3.0.27."""
    return _shown(tagger._read(line))


# Lines the glued read got wrong and the row break reads right: (line, in the built read, in the glued read).
FIXED = [
    ("ケン 君の番だ", "君[君-代名詞,キミ]", "[君,クン]"),                       # a kanji row: 君 the pronoun, not a name's suffix
    ("ケン\t君の番だ", "君[君-代名詞,キミ]", "[君,クン]"),                      # a tab is a row break too
    ("疲れたよ でも行く", "で[で,デ] | も[も,モ]", "で[だ,デ]"),                 # でも starts a row: never だ
    ("準備はできた さあ行こう", "さあ[さあ,", "[さ,サー]"),                        # a cry starts a row: never the particle さ
    ("そうか 君が犯人か", "そう[そう,ソー] | か[か,カ]", "爽果"),                  # final: no 爽果 put back
    ("おいおい 本気か", "おい[おい,オイ] | おい[おい,オイ]", "追い追い"),          # final: cries only
]


@pytest.mark.parametrize("line, built, glued", FIXED)
def test_a_row_break_before_kanji_a_cry_or_demo_fixes_the_glued_misreading(tagger, line, built, glued):
    # Why: each was read across the row break as one run (君 クン, だ + も, さ + あ, 爽果, 追い追い).
    assert built in _built(tagger, line)
    assert glued in _glued(tagger, line)
    assert glued not in _built(tagger, line)


# One line per rule, each read right today and by the rule — and wrong once that rule is gone (the mutants' lines).
KEPT = [
    ("その点で 私は賛成だ", "で[で,デ]"),                                         # the last word keeps the glued reading
    ("こっちよ おいで。", "お[御,オ] | いで[出でる,イデ]"),                         # edge: おい + で crosses the glued お + いで
    ("大丈夫だよ おいで。", "お[御,オ] | いで[出でる,イデ]"),
    ("もちろん 金は返す。", "金[金,カネ]"),                                        # first: never the name キン
    ("おお 山田", "山田[ヤマダ,ヤマダ]"),                                          # first: one kanji only — 山田 stays a name
    ("あと 2 杯だ", "杯[杯,バイ]"),                                                # count: never 杯 サカズキ
    ("10 時に会おう", "時[時,ジ]"),                                                # count: never 時 トキ
    ("犯人を 探しに行こう。", "探し[探す,サガシ]"),                                # verb: never the noun 探し
    ("あいつを 助けに行く", "助け[助ける,タスケ]"),
    ("我々は 十分 戦った。", "十分[十分,ジューブン]"),                             # the guard: never 十 + 分
    ("君たち２人とも 席に着け", "とも[共,トモ]"),                                  # the guard: never と + も
    ("あの時 死にかけた", "死に[死ぬ,シニ]"),                                      # the guard: never 死 + に
    ("だな 急ごう", "だ[だ,ダ] | な[な,ナ]"),                                       # final: never 棚
    ("そうかな 本当に", "か[か,カ] | な[な,ナ]"),                                   # final: never 仮名
    ("よせよ 馬鹿", "よせ[止す,ヨセ] | よ[よ,ヨ]"),                                 # final: never 寄せる
]


@pytest.mark.parametrize("line, built", KEPT)
def test_each_rule_keeps_its_line_right_across_the_row_break(tagger, line, built):
    # Why: the cut alone gets these wrong (おい + で, キン, サカズキ, 探し, 十 + 分, 棚): each rule is what keeps them.
    assert built in _built(tagger, line)


@pytest.mark.parametrize("line", [
    "これ なんてどう？",            # a hiragana row that is no cry and no でも: read glued (never 何 + って)
    "駅 まで送るよ",                # まで stays one particle
    "焦るな　階段",                 # a full-width space: MeCab's own cut, untouched
    "焦るな",                       # no space at all
    "",
    " ",
    "\t \t",
    "  ケン",                       # spaces before the line's first word: nothing to cut
    "ケン  ",                       # and after its last
])
def test_lines_with_nothing_to_cut_read_exactly_as_the_glued_read(tagger, line):
    # Why: the rule cuts only before kanji, katakana, でも or a cry, between two words; the empty and
    # space-only lines must not fail, and their spaces stay where the glued read puts them.
    def read(nodes):
        return [(n.white_space, n.surface, n.feature.lemma, n.feature.pron) for n in nodes]
    assert read(tagger(line)) == read(tagger._read(line))


@pytest.mark.parametrize("line", [l for l, *_rest in FIXED] + [l for l, _b in KEPT] + ["ケン   君の番だ", "ケン \t 君の番だ"])
def test_the_cut_read_keeps_every_character_and_space_of_the_line(tagger, line):
    # Why: callers find each word's place by its surface and its white_space; a cut moves the spaces before a
    # piece into its first word's white_space, so the line reads back whole, as the glued read gives it.
    def joined(nodes):
        return "".join(n.white_space + n.surface for n in nodes)
    assert joined(tagger(line)) == line == joined(tagger._read(line))


def test_a_cry_whose_glued_word_starts_with_it_still_cuts(tagger):
    # Why: edge holds a cut back only when a glued word starts *inside* the cry and runs past it (お + いで); a glued
    # word starting where the cry starts doesn't hold it, so うんと read alone stays the adverb, not the glued filler.
    nodes = tagger("あの子達に うんと わがままを")
    assert [(n.surface, n.feature.pos1) for n in nodes if n.surface == "うんと"] == [("うんと", "副詞")]


def test_spaces_before_a_line_s_first_word_read_the_line_once(tagger, monkeypatch):
    # Why: a run at the line's start is no row break (nothing before it), so the line is read glued, once — never
    # cut there and read again piece by piece.
    reads = []
    real = tagger._read
    monkeypatch.setattr(tagger, "_read", lambda *a: reads.append(a[0]) or real(*a))
    assert _shown(tagger(" 君の番だ")) == _shown(real(" 君の番だ"))
    assert reads == [" 君の番だ"]


def test_a_tagger_made_for_glued_reads_never_cuts(tagger):
    # Why: the transcript splitter's tagger (`_grammar_ends`) reads glued, so a row break never moves a transcript's
    # sentence ends (cut, ます read alone made 思っており｜ます).
    glued = analyzer.Tagger(row_breaks=False)
    assert _shown(glued("ケン 君の番だ")) == _glued(tagger, "ケン 君の番だ")
    analyzer._grammar_ends("今日はここまでにしたいと思っており ますえっと次回もよろしく")
    assert analyzer._TRANSCRIPT_TAGGER[0]._row_breaks is False


def test_a_two_row_caption_counts_the_word_the_rows_say(tmp_path):
    # Why: the whole flow — the .srt reader joins a caption's rows with a space (_join_lines), the tokenizer reads
    # it: the second row's 君 is the pronoun キミ, as Generate now counts it.
    path = tmp_path / "ep01.ja.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:03,000\nケン\n君の番だ\n", encoding="utf-8")
    text = analyzer.extract_text(str(path), "ja")
    assert "ケン 君の番だ" in text
    tokens = analyzer.JapaneseTokenizer().tokenize(text)
    assert ("君", "キミ") in [(lemma, reading) for lemma, reading, *_rest in tokens]


def test_a_row_break_inside_a_katakana_word_joins_its_rows(tmp_path):
    # Why: KOTOBA-31 (decision SPACE-CUTS amended 2026-12-13): a subtitler broke ギブアンドテイク 'give and take' over
    # two rows (ギブアンド / テイクだ); joined with a space, MeCab read ギブ + アンド + テーク, and Connect made three
    # cards of one line. Two katakana rows now join with no space, so the one word is counted.
    path = tmp_path / "ep09.ja.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:03,000\nギブアンド\nテイクだ\n", encoding="utf-8")
    text = analyzer.extract_text(str(path), "ja")
    assert "ギブアンドテイクだ" in text
    lemmas = [lemma for lemma, *_rest in analyzer.JapaneseTokenizer().tokenize(text)]
    assert "ギブアンドテイク" in lemmas and not {"ギブ", "アンド", "テーク"} & set(lemmas)


@pytest.mark.parametrize("rows, joined", [
    (["ギブアンド", "テイクだ"], "ギブアンドテイクだ"),          # katakana | katakana: one word on two rows
    (["本日のおすすめはコーヒー", "ゼリーです"], "本日のおすすめはコーヒーゼリーです"),   # a stretch mark ends the row: still katakana
    (["ｷﾞﾌﾞｱﾝﾄﾞ", "ﾃｲｸだ"], "ｷﾞﾌﾞｱﾝﾄﾞﾃｲｸだ"),            # half-width katakana, as the tagger reads it
    (["すげー", "ハンバーグだな"], "すげー ハンバーグだな"),    # hiragana before the stretch: the space stays
    (["ケン", "君の番だ"], "ケン 君の番だ"),                  # katakana | kanji: the row break cuts, as before
    (["準備はできた", "ノートを出して"], "準備はできた ノートを出して"),   # hiragana | katakana: as before
])
def test_only_two_katakana_rows_join_with_no_space(rows, joined):
    # Why: the join is katakana | katakana only — every other row break keeps its one space (and SPACE-CUTS' cut).
    assert analyzer._join_lines(rows, "ja") == joined


def test_tv_captions_read_whole_with_their_row_breaks(ja_resources_dir):
    # Why: real TV captions (rows joined by spaces) through the reader and the tokenizer: every caption's text is
    # kept and nothing fails on its row breaks.
    text = analyzer.extract_text(os.path.join(ja_resources_dir, "tv_captions.ass"), "ja")
    tagger = analyzer.Tagger()
    spaced = [line for line in text.split("\n") if " " in line.strip()]
    assert spaced
    for line in spaced:
        nodes = tagger(line)
        # MeCab drops a line's trailing spaces in either read (as before); every other character is kept
        assert "".join(n.white_space + n.surface for n in nodes) == line.rstrip(" \t") == "".join(
            n.white_space + n.surface for n in tagger._read(line))


def test_a_cut_lines_spans_made_from_its_pieces_read_as_its_own_scan(ja_resources_dir, monkeypatch):
    # Why: a cut line's spans are put together from its pieces' (each read's spans found once) instead of scanning the
    # whole line again; that must give the very words the line's own scan gives — here with characters the tagger reads
    # in another form (half-width katakana, ㍿, a stretched vowel, full-width digits) on either side of a cut, and the
    # TV captions' real lines. The scan is forced by making the pieces' spans unavailable.
    text = analyzer.extract_text(os.path.join(ja_resources_dir, "tv_captions.ass"), "ja")
    lines = ["ｹﾝ 君の番だ", "すごーい 本当に ｷﾐが", "㍿の 社長だ でも", "２杯 飲んだ 焦るな 階段", "おいで ねえ 待てよ"]
    lines += [line for line in text.split("\n") if " " in line.strip()]
    made = []
    real = analyzer._pieces_spans

    def counted(pieces):
        spans = real(pieces)
        made.append(spans is not None)
        return spans
    key = lambda nodes: [(n.surface, tuple(n.feature), n.is_unk, n.white_space) for n in nodes]
    tagger = analyzer.Tagger()
    monkeypatch.setattr(analyzer, "_pieces_spans", counted)
    built = [key(tagger(line)) for line in lines]
    assert any(made)                    # the pieces' spans were used, not only the scan
    monkeypatch.setattr(analyzer, "_pieces_spans", lambda pieces: None)
    assert built == [key(tagger(line)) for line in lines]


def test_chinese_never_reaches_the_row_break(zh_resources_dir, monkeypatch):
    # Why: the rule is the Japanese tagger's; a Chinese line with spaces (a creator's captions) is cut by jieba alone.
    def boom(*_args):
        raise AssertionError("a Chinese line reached the Japanese row break")
    monkeypatch.setattr(analyzer, "_row_break_read", boom)
    path = os.path.join(zh_resources_dir, "sentences", "creator_captions_transcript.txt")
    text = analyzer.extract_text(path, "zh")
    assert " " in text or "\n" in text
    assert analyzer.ChineseTokenizer().tokenize(text)
