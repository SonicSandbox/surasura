"""Packs made for a phone (sync.md, Prepare packs): one a day for the days ahead, or one round now. The learner's own
Claude Code writes a pack's rounds (`claude_run`, asked by `rules`); which words, the check, the voices and the zip are
Surasura's. One job at a time; a day that fails never stops the others, but the plan's limit does: every day after it
would only meet the same limit.

Nothing here is a practice round yet: a round is kept once the phone sends it back played (`results`).

The work is in `User Files/ja/practice/packs/making/`: `job.json`, the last job and how each of its days went, and a
folder a day until its pack is whole. A day made again goes on from what is there: rounds that pass the check aren't
written again, a line already voiced isn't voiced again.

`tests/test_piyo_phone_prepare.py`.
"""
import json
import logging
import os
import secrets
import shutil
import threading
import time
import zipfile
from datetime import datetime

from app import piyo_phone
from app import practice_rounds
from app.piyo_phone import check, claude_run, days, packs, rules, voices
from app.services import window_idle

MAKING, JOB, RETRIES = "making", "job.json", 2
DAY_S = 45 * 60                     # a day's writing, at most
BUSY_WAIT_S, BUSY_LOOK_S = 1800, 5  # the voice held by another run (card audio)
HELD_WAIT_S, HELD_LOOK_S = 60, 0.5  # a pack a phone is fetching, before the new one can take its place
MINUTES_A_DAY = 5                   # about how long a day takes, as the phone shows it
WHY_CHARS = 200
UNDERWAY = ("waiting", "writing", "voices")
AUDIO_MOST = 20 * 1024 * 1024       # the phone's own caps (formats.md), with packs.JSON_MOST and packs.PACK_MOST
STOPPED = "Surasura stopped before this day was made."

log = logging.getLogger(__name__)


class Failed(Exception):
    """A day that couldn't be made, in words for the phone. `limit`: no later day can be either."""

    def __init__(self, why, limit=False):
        super().__init__(why)
        self.limit = limit


def _folder():
    return os.path.join(packs.folder(days.LANGUAGE), MAKING)


def _read(path):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError, RecursionError):
        return None


