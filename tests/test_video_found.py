"""VIDEO-FOUND: a learner who has an episode's video gets its ▶.

Two ways it stayed away though the video was on the computer:
  * Connect's video index was listed anew only when a Connect job missed a video, while ▶ reads it as last saved: a
    folder added (a source, *Videos kept elsewhere*), or a video put in one, never reached ▶ — for good when Connect is
    off, or when the episode is finished and has no job;
  * an episode twice in Finished (`.srt` and `.ja.srt` of one text, both copied in before FINISHED-VIDEOS): its video
    could be either row's, so neither took it.

What a wrong answer would cost a learner: no ▶ on a line whose video he has; another episode's sound on a line; a share
listed twice for each look; a window that waits on a share that doesn't answer. Real Japanese and Chinese subtitles from
tests/Test Resources, made-up show names, a few bytes for each video (never opened as one).
"""
import json
import os
import time

import pytest

from app import library_store as ls
from app import settings_manager, sources
from app.connect import videos
from app.connect.library import pairing_of
from app.services import play, source_looks
from tests.test_finished_copies import _copied_before, _rows, _video_of
from tests.test_library_store_support import LANGUAGES, corrupt_table
from tests.test_sources_scan import (_SHOWS, _drive, _empty, _fresh_module_state, _look, _text, _video,  # noqa: F401
                                     _write)


def _looks(language, store, data_dir, **kw):
    return source_looks.SourceLooks(ls.StoreOpener(language, data_dir, store.user_files_dir), language,
                                    kind=lambda _p: "network", **kw)


def _elsewhere(monkeypatch, language, *folders):
    """settings.json's *Videos kept elsewhere*, for this language."""
    held = dict(settings_manager.load_settings(), connect_video_folders={language: list(folders)})
    monkeypatch.setattr(settings_manager, "load_settings", lambda *a, **k: held)


def _plays(language, store, item_id):
    rel = store.item(item_id)["rel_path"]
    return play.to_open(language, item_id, rel, "anime")[0]


# --- the index follows the folders ---------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_folder_of_videos_kept_elsewhere_reaches_play_with_no_connect_job(language, monkeypatch):
    """The report's shape: a finished episode with no video known, Connect with nothing to do; its video's folder is
    named in Settings → ▶ has the file, in a season's subfolder too, and the window is told to look again."""
    store, data_dir = _empty(language)
    show = _SHOWS[language][0]
    told = []
    with store:
        name = f"{show} - 18.{language}.srt"
        item = _copied_before(store, data_dir, language, os.path.join(_drive("old"), show), [name])[name]
        assert _plays(language, store, item) is None
        share = _drive("share")
        video = _video(os.path.join(share, show, "Season 1", f"{show} - 18.mkv"))
        _elsewhere(monkeypatch, language, share)
        looks = _looks(language, store, data_dir)
        looks.on_videos = lambda: told.append(1)
        try:
            assert looks.look_for_videos()
            assert looks.idle(30)
            assert _plays(language, store, item) == os.path.abspath(video)
            assert told == [1]
            looks.look_for_videos()                                  # nothing moved: nothing said (S19)
            assert looks.idle(30) and told == [1]
        finally:
            looks.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_video_put_in_a_folder_read_already_reaches_play_at_the_folders_next_look(language, monkeypatch):
    """A listing that moved: the finished episode's subtitle came in from one source, its video lands later in another —
    named as the subtitle, in no pairing (another item's record would name it)."""
    store, data_dir = _empty(language)
    show = _SHOWS[language][1]
    src, shelf = _drive("subtitles"), _drive("videos")
    _write(os.path.join(src, show, f"{show} - 07.{language}.srt"), _text(language, 7))
    os.makedirs(os.path.join(shelf, show))
    with store:
        root = store.add_source(src)
        item = _look(store, language, root, first=True)["ids"][0]
        store.add_source(shelf)
        looks = _looks(language, store, data_dir)
        try:
            looks.asked(refreshed=True)
            assert looks.idle(30)
            assert _plays(language, store, item) is None
            video = _video(os.path.join(shelf, show, f"{show} - 07.mkv"))
            looks.asked(focused=True, now=looks._clock() + sources.HOURLY_S)      # an ordinary look, not a Refresh
            assert looks.idle(30)
            assert _plays(language, store, item) == os.path.abspath(video)
        finally:
            looks.close()


