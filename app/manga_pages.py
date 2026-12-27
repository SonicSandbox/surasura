"""A manga volume that is only its page images, read by Anki Miner (06-manga-read-the-pages.md, 2026-12-22; PROVISIONAL
words). The looks name it (`sources._raw_volumes`: a `.cbz` / `.zip` or a folder of page images, no `.mokuro` beside
it), *Needs you* lists it with *No text yet* and **Read its pages**, and that press — never anything by itself — has
Anki Miner 3.13's `ocr` (Z-15, its `features` name it) write `<volume>.mokuro` beside it, which the next look takes in
as a book (M1).

- **One volume at a time** (`read`, the page reader's install before it included): a second press meanwhile asks and
  starts nothing and says so (`pressed`: BUSY). A `.mokuro` of the learner's own is never replaced (`ocr` would write
  over it): looked for before the start and all the while Anki Miner reads (`_theirs`), which one come ends.
- **The job** is Anki Miner's: `{schema, run_dir, profile, language, episodes: [{run_id, volume}]}`, the library's own
  language in it; its run folder is new for each run (an earlier stop's `cancel` is never this one's) and goes after.
  Anki Miner writes the `.mokuro` and its page cache `_ocr/` beside the volume; no page is changed. Never Anki.
- **The volumes beside it** (MANGA-TRY): mokuro first gives every `.mokuro` in that folder one title id, written into
  each that has another or none, so the learner's own are kept before the start and put back after (`_beside`,
  `_put_back`); one it can't read stops it for the whole folder, so the read says which one instead of starting. A
  `.mokuro` it was writing as it was ended is half a file, which would hide the volume for good: it goes, when the read
  ends or at the next look after a crash (`_half_gone`).
- **Its page reader** (`ready`, `install`): Anki Miner's own `setup --ocr` (Z-22), only after the learner's yes in the
  window. Surasura downloads nothing. Judged by its `ocr` item alone: `--ocr` installs the video reader too, whose
  failure is no matter here. The models it reads with (about 1 GB) come with its first read, so that one needs a yes
  too (`models_here`).
- **The record** (`state_path`, local data beside Connect's ledger): each volume's last run — RUNNING, DONE with
  `pages_failed`, FAILED or STOPPED with one plain line why. A RUNNING one this process isn't running was interrupted.
  `tidy` (the looks' worker) names the library part a read volume's unread pages are said on (`note`): its first part's
  alone, so a title's row counts them once.

Standard library only; no Qt, no Tk. `pressed`, `read`, `install`, `ready` and `offer` block: run them on a worker."""
import json
import logging
import os
import re
import shutil
import threading
import time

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
UNREADABLE = "{name} beside it can't be read: Anki Miner stops at it. Mend it or move it to another folder"  # PROVISIONAL
KEPT = "kept.json"                  # in `_kept_dir`: the `.mokuro` beside a volume, as they were before its read
LONG = 160                          # characters of Anki Miner's own words said at most

_read_lock = threading.Lock()       # one volume at a time in a process, its install included
_state_lock = threading.Lock()
_reading = set()                    # the keys being read by this process
_MINERS = {}                        # Anki Miner's program -> {"stamp", "miner": (path, profile, its version) or None}
_NOTES = {}                         # the state file as last read: {its path: {"stamp", "data", "at"}}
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
                _put_back(_kept_dir(language))                    # what a read cut off (a crash, the power) left
                for said in _load(language)["volumes"].values():
                    if said.get("status") == RUNNING and said.get("path"):
                        _half_gone(said["path"], said.get("at"), settled=True)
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
    if _read_lock.locked():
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
    if own_dicts.rebuild_keeps(language, profile) and \
            own_dicts.CATALOGUE[language] & set(own_dicts.enabled(language, profile)):      # (first but off: put on)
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


def _run(exe, args, out, stop, cancel, poll, timeout, bind):
    """One of Anki Miner's long calls, started (`anki_miner.start`, below the window's priority: behind the scenes, tier
    T2 as its job, `jobs.TIERS`) and waited for -> its verdict. `stop()`: `cancel()`
    asks it to end; not ended STOP_S later, it is ended — as it is, before this raises, when the waiting itself fails.
    Raises AnkiMinerError."""
    from app.connect import anki_miner
    proc = anki_miner.start(exe, args, out, bind=bind, below=True)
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


