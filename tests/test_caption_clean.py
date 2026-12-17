"""The TV-caption cleaner (app/caption_clean.py, P1.3 row 1.3.2; ✅ G1.3-11): a broadcast .ass's reading rows dropped,
the rows of one caption joined, the arrows taken off — and the copy a job reads written where the job reads it, so the
pick and Anki Miner see the same lines.

`ja/tv_captions.ass` is broadcast-style: a reading row in small type by override (もんばん) and by style (ちょうろう), a
caption cut into two rows (《門番は城への侵入者を / 厳しく取り調べた》), two speakers at one time in two colours, an
arrow, a small-type row that isn't a reading (ＮＨＫ), and small type that is no half-size row (\\fs40).
"""
import os

import pytest

from app import analyzer, caption_clean, cues

RESOURCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Test Resources", "ja")
TV = os.path.join(RESOURCES, "tv_captions.ass")


@pytest.fixture
def copy(tmp_path):
    return caption_clean.copy_for(TV, str(tmp_path / "runs" / "job-1"))


def _texts(path):
    return [c.text for c in cues.read(path, "ja")]


def test_reading_rows_go_by_override_and_by_style(copy):
    texts = _texts(copy)
    assert not any(t in ("もんばん", "ちょうろう") for t in texts)
    assert "もんばん" not in _texts(TV)                  # the original reads the same: cleaned as a Generate reads it
    assert "もんばん" in open(TV, encoding="utf-8").read()      # and is never changed on disk


def test_the_rows_of_one_caption_are_one_line_and_two_speakers_stay_two(copy):
    read = cues.read(copy, "ja")
    texts = [c.text for c in read]
    assert "《門番は城への侵入者を 厳しく取り調べた》" in texts
    assert "え…お父様を？" in texts and "うむ。" in texts       # one time, two colours: two people
    joined = next(c for c in read if c.text.startswith("《門番"))
    assert (joined.start, joined.end) == (5100, 8400)


def test_an_arrow_is_taken_off_and_the_line_still_runs_on(copy):
    texts = _texts(copy)
    assert "長老の話によれば" in texts and not any("➡" in t for t in texts)
    assert "長老の話によれば➡" in _texts(TV)          # read as a Generate reads it: the arrow says it runs on
    # the sentence still runs into the next line (an unfinished line), so the card holds both
    from app.connect import pick
    read = cues.read(copy, "ja")
    at = next(c.index for c in read if c.text == "長老の話によれば")
    assert pick.line_expansion(read, at) == [0, 1]


def test_what_isnt_a_reading_row_stays(copy):
    texts = _texts(copy)
    assert "いってきます！" in texts                            # \fs40 is a font size, not a half-size row
    raw = open(copy, encoding="utf-8").read()
    assert "ＮＨＫ" in raw                                      # small, but no kana: no reading


def test_the_copy_is_utf8_without_a_bom_and_keeps_everything_else(copy):
    raw = open(copy, "rb").read()
    assert not raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8")
    original = open(TV, encoding="utf-8").read().replace("\r\n", "\n")
    for line in original.split("\n"):
        if not line.startswith("Dialogue:"):
            assert line in text                                 # headers, styles, the format line: as they were


def test_a_generate_reads_tv_captions_through_the_cleaner_so_the_list_and_the_pick_agree(copy):
    # ENGINE_REVISION 31 / SCHEMA_VERSION 20 (P1.3-1 a): the reading rows are no words in the list either; an arrow
    # still says its row runs on, so that row is never closed as a sentence of its own
    read = analyzer.parse_ass(TV, "ja")
    assert "もんばん" not in read and "ちょうろう" not in read
    assert "門番は城への侵入者を 厳しく取り調べた" in read
    assert "長老の話によれば この村には" in read and "によれば。" not in read
    # the lines and times the pick reads (the original) are the lines and times Anki Miner reads (the copy)
    assert [(c.start, c.end) for c in cues.read(TV, "ja")] == [(c.start, c.end) for c in cues.read(copy, "ja")]


def test_an_srt_is_read_where_it_is(tmp_path):
    srt = os.path.join(RESOURCES, "phrases_sample.srt")
    assert caption_clean.copy_for(srt, str(tmp_path)) == srt
    assert os.listdir(tmp_path) == []


@pytest.mark.parametrize("content", ["", "[Script Info]\nTitle: x\n", "[Events]\nDialogue: broken"])
def test_a_file_with_no_events_comes_back_as_it_was(content):
    assert caption_clean.clean(content) == content


def test_a_copy_never_overwrites_its_own_subtitle(tmp_path):
    path = tmp_path / "ep.ass"
    path.write_text(open(TV, encoding="utf-8").read(), encoding="utf-8")
    with pytest.raises(ValueError):
        caption_clean.copy_for(str(path), str(tmp_path))


# --- the cleaned copy's replace (Kantan-SD 7: the run file's helper, `runfile.replace_held`) --------------------------
@pytest.mark.skipif(os.name != "nt", reason="only Windows refuses a replace onto a file held open")
def test_a_cleaned_copy_another_program_is_reading_is_written_once_it_lets_go(tmp_path, monkeypatch):
    # why: the copy is written again at every pick of the episode, seconds after the last; a virus check still reading
    # it made the replace fail at once ([WinError 32]) and the pick with it — the run file's same exposure
    from app.connect import runfile
    folder = str(tmp_path / "runs" / "9")
    dest = caption_clean.copy_for(TV, folder)
    reader, waits = open(dest, "rb"), []

    def wait(seconds):
        waits.append(seconds)
        if len(waits) == 2:
            reader.close()
    monkeypatch.setattr(runfile.time, "sleep", wait)
    try:
        assert caption_clean.copy_for(TV, folder) == dest
    finally:
        reader.close()
    assert waits == list(runfile.REPLACE_BACKOFF[:2])
    assert os.listdir(folder) == [os.path.basename(TV)], "no temp file left"
    assert open(dest, encoding="utf-8").read() == caption_clean.clean(caption_clean.read_text(TV, "ja"))


