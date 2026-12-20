"""Stats, cut from stone, in the window (STATS-CUT; BUILD-SPEC.md § 5): a display list of `app/stats_cut.py` baked into
a picture once a size, kept, and laid down at every paint. The Stats painters call the `paint_*` here; none draws a
bar itself.

- **A paint lays pictures down and does nothing else.** No shape is worked out and no QPixmap, QPainterPath or QColor
  is made in a paint that has its picture.
- **Bake once a size:** a picture's key is what it shows in device px — (piece, key, device width and height, scale,
  the known and coming-up px, dim, ground, the theme) — so a number that moves the join by less than a pixel bakes
  nothing. Kept LRU, `PICTURES`.
- **Tier 1** (what he's looking at; the interaction hierarchy, 2026-12-19): a resize or new figures never bake in the
  paint. The bar lays its old picture down (left-aligned, cut to the bar: breaks are measured from the left, so it is
  the same stone) and asks the queue; once the asks have settled (`SETTLE_MS`) a zero-timer bakes one picture a turn
  of the event loop and updates that bar's rect only. Only a piece never baked before is baked in its paint, at most
  `FIRST_PAINT` a turn; more wait for the queue (laying down the empty well meanwhile, never a flat bar).
- No QGraphicsEffect, blur, gradient or clip path; no worker thread. Pictures are at the device's scale: a scale
  change drops them all."""
from collections import OrderedDict

from PyQt6 import sip
from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QPainter, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import QApplication, QWidget

from app import stats_cut
from app.qt import style

TIER = 1                       # what he's looking at (the interaction hierarchy): baked between his presses' turns
PICTURES = 128                 # pictures kept (a 700 × 10 bar at 150 % is about 63 KB)
FIRST_PAINT = 4                # pieces never baked before that one turn bakes in its paints; the rest are queued
SETTLE_MS = 60                 # the queue waits this long after its last new ask (a resize's drag) before it bakes

_pictures = OrderedDict()      # picture key -> QPixmap
_latest = OrderedDict()        # a piece's identity -> the key of its newest picture (laid down while a new one bakes)
_queue = OrderedDict()         # identity -> (picture key, bake args, widget, the widget's rect to update)
_state = {"dpr": None, "spent": 0, "turn": False, "timer": None, "well": None, "bakes": 0}


# --- baking ---------------------------------------------------------------------------------------------------------- #
def _bake(ops, w, h, dpr, dw, dh, design=None):
    """`ops` (in a w × h box, or in `design`'s box scaled to it) -> a QPixmap dw × dh at `dpr`."""
    _state["bakes"] += 1
    pm = QPixmap(dw, dh)
    pm.setDevicePixelRatio(dpr)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    if design is not None and design != (w, h):
        p.scale(w / design[0], h / design[1])
    colours = style.colours()
    made = {}
    for op in ops:
        c = op[2]
        hexed = made.get(c)
        if hexed is None:
            hexed = made[c] = stats_cut.colour(c, colours)
        q = QColor(hexed)
        pts = QPolygonF([QPointF(x, y) for x, y in op[1]])
        if op[0] == "poly":
            q.setAlphaF(op[3])
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(q)
            p.drawPolygon(pts)
        else:
            q.setAlphaF(op[4])
            p.setPen(QPen(q, op[3]))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPolyline(pts)
    p.end()
    return pm


def _keep(key, ident, pm):
    _pictures[key] = pm
    _pictures.move_to_end(key)
    while len(_pictures) > PICTURES:
        _pictures.popitem(last=False)
    _latest[ident] = key
    _latest.move_to_end(ident)
    while len(_latest) > PICTURES * 2:
        _latest.popitem(last=False)


def _make(key, ident, job):
    fn, args, w, h, dpr, dw, dh, design = job
    pm = _bake(fn(*args), w, h, dpr, dw, dh, design)
    _keep(key, ident, pm)
    return pm


# --- the queue: one picture a turn, once the asks have settled --------------------------------------------------------- #
def _timer():
    t = _state["timer"]
    if t is None:
        t = _state["timer"] = QTimer(QApplication.instance())     # the app's: deleted on its own thread
        t.setSingleShot(True)              # single shots, never a repeating timer: it runs only while asks wait
        t.timeout.connect(_drain)
    return t


def _ask(ident, key, job, widget, rect):
    old = _queue.get(ident)
    _queue[ident] = (key, job, widget, rect)
    if old is None or old[0] != key:       # a new ask (re)starts the settle; a repaint asking the same again doesn't
        _timer().start(SETTLE_MS)


def _drain():
    """One picture this turn, then the next turn, until the queue is empty."""
    while _queue:
        ident, (key, job, widget, rect) = _queue.popitem(last=False)
        if key in _pictures:
            continue
        _make(key, ident, job)
        if widget is not None and not sip.isdeleted(widget):
            widget.update(rect)
        break
    if _queue:
        _timer().start(0)


def _spend():
    """One bake in a paint; `FIRST_PAINT` a turn of the event loop."""
    if not _state["turn"]:
        _state["turn"] = True
        QTimer.singleShot(0, _new_turn)
    _state["spent"] += 1


