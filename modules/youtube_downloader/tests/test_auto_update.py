# SPDX-License-Identifier: GPL-3.0-or-later
"""yt-dlp keeps itself up to date, weekly (`auto_update.py`, YTDLP-AUTO 3.0.29; Sonic 2026-12-18).

What a wrong answer would cost:
  * an old yt-dlp — a common reason YouTube refuses downloads (a laptop sat 7 weeks behind: 2026.10.26 → 2026.12.12);
  * an update asked every start, or a second downloader — each ask is GitHub's and a download of ~18 MB: at most once a
    week, through the update the ⋯ → *Update yt-dlp* press already runs (`ytdlp_manager.update`, `yt-dlp -U`);
  * an update beside a download, a playlist's rest, a Generate or Connect's fetch — one yt-dlp run at a time;
  * a dialog, an error or a crash offline, without the module, or for a learner who never downloaded yt-dlp (it is
    never fetched for the first time by itself) — one log line, and the next week again.

yt-dlp is a fake update and a fake version read (the claim is when the update runs, what is kept, what is said):
nothing reaches the network and no child starts.
"""
import datetime
import json
import os
import subprocess
import sys
import threading

import pytest

from app.services import gentle, jobs
from app.services.jobs import JobRegistry
from modules.youtube_downloader import auto_update as A
from modules.youtube_downloader import downloader_view, ytdlp_manager

DAY = 24 * 3600
NOW = datetime.datetime(2026, 12, 18, 19, 30, tzinfo=datetime.timezone.utc).timestamp()
OLD, NEW = "2026.10.26", "2026.12.12"
OFFLINE = ("ERROR: Unable to obtain version info (<urlopen error [Errno 11001] getaddrinfo failed>); Please try again "
           "later or visit  https://github.com/yt-dlp/yt-dlp/releases/latest")


@pytest.fixture
def home(tmp_path, monkeypatch):
    """The managed bin folder in a temp root, the binary there (as a first download leaves it), the test gate off,
    and the app log caught."""
    monkeypatch.setattr(ytdlp_manager, "persistent_root", lambda: str(tmp_path))
    os.makedirs(os.path.dirname(ytdlp_manager.get_ytdlp_path()))
    open(ytdlp_manager.get_ytdlp_path(), "wb").close()
    monkeypatch.delenv(A.NO_CHECK_ENV, raising=False)
    said = []
    monkeypatch.setattr(A, "_log", said.append)
    monkeypatch.setattr(gentle, "_current", [None])          # no window's scheduler: its turn is always now
    return said


class _YtDlp:
    """`ytdlp_manager.update` and `current_version` faked: `versions` are what `--version` says before and after; the
    update's own lines (`said`) go to its log; `stop` makes it a quit mid-way (its child ended: None, "Stopped.")."""

    def __init__(self, before=OLD, after=NEW, said=None, result="path", stop=False, hold=None):
        self.versions = [before, after]
        self.said = said if said is not None else ([f"Updated yt-dlp to stable@{after}"] if after != before
                                                   else [f"yt-dlp is up to date (stable@{after})"])
        self.result, self.stop, self.hold = result, stop, hold
        self.calls = []

    def version(self, log=None):
        return self.versions[0] if not self.calls else self.versions[-1]

    def update(self, log=print, should_stop=None, below=False):
        self.calls.append({"below": below, "should_stop": should_stop})
        if self.hold is not None:
            self.hold.wait(5)
        log("Updating yt-dlp (self-update) ...")
        if self.stop or (should_stop is not None and should_stop()):
            log("Stopped.")
            return None
        for line in self.said:
            log(line)
        return ytdlp_manager.get_ytdlp_path() if self.result == "path" else None


def _state(tried=None, **more):
    state = dict(more)
    if tried is not None:
        state["tried_at"] = A._iso(tried)
    return state


def _keep(state):
    os.makedirs(os.path.dirname(A.path()), exist_ok=True)
    with open(A.path(), "w", encoding="utf-8") as f:
        json.dump(state, f)


def _kept():
    with open(A.path(), encoding="utf-8") as f:
        return json.load(f)


def _attempt(registry, yt, settings=None, now=NOW, **kw):
    """One look, then its job (when it made one) waited to its end."""
    outcome = A.attempt(settings if settings is not None else {"update_check_enabled": True}, registry, now=now,
                        update=yt.update, version=yt.version, **kw)
    for job in [j for j in registry._jobs if j.label == A.LABEL]:
        assert job.wait(5)
    return outcome


