"""An opened title's wide art on Finished (FIN-ART): which picture, made once off the window's thread, kept for the next
opening. `night.py` turns the picture into its panel's night; `wall.py` paints what `TitleArt.of` hands it.

- **The picture:** its AniList banner or its video's large frame when one is here, else its own cover, else the cover's two
  colours. A banner that isn't here yet is asked for once the title is open (`covers_online.Fetcher.wide`, under *Covers*)
  and waits for the next opening: no picture changes under the eye.
- **Fast by what it keeps:** the last `HELD` as they are painted, whole device pixels; and on disk, as `night.make` gave
  them, one file each in the kept pictures' folder (`<local data>/first_covers/art-*.jpg`, `KEPT_MB`, the longest unused out
  first: the folder can be thrown away at any time). A title under the hand has its kept one read, so an opening shows it
  from its first frame; nothing is made or asked for before a title is opened.
- **Beside the opening:** made from the press on, and on the screen before it is written to disk.
- **One at a time:** a worker makes what was asked last; what isn't wanted any more lands in nothing.
"""
import hashlib
import json
import os
import sys
import weakref
from collections import OrderedDict, namedtuple

from PyQt6 import sip
from PyQt6.QtCore import QObject, QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPixmap

from app import theme
from app.qt import covers, motion, night

HELD = 2                                        # pictures as painted, in memory (about 9 MB each on a 4K screen)
KEPT_MB = 24                                    # ... and as made, on disk (about 0.3 MB each)
QUALITY = 98                                    # of 100: within 1 of 255 on the average, in the dark too
NEAR_MS = 60                                    # the hand rests this long on a title before its kept art is read
SETTLE_MS = 120                                 # ... and a window this long at a size before the art is made for it
CUT = 8                                         # px: the cover's shadow on the art beside it
SHOWN = weakref.WeakSet()                       # the walls' arts (*Remove downloaded covers*)
VIDEOS = ("youtube", "bilibili")                # whose cover is a frame of 16:9: shown whole

# a panel: its size, its cover's and its clear part's width (px), the screen's ratio, the text size, the stone's colour,
# the panel's own, the lower edge's light, the corners
Look = namedtuple("Look", "w h cover clear dpr f ground night lip radius")


def clear_part(w, h, f, video):
    """The width at a panel's right that no words stand in: the picture's own. A narrow window keeps room for the words."""
    return round(min(h * 16 / 9 + 16 * f, w * .4) if video else min(night.CLEAR * f, w / 3))


def is_video(ref):
    return ref is not None and ref.source in VIDEOS


