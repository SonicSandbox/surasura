# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's ▶ **Study this now** (UKAI-SCORE §8; its CONTRACT.md v10, `POST /v1/study/<site>/<id>`): the journey's own
page on one title, as if it were first in NOW — its new words (the score's, the same estimate), each with the line from
this video its card would be cut from — opened in the browser as *Your journey* opens. Nothing is added to the library.

- **One source:** the warm arrivals worker's `study` op (`arrivals_worker.Worker.study`): the score's estimate (kept
  by the worker: nothing counted again), Connect's pick in list mode for the lines, `journey_render.build` for the
  page's data. The worker writes nothing; the door's thread writes the page here (`write`): the journey's template
  with the data at its marker, whole then renamed, into `<local data>/ukai/study/<site>-<id>.html` (`FOLDER`; the
  last `KEEP` kept, none older than `DAYS`), then opened through the door's one-time page (`door.launch_page`: the
  page's ✓ Known / Ignore reach Surasura) in the default browser.
- **The text:** a video not in the library — the last score's scratch file (`score.Scores`); one in it (also New
  arrivals, Removed) — its own file, with `in_library` true: the page keeps the stone and ⇄.
- **🃏 Make its cards** (S2-5, the page's press; the journey door's `study/cards`, `door_route`): Sends it (when not
  in: Netflix / Disney+ as Ukai's subtitle lands, YouTube by Ukai's *Send*'s own run, which lands the transcript the
  score fetched today or else fetches it) and puts it first in NOW (`Writer.place(top)`, one
  command, undone as a move). Connect then mines it as any title at the top.
- **+ Add to my library** (UKAI-WATCH-FIRST A, contract 13): the same route with `"place": false` lands it only
  (never placed: his placing rules choose, New arrivals by default) -> {"item", "placed": false, "tier"}; the page
  turns in-library in place, *Put it first in NOW* its second press. A YouTube video whose score came from the page's
  own captions lands from them (UKAI-CAPTIONS: no download, no hold, no tick); else the Send's run as before.
- **The finish** (UKAI-WATCH-FIRST B; `finished_route`, `POST /v1/study/<site>/<id>/finished`): Ukai saw him reach the
  end of a video (`FINISH_REACH` of its length, `FINISH_COVERED` of it really played). Studied with ▶ (and
  `ukai_watch_first` on, the default): ✓ Done (`Writer.set_watched`) and *Study its cards first* (`Writer.pin`, its
  change following the watch's: one Undo), the item kept where it is. Not studied (Sonic's one rule, OPEN 70): 🏁
  Finished (`Writer.set_finished`), with Undo. A video not in the library lands first (the kept score's text, or the
  captions Ukai read). The window's half is `qt_youtube.finished` (toasts, the linked Undo, *Mine it too*).