# --- when ------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_week_since_the_last_check_updates_through_the_presss_own_update(home, language):
    # The update is the manual one (`ytdlp_manager.update`: yt-dlp's own check of its latest release, then its
    # download), started below normal priority, as an automatic `youtube` job (the registry: one yt-dlp run at a
    # time). The library's language changes nothing (yt-dlp is one program for both).
    _keep(_state(NOW - 7 * DAY - 60))
    registry, yt = JobRegistry(), _YtDlp()
    assert _attempt(registry, yt, {"update_check_enabled": True, "target_language": language}) == A.STARTED
    assert len(yt.calls) == 1 and yt.calls[0]["below"] is True
    [view] = registry.snapshot()
    assert view.kind == "youtube" and view.automatic and view.state == jobs.DONE and not view.cancelled
    assert view.cause is not None and view.cause.line == A.WHY
    kept = _kept()
    assert kept["tried_at"] == A._iso(NOW) and kept["outcome"] == A.UPDATED and kept["version"] == NEW
    assert home == [f"yt-dlp {OLD} → {NEW}"], "one line in the app's log"


def test_never_checked_on_this_computer_updates_at_the_first_look(home):
    # A first start after this lands: the laptop that was 7 weeks behind is brought up to date at once.
    registry, yt = JobRegistry(), _YtDlp()
    assert _attempt(registry, yt) == A.STARTED and len(yt.calls) == 1
    assert _kept()["outcome"] == A.UPDATED


def test_up_to_date_is_said_and_kept_as_such(home):
    registry, yt = JobRegistry(), _YtDlp(before=NEW, after=NEW)
    assert _attempt(registry, yt) == A.STARTED
    assert _kept()["outcome"] == A.UP_TO_DATE and home == [f"yt-dlp is up to date ({NEW})"]


def test_under_a_week_nothing_is_asked(home):
    _keep(_state(NOW - 7 * DAY + 60))
    registry, yt = JobRegistry(), _YtDlp()
    assert _attempt(registry, yt) == A.NOT_DUE
    assert yt.calls == [] and registry.snapshot() == () and home == []


def test_a_clock_that_went_back_makes_it_due(home):
    # A last try "in the future" (the clock was set back) would otherwise wait for weeks.
    _keep(_state(NOW + 3 * DAY))
    registry, yt = JobRegistry(), _YtDlp()
    assert _attempt(registry, yt) == A.STARTED


def test_a_torn_state_file_reads_as_never_checked(home):
    os.makedirs(os.path.dirname(A.path()), exist_ok=True)
    with open(A.path(), "w", encoding="utf-8") as f:
        f.write('{"tried_at": "2026-12-1')
    assert _attempt(JobRegistry(), _YtDlp()) == A.STARTED


# --- nothing to do ---------------------------------------------------------------------------------------------- #
def test_no_ytdlp_downloaded_yet_nothing_is_fetched(home):
    # The module is there but the learner never downloaded with it: yt-dlp is never fetched for the first time by
    # itself (its first download stays the learner's press), and no file is written.
    os.remove(ytdlp_manager.get_ytdlp_path())
    registry, yt = JobRegistry(), _YtDlp()
    assert _attempt(registry, yt) == A.NO_YTDLP
    assert yt.calls == [] and registry.snapshot() == () and not os.path.exists(A.path())


@pytest.mark.parametrize("settings", [{"update_check_enabled": False}])
def test_check_for_updates_off_asks_nothing(home, settings):
    registry, yt = JobRegistry(), _YtDlp()
    assert _attempt(registry, yt, settings) == A.NOT_ALLOWED
    assert yt.calls == [] and not os.path.exists(A.path())


def test_the_suites_gate_asks_nothing(home, monkeypatch):
    monkeypatch.setenv(A.NO_CHECK_ENV, "1")
    registry, yt = JobRegistry(), _YtDlp()
    assert _attempt(registry, yt) == A.NOT_ALLOWED and yt.calls == []


# --- offline, failures ------------------------------------------------------------------------------------------ #
def test_offline_one_log_line_no_raise_and_next_week_again(home):
    # yt-dlp -U offline prints its ERROR line and exits; nothing is raised; the week's try is spent (claimed before
    # the ask), so it is asked again a week on — not at every start.
    registry, yt = JobRegistry(), _YtDlp(after=OLD, said=[OFFLINE])
    assert _attempt(registry, yt) == A.STARTED
    kept = _kept()
    assert kept["outcome"] == A.FAILED and kept["tried_at"] == A._iso(NOW) and kept["version"] == OLD
    assert len(home) == 1 and home[0].startswith("yt-dlp's weekly update failed") and "next week" in home[0]
    [view] = registry.snapshot()
    assert view.state == jobs.DONE, "quiet: never a failed job in the bar"
    yt2 = _YtDlp()
    assert _attempt(JobRegistry(), yt2, now=NOW + 6 * DAY) == A.NOT_DUE and yt2.calls == []
    assert _attempt(JobRegistry(), yt2, now=NOW + 7 * DAY) == A.STARTED and len(yt2.calls) == 1


