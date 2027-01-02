"""The wall (FIN-WALL): Finished's titles as covers, a title opening in place — where everything is, what closes it, what
its heading and its panel say, and how its covers come in (`covers.Tiles`, `motion.Usher`)."""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtGui import QImage, QPainter, QRegion
from PyQt6.QtTest import QTest

from app.qt import covers as qcovers
from app.qt import freeze, motion, rows, strings
from app.qt import wall as wall_module
from app.qt.wall import WallDelegate
from app.qt.screens import FinishedPage
from app.services import stats, view_rows
from tests.qt.conftest import wait_until
from tests.qt.test_covers_view import _covers_state, poster, ref_of, settle     # noqa: F401 (the covers put back: autouse)
from tests.qt.test_drag import _stones_sheet                                    # noqa: F401 (autouse)
from tests.qt.test_finished import fin                                          # noqa: F401
from tests.qt.test_rows_prestudied import seeded, window                        # noqa: F401
from tests.qt.test_shell_library import _ask, _settings, _switched_to, opened    # noqa: F401
from tests.test_library_store_support import migrated

LANGUAGES = ("ja", "zh")
GROUND = 0xff05070a


@pytest.fixture
def wall(window):       # noqa: F811
    def make(language="ja", **kw):
        seed, win = window(language, **kw)
        win.show_tab("finished")
        lst = win.page_widgets["finished"].list
        assert wait_until(lambda: lst.order)
        settle()
        return seed, win, lst
    return make


def _index(lst, n=0):
    return lst.model().index(lst.order[n], 0)


def _row(lst, n=0):
    return lst.model().entries[lst.order[n]][1]


# --- where everything is -------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", LANGUAGES)
def test_every_finished_title_has_one_place_in_the_lists_order_and_none_lies_over_another(wall, language):
    _seed, _win, lst = wall(language)
    titles = [i for i, e in enumerate(lst.model().entries) if e[0] == rows.FINISHED]
    places = [lst.visualRect(lst.model().index(i, 0)) for i in titles]
    assert lst.order == titles and len(titles) > 3
    assert [(r.top(), r.left()) for r in places] == sorted((r.top(), r.left()) for r in places)
    assert not any(a.intersects(b) for k, a in enumerate(places) for b in places[k + 1:])
    for i, r in zip(titles, places):
        if lst.viewport().rect().contains(r.center()):
            assert lst.indexAt(r.center()).row() == i
    add = lst.place_rect(len(titles))                       # the first empty place: *Add what you finished before…*
    assert lst.part_at(add.center())[1][0] == "add" or add.top() > lst.viewport().height()


def test_rows_that_went_before_qts_layout_came_are_never_asked_for(wall):
    """A title put back leaves the list at once; Qt lays out a moment later. A repaint or a hand between the two reads
    the places of the list as it is now (else: a row past the end)."""
    _seed, _win, lst = wall()
    before = len(lst.order)
    entries = [e for i, e in enumerate(lst.model().entries) if i != lst.order[-1]]
    lst.model().set_entries(entries)
    lst.viewport().repaint()
    lst.indexAt(QPoint(5, 20))
    assert len(lst.order) == before - 1


# --- a title open --------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", LANGUAGES)
def test_an_open_title_says_what_it_is_in_a_panel_no_higher_than_it_needs(wall, language):
    _seed, _win, lst = wall(language)
    row = _row(lst)
    lst.set_figures({"hours": {e.id: 0.5 for e in row.episodes}, "grew": {e.id: (71, 100, 94, 100) for e in row.episodes}})
    lst.open_title(row.key)
    panel = lst.panel_rect(row.key)
    assert panel.height() <= round(lst.ch * 1.4) + lst.q
    parts = [p for p in lst.delegate.parts(lst.model().entries[lst.order[0]], lst.visualRect(_index(lst)))]
    inside = [p for p in parts if p[0] in ("fin-ep", "pct", "status", "studying")]
    assert [p[3].id for p in inside if p[0] == "fin-ep"] == [e.id for e in row.episodes]
    assert all(panel.contains(p[1]) for p in inside) and all(p[2] for p in inside)
    hours = strings.STATS_HOURS_VALUE_ROW.format(h=0.5 * len(row.episodes))
    assert hours in lst.title_line(row) and strings.FIN_GREW.format(then=71, now=94) in lst.title_line(row)


