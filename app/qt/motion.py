"""The motion (M2.1; the window's spec 05 §5.3–5.5, §5.10, §5.11, A4 *Motion*): one clock, the mock's curve and
tokens, the overlay animator, the spinner, and reduced motion.

- **One clock** (`clock()`): everything that moves in the window moves on it — no `QPropertyAnimation`, no
  `QVariantAnimation`, no `QTimeLine`, no view timer driving a look (a test reads `app/qt/`). Its one precise timer runs
  only while something moves: with nothing moving there are no wake-ups. Every animation in a frame reads the same frame
  time. The clock records each frame's lateness and work (`clock().stats`), which the HUD reports.
- **The curve and the tokens** come from `app/theme.py` only: `EASE` (cubic-bezier(.2, .7, .3, 1), built here as Qt's
  `BezierSpline`), `FAST` 120 ms, `SLOW` 260 ms and the named durations in `MOTION`.
- **Overlays animate when they open, never on a refresh** (R4b-5, the mock's `.steady`): `open_overlay(widget, how)`
  moves a snapshot of the overlay with painted opacity (no scale, no `QGraphicsEffect`: 05 §5.3), then shows the overlay.
- **The spinner** (`Spinner`) is on the clock only while it runs, is shown and its window isn't minimised.
- **The freeze switch** (`app/qt/freeze.py`, tests and captures) jumps every animation to its end and leaves spinners
  still. **Reduced motion** (`app_motion`: Follow Windows · Full · Reduced, the user's; 05 §5.10) is separate: a move
  jumps, a fade is kept but no longer than `FAST`, a spinner is a static mark — live, mid-motion too (M4.1: a running
  move lands, a running fade ends within `FAST`, a loop stops; back to Full nothing restarts). Direct manipulation is
  not motion: auto-scroll during a drag and the ghost under the hand go on. *Follow* reads Windows' *Show animations*
  (`SPI_GETCLIENTAREAANIMATION`) at start and again each time the app comes back to the front (the switch lives in
  Windows' Settings, so the app is behind when it changes): Qt 6.11 can't see it (05 §5.11). No native event filter
  listens for it — one saw every Windows message, in Python, under Python's lock (A4 P-gil). Off Windows it answers
  "animations on".
- **Springs** (W3.1a §3; `clock().spring(...)`, `Spring`): physics on the same clock, stepped from its own time in
  sub-steps of at most `theme.SPRINGS["sub-step-ms"]` (semi-implicit Euler, as the reference), never from how often a
  frame comes; at rest a spring snaps to its target and leaves the clock. Presets (ω, ζ) and the rest thresholds live in
  `theme.SPRINGS` (`preset(name)`). Reduced motion and the freeze switch put a spring at rest at once, as a move.
- **Tests drive time** (`clock().use_test_time()`, `advance(ms)`): no test waits on real time for a motion.
"""
import math
import sys
import time
from collections import deque

from PyQt6 import sip
from PyQt6.QtCore import QEasingCurve, QEvent, QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QBackingStore, QGuiApplication, QKeyEvent, QMouseEvent, QPainter, QPixmap, QRegion,
                         QSurfaceFormat, QWindow)
from PyQt6.QtWidgets import QApplication, QWidget

from app import theme
from app.qt import freeze, style

# The clock's frame: ~60 a second (a screen's usual refresh). The clock's own pace, not a motion's duration.
FRAME_MS = 16
KEPT = 2000                                      # frames kept in the stats


# --- the curve ------------------------------------------------------------------------------------------------------ #
def bezier_curve(points):
    """A CSS cubic-bezier(x1, y1, x2, y2) as Qt's BezierSpline (Qt solves x for the parameter, as CSS does)."""
    x1, y1, x2, y2 = points
    curve = QEasingCurve(QEasingCurve.Type.BezierSpline)
    curve.addCubicBezierSegment(QPointF(x1, y1), QPointF(x2, y2), QPointF(1.0, 1.0))
    return curve


_CURVES = {}


def curve(points=None):
    """The mock's curve (`theme.EASE`) unless other bezier points are named; `"linear"` for none. Built once each."""
    points = theme.EASE if points is None else points
    if points == "linear":
        return None
    key = tuple(points)
    if key not in _CURVES:
        _CURVES[key] = bezier_curve(key)
    return _CURVES[key]


def ease(t, points=None):
    """The eased value of progress `t` (0..1) on the mock's curve (or the named one)."""
    c = curve(points)
    t = min(1.0, max(0.0, t))
    return t if c is None else c.valueForProgress(t)


def duration(name):
    """A named duration (ms) from the motion tokens (`theme.MOTION`), or `fast` / `slow`."""
    if name == "fast":
        return theme.FAST
    if name == "slow":
        return theme.SLOW
    return theme.MOTION[name]


# --- reduced motion ------------------------------------------------------------------------------------------------ #
SPI_GETCLIENTAREAANIMATION = 0x1042
SETTINGS = ("follow", "full", "reduced")        # `app_motion` (05 §5.7, §5.10); anything else reads as follow


def windows_animations():
    """Windows' *Show animations* (Settings › Ease of Access › Display): True when on — and off Windows, where Qt 6.12
    will say (05 §5.11). A failed read answers True: motion is the default."""
    if sys.platform != "win32":
        return True
    try:
        import ctypes
        from ctypes import wintypes
        value = wintypes.BOOL(1)
        ok = ctypes.windll.user32.SystemParametersInfoW(SPI_GETCLIENTAREAANIMATION, 0, ctypes.byref(value), 0)
        return bool(value.value) if ok else True
    except Exception:
        return True


class Mode(QObject):
    """Whether motion is reduced: the user's `app_motion` and, for *Follow*, Windows' own switch."""
    changed = pyqtSignal(bool)                  # reduced, after a change
    setting_changed = pyqtSignal()

    def __init__(self, reader=windows_animations, parent=None):
        super().__init__(parent)
        self._reader = reader
        self.setting = "follow"
        self.system = bool(reader())

    @property
    def reduced(self):
        if self.setting == "reduced":
            return True
        if self.setting == "full":
            return False
        return not self.system

    def set_setting(self, value):
        before, was = self.reduced, self.setting
        self.setting = value if value in SETTINGS else "follow"
        if self.setting != was:
            self.setting_changed.emit()
        if self.reduced != before:
            self.changed.emit(self.reduced)

    def system_changed(self):
        """Windows said its animation switch may have changed: read it again."""
        before = self.reduced
        self.system = bool(self._reader())
        if self.reduced != before:
            self.changed.emit(self.reduced)


# --- the clock ------------------------------------------------------------------------------------------------------ #
class Animation:
    """One thing moving on the clock: `on_frame(value)` each frame (value 0..1, eased; a loop's raw phase), then
    `on_done()` once. `finish()` jumps it to its end; `stop()` ends it where it is (no more frames). **Every** end that
    isn't a finish — `stop()`, its owner hidden or deleted, an error in a frame — calls `on_end()` once, so whoever
    started it can always tidy up (M2.1 review A1)."""
    __slots__ = ("clock", "start", "duration", "on_frame", "on_done", "on_end", "curve", "repeat", "owner", "kind",
                 "alive")

    def __init__(self, clock, duration_ms, on_frame, on_done, curve_, repeat, owner, kind, on_end=None):
        self.clock, self.duration, self.on_frame, self.on_done = clock, max(1.0, float(duration_ms)), on_frame, on_done
        self.curve, self.repeat, self.owner, self.kind, self.on_end = curve_, repeat, owner, kind, on_end
        self.start = 0.0
        self.alive = True

    def finish(self):
        self.clock._end(self, finish=True)

    def stop(self):
        self.clock._end(self, finish=False)


CRITICAL = 1.0                                  # ζ of a critically damped spring: a release's way home from below


def preset(name):
    """A spring preset's keywords from `theme.SPRINGS`: `clock().spring(f, x, to, **preset("hover-lift"))`, or
    `spring.retarget(to, **preset("hover-release"))`. Only the release falls once past rest (`no_overshoot_above`)."""
    omega, zeta = theme.SPRINGS[name]
    return {"omega": omega, "zeta": zeta, "no_overshoot_above": name == "hover-release"}


