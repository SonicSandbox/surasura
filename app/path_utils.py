import codecs
import hashlib
import os
import re
import sys
import json
import shutil
import threading
import time

# The online guide: one link both windows open (the Tk dashboard's Help › Tutorial; the 3.0 window's ? › Online guide).
GUIDE_URL = "https://github.com/SonicSandbox/surasura/blob/main/docs/Tutorial.md"

def is_frozen():
    """Check if the application is running in a frozen (packaged) environment."""
    return getattr(sys, 'frozen', False)

def program_beside(name):
    """A program Surasura's bundle ships beside the running one — `Surasura`, `surasura-cli`, `tsubasa` share one
    folder and its `_internal` (packaging/Surasura.spec) — by its name: its path in the running exe's folder, `.exe`
    added on Windows. Whether it is there is the caller's to check; meaningful only when frozen."""
    ext = ".exe" if sys.platform == "win32" else ""
    return os.path.join(os.path.dirname(os.path.abspath(sys.executable)), name + ext)

def get_base_path():
    """
    Get the base directory for retrieving RESOURCES (templates, bundled scripts).
    If SURASURA_TEST_ROOT env var is set, use it (for E2E tests).
    If frozen: return sys._MEIPASS (temp dir where resources are unpacked).
    If source: return the root of the project (one level up from app/).
    """
    if os.environ.get("SURASURA_TEST_ROOT"):
        return os.environ.get("SURASURA_TEST_ROOT")
    if is_frozen():
        return sys._MEIPASS
    else:
        # Assumes this file is in app/path_utils.py, so root is ../
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# --- Where the program keeps its files (S3.1 D3, D14, D20) ------------------------------------------------------- #
# The 3.0 line keeps everything under Houseki\ (G1.3-18): %LOCALAPPDATA%\Houseki\<data name> (the store, the install
# note, library.json, the per-install folders, the update's state) and %APPDATA%\Houseki\<data name> (token stores,
# パターン, Koe, the telemetry id, settings.json when installed). The data name is the build's (`data_name()`:
# "Surasura", "Surasura-test" for a test installer), so a test install never shares a real one's files. 2.x's
# SonicSandbox roots are read only — by the 2.x import — and hold the shared `anki-writer` lock 2.x and 3.0 both
# take (app/locks.py).
#
# Two layouts, decided by one file: a frozen program whose `<Houseki local root>\library.json`
# ({"version": 1, "install": <program folder>, "library": <library folder>}, written by the installer) names THIS
# program's folder and a library folder is INSTALLED — the library (User Files\, data\, results\) in that folder,
# settings.json in the Houseki roaming root, the per-install folder keyed on the program folder (moving the library
# never moves window state, logs or locks). Anything else frozen is PORTABLE: 2.x's layout, everything beside the exe
# (dist\Surasura and test builds never touch a real library). Source runs and SURASURA_TEST_ROOT never read the file.
VENDOR = "Houseki"
LEGACY_VENDOR = "SonicSandbox"
LIBRARY_NOTE = "library.json"
DATA_NAME = "Surasura"
BUILD_STAMP = "build_stamp.json"
UPDATE_DIRNAME = "update"               # <Houseki local root>\update: the updater's state (S3.1 D9, app/updater.py)
UPDATE_MARKER = "pending_update.json"   # its marker there, armed at the hand-over (library_store.update_staged reads it)

_LIBRARY = {}   # (library.json's path, the program folder) -> the library folder, or None: read once per process (the
                # installer writes it only while no Surasura runs: its AppMutex)
_DATA_NAME = {}     # the build stamp's path -> its data name
_DATA_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}\Z")     # one plain folder name, never a path


def data_name():
    """The folder name under Houseki\\ — the build stamp's "data_name" (`<get_base_path()>/build_stamp.json`: the
    frozen program's `_internal`), else "Surasura": from source, with no stamp, or with a value that isn't one plain
    folder name."""
    if not is_frozen():
        return DATA_NAME
    path = os.path.join(get_base_path(), BUILD_STAMP)
    if path not in _DATA_NAME:
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                name = json.load(f).get("data_name")
        except (OSError, ValueError, AttributeError):
            name = None
        ok = isinstance(name, str) and bool(_DATA_NAME_RE.match(name)) and name.rstrip(" .") == name
        _DATA_NAME[path] = name if ok else DATA_NAME
    return _DATA_NAME[path]


def _local_base():
    """The per-user LOCAL base folder (never roams, never redirected to a network share), one for every system:
    Windows %LOCALAPPDATA%, macOS ~/Library/Application Support, Linux $XDG_DATA_HOME (else ~/.local/share). A lane
    copy's run on the real profile raises here (`real_profile_refusal`)."""
    if _LANE_COPY:                  # a frozen program or a checkout without the mark: this one bool
        _refuse_here()
    return _local_base_unchecked()


def _local_base_unchecked():
    """`_local_base` without the lane-copy refusal: for the test harness alone, which names the true roots (to watch
    them, never to open them) before it moves the bases."""
    if sys.platform == "win32":
        return os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), "AppData", "Local")
    if sys.platform == "darwin":
        return os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    return os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")


def _roaming_base():
    """The per-user base folder that survives updates and reinstalls (and roams on Windows): %APPDATA%, else
    $XDG_DATA_HOME (else ~/.local/share) — 2.x's rule, macOS included. A lane copy's run on the real profile raises
    here (`real_profile_refusal`)."""
    if _LANE_COPY:                  # a frozen program or a checkout without the mark: this one bool
        _refuse_here()
    return _roaming_base_unchecked()


def _roaming_base_unchecked():
    """`_roaming_base` without the lane-copy refusal: for the test harness alone (`_local_base_unchecked`)."""
    if sys.platform == "win32":
        return os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.environ.get("XDG_DATA_HOME") or os.path.join(os.path.expanduser("~"), ".local", "share")


def _same_folder(a, b):
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _absolute(value):
    """`value` as a normalised absolute path, or None (not a string, empty, relative)."""
    if not isinstance(value, str) or not value.strip() or not os.path.isabs(value.strip()):
        return None
    return os.path.normpath(value.strip())


# --- A lane copy never runs on the real profile (TOOLS-1205) ------------------------------------------------------ #
# A development copy made by the developer's copy tools carries LANE_COPY_MARK in its .git folder. Started from source
# there with this user's own per-user bases, a run (a drill, app_entry.py, surasura-cli, a screenshot run) is refused:
# at its start (`refuse_real_profile`), and, run by hand (outside with-lock.sh), wherever it would reach the real
# Houseki folders (`_local_base` / `_roaming_base`), before anything there is opened (2026-12-08: a drill run beside
# the real profile). Never a frozen program, a checkout without the mark, or a pytest run (the test harness moves the
# bases and guards the real roots).
LANE_COPY_MARK = "surasura-lane-copy"
_LANE_COPY = not is_frozen() and os.path.isfile(
    os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".git", LANE_COPY_MARK))
_BASE_NAMES = ("APPDATA", "LOCALAPPDATA", "XDG_DATA_HOME", "USERPROFILE", "HOME", "HOMEDRIVE", "HOMEPATH")  # ~ too
_REAL_PROFILE = {}      # the bases' values (_BASE_NAMES) -> whether they name this user's own: read once per value set


def names_the_real_profile(environ=None):
    """True when a base is unset, empty or this user's own (the Houseki roots are then the real ones): Windows
    %APPDATA% / %LOCALAPPDATA% against ~\\AppData\\Roaming / ~\\AppData\\Local, elsewhere XDG_DATA_HOME against
    ~/.local/share. `environ`: os.environ when None."""
    environ = os.environ if environ is None else environ
    home = os.path.expanduser("~")
    if sys.platform == "win32":
        pairs = (("APPDATA", ("AppData", "Roaming")), ("LOCALAPPDATA", ("AppData", "Local")))
    else:
        pairs = (("XDG_DATA_HOME", (".local", "share")),)
    for name, parts in pairs:
        value = environ.get(name)
        if not value or _same_folder(value, os.path.join(home, *parts)):
            return True
    return False