"""
import os
import threading
import time
import webbrowser

FOLDER = ("ukai", "study")
KEEP = 5
DAYS = 7
WAIT_S = 5.0                    # the route's wait (a cold worker's start fits)
PLACE_LABEL = "鵜 ▶ Study this now: {title} first in NOW"         # (PROVISIONAL)
NONE = "Nothing to study: score it first, or it has no new word."
NO_PLAN = "Generate in Surasura once first."
REMOVED = "It's in Removed: ↩ put it back first."                # (PROVISIONAL)
FINISHED = "It's in Finished."                                     # (W9; the page offers no press there: PROVISIONAL)
SITE_NAMES = {"youtube": "YouTube", "netflix": "Netflix", "disneyplus": "Disney+"}


def folder():
    from app import path_utils
    path = os.path.join(path_utils.get_local_data_path(), *FOLDER)
    os.makedirs(path, exist_ok=True)
    return path


def url_of(site, video):
    return {"youtube": f"https://www.youtube.com/watch?v={video}",
            "netflix": f"https://www.netflix.com/watch/{video}"}.get(site)


def write(elements, name, template=None):
    """The page: the journey's template with `elements` (the worker's data text) at its marker, whole then renamed;
    the folder kept to `KEEP` pages. -> its path."""
    from app import journey_render
    from app import static_html_generator as gen
    from modules.ukai import score
    where = folder()
    score.sweep(where, keep=KEEP, days=DAYS, spare=(name,))
    template = gen.journey_template() if template is None else template
    at = template.find(journey_render.MARKER)
    if at < 0 or template.find(journey_render.MARKER, at + 1) >= 0:
        raise ValueError("the journey's template must hold its data marker once")
    path = os.path.join(where, name)
    tmp = f"{path}.{os.getpid()}-{threading.get_ident()}.tmp"     # (two presses never share a temp file)
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(template[:at])
        f.write(elements)
        f.write(template[at + len(journey_render.MARKER):])
    os.replace(tmp, path)
    return path


def open_page(path):
    """Through the door's one-time page (the page then talks to Surasura), else the page itself."""
    from app import door
    launched = door.launch_page(os.path.dirname(path), os.path.basename(path))
    webbrowser.open(f"file://{os.path.abspath(launched or path)}")


def _ask(client, path, title, scope, wait, facts=None):
    done, box = threading.Event(), {}

    def told(answer):
        box["answer"] = answer
        done.set()
    client.study(path, title, scope, callback=told, facts=facts)
    return box["answer"] if done.wait(wait) else None


def _library_file(held, site, video):
    """(item id, its file's path, its title, its facts, its tier) of the video in the open library (also New arrivals
    or Removed), or None. Its facts: what the journey's head reads of that one item (`_item_facts`; None for a removed
    one: no stone, as on the journey); its tier None in Removed."""
    from modules.ukai import stats
    store = held.opener.handle()
    facts = None
    try:
        if store is None:
            return None
        item = stats.item_of(store, site, video)
        if item is not None:
            with store._reading():
                row = store.item(item)
                facts = _item_facts(store, item, row)
            rel, title, tier = (row or {}).get("rel_path"), (row or {}).get("title"), (row or {}).get("tier")
        else:
            gone = stats.removed_of(store, site, video)
            if gone is None:
                return None
            item, rel, title, tier = gone["item"], gone["rel"], gone["title"], None
    finally:
        held.opener.close()
    if not rel:
        return None
    return item, os.path.join(held.opener.data_dir, *rel.split("/")), title, facts, tier


def _item_facts(store, item, row):
    """One item's facts as `journey_render.store_facts` reads them for every item (its row's head fields, its work, its
    cards, its pre-studied mark and that mark's words), as JSON for the worker's `study` op: the page's one episode
    is then the journey's own, its stone pressable and its pre-studied dots drawn (the lead's ruling, 12-17). Read
    inside the caller's read; a part that fails is left out alone (the page draws without it), never raised."""
    from app import journey_render
    if not row:
        return None
    out = {"item": {k: row.get(k) for k in journey_render._ITEM_FIELDS}, "work": None, "cards": 0, "pre": None,
           "seen": None}
    try:
        got = store.conn.execute("SELECT id, media_type, title, youtube_channel FROM works WHERE id = ?",
                                 (row.get("work_id"),)).fetchone()
        if got is not None:
            out["work"] = dict(zip(journey_render._WORK_FIELDS, got))
    except Exception:
        pass
    try:
        out["cards"] = len(store.cards_of([item]).get(item) or ())
    except Exception:
        pass
    try:
        mark = store.prestudied_marks([item], by=True).get(item)
        if mark is not None:
            out["pre"] = list(mark)
            seen = store.prestudy_rows([item]).get(item)
            out["seen"] = [[list(k) for k in seen[0]], [list(k) for k in seen[1]]] if seen is not None else []
    except Exception:
        out["pre"] = out["seen"] = None
    return out


