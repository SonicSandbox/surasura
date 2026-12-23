"""The Stats board's Titles tile, each cover the bar (TITLES-COVERS, 3.0.30; Sonic's look 2026-12-18, TheForge
tracks/window/work/yardstick/look-titles-2.html): up to six Current titles, highest known % first, each a portrait
cover of one height — the part up to the title's known % at full strength, the part above it the same cover faded, a
quiet edge where they meet; no numbers under them; the hover names the title and its %; a press opens that title.
And the board's row of small tiles in Sonic's order, kept in one place: JLPT · Titles · Words & cards · Hours · Piyo.

What a wrong answer would cost a learner: a cover that says they know more (or less) of a show than they do, another
title's cover or name on the hover, a press that opens the wrong title, a picture fetched from the internet by a tab
that only reads (the Stats tab never asks online)."""
import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QEvent, QPoint, Qt
from PyQt6.QtGui import QHelpEvent, QImage
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app.qt import strings
from app.qt.stats_parts import size
from tests.qt.conftest import wait_until
from tests.qt.test_stats_page import FIGURES, FIGURES_ZH, TITLES, _answer, _settle, _show, main, no_bank  # noqa: F401


def _current(key, title, pct, cover=None):
    return dict(TITLES[0], key=key, title=title, pct=pct, cover=cover)


EIGHT_JA = [_current("j1", "ぼっち・ざ・ろっく！", 84.0), _current("j2", "夜市の味", 97.5),
            _current("j3", "旅の手帖", 55.0), _current("j4", "葬送のフリーレン", 100.0),
            _current("j5", "こたつ日和", 71.2), _current("j6", "ヨミノツガイ", 0.0),
            _current("j7", "小庭の猫", 92.0), _current("j8", "夏の終わりに", 63.0),
            dict(TITLES[1], key="j9", title="星屑ステーション", pct=99.9)]        # finished: never on the tile
EIGHT_ZH = [_current("z1", "隐秘的角落", 81.0), _current("z2", "流浪地球", 93.0), _current("z3", "那些年", 40.0),
            _current("z4", "漫长的季节", 77.0), _current("z5", "繁花", 66.0), _current("z6", "狂飙", 88.0),
            _current("z7", "山海情", 52.0)]


def _board(qapp, titles, width=1200):
    from app.qt import stats_board
    board = stats_board.Board()
    board.resize(width, 700)
    board.show()
    board.show_figures(dict(FIGURES, titles=titles, then_now={}), lambda _k: "")
    QApplication.processEvents()
    return board


@pytest.mark.parametrize("titles,want", [
    (EIGHT_JA, ["j4", "j2", "j7", "j1", "j5", "j8"]),
    (EIGHT_ZH, ["z2", "z6", "z1", "z4", "z5", "z7"]),
])
def test_the_titles_tile_draws_one_cover_per_current_title_highest_known_first(qapp, titles, want):
    # Why: the tile is the six Current titles the learner knows best, as the bars were — a Finished title, or a
    # seventh, never takes a place; ja and zh alike
    board = _board(qapp, titles)
    covers = board.c_covers
    assert [r[0] for r in covers.rows] == want
    assert covers.shown == 6 and not covers.isHidden()
    rects = [covers.rect_of(k) for k in range(covers.shown)]
    assert len({(round(r.height()), round(r.top())) for r in rects}) == 1, "one height, one top line: the pct is the fade"
    assert all(r.height() > r.width() for r in rects), "portrait covers"
    assert all(a.right() < b.left() for a, b in zip(rects, rects[1:])), "side by side, highest first from the left"
    assert all(r.left() >= 0 and r.right() <= covers.width() for r in rects)


@pytest.mark.parametrize("pct", [0.0, 12.5, 55.0, 84.0, 99.9, 100.0])
def test_the_full_strength_part_is_the_titles_known_pct_from_the_bottom(qapp, pct):
    # Why: the cover IS the bar: its full-strength part from the bottom is what the learner knows, on a 0–100 scale
    # (a stretched scale would make 80 % look like half); the edge marks where it meets the fade, none at 0 or 100
    board = _board(qapp, [_current("p", "夜市の味", pct)])
    covers = board.c_covers
    whole, known = covers.rect_of(0), covers.known_rect(0)
    assert known.bottom() == pytest.approx(whole.bottom())
    assert known.height() == pytest.approx(whole.height() * pct / 100)
    assert (covers.edge(0) is None) == (pct in (0.0, 100.0))
    if covers.edge(0) is not None:
        assert covers.edge(0) == pytest.approx(known.top())