def real_profile_refusal(environ=None):
    """The text a source run in a lane copy is refused with when its per-user bases are this user's own, else None.
    `environ`: os.environ when None."""
    environ = os.environ if environ is None else environ
    if not _LANE_COPY or "PYTEST_CURRENT_TEST" in environ:
        return None
    key = tuple(environ.get(name) for name in _BASE_NAMES)
    real = _REAL_PROFILE.get(key)
    if real is None:
        real = _REAL_PROFILE[key] = names_the_real_profile(environ)
    if not real:
        return None
    return ("refused: Surasura started from source in a lane copy with the real %APPDATA% / %LOCALAPPDATA%, where "
            "it would open the real Houseki folders. Point APPDATA, LOCALAPPDATA and XDG_DATA_HOME at a throwaway "
            "folder first (`source` the mutants env.sh, the amn one; a drill's runner gives the drill its own).")


def refuse_real_profile():
    """Stop the run here, its text on stderr and exit 4, when `real_profile_refusal` names one: the start of
    app_entry.py, surasura-cli and every live drill."""
    text = real_profile_refusal()
    if text:
        print(text, file=sys.stderr, flush=True)
        sys.exit(4)


def _refuse_here():
    """Raise when `real_profile_refusal` names one: nothing under the real per-user bases is named, so none opened.
    Its callers ask only in a lane copy (`_LANE_COPY`). Not inside a with-lock.sh ticket (GITBASH set for its command):
    the lock tool's scripts read the real roots on purpose, read only (the parsing scorecard's installed パターン
    databases); the program, surasura-cli and every drill still stop at their start (`refuse_real_profile`)."""
    if os.environ.get("GITBASH"):
        return
    text = real_profile_refusal()
    if text:
        raise RuntimeError(text)


def _read_library_note(path, program):
    """The library folder `library.json` names when its "install" is `program` — or None (no file, not readable,
    another shape, another program's folder, a relative path)."""
    try:
        with open(path, "r", encoding="utf-8-sig") as f:      # the installer may write a BOM
            note = json.load(f)
        install, library = _absolute(note.get("install")), _absolute(note.get("library"))
    except (OSError, ValueError, AttributeError):
        return None
    if install is None or library is None or not _same_folder(install, program):
        return None
    return library


def installed_library():
    """The library folder of an INSTALLED program (frozen, and the Houseki local root's library.json names this
    program's folder and a library), else None: a portable program, a source run, a test root."""
    if os.environ.get("SURASURA_TEST_ROOT") or not is_frozen():
        return None
    key = (os.path.join(_local_data_root(), LIBRARY_NOTE), os.path.dirname(sys.executable))
    if key not in _LIBRARY:
        _LIBRARY[key] = _read_library_note(*key)
    return _LIBRARY[key]


def forget_library():
    """Read library.json again on the next ask (`installed_library`): *Move my library* (app/library_move.py) and its
    Undo rewrite it while this process runs (the start gate's, before anything opened the library)."""
    _LIBRARY.clear()


def library_available():
    """False only for an installed program whose library folder isn't there (a NAS or OneDrive folder offline, a
    drive unplugged — or a new install's first start, before the window makes it after its write check, D12): then
    nothing may create it, or an empty library in its place. The one check: `ensure_data_setup` does nothing then, and
    a window or the command line asks this before starting work on the library."""
    library = installed_library()
    return library is None or os.path.isdir(library)


def get_user_data_path():
    """
    Get the directory for USER DATA (inputs, outputs): the library — User Files\\, data\\, results\\.
    If SURASURA_TEST_ROOT env var is set, use it (for E2E tests).
    If frozen and installed: the library folder library.json names (`installed_library`).
    If frozen and portable: the directory containing the executable.
    If source: return the root of the project.
    """
    if os.environ.get("SURASURA_TEST_ROOT"):
        return os.environ.get("SURASURA_TEST_ROOT")
    if is_frozen():
        return installed_library() or os.path.dirname(sys.executable)
    else:
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def get_settings_path():
    """settings.json: in the Houseki roaming root when installed (`get_persistent_user_data_path`: it never moves with
    the library); else beside the user data, as 2.x kept it — <test root>/settings.json, the project root's, the
    portable program's folder."""
    if installed_library():
        return os.path.join(get_persistent_user_data_path(), "settings.json")
    return get_user_file("settings.json")


def persistent_root():
    """The folder get_persistent_user_data_path() names, never made: for a reader that must find nothing where nothing
    was ever built — a tool reading the user's own databases makes no empty folder in their profile."""
    return _test_redirect("persistent_root") or os.path.join(_roaming_base(), VENDOR, data_name())


def get_persistent_user_data_path():
    """
    Get the directory for PERSISTENT USER DATA (e.g. telemetry ID).
    This path should survive application updates/reinstalls.
    Windows: %APPDATA%/Houseki/<data name>/
    Linux/Mac: ~/.local/share/Houseki/<data name>/
    SURASURA_TEST_ROOT moves it to <test root>/persistent_root; a test that reaches the real one raises (as the local
    root does: a read made the real folder).
    """
    path = persistent_root()
    if not os.path.exists(path):
        os.makedirs(path, exist_ok=True)
    return path

def _local_data_root():
    """The per-user LOCAL data folder, one root for every system (S1.1 K100; the library store and the command line
    build on it): `_local_base()` + Houseki/<data name>."""
    return os.path.join(_local_base(), VENDOR, data_name())

def _test_redirect(name):
    """<test root>/<name> under SURASURA_TEST_ROOT; None outside a test; a test without a root raises."""
    root = os.environ.get("SURASURA_TEST_ROOT")
    if root:
        return os.path.join(root, name)
    if "PYTEST_CURRENT_TEST" in os.environ:
        raise RuntimeError(f"a test reached a real {name.replace('_', ' ')}: set SURASURA_TEST_ROOT")
    return None

def legacy_local_root():
    """2.x's local root, `_local_base()` + SonicSandbox/Surasura — its installs.json, its library store, its shared
    `anki-writer` lock. Read only (the 2.x import), never written but for that lock. Under SURASURA_TEST_ROOT:
    <test root>/legacy_local_root."""
    return _test_redirect("legacy_local_root") or os.path.join(_local_base(), LEGACY_VENDOR, "Surasura")

def legacy_persistent_root():
    """2.x's persistent root, `_roaming_base()` + SonicSandbox/Surasura — its パターン databases, Koe's files, the
    telemetry id. Read only (the 2.x import); never created. Under SURASURA_TEST_ROOT:
    <test root>/legacy_persistent_root."""
    return _test_redirect("legacy_persistent_root") or os.path.join(_roaming_base(), LEGACY_VENDOR, "Surasura")

def tools_root():
    """%LOCALAPPDATA%\\Houseki\\tools (the system's local base elsewhere): the shared tools folder (D20; 09-hato-layer
    §3): surasura.json is written there (`tools_entry`, which makes the folder), Torii's install later (3.1). Named
    only here: path_utils never creates it."""
    return os.path.join(_local_base(), VENDOR, "tools")

def local_data_root():
    """The local data root (`_local_data_root`): where `installs.json`, the note naming every install's data folder,
    lives. SURASURA_TEST_ROOT moves it to <test root>/local_root; a test that reaches the real one raises."""
    root = os.environ.get("SURASURA_TEST_ROOT")
    if root:
        return os.path.join(root, "local_root")
    if "PYTEST_CURRENT_TEST" in os.environ:
        raise RuntimeError("a test reached the real local data root: set SURASURA_TEST_ROOT")
    return _local_data_root()

def _install_key(install_dir):
    """16 hex characters naming one install, as the library store keys its database (Library_Store_Spec §6.1, §6.4):
    a development checkout and an installed copy never share a folder; a moved install gets a new one."""
    p = os.path.realpath(install_dir).replace("\\", "/")
    if sys.platform == "win32":
        p = os.path.normcase(p)
    elif sys.platform == "darwin":
        import unicodedata
        p = unicodedata.normalize("NFC", p).casefold()
    return hashlib.sha256(p.encode("utf-8")).hexdigest()[:16]

def install_key():
    """This install's key (`_install_key`): its local data folder's name, the one rule `get_local_data_path` and the
    report's scrub (`app/scrub.py`, which writes it `<install key>` in a report) both read."""
    return _install_key(os.path.dirname(sys.executable) if installed_library() else get_user_data_path())