def test_a_folder_still_being_copied_into_is_taken_again_at_its_next_look():
    """The look lists a folder a video is still arriving in; the copy ends without moving the folder's time, so the
    index would keep the half file's size for good."""
    store, data_dir = _empty("ja")
    show = _SHOWS["ja"][0]
    src = _drive("share")
    _write(os.path.join(src, show, f"{show} - 01.ja.srt"), _text("ja", 1))
    video = _video(os.path.join(src, show, f"{show} - 01.mkv"), body=b"half")
    folder = os.path.dirname(video)
    size = lambda: videos.Index("ja").data["dirs"][os.path.normcase(folder)]["videos"][  # noqa: E731
        os.path.basename(video).lower()][1]
    with store:
        store.add_source(src)
        looks = _looks("ja", store, data_dir)
        try:
            os.utime(folder)                                                    # changed just now
            looks.asked(refreshed=True)
            assert looks.idle(30) and size() == 4
            held = os.stat(folder)
            with open(video, "ab") as f:
                f.write(b" and the rest of it")
            os.utime(folder, ns=(held.st_atime_ns, held.st_mtime_ns))           # its time as it was
            looks.asked(focused=True, now=looks._clock() + sources.HOURLY_S)
            assert looks.idle(30) and size() == os.path.getsize(video)
        finally:
            looks.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_folder_the_look_read_is_never_walked_a_second_time_for_the_index(language, monkeypatch):
    """A share is listed and stat'ed once a look: the index takes the look's own listing (its `Subs` folder's too)."""
    store, data_dir = _empty(language)
    show = _SHOWS[language][0]
    src = _drive("share")
    for n in (1, 2):
        _write(os.path.join(src, show, "Subs", f"{show} - 0{n}.{language}.srt"), _text(language, n))
        _video(os.path.join(src, show, f"{show} - 0{n}.mkv"), body=b"fake matroska %d" % n)
    listed, asked, real_stat = [], [], os.stat
    monkeypatch.setattr(videos, "_list", lambda folder, *a, **k: listed.append(folder))

    class _Os:                                                       # (the index's own `os`: its stats alone counted)
        def __getattr__(self, name):
            return getattr(os, name)

        @staticmethod
        def stat(path, *a, **k):
            if not str(path).endswith(".mkv"):                       # (a paired video's own key: `content_key`)
                asked.append(path)
            return real_stat(path, *a, **k)
    monkeypatch.setattr(videos, "os", _Os())
    with store:
        store.add_source(src)
        looks = _looks(language, store, data_dir)
        try:
            for _again in range(2):                                  # the first, full look; then a quick one
                looks.asked(focused=True, now=looks._clock() + sources.HOURLY_S * (_again + 1))
                assert looks.idle(30)
        finally:
            looks.close()
    assert listed == [] and asked == []
    held = videos.Index(language).data["dirs"]
    assert sorted(n for e in held.values() for n, _size in e["videos"].values()) == \
        [f"{show} - 01.mkv", f"{show} - 02.mkv"]


def test_the_index_the_look_fed_is_the_one_its_own_walk_makes(tmp_path):
    """Fed or walked, one index: Connect's next refresh finds nothing changed."""
    language, show = "ja", _SHOWS["ja"][0]
    store, data_dir = _empty(language)
    src = _drive("share")
    for n in (1, 2):
        _write(os.path.join(src, show, "Subs", f"{show} - 0{n}.ja.srt"), _text(language, n))
        _video(os.path.join(src, show, f"{show} - 0{n}.mkv"), body=b"fake matroska %d" % n)
    _video(os.path.join(src, "film.mkv"))
    os.makedirs(os.path.join(src, "$RECYCLE.BIN"))
    for folder, _subs, _names in os.walk(src):                  # settled: one changed just now is taken again
        os.utime(folder, (time.time() - 60,) * 2)
    with store:
        store.add_source(src)
        looks = _looks(language, store, data_dir)
        try:
            looks.asked(refreshed=True)
            assert looks.idle(30)
        finally:
            looks.close()
        index = videos.Index(language)
        shallow, deep, folders = videos.places(store, {})
        assert index.refresh(shallow, deep, sources=folders) is False and index.listed == 0
        walked = videos.Index(language, path=str(tmp_path / "walked.json"))
        walked.refresh(shallow, deep, sources=folders)
        assert walked.data["dirs"] == index.data["dirs"]


