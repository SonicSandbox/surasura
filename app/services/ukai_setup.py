"""鵜 Ukai inside Surasura (UKAI-SETUP, 3.0.28; Sonic 2026-12-17: Ukai ships inside Surasura until the stores list it).

Ukai's learner build ships in the program as `vendor/ukai` (`scripts/vendor_ukai.py`: Ukai's own file list, its
manifest's `"key"` kept, so the browser gives it the id `ukai_pairing.DEV_ID`) with its record `vendor/ukai.json` (the
commit, the version, each file's sha256). The browser loads an unpacked extension from ONE path for good, and an
install's program folder changes with an update, so the learner loads a copy at a path that stays:

- **`folder()`** — `<local data>\\ukai` (per install: the install key is the program folder's path, the same across
  Surasura's updates; a development checkout has its own) and its record `<local data>\\ukai.json`. Made only by the
  learner's *Set up* press (`set_up`), never unasked.
- **`refresh()`** (the window's start, a worker): only when that folder is there and the bundled record differs from
  the kept one — copied into `ukai.new` (the record's files only, each copy's sha256 checked), then swapped in
  (`ukai` → `ukai.old`, `ukai.new` → `ukai`, the record written, `ukai.old` removed). A refused rename (a file held)
  keeps the old Ukai whole and tries again at the next start; a stop between the two renames is put back at the next
  look. One writer at a time (`ukai.lock`, busy = skipped). The browser reads the new files when it next starts.
- **The presses** — `open_browser(browser)`: the folder made ready, the browser started (`browsers()`: Chrome and
  Edge, from Windows' *App Paths* then their usual folders; detached as Anki is started, `open_anki.environment()`,
  so a frozen Surasura's runtime variables stay behind); the window copies its page's address (`PAGES`), which no
  outside program can open for it. `open_folder()`: the folder made ready and shown selected in Explorer; the window
  copies its path for *Load unpacked*.

Standard library only, Qt-free. Nothing here goes off the machine.
"""
import glob
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time

from app import path_utils