def get_local_data_path():
    """
    Get the per-install LOCAL data folder: the command line's logs, locks and events (P0.3 02-contract §6), and the
    update's lock and state (S1.1).
    Windows: %LOCALAPPDATA%/Houseki/Surasura/<install key>/
    macOS: ~/Library/Application Support/Houseki/Surasura/<install key>/
    Linux: $XDG_DATA_HOME (else ~/.local/share)/Houseki/Surasura/<install key>/
    The key names the user-data folder — an installed program's, the PROGRAM folder (S3.1 D3: moving the library
    never moves window state, logs or locks).
    SURASURA_TEST_ROOT moves it to <test root>/local; a test that reaches the real one raises.
    """
    root = os.environ.get("SURASURA_TEST_ROOT")
    if root:
        path = os.path.join(root, "local")
    elif "PYTEST_CURRENT_TEST" in os.environ:
        raise RuntimeError("a test reached the real local data folder: set SURASURA_TEST_ROOT")
    else:
        path = os.path.join(_local_data_root(), install_key())
    os.makedirs(path, exist_ok=True)
    return path

def try_lock(path):
    """Take an OS lock on `path`'s byte 0 without waiting (the lock pattern the command line probes) -> the open file,
    which holds the lock until `release_lock` or until this process dies; None when another holder has it."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    try:
        f = open(path, "a+b")
    except PermissionError:
        return None
    try:
        f.seek(0)
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        f.close()
        return None
    return f

def release_lock(f):
    """Release a `try_lock` lock. Never raises."""
    if f is None:
        return
    try:
        f.seek(0)
        if sys.platform == "win32":
            import msvcrt
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(f, fcntl.LOCK_UN)
    except OSError:
        pass
    try:
        f.close()
    except OSError:
        pass

INSTALLS_NOTE = "installs.json"

def _install_entry_key(entry):
    try:
        return os.path.normcase(os.path.realpath(entry["data_root"]))
    except (KeyError, TypeError, ValueError):
        return None

def read_install_note(path=None, strict=False):
    """The installs the note names (a list of dicts; [] when there is none or it is unreadable). `strict` (a writer's
    read): [] only when there is none; the list exactly as written, anything else in it kept; OSError when it can't
    be read now, ValueError when it isn't a list — a note the writer must leave as it is."""
    path = path or os.path.join(local_data_root(), INSTALLS_NOTE)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return []
    except (OSError, ValueError):
        if strict:
            raise
        return []
    if strict:
        if not isinstance(data, list):
            raise ValueError("not a list")
        return data
    return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []

def _install_languages(data_root):
    return [lang for lang in ("ja", "zh")
            if os.path.isdir(os.path.join(data_root, "User Files", lang))
            or os.path.isdir(os.path.join(data_root, "data", lang))]

def write_install_note(frozen=None):
    """K100: leave a note in the local data root naming this install's data folder, so a later version's first start
    finds the library (on the 3.0 line, the Houseki root's note; 2.x's SonicSandbox note is the import's). One entry
    per install, {data_root, exe, version, languages, last_run}; an install writes only its own.
    Written by the frozen app only, at the dashboard's start and just before an update hands over. A unique temp file
    swapped in, then read back: when this install's entry is missing (another install wrote at the same moment), it
    is written again, up to three times; a short lock on `installs.lock` keeps two writers from crossing at all when
    the system allows it. -> True when the note names this install. Never raises: a failure is logged."""
    if not (is_frozen() if frozen is None else frozen):
        return False
    try:
        from app import __version__
        root = local_data_root()
        os.makedirs(root, exist_ok=True)
        path = os.path.join(root, INSTALLS_NOTE)
        data_root = get_user_data_path()
        me = {"data_root": data_root, "exe": sys.executable, "version": __version__,
              "languages": _install_languages(data_root),
              "last_run": time.strftime("%Y-%m-%dT%H:%M:%S")}
        key = _install_entry_key(me)
        lock = None
        for _ in range(20):                        # wait at most ~1 s for another writer's lock
            lock = try_lock(os.path.join(root, "installs.lock"))
            if lock is not None:
                break
            time.sleep(0.05)
        try:
            for _attempt in range(3):
                try:
                    current = read_install_note(path, strict=True)
                except ValueError as e:            # damaged or another shape: never replaced by this install alone
                    print(f"Install note: {path} is not a list of installs ({e}); left as it is")
                    return False
                except OSError:                    # another writer's swap, mid-way: read it again
                    time.sleep(0.05)
                    continue
                entries = [e for e in current if _install_entry_key(e) != key] + [me]
                tmp = f"{path}.{os.getpid()}.{threading.get_ident()}.{time.time_ns()}.tmp"
                try:
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump(entries, f, ensure_ascii=False, indent=2)
                    os.replace(tmp, path)
                except OSError:
                    try:
                        os.remove(tmp)
                    except OSError:
                        pass
                    time.sleep(0.05)
                    continue
                if any(_install_entry_key(e) == key for e in read_install_note(path)):
                    return True
        finally:
            release_lock(lock)
        print(f"Install note: this install's entry did not stay in {path}")
    except Exception as e:
        print(f"Install note: could not write it ({e})")
    return False

def get_resource(path):
    """Resolve a resource path relative to the bundle."""
    return os.path.join(get_base_path(), path)

def get_user_file(path):
    """Resolve a user file path relative to the executable location."""
    return os.path.join(get_user_data_path(), path)

def get_data_path(language=None):
    """
    Get the data directory, optionally for a specific language.
    Process: data/<language>/
    """
    base = get_user_file("data")
    if language:
        return os.path.join(base, language)
    return base

def get_user_files_path(language=None):
    """
    Get the User Files directory, optionally for a specific language.
    Process: User Files/<language>/
    """
    base = get_user_file("User Files")
    if language:
        return os.path.join(base, language)
    return base

# --- W3.2 S5: the covers cache ---------------------------------------------------------------------------------- #
def get_covers_cache_path():
    """The covers cache (the window's spec 01 §1.3; L2.2 05 §5.5): `covers/` in the local data folder — never roams
    (D15), re-made at will; a work's `cover_path` 'cache:<name>' names a file in it. An image the user chose is user
    data instead: `User Files/<lang>/covers/` (`get_user_files_path`). Created on first use."""
    path = os.path.join(get_local_data_path(), "covers")
    os.makedirs(path, exist_ok=True)
    return path
# --- W3.2 S5 end ------------------------------------------------------------------------------------------------ #

def get_icon_path():
    """Returns the path to the application icon."""
    return get_resource(os.path.join("app", "assets", "images", "app_icon.png"))

def get_ico_path():
    """Returns the path to the application .ico file (Windows)."""
    return get_resource(os.path.join("app", "assets", "images", "app_icon.ico"))

SAMPLE_SUBFOLDERS = ["HighPriority", "LowPriority", "GoalContent", "Graduated", "Processed"]

# The content file types the ANALYZER can actually read. Single source of truth for the importer,
# the analyzer's scan, and the background indexer — these three MUST agree: anything the importer
# registers but the analyzer skips becomes a dead row in the library (that's how raw .epub/.html
# ended up tracked-but-never-analyzed). Ebooks and web pages go through the content importer, which
# converts and splits them into .txt first. .ssa is the .ass format's predecessor — the same [Events] the
# analyzer's parse_ass reads (v1.6 promised ASS / SSA; the scan skipped .ssa until 2026-09).
CONTENT_EXTENSIONS = (".txt", ".md", ".srt", ".ass", ".ssa")
SUBTITLE_EXTENSIONS = (".srt", ".ass", ".ssa")
MANGA_EXTENSIONS = (".mokuro",)                 # a manga volume's text as mokuro writes it (M1: read, never written)
BOOK_EXTENSIONS = (".epub",) + MANGA_EXTENSIONS  # a book: split into parts as it comes in (`sources.book_parts`)


def file_kind(name):
    """What a file is to the library — the one rule (alpha 8: setup's *Choose a file…*, a folder's look, Extract):
    "book" (an EPUB or a manga volume's `.mokuro`, split into parts), "text" (a subtitle or a text, read as it is), else None (not read)."""
    low = str(name or "").lower()
    if low.endswith(BOOK_EXTENSIONS):
        return "book"
    if low.endswith(CONTENT_EXTENSIONS):
        return "text"
    return None


