"""YouTube's bot check, met once, holds every YouTube download for a while (15 minutes, growing to a day when it comes
back) — one request YouTube turned away holds only its video, briefly — and one YouTube call at a time, a little
apart (Yt-B, 3.0.1; Sonic 2026-11-12: "will this hit from my own network and then will I have issues in the future
with too many requests?").

Every YouTube download Surasura makes runs on the learner's own computer, from their own address: the YouTube
downloader's yt-dlp (transcripts, setup's first videos, a playlist's rest, Preview, the cue backfill) and Connect's
video for a YouTube title (Anki Miner's `fetch`). YouTube answers too many requests from one address without a sign-in
with "Sign in to confirm you're not a bot" or HTTP 429, and asking again straight away only makes that last longer. So:

- `refused(text)`: does yt-dlp's (or Anki Miner's) output say YouTube's bot check turned the computer away ("Sign in
  to confirm you're not a bot"), or YouTube limited the whole session for up to an hour (`LIMITED`)? Only on a line
  that isn't a warning (HOLD-WHY, the lead 2026-12-18: one caption track's HTTP 429 held all of YouTube for a day,
  with YouTube asking nothing of the computer). An age check ("Sign in to confirm your age") is a video's own and
  never one.
- `hold()`: a refusal holds every YouTube call from then, STEPS_S long: 15 minutes, then 1 h, 4 h and a day (the cap,
  HOLD_S) each time the bot check comes back within a day of the last bot check's hold's end; the session limit
  alone, LIMITED_S (an hour, as YouTube says), outside those steps — a refusal met during a hold never lengthens it;
  `held()` -> the hold's end while it runs, else None; `words(until)`: it said, with when it tries again.
- `busy(text)`: YouTube turned one request away (HTTP 429, too many requests, its session rate limit) — never the bot
  check: `back_off(video)` holds that video alone for VIDEO_S, every other video goes on; `backed_off(video)` -> its
  end while it runs; `video_words(until)`.
- (HOLD-WHY s3, Sonic 2026-12-18) both waits that end by themselves — a video's, the session limit's hour — are said
  short (a glyph, a few words: `soon` reads them back) and asked again by themselves once over, one call a wait: the
  YouTube window's runs at `again_at`'s end (`qt_window._again`), Connect's episode at its next look (`runner.download`).
  The bot check's hold never: asking sooner lengthens it.
- `turn(should_stop)`: one YouTube call at a time on this computer (the `youtube` lock, `app/locks.py`: the window,
  Preview's child and Connect alike), at least GAP_S after the last one ended. Inside a turn the caller checks
  `held()` first and calls `hold()` on a refusal, so both writes happen under the lock.

The record: `<persistent>/youtube_hold.json` {"until", "since", "last"} (epoch seconds), "strikes" (holds in a row),
"said": the refusal's own lines that began the hold (`refusal_lines`; HOLD-WHY), also written in the app's log as the
hold begins, "kind" (BOT_CHECK or SESSION), "bot_until" (the last bot check's hold's end: the steps' clock) and "videos" {id: {"until", "said"}} (the videos waiting on their own). One
missing or unreadable is no hold — a broken file never stops YouTube for good — and an end more than HOLD_S away (the
clock was moved) is none either. bilibili.tv is another site and never held here.

bilibili.com (BILIBILI, 3.0.27; Sonic 2026-12-08) is held the same way, on its own: every function takes `site`
(`BILIBILI`), whose record is `bilibili_hold.json`, whose turn is the `bilibili` lock and whose refusal is HTTP 412
(its own) or 429 — signed-in calls tie every request to the learner's account. A hold of one site never stops the
other.

Standard library only; no Qt.
"""
import contextlib
import json
import os
import re
import time

from app import locks, path_utils

