# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's automatic YouTube add (UKAI-YT-AUTO; Sonic's Y1–Y6, 2026-12-15; Ukai's CONTRACT.md v5): the video a tab
opens comes in through `POST /v1/youtube` with `"auto": true`, marked as Ukai's own add in its pairing record; Ukai's
one report when he leaves it, `POST /v1/youtube/watched`, takes it out again (to Removed, undoable) when he watched it
less than the short-watch minutes — and `hello` carries Surasura's say on Ukai's two options.

On a real migrated library of each language (Japanese and Chinese show names from tests/Test Resources), the
window's real writer (`moves.Writer`: its register, its Remove to the trash, its Put back), the YouTube downloader's
real pairing record (`windows.youtube_record`), through the real door's Ukai class.

What a wrong answer would cost a learner: a video they added themselves, moved, pinned or mined thrown out because
they watched a minute of it today; a video watched to the end thrown out; a removal they can't undo; a whole playlist
added by itself because a tab was open; videos added past the downloader's risk tick; an option set in Surasura that
Ukai never hears, or one Surasura decides without being asked.
"""
import http.client
import json
import os
import socket
import sqlite3
import time
from types import SimpleNamespace

import pytest

from app import door, library_store as ls
from app.qt.strings import MOVE_WORDS as WORDS
from app.services import moves as M
from modules import ukai
from modules.ukai import qt_youtube, youtube
from tests import services_helpers as h
from tests.test_library_store_support import LANGUAGES, migrated, names, roots

ORIGIN = "chrome-extension://kbmfpngjjgdllneeigpgjifpgocmfgmb"
TOKEN = "U" * 32
VIDEO = "k3GuCkTa3V4"                   # mixed case, 11: a YouTube id as the downloader's file name carries it
WATCH = f"https://www.youtube.com/watch?v={VIDEO}"
ON = {"enable_youtube_transcripts": True, "youtube_risk_acknowledged": True, "placing_rules": {}}


def _free_port():
    with socket.socket() as s:
        s.bind((door.HOST, 0))
        return s.getsockname()[1]


def _download(language, video=VIDEO, n=20):
    """A transcript as the YouTube downloader writes it into data/<lang>/Processed (its header, its cue sidecar, then
    real text from the language's show names) -> its path."""
    data_dir, _uf = roots(language)
    words = names(language)
    path = os.path.join(data_dir, "Processed", f"{words[n]} [{video}].txt")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\r\n") as f:      # (CRLF, as a Windows tool may write it)
        f.write(f"{words[n]}\n{words[n + 1]} | 2026-12-15 | 3:21\nCaptions: {language} (auto)\n\n"
                + "。".join(words[:12]) + "\n")
    with open(os.path.splitext(path)[0] + ".surasura.json", "w", encoding="utf-8") as f:
        json.dump({"video_id": video, "url": f"https://www.youtube.com/watch?v={video}", "title": words[n]}, f,
                  ensure_ascii=False)
    return path


@pytest.fixture(params=LANGUAGES)
def lib(request, tmp_path, monkeypatch):
    """A real library and the window's real writer behind the door's Ukai class; `start` records what would go to the
    window's thread; the automatic adds seen landing are this test's own (`youtube.LANDED`)."""
    language = request.param
    store = migrated(language)
    data_dir, uf = roots(language)
    writer = M.Writer(ls.StoreOpener(language, data_dir, uf, role="window"), language, words=WORDS, retry=0.05,
                      journal_file=M.journal_path(language))
    writer.start()
    landed = youtube.Landed()
    monkeypatch.setattr(youtube, "LANDED", landed)
    settings = dict(ON)
    started = []

    def start(urls, release, *auto):
        started.append((urls, release, auto))
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    ext = door.Extension(ukai.routes(writer=lambda: writer, settings=lambda: settings, youtube=start),
                         lambda: (ORIGIN, TOKEN))
    d = door.Door({}, str(tmp_path / "results"), listen=True, extension=ext).start()
    yield SimpleNamespace(door=d, store=store, writer=writer, language=language, settings=settings, started=started,
                          landed=landed, data_dir=data_dir)
    d.stop()
    writer.finish(time.monotonic() + 5)
    store.close()


def _ask(lib, method, path, body=None, token=TOKEN, origin=ORIGIN):
    conn = http.client.HTTPConnection(door.HOST, lib.door.ext_port, timeout=30)
    headers = {"Host": f"{door.HOST}:{lib.door.ext_port}", "Content-Type": "application/json"}
    if origin:
        headers["Origin"] = origin
    if token is not None:
        headers[door.EXT_TOKEN_HEADER] = token
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    conn.request(method, path, body=data, headers=headers)
    r = conn.getresponse()
    got = json.loads(r.read().decode("utf-8"))
    conn.close()
    return r.status, got


def _watched(lib, seconds, ended=False, video=VIDEO, **kw):
    return _ask(lib, "POST", "/v1/youtube/watched", {"schema": 1, "video": video, "seconds": seconds, "ended": ended},
                **kw)


def _land(lib, auto=True, video=VIDEO, n=20, rules=None):
    """The downloader's transcript registered as `windows.youtube_arrivals` hands it over: its real record, Ukai's
    mark on an automatic add, the writer telling each new item to `LANDED` -> its item id."""
    from app.qt import windows
    path = _download(lib.language, video, n)
    told = []
    mark = youtube.AUTO_ADDED if auto else {}
    assert lib.writer.register([path], lambda p: dict(windows.youtube_record(p, lib.language), **mark), rules=rules or {},
                               done=lambda *c: told.append(c),
                               **({"landed": lib.landed.told(lib.language)} if auto else {})) is not None
    assert h.until(lambda: told)
    item = lib.store.paired_item(f"youtube:{video}")
    assert item is not None
    return item


def _trash(lib):
    with lib.store._reading():
        return lib.store.conn.execute("SELECT id, item_id, trashed_path FROM trash WHERE restored_at IS NULL "
                                      "ORDER BY id").fetchall()


# --- hello: Surasura's say on Ukai's options ---------------------------------------------------------------------- #
@pytest.mark.parametrize("value, say", [("ukai", None), ("on", True), ("off", False), (None, None), (True, None),
                                        ("yes", None)])
def test_hello_carries_surasuras_say_on_both_of_ukais_options_and_null_leaves_them_to_ukai(lib, value, say):
    """In Ukai (the default) → null: Ukai's own box decides; On / Off → true / false. A value settings.json doesn't
    know (hand-edited, a boolean) is never read as a say: null."""
    status, got = _ask(lib, "GET", "/v1/hello", token=None, origin=None)
    assert status == 200 and got["auto_record"] is None and got["youtube_add"] is None, "both In Ukai by default"
    assert got["contract"] == ukai.CONTRACT >= 5
    lib.settings.update(ukai_auto_record=value, ukai_youtube_add=value)
    got = _ask(lib, "GET", "/v1/hello", token=None, origin=None)[1]
    assert got["auto_record"] is say and got["youtube_add"] is say
    lib.settings.update(ukai_auto_record="on", ukai_youtube_add="off")      # each its own
    got = _ask(lib, "GET", "/v1/hello", token=None, origin=None)[1]
    assert (got["auto_record"], got["youtube_add"]) == (True, False)


def test_both_options_are_in_ukai_by_default_and_the_short_watch_two_minutes():
    """Y6: *Add YouTube videos I open* is off unless chosen (In Ukai, whose own box is off by default); Y4: on, two
    minutes. Neither is a run's (placed `neither`)."""
    from app import settings_manager, settings_placement
    d = settings_manager.DEFAULT_SETTINGS
    assert (d["ukai_auto_record"], d["ukai_youtube_add"], d["ukai_short_watch_minutes"]) == ("ukai", "ukai", 2)
    for key in ("ukai_auto_record", "ukai_youtube_add", "ukai_short_watch_minutes"):
        assert settings_placement.PLACED[key] == "neither"


# --- the automatic add -------------------------------------------------------------------------------------------- #
def test_an_automatic_add_is_one_watch_link_handed_to_the_window_as_automatic(lib):
    """The window gets it flagged (its records marked, its landing kept); a press of Send stays as it was. A Chinese
    library takes no automatic add (Y1: Japanese audio, never into another language's library); his Send still runs."""
    if lib.language != "ja":
        status, got = _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH], "auto": True})
        assert (status, got["why"]) == (409, youtube.NOT_JAPANESE) and lib.started == []
        assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH]})[0] == 200
        return
    assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH], "auto": True}) == (200, {"ok": True,
                                                                                                 "queued": 1})
    assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH.replace(VIDEO, "dQw4w9WgXcQ")]})[0] == 200
    assert [(u, a) for u, _r, a in lib.started] == [([WATCH], (True,)), ([WATCH.replace(VIDEO, "dQw4w9WgXcQ")], ())]


