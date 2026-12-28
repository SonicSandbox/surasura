"""A manga volume that is only its page images, read by Anki Miner (06-manga-read-the-pages.md, 2026-12-22; PROVISIONAL
words). The looks name it (`sources._raw_volumes`: a `.cbz` / `.zip` or a folder of page images, no `.mokuro` beside
it), *Needs you* lists it with *No text yet* and **Read its pages**, and that press — never anything by itself — has
Anki Miner 3.13's `ocr` (Z-15, its `features` name it) write `<volume>.mokuro` beside it, which the next look takes in
as a book (M1).

- **One volume at a time** (`read`, the page reader's install before it included): a second press meanwhile asks and
  starts nothing and says so (`pressed`: BUSY). A `.mokuro` of the learner's own is never replaced: looked for
  before the start and all the while Anki Miner reads, which one come ends.
- **The job** is Anki Miner's: `{schema, run_dir, profile, language, episodes: [{run_id, volume}]}`, the library's own
  language in it; its run folder is new for each run (an earlier stop's `cancel` is never this one's) and goes after.
  Never Anki.
- **The pages are read from a copy** (MANGA-TRY) with a plain name, in Surasura's own folder (`_stage`): the launcher uv
  makes for mokuro passes its arguments on in the PC's own code page, so a Japanese or Chinese name came out as `???`
  (*Invalid path*) on a Windows set to another language. An archive's pages are unpacked there, never by mokuro (a stopped
  one left them in Windows' temp folder). Too little room is said before the copy, a slow one shows its percent
  (`on_copy`), and a stop ends it between two pieces. mokuro's page cache stays there, so a stopped read goes on where it
  was; the copy goes. So nothing of the learner's folder is written but the finished `.mokuro` (`_bring`), under its own
  names, never over one that is there: mokuro itself writes into every `.mokuro` beside the one it reads.
- **What a crash left** goes at the next look or press, whichever library is shown (`_clear`): the copies, the run's folder,
  and the half-written file beside a volume, whose name (no learner's file has it) is remembered before it is made.
- **Its page reader** (`ready`, `install`): Anki Miner's own `setup --ocr` (Z-22), only after the learner's yes in the
  window. Surasura downloads nothing. Judged by its `ocr` item alone: `--ocr` installs the video reader too, whose
  failure is no matter here. The models it reads with (about 1 GB) come with its first read, so that one needs a yes
  too (`models_here`).
- **The record** (`state_path`, local data beside Connect's ledger): each volume's last run — RUNNING, DONE with
  `pages_failed`, FAILED or STOPPED with one plain line why. A RUNNING one this process isn't running was interrupted.
  `tidy` (the looks' worker) names the library part a read volume's unread pages are said on (`note`): its first part's
  alone, so a title's row counts them once.

Standard library only; no Qt, no Tk. `pressed`, `read`, `install`, `ready` and `offer` block: run them on a worker."""
import hashlib
import json
import logging
import math
import os
import re
import shutil
import threading
import time
import uuid

log = logging.getLogger("surasura.manga_pages")

FEATURE = "ocr"                     # Anki Miner's `version` names it from 3.13
JOB_KIND = "read-pages"             # the job registry's kind (`services.jobs.RESOURCES`)
READY, NO_MINER, OLD_MINER = "ready", "no-miner", "old-miner"        # `offer`
BUSY, NO_READER, NO_MODELS = "busy", "no-reader", "no-models"        # `pressed`; the last two: what a yes is asked for
BY_HAND = "by-hand"                 # `pressed`: only Anki Miner's own window installs its page reader with nothing lost
OWN_PROFILE = "Surasura's page reader"          # PROVISIONAL: the Anki Miner profile `install` runs on (`_install_on`)
IN_ITS_WINDOW = "install it in Anki Miner: Utilities → Manga OCR → Install mokuro"    # PROVISIONAL
RUNNING, DONE, FAILED, STOPPED = "running", "done", "failed", "stopped"
HAS_TEXT = "has-text"               # a `.mokuro` came while it was read
STATE_VERSION = 1
READ_TIMEOUT = 12 * 60 * 60.0       # one volume (a slow computer with no graphics card)
SETUP_TIMEOUT = 6 * 60 * 60.0       # 3 GB, 7 GB with an NVIDIA card
STOP_S = 60.0                       # a stopped call is given this long to end by itself
INTERRUPTED = "Surasura closed before it was done"
STOPPED_WHY = "Stopped before it was done"
NO_PAGE = "Anki Miner couldn't read one of its pages"      # PROVISIONAL
CLOSED_FOLDER = "its folder takes no new file, and its text goes beside it"           # PROVISIONAL
NO_ROOM = "not enough room on drive {drive}: it needs {need} GB for a while, {free} GB is free"                # PROVISIONAL
NO_PAGES = "no page image is in it any more"                   # PROVISIONAL
CRASHED = "Anki Miner's page reader stopped by itself: press again to go on from there"                  # PROVISIONAL
DISK_FULL = "this computer's disk is full"
ROOM = 200 * 2 ** 20                # left free beside a volume's copy
PIECE = 2 ** 20                     # copied between two looks at a stop
COPY_SAID_S = 1.0                   # a copy done sooner says nothing of itself
CLEAR_S = 30.0                      # a press waits this long at most for `_clear`
LANGUAGES = ("ja", "zh")
LONG = 160                          # characters of Anki Miner's own words said at most