def test_an_open_title_shows_its_cards_in_anki_and_its_pre_studied_files(wall):
    _seed, _win, lst = wall()
    row = _row(lst)._replace(status=view_rows.Status("in_anki", "12", "12 cards in Anki", "ok"), prestudied=("Ep 1",))
    lst.model().entries[lst.order[0]] = (rows.FINISHED, row, ())
    lst.open_title(row.key)
    tips = {p[0]: p[2] for p in lst.delegate.parts(lst.model().entries[lst.order[0]], lst.visualRect(_index(lst)))}
    assert tips["status"] == rows.status_tip(row.status) and tips["pre"] == rows.pre_names(("Ep 1",))
    assert "12 cards in Anki" in lst.tile_tip(row)                     # and under the hand, while it is closed


def test_esc_lets_the_picks_go_then_closes_the_title_and_back_closes_it_too(fin):     # noqa: F811
    _seed, win, _writer, _est = fin()
    lst = win.page_widgets["finished"].list
    row = _row(lst)
    lst.open_title(row.key)
    lst.pick_row(row)
    lst.setFocus()
    QTest.keyClick(lst, Qt.Key.Key_Escape)
    assert not lst.picked_rows and lst.model().open_key == row.key
    QTest.keyClick(lst, Qt.Key.Key_Escape)
    assert lst.model().open_key is None and win.isVisible()
    lst.open_title(row.key)
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.BackButton, pos=QPoint(5, 20))
    assert lst.model().open_key is None and win.isVisible()


def test_esc_on_another_tab_leaves_finisheds_open_title_alone(fin):     # noqa: F811
    _seed, win, _writer, _est = fin()
    lst = win.page_widgets["finished"].list
    lst.open_title(_row(lst).key)
    win.show_tab("current")
    settle()
    QTest.keyClick(win, Qt.Key.Key_Escape)
    assert lst.model().open_key == _row(lst).key


def test_the_month_stands_beside_the_scroll_bar_never_over_a_cover(wall):
    _seed, win, lst = wall()
    win.resize(900, 360)
    lst.open_title(_row(lst).key)                           # (the seed's titles are one line: an open one makes it scroll)
    settle()
    bar = lst.verticalScrollBar()
    assert bar.maximum() > 0
    bar.setValue(bar.maximum())
    page = win.page_widgets["finished"]
    month = lst.month
    assert month.name == lst.months[lst._in_sight()[0]]
    covers_at = QRect(lst.viewport().mapTo(page, QPoint(0, 0)), lst.viewport().size())
    assert not month.geometry().intersects(covers_at) and page.rect().contains(month.geometry())


def _screen_after(before, after, did, d):
    """What is on the screen once `did` (the viewport's moves and repaints, in their order) was done to `before`."""
    dev = lambda r: QRect(round(r.x() * d), round(r.y() * d), round(r.width() * d), round(r.height() * d))
    out, painted = before.copy(), QRegion()
    for what in did:
        if what[0] == "paint":
            painted += what[1]
            continue
        rect, dy = what[1:]
        to = rect.translated(0, dy) & rect
        part, p = out.copy(dev(to.translated(0, -dy))), QPainter(out)
        p.drawImage(dev(to).topLeft(), part)
        p.end()
        painted += QRegion(rect) - QRegion(to)
    if not painted.isEmpty():
        p = QPainter(out)
        p.scale(d, d)
        p.setClipRegion(painted)
        p.resetTransform()
        p.drawImage(0, 0, after)
        p.end()
    return out


