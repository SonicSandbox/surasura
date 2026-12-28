"""Calling Anki Miner (P1.3 row 1.3.5; API.md, the Integration Spec §4.1 and §4.4, 06-edges E7–E14 and W1).

Anki Miner is a separate program, called at arm's length: `AnkiMiner.exe --api <command>`, one JSON verdict on the
last line of stdout, exit 0 whenever a verdict was written (BUSY and SETUP_ERROR included); any other exit is a crash.
Its stdout is a pipe and its stderr goes nowhere (without a stdout handle its verdict is lost); every call has a
timeout and is killed at it; nothing opens a window (CREATE_NO_WINDOW).

- `find(settings)` — where it is: `connect_anki_miner_path`, then its installer's uninstall key (InstallLocation), then
  its default folder (%LOCALAPPDATA%\\Programs\\AnkiMiner). Absent -> None: the mine step is `skipped`, never an error.
- `version`, `profiles`, `settings_export` — read once a Connect run, again after any failure, every 15 min and
  whenever Anki Miner's program or settings files change (`stamp`; LF-mining row 25, amending E10's "read before
  every batch, never cached": PROVISIONAL, Michi's technical rule; `verbs._anki_miner_setup`) — `version` and
  `profiles` kept from one run to the next while they hold (`kept_look_ups`, DSA-CONNECT 2); `check` before every batch, never cached (E9, E10: it updates itself).
- `mine_batch(...)` — one batch, holding Surasura's Anki-write lock (`anki-writer`, E1.4) from start to end: the
  version and `features` read again (or handed in: `known`), the profile chosen (`choose_profile`), the whitelist
  file rewritten (N10, until Z-1), the run file written (`runfile`: from 3.7, one entry a word, its `surface` and
  reading — Z-2), `mine` called, its results read back as Surasura's outcomes (IS §4.4): `made` with the note id,
  `duplicate`, `not_found`, `no_definition`, `media_failed`, `refused`, `not_attempted`, `uncertain`. Each returned
  `line_start` is checked against the one sent: off by more than 0.05 s, the card took another line, and the row says
  so. Then the cards made for names get `surasura::name` (G1.3: Anki Miner's tags belong to an episode, never to one
  word): one `addTags`, still inside the hold; when Anki doesn't take it, the note ids come back as `tag_pending`, a
  step of its own Connect's ledger resumes (`tag_names`; the notes are findable by the job's tag).

Failures are AnkiMinerError with a `kind` the runner (P2.4) acts on: `busy` (its window is open, or another run works:
retry later, E8), `writer-busy` (another Surasura program writes Anki), `reviewing` (you're reviewing: E2), `anki-closed` (E1), `quarantined` (Windows Security blocked it: WinError 225, never retried
silently, W1), `crashed` / `timeout` (the batch is `uncertain`: checked in Anki by the job's tag before any retry,
E11/E14), `unknown-version` (a schema Surasura wasn't built for, E12), `too-old` (a build before 3.5.0, never run), `refused` (a run file it refused), `no-reading` (a book's batch for an
Anki Miner that doesn't name `reading`, Z-9: never sent), `no-audio` (the same for an audio file and `audio-episodes`, Z-16),
`unreadable` (a video, audio file, subtitle or book it can't read), `setup` (its
setup is incomplete: `check`'s items name what), `absent`.
"""
import contextlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from app.connect import runfile, stopping

API_SCHEMA = 1
QUICK_TIMEOUT = 60.0            # version / profiles / check / settings-export
MINE_TIMEOUT = 3 * 60 * 60.0    # one mine call (sim.py's 3 h; R03:249)
SETUP_TIMEOUT = 60 * 60.0       # one `setup` call (Z-11): a language's dictionaries downloaded and indexed
# What Anki Miner's own `setup` (Z-11) sets right by itself: these of its `check` items (its language pack and its
# recommended dictionaries, frequency and pitch lists). A deck, a note type, a tool are never its (A4M1-2)
SETUP_ITEMS = frozenset(("dictionary", "resources", "language_pack"))
# What Surasura sets itself through Anki Miner's `settings-import` (Z-3, A4M1-2b): these of its `check` items — the
# deck, note type and fields a language's cards go to (`connect.miner_settings`)
SETTINGS_ITEMS = frozenset(("deck", "note_type", "fields"))
# Its `check` items a mine needs (the same nine in every build from 3.5.0 to 3.11.0), and those only its fetch, speech
# and OCR commands use, which its own `ready` leaves out (3.7's yt_dlp and speech_model; 3.11's `_NOT_FOR_MINE` adds ocr
# and video_ocr): `unfinished`
MINE_ITEMS = SETUP_ITEMS | SETTINGS_ITEMS | frozenset(("anki", "ffmpeg", "ffprobe"))
NOT_FOR_MINE = frozenset(("yt_dlp", "speech_model", "ocr", "video_ocr"))
LINE_TOLERANCE = 0.05           # seconds: a returned line_start further off is another line (sim.py, IS:311)
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\{15B09250-AC39-4792-A15A-B73BD8E218A1}_is1"
EXE = "AnkiMiner.exe"
CREATE_NO_WINDOW = 0x08000000
WINERROR_VIRUS = 225            # "Operation did not complete successfully because the file contains a virus"
DEFAULT_PROFILE = "Surasura"    # connect_anki_miner_profile's default (settings_manager)
# A5F4: the settings keys Surasura writes with `settings_import`, in plain words (a refusal never names a key)
KEY_WORDS = {"anki_deck_name": "the deck", "anki_note_type": "the note type", "anki_fields": "the fields",
             "card_type": "the card type", "pitch_category_format": "the pitch format",
             "ankiconnect_url": "Surasura's AnkiConnect address"}
# A5F2: a profile Surasura's setting names that Anki Miner lacks (`choose_profile`): what to do, never "make it in
# Anki Miner"
PROFILE_MADE = "Surasura makes it for you: Settings → Tools → Finish its setup…"
PROFILE_UPDATE = ("Choose a profile Anki Miner has in Surasura's settings, or update Anki Miner from Surasura so "
                  "Surasura can make it.")
PROGRESS = "progress.json"      # a run's progress, in its folder (API.md; written at most every 0.25 s)
HEARTBEAT = "heartbeat"         # A5F1: touched by Surasura each poll of its setup, beside Anki Miner's progress file
# *Finish its setup*'s folder under local data (`services.anki_miner_setup`): the settings file and Anki Miner's
# `--progress` file while it runs, emptied after. Its folder or progress file moved within SETUP_FRESH_S is a setup
# running (`setting_up`, A2-6); one a Surasura that quit mid-setup left goes stale once Anki Miner is done.
SETUP_STAGING = "anki-miner-setup"
SETUP_FRESH_S = 600
POLL_S = 1.0                    # how often a mine call's progress is read while it runs (laptop round 5 #23)
# The read-only verbs (row 56): one still under way at a job's *Stop* is ended (`stopping.wait`), the job stopped
# before its step. Never `mine`, nor any verb that may write: Anki Miner's run is cancelled through its cancel file.
LOOK_UPS = frozenset(("version", "profiles", "check", "settings-export"))
# Each of a mine run's five stages (parsing, filtering, media, definitions, cards), as a share of its time: the
# episode's percent (`percent`). Measured on DevTest, two episodes of 50 words (fresh media): media 51–63 %, cards
# 30–43 %, the rest a few % (laptop round 5, 2026-10-22).
STAGE_SHARES = (0.05, 0.01, 0.57, 0.01, 0.36)
# #BS0A1K (Sonic: "Taking forever to stop"): Anki Miner reads its cancel file between its steps, never inside one — a
# book's whole parse (stage 1) ran 11 min past the press. It writes to Anki (the notes and their media) only in its
# fifth stage, *Creating Anki cards*, announced in its progress file before the first write (3.11.0 ProgressFile
# `on_stage`: written at once), and it looks at the cancel right before that stage. So a Stop it hasn't acted on this
# long after its cancel file, its progress still before that stage, ends the program: nothing of it reached Anki.
# Read in 3.11.0's source (an earlier one's progress may not say so first: it is waited for, as before)
CARDS_STAGE = 5
STOP_GRACE_S = 1.5
ENDS_FROM = (3, 11, 0)
# OPEN 40 (Sonic, 2026-11-21): a review in Anki ends a running batch at Anki Miner's next card — every card it writes
# redraws the card you review back to its question side (Haya-LD2's review bench: 46 re-shows in 12 cards), and its
# clip cuts slow each card. E2 holds a new batch while you review; this ends the one already running. The review is
# looked at (AnkiConnect's guiReviewActive, a call on Anki's own thread) at most once this many seconds.
PAUSE_LOOK_S = 2.0

# Anki Miner's `features` names (Z-4; 3.7.0 `cli/api/contract.py` FEATURES), and the ask each answers. A name not
# here is a later addition: ignored until Surasura knows it.
FEATURES = {"named-words-whitelisted": "Z-1", runfile.WORD_FROM_LINE: "Z-2", "settings-import": "Z-3",
            runfile.SENTENCE_RULES_OFF: "Z-4", runfile.BOLD_TARGET: "Z-5", "filter-names": "Z-6",
            runfile.DRY_RUN: "Z-7", "fetch": "Z-8", "render": "Z-10", "media": "Z-10", "setup": "Z-11",
            "script-fold": "Z-12", "beside-window": "Z-13", runfile.READING: "Z-9", runfile.AUDIO: "Z-16",
            "sync": "Z-17", "transcribe": "Z-18", "setup-speech-ocr": "Z-22"}
# Round 2's Z-9 (books and text in `mine`, 2026-10-28: Sonic, a must for 3.0): an episode naming `reading_file`. In
# FEATURES: `mines("books")` is True with an Anki Miner whose `version` names it, False with any other (alpha 4 M1)
READING = runfile.READING
# Round 2's Z-16 (an episode naming `audio_file`, Anki Miner 3.11; Sonic 2026-11-02: "audiobook mining must work for
# this release"): in FEATURES, so `mines("audio")` is True with an Anki Miner whose `version` names it, as books are
AUDIO = runfile.AUDIO
# What Connect sets aside until Anki Miner mines it (`library.waits_for`'s kinds) -> the Z-ask that opens it
WAITS = {"books": "Z-9", "audio": "Z-16", "manga": "Z-14"}    # manga: M3 (Sonic's), not in FEATURES yet: it waits
# Michi-AB Stage B (round 2's Z-17 `sync`, Z-22 `setup --speech-model`, Z-18 `transcribe`; Anki Miner 3.11): a book
# lined up with its audiobook (`connect.lineup`) needs audio episodes, `sync` and the speech model's setup; the
# spot-check of an audiobook's own subtitles needs audio episodes, `media` (Z-10) and `transcribe`
LINE_UP = frozenset(("Z-16", "Z-17", "Z-22"))
SPOT_CHECK = frozenset(("Z-16", "Z-10", "Z-18", "Z-22"))
# Its speech models (3.11 `config.py`'s `asr_model`), and the one Surasura installs (AB-Q1, Sonic 2026-11-02: `small`
# — 0.5 GB, about 20–30 min an audio hour on a CPU, as good as large-v3 on 杜子春): one it has already is used as it is
SPEECH_MODELS = ("small", "large-v3")
SPEECH_MODEL = "small"
SPEECH_TIMEOUT = 3 * 60 * 60.0  # one `setup --speech-model` (0.5 GB, and on an NVIDIA PC a 1.8 GB graphics pack)

# A verdict's error code -> the kind Surasura acts on
KINDS = {"BUSY": "busy", "ANKI_UNREACHABLE": "anki-closed", "SETUP_ERROR": "setup", "PROFILE_UNREADABLE": "setup",
         "BAD_RUN_FILE": "refused", "BAD_ARGUMENTS": "refused", "SUBTITLE_UNREADABLE": "unreadable",
         "VIDEO_UNREADABLE": "unreadable", "SOURCE_UNREADABLE": "unreadable", "AUDIO_UNREADABLE": "unreadable",
         "MINING_FAILED": "failed", "CANCELLED": "cancelled", "INTERNAL": "crashed"}

# The outcome of each status (IS §4.4)
OUTCOMES = {"created": "made", "duplicate": "duplicate", "not_found": "not_found", "no_definition": "no_definition",
            "media_failed": "media_failed", "refused": "refused", "not_attempted": "not_attempted",
            "uncertain": "uncertain", "ready": "ready"}       # ready: a dry run would make it (Z-7)
# A run that stopped with one of these and wrote no result never reached Anki: refused, never uncertain
BEFORE_ANKI = frozenset(("VIDEO_UNREADABLE", "SUBTITLE_UNREADABLE", "SOURCE_UNREADABLE", "AUDIO_UNREADABLE",
                         "ANKI_UNREACHABLE", "SETUP_ERROR", "PROFILE_UNREADABLE", "BAD_RUN_FILE", "CANCELLED"))
# When a word went as two entries (its card front, and Surasura's Word), the better outcome is the word's
_BEST = ("made", "ready", "duplicate", "uncertain", "media_failed", "refused", "no_definition", "not_attempted",
         "not_found")


class AnkiMinerError(Exception):
    """A call that gave no usable verdict, or a verdict refusing the work: `kind` (above), `message` (plain words or
    Anki Miner's own), `code` (Anki Miner's error code, when it gave one)."""

    def __init__(self, kind, message, code=None, verdict=None):
        super().__init__(message)
        self.kind, self.message, self.code, self.verdict = kind, message, code, verdict


