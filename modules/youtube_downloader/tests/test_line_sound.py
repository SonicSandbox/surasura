# SPDX-License-Identifier: GPL-3.0-or-later
"""LINE-SOUND: a YouTube line's own sound — which sound is asked for, the ▶'s answer, the background's turn
(`line_sound.py`, `downloader.fetch_play_sound` / `fetch_captions` / `caption_lines`).

What a wrong answer would cost: a call to YouTube the learner never allowed (the risk tick off, a metered connection, a
hold running), a dub instead of the video's own words, a ▶ that turns for ever, the background standing in the way of a
Generate or of the learner's own download. yt-dlp is faked everywhere: no test calls YouTube."""
import json
import os
import sqlite3
import threading
import time
import types

import pytest

from app import door, line_sounds, path_utils, youtube_hold
from app import library_store
from app.connect import power
from modules.youtube_downloader import downloader as core
from modules.youtube_downloader import line_sound as own
from modules.youtube_downloader import ytdlp_manager
from tests.test_library_store_support import corrupt_table

ONE, TWO, THREE = "dQw4w9WgXcQ", "aB3_-xYz012", "Zz9Yy8Xx7Ww"
VTT = {"ja": ("WEBVTT\n\n00:00:01.700 --> 00:00:03.400\n今日は秋葉原に来ています。\n\n"
              "00:00:03.480 --> 00:00:05.900\n新しいお店ができました。\n"),
       "zh": ("WEBVTT\n\n00:00:00.840 --> 00:00:02.610\n大家好。\n\n00:00:02.700 --> 00:00:04.990\n今天我们去北京的胡同。\n")}
LINE = {"ja": "今日は秋葉原に来ています。", "zh": "今天我们去北京的胡同。"}
ON = {"enable_youtube_transcripts": True, "youtube_risk_acknowledged": True}
FOLDER = {"now": "HighPriority", "soon": "LowPriority"}


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    own._fetches.clear()
    own._closing.clear()
    monkeypatch.setattr(youtube_hold, "GAP_S", 0.0)
    monkeypatch.setattr(ytdlp_manager, "is_available", lambda: True)
    monkeypatch.setattr(ytdlp_manager, "ensure_available", lambda *_a, **_k: pytest.fail("yt-dlp downloaded"))
    monkeypatch.setattr(core, "_run_ytdlp", lambda *_a, **_k: pytest.fail("yt-dlp started"))
    yield
    own._closing.set()
    own._fetches.clear()


