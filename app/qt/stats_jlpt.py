"""The Stats page's JLPT section (YARDSTICK, 3.0.30; TheForge tracks/window/work/yardstick/SPEC.md § 2.1–2.2, look.html
§ B–C): the tile's five bars again as the level switch, then two views — **Words**, the level's word grid (lit =
known · ringed = in your library, not known yet, the study order's first meeting first · dim = not in your library),
filter chips with their counts, the words Surasura can't count yet in the fold; **〜 Grammar**, the grammar points the
last Generate found in your content (`results/grammar_ja.json`, `jlpt.grammar_now`): waiting ones ranked by the
lines each unlocks (your Known sentences that hold it), each with a line of your own and the grammar marked in it;
Met (watched or finished content, and points you marked) and the rest folded. ✓ *I know this* writes through
`grammar_marks` (the toast's Undo takes it back); nothing else here writes.

The tile's figures come with the page's read (`stats.jlpt_levels`); the grid and the grammar are read when the section
opens, on a worker (`_detail`). Japanese only: the page never shows this section for another language."""
import os
from collections import Counter

from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QFontMetrics, QPainter, QPen
from PyQt6.QtWidgets import QButtonGroup, QHBoxLayout, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from app import scrub, theme
from app.qt import bridge, rows, strings
from app.qt import stats_parts as parts
from app.qt.stats_board import LevelBars, jlpt_headline

SHOWN = 120                     # grid cells drawn before *n more*; each press shows this many more (look.html § B)
GRAMMAR_SHOWN = 12              # waiting grammar rows before *n more*


def _detail(language, settings):
    """(A worker.) What the open section draws: the library's JLPT read (`jlpt.read`: counts and the known tests), the
    study order's first files, the last Generate's grammar table and the grammar points marked known."""
    from app import jlpt
    from app.path_utils import get_user_file
    from app.services import grammar_marks
    got = jlpt.read(language, settings)
    first = jlpt.first_files(language) if got is not None else {}
    # the table, folded here at once when the last Generate's lines are newer than it (option D: its background
    # step hasn't run yet) — read only, on this worker
    grammar = jlpt.grammar_now(settings or {}, get_user_file("results")) if language == "ja" else None
    return {"read": got, "first": first, "grammar": grammar,
            "known_points": set(grammar_marks.known(language))}


def mark_span(text, pattern):
    """(start, end) of the grammar in `text`, found at render (the table keeps the line, not its token places): each
    piece of `pattern` between 〜 (its first reading: 〜ことにする, the part before a ／ or a bracket) found in order
    by its longest leading part of two characters or more (ことにした holds ことにし); None when a piece isn't found."""
    plain = pattern.split("／")[0].split("/")[0].split("（")[0].split("(")[0]
    pieces = [piece.strip(" ・") for piece in plain.split("〜") if piece.strip(" ・")]
    at, start, end = 0, None, None
    for piece in pieces:
        found = None
        for size in range(len(piece), 1 if len(piece) > 1 else 0, -1):
            i = text.find(piece[:size], at)
            if i >= 0:
                found = (i, i + size)
                rest, after = piece[size:], text[i + size:i + size + 1]
                # a verb said in another form: its stem's kana is the mark's too — する / くる's (ことにし|た), a
                # godan ending's (てしまっ|た); never after a lone る (an ichidan stem ends before it: てみ|た)
                if after and "\u3041" <= after <= "\u3096" and (len(rest) == 2 and rest in ("する", "くる")
                                                                 or len(rest) == 1 and rest in "うくぐすつぬぶむ"):
                    found = (i, i + size + 1)
                break
        if found is None:
            return None
        start = found[0] if start is None else start
        at = end = found[1]
    return (start, end) if start is not None else None


class WordGrid(QWidget):
    """A level's words as cells in rows (look.html § B): known lit (the accent's wash), in your library ringed, the
    rest dim. Shapes and words only; a cell's tooltip says its reading and its uses."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cells = []
        self.places = []
        self.setMouseTracking(True)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

    def set_cells(self, cells):
        cells = list(cells)
        if cells != self.cells:
            self.cells = cells
            self._place(self.width())
            self.update()

    def _place(self, width):
        metrics = QFontMetrics(self.font())
        pad, gap, high = parts.px(10), parts.px(6), metrics.height() + parts.px(10)
        x = y = 0
        self.places = []
        for cell in self.cells:
            w = metrics.horizontalAdvance(cell.word) + 2 * pad
            if x and x + w > width:
                x, y = 0, y + high + gap
            self.places.append(QRectF(x, y, w, high))
            x += w + gap
        self.setFixedHeight(int(y + high) + 1 if self.cells else 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            self._place(event.size().width())

    def cell_at(self, pos):
        for cell, r in zip(self.cells, self.places):
            if r.contains(QPointF(pos)):
                return cell
        return None

    def mouseMoveEvent(self, event):
        cell = self.cell_at(event.position())
        tip = ""
        if cell is not None:
            state = strings.JLPT_CELL_STATE.get(cell.state, "")
            if isinstance(state, tuple):
                state = parts.plural(state, cell.uses).format(n=parts.n(cell.uses))
            tip = strings.JLPT_CELL_TIP.format(word=cell.word, reading=cell.reading, state=state)
        if self.toolTip() != tip:
            self.setToolTip(tip)
        super().mouseMoveEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        radius = parts.px(6)
        for cell, r in zip(self.cells, self.places):
            r = r.adjusted(0.5, 0.5, -0.5, -0.5)
            if cell.state == "known":
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(rows.c("accent-wash"))
                ink = rows.c("ink")
            elif cell.state == "waiting":
                p.setPen(QPen(rows.c("accent"), 1))
                p.setBrush(Qt.BrushStyle.NoBrush)
                ink = rows.c("ink")
            else:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(Qt.BrushStyle.NoBrush)
                ink = rows.c("ink-faint")
            p.drawRoundedRect(r, radius, radius)
            p.setPen(ink)
            p.drawText(r, int(Qt.AlignmentFlag.AlignCenter), scrub.shown(cell.word))
        p.end()


class GrammarRow(QWidget):
    """One waiting grammar point (look.html § C): its pattern, level and meaning, *unlocks n lines · m titles*, a line
    of your own with the grammar marked, ✓ *I know this* at its right (`known(point id)`)."""

    known = pyqtSignal(str)

    def __init__(self, point, row, parent=None):
        super().__init__(parent)
        self.point_id = point.id
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(parts.px(12))
        text = QVBoxLayout()
        text.setSpacing(parts.px(2))
        head = QHBoxLayout()
        head.setSpacing(parts.px(10))
        self.pattern = parts.label(point.pattern + (" ≈" if point.plain else ""), "settingsquestion", self)
        if point.plain:
            self.pattern.setToolTip(strings.JLPT_PLAIN_TIP)
        head.addWidget(self.pattern)
        head.addWidget(parts.label(point.level, "statsdim", self))
        head.addWidget(parts.label(point.meaning, "statsfig", self), 1)
        unlocks = parts.label(parts.plural(strings.JLPT_UNLOCKS, row["clear"]).format(
            clear=parts.n(row["clear"]), files=parts.n(row["files"])), "settingsstate", self)
        unlocks.setToolTip(strings.JLPT_UNLOCKS_TIP)
        head.addWidget(unlocks)
        text.addLayout(head)
        self.example = parts.label("", "statsfig", self, wrap=True)
        self.example.setTextFormat(Qt.TextFormat.RichText)
        ex = row.get("example")
        if ex:
            line = ex[2]
            span = mark_span(line, point.pattern)
            from html import escape
            amber = theme.STATUS["warn"]                  # the new-thing-in-a-line mark's amber (ruled 12-15)
            shown = escape(line) if span is None else (
                escape(line[:span[0]]) + f'<span style="color:{amber}; text-decoration: underline;">'
                + escape(line[span[0]:span[1]]) + "</span>" + escape(line[span[1]:]))
            title = os.path.splitext(os.path.basename(ex[0] or ""))[0]
            self.example.setText(strings.JLPT_EXAMPLE_LINE.format(line=shown, faint=rows.c("ink-faint").name(),
                                                                   title=escape(title)))
        parts.show(self.example, ex)
        text.addWidget(self.example)
        box.addLayout(text, 1)
        self.know = QPushButton(strings.JLPT_KNOW, self)
        self.know.setProperty("kind", "statschip")
        self.know.setToolTip(strings.JLPT_KNOW_TIP)
        self.know.setAccessibleName(strings.JLPT_KNOW_TIP.split("\n")[0] + ": " + point.pattern)
        self.know.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.know.setCursor(Qt.CursorShape.PointingHandCursor)
        self.know.clicked.connect(lambda _c=False: self.known.emit(self.point_id))
        box.addWidget(self.know, 0, Qt.AlignmentFlag.AlignTop)


def grammar_groups(table, known_points):
    """(waiting [(Point, row)], met [Point], basics [(Point, row)], absent count) from the grammar table: waiting =
    a point with a line in the counted files, not met nor marked, not a basic — ranked by its clear lines (the lines it
    unlocks), then the study order's first meeting (sooner first); met = met in set-aside content or marked known;
    absent = a point found at build with no line here and not met. Pure."""
    from app import jlpt
    every = {point.id: point for point in jlpt.points()}
    met_ids = set(table.get("met") or ()) | set(known_points or ())
    waiting, basics, seen = [], [], set()
    for row in table.get("points") or ():
        point = every.get(row.get("id"))
        if point is None:
            continue
        seen.add(point.id)
        if point.id in met_ids:
            continue
        (basics if row.get("basic") else waiting).append((point, row))
    waiting.sort(key=lambda pr: (-(pr[1].get("clear") or 0), pr[1].get("first") if pr[1].get("first") is not None
                                 else 1 << 30, pr[0].index))
    met = [every[i] for i in sorted(met_ids) if i in every]
    absent = sum(1 for point in every.values() if point.found and point.id not in seen and point.id not in met_ids)
    return waiting, met, basics, absent


class JlptSection(parts.Slab):
    """*How much of N3 do you know?* — the level switch, Words | 〜 Grammar (see the module's docstring)."""

    def __init__(self, tint, parent=None):
        super().__init__("jlpt", tint, parent)
        self.page = None                                  # the Stats page (set by it: the language, the shell)
        self.figures = {}
        self.levels = []
        self.level = None
        self.view = "words"
        self.filter = None
        self.limit = SHOWN
        self.grammar_limit = GRAMMAR_SHOWN
        self.detail = None
        self.asked = 0
        self.views = QButtonGroup(self)
        self.view_buttons = {}
        for key, words in strings.JLPT_VIEWS:
            b = QPushButton(words, self.head)
            b.setProperty("kind", "statschip")
            b.setCheckable(True)
            b.setToolTip(strings.JLPT_VIEW_TIP[key])
            b.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _c=False, k=key: self.set_view(k))
            self.views.addButton(b)
            self.aside.addWidget(b)
            self.view_buttons[key] = b
        self.view_buttons["words"].setChecked(True)
        # Words
        self.words = QWidget(self.inner)
        wbox = QVBoxLayout(self.words)
        wbox.setContentsMargins(0, 0, 0, 0)
        wbox.setSpacing(parts.px(14))
        self.bars = LevelBars(self.words, pressable=True)
        self.bars.picked.connect(self.set_level)
        wbox.addWidget(self.bars)
        self.chips = parts.Chips(self.words)
        self.chips.picked.connect(self._filtered)
        wbox.addWidget(self.chips)
        self.state = parts.label("", "settingsstate", self.words, wrap=True)
        wbox.addWidget(self.state)
        self.grid = WordGrid(self.words)
        wbox.addWidget(self.grid)
        self.more_words = parts.Link("", "settingsstate", self.words)
        self.more_words.setToolTip(strings.JLPT_MORE_TIP)
        self.more_words.pressed.connect(self._more)
        wbox.addWidget(self.more_words)
        self.body.addWidget(self.words)
        # 〜 Grammar
        self.grammar = QWidget(self.inner)
        gbox = QVBoxLayout(self.grammar)
        gbox.setContentsMargins(0, 0, 0, 0)
        gbox.setSpacing(parts.px(14))
        self.g_state = parts.label("", "settingsstate", self.grammar, wrap=True)
        gbox.addWidget(self.g_state)
        self.g_head = parts.label("", "statsdim", self.grammar)
        gbox.addWidget(self.g_head)
        self.g_rows = QVBoxLayout()
        self.g_rows.setSpacing(parts.px(16))
        gbox.addLayout(self.g_rows)
        self.more_grammar = parts.Link("", "settingsstate", self.grammar)
        self.more_grammar.pressed.connect(self._more_grammar)
        gbox.addWidget(self.more_grammar)
        self.g_folds = {}
        for key, words, tip in (("met", strings.JLPT_MET, strings.JLPT_MET_TIP),
                                ("basics", strings.JLPT_BASICS, strings.JLPT_BASICS_TIP),
                                ("absent", strings.JLPT_ABSENT_GRAMMAR, "")):
            link = parts.Link("", "settingsstate", self.grammar)
            link.setToolTip(tip)
            body = parts.label("", "statsfig", self.grammar, wrap=True)
            body.setVisible(False)
            link.pressed.connect(lambda body=body: body.setVisible(not body.isVisible()))
            gbox.addWidget(link)
            gbox.addWidget(body)
            self.g_folds[key] = (words, link, body)
        self.body.addWidget(self.grammar)
        self.grammar.setVisible(False)
        self.apart = parts.label("", "statsfig", self.fold, wrap=True)
        self.apart.setToolTip(strings.JLPT_APART_TIP)
        self.fold_box.addWidget(self.apart)
        self.row_widgets = []

    # --- the figures ------------------------------------------------------------------------------------------ #
    def answer(self):
        head = jlpt_headline(self.levels)
        return strings.STATS_ANSWER["jlpt"].format(level=head[0][0], pct=int(head[1] * 100)) if head else ""

    def show_figures(self, figures):
        self.figures = figures
        self.levels = [tuple(level) for level in (figures.get("jlpt") or [])]
        head = jlpt_headline(self.levels)
        if self.level is None and head:
            self.level = head[0][0]
        self.bars.set_levels(self.levels, self.level)
        self._question()
        if self.isVisible():
            self.load()

    def showEvent(self, event):
        super().showEvent(event)
        self.load()

    def load(self):
        """The grid's and the grammar's read, on a worker (each open, and each read of the page while open)."""
        if self.page is None or self.page.language != "ja":
            return
        from app.qt.stats_page import _settings
        self.asked += 1
        asked, language = self.asked, self.page.language
        if self.detail is not None and self.detail.get("language") != language:
            self.detail = None                            # never another language's grid under this one's read
        if self.detail is None:
            parts.set_text(self.state, strings.JLPT_READING)
        bridge.run_in_worker(_detail, language, _settings(self.page.shell),
                             then=lambda got: self._landed(asked, language, got),
                             failed=lambda info: self._landed(asked, language, None))

    def _landed(self, asked, language, got):
        from PyQt6 import sip
        if sip.isdeleted(self) or asked != self.asked or self.page is None or language != self.page.language:
            return
        if got is None:                                   # a failed read keeps what is drawn (or shows nothing)
            got = self.detail if self.detail is not None else {"read": None, "grammar": None}
        got["language"] = language
        self.detail = got
        self._draw()

    def set_level(self, level):
        if level != self.level:
            self.level, self.limit = level, SHOWN
            self.bars.set_levels(self.levels, level)
            self._question()
            self._draw()

    def set_view(self, view):
        self.view = view
        self.view_buttons[view].setChecked(True)
        parts.show(self.words, view == "words")
        parts.show(self.grammar, view == "grammar")
        self._question()
        self._draw()

    def _question(self):
        words = strings.JLPT_GRAMMAR_QUESTION if self.view == "grammar" else \
            strings.STATS_QUESTIONS["jlpt"].format(level=self.level or "N5")
        parts.set_text(self.question, words)

    def _filtered(self, key):
        self.filter, self.limit = key, SHOWN
        self._draw_words()

    def _more(self):
        self.limit += SHOWN
        self._draw_words()

    def _more_grammar(self):
        self.grammar_limit += GRAMMAR_SHOWN
        self._draw_grammar()

    def _draw(self):
        if self.view == "words":
            self._draw_words()
        else:
            self._draw_grammar()

    def _draw_words(self):
        from app import jlpt
        got = (self.detail or {}).get("read")
        if got is None or self.level is None:
            self.grid.set_cells([])
            parts.show(self.more_words, False)
            self.set_fold(0)
            if self.detail is not None:
                parts.set_text(self.state, "")
            return
        parts.set_text(self.state, "")
        cells, apart = jlpt.cells(self.level, got.counts, got.known, got.aside, self.detail.get("first"))
        counts = Counter(c.state for c in cells)         # one pass a draw (the chips' four counts)
        counts["absent"] += counts["aside"]
        self.chips.set_chips([(key, f"{words}  {parts.n(counts[key])}",
                               strings.JLPT_FILTER_TIP.format(what=strings.JLPT_FILTER_WHAT[key]))
                              for key, words in strings.JLPT_FILTERS], self.filter)
        shown = [c for c in cells if self.filter is None or c.state == self.filter
                 or (self.filter == "absent" and c.state == "aside")]
        self.grid.set_cells(shown[:self.limit])
        rest = len(shown) - self.limit
        parts.set_text(self.more_words, strings.JLPT_MORE.format(n=parts.n(rest)) if rest > 0 else "")
        parts.show(self.more_words, rest > 0)
        self.set_fold(len(apart), parts.plural(strings.JLPT_APART, len(apart)).format(n=parts.n(len(apart))))
        parts.set_text(self.apart, " · ".join(f"{w.word}（{w.reading}）" for w in apart))

    def _draw_grammar(self):
        for w in self.row_widgets:
            self.g_rows.removeWidget(w)
            w.hide()
            w.deleteLater()
        self.row_widgets = []
        self.set_fold(0)
        table = (self.detail or {}).get("grammar")
        if self.detail is None or not table:
            parts.set_text(self.g_state, strings.JLPT_READING if self.detail is None else strings.JLPT_NO_GENERATE)
            parts.show(self.g_state, True)
            for w in (self.g_head, self.more_grammar):
                parts.show(w, False)
            for _words, link, body in self.g_folds.values():
                parts.show(link, False)
                body.setVisible(False)
            return
        waiting, met, basics, absent = grammar_groups(table, self.detail.get("known_points"))
        unread = table.get("unread") or 0
        parts.set_text(self.g_state, strings.JLPT_UNREAD.format(n=parts.n(unread)) if unread else "")
        parts.show(self.g_state, unread)
        parts.set_text(self.g_head, f"{strings.JLPT_WAITING_HEAD}  {parts.n(len(waiting))}")
        parts.show(self.g_head, True)
        for point, row in waiting[:self.grammar_limit]:
            w = GrammarRow(point, row, self.grammar)
            w.known.connect(self._know)
            self.g_rows.addWidget(w)
            self.row_widgets.append(w)
        rest = len(waiting) - self.grammar_limit
        parts.set_text(self.more_grammar, strings.JLPT_MORE.format(n=parts.n(rest)) if rest > 0 else "")
        parts.show(self.more_grammar, rest > 0)
        for key, items in (("met", [p.pattern for p in met]), ("basics", [p.pattern for p, _r in basics]),
                           ("absent", None)):
            words, link, body = self.g_folds[key]
            count = absent if key == "absent" else len(items)
            parts.set_text(link, f"{words}  {parts.n(count)}  ›" if items else f"{words}  {parts.n(count)}")
            parts.show(link, count)
            parts.set_text(body, " · ".join(items or ()))
            if not items:
                body.setVisible(False)

    def _know(self, point_id):
        """✓ I know this: the point written known (`grammar_marks`, on a worker), the toast's Undo takes it back."""
        if self.page is None:
            return
        from app import jlpt
        from app.services import grammar_marks
        language = self.page.language
        pattern = next((p.pattern for p in jlpt.points() if p.id == point_id), point_id)
        if self.detail is not None:                       # at once: the row moves to Met (the write follows)
            self.detail["known_points"] = set(self.detail.get("known_points") or ()) | {point_id}
            self._draw_grammar()

        def done(result):
            if result is None or not getattr(result, "done", False) or getattr(result, "error", None):
                self.load()                               # the write failed: what the file says
                return
            self.load()                                   # what the file now says (a read begun before the write)
            toasts = getattr(self.page.shell, "toasts", None)
            if toasts is not None:
                toasts.show(strings.JLPT_KNOWN_TOAST.format(pattern=pattern),
                            undo=lambda: self._undo(language, result.undo_id))

        bridge.run_in_worker(grammar_marks.apply, language, [point_id], then=done,
                             failed=lambda _info: self.load())

    def _undo(self, language, undo_id):
        from app.services import grammar_marks
        bridge.run_in_worker(grammar_marks.undo, language, undo_id, then=lambda _r: self.load(),
                             failed=lambda _info: self.load())