def _new_turn():
    _state["turn"] = False
    _state["spent"] = 0


def clear():
    """Drop every picture and ask (a scale change; the tests)."""
    _pictures.clear()
    _latest.clear()
    _queue.clear()
    _state["well"] = None
    if _state["timer"] is not None:
        _state["timer"].stop()


def baked():
    """How many pictures were baked since the process began (the tests and the probe read it)."""
    return _state["bakes"]


def waiting():
    return len(_queue)


# --- laying down --------------------------------------------------------------------------------------------------- #
def _dpr(p):
    dev = p.device()
    dpr = dev.devicePixelRatioF() if dev is not None else 1.0
    if dpr != _state["dpr"]:
        if _state["dpr"] is not None:
            clear()
        _state["dpr"] = dpr
    return dpr


def _well():
    c = _state["well"]
    if c is None or c[0] != style.current()[0]:
        c = _state["well"] = (style.current()[0], QColor(stats_cut.colour(stats_cut.WELL, style.colours())))
    return c[1]


def _lay(p, rect, ident, extra, fn, args, design=None, blank=False):
    """Lay `ident`'s picture for `rect` down: the one baked for this size, else its newest (cut to the rect) while the
    new one waits its turn, else bake it now if it never was (`FIRST_PAINT` a turn)."""
    w, h = rect.width(), rect.height()
    if not w > 0 or not h > 0:
        return
    dpr = _dpr(p)
    dw, dh = max(1, round(w * dpr)), max(1, round(h * dpr))
    key = ident + extra + (dw, dh, dpr, style.current()[0])
    pm = _pictures.get(key)
    if pm is not None:
        _pictures.move_to_end(key)
        p.drawPixmap(rect.topLeft(), pm)
        return
    old = _pictures.get(_latest.get(ident))
    job = (fn, args, w, h, dpr, dw, dh, design)
    if old is None and _state["spent"] < FIRST_PAINT:
        _spend()
        p.drawPixmap(rect.topLeft(), _make(key, ident, job))
        return
    dev = p.device()
    widget = dev if isinstance(dev, QWidget) else None
    _ask(ident, key, job, widget, p.transform().mapRect(rect).toAlignedRect())
    if old is not None:
        sw, sh = min(old.width(), dw), min(old.height(), dh)
        p.drawPixmap(QRectF(rect.x(), rect.y(), sw / dpr, sh / dpr), old, QRectF(0, 0, sw, sh))
    elif blank:
        p.fillRect(rect, _well())


def paint_stone_bar(p, rect, key, known, coming=0.0, dim=False, glint=True, ground=None):
    """A level's or a title's bar in `rect` (BUILD-SPEC § 4): `known` and `coming` are shares 0…1 of its width,
    rounded to whole device px before they enter the picture's key. `key` is the stone's identity (`"N4"`,
    `"title:" + store id`, `"mile:" + key`): never a display string or a row index."""
    rect = QRectF(rect)
    w = rect.width()
    if not w > 0 or not rect.height() > 0:
        return
    dw = max(1, round(w * _dpr(p)))
    known = max(0.0, min(1.0, known or 0.0))
    kpx = round(known * dw)
    mpx = max(kpx, round(min(1.0, known + max(0.0, coming or 0.0)) * dw))
    _lay(p, rect, ("bar", key, bool(dim), bool(glint), ground), (kpx, mpx),
         _hewn, (w, rect.height(), key, kpx / dw, (mpx - kpx) / dw, bool(dim), bool(glint), ground), blank=True)


def _hewn(w, h, key, known, coming, dim, glint, ground):
    return stats_cut.hewn(w, h, key, known, coming, dim=dim, glint=glint, ground=ground)


def paint_swatch(p, rect, kind):
    """A JLPT chip's swatch: 'k' known · 'c' coming up · 'n' the empty well; drawn at 16 × 10 and scaled to `rect`."""
    rect = QRectF(rect)
    _lay(p, rect, ("swatch", kind), (), _swatch, (kind,), design=stats_cut.SWATCH)


def _swatch(kind):
    return stats_cut.swatch(kind)[0]


def paint_columns(p, rect, shares, key):
    """A title's new words per episode, or a tile's months: one cut column a share (0…1 of the rect's height)."""
    rect = QRectF(rect)
    shares = tuple(round(max(0.0, min(1.0, s or 0.0)), 3) for s in shares)
    _lay(p, rect, ("columns", key), (shares,), stats_cut.columns, (rect.width(), rect.height(), shares, key))


def paint_groove(p, rect, key):
    """The hand-scored groove under a Stats question (Stats screens only), 5 px of `rect`'s top."""
    rect = QRectF(rect)
    _lay(p, rect, ("groove", key), (), stats_cut.groove, (rect.width(), key, rect.height()))


def paint_slab_edge(p, rect, key, radius=12):
    """A Stats slab's lit top edge, along `rect`'s top (Stats slabs only: Settings and the rest keep theirs)."""
    rect = QRectF(rect)
    _lay(p, rect, ("edge", key, radius), (), stats_cut.slab_edge, (rect.width(), key, radius))
