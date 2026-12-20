# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's YouTube links (Ukai SPEC §6 U-S3; its CONTRACT.md v3, `POST /v1/youtube`): Mattias's #474 v3 route (its
`online_receiver.youtube_links` and the window's `youtube_refused` / `LinkRuns` / `BarLines` / `_youtube_links`, by
mattias), moved onto the one door as a paired route of Ukai's class.

YouTube needs no recording: Ukai only hands over the links the learner's browser is on, and Surasura's own transcript
downloader runs them as if they were pasted in its window (`modules.youtube_downloader.fetch_links`: one yt-dlp run at
a time, its bot check's hold); the transcripts come into New arrivals as the downloader's own do
(`windows.youtube_arrivals`). Only while the downloader is here, on (`enable_youtube_transcripts`) and its risk tick
given (`youtube_risk_acknowledged`): never past the tick (409 with which).

- `route(writer, settings, start)` -> the route's function, on the door's thread: the links checked (`links`, 400),
  the downloader's switch and tick (`refused`, 409), a library open (503 *busy*), the same links not already running
  (`LinkRuns`, 409), then `start(urls, release)` hands them to the window's thread and the answer is
  {"queued": n}. Nothing here touches a widget.
- `qt_youtube.run(shell, urls, release)` (the window's thread) -> the downloader's run, its lines in the bar (`BarLines`);
  `release()` once it ends, so the links can be sent again.

**Ukai's automatic add (UKAI-YT-AUTO; Sonic's Y1–Y6, 2026-12-15).** With *Add YouTube videos I open* on (Ukai's own
box, or Surasura's say through `hello`), Ukai sends the video a tab opens — only one whose audio YouTube's own page
data says is Japanese (Y1) — as this same route with `"auto": true`: one watch link, the same switch and risk tick
(never past them), the same downloader run (no video downloaded, Y3). Its records carry `AUTO_ADDED`
(`added_by: "ukai"`: who added it, the store's provenance — never a tier, never a new producer); each new item's
`changed_in` as it landed is kept here (`LANDED`, this process only). A video in Removed is never added again by
itself (`removed`): {"queued": 0, "removed": true}; his own Send still runs it.

**Removed comes back when he watches it** (UKAI-YT-AUTO-3; Sonic, 2026-12-15: he may not have had time, or wanted to
recheck its figures). Opening a video in Removed never removes it again and never hides it: Ukai still follows it
(its line says *Removed*) and reports his watch when he leaves; watched past the short-watch minutes (or to its end),
the store's own Put back brings it back (`watched_route`, `back_minutes`). The same for a video he removed himself
(the lead's PROVISIONAL lean): only a real watch, never an open. A video whose file was purged is in no Removed: it
is added again as any new one.
- `watched_route(writer, settings, runs)` -> `POST /v1/youtube/watched` (`{"schema": 1, "video", "seconds",
  "ended"}`): Ukai's one report when he leaves a video it added by itself. The short-watch rule (Y4, `short_watch`):
  watched less than `ukai_short_watch_minutes` (2; 0 = never) → the store's own Remove (to Removed: Put back, Undo).
  Never a video he added himself, nor one he acted on since (`Store.acted_on`, asked again when the Remove runs:
  moved, ordered or grouped — its `changed_in` is no longer the one it landed with, Undo's own rule; pinned, watched,
  mined or *Mine them too*, pre-studied, linked to cards or a video, placed by him), nor one watched to the
  end. Its "removed": true is the Remove queued (the writer's own check may still keep it).
  `ended` is Y5's hook (watched to the end → Finished, FINISHED-VIDEOS): `FINISHED` is None until that lane builds it.
  A video in Removed watched past the minutes (or to its end) → Put back: {"removed": false, "put_back": true}.
"""
import json
import os
import sqlite3
import threading
import time
from urllib.parse import parse_qs, urlsplit

SCHEMA = 1
HOSTS = ("www.youtube.com", "youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be")
MAX_LINKS = 50
MAX_URL = 2048
MAX_BODY = 4 * 1024 * 1024              # the door's JSON cap (v11: one video's page captions beside its link — an
                                        # hour of machine captions is ~100 KB, 20,000 lines ~1.5 MB); links alone under 4 KB

# The 409's words, said in Ukai; the bar's lines (#474's; PROVISIONAL)
ABSENT = "This Surasura has no YouTube downloader."
OFF = "Surasura's YouTube downloader is off: turn on YouTube transcripts in Settings › Tools."
TICK = ("Surasura's YouTube downloader needs your OK first: open + Add → YouTube… in Surasura and tick "
        "“I understand the risks”.")
RISK_KEY = "youtube_risk_acknowledged"          # the downloader's own tick: one setting, also set from Ukai (v8)
# Ukai ⚙'s line under that tick, what the OK is for there (UKAI-FOLLOW, Sonic 2026-12-17: a line of its own — the
# tip's first line named bilibili.tv, which Ukai never sends; PROVISIONAL)
RISK_NOTE = "⏳ YouTube videos from Ukai wait for this tick"
RUNNING = "These links are being downloaded already: their transcripts come into New arrivals as they're read."
NO_LIBRARY = "No library is open in Surasura: send them again once one is."
STARTED = "YouTube links from Ukai: downloading their transcripts ({n} links)…"
PROGRESS = "YouTube from Ukai: {line}"
NONE_NEW = "YouTube links from Ukai: no new transcripts (they're in your library already)."
STARTED_AUTO = "鵜 Adding the YouTube video you opened…"            # UKAI-YT-AUTO (PROVISIONAL)

AUTO_ADDED = {"added_by": "ukai"}       # an automatic add's pairing records: who added it (the store's provenance)
SHORT_MINUTES = 2                       # Y4's default (settings.json `ukai_short_watch_minutes`; 0 = never)
MAX_REPORT = 4 * 1024
MAX_SECONDS = 7 * 24 * 3600             # a report's watched seconds: finite, 0 to a week
LANDED_KEPT = 500                       # the automatic adds remembered (this process): the oldest forgotten first
FINISHED = None                         # Y5's hook: `FINISHED(writer, item_id)` once FINISHED-VIDEOS builds it
# The short watch's answers (Ukai logs `why`; PROVISIONAL)
REMOVED_LABEL = "鵜 Watched less than {minutes} min: {title}"
KEPT_OFF = "the short-watch rule is off"
KEPT_LONG = "watched long enough"
KEPT_ENDED = "watched to the end"
KEPT_ABSENT = "not in the library"
KEPT_YOURS = "not added by Ukai by itself"
KEPT_ACTED = "you did something with it since"
KEPT_STUDIED = "you studied it with ▶"          # UKAI-WATCH-FIRST: studying is acting on it (v13's `studied`)
STILL_ADDING = "its transcript is still coming: send it again later"
KEPT_BRIEF = "in Removed: watched too briefly to bring back"
PUT_BACK_LABEL = "鵜 Watched {minutes} min or more: {title} put back"      # (PROVISIONAL)
AUTO_OFF = "Add YouTube videos I open is off in Surasura's Settings."             # (PROVISIONAL)
# YouTube's bot check holds every download (FIX-PKMRZK). Ukai never shows the hold's sentence (FRICTION-UKAI, Sonic
# 2026-12-19: "Remove. Worst case scenario you have an icon that shows it"): a link sent meanwhile is kept and goes by
# itself once it ends (`held.py`); Ukai's one ⏳ mark carries this tip, the bar's line the other (PROVISIONAL)
HELD_TIP = "YouTube says wait: in by itself after {when}"
HELD_BAR = "鵜 ⏳ YouTube says wait: Ukai's video comes in by itself after {when}"
# ↩ Put back from Ukai (UKAI-FOLLOW, contract 9; Sonic's yes 2026-12-17): the Put back's label in the bar and its Undo,
# and the 409's words for a video in no Removed (PROVISIONAL)
PUT_BACK_ASKED = "鵜 ↩ Put back from Ukai: {title}"
NOT_REMOVED = "This video isn't in Surasura's Removed any more."
NOT_JAPANESE = "Surasura's open library isn't Japanese: Ukai adds only Japanese videos."
LANDING_GRACE = 30.0                    # seconds after a run ends while its items may still be landing (`running`)


class Bad(ValueError):
    """A body the contract doesn't take: `why` in plain words (the 400's)."""


def links(body):
    """v3's body (the door's parsed JSON object) -> its links, each once, in order: 1 to MAX_LINKS https links on
    YouTube's own hosts (the host alone: no name, password or port before the path), each one printable line of at
    most MAX_URL characters (it goes to yt-dlp as it is). Raises Bad."""
    urls = body.get("urls") if body.get("schema") == SCHEMA else None
    if not isinstance(urls, list) or not 1 <= len(urls) <= MAX_LINKS:
        raise Bad(f"urls must be 1 to {MAX_LINKS} links")
    out = {}
    for url in urls:
        url = url.strip() if isinstance(url, str) else ""
        try:
            parts = urlsplit(url)
            host = parts.hostname or ""
        except ValueError:                      # (a broken address: "https://[")
            parts, host = None, ""
        if (parts is None or parts.scheme != "https" or host not in HOSTS or parts.netloc.lower() != host
                or len(url) > MAX_URL or not url.isprintable() or " " in url):     # (one line, no spaces)
            raise Bad("each link must be a YouTube https link")
        out[url] = None
    return list(out)


def watch_id(url):
    """The video id of a single video's link (`https://www.youtube.com/watch?v=<11>`, Ukai's own spelling), or None:
    an automatic add takes exactly one video, never a list or a playlist."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    if parts.hostname not in HOSTS[:3] or parts.path != "/watch":
        return None
    query = parse_qs(parts.query)
    ids = query.get("v") or []
    if len(ids) != 1 or "list" in query or len(ids[0]) != 11 or \
            not all(c.isascii() and (c.isalnum() or c in "-_") for c in ids[0]):
        return None
    return ids[0]


def video_of(body):
    """A body's `video`: a YouTube video's id (11 of A-Z a-z 0-9 - _), under schema 1. Raises Bad."""
    video = body.get("video")
    if body.get("schema") != SCHEMA or not isinstance(video, str) or len(video) != 11 or \
            not all(c.isascii() and (c.isalnum() or c in "-_") for c in video):
        raise Bad("video must be a YouTube video's id")
    return video


def report(body):
    """`POST /v1/youtube/watched`'s body -> (video, seconds, ended, studied). `studied` (v13, UKAI-WATCH-FIRST): he
    opened it with ▶ Study this now — studying is acting on it, the short watch keeps it. Raises Bad."""
    video, seconds, ended = video_of(body), body.get("seconds"), body.get("ended", False)
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)) or not 0 <= seconds <= MAX_SECONDS:
        raise Bad("seconds must be the seconds watched")
    if not isinstance(ended, bool):
        raise Bad("ended must be true or false")
    studied = body.get("studied", False)
    if not isinstance(studied, bool):
        raise Bad("studied must be true or false")
    return video, float(seconds), ended, studied