def _grab(widget):
    image = widget.grab().toImage().convertToFormat(QImage.Format.Format_RGB32)
    return image, widget.grab().devicePixelRatio()


def _saturation_and_light(image, dpr, x, y):
    colour = image.pixelColor(round(x * dpr), round(y * dpr))
    return colour.hsvSaturationF(), colour.valueF()


def test_a_title_with_no_picture_wears_its_generated_cover_faded_above_its_known_part(qapp, monkeypatch):
    # Why: a title with no cover art shows the app's own generated cover (as everywhere else), and the fade must read
    # on it too: the part above the known % is greyer and darker than the same cover below it
    from app.qt import rows
    drawn = []
    real = rows.cover
    monkeypatch.setattr(rows, "cover", lambda title, *a, **k: drawn.append(title) or real(title, *a, **k))
    board = _board(qapp, [_current("g", "こたつ日和", 50.0)])
    covers = board.c_covers
    covers.repaint()
    assert "こたつ日和" in drawn
    image, dpr = _grab(covers)
    r = covers.rect_of(0)
    x = r.center().x()
    top_sat, top_light = _saturation_and_light(image, dpr, x, r.top() + r.height() * 0.3)
    low_sat, low_light = _saturation_and_light(image, dpr, x, r.top() + r.height() * 0.75)
    assert top_light < low_light and top_sat < low_sat, (top_sat, top_light, low_sat, low_light)


def test_the_faded_part_is_the_same_cover_greyed_its_corners_kept(qapp):
    # Why: the fade is the same picture greyed (the look's grayscale .85), never only dimmed: a dimmed colour cover
    # still reads as "known"; and the greyed copy keeps the rounded corners clear (no dark square behind them)
    from PyQt6.QtGui import QColor, QPixmap
    from app.qt import stats_board
    covers = stats_board.TitleCovers()
    pix = QPixmap(20, 30)
    pix.fill(QColor(0, 0, 0, 0))
    from PyQt6.QtGui import QPainter
    p = QPainter(pix)
    p.fillRect(2, 2, 16, 26, QColor(220, 40, 60))
    p.end()
    grey = covers._greyed(pix).toImage()
    inside, corner = grey.pixelColor(10, 15), grey.pixelColor(0, 0)
    assert inside.hsvSaturationF() < 0.4 * QColor(220, 40, 60).hsvSaturationF()          # 0.85 grey: ~0.26
    assert corner.alpha() == 0
    assert covers._greyed(pix) is covers._greyed(pix), "made once a picture"


def test_the_tiles_covers_are_never_asked_online(qapp, monkeypatch):
    # Why: the Stats tab only reads: a cover is the picture already on this computer, or the generated one
    from app.qt import covers as qcovers
    from app.services.view_rows import CoverRef
    asked = []
    monkeypatch.setattr(qcovers, "decoded", lambda ref, w, h, dpr, shape="row", on_ready=None, online=True:
                        asked.append((tuple(ref), online)) and None)
    ref = tuple(CoverRef("w1", "anilist", "12345", "", False))
    board = _board(qapp, [_current("c", "ぼっち・ざ・ろっく！", 84.0, cover=ref)])
    board.c_covers.repaint()
    assert asked and all(online is False for _ref, online in asked)


@pytest.mark.parametrize("title,pct,words", [("夜市の味", 88.3, "88"), ("隐秘的角落", 81.0, "81"), ("繁花", 100.0, "100"),
                                             ("ぼっち・ざ・ろっく！", 84.6, "84")])