def routes(writer, arrivals, scores, wait=WAIT_S, opener=None):
    """`POST /v1/study/<site>/<id>` -> {name: fn}."""
    from app import door
    opener = opener or open_page

    def post(call):
        site, video = call.groups
        body = call.json()
        if not isinstance(body, dict) or body.get("schema") != 1:
            raise door.RouteError("schema 1 only", "body", 400)
        held = writer()
        if held is None or getattr(held.opener, "data_dir", None) is None:
            raise door.RouteError("No library is open in Surasura", "busy", 503)
        numbers = arrivals() if arrivals is not None else None
        client = getattr(numbers, "client", None)
        if client is None:
            raise door.RouteError("Surasura can't count it now: try again in a moment.", "busy", 503)
        mine = _library_file(held, site, video)
        if mine is not None:
            item, path, title, facts, tier = mine
            in_library = True
        else:
            kept = scores.get((held.language, site, video))
            if kept is None or not kept.get("path") or not (kept.get("answer") or {}).get("study"):
                raise door.RouteError(NONE, "none", 409)
            item, path, title, in_library = None, kept["path"], kept.get("title") or video, False
            facts = tier = None
        scope = {"site": site, "video": video, "title": title, "url": url_of(site, video), "in_library": in_library,
                 "item": item, "site_name": SITE_NAMES.get(site, site), **({"tier": tier} if tier else {})}
        got = _ask(client, path, title, scope, wait, facts)
        if got is None:
            return {"pending": "counting"}
        if got.get("reason") == "no-plan":
            raise door.RouteError(NO_PLAN, "no-plan", 409)
        if got.get("reason") == "none" or "elements" not in got:
            if "error" in got:
                raise door.RouteError("Surasura couldn't make the page: try again.", "busy", 503)
            raise door.RouteError(NONE, "none", 409)
        page = write(got["elements"], f"{site}-{video}.html")
        opener(page)
        return {"opened": True}

    return {r"POST /v1/study/(netflix|disneyplus|youtube)/([A-Za-z0-9_-]{1,64})": post}


# --- 🃏 Make its cards: the journey door's `study/cards` ---------------------------------------------------------- #
SEND = {}                               # Ukai's Send of YouTube links, set by `modules.ukai.routes`: {"start", "runs"}
SEND_WAIT = 180.0                       # 🃏's wait for the downloader's run (one video's captions)
LAND_WAIT = 15.0                        # ... then for its item (the run's transcripts register after it ends)


def _land_youtube(held, video, values):
    """The video into the open library as Ukai's *Send* lands it (spec §8.4): the window's own run of its link
    (`SEND["start"]`, set by `modules.ukai.routes`; its risk tick and switch, one run a link) — which lands the
    transcript the score fetched today instead of fetching again (D3, `qt_youtube._landed_kept`, under the learner's
    `youtube_hear_auto` rule) -> its item id once it has landed, or None. Raises the run's refusals as the Send's route
    words them."""
    from app import door
    from modules.ukai import youtube as links
    start, runs = SEND.get("start"), SEND.get("runs")
    if start is None or runs is None:
        raise door.RouteError(links.ABSENT, "refused")
    why = links.refused(values, hold=False)
    if why:
        raise door.RouteError(why, "risk" if why == links.TICK else "refused")
    mark = links.hold_mark()
    if mark is not None:                    # (the hold: its few words, never its sentence — FRICTION-UKAI)
        raise door.RouteError(mark["tip"], "held")
    urls = [url_of("youtube", video)]
    if not runs.claim(urls):
        raise door.RouteError(links.RUNNING, "busy")
    ended = threading.Event()

    def release():
        runs.release(urls)
        ended.set()
    try:
        start(urls, release)
    except BaseException:
        runs.release(urls)
        raise
    if not ended.wait(SEND_WAIT):
        return None
    return _item_after(held, video, LAND_WAIT)