@pytest.mark.parametrize("language, covers_by, ms", (("ja", 1, 16), ("zh", 1, 16), ("ja", 3, 16), ("zh", 3, 90)))
def test_every_frame_of_an_opening_leaves_the_screen_as_a_whole_repaint_would(wall, clock, monkeypatch, language, covers_by, ms):
    """A frame moves the lines of covers on the screen and paints only what changed: a rectangle short, and a cover's
    trail or a strip of the old picture stays there until something else paints it. Large covers: several lines, that
    scroll; `ms`: a slow machine's long steps."""
    monkeypatch.setattr(wall_module, "CELL", wall_module.CELL * covers_by)
    monkeypatch.setattr(wall_module, "CELL_H", wall_module.CELL_H * covers_by)
    _seed, _win, lst = wall(language)
    vp, did = lst.viewport(), []
    clock.advance(2000, 16)                             # (the page's own light is over)
    settle()
    update, scroll = vp.update, vp.scroll
    monkeypatch.setattr(vp, "update", lambda *w: (did.append(("paint", QRegion(w[0]) if w else QRegion(vp.rect()))), update(*w)))
    monkeypatch.setattr(vp, "scroll", lambda dx, dy, *r: (did.append(("move", r[0] if r else vp.rect(), dy)), scroll(dx, dy, *r)))

    def shot():
        pic = vp.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
        pic.setDevicePixelRatio(1)
        return pic

    last, moved = len(lst.order) - 1, 0
    half = lambda: lst.open_title(_row(lst, 1).key)
    steps = [(lambda: lst.open_title(_row(lst).key), 99), (half, 4), (lambda: lst.open_title(_row(lst, last).key), 5),
             (lambda: lst.pick_ep(_row(lst, last).episodes[0]), 1), (lambda: lst.open_title(_row(lst).key), 99),
             (lambda: lst.open_title(None), 99)]
    for n, (act, frames) in enumerate(steps):
        act()
        did.clear()
        before = shot()                                 # (the press itself paints nothing: its first frame does)
        for frame in range(frames):
            clock.advance(ms, ms)
            mine = list(did)
            after = shot()
            did.clear()
            moved += any(w[0] == "move" for w in mine)
            on_screen = _screen_after(before, after, mine, lst.dpr)
            if on_screen != after:                      # (a rounded corner may be one of 255 off where it was cut)
                off = [(x, y) for y in range(after.height()) for x in range(after.width())
                       if max(abs(a - b) for a, b in zip(on_screen.pixelColor(x, y).getRgb(), after.pixelColor(x, y).getRgb())) > 1]
                assert not off, (n, frame, off[0], off[-1], len(off))
            before = after
            if not lst._moving() and not mine:
                break
    assert moved > 5, "the lines are moved, not painted again"


def test_an_open_titles_large_cover_coming_in_paints_its_own_place_only(wall, monkeypatch):
    """It lands in the middle of the opening: the whole wall painted for it was the opening's longest frame."""
    _seed, _win, lst = wall()
    lst.open_title(_row(lst).key)
    assert wait_until(lambda: not lst._moving())
    painted = []
    monkeypatch.setattr(lst.viewport(), "update", lambda *w: painted.extend(w or ["all"]))
    lst.large.on_ready([])
    assert painted and painted[0].contains(lst.panel_rect(_row(lst).key))
    assert not painted[0].contains(lst.place_rect(1).center())


# --- the heading's hours ------------------------------------------------------------------------------------------------ #
def test_the_heading_shows_the_banked_hours_at_once_then_what_was_read_and_reads_once(fin, monkeypatch):     # noqa: F811
    asked = []
    monkeypatch.setattr(stats, "banked", lambda language: {"hours_finished": 1200.4})
    monkeypatch.setattr(stats, "finished_page", lambda language, *_a: asked.append(language) or
                        {"total": 1283.4, "hours": {}, "grew": {}})
    shown, real = [], FinishedPage.set_figures
    monkeypatch.setattr(FinishedPage, "set_figures", lambda self, total, *a: shown.append(total) or real(self, total, *a))
    _seed, win, _writer, _est = fin()
    page = win.page_widgets["finished"]
    assert shown[0] == 1200.4
    assert wait_until(lambda: page.hours.text() == strings.FIN_HOURS.format(h=1283.4)) and page.hours.isVisible()
    win.show_tab("current")
    win.show_tab("finished")
    settle()
    assert asked == ["ja"], "the same Finished is never read again"
    page.set_figures(0)
    assert page.hours.isHidden()


# --- the covers -------------------------------------------------------------------------------------------------------- #
@pytest.fixture
def tiles(qapp):
    got = []
    t = qcovers.Tiles(got.append)
    t.got = got
    t.set_look((106, 150), 6, GROUND)
    yield t
    t.clear()


def _posters(language, n):
    return [ref_of(f"w{k}", rel=poster(language, f"Graduated/作品{k}/cover.jpg")) for k in range(n)]


