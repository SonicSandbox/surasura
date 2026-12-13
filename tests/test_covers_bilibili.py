"""BILIBILI s2 (SCOPE P7, Sonic's B6 yes 2026-12-08): a bilibili.com title's cover is its video's thumbnail, from
bilibili's image server, only while *Download covers* (`covers_download`) is on — as a YouTube title's is YouTube's.

What a wrong answer costs a learner:
- a request to bilibili while they never said yes to covers, or to any server but bilibili's image server (the
  thumbnail's address comes from yt-dlp's answer, so it is checked, never trusted);
- a cover that replaces the one they chose, or the poster beside their files (the store's B2 rule holds for this source
  too), or that *Remove downloaded covers* can't take away;
- a bilibili.tv title (no thumbnail kept) or a title with no address asked anything at all.

The network is blocked as in tests/test_covers_online.py (its guard and its fake server on 127.0.0.1, which plays
bilibili's image server); the transcript and its cue sidecar are the downloader's own shape, Chinese and Japanese titles.
"""
import json
import os

import pytest

from app import path_utils
from app.services import covers as C
from app.services import covers_online as O
from tests.test_covers_online import AniList, Pen, anilist, blocked, fetcher, want       # noqa: F401  (fixtures)
from tests.test_library_store_support import LANGUAGES, migrated

BV = "BV1GJ411x7h7"