def test_an_automatic_add_during_the_hold_is_kept_and_goes_by_itself_as_automatic_once_the_hold_ends(lib, monkeypatch):
    """RR-1219b: the alpha's automatic add during YouTube's hold was a 503 four times and landed nowhere. Now it is
    kept (200 `held`: Ukai follows it as added, never skips it a day) and runs by itself after the hold's end, as an
    automatic add still (its mark, the short-watch rule); his Off by then drops it, said in the log."""
    from app import youtube_hold
    from modules.ukai import held
    youtube_hold.hold()
    if lib.language != "ja":                            # (Y1 still first: no Japanese library, nothing kept)
        assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH], "auto": True})[0] == 409
        assert not held.default().kept()
        return
    assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH], "auto": True}) == (200, {
        "ok": True, "queued": 1, "held": True})
    other = WATCH.replace(VIDEO, "dQw4w9WgXcQ")
    assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [other], "auto": True})[0] == 200
    assert lib.started == []
    monkeypatch.setattr(youtube_hold, "held", lambda now=None, site=youtube_hold.YOUTUBE: None)
    held.default().fire()
    assert [(u, a) for u, _r, a in lib.started] == [([WATCH], (True,)), ([other], (True,))]     # (in the order kept)
    assert not held.default().kept()


def test_a_kept_automatic_add_turned_off_meanwhile_is_dropped_at_the_holds_end(lib, monkeypatch):
    from app import youtube_hold
    from modules.ukai import held
    if lib.language != "ja":
        return
    youtube_hold.hold()
    assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH], "auto": True})[0] == 200
    lib.settings["ukai_youtube_add"] = "off"
    monkeypatch.setattr(youtube_hold, "held", lambda now=None, site=youtube_hold.YOUTUBE: None)
    held.default().fire()
    assert lib.started == [] and not held.default().kept()