@pytest.mark.parametrize("language", LANGUAGES)
def test_covers_asked_for_together_are_each_read_once_and_opaque_at_their_shown_size(tiles, language, monkeypatch):
    monkeypatch.setitem(qcovers._where, "language", language)
    refs = _posters(language, 9)
    tiles.ask(refs, now=False)
    tiles.ask(refs[4:], now=True)
    tiles.ask(refs, now=True)
    assert wait_until(lambda: len(tiles.held) == 9)
    assert tiles.read == 9 and not tiles.waiting
    pix = tiles.get(refs[0])
    assert (pix.width(), pix.height()) == (106, 150) and not pix.hasAlpha()
    assert tiles.bytes == 9 * 106 * 150 * 4


def test_what_is_looked_at_is_read_before_what_a_scroll_comes_to(tiles, monkeypatch):
    order = []
    monkeypatch.setattr(qcovers, "_decode_tile", lambda ref, *_a: order.append(ref))
    monkeypatch.setattr("app.qt.bridge.run_in_worker", lambda fn, *a, **k: jobs.append((fn, a)))
    jobs, refs = [], _posters("ja", 8)
    tiles.ask(refs[:5], now=False)
    tiles.ask(refs[3:], now=True)                           # (two of them were to be read ahead: they move up)
    fn, args = jobs[0]
    fn(*args)
    assert order == refs[3:] + refs[:3]


def test_a_cover_of_an_older_size_lands_into_nothing_and_a_broken_one_is_never_asked_again(tiles):
    refs = _posters("ja", 3)
    tiles.ask(refs, now=True)
    tiles.set_look((212, 300), 12, GROUND)
    assert not tiles.held and not tiles.waiting
    gone = ref_of("gone", rel="Graduated/なし/cover.jpg")
    tiles.ask(refs + [gone], now=True)
    assert wait_until(lambda: not tiles.waiting)
    assert {p.width() for p, *_ in tiles.held.values()} == {212} and not tiles.coming(gone)


def test_nothing_is_read_before_the_windows_first_frame_and_all_of_it_after(tiles):
    refs = _posters("ja", 2)
    qcovers.hold("frame")
    tiles.ask(refs, now=True)
    assert not tiles.waiting
    qcovers.release("frame")
    assert wait_until(lambda: len(tiles.held) == 2)


# --- the usher ---------------------------------------------------------------------------------------------------------- #
@pytest.fixture
def clock(qapp):
    c = motion.clock()
    was, frozen = c.mode.setting, freeze.frozen()
    freeze.set_frozen(False)
    c.mode.set_setting("full")
    c.use_test_time(0.0)
    yield c
    for a in c.active:
        a.stop()
    c.use_real_time()
    c.mode.set_setting(was)
    freeze.set_frozen(None if frozen else False)


def test_the_usher_runs_nothing_while_the_wait_cant_be_felt_and_repaints_only_what_it_lights(clock):
    frames = []
    u = motion.Usher(None, frames.append)
    u.begin((0, 0), 100)
    clock.advance(motion.duration("usher-wait") - 10)
    assert frames == [], "a short wait: no frame spent"
    u.land(["a"])
    assert 0.3 < u.light("a") < 1.0 and u.light("b") == 1.0
    u.over()
    clock.advance(motion.duration("usher-light") + 40)
    assert u.light("a") == 1.0 and set(frames) == {("a",)}
    assert clock.active == []


def test_a_longer_wait_lights_the_places_from_the_eye_outward(clock):
    u = motion.Usher(None, lambda _keys: None)
    u.begin((0, 0), 100)
    clock.advance(motion.duration("usher-wait") + motion.duration("usher-wave") * .3)
    assert u.place(0, 0) > u.place(60, 0) >= 0.33


def test_the_frames_edges_fall_on_the_ground_of_the_page_that_shows(wall):
    """A black band lay between the frame and the stone, above and below the covers."""
    _seed, win, lst = wall()
    below = [w for w in win.page_widgets["finished"].children() if w.objectName() == "edge-bottom"]
    assert win.edge_top.ground == win.page_widgets["finished"].ground == "case-stone"
    assert [w.ground for w in below] == ["case-stone"] and lst.ground == rows.c("case-stone").rgb()
    win.show_tab("current")
    assert win.edge_top.ground == "bg"


