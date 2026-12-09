# SPDX-License-Identifier: GPL-3.0-or-later
"""bilibili.com in the transcript downloader, signed in as the learner (BILIBILI, 3.0.27; Sonic 2026-12-08, SCOPE B1-B8).

bilibili.com gives subtitles only to signed-in users, so a bilibili.com link is read only when the learner has chosen
a sign-in (a browser yt-dlp reads it from, or a cookies.txt file: `bilibili_cookies`) and ticked bilibili's own risk
box (`bilibili_risk_acknowledged`). What a wrong answer costs a learner:
- a call made without their yes, or signed in when they never chose it (their account, not only their address);
- the cookies file's place in the log (Send report zips the log), or bilibili's comments (danmaku) read as subtitles;
- a Chinese AI track with no punctuation joined into one endless "sentence";
- a video that lands where the library can't title it (`Bilibili/<uploader>/`, as YouTube's channels), or whose name
  loses its id (▶ and the report's link read it);
- bilibili.com asked again straight after it turned the computer away (HTTP 412), or YouTube held for bilibili's sake.

yt-dlp is faked one level below `_run_ytdlp` (`ytdlp_manager.run`), so the real turn, hold and flags run; never the
network. The subtitle files yt-dlp "writes" are real ones from tests/Test Resources (zh: night_market.srt; ja:
placed_episode.srt); the info JSON has the shape yt-dlp's BiliBili extractor gives (uploaded CC under its raw code,
bilibili's own speech recognition as `ai-zh`, the comments as `danmaku` XML).
"""
import json
import os

import pytest

from app import path_utils, youtube_hold
from modules.youtube_downloader import downloader as core
from modules.youtube_downloader import ytdlp_manager

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
RES = os.path.join(_ROOT, "tests", "Test Resources")

VIDEO = "https://www.bilibili.com/video/BV1GJ411x7h7"
PARTS = "https://www.bilibili.com/video/BV1Xx411c7mD"
SHARE = "【台北夜市美食探店-哔哩哔哩】 https://b23.tv/AbCd123"
YT = "https://www.youtube.com/watch?v=lecture0001"
FIREFOX = {"cookies": "firefox", "acknowledged": True}
UPLOADER = "夜市小吃日记"


def _srt(lang):
    name = os.path.join("zh", "night_market.srt") if lang == "zh" else os.path.join("ja", "placed_episode.srt")
    with open(os.path.join(RES, name), encoding="utf-8") as f:
        return f.read()


class Res:
    def __init__(self, stdout="", stderr=""):
        self.stdout, self.stderr, self.returncode = stdout, stderr, 0


@pytest.fixture
def ytdlp(monkeypatch, tmp_path):
    """yt-dlp faked at `ytdlp_manager.run`: each call's args recorded, its answer `box["answer"](args)`; the holds'
    records in a folder of the test's own."""
    persistent = tmp_path / "persistent"
    persistent.mkdir()
    monkeypatch.setattr(path_utils, "get_persistent_user_data_path", lambda *a, **k: str(persistent))
    monkeypatch.setattr(youtube_hold, "GAP_S", 0.0)
    monkeypatch.setattr(ytdlp_manager, "get_ytdlp_path", lambda: "yt-dlp.exe")
    box = {"calls": [], "answer": lambda args: Res()}

    def run(cmd, timeout, should_stop=None, tick=None, stop_on=None):
        box["calls"].append(cmd[1:])
        box.setdefault("stop_on", []).append(stop_on)
        return box["answer"](cmd[1:])
    monkeypatch.setattr(ytdlp_manager, "run", run)
    return box


def _info(vid="BV1GJ411x7h7", title="台北夜市一日游", uploader=UPLOADER, subs=None, url=VIDEO):
    return {"id": vid, "title": title, "uploader": uploader, "webpage_url": url, "upload_date": "20261101",
            "duration": 25,
            "subtitles": subs if subs is not None else {
                "zh-CN": [{"ext": "srt"}], "ai-zh": [{"ext": "srt"}], "danmaku": [{"ext": "xml"}]},
            "automatic_captions": {}}


