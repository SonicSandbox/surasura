"""Test windows open on a desktop of their own, never on the user's: nothing flashes up while a suite runs, and no
test window takes the keyboard from what the user is typing in.

Withdrawn or see-through windows aren't enough on Windows: Tk makes its process the foreground the moment its first
window is drawn, a withdrawn root included, so the user's keystrokes went to an invisible test window. A window on
another desktop (Win32 `CreateDesktop`) is never shown and never takes the foreground, and for Tk it is a normal
window: it maps, has a size and a place, takes focus inside its own app, takes events, grabs and the clipboard.

Each suite's conftest calls `quiet_windows()` as it is imported, before any test (or test module) opens a window: the
pytest process's main thread moves to the desktop, and every Tk window it opens lands there. Two kinds stay on the
user's desktop: a window opened by another thread, and one a test opens in a child process (a child starts on its
parent's first desktop) — such a child script calls `quiet_windows()` itself.

Tk's start is retried when it fails to read one of its own library files, and Tk keeps a stdin, stdout and stderr of
its own (`steady_tk_start`, `_streams_of_its_own`).

Qt (3.0's window) gets the same through `QT_QPA_PLATFORM=offscreen`, inherited by child processes too.
`SURASURA_SHOW_TEST_WINDOWS=1` shows the windows again: to watch a GUI test, or to find the dialog a run that seems
hung is waiting on (it waits there unseen). GitHub's runner shows nothing anyway: the desktop is left alone there.
"""
import os
import re
import sys
import threading
import time
from contextlib import contextmanager

DESKTOP = "SurasuraTests"
_held = []                                  # the desktop's handle, kept for the life of the process


# Tk reads its own library files (init.tcl, tk.tcl, ttk's) as it starts. With dozens of test processes starting Tk at
# once (three --all side by side, the core suite in shards) a read now and then fails: "couldn't read file
# .../ttk/notebook.tcl: no such file or directory", "Can't find a usable tk.tcl" — the fault GitHub's runner shows
# too. A window test then failed, or skipped itself as if Tk weren't installed.
_TK_START_GLITCH = re.compile(r"usable (init|tk)\.tcl|couldn't read file|tcl_findLibrary")


# Tcl keeps the Windows handles of stdin, stdout and stderr it finds as a thread's first interpreter starts, and writes
# what it can't report otherwise there: `invalid command name "...check_queue"`, a timer of a window that is gone.
# pytest swaps stderr around every test (os.dup2: the old handle closed, a new one made). When another thread opens a file
# between the two, that file gets the old number, and Tcl writes its complaint into it: into a library's -wal, whose
# next reader met "database disk image is malformed" (seen three times on GitHub, 2026-12-22 and 12-24; tests/FLAKES.md).
_streams = threading.local()                # each thread's own three, never closed: Tcl keeps them as long as the thread


@contextmanager
def _streams_of_its_own():
    """While Tk starts, the process's standard handles are duplicates nothing else closes or swaps."""
    if sys.platform != "win32":
        yield
        return
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.GetStdHandle.restype = k32.GetCurrentProcess.restype = wintypes.HANDLE
    k32.GetStdHandle.argtypes = [wintypes.DWORD]
    k32.SetStdHandle.argtypes = [wintypes.DWORD, wintypes.HANDLE]
    k32.DuplicateHandle.argtypes = [wintypes.HANDLE, wintypes.HANDLE, wintypes.HANDLE, ctypes.POINTER(wintypes.HANDLE),
                                    wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    names = [n & 0xFFFFFFFF for n in (-10, -11, -12)]                   # stdin, stdout, stderr
    before = [k32.GetStdHandle(n) for n in names]
    if getattr(_streams, "own", None) is None:
        me, _streams.own = k32.GetCurrentProcess(), []
        for handle in before:
            own = wintypes.HANDLE()
            k32.DuplicateHandle(me, handle, me, ctypes.byref(own), 0, False, 2)       # DUPLICATE_SAME_ACCESS
            _streams.own.append(own.value)                              # None: the process has no such stream
    try:
        for name, own in zip(names, _streams.own):
            k32.SetStdHandle(name, own)
        yield
    finally:
        for name, handle in zip(names, before):
            k32.SetStdHandle(name, handle)


def steady_tk_start():
    """Retry a Tk start that failed to read Tk's own files: 3 tries, 0.5 s apart; any other TclError at once. Its
    streams are its own (`_streams_of_its_own`)."""
    try:
        import tkinter
    except Exception:
        return
    real = tkinter.Tk.__init__
    if getattr(real, "_steady", False):
        return

    def __init__(self, *args, **kwargs):
        for attempt in range(3):
            try:
                with _streams_of_its_own():
                    real(self, *args, **kwargs)
                    tk = self.__dict__.get("tk")
                    if tk is not None:
                        tk.eval("chan names")           # Tcl takes its streams at the first use of one: now
                return
            except tkinter.TclError as e:
                if attempt == 2 or not _TK_START_GLITCH.search(str(e)):
                    raise
                time.sleep(0.5)
    __init__._steady = True
    tkinter.Tk.__init__ = __init__


def quiet_windows():
    """Move this thread's windows to the tests' own desktop (Windows), and Qt off-screen; Tk's start steadied. Returns
    whether the desktop was taken; anything that fails leaves the windows where they were, never fails a run."""
    steady_tk_start()                       # GitHub's runner too (tests/tk_on_github.py: the same tests everywhere)
    if os.environ.get("SURASURA_SHOW_TEST_WINDOWS") == "1":
        return False
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    if sys.platform != "win32" or os.environ.get("GITHUB_ACTIONS") == "true" or _held:
        return bool(_held)
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        user32.CreateDesktopW.restype = wintypes.HANDLE
        user32.CreateDesktopW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, ctypes.c_void_p, wintypes.DWORD,
                                          wintypes.DWORD, ctypes.c_void_p]
        user32.SetThreadDesktop.argtypes = [wintypes.HANDLE]
        user32.CloseDesktop.argtypes = [wintypes.HANDLE]
        desktop = user32.CreateDesktopW(DESKTOP, None, None, 0, 0x10000000, None)    # GENERIC_ALL; opens it if there
        if not desktop:
            return False
        if not user32.SetThreadDesktop(desktop):    # this thread already has a window (or a hook): it stays put
            user32.CloseDesktop(desktop)
            return False
    except Exception:
        return False
    _held.append(desktop)
    return True
