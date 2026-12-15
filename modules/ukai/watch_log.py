# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's watch-time log (UKAI-YT-AUTO-3; Sonic, 2026-12-15: keep track of what he watches and for how long, for an
immersion time later — nothing shown yet). Ukai reports each watch session of a video in the library's language
(Japanese now: YouTube's audio by its Y1 rule, Netflix / Disney+ by Japanese subtitles or audio) once it ends; this
keeps them, locally only.

**Where, and what one record holds.** One small SQLite file per language beside that language's library store in the
local data folder (`path`: `watch_time_<lang>_<install key>.db`, never in User Files, never in the data folder), one
row per session: its `content_key` (`<site>:<video>`, the store's own pairing key, so a video in the library joins its
item: `pairings.content_key`), `started_ms` (the session's start, Ukai's clock), `seconds` (watched: playing, not an
ad, heard) and `received_at`. Kept whether or not the video is in the library and whatever *Add YouTube videos I open*
says, as long as Ukai is paired (the route is paired). Never sent anywhere, never in Send report (its zip takes only
named files and the logs folder: `report.plan`), never read at the start or at a Generate.

**Cheap and bounded.** One report = one transaction of at most MAX_SESSIONS upserts on the table's primary key (a
report sent again — its answer lost — rewrites the same rows: never a second count); nothing else is read or written.

- `route(languages)` -> `POST /v1/watch-log`'s function: {"schema": 1, "sessions": [{"site", "video", "language",
  "start", "seconds"}]} -> {"kept": n}. A session of a language with no library here is let go (not counted in
  `kept`); a body the contract doesn't take: 400 (Ukai lets it go); the file busy: 503 (Ukai sends it again later).
- `total(language, since_ms=None)` -> (seconds, sessions): the one read, for a later immersion-time page.
"""
import os
import re
import sqlite3
import threading
import time

SCHEMA = 1
MAX_BODY = 32 * 1024
MAX_SESSIONS = 100
MAX_SECONDS = 24 * 3600                 # one session: at most a day
EARLIEST_MS = 1577836800000             # 2020-01-01: a start before is a broken clock
SITES = {"youtube": re.compile(r"[A-Za-z0-9_-]{11}"), "netflix": re.compile(r"[0-9]{1,20}"),
         "disneyplus": re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)}
LANGUAGES = ("ja", "zh")
TABLE = ("CREATE TABLE IF NOT EXISTS sessions (content_key TEXT NOT NULL, started_ms INTEGER NOT NULL, "
         "seconds REAL NOT NULL, received_at INTEGER NOT NULL, PRIMARY KEY (content_key, started_ms)) WITHOUT ROWID")
_ONE = threading.Lock()                 # one writer at a time (the door's threads)


class Bad(ValueError):
    """A body the contract doesn't take: `why` in plain words (the 400's)."""


def path(language):
    """The log's file for `language`: beside its library store (`library_store.library_db_path`'s folder, the local data
    folder; a test's own root under SURASURA_TEST_ROOT)."""
    from app import library_store
    from app.path_utils import get_data_path
    data_dir = get_data_path(language)
    return os.path.join(os.path.dirname(library_store.library_db_path(language, data_dir)),
                        f"watch_time_{language}_{library_store.library_key(data_dir)}.db")


def sessions(body, now_ms=None):
    """The report's body -> [(language, content_key, started_ms, seconds)]. Raises Bad."""
    got = body.get("sessions") if body.get("schema") == SCHEMA else None
    if not isinstance(got, list) or not 1 <= len(got) <= MAX_SESSIONS:
        raise Bad(f"sessions must be 1 to {MAX_SESSIONS} sessions")
    now_ms = time.time() * 1000 if now_ms is None else now_ms
    out = []
    for s in got:
        if not isinstance(s, dict):
            raise Bad("each session must be an object")
        site, video, language = s.get("site"), s.get("video"), s.get("language")
        start, seconds = s.get("start"), s.get("seconds")
        if site not in SITES or not isinstance(video, str) or not SITES[site].fullmatch(video) or \
                not video.isascii():
            raise Bad("each session's video must be a site's video id")
        if language not in LANGUAGES:
            raise Bad("each session's language must be ja or zh")
        if isinstance(start, bool) or not isinstance(start, int) or not EARLIEST_MS <= start <= now_ms + 86400000:
            raise Bad("each session's start must be its time in milliseconds")
        if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 0 < seconds <= MAX_SECONDS:
            raise Bad("each session's seconds must be the seconds watched")
        out.append((language, f"{site}:{video}", start, round(float(seconds), 1)))
    return out


def keep(rows, languages):
    """The sessions of a language with a library here (`languages`) into its log: one transaction per language, an
    upsert per session -> how many were kept."""
    kept = 0
    by = {}
    for language, key, start, seconds in rows:
        if language in languages:
            by.setdefault(language, []).append((key, start, seconds))
    now = int(time.time())
    with _ONE:
        for language, got in by.items():
            conn = sqlite3.connect(path(language), timeout=5)
            try:
                with conn:
                    conn.execute(TABLE)
                    conn.executemany("INSERT OR REPLACE INTO sessions (content_key, started_ms, seconds, received_at) "
                                     "VALUES (?, ?, ?, ?)", [(k, s, sec, now) for k, s, sec in got])
            finally:
                conn.close()
            kept += len(got)
    return kept


def total(language, since_ms=None):
    """(seconds, sessions) logged for `language`, all or since `since_ms`; (0.0, 0) with no log yet."""
    file = path(language)
    if not os.path.isfile(file):
        return 0.0, 0
    conn = sqlite3.connect(f"file:{file}?mode=ro", uri=True, timeout=5)
    try:
        got = conn.execute("SELECT COALESCE(SUM(seconds), 0), COUNT(*) FROM sessions WHERE started_ms >= ?",
                           (since_ms or 0,)).fetchone()
    finally:
        conn.close()
    return float(got[0]), int(got[1])


def route(languages):
    """`POST /v1/watch-log`'s function for the door's Ukai class (paired: the door has checked the Origin and the
    token). `languages()` -> the languages with a library here (`modules.ukai.libraries`)."""
    from app import door, library_store

    def watch_log(call):
        try:
            rows = sessions(call.json(limit=MAX_BODY))
        except Bad as e:
            raise door.RouteError(str(e), "body", 400) from None
        try:
            return {"kept": keep(rows, set(languages()))}
        except (sqlite3.Error, OSError, library_store.StoreRefused):
            raise door.RouteError("Surasura is busy: try again later", "busy", 503) from None
    return watch_log
