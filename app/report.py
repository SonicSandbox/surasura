"""Report a problem (alpha 3 on; `tracks/ship/work/report/scope.md`): the tester's saved reports and the one zip that
carries them, with what Sonic needs to see beside them. Qt-free: the window (`app/qt/report.py`) calls it on workers.

**The saved list** lives in the persistent data folder (`path_utils.get_persistent_user_data_path()`/reports — never
User Files, never the library), so it survives a restart, an update and a crash. Each report is one folder,
`<id>/` holding `report.json` (its words, its notes, when, which build) and its pictures (`picture-<n>.png`). A save is
made in `<id>.part/` and renamed into place last, so a crash leaves either the whole report or a `.part` folder the list
never shows (cleared by a zip once it is an hour old: a save under way keeps its own). A note rewrites `report.json`
atomically. *Remove* moves the folder to `removed/` (Undo puts it back). The list empties — the reports in the zip and
the ones removed before it was planned deleted — only after a zip was written whole and read back; a report given a
note while the zip was written stays on the list, and one removed meanwhile keeps its Undo.

**The zip** (`plan` lists every file first, `make_zip` writes it): each saved report's words and pictures; `about.txt`
(version, build, commit, system, the window's scale); the logs of the last 7 days (`status.log_files`, the rule
Connect's *Save logs* uses), Anki Miner's run results among them scrubbed to states and counts; Connect's status
(`scrub`: no title, line or word) and its job ledger as rows of states and counts; the Anki sync's state (its note ids
counted); settings.json with every key, token and password blanked; the library's counts and folder list;
`results` (the last Generate's lists — they quote short lines from the tester's subtitles and books, so the window
lets the tester leave them out). **Never** a subtitle or book file, an Anki card's fields, a key or a token, a link
followed, a cloud placeholder downloaded. The rules are the evidence collector's (`Collect laptop evidence.ps1`:
`SECRET_NAMES`, links, placeholders), kept here once (`why_not`, which both zips ask); the collector stays for when the
app won't open, and a test holds its list to this one.

Nothing here sends anything anywhere: the zip is written to a folder on this PC (Downloads, or one the tester picks)
and the tester sends it, or Send report (`app/send_report.py`) sends the one `make_send_zip` writes.

**The scrub** (Send report, `tracks/ship/work/send-report/SPEC.md` §2): every entry, its name and the zip's list pass
one function as the zip is written (`_entry_bytes`): read as text (`scrub.decode`), each string that names the tester —
their home folder, user and machine names, Anki profiles, install keys, emails — written as a placeholder (`app/scrub.py`).
Deck names, titles, words and subtitle lines stay. Make the zip keeps what the scrub can't see into (the report page,
a picture taken before 3.0, a file that isn't text) and its list marks them *not checked*; the zip Send report sends
leaves them out, each with its reason. Then the guard (`scrub.leaks`) reads the written zip again: a hit stops a zip
that would be sent, and is named in Make the zip's list (never the string: the app log names the file).
"""
import datetime
import fnmatch
import json
import os
import re
import shutil
import sqlite3
import stat
import sys
import tempfile
import threading
import time
import uuid
import zipfile

from app import path_utils
from app import scrub as scrubbing

REPORTS_DIR = "reports"
REMOVED_DIR = "removed"
REPORT_FILE = "report.json"
PART = ".part"
PICTURE = "picture-{n}.png"
FORMAT = 2                      # 2: report.json says "scrubbed": 1 when its pictures were taken in picture mode
RESULTS_CAP = 200 * 1024 * 1024  # results\ larger than this is left out whole, said in the zip's list
ZIP_NAME = "Surasura-problems-{stamp}.zip"
MAX_PICTURES = 6
STALE_PART_S = 3600             # a `.part` folder this old was left by a crash (a save takes well under a second)
_STAMP = "%Y%m%d-%H%M%S-%f"     # an id's time, UTC to the microsecond
_SAVING = threading.Lock()      # saves run on workers: two never pick the same time

# --- the collector's rules (one copy: `Collect laptop evidence.ps1`'s $SecretNames is held to this by a test) ----- #
SECRET_NAMES = (".env", "*.env", "*.key", "*.pem", "*.pfx", "*credential*", "*keystore*", "*secret*", "*api_key*",
                "*apikey*")
_DB_SUFFIX = re.compile(r"-(wal|shm|journal)$", re.IGNORECASE)
# settings.json: a key whose name says it holds a secret has its value blanked, wherever it sits
_SECRET_KEY = re.compile(r"(key|token|secret|password|passwd|credential|cookie|auth)", re.IGNORECASE)
BLANKED = "(left out)"
# Windows' file attributes: a cloud placeholder (OneDrive's recall-on-open / -on-access, offline) is never read
_PLACEHOLDER = 0x400000 | 0x40000 | 0x1000


def is_secret(name):
    """A file or folder name that names a key or a secret (a database's -wal / -shm / -journal as its database)."""
    name = _DB_SUFFIX.sub("", os.path.basename(name)).lower()
    return any(fnmatch.fnmatchcase(name, p.lower()) for p in SECRET_NAMES)


def is_link(path):
    """A symbolic link or a junction (never followed)."""
    try:
        if os.path.islink(path):
            return True
        is_junction = getattr(os.path, "isjunction", None)        # Python 3.12+
        if is_junction is not None and is_junction(path):
            return True
        attrs = getattr(os.lstat(path), "st_file_attributes", 0)
        return bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))
    except OSError:
        return True                                               # gone or odd: left out


def is_placeholder(path):
    try:
        return bool(getattr(os.lstat(path), "st_file_attributes", 0) & _PLACEHOLDER)
    except OSError:
        return False


def why_not(path):
    """Why a zip may not read this file — a link, a key or secret by its name, a cloud placeholder — or None."""
    if is_link(path):
        return "a link (not followed)"
    if is_secret(os.path.basename(path)):
        return "a key or secret by its name (never taken)"
    if is_placeholder(path):
        return "a cloud placeholder (not downloaded)"
    return None


# What a person wrote or watched, in a record that is otherwise states and counts (Connect's status, Anki Miner's run
# results): each such value is replaced by how many there were, so no title, card word or sentence goes in the zip
CONTENT_KEYS = frozenset(("title", "titles", "name", "line", "say", "word", "words", "orth", "reading", "readings",
                          "sentence", "sentences", "sent", "expression", "kept", "deleted", "statuses", "file",
                          "filename", "episode", "definition", "glossary", "meaning", "translation", "hint", "fields"))