HOLD_S = 24 * 60 * 60           # the longest hold of every YouTube call (STEPS_S's cap)
# (HOLD-WHY, the lead 2026-12-18) a hold's length: the first, then each time the bot check comes back within HOLD_S of
# the last hold's end (PROVISIONAL)
STEPS_S = (15 * 60, 60 * 60, 4 * 60 * 60, HOLD_S)
LIMITED_S = 60 * 60             # YouTube's session limit ("for up to an hour") holds every YouTube call this long
VIDEO_S = 15 * 60               # one video YouTube turned away (`busy`) waits this long (PROVISIONAL)
VIDEOS_KEPT = 50                # the videos waiting kept in the record at most (the ended ones dropped first)
SLACK_S = 60 * 60               # an end this much past a day away still holds (the clock set back a little)
GAP_S = 2.0                     # the least time between two YouTube calls on this computer
LOCK = "youtube"
NAME = "youtube_hold.json"

# yt-dlp's words for YouTube's bot check turning the computer away (and Anki Miner's, which passes them on). "Sign in
# to confirm your age" is a video's age check: it holds nothing.
REFUSED = re.compile(r"not a bot|confirm you.?re not", re.I)
# (HOLD-WHY s2, the lead 2026-12-18) yt-dlp's words for YouTube limiting the whole session — the address, or the
# account — "for up to an hour" (YouTube's own reason, "This content isn't available, try again later", then yt-dlp's
# "… has been rate-limited by YouTube for up to an hour"): every YouTube call held LIMITED_S, never one video's wait
LIMITED = re.compile(r"rate-limited by YouTube|content isn.?t available, try again later", re.I)
BOT_CHECK, SESSION = "bot check", "session limit"       # a YouTube hold's "kind"
# yt-dlp's words for YouTube turning one request away (a video's page, its captions): that video waits (`back_off`)
BUSY = re.compile(r"HTTP Error 429|too many requests|rate[- ]?limit", re.I)

# (HOLD-WHY, 2026-12-18: a hold began 1.3 s after Ukai's add, and the output that began it was written over by the next
# run's log: YouTube's refusal couldn't be told from a misread) a hold keeps the refusal's own lines, at most this
# many, each cut to this many characters
SAID_LINES = 3
SAID_CHARS = 300

HEAD = "YouTube asked to prove this computer isn't a bot"
# PROVISIONAL (learner-visible): the one sentence every YouTube path says while a hold runs
WORDS = HEAD + ", so every YouTube download waits until {when} (asking again sooner makes it last longer)."

# (BILIBILI) bilibili.com, the mainland site, signed in as the learner: its own record, lock, refusal and words
YOUTUBE, BILIBILI = "youtube", "bilibili.com"
NAMES = {YOUTUBE: NAME, BILIBILI: "bilibili_hold.json"}
LOCKS = {YOUTUBE: LOCK, BILIBILI: "bilibili"}
# yt-dlp's words for bilibili.com turning the computer away: HTTP 412 (its risk control) or 429. A video's own
# trouble (gone, members only) and the "only available when logged in" warning hold nothing.
_REFUSED = {YOUTUBE: re.compile(f"{REFUSED.pattern}|{LIMITED.pattern}", re.I),
            BILIBILI: re.compile(r"HTTP Error 41[2]|HTTP Error 429|Precondition Failed|too many requests|"
                                 r"rate[- ]?limit", re.I)}
BILIBILI_HEAD = "bilibili.com turned this computer's requests away"
_WORDS = {YOUTUBE: WORDS,   # PROVISIONAL (learner-visible), as YouTube's
          BILIBILI: BILIBILI_HEAD + ", so every bilibili.com download waits until {when} (asking again sooner makes "
                                    "it last longer)."}
_VERBS = {YOUTUBE: "YouTube download", BILIBILI: "bilibili.com download"}
# (HOLD-WHY s3, Sonic 2026-12-18: "they should have the ability to try again soon anyway. what we don't want is
# clutter in the UI") a glyph and a few words: both waits end by themselves, and what waited is asked again then
LIMITED_HEAD = "⏳ YouTube: every download waits"
# the session limit's hold (`LIMITED`)
LIMITED_WORDS = LIMITED_HEAD + " until {when}"
VIDEO_HEAD = "⏳ This video: YouTube said wait"
# a video waiting on its own (`back_off`)
VIDEO_WORDS = VIDEO_HEAD + " — again at {when}"


def _on(site):
    """The keyword a helper is asked with for `site`: none for YouTube's (its calls as before)."""
    return {} if site == YOUTUBE else {"site": site}


