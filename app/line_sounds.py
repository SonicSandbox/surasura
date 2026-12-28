"""The sounds kept for the journey's ▶ on a line whose video isn't on this computer, and where a line is said in one
(LINE-SOUND, 3.1; Sonic 2026-12-26). The store and the times only: a YouTube video's sound is brought in by the YouTube
downloader (`modules/youtube_downloader/line_sound.py`), the one place that asks the network; a Netflix or Disney+
line's is the recording 鵜 Ukai made for its card, kept once the card is made (`connect.browser.drop`).

- **Kept** in `<local data>/line-sounds/`: `<language>-<video id>.<ext>`, one whole sound a video (never clips), and
  `<language>-<video id>.json` beside it — the video's id as YouTube writes it, its lines' finer times when its
  transcript has none (`lines`), or why it couldn't be had (`failed`), or how long it was when no room was left for it
  (`bytes`). Derived data: never the library's, never synced,
  never a card's sound; the folder may be deleted at any time.
- **A recorded line** (LINE-SOUND 2): `<language>-<site>-<video id>.<start ms>-<end ms>.webm`, a file a recording, its
  place in the video in its name and nothing beside it. Found by the video and the time (`recorded`), never by the
  library's item: a title added again keeps its lines. It can't be had again once gone. It says what the learner
  watched: it stays on this computer, and its name goes in no log, report or page.
- **At most CAP_BYTES**; `room` lets the sound not played for longest go first, a recorded line only once no sound is
  left to go (a sound's file time is when it was
  last played: `played`; one just kept counts as played then).
- **A line's time** (`span`): the search is `cues.Timeline`'s, over the transcript the report was made from; the finer
  times are laid over the line it finds. In order: Anki Miner's own (`heard`, ms), the captions' own kept in the
  transcript's sidecar (`times`: `downloader.caption_lines`) or beside the sound (`lines`), else the sidecar's whole
  seconds. Measured over 3,008 lines of 16 Japanese videos (2026-12-26): a person's line starts 0.10 s before its first
  word (median), 7 % of them more than 0.15 s after it — so BEFORE_MS; the whole second clips the end of 23–86 %.

Standard library and `app.cues`; no Qt, no network.
"""
import json
import os
import re
import shutil
import tempfile
import threading
import time
from bisect import bisect_right

SETTING = "youtube_line_sound"           # *▶ online lines*: off, nothing more is kept and no such line has a ▶
FOLDER = "line-sounds"
CAP_BYTES = 5 * 10 ** 9                 # Sonic, 2026-12-26: at most 5 GB
MEDIA = (".m4a", ".webm", ".opus", ".ogg", ".mp3", ".mp4", ".aac")      # what a browser plays (`play.PLAYABLE`'s own)
BEFORE_MS, AFTER_MS = 250, 100          # heard before a line's own start, and after its own end if the next isn't said yet
WORD_MS = 2000                          # an automatic caption's last word is over by then (its line stays on until the next)
COARSE_MS, LAST_MS = 1000, 5000         # whole seconds only: one more after the next line's second; the last line's length
RUN = ".run-"                           # a fetch's own folder in the store's, gone when it ends
RUN_LEFT_S = 60 * 60                    # one a crash left behind goes once this old
FREE = 1 << 30                          # bytes the disk keeps free: a recording isn't kept on a fuller one
SLACK_MS = 250                          # a recording may start after, or end before, its line by this (`browser.COVER_SLACK`)
_ID = re.compile(r"[A-Za-z0-9_-]{11}")
_WATCHED = re.compile(r"(?:ja|zh)-(?:netflix|disneyplus)-[A-Za-z0-9-]{1,64}")       # a recorded line's video
_PLACE = re.compile(r"(\d{1,9})-(\d{1,9})\.webm")                                   # ... and its place in it
_STAMPED = re.compile(r"^\[\d+:\d\d:\d\d\] ")       # a transcript kept with its times: each line's own

_LOCK = threading.RLock()               # the folder's writes


def root():
    from app import path_utils
    return os.path.join(path_utils.get_local_data_path(), FOLDER)


def _stem(language, video):
    if language not in ("ja", "zh") or not _ID.fullmatch(str(video or "")):
        raise ValueError("not a video of this library")
    return os.path.join(root(), f"{language}-{video}")