def test_a_watchs_look_of_one_folder_asks_no_other_folder(monkeypatch, tmp_path):
    """A file saved in a watched folder: the share beside it isn't woken for it (kept as last listed)."""
    share, local = tmp_path / "動画の共有", tmp_path / "ダウンロード"
    for folder in (share, local):
        folder.mkdir()
    _video(str(share / "上層部 - 03.mkv"))
    index = videos.Index("ja", path=str(tmp_path / "videos-ja.json"))
    index.refresh([], [str(share)], sources=[str(local)])
    video = _video(str(local / "上層部 - 04.mkv"))
    asked, real = [], os.stat
    seen = {os.path.normcase(str(local)): (1, {"上層部 - 04.mkv": ["上層部 - 04.mkv", 20]}, [])}
    with monkeypatch.context() as m:
        m.setattr(videos.os, "stat", lambda p, *a, **k: (asked.append(str(p)), real(p, *a, **k))[1])
        assert index.refresh([], [str(share)], sources=[str(local)], seen=seen, rest=False)
    assert [p for p in asked if "動画の共有" in p or "ダウンロード" in p] == []
    assert index.find(["上層部 - 04.mkv"]) == video and index.find(["上層部 - 03.mkv"])


def test_a_share_that_is_away_is_asked_once_and_keeps_what_it_had(monkeypatch, tmp_path):
    """A dead share takes seconds a folder: asked once a refresh, its folders kept as listed (▶ comes back with it)."""
    share = tmp_path / "共有"
    for n in range(1, 6):
        (share / f"番組 {n}").mkdir(parents=True)
        _video(str(share / f"番組 {n}" / f"番組 {n} - 01.mkv"))
    index = videos.Index("ja", path=str(tmp_path / "videos-ja.json"))
    index.refresh([], [str(share)])
    before = json.dumps(index.data["dirs"], sort_keys=True)
    asked, real = [], os.stat

    def dead(path, *a, **k):
        if os.path.normcase(str(path)).startswith(os.path.normcase(str(share))):
            asked.append(str(path))
            raise OSError(64, "The specified network name is no longer available")
        return real(path, *a, **k)
    monkeypatch.setattr(videos.os, "stat", dead)
    shallow = [str(share / f"番組 {n}") for n in range(1, 6)]
    monkeypatch.setattr(videos, "_drive_gone", lambda path: True)
    assert index.refresh(shallow, [str(share)]) is False
    assert len(asked) == 1
    assert json.dumps(index.data["dirs"], sort_keys=True) == before


# --- an episode twice in Finished ------------------------------------------------------------------------------------ #
def _twice(store, data_dir, language, show, other=False):
    """One episode copied into Finished twice, as `<name>.srt` and `<name>.<lang>.srt` -> [item ids]; `other`: the second
    holds another text."""
    old, name = _drive("old"), f"{show} - 07"
    body = _text(language, 1)
    _write(os.path.join(old, show, f"{name}.srt"), body)
    _write(os.path.join(old, show, f"{name}.{language}.srt"), _text(language, 2) if other else body)
    rels = ls.copy_into_finished(data_dir, [os.path.join(old, show)], language=language)
    store.import_finished([os.path.join(data_dir, *r.split("/")) for r in rels])
    ids = [i for i, _entry, _a in store.ordered("graduated")]
    assert len(ids) == 2 and all(pairing_of(store, i) is None for i in ids)
    return ids