def minutes_of(values):
    """Y4's threshold from the settings: a number 0–60 (0 = never), else the default."""
    got = values.get("ukai_short_watch_minutes", SHORT_MINUTES)
    if isinstance(got, bool) or not isinstance(got, (int, float)) or not 0 <= got <= 60:
        return SHORT_MINUTES
    return got


PUTTING = {}                            # (data folder, trash id) whose Put back this process queued (`watched_route`), 500 kept
_PUTTING_LOCK = threading.Lock()


def claim_put_back(key):
    """Whether this report may queue the Put back of `key` (data folder, trash id): False when one is already queued
    (a report sent again before the writer took the first: never a second Put back of the same row, which the store
    refuses as a change)."""
    with _PUTTING_LOCK:
        if key in PUTTING:
            return False
        PUTTING[key] = True
        while len(PUTTING) > 500:
            PUTTING.pop(next(iter(PUTTING)))
        return True


def back_minutes(minutes):
    """The watch that brings a video in Removed back: the same minutes as the short watch's; with that rule off (0) the
    default's, so an open alone never does (PROVISIONAL)."""
    return minutes if minutes > 0 else SHORT_MINUTES


class Landed:
    """The items Ukai's automatic adds made in this process: (language, video) -> (item id, `changed_in` as it
    landed). Filled on the writer's thread (`Writer.register(landed=)`), read on the door's. A restart forgets them:
    such a video is then kept (never removed on a guess)."""

    def __init__(self, kept=LANDED_KEPT):
        self._lock = threading.Lock()
        self._items = {}
        self.kept = kept

    def told(self, language):
        """-> the writer's `landed(record, item_id, changed_in)` for `language`'s library: only an automatic add's
        record (`AUTO_ADDED`) with its video's id is kept."""
        def landed(record, item_id, changed_in):
            if not isinstance(record, dict):
                return
            video = record.get("video_id")
            if record.get("added_by") != AUTO_ADDED["added_by"] or not isinstance(video, str):
                return
            with self._lock:
                self._items.pop((language, video), None)
                self._items[(language, video)] = (item_id, changed_in)
                while len(self._items) > self.kept:
                    del self._items[next(iter(self._items))]
        return landed

    def get(self, language, video):
        with self._lock:
            return self._items.get((language, video))

    def forget(self, language, video):
        with self._lock:
            self._items.pop((language, video), None)


