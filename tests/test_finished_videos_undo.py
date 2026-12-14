"""FINISHED-VIDEOS E8 (the spec, tracks/library/work/finished-videos/SPEC.md § 5): a finished folder read into Finished
is taken back whole by its toast's Undo (and by *Stop adding* while its look runs) — one store command, the
`read_finished` change its read hands the window: every item that read took in (filled since by a track or hato
too) removed as an Add's undo, WITHOUT a keep-out, so adding the folder again takes them in again; their Library/
copies to the trash; the folder no longer read (dropped, or stopped again when it was stopped before the add).

Why these matter: an Undo that left a keep-out would make the same folder add nothing the next time; one that left
the folder read would bring every episode back at its next look; one that took out what was in the library before the
add would lose the learner's own rows. Japanese and Chinese alike, real subtitles from tests/Test Resources/, tiny
fake .mkv bytes and made-up show names in a temp "source" folder, under the per-test SURASURA_TEST_ROOT.
"""
import os
import time

import pytest

from app import library_store as ls
from tests.test_library_store_sources import _empty, _found, _source_root, _tier
from tests.test_library_store_support import LANGUAGES, names
from tests.test_library_store_waiting import _subtitle, _video


def _read(store, src, found, was=None):
    """A finished folder's read as `SourceLooks._add` does it: the time first, the root, its take-in, its change."""
    since = ls._now()
    root = store.add_source(src, placement=ls.FINISHED_PLACEMENT)
    change = store.take_in(root, found)
    return root, change, store.finished_change(root, was, since)


@pytest.mark.parametrize("language", LANGUAGES)
def test_undo_of_a_finished_folder_takes_every_item_out_and_the_folder_with_them(language):
    """The subtitled episode, the waiting one and the one filled since by its subtitle: all out of Finished, the root
    gone from the folders read (all of them, stopped ones too) — and no keep-out: the same folder added again takes
    every one of them in again."""
    store, data_dir = _empty(language)
    src = _source_root()
    show = names(language)[80]
    with store:
        sub = _found(language, data_dir, src, show, "ep1.ja.srt", 1)
        v2, v3 = _video(src, show, "ep2.mkv", "fu-2"), _video(src, show, "ep3.mkv", "fu-3")
        root, took, undo = _read(store, src, [sub, v2, v3])
        assert len(took.added) == 3 and undo.kind == "read_finished"
        filled = store.take_in(root, [_subtitle(language, data_dir, src, v2, "ep2.ja.srt", 2)])
        assert filled.attached                           # (filled in place since: Undo takes it back too)
        assert sorted(store.finished_items(undo)) == sorted(took.added)
        out = store.undo(undo)
        assert out is not None
        assert [t for t in ls.TIERS if store.ordered(t)] == []
        assert store.sources(all=True, counts=False) == []
        assert store.conn.execute("SELECT COUNT(*) FROM exclusions").fetchone()[0] == 0
        again = store.add_source(src, placement=ls.FINISHED_PLACEMENT)
        back = store.take_in(again, [_found(language, data_dir, src, show, "ep1.ja.srt", 1), v3])
        assert len(back.added) == 2 and sorted(back.placed.values()) == ["graduated", "graduated"]


@pytest.mark.parametrize("language", LANGUAGES)
def test_undo_of_a_stopped_finished_folder_read_again_leaves_what_it_held_before(language):
    """A finished folder stopped, then added again (its row turned back on): its Undo stops it again and takes out
    only what this read took in — the episodes it held from before stay in Finished."""
    store, data_dir = _empty(language)
    src = _source_root()
    show = names(language)[81]
    with store:
        root = store.add_source(src, placement=ls.FINISHED_PLACEMENT)
        first = store.take_in(root, [_found(language, data_dir, src, show, "ep1.ja.srt", 1)]).added
        assert store.stop_source(root) is not None
        time.sleep(0.002)
        again, took, undo = _read(store, src, [_video(src, show, "ep2.mkv", "fs-2")], was="source-off")
        assert again == root and len(took.added) == 1
        assert sorted(store.finished_items(undo)) == took.added
        store.undo(undo)
        assert [i for i, _e, _a in store.ordered("graduated")] == first
        assert [(r["id"], r["on"]) for r in store.sources(all=True, counts=False)] == [(root, False)]