@pytest.mark.parametrize("named", ["{show} - 07.mkv", "[Grp] {show} - 07 (1080p).mkv"])
@pytest.mark.parametrize("language", LANGUAGES)
def test_an_episode_twice_in_finished_with_one_text_gets_its_video_on_both_rows(language, named):
    """By its name, or by its episode's number: either row's lines are the same lines, so both play — no new row, and a
    second look finds nothing more."""
    store, data_dir = _empty(language)
    show = _SHOWS[language][0]
    with store:
        ids = _twice(store, data_dir, language, show)
        src = _drive("videos")
        video = _video(os.path.join(src, show, named.format(show=show)))
        rows, root = _rows(store), store.add_source(src)
        result = _look(store, language, root, full=True)
        assert [_video_of(store, i) for i in ids] == [os.path.abspath(video)] * 2
        assert result["paired"] == 2 and result["added"] == 0 and _rows(store) == rows
        assert [_plays(language, store, i) for i in ids] == [os.path.abspath(video)] * 2
        again = _look(store, language, root, full=True)
        assert again["paired"] == 0 and again["added"] == 0 and _rows(store) == rows


@pytest.mark.parametrize("language", LANGUAGES)
def test_two_finished_rows_with_different_text_stay_unsure(language):
    """Two texts under one name: the video could be either's — left alone, and never a third row."""
    store, data_dir = _empty(language)
    show = _SHOWS[language][0]
    with store:
        ids = _twice(store, data_dir, language, show, other=True)
        src = _drive("videos")
        _video(os.path.join(src, show, f"{show} - 07.mkv"))
        rows = _rows(store)
        result = _look(store, language, store.add_source(src), full=True)
        assert [_video_of(store, i) for i in ids] == [None, None]
        assert result["paired"] == 0 and _rows(store) == rows


@pytest.mark.parametrize("language", LANGUAGES)
def test_undo_of_the_read_takes_the_video_off_both_rows(language):
    from app.services import moves
    store, data_dir = _empty(language)
    show = _SHOWS[language][0]
    with store:
        ids = _twice(store, data_dir, language, show)
        src = _drive("videos")
        _video(os.path.join(src, show, f"{show} - 07.mkv"))
        since = ls._now()
        root = store.add_source(src, placement=ls.FINISHED_PLACEMENT)
        _look(store, language, root, full=True)
        assert all(_video_of(store, i) for i in ids)
        moves.take_back_read(store, store.finished_change(root, None, since))
        assert [_video_of(store, i) for i in ids] == [None, None]
        assert all(store.item(i)["tier"] == "graduated" for i in ids)


@pytest.mark.parametrize("language", LANGUAGES)
def test_one_of_the_two_rows_removed_leaves_the_others_video(language):
    """The learner tidies up and removes the double: the row that stays keeps its video, at the next look too."""
    store, data_dir = _empty(language)
    show = _SHOWS[language][0]
    with store:
        ids = _twice(store, data_dir, language, show)
        src = _drive("videos")
        video = _video(os.path.join(src, show, f"{show} - 07.mkv"))
        root = store.add_source(src)
        _look(store, language, root, full=True)
        for gone, stays in ((ids[0], ids[1]),):
            store.remove([gone])
            result = _look(store, language, root, full=True)
            assert _video_of(store, stays) == os.path.abspath(video) and result["added"] == 0


# --- beside Repair ---------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", LANGUAGES)
def test_the_index_worker_lets_the_library_go_for_a_repair_and_looks_on_after_it(language, monkeypatch):
    """The index's worker keeps its own handle between looks, as the others do: were it kept while *Repair* sets the
    damaged file aside, Windows would refuse, and Repair would say something still has the library open, for good."""
    store, data_dir = _empty(language)
    show = _SHOWS[language][0]
    with store:
        name = f"{show} - 18.{language}.srt"
        item = _copied_before(store, data_dir, language, os.path.join(_drive("old"), show), [name])[name]
        db, user = store.db_path, store.user_files_dir
        looks = _looks(language, store, data_dir)
    share = _drive("share")
    _elsewhere(monkeypatch, language, share)
    try:
        assert looks.look_for_videos() and looks.idle(30)            # the worker has opened the library
        corrupt_table(db, "trash")
        ls.mark_damaged(db, "a test")
        looks.let_handle_go()
        assert looks.idle(30)
        assert ls.maintain(language, data_dir, user, repair=True) == ls.EXIT_DONE
        video = _video(os.path.join(share, show, f"{show} - 18.mkv"))
        assert looks.look_for_videos() and looks.idle(30)            # the mended library, opened again
        with ls.open_store(language, data_dir, user) as mended:
            assert _plays(language, mended, item) == os.path.abspath(video)
    finally:
        looks.close()
