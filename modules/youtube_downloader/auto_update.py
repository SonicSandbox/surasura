# SPDX-License-Identifier: GPL-3.0-or-later
"""yt-dlp keeps itself up to date, weekly (YTDLP-AUTO, 3.0.29; Sonic 2026-12-18: an old yt-dlp is a common reason
YouTube refuses downloads — a laptop sat 7 weeks behind, 2026.10.26 → 2026.12.12, until ⋯ → *Update yt-dlp* was
pressed). Qt-free.

- **The update is the press's own** (`ytdlp_manager.update`: `yt-dlp -U`, yt-dlp's own check of its latest GitHub
  release and its download; the whole binary again when the self-update raised). No second downloader, no check of
  our own: yt-dlp asks GitHub and does nothing when it is the latest. Its child runs below normal priority
  (`update(below=True)`); the press's stays at normal. network.md, *Module-driven*, has the call in full.
- **When** (`attempt`): at most once a week — the try claimed in `update.json` beside the binary (the persistent
  folder's `bin`: one yt-dlp for every install of this computer, and one week) before yt-dlp is asked, so a window
  closed mid-way or a second window finds none due; after the window booted, on the scheduler's turn
  (`gentle.hold(KIND)`: never while the PC is busy; on a gentle PC one heavy job at a time); never while a Generate, a
  YouTube run (a download, a playlist's rest, Ukai's links, the press's own update), the downloader's hearing (its
  sound is fetched by yt-dlp) or Connect's mining (Anki Miner's fetch runs this yt-dlp) is live (`BUSY`); only while
  *Check for updates* is on and never under `SURASURA_NO_UPDATE_CHECK`. Then it is one automatic `youtube` job
  (`jobs.RESOURCES`: one yt-dlp run at a time; a learner's own YouTube press goes first — one asked while it still
  waits takes its place, nothing claimed, so it is asked again at the next look).
- **Nothing happens** without the module (the window's lazy import fails: `Chores._ytdlp_update`) or before the
  learner's first download (no binary: yt-dlp is never fetched for the first time by itself) — no file is written.
- **Quiet:** no dialog; the bar lists the job as it lists every automatic one. One line in the app's log: the versions
  (`2026.10.26 → 2026.12.12`), *up to date*, or the failure (offline, GitHub's limit, a re-download that failed) — the
  week's try is spent, so it is asked again a week on. The quit (the job cancelled) ends yt-dlp's child and gives the
  try back.

`keep(settings, registry, stop)` is the window's daemon thread (`Chores`): `attempt` now and then until the window
closes. Light: the standard library; the scheduler and the registry's kinds are imported when used.
"""
import datetime
import json
import os
import threading
import time

from modules.youtube_downloader import ytdlp_manager

STATE = "update.json"           # beside the binary (`ytdlp_manager._bin_dir`; `path_utils.PARTS` row `bin`: it stays)
KIND = "ytdlp-update"           # the scheduler's kind (`gentle.BACKGROUND`)
JOB_KIND = "youtube"            # the registry's: one yt-dlp run at a time (`jobs.RESOURCES`)
EVERY_S = 7 * 24 * 3600         # at most once a week
LOOK_S = 300.0                  # its turn, or another run live: looked at again then
IDLE_S = 3600.0                 # nothing due (or nothing to do): looked at again then, for a window left open for days
NO_CHECK_ENV = "SURASURA_NO_UPDATE_CHECK"
BUSY = ("generate", "youtube", "transcribe", "mine")    # (`jobs.CONNECT_KIND` is "mine": Connect making cards)
LABEL = "Updating yt-dlp"       # the bar's line (the press's own words, `qt_strings.JOB_UPDATE`)
WHY = "A week since yt-dlp last looked for a new release"   # the help card's *Why?* (`causes.Cause`)

UPDATED, UP_TO_DATE, FAILED = "updated", "up-to-date", "failed"
NOT_ALLOWED, NO_YTDLP, NOT_DUE, WAIT, STARTED = "not-allowed", "no-ytdlp", "not-due", "wait", "started"


def _log(line):
    try:
        from app.path_utils import write_app_log
        write_app_log(line)
    except Exception:
        pass


def path():
    return os.path.join(ytdlp_manager._bin_dir(), STATE)


def _iso(at):
    return datetime.datetime.fromtimestamp(at, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _seconds(text):
    try:
        return datetime.datetime.strptime(str(text)[:19], "%Y-%m-%dT%H:%M:%S").replace(
            tzinfo=datetime.timezone.utc).timestamp()
    except (TypeError, ValueError):
        return None


def _load():
    """The kept state; {} when there is none or it is torn; None when it is there but can't be opened just now (read as
    not due). Never raises."""
    try:
        with open(path(), "r", encoding="utf-8") as f:
            state = json.load(f)
        return state if isinstance(state, dict) else {}
    except FileNotFoundError:
        return {}
    except ValueError:
        return {}
    except Exception:
        return None


def _write(state):
    """Atomically (temp + replace) -> written or not. Never raises. The folder is the binary's: there already."""
    temp = None
    try:
        target = path()
        temp = f"{target}.{os.getpid()}.{threading.get_ident()}.tmp"
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=1)
        os.replace(temp, target)
        return True
    except Exception as e:
        _log(f"yt-dlp's weekly update: its state wasn't written ({e!r})")
        if temp:
            try:
                os.remove(temp)
            except OSError:
                pass
        return False