_read_lock = threading.Lock()       # one volume at a time in a process, its install included
_state_lock = threading.Lock()
_reading = set()                    # the keys being read by this process
_MINERS = {}                        # Anki Miner's program -> {"stamp", "miner": (path, profile, its version) or None}
_NOTES = {}                         # the state file as last read: {its path: {"stamp", "data", "at"}}
NO_CARD = {"CUDA_VISIBLE_DEVICES": "-1"}         # its reader (PyTorch) finds no graphics card: it reads on the processor
_card = [True]                      # False once the graphics card here read no page of a volume (an older NVIDIA one)
CARD = "card"                       # its record (`state_path`), for the starts to come: `_card_reads`
CARD_FAILS = 2                      # starts at which it read no page before it isn't tried again
CARD_AGAIN_S = 30 * 24 * 3600.0     # ... but once in this long
NOTES_FRESH_S = 1.0                 # `note` asks the file's time at most this often


# --- the record ---------------------------------------------------------------------------------------------------- #
def state_path(language):
    from app.connect import ledger
    return os.path.join(ledger.folder(), f"manga-pages-{language}.json")


def _key(path):
    from app import library_store as ls
    return ls.path_key(os.path.abspath(path))


def _load(language):
    try:
        with open(state_path(language), encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and data.get("version") == STATE_VERSION and \
                isinstance(data.get("volumes"), dict) and isinstance(data.get("rows"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"version": STATE_VERSION, "volumes": {}, "rows": {}}


def _save(language, data):
    path = state_path(language)
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(path + ".tmp", path)
    except OSError as e:
        log.warning("What became of a manga volume couldn't be remembered (%s): %r", path, e)
    _NOTES.pop(path, None)


def _write(language, volume, **state):
    with _state_lock:
        data = _load(language)
        data["volumes"][_key(volume)] = dict(state, at=time.time())
        _save(language, data)


def record(language, volume):
    """The last run of `volume` -> {"status", …}, or {} (never read here)."""
    return _load(language)["volumes"].get(_key(volume)) or {}


def why(language, volume, data=None):
    """The one plain line why its last read ended with no text, or None."""
    said = (data or _load(language))["volumes"].get(_key(volume)) or {}
    if said.get("status") == RUNNING:
        return None if _key(volume) in _reading else INTERRUPTED
    return said.get("why") if said.get("status") in (FAILED, STOPPED) else None


def offered(language, volumes, settings, path=None):
    """(A worker.) What the *Needs you* card says of the looks' `volumes` ({"path", "pages", "outside"}s) -> {"volumes":
    those still with no text (one read since the look is left out), "offer": READY / NO_MINER / OLD_MINER, "why": {its
    path: the line why}}, or None (none)."""
    data = _load(language)
    left = [v for v in volumes or () if not (
        (data["volumes"].get(_key(v["path"])) or {}).get("status") in (DONE, HAS_TEXT) and
        os.path.exists(output(v["path"])))]
    if not left:
        return None
    whys = {v["path"]: why(language, v["path"], data) for v in left}
    return {"volumes": tuple(left), "offer": offer(language, settings, path),
            "why": {k: w for k, w in whys.items() if w}}


def one_each(volumes):
    """The looks' `volumes`, each once: two sources can list one (a source that is the volume itself, and the folder
    above it added since). The one that can be read (not `outside`) is kept, with its own source."""
    out = {}
    for v in volumes or ():
        key = _key(v["path"])
        if key not in out or out[key].get("outside") and not v.get("outside"):
            out[key] = v
    return tuple(out.values())


def output(volume):
    """The `.mokuro` Anki Miner writes for `volume` (mokuro's own rule)."""
    return (volume if os.path.isdir(volume) else os.path.splitext(volume)[0]) + ".mokuro"


# --- a read volume's row ------------------------------------------------------------------------------------------- #
def tidy(store, language):
    """(The looks' worker, after each look.) The rows a read volume's unread pages are said on, kept true: the first
    library part of each DONE volume with `pages_failed` whose `.mokuro` is still the one Anki Miner wrote. Written, and those
    rows drawn again, only when that moved. Never raises."""
    try:
        if _read_lock.acquire(blocking=False):                    # (none is read now)
            try:
                _clear()                                          # what a read cut off (a crash, the power) left
            finally:
                _read_lock.release()
        with _state_lock:
            data = _load(language)
            rows, moved = {}, False
            for said in data["volumes"].values():
                n, text = said.get("pages_failed"), said.get("mokuro")
                if said.get("status") != DONE or not n or not text:
                    continue
                try:
                    st = os.stat(text)
                    if [st.st_size, st.st_mtime_ns] != said.get("stamp"):
                        said["pages_failed"], moved = 0, True         # another reading's file since: nothing known
                        continue
                except OSError:
                    pass                                              # its folder away: as it was
                rel = _first_part(store, text)
                if rel:
                    rows[rel] = n
            if rows == data["rows"] and not moved:
                return
            changed = {r for r in set(rows) | set(data["rows"]) if rows.get(r) != data["rows"].get(r)}
            data["rows"] = rows
            _save(language, data)
        if changed:
            from app import library_store as ls
            ids = [i for r in changed for (i,) in
                   store.conn.execute("SELECT id FROM items WHERE rel_key = ?", (ls.path_key(r),))]
            if ids:
                store.refeed(ids)
    except Exception as e:
        log.info("What manga rows say of their unread pages waits for the next look: %r", e)


def _first_part(store, text):
    """The library path of the first part taken in from the `.mokuro` at `text`, or None."""
    from app import library_store as ls
    start = ls.origin_key(text) + "#"
    found = store.conn.execute("SELECT p.content_key, i.rel_path FROM pairings p JOIN items i ON i.id = p.item_id "
                               "WHERE p.content_key >= ? AND p.content_key < ?", (start, start[:-1] + "$")).fetchall()
    parts = [(int(k[len(start):]), rel) for k, rel in found if k[len(start):].isdigit()]
    return min(parts)[1] if parts else None


def note(rel_path, language=None):
    """How many of its volume's pages couldn't be read, on the one row that says it (`tidy`), else None. A dict look:
    the file's time is asked at most every NOTES_FRESH_S; never raises."""
    if not rel_path:
        return None
    for lang in ([language] if language else ("ja", "zh")):
        try:
            n = _rows(lang).get(rel_path)
        except Exception:
            n = None
        if n:
            return n
    return None


def _rows(language):
    path = state_path(language)
    held = _NOTES.get(path)
    now = time.monotonic()
    if held is not None and now - held["at"] < NOTES_FRESH_S:
        return held["data"]
    try:
        st = os.stat(path)
        stamp = (st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = None
    if held is None or held["stamp"] != stamp:
        held = {"stamp": stamp, "data": _load(language)["rows"] if stamp is not None else {}}
    held["at"] = now
    _NOTES[path] = held
    return held["data"]


# --- Anki Miner ---------------------------------------------------------------------------------------------------- #
def _miner(settings, path=None):
    """((its program, the profile its calls name, its version), READY) of the Anki Miner here, or (None, NO_MINER / OLD_MINER). Asked
    again only when its program or settings change (S19); one that can't be asked now: OLD is never said of it."""
    from app.connect import anki_miner
    try:
        exe = path if path is not None else anki_miner.find(settings)
    except Exception:
        exe = None
    if not exe:
        return None, NO_MINER
    stamp = anki_miner.stamp(exe)
    held = _MINERS.get(exe)
    if held is not None and stamp is not None and held["stamp"] == stamp:
        return held["miner"], READY if held["miner"] else OLD_MINER
    try:
        info, listed = anki_miner.look_ups(exe, stamp, keep=anki_miner.keeps_look_ups(settings),
                                           wants=lambda found: FEATURE in (found.get("features") or ()))
        miner = None
        if FEATURE in (info.get("features") or ()):
            name = str((settings or {}).get("connect_anki_miner_profile") or anki_miner.DEFAULT_PROFILE)
            try:
                profile = anki_miner.choose_profile(info, listed or (), name)
            except anki_miner.AnkiMinerError:
                profile = None              # a profile it lacks: its active one (reading pages needs no deck)
            miner = (exe, profile, info.get("app"))
    except Exception as e:
        log.warning("Anki Miner can't be asked about reading pages now (asked again later): %r", e)
        return None, NO_MINER
    _MINERS[exe] = {"stamp": stamp, "miner": miner}
    return miner, READY if miner else OLD_MINER


def offer(language, settings, path=None):
    """(A worker.) Can the Anki Miner here read pages: READY, NO_MINER, or OLD_MINER (it needs a newer one)."""
    return _miner(settings, path)[1]


def ready(language, settings, path=None):
    """(A worker.) Is its page reader for `language` installed -> True / False; None: no Anki Miner that reads pages, or
    it can't be asked now (busy)."""
    from app.connect import anki_miner
    miner, _said = _miner(settings, path)
    if miner is None:
        return None
    try:
        answer = anki_miner.check(miner[0], language, miner[1])
    except anki_miner.AnkiMinerError as e:
        log.info("Anki Miner's page reader can't be checked now: %s", e.message)
        return None
    return any(i.get("name") == "ocr" and i.get("ok") for i in answer.get("items") or () if isinstance(i, dict))


def models_here(language):
    """Are the models Anki Miner reads pages with here? Its first read downloads them into its home (`uv/model_cache`),
    asking no one. A Chinese read needs only the text finder there, so a Japanese one still lacks its own model
    (`huggingface`; the learner's own HF_HOME holds it elsewhere)."""
    from app.connect import anki_miner
    folder = os.path.join(anki_miner.home(), "uv", "model_cache")
    return os.path.isdir(folder) and (language != "ja" or bool(os.environ.get("HF_HOME")) or
                                      os.path.isdir(os.path.join(folder, "huggingface")))


def pressed(language, settings, path=None):
    """(A worker; the learner's press.) What it meets -> READY; BUSY (a volume is read, or the page reader installed for
    one); NO_READER / NO_MODELS (a download first: the window asks, and `read` gets the yes); BY_HAND (its page
    reader is missing, and its `setup` would delete a dictionary of the learner's); None: Anki Miner can't be asked now."""
    if _reading:
        return BUSY
    here = ready(language, settings, path)
    if here is None:
        return None
    if not here:
        miner, _said = _miner(settings, path)
        return None if miner is None else BY_HAND if _install_on(language, *miner[1:]) == BY_HAND else NO_READER
    return READY if models_here(language) else NO_MODELS


def _install_on(language, profile, version):
    """Which Anki Miner profile its `setup --ocr` runs on: it also puts in the dictionaries and lists it recommends, sets
    them first and switches them on, and no option leaves those out. -> `profile`, the learner's, where that changes
    nothing (None: the one Anki Miner uses); OWN_PROFILE, one of its own, where it would (the page reader is one for all
    profiles, the order and the switches are each profile's); BY_HAND where it would delete a dictionary of the
    learner's from the folder all share."""
    from app import own_dicts
    if own_dicts.rebuild_keeps(language, profile):
        return profile
    return BY_HAND if own_dicts.setup_deletes(language, version) else OWN_PROFILE       # (OWN_PROFILE is made from the active one)


def _own_profile(exe, language, version, folder):
    """The id of OWN_PROFILE, made (a copy of the learner's active one, which stays active) or set to `language`, with
    Anki Miner's own `settings-import`; BY_HAND when the learner has made it the active one, or its dictionaries' folder
    (as it was when made) holds one `setup` would delete. Raises AnkiMinerError."""
    from app import own_dicts
    from app.connect import anki_miner
    listed = anki_miner.profiles(exe)
    found = anki_miner.profile_id(listed, OWN_PROFILE)
    if any(p.get("id") == found and p.get("active") for p in listed if found):
        return BY_HAND
    made = anki_miner.settings_import(exe, language, {}, folder,
                                      **({"profile": found} if found else {"name": OWN_PROFILE}))
    return BY_HAND if own_dicts.setup_deletes(language, version, made["profile"]) else made["profile"]


def _run(exe, args, out, stop, cancel, poll, timeout, bind, env=None):
    """One of Anki Miner's long calls, started (`anki_miner.start`, below the window's priority: behind the scenes, tier
    T2 as its job, `jobs.TIERS`) and waited for -> its verdict. `stop()`: `cancel()`
    asks it to end; not ended STOP_S later, it is ended — as it is, before this raises, when the waiting itself fails.
    Raises AnkiMinerError."""
    from app.connect import anki_miner
    proc = anki_miner.start(exe, args, out, bind=bind, below=True, **({"env": env} if env else {}))
    began, asked = time.monotonic(), None
    try:
        while True:
            verdict = anki_miner.ended(proc, out)
            if verdict is not None:
                return verdict
            now = time.monotonic()
            if asked is None and (stop() or now - began > timeout):
                asked = now
            if asked is not None:
                cancel()
                if now - asked > STOP_S:
                    anki_miner._stop(proc)
            poll()
            time.sleep(anki_miner.POLL_S)
    finally:
        if proc.poll() is None:
            anki_miner._stop(proc)


_COLOURS = re.compile(r"\x1b\[[0-9;]*m")
_NO_FILE = "mokuro did not produce "            # Anki Miner's head over mokuro's last lines: the reason is among them
_RAISED = re.compile(r"(?:[A-Za-z_]\w*\.)*([A-Za-z_]\w*)(?:: (\S.*)|(?<=Error)|(?<=Exception))$")  # a traceback's last line
_FRAME = re.compile(r"(?:> |  )File ")
_LOGGED = re.compile(r"\| (?:ERROR|CRITICAL) *\| .*? - (\S.*)$")


def _crashed(words):
    """Do Anki Miner's `words` say that mokuro's process crashed (a Windows fault's exit code), not that it failed?"""
    code = re.match(r"mokuro did not produce .*\(exit code (\d+)\)", str(words or ""))
    return bool(code) and int(code[1]) >= 0xC0000000


def _plain(words, else_="Anki Miner couldn't read it"):
    """Anki Miner's own words as one plain line, cut: its first — but the reason below a *mokuro did not produce …*: the
    error its last traceback ends in, else the last one logged."""
    lines = [ln.rstrip() for ln in _COLOURS.sub("", str(words or "")).splitlines() if ln.strip()]
    said = lines[0].strip() if lines else else_
    if said.startswith(_NO_FILE):
        below = max((n for n, ln in enumerate(lines) if ln.startswith("Traceback") or _FRAME.match(ln)), default=len(lines))
        raised = next(filter(None, map(_RAISED.match, lines[below + 1:])), None)       # (what ends a traceback)
        logged = [m for m in map(_LOGGED.search, lines[1:]) if m]
        if raised:
            name, why = raised.groups()
            said = why if why and " " in why else f"{name}: {why}" if why else name
        elif logged:
            said = logged[-1][1]
    from app.connect import anki_miner
    if _crashed(words):
        return CRASHED
    if anki_miner.NO_SPACE.search(said):
        return DISK_FULL
    return said if len(said) <= LONG else said[:LONG - 1].rstrip() + "…"


def install(language, settings, stop=None, on_progress=None, path=None):
    """(`read`'s first step, only after the learner's yes.) Anki Miner's own `setup --ocr`, its progress in *Finish its
    setup*'s folder (a Connect told BUSY meanwhile says Anki Miner is finishing its setup), on the profile that leaves
    the learner's dictionaries, their order and their switches as they are (`_install_on`). `on_progress(percent)`: None
    while there is no count (a small file is whole all through the big download after it, which gives none). -> None
    once installed; STOPPED; else the reason in plain words."""
    from app.connect import anki_miner
    stop, on_progress = stop or (lambda: False), on_progress or (lambda _pct: None)
    miner, _said = _miner(settings, path)
    if miner is None:
        return "no Anki Miner that reads pages is here"
    staging = anki_miner.setup_folder()
    progress = os.path.join(staging, anki_miner.PROGRESS)
    out = os.path.join(staging, f"pages-{os.getpid()}-{time.time_ns()}.json")

    def cancel():
        open(os.path.join(staging, "cancel"), "a").close()

    def poll():
        anki_miner.touch_heartbeat()
        try:
            with open(progress, "rb") as f:
                said = json.loads(f.read().decode("utf-8"))
            pct = int(100 * said["done"] / said["total"]) \
                if said["item"] in ("ocr", "video_ocr") and 0 <= said["done"] < said["total"] else None
        except (OSError, ValueError, TypeError, KeyError):
            return
        on_progress(pct)
    try:
        os.makedirs(staging, exist_ok=True)
        profile = _install_on(language, *miner[1:])
        if profile == OWN_PROFILE:
            profile = _own_profile(miner[0], language, miner[2], staging)
        if profile == BY_HAND:
            return IN_ITS_WINDOW
        args = ["setup", "--language", language, "--progress", progress, "--ocr"] + \
            (["--profile", profile] if profile else [])
        for name in ("cancel", anki_miner.PROGRESS):
            _gone(os.path.join(staging, name))
        verdict = _run(miner[0], args, out, stop, cancel, poll, SETUP_TIMEOUT, bind=False)
    except anki_miner.AnkiMinerError as e:
        return STOPPED if stop() else _plain(e.message)
    except Exception as e:                                  # (Anki Miner is ended by now: `_run`)
        log.warning("Anki Miner's page reader couldn't be installed", exc_info=True)
        return _plain(e)
    finally:
        _gone(out)
        _gone(os.path.join(staging, "cancel"))
    item = (verdict.get("result") or {}).get("ocr") or {}
    if item.get("status") in ("installed", "already_installed"):
        return None
    if stop():
        return STOPPED
    return _plain(item.get("message") or verdict.get("message"), "its page reader didn't install")


def _gone(path):
    try:
        os.remove(path)
    except OSError:
        pass


def read(language, volume, settings, stop=None, on_progress=None, path=None, yes=None, on_install=None,
         on_copy=None):
    """(A worker; the learner's press.) One volume read by Anki Miner -> {"done": True, "pages", "pages_failed"};
    {"stopped": True}; {"failed": the plain line why}; {"has_text": True} (a `.mokuro` is there, or came meanwhile: the
    next look takes it); and nothing read: {"busy": True} (one is read now), {"gone": True}, {"no_miner": NO_MINER /
    OLD_MINER}, {"no_reader": True} / {"no_models": True} (a download no one said yes to), {"not_installed": why}.
    `yes`: what the learner said yes to downloading, `pressed`'s NO_READER (its page reader installed first,
    `on_install(percent or None)`, and then its models) or NO_MODELS. `on_copy(percent)`: its pages copied first, slowly."""
    key = _key(volume)
    if not _read_lock.acquire(blocking=False) and (_reading or not _read_lock.acquire(timeout=CLEAR_S)):
        return {"busy": True}
    _reading.add(key)
    try:
        return _read(language, os.path.abspath(volume), settings, stop or (lambda: False),
                     on_progress or (lambda _pct: None), path, yes, on_install or (lambda _pct: None),
                     on_copy or (lambda _pct: None))
    finally:
        _reading.discard(key)
        _read_lock.release()


def _nothing_to_read(volume):
    return {"gone": True} if not os.path.exists(volume) else {"has_text": True} if os.path.exists(output(volume)) else None


def _read(language, volume, settings, stop, on_progress, path, yes, on_install, on_copy):
    from app.connect import anki_miner
    miner, said = _miner(settings, path)
    if miner is None:
        return {"no_miner": said}
    nothing = _nothing_to_read(volume)
    if nothing is None and yes == NO_READER:
        on_install(None)
        why = install(language, settings, stop, on_install, path)
        if why is not None:
            return {"stopped": True} if why == STOPPED else {"not_installed": why}
        nothing = _nothing_to_read(volume)                  # (gigabytes later)
    if nothing is not None:
        return nothing
    if yes is None and not models_here(language):
        return {"no_models": True} if ready(language, settings, path) else {"no_reader": True}
    run_dir = _run_dir(language)
    run_id = "volume"
    job = {"schema": 1, "run_dir": run_dir, "language": language, "episodes": []}
    if miner[1]:
        job["profile"] = miner[1]
    job_path = os.path.join(run_dir, "ocr.json")
    came = []                                               # the learner's own `.mokuro`, come while it was read

    def over():
        if not came and os.path.exists(output(volume)):
            came.append(True)
        return bool(came) or stop()

    def poll():
        progress = anki_miner.read_progress(run_dir, run_id)
        if progress and progress["total"]:
            on_progress(min(99, int(100 * progress["done"] / progress["total"])))

    def failed(words):
        line = _plain(words)
        log.warning("Anki Miner couldn't read a manga volume (%s): %s", volume, words)
        _write(language, volume, status=FAILED, why=line, path=volume)
        return {"failed": line}
    try:
        _clear()                                            # (an earlier run's `cancel` and `progress.json` too)
        os.makedirs(os.path.join(run_dir, run_id), exist_ok=True)
        for name in ("cancel", anki_miner.PROGRESS):
            _gone(os.path.join(run_dir, run_id, name))
        _write(language, volume, status=RUNNING, path=volume)
        if not _takes_a_file(language, volume):
            return failed(CLOSED_FOLDER)
        slow = []

        def copied(pct):
            slow.append(pct)
            on_copy(pct)
        copy = _stage(language, volume, over, copied)
        if copy is None:
            return _has_text(language, volume) if came else _stopped(language, volume)
        if slow:
            on_progress(None)
        card = _card_reads(miner[2])
        job["episodes"].append({"run_id": run_id, "volume": copy})
        with open(job_path, "w", encoding="utf-8") as f:
            json.dump(job, f, ensure_ascii=False)

        def ask(idle=0):
            had = _held(copy)
            said = _run(miner[0], ["ocr", job_path], os.path.join(run_dir, "verdict.json"), over,
                        lambda: anki_miner.cancel(run_dir, run_id), poll, READ_TIMEOUT, bind=True,
                        env=None if card else NO_CARD)
            run = next((r for r in said.get("runs") or () if isinstance(r, dict) and r.get("run_id") == run_id), None)
            if _crashed((run or said).get("message")) and not over():       # again while each start reads some, else once
                idle = idle + 1 if _held(copy) == had else 0
                log.warning("mokuro crashed at %s, %s pages read", volume, _held(copy))
                if idle < 2:
                    return ask(idle)
            return said, run
        held = _held(copy)
        verdict, run = ask()
        pages, lost = _counts(run_dir, run_id, run)
        if card and lost and not over():                    # the pages it failed, once more: those read are kept
            card = False
            log.warning("Anki Miner read %s pages of %s, %s not: again without the graphics card", pages, volume, lost)
            if _held(copy) == held:
                _card_failed(miner[2])                      # its PyTorch has nothing for this card: every page failed
            _gone(output(copy))
            verdict, run = ask()
            pages, lost = _counts(run_dir, run_id, run)
            if lost and _held(copy) == held:
                _card_failed(None)                          # (no fault of the card's)
        if pages == 0:
            return failed(NO_PAGE)
        code = (run or verdict).get("error")
        if run is not None and run.get("ok"):
            try:
                return _done(language, volume, copy, run_dir, run_id, run) or \
                    failed("Anki Miner's answer couldn't be read")
            except OSError as e:                            # its folder went, or filled up, while it was read
                log.warning("The text of a manga volume couldn't be put beside it: %r", e)
                return failed(CLOSED_FOLDER)
        if came:
            return _has_text(language, volume)
        if code == "CANCELLED" or stop():
            return _stopped(language, volume)
        if code == "SETUP_ERROR":
            _write(language, volume, status=FAILED, why="Anki Miner's page reader isn't installed")
            return {"no_reader": True}
        return failed((run or verdict).get("message"))
    except anki_miner.AnkiMinerError as e:
        return _has_text(language, volume) if came else _stopped(language, volume) if stop() else failed(e.message)
    except Exception as e:                                  # (Anki Miner is ended by now: `_run`)
        return failed(getattr(e, "strerror", None) or str(e))
    finally:
        _clear()


def _driver():
    """When the NVIDIA driver here was put in (a new card brings its own), or None."""
    try:
        return os.stat(os.path.join(os.environ.get("SystemRoot") or r"C:\Windows", "System32", "nvcuda.dll")).st_mtime_ns
    except OSError:
        return None


def _card_reads(version):
    """Are pages tried on the graphics card? Not with no NVIDIA driver here; not once it read none in this process; nor
    once it read none at CARD_FAILS starts (one alone can be a game holding its memory) with this Anki Miner and this
    driver, the last less than CARD_AGAIN_S ago."""
    here, said = _driver(), _load(CARD).get("failed") or {}
    known = said.get("with") == [version, here] and said.get("times", 0) >= CARD_FAILS and \
        0 <= time.time() - said.get("at", 0) < CARD_AGAIN_S
    return _card[0] and here is not None and not known


def _card_failed(version):
    """The card read no page with Anki Miner `version`, kept for the starts to come; None: it wasn't the card's fault."""
    with _state_lock:
        data = _load(CARD)
        _card[0], held, now = version is None, data.pop("failed", None) or {}, [version, _driver()]
        if version is not None:
            data["failed"] = {"with": now, "at": time.time(),
                              "times": 1 + (held.get("times", 0) if held.get("with") == now else 0)}
        _save(CARD, data)


def _held(copy):
    """How many pages mokuro's cache beside the `copy` holds: read, this time or an earlier one."""
    return sum(len(files) for _here, _folders, files in os.walk(os.path.join(os.path.dirname(copy), "_ocr")))


def _counts(run_dir, run_id, run):
    """(the pages read, the pages not) of a run Anki Miner calls done, those its cache held among the read; (None, 0) of
    another. With no page read it writes a `.mokuro` with nothing in it, and still says done: (0, 1 or more)."""
    if run is None or not run.get("ok"):
        return None, 0
    try:
        with open(os.path.join(run_dir, run_id, os.path.basename(str(run.get("file") or ""))), encoding="utf-8") as f:
            data = json.load(f)
        pages, lost = int(data["pages"]), int(data["pages_failed"])
        return pages, lost if pages else max(1, lost)
    except (OSError, ValueError, KeyError, TypeError):
        return None, 0


def _run_dir(language):
    return os.path.join(os.path.dirname(state_path(language)), f"manga-pages-run-{language}")


def _stages(language):
    return os.path.join(os.path.dirname(state_path(language)), f"manga-pages-read-{language}")


def _stage(language, volume, over, on_copy=lambda _pct: None):
    """The pages of `volume` copied under a plain name into a folder of its own, beside mokuro's page cache of an earlier
    read of the same pages (names, sizes and times: any other goes, since it holds a page's text by its name) -> the copy's path, or None once `over()`. `on_copy(percent)` while it takes
    long. Raises OSError (NO_ROOM: said before anything is copied) and what `zipfile` does."""
    import zipfile
    archive = None if os.path.isdir(volume) else zipfile.ZipFile(volume)
    try:
        pages = _pages_in(volume, over) if archive is None else \
            [(i, i.file_size, i.CRC) for i in archive.infolist() if _is_page(i.filename.rsplit("/", 1)[-1])]
        if pages is None:
            return None
        if not pages:
            raise OSError(NO_PAGES)
        total, top = sum(size for _p, size, _m in pages), _stages(language)
        same = hashlib.sha1(repr((_key(volume), sorted((getattr(p, "filename", p), size, m) for p, size, m in pages)))
                            .encode("utf-8", "surrogatepass"))
        folder = os.path.join(top, same.hexdigest()[:16])
        for name in os.listdir(top) if os.path.isdir(top) else ():
            if name != os.path.basename(folder):
                shutil.rmtree(os.path.join(top, name), ignore_errors=True)
        os.makedirs(folder, exist_ok=True)
        free, need = shutil.disk_usage(folder).free, total + ROOM
        if free < need:
            raise OSError(NO_ROOM.format(drive=os.path.splitdrive(folder)[0].rstrip(":") or folder,
                                         need=math.ceil(need * 10 / 2 ** 30) / 10, free=int(free * 10 / 2 ** 30) / 10))
        copy, began, done, said = os.path.join(folder, "volume"), time.monotonic(), 0, None
        into = copy if archive is None else os.path.join(folder, "pages")
        os.makedirs(into, exist_ok=True)
        for page, size, _m in pages:
            if archive is not None:
                archive.extract(page, into)
                pieces = (size,)
            else:
                pieces = _copied(os.path.join(volume, page), os.path.join(copy, page))
            for piece in pieces:
                done += piece
                pct = min(99, 100 * done // max(1, total))
                if pct != said and time.monotonic() - began > COPY_SAID_S:
                    said = pct
                    on_copy(pct)
                if over():
                    return None
        if archive is not None:
            # (mokuro's own rule: a lone folder named as the archive is no part of its pages' names)
            stem = os.path.splitext(os.path.basename(volume))[0]
            alone = {n.split("/")[0] for n in archive.namelist()} == {stem} and os.path.isdir(os.path.join(into, stem))
            os.rename(os.path.join(into, stem) if alone else into, copy)
        return copy
    finally:
        if archive is not None:
            archive.close()


def _is_page(name):
    from app import sources
    return name.lower().endswith(sources.PAGE_IMAGES) and not name.startswith(".")          # (`._1.jpg`: a Mac's own)


def _pages_in(volume, over):
    """[(a page image's path in the folder `volume`, its size, its time)], or None once `over()`. Raises OSError for a
    folder that can't be listed: never a volume with pages missing."""
    def lost(e):
        raise e
    pages = []
    for here, _folders, files in os.walk(volume, onerror=lost):
        if over():
            return None
        for path in (os.path.join(here, name) for name in files if _is_page(name)):
            st = os.stat(path)
            pages.append((os.path.relpath(path, volume), st.st_size, st.st_mtime_ns))
    return pages


def _copied(path, to):
    """The file `path` copied to `to`, piece by piece -> each piece's size, as it is written."""
    os.makedirs(os.path.dirname(to), exist_ok=True)
    with open(path, "rb") as f, open(to, "wb") as g:
        while piece := f.read(PIECE):
            g.write(piece)
            yield len(piece)


def _clear():
    """(Under `_read_lock`: nothing is read now.) What a read left behind, this one or one cut off before: the copies, the
    run's folder, the half-written file beside a volume. Never raises."""
    for language in LANGUAGES:
        _no_copies(language)
        shutil.rmtree(_run_dir(language), ignore_errors=True)
        parts = _load(language).get("parts")
        if parts:
            left = [p for p in parts if not _went(p)]
            with _state_lock:
                data = _load(language)
                data["parts"] = left
                _save(language, data)


def _went(path):
    try:
        os.remove(path)
        return True
    except FileNotFoundError:
        return os.path.isdir(os.path.dirname(path))         # (its share away: asked again)
    except OSError:
        return False


def _no_copies(language):
    """The copies `_stage` made gone; mokuro's page caches stay. Never raises."""
    top = _stages(language)
    try:
        for folder in os.listdir(top):
            for name in os.listdir(os.path.join(top, folder)):
                path = os.path.join(top, folder, name)
                if name != "_ocr":
                    shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else _gone(path)
    except OSError:
        pass


def _part(language, volume):
    """The path of a file of ours beside `volume`, for a moment: a name nothing else has, remembered before it is made
    (`_clear`)."""
    part = f"{output(volume)}.{uuid.uuid4().hex[:12]}.part"
    with _state_lock:
        data = _load(language)
        data["parts"] = [*(data.get("parts") or ()), part]
        _save(language, data)
    return part


def _takes_a_file(language, volume):
    part = _part(language, volume)
    try:
        open(part, "x").close()
        os.remove(part)
        return True
    except OSError:
        return False


def _bring(language, text, volume):
    """The finished `.mokuro` of the copy, `text`, put beside `volume` under its own names (and the title id of one of
    the same title there, as mokuro shares it) -> False when one is there: never replaced. Raises OSError, ValueError."""
    out = output(volume)
    with open(text, encoding="utf-8") as f:
        data = json.load(f)
    title = os.path.basename(os.path.dirname(volume))
    data.update(title=title, volume=os.path.splitext(os.path.basename(out))[0])
    for name in sorted(os.listdir(os.path.dirname(volume))):
        if name.lower().endswith(".mokuro"):
            try:
                with open(os.path.join(os.path.dirname(volume), name), encoding="utf-8-sig") as f:
                    beside = json.load(f)
                if beside.get("title") == title and beside.get("title_uuid"):
                    data["title_uuid"] = beside["title_uuid"]
                    break
            except (OSError, ValueError, AttributeError):
                continue
    part = _part(language, volume)
    try:
        with open(part, "x", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        if os.path.exists(out):
            return False
        os.rename(part, out)                                # (Windows: never over one come this moment)
        return True
    except FileExistsError:
        return False
    finally:
        _gone(part)


def _stopped(language, volume):
    _write(language, volume, status=STOPPED, why=STOPPED_WHY, path=volume)
    return {"stopped": True}


def _has_text(language, volume):
    _write(language, volume, status=HAS_TEXT)
    return {"has_text": True}


def _done(language, volume, copy, run_dir, run_id, run):
    """The run's `ocr-<n>.json`, kept in the record, and its text beside the volume (`_bring`) -> `read`'s answer, or
    None (that file, or the copy's `.mokuro`, isn't there). Raises OSError when the text can't be put there."""
    try:
        with open(os.path.join(run_dir, run_id, os.path.basename(str(run.get("file") or ""))), encoding="utf-8") as f:
            data = json.load(f)
        made, pages, lost = output(copy), int(data["pages"]), int(data["pages_failed"])
        os.stat(made)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    if not _bring(language, made, volume):
        return _has_text(language, volume)
    text = output(volume)
    st = os.stat(text)
    shutil.rmtree(os.path.dirname(made), ignore_errors=True)
    _write(language, volume, status=DONE, pages=pages, pages_failed=lost, mokuro=text, stamp=[st.st_size, st.st_mtime_ns])
    return {"done": True, "pages": pages, "pages_failed": lost}