def _library(language, titles, fine=False):
    """A library of YouTube titles [(video, tier)] in study order, as the downloader and the store leave them -> their
    items' ids by video."""
    root = os.environ["SURASURA_TEST_ROOT"]
    data, user = os.path.join(root, "data", language), os.path.join(root, "User Files", language)
    os.makedirs(user, exist_ok=True)
    doc = {"schedule": {phase: [] for phase in library_store.PHASES}}
    for video, tier in titles:
        rel = f"{FOLDER[tier]}/YouTube/東京さんぽ/東京さんぽ - 街歩き {titles.index((video, tier))} [{video}].txt"
        path = os.path.join(data, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        lines = core.caption_lines(VTT[language])
        cues = [(t, s) for t, s, _f in lines]
        info = {"id": video, "title": "街歩き", "webpage_url": core.url_of(video)}
        with open(path, "w", encoding="utf-8") as f:
            f.write(core.build_text(info, " ".join(t for t, _s in cues), core.LANG_BY_CODE[language], "manual"))
        core.write_sidecar(path, info, cues, None, [f for *_x, f in lines] if fine else None)
        doc["schedule"][library_store.TIERS[tier][0]].append(library_store.make_entry(rel, "YouTube", "youtube"))
    with open(library_store.manifest_path(user), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    assert library_store.maintain(language, data, user) == library_store.EXIT_DONE
    with library_store.open_store(language, data, user) as store:
        return {own.video_of(rel): i for i, rel in store.conn.execute("SELECT id, rel_path FROM items")}


def _transcript(language, video):
    root = path_utils.get_data_path(language)
    return next(os.path.join(d, n) for d, _s, names in os.walk(root) for n in names if n.endswith(f"[{video}].txt"))


def _ytdlp(monkeypatch, language="ja", fail=None, wait=None, calls=None):
    """The sound and the captions, each its own call; `fail`: {video: Unfetched}; `wait`: an Event the sound waits for."""
    calls = [] if calls is None else calls

    def sound(url, here, lang, video, should_stop=None, below=False):
        calls.append(("sound", video, lang, below))
        while wait is not None and not wait.wait(0.01):
            if should_stop():
                raise ytdlp_manager.Stopped()
        if fail and video in fail:
            raise fail[video]
        path = os.path.join(here, f"{video}.m4a")
        with open(path, "wb") as f:
            f.write(b"\0" * 2000)
        return path

    def captions(here, video, lang, should_stop=None, below=False):
        calls.append(("captions", video, lang, below))
        return core.caption_lines(VTT[language])
    monkeypatch.setattr(core, "fetch_play_sound", sound)
    monkeypatch.setattr(core, "fetch_captions", captions)
    return calls


def _settings(monkeypatch, **values):
    from app import settings_manager
    now = {**ON, **values}
    monkeypatch.setattr(settings_manager, "load_settings", lambda *_a, **_k: dict(now))
    return now


def _press(item, language="ja", text=None, answer_s=5.0, closing=lambda: False):
    app = types.SimpleNamespace(closing=closing)
    return own.door_route({"lang": language, "item": item, "text": LINE[language] if text is None else text}, app,
                          answer_s=answer_s)


def _refused(*args, **kw):
    with pytest.raises(door.RouteError) as r:
        _press(*args, **kw)
    return r.value.message


# --- the captions' own times ---------------------------------------------------------------------------------------- #
def test_the_lines_and_whole_seconds_a_transcript_keeps_are_as_they_were():
    """The library's own cues must not move by a letter: `clean_vtt_cues` is what every reader rests on."""
    raw = ("WEBVTT\r\nKind: captions\r\n\r\n00:01:02.480 --> 00:01:04.100 align:start\r\n&gt;&gt; 今日は<c>秋葉原</c>です\r\n\r\n"
           "00:01:04.100 --> 00:01:06.000\r\n今日は秋葉原です\r\n行きましょう\r\n")
    for timed in (False, True):
        assert [(t, s) for t, s, _f in core.caption_lines(raw, timed)] == core.clean_vtt_cues(raw, timed)
    assert core.caption_lines(raw)[-1] == ("行きましょう", 64, [64100, 66000, []])


def test_automatic_captions_keep_when_each_word_is_said():
    raw = "WEBVTT\n\n00:00:01.200 --> 00:00:05.990\n今日は<00:00:01.900><c>秋葉原に</c><00:00:02.800><c>います</c>\n"
    assert core.caption_lines(raw) == [("今日は秋葉原にいます", 1, [1200, 5990, [3, 700, 7, 1600]])]
    back = raw.replace("00:00:02.800", "00:00:00.100")          # a word before its line: no word times, never a wrong one
    assert core.caption_lines(back)[0][2] == [1200, 5990, []]


def test_a_cue_with_no_end_after_its_start_has_no_finer_time():
    assert core.caption_lines("WEBVTT\n\n00:00:03.000 --> 00:00:03.000\n大家好\n") == [("大家好", 3, None)]
    assert core.caption_lines("") == []


@pytest.mark.parametrize("site,kept", [("https://www.youtube.com/watch?v=" + ONE, True)])
def test_the_sidecar_keeps_them_beside_its_cues_only_when_there_are_some(site, kept):
    info = {"id": ONE, "webpage_url": site, "title": "街歩き"}
    side = core.build_sidecar(info, [("大家好。", 1), ("字幕", None), ("你好。", 4)], None, [[900, 2000, []], None, None])
    assert side["cues"] == [["大家好。", 1], ["你好。", 4]] and side["times"] == [[900, 2000, []], None]
    assert "times" not in core.build_sidecar(info, [("大家好。", 1)]) and \
        "times" not in core.build_sidecar(info, [("大家好。", 1)], None, [None])


# --- which sound is asked for ----------------------------------------------------------------------------------------- #
def test_another_languages_dub_is_never_asked_for_and_an_untagged_sound_is():
    """`?` in yt-dlp's filter: a track naming no language passes; one tagged otherwise never does, in any alternative."""
    for form in (core.PLAY_FORMAT, core.PLAY_AGAIN):
        for part in form.format(code="zh").split("/"):
            assert "'^zh(-|$)'" in part and ("[language~='" in part or "[language~=?'" in part), part


def test_a_format_turned_away_is_asked_once_more_in_another_and_nothing_else_is(monkeypatch):
    asked = []

    def fetch(url, here, language, video, form=None, info=False, **_k):
        asked.append(form)
        assert info
        if len(asked) == 1:
            raise core.Unfetched(core.FAILED, "HTTP Error 403: Forbidden")
        return "sound.m4a"
    monkeypatch.setattr(core, "fetch_sound", fetch)
    assert core.fetch_play_sound(core.url_of(ONE), "x", "ja", ONE) == "sound.m4a"
    assert asked == [core.PLAY_FORMAT, core.PLAY_AGAIN]
    for u in (core.Unfetched(core.FAILED, "HTTP Error 500"), core.Unfetched(core.HELD, "HTTP Error 403"),
              core.Unfetched(core.GONE, "")):
        del asked[:]
        monkeypatch.setattr(core, "fetch_sound", lambda *_a, form=None, **_k: (asked.append(form), (_ for _ in ()).throw(u)))
        with pytest.raises(core.Unfetched):
            core.fetch_play_sound(core.url_of(ONE), "x", "ja", ONE)
        assert len(asked) == 1, u.kind


@pytest.mark.parametrize("language,code", [("ja", "ja"), ("zh", "zh-Hans")])
def test_one_caption_track_is_read_again_by_what_the_sound_brought(tmp_path, monkeypatch, language, code):
    info = {"id": ONE, "subtitles": {code: [{"ext": "vtt"}]}, "automatic_captions": {}}
    (tmp_path / f"{ONE}.info.json").write_text(json.dumps(info), encoding="utf-8")
    seen = []

    def run(args, timeout=0, **kw):
        seen.append((args, kw))
        (tmp_path / f"{ONE}.{code}.vtt").write_text(VTT[language], encoding="utf-8")
    monkeypatch.setattr(core, "_run_ytdlp", run)
    lines = core.fetch_captions(str(tmp_path), ONE, language, below=True)
    assert lines == core.caption_lines(VTT[language]) and lines[0][2]
    (args, kw), = seen
    assert args[args.index("--sub-langs") + 1] == "^" + code.replace("-", r"\-") + "$", "one track, never every one"
    assert "--skip-download" in args and args[args.index("--load-info-json") + 1].endswith(".info.json") and kw["below"]


def test_captions_that_cant_be_read_again_are_none_and_never_lose_the_sound(tmp_path, monkeypatch):
    assert core.fetch_captions(str(tmp_path), ONE, "ja") == [], "no info JSON: nothing asked"
    (tmp_path / f"{ONE}.info.json").write_text(json.dumps({"id": ONE, "subtitles": {}}), encoding="utf-8")
    assert core.fetch_captions(str(tmp_path), ONE, "ja") == [], "no captions now: nothing asked"
    (tmp_path / f"{ONE}.info.json").write_text(json.dumps({"id": ONE, "subtitles": {"ja": [{}]}}), encoding="utf-8")
    monkeypatch.setattr(core, "_run_ytdlp", lambda *_a, **_k: (_ for _ in ()).throw(OSError("offline")))
    assert core.fetch_captions(str(tmp_path), ONE, "ja") == []
    monkeypatch.setattr(core, "_run_ytdlp", lambda *_a, **_k: (_ for _ in ()).throw(ytdlp_manager.Stopped()))
    with pytest.raises(ytdlp_manager.Stopped):
        core.fetch_captions(str(tmp_path), ONE, "ja")


# --- the press -------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language,start,end", [("ja", 1.45, 3.48), ("zh", 2.45, 5.09)])
def test_a_press_brings_the_sound_once_and_plays_the_line(monkeypatch, language, start, end):
    ids = _library(language, [(ONE, "soon")])
    _settings(monkeypatch)
    calls = _ytdlp(monkeypatch, language)
    uri, at, until = _press(ids[ONE], language)["found"]
    assert (at, until) == (start, end) and uri.startswith("file:///") and uri.endswith(f"{language}-{ONE}.m4a")
    assert calls == [("sound", ONE, language, False), ("captions", ONE, language, False)]
    os.utime(line_sounds.path_of(language, ONE), (1000, 1000))
    assert _press(ids[ONE], language)["found"] == [uri, start, end] and len(calls) == 2, "kept: YouTube never asked again"
    assert os.path.getmtime(line_sounds.path_of(language, ONE)) > 1000, "played now: the last to go"
    assert not [n for n in os.listdir(line_sounds.root()) if n.startswith(line_sounds.RUN)], "the fetch's folder gone"


def test_a_transcript_with_its_own_finer_times_asks_for_the_sound_alone(monkeypatch):
    ids = _library("ja", [(ONE, "soon")], fine=True)
    _settings(monkeypatch)
    calls = _ytdlp(monkeypatch)
    assert _press(ids[ONE])["found"][1:] == [1.45, 3.48]
    assert [c[0] for c in calls] == ["sound"]


def test_a_long_download_answers_wait_and_a_second_press_joins_it(monkeypatch):
    ids = _library("ja", [(ONE, "soon")])
    _settings(monkeypatch)
    go = threading.Event()
    calls = _ytdlp(monkeypatch, wait=go)
    assert _press(ids[ONE], answer_s=0.0) == {"wait": True}
    assert _press(ids[ONE], answer_s=0.0) == {"wait": True}
    go.set()
    assert _press(ids[ONE])["found"]
    assert [c[0] for c in calls] == ["sound", "captions"], "one download, whoever asks"


@pytest.mark.parametrize("change", [{"youtube_risk_acknowledged": False}, {"youtube_risk_acknowledged": None},
                                    {"enable_youtube_transcripts": False}, {own.SETTING: False}])
def test_without_the_learners_yes_nothing_is_asked_and_the_page_shows_no_play(monkeypatch, change):
    ids = _library("ja", [(ONE, "now")])
    settings = _settings(monkeypatch, **change)
    calls = _ytdlp(monkeypatch)
    assert own.allowed_now() is False
    assert _refused(ids[ONE]) == own.OFF
    assert own.attempt(lambda: settings, _Registry(), hold=lambda _k: False, metered=lambda: False) == own.LATER
    assert calls == []


def test_the_switch_is_on_by_default_and_waits_for_the_risk_tick():
    from modules import youtube_downloader
    assert youtube_downloader.SETTINGS_DEFAULTS[own.SETTING] is True
    assert own.allowed({"youtube_risk_acknowledged": True}) is True and own.allowed({}) is False and own.allowed(None) is False


def test_a_line_that_cant_play_is_said_before_anything_is_downloaded(monkeypatch):
    ids = _library("ja", [(ONE, "now"), (TWO, "now"), (THREE, "now")])
    _settings(monkeypatch)
    calls = _ytdlp(monkeypatch)
    assert _refused(ids[ONE], text="全然違う文です。") == own.GONE_LINE
    os.remove(core.sidecar_path(_transcript("ja", TWO)))
    assert _refused(ids[TWO]) == own.NO_TIME
    path = _transcript("ja", THREE)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.replace("(manual)", "(auto-translated)"))
    assert _refused(ids[THREE]) == own.TRANSLATED
    assert _refused(999999) == own.GONE_LINE
    assert calls == []


@pytest.mark.parametrize("body", [{}, {"lang": "en", "item": 1, "text": "x"}, {"lang": "ja", "item": "1", "text": "x"},
                                  {"lang": "ja", "item": True, "text": "x"}, {"lang": "ja", "item": 1, "text": ""},
                                  {"lang": "ja", "item": 1, "text": "あ" * 2001}, {"lang": "ja", "item": 1, "text": 5}])
def test_a_body_that_isnt_the_pages_is_refused(body):
    with pytest.raises(door.RouteError):
        own.door_route(body, types.SimpleNamespace(closing=lambda: False))


@pytest.mark.parametrize("kind", [core.OFFLINE, core.GONE, core.NO_SOUND, core.TOO_LONG, core.FAILED])
def test_a_sound_that_cant_be_had_says_why_in_plain_words_and_a_press_asks_again(monkeypatch, kind):
    ids = _library("ja", [(ONE, "soon")])
    _settings(monkeypatch)
    calls = _ytdlp(monkeypatch, fail={ONE: core.Unfetched(kind, "ERROR: [youtube] raw words")})
    said = _refused(ids[ONE])
    assert said == own.WHY[kind] and "ERROR" not in said
    assert _refused(ids[ONE]) == said and len(calls) == 2, "a press always asks"
    assert line_sounds.record("ja", ONE).get("failed") == (None if kind == core.OFFLINE else kind)


def test_youtubes_hold_is_said_with_its_end_and_nothing_is_asked(monkeypatch):
    ids = _library("ja", [(ONE, "soon")])
    _settings(monkeypatch)
    calls = _ytdlp(monkeypatch)
    until = youtube_hold.hold()
    assert _refused(ids[ONE]) == youtube_hold.words(until)
    assert calls == []
    assert own.attempt(lambda: ON, _Registry(), hold=lambda _k: False, metered=lambda: False) == own.LATER


def test_no_room_on_the_disk_is_said_before_the_download(monkeypatch):
    ids = _library("ja", [(ONE, "soon")])
    _settings(monkeypatch)
    calls = _ytdlp(monkeypatch)
    monkeypatch.setattr(own.shutil, "disk_usage", lambda _p: types.SimpleNamespace(free=own.DISK - 1))
    assert _refused(ids[ONE]) == own.WHY[own.NO_ROOM] and calls == []


def test_yt_dlp_itself_is_downloaded_for_a_press_only(monkeypatch):
    ids = _library("ja", [(ONE, "now")])
    settings = _settings(monkeypatch)
    calls = _ytdlp(monkeypatch)
    monkeypatch.setattr(ytdlp_manager, "is_available", lambda: False)
    assert own.attempt(lambda: settings, _Registry(), hold=lambda _k: False, metered=lambda: False) == own.LATER
    monkeypatch.setattr(ytdlp_manager, "ensure_available", lambda *_a: False)
    assert _refused(ids[ONE]) == own.WHY[own.NO_TOOL] and calls == []
    monkeypatch.setattr(ytdlp_manager, "ensure_available", lambda *_a: True)
    assert _press(ids[ONE])["found"]


def test_a_press_whose_thread_cant_start_leaves_the_next_press_free(monkeypatch):
    from app.services import window_idle
    ids = _library("ja", [(ONE, "soon")])
    _settings(monkeypatch)
    _ytdlp(monkeypatch)
    real = window_idle.thread
    monkeypatch.setattr(window_idle, "thread", lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("no thread")))
    with pytest.raises(RuntimeError):
        _press(ids[ONE])
    monkeypatch.setattr(window_idle, "thread", real)
    assert _press(ids[ONE])["found"]


