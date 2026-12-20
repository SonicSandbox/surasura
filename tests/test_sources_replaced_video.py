"""NET-VIDEO (a tester's report, 3.0.28): a source folder's episode whose video was REPLACED by another release — a
library manager's upgrade puts `Show - S01E01 - Title [WEBDL-1080p]-B.mkv` where `… [HDTV-720p]-A.mkv` was: a new
name, other bytes — finds the new one at the folder's next look (`sources._Look._late`, the ONE pairing rule
`video_for`), on a share (`\\\\host\\share\\…`) as on a drive letter.

Before the fix the origin's record kept naming the gone file for good: the look re-recorded only a pure rename (the
same bytes, A20), so Connect waited *No video* on every look, ▶ said the video "isn't where it was" while it sat in
that very folder, and *Find its folder…* (the same folder, added) changed nothing.

What a wrong answer would cost a learner:
  * the episode (and every episode of a season upgraded at once) never mined, its ▶ gone, and a line telling them
    the video moved when it didn't — the report;
  * a video still being copied, or only a cloud placeholder (its read would download it, RD-S1), recorded as the
    episode's: cards cut from half a file, or a download nobody asked for;
  * a share offline read as "the video left": a move claimed that didn't happen.

The share is mimicked by the PC's own administrative share of the test's temp folder (`\\\\localhost\\H$\\…`), skipped
where that isn't reachable; the letter form is the same folder by its drive. Real subtitles (`Test Resources/ja`,
`/zh`); the videos are tiny made-up Matroska files, settled like finished downloads. Names are made up, written as a
Sonarr-style library names them, with Japanese or Chinese and spaces.
"""
import os
import re
import shutil
import socket
import time

import pytest

from app import library_store as ls
from app import sources
from app.connect import library, link, runner
from tests import cli_helpers as h
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)

HEADER = b"\x1aE\xdf\xa3"                                               # the Matroska magic
RELEASE_A = HEADER + bytes(i % 251 for i in range(200_000))            # over 128 KiB: the key reads head and tail
RELEASE_B = HEADER + bytes(i % 241 for i in range(230_000))            # the upgrade: other bytes, another size
SUBTITLE = {"ja": "phrases_sample.srt", "zh": "night_market.srt"}
SHOW = {"ja": ("魔法の先輩 (2019) [tvdbid-361707]", "魔法の先輩 (2019) - S01E0{n} - 箱の中の先輩 {n}"),
        "zh": ("魔术先辈 (2019)", "魔术先辈 (2019) - S01E0{n} - 箱子里的先辈 {n}")}


def _settled(path, data):
    """A file written, then dated two minutes back: a finished download (the look waits on one still changing)."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    t = time.time() - 120
    os.utime(path, (t, t))
    return path


def _unc(path):
    """The same folder through the PC's administrative share by its own name (`\\\\<pc>\\H$\\…`) — the form a network
    share's path takes, kept as it is by the store (only `localhost` / 127.0.0.1 is read back as the drive,
    `library_store.folder_path`)."""
    m = re.match(r"^([A-Za-z]):\\(.*)$", os.path.abspath(path))
    return None if m is None else "\\\\" + socket.gethostname() + "\\" + m.group(1).upper() + "$\\" + m.group(2)


def _season(lang, form):
    """A show's season folder on a "share" with two episodes — each subtitle named without the release's tags, its
    video with them (the tester's layout) — read once as a source -> (the root path as added, its id, the season
    folder, {episode: item id})."""
    c.library(lang)
    local = os.path.join(h.root(), "elsewhere", "anime")
    os.makedirs(local, exist_ok=True)
    root = local
    if form == "unc":
        root = _unc(local)
        if root is None or not os.path.isdir(root):
            pytest.skip("this PC's administrative share isn't reachable: the UNC form can't be mimicked here")
    show, episode = SHOW[lang]
    season = os.path.join(root, show, "Season 01")
    with open(os.path.join(h.RESOURCES, lang, SUBTITLE[lang]), "rb") as f:
        text = f.read()
    for n in (1, 2):
        _settled(os.path.join(season, episode.format(n=n) + f".{lang}.srt"), text + f"\n{n}\n".encode())
        _settled(os.path.join(season, episode.format(n=n) + " [HDTV-720p][JA]-A.mkv"), RELEASE_A + bytes([n]))
    with c.store(lang) as s:
        root_id = s.add_source(root)
        assert sources.scan(s, lang, root_id, first=True)["added"] == 2
        items = {o.origin: o.item_id for o in s.origins().values()}
    ids = {n: next(i for o, i in items.items() if episode.format(n=n) in o) for n in (1, 2)}
    return root, root_id, season, ids


def _upgrade(lang, season):
    """The library manager's upgrade: each release deleted and the better one written under its own name."""
    show, episode = SHOW[lang]
    got = {}
    for n in (1, 2):
        os.remove(os.path.join(season, episode.format(n=n) + " [HDTV-720p][JA]-A.mkv"))
        got[n] = _settled(os.path.join(season, episode.format(n=n) + " [WEBDL-1080p][JA]-B.mkv"),
                          RELEASE_B + bytes([n]))
    return got