def test_his_send_of_a_video_ukai_kept_makes_it_his(lib):
    """Kept twice (Ukai's automatic add, then his Send) is kept once, as his: the short-watch rule never acts on it."""
    from app import youtube_hold
    from modules.ukai import held
    if lib.language != "ja":
        return
    youtube_hold.hold()
    for auto in (True, False, True):
        assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH], "auto": auto})[0] == 200
    got = held.default()._read()
    assert [(e["urls"], e["auto"]) for e in got] == [([WATCH], False)]


def test_a_link_kept_for_the_other_language_waits_for_its_library_and_keeps_its_timer(lib, monkeypatch):
    """FRICTION-UKAI s3 review: a Send kept while one library was open, and the other language's library open at the
    hold's end — the open one's links go, the other's stay kept AND the timer looks again (IDLE_S later), never left
    with no timer till a restart."""
    from app import youtube_hold
    from modules.ukai import held
    other = "zh" if lib.language == "ja" else "ja"
    kept = held.default()
    assert kept.keep([WATCH], False, other)
    monkeypatch.setattr(youtube_hold, "held", lambda now=None, site=youtube_hold.YOUTUBE: None)
    try:
        timer = kept.fire()
        assert lib.started == [] and kept.kept(VIDEO)              # (not this library's: not run, still kept)
        assert timer is not None and timer.interval == held.IDLE_S  # (looked at again, not stranded)
    finally:
        if kept._timer is not None:
            kept._timer.cancel()


def test_the_kept_record_is_read_under_its_lock(tmp_path):
    """FRICTION-UKAI s3 review: the stats poll's `kept()` read and a Send's write share one lock — on Windows a
    replace onto a file another thread holds open fails, and the Send would answer busy."""
    from modules.ukai import held
    kept = held.Held(path=str(tmp_path / "held.json"))
    assert kept.keep([WATCH], False, "ja")
    seen = []
    real = kept._read
    kept._read = lambda: (seen.append(kept._lock.locked()), real())[1]
    assert kept.kept(VIDEO) and kept.kept() and seen == [True, True]


def test_the_record_keeps_the_newest_fifty_and_the_timer_waits_for_the_holds_end(tmp_path):
    """At most KEPT links, the oldest dropped first; the one timer goes at the hold's end + AGAIN_S, never sooner (a
    run during the hold would only be kept again)."""
    from modules.ukai import held
    now = 1_000_000.0
    kept = held.Held(path=str(tmp_path / "held.json"), clock=lambda: now, until=lambda: now + 600)
    ids = [f"k3GuCkTa{n:03d}" for n in range(held.KEPT + 1)]
    for video in ids:
        assert kept.keep([f"https://www.youtube.com/watch?v={video}"], True, "ja")
    got = kept._read()
    assert len(got) == held.KEPT and not kept.kept(ids[0]) and kept.kept(ids[1]) and kept.kept(ids[-1])
    kept.go = lambda: True
    timer = kept.arm()
    try:
        assert timer.interval == 600 + held.AGAIN_S
    finally:
        timer.cancel()


@pytest.mark.parametrize("urls", [
    [WATCH, "https://www.youtube.com/watch?v=dQw4w9WgXcQ"],                 # two videos
    ["https://www.youtube.com/playlist?list=PLjfPBTv1Zr1J8"],                 # a playlist
    [WATCH + "&list=PLjfPBTv1Zr1J8"],                                         # a video inside a list
    [f"https://youtu.be/{VIDEO}"],                                            # not Ukai's own spelling
    [f"https://www.youtube.com/shorts/{VIDEO}"],
    ["https://www.youtube.com/watch?v=short"],
])
def test_an_automatic_add_of_anything_but_one_videos_watch_link_is_a_400_and_nothing_runs(lib, urls):
    """An open tab never adds a whole list by itself."""
    status, got = _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": urls, "auto": True})
    assert status == 400 and "one video" in got["why"] and lib.started == []


@pytest.mark.parametrize("off, why", [({"enable_youtube_transcripts": False}, youtube.OFF),
                                      ({"youtube_risk_acknowledged": None}, youtube.TICK)])
def test_an_automatic_add_never_goes_past_the_downloaders_switch_or_its_risk_tick(lib, off, why):
    lib.settings.update(off)
    status, got = _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH], "auto": True})
    assert (status, got["why"]) == (409, why) and lib.started == []


def test_an_automatic_adds_record_says_ukai_added_it_and_his_own_has_no_such_mark(lib):
    """The provenance is the pairing record's (`added_by`), beside the downloader's producer: the placing rules still
    read `youtube`. His own add (Send pressed) carries none."""
    from app.connect import library
    mine, auto = _land(lib, auto=False, video="dQw4w9WgXcQ", n=24), _land(lib)
    records = {r["video_id"]: r for rs in library.pairings(lib.store).values() for r in rs if r.get("video_id")}
    assert records[VIDEO]["added_by"] == "ukai" and records[VIDEO]["producer"] == "youtube"
    assert "added_by" not in records["dQw4w9WgXcQ"]
    assert lib.landed.get(lib.language, VIDEO)[0] == auto and lib.landed.get(lib.language, "dQw4w9WgXcQ") is None
    assert mine != auto