# --------------------------------------------------------------------------- #
# Finding it
# --------------------------------------------------------------------------- #
def _registry_location():
    """InstallLocation from Anki Miner's per-user uninstall key (its Inno installer is per-user only), or None."""
    if sys.platform != "win32":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
            return winreg.QueryValueEx(key, "InstallLocation")[0] or None
    except OSError:
        return None


MIN_VERSION = (3, 5, 0)        # the first release with `--api` (IS §4.1)


def version_tuple(text):
    """"3.7.0" -> (3, 7, 0), padded to three parts ("3.5" -> (3, 5, 0)); None when it isn't a dotted version."""
    parts = []
    for piece in str(text or "").strip().lstrip("vV").split("."):
        digits = ""
        for ch in piece:
            if not ch.isdigit():
                break
            digits += ch
        if not digits:
            break
        parts.append(int(digits))
    return tuple((parts + [0, 0, 0])[:max(3, len(parts))]) if parts else None


def too_old(text):
    found = version_tuple(text)
    return found is not None and found < MIN_VERSION


def too_old_install(path):
    """The installer's version when the program at `path` is the one its installer put in place (InstallLocation)
    and it is older than 3.5.0, else None. Such a build has no `--api`: run with it, it opens its window."""
    folder = _registry_location()
    if not folder or not path:
        return None
    try:
        same = os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(os.path.join(folder, EXE)))
    except (TypeError, ValueError):
        return None
    installed = installed_version() if same else None
    return installed if installed and too_old(installed) else None


def installed_version():
    """DisplayVersion from Anki Miner's per-user uninstall key ("3.7.0"), or None (not installed by its installer, off
    Windows, under a test root). Read before Anki Miner is first run (P2.3's setup checks): a build older than 3.5.0
    has no `--api`, and running it opens its window."""
    if sys.platform != "win32" or os.environ.get("SURASURA_TEST_ROOT"):
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
            value = winreg.QueryValueEx(key, "DisplayVersion")[0]
    except OSError:
        return None
    return str(value).strip() or None


def _default_location():
    base = os.environ.get("LOCALAPPDATA")
    return os.path.join(base, "Programs", "AnkiMiner") if base and sys.platform == "win32" else None


def home():
    """Anki Miner's home as the Anki Miner Connect starts reads it (3.9 `config/paths.py`): ANKI_MINER_HOME in this
    process's environment (the child inherits it), else ~/.anki_miner. Its gui_config.json holds the active profile
    and the field mapping, `profiles/<id>.json` the named profiles — what `--api` reads."""
    from pathlib import Path
    return os.environ.get("ANKI_MINER_HOME") or str(Path.home() / ".anki_miner")


def stamp(path):
    """What Anki Miner's look-ups read, as a change signal (S19: update only what changed; LF-mining R2-7, IK-r2-3):
    (mtime_ns, size) of its program `path`, its gui_config.json (written whole on every save), its profiles folder
    and each file in it. A file that isn't there stamps as absent; one that can't be read -> None (a change)."""
    def one(p):
        try:
            st = os.stat(p)
        except FileNotFoundError:
            return None
        return st.st_mtime_ns, st.st_size
    try:
        folder = os.path.join(home(), "profiles")
        try:
            names = sorted(e.name for e in os.scandir(folder) if e.is_file())
        except FileNotFoundError:
            names = []
        return (one(path), one(os.path.join(home(), "gui_config.json")), one(folder),
                tuple((n, one(os.path.join(folder, n))) for n in names))
    except OSError:
        return None


# DSA-CONNECT 2: Anki Miner's `version` and `profiles` answers kept from one Connect run to the next, beside the run's
# own set (`verbs._anki_miner_setup`, row 25), so a run's first pick starts Anki Miner once (its `settings-export`)
# where it started it three times (~1.2 s each). Each answer is a function of what `stamp` watches (3.13's
# `cli/api/commands.py`: the program; the profiles folder and gui_config.json): kept while the program, its home, the
# installer's version and the stamp are the same; dropped by Surasura's own writes to Anki Miner (`DROPS`: *Finish its
# setup*'s `settings-import` and `setup`) and by any failure (`verbs.drop_anki_miner_held`). Never the export: it may
# hold a key (clips: never kept on disk).
LOOK_UPS_KEPT = "anki-miner-look-ups.json"
DROPS = frozenset(("settings-import", "setup"))


def _kept_path(name=LOOK_UPS_KEPT):
    from app.path_utils import get_local_data_path
    return os.path.join(get_local_data_path(), "connect", name)


def _kept_key(path, now):
    """What the kept answers hold for, as JSON reads it back (its tuples lists)."""
    return json.loads(json.dumps({"program": os.path.normcase(os.path.abspath(path)),
                                  "home": os.path.normcase(os.path.abspath(home())),
                                  "installed": installed_version(), "stamp": now}))


def kept_look_ups(path, now):
    """(the `version` answer, the `profiles` list) kept for the Anki Miner at `path` whose files stamp `now`, or None
    (none kept, another program or home, an update, a file changed, unreadable)."""
    if now is None or not path:
        return None
    try:
        with open(_kept_path(), encoding="utf-8") as f:
            kept = json.load(f)
        if not isinstance(kept, dict) or kept.get("key") != _kept_key(path, now):
            return None
    except (OSError, ValueError, TypeError, RuntimeError):
        return None                     # (none kept, unreadable; a test with no root keeps none)
    info, listed = kept.get("version"), kept.get("profiles")
    return (info, listed) if isinstance(info, dict) and isinstance(listed, list) else None


def keep_look_ups(path, now, info, listed):
    """Keep `info` (a `version` answer) and `listed` (`profiles`), read while the files stamped `now`. Atomically
    (temp + replace); a failure costs only the next run's look-ups. Never raises."""
    if now is None or not path:
        return
    _write_kept(LOOK_UPS_KEPT, lambda: {"key": _kept_key(path, now), "version": info, "profiles": listed})


def look_ups(path, now=None, *, keep, wants=None):
    """AM-START: (the `version` answer, the `profiles` list) of the Anki Miner at `path` for the track and no-subtitle
    looks (`tracks._miner`, `no_subs.can_make`) — the kept pair while what they answer for is as it was
    (`kept_look_ups`; `now`: its files' `stamp`, taken before any read), else read and, with `keep`, kept for the next
    reader (`keeps_look_ups`: never while Connect is off). `wants(info)` False: this Anki Miner can't do what the caller
    asks, so `profiles` isn't asked (None) and nothing is kept. Raises as `version` and `profiles` do (nothing kept)."""
    now = stamp(path) if now is None else now
    kept = kept_look_ups(path, now)
    if kept is not None:
        return kept
    info = version(path)
    if wants is not None and not wants(info):
        return info, None
    listed = profiles(path)
    if keep:
        keep_look_ups(path, now, info, listed)
    return info, listed


def keeps_look_ups(settings):
    """May a reader with no run of its own keep the pair (`look_ups`)? Only while Connect is switched on: with it off
    nothing of Connect's is written (`setup.checks`' rule, 2.5's); the kept pair is still read."""
    return bool((settings or {}).get("connect_enabled"))


def _write_kept(name, made):
    """`made()` written as the kept file `name`, atomically (temp + replace). Never raises."""
    try:
        target = _kept_path(name)
    except RuntimeError:
        return                          # (a test with no root keeps none)
    temp = f"{target}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(made(), f, ensure_ascii=False)
        os.replace(temp, target)
    except (OSError, TypeError, ValueError):
        try:
            os.remove(temp)
        except OSError:
            pass


def drop_look_ups():
    """The kept answers gone — the look-ups and `speech_ready`'s kept no alike: the next run's first pick reads Anki
    Miner again, and its speech check asks `check` again. Never raises."""
    for name in (LOOK_UPS_KEPT, NO_SPEECH_KEPT):
        try:
            os.remove(_kept_path(name))
        except (OSError, RuntimeError):
            pass                        # (none kept; a test with no root never kept one)


# DSA-CONNECT 4: `speech_ready`'s no kept from one Connect run to the next (it asked `check`, and imported a model,
# at every run: ~1.2 s a start). What `check` reads for its `speech_model` item (3.13's `readiness.speech_problem`) is
# the profile's settings (`asr_model`, `asr_device`, its language: the files `stamp` watches), the program, and its
# home's speech folders — `asr_models` (the models, `ggml/` beside them) and `asr_pack` (the engine) — so the no is
# kept while all are as they were: `_kept_key`'s program, home, installer's version and stamp, and `speech_folders`'
# entries two levels down with their stamps (a model installed in Anki Miner's own window shows there). Dropped with
# the kept look-ups by Surasura's own writes (`DROPS`) and every failure. Never a yes (asked again each run) and never
# a no only a busy Anki Miner gave (Michi-T1).
NO_SPEECH_KEPT = "anki-miner-no-speech.json"
SPEECH_FOLDERS = ("asr_models", "asr_pack")
NO_SPEECH_KEEP = 8                      # (language, profile) answers kept at most


def speech_folders():
    """Anki Miner's speech folders (`SPEECH_FOLDERS`, in its home) as a change signal: each entry's (name, mtime_ns,
    size), and the same for the entries of each folder inside them; a folder not there -> (); unreadable -> None.
    Two levels, a few dozen entries: a model or the engine is put in place whole (its folder, or a file in `ggml/`)."""
    def listing(folder, depth):
        try:
            with os.scandir(folder) as found:
                entries = sorted(found, key=lambda e: e.name)
        except FileNotFoundError:
            return ()
        out = []
        for e in entries:
            st = os.stat(e.path, follow_symlinks=False)  # (never DirEntry.stat: on Windows it is the folder index's
            #   copy, updated late — a file just written in a folder inside reads its old time and size there)
            inner = listing(e.path, depth - 1) if depth > 1 and e.is_dir(follow_symlinks=False) else None
            out.append((e.name, st.st_mtime_ns, st.st_size, inner))
        return tuple(out)
    try:
        return tuple((name, listing(os.path.join(home(), name), 2)) for name in SPEECH_FOLDERS)
    except OSError:
        return None


def _no_speech_key(path, now, folders):
    return dict(_kept_key(path, now), speech=json.loads(json.dumps(folders)))


def _kept_no_speech(path, now, folders):
    """The kept nos' [language, profile] entries while they hold for the Anki Miner at `path` whose files stamp `now`
    and whose speech folders read `folders`, else []."""
    if now is None or folders is None or not path:
        return []
    try:
        with open(_kept_path(NO_SPEECH_KEPT), encoding="utf-8") as f:
            kept = json.load(f)
        if not isinstance(kept, dict) or not isinstance(kept.get("no"), list) or                 kept.get("key") != _no_speech_key(path, now, folders):
            return []
        return kept["no"]
    except (OSError, ValueError, TypeError, RuntimeError):
        return []                       # (none kept, unreadable; a test with no root keeps none)


def kept_no_speech(path, language, profile):
    """True when `speech_ready` said no for `language` under `profile` in an earlier run and nothing `check` reads for
    it has changed since (the program, its settings files, its speech folders). Never raises."""
    try:
        return [language, profile] in _kept_no_speech(path, stamp(path), speech_folders())
    except (OSError, ValueError, TypeError, RuntimeError):
        return False


def _keep_no_speech(path, now, folders, entries):
    if now is None or folders is None or not path:
        return
    _write_kept(NO_SPEECH_KEPT, lambda: {"key": _no_speech_key(path, now, folders), "no": entries[-NO_SPEECH_KEEP:]})


def keep_no_speech(path, language, profile, now, folders, kept=None):
    """Keep `speech_ready`'s no for `language` under `profile`, answered while Anki Miner's files stamped `now` (taken
    before the last `check`) and its speech folders were `folders` (taken before the first); `kept`: the entries
    already kept for that key, when the caller has read them. Never raises."""
    try:
        kept = _kept_no_speech(path, now, folders) if kept is None else kept
        _keep_no_speech(path, now, folders, [e for e in kept if e != [language, profile]] + [[language, profile]])
    except (OSError, ValueError, TypeError, RuntimeError):
        pass


WINDOW_MARKER = "instance.window-"     # Anki Miner's window holds instance.window-<pid>.lock in its home while open


def window_open():
    """True while Anki Miner's own window is open: a marker in its home (`home()`) still held — every window holds one
    for its lifetime, one started past its "already running" warning included (3.11's `gui/app.py`
    `_hold_window_marker`). On Windows a held QLockFile is open with reads shared only, so opening it to write is
    refused while its window lives and allowed once it has gone (a killed window's marker naming a pid Windows gave
    another program reads as closed, never "open" for good) and its pid must still run (a refused open alone is also a
    read-only leftover's); elsewhere the pid in its name must still run. An older
    Anki Miner without markers reads as closed. Never raises (a file read: a worker's)."""
    from app import locks
    try:
        names = [e.name for e in os.scandir(home()) if e.is_file()]
    except OSError:
        return False
    for name in names:
        if not (name.startswith(WINDOW_MARKER) and name.endswith(".lock")):
            continue
        pid = name[len(WINDOW_MARKER):-len(".lock")]
        if not pid.isdigit():
            continue
        if sys.platform != "win32":
            if locks.holder_alive({"pid": int(pid)}) is not None:
                return True
            continue
        try:
            with open(os.path.join(home(), name), "r+b"):
                pass                                    # not held: its window has gone
        except PermissionError:                         # held — or a read-only / refused leftover: its pid says which
            if locks.holder_alive({"pid": int(pid)}) is not None:
                return True
        except OSError:
            continue
    return False