def read(language, volume, settings, stop=None, on_progress=None, path=None, yes=None, on_install=None):
    """(A worker; the learner's press.) One volume read by Anki Miner -> {"done": True, "pages", "pages_failed"};
    {"stopped": True}; {"failed": the plain line why}; {"has_text": True} (a `.mokuro` is there, or came meanwhile: the
    next look takes it); and nothing read: {"busy": True} (one is read now), {"gone": True}, {"no_miner": NO_MINER /
    OLD_MINER}, {"no_reader": True} / {"no_models": True} (a download no one said yes to), {"not_installed": why}.
    `yes`: what the learner said yes to downloading, `pressed`'s NO_READER (its page reader installed first,
    `on_install(percent or None)`, and then its models) or NO_MODELS."""
    if not _read_lock.acquire(blocking=False):
        return {"busy": True}
    key = _key(volume)
    _reading.add(key)
    try:
        return _read(language, os.path.abspath(volume), settings, stop or (lambda: False),
                     on_progress or (lambda _pct: None), path, yes, on_install or (lambda _pct: None))
    finally:
        _reading.discard(key)
        _read_lock.release()


def _nothing_to_read(volume):
    return {"gone": True} if not os.path.exists(volume) else {"has_text": True} if os.path.exists(output(volume)) else None


def _theirs(volume, run_dir, run_id):
    """Is a `.mokuro` there that Anki Miner didn't write? It writes its own once every page is read, just after its
    progress says 100 %: one there earlier is the learner's (asked twice: that progress can come a moment late)."""
    from app.connect import anki_miner

    def early():
        said = anki_miner.read_progress(run_dir, run_id)
        return os.path.exists(output(volume)) and not (said and 0 < said["total"] <= said["done"])
    if not early():
        return False
    time.sleep(0.3)
    return early()


def _read(language, volume, settings, stop, on_progress, path, yes, on_install):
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
    _put_back(_kept_dir(language))
    shutil.rmtree(run_dir, ignore_errors=True)              # an earlier run's `cancel` and `progress.json`
    os.makedirs(os.path.join(run_dir, run_id), exist_ok=True)
    for name in ("cancel", anki_miner.PROGRESS):
        _gone(os.path.join(run_dir, run_id, name))
    job = {"schema": 1, "run_dir": run_dir, "language": language, "episodes": [{"run_id": run_id, "volume": volume}]}
    if miner[1]:
        job["profile"] = miner[1]
    job_path = os.path.join(run_dir, "ocr.json")
    came = []                                               # the learner's own `.mokuro`, come while it was read

    def over():
        if not came and _theirs(volume, run_dir, run_id):
            came.append(True)
        return bool(came) or stop()

    def poll():
        progress = anki_miner.read_progress(run_dir, run_id)
        if progress and progress["total"]:
            on_progress(min(99, int(100 * progress["done"] / progress["total"])))

    def failed(words):
        line = _plain(words)
        log.warning("Anki Miner couldn't read a manga volume (%s): %s", volume, words)
        _half_gone(volume, record(language, volume).get("at"))
        _write(language, volume, status=FAILED, why=line, path=volume)
        return {"failed": line}
    try:
        with open(job_path, "w", encoding="utf-8") as f:
            json.dump(job, f, ensure_ascii=False)
        bad = _beside(volume, _kept_dir(language))
        if bad:
            why = UNREADABLE.format(name=bad)
            _write(language, volume, status=FAILED, why=why, path=volume)
            return {"failed": why}
        _write(language, volume, status=RUNNING, path=volume)
        verdict = _run(miner[0], ["ocr", job_path], os.path.join(run_dir, "verdict.json"), over,
                       lambda: anki_miner.cancel(run_dir, run_id), poll, READ_TIMEOUT, bind=True)
        run = next((r for r in verdict.get("runs") or () if isinstance(r, dict) and r.get("run_id") == run_id), None)
        code = (run or verdict).get("error")
        if run is not None and run.get("ok"):
            return _done(language, volume, run_dir, run_id, run) or failed("Anki Miner's answer couldn't be read")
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
        return failed(str(e))
    finally:
        _put_back(_kept_dir(language))
        shutil.rmtree(run_dir, ignore_errors=True)


def _run_dir(language):
    return os.path.join(os.path.dirname(state_path(language)), f"manga-pages-run-{language}")


def _kept_dir(language):
    return os.path.join(os.path.dirname(state_path(language)), f"manga-pages-kept-{language}")


def _whole(path, as_="utf-8"):
    """The JSON object in the `.mokuro` at `path`, or None: one mokuro can't read (half a file; a BOM stops it too).
    Raises OSError."""
    with open(path, "rb") as f:
        raw = f.read()
    try:
        data = json.loads(raw.decode(as_))
    except (ValueError, RecursionError):
        return None
    return data if isinstance(data, dict) else None