class Stopped(Exception):
    """A turn waited for was given up: `should_stop()` turned true."""


def _lines(text):
    """`text`'s lines a refusal is read from: every one but a warning's (yt-dlp's `WARNING:` — one client's bot check
    while another answered, one caption track's trouble: never the computer turned away)."""
    return [line for line in str(text or "").splitlines() if not line.lstrip().upper().startswith("WARNING:")]


def refused(text, site=YOUTUBE):
    return any(_REFUSED[site].search(line) for line in _lines(text))


def busy(text):
    """Did YouTube turn one request away (`BUSY`), on a line that isn't a warning? (Its bot check is `refused`.)"""
    return any(BUSY.search(line) for line in _lines(text))


def refusal_lines(text, site=YOUTUBE, words=None):
    """The lines of `text` (yt-dlp's stderr, Anki Miner's failure) that say `site` turned the computer away (`words`:
    another pattern's, `BUSY` for a video) -> a list
    kept with the hold: never a warning, a traceback or a path line beside them; at most SAID_LINES, each cut to
    SAID_CHARS around the refusal's words, the home folder written `~` (a cookies file's place is taken out by the
    caller, `downloader._quiet`)."""
    home = os.path.expanduser("~").rstrip("\\/")
    # (either slash, any case: Windows says one folder many ways)
    mine = re.compile("[\\\\/]+".join(map(re.escape, re.split(r"[\\/]+", home))), re.I) if len(home) > 1 else None
    words = words or _REFUSED[site]
    lines = []
    for line in _lines(text):
        if words.search(line):
            line = line.strip()
            if mine is not None:
                line = mine.sub("~", line)
            found = words.search(line)              # (its words always in — a long line cut around them —, unless
            start = found.start() if found else 0   # they were in the home folder's name, now `~`)
            start = 0 if start < SAID_CHARS // 2 else max(0, min(start - SAID_CHARS // 4, len(line) - SAID_CHARS))
            lines.append(line[start:start + SAID_CHARS])
            if len(lines) == SAID_LINES:
                break
    return lines


def _path(site=YOUTUBE):
    return os.path.join(path_utils.get_persistent_user_data_path(), NAMES[site])


def _read(tries=5, site=YOUTUBE):
    """The record -> a dict ({} when there is none, or it is broken), or None when it couldn't be read (a scanner
    holding it: read again `tries` times, 0.1 s apart, first): a writer then leaves it as it is, never writing over a
    hold it didn't see."""
    for attempt in range(tries):
        try:
            with open(_path(site), encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (FileNotFoundError, ValueError):
            return {}
        except OSError:
            if attempt < tries - 1:
                time.sleep(0.1)
    return None


def _write(data, site=YOUTUBE):
    path = _path(site)
    temp = f"{path}.{os.getpid()}.tmp"              # each program's own: two installs never share one
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f)
    for attempt in range(5):                # a reader holding it for a moment (a virus scanner) waited out
        try:
            os.replace(temp, path)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.1)


