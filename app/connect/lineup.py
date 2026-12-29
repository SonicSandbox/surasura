"""A book lined up with its audiobook, and an audiobook's own subtitles spot-checked (Michi-AB Stage B: Anki Miner
3.11's Z-17 `sync`, Z-22 `setup --speech-model`, Z-18 `transcribe`; Sonic's AB-Q1…Q5, 2026-11-02 — PROVISIONAL rules
held by `tests/connect/test_lineup.py`; plan: `tracks/pipeline/work/AB/plan.md`).

- **What is lined up**: a book of the library Hon paired with its audiobook (`library.audiobook_of_book`: the
  audiobook's record names the book's EPUB, sure or answered). Anki Miner's `sync` reads the EPUB and listens to the
  audio files in order, and writes one timed subtitle per audio file, each cue one of the book's sentences. Once, per
  pair (`key`: Hon's answer key — the audio files' sizes and the EPUB's sha256: a new edition of either is lined up
  again), into Connect's own folder (`lineup/<key>/`: never the learner's folders nor the library's, so no look ever
  takes the subtitles in).
- **While it runs** (`start_sync`, `look`): a child of Connect's (`anki_miner.start`: never a look's wait, ended with
  Connect — Anki Miner keeps each audio file it finished, so the next start goes on from there); each look reads its
  `progress.json` (two stages an audio file: `file k of n`). *Stop* (`stop`) is its `cancel` file, the stop's time kept
  (`stopped_at`) so the book waits for your next *Mine now*.
- **What its cards are cut from** (`cues`, `place`): a word's sentence found among the cues (the sync's own
  normalisation — NFKC, letters and digits — the cue holding the word's spelling) is mined as an audio episode of that
  file; the rest as the book (no sentence audio). AB-Q4: a grade of C or D is no line-up for cards (`usable`: never a
  wrong clip); the narrator's skipped passages (`unheard`) are said in one plain line (`partial_line`).
- **Nothing lined up** (`NONE`: no grade, no file synced): the one question per pair (`library_store`'s mark,
  `Store.audiobook_mismatches`).
- **Its own timed subtitle instead** (Kura-AB3, Mattias's 3.0.2 report; PROVISIONAL): an audiobook of one audio file
  whose transcript Hon found this book's (`audiobooks.TIMING`: an `.srt` beside the audio, its lines in the book in
  order) is the line-up as it is (`own`: no sync) — its cues cut the cards as a sync's do — once its timing to that
  audio is checked (the spot-check, below) or trusted (*Trust my subtitles' timing*: then no speech model at all), the
  one rule an audiobook's subtitle has alone; else lined up as above.
- **The speech model** (AB-Q1/Q2): one Anki Miner already has is used (`anki_miner.speech_ready`); else the one question,
  its answer kept here (`answer`, `set_answer`); yes → Anki Miner's own `setup --speech-model --model small`
  (`start_speech`), a child as the sync is (`look(SPEECH)`), its progress file in *Finish its setup*'s folder so a Connect
  told BUSY meanwhile says Anki Miner is finishing its setup (`anki_miner.setting_up`).
- **The spot-check** (AB-Q5, `spot_check`): an audiobook's own subtitle (Stage A's audio episode) heard in SAMPLES places
  (~SAMPLE_S each, through the file: `media` cuts them, `transcribe` listens) and each compared with the subtitle's
  lines there (`overlap`); MATCHES of them at MATCH or more → timed. Kept per subtitle and audio file (`spot.json`).
- **A timed video's release** (audio quality Tier 1 made fast, Michi-T1 on #498): the episodes of one release
  share one audio track, so one episode's verdict is its release's (`release_key`: the video's folder, its name's
  release group, show, season and special, its extension and a dub's mark), kept beside the episodes' own.

Light: the standard library; Anki Miner is called through `anki_miner`.
"""
import array
import bisect
import difflib
import hashlib
import html
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import unicodedata
from collections import namedtuple

ROOT = "lineup"                 # under Connect's folder
STATE = "state.json"            # a pair's line-up
VERDICT = "verdict.json"        # the running child's stdout (its verdict line)
RUN_ID = "sync"                 # its one run in `run/` (Anki Miner's run folder)
SPEECH = "speech-model"         # the speech model's setup, a line-up of its own (`look(SPEECH)`)
ANSWER = "speech.json"          # AB-Q2's answer: {"answer": "yes" | "no", "at"}
# AB-Q2: the speech model's one question (Connect's standing *Needs you* line: `runner._line_up`, `actions.speech_model`)
# and, its download failed or stopped, the same question with why (kept while unanswered: review B-6)
SPEECH_ASK = ("Lining up books with their audiobooks, and checking an audiobook's own subtitles, needs Anki Miner's "
              "speech model: a 0.5 GB download. A long audiobook can then take many hours. Download it? Not now: "
              "their cards are made without sentence audio.")
SPEECH_FAILED = "Anki Miner's speech model didn't download ({why}). Download it again?"
SPOT = "spot.json"              # the spot-check's verdicts: {key: {"verdict", "at", "shares"}}
SPOT_RULE = "v2"                # the spot-check's rule (one line a place, SAMPLES / MATCHES): its verdicts' key
RUNNING, DONE, NONE, STOPPED, FAILED, INTERRUPTED, NO_MODEL = (
    "running", "done", "none", "stopped", "failed", "interrupted", "no-model")
GOOD = ("A", "B")               # AB-Q4: grades whose cues cut cards (C / D: another edition, the wrong book)
OWN = "transcript"              # Kura-AB3: a line-up that is the audiobook's own timed subtitle (`own`), never graded
TRIES = 3                       # a line-up that failed this many times running is given up (the book mined as it is)
MIN_CHARS = 8                   # a sentence this long (clean characters) or longer is found inside a longer one
BESIDE = 16                     # SHORT-LINE: a line's place is known by this many of the text's letters each side of it
PLACE_RULE = 4                  # where `_first` / `span` put a line (LINEUP-NEAREST: 2; LINEUP-CUE: 3; PLAY-PLACE: 4);
                                # a change places every line kept in the journey's memo again (`play.book_lines`' stamp)
# AB-Q5 (PROVISIONAL): SAMPLES places through the subtitle, ONE line each (review B-13: a 30 s window passed a subtitle
# 10 s off — one line's clip holds another line's words once it is off by more than about a line), each a line of
# SAMPLE_CHARS clean characters or more (a short line is too little to hear); MATCHES of them heard at MATCH or more
# (Stage A's drill: a card's own line min 0.57, another line's median 0.12) is timed
SAMPLES = 5
SAMPLE_CHARS = 8
MATCH = 0.5
MATCHES = 3
SPOT_TIMEOUT = 20 * 60.0        # the spot-check's two calls, each (the model loads, three clips heard)
MATCHED, NOT_MATCHED = "match", "no-match"

# `size` (LONGSENT-FIX): the cue's own characters as its card shows them (the subtitle's text, its markup out: `shown`,
# its rows joined by the one space the card puts where a row breaks: `_ROW_BREAK`, CONNECT-28), the length *Never longer
# than* reads (`split`); None where it isn't known (a cue made elsewhere: never sent as the book)
Cue = namedtuple("Cue", "audio subtitle start end text unit size", defaults=(None, None))


# --------------------------------------------------------------------------- #
# Where
# --------------------------------------------------------------------------- #
def root():
    from app.cli.verbs import _connect_folder
    return os.path.join(_connect_folder(), ROOT)


def folder(key):
    return os.path.join(root(), str(key))


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, sort_keys=True)
    os.replace(tmp, path)


def read(key):
    """A pair's line-up as last written ({} none yet)."""
    return _read_json(os.path.join(folder(key), STATE)) or {}


def write(key, state):
    """A pair's line-up written whole, atomically — only when it changed (S19). -> `state`."""
    if read(key) != state:
        _write_json(os.path.join(folder(key), STATE), state)
    return state


def asks_speech(reason):
    """Is a job's reason the speech model's question (either wording)? `actions.speech_model` frees those jobs."""
    return isinstance(reason, str) and (reason == SPEECH_ASK or reason.startswith(SPEECH_FAILED.split("(")[0]))


def answer():
    """AB-Q2's answer: "yes" (download it, then line up by itself), "no" (cards without sentence audio) or None."""
    said = (_read_json(os.path.join(root(), ANSWER)) or {}).get("answer")
    return said if said in ("yes", "no") else None


def set_answer(yes):
    """The window's answer to the speech model's question (`actions.speech_model`), kept for every book after."""
    _write_json(os.path.join(root(), ANSWER), {"answer": "yes" if yes else "no", "at": time.time()})


