"""BILIBILI s2 (Plan B, the lead 2026-12-08): a bilibili.com title's video for its cards, fetched by the YouTube
downloader's own yt-dlp signed in as the learner (Anki Miner's `fetch` takes YouTube links only), its picture and sound
joined by Anki Miner's own bundled ffmpeg, at most 720 high, into Connect's one folder for the job — and gone after, as
YouTube's (`app/connect/online.py` `fetch_bilibili`, `modules/youtube_downloader/downloader.py` `fetch_video`,
`runner.Steps._download_bilibili`).

What a wrong answer costs a learner:
- a call made signed in as them without bilibili's own tick and a sign-in they chose (their account), or YouTube's
  tick asked of a learner who never touches YouTube;
- the cookies file's place in a *Needs you* line or the log (Send report zips the log);
- the comments (danmaku) taken as the card's subtitle, or a half-joined stream (picture without sound) mined;
- bilibili.com asked again straight after it turned the computer away (HTTP 412), or YouTube held for bilibili's sake;
- a video left on the disk, or a Stop that takes minutes.

yt-dlp is faked at `ytdlp_manager.run` (the real turn, hold and flags run; never the network): the files it "writes"
are a real Chinese subtitle (tests/Test Resources/zh/night_market.srt) and a Japanese one (ja/placed_episode.srt),
the info JSON in the shape yt-dlp's BiliBili extractor gives (uploaded CC under its raw code, bilibili's own speech
recognition as `ai-zh`, the comments as `danmaku` XML).
"""
import json
import logging
import os
import subprocess
import sys
import time

import pytest

from app import path_utils, youtube_hold
from app.connect import anki_miner, clips, online, runner, stopping

pytest.importorskip("modules.youtube_downloader.downloader")
from modules.youtube_downloader import downloader, ytdlp_manager                    # noqa: E402

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RES = os.path.join(_ROOT, "tests", "Test Resources")

BV = "BV1GJ411x7h7"
LINK = f"https://www.bilibili.com/video/{BV}"
COOKIES = r"C:\Users\learner\Documents\bilibili-cookies.txt"
QUICK = 4.0


def _srt(lang):
    name = os.path.join("zh", "night_market.srt") if lang == "zh" else os.path.join("ja", "placed_episode.srt")
    with open(os.path.join(RES, name), encoding="utf-8") as f:
        return f.read()


def _info(vid=BV, subs=None, sizes=(6_000_000, 1_000_000)):
    return {"id": vid, "title": "台北夜市一日游", "uploader": "夜市小吃日记", "webpage_url": LINK,
            "subtitles": subs if subs is not None else {
                "zh-CN": [{"ext": "srt"}], "ai-zh": [{"ext": "srt"}], "danmaku": [{"ext": "xml"}]},
            "automatic_captions": {},
            "requested_formats": [{"format_id": "30064", "height": 720, "filesize": sizes[0]},
                                  {"format_id": "30280", "filesize_approx": sizes[1]}]}


class Res:
    def __init__(self, stderr="", returncode=0):
        self.stdout, self.stderr, self.returncode = "", stderr, returncode


def _out(args):
    return os.path.dirname(args[args.index("-o") + 1])


def _writes(info=None, lang="zh", merged=True, stderr="", parts=False):
    """yt-dlp's answer to a fetch: the info JSON, the merged video (or only its two streams, a merge that failed), every
    subtitle track the call asked for that the video has (the danmaku as XML)."""
    def answer(args, tick=None):
        here, got = _out(args), info if info is not None else _info()
        os.makedirs(here, exist_ok=True)
        with open(os.path.join(here, f"{got['id']}.info.json"), "w", encoding="utf-8") as f:
            json.dump(got, f, ensure_ascii=False)
        if tick is not None:
            tick()
        if merged:
            with open(os.path.join(here, f"{got['id']}.mkv"), "wb") as f:
                f.write(b"\x1aE\xdf\xa3" + b"\0" * 64)
        if parts:
            for name in (f"{got['id']}.f30064.mp4", f"{got['id']}.f30280.m4a"):
                with open(os.path.join(here, name), "wb") as f:
                    f.write(b"\0" * 32)
        asked = args[args.index("--sub-langs") + 1].split(",") if "--sub-langs" in args else []
        for code in got.get("subtitles") or {}:
            if code in asked:
                ext = "xml" if code == "danmaku" else "srt"
                with open(os.path.join(here, f"{got['id']}.{code}.{ext}"), "w", encoding="utf-8") as f:
                    f.write("<i>弹幕</i>" if code == "danmaku" else _srt(lang))
        return Res(stderr)
    return answer


