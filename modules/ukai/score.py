# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's score (UKAI-SCORE; its CONTRACT.md v10, `POST` / `GET /v1/score/<site>/<id>`): how hard a video **not in
the library** is for this learner, before *Send* — `📊 ~23 new · 91% known` in Ukai's popup, the new words behind its ?.

**One source: New arrivals' own estimate** (never a second scorer). The text Ukai holds or the player loaded (the
cues), or the one transcript Surasura's downloader fetched for it (YouTube's last rung), is written as a scratch file
and asked of the warm arrivals worker (`ArrivalsWorker.estimate(path, pressed=True)`): its `known_pct` (the Baseline %
rule), `n_new_top` (*N new if started next*, the number New arrivals' tray shows) and `words` (its list words, none
known) — the same answer a *Send* of it would show once it arrives. The % and its band as the rows paint them
(`view_rows.shown`), the words the most used first, capped as the episode line's (`stats._capped`).

- **Scratch only:** `<local data>/ukai/score/` (`FOLDER`): one `<site>-<id>.srt` (written whole, then renamed), or a
  rung-3 fetch's folder `youtube-<id>/` (the downloader's `.txt` and its cue sidecar). Never the data folder, the
  library store, the token store or results/. At most `KEEP` videos; anything older than `DAYS` goes at the next score.
- **The wait:** the route waits up to `WAIT_S` for the worker; past it (a cold worker loading) the answer is `pending`
  "counting", kept by (language, site, id) for the `GET` that follows. A fetch answers `pending` "transcript" at once
  and runs on a thread of its own, one at a time.
- **The fetch** (YouTube, no cues; §1.2 rung 3): only with the downloader here, on and its risk tick given (`409
  risk`), never while YouTube's hold is set (`app/youtube_hold.py`: its words), at most once per video a day (a second
  ask answers from the first fetch: no second call), and at most `DAY_CAP` fetched by itself a day (`409 cap`; a
  press — `"press": true` — fetches past it). The day's record is `fetches.json` in the scratch folder. A *Send* of
  the same video that day lands this transcript instead of fetching it again (`kept_transcript`, D3).
- A video in the library or Removed: `409 in` (its line is the figure). A language that isn't the open library's: `409
  refused` ("Your open library is Chinese").

