"""Torii, a local AnkiConnect-compatible service: it answers AnkiConnect's calls on this computer with Anki shut, from the
learner's own collection. Surasura **reads** through it — the known words and the cards waiting in Anki — when Anki is
closed, and only then: AnkiConnect is asked first, always, and nothing here runs while it answers. **It writes through it
only where a writer opens the way for itself** (`writing`), one writer at a time and only the actions tried
(`anki_connect.SHUT_WRITES`); every other write is refused (`anki_connect._send`; `at`: an address typed in by hand).

- **Where it is**: `torii.json` in the shared tools folder (`tools_entry.tools_dir`), read fresh each time (`find`).
  No file, or one that can't be used: it isn't there, and Surasura is as it was without it. Never looked for on the
  window's thread: every caller is a job's thread, a worker or the command line.
- **A developer's run never finds a real one** (`_folder`): a source checkout, a test build, or any run whose AnkiConnect
  ports are closed (`anki_connect.CLOSED_ENV`) looks only where HOUSEKI_TOOLS_DIR or SURASURA_TEST_ROOT names a folder
  other than the real one, and a port closed for the run stays closed.
- **It ends by itself** after ten idle minutes, so `ready` starts it (its `cli`, `serve`), without a window and on its own.
- **Whose collection**: only the Anki profile the language's last sync read (`anki_sync`'s `profile`). Another's, or none
  kept yet: not read (the next sync with Anki open keeps its name).

Standard library only at the top, and light. Never Anki's engine or the service's own code in Surasura: over HTTP only
(`anki_connect`).
"""
import contextlib
import json
import os
import subprocess
import sys
import time

TOOL = "torii"
PROTOCOL = 1                # the oldest entry this reads (`protocol`)
START_S = 20.0              # how long a start may take, its own change to a new version included
AGAIN_S = 5.0               # one that didn't come up is started once more after this (it was in the middle of an update)
LOOK_S = 0.1

ONLY_READS = ("The address set for AnkiConnect is Torii's, and Surasura only reads through Torii. "
              "Nothing was changed. Take anki_connect_url out of settings.json to use AnkiConnect's own.")


def _folder():
    """The shared tools folder this run may look in, or None (the module's doc: a developer's run)."""
    from app import anki_connect, path_utils, tools_entry
    installed = path_utils.is_frozen() and path_utils.data_name() == path_utils.DATA_NAME
    if not installed or os.environ.get(anki_connect.CLOSED_ENV):
        if not (os.environ.get("HOUSEKI_TOOLS_DIR") or os.environ.get("SURASURA_TEST_ROOT")):
            return None
        if _same(tools_entry.tools_dir(), path_utils.tools_root()):
            return None
    return tools_entry.tools_dir()


def _same(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _told():
    """torii.json as it stands, or None where this run may not look. Raises when there is none or it can't be read."""
    folder = _folder()
    if folder is None:
        return None
    with open(os.path.join(folder, TOOL + ".json"), "rb") as f:
        return json.loads(f.read().decode("utf-8"))


def find():
    """What torii.json says ({"port", "cli", "mark", "version"}), or None: not on this computer, not for this run, or an
    entry that can't be used. One small file read; never on the window's thread. Never raises."""
    if sys.platform != "win32":
        return None
    try:
        told = _told()
        if told is None:
            return None
        port, cli, mark = told["port"], told["cli"], told["mark"]
        if (type(told["protocol"]) is not int or told["protocol"] < PROTOCOL or type(port) is not int
                or not 0 < port < 65536 or not isinstance(mark, str) or not mark or not os.path.isfile(cli)):
            return None
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        return None
    from app import anki_connect
    if anki_connect.closed_for_run(_url(port)):
        return None
    return {"port": port, "cli": cli, "mark": mark, "version": str(told.get("version") or "")}


def _url(port):
    return f"http://127.0.0.1:{port}"


def at(url):
    """Is `url` (the learner's AnkiConnect address) this computer's Torii? Asked before a write only: it isn't written
    through. By the port the file names alone: with an entry `find` can't use (its program gone, an older one) a Torii may
    still answer there. A worker's call. Never raises."""
    import urllib.parse
    try:
        port = urllib.parse.urlsplit(str(url)).port
        return port is not None and port == _told()["port"]
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        return False


def runs(entry):
    """Is it running? Its own name in Windows says so (a mutex), so another program on its port is never asked."""
    import ctypes
    from ctypes import wintypes
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.OpenMutexW.restype = wintypes.HANDLE
    kernel32.OpenMutexW.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR)
    kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
    held = kernel32.OpenMutexW(0x00100000, False, "Local\\" + entry["mark"])      # SYNCHRONIZE
    if held:
        kernel32.CloseHandle(held)
    return bool(held) or ctypes.get_last_error() == 5       # ERROR_ACCESS_DENIED: there, with other rights