def test_two_sounds_landing_at_once_never_pass_the_cap(tmp_path, monkeypatch):
    monkeypatch.setattr(line_sounds, "CAP_BYTES", 150)
    files = []
    for n, video in enumerate((ONE, TWO, THREE)):
        (tmp_path / f"{n}.m4a").write_bytes(b"\0" * 100)
        files.append((video, str(tmp_path / f"{n}.m4a")))
    go = threading.Barrier(3)

    def land(video, path):
        go.wait()
        line_sounds.keep_in_room("ja", video, path)
    workers = [threading.Thread(target=land, args=f, daemon=True) for f in files]
    for w in workers:
        w.start()
    for w in workers:
        w.join(5)
    assert line_sounds.size() == (100, 1)


def test_the_quit_ends_a_press_and_its_download(monkeypatch):
    ids = _library("ja", [(ONE, "soon")])
    _settings(monkeypatch)
    _ytdlp(monkeypatch, wait=threading.Event())
    assert _press(ids[ONE], answer_s=0.0) == {"wait": True}
    fetch = own._fetches[("ja", ONE)]
    own.close()
    assert fetch.done.wait(5) and fetch.why == own.STOPPED and not own._fetches
    assert line_sounds.record("ja", ONE) == {}, "a stop is no failure"


# --- the background ----------------------------------------------------------------------------------------------------- #
class _Registry:
    def __init__(self, *live):
        self._live = [types.SimpleNamespace(kind=k, automatic=a) for k, a in live]

    def live(self):
        return list(self._live)


