"""The start gate's decisions (W3.5 part 3; S3.1 D3, D11, D12; Minato's IK-4 / IK-1 Inbox lines). Qt-free: the
window's `app/qt/start_gate.py` asks `state()` before the window's services open the library, and runs `run()` on a
worker.

`state()` -> a dict whose `state` is, checked in this order:
  * `profile-move` — this install's journal (`profile_reset.pending()`, Fresh library 3.0.1): a *Start over completely*
    or *Put back* asked for (`asked`, `journal`: its action and backup), or one a kill left part way. Comes first: the
    move runs before anything opens a place it moves. An `asked` one waits behind `library-missing` (the library folder
    offline: it moves a part of it); one left part way never does (rolled back first, so the window never opens on a
    half-moved profile). `run(..., move=True)` runs an asked one — only on the restart's own start (the shell's
    `restart_mark`) or the learner's yes; otherwise `run` answers `asked` and the gate asks (P16).
  * `library-missing` — an installed program whose library folder isn't there, though it was there before (this note
    names it, or the import's note brought a library into it): a NAS or OneDrive folder offline, a drive unplugged.
    Refused, never made again by itself (D3); *Try again* looks again; only the user's own *Start with a new, empty
    library here* makes it (`run(..., fresh=True)`).
  * `library-holds-program` — the installed library folder holds a Surasura program (`path_utils.holds_program`):
    refused, never worked in (IK-1: an update or an uninstall replaces a program's folder). Moving the program out,
    then *Try again*.
  * `library-new` — an installed program whose library folder isn't there and was never seen here. Nothing on this PC tells a new install's first start from a library offline that this PC never saw:
    the installer writes only library.json, with no stamp, and never makes the folder (D2), and a new PC's OneDrive
    Documents not synced yet looks the same. So it is never made by itself: the user's *Start with a new, empty
    library here* makes it (`run(..., fresh=True)`, through the write check `probe_library`, D12: access denied names
    Controlled Folder Access, `CFA_MESSAGE`), or *Try again* once the drive is back. (Lean: 2.x's import is gone,
    Sonic 2026-12-11 — a first start always starts fresh.)
  * Windows' Controlled folder access (3.0.1, `app/cfa.py`) — not a state of its own: an installed library inside a
    folder Windows protects while CFA is on is marked `cfa` (registry reads only, never a write here); `run` then makes
    one write check (`cfa.probe`) and answers `blocked` with reason `cfa` when Windows refused it — the gate's *Move my
    library to C:\\Users\\<you>\\Surasura* (`app/library_move.py`) and *Allow Surasura in Windows Security*. A new or
    missing library's own write check refused there answers the same.
  * `ready` — anything else (a source run, a portable program, a test root).

`run(state, cancel)` runs `word_lists.merge_blacklists()` (Kotoba-WS2: the Blacklist into the Ignore list) at every
start that runs it: idempotent (no list, nothing done). `needs_run(state)` is False for an everyday start, so the gate
opens no window and runs nothing: the library there and recorded, no Blacklist waiting.

`first_run.json` in the Houseki local root records each installed library this gate saw there (and whether its user
chose to start fresh): what tells a library offline from one never made.
"""
import errno
import json
import os
import sys
import time

from app import cfa, path_utils
from app.services import word_lists

NOTE = "first_run.json"
NOTE_VERSION = 1

PROFILE_MOVE = "profile-move"
LIBRARY_MISSING = "library-missing"
HOLDS_PROGRAM = "library-holds-program"
LIBRARY_NEW = "library-new"
READY = "ready"
STATES = (PROFILE_MOVE, LIBRARY_MISSING, HOLDS_PROGRAM, LIBRARY_NEW, READY)

LANGUAGES = ("ja", "zh")
PROBE_NAME = cfa.PROBE_NAME

CFA_MESSAGE = (
    "Surasura could not write to {folder}. Windows may be protecting this folder (Controlled folder access). "
    "To allow Surasura: open Windows Security → Virus & threat protection → Ransomware protection → "
    "Allow an app through Controlled folder access → Add an allowed app → choose Surasura.exe "
    "({exe}). Then restart Surasura. Or choose another folder for your library.")


# --- The note: which libraries this gate has seen ---------------------------------------------------------------- #

