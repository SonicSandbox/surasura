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
    these videos to New arrivals); `sources()` says it; a plain source says None; the same folder added again through
    Finished is its row, and its placement is never changed by a second add (+ Add's is refused, F1)."""
    store, data_dir = _empty(language)
    fin, plain = _source_root("finished"), _source_root("plain")
    with store:
        root = store.add_source(fin, placement=ls.FINISHED_PLACEMENT)
        other = store.add_source(plain)
        by_id = {r["id"]: r for r in store.sources(counts=False)}
        assert by_id[root]["placement"] == ls.FINISHED_PLACEMENT and by_id[other]["placement"] is None
        assert store.add_source(fin, placement=ls.FINISHED_PLACEMENT) == root
        with pytest.raises(ls.NotASource):                # (F1: never a plain source over a finished one)
            store.add_source(fin)
        with pytest.raises(ls.NotASource):                # (E4: a plain source never becomes a finished one)
            store.add_source(plain, placement=ls.FINISHED_PLACEMENT)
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


# --- E4 / E5: a finished folder never overlaps a folder read already ------------------------------------------------ #

@pytest.mark.parametrize("language", LANGUAGES)
def test_a_finished_folder_that_is_inside_or_holds_a_read_folder_is_refused(language):
    """E4: the folder read already (or one inside it) is refused, and that source's placement never changes (its new
    episodes keep landing in New arrivals); E5: a folder holding one read already is refused — two roots must never
    decide between New arrivals and Finished for one new file. Nothing is written by a refusal; a finished folder
    stopped and added again is its own row, turned back on."""
    store, data_dir = _empty(language)
    plain = _source_root("shows")
    inside = os.path.join(plain, names(language)[73])
    os.makedirs(inside, exist_ok=True)
    with store:
        root = store.add_source(plain)
        before = store.conn.execute("SELECT id, kind, path, placement FROM roots ORDER BY id").fetchall()
        for path, why in ((plain, ls.SOURCE_READ_ALREADY), (inside, ls.SOURCE_READ_ALREADY),
                          (os.path.dirname(plain), ls.SOURCE_HOLDS_ONE)):
            with pytest.raises(ls.NotASource) as refused:
                store.add_source(path, placement=ls.FINISHED_PLACEMENT)
            assert refused.value.reason == why
        assert store.conn.execute("SELECT id, kind, path, placement FROM roots ORDER BY id").fetchall() == before
        fin = store.add_source(_source_root("done"), placement=ls.FINISHED_PLACEMENT)
        assert store.stop_source(fin) is not None
        assert store.add_source(_source_root("done"), placement=ls.FINISHED_PLACEMENT) == fin
        assert {r["id"]: r["placement"] for r in store.sources()} == {root: None, fin: ls.FINISHED_PLACEMENT}


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_plain_folder_that_is_the_same_as_inside_or_around_a_finished_folder_is_refused(language):
    """F1 (E4 / E5 the other way round): + Add's *A folder…* of the finished folder itself, of one inside it, or of one
    holding it is refused too, stopped or not — no two roots ever read one file, and the finished folder's Undo (what
    was added under it since its read) can never take a plain source's episodes. Nothing is written by a refusal; two
    plain folders, one inside the other, still nest as before (item 8b)."""
    store, data_dir = _empty(language)
    fin = _source_root("done")
    inside = os.path.join(fin, names(language)[75])
    os.makedirs(inside, exist_ok=True)
    with store:
        root = store.add_source(fin, placement=ls.FINISHED_PLACEMENT)
        before = store.conn.execute("SELECT id, kind, path, placement FROM roots ORDER BY id").fetchall()
        for path, why in ((fin, ls.SOURCE_IN_FINISHED), (inside, ls.SOURCE_IN_FINISHED),
                          (os.path.dirname(fin), ls.SOURCE_HOLDS_FINISHED)):
            with pytest.raises(ls.NotASource) as refused:
                store.add_source(path)
            assert refused.value.reason == why
        assert store.conn.execute("SELECT id, kind, path, placement FROM roots ORDER BY id").fetchall() == before
        assert store.stop_source(root) is not None       # (stopped, the folder is still the finished one's)
        for path in (fin, inside):
            with pytest.raises(ls.NotASource):
                store.add_source(path)
        shows = _source_root("shows")
        season = os.path.join(shows, names(language)[76])
        os.makedirs(season, exist_ok=True)
        outer = store.add_source(shows)
        assert store.add_source(season) not in (outer, root)


# --- the window's side: the picks apart, the bar's line, the folder's mark, the one card ---------------------------- #

def test_the_picks_are_sorted_into_video_folders_videos_alone_and_the_rest(tmp_path):
    """A folder with a video at any depth (nested seasons) is read where it is; a video picked alone is Q3's line; a
    folder of text only, a subtitle and an EPUB go by today's copy."""
    from app.qt.finished import _videos_apart
    seasons = tmp_path / "Overlord"
    (seasons / "S02").mkdir(parents=True)
    (seasons / "S02" / "Overlord S2 - 01.mkv").write_bytes(b"\x1aE\xdf\xa3")
    texts = tmp_path / "読み物"
    texts.mkdir()
    (texts / "第1話.srt").write_text("1\n00:00:01,000 --> 00:00:02,000\nこんにちは\n", encoding="utf-8")
    video = tmp_path / "映画.MP4"
    video.write_bytes(b"\x00\x00\x00\x18ftyp")
    sub = tmp_path / "映画.ja.srt"
    sub.write_text("1\n00:00:01,000 --> 00:00:02,000\nさようなら\n", encoding="utf-8")
    folders, alone, rest = _videos_apart([str(seasons), str(texts), str(video), str(sub)])
    assert (folders, alone, rest) == ([str(seasons)], [str(video)], [str(texts), str(sub)])
    assert _videos_apart([]) == ([], [], [])


def test_the_sorts_look_for_a_video_stops_a_few_folders_down(tmp_path):
    """F8: the walk runs on the window thread, so it is bounded as + Add's look is: a video four folders below the pick
    (Show/Season/Disc/episode and one more) is found; one deeper isn't looked for — that folder goes by today's copy."""
    from app.qt.finished import VIDEO_DEPTH, _videos_apart
    near, deep = tmp_path / "近い", tmp_path / "深い"
    (near / "1" / "2" / "3" / "4").mkdir(parents=True)
    (near / "1" / "2" / "3" / "4" / "第01話.mkv").write_bytes(b"\x1aE\xdf\xa3")
    (deep / "1" / "2" / "3" / "4" / "5").mkdir(parents=True)
    (deep / "1" / "2" / "3" / "4" / "5" / "第01話.mkv").write_bytes(b"\x1aE\xdf\xa3")
    assert VIDEO_DEPTH == 4
    assert _videos_apart([str(near), str(deep)]) == ([str(near)], [], [str(deep)])


@pytest.mark.parametrize("answer,line", [
    ({"result": {"reachable": True, "found": 5, "added": 5}, "waiting": 3}, "Added 5 to Finished · 3 wait for subtitles"),
    ({"result": {"reachable": True, "found": 2, "added": 2}, "waiting": 0}, "Added 2 to Finished"),
    ({"result": {"reachable": True, "found": 4, "added": 0}}, "Nothing new to add: it's in Finished already"),
    ({"result": {"reachable": True, "found": 0, "added": 0}}, "Nothing to add in 葬送: no videos, subtitles or texts"),
    ({"refused": ls.SOURCE_HOLDS_ONE}, f"Couldn't add it to Finished: {ls.SOURCE_HOLDS_ONE}"),
    ({"result": {"reachable": False}}, None),
])
def test_the_bars_line_says_what_the_finished_folder_brought(answer, line):
    """FIN_IMPORT_NOTHING only when everything found was in already — never for a folder that held nothing it could
    take (the misleading toast the spec fixes); the waiting count beside what was added."""
    from app.qt import strings
    from app.qt.finished import finished_read_line
    got = finished_read_line("葬送", answer)
    assert got == (line if line is not None else strings.SOURCES_UNREACHABLE.format(name="葬送"))


def test_a_finished_folders_line_in_your_folders_carries_its_mark():
    """Q2 (PROVISIONAL): *✓ Finished · N episodes*; a plain folder's line unchanged."""
    from app.qt.settings_sources import count_words
    assert count_words({"items": 12, "placement": ls.FINISHED_PLACEMENT}) == "✓ Finished · 12 episodes"
    assert count_words({"items": 12, "placement": None}) == "12 episodes"


def test_the_one_no_subtitles_card_also_lists_finisheds_waiting_videos():
    """Q4 (PROVISIONAL): *Needs you*'s card reads Finished's months too — the one place to say yes to hato or make
    them from the audio — each video once, a file gone left out."""
    from types import SimpleNamespace as NS
    from app.services import needs, view_rows
    ep = lambda i, waiting=True, missing=False: NS(id=i, waiting=waiting, missing=missing, subs=None,   # noqa: E731
                                                   source_type="subtitle", rel_path=f"Library/葬送/{i}.mkv")
    current = NS(title="今", episodes=(ep(1),))
    fin = NS(title="葬送のフリーレン", episodes=(ep(2), ep(3, missing=True), ep(4, waiting=False)))
    view = NS(mode="store", rows=(current,), arrivals=(), finished=(view_rows.Month("Earlier", (fin,)),))
    assert [e.id for _r, e in needs._no_subs_all(view)] == [1, 2]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_looks_read_a_finished_folder_into_finished_and_hand_its_waiting_videos_on(language, monkeypatch):
    """`SourceLooks.add(placement=FINISHED_PLACEMENT)` on the looks' worker: the root and its placement in one write,
    its first look lands every episode in Finished, then the one waiting path — the tracks' fill, then hato's run —
    is asked for them, as for any source (no second asker): hato's own `due` lists Finished's waiting videos by
    their folder."""
    import threading
    from app import no_subs
    from app.services import source_looks
    from tests.test_sources_scan import _drive, _video as _settled_video, _write, _text
    store, data_dir = _empty(language)
    src = _drive("finished")
    show = names(language)[74]
    for n in (1, 2, 3):
        _settled_video(os.path.join(src, show, f"{show} - {n:02d}.mkv"), body=b"\x1a\x45\xdf\xa3 fake matroska %d " % n)
    _write(os.path.join(src, show, f"{show} - 01.{language}.srt"), _text(language, 1))
    asked, answers, done = [], [], threading.Event()
    monkeypatch.setattr(source_looks.tracks, "fill", lambda *a, **k: asked.append("fill") or {})
    monkeypatch.setattr(source_looks.no_subs, "find",
                        lambda store, language, *a, **k: asked.append(("hato", sorted(v.rel for v in
                                                                                      no_subs.due(store, language)))) or {})
    looks = source_looks.SourceLooks(ls.StoreOpener(language, data_dir, store.user_files_dir), language,
                                     kind=lambda _p: "network")
    try:
        assert looks.add(src, lambda a: answers.append(a) or done.set(), placement=ls.FINISHED_PLACEMENT)
        assert done.wait(30) and looks.idle(30)
    finally:
        looks.close()
    (answer,) = answers
    assert answer["refused"] is None and answer["result"]["added"] == 3 and answer["waiting"] == 2
    with store:
        assert [t for t in ls.TIERS if store.ordered(t)] == ["graduated"]
        assert {r["id"]: r["placement"] for r in store.sources()} == {answer["root"]: ls.FINISHED_PLACEMENT}
    assert asked == ["fill", ("hato", [f"Library/{show}/{show} - 02.mkv", f"Library/{show}/{show} - 03.mkv"])]
