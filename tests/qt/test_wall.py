"""The wall (FIN-WALL): Finished's titles as covers, a title opening in place — where everything is, what closes it, what
its heading and its panel say, and how its covers come in (`covers.Tiles`, `motion.Usher`)."""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, QRect, Qt
from PyQt6.QtTest import QTest

from app.qt import covers as qcovers
from app.qt import freeze, motion, rows, strings
from app.qt.screens import FinishedPage
from app.services import stats, view_rows
from tests.qt.conftest import wait_until
from tests.qt.test_covers_view import _covers_state, poster, ref_of, settle     # noqa: F401 (the covers put back: autouse)
from tests.qt.test_drag import _stones_sheet                                    # noqa: F401 (autouse)
from tests.qt.test_finished import fin                                          # noqa: F401
from tests.qt.test_rows_prestudied import seeded, window                        # noqa: F401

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
    assert panel.height() <= round(lst.ch * 1.25) + lst.q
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
