# SPDX-License-Identifier: GPL-3.0-or-later
"""▶ on a YouTube line in the journey (LINE-SOUND, 3.1; Sonic 2026-12-26): the video's own sound, brought in once and
kept (`app.line_sounds`), so any of its lines plays. Qt-free.

- **What leaves this computer:** one YouTube video's sound (never its picture), and, for a transcript that keeps whole
  seconds only, its one caption track read again for the lines' finer times: the downloader's own yt-dlp
  (`downloader.fetch_play_sound`, `fetch_captions`), paced and held as every YouTube call (`app/youtube_hold.py`), no
  sign-in, no cookies. Only while the downloader is on, the YouTube risk tick given and SETTING on (`allowed`).
- **On the press** (`door_route`, the page's `line/sound`): any YouTube title in the library. The answer is the kept
  sound's place and the line's start and end; while the sound is still coming, `wait` — the page asks again, so a long
  video on a slow line ends in the line all the same — or the reason in plain words. The learner's first ▶ may fetch
  yt-dlp itself, as their first download does.
- **In the background** (`keep`, the window's own thread: `Chores`; T2, below normal): the titles in NOW, in the study
  order, one at a time, PAUSE_S apart; on the scheduler's turn (`gentle.hold(KIND)`), never beside a YouTube run or a
  Generate, never on a metered connection or on battery, never yt-dlp's first download. A ▶ or a learner's own YouTube
  run stops the one under way at once; it comes again. It never lets a sound go that is still in NOW, nor
  a line Ukai recorded: full, it stops. A sound it had no room for is asked for again only once it would fit, the
  titles after it meanwhile. YouTube's bot check or no
  internet: it looks again LOOK_S on, which asks YouTube nothing while the hold runs. FAILS_MOST videos in a row
  turned away: REST_S of quiet.
- **A video just heard** (`hearing.py`) had its sound here already: kept (`keep_heard`), never fetched twice.
"""
import os
import pathlib
import shutil
import threading
import time

from app import line_sounds, path_utils, youtube_hold
from modules.youtube_downloader import downloader as core
from modules.youtube_downloader import ytdlp_manager

SETTING = line_sounds.SETTING
KIND = "line-sound"             # the scheduler's kind (`gentle.BACKGROUND`)
ANSWER_S = 20.0                 # a press's answer at the latest: the sound, why not, or `wait` (the page asks again)
PAUSE_S = 30.0                  # between two sounds in the background (PROVISIONAL)
TURN_S = 15.0                   # its turn, or a run beside it: asked again then
LOOK_S = 5 * 60.0               # offline, YouTube's hold, metered, on battery, nothing to fetch: looked again then
REST_S = 60 * 60.0              # after FAILS_MOST failures in a row, or a full store
FAILS_MOST = 3
AGAIN_S = 7 * 24 * 3600         # a video with no sound to be had is asked again by itself after a week,
AGAIN_FAILED_S = 24 * 3600      # one that failed for a reason not known after a day
ROOM_S = 40 * 10 ** 6           # room under the cap before a background sound is asked for (2–16 MB measured)
DISK = 1 << 30                  # bytes the disk keeps free
BUSY = ("generate", "youtube", "transcribe")

NO_ROOM, NO_TOOL, STOPPED = "no-room", "no-tool", "stopped"     # beside `downloader.Unfetched`'s kinds
# What a press that can't play says (PROVISIONAL words)
WHY = {
    core.OFFLINE: "No internet just now: press ▶ again later.",
    core.GONE: "This video is gone from YouTube.",
    core.NO_SOUND: "YouTube has no sound for this video in your language.",
    core.TOO_LONG: "This video's sound took too long: press ▶ again later.",
    core.FAILED: "YouTube didn't give its sound just now: press ▶ again later.",
    NO_ROOM: "There isn't room on this PC for its sound.",
    NO_TOOL: "yt-dlp couldn't be downloaded: check your internet, then press ▶ again.",
    STOPPED: "Surasura is closing.",
}
OFF = "▶ on YouTube lines is off: turn it on in Settings, Tools, YouTube."
TRANSLATED = "This line is YouTube's translation: nobody says it in the video."
NO_TIME = "This line has no time in its file, so there's nothing to play."
GONE_LINE = "Surasura can't find that line in its file now: the journey may be older than your library."
BUSY_NOW = "Your library is busy just now: press ▶ again in a moment."
UNREAD = "Surasura couldn't read that."