def _attempt(settings=ON, registry=None, hold=lambda _k: False, metered=lambda: False,
             battery=lambda: False):
    return own.attempt(lambda: dict(settings), registry or _Registry(), hold=hold, metered=metered, battery=battery)


def test_the_background_brings_now_in_study_order_below_normal_and_never_soon(monkeypatch):
    _library("ja", [(TWO, "now"), (ONE, "now"), (THREE, "soon")])
    calls = _ytdlp(monkeypatch)
    assert [_attempt() for _ in range(3)] == [own.FETCHED, own.FETCHED, own.LATER]
    assert [c for c in calls if c[0] == "sound"] == [("sound", TWO, "ja", True), ("sound", ONE, "ja", True)]
    assert line_sounds.path_of("ja", THREE) is None


@pytest.mark.parametrize("kw,outcome", [
    (dict(hold=lambda kind: kind == own.KIND), own.WAIT), (dict(metered=lambda: True), own.LATER),
    (dict(registry=_Registry(("generate", False))), own.WAIT), (dict(registry=_Registry(("youtube", True))), own.WAIT),
    (dict(registry=_Registry(("transcribe", True))), own.WAIT)])
def test_it_stands_aside_for_the_learner_and_never_uses_a_metered_connection(monkeypatch, kw, outcome):
    _library("ja", [(ONE, "now")])
    calls = _ytdlp(monkeypatch)
    assert _attempt(**kw) == outcome and calls == []
    assert _attempt(registry=_Registry(("covers", True))) == own.FETCHED


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_on_battery_no_sound_is_fetched_ahead_and_a_press_still_brings_one(monkeypatch, language):
    """Not even the library is asked; back on mains the next look brings it, with nothing pressed."""
    ids = _library(language, [(ONE, "now"), (TWO, "now")])
    _settings(monkeypatch)
    calls, looked, real = _ytdlp(monkeypatch, language), [], own.wanted
    monkeypatch.setattr(own, "wanted", lambda *a, **k: looked.append(1) or real(*a, **k))
    now = dict(ON, target_language=language)
    assert _attempt(now, battery=lambda: True) == own.LATER and calls == [] and looked == []
    monkeypatch.setattr(power, "on_battery", lambda: True)
    assert own.attempt(lambda: now, _Registry(), hold=lambda _k: False, metered=lambda: False) == own.LATER and calls == []
    assert _press(ids[ONE], language)["found"]
    assert [c[1] for c in calls if c[0] == "sound"] == [ONE]
    monkeypatch.setattr(power, "on_battery", lambda: False)
    assert own.attempt(lambda: now, _Registry(), hold=lambda _k: False, metered=lambda: False) == own.FETCHED
    assert [c[1] for c in calls if c[0] == "sound"] == [ONE, TWO]


