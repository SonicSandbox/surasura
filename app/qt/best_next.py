"""*Best to mine next* (WHITELIST WL-5; SPEC § 5.3 B + Part 2; every word PROVISIONAL).

While *Word list* is chosen for the library's language, the right end of Current's heading holds an icon, no words
(`Link`, its tip *Best to mine next*); with Level or Coverage % chosen there is no link and no sheet (Sonic 12-04, Q6).
Its click opens the sheet over Current's list column, built as Goal's sheet is (`goal_sheet.GoalSheet`: slate navy with
its iris top edge, rising on its spring; ✕, Esc, Back and a click outside close it, and it goes when Current is left).

- **The rows** (`PickRow`): Current's, Soon's and Goal's titles ranked by new words an hour (`app/services/density.py`,
  worked out on its own worker after a Generate or a mark, never here): rank, title, tier, its line (*140 new · 4 h
  48*), a bar (the best one the longest), *N /h*, and ↑ — an icon only, its tip *To the top of Current*. The first 20;
  *Show all* the rest. Titles under 30 minutes in all come after the rest.
- **The switch** at the top, *Whole show* · *Next 2 hours* (Whole show the default), remembered (`best_next_view`).
- **↑** closes the sheet and moves the title's next part to the top of Current — a Goal title by Goal's sheet's *Move to
  the top* (`GoalSheet.bring_up`), a Current or Soon title by its row's ⋯ *Up next* (`DragController.menu_pick`): the
  writer's toast and Undo; the list scrolls to it and washes it (`GoalSheet.seek`). A title that has left the list
  since it was counted (or became Up Next) moves nothing, and a toast says why.

Nothing here counts, reads or writes the store: the figures come from the provider, every move goes through the window's
writer.
"""
from PyQt6 import sip
from PyQt6.QtCore import QRect, QRectF, Qt, QTimer
from PyQt6.QtGui import QPainter, QPainterPath
from PyQt6.QtWidgets import QScrollArea, QToolButton, QWidget

from app import theme
from app.qt import frame, motion, rows, shadow, strings, style
from app.qt.goal_sheet import SHEET, _Away

VIEW_KEY = "best_next_view"
# Rows made in one turn of the event loop: *Show all* made 1,667 at once in 516 ms on lib20k (WL-5 s3 timings); in
# turns of 150 the first rows are there at once and the rest follow while the learner looks (~45 ms a turn)
ROWS_AT_ONCE = 150
ROW = {"h": 44, "rank": 30, "bar": 96, "rate": 60, "up": 28, "gap": 8, "sub": 22, "more": 30}


def _f():
    return theme.text_factor(style.current()[1])