# What a person watched or read, inside a free line of text (a log line, an error): a path, a file's name, a quoted name
# and every run of Japanese, Chinese or Korean (and fullwidth letters) taken out — for an answer read by the learner's
# AI (Piyo's diagnose), where a line can't be counted the way CONTENT_KEYS' values are. The zip keeps its logs whole.
# Taking out too much is the safe side: a path runs to the line's end, a `)`, `]`, `"` or `|` (back to its last
# extension when it has one); a file's name with no folder runs back to the first "of", "on", "read", "file", "for" or
# "from" after the line's last `: `, else to that `: `. English words outside a path or quotes stay: a title written so
# in a log line is not seen. (A path may hold the scrub's placeholders, `C:\Users\<you>\…`: the identity is scrubbed
# first, then this.)
_PATH_START = r"(?:[A-Za-z]:[\\/]|\\\\|/[A-Za-z]/)"
_PATH_REST = r"[^\n)\"\]|]*"
_ENDS = r"(?=$|[\s,;:)\]\"'])"
_FILE_PATH = re.compile(_PATH_START + _PATH_REST + r"\.((?i:mokuro)|[A-Za-z0-9]{1,5})" + _ENDS)
_FOLDER_PATH = re.compile(_PATH_START + _PATH_REST)
_MEDIA = "srt|ass|ssa|vtt|sub|mkv|mp4|m4v|webm|avi|mov|ts|m4a|m4b|mp3|aac|flac|ogg|opus|wav|epub|mokuro|cbz|txt|md|apkg|pdf"
_NAMES_FOLLOW = (" of ", " on ", " read ", " reading ", " file ", " for ", " from ")   # a file's name comes after these
_BARE_FILE = re.compile(r"\.(" + _MEDIA + r")" + _ENDS, re.IGNORECASE)
_QUOTED = re.compile(r"(?<![A-Za-z])'[^'\n]+'(?![A-Za-z])|\"[^\"\n]+\"|「[^」\n]+」|『[^』\n]+』|“[^”\n]+”")
_WIDE_RUN = re.compile("[" + "".join(f"{chr(a)}-{chr(b)}" for a, b in (
    (0x1100, 0x11FF), (0x3040, 0x30FF), (0x3130, 0x318F), (0x3400, 0x9FFF), (0xAC00, 0xD7AF), (0xF900, 0xFAFF),
    (0xFF10, 0xFF5A), (0xFF66, 0xFF9F))) + "]+")   # kana, CJK, Hangul, fullwidth letters


def content_free(text, quoted=True):
    """`text` with every path (`<file .mkv>`, `<folder>`), file's name (`… <file .srt>`), quoted name (`quoted`) and
    run of Japanese, Chinese or Korean (`…`) taken out: what is left says what happened, never to what."""
    text = _FILE_PATH.sub(lambda m: f"<file .{m.group(1).lower()}>", str(text))
    text = _FOLDER_PATH.sub("<folder>", text)
    while True:                                                   # a file's name with no folder: back to the `: `
        m = next((m for m in _BARE_FILE.finditer(text) if not text[:m.start()].endswith("<file ")), None)
        if m is None:
            break
        lead = text.rfind(": ", 0, m.start())
        lead = lead + 2 if lead >= 0 else 0
        words = [at + len(w) for w in _NAMES_FOLLOW for at in (text.find(w, max(0, lead - 1), m.start()),) if at >= 0]
        lead = min(words) if words else lead                     # (the first of them: a title may hold "of" too)
        text = f"{text[:lead]}… <file .{m.group(1).lower()}>{text[m.end():]}"
    if quoted:
        text = _QUOTED.sub(lambda m: m.group(0)[0] + "…" + m.group(0)[-1], text)
    return _WIDE_RUN.sub("…", text)


def scrub(obj):
    """`obj` with every value under a CONTENT_KEYS key replaced by a count (a list or dict) or "(left out)", and the
    secrets blanked (`strip_secrets`), at any depth."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if isinstance(k, str) and k.lower() in CONTENT_KEYS and v not in (None, "", [], {}):
                out[k] = f"{len(v)} left out" if isinstance(v, (list, dict)) else BLANKED
            else:
                out[k] = scrub(v)
        return strip_secrets(out)
    if isinstance(obj, list):
        return [scrub(v) for v in obj]
    return obj


def _now():
    return datetime.datetime.now().astimezone()


def folder():
    """The saved reports' folder (made)."""
    path = os.path.join(path_utils.get_persistent_user_data_path(), REPORTS_DIR)
    os.makedirs(path, exist_ok=True)
    return path


def _atomic_write(path, data):
    """Temp file beside it, fsync, os.replace: a reader (or a crash) never sees half a file."""
    fd, tmp = tempfile.mkstemp(prefix=os.path.basename(path) + ".", suffix=".tmp", dir=os.path.dirname(path))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        for attempt in range(5):
            try:
                os.replace(tmp, path)
                return
            except PermissionError:                               # a reader holds it for a moment
                if attempt == 4:
                    raise
                time.sleep(0.1)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


def _json_bytes(obj):
    return (json.dumps(obj, ensure_ascii=False, indent=1) + "\n").encode("utf-8")


# --- what a report records about the program ---------------------------------------------------------------------- #
def build():
    """{version, build_id, commit, data_name, frozen}: what the zip's about.txt and each report name."""
    from app import __version__, build_info
    out = {"version": __version__, "build_id": build_info.BUILD_ID,
           "commit": getattr(build_info, "BUILD_COMMIT", None),
           "data_name": path_utils.data_name(), "frozen": path_utils.is_frozen()}
    try:
        with open(os.path.join(path_utils.get_base_path(), path_utils.BUILD_STAMP), "r", encoding="utf-8-sig") as f:
            stamp = json.load(f)
        if isinstance(stamp, dict):
            out["build_id"] = out["build_id"] or stamp.get("build_id")
    except (OSError, ValueError):
        pass
    if out["commit"] is None and not out["frozen"]:
        out["commit"] = _source_commit()
    return out


def _source_commit():
    """From source: the checkout's HEAD, read from .git (no git process)."""
    try:
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        head = open(os.path.join(root, ".git", "HEAD"), encoding="ascii").read().strip()
        if head.startswith("ref: "):
            ref = head[5:]
            path = os.path.join(root, ".git", *ref.split("/"))
            if os.path.exists(path):
                return open(path, encoding="ascii").read().strip()[:12]
            for line in open(os.path.join(root, ".git", "packed-refs"), encoding="ascii"):
                if line.rstrip().endswith(" " + ref):
                    return line.split()[0][:12]
            return None
        return head[:12]
    except (OSError, ValueError):
        return None


