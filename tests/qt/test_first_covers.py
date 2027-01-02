"""The first screen's pictures kept for the next start (START-COVERS): `app/qt/first_covers.py`, `covers.decoded` taking
them, the shell keeping them once they settle and at the close.

What a wrong answer would cost a learner:
  * the main screen coming up without its pictures at every start, each popping in after its row;
  * an old poster shown for good after he changed it, or one title's picture on another title, or the other language's;
  * a start that fails, or never gets its pictures, because the kept file was cut short or can't be written.

Real shows' names (tests/Test Resources) and real PNG bytes; the library is window_seed's.
"""
import os
import threading
import time

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QThread
from PyQt6.QtWidgets import QApplication

from app import path_utils
from app.qt import covers as qcovers
from app.qt import first_covers, rows
from tests.fixtures import window_seed
from tests.qt.conftest import wait_until
from tests.qt.pixels import rgb_array
from tests.qt.test_covers_view import (ROSE, _covers_state, _give_poster, landed, near, open_seed,  # noqa: F401
                                       poster, ref_of, settle)
from tests.qt.test_current import _settings
from tests.test_services_covers import png

BLUE = (30, 140, 200)


@pytest.fixture(autouse=True)
def _nothing_kept(_covers_state):
    first_covers._kept.clear()
    yield
    assert wait_until(lambda: not first_covers.reading(), 5)
    QApplication.processEvents()
    first_covers._kept.clear()


def written(language="ja", timeout=5):
    """Waits for the file this keep writes -> its path."""
    path = first_covers._path(language)
    assert wait_until(lambda: os.path.exists(path), timeout)
    with first_covers._writing:
        return path


def restart(language="ja"):
    """The program closed and opened again, as far as the covers know; the kept file read."""
    qcovers.clear()
    first_covers._kept.clear()
    first_covers.read(language)
    assert wait_until(lambda: not first_covers.reading(), 5)


def keep_one(work=7, rel="HighPriority/星降る丘の巨人/poster.png", w=120, h=60, dpr=1.0, shape="art", language="ja"):
    """One title's poster decoded and kept -> its ref."""
    poster(language, rel)
    ref = ref_of(work, rel)
    assert landed(ref, w, h, dpr, shape) is not None
    first_covers.keep(language, [work], dpr)
    written(language)
    return ref


