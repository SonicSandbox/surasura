# SPDX-License-Identifier: GPL-3.0-or-later
"""↩ Put back from Ukai (UKAI-FOLLOW; Sonic's yes 2026-12-17, UKAI-TIDY Q2; Ukai's CONTRACT.md v9): a YouTube video in his
Removed shows *↩ Put back* in Ukai's popup instead of *Send this video*; its press is `POST /v1/youtube/put-back`, the
store's own Put back over the pairing (the writer's `restore`, undoable) — never the downloader run again.

On a real migrated library of each language (Japanese and Chinese show names from tests/Test Resources), the window's
real writer (its Remove to the trash, its Put back, its Undo), the YouTube downloader's real pairing record, through the
real door's Ukai class (`test_youtube_auto`'s fixture).

What a wrong answer would cost a learner: a press that downloads the transcript again as a second item beside the one
in Removed; a Put back he can't undo; a video put back by hand that the short watch then throws out again; a press on a
video purged from the trash that seems to work and brings nothing; a second press that shows him an error.
"""
import os

import pytest

from modules.ukai import youtube
from modules.ukai.tests.test_youtube_auto import VIDEO, WATCH, _ask, _land, _trash, _watched, lib  # noqa: F401
from tests import services_helpers as h


def _put_back(lib, video=VIDEO, **kw):
    return _ask(lib, "POST", "/v1/youtube/put-back", {"schema": 1, "video": video}, **kw)


def _removed(lib, auto=True):
    item = _land(lib, auto=auto)
    assert lib.writer.remove([item], label="Remove") is not None
    assert h.until(lambda: lib.store.item(item) is None)
    return item


def test_hello_says_contract_nine_or_later():
    from modules import ukai
    assert ukai.CONTRACT >= 9          # (v10, UKAI-SCORE, holds v9's Put back)


def test_a_removed_youtube_videos_line_says_ukai_may_offer_put_back_and_one_in_the_library_does_not(lib):
    """The popup offers ↩ Put back only on Surasura's word (an older Surasura has no such route: Send stays)."""
    _land(lib)
    status, line = _ask(lib, "GET", f"/v1/stats/youtube/{VIDEO}")
    assert status == 200 and line["in_library"] is True and "can_put_back" not in line
    lib.writer.remove([lib.store.paired_item(f"youtube:{VIDEO}")], label="Remove")
    assert h.until(lambda: len(_trash(lib)) == 1)
    status, line = _ask(lib, "GET", f"/v1/stats/youtube/{VIDEO}")
    assert status == 200 and line["removed"] is True and line["can_put_back"] is True


def test_put_back_brings_the_same_item_back_whole_and_runs_no_download(lib):
    """The store's own Put back: the same item id, its pairing record as it was (Ukai's mark kept), its trash row
    restored; the downloader never asked."""
    item = _removed(lib)
    lib.started.clear()
    assert _put_back(lib) == (200, {"ok": True, "put_back": True})
    assert h.until(lambda: lib.store.item(item) is not None) and _trash(lib) == []
    assert lib.started == [], "no yt-dlp run: Put back, not Send"
    assert lib.store.paired_item(f"youtube:{VIDEO}") == item
    status, line = _ask(lib, "GET", f"/v1/stats/youtube/{VIDEO}")
    assert line["in_library"] is True and "removed" not in line and "can_put_back" not in line


def test_put_back_from_ukai_is_undone_by_surasuras_undo_back_into_removed(lib):
    """Undoable like Removed's own button: Ctrl+Z (the newest change) sends it to Removed again; its label names it."""
    item = _removed(lib, auto=False)
    assert _put_back(lib)[0] == 200
    assert h.until(lambda: lib.store.item(item) is not None)
    assert lib.writer.undo() is not None
    assert h.until(lambda: lib.store.item(item) is None and len(_trash(lib)) == 1)
    assert _ask(lib, "GET", f"/v1/stats/youtube/{VIDEO}")[1]["removed"] is True


def test_a_second_put_back_after_its_undo_brings_the_video_back_again(lib):
    """Put back, Undo in Surasura (to Removed again), then ↩ Put back once more: the video comes back again — never an
    answer of ok that does nothing (H8: the press's mark is the trash row's, and Undo's Remove makes a new row)."""
    item = _removed(lib, auto=False)
    for _round in range(2):
        assert _put_back(lib) == (200, {"ok": True, "put_back": True})
        assert h.until(lambda: lib.store.item(item) is not None and _trash(lib) == [])
        assert lib.writer.undo() is not None
        assert h.until(lambda: lib.store.item(item) is None and len(_trash(lib)) == 1)
    assert _put_back(lib) == (200, {"ok": True, "put_back": True})
    assert h.until(lambda: lib.store.item(item) is not None and _trash(lib) == [])


def test_a_video_back_in_the_library_under_a_new_name_is_never_put_back_beside_itself(lib):
    """Removed, then downloaded again under its new title (a popup open from before): the old row in Removed is not his
    to bring back now — a 409, and the library keeps the one item (H9: never the video twice)."""
    old = _removed(lib, auto=False)
    again = _land(lib, auto=False, n=30)
    assert _put_back(lib)[0] == 409
    assert lib.store.item(old) is None and lib.store.item(again) is not None and len(_trash(lib)) == 1