def test_an_update_that_raises_is_one_line_and_never_reaches_the_thread(home):
    class Broken(_YtDlp):
        def update(self, log=print, should_stop=None, below=False):
            self.calls.append(below)
            raise OSError("disk full")
    registry, yt = JobRegistry(), Broken()
    assert _attempt(registry, yt) == A.STARTED
    assert _kept()["outcome"] == A.FAILED and len(home) == 1 and "disk full" in home[0]


def test_a_redownload_that_failed_is_a_failure(home):
    # `update`'s own fallback (its self-update raised, the re-download too) answers None.
    registry, yt = JobRegistry(), _YtDlp(after=OLD, said=["Re-download failed: timed out"], result=None)
    assert _attempt(registry, yt) == A.STARTED
    assert _kept()["outcome"] == A.FAILED and "Re-download failed" in home[0]


def test_a_state_that_cant_be_written_asks_nothing(home, monkeypatch):
    # An attempt that can't be kept would be asked at every look: it asks nothing, no job in the bar, and the look
    # comes again in an hour (NOT_DUE), never every five minutes.
    monkeypatch.setattr(A, "_write", lambda state: False)
    registry, yt = JobRegistry(), _YtDlp()
    assert _attempt(registry, yt) == A.NOT_DUE
    assert yt.calls == [] and registry.snapshot() == ()


# --- never beside another run ----------------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind", ["youtube", "generate", "transcribe", jobs.CONNECT_KIND])
def test_during_a_download_a_generate_a_hearing_or_connects_mining_it_waits(home, kind):
    # A download (or a playlist's rest, Ukai's links: all `youtube` jobs), a Generate, the downloader's hearing (its
    # sound fetched by yt-dlp) or Connect mining (Anki Miner's fetch runs this yt-dlp): it waits, then goes.
    registry, yt = JobRegistry(), _YtDlp()
    busy = registry.record(kind, "running", automatic=False)
    assert _attempt(registry, yt) == A.WAIT
    assert yt.calls == [] and not os.path.exists(A.path())
    busy.finish()
    assert _attempt(registry, yt) == A.STARTED and len(yt.calls) == 1


def test_the_schedulers_turn_holds_it(home, monkeypatch):
    # gentle's `ytdlp-update` (BACKGROUND): never while the PC is busy; on a gentle PC one heavy job at a time.
    assert A.KIND in gentle.BACKGROUND and A.KIND not in gentle.HEAVY
    monkeypatch.setattr(gentle, "hold", lambda kind: gentle.BUSY_NOW if kind == A.KIND else None)
    registry, yt = JobRegistry(), _YtDlp()
    assert _attempt(registry, yt) == A.WAIT and yt.calls == []


def test_a_users_download_asked_while_it_waits_goes_first_and_it_is_asked_again(home):
    # Submitted behind a running automatic run (a playlist's rest), the update waits in the registry; the learner's
    # Download pressed meanwhile absorbs it (the registry's rule for a queued automatic job of its kind): nothing was
    # claimed, so the next look asks again.
    registry, yt = JobRegistry(), _YtDlp()
    rest = registry.submit("youtube", "rest", lambda job: None, automatic=True)
    outcome = A.attempt({}, registry, now=NOW, update=yt.update, version=yt.version, busy=lambda r: False)
    assert outcome == A.STARTED
    job = [j for j in registry._jobs if j.label == A.LABEL][0]
    assert job.state in (jobs.QUEUED, jobs.WAITING)
    registry.submit("youtube", "Downloading", lambda j: None)        # the learner's own press
    assert job.wait(5) and job.cancelled and yt.calls == []
    assert not os.path.exists(A.path()), "never claimed: asked again"
    rest.finish()


def test_a_quit_mid_update_keeps_the_week_unspent(home):
    # The app's quit began while yt-dlp updated: its child is ended (`should_stop`), and the try is given back — the
    # next start asks again rather than waiting a week with an old yt-dlp.
    before = _state(NOW - 9 * DAY, outcome=A.UP_TO_DATE, version=OLD)
    _keep(before)
    quitting = []

    class Quitting(_YtDlp):
        def update(self, log=print, should_stop=None, below=False):
            quitting.append(1)                                      # the quit begins now
            return super().update(log, should_stop, below)
    registry, yt = JobRegistry(), Quitting()
    assert _attempt(registry, yt, stopped=lambda: bool(quitting)) == A.STARTED
    assert len(yt.calls) == 1 and _kept() == before
    assert home == [], "a stop is no failure"