LANDED = Landed()


def short_watch(store, language, video, seconds, ended, minutes, landed):
    """Y4: (item id, title, `changed_in` it landed with) when `language`'s video `video`, watched `seconds`, goes to
    Removed — else (None, why).
    Removed only when: the rule is on (`minutes` > 0), not watched to the end, watched less than `minutes`, its item
    one Ukai's automatic add made (its record's `added_by`, and seen landing in this process) and untouched since
    (`Store.acted_on`: its `changed_in` still the one it landed with, nothing of his on it — a pin, a watch mark,
    mining, *Mine them too*, pre-study, an Anki link or cards, a *Link…*, a placement he made). The Remove asks it
    again on the writer's thread (`untouched`), a replay's too: a change he queued just before still wins."""
    if ended:
        return None, KEPT_ENDED
    if minutes <= 0:
        return None, KEPT_OFF
    if seconds >= minutes * 60:
        return None, KEPT_LONG
    key = f"youtube:{video}"
    with store._reading():
        found = store.conn.execute("SELECT item_id, pairing FROM pairings WHERE content_key = ?", (key,)).fetchone()
        row = store.item(found[0]) if found is not None and found[0] is not None else None
        if row is None:
            return None, KEPT_ABSENT
        try:
            record = json.loads(found[1])
        except ValueError:
            record = {}
        seen = landed.get(language, video)
        if not isinstance(record, dict) or record.get("added_by") != AUTO_ADDED["added_by"] or seen is None or \
                seen[0] != row["id"]:
            return None, KEPT_YOURS
        if store.acted_on(row["id"], seen[1], key):
            return None, KEPT_ACTED
    return (row["id"], row["title"] or video, seen[1]), None