Nothing here touches a widget; the routes run on the door's threads.
"""
import json
import os
import shutil
import threading
import time
from types import SimpleNamespace

SCHEMA = 1
SITES = ("netflix", "disneyplus", "youtube")
MAX_LINES = 20000
MAX_TITLE = 300
MAX_SECONDS = 24 * 3600
KEEP = 40                       # videos kept in the scratch folder: the oldest goes first
DAYS = 7                        # ... and none older than this
WAIT_S = 3.0                    # the route's wait for the worker (a warm one answers a 2,000-line film well inside)
DAY_CAP = 20                    # fetches a day Surasura makes by itself (Sonic's S2-2); a press goes past it
FOLDER = ("ukai", "score")
FETCHES = "fetches.json"
COUNTING, TRANSCRIPT = "counting", "transcript"
NO_CAPTIONS, NO_WORDS = "no-captions", "no-words"
# The answers' words (said in Ukai; PROVISIONAL)
NAMES = {"ja": "Japanese", "zh": "Chinese"}
IN = "It's in Surasura already: its line is the figure."
OTHER = "Your open library is {name}"
NO_LIBRARY = "No library is open in Surasura"
NO_COUNTER = "Surasura can't count it now: try again in a moment."
RUNNING = "Surasura is fetching another video's captions: try again in a moment."
CAP = "Surasura fetched {n} videos' captions by itself today: press to fetch this one."
NO_YTDLP = "Surasura's YouTube downloader isn't ready yet (yt-dlp)."
ONLY_YOUTUBE = "Only a YouTube video's captions can be fetched: send its lines."


class Bad(ValueError):
    """A body the contract doesn't take: the 400's words."""


def _seconds(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= MAX_SECONDS:
        raise Bad("a line's times must be seconds")
    return float(value)


def body_of(got, site):
    """The posted body -> {"language", "title", "cues" (None: fetch it), "partial", "asr", "source", "press", "url",
    "show"}; raises Bad."""
    if not isinstance(got, dict) or got.get("schema") != SCHEMA:
        raise Bad(f"schema {SCHEMA} only")
    language = got.get("language")
    if language not in NAMES:
        raise Bad("language must be ja or zh")
    title = got.get("title")
    title = title.strip()[:MAX_TITLE] if isinstance(title, str) else ""
    out = {"language": language, "title": title, "cues": None, "partial": got.get("partial") is True,
           "asr": got.get("asr") is True, "source": "page", "press": got.get("press") is True}
    for key in ("url", "show"):                 # v1's, kept for 🃏 *Make its cards* (Netflix / Disney+)
        if key in got:
            out[key] = got[key]
    if "cues" not in got:
        if site != "youtube":
            raise Bad(ONLY_YOUTUBE)
        out["source"] = "download"
        return out
    out["cues"] = cues_of(got["cues"])
    out["source"] = "player" if got.get("source") == "player" else "page"
    return out


def cues_of(cues):
    """A body's `cues` ([[start, end, "text"], ...]: 1 to MAX_LINES, finite seconds 0 to MAX_SECONDS, text) -> [(start,
    end, text)], the empty lines left out, CR / CRLF read as LF; raises Bad. The one check for every cue body: the
    score's and the page captions' (UKAI-CAPTIONS, `captions.of`)."""
    if not isinstance(cues, list) or not 1 <= len(cues) <= MAX_LINES:
        raise Bad(f"cues must be 1 to {MAX_LINES} lines")
    lines = []
    for cue in cues:
        if not isinstance(cue, list) or len(cue) != 3 or not isinstance(cue[2], str):
            raise Bad("each line must be [start, end, text]")
        start, end = _seconds(cue[0]), _seconds(cue[1])
        text = cue[2].replace("\r\n", "\n").replace("\r", "\n").strip()
        if text:
            lines.append((start, max(end, start), text))
    if not lines:
        raise Bad("the lines hold no text")
    return lines


# --- the scratch folder ----------------------------------------------------------------------------------------- #
def folder():
    from app import path_utils
    path = os.path.join(path_utils.get_local_data_path(), *FOLDER)
    os.makedirs(path, exist_ok=True)
    return path


def _stamp(seconds):
    ms = int(round(seconds * 1000))
    return "%02d:%02d:%02d,%03d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60, ms % 1000)


def write_srt(path, lines):
    """The lines as one .srt, written whole then renamed (no half-written file is ever read; two writers of one video
    never share a temp file)."""
    tmp = f"{path}.{os.getpid()}-{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        for n, (start, end, text) in enumerate(lines, 1):
            f.write(f"{n}\n{_stamp(start)} --> {_stamp(end)}\n{text}\n\n")
    os.replace(tmp, path)
    return path


def sweep(where, keep=KEEP, days=DAYS, now=None, spare=()):
    """The scratch folder kept small: entries older than `days` go, then the oldest past `keep` (by mtime); the day's
    record and `spare` (the one being written) stay."""
    now = time.time() if now is None else now
    entries = []
    for name in os.listdir(where):
        if name == FETCHES or name in spare or name.endswith(".tmp"):
            continue
        path = os.path.join(where, name)
        try:
            entries.append((os.path.getmtime(path), path))
        except OSError:
            continue
    entries.sort(reverse=True)
    for n, (at, path) in enumerate(entries):
        if n >= keep - len(spare) or now - at > days * 86400:
            if os.path.isdir(path):
                shutil.rmtree(path, ignore_errors=True)
            else:
                try:
                    os.remove(path)
                except OSError:
                    pass


# --- the day's fetches ------------------------------------------------------------------------------------------ #
def _today(now=None):
    return time.strftime("%Y-%m-%d", time.localtime(time.time() if now is None else now))


def fetches(where, now=None):
    """The day's record: {"day", "auto": fetched by itself today, "videos": {id: {"found": bool, "txt": rel or None}}}
    — a new day starts it empty."""
    try:
        with open(os.path.join(where, FETCHES), encoding="utf-8") as f:
            got = json.load(f)
    except (OSError, ValueError):
        got = None
    if not isinstance(got, dict) or got.get("day") != _today(now) or not isinstance(got.get("videos"), dict):
        return {"day": _today(now), "auto": 0, "videos": {}}
    if isinstance(got.get("auto"), bool) or not isinstance(got.get("auto"), int) or got["auto"] < 0:
        got["auto"] = 0
    return got


def _keep_fetches(where, record):
    tmp = os.path.join(where, FETCHES + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(record, f)
    os.replace(tmp, os.path.join(where, FETCHES))


def kept_transcript(video, now=None):
    """D3 (Sonic: yes): the transcript the score fetched today for YouTube's `video` -> its .txt path, or None (none
    fetched today, none found, or gone since). A *Send* of it lands this instead of fetching it again."""
    try:
        where = folder()
    except OSError:
        return None
    got = fetches(where, now)["videos"].get(video)
    rel = got.get("txt") if isinstance(got, dict) else None
    path = os.path.join(where, *rel.split("/")) if isinstance(rel, str) else None
    return path if path and os.path.isfile(path) else None


def land_kept(video, processed, settings=None):
    """D3: the transcript the score fetched today for `video` copied into the library's `processed` folder (its
    `YouTube/<channel>/` layout as the downloader writes it, its cue sidecar beside it) -> its path, or None: none
    kept, or one YouTube machine-captioned while the downloader hears such videos (`youtube_hear_auto`: the Send's
    own run decides those)."""
    from app.path_utils import SIDECAR_SUFFIX
    path = kept_transcript(video)
    if path is None:
        return None
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = [f.readline() for _ in range(3)][2]
    except (OSError, IndexError):
        return None
    if "auto" in head.lower() and (settings or {}).get("youtube_hear_auto"):
        return None
    base = os.path.join(folder(), f"youtube-{video}", "Processed")
    rel = os.path.relpath(path, base)
    if rel.startswith(os.pardir):
        rel = os.path.basename(path)
    target = os.path.join(processed, rel)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    side = os.path.splitext(path)[0] + SIDECAR_SUFFIX
    if os.path.isfile(side):
        shutil.copyfile(side, os.path.splitext(target)[0] + SIDECAR_SUFFIX)
    shutil.copyfile(path, target + ".tmp")
    os.replace(target + ".tmp", target)
    return target


# --- the answer ------------------------------------------------------------------------------------------------- #
def shape(est, lines, partial, asr, source, score="words"):
    """The worker's estimate -> the route's answer (v10): the line's figures as the stats line words them."""
    from app.services import view_rows
    from modules.ukai import stats
    if not est.get("counted"):
        return {"none": NO_WORDS}
    pct, band = view_rows.shown(SimpleNamespace(pct=view_rows.pct_of(est.get("known") or 0, est["counted"]),
                                                ks=est.get("ks")), score)
    no_plan = est.get("reason") == "no-plan" or est.get("n_new_top") is None
    pairs = []
    if not no_plan:
        listed = list(zip(est.get("words") or (), est.get("uses") or ()))
        order = sorted(range(len(listed)), key=lambda i: -(listed[i][1] or 0))     # (stable: the order met next)
        pairs = [tuple(listed[i][0][:2]) for i in order][:est["n_new_top"]]     # (never longer than the count it shows)
    new_words, _more = stats._capped([w for w, _r in pairs])
    new_list, _rest = stats._listed(pairs)              # (UKAI-POPUP: the popup's list, each word with its reading)
    return {"pct": None if pct is None else round(pct), "band": band, "score": score,
            "new": None if no_plan else est["n_new_top"], "new_words": new_words,
            "new_more": 0 if no_plan else est["n_new_top"] - len(new_words),   # (`new_words` + `new_more` == `new`)
            "new_list": new_list, "new_list_more": 0 if no_plan else est["n_new_top"] - len(new_list),
            "lines": lines, "partial": bool(partial), "asr": bool(asr), "fresh": not no_plan,
            "why": stats.NOT_COUNTED if no_plan else None, "study": not no_plan and bool(est["n_new_top"]),
            "source": source}