def allowed(settings):
    """The downloader on, its risk tick given (the learner's yes), and this on."""
    settings = settings or {}
    return (bool(settings.get("enable_youtube_transcripts", True)) and settings.get("youtube_risk_acknowledged") is True
            and settings.get(SETTING, True) is True)


def allowed_now():
    """`allowed` by the settings on disk: does the page show ▶ on a YouTube line (`journey_door.hello`)?"""
    from app import settings_manager
    return allowed(settings_manager.load_settings())


# --- one fetch a video, whoever asks -------------------------------------------------------------------------------- #
class _Fetch:
    """A video's sound on its way: `pressed` once a ▶ waits for it (the background's own stops for a press; one a press
    waits for never does). `done` set: it is kept (`why` None), or `why` (a kind) and `say` (the hold's own words)."""

    def __init__(self, language, video, pressed):
        self.language, self.video, self.pressed = language, video, pressed
        self.done, self.why, self.say = threading.Event(), None, ""


_lock = threading.Lock()
_fetches = {}                   # (language, video) -> its _Fetch while it runs
_closing = threading.Event()    # the window's quit: every fetch ends


def _claim(language, video, pressed):
    """-> (the video's _Fetch, whether it is new: the caller runs it)."""
    with _lock:
        held = _fetches.get((language, video))
        if held is not None:
            held.pressed = held.pressed or pressed
            return held, False
        made = _fetches[(language, video)] = _Fetch(language, video, pressed)
        return made, True


def _over(fetch):
    """The fetch ended: its place given back, and whoever waits for it told."""
    with _lock:
        if _fetches.get((fetch.language, fetch.video)) is fetch:
            del _fetches[(fetch.language, fetch.video)]
    fetch.done.set()


def _pressed_beside(fetch):
    with _lock:
        return any(f.pressed and f is not fetch for f in _fetches.values())


def _run(fetch, settings, transcript, stays=(), yields=lambda: False):
    """The sound fetched and kept; `fetch` told how it went. `settings()` the settings now; `transcript` the title's
    file (its sidecar says whether finer times are needed); `stays`: what a background sound never takes the place of;
    `yields()`: a run of the learner's own a background fetch stops for. Never raises."""
    language, video, here = fetch.language, fetch.video, None

    def stop():
        return _closing.is_set() or not allowed(settings()) or \
            (not fetch.pressed and (_pressed_beside(fetch) or yields()))
    try:
        waits = youtube_hold.held()
        said = youtube_hold.words(waits) if waits else None
        if said is None:
            waits = youtube_hold.backed_off(video)
            said = youtube_hold.video_words(waits) if waits else None
        if said is not None:
            raise core.Unfetched(core.HELD, said)
        if not ytdlp_manager.is_available() and (not fetch.pressed or not ytdlp_manager.ensure_available(lambda *_a: None)):
            raise core.Unfetched(NO_TOOL)
        os.makedirs(line_sounds.root(), exist_ok=True)
        if shutil.disk_usage(line_sounds.root()).free < DISK:
            raise core.Unfetched(NO_ROOM)
        here = line_sounds.run_folder()
        below = not fetch.pressed
        sound = core.fetch_play_sound(core.url_of(video), here, language, video, should_stop=stop, below=below)
        lines = None
        if not line_sounds.fine_times(line_sounds.sidecar(transcript)):
            lines = core.fetch_captions(here, video, language, should_stop=stop, below=below)
        if line_sounds.keep_in_room(language, video, sound, lines, stays=() if fetch.pressed else stays,
                                    recordings=fetch.pressed) is None:
            line_sounds.too_large(language, video, os.path.getsize(sound))
            raise core.Unfetched(NO_ROOM)
    except core.Unfetched as u:
        fetch.why, fetch.say = u.kind, u.say
        print(f"YouTube: {video}'s sound: {u.kind}: {u.say}")      # (the page says it in plain words; the log keeps YouTube's)
    except ytdlp_manager.Stopped:
        fetch.why = STOPPED
    except Exception as e:
        print(f"YouTube: {video}'s sound couldn't be kept: {e!r}")
        fetch.why = core.FAILED
    finally:
        if here:
            shutil.rmtree(here, ignore_errors=True)
        if fetch.why in (core.GONE, core.NO_SOUND, core.FAILED, core.TOO_LONG):
            try:
                line_sounds.failed(language, video, fetch.why)
            except OSError:
                pass
        _over(fetch)