def find(settings):
    """The path of Anki Miner's program, or None when it isn't installed (E7)."""
    chosen = str((settings or {}).get("connect_anki_miner_path") or "").strip()
    if chosen:
        return chosen if os.path.isfile(chosen) else None
    if os.environ.get("SURASURA_TEST_ROOT"):
        return None             # a test (and a child it starts) never finds, let alone runs, a real Anki Miner
    for folder in (_registry_location(), _default_location()):
        if folder and os.path.isfile(os.path.join(folder, EXE)):
            return os.path.join(folder, EXE)
    return None


def _command(path):
    # A .py is run by this Python: the tests' fake Anki Miner (tests/connect/fake_anki_miner.py), a source checkout.
    return [sys.executable, path] if path.lower().endswith(".py") else [path]


# --------------------------------------------------------------------------- #
# One call
# --------------------------------------------------------------------------- #
_job_handle = None      # Windows: one job object for this process's Anki Miner calls, closed (and they ended) with it
# Michi-LP (*While cards are made*'s Quiet since SETTINGS-PASS, `settings_manager.card_pace`): True -> every call
# starts at idle priority
# (`power.popen_idle`; its ffmpeg inherits it). Set only by Connect's run (`runner.Steps`), so the window's look-ups
# never wait behind other work
LOW_PRIORITY = False


def _popen(args, below=False, **kwargs):
    """`subprocess.Popen`, at idle priority while LOW_PRIORITY is on; `below`: below normal (the journey's clips cut
    ahead of a press, `clips.ahead`) unless LOW_PRIORITY's idle already is."""
    from app.connect import power
    if LOW_PRIORITY:
        return power.popen_idle(args, **kwargs)
    if below:
        return power.popen_below_normal(args, **kwargs)
    return subprocess.Popen(args, **kwargs)


def _bind(proc):
    """Windows: Anki Miner (and its ffmpeg children) ends when this process ends, however it ends — a Connect killed
    mid-batch never leaves an Anki Miner adding cards with no one holding Anki's write lock (adversary P2.4-A #4).
    Standard library `ctypes`; anything that fails leaves the call as it was."""
    global _job_handle
    if sys.platform != "win32":
        return
    try:
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        if _job_handle is None:
            class _Basic(ctypes.Structure):
                _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                            ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                            ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                            ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                            ("SchedulingClass", wintypes.DWORD)]

            class _Extended(ctypes.Structure):
                _fields_ = [("BasicLimitInformation", _Basic), ("IoInfo", ctypes.c_uint64 * 6),
                            ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                            ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]
            kernel32.CreateJobObjectW.restype = wintypes.HANDLE
            handle = kernel32.CreateJobObjectW(None, None)
            if not handle:
                return
            info = _Extended()
            info.BasicLimitInformation.LimitFlags = 0x2000          # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            if not kernel32.SetInformationJobObject(wintypes.HANDLE(handle), 9, ctypes.byref(info),
                                                    ctypes.sizeof(info)):    # 9: JobObjectExtendedLimitInformation
                kernel32.CloseHandle(wintypes.HANDLE(handle))
                return
            _job_handle = handle
        kernel32.AssignProcessToJobObject(wintypes.HANDLE(_job_handle), wintypes.HANDLE(int(proc._handle)))
    except Exception:
        pass


def _stop(proc):
    """Stop a call past its timeout with every process it started (Anki Miner's ffmpeg children too): Connect's one
    process-ender (`stopping.end`; row 56)."""
    stopping.end(proc)


def _communicate(proc, timeout, on_poll=None, look_up=False):
    """`proc`'s stdout once it ends, waiting at most `timeout` s (TimeoutExpired past it): `stopping.wait` in slices of
    POLL_S — `on_poll()` each (a mine call's progress, laptop round 5 #23; its failure never stops the wait), and for a
    look-up the job's *Stop* asked (row 56)."""
    return stopping.wait(proc, timeout, on_poll, _stop, look_up=look_up, every=POLL_S)[0]


# CONNECT-RACE (2026-11-25, E-HIST 2's Best smokes): Anki Miner's `settings-import` rewrites a profile's file (3.13
# `ProfileStore.write_profile`: a temp file replaced in) under its run lock, but `check`, `settings-export`, `media`,
# `render` … read that file with no lock — on Windows a read beside the replace fails (Errno 13: PROFILE_UNREADABLE),
# and a `mine` beside the write answers BUSY. The speech check beside the mining (`speech_ready`) met the mine's own
# calls that way: the episode waited with no cards.
WRITES = frozenset(("settings-import",))     # the one command that writes a profile (3.13 `cli/api/settings_write`)
RUN_LOCKED = frozenset(("mine", "setup"))     # under Anki Miner's own run lock: a write beside one is BUSY there
WRITE_BUSY = "Anki Miner is working on another of Surasura's calls. Try again once it has finished."


class _Calls:
    """This process's calls of each Anki Miner (by program path), so a settings write runs alone on its program: it
    waits for the calls under way to end (each ends within its own timeout; the job's *Stop* ends the wait), and calls
    asked meanwhile wait for it; a write that meets a mine, a setup or a call `start` left running (hours) is `busy` at
    once, nothing started — Anki Miner would refuse it, or it would wait for hours. Reads run side by side as before."""

    def __init__(self):
        self._cond = threading.Condition()
        self._of = {}           # key -> {"reads": n under way, "long": n of them RUN_LOCKED, "writing": bool,
        #                                 "wanted": writes waiting, "held": calls waiting (`waiting`)}
        self._started = {}      # key -> [Popen]: `start`'s calls, under way while their program runs
        self._here = threading.local()      # .keys: {key: calls this thread has under way} — it never waits on itself

    @staticmethod
    def _key(path):
        return os.path.normcase(os.path.abspath(path))

    def _state(self, key):
        return self._of.setdefault(key, {"reads": 0, "long": 0, "writing": False, "wanted": 0, "held": 0})

    def _running_long(self, key, state):
        procs = [p for p in self._started.get(key, ()) if p.poll() is None]
        self._started[key] = procs
        return bool(state["long"] or procs)

    def _wait(self, key, state, blocked, write):
        """Wait (the condition held) while `blocked()`; a write meeting a long call -> `busy`; a Stop -> Stopped."""
        state["held"] += 1
        try:
            while True:
                if write and self._running_long(key, state):   # (looked at again as it goes in, not only while held)
                    raise AnkiMinerError("busy", WRITE_BUSY, code="BUSY")
                if not blocked():
                    return
                if stopping.pressed():
                    raise stopping.Stopped()
                self._cond.wait(POLL_S)
        finally:
            state["held"] -= 1

    @contextlib.contextmanager
    def one(self, path, command, started=()):
        """One call of `command` on `path`'s Anki Miner, as the class says; `started` (`starting`'s): the programs it
        started, under way from the moment its own slot ends — in the same hold, so no write slips in between."""
        key, write = self._key(path), command in WRITES
        mine = self._here.__dict__.setdefault("keys", {})
        with self._cond:
            state = self._state(key)
            if write:
                if self._running_long(key, state) or mine.get(key):     # (its own call under way: never a wait on it)
                    raise AnkiMinerError("busy", WRITE_BUSY, code="BUSY")
                state["wanted"] += 1
                try:
                    self._wait(key, state, lambda: state["writing"] or state["reads"], True)
                finally:
                    state["wanted"] -= 1
                    self._cond.notify_all()
                state["writing"] = True
            else:
                if not mine.get(key):       # a call made inside its own call never waits behind a write wanted
                    self._wait(key, state, lambda: state["writing"] or state["wanted"], False)
                state["reads"] += 1
                state["long"] += command in RUN_LOCKED
        mine[key] = mine.get(key, 0) + 1
        try:
            yield
        finally:
            mine[key] -= 1
            with self._cond:
                if write:
                    state["writing"] = False
                else:
                    state["reads"] -= 1
                    state["long"] -= command in RUN_LOCKED
                if started:
                    self._running_long(key, state)      # (the ended ones dropped as these go in)
                    self._started[key].extend(started)
                self._cond.notify_all()

    @contextlib.contextmanager
    def starting(self, path, command):
        """`start`'s call: it waits for a write as any call does, and is under way after while its program runs."""
        started = []
        with self.one(path, command, started):
            yield started.append

    def waiting(self, path):
        """How many calls wait on `path`'s Anki Miner now (the tests' event: never a sleep)."""
        with self._cond:
            return self._of.get(self._key(path), {}).get("held", 0)


_CALLS = _Calls()
_CARD = threading.local()


@contextlib.contextmanager
def card_session():
    """One active Connect pass, never the idle wait, the window or a parallel look-up thread."""
    previous = getattr(_CARD, "session", None)
    _CARD.session = session = _CardSession()
    try:
        yield
    finally:
        _CARD.session = previous
        session.close()


def card_program(path, info):
    """Remember a capable Miner only on this thread and only until the active pass ends."""
    session = getattr(_CARD, "session", None)
    if session is not None and not session.failed:
        features = info.get("features") or ()
        if session.path != path or "card-session" not in features:
            retire_worker()
        session.path = path if "card-session" in features else None


def retire_worker():
    """Release the installer mutex before other work. Never interrupt a running command."""
    session = getattr(_CARD, "session", None)
    if session is not None and not session.busy:
        session.close()


class _Reply:
    """One request, one line back. Give stopping.wait its usual interruptible communicate()."""

    def __init__(self, proc, args):
        self.proc = proc
        self.line = None
        self.ready = threading.Event()
        self.request = (json.dumps(args, ensure_ascii=True) + "\n").encode("ascii")
        threading.Thread(target=self._exchange, daemon=True, name="miner-reply").start()

    def _exchange(self):
        try:
            self.proc.stdin.write(self.request)
            self.proc.stdin.flush()
            self.line = self.proc.stdout.readline()
        except (OSError, ValueError):
            pass                   # a lost pipe is a crash, even if the write reached Anki
        finally:
            self.ready.set()

    def communicate(self, timeout):
        if not self.ready.wait(timeout):
            raise subprocess.TimeoutExpired(self.proc.args, timeout)
        return self.line, None


class _CardSession:
    """A capable Miner can handle consecutive commands on pipes. The caller still owns each lock and check."""
    path = proc = key = None
    busy = failed = False

    def close(self):
        proc, self.proc = self.proc, None
        if proc is not None:
            try:
                proc.stdin.close()             # EOF ends the worker after its last verdict
                proc.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                stopping.end(proc, collect=False)
            proc.stdout.close()

    def disable(self):
        self.failed = True
        self.path = None
        self.close()

    def abort(self, reply):
        proc, self.proc = self.proc, None
        if proc is None:
            return
        stopping.end(proc, collect=False)

        def close_pipes():
            for stream in (proc.stdin, proc.stdout, proc.stderr):
                if stream is not None:
                    with contextlib.suppress(OSError):
                        stream.close()

        if reply.ready.wait(timeout=1):
            close_pipes()
        else:
            # A blocked reader may hold a buffered stream lock. Never make Stop wait for it.
            threading.Thread(target=close_pipes, daemon=True, name="miner-close").start()

    def call(self, path, args, timeout, on_poll, look_up):
        key = (path, home(), stamp(path), LOW_PRIORITY)
        if self.proc is not None and (self.key != key or key[2] is None or self.proc.poll() is not None):
            self.close()
        if self.proc is None:
            flags = CREATE_NO_WINDOW if sys.platform == "win32" else 0
            try:
                self.proc = _popen(_command(path) + ["--api", "session"], stdin=subprocess.PIPE,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=flags)
                _bind(self.proc)
            except OSError:
                self.disable()
                raise
            self.key = key
        self.busy = True
        try:
            reply = _Reply(self.proc, args)
            try:
                line, _ = stopping.wait(reply, timeout, on_poll, self.abort, look_up=look_up, every=POLL_S)
                if not line or not line.endswith(b"\n"):
                    raise AnkiMinerError("crashed", "Anki Miner stopped before completing its answer.")
                verdict = _verdict(0, line)
                if verdict.get("command") != args[0]:
                    raise AnkiMinerError("crashed", "Anki Miner answered a different command.")
                return verdict
            except subprocess.TimeoutExpired:
                self.abort(reply)
                raise AnkiMinerError("timeout", f"Anki Miner didn't answer within {int(timeout)} s, so it was stopped.") \
                    from None
            except BaseException:
                self.abort(reply)              # never resend a mine after losing its answer
                raise
        finally:
            self.busy = False