def removed(held, video, unless_here=False):
    """`video`'s entry in `held`'s library's Removed (`stats.removed_of`: taken out by his Remove or the short watch,
    not put back, its file still able to come back), or None — an automatic add never runs the downloader for it: Ukai
    follows it instead, and a real watch puts it back (`watched_route`). `unless_here`: None too while the video is in
    the library again (downloaded since under a new name: the stats' own rule, never put back beside itself). Read on
    this thread (a handle of its own, closed after). Raises door.RouteError 503 *busy* when the store can't be read
    now."""
    from app import door
    from modules.ukai import stats
    if getattr(held.opener, "data_dir", None) is None:
        raise door.RouteError(NO_LIBRARY, "busy", 503)
    store = held.opener.handle()
    try:
        if store is None:
            raise door.RouteError(NO_LIBRARY, "busy", 503)
        if unless_here and (store.paired_item(f"youtube:{video}") is not None
                            or stats.item_of(store, "youtube", video) is not None):
            return None
        return stats.removed_of(store, "youtube", video)
    except sqlite3.Error:
        raise door.RouteError("Surasura is busy: try again later", "busy", 503) from None
    finally:
        held.opener.close()


def _downloader_here():
    import importlib.util
    try:
        return importlib.util.find_spec("modules.youtube_downloader") is not None
    except (ImportError, ValueError):
        return False


def hold_words():
    """While YouTube's bot check holds every YouTube download (the downloader's own record, `app.youtube_hold`): its
    sentence, with when it ends; else None (a record that can't be read is no hold, as there). Never Ukai's to show
    (`hold_mark`): the window's own lines and the hearing's check read it."""
    try:
        from app import youtube_hold
        until = youtube_hold.held()
        return None if until is None else youtube_hold.words(until)
    except Exception:
        return None


def hold_mark():
    """While the hold runs: {"until": its end (epoch seconds), "tip": HELD_TIP} — Ukai's one small ⏳ mark — else None."""
    try:
        from app import youtube_hold
        until = youtube_hold.held()
        return None if until is None else {"until": until, "tip": HELD_TIP.format(when=youtube_hold._at(until))}
    except Exception:
        return None


def refused(values, hold=True):
    """Why the links aren't taken (the 409's words), or None: the downloader is here, on, its risk tick given and no
    bot-check hold running (`hold_words`; `hold=False` leaves the hold to the caller: Ukai's links are kept through
    it, `held.py`) — never past the tick. A downloader whose own words can't load (`risk_words`) reads as absent
    too: Ukai can't show its tick, nor take it back, so it takes no links on it (UKAI-TIDY gates, R14)."""
    if not _downloader_here() or risk_words() is None:
        return ABSENT
    if not values.get("enable_youtube_transcripts"):
        return OFF
    if values.get("youtube_risk_acknowledged") is not True:
        return TICK
    return hold_words() if hold else None


class LinkRuns:
    """The links being downloaded now: a link sent again while its run goes on starts no second yt-dlp run (`claim`
    False: the 409's *already*). Any thread."""

    def __init__(self):
        self._lock = threading.Lock()
        self._running = set()
        self._ended = {}                        # url -> when its run ended (monotonic)

    def claim(self, urls):
        """True, and the links held till `release`, when none of them is running; else False (nothing held)."""
        urls = set(urls)
        with self._lock:
            if self._running & urls:
                return False
            self._running |= urls
            return True

    def release(self, urls):
        with self._lock:
            self._running -= set(urls)
            now = time.monotonic()
            for url in urls:
                self._ended[url] = now
            for url in [u for u, at in self._ended.items() if now - at > LANDING_GRACE]:
                del self._ended[url]

    def running(self, video):
        """Whether a link of that video is being downloaded now, or its run ended under LANDING_GRACE ago (its item may
        still be on its way to the writer): an automatic add whose transcript is still coming."""
        now = time.monotonic()
        with self._lock:
            return any(watch_id(url) == video for url in self._running) or \
                any(watch_id(url) == video and now - at < LANDING_GRACE for url, at in self._ended.items())