def start(entry):
    """Start it: no window, on its own (it goes on when Surasura ends), below normal as every background child. Raises
    OSError."""
    from app.connect import open_anki, power        # (the environment of a program that isn't Surasura's own)
    options = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                   env=open_anki.environment(), cwd=os.path.dirname(entry["cli"]) or None)
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        power.popen_below_normal([entry["cli"], "serve"], creationflags=flags | open_anki.CREATE_BREAKAWAY_FROM_JOB, **options)
    except OSError:                                 # a job that forbids breaking away: it lives as long as this one's
        power.popen_below_normal([entry["cli"], "serve"], creationflags=flags, **options)


def ready(report, language):
    """The port `language`'s known words and waiting cards may be read through now (`anki_connect.through`), or None:
    Anki isn't closed (`report`: `anki_connect.probe`'s answer), no Torii here, it can't read just now, or its
    collection is another Anki profile's than the one last synced. Starts it when it doesn't run and waits for it, up
    to START_S: a job's thread or the command line, never the window's. Never raises."""
    if not (report or {}).get("closed"):
        return None
    entry = find()
    if entry is None:
        return None                                 # (every learner without it: one file looked for, nothing more)
    try:
        return _ready(entry, language)
    except Exception as e:
        print(f"Torii wasn't read through: {e}")
        return None


@contextlib.contextmanager
def writing(url, language):
    """A writer's way in, around all it does (its look at the review, its reads, the write lock, its writes): Anki closed
    and a Torii that may write `language`'s collection — the block's requests go there; else nothing changes, and a
    closed Anki is said as ever. The learner's press on its worker, never the window's thread (`ready` may start it).
    Without Torii: one file looked for, Anki not asked once more."""
    from app import anki_connect
    port = ready(anki_connect.probe(url), language) if find() is not None else None
    with anki_connect.through(port, writes=True):
        yield


def stopped(port):
    """After a read through it that failed: has Torii stopped reading (it ended, or Anki was opened)? Then Anki is
    closed, as without it; else the failure is this computer's own (a file in use) and is said. Never raises."""
    from app import anki_connect
    try:
        with anki_connect.through(port):
            return anki_connect.invoke("toriiStatus", _url(port), timeout=5).get("mode") != "shut"
    except Exception:
        return True


def _ready(entry, language):
    from app import anki_connect, anki_sync
    profile = anki_sync.load_state(language).get("profile")
    if not profile:
        return None
    until, begun = time.monotonic() + START_S, float("-inf")
    while entry is not None:
        if runs(entry):
            with anki_connect.through(entry["port"]):
                try:
                    status = anki_connect.invoke("toriiStatus", _url(entry["port"]), timeout=10)
                    if status.get("mode") != "shut":
                        return None                 # Anki has just been opened, or it can't read: as without it
                    named = anki_connect.invoke("getActiveProfile", _url(entry["port"]), timeout=10)
                    return entry["port"] if named == profile else None
                except anki_connect.AnkiError as e:
                    if e.kind != "offline":
                        raise                       # (offline: it is starting or ending; the next look finds it)
        elif time.monotonic() - begun > AGAIN_S:
            begun = time.monotonic()
            start(entry)
        if time.monotonic() >= until:
            return None
        time.sleep(LOOK_S)
        entry = find()                              # read again: its own update may have moved it
    return None
