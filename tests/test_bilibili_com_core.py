"""bilibili.com transcripts in the core (BILIBILI, 3.0.27; Sonic 2026-12-08, SCOPE P4-P6, P8, B5): the parts of the
app that read a bilibili.com video's transcript once the downloader has written it.

What a wrong answer costs a learner:
- a `[bilibili-BV…]` file read as plain text: no ▶ to its page, no badge, no link in the report (P4, P6);
- the uploader's videos scattered, or titled `Bilibili` / a path, instead of one title named by the uploader (P5);
- bilibili.com asked again straight after it turned the computer away, or YouTube held for bilibili's sake (P8);
- the cookies file's place (or the browser's name) in the zip Send report makes.
All offline: the files are written into the test's own folders; the hold's record into its own persistent folder.
"""
import json
import os

import pytest

from app import library_store as ls
from app import locks, path_utils, report, youtube_hold
from app.services import play
from tests.test_library_store_support import LANGUAGES, migrated, names, pieces_ok, roots, touch

BV = "BV1GJ411x7h7"
PAGE = f"https://www.bilibili.com/video/{BV}"


# --- P4: the id in the name ----------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("name, kind", [
    (f"夜市小吃日记 - 台北夜市一日游 [bilibili-{BV}].txt", "bilibili"),
    ("王老师 - 汉语课 第一课 p02 课文 [bilibili-BV1Xx411c7mD_p2].txt", "bilibili"),
    (f"夜市小吃日记 - 台北夜市一日游 [bilibili-{BV}]_20261201093000.txt", "bilibili"),   # Graduate's collision suffix
    ("LINK CLICK 3 - E7 [bilibili-30646923].txt", "bilibili"),                         # bilibili.tv, as before
    ("散歩 [bilibili-BV1GJ411x7h].txt", "text"),                                        # one character short: not an id
    ("散歩 [bilibili-AV1GJ411x7h7].txt", "text"),
    ("朝の散歩のすすめ [pitFobM6z80].txt", "youtube"),
])
def test_a_bilibili_com_transcripts_name_types_it(name, kind):
    assert path_utils.infer_source_type(name) == kind


def test_play_opens_a_bilibili_com_videos_own_page_from_its_sidecar(tmp_path, monkeypatch):
    # why: ▶ on a bilibili.com title opens the page the downloader kept (the page can't be built from the id alone)
    folder = tmp_path / "zh" / "Bilibili" / "夜市小吃日记"
    folder.mkdir(parents=True)
    stem = f"夜市小吃日记 - 台北夜市一日游 [bilibili-{BV}]"
    (folder / f"{stem}.txt").write_text("今天我们要去台北的夜市吃东西。", encoding="utf-8")
    (folder / f"{stem}{path_utils.SIDECAR_SUFFIX}").write_text(
        json.dumps({"video_id": BV, "url": PAGE + "?p=1#__youtubedl_smuggle", "cues": []}), encoding="utf-8")
    monkeypatch.setattr(path_utils, "get_data_path", lambda language: str(tmp_path / language))
    assert play.online_link("zh", f"Bilibili/夜市小吃日记/{stem}.txt") == (PAGE + "?p=1", None)
    assert play.SITES["bilibili"] != "bilibili.tv"           # the tip names both sites' videos


# --- P5: the uploader's folder is the title ------------------------------------------------------------------------- #

def _bilibili(video, uploader):
    """`app.qt.windows.youtube_record`'s record for a bilibili.com transcript."""
    return {"schema": 1, "producer": "youtube", "language": "zh", "media_type": "youtube",
            "content_key": f"bilibili:{video}", "video_id": video, "title": video, "url": f"https://www.bilibili.com/video/{video}",
            "channel_id": uploader, "show": {"title": uploader}}


def test_the_uploader_folder_alone_is_the_folder_key():
    up = "夜市小吃日记"
    key = ls.folder_key_of(f"{ls.BILIBILI_FOLDER}/{up}/x [bilibili-{BV}].txt")
    assert key == ls.path_key(up)
    assert ls.folder_key_of(f"{ls.BILIBILI_FOLDER}/{up}/夜市合集/x [bilibili-{BV}].txt") == key
    assert ls.folder_key_of(f"{ls.BILIBILI_FOLDER}/x [bilibili-{BV}].txt") is None
    assert ls.BILIBILI_FOLDER not in ls.WALK_FOLDERS, "the downloader hands its files over; never walked"


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_uploaders_videos_and_collection_are_one_title_named_by_the_uploader(language):
    store = migrated(language)
    data_dir, _u = roots(language)
    w = names(language)
    a, b = w[81], w[83]
    one = store.register(touch(data_dir, f"{ls.BILIBILI_FOLDER}/{a}/{a} - {w[82]} [bilibili-{BV}].txt"),
                         _bilibili(BV, a)).added[0]
    two = store.register(touch(data_dir, f"{ls.BILIBILI_FOLDER}/{a}/{w[84]}/{a} - {w[85]} [bilibili-BV1Xx411c7mD_p1].txt"),
                         _bilibili("BV1Xx411c7mD_p1", a)).added[0]
    other = store.register(touch(data_dir, f"{ls.BILIBILI_FOLDER}/{b}/{b} - {w[86]} [bilibili-BV1Ab411c7mQ].txt"),
                           _bilibili("BV1Ab411c7mQ", b)).added[0]
    titles = dict(store.conn.execute("SELECT id, title FROM works"))
    work = lambda item: store.item(item)["work_id"]       # noqa: E731
    assert work(one) == work(two) != work(other)
    assert titles[work(one)] == a and titles[work(other)] == b
    assert not [t for t in titles.values() if "/" in t or t == ls.BILIBILI_FOLDER]
    assert pieces_ok(store) is None
    store.close()