def test_the_hover_names_the_title_and_its_known_pct(qapp, title, pct, words):
    # Why: no numbers under the covers: the hover is where the title and its % are read (rounded down, as the tile's)
    board = _board(qapp, [_current("h", title, pct)])
    assert board.c_covers.tip(0) == strings.STATS_TITLE_COVER_TIP.format(title=title, pct=words)
    assert board.c_covers.tip(0) == f"{title} · {words} % you know"
    assert title in board.c_covers.accessibleDescription()


def test_a_wider_row_than_its_room_trims_the_covers_never_drops_one(qapp):
    # Why: six covers are trimmed to fit (Sonic's Q2: six, trimmed): a narrow tile (five across, 150 %) keeps all six
    board = _board(qapp, EIGHT_JA)
    covers = board.c_covers
    wide = covers.rect_of(0).width()
    covers.resize(110, covers.height())
    QApplication.processEvents()
    rects = [covers.rect_of(k) for k in range(covers.shown)]
    assert covers.shown == 6 and rects[-1].right() <= 110 and rects[0].width() < wide
    assert all(r.height() > r.width() for r in rects)


def test_the_board_row_is_titles_words_hours_piyo_kept_in_one_place(qapp):
    # Why: Sonic's row (12-18) — JLPT · Titles · Words & cards · Hours · Piyo; a tile this build doesn't have is
    # skipped; the rail and the Tab order follow the same one tuple
    from app.qt import stats_board, stats_page
    assert stats_board.ROW == ("jlpt", "media", "words", "hours", "piyo")
    assert stats_page.SECTIONS == ("overview", "achievements") + tuple(k for k in stats_board.ROW if k in stats_page.KEYS)
    board = _board(qapp, EIGHT_JA)
    board.set_row(("media", "words", "hours", "piyo"))        # (the row without JLPT: a Chinese library's)
    board.columns = None
    board._lay(5000)                                          # room for every tile's own words, in any font
    assert board.row() == ["media", "words", "hours", "piyo"]
    grid = board.small
    at = {grid.getItemPosition(grid.indexOf(board.tiles[k]))[:2]: k for k in board.row()}
    assert [at[(0, c)] for c in range(4)] == ["media", "words", "hours", "piyo"]
    board._lay(size("stats-reflow") - 1)                                      # 150 % at 1280: two by two
    at = {grid.getItemPosition(grid.indexOf(board.tiles[k]))[:2]: k for k in board.row()}
    assert [at[(0, 0)], at[(0, 1)], at[(1, 0)], at[(1, 1)]] == ["media", "words", "hours", "piyo"]
    chain, w = [], board.tiles["media"]
    for _ in range(4):
        chain.append(w.key)
        w = w.nextInFocusChain()
        while not isinstance(w, stats_board.Tile):
            w = w.nextInFocusChain()
    assert chain == ["media", "words", "hours", "piyo"], "Tab walks the row as it reads"


def test_a_jlpt_tile_takes_the_rows_first_place_five_across(qapp, monkeypatch):
    # Why: YARDSTICK's JLPT tile joins the same row first; the order is ROW's, not the tile's builder's
    from app.qt import stats_board
    board = _board(qapp, EIGHT_JA)
    board.set_row(stats_board.ROW)                            # a Japanese library's: JLPT shown
    board.columns = None
    board._lay(5000)                                          # room for every tile's own words, in any font
    grid = board.small
    at = {grid.getItemPosition(grid.indexOf(board.tiles[k]))[:2]: k for k in board.row()}
    assert [at[(0, c)] for c in range(5)] == ["jlpt", "media", "words", "hours", "piyo"]


