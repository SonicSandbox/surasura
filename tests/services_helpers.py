"""Shared by the services' suites (W1.3): another program holding a lock, a library of real test files under the test's
own root (`SURASURA_TEST_ROOT`), and a wait for a condition with a deadline (never a bare sleep)."""
import json
import os
import shutil
import subprocess
import sys
import threading
import time

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RESOURCES = os.path.join(PROJECT_ROOT, "tests", "Test Resources")
LIBRARY = {"ja": ("context_test.txt", "runaway_transcript.txt", "phrases_sample.srt"), "zh": ("chinese_text_1.txt",)}
KNOWN = {"ja": "KnownWord.json", "zh": "KnownWords.json"}

# A child that takes one lock for `verb` and holds it until its stdin closes: it prints "held" first.
_HOLDER = r"""
import sys
from app import locks
held = locks.take(sys.argv[1], sys.argv[2])
print("held", flush=True)
sys.stdin.read()
held.release()
"""


class Holder:
    """Another program holding a lock (a child Python, under the same test root), until `release()`."""

    def __init__(self, name, verb="another Surasura program"):
        env = dict(os.environ, PYTHONPATH=PROJECT_ROOT, SURASURA_NO_ANKI_SYNC="1")    # it holds a lock, never asks Anki
        self.proc = subprocess.Popen([sys.executable, "-c", _HOLDER, name, verb], cwd=PROJECT_ROOT, env=env,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        line = self.proc.stdout.readline().strip()
        assert line == "held", self.proc.stderr.read()

    def release(self):
        if self.proc.poll() is None:
            self.proc.stdin.close()
            self.proc.wait(timeout=10)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()


class Closed:
    """Another program holding the file at `path` closed to every reader and writer (a backup, a virus scanner), until
    `release()`: really opened shared with nobody on Windows, its permissions taken away elsewhere."""

    def __init__(self, path):
        self.path, self.handle = path, None
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes
            self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            self.kernel.CreateFileW.restype = wintypes.HANDLE
            self.kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
            self.kernel.CloseHandle.argtypes = [wintypes.HANDLE]
            self.handle = self.kernel.CreateFileW(path, 0x80000000, 0, None, 3, 0, None)    # GENERIC_READ, no sharing
            assert self.handle not in (None, wintypes.HANDLE(-1).value), ctypes.get_last_error()
        else:
            self.mode = os.stat(path).st_mode
            os.chmod(path, 0)
        try:
            open(path, "rb").close()
        except PermissionError:
            return
        self.release()
        raise AssertionError(f"{path} can still be opened: the test would prove nothing")

    def release(self):
        path, self.path = self.path, None
        if path is None:
            return
        if self.handle is not None:
            self.kernel.CloseHandle(self.handle)
        else:
            os.chmod(path, self.mode)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.release()


def root():
    return os.environ["SURASURA_TEST_ROOT"]


def settings_path():
    return os.path.join(root(), "settings.json")


def write_settings(values):
    with open(settings_path(), "w", encoding="utf-8") as f:
        json.dump(values, f, ensure_ascii=False)


def read_settings():
    with open(settings_path(), encoding="utf-8") as f:
        return json.load(f)


def seed_library(lang="ja", files=None, copies=0):
    """Real files in NOW and their known words; `copies` more files made from the transcript (a Generate that takes a
    few seconds). Settings point Anki at a closed loopback port."""
    folder = os.path.join(root(), "data", lang, "HighPriority")
    os.makedirs(folder, exist_ok=True)
    for name in files or LIBRARY[lang]:
        shutil.copy2(os.path.join(RESOURCES, lang, name), os.path.join(folder, name))
    if copies:
        text = open(os.path.join(RESOURCES, "ja", "runaway_transcript.txt"), encoding="utf-8").read()
        for n in range(copies):
            with open(os.path.join(folder, f"episode_{n:02d}.txt"), "w", encoding="utf-8") as f:
                f.write(text[n * 37:] + text[: n * 37])
    user_files = os.path.join(root(), "User Files", lang)
    os.makedirs(user_files, exist_ok=True)
    shutil.copy2(os.path.join(RESOURCES, lang, KNOWN[lang]), os.path.join(user_files, "KnownWord.json"))
    os.makedirs(os.path.join(root(), "results"), exist_ok=True)
    if not os.path.exists(settings_path()):
        write_settings({"target_language": lang, "anki_connect_url": "http://127.0.0.1:9"})
    return folder


def until(condition, seconds=30.0, every=0.02):
    """Wait for `condition()` to be true, up to `seconds`: its last value. A file read while the writer replaces it
    (Windows: PermissionError for that moment) is "not yet"."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            value = condition()
        except PermissionError:
            value = None
        if value or time.monotonic() > deadline:
            return value
        time.sleep(every)


class Turns:
    """A small ticker beside a wait, for its red alone: `longest` is the longest (seconds) it stood still. About all of
    the wait: the whole process had no turn. A few milliseconds: only the one waited for is late."""

    def __init__(self, every=0.02):
        self._every, self._gap, self._last, self._over = every, 0.0, time.perf_counter(), threading.Event()
        self._thread = threading.Thread(target=self._tick, name="test-turns", daemon=True)

    def _tick(self):
        while not self._over.wait(self._every):
            now = time.perf_counter()
            self._last, self._gap = now, max(self._gap, now - self._last)

    @property
    def longest(self):
        return max(self._gap, time.perf_counter() - self._last)     # (a stop it hasn't come out of yet counts too)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, *exc):
        self._over.set()
        self._thread.join(5)


def where_threads_stand():
    """Every other thread, a line each: its name, its innermost call and the calls of ours it came from (five at most):
    what a red says of a worker that is late."""
    names = {t.ident: t.name for t in threading.enumerate()}
    lines = []
    for ident, frame in sys._current_frames().items():
        if ident == threading.get_ident() or names.get(ident) == "test-turns":
            continue
        calls = []
        while frame is not None and len(calls) < 6:
            path = frame.f_code.co_filename
            if not calls or path.startswith(PROJECT_ROOT):
                calls.append(f"{os.path.basename(path)}:{frame.f_lineno} {frame.f_code.co_name}")
            frame = frame.f_back
        lines.append(f"  {names.get(ident, 'a thread Python did not start')}: " + " < ".join(calls))
    return "\n".join(lines) or "  (no other thread)"


# A call the window's thread makes returns at once: within 4 ms in the timed run (SURASURA_STORE_BENCH=1, the machine
# alone), within 50 ms otherwise. A shared runner or a machine running other suites stalls a thread for several ms (8.96 ms
# on GitHub's runner, 2026-10-13); a call that waits on a lock, a child or a file takes far longer than either.
AT_ONCE_MS = 4 if os.environ.get("SURASURA_STORE_BENCH") == "1" else 50


def timed(call):
    """(result, milliseconds) of one call on this thread."""
    start = time.perf_counter()
    result = call()
    return result, (time.perf_counter() - start) * 1000
