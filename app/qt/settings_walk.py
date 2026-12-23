"""Walking the setup route on the page (the Settings revamp, S4; BUILD-PLAN § 2 and § 5.2's calls 14–16; DESIGN-LANGUAGE
§ 2.1 *Walking it*; r7's walk shots). Setup again is the page's own chapters, walked one at a time — the first run keeps
its own wizard (`first_run`), and the wizard's Anki Miner page and the sort's *Change folders…* still open it.

- **The route's progress** (`read` · `write` · `states` · `resume_at`): local data, `settings_route.json` in the local
  data folder — never settings.json, never exported. `{"done": [the chapters a walk answered], "at": the chapter a walk
  was left at, or None}`. No file yet: a profile whose setup is done (`onboarding_completed`, an upgrader too) shows all
  eight answered; one whose setup never finished starts at the first. Read on a worker after the page's first build
  turn (`SettingsPage.after_first_build`): until it lands, every stone shows answered, as S3 drew them. Written on a
  worker; the newest write wins (`write`'s `seq`); read and written under one lock (a read beside a write's replace
  made it fail on Windows), another program holding the file a moment waited out (`REPLACE_WAITS`).
- **`Walk`** (the page's, one): *▶ Walk it again* / *▶ Carry on* (`start`) shows one chapter, the route pinned over it
  (`WalkHead`: the stones small, names only, and ✕) where the search stood, and *n of 8 · ‹ Back · Next ›* under the
  chapter (`WalkFoot`, the chapter slab's last line; Next is the iris-filled button naming the next stop, *✓ Done* on
  the last). The page asks `chapter` for what shows: that chapter's slab alone, its fold shut, no act leads, the list
  with that chapter lit. Next marks the chapter answered; ✕, Esc and Back leave the walk where it is (*Carry on*
  resumes there): the head is an overlay registered with the shell's router (`register_overlay`), so it binds no key.
  The list and its Settings · Tools switch stay live: a press there is a click-away — the walk left, the press gone
  where it was pressed (`go_to`, `set_side`; 3.0.28.1 turned them off and the page read as frozen).
- **Walking writes no setting itself**: a choice in the chapter is the page's row, written through the settings service
  as anywhere — only what is pressed.
"""
import itertools
import json
import os
import threading
import time

from PyQt6 import sip
from PyQt6.QtCore import QObject, QTimer, Qt
from PyQt6.QtWidgets import QApplication, QHBoxLayout, QLabel, QPushButton, QToolButton, QWidget

from app import theme
from app.qt import applog, bridge, style
from app.qt import settings_catalog as catalog
from app.qt import settings_controls as sc
from app.qt import settings_frame as frame
from app.qt import settings_strings as S

STATE_FILE = "settings_route.json"
STATE_VERSION = 1
_LOCK = threading.Lock()        # the one writer, and every read in this process: a read holding the file open made
#                                 the write's replace fail on Windows (PermissionError, the step lost; as needs.py)
_WRITTEN = {}                   # path -> the newest `seq` written there (an older write landing late is dropped)
REPLACE_WAITS = (0.01, 0.03, 0.1, 0.25)   # s: another program (a virus scan, a sync) reading the file as it is
#                                            replaced — waited out, then the write fails as before
_SEQ = itertools.count(1)


# --- the route's progress (Qt-free) --------------------------------------------------------------------------------- #
def state_path():
    from app import path_utils
    return os.path.join(path_utils.get_local_data_path(), STATE_FILE)


def _clean(data):
    """The progress as kept: the route's own chapters only, in its order; `at` one of them or None."""
    done = data.get("done") if isinstance(data.get("done"), list) else []
    at = data.get("at")
    return {"done": [c for c in catalog.ROUTE if c in done], "at": at if at in catalog.ROUTE else None}


def read(path=None):
    """(A worker.) The route's progress, or None when there is none yet (no file, unreadable, not ours)."""
    try:
        with _LOCK, open(path or state_path(), encoding="utf-8") as f:     # (never while `write` replaces it)
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("version") != STATE_VERSION:
        return None
    return _clean(data)


def write(progress, seq=None, path=None):
    """(A worker.) The progress kept, atomically (a crash mid-write leaves the old file). `seq`: a write older than the
    newest one written already is dropped (two quick presses' workers may land out of order). -> True when written."""
    path = path or state_path()
    with _LOCK:
        if seq is not None and seq <= _WRITTEN.get(path, 0):
            return False
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(dict(_clean(progress), version=STATE_VERSION), f)
            f.flush()
            os.fsync(f.fileno())
        for wait in REPLACE_WAITS + (None,):
            try:
                os.replace(tmp, path)
                break
            except PermissionError:
                if wait is None:
                    raise
                time.sleep(wait)
        if seq is not None:
            _WRITTEN[path] = seq
    return True


