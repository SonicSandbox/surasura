"""The grammar you know (YARDSTICK; the lead's ruling 2026-12-18, SPEC § 9 call 8): a JLPT grammar point marked
*✓ I know this* on the Stats page's Grammar view, kept in `User Files/<lang>/KnownGrammar.json` by its OpenJLPT point
id. A known point folds into *Met*. Shaped as the word marks are (`app/services/word_marks.py`): one write a press, an
undo stack, the toast's Undo taking back exactly its press.

    apply(language, ids, known=True)   each point marked known (or, known=False, unmarked) -> a `Marked`: one write
                                       when something changed, pushed on the language's undo stack (`Marked.undo_id`)
    undo(language, undo_id=None)       that write (else the last) put back as it was -> a `Marked`
    known(language)                    {point id} known now (an unreadable file: none — `read` says why)

The file: `{"version": 1, "points": {id: {"at": ISO time}}}`, read through `path_utils.read_text(..., errors="strict")`
(a file no encoding reads whole is never written over); before every write a dated, byte-verified copy in its
`.trash` (`path_utils.backup_to_trash`: a copy that fails writes nothing); written whole (temp + replace). An id the
table doesn't hold is kept as it is (a later data revision may). Settings export / import carries settings.json alone,
so not this file (as the word lists). Qt-free: every call blocks on the file — the window calls it on a worker.
"""
import itertools
import json
import os
import threading
import time
from dataclasses import dataclass, field

from app import path_utils

FILE = "KnownGrammar.json"
VERSION = 1
UNDO_DEPTH = 40

_LOCK = threading.RLock()           # one reader or writer at a time in this process (only the window writes the
                                    # file): on Windows a read holding the file open makes the write's replace fail
                                    # (WinError 5) — the page's re-read beside the toast's Undo did (FLAKE-YARDSTICK)
_UNDO = {}                          # language -> [(undo id, {point id: its entry before, or None})]
_IDS = itertools.count(1)


@dataclass
class Marked:
    done: list = field(default_factory=list)      # [(point id, was known, is known)]: each point whose mark changed
    error: "str | None" = None                     # a plain sentence: nothing was changed
    backups: list = field(default_factory=list)    # the dated copy this write made
    undo_id: "int | None" = None                   # this write on the undo stack (`undo(language, undo_id)`)


def path(language):
    return os.path.join(path_utils.get_user_files_path(language), FILE)


def read(language):
    """(the file's dict, None) — `{"version": 1, "points": {}}` when there is no file — or (None, why) when it can't be
    read whole or isn't the file's shape."""
    p = path(language)
    with _LOCK:                                    # (never open while a write replaces it: `_LOCK`)
        if not os.path.exists(p):
            return {"version": VERSION, "points": {}}, None
        try:
            data = json.loads(path_utils.read_text(p, language, errors="strict"))
        except (OSError, UnicodeDecodeError, ValueError) as e:
            return None, f"Nothing was changed: your known grammar could not be read ({e})."
    if not isinstance(data, dict) or not isinstance(data.get("points", {}), dict):
        return None, "Nothing was changed: your known grammar file isn't in its shape."
    data.setdefault("points", {})
    return data, None


def known(language):
    data, _why = read(language)
    return set(data["points"]) if data else set()


def _write(language, data, result):
    p = path(language)
    try:
        copy = path_utils.backup_to_trash(p)
    except OSError as e:
        result.error = f"Nothing was changed: a copy of your known grammar could not be kept ({e})."
        return False
    if copy:
        result.backups.append(copy)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p + ".tmp", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(p + ".tmp", p)
    except OSError as e:
        result.error = f"Nothing was changed: your known grammar could not be written ({e})."
        return False
    return True


def _change(language, wanted):
    """`wanted`: {point id: its entry to be, or None (not known)} -> a `Marked` (no undo pushed)."""
    result = Marked()
    with _LOCK:
        data, why = read(language)
        if data is None:
            result.error = why
            return result, {}
        points = dict(data["points"])
        before = {}
        for pid, entry in wanted.items():
            was = points.get(pid)
            if (was is None) == (entry is None):
                continue
            before[pid] = was
            if entry is None:
                del points[pid]
            else:
                points[pid] = entry
            result.done.append((pid, was is not None, entry is not None))
        if not result.done:
            return result, {}
        data = dict(data, version=VERSION, points=points)
        if not _write(language, data, result):
            result.done = []
            return result, {}
    return result, before


def apply(language, ids, known=True):
    """Each point of `ids` marked known (`known=False`: unmarked) -> a `Marked`, its write on the undo stack."""
    at = time.strftime("%Y-%m-%dT%H:%M:%S")
    wanted = {str(pid): ({"at": at} if known else None) for pid in ids if str(pid or "").strip()}
    result, before = _change(language, wanted)
    if result.done and result.error is None:
        with _LOCK:
            stack = _UNDO.setdefault(language, [])
            result.undo_id = next(_IDS)
            stack.append((result.undo_id, before))
            del stack[:-UNDO_DEPTH]
    return result


def undo(language, undo_id=None):
    """The write `undo_id` of `language` (else its last) put back — its points as they were before it — and taken off
    the stack; nothing to undo: an empty `done`. A failed undo stays on the stack."""
    with _LOCK:
        stack = _UNDO.get(language) or []
        at = len(stack) - 1 if undo_id is None else next(
            (i for i, (uid, _b) in enumerate(stack) if uid == undo_id), None)
        entry = stack.pop(at) if at is not None and 0 <= at < len(stack) else None
    if entry is None:
        return Marked()
    result, _before = _change(language, entry[1])
    if result.error is not None:
        with _LOCK:
            _UNDO.setdefault(language, []).append(entry)
    return result


def can_undo(language):
    with _LOCK:
        return bool(_UNDO.get(language))