def due(state, now):
    """Is the week's try due: never tried, the last one a week ago or more, or one in the future (the clock went back)."""
    at = _seconds((state or {}).get("tried_at"))
    return at is None or now - at >= EVERY_S or at > now


def allowed(settings):
    """*Check for updates* on (`settings_manager.update_check_on`: off, no update request is sent at all) and the real
    call not gated (NO_CHECK_ENV, set for every test)."""
    from app import settings_manager
    return settings_manager.update_check_on(settings) and not os.environ.get(NO_CHECK_ENV)


def _turn():
    """The scheduler's word for KIND now (None: go). None with no scheduler (a test, a command-line run)."""
    try:
        from app.services import gentle
        return gentle.hold(KIND)
    except Exception:
        return None


def busy(registry):
    """Is a run live that this one must never go beside (`BUSY`)?"""
    return any(view.kind in BUSY for view in registry.live())


def _outcome(result, before, after, lines):
    """(kind, the log's one line) of a finished update."""
    errors = [line for line in lines if "ERROR" in line or line.startswith("Re-download failed")]
    if result is not None and after and before and after != before:
        return UPDATED, f"yt-dlp {before} → {after}"
    if result is not None and after and not errors:
        return UP_TO_DATE, f"yt-dlp is up to date ({after})"
    why = (errors or [line for line in lines if line.strip()] or ["no answer"])[-1].strip()
    return FAILED, f"yt-dlp's weekly update failed ({why[:200]}): tried again next week"


def _run(job, cancelled, stopped, update, version, at):
    """(The job's thread.) The week claimed (at `at`, the look's time), the press's update below normal, the outcome
    kept and said. A stop (the job cancelled, the quit begun) gives the week back. Never raises."""
    halted = lambda: cancelled.is_set() or stopped()      # noqa: E731
    try:
        kept = _load() or {}
        if not _write({**kept, "tried_at": _iso(at)}):
            return
        before = version(lambda *_a: None)
        lines = []
        try:
            result = update(lambda text: lines.extend(str(text).splitlines()), should_stop=halted, below=True)
        except Exception as e:
            result = None
            lines.append(f"ERROR: {e}")
        if halted():
            if kept:
                _write(kept)
            else:
                _drop()
            return
        after = version(lambda *_a: None) if result is not None else before
        outcome, line = _outcome(result, before, after, lines)
        _write({"tried_at": _iso(at), "outcome": outcome, "version": after or before})
        _log(line)
    except Exception as e:
        _log(f"yt-dlp's weekly update failed ({e!r}): tried again next week")
    finally:
        job.finish(ok=True, cancelled=cancelled.is_set())


def _drop():
    try:
        os.remove(path())
    except OSError:
        pass


def attempt(settings, registry, now=None, stopped=lambda: False, update=None, version=None, busy=busy):
    """One look (the window's thread, `keep`) -> NOT_ALLOWED, NO_YTDLP, NOT_DUE, WAIT (its turn, another run live, or
    the quit begun: look again in LOOK_S) or STARTED (the job asked of the registry). Never raises."""
    now = time.time() if now is None else now
    update = update or ytdlp_manager.update
    version = version or ytdlp_manager.current_version
    try:
        if not allowed(settings):
            return NOT_ALLOWED
        if not ytdlp_manager.is_available():
            return NO_YTDLP
        state = _load()
        if state is None or not due(state, now):
            return NOT_DUE
        if _turn() or busy(registry) or stopped():
            return WAIT
        from app.services import causes
        cancelled = threading.Event()
        registry.submit(JOB_KIND, LABEL, lambda job: threading.Thread(
                            target=_run, args=(job, cancelled, stopped, update, version, now), name="ytdlp-update-run",
                            daemon=True).start(),
                        cancel=lambda _job: cancelled.set(), automatic=True, on_quit="cancel",
                        cause=causes.Cause(WHY, now))
        return STARTED
    except Exception as e:
        _log(f"yt-dlp's weekly update: the look failed ({e!r})")
        return NOT_DUE


def keep(settings, registry, stop):
    """(A daemon thread, the window's: `Chores`.) `attempt` now, then again LOOK_S on while it waits its turn, IDLE_S
    on otherwise, until `stop` (a threading.Event) is set. A job asked for is waited to its end first (a learner's
    Download that took its place: asked again at the next look). `settings()`: the settings now."""
    while not stop.is_set():
        try:
            outcome = attempt(settings(), registry, stopped=stop.is_set)
        except Exception:
            outcome = NOT_DUE
        if outcome == STARTED:
            for job in [j for j in registry.live(JOB_KIND) if j.label == LABEL]:
                while not stop.is_set() and not _ended(registry, job.id):
                    stop.wait(1.0)
            outcome = WAIT
        stop.wait(LOOK_S if outcome == WAIT else IDLE_S)


def _ended(registry, job_id):
    return all(view.id != job_id for view in registry.live())


def start(settings, registry, stop):
    """`keep` on its own daemon thread -> the thread."""
    thread = threading.Thread(target=keep, args=(settings, registry, stop), name=KIND, daemon=True)
    thread.start()
    return thread