class BarLines:
    """A run's progress lines in the window's bar, one at most every `every` seconds (yt-dlp says one a video and
    more): `bar(line)` -> whether it was said."""

    def __init__(self, say, every=2.0, clock=time.monotonic):
        self.say, self.every, self.clock, self._last = say, every, clock, None

    def __call__(self, line):
        now = self.clock()
        if not line or (self._last is not None and now - self._last < self.every):
            return False
        self._last = now
        self.say(PROGRESS.format(line=line))
        return True


def route(writer, settings, start, runs=None, kept=None):
    """`POST /v1/youtube`'s function for the door's Ukai class (paired: the door has checked the Origin and the
    token). `writer()` -> the open library's writer or None; `settings()` -> the settings as the window holds them
    (a dict; `routes`' `values`: {} when they can't be read);
    `start(urls, release)` (any thread) hands the links to the window's thread, or None: no window to run them —
    `start(urls, release, True)` for Ukai's automatic add (`"auto": true`: one video's watch link, else 400).
    `runs`: the links running (`LinkRuns`, shared with `watched_route`). An automatic add of a video in Removed
    (`removed`) runs nothing: {"queued": 0, "removed": true}. While YouTube's bot-check hold runs (and no page
    captions came), the links are kept (`kept`: `held.Held`, the window's by default) and go by themselves once it
    ends: {"queued": n, "held": true} (FRICTION-UKAI) — the same checks then (`again`), one run. **Captions always win
    over a kept link** (UKAI-STALE): a held video's page captions are taken as any captions are (no download) and its
    kept links dropped, as it was kept (`held.Held.auto_of`: his Send stays his, Ukai's add stays Ukai's); a link with
    no captions in the hold for a video in already or landing now is {"queued": 0, "in": true}, never kept; a kept link
    whose video came in meanwhile is dropped at the hold's end, never run."""
    from app import door
    from modules.ukai import captions as page, held as holding
    runs = LinkRuns() if runs is None else runs
    kept = holding.default() if kept is None else kept

    def refusal(values, auto, caps):
        """Why the links aren't taken, or None. Page captions (v11) make no YouTube call: no risk tick, no hold. The
        hold is no refusal: the links are kept for its end (`go`)."""
        why = ABSENT if start is None else refused(values, hold=False)
        if why == TICK and caps is not None:
            why = None
        if not why and auto and values.get("ukai_youtube_add") == "off":   # his Off here holds, whatever Ukai heard
            why = AUTO_OFF
        if why:                                     # (`risk`: the tick alone is missing — a v8 Ukai offers it in place)
            raise door.RouteError(why, "risk" if why == TICK else "refused", 409)

    def go(urls, auto, video, caps, values, held):
        """The links taken by the open library `held` (its checks past the settings') -> the route's answer."""
        if auto and held.language != "ja":         # Y1: Japanese audio, into a Japanese library only
            raise door.RouteError(NOT_JAPANESE, "refused", 409)
        if auto and removed(held, video):           # taken out: back only by a real watch (`watched_route`)
            return {"queued": 0, "removed": True}
        if caps is not None and present(held, video, caps):     # in already (or waiting to be heard): nothing written
            return {"queued": 0, "added": 0, "in": True}
        if caps is None and hold_words() is not None:   # the bot-check hold: kept, and run by itself once it ends
            if video is not None and came_in(runs, held, video):     # in by its captions (UKAI-STALE): never kept
                return {"queued": 0, "in": True}
            if not kept.keep(urls, auto, held.language):
                raise door.RouteError("Surasura is busy: try again later", "busy", 503)
            kept.arm()
            _note(f"youtube {video or 'links'}: kept for the hold's end")
            return {"queued": len(urls), "held": True}
        if not runs.claim(urls):                    # sent again while it runs: no second yt-dlp run
            raise door.RouteError(RUNNING, "refused", 409)
        try:
            if caps is not None:
                caps["hear"] = caps["asr"] and hears(values)
                start(urls, lambda: runs.release(urls), auto, caps)
            elif auto:
                start(urls, lambda: runs.release(urls), True)
            else:
                start(urls, lambda: runs.release(urls))
        except BaseException:
            runs.release(urls)
            raise
        if caps is not None and not kept.drop(video, held.language):     # (its kept links: the captions won)
            _note(f"youtube {video}: in by its captions, its kept link not dropped (the hold's end drops it)")
        if caps is not None:                        # (`queued` too: an add is an add, whichever way it comes)
            return dict({"queued": 1, "added": 0 if caps["hear"] else 1, "from": "captions", "asr": caps["asr"]},
                        **({"hear": True} if caps["hear"] else {}))
        return {"queued": len(urls)}

    def again():
        """The hold has ended (`held.Held.fire`): each kept link of the open library's language through the same
        checks, once — one refused now (the switch turned off, in Removed, running) is dropped, said in the log.
        -> False while links are still kept (no library or window yet, another language's library open)."""
        held = writer()
        if start is None or held is None:
            return False
        values = settings()
        for entry in kept.take(held.language):
            urls, auto = entry["urls"], entry.get("auto") is True
            video = watch_id(urls[0]) if len(urls) == 1 else None
            if video is not None and came_in(runs, held, video):
                _note(f"youtube {video}: kept through the hold, in by its captions meanwhile (not run)")
                continue
            try:
                refusal(values, auto, None)
                go(urls, auto, video, None, values, held)
            except door.RouteError as e:
                _note(f"youtube {','.join(urls)[:200]}: kept through the hold, not run ({e})")
            except Exception as e:                  # (never the timer's end: the rest still go)
                _note(f"youtube {','.join(urls)[:200]}: kept through the hold, not run ({e!r})")
        return not kept.kept()                      # (another language's links, or a take not written: looked at again)
    kept.go = again
    kept.arm()                                      # (links kept before a quit: their hold's end, armed again)

    def youtube(call):
        try:
            body = call.json(limit=MAX_BODY)
            urls = links(body)
            auto = body.get("auto") is True
            video = watch_id(urls[0]) if len(urls) == 1 else None
            if auto and video is None:
                raise Bad("an automatic add is one video's watch link")
            if body.get("captions") is not None and video is None:
                raise Bad("captions go with one video's watch link")
            caps = page.of(body, video)
        except Bad as e:
            raise door.RouteError(str(e), "body", 400) from None
        posted = auto
        if caps is not None:                        # a held video's captions: as it was kept (his Send stays his)
            was = kept.auto_of(video, caps["language"])
            auto = auto if was is None else was
        call.note = ("auto · " if auto else "") + ("captions · " if caps else "") + "videos " \
            + ",".join(watch_id(url) or "list" for url in urls[:5]) \
            + (f" +{len(urls) - 5}" if len(urls) > 5 else "")      # (the log line's: video ids only)
        values = {} if start is None else settings()
        refusal(values, auto, caps)
        held = writer()
        if held is None:
            raise door.RouteError(NO_LIBRARY, "busy", 503)
        if caps is not None and page.usable(caps, held.language):     # (not the video's text: today's route, said)
            _note(f"youtube {video}: its page captions not used ({page.usable(caps, held.language)})")
            caps = None
            auto = posted                           # (no captions taken: the post's own add, as before UKAI-STALE)
            refusal(values, auto, None)
        return go(urls, auto, video, caps, values, held)
    return youtube