def api(path, args, timeout=QUICK_TIMEOUT, on_poll=None, bind=True, look_up=None, env=None, below=False,
        keeps=False):
    """Run `<path> --api <args…>` and return its verdict (a dict). Raises AnkiMinerError for a call with no verdict
    (absent, quarantined, crashed, timeout, unknown-version); a verdict with `ok: false` is returned as it is.
    `on_poll`: called every POLL_S while the call runs. A look-up (LOOK_UPS) still under way at the job's *Stop* is
    ended and raises `stopping.Stopped` (row 56: never an AnkiMinerError — nothing of it is kept). `bind` False: the
    call is never ended with this process (`_bind`) — Anki Miner's own `setup`, under its own run lock, finishes
    whenever Surasura quits (review A2-4). `look_up` True: ended at the job's *Stop* as a look-up is (Stage B's
    spot-check: `media` and `transcribe` write only their own run folder). `env`: the program's environment (Michi-YT:
    `fetch` with the YouTube downloader's yt-dlp on its PATH), else this process's. `below`: started below normal
    priority (`_popen`). A settings write runs alone on its program (`_Calls`, CONNECT-RACE): a call may first wait
    for one, and a write for the calls under way — or it is `busy` at once beside a mine, a setup or a started call.
    `keeps` (DSA-CONNECT 4: `settings_import`'s, for an `asr_model` alone on an existing profile, which changes no
    `version` or `profiles` answer and no kept no — `speech_ready` tries every model whichever the profile holds):
    the kept answers that held just before the write are kept again for the files' stamp after it, inside the write's
    own hold (nothing else writes meanwhile); a write that fails, or whose value Anki Miner refused, drops them as any
    other does."""
    flags = CREATE_NO_WINDOW if sys.platform == "win32" else 0
    if look_up is None:
        look_up = bool(args) and args[0] in LOOK_UPS    # row 56: read before the program starts, never after
    dropping = bool(args) and args[0] in DROPS
    with _CALLS.one(path, args[0] if args else None):
        held = None
        if dropping:
            if keeps:
                now, folders = stamp(path), speech_folders()
                held = (kept_look_ups(path, now), _kept_no_speech(path, now, folders))
            drop_look_ups()             # DSA-CONNECT 2: Anki Miner's settings rewritten: never answered from before
        try:
            session = getattr(_CARD, "session", None)
            if session is not None and not session.busy and session.path == path:
                if not dropping and bind and env is None and not below and args and args[0] in (
                        "profiles", "settings-export", "check", "mine", "render", "media"):
                    try:
                        return session.call(path, args, timeout, on_poll, look_up)
                    except AnkiMinerError as error:
                        # A packaged Miner can advertise sessions but lose its redirected pipes.
                        # A later preflight must not enable the broken transport again in this pass.
                        session.disable()
                        if error.kind not in ("crashed", "unknown-version") or args[0] not in (
                                "check", "profiles", "settings-export"):
                            raise  # never replay a mine or retry a timeout
                        # Retry this lookup once using the ordinary command below.
            retire_worker()
            proc = _popen(_command(path) + ["--api", *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, creationflags=flags, env=env, below=below)
            if bind:
                _bind(proc)
        except FileNotFoundError:
            raise AnkiMinerError("absent", "Anki Miner isn't installed where Surasura looked.") from None
        except OSError as e:
            if getattr(e, "winerror", None) == WINERROR_VIRUS:
                raise AnkiMinerError("quarantined", "Windows Security blocked Anki Miner. Check Windows Security → "
                                     "Protection history, then allow it if you trust it.") from None
            raise AnkiMinerError("crashed", f"Anki Miner couldn't be started: {e}") from None
        try:
            stdout = _communicate(proc, timeout, on_poll, look_up=look_up)
        except subprocess.TimeoutExpired:
            _stop(proc)
            raise AnkiMinerError("timeout", f"Anki Miner didn't answer within {int(timeout)} s, so it was stopped.") \
                from None
        finally:
            if dropping:
                drop_look_ups()         # (again once it ended: a look-up beside it keeps nothing of before)
        verdict = _verdict(proc.returncode, stdout)
        if held is not None and verdict.get("ok") and not (verdict.get("result") or {}).get("invalid_fields"):
            now = stamp(path)           # (the stamp the write left: the next run's)
            if held[0] is not None:
                keep_look_ups(path, now, *held[0])
            if held[1]:
                _keep_no_speech(path, now, folders, held[1])
        return verdict


def _verdict(returncode, stdout):
    """A finished call's verdict from its exit code and its stdout's bytes (`api`, `ended`)."""
    lines = [line for line in (stdout or b"").decode("ascii", "replace").splitlines() if line.strip()]
    if returncode != 0 or not lines:
        raise AnkiMinerError("crashed", f"Anki Miner stopped without an answer (exit code {returncode}).")
    try:
        verdict = json.loads(lines[-1])
    except ValueError:
        raise AnkiMinerError("crashed", "Anki Miner's answer couldn't be read.") from None
    if not isinstance(verdict, dict) or verdict.get("schema") != API_SCHEMA:
        raise AnkiMinerError("unknown-version", "This Anki Miner isn't one Surasura has been checked with. "
                             "Update Surasura, or wait for an update that knows it.", verdict=verdict)
    return verdict


def start(path, args, out, bind=True, below=False, env=None):
    """A long call left running while Connect goes on (Michi-AB Stage B: `sync`, `setup --speech-model` — hours, never
    a look's wait): `<path> --api <args…>` started with its stdout written to the file `out` (its folder must exist),
    stderr nowhere, no window, and bound to this process (`_bind`: it ends with Connect; Anki Miner keeps each audio
    file it finished, so the next start goes on from there) — `bind` False for Anki Miner's own setup, which finishes
    whenever Connect quits (review B-17). `below`: started below normal priority (`_popen`), as a child of the window
    is (a manga volume's pages, hours of the processor with no graphics card). `env`: what is set for it beside this
    process's own. -> the Popen (`ended` reads its verdict). Raises
    AnkiMinerError `absent` / `quarantined` / `crashed` as `api` does. It waits for a settings write as `api`'s calls
    do, and a write meets it with `busy` while it runs (`_Calls`, CONNECT-RACE)."""
    flags = CREATE_NO_WINDOW if sys.platform == "win32" else 0
    if args and args[0] in DROPS:
        drop_look_ups()                 # DSA-CONNECT 2: its setup (the speech model) may rewrite its settings
    retire_worker()                     # the long call can run for hours
    with _CALLS.starting(path, args[0] if args else None) as under_way:
        try:
            with open(out, "wb") as f:
                proc = _popen(_command(path) + ["--api", *args], stdin=subprocess.DEVNULL, stdout=f,
                              stderr=subprocess.DEVNULL, creationflags=flags, below=below,
                              **({"env": dict(os.environ, **env)} if env else {}))
        except FileNotFoundError:
            raise AnkiMinerError("absent", "Anki Miner isn't installed where Surasura looked.") from None
        except OSError as e:
            if getattr(e, "winerror", None) == WINERROR_VIRUS:
                raise AnkiMinerError("quarantined", "Windows Security blocked Anki Miner. Check Windows Security → "
                                     "Protection history, then allow it if you trust it.") from None
            raise AnkiMinerError("crashed", f"Anki Miner couldn't be started: {e}") from None
        under_way(proc)
    if bind:
        _bind(proc)
    return proc


def ended(proc, out):
    """A started call (`start`) -> None while it runs; once it has ended, its verdict (as `api` returns it). Raises
    AnkiMinerError `crashed` (no verdict: it was killed, or crashed) or `unknown-version`."""
    if proc.poll() is None:
        return None
    try:
        with open(out, "rb") as f:
            stdout = f.read()
    except OSError:
        stdout = b""
    return _verdict(proc.returncode, stdout)


def _result(verdict):
    if not verdict.get("ok"):
        code = verdict.get("error")
        raise AnkiMinerError(KINDS.get(code, "failed"), verdict.get("message") or code or "Anki Miner refused.",
                             code=code, verdict=verdict)
    return verdict.get("result") or {}


def version(path):
    """{"app", "schema", "commands", "features"}: what this Anki Miner is and can do (read once a run: row 25, E10). A
    build its installer says is older than 3.5.0 is never run (it has no `--api`, and would open its window):
    AnkiMinerError `too-old`."""
    old = too_old_install(path)
    if old:
        raise AnkiMinerError("too-old", f"Anki Miner {old} is too old for Surasura: Connect needs 3.5.0 or later.")
    result = _result(api(path, ["version"]))
    if result.get("schema") != API_SCHEMA:
        raise AnkiMinerError("unknown-version", f"Anki Miner {result.get('app')} isn't one Surasura has been "
                             "checked with. Update Surasura, or wait for an update that knows it.")
    result.setdefault("features", [])
    card_program(path, result)
    return result


def is_audio(path):
    """Z-16: is the file an episode is cut from an audio file (`audiobooks.AUDIO_EXTENSIONS`, Anki Miner's own list),
    so it goes as `audio_file`? A video, or no file, is not."""
    from app.audiobooks import AUDIO_EXTENSIONS
    return isinstance(path, str) and path.lower().endswith(AUDIO_EXTENSIONS)


def features(info):
    """The Z-asks this Anki Miner says it answers (from `version`'s `features`)."""
    return {FEATURES[name] for name in info.get("features") or () if name in FEATURES}


def mines(kind, info=None):
    """Can Connect make cards from `kind` (`WAITS`: "books" — books and texts, Z-9; "audio" — audiobooks and podcasts,
    Z-16)? Only once Surasura knows the ask (`FEATURES` maps its name to it) and — given `info`, a `version` answer —
    this Anki Miner names it. Until then such an item waits by itself, never a *No video* (alpha 4 M1 / A4M1-3, Sonic
    2026-10-27: "I honestly don't want to ever have to open anki miner. Ever."); `info` None asks only whether this
    Surasura could."""
    ask = WAITS[kind]
    if ask not in FEATURES.values():
        return False
    return info is None or ask in features(info or {})


_NOW = {}           # `mines_now`'s last read: {"stamp": the setup record's (mtime_ns, size), "info": its Anki Miner}


def mines_now(kind):
    """Can Connect make cards from `kind` now — this Surasura knows its ask and the Anki Miner Connect's setup record
    last found (`setup.read_record`'s `anki_miner`, a `version` answer) names it (`mines`)? No record: no. The one
    answer for Connect's jobs (`runner.Steps.mines`) and the window's rows and *Mine* (`view_rows._mines`); the record
    is read again only once its file changed (a row a book's part: S19). Never raises."""
    if not mines(kind):
        return False                    # this build mines none of it whatever Anki Miner says: no record read
    from app.connect import setup
    try:
        st = os.stat(setup.record_path())
        stamp = (st.st_mtime_ns, st.st_size)
    except (OSError, ValueError):
        stamp = None
    if stamp is None or _NOW.get("stamp") != stamp:
        _NOW.update(stamp=stamp, info=(setup.read_record().get("anki_miner") if stamp is not None else None))
    info = _NOW["info"]
    return mines(kind, info if isinstance(info, dict) else {"features": []})


def can(asks, info):
    """Does this Anki Miner (`info`, a `version` answer) answer every one of `asks` (Z-asks, `LINE_UP`, `SPOT_CHECK`)?"""
    return bool(asks) and set(asks) <= features(info or {})


def can_now(asks):
    """`can` for the Anki Miner Connect's setup record last found (`mines_now`'s record, read as it reads it)."""
    mines_now("audio")                  # the record read again only once its file changed (S19)
    info = _NOW.get("info")
    return can(asks, info if isinstance(info, dict) else {})


def can_set_up(info, items):
    """A4M1-2 / A4M1-2b: can Surasura do some of this Anki Miner's setup itself — one of the `check` items `items`
    names is one its `setup` (Z-11) sets right (`SETUP_ITEMS`), or one its `settings-import` (Z-3) does
    (`SETTINGS_ITEMS`: the deck, note type and fields), and it names that verb? The rest (ffmpeg) stays named (intent
    keeper IK-A2: what Surasura can do never waits for it)."""
    return bool(set(items or ()) & ours(info))


def unfinished(items, ready):
    """The failed `check` items ({name: item}) that keep a mine from starting, given its `ready` (Michi-K,
    PROVISIONAL): none while it says ready; else only those a mine needs (`MINE_ITEMS`), so an item a newer Anki Miner
    adds for another command (main's ocr, video_ocr) is never named as missing nor sent to an update. When none of
    them failed, every other failed item but NOT_FOR_MINE (one a newer build's mine needs), and when only those
    failed, those: what its `ready` stands on is named, never hidden."""
    if ready is True:
        return {}
    failed = {name: item for name, item in items.items() if not item.get("ok")}
    needed = {name: item for name, item in failed.items() if name in MINE_ITEMS}
    return needed or {name: item for name, item in failed.items() if name not in NOT_FOR_MINE} or failed


def ours(info):
    """The `check` items Surasura sets right itself with this Anki Miner (`can_set_up`)."""
    named = features(info or {})
    return (SETUP_ITEMS if "Z-11" in named else frozenset()) | (SETTINGS_ITEMS if "Z-3" in named else frozenset())


def setup_folder():
    """*Finish its setup*'s folder under local data (SETUP_STAGING): Anki Miner's setup progress file and Surasura's
    heartbeat beside it — the one place it is spelled (`setting_up`, the line-up's speech model)."""
    from app.path_utils import get_local_data_path
    return os.path.join(get_local_data_path(), SETUP_STAGING)


def touch_heartbeat():
    """Surasura's heartbeat, touched beside the setup's progress file (`setting_up`): a speech-model download (the
    line-up's, a show's *Make them from the audio*) that writes no progress for minutes still reads as *finishing its
    setup*. Never made when the folder is gone ("a" opens no folder); never raises."""
    path = os.path.join(setup_folder(), HEARTBEAT)
    try:
        with open(path, "a"):
            pass
        os.utime(path)
    except OSError:
        pass


def setting_up():
    """Is Surasura's *Finish its setup* running Anki Miner's setup now (A2-6: a Connect run told BUSY meanwhile names
    the setup, never "Anki Miner is open")? Its folder is there, and it or the progress file Anki Miner writes in it
    moved within SETUP_FRESH_S — or Surasura's heartbeat file, touched every poll while `run_setup` waits (A5F1).
    Never raises."""
    try:
        folder = setup_folder()
        times = [os.stat(folder).st_mtime]
    except Exception:
        return False
    for name in (PROGRESS, HEARTBEAT):
        try:
            times.append(os.stat(os.path.join(folder, name)).st_mtime)
        except OSError:
            pass
    return time.time() - max(times) < SETUP_FRESH_S


def run_setup(path, language, profile, progress_path, on_poll=None):
    """Anki Miner's own `setup` (Z-11) for `language` under `profile` (None: its current settings): its language pack
    and recommended dictionaries downloaded and switched on, as its setup wizard does — Anki Miner's downloads, never
    Surasura's. Its `--progress` file is `progress_path` (its folder must exist). Under Anki Miner's run lock: its
    window open or a run of its own -> AnkiMinerError `busy`; a language that profile never mined -> `refused`. Never
    stopped part-way by Surasura (only a signal stops it cleanly, and a hidden program gets none): not ended when
    Surasura quits (`bind=False`: it finishes by itself), ended only past SETUP_TIMEOUT, an hour (a download that
    stalled; what finished stays installed and the next press resumes the rest). -> its `result`; a setup that
    installed only part -> AnkiMinerError `failed` naming what didn't install (`_not_installed`; Anki Miner's own
    words, an address or a socket's error among them, go to the log)."""
    args = ["setup", "--language", language, "--progress", str(progress_path)] + (["--profile", profile]
                                                                                    if profile else [])
    beat = os.path.join(os.path.dirname(str(progress_path)), HEARTBEAT)

    def poll():
        # A5F1: a heartbeat — a file of Surasura's own beside the progress file, written each poll, so a long download
        # that writes no progress for SETUP_FRESH_S still reads as "finishing its setup" (`setting_up`), never "close
        # Anki Miner"; never the folder itself (review: a handle on it could meet Anki Miner's renames into it), and
        # never made when the folder is gone ("a" opens no folder)
        try:
            with open(beat, "a"):
                pass
            os.utime(beat)
        except OSError:
            pass
        if on_poll is not None:
            on_poll()
    verdict = api(path, args, timeout=SETUP_TIMEOUT, on_poll=poll, bind=False)
    if verdict.get("ok") or verdict.get("error"):
        return _result(verdict)
    result = verdict.get("result") or {}
    pieces = [("its language pack", result.get("language_pack"))] + \
        [(r.get("name") or r.get("id"), r) for r in result.get("resources") or () if isinstance(r, dict)]
    failed = [(str(name), str(r.get("message") or "")) for name, r in pieces
              if isinstance(r, dict) and r.get("status") == "failed"]
    logging.getLogger(__name__).warning("Anki Miner's setup didn't finish: %s", failed or verdict)
    raise AnkiMinerError("failed", _not_installed(failed) if failed else "Anki Miner's setup didn't finish.")


NOT_DOWNLOADED = "{names} couldn't be downloaded: is this computer online?"
NOT_THERE_NOW = "{names} couldn't be downloaded: try again later"
NO_ROOM_FOR = "{names} didn't fit: this computer's disk is full"
NOT_PUT_IN = "{names} couldn't be installed"
NO_SPACE = re.compile(r"no space|not enough space|disk is full|Errno 28|WinError 112", re.I)


def _not_installed(failed):
    """What its setup couldn't install ([(name, Anki Miner's words)]), in plain words: the first two named."""
    names = [name for name, _why in failed]
    named = " and ".join(names) if len(names) < 3 else f"{names[0]} and {len(names) - 1} more"
    why = " ".join(words for _name, words in failed)
    say = NO_ROOM_FOR if NO_SPACE.search(why) else \
        NOT_THERE_NOW if re.search(r"\b[45]\d\d (client|server) error", why, re.I) else \
        NOT_DOWNLOADED if re.search(r"failed to download|download truncated", why, re.I) else NOT_PUT_IN
    return say.format(names=named[:1].upper() + named[1:])


# `speech_ready`'s answers, this Connect run: {(path, language, profile): (True / False, when, the model it set on
# that profile, or None)}
_SPEECH = {}
SPEECH_ITEM = "speech_model"
SPEECH_NO_S = 15 * 60   # a no is asked again after this long (review B-11: never five launches every look)
SPEECH_BUSY_S = 60      # Michi-T1: a no only because Anki Miner was busy (a mine beside the check) is asked sooner


def speech_ready(path, language, profile, folder, export=None, read_with=None):
    """Can this Anki Miner listen in `language` under `profile` now — a speech model it already has, for the profile
    Connect mines with (AB-Q2 (a), Sonic 2026-11-02: one it has is used as it is, never a second download, never
    asked)? `check`'s `speech_model` item; not ok, each of SPEECH_MODELS set on that profile in turn
    (`settings_import`'s `asr_model`: Surasura's own profile only — the window's is refused, never changed) and checked
    again, so a model downloaded for the other size is found. -> True / False. Kept True for this run (a check a look
    costs nothing once it is there); False is asked again (a model installed since is seen). Raises AnkiMinerError
    from `check` (busy, setup …). A no is kept SPEECH_NO_S (cleared once Anki Miner's setup installed one); a no
    because Anki Miner was busy setting the other model (a mine beside a check, Michi-T1) only SPEECH_BUSY_S.
    DSA-CONNECT 4: `export` (the settings export this run read for `profile`, its files' stamp then `read_with`:
    used only while they still stamp so) names the model the profile holds: the first `check` already asked about it, so it is never imported
    again (each import rewrote the profile, which dropped the kept look-ups); its import, for a model the profile
    doesn't hold, keeps them (`settings_import`'s `keeps`). A no is also kept from run to run (`keep_no_speech`)
    while nothing `check` reads for it has changed: the program, its settings files, its speech folders."""
    key = (path, language, profile)
    said = _SPEECH.get(key)
    if said and (said[0] or time.monotonic() - said[1] < SPEECH_NO_S):
        return said[0]
    folders, now = speech_folders(), stamp(path)        # before the first `check`: a model installed meanwhile shows
    kept = _kept_no_speech(path, now, folders)
    if [language, profile] in kept:
        _SPEECH[key] = (False, time.monotonic(), None)
        return False
    settings = export.get("settings") if isinstance(export, dict) and read_with == now else None
    holds = settings.get("asr_model") if isinstance(settings, dict) else None
    asked = {holds} if isinstance(holds, str) else set()    # (the model the profile holds, as the export said)
    ok, set_to, at = _speech_ok(check(path, language, profile)), None, time.monotonic()
    keep = True
    for model in SPEECH_MODELS if not ok and profile else ():
        if model in asked:
            continue                    # (the first `check` asked about the model the profile held)
        try:
            settings_import(path, language, {"asr_model": model}, folder, profile=profile, keeps=True)
        except AnkiMinerError as e:
            if e.kind == "busy":        # asked again soon, not in 15 minutes: the other size may be there
                at -= SPEECH_NO_S - SPEECH_BUSY_S
            keep = e.kind == "refused"  # (the window's profile: as it is; any other failure: never kept)
            break                       # the window's profile, or a busy Anki Miner: as it is
        set_to, kept = model, None
        now = stamp(path)               # (its own write moved it: the last `check` reads what that left)
        ok = _speech_ok(check(path, language, profile))
        if ok:
            break
    _SPEECH[key] = (ok, at, set_to)
    if not ok and keep:
        keep_no_speech(path, language, profile, now, folders, kept)
    return ok


def _speech_ok(answer):
    items = {item.get("name"): item for item in (answer or {}).get("items") or () if isinstance(item, dict)}
    return bool((items.get(SPEECH_ITEM) or {}).get("ok"))


# Michi-YT5 (Sonic 2026-11-15, after Michi-YT4's measurement against a person's captions): the speech models whose
# transcription is clearly better than YouTube's machine captions — large-v3 and its family (turbo measured better
# too); `small` about level with them; `medium` unmeasured (PROVISIONAL: not large); any other name, or none, isn't
def is_large(model):
    name = model.strip().lower() if isinstance(model, str) else ""
    return name == "large-v3" or name.startswith("large-v3-")


def listens_large(path, language, profile, export):
    """Does `profile` listen with a large speech model (`is_large`)? Its `asr_model` as the learner set it, in the
    settings export Connect reads (`settings_export`: 3.12 writes every setting but the machine's own), and — when
    `speech_ready` set another model on it this run, after that export was read — that one too: large only when both
    say so. An export that names no model (unreadable, an older build) -> False: never guessed large."""
    settings = export.get("settings") if isinstance(export, dict) else None
    said = _SPEECH.get((path, language, profile)) or ()
    set_to = said[2] if len(said) > 2 else None
    return is_large(settings.get("asr_model") if isinstance(settings, dict) else None) and \
        (set_to is None or is_large(set_to))


def speech_setup_args(language, profile, progress_path, model=SPEECH_MODEL):
    """The arguments of Anki Miner's own `setup --speech-model` (Z-22; AB-Q2 (b): installed only through it, into its
    own folder, so its window sees the model too): `model` (`small`) for `language` under `profile`, its progress file
    `progress_path` (its folder must exist; a `cancel` file there stops it at the end of the model's download)."""
    return ["setup", "--language", language, "--progress", str(progress_path), "--speech-model", "--model", model] + \
        (["--profile", profile] if profile else [])


def speech_setup_done(verdict):
    """`setup --speech-model`'s verdict -> None when its speech model installed (or was there); else the reason in
    plain words (a refusal, the model's failure — a resource that failed beside it is no matter here)."""
    if not verdict.get("ok") and verdict.get("error"):
        return verdict.get("message") or verdict["error"]
    item = (verdict.get("result") or {}).get(SPEECH_ITEM) or {}
    if item.get("status") in ("installed", "already_installed"):
        return None
    return item.get("message") or "its speech model didn't install"


def settings_import(path, language, values, folder, name=None, profile=None, keeps=False):
    """Anki Miner's own `settings-import` (Z-3, A4M1-2b): `values` (its settings keys: the deck, note type and fields,
    or {} for the language alone) written into the profile `profile` (an id), or into a new profile called `name`, a
    copy of the one its window uses — never that one (Anki Miner refuses it: `refused`). `language` is the profile's
    mining language after, as its window's switch sets it; a language that profile never mined is set up for it.
    The file it reads is written in `folder` (which must exist) and removed after. Under its run lock: its window open
    or a run of its own -> `busy`. Never ended with Surasura (`bind=False`: a settings write is finished, never cut).
    -> its `result` ({"profile", "created", "invalid_fields"}); a value it refused -> AnkiMinerError `refused` naming
    it (the profile keeps its own value for it). `keeps` (`speech_ready`'s): the kept answers re-keyed across the write
    (`api`) — only for `asr_model` alone into an existing profile; any other write drops them."""
    if bool(name) == bool(profile):
        raise ValueError("settings_import takes a new profile's name or an existing profile, one of them")
    os.makedirs(folder, exist_ok=True)
    file = os.path.join(folder, f"settings-{language}.{os.getpid()}.json")
    try:
        with open(file, "w", encoding="utf-8") as f:
            json.dump(values, f, ensure_ascii=False)
        args = ["settings-import", file, "--language", language] + (["--name", name] if name else
                                                                    ["--profile", profile])
        keeps = bool(keeps and profile and isinstance(values, dict) and set(values) == {"asr_model"})
        # (`keeps` passed only when it keeps: a stand-in of `api` written before it still takes every other call)
        result = _result(api(path, args, bind=False, **({"keeps": True} if keeps else {})))
    finally:
        try:
            os.remove(file)
        except OSError:
            pass
    refused = [str(key) for key in result.get("invalid_fields") or ()]
    if refused:
        said = list(dict.fromkeys(KEY_WORDS.get(key, "one of its other settings") for key in refused))
        raise AnkiMinerError("refused", "Anki Miner didn't take " + " or ".join(said) + " from Surasura.",
                             verdict=result)
    return result


def profiles(path):
    return _result(api(path, ["profiles"])).get("profiles") or []


def check(path, language, profile=None, *, mine_only=False):
    """`check`'s {"ready", "items"} for `language` under `profile`."""
    args = ["check", "--language", language] + (["--profile", profile] if profile else [])
    if mine_only:
        args.append("--mine-only")
    return _result(api(path, args))


def settings_export(path, language, out, profile=None, timeout=QUICK_TIMEOUT, *, no_keys=False):
    """The export `--api settings-export` writes, read back and put in place at `out`. Row 56: Anki Miner writes it
    under a temporary name beside `out`, replaced in only once it is whole and read — an export ended mid-write (a
    press, a timeout, a crash) leaves the last whole one at `out`, never half of one, and its part is removed.
    `timeout`: the journey's ▶ waits less (`clips.SETTINGS_TIMEOUT`)."""
    root, ext = os.path.splitext(out)
    part = f"{root}.{os.getpid()}.part{ext}"        # the extension kept: Anki Miner writes the JSON file it is named
    args = ["settings-export", "--language", language, "--out", part] + (["--profile", profile] if profile else [])
    if no_keys:
        args.append("--no-keys")
    try:
        _result(api(path, args, timeout=timeout))
        try:
            with open(part, encoding="utf-8") as f:
                export = json.load(f)
            os.replace(part, out)
        except (OSError, ValueError) as e:
            raise AnkiMinerError("crashed", f"Anki Miner's settings export couldn't be read: {e}") from None
        return export
    finally:
        try:
            os.remove(part)
        except OSError:
            pass                        # replaced in, or never written


def profile_id(listed, name):
    """The id of the profile called `name` (or with that id) among `profiles`' list, or None (E9). Names compare
    ignoring case, as Anki Miner keeps them apart."""
    for entry in listed:
        called = entry.get("name")
        if name == entry.get("id") or (isinstance(called, str) and called.casefold() == name.casefold()):
            return entry.get("id")
    return None


def choose_profile(info, listed, name):
    """The id of the Anki Miner profile Connect mines with — the run file, `check` and the settings export all name
    it, so one batch reads one profile. The one `connect_anki_miner_profile` names when Anki Miner has it. Once every
    named word is whitelisted (Z-1, 3.7) the "Surasura" profile is optional (Sonic, 2026-10-07): with the setting left
    at its default (or empty) and no such profile, the profile `profiles` marks active, your usual one (None only when
    none is marked: Anki Miner then reads its window's settings). A profile you named yourself that Anki Miner doesn't
    have is never swapped for another: AnkiMinerError `needs-you` (E9), as is a missing "Surasura" profile before Z-1
    (its whitelist is how the named words pass the name lists, IS-R3, N10)."""
    found = profile_id(listed, name) if name else None
    if found is not None:
        return found
    if name and name != DEFAULT_PROFILE:
        # A5F2: Surasura makes it (Z-3, *Finish its setup*), never Anki Miner's window; the setup check words it
        # again (`setup.PROFILE_SAY`)
        raise AnkiMinerError("needs-you", f'Anki Miner has no profile called "{name}", the one Surasura\'s Anki Miner '
                             "profile setting names. " + (PROFILE_MADE if "Z-3" in features(info) else PROFILE_UPDATE))
    if "Z-1" in features(info):
        return next((entry.get("id") for entry in listed if entry.get("active")), None)
    raise AnkiMinerError("needs-you", f'Anki Miner has no profile called "{DEFAULT_PROFILE}", which an Anki Miner '
                         "older than 3.7 needs to make Surasura's cards. Update Anki Miner from Surasura (Settings → "
                         "Tools).")


# --------------------------------------------------------------------------- #
# The whitelist file (N10): until Z-1, how the named words pass Anki Miner's name lists
# --------------------------------------------------------------------------- #
def whitelist_path(language):
    from app.path_utils import get_local_data_path
    return os.path.join(get_local_data_path(), "connect", f"whitelist-{language}.txt")


def write_whitelist(language, names):
    """Rewrite `whitelist-<lang>.txt` with this batch's names, one a line, UTF-8 without a BOM, atomically. The
    "Surasura" profile points its whitelist at this file (set up once, P1.5-14)."""
    path = whitelist_path(language)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write("".join(f"{name}\n" for name in dict.fromkeys(names)))
    os.replace(tmp, path)
    return path


# --------------------------------------------------------------------------- #
# A batch
# --------------------------------------------------------------------------- #
def cancel(run_dir, run_id):
    """Ask a running (or queued) episode to stop: Anki Miner polls `<run_dir>/<run_id>/cancel` every 0.2 s."""
    folder = os.path.join(run_dir, run_id)
    os.makedirs(folder, exist_ok=True)
    open(os.path.join(folder, "cancel"), "a").close()


def read_progress(run_dir, run_id):
    """Where a run stands, from its `progress.json` (API.md: `{"stage", "stages", "done", "total"}`, the stages
    parsing, filtering, media, definitions, cards) -> {"stage", "stages", "done", "total"} (ints), or None (none yet,
    or one that can't be read: the next look reads it again)."""
    try:
        # read whole and closed before the parse: the file is held open as briefly as it can be, since on Windows
        # Anki Miner's replace of it is refused while it is open
        with open(os.path.join(run_dir, run_id, PROGRESS), "rb") as f:
            text = f.read()
        data = json.loads(text.decode("utf-8"))
        out = {key: data[key] for key in ("stage", "stages", "done", "total")}
    except (OSError, ValueError, TypeError, KeyError):
        return None
    if not all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in out.values()):
        return None
    return out