@pytest.mark.parametrize("language", LANGUAGES)
def test_undo_of_a_finished_folder_leaves_a_file_added_from_it_before(language):
    """A subtitle from that folder already copied in by + Add before the read (its origin under the folder): it
    stays where it is — the Undo takes what the read took in, never the learner's older rows."""
    store, data_dir = _empty(language)
    src = _source_root()
    show = names(language)[82]
    with store:
        plain = store.add_source(src)
        kept = store.take_in(plain, [_found(language, data_dir, src, show, "ep1.ja.srt", 1)]).added
        with store._writing():                           # (+ Add's origin, K21: no root reads that folder now)
            store.conn.execute("DELETE FROM roots WHERE id = ?", (plain,))
        time.sleep(0.002)
        _root, took, undo = _read(store, src, [_video(src, show, "ep2.mkv", "fk-2")])
        assert took.added and not set(took.added) & set(kept)
        store.undo(undo)
        assert [i for i, _e, _a in store.ordered("arrivals")] == kept


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_writers_undo_of_a_finished_folder_trashes_its_copies(language):
    """Through the window's writer (the toast's Undo): the subtitle's Library/ copy goes to the trash before its row
    (30 days, never deleted), the waiting video's row (no file) with it; the videos in the folder are never touched."""
    from app.qt.strings import MOVE_WORDS
    from app.services import moves
    from tests import services_helpers as h
    from tests.test_services_moves import Heard
    store, data_dir = _empty(language)
    src = _source_root()
    show = names(language)[83]
    with store:
        sub = _found(language, data_dir, src, show, "ep1.ja.srt", 1)
        video = _video(src, show, "ep2.mkv", "ft-2")
        _root, took, undo = _read(store, src, [sub, video])
        user_files_dir = store.user_files_dir
    copy = os.path.join(data_dir, *sub["rel"].split("/"))
    assert os.path.isfile(copy)
    heard = Heard()
    w = moves.Writer(ls.StoreOpener(language, data_dir, user_files_dir, role="window"), language,
                     journal_file=moves.journal_path(language), words=MOVE_WORDS, retry=0.05, **heard.kw()).start()
    try:
        w.undo(undo)
        assert h.until(lambda: heard.undone or heard.notes)
        assert heard.undone and not heard.notes
    finally:
        assert w.finish(time.monotonic() + 10)
    assert not os.path.exists(copy)
    trash = os.path.join(data_dir, ".trash")
    assert any(f.startswith("ep1") for _d, _s, files in os.walk(trash) for f in files)
    assert os.path.isfile(video["origin"]) and os.path.isfile(sub["origin"])
    again = ls.open_store(language, data_dir, user_files_dir)
    with again:
        assert [t for t in ls.TIERS if again.ordered(t)] == [] and again.sources(all=True, counts=False) == []


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_stop_adding_left_from_a_refused_read_never_stops_the_folders_next_read(language):
    """*Stop adding* pressed while a finished folder's read waited, then that read refused (E4): the halt goes with
    it — the folder's next read takes everything in, never stopped at its first file and taken back unasked."""
    import threading
    from app.services import source_looks
    store, data_dir = _empty(language)
    src = _source_root()
    show = names(language)[84]
    _video(src, show, "ep1.mkv", "fh-1")
    with store:
        plain = store.add_source(src)                    # (read already, plain: the finished read is refused)
        user_files = store.user_files_dir
    looks = source_looks.SourceLooks(ls.StoreOpener(language, data_dir, user_files), language,
                                     kind=lambda _p: "network")
    answers, done = [], threading.Event()
    try:
        looks.stop_adding(src)
        assert looks.add(src, lambda a: answers.append(a) or done.set(), placement=ls.FINISHED_PLACEMENT)
        assert done.wait(30) and looks.idle(30)
        assert answers[0]["refused"] and not answers[0]["stopped"]
        assert looks._halt_adds == set()
    finally:
        looks.close()
    assert plain


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_undo_removes_exactly_the_items_whose_copies_the_writer_trashed(language):
    """F3: the writer reads the read's items and trashes their copies, then the store's command runs. A look's take-in
    landing between the two (a new subtitle in the folder) is never removed with its copy left behind in Library/: the
    store removes exactly what the writer trashed; the late one stays in Finished with its copy, and the folder is
    stopped rather than dropped (something it took in is still there)."""
    from app.services import moves
    store, data_dir = _empty(language)
    src = _source_root()
    show = names(language)[85]
    with store:
        sub = _found(language, data_dir, src, show, "ep1.ja.srt", 1)
        root, took, undo = _read(store, src, [sub, _video(src, show, "ep2.mkv", "fr-2")])
        late = _found(language, data_dir, src, show, "ep3.ja.srt", 3)
        landed = []
        real = store.undo

        def undo_after_a_take_in(change, **kw):
            landed.extend(store.take_in(root, [late]).added)
            return real(change, **kw)

        store.undo = undo_after_a_take_in
        moves.take_back_read(store, undo)
        assert len(landed) == 1
        assert [i for i, _e, _a in store.ordered("graduated")] == landed
        assert os.path.isfile(os.path.join(data_dir, *late["rel"].split("/")))
        assert not os.path.exists(os.path.join(data_dir, *sub["rel"].split("/")))
        assert [(r["id"], r["on"]) for r in store.sources(all=True, counts=False)] == [(root, False)]
        assert set(took.added).isdisjoint(i for i, _e, _a in store.ordered("graduated"))


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("how", ["stopped", "failed"])
def test_a_stopped_or_failed_finished_read_is_taken_back_by_its_own_look(language, how, monkeypatch):
    """F9 / F11: *Stop adding* honoured, or the look failing after the folder was added: the look takes the read back
    itself, in its own library (the root gone, nothing in Finished, the copies in the trash) before it answers — so
    neither a refusal line nor a language switch meanwhile (the window paints another library's answer nowhere)
    leaves the folder read, its episodes in Finished with no Undo."""
    import threading
    from app.services import source_looks
    from tests.test_sources_scan import _drive, _video as _settled_video, _write, _text
    store, data_dir = _empty(language)
    src = _drive("finished")
    show = names(language)[86]
    with store:
        user_files = store.user_files_dir
    _write(os.path.join(src, show, f"{show} - 01.{language}.srt"), _text(language, 1))
    _settled_video(os.path.join(src, show, f"{show} - 02.mkv"), body=b"\x1a\x45\xdf\xa3 fake matroska 2")
    looks = source_looks.SourceLooks(ls.StoreOpener(language, data_dir, user_files), language,
                                     kind=lambda _p: "network")
    real = looks._scan

    def scan(store, row, **kw):
        out = real(store, row, **kw)
        if how == "stopped":
            looks.stop_adding(src)                       # (pressed as its last file went in)
            return out
        raise OSError("the share went away")

    monkeypatch.setattr(looks, "_scan", scan)
    answers, done = [], threading.Event()
    try:
        assert looks.add(src, lambda a: answers.append(a) or done.set(), placement=ls.FINISHED_PLACEMENT)
        assert done.wait(30) and looks.idle(30)
    finally:
        looks.close()
    (answer,) = answers
    assert answer["taken_back"] and answer["stopped"] == (how == "stopped") and bool(answer["refused"]) == (how == "failed")
    again = ls.open_store(language, data_dir, user_files)
    with again:
        assert [t for t in ls.TIERS if again.ordered(t)] == [] and again.sources(all=True, counts=False) == []
    library = os.path.join(data_dir, "Library")
    assert not [f for _d, _s, files in os.walk(library) for f in files]      # (its copy in the trash)
    assert any(files for _d, _s, files in os.walk(os.path.join(data_dir, ".trash")))


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_writers_undo_of_a_read_that_took_nothing_in_still_lets_the_folder_go(language):
    """A finished folder whose read took nothing in (every episode removed meanwhile, or nothing there yet): its Undo
    still stops reading it — an undo that only drops the root is done, never "nothing was undone", so the folder is
    not left read with the toast saying it failed."""
    from app.qt.strings import MOVE_WORDS
    from app.services import moves
    from tests import services_helpers as h
    from tests.test_services_moves import Heard
    store, data_dir = _empty(language)
    src = _source_root()
    with store:
        _root, took, undo = _read(store, src, [])
        assert took is None or took.added == []           # (a take-in of nothing writes nothing)
        user_files_dir = store.user_files_dir
    heard = Heard()
    w = moves.Writer(ls.StoreOpener(language, data_dir, user_files_dir, role="window"), language,
                     journal_file=moves.journal_path(language), words=MOVE_WORDS, retry=0.05, **heard.kw()).start()
    try:
        w.undo(undo)
        assert h.until(lambda: heard.undone or heard.notes)
        assert heard.undone and not heard.notes
    finally:
        assert w.finish(time.monotonic() + 10)
    again = ls.open_store(language, data_dir, user_files_dir)
    with again:
        assert again.sources(all=True, counts=False) == []