def test_a_video_in_removed_is_never_added_again_by_itself_until_he_puts_it_back(lib):
    """He took it out (his own Remove): reopening it adds nothing — the downloader never runs — and his own Send
    still does. Put back clears the way; another video's removal never blocks this one. (Japanese: a Chinese library
    takes no automatic add at all.)"""
    if lib.language != "ja":
        return
    item = _land(lib)
    assert lib.writer.remove([item], label="Remove") is not None
    assert h.until(lambda: lib.store.item(item) is None)
    lib.started.clear()
    assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH], "auto": True}) == (
        200, {"ok": True, "queued": 0, "removed": True})
    assert lib.started == [], "nothing handed to the downloader"
    other = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [other], "auto": True}) == (200, {"ok": True,
                                                                                                 "queued": 1})
    assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH]}) == (200, {"ok": True, "queued": 1})
    for _u, release, _a in lib.started:
        release()
    lib.started.clear()
    [(trash_id, _i, _p)] = _trash(lib)
    assert lib.writer.restore([trash_id]) is not None
    assert h.until(lambda: lib.store.paired_item(f"youtube:{VIDEO}") is not None)
    assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH], "auto": True}) == (200, {"ok": True,
                                                                                                 "queued": 1})
    assert [u for u, _r, _a in lib.started] == [[WATCH]], "put back: no longer Removed (the downloader skips it as in)"


def _reopen(lib):
    return _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH], "auto": True})


def test_a_video_the_short_watch_took_out_comes_back_only_when_he_really_watches_it(lib):
    """UKAI-YT-AUTO-3 (Sonic: he may not have had time, or wanted to recheck its figures). Reopened after a short watch
    removed it: nothing runs and it is never removed again; its line still comes (`removed`); another short look keeps
    it in Removed; a watch past the same two minutes puts the same item back, with Ukai's record — and a short watch
    after that never takes it out again (back by his watch, no longer the short watch's)."""
    item = _land(lib)
    assert _watched(lib, 30) == (200, {"ok": True, "removed": True, "why": None})
    assert h.until(lambda: len(_trash(lib)) == 1)
    lib.started.clear()
    if lib.language == "ja":
        assert _reopen(lib) == (200, {"ok": True, "queued": 0, "removed": True})
        assert lib.started == [], "nothing handed to the downloader"
    status, line = _ask(lib, "GET", f"/v1/stats/youtube/{VIDEO}")
    assert status == 200 and line["removed"] is True and line["in_library"] is False
    assert _watched(lib, 90) == (200, {"ok": True, "removed": False, "why": youtube.KEPT_BRIEF})
    assert len(_trash(lib)) == 1 and lib.store.item(item) is None, "a look is no watch: still in Removed"
    assert _watched(lib, 150) == (200, {"ok": True, "removed": False, "put_back": True, "why": None})
    assert h.until(lambda: lib.store.item(item) is not None) and _trash(lib) == []
    record = json.loads(lib.store.conn.execute("SELECT pairing FROM pairings WHERE content_key = ?",
                                               (f"youtube:{VIDEO}",)).fetchone()[0])
    assert record["added_by"] == "ukai", "put back whole: its record as it was"
    status, line = _ask(lib, "GET", f"/v1/stats/youtube/{VIDEO}")
    assert line["in_library"] is True and "removed" not in line
    assert _watched(lib, 10) == (200, {"ok": True, "removed": False, "why": youtube.KEPT_YOURS})
    assert lib.store.item(item) is not None


def test_a_video_he_removed_himself_comes_back_on_a_real_watch_or_one_to_its_end(lib):
    """The lead's PROVISIONAL lean: his own Remove follows the same rule — a short video watched to its end counts as
    consuming it; an open alone never does."""
    item = _land(lib, auto=False)
    assert lib.writer.remove([item], label="Remove") is not None
    assert h.until(lambda: lib.store.item(item) is None)
    assert _watched(lib, 5)[1]["why"] == youtube.KEPT_BRIEF
    assert _watched(lib, 40, ended=True)[1].get("put_back") is True
    assert h.until(lambda: lib.store.item(item) is not None)


def test_a_watch_report_sent_again_before_its_put_back_lands_queues_no_second_one(lib):
    """Ukai resends a report whose answer it lost: while the first Put back still waits for the writer, the second
    answers put back too and queues nothing (a second Put back of the same row would show him an error)."""
    item = _land(lib)
    assert lib.writer.remove([item], label="Remove") is not None
    assert h.until(lambda: lib.store.item(item) is None)
    queued = []
    real = lib.writer.restore
    lib.writer.restore = lambda ids, label=None: queued.append(list(ids)) or True    # (held: not landed yet)
    try:
        assert _watched(lib, 200)[1].get("put_back") is True
        assert _watched(lib, 200)[1].get("put_back") is True
    finally:
        lib.writer.restore = real
    assert len(queued) == 1