def _note(line):
    """One line in the app's log, as the window's `applog` writes it (the door is no window: `path_utils` itself)."""
    try:
        from app import path_utils
        path_utils.write_app_log(f"window (ukai): {line}")
    except Exception:
        pass


def hears(values):
    """Whether a machine-captioned video from the page may go to hearing first (Michi-YT3's rule, its quick half:
    `youtube_hear_auto`, the risk tick, no hold — the sound fetch is a YouTube call). Anki Miner's own check
    (`hearing.Gate.wanted`, slow) is the window's run's, off the door's thread; any of these off: in at once with
    YouTube's captions (hearing's "every failure lets it in")."""
    try:
        from modules.youtube_downloader import hearing
    except Exception:
        return False
    return values.get(hearing.SETTING, True) is True and values.get(RISK_KEY) is True and hold_words() is None


def came_in(runs, held, video):
    """Whether `video` is in `held`'s library or landing now (`runs`: its run, or its grace after) — a link of it in
    YouTube's hold is then never kept, nor run at the hold's end (UKAI-STALE). A store that can't be read: not (kept,
    as before: the hold's end looks again)."""
    try:
        return runs.running(video) or present(held, video)
    except Exception:                               # (busy, or no store to ask: can't tell — kept, never lost)
        return False


def present(held, video, caps=None):
    """Whether `video` is in `held`'s library already — its item (`stats.item_of`: its file's `[<id>]`, wherever it
    was moved), its file where the captions would be written (`caps`), or waiting to be heard (`hearing.waiting_ids`):
    page captions write nothing then, and a link in the hold is not kept. Never a link kept through the hold
    (`held.json`: not in yet). Raises door.RouteError 503 *busy* when the store can't be read now."""
    from app import door
    from modules.ukai import captions as page, stats
    data_dir = getattr(held.opener, "data_dir", None)
    if data_dir is None:
        raise door.RouteError(NO_LIBRARY, "busy", 503)
    if caps is not None and os.path.exists(page.place(data_dir, caps)):
        return True
    try:
        from modules.youtube_downloader import hearing
        if video in hearing.waiting_ids(held.language):
            return True
    except Exception:
        pass
    store = held.opener.handle()
    try:
        if store is None:
            raise door.RouteError(NO_LIBRARY, "busy", 503)
        if stats.item_of(store, "youtube", video) is not None:
            return True
    except sqlite3.Error:
        raise door.RouteError("Surasura is busy: try again later", "busy", 503) from None
    finally:
        held.opener.close()
    return False