class Scores:
    """The answers kept, by (language, site, id): the last `POST`'s, for its `GET` and for ▶ (`Study`). Any thread."""

    def __init__(self):
        self._lock = threading.Lock()
        self._kept = {}
        self._fetching = threading.Lock()       # one fetch at a time
        self.fetching = None                    # ... the video it is for

    def put(self, key, answer, **facts):
        with self._lock:
            held = self._kept.pop(key, {})
            held.update(facts, answer=answer, at=time.time())
            self._kept[key] = held
            while len(self._kept) > KEEP:
                self._kept.pop(next(iter(self._kept)))

    def get(self, key):
        with self._lock:
            held = self._kept.get(key)
            return dict(held) if held is not None else None


def _ask(client, path, wait, on_late):
    """The worker's estimate of `path` -> the answer, or None past `wait` s (`on_late(answer)` then gets it)."""
    lock, box, done = threading.Lock(), {"waiting": True}, threading.Event()

    def told(answer):
        with lock:
            if box["waiting"]:
                box["answer"] = answer
                done.set()
                return
        on_late(answer)
    client.estimate(path, (), callback=told, pressed=True)
    done.wait(wait)
    with lock:
        box["waiting"] = False                  # from now on an answer is a late one
        return box.get("answer")


def _spared(where, *names):
    """What a sweep keeps besides the files it counts: `names` and today's fetched transcripts (D3 lands them at a
    *Send*, and the day's record says they were found: never swept from under it)."""
    return names + tuple(f"youtube-{v}" for v in fetches(where)["videos"])


