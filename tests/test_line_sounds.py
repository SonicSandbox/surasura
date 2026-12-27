"""LINE-SOUND: the sounds kept for the journey's ▶ and where a line is said in one (`app/line_sounds.py`).

What a wrong answer would cost: a line cut before its last word or playing the next one, a sound of another video, the
disk filling past 5 GB, a sound of what the learner studies NOW thrown out for a newer one, *Remove* leaving gigabytes.
The captions are YouTube's shapes: a person's lines, and the automatic ones' word times (rolling). No network."""
import json
import os

import pytest

from app import line_sounds as ls
from modules.youtube_downloader import downloader as core

VIDEO, OTHER, THIRD = "dQw4w9WgXcQ", "aB3_-xYz012", "Zz9Yy8Xx7Ww"

JA_PERSON = ("WEBVTT\r\nKind: captions\r\nLanguage: ja\r\n\r\n00:00:01.700 --> 00:00:03.400\r\n今日は秋葉原に来ています。\r\n\r\n"
             "00:00:03.480 --> 00:00:05.900\r\n新しいお店ができたので、\r\n\r\n00:00:05.950 --> 00:00:07.300\r\n見に行きましょう。\r\n\r\n"
             "00:00:09.900 --> 00:00:11.250\r\nすごく楽しみです。\r\n")
ZH_PERSON = ("WEBVTT\n\n00:00:00.840 --> 00:00:02.610\n大家好，\n\n00:00:02.700 --> 00:00:04.990\n今天我们去北京的胡同。\n\n"
             "00:00:05.450 --> 00:00:07.000\n这里有很多好吃的。\n")
# rolling: each line comes with its words' times, then once more plain (the reader drops the copy)
JA_AUTO = ("WEBVTT\nKind: captions\nLanguage: ja\n\n00:00:01.200 --> 00:00:05.990 align:start position:0%\n \n"
           "今日は<00:00:01.900><c>秋葉原に</c><00:00:02.800><c>来ています。</c><00:00:04.100><c>新しい</c>\n\n"
           "00:00:05.990 --> 00:00:06.000 align:start position:0%\n今日は秋葉原に来ています。新しい\n \n\n"
           "00:00:06.000 --> 00:00:14.000 align:start position:0%\n今日は秋葉原に来ています。新しい\n"
           "お店が<00:00:06.700><c>できました。</c>\n")


def _transcript(folder, language, vtt, kind="manual", timed=False, fine=True, video=VIDEO):
    """A transcript and its sidecar as the downloader writes them."""
    lines = core.caption_lines(vtt, timed)
    cues = [(text, sec) for text, sec, _f in lines]
    info = {"id": video, "title": "街歩き", "webpage_url": core.url_of(video)}
    path = os.path.join(str(folder), f"東京さんぽ - 街歩き [{video}].txt")
    body = ("\n" if timed else " ").join(t for t, _s in cues)
    with open(path, "w", encoding="utf-8") as f:
        f.write(core.build_text(info, body, core.LANG_BY_CODE[language], kind))
    assert core.write_sidecar(path, info, cues, None, [f for *_x, f in lines] if fine else None)
    return path, lines


def _sound(tmp_path, nbytes=100, ext=".m4a"):
    path = tmp_path / f"in{ext}"
    path.write_bytes(b"\0" * nbytes)
    return str(path)


def _keep(tmp_path, video, nbytes=100, played=None, language="ja"):
    path = ls.keep(language, video, _sound(tmp_path, nbytes))
    if played is not None:
        os.utime(path, (played, played))
    return path


# --- where a line is said --------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language,vtt,sentence,start,end", [
    ("ja", JA_PERSON, "今日は秋葉原に来ています。", 1.45, 3.48),               # its own end + 0.1 s, never into the next line
    ("ja", JA_PERSON, "新しいお店ができたので、見に行きましょう。", 3.23, 7.4),     # over two lines: the first's start, the last's end
    ("ja", JA_PERSON, "すごく楽しみです。", 9.65, 11.35),                       # the last line
    ("zh", ZH_PERSON, "大家好，今天我们去北京的胡同。", 0.59, 5.09),
    ("zh", ZH_PERSON, "这里有很多好吃的。", 5.2, 7.1),
])
def test_a_persons_line_plays_from_its_own_start_to_its_own_end(tmp_path, language, vtt, sentence, start, end):
    path, _l = _transcript(tmp_path, language, vtt)
    assert ls.span(path, language, sentence, ls.fine_times(ls.sidecar(path))) == (start, end)


