# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's routes on the door — optional, self-contained Surasura module (Ukai SPEC §6 U-S2; the subtitle half of
Mattias's #474, by mattias, adapted onto the one door).

Ukai, Surasura's browser extension, sends the Netflix or Disney+ subtitle the learner's browser already shows; it
becomes a library item the way a YouTube transcript does (`subtitles.py`). These are the paired rows of the door's Ukai
class (`app/door.py` `Extension`, built by `app/services/ukai_pairing.Pairing.extension(paired=routes(...))`): the door
has checked the address, the extension's Origin and the paired token before a route runs.

- `GET /v1/hello` (open: any extension) -> {"app", "version", "contract", "door", "languages", "covers",
  "auto_record", "youtube_add"}: the languages the learner has a library for (Ukai sends only those, U3) and whether
  *Download covers* is on (Ukai fetches the show's artwork only then, U7). Its CONTRACT.md's v1 shape, plus `door`,
  `covers` and **Surasura's say** on Ukai's options (UKAI-YT-AUTO; CONTRACT.md § *Surasura's say*): true / false from
  Settings › Connections › Ukai, null when it is left to Ukai's own box (`SAYS`) — what a Ukai before v6 reads; since
  v6 also `settings`, the three options with each one's last change time (`say.py`); and `ukai_build` (UKAI-STALE):
  the version of the Ukai this Surasura put in the learner's folder (`ukai_setup.installed_version`, stamped per
  vendoring), or null — a browser still running an older Ukai reloads it once (Ukai's `src/build.js`).
- `POST /v1/settings` (paired; UKAI-SYNC-2WAY, contract 6) -> {"settings"}: Ukai's own change of an option, kept
  when it is newer than Surasura's (`say.py`): the options are the same on both sides, the last change winning.
  `GET /v1/jobs` and `GET /v1/stats/…` carry `settings` too: requests Ukai already makes bring Surasura's change.
- `POST /v1/online-subtitle` (paired) -> {"added", "item"}: `added` false when that video is in already (never a
  second item). A language with no library here: 409 *refused* (Ukai drops it, U3); one whose library isn't the open
  one, or a library busy or read-only: 503 *busy* (Ukai keeps it and sends it again); a body the contract doesn't take:
  400 with why. One subtitle is taken in at a time, so the same episode sent twice at once is still one item.
- `POST /v1/youtube` (paired; U-S3, CONTRACT.md v3) -> {"queued"}: YouTube links for Surasura's own transcript
  downloader, run on the window's thread as if pasted in its window — only while it is here, on and its risk tick
  given (409 with which), never a link already running (`youtube.py`).
- v2, the clips (U-S4; Connect's half is `app/connect/browser.py`), all paired: `GET /v1/jobs` -> {"jobs"}: every
  Connect job waiting for Ukai, each with only the lines still missing a clip; `POST /v1/jobs/<job>/clips/<n>` (the
  clip's bytes, `X-Clip-Start` / `X-Clip-End` its first and last frame's video time) streamed whole to the job's
  folder (`door.Call.save`, ≤ 40 MB, never held in memory) -> {}; `POST /v1/jobs/<job>/done` ({"failed", "rev"?})
  -> {}. A job or line that no longer waits: 404 *gone* (Ukai skips it; its body read first); bad times or body: 400;
  the disk refusing: 503 *busy* (Ukai sends it again).
- UKAI-YT-AUTO (contract 5), paired: `POST /v1/youtube` with `"auto": true` (Ukai's automatic add of the video a
  tab opened, Y1–Y6) and `POST /v1/youtube/watched` (his watch of it, once he leaves: the short-watch rule, Y4; a video
  in Removed watched past it comes back, UKAI-YT-AUTO-3) — `youtube.py`.
- `GET` / `POST /v1/youtube/risk` (paired; UKAI-TIDY, contract 8) -> {"ticked", "words", "tip", "note", "why"}: the YouTube
  downloader's risk tick (`youtube_risk_acknowledged`, one setting: Ukai keeps no copy), with the downloader's own
  words, so Ukai's ⚙ page and its popup offer the same tick in place (`youtube.risk_routes`). `POST /v1/youtube`'s
  409 for a missing tick carries the kind `risk`.
- `POST /v1/youtube/put-back` (paired; UKAI-FOLLOW, contract 9) -> {"put_back"}: his *↩ Put back* in Ukai's YouTube
  popup for a video in his Removed — the store's own Put back (undoable), never the downloader again
  (`youtube.put_back_route`); the stats' answer for such a video says `can_put_back`, so Ukai offers it instead of Send.
- v10, the score before Send (UKAI-SCORE; `score.py`), paired: `POST /v1/score/<site>/<id>` (the lines Ukai holds or
  the player loaded, or none: YouTube's caption text fetched by the downloader, under its tick, once a video a day, 20
  a day) -> {"pct", "band", "new", "new_words", "new_more", "new_list", "new_list_more", "lines", "study", …} — New arrivals' own estimate of a
  video **not** in the library, as if first in NOW (nothing added, placed or counted into a Generate) — or `pending`
  while the worker starts or the fetch runs; `GET` the same path, the kept answer. `POST /v1/study/<site>/<id>`
  (`study.py`): ▶ *Study this now*, the journey's own page on that one title, opened in the browser (also for a
  video in the library: the stats' answer then says `study`); the page's 🃏 *Make its cards* is the journey door's
  `study/cards` (Send + first in NOW).
- `POST /v1/watch-log` (paired; UKAI-YT-AUTO-3) -> {"kept"}: his watch sessions of videos in a library's language, kept
  locally beside the store for a later immersion time (`watch_log.py`): never shown yet, never sent anywhere.
- v4, the episode line (UKAI-STATS; `stats.py`), paired: `GET /v1/stats/<site>/<id>` (`netflix`, `disneyplus`,
  `youtube`) -> {"in_library", "language", and when in: "pct", "band", "score", "new", "new_words", "new_more",
  "new_list" / "new_list_more" (every word with its reading: the popup's *N new ›*, UKAI-POPUP), "young_words", "young_more", "cards", "fresh", "why"}: the figures Surasura's own rows show for that video, read from
  the window's numbers (never counted again); no library open: 503 *busy* (Ukai shows nothing). A video in Removed
  (any site): the same figures with `in_library` false and `removed` true. In New arrivals (UKAI-YT-AUTO-5): the %
  and *N new* New arrivals' own estimate worked out, with `arrival` true; `pending` "counting" while that estimate
  hasn't come, "transcript" while an automatic add's transcript is still downloading (never a 0 %).

Lazy-imported by the window (`ShellWindow.ukai_extension`, only while `door.EXTENSION_ON`): Surasura runs normally
without this folder — Ukai's class is then never built and nothing listens for it. Its settings are Ukai's options
Surasura can decide (`SAYS`) and the short watch's minutes (`ukai_short_watch_minutes`), all in settings.json.
"""
import os
import re
import sqlite3
import threading

CONTRACT = 13                   # Ukai's CONTRACT.md: v1, the subtitle; v2, the clips (U-S4); v3, v2 plus YouTube
                                # links (U-S3); v4, v3 plus the episode line (UKAI-STATS); v5, v4 plus the automatic
                                # YouTube add and its watch report (UKAI-YT-AUTO), Removed's way back and the
                                # watch-time log (UKAI-YT-AUTO-3: still 5, none of it released yet); v6, v5 plus
                                # the options both ways (UKAI-SYNC-2WAY: hello's `settings`, POST /v1/settings);
                                # v7, v6 with pairing by Ukai's pinned ids and no code (UKAI-PAIR-1); v8, v7 plus
                                # the YouTube risk tick read and set from Ukai (UKAI-TIDY: GET / POST
                                # /v1/youtube/risk, the 409's kind `risk`); v9, v8 plus ↩ Put back from Ukai
                                # (UKAI-FOLLOW: POST /v1/youtube/put-back, the stats' `can_put_back`); v10, v9 plus
                                # the score before Send and ▶ Study this now (UKAI-SCORE: POST / GET /v1/score, POST
                                # /v1/study, the stats' `study`); v11, v10 plus the page's own captions beside
                                # one video's link (UKAI-CAPTIONS: POST /v1/youtube's `captions`, `captions.py`);
                                # v12, v11 plus YouTube's wait kept (FRICTION-UKAI: the risk read's `hold`, the
                                # Send's `held`, the score's kind `held`, the stats' `pending` "held", `tier`,
                                # `since`; the subtitle's `tier`) and ✓ Known from the popup's words (POST
                                # /v1/words/mark, /v1/words/undo: the journey page's own `word_marks` routes);
                                # v13, v12 plus the finish (UKAI-WATCH-FIRST: POST /v1/study/<site>/<id>/finished,
                                # hello's `watch_first`, the watch report's `studied`, ▶'s + Add: study/cards'
                                # `place: false`)
BUILD = re.compile(r"[0-9]{1,5}(\.[0-9]{1,5}){0,3}\Z")    # hello's `ukai_build`: a manifest version, nothing else (UKAI-STALE)
SAYS = {"auto_record": "ukai_auto_record", "youtube_add": "ukai_youtube_add"}   # hello's field: its setting
SAY = {"on": True, "off": False}        # a setting's value -> hello's say; anything else ("ukai") -> None
GONE = "that job or line doesn't wait for a clip"
NO_LIBRARY = "Surasura has no {name} library: nothing is kept"
NAMES = {"ja": "Japanese", "zh": "Chinese"}
_ONE = threading.Lock()         # one subtitle taken in at a time: two posts of one episode are one item


def libraries():
    """The languages the learner has a library for: those whose library store is on disk (the CLI's own check,
    `cli/contract.py`). Two file looks; a language whose look fails is left out."""
    from app import library_store
    from app.path_utils import get_data_path
    from modules.ukai import subtitles
    found = []
    for language in subtitles.LANGUAGES:
        try:
            if os.path.isfile(library_store.library_db_path(language, get_data_path(language))):
                found.append(language)
        except Exception:                       # (no store here: switched off, or no data folder)
            continue
    return found


def _seconds(value):
    """A clip header's seconds -> a float ≥ 0 and finite, or None."""
    try:
        got = float(value)
    except (TypeError, ValueError):
        return None
    return got if 0 <= got < float("inf") else None


def _keep_warm(client):
    """HIER-P1: Ukai asked its figures — New arrivals' worker stays warm while Ukai is in use (`keep_warm`: its next
    add is counted at once, never after a cold start). A client without it (a test's), or one that fails: nothing."""
    warm = getattr(client, "keep_warm", None)
    if warm is None:
        return
    try:
        warm()
    except Exception:           # (the figures are answered all the same)
        pass


WORD_MAX = 64                   # a word's characters from Ukai's list (its plan's words are short: a cap, not a rule)
MARK_STATUS = {"refused": 400, "busy": 503, "failed": 409}  # `word_marks`' refusals -> Ukai's class's HTTP status


def routes(writer, settings, youtube=None, clips=None, arrivals=None, change=None, services=None, finished=None):
    """The paired routes (and `hello`) for the door's Ukai class. `writer()` -> the open library's writer
    (`moves.Writer`) or None, asked at each call (a language switch gives another); `settings()` -> the settings as
    the window holds them (`placing_rules`, `covers_download`, the YouTube downloader's switch and tick);
    `youtube(urls, release)` hands Ukai's YouTube links to the window's thread (`youtube.run`), or None: no window to
    run them (the route says the downloader isn't here); `clips` Connect's folder for Ukai's jobs (None:
    `connect.browser.folder()`); `arrivals()` -> New arrivals' numbers (`app/qt/arrivals.ArrivalNumbers`, its
    `figures`) or None: no estimates here, an arrival's line keeps no figure; `change(decide)` compares and writes
    settings.json keys in one step (`SettingsService.set_if`), for Ukai's own changes of its options (None: busy);
    `services()` -> the window's `Services` (✓ Known from Ukai's words, written as the word card's) or None: busy;
    `finished(job)` hands a finished video's commands to the window's thread (`qt_youtube.finished`), or None: busy."""
    from app import __version__, door
    from app.connect import browser
    from app.services import word_marks
    from modules.ukai import held as holding, say, score, stats as figures, study, subtitles, watch_log
    from modules.ukai import youtube as links

    def values():
        try:
            got = settings()
            return got if hasattr(got, "get") else {}
        except Exception:
            return {}

    def hello(_call):
        held = values()
        answer = {"app": "surasura", "version": __version__, "contract": CONTRACT, "door": door.VERSION,
                  "languages": libraries(), "covers": held.get("covers_download") is True}
        for field, key in SAYS.items():         # Surasura's say: on / off, or None (Ukai's own box decides)
            got = held.get(key)
            answer[field] = SAY.get(got) if isinstance(got, str) else None
        answer["settings"] = say.view(held)     # v6: both ways, the last change winning (`say.py`)
        answer["watch_first"] = held.get(study.SETTING, True) is not False     # v13: the popup's ✓ line
        answer["ukai_build"] = ukai_build()     # UKAI-STALE: the build in the learner's folder (a stale worker reloads)
        return answer

    def ukai_build():
        try:
            from app.services import ukai_setup
            got = ukai_setup.installed_version()
        except Exception:
            return None
        return got if isinstance(got, str) and BUILD.match(got) else None

    def online_subtitle(call):
        try:
            sub = subtitles.subtitle(call.json())
        except subtitles.Bad as e:
            raise door.RouteError(str(e), "body", 400) from None
        call.note = f"{sub['site']} {sub['video_id']} {sub['language']}"     # (the log line's: the id, no text)
        if sub["language"] not in libraries():                  # U3: only a language the learner has a library for
            raise door.RouteError(NO_LIBRARY.format(name=NAMES[sub["language"]]), "refused", 409)
        held = values()
        if held.get("covers_download") is not True:             # U7: the show's artwork only behind covers' switch
            sub["cover"] = None
        rules = held.get("placing_rules")
        rules = {str(k): v for k, v in rules.items()} if hasattr(rules, "items") else {}
        with _ONE:
            try:
                added, item = subtitles.take_in(writer(), sub, rules)
            except subtitles.Busy as e:
                raise door.RouteError(str(e) or "Surasura is busy: try again later", "busy", 503) from None
        call.note += " · added" if added else " · in already"
        tier = figures.tier_of(writer(), item)          # (W10: where it went, Ukai names it: `✓ Added · 🆕 New arrivals`)
        return dict({"added": bool(added), "item": item}, **({"tier": tier} if tier else {}))

    def jobs(_call):
        return {"jobs": browser.waiting(clips), "settings": say.view(values())}    # (v6: Ukai's options ride along)

    def clip(call):
        job, n = (int(g) for g in call.groups)
        start, end = (_seconds(call.headers.get(h)) for h in ("X-Clip-Start", "X-Clip-End"))
        if start is None or end is None or not start < end:
            call.skip()                 # (read first, as a 404's: the door drains only a small body by itself)
            raise door.RouteError("X-Clip-Start and X-Clip-End must be the clip's seconds", "body", 400)
        try:
            kept = browser.keep_clip(job, n, call.save, start, end, clips)
        except OSError as e:
            raise door.RouteError(f"Surasura couldn't keep the clip ({e.strerror or e})", "busy", 503) from None
        if not kept:
            call.skip()                 # (read first: unread, Windows would reset the socket before the answer)
            raise door.RouteError(GONE, "gone", 404)
        return {}

    def done(call):
        body = call.json()
        failed, rev = body.get("failed") or [], body.get("rev")
        if not isinstance(failed, list) or (rev is not None and (isinstance(rev, bool) or not isinstance(rev, int))):
            raise door.RouteError('the body must be {"failed": [...]}', "body", 400)
        try:
            kept = browser.finish(int(call.groups[0]), failed, clips, rev=rev)
        except OSError as e:
            raise door.RouteError(f"Surasura couldn't end the job ({e.strerror or e})", "busy", 503) from None
        if not kept:
            raise door.RouteError(GONE, "gone", 404)
        return {}

    def stats(call):
        site, video = call.groups
        held = writer()
        answer = None
        if held is not None and getattr(held.opener, "data_dir", None) is not None:
            try:
                numbers = arrivals() if arrivals is not None else None
                client = getattr(numbers, "client", None)
                _keep_warm(client)      # HIER-P1: Ukai in use: New arrivals' worker never cold for its next add
                answer = figures.stats(held, site, video, values(), arrivals=getattr(numbers, "figures", None),
                                       running=runs.running if site == "youtube" else None,
                                       client=client,
                                       kept=holding.default().kept if site == "youtube" else None)
            except sqlite3.Error:       # (the store busy; any other fault is the door's 503 *crashed*, logged)
                answer = None
        if answer is None:              # (no library open, or its store busy: Ukai shows nothing, asks again later)
            raise door.RouteError("No library is open in Surasura", "busy", 503)
        if site == "youtube" and answer.get("removed"):
            answer["can_put_back"] = True               # (v9: Ukai offers ↩ Put back, not Send: `youtube.put_back_route`)
        if (answer.get("in_library") or answer.get("removed")) and answer.get("pending") is None:
            answer["study"] = True                      # (v10: ▶ Study this now, from its own file: `study.py`; W2:
                                                        # the plan stale too, the worker's estimate answers it)
        return dict(answer, settings=say.view(values()))     # (v6: Ukai's options ride along, no request of their own)

    def _marks(call, fn, body):
        """The journey page's own route `fn` (`word_marks.door_route` / `door_undo`) on `body`, the window's services."""
        from app.services import journey_door
        held = services() if services is not None else None
        if held is None:
            raise door.RouteError("Surasura's window isn't ready yet", "busy", 503)
        try:
            return fn(body, journey_door.App(services=held))
        except door.RouteError as e:
            raise door.RouteError(e.message, e.kind, MARK_STATUS.get(e.kind, 400)) from None

    def word_mark(call):
        """ANTICIPATE (a), v12: ✓ Known on one word of the popup's *N new ›* list. {schema: 1, lang, word, mark:
        "known" | ""} -> {done, undo_id}: the journey page's `words/mark` (the window follows, as for the word card's)."""
        body = call.json()
        word, mark = body.get("word"), body.get("mark")
        if not isinstance(word, str) or not word.strip() or len(word) > WORD_MAX or mark not in ("known", ""):
            raise door.RouteError("Surasura couldn't read that word.", "body", 400)
        call.note = f"{body.get('lang')} {mark or 'clear'}"             # (the log line's: no word)
        got = _marks(call, word_marks.door_route, {"lang": body.get("lang"), "marks": [{"word": word, "mark": mark}]})
        return {"done": got["done"], "undo_id": got["undo_id"]}

    def word_undo(call):
        """Its ↩: {schema: 1, lang, undo_id} -> {done}: that write put back (`words/undo`), never another one."""
        body = call.json()
        return _marks(call, word_marks.door_undo, {"lang": body.get("lang"), "undo_id": body.get("undo_id")})

    runs = links.LinkRuns()                     # one set: an automatic add's report waits while its link runs
    study.SEND.update(start=youtube, runs=runs)     # ▶'s 🃏 on a YouTube video: the Send's own run (UKAI-SCORE §8.4)
    risk_get, risk_post = links.risk_routes(values, change)
    return {"GET /v1/youtube/risk": risk_get, "POST /v1/youtube/risk": risk_post,
            "GET /v1/hello": hello, "POST /v1/online-subtitle": online_subtitle,
            "POST /v1/youtube": links.route(writer, values, youtube, runs),
            "POST /v1/youtube/watched": links.watched_route(writer, values, runs),
            "POST /v1/youtube/put-back": links.put_back_route(writer),
            "POST /v1/watch-log": watch_log.route(libraries), "POST /v1/settings": say.route(change),
            "GET /v1/jobs": jobs, "POST /v1/words/mark": word_mark, "POST /v1/words/undo": word_undo,
            r"POST /v1/jobs/(\d{1,9})/clips/(\d{1,5})": clip, r"POST /v1/jobs/(\d{1,9})/done": done,
            r"GET /v1/stats/(netflix|disneyplus|youtube)/([A-Za-z0-9_-]{1,64})": stats,
            **score.routes(writer, settings, arrivals, libraries, study.SCORES),
            **study.routes(writer, arrivals, study.SCORES),
            **study.finished_route(writer, values, finished)}