def percent(progress):
    """How far a run is, 0–99 (100 is the run's end, never its progress file): its finished stages' shares of the
    run's time plus the share of the one under way that is done (STAGE_SHARES; another number of stages than
    measured: equal shares)."""
    stage, stages, done, total = (progress[k] for k in ("stage", "stages", "done", "total"))
    shares = STAGE_SHARES if stages == len(STAGE_SHARES) else (1.0 / stages,) * stages if stages else ()
    if not shares or stage < 1:
        return 0
    stage = min(stage, len(shares))
    part = sum(shares[:stage - 1]) + shares[stage - 1] * (min(done, total) / total if total else 0.0)
    return max(0, min(99, int(100 * part)))


def result_names(run_dir, run_id):
    """The `result-<n>.json` files a run's folder holds now."""
    try:
        return {name for name in os.listdir(os.path.join(run_dir, run_id))
                if name.startswith("result-") and name.endswith(".json") and name[7:-5].isdigit()}
    except OSError:
        return set()


def read_result(run_dir, run_id, name=None, before=()):
    """A run's result: the file its verdict names, else the newest written since `before` (the names there were
    before the call: an older attempt's result is never taken for this one) — or None. A file that can't be read is
    AnkiMinerError `crashed`: the batch is then checked in Anki by its tag."""
    if name is None:
        fresh = sorted(result_names(run_dir, run_id) - set(before), key=lambda n: int(n[7:-5]))
        if not fresh:
            return None
        name = fresh[-1]
    try:
        with open(os.path.join(run_dir, run_id, os.path.basename(name)), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError) as e:
        raise AnkiMinerError("crashed", f"Anki Miner's result couldn't be read: {e}") from None