# --- another language's library ------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("language, other", (("ja", "zh"), ("zh", "ja")))
def test_a_language_switch_leaves_no_title_standing_open_on_the_other_librarys_wall(opened, language, other):
    """Each store numbers its pieces from 1: the other library's title with the same key stood open in its place."""
    stores = [migrated(one) for one in (language, other)]
    for store in stores:                                        # (the first show of each, finished)
        store.set_tier(list(store.ids("now"))[:4], "graduated")
    _settings(target_language=language)
    services, win = opened()
    lst = win.page_widgets["finished"].list
    assert wait_until(lambda: lst.order, 8)
    win.show_tab("finished")
    keys = {_row(lst, n).key for n in range(len(lst.order))}
    lst.open_title(_row(lst).key)
    lst.set_figures({"hours": {1: 1.0}, "grew": {}})
    assert lst.panels and lst.model().open_key in keys
    was = lst.model().open_key
    _ask(services, win, other)
    assert _switched_to(win, services, other, 30)
    assert wait_until(lambda: lst.order, 8)
    assert was in {_row(lst, n).key for n in range(len(lst.order))}, "the same key again: what this is about"
    assert lst.model().open_key is None and not lst.panels and lst.picked_ep is None
    for store in stores:
        store.close()


# --- the light as the page opens ------------------------------------------------------------------------------------------ #
@pytest.fixture
def lit(wall, clock):       # noqa: F811
    """The page's tab pressed again with the clock in hand, its first frame painted."""
    def make(language="ja", before=None):
        _seed, win, lst = wall(language)
        if before is not None:
            before(lst)
        win.show_tab("current")
        settle()
        clock.advance(2000)
        win.show_tab("finished")
        lst.viewport().repaint()
        return win, lst
    return make


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_press_of_the_tab_lights_the_page_from_the_corner_once_then_nothing_runs(lit, clock, language):
    _win, lst = lit(language)
    u, last = lst.usher, len(lst.order) - 1
    assert u.arriving and u.dim(0) == u.dim(last) == pytest.approx(1 - u.DIM), "all there, dimmed, from the first frame"
    clock.advance(motion.duration("page-light") * .5, 16)
    assert u.dim(0) < u.dim(last), "the light comes from the corner"
    clock.advance(motion.duration("page-light"), 16)
    assert not u.arriving and u.dim(last) == 0.0 and _moving(clock, lst) == [] and u._hurry is None


def test_the_light_paints_each_cover_once_a_step_and_none_of_the_others(lit, clock):
    _win, lst = lit()
    settle()
    before, n = lst.delegate.paints, len([1 for _i, r in lst._on_screen() if r.intersects(lst.viewport().rect())])
    for _ in range(40):
        clock.advance(16, 16)
        settle()
    assert n <= lst.delegate.paints - before <= n * motion.Usher.STEPS


@pytest.mark.parametrize("hurry", ("key", "press", "scroll"))
def test_nobody_waits_for_the_light(lit, clock, hurry):
    win, lst = lit()
    clock.advance(motion.duration("page-light") * .3, 16)
    assert lst.usher.arriving
    if hurry == "key":
        QTest.keyClick(win, Qt.Key.Key_Shift)
    elif hurry == "press":
        QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=lst.place_rect(1).center())
        assert lst.model().open_key == _row(lst, 1).key, "the press itself is obeyed"
    else:
        lst.scrollContentsBy(0, -lst.q)
    assert not lst.usher.arriving and lst.usher.dim(len(lst.order) - 1) == 0.0


def test_an_open_title_takes_the_same_light(lit, clock):
    _win, lst = lit(before=lambda lst: (lst.open_title(_row(lst).key), motion.clock().advance(600, 16)))
    key = _row(lst).key
    assert lst.panels and lst.usher.dim(key) > 0.0
    clock.advance(motion.duration("page-light") + 32, 16)
    assert lst.usher.dim(key) == 0.0 and not lst.usher.arriving


def test_covers_still_to_come_start_no_second_light(lit, clock):
    _win, lst = lit()
    lst.usher.begin((0, 0), 100)
    clock.advance(16)
    assert lst.usher._wave is None or not lst.usher._wave.alive


def _light(clock, ways, missing):
    """An opening's light over `ways`, `missing` (name -> places) not in at its first frame."""
    u = motion.Usher(None, lambda _keys: None)
    u.arrive(ways)
    u.await_(missing)
    u.go()
    return u


