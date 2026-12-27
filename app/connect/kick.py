"""Connect on demand (P2.1 row 2.1.5; P1.5 03-actors §5 Q4, 02 §2a): nothing runs Connect in the background by
itself; when work appears — a placement into the top 20, a hato drop — the caller kicks it, and `kick` starts
`surasura-cli connect` detached unless Connect is off, already running (its single-instance lock, `connect`), or an
update is staged (the updater swaps the files first; Connect refuses to start meanwhile). A Connect already running
reads the log again before it exits, so a kick it answered isn't lost — and a kick to it stamps its wake mark
(`wake`, `<local data>/connect/wake`), which ends the pause between its looks: a *Mine now* or a setting that lets
waiting episodes go is read within seconds, never at the 2-minute look (laptop round 7 #42). One that only waits to
send its AnkiWeb sync ends there and then (`Ear`, PRESS-WAIT): the next Connect takes the press, and the sync after it.

The started Connect runs its loop (P2.4, `surasura-cli connect`): it reads every language's inbox, mines the jobs, and
exits when no job is left (P2.1 started `--consume-only`, the inbox read once).
The lock lives per install today (`get_local_data_path()/locks/`); one Connect per Windows user (`locks.SHARED`) is
asked of Haya at P2.4's build.

Under a test root nothing is started unless the test asks for it (`SURASURA_CONNECT_KICK=1`): a detached process
outliving its test would hold the test's folder.
"""
import itertools
import os
import subprocess
import sys

LOCK = "connect"
# SORT-BAR (3.0.19): "mining now" beside the one-instance lock — held by each look while it reads the inbox and works
# its jobs, let go before the pause between looks (on battery, *Generate first*: the look only waits) and at the run's
# end. *Sort again* and both Put backs take it (`library_store.CONNECT_MINING`), never LOCK: the instance lock is read by
# a kick (no second Connect), the update's wait list, the profile move and Start over, which need a Connect's whole life
MINING = "connect-mining"
WAKE = "wake"
_STAMPS = itertools.count(1)    # this process's kicks: two in one tick of Windows' clock (~16 ms) still differ
CREATE_NO_WINDOW = 0x08000000              # a console of its own with no window: what it starts shares that one
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_BREAKAWAY_FROM_JOB = 0x01000000      # outlives a caller's job object (hato closing its own children)


def running():
    """Is a Connect running for this install? (its lock held: the OS frees it when the process dies). A look that
    takes nothing and writes nothing."""
    from app import locks
    return locks.in_use(LOCK)


def wake_path():
    from app.path_utils import get_local_data_path
    return os.path.join(get_local_data_path(), "connect", WAKE)


def wake_stamp():
    """The wake mark's stamp (the time `wake` wrote, ~20 bytes read), or None when there is none — never the file's
    modified time, which two kicks in one tick of the file system's clock share. A running Connect compares it between
    looks (`runner.Steps.kicked`)."""
    try:
        with open(wake_path(), encoding="utf-8") as f:
            return f.read(64)
    except OSError:
        return None


VIDEOS = "videos"    # a wake that may have found episodes' videos (MV-2): `wake(videos=True)`, `runner._woken`


def wake(videos=False):
    """Stamp the wake mark (the time, this process and its kick's number: unique a kick): a running Connect's pause ends at its next look at it. A mark
    that can't be written is no error — the 2-minute look still comes."""
    import time
    path = wake_path()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:     # a look that reads it half-written wakes once more: harmless
            f.write(f"{time.time_ns()}-{os.getpid()}-{next(_STAMPS)}" + (f"-{VIDEOS}" if videos else ""))
    except OSError:
        return
    _ring()


def _event_name():
    from app import library_watch
    return f"Local\\Surasura-connect-wake-{library_watch.bell_key(wake_path())}"


