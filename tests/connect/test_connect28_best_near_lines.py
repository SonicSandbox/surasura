"""CONNECT-28 s3: under *Card sentences: Best*, each other episode of the job's one Anki Miner call is sent a copy of its
subtitle holding only the lines near the ones its words are named on (`runfile.near_lines`).

Anki Miner parses and filters every line of each episode it is handed before it looks for the named words (3.13
phases 1-2): in s2's timed Best mines ~0.9 s an episode, ~9 s of the call for the 10 other episodes' 1-14 words. The
copy keeps every cue within NEAR_S (Anki Miner's longest merged sentence) of a named line and NEAR_ROWS past its
expansion, each as the file writes it, so Anki Miner names, merges and cuts the same lines at the same times: the same
cards (the s3 register's proof: every rendered field and media file of the 4 Best rows, byte for byte). Whenever it
can't be sure, the whole file goes, as before.

Real lines: `ja/library_episode.ass` (a broadcast-style episode: an OP at 0:01, the dialogue from 1:30, two ties of one
start, a Comment, a drawing; BOM) and `zh/night_market.srt` (CRLF), its cues spread over four minutes, a BOM added.
"""
import os
import re

import pytest

from app.connect import anki_miner, fields, lineup, runfile
from tests.connect.fake_anki_miner import LAPIS_EXPORT
from tests.connect.test_kantan_sd6_several_episodes import APP, FILES, _words

RESOURCES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Test Resources")
EPISODE = os.path.join(RESOURCES, "ja", "library_episode.ass")
NIGHT_MARKET = os.path.join(RESOURCES, "zh", "night_market.srt")
_TIMING = re.compile(r"(\d\d):(\d\d):(\d\d),(\d\d\d) --> (\d\d):(\d\d):(\d\d),(\d\d\d)")


def _stamp(ms):
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def _spread_zh(tmp_path, scale=12):
    """night_market.srt as it is (CRLF, its rows), every time × `scale` (its cues ~40 s apart), with a BOM as fansub
    files often have."""
    data = open(NIGHT_MARKET, "rb").read().decode("utf-8")

    def stretch(m):
        g = [int(x) for x in m.groups()]
        a = ((g[0] * 60 + g[1]) * 60 + g[2]) * 1000 + g[3]
        b = ((g[4] * 60 + g[5]) * 60 + g[6]) * 1000 + g[7]
        return f"{_stamp(a * scale)} --> {_stamp(b * scale)}"
    path = tmp_path / "第05集.zh.srt"
    path.write_bytes(b"\xef\xbb\xbf" + _TIMING.sub(stretch, data).encode("utf-8"))
    return str(path)


def _dialogue(path):
    """The Dialogue lines of an .ass as the file writes them (its bytes), in order."""
    return [line for line in open(path, "rb").read().split(b"\n") if line.startswith(b"Dialogue:")]


def _near(cues, at, before=0, after=0):
    """The cues of `cues` [(start, end, …)] a word named at `at` keeps (the rule, written out again for the test)."""
    named = min(range(len(cues)), key=lambda i: abs(cues[i][0] - at))
    s, e = cues[named][0], cues[named][1]
    return {i for i, c in enumerate(cues) if c[1] >= s - runfile.NEAR_S and c[0] <= e + runfile.NEAR_S} | set(
        range(max(0, named - before - runfile.NEAR_ROWS), min(len(cues), named + after + runfile.NEAR_ROWS + 1)))


def test_an_ass_copy_keeps_the_lines_near_a_named_one_byte_for_byte_and_its_header(tmp_path):
    # why: Anki Miner must read the named line, its tie and every line a merge can reach exactly as in the whole file;
    # the OP 90 s away is what it no longer parses
    words = [{"word": "用紙", "line_start": 103.0, "line_expansion": [0, 0]}]
    got = runfile.near_lines(EPISODE, words, str(tmp_path / "near"))
    assert got == str(tmp_path / "near" / "library_episode.ass")
    whole, copy = open(EPISODE, "rb").read(), open(got, "rb").read()
    assert copy.startswith(b"\xef\xbb\xbf[Script Info]"), "its BOM and header as the file writes them"
    head = whole.split(b"[Events]")[0]
    assert copy.split(b"[Events]")[0] == head, "the styles Anki Miner reads (sizes, colours) are the file's"
    kept = _dialogue(got)
    assert kept == [line for line in _dialogue(EPISODE) if not line.startswith(b"Dialogue: 0,0:00:0")], \
        "every line from 1:30 on (within 30 s of 1:43), the OP at 0:01-0:08 left out"
    assert b"Comment:" not in copy, "a Comment is no line to Anki Miner either"
    events = runfile._events(got, "ja")
    tied = [text for start, text in events if abs(start - 103.0) <= runfile.TIE_S]
    assert tied == ["それでしたら{\\c&H00FFFFFF&}こちらの用紙に", "お名前と住所を書いてください。"], \
        "both events of the tie at 1:43, in the file's order: Anki Miner names the same one"