# --- the saved list ------------------------------------------------------------------------------------------------ #
class Report:
    """One saved report as read: `id`, `created` (ISO), `what`, `expected`, `notes` [{at, text}], `pictures` (file
    names in its folder), `where` (the window / tab it came from), `build`."""

    __slots__ = ("id", "path", "created", "what", "expected", "notes", "pictures", "where", "build", "scrubbed")

    def __init__(self, path, data):
        self.id = os.path.basename(path)
        self.path = path
        self.created = str(data.get("created") or "")
        self.what = str(data.get("what") or "")
        self.expected = str(data.get("expected") or "")
        self.notes = [n for n in (data.get("notes") or []) if isinstance(n, dict) and n.get("text")]
        self.pictures = [p for p in (data.get("pictures") or [])
                         if isinstance(p, str) and os.path.basename(p) == p and os.path.isfile(os.path.join(path, p))]
        self.where = str(data.get("where") or "")
        self.build = data.get("build") if isinstance(data.get("build"), dict) else {}
        self.scrubbed = data.get("scrubbed") == 1                  # its pictures drew every name scrubbed (FORMAT 2)

    def title(self):
        """Its first line of words, for the list."""
        first = (self.what.strip().splitlines() or [""])[0]
        return first

    def data(self):
        out = {"format": FORMAT, "created": self.created, "what": self.what, "expected": self.expected,
               "notes": self.notes, "pictures": self.pictures, "where": self.where, "build": self.build}
        if self.scrubbed:
            out["scrubbed"] = 1
        return out


def _stamp_of(name):
    """The UTC time a report id (or its `.part` folder) names, or None."""
    try:
        return datetime.datetime.strptime(name[:22], _STAMP).replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return None


def _new_id(now, names=()):
    """When it was saved (UTC, to the microsecond: a clock put back an hour in autumn never reorders them) and a few
    random letters: ids sort in the order they were saved. A save in the same clock tick as the newest of `names` (the
    folder's ids), or with the clock put back, takes the microsecond after it — never left to the random letters (a4:
    two quick saves on a coarse clock came back out of order)."""
    utc = now.astimezone(datetime.timezone.utc)
    newest = max(filter(None, map(_stamp_of, names)), default=None)
    if newest is not None and utc <= newest:
        try:
            utc = newest + datetime.timedelta(microseconds=1)
        except OverflowError:                       # (a hand-made name at the calendar's end: the clock's own time)
            pass
    return f"{utc.strftime(_STAMP)}-{uuid.uuid4().hex[:4]}"


def _ids_in(root):
    """Every id the folder holds — listed, being saved or removed (an Undo puts one back in its place)."""
    names = []
    for path in (root, os.path.join(root, REMOVED_DIR)):
        try:
            names += os.listdir(path)
        except OSError:                             # none yet, or not a folder: the clock's time alone, as before
            pass
    return names


def save(what, expected="", pictures=(), where="", root=None, now=None, scrubbed=False):
    """Save one report. `pictures`: PNG bytes, at most MAX_PICTURES; `scrubbed`: they were taken in picture mode
    (`scrub.picture_mode`, the Identity ready), so Send report may send them. -> the Report. Raises ValueError on no
    words. The folder is written as `<id>.part` and renamed last: a crash part-way leaves nothing the list shows."""
    what = (what or "").strip()
    if not what:
        raise ValueError("a report needs its words")
    root = root or folder()
    now = now or _now()
    with _SAVING:
        rid = _new_id(now, _ids_in(root))
        part = os.path.join(root, rid + PART)
        os.makedirs(part)
    try:
        names = []
        for n, png in enumerate(list(pictures)[:MAX_PICTURES], 1):
            name = PICTURE.format(n=n)
            with open(os.path.join(part, name), "wb") as f:
                f.write(png)
                f.flush()
                os.fsync(f.fileno())
            names.append(name)
        data = {"format": FORMAT, "created": now.isoformat(timespec="seconds"), "what": what,
                "expected": (expected or "").strip(), "notes": [], "pictures": names, "where": where or "",
                "build": build()}
        if scrubbed:
            data["scrubbed"] = 1
        _atomic_write(os.path.join(part, REPORT_FILE), _json_bytes(data))
        final = os.path.join(root, rid)
        os.rename(part, final)
    except BaseException:
        shutil.rmtree(part, ignore_errors=True)
        raise
    return Report(final, data)


