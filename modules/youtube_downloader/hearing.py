# SPDX-License-Identifier: GPL-3.0-or-later
"""(Michi-YT3) A machine-captioned YouTube video's words heard before it comes in. Qt-free.

A captions run (`downloader._download_bucket`) holds a YouTube video whose only captions in the library's language are
YouTube's own speech recognition (`native auto`) while `Gate.wanted()` — the switch (`youtube_hear_auto`), the risk
tick, and Anki Miner able to hear the language now (`online.can_hear`, Connect's own gate) — instead of writing it:
its machine transcript, its sidecar and its place wait in `folder(language)/<video id>/`, recorded in the queue
(`youtube_hearing_<lang>.json`, the persistent folder). The worker (`run`, one video at a time) downloads its sound
(`downloader.fetch_sound`), has Anki Miner's `transcribe` hear it (below normal, under the computer's one `speech`
lock), checks it (the guard), writes the heard words at the video's place, keeps the machine text dated in the
`.trash` beside it, and hands it over (`on_placed`). Every failure lets the video in with YouTube's captions, said
once. A video a learner asked for (`PRESS`) goes ahead of a playlist's background rest (`REST`), which waits for the
charger. The downloader runs as before when Anki Miner's parts are absent (lazy imports).
"""
import json
import os
import re
import shutil
import threading
import time

from app import path_utils
from app.unicode_ranges import HAN, KANA_LETTERS
from modules.youtube_downloader import downloader as core
from modules.youtube_downloader import ytdlp_manager

SETTING = "youtube_hear_auto"
PRESS, REST = "press", "rest"           # who asked for the video: a learner's run, or a playlist's background rest
ROOM = 1 << 30                          # bytes free on the disk before a sound is downloaded
GUARD = 0.70                            # (Y3-7) heard words holding less than this share of the captions' kana: kept
ANKI_MINER = "anki-miner"               # the run folder inside a video's waiting folder
SIDECAR = path_utils.SIDECAR_SUFFIX

# What a run and the worker say (PROVISIONAL words, the spec's § 5)
WAITS = "  [waits] (hearing) {name}"
HEARD_OK = "  [ok] (transcribed) {name}"
CANT_HEAR = "  {n} video(s) came in with YouTube's automatic captions: Anki Miner can't hear them yet ({why})."
NO_MINER = "no Anki Miner here that makes subtitles from audio"
NO_MODEL = "Anki Miner has no speech model yet"
SMALL = "Anki Miner's speech model is the small one"
UNASKED = "Anki Miner couldn't be asked about its speech model"
NO_ROOM = "there isn't room on the disk to download their sound"
BUSY = "busy"                           # Anki Miner couldn't be asked now (its setup, a mine beside): asked again later
KEPT = "  – kept YouTube's captions ({why}): {title}"
KEPT_NO_SPEECH = "no speech heard"
KEPT_GUARD = "they held more of what is said"
KEPT_NO_SOUND = "its sound couldn't be downloaded"
KEPT_FAILED = "Anki Miner couldn't hear it"
RELEASED = "  {n} video(s) came in with YouTube's automatic captions: {why}."
HEARING = "Hearing their words: {n} of {total} ({title})…"

_LOCK = threading.RLock()       # the queue and the waiting folders: a download's `hold`, the worker, the start's sweep


# --- The queue ---------------------------------------------------------------------------------------------------- #
def folder(language):
    """`<local data>/youtube/hearing/<lang>`: each waiting video's folder (its machine transcript, sidecar, and while
    it is heard, its sound and Anki Miner's run folder)."""
    return os.path.join(path_utils.get_local_data_path(), "youtube", "hearing", language)


def queue_path(language):
    return os.path.join(path_utils.get_persistent_user_data_path(), f"youtube_hearing_{language}.json")