def test_a_cleaned_copy_held_for_good_is_an_error_with_the_last_copy_whole_and_no_temp_left(tmp_path, monkeypatch):
    # why: a wait without an end would hang Connect's one mining thread; the pick's own handling takes over
    from app.connect import runfile
    folder = str(tmp_path / "runs" / "9")
    dest = caption_clean.copy_for(TV, folder)
    before, calls = open(dest, "rb").read(), []

    def held(src, dst):
        calls.append(dst)
        raise PermissionError(13, "The process cannot access the file because it is being used by another process")
    monkeypatch.setattr(runfile.os, "replace", held)
    monkeypatch.setattr(runfile.time, "sleep", lambda s: None)
    with pytest.raises(PermissionError):
        caption_clean.copy_for(TV, folder)
    assert len(calls) == len(runfile.REPLACE_BACKOFF) + 1
    assert open(dest, "rb").read() == before and os.listdir(folder) == [os.path.basename(TV)]


# --- fansub ruby: each reading an event of its own in a small style (KOTOBA-32 find 4) ------------------------------
# A SubsPlease .ja.ass (Mushoku Tensei S2 13–24) cuts each line into one event per word or kanji at one time and draws
# a kanji's reading as a separate event of that time in a small style named "Furigana" (27 vs the dialogue's 78), with
# no \fscx / \fscy — read as dialogue, 空洞くうどう gave the list くう and どう. `ja/furigana_events.ja.ass` is that
# shape: readings after and before their kanji, two rows, an inline \fs, an opening's own furigana style, a reading
# one centisecond off its kanji, a word in two pieces (魔法 + 陣) with one piece out of the file's x order, and what
# stays: a smaller dialogue line under a bigger one (0.75 of it), a small note alone on screen.
FURIGANA = os.path.join(RESOURCES, "furigana_events.ja.ass")


def _lines(path):
    return [c.text.replace(" ", "") for c in cues.read(path, "ja")]


def test_fansub_ruby_events_are_no_lines_and_the_kanji_line_reads_whole():
    lines = _lines(FURIGANA)
    assert "《森の奥に洞窟がある》" in lines            # its reading after its kanji; the row whole, 《 with it
    assert "私は　まだ諦めない" in lines                           # わたし before 私 in the file
    assert "僕の剣を返せ" in lines                                # two rows of one caption, in the file's order
    assert "今日は　いい天気だね" in lines                         # an inline \fs26 reading in the dialogue's style
    assert "空を越えて" in lines                                  # the opening's own furigana style
    assert "夢を　見た" in lines                                  # a reading one centisecond off: its style's name
    assert "魔法陣を描け" in lines                                # one row's pieces in x order (を after 描 in the file)
    for reading in ("もり", "おく", "どうくつ", "わたし", "あきら", "ぼく", "けん", "かえ", "きょう", "てんき", "そら",
                    "ゆめ", "まほう", "じん"):
        assert not any(reading in line for line in lines), reading


def test_small_kana_lines_that_are_no_readings_stay():
    lines = _lines(FURIGANA)
    assert any(line.endswith("いただきます") for line in lines)    # under a bigger Chinese line: 54 / 72 is no reading
    assert "つづく" in lines                  # small type alone on screen: nothing to be a reading of
    assert "よし　行こう" in lines


def test_a_generate_reads_no_fansub_ruby_as_words():
    # ENGINE_REVISION 71 / SCHEMA_VERSION 45: the list never counts a reading's kana again (くう from 空洞くうどう)
    read = analyzer.parse_ass(FURIGANA, "ja").replace(" ", "")
    assert "森の奥に洞窟がある" in read and "わたし" not in read and "どうくつ" not in read
    raw = analyzer.parse_ass(FURIGANA, "ja")
    assert "魔法陣を描け" in raw and "僕の 剣を返せ" in raw    # one row reads as one text: 魔法陣 is no 魔法 + 陣


def test_pieces_side_by_side_stay_apart_in_a_file_without_fansub_ruby(tmp_path):
    # why: two people shouting at once are drawn side by side on one row (ビー様ー！ · 最高～！, a real broadcast file);
    # only a file set in fansub ruby reads a row's pieces as one text
    content = open(FURIGANA, encoding="utf-8").read()
    head = content[:content.index("[Events]")]
    path = tmp_path / "side_by_side.ja.ass"
    path.write_text(head + "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                    "Dialogue: 0,0:00:01.00,0:00:03.00,Jpn,,0,0,0,,{\\pos(140,840)}ビー様ー！\n"
                    "Dialogue: 0,0:00:01.00,0:00:03.00,Jpn,,0,0,0,,{\\pos(520,840)}最高～！\n", encoding="utf-8")
    assert [c.text for c in cues.read(str(path), "ja")] == ["ビー様ー！ 最高～！"]


@pytest.mark.parametrize("rows", [("え", "何でそうなるの"), ("ねえ　聞いて", "えっと　その")])
def test_kana_rows_stay_in_a_file_that_names_no_type_size(rows):
    # why: with no [V4+ Styles] section every event's size is unknown (0) — it is never "half of" another, so え and
    # えっと　その stay lines (both were dropped)
    content = ("[Script Info]\nScriptType: v4.00+\n\n[Events]\n"
               "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
               + "".join(f"Dialogue: 0,0:00:02.00,0:00:04.50,Default,,0,0,0,,{row}\n" for row in rows))
    assert all(row in caption_clean.clean(content) for row in rows)