def _read(path):
    try:
        with open(os.path.join(path, REPORT_FILE), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not str(data.get("what") or "").strip():
        return None
    return Report(path, data)


def listed(root=None, unreadable=None):
    """The saved reports, oldest first (a `.part` folder, `removed/` and a folder without a readable report.json are
    never listed; `unreadable`, a list, is given the names of the last). A folder that can't be listed raises: an empty
    list is never said for reports that are there."""
    root = root or folder()
    out = []
    try:
        names = os.listdir(root)
    except FileNotFoundError:
        return out
    for name in names:
        path = os.path.join(root, name)
        if name == REMOVED_DIR or name.endswith(PART) or not os.path.isdir(path) or is_link(path):
            continue
        r = _read(path)
        if r is not None:
            out.append(r)
        elif unreadable is not None:
            unreadable.append(name)
    out.sort(key=lambda r: r.id)
    return out


def count(root=None):
    return len(listed(root))


def _own(root, rid):
    """The report folder `rid` names inside `root` — never a path outside it."""
    if not isinstance(rid, str) or not rid or os.path.basename(rid) != rid or rid in (".", "..", REMOVED_DIR) \
            or rid.endswith(PART):
        raise ValueError(f"not a report: {rid!r}")
    return os.path.join(root, rid)


def add_note(rid, text, root=None, now=None):
    """Add a note to a saved report (report.json rewritten atomically). -> the Report."""
    text = (text or "").strip()
    if not text:
        raise ValueError("an empty note")
    root = root or folder()
    path = _own(root, rid)
    r = _read(path)
    if r is None:
        raise FileNotFoundError(rid)
    r.notes.append({"at": (now or _now()).isoformat(timespec="seconds"), "text": text})
    _atomic_write(os.path.join(path, REPORT_FILE), _json_bytes(r.data()))
    return r


def remove(rid, root=None):
    """Take a report off the list: its folder moves to `removed/` (Undo: `restore`). -> True when it was there."""
    root = root or folder()
    path = _own(root, rid)
    if not os.path.isdir(path):
        return False
    gone = os.path.join(root, REMOVED_DIR)
    os.makedirs(gone, exist_ok=True)
    os.replace(path, os.path.join(gone, rid))
    return True


def restore(rid, root=None):
    """Undo a remove. -> True when it came back."""
    root = root or folder()
    path = _own(root, rid)
    held = os.path.join(root, REMOVED_DIR, rid)
    if not os.path.isdir(held) or os.path.exists(path):
        return False
    os.replace(held, path)
    return True


# --- what the zip holds ------------------------------------------------------------------------------------------- #
def strip_secrets(obj):
    """settings as read, every value under a key naming a key / token / secret / password blanked, at any depth."""
    if isinstance(obj, dict):
        return {k: (BLANKED if isinstance(k, str) and _SECRET_KEY.search(k) and v not in (None, "", [], {})
                    else strip_secrets(v)) for k, v in obj.items()}
    if isinstance(obj, list):
        return [strip_secrets(v) for v in obj]
    return obj


def _settings_bytes():
    path = path_utils.get_settings_path()
    if not os.path.isfile(path) or is_link(path) or is_placeholder(path):
        return None
    try:
        data = json.loads(path_utils.read_text(path))
    except (OSError, ValueError) as e:
        return _json_bytes({"unreadable": str(e)})
    return _json_bytes(strip_secrets(data))


def _about_bytes(language, extra=None):
    import platform
    lines = [f"Surasura problem reports, {_now().strftime('%Y-%m-%d %H:%M:%S %z')}"]
    for k, v in build().items():
        lines.append(f"{k}: {v}")
    lines.append(f"language: {language}")
    lines.append(f"system: {platform.platform()}")
    lines.append(f"python: {sys.version.split()[0]}")
    for k, v in (extra or {}).items():
        lines.append(f"{k}: {v}")
    return ("\n".join(lines) + "\n").encode("utf-8")


# A job's columns that hold states, counts and times — never its words, its pick, its sentences (`outcomes`)
_JOB_COLUMNS = ("id", "language", "item_id", "kind", "state", "resume", "attempt", "failures", "source",
                "created_at", "updated_at", "asked_at")


def _ledger_bytes():
    """Connect's job ledger as the zip holds it (`ledger_record`) -> JSON bytes, or None (no ledger)."""
    out = ledger_record()
    return None if out is None else _json_bytes(out)


def ledger_record():
    """Connect's job ledger, read-only: each job's state row, each batch's state, the outcomes counted per job, the
    refused words of each failed job (`_refused`). -> a dict, or None (no ledger). Piyo's `diagnose` reads it too."""
    import pathlib
    from app.connect import ledger as book
    path = book.path()
    if not os.path.isfile(path):
        return None
    conn = sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True, timeout=2.0, isolation_level=None)
    try:
        conn.execute("PRAGMA query_only=1")
        have = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
        cols = [c for c in _JOB_COLUMNS if c in have]
        out = {"jobs": [dict(zip(cols, r)) for r in conn.execute(
            f"SELECT {', '.join(cols)} FROM jobs ORDER BY id DESC LIMIT 2000")]}
        try:
            out["batches"] = [dict(zip(("job_id", "attempt", "state", "started_at", "ended_at"), r)) for r in
                              conn.execute("SELECT job_id, attempt, state, started_at, ended_at FROM batches "
                                           "ORDER BY job_id DESC LIMIT 2000")]
            out["outcomes"] = [dict(zip(("job_id", "outcome", "n"), r)) for r in conn.execute(
                "SELECT job_id, outcome, COUNT(*) FROM outcomes GROUP BY job_id, outcome ORDER BY job_id DESC")]
        except sqlite3.Error:
            pass
        from app.connect.card_sound import WHYS
        from app.connect.runner import ALONE
        meta = dict(conn.execute("SELECT key, value FROM meta"))
        out["meta"] = {k: v for k, v in meta.items() if not k.startswith((ALONE, WHYS))}  # (WHYS: a card's words, heard)
        out["refused"] = _refused(conn, meta, ALONE)
    finally:
        conn.close()
    return out


def _refused(conn, meta, prefix):
    """Mattias #5 (Michi-RM2): for each failed job, the words Connect sent alone that Anki Miner still couldn't make,
    with Anki Miner's reason (`runner._alone`'s record) -> [{"job_id", "words", "said"}], the newest first; a job
    whose refused words were all made after all, or whose record can't be read, is left out. Only the word — never
    its reading, its sentence, the job's other words."""
    out = []
    for key, value in meta.items():
        if not key.startswith(prefix) or not key[len(prefix):].isdigit():
            continue
        try:
            record = json.loads(value)
            words = [str(w) for w in record.get("words") or ()]
            said = record.get("said")
        except (ValueError, AttributeError, TypeError):
            continue
        try:
            job = int(key[len(prefix):])
            state = (conn.execute("SELECT state FROM jobs WHERE id = ?", (job,)).fetchone() or [None])[0]
        except (ValueError, sqlite3.Error):
            continue
        try:
            made = {r[0] for r in conn.execute("SELECT word FROM outcomes WHERE job_id = ? AND outcome = 'made'",
                                               (job,))}
        except sqlite3.Error:
            made = set()
        left = [w for w in words if w not in made]
        if state == "failed" and left:
            out.append({"job_id": job, "words": left, "said": said if isinstance(said, str) else None})
    return sorted(out, key=lambda r: -r["job_id"])


def _connect_status_bytes():
    return _json_bytes(connect_record())


def connect_record():
    """Connect's status record as the window reads it, its titles, lines and words left out (`scrub`)."""
    from app.connect import status
    return scrub(status.read())


WORD_MAX = 40                   # a refused word kept in a run's result: longer is no word (a line): counted instead


def _scrubbed_json(path):
    """A JSON file (Anki Miner's run result) read and scrubbed: its states and counts, never a sentence. A failed run
    of one word — Connect's word-at-a-time try after Anki refused a card (Mattias #5, Michi-RM2) — keeps that row's
    `word` and `status` (nothing else of it): which word Anki Miner couldn't make, beside its `message`."""
    try:
        data = json.loads(_read_shared(path).decode("utf-8-sig"))
    except (OSError, ValueError) as e:
        return _json_bytes({"unreadable": type(e).__name__})
    out = scrub(data)
    if isinstance(data, dict) and data.get("outcome") == "failed":
        rows = data.get("words")
        row = rows[0] if isinstance(rows, list) and len(rows) == 1 else None
        word, status = (row.get("word"), row.get("status")) if isinstance(row, dict) else (None, None)
        if isinstance(word, str) and 0 < len(word) <= WORD_MAX and (status is None or isinstance(status, str)):
            out["words"] = [{"word": word, "status": status}]
    return _json_bytes(out)


def _anki_bytes(language):
    out = anki_record(language)
    return None if out is None else _json_bytes(out)


