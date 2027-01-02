"""The first screen's pictures, kept for the next start (START-COVERS): the rows came up with plain covers and each
picture followed once a worker had read its file, every start the same few.

One small file a language, `<local data>/first_covers/<lang>.pictures`: the pictures `covers.py` holds for Current's
first rows, Goal's and New arrivals' small ones, already scaled and shaped. It is read whole on a thread of its
own while the window is made (`read`), so `covers.decoded` finds them (`take`) when the rows are first painted. Each is under its
own key (the work, its cover's record, shape, size, screen ratio): a record changed meanwhile, or another scale, finds
none and is read as ever. A picture's own file changed: `covers.recheck`, after the start's disk scan, as for any held.

Whatever is wrong with the file, the pictures are read as if there were none; the folder can be thrown away at any time.
"""
import hashlib
import json
import os
import sys
import threading
import time

from PyQt6.QtGui import QImage

from app import theme

MAGIC = b"Surasura first covers 1\n"
SHAPES = ("tile", "art", "stack")               # Up Next's, a row's strip, Goal's and New arrivals' small ones
KEPT_MB = 8                                     # the file's pictures at most, the first rows' first
PART_LEFT_S = 3600                              # another window's file still being written is never this old

_turn = [0]                                     # a read another library overtook is never used
_got = [(0, {})]                                # (its turn, key -> (QImage, path, stat)): read, not asked for yet
_thread = [None]
_kept = {}                                      # language -> what its file holds, or is being written
_writing = threading.Lock()


def _path(language):
    from app import path_utils
    return os.path.join(path_utils.get_local_data_path(), "first_covers", f"{language}.pictures")


def _look():
    """(GUI thread.) What `covers.decode` shapes with, beside a picture's key."""
    from app.qt import covers, rows
    return [[theme.RADII[covers._RADIUS[s]] for s in SHAPES if s in covers._RADIUS], theme.ROW_LINE["art-focus"],
            theme.ROW_LINE["art-fade"], rows.faded("shadow", 1.0).rgba(), rows.faded("shadow", 0.0).rgba()]


def _mark(look):
    """(A worker.) `look`, the version and the drawing's own file (a built program: itself), by date and size."""
    from app import __version__
    from app.qt import covers
    st = os.stat(sys.executable if getattr(sys, "frozen", False) else covers.__file__)
    return json.loads(json.dumps([__version__, st.st_mtime_ns, st.st_size, look]))


# --- the start's half ------------------------------------------------------------------------------------------- #
def read(language):
    """(GUI thread.) `language`'s pictures read on a thread of their own, from now: the window is still being made."""
    from app.qt import covers
    from app.services import window_idle
    forget()
    turn, look, said = _turn[0], _look(), covers.notifier()

    def run():
        try:
            pictures = _read_kept(language, look)
            if turn == _turn[0]:
                _kept.setdefault(language, _signature(pictures))
                _got[0] = (turn, pictures)      # (last: the window takes from it at once)
        finally:
            _thread[0] = None if _thread[0] is t else _thread[0]
            try:
                said.kept_read.emit()                           # what was asked for meanwhile goes on
            except RuntimeError:
                pass                                            # (the program ends)
    t = _thread[0] = window_idle.thread(run, name=f"window-first-covers-{language}", tier=window_idle.T1)
    t.start()


def reading():
    return _thread[0] is not None


def take(key):
    """(GUI thread.) The kept picture under `covers`' key, once -> (QImage, its file, its stat), or None."""
    turn, pictures = _got[0]
    return pictures.pop(key, None) if turn == _turn[0] else None


def files():
    """(GUI thread.) [(key, path, stat)] of those not asked for yet, for `covers.recheck`."""
    return [(key, path, stat) for key, (_image, path, stat) in _got[0][1].items()]


def forget():
    """(GUI thread.) What wasn't asked for let go, and a read still on its way."""
    _turn[0] += 1
    _got[0] = (_turn[0], {})