def _answer(infos, lang="zh", stderr=""):
    """A probe returns the first info; a download writes each info's .info.json and its chosen tracks' files (the
    danmaku as XML, as yt-dlp writes it)."""
    def answer(args):
        if "-J" in args:
            return Res(stdout=json.dumps(infos[0], ensure_ascii=False))
        tmp = os.path.dirname(args[args.index("-o") + 1])
        for info in infos:
            with open(os.path.join(tmp, f"{info['id']}.info.json"), "w", encoding="utf-8") as f:
                json.dump(info, f, ensure_ascii=False)
            for code in info["subtitles"]:
                ext = "xml" if code == "danmaku" else "srt"
                with open(os.path.join(tmp, f"{info['id']}.{code}.{ext}"), "w", encoding="utf-8") as f:
                    f.write("<i>弹幕</i>" if code == "danmaku" else _srt(lang))
        return Res(stderr=stderr)
    return answer


def _processed(tmp_path):
    folder = tmp_path / "zh" / "Processed"
    folder.mkdir(parents=True)
    return str(folder)


def _txts(tmp_path):
    return sorted(os.path.relpath(os.path.join(d, n), tmp_path).replace(os.sep, "/")
                  for d, _s, names in os.walk(tmp_path) for n in names if n.endswith(".txt"))


# --- which links count, before anything is fetched ----------------------------------------------------------------- #

@pytest.mark.parametrize("url", [VIDEO, "https://m.bilibili.com/video/BV1GJ411x7h7", "https://b23.tv/AbCd123",
                                 "https://www.bilibili.com/video/BV1Xx411c7mD?p=2",
                                 "https://space.bilibili.com/12345/channel/collectiondetail?sid=678"])
def test_a_bilibili_com_link_is_one_the_downloader_takes(url):
    # why: setup's links box turns away what `is_supported` refuses; bilibili.com is a site of its own (its sign-in)
    assert core.site_of(url) == "bilibili.com"
    assert core.is_supported(url)


@pytest.mark.parametrize("url", ["www.bilibili.com/video/BV1GJ411x7h7", "b23.tv/AbCd123",
                                 "https://www.bilibili.com:443/video/BV1GJ411x7h7", "https://bilibili.com?p=1",
                                 "https://www.bilibili.com#top", "https://guest@www.bilibili.com/video/BV1GJ411x7h7",
                                 "HTTPS://WWW.BILIBILI.COM/video/BV1GJ411x7h7"])
def test_every_spelling_of_a_bilibili_com_link_meets_its_gate_and_its_own_turn(url, tmp_path, ytdlp):
    # why (s3 review): a link the host match missed was read as YouTube's — past bilibili's tick and sign-in, and off
    # its own pace and hold
    assert core.site_of(url) == "bilibili.com"
    assert core._held_site(["-J", url]) == youtube_hold.BILIBILI
    ytdlp["answer"] = lambda args: pytest.fail("yt-dlp asked for a bilibili.com link without the tick")
    log = []
    assert core.extract([url], _processed(tmp_path), lang="Chinese", log=log.append, bilibili=None)["errors"] == 1


@pytest.mark.parametrize("url", ["https://bilibili.com.evil.example/video/BV1GJ411x7h7", "https://notbilibili.com/x",
                                 "https://evil.example/?next=bilibili.com/video", "https://www.youtube.com/@bilibili"])
def test_a_lookalike_host_is_not_bilibili_com(url):
    assert core.site_of(url) != "bilibili.com" and core._held_site(["-J", url]) != youtube_hold.BILIBILI


def test_a_bilibili_com_refusal_with_no_hold_kept_is_said_as_bilibilis_never_youtubes(ytdlp):
    # why (s3 review): a 412 / 429 whose hold couldn't be written said "YouTube is turning requests away"
    said = core.plain_reason("ERROR: [BiliBili] BV1GJ411x7h7: HTTP Error 429: Too Many Requests", False,
                             youtube_hold.BILIBILI)
    assert said == core.BILIBILI_RATE_LIMITED and "YouTube" not in said


@pytest.mark.parametrize("text, link", [
    (SHARE, "https://b23.tv/AbCd123"),
    ("【台北夜市】 https://www.bilibili.com/video/BV1GJ411x7h7?share_source=copy_web",
     "https://www.bilibili.com/video/BV1GJ411x7h7?share_source=copy_web"),
    (VIDEO, VIDEO),
    ("  " + YT + "  ", YT),
    ("www.youtube.com/watch?v=lecture0001", "www.youtube.com/watch?v=lecture0001"),   # setup adds https:// itself
])
def test_the_share_buttons_text_gives_its_link(text, link):
    # why: bilibili's Share button copies 【title】 + the link; pasted as it is, the line was no link at all
    assert core.link_in(text) == link