def test_of_two_removes_of_one_video_the_newest_comes_back_and_a_skipped_folders_row_never_does(lib):
    """Removed, put back, removed again: the open Remove is the newest row. A trash row that isn't his Remove (`why`
    another: an add undone, a folder skipped) is no Removed entry (the Removed list's own rules)."""
    from modules.ukai import stats
    item = _land(lib)
    assert lib.writer.remove([item], label="Remove") is not None
    assert h.until(lambda: len(_trash(lib)) == 1)
    [(first, _i, _p)] = _trash(lib)
    assert lib.writer.restore([first]) is not None
    assert h.until(lambda: lib.store.item(item) is not None)
    assert lib.writer.remove([item], label="Remove") is not None
    assert h.until(lambda: len(_trash(lib)) == 1)
    [(second, _i, _p)] = _trash(lib)
    assert second != first and stats.removed_of(lib.store, "youtube", VIDEO)["trash_id"] == second
    state = json.loads(lib.store.conn.execute("SELECT item_state FROM trash WHERE id = ?", (second,)).fetchone()[0])
    raw = sqlite3.connect(lib.store.db_path)        # (the store's own handle refuses a hand-made write: a second one)
    try:
        with raw:
            raw.execute("UPDATE trash SET item_state = ? WHERE id = ?", (json.dumps(dict(state, why="undo_add")), second))
    finally:
        raw.close()
    assert stats.removed_of(lib.store, "youtube", VIDEO) is None
    assert _watched(lib, 300)[1].get("put_back") is None


def test_a_removed_videos_line_carries_the_figures_of_the_item_it_was(lib):
    """Rechecking its figures is why he opens it again: the removed line is the same line, not a blank."""
    item = _land(lib)
    status, before = _ask(lib, "GET", f"/v1/stats/youtube/{VIDEO}")
    assert lib.writer.remove([item], label="Remove") is not None
    assert h.until(lambda: lib.store.item(item) is None)
    status, after = _ask(lib, "GET", f"/v1/stats/youtube/{VIDEO}")
    assert status == 200 and after.pop("removed") is True and after.pop("in_library") is False
    assert after.pop("can_put_back") is True        # (v9: Ukai offers ↩ Put back, test_put_back.py)
    before.pop("in_library")
    assert after == before


@pytest.mark.parametrize("site, video", [("netflix", "81947281"),
                                         ("disneyplus", "3f2a9c1e-7b4d-4e8a-9c0f-1d2e3f4a5b6c")])
def test_a_removed_netflix_or_disney_episode_says_removed_not_send(lib, site, video):
    """UKAI-YT-AUTO-5: an episode Ukai sent from Netflix or Disney+ that he removed reads *Removed* as a YouTube video
    does — found by the pairing record its trash row kept (`netflix:<id>`), never by its name — not "Not in Surasura ·
    Send" (a Send would make a second item of what Put back can bring). Another id, or the same id on the other site, is
    in no Removed; its file purged from the trash, in no Removed either. Real text: Test Resources' sentences."""
    from modules.ukai import stats, subtitles
    import shutil
    other = "disneyplus" if site == "netflix" else "netflix"
    path = os.path.join(lib.data_dir, "Processed", f"鵜飼 S01E02 [{site}-{video}].txt")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    shutil.copyfile(os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))))), "tests", "Test Resources", lib.language, "sentence_words.txt"), path)
    sub = {"site": site, "video_id": video, "url": f"https://www.{site}.com/watch/{video}", "title": "鵜飼",
           "show": {"title": "鵜飼", "season": 1, "episode": 2}}
    told = []
    assert lib.writer.register([path], lambda p: subtitles.record(sub, lib.language), rules={},
                               done=lambda *c: told.append(c)) is not None
    assert h.until(lambda: told)
    item = lib.store.paired_item(f"{site}:{video}")
    assert item is not None
    status, before = _ask(lib, "GET", f"/v1/stats/{site}/{video}")
    assert status == 200 and before["in_library"] and "removed" not in before
    assert lib.writer.remove([item], label="Remove") is not None
    assert h.until(lambda: lib.store.item(item) is None)
    assert lib.store.paired_item(f"{site}:{video}") is None             # (its record went with it: the trash keeps it)
    status, after = _ask(lib, "GET", f"/v1/stats/{site}/{video}")
    assert status == 200 and after["removed"] is True and after["in_library"] is False
    gone = stats.removed_of(lib.store, site, video)
    assert gone["item"] == item and gone["title"]
    assert stats.removed_of(lib.store, other, video) is None
    assert stats.removed_of(lib.store, site, video[:-1] + ("0" if video[-1] != "0" else "1")) is None
    line = _ask(lib, "GET", f"/v1/stats/{other}/{video}")[1]
    line.pop("settings")                                # (Ukai's options ride along: UKAI-SYNC-2WAY)
    assert line == {"ok": True, "in_library": False, "language": lib.language}
    [(_t, _i, trashed)] = _trash(lib)
    os.remove(os.path.join(lib.data_dir, *trashed.split("/")))
    assert stats.removed_of(lib.store, site, video) is None             # purged: Put back could bring nothing


def test_with_the_short_watch_off_a_video_in_removed_still_needs_two_minutes_to_come_back(lib):
    """0 = the short watch never removes: an open must still not bring a video back, so the default's two minutes."""
    item = _land(lib)
    assert lib.writer.remove([item], label="Remove") is not None
    assert h.until(lambda: lib.store.item(item) is None)
    lib.settings["ukai_short_watch_minutes"] = 0
    assert _watched(lib, 60)[1]["why"] == youtube.KEPT_BRIEF
    assert _watched(lib, 120)[1].get("put_back") is True