WAY = {n: n / 9 for n in range(10)}


def test_the_light_slows_for_a_cover_still_to_come_and_brings_it_up_itself(clock):
    u, cold = _light(clock, dict(WAY), {"a": [5]}), motion.duration("page-light")
    clock.advance(cold * .8, 16)
    assert u.up(0) == 1.0 and u.up(3) > u.up(5) == 0.0 and 0.0 < u._front < 1.0, "it waits before the empty place"
    was = u._front
    clock.advance(64, 16)
    assert u._front > was, "slower, never stopped dead"
    assert u.came(["a"]) == [], "in before the light: that light brings it up"
    clock.advance(cold, 16)
    assert not u.arriving


def test_the_light_waits_only_so_long_then_a_late_cover_comes_up_on_its_own(clock):
    u = _light(clock, dict(WAY), {"a": [5], "b": [8]})
    clock.advance(motion.duration("page-light") + motion.duration("page-light-wait") - 60, 16)
    assert u.up(5) > 0.0, "it went on without it"
    assert u.came(["a"]) == ["a"] and 5 not in u.late
    clock.advance(200, 16)
    assert not u.arriving and clock.active == []


def test_with_every_cover_in_the_light_takes_just_its_time_and_a_stall_makes_it_no_leap(clock):
    u = _light(clock, dict(WAY), {})
    clock.advance(motion.duration("page-light") - 32, 16)
    assert u.arriving
    clock.advance(48, 16)
    assert not u.arriving
    u = _light(clock, dict(WAY), {})
    clock.advance(motion.duration("page-light") * .9, motion.duration("page-light") * .9)
    assert u.up(9) == 0.0, "one late frame: the light is still to be seen"


# --- while it loads, and what stands still -------------------------------------------------------------------------------- #
def _moving(clock, lst):
    """What still runs for the wall (the window's own parts have their motions on the same clock)."""
    return [a for a in clock.active if a.owner is lst]


@pytest.fixture
def slow(wall, clock, monkeypatch):     # noqa: F811
    """The page opened with no cover read yet; `land(n)` lets the next n in."""
    def make(language="ja"):
        asked = []
        monkeypatch.setattr(qcovers.Tiles, "ask", lambda self, refs, now, **_kw: asked.extend(
            (self, r) for r in refs if (self, r) not in asked))
        monkeypatch.setattr(qcovers, "showable", bool)
        seed, win, lst = wall(language)
        refs = {}
        for n, i in enumerate(lst.order):                       # (the seed's titles have no picture: each given one)
            kind, row, lines = lst.model().entries[i]
            refs[n] = ref_of(f"w{n}", rel=f"Graduated/{n}/cover.jpg")
            lst.model().entries[i] = (kind, row._replace(cover=refs[n]), lines)
        lst.usher.arrived()                                     # (the page's own light over: what comes in after it)
        lst.usher.over()
        lst._scrolled = 0.0
        lst.viewport().repaint()
        settle()

        def land(ns):
            pix = rows.cover("作品", lst.cw, lst.ch, lst.dpr, large=True)
            for n in ns:
                lst.tiles.held[(refs[n], False)] = (pix, "", (0, 0))
            lst._covers_in([refs[n] for n in ns])
            settle()
        return lst, land
    return make


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_light_goes_on_until_the_last_cover_on_screen_is_in_then_nothing_runs(slow, clock, language):
    """A cover landing repaints its own place only: no reason for the light over the others to stop (it went out with
    the first one, and was never seen)."""
    lst, land = slow(language)
    n = len([1 for _i, r in lst._on_screen()])
    assert lst.usher.began is not None and n > 2
    land([0])
    clock.advance(motion.duration("usher-wait") + motion.duration("usher-wave") * .3)
    assert lst.usher.began is not None
    far, near = lst.place_rect(n - 1).center(), lst._eye()
    assert lst.usher.place(near.x(), near.y()) > motion.Usher.REST, "the light runs over what is still empty"
    assert lst.usher.place(near.x(), near.y()) >= lst.usher.place(far.x(), far.y())
    land(range(1, n))
    assert lst.usher.began is None
    clock.advance(motion.duration("usher-light") + 40)
    assert _moving(clock, lst) == []