class TitleArt(QObject):
    """One wall's. `changed()`: the art of what stands open came, or came up a little more."""

    def __init__(self, view, changed):
        super().__init__(view)
        self.view, self.changed = view, changed
        self.held = OrderedDict()               # (row key, its cover's record) -> (QPixmap, Look, what it was made from)
        self.look, self.lit = None, 1.0
        self.key = None                         # what stands open
        self.keeping = 0                        # made ones on their way to the disk: tests
        self.made = 0                           # pictures made (not read) this session: tests, the bench
        self._turn, self._running, self._next = 0, False, None
        self._asking, self._ask_next = False, None
        self._rise = self._rising = None
        self._stale = set()                     # its banner came meanwhile: let go as it closes
        self._early = set()                     # it came while its title was closing: shown from its next opening
        self._near = QTimer(self, singleShot=True, interval=NEAR_MS, timeout=self._read_near)
        self._settle = QTimer(self, singleShot=True, interval=SETTLE_MS, timeout=self._again)
        self._near_row, self._open_row = None, None
        SHOWN.add(self)

    # --- what the wall asks ------------------------------------------------------------------------------------------ #
    def set_look(self, look):
        if look != self.look:
            self.look = look                    # (its clear part: each title's own, `_look`)
            if self.key is not None:
                self._settle.start()            # (the art it has is drawn at the new size meanwhile)

    def _look(self, row):
        look = self.look
        return look._replace(clear=clear_part(look.w, look.h, look.f, is_video(row.cover)))

    def of(self, row):
        """(its picture, whether it is as large as its panel, how far its light is up), or None."""
        key = (row.key, row.cover)
        got = self.held.get(key)
        return None if got is None or key in self._early else (got[0], got[1] == self._look(row), self.lit if key == self._rising else 1.0)

    def open(self, row):
        """`row`'s title opens (None: what stood open closes). Its art is read, or made, from the press on, beside the
        opening: it comes up as soon as it is there."""
        self.key, self._open_row = None if row is None else (row.key, row.cover), row
        if row is not None:
            self._early.discard(self.key)
            if self.key in self.held:
                self.held.move_to_end(self.key)
            self._want(row, make=True)

    def stands(self):
        """The opening, or the closing, is over: what stands is looked at again (its picture may have changed), its banner
        asked for where it has none; one that closed is let go when its banner came meanwhile."""
        if self._open_row is not None:
            self._want(self._open_row, make=True, ask=True)
        for key in self._stale - {self.key}:
            self._stale.discard(key)
            self.held.pop(key, None)
        self._early.clear()
        self._let_go()

    def follow(self, row):
        """The open title as a newer view tells it: another cover is another picture."""
        if row is not None and self.key is not None and (row.key, row.cover) != self.key:
            self.open(row)
            self._settle.start()

    def near(self, row):
        """The hand or the keyboard is on `row`: its art read, if it is kept."""
        self._near_row = row
        if row is None or (row.key, row.cover) in self.held:
            self._near.stop()
        else:
            self._near.start()

    def drop(self):
        """The downloaded pictures are gone: nothing held; what stands open gets what is still here."""
        if sip.isdeleted(self):
            return                              # (a closed window's)
        row = self._open_row
        self.clear()
        if row is not None:
            self.open(row)
            self._settle.start()
        self.changed()

    def clear(self):
        """Another library: nothing held, nothing on its way lands."""
        self._turn += 1
        self._stop_rise()
        self._near.stop()
        self._settle.stop()
        self.held.clear()
        self._stale.clear()
        self._early.clear()
        self.key = self._next = self._ask_next = self._near_row = self._open_row = None

    # --- made and read, one at a time --------------------------------------------------------------------------------- #
    def _read_near(self):
        if self._near_row is not None and (self._next is None or not self._next[1]):
            self._want(self._near_row, make=False)

    def _again(self):
        if self._open_row is not None:
            self._want(self._open_row, make=True, ask=True)

    def _want(self, row, make, ask=False):
        if self.look is not None:
            self._next = (row, make, ask)
            self._go()

    def _go(self):
        if self._running or self._next is None:
            return
        from app.qt import bridge
        from app.services import window_idle
        (row, make, ask), self._next = self._next, None
        self._running, key, look, turn = True, (row.key, row.cover), self._look(row), self._turn
        had = self.held.get(key)
        had = had[2] if had is not None and had[1] == look else None
        bridge.run_in_worker(_picture, row.work_id, row.cover, row.cover_title, look, make, had, _where(),
                             then=lambda got: self._landed(row, key, look, turn, ask, got),
                             failed=lambda info: self._failed(info), tier=window_idle.T1)

    def _failed(self, info):
        print(f"A title's wide art couldn't be made: {info[1]!r}")
        self._done()

    def _done(self):
        self._running = False
        self._go()

    def _landed(self, row, key, look, turn, ask, got):
        keep = None
        if turn == self._turn and got is not None:
            image, source, wide, keep = got
            self.made += keep is not None
            if image is not None and look == self._look(row):
                fresh = key not in self.held
                self.held[key] = (QPixmap.fromImage(image), look, source)
                self.held.move_to_end(key)
                self._let_go(key)
                if key != self.key:
                    if fresh and any(x.key == key[0] for x in self.view.panels):
                        self._early.add(key)
                else:
                    if fresh:
                        self._come_up(key)
                    self.changed()
            if ask and not wide and key == self.key:
                self._ask(row, turn)
        if keep is not None:                        # (nobody waits for the file: the next title's art goes first)
            from app.qt import bridge
            from app.services import window_idle
            self.keeping += 1
            bridge.run_in_worker(_keep, *keep, then=lambda _: self._kept(), failed=lambda _info: self._kept(),
                                 tier=window_idle.T2)
        self._done()

    def _kept(self):
        self.keeping -= 1

    def _let_go(self, new=None):
        """The longest unused past `HELD` go; one whose title still stands in the wall, or closes, stays."""
        stay = {self.key, new} | {k for k in self.held if k[0] in {x.key for x in self.view.panels}}
        for old in [k for k in self.held if k not in stay][:max(0, len(self.held) - HELD)]:
            del self.held[old]

    def _come_up(self, key):
        """The first time: out of the dark, as light. With less motion it is simply there."""
        def step(v):
            self.lit = v
            self.changed()
        self._stop_rise()
        self.lit, self._rising = 0.0, key
        self._rise = motion.clock().animate(theme.MOTION["title-art"], step, owner=self.view)

    def _stop_rise(self):
        if self._rise is not None:
            self._rise.stop()
        self._rise = self._rising = None

    # --- the banner, for the next opening ------------------------------------------------------------------------------ #
    def _ask(self, row, turn):
        self._ask_next = (row, turn)
        if self._asking or covers.fetcher() is None:
            return
        from app.qt import bridge
        from app.services import window_idle
        (row, turn), self._ask_next, self._asking = self._ask_next, None, True
        bridge.run_in_worker(_ask_wide, row.work_id, row.cover, row.cover_title, self._look(row), covers.fetcher(), _where(),
                             then=lambda came: self._asked(row, turn, came),
                             failed=lambda _info: self._asked(row, turn, False), tier=window_idle.T2)

    def _asked(self, row, turn, came):
        self._asking = False
        key = (row.key, row.cover)
        if came and turn == self._turn:
            if key == self.key:
                self._stale.add(key)
            else:
                self.held.pop(key, None)
        if self._ask_next is not None:
            self._ask(*self._ask_next)