def risk_words():
    """(label, tip): the downloader's own risk tick words (`modules.youtube_downloader.risk_words`), sent to Ukai with
    each answer, so both sides say the same; None without the downloader."""
    try:
        from modules.youtube_downloader import risk_words as words
        return words()
    except Exception:
        return None


def risk_routes(settings, change):
    """`GET` and `POST /v1/youtube/risk` (paired; UKAI-TIDY, CONTRACT.md v8) -> (get, post): the downloader's risk
    tick, Surasura's one setting (`youtube_risk_acknowledged`), read and set from Ukai — Ukai keeps no copy. Each
    answers {"ticked", "words", "tip", "note", "why", "hold"}: the tick, the downloader's own words for it (`risk_words`:
    one source; `note`, Ukai ⚙'s line of what it lets through: `RISK_NOTE`),
    and why Surasura would still refuse YouTube links (`refused`'s words; None when it would take them: Ukai offers
    *Send* only then) — never the bot-check hold, whose links are kept (`held.py`): `hold` is its ⏳ mark
    (`hold_mark`, FRICTION-UKAI) or None. The POST's body {"schema": 1, "ticked": true|false} sets it as the downloader's window does,
    compared and queued in one step (`change`: `SettingsService.set_if`). 409 without the downloader; 400 a body it
    can't take; 503 no window to keep it."""
    from app import door

    def answer(held):
        words = risk_words()
        if words is None:
            raise door.RouteError(ABSENT, "refused", 409)
        return {"ticked": held.get(RISK_KEY) is True, "words": words[0], "tip": words[1], "note": RISK_NOTE,
                "why": refused(held, hold=False), "hold": hold_mark()}     # (the hold: a ⏳ mark, never a refusal)

    def get(_call):
        return answer(settings())

    def post(call):
        body = call.json()
        ticked = body.get("ticked") if body.get("schema") == SCHEMA else None
        if not isinstance(ticked, bool):
            raise door.RouteError('the body must be {"schema": 1, "ticked": true|false}', "body", 400)
        if risk_words() is None:
            raise door.RouteError(ABSENT, "refused", 409)
        if change is None:
            raise door.RouteError("Surasura can't keep settings now: try again later", "busy", 503)
        seen = {}

        def decide(held):
            seen["held"] = held
            return {} if (held.get(RISK_KEY) is True) == ticked else {RISK_KEY: ticked}
        changes = change(decide)
        return answer(dict(seen["held"], **changes))
    return get, post