def test_a_sound_on_its_way_as_the_charger_is_pulled_out_is_left_alone(monkeypatch):
    """Half of it is here already: stopped, the same bytes would be asked of YouTube again on mains."""
    _library("ja", [(ONE, "now")])
    unplugged, stops = [], []
    _ytdlp(monkeypatch)
    real = core.fetch_play_sound

    def fetch(*a, should_stop=None, **k):
        unplugged.append(1)
        stops.append(should_stop())
        return real(*a, should_stop=should_stop, **k)
    monkeypatch.setattr(core, "fetch_play_sound", fetch)
    monkeypatch.setattr(power, "on_battery", lambda: bool(unplugged))
    assert _attempt(battery=None) == own.FETCHED and stops == [False]
    assert line_sounds.path_of("ja", ONE)


def test_a_press_stops_the_backgrounds_sound_and_one_for_that_very_video_takes_it_over(monkeypatch):
    ids = _library("ja", [(ONE, "now"), (TWO, "now")])
    _settings(monkeypatch)
    go = threading.Event()
    calls = _ytdlp(monkeypatch, wait=go)
    out = []

    def background():
        worker = threading.Thread(target=lambda: out.append(_attempt()), daemon=True)
        worker.start()
        for _ in range(500):
            if any(c[0] == "sound" and c[3] for c in calls):
                return worker
            time.sleep(0.01)
        pytest.fail("the background never began")
    worker = background()
    assert _press(ids[TWO], answer_s=0.0) == {"wait": True}      # another video: the background gives way
    worker.join(5)
    assert out == [own.WAIT] and ("ja", TWO) in own._fetches
    go.set()
    assert _press(ids[TWO])["found"]
    go.clear()
    del calls[:], out[:]
    worker = background()
    assert _press(ids[ONE], answer_s=0.0) == {"wait": True}      # its own video: joined, never begun again
    go.set()
    worker.join(5)
    assert out == [own.FETCHED] and _press(ids[ONE])["found"]
    assert [c[:2] for c in calls if c[0] == "sound"] == [("sound", ONE)]