def _title(language, folder, name, thumbnail):
    """A bilibili.com transcript and its cue sidecar in the language's data folder (the downloader's files) -> its
    rel path."""
    rel = f"Bilibili/{folder}/{name} [bilibili-{BV}].txt"
    path = os.path.join(path_utils.get_data_path(language), *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("大家好，歡迎回到我的頻道。今天我们要去台北的夜市吃东西。\n")
    side = {"video_id": BV, "url": f"https://www.bilibili.com/video/{BV}", "title": name, "cues": [["大家好", 1]]}
    if thumbnail is not None:
        side["thumbnail"] = thumbnail
    with open(os.path.splitext(path)[0] + path_utils.SIDECAR_SUFFIX, "w", encoding="utf-8") as f:
        json.dump(side, f, ensure_ascii=False)
    return rel


def _want(rel, id_=7, title="台北夜市一日游", **kw):
    return O.Want(id_, title, None, None, "bilibili", None, kw.get("source"), kw.get("ref"), kw.get("path"),
                  kw.get("locked", False), (rel,))


@pytest.mark.parametrize("language, folder, name", [("zh", "夜市小吃日记", "台北夜市一日游"),
                                                    ("ja", "ゆっくり日本語", "第3話 天気の話")])
def test_a_bilibili_titles_cover_is_its_thumbnail_only_with_the_switch_on(anilist, language, folder, name):
    rel = _title(language, folder, name, f"{anilist.base}/bfs/archive/{BV}.jpg")
    pen = Pen()
    off = fetcher(pen, anilist, on=False, language=language, bilibili_hosts=("127.0.0.1",))
    assert off.want([_want(rel)]) == 0 and off.run_once() == 0 and anilist.gets == []
    on = fetcher(pen, anilist, language=language, bilibili_hosts=("127.0.0.1",))
    assert on.want([_want(rel)]) == 1 and on.run_once() == 1
    assert [p for p, _h in anilist.gets] == [f"/bfs/archive/{BV}.jpg"] and anilist.posts == [], "never AniList"
    assert pen.covers[0][1:3] == ("bilibili", BV) and pen.covers[0][3].startswith("cache:") and pen.covers[0][5]


def test_a_thumbnail_anywhere_but_bilibilis_image_server_is_never_fetched(anilist, blocked):
    rel = _title("zh", "夜市小吃日记", "台北夜市一日游", "https://evil.example/cover.jpg")
    pen = Pen()
    f = fetcher(pen, anilist, language="zh")                    # (bilibili's real image server only: hdslb.com)
    assert f.want([_want(rel)]) == 1 and f.run_once() == 0
    assert pen.covers == [] and anilist.gets == [] and blocked == []


def test_no_thumbnail_kept_asks_nothing(anilist):
    rel = _title("zh", "夜市小吃日记", "台北夜市一日游", None)
    pen = Pen()
    f = fetcher(pen, anilist, language="zh", bilibili_hosts=("127.0.0.1",))
    f.want([_want(rel)])
    assert f.run_once() == 0 and anilist.gets == [] and pen.covers == []


def test_bilibilis_image_server_is_asked_over_https():
    # why: yt-dlp gives bilibili's thumbnails as http://i0.hdslb.com/…; the covers never ask over plain http
    assert O.bilibili_image("http://i0.hdslb.com/bfs/archive/abc.jpg") == "https://i0.hdslb.com/bfs/archive/abc.jpg"
    assert O.bilibili_image("https://i2.hdslb.com/bfs/archive/abc.png") == "https://i2.hdslb.com/bfs/archive/abc.png"
    assert O.bilibili_image("http://example.com/abc.jpg") == "http://example.com/abc.jpg", "left for the gate to refuse"
    f = O.Fetcher("zh", Pen())
    assert f._allowed("https://i0.hdslb.com/bfs/archive/abc.jpg") and not f._allowed("http://i0.hdslb.com/x.jpg")
    assert not f._allowed("https://hdslb.com.evil.example/x.jpg")


def test_only_a_bilibili_com_title_is_fetchable_never_bilibili_tv_or_one_with_no_id():
    assert O.fetchable(_want(f"Bilibili/夜市小吃日记/台北夜市一日游 [bilibili-{BV}].txt"))
    assert O.fetchable(_want(f"Bilibili/夜市小吃日记/合集 第2集 [bilibili-{BV}_p2].txt")), "a part of a video"
    assert not O.fetchable(_want("Processed/某剧 第1集 [bilibili-4789].txt")), "bilibili.tv keeps no thumbnail"
    assert not O.fetchable(_want("NOW/某视频 [BV1xx411c7mD].srt"))
    assert not O.fetchable(_want(f"Bilibili/夜市小吃日记/台北夜市一日游 [bilibili-{BV}].txt", source="user",
                                 path="user:mine.png", locked=True))
    assert O.fetchable(_want(f"Bilibili/x/y [bilibili-{BV}].txt", source="bilibili", path=None)), \
        "its own record whose file *Remove downloaded covers* took is asked again"


def test_the_sidecar_keeps_a_bilibili_com_videos_thumbnail_and_only_its():
    downloader = pytest.importorskip("modules.youtube_downloader.downloader")
    info = {"id": BV, "title": "台北夜市一日游", "webpage_url": f"https://www.bilibili.com/video/{BV}",
            "thumbnail": "http://i0.hdslb.com/bfs/archive/abc.jpg"}
    assert downloader.build_sidecar(info, [("大家好", 1.2)])["thumbnail"] == "http://i0.hdslb.com/bfs/archive/abc.jpg"
    yt = dict(info, id="dQw4w9WgXcQ", webpage_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
              thumbnail="https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg")
    assert "thumbnail" not in downloader.build_sidecar(yt, [("今日は", 1.0)]), "YouTube's is built from its id"
    tv = dict(info, id="2045661", webpage_url="https://www.bilibili.tv/en/video/2045661",
              thumbnail="https://pic.bstarstatic.com/ugc/abc.jpg")
    assert "thumbnail" not in downloader.build_sidecar(tv, [("你好", 1.0)]), "bilibili.tv's is never asked"
    odd = dict(info, thumbnail=["http://i0.hdslb.com/bfs/archive/abc.jpg"])
    assert "thumbnail" not in downloader.build_sidecar(odd, [("大家好", 1.2)]), "an address, or nothing"


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_store_takes_a_bilibili_cover_never_over_disk_art_and_forgets_it_with_the_rest(language):
    store = migrated(language)
    work = store.item(store.ids("now")[0])["work_id"]
    assert store.set_cover(work, "bilibili", ref=BV, path=f"cache:bilibili-{BV}.jpg") is not None
    assert store.forget_downloaded_covers() == [work], "*Remove downloaded covers* takes it"
    other = store.item(store.ids("now")[1])["work_id"]
    assert store.set_cover(other, "file", ref="NOW/poster.jpg") is not None
    assert store.set_cover(other, "bilibili", ref=BV, path=f"cache:bilibili-{BV}.jpg") is None, "disk art first (B2)"
    store.close()


def test_the_window_asks_again_for_a_bilibili_cover_whose_file_went():
    pytest.importorskip("PyQt6")
    from app.qt import covers as QC
    assert QC._askable((1, "bilibili", None, None, False)), "no path: asked again"
    assert not QC._askable((1, "bilibili", None, "cache:bilibili-x.jpg", True))
    assert "bilibili" in QC.SHOWN and "bilibili" in C._ONLINE


@pytest.mark.parametrize("thumbnail", ["https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
                                       "https://s4.anilist.co/file/anilistcdn/media/anime/cover/large/bx21.jpg",
                                       "https://evil.example\n@i0.hdslb.com/bfs/archive/abc.jpg"])
def test_a_thumbnail_on_another_trusted_server_or_a_broken_address_is_never_asked(anilist, blocked, thumbnail):
    # why: the gate trusts AniList's and YouTube's servers for their own covers; a bilibili title's address comes from
    # yt-dlp's answer, so it is held to bilibili's image server alone
    rel = _title("zh", "夜市小吃日记", "台北夜市一日游", thumbnail)
    pen = Pen()
    f = fetcher(pen, anilist, language="zh")
    f.image_hosts += ("anilist.co", "ytimg.com")       # the gate trusts both real servers, as in the app
    f.want([_want(rel)])
    assert f.run_once() == 0 and pen.covers == [] and anilist.gets == [] and blocked == []