class Spring:
    """One spring on the clock (W3.1a §3): `on_value(x)` once a frame, its physics stepped from the clock's own time in
    sub-steps of at most `theme.SPRINGS["sub-step-ms"]` (semi-implicit Euler). At rest (|x − target| and |v| under
    `rest-x` / `rest-v`) it snaps to its target, calls `on_value(target)` once and `on_rest()`, and leaves the clock.
    `retarget(target)` keeps its place and speed (a hover that leaves mid-lift falls back from where it is) and moves a
    resting or stopped spring again. `stop()` ends it where it is (its speed dropped); `finish()` puts it at rest now.
    Every end but a rest — `stop()`, its owner hidden or deleted, an error in `on_value` — calls `on_end()` once, as an
    `Animation`'s does.
    `no_overshoot_above`: it moves with its ζ until it passes its target, then critically damped home from the far side,
    never back to the side it set out from (a lift's release: never back above)."""
    __slots__ = ("clock", "on_value", "on_rest", "on_end", "owner", "kind", "omega", "zeta", "target", "value",
                 "velocity", "no_overshoot_above", "side", "crossed", "alive", "t", "started", "steps")

    def __init__(self, clock, on_value, start, target, omega, zeta, owner, on_rest, velocity, kind, no_overshoot_above,
                 on_end):
        self.clock, self.on_value, self.on_rest, self.on_end = clock, on_value, on_rest, on_end
        self.owner, self.kind, self.omega, self.zeta = owner, kind, float(omega), float(zeta)
        self.value, self.velocity, self.target = float(start), float(velocity), float(target)
        self.no_overshoot_above = bool(no_overshoot_above)
        self.alive = False
        self.t = self.started = 0.0
        self.steps = 0                             # physics sub-steps taken
        self._aim()

    def _aim(self):
        """The side it sets out from (for `no_overshoot_above`): each new target starts afresh."""
        d = self.value - self.target
        self.side = ((d > 0) - (d < 0)) if self.no_overshoot_above else 0
        self.crossed = False

    @property
    def at_rest(self):
        """Resting at its target (settled, jumped or finished) — not moving, nor stopped short of it."""
        return not self.alive and self.value == self.target and self.velocity == 0.0

    def retarget(self, target, omega=None, zeta=None, no_overshoot_above=None):
        """A new target from where it is, at the speed it has (a new ω / ζ / release rule too, when named)."""
        target = float(target)
        if self.at_rest and target == self.target:
            return                                 # already there: nothing moves, the clock stays asleep
        if omega is not None:
            self.omega = float(omega)
        if zeta is not None:
            self.zeta = float(zeta)
        if no_overshoot_above is not None:
            self.no_overshoot_above = bool(no_overshoot_above)
        self.target = target
        self._aim()
        self.clock._start_spring(self)

    def stop(self):
        self.clock._end_spring(self, rest=False)

    def finish(self):
        self.clock._end_spring(self, rest=True)


class Stats:
    """Each frame's lateness (how long after it was due it came) and work (the clock's own callbacks), ms."""

    def __init__(self):
        self.late = deque(maxlen=KEPT)
        self.work = deque(maxlen=KEPT)
        self.frames = 0
        self.wakes = 0                           # timer wake-ups (0 while nothing moves)

    def reset(self):
        self.late.clear()
        self.work.clear()
        self.frames = 0
        self.wakes = 0