# --- the press ------------------------------------------------------------------------------------------------------ #
def video_of(rel_path):
    """The YouTube video a title's transcript is of, by its name -> its id, or None."""
    found = path_utils._YOUTUBE_ID_RE.search(os.path.splitext(os.path.basename(str(rel_path)))[0])
    return found.group(1) if found else None


def _title(language, item):
    """The library's title `item` -> (its transcript's file, its video's id). Raises door.RouteError."""
    from app import door
    from app.services import play
    rel = play.item_path(language, item, BUSY_NOW)
    video = video_of(rel) if rel else None
    if video is None:
        raise door.RouteError(GONE_LINE, "gone")
    return os.path.join(path_utils.get_data_path(language), *rel.split("/")), video


def door_route(body, app, answer_s=ANSWER_S):
    """`line/sound` {lang, item, text}: ▶ on a YouTube line -> {found: [the sound's file URI, start, end]} (seconds), or
    {wait: true} while its sound is on its way (the page asks again); refused in plain words (WHY, the hold's own)."""
    from app import door, settings_manager
    from app.zh_script import effective
    language, item, text = body.get("lang"), body.get("item"), body.get("text")
    if language not in ("ja", "zh") or type(item) is not int or not isinstance(text, str) or not 0 < len(text) <= 2000:
        raise door.RouteError(UNREAD, "refused")
    settings = settings_manager.load_settings()
    if not allowed(settings):
        raise door.RouteError(OFF, "off")
    transcript, video = _title(language, item)
    if line_sounds.translated(transcript):
        raise door.RouteError(TRANSLATED, "refused")
    script = effective(language, settings.get("zh_script"))
    side = line_sounds.sidecar(transcript)
    if line_sounds.span(transcript, language, text, {}, script) is None:    # (before anything is downloaded for it)
        raise door.RouteError(NO_TIME if not side.get("cues") else GONE_LINE, "refused")
    sound = line_sounds.path_of(language, video)
    if sound is None:
        fetch, new = _claim(language, video, True)
        if new:
            from app.services import window_idle
            try:
                window_idle.thread(_run, name="line-sound-press", tier=window_idle.T1,
                                   args=(fetch, settings_manager.load_settings, transcript)).start()
            except Exception:                                   # (no thread to be had: the next press asks anew)
                fetch.why = core.FAILED
                _over(fetch)
                raise
        until = time.monotonic() + answer_s
        while not fetch.done.wait(0.25):
            if app.closing():
                raise door.RouteError(WHY[STOPPED], "closed")
            if time.monotonic() >= until:
                return {"wait": True}
        if fetch.why == STOPPED and not _closing.is_set():      # (the background's, stopped as this press came)
            return {"wait": True}
        if fetch.why is not None:
            raise door.RouteError(fetch.say if fetch.why == core.HELD else WHY.get(fetch.why, WHY[core.FAILED]), "failed")
        sound = line_sounds.path_of(language, video)
        if sound is None:
            raise door.RouteError(WHY[core.FAILED], "failed")
    line_sounds.played(sound)
    start, end = line_sounds.span(transcript, language, text,
                                  line_sounds.fine_times(side, line_sounds.record(language, video)), script)
    return {"found": [pathlib.Path(sound).as_uri(), start, end]}


# --- the background ------------------------------------------------------------------------------------------------- #
FETCHED, FAIL, WAIT, LATER, FULL = "fetched", "fail", "wait", "later", "full"


def wanted(language, now=None):
    """The YouTube titles in NOW whose sound isn't kept, in the study order -> ([(the transcript's file, the video)],
    every one of NOW's as the store names it: what stays, a title whose file is away just now too). None: the library
    can't be read now."""
    from app import library_store
    now = time.time() if now is None else now
    data_dir = path_utils.get_data_path(language)
    if library_store.check_mode(language, data_dir)[0] != "store":
        return None
    store = library_store.open_store(language, data_dir, path_utils.get_user_files_path(language), role="reader")
    if store is None:
        return None
    with store:
        rels = store.conn.execute("SELECT rel_path, availability FROM items WHERE tier = 'now' AND source_type = 'youtube' "
                                  "ORDER BY ord, id").fetchall()
    try:
        there = set(os.listdir(line_sounds.root()))
    except OSError:
        there = set()
    out, stays, seen = [], set(), set()
    for rel, availability in rels:
        video = video_of(rel)
        if video is None:
            continue
        name = f"{language}-{video}"
        stays.add(name)
        if availability != "available" or name in seen:
            continue
        seen.add(name)
        if name + ".json" in there:                             # (kept, or a note of why it couldn't be)
            if line_sounds.path_of(language, video):
                continue
            note = line_sounds.record(language, video)
            again = AGAIN_FAILED_S if note.get("failed") in (core.FAILED, core.TOO_LONG) else AGAIN_S
            if note.get("failed") and 0 <= now - (note.get("at") or 0) < again:
                continue
        out.append((os.path.join(data_dir, *rel.split("/")), video))
    return out, stays