def test_a_video_whose_file_was_purged_is_in_no_removed_and_is_added_again_as_any_new_one(lib):
    """Gone from the data folder's trash (the 30-day purge): Put back could bring nothing, so it is no longer Removed —
    an automatic add runs it again, and a watch report finds nothing to put back."""
    item = _land(lib)
    assert lib.writer.remove([item], label="Remove") is not None
    assert h.until(lambda: len(_trash(lib)) == 1)
    [(_t, _i, trashed)] = _trash(lib)
    os.remove(os.path.join(lib.data_dir, *trashed.split("/")))
    assert _watched(lib, 300) == (200, {"ok": True, "removed": False, "why": youtube.KEPT_LONG}), "nothing put back"
    if lib.language == "ja":
        lib.started.clear()
        assert _reopen(lib) == (200, {"ok": True, "queued": 1})
        assert [u for u, _r, _a in lib.started] == [[WATCH]]


def test_his_off_in_surasuras_settings_holds_whatever_ukai_heard(lib):
    """Ukai hears hello's say only at its next look (or not at all, an older Ukai): Surasura refuses by itself."""
    lib.settings["ukai_youtube_add"] = "off"
    status, got = _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH], "auto": True})
    assert (status, got["why"]) == (409, youtube.AUTO_OFF) and lib.started == []
    assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH]})[0] == 200, "his own Send: as it was"


def test_a_report_just_after_its_run_ended_waits_for_the_item_to_land(lib):
    """The run's end releases its link before its item reaches the writer: a report in that moment is busy (Ukai sends
    it again), never "not in the library" (it would keep a 10-second watch for good)."""
    runs = youtube.LinkRuns()
    assert runs.claim([WATCH])
    runs.release([WATCH])
    assert runs.running(VIDEO) and not runs.running("dQw4w9WgXcQ")
    runs._ended[WATCH] -= youtube.LANDING_GRACE + 1
    assert not runs.running(VIDEO)


def test_a_placing_rule_for_youtube_is_not_his_act(lib):
    """A YouTube placing rule places the arrival in the add itself (logged explicit): the short watch still applies;
    his own placement after it still keeps it."""
    _land(lib, rules={"youtube": "after-show"})
    assert _watched(lib, 30) == (200, {"ok": True, "removed": True, "why": None})


# --- the short watch (Y4) ----------------------------------------------------------------------------------------- #
def test_a_short_watch_of_a_video_ukai_added_by_itself_goes_to_removed_and_puts_back_whole(lib):
    """45 seconds of 2 minutes: the writer's own Remove — its file to the data folder's trash, its row in the trash
    table — and Put back brings the same video back with its record."""
    item = _land(lib)
    path = os.path.join(lib.data_dir, *lib.store.item(item)["rel_path"].split("/"))
    assert _watched(lib, 45) == (200, {"ok": True, "removed": True, "why": None})
    assert h.until(lambda: lib.store.item(item) is None)
    [(trash_id, trashed_item, trashed_path)] = _trash(lib)
    assert trashed_item == item and trashed_path and not os.path.exists(path)
    assert lib.landed.get(lib.language, VIDEO) is None, "once removed, forgotten: a second report keeps nothing"
    assert lib.writer.restore([trash_id]) is not None
    assert h.until(lambda: lib.store.paired_item(f"youtube:{VIDEO}") is not None)
    assert os.path.exists(path)


@pytest.mark.parametrize("seconds, ended, minutes, why", [
    (120, False, 2, youtube.KEPT_LONG),          # two minutes is enough
    (30, True, 2, youtube.KEPT_ENDED),           # a short video watched to the end (Y5's, never this rule's)
    (30, False, 0, youtube.KEPT_OFF),            # the rule off
    (299, False, 5, None),                       # his own threshold: under 5 minutes goes
    (30, False, "2", None),                      # a hand-edited value it can't read: the default, 2
])
def test_the_short_watch_keeps_a_long_watch_an_ended_one_and_everything_while_off(lib, seconds, ended, minutes, why):
    lib.settings["ukai_short_watch_minutes"] = minutes
    item = _land(lib)
    status, got = _watched(lib, seconds, ended)
    assert status == 200 and got["removed"] is (why is None) and got["why"] == why
    if why is not None:
        assert lib.store.item(item) is not None and _trash(lib) == []


def test_a_video_he_studied_with_study_this_now_is_never_the_short_watchs(lib):
    # UKAI-WATCH-FIRST (v13): ▶ Study this now is acting on it — 30 s, then off to watch it later, kept
    item = _land(lib)
    status, got = _ask(lib, "POST", "/v1/youtube/watched", {"schema": 1, "video": VIDEO, "seconds": 30,
                                                           "ended": False, "studied": True})
    assert (status, got) == (200, {"ok": True, "removed": False, "why": youtube.KEPT_STUDIED})
    assert lib.store.item(item) is not None and _trash(lib) == []


def test_a_video_he_added_himself_is_never_removed_however_short(lib):
    item = _land(lib, auto=False)
    assert _watched(lib, 5) == (200, {"ok": True, "removed": False, "why": youtube.KEPT_YOURS})
    assert lib.store.item(item) is not None


def _video_file(lib, tmp_path):
    """A video file on disk for Connect's *Link…* (its real record reads the file)."""
    video = tmp_path / "Videos" / f"[Group] {names(lib.language)[3]} - 01 (1080p).mkv"
    video.parent.mkdir(exist_ok=True)
    video.write_bytes(os.urandom(4096))
    return str(video)