@pytest.mark.parametrize("language,figures,first,second", [
    ("ja", FIGURES, "夜市の味", "旅の手帖"),
    ("zh", dict(FIGURES_ZH, titles=FIGURES_ZH["titles"] + [dict(TITLES[2], key="z3", title="那些年", pct=40.0)]),
     "隐秘的角落", "那些年"),
])
def test_open_stats_hover_a_cover_then_press_it_opens_that_title(main, monkeypatch, language, figures, first, second):
    # Why: the whole flow a learner walks — the Stats tab, the pointer on a cover (its title and %), a press on the
    # second cover opens Titles with that title picked; a press beside the covers still opens Titles itself
    _answer(monkeypatch, of={"ja": figures, "zh": figures})
    page = _show(main)
    if page.language != language:
        page.set_language(language)
        _settle(page)
    covers = page.board.c_covers
    assert wait_until(lambda: covers.shown == 2 and covers.isVisible())
    assert [r[1] for r in covers.rows] == [first, second]
    at = covers.rect_of(1).center().toPoint()
    QTest.mouseMove(covers, at)
    QApplication.sendEvent(covers, QHelpEvent(QEvent.Type.ToolTip, at, covers.mapToGlobal(at)))
    want = covers.tip(1)
    assert wait_until(lambda: main.tooltips.showing() == want, 3)
    assert covers.hover == 1
    gap = QPoint(round(covers.rect_of(1).right()) + 12, covers.height() // 2)  # in the covers' row, past the last
    QTest.mouseMove(covers, gap)
    QApplication.sendEvent(covers, QHelpEvent(QEvent.Type.ToolTip, gap, covers.mapToGlobal(gap)))
    tile_tip = page.board.tiles["media"].toolTip()
    assert wait_until(lambda: main.tooltips.showing() == tile_tip, 3), "off the covers: the tile's own tip"
    assert covers.hover is None
    QTest.mouseMove(covers, at)
    QApplication.sendEvent(covers, QHelpEvent(QEvent.Type.ToolTip, at, covers.mapToGlobal(at)))
    assert wait_until(lambda: main.tooltips.showing() == want, 3)
    covers.show_titles(list(reversed(covers.rows)))                          # new rows under the resting pointer
    assert main.tooltips.showing() is None and covers.hover is None, "never a bubble naming what was there"
    covers.show_titles(list(reversed(covers.rows)))
    QTest.mouseMove(covers, at + QPoint(1, 0))
    QTest.mouseClick(covers, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
    assert wait_until(lambda: page.open_key == "media")
    media = page.sections["media"]
    assert wait_until(lambda: getattr(media, "picked", None) == covers.rows[1][0])
    page.close_section()
    assert wait_until(lambda: page.board.isVisible())
    tile = page.board.tiles["media"]
    beside = QPoint(tile.width() - 4, tile.height() - 4)                     # the tile's corner, off every cover
    QTest.mouseClick(tile, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, beside)
    assert wait_until(lambda: page.open_key == "media")
    page.close_section()
    assert wait_until(lambda: page.board.isVisible())
    media.table.clearSelection()
    media.picked = None
    assert covers.at(gap) is None and gap.x() < covers.width()
    QTest.mouseClick(covers, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, gap)
    assert wait_until(lambda: page.open_key == "media"), "a press beside the covers is the tile's"
    assert media.picked is None, "no title picked by a press on none"



def test_the_titles_line_never_runs_over_its_covers_when_the_board_is_squeezed(qapp):
    # Why: at 150 % (real fonts) the scroll gave the small tiles only their old 143.5 px minimum, and the *… grew 62 →
    # 84 %* line was drawn over the taller covers (the shots); a tile's content sets its height, `stats-tile-h` a floor.
    # The tall line stands in for Windows' fonts at 150 % (this harness's are smaller).
    from PyQt6.QtWidgets import QScrollArea
    from app.qt import stats_board
    area = QScrollArea()
    area.setWidgetResizable(True)
    board = stats_board.Board()
    area.setWidget(board)
    board.show_figures(dict(FIGURES, titles=EIGHT_JA, then_now={}), lambda _k: "")
    _fig, covers, state = board.small_parts["media"]
    state.setMinimumHeight(size("stats-tile-h"))
    area.resize(700, 300)
    area.show()
    assert wait_until(lambda: board.height() >= board.minimumSizeHint().height())     # the layout settled
    QApplication.processEvents()
    assert covers.geometry().bottom() < state.geometry().top()
    assert all(board.tiles[key].height() >= size("stats-tile-h") for key in board.row())
    first = [board.tiles[key].geometry() for key in board.row()[:2]]            # two by two at 700: one row's pair
    assert first[0].top() == first[1].top() and first[0].height() == first[1].height(), "a row's tiles one height"