def _where():
    return covers._where["language"], covers._where["data_dir"], covers._online["resolve"]


# --- a worker's --------------------------------------------------------------------------------------------------------- #
def _want_of(work_id, resolve):
    """What the store knows of the title, its AniList number and its video's id among it, or None."""
    return next(iter(resolve([work_id])), None) if work_id is not None and resolve is not None else None


def _file(ref, want, language, data_dir):
    """-> (the file its art is made from, whether that is its wide picture), or (None, False)."""
    from app.services import covers as disk, covers_online
    path = covers_online.wide_kept(language, want) if want is not None else None
    if path is not None:
        return path, True
    path = covers._file_of(ref, language, data_dir) if ref is not None and covers.showable(ref) else None
    return (path, False) if path is not None and disk.on_disk(path) else (None, False)


def _picture(work_id, ref, title, look, make, had, where):
    """-> (the picture as the wall paints it, what it was made from, whether that is its wide picture, what is to be kept
    (`_keep`) when it was made now), or None. No picture when it is the one the wall has (`had`), or none is kept and
    `make` is False."""
    language, data_dir, resolve = where
    want = _want_of(work_id, resolve)
    path, wide = _file(ref, want, language, data_dir)
    source = [path, *_stat(path)] if path else [title]
    if source == had:
        return None, source, wide, None
    video = is_video(ref)
    kept = _kept(look, source, video)
    image, keep = _read_kept(kept), None
    if image is None:
        if not make:
            return None
        image = _make(path, title, look, video)
        keep = kept, image
    return _dress(image, look), source, wide, keep


def _ask_wide(work_id, ref, title, look, fetcher, where):
    """-> whether a wide picture came; its art is then made and kept."""
    want = _want_of(work_id, where[2])
    if want is None or fetcher.wide(want) is None:
        return False
    got = _picture(work_id, ref, title, look, True, None, where)
    if got is not None and got[3] is not None:
        _keep(*got[3])
    return got is not None


def _stat(path):
    st = os.stat(path)
    return st.st_size, st.st_mtime_ns


def _place(look, kind, image):
    """The panel for `night.make`, in px at the standard text size."""
    f = look.f
    screen = look.dpr * f
    return night.Place(look.w / f, look.h / f, look.cover / f, look.clear / f, night.scale_for(image, look.h / f, screen)), \
        screen