def hours_text(hours):
    """4 h 48 · 52 min."""
    m = int(round(hours * 60))
    if m < 60:
        return strings.BEST_MINUTES.format(m=m)
    return strings.BEST_HOURS.format(h=m // 60, m=m % 60)


def rate_text(rate):
    return str(int(round(rate)))


def view_of(settings):
    """The switch's remembered side: *Whole show* unless *Next 2 hours* was chosen."""
    return "next" if (settings or {}).get(VIEW_KEY) == "next" else "whole"


def at_top(pick):
    """A title whose next part is Current's first row already: ↑ has nowhere to take it."""
    row = pick.row
    return row is not None and row.tier == "now" and getattr(row, "index", None) == 0


def meta(pick):
    started = pick.row is not None and (getattr(pick.row, "n_watched", 0) or 0) > 0
    return (strings.BEST_META_REST if started else strings.BEST_META).format(n=pick.n, hours=hours_text(pick.hours))


def tip(pick):
    out = strings.BEST_TIP.format(title=pick.title, rate=rate_text(pick.rate), n=pick.n, hours=hours_text(pick.hours),
                                  files=pick.files)
    return out + (strings.BEST_TIP_SHORT if pick.short else "")


class Link(QToolButton):
    """The icon at the right end of Current's heading: three ranked bars, no words."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("bestnextlink")
        self.setToolTip(strings.BEST_LINK_TIP)
        self.setAccessibleName(strings.BEST_LINK_NAME)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        m = round(theme.SIZES["icon-button"] * _f())
        self.setFixedSize(m, m)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect()).adjusted(7, 8, -7, -8)
        colour = rows.c("accent") if self.underMouse() or self.hasFocus() else rows.c("ink-dim")
        h = max(2.0, r.height() / 5)
        for i, share in enumerate((1.0, 0.72, 0.45)):
            y = r.top() + i * (r.height() - h) / 2
            p.fillRect(QRectF(r.left(), y, r.width() * share, h), colour)
        p.end()


class PickRow(QWidget):
    """One title's row: rank, title and tier, its line, a bar, *N /h*, ↑."""

    def __init__(self, sheet, parent):
        super().__init__(parent)
        self.sheet = sheet
        self.pick, self.rank, self.share = None, 0, 0.0
        self.up = QToolButton(self)
        self.up.setObjectName("bestnextup")
        self.up.setText(strings.BEST_UP)
        self.up.setCursor(Qt.CursorShape.PointingHandCursor)
        self.up.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.up.clicked.connect(lambda _c=False: self.sheet.to_top(self.pick))

    def set_pick(self, pick, rank, share):
        if pick is self.pick and rank == self.rank and share == self.share:
            return                       # (by identity: a Pick holds its row, whose == would walk every episode)
        self.pick, self.rank, self.share = pick, rank, share
        self.setToolTip(tip(pick))
        self.setAccessibleName(strings.BEST_ROW_NAME.format(rank=rank, title=pick.title, meta=meta(pick),
                                                            rate=strings.BEST_RATE.format(rate=rate_text(pick.rate))))
        here = at_top(pick)
        self.up.setEnabled(not here)
        self.up.setToolTip(strings.BEST_UP_HERE_TIP if here else strings.BEST_UP_TIP)
        self.up.setAccessibleName(strings.BEST_UP_NAME.format(title=pick.title))
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        f = _f()
        m = round(ROW["up"] * f)
        self.up.setGeometry(self.width() - m, (self.height() - m) // 2, m, m)

    def paintEvent(self, _event):
        if self.pick is None:
            return
        f = _f()
        dpr = self.devicePixelRatioF() or 1.0
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        h, gap = self.height(), round(ROW["gap"] * f)
        rank_w, bar_w, rate_w = round(ROW["rank"] * f), round(ROW["bar"] * f), round(ROW["rate"] * f)
        right = self.up.x() - gap
        rate_x = right - rate_w
        bar_x = rate_x - gap - bar_w
        text_x = rank_w + gap
        text_w = max(10, bar_x - gap - text_x)
        dim = rows.c("overlay-ink-dim")
        rows.TEXT.draw(p, 0, h / 2, str(self.rank), "row-sub", rank_w, dim, align="right", dpr=dpr)
        top, low = h * 0.32, h * 0.70
        w, _cut = rows.TEXT.draw(p, text_x, top, self.pick.title, "row-title", max(10, text_w - round(60 * f)),
                                 rows.c("ink"), dpr=dpr)
        rows.TEXT.draw(p, text_x + w + gap, top, strings.BEST_TIERS.get(self.pick.tier, ""), "row-sub",
                       max(10, text_w - w - gap), dim, dpr=dpr)
        rows.TEXT.draw(p, text_x, low, meta(self.pick), "row-sub", text_w, dim, dpr=dpr)
        bh = max(4, round(6 * f))
        p.fillRect(QRectF(bar_x, (h - bh) / 2, bar_w, bh), rows.c("line-hi"))
        p.fillRect(QRectF(bar_x, (h - bh) / 2, max(1.0, bar_w * self.share), bh),
                   rows.c("ink-faint" if self.pick.short else "accent"))
        rows.TEXT.draw(p, rate_x, h / 2, strings.BEST_RATE.format(rate=rate_text(self.pick.rate)), "row-sub",
                       rate_w, rows.c("ink"), align="right", dpr=dpr)
        p.end()


class BestSheet(motion.Overlay):
    """The sheet (see the module's doc). `win` the shell (its `moves`, `goal_sheet`, `services.settings`), `page`
    Current's page (its list: the column), `link` the heading's icon (its own click toggles the sheet)."""
    shadow_name = "sheet"
    focus = True

    def __init__(self, win, page, link):
        super().__init__(page)
        self.win, self.page, self.dock = win, page, link       # (`dock`: what a click outside never counts: `_Away`)
        self.setObjectName("bestnextsheet")
        self.setAccessibleName(strings.BEST_NAME)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.ranked = None                                # density.Ranked, or None: nothing to rank (yet)
        self.counted = False                              # an answer came (None included): not *Counting…*
        self.view = view_of(self._settings())
        self.all_shown = False
        self.rows_ = []                                   # PickRow widgets, kept and reused
        self._rows_owed = False                           # a turn of the event loop will make more rows
        self._spring = None
        self.offset = 0.0
        self.opens = self.builds = 0
        self.close_button = self._button("bestnextclose", strings.BEST_CLOSE, strings.BEST_CLOSE_TIP,
                                         strings.BEST_CLOSE_NAME, lambda: self.close())
        self.views = {}
        for key in ("whole", "next"):
            b = self._button(f"bestnextview-{key}", strings.BEST_VIEWS[key], strings.BEST_VIEW_TIPS[key],
                             strings.BEST_VIEWS[key], lambda k=key: self.set_view(k))
            b.setCheckable(True)
            self.views[key] = b
        self.more = self._button("bestnextmore", strings.BEST_SHOW_ALL_NAME, strings.BEST_SHOW_ALL_TIP,
                                 strings.BEST_SHOW_ALL_NAME, self.show_all)
        self.more.hide()                                  # (shown by the ranks when there are more than 20)
        self.scroll = QScrollArea(self)
        self.scroll.setObjectName("bestnextscroll")
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.scroll.viewport().setAutoFillBackground(False)
        self.body = QWidget()
        self.body.setObjectName("bestnextbody")
        self.body.setAutoFillBackground(False)
        self.scroll.setWidget(self.body)
        self.scroll.setWidgetResizable(False)
        self.scroll.viewport().installEventFilter(self)
        self.shadow = shadow.Follower(self, self.shadow_name)
        self._away = _Away(self)
        page.installEventFilter(self)
        self._mark_view()
        self.hide()

    def _button(self, name, text, tip_, accessible, clicked):
        b = QToolButton(self)
        b.setObjectName(name)
        b.setText(text)
        b.setToolTip(tip_)
        if accessible:
            b.setAccessibleName(accessible)
        b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.clicked.connect(lambda _c=False: clicked())
        return b

    def _settings(self):
        settings = getattr(getattr(self.win, "services", None), "settings", None)
        try:
            return settings.get() if settings is not None else {}
        except Exception:
            return {}

    # --- the figures --------------------------------------------------------------------------------------------- #
    def set_ranked(self, ranked):
        """The provider's answer (on this thread): the rows follow now while open, else at the next open (`open`
        syncs)."""
        self.ranked, self.counted = ranked, True
        if self.isVisible():
            self._sync()

    def picks(self):
        if self.ranked is None:
            return ()
        return getattr(self.ranked, self.view)

    def set_view(self, key):
        """The switch: the other view's ranks, remembered (one key, only when it changed)."""
        self._mark_view(key)
        if key == self.view:
            return
        self.view = key
        settings = getattr(getattr(self.win, "services", None), "settings", None)
        if settings is not None:
            settings.set({VIEW_KEY: key})
        self._sync()

    def _mark_view(self, key=None):
        for k, b in self.views.items():
            b.blockSignals(True)
            b.setChecked(k == (key or self.view))
            b.blockSignals(False)

    def _sync(self):
        """The rows to the ranks: the first 20 (all after *Show all*), each kept widget given its pick; at most
        ROWS_AT_ONCE new widgets a turn of the event loop, the rest made in the turns after it."""
        picks = self.picks()
        shown = picks if self.all_shown else picks[:20]
        top = max((p.rate for p in picks if not p.short), default=0.0) or max((p.rate for p in picks), default=0.0)
        for _ in range(min(ROWS_AT_ONCE, len(shown) - len(self.rows_))):
            self.rows_.append(PickRow(self, self.body))
        ready = min(len(shown), len(self.rows_))
        if ready < len(shown) and not self._rows_owed:
            self._rows_owed = True
            QTimer.singleShot(0, lambda: None if sip.isdeleted(self) else self._more_rows())
        for i, r in enumerate(self.rows_):
            if i < ready:
                share = min(1.0, shown[i].rate / top) if top > 0 else 0.0
                r.set_pick(shown[i], i + 1, share)
                r.show()
            else:
                r.hide()
        rest = len(picks) - len(shown)
        self.more.setText(strings.BEST_SHOW_ALL.format(n=len(picks)))
        self.more.setAccessibleName(self.more.text())
        self.more.setVisible(rest > 0)
        self._lay_out(ready)
        self.builds += 1
        self.update()

    def _more_rows(self):
        self._rows_owed = False
        if self.isVisible():                              # (closed meanwhile: the next open syncs)
            self._sync()

    def show_all(self):
        self.all_shown = True
        self._sync()

    def _lay_out(self, n=None):
        f = _f()
        pad, h = round(SHEET["pad"] * f), round(ROW["h"] * f)
        width = self.scroll.viewport().width()
        n = sum(1 for r in self.rows_ if not r.isHidden()) if n is None else n
        for i, r in enumerate(self.rows_[:n]):
            r.setGeometry(pad, i * h, max(10, width - 2 * pad), h)
        self.body.resize(width, n * h + pad)

    # --- its place, opening and closing (Goal's sheet's) --------------------------------------------------------- #
    def rest_rect(self):
        lst = self.page.list
        g = lst.geometry()
        bottom = self.page.height()
        hh = max(1, round(SHEET["share"] * (bottom - g.top())))
        return QRect(g.left(), bottom - hh, g.width(), hh)

    def place(self):
        rest = self.rest_rect()
        self.setGeometry(rest.translated(0, round(self.offset)))
        f = _f()
        head, sub, pad = round(SHEET["head"] * f), round(ROW["sub"] * f), round(SHEET["pad"] * f)
        m = round(theme.SIZES["icon-button"] * f)
        self.close_button.setGeometry(rest.width() - pad - m + 6, (head - m) // 2 + 2, m, m)
        x = self.close_button.x() - 8
        for key in ("next", "whole"):
            b = self.views[key]
            w = b.sizeHint().width() + round(8 * f)
            x -= w
            b.setGeometry(x, (head - m) // 2 + 2, w, m)
        more_h = round(ROW["more"] * f) if self.more.isVisibleTo(self) else 0
        self.scroll.setGeometry(0, head + sub, rest.width(), max(0, rest.height() - head - sub - more_h))
        if more_h:
            w = self.more.sizeHint().width() + round(12 * f)
            self.more.setGeometry(pad, rest.height() - more_h, w, more_h - 4)

    def open(self):
        """Opened by the link: the rows brought up to date, then it rises on its spring — once."""
        if self.isVisible():
            return None
        self.opens += 1
        self.all_shown = False
        view = view_of(self._settings())
        if view != self.view:
            self.view = view
            self._mark_view()
        self.offset = float(theme.MOTION["buckets-rise"])
        self.place()
        self._sync()
        self.place()
        self.show()
        self.raise_()
        self.setFocus(Qt.FocusReason.PopupFocusReason)
        if self._spring is not None:
            self._spring.stop()
        self._spring = motion.clock().spring(self._rise, self.offset, 0.0, owner=self, **motion.preset("sheet"))
        return self._spring

    def _rise(self, v):
        self.offset = v
        rest = self.rest_rect()
        self.move(rest.left(), rest.top() + round(v))

    def toggle(self):
        if self.isVisible():
            self.close()
        else:
            self.open()

    def showEvent(self, event):
        super().showEvent(event)
        from PyQt6.QtWidgets import QApplication
        QApplication.instance().installEventFilter(self._away)

    def hideEvent(self, event):
        super().hideEvent(event)
        from PyQt6.QtWidgets import QApplication
        QApplication.instance().removeEventFilter(self._away)
        if self._spring is not None:
            self._spring.stop()
            self._spring = None
        self.offset = 0.0

    def eventFilter(self, obj, event):
        from PyQt6.QtCore import QEvent
        et = event.type()
        if obj is self.page and et == QEvent.Type.Hide and self.isVisible():
            self.close()                                 # Current left: the sheet goes with it
        elif obj is self.page and et in (QEvent.Type.Resize, QEvent.Type.Move) and self.isVisible():
            self.place()
        elif obj is self.scroll.viewport() and et == QEvent.Type.Resize:
            self._lay_out()
        return False

    def focusNextPrevChild(self, next_):
        """Tab goes round the switch, the rows' ↑, *Show all* and ✕, never out of the sheet while it is open."""
        from PyQt6.QtWidgets import QApplication
        ring = [self.views["whole"], self.views["next"]] + [r.up for r in self.rows_ if not r.isHidden()
                                                              and r.up.isEnabled()]
        ring += ([self.more] if self.more.isVisible() else []) + [self.close_button]
        now = QApplication.focusWidget()
        i = ring.index(now) if now in ring else (-1 if next_ else 0)
        target = ring[(i + (1 if next_ else -1)) % len(ring)]
        target.setFocus(Qt.FocusReason.TabFocusReason if next_ else Qt.FocusReason.BacktabFocusReason)
        if target.parent() in self.rows_:
            self.scroll.ensureWidgetVisible(target.parent())
        return True

    # --- ↑ ----------------------------------------------------------------------------------------------------------- #
    def to_top(self, pick):
        """↑: the sheet closes and the title's next part goes to the top of Current — Goal's sheet's *Move to the top*
        for a Goal title, its row's ⋯ *Up next* for a Current or Soon one (the writer's toast, Undo); the list then
        scrolls to it and washes it."""
        if pick is None or at_top(pick):
            return None
        self.close()
        moves = getattr(self.win, "moves", None)
        goal_sheet = getattr(self.win, "goal_sheet", None)
        if moves is None:
            return None
        # the ranks were counted on a worker: the title is looked up in the list as it is now (another move or a Done
        # since can have taken it out, or made it Up Next) — never a silent close, never stale ids moved
        base = moves.base()
        if pick.goal is not None:
            works = getattr(getattr(base, "goal", None), "works", None) or ()
            here = next((w for w in works if w.key == pick.goal.key), None)
        else:
            here = next((r for r in getattr(base, "rows", None) or () if r.key == pick.row.key), None)
        if here is None:
            return self._tell(strings.BEST_GONE.format(title=pick.title))
        if pick.goal is not None:
            return goal_sheet.bring_up(here, "top") if goal_sheet is not None else None
        if here is base.rows[0]:
            return self._tell(strings.BEST_AT_TOP.format(title=pick.title))
        if moves.refused() is not None:                  # (a store that can't be written: the bar says why)
            return None
        moves.menu_pick(here, "next")
        if goal_sheet is not None and here.episodes:
            goal_sheet.seek(here.episodes[0].id)
        return True

    def _tell(self, text):
        toasts = getattr(self.win, "toasts", None)
        if toasts is not None:
            toasts.show(text)
        return None

    # --- painting ---------------------------------------------------------------------------------------------- #
    def paintEvent(self, _event):
        f = _f()
        dpr = self.devicePixelRatioF() or 1.0
        p = QPainter(self)
        r = QRectF(self.rect())
        radius = theme.RADII["sheet"]
        style.paint_overlay(p, r, radius)
        path = QPainterPath()
        path.addRoundedRect(r, radius, radius)
        p.save()
        p.setClipPath(path)
        edge = max(1, round(dpr)) / dpr
        p.fillRect(QRectF(0, 0, r.width(), edge), frame._iris(0, r.width()))     # the iris top edge
        p.restore()
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        head, pad, sub = round(SHEET["head"] * f), round(SHEET["pad"] * f), round(ROW["sub"] * f)
        room = self.views["whole"].x() - pad - 12
        rows.TEXT.draw(p, pad, head / 2 + 2, strings.BEST_HEADING, "sheet-heading", max(10, room), rows.c("ink"),
                       dpr=dpr)
        line = strings.BEST_SUB[self.view]
        if not self.picks():
            line = strings.BEST_NOTHING if self.counted else strings.BEST_COUNTING
        rows.TEXT.draw(p, pad, head + sub / 2 - 4, line, "row-sub", max(10, round(r.width()) - 2 * pad),
                       rows.c("overlay-ink-dim"), dpr=dpr)
        p.end()