def anki_record(language):
    """The Anki sync's own record of its last answers (when, what it added, its decks and fields) — its note ids
    counted, never listed; nothing of a card's fields is in it. -> a dict, or None (no record)."""
    from app import anki_sync
    path = os.path.join(path_utils.get_user_files_path(language), anki_sync.STATE_FILE)
    if not os.path.isfile(path) or is_link(path) or is_placeholder(path):
        return None
    try:
        data = json.loads(path_utils.read_text(path, language))
    except (OSError, ValueError) as e:
        return {"unreadable": str(e)}

    def counted(o):
        if isinstance(o, dict):
            return {k: (f"{len(v)} ids" if isinstance(v, list) and "id" in str(k).lower() else counted(v))
                    for k, v in o.items()}
        if isinstance(o, list):
            return [counted(v) for v in o]
        return o
    return strip_secrets(counted(data))


class Entry:
    """One file the zip will hold: `name` (in the zip), `source` (a path read as it is) or `data` (bytes made here);
    `rid`: the report whose report.json it is (`_clear` reads its original digest); `scrubbed`: a picture taken in
    picture mode."""
    __slots__ = ("name", "source", "data", "size", "rid", "scrubbed")

    def __init__(self, name, source=None, data=None, rid=None, scrubbed=False):
        self.name, self.source, self.data = name.replace("\\", "/"), source, data
        self.rid, self.scrubbed = rid, scrubbed
        if data is not None:
            self.size = len(data)
        else:
            try:
                self.size = os.path.getsize(source)
            except OSError:
                self.size = 0


class Plan:
    """What `make_zip` writes: `entries` (in order), `left_out` (words: what wasn't taken and why), `reports` (their
    ids: the ones the list loses once the zip is written)."""

    def __init__(self):
        self.entries, self.left_out, self.reports, self.removed = [], [], [], []
        self.unchecked, self.flagged = [], []          # (written by the zip: what it kept unchecked, the guard's hits)
        self.flags, self.flag_lines = {}, []           # the flagged sentences in it: {id: changed_ns}, as shown
        self.swaps, self.swap_lines = {}, []           # the learner's swaps in it: {id: state}, as shown (§ 92)
        self.not_wanted, self.not_wanted_lines = {}, []    # the cards they didn't want: {id: why}, as shown

    def add(self, name, source=None, data=None, rid=None, scrubbed=False):
        self.entries.append(Entry(name, source, data, rid, scrubbed))

    def size(self):
        return sum(e.size for e in self.entries)


def _file_ok(path, label, plan):
    """A file the zip may read (`why_not`), else said in `left_out`."""
    why = why_not(path)
    if why:
        plan.left_out.append(f"{label}: {why}")
    return why is None


def report_text(r):
    """A report in words (report.txt in the zip)."""
    text = [f"When: {r.created}"]
    if r.where:
        text.append(f"Where: {r.where}")
    text += ["", "What happened:", r.what]
    if r.expected:
        text += ["", "What I expected:", r.expected]
    for n in r.notes:
        text += ["", f"Note ({n.get('at', '')}):", str(n.get("text", ""))]
    if r.build:
        text += ["", "Build: " + ", ".join(f"{k} {v}" for k, v in r.build.items())]
    return "\n".join(text) + "\n"


def _report_entries(plan, reports):
    for r in reports:
        base = f"reports/{r.id}"
        plan.add(f"{base}/report.txt", data=report_text(r).encode("utf-8"))
        for name in [REPORT_FILE] + r.pictures:
            full = os.path.join(r.path, name)
            if _file_ok(full, f"{base}/{name}", plan):
                plan.add(f"{base}/{name}", source=full, rid=r.id if name == REPORT_FILE else None,
                         scrubbed=r.scrubbed and name != REPORT_FILE)
        plan.reports.append(r.id)


def _results_entries(plan):
    root = os.path.join(path_utils.get_user_data_path(), "results")
    if not os.path.isdir(root):
        plan.left_out.append("results\\: not there (no Generate yet)")
        return
    if is_link(root):
        plan.left_out.append("results\\: a link (not followed)")
        return
    found = []
    for folder_, dirs, files in os.walk(root):
        for d in list(dirs):
            full = os.path.join(folder_, d)
            if is_link(full) or is_secret(d):
                plan.left_out.append(f"results\\{os.path.relpath(full, root)}\\: a link or a secret's name")
                dirs.remove(d)
        for name in sorted(files):
            full = os.path.join(folder_, name)
            rel = os.path.relpath(full, root)
            if _file_ok(full, f"results\\{rel}", plan):
                found.append((full, "results/" + rel))
    entries = [Entry(name, source=full) for full, name in found]
    total = sum(e.size for e in entries)
    if total > RESULTS_CAP:
        plan.left_out.append(f"results\\: {total // (1024 * 1024)} MB, more than {RESULTS_CAP // (1024 * 1024)} MB "
                             "(left out whole)")
        return
    plan.entries += entries


FLAGGED = "journey/flagged.json"


def _flagged_entry(plan, language):
    """The flagged sentences (journey v3 SPEC §4: `app/services/flags.py`), when the list holds any: one entry, and
    what What goes shows of each line (`plan.flag_lines`, its id and `changed` beside it)."""
    try:
        from app.services import flags
        got = flags.for_report(language)
        if got:
            plan.add(FLAGGED, data=flags.entry_bytes(language, [line for _, _, line in got]))
    except Exception as e:                                         # help, never a reason to fail the report
        plan.left_out.append(f"{FLAGGED}: couldn't be read ({type(e).__name__})")
        return
    plan.flags = {rid: changed for rid, changed, _ in got}
    plan.flag_lines = [(rid, changed, line) for rid, changed, line in got]     # (scrubbed, then named, by `plan`)


SWAPS = "connect/swaps.json"


def _swaps_entry(plan, language):
    """The learner's swaps (SWAPS-REPORT, Sonic's yes § 92: `swap.for_report`, read from the swap queue's entries),
    the ones Send report hasn't sent in the state they're in now (`send_report.swaps_sent`): one entry when there are
    any, and what What goes shows of each (`plan.swap_lines`). Swaps alone are something to send (SEND-EASY)."""
    try:
        from app import send_report
        from app.connect import swap
        got = swap.for_report(language, sent=send_report.swaps_sent(language))
        if got:
            plan.add(SWAPS, data=swap.report_bytes(language, [line for _, _, line in got]))
    except Exception as e:                                         # help, never a reason to fail the report
        plan.left_out.append(f"{SWAPS}: couldn't be read ({type(e).__name__})")
        return
    plan.swaps = {rid: state for rid, state, _ in got}
    plan.swap_lines = [(rid, state, line) for rid, state, line in got]