def report_name(path):
    """The report's name for a content file: its basename (a file path or a library path). The one rule — the
    analyzer's per-file lists, the journey's stones, and the window opening the journey on an episode."""
    return os.path.basename(path or "")


def library_path(path, data_dir):
    """A content file's path from the data folder, "/" between its parts — what names one file in the library store
    (an item's `rel_path`), the plan's `files`, the lists' Src N and the run's per-file rows (`Source Path`, file
    statistics' `Path`: E-NAMES), so two shows' 第01集 are two files where `report_name` makes them one. ValueError
    for a file on another drive than the data folder."""
    prefix = os.path.join(data_dir, "")
    return (path[len(prefix):] if path.startswith(prefix) else os.path.relpath(path, data_dir)).replace("\\", "/")


def is_content_file(path):
    """True if `path` is a content file the analyzer will read (extension check only)."""
    return str(path).lower().endswith(CONTENT_EXTENSIONS)


# --- Where a sentence came from (the report's per-sentence source badge) ------------------------ #
# Kinds the learner can act on differently: a subtitle line belongs to a video, a YouTube line to a
# timestamped video, a bilibili.tv line to an episode page, an EPUB chapter to a book, everything
# else is plain text. An audiobook's item (Hon, H-7) is "audio": it waits for Anki Miner, never in a report.
SOURCE_TYPES = ("subtitle", "youtube", "bilibili", "netflix", "disneyplus", "epub", "manga", "text", "audio")
# The online videos' types: a transcript whose video is a page in the browser, never a file here (▶ opens the page)
ONLINE_TYPES = ("youtube", "bilibili", "netflix", "disneyplus")

# The transcript downloader names its output "<Title> [<11-char video id>].txt", so the id ends the
# stem — but Graduate/Demote append a `_<timestamp>` when resolving a name collision, sometimes more
# than once, e.g. "... [k3GuCkTa3V4]_20260622001222_20260730163200". So allow only that kind of
# trailing noise (separators and digits) after the bracket.
#
# Still anchored rather than a free search: an unanchored 11-char bracket match would also hit
# release-group tags in fansub filenames — "[HorribleSub] ep01" is exactly 11 characters.
_YOUTUBE_ID_RE = re.compile(r"\[([A-Za-z0-9_-]{11})\][\s_()\-.\d]*$")

# bilibili.tv transcripts end "[bilibili-<episode id>]", same trailing-noise allowance. The ids are
# bare digits, and a bare bracketed number is far too common to trust ("[20240101]", fansub CRCs),
# hence the explicit prefix the downloader writes. bilibili.com's (BILIBILI, 3.0.27): its video's BV id, "BV" and ten
# letters or digits, "_p<N>" for a part of a multi-part video; a bangumi episode's is digits, as bilibili.tv's.
_BILIBILI_ID_RE = re.compile(r"\[bilibili-(\d+|BV[0-9A-Za-z]{10}(?:_p\d+)?)\][\s_()\-.\d]*$")

# Netflix's and Disney+'s subtitles 鵜 Ukai sent (`modules/ukai/subtitles.py`, #474 by mattias) end "[netflix-<id>]" /
# "[disneyplus-<id>]" the same way: the site's name first, never a bare id.
SITE_ID_RE = re.compile(r"\[(netflix|disneyplus)-([A-Za-z0-9-]+)\][\s_()\-.\d]*$")

# A producer that KNOWS what it made (Extract, for instance) drops this beside its output. Needed
# because an EPUB chapter and an ordinary note are both plain .txt — nothing in the filename tells
# them apart, so somebody has to record it at creation time.
SOURCE_MARKER = ".surasura_source.json"

# Per-FILE sidecar carrying cue timings, written beside a transcript ('foo.txt' -> 'foo.surasura.json').
# Defined here rather than in the optional YouTube module so the core can read one without importing
# it — the app must run identically when that module is absent.
SIDECAR_SUFFIX = ".surasura.json"