def _steps():
    return runner.Steps({"connect_enabled": True, "anki_connect_url": h.CLOSED_PORT})


def _local(path):
    """A path by its drive: the administrative share's form read back as the folder it is (the store keeps either)."""
    return re.sub(r"^\\\\[^\\]+\\([A-Za-z])\$", r"\1:", os.path.abspath(path))


def _same(a, b):
    return a is not None and b is not None and os.path.normcase(_local(a)) == os.path.normcase(_local(b))


def _record(lang, item):
    with c.store(lang) as s:
        return library.pairing_of(s, item)


@pytest.mark.parametrize("form", ["unc", "letter"])
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_video_replaced_by_another_release_on_a_share_is_found_at_the_folders_next_look(lang, form):
    # why: the report — every episode of an upgraded season waited *No video* for good, its ▶ said it moved
    root, root_id, season, ids = _season(lang, form)
    first = _steps()
    job = {"id": 1, "item_id": ids[1]}
    assert "[HDTV-720p]" in first.video(lang, job), "read once: the release that was there"
    new = _upgrade(lang, season)
    assert _steps().video(lang, job) is None, "the record names the gone file until the folder is looked at again"
    with c.store(lang) as s:
        got = sources.scan(s, lang, root_id)
    assert got["paired"] == 2 and got["added"] == 0, "both episodes re-paired in place, no new item"
    for n, item in ids.items():
        record = _record(lang, item)
        assert _same(record["video_path"], new[n]) and record["video_size"] == len(RELEASE_B) + 1
        if form == "unc":
            assert record["video_path"].startswith("\\\\"), "the share's own spelling, as the tester's is kept"
        steps = _steps()
        assert _same(steps.video(lang, {"id": n, "item_id": item}), new[n])
        assert steps.video_moved(lang, {"id": n, "item_id": item}) is None, "no move claimed: it never moved"


@pytest.mark.parametrize("form", ["unc", "letter"])
def test_find_its_folder_on_the_same_folder_pairs_the_replaced_video(form):
    # why: the tester's *Find its folder…* picked the very folder the video is in (it never left): Settings' *Add a
    # folder…* with it (`settings_sources.add_folder`: the store's `add_source`, then its look) must end the wait
    root, _root_id, season, ids = _season("ja", form)
    new = _upgrade("ja", season)
    with c.store("ja") as s:
        nested = s.add_source(season)
        assert sources.scan(s, "ja", nested)["paired"] == 2
    assert _same(_steps().video("ja", {"id": 1, "item_id": ids[1]}), new[1])


def test_a_replacement_still_being_copied_is_paired_only_once_it_settles(monkeypatch):
    # why: a download still being written is not yet the episode's video (its key would be of half a file)
    _root, root_id, season, ids = _season("ja", "letter")
    new = _upgrade("ja", season)
    monkeypatch.setattr(sources, "SETTLE_S", 60)                       # a loaded runner's slow look stays inside it
    now = time.time()
    os.utime(new[1], (now, now))                                       # E01's file: still changing
    with c.store("ja") as s:
        assert sources.scan(s, "ja", root_id)["paired"] == 1           # E02 only
    assert _steps().video("ja", {"id": 1, "item_id": ids[1]}) is None
    t = now - 120
    os.utime(new[1], (t, t))                                           # finished
    with c.store("ja") as s:                                           # the ordinary next look (a folder that
        assert sources.scan(s, "ja", root_id)["paired"] == 1           # waited is listed again), never Refresh
    assert _same(_steps().video("ja", {"id": 1, "item_id": ids[1]}), new[1])