def _beside(volume, folder):
    """Before Anki Miner starts: the `.mokuro` in `volume`'s folder that mokuro will write over (0.2.5's
    `Title.set_uuid`: one `title_uuid` for them all; none when they share one) kept in `folder`, beside any an earlier
    read's end couldn't put back yet -> None; or the name of one that can't be read, which would end mokuro before its
    first page. Raises OSError."""
    beside, found = os.path.dirname(volume), []
    for name in sorted(os.listdir(beside)):
        path = os.path.join(beside, name)
        if name.lower().endswith(".mokuro") and os.path.isfile(path):
            data = _whole(path)
            if data is None or isinstance(data.get("title_uuid"), (list, dict)):
                return name
            found.append((path, data.get("title_uuid")))
    ids = {i for _p, i in found}
    if len(ids) < 2 and None not in ids:
        return None
    os.makedirs(folder, exist_ok=True)
    kept = _kept(folder)
    waiting = {one["path"] for one in kept}
    for n, (path, _id) in enumerate(found):
        if path not in waiting:
            copy, st = os.path.join(folder, f"{time.time_ns()}-{n}.mokuro"), os.stat(path)
            shutil.copyfile(path, copy)
            kept.append({"path": path, "copy": copy, "stamp": [st.st_size, st.st_mtime_ns]})
    _keep(folder, kept)
    return None


def _kept(folder):
    try:
        with open(os.path.join(folder, KEPT), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def _keep(folder, kept):
    with open(os.path.join(folder, KEPT + ".tmp"), "w", encoding="utf-8") as f:
        json.dump(kept, f, ensure_ascii=False)
    os.replace(os.path.join(folder, KEPT + ".tmp"), os.path.join(folder, KEPT))


def _put_back(folder):
    """The `.mokuro` `_beside` kept, back as they were (their time too) where mokuro wrote into them: the same text under
    another title id, or cut off as it wrote (that one to `.trash` first, once no one writes it). One changed in any other
    way since is the learner's: left. One that can't be put back now stays kept for the next look. Never raises."""
    from app import path_utils, sources
    kept = _kept(folder)
    if not kept:
        return
    left = []
    for one in kept:
        part = one["path"] + ".part"
        try:
            st = os.stat(one["path"])
            if [st.st_size, st.st_mtime_ns] == one["stamp"]:
                continue
            now, was = _whole(one["path"]), _whole(one["copy"])
            if now is not None and dict(now, title_uuid=None) != dict(was, title_uuid=None):
                continue
            if now is None:
                if time.time() - st.st_mtime < sources.SETTLE_S:
                    left.append(one)
                    continue
                path_utils.backup_to_trash(one["path"], into=folder)
            shutil.copyfile(one["copy"], part)
            os.utime(part, ns=(st.st_atime_ns, one["stamp"][1]))
            os.replace(part, one["path"])
        except FileNotFoundError:
            continue                                        # moved or removed since: the learner's doing
        except (OSError, TypeError) as e:
            log.warning("A .mokuro beside a volume waits to be put back as it was (%s): %r", one["path"], e)
            _gone(part)
            left.append(one)
    try:
        _keep(folder, left)
        for one in kept:
            if one not in left:
                _gone(one["copy"])
    except OSError as e:
        log.warning("What waits to be put back couldn't be remembered: %r", e)


def _half_gone(volume, began, settled=False):
    """`volume`'s own `.mokuro`, written since its read `began` (there was none then) and cut off: moved to the
    `.trash` beside the record, so the volume is offered again. `settled`: only one no one writes any more."""
    from app import path_utils, sources
    out = output(volume)
    try:
        at = os.stat(out).st_mtime
        if at < (began or 0) - 2 or settled and time.time() - at < sources.SETTLE_S or \
                _whole(out, "utf-8-sig") is not None:
            return
        path_utils.backup_to_trash(out, move=True, into=os.path.dirname(state_path("ja")))
        log.warning("Half a .mokuro, left as its read was ended, was put away: %s", out)
    except OSError:
        pass


def _stopped(language, volume):
    _half_gone(volume, record(language, volume).get("at"))
    _write(language, volume, status=STOPPED, why=STOPPED_WHY, path=volume)
    return {"stopped": True}


def _has_text(language, volume):
    _write(language, volume, status=HAS_TEXT)
    return {"has_text": True}


def _done(language, volume, run_dir, run_id, run):
    """The run's `ocr-<n>.json`, kept in the record -> `read`'s answer, or None (it, or the `.mokuro` it names, isn't
    there)."""
    try:
        with open(os.path.join(run_dir, run_id, os.path.basename(str(run.get("file") or ""))), encoding="utf-8") as f:
            data = json.load(f)
        text, pages, lost = data["mokuro_file"], int(data["pages"]), int(data["pages_failed"])
        st = os.stat(text)
    except (OSError, ValueError, KeyError, TypeError):
        return None
    _write(language, volume, status=DONE, pages=pages, pages_failed=lost, mokuro=text, stamp=[st.st_size, st.st_mtime_ns])
    return {"done": True, "pages": pages, "pages_failed": lost}