def _library_files():
    """Every file of the library's own folders and its bytes; the sounds' folder is none of them."""
    root = os.environ["SURASURA_TEST_ROOT"]
    out = {}
    for top in ("data", "User Files"):
        for folder, _subs, names in os.walk(os.path.join(root, top)):
            for name in names:
                with open(os.path.join(folder, name), "rb") as f:
                    out[os.path.relpath(os.path.join(folder, name), root)] = f.read()
    return out


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_library_that_needs_a_repair_gets_no_background_sound_and_stays_as_it_is(monkeypatch, language):
    """Its titles in NOW can't be read then: nothing is asked of YouTube, and nothing is written into the library."""
    _library(language, [(ONE, "now")])
    calls = _ytdlp(monkeypatch)
    db = library_store.library_db_path(language, path_utils.get_data_path(language))
    corrupt_table(db, "trash")
    library_store.mark_damaged(db, "a test")
    before = _library_files()
    assert _attempt(settings=dict(ON, target_language=language)) == own.LATER
    assert calls == [] and _library_files() == before and line_sounds.path_of(language, ONE) is None


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("marked", [True, False], ids=["marked", "met by this press"])
def test_a_press_in_a_library_that_needs_a_repair_says_repair_and_where_it_is(monkeypatch, language, marked):
    from app.services import play
    item = _library(language, [(ONE, "now")])[ONE]
    _settings(monkeypatch)
    calls = _ytdlp(monkeypatch)
    db = library_store.library_db_path(language, path_utils.get_data_path(language))
    corrupt_table(db, "items")
    if marked:
        library_store.mark_damaged(db, "a test")
    with pytest.raises(door.RouteError) as e:
        _press(item, language)
    assert e.value.message == play.NEEDS_REPAIR and calls == []


def test_a_press_in_a_library_only_busy_never_says_repair(monkeypatch):
    item = _library("ja", [(ONE, "now")])[ONE]
    _settings(monkeypatch)
    monkeypatch.setattr(library_store, "open_store_mode", lambda *a, **k: (None, ("read-only", "busy")))
    with pytest.raises(door.RouteError) as e:
        _press(item)
    assert (e.value.kind, e.value.message) == ("busy", own.BUSY_NOW)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_sound_on_its_way_never_stands_in_a_repairs_way(monkeypatch, language):
    """The library turns damaged while the background fetches: *Repair* sets the file aside at once (Windows refuses
    that while anybody holds it), and the sound still lands in its own folder, never in the library."""
    _library(language, [(ONE, "now")])
    go, out = threading.Event(), []
    calls = _ytdlp(monkeypatch, wait=go)
    data, user = path_utils.get_data_path(language), path_utils.get_user_files_path(language)
    db = library_store.library_db_path(language, data)
    worker = threading.Thread(target=lambda: out.append(_attempt(settings=dict(ON, target_language=language))), daemon=True)
    worker.start()
    try:
        for _ in range(500):
            if calls:
                break
            time.sleep(0.01)
        assert calls and out == [], "under way"
        corrupt_table(db, "trash")
        library_store.mark_damaged(db, "a test")
        assert library_store.maintain(language, data, user, repair=True) == library_store.EXIT_DONE
        assert not os.path.exists(library_store.damaged_marker(db)) and out == [], "mended with the sound still on its way"
        before = _library_files()
    finally:
        go.set()
        worker.join(10)
    assert out == [own.FETCHED] and line_sounds.path_of(language, ONE)
    assert _library_files() == before