def test_what_a_scroll_comes_to_starts_no_light(slow):
    lst, _land = slow()
    lst.usher.over()
    lst._scrolled = wall_module.time.monotonic()
    lst.viewport().repaint()
    assert lst.usher.began is None


def test_the_covers_room_is_small_and_grows_with_the_screen_within_bounds():
    """1,000 titles scrolled to the end kept 96 MB of covers, whatever the screen showed."""
    low, high = qcovers.WALL_MB
    tiles = qcovers.Tiles(lambda _refs: None)
    for size, covers, room in (((159, 225), 36, low), ((320, 440), 55, None), ((320, 440), 400, high)):
        tiles.set_look(size, 8, GROUND)
        tiles.screens(covers)
        assert tiles.room_mb == room if room else low < tiles.room_mb < high
        assert room == high or tiles.fits() >= 2 * covers, "the screen's own, and as much again ahead of a scroll"


def test_no_more_is_read_ahead_than_the_covers_room_holds_beside_the_screens_own(wall, monkeypatch):
    """A very large window: covers read ahead pushed out the ones on screen, which were then read again."""
    _seed, _win, lst = wall()
    monkeypatch.setattr(lst, "order", [lst.order[0]] * 5000)
    monkeypatch.setattr(lst, "_lay", lambda: None)
    lst.verticalScrollBar().setRange(0, 10 ** 6)
    lst.verticalScrollBar().setValue(20_000)
    a, here, past, b = lst._ahead()
    assert a < here < past < b
    bytes_each = lst.tiles.size[0] * lst.tiles.size[1] * 4
    lst.tiles.room_mb = (past - here + 10) * bytes_each / 1048576
    a, here, past, b = lst._ahead()
    assert (here - a, b - past) == (5, 5) and b - a <= lst.tiles.fits()
    lst.tiles.room_mb = 0
    assert lst._ahead() == (here, here, past, past)


def test_a_window_that_closes_reads_no_cover_nobody_will_see(fin, monkeypatch):     # noqa: F811
    _seed, win, _writer, _est = fin()
    lst = win.page_widgets["finished"].list
    lst.tiles._ahead.extend((ref_of(f"w{k}", rel="x.jpg"), False) for k in range(300))
    win.close()
    assert not lst.tiles._ahead and not lst.tiles._now


def test_figures_that_couldnt_be_read_are_read_again_when_the_page_shows_next(fin, monkeypatch):     # noqa: F811
    answers = [None, {"total": 31.0, "hours": {}, "grew": {}}]
    monkeypatch.setattr(stats, "banked", lambda _language: None)
    monkeypatch.setattr(stats, "finished_page", lambda *_a: answers.pop(0))
    _seed, win, _writer, _est = fin()
    page = win.page_widgets["finished"]
    assert wait_until(lambda: len(answers) == 1)
    settle()
    assert page.hours.isHidden()
    win.show_tab("current")
    win.show_tab("finished")
    assert wait_until(lambda: page.hours.text() == strings.FIN_HOURS.format(h=31))


# --- a press, a long series, nothing at all --------------------------------------------------------------------------------- #
def test_pressed_again_half_way_a_title_goes_back_from_where_it_stands(wall, clock):
    _seed, _win, lst = wall()
    first, second = _row(lst), _row(lst, 1)
    lst.open_title(first.key)
    clock.advance(motion.duration("title-open") / 2)
    half = lst.panels[0].k
    assert 0 < half < 1
    lst.open_title(None)
    assert lst.panels[0].k == half
    clock.advance(motion.duration("title-open") + 20)
    assert lst.panels == [] and lst.model().open_key is None
    lst.open_title(first.key)
    clock.advance(40)
    lst.open_title(second.key)                                  # another one, the first still opening
    clock.advance(motion.duration("title-open") + 20)
    assert [x.key for x in lst.panels] == [second.key] and lst.panels[0].k == 1.0
    assert _moving(clock, lst) == []