def _make(path, title, look, video):
    got = covers._read_file(path) if path else None
    image = got[0].read() if got is not None else QImage()
    if image.isNull():                          # (a broken picture: as if it had none)
        image, kind = _two_colours(title), "wide"
    else:
        image = night.unbarred(image) if video else image
        kind = night.kind_of(image)
    place, screen = _place(look, kind, image)
    _x, wide, _high, _up = night.laid((image.width(), image.height()), kind, place.w, place.h, place.clear, screen, .5)
    at, down = night.subject(image, min(1, place.clear / wide))
    made = night.make(image, place, screen, look.night, at, down, kind)
    left = int(place.cover * place.scale)       # (nothing shows under its cover)
    return made.copy(left, 0, made.width() - left, made.height())


def _two_colours(title):
    top, bottom = theme.generated_cover(title)
    image = QImage(640, 136, QImage.Format.Format_RGB32)
    p = QPainter(image)
    g = QLinearGradient(0, 0, 640, 136)
    g.setColorAt(0, QColor(bottom))
    g.setColorAt(1, QColor(top))
    p.fillRect(image.rect(), g)
    p.end()
    return image


def _dress(image, look):
    """The art right of its cover at the screen's own pixels, lying in the stone as the covers do -> an opaque QImage."""
    d = look.dpr
    w, h, left = round(look.w * d), round(look.h * d), round(look.cover * d)
    out = QImage(max(1, w - left), h, QImage.Format.Format_RGB32)
    k = image.height() / h
    p = QPainter(out)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    p.drawImage(QRectF(out.rect()), image, QRectF(max(0, image.width() - out.width() * k), 0, out.width() * k, image.height()))
    cut, dark = CUT * look.f * d, QColor(theme.ROW_COLOURS["shadow"])
    g = QLinearGradient(0, 0, cut, 0)
    for at in (0.0, 0.25, 0.5, 0.75, 1.0):
        dark.setAlphaF(2 / 3 * (1 - at) ** 2)
        g.setColorAt(at, dark)
    p.fillRect(QRectF(0, 0, cut, h), g)
    p.translate(-left, 0)
    covers.cut_in(p, w, h, look.radius * d, look.lip)
    covers.cut_corners(p, w, h, look.radius * d, look.ground)
    p.end()
    return out


# --- on disk ------------------------------------------------------------------------------------------------------------ #
def folder():
    from app import path_utils
    return os.path.join(path_utils.get_local_data_path(), "first_covers")


def _kept(look, source, video):
    """The file a panel's art is kept under: named by everything it is made from, the drawing's own code among it."""
    from app import __version__
    st = _stat(sys.executable if getattr(sys, "frozen", False) else night.__file__)
    what = [__version__, *st, look.night, source, video, look.w, look.h, look.cover, look.clear,
            look.dpr, look.f]
    return os.path.join(folder(), "art-" + hashlib.sha256(json.dumps(what).encode()).hexdigest() + ".jpg")


def _read_kept(path):
    image = QImage(path) if os.path.isfile(path) else QImage()
    if image.isNull():
        return None
    try:
        os.utime(path)                          # (used now: the last to go)
    except OSError:
        pass
    return image


def _keep(path, image):
    """Written whole beside its name, then renamed; past `KEPT_MB` the longest unused go. A full drive stops nothing."""
    part = f"{path}.{os.getpid()}.part"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if not image.save(part, "JPG", QUALITY):
            raise OSError("not written")
        os.replace(part, path)
        with os.scandir(os.path.dirname(path)) as found:
            files = sorted((e.stat().st_mtime, e.stat().st_size, e.path) for e in found if e.name.startswith("art-"))
        room = sum(size for _t, size, _p in files) - KEPT_MB * 1024 * 1024
        for _t, size, old in files:
            if room <= 0:
                break
            if old != path:
                os.remove(old)
                room -= size
    except OSError:
        _remove(part)


def forget_kept():
    """(A worker.) Every kept art deleted (*Remove downloaded covers*): made again from what is still here."""
    try:
        with os.scandir(folder()) as found:
            for e in found:
                if e.name.startswith("art-"):
                    _remove(e.path)
    except OSError:
        pass


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass
