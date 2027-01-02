"""An opened title's wide art on the page (FIN-ART, `app/qt/title_art.py` and the wall's own part of it): which picture,
when it is made, how long it is kept. The pictures are drawn here; nobody is asked for one: a stand-in answers."""
import os
import threading

import pytest
from PyQt6.QtGui import QColor, QImage

from app import path_utils
from app.qt import covers, freeze, motion, rows, title_art
from app.services import covers_online
from app.services.view_rows import CoverRef
from tests.qt.conftest import wait_until
from tests.qt.test_covers_view import _covers_state, settle     # noqa: F401 (the covers put back: autouse)
from tests.qt.test_rows_prestudied import seeded, window        # noqa: F401


def _image(path, colour, w, h):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    image = QImage(w, h, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    for x in range(w // 2, w // 2 + w // 8):
        for y in range(h // 3, h):
            image.setPixelColor(x, y, QColor("#402018"))
    assert image.save(path)
    return path


class Online:
    """`covers_online.Fetcher`, as the art asks it; its `banner` comes when `go` is set."""

    def __init__(self):
        self.asked, self.banner, self.go = [], None, threading.Event()
        self.go.set()

    def on(self):
        return False                                    # (no cover is asked for)

    def wide(self, want):
        self.asked.append(want.id)
        self.go.wait(5)
        return self.banner and _image(self.banner, "#30c0ff", 380, 80)


@pytest.fixture
def page(window, monkeypatch):       # noqa: F811
    """Finished, its first two titles with covers of their own; the wall, those rows, who is asked for banners."""
    was = dict(covers._online)
    monkeypatch.setattr(title_art, "SETTLE_MS", 10)
    title_art.forget_kept()
    covers_online.drop_window_pictures()

    def make(language="ja"):
        _seed, win = window(language)
        win.show_tab("finished")
        lst = win.page_widgets["finished"].list
        assert wait_until(lambda: lst.order)
        cache, online = path_utils.get_covers_cache_path(), Online()
        for n, i in enumerate(lst.order[:2]):
            row = lst.model().entries[i][1]
            _image(os.path.join(cache, f"test-art-{n}.png"), ("#f0d070", "#70d0a0")[n], 90, 128)
            ref = CoverRef(row.work_id, "anilist", str(800 + n), f"cache:test-art-{n}.png", False)
            lst.model().entries[i] = (rows.FINISHED, row._replace(cover=ref), ())
        covers.use_fetcher(online, lambda ids: [covers_online.Want(
            i, "", 800 + [_row(lst, n).work_id for n in (0, 1)].index(i), None, None, None, None, None, None, False)
            for i in ids])
        settle()
        return lst, online
    yield make
    covers._online.update(was)
    title_art.forget_kept()
    covers_online.drop_window_pictures()


def _row(lst, n=0):
    return lst.model().entries[lst.order[n]][1]


def _open(lst, n=0):
    """Opened, and its art in."""
    row = _row(lst, n)
    lst.open_title(row.key)
    assert wait_until(lambda: lst.art.of(row) is not None, 8)
    _rest(lst)
    return row


def _rest(lst):
    assert wait_until(lambda: not lst._moving() and not lst.art._running and lst.art._next is None
                      and not lst.art._asking and not lst.art.keeping and not lst.art._settle.isActive(), 8)


def _at(lst, row):
    """The art's colour at its bright right end."""
    image = lst.art.of(row)[0].toImage()
    return image.pixelColor(image.width() - 30, image.height() // 3)


def _shut(lst):
    lst.open_title(None)
    _rest(lst)


@pytest.mark.parametrize("language", ("ja", "zh"))
def test_a_title_opens_without_waiting_and_its_art_is_made_once_then_read(page, language):
    """Made again at each opening it would be a tenth of a second of work, and a dark panel, every time."""
    lst, _online = page(language)
    row = _row(lst)
    lst.open_title(row.key)
    assert lst.panels and lst.art.of(row) is None, "the panel doesn't wait"
    assert wait_until(lambda: lst.art.of(row) is not None, 8)
    _rest(lst)
    pix, as_large, _light = lst.art.of(row)
    panel, d = lst.panel_rect(row.key), lst.dpr
    assert as_large and lst.art.made == 1
    assert (pix.width() + lst.large.size[0], pix.height()) == (round(panel.width() * d), lst.large.size[1])
    _shut(lst)
    lst.art.held.clear()                                # (another session)
    lst.art.near(row)
    assert wait_until(lambda: lst.art.of(row) is not None, 8)
    lst.open_title(row.key)
    assert lst.art.of(row)[1:] == (True, 1.0), "there in its first frame, as light as it gets"
    _rest(lst)
    assert lst.art.made == 1


@pytest.fixture
def held_clock():
    """Time stands still until the test moves it."""
    c, frozen = motion.clock(), freeze.frozen()
    was = c.mode.setting
    freeze.set_frozen(False)
    c.mode.set_setting("full")
    yield c
    for a in c.active:
        a.stop()
    c.use_real_time()
    c.mode.set_setting(was)
    freeze.set_frozen(None if frozen else False)


def test_the_art_is_begun_at_the_press_not_once_the_panel_stands(page, held_clock):
    lst, _online = page()
    held_clock.use_test_time(0.0)
    lst.open_title(_row(lst).key)
    assert wait_until(lambda: lst.art.made == 1, 8) and lst._moving()
    held_clock.advance(900, 16)
    _rest(lst)


def test_every_picture_has_its_decoder_before_a_worker_reads_it(page):
    """Chosen inside `read()`, two workers can wait for each other for ever: the page stands still."""
    lst, _online = page()
    _reader, buf, _path, _stat = covers._read_image(_row(lst).cover, "ja", None)
    assert buf.pos() > 0, "the file's head is read"


def test_art_that_comes_for_a_title_that_closes_waits_for_its_next_opening(page, monkeypatch, held_clock):
    """In the closing panel it would flash up for a few frames."""
    lst, _online = page()
    go, real, c = threading.Event(), title_art._make, held_clock
    monkeypatch.setattr(title_art, "_make", lambda *a: (go.wait(5), real(*a))[1])
    row = _row(lst)
    lst.open_title(row.key)
    assert wait_until(lambda: not lst._moving(), 8)
    c.use_test_time(0.0)
    lst.open_title(None)
    c.advance(50)
    go.set()
    assert wait_until(lambda: (row.key, row.cover) in lst.art.held, 8)
    assert lst._moving() and lst.art.of(row) is None
    c.advance(900)
    c.use_real_time()
    lst.open_title(row.key)
    assert lst.art.of(row)[1:] == (True, 1.0)
    _rest(lst)


def test_the_hand_alone_makes_nothing_and_asks_nobody(page):
    lst, online = page()
    lst.art.near(_row(lst))
    assert wait_until(lambda: not lst.art._near.isActive() and not lst.art._running, 8)
    assert lst.art.of(_row(lst)) is None and lst.art.made == 0 and online.asked == []


def test_a_banner_that_comes_while_its_title_is_open_waits_for_the_next_opening(page):
    """The picture under the eye never changes for another."""
    lst, online = page()
    row = _row(lst)
    online.banner = os.path.join(path_utils.get_covers_cache_path(),
                                 covers_online._cache_name("ja", "banner", "anilist:800", ".png"))
    _open(lst)
    own = _at(lst, row)
    assert online.asked == [row.work_id] and own.red() > own.blue(), "its own yellow cover"
    _shut(lst)
    _open(lst)
    now = _at(lst, row)
    assert now.blue() > 2 * now.red(), "the blue banner"
    assert online.asked == [row.work_id], "asked once: it is here"


def test_what_comes_for_a_library_that_was_left_lands_in_nothing(page, monkeypatch):
    lst, _online = page()
    go, real = threading.Event(), title_art._make
    monkeypatch.setattr(title_art, "_make", lambda *a: (go.wait(5), real(*a))[1])
    row = _row(lst)
    lst.open_title(row.key)
    assert wait_until(lambda: lst.art._running and not lst._moving(), 8)
    lst.forget_open()
    go.set()
    _rest(lst)
    assert not lst.art.held and lst.art.key is None


def test_another_cover_for_an_open_title_is_another_picture(page):
    lst, _online = page()
    row = _open(lst)
    other = row._replace(cover=row.cover._replace(path="cache:test-art-1.png"))
    entries = list(lst.model().entries)
    entries[lst.order[0]] = (rows.FINISHED, other, ())
    lst.model().set_entries(entries)
    lst._lay()
    assert wait_until(lambda: lst.art.of(other) is not None, 8)
    assert _at(lst, other).green() > _at(lst, other).red(), "the green one"


def test_a_cover_that_cant_be_read_gives_its_two_colours(page):
    lst, _online = page()
    with open(os.path.join(path_utils.get_covers_cache_path(), "test-art-0.png"), "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n broken")
    row = _open(lst)
    assert lst.art.of(row)[1] is True


def test_the_kept_ones_stay_within_their_room_and_go_with_the_downloaded_covers(page, monkeypatch):
    lst, _online = page()
    _open(lst, 0)
    kept = lambda: [n for n in os.listdir(title_art.folder()) if n.startswith("art-")]
    assert len(kept()) == 1
    monkeypatch.setattr(title_art, "KEPT_MB", 0)
    first = kept()
    _open(lst, 1)
    assert len(kept()) == 1 and kept() != first, "the longest unused went, never the one just made"
    _shut(lst)
    covers.ask_again()
    assert not lst.art.held and wait_until(lambda: not kept(), 8)


def test_a_window_made_larger_gets_its_art_made_for_it_and_shows_the_old_one_meanwhile(page):
    lst, _online = page()
    row = _open(lst)
    win = lst.window()
    win.resize(win.width() + 160, win.height())
    settle()
    assert lst.art.of(row) is not None
    assert wait_until(lambda: lst.art.of(row)[1], 8)


def test_with_less_motion_the_art_is_simply_there(page):
    lst, _online = page()
    c = motion.clock()
    was, frozen = c.mode.setting, freeze.frozen()
    freeze.set_frozen(False)
    c.mode.set_setting("reduced")
    try:
        row, lights, real = _row(lst), [], lst.art.changed
        lst.art.changed = lambda: (lights.append(lst.art.lit), real())
        _open(lst)
        assert set(lights) <= {0.0, 1.0} and lst.art.of(row)[2] == 1.0
        assert not lst.art._rise.alive
    finally:
        c.mode.set_setting(was)
        freeze.set_frozen(None if frozen else False)