def test_an_automatic_captions_sentence_starts_at_its_own_word_and_ends_where_the_next_begins(tmp_path):
    """Automatic lines hold parts of two sentences: at the line's start it would play the sentence before, whole."""
    path, _l = _transcript(tmp_path, "ja", JA_AUTO, "native auto")
    fine = ls.fine_times(ls.sidecar(path))
    assert ls.span(path, "ja", "今日は秋葉原に来ています。", fine) == (0.95, 4.1)
    # its last line stays on screen until 14.0; the last word begins at 6.7 and is over 2 s later at most
    assert ls.span(path, "ja", "新しいお店ができました。", fine) == (3.85, 8.8)


@pytest.mark.parametrize("language,vtt,sentence,start,end", [
    ("ja", JA_PERSON, "今日は秋葉原に来ています。", 1.0, 4.0), ("ja", JA_PERSON, "すごく楽しみです。", 9.0, 14.0),
    ("zh", ZH_PERSON, "大家好，今天我们去北京的胡同。", 0.0, 6.0)])
def test_with_whole_seconds_only_the_end_is_a_second_later_never_cut(tmp_path, language, vtt, sentence, start, end):
    path, _l = _transcript(tmp_path, language, vtt, fine=False)
    assert ls.fine_times(ls.sidecar(path)) == {}
    assert ls.span(path, language, sentence, {}) == (start, end)


def test_the_times_kept_beside_the_sound_serve_a_transcript_that_has_none(tmp_path):
    """An older transcript: its caption track read again beside its sound; one kept with its own stamps too."""
    for timed in (False, True):
        folder = tmp_path / str(timed)
        folder.mkdir()
        path, _l = _transcript(folder, "ja", JA_PERSON, timed=timed, fine=False)
        ls.keep("ja", VIDEO, _sound(tmp_path), core.caption_lines(JA_PERSON))
        fine = ls.fine_times(ls.sidecar(path), ls.record("ja", VIDEO))
        assert ls.span(path, "ja", "今日は秋葉原に来ています。", fine) == (1.45, 3.48), timed


def test_a_heard_videos_times_are_anki_miners_own(tmp_path):
    path, _l = _transcript(tmp_path, "ja", JA_PERSON, "transcribed", fine=False)
    side = ls.sidecar(path)
    side["heard"] = {"cues": [[1610, 3390, "今日は秋葉原に来ています。"], [3390, 5000, "新しいお店ができたので、"]]}
    side["times"] = [[0, 10, []]] * 4                           # (never read beside them)
    assert ls.span(path, "ja", "今日は秋葉原に来ています。", ls.fine_times(side)) == (1.36, 3.39)


@pytest.mark.parametrize("broken", [None, "x", [], [1], [5, 5, []], [9, 3, []], [1, 9, "x"], [1, 9, [3]], [True, 9, []],
                                    [1.5, 9, []], [-4, 9, []], 5, True, {"a": 1}])
def test_a_damaged_time_is_as_none(tmp_path, broken):
    """A hand-edited or half-synced sidecar never stops the line: the whole second serves."""
    path, _l = _transcript(tmp_path, "ja", JA_PERSON, fine=False)
    side = dict(ls.sidecar(path), times=[broken] * 4)
    assert ls.span(path, "ja", "今日は秋葉原に来ています。", ls.fine_times(side)) == (1.0, 4.0)
    assert ls.fine_times({"cues": [broken], "times": broken, "heard": broken}, {"lines": [broken]}) == {}
    assert ls.fine_times({"cues": broken, "heard": {"cues": broken}}, {"lines": broken}) == {}
    assert ls.fine_times({"cues": [["大家好", 1]], "times": broken}, {"lines": broken}) == {}