def _ring():
    """Wake a Connect listening for the mark just written (`Ear`): only a hint, as the store's bell is
    (`library_watch.ring`). Never raises."""
    from app import library_watch
    if not library_watch.watchable():
        return
    try:
        k32 = library_watch._k32()
        handle = k32.OpenEventW(0x0002, False, _event_name())       # EVENT_MODIFY_STATE
        if handle:
            k32.SetEvent(handle)
            k32.CloseHandle(handle)
    except Exception:
        pass


class Ear:
    """PRESS-WAIT: what a wait of Connect's asks and sleeps on, as a `threading.Event` (`cancel`): `is_set` once the
    wake mark moved past `seen` and `free()` says Connect may go on; `wait` ends at the kick itself (`_ring`: a named
    Windows event), so it looks no oftener than its caller asks. No event (not Windows, another sign-in): the mark is
    read when each wait ends. A `free` that fails is no wake: the wait goes on, and its sync is sent."""

    def __init__(self, seen, free):
        self.seen, self.free = seen, free
        self._k32 = self._event = None
        from app import library_watch
        if library_watch.watchable():
            try:
                self._k32 = library_watch._k32()
                self._event = self._k32.CreateEventW(None, False, False, _event_name())     # auto-reset, not set
            except Exception:
                self._event = None

    def is_set(self):
        if wake_stamp() == self.seen:
            return False
        try:
            return bool(self.free())
        except Exception:
            return False

    def wait(self, seconds):
        import time
        if self._event:
            import ctypes.wintypes as wt
            got = self._k32.WaitForMultipleObjects(1, (wt.HANDLE * 1)(self._event), False, int(seconds * 1000))
            if got == 0xFFFFFFFF:           # the wait failed at once: slept instead, never a loop without a pause
                time.sleep(seconds)
        else:
            time.sleep(seconds)
        return self.is_set()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        event, self._event = self._event, None
        if event:
            self._k32.CloseHandle(event)


def command():
    """`surasura-cli connect`: the command-line program beside this one when frozen (`Surasura.exe` and
    `surasura-cli.exe` ship side by side), else `python -m app.cli`."""
    from app.path_utils import is_frozen, program_beside
    args = ["connect"]
    if is_frozen():
        return [program_beside("surasura-cli")] + args
    return [sys.executable, "-m", "app.cli"] + args


def kick(settings, videos=False):
    """Start Connect if it should run -> the started process (a `subprocess.Popen`), or None. 3.0 (P3.3 C1): D29's
    switch (`logic.automation`) off starts nothing, as Connect's own switch off doesn't — the one gate,
    `settings_manager.connect_on` (P4.1 row 4.1.1)."""
    from app import settings_manager
    if not settings_manager.connect_on(settings) or settings_manager.paused(settings, "miner"):
        return None             # (Mado-PZ: Anki Miner paused at the bar — nothing starts until a click resumes it)
    if os.environ.get("SURASURA_TEST_ROOT") and os.environ.get("SURASURA_CONNECT_KICK") != "1":
        return None
    from app import library_store
    if library_store.update_staged(looks=library_store.PROBE_LOOKS):
        return None
    if running():
        wake(videos)            # it reads the ask, the placement or the setting at its next look, within seconds
        return None
    from app.path_utils import build_subprocess_env, get_local_data_path, is_frozen
    where = get_local_data_path()             # never a folder the updater swaps
    os.makedirs(where, exist_ok=True)
    options = dict(cwd=where, env=build_subprocess_env(is_frozen()), stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True)
    if sys.platform != "win32":
        return subprocess.Popen(command(), start_new_session=True, **options)
    # A console of its own with no window, never DETACHED_PROCESS: surasura-cli.exe is a console program, and with no
    # console at all, each console child it starts without flags of its own (a worker pool's: Python starts those
    # flag-less) would open a window (TERM-POPUPS, 3.0.21). No Ctrl+C from the caller's either: not its console.
    flags = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    try:
        return subprocess.Popen(command(), creationflags=flags | CREATE_BREAKAWAY_FROM_JOB, **options)
    except OSError:             # a job that forbids breaking away: Connect lives as long as its caller's job
        return subprocess.Popen(command(), creationflags=flags, **options)