class Clock(QObject):
    """The window's one animation clock. Make it through `clock()`."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._anims = []
        self._springs = []
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.setInterval(FRAME_MS)
        self._timer.timeout.connect(self._tick)
        self._test_now = None
        self._due = None
        self._frame_now = None
        self.stats = Stats()
        self.mode = Mode(parent=self)
        self.mode.changed.connect(self._mode_changed)
        self.on_frame_done = None                # the HUD's hook: called with (late_ms, work_ms) after each frame
        self._after = []                         # called once at the end of the frame running now (`after_frame`)

    def _mode_changed(self, reduced):
        """Reduced motion turned on mid-motion (05 §5.10, M4.1 row 1): every running move — an animation or a spring —
        lands at once (its last frame, then its end), every running fade ends within FAST from now, every loop stops
        (`on_end`), and an overlay still being prepared lands. Turned off: nothing restarts (what landed stays put)."""
        if not reduced:
            return
        now = self.now()
        for anim in list(self._anims):
            if not anim.alive:
                continue
            if self._gone(anim.owner):
                anim.alive = False
                self._ended(anim)
            elif anim.repeat:
                self._end(anim, finish=False)
            elif anim.kind == "fade":
                anim.duration = max(1.0, min(anim.duration, now - anim.start + theme.FAST))
            else:
                self._end(anim, finish=True)
        for s in list(self._springs):              # (a fade spring is capped by `_step_spring` from here on)
            if not s.alive or s.kind == "fade":
                continue
            if self._gone(s.owner):
                s.alive, s.velocity = False, 0.0
                self._ended(s)
            else:
                self._end_spring(s, rest=True)
        for opening in list(_OPENINGS.values()):
            if not opening.ended and opening._pieces is not None:
                opening.finish()                   # still being prepared: shown at its place now
        self._prune()

    # --- time -------------------------------------------------------------------------------------------------- #
    def now(self):
        """The clock's time, ms (a test's own time while `use_test_time` is on)."""
        if self._frame_now is not None:
            return self._frame_now
        return self._test_now if self._test_now is not None else time.perf_counter() * 1000.0

    def use_test_time(self, start=0.0):
        """Tests: time moves only with `advance()`; the timer never runs."""
        self._test_now = float(start)
        self._timer.stop()

    def use_real_time(self):
        self._test_now = None
        if self._anims or self._springs:
            self._start_timer()

    @property
    def in_frame(self):
        """True while a frame runs (an animation's or a spring's frame call)."""
        return self._frame_now is not None

    def after_frame(self, fn):
        """`fn()` once at the end of the frame running now, after every animation and spring took it (C6: what a
        frame's moves ask the screen for, asked once); outside a frame, now."""
        if self._frame_now is None:
            fn()
        else:
            self._after.append(fn)

    @property
    def test_time(self):
        return self._test_now is not None

    def advance(self, ms, step=FRAME_MS):
        """Tests: move the test time on by `ms`, a frame every `step` ms (the last frame lands on the end)."""
        assert self._test_now is not None, "use_test_time() first"
        end = self._test_now + ms
        while self._test_now < end - 1e-9:
            self._test_now = min(end, self._test_now + step)
            self._frame(self._test_now, late=0.0)

    @property
    def running(self):
        """True while the timer runs (something moves, on real time)."""
        return self._timer.isActive()

    @property
    def active(self):
        return [a for a in self._anims + self._springs if a.alive]

    # --- animating ------------------------------------------------------------------------------------------ #
    def animate(self, duration_ms, on_frame, on_done=None, kind="move", points=None, owner=None, repeat=False,
                on_end=None):
        """Start one animation. `kind`: "move" (slides, rises, rows: reduced motion jumps it), "fade" (kept when
        reduced, at most FAST), "loop" (with `repeat`: a spinner; never started when reduced or frozen). `points`: the
        bezier (default the mock's EASE; "linear"). `owner`: a widget whose deletion or hiding ends it (checked each
        frame). `on_end`: called once on any end but a finish. -> Animation."""
        anim = Animation(self, duration_ms, on_frame, on_done, curve(points), repeat, owner, kind, on_end)
        reduced = self.mode.reduced
        if freeze.frozen() or (reduced and kind != "fade"):
            anim.alive = False
            if not repeat:
                self._call(anim, on_frame, 1.0)
                if on_done is not None:
                    self._call(anim, on_done)
            return anim
        if reduced:
            anim.duration = min(anim.duration, float(theme.FAST))
        anim.start = self.now()
        self._anims.append(anim)
        if self._test_now is None:
            self._start_timer()
        return anim

    def spring(self, on_value, start, target, omega, zeta, owner=None, on_rest=None, velocity=0.0, kind="move",
               no_overshoot_above=False, on_end=None):
        """Start one spring from `start` (moving at `velocity` per second) to `target`, ω rad/s and ζ (presets:
        `preset(name)`). `kind` "move" jumps to rest when motion is reduced; "fade" is kept then, at most FAST.
        `owner`: a widget whose deletion or hiding ends it (checked each frame). -> Spring."""
        s = Spring(self, on_value, start, target, omega, zeta, owner, on_rest, velocity, kind, no_overshoot_above,
                   on_end)
        self._start_spring(s)
        return s

    def _start_spring(self, s):
        """A spring onto the clock — or at rest at once: frozen, reduced (a move), or already resting at its target."""
        if s.alive:
            return                                 # moving already: its next frame reads the new target
        if freeze.frozen() or (self.mode.reduced and s.kind != "fade") or (s.value == s.target and s.velocity == 0.0):
            self._rest(s)
            return
        s.alive = True
        s.t = s.started = self.now()
        if s not in self._springs:                 # (stopped and moved again within one frame: still listed)
            self._springs.append(s)
        if self._test_now is None:
            self._start_timer()

    def _rest(self, s):
        """At its target: `on_value(target)` once, then `on_rest()`; off the clock."""
        s.alive = False
        s.value, s.velocity = s.target, 0.0
        self._call(s, s.on_value, s.target)
        if s.on_rest is not None:
            self._call(s, s.on_rest)

    def _end_spring(self, s, rest):
        if not s.alive:
            return
        if rest:
            self._rest(s)
        else:
            s.alive, s.velocity = False, 0.0       # still where it stopped: a retarget later sets out from rest
            self._ended(s)
        self._prune()

    def _step_spring(self, s, now):
        """One frame of a spring: the time since its last frame in equal sub-steps of at most `sub-step-ms`."""
        k = theme.SPRINGS
        elapsed = min(now - s.t, float(k["catch-up-ms"]))
        s.t = now
        if s.kind == "fade" and self.mode.reduced and now - s.started >= theme.FAST:
            self._rest(s)                          # a fade kept when reduced, never longer than FAST
            return
        if elapsed > 0.0:
            n = max(1, math.ceil(elapsed / k["sub-step-ms"] - 1e-9))
            h = elapsed / n / 1000.0
            x, v, to, w = s.value, s.velocity, s.target, s.omega
            z = CRITICAL if s.crossed else s.zeta
            for _ in range(n):
                v += (w * w * (to - x) - 2.0 * z * w * v) * h      # semi-implicit Euler: the speed, then the place
                x += v * h
                if s.side:
                    past = (x - to) * s.side           # > 0: on the side it set out from
                    if not s.crossed and past <= 0.0:
                        s.crossed, z = True, CRITICAL  # passed rest: critically damped home from the far side
                    elif s.crossed and past > 0.0:
                        x, v = to, 0.0                 # never back to the side it set out from
            s.value, s.velocity = x, v
            s.steps += n
        if abs(s.value - s.target) < k["rest-x"] and abs(s.velocity) < k["rest-v"]:
            self._rest(s)
            return
        self._call(s, s.on_value, s.value)

    def _start_timer(self):
        if not self._timer.isActive():
            self._due = time.perf_counter() * 1000.0 + FRAME_MS
            self._timer.start()

    def _end(self, anim, finish):
        if not anim.alive:
            return
        anim.alive = False
        if finish and not anim.repeat:
            self._call(anim, anim.on_frame, 1.0)
            if anim.on_done is not None:
                self._call(anim, anim.on_done)
        else:
            self._ended(anim)
        self._prune()

    def _ended(self, anim):
        """An end that isn't a finish: tell its starter once (never twice, never from inside its own error)."""
        fn, anim.on_end = anim.on_end, None
        if fn is not None:
            try:
                fn()
            except Exception:
                sys.excepthook(*sys.exc_info())

    def _prune(self):
        self._anims = [a for a in self._anims if a.alive]
        self._springs = [s for s in self._springs if s.alive]
        if not self._anims and not self._springs:
            self._timer.stop()

    def _call(self, anim, fn, *args):
        try:
            fn(*args)
        except Exception:
            anim.alive = False                     # a broken animation stops; the others go on; the error is reported
            sys.excepthook(*sys.exc_info())
            self._ended(anim)

    @staticmethod
    def _gone(owner):
        if owner is None:
            return False
        try:
            return sip.isdeleted(owner) or not owner.isVisible()
        except RuntimeError:
            return True

    def _tick(self):
        now = time.perf_counter() * 1000.0
        late = 0.0 if self._due is None else max(0.0, now - self._due)
        self._due = now + FRAME_MS
        self.stats.wakes += 1
        self._frame(now, late)

    def _frame(self, now, late):
        t0 = time.perf_counter()
        self._frame_now = now
        try:
            for anim in list(self._anims):
                if not anim.alive:
                    continue
                if self._gone(anim.owner):
                    anim.alive = False
                    self._ended(anim)
                    continue
                p = (now - anim.start) / anim.duration
                if anim.repeat:
                    self._call(anim, anim.on_frame, p % 1.0)
                elif p >= 1.0:
                    anim.alive = False
                    self._call(anim, anim.on_frame, 1.0)
                    if anim.on_done is not None:
                        self._call(anim, anim.on_done)
                else:
                    self._call(anim, anim.on_frame, anim.curve.valueForProgress(p) if anim.curve is not None else p)
            for s in list(self._springs):            # the springs read the same frame time
                if not s.alive:
                    continue
                if self._gone(s.owner):
                    s.alive, s.velocity = False, 0.0
                    self._ended(s)
                    continue
                self._step_spring(s, now)
        finally:
            self._frame_now = None
            after, self._after = self._after, []
            for fn in after:
                try:
                    fn()
                except Exception:
                    sys.excepthook(*sys.exc_info())
        self._prune()
        work = (time.perf_counter() - t0) * 1000.0
        self.stats.frames += 1
        self.stats.late.append(late)
        self.stats.work.append(work)
        if self.on_frame_done is not None:
            self.on_frame_done(late, work)


_clock = None


def clock():
    """The application's one clock (made on first use, parented to the QApplication)."""
    global _clock
    if _clock is None or sip.isdeleted(_clock):
        _clock = Clock(QApplication.instance())
    return _clock


def fall_into_place(on_value, depth=None, owner=None, on_rest=None):
    """The reference's `r5Inset`: down to `depth` px (default `inset-px`) at 1/ω, then home — y = d·ωt·e^(1−ωt), a
    critically damped spring resting at 0 struck with the speed d·ω·e. Drawn from that closed form on the clock (a
    "move": Reduced motion and the freeze switch leave it at 0), not stepped: Euler's first step takes 2ωh of an
    impulse's speed (the drop would come up ~27 % short at 6 ms sub-steps). Ends when it is within `rest-x` of home.
    Positive is down. `on_value(y)` each frame, 0 last; then `on_rest()`. -> Animation."""
    omega = theme.SPRINGS["inset"][0]
    depth = float(theme.SPRINGS["inset-px"] if depth is None else depth)
    near = theme.SPRINGS["rest-x"] / depth if depth else 1.0
    u = 1.0                                        # ωt at the end: past the deepest point, within rest-x of home
    while u * math.exp(1.0 - u) >= near:
        u += 0.05
    end_ms = u / omega * 1000.0

    def frame(p):
        on_value(0.0 if p >= 1.0 else depth * u * p * math.exp(1.0 - u * p))
    return clock().animate(end_ms, frame, on_rest, points="linear", owner=owner)


class _Wash(QWidget):
    """`wash`'s overlay: the target's rect (rounded by `radius`), every click let through, its strength `level`."""

    def __init__(self, target, radius):
        super().__init__(target)
        self.level = 1.0
        self.radius = radius
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setGeometry(target.rect())
        target.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize and not sip.isdeleted(self):
            self.setGeometry(obj.rect())
        return False

    def set_level(self, level):
        if not sip.isdeleted(self):
            self.level = max(0.0, min(1.0, level))
            self.update()

    def paintEvent(self, _event):
        if self.level <= 0:
            return
        from PyQt6.QtGui import QPainterPath
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        colour = style.qcolor(style.colours()["settings-row-wash"])
        colour.setAlphaF(colour.alphaF() * self.level)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), self.radius, self.radius)
        p.fillPath(path, colour)
        p.end()


def wash(widget, radius=0.0, ms=None):
    """a7 (Sonic 2026-10-29: a decision waiting is opened "highlighted"): `widget` washed once, as Settings washes the
    row it reveals (`SettingsPage._wash`: the same colour; its fade over `row-wash` on the clock, Reduced motion steady
    for `row-wash-steady`) — an overlay over it that lets every click through and goes when done; a wash still showing
    on it gives way. `ms`: its fade's length when not `row-wash`'s (the sort screen's pad key: a short flash). -> the
    overlay."""
    for old in widget.findChildren(_Wash, options=Qt.FindChildOption.FindDirectChildrenOnly):
        old.hide()
        old.deleteLater()
    w = _Wash(widget, radius)
    w.raise_()
    w.show()

    def gone():
        if not sip.isdeleted(w):
            w.hide()
            w.deleteLater()
    if clock().mode.reduced:
        QTimer.singleShot(theme.SETTINGS_MOTION["row-wash-steady"], gone)
    else:
        clock().animate(ms or theme.SETTINGS_MOTION["row-wash"], lambda v: w.set_level(1.0 - v), gone, kind="fade",
                        points="linear", owner=w, on_end=gone)
    return w