NOT_WANTED = "connect/not_wanted.json"


def _not_wanted_entry(plan, language):
    """The cards the learner didn't want (SEND-EASY: `review_loop.for_report`, read from the loop's record and the
    deleted cards' answers), the ones Send report hasn't sent as they are now (`send_report.not_wanted_sent`): one entry
    when there are any, and what What goes shows of each (`plan.not_wanted_lines`)."""
    try:
        from app import send_report
        from app.connect import review_loop
        got = review_loop.for_report(language, sent=send_report.not_wanted_sent(language))
        if got:
            plan.add(NOT_WANTED, data=review_loop.report_bytes(language, [line for _, _, line in got]))
    except Exception as e:                                         # help, never a reason to fail the report
        plan.left_out.append(f"{NOT_WANTED}: couldn't be read ({type(e).__name__})")
        return
    plan.not_wanted = {rid: why for rid, why, _ in got}
    plan.not_wanted_lines = [(rid, why, line) for rid, why, line in got]


def _scrubbed(obj, ident):
    """Every string in `obj` (dicts, lists) through the scrub."""
    if isinstance(obj, str):
        return ident.scrub(obj)
    if isinstance(obj, dict):
        return {k: _scrubbed(v, ident) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_scrubbed(v, ident) for v in obj]
    return obj


def plan(language, include_results=True, library=None, root=None, extra=None, results_why=None):
    """Every file the zip will hold, worked out without writing anything (but the reports folder, made when missing).
    `library`: the window's counts and folder list (`{counts, sources, state}`) as it shows them; `results_why`: why
    results\\ is left out, when not for the tick (Send report's size). -> a Plan."""
    p = Plan()
    root = root or folder()
    unreadable = []
    _report_entries(p, listed(root, unreadable))
    for name in unreadable:                                        # kept on disk, never cleared: said in the zip
        p.left_out.append(f"reports/{name}: its report.json couldn't be read (kept on this PC)")
    try:
        p.removed = sorted(os.listdir(os.path.join(root, REMOVED_DIR)))
    except OSError:
        p.removed = []
    p.add("about.txt", data=_about_bytes(language, extra))
    try:
        from app.connect import status
        refused = []
        for full, name in status.log_files(left_out=refused):
            if name.replace('\\', "/").startswith("anki-miner/"):        # a run's results: states and counts only
                try:
                    p.add(name, data=_scrubbed_json(full))
                except Exception as e:
                    p.left_out.append(f"{name}: couldn't be read ({type(e).__name__})")
            else:
                p.add(name, source=full)
        p.left_out += refused
    except Exception as e:                                         # the logs are help, never a reason to fail
        p.left_out.append(f"logs: couldn't be listed ({e})")
    for name, make in (("connect/status.json", _connect_status_bytes), ("connect/ledger.json", _ledger_bytes),
                       (f"anki/anki_sync_state-{language}.json", lambda: _anki_bytes(language)),
                       ("settings.json", _settings_bytes)):
        try:
            data = make()
        except Exception as e:
            p.left_out.append(f"{name}: couldn't be read ({e})")
            continue
        if data is None:
            p.left_out.append(f"{name}: not there")
        else:
            p.add(name, data=data)
    p.add("library/summary.json", data=_json_bytes(library or {"library": "none open"}))
    _flagged_entry(p, language)
    _swaps_entry(p, language)
    _not_wanted_entry(p, language)
    if include_results:
        _results_entries(p)
    else:
        p.left_out.append(f"results\\: left out ({results_why or 'Include my last lists was unticked'})")
    p.left_out.append("never taken: your subtitle and book files, Anki's cards, keys and tokens, the library's "
                      "database; Connect's titles and words and Anki Miner's sentences are counted, never copied"
                      + _but_yours(p))
    ident = scrubbing.identity(fresh=True)                         # every name and line as the zip will hold it
    for e in p.entries:
        e.name = scrubbing.name(e.name, ident)
    p.left_out = [ident.scrub(x) for x in p.left_out]
    p.flag_lines = [dict(_scrubbed(line, ident), id=rid, changed=changed)   # (What goes shows them as the zip
                    for rid, changed, line in p.flag_lines]                     # ... holds them; their ids as kept)
    p.swap_lines = [dict(_scrubbed(line, ident), id=rid, changed=state) for rid, state, line in p.swap_lines]
    p.not_wanted_lines = [dict(_scrubbed(line, ident), id=rid, changed=why) for rid, why, line in p.not_wanted_lines]
    return p


def _but_yours(p):
    """The Left out line's exception: the words and sentences the learner's own swaps and cards carry, when it holds
    them."""
    held = [f"your swaps' words and sentences, {SWAPS}"] if p.swaps else []
    held += [f"the cards you didn't want, {NOT_WANTED}"] if p.not_wanted else []
    return f" (but {' and '.join(held)})" if held else ""


def describe(p):
    """The plan in words, for *Show me what's in it*: every file and its size, then what's left out and why."""
    lines = [f"{len(p.entries) + 1} files, about {_mb(p.size())} before it's packed", ""]
    for e in p.entries:
        lines.append(f"{e.name}  ({_kb(e.size)})")
    lines.append("MANIFEST.txt  (this list, with each file's sha256)")
    lines += ["", "Left out:"] + [f"  {x}" for x in p.left_out]
    return "\n".join(lines)


def _kb(n):
    return f"{max(1, round(n / 1024))} KB" if n >= 1024 else f"{n} bytes"


def _mb(n):
    return f"{n / (1024 * 1024):.1f} MB" if n >= 1024 * 1024 else _kb(n)


def _manifest(p, hashes):
    lines = [f"Surasura problem reports: {len(p.entries)} files (sha256  size  name)"]
    for e in p.entries:
        lines.append(f"{hashes.get(e.name, '-')}  {e.size}  {e.name}")
    if p.unchecked:
        lines += ["", "Not checked:"] + [f"  {x}: {NOT_CHECKED}" for x in p.unchecked]
    if p.flagged:
        lines += ["", "May hold your Windows name:"] + [f"  {x}: {MAY_NAME_YOU}" for x in p.flagged]
    lines += ["", "Left out:"] + [f"  {x}" for x in p.left_out]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _read_shared(path):
    """A source file's bytes, read once (opened read-only; Python's open on Windows shares reading and writing)."""
    with open(path, "rb") as f:
        return f.read()


