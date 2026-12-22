"""The packs a phone can fetch: `User Files/<lang>/practice/packs/*.piyo` (piyo-pack/0,
`mobile/piyo-android/docs/formats.md`), made by `prepare` or put there by hand. A pack is named by the id inside it,
never by a path the phone sends, and only one this list holds is handed out. Reads only: nothing is written here.

`tests/test_piyo_phone_packs.py`.
"""
import hashlib
import json
import logging
import os
import re
import zipfile
import zlib
from datetime import date, timedelta

from app import practice_rounds

FORMAT = "piyo-pack/0"
FOLDER = "packs"
SUFFIX = ".piyo"
LANGUAGES = ("ja", "zh")
JSON_MOST = 2 * 1024 * 1024         # the phone's own caps (formats.md)
PACK_MOST = 300 * 1024 * 1024
KEPT_DAYS = 7                       # as the phone keeps one it has played (PackStore.prune)
PACK_ID = re.compile(r"[A-Za-z0-9_-]{1,80}\Z")

log = logging.getLogger(__name__)
_READ = {}                          # path -> ((mtime, size), its line in the list, or None for a broken one)


def folder(language):
    return os.path.join(practice_rounds.folder(language), FOLDER)


def listing():
    """Every pack there is, the newest file first -> [{"id"[, "date"], "size", "sha256"}]."""
    return [line for line, _path in _packs()]


def path_of(pack_id):
    """The file of the pack listed as `pack_id`, else None."""
    return next((path for line, path in _packs() if line["id"] == pack_id), None)


def fetchable(today):
    """`listing` without the packs dated over KEPT_DAYS before `today` (a date): a phone removes those once they are
    played, and would fetch them again at every sync."""
    oldest = (today - timedelta(days=KEPT_DAYS)).isoformat()
    return [line for line in listing() if line.get("date", oldest) >= oldest]


def dated(today):
    """The packs of the days from `today` (a date) on, one a day (the newest), the soonest first -> [(day, line, path)]."""
    found = {}
    for line, path in _packs():
        if line.get("date", "") >= today.isoformat():
            found.setdefault(line["date"], (line["date"], line, path))
    return [found[day] for day in sorted(found)]


def words_of(path):
    """The new words the pack at `path` was made for, each once. Every one is in its cloze and in its dictation rounds
    (`rules.asked`); a word only one of the two has came from Claude Code."""
    of = {kind: list(dict.fromkeys(item["word"].strip() for r in _rounds(path) if r.get("kind") == kind
                                   for item in (r["items"] if isinstance(r.get("items"), list) else ())
                                   if isinstance(item, dict) and isinstance(item.get("word"), str)))
          for kind in ("cloze", "dictation")}
    return [w for w in of["cloze"] if w in of["dictation"]] if all(of.values()) else of["cloze"] or of["dictation"]


def reviews_from(day, but=()):
    """The ids of the reviews in the packs dated `day` (YYYY-MM-DD) or later, but not on the dates `but`."""
    found = set()
    for line, path in _packs():
        if line.get("date", "") >= day and line["date"] not in but:
            for r in _rounds(path):
                for item in r["items"] if isinstance(r.get("items"), list) else ():
                    if isinstance(item, dict) and isinstance(item.get("review"), str):
                        found.add(item["review"])
    return found


def round_of(pack_id, round_id):
    """The round `round_id` as the pack `pack_id` has it, or None: no such pack here any more, or no such round."""
    path = path_of(pack_id)
    return next((r for r in _rounds(path) if r.get("round_id") == round_id), None) if path else None


def _rounds(path):
    """The rounds in the pack at `path`; none when it can't be read."""
    try:
        with zipfile.ZipFile(path) as z:
            rounds = json.loads(z.read("pack.json").decode("utf-8")).get("rounds")
    except (OSError, ValueError, KeyError, AttributeError, zipfile.BadZipFile, zlib.error):
        return []
    return [r for r in rounds if isinstance(r, dict)] if isinstance(rounds, list) else []


def _packs():
    found = []
    for language in LANGUAGES:
        try:
            entries = [e for e in os.scandir(folder(language)) if e.name.lower().endswith(SUFFIX) and e.is_file()]
        except OSError:
            continue
        for entry in entries:
            try:
                stat = os.stat(entry.path)
                found.append((stat.st_mtime_ns, stat.st_size, entry.path))
            except OSError:
                continue
    out, seen = [], set()
    for mtime, size, path in sorted(found, reverse=True):
        kept = _READ.get(path)
        if kept is None or kept[0] != (mtime, size):    # (the fingerprint of a large pack isn't worked out twice)
            kept = _READ[path] = ((mtime, size), _read(path, size))
        line = kept[1]
        if line is not None and line["id"] not in seen:
            seen.add(line["id"])
            out.append((line, path))
    return out


def _read(path, size):
    """One pack's line in the list, or None when it isn't a pack (logged, never raised)."""
    try:
        if size > PACK_MOST:
            raise ValueError("it is too large")
        with zipfile.ZipFile(path) as z, z.open("pack.json") as f:
            body = f.read(JSON_MOST + 1)
        if len(body) > JSON_MOST:
            raise ValueError("its pack.json is too large")
        data = json.loads(body.decode("utf-8"))
        if not isinstance(data, dict) or data.get("format") != FORMAT or data.get("language") not in LANGUAGES:
            raise ValueError(f"it isn't a {FORMAT} pack")
        if not isinstance(data.get("id"), str) or not PACK_ID.match(data["id"]):
            raise ValueError("its id isn't one")
        digest = hashlib.sha256()
        with open(path, "rb") as f:
            for part in iter(lambda: f.read(1024 * 1024), b""):
                digest.update(part)
    except (OSError, ValueError, KeyError, RuntimeError, NotImplementedError, EOFError, zipfile.BadZipFile,
            zlib.error) as e:
        log.warning("the pack %s was passed over: %s", os.path.basename(path), e)
        return None
    line = {"id": data["id"], "size": size, "sha256": digest.hexdigest()}
    try:
        line["date"] = date.fromisoformat(data["date"]).isoformat()
    except (KeyError, TypeError, ValueError):           # no day, or one that isn't: a pack for any day
        pass
    return line