def test_no_sign_in_chosen_turns_the_link_away_before_any_call_and_says_how(tmp_path, ytdlp):
    ytdlp["answer"] = lambda args: pytest.fail("yt-dlp asked for a bilibili.com link with no sign-in chosen")
    log = []
    summary = core.extract([VIDEO], _processed(tmp_path), lang="Chinese", log=log.append,
                           bilibili={"cookies": "", "acknowledged": True})
    assert summary["errors"] == 1 and summary["written"] == 0
    assert any("signed-in" in line and "⋯" in line for line in log), log


def test_no_tick_turns_the_link_away_before_any_call(tmp_path, ytdlp):
    # why: Sonic's B3 — its own tick, about the learner's account; a sign-in alone is no yes
    ytdlp["answer"] = lambda args: pytest.fail("yt-dlp asked for a bilibili.com link without the tick")
    log = []
    for access in ({"cookies": "firefox", "acknowledged": False}, None):
        summary = core.extract([VIDEO], str(tmp_path / "zh" / "Processed"), lang="Chinese", log=log.append,
                               bilibili=access)
        assert summary["errors"] == 1 and summary["written"] == 0
    assert any("bilibili account" in line for line in log), log


def test_setups_bare_www_link_is_made_a_link_before_the_gate_so_it_is_turned_away_too(tmp_path, ytdlp):
    # why (s3): setup makes a bare `www.…` line a link itself; made after the gate, a bilibili.com one passed it
    # unasked and was read with no tick (setup's first video, `first_only`)
    ytdlp["answer"] = lambda args: pytest.fail("yt-dlp asked for a bare bilibili.com link without the tick")
    log = []
    summary = core.extract(["www.bilibili.com/video/BV1GJ411x7h7"], _processed(tmp_path), lang="Chinese",
                           log=log.append, first_only=True, bilibili=None)
    assert summary["errors"] == 1 and summary["written"] == 0
    assert any("bilibili account" in line and "https://www.bilibili.com/video/BV1GJ411x7h7" in line for line in log)


def test_a_youtube_link_beside_it_still_goes_when_bilibili_is_turned_away(tmp_path, ytdlp):
    seen = []
    ytdlp["answer"] = lambda args: seen.append(args) or Res(stdout="null")
    core.extract([VIDEO, YT], _processed(tmp_path), lang="Chinese", log=lambda _l: None, bilibili=None)
    assert seen and all(YT in args and VIDEO not in args for args in seen)


# --- signed in: the flags, the tracks, the file ---------------------------------------------------------------------- #

def test_a_signed_in_video_comes_in_under_its_uploader_with_its_id_and_closed_sentences(tmp_path, ytdlp):
    ytdlp["answer"] = _answer([_info()])
    log = []
    summary = core.extract([VIDEO], _processed(tmp_path), lang="Chinese", log=log.append, bilibili=FIREFOX)
    assert summary["written"] == 1, log
    assert _txts(tmp_path) == [f"zh/Bilibili/{UPLOADER}/{UPLOADER} - 台北夜市一日游 [bilibili-BV1GJ411x7h7].txt"]
    path = tmp_path / "zh" / "Bilibili" / UPLOADER / f"{UPLOADER} - 台北夜市一日游 [bilibili-BV1GJ411x7h7].txt"
    text = path.read_text(encoding="utf-8")
    assert "Captions: Chinese (manual)" in text                 # the uploader's CC first
    assert "今天我们要去台北的夜市吃东西。" in text and "弹幕" not in text
    assert "<i>" not in text and "再来一杯珍珠奶茶。" in text
    side = json.loads((path.parent / (path.stem + path_utils.SIDECAR_SUFFIX)).read_text(encoding="utf-8"))
    assert side["url"] == VIDEO and side["cues"][0][1] == 1            # 00:00:01,200, kept in whole seconds
    # the file types as a bilibili video, so ▶ and the report link the page (P4, P6)
    assert path_utils.infer_source_type(path.name) == "bilibili"


