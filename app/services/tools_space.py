"""Tools' *What's taking space?* (the Settings revamp, S15; Tools r2, ratified 2026-12-15): what each tool keeps on
this computer — pure, Qt-free, read by `app/qt/settings_tools.py` (the window paints the lines).

**The things** (`THINGS`): AI voice (its runtime, `modules.irodori.runtime.home`), Covers (what their remove deletes
for this library: its store's fetched covers in `<local data>/covers` and the YouTube window's pictures there; the
other library's stay, so are not counted: `_covers_size`), YouTube lines (the videos' sounds kept for the journey's ▶:
`app.line_sounds`), Anki Miner (its program's folder and its home), hato (its
program's folder, from its tools entry) and YouTube's helper (the managed yt-dlp's folder). Each folder is found by its owner's own code; a folder that
isn't there, or can't be read, counts 0 — never an error.

**Measured** (`measure`) on a worker, never on the window's thread, and only after the page's first build turn (the
caller's rule); kept for the session (`cached`, `keep`) — what a press removed is measured again (`forget`). Nothing is
written: no file, no folder.

**Remove** is never here: a line offers its owner's own remove (`REMOVES`: AI voice's row, the covers' fetcher; their
presses' keys `REMOVE_KEYS`, heard wherever they are pressed) or none (Anki Miner, hato and YouTube's helper have no remove in Surasura: their lines say only the size).

**Install** (`install_sizes`): AI voice not here, its line says what its install takes (`runtime.SIZE_GB`, the size the
voice's own row tells before its press) and opens its panel — no install of its own, nothing fetched.
"""
import os
import shutil
import stat
import time
from collections import namedtuple

THINGS = ("ai_voice", "covers", "line_sounds", "anki_miner", "hato", "youtube")
REMOVES = ("ai_voice", "covers", "line_sounds")            # a line whose owner has a remove of its own (S15, the lead's ruling)
PANELS = {"anki_miner": "anki_miner", "hato": "hato", "youtube": "youtube"}     # no remove: the line opens its panel
REMOVE_KEYS = ("irodori:remove", "settings:remove_downloaded_covers", "line_sounds:remove")    # the owners' presses (any place they're made)

# A thing's size: bytes, and the files counted (Covers says its number)
Size = namedtuple("Size", "bytes files")
# A measure: {thing: Size} (only the things found), the drive's free bytes (None: not read), how long it took, and AI
# voice's install (`install_sizes`: None when its module isn't here)
Space = namedtuple("Space", "sizes free seconds install", defaults=(None,))

_SESSION = {}                               # library -> the session's last measure of it (`keep`), until `forget`


# --- where each thing is: its owner's own code ------------------------------------------------------------------- #
def _ai_voice(_settings):
    from modules.irodori import runtime
    return [runtime.home()]


def _anki_miner(settings):
    """Its installed folder (the registry's or the default) and its home; a program the learner picked elsewhere counts
    itself alone (its folder may be Downloads, or a source checkout)."""
    from app.connect import anki_miner
    program = anki_miner.find(settings)
    if not program:
        return []
    folder = os.path.dirname(os.path.abspath(program))
    installed = [os.path.normcase(os.path.abspath(f)) for f in (anki_miner._registry_location(),
                                                                anki_miner._default_location()) if f]
    return [folder if os.path.normcase(folder) in installed else program, anki_miner.home()]


def _hato(_settings):
    """hato's folder when it holds hato's own programs (its update's set), else its program alone."""
    from app.services import hato_update
    cli = hato_update.hato_cli()
    if not cli:
        return []
    folder = os.path.dirname(os.path.abspath(cli))
    ext = ".exe" if os.name == "nt" else ""
    ours = all(os.path.isfile(os.path.join(folder, name + ext)) for name in hato_update.PROGRAMS)
    return [folder] if ours else [cli]


def _youtube(_settings):
    from modules.youtube_downloader import ytdlp_manager
    return [ytdlp_manager._bin_dir()]


WHERE = {"ai_voice": _ai_voice, "anki_miner": _anki_miner, "hato": _hato, "youtube": _youtube}


def _covers_size(language):
    """What *Remove downloaded covers* frees for this library -> Size: the files its store's fetched, unlocked covers
    name (`library_store.read_downloaded_covers`, the remove's own rows) and the YouTube window's pictures (`video-*`,
    `covers_online.drop_window_pictures`), from one listing of the cache. No library, or a store not readable now: 0."""
    from app import library_store, path_utils
    if not language:
        return Size(0, 0)
    names = library_store.read_downloaded_covers(language, path_utils.get_data_path(language))
    if names is None:
        return Size(0, 0)
    names = set(names) | {n + ".part" for n in names}      # (a half-written one goes with it: `drop_cached`)
    total = files = 0
    try:
        with os.scandir(os.path.join(path_utils.get_local_data_path(), "covers")) as entries:   # (never made here)
            for entry in entries:
                if entry.name in names or entry.name.startswith("video-"):
                    try:
                        if entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                            files += not entry.name.endswith(".part")      # (the covers counted: whole ones)
                    except OSError:
                        pass
    except OSError:                                      # no cache folder yet: nothing to free
        pass
    return Size(total, files)