def read(language):
    """The waiting videos, in the order they came: [{"id", "url", "title", "target", "origin", "n"}]. A file missing or
    unreadable is none. Read under `_LOCK`: never while `_write` replaces it (Windows refuses a replace over an open
    file)."""
    try:
        with _LOCK, open(queue_path(language), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    videos = data.get("videos") if isinstance(data, dict) else None
    return [v for v in videos or () if isinstance(v, dict) and isinstance(v.get("id"), str)
            and isinstance(v.get("target"), str)]


def _write(language, videos):
    """The queue written whole (temp file + replace); none left, the file goes. Called under `_LOCK`."""
    path = queue_path(language)
    if not videos:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    temp = path + ".tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump({"videos": videos}, f, ensure_ascii=False, indent=1)
    os.replace(temp, path)


def _drop(language, vid):
    """A video's entry and its waiting folder gone together (a `hold` of the same video never between them)."""
    with _LOCK:
        _write(language, [v for v in read(language) if v["id"] != vid])
        shutil.rmtree(os.path.join(folder(language), vid), ignore_errors=True)


def waiting_ids(language):
    """The ids of the videos waiting to be heard: "in the library already" for a playlist's rest (`ids_in`)."""
    return {v["id"] for v in read(language)}


def _waiting_files(language, entry):
    """(machine transcript, its sidecar) in the video's waiting folder."""
    here = os.path.join(folder(language), entry["id"])
    name = os.path.basename(entry["target"])
    return os.path.join(here, name), os.path.join(here, os.path.splitext(name)[0] + SIDECAR)


def hold(language, info, text, payload, target, origin=PRESS):
    """A video held to be heard: its machine transcript `text` (as `build_text` made it) and sidecar `payload`
    (`build_sidecar`'s) in its waiting folder, then its entry in the queue (one per video: asked again, the newer)."""
    vid = str(info.get("id") or "")
    entry = {"id": vid, "url": info.get("webpage_url") or info.get("original_url") or "",
             "title": info.get("title") or vid, "target": os.path.abspath(target), "origin": origin}
    machine, side = _waiting_files(language, entry)
    with _LOCK:                                     # (its files and its entry at once: the start's sweep never between)
        os.makedirs(os.path.dirname(machine), exist_ok=True)
        with open(machine, "w", encoding="utf-8") as f:
            f.write(text)
        with open(side, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
        before = read(language)
        videos = [v for v in before if v["id"] != vid]
        entry["n"] = max([v.get("n", 0) for v in before] + [0]) + 1
        if any(v["id"] == vid and v.get("origin") == PRESS for v in before):
            entry["origin"] = PRESS                 # (a pressed video asked again by a rest keeps its place ahead)
        _write(language, videos + [entry])
    return entry


def _next(videos, on_battery):
    """The next video to hear: a learner's (PRESS) first, then a playlist's rest, each in the order they came; on
    battery only a learner's (Y3-4: the rest waits for the charger). None: nothing now."""
    order = sorted(videos, key=lambda v: (v.get("origin") != PRESS, v.get("n", 0)))
    order = [v for v in order if v.get("origin") == PRESS] if on_battery else order
    return order[0] if order else None


def sweep(language):
    """(The window's start) Leftovers gone: a waiting folder no queue entry names, and in each waiting one its sound and
    Anki Miner's run folder (a quit or a crash mid-hearing). The machine transcripts stay. -> how many removed."""
    here = folder(language)
    with _LOCK:
        names = {os.path.basename(_waiting_files(language, v)[0]) for v in read(language)}
        names |= {os.path.splitext(n)[0] + SIDECAR for n in names}
        wanted = waiting_ids(language)
        gone = 0
        for vid in os.listdir(here) if os.path.isdir(here) else ():
            path = os.path.join(here, vid)
            if vid not in wanted:
                _remove(path)                       # (a folder no entry names, or the gate's settings export)
                gone += 1
                continue
            for name in os.listdir(path) if os.path.isdir(path) else ():
                if name not in names:
                    _remove(os.path.join(path, name))
                    gone += 1
    return gone


def _remove(path):
    if os.path.isdir(path) and not os.path.islink(path):
        shutil.rmtree(path, ignore_errors=True)
    else:
        try:
            os.remove(path)
        except OSError:
            pass


# --- The gate ----------------------------------------------------------------------------------------------------- #
def _can_hear(settings, language, out, found=None):
    """-> ((Anki Miner's program, profile), None) when it hears `language` now; else (None, why) — why None when the
    switch or the tick is off (said nowhere), BUSY when Anki Miner couldn't be asked now. `found`: filled with the
    profile's speech model ("model", read for a `LARGE_ONLY` language) for the heard block."""
    found = {} if found is None else found
    if settings.get(SETTING, True) is not True or settings.get("youtube_risk_acknowledged") is not True:
        return None, None
    try:
        from app import no_subs
        from app.connect import anki_miner, lineup, online
    except Exception:
        return None, NO_MINER
    miner = no_subs.can_make(settings)
    if miner is None:
        return None, NO_MINER
    exe, profile = miner

    asked = {}

    def export():
        try:
            os.makedirs(out, exist_ok=True)
            got = anki_miner.settings_export(exe, language, os.path.join(out, "settings-export.json"), profile)
        except anki_miner.AnkiMinerError as e:
            asked["busy"] = e.kind == "busy"        # (busy: asked again later, never "the small one")
            return None
        except Exception:
            return None                             # (never guessed large: `listens_large`)
        model = (got.get("settings") or {}).get("asr_model") if isinstance(got, dict) else None
        found["model"] = model if isinstance(model, str) else None
        return got

    def ready():
        # (Anki Miner's own check: `no_subs.speech_ready` reads every failure as busy — one that isn't (its program
        # gone, crashed, quarantined) lets the videos in, never holds them for good)
        try:
            return anki_miner.speech_ready(exe, language, profile, lineup.folder(lineup.SPEECH))
        except anki_miner.AnkiMinerError as e:
            asked["busy" if e.kind == "busy" else "failed"] = True
            raise
    said = online.can_hear(exe, language, profile, ready, export)
    if said != online.TRANSCRIBE and asked.get("busy"):
        return None, BUSY
    if said != online.TRANSCRIBE and asked.get("failed"):
        return None, UNASKED
    if said == online.TRANSCRIBE:
        return miner, None
    return None, SMALL if said == online.NOT_LARGE else NO_MODEL


def model_missing(settings, language):
    """YT3-ROW: the gate (`_can_hear`) asked about Anki Miner's speech model alone, the switch and the risk tick read as
    on (Settings dims *Hear auto-captions* by it; the stored values are never written) -> NO_MODEL (no Anki Miner that
    makes subtitles from audio, or no speech model), SMALL (a `LARGE_ONLY` language's model is the small one), UNASKED
    (it couldn't be asked now: busy, failed — never dimmed on a guess) or None: it hears. Never downloads; its answers
    are `speech_ready`'s and `can_make`'s own kept ones (a yes for the session, a no 15 min and across runs by stamps)."""
    asked = dict(settings or {}, **{SETTING: True, "youtube_risk_acknowledged": True})
    miner, why = _can_hear(asked, language, folder(language))
    if miner is not None:
        return None
    if why == NO_MINER:             # (`can_make`'s None is also a look-up that failed — no answer, never kept)
        from app import no_subs
        from app.connect import anki_miner
        exe = anki_miner.find(asked)
        if exe and exe not in no_subs._MINERS:
            return UNASKED
    return why if why in (SMALL, UNASKED) else NO_MODEL if why in (NO_MINER, NO_MODEL) else UNASKED


class Gate:
    """One captions run's hearing (`downloader.extract(hearing=)`): asked once, at its first machine-captioned YouTube
    video (Anki Miner is started only then). `origin`: PRESS (a learner's run) or REST (a playlist's background rest).
    `kept`: the videos let in with YouTube's captions because Anki Miner can't hear them (`why`)."""

    def __init__(self, settings, language, origin=PRESS):
        self.settings, self.language, self.origin = dict(settings or {}), language, origin
        self._asked, self.why, self.kept, self.held = False, None, 0, 0

    def wanted(self):
        if not self._asked:
            self._asked = True
            try:
                miner, self.why = _can_hear(self.settings, self.language, folder(self.language))
            except Exception as e:                  # (never a reason not to bring the video in)
                miner, self.why = None, f"{type(e).__name__}"
            self._wanted = miner is not None or self.why == BUSY    # (busy now: the worker asks again)
            if self.why == BUSY:
                self.why = None
        if not self._wanted and self.why:
            self.kept += 1
        return self._wanted

    def hold(self, info, text, payload, target):
        self.held += 1
        return hold(self.language, info, text, payload, target, self.origin)

    def waiting_ids(self):
        return waiting_ids(self.language)

    def said(self):
        """The run's one line for the videos let in with captions while Anki Miner can't hear them, or None."""
        return CANT_HEAR.format(n=self.kept, why=self.why) if self.kept and self.why else None


# --- The heard words (#457's builder, by mattias; Michi-YT3 takes it in at arrival) ------------------------------- #
_TIMED = re.compile(r'^\[(?:\d+:)?\d{2}:\d{2}\] ', re.M)


def heard_text(machine_text, srt_cues):
    """The machine transcript `machine_text` (as `build_text` wrote it) with its words replaced by what Anki Miner heard
    -> (text, sidecar cues). `srt_cues`: [(start s, end s, text)] (`lineup.srt_cues`). Its header kept, its caption
    kind now `analyzer.TRANSCRIBED`; its body in its own form: timed `[hh:mm:ss] ` lines when the machine body was
    timed, else each cue closed as a subtitle's cue is (`analyzer.close_cue`). Based on #457 by mattias
    (`online.keep_transcript`). None when nothing was heard."""
    from app import analyzer
    cues = []
    for start, _end, line in srt_cues:
        line = core.TAG.sub("", " ".join(str(line).split())).strip()
        if line and start is not None:
            cues.append((int(start), line))
    if not cues:
        return None
    lines = machine_text.split("\n", 6)
    head = (lines + [""] * 6)[:6]
    timed = bool(_TIMED.search(lines[6] if len(lines) == 7 else ""))
    head[2] = re.sub(r"\([^()]*\)\s*$", f"({analyzer.TRANSCRIBED})", head[2].rstrip())
    if timed:
        shown = [f"[{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}] {t}" for s, t in cues]
        body = "\n".join(shown)
    else:
        body = "".join(analyzer.close_cue(t) for _s, t in cues)
    return "\n".join(head) + "\n" + body + "\n", [[t, s] for s, t in cues]


def _share(language, heard, machine):
    """(Y3-7) The share of the captions' kana (Chinese: Han characters) the heard words hold; 1.0 when the captions
    hold none."""
    letters = re.compile(f"[{HAN}]" if language == "zh" else f"[{KANA_LETTERS}]")
    had = len(letters.findall(machine))
    return 1.0 if not had else len(letters.findall(heard)) / had


def _body(text):
    parts = text.split("\n", 6)
    return parts[6] if len(parts) == 7 else text


# --- The worker --------------------------------------------------------------------------------------------------- #
DONE, STOPPED, CHARGER, LET_IN = "done", "stopped", "charger", "let in"     # (and BUSY: asked again later)


def run(language, settings, should_stop, on_placed, on_line=lambda _l: None, on_progress=lambda _l: None,
        on_battery=lambda: False):
    """(A worker.) Each waiting video heard, one at a time, until none is left (DONE), `should_stop()` (STOPPED: the
    video under way stays waiting, its sound gone), only a playlist's rest left on battery (CHARGER), or every one let
    in with YouTube's captions (LET_IN: the switch or the tick off, Anki Miner unable now, offline, the bot check, no
    room). `settings()`: the learner's settings now; `on_placed(path)`: each transcript placed (heard or not) — the
    caller records it and hands it over; `on_line(line)`: the log's lines; `on_progress(line)`: the bar's line. BUSY:
    Anki Miner couldn't be asked now — the caller asks again later."""
    total = len(read(language))
    done = 0
    while True:
        videos = read(language)
        if not videos:
            return DONE
        if should_stop():
            return STOPPED
        found = {}
        miner, why = _can_hear(settings(), language, folder(language), found)
        if why == BUSY:
            return BUSY
        if miner is None:
            _let_all_in(language, why, on_placed, on_line)
            return LET_IN
        entry = _next(videos, on_battery())
        if entry is None:
            return CHARGER
        if _free(folder(language)) < ROOM:
            _let_all_in(language, NO_ROOM, on_placed, on_line)
            return LET_IN
        total = max(total, done + len(videos))
        on_progress(HEARING.format(n=done + 1, total=total, title=entry["title"]))
        try:
            said = _hear_one(language, miner, entry, should_stop, on_placed, on_line, found.get("model"), settings())
        except Exception as e:                      # (one video's failure lets it in: never holds the queue's head)
            print(f"YouTube: hearing {entry['id']} failed: {e!r}")
            said = _let_in(language, entry, KEPT_FAILED, on_placed, on_line)
        if said == STOPPED:
            return STOPPED
        if said == LET_IN:
            return LET_IN
        done += 1


def _free(path):
    while path and not os.path.isdir(path):
        parent = os.path.dirname(path)
        if parent == path:
            break
        path = parent
    try:
        return shutil.disk_usage(path).free
    except OSError:
        return ROOM                                 # (can't tell: the download itself says when the disk is full)


def _hear_one(language, miner, entry, should_stop, on_placed, on_line, model=None, settings=None):
    """One video: sound -> heard -> guard -> placed -> kept -> handed over -> tidied. -> "heard", "kept" (let in with its
    captions), STOPPED or LET_IN (every waiting video let in)."""
    here = os.path.join(folder(language), entry["id"])
    if not os.path.isfile(_waiting_files(language, entry)[0]):     # (heard before a crash, or gone: nothing to hear)
        return _let_in(language, entry, None, on_placed, on_line)
    try:
        try:
            sound = core.fetch_sound(entry["url"], here, language, entry["id"], should_stop=should_stop)
        except ytdlp_manager.Stopped:
            return STOPPED
        except core.Unfetched as u:
            if u.kind in (core.HELD, core.OFFLINE):     # every video meets it: never held a day
                _let_all_in(language, u.say if u.kind == core.HELD else core._PLAIN[0][1], on_placed, on_line)
                return LET_IN
            return _let_in(language, entry, KEPT_NO_SOUND, on_placed, on_line)
        said, cues = _transcribe(language, miner, sound, os.path.join(here, ANKI_MINER), should_stop)
        if said == STOPPED:
            return STOPPED
        if said == "no_model":                          # (its model gone since the check: every one comes in)
            _let_all_in(language, NO_MODEL, on_placed, on_line)
            return LET_IN
        if said != "heard":
            return _let_in(language, entry, KEPT_NO_SPEECH if said == "no_speech" else KEPT_FAILED, on_placed,
                           on_line)
        machine, side = _waiting_files(language, entry)
        machine_text = path_utils.read_text(machine, language)
        made = heard_text(machine_text, cues)
        if made is None:
            return _let_in(language, entry, KEPT_NO_SPEECH, on_placed, on_line)
        text, shown = made
        if _share(language, _body(text), _body(machine_text)) < GUARD:
            return _let_in(language, entry, KEPT_GUARD, on_placed, on_line)
        payload = _payload(side)
        payload["cues"] = shown
        payload.pop("times", None)                      # (the captions' lines' own: these are other lines)
        payload["heard"] = {"cues": [[int(round(s * 1000)), int(round(e * 1000)), t] for s, e, t in cues],
                            "model": model, "anki_miner": _version(), "made": time.strftime("%Y-%m-%d")}
        target = entry["target"]
        _put(target, text, payload)
        for kept in (machine, side):                    # the machine text kept, dated, beside the heard words
            try:
                path_utils.backup_to_trash(kept, move=True, into=os.path.dirname(target))
            except OSError as e:                        # (not kept: the heard words are what counts)
                print(f"YouTube: {os.path.basename(kept)}'s machine captions not kept: {e!r}")
        on_placed(target)
        if settings is not None:                        # (LINE-SOUND: its sound is here: kept for ▶, never fetched twice)
            from modules.youtube_downloader import line_sound
            line_sound.keep_heard(settings, language, entry["id"], sound)
        _drop(language, entry["id"])
        on_line(HEARD_OK.format(name=os.path.basename(target)))
        return "heard"
    finally:
        for name in os.listdir(here) if os.path.isdir(here) else ():   # the sound and the run folder: never kept
            if not name.endswith((".txt", SIDECAR)):
                _remove(os.path.join(here, name))


def _payload(side):
    try:
        with open(side, encoding="utf-8") as f:
            payload = json.load(f)
    except (OSError, ValueError):
        payload = None
    return payload if isinstance(payload, dict) else {}


def _version():
    """Anki Miner's installed version ("3.13.0"), else None."""
    try:
        from app.connect import anki_miner
        return anki_miner.installed_version()
    except Exception:
        return None


def _put(target, text, payload):
    """`text` at `target` and its sidecar `payload` beside it; a file already there kept first (`backup_to_trash`)."""
    os.makedirs(os.path.dirname(target), exist_ok=True)
    side = core.sidecar_path(target)
    for there in (target, side):
        if os.path.isfile(there):
            path_utils.backup_to_trash(there)
    temp = target + ".part"
    try:
        with open(temp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(temp, target)
    except BaseException:
        try:
            os.remove(temp)
        except OSError:
            pass
        raise
    if payload:
        try:
            with open(side, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False)
        except OSError:
            pass                                        # (as `write_sidecar`: the transcript is what counts)


def _let_in(language, entry, why, on_placed, on_line):
    """One video in with YouTube's captions: its machine transcript and sidecar placed as a run writes them, said."""
    machine, side = _waiting_files(language, entry)
    try:
        text = path_utils.read_text(machine, language)
    except (OSError, UnicodeError):
        text = None
    if text is not None:
        _put(entry["target"], text, _payload(side))
        on_placed(entry["target"])
    elif os.path.isfile(entry["target"]):            # (heard and kept, then a crash before it was handed over)
        on_placed(entry["target"])
    _drop(language, entry["id"])
    if why:
        on_line(KEPT.format(why=why, title=entry["title"]))
    return "kept"


def _let_all_in(language, why, on_placed, on_line):
    """Every waiting video in with YouTube's captions (said once, `why` None: nothing said)."""
    videos = read(language)
    for entry in videos:
        _let_in(language, entry, None, on_placed, on_line)
    if videos and why:
        on_line(RELEASED.format(n=len(videos), why=why))


def _transcribe(language, miner, sound, run_dir, should_stop):
    """Anki Miner's `transcribe` on `sound`, below normal, under the computer's one `speech` lock -> ("heard", the SRT's
    cues) · ("no_speech" | "unreadable" | "failed" | "no_model", None) · (STOPPED, None)."""
    from app import locks, no_subs
    from app.connect import anki_miner, lineup
    exe, profile = miner
    run_id = "h1"
    os.makedirs(run_dir, exist_ok=True)
    job = {"schema": 1, "run_dir": run_dir, "language": language,
           "episodes": [{"run_id": run_id, "audio_file": os.path.abspath(sound)}]}
    if profile:
        job["profile"] = profile
    job_path = os.path.join(run_dir, f"transcribe-{run_id}.json")
    with open(job_path, "w", encoding="utf-8") as f:
        json.dump(job, f, ensure_ascii=False)

    def poll():
        if should_stop():
            anki_miner.cancel(run_dir, run_id)
    try:
        with anki_miner.speech_turn("Hearing a YouTube video", should_stop):
            verdict = anki_miner.api(exe, ["transcribe", job_path], timeout=no_subs.TRANSCRIBE_TIMEOUT, on_poll=poll,
                                     below=True)
    except locks.Cancelled:
        return STOPPED, None
    except anki_miner.AnkiMinerError:
        return (STOPPED if should_stop() else "failed"), None
    run = next((r for r in verdict.get("runs") or () if isinstance(r, dict) and r.get("run_id") == run_id), None)
    if run is None:
        if verdict.get("error") == "SETUP_ERROR":
            anki_miner._SPEECH.clear()
            return "no_model", None
        return "failed", None
    if not run.get("ok"):
        code = run.get("error")
        if code == "CANCELLED":
            return STOPPED, None
        if code == "SETUP_ERROR":
            anki_miner._SPEECH.clear()
            return "no_model", None
        return ("unreadable" if code in ("VIDEO_UNREADABLE", "AUDIO_UNREADABLE") else "failed"), None
    made = no_subs._made_file(run_dir, run)
    if made is None:
        return "failed", None
    status, srt = made
    if status == "no_speech" or srt is None:
        return "no_speech", None
    cues = lineup.srt_cues(srt, rows=" ")
    return ("heard", cues) if cues else ("no_speech", None)