@pytest.mark.parametrize("act", ["move", "pin", "watch", "mined", "card", "made", "prestudy", "unprestudy",
                                 "link", "mine"])
def test_a_video_he_acted_on_since_it_came_in_is_kept(lib, act, tmp_path):
    """Moved or ordered (its `changed_in` moved on from the one it landed with: Undo's own rule), pinned,
    marked watched, mined or asked to be (*Mine them too*), a card linked to it, Connect's record of the cards it made
    from it (`cards_of`), marked pre-studied or un-marked again, or its video linked by Connect's *Link…* (status
    writes and a pairing: no `changed_in`): his, kept. (A group needs a move out of New arrivals first: that move
    keeps it.)"""
    item = _land(lib)
    if act == "move":
        seq = lib.writer.move([item], "now", end=True)
    elif act == "pin":
        seq = lib.writer.pin([item])
    elif act == "made":
        seq = lib.store.record_made(item, [(names(lib.language)[3], [1765790000002])])
    elif act in ("prestudy", "unprestudy"):
        seq = lib.store.set_prestudied([item], True, "press")
        if act == "unprestudy":                  # (on, then off again: still his press — the date gone, 'off' kept)
            seq = lib.store.set_prestudied([item], False, "press")
            assert lib.store.item(item)["prestudied_at"] is None
    elif act == "link":
        seq = lib.writer.link_video(item, _video_file(lib, tmp_path))
    elif act == "mine":                         # New arrivals' *Mine them too* (a status write: no `changed_in`)
        seq = lib.writer.ask_mining([item])
    else:
        seq = 1
        with lib.store._writing():
            if act == "watch":
                lib.store.conn.execute("UPDATE items SET watched = 1 WHERE id = ?", (item,))
            elif act == "mined":
                lib.store.conn.execute("UPDATE items SET mined_at = '2026-12-15T09:00:00' WHERE id = ?", (item,))
            else:
                lib.store.conn.execute("INSERT INTO anki_links (item_id, note_id, source, linked_at) "
                                       "VALUES (?, 1765790000001, 'connect', '2026-12-15T09:00:00')", (item,))
    assert seq is not None and lib.writer.idle(10)
    assert _watched(lib, 20) == (200, {"ok": True, "removed": False, "why": youtube.KEPT_ACTED})
    assert lib.store.item(item) is not None and _trash(lib) == []


@pytest.mark.parametrize("act", ["move", "pin", "link"])
def test_a_change_he_queued_just_before_the_short_watchs_remove_still_wins(lib, act, tmp_path):
    """His move (or pin, or *Link…*) is queued while the store is busy, so the report's look still finds the item as
    it landed and queues the Remove behind it. The writer asks again when the Remove's turn comes (`Store.acted_on`,
    under its write lock): his change is there by then, and the Remove takes nothing — no file to the trash, no row in
    Removed."""
    item = _land(lib)
    landed_in = lib.store.item(item)["changed_in"]
    video = _video_file(lib, tmp_path) if act == "link" else None
    with lib.store._writing():                  # the store busy: the writer's queue waits behind this lock
        seq = (lib.writer.move([item], "now", end=True) if act == "move" else lib.writer.pin([item]) if act == "pin"
               else lib.writer.link_video(item, video))
        assert seq is not None
        assert _watched(lib, 20) == (200, {"ok": True, "removed": True, "why": None})     # (looked before his change)
    assert lib.writer.idle(10)
    row = lib.store.item(item)
    assert row is not None and _trash(lib) == [], "his change, queued first, wins over the automatic removal"
    assert (row["changed_in"] != landed_in if act == "move" else row["pinned"] is not None if act == "pin"
            else lib.store.conn.execute("SELECT COUNT(*) FROM pairings WHERE item_id = ?", (item,)).fetchone()[0] == 2)
    newest = lib.writer.newest()
    assert newest is None or newest.kind != "remove", "no Remove on the Undo stack"


def test_a_short_watchs_remove_replayed_from_the_journal_still_loses_to_his_change(lib):
    """A Remove stuck behind a busy store is journalled (JSON) and replayed at the next start, after his own change
    replayed ahead of it: the journal keeps its `untouched`, so the replay asks `acted_on` again and takes nothing."""
    item = _land(lib)
    landed_in = lib.store.item(item)["changed_in"]
    cmd = {"op": "remove", "ids": [item], "label": None, "at": M._queued_at(),
           "untouched": [[item, landed_in, f"youtube:{VIDEO}"]]}
    replayed = M._from_entry(json.loads(json.dumps(M._entry(cmd), ensure_ascii=False)))
    assert replayed["untouched"] == cmd["untouched"], "the journal keeps the landing state"
    assert lib.writer.pin([item]) is not None and lib.writer.idle(10)          # (his change, replayed first)
    assert lib.writer._remove(lib.store, replayed) is None
    assert lib.store.item(item) is not None and _trash(lib) == []


def test_a_video_whose_record_no_longer_names_ukai_is_kept(lib):
    """The durable provenance decides too: a record written again without Ukai's mark (his own Send of it) is his."""
    item = _land(lib)
    with lib.store._writing():
        (text,) = lib.store.conn.execute("SELECT pairing FROM pairings WHERE item_id = ?", (item,)).fetchone()
        record = json.loads(text)
        del record["added_by"]
        lib.store.conn.execute("UPDATE pairings SET pairing = ? WHERE item_id = ?", (json.dumps(record), item))
    assert _watched(lib, 20)[1]["why"] == youtube.KEPT_YOURS and lib.store.item(item) is not None