def test_a_line_not_in_the_transcript_or_a_file_with_no_times_is_none(tmp_path):
    path, _l = _transcript(tmp_path, "ja", JA_PERSON)
    assert ls.span(path, "ja", "全然違う文です。", {}) is None and ls.span(path, "ja", "", {}) is None
    os.remove(core.sidecar_path(path))
    assert ls.sidecar(path) == {} and ls.span(path, "ja", "今日は秋葉原に来ています。", {}) is None
    assert ls.span(str(tmp_path / "ない.txt"), "ja", "今日は秋葉原に来ています。", {}) is None


def test_a_chinese_line_shown_in_the_other_script_is_found(tmp_path):
    path, _l = _transcript(tmp_path, "zh", ZH_PERSON)
    assert ls.span(path, "zh", "這裡有很多好吃的。", ls.fine_times(ls.sidecar(path)), "t") == (5.2, 7.1)


@pytest.mark.parametrize("kind,said", [("manual", False), ("native auto", False), ("transcribed", False),
                                       ("auto-translated", True)])
def test_youtubes_own_translation_is_told_apart(tmp_path, kind, said):
    path, _l = _transcript(tmp_path, "ja", JA_PERSON, kind)
    assert ls.translated(path) is said
    assert ls.translated(str(tmp_path / "ない.txt")) is False


# --- the store --------------------------------------------------------------------------------------------------------- #
def test_a_kept_sound_is_found_by_its_library_and_video_only(tmp_path):
    path = ls.keep("ja", VIDEO, _sound(tmp_path), core.caption_lines(JA_PERSON))
    assert ls.path_of("ja", VIDEO) == path and os.path.basename(path) == f"ja-{VIDEO}.m4a"
    assert ls.path_of("zh", VIDEO) is None and ls.path_of("ja", OTHER) is None
    assert ls.path_of("ja", VIDEO.swapcase()) is None, "an id that differs only in case is another video"
    again = ls.keep("ja", VIDEO, _sound(tmp_path, ext=".webm"))
    assert ls.path_of("ja", VIDEO) == again and not os.path.exists(path), "one sound a video"
    assert ls.size() == (100, 1)


@pytest.mark.parametrize("video", ["", None, "../../evil", "short", VIDEO + "x", "a/b_c-d.e:f"])
def test_what_isnt_a_videos_id_names_no_file(tmp_path, video):
    assert ls.path_of("ja", video) is None and ls.path_of("en", VIDEO) is None
    with pytest.raises(ValueError):
        ls.keep("ja", video, _sound(tmp_path))
    assert not os.path.exists(ls.root())


def test_a_file_a_browser_cant_play_is_never_kept(tmp_path):
    with pytest.raises(OSError):
        ls.keep("ja", VIDEO, _sound(tmp_path, ext=".part"))
    assert ls.path_of("ja", VIDEO) is None and ls.size() == (0, 0)


def test_the_sound_not_played_for_longest_goes_first_and_no_more_than_needed(tmp_path):
    old, mid, new = (_keep(tmp_path, v, 100, played=at) for v, at in ((VIDEO, 3000), (OTHER, 1000), (THIRD, 2000)))
    ls.played(mid)                                              # played now: the last to go
    assert ls.room(50, cap=400) is True and ls.size()[1] == 3, "there is room: nothing goes"
    assert ls.room(150, cap=400) is True
    assert not os.path.exists(new) and os.path.exists(old) and os.path.exists(mid)
    assert ls.record("ja", THIRD) == {}, "its record with it"


def test_the_background_never_takes_the_place_of_what_is_in_now(tmp_path):
    for video in (VIDEO, OTHER):
        _keep(tmp_path, video, 100, played=1000)
    stays = {f"ja-{VIDEO}", f"ja-{OTHER}"}
    assert ls.room(150, stays=stays, cap=300) is False and ls.size() == (200, 2)
    assert ls.room(150, stays={f"ja-{VIDEO}"}, cap=200) is False and ls.size() == (200, 2), "not enough: nothing goes"
    assert ls.room(150, stays={f"ja-{VIDEO}"}, cap=300) is True
    assert ls.path_of("ja", VIDEO) and not ls.path_of("ja", OTHER)
    assert ls.room(500, cap=300) is False


