"""FIRST-DOOR 2: the header in a window without room for all of it (`shell.HeaderFit`).

With *New arrivals* in it, a window of 1200 x 800 at 150 % cut the line under the name in the middle of a word
(*日本語 · 5 in Current · 12 fi*) and laid *New arrivals* over the search box's /. What a wrong answer would cost a
learner: half a word for how much their library holds, and a control half under another.
"""
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, QRect
from PyQt6.QtWidgets import QApplication, QToolButton

from app import theme
from app.qt import frame, strings, style
from app.services import view_rows
from tests.qt import work_counts as wc

LINE = view_rows.STRINGS["subline"]


@pytest.fixture(scope="module")
def win(qapp, tmp_path_factory):
    before = style.current()[1]
    with wc.window_screen(qapp, tmp_path_factory, "arrivals", writer="arrivals") as (_seed, window, _writer):
        # this screen comes without its duties: their controls in the header, as `_attach_duties` puts them there
        row, window.beside = window.header.layout(), {}
        level = frame.LevelButton(window.header)
        row.insertWidget(row.indexOf(window.add_stone), level)
        for words, before_it in ((strings.HEADER_JOURNEY, window.add_stone), ("✦", window.report_button),
                                 (strings.HELP, window.report_button)):
            button = window.beside[words] = QToolButton(window.header)
            button.setText(words)
            row.insertWidget(row.indexOf(before_it), button)
        window.beside["level"] = level
        QApplication.processEvents()
        yield window
        look(window, before)


def look(win, size):
    if style.current()[1] != size:
        win.set_look(size)
    QApplication.processEvents()


def fill(win, line, arrivals, level):
    win.subline.setText(line)
    win.beside["level"].set_level(level, level)
    rows = tuple(SimpleNamespace(cover_title=f"題{i}", title=f"題{i}", key=("room", line, i), cover=None,
                                 added_at=str(i), group="new") for i in range(min(arrivals, 3)))
    win.arrivals_inset.set_arrivals(rows, arrivals)
    QApplication.processEvents()


def wrong(win):
    """What is cut or lies on something else, by name."""
    header = win.header
    kids = {"name": win.wordmark, "line": win.subline.holder, "search": win.search, "arrivals": win.arrivals_inset,
            "add": win.add_stone, "bug": win.report_button, **win.beside}
    kids = {n: k for n, k in kids.items() if k.isVisibleTo(header)}
    at = {n: QRect(k.mapTo(header, QPoint(0, 0)), k.size()) for n, k in kids.items()}
    names = list(at)
    out = [f"{a} on {b}" for i, a in enumerate(names) for b in names[i + 1:] if at[a].intersects(at[b])]
    out += [f"{n} cut" for n in ("arrivals", "level") if n in at and at[n].width() < kids[n].sizeHint().width() - 6]
    sub = win.subline
    if sub.fontMetrics().horizontalAdvance(sub.shown()) > sub.width():
        out.append(f"line cut: {sub.shown()}")
    if max(r.right() for r in at.values()) > header.width():
        out.append("over the edge")
    return out


def squeezed(win, line, arrivals, step):
    """The header as the level's words grow and take its room, `step` letters at a time, till the search box has its
    least: at a width of its own (the tests' letters are far wider than a screen's, so no window's width is asked)."""
    least, seen = win.search.widths()[2], []
    for n in range(0, 400, step):
        fill(win, line, arrivals, "x" * n)
        if win.search.width() == least:
            return
        seen.append((n, win.subline.dropped, win.arrivals_inset.bare, win.search.width()))
        yield n
    raise AssertionError(("never without room", seen[-1]))