def _number(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def held(now=None, site=YOUTUBE):
    """The end of `site`'s hold running now (epoch seconds), or None."""
    now = time.time() if now is None else now
    until = _number((_read(**_on(site)) or {}).get("until"))
    return until if until is not None and now < until <= now + HOLD_S + SLACK_S else None


def hold(now=None, site=YOUTUBE, said=""):
    """YouTube refused: every YouTube call waits from now -> the hold's end: STEPS_S's first, the next each time the
    bot check comes back within HOLD_S of the last one's hold's end (`strikes`, `bot_until`); YouTube's session limit
    with no bot check beside it (`_kind`): LIMITED_S, the steps left as they are. One already running stays as it is (a refusal met
    during it never lengthens it, nor changes its lines). `said`: the refusal's text, whose own lines
    are kept with a new hold (`refusal_lines`) and written in the app's log, so a hold can always be checked later. A
    record that can't be written is logged by the caller's own except: the run stops there all the same."""
    now = time.time() if now is None else now
    running = held(now, site)
    if running is not None:
        return running
    data = _read(**_on(site)) or {}         # (unreadable after its tries: the hold matters more than `last`)
    lines, kind = refusal_lines(said, site), _kind(said, site)
    last = _number(data.get("bot_until", data.get("until")))    # (a record from before HOLD-WHY s2: its one end)
    if kind == SESSION:
        until = now + LIMITED_S
        data.update(until=until, since=now, said=lines, kind=kind, bot_until=last)
        number = kind
    else:
        strikes = _number(data.get("strikes"))
        strikes = int(strikes) if strikes and last is not None and now - last < HOLD_S else 0
        until = now + STEPS_S[min(max(strikes, 0), len(STEPS_S) - 1)]
        data.update(until=until, since=now, said=lines, strikes=strikes + 1, kind=kind, bot_until=until)
        number = strikes + 1
    _write(data, **_on(site))
    path_utils.write_app_log(f"{site} hold {number} until {_stamp(until)}, begun by: "
                             f"{' | '.join(lines) or '(no line given)'}")
    return until


def _kind(said, site=YOUTUBE):
    """A YouTube refusal's kind: SESSION when its lines say only the session limit (`LIMITED`), else BOT_CHECK (the bot
    check, or no line given: the longer); bilibili.com's is always BOT_CHECK (its own steps)."""
    lines = _lines(said)
    if site == YOUTUBE and any(LIMITED.search(line) for line in lines) and \
            not any(REFUSED.search(line) for line in lines):
        return SESSION
    return BOT_CHECK


def _stamp(when):
    return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(when))


def _videos(data, now):
    """The record's videos still waiting at `now` -> {id: {"until", "said"}} (a broken entry, or an ended one, none)."""
    videos = data.get("videos") if isinstance(data, dict) else None
    return {str(k): v for k, v in (videos.items() if isinstance(videos, dict) else ())
            if isinstance(v, dict) and (_number(v.get("until")) or 0) > now}


def backed_off(video, now=None):
    """The end of YouTube video `video`'s own wait (`back_off`) running now, or None."""
    now = time.time() if now is None else now
    until = _number(_videos(_read() or {}, now).get(str(video), {}).get("until")) if video else None
    return until if until is not None and now < until <= now + VIDEO_S + SLACK_S else None


def back_off(video, now=None, said=""):
    """YouTube turned one request for `video` away (`busy`): that video alone waits VIDEO_S from now -> its end (one
    waiting already keeps its end); its lines kept and logged as a hold's are. None when the record can't be read
    (never written over: a hold in it kept)."""
    now = time.time() if now is None else now
    data = _read()
    if data is None or not video:
        return None
    videos = _videos(data, now)
    if str(video) in videos:
        return _number(videos[str(video)]["until"])
    lines = refusal_lines(said, YOUTUBE, BUSY)
    videos[str(video)] = {"until": now + VIDEO_S, "since": now, "said": lines}
    data["videos"] = dict(sorted(videos.items(), key=lambda kv: _number(kv[1].get("until")) or 0)[-VIDEOS_KEPT:])
    _write(data)
    path_utils.write_app_log(f"youtube video {video} waits until {_stamp(now + VIDEO_S)}, turned away by: "
                             f"{' | '.join(lines) or '(no line given)'}")
    return now + VIDEO_S


_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def _when(until):
    end = time.localtime(until)
    return f"{_DAYS[end.tm_wday]} at {time.strftime('%H:%M', end)}"


def _at(until, now=None):
    """(HOLD-WHY s3) A short wait's end: "21:42" today, "Thursday 21:42" on another day (the computer's own clock)."""
    end, today = time.localtime(until), time.localtime(time.time() if now is None else now)
    clock = time.strftime('%H:%M', end)
    return clock if end[:3] == today[:3] else f"{_DAYS[end.tm_wday]} {clock}"


def words(until, site=YOUTUBE):
    """The hold said, with when it ends: "Thursday at 21:42" (the computer's own clock) — the same words all through
    the hold, so Connect's Needs you counts it once; YouTube's session limit (the record's "kind") as itself."""
    if site == YOUTUBE:
        data = _read() or {}
        if data.get("kind") == SESSION and _number(data.get("until")) == until:
            return LIMITED_WORDS.format(when=_at(until))
    return _WORDS[site].format(when=_when(until))