def test_why_a_sound_couldnt_be_had_is_noted_but_never_over_a_kept_one(tmp_path):
    ls.failed("zh", VIDEO, "gone")
    assert ls.record("zh", VIDEO)["failed"] == "gone" and ls.path_of("zh", VIDEO) is None
    _keep(tmp_path, VIDEO, language="zh")
    assert "failed" not in ls.record("zh", VIDEO)
    ls.failed("zh", VIDEO, "gone")
    assert ls.path_of("zh", VIDEO)


def test_a_damaged_record_is_no_sound_and_never_an_error(tmp_path):
    path = _keep(tmp_path, VIDEO)
    for text in ("", "[]", "{\"id\": 4}", "\0\0\0"):
        with open(os.path.splitext(path)[0] + ".json", "w", encoding="utf-8") as f:
            f.write(text)
        assert ls.record("ja", VIDEO) == {} and ls.path_of("ja", VIDEO) is None


def test_remove_leaves_nothing_of_either_language_and_says_what_a_browser_holds(tmp_path, monkeypatch):
    assert ls.remove_all() == (0, 0) and ls.size() == (0, 0), "no folder yet"
    held = _keep(tmp_path, VIDEO)
    _keep(tmp_path, OTHER, language="zh")
    ls.failed("ja", THIRD, "gone")
    remove = ls._remove
    monkeypatch.setattr(ls, "_remove", lambda path: False if path == held else remove(path))
    assert ls.remove_all() == (1, 1)
    assert sorted(os.listdir(ls.root())) == [f"ja-{VIDEO}.json", f"ja-{VIDEO}.m4a"], "one held open stays whole"
    monkeypatch.setattr(ls, "_remove", remove)
    assert ls.remove_all() == (1, 0) and os.listdir(ls.root()) == []


def test_a_crashs_leftovers_go_and_a_run_going_on_stays(tmp_path):
    ls.sweep()                                                  # (no folder yet)
    old, now = ls.run_folder(), ls.run_folder()
    kept = _keep(tmp_path, VIDEO)
    os.utime(old, (1000, 1000))
    ls.sweep()
    assert not os.path.exists(old) and os.path.isdir(now) and os.path.exists(kept)


def test_the_folder_is_the_local_data_folders_never_the_librarys():
    from app import path_utils
    root = os.path.normcase(ls.root())
    assert root.startswith(os.path.normcase(path_utils.get_local_data_path()))
    for language in ("ja", "zh"):
        assert not root.startswith(os.path.normcase(path_utils.get_data_path(language)))
    assert json.dumps(ls.size()) == "[0, 0]"


# --- the lines Ukai recorded (LINE-SOUND 2) ------------------------------------------------------------------------------ #
WATCHED = {
    "ja": ("netflix", "81234567", [(700.0, 703.5, "雨の日の散歩で見つけた"), (705.29, 708.84, "小さな発見を話そう。"),
                                   (709.0, 711.0, "朝ごはんを五分で作る。"), (912.0, 915.5, "古本屋めぐりは楽しい。")]),
    "zh": ("disneyplus", "6f1c2b7e-90aa-4d3e-8a51-0c9d2f7b1e44",
           [(61.2, 63.9, "今天我们去夜市。"), (64.0, 66.75, "这里的珍珠奶茶很好喝。"), (66.8, 68.1, "再来一杯！"),
            (300.4, 303.0, "明天见。")])}


def _watched(folder, language, cues=None):
    """The transcript and sidecar Ukai's subtitle becomes (`modules/ukai/subtitles.write`'s shape)."""
    site, video, own = WATCHED[language]
    cues = cues or own
    path = os.path.join(str(folder), f"第3話 [{site}-{video}].txt")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(["第3話", "番組 |  | ", f"Captions: {language} (manual)", "https://example.invalid/", "", "-" * 60, ""])
                + "\n".join(t for _s, _e, t in cues) + "\n")
    with open(core.sidecar_path(path), "w", encoding="utf-8") as f:
        json.dump({"video_id": video, "site": site, "cues": [[t, s, e] for s, e, t in cues]}, f, ensure_ascii=False)
    return path


def _clips(tmp_path, *spans, nbytes=100):
    out = []
    for n, (start, end) in enumerate(spans):
        path = tmp_path / f"clip-{n}.webm"
        path.write_bytes(b"\x1aE\xdf\xa3" + b"\0" * (nbytes - 4))
        out.append((str(path), start, end))
    return out