def test_an_ass_copy_for_the_op_keeps_the_op_and_leaves_the_dialogue_out(tmp_path):
    words = [{"word": "空", "line_start": 4.5, "line_expansion": [1, 0]}]
    got = runfile.near_lines(EPISODE, words, str(tmp_path / "near"))
    assert [line[:24] for line in _dialogue(got)] == [b"Dialogue: 0,0:00:01.00,0", b"Dialogue: 0,0:00:04.50,0",
                                                      b"Dialogue: 0,0:01:30.00,0", b"Dialogue: 0,0:01:33.10,0"], \
        "the line, the one its expansion takes (0:01), and NEAR_ROWS more in the file's order (the sign, 1:33)"


def test_the_first_line_writing_a_word_is_kept_so_its_card_keeps_its_place_in_the_episodes_order(tmp_path):
    # why: Anki Miner adds an episode's cards in the order their words first appear in the file it is handed (3.13
    # strict_card_order): cut away, a word's first line moved its card's place and its media files' names (the s3
    # render proof: 3 of 90 notes before this rule). 君 is first sung in the OP at 0:01, its card's line is at 1:43
    words = [{"word": "君", "surface": "君", "line_start": 103.0, "line_expansion": [0, 0]}]
    got = runfile.near_lines(EPISODE, words, str(tmp_path / "near"))
    kept = [line[:24] for line in _dialogue(got)]
    assert kept[0] == b"Dialogue: 0,0:00:01.00,0" and b"Dialogue: 0,0:00:04.50,0" not in kept, \
        "the OP's line that first writes 君, alone (no window around it: no word is named there)"
    assert len(kept) == 1 + len([line for line in _dialogue(EPISODE) if not line.startswith(b"Dialogue: 0,0:00:0")])


_ASS_TIME = re.compile(rb"(\d):(\d\d):(\d\d)\.(\d\d)")