def watched_route(writer, settings, runs, landed=None):
    """`POST /v1/youtube/watched`'s function (paired): Ukai's one report for a video it added by itself (or one in
    Removed it followed), when he left it -> {"removed": bool, "why": None | the reason it stays}, and "put_back": true
    when a video in Removed came back (watched `back_minutes` or to its end: the writer's own Put back, queued, its
    Undo sends it back). The short-watch rule (`short_watch`) on the open
    library's store, read on this thread (a handle of its own, closed after); the removal is the writer's own Remove
    (queued: to Removed, undoable). 400 a body the contract doesn't take; 503 *busy* (Ukai sends it again later) with
    no library open, the store busy, or that video's transcript still coming. `landed`: the automatic adds seen
    landing (None: `LANDED`, the window's)."""
    from app import door
    from modules.ukai import stats
    landed = LANDED if landed is None else landed

    def watched(call):
        try:
            video, seconds, ended, studied = report(call.json(limit=MAX_REPORT))
        except Bad as e:
            raise door.RouteError(str(e), "body", 400) from None
        held = writer()
        if held is None or getattr(held.opener, "data_dir", None) is None:
            raise door.RouteError(NO_LIBRARY, "busy", 503)
        if runs.running(video):                     # (added a moment ago: its item not in yet)
            raise door.RouteError(STILL_ADDING, "busy", 503)
        minutes = minutes_of(settings())
        back = None
        store = held.opener.handle()
        try:
            if store is None:
                raise door.RouteError(NO_LIBRARY, "busy", 503)
            gone, why = short_watch(store, held.language, video, seconds, ended, minutes, landed)
            if gone and studied:                    # (▶ Study this now is acting on it: never the short watch's)
                gone, why = None, KEPT_STUDIED
            item = gone[0] if gone else None
            if item is None and store.paired_item(f"youtube:{video}") is None and \
                    stats.item_of(store, "youtube", video) is None:     # in Removed? a real watch brings it back
                back = stats.removed_of(store, "youtube", video)
                if back is not None and not ended and seconds < back_minutes(minutes) * 60:
                    back, why = None, KEPT_BRIEF
            if ended and FINISHED is not None and why == KEPT_ENDED:    # Y5's hook (FINISHED-VIDEOS)
                found = store.paired_item(f"youtube:{video}")
                if found is not None:
                    FINISHED(held, found)
        except sqlite3.Error:
            raise door.RouteError("Surasura is busy: try again later", "busy", 503) from None
        finally:
            held.opener.close()                 # (this thread's handle: never kept between requests)
        if back is not None and not claim_put_back((held.opener.data_dir, back["trash_id"])):
            return {"removed": False, "put_back": True, "why": None}        # (its Put back already queued)
        if back is not None:
            words = f"{back_minutes(minutes):g}"
            if held.restore([back["trash_id"]], label=PUT_BACK_LABEL.format(minutes=words, title=back["title"])) is None:
                with _PUTTING_LOCK:
                    PUTTING.pop((held.opener.data_dir, back["trash_id"]), None)
                raise door.RouteError("Surasura's library is read-only now: try again later", "busy", 503)
            landed.forget(held.language, video)         # (back by his watch: never the short watch's again)
            return {"removed": False, "put_back": True, "why": None}
        if item is None:
            return {"removed": False, "why": why}
        minutes_words = f"{minutes:g}"
        # (queued: the writer asks `acted_on` again when its turn comes, so "removed" is the Remove queued — a change
        # he queued first still keeps it)
        if held.remove([item], label=REMOVED_LABEL.format(minutes=minutes_words, title=gone[1]),
                       untouched=[(item, gone[2], f"youtube:{video}")]) is None:
            raise door.RouteError("Surasura's library is read-only now: try again later", "busy", 503)
        landed.forget(held.language, video)
        return {"removed": True, "why": None}
    return watched


def put_back_route(writer, landed=None):
    """`POST /v1/youtube/put-back` (paired; UKAI-FOLLOW, CONTRACT.md v9; Sonic's yes 2026-12-17, UKAI-TIDY Q2): his
    *↩ Put back* in Ukai's YouTube popup, for a video in his Removed (`removed`: his Remove or the short watch's, its
    file still in the trash) -> {"put_back": true}. The store's own Put back, as Removed's button (the writer's
    `restore`, queued: its Undo sends it to Removed again), never the downloader run again. A press sent again before
    the first lands queues nothing more (`claim_put_back`, the watch report's own). Back by his press, it is no longer
    the automatic add the short watch acts on (`landed.forget`). 400 a body it can't take; 409 *refused* a video in no
    Removed (`NOT_REMOVED`: in the library, never in it, or purged); 503 *busy* no library open, its store busy, or
    read-only now. `landed`: the automatic adds seen landing (None: `LANDED`, the window's)."""
    from app import door
    landed = LANDED if landed is None else landed

    def put_back(call):
        try:
            video = video_of(call.json(limit=MAX_REPORT))
        except Bad as e:
            raise door.RouteError(str(e), "body", 400) from None
        held = writer()
        if held is None:
            raise door.RouteError(NO_LIBRARY, "busy", 503)
        gone = removed(held, video, unless_here=True)   # (503 *busy*: no library, or its store busy)
        if gone is None:
            raise door.RouteError(NOT_REMOVED, "refused", 409)
        key = (held.opener.data_dir, gone["trash_id"])
        if not claim_put_back(key):
            return {"put_back": True}               # (its Put back already queued)
        if held.restore([gone["trash_id"]], label=PUT_BACK_ASKED.format(title=gone["title"] or video)) is None:
            with _PUTTING_LOCK:
                PUTTING.pop(key, None)
            raise door.RouteError("Surasura's library is read-only now: try again later", "busy", 503)
        landed.forget(held.language, video)
        return {"put_back": True}
    return put_back