def clear_answer():
    """A download that failed: the question is asked again (never a second download nobody asked for)."""
    try:
        os.remove(os.path.join(root(), ANSWER))
    except OSError:
        pass


# --------------------------------------------------------------------------- #
# The children: a sync, the speech model's setup
# --------------------------------------------------------------------------- #
_RUNNING = {}           # key -> (Popen, its verdict file): the children this Connect started, while it runs


def running(key):
    held = _RUNNING.get(key)
    return held is not None and held[0].poll() is None


def other_running(key):
    """Another pair's line-up this Connect runs now (review B-2: one at a time — each loads the speech model and
    listens for hours), or None."""
    return next((k for k in list(_RUNNING) if k not in (key, SPEECH) and running(k)), None)


def start_sync(miner, language, profile, key, book, audio):
    """Anki Miner's `sync` for one pair, started and left running (`anki_miner.start`): the book's EPUB and the audio
    files in order. -> its state (RUNNING). Raises AnkiMinerError (absent, quarantined, crashed)."""
    from app.connect import anki_miner
    if running(key):            # review B-1: never a second run on one run folder (a stopped one not ended yet)
        raise anki_miner.AnkiMinerError("busy", "This audiobook's line-up hasn't stopped yet.")
    where = folder(key)
    run_dir = os.path.join(where, "run")
    os.makedirs(os.path.join(run_dir, RUN_ID), exist_ok=True)
    old = read(key)
    kept = _kept(old, anki_miner.read_progress(run_dir, RUN_ID), len(audio))
    for name in ("cancel", "progress.json"):            # a stop's file an earlier call left is never this one's
        try:
            os.remove(os.path.join(run_dir, RUN_ID, name))
        except OSError:
            pass
    data = {"schema": 1, "run_dir": run_dir, "language": language,
            "episodes": [{"run_id": RUN_ID, "book": os.path.abspath(book), "audio": [os.path.abspath(a) for a in audio]}]}
    if profile:
        data["profile"] = profile
    job = os.path.join(where, "sync.json")
    _write_json(job, data)
    out = os.path.join(where, VERDICT)
    proc = anki_miner.start(miner, ["sync", job], out)
    _RUNNING[key] = (proc, out)
    return write(key, {"status": RUNNING, "book": os.path.abspath(book), "audio": [os.path.abspath(a) for a in audio],
                       "file": kept + 1, "of": len(audio), "started": time.time(), "tries": old.get("tries") or 0,
                       "kept": kept})


def _kept(state, progress, files):
    """NEEDS-TRUE (WALK-23's F9): how many of its audio `files` an earlier run of this pair finished — those before the
    file its last progress was at, or what that run knew at its own start if it was cut before it had passed them."""
    at = (progress["stage"] + 1) // 2 if progress and progress["stages"] == 2 * files else state.get("file") or 1
    return max(0, min(files - 1, max(at - 1, state.get("kept") or 0)))


def start_speech(miner, language, profile):
    """Anki Miner's own `setup --speech-model --model small` (AB-Q2 (b)), started and left running. Its progress file
    sits in *Finish its setup*'s folder (`anki_miner.SETUP_STAGING`): a mine told BUSY meanwhile says Anki Miner is
    finishing its setup. -> its state (RUNNING)."""
    from app.connect import anki_miner
    staging = anki_miner.setup_folder()
    os.makedirs(staging, exist_ok=True)
    try:
        os.remove(os.path.join(staging, "cancel"))
    except OSError:
        pass
    os.makedirs(folder(SPEECH), exist_ok=True)
    out = os.path.join(folder(SPEECH), VERDICT)
    # never bound to Connect (review B-17, as *Finish its setup*'s: Anki Miner's own setup, under its own lock, writing
    # its shared models folder, finishes whenever Connect quits)
    proc = anki_miner.start(miner, anki_miner.speech_setup_args(language, profile, os.path.join(
        staging, anki_miner.PROGRESS)), out, bind=False)
    _RUNNING[SPEECH] = (proc, out)
    return write(SPEECH, {"status": RUNNING, "started": time.time(), "tries": read(SPEECH).get("tries") or 0})


def look(key):
    """The line-up (or, `SPEECH`, the speech model's setup) as it stands now: a child of this Connect's still running →
    RUNNING (a sync: `file` of `of`, from its progress); one that ended → its outcome, written (`_ended`); a RUNNING one
    no child of this Connect holds (Connect ended mid-run, so its child too) → INTERRUPTED (the caller starts it again).
    -> its state."""
    state = read(key)
    held = _RUNNING.get(key)
    if held is None:
        if state.get("status") == RUNNING:
            return dict(state, status=INTERRUPTED)
        return state
    proc, out = held
    from app.connect import anki_miner
    try:
        verdict = anki_miner.ended(proc, out)
    except anki_miner.AnkiMinerError as e:
        _RUNNING.pop(key, None)
        return write(key, dict(state, status=FAILED, message=e.message, tries=(state.get("tries") or 0) + 1,
                               failed_at=utc()))
    if verdict is None:
        if key == SPEECH:
            anki_miner.touch_heartbeat()
            return state
        progress = anki_miner.read_progress(os.path.join(folder(key), "run"), RUN_ID)
        if progress and progress.get("stages"):
            return write(key, with_progress(state, progress))
        return state
    _RUNNING.pop(key, None)
    return write(key, _ended(key, state, verdict))


def utc():
    """Now as Connect's ledger writes times (`ledger._now`): a stop compared with a job's `asked_at`."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _ended(key, state, verdict):
    """A child's verdict -> the state it leaves."""
    from app.connect import anki_miner
    tries = (state.get("tries") or 0) + 1
    if key == SPEECH:
        why = anki_miner.speech_setup_done(verdict)
        if why is None:
            anki_miner._SPEECH.clear()      # installed: asked again at once, never the no kept
            return {"status": DONE, "at": time.time()}
        if verdict.get("error") == "BUSY":  # review B-5: its window open — no failure, started again once it closes
            return dict(state, status=INTERRUPTED, busy=True)
        if verdict.get("error") == "CANCELLED" or (
                ((verdict.get("result") or {}).get(anki_miner.SPEECH_ITEM) or {}).get("status") == "not_attempted"):
            return dict(state, status=STOPPED, stopped_at=utc())
        return dict(state, status=FAILED, message=why, tries=tries)
    run = next((r for r in verdict.get("runs") or () if isinstance(r, dict) and r.get("run_id") == RUN_ID), None)
    code = (run or {}).get("error") or verdict.get("error")
    if code == "CANCELLED":
        return dict(state, status=STOPPED, stopped_at=state.get("stopped_at") or utc())
    if code == "SETUP_ERROR":
        # its speech model went (or never was), or ffmpeg: asked again — a try counted, so it never loops (review B-12)
        anki_miner._SPEECH.clear()
        return dict(state, status=NO_MODEL, message=(run or verdict).get("message"), tries=tries, failed_at=utc())
    if run is None or not run.get("ok"):
        return dict(state, status=FAILED, message=(run or verdict).get("message") or code or "no answer",
                    code=code, tries=tries, failed_at=utc())
    report = _read_json(os.path.join(folder(key), "run", RUN_ID, os.path.basename(str(run.get("file") or "")))) or {}
    files = [{"audio_file": f.get("audio_file"), "subtitle_file": f.get("subtitle_file"), "status": f.get("status"),
              "units": {str(c["n"]): c["index"] for c in f.get("cues") or () if isinstance(c, dict)
                        and isinstance(c.get("n"), int) and isinstance(c.get("index"), int)}}
             for f in report.get("files") or () if isinstance(f, dict)]
    synced = [f for f in files if f["status"] == "synced" and isinstance(f["subtitle_file"], str)
              and os.path.isfile(f["subtitle_file"])]
    out = {"status": DONE if synced and report.get("grade") else NONE, "book": state.get("book"),
           "audio": state.get("audio"), "files": files, "grade": report.get("grade"),
           "sentence_pct": report.get("sentence_pct"), "audio_pct": report.get("audio_pct"),
           "unheard": [u for u in report.get("unheard") or () if isinstance(u, dict)], "at": time.time()}
    return out


def stop(key):
    """*Stop* while it lines up: its run's `cancel` file (Anki Miner stops at its next step; each audio file it
    finished stays kept for the next start), the stop's time kept so the book waits for your next *Mine now*. -> True
    when a line-up of this pair was running."""
    held = running(key)
    if held:
        from app.connect import anki_miner
        anki_miner.cancel(os.path.join(folder(key), "run"), RUN_ID)
    state = read(key)
    if state.get("status") in (RUNNING, INTERRUPTED) or held:
        write(key, dict(state, status=STOPPED, stopped_at=utc()))
        return True
    return False


