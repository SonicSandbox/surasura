"""The update service (W3.5 row 1; the window's spec 03 — the update mark — and 04 §4.2): the in-app update, Qt-free.

The Tk dashboard's update flow (`app/main.py`: `check_updates_thread` … `_apply_and_restart`, `reconcile_update_result`)
moved out of the window, its rules called where they live (`update_checker`, `updater`: S3.1's, never copied here):

- `check()` asks GitHub on a worker (`update_checker.get_update_info` → `classify_update` → `updater.effective_class`
  with the inputs the Tk check passes: the skip, `auto_update_enabled`, `can_auto_apply`, the failed version). Off under
  `SURASURA_NO_UPDATE_CHECK`, as the Tk dashboard's; nothing new, it changes nothing and says nothing (E18). Every
  outcome goes to the app log (UPDATE-SAYS: on offer, up to date, skipped, couldn't check — with why); couldn't check
  (GitHub's answer and the release's download link both failed) is the state's `check_failed`, for Settings' version
  row and its *Check again* (`check_again`: the check on the press's worker; never a bar line or a dialog). A step on
  this PC that breaks after the release was read offers a newer one as a manual download (fail closed: FULL).
- States: `none` · `available` (version, class, the dialog's words, the notes' page; `open_now` once for a critical
  release: the Tk indicator's rule) · `downloading` (done, total, and what already runs) · `waiting` (the programs it
  waits for) · `ready` (handing over: the app quits next) · `failed` (message, the report's path — never a dialog).
- *Skip this version* / *Offer skipped version again* write `skipped_version` alone, through the settings service.
- `start()` (*Update now*) on a worker: the manual fallbacks of `_do_auto_update` / `_do_installer_update`, then
  `take_update_lock` → `hold_children` → `prepare_update` / `prepare_installer` with its progress, while the programs it
  waits for are listed every 300 ms (the Tk poll): `busy()` (the window's own Anki writing: the sync, Junban's
  automatic reorder), the Anki writer lock held in this process, the registry's running jobs (*Stop it* cancels one) and
  `updater.running_children(active())`. An entry whose `stop` is None is waited for, never stopped (the window's own
  work; Connect's row after the P3.1 take-in). While it holds the children, the registry starts no job but
  `FREE_KINDS` (its gate: the Tk `defer_child` / `children_held()` checks); a cancel starts what was held.
  Downloaded and nothing left → the last check (`can_update_now`) → `hold_library_locks` → the install note →
  `arm_and_launch` → `on_quit()`. `stop(key)` is *Stop it* (`stop()`: *Stop all and update now*); `cancel()` (Cancel,
  Esc, closing the sheet) releases what `_cancel_update` / `_end_update` release (the update lock — at once when
  downloaded, else when the download ends, which then discards it — the held children, the staged download); refused
  mid-swap. The update is a job in the registry (`update`: one at a time).
- 🧪 / 🔥 (BETA-CHANNEL): the check reads the releases' list while *Test versions* is on
  (`settings_manager.update_test_versions_on`), and the preview feed (`update_checker.preview_info`: its switch is an
  environment variable) — the newer of the two answers, never one below this version. The sheet says which channel an
  offer is (`body`), and ⚠ when it moves a data format (`data_formats.moved`). Its hand-over, the library's locks held,
  keeps a copy of the library first (`update_snapshot.keep` + `record`; a copy that can't be made stops the update,
  nothing changed). `back_version()` / `go_back()` (↩ Back): the version kept before it, put back by the updater's own
  Go back (`prepare_go_back`), this version skipped so the older one never offers it again by itself — the update's
  own path (the wait list, the locks, the hand-over), its state's `back` set.
- PREVIEW-FIRST: **a new preview goes in at the start**, before the library opens (`preview_for_start`,
  `install_at_start`: the window's `app/qt/preview_start.py`): copied, then the close's own steps (`_put_in`), the swapper
  opening the new version. Each version has one try at a start, written down before it (`updater.note_start_try`). A
  finished copy is kept for the next start and checked again before use (`updater.keep_stage` / `kept_stage`). While
  the window is open the feed is looked at every FEED_EVERY s (`look_at_feed`). A close gives way to a new start.
- `reconcile()` at start (`consume_result`): `ok` → the telemetry update event; `failed` → `record_failed_version`,
  `write_report`, a `failed` state and a *Needs you* entry (seen stops counting, stays listed: P1.2-1); `failure()` is
  the newest unseen one as a `StatusService` provider reads a line.

Nothing here waits on the caller's thread: every network call, listing, lock take and download runs on the service's
workers. Subscribers (`subscribe`) hear each new state on those workers, one at a time and in order; a window posts
them to its own queue.
"""
import os
import threading
import time
import webbrowser
from collections import namedtuple

from app import __version__
from app import data_formats
from app import path_utils
from app import tls
from app import update_checker
from app import update_snapshot
from app import updater
from app.services import jobs as jobs_module

NONE, AVAILABLE, DOWNLOADING, WAITING, READY, FAILED = "none", "available", "downloading", "waiting", "ready", "failed"
POLL = 0.3                                  # the Tk `_update_poll`'s period (seconds)
JUNBAN_AUTO = "Junban's automatic reorder"  # a `busy()` name the Anki writer lock's own entry stands in for
RELEASES_PAGE = "https://github.com/SonicSandbox/surasura/releases/latest"
NEEDS_YOU_KEPT = 20
# What still starts while an update waits: the update itself. Every other job — a child process (the arrivals worker
# too: it runs this install's program, IK-19), an Anki write, a sync — waits, as the Tk dashboard's `hold_children` /
# `defer_child` and its `children_held()` checks held them, and starts when the update is cancelled.
FREE_KINDS = ("update",)
HELD_REASON = "waits for the update"
_MB = 1 << 20

Program = namedtuple("Program", "key name can_stop")
Failure = namedtuple("Failure", "text at seen version report")
State = namedtuple("State", "state version cls body notes_url critical open_now done total programs message report "
                            "needs_you updated seq retry check_failed back back_to quiet",
              defaults=(False, None, False, "", None))
# `back_to` (BETA-AUTO): after an update landed, ↩ Back's version (`back_version`, read by `reconcile` on its worker),
# or "": the next start's 🔥 toast offers it.
# `quiet` (PREVIEW-FIRST): the preview that goes in by itself, for the bar's one line -> ("copying" | "ready", version), or
# None.
# A check that couldn't check (UPDATE-SAYS): `why` "busy" · "offline" · "certificate" · "error" (update_checker.CheckFailure's), `at`
# when (epoch seconds), `reset` when GitHub answers again (or None), `detail` the error as the app log has it.
CheckFailed = namedtuple("CheckFailed", "why at reset detail")
CHECK_WAIT = 60                             # s: *Check again* while the start's check runs waits for its answer
# A download the connection let down (`updater.DownloadError`): the offer stays, said plainly, its press *Try again*
# (a Send report, 2026-11-18; PROVISIONAL, Sonic sees it).
# BETA-CHANNEL's words (PROVISIONAL, the spec's § 3.5): the sheet's first line for a test version or a preview, and
# its warning when the offer moves a data format (↩ Back is then not offered: `update_snapshot.back_version`).
TEST_LINE = "🧪 Test version · ↩ Back stays one press away."
PREVIEW_LINE = "Preview · ↩ Back stays one press away."           # CARD-BUILD (Sonic 12-19): *Preview* in words
FORMAT_LINE = "⚠ This version changes your library's format: ↩ Back can't undo it. A copy is kept in Backups."
SNAPSHOT_FAILED = "Couldn't keep a copy of your library first: {error}. Nothing changed."
BACK_FAILED = "Couldn't go back: {error}. Nothing changed."
# BETA-AUTO (OPEN 71): with 🧪 on, an offer on these channels is never asked about: copied quietly while the window runs
# (`_stage_for_close`) and put in when the window closes (`install_on_close`). A 🧪 beta from GitHub still asks
# (PROVISIONAL: the ruling names previews); a stable release always asks.
AUTO_CHANNELS = ("preview",)
CLOSE_WAIT = 180.0      # s the closing window gives Surasura's other programs to end (Piyo's server steps aside by
                        # itself once the update lock is held; Connect after its batch of cards, often past the 45 s this
                        # was: PREVIEW-FIRST, PROVISIONAL). Nobody waits on it: a new start ends it (`_opened_again`)