def _names():
    return sorted(os.listdir(ls.root())) if os.path.isdir(ls.root()) else []


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_recorded_line_plays_from_its_own_place_in_its_recording(tmp_path, language):
    """A second of lead-in and the next line's start are in the recording: neither is heard. A line only partly in it,
    or not recorded, has none; the tightest recording that holds the line is taken."""
    site, video, cues = WATCHED[language]
    path, (start, end, text) = _watched(tmp_path, language), cues[1]
    for span in ((start - 1.02, end + 0.98), (cues[0][0] - 1, cues[2][1] + 1)):         # (the tight one first)
        clips = _clips(tmp_path, span)
        os.utime(clips[0][0], (1000, 1000))                         # (recorded long ago, its job closed since)
        assert ls.keep_recordings(language, site, video, clips) == 1 and not os.path.exists(clips[0][0])
    assert all(at > 1000 for at, *_rest in ls._kept()), "kept now: the last to go"
    got = ls.recorded(path, language, [text, cues[0][2], cues[3][2], "どこにもない文です。"])
    kept, at, til = got[0]
    assert f".{round((start - 1.02) * 1000)}-" in kept and os.path.isfile(kept)
    assert at == pytest.approx(0.77) and til == pytest.approx(min(end + 0.1, cues[2][0]) - (start - 1.02))
    assert got[1][0] != kept and got[1][1] == pytest.approx(0.75), "only the wide one holds the line before"
    assert got[2] is None and got[3] is None
    whole = ls.recorded(path, language, [text + cues[2][2]])[0]
    assert whole[0] == got[1][0], "a sentence over two lines needs a recording of both"


def test_a_line_recorded_twice_is_kept_once_and_one_that_holds_more_is_kept_beside_it(tmp_path):
    site, video, _cues = WATCHED["ja"]
    assert ls.keep_recordings("ja", site, video, _clips(tmp_path, (704.3, 709.8))) == 1
    before = _names()
    again = _clips(tmp_path, (704.4, 709.7))                       # (a frame or two apart: the same line)
    assert ls.keep_recordings("ja", site, video, again) == 0 and _names() == before and os.path.exists(again[0][0])
    assert ls.keep_recordings("ja", site, video, _clips(tmp_path, (699.0, 712.0), (704.3, 709.8))) == 1
    assert len(_names()) == 2


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_title_added_again_with_its_lines_cut_otherwise_still_finds_its_recording(tmp_path, language):
    """The video and the time in it, never the library's item nor the line's number."""
    site, video, cues = WATCHED[language]
    ls.keep_recordings(language, site, video, _clips(tmp_path, (cues[0][0] - 1, cues[1][1] + 1)))
    folder = tmp_path / "again"
    folder.mkdir()
    path = _watched(folder, language, [(cues[0][0], cues[1][1], cues[0][2] + cues[1][2]), *cues[2:]])
    assert ls.recorded(path, language, [cues[1][2]])[0] is not None
    assert ls.recorded(path.replace(video, "80000001"), language, [cues[1][2]]) == [None], "another video's"


def test_recordings_and_sounds_share_the_5_gb_and_the_longest_unplayed_goes_first(tmp_path, monkeypatch):
    site, video, cues = WATCHED["ja"]
    monkeypatch.setattr(ls, "CAP_BYTES", 350)
    old = _keep(tmp_path, VIDEO, 100, played=1000)
    ls.keep_recordings("ja", site, video, _clips(tmp_path, (704.3, 709.8), (911.0, 916.5)))
    assert ls.size() == (300, 3)
    for name in _names():
        if ".704300-" in name:
            os.utime(os.path.join(ls.root(), name), (2000, 2000))
    assert ls.keep_recordings("ja", site, video, _clips(tmp_path, (100.0, 104.0), (200.0, 204.0))) == 2
    assert not os.path.exists(old) and not any(".704300-" in n for n in _names()) and ls.size() == (300, 3)
    big = _clips(tmp_path, (300.0, 304.0), nbytes=400)
    before = _names()
    assert ls.keep_recordings("ja", site, video, big) == 0 and _names() == before, "more than all of it: nothing goes for it"
    assert ls.remove_all() == (3, 0) and _names() == []
    assert ls.recorded(_watched(tmp_path, "ja"), "ja", [cues[1][2]]) == [None]