def test_a_replacement_that_is_only_a_cloud_placeholder_is_never_recorded(monkeypatch):
    # why: a placeholder's read downloads it (RD-S1): it is never paired, nor its key read
    _root, root_id, season, ids = _season("ja", "letter")
    new = _upgrade("ja", season)
    os.remove(new[1])
    new[1] = _settled(new[1], RELEASE_B + b"cloud")                    # its own size: the stand-in's mark
    cloud = os.path.getsize(new[1])
    monkeypatch.setattr(ls, "is_placeholder", lambda st: st.st_size == cloud)
    monkeypatch.setattr(runner, "_on_disk", lambda p: os.path.isfile(p) and os.path.getsize(p) != cloud)
    from app.connect import videos
    key = videos.content_key
    read = []
    monkeypatch.setattr(videos, "content_key", lambda p: read.append(p) or key(p))
    with c.store("ja") as s:
        assert sources.scan(s, "ja", root_id)["paired"] == 1           # E02 only
    record = _record("ja", ids[1])
    assert "[HDTV-720p]" in record["video_path"], "the placeholder isn't recorded"
    assert not any(_same(p, new[1]) for p in read), "nor its bytes read (that would download it)"
    assert _steps().video("ja", {"id": 1, "item_id": ids[1]}) is None


def test_a_share_offline_claims_no_move_and_keeps_its_record():
    # why: a share offline is no move (the store's rule, `sources._lost`): its record is kept as it was and no line
    # says the video left
    root, root_id, season, ids = _season("ja", "letter")
    before = _record("ja", ids[1])
    away = root + " (offline)"
    os.rename(root, away)                                              # the share unreachable
    try:
        with c.store("ja") as s:
            got = sources.scan(s, "ja", root_id)
        assert got["reachable"] is False and got["paired"] == 0
        assert _record("ja", ids[1]) == before
        steps = _steps()
        assert steps.video("ja", {"id": 1, "item_id": ids[1]}) is None
        assert steps.video_moved("ja", {"id": 1, "item_id": ids[1]}) is None, "offline is no move"
    finally:
        os.rename(away, root)


@pytest.mark.parametrize("form", ["unc", "letter"])
def test_link_to_the_replacement_on_a_share_takes_effect_at_connects_next_look_in_the_same_run(form):
    # why: *Link…* is the learner's own answer before any folder look: the running Connect's next look of the job
    # (the same Steps, its video index already made; no folder look in between) mines from the linked video
    _root, _root_id, season, ids = _season("ja", form)
    new = _upgrade("ja", season)
    steps = _steps()
    job = {"id": 1, "item_id": ids[1]}
    assert steps.video("ja", job) is None
    with c.store("ja") as s:
        assert link.link(s, ids[1], new[1]) is not None
    assert _same(steps.video("ja", job), new[1])
    assert steps.video_moved("ja", job) is None


def test_a_same_bytes_rename_still_keeps_its_video_key():
    # why: A20's own case is unchanged by the fallback: a pure rename keeps the key it had (nothing else read)
    _root, root_id, season, ids = _season("ja", "letter")
    _show, episode = SHOW["ja"]
    old = os.path.join(season, episode.format(n=1) + " [HDTV-720p][JA]-A.mkv")
    key = _record("ja", ids[1])["video_key"]
    renamed = os.path.join(season, episode.format(n=1) + " [HDTV-720p][JA]-A (renamed).mkv")
    shutil.move(old, renamed)
    with c.store("ja") as s:
        assert sources.scan(s, "ja", root_id)["paired"] == 1
    record = _record("ja", ids[1])
    assert _same(record["video_path"], renamed) and record["video_key"] == key