CLOSE_POLL = 0.5
# PREVIEW-FIRST: at a start the new preview goes in before the library opens (`install_at_start`).
START_WAIT = 60.0       # s its small window waits for Surasura's other programs (*Not now* ends it; Connect took 41-50 s to
                        # leave with Anki hung). Once a version: a later start puts it in only when nothing runs
START_LOCK_WAIT = 5.0   # s for the update lock: a close still waiting lets it go once it sees this start
SWAP_WAIT = 30.0        # s for a swap a close handed over a moment ago to end (it gives up by itself: `updater.QUIET_WAIT`)
FEED_EVERY = 120.0      # s between two looks at the feed while the window is open (a list of its files, `feed_mark`)
OFFLINE = ("Couldn't reach GitHub to download the update. Check your connection, then Try again — or download it from "
           "the releases page.")
# TLS-ROOTS (PROVISIONAL): GitHub answered, its certificate wasn't accepted here: not the connection's fault
NOT_VERIFIED = ("This PC couldn't verify GitHub's certificate. Check its date and time, then Try again — or download the "
                "update from the releases page.")


def body(cls, info, failed_version=""):
    """What the update sheet says (the Tk `_update_body`), a test version's or a preview's line first (and ⚠ when it
    moves a data format of this version's)."""
    text = _kind_body(cls, info, failed_version)
    channel = getattr(info, "channel", "stable")
    if channel not in update_snapshot.TEST_CHANNELS:
        return text
    try:
        moved = data_formats.moved(getattr(info, "data_formats", None), data_formats.current())
    except Exception:
        moved = []
    tag = TEST_LINE if channel == "beta" else PREVIEW_LINE
    if moved:
        return "\n".join((tag.split(" · ")[0], FORMAT_LINE, text))
    return "\n".join((tag, text))


def _kind_body(cls, info, failed_version):
    """A version whose in-app update already failed is a manual download for that reason — it isn't "a larger
    update"."""
    if cls == "INSTALLER":
        return ("This version installs with its own installer: Surasura closes, the installer starts, "
                "and it brings your library, words and settings with it.")
    if cls == "APP":
        return ("This is a quick in-app update — it refreshes only the program code and "
                "report templates (about 15–20 MB). Your words, data, settings, and file "
                "order are never touched. Surasura will briefly close and reopen.")
    version = getattr(info, "version", "")
    if failed_version and version == failed_version:
        return (f"The in-app update to v{version} didn't finish last time, so this one is a "
                "manual download. Your personal data stays where it is.")
    return ("This is a larger update and should be downloaded manually (it changes more "
            "than the app code). Your personal data stays where it is.")


def percent(state):
    """The download's share, 0–100, or None while its size isn't known (the update mark and sheet, W3.5 row 2)."""
    if not state.total:
        return None
    return min(100, int((state.done or 0) * 100 / state.total))


def report_note(report):
    """The lines naming a saved update report ('' when none could be written): the Tk `_update_report_note`."""
    if not report:
        return ""
    return (" A report was saved to " + report + ". If this keeps happening, please attach it to an issue at "
            "github.com/SonicSandbox/surasura/issues.")


class _Update:
    """One *Update now*, from the click until the hand-over or a cancel (the Tk `job` dict)."""

    def __init__(self, info, cls):
        self.info = info
        self.cls = cls
        self.back = cls == "BACK"       # ↩ Back: the updater's Go back, no download
        self.lock = None                # the update lock, once taken
        self.staged = None
        self.error = None
        self.done = False               # the download ended (well or not)
        self.ended = False              # cancelled, failed or closed: nothing more happens
        self.handing = False            # the hand-over is under way: no cancel now
        self.start_held = True          # what the cancel said: start the children held meanwhile
        self.children = None            # the last listing: [{"pid", "name", "stop"}]
        self.progress = (0, 0)
        self.shown = None               # the progress last reported (percent, or MB when the size is unknown)
        self.message = None
        self.job = None                 # its record in the job registry
        self.downloading = None         # the download's thread, once started (it drops the lock at its end)
        self.wake = threading.Event()   # list again now (a Stop, the download's end, a cancel)