def install_mode_filter(app=None):
    """Follow Windows' animation switch: read again whenever the app comes back to the front (the switch lives in
    Windows' Settings, so the app is behind when it changes). No native event filter: one saw every Windows message
    (~8 µs each, in Python, under Python's lock) only to catch this switch (A4 P-gil). Idempotent: one connection."""
    app = app or QApplication.instance()
    if not getattr(app, "_surasura_motion", False):
        app._surasura_motion = True
        app.applicationStateChanged.connect(
            lambda st: clock().mode.system_changed() if st == Qt.ApplicationState.ApplicationActive else None)


# --- the overlay animator ------------------------------------------------------------------------------------------- #
# how -> (the duration's token, the distance's token or 0, the axis and the sign: where it comes from)
HOW = {
    "pop": ("overlay-pop", "pop-shift", "y", -1),       # search results, menus, popovers: from 4 px above
    "tray": ("tray-pop", "pop-shift", "y", -1),         # the New arrivals tray
    "rise": ("toast-rise", "toast-rise-px", "y", 1),    # a toast: from 12 px below
    "up": ("sheet", "buckets-rise", "y", 1),            # the Goal sheet, the buckets: from 40 px below
    "slide": ("side-panel", "side-panel-shift", "x", 1),  # the side panel: from 24 px right
    "dialog": ("dialog-card", "dialog-rise", "y", 1),   # a dialog's card: from 10 px below
    "fade": ("dialog-scrim", None, "y", 0),             # a scrim: a fade alone
}


# How an in-window overlay's opening is drawn (row 7, measured 2026-10-07): **lifted** — the composed picture in a
# top-level, see-through, input-transparent window that Windows' compositor fades and moves (≈ 0.3 ms of this thread a
# frame at 150 and 200 %) — or **painted** — a ghost child painting it with painted opacity (5–56 ms a frame for the
# Goal sheet, a side panel or a dialog). Lifted on Windows' own platform; painted elsewhere (offscreen tests, other
# systems until 3.1 checks them). None = choose; True / False = force (tests).
LIFT = None


def _lifted():
    if LIFT is not None:
        return bool(LIFT)
    return QGuiApplication.platformName() == "windows"


def _in_front(top):
    """Whether `top` is the active window: a lift (a window of its own, shown above its owner) is used only then; behind
    another program's window it would show over that program."""
    return QApplication.activeWindow() is top


# How an in-window overlay's opening is prepared (M2.1-1, Sonic 2026-10-08: "Split it as you said"): in pieces — the
# overlay drawn (its snapshot); for the ghost, its shadow added (the picture); for a lift, its window placed, its
# backing store cleared with the shadow drawn, the snapshot drawn over it, that picture handed to Windows while it is
# hidden (M2.1-3); the picture shown and the motion started — each in a pass of the GUI thread's loop of its own, the
# thread waiting PIECE_GAP_MS between them (input and paints come in between), instead of one step of 4-10 ms on this
# desktop (perhaps 10-25 ms on the laptop). The motion starts a few ms later. None = split on real time, one step on a
# test's time (a test reads the opening at once); True / False = force.
SPLIT = None
PIECE_GAP_MS = 1


def _split():
    if SPLIT is not None:
        return bool(SPLIT)
    return not clock().test_time


class _Lift(QWindow):
    """The opening overlay lifted: its shadow and snapshot in a window of its own, above the main window and owned by it,
    see-through, never taking input or focus. A window and its backing store (M2.1-3, measured 2026-10-08), not a widget:
    a widget's show paints it and flushes the whole see-through window in that one pass of the loop (8 ms at 150 % for a
    scrim; Qt's Windows plugin exposes a see-through window itself as it shows, qwindowswindow.cpp fireFullExpose); here
    the paint (into the backing store), the flush (the picture handed to Windows while the lift is hidden) and the show
    are three pieces, each a pass of its own. Painted once an opening (again only if Windows exposes it anew, a screen
    change); each frame only its opacity and place change."""

    def __init__(self, opening, owner):
        super().__init__()
        QObject.setParent(self, owner)             # goes with its window (a child QObject, not a child window)
        fmt = QSurfaceFormat()
        fmt.setAlphaBufferSize(8)                  # see-through: a layered window, its picture handed over whole
        self.setFormat(fmt)
        self.setFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint
                      | Qt.WindowType.WindowTransparentForInput | Qt.WindowType.NoDropShadowWindowHint
                      | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setObjectName("motionLift")
        self.owner = owner
        self.opening = opening
        self.store = QBackingStore(self)
        self._painted = None                       # what its store holds (`_state`), None: nothing yet
        self._flushed = False                      # and that picture handed to Windows

    def prepare(self):
        """Its native window made (once) and owned by its window: the first of its pieces, before any paint."""
        self.setTransientParent(self.owner.windowHandle())   # above its window, owned by it
        self.create()

    def paint(self, part=None):
        """Its picture drawn into its backing store (nothing reaches the screen): the shadow and the snapshot — or
        nothing, resting in the pool or once its opening has ended (its overlay is shown under it and may be gone:
        review H4). `part`: "under" — the store cleared and the shadow drawn; "over" — the snapshot drawn onto it,
        nothing cleared: an opening's two paint pieces (a scrim's whole window cleared and drawn was one 3.5-4.5 ms
        pass at 150 %); None — both at once (an expose)."""
        self.prepare()
        size = self.size()
        if part != "over":
            self.store.resize(size)
        # (a see-through store clears the region it is given: the whole picture, or nothing when only drawing over it)
        self.store.beginPaint(QRegion(QRect(QPoint(), size)) if part != "over" else QRegion())
        try:
            o = self.opening
            if o is not None and o.pixmap is not None and not o.ended:
                p = QPainter(self.store.paintDevice())
                try:
                    o._draw(p, shadow=part != "over", snapshot=part != "under")
                finally:
                    p.end()
        finally:
            self.store.endPaint()                  # (a draw's error leaves no paint open on a kept lift)
        if part != "under":
            self._painted, self._flushed = self._state(), False

    def _state(self):
        """What its picture shows: its opening (None once ended or resting), its size and device-pixel ratio."""
        o = self.opening
        live = o is not None and o.pixmap is not None and not o.ended
        return (id(o) if live else None, self.size(), self.devicePixelRatio())

    def flush(self):
        """The painted picture handed to Windows (while hidden: it shows with the window)."""
        self.store.flush(QRegion(QRect(QPoint(), self.size())))
        self._flushed = True

    def exposeEvent(self, _event):
        """Only what changed (charter S19): Windows keeps a see-through window's picture, so an expose that changes
        nothing — its show after the hidden flush, a move (offscreen exposes on every move) — redraws and hands over
        nothing; a new size or scale (a screen change), or its opening ended, repaints; a picture painted and not yet
        handed over is flushed."""
        if not self.isExposed():
            return
        if self._painted != self._state():
            self.paint()
        elif self._flushed:
            return
        self.flush()


# The lifts kept for the next opening in the same window (row 7): making a top-level window is a native window's birth
# each time; a kept one, hidden, is only placed, painted and shown again. id(top window) -> the free lifts (children of it: they go with it).
_LIFTS = {}
LIFTS_KEPT = 2


def _take_lift(opening, top):
    free = _LIFTS.get(id(top))
    while free:
        lift = free.pop()
        if not sip.isdeleted(lift) and lift.owner is top:
            lift.opening = opening
            return lift
    return _Lift(opening, top)


def _give_back(lift):
    """A lift whose opening ended: hidden and kept for the window's next opening (at most LIFTS_KEPT), else deleted."""
    if sip.isdeleted(lift):
        return
    lift.hide()
    lift.opening = None
    top = lift.owner if not sip.isdeleted(lift.owner) else None
    free = _LIFTS.setdefault(id(top), []) if top is not None else None
    if free is None or len(free) >= LIFTS_KEPT:
        lift.deleteLater()
        return
    free.append(lift)


class _LiftLeaving(QObject):
    """A finished opening's lift, kept up until the overlay under it has painted (no flash: a frame at most), then given
    back at once: its picture holds the shadow the page now has too, and a refresh with both was half as dark again — or
    at once if the overlay is hidden or deleted meanwhile (Esc or Back right after a key or a press finished it, a drag
    starting, its page going): the lift would show a closed card for a frame."""

    def __init__(self, widget, lift):
        super().__init__()
        self.widget, self.lift, self.painted = widget, lift, False
        widget.installEventFilter(self)
        widget.destroyed.connect(self.done)
        _LEAVING.add(self)
        QTimer.singleShot(FRAME_MS, self.done)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Hide:
            self.done()
        elif event.type() == QEvent.Type.Paint and not self.painted:
            self.painted = True
            from app.qt import drag                # (drag imports this module)
            drag.after_paint(self.done)            # past the window's own paint and its flush (a picture taken of the
            #                                        overlay before it is a paint too: the window's is still ahead)
        return False

    def done(self, *_args):
        lift, self.lift = self.lift, None
        if lift is None:
            return
        _LEAVING.discard(self)
        if not sip.isdeleted(self.widget):
            self.widget.removeEventFilter(self)
            try:
                self.widget.destroyed.disconnect(self.done)
            except (TypeError, RuntimeError):
                pass
        _give_back(lift)