def outcomes(words, rows, run_failed=False, features=(), stored=0):
    """Surasura's outcome for each picked word (pick's `words`), from one run's result rows — one row per entry
    (`runfile.entries` under these `features`), in the run file's order: [{word, reading, outcome, note_id, mined_form,
    line_start, returned_start, other_line, from_line, filter, statuses, unit_index, location, media_missing,
    media_unsure}]. MEDIA-EXPECTED: `media_missing`, the media its card came without (Anki Miner 3.14's row: `audio`,
    `picture`; None from an older one: trusted as made); `media_unsure`, the run's result said Anki didn't store
    `stored` files (`media_store_failures`: which cards they were, no row says). A word sent as two
    entries takes the better one. A book's or a text's row (Z-9) has no time: `unit_index` and `location` say where
    its sentence is (`connect.reading.place` puts it on its part). `from_line`: made from its line (Z-2, counted as made); `filter`: why Anki Miner dropped it, where it says
    (Z-6, `duplicate-expression`). No rows at all (the run wrote no result) is `uncertain` when the run failed (it may
    have written to Anki), `not_attempted` otherwise."""
    rows, out, at = list(rows or ()), [], 0
    for word in words:
        names = runfile.entries(word, features)
        mine = rows[at:at + len(names)]
        at += len(names)
        # a row that isn't the entry it stands for (another build's order or count) proves nothing: uncertain
        statuses = [OUTCOMES.get(row.get("status"), "uncertain") if row.get("word") == name else "uncertain"
                    for row, name in zip(mine, names)] or ["uncertain" if run_failed else "not_attempted"]
        outcome = min(statuses, key=_BEST.index)
        row = next((r for r, s in zip(mine, statuses) if s == outcome), {})
        returned = row.get("line_start")
        other = returned is not None and abs(float(returned) - float(word["line_start"])) > LINE_TOLERANCE
        out.append({"word": word["word"], "reading": word["reading"], "outcome": outcome,
                    "note_id": row.get("note_id"), "mined_form": row.get("mined_form"),
                    "line_start": word["line_start"], "returned_start": returned, "other_line": other,
                    "from_line": row.get("from_line") is True, "filter": row.get("filter"),
                    "statuses": {r.get("word"): r.get("status") for r in mine},
                    "unit_index": row.get("unit_index"), "location": row.get("location"),
                    "media_missing": row.get("media_missing"), "media_unsure": bool(stored)})
    return out


def preflight(path, language, profile_name, known=None):
    """Before every batch (E9, E10): what this Anki Miner is (`version`), the id of the profile Connect mines with
    (`choose_profile`), and its `check` for the language. `known`: (version answer, profile id) as this Connect run's
    look-ups read them (LF-mining row 25) — then only `check` is asked, still before every batch. Raises
    AnkiMinerError: `needs-you` when that profile is missing (`choose_profile`), `anki-closed` when Anki isn't
    reachable, `setup` naming what Anki Miner's own setup lacks, `reimport` when that is only the learner's own
    dictionaries after an update (AM-DICT)."""
    if known is not None:
        info, profile = known
    else:
        info = version(path)
        profile = choose_profile(info, profiles(path), profile_name)
    card_program(path, info)
    if "mine-readiness-v1" in (info.get("features") or ()):
        ready = check(path, language, profile, mine_only=True)
    else:
        ready = check(path, language, profile)
    items = {item.get("name"): item for item in ready.get("items") or () if isinstance(item, dict)}
    if items.get("anki") and not items["anki"].get("ok"):
        raise AnkiMinerError("anki-closed", "Anki isn't open (or AnkiConnect isn't installed).")
    if not ready.get("ready"):
        from app import own_dicts
        from app.connect import setup
        failed = unfinished(items, False)
        waiting = own_dicts.to_reimport(failed, language, profile)
        if waiting:                 # AM-DICT: the learner's own dictionaries, once what Surasura sets itself is right
            failed = {name: item for name, item in failed.items() if name not in ("dictionary", "resources")}
            if not failed:
                raise AnkiMinerError("reimport", setup.REIMPORT_NEED, verdict={"waiting": waiting, "profile": profile})
        raise AnkiMinerError("setup", "Anki Miner's setup isn't finished — " + (setup._named(failed)
                                                                               or "it doesn't say what"))
    return info, profile


def tag_names(url, words, outcomes):
    """Add `surasura::name` to the cards made for names (pick marks each `name`): one `addTags`. The caller holds
    `anki-writer`. Returns the note ids tagged; raises anki_connect.AnkiError when Anki refuses or is gone."""
    from app import anki_connect
    ids = [o["note_id"] for w, o in zip(words, outcomes)
           if w.get("name") and o["outcome"] == "made" and o.get("note_id") is not None]
    if ids:
        anki_connect.invoke("addTags", url, notes=ids, tags=runfile.NAME_TAG)
    return ids


def mine_batch(path, language, job, video, subtitle, words, mapping, profile_name, run_dir, url, attempt=1,
               subtitle_offset=0.0, timeout=MINE_TIMEOUT, wait=0.0, expect_profile=None, on_progress=None,
               known=None, should_stop=None, show=None, reading=None, from_audio=False, names=None,
               word_audio=True, workers=None, more=None, should_pause=None, place=None):
    """One batch of one episode, end to end (§ above), holding `anki-writer` (waiting up to `wait` s for another
    writer; still held -> AnkiMinerError `busy`). `words`: pick's; `mapping`: fields.Mapping (from this profile's
    export); `profile_name`: `connect_anki_miner_profile`; `url`: AnkiConnect's address, for the names' tag. Returns
    {"run_file", "run", "result", "outcomes", "app", "features", "tagged", "tag_pending"}; raises AnkiMinerError
    (busy, anki-closed, needs-you, setup, refused, crashed …). `expect_profile`: the profile id the words were
    picked for (P1.3-AM37 #5, the runner's half): another one active now -> AnkiMinerError `profile-changed`, before
    anything is mined (the runner picks again). `on_progress(progress)`: while the mine call runs, each `read_progress`
    of its run that answered (laptop round 5 #23: the row moves while Anki Miner works). `known`: `preflight`'s.
    `should_stop()` (laptop round 8 #47, *Stop*): asked at every poll; True -> the run's cancel file (`cancel`), held at every
    poll from then on and removed once the call is over (Anki Miner 3.10 clears an unconsumed one as it starts):
    Anki Miner ends at its own next check (0.2 s), every note it wrote whole; one it hasn't acted on STOP_GRACE_S
    later while it has written nothing (`before_anki`) is ended, and the wait for another writer ends at the press
    (#BS0A1K). The answer then carries `stopped` (an AnkiMinerError `cancelled` too, its `stopped` set).
    `should_pause()` (OPEN 40: is a review on in Anki?): asked at a poll at most every PAUSE_LOOK_S; True -> the same
    cancel file, Anki Miner ends at its next card, and the answer carries `paused` instead (`cancelled`'s `paused`):
    the batch waits for the review's end, never a Stop — a Stop pressed too wins (`stopped`). `show`
    (laptop round 8 #50, LF4-3): the title of the show the episode belongs to, `place` its (season, episode) in it
    (`library.source`; None: none): every card it makes also carries `runfile.card_tags(show, place)` (TAGS-118:
    first-met + sentence). `reading` (Z-9): the book's or
    the text's file Anki Miner reads (an Anki Miner naming `reading` only): `video` and `subtitle` unused, each word
    named by its sentence. `video` an audio file (`is_audio`, Z-16: an audiobook's, a podcast's): mined as Anki Miner's
    audio episode, the clips cut from it (an Anki Miner naming `audio-episodes` only). `from_audio` (Michi-NS, Q5): the
    episode's subtitle was made from its audio (`no_subs`): every card also carries `runfile.FROM_AUDIO_TAG`, so the
    learner can find and check them. `names` (Michi-YT): [folder, name] the cards' Source carries instead of the video's
    (an online title's fetched video: its transcript's, `online.of`). `word_audio` False (Zh-C: a Chinese run with
    *Word audio from Google* off, `runfile.word_audio_on`): the run's word-audio field is sent unmapped
    (`runfile.config`), so no word goes to Google. `workers` (Michi-LP, `power.clip_cuts`): the clips Anki Miner cuts
    at once in this run (None: the profile's own). `more` (Kantan-SD 6): the other episodes this batch's words are cut
    from — [{"video", "subtitle", "words", "subtitle_offset", "show", "place"}], a Best sentence's — each an episode of the
    same call (Anki Miner starts once and loads its dictionaries once: API.md, `episodes`), its run `<run id>-s<n>`,
    its cards under the same job tag; `outcomes` then holds `words`' and each of `more`'s in turn, `on_progress` is
    told which run works (`run`, of `runs`), a Stop cancels every run, and one whose file can't be read leaves its
    words `not_attempted` with the code in `run_error` while the others are made (the episode's own refused that way
    with cards made elsewhere: `refused`, the error, instead of raising it). A `reading` run (BOOK-CARD) makes the
    sentence card under the audio card (`runfile.config`'s `quiet`); Card sound makes it the audio card again once it
    has sound (AUDIO-FILL)."""
    from app import anki_connect, locks
    try:
        # #BS0A1K: a Stop pressed while another writer holds Anki (Junban's reorder) ends the wait for it at once
        held = anki_connect.writer("Connect's mine step", wait=wait,
                                   cancel=_Asked(should_stop) if should_stop is not None else None)
    except locks.Cancelled:
        raise stopping.Stopped() from None
    except locks.Busy as e:
        raise AnkiMinerError("writer-busy", anki_connect.busy_message(e)) from None
    with held:
        if anki_connect.reviewing(url):         # E2: never a write while you review, checked inside the hold
            raise AnkiMinerError("reviewing", "You're reviewing in Anki. Cards are made once you've finished.")
        try:
            done = _mine_held(path, language, job, video, subtitle, words, mapping, profile_name, run_dir, attempt,
                              subtitle_offset, timeout, expect_profile, on_progress, known, should_stop, show,
                              reading, from_audio, names, word_audio, workers, more, should_pause, place)
        except runfile.RunFileError as e:
            raise AnkiMinerError("refused", f"The run file for Anki Miner couldn't be written: {e}") from None
        done["tagged"], done["tag_pending"] = [], []
        sent = list(words) + [w for extra in more or () for w in extra["words"]]    # in the outcomes' order
        try:
            if anki_connect.reviewing(url):
                raise anki_connect.AnkiError(anki_connect.REVIEWING, "refused")
            done["tagged"] = tag_names(url, sent, done["outcomes"])
        except anki_connect.AnkiError:
            done["tag_pending"] = [o["note_id"] for w, o in zip(sent, done["outcomes"])
                                   if w.get("name") and o["outcome"] == "made" and o.get("note_id") is not None]
        return done