def test_every_bilibili_com_call_is_signed_in_and_paced_and_never_asks_for_the_comments(tmp_path, ytdlp):
    ytdlp["answer"] = _answer([_info()])
    core.extract([VIDEO], _processed(tmp_path), lang="Chinese", log=lambda _l: None, bilibili=FIREFOX)
    assert len(ytdlp["calls"]) == 2                                 # the probe, the download
    for args in ytdlp["calls"]:
        assert args[args.index("--cookies-from-browser") + 1] == "firefox"
        assert args[args.index("--sleep-requests") + 1] == "0.75"
    download = ytdlp["calls"][1]
    langs = download[download.index("--sub-langs") + 1].split(",")
    assert "ai-zh" in langs and "zh-CN" in langs and "danmaku" not in langs and not any("*" in c for c in langs)
    assert "--write-auto-subs" not in download and "srt/best" in download
    assert "--no-warnings" not in download          # bilibili's "only available when logged in" must be heard


def test_a_youtube_call_never_carries_the_bilibili_sign_in(tmp_path, ytdlp):
    # why: the learner chose a sign-in for bilibili.com only; YouTube stays guest (Sonic's "No" to cookies for it)
    ytdlp["answer"] = lambda args: Res(stdout="null")
    core.extract([YT], _processed(tmp_path), lang="Japanese", log=lambda _l: None, bilibili=FIREFOX)
    assert ytdlp["calls"] and all("--cookies-from-browser" not in a and "--cookies" not in a for a in ytdlp["calls"])


def test_a_cookies_file_is_handed_to_yt_dlp_and_its_place_never_reaches_the_log(tmp_path, ytdlp):
    cookies = str(tmp_path / "私の書類" / "bilibili_cookies.txt")
    failing = (f"ERROR: [BiliBili] BV1GJ411x7h7: Unable to load cookies from {cookies}: "
               f"invalid Netscape format cookies file '{cookies}'")
    ytdlp["answer"] = lambda args: Res(stdout="null", stderr=failing)
    log = []
    core.extract([VIDEO], _processed(tmp_path), lang="Chinese", log=log.append,
                 bilibili={"cookies": cookies, "acknowledged": True})
    assert ytdlp["calls"][0][ytdlp["calls"][0].index("--cookies") + 1] == cookies
    assert log and not any(cookies in line or "私の書類" in line for line in log), log
    assert any("cookies.txt" in line for line in log), log


@pytest.mark.parametrize("form", [repr, lambda p: p.replace("\\", "/"), lambda p: p.replace("/", "\\")])
def test_the_cookies_files_place_is_taken_out_however_yt_dlp_writes_it(tmp_path, form):
    # why (s3 review): Python's own error text writes a Windows path as its repr — every backslash doubled
    # ("No such file or directory: 'C:\\\\Users\\\\…'"); the plain replace missed it, and the line reaches the log
    cookies = str(tmp_path / "私の書類" / "bilibili_cookies.txt")
    said = core._quiet(f"ERROR: [Errno 2] No such file or directory: {form(cookies)}", cookies)
    assert "私の書類" not in said and "your cookies.txt file" in said


def test_the_ai_track_is_taken_as_automatic_when_the_uploader_added_none(tmp_path, ytdlp):
    # why: Sonic's B4 — many bilibili videos have only bilibili's own speech recognition
    ytdlp["answer"] = _answer([_info(subs={"ai-zh": [{"ext": "srt"}], "danmaku": [{"ext": "xml"}]})])
    log = []
    core.extract([VIDEO], _processed(tmp_path), lang="Chinese", log=log.append, bilibili=FIREFOX)
    [name] = _txts(tmp_path)
    text = (tmp_path / name).read_text(encoding="utf-8")
    assert "Captions: Chinese (native auto)" in text and "牛肉麵非常有名" in text


@pytest.mark.parametrize("subs, want", [
    ({"zh-CN": 1, "ai-zh": 1, "danmaku": 1}, ("zh-CN", "manual")),
    ({"zh-Hans": 1, "ai-zh": 1}, ("zh-Hans", "manual")),
    ({"ai-zh": 1, "danmaku": 1}, ("ai-zh", "native auto")),
    ({"danmaku": 1}, (None, None)),                                 # the comments are never subtitles
    ({}, (None, None)),
])
def test_which_chinese_track_is_read(subs, want):
    assert core.resolve_caption({"subtitles": subs, "automatic_captions": {}}, core.LANGS["Chinese"]) == want