class UpdateService:
    """One per window. `settings`: the settings service; `registry`: the window's job registry; `on_quit()`: close the
    app for the helper (called on a worker). `busy()` -> the window's own Anki writing now (names: "Anki sync",
    `JUNBAN_AUTO`); `active()` -> the window's child processes (Popen objects, `surasura_desc` naming them);
    `open_url(url)`: the browser (a worker's call). `poll`: the wait list's period."""

    def __init__(self, settings, registry, on_quit, busy=None, active=None, open_url=None, poll=POLL):
        self.settings = settings
        self.registry = registry
        self.on_quit = on_quit
        self._busy = busy or (lambda: ())
        self._active = active or (lambda: ())
        self._open_url = open_url or webbrowser.open
        self._poll = poll
        self._lock = threading.RLock()
        self._deliver = threading.RLock()
        self._info = None               # the release on offer
        self._cls = "NONE"
        self._failed_version = ""
        self._surfaced = set()          # critical versions already opened once
        self._needs = []                # Failure, newest first
        self._update = None             # the update in flight (or ending)
        self._checking = False
        self._check_failed = None       # CheckFailed: the last check couldn't check
        self._outcome = None            # the last check's: "found" · "none" · "failed"
        self._checked = threading.Condition(self._lock)
        self._quitting = False
        self._held_at_quit = False      # closed while an update waited: the jobs it held stay held
        self._updated = None
        self._back_to = ""              # BETA-AUTO: ↩ Back's version, read once an update landed
        self._staging = None            # BETA-AUTO: the version being copied for the close, or None
        self._ready = None              # BETA-AUTO: (info, marker) staged, put in when the window closes
        self._quiet = None              # PREVIEW-FIRST: the state's `quiet`
        self._feed_mark = None          # PREVIEW-FIRST: the feed as last read (`look_at_feed`)
        self._looks_end = threading.Event()  # the window closes: the looks at the feed end
        self._kept = None               # BETA-AUTO: the locks an armed close holds until this process ends
        self._subscribers = []
        self._state = State(NONE, "", "NONE", "", "", False, False, None, None, (), None, None, (), None, 0)
        registry.gate(self._holds)

    def _holds(self, kind):
        """The registry's gate: while an update holds the children (`updater.children_held`, the Tk `_HOLD`), no job
        but `FREE_KINDS` starts — nor once the window closed mid-update (`quit`: what it held is dropped, never started
        as the window goes, as the Tk `release_children(start=False)`)."""
        if kind in FREE_KINDS:
            return None
        return HELD_REASON if updater.children_held() or self._held_at_quit else None

    # --- reading ------------------------------------------------------------------------------------------------ #
    def state(self):
        with self._lock:
            return self._state

    def subscribe(self, callback):
        """`callback(State)` after every change, in order, on the service's workers."""
        with self._lock:
            self._subscribers.append(callback)

    def skipped(self):
        """Settings' *vX skipped — Offer again*: the skipped version while it is still newer than this one, else ''
        (the Tk `_sync_skipped_row`)."""
        version = str(self.settings.get().get("skipped_version", "") or "")
        try:
            if version and update_checker.parse_version(version) > update_checker.parse_version(__version__):
                return version
        except Exception:
            pass
        return ""

    # --- at start ----------------------------------------------------------------------------------------------- #
    def begin(self):
        """The window opened: on a worker, the last update's outcome (`reconcile`, after the Tk dashboard's timers:
        off under `SURASURA_NO_UI_TIMERS`), then the check (off under `SURASURA_NO_UPDATE_CHECK`) — in that order, so a
        version that just failed is never offered in place again."""
        def work():
            if not os.environ.get("SURASURA_NO_UI_TIMERS"):
                self.reconcile()
            self.check(now=True)
            if not os.environ.get("SURASURA_NO_UI_TIMERS") and os.environ.get(update_checker.PREVIEW_FEED_ENV):
                while not self._looks_end.wait(FEED_EVERY):    # PREVIEW-FIRST: a preview whose files came after the start
                    self.look_at_feed()
        threading.Thread(target=work, name="update-begin", daemon=True).start()

    def reconcile(self):
        """The outcome of an update applied since the last run (the Tk `reconcile_update_result`): reads and clears its
        files, so a worker's call. -> "none" · "ok" · "failed"."""
        self._let_swap_end(stop=self._looks_end.is_set)
        try:
            res = updater.consume_result()
        except Exception:
            res = None
        if self._previews_on():                       # a cancelled update's stage, once nothing holds it — never a
            updater.clean_leftovers(keep_ready=True)  # preview's finished copy (PREVIEW-FIRST)
        else:
            updater.clean_leftovers()
        if not res:
            return "none"
        if res.get("status") == "success":
            try:
                from app import telemetry
                telemetry.send_update_event(res.get("from") or res.get("to") or "")
            except Exception:
                pass
            back_to = self.back_version()         # (a file read: this worker's)
            with self._lock:
                self._updated, self._back_to = __version__, back_to
                snap = self._assign(self._state.state, keep=True)
            self._send(snap)
            return "ok"
        # Failed or interrupted: never tried in place again (its own mark, not a skip: still offered, as a download).
        version = res.get("to") or ""
        if version:
            with self._lock:
                self._failed_version = version
            updater.record_failed_version(version)
        reason = res.get("reason", "")
        report = updater.write_report("install", reason, to_version=version, from_version=res.get("from") or "")
        detail = f" ({reason})" if reason else ""
        self._fail(None, f"The automatic update didn't finish{detail}." + report_note(report), report, version)
        return "failed"

    # --- the check ---------------------------------------------------------------------------------------------- #
    def check(self, now=False):
        """Ask whether a newer release is on offer: on a worker (`now`: on this thread — a worker's). False when the
        test switch is on, *Check for updates* is off (no request at all) or a check is already running."""
        if not self._may_check():
            return False
        with self._lock:
            if self._checking:
                return False
            self._checking = True
        if now:
            self._check()
        else:
            threading.Thread(target=self._check, name="update-check", daemon=True).start()
        return True

    def _may_check(self):
        if os.environ.get("SURASURA_NO_UPDATE_CHECK"):
            return False
        from app import settings_manager
        from app.services.settings import thaw
        return settings_manager.update_check_on(thaw(self.settings.get()))

    def check_again(self):
        """Settings' *Check again* (a worker's call: its press is live until this returns): the check now, on this
        thread -> "found" (on offer: the usual offer), "quiet" (a 🔥 preview that goes in at the close: BETA-AUTO),
        "none" (up to date), "failed" (couldn't check), "off" (the test
        switch, or *Check for updates* off: no request) — or, a check already running (the start's), its answer once it
        ends ("waiting" while it hasn't after CHECK_WAIT): never a second request."""
        if not self._may_check():
            return "off"
        with self._lock:
            if self._checking:
                ended = self._checked.wait_for(lambda: not self._checking, timeout=CHECK_WAIT)
                return (self._outcome or "none") if ended else "waiting"
            self._checking = True
        return self._check()

    def _check(self):
        """The check (`_checking` set by its caller), its outcome logged and kept, the state sent when it changed;
        `_checking` cleared — whatever happens — only after that send, so *Check again*'s wait never answers before the
        window has the state. -> the outcome."""
        try:
            info, cls, failed, gone_wrong, outcome = self._ask()
        except Exception as e:                        # a fault nobody foresaw never leaves the check stuck (HR-14)
            path_utils.write_app_log(f"updates: the check broke ({type(e).__name__}: {e})")
            info, cls, failed, outcome = None, "NONE", None, "failed"
            gone_wrong = CheckFailed("error", time.time(), None, f"{type(e).__name__}: {e}")
        snap, quiet = None, False
        try:
            quiet = cls != "NONE" and info is not None and self._installs_on_close(info, cls)
        except Exception as e:                        # (a settings read: never expected) asked about, as today
            path_utils.write_app_log(f"updates: the quiet install's look failed ({type(e).__name__}: {e})")
        try:
            with self._lock:
                if failed is not None:
                    self._failed_version = failed
                was, self._check_failed, self._outcome = self._check_failed, gone_wrong, outcome
                if quiet:                             # never on offer: copied now, put in at the close
                    quiet = self._update is None and not self._quitting
                    outcome = self._outcome = "quiet" if quiet else outcome   # (*Check again*: no sheet to open)
                    if was != gone_wrong:
                        snap = self._assign(self._state.state, keep=True)
                elif cls != "NONE" and info is not None and self._update is None:
                    self._info, self._cls = info, cls
                    critical = bool(getattr(info, "critical", False))
                    open_now = critical and info.version not in self._surfaced
                    if critical:
                        self._surfaced.add(info.version)
                    snap = self._assign(AVAILABLE, open_now=open_now)
                elif was != gone_wrong:               # Settings' version row: failed (again: its time), or no longer
                    snap = self._assign(self._state.state, keep=True)
            self._send(snap)
        finally:
            with self._lock:
                self._checking = False
                self._checked.notify_all()
        if quiet:
            threading.Thread(target=self._stage_for_close, args=(info,), name="update-stage-quiet",
                             daemon=True).start()
        return outcome

    def _ask(self):
        """GitHub asked and the answer classified -> (info, class, failed version, CheckFailed or None, outcome); the
        outcome in the app log."""
        failure, info, cls, failed = [], None, "NONE", None
        from app import settings_manager
        from app.services.settings import thaw
        current = thaw(self.settings.get())
        try:
            info = update_checker.get_update_info(failure=failure,
                                                  test_versions=settings_manager.update_test_versions_on(current))
        except Exception as e:                        # (it fails soft: never expected)
            failure.append(update_checker.describe_failure(e))
        info = self._newer_preview(info)
        if info is not None:
            try:
                cls, failed = self._class_of(info, current)
            except Exception as e:                    # a step on this PC (a frozen-only one): a newer release is still
                cls = self._manual(info)              # offered, as a download (fail closed), and the log says where
                import traceback
                where = " < ".join(f"{f.name}:{f.lineno}" for f in reversed(traceback.extract_tb(e.__traceback__)[-3:]))
                path_utils.write_app_log(f"updates: a step on this PC failed for v{info.version} "
                                         f"({type(e).__name__}: {e}; in {where}): {cls}")
        gone_wrong = None
        if info is None and failure:
            f = failure[0]
            gone_wrong = CheckFailed(f.why, time.time(), f.reset, f.detail)
            outcome, line = "failed", f"couldn't check for updates ({f.why}: {f.detail})"
        elif info is None:
            outcome, line = "none", f"up to date (v{__version__}; no release found)"
        elif cls != "NONE":
            outcome, line = "found", f"v{info.version} on offer ({cls})"
        elif update_checker.parse_version(info.version) > update_checker.parse_version(__version__):
            outcome, line = "none", f"v{info.version} not offered (skipped; this is v{__version__})"
        else:
            outcome, line = "none", f"up to date (v{__version__}; the latest is v{info.version})"
        path_utils.write_app_log(f"updates: {line}")
        return info, cls, failed, gone_wrong, outcome

    @staticmethod
    def _class_of(info, current):
        """What `info` is for this install and these settings -> (class, the version whose in-app update failed)."""
        failed = updater.failed_version(current)
        return updater.effective_class(
            update_checker.classify_update(__version__, info), info,
            skipped_version=current.get("skipped_version", ""),
            auto_enabled=current.get("auto_update_enabled", True),
            can_apply=updater.can_auto_apply(info),
            failed_version=failed,
        ), failed

    @staticmethod
    def _newer_preview(info):
        """🔥 The preview feed's release in place of GitHub's answer `info` when it is newer than both that and this
        version (the feed is a local folder: it answers offline too)."""
        try:
            preview = update_checker.preview_info()
        except Exception:                             # (it never raises: never expected)
            preview = None
        if preview is None:
            return info
        version = update_checker.parse_version(preview.version)
        if version <= update_checker.parse_version(__version__):
            return info
        if info is not None and version <= update_checker.parse_version(info.version):
            return info
        path_utils.write_app_log(f"updates: the preview feed's v{preview.version} is the newest")
        return preview

    def _manual(self, info):
        """FULL for a release newer than this program that the learner hasn't skipped, else NONE."""
        try:
            skipped = str(self.settings.get().get("skipped_version", "") or "")
        except Exception:
            skipped = ""
        newer = update_checker.parse_version(info.version) > update_checker.parse_version(__version__)
        return "FULL" if newer and info.version != skipped else "NONE"

    # --- the user's choices ------------------------------------------------------------------------------------- #
    def skip(self, version=None):
        """*Skip this version* (the Tk `_skip_update`): `skipped_version` written alone; the offer goes. `version`: the
        one a *Needs you* failure names (else the one on offer). False when there is nothing to skip or an update is
        under way."""
        with self._lock:
            if self._update is not None and not self._update.ended:
                return False
            version = version or getattr(self._info, "version", "")
            if not version:
                return False
            snap = None
            if getattr(self._info, "version", "") == version or self._state.version == version:
                self._info, self._cls = None, "NONE"
                snap = self._assign(NONE)
        self.settings.set({"skipped_version": version})
        self._send(snap)
        return True

    def offer_again(self):
        """*Offer skipped version again* (the Tk `_offer_skipped_again`): the skip forgotten, then checked again."""
        self.settings.set({"skipped_version": ""})
        self.check()

    # --- ↩ Back ------------------------------------------------------------------------------------------------- #
    def back_version(self):
        """↩ Back's version (Settings' 🧪 row's door), or "": the version kept before a test version's or a preview's
        update brought this one (`update_snapshot.back_version`), and no data format moved since. Reads files: a
        worker's call."""
        try:
            return update_snapshot.back_version(__version__, updater.previous_version())
        except Exception as e:
            path_utils.write_app_log(f"updates: the way back couldn't be read ({type(e).__name__}: {e})")
            return ""

    def go_back(self):
        """↩ Back (a worker's call): the updater's Go back to `back_version()` on *Update now*'s own path — the lock, the
        held children, the wait list, the library's locks, the hand-over — this version skipped at the hand-over, so the
        older one never offers it again by itself (*Offer again* does). False when there is no way back, an update is
        under way or the window is closing."""
        version = self.back_version()
        with self._lock:
            if not version or self._update is not None or self._quitting:
                return False
            update = self._update = _Update(update_checker.UpdateInfo(version=version), "BACK")
            self._ready = None                        # (its stage may go: never armed at the close)
        job = self.registry.submit(
            "update", f"Going back to Surasura v{version}", start=lambda job: self._begin(update, job),
            cancel=lambda job: self.cancel(start_held=not self._quitting), on_quit="detach")
        update.job = job
        return True

    # --- 🔥 on close (BETA-AUTO) ------------------------------------------------------------------------------- #
    def _installs_on_close(self, info, cls):
        """Is this offer put in quietly at the close instead of asked about: an in-place update (APP: a failed one is a
        download, FULL, and asks) on `AUTO_CHANNELS` while 🧪 *Test versions* is on."""
        if cls != "APP" or getattr(info, "channel", "stable") not in AUTO_CHANNELS:
            return False
        from app import settings_manager
        from app.services.settings import thaw
        return settings_manager.update_test_versions_on(thaw(self.settings.get()))

    def _previews_on(self):
        """Do previews go in by themselves here: a feed on this PC, the check on, 🧪 on (never raises)."""
        try:
            if not os.environ.get(update_checker.PREVIEW_FEED_ENV) or not self._may_check():
                return False
            from app import settings_manager
            from app.services.settings import thaw
            return settings_manager.update_test_versions_on(thaw(self.settings.get()))
        except Exception:
            return False

    def _feed_preview(self):
        """The feed's preview when it is whole, newer than this version and goes in by itself, else None."""
        from app.services.settings import thaw
        info = update_checker.preview_info()
        if info is None or update_checker.parse_version(info.version) <= update_checker.parse_version(__version__):
            return None
        return info if self._installs_on_close(info, self._class_of(info, thaw(self.settings.get()))[0]) else None

    def look_at_feed(self):
        """(The service's own thread, every FEED_EVERY s.) PREVIEW-FIRST: a preview that came, or became whole, since the
        start is copied now. The feed is read only when its files changed since the last look; GitHub isn't asked."""
        try:
            mark = update_checker.feed_mark()
            if mark is None or mark == self._feed_mark or not self._previews_on():
                return False
            with self._lock:
                if self._checking or self._staging or self._update is not None or self._quitting:
                    return False                      # (the mark isn't kept: looked at again next time)
                offered = getattr(self._info, "version", "")
            info = self._feed_preview()
            self._feed_mark = mark
            if info is None or (offered and update_checker.parse_version(offered) >=
                                update_checker.parse_version(info.version)):
                return False
            return self._stage_for_close(info)
        except Exception as e:
            path_utils.write_app_log(f"updates: the look at the preview feed failed ({type(e).__name__}: {e})")
            return False

    @staticmethod
    def _copy(info):
        """`info`'s program beside this one: the finished copy an earlier session kept, else made now and kept."""
        marker = updater.kept_stage(info)
        if marker is None:
            marker = updater.prepare_update(info, window=False)
            updater.keep_stage(marker)
        return marker

    def _say_quiet(self, quiet):
        with self._lock:
            if self._quiet == quiet or self._quitting:
                return
            self._quiet = quiet
            snap = self._assign(self._state.state, keep=True)
        self._send(snap)

    @staticmethod
    def _let_swap_end(stop=None, wait=SWAP_WAIT, poll=CLOSE_POLL, clock=time.monotonic, sleep=None):
        """(A worker's.) Closed and opened again at once: a preview's swap handed over before this start can't go on while
        this process runs, and gives up by itself. Waited for, and its result, no failure, goes. -> "" once none runs, else
        why it isn't waited for any longer (`stop()`'s words)."""
        until = clock() + wait
        while updater.quiet_swap():
            why = stop() if stop is not None else ""
            if why or clock() >= until:
                return str(why or "the last close's swap hasn't ended")
            (sleep or time.sleep)(poll)
        if updater.forget_blocked():
            path_utils.write_app_log("updates: 🔥 Surasura was opened again before the preview went in: tried again")
        return ""

    # --- PREVIEW-FIRST: a new preview goes in at the start ------------------------------------------------------- #
    def steps_aside(self):
        """(A start, before anything opens.) A start's own swap is under way, its splash up: this start leaves, or the
        swap would wait for it; Surasura opens in the new version — or in this one, by the swapper, should it fail."""
        return bool(updater.quiet_swap().get("window")) and not updater.opened_by_swapper()

    def preview_for_start(self):
        """(Before the library opens; milliseconds.) The preview this start puts in first, or None: previews off, the
        feed not whole or not newer, the last swap's marker or result still there (its outcome is told first), or this
        version already had its try at a start (`updater.note_start_try`: never a loop). Never raises."""
        try:
            if not self._previews_on() or getattr(self.settings, "unread", False) is True:
                return None
            if os.path.exists(updater.marker_path()):     # (first: the swapper writes its result, then removes it)
                if updater.quiet_swap().get("window") is not False:
                    return None                       # (else a close's, of a moment ago: `install_at_start` lets it end)
            elif os.path.exists(updater.result_path()):
                return None
            info = self._feed_preview()
            if info is None:
                return None
            version, step = updater.start_tried()
            if version == info.version:
                kept = updater.kept_marker().get("target_version") == info.version
                if step == updater.START_WAITED:
                    return None if updater.running_children() else info
                if step != updater.START_COPY or not kept:
                    return None
            return info
        except Exception as e:
            path_utils.write_app_log(f"updates: the start's look for a preview failed ({type(e).__name__}: {e})")
            return None

    def install_at_start(self, info, progress=None, waits=None, stop=None, wait=START_WAIT, poll=CLOSE_POLL,
                         clock=time.monotonic, sleep=time.sleep):
        """(A worker's, the start's small window up, the library not open.) `info` copied — or its kept copy checked —
        and put in as at a close (`_put_in`), the swapper opening the new version, or this one again should it fail.
        `stop()` -> why to leave it (*Not now*), looked at until it is armed; `waits(programs)`: what it waits for.
        -> ("installed", "") : this process ends now, this service kept until then (its locks); else (why not, in
        words): open this version. Never raises."""
        version, said = info.version, []

        def give_up(why, result):
            path_utils.write_app_log(f"updates: 🔥 v{version} not put in at this start ({why}); v{__version__} opens")
            said.append(why)
            return result

        def report(done, total):
            if stop is not None and stop():
                raise updater.Cancelled("not now")
            if progress is not None:
                progress(done, total)
        lock, result = None, "broke"
        try:
            until = clock() + START_LOCK_WAIT
            lock = updater.take_update_lock()
            while lock is None and clock() < until:
                sleep(poll)
                lock = updater.take_update_lock()
            if lock is None:
                return give_up("another Surasura update holds its lock", "locked"), said[-1]
            why = self._let_swap_end(stop, poll=poll, clock=clock, sleep=sleep)
            if why:
                result = "stopped" if stop is not None and stop() else "locked"
                return give_up(why, result), said[-1]
            if os.path.exists(updater.marker_path()) or os.path.exists(updater.result_path()):
                return give_up("the last close's swap failed: told once this version is open", "told"), said[-1]
            again = updater.start_tried() == (version, updater.START_WAITED)
            kept = updater.kept_marker().get("target_version") == version
            if not updater.note_start_try(version, updater.START_PUT_IN if kept else updater.START_COPY):
                return give_up("its try couldn't be written down", "no note"), said[-1]
            try:
                marker = updater.kept_stage(info, report) if kept else None
                if kept and marker is None:
                    return give_up("its copy was damaged: it is made again", "gone"), said[-1]
                if marker is None:
                    marker = updater.prepare_update(info, progress_cb=report, window=False)
                    updater.keep_stage(marker)
            except updater.Cancelled as e:
                result = "stopped"
                return give_up(str(e), result), said[-1]
            except Exception as e:
                updater.write_report("copy at the start", e, to_version=version)
                return give_up(str(e), "no copy"), said[-1]
            held, lock = lock, None                   # (`_put_in`'s to let go, or to keep)
            result = self._put_in(info, dict(marker, window=True), held, 0 if again else wait, poll, clock, sleep, give_up,
                                  stop=stop, waits=waits,
                                  before=lambda: updater.note_start_try(version, updater.START_PUT_IN))
            return result, (said[-1] if said else "")
        except Exception as e:
            return give_up(f"{type(e).__name__}: {e}", "broke"), said[-1]
        finally:
            if lock is not None:
                updater.drop_update_lock(lock)
            if result == "busy":                      # nothing failed: tried again — with no wait — at the next start
                updater.note_start_try(version, updater.START_WAITED)
            elif result in ("stopped", "upkeep"):
                updater.note_start_try("", "")

    def _stage_for_close(self, info, stage=None):
        """(A worker.) `info`'s program put together beside this one (`updater.prepare_update`, headless: no splash, no
        new window after the swap) — no update lock, nothing held, nothing stepping aside: the learner's work goes on.
        One at a time; a version already staged isn't staged again. A failure is logged and left: the next check (the
        next start) tries again. -> True when staged."""
        stage = stage or self._copy
        version = getattr(info, "version", "")
        with self._lock:
            ready = self._ready
            if self._staging or self._quitting or self._update is not None \
                    or (ready is not None and ready[0].version == version):
                return False
            self._staging, self._ready = version, None   # (a newer copy discards the older one's folder first)
        self._say_quiet(("copying", version))
        marker = None
        try:
            marker = stage(info)
        except Exception as e:
            path_utils.write_app_log(f"updates: 🔥 v{version} couldn't be copied for the close "
                                     f"({type(e).__name__}: {e}); this version keeps running, tried again next start")
        finally:
            with self._lock:
                self._staging = None
                if marker is not None and not self._quitting and self._update is None:
                    self._ready = (info, marker)
                else:
                    marker = None
            self._say_quiet(("ready", version) if marker is not None else None)
        if marker is not None:
            path_utils.write_app_log(f"updates: 🔥 v{version} is ready: it goes in when Surasura closes")
        return marker is not None

    def install_on_close(self, wait=CLOSE_WAIT, poll=CLOSE_POLL, clock=time.monotonic, sleep=time.sleep):
        """(The closing window's last step, after its own work ended: `MainWindow.shutdown`.) The 🔥 version staged by
        `_stage_for_close` put in: the update lock taken — Piyo's MCP server (`surasura-cli mcp`) and Connect see an
        update staged and step aside by themselves (`mcp_server.step_aside`, Connect's runner) —, Surasura's other
        programs given `wait` s to end (never one stopped from here), the library's locks, the copy kept first
        (`_keep_copy`'s, byte-checked), the swapper armed and started; this process ends next and the OS frees the
        locks. Anything short of that — still copying, another update, a program still running, the store's upkeep,
        the copy or the swapper failing — leaves this version running, logs why and lets everything go: the next close
        tries again (one try a close: never a loop). Never raises. -> "installed", or why not."""
        try:
            return self._install_on_close(wait, poll, clock, sleep)
        except Exception as e:                        # a fault nobody foresaw: this version keeps running
            path_utils.write_app_log(f"updates: 🔥 the install at close broke ({type(e).__name__}: {e})")
            return "broke"

    def _install_on_close(self, wait, poll, clock, sleep):
        with self._lock:
            ready, staging, update = self._ready, self._staging, self._update
        if staging:                                   # (a newer copy may be discarding the ready one's folder)
            path_utils.write_app_log(f"updates: 🔥 v{staging} was still being copied at the close: next start")
            return "staging"
        if ready is None:
            return "none"
        info, marker = ready
        if not self._installs_on_close(info, "APP"):  # 🧪 turned off since: asked about at the next check
            with self._lock:
                self._ready = None
            return "off"
        version = getattr(info, "version", "")
        if (update is not None and not update.ended) or os.path.exists(updater.marker_path()):
            return "another update"                   # *Update now* / ↩ Back handed over (or holds the lock)
        if not os.path.isdir(str(marker.get("staged") or "")):
            with self._lock:
                self._ready = None
            path_utils.write_app_log(f"updates: 🔥 v{version}'s copy is gone: not put in; the next start copies it again")
            return "gone"

        def give_up(why, result):
            path_utils.write_app_log(f"updates: 🔥 v{version} not put in at this close ({why}); "
                                     f"v{__version__} keeps running, tried again next start")
            return result

        lock = updater.take_update_lock()
        if lock is None:
            return give_up("another Surasura update holds its lock", "locked")
        return self._put_in(info, marker, lock, wait, poll, clock, sleep, give_up, stop=self._opened_again)

    @staticmethod
    def _opened_again():
        """(A close, its window's claim let go.) A start that came after it puts the preview in itself: the close leaves,
        or each would wait for the other."""
        from app.instance_name import window_open
        return "Surasura was opened again" if window_open() else ""

    def _put_in(self, info, marker, lock, wait, poll, clock, sleep, give_up, stop=None, waits=None, before=None):
        """A close's and a start's last steps, the update lock (`lock`) held: the wait for other programs, the library's
        locks, its copy, the swapper armed. `stop()` -> why to leave it; `before()`: the start's try written down, False:
        not armed. -> "installed" (the locks kept until this process ends), else `give_up`'s answer, every lock let go."""
        version, held = getattr(info, "version", ""), None
        try:
            deadline = clock() + wait
            while True:
                why = stop() if stop is not None else ""
                if why:
                    return give_up(why, "stopped")
                left = updater.running_children(list(self._active() or ()))
                if not left:
                    break
                if waits is not None:
                    waits([str(c.get("name")) for c in left])
                if clock() >= deadline:
                    return give_up("still running: " + ", ".join(sorted({str(c.get("name")) for c in left})), "busy")
                sleep(poll)
            held = updater.hold_library_locks()
            if held is None:
                return give_up("the library's upkeep is running", "upkeep")
            channel = getattr(info, "channel", "preview")
            try:
                newer = data_formats.moved(getattr(info, "data_formats", None), data_formats.current())
                snapshot = update_snapshot.keep(__version__, version, channel, newer)
            except Exception as e:
                updater.write_report("keep a copy", e, to_version=version)
                return give_up(f"the library's copy couldn't be kept: {e}", "no copy")
            why = stop() if stop is not None else ""
            if why:                                   # (while the library was copied)
                return give_up(why, "stopped")
            if before is not None and not before():
                return give_up("its try couldn't be written down", "no note")
            update_snapshot.record(__version__, version, channel, snapshot, newer)
            try:
                path_utils.write_install_note()
            except Exception as e:
                print(f"Install note: {e}")
            try:
                updater.arm_quietly(marker)
            except Exception as e:
                updater.write_report("start updater", e, to_version=version)
                return give_up(f"the updater couldn't start: {e}", "no updater")
            with self._lock:                          # held until this process ends: the swap comes after (a
                self._kept, self._ready = (lock, held), None   # dropped handle would be closed by the collector)
            held = lock = None
            path_utils.write_app_log(f"updates: 🔥 v{version} goes in now (Surasura closed; its copy is in Backups)")
            return "installed"
        finally:
            if held is not None:
                updater.release_library_locks(held)
            if lock is not None:
                updater.drop_update_lock(lock)

    def open_download(self):
        """*Download* (a manual release) / *Open the download page*: the browser, on a worker."""
        url = getattr(self._info, "notes_url", "") or RELEASES_PAGE
        threading.Thread(target=self._open, args=(url,), name="update-browser", daemon=True).start()

    def _open(self, url):
        try:
            self._open_url(url)
        except Exception as e:
            print(f"Update: the browser couldn't open {url}: {e}")

    def failures(self):
        """*Needs you*'s update entries (Failure: text, at, seen, version, report), newest first."""
        with self._lock:
            return tuple(self._needs)

    def failure(self):
        """The newest failure not looked at yet, in plain words, or None: a `StatusService` provider's shape."""
        with self._lock:
            return next((f.text for f in self._needs if not f.seen), None)

    def mark_seen(self):
        """The user looked at *Needs you*: the update's failures stop counting, and stay listed. Nothing unseen: no new
        state (HR-8, S19)."""
        with self._lock:
            if all(f.seen for f in self._needs):
                return
            self._needs = [f._replace(seen=True) for f in self._needs]
            snap = self._assign(self._state.state, keep=True)
        self._send(snap)

    # --- Update now --------------------------------------------------------------------------------------------- #
    def start(self):
        """*Update now* (the Tk `_do_auto_update` / `_do_installer_update` → `_start_update`). Returns at once: True when
        it began; False when nothing in-app is on offer, an update is already under way (or still ending), or the
        window is closing."""
        with self._lock:
            if self._update is not None or self._info is None or self._quitting or self._cls not in ("APP", "INSTALLER"):
                return False
            update = self._update = _Update(self._info, self._cls)
            self._ready = None                        # (its stage goes: never armed at the close)
        # `detach`: closing never waits for a download — `quit()` cancels it, as the Tk `on_closing` did.
        job = self.registry.submit(
            "update", "Updating Surasura", start=lambda job: self._begin(update, job),
            cancel=lambda job: self.cancel(start_held=not self._quitting), on_quit="detach")
        update.job = job
        return True

    def _begin(self, update, job):
        update.job = job                              # the registry may start it inside submit(): known first
        threading.Thread(target=self._run, args=(update,), name="update-run", daemon=True).start()

    def _run(self, update):
        try:
            self._steps(update)
        except Exception as e:                        # a fault nobody foresaw never leaves it stuck (HR-14)
            self._broke(update, e)

    def _broke(self, update, error):
        """An unexpected fault in *Update now*'s run: everything it holds let go — the update lock (here, when no
        download was started to drop it), the held children, its job — and the failure said, as a failed download's."""
        print(f"Update: {error}")
        with self._lock:
            started = update.downloading is not None
            if not started:
                update.done = True                    # no download to end: this run drops the lock (`_end`)
        if not self._end(update, start_held=True, discard=started):
            return                                    # cancelled meanwhile: the cancel said so
        report = updater.write_report("update", error, to_version=getattr(update.info, "version", ""))
        self._fail(update, f"The update stopped: {error}." + report_note(report), report)

    def _steps(self, update):
        info = update.info
        if update.back:
            manual = False
            stage = lambda info, progress_cb=None: updater.prepare_go_back(progress_cb=progress_cb)  # noqa: E731
        elif update.cls == "APP":
            manual = not updater.can_auto_apply(info)  # no updater.exe (a source checkout), or a list it may not write
            stage = updater.prepare_update
        else:
            manual = not path_utils.is_frozen()
            stage = updater.prepare_installer
        if manual:
            self._open(info.notes_url or RELEASES_PAGE)
            self._over(update, None)
            return
        lock = updater.take_update_lock()
        if lock is None:                              # another install's update, or a command line's
            self._over(update, "Another Surasura update is already in progress.")
            return
        updater.hold_children()
        with self._lock:
            update.lock = lock
            ended = update.ended
            if not ended:
                snap = self._assign(DOWNLOADING, done=0, total=0)
        if ended:                                     # cancelled while the lock was taken
            updater.drop_update_lock(lock)
            updater.release_children(start=update.start_held)
            if update.start_held:
                self.registry.reschedule()
            self._close_job(update, cancelled=True)
            return
        self._send(snap)
        update.downloading = threading.Thread(target=self._download, args=(update, stage), name="update-download",
                                              daemon=True)
        update.downloading.start()
        self._wait(update)

    def _download(self, update, stage):
        try:
            staged, error = stage(update.info, progress_cb=lambda done, total: self._progress(update, done, total)), None
        except Exception as e:
            staged, error = None, e
        with self._lock:
            update.staged, update.error, update.done = staged, error, True
            ended = update.ended
        if ended:
            # Cancelled (or closed) while it downloaded: its staging goes and the lock is freed only now, so a new
            # *Update now* never stages into the folder this download was still writing (the Tk `_update_downloaded`).
            updater.discard_staged()
            updater.drop_update_lock(update.lock)
            self._close_job(update, cancelled=True)
            return
        if error is not None:
            if not self._end(update, start_held=True):
                return                                # cancelled at the same moment: the cancel said so
            if update.back:
                report = updater.write_report("go back", error, to_version=getattr(update.info, "version", ""))
                self._fail(update, BACK_FAILED.format(error=error) + report_note(report), report)
                return
            if isinstance(error, updater.DownloadError):
                report = updater.write_report("download", error.detail, to_version=getattr(update.info, "version", ""))
                said = NOT_VERIFIED if tls.refused(error) else OFFLINE
                self._fail(update, said + report_note(report), report, retry=True)
                return
            report = updater.write_report("download", error, to_version=getattr(update.info, "version", ""))
            self._fail(update, f"Couldn't download the update: {error}. You can try again later, or update manually "
                               "from the releases page." + report_note(report), report)
            return
        update.wake.set()

    def _progress(self, update, done, total):
        shown = int(done * 100 / total) if total else done // _MB
        with self._lock:
            update.progress = (done, total)
            if shown == update.shown or update.ended or update.done:
                return
            update.shown = shown
            snap = self._assign(DOWNLOADING, done=done, total=total, programs=self._programs(update),
                                message=update.message)
        what = f"Getting v{update.info.version} ready" if update.back else "Downloading the update"
        update.job.progress(f"{what} {shown} %" if total else f"{what} {shown} MB")
        self._send(snap)

    # --- the wait ----------------------------------------------------------------------------------------------- #
    def _wait(self, update):
        """Every `poll` seconds until it hands over or ends (the Tk `_update_poll`): list what still runs, say it, and
        hand over once the download is done and nothing is left."""
        while True:
            update.wake.clear()
            children = self._listing()
            with self._lock:
                if update.ended:
                    return
                if children is None:                  # the look failed: the last list stands until the next (HR-16)
                    children = update.children or []
                update.children = children
                if children:
                    update.message = None
                done, error = update.done, update.error
            if done and error is None and not children:
                if self._hand_over(update):
                    return
            elif not (done and error is not None):
                self._say(update)
            update.wake.wait(self._poll)

    def _busy_entries(self):
        """The window's own work that writes to Anki (the Tk `_busy_threads`): waited for, no Stop. A thread here holding
        the Anki writer lock is one entry naming what it writes; when that is the automatic step, in place of Junban's
        own entry — never listed twice."""
        from app import anki_connect, locks
        writing = locks.held_in_process(anki_connect.WRITER_LOCK)
        busy = []
        for name in self._busy() or ():
            if name == JUNBAN_AUTO and writing == anki_connect.AUTOMATIC_STEP:
                continue
            busy.append({"pid": None, "name": name, "stop": None})
        if writing is not None:
            busy.append({"pid": None, "name": f"Writing to Anki ({writing or 'Surasura'})", "stop": None})
        # The registry's running jobs (the Qt window's Generate, indexer, sync, 順 …), each keyed by its job (two may
        # share a label: HR-4): *Stop it* cancels the job as its own Cancel does — but a job with no cancel (the sync,
        # the backlog read, 順) or one that quits with `wait` (an Anki write, Generate writing your list: it can't
        # stop) is only waited for, as Tk; 順's own row goes while the writer lock's row names its automatic step
        # (IK-18). A job's child process (its `pid`) is listed as the job alone (`_listing`). A recorded job is a child
        # the window passes in `active()`: listed there, never twice.
        for view in self.registry.live():
            if not view.gated or view.kind == "update" or view.state not in (jobs_module.RUNNING,
                                                                              jobs_module.CANCELLING):
                continue
            if view.kind == "junban" and writing == anki_connect.AUTOMATIC_STEP:
                continue
            stop = (None if view.on_quit == "wait" or not view.can_cancel
                    else (lambda job_id=view.id: self.registry.cancel(job_id)))
            busy.append({"pid": view.pid, "key": ("job", view.id), "name": view.label, "stop": stop})
        return busy

    def _listing(self):
        """What still runs (the Tk `_list_update_children`), or None when it couldn't be read. The window's own
        children (Generate's analyzer, the indexer: `Surasura.exe …` in a frozen build, so the scan finds them too)
        are their jobs' rows alone — never also *Another Surasura window*, whose Stop would end one at once."""
        try:
            busy = self._busy_entries()
            own = {entry["pid"] for entry in busy if entry.get("pid")}
            return busy + [child for child in updater.running_children(list(self._active() or ()))
                           if child.get("pid") not in own]
        except Exception as e:
            print(f"Update: {e}")
            return None

    @staticmethod
    def _key(child):
        return child.get("key") or child.get("pid") or child.get("name")

    @classmethod
    def _programs(cls, update):
        return tuple(Program(cls._key(c), c.get("name"), c.get("stop") is not None) for c in update.children or ())

    def _say(self, update):
        """The state while it waits, sent only when it changed."""
        with self._lock:
            if update.ended or update.handing:
                return
            programs = self._programs(update)
            state = WAITING if update.done else DOWNLOADING
            done, total = update.progress
            now = self._state
            if (now.state, now.programs, now.message) == (state, programs, update.message):
                return                                # the download's progress is `_progress`'s to say
            snap = self._assign(state, done=done, total=total, programs=programs, message=update.message)
        if programs:
            update.job.progress("Waiting for " + ", ".join(p.name for p in programs))
        self._send(snap)

    def stop(self, key=None):
        """*Stop it* for one program (`key`: its Program's key), or every one that can be stopped (None). Wait-only
        entries are never stopped. On a worker; the list is read again at once. False when there was nothing to stop."""
        with self._lock:
            update = self._update
            if update is None or update.ended:
                return False
            targets = [c for c in update.children or ()
                       if c.get("stop") is not None and (key is None or self._key(c) == key)]
        if not targets:
            return False

        def work():
            for child in targets:
                try:
                    child["stop"]()
                except Exception:
                    pass
            update.wake.set()
        threading.Thread(target=work, name="update-stop", daemon=True).start()
        return True

    def _hand_over(self, update):
        """The final step (the Tk `_apply_and_restart`): the last check, the library's locks, the install note (K100),
        the marker and the helper's launch, then `on_quit`. -> True when it handed over or gave up; False when
        something started meanwhile (the wait goes on)."""
        try:
            if self._busy_entries() or not updater.can_update_now(list(self._active() or ())):
                return False
        except Exception as e:
            print(f"Update: {e}")
            return False
        with self._lock:
            if update.ended:
                return True
            update.handing = True
        # The library store's helper (a detached process, not a child): its maintenance lock, every language, held
        # from here until this process exits — the swap comes after (Library_Store_Spec §7).
        held = updater.hold_library_locks()
        if held is None:
            with self._lock:
                update.handing = False
                update.message = "Waiting for the library's upkeep to finish"
            self._say(update)
            return False
        if not self._keep_copy(update, held):
            return True
        try:
            path_utils.write_install_note()
        except Exception as e:
            print(f"Install note: {e}")
        with self._lock:
            snap = self._assign(READY)
        self._send(snap)
        skipped = None
        try:
            if update.back:                           # the version left is never offered again by itself
                skipped = str(self.settings.get().get("skipped_version", "") or "")
                self.settings.set({"skipped_version": __version__})
            updater.arm_and_launch(update.staged)
            if update.back or getattr(update.info, "channel", "stable") not in update_snapshot.TEST_CHANNELS:
                update_snapshot.forget()          # (armed: the old way back no longer holds; kept if arming failed)
        except Exception as e:
            if skipped is not None:
                try:
                    self.settings.set({"skipped_version": skipped})
                except Exception as put_back:         # (never keeps the library's locks: they are let go below)
                    path_utils.write_app_log(f"updates: the skip couldn't be put back ({put_back})")
            updater.release_library_locks(held)
            with self._lock:
                update.handing = False
            self._end(update, start_held=True)
            report = updater.write_report("start updater", e, to_version=getattr(update.info, "version", ""))
            self._fail(update, f"Couldn't start the updater: {e}." + report_note(report), report)
            return True
        self._close_job(update)
        try:
            self.on_quit()                            # updater.exe waits on this process; the OS frees the locks
        except Exception as e:
            print(f"Update: closing for the updater failed: {e}")
        return True

    def _keep_copy(self, update, held):
        """A test version's or a preview's update (never ↩ Back): the library's copy kept and the way back recorded,
        with the library's locks `held` (nothing writes the stores). -> False when the copy couldn't be made: the update
        stopped and said so, everything let go, nothing changed."""
        channel = getattr(update.info, "channel", "stable")
        if update.back or channel not in update_snapshot.TEST_CHANNELS:
            return True                               # (its old way back is forgotten once armed: `_hand_over`)
        version = getattr(update.info, "version", "")
        try:
            newer = data_formats.moved(getattr(update.info, "data_formats", None), data_formats.current())
            snapshot = update_snapshot.keep(__version__, version, channel, newer)
        except Exception as e:
            updater.release_library_locks(held)
            with self._lock:
                update.handing = False
            self._end(update, start_held=True, discard=True)
            report = updater.write_report("keep a copy", e, to_version=version)
            self._fail(update, SNAPSHOT_FAILED.format(error=e) + report_note(report), report)
            return False
        update_snapshot.record(__version__, version, channel, snapshot, newer)
        return True

    # --- cancelling and ending ---------------------------------------------------------------------------------- #
    def cancel(self, start_held=True):
        """*Cancel* / Esc / closing the sheet (the Tk `_cancel_update`): nothing armed, the update lock released (at once
        when downloaded; else when the download ends, which discards it), the held children free to start (those asked
        for meanwhile start now — not when the window is closing: `start_held=False`); offered again. False when there
        is nothing to cancel, or mid-swap."""
        with self._lock:
            update = self._update
            if update is None or update.ended or update.handing:
                return False
        if not self._end(update, start_held, discard=True):
            return False
        with self._lock:
            done = update.done
            snap = self._assign(AVAILABLE, message="Update cancelled.") if self._info is not None else self._assign(NONE)
        if done:
            self._close_job(update, cancelled=True)
        elif update.job is not None:
            update.job.cancel()                       # listed as stopping until the download ends
        self._send(snap)
        return True

    def quit(self):
        """The window closes (the Tk `on_closing`): an update still waiting is cancelled and nothing held starts. Call it
        before the registry's `quit`."""
        self._looks_end.set()
        with self._lock:
            self._quitting = True
            update = self._update
            self._held_at_quit = update is not None and not update.ended
        self.cancel(start_held=False)

    def _end(self, update, start_held=True, discard=False):
        """The Tk `_end_update`: ended once; the update lock dropped when the download is over (else by it); children
        released. -> False when it had ended already."""
        with self._lock:
            if update.ended:
                return False
            update.ended, update.start_held = True, start_held
            done = update.done
        update.wake.set()
        if done:
            if discard:
                updater.discard_staged()
            updater.drop_update_lock(update.lock)
        if update.lock is not None:
            updater.release_children(start=start_held)
            if start_held:                            # the jobs held meanwhile start — not when the window closes:
                self.registry.reschedule()            # the registry's `quit` cancels them, as Tk dropped its children
        return True

    def _close_job(self, update, cancelled=False, message=None, ok=True):
        if update.job is not None:
            update.job.finish(ok=ok, message=message, cancelled=cancelled)
        with self._lock:
            if self._update is update:
                self._update = None

    def _over(self, update, message):
        """It never began (a manual download, or another update holds the lock): offered again, as before."""
        with self._lock:
            update.ended = True
            snap = self._assign(AVAILABLE, message=message) if self._info is not None else None
        self._close_job(update)
        self._send(snap)

    def _fail(self, update, message, report, version=None, retry=False):
        """A failure: the bar's `failed` state and a *Needs you* entry — never a dialog. `retry` (the connection let the
        download down): the release stays on offer instead, the failure its message and *Update now* its *Try again*."""
        with self._lock:
            version = version if version is not None else getattr(getattr(update, "info", None), "version", "")
            self._needs.insert(0, Failure(message, time.time(), False, version, report))
            del self._needs[NEEDS_YOU_KEPT:]
            if retry and self._info is not None:
                snap = self._assign(AVAILABLE, message=message, report=report, retry=True)
            else:
                snap = self._assign(FAILED, message=message, report=report, version=version)
        if update is not None:
            self._close_job(update, ok=False, message=message)
        self._send(snap)

    # --- states ------------------------------------------------------------------------------------------------- #
    def _assign(self, state, done=None, total=None, programs=(), message=None, report=None, open_now=False,
                version=None, keep=False, retry=False):
        """The new state (inside `self._lock`), numbered. `keep`: the same state with the failures / outcome renewed."""
        now = self._state
        if keep:
            self._state = now._replace(needs_you=tuple(self._needs), updated=self._updated, open_now=False,
                                       seq=now.seq + 1, check_failed=self._check_failed, back_to=self._back_to,
                                       quiet=self._quiet)
            return self._state
        update = self._update
        if update is not None and update.back and not update.ended:   # ↩ Back under way: its version, no offer's words
            self._state = State(state, version if version is not None else update.info.version, "BACK", "", "", False,
                                False, done, total, tuple(programs), message, report, tuple(self._needs),
                                self._updated, now.seq + 1, False, self._check_failed, True, self._back_to,
                                self._quiet)
            return self._state
        info = self._info
        cls = self._cls if info is not None else "NONE"
        self._state = State(
            state, version if version is not None else getattr(info, "version", ""), cls,
            body(cls, info, self._failed_version) if info is not None else "", getattr(info, "notes_url", "") or "",
            bool(getattr(info, "critical", False)), open_now, done, total, tuple(programs), message, report,
            tuple(self._needs), self._updated, now.seq + 1, retry, self._check_failed, False, self._back_to,
            self._quiet)
        return self._state

    def _send(self, snap):
        """Deliver `snap`, one delivery at a time, and only while it is still the newest."""
        if snap is None:
            return
        with self._deliver:
            with self._lock:
                if snap.seq != self._state.seq:
                    return
                subscribers = list(self._subscribers)
            for callback in subscribers:
                try:
                    callback(snap)
                except Exception as e:                # a listener's fault never stops an update
                    print(f"Update: a listener failed: {e}")