def zip_name(dest, now=None):
    """A new zip's path in `dest`: Surasura-problems-<date>-<time>.zip, -2, -3 … when one is there."""
    stamp = (now or _now()).strftime("%Y-%m-%d-%H%M%S")
    path = os.path.join(dest, ZIP_NAME.format(stamp=stamp))
    n = 2
    while os.path.exists(path) or os.path.exists(path + PART):
        path = os.path.join(dest, ZIP_NAME.format(stamp=f"{stamp}-{n}"))
        n += 1
    return path


# --- the one write point: every entry scrubbed (SR-1) ------------------------------------------------------------ #
# The entries Send report takes are text Surasura reads whole (open_report takes only these, and the pictures)
SEND_TEXT = re.compile(r"\.(?:txt|log|json|jsonl|csv)(?:\.(?:\d+|old))?$", re.IGNORECASE)
NOT_CHECKED = "not checked: look it over before you post it"
MAY_NAME_YOU = "may hold your Windows name: look it over before you post it"
LEFT_PAGE = "the report page: made again from the lists, so it isn't sent"
LEFT_PICTURE = "a picture taken before Surasura could hide names in it (Make a zip instead keeps it)"
LEFT_UNREAD = "couldn't be read as text, so it couldn't be checked"
LEFT_KIND = "not a text file Surasura can check"


class Unsafe(Exception):
    """The guard found something that may name the tester in the zip Send report would send (`names`: its entries'
    names, scrubbed): the zip is never offered."""

    def __init__(self, names):
        super().__init__(f"{len(names)} file(s) may hold your Windows name")
        self.names = names


def _entry_bytes(e, data, language, send, ident):
    """Every zip entry passes here, once: -> (bytes, note). `note` None: its text, scrubbed, in UTF-8. Send (`send`):
    (None, why) for what it leaves out — the report page, a picture not taken in picture mode, a file that isn't text
    it can read whole. Make the zip keeps those as they are, (bytes, NOT_CHECKED)."""
    low = e.name.lower()
    if low.startswith("reports/") and low.endswith(".png"):
        if e.scrubbed:
            return data, None
        return (None, LEFT_PICTURE) if send else (data, NOT_CHECKED)
    page = low.endswith((".html", ".htm"))
    if send and (page or not SEND_TEXT.search(low)):
        return None, LEFT_PAGE if page else LEFT_KIND
    out = scrubbing.clean(data, language, ident)
    if out is None:
        return (None, LEFT_UNREAD) if send else (data, NOT_CHECKED)
    return out, (NOT_CHECKED if page else None)


def _tail(data, tail):
    """A log's last `tail` bytes, from its first whole line."""
    cut = data[-tail:]
    at = cut.find(b"\n")
    if 0 <= at < len(cut) - 1:
        return cut[at + 1:]
    return cut.lstrip(bytes(range(0x80, 0xC0)))                      # no whole line: from a whole character


def _write(p, part, language, send=False, tail=None, ident=None, found=None, step=None):
    """Write the plan's zip at `part`, every entry through `_entry_bytes`; then the guard. -> {rid: report.json's
    ORIGINAL sha256} (`_clear` compares the file on disk with it), MANIFEST naming each entry's sha256 as zipped (the
    scrubbed bytes: open_report checks them). `tail`: logs over it keep their last `tail` bytes (said in Left out).
    Send: a guard hit raises Unsafe. Make the zip: its hits are named in the list and given to `found`. `step(done,
    total)`: told before each entry is read, and once all are in (try a9.1: Send report's page counts them)."""
    import hashlib
    ident = ident or scrubbing.identity()
    hashes, originals, names = {}, {}, set()
    with zipfile.ZipFile(part, "x", zipfile.ZIP_DEFLATED) as z:
        for n_done, e in enumerate(p.entries):
            if step is not None:
                step(n_done, len(p.entries))
            try:
                data = e.data if e.data is not None else _read_shared(e.source)
            except OSError as err:
                if e.name.startswith("reports/"):
                    raise                                            # a report not read whole: no zip
                p.left_out.append(f"{e.name}: couldn't be read ({err})")
                continue
            if e.rid is not None:
                originals[e.rid] = hashlib.sha256(data).hexdigest()
            data, note = _entry_bytes(e, data, language, send, ident)
            if data is None:
                if e.rid is not None:
                    raise OSError(f"{e.name} couldn't be read as text")   # a report's own record: no zip
                p.left_out.append(f"{e.name}: {note}")
                continue
            if tail and e.name.startswith("logs/") and len(data) > tail:
                data = _tail(data, tail)
                p.left_out.append(f"{e.name}: only its last {_mb(tail)} (to keep the report small enough to send)")
            name, n = e.name, 2
            while name in names:                                     # two names the scrub made one: x-2.log
                stem, dot, ext = e.name.rpartition(".")
                name, n = (f"{stem}-{n}.{ext}" if dot and "/" not in ext else f"{e.name}-{n}"), n + 1
            e.name = name
            names.add(name)
            if note:
                p.unchecked.append(name)
            e.size = len(data)
            hashes[name] = hashlib.sha256(data).hexdigest()
            z.writestr(name, data)
    if step is not None:
        step(len(p.entries), len(p.entries))
    p.entries = [e for e in p.entries if e.name in hashes]
    p.left_out = [ident.scrub(x) for x in p.left_out]                # (a line added here may quote a path)
    hits = [] if send else scrubbing.leaks(part, ident, language)
    p.flagged = [h for h in hits if h not in p.unchecked]
    with zipfile.ZipFile(part, "a", zipfile.ZIP_DEFLATED) as z:
        z.writestr("MANIFEST.txt", ident.scrub(_manifest(p, hashes).decode("utf-8")).encode("utf-8"))
    with zipfile.ZipFile(part) as z:                                   # read back: every file whole
        if z.testzip() is not None or set(z.namelist()) != set(hashes) | {"MANIFEST.txt"}:
            raise OSError("the zip didn't read back whole")
    if send:
        hits = scrubbing.leaks(part, ident, language)
    if hits:
        path_utils.write_app_log(f"report: the scrub's check found what may name you in {len(hits)} file(s) of "
                                 f"{'the zip to send' if send else 'a made zip'}: {', '.join(hits)}")
        if send:
            raise Unsafe(hits)
        if found is not None:
            found.extend(p.flagged)
    return originals