def _read_kept(language, look):
    """(A worker.) -> {key: (QImage, path, stat)}; {} with no file, one cut short or changed, or another drawing's."""
    try:
        with open(_path(language), "rb") as f:
            data = f.read((KEPT_MB + 1) * 1024 * 1024)
        at = len(MAGIC) + 32
        if data[:at] != MAGIC + hashlib.sha256(memoryview(data)[at:]).digest():
            return {}
        end = at + 4 + int.from_bytes(data[at:at + 4], "little")
        head = json.loads(data[at + 4:end])
        if head["mark"] != _mark(look):
            return {}
        out = {}
        for key, path, stat, w, h, stride in head["pictures"]:
            bits = data[end:end + stride * h]                   # (named: held until the copy is made)
            image = QImage(bits, w, h, stride, QImage.Format.Format_ARGB32_Premultiplied).copy()
            if image.isNull():
                return {}
            image.setDevicePixelRatio(key[7])
            out[tuple(key)] = (image, path, tuple(stat))
            end += stride * h
        return out
    except Exception:                                           # noqa: BLE001 — no file, or none to trust
        return {}


# --- what the next start will show -------------------------------------------------------------------------------- #
def _signature(pictures):
    return frozenset((key, path, stat) for key, (_image, path, stat) in pictures.items())


def keep(language, works, dpr):
    """(GUI thread.) The pictures held for `works` (the next start's first screen, its top first) at this screen ratio,
    written on a worker when they aren't what the file holds. One of them still being read: its landing asks again."""
    from app.qt import bridge, covers
    from app.services import window_idle
    _got[0] = (_turn[0], {})                    # the first screen is up: what it didn't ask for goes
    works = dict.fromkeys(works)
    if any(key[0] in works for key in covers._running):
        return
    dpr, held = round(float(dpr), 3), {}
    for key in covers._held:
        if key[0] in works and key[4] in SHAPES and key[7] == dpr:
            held.setdefault(key[0], []).append(key)
    pictures, room = {}, KEPT_MB * 1024 * 1024
    for work in works:
        for key in held.get(work, ()):
            pix, path, stat = covers._held[key]
            room -= covers._size(pix)
            if room >= 0:
                pictures[key] = (pix, path, stat)
    signature = _signature(pictures)
    if _kept.get(language) == signature:
        return
    _kept[language] = signature
    pictures = {key: (pix.toImage(), path, stat) for key, (pix, path, stat) in pictures.items()}
    bridge.run_in_worker(_write, language, pictures, signature, _look(), tier=window_idle.T2)


def _write(language, pictures, signature, look):
    """(A worker.) The file written whole beside its name, then swapped in; with no picture, no file. One that can't be
    kept is tried again at the next change. -> whether it stands."""
    with _writing:
        if _kept.get(language) is not signature:
            return False                                        # (newer pictures wait behind this lock)
        part = None
        try:
            path = _path(language)
            if not pictures:
                if os.path.exists(path):
                    os.remove(path)
                return True
            body, rows = [], []
            for key, (image, file, stat) in pictures.items():
                image = image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
                bits = image.constBits()
                bits.setsize(image.sizeInBytes())
                body.append(bytes(bits))
                rows.append([key, file, stat, image.width(), image.height(), image.bytesPerLine()])
            head = json.dumps({"mark": _mark(look), "pictures": rows}).encode()
            body = b"".join([len(head).to_bytes(4, "little"), head, *body])
            os.makedirs(os.path.dirname(path), exist_ok=True)
            part = f"{path}.{os.getpid()}.part"
            with open(part, "wb") as f:
                f.write(MAGIC + hashlib.sha256(body).digest() + body)
            from app.services.moves import _patiently           # (a start or a virus scan reading it refuses the
            _patiently(os.replace, part, path)                  # swap a moment)
            _tidy(os.path.dirname(path))
            return True
        except Exception:                                       # noqa: BLE001 — a full or closed drive stops nothing
            _kept.pop(language, None)
            if part is not None:
                _remove(part)
            return False


def _tidy(folder):
    """A program stopped while it wrote left its part."""
    with os.scandir(folder) as found:
        for e in found:
            if e.name.endswith(".part") and time.time() - e.stat().st_mtime > PART_LEFT_S:
                _remove(e.path)


def _remove(path):
    try:
        os.remove(path)
    except OSError:
        pass
