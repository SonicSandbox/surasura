"""Every painter the window makes is ended in the function that made it (STATS-CRASH, 2026-12-20).

What a wrong answer costs a learner: the window crashes (0xC0000005) the first time they open Stats. A paint that leaves
its `QPainter` to its Python wrapper's death keeps that painter open for as long as anything else holds the paint's
frame — the window's held watcher reading the window's stack (`app/services/held.py`), a traceback, a profiler — and
the painter then dies on that other thread: its `~QPainter` ends the window's shared paint engine under another
widget's paint (Qt's raster engine loses its state: the crash is in `penChanged` / `brushChanged` / `drawPolygon`).
An `end()` in the paint itself ends it on the window's thread, at once, whoever holds the frame afterwards.

The check reads the source (AST, never imports it): every `name = QPainter(...)` in a function under app/ and the
modules is ended — `name.end()` in that function, every `return` after the painter coming right after an `end()` of
it — or ended in a `finally`, or is a `with QPainter(...) as name:`. A painter made and used in one statement
(`QPainter(self).drawPixmap(...)`) dies in that statement on the window's thread: no hazard, not checked.
And one runtime check, on the Stats charts that crashed: their paint's frame kept alive past the paint holds no open
painter.
"""
import ast
import os
import sys
import textwrap

from tests.flake_lints import ROOT, _parse, _text, app_files

_NESTED = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)

# "file:Class.function" -> why it is not ended yet. An entry no longer needed fails too (the stale check below).
ALLOWED = {
    "app/qt/stats_media.py:EpisodeBars.paintEvent": "its file is being changed on another branch (STATS-BUILD): "
                                                   "the two `p.end()` (before the empty-values return and at the "
                                                   "end) go in with that change, and this entry goes",
}


def _own(node):
    """Every node of `node`'s own body (a function, lambda or class inside it is its own scope: left out)."""
    for child in ast.iter_child_nodes(node):
        if isinstance(child, _NESTED):
            continue
        yield child
        yield from _own(child)


def _is_end(node, name):
    return (isinstance(node, ast.Expr) and isinstance(node.value, ast.Call) and not node.value.args
            and isinstance(node.value.func, ast.Attribute) and node.value.func.attr == "end"
            and isinstance(node.value.func.value, ast.Name) and node.value.func.value.id == name)


def _ends_it(stmt, name):
    """A statement that ends the painter on every way through it: `name.end()`, or a `try` whose finally does."""
    return _is_end(stmt, name) or (isinstance(stmt, ast.Try) and any(_is_end(s, name) for s in stmt.finalbody))


def _blocks(fn):
    """Every statement list of the function's own body (bodies, else-branches, handlers, finally-blocks)."""
    yield fn.body
    for node in _own(fn):
        for field in ("body", "orelse", "finalbody"):
            block = getattr(node, field, None)
            if isinstance(block, list) and block and isinstance(block[0], ast.stmt):
                yield block


def _painter(stmt):
    """The name a `name = QPainter(...)` statement makes, else None."""
    if (isinstance(stmt, ast.Assign) and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name)
            and isinstance(stmt.value, ast.Call) and isinstance(stmt.value.func, ast.Name)
            and stmt.value.func.id == "QPainter"):
        return stmt.targets[0].id
    return None


def _why_open(fn, block, i, name):
    """Why the painter `block[i]` makes is left open on some way out of `fn`, else None. Its own way through: an end
    of it later in its own block (before the name makes another), or a `finally` round it; and every `return` on that
    way must come right after an end of it."""
    made = block[i]
    guarded = [(t.lineno, t.end_lineno) for t in _own(fn) if isinstance(t, ast.Try) and _ends_it(t, name)]
    if any(a <= made.lineno <= b for a, b in guarded):
        return None                                      # a finally round it: every way out
    through = None
    for s in block[i + 1:]:
        if _painter(s) == name:
            break
        if _ends_it(s, name):
            through = s
            break
    if through is None:
        ended = any(_is_end(s, name) for b in _blocks(fn) for s in b)
        return f"`{name}` is {'not ended on its way through' if ended else 'never ended'}"
    for b in _blocks(fn):
        for k, s in enumerate(b):
            if (isinstance(s, ast.Return) and made.lineno < s.lineno < through.lineno
                    and not (k and _is_end(b[k - 1], name))):
                return f"the return at line {s.lineno} leaves `{name}` open"
    return None


def open_painters(root=ROOT, files=None):
    """[(file, function, line, why)] for every painter made into a name and not ended on every way out."""
    out = []
    for path in app_files(root) if files is None else files:
        if "QPainter(" not in _text(root, path):
            continue
        tree = _parse(root, path)
        owner = {child: node.name for node in ast.walk(tree) if isinstance(node, ast.ClassDef)
                 for child in node.body}
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            where = f"{owner[fn]}.{fn.name}" if fn in owner else fn.name
            for block in _blocks(fn):
                for i, stmt in enumerate(block):
                    name = _painter(stmt)
                    why = name and _why_open(fn, block, i, name)
                    if why:
                        out.append((path, where, stmt.lineno, why))
    return out


def _message(found):
    return "a painter left to its wrapper's death (end it in the paint, before every return):\n" + "\n".join(
        f"  {path}:{line} {fn}: {why}" for path, fn, line, why in found)


# --- this tree ------------------------------------------------------------------------------------------------------ #
def test_every_painter_in_the_app_is_ended_where_it_was_made_on_every_way_out():
    found = [f for f in open_painters() if f"{f[0]}:{f[1]}" not in ALLOWED]
    assert found == [], _message(found)


def test_every_allowed_painter_is_still_open_and_says_why():
    # why: a fixed place keeps no entry (it would let a new open painter there pass); a file this checkout hasn't (a
    # private module on GitHub's public checkout) is no stale entry
    still = {f"{path}:{where}" for path, where, _line, _why in open_painters()}
    stale = [k for k in ALLOWED if k not in still and os.path.exists(os.path.join(ROOT, k.split(":")[0]))]
    assert stale == [], f"no longer open, take them out of ALLOWED: {stale}"
    assert all(len(why.split()) >= 6 for why in ALLOWED.values())


# --- a planted mistake each ----------------------------------------------------------------------------------------- #
PLANTED = '''
from PyQt6.QtGui import QPainter

class Chart:
    def never_ended(self, _e):          # the Stats chart's shape: left to the wrapper
        p = QPainter(self)
        p.drawLine(0, 0, 1, 1)

    def early_return(self, _e):         # ended at the bottom, but not on the way out above it
        p = QPainter(self)
        if not self.months:
            return
        p.end()

    def ended_twice(self, _e):          # fine: an end before the return, and at the bottom
        p = QPainter(self)
        if not self.months:
            p.end()
            return
        p.end()

    def in_finally(self, _e):           # fine
        p = QPainter(self)
        try:
            if not self.months:
                return
        finally:
            p.end()

    def as_context(self, _e):           # fine: `with` ends it
        with QPainter(self) as p:
            p.drawLine(0, 0, 1, 1)

    def one_statement(self, _e):        # fine: dies in its statement, on this thread
        QPainter(self).drawLine(0, 0, 1, 1)

    def branch(self, _e):               # fine: made and ended in its branch
        if self.hasFocus():
            q = QPainter(self)
            q.drawLine(0, 0, 1, 1)
            q.end()

    def nested_return(self, _e):        # a nested function's return is its own: only the outer's count
        p = QPainter(self)
        def inner():
            return 1
        inner()
        p.end()

    def ended_only_early(self, _e):     # ended on the early way out only: the paint's own end leaves it open
        p = QPainter(self)
        if not self.months:
            p.end()
            return
        p.drawLine(0, 0, 1, 1)

    def ended_only_on_error(self, _e):  # ended only when the paint fails
        p = QPainter(self)
        try:
            p.drawLine(0, 0, 1, 1)
        except RuntimeError:
            p.end()

    def made_again(self, _e):           # the first is ended; the second, under the same name, never is
        p = QPainter(self)
        p.end()
        p = QPainter(self)
        p.drawLine(0, 0, 1, 1)

    def made_in_try(self, _e):          # fine: a finally round it
        try:
            p = QPainter(self)
            if not self.months:
                return
        finally:
            p.end()

    def first_left_open(self, _e):      # the second is ended; the first, under the same name, never is
        p = QPainter(self)
        p.drawLine(0, 0, 1, 1)
        p = QPainter(self)
        p.end()

    def ended_then_returns(self, _e):   # fine: once ended, a return is no hazard
        p = QPainter(self)
        p.end()
        if not self.months:
            return
        self.update()
'''