def door_route(body, app):
    """The page's 🃏 *Make its cards* ({"site", "video"}): Send (when not in) + first in NOW -> {"item", "placed"}.
    With `"place": false` (+ Add to my library, UKAI-WATCH-FIRST A): Send only -> {"item", "placed": false, "tier"}."""
    from app import door
    from modules.ukai import score
    services = app.services
    held = getattr(services, "writer", None)
    if held is None or getattr(held.opener, "data_dir", None) is None:
        raise door.RouteError("No library is open in Surasura", "busy")
    site, video = body.get("site"), body.get("video")
    if site not in score.SITES or not isinstance(video, str) or not video:
        raise door.RouteError("site and video, please", "body")
    place = body.get("place", True) is not False
    try:
        values = services.settings.get()
        rules = values.get("placing_rules")
    except Exception:
        values, rules = {}, None
    rules = {str(k): v for k, v in rules.items()} if hasattr(rules, "items") else {}
    mine = _library_file(held, site, video)
    if mine is not None:
        if mine[3] is None and mine[4] is None:     # in Removed (its trash row's id): never placed from there
            raise door.RouteError(REMOVED, "removed")
        if place and mine[4] == "graduated":    # (W9: his finish is never undone by ▶'s press)
            raise door.RouteError(FINISHED, "finished")
        item, title = mine[0], mine[2]
        if not place:                           # (in already: nothing to add, the page turns in-library)
            return {"item": item, "placed": False, "tier": _tier(held, item), "at": time.time()}
    else:
        kept = SCORES.get((held.language, site, video)) or {}
        title = kept.get("title") or video
        item = _land(held, site, video, values, rules, kept)
        if item is None:
            raise door.RouteError("Surasura couldn't add it now: try again.", "busy")
    if not place:
        return {"item": item, "placed": False, "tier": _tier(held, item), "at": time.time()}
    seq = held.place([item], "top", label=PLACE_LABEL.format(title=title))
    return {"item": item, "placed": seq is not None, "at": time.time()}


def _land(held, site, video, values, rules, kept, captions=None, send=True):
    """A video not in the library, landed as Ukai's *Send* lands it -> its item id, or None (not landed in time).
    YouTube: from page captions (`captions`, else the kept score's own cues when they came from the page: UKAI-CAPTIONS,
    no download, no hold, no tick), else the Send's run — only for a press (`send`: the finish is none, so it never
    starts a download); Netflix / Disney+: the kept score's lines (`subtitles.take_in`). Raises door.RouteError with the
    route's words when it can't."""
    from app import door
    from modules.ukai import subtitles
    title = kept.get("title") or video
    if site == "youtube":
        caps = captions if captions is not None else _kept_captions(kept, video)
        if caps is not None and _usable(caps, held.language):
            return _land_captions(held, video, values, caps)
        if not send:
            raise door.RouteError(NOT_IN, "none")
        return _land_youtube(held, video, values)
    sent = dict(kept.get("body") or {})
    if not sent.get("cues"):
        raise door.RouteError(NONE, "none")
    try:
        sub = subtitles.subtitle({"schema": 1, "site": site, "video_id": video, "language": held.language,
                                  "url": sent.get("url") or url_of(site, video) or f"https://www.{site}.com/",
                                  "title": title, "cues": [[s, e, t] for s, e, t in sent["cues"]],
                                  **({"show": sent["show"]} if isinstance(sent.get("show"), dict) else {})})
        _added, item = subtitles.take_in(held, sub, rules)
    except (subtitles.Bad, subtitles.Busy) as e:
        raise door.RouteError(str(e), "busy") from None
    return item


def _kept_captions(kept, video):
    """The kept score's cues as page captions (`captions.of`'s shape), when they came from the page or its player
    (never a download's: that one lands through D3's `_landed_kept`), else None."""
    body = kept.get("body") or {}
    if not body.get("cues") or body.get("source") not in ("page", "player"):
        return None
    return {"video": video, "language": body.get("language"), "asr": body.get("asr") is True,
            "source": body["source"], "title": (kept.get("title") or body.get("title") or "")[:300], "channel": "",
            "published": None, "seconds": None, "cues": [tuple(c) for c in body["cues"]]}