PACE_GAP_S = 600                # looks further apart than this: the computer slept, its pace is measured anew; and not
#                                 before the run is this old: the files an earlier one heard go by in its first minutes
PACE_FROM_S, PACE_FROM = 1200, 0.02     # ... and said after this long, and this much of the listening


def with_progress(state, progress, now=None):
    """The state with what Anki Miner's `progress` (two stages an audio file, listening then lining up) says: `file` of
    `of`, `heard` (all of it, 0 to 1) and what its pace is measured from (`how_far`)."""
    now = time.time() if now is None else now
    stages, stage = progress["stages"], max(1, progress["stage"])
    files, part = max(1, stages // 2), min(1.0, (progress.get("done") or 0) / (progress.get("total") or 100))
    first = 2 * (state.get("kept") or 0) + 1            # the file at hand: those kept go by first (their listening is
    if stage < first:                                   # there: no share of it is told), never told as if it were at
        if now - (state.get("started") or 0) >= PACE_GAP_S and stage % 2 and part:     # them again (F9) — unless, its
            state = dict(state, kept=0)                 # first minutes over, it does listen to one again
        else:
            stage, part = first, 0.0
    heard = min(1.0, (stage // 2 + (part if stage % 2 else 0)) / files)     # lining up takes little beside listening
    if state.get("heard_at") is None or not 0 <= now - state["heard_at"] <= PACE_GAP_S or \
            now - (state.get("started") or 0) < PACE_GAP_S:
        state = dict(state, pace_at=now, pace_heard=heard)
    return dict(state, file=min(files, (stage + 1) // 2), of=files, heard=heard, heard_at=now)


def how_far(state):
    """What a running line-up's line says after its file (the one place of these words): how much of all of it is done,
    and how long the rest takes at its own pace so far — nothing while there is too little to go by."""
    if state.get("heard") is None:
        return ""
    share = min(99, state["heard"] * 100)
    said = f" · {share:.1f}%" if share < 10 else f" · {int(share)}%"
    took = state["heard_at"] - state["pace_at"]
    went = state["heard"] - state["pace_heard"]
    if took < PACE_FROM_S or went < PACE_FROM:
        return said
    left = (1 - state["heard"]) * took / went
    hours = round(left / 3600)
    return said + (f" · about {hours} hours left at this pace" if hours > 1 else " · about an hour left at this pace"
                   if left > 2400 else " · less than an hour left at this pace")


def file_line(state):
    """`file k of n` while it runs (AB-Q3)."""
    return int(state.get("file") or 1), int(state.get("of") or len(state.get("audio") or ()) or 1)


# --------------------------------------------------------------------------- #
# What the cards are cut from
# --------------------------------------------------------------------------- #
def own(key, audio, subtitle):
    """Kura-AB3: the line-up an audiobook's own timed subtitle is (one audio file, its `.srt`): DONE, no grade — its
    cues the transcript's, read as a sync's are (`cues`)."""
    return {"status": DONE, "key": key, "source": OWN, "grade": None,
            "files": [{"audio_file": os.path.abspath(audio), "subtitle_file": os.path.abspath(subtitle),
                       "status": "synced", "units": {}}]}


def usable(state):
    """Are this line-up's cues fit to cut cards from (AB-Q4: grade A or B; never C / D — another edition, the wrong
    book: never a wrong clip)? The audiobook's own subtitle (`own`) is: Hon found it the book's."""
    return state.get("status") == DONE and (state.get("grade") in GOOD or state.get("source") == OWN)


def partial_line(state, title):
    """AB-Q4's one plain line for a pair, or None: a grade of C or D (its cards are made without sentence audio), or
    passages the narrator skipped (their cards have no sentence audio)."""
    if state.get("status") != DONE:
        return None
    if state.get("grade") not in GOOD:
        return (f"「{title}」: its audiobook doesn't follow this book closely (grade {state.get('grade')}), so its cards "
                f"are made without sentence audio. Is it another edition?")
    skipped = len(state.get("unheard") or ())
    if skipped:
        return (f"「{title}」: its audiobook skips {skipped} passage{'s' if skipped != 1 else ''} of the book; cards from "
                f"{'them' if skipped != 1 else 'it'} have no sentence audio.")
    return None


_TIME = re.compile(r"(\d+):(\d\d):(\d\d)[,.](\d{1,3})\s*-->\s*(\d+):(\d\d):(\d\d)[,.](\d{1,3})")


def _seconds(h, m, s, ms):
    return int(h) * 3600 + int(m) * 60 + int(s) + int(ms.ljust(3, "0")) / 1000.0


def _blocks(text):
    """Each cue block of an SRT's text -> (its rows from its timing row on, the timing's match): the one block rule
    `srt_cues` and `lines_only` read by."""
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n")):
        lines = block.strip().split("\n")
        for i, line in enumerate(lines):
            m = _TIME.search(line)
            if m:
                yield lines[i:], m
                break


def srt_cues(path, rows=""):
    """[(start, end, text)] of an SRT (Anki Miner's: UTF-8), in order, each cue's rows joined by `rows`; [] when it
    can't be read."""
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            text = f.read()
    except OSError:
        return []
    return [(_seconds(*m.groups()[:4]), _seconds(*m.groups()[4:]), rows.join(lines[1:]).strip())
            for lines, m in _blocks(text)]


def lines_only(subtitle, words, folder):
    """RR-48HWFH: a copy of `subtitle` in `folder` (its own name, UTF-8) holding only the cues `words` start at — their
    `line_start`, which `split` took from this file's cues — each block's timing and rows as the file writes them,
    numbered again -> its path. Anki Miner parses every cue of the subtitle it is handed before it looks for a word
    (its first stage): a one-file audiobook's .srt is the whole book's, so every part's run parsed the whole book (the
    report: 4 words in 662 s). The same lines at the same times: the same cards and clips — a pressed word's cue says
    its line alone (`split`'s `says`). No word's cue in it, a file that isn't UTF-8, or a copy that can't be written:
    `subtitle` itself (sent whole, as before: slower, never wrong; a word with `says` isn't sent with it: `cut`)."""
    says = {round(float(w["line_start"]), 3): w["says"] for w in words if w.get("says")}
    starts = {round(float(w["line_start"]), 3) for w in words if w.get("line_start") is not None}
    if not starts:
        return subtitle
    try:
        with open(subtitle, encoding="utf-8-sig") as f:
            text = f.read()
    except (OSError, UnicodeError):
        return subtitle
    kept, found = [], set()
    for rows, m in _blocks(text):
        start = round(_seconds(*m.groups()[:4]), 3)
        if start in starts:
            kept.append(f"{rows[0]}\n{says[start]}" if start in says else "\n".join(rows))
            found.add(start)
    dest = os.path.join(folder, os.path.basename(subtitle))
    if found != starts or os.path.abspath(dest) == os.path.abspath(subtitle):
        return subtitle                     # (a word whose line isn't in it: never a copy missing a word's line)
    from app.connect import runfile
    tmp = f"{dest}.{os.getpid()}.tmp"
    try:
        os.makedirs(folder, exist_ok=True)
        with open(tmp, "w", encoding="utf-8", newline="\n") as f:
            f.write("".join(f"{n}\n{block}\n\n" for n, block in enumerate(kept, 1)))
        return runfile.replace_held(tmp, dest)
    except (OSError, ValueError):
        try:
            os.remove(tmp)
        except OSError:
            pass
        return subtitle


# L1 (LONGSENT-FIX s7): the subtitle markup Anki Miner strips before a card shows a line (its `clean_subtitle_text` /
# `strip_subtitle_markup`, v3.14.0, in its order): \N \n a break first, then an ASS override block, \h, a WebVTT
# timestamp, an HTML tag (a lone < kept), then an HTML entity read (&amp; -> &)
_NEWLINE = re.compile(r"\\[nN]")
_OVERRIDE = re.compile(r"\{\\[^}]*\}")
_BREAK = re.compile(r"\\[nNh]")
_STAMP = re.compile(r"<\d{2,}:\d{2}(?::\d{2})?\.\d{3}>")
_TAG = re.compile(r"""</?[A-Za-z][A-Za-z0-9:-]*(?:\s+(?:[^<>"']|"[^"]*"|'[^']*')*)?\s*/?>""")
# CONNECT-28 s1: where a cue's rows break, Anki Miner's card shows one space — it keeps the rows apart until it folds
# each run of white space to one (`clean_subtitle_text` -> `collapse_whitespace`, v3.14.0): a row break with the spaces
# at its rows' ends is one space on the card (a run inside a row is counted as it was: not a row's)
_ROW_BREAK = re.compile(r"\s*\n\s*")


def shown(text):
    """A cue's text as its card shows it: the markup Anki Miner strips out (`<i>`, `{\\an8}`, a colour…), punctuation
    and spaces kept — never part of the line's length (*Never longer than*) nor of the text it is matched by."""
    if "\\" in text:
        text = _BREAK.sub(" ", _OVERRIDE.sub("", _NEWLINE.sub(" ", text)))
    if "<" in text:
        text = _TAG.sub("", _STAMP.sub("", text))
    if "&" in text:
        text = html.unescape(text)
    return text


def clean(text):
    """The sync's normalisation: NFKC, letters and digits only (ruby, punctuation, spaces out)."""
    text = unicodedata.normalize("NFKC", str(text or ""))
    return "".join(ch for ch in text if unicodedata.category(ch)[0] in "LN").casefold()


def cues(state):
    """Every cue of a usable line-up, in the book's order: [Cue(audio, subtitle, start, end, clean text, the book's unit
    it is)] — only a file whose audio and subtitle are on this computer now (review B-3: an audiobook moved or away
    since is never sent: those words go as the book)."""
    out = []
    for f in state.get("files") or ():
        if f.get("status") != "synced" or not f.get("subtitle_file") or not f.get("audio_file") or \
                not os.path.isfile(f["audio_file"]) or not os.path.isfile(f["subtitle_file"]):
            continue
        units = f.get("units") or {}
        for n, (start, end, rows) in enumerate(srt_cues(f["subtitle_file"], "\n"), 1):
            text = shown(rows.replace("\n", "")).strip()     # L1: an own subtitle's markup counts for nothing (italics)
            card = _ROW_BREAK.sub(" ", shown(rows).strip()) if "\n" in rows else text    # s1: a row break, one space
            out.append(Cue(f["audio_file"], f["subtitle_file"], start, end, clean(text), units.get(str(n)), len(card)))
    return out


class Book:
    """A book's line-up cues (`cues`) indexed once (AUDIO-WASTE for *Add audio*'s `add_audio.place`; BOOK-ONCE moved it
    here, beside the cues, for Connect's pick `place` and *Card sound*'s audiobook step too): each text's cues, the
    texts joined (a cue's text holds no separator: only letters and digits, `clean`) with each one's start, the cues
    of MIN_CHARS or longer by their first MIN_CHARS characters, and each unit's first cue. Built in one pass over the
    cues; then a card or a word costs a dict look, one or two `str.find` over the joined text (C speed) and a look a
    MIN_CHARS window of its sentence — never a Python pass over the cues. `letters`: the texts with nothing between
    them (made at the first `beside`)."""

    def __init__(self, found):
        self.found, self.n = list(found), MIN_CHARS
        self.by_text, self.by_head, self.by_unit, self.starts, texts, at = {}, {}, {}, [], [], 0
        for k, cue in enumerate(self.found):
            text = cue.text or ""
            self.by_text.setdefault(text, []).append(k)
            if len(text) >= self.n:
                self.by_head.setdefault(text[:self.n], []).append(k)
            try:
                self.by_unit.setdefault(cue.unit, k)
            except TypeError:                   # (a damaged unit, a list: never the number a pick asks for)
                pass
            self.starts.append(at)
            texts.append(text)
            at += len(text) + 1
        self.joined, self.letters = "\n".join(texts), None

    def __len__(self):
        return len(self.found)

    def holders(self, want, more=True):
        """The cues whose text holds `want` (never empty, no separator) — the first's index and whether a second
        exists: (k, more) or None (`more=False`: the first alone, no second look: (k, False))."""
        pos = self.joined.find(want)
        if pos < 0:
            return None
        k = bisect.bisect_right(self.starts, pos) - 1
        if not more:
            return k, False
        nxt = self.starts[k + 1] if k + 1 < len(self.starts) else len(self.joined)
        return k, self.joined.find(want, nxt) >= 0

    def beside(self, want, sides):
        """SHORT-LINE: the one cue saying the clean line `want` where the cues go on as the line's own text does
        (`sides`: the clean letters [before, after] it): on both sides, else on one of BESIDE letters (the other's
        passage skipped, or written otherwise) -> its index, or None: nowhere, at two places, over two cues."""
        if self.letters is None:
            self.letters = self.joined.replace("\n", "")

        def only(before, after):                # where `want` starts there; None: not said, -1: at two places
            said = before + want + after
            at = self.letters.find(said) if len(said) >= self.n else -1
            return None if at < 0 else -1 if self.letters.find(said, at + 1) >= 0 else at + len(before)
        before, after = sides
        at = only(before, after) if want else -1
        if at is None:
            one = {only(*side) for side in ((before, ""), ("", after)) if len("".join(side)) >= BESIDE} - {None}
            at = one.pop() if len(one) == 1 else -1
        if at < 0:
            return None                         # (cue k's letters start at starts[k] - k: a separator a cue)
        k = bisect.bisect_right(range(len(self.starts)), at, key=lambda n: self.starts[n] - n) - 1
        return k if at + len(want) <= self.starts[k] - k + len(self.found[k].text) else None

    def inside(self, want):
        """The cues of MIN_CHARS or longer whose text sits inside `want` (each cue of a head `want` holds looked at
        once) -> {cue index}."""
        n, seen, out = self.n, set(), set()
        for head in {want[i:i + n] for i in range(len(want) - n + 1)}:
            for k in self.by_head.get(head, ()):
                if k not in seen:
                    seen.add(k)
                    if self.found[k].text in want:
                        out.add(k)
        return out


def place(line_text, spelling, found, unit=None, sides=None):
    """The cue a word's card is cut from -> a Cue, or None (its sentence wasn't heard: the book's card, no clip). The
    book's unit the pick knows (`unit`, Anki Miner's own index: the sync's `cues[].index`) names it when its cue holds
    the word. Else its sentence (`line_text`) is a cue, or holds one / sits inside one (MIN_CHARS or longer: a short
    line is only ever its own cue), and that cue holds the word as written (`spelling`) — the one cue of the sentence
    that does (review B-14: two of its cues holding it, 人 in 人間 and in 人, is no answer): never a neighbour's clip.
    The sentence's cues are the ones its ▶ plays (`_stretch`, LINEUP-CUT): short ones too, and those after a short one —
    its long cues looked at first, its short ones only when none of those holds the word (`_holding`).
    SHORT-LINE: `sides` (the pick's: the text's letters [before, after] the line) names its place first (`Book.beside`):
    the speech a line under MIN_CHARS is said in, the right place of a line said twice. Where it names none, such a short
    line has no cue (another place's 「はい」 is never its clip); a longer one is looked for as before.
    The book's first cue that answers decides, as a walk in the book's order would. `found`: the book's cues, or their
    `Book` (BOOK-ONCE: a caller placing many words builds it once, as `split` does)."""
    hold = clean(spelling)
    book = found if isinstance(found, Book) else Book(found)
    if isinstance(unit, int) and not isinstance(unit, bool):
        k = book.by_unit.get(unit)
        if k is not None and (not hold or hold in book.found[k].text):
            return book.found[k]
    want = clean(line_text)
    k = _first(book, want, sides)
    if k is None:
        return None
    cue = book.found[k]
    if want in cue.text:                        # (a short line's cue is that line, or the one its sides name)
        return cue if not hold or hold in cue.text else None
    return _holding(_stretch(book, _near(book, want)[0]), hold)            # (k's place: `_first`'s answer)


def letters_beside(text, at, end):
    """SHORT-LINE: the letters [before, after] text[at:end], BESIDE a side (fewer at the text's ends) — `pick`'s `sides`
    for a line whose place in its own text is known (the journey's ▶)."""
    out = []
    for step in (-1, 1):
        n = 2 * BESIDE
        while True:                             # (a row of marks holds no letter: a wider look, each twice the last)
            piece = text[max(0, at - n):at] if step < 0 else text[end:end + n]
            said = clean(piece)
            if len(said) >= BESIDE or len(piece) < n:
                break
            n *= 2
        out.append(said[-BESIDE:] if step < 0 else said[:BESIDE])
    return out


def known_place(book, want, sides):
    """SHORT-LINE's one rule for a line whose neighbours are known (`sides`; none: (None, False)) -> (the index of the
    one cue `Book.beside` names, or None; is that the whole answer?): a line under MIN_CHARS with no such place has no
    cue, another place's 「はい」 is never its clip; a longer one is then looked for by its own words."""
    if not sides:
        return None, False
    k = book.beside(want, sides)
    return k, k is not None or len(want) < MIN_CHARS


def _first(book, want, sides=None):
    """`place`'s look: the index of the cue that says the clean line `want` -> an index or None. Its own place first,
    where its `sides` are known (`known_place`); else by its words. LINEUP-NEAREST: the
    book's first place that says it and nothing else — a cue that is it, or its cues in a row (a cue inside it,
    MIN_CHARS or longer, with the cues around it saying the rest); else the first cue holding it (MIN_CHARS or longer:
    the line with another's words); else, of the cues inside it, the one whose neighbours say the most of it
    (`_near`), when one place does. Never a cue only because it comes first in the book — a name said alone chapters
    before the line, another line that holds the line's words before the line's own cue —, and two places each saying
    only the same part of it are no answer: no clip rather than another line's."""
    if not want:
        return None
    k, settled = known_place(book, want, sides)
    if settled:
        return k
    whole = []                                  # the first cue that is it, the first of its cues in a row
    exact = book.by_text.get(want)
    if exact:
        whole.append(exact[0])
    best = _near(book, want)
    if best and best[0][1] - best[0][0] == len(want):
        whole.append(best[0][2][0])
    if whole:
        return min(whole)
    held = book.holders(want, more=False) if len(want) >= MIN_CHARS else None
    if held is not None:
        return held[0]
    return best[0][2][0] if len(best) == 1 else None


def _near(book, want):
    """LINEUP-NEAREST: where the clean line `want` is said over cues -> the best places, in the book's order:
    [(a, b, ks, lo, hi)] — the part of `want` its stretch says ([a, b)), the stretch's cues inside it (MIN_CHARS or
    longer, in order: the first is `_first`'s answer) and its first and last cue (any length: `span` plays lo to hi; a
    card is cut from one cue of lo..hi: `_stretch`). A stretch: a cue inside `want` (MIN_CHARS or longer) with the cues next
    to it in its own audio file (any length) that go on saying `want`'s letters before and after it, in order. The best
    say the most of it. A look per cue inside it (`Book.inside`) and each step a cue's letters: never a pass over the
    book."""
    found, places = book.found, {}
    for k in sorted(book.inside(want)):
        text, audio, at, top = found[k].text, found[k].audio, want.find(found[k].text), None
        while at >= 0:                          # (each place the cue's letters sit in the line)
            a, b, lo, hi = at, at + len(text), k, k
            while lo > 0 and found[lo - 1].audio == audio and found[lo - 1].text and \
                    want.endswith(found[lo - 1].text, 0, a):
                lo -= 1
                a -= len(found[lo].text)
            while hi + 1 < len(found) and found[hi + 1].audio == audio and found[hi + 1].text and \
                    want.startswith(found[hi + 1].text, b):
                hi += 1
                b += len(found[hi].text)
            if top is None or b - a > top[1] - top[0]:
                top = (a, b, lo, hi)
            at = want.find(text, at + 1)
        places.setdefault(top[2:], (top[0], top[1], [], top[2], top[3]))[2].append(k)    # (sorted: in order)
    most = max((b - a for a, b, *_rest in places.values()), default=0)
    return sorted((p for p in places.values() if p[1] - p[0] == most), key=lambda p: p[2][0])


def _stretch(book, p):
    """A place of `_near`'s -> its cues, first to last, any length, in one audio file: what `span` plays and the cues a
    card is cut from (LINEUP-CUT: a short cue between two long ones never ends the line's cues — a word said after one
    is cut from its own cue, as the ▶ plays it)."""
    return book.found[p[3]:p[4] + 1]


def _holding(found, hold):
    """The one cue of a sentence's cues (`found`, in order) a card for the clean word `hold` is cut from -> a Cue or
    None — its cues MIN_CHARS or longer first, its short ones only when none of those holds it (a short first clause
    never takes a word its sentence's long cue says too: 疲れた背中, then その背中が); two at either step is no answer (B-14,
    never a guess). No word (`hold` empty): its one long cue (none: its one short one). Connect's pick (`place`) and *Add audio* / *Card sound*
    (`add_audio.place`) both cut by it."""
    for long in (True, False):                  # (two steps over one sentence's cues: a handful)
        hits = [c for c in found if (len(c.text) >= MIN_CHARS) == long and (not hold or hold in c.text)]  # vet: ok
        if hits:
            return hits[0] if len(hits) == 1 else None
    return None


def span(line_text, found, hear=None, sides=None):
    """BOOK-PLAY (the journey's ▶ on a book's line): where the narrator says the book's line `line_text` -> (audio file,
    start, end) or None — `place`'s look with no word to hold: the cue that is the line or holds it, else the line's
    own cues in a row from the first's start to the last's end, in the first's audio file (a row never runs on into the
    next file). LINEUP-CUE (Sonic, 2026-12-17, by ear): the line's whole cues around its run of long ones join it with
    their own times (a short first clause cut at a comma, a short cue between: exact, no guess); a first (last) part said
    in a cue it shares with the sentence before (after) starts where its letters fall in that cue, moved to the pause
    there (`hear`, `pauses`), else at the letters' share alone. A line the line-up doesn't say (`said` False) has none.
    PLAY-PLACE: `sides` (`letters_beside`: the letters beside it in its own text) — the cue its card is
    cut from, as `place`.
    `found`: the book's `Book` (built once for every line asked), or its cues. `hear(audio, start, end)` -> the pauses
    heard there ([(start, end)] s), or None (nothing to hear with): `listener()`; None: the letters alone."""
    book = found if isinstance(found, Book) else Book(found)
    want = clean(line_text)
    k = _first(book, want, sides)
    if k is None:
        return None
    cue = book.found[k]
    if want in cue.text:
        return cue.audio, cue.start, cue.end
    a, b, _ks, lo, hi = _near(book, want)[0]    # (`_first`'s place: the first of the best, its first cue `k`)
    return cue.audio, _head(book, lo, want[:a], hear), _tail(book, hi, want[b:], hear)


# A shared cue (LINEUP-CUE, Sonic's pick by ear, 2026-12-17: "d"): the letters' share of the cue (the line's part of
# its time) is the estimate; the pause nearest the sentence's edge moves it there — the longest pause of PAUSE_MIN or
# more within PAUSE_NEAR of it, inside the cue with the line's own speech beyond it, the clip starting PAUSE_LEAD before
# that speech (ending PAUSE_LEAD after the line's last sound). No pause there, or nothing to hear with (Anki Miner's
# ffmpeg missing): the estimate itself, no lead. Loudness only (no speech model): a frame VOICED_DB over the passage's
# quiet floor (its FLOOR_PCT percentile) is speech.
PAUSE_MIN = 0.15
PAUSE_NEAR = 1.5
PAUSE_LEAD = 0.05
VOICED_DB = 15.0
FLOOR_PCT = 10
RATE, HOP = 16000, 160                          # 10 ms frames
PAUSE_TIMEOUT = 5.0                             # one read (a few seconds of audio: ~0.2 s seen)


def _head(book, lo, head, hear=None):
    """`span`'s start for a line whose stretch of whole cues starts at cue `lo` and whose clean `head` (what is left of
    it before) is the end of the cue before, in the same audio file (the shared cue); else cue `lo`'s start."""
    c = book.found[lo - 1] if head and lo > 0 else None
    if c is None or c.audio != book.found[lo].audio or not c.text.endswith(head):
        return book.found[lo].start
    guess = c.start + (c.end - c.start) * (len(c.text) - len(head)) / len(c.text)
    # (the pause before the line's first sound, with speech after it inside the cue: never before the cue)
    near = [g for g in _gaps(hear, c, guess) if g[1] < c.end - PAUSE_MIN]
    return max(near, key=_long)[1] - PAUSE_LEAD if near else guess


def _tail(book, hi, tail, hear=None):
    """`span`'s end: `_head`'s look the other way (the line's `tail` the start of the cue after `hi`)."""
    c = book.found[hi + 1] if tail and hi + 1 < len(book.found) else None
    if c is None or c.audio != book.found[hi].audio or not c.text.startswith(tail):
        return book.found[hi].end
    guess = c.start + (c.end - c.start) * len(tail) / len(c.text)
    near = [g for g in _gaps(hear, c, guess) if g[0] > c.start + PAUSE_MIN]
    return max(near, key=_long)[0] + PAUSE_LEAD if near else guess


def _long(gap):
    return gap[1] - gap[0]


def _gaps(hear, c, guess):
    """The pauses heard in cue `c` within PAUSE_NEAR of `guess`, each cut to the cue, PAUSE_MIN or longer -> [(a, b)]."""
    if hear is None:
        return []
    try:
        heard = hear(c.audio, c.start, c.end) or ()
        lo, hi = max(c.start, guess - PAUSE_NEAR), min(c.end, guess + PAUSE_NEAR)
        cut = [(max(a, c.start), min(b, c.end)) for a, b in heard if b > lo and a < hi]
        return [g for g in cut if g[1] - g[0] >= PAUSE_MIN]
    except Exception:                           # (a damaged answer: the letters alone)
        return []


def pauses(samples, t0=0.0):
    """The pauses in mono 16-bit `samples` (RATE a second) that start at `t0` s -> [(start s, end s)]: runs of 80 ms or
    more of frames under the voiced line (the passage's FLOOR_PCT percentile loudness + VOICED_DB; 30 ms smoothing)."""
    n = len(samples) // HOP
    if not n:
        return []
    raw = []
    for i in range(n):
        frame = samples[i * HOP:(i + 1) * HOP]
        raw.append(10 * math.log10(sum(x * x for x in frame) / (HOP * 32768.0 ** 2) + 1e-10))
    e = [sum(raw[max(0, i - 1):i + 2]) / len(raw[max(0, i - 1):i + 2]) for i in range(n)]   # (the ends: their own two)
    voiced = sorted(e)[min(n - 1, n * FLOOR_PCT // 100)] + VOICED_DB
    out, run = [], None
    for i, v in enumerate(x < voiced for x in e):
        if v and run is None:
            run = i
        elif not v and run is not None:
            if i - run >= 8:
                out.append((t0 + run * HOP / RATE, t0 + i * HOP / RATE))
            run = None
    if run is not None and n - run >= 8:
        out.append((t0 + run * HOP / RATE, t0 + n * HOP / RATE))
    return out


def listener(settings=None):
    """`span`'s `hear` for the journey's ▶: the pauses in an audio file's stretch, read with Anki Miner's own ffmpeg
    (`clips._binaries`: no ffmpeg of Surasura's own) a second either side for the quiet floor — looked for once, at
    the first shared cue (a render with none never looks); each stretch read once (a cue shared by two lines: the
    tail of one, the head of the next); None from it when Anki Miner isn't installed or the audio can't be read —
    after a read that failed, none is tried again (a stuck ffmpeg costs one PAUSE_TIMEOUT, never one a line)."""
    found, heard = [], {}

    def hear(audio, start, end):
        if not found:
            found.append(_ffmpeg(settings))
        if (audio, start, end) in heard or not found[0]:
            return heard.get((audio, start, end))
        lo = max(0.0, start - 1.0)
        try:
            raw = subprocess.run([found[0], "-v", "error", "-ss", f"{lo:.3f}", "-t", f"{end + 1.0 - lo:.3f}",
                                  "-i", audio, "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
                                 stdin=subprocess.DEVNULL, capture_output=True, timeout=PAUSE_TIMEOUT, check=True,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout
        except (OSError, subprocess.SubprocessError):
            found[0] = None
            return None
        samples = array.array("h")
        samples.frombytes(raw[:len(raw) // 2 * 2])
        if sys.byteorder != "little":
            samples.byteswap()
        heard[audio, start, end] = pauses(samples, lo)
        return heard[audio, start, end]
    return hear


def _ffmpeg(settings=None):
    """Anki Miner's bundled ffmpeg, or None."""
    try:
        from app.connect import anki_miner, clips
        if settings is None:
            from app import settings_manager
            settings = settings_manager.load_settings()
        found = clips._binaries(anki_miner.find(settings))
        return found[0] if found else None
    except Exception:
        return None


# Kyou-PB: what a paired book's usable line-up says, by `place`'s own rule for a line — its cues' clean texts (`lines`:
# a line that is a cue), the same apart (`said`: a line inside one cue; the separator is never a letter, so a line never
# spans two) and its long cues by their first MIN_CHARS (`heads`: a line holding one) — read by the sentence dial's `heard`
Reach = namedtuple("Reach", "lines said heads")
_REACH = {}             # key -> (its state's files and their stamps, its Reach): a book's cues read once while unchanged


def stamps(paths):
    """Each path's (path, size, mtime ns) — (path, None, None) for one not there —: a line-up's files as they stand, the
    one stamp `reach`'s memo and the journey's book lines (`play.book_lines`) compare."""
    out = []
    for p in paths:
        try:
            st = os.stat(p)
            out.append((p, st.st_size, st.st_mtime_ns))
        except (OSError, ValueError):
            out.append((p, None, None))
    return tuple(out)


def reach(audiobook, own=None):
    """Kyou-PB: can a paired book's line-up give its lines the narrator's clip? `audiobook`: the audiobook's record
    (its `book`, `files`, `lineup` mark, `transcript`) -> None (no: its audio away — a source offline, a file gone —,
    *Keep them together*, nothing lined up, a line-up graded C or D, given up after TRIES, *Not now* to the speech
    model), a `Reach` (lined up, usable — its own timed subtitle's line-up too: a line gets a clip only where the
    line-up says it, `said`), or True (not lined up yet — the part's job lines it up first —, or its own timed subtitle
    that Hon found the book's, not lined up yet). The line-up's own exits that the record and the disk answer
    (`runner.Steps.lineable`'s; Anki Miner is never asked). Read only. `own` (AUDIOBOOK-PLAY): the audiobook's own
    timed subtitle as Connect cuts the book's cards from it (`runner.own_lineup`) — the line-up read in place of the
    one written (Connect never writes that one down)."""
    got = (own_key(own), own) if own is not None else _gate(audiobook)
    if not isinstance(got, tuple):
        return got
    key, state = got
    held = [f for f in state.get("files") or () if isinstance(f, dict)]
    stamp = (repr(held), stamps([str(f.get(k) or "") for f in held for k in ("audio_file", "subtitle_file")]))
    kept = _REACH.get(key)
    if kept is None or kept[0] != stamp:
        texts = [c.text for c in cues(state) if c.text]
        heads = {}
        for t in texts:
            if len(t) >= MIN_CHARS:
                heads.setdefault(t[:MIN_CHARS], set()).add(t)
        kept = _REACH[key] = (stamp, Reach(frozenset(texts), "\n".join(texts), heads) if texts else None)
    return kept[1]


def own_key(state):
    """AUDIOBOOK-PLAY: an own line-up's (`own`) key for the readers that keep a line-up by its key: the pair's, else
    its subtitle's path (a pair with no key yet)."""
    return state.get("key") or "own\0" + str(((state.get("files") or [{}])[0]).get("subtitle_file") or "")


def _gate(audiobook):
    """`reach`'s answer from the record and the disk alone, no cue read: None or True (as `reach` gives them), or
    (the pair's key, its usable line-up's state) where `reach` reads its cues."""
    from app import audiobooks
    files = [f for f in audiobook.get("files") or () if isinstance(f, str) and f]
    book = audiobook.get("book") if isinstance(audiobook.get("book"), dict) else {}
    key = book.get("key") if isinstance(book.get("key"), str) and book.get("key") else None
    if not files or not all(os.path.isfile(f) for f in files):
        return None
    mark = audiobook.get("lineup") if isinstance(audiobook.get("lineup"), dict) else {}
    if mark.get("key") == key and mark.get("status") == "kept":
        return None
    timing = len(files) == 1 and audiobooks.transcript_use(audiobook) == audiobooks.TIMING
    if not timing and (key is None or (mark.get("key") == key and mark.get("status") == "none")):
        return None
    state = read(key) if key is not None else {}
    status = state.get("status")
    if status == DONE and (usable(state) or not timing):
        return (key, state) if usable(state) else None
    if timing:
        return True
    if status == NONE or (status in (FAILED, NO_MODEL) and (state.get("tries") or 0) >= TRIES):
        return None
    return None if answer() == "no" else True


def lined(audiobook):
    """BOOK-PLAY: a paired book's usable line-up, where `reach` gives a `Reach` -> (its key, its state with the
    record's audio files over the state's, by place, as `runner.Steps.lined_up` hands them), else None — the record's
    and the disk's answer alone, never a cue read (the journey's render reads cues only for a line its memo lacks)."""
    got = _gate(audiobook)
    if not isinstance(got, tuple):
        return None
    key, state = got
    record = [f for f in audiobook.get("files") or () if isinstance(f, str) and f]
    files = [dict(f, audio_file=record[k] if k < len(record) else f.get("audio_file"))
             for k, f in enumerate(state.get("files") or ()) if isinstance(f, dict)]
    return key, dict(state, files=files)


def said(found, line_text):
    """Kyou-PB: does the usable line-up `found` (a `Reach`) say the book's line `line_text`, by `place`'s rule for a
    line — a cue of its own, inside one cue (MIN_CHARS or longer), or holding a cue MIN_CHARS or longer? A line it
    doesn't say gets no clip (`place` finds no cue for it): a chapter outside the audiobook's reach, a passage the
    narrator skipped. (Which cue of a line holds the card's word is the cut's own question, `place`'s.)"""
    want = clean(line_text)
    if not want:
        return False
    if want in found.lines or (len(want) >= MIN_CHARS and want in found.said):
        return True
    return any(want.startswith(t, i) for i in range(len(want) - MIN_CHARS + 1)
               for t in found.heads.get(want[i:i + MIN_CHARS], ()))


def crowded(cue, word):
    """CARD-SENT: would the card cut from `cue` hold another new word? A cue can't be cut, so its card holds all it
    says: more letters around the word's sentence than pick's `room` ([before, after]) allows reach a sentence with a
    new word. A cue that is the sentence or a piece of it never; a word picked before `room` was kept is not judged."""
    room, want = word.get("room"), clean(word.get("line_text"))
    at = cue.text.find(want) if want and room else -1
    # (a short line may be there twice, はい、はい: each side as wide as it can be, never too narrow)
    return at >= 0 and (cue.text.rfind(want) > room[0] or len(cue.text) - at - len(want) > room[1])


def split(words, state, cap=0):
    """A book's picked words cut from its line-up -> ({(audio, subtitle): [word, …]}, [the rest]): each word placed
    (`place`, its spelling as the line writes it) goes as its file's audio episode, its `line_start` the cue's start;
    a word not placed, or every word of a line-up not `usable`, goes as the book. `cap` (*Never longer than*, the
    learner's max_chars; 0 none; LONGSENT-FIX, Sonic's C2 12-11): a word whose own sentence (`line_text`) is within
    it but whose cue runs past it (the cue is Anki Miner's whole unit, a 「…」 speech of several sentences) goes as
    the book too — Anki Miner cuts that card to the sentence (#148), with no sentence audio. A sentence past the cap
    itself keeps its clip (no shorter card as the book: the pick's own fallback). A cue that holds another new word
    beside the word's sentence (`crowded`) is not used: that word goes as the book too (CARD-SENT).

    CARD-DRILL: a line pressed on the journey (pick's `pressed`) is its card's whole text, as the page writes it. Its cue
    keeps its times and says that line alone (`says`: the narrator's clip may say a few known words more, the text
    never); a cue that holds only a piece of the line goes as the book."""
    groups, rest = {}, []
    found = Book(cues(state)) if usable(state) else []       # (indexed once for every word)
    for word in words:
        cue = place(word.get("line_text"), word.get("surface") or word.get("orth") or word.get("word"), found,
                    word.get("unit_index"), word.get("sides")) if found else None
        if cue is None or crowded(cue, word) or (cap and cue.size is not None and word.get("line_text") and
                                                 cue.size > cap >= len(word["line_text"])):
            rest.append(word)
            continue
        says = {}
        if word.get("pressed"):
            if clean(word["line_text"]) not in cue.text:
                rest.append(word)
                continue
            says = {"says": " ".join(word["line_text"].splitlines()).strip()}
        groups.setdefault((cue.audio, cue.subtitle), []).append(
            dict(word, line_start=cue.start, line_end=cue.end, line_expansion=[0, 0], line_skip=[], **says))
    return groups, rest


def cut(words, state, folder, cap=0):
    """`split`, each file's words with the copy of its subtitle Anki Miner is handed (`lines_only`, one folder a file in
    `folder`) -> ({(audio, that copy): [word, …]}, [the rest]). A word whose cue says its line alone (`says`) with no
    such copy to write goes as the book (CARD-DRILL): the subtitle itself would put the whole speech on its card."""
    groups, rest = split(words, state, cap=cap)
    out, rest = {}, list(rest)
    for n, ((audio, subtitle), ws) in enumerate(groups.items(), 1):
        copy = lines_only(subtitle, ws, os.path.join(folder, str(n)))
        if copy == subtitle:
            back = {(w["word"], w.get("reading")) for w in ws if w.get("says")}
            rest += [w for w in words if (w["word"], w.get("reading")) in back]
            ws = [w for w in ws if not w.get("says")]
        if ws:
            out[(audio, copy)] = ws
    return out, rest


# --------------------------------------------------------------------------- #
# The spot-check (AB-Q5)
# --------------------------------------------------------------------------- #
def overlap(said, heard):
    """How much of the subtitle's lines (`said`) the speech model heard (`heard`), in order: the share of `said`'s clean
    characters in matching runs (`difflib`, no junk heuristic)."""
    a, b = clean(said), clean(heard)
    if not a:
        return 0.0
    matcher = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return sum(block.size for block in matcher.get_matching_blocks()) / len(a)


def samples(lines, n=SAMPLES):
    """Where a subtitle is heard: n places at 1/(n+1)… of its lines, each the first line from there of SAMPLE_CHARS
    clean characters or more, one line alone -> [(its start, 0 lines after it, its text)]."""
    long_enough = [k for k, line in enumerate(lines) if len(clean(line[2])) >= SAMPLE_CHARS]
    if not long_enough:
        return []
    picks = []
    for k in range(1, n + 1):
        at = (len(lines) * k) // (n + 1)
        found = next((i for i in long_enough if i >= at), long_enough[-1])
        if found not in picks:
            picks.append(found)
    return [(lines[at][0], 0, lines[at][2]) for at in sorted(picks)]


def spot_key(audio, subtitle, offset=0.0):
    """The spot-check's key: the subtitle's bytes and the audio file's (or video's) size and time (either changed:
    checked again), and the shift its lines are cut at when there is one (a video's tsubasa offset: another shift is
    another check)."""
    digest = hashlib.sha256()
    try:
        with open(subtitle, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
        st = os.stat(audio)
    except OSError:
        return None
    return f"{SPOT_RULE}-{digest.hexdigest()[:24]}-{st.st_size}-{st.st_mtime_ns}" + (
        f"-o{float(offset):.3f}" if offset else "")


def release_key(video):
    """Michi-T1: the release a video's audio track comes from -> its verdicts' key, or None. The episodes of one release
    share their audio track (a dub or another language's track is the release's, never one episode's), so one of them
    heard answers for all: the same folder, the same release group in the name (`episode_names.identity`'s `group`: its
    leading `[tag]`, the name before the episode marker, the folder), show, season and special, the same extension (an
    `.mkv` and an `.mp4` of one episode in a folder are two releases) and a dub's mark or none (`dubbed`). Another
    folder, group or layout of names is checked again."""
    from app import episode_names
    if not video:
        return None
    path = os.path.abspath(str(video))
    where, name = os.path.split(path)
    if not name:
        return None
    n = episode_names.identity(name, os.path.basename(where))
    parts = [os.path.normcase(where), list(n.group), n.key[0], n.key[1], str(n.key[4]),
             os.path.splitext(name)[1].casefold(), episode_names.dubbed(name)]
    # ASCII escapes: any name NTFS holds (a lone surrogate too) hashes, never raises
    digest = hashlib.sha256(json.dumps(parts).encode("ascii")).hexdigest()
    return f"{SPOT_RULE}-release-{digest[:24]}"


# Michi-T1: a release heard beside the mining reads and writes `spot.json` on its own thread — every read and write
# here holds this (Windows refuses `os.replace` onto a file another thread has open)
_SPOT_WRITE = threading.Lock()


def _spot_entry(key):
    """`spot.json`'s record for `key` ({} none, or not a record)."""
    if not key:
        return {}
    with _SPOT_WRITE:
        kept = (_read_json(os.path.join(root(), SPOT)) or {}).get(key)
    return kept if isinstance(kept, dict) else {}


def spot_kept(key):
    return _spot_entry(key).get("verdict")


def _keep_spot(key, verdict, shares, more=None):
    path = os.path.join(root(), SPOT)
    with _SPOT_WRITE:
        kept = _read_json(path) or {}
        kept[key] = dict({"verdict": verdict, "shares": [round(s, 3) for s in shares], "at": time.time()},
                         **(more or {}))
        _write_json(path, kept)


def _stamp(path):
    try:
        st = os.stat(path)
    except (OSError, ValueError):
        return None
    return [st.st_size, st.st_mtime_ns]


def keep_release(key, verdict, video, subtitle, offset=0.0):
    """Keep a release's verdict, heard from `video` (its episode's own verdict, kept by `spot_check`, gives the
    shares): which video, and its size and time, kept with it (`release_kept`)."""
    own = spot_key(video, subtitle, offset)
    shares = _spot_entry(own).get("shares")
    try:
        _keep_spot(key, verdict, shares if isinstance(shares, list) else (),
                   {"of": own, "video": os.path.abspath(video), "stamp": _stamp(video)})
    except (OSError, ValueError, TypeError) as e:     # unwritable, or a name JSON can't hold: heard again later
        import logging
        logging.getLogger("surasura-cli").info("Connect couldn't keep a release's verdict (%s)", e)


def release_kept(key):
    """A release's kept verdict, while the video it was heard from is as it was then (its size and time): a release
    replaced under the same names, or the episode heard gone, is heard again -> MATCHED / NOT_MATCHED / None."""
    kept = _spot_entry(key)
    video = kept.get("video")
    if not isinstance(video, str) or kept.get("stamp") is None or _stamp(video) != kept["stamp"]:
        return None
    return kept.get("verdict")


def listen_key(video, subtitle, model, program=None):
    """RR-FIX: a raw video's listen (tsubasa's `--vad`, `fit_check._listen`) -> its key in `spot.json`: `spot_key`'s
    (the subtitle's bytes, the video's size and time), the whisper model's name and tsubasa's own file (its size and
    time: an update listens again) — any of them changed, it is heard again. None when a file can't be read."""
    key = spot_key(video, subtitle)
    if not key:
        return None
    built = _stamp(program) if program else None
    ear = "-".join(map(str, built)) if built else os.path.basename(str(program or ""))
    return f"listen-{key}-{os.path.basename(str(model or ''))}-{ear}"


def listen_kept(key):
    """The kept answer of a listen (`keep_listen`) -> tsubasa's answer (a dict), or None."""
    answer = _spot_entry(key).get("answer")
    return answer if isinstance(answer, dict) else None


def keep_listen(key, answer):
    """Keep tsubasa's answer on a raw video's speech: minutes of listening, never asked twice for one episode."""
    try:
        _keep_spot(key, answer.get("outcome"), (), {"answer": answer})
    except (OSError, ValueError, TypeError) as e:     # unwritable: listened to again next time
        import logging
        logging.getLogger("surasura-cli").info("Connect couldn't keep what it heard in a video (%s)", e)


def spot_check(miner, language, profile, audio, subtitle, timeout=SPOT_TIMEOUT, offset=0.0):
    """(`_spot_check`, its run folder removed after: the clips and transcripts are Anki Miner's for the caller to
    delete — review B-22.)"""
    import shutil
    try:
        return _spot_check(miner, language, profile, audio, subtitle, timeout, offset)
    finally:
        shutil.rmtree(folder("spot-" + ((spot_key(audio, subtitle, offset) or "x").split("-", 1)[-1])[:24]),
                      ignore_errors=True)


def heard_lines(subtitle, language, video=False):
    """The lines a spot-check may listen at -> [(start s, end s, text)]: an audio file's SRT as Anki Miner writes it
    (`srt_cues`); a video's subtitle in any of its formats, read as the pick reads it (`cues.read`), less what is no
    speech of its own: a song line (sung over music, no measure of the speech), a line in another script (a sign) and
    a line shown again."""
    if not video:
        return srt_cues(subtitle)
    from app import cues
    try:
        read = cues.read(subtitle, language)
    except (OSError, ValueError, UnicodeError):
        return []
    return [(cues.seconds(c.start), cues.seconds(c.end), c.text) for c in read if c.counted and not c.sung]


def hear(miner, language, profile, files, where, timeout=SPOT_TIMEOUT):
    """Anki Miner's `transcribe` for `files`, all in one call (its model loads once) -> what it heard in each, in
    `files`' order: the text, "" (it listened and wrote nothing), or None (a None file, or one it couldn't listen to).
    Its jobs file and run folder go in `where`. Raises AnkiMinerError for a refusal of the whole call (SETUP_ERROR: no
    speech model). The spot-check's listening, and the AI voice's listen-back (Iro-P)."""
    from app.connect import anki_miner
    out = [None] * len(files)
    if not any(files):
        return out
    run_dir = os.path.join(where, "run")
    os.makedirs(run_dir, exist_ok=True)
    job = {"schema": 1, "run_dir": run_dir, "language": language,
           "episodes": [{"run_id": f"heard-{k}", "audio_file": os.path.abspath(f)} for k, f in enumerate(files, 1) if f]}
    if profile:
        job["profile"] = profile
    path = os.path.join(where, "transcribe.json")
    _write_json(path, job)
    verdict = anki_miner.api(miner, ["transcribe", path], timeout=timeout, look_up=True)
    if not verdict.get("runs") and not verdict.get("ok"):
        anki_miner._result(verdict)             # SETUP_ERROR (no speech model) and the like: raised
    runs = {r.get("run_id"): r for r in verdict.get("runs") or () if isinstance(r, dict)}
    for k, f in enumerate(files, 1):
        run = runs.get(f"heard-{k}")
        if not f or run is None or not run.get("ok"):
            continue
        made = _read_json(os.path.join(run_dir, f"heard-{k}", os.path.basename(str(run.get("file") or "")))) or {}
        out[k - 1] = "".join(t for _s, _e, t in srt_cues(made["subtitle_file"])) \
            if isinstance(made.get("subtitle_file"), str) else ""
    return out


def _spot_check(miner, language, profile, audio, subtitle, timeout=SPOT_TIMEOUT, offset=0.0):
    """AB-Q5: is `subtitle` timed to `audio`? SAMPLES places of it cut from the audio (`media`, one call) and heard
    (`transcribe`, one call), each compared with its lines (`overlap`): MATCHES of them at MATCH or more → MATCHED,
    else NOT_MATCHED; kept per `spot_key`. -> MATCHED / NOT_MATCHED, or None (it couldn't be checked now: a call
    refused or failed — asked again at the next look). Raises AnkiMinerError `setup` when Anki Miner has no speech
    model (the caller asks for it)."""
    from app.connect import anki_miner
    key = spot_key(audio, subtitle, offset)
    kept = spot_kept(key)
    if kept in (MATCHED, NOT_MATCHED):
        return kept
    video = not anki_miner.is_audio(audio)
    places = samples(heard_lines(subtitle, language, video))
    if not places:
        return None
    where = folder("spot-" + ((key or "x").split("-", 1)[-1])[:24])
    os.makedirs(where, exist_ok=True)
    run_dir = os.path.join(where, "run")
    os.makedirs(run_dir, exist_ok=True)
    base = {"schema": 1, "run_dir": run_dir, "language": language}
    if profile:
        base["profile"] = profile
    # a video's lines are cut at the shift its fit-check found (`subtitle_offset`), as its cards would be
    episode = {"run_id": "spot", ("video_file" if video else "audio_file"): os.path.abspath(audio),
               "subtitle_file": os.path.abspath(subtitle),
               "lines": [{"line_start": start, "line_expansion": [0, after]} for start, after, _t in places]}
    if offset:
        episode["subtitle_offset"] = float(offset)
    media = dict(base, episodes=[episode])
    path = os.path.join(where, "media.json")
    _write_json(path, media)
    # a look-up for the job's *Stop* (review B-16): nothing here writes anything but its run folder, so a press ends it
    verdict = anki_miner.api(miner, ["media", path], timeout=timeout, look_up=True)
    run = next((r for r in verdict.get("runs") or () if isinstance(r, dict) and r.get("run_id") == "spot"), None)
    if run is None or not run.get("ok"):
        if not verdict.get("runs"):
            anki_miner._result(verdict)     # a refusal of the whole call (BUSY never: `media` takes no lock): raised
        return None
    cut = _read_json(os.path.join(run_dir, "spot", os.path.basename(str(run.get("file") or "")))) or {}
    lines = [line for line in cut.get("lines") or () if isinstance(line, dict)]
    # each clip a path inside the run's folder (`media-<n>/<k>.mp3`), its lines as Anki Miner merged them (its 30 s
    # budget may hold fewer than asked: what was cut is what is compared)
    clips = [os.path.join(run_dir, "spot", line["audio"]) if isinstance(line.get("audio"), str) else None
             for line in lines]
    if len(clips) != len(places):
        return None
    # a line Anki Miner cut no clip for (the drill of record: another file's subtitle, its lines past this audio's end)
    # is a place where nothing of it is heard — never a wrong clip, so it counts against it
    clips = [c if c and os.path.isfile(c) else None for c in clips]
    places = [(s, a, line.get("text") if isinstance(line.get("text"), str) and line.get("text") else t)
              for (s, a, t), line in zip(places, lines)]
    shares = []
    heard = hear(miner, language, profile, clips, where, timeout)
    for k, (_s, _a, said) in enumerate(places):
        if clips[k] is None:
            shares.append(0.0)
            continue
        if heard[k] is None:
            # a clip it couldn't listen to (the drill of record: a clip of silence past this audio's end, refused as
            # unreadable) is heard as nothing; every clip refused is no answer (looked at again)
            shares.append(None)
            continue
        shares.append(overlap(said, heard[k]))
    if any(clips) and all(s is None for s, c in zip(shares, clips) if c):
        return None
    shares = [0.0 if s is None else s for s in shares]
    need = min(MATCHES, len(shares))
    out = MATCHED if sum(1 for s in shares if s >= MATCH) >= need else NOT_MATCHED
    if key:
        _keep_spot(key, out, shares)
    return out