def test_the_window_titles_a_bilibili_com_video_by_its_uploader(tmp_path):
    # why: the header names the uploader (bilibili.tv's says Unknown): one uploader's videos are one title
    from app.qt.windows import youtube_record
    path = tmp_path / f"夜市小吃日记 - 台北夜市一日游 [bilibili-{BV}].txt"
    path.write_text(f"台北夜市一日游\n夜市小吃日记 | 2026-11-01 | 0:25\nCaptions: Chinese (manual)\n{PAGE}\n",
                    encoding="utf-8")
    (tmp_path / f"{path.stem}{path_utils.SIDECAR_SUFFIX}").write_text(
        json.dumps({"video_id": BV, "url": PAGE, "title": "台北夜市一日游", "cues": []}), encoding="utf-8")
    record = youtube_record(str(path), "zh")
    assert record["content_key"] == f"bilibili:{BV}" and record["url"] == PAGE
    assert record["show"] == {"title": "夜市小吃日记"}
    tv = tmp_path / "LINK CLICK 3 - E7 [bilibili-30646923].txt"
    tv.write_text("E7\nUnknown | 2026-09-18 | 23:40\n", encoding="utf-8")
    assert "show" not in youtube_record(str(tv), "zh")                 # bilibili.tv names no uploader, as before


# --- P8: the hold, by site ------------------------------------------------------------------------------------------ #

@pytest.fixture
def persistent(tmp_path, monkeypatch):
    folder = tmp_path / "persistent"
    folder.mkdir()
    monkeypatch.setattr(path_utils, "get_persistent_user_data_path", lambda *a, **k: str(folder))
    monkeypatch.setattr(youtube_hold, "GAP_S", 0.0)
    return folder


@pytest.mark.parametrize("text, refused", [
    (f"ERROR: [BiliBili] {BV}: Unable to download JSON metadata: HTTP Error 412: Precondition Failed", True),
    (f"ERROR: [BiliBili] {BV}: Unable to download webpage: HTTP Error 429: Too Many Requests", True),
    (f"ERROR: [BiliBili] {BV}: This video is unavailable", False),
    ("WARNING: [BiliBili] Subtitles are only available when logged in", False),
    ("", False),
])
def test_only_bilibili_turning_the_computer_away_is_its_refusal(text, refused):
    assert youtube_hold.refused(text, site=youtube_hold.BILIBILI) is refused


def test_each_site_holds_on_its_own_record_and_says_its_own_name(persistent):
    until = youtube_hold.hold(site=youtube_hold.BILIBILI)
    assert youtube_hold.held(site=youtube_hold.BILIBILI) == until
    assert youtube_hold.held() is None
    assert not os.path.exists(os.path.join(persistent, youtube_hold.NAME))     # YouTube's record untouched
    said = youtube_hold.words(until, site=youtube_hold.BILIBILI)
    assert "bilibili.com" in said and "YouTube" not in said and youtube_hold.is_words(said)
    youtube_hold.hold()
    assert "YouTube" in youtube_hold.words(youtube_hold.held())


def test_bilibilis_turn_is_its_own_lock_shared_by_every_install(persistent):
    # why: one address asks bilibili.com, whatever the install; a YouTube download never waits behind it
    assert youtube_hold.LOCKS[youtube_hold.BILIBILI] in locks.SHARED
    assert youtube_hold.LOCKS[youtube_hold.BILIBILI] != youtube_hold.LOCK
    with youtube_hold.turn(site=youtube_hold.BILIBILI):
        with youtube_hold.turn():
            pass
    with open(os.path.join(persistent, youtube_hold.NAMES[youtube_hold.BILIBILI]), encoding="utf-8") as f:
        assert "last" in json.load(f)


# --- Send report never carries the sign-in --------------------------------------------------------------------------- #

def test_send_report_leaves_the_sign_in_out():
    settings = {"bilibili_cookies": "C:/Users/學生/Documents/bilibili_cookies.txt", "bilibili_risk_acknowledged": True}
    out = report.strip_secrets(settings)
    assert out["bilibili_cookies"] == report.BLANKED and out["bilibili_risk_acknowledged"] is True
