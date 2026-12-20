# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's held videos and the page's captions (UKAI-STALE, 2026-12-19): a YouTube video kept through YouTube's
bot-check hold (`held.json`, FRICTION-UKAI) comes in by the captions its page shows as soon as Ukai sends them — no
download, out of the kept record — and captions sent always win over a link of the same video, in either order. And
`hello` says which Ukai build this Surasura put in the learner's folder (`ukai_build`), so a browser still running an
older Ukai reloads it.

Real libraries of each language (tests/Test Resources show names), the window's real writer, the real door's Ukai
class; the captions are YouTube-shaped json3 bodies made from real subtitle lines (`test_youtube_captions`).

What a wrong answer would cost a learner: a video stuck on ⏳ for the hour of YouTube's wait while its captions were on
his screen (Sonic's laptop, 3.0.28.1, 18:08); a second, downloaded copy of a video already in by its captions; a
yt-dlp call at the hold's end for nothing; his own Send turned into Ukai's automatic add (the short watch would then
throw it out).
"""
import json
import os

import pytest

from app import youtube_hold
from modules import ukai
from modules.ukai import captions as page, held, youtube
from tests import services_helpers as h

from modules.ukai.tests.test_youtube_auto import _ask
from modules.ukai.tests.test_youtube_captions import (VIDEO, WATCH, _hold, _item, _send, captions_body, lib,  # noqa: F401
                                                     window)


def _hold_ends(monkeypatch):
    monkeypatch.setattr(youtube_hold, "held", lambda now=None, site=youtube_hold.YOUTUBE: None)
    held.default().fire()


# --- a held video, then its captions --------------------------------------------------------------------------------- #
def test_a_held_video_comes_in_by_the_captions_sent_later_and_leaves_the_kept_record(lib, window, monkeypatch):
    """The laptop's case: the link came with no captions in the hold (kept, ⏳ on its way); Ukai then sends the page's
    captions. They are taken at once (no download), the kept link is gone, and the hold's end runs nothing."""
    _hold(monkeypatch)
    assert _send(lib) == (200, {"ok": True, "queued": 1, "held": True})
    assert held.default().kept(VIDEO) and lib.started == []
    assert not youtube.present(lib.writer, VIDEO, page.of({"captions": captions_body(lib.language)}, VIDEO)), \
        "a held video is not in: its captions are written"
    status, got = _send(lib, captions_body(lib.language))
    assert status == 200 and got == {"ok": True, "queued": 1, "added": 1, "from": "captions", "asr": False}
    assert not held.default().kept(VIDEO), "out of held.json"
    [job] = lib.started
    assert job.rest[0] is False, "his Send stays his"
    window.run(job)
    assert h.until(lambda: window.landed) and _item(lib) is not None and window.fetched == []
    _hold_ends(monkeypatch)
    assert len(lib.started) == 1 and window.fetched == [], "nothing run at the hold's end"


def test_the_captions_of_a_video_ukai_kept_by_itself_land_as_its_automatic_add(lib, window, monkeypatch):
    """Ukai's automatic add kept in the hold, its captions sent later from the popup's look (no `auto` in that post):
    it lands as Ukai's own add still (its mark: the short watch's rule), never as his."""
    if lib.language != "ja":
        pytest.skip("the automatic add is the Japanese library's (Y1)")
    _hold(monkeypatch)
    assert _send(lib, auto=True) == (200, {"ok": True, "queued": 1, "held": True})
    assert _send(lib, captions_body("ja"))[0] == 200
    [job] = lib.started
    assert job.rest[0] is True
    window.run(job)
    assert window.arrivals == [youtube.AUTO_ADDED]
    assert not held.default().kept(VIDEO)


def test_the_captions_of_his_kept_send_stay_his_even_sent_as_an_automatic_add_with_his_off(lib, window, monkeypatch):
    """His Send kept in the hold; Ukai's automatic add then sends the captions (`auto: true`) while Surasura's
    *Add YouTube videos I open* is Off: his Send decides — taken, unmarked, never refused as an automatic add."""
    if lib.language != "ja":
        pytest.skip("the automatic add is the Japanese library's (Y1)")
    _hold(monkeypatch)
    assert _send(lib)[0] == 200
    lib.settings["ukai_youtube_add"] = "off"
    status, got = _send(lib, captions_body("ja"), auto=True)
    assert status == 200 and got["from"] == "captions"
    window.run(lib.started[0])
    assert window.arrivals == [None]


def test_captions_not_the_videos_text_leave_the_held_link_kept(lib, monkeypatch):
    """Captions too short to be the video's go the link's way: in the hold that is the kept link, still kept."""
    _hold(monkeypatch)
    assert _send(lib)[0] == 200
    short = captions_body(lib.language)
    short["cues"] = short["cues"][:1]
    assert _send(lib, short) == (200, {"ok": True, "queued": 1, "held": True})
    assert held.default().kept(VIDEO) and lib.started == []


def test_captions_not_taken_leave_the_posts_own_add_and_his_off_still_refuses_it(lib, monkeypatch):
    """His Send kept in the hold; Ukai's automatic add then posts captions too short to be the video's, with his Off:
    no captions are taken, so the post is the automatic add it says it is — refused by his Off (409), as before
    UKAI-STALE — and his kept Send stays his (review: the kept record's say held only for captions taken)."""
    if lib.language != "ja":
        pytest.skip("the automatic add is the Japanese library's (Y1)")
    _hold(monkeypatch)
    assert _send(lib)[0] == 200
    lib.settings["ukai_youtube_add"] = "off"
    short = captions_body("ja")
    short["cues"] = short["cues"][:1]
    status, got = _send(lib, short, auto=True)
    assert status == 409 and got.get("kind") == "refused", got
    assert held.default().auto_of(VIDEO, "ja") is False and lib.started == []


def test_a_run_that_cant_start_keeps_the_held_link(lib, monkeypatch):
    """The window can't take the captions' run: the kept link stays for the hold's end (never lost)."""
    _hold(monkeypatch)
    assert _send(lib)[0] == 200

    def broken(_values):
        raise RuntimeError("the run couldn't be handed to the window")
    monkeypatch.setattr(youtube, "hears", broken)      # (inside the hand-over: as a start that fails)
    status, _got = _send(lib, captions_body(lib.language, asr=True))
    assert status == 503 and lib.started == []      # (the door: an error is busy, Ukai asks again)
    assert held.default().kept(VIDEO)


# --- captions first, then a link ------------------------------------------------------------------------------------- #
def test_a_link_in_the_hold_while_its_captions_land_is_in_and_never_kept(lib, window, monkeypatch):
    """An older Ukai's link-only post of a video whose captions are landing now: in, nothing kept, nothing run."""
    _hold(monkeypatch)
    assert _send(lib, captions_body(lib.language))[0] == 200
    assert _send(lib) == (200, {"ok": True, "queued": 0, "in": True})
    assert not held.default().kept(VIDEO)
    window.run(lib.started[0])
    assert h.until(lambda: window.landed)
    assert _send(lib) == (200, {"ok": True, "queued": 0, "in": True}), "and once landed"
    assert len(lib.started) == 1 and not held.default().kept(VIDEO)


def test_a_link_in_the_hold_for_a_video_in_the_library_is_in_and_never_kept(lib, window, monkeypatch):
    """Landed by its captions earlier (its run's grace long over): an automatic or a pressed link in the hold is in."""
    assert _send(lib, captions_body(lib.language))[0] == 200
    window.run(lib.started[0])
    assert h.until(lambda: window.landed) and _item(lib) is not None
    monkeypatch.setattr(youtube, "LANDING_GRACE", 0.0)
    _hold(monkeypatch)
    assert _send(lib) == (200, {"ok": True, "queued": 0, "in": True})
    if lib.language == "ja":
        assert _send(lib, auto=True) == (200, {"ok": True, "queued": 0, "in": True})
    assert not held.default().kept(VIDEO) and len(lib.started) == 1


def test_a_link_in_the_hold_for_a_video_not_in_is_still_kept(lib, monkeypatch):
    """The hold itself is right (FRICTION-UKAI): a link with no captions for a video not in is kept, as before."""
    _hold(monkeypatch)
    assert _send(lib) == (200, {"ok": True, "queued": 1, "held": True})
    assert held.default().kept(VIDEO)


def test_a_kept_link_whose_video_came_in_meanwhile_is_dropped_at_the_holds_end(lib, window, monkeypatch):
    """The record couldn't be written when the captions came (its link still kept): at the hold's end the video is in,
    so the link is dropped, said in the log — never a yt-dlp run for a video in already."""
    _hold(monkeypatch)
    assert _send(lib)[0] == 200
    monkeypatch.setattr(held.Held, "drop", lambda self, video, language: False)
    assert _send(lib, captions_body(lib.language))[0] == 200
    assert held.default().kept(VIDEO)
    window.run(lib.started[0])
    assert h.until(lambda: window.landed)
    monkeypatch.setattr(youtube, "LANDING_GRACE", 0.0)
    _hold_ends(monkeypatch)
    assert len(lib.started) == 1 and not held.default().kept(VIDEO)


# --- the record's two new reads -------------------------------------------------------------------------------------- #
def test_drop_takes_only_that_videos_links_of_that_language(tmp_path):
    other = WATCH.replace(VIDEO, "dQw4w9WgXcQ")
    kept = held.Held(path=str(tmp_path / "held.json"))
    assert kept.keep([WATCH], True, "ja") and kept.keep([other, WATCH], False, "ja") and kept.keep([WATCH], False, "zh")
    assert kept.drop(VIDEO, "ja")
    assert [(e["urls"], e["language"]) for e in kept._read()] == [([other], "ja"), ([WATCH], "zh")]
    assert kept.drop("zzzzzzzzzzz", "ja"), "nothing of it kept: nothing to drop, no write"
    assert kept.auto_of(VIDEO, "ja") is None and kept.auto_of(VIDEO, "zh") is False


def test_auto_of_his_send_beats_ukais_and_an_unreadable_record_is_none(tmp_path):
    path = tmp_path / "held.json"
    kept = held.Held(path=str(path))
    assert kept.keep([WATCH], True, "ja")
    assert kept.auto_of(VIDEO, "ja") is True
    assert kept.keep([WATCH, WATCH.replace(VIDEO, "dQw4w9WgXcQ")], False, "ja")
    assert kept.auto_of(VIDEO, "ja") is False, "any Send of his among the kept links makes it his"
    path.write_text("{not json", encoding="utf-8")
    assert kept.auto_of(VIDEO, "ja") is None and kept.drop(VIDEO, "ja")


# --- hello: the build this Surasura vendored -------------------------------------------------------------------------- #
@pytest.mark.parametrize("record, build", [
    ({"ukai": {"version": "0.2.0.412"}}, "0.2.0.412"),
    (None, None),                                       # (Ukai not set up: no folder, no record)
    ("{garbage", None),
    ({"ukai": {"version": 412}}, None),
    ({"ukai": {"version": "0.2.0.412; rm"}}, None),
    ({"files": {}}, None),
    ({"ukai": {"version": "\u0660.\u0662"}}, None),       # (a digit, not an ASCII one: never a manifest version)
])
def test_hello_says_the_ukai_build_in_the_learners_folder(lib, monkeypatch, tmp_path, record, build):
    from app.services import ukai_setup
    path = tmp_path / "ukai.json"
    if record is not None:
        path.write_text(record if isinstance(record, str) else json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(ukai_setup, "installed_record", lambda: str(path))
    status, got = _ask(lib, "GET", "/v1/hello", token=None, origin=None)
    assert status == 200 and got["ukai_build"] == build


def test_installed_version_reads_the_kept_record_beside_the_folder(monkeypatch, tmp_path):
    from app import path_utils
    from app.services import ukai_setup
    monkeypatch.setattr(path_utils, "get_local_data_path", lambda: str(tmp_path))
    assert ukai_setup.installed_version() is None
    (tmp_path / "ukai.json").write_text(json.dumps({"ukai": {"version": "0.2.0.7"}}), encoding="utf-8")
    assert ukai_setup.installed_version() == "0.2.0.7"
    assert ukai.BUILD.match("0.2.0.7") and not ukai.BUILD.match("0.2.0.7\n")