def test_the_check_finds_a_painter_never_ended_and_one_an_early_return_leaves_open(tmp_path):
    rel = "app/qt/planted_paint.py"
    path = tmp_path / "app" / "qt" / "planted_paint.py"
    path.parent.mkdir(parents=True)
    path.write_text(textwrap.dedent(PLANTED), encoding="utf-8")
    found = open_painters(str(tmp_path), [rel])
    assert [(fn, why) for _path, fn, _line, why in found] == [
        ("Chart.never_ended", "`p` is never ended"),
        ("Chart.early_return", "the return at line 12 leaves `p` open"),
        ("Chart.ended_only_early", "`p` is not ended on its way through"),
        ("Chart.ended_only_on_error", "`p` is not ended on its way through"),
        ("Chart.made_again", "`p` is not ended on its way through"),
        ("Chart.first_left_open", "`p` is not ended on its way through"),
    ]


# --- the Stats charts, run ------------------------------------------------------------------------------------------ #
def test_a_stats_charts_paint_frame_kept_past_the_paint_holds_no_open_painter(qapp):
    # why: the crash's own shape — something else keeps the paint's frame (as the held watcher's look does), so the
    # painter lives on past the paint; ended in the paint, it is closed whoever lets the frame go later, and on whatever
    # thread. Both ways out of each paint: with months (the line, the bars) and with none (the early return).
    from PyQt6.QtGui import QPainter
    from app.qt.stats_figures import MonthBars
    from app.qt.stats_page import KnownChart

    months = [["2026-10", 1100], ["2026-11", 1180], ["2026-12", 1234]]
    widgets = []
    for filled in (True, False):
        chart = KnownChart()
        chart.set_data(months if filled else [], [["2026-11", 1000]] if filled else [],
                       [["2026-11", 10.0], ["2026-12", 2.5]] if filled else None)
        bars = MonthBars(lambda m, v: f"{m}: {v}")
        bars.set_months(months if filled else [])
        widgets += [chart, bars]
    kept, shots = [], []

    def keep(frame, event, _arg):
        if event == "return" and frame.f_code.co_name == "paintEvent":
            kept.append(frame)
    was = sys.getprofile()                               # (a profiler already set is put back)
    for w in widgets:
        w.resize(640, 220)
        sys.setprofile(keep)
        try:
            shots.append(w.grab())                       # (kept until the end: a painter left open draws on it)
        finally:
            sys.setprofile(was)
    painters = [v for f in kept for v in f.f_locals.values() if isinstance(v, QPainter)]
    still_open = [p for p in painters if p.isActive()]
    for p in still_open:                                  # (a red run ends them here, while their picture lives)
        p.end()
    names = sorted({f.f_code.co_filename.replace(os.sep, "/").rsplit("/", 1)[-1] for f in kept})
    kept.clear()
    assert len(painters) == len(widgets) and names == ["stats_figures.py", "stats_page.py"]
    assert still_open == [], f"{len(still_open)} of {len(painters)} paints left their painter open"
