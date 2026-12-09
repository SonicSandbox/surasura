"""YouTube's bot check, met once, holds every YouTube download for a day — and one YouTube call at a time, a little
apart (Yt-B, 3.0.1; Sonic 2026-11-12: "will this hit from my own network and then will I have issues in the future
with too many requests?").

Every YouTube download Surasura makes runs on the learner's own computer, from their own address: the YouTube
downloader's yt-dlp (transcripts, setup's first videos, a playlist's rest, Preview, the cue backfill) and Connect's
video for a YouTube title (Anki Miner's `fetch`). YouTube answers too many requests from one address without a sign-in
with "Sign in to confirm you're not a bot" or HTTP 429, and asking again straight away only makes that last longer. So:

- `refused(text)`: does yt-dlp's (or Anki Miner's) output say YouTube turned the computer away? An age check ("Sign in
  to confirm your age") is a video's own and never one.
- `hold()`: the first refusal holds every YouTube call for HOLD_S (a day) from then — a refusal met during a hold
  never lengthens it; `held()` -> the hold's end while it runs, else None; `words(until)`: it said, with when it tries
  again.
- `turn(should_stop)`: one YouTube call at a time on this computer (the `youtube` lock, `app/locks.py`: the window,
  Preview's child and Connect alike), at least GAP_S after the last one ended. Inside a turn the caller checks
  `held()` first and calls `hold()` on a refusal, so both writes happen under the lock.

The record: `<persistent>/youtube_hold.json` {"until", "since", "last"} (epoch seconds). One missing or unreadable is
no hold — a broken file never stops YouTube for good — and an end more than HOLD_S away (the clock was moved) is
none either. bilibili.tv is another site and never held here.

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

HOLD_S = 24 * 60 * 60           # a refusal holds every YouTube call this long (PROVISIONAL: "the rest of the day")
SLACK_S = 60 * 60               # an end this much past a day away still holds (the clock set back a little)
GAP_S = 2.0                     # the least time between two YouTube calls on this computer
LOCK = "youtube"
NAME = "youtube_hold.json"

# yt-dlp's words for YouTube turning the computer away (and Anki Miner's, which passes them on). "Sign in to
# confirm your age" is a video's age check: it holds nothing.
REFUSED = re.compile(r"not a bot|confirm you.?re not|HTTP Error 429|too many requests|rate[- ]?limit", re.I)

HEAD = "YouTube asked to prove this computer isn't a bot"
# PROVISIONAL (learner-visible): the one sentence every YouTube path says while a hold runs
WORDS = HEAD + ", so every YouTube download waits until {when} (asking again sooner makes it last longer)."

# (BILIBILI) bilibili.com, the mainland site, signed in as the learner: its own record, lock, refusal and words
YOUTUBE, BILIBILI = "youtube", "bilibili.com"
NAMES = {YOUTUBE: NAME, BILIBILI: "bilibili_hold.json"}
LOCKS = {YOUTUBE: LOCK, BILIBILI: "bilibili"}
# yt-dlp's words for bilibili.com turning the computer away: HTTP 412 (its risk control) or 429. A video's own
# trouble (gone, members only) and the "only available when logged in" warning hold nothing.
_REFUSED = {YOUTUBE: REFUSED,
            BILIBILI: re.compile(r"HTTP Error 41[2]|HTTP Error 429|Precondition Failed|too many requests|"
                                 r"rate[- ]?limit", re.I)}
BILIBILI_HEAD = "bilibili.com turned this computer's requests away"
_WORDS = {YOUTUBE: WORDS,   # PROVISIONAL (learner-visible), as YouTube's
          BILIBILI: BILIBILI_HEAD + ", so every bilibili.com download waits until {when} (asking again sooner makes "
                                    "it last longer)."}
_VERBS = {YOUTUBE: "YouTube download", BILIBILI: "bilibili.com download"}


def _on(site):
    """The keyword a helper is asked with for `site`: none for YouTube's (its calls as before)."""
    return {} if site == YOUTUBE else {"site": site}


class Stopped(Exception):
    """A turn waited for was given up: `should_stop()` turned true."""


def refused(text, site=YOUTUBE):
    return bool(_REFUSED[site].search(str(text or "")))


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


def hold(now=None, site=YOUTUBE):
    """YouTube refused: every YouTube call waits HOLD_S from now -> the hold's end. One already running stays as it
    is (a refusal met during it never lengthens it). A record that can't be written is logged by the caller's own
    except: the run stops there all the same."""
    now = time.time() if now is None else now
    running = held(now, site)
    if running is not None:
        return running
    data = _read(**_on(site)) or {}         # (unreadable after its tries: the hold matters more than `last`)
    data.update(until=now + HOLD_S, since=now)
    _write(data, **_on(site))
    return now + HOLD_S


_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")


def words(until, site=YOUTUBE):
    """The hold said, with when it ends: "Thursday at 21:42" (the computer's own clock) — the same words all through
    the hold, so Connect's Needs you counts it once."""
    end = time.localtime(until)
    return _WORDS[site].format(when=f"{_DAYS[end.tm_wday]} at {time.strftime('%H:%M', end)}")


def is_words(text):
    """Is this line (or the end of one) a hold's own sentence (either site's)?"""
    return HEAD in str(text or "") or BILIBILI_HEAD in str(text or "")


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