class Prepare:
    """`settings()` the settings now. `program` is the tests' stand-in for Claude Code, `now` their clock."""

    def __init__(self, settings, program=None, now=datetime.now):
        self._settings, self._program, self._now = settings, program, now
        self._lock = threading.RLock()
        self._thread = self._run = self._data = None
        self._closed = False

    # --- what the phone asks -------------------------------------------------------------------------------------- #
    def preview(self, count, start):
        """What `count` days of packs from `start` would hold. ValueError, in words, when they can't be made."""
        self._ready()
        plan = days.read(count, start, self._settings(), now=self._now())
        return {"days": [{"date": d["date"], "new": len(d["new"]), "reviews": len(d["reviews"])} for d in plan],
                "minutes": MINUTES_A_DAY * len(plan)}

    def start(self, count, start):
        """-> the new job's id, or None while another runs. ValueError as `preview`."""
        if self.running():
            return None
        self._ready()
        plan = days.read(count, start, self._settings(), now=self._now())
        return self._begin([dict(d, id=f"{d['date']}-day") for d in plan])

    def start_dates(self, dates):
        """The packs of the days `dates` made again from the queue as it is now -> as `start`. Each day's old pack stays
        until its new one is whole."""
        if self.running():
            return None
        self._ready()
        return self._begin([dict(d, id=f"{d['date']}-day") for d in days.read_dates(dates, self._settings(),
                                                                                    now=self._now())])

    def start_now(self, spec):
        """One round right away, as a job of one day -> as `start`."""
        if self.running():
            return None
        self._ready()
        taken = {p["id"] for p in packs.listing()}
        return self._begin([rules.now_day(spec, days.anki_day(self._now()).isoformat(), taken)])

    def view(self, job):
        """How the job's days stand, or None for another job."""
        with self._lock:
            data = self._job()
            if job != data.get("job"):
                return None
            return {"days": [{k: d[k] for k in ("date", "state", "pack", "why") if k in d} for d in data["days"]]}

    def retry(self, job, date):
        """Make a failed day of the job again -> whether it began. Something missing (`_ready`) is that day's reason."""
        try:
            why = self._ready()
        except ValueError as e:
            why = str(e)
        with self._lock:
            data = self._job()
            day = next((d for d in data["days"] if d["date"] == date), None) if job == data.get("job") else None
            if self.running() or self._closed or day is None or day["state"] != "failed":
                return False
            why = why or (None if piyo_phone.uses_claude(self._settings()) else piyo_phone.OFF)        # (turned off since)
            if why:
                self._set(day, why=why[:WHY_CHARS])
            else:
                self._go([day])
            return True

    def running(self):
        with self._lock:
            return self._thread is not None and self._thread.is_alive()

    def stop(self, wait=8.0):
        """The job under way ended, with the program it runs; its days left read as failed and can be made again."""
        with self._lock:
            run, thread = self._run, self._thread
        if run is not None and thread is not None and thread.is_alive():
            run.stop()
            thread.join(wait)

    def close(self):
        with self._lock:
            self._closed = True
        self.stop()

    def _ready(self):
        """ValueError with the first thing missing for making a pack."""
        settings = self._settings()
        why = piyo_phone.OFF if not piyo_phone.uses_claude(settings) else \
            claude_run.MISSING if not (self._program or claude_run.find()) else voices.why_not(settings)
        if why:
            raise ValueError(why)

    # --- the job -------------------------------------------------------------------------------------------------- #
    def _job(self):
        """The last job, read once; a day it was still making when Surasura ended is a failed one."""
        if self._data is None:
            data = _read(os.path.join(_folder(), JOB))
            shaped = isinstance(data, dict) and isinstance(data.get("days"), list) and all(
                isinstance(d, dict) and isinstance(d.get("date"), str) and isinstance(d.get("id"), str)
                and packs.PACK_ID.match(d["id"]) and isinstance(d.get("state"), str)
                and isinstance(d.get("new"), list) and isinstance(d.get("reviews"), list) for d in data["days"])
            self._data = data if shaped else {"job": None, "days": []}
            for day in self._data["days"]:
                if day["state"] in UNDERWAY:
                    day.update(state="failed", why=STOPPED)
        return self._data

    def _begin(self, plan):
        with self._lock:
            if self.running() or self._closed:
                return None
            if not piyo_phone.uses_claude(self._settings()):        # (turned off while Anki was read: nothing to stop then)
                raise ValueError(piyo_phone.OFF)
            for day in plan:                            # (another job's half-made day has other words)
                shutil.rmtree(os.path.join(_folder(), day["id"]), ignore_errors=True)
            self._data = {"job": secrets.token_hex(6), "days": plan}
            self._go(plan)
            return self._data["job"]

    def _go(self, these):
        for day in these:
            day.pop("why", None)
            day["state"] = "waiting"
        self._save()
        self._run = claude_run.Run(program=self._program)
        self._thread = window_idle.thread(self._work, args=(these, self._run), name="piyo-phone-packs",
                                          tier=window_idle.T2)
        self._thread.start()

    def _save(self):
        from app.anki_sync import _atomic_write_json
        os.makedirs(_folder(), exist_ok=True)
        _atomic_write_json(os.path.join(_folder(), JOB), self._data)

    def _set(self, day, **now):
        with self._lock:
            day.update(now)
            try:
                self._save()
            except OSError:                             # (the phone still hears it; only a restart would forget)
                log.exception("the pack job wasn't saved")

    def _work(self, these, run):
        over = None                                     # why no day after this one can be made
        for day in these:
            if run.stopped:
                over = STOPPED
            if over is None:
                try:
                    self._make(day, run)
                    self._set(day, state="done", pack=day["id"])
                    continue
                except Failed as e:
                    why = str(e)
                    over = why if e.limit else None
                except Exception as e:                  # (one day's trouble is its own)
                    log.exception("the pack for %s wasn't made", day["date"])
                    why = f"Something went wrong: {e}"
            else:
                why = over
            self._set(day, state="failed", why=why[:WHY_CHARS])

    # --- one day's pack ------------------------------------------------------------------------------------------- #
    def _make(self, day, run):
        here = os.path.join(_folder(), day["id"])
        os.makedirs(here, exist_ok=True)
        try:
            learner = practice_rounds.profile(days.LANGUAGE)
        except ValueError:
            learner = {}
        if _faults(day, here):
            self._set(day, state="writing")
            _write(day, run, here, learner)
        self._set(day, state="voices")
        pack, lines = _written(here)
        rounds = pack["rounds"]
        self._voice(rounds, lines, run, here)
        _zip(day, rounds, learner, here, self._now())
        shutil.rmtree(here, ignore_errors=True)

    def _voice(self, rounds, lines, run, here):
        """An mp3 for every line that has none yet."""
        audio = os.path.join(here, "audio")
        os.makedirs(audio, exist_ok=True)
        left = [n for n in check.audio_names(rounds) if not os.path.isfile(os.path.join(audio, f"{n}.mp3"))]
        if not left:
            return
        voice, until = voices.Voice(self._settings()), time.monotonic() + BUSY_WAIT_S
        while True:
            try:
                voice.__enter__()
                break
            except voices.busy() as e:
                if time.monotonic() > until:
                    raise Failed(str(e)) from None
                _rest(BUSY_LOOK_S, run)
        try:
            for name in left:
                for attempt in range(1, RETRIES + 1):
                    _rest(voice.rest(), run)
                    try:
                        voices.to_mp3(voice.speak(lines[name]), os.path.join(audio, f"{name}.mp3"))
                        break
                    except Exception as e:
                        log.warning("a pack's line wasn't voiced (%s): %s", name, e)
                        if attempt == RETRIES:
                            raise Failed(f"The PC couldn't read a line aloud: {e}") from None
        finally:
            voice.__exit__(None, None, None)


