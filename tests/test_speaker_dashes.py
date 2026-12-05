"""Two speakers in one subtitle cue, every line opening with a dash (SENTENCES-1, ENGINE 59; analyzer.close_caption).

A streaming subtitle writes two people's lines in one cue — -（店員）いらっしゃいませ / -（客）二人です — and read as one
cue they were one sentence. When EVERY line of a cue opens with a dialogue dash (-, ‐, －) each line is closed as a cue
of its own; a lone dash, or a dash on a later line alone, reads as before. Connect's cue reader (app/cues.py) closes
the same text the same way, so its sentences stay a Generate's, and keeps the cue whole (its text is Anki Miner's line).

sentences/two_speakers.ja.srt / sentences/two_speakers.zh.srt are written for these tests in the shape streaming subtitles take.
"""
import os

import pytest

from app import analyzer, cues


@pytest.fixture(autouse=True)
def _sanitized():
    analyzer.SANITIZE_JA = True         # as every Japanese run sets it (conftest restores the global)


def _generate(path, language):
    tokenizer = analyzer.JapaneseTokenizer() if language == "ja" else analyzer.ChineseTokenizer()
    return [s for s, _t in tokenizer.tokenize_sentences(analyzer.extract_text(str(path), language, {}))]


def _connect(path, language):
    """The sentences Connect's words carry, in order, each once (cues.tokens over cues.read)."""
    out = []
    for token in cues.tokens(cues.read(str(path), language), language):
        if not out or out[-1] != token.sentence:
            out.append(token.sentence)
    return out


def test_each_speakers_line_is_a_sentence_of_its_own(ja_resources_dir):
    assert _generate(os.path.join(ja_resources_dir, "sentences", "two_speakers.ja.srt"), "ja") == [
        "いらっしゃいませ。", "二人です。", "こちらへどうぞ。", "じゃあこれを。", "かしこまりました。",
        "すみません、", "はい。", "お水をもう一杯。"]


def test_a_lone_dash_and_a_dash_on_a_later_line_alone_read_as_before(ja_resources_dir):
    # cue 4 is a lone "-" (no words); cue 6 dashes only its second line: one sentence, as before
    sentences = _generate(os.path.join(ja_resources_dir, "sentences", "two_speakers.ja.srt"), "ja")
    assert "お水をもう一杯。" in sentences and "-" not in "".join(sentences)


def test_a_line_that_runs_on_still_ends_at_the_next_speaker():
    assert analyzer.close_caption([("すみません、 はい", ["すみません、", "はい"])]) == "すみません、\nはい。"
    assert analyzer.close_caption([("じゃあ これを", None)]) == "じゃあ これを。"       # no speakers: as before


def test_the_dash_test_needs_every_line_and_reads_past_markup():
    assert analyzer.speaker_lines(["-（客）二人です", "{\\an8}<i>－（店員）はい</i>"])
    assert not analyzer.speaker_lines(["-"])
    assert not analyzer.speaker_lines(["お水を", "-もう一杯"])
    assert not analyzer.speaker_lines(["―行くぞ", "―待って"])           # ― is a line running on, never a speaker


def test_chinese_two_speakers_split_the_same_way(zh_resources_dir):
    assert _generate(os.path.join(zh_resources_dir, "sentences", "two_speakers.zh.srt"), "zh") == [
        "走吧。", "等一下。", "我还没准备好。", "你去哪儿。", "回家。"]


@pytest.mark.parametrize("language,name", [("ja", "two_speakers.ja.srt"), ("zh", "two_speakers.zh.srt")])
def test_connects_sentences_are_a_generates(language, name, test_resources_dir):
    path = os.path.join(test_resources_dir, language, "sentences", name)
    assert _connect(path, language) == _generate(path, language)


def test_the_cue_stays_whole_its_text_anki_miners_line(ja_resources_dir):
    read = cues.read(os.path.join(ja_resources_dir, "sentences", "two_speakers.ja.srt"), "ja")
    assert read[0].text == "いらっしゃいませ 二人です" and read[0].speakers == ["いらっしゃいませ", "二人です"]
    assert read[1].speakers is None


def test_an_ass_events_two_dashed_lines_split_in_a_generate_and_in_connect(tmp_path):
    path = tmp_path / "two.ja.ass"
    path.write_text("[Script Info]\nScriptType: v4.00+\n\n[Events]\n"
                    "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                    "Dialogue: 0,0:00:01.00,0:00:02.50,Default,,0,0,0,,-（店員）いらっしゃいませ\\N-（客）二人です\n"
                    "Dialogue: 0,0:00:03.00,0:00:04.00,Default,,0,0,0,,こちらへどうぞ\n", encoding="utf-8")
    assert _generate(path, "ja") == ["いらっしゃいませ。", "二人です。", "こちらへどうぞ。"]
    assert _connect(path, "ja") == _generate(path, "ja")


def test_a_second_cue_whose_first_speaker_runs_on_starts_at_its_own_line():
    # Two cues of one caption (cues._text): the second cue's start is where its first speaker's line sits in the
    # closed text — found again after its arrow is taken off, never left at the first cue's start (Connect times the
    # pieces by these offsets).
    read = cues.Cues([cues.Cue(0, 1000, 2500, "こちらへどうぞ", 0, False, True),
                      cues.Cue(1, 1000, 2500, "窓際の席が→ 空いてますよ", 0, False, True, None,
                               ["窓際の席が→", "空いてますよ"])])
    text, starts = cues._text(read, "ja")
    assert starts == [(0, 0), (text.index("窓際の席が"), 1)]