def test_the_learners_own_download_stops_the_background(monkeypatch):
    _library("ja", [(ONE, "now")])
    calls = _ytdlp(monkeypatch, wait=threading.Event())
    registry = _Registry()
    out = []
    worker = threading.Thread(target=lambda: out.append(_attempt(registry=registry)), daemon=True)
    worker.start()
    for _ in range(500):
        if calls:
            break
        time.sleep(0.01)
    assert calls and out == [], "under way"
    registry._live = [types.SimpleNamespace(kind="youtube", automatic=False)]
    worker.join(5)
    assert out == [own.WAIT]


def test_a_video_that_failed_waits_its_week_or_day_and_the_next_one_comes(monkeypatch):
    _library("ja", [(ONE, "now"), (TWO, "now")])
    calls = _ytdlp(monkeypatch, fail={ONE: core.Unfetched(core.GONE), TWO: core.Unfetched(core.FAILED)})
    assert [_attempt(), _attempt(), _attempt()] == [own.FAIL, own.FAIL, own.LATER]
    assert [c[1] for c in calls] == [ONE, TWO]
    day = [v for _p, v in own.wanted("ja", now=time.time() + own.AGAIN_FAILED_S + 60)[0]]
    week = [v for _p, v in own.wanted("ja", now=time.time() + own.AGAIN_S + 60)[0]]
    assert day == [TWO] and week == [ONE, TWO]


def test_titles_no_line_of_which_can_play_are_never_downloaded(monkeypatch):
    _library("zh", [(ONE, "now"), (TWO, "now")])
    calls = _ytdlp(monkeypatch, "zh")
    os.remove(core.sidecar_path(_transcript("zh", ONE)))
    path = _transcript("zh", TWO)
    with open(path, encoding="utf-8") as f:
        text = f.read()
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.replace("(manual)", "(auto-translated)"))
    assert _attempt(dict(ON, target_language="zh")) == own.LATER and calls == []


@pytest.mark.parametrize("late", [False, True])
def test_the_background_stops_before_it_pushes_out_a_recording_a_press_may(tmp_path, monkeypatch, late):
    """LINE-SOUND 2: a line Ukai recorded can't be had again. Full before the download: nothing is asked of YouTube;
    full by the time it is here (`late`: another took the room): it isn't kept."""
    _library("ja", [(ONE, "now")])
    calls = _ytdlp(monkeypatch)
    clip = tmp_path / "clip.webm"
    clip.write_bytes(b"\0" * 60000)
    line_sounds.keep_recordings("ja", "netflix", "81234567", [(str(clip), 1.0, 5.0)])
    (kept,) = [os.path.join(line_sounds.root(), n) for n in os.listdir(line_sounds.root())]
    monkeypatch.setattr(line_sounds, "CAP_BYTES", 60001)          # (the recording gone, there would be room)
    monkeypatch.setattr(own, "ROOM_S", 0 if late else 500)
    assert _attempt() == own.FULL and os.path.isfile(kept) and line_sounds.path_of("ja", ONE) is None
    assert bool(calls) == late


def test_a_full_store_stops_the_background_and_never_lets_nows_go(tmp_path, monkeypatch):
    _library("ja", [(ONE, "now"), (TWO, "now")])
    calls = _ytdlp(monkeypatch)
    assert _attempt() == own.FETCHED
    monkeypatch.setattr(line_sounds, "CAP_BYTES", own.ROOM_S + 1000)
    assert _attempt() == own.FULL and line_sounds.path_of("ja", ONE) and len(calls) == 2


def _written(language, sql, *values):
    """The library as another moment left it (the store's own writes aside: `K32`)."""
    conn = sqlite3.connect(library_store.library_db_path(language, path_utils.get_data_path(language)))
    with conn:
        assert conn.execute(sql, values).rowcount == 1
    conn.close()


def _big(monkeypatch, sizes):
    """`_ytdlp`, each video's sound as long as `sizes` says."""
    calls = _ytdlp(monkeypatch)
    whole = core.fetch_play_sound

    def sound(url, here, lang, video, **kw):
        path = whole(url, here, lang, video, **kw)
        with open(path, "wb") as f:
            f.write(b"\0" * sizes[video])
        return path
    monkeypatch.setattr(core, "fetch_play_sound", sound)
    return calls


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_sound_too_large_for_the_room_is_fetched_once_and_again_only_once_it_fits(monkeypatch, language):
    """A long video in a nearly full store passed the first look, was downloaded, found no room and was thrown away,
    every hour anew. The next title, which fits, comes all the same."""
    _library(language, [(ONE, "now"), (TWO, "now")])
    calls = _big(monkeypatch, {ONE: 9000, TWO: 3000})
    now = dict(ON, target_language=language)
    monkeypatch.setattr(own, "ROOM_S", 2000)
    monkeypatch.setattr(line_sounds, "CAP_BYTES", 8000)
    assert _attempt(now) == own.FULL and line_sounds.size() == (0, 0)
    assert [_attempt(now), _attempt(now)] == [own.FETCHED, own.FULL], "the next title; then only the large one is left"
    assert [c[1] for c in calls if c[0] == "sound"] == [ONE, TWO]
    monkeypatch.setattr(line_sounds, "CAP_BYTES", 12000)
    assert _attempt(now) == own.FETCHED and line_sounds.size() == (12000, 2), "room for it now"
    assert line_sounds.record(language, ONE).get("bytes") is None, "kept: no note left"