def test_a_japanese_video_reads_its_own_tracks_and_bilibilis_ai_one_last(tmp_path, ytdlp):
    ja = core.LANGS["Japanese"]
    assert core.resolve_caption({"subtitles": {"ja": 1, "ai-ja": 1}}, ja) == ("ja", "manual")
    assert core.resolve_caption({"subtitles": {"ai-ja": 1, "danmaku": 1}}, ja) == ("ai-ja", "native auto")
    ytdlp["answer"] = _answer([_info(title="夜の散歩", uploader="散歩ちゃんねる", subs={"ja": [{"ext": "srt"}]})],
                              lang="ja")
    folder = tmp_path / "ja" / "Processed"
    folder.mkdir(parents=True)
    summary = core.extract([VIDEO], str(folder), lang="Japanese", log=lambda _l: None, bilibili=FIREFOX)
    assert summary["written"] == 1
    assert _txts(tmp_path) == ["ja/Bilibili/散歩ちゃんねる/散歩ちゃんねる - 夜の散歩 [bilibili-BV1GJ411x7h7].txt"]


def test_a_multi_part_videos_parts_keep_their_part_in_the_id(tmp_path, ytdlp):
    parts = {"_type": "playlist", "id": "BV1Xx411c7mD", "title": "汉语课 第一课", "uploader": "王老师",
             "entries": [{"id": "BV1Xx411c7mD_p1"}, {"id": "BV1Xx411c7mD_p2"}]}
    infos = [_info("BV1Xx411c7mD_p1", "汉语课 第一课 p01 生词", "王老师", url=PARTS),
             _info("BV1Xx411c7mD_p2", "汉语课 第一课 p02 课文", "王老师", url=PARTS + "?p=2")]
    answer = _answer(infos)
    ytdlp["answer"] = lambda args: Res(stdout=json.dumps(parts, ensure_ascii=False)) if "-J" in args else answer(args)
    summary = core.extract([PARTS], _processed(tmp_path), lang="Chinese", log=lambda _l: None, bilibili=FIREFOX)
    assert summary["written"] == 2
    names = _txts(tmp_path)
    assert all(n.startswith("zh/Bilibili/王老师/汉语课 第一课/") for n in names), names
    assert [n.rsplit(" ", 1)[1] for n in names] == ["[bilibili-BV1Xx411c7mD_p1].txt", "[bilibili-BV1Xx411c7mD_p2].txt"]
    for name in names:
        assert path_utils.infer_source_type(name) == "bilibili"


def test_a_share_text_line_is_read_as_its_link(tmp_path, ytdlp):
    ytdlp["answer"] = _answer([_info()])
    summary = core.extract([SHARE], _processed(tmp_path), lang="Chinese", log=lambda _l: None, bilibili=FIREFOX)
    assert summary["written"] == 1
    assert ytdlp["calls"][0][-1] == "https://b23.tv/AbCd123"


def test_an_empty_collection_leaves_no_empty_folder(tmp_path, ytdlp):
    empty = {"_type": "playlist", "id": "678", "title": "空的合集", "uploader": UPLOADER, "entries": []}
    ytdlp["answer"] = lambda args: Res(stdout=json.dumps(empty, ensure_ascii=False)) if "-J" in args else Res()
    core.extract(["https://space.bilibili.com/12345/channel/collectiondetail?sid=678"], _processed(tmp_path),
                 lang="Chinese", log=lambda _l: None, bilibili=FIREFOX)
    assert not (tmp_path / "zh" / "Bilibili").exists() or not any((tmp_path / "zh" / "Bilibili").iterdir())


# --- the sign-in's troubles, in plain words ------------------------------------------------------------------------ #

def test_not_signed_in_any_more_is_said_once_in_plain_words(tmp_path, ytdlp):
    # why: yt-dlp only warns (no subtitles, no error) when the sign-in lapsed: every video would be "no captions"
    warning = "WARNING: [BiliBili] Subtitles are only available when logged in. Use --cookies-from-browser or --cookies"
    infos = [_info("BV1GJ411x7h7", subs={"danmaku": [{"ext": "xml"}]}),
             _info("BV1Xx411c7mD", "第二集", subs={"danmaku": [{"ext": "xml"}]})]
    ytdlp["answer"] = _answer(infos, stderr=warning + "\n" + warning)
    log = []
    core.extract([VIDEO], _processed(tmp_path), lang="Chinese", log=log.append, bilibili=FIREFOX)
    said = [line for line in log if "not signed in" in line]
    assert len(said) == 1, log