def note_path():
    return os.path.join(path_utils.local_data_root(), NOTE)


def _key(path):
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _load():
    """first_run.json -> the note; None when there is none; False when a file is there that can't be read as one."""
    try:
        with open(note_path(), "r", encoding="utf-8") as f:
            note = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        return False
    return note if isinstance(note, dict) and isinstance(note.get("libraries"), dict) else False


def read_note():
    """first_run.json as written -> {"version", "libraries": {key: {"library", "seen", "fresh"}}}; an empty one when
    there is none or it can't be read."""
    return _load() or {"version": NOTE_VERSION, "libraries": {}}


def _seen(library):
    """This note's record of `library`, or None."""
    entry = read_note()["libraries"].get(_key(library))
    return entry if isinstance(entry, dict) else None


def record(library, fresh=False):
    """`library` seen there (and, with `fresh`, its user chose to start fresh) -> True when written. Never raises: a
    note that can't be written only means the next start looks again. A note there that can't be read is kept beside
    it as it was (`first_run.json.unreadable-<when>`), never written over: its other libraries' records stay."""
    loaded = _load()
    if loaded is False:
        try:
            os.replace(note_path(), f"{note_path()}.unreadable-{time.strftime('%Y%m%d-%H%M%S')}")
        except OSError as e:
            print(f"Start: the first-run note can't be read and could not be set aside ({e}).")
            return False
    note = loaded or {"version": NOTE_VERSION, "libraries": {}}
    key = _key(library)
    entry = note["libraries"].get(key) if isinstance(note["libraries"].get(key), dict) else {}
    entry = dict(entry, library=os.path.abspath(library), seen=entry.get("seen") or time.strftime("%Y-%m-%dT%H:%M:%S"),
                 fresh=bool(fresh or entry.get("fresh")))
    note["libraries"][key] = entry
    note["version"] = NOTE_VERSION
    try:
        _write_json(note_path(), note)
        return True
    except OSError as e:
        print(f"Start: the first-run note could not be written ({e}).")
        return False


# --- What this start must do ------------------------------------------------------------------------------------- #