def _aged(tmp_path, monkeypatch, sounds=((VIDEO, 5000), (OTHER, 6000)), recordings=((700.0, 1000), (800.0, 2000))):
    """Two YouTube sounds and two recordings, 100 bytes each, all played later than the recordings; full at 400."""
    site, video, _cues = WATCHED["ja"]
    for start, at in recordings:
        ls.keep_recordings("ja", site, video, _clips(tmp_path, (start, start + 4)))
        os.utime(os.path.join(ls.root(), f"ja-{site}-{video}.{int(start * 1000)}-{int(start * 1000) + 4000}.webm"), (at, at))
    for name, at in sounds:
        _keep(tmp_path, name, 100, played=at)
    monkeypatch.setattr(ls, "CAP_BYTES", 400)


def _left():
    return [name for _at, _bytes, _path, name in sorted(ls._kept())]


def test_what_can_be_had_again_goes_first_then_the_longest_unplayed_recording(tmp_path, monkeypatch):
    """A YouTube sound downloads again, a recording never does: every sound goes before any recording, though the
    recordings were played longer ago. The 5 GB stay one limit over both."""
    _aged(tmp_path, monkeypatch)
    site, video, _cues = WATCHED["ja"]
    old, newer = f"ja-{site}-{video}.700000-704000", f"ja-{site}-{video}.800000-804000"
    assert ls.room(100) and _left() == [old, newer, f"ja-{OTHER}"], "the sound unplayed longest"
    assert ls.room(200) and _left() == [old, newer]
    assert ls.room(300) and _left() == [newer], "no sound left: the recording unplayed longest"
    assert not ls.room(500) and _left() == [newer], "more than all of it: nothing goes for it"


def test_a_background_sound_never_pushes_out_a_recording(tmp_path, monkeypatch):
    _aged(tmp_path, monkeypatch)
    before = _left()
    assert not ls.room(300, recordings=False) and _left() == before, "the sounds alone wouldn't make it: nothing goes"
    assert ls.room(200, recordings=False) and len(_left()) == 2 and all("netflix" in n for n in _left())
    assert not ls.room(300, recordings=False) and len(_left()) == 2
    assert ls.keep_in_room("ja", THIRD, _sound(tmp_path, 300), recordings=False) is None and len(_left()) == 2
    assert ls.keep_in_room("ja", THIRD, _sound(tmp_path, 300)) and len(_left()) == 2, "a press may: the oldest goes"


def test_a_nearly_full_disk_keeps_no_recording(tmp_path, monkeypatch):
    site, video, _cues = WATCHED["ja"]
    monkeypatch.setattr(ls.shutil, "disk_usage", lambda _p: type("U", (), {"free": ls.FREE - 1})())
    clips = _clips(tmp_path, (704.3, 709.8))
    assert ls.keep_recordings("ja", site, video, clips) == 0 and _names() == [] and os.path.exists(clips[0][0])


@pytest.mark.parametrize("language,site,video", [("ko", "netflix", "1"), ("ja", "youtube", VIDEO), ("ja", "netflix", ""),
                                                 ("ja", "netflix", "../../x"), ("ja", None, None), ("ja", "netflix", "a.b")])
def test_a_video_that_isnt_one_of_ukais_is_never_a_file_name(tmp_path, language, site, video):
    assert ls.keep_recordings(language, site, video, _clips(tmp_path, (1.0, 2.0))) == 0 and _names() == []


@pytest.mark.parametrize("cue", [["小さな発見を話そう。", "x", 9], ["小さな発見を話そう。", 9, 3], ["小さな発見を話そう。", float("nan"), 3],
                                 ["小さな発見を話そう。", True, 9], [None, 1, 2], ["小さな発見を話そう。", 1, None], ["小さな発見を話そう。", -1, 4]])
def test_a_damaged_line_of_ukais_has_no_time(cue):
    assert ls.fine_times({"cues": [cue]}) == {}