def _usable(caps, language):
    from modules.ukai import captions as page
    return page.usable(caps, language) is None


def _land_captions(held, video, values, caps):
    """The video into the library from its page captions (UKAI-CAPTIONS' route: written as the downloader's own
    transcript by the window's run, `qt_youtube._from_page`) -> its item once it has landed, or None (not yet: a machine
    track heard first, or the writer slow)."""
    from app import door
    from modules.ukai import youtube as links
    start, runs = SEND.get("start"), SEND.get("runs")
    if start is None or runs is None:
        raise door.RouteError(links.ABSENT, "refused")
    if links.present(held, video, caps):
        return _item_after(held, video, 0)
    urls = [url_of("youtube", video)]
    if not runs.claim(urls):
        raise door.RouteError(links.RUNNING, "busy")
    ended = threading.Event()

    def release():
        runs.release(urls)
        ended.set()
    caps = dict(caps, hear=caps["asr"] and links.hears(values))
    try:
        start(urls, release, False, caps)
    except BaseException:
        runs.release(urls)
        raise
    if caps["hear"] or not ended.wait(SEND_WAIT):
        return None
    return _item_after(held, video, LAND_WAIT)


def _item_after(held, video, wait):
    """The YouTube video's item in the open library, looked for up to `wait` seconds (its transcript registers after
    its run ends), or None."""
    from modules.ukai import stats
    deadline = time.monotonic() + wait
    while True:
        store = held.opener.handle()
        try:
            item = stats.item_of(store, "youtube", video) if store is not None else None
        finally:
            held.opener.close()
        if item is not None or time.monotonic() >= deadline:
            return item
        time.sleep(0.2)


def _tier(held, item):
    """The item's tier now (`stats.tier_of`: the name Ukai's line says), or None."""
    from modules.ukai import stats
    try:
        return stats.tier_of(held, item)
    except Exception:
        return None


# --- ✓ The finish (UKAI-WATCH-FIRST B, contract 13; Sonic 12-18 + OPEN 70) ------------------------------------- #
FINISH_REACH = 0.9                      # finished: the furthest point really played ≥ 90 % of the video ...
FINISH_COVERED = 0.6                    # ... and at least 60 % of it played (a seek to the end covers nothing)
MAX_REACH = 1.5                         # a body's bounds (finite): reach as a share, covered seconds, the length
MAX_COVERED = 7 * 24 * 3600
LENGTHS = (1, 24 * 3600)
FINISH_BODY = 4 * 1024 * 1024           # (a not-studied YouTube video's page captions may ride: the door's cap)
SETTING = "ukai_watch_first"            # on by default (settings_manager; PROVISIONAL)
CLOSED_S = 15 * 60                      # finished this long before Surasura took it: "while Surasura was closed"
FINISHING_S = 10 * 60                   # a finish sent again meanwhile queues nothing more (`_claim`)
# What he reads (PROVISIONAL)
FINISHED_DONE = "鵜 Finished: {title} · ✓ Done · its cards first"
FINISHED_CLOSED = "鵜 Finished while Surasura was closed: {title} · ✓ Done · its cards first"
FINISHED_PIN = "鵜 {title}: its cards first"
WATCHED_DONE = "鵜 Finished: {title} · ✓ Done"
TO_FINISHED = "鵜 Watched to its end: {title} → 🏁 Finished"
TO_FINISHED_CLOSED = "鵜 Watched to its end while Surasura was closed: {title} → 🏁 Finished"
MINE_TOO = "🃏 Mine it too"
MINE_TOO_TIP = "It has no cards yet: Connect makes them, first in Anki."
NOT_IN = "It isn't in your library, and Ukai sent no text to add it from."
_FINISHING = {}                         # (data folder, item) -> when its finish was queued (monotonic)
_FINISHING_LOCK = threading.Lock()