def _write_json(path, data):
    """Temp file + fsync + `os.replace`: old or new, never half."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _write_probe(path):
    with open(path, "wb") as f:
        f.write(b"surasura")
    os.remove(path)


def probe_library(folder):
    """D12: make `folder` if it is missing, then write and delete a test file there -> {ok, reason, message,
    created}. `reason` is `access_denied` (the message names Controlled Folder Access and how to allow Surasura.exe)
    or `error`. A folder this probe made is removed again when the write fails, so an unusable library is never
    taken for one that is there."""
    folder = os.path.abspath(folder)
    made, p = [], folder
    while not os.path.isdir(p):
        made.append(p)
        parent = os.path.dirname(p)
        if parent == p:
            break
        p = parent
    result = {"ok": True, "reason": None, "message": None, "created": bool(made), "folder": folder}
    try:
        os.makedirs(folder, exist_ok=True)
        _write_probe(os.path.join(folder, f"{PROBE_NAME}-{os.getpid()}.tmp"))
        return result
    except OSError as e:
        exe = sys.executable if path_utils.is_frozen() else "Surasura.exe"
        if isinstance(e, PermissionError) or getattr(e, "winerror", None) == 5 or \
                getattr(e, "errno", None) in (errno.EACCES, errno.EPERM):
            result.update(ok=False, reason="access_denied", message=CFA_MESSAGE.format(folder=folder, exe=exe))
        else:
            result.update(ok=False, reason="error", message=f"Surasura could not write to {folder} ({e}).")
    for d in made:                                  # innermost first; only empty folders this probe made
        try:
            os.rmdir(d)
        except OSError:
            break
    return result


def lists_waiting(library):
    """The languages whose Blacklist.txt waits in `library` (`word_lists.merge_blacklists`' work, Kotoba-WS2): two
    file checks."""
    return [lang for lang in LANGUAGES
            if os.path.isfile(os.path.join(library, "User Files", lang, word_lists.BLACKLIST))]


def state():
    """What this start must do before the window opens the library (see the module docstring) -> {state, library,
    installed, create, recorded, lists, journal, cfa}. File checks only: never writes, never raises for a missing or
    unreadable file."""
    installed = path_utils.installed_library()
    library = installed or path_utils.get_user_data_path()
    out = {"state": READY, "library": library, "installed": bool(installed), "create": False, "recorded": True,
           "lists": [], "journal": None, "cfa": bool(installed) and cfa.at_risk(library)}
    from app import profile_reset
    journal = profile_reset.pending()
    if journal is not None and (journal.get("status") != profile_reset.ASKED or not installed
                                or os.path.isdir(library)):
        out.update(state=PROFILE_MOVE, journal=journal)
        return out
    if installed:
        out["recorded"] = _seen(library) is not None
        if not os.path.isdir(library):
            if out["recorded"]:
                out["state"] = LIBRARY_MISSING
                return out
            out["create"] = True                  # never seen here: new, or offline and never seen (the docstring)
            out["state"] = LIBRARY_NEW            # never made by itself (D3)
            return out
        if path_utils.holds_program(library):
            out["state"] = HOLDS_PROGRAM          # a program's folder is never a library (IK-1)
            return out
    out["lists"] = lists_waiting(library)
    return out


def needs_run(st):
    """Does this start need `run` (the gate's worker)? False for an everyday start: ready, the library there and
    recorded, no Blacklist waiting."""
    return st["state"] != READY or st["create"] or not st["recorded"] or bool(st["lists"]) or bool(st.get("cfa"))


def _result(status="done", reason=None, message=None):
    return {"status": status, "reason": reason, "message": message, "blacklist": None}


def blocked(library):
    """`run`'s answer for a library Windows' Controlled folder access refused: the gate's two ways out."""
    out = _result("blocked", "cfa", cfa.words(library))
    out["cfa"] = {"library": library, "target": cfa.move_target(), "programs": cfa.programs()}
    return out


def run(st, cancel=None, fresh=False, move=False, on_wait=None):
    """Do what `state()` said, on a worker -> {status, reason, message, blacklist}. `status`: done; refused (`reason`
    library_missing or library_new — never made without the user's `fresh` — or holds_program); blocked (the write
    check: `message` is CFA_MESSAGE when Windows' folder access denied it). `fresh`: the user's *Start with a new, empty
    library here* (a missing or new library made, empty). The merge runs only once the library is safe.
    `profile-move`: a move left part way (or done, or undone) settled (`profile_reset.recover`); an asked one run only
    with `move` (the restart's own start, or the learner's yes; `on_wait(holders)` while another Surasura program is
    waited for, `cancel` ends that wait), else {"status": "asked"} — the result's `move` holds `profile_reset.run`'s
    answer (`status`: done, refused, undone, stuck, rolled-back). After any of them the gate asks `state()` again."""
    library = st["library"]
    kind = st["state"]
    if kind == PROFILE_MOVE:
        from app import profile_reset
        journal = st.get("journal") or {}
        if journal.get("status") == profile_reset.ASKED and not move:
            return _result("asked", "profile_move", None)
        answer = profile_reset.run(on_wait=on_wait, cancel=cancel)
        out = _result("done" if answer["status"] in ("done", "rolled-back", "undone", "none") else answer["status"],
                      answer["reason"], answer["words"])
        out["move"] = answer
        return out
    if kind == HOLDS_PROGRAM:
        return _result("refused", "holds_program", None)
    if kind == LIBRARY_MISSING and not fresh:
        return _result("refused", "library_missing", None)
    if st["create"] and not fresh:
        return _result("refused", "library_new", None)     # a folder never seen here: made only by the user's answer
    if st["installed"] and (st["create"] or kind == LIBRARY_MISSING):
        probe = probe_library(library)
        if not probe["ok"]:
            if probe["reason"] == "access_denied" and cfa.at_risk(library):
                return blocked(library)
            return _result("blocked", probe["reason"], probe["message"])
    elif st.get("cfa") and os.path.isdir(library) and cfa.probe(library):
        return blocked(library)                           # 3.0.1: a library Windows won't let Surasura write
    out = _result()
    if st["installed"]:
        record(library, fresh=fresh)
    out["blacklist"] = word_lists.merge_blacklists()       # Kotoba-WS2: one Ignore list
    for lang, counts in out["blacklist"].items():
        if counts.get("error"):
            print(f"Start: {lang} Blacklist: {counts['error']}")
    return out
