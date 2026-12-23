# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's YouTube links kept through YouTube's bot-check hold (FRICTION-UKAI; Sonic 2026-12-19: "I don't want to know
about this, i just want it to work"): his Send, or Ukai's automatic add, of a video while every YouTube download waits
(`app.youtube_hold`) is kept here instead of refused, and goes by itself **once** the hold has ended — the same route's
checks then (`youtube.route`'s `again`), one run, never a retry loop: a hold met again keeps it again for that hold's
end (no YouTube call is made while it waits). A run of Ukai's links that meets the hold mid-way keeps its links the same
way (`qt_youtube.run`).

- The record: `<local data>/ukai/held.json` {"links": [{"urls", "auto", "language", "at"}]}, at most KEPT (the oldest
  dropped first), written whole then renamed; one unreadable is none (nothing kept, never a crash).
- `arm()`: one timer (a daemon thread) for the hold's end + AGAIN_S; at Surasura's start (`youtube.route`) when links
  are kept. A quit takes the timer, never the record: the next start arms it again.

Standard library only; no Qt. Nothing here contacts anything: the run is the window's (`go`, set by `youtube.route`).
"""
import json
import os
import threading
import time

FILE = ("ukai", "held.json")
KEPT = 50                       # links kept at most (the oldest dropped first)
AGAIN_S = 5.0                   # the hold's end -> the kept links' one run, this long after (the hold's own slack)
IDLE_S = 60.0                   # no library open (or no window) at the hold's end: looked at again this long after


def _path():
    from app import path_utils
    return os.path.join(path_utils.get_local_data_path(), *FILE)


def _until():
    """The hold's end while it runs, else None (a record that can't be read is no hold, as `youtube_hold`'s)."""
    try:
        from app import youtube_hold
        return youtube_hold.held()
    except Exception:
        return None


class Held:
    """The kept links and their one timer. Any thread. `go()` -> True once the kept links were handed on (or nothing
    is left), False when no library or window can take them yet (looked at again IDLE_S later)."""

    def __init__(self, path=None, clock=time.time, until=_until):
        self.path, self.clock, self.until = path, clock, until
        self.go = None
        self._lock = threading.Lock()
        self._timer = None

    def _file(self):
        return self.path or _path()

    def _read(self):
        try:
            with open(self._file(), encoding="utf-8") as f:
                got = json.load(f)
            links = got.get("links") if isinstance(got, dict) else None
            return [e for e in links if isinstance(e, dict) and isinstance(e.get("urls"), list)
                    and all(isinstance(u, str) for u in e["urls"]) and e["urls"]] if isinstance(links, list) else []
        except (OSError, ValueError):
            return []

    def _write(self, links):
        path = self._file()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = f"{path}.{os.getpid()}-{threading.get_ident()}.tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"links": links}, f, ensure_ascii=False)
        os.replace(tmp, path)

    def keep(self, urls, auto, language):
        """`urls` kept for the hold's end (once: the same links kept already are kept once, his Send winning over an
        automatic add). -> whether they are kept (False: the record can't be written)."""
        urls = [str(u) for u in urls]
        with self._lock:
            links = self._read()
            same = next((e for e in links if e["urls"] == urls and e.get("language") == language), None)
            if same is not None and (auto or not same.get("auto")):
                return True                         # (kept already, as it is)
            if same is not None:
                same["auto"] = False                # (his own Send of what Ukai kept: his, the short watch never acts)
            else:
                links.append({"urls": urls, "auto": bool(auto), "language": language, "at": round(self.clock())})
            try:
                self._write(links[-KEPT:])
            except OSError:
                return False
        return True

    def take(self, language):
        """The kept links of `language`'s library, taken out of the record (each goes once); the others stay."""
        with self._lock:
            links = self._read()
            mine = [e for e in links if e.get("language") == language]
            if mine:
                try:
                    self._write([e for e in links if e.get("language") != language])
                except OSError:
                    return []                       # (not taken: never run twice)
            return mine

    def drop(self, video, language):
        """`video`'s links of `language`'s library out of the record (UKAI-STALE: it came in by its page's captions; a
        kept playlist keeps its other links). -> False only when the record can't be written."""
        from modules.ukai.youtube import watch_id
        with self._lock:
            links = self._read()
            left = []
            for e in links:
                urls = [u for u in e["urls"] if e.get("language") != language or watch_id(u) != video]
                if urls:
                    left.append(dict(e, urls=urls))
            if left == links:
                return True                         # (nothing of it kept: no write)
            try:
                self._write(left)
            except OSError:
                return False
        return True

    def auto_of(self, video, language):
        """How `video` was kept for `language`'s library: True (Ukai's automatic add alone), False (a Send of his among
        its kept links: his), None (not kept)."""
        from modules.ukai.youtube import watch_id
        with self._lock:
            links = self._read()
        mine = [e for e in links if e.get("language") == language and any(watch_id(u) == video for u in e["urls"])]
        return all(e.get("auto") is True for e in mine) if mine else None

    def kept(self, video=None):
        """Whether links are kept (`video`: one of that video's watch links)."""
        from modules.ukai.youtube import watch_id
        with self._lock:                            # (a write's replace onto a file open here fails on Windows)
            links = self._read()
        return any(video is None or any(watch_id(u) == video for u in e["urls"]) for e in links)

    def arm(self, delay=None):
        """The one timer: at the hold's end + AGAIN_S (`delay` seconds from now when given), `fire`. A timer armed
        already is replaced (the hold's end may have moved). Nothing kept, or no `go`: none."""
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None
            if self.go is None or not self._read():
                return None
            if delay is None:
                until = self.until()
                delay = AGAIN_S if until is None else max(0.0, until - self.clock()) + AGAIN_S
            timer = self._timer = threading.Timer(delay, self.fire)
            timer.daemon = True
            timer.start()
            return timer

    def fire(self):
        """The hold's end: still held (it was made longer) → armed for its new end; else the kept links handed on once
        (`go`); nowhere to hand them yet → looked at again IDLE_S later."""
        with self._lock:
            self._timer = None
        if self.until() is not None:
            return self.arm()
        try:
            done = self.go() if self.go is not None else True
        except Exception:
            done = False
        if not done:
            return self.arm(IDLE_S)
        return None


_DEFAULT = None


def default():
    """The window's one record (built at the first ask)."""
    global _DEFAULT
    if _DEFAULT is None:
        _DEFAULT = Held()
    return _DEFAULT