@pytest.fixture
def ytdlp(monkeypatch, tmp_path):
    """yt-dlp faked at `ytdlp_manager.run`: each call's args kept, its answer `box["answer"](args, tick)`; the holds'
    records in a folder of the test's own; the downloader's yt-dlp folder a stand-in."""
    persistent = tmp_path / "persistent"
    persistent.mkdir()
    monkeypatch.setattr(path_utils, "get_persistent_user_data_path", lambda *a, **k: str(persistent))
    monkeypatch.setattr(youtube_hold, "GAP_S", 0.0)
    monkeypatch.setattr(ytdlp_manager, "get_ytdlp_path", lambda: "yt-dlp.exe")
    monkeypatch.setattr(online, "ytdlp_folder", lambda: str(tmp_path / "surasura-bin"))
    box = {"calls": [], "answer": _writes()}

    def run(cmd, timeout, should_stop=None, tick=None, stop_on=None):
        box["calls"].append(cmd[1:])
        res = box["answer"](cmd[1:], tick)
        if stop_on is not None and stop_on(res.stderr):
            pass                                    # (the real run ends the child: here it had already ended)
        return res
    monkeypatch.setattr(ytdlp_manager, "run", run)
    return box


FFMPEG = os.path.join("C:\\", "Program Files", "Anki Miner", "_internal", "bin")


def _fetch(lang="zh", job=7, login=COOKIES, **kw):
    return online.fetch_bilibili(lang, job, LINK, login, FFMPEG, **kw)


# --- the fetch ------------------------------------------------------------------------------------------------------ #
def test_a_bilibili_video_lands_in_the_jobs_folder_with_its_uploaders_subtitle_never_the_comments(ytdlp):
    # why: the card's words come from the uploader's CC (as the library's transcript did), never the danmaku; the
    # video and its subtitle only inside Connect's own folder for the job, which drop takes whole
    video, subtitle = _fetch()
    here = online.place(7)
    assert os.path.commonpath([video, here]) == here and os.path.commonpath([subtitle, here]) == here
    assert video.endswith(f"{BV}.mkv") and subtitle.endswith(f"{BV}.zh-CN.srt")
    from app import cues
    assert [c.text for c in cues.read(subtitle, "zh")][:2] == ["大家好，歡迎回到我的頻道。", "今天我们要去台北的夜市吃东西。"]
    assert online.drop(7) and not os.path.exists(here)


def test_the_call_is_signed_in_capped_at_720_and_joined_by_anki_miners_ffmpeg(ytdlp):
    # why: Plan B — bilibili serves picture and sound apart; only Anki Miner's bundled ffmpeg joins them, and the
    # quality is Anki Miner's own cap
    _fetch(login="firefox")
    args = ytdlp["calls"][0]
    assert args[args.index("--cookies-from-browser") + 1] == "firefox"
    assert args[args.index("--ffmpeg-location") + 1] == FFMPEG
    fmt = args[args.index("-f") + 1]
    assert "height<=720" in fmt and "+ba" in fmt, fmt
    assert "--no-playlist" in args and args[-1] == LINK
    assert "danmaku" not in args[args.index("--sub-langs") + 1]
    assert "--write-auto-subs" not in args, "bilibili files its AI track among the subtitles, by name"


def test_with_only_bilibilis_own_ai_track_that_is_the_subtitle(ytdlp):
    ytdlp["answer"] = _writes(_info(subs={"ai-zh": [{"ext": "srt"}], "danmaku": [{"ext": "xml"}]}))
    _video, subtitle = _fetch()
    assert subtitle.endswith(f"{BV}.ai-zh.srt")


def test_japanese_takes_its_own_track(ytdlp):
    ytdlp["answer"] = _writes(_info(subs={"ja": [{"ext": "srt"}], "zh-CN": [{"ext": "srt"}]}), lang="ja")
    _video, subtitle = _fetch(lang="ja")
    assert subtitle.endswith(f"{BV}.ja.srt")
    from app import cues
    assert cues.read(subtitle, "ja"), "a real Japanese subtitle read back"


def test_a_merge_that_failed_never_hands_on_one_stream(ytdlp):
    # why: a picture without its sound (or the reverse) would make silent cards
    ytdlp["answer"] = _writes(merged=False, parts=True, stderr="ERROR: Postprocessing: ffmpeg exited with code 1")
    with pytest.raises(online.Trouble) as raised:
        _fetch()
    assert not raised.value.standing and "f30064" not in raised.value.say


def test_a_refusal_holds_bilibili_and_never_youtube(ytdlp):
    # why: HTTP 412 is bilibili's risk control; asking again at once makes it worse; YouTube is another site
    ytdlp["answer"] = lambda args, tick=None: Res("ERROR: [BiliBili] BV1GJ411x7h7: Unable to download JSON metadata: "
                                                  "HTTP Error 412: Precondition Failed", 1)
    with pytest.raises(online.Trouble) as raised:
        _fetch()
    assert raised.value.standing and youtube_hold.is_words(raised.value.say)
    assert youtube_hold.held(site=youtube_hold.BILIBILI) and youtube_hold.held() is None
    with pytest.raises(online.Trouble):
        _fetch(job=8)
    assert len(ytdlp["calls"]) == 1, "held: nothing asked again"


def test_a_sign_in_yt_dlp_cant_read_is_said_without_the_files_place(ytdlp):
    ytdlp["answer"] = lambda args, tick=None: Res(f"ERROR: '{COOKIES}' does not look like a Netscape format cookies "
                                                  f"file", 1)
    with pytest.raises(online.Trouble) as raised:
        _fetch()
    assert raised.value.standing and "cookies.txt" in raised.value.say
    assert COOKIES not in raised.value.say and "learner" not in raised.value.say


def test_not_signed_in_any_more_is_said_once_for_the_language(ytdlp):
    # why: a lapsed sign-in gives the video with no subtitles: every other bilibili.com video would meet it too
    ytdlp["answer"] = _writes(_info(subs={"danmaku": [{"ext": "xml"}]}),
                              stderr="WARNING: [BiliBili] Subtitles are only available when logged in. Use --cookies")
    with pytest.raises(online.Trouble) as raised:
        _fetch()
    assert raised.value.say == online.BILIBILI_NOT_SIGNED_IN and raised.value.standing


def test_a_video_with_no_subtitle_in_its_language_is_its_own_trouble(ytdlp):
    ytdlp["answer"] = _writes(_info(subs={"en": [{"ext": "srt"}], "danmaku": [{"ext": "xml"}]}))
    with pytest.raises(online.Trouble) as raised:
        _fetch()
    assert raised.value.say == online.BILIBILI_NO_SUBTITLE and not raised.value.standing


@pytest.mark.parametrize("stderr, words, standing", [
    ("ERROR: [BiliBili] BV1GJ411x7h7: Unable to download webpage: <urlopen error [Errno 11001] getaddrinfo failed>",
     "BILIBILI_OFFLINE", True),
    ("ERROR: [BiliBili] BV1GJ411x7h7: This video does not exist", "BILIBILI_GONE", False),
], ids=["offline", "gone"])
def test_bilibilis_troubles_are_said_as_bilibilis_never_youtubes(ytdlp, stderr, words, standing):
    ytdlp["answer"] = lambda args, tick=None: Res(stderr, 1)
    with pytest.raises(online.Trouble) as raised:
        _fetch()
    assert raised.value.say == getattr(online, words) and raised.value.standing is standing
    assert "YouTube" not in raised.value.say


def test_held_before_any_call_and_no_room_before_any_call(ytdlp, monkeypatch):
    youtube_hold.hold(site=youtube_hold.BILIBILI)
    with pytest.raises(online.Trouble) as raised:
        _fetch()
    assert raised.value.standing and youtube_hold.is_words(raised.value.say)
    monkeypatch.setattr(youtube_hold, "held", lambda now=None, site=youtube_hold.YOUTUBE: None)
    monkeypatch.setattr(online, "room", lambda path=None, need=online.FLOOR: False)
    with pytest.raises(online.Trouble) as raised:
        _fetch()
    assert raised.value.say == online.NO_ROOM and ytdlp["calls"] == []


def test_without_the_downloaders_ytdlp_it_is_said_once(ytdlp, monkeypatch):
    monkeypatch.setattr(online, "ytdlp_folder", lambda: None)
    with pytest.raises(online.Trouble) as raised:
        _fetch()
    assert raised.value.say == online.NO_YTDLP and raised.value.standing and ytdlp["calls"] == []


def test_the_download_percent_is_read_from_the_files_as_they_grow(ytdlp):
    # why: the row says *Downloading its video (n%)* as YouTube's does
    seen = []

    def answer(args, tick=None):
        here = _out(args)
        os.makedirs(here, exist_ok=True)
        with open(os.path.join(here, f"{BV}.info.json"), "w", encoding="utf-8") as f:
            json.dump(_info(sizes=(3_000, 1_000)), f)
        with open(os.path.join(here, f"{BV}.f30064.mp4.part"), "wb") as f:
            f.write(b"\0" * 2_000)
        tick()
        return _writes()(args)
    ytdlp["answer"] = answer
    _fetch(on_progress=seen.append)
    assert seen == [50], seen


def test_a_stop_ends_the_download_within_seconds(ytdlp, monkeypatch):
    # why: Michi-X's rule — Stop is quick: a real child (a stand-in that would run 30 s), ended by the real poll
    started = []

    def run(cmd, timeout, should_stop=None, tick=None, stop_on=None):
        started.append(time.monotonic())
        child = [sys.executable, "-c", "import time; time.sleep(30)"]
        return _REAL_RUN(child, timeout, should_stop=should_stop, tick=None, stop_on=stop_on)
    monkeypatch.setattr(ytdlp_manager, "run", run)
    with stopping.watching(lambda: bool(started)):
        with pytest.raises(stopping.Stopped):
            _fetch(job=9)
    assert time.monotonic() - started[0] < QUICK
    assert online.drop(9) and not os.path.exists(online.place(9))


_REAL_RUN = ytdlp_manager.run                   # (read at import: the fixture fakes it later)


def test_the_cookies_files_place_is_never_logged(ytdlp, caplog):
    ytdlp["answer"] = lambda args, tick=None: Res(f"ERROR: [BiliBili] BV1GJ411x7h7: something new went wrong reading "
                                                  f"{COOKIES}", 1)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(online.Trouble) as raised:
            _fetch()
    assert COOKIES not in raised.value.say and COOKIES not in caplog.text


# --- the site a title's link names ---------------------------------------------------------------------------------- #
def test_of_names_a_bilibili_com_title_by_its_links_site(monkeypatch):
    from app.services import play
    item = {"source_type": "bilibili", "rel_path": f"Bilibili/夜市小吃日记/台北夜市一日游 [bilibili-{BV}].txt"}
    monkeypatch.setattr(play, "online_link", lambda language, rel, record=None: (LINK, None))
    assert online.of("zh", item)["site"] == online.BILIBILI_COM
    monkeypatch.setattr(play, "online_link",
                        lambda language, rel, record=None: ("https://www.bilibili.tv/en/video/4789", None))
    assert online.of("zh", item)["site"] == "bilibili", "bilibili.tv's stays as it was"


# --- Steps.download: bilibili's own tick and sign-in, Anki Miner's ffmpeg ------------------------------------------- #
JOB = {"id": 31, "item_id": 5, "tag": "u-31"}
WEB = {"site": "bilibili.com", "url": LINK, "names": ["夜市小吃日记", f"台北夜市一日游 [bilibili-{BV}]"],
       "captions": "manual"}


@pytest.fixture
def steps(fake_miner, monkeypatch, tmp_path, ytdlp):
    s = runner.Steps({"connect_anki_miner_path": fake_miner.path})
    settings = {"youtube_risk_acknowledged": False, "bilibili_risk_acknowledged": True, "bilibili_cookies": "firefox"}
    monkeypatch.setattr(s, "_settings", lambda lang: dict(settings, target_language=lang))
    monkeypatch.setattr(s, "title", lambda lang, job: "台北夜市一日游")
    binaries = tmp_path / "am" / "_internal" / "bin"
    binaries.mkdir(parents=True)
    found = (str(binaries / "ffmpeg.exe"), str(binaries / "ffprobe.exe"))
    monkeypatch.setattr(clips, "_binaries", lambda miner: found)
    s.test_settings, s.test_binaries = settings, str(binaries)
    return s


def test_steps_fetch_a_bilibili_title_with_bilibilis_tick_never_youtubes(steps, ytdlp, fake_miner):
    # why (the lead's ruling): a Chinese learner may never touch YouTube — bilibili's own tick and sign-in are the yes
    got = steps.download("zh", JOB, WEB)
    assert got and got[0].endswith(".mkv") and got[1].endswith(".zh-CN.srt")
    args = ytdlp["calls"][0]
    assert args[args.index("--ffmpeg-location") + 1] == steps.test_binaries
    assert steps.fetched_with[str(JOB["id"])] == online.SITE_CAPTIONS, "never the YouTube captions note"
    assert "fetch" not in fake_miner.commands(), "Anki Miner's API fetch is never asked for a bilibili.com link"
    assert steps.download("zh", JOB, WEB) == got and len(ytdlp["calls"]) == 1, "kept for the job this run"
    steps.drop_online(JOB)
    assert not os.path.exists(online.place(JOB["id"]))


@pytest.mark.parametrize("key, value, words", [
    ("bilibili_risk_acknowledged", False, "BILIBILI_NOT_TICKED"),
    ("bilibili_cookies", "", "BILIBILI_NO_LOGIN"),
], ids=["no-tick", "no-sign-in"])
def test_without_bilibilis_tick_or_a_sign_in_nothing_is_fetched(steps, ytdlp, key, value, words):
    steps.test_settings[key] = value
    steps.test_settings["youtube_risk_acknowledged"] = True                     # (YouTube's tick is never enough)
    with pytest.raises(runner.Needs) as raised:
        steps.download("zh", JOB, WEB)
    assert raised.value.say == getattr(online, words) and raised.value.standing
    assert ytdlp["calls"] == []


def test_an_anki_miner_with_no_ffmpeg_of_its_own_says_it_cant_be_made_yet(steps, ytdlp, monkeypatch):
    # why: a source checkout of Anki Miner has no bundled ffmpeg; Surasura ships none: said plainly, as bilibili.tv's
    monkeypatch.setattr(clips, "_binaries", lambda miner: None)
    with pytest.raises(runner.Needs) as raised:
        steps.download("zh", JOB, WEB)
    assert raised.value.say == f"台北夜市一日游: {online.BILIBILI_NO_FFMPEG}" and raised.value.once
    assert ytdlp["calls"] == []


def test_no_anki_miner_is_none(steps, ytdlp, monkeypatch):
    monkeypatch.setattr(anki_miner, "find", lambda loaded: None)
    assert steps.download("zh", JOB, WEB) is None and ytdlp["calls"] == []


def test_bilibilis_standing_trouble_stops_its_other_fetches_this_run_but_not_youtubes(steps, ytdlp):
    ytdlp["answer"] = lambda args, tick=None: Res("ERROR: [BiliBili] BV1GJ411x7h7: Unable to download webpage: "
                                                  "<urlopen error timed out>", 1)
    with pytest.raises(runner.Needs) as raised:
        steps.download("zh", JOB, WEB)
    assert raised.value.say == online.BILIBILI_OFFLINE and raised.value.standing
    with pytest.raises(runner.Needs):
        steps.download("zh", dict(JOB, id=32), WEB)
    assert len(ytdlp["calls"]) == 1, "no other bilibili.com video asked this run"
    held = getattr(steps, "_online_trouble", {})
    assert held.get("zh") is None, "YouTube's titles are still tried"


def test_youtubes_trouble_this_run_never_stops_a_bilibili_fetch(steps, ytdlp):
    steps._online_trouble = {"zh": online.BOT}
    assert steps.download("zh", JOB, WEB)


def test_a_bilibili_tv_title_is_told_plainly_whatever_youtubes_tick(steps, ytdlp):
    # why: bilibili.tv is never fetched: its own words, never "tick YouTube's risks"
    with pytest.raises(runner.Needs) as raised:
        steps.download("zh", JOB, dict(WEB, site="bilibili", url="https://www.bilibili.tv/en/video/4789"))
    assert raised.value.say.endswith(online.BILIBILI) and not raised.value.standing
    assert ytdlp["calls"] == []


def test_a_stop_while_bilibili_downloads_is_never_a_needs(steps, monkeypatch):
    def run(cmd, timeout, should_stop=None, tick=None, stop_on=None):
        raise ytdlp_manager.Stopped()
    monkeypatch.setattr(ytdlp_manager, "run", run)
    with pytest.raises(stopping.Stopped):
        steps.download("zh", JOB, WEB)


def test_an_update_staged_mid_download_is_the_updates_wait(steps, monkeypatch):
    monkeypatch.setattr(steps, "update_staged", lambda: True)

    def run(cmd, timeout, should_stop=None, tick=None, stop_on=None):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if should_stop():
                raise ytdlp_manager.Stopped()
            time.sleep(0.01)
        raise AssertionError("never asked to end")
    monkeypatch.setattr(ytdlp_manager, "run", run)
    with pytest.raises(runner.Wait) as raised:
        steps.download("zh", JOB, WEB)
    assert raised.value.reason == runner.STOPPED_FOR_UPDATE


def test_a_timeout_is_its_own_trouble(steps, monkeypatch):
    def run(cmd, timeout, should_stop=None, tick=None, stop_on=None):
        raise subprocess.TimeoutExpired(cmd, timeout)
    monkeypatch.setattr(ytdlp_manager, "run", run)
    with pytest.raises(runner.Needs) as raised:
        steps.download("zh", JOB, WEB)
    assert not raised.value.standing and raised.value.say.startswith("台北夜市一日游: ")