SPEECH_LOCK = "speech"      # Michi-YT3: `locks.SHARED` — one speech-model run at a time on the computer


def speech_turn(verb, should_stop=None):
    """Michi-YT3: the `speech` lock around one speech-model run — the downloader's hearing, Connect's TRANSCRIBE fetch,
    no-subs' *Make them from the audio* — so two never hear at once on the computer, whatever the install (large-v3
    holds ~3 GB and every core it is given). Waited for; `should_stop()` true ends the wait (`locks.Cancelled`). A lock
    folder this process can't open: no lock, the run goes. -> a context manager."""
    from app import locks
    if locks.unopenable(SPEECH_LOCK):
        return contextlib.nullcontext()
    return locks.take(SPEECH_LOCK, verb, wait=None, cancel=_Asked(should_stop) if should_stop is not None else None)


class _Asked:
    """A job's `should_stop()` as the `threading.Event` `locks.take` waits on: set once Stop is pressed."""

    def __init__(self, should_stop):
        self._asked = should_stop

    def is_set(self):
        return bool(self._asked())

    def wait(self, timeout):
        time.sleep(timeout)
        return self.is_set()


def before_anki(run_dir, run_id, progress):
    """#BS0A1K: has this run surely written nothing to Anki yet? `progress`: its `read_progress` this poll — at a
    stage before CARDS_STAGE; or none (None) while Anki Miner still sets up: neither its progress file nor its media
    folder there yet (it makes that folder before its first stage). Anything else — a file that can't be read now, a
    run at that stage, or one whose progress was never written: not sure (False)."""
    if progress is not None:
        return progress["stage"] < CARDS_STAGE
    folder = os.path.join(run_dir, run_id)
    return not os.path.exists(os.path.join(folder, PROGRESS)) and not os.path.exists(os.path.join(folder, "media"))


# Zh-C (review SHOULD): Chinese cards are made only with the Anki Miner they were proven with (3.12.0: its Chinese
# field fix, word audio only into a mapped field); an older one is the update's, said once for the language
ZH_FROM = (3, 12, 0)
ZH_UPDATE = ("Chinese cards need Anki Miner 3.12 or newer. Update Anki Miner from Surasura (Settings → Anki & "
             "mining).")


def _mine_held(path, language, job, video, subtitle, words, mapping, profile_name, run_dir, attempt,
               subtitle_offset, timeout, expect_profile=None, on_progress=None, known=None, should_stop=None,
               show=None, reading=None, from_audio=False, names=None, word_audio=True, workers=None, more=None,
               should_pause=None, place=None):
    info, profile = preflight(path, language, profile_name, known)
    if expect_profile is not None and profile != expect_profile:
        raise AnkiMinerError("profile-changed", "Anki Miner's profile changed since the words were picked.")
    asks, named = features(info), info.get("features")
    if language == "zh" and (version_tuple(info.get("app")) or (0, 0, 0)) < ZH_FROM:
        raise AnkiMinerError("setup", ZH_UPDATE, verdict=info)     # nothing sent: the language waits for the update
    if reading is None:                 # a subtitle's words as its lines read once the profile's filter cleaned them
        cleaned = runfile.read_line_filter(run_dir)
        words = runfile.through_filter(words, cleaned)
        more = [dict(extra, words=runfile.through_filter(extra["words"], cleaned)) for extra in more or ()]
    if "Z-1" not in asks:
        write_whitelist(language, [name for word in list(words) + [w for extra in more or () for w in extra["words"]]
                                   for name in runfile.entries(word, named)])
    if reading is not None and READING not in (named or ()):
        # an Anki Miner that no longer names `reading` (another one installed since the pick): nothing sent; the job
        # waits as a book does (`runner.Steps.mine`)
        raise AnkiMinerError("no-reading", "This Anki Miner can't read books or texts.", verdict=info)
    audio = reading is None and is_audio(video)
    if audio and AUDIO not in (named or ()):
        # Z-16: the same for an audio file (an audiobook's, a podcast's) with an Anki Miner that doesn't mine audio
        raise AnkiMinerError("no-audio", "This Anki Miner can't mine audio.", verdict=info)
    run_id = f"{job}-{attempt}"
    tags = " ".join(t for t in (runfile.job_tag(job), *runfile.card_tags(show, place),
                                runfile.FROM_AUDIO_TAG if from_audio else "") if t)
    # KOTOBA-33: a word the episode writes another way first (`pick.first_spelling`: かつお節 before its 鰹節) is
    # merged into that spelling by Anki Miner and never made from its line: it goes apart — an episode of the same
    # call on the same file, handed its own lines only (`runfile.near_lines(tight=True)`); its outcome back in its place
    apart = [w for w in words if w.get("first_spelling")] if reading is None else []
    own = [w for w in words if not w.get("first_spelling")] if apart else list(words)
    more = list(more or ()) + ([{"video": video, "subtitle": subtitle, "words": apart, "subtitle_offset": subtitle_offset,
                                 "audio": audio, "names": names, "tags": tags, "tight": True}] if apart and own else [])
    if reading is not None:
        episode = runfile.reading_episode(run_id, reading, runfile.word_requests(words, named, book=True), tags)
    else:
        episode = runfile.episode(run_id, video, subtitle, runfile.word_requests(own or apart, named, app=info.get("app")), tags=tags,
                                  subtitle_offset=subtitle_offset, audio=audio, names=names, features=named,
                                  language=language)
        if apart and not own:           # every word apart: the episode itself is handed their lines only
            episode["subtitle_file"] = os.path.abspath(runfile.near_lines(
                episode["subtitle_file"], episode["words"], os.path.join(run_dir, "near", run_id), tight=True))
    episodes, others = [episode], []
    for n, extra in enumerate(more, 1):
        # Kantan-SD 6: a Best sentence's episode, cut in the same call (one start, one dictionary load) — its own run
        # folder and result, the job's tag, its own show's and episode's (TAGS-118)
        other = f"{run_id}-s{n}"
        borrowed = runfile.episode(
            other, extra["video"], extra["subtitle"],
            runfile.word_requests(extra["words"], named, app=info.get("app")),
            tags=extra.get("tags") or " ".join(t for t in (runfile.job_tag(job),
                                                          *runfile.card_tags(extra.get("show"), extra.get("place"))) if t),
            subtitle_offset=float(extra.get("subtitle_offset") or 0.0), audio=bool(extra.get("audio")),
            names=extra.get("names"), features=named, language=language)
        # CONNECT-28 s3: its words named on the whole file, it is sent the lines near theirs only (Anki Miner reads
        # every line it is handed: ~0.9 s an episode saved) — the same lines at the same times, the same cards
        borrowed["subtitle_file"] = os.path.abspath(runfile.near_lines(
            borrowed["subtitle_file"], borrowed["words"], os.path.join(run_dir, "near", other),
            tight=bool(extra.get("tight"))))
        episodes.append(borrowed)
        others.append((other, extra["words"]))
    # BOOK-CARD: a book's or a text's run cuts no sound — under the audio card it makes the sentence card (Card sound
    # turns it into the audio card once it has sound: AUDIO-FILL)
    data = runfile.build(run_dir, language, episodes, profile=profile,
                         run_config=runfile.config(mapping, info.get("app"), named, word_audio=word_audio,
                                                   workers=workers, quiet=reading is not None))
    run_path = runfile.write(os.path.join(run_dir, f"run-{attempt}.json"), data)
    before = result_names(run_dir, run_id)
    others = [(other, theirs, result_names(run_dir, other)) for other, theirs in others]
    ids = [run_id] + [other for other, _theirs, _had in others]
    for each in ids:
        try:        # review A2: a cancel file left by a stopped call of this run id (a refused attempt is reused)
            os.remove(os.path.join(run_dir, each, "cancel"))
        except OSError:
            pass
    done = {"run_file": run_path, "run": None, "result": None, "app": info.get("app"), "features": sorted(asks),
            "error": None, "_before": before}

    cancelled = []                  # #47: a Stop asked during the call (asked until it is, then held)
    paused = []                     # OPEN 40: the cancel was a review's, not a Stop
    review = {"next": 0.0, "look": None, "on": False}     # OPEN 40: the review look, on a thread of its own
    ends = (version_tuple(info.get("app")) or (0, 0, 0)) >= ENDS_FROM      # #BS0A1K

    def look_review():
        try:
            review["on"] = bool(should_pause())
        except Exception:
            review["on"] = False    # a look that fails is no review (Anki gone: its own write fails as always)

    def poll():
        stop = bool(cancelled) or (should_stop is not None and should_stop())
        if not stop and should_pause is not None:
            # the look never blocks the poll (a hung Anki answers in seconds, a Stop is read at the next poll): its
            # last answer read here, the next one started at most every PAUSE_LOOK_S
            if review["on"]:
                paused.append(True)
                cancelled.append(time.monotonic())
                stop = True
            elif (review["look"] is None or not review["look"].is_alive()) and time.monotonic() >= review["next"]:
                review["next"] = time.monotonic() + PAUSE_LOOK_S
                review["look"] = threading.Thread(target=look_review, name="review-look", daemon=True)
                review["look"].start()
        # the cancel file stands while the Stop does: Anki Miner 3.10 deletes an unconsumed one once, before its
        # setup (a second or two in) — written once, a Stop pressed as the call began was lost
        if stop:
            for each in ids:        # every run of the call: one still waiting its turn is cancelled as it starts
                cancel(run_dir, each)
            cancelled[:] = cancelled or [time.monotonic()]
        late = ends and cancelled and time.monotonic() - cancelled[0] >= STOP_GRACE_S
        at = _working(run_dir, ids, [before] + [had for _other, _theirs, had in others]) if others else 0
        progress = read_progress(run_dir, ids[at]) if on_progress is not None or late else None
        if on_progress is not None and progress is not None:
            on_progress(dict(progress, run=at, runs=len(ids)) if others else progress)
        if late and before_anki(run_dir, ids[at], progress):
            return stopping.END     # #BS0A1K: in a step that never reads the cancel file, nothing written yet
    poll = poll if (on_progress is not None or should_stop is not None or should_pause is not None) else None

    def review_only():
        # a review's cancel, unless a Stop is pressed too (the Stop wins: the episode stops, not only waits)
        return bool(paused) and not (should_stop is not None and should_stop())
    try:
        got = _mine_call(path, run_dir, run_id, run_path, data, done, own or apart, named, timeout, poll, cancelled,
                         others)
        if apart and own:               # KOTOBA-33: the apart words' outcomes (the call's last run) back in their place
            got["outcomes"] = _in_place(words, got["outcomes"], len(own), len(apart))
        got["paused"] = review_only() and bool(got.get("stopped"))
        got["stopped"] = bool(got.get("stopped")) and not got["paused"]
        return got
    except AnkiMinerError as e:
        e.paused = review_only() and bool(cancelled)
        e.stopped = bool(cancelled) and not e.paused
        raise
    finally:
        if cancelled:               # the call over: the file it was held by goes too (none left for the next call)
            for each in ids:
                try:
                    os.remove(os.path.join(run_dir, each, "cancel"))
                except OSError:
                    pass