def finish_of(body):
    """`POST /v1/study/<site>/<id>/finished`'s body -> {"reach", "covered", "length", "at", "studied", "language"};
    raises ValueError (the 400's words). The finish rule checked again here: one rule, `FINISH_REACH` /
    `FINISH_COVERED` (Ukai's test mirrors them)."""
    import math
    if not isinstance(body, dict) or body.get("schema") != 1:
        raise ValueError("schema 1 only")
    got = {}
    for key, low, high in (("reach", 0, MAX_REACH), ("covered", 0, MAX_COVERED), ("length", *LENGTHS)):
        value = body.get(key)
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or \
                not low <= value <= high:
            raise ValueError(f"{key} must be a number from {low} to {high}")
        got[key] = float(value)
    if got["reach"] < FINISH_REACH or got["covered"] < FINISH_COVERED * got["length"]:
        raise ValueError("not finished: reached under 90 %, or under 60 % of it played")
    at = body.get("at")
    got["at"] = float(at) if isinstance(at, (int, float)) and not isinstance(at, bool) and math.isfinite(at) else None
    studied = body.get("studied", True)
    if not isinstance(studied, bool):
        raise ValueError("studied must be true or false")
    got["studied"] = studied
    language = body.get("language")
    if language is not None and language not in ("ja", "zh"):
        raise ValueError("language must be ja or zh")
    got["language"] = language
    return got


def _claim(key):
    """Whether this finish may queue its commands: False while the same item's finish was queued under FINISHING_S
    ago (a report sent again before the writer took the first: one pair of commands)."""
    now = time.monotonic()
    with _FINISHING_LOCK:
        for k in [k for k, at in _FINISHING.items() if now - at > FINISHING_S]:
            del _FINISHING[k]
        if key in _FINISHING:
            return False
        _FINISHING[key] = now
        return True


def _unclaim(key):
    with _FINISHING_LOCK:
        _FINISHING.pop(key, None)


def _state_of(held, item):
    """The item as the finish reads it: {"tier", "title", "watched", "pinned", "cards"} (cards: any made or linked, or
    *Mine it too* asked), or None (gone). One read on this thread's handle, closed after."""
    store = held.opener.handle()
    try:
        if store is None:
            return None
        with store._reading():
            row = store.item(item)
            if row is None:
                return None
            try:
                cards = bool(store.cards_of([item]).get(item))
            except Exception:
                cards = True                    # (unknown: never offer *Mine it too* on a guess)
        return {"tier": row.get("tier"), "title": row.get("title") or "", "watched": bool(row.get("watched")),
                "pinned": row.get("pinned") is not None, "cards": cards or bool(row.get("mine_asked"))}
    finally:
        held.opener.close()