_LEAVING = set()


class _Ghost(QWidget):
    """The opening overlay's stand-in: one picture — its shadow and its snapshot, composed once — moved, with painted
    opacity (CSS's opacity: the shadow never shows through the card as it fades). Transparent to the mouse: a press
    goes where Qt sends it, and the opening's input filter takes those that land on the overlay (`OverlayOpening`)."""

    def __init__(self, opening, parent):
        super().__init__(parent)
        self.opening = opening
        self.setObjectName("motionGhost")
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.offset = QPoint(0, 0)
        self.opacity = 0.0

    def content_rect(self):
        """Where the overlay itself is inside the picture now (the ghost's coordinates)."""
        o = self.opening
        return QRect(self.offset + o.target_in_picture, o.widget_size)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setOpacity(self.opacity)
        p.drawPixmap(self.offset, self.opening.picture)   # self.offset: the picture's top-left now
        p.end()


class OverlayOpening:
    """One overlay opening (made by `open_overlay`): the composed picture moved and faded in on the clock, then the
    overlay itself. **Every end tears it down** — finished, cancelled (a close), or cut short (its ghost hidden with a
    page, an error in a frame): nothing of it stays installed, and the overlay can open again."""

    def __init__(self, widget, how, shadow_name=None, on_done=None, focus=False):
        self.widget, self.how, self.shadow_name, self.on_done, self.focus = widget, how, shadow_name, on_done, focus
        self.ghost = None
        self.lift = None
        self.anim = None
        self.pixmap = None
        self.picture = None
        self.target_in_picture = QPoint()
        self.widget_size = None
        self._finisher = None
        self._pressed = None                       # the child a forwarded press went to (its release follows it)
        self._pieces = None                        # the preparation's pieces still to run (None: none left)
        self._landed_by_window = False             # ended by its window moving or resizing (its lift left behind at once)
        self.ended = False
        self.cancelled = False

    def start(self):
        w = self.widget
        dur_name, dist_name, axis, sign = HOW[self.how]
        dist = theme.MOTION[dist_name] * sign if dist_name else 0
        kind = "move" if dist else "fade"
        if clock().mode.reduced:
            dist, kind = 0, "fade"                 # reduced: no move; the fade kept, at most FAST
        self.delta = QPoint(dist, 0) if axis == "x" else QPoint(0, dist)
        w.destroyed.connect(self._widget_gone)
        if w.isWindow():                           # a top-level popup: the window's own opacity and place
            self._final_pos = w.pos()
            w.setWindowOpacity(0.0)
            w.move(self._final_pos + self.delta)
            w.show()
            self.anim = clock().animate(duration(dur_name), self._frame_window, self._done, kind=kind, owner=w,
                                        on_end=self._cut_short)
            return self
        self._dur_name, self._kind = dur_name, kind
        self._top = w.window()
        self._finisher = _InputFinisher(self)      # a key or a press while it is prepared shows it at once
        QApplication.instance().installEventFilter(self._finisher)
        self._lifts = _lifted()
        self._pieces = deque((self._snapshot, self._lift_place, self._lift_paint, self._lift_paint_over,
                              self._lift_flush, self._go)
                             if self._lifts else (self._snapshot, self._picture, self._go))
        if _split():
            self._next_piece()
        else:
            while self._step():                    # a test's time: the pieces in this one step
                pass
        return self

    @property
    def live(self):
        """Being prepared or moving."""
        return self._pieces is not None or (self.anim is not None and self.anim.alive)

    def _next_piece(self):
        QTimer.singleShot(PIECE_GAP_MS, Qt.TimerType.PreciseTimer, self._run_piece)

    def _run_piece(self):
        """One piece of the preparation, in its own pass of the loop."""
        if self._step():
            self._next_piece()

    def _step(self):
        """Run the next piece; a piece's error is reported and the overlay shown without the motion. -> True when
        pieces remain."""
        if self.ended or not self._pieces:
            return False
        piece = self._pieces.popleft()
        try:
            piece()
        except Exception:
            self._pieces = None
            sys.excepthook(*sys.exc_info())
            self._cut_short()
            return False
        if self.ended:
            return False
        if self._pieces:
            return True
        self._pieces = None
        return False

    def _snapshot(self):
        """The first piece: the overlay drawn once, as it will look, at the device-pixel ratio."""
        w = self.widget
        w.ensurePolished()
        if w.layout() is not None:
            w.layout().activate()
        self.pixmap = w.grab()
        final = w.geometry()
        m = _shadow_margins(self.shadow_name)
        self._area = final.adjusted(-m[0], -m[1], m[2], m[3])    # the picture: the overlay and its shadow
        self.target_in_picture = final.topLeft() - self._area.topLeft()
        self.widget_size = final.size()
        self._size = self._area.size()

    def _picture(self):
        """The second, for the painted ghost only (it repaints each frame): its shadow added under it, in one picture.
        A lift paints the two itself, into its own backing store."""
        self.picture = self._compose(self._size)

    def _lift_place(self):
        """A lift's second piece: its window taken (a kept one, hidden) and placed where the motion starts, see-through.
        A window not in front is opened with the painted ghost instead (`_go`)."""
        w = self.widget
        parent = w.parentWidget()
        if parent is None or not parent.isVisible() or self._top.isMinimized():
            self._pieces = deque((self._go,))      # its page went or it is minimised: `_go` shows it as asked
            return
        if not _in_front(self._top):
            self._lifts = False
            self._pieces = deque((self._picture, self._go))
            return
        self._lift_at = parent.mapToGlobal(self._area.topLeft())   # the picture's place at the end, global
        self._origin = QPoint(0, 0)
        self.lift = _take_lift(self, self._top)
        self.lift.setGeometry(QRect(self._lift_at + self.delta, self._size))
        self.lift.setOpacity(0.0)
        self.lift.prepare()                        # (a new lift's native window is made here, not in a paint piece)

    def _lift_paint(self):
        """The third: the lift's backing store cleared and the shadow drawn into it (nothing on screen yet)."""
        self.lift.paint("under")

    def _lift_paint_over(self):
        """The fourth: the snapshot drawn over the shadow."""
        self.lift.paint("over")

    def _lift_flush(self):
        """The fifth: the picture handed to Windows while the lift is hidden, so its show is only a show."""
        self.lift.flush()

    def _go(self):
        """The last: the picture shown where the motion starts, and the motion started — unless its page went while it
        was prepared or its window is minimised (then it is shown as asked, without the motion). A window behind another
        program's gets the painted stand-in: a lift is a window of its own and would show over that program."""
        w, area = self.widget, self._area
        parent = w.parentWidget()
        if parent is None or not parent.isVisible() or self._top.isMinimized():
            self._cut_short()
            return
        if self._lifts and (self.lift is None or not _in_front(self._top)):
            self._lifts = False                    # (behind another program's since it was placed, or its page or window
                                                   # came back after none was placed: the ghost after all)
            lift, self.lift = self.lift, None
            if lift is not None:
                _give_back(lift)
            self.picture = self._compose(self._size)
        if self._lifts:
            at = parent.mapToGlobal(area.topLeft())
            if at != self._lift_at:                # its page moved in the window since the lift was placed
                self._lift_at = at
                self.lift.setPosition(at + self.delta)
            self.lift.show()                       # (painted and flushed already: Windows shows its picture)
            owner = self.lift
        else:
            travel = area.united(area.translated(self.delta))    # the ghost: everywhere the picture goes
            self.ghost = _Ghost(self, parent)
            self.ghost.setGeometry(travel)
            self._origin = area.topLeft() - travel.topLeft()     # the picture's place at the end
            self.ghost.offset = self._offset(0.0)
            self.ghost.opacity = 0.0
            self._last = self._painted()
            self.ghost.show()
            self.ghost.raise_()
            owner = self.ghost
        self.anim = clock().animate(duration(self._dur_name), self._frame, self._done, kind=self._kind, owner=owner,
                                    on_end=self._cut_short)

    def content_global(self):
        """Where the overlay itself is on the screen now, while it opens."""
        if self.lift is not None and not sip.isdeleted(self.lift):
            return QRect(self.lift.position() + self.target_in_picture, self.widget_size)
        g = self.ghost
        if g is not None and not sip.isdeleted(g):
            r = g.content_rect()
            return QRect(g.mapToGlobal(r.topLeft()), r.size())
        return QRect()

    def _compose(self, size):
        """The shadow and the snapshot in one picture, at the snapshot's device-pixel ratio."""
        dpr = self.pixmap.devicePixelRatio() or 1.0
        pic = QPixmap(max(1, round(size.width() * dpr)), max(1, round(size.height() * dpr)))
        pic.setDevicePixelRatio(dpr)
        pic.fill(Qt.GlobalColor.transparent)
        p = QPainter(pic)
        self._draw(p)
        p.end()
        return pic

    def _draw(self, p, shadow=True, snapshot=True):
        """The shadow and the snapshot at their place in the picture (into the ghost's picture, or the lift's window)."""
        r = QRect(self.target_in_picture, self.widget_size)
        if shadow and self.shadow_name:
            from app.qt import shadow as shadows
            shadows.paint(p, QRectF(r), self.shadow_name, covered=self._opaque(r))
        if snapshot:
            p.drawPixmap(r.topLeft(), self.pixmap)

    def _opaque(self, r):
        """The part of the snapshot that is surely opaque (a slice of the shadow wholly under it is never seen): the
        overlay's rect inside its corners' radius, when the overlay paints its whole background."""
        w = self.widget
        if not (w.autoFillBackground() or w.testAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)):
            return None
        inset = max(v for v in theme.RADII.values() if v < theme.RADII["pill"])   # the roundest card corner
        return QRectF(r).adjusted(inset, inset, -inset, -inset)

    def _painted(self):
        """The ghost's rect where the picture is now (its own coordinates)."""
        return QRect(self.ghost.offset, self._size)

    # --- frames ------------------------------------------------------------------------------------------------ #
    def _offset(self, v, _widget=None):
        """Where the picture is at value `v`: whole logical pixels, drawn with no smooth transform, so Qt places it on
        the nearest device pixel and never resamples it."""
        return self._origin + QPoint(round(self.delta.x() * (1.0 - v)), round(self.delta.y() * (1.0 - v)))

    def _frame(self, v):
        lift = self.lift
        if lift is not None:
            parent = self.widget.parentWidget() if not sip.isdeleted(self.widget) else None
            if parent is None or not parent.isVisible():
                if self.anim is not None and self.anim.alive:
                    self.anim.stop()               # its page went (a tab switch): cut short, as a ghost would be
                return
            if not sip.isdeleted(lift):
                lift.setOpacity(v)                 # the compositor blends it: nothing here repaints
                lift.setPosition(self._lift_at + self._offset(v))
            return
        g = self.ghost
        if g is None or sip.isdeleted(g):
            return
        g.opacity = v
        g.offset = self._offset(v)
        now = self._painted()
        g.update(now.united(self._last))           # only what this frame changes: the last and the next place
        self._last = now

    def _frame_window(self, v):
        w = self.widget
        if sip.isdeleted(w):
            return
        w.setWindowOpacity(v)
        w.move(self._final_pos + QPoint(round(self.delta.x() * (1.0 - v)), round(self.delta.y() * (1.0 - v))))

    def _done(self):
        self._teardown(show=True)
        if self.on_done is not None:
            self.on_done()

    def _cut_short(self):
        """Ended without finishing (its ghost hidden with its page, stopped, an error in a frame): the overlay is shown
        as asked, without the motion — unless it was cancelled (closed)."""
        self._teardown(show=not self.cancelled)

    def finish(self):
        """Jump to the end now (a key or a press came during the opening): shown at once while it is prepared."""
        if self._pieces is not None:
            self._pieces = None
            self._done()
        elif self.anim is not None and self.anim.alive:
            self.anim.finish()

    def cancel(self):
        """The overlay was closed during its opening: no ghost, nothing shown."""
        self.cancelled = True
        if self.anim is not None and self.anim.alive:
            self.anim.stop()                       # -> _cut_short -> torn down, not shown
        self._teardown(show=False)

    def _widget_gone(self, *_args):
        self.cancel()

    def _teardown(self, show):
        if self.ended:
            return
        self.ended = True
        self._pieces = None
        if self._finisher is not None and self._pressed is None:
            self._finisher.remove()                # (kept while a forwarded press waits for its release)
        if self.ghost is not None and not sip.isdeleted(self.ghost):
            self.ghost.hide()
            self.ghost.deleteLater()
        self.ghost = None
        lift, self.lift = self.lift, None
        if lift is not None and sip.isdeleted(lift):
            lift = None
        w = self.widget
        if _OPENINGS.get(id(w)) is self:
            _OPENINGS.pop(id(w), None)
        if sip.isdeleted(w):
            if lift is not None:
                _give_back(lift)
            return
        try:
            w.destroyed.disconnect(self._widget_gone)
        except (TypeError, RuntimeError):
            pass
        if w.isWindow():
            w.setWindowOpacity(1.0)                # cancelled or not, the window keeps no half-faded state
            w.move(self._final_pos)
            if not show:
                w.hide()
            return
        if show:
            _show(w, self.focus)
        if lift is None:
            return
        if show and not self._landed_by_window and w.isVisible():
            _LiftLeaving(w, lift)                  # the overlay paints first, then the lift goes (no flash)
        else:
            _give_back(lift)                       # nothing paints under it (closed, its page gone), or it was left behind

    def press(self, event):
        """A press (left, right, middle) on the opening overlay: finish it, then give the press to what the user saw
        under the pointer, at its place now. -> True when it was taken."""
        if self._pieces is not None:               # nothing of it on screen yet: the press is what's there; it shows after
            QTimer.singleShot(0, self.finish)
            return False
        content = self.content_global()
        at = event.globalPosition().toPoint()
        if content.isNull() or not content.contains(at):
            self.finish()                          # a press elsewhere: the opening ends, the press goes on as routed
            return False
        local = at - content.topLeft()
        self._pressed = w_pending = self.widget    # (set before the finish: the filter stays for the release)
        self.finish()
        w = self.widget
        if sip.isdeleted(w) or not w.isVisible():
            self._pressed = None
            if self._finisher is not None:
                self._finisher.remove()
            return True
        target = w.childAt(local) or w_pending
        self._pressed = target
        pos = target.mapFrom(w, local) if target is not w else local
        QApplication.sendEvent(target, QMouseEvent(event.type(), QPointF(pos), QPointF(target.mapToGlobal(pos)),
                                                   event.button(), event.buttons(), event.modifiers()))
        return True

    def release(self, event):
        """The release that follows a forwarded press goes to the same control. -> True when it was taken."""
        target, self._pressed = self._pressed, None
        if self._finisher is not None:
            self._finisher.remove()
        if target is None or sip.isdeleted(target):
            return False
        pos = target.mapFromGlobal(event.globalPosition().toPoint())
        QApplication.sendEvent(target, QMouseEvent(event.type(), QPointF(pos), QPointF(target.mapToGlobal(pos)),
                                                   event.button(), event.buttons(), event.modifiers()))
        return True