def _rest(seconds, run):
    until = time.monotonic() + seconds
    while not run.stopped and time.monotonic() < until:
        time.sleep(0.2)
    if run.stopped:
        raise Failed(STOPPED)


def _written(here):
    """What Claude Code wrote in the work folder -> (the pack's rounds, the lines)."""
    return check.tidy(_read(os.path.join(here, "pack.json"))), _read(os.path.join(here, "voice.json"))


def _faults(day, here):
    """What is wrong with the files written so far (`check.problems`); [] when the pack can be voiced."""
    return check.problems(*_written(here), usable=voices.usable, asked=rules.asked(day))


def _write(day, run, here, learner):
    """The rounds written by the learner's Claude Code, with one turn more to put right what the check found."""
    for name in ("pack.json", "voice.json"):
        if os.path.exists(os.path.join(here, name)):
            os.remove(os.path.join(here, name))
    until, asked, session = time.monotonic() + DAY_S, rules.prompt(day, learner), None
    try:
        for attempt in (1, 2):
            try:
                answer = run.turn(asked, here, session, seconds=max(1.0, until - time.monotonic()))
            except FileNotFoundError as e:
                raise Failed(str(e)) from None
            if answer.ended:
                raise Failed(STOPPED if run.stopped else "Claude Code took too long.")
            if answer.failed:
                raise Failed(answer.text or "Claude Code stopped without saying why.", limit=answer.limit)
            faults = _faults(day, here)
            if not faults:
                return
            if not os.path.exists(os.path.join(here, "pack.json")):     # (it says why: Anki closed, a word refused)
                raise Failed(answer.text or "Claude Code wrote no rounds.")
            asked, session = rules.fix_prompt(faults), answer.session
        raise Failed(faults[0])
    finally:
        claude_run.clean(here)


def _zip(day, rounds, learner, here, now):
    """The pack, whole or not at all, in the folder the phone fetches from."""
    title = rounds[0]["title"] if day.get("now") else day["date"]
    pack = {"format": packs.FORMAT, "id": day["id"], "language": days.LANGUAGE, "title": title,
            "made": now.isoformat(timespec="seconds"), **({} if day.get("now") else {"date": day["date"]}),
            "learner": {k: learner[k] for k in ("explain_in", "level") if learner.get(k)},
            "rounds": [dict(r, round_id=practice_rounds.new_id()) for r in rounds]}
    body = json.dumps(pack, ensure_ascii=False, indent=1).encode("utf-8")
    files = {f"audio/{n}.mp3": os.path.join(here, "audio", f"{n}.mp3") for n in check.audio_names(rounds)}
    sizes = [os.path.getsize(path) for path in files.values()]
    if len(body) > packs.JSON_MOST or max(sizes, default=0) > AUDIO_MOST or len(body) + sum(sizes) > packs.PACK_MOST:
        raise Failed("The pack is too large for the phone.")
    whole = os.path.join(here, "pack.zip")
    with zipfile.ZipFile(whole, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("pack.json", body)
        for name, path in files.items():
            z.write(path, name, zipfile.ZIP_STORED)
    until = time.monotonic() + HELD_WAIT_S
    while True:
        try:
            os.replace(whole, os.path.join(packs.folder(days.LANGUAGE), day["id"] + packs.SUFFIX))
            return
        except PermissionError:                         # (Windows: no open file is replaced)
            if time.monotonic() > until:
                raise Failed("The old pack was in use, so it couldn't be replaced. Try again.") from None
            time.sleep(HELD_LOOK_S)