def test_an_automatic_add_not_seen_landing_in_this_process_is_kept(lib):
    """After a restart the landing state is gone: kept, never removed on a guess."""
    item = _land(lib)
    lib.landed.forget(lib.language, VIDEO)
    assert _watched(lib, 20)[1]["why"] == youtube.KEPT_YOURS and lib.store.item(item) is not None


def test_a_report_for_a_video_not_in_the_library_keeps_nothing(lib):
    assert _watched(lib, 20) == (200, {"ok": True, "removed": False, "why": youtube.KEPT_ABSENT})


def test_a_report_while_its_transcript_still_comes_waits_and_is_answered_after(lib, monkeypatch):
    """Added a moment ago, left before the downloader finished: busy (Ukai sends it again), never "not in" (which
    Ukai would take as final). (Japanese: a Chinese library takes no automatic add.)"""
    if lib.language != "ja":
        return
    assert _ask(lib, "POST", "/v1/youtube", {"schema": 1, "urls": [WATCH], "auto": True})[0] == 200
    status, got = _watched(lib, 20)
    assert (status, got["why"]) == (503, youtube.STILL_ADDING)
    item = _land(lib)
    monkeypatch.setattr(youtube, "LANDING_GRACE", 0.0)       # (its item is in: no landing moment to wait out)
    lib.started[0][1]()                                     # the run ended: its link let go
    assert _watched(lib, 20)[1]["removed"] is True and h.until(lambda: lib.store.item(item) is None)


@pytest.mark.parametrize("body", [
    {"schema": 2, "video": VIDEO, "seconds": 3},
    {"schema": 1, "video": "../../etc/x", "seconds": 3},
    {"schema": 1, "video": VIDEO, "seconds": -1},
    {"schema": 1, "video": VIDEO, "seconds": True},
    {"schema": 1, "video": VIDEO, "seconds": 1e300},
    {"schema": 1, "video": VIDEO, "seconds": 3, "ended": "yes"},
    {"schema": 1, "video": "ｋ３ＧｕＣｋＴａ３Ｖ４", "seconds": 3},          # full-width letters: not an id
])
def test_a_report_the_contract_doesnt_take_is_a_400_and_removes_nothing(lib, body):
    item = _land(lib)
    assert _ask(lib, "POST", "/v1/youtube/watched", body)[0] == 400
    assert lib.store.item(item) is not None


def test_the_report_needs_the_pairing_and_a_library_open(lib, monkeypatch):
    item = _land(lib)
    assert _watched(lib, 5, token="W" * 32)[0] == 401
    assert _watched(lib, 5, origin="https://www.youtube.com")[0] == 403
    assert lib.store.item(item) is not None


def test_the_landing_record_keeps_only_automatic_adds_and_forgets_the_oldest_past_its_cap():
    kept = youtube.Landed(kept=2)
    told = kept.told("ja")
    told({"video_id": "aaaaaaaaaaa"}, 1, 5)                          # his own add: no mark
    told({"video_id": "bbbbbbbbbbb", "added_by": "ukai"}, 2, 6)
    told({"video_id": "ccccccccccc", "added_by": "ukai"}, 3, 7)
    told({"video_id": "ddddddddddd", "added_by": "ukai"}, 4, 8)
    assert kept.get("ja", "aaaaaaaaaaa") is None and kept.get("ja", "bbbbbbbbbbb") is None
    assert kept.get("ja", "ddddddddddd") == (4, 8) and kept.get("zh", "ddddddddddd") is None


# --- the window's half -------------------------------------------------------------------------------------------- #
@pytest.fixture
def window_run(monkeypatch):
    import modules.youtube_downloader as downloader
    from app.qt import windows
    bar, handed, fetched = [], [], []
    shell = SimpleNamespace(services=SimpleNamespace(writer=SimpleNamespace(language="ja")))
    monkeypatch.setattr(windows, "say_in_bar", lambda _shell, line: bar.append(line))

    def arrivals(_shell, **kw):
        handed.append(kw)
        return lambda created: None
    monkeypatch.setattr(windows, "youtube_arrivals", arrivals)
    monkeypatch.setattr(downloader, "fetch_links",
                        lambda _shell, urls, language, said, ended: fetched.append((urls, ended)))
    return SimpleNamespace(shell=shell, bar=bar, handed=handed, fetched=fetched)


def test_the_windows_automatic_run_marks_its_records_says_its_own_line_and_nothing_for_a_video_in_already(window_run):
    w = window_run
    qt_youtube.run(w.shell, [WATCH], lambda: None, True)
    [kw] = w.handed
    assert kw["mark"] == youtube.AUTO_ADDED and callable(kw["landed"])
    assert w.bar == [youtube.STARTED_AUTO]
    w.fetched[0][1]([], [])                                 # nothing new: he opened a video in already
    assert w.bar == [youtube.STARTED_AUTO]
    qt_youtube.run(w.shell, [WATCH], lambda: None)          # his own Send: as before
    assert w.handed[1] == {} and w.bar[-1] == youtube.STARTED.format(n=1)