def _in_place(words, outcomes, own, apart):
    """KOTOBA-33: a call's outcomes — the episode's own words that stayed (`own` of them) first, then the other
    episodes' in turn, the apart words' (`apart`, `pick.first_spelling`) last — put back in `words`' order, then the
    other episodes' as before (the order the caller reads them in)."""
    stayed, gone = iter(outcomes[:own]), iter(outcomes[len(outcomes) - apart:])
    return ([next(gone) if w.get("first_spelling") else next(stayed) for w in words]
            + list(outcomes[own:len(outcomes) - apart]))


def _working(run_dir, ids, had):
    """Kantan-SD 6: which run of a call with several episodes works now (they run in turn, API.md) -> its place in
    `ids`: the last one Anki Miner has begun — its progress file, its media folder or a result written since the call
    (`had`: each run's results before it) — the first before any has."""
    at = 0
    for n, (run_id, before) in enumerate(zip(ids, had)):
        folder = os.path.join(run_dir, run_id)
        if (os.path.exists(os.path.join(folder, PROGRESS)) or os.path.exists(os.path.join(folder, "media"))
                or result_names(run_dir, run_id) - set(before)):
            at = n
    return at


RENDER = "render"                       # Z-10's verb (Anki Miner 3.11): a line's note built, nothing sent to Anki


def render_line(path, language, job, video, subtitle, words, mapping, profile_name, run_dir, attempt=1,
                subtitle_offset=0.0, timeout=MINE_TIMEOUT, known=None, show=None, word_audio=True, workers=None,
                reading=None, sentence_only=False):
    """FS-1 (the full Swap): Anki Miner's `render` of `words` (one swap's word, pick's shape) on their line — the same
    run file `mine_batch` sends (`runfile.episode` / `build`), the verb `render`: Anki Miner builds each word's note
    and copies its media into the run folder, and **sends nothing to Anki** (API.md, render; its source
    `cli/api/runs.py` `_render_rows`), so no write lock is held. -> {(word, reading): {"fields": {Anki field: value},
    "files": [absolute paths]}} for each word it rendered (one its dictionary lacks or its line doesn't hold:
    {"answer": its outcome}; another it didn't: absent). Raises AnkiMinerError: `no-render`
    when this Anki Miner has no `render` (the swap then makes a new card: decision 12), as `mine_batch` does otherwise
    (anki-closed, setup, no-reading, no-audio, refused, crashed, timeout). `reading` (SWAP-BOOK): a book's or a text's file, as
    `mine_batch` sends it (`runfile.reading_episode`, each word by its sentence; `video` and `subtitle` unused) —
    Anki Miner's `render` takes the run file `mine` takes, reading episodes too (3.11 `runs.py` `_mine`)."""
    info, profile = preflight(path, language, profile_name, known)
    named = info.get("features")
    if RENDER not in (named or ()):         # Z-10 is two names (`render`, `media`): this one is `render`
        raise AnkiMinerError("no-render", "This Anki Miner can't render a line (3.11 or later can).", verdict=info)
    if language == "zh" and (version_tuple(info.get("app")) or (0, 0, 0)) < ZH_FROM:
        raise AnkiMinerError("setup", ZH_UPDATE, verdict=info)
    if reading is not None and READING not in (named or ()):
        raise AnkiMinerError("no-reading", "This Anki Miner can't read books or texts.", verdict=info)   # as `_mine_held`
    audio = reading is None and is_audio(video)
    if audio and AUDIO not in (named or ()):
        raise AnkiMinerError("no-audio", "This Anki Miner can't mine audio.", verdict=info)            # as `_mine_held`
    run_id = f"{job}-{attempt}"
    if reading is not None:
        episode = runfile.reading_episode(run_id, reading, runfile.word_requests(words, named, book=True),
                                          runfile.job_tag(job))
    else:
        words = runfile.through_filter(words, runfile.read_line_filter(run_dir))     # as `_mine_held`
        episode = runfile.episode(run_id, video, subtitle, runfile.word_requests(words, named, app=info.get("app")),
                                  tags=runfile.job_tag(job), subtitle_offset=subtitle_offset, audio=audio,
                                  features=named, language=language)
        if any(w.get("first_spelling") for w in words):      # KOTOBA-33: its line apart, as `_mine_held` hands it
            episode["subtitle_file"] = os.path.abspath(runfile.near_lines(
                episode["subtitle_file"], episode["words"], os.path.join(run_dir, "near", run_id), tight=True))
    data = runfile.build(run_dir, language, [episode], profile=profile,
                         run_config=runfile.config(mapping, info.get("app"), named, word_audio=word_audio,
                                                   workers=workers, quiet=reading is not None))
    if sentence_only and runfile.SENTENCE_RENDER in named:
        data["sentence_only"] = True
    run_path = runfile.write(os.path.join(run_dir, f"render-{attempt}.json"), data)
    verdict = api(path, [RENDER, run_path], timeout=timeout)
    run = next((r for r in verdict.get("runs") or () if isinstance(r, dict) and r.get("run_id") == run_id), None)
    if run is None or not run.get("file"):
        _result(verdict)                    # a refusal of the whole call: anki-closed, refused, setup …
        raise AnkiMinerError("refused", (run or verdict).get("message") or "Anki Miner rendered nothing.")
    result = read_result(run_dir, run_id, run["file"]) or {}
    rows = result.get("words") or ()
    files_dir = os.path.join(run_dir, run_id)
    out = {}
    for word, row in zip(words, outcomes(words, [dict(r, status="created" if r.get("status") == "rendered" else
                                                       r.get("status")) for r in rows if isinstance(r, dict)],
                                         False, named)):
        if row["outcome"] != "made":
            if row["outcome"] in ("no_definition", "not_found"):    # an answer, not a failure (`Steps._swap_render`)
                out[(word["word"], word["reading"])] = {"answer": row["outcome"]}
            continue
        got = next((r for r in rows if isinstance(r, dict) and r.get("status") == "rendered"
                    and isinstance(r.get("fields"), dict)), None)
        if got is not None:
            out[(word["word"], word["reading"])] = {
                "fields": dict(got["fields"]), "line_start": got.get("line_start"),
                "files": [os.path.join(files_dir, *str(f).split("/")) for f in got.get("files") or ()]}
    return out


def _mine_call(path, run_dir, run_id, run_path, data, done, words, named, timeout, poll, cancelled, others=()):
    """`_mine_held`'s call to Anki Miner and the reading of its answer -> `done` (with `stopped`: a *Stop* cancelled
    the run). `others` (Kantan-SD 6): the call's other episodes, [(run id, its words, its results before the call)]
    — their outcomes follow the episode's own (`_others`)."""
    before = done.pop("_before")
    done["stopped"] = False
    try:
        verdict = api(path, ["mine", run_path], timeout=timeout, on_poll=poll)
        refused = (not verdict.get("ok") and verdict.get("error") == "BAD_RUN_FILE"
                   and any(k in (verdict.get("message") or "") for k in runfile.SENTENCE_KEYS))
        if refused and cancelled:
            raise stopping.Stopped()        # #BS0A1K: refused, nothing done: no second call after your Stop
        if refused and any(k in data.get("config", {}) for k in runfile.SENTENCE_KEYS):
            # A build that refuses the two sentence keys while it reports 3.6 (am-upstream D1): once more without them
            run_path = done["run_file"] = runfile.write(run_path, runfile.without_sentence_keys(data))
            verdict = api(path, ["mine", run_path], timeout=timeout, on_poll=poll)
    except stopping.Stopped:
        # #BS0A1K: ended at your Stop before its card-writing stage: nothing reached Anki, as Anki Miner's own
        # CANCELLED before any write; the clips it cut go as its own clean-up would have taken them
        shutil.rmtree(os.path.join(run_dir, run_id, "media"), ignore_errors=True)
        for other, _theirs, had in others:      # Kantan-SD 7: each other run of the call not finished, the same
            if not result_names(run_dir, other) - set(had):
                shutil.rmtree(os.path.join(run_dir, other, "media"), ignore_errors=True)
        raise AnkiMinerError("cancelled", "Stopped before Anki Miner made any card.", code="CANCELLED") from None
    except AnkiMinerError as e:
        # A crash or a timeout after the run: Anki Miner writes the result before its verdict, so a complete one
        # may be there. Without it, the batch is uncertain: the caller checks Anki by the job's tag (E11, E14).
        if e.kind not in ("crashed", "timeout"):
            raise
        result = read_result(run_dir, run_id, before=before)
        if result is None:
            raise
        done.update(result=result, error=e.kind, outcomes=outcomes(words, result.get("words"), True, named,
                                                                     _stored(result))
                    + _others(run_dir, others, None, named), stopped=bool(cancelled))
        return done
    run = next((r for r in verdict.get("runs") or [] if r.get("run_id") == run_id), None)
    if not verdict.get("ok") and run is None:
        result = read_result(run_dir, run_id, before=before) if verdict.get("error") == "INTERNAL" else None
        if result is None:
            _result(verdict)                # a refusal of the whole call: busy, anki-closed, refused, setup …
        done.update(result=result, error="crashed", outcomes=outcomes(words, result.get("words"), True, named,
                                                                     _stored(result))
                    + _others(run_dir, others, None, named), stopped=bool(cancelled))
        return done
    if run is not None and not run.get("ok") and not run.get("file") and run.get("error") in BEFORE_ANKI:
        # stopped before anything reached Anki (a video or subtitle it can't read, Anki gone at its own check,
        # cancelled before the run began): nothing is uncertain; the batch is refused with its reason
        refused = AnkiMinerError(KINDS.get(run["error"], "failed"), run.get("message") or run["error"],
                                 code=run["error"])
        rest = _others(run_dir, others, verdict, named)
        if not any(o["outcome"] in ("made", "uncertain") for o in rest):
            raise refused
        # Kantan-SD 6: Anki Miner went on to the call's other episodes, and one of them made a card (or may have) — their
        # outcomes are kept, the episode's own words not attempted, and the caller raises the refusal after them
        refused.stopped = bool(cancelled)
        done.update(run=run, refused=refused, outcomes=outcomes(words, None, False, named) + rest,
                    stopped=bool(cancelled))
        return done
    result = read_result(run_dir, run_id, run["file"]) if run is not None and run.get("file") else None
    done.update(run=run, result=result,
                outcomes=outcomes(words, (result or {}).get("words"), run is None or not run.get("ok"), named,
                         _stored(result))
                + _others(run_dir, others, verdict, named), stopped=bool(cancelled))
    return done


def _stored(result):
    """MEDIA-EXPECTED: the files Anki didn't store in a run (its result's `media_store_failures`), 0 when none or
    unsaid."""
    got = (result or {}).get("media_store_failures")
    return got if isinstance(got, int) and not isinstance(got, bool) and got > 0 else 0


def _others(run_dir, others, verdict, named):
    """Kantan-SD 6: the outcomes of a call's other episodes (`_mine_call`'s `others`), in their order. A run refused
    before anything reached Anki (its video or subtitle can't be read, cancelled before it began): its words
    `not_attempted`, each naming the code (`run_error`) — nothing uncertain. Any other: its result's rows, the one its
    verdict names or (no verdict: a crash, a timeout) the newest written since the call; none, or a run that failed:
    in doubt, found by the job's tag as the episode's own are."""
    out = []
    for run_id, words, before in others:
        run = next((r for r in (verdict or {}).get("runs") or [] if r.get("run_id") == run_id), None)
        if run is not None and not run.get("ok") and not run.get("file") and run.get("error") in BEFORE_ANKI:
            out.extend(dict(o, run_error=run["error"]) for o in outcomes(words, None, False, named))
            continue
        try:
            result = (read_result(run_dir, run_id, run["file"]) if run is not None and run.get("file")
                      else read_result(run_dir, run_id, before=before))
        except AnkiMinerError:
            result = None
        out.extend(outcomes(words, (result or {}).get("words"), run is None or not run.get("ok"), named,
                                    _stored(result)))
    return out


def tag_query(tag):
    """A search for one tag as written: Anki reads _ and * in a search as wildcards."""
    from app import anki_connect
    return 'tag:"' + anki_connect.escape_query(tag).replace("_", "\\_").replace("*", "\\*") + '"'


def uncertain_by_tag(url, job, words, word_field):
    """After a crash or a timeout (E11, E14): which words did reach Anki? Reads the notes carrying the job's tag
    (read-only) and marks a word `made` when a note's word field holds one of its names, its Word or its spelling —
    or the kana fold of one: Anki Miner writes the form it placed the word by, which can be the dictionary form
    rather than the name sent. Returns outcomes as `outcomes` does, the rest left `uncertain`."""
    from app import anki_connect, anki_match
    ids = anki_connect.find_notes(url, tag_query(runfile.job_tag(job)))
    notes = anki_connect.notes_info(url, ids) if ids else []
    made = {}
    for note in notes:
        value = ((note.get("fields") or {}).get(word_field) or {}).get("value")
        if value:
            value = anki_match.card_word(value) or value.strip()
            made.setdefault(value, note.get("noteId"))
            made.setdefault(anki_match.fold_kana(value), note.get("noteId"))
    out = []
    for word in words:
        names = [n for n in (*word["sent"], word["word"], word.get("orth")) if n]
        names += [anki_match.fold_kana(n) for n in names]
        note_id = next((made[n] for n in names if n in made), None)
        out.append({"word": word["word"], "reading": word["reading"],
                    "outcome": "made" if note_id is not None else "uncertain", "note_id": note_id,
                    "mined_form": None, "line_start": word["line_start"], "returned_start": None,
                    "other_line": False, "from_line": False, "filter": None, "statuses": {}})
    return out