def video_words(until):
    """A video waiting on its own (`back_off`) said, with when it is asked again."""
    return VIDEO_WORDS.format(when=_at(until))


def soon(text):
    """(HOLD-WHY s3) Does this line say a wait that ends by itself within the hour — a video's own (`back_off`) or the
    session limit's (`LIMITED`)? What waited is asked again by itself once it is over (`again_at`); never the bot
    check's hold, which asking sooner only makes longer."""
    return any(head in str(text or "") for head in (VIDEO_HEAD, LIMITED_HEAD))


def again_at(since, now=None):
    """(HOLD-WHY s3) The end of the last wait begun at or after `since` that ends by itself — a video YouTube turned
    away (`back_off`), or the session limit (`hold`, SESSION) -> epoch seconds (one already over: its end, asked at
    once), or None (none begun since, or the bot check's hold runs: its own steps, never asked sooner). One call at its end is the one
    retry per wait: a video turned away again waits anew."""
    now = time.time() if now is None else now
    data = _read() or {}
    videos = data.get("videos") if isinstance(data.get("videos"), dict) else {}
    ends = [_number(v.get("until")) for v in videos.values()      # (one ended mid-run too: asked at once, review S3)
            if isinstance(v, dict) and (_number(v.get("since")) or 0) >= since]
    running = held(now)
    if running is not None:
        if data.get("kind") != SESSION or (_number(data.get("since")) or 0) < since:
            return None
        ends.append(running)
    ends = [e for e in ends if e is not None and e <= now + LIMITED_S + SLACK_S]
    return max(ends) if ends else None


def is_words(text):
    """Is this line (or the end of one) a hold's own sentence (either site's)?"""
    return any(head in str(text or "") for head in (HEAD, LIMITED_HEAD, BILIBILI_HEAD))


def _wait(seconds, should_stop):
    end = time.monotonic() + seconds
    while True:
        if should_stop is not None and should_stop():
            raise Stopped()
        left = end - time.monotonic()
        if left <= 0:
            return
        time.sleep(min(0.25, left))


def _gap(site=YOUTUBE):
    """The seconds still to wait since the last call to `site` ended (at most GAP_S: a clock set back never waits
    longer)."""
    last = _number((_read(1, **_on(site)) or {}).get("last"))
    return 0.0 if last is None else max(0.0, min(GAP_S, last + GAP_S - time.time()))


@contextlib.contextmanager
def turn(should_stop=None, verb=None, on_wait=None, site=YOUTUBE):
    """One YouTube call: GAP_S since the last call ended waited out BEFORE the `youtube` lock is taken — so a
    program that just let go doesn't win it straight back from one waiting — then taken (waited for, asking
    `should_stop()` every quarter second -> Stopped; `on_wait(the holder's verb)` once, when another program holds
    it), and the gap looked at again; the call's end recorded as it lets go. `site`: whose turn (BILIBILI: its own
    lock and record, never YouTube's)."""
    taken, said, lock = None, False, LOCKS[site]
    verb = verb or _VERBS[site]
    while True:
        _wait(_gap(**_on(site)), should_stop)
        try:
            taken = locks.take(lock, verb)
        except locks.Busy:
            if locks.unopenable(lock):          # (a folder it can't write: no one holds it — the call goes)
                break
            if on_wait is not None and not said:
                said = True
                holder = locks.read_holder(lock) or {}
                try:
                    on_wait(str(holder.get("verb") or f"another {_VERBS[site]}"))
                except Exception:
                    pass
            _wait(locks.POLL, should_stop)
            continue
        except OSError:
            break
        if _gap(**_on(site)) <= 0:
            break
        taken.release()                         # (another call ended meanwhile: its gap first)
        taken = None
    try:
        yield
    finally:
        try:
            data = _read(**_on(site))
            if data is not None:            # (unreadable just now: left as it is, a hold in it kept)
                data["last"] = time.time()
                _write(data, **_on(site))
        except OSError:
            pass                            # only the gap is lost: the next call goes at once
        if taken is not None:
            taken.release()