def test_the_put_back_carries_its_own_label_with_the_videos_title(lib):
    from modules.ukai import stats
    _removed(lib)
    title = stats.removed_of(lib.store, "youtube", VIDEO)["title"]
    assert title, "the downloader's title, kept by the Remove"
    labels = []
    real = lib.writer.restore
    lib.writer.restore = lambda ids, label=None: labels.append(label) or real(ids, label=label)
    try:
        assert _put_back(lib)[0] == 200
    finally:
        lib.writer.restore = real
    assert labels == [youtube.PUT_BACK_ASKED.format(title=title)] and title in labels[0]


def test_a_video_put_back_by_hand_is_never_the_short_watchs_again(lib):
    """Ukai added it by itself, the short watch took it out, he put it back by hand: a short look after that keeps it
    (back by his own press, no longer the automatic add the rule acts on)."""
    item = _land(lib)
    assert _watched(lib, 20)[1]["removed"] is True
    assert h.until(lambda: lib.store.item(item) is None)
    assert _put_back(lib)[0] == 200
    assert h.until(lambda: lib.store.item(item) is not None)
    assert _watched(lib, 10) == (200, {"ok": True, "removed": False, "why": youtube.KEPT_YOURS})
    assert lib.store.item(item) is not None


def test_a_second_press_before_the_first_lands_queues_no_second_put_back(lib):
    """A double click, or Ukai sending again an answer it lost: one Put back (a second of the same row would show him
    an error); both presses answer put back."""
    _removed(lib)
    queued = []
    real = lib.writer.restore
    lib.writer.restore = lambda ids, label=None: queued.append(list(ids)) or True     # (held: not landed yet)
    try:
        assert _put_back(lib) == (200, {"ok": True, "put_back": True})
        assert _put_back(lib) == (200, {"ok": True, "put_back": True})
    finally:
        lib.writer.restore = real
    assert len(queued) == 1


def test_a_video_in_no_removed_is_a_409_with_plain_words_and_nothing_changes(lib):
    """In the library already, never in it, or its file purged from the trash: nothing to put back — words Ukai shows,
    never a Put back that brings nothing."""
    assert _put_back(lib) == (409, {"ok": False, "why": youtube.NOT_REMOVED, "kind": "refused"})
    item = _land(lib)
    assert _put_back(lib)[0] == 409 and lib.store.item(item) is not None
    lib.writer.remove([item], label="Remove")
    assert h.until(lambda: len(_trash(lib)) == 1)
    [(_t, _i, trashed)] = _trash(lib)
    os.remove(os.path.join(lib.data_dir, *trashed.split("/")))      # (the 30-day purge passed)
    assert _put_back(lib)[0] == 409 and _trash(lib) != [] and lib.store.item(item) is None


@pytest.mark.parametrize("body", [{"schema": 1}, {"schema": 2, "video": VIDEO}, {"schema": 1, "video": "short"},
                                  {"schema": 1, "video": "k3GuCkTa3V/"}, {"schema": 1, "video": 12345678901},
                                  {"schema": 1, "video": "ｋ３ＧｕＣｋＴａ３Ｖ４"}])
def test_a_body_the_contract_doesnt_take_is_a_400_and_nothing_is_put_back(lib, body):
    item = _removed(lib)
    status, got = _ask(lib, "POST", "/v1/youtube/put-back", body)
    assert status == 400 and got["kind"] == "body"
    assert lib.store.item(item) is None and len(_trash(lib)) == 1


def test_put_back_needs_the_pairing(lib):
    item = _removed(lib)
    assert _put_back(lib, token="X" * 32)[0] == 401
    assert _put_back(lib, origin="chrome-extension://" + "a" * 32)[0] in (401, 403)
    assert lib.store.item(item) is None and len(_trash(lib)) == 1


def test_a_read_only_library_is_busy_and_a_refused_put_back_is_never_remembered_as_queued(lib):
    item = _removed(lib)
    real = lib.writer.restore
    lib.writer.restore = lambda ids, label=None: None        # (the writer refuses: a read-only library)
    try:
        status, got = _put_back(lib)
    finally:
        lib.writer.restore = real
    assert status == 503 and got["kind"] == "busy"
    assert _put_back(lib)[0] == 200, "a refused Put back is never remembered as queued"
    assert h.until(lambda: lib.store.item(item) is not None)


def test_no_library_open_is_busy_before_anything_is_read():
    """No writer (no library open in the window): 503 *busy*, Ukai says so and keeps the button."""
    from types import SimpleNamespace

    from app import door
    route = youtube.put_back_route(lambda: None, landed=youtube.Landed())
    with pytest.raises(door.RouteError) as raised:
        route(SimpleNamespace(json=lambda limit=None: {"schema": 1, "video": VIDEO}))
    assert raised.value.status == 503 and raised.value.kind == "busy"