@pytest.mark.parametrize("stderr, words", [
    ("ERROR: Could not copy Chrome cookie database. See  https://github.com/yt-dlp/yt-dlp/issues/7271", "open"),
    ("ERROR: Failed to decrypt with DPAPI. See  https://github.com/yt-dlp/yt-dlp/issues/10927", "decrypt"),
    ("ERROR: could not find firefox cookies database in C:\\Users\\學生\\AppData\\Roaming\\Mozilla", "Firefox"),
])
def test_a_sign_in_that_cant_be_read_is_said_plainly(tmp_path, ytdlp, stderr, words):
    ytdlp["answer"] = lambda args: Res(stdout="null", stderr=stderr)
    log = []
    core.extract([VIDEO], _processed(tmp_path), lang="Chinese", log=log.append, bilibili=FIREFOX)
    assert any(words in line for line in log), log
    assert not any("學生" in line for line in log)


# --- pacing and the hold, by site (P8) ------------------------------------------------------------------------------ #

def test_bilibilis_refusal_holds_bilibili_com_for_a_day_and_never_youtube(tmp_path, ytdlp):
    refused = "ERROR: [BiliBili] BV1GJ411x7h7: Unable to download JSON metadata: HTTP Error 412: Precondition Failed"
    ytdlp["answer"] = lambda args: Res(stdout="null", stderr=refused)
    log = []
    core.extract([VIDEO], _processed(tmp_path), lang="Chinese", log=log.append, bilibili=FIREFOX)
    assert youtube_hold.held(site=youtube_hold.BILIBILI) is not None
    assert youtube_hold.held() is None                               # YouTube isn't held for bilibili's sake
    assert any(youtube_hold.is_words(line) for line in log), log
    ytdlp["calls"].clear()
    log.clear()
    core.extract([VIDEO, YT], str(tmp_path / "zh" / "Processed"), lang="Chinese", log=log.append, bilibili=FIREFOX)
    assert ytdlp["calls"] and all(VIDEO not in args for args in ytdlp["calls"])     # held: no bilibili.com call
    assert sum(youtube_hold.is_words(line) for line in log) == 1, log


def test_a_bilibili_com_call_takes_bilibilis_own_turn_and_a_youtube_hold_never_stops_it(tmp_path, ytdlp, monkeypatch):
    youtube_hold.hold()                                              # YouTube's bot check met earlier
    sites = []
    real = youtube_hold.turn

    def turn(*a, site="youtube", **k):
        sites.append(site)
        return real(*a, site=site, **k)
    monkeypatch.setattr(youtube_hold, "turn", turn)
    ytdlp["answer"] = _answer([_info()])
    summary = core.extract([VIDEO], _processed(tmp_path), lang="Chinese", log=lambda _l: None, bilibili=FIREFOX)
    assert summary["written"] == 1
    assert sites == [youtube_hold.BILIBILI, youtube_hold.BILIBILI]


def test_plan_buckets_puts_bilibili_com_beside_youtube_by_uploader(tmp_path):
    processed = str(tmp_path / "zh" / "Processed")
    lst = {"_type": "playlist", "id": "678", "title": "夜市合集", "uploader": UPLOADER, "entries": [{}]}
    buckets = dict((tuple(u), os.path.relpath(t, tmp_path).replace(os.sep, "/")) for u, t in core.plan_buckets([
        (VIDEO, _info()), ("https://b23.tv/AbCd123", _info("BV1Xx411c7mD", uploader=None)),
        ("https://space.bilibili.com/12345/channel/collectiondetail?sid=678", lst),
        ("https://www.bilibili.tv/en/play/2410703/30646923", {"id": "30646923", "title": "E7"}),
    ], processed))
    assert buckets[(VIDEO,)] == f"zh/Bilibili/{UPLOADER}"
    assert buckets[("https://b23.tv/AbCd123",)] == "zh/Bilibili"
    assert buckets[("https://space.bilibili.com/12345/channel/collectiondetail?sid=678",)] == \
        f"zh/Bilibili/{UPLOADER}/夜市合集"
    assert buckets[("https://www.bilibili.tv/en/play/2410703/30646923",)] == "zh/Processed"   # bilibili.tv as before