def score(scores, held, site, video, body, client, values, wait=WAIT_S, fetch=None):
    """The route's work: the scratch file written (or fetched), the worker asked, the answer shaped and kept."""
    from app import door
    key = (held.language, site, video)
    sc = "sentences" if (values or {}).get("known_score") == "sentences" else "words"
    try:
        where = folder()
    except OSError:
        raise door.RouteError(NO_COUNTER, "busy", 503) from None
    if body["cues"] is not None:
        name = f"{site}-{video}.srt"
        try:
            sweep(where, spare=_spared(where, name))
            path = write_srt(os.path.join(where, name), body["cues"])
        except OSError:                         # (a disk full, the folder gone): busy, never a 500
            raise door.RouteError(NO_COUNTER, "busy", 503) from None
        facts = dict(path=path, title=body["title"], body=body, source=body["source"])
        return _counted(scores, key, client, path, len(body["cues"]), body, sc, wait, facts)
    return (fetch or _fetch)(scores, key, video, body, client, values, sc, where, wait)


def _counted(scores, key, client, path, lines, body, sc, wait, facts):
    from app import door

    def late(est):
        if "error" in est:
            scores.put(key, None, **facts)
        else:
            scores.put(key, shape(est, lines, body["partial"], body["asr"], body["source"], sc), **facts)
    est = _ask(client, path, wait, late)
    if est is None:
        answer = {"pending": COUNTING}
    elif "error" in est:
        raise door.RouteError(NO_COUNTER, "busy", 503)
    else:
        answer = shape(est, lines, body["partial"], body["asr"], body["source"], sc)
    scores.put(key, answer, **facts)
    return answer