def folders(thing, settings):
    """`thing`'s folders, by its owner's code -> a list ([] when it isn't here, its module missing, the look failed,
    or — Covers — it isn't measured by folder). Never raises."""
    try:
        return [p for p in WHERE[thing](settings or {}) if p] if thing in WHERE else []
    except Exception:                                    # noqa: BLE001 — a module missing or a look failing: none
        return []


def size_of(paths):
    """The bytes and files under `paths` (a file counts itself; a path named twice, or inside another named, once) ->
    Size. A path that isn't there, or a file that can't be read, counts 0. `os.scandir`: on Windows a folder's listing carries each file's size,
    so a file costs no look of its own (the AI voice's ~53,000 files: the budget in the register)."""
    total = files = 0
    kept = []
    for key, path in sorted({os.path.normcase(os.path.abspath(p)): p for p in paths}.items()):
        if any(key == k or key.startswith(k.rstrip(os.sep) + os.sep) for k in kept):   # (sorted: a folder before
            continue                                                                       # what is inside it)
        kept.append(key)
        if os.path.isfile(path):
            try:
                total, files = total + os.path.getsize(path), files + 1
            except OSError:
                pass
            continue
        stack = [path]
        while stack:
            try:
                with os.scandir(stack.pop()) as entries:
                    for entry in entries:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                if not _junction(entry):     # a link elsewhere is not this thing's (no loop)
                                    stack.append(entry.path)
                            elif entry.is_file(follow_symlinks=False):
                                total += entry.stat(follow_symlinks=False).st_size
                                files += 1
                        except OSError:
                            pass
            except OSError:                              # not there, or not readable: 0
                pass
    return Size(total, files)


def _junction(entry):
    """A folder that is a link elsewhere (a Windows junction is no symlink to `is_dir`): its reparse-point mark, read
    from the listing (no look of its own)."""
    attributes = getattr(entry.stat(follow_symlinks=False), "st_file_attributes", 0)
    return bool(attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT) if attributes else False


def free_bytes():
    """The free bytes on the drive that holds this install's local data (AI voice and the covers go there), None when
    it can't be read."""
    try:
        from app import path_utils
        path = path_utils.local_data_root()
        while path and not os.path.exists(path):
            parent = os.path.dirname(path)
            if parent == path:
                break
            path = parent
        return shutil.disk_usage(path).free
    except Exception:                                    # noqa: BLE001 — no answer: the head says no free
        return None


def measure(settings, language=None, clock=time.perf_counter):
    """(A worker.) Every thing found and its size (Covers: this `language`'s library's), the free bytes, the seconds it
    took -> Space. A thing with no folder or nothing in it is left out."""
    start = clock()
    sizes = {}
    for thing in THINGS:
        got = _sized(thing, settings, language)
        if got.bytes > 0:
            sizes[thing] = got
    return Space(sizes, free_bytes(), clock() - start, install_sizes())


def _sized(thing, settings, language):
    if thing == "line_sounds":                           # LINE-SOUND: the sounds kept for ▶, both languages'
        from app import line_sounds
        return Size(*line_sounds.size())
    if thing != "covers":
        return size_of(folders(thing, settings))
    try:
        return _covers_size(language)
    except Exception:                                    # noqa: BLE001 — a look failing: none
        return Size(0, 0)


def install_sizes():
    """AI voice's install as its own row says it before the press (`runtime.SIZE_GB`) -> (bytes on the processor, on a
    graphics card), or None: its module isn't here."""
    try:
        from modules.irodori import runtime
        cpu = runtime.SIZE_GB["cpu"]
        gpu = max((v for k, v in runtime.SIZE_GB.items() if k != "cpu"), default=cpu)
        return int(cpu * 1e9), int(gpu * 1e9)
    except Exception:                                    # noqa: BLE001 — no AI voice here
        return None


def cached(language=None):
    """The session's measure of this library (Covers are a library's), or None (never measured, forgotten, or another
    library's)."""
    return _SESSION.get(language)


def keep(space, language=None):
    _SESSION[language] = space
    return space


def forget():
    """A press removed something (or a test starts): the next look measures again, either library's."""
    _SESSION.clear()


# --- what the lines say ------------------------------------------------------------------------------------------ #
def order(space):
    """The things found, biggest first (ties: `THINGS`' order)."""
    sizes = space.sizes if space is not None else {}
    return sorted(sizes, key=lambda t: (-sizes[t].bytes, THINGS.index(t)))


def total(space):
    return sum(s.bytes for s in space.sizes.values()) if space is not None else 0


def share(space, thing):
    """`thing`'s bar, 1–100: its size against the biggest's (a thing found is never 0: its bar shows a dot)."""
    biggest = max((s.bytes for s in space.sizes.values()), default=0)
    return max(1, round(100 * space.sizes[thing].bytes / biggest)) if biggest else 0


def words(n):
    """Bytes as a learner reads them (decimal, as the AI voice's own line): 31 MB, 512 MB, 5.0 GB, 212 GB, 120 KB."""
    n = max(0, int(n or 0))
    if n >= 99_950_000_000:                      # (the unit picked after rounding: never "1000 MB" or "100.0 GB")
        return f"{n / 1e9:.0f} GB"
    if n >= 999_500_000:
        return f"{n / 1e9:.1f} GB"
    if n >= 999_500:
        return f"{n / 1e6:.0f} MB"
    if n >= 1_000:
        return f"{n / 1e3:.0f} KB"
    return f"{n} B"