def test_a_press_still_asks_for_a_sound_the_background_had_no_room_for(monkeypatch):
    ids = _library("ja", [(ONE, "now")])
    _settings(monkeypatch)
    calls = _big(monkeypatch, {ONE: 9000})
    monkeypatch.setattr(own, "ROOM_S", 2000)
    monkeypatch.setattr(line_sounds, "CAP_BYTES", 8000)
    assert _attempt() == own.FULL
    assert _refused(ids[ONE]) == own.WHY[own.NO_ROOM]
    monkeypatch.setattr(line_sounds, "CAP_BYTES", 9000)
    assert _press(ids[ONE])["found"] and len([c for c in calls if c[0] == "sound"]) == 3


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_title_of_nows_whose_file_is_away_keeps_its_sound_and_is_not_asked_for(monkeypatch, language):
    """Its drive asleep, or its file moved: it still stands in NOW and comes back, so its sound isn't let go for another
    title's and downloaded again."""
    ids = _library(language, [(ONE, "now"), (TWO, "now")])
    calls = _ytdlp(monkeypatch)
    now = dict(ON, target_language=language)
    assert _attempt(now) == own.FETCHED
    _written(language, "UPDATE items SET availability = 'missing' WHERE id = ?", ids[ONE])
    monkeypatch.setattr(line_sounds, "CAP_BYTES", own.ROOM_S + 1000)
    assert _attempt(now) == own.FULL and line_sounds.path_of(language, ONE)
    os.remove(line_sounds.path_of(language, ONE))
    assert [v for _p, v in own.wanted(language)[0]] == [TWO] and len([c for c in calls if c[0] == "sound"]) == 1


def test_a_video_twice_in_now_is_still_fetched_when_its_first_file_is_away():
    ids = _library("ja", [(ONE, "now"), (TWO, "now")])
    _written("ja", "UPDATE items SET availability = 'missing' WHERE id = ?", ids[ONE])
    _written("ja", "UPDATE items SET rel_path = replace(rel_path, ?, ?) WHERE id = ?", TWO, ONE, ids[TWO])
    assert [v for _p, v in own.wanted("ja")[0]] == [ONE]


def test_an_empty_library_or_none_is_nothing_to_do():
    assert _attempt() == own.LATER
    _library("ja", [])
    assert own.wanted("ja") == ([], set()) and _attempt() == own.LATER


def test_three_failures_in_a_row_rest_an_hour_and_a_fault_never_ends_the_look(monkeypatch):
    outcomes, waits = [own.FAIL, own.FAIL, own.FAIL, "raise", own.FETCHED, own.WAIT, own.FULL], []

    def attempt(_settings, _registry):
        out = outcomes.pop(0)
        if out == "raise":
            raise OSError("the library's drive is away")
        return out
    monkeypatch.setattr(own, "attempt", attempt)
    stop = types.SimpleNamespace(is_set=lambda: not outcomes, wait=waits.append)
    own.keep(lambda: ON, _Registry(), stop)
    assert waits == [own.PAUSE_S, own.PAUSE_S, own.REST_S, own.LOOK_S, own.PAUSE_S, own.TURN_S, own.REST_S]


# --- a heard video ------------------------------------------------------------------------------------------------------- #
def test_a_heard_videos_sound_is_kept_while_it_is_on_and_there_is_room(tmp_path, monkeypatch):
    def sound():
        path = tmp_path / f"{ONE}.webm"
        path.write_bytes(b"\0" * 500)
        return str(path)
    own.keep_heard(dict(ON, **{own.SETTING: False}), "ja", ONE, sound())
    assert line_sounds.path_of("ja", ONE) is None
    monkeypatch.setattr(line_sounds, "CAP_BYTES", 400)
    own.keep_heard(ON, "ja", ONE, sound())
    assert line_sounds.path_of("ja", ONE) is None
    monkeypatch.setattr(line_sounds, "CAP_BYTES", 5000)
    own.keep_heard(ON, "ja", ONE, sound())
    assert line_sounds.path_of("ja", ONE).endswith(".webm")
    own.keep_heard(ON, "ja", TWO, str(tmp_path / "gone.webm"))     # never raises: the hearing's run goes on


def test_nothing_of_a_video_leaves_a_file_in_the_library(monkeypatch):
    ids = _library("ja", [(ONE, "now")])
    _settings(monkeypatch)
    _ytdlp(monkeypatch)
    root = path_utils.get_data_path("ja")

    def files():
        return {os.path.join(d, n): os.path.getmtime(os.path.join(d, n)) for d, _s, names in os.walk(root) for n in names}
    before = files()
    assert _press(ids[ONE])["found"] and files() == before