# --- a start ------------------------------------------------------------------------------------------------------- #
def hero_colour(win):
    lst = win.page_widgets["current"].list
    rect = lst.visualRect(lst.model().index(0, 0))
    arr = rgb_array(lst.viewport().grab(lst.delegate._hero_geometry(lst.model().entries[0][1], rect)["cover"]))
    return tuple(int(v) for v in arr[arr.shape[0] // 2, arr.shape[1] // 2])


@pytest.fixture
def session(qapp):
    """One library opened and closed as often as a test asks."""
    made = []

    def start(seed):
        win, services = open_seed(qapp, seed)
        made.append((win, services))
        return win

    def stop():
        win, services = made.pop()
        win.close()
        services.shutdown(0.5)
        qcovers.clear()
        first_covers._kept.clear()
    yield start, stop
    while made:
        stop()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_next_start_draws_its_first_rows_with_their_pictures_and_reads_no_picture_file(session, monkeypatch,
                                                                                           language):
    start, stop = session
    _settings(target_language=language)
    seed = window_seed.build(language=language)
    record = _give_poster(seed, seed.hero_work)
    seed.library.commit(works=[record])
    win = start(seed)
    assert wait_until(lambda: (settle(), near(hero_colour(win), ROSE))[1], 5)
    written(language, 8)                                        # (kept while it runs, once the pictures settled)
    stop()

    read = first_covers.read                                    # (a test's rows come within ms of its window)
    monkeypatch.setattr(first_covers, "read", lambda *a: (read(*a), wait_until(lambda: not first_covers.reading(), 5)))
    asked, drawn, real = [], [], rows.RowsView.paintEvent
    monkeypatch.setattr(qcovers, "decode", lambda *args: asked.append(args[0]))      # (no picture file can be read)

    def paint(self, event):
        real(self, event)
        if self.model().rowCount() and self.model().entries[0][0] == rows.HERO and not drawn:
            drawn.append({key[0] for key in qcovers._held})
    monkeypatch.setattr(rows.RowsView, "paintEvent", paint)
    seed = window_seed.build(language=language)                 # (the same library, opened again)
    seed.library.commit(works=[record])
    win = start(seed)
    assert drawn and seed.hero_work in drawn[0]                 # there in the rows' first drawing, not after it
    assert near(hero_colour(win), ROSE)
    assert seed.hero_work not in [ref[0] for ref in asked if ref]


def test_pictures_that_came_just_before_the_close_are_kept_too(session, monkeypatch):
    from app.qt import shell
    monkeypatch.setattr(shell, "COVERS_SETTLE_MS", 60_000)
    start, stop = session
    seed = window_seed.build()
    seed.library.commit(works=[_give_poster(seed, seed.hero_work)])
    win = start(seed)
    assert wait_until(lambda: (settle(), near(hero_colour(win), ROSE))[1], 5)
    assert not os.path.exists(first_covers._path("ja"))
    stop()
    written()


def test_the_file_is_read_and_written_off_the_windows_thread(qapp, monkeypatch):
    seen, read, write = [], first_covers._read_kept, first_covers._write
    here = threading.get_ident()
    monkeypatch.setattr(first_covers, "_read_kept", lambda *a: (seen.append(threading.get_ident()), read(*a))[1])
    monkeypatch.setattr(first_covers, "_write", lambda *a: (seen.append(threading.get_ident()), write(*a))[1])
    keep_one()
    restart()
    assert len(seen) == 2 and here not in seen


# --- the key: whose picture it is ------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("other", ["work", "record", "shape", "size", "ratio"])
def test_a_kept_picture_is_given_only_for_what_it_was_made_for(qapp, other):
    ref = keep_one()
    restart()
    asks = {"work": (ref._replace(work_id=8), "art", 120, 60, 1.0),
            "record": (ref._replace(ref="HighPriority/星降る丘の巨人/cover.png"), "art", 120, 60, 1.0),
            "shape": (ref, "tile", 120, 60, 1.0), "size": (ref, "art", 123, 60, 1.0), "ratio": (ref, "art", 120, 60, 2.5)}
    asked, shape, w, h, dpr = asks[other]
    assert first_covers.take(qcovers._key(asked, shape, w, h, dpr)) is None
    got = first_covers.take(qcovers._key(ref, "art", 120, 60, 1.0))
    assert got is not None and (got[0].width(), got[0].height()) == (120, 60)


def test_a_sharp_screens_picture_comes_back_at_its_ratio(qapp):
    ref = keep_one(dpr=2.5)
    restart()
    pix = qcovers.decoded(ref, 120, 60, 2.5, "art")
    assert pix is not None and pix.devicePixelRatio() == 2.5 and pix.width() == 300
    assert near(tuple(pix.toImage().pixelColor(20, 70).getRgb()[:3]), ROSE)
    assert pix.toImage().pixelColor(299, 70).alpha() < 10       # its fade came back too


def test_the_other_languages_start_finds_none_of_these(qapp):
    ref = keep_one()
    restart("zh")
    assert first_covers.take(qcovers._key(ref, "art", 120, 60, 1.0)) is None


# --- what changed while it was closed --------------------------------------------------------------------------------- #
@pytest.mark.parametrize("shown", [True, False])
def test_a_poster_replaced_while_closed_is_let_go_at_the_recheck_shown_already_or_not(qapp, shown):
    rel = "HighPriority/推しの子/poster.png"
    ref = keep_one(31, rel)
    poster("ja", rel, png(40, 60, BLUE))
    later = time.time() + 5
    os.utime(os.path.join(path_utils.get_data_path("ja"), *rel.split("/")), (later, later))
    restart()
    if shown:
        qcovers.decoded(ref, 120, 60, 1.0, "art")
    qcovers.recheck()
    key = qcovers._key(ref, "art", 120, 60, 1.0)
    assert wait_until(lambda: key not in qcovers._held and not first_covers.files(), 5)
    pix = landed(ref, 120, 60, 1.0, "art")
    assert near(tuple(pix.toImage().pixelColor(10, 30).getRgb()[:3]), BLUE)


def test_a_poster_deleted_while_closed_leaves_the_generated_cover(qapp):
    rel = "HighPriority/推しの子/poster.png"
    ref = keep_one(31, rel)
    os.remove(os.path.join(path_utils.get_data_path("ja"), *rel.split("/")))
    restart()
    assert qcovers.decoded(ref, 120, 60, 1.0, "art") is not None
    qcovers.recheck()
    assert wait_until(lambda: not qcovers._held, 5)
    assert landed(ref, 120, 60, 1.0, "art") is None


def test_with_no_picture_left_on_the_first_screen_the_file_goes(qapp):
    keep_one()
    path = first_covers._path("ja")
    first_covers.keep("ja", [99], 1.0)                          # (*Use a plain cover*, or the downloaded ones removed)
    assert wait_until(lambda: not os.path.exists(path), 5)


# --- a file not to trust ---------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("harm", ["cut", "byte", "empty", "other", "version"])
def test_a_damaged_or_older_file_is_as_none_and_the_next_keep_mends_it(qapp, monkeypatch, harm):
    ref = keep_one()
    path = first_covers._path("ja")
    with open(path, "rb") as f:
        data = f.read()
    if harm == "version":
        monkeypatch.setattr("app.__version__", "9.9.9")
    else:
        with open(path, "wb") as f:
            f.write({"cut": data[:-50], "byte": data[:-50] + bytes([data[-50] ^ 255]) + data[-49:], "empty": b"",
                     "other": "ただの文字".encode() * 99}[harm])
    restart()
    assert not first_covers.files()
    assert landed(ref, 120, 60, 1.0, "art") is not None         # read from its own file, as ever
    first_covers.keep("ja", [7], 1.0)
    assert wait_until(lambda: first_covers._read_kept("ja", first_covers._look()), 5)


def test_a_folder_that_cant_be_written_stops_nothing_and_is_tried_again(qapp):
    folder = os.path.dirname(first_covers._path("ja"))
    os.makedirs(os.path.dirname(folder), exist_ok=True)
    with open(folder, "w", encoding="utf-8") as f:              # (a file where the folder should be)
        f.write("x")
    rel = "HighPriority/ダンジョン飯/poster.png"
    poster("ja", rel)
    assert landed(ref_of(8, rel), 120, 60, 1.0, "art") is not None
    first_covers.keep("ja", [8], 1.0)
    assert wait_until(lambda: "ja" not in first_covers._kept, 5)
    os.remove(folder)
    first_covers.keep("ja", [8], 1.0)
    written()


# --- asked while it is read ------------------------------------------------------------------------------------------- #
def test_a_picture_asked_for_while_the_file_is_read_waits_for_it_and_lands_once(qapp, monkeypatch):
    ref = keep_one()
    other = ref_of(9, "HighPriority/ダンジョン飯/poster.png")
    poster("ja", other.ref)
    qcovers.clear()
    first_covers._kept.clear()
    qcovers.decodes[0] = 0
    go, real = threading.Event(), first_covers._read_kept
    monkeypatch.setattr(first_covers, "_read_kept", lambda *a: (go.wait(5), real(*a))[1])
    first_covers.read("ja")
    told = []
    try:
        assert qcovers.decoded(ref, 120, 60, 1.0, "art", lambda: told.append("kept")) is None
        assert qcovers.decoded(other, 120, 60, 1.0, "art", lambda: told.append("read")) is None
        settle()
        QThread.msleep(20)
        assert qcovers.decodes[0] == 0 and not told             # nothing read twice: the file may hold it
    finally:
        go.set()
    assert wait_until(lambda: len(told) == 2, 5)
    assert sorted(told) == ["kept", "read"] and qcovers.decodes[0] == 1     # the one the file hadn't


def test_before_the_first_frame_kept_pictures_come_and_no_other_is_read(qapp):
    ref = keep_one()
    other = ref_of(9, "HighPriority/ダンジョン飯/poster.png")
    poster("ja", other.ref)
    qcovers.clear()
    first_covers._kept.clear()
    qcovers.decodes[0] = 0
    token = object()
    qcovers.hold(token)
    try:
        first_covers.read("ja")
        for r in (ref, other):
            qcovers.decoded(r, 120, 60, 1.0, "art")
        assert wait_until(lambda: qcovers.decoded(ref, 120, 60, 1.0, "art") is not None, 5)
        settle()
        assert qcovers.decodes[0] == 0 and len(qcovers._DEFERRED) == 1
    finally:
        qcovers.release(token)
    assert wait_until(lambda: qcovers.decoded(other, 120, 60, 1.0, "art") is not None, 5)


def test_the_first_frame_coming_while_the_file_is_still_read_starts_no_reading_of_the_pictures(qapp, monkeypatch):
    ref = keep_one()
    qcovers.clear()
    first_covers._kept.clear()
    qcovers.decodes[0] = 0
    go, real, token = threading.Event(), first_covers._read_kept, object()
    monkeypatch.setattr(first_covers, "_read_kept", lambda *a: (go.wait(5), real(*a))[1])
    qcovers.hold(token)
    first_covers.read("ja")
    try:
        assert qcovers.decoded(ref, 120, 60, 1.0, "art") is None
        qcovers.release(token)
        settle()
        assert qcovers.decodes[0] == 0
    finally:
        qcovers.release(token)
        go.set()
    assert wait_until(lambda: qcovers.decoded(ref, 120, 60, 1.0, "art") is not None, 5)
    assert qcovers.decodes[0] == 0


# --- what is kept ------------------------------------------------------------------------------------------------------ #
def test_the_same_pictures_are_written_once_and_after_a_start_not_at_all(qapp, monkeypatch):
    writes, real = [], first_covers._write
    monkeypatch.setattr(first_covers, "_write", lambda *a: (writes.append(a), real(*a))[1])
    ref = keep_one()
    first_covers.keep("ja", [7], 1.0)
    restart()
    qcovers.decoded(ref, 120, 60, 1.0, "art")
    first_covers.keep("ja", [7], 1.0)
    settle()
    assert len(writes) == 1


def test_the_file_stays_small_the_first_rows_pictures_first(qapp, monkeypatch):
    for work, show in ((1, "推しの子"), (2, "ダンジョン飯"), (3, "葬送のフリーレン")):
        poster("ja", f"HighPriority/{show}/poster.png")
        assert landed(ref_of(work, f"HighPriority/{show}/poster.png"), 120, 60, 1.0, "art") is not None
    with monkeypatch.context() as m:
        m.setattr(first_covers, "KEPT_MB", 0.06)                # (two strips of 120 × 60, not three)
        first_covers.keep("ja", [3, 1, 2], 1.0)
    written()
    assert [key[0] for key in first_covers._read_kept("ja", first_covers._look())] == [3, 1]


def test_only_the_pictures_of_the_screen_it_closes_on_are_kept(qapp):
    rel = "HighPriority/ダンジョン飯/poster.png"
    poster("ja", rel)
    for dpr in (1.0, 2.5):                                      # (the window went from one screen to a sharper one)
        assert landed(ref_of(8, rel), 120, 60, dpr, "art") is not None
    first_covers.keep("ja", [8], 2.5)
    written()
    assert [key[7] for key in first_covers._read_kept("ja", first_covers._look())] == [2.5]


def test_only_the_rows_a_start_shows_are_kept_in_their_order(session):
    start, _stop = session
    win = start(window_seed.build())
    lst = win.page_widgets["current"].list
    every = [p.work_id for kind, p, _l in lst.model().entries if kind in (rows.HERO, rows.ROW)]
    works = lst.first_works()
    assert works == every[:len(works)]
    bottom = lst.visualRect(lst.model().index(len(works) - 1, 0)).bottom()
    assert len(works) == len(every) or bottom >= lst.viewport().height()
    assert len(works) <= lst.viewport().height() // lst.delegate._line_h() + 1