def _fetch(scores, key, video, body, client, values, sc, where, wait):
    """§1.2 rung 3: one YouTube video's caption text, by the downloader: its switch, tick, hold, the day's cap."""
    from app import door, youtube_hold
    from modules.ukai import youtube as links
    why = links.refused(values, hold=False)
    if why == links.TICK:
        raise door.RouteError(why, "risk", 409)
    if why is not None:
        raise door.RouteError(why, "refused", 409)
    until = youtube_hold.held(site=youtube_hold.YOUTUBE)
    if until:                                   # (the hold: kind `held`, a few words — never its sentence in Ukai)
        raise door.RouteError(links.HELD_TIP.format(when=youtube_hold._at(until)), "held", 409)
    if scores.fetching == video:                # its fetch runs now: the same pending, never "no captions"
        return {"pending": TRANSCRIPT}
    record = fetches(where)
    seen = record["videos"].get(video)
    if isinstance(seen, dict):                  # once a video a day: what the first fetch found
        path = kept_transcript(video)
        if path is None:
            answer = {"none": NO_CAPTIONS}
            scores.put(key, answer, title=body["title"], body=body, source="download")
            return answer
        return _counted(scores, key, client, path, _lines(path), body, sc, wait,
                        dict(path=path, title=body["title"], body=body, source="download"))
    if not body["press"] and record["auto"] >= DAY_CAP:
        raise door.RouteError(CAP.format(n=DAY_CAP), "cap", 409)
    if not scores._fetching.acquire(blocking=False):
        raise door.RouteError(RUNNING, "refused", 409)
    scores.fetching = video
    pending = {"pending": TRANSCRIPT}
    scores.put(key, pending, title=body["title"], body=body, source="download")

    def run():
        try:
            from modules.youtube_downloader import fetch_transcript
            here = os.path.join(where, f"youtube-{video}")
            sweep(where, spare=_spared(where, os.path.basename(here)))
            shutil.rmtree(here, ignore_errors=True)
            got = fetches(where)                # claimed before the call: a fetch that fails still counts (once a
            got["videos"][video] = {"found": False, "txt": None}       # video a day, the day's cap)
            if not body["press"]:
                got["auto"] += 1
            _keep_fetches(where, got)
            try:
                txts, why = fetch_transcript(f"https://www.youtube.com/watch?v={video}", key[0], here)
            except Exception:
                txts, why = [], "failed"
            got = fetches(where)
            if not txts and why in ("held", "no-ytdlp"):        # no YouTube call made: the claim given back
                if got["videos"].pop(video, None) is not None and not body["press"]:
                    got["auto"] = max(0, got["auto"] - 1)
            else:
                got["videos"][video] = {"found": bool(txts), "txt": os.path.relpath(txts[0], where).replace(
                    os.sep, "/") if txts else None}
            _keep_fetches(where, got)
            if not txts:
                scores.put(key, {"none": NO_CAPTIONS} if why != "held" else None, title=body["title"], body=body,
                           source="download")
                return
            path = txts[0]
            facts = dict(path=path, title=body["title"], body=body, source="download")
            try:
                _counted(scores, key, client, path, _lines(path), body, sc, 60.0, facts)
            except Exception:
                scores.put(key, None, **facts)
        except Exception:
            scores.put(key, None, title=body["title"], body=body, source="download")
        finally:
            scores.fetching = None
            scores._fetching.release()
    threading.Thread(target=run, name="ukai-score-fetch", daemon=True).start()
    return pending


def _lines(path):
    """A downloader transcript's timed lines (its cue sidecar), or 0."""
    from app.path_utils import SIDECAR_SUFFIX
    try:
        with open(os.path.splitext(path)[0] + SIDECAR_SUFFIX, encoding="utf-8") as f:
            return len(json.load(f).get("cues") or ())
    except (OSError, ValueError, AttributeError):
        return 0


def routes(writer, settings, arrivals, libraries, scores=None):
    """`POST` / `GET /v1/score/<site>/<id>` -> {name: fn}; `scores` the kept answers (shared with ▶'s route)."""
    import sqlite3
    from app import door
    from modules.ukai import stats
    scores = scores or Scores()

    def values():
        try:
            got = settings()
            return got if hasattr(got, "get") else {}
        except Exception:
            return {}

    def post(call):
        site, video = call.groups
        try:
            body = body_of(call.json(), site)
        except Bad as e:
            raise door.RouteError(str(e), "body", 400) from None
        held = writer()
        if held is None or getattr(held.opener, "data_dir", None) is None:
            raise door.RouteError(NO_LIBRARY, "busy", 503)
        if body["language"] not in libraries():
            raise door.RouteError(f"Surasura has no {NAMES[body['language']]} library", "refused", 409)
        if body["language"] != held.language:
            raise door.RouteError(OTHER.format(name=NAMES.get(held.language, held.language)), "refused", 409)
        store = held.opener.handle()
        try:
            if store is None:
                raise door.RouteError(NO_LIBRARY, "busy", 503)
            if stats.item_of(store, site, video) is not None or stats.removed_of(store, site, video) is not None:
                raise door.RouteError(IN, "in", 409)
        except sqlite3.Error:
            raise door.RouteError("Surasura is busy: try again later", "busy", 503) from None
        finally:
            held.opener.close()
        numbers = arrivals() if arrivals is not None else None
        client = getattr(numbers, "client", None)
        if client is None:
            raise door.RouteError(NO_COUNTER, "busy", 503)
        return score(scores, held, site, video, body, client, values())

    def get(call):
        site, video = call.groups
        held = writer()
        if held is None:
            raise door.RouteError(NO_LIBRARY, "busy", 503)
        got = scores.get((held.language, site, video))
        if got is None or got.get("answer") is None:
            raise door.RouteError("No score was asked for this video", "none", 404)
        return got["answer"]

    pattern = r"/v1/score/(netflix|disneyplus|youtube)/([A-Za-z0-9_-]{1,64})"
    return {"POST " + pattern: post, "GET " + pattern: get}