def finished_route(writer, settings, window):
    """`POST /v1/study/(netflix|disneyplus|youtube)/<id>/finished` (paired; contract 13): Ukai saw him finish the video
    (`finish_of`). `window(job)` hands the commands to the window's thread (`qt_youtube.finished`: the toasts, the
    linked Undo), or None: no window (503, Ukai keeps it). Answers:
    {"done": true, "item", "watched", "pinned"} (a studied one; each false when it was so already) ·
    {"done": true, "item", "finished"} (not studied: to 🏁 Finished; false when there already) · {"off": true} (the
    setting off: nothing written, Ukai forgets it) · {"none": true, "why"} (nothing to do: in Removed, not in and no
    text to add it from) · 503 *busy* (no library, another language's, the store busy, its landing still coming: Ukai
    keeps it and sends it again) · 400 a body that isn't a finish."""
    import sqlite3
    from app import door

    def post(call):
        site, video = call.groups
        try:
            body = call.json(limit=FINISH_BODY)
            got = finish_of(body)
        except ValueError as e:
            raise door.RouteError(str(e), "body", 400) from None
        call.note = f"{site} {video} {'studied' if got['studied'] else 'watched'}"   # (the log line's: no text)
        try:
            values = settings() or {}
        except Exception:
            values = {}
        if got["studied"] and values.get(SETTING, True) is False:
            return {"off": True}
        held = writer()
        if held is None or getattr(held.opener, "data_dir", None) is None:
            raise door.RouteError("No library is open in Surasura", "busy", 503)
        if got["language"] is not None and got["language"] != held.language:   # (another library's: kept for it)
            raise door.RouteError("Another library is open in Surasura", "busy", 503)
        try:
            mine = _library_file(held, site, video)
            if mine is not None and mine[3] is None and mine[4] is None:
                return {"none": True, "why": REMOVED}       # (his Remove stands: the watch report's Put back rule)
            if mine is not None:
                item = mine[0]
            else:
                caps = None
                if site == "youtube" and body.get("captions") is not None:
                    from modules.ukai import captions as page, youtube as links
                    try:
                        caps = page.of(body, video)
                    except links.Bad as e:
                        raise door.RouteError(str(e), "body", 400) from None
                kept = SCORES.get((held.language, site, video)) or {}
                if caps is None and not (kept.get("body") or {}).get("cues"):
                    return {"none": True, "why": NOT_IN}
                rules = values.get("placing_rules")
                rules = {str(k): v for k, v in rules.items()} if hasattr(rules, "items") else {}
                try:
                    item = _land(held, site, video, values, rules, kept, captions=caps, send=False)
                except door.RouteError as e:
                    if e.kind in ("busy", "held"):
                        raise door.RouteError(e.message, "busy", 503) from None
                    return {"none": True, "why": e.message}
                if item is None:
                    raise door.RouteError("Its text is still coming in: send it again later", "busy", 503)
            state = _state_of(held, item)
        except sqlite3.Error:
            raise door.RouteError("Surasura is busy: try again later", "busy", 503) from None
        if state is None:
            raise door.RouteError("Surasura is busy: try again later", "busy", 503)
        closed = got["at"] is not None and time.time() - got["at"] / 1000 > CLOSED_S
        where = held.opener.data_dir             # (the window writes it only into this library: a switch meanwhile)
        if got["studied"]:
            job = {"kind": "studied", "item": item, "title": state["title"] or video, "watch": not state["watched"],
                   "pin": not state["pinned"], "mine": not state["cards"], "closed": closed, "data_dir": where}
            answer = {"done": True, "item": item, "watched": job["watch"], "pinned": job["pin"]}
            if not (job["watch"] or job["pin"]):
                return answer                   # (watched and pinned already: nothing, no toast)
        else:
            job = {"kind": "watched", "item": item, "title": state["title"] or video,
                   "finish": state["tier"] != "graduated", "closed": closed, "data_dir": where}
            answer = {"done": True, "item": item, "finished": job["finish"]}
            if not job["finish"]:
                return answer
        key = (held.opener.data_dir, item)
        if not _claim(key):
            return answer                       # (sent again before the writer took it: one pair of commands)
        if window is None:
            _unclaim(key)
            raise door.RouteError("Surasura's window isn't ready yet", "busy", 503)
        try:
            window(job)
        except Exception:
            _unclaim(key)
            raise
        from modules.ukai.youtube import _note
        _note(f"finished {site}:{video} → " + ("watched + pinned" if got["studied"] else "Finished"))
        return answer

    return {r"POST /v1/study/(netflix|disneyplus|youtube)/([A-Za-z0-9_-]{1,64})/finished": post}


from modules.ukai.score import Scores  # noqa: E402

SCORES = Scores()                       # the kept scores this process shares (the score's route, ▶ and 🃏)