NAME = "ukai"
BROWSERS = ("chrome", "edge")
PAGES = {"chrome": "chrome://extensions", "edge": "edge://extensions"}
EXES = {"chrome": "chrome.exe", "edge": "msedge.exe"}
_USUAL = {"chrome": (r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
                     r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe",
                     r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
          "edge": (r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
                   r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe")}
_APP_PATHS = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths"

ABSENT, SAME, UPDATED, BUSY = "absent", "same", "updated", "busy"
READY_TRIES, READY_WAIT_S = 40, 0.25    # a press waits this long at most for a refresh or another press (~10 s)


def bundled():
    """The program's own Ukai folder (`_internal\\vendor\\ukai` frozen, `vendor/ukai` from source)."""
    return path_utils.get_resource(os.path.join("vendor", NAME))


def bundled_record():
    return path_utils.get_resource(os.path.join("vendor", NAME + ".json"))


def folder():
    """The folder the learner loads: `<local data>\\ukai`, the same across Surasura's updates."""
    return os.path.join(path_utils.get_local_data_path(), NAME)


def installed_record():
    """The kept record of the Ukai in the learner's folder (`<local data>\\ukai.json`, written by the swap)."""
    return folder() + ".json"


def _version_of(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)["ukai"]["version"]
    except (OSError, ValueError, KeyError, TypeError):
        return None


def version():
    """The bundled Ukai's version (its record's), or None when this program has none."""
    return _version_of(bundled_record())


def installed_version():
    """The version of the Ukai the browser loads from the learner's folder (its kept record's; `scripts/vendor_ukai.py`
    stamps one per vendoring, UKAI-STALE), or None: not set up, or a record that can't be read. hello's `ukai_build`."""
    return _version_of(installed_record())


def _bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return None


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


def _put_back(dest):
    """A stop between the swap's two renames left no `ukai` but an `ukai.old*`: the newest goes back."""
    if os.path.isdir(dest):
        return
    olds = sorted(glob.glob(glob.escape(dest) + ".old*"), key=os.path.getmtime, reverse=True)
    for old in olds:
        if os.path.isdir(old):
            os.replace(old, dest)
            return


def _copy(source, record, new):
    """The record's files from `source` into `new`, each copy's sha256 checked (a short or changed file fails)."""
    shutil.rmtree(new, ignore_errors=True)
    for name, sha in record["files"].items():
        parts = name.split("/")
        if any(p in ("", ".", "..") or p.startswith("_") or "\\" in p or ":" in p for p in parts):
            raise OSError(f"Ukai's record names {name!r}")
        target = os.path.join(new, *parts)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        shutil.copyfile(os.path.join(source, *parts), target)
        if _sha(target) != sha:
            raise OSError(f"Ukai's {name} differs from its record")


def _write_record(path, data):
    tmp = path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _bring(only_if_there):
    """The folder brought to the bundled Ukai -> SAME / UPDATED, ABSENT (`only_if_there` and never set up), BUSY
    (another Surasura is at it). OSError: no bundled Ukai, a file that won't copy, or a rename refused (the old
    Ukai left whole)."""
    dest = folder()
    lock = path_utils.try_lock(dest + ".lock")
    if lock is None:
        return BUSY
    try:
        _put_back(dest)
        if only_if_there and not os.path.isdir(dest):
            return ABSENT
        want = _bytes(bundled_record())
        if want is None:
            raise OSError("this Surasura has no Ukai inside")
        if os.path.isdir(dest) and _bytes(dest + ".json") == want:
            return SAME
        new = dest + ".new"
        try:
            _copy(bundled(), json.loads(want), new)
        except (ValueError, KeyError, TypeError, AttributeError) as e:
            raise OSError(f"Ukai's record can't be read: {e}") from None
        except OSError:
            shutil.rmtree(new, ignore_errors=True)
            raise
        for left in glob.glob(glob.escape(dest) + ".old*"):        # an earlier swap's leftover, if it lets go now
            shutil.rmtree(left, ignore_errors=True)
        old = None
        if os.path.isdir(dest):
            old = dest + ".old" + ("" if not os.path.exists(dest + ".old") else f"-{os.getpid()}")
            try:
                os.replace(dest, old)
            except OSError:
                shutil.rmtree(new, ignore_errors=True)
                raise
        try:
            os.replace(new, dest)
        except OSError:
            if old:
                os.replace(old, dest)
            shutil.rmtree(new, ignore_errors=True)
            raise
        _write_record(dest + ".json", want)
        if old:
            shutil.rmtree(old, ignore_errors=True)
        return UPDATED
    finally:
        path_utils.release_lock(lock)


def refresh():
    """(The window's start, a worker.) The learner's Ukai folder brought to this program's Ukai when it is there ->
    ABSENT / SAME / UPDATED / BUSY, or the error's words (nothing raised: a start never fails for Ukai)."""
    try:
        return _bring(only_if_there=True)
    except OSError as e:
        return f"failed: {e}"


def _app_path(exe):
    """Windows' *App Paths* entry for `exe` (the user's, then the machine's) when it names a file that is there."""
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, _APP_PATHS + "\\" + exe) as key:
                path = os.path.expandvars(str(winreg.QueryValue(key, None) or "").strip().strip('"'))
        except OSError:
            continue
        if path and os.path.isfile(path):
            return path
    return None


def browsers(app_path=None, isfile=os.path.isfile):
    """The browsers here that load Ukai -> [(browser, its program)], Chrome first. Windows only (elsewhere: [])."""
    if sys.platform != "win32":
        return []
    app_path = app_path or _app_path
    found = []
    for browser in BROWSERS:
        exe = app_path(EXES[browser]) or next((p for p in (os.path.expandvars(u) for u in _USUAL[browser])
                                                if "%" not in p and isfile(p)), None)
        if exe:
            found.append((browser, exe))
    return found


def start_browser(program, popen=subprocess.Popen):
    """The browser started (a new window, or the running one brought up), detached as Anki is (`open_anki.start`) ->
    the process. Its extensions page can't be handed to it: Chrome and Edge drop a `chrome://` / `edge://` address
    given on their command line (checked 2026-12-17: plain, --new-window, --app=, Edge's microsoft-edge:), so the
    window copies the address for the learner to paste. OSError: it couldn't start."""
    from app.connect import open_anki
    options = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                   env=open_anki.environment(), cwd=os.path.dirname(program) or None)
    if sys.platform != "win32":
        return popen([program], start_new_session=True, **options)
    flags = open_anki.DETACHED_PROCESS | open_anki.CREATE_NEW_PROCESS_GROUP
    try:
        return popen([program], creationflags=flags | open_anki.CREATE_BREAKAWAY_FROM_JOB, **options)
    except OSError:             # a job that forbids breaking away: the browser lives as long as this program's job
        return popen([program], creationflags=flags, **options)


def show_folder(path, popen=subprocess.Popen):
    """The folder shown selected in Explorer (to drag onto the page; elsewhere the folder opened)."""
    if sys.platform == "win32":
        popen(["explorer", "/select,", os.path.normpath(path)])
    else:
        popen(["open" if sys.platform == "darwin" else "xdg-open", path])


def ready():
    """(A worker; the learner's press.) Ukai's folder made or brought up to date -> its path. OSError: it couldn't
    be (no bundled Ukai, a copy or a rename refused, another Surasura at it)."""
    for _wait in range(READY_TRIES):            # (the start's refresh or another press at it: a moment, then again)
        if _bring(only_if_there=False) != BUSY:
            return folder()
        time.sleep(READY_WAIT_S)
    raise OSError("Ukai's folder is being brought up to date: press again in a moment")


def open_browser(browser, found=None, popen=subprocess.Popen):
    """(A worker; [Chrome] / [Edge].) The folder made ready (so it waits when the page asks), then the browser started
    -> (the folder, its page's address to paste). OSError: the folder, or the browser not found / not started."""
    path = ready()
    program = dict(browsers() if found is None else found).get(browser)
    if not program:
        raise OSError(f"{browser} isn't here")
    start_browser(program, popen=popen)
    return path, PAGES[browser]


def open_folder(popen=subprocess.Popen):
    """(A worker; [Folder].) The folder made ready and shown in Explorer -> its path (the window copies it). OSError:
    the folder couldn't be made; a refused Explorer is logged only (the path is still copied)."""
    path = ready()
    try:
        show_folder(path, popen=popen)
    except OSError as e:
        print(f"Set up Ukai: the folder couldn't be shown: {e}")
    return path