_FORWARDED = (Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton)


class _InputFinisher(QObject):
    """App-wide, only while an overlay opens (and until a press it forwarded is released): a key finishes the opening
    and goes on to whatever has the focus after it; a press on the opening overlay is the overlay's (it finishes, then
    reaches the control under the pointer); any other press (the mouse's Back button too) finishes it and goes on as
    Qt routed it, so Esc's router sees the overlay open."""

    def __init__(self, opening):
        # the overlay's (fix3): a filter of Python's own was deleted by PyQt as the program ended, in its own order —
        # before the overlay's teardown asked it off (the verifier's close error); the overlay's, it goes with it
        super().__init__(opening.widget)
        self.opening = opening
        self.installed = True

    def remove(self):
        if self.installed:
            self.installed = False
            app = QApplication.instance()
            if app is not None:
                app.removeEventFilter(self)
            if self.opening._finisher is self:
                self.opening._finisher = None
            self.deleteLater()                     # (never one left on the overlay per opening)

    def eventFilter(self, obj, event):
        et = event.type()
        o = self.opening
        live = o.live
        if et == QEvent.Type.MouseButtonRelease and o._pressed is not None:
            return o.release(event)
        if not live:
            if o._pressed is None:
                self.remove()                      # nothing left to do: never a filter left behind
            return False
        if obj is getattr(o, "_top", None) and (et in (QEvent.Type.Resize, QEvent.Type.WindowStateChange)
                                                or (et == QEvent.Type.Move and o.lift is not None)):
            o._landed_by_window = True             # resized (the picture no longer fits) or moved from under a lift
            o.finish()                             # (a lift is a window of its own: it stays where it was) — land it now
            return False
        if et == QEvent.Type.KeyPress:
            o.finish()
            target = QApplication.focusWidget()
            if target is not None and target is not obj:
                QApplication.postEvent(target, QKeyEvent(et, event.key(), event.modifiers(), event.text(),
                                                         event.isAutoRepeat(), event.count()))
                return True
        elif et == QEvent.Type.MouseButtonPress:
            if event.button() in _FORWARDED:
                return o.press(event)
            o.finish()
        return False


