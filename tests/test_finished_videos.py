"""FINISHED-VIDEOS (the spec, tracks/library/work/finished-videos/SPEC.md; Sonic 12-13): a finished folder of videos,
added through Finished's *Add what you finished before…*, is read where it is as a source whose new items land in
Finished (`roots.placement = 'finished'`), dated *Earlier* — a video with no subtitle waits there (*No subtitles yet*)
and is filled in place by the one waiting path (its own track, hato, a subtitle beside it), never counted (N15).

Why these matter: a finished root's item landing in New arrivals would ask the learner to place what he already said
was finished; a plain source sending its items to Finished would hide his new episodes; a fill that moved the item
out of Finished would count words he finished long ago. Every test runs for Japanese and Chinese alike under the
per-test SURASURA_TEST_ROOT, with real subtitles from tests/Test Resources/, tiny fake .mkv bytes and made-up show
names in a temp "source" folder.
"""
import os

import pytest

from app import library_store as ls
from tests.test_library_store_sources import _empty, _events, _found, _source_root, _tier
from tests.test_library_store_support import LANGUAGES, names
from tests.test_library_store_waiting import _subtitle, _video


def _graduated_at(store, item_id):
    return store.conn.execute("SELECT graduated_at FROM items WHERE id = ?", (item_id,)).fetchone()[0]


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_finished_source_is_written_with_its_placement_and_survives_a_reopen(language):
    """One INSERT writes the root and its placement together (a crash never leaves a plain source that would send
    these videos to New arrivals); `sources()` says it; a plain source says None; the same folder again is its row,
    its placement never changed by a second add."""
    store, data_dir = _empty(language)
    fin, plain = _source_root("finished"), _source_root("plain")
    with store:
        root = store.add_source(fin, placement=ls.FINISHED_PLACEMENT)
        other = store.add_source(plain)
        by_id = {r["id"]: r for r in store.sources(counts=False)}
        assert by_id[root]["placement"] == ls.FINISHED_PLACEMENT and by_id[other]["placement"] is None
        assert store.add_source(fin) == root and store.add_source(plain, placement=ls.FINISHED_PLACEMENT) == other
        by_id = {r["id"]: r for r in store.sources(all=True)}
        assert by_id[root]["placement"] == ls.FINISHED_PLACEMENT and by_id[other]["placement"] is None
        user_files = store.user_files_dir
    again = ls.open_store(language, data_dir, user_files)
    with again:
        assert {r["id"]: r["placement"] for r in again.sources(counts=False)} == {root: ls.FINISHED_PLACEMENT,
                                                                                  other: None}
    with pytest.raises(ValueError):
        ls.open_store(language, data_dir, user_files).add_source(_source_root("odd"), placement="soon")


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_new_item_of_a_finished_source_lands_in_finished_dated_earlier(language):
    """Waiting videos and subtitled episodes alike: Finished's end, `graduated_at` NULL (*Earlier*), the event
    `finished` (the import's), never New arrivals and never a placing rule's move."""
    store, data_dir = _empty(language)
    src = _source_root()
    show = names(language)[70]
    with store:
        store.register_reader("connect")                 # (the log is written while a reader reads it)
        root = store.add_source(src, placement=ls.FINISHED_PLACEMENT)
        waiting = [_video(src, show, f"ep{n}.mkv", f"fv-{n}") for n in (2, 3)]
        sub = _found(language, data_dir, src, show, "ep1.ja.srt", 1)
        change = store.take_in(root, [sub] + waiting)
        assert sorted(change.placed.values()) == ["graduated"] * 3
        assert _tier(store, "arrivals") == [] and _tier(store, "now") == [] and _tier(store, "soon") == []
        assert sorted(_tier(store, "graduated")) == sorted([sub["rel"]] + [v["rel"] for v in waiting])
        assert {_graduated_at(store, i) for i in change.added} == {None}
        assert sorted(store.item(i)["availability"] for i in change.added) == ["available", "waiting", "waiting"]
        assert {(k, explicit) for i, k, _by, explicit in _events(store) if i in change.added} == {("finished", 1)}


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_plain_source_still_sends_its_items_to_new_arrivals(language):
    """The regression guard: a source added with no placement is unchanged (+ Add's *A folder…*)."""
    store, data_dir = _empty(language)
    src = _source_root()
    show = names(language)[71]
    with store:
        root = store.add_source(src)
        change = store.take_in(root, [_video(src, show, "ep1.mkv", "pv-1")])
        assert list(change.placed.values()) == ["arrivals"]
        assert _tier(store, "graduated") == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_finished_waiting_video_filled_by_its_subtitle_stays_in_finished_and_is_set_aside(language):
    """Its subtitle (beside the video, or hato's) fills the item in place: the same id, still Finished, still
    *Earlier*; Finished is reference (N15): the filled text is set aside, never counted."""
    store, data_dir = _empty(language)
    src = _source_root()
    show = names(language)[72]
    with store:
        root = store.add_source(src, placement=ls.FINISHED_PLACEMENT)
        v1 = _video(src, show, "ep1.mkv", "fw-1")
        item = store.take_in(root, [v1]).added[0]
        change = store.take_in(root, [_subtitle(language, data_dir, src, v1, "ep1.ja.srt", 1)])
        assert change.added == [] and change.attached == [item]
        assert store.item(item)["tier"] == "graduated" and store.item(item)["availability"] == "available"
        assert _graduated_at(store, item) is None
        counted, _kept, aside = store.text_lists()
        rel = store.item(item)["rel_path"]
        assert rel not in counted and rel in aside
