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
  in: Netflix / Disney+ as Ukai's subtitle lands, YouTube as a transcript in the downloader's own form — the one the
  score fetched today, else written from the lines Ukai sent) and puts it first in NOW (`Writer.place(top)`, one
  command, undone as a move). Connect then mines it as any title at the top.
"""
import json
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
    """(item id, its file's path, its title, its facts) of the video in the open library (also New arrivals or
    Removed), or None. Its facts: what the journey's head reads of that one item (`_item_facts`; None for a removed
    one: no stone, as on the journey)."""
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
            rel, title = (row or {}).get("rel_path"), (row or {}).get("title")
        else:
            gone = stats.removed_of(store, site, video)
            if gone is None:
                return None
            item, rel, title = gone["item"], gone["rel"], gone["title"]
    finally:
        held.opener.close()
    if not rel:
        return None
    return item, os.path.join(held.opener.data_dir, *rel.split("/")), title, facts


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
            item, path, title, facts = mine
            in_library = True
        else:
            kept = scores.get((held.language, site, video))
            if kept is None or not kept.get("path") or not (kept.get("answer") or {}).get("study"):
                raise door.RouteError(NONE, "none", 409)
            item, path, title, in_library, facts = None, kept["path"], kept.get("title") or video, False, None
        scope = {"site": site, "video": video, "title": title, "url": url_of(site, video), "in_library": in_library,
                 "item": item, "site_name": SITE_NAMES.get(site, site)}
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
def _transcript_from(kept, video, language, where):
    """A YouTube transcript in the downloader's own form (its header, its cue sidecar), from the lines Ukai sent —
    written into `where` (the language's Processed/YouTube) -> its path."""
    from app.path_utils import SIDECAR_SUFFIX
    from modules.youtube_downloader import downloader
    body = kept.get("body") or {}
    title = kept.get("title") or video
    url = url_of("youtube", video)
    cues = body.get("cues") or ()
    info = {"title": title, "webpage_url": url, "id": video}
    text = downloader.build_text(info, "\n".join(t for _s, _e, t in cues), {"ja": "Japanese", "zh": "Chinese"}.get(
        language, language), "browser")
    os.makedirs(where, exist_ok=True)
    stem = os.path.join(where, f"{downloader.slug(title)} [{video}]")
    # The sidecar first, then the text, each whole then renamed: a scan that sees the .txt finds its cues beside it
    with open(stem + SIDECAR_SUFFIX + ".tmp", "w", encoding="utf-8") as f:
        json.dump(downloader.build_sidecar(info, [(t, int(s)) for s, _e, t in cues]), f, ensure_ascii=False)
    os.replace(stem + SIDECAR_SUFFIX + ".tmp", stem + SIDECAR_SUFFIX)
    with open(stem + ".txt.tmp", "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
    os.replace(stem + ".txt.tmp", stem + ".txt")
    return stem + ".txt"


def _land_youtube(held, kept, video, rules, timeout=30.0, settings=None):
    """The video's transcript into the open library (the score's fetch of today, else one written from Ukai's lines),
    registered as the downloader's arrivals are (`windows.youtube_record`) -> its item id, or None."""
    from modules.ukai import score, stats
    processed = os.path.join(held.opener.data_dir, "Processed")
    path = score.land_kept(video, processed, settings)     # (its `youtube_hear_auto` rule, as a Send's)
    if path is None and (kept.get("body") or {}).get("cues"):
        path = _transcript_from(kept, video, held.language, os.path.join(processed, "YouTube", "Ukai"))
    if path is None:
        return None
    from app.qt.windows import youtube_record
    landed = threading.Event()
    seq = held.register([path], lambda p: youtube_record(p, held.language), rules=rules,
                        done=lambda *_counts: landed.set())
    if seq is None or not landed.wait(timeout):
        return None
    store = held.opener.handle()
    try:
        return stats.item_of(store, "youtube", video) if store is not None else None
    finally:
        held.opener.close()


def door_route(body, app):
    """The page's 🃏 *Make its cards* ({"site", "video"}): Send (when not in) + first in NOW -> {"item", "placed"}."""
    from app import door
    from modules.ukai import score, subtitles
    services = app.services
    held = getattr(services, "writer", None)
    if held is None or getattr(held.opener, "data_dir", None) is None:
        raise door.RouteError("No library is open in Surasura", "busy")
    site, video = body.get("site"), body.get("video")
    if site not in score.SITES or not isinstance(video, str) or not video:
        raise door.RouteError("site and video, please", "body")
    try:
        values = services.settings.get()
        rules = values.get("placing_rules")
    except Exception:
        values, rules = {}, None
    rules = {str(k): v for k, v in rules.items()} if hasattr(rules, "items") else {}
    mine = _library_file(held, site, video)
    if mine is not None:
        if mine[3] is None:                     # in Removed (its trash row's id): never placed from there
            raise door.RouteError(REMOVED, "removed")
        item, title = mine[0], mine[2]
    else:
        kept = SCORES.get((held.language, site, video)) or {}
        title = kept.get("title") or video
        if site == "youtube":
            item = _land_youtube(held, kept, video, rules, settings=values)
        else:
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
        if item is None:
            raise door.RouteError("Surasura couldn't add it now: try again.", "busy")
    seq = held.place([item], "top", label=PLACE_LABEL.format(title=title))
    return {"item": item, "placed": seq is not None, "at": time.time()}


from modules.ukai.score import Scores  # noqa: E402

SCORES = Scores()                       # the kept scores this process shares (the score's route, ▶ and 🃏)