def test_a_long_series_keeps_a_picked_episode_under_the_hand_and_reaches_every_one(wall):
    _seed, _win, lst = wall()
    row = _row(lst)
    eps = tuple(row.episodes[0]._replace(id=9000 + k, label=f"Ep {k + 1}") for k in range(240))
    lst.model().entries[lst.order[0]] = (rows.FINISHED, row._replace(episodes=eps), ())
    lst.open_title(row.key)

    def shown():
        return lst.panel_parts(lst.model().entries[lst.order[0]][1], lst.panel_rect(row.key))["eps"]
    line = shown()
    assert 1 < len(line) < 240
    ep, at, _r = line[len(line) // 2 + 3]
    lst.pick_ep(ep)
    assert next(p for e, p, _r in shown() if e.id == ep.id) == at, "it stays where it was clicked"
    seen = set()
    while 9239 not in seen:                                     # the last one shown picked again and again
        line = shown()
        seen |= {e.id for e, _p, _r in line}
        assert line[-1][0].id != lst.picked_ep or line[-1][0].id == 9239
        if 9239 not in seen:
            lst.pick_ep(line[-1][0])
    assert len(shown()) == len(line)


@pytest.mark.parametrize("language", LANGUAGES)
def test_put_back_on_a_cover_and_in_an_open_title_is_that_titles(wall, language):
    _seed, _win, lst = wall(language)
    asked = []
    lst.put_back_requested.connect(lambda row: asked.append(row.key))

    def press(n):
        entry = lst.model().entries[lst.order[n]]
        for where in [p[1] for p in lst.delegate.parts(entry, lst.visualRect(_index(lst, n))) if p[0] == "put-back"]:
            QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=where.center())
    press(2)
    lst.open_title(_row(lst, 1).key)
    press(1)
    assert asked == [_row(lst, 2).key, _row(lst, 1).key, _row(lst, 1).key]


def test_a_presss_mark_turns_on_its_cover_and_on_the_open_titles_options_and_leaves_both(wall, monkeypatch):
    _seed, _win, lst = wall()
    row, drawn = _row(lst), []
    monkeypatch.setattr(WallDelegate, "_paint_marked", lambda self, p, rect, place="button": drawn.append(QRect(rect)))
    lst.open_title(row.key)
    settle()
    painted, real = [], wall_module.Wall.paintEvent
    monkeypatch.setattr(wall_module.Wall, "paintEvent", lambda self, e: painted.append(e.region()) or real(self, e))
    ids = [row.episodes[0].id]
    lst.mark_ids(ids)
    settle()
    on = {(r.x(), r.y()) for r in drawn}
    more = [p[1] for p in lst.delegate.parts(lst.model().entries[lst.order[0]], lst.visualRect(_index(lst))) if p[0] == "more"]
    assert len(more) == 2 and on == {(r.x(), r.y()) for r in more}
    assert all(any(region.contains(r.center()) for region in painted) for r in more), "drawn where it can be seen"
    drawn.clear()
    lst.unmark(ids)
    lst.viewport().repaint()
    assert not drawn and not lst.marked


def test_adding_what_was_finished_before_takes_a_press_that_began_there(wall):
    _seed, _win, lst = wall()
    asked = []
    lst.add_requested.connect(lambda: asked.append(1))
    add, gap = lst.place_rect(len(lst.order)).center(), QPoint(lst.xs[0] + lst.cw + 2, 30)
    QTest.mousePress(lst.viewport(), Qt.MouseButton.LeftButton, pos=gap)
    QTest.mouseRelease(lst.viewport(), Qt.MouseButton.LeftButton, pos=add)
    assert asked == []
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=add)
    assert asked == [1]


def test_an_empty_finished_shows_its_words_and_takes_every_key(wall):
    _seed, _win, lst = wall()
    lst.open_title(_row(lst).key)
    lst.model().set_entries([(rows.EMPTY, strings.FINISHED_EMPTY, ())])
    lst.viewport().repaint()
    assert not lst.order and not lst.panels and lst.model().open_key is None
    for key in (Qt.Key.Key_Down, Qt.Key.Key_End, Qt.Key.Key_Return, Qt.Key.Key_Space, Qt.Key.Key_Left):
        QTest.keyClick(lst, key)
    assert lst.indexAt(QPoint(5, 5)).row() in (0, -1) and lst.visualRect(lst.model().index(0, 0)).height() == lst.head


@pytest.mark.parametrize("language", LANGUAGES)
def test_titles_with_no_picture_get_their_two_colour_covers_and_ask_for_nothing(wall, language):
    _seed, _win, lst = wall(language)
    assert wait_until(lambda: len(lst._drawn) >= len(lst._on_screen()))
    assert lst.tiles.read == 0 and lst.usher.began is None