def _spread_ja(tmp_path, scale=3):
    """library_episode.ass as it is (BOM, CRLF, its events), every time × `scale`: its lines further apart."""
    def stretch(m):
        h, mi, se, cs = (int(x) for x in m.groups())
        t = (((h * 60 + mi) * 60 + se) * 100 + cs) * scale
        return b"%d:%02d:%02d.%02d" % (t // 360000, t // 6000 % 60, t // 100 % 60, t % 100)
    path = tmp_path / "第05話.ja.ass"
    path.write_bytes(_ASS_TIME.sub(stretch, open(EPISODE, "rb").read()))
    return str(path)


def test_an_inflected_first_line_of_a_kanji_word_is_kept_too(tmp_path):
    # why: Anki Miner orders an episode's cards by the first line its tokenizer reads each word on, inflected too
    # (3.13 `_apply_strict_card_order`, by `mined_form`): 来る is first read in 今日初めて来たので (1:40 × 3 = 5:00),
    # never written 来る; its card's line is また返しに来ます。 (2:04 × 3 = 6:12) — 72 s on, past the window and the rows
    path = _spread_ja(tmp_path)
    words = [{"word": "来る", "line_start": 612.6, "line_expansion": [0, 0]}]
    got = runfile.near_lines(path, words, str(tmp_path / "near"))
    texts = [t for _s, t in runfile._events(got, "ja")]
    assert "いえ…今日初めて来たので" in texts, "the stem 来's line before the word's own"
    assert "また返しに来ます。" in texts and len(texts) < len(runfile._events(path, "ja"))
    assert "遠い空の向こうまで" not in texts, "a line without the stem still goes"


def test_a_kana_or_chinese_word_keeps_no_more_than_its_own_first_line(tmp_path):
    # why: the stem is a kanji word's alone — a word of kana, or Chinese (no okurigana), keeps what it kept before
    for word in ("どうぞ", "图书"):
        words = [{"word": word, "line_start": 612.6, "line_expansion": [0, 0]}]
        got = runfile.near_lines(_spread_ja(tmp_path), words, str(tmp_path / "near"))
        assert "いえ…今日初めて来たので" not in [t for _s, t in runfile._events(got, "ja")], word


def test_a_word_named_by_its_events_text_keeps_that_event_the_first_holding_it(tmp_path):
    # why: Anki Miner names a line_text by the first line holding it; named on the whole file (no earlier event holds
    # it there), the copy keeps that event and drops none before it that could hold it
    text = "お名前と住所を書いてください。"
    words = [{"word": "住所", "line_text": text, "line_expansion": [0, 0]}]
    got = runfile.near_lines(EPISODE, words, str(tmp_path / "near"))
    events = runfile._events(got, "ja")
    assert [i for i, (_s, t) in enumerate(events) if text in t][:1] == [5]
    assert events[5][0] == 103.0


def test_an_srt_copy_keeps_its_blocks_as_written_crlf_and_bom_and_reads_the_same_cues(tmp_path):
    # why: a Chinese library's subtitles are mostly .srt; the copy must read, cue by cue, as the whole file does
    path = _spread_zh(tmp_path)
    whole = lineup.srt_cues(path, "\n")
    assert len(whole) >= 6 and whole[-1][0] > 120, "the premise: real cues spread past a minute"
    at = whole[3][0]
    words = [{"word": "牛肉面", "line_start": at, "line_expansion": [0, 1]}]
    got = runfile.near_lines(path, words, str(tmp_path / "near"))
    assert got != path
    data = open(got, "rb").read()
    assert data.startswith(b"\xef\xbb\xbf") and b"\r\n" in data and b"\n" not in data.replace(b"\r\n", b"")
    keep = _near(whole, at, 0, 1)
    assert lineup.srt_cues(got, "\n") == [c for i, c in enumerate(whole) if i in keep]
    assert 0 < len(keep) < len(whole)
    blocks = [b.strip(b"\r\n") for b in open(path, "rb").read()[3:].split(b"\r\n\r\n")]
    assert all(block.strip(b"\r\n") in blocks for block in data[3:].split(b"\r\n\r\n") if block.strip()), \
        "each block kept is the file's block, its number, timing and rows as written"


@pytest.mark.parametrize("why,words,path", [
    ("a word naming no line: Anki Miner chooses among the whole episode's lines",
     [{"word": "用紙", "line_start": 103.0}, {"word": "本"}], EPISODE),
    ("a line_text no event writes", [{"word": "本", "line_text": "この本を返します。"}], EPISODE),
    ("every line near a named one: nothing to leave out", [{"word": "本", "line_start": 93.1}],
     os.path.join(RESOURCES, "ja", "tv_captions.ass")),
    ("no words", [], EPISODE),
    ("an .srt's line_text: Anki Miner names it among the whole file's cues",
     [{"word": "牛肉面", "line_text": "我们先点一碗牛肉面，"}], NIGHT_MARKET),
    ("an entry this can't read", [{"word": "用紙", "line_start": 103.0, "line_expansion": 2}], EPISODE),
    ("a time this can't read", [{"word": "用紙", "line_start": "1:43"}], EPISODE),
])
def test_when_unsure_the_whole_subtitle_goes_as_before(tmp_path, why, words, path):
    assert runfile.near_lines(path, words, str(tmp_path / "near")) == path, why
    assert not (tmp_path / "near").exists()


def test_a_webvtt_file_goes_whole(tmp_path):
    # why: only the formats Connect reads cue by cue (.ass / .ssa / .srt) are cut
    vtt = tmp_path / "第05集.zh.vtt"
    vtt.write_bytes(b"WEBVTT\n\n" + open(_spread_zh(tmp_path), "rb").read()[3:].replace(b",", b"."))
    assert runfile.near_lines(str(vtt), [{"word": "牛肉面", "line_start": 132.0}], str(tmp_path / "near")) == str(vtt)
    assert not (tmp_path / "near").exists()


def test_an_srt_that_isnt_utf8_goes_whole(tmp_path):
    # why: Anki Miner decodes another encoding by its own ladder; a copy written by ours could read otherwise
    gbk = tmp_path / "第05集.zh.srt"
    gbk.write_bytes(open(_spread_zh(tmp_path), "rb").read()[3:].decode("utf-8").encode("gb18030"))
    words = [{"word": "牛肉面", "line_start": 132.0}]
    assert runfile.near_lines(str(gbk), words, str(tmp_path / "near")) == str(gbk)


def test_an_ass_event_that_cant_be_read_sends_the_whole_file(tmp_path):
    bad = tmp_path / "bad.ass"
    bad.write_bytes(open(EPISODE, "rb").read().replace(b"Dialogue: 0,0:02:08.00", b"Dialogue: 0,soon"))
    assert runfile.near_lines(str(bad), [{"word": "用紙", "line_start": 103.0}], str(tmp_path / "near")) == str(bad)


def test_an_ass_event_cut_short_sends_the_whole_file(tmp_path):
    # why: an event with fewer fields than its Format (a broken line) is unreadable — never an IndexError in the mine
    bad = tmp_path / "bad.ass"
    bad.write_bytes(open(EPISODE, "rb").read().replace(b"Dialogue: 0,0:02:08.00,0:02:10.00,Default,,0,0,0,,",
                                                       b"Dialogue: 0,0:02:08.00"))
    assert runfile.near_lines(str(bad), [{"word": "用紙", "line_start": 103.0}], str(tmp_path / "near")) == str(bad)


def test_an_ssa_file_is_cut_as_an_ass_is(tmp_path):
    ssa = tmp_path / "library_episode.ssa"
    ssa.write_bytes(open(EPISODE, "rb").read())
    got = runfile.near_lines(str(ssa), [{"word": "空", "line_start": 4.5}], str(tmp_path / "near"))
    assert got == str(tmp_path / "near" / "library_episode.ssa") and len(_dialogue(got)) < len(_dialogue(EPISODE))


def test_an_srt_without_a_bom_and_with_lf_rows_stays_so(tmp_path):
    # why: the copy is the file's own bytes: no BOM added where it had none, LF kept LF
    lf = tmp_path / "第05集.zh.srt"
    lf.write_bytes(open(_spread_zh(tmp_path), "rb").read()[3:].replace(b"\r\n", b"\n"))
    got = runfile.near_lines(str(lf), [{"word": "牛肉面", "line_start": 132.0}], str(tmp_path / "near"))
    data = open(got, "rb").read()
    assert got != str(lf) and not data.startswith(b"\xef\xbb\xbf") and b"\r" not in data and data.split(b"\n")[0].isdigit()


def test_a_copy_never_goes_over_its_own_subtitle(tmp_path):
    # why: a near folder that is the subtitle's own would replace the learner's file: it goes whole instead
    path = _spread_zh(tmp_path)
    before = open(path, "rb").read()
    assert runfile.near_lines(path, [{"word": "牛肉面", "line_start": 132.0}], str(tmp_path)) == path
    assert open(path, "rb").read() == before


@pytest.fixture
def best_call(tmp_path, fake_miner, monkeypatch):
    """mine_batch of episode 01's own words with another episode's borrowed words in the same call (Best's `more`)."""
    monkeypatch.setattr(anki_miner, "POLL_S", 0.05)
    videos = {name: tmp_path / name for name in ("第01話.mkv", "第05話.mkv")}
    for video in videos.values():
        video.write_bytes(b"\x1aE\xdf\xa3")          # the stand-in never opens it

    def run(lang, source, theirs, job):
        here = FILES[lang][0]
        words = _words(here, lang, 2)
        more = [{"video": str(videos["第05話.mkv"]), "subtitle": source, "words": theirs, "subtitle_offset": 0.0,
                 "show": "図書館の午後", "place": (1, 5)}]
        done = anki_miner.mine_batch(fake_miner.path, lang, job, str(videos["第01話.mkv"]), here, words,
                                     fields.from_export(LAPIS_EXPORT), "Surasura", str(tmp_path / "runs" / job),
                                     "http://127.0.0.1:9", more=more)
        return done, words
    return run


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_best_sends_another_episode_its_near_copy_named_as_the_whole_file_names_it(best_call, fake_miner, tmp_path,
                                                                                   monkeypatch, lang):
    # why: the copy changes what Anki Miner reads, never which line a word is named on or what it makes: the run
    # file's words and every outcome are those of the whole file's call; the episode's own subtitle is never cut
    fake_miner.plan(app=APP, features=["word-from-line"], ties=True)
    source = EPISODE if lang == "ja" else _spread_zh(tmp_path)
    theirs = [w for w in _words(source, lang, 60) if w.get("line_start") is not None][:3]
    assert theirs, "the premise: real words picked from the episode's lines"
    done, words = best_call(lang, source, theirs, "job-near")
    monkeypatch.setattr(runfile, "near_lines", lambda subtitle, *_rest, **_kw: subtitle)
    whole, _ = best_call(lang, source, theirs, "job-whole")
    near, sent_whole = fake_miner.run_files()
    assert near["episodes"][0]["subtitle_file"] == sent_whole["episodes"][0]["subtitle_file"], "its own: whole"
    copy = near["episodes"][1]["subtitle_file"]
    assert copy == str(tmp_path / "runs" / "job-near" / "near" / "job-near-1-s1" / os.path.basename(source))
    assert sent_whole["episodes"][1]["subtitle_file"] == os.path.abspath(source)
    assert os.path.getsize(copy) < os.path.getsize(source)
    assert near["episodes"][1]["words"] == sent_whole["episodes"][1]["words"], "named on the whole file"
    assert [(o["word"], o["outcome"]) for o in done["outcomes"]] == \
        [(o["word"], o["outcome"]) for o in whole["outcomes"]]
    assert [o["outcome"] for o in done["outcomes"]] == ["made"] * (len(words) + len(theirs))