def read_source_marker(directory):
    """The producer's marker dict for a directory, or {} when there isn't one."""
    try:
        with open(os.path.join(directory, SOURCE_MARKER), 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def write_source_marker(directory, source_type, origin=None):
    """Record what produced the files in `directory`. Best-effort — never fatal."""
    try:
        os.makedirs(directory, exist_ok=True)
        payload = {"source_type": source_type}
        if origin:
            payload["origin"] = origin
        with open(os.path.join(directory, SOURCE_MARKER), 'w', encoding='utf-8') as f:
            json.dump(payload, f, ensure_ascii=False)
        return True
    except Exception:
        return False


def infer_source_type(path, declared=None, marker_type=None):
    """Classify a content file for the report's source badge.

    Precedence: `declared` (the manifest's `source_type`, stamped when the file was added) beats the
    extension, which beats `marker_type` (the producer marker), which beats the filename guess.

    `marker_type` may be a zero-arg CALLABLE, in which case it is only invoked when the answer
    actually depends on it — reading a marker costs a filesystem probe per directory, and the
    extension settles most files without one.

    No I/O of its own. Unknown/absent everything falls back to "text", never an error.
    """
    if declared in SOURCE_TYPES:
        return declared
    if str(path).lower().endswith(SUBTITLE_EXTENSIONS):
        return "subtitle"
    if callable(marker_type):
        marker_type = marker_type()
    if marker_type in SOURCE_TYPES:
        return marker_type
    # The '[' test is a cheap gate: this runs once per file on every Generate (thousands of times
    # on a real library) and almost no filename contains a bracket, so most skip the regex entirely.
    name = str(path)
    if "[" in name:
        stem = os.path.splitext(os.path.basename(name))[0]
        if _BILIBILI_ID_RE.search(stem):
            return "bilibili"
        site = SITE_ID_RE.search(stem)
        if site:
            return site.group(1)
        if _YOUTUBE_ID_RE.search(stem):
            return "youtube"
    return "text"


def ensure_data_setup(language=None):
    """
    Ensures the data folders exist. If language is provided, sets up data/<language>/ and
    User Files/<language>/.

    Does nothing (-> False) when the installed library's folder isn't there (`library_available`): never an empty
    library in place of one that is offline. -> True otherwise.

    NOTE: this NO LONGER copies sample content. Samples are seeded ONLY on explicit user request
    (the "Test with samples" action → `seed_samples`), so a new user starts with a genuinely empty
    library and the empty-state onboarding can appear. (Previously this auto-copied samples into any
    empty tier — and re-seeded a tier the user later emptied.)
    """
    if not library_available():
        print("The library folder is not available; nothing was set up.")
        return False

    # 1. Determine Paths
    data_path = get_data_path(language)
    user_files_dir = get_user_files_path(language)

    subfolders = SAMPLE_SUBFOLDERS + [".trash"]

    # 2. Ensure base data folder exists
    if not os.path.exists(data_path):
        os.makedirs(data_path, exist_ok=True)

    # 3. Create the subfolders (empty — no sample copy).
    for folder in subfolders:
        target_dir = os.path.join(data_path, folder)
        if not os.path.exists(target_dir):
            os.makedirs(target_dir, exist_ok=True)

    # 4. Ensure User Files folder exists
    if not os.path.exists(user_files_dir):
        os.makedirs(user_files_dir, exist_ok=True)

    # 5. The bundled default lists (the frequency lists, S3.1 D15) a new library starts with: each one missing
    #    from User Files/<lang>/ is copied from the program's defaults/<lang>/ — never over one that is there.
    if language:
        copy_default_lists(language)

    # 6. Create the IgnoreList if it doesn't exist. GraduatedList.txt is no longer made (3.0 merges it into the known
    #    words once: app/graduated_merge.py, S3.1 D13), nor Blacklist.txt (merged into the Ignore list once,
    #    Kotoba-WS2: services/word_lists.merge_blacklist).
    list_path = os.path.join(user_files_dir, "IgnoreList.txt")
    if not os.path.exists(list_path):
        try:
            with open(list_path, "w", encoding="utf-8") as f:
                f.write("# Add words to ignore here (one per line)\n")
        except Exception as e:
            print(f"Warning: Could not create IgnoreList.txt: {e}")
                
    # 7. Async Trash Cleanup
    trash_dir = os.path.join(data_path, ".trash")
    cleanup_trash_async(trash_dir)
    return True


def copy_default_lists(language):
    """Copy each file in the program's `defaults/<language>/` that `User Files/<language>/` lacks (copy2: its date
    kept) -> the names copied. No such folder (a source run, a 2.x-shaped build) copies nothing; a file already
    there is never touched; a copy that fails is reported and the rest go on."""
    source = os.path.join(get_base_path(), "defaults", language)
    if not os.path.isdir(source) or not library_available():
        return []
    target = get_user_files_path(language)
    copied = []
    for name in sorted(os.listdir(source)):
        src, dst = os.path.join(source, name), os.path.join(target, name)
        if not os.path.isfile(src) or os.path.exists(dst):
            continue
        try:
            os.makedirs(target, exist_ok=True)
            shutil.copy2(src, dst + ".tmp")             # swapped in whole: a copy cut off is never taken for the list
            os.replace(dst + ".tmp", dst)
            copied.append(name)
        except OSError as e:
            print(f"Warning: Could not copy the default list {name}: {e}")
    return copied


def seed_samples(language=None):
    """Copy bundled sample immersion content into the (empty) tier folders for `language`.

    Called ONLY on explicit user request (the Content Manager's "Test with samples" action) — samples
    are NOT auto-seeded on setup, so a new user starts with a genuinely empty library. Copies into a
    tier only when that tier is empty (so it never clobbers real content). Returns the number of
    top-level items copied. Sample content ships under `samples/<lang>/{HighPriority,LowPriority}`.
    """
    data_path = get_data_path(language)
    samples_path = get_resource("samples")
    sample_lang = language if language else 'ja'
    copied = 0
    for folder in SAMPLE_SUBFOLDERS:
        target_dir = os.path.join(data_path, folder)
        os.makedirs(target_dir, exist_ok=True)
        source_dir = os.path.join(samples_path, sample_lang, folder)
        if os.path.isdir(source_dir) and not os.listdir(target_dir):
            for item in os.listdir(source_dir):
                s = os.path.join(source_dir, item)
                d = os.path.join(target_dir, item)
                if os.path.isfile(s):
                    shutil.copy2(s, d); copied += 1
                elif os.path.isdir(s):
                    shutil.copytree(s, d, dirs_exist_ok=True); copied += 1
    return copied

TRASH_DAYS = 30                 # a file in a data folder's .trash is purged this many days after its clock (restarted at
                                # its move: `restart_trash_clock`); the Removed list counts the days left by it


def cleanup_trash_async(trash_path, keep_prefix=None):
    """Prunes files in the given trash directory that are older than 30 days asynchronously. `keep_prefix`: a folder
    directly inside it whose name starts with it is never pruned (SWAP-KEEP: Swap's backups kept for good)."""
    def run_cleanup():
        try:
            cleanup_trash(trash_path, keep_prefix)
        except Exception as e:
            print(f"Trash cleanup error: {e}")

    threading.Thread(target=run_cleanup, daemon=True).start()


def cleanup_trash(trash_path, keep_prefix=None):
    """`cleanup_trash_async`'s prune, on the caller's thread."""
    try:
        if not os.path.exists(trash_path):
            return
        now = time.time()
        cutoff = now - (TRASH_DAYS * 24 * 60 * 60)

        def kept(path):     # a path inside a top folder named `keep_prefix…` (or that folder itself)
            top = os.path.relpath(path, trash_path).split(os.sep)[0]
            return bool(keep_prefix) and top not in (".", "..") and top.startswith(keep_prefix)

        for root, dirs, files in os.walk(trash_path, topdown=False):
            if kept(root):
                continue
            for name in files:
                filepath = os.path.join(root, name)
                try:
                    if os.path.getmtime(filepath) < cutoff:
                        os.remove(filepath)
                except: pass
            for name in dirs:
                dirpath = os.path.join(root, name)
                try:
                    if not kept(dirpath) and not os.listdir(dirpath):
                        os.rmdir(dirpath)
                except: pass
    except Exception as e:
        print(f"Trash cleanup error: {e}")


def restart_trash_clock(path):
    """Start the 30-day purge countdown for something just moved into a `.trash` folder.

    cleanup_trash_async() prunes by each file's MODIFIED time, and a move keeps the time the file
    already had — so a file last edited over a month ago was purged at the very next
    ensure_data_setup() (a Generate, opening the Content Manager), leaving no time to undo a removal.
    Stamping it (every file, for a folder) with the current time makes the 30 days count from the
    removal. Best-effort: a file that can't be stamped just keeps its old time."""
    targets = [path]
    if os.path.isdir(path):
        targets = [os.path.join(root, name) for root, _dirs, files in os.walk(path) for name in files]
    for target in targets:
        try:
            os.utime(target)
        except OSError:
            pass


def backup_to_trash(path, move=False, into=None):
    """Keep a dated copy of a user-data file in the `.trash` folder beside it, before it is replaced.

    `KnownWord.json` -> `.trash/KnownWord.<YYYYmmdd-HHMMSS>.json` (`-1`, `-2`, ... if that name is
    taken) — the naming the Anki sync's Replace uses too (it backs up through here), so every backup of
    a file sits together and sorts by date. Unlike `data/<lang>/.trash`, this folder is never purged.

    A copy is verified byte-for-byte; `move=True` moves the file instead (for one that is being set
    aside, not overwritten). Returns the backup path, or None when there is no file. Raises OSError
    when the backup can't be made — the caller must then leave the original alone.

    A copy is whole or absent: it is written under a short `.part` name of this writer's own, flushed to
    disk and checked, and only then renamed to its dated name. Written in place, a copy cut off part way
    (the store's helper ended by Stop and quit, a crash, a power cut) left a short file that looked like a
    good backup; now it can leave only a `.part`, which nothing reads.

    `into` (YT3): the folder whose `.trash` keeps it, when that isn't the file's own (a heard video's machine
    transcript waits in the local data folder; its copy sits beside the transcript that replaced it). With `move`, the
    file is copied, checked and only then removed — the two folders may be on two drives, where a rename can't go."""
    if not os.path.isfile(path):
        return None
    trash = os.path.join(into if into is not None else os.path.dirname(path), ".trash")
    os.makedirs(trash, exist_ok=True)
    stem, ext = os.path.splitext(os.path.basename(path))
    stamp = time.strftime("%Y%m%d-%H%M%S")
    if move and into is None:
        return _rename_dated(path, trash, stem, stamp, ext)
    import tempfile
    fd, part = tempfile.mkstemp(prefix=".", suffix=".part", dir=trash)
    try:
        os.close(fd)
        shutil.copyfile(path, part)
        with open(part, "rb+") as f:
            os.fsync(f.fileno())
        with open(path, "rb") as a, open(part, "rb") as b:
            if a.read() != b.read():
                raise OSError("the backup copy did not match the original")
        kept = _rename_dated(part, trash, stem, stamp, ext)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    if move:
        os.remove(path)
    return kept


def _rename_dated(src, trash, stem, stamp, ext):
    """Rename `src` onto the first free `<stem>.<stamp>[-n]<ext>` in `trash`; its path. On Windows the rename
    itself refuses a name another writer took meanwhile, so two backups in one second never overwrite each
    other; a scanner holding the new file for a moment (antivirus, a cloud folder's client) is waited out, as
    anki_sync's atomic write waits out a reader."""
    rename = os.rename if sys.platform == "win32" else os.replace
    n, held = 0, 0
    while True:
        dst = os.path.join(trash, f"{stem}.{stamp}{ext}" if n == 0 else f"{stem}.{stamp}-{n}{ext}")
        if os.path.exists(dst):
            n += 1
            continue
        try:
            rename(src, dst)
            return dst
        except FileExistsError:
            n += 1
        except PermissionError:
            held += 1
            if held == 5:
                raise
            time.sleep(0.1)


# --- Fresh library (3.0.1): every place Surasura keeps files, and what Start over does with each ----------------- #
# `profile_parts()` is the one list (the Fresh library spec §4.1-4.4; D31: a profile is these places, never one
# language or a global): every entry of each data place, marked by what *Start over completely* does with it (MOVES:
# into that place's `Backups/start-over-<stamp>/`, by rename; STAYS) and by what *Sort my library again* does (PART:
# some of it goes into the Sorted-again backup, `library_store.start_fresh`'s own steps; STAYS). Each is named by its
# role and its path inside its place, so a record names a part by role and Put back works its path out again here.
# tests/test_profile_parts.py fails when code writes a place this table doesn't name (as `PLACED` does for settings).
MOVES, STAYS, PART = "moves", "stays", "part"
BACKUPS = "Backups"                     # in each place: `Backups/start-over-<stamp>/` (never purged, never moved)
PROFILE_JOURNAL = "profile-move.json"   # in this install's folder: a Start over / Put back in flight (profile_reset)
_INSTALL_DIR = re.compile(r"[0-9a-f]{16}\Z")     # an install's own folder in the local root (`_install_key`)

# (place, name or fnmatch pattern, role, Start over, Sort again). The places, in the order a Start over renames them:
#   install  this install's local folder (`get_local_data_path`): logs, locks, Connect's folder, the window's files
#   roaming  the Houseki roaming root (`persistent_root`): word stores, パターン, Koe, reports, the telemetry id
#   local    the Houseki local root (`local_data_root`): the stores (`libraries`), the installer's and the start
#            gate's notes, every install's folder
#   index    a test root only (`<root>/index`): the word stores and the library stores, where tests keep both
#   library  the library folder (`get_user_data_path`): User Files, data, results (settings.json when portable)
# The library folder is a program's or a checkout's own folder when portable or run from source, so only the names
# below are ever Surasura's there; in every other place an entry the table doesn't name MOVES and is named (`unlisted`).
PARTS = (
    ("install", "logs", "logs", STAYS, STAYS),                   # a problem report needs them
    ("install", "locks", "locks", STAYS, STAYS),                 # the running programs' own (the running marks too)
    ("install", "window-*.lock", "window_lock", STAYS, STAYS),   # one window per sign-in (app/qt/single.py): held now
    ("install", "update_state.json", "update_state", STAYS, STAYS),
    ("install", "hato_update.json", "hato_update", STAYS, STAYS),   # Hato-UP: the day hato's update was started
    ("install", PROFILE_JOURNAL, "journal", STAYS, STAYS),
    ("install", PROFILE_JOURNAL + ".tmp", "journal", STAYS, STAYS),
    ("install", BACKUPS, "backups", STAYS, STAYS),
    ("install", "ukai", "ukai_folder", STAYS, STAYS),           # UKAI-SETUP: the folder the browser loads Ukai from:
    ("install", "ukai.json*", "ukai_folder", STAYS, STAYS),     # the program's own, with its record, its lock and
    ("install", "ukai.lock", "ukai_folder", STAYS, STAYS),      # a swap's two names (`app/services/ukai_setup.py`)
    ("install", "ukai.new", "ukai_folder", STAYS, STAYS),
    ("install", "ukai.old*", "ukai_folder", STAYS, STAYS),
    ("install", "piyo-plugin", "piyo_plugin", STAYS, STAYS),    # ADAPT-991: Piyo's plugin for Claude Code / Codex: the
                                                                 # program's own (names its CLI; their marketplace reads it)
    ("install", "connect", "connect", MOVES, PART),              # Connect's ledger, whitelist, known signal, folder times
    ("install", "indexing", "window_state", MOVES, STAYS),     # CLOSED-1: what was asked to be read (`indexer.owe`)
    ("install", "window_state.json", "window_state", MOVES, STAYS),
    ("install", "guide.json", "window_state", MOVES, STAYS),     # the feature guide's state: one of the window's files
    ("install", "settings_route.json", "window_state", MOVES, STAYS),   # S4: the settings route's progress (settings_walk)
    ("install", "window_cache_*.json", "window_cache", MOVES, STAYS),
    ("install", "arrival_numbers_*.json", "window_cache", MOVES, STAYS),    # CLOSED-2: New arrivals' figures, kept
    ("install", "window_pending_*.json", "window_pending", MOVES, STAYS),
    ("install", "window_marks_*.json*", "window_pending", MOVES, STAYS),   # MARKS-HOLD: ✓s not written at a close
    ("install", "needs_seen_*.json", "needs_seen", MOVES, STAYS),
    ("install", "covers", "covers", MOVES, STAYS),
    ("install", "first_covers", "window_cache", STAYS, STAYS),  # START-COVERS: the first screen's pictures, made again
    ("install", "stones", "window_cache", STAYS, STAYS),        # SOONER-WINDOW: the stones' drawn sheet, no library's own
    ("install", "journey", "journey_own_memo", MOVES, STAYS),   # JOURNEY-SPEED: the page's own-dictionary answers (own_dicts.Memo)
    ("install", "airing_*.json", "airing", MOVES, STAYS),        # AniList's answers, kept as covers are
    ("install", "card_chip_*.json*", "card_chip", MOVES, STAYS),  # Michi-CK2: the ✓'s studied words + last answers
    ("install", "settings_examples_*.json", "window_cache", MOVES, STAYS),   # S6: Settings' example lines, kept until the next Generate
    ("install", "settings_import.json", "settings_import", MOVES, STAYS),
    ("install", "backlog_shows_*.json", "junban_backlog_shows", MOVES, STAYS),
    ("install", "anki-miner-install", "staging", MOVES, STAYS),
    ("install", "anki-miner-setup", "staging", MOVES, STAYS),
    ("install", "ankiconnect-install", "staging", MOVES, STAYS),   # 3.0.1: AnkiWeb's add-on, while it's checked
    ("install", "irodori-queue-*.json", "ai_audio_queue", MOVES, STAYS),     # Iro-AA: the book cards waiting for AI audio
    ("install", "irodori-runs-*.json", "ai_audio_runs", MOVES, STAYS),       # ... each run's Undo (with Connect's ledger)
    ("install", "irodori-heard", "ai_audio_listen", STAYS, STAYS),   # Iro-P: one listen-back's clips for Anki Miner, removed after
    ("install", "youtube", "youtube_hearing", MOVES, STAYS),     # Michi-YT3: machine-captioned videos waiting to be heard
    ("install", "line-sounds", "line_sounds", STAYS, STAYS),     # LINE-SOUND: online lines' sound for ▶, 5 GB at most: no
                                                                 # library's own; its Remove (Space) finds it only here
    ("install", "ukai", "ukai_scratch", STAYS, STAYS),           # UKAI-SCORE: Ukai's scored lines and ▶ pages, swept by age;
                                                                 # FRICTION-UKAI: held.json, links kept through YouTube's wait
    ("roaming", "settings.json", "settings", MOVES, STAYS),      # installed: here; portable: in the library folder
    ("roaming", "telemetry_id.json", "telemetry_id", STAYS, STAYS),     # P7: one install counts once
    ("roaming", "telemetry_url.json", "telemetry_url", STAYS, STAYS),   # stays with the id
    ("roaming", "bin", "tools", STAYS, STAYS),                   # yt-dlp's own program: never a learner's state
    ("roaming", BACKUPS, "backups", STAYS, STAYS),
    ("roaming", "token_store_*", "token_store", MOVES, STAYS),
    ("roaming", "patterns_*", "patterns", MOVES, STAYS),
    ("roaming", "koe_credentials.json", "koe_key", MOVES, STAYS),       # Q5: Koe's key goes too
    ("roaming", "koe_usage.json", "koe_usage", MOVES, STAYS),
    ("roaming", "reports", "reports", MOVES, STAYS),
    ("roaming", "report_outbox", "reports", MOVES, STAYS),       # Send report: the zip waiting (saved reports)
    ("roaming", "report_sent", "reports", MOVES, STAYS),         # the sent zips, kept 90 days
    ("roaming", "report_send.json", "report_send", MOVES, STAYS),    # the Discord name and sender code: as settings
    ("roaming", "youtube_rest_*.json", "youtube_rest", MOVES, STAYS),
    ("roaming", "youtube_hearing_*.json*", "youtube_hearing", MOVES, STAYS),   # ... their queue, in order
    ("roaming", "youtube_hold.json*", "youtube_hold", STAYS, STAYS),    # Yt-B: YouTube's answer to this computer
    ("roaming", "ukai_keystore.json*", "ukai_pairing", STAYS, STAYS),   # UKAI-S1: 鵜 Ukai's pairing (its token)
    ("roaming", "piyo_phone_keystore.json*", "piyo_phone_link", STAYS, STAYS),   # Piyo's phones: the link and its key
    ("local", "library.json", "library_note", STAYS, STAYS),     # P8: the installer's and the start gate's notes
    ("local", "installs.json", "installs_note", STAYS, STAYS),
    ("local", "installs.lock", "installs_note", STAYS, STAYS),
    ("local", "first_run.json*", "first_run_note", STAYS, STAYS),
    ("local", "import.json", "import_note", STAYS, STAYS),
    ("local", "library_move.json", "library_move_note", STAYS, STAYS),   # 3.0.1: *Move my library*'s record (Undo)
    ("local", "locks", "locks", STAYS, STAYS),
    ("local", UPDATE_DIRNAME, "update", STAYS, STAYS),
    ("local", "tools", "tools", STAYS, STAYS),
    ("local", "irodori", "ai_audio_runtime", STAYS, STAYS),      # Iro-AA: the AI voice's program and model, never state
    ("local", "irodori-voices", "ai_voice_packs", STAYS, STAYS),  # Iro-P: the learner's own voice packs, every install's
    ("local", BACKUPS, "backups", STAYS, STAYS),
    ("local", "libraries", "libraries", STAYS, STAYS),           # every install's stores: only this one's move (below)
    ("index", "token_store_*", "token_store", MOVES, STAYS),
    ("index", "library_*", "libraries", STAYS, STAYS),           # the stores' test folder: only this install's move
    ("index", "watch_time_*", "libraries", STAYS, STAYS),        # 鵜 Ukai's watch-time log beside them: as its store
    ("index", BACKUPS, "backups", STAYS, STAYS),
    ("library", "User Files", "user_files", MOVES, PART),        # known words, lists, the manifest, its own backups
    ("library", "data", "data", MOVES, PART),
    ("library", "results", "results", MOVES, STAYS),
    ("library", "settings.json", "settings", MOVES, STAYS),
    ("library", BACKUPS, "backups", STAYS, STAYS),
)
# A store's lock files beside its database stay (whoever holds one holds it open); its other files move with it
STORE_FILE_LOCKS = (".lock", ".wlock")


def profile_places():
    """{place: folder} of this profile, in the order a Start over renames them (`PARTS`' comment); nothing made but
    this install's folder (`get_local_data_path` makes it). Under SURASURA_TEST_ROOT every place is inside the test
    root, and `index` is the stores' test folder."""
    places = {"install": get_local_data_path(), "roaming": persistent_root(), "local": local_data_root()}
    root = os.environ.get("SURASURA_TEST_ROOT")
    if root:
        places["index"] = os.path.join(root, "index")
    places["library"] = get_user_data_path()
    return places


def _store_files():
    """This install's library stores' file names (`library_store.library_db_path`, one per language), and 鵜 Ukai's
    watch-time log beside each (`library_store.watch_log_path`): it goes where its store goes."""
    from app import library_store
    return [os.path.basename(where(lang, get_data_path(lang))) for lang in ("ja", "zh")
            for where in (library_store.library_db_path, library_store.watch_log_path)]


def _rule(place, name):
    import fnmatch
    for where, pattern, role, start_over, sort_again in PARTS:
        if where == place and fnmatch.fnmatchcase(name, pattern):
            return role, start_over, sort_again
    return None


def _part(place, folder, rel, role, start_over, sort_again, unlisted=False):
    return {"place": place, "role": role, "rel": rel, "path": os.path.join(folder, *rel.split("/")),
            "start_over": start_over, "sort_again": sort_again, "unlisted": unlisted}


def _own_store(name, stores):
    return any(name.startswith(store) for store in stores) and not name.endswith(STORE_FILE_LOCKS)


def profile_parts(places=None):
    """Every entry Surasura keeps in this profile's places (`profile_places()`), each a dict {place, role, rel (its
    path inside its place, '/'-separated), path, start_over (MOVES / STAYS), sort_again (PART / STAYS), unlisted},
    place by place in their order. A place that isn't there has none. In the library folder only the names `PARTS`
    lists are Surasura's (anything else there is never touched); elsewhere an entry `PARTS` doesn't name MOVES,
    `unlisted` (never left behind silently: the record names it). Another install's folder in the local root stays;
    of the stores only this install's files move (`library_<lang>_<key>.db` and its -wal, -shm, .bak…, never its lock
    files). Reads folders only: never makes or writes anything."""
    places = places or profile_places()
    stores = _store_files()
    own = {os.path.normcase(os.path.normpath(p)) for p in places.values()}
    out = []
    for place, folder in places.items():
        try:
            names = sorted(os.listdir(folder))
        except OSError:
            continue
        for name in names:
            path = os.path.join(folder, name)
            if os.path.normcase(os.path.normpath(path)) in own:
                continue                                # another place inside this one (a test root's layout)
            rule = _rule(place, name)
            if rule is None and place == "library":
                continue                                # never Surasura's: a program's or a checkout's own files
            if rule is None and place == "local" and _INSTALL_DIR.match(name) and os.path.isdir(path):
                out.append(_part(place, folder, name, "other_install", STAYS, STAYS))
            elif rule is None:
                out.append(_part(place, folder, name, "unlisted", MOVES, STAYS, unlisted=True))
            elif rule[0] != "libraries":
                out.append(_part(place, folder, name, *rule))
            elif place == "index":                      # the test folder holds the store files themselves
                mine = _own_store(name, stores)
                out.append(_part(place, folder, name, "library_store" if mine else "other_store",
                                 MOVES if mine else STAYS, PART if mine else STAYS))
            else:
                try:
                    inside = sorted(os.listdir(path))
                except OSError:
                    continue
                for entry in inside:
                    mine = _own_store(entry, stores)
                    out.append(_part(place, folder, f"{name}/{entry}", "library_store" if mine else "other_store",
                                     MOVES if mine else STAYS, PART if mine else STAYS))
    return out


# --- Reading a file the user supplies or can edit ------------------------------------------------ #
# A file's encoding is a property of the FILE, not of its text. A BOM
# names it: UTF-8's (Notepad's "UTF-8 with BOM", Excel's "CSV UTF-8"), UTF-16's (Notepad's "Unicode") or
# UTF-32's (pysrt honoured it, so a subtitle keeps reading). Without one, strict UTF-8, which a file in
# another encoding practically never passes. Failing that, the encodings the language's own Windows saves
# in, each tried strictly so a wrong guess fails instead of dropping bytes: CP932 (Shift_JIS as Windows
# writes it) for Japanese; GB18030 (GBK's superset), then Big5 as Windows writes it (cp950 — with the
# ETEN characters 恒 裏 碁 that plain Big5 refuses) for Chinese. The first that reads the file as standard
# characters wins: a reading holding a Private Use character (U+E000–F8FF — no standard assigns one) is
# not taken. That is what "strictly" leaves loose: GB18030 reads almost any byte pair, Big5's included,
# and every Big5 comma and full stop (，。) comes out Private Use; cp932 gives the bytes it has no
# character for (0xA0, 0xFD–0xFF) Private Use ones, so a damaged UTF-8 file isn't taken for Shift_JIS.
# Before this, CP932 / UTF-16 / GBK files contributed nothing, silently, and a KnownWord.json or word
# list saved with a BOM or as UTF-16 stopped Generate.
#
# What the app writes itself (settings, results, caches) is UTF-8 and read as it always was.
LEGACY_ENCODINGS = {"ja": ("cp932",), "zh": ("gb18030", "cp950")}
_PRIVATE_USE = re.compile("[\ue000-\uf8ff]")
# UTF-32 LE's BOM begins with UTF-16 LE's, so it is looked for first.
_BOMS = ((codecs.BOM_UTF8, "utf-8-sig"), (codecs.BOM_UTF32_LE, "utf-32"), (codecs.BOM_UTF32_BE, "utf-32"),
         (codecs.BOM_UTF16_LE, "utf-16"), (codecs.BOM_UTF16_BE, "utf-16"))


def _bom_encoding(raw):
    """The encoding the bytes' BOM names, or None."""
    return next((encoding for bom, encoding in _BOMS if raw.startswith(bom)), None)


def _decoding(raw, language, head=False):
    """(text, encoding): the bytes' text by the rule above and the encoding that read it — or (None, None) when no
    encoding reads them whole. `head`: the bytes are a file's first part, so a character cut at their end is left off
    (each encoding's incremental decoder, not told the bytes end there), never taken for damage."""
    def strictly(encoding):
        try:
            if head:
                return codecs.getincrementaldecoder(encoding)("strict").decode(raw, final=False)
            return raw.decode(encoding)
        except UnicodeDecodeError:
            return None
    bom = _bom_encoding(raw)
    if bom:
        text = strictly(bom)
        return (text, bom) if text is not None else (None, None)
    text = strictly("utf-8")
    if text is not None:
        return text, "utf-8"
    for encoding in LEGACY_ENCODINGS.get(language, ()):
        text = strictly(encoding)
        if text is not None and not _PRIVATE_USE.search(text):
            return text, encoding
    return None, None


def decode_text(raw, language=None, errors="replace", name=None, head=False):
    """The text of a file's bytes by THE rule above — the one every reader of a file the user supplies goes
    through: `read_text`, and the source look's script check (`sources._in_script`) on the bytes it read already.
    Its BOM's encoding, else strict UTF-8, else the language's Windows encodings (`language` "ja" / "zh"; None tries
    none), a reading holding a Private Use character refused; line ends read as open() reads them (CRLF and a lone
    CR are "\\n").

    Bytes no encoding reads whole (damaged) are read as their BOM, else UTF-8, says, every bad sequence marked
    U+FFFD — never dropped — with a warning naming the file `name` (none without one). errors="strict" raises
    UnicodeDecodeError instead. `head`: the bytes are a file's first part (`_decoding`)."""
    text = _decoding(raw, language, head)[0]
    if text is None:
        text = raw.decode(_bom_encoding(raw) or "utf-8", errors)
        if name is not None:
            try:
                print(f"Warning: {name} is damaged or in an unknown encoding; "
                      f"its unreadable bytes are marked U+FFFD.")
            except UnicodeEncodeError:
                print("Warning: a file is damaged or in an unknown encoding; its unreadable bytes are marked U+FFFD.")
    return text.replace("\r\n", "\n").replace("\r", "\n")


# A file being replaced this moment (`os.replace`: the known words by a sync, a ✓, Connect) can't be opened on Windows
# until the new one stands there: a PermissionError for a few ms, which stopped a Generate (READ-TRIES). The waits
# before each further try, in seconds: 0.15 in all, what a file that truly can't be read costs more.
READ_WAITS = (0.01, 0.02, 0.04, 0.08)


def _read_bytes(path, waits=READ_WAITS):
    """A file's bytes, tried again (`waits`) while it is being replaced. One that isn't there, and a folder, raise
    at once; one still refused after the last wait raises its own PermissionError."""
    for wait in waits + (None,):
        try:
            with open(path, "rb") as f:
                return f.read()
        except PermissionError:
            if wait is None or os.path.isdir(path):
                raise
            time.sleep(wait)


def read_text(path, language=None, errors="replace", waits=READ_WAITS):
    """The text of a file the user supplies or can edit — content, KnownWord.json, the word lists, a
    frequency list — decoded by the rule above for `language` ("ja" / "zh"; None tries no legacy
    encoding): `decode_text` on its bytes.

    A file no encoding reads whole (damaged) is read as its BOM, else UTF-8, says, every bad sequence
    marked U+FFFD — never dropped — with a warning. errors="strict" raises UnicodeDecodeError instead:
    for a caller that writes the file back, where nothing may be lost to a guess. A file being replaced this moment is
    read once the new one is there (`_read_bytes`; `waits=()`: one try, for a window's own thread)."""
    return decode_text(_read_bytes(path, waits), language, errors, name=os.path.basename(path))


# Adding to such a file is done in its own encoding — the one read_text reads it in — and with its own line ends:
# UTF-8 added to a Shift_JIS list (what the Content Manager's graduation did to GraduatedList.txt) made a file no
# encoding reads whole, which read_text then reads as UTF-8: every word the list held before came out U+FFFD. A
# BOM's encoding goes on without a second BOM.
_CONTINUED = ((codecs.BOM_UTF8, "utf-8"), (codecs.BOM_UTF32_LE, "utf-32-le"), (codecs.BOM_UTF32_BE, "utf-32-be"),
              (codecs.BOM_UTF16_LE, "utf-16-le"), (codecs.BOM_UTF16_BE, "utf-16-be"))


def append_text(path, text, language=None):
    """Add `text` to the end of a file the user can edit (a word list) in the file's own encoding (§ above); a new
    or empty file, or one no encoding reads whole, gets UTF-8. When the file's encoding has no character for part
    of `text` (𠮟 for a Shift_JIS list), the file is rewritten in UTF-8 with `text` added — a dated copy kept first
    (backup_to_trash; OSError when it can't be made, and the file is left alone) — so no word is lost."""
    raw = b""
    if os.path.isfile(path):
        with open(path, "rb") as f:
            raw = f.read()
    old, encoding = _decoding(raw, language) if raw else ("", "utf-8")
    encoding = next((bomless for bom, bomless in _CONTINUED if raw.startswith(bom)), encoding or "utf-8")
    if old and "\r\n" in old:
        text = text.replace("\r\n", "\n").replace("\n", "\r\n")
    try:
        data = text.encode(encoding)
    except UnicodeEncodeError:
        backup_to_trash(path)
        with open(path + ".tmp", "w", encoding="utf-8", newline="") as f:
            f.write(old + text)
        os.replace(path + ".tmp", path)
        return
    with open(path, "ab") as f:
        f.write(data)


# Python's csv refuses a field over 131,072 characters, and a list's `Sources` names every file a word is in: on a
# library of a few thousand files and few known words — a new user's — a common word passes it (a7: New arrivals, the
# shadow check and Connect's list all failed). C's long is 32 bits on Windows, so sys.maxsize can't be the limit.
LIST_FIELD_LIMIT = 2 ** 31 - 1


def list_reader(f, header=True, delimiter=","):
    """A csv reader for one of Generate's lists (`results/*.csv`, or a list written the same way) on the open file
    `f`: `csv.DictReader` (header=False: `csv.reader`), the field limit raised for the process first. Every reader of
    a list reads through it (`delimiter`: a known-words list's tab or semicolon, MIGAKU-LIST)."""
    import csv
    if csv.field_size_limit() < LIST_FIELD_LIMIT:
        csv.field_size_limit(LIST_FIELD_LIMIT)
    return csv.DictReader(f, delimiter=delimiter) if header else csv.reader(f, delimiter=delimiter)


def write_app_log(msg):
    """One line (or a traceback) in the app's log, `<local data>/logs/app_debug_log.txt`, stamped with the time to the
    millisecond and the process (several children write it at once). Every writer of the log writes through it
    (`app_entry.log_error`, the window's `applog.log`). Logging never stops the app."""
    try:
        from datetime import datetime
        folder = os.path.join(get_local_data_path(), "logs")
        os.makedirs(folder, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        with open(os.path.join(folder, "app_debug_log.txt"), "a", encoding="utf-8") as f:
            f.write(f"{stamp} [{os.getpid()}] {msg}\n")
    except Exception:
        pass


def build_subprocess_env(frozen=None):
    """Environment for a child process launched by run_command_async (analyzer / importers / indexer).

    Forces the child's stdio to UTF-8 so the parent's strict-UTF-8 stdout capture never chokes on
    locale-encoded bytes: a source-mode script otherwise encodes stdout in the OS locale (cp1252 on
    Windows), turning e.g. an em-dash into byte 0x97 and crashing the capture with "invalid start
    byte". Also puts the project root on PYTHONPATH in source mode so `from app import ...` resolves.

    Drops an inherited QT_QPA_PLATFORM (the window's spec 04 §4.1): a window started under a test harness's
    `offscreen` platform would otherwise hand it to a child, and a child that opens a window draws it to nothing.
    """
    if frozen is None:
        frozen = is_frozen()
    env = os.environ.copy()
    env.pop("QT_QPA_PLATFORM", None)
    env["PYTHONIOENCODING"] = "utf-8"
    if not frozen:
        project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        env["PYTHONPATH"] = (project_root + os.pathsep + env["PYTHONPATH"]
                             if "PYTHONPATH" in env else project_root)
    return env