def setup_done(settings):
    """Setup finished once (the first run's wizard, or 2.x's brought over)."""
    return (settings or {}).get("onboarding_completed") is True


def begun(progress, settings):
    """The progress a first walk starts from when none is kept: a finished setup's eight answered, else none."""
    if progress is not None:
        return _clean(progress)
    return {"done": list(catalog.ROUTE) if setup_done(settings) else [], "at": None}


def resume_at(progress, settings, steps):
    """The chapter *Carry on* goes to — the one a walk was left at, else the first of `steps` (the route's chapters
    shown now) not answered yet — or None when every one is (the button says *Walk it again*)."""
    if progress is None:
        return None if setup_done(settings) or not steps else steps[0]
    if progress.get("at") in steps:
        return progress["at"]
    done = set(progress.get("done") or ())
    return next((c for c in steps if c not in done), None)


def states(progress, settings, ring=None):
    """{chapter: 'cut' | 'ring' | 'rock'} for the route's eight: answered · `ring` (the chapter walked now, or the one
    *Carry on* goes to) · to come."""
    done = set(begun(progress, settings)["done"])
    return {c: "ring" if c == ring else "cut" if c in done else "rock" for c in catalog.ROUTE}


# --- walking it on the page ----------------------------------------------------------------------------------------- #
def _px(n):
    return round(n * theme.text_factor(style.current()[1]))


class WalkHead(QWidget):
    """The route pinned over the chapter walked (the stones small, names only; a press walks to that stone's chapter)
    and ✕ at its right. An overlay: the router's Esc and Back close it (`close`), as ✕ does — its close leaves the
    walk."""

    def __init__(self, walk, parent=None):
        super().__init__(parent)
        self.walk = walk
        self.setObjectName("settingswalkhead")
        self.setAccessibleName(S.WALK_NAME)
        line = QHBoxLayout(self)
        self.route = frame.Route(catalog.ROUTE, self, compact=True)
        self.route.pressed.connect(walk.go)
        line.addWidget(self.route, 1)
        self.cross = QToolButton(self)
        self.cross.setText(S.WALK_CLOSE)
        self.cross.setAccessibleName(S.WALK_CLOSE_NAME)
        self.cross.setToolTip(S.WALK_CLOSE_TIP)
        self.cross.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.cross.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cross.clicked.connect(lambda _c=False: self.close())
        line.addWidget(self.cross, 0, Qt.AlignmentFlag.AlignTop)
        self.restyle()

    def restyle(self):
        top, side, _bottom = theme.SPACING["settings-main"]
        self.layout().setContentsMargins(_px(side), _px(top), _px(side), _px(theme.SPACING["settings-slab-gap"]))
        self.layout().setSpacing(_px(16))
        self.route.restyle()

    def closeEvent(self, event):
        super().closeEvent(event)
        if event.isAccepted():
            self.walk.leave()


class WalkFoot(QWidget):
    """*n of 8* at the left; *‹ Back* and Next (the iris-filled button: the next stop's name ›, *✓ Done* on the last) at
    the right — the walked chapter's last line, under a rule."""

    def __init__(self, walk, parent=None):
        super().__init__(parent)
        self.setObjectName("settingswalkfoot")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        line = QHBoxLayout(self)
        self.step = QLabel(self)
        self.step.setObjectName("settingsstate")
        line.addWidget(self.step)
        line.addStretch(1)
        self.back = sc.Door(S.WALK_BACK, tooltip=S.WALK_BACK_TIP, parent=self)
        self.back.clicked.connect(lambda _c=False: walk.step(-1))
        line.addWidget(self.back)
        self.next = QPushButton(self)
        self.next.setProperty("kind", "primary")
        self.next.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.next.setCursor(Qt.CursorShape.PointingHandCursor)
        self.next.clicked.connect(lambda _c=False: walk.step(1))
        line.addWidget(self.next)
        self.restyle()

    def restyle(self):
        top, side = theme.SPACING["settings-slab-pad"]
        self.layout().setContentsMargins(_px(side), _px(18), _px(side), _px(top) - _px(6))
        self.layout().setSpacing(_px(12))

    def show_step(self, n, total, following):
        """Step `n` of `total`; `following`: the next stop's chapter, None on the last."""
        self.step.setText(S.WALK_STEP.format(n=n, total=total))
        self.back.setVisible(n > 1)
        words = S.WALK_DONE if following is None else S.WALK_NEXT.format(name=S.ROUTE_NAMES[following])
        tip = S.WALK_DONE_TIP if following is None else S.WALK_NEXT_TIP.format(section=S.SECTIONS[following])
        self.next.setText(words)
        self.next.setToolTip(tip)
        self.next.setAccessibleName(words)