def _running(registry, yt):
    """The update's job once its fake yt-dlp is under way."""
    job = [j for j in registry._jobs if j.label == A.LABEL][0]
    for _ in range(250):
        if yt.calls:
            return job
        threading.Event().wait(0.02)
    raise AssertionError("the update never started")


def test_the_learners_stop_in_the_bar_ends_the_child_and_keeps_the_week_spent(home):
    # A stop pressed on the bar's job is "not now": yt-dlp's child is ended (`should_stop`), and the week stays
    # claimed — asked again next week, never five minutes on (and again, and again).
    registry, gate = JobRegistry(), threading.Event()
    yt = _YtDlp(hold=gate)
    A.attempt({}, registry, now=NOW, update=yt.update, version=yt.version)
    job = _running(registry, yt)
    assert job.cancel()
    gate.set()
    assert job.wait(5) and job.view().cancelled
    assert yt.calls[0]["should_stop"]() is True
    assert _kept() == _state(NOW) and home == []
    assert A.attempt({}, JobRegistry(), now=NOW + 300, update=yt.update, version=yt.version) == A.NOT_DUE


def test_a_learners_stop_before_it_started_keeps_the_week_spent_and_the_quits_gives_it_back(home):
    registry, yt = JobRegistry(), _YtDlp()
    rest = registry.submit("youtube", "rest", lambda job: None, automatic=True)
    A.attempt({}, registry, now=NOW, update=yt.update, version=yt.version, busy=lambda r: False)
    job = [j for j in registry._jobs if j.label == A.LABEL][0]
    assert job.cancel() and job.wait(5) and yt.calls == []
    assert _kept() == _state(NOW), "the learner's stop: spent"
    os.remove(A.path())
    quitting = []
    A.attempt({}, registry, now=NOW, stopped=lambda: bool(quitting), update=yt.update, version=yt.version,
              busy=lambda r: False)
    job = [j for j in registry._jobs if j.label == A.LABEL and not j.ended.is_set()][0]
    quitting.append(1)
    assert job.cancel() and job.wait(5) and yt.calls == []
    assert not os.path.exists(A.path()), "the quit: given back"
    rest.finish()


# --- the thread ------------------------------------------------------------------------------------------------- #
def test_keep_looks_until_its_stop_and_survives_a_look_that_raises(home, monkeypatch):
    looks, stop = [], threading.Event()

    def look(settings, registry, stopped=None, **kw):
        looks.append(settings)
        if len(looks) == 1:
            raise RuntimeError("a bad look")
        stop.set()
        return A.NOT_DUE
    monkeypatch.setattr(A, "attempt", look)
    monkeypatch.setattr(A, "LOOK_S", 0.01)
    monkeypatch.setattr(A, "IDLE_S", 0.01)
    A.keep(lambda: {"n": 1}, JobRegistry(), stop)
    assert len(looks) == 2


def test_start_is_one_daemon_thread(home, monkeypatch):
    stop = threading.Event()
    stop.set()
    thread = A.start(lambda: {}, JobRegistry(), stop)
    thread.join(5)
    assert thread.daemon and not thread.is_alive() and thread.name == A.KIND


# --- the press stays as it was ---------------------------------------------------------------------------------- #
def test_the_manual_update_is_unchanged_at_normal_priority(monkeypatch):
    # ⋯ → Update yt-dlp: the same call, no `below` — the learner's press runs at normal priority, as before.
    asked = []
    downloader_view.run_update(print, should_stop=None, update=lambda log, should_stop=None, **kw: asked.append(kw))
    assert asked == [{}]


@pytest.mark.parametrize("below", [False, True])
def test_the_self_updates_child_is_below_normal_only_when_asked(tmp_path, monkeypatch, below):
    monkeypatch.setattr(ytdlp_manager, "persistent_root", lambda: str(tmp_path))
    os.makedirs(os.path.dirname(ytdlp_manager.get_ytdlp_path()))
    open(ytdlp_manager.get_ytdlp_path(), "wb").close()
    started = []

    class Proc:
        returncode = 0

        def __init__(self, cmd, **kw):
            started.append((cmd, kw))

        def communicate(self, timeout=None):
            return "yt-dlp is up to date", ""
    monkeypatch.setattr(ytdlp_manager.subprocess, "Popen", Proc)
    monkeypatch.setattr(ytdlp_manager.sys, "platform", "win32")      # (the one `sys`: power reads it too)
    from app.connect import power
    assert ytdlp_manager.update(lambda *_: None, below=below) == ytdlp_manager.get_ytdlp_path()
    [(cmd, kw)] = started
    assert cmd[-1] == "-U"
    assert bool(kw["creationflags"] & power.BELOW_NORMAL_PRIORITY_CLASS) is below