_OPENINGS = {}


def _shadow_margins(name):
    if not name:
        return (0, 0, 0, 0)
    from app.qt import shadow
    return shadow.margins(name)


def _show(widget, focus):
    """An overlay at its place: shown, on top, and given the keyboard only when its opener asked."""
    widget.show()
    widget.raise_()
    if focus:                                      # only when the opener asks (a menu, the tray): never a toast
        widget.setFocus(Qt.FocusReason.PopupFocusReason)


def open_overlay(widget, how="pop", shadow_name=None, on_done=None, focus=False):
    """Show `widget` — an in-window overlay laid out at its place, or a top-level popup — with its opening motion,
    **only if it isn't shown already**: an overlay on screen never animates again (a refresh holds still, R4b-5). `how`:
    a key of HOW. `shadow_name`: its shadow (`theme.SHADOWS`), drawn under the snapshot. `focus`: it takes the keyboard
    when it shows (a menu, the tray; never a toast or search results). Close it with `hide()` / `close()` on an
    `Overlay` (or `cancel_opening`): a close during the opening drops it. -> the opening, or None when nothing animates
    (frozen, already shown)."""
    if widget.isVisible() or opening_of(widget) is not None:
        return None
    if freeze.frozen():
        _show(widget, focus)                       # as at an opening's end: the same stacking and focus
        if on_done is not None:
            on_done()
        return None
    opening = OverlayOpening(widget, how, shadow_name, on_done, focus)
    _OPENINGS[id(widget)] = opening
    opening.start()
    if opening.ended or not opening.live:
        _OPENINGS.pop(id(widget), None)
        return None
    return opening


def opening_of(widget):
    """The opening under way for `widget`, or None."""
    o = _OPENINGS.get(id(widget))
    return o if o is not None and o.widget is widget and not o.ended else None


def cancel_opening(widget):
    o = opening_of(widget)
    if o is not None:
        o.cancel()


class Overlay(QWidget):
    """An in-window overlay (the tray, the Goal sheet, the side panel, a popover, a toast's card): `open()` shows it
    with its motion, once; hiding or closing it during the opening drops the opening (Esc's router, a drag starting)."""
    how = "pop"
    shadow_name = None

    focus = False

    def open(self):
        return open_overlay(self, self.how, self.shadow_name, focus=self.focus)

    def setVisible(self, visible):
        if not visible:
            cancel_opening(self)
        super().setVisible(visible)

    def closeEvent(self, event):
        cancel_opening(self)                       # close() on an overlay still opening (hidden) never calls hide()
        super().closeEvent(event)


# --- the spinner ---------------------------------------------------------------------------------------------------- #
# --- the usher (FIN-WALL): content that is still loading, lit in from where the eye is ------------------------------ #
class _Hurry(QObject):
    """A key, a press or a wheel anywhere ends an opening page's light and goes on to where it was meant."""

    def __init__(self, usher):
        super().__init__()
        self.usher = usher
        QApplication.instance().installEventFilter(self)

    def stop(self):
        QApplication.instance().removeEventFilter(self)
        self.deleteLater()

    def eventFilter(self, _obj, event):
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick,
                            QEvent.Type.Wheel):
            self.usher.arrived()
        return False


class Usher:
    """A page's places while what belongs in them loads: once the wait can be felt (`usher-wait`), a soft light runs over
    the empty places from the eye outward (`place`), and each one's light comes up into its content from the moment that
    is there (`light`). Only light, nothing moves, so reduced motion keeps it (shorter). **It never makes anyone wait**:
    content shows from the frame it lands in, a page with nothing to load never starts it, nothing runs while the
    content may still be there in a moment, and it ends with the last one.

    `arrive(ways)`: the page was just opened. Everything is there, dimmed (`DIM`), and one light crosses it: each place
    comes to full as it passes (`dim`, `glint`). What isn't in yet (`await_`) comes up as the light reaches it: the light
    slows for it, `page-light-wait` in all, then goes on, and a later one has a light of its own (`land`).
    A key, a press or a wheel meanwhile ends it (`_Hurry`).

    `begin(eye, reach)` when something is missing · `land(keys)` as it comes · `light(key)` 0..1 (1: draw it plainly) ·
    `place(x, y)` 0..1 · `on_frame(keys)` repaints what shows it (None: every place). Nothing to tidy up: its animations
    end with their owner."""

    def __init__(self, owner, on_frame):
        self.owner, self.on_frame = owner, on_frame
        self.born = {}                              # key -> when its content landed
        self.eye, self.reach, self.began = (0.0, 0.0), 1.0, None
        self._wave = self._lit = None
        self._ways = self._crossing = self._hurry = None        # the opening's light: its way, its animation, its ear
        self._at, self.stepped = {}, ()                         # ... each place's step, and those this frame changed
        self.late, self._awaited = set(), {}                    # ... places it brings up from nothing · what is to come

    DIM, BAND, STEPS = 0.55, 0.40, 3                # a page's light as it opens · the light's width, in ways across · in
    # how many steps a place comes to full (each one is its picture painted once: the whole light's cost)

    def arrive(self, ways):
        """`ways`: place -> 0..1, how far along the light's way it is. It sets off after the first frame (`go`)."""
        self.arrived()
        if ways and not freeze.frozen():
            self._ways, self._at, self.stepped = ways, dict.fromkeys(ways, 0), ()

    def go(self):
        """(The page's first frame is painted.)"""
        if self._ways is None or self._crossing is not None:
            return
        self._hurry, self._last = _Hurry(self), clock().now()
        self._front = self._held = 0.0
        self._tick = 0
        self._crossing = clock().animate(duration("page-light") + 2 * duration("page-light-wait"), self._crossed,
                                         on_done=self.arrived, points="linear", kind="fade", owner=self.owner,
                                         on_end=self.arrived)

    @property
    def set_off(self):
        return self._crossing is not None

    def await_(self, missing):
        """`missing`: what the first frame had no picture for, name -> its places."""
        self._awaited = {name: [n for n in places if n in self._ways] for name, places in missing.items()}
        self.late = {n for places in self._awaited.values() for n in places}

    def came(self, names):
        """Those of `names` the light has passed already: they come up on their own."""
        behind = []
        for name in names:
            places = self._awaited.pop(name, ())
            if any(self._at.get(n, 0) for n in places):
                behind.append(name)
                self.late.difference_update(places)
        return behind

    def _pace(self):
        """How fast the light goes now, 0.08..1: slower the nearer it is to a place still empty."""
        ahead = [self._ways[n] for places in self._awaited.values() for n in places if not self._at[n]]
        if not ahead or self._held >= duration("page-light-wait"):
            return 1.0
        return min(1.0, max(0.08, (min(ahead) - self._front * (1.0 + self.BAND)) / 0.2))

    def _crossed(self, v):
        """(A frame.) Only the places whose light changes a step are painted. Reduced motion: all of them together."""
        now = clock().now()
        dt, self._last = min(50.0, now - self._last), now           # (a stall is no reason for the light to leap)
        reduced, pace = clock().mode.reduced, self._pace()
        self._held += dt * (1.0 - pace)
        self._front = max(self._front, v) if reduced else min(1.0, self._front + dt * pace / duration("page-light"))
        self._tick += dt
        if self._tick < duration("page-light-tick") - 8 and self._front < 1.0:
            return
        self._tick, front, n, at = 0, self._front * (1.0 + self.BAND), self.STEPS, self._at
        if reduced:
            now = dict.fromkeys(at, int(self._front * n))
        else:
            now = {place: min(n, max(0, int((front - way) / self.BAND * n + 1e-6))) for place, way in self._ways.items()}
        self.stepped = [place for place, k in now.items() if k != at[place]]
        self._at = now
        if self.stepped:
            self.on_frame(None)
        if self._front >= 1.0 and self._ways is not None:
            self.arrived()

    def arrived(self):
        """The light is across, or nobody waits for it any more: everything at full."""
        going, short = self._crossing, self._ways is not None and min(self._at.values()) < self.STEPS
        self._ways = self._crossing = None
        self.stepped, self.late, self._awaited = (), set(), {}
        if self._hurry is not None:
            self._hurry.stop()
            self._hurry = None
        if going is not None:
            going.on_end = None
            going.stop()
            if short:
                self.on_frame(None)

    @property
    def arriving(self):
        return self._ways is not None

    def up(self, place):
        """How far a place the light brings up from nothing has come, 0..1."""
        return self._at.get(place, 0) / self.STEPS

    def dim(self, place):
        """How much of its light a place still lacks while the page opens (0: none)."""
        k = self._at.get(place, self.STEPS) / self.STEPS if self._ways is not None else 1.0
        return (1.0 - self.DIM) * (1.0 - k)

    def glint(self, place):
        """The light itself, 0..1, as it passes over a place."""
        if self._ways is None or clock().mode.reduced:
            return 0.0
        return math.sin(math.pi * self._at.get(place, 0) / self.STEPS)

    def begin(self, eye, reach):
        """(Asked again while it runs: nothing new, one wave a wait.)"""
        if self._ways is not None:                  # (the opening's light is on its way: that one lights these too)
            self.began = clock().now()
        elif self.began is None:
            self.eye, self.reach, self.began = eye, max(1.0, reach), clock().now() + duration("usher-wait")
            self._wave = clock().animate(duration("usher-wait") + duration("usher-wave"), self._waved, points="linear",
                                         kind="fade", owner=self.owner)

    def _waved(self, _v):
        if self.began is not None and clock().now() >= self.began:
            self.on_frame(None)

    def land(self, keys):
        now = clock().now()
        for key in keys:
            self.born.setdefault(key, now)
        if self._lit is not None and self._lit.alive:
            self._lit.on_done = None
            self._lit.stop()
        self._lit = clock().animate(duration("usher-light"), lambda _v: self.on_frame(tuple(self.born)),
                                    on_done=self._rest, kind="fade", owner=self.owner)

    def over(self):
        """Nothing is missing any more: the wave stops where it is."""
        self.began = None
        if self._wave is not None and self._wave.alive:
            self._wave.stop()

    def light(self, key):
        """How far the content of `key` has come up: 0.35 in its first frame (it can be read at once), then to 1."""
        at = self.born.get(key)
        if at is None:
            return 1.0
        ms = duration("usher-light")
        t = (clock().now() - at) / (min(ms, theme.FAST) if clock().mode.reduced else ms)
        if t >= 1.0 or freeze.frozen() or self._lit is None or not self._lit.alive:
            return 1.0
        return 0.35 + 0.65 * ease(t)

    REST = 0.33                                     # the light of an empty place the wave isn't over

    def place(self, x, y):
        """The light on an empty place at (x, y): up as the wave reaches it, then at rest again (`REST`)."""
        rest = self.REST
        if self.began is None or freeze.frozen() or self._wave is None or not self._wave.alive:
            return rest
        front = max(0.0, clock().now() - self.began) / duration("usher-wave") * 1.4
        k = (front - math.hypot(x - self.eye[0], y - self.eye[1]) / self.reach) / 0.4
        return rest if k <= 0 else rest + (1 - rest) * k if k < 1 else max(rest, 2.0 - k)

    def _rest(self):
        keys = tuple(self.born)
        self.born.clear()
        self.on_frame(keys)