def _says(transcript):
    """Has the title a line its video says at a known time? (Else its sound is no use: never asked for.)"""
    return bool(line_sounds.sidecar(transcript).get("cues")) and not line_sounds.translated(transcript)


def _learners(registry):
    """Is a YouTube run the learner asked for live, waiting or going?"""
    return any(view.kind in ("youtube", "transcribe") and not view.automatic for view in registry.live())


def attempt(settings, registry, hold=None, metered=None, battery=None):
    """One look (`keep`'s) -> FETCHED, FAIL (one couldn't be had), WAIT (its turn), LATER (nothing to do now) or FULL.
    `settings()`: the settings now."""
    now = settings()
    if not allowed(now) or not ytdlp_manager.is_available() or youtube_hold.held():
        return LATER
    if hold is None:
        from app.services import gentle
        hold = gentle.hold
    if hold(KIND) or any(view.kind in BUSY for view in registry.live()):
        return WAIT
    from app.connect import power
    if (battery or power.on_battery)() or (metered or power.metered)():
        return LATER                                            # (a sound under way as the plug is pulled goes on)
    language = now.get("target_language") or "ja"
    found = wanted(language)
    if not found or not found[0]:
        return LATER
    titles, stays = found
    title, large = None, False
    for path, video in titles:
        if youtube_hold.backed_off(video) or not _says(path):
            continue
        need = line_sounds.record(language, video).get("bytes") or 0        # (it was here once and found no room)
        if line_sounds.room(max(ROOM_S, need), stays=stays, recordings=False):
            title = path, video
            break
        if need <= ROOM_S:
            return FULL
        large = True
    if title is None:
        return FULL if large else LATER
    fetch, new = _claim(language, title[1], False)
    if not new:
        return WAIT                                             # (a ▶ is fetching it)
    _run(fetch, settings, title[0], stays=stays, yields=lambda: _learners(registry))
    if fetch.why is None:
        return FETCHED
    return {STOPPED: WAIT, core.HELD: LATER, core.OFFLINE: LATER, NO_TOOL: LATER, NO_ROOM: FULL}.get(fetch.why, FAIL)


def keep(settings, registry, stop):
    """(The window's own thread: `Chores`.) `attempt` again and again until `stop` (a threading.Event) is set."""
    line_sounds.sweep()
    fails = 0
    while not stop.is_set():
        try:
            outcome = attempt(settings, registry)
        except Exception as e:
            print(f"YouTube: the sounds' look failed: {e!r}")
            outcome = LATER
        fails = fails + 1 if outcome == FAIL else 0 if outcome == FETCHED else fails
        rest = {FETCHED: PAUSE_S, FAIL: PAUSE_S, WAIT: TURN_S, FULL: REST_S}.get(outcome, LOOK_S)
        if fails >= FAILS_MOST:
            fails, rest = 0, REST_S
        stop.wait(rest)


def start(settings, registry):
    """`keep` on its own thread -> its stop (`close`)."""
    from app.services import window_idle
    _closing.clear()
    window_idle.thread(keep, name=KIND, tier=window_idle.T2, args=(settings, registry, _closing)).start()


def close():
    """The window's quit: the background ends, and every fetch with it (its yt-dlp within a poll)."""
    _closing.set()


# --- a video just heard --------------------------------------------------------------------------------------------- #
def keep_heard(settings, language, video, sound):
    """`hearing.py` heard this video: its sound, already here, kept for its lines' ▶ (its words' times are Anki Miner's,
    in the transcript) while this is on and there is room without letting another go. Never raises."""
    try:
        if allowed(settings) and line_sounds.path_of(language, video) is None and \
                line_sounds.size()[0] + os.path.getsize(sound) <= line_sounds.CAP_BYTES:
            line_sounds.keep(language, video, sound)
    except Exception as e:
        print(f"YouTube: {video}'s heard sound wasn't kept: {e!r}")