# --- the store ------------------------------------------------------------------------------------------------------ #
def record(language, video):
    """What is kept beside the video's sound -> a dict ({} when nothing is, it can't be read, or it is another video's:
    two ids that differ only in case are one file name on Windows)."""
    try:
        with open(_stem(language, video) + ".json", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and data.get("id") == video else {}


def path_of(language, video):
    """The video's kept sound, or None."""
    if not record(language, video):
        return None
    stem = _stem(language, video)
    return next((stem + ext for ext in MEDIA if os.path.isfile(stem + ext)), None)


def played(path):
    """The sound is played now: the last to go (`room`)."""
    try:
        os.utime(path)
    except OSError:
        pass


def _write(path, data):
    temp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    with open(temp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(temp, path)


def keep_in_room(language, video, sound, lines=None, stays=(), recordings=True):
    """`room` for the file at `sound` and `keep`, as one step (two sounds landing at once never pass the cap) -> its
    path, or None: no room."""
    with _LOCK:
        return keep(language, video, sound, lines) if room(os.path.getsize(sound), stays=stays, recordings=recordings) else None


def keep(language, video, sound, lines=None):
    """The file at `sound` (on this drive) becomes the video's kept sound, whole or not at all; `lines`: its captions'
    finer times (`caption_lines`) -> its path. Raises OSError."""
    stem, ext = _stem(language, video), os.path.splitext(sound)[1].lower()
    if ext not in MEDIA:
        raise OSError(f"not a sound a browser plays: {ext}")
    data = {"id": video, "at": int(time.time())}
    if lines:
        data["lines"] = [[text, sec, fine] for text, sec, fine in lines if fine and sec is not None]
    with _LOCK:
        os.makedirs(root(), exist_ok=True)
        os.replace(sound, stem + ext)
        for other in MEDIA:
            if other != ext:
                _remove(stem + other)
        os.utime(stem + ext)
        _write(stem + ".json", data)
    return stem + ext


# --- the lines Ukai recorded ------------------------------------------------------------------------------------------ #
def _recordings(video):
    """Every kept recording of `video` ("<language>-<site>-<id>") -> [(start ms, end ms, path)]."""
    out = []
    try:
        with os.scandir(root()) as entries:
            for entry in entries:
                if entry.name.startswith(video + "."):
                    place = _PLACE.fullmatch(entry.name[len(video) + 1:])
                    if place:
                        out.append((int(place[1]), int(place[2]), entry.path))
    except OSError:                     # (nothing kept yet)
        pass
    return out


def keep_recordings(language, site, video, clips):
    """The recordings `clips` [(path, start, end)] (seconds in the video) moved into the store, room made for them all
    at once -> how many. One whose stretch a kept one holds already is left where it is, as is every one when there is
    no room for them or the disk is nearly full. Raises OSError, the others kept."""
    name = f"{language}-{site}-{video}"
    if not clips or not _WATCHED.fullmatch(name):
        return 0
    with _LOCK:
        have, new = [(s, e) for s, e, _path in _recordings(name)], []
        for path, start, end in sorted(clips, key=lambda c: c[1] - c[2]):       # (the longest first: it may hold others)
            start, end = max(0, round(start * 1000)), round(end * 1000)
            if start < end and not any(s <= start + SLACK_MS and e >= end - SLACK_MS for s, e in have):
                have.append((start, end))
                new.append((path, start, end))
        if not new:
            return 0
        os.makedirs(root(), exist_ok=True)
        if shutil.disk_usage(root()).free < FREE or not room(sum(os.path.getsize(path) for path, _s, _e in new)):
            return 0
        fault = None
        for path, start, end in new:
            kept = os.path.join(root(), f"{name}.{start}-{end}.webm")
            try:
                os.replace(path, kept)
                os.utime(kept)          # (new: the last to go)
            except OSError as e:        # (one held open: the others are kept all the same)
                fault = e
        if fault is not None:
            raise fault
    return len(new)


def recorded(path, language, texts, script="asis"):
    """The kept recording that holds each of `texts`, lines of the Netflix or Disney+ transcript at `path` -> a list
    beside it: (file, start, end) in the recording's seconds, or None. The tightest one that holds the whole line."""
    from app.path_utils import SITE_ID_RE
    found = SITE_ID_RE.search(os.path.splitext(os.path.basename(str(path)))[0])
    kept = _recordings(f"{language}-{found[1]}-{found[2]}") if found else []
    if not kept:
        return [None] * len(texts)
    kept.sort(key=lambda k: k[1] - k[0])
    place, out = _placer(path, language, fine_times(sidecar(path)), script), []
    for text in texts:
        at = place(text)
        hit = at and next((k for k in kept if k[0] <= at[0] + BEFORE_MS + SLACK_MS and k[1] >= at[1] - AFTER_MS - SLACK_MS),
                          None)
        out.append((hit[2], max(0, at[0] - hit[0]) / 1000, (min(at[1], hit[1]) - hit[0]) / 1000) if hit else None)
    return out


def failed(language, video, kind):
    """The video's sound couldn't be had (`kind`: `downloader.Unfetched`'s): noted, so the background asks later."""
    _note(language, video, failed=kind)


def too_large(language, video, nbytes):
    """The video's sound, `nbytes` long, was here and found no room: noted, so the background asks for it again only once
    it would fit."""
    _note(language, video, bytes=nbytes)


def _note(language, video, **why):
    with _LOCK:
        if path_of(language, video) is None:
            os.makedirs(root(), exist_ok=True)
            _write(_stem(language, video) + ".json", {"id": video, "at": int(time.time()), **why})


def _kept():
    """Every kept sound -> [(last played, bytes, path, "<language>-<id>")]."""
    out = []
    try:
        with os.scandir(root()) as entries:
            for entry in entries:
                name, ext = os.path.splitext(entry.name)
                if ext.lower() in MEDIA and entry.is_file(follow_symlinks=False):
                    try:
                        st = entry.stat(follow_symlinks=False)
                        out.append((st.st_mtime, st.st_size, entry.path, name))
                    except OSError:
                        pass
    except OSError:                     # (no sound kept yet)
        pass
    return out


def size():
    """(bytes, sounds) kept, both languages'."""
    kept = _kept()
    return sum(k[1] for k in kept), len(kept)


def room(need, stays=(), cap=None, recordings=True):
    """Room for `need` bytes more under the cap: what can be had again goes first — YouTube's sounds, the longest
    unplayed first, then the lines Ukai recorded, the same (never while `recordings` is False) —, never one of `stays`
    ("<language>-<id>": the background keeps what is still in NOW) -> whether there is room now. Nothing goes when
    letting every other go wouldn't make it."""
    cap = CAP_BYTES if cap is None else cap
    with _LOCK:
        kept = sorted(_kept(), key=lambda k: ("." in k[3], k[0]))       # (a recording's name holds its place: `_PLACE`)
        over = sum(k[1] for k in kept) + need - cap
        if over <= 0:
            return True
        may = [k for k in kept if k[3] not in stays and (recordings or "." not in k[3])]
        if sum(k[1] for k in may) < over:
            return False
        for _at, nbytes, path, _name in may:
            if over <= 0:
                break
            if _remove(path):           # (one a browser holds open stays: the next goes in its place)
                over -= nbytes
                _remove(os.path.splitext(path)[0] + ".json")
        return over <= 0


def _remove(path):
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def run_folder():
    """A new folder in the store's for one fetch (the same drive: `keep` moves, never copies)."""
    os.makedirs(root(), exist_ok=True)
    return tempfile.mkdtemp(prefix=RUN, dir=root())


def sweep(older=RUN_LEFT_S, now=None):
    """What a crash left behind: a fetch's folder, a half-written record."""
    now = time.time() if now is None else now
    try:
        names = os.listdir(root())
    except OSError:
        return
    for name in names:
        path = os.path.join(root(), name)
        try:
            if (name.startswith(RUN) or name.endswith(".tmp")) and now - os.path.getmtime(path) >= older:
                shutil.rmtree(path, ignore_errors=True) if os.path.isdir(path) else _remove(path)
        except OSError:
            pass


def remove_all():
    """*Remove*: every kept sound and record gone (one a browser plays just now stays) -> (sounds gone, sounds left)."""
    with _LOCK:
        before = len(_kept())
        for _at, _bytes, path, _name in _kept():
            if _remove(path):
                _remove(os.path.splitext(path)[0] + ".json")
        for name in os.listdir(root()) if os.path.isdir(root()) else ():      # (the notes of what couldn't be had)
            stem, ext = os.path.splitext(name)
            if ext == ".json" and not any(os.path.exists(os.path.join(root(), stem + e)) for e in MEDIA):
                _remove(os.path.join(root(), name))
        left = len(_kept())
        return before - left, left


# --- where a line is said -------------------------------------------------------------------------------------------- #
def sidecar(path):
    """A transcript's cue sidecar -> a dict ({}: none, or it can't be read)."""
    from app.path_utils import SIDECAR_SUFFIX
    try:
        with open(os.path.splitext(str(path))[0] + SIDECAR_SUFFIX, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def translated(path):
    """Are the transcript's captions YouTube's own translation (its header says so)? Nobody says such a line."""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            head = [f.readline(2000) for _ in range(3)]
    except OSError:
        return False
    return head[2].startswith("Captions: ") and head[2].rstrip().endswith("(auto-translated)")


def _good(fine):
    return (isinstance(fine, list) and len(fine) == 3 and all(type(n) is int for n in fine[:2]) and 0 <= fine[0] < fine[1]
            and isinstance(fine[2], list) and all(type(n) is int for n in fine[2]) and len(fine[2]) % 2 == 0)


def fine_times(side, kept=None):
    """The finer times known for a transcript's lines, by the line as its sidecar has it -> {(text, whole second):
    [start ms, end ms, words]}: `side` its sidecar, `kept` the record beside its sound. {} when there are none. A
    Netflix or Disney+ line (鵜 Ukai's: [text, start, end] in seconds) has its own in its cue."""
    out = {}
    rows = lambda data, key: data.get(key) if isinstance(data.get(key), list) else ()       # noqa: E731

    def put(text, sec, fine):
        if isinstance(text, str) and type(sec) is int and _good(fine):
            out.setdefault((_STAMPED.sub("", text), sec), fine)
    heard = side.get("heard")
    if isinstance(heard, dict):
        for row in rows(heard, "cues"):
            if isinstance(row, list) and len(row) == 3 and type(row[0]) is int:
                put(row[2], row[0] // 1000, [row[0], row[1], []])
        return out                      # (its words are Anki Miner's: the captions' lines are another cut)
    for cue, fine in zip(rows(side, "cues"), rows(side, "times")):
        if isinstance(cue, list) and len(cue) >= 2:
            put(cue[0], cue[1], fine)
    for cue in rows(side, "cues"):
        if isinstance(cue, list) and len(cue) == 3 and all(type(n) in (int, float) and 0 <= n < 1e6 for n in cue[1:]):
            put(cue[0], int(cue[1]), [round(cue[1] * 1000), round(cue[2] * 1000), []])
    for row in rows(kept or {}, "lines"):
        if isinstance(row, list) and len(row) == 3:
            put(*row)
    return out


def span(path, language, sentence, fine, script="asis"):
    """When the video says `sentence`, a line of the transcript at `path` -> (start, end) in seconds, a moment before
    and after it (BEFORE_MS, AFTER_MS), or None: not in the transcript, or the transcript has no times. `fine`:
    `fine_times`' answer. A sentence starting or ending inside a line starts or ends at its own word where the captions
    time each word (automatic ones), else with the whole line: never a guess inside a word."""
    at = _placer(path, language, fine, script)(sentence)
    return None if at is None else (at[0] / 1000, at[1] / 1000)


def _placer(path, language, fine, script):
    """`span` for many lines of one transcript, read once -> place(sentence): (start ms, end ms) or None."""
    from app import cues as cues_module
    cues, text, starts = cues_module._transcript(path, language)
    line = cues_module.Timeline(cues, text, starts, script, language, cues_module._transcript_removed())

    def of(n):
        cue = cues[n]
        return fine.get((_STAMPED.sub("", cue.text), cue.start // 1000))

    def words(n, times):
        """(letters into the line, ms) of each of its words, in the text as it is searched (`cues._squeezed`)."""
        said = _STAMPED.sub("", cues[n].text)
        marks = times[2]
        return [(len(cues_module._squeezed(said[:marks[i]])), times[0] + marks[i + 1]) for i in range(0, len(marks), 2)]

    def place(sentence):
        ends = line.ends(sentence)
        if ends is None:
            return None
        (first, into), (last, upto) = ends
        times = of(first)
        if times is None:
            start = cues[first].start
        else:
            marks = words(first, times)
            n = bisect_right([m[0] for m in marks], into)
            start = (marks[n - 1][1] if n else times[0]) - BEFORE_MS
        times = of(last)
        if times is None:
            after = cues[last + 1].start + COARSE_MS if last + 1 < len(cues) else cues[last].start + LAST_MS
            end = max(after, start + COARSE_MS)
        else:
            marks = words(last, times)
            later = [at for letters, at in marks if letters > upto]
            if later:
                end = later[0]              # (it ends inside the line: where the next word starts)
            else:
                over = min(times[1], marks[-1][1] + WORD_MS) if marks else times[1]
                follows = of(last + 1) if last + 1 < len(cues) else None
                end = over + AFTER_MS       # (never into the next line)
                end = max(over, min(end, follows[0])) if follows is not None else end
        start = max(0, start)
        return start, max(end, start + 200)
    return place