GLOW = 10                                       # px the pulse's glow reaches (theme.SHADOWS["bar-dot"]: blur 10)


class Spinner(QWidget):
    """A painted busy mark. `pulse`: the bottom bar's dot (7 px, the accent with its glow; its opacity 1 → .35 → 1 in
    1.4 s, ease-in-out: the mock's `.foot .dot.busy`); `spin`: an arc turning once in 1.2 s, linear (the mining mark).
    `set_running(True)` starts it; it is on the clock only while running, shown and its window not minimised; reduced
    motion and the freeze switch show it still. Not running: a faint dot (pulse) or nothing (spin)."""

    DOT = 7

    def __init__(self, kind="pulse", parent=None, size=None, period=None):
        super().__init__(parent)
        self.kind = kind
        self.period = period or ("footer-pulse" if kind == "pulse" else "mining-spin")     # its `MOTION` token
        self.running = False
        self.phase = 0.0
        self._anim = None
        self._watched = None
        side = size or (self.DOT + 2 * GLOW if kind == "pulse" else 14)   # room for the glow (2σ: its last 2 %)
        self.setFixedSize(side, side)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        clock().mode.changed.connect(self._sync)

    def set_running(self, on):
        on = bool(on)
        if on == self.running:
            return
        self.running = on
        self._sync()
        self.update()

    @property
    def on_clock(self):
        return self._anim is not None and self._anim.alive

    def _wanted(self):
        if not self.running or freeze.frozen() or clock().mode.reduced or not self.isVisible():
            return False
        top = self.window()
        return not (top is not None and top.isMinimized())

    def _sync(self, *_args):
        if sip.isdeleted(self):
            return
        if self._wanted():
            if not self.on_clock:
                self._anim = clock().animate(duration(self.period), self._on_frame, kind="loop", repeat=True, owner=self)
        elif self._anim is not None:
            self._anim.stop()
            self._anim = None
            self.phase = 0.0
            self.update()

    def _on_frame(self, phase):
        self.phase = phase
        self.update()

    def showEvent(self, event):
        super().showEvent(event)
        top = self.window()
        if top is not self._watched and top is not None:
            if self._watched is not None and not sip.isdeleted(self._watched):
                self._watched.removeEventFilter(self)
            top.installEventFilter(self)
            self._watched = top
        self._sync()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._sync()

    def eventFilter(self, obj, event):
        if obj is self._watched and event.type() in (QEvent.Type.WindowStateChange, QEvent.Type.Hide,
                                                    QEvent.Type.Show):
            QTimer.singleShot(0, self._sync)
        return False

    def pulse_opacity(self):
        """The dot's opacity at this phase: 1 → .35 at the half → 1, each half on CSS's ease-in-out."""
        if not self.on_clock:
            return 1.0
        half = self.phase * 2.0
        if half < 1.0:
            return 1.0 - 0.65 * ease(half, theme.EASE_IN_OUT)
        return 0.35 + 0.65 * ease(half - 1.0, theme.EASE_IN_OUT)

    def paintEvent(self, _event):
        c = style.colours()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(self.rect())
        if self.kind == "pulse":
            dot = QRectF(0, 0, self.DOT, self.DOT)
            dot.moveCenter(r.center())
            if self.running:
                p.setOpacity(self.pulse_opacity())
                from app.qt import shadow
                shadow.paint(p, dot, "bar-dot")
                p.setBrush(style.qcolor(c["accent"]))
            else:
                p.setBrush(style.qcolor(c["ink-faint"]))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(dot)
        elif self.running:
            spin_arc(p, r, self.phase if self.on_clock else None, style.qcolor(c["accent"]))
        p.end()


def spin_arc(p, r, phase, colour, width=None):
    """The spin's arc in `r` (a 270° accent arc, round-capped): turned to `phase` (0–1), or None — still, its gap at the
    top right (Reduced motion, the freeze switch). One look for a `Spinner` and a mark a painted view turns itself (a
    pressed row's, round 8 row 45: `Turn`; the phase strip's ring). `width`: the pen's (the side's eighth by default)."""
    from PyQt6.QtGui import QPen
    pen = QPen(colour, width or max(1.5, r.width() / 8))
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    inset = pen.widthF()
    arc = r.adjusted(inset, inset, -inset, -inset)
    p.drawArc(arc, -int(phase * 360 * 16) if phase is not None else 90 * 16, 270 * 16)


class Turn(Spinner):
    """A spin's phase for a view that paints its own turning mark (round 8 row 45: a pressed pill in the rows, the known
    count's glint): the spinner's clock and rules — on the clock only while running, shown
    and its window not minimised; still under Reduced motion and the freeze switch (`phase` None) — and nothing painted
    of its own. `on_frame()` after each frame asks the view to repaint only what turns. A child of the view, 0 × 0,
    shown. `period`: a `MOTION` token (the spin's by default)."""

    def __init__(self, parent, on_frame, period=None):
        super().__init__("spin", parent, period=period)
        self.setFixedSize(0, 0)
        self._told = on_frame

    @property
    def turning(self):
        """The phase to paint (0–1), or None: still."""
        return self.phase if self.on_clock else None

    def _on_frame(self, phase):
        self.phase = phase
        self._told()

    def paintEvent(self, _event):
        pass