class Walk(QObject):
    """The page's walk. `chapter`: the chapter walked now, None while not walking. `progress`: the route's progress as
    read (None: none kept yet), `loaded` once the read landed."""

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.chapter = None
        self.progress = None
        self.loaded = False
        self.head = self.foot = None
        self._path = None                     # the progress file's path, named once on this thread

    # --- the progress ------------------------------------------------------------------------------------------- #
    def load(self):
        """The progress read on a worker (the page's first reads: after its first build turn)."""
        path = self._where()
        if path is None:
            self.loaded = True                # (no place to read: every stone answered, as S3 drew them)
            return
        bridge.run_in_worker(read, path, then=self._loaded,
                             failed=lambda info: applog.log("settings", f"the route's progress not read: {info[1]}"))

    def _where(self):
        """The progress file's path, named here (never on a worker: a test's root may have moved by then); None when the
        local data folder can't be made — the walk still walks, nothing kept."""
        if self._path is None:
            try:
                self._path = state_path()
            except Exception as e:                                # noqa: BLE001 — the walk never stops on its file
                applog.log("settings", f"the route's progress has no place: {e!r}")
        return self._path

    def _loaded(self, progress):
        if sip.isdeleted(self) or sip.isdeleted(self.page):
            return
        if self.progress is None:
            self.progress = progress
        elif progress is not None:            # a walk begun before the read landed: what both hold is answered,
            self.progress["done"] = [c for c in catalog.ROUTE  # and the walk's own place is the newer
                                     if c in progress["done"] or c in self.progress["done"]]
            if self.chapter is None and self.progress.get("at") is None:
                self.progress["at"] = progress.get("at")
            self._keep()
        self.loaded = True
        self.page._show_route()

    def _keep(self):
        path = self._where()
        if path is None:
            return
        bridge.run_in_worker(write, dict(self.progress), next(_SEQ), path,
                             failed=lambda info: applog.log("settings", f"the route's progress not kept: {info[1]}"))

    def steps(self):
        """The route's chapters the page shows now (Card look with 順 off shows nothing: never walked to) — read from
        their list lines, which each visibility pass shows or hides by the same rule (`_show_section`): a pass asks each
        row's rule once, never again here."""
        return [c for c in catalog.ROUTE if c in self.page.nav and not self.page.nav[c].isHidden()]

    def resumes(self):
        """The chapter *Carry on* goes to, or None (*Walk it again*). Before the read lands: None, as S3 drew it."""
        if not self.loaded and self.progress is None:
            return None
        return resume_at(self.progress, self.page._settings(), self.steps())

    def states(self, steps=None):
        """The route's stones: {} (every one answered) until the read lands; walking, the chapter walked is the ring."""
        if not self.loaded and self.chapter is None:
            return {}
        settings = self.page._settings()
        ring = self.chapter or (resume_at(self.progress, settings, steps if steps is not None else self.steps())
                                if self.loaded or self.progress is not None else None)
        return states(self.progress, settings, ring)

    def route_view(self):
        """(*Carry on* or not, the stones' states) for the page's route — the chapters shown asked once."""
        if not self.loaded and self.progress is None:
            return False, {}
        steps = self.steps()
        return resume_at(self.progress, self.page._settings(), steps) is not None, self.states(steps)

    # --- walking ------------------------------------------------------------------------------------------------ #
    def start(self):
        """*▶ Walk it again* (from the first chapter) or *▶ Carry on* (where the walk was left)."""
        steps = self.steps()
        if self.chapter is not None or not steps:
            return
        self.progress = begun(self.progress, self.page._settings())
        if self.page.search.edit.text():      # (a typed search still waiting too: `SettingsPage._searched`)
            self.page.search.edit.clear()     # (the search hides while walking: what it hid shows again first)
        self.go(self.resumes() or steps[0])

    def go(self, chapter):
        """Walk to `chapter` (a step, a press on the pinned route): it alone shown, the foot under it, the page at its
        top. A chapter the page doesn't show now: nothing."""
        steps = self.steps()
        if chapter not in steps or chapter == self.chapter:
            return
        page = self.page
        entering = self.chapter is None
        had = QApplication.focusWidget()      # the keyboard's place: kept on the button pressed, or Next on entering
        keys = (had if self.foot is not None and had in (self.foot.back, self.foot.next)
                else None if not entering or had is not page.route.walk_button else "next")
        self.chapter = chapter
        if self.progress is None:
            self.progress = begun(None, page._settings())
        self.progress["at"] = chapter
        self._keep()
        if entering:
            self._enter()
        page._finish_build_of(chapter)
        slab = page.slabs.get(chapter)
        if slab is not None:                  # the foot: the chapter's last line (before the slab's closing stretch)
            box = slab.layout()
            box.insertWidget(box.count() - 1, self.foot)
            self.foot.show()
        page._let_go()
        page._refresh_visibility(anchor=None, fallback=False)       # (its `_show_route` shows the foot's step)
        page.scroll.verticalScrollBar().setValue(0)
        if page.built:
            self.order_tabs()
        else:
            page._tab_order()                 # (built late rows in the page's order first; it orders the foot after)
        if keys is not None:                  # (moved into another slab: the keyboard keeps its place)
            button = self.foot.next if keys == "next" or not self.foot.back.isVisible() else keys
            button.setFocus(Qt.FocusReason.TabFocusReason)

    def _show_foot(self, steps):
        """*n of N* and Next's stop, from the chapters shown now (a write — Connect's switch, a language — moves them)."""
        if self.chapter not in steps:
            return
        i = steps.index(self.chapter)
        self.foot.show_step(i + 1, len(steps), steps[i + 1] if i + 1 < len(steps) else None)

    def step(self, by):
        """Next (`by` 1: this chapter answered; past the last, the walk is done) or Back (-1)."""
        if self.chapter is None:
            return
        steps = self.steps()
        i = steps.index(self.chapter) if self.chapter in steps else -1
        if by > 0 and self.chapter not in self.progress["done"]:
            self.progress["done"] = [c for c in catalog.ROUTE if c in self.progress["done"] or c == self.chapter]
        if by > 0 and i + 1 >= len(steps):
            self.progress["at"] = None        # walked to its end: *Walk it again* next time
            self._keep()
            self.head.close()                 # (its close leaves the walk)
            return
        to = steps[max(0, min(len(steps) - 1, i + by))]
        if to == self.chapter:                # (Back on the first: nothing)
            return
        self.go(to)

    def leave(self):
        """✕, Esc, Back or *✓ Done*: all settings again, the page at its top (the route there says *Carry on* when the
        walk was left part-way). The progress is kept as it stands."""
        if self.chapter is None:
            return
        page = self.page
        self.chapter = None
        had = QApplication.focusWidget()
        held = had is not None and any(p is not None and p.isAncestorOf(had) for p in (self.head, self.foot))
        if self.head is not None and not self.head.isHidden():
            self.head.hide()
        if self.foot is not None:
            self.foot.hide()
        page.top.setVisible(True)
        page._refresh_visibility(anchor=None, fallback=False)
        page.scroll.verticalScrollBar().setValue(0)
        if held:                              # the keyboard back on the route's button (*Carry on* / *Walk it again*)
            page.route.walk_button.setFocus(Qt.FocusReason.TabFocusReason)

    def _enter(self):
        page = self.page
        if self.head is None:
            self.head = WalkHead(self, page)
            page.right.insertWidget(page.right.indexOf(page.top), self.head)
            register = getattr(page.shell, "register_overlay", None)
            if register is not None:
                register(self.head)           # Esc and Back close it (the router), never bound here
            self.foot = WalkFoot(self)
        page.top.setVisible(False)
        self.head.show()                      # (the list stays live, the walk's chapter lit: a press there leaves)

    def show_route(self):
        """The pinned route's stones as the progress says (the page's `_show_route`, while walking)."""
        if self.head is not None and self.chapter is not None:
            steps = self.steps()
            self.head.route.show_answers([(c, "") for c in catalog.ROUTE], self.states(steps))
            for chapter, stone in self.head.route.stones.items():
                if stone.isHidden() == (chapter in steps):  # a stop the walk can't go to isn't drawn (Card, 順 off)
                    stone.setVisible(chapter in steps)
            self._show_foot(steps)
            if self.chapter not in steps:                    # a write hid the chapter walked (順 turned off on Card)
                QTimer.singleShot(0, self._lost)

    def _lost(self):
        if sip.isdeleted(self) or self.chapter is None or self.chapter in self.steps():
            return
        steps = self.steps()
        later = [c for c in steps if catalog.ROUTE.index(c) > catalog.ROUTE.index(self.chapter)]
        if later:
            self.go(later[0])
        else:
            self.head.close()

    def order_tabs(self):
        """Tab from the chapter's last control to *‹ Back*, then Next (the page's own chain ends each slab at its
        Reset: the fold is shut while walking, so its controls are skipped)."""
        slab = self.page.slabs.get(self.chapter) if self.chapter else None
        if slab is None or self.foot is None:
            return
        QWidget.setTabOrder(slab.reset, self.foot.back)
        QWidget.setTabOrder(self.foot.back, self.foot.next)

    def restyle(self):
        for part in (self.head, self.foot):
            if part is not None:
                part.restyle()