@pytest.mark.parametrize("size", list(theme.TEXT_SIZES))
@pytest.mark.parametrize("language", ["日本語", "中文"])
def test_nothing_in_the_header_is_cut_or_lies_on_anything_else(win, size, language):
    look(win, size)
    dropped = set()
    for width in (1100, 2200):                              # (the search box's narrow width, its whole one)
        win.resize(width, 800)
        for rows, files, arrivals in ((5, 12, 0), (5, 12, 3), (1234, 12345, 1234)):
            line = LINE.format(lang=language, rows=rows, files=files)
            parts = line.split(" · ")
            for n in squeezed(win, line, arrivals, 3):
                assert wrong(win) == [], (size, width, line, arrivals, n)
                shown = win.subline.shown().split(" · ")
                assert shown == parts[:len(shown)], "whole parts, from the start"
                assert win.subline.text() == line
                short = len(shown) < len(parts)
                assert win.subline.toolTip() == win.subline.accessibleName() == (line if short else "")
                dropped.add(len(parts) - len(shown))
    assert dropped == {0, 1, 2}, "each length was seen"


def test_what_gives_way_goes_in_order_and_comes_back(win):
    """The search box to where its words read · the files · the small covers · the rest of the line · the search box to
    its least; and the same way back, as the room comes back."""
    look(win, "M")
    win.resize(2200, 800)
    line = LINE.format(lang="日本語", rows=5, files=12)
    full, reads, least = win.search.widths()

    def state(n):
        fill(win, line, 3, "x" * n)
        return win.subline.dropped, win.arrivals_inset.bare, win.search.width()

    letters = [n for n in squeezed(win, line, 3, 1)]
    seen = [state(n) for n in letters]
    assert seen[0] == (0, False, full)
    ways = list(dict.fromkeys((dropped, bare) for dropped, bare, _w in seen))
    assert ways == [(0, False), (1, False), (1, True), (2, True)]
    for dropped, bare, width in seen:
        assert least < width <= full
        assert width >= reads or (dropped, bare) == ways[-1], "the search gives its words last"
    assert (0, False) in {(d, b) for d, b, w in seen if w < full}, "the search box gives way first"
    assert seen[-1][2] < reads and win.search.kbd.isHidden(), "without its / once it has no room for it"
    assert [state(n) for n in letters[::-1]] == seen[::-1], "the way back is the same: nothing sticks"
    assert not win.search.kbd.isHidden()


def test_the_covers_that_gave_way_are_not_painted(win, monkeypatch):
    from app.qt import covers
    drawn, real = [], covers.pixmap_for
    monkeypatch.setattr(covers, "pixmap_for", lambda *a, **k: drawn.append(a[1]) or real(*a, **k))
    look(win, "M")
    win.resize(2200, 800)
    fill(win, "日本語", 3, "")
    win.arrivals_inset.grab()
    assert len(drawn) == 3
    win.arrivals_inset.set_bare(True)
    drawn.clear()
    win.arrivals_inset.grab()
    assert drawn == []
    QApplication.processEvents()
    assert not win.arrivals_inset.bare, "there is room: back at the next layout"


def test_a_new_count_in_a_shortened_line_is_followed_whole(win):
    look(win, "M")
    win.resize(2200, 800)
    for _n in squeezed(win, LINE.format(lang="日本語", rows=5, files=12), 3, 1):
        if win.subline.dropped == 1:
            break
    win.subline.setText(LINE.format(lang="日本語", rows=6, files=13))
    QApplication.processEvents()
    assert win.subline.shown() == "日本語 · 6 in Current"
    assert win.subline.toolTip() == "日本語 · 6 in Current · 13 files"
    for _n in squeezed(win, LINE.format(lang="日本語", rows=5, files=12), 3, 1):
        if win.subline.dropped == 2:
            break
    assert win.subline.shown() == "日本語"
    for _ in range(3):                                      # (nothing on its way that would lay the header out anyway)
        QApplication.processEvents()
    win.subline.setText("日本語 · 5")                        # (what is drawn is as wide as before, the whole line isn't)
    QApplication.processEvents()
    assert win.subline.shown() == "日本語 · 5"
    win.subline.setText("日本語")                            # room again: whole, and no hover for what isn't left out
    QApplication.processEvents()
    assert (win.subline.shown(), win.subline.dropped, win.subline.toolTip()) == ("日本語", 0, "")