def make_zip(dest, language, include_results=True, library=None, root=None, extra=None, now=None, found=None):
    """The zip, in `dest` (made if missing): written as `<name>.zip.part`, every entry scrubbed (`_write`), read back
    whole (every name, every CRC), renamed into place — and only then are its reports taken off the list (and
    `removed/`, the `.part` folders a crash left, cleared). A failure part-way leaves no zip and the list as it was.
    `found`, a list: given the files the guard says may still name the tester (never a reason to stop: its list says
    so). -> the zip's path."""
    root = root or folder()
    p = plan(language, include_results, library, root, extra)
    if not p.reports and not p.flags:
        raise ValueError("there are no saved reports to send")
    os.makedirs(dest, exist_ok=True)
    final = zip_name(dest, now)
    part = final + PART
    try:
        zipped = _write(p, part, language, found=found)
        os.replace(part, final)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    _clear(root, zipped, p.removed)
    return final


class Sendable:
    """A zip `make_send_zip` wrote: `path`, `zipped` ({rid: report.json's original sha256}, for `_clear` once it is
    sent), `removed` (the removed reports it clears), `left_out` (its list's lines), `entries` ([(name, size)]),
    `flags` ({id: changed_ns}: the flagged sentences it holds) and `flag_lines` (each as it holds it, for What goes);
    `swaps` ({id: state}) and `swap_lines` the same for the learner's swaps, `not_wanted` ({id: why}) and
    `not_wanted_lines` for the cards they didn't want."""

    def __init__(self, path, zipped, removed, left_out, entries, flags=None, flag_lines=None, swaps=None,
                 swap_lines=None, not_wanted=None, not_wanted_lines=None):
        self.path, self.zipped, self.removed, self.left_out, self.entries = path, zipped, removed, left_out, entries
        self.flags, self.flag_lines = dict(flags or {}), list(flag_lines or [])
        self.swaps, self.swap_lines = dict(swaps or {}), list(swap_lines or [])
        self.not_wanted, self.not_wanted_lines = dict(not_wanted or {}), list(not_wanted_lines or [])


def make_send_zip(path, language, include_results=True, library=None, root=None, extra=None, tail=None,
                  results_why=None, step=None):
    """The zip Send report sends, at `path` (its folder made): text only, every entry scrubbed, then the guard — a hit
    raises Unsafe and leaves no zip. The list is NOT cleared: that waits for the receiver's answer (`_clear` with
    `zipped`). `step(done, total)`: told before each file is read (`_write`). -> a Sendable."""
    root = root or folder()
    p = plan(language, include_results, library, root, extra, results_why)
    if not (p.reports or p.flags or p.swaps or p.not_wanted):      # (SEND-EASY: any of them alone is a report)
        raise ValueError("there is nothing to send")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    part = path + PART
    try:
        zipped = _write(p, part, language, send=True, tail=tail, step=step)
        os.replace(part, path)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    return Sendable(path, zipped, list(p.removed), list(p.left_out), [(e.name, e.size) for e in p.entries], p.flags,
                    p.flag_lines, p.swaps, p.swap_lines, p.not_wanted, p.not_wanted_lines)


def rewrite_flagged(path, language, lines, left_out, swaps=None, not_wanted=None):
    """Send report's zip at `path` again, its flagged sentences only `lines` (What goes' ticked ones, as it shows them;
    none: the entry left out) and, given `swaps` / `not_wanted`, its swaps / cards not wanted only those (none: that
    entry left out; None: as it is):
    every other entry copied as it is, these through `_entry_bytes`, MANIFEST written again (`left_out`: its list),
    read back whole, then the guard — a hit raises Unsafe and leaves the zip as it was. -> [(name, size)] as it now
    holds them."""
    import hashlib
    ident = scrubbing.identity()
    p, hashes = Plan(), {}
    p.left_out = list(left_out)
    part = path + PART
    try:
        with zipfile.ZipFile(path) as old, zipfile.ZipFile(part, "x", zipfile.ZIP_DEFLATED) as z:
            names = [i.filename for i in old.infolist() if i.filename != "MANIFEST.txt"]
            given = {FLAGGED: lines, SWAPS: swaps, NOT_WANTED: not_wanted}
            for name in (n for n, kept in given.items() if kept is not None):
                if name not in names:
                    names.append(name)
            for name in names:
                if given.get(name) is not None:
                    if not given[name]:
                        continue
                    if name == FLAGGED:
                        from app.services import flags
                        made = flags.entry_bytes(language, lines)
                    elif name == SWAPS:
                        from app.connect import swap
                        made = swap.report_bytes(language, swaps)
                    else:
                        from app.connect import review_loop
                        made = review_loop.report_bytes(language, not_wanted)
                    data, _note = _entry_bytes(Entry(name, data=b""), made, language, True, ident)
                    if data is None:
                        raise OSError(f"{name} couldn't be written as text")
                else:
                    data = old.read(name)
                p.add(name, data=data)
                hashes[name] = hashlib.sha256(data).hexdigest()
                z.writestr(name, data)
            z.writestr("MANIFEST.txt", ident.scrub(_manifest(p, hashes).decode("utf-8")).encode("utf-8"))
        with zipfile.ZipFile(part) as z:
            if z.testzip() is not None or set(z.namelist()) != set(hashes) | {"MANIFEST.txt"}:
                raise OSError("the zip didn't read back whole")
        hits = scrubbing.leaks(part, ident, language)
        if hits:
            path_utils.write_app_log(f"report: the scrub's check found what may name you in {len(hits)} file(s) of "
                                     f"the zip to send: {', '.join(hits)}")
            raise Unsafe(hits)
        os.replace(part, path)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    return [(e.name, e.size) for e in p.entries]


def _unchanged(path, digest):
    import hashlib
    try:
        with open(os.path.join(path, REPORT_FILE), "rb") as f:
            return hashlib.sha256(f.read()).hexdigest() == digest
    except OSError:
        return False


def _clear(root, zipped, removed=()):
    """After a good zip: each report in it — unless its report.json changed since it was zipped (a note added
    meanwhile: it stays on the list) —, the reports removed before it (`removed`; one removed meanwhile keeps its
    Undo) and the `.part` folders a crash left (an hour old: a save under way keeps its own). A report saved meanwhile
    stays."""
    for rid, digest in zipped.items():
        path = _own(root, rid)
        if _unchanged(path, digest):
            shutil.rmtree(path, ignore_errors=True)
    for rid in removed:
        try:
            _own(root, rid)                                        # a plain report id, never a path
        except ValueError:
            continue
        shutil.rmtree(os.path.join(root, REMOVED_DIR, rid), ignore_errors=True)
    try:
        os.rmdir(os.path.join(root, REMOVED_DIR))                  # only when nothing is left in it
    except OSError:
        pass
    try:
        for name in os.listdir(root):
            full = os.path.join(root, name)
            if name.endswith(PART) and time.time() - os.path.getmtime(full) > STALE_PART_S:
                shutil.rmtree(os.path.join(root, name), ignore_errors=True)
    except OSError:
        pass
