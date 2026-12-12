"""The fit-check gate (P2.4 row 2.4.5; K89; P1.5 06-edges E16, E17): Connect mines an episode only when its subtitle is
known to be timed to its video — a card cut from a subtitle a few seconds off holds the wrong line's audio.

- **hato's verdict** (its pairing record; 09-hato-layer v2 *Connect's gate*): `schema` 1, `verdict` `timed`, the
  library copy's sha256 = `subtitle_sha256`, `timing.segments` 1 and `timing.reference` one of tsubasa's three kinds
  (`REFERENCES`) → mine (hato's copy is already timed: no offset).
- **The video's own track** (Michi-ST, `track_timed`): a subtitle Surasura copied out of the video it is mined with
  (its origin record's `verdict` `extracted`, the copy's sha256 as recorded) → mine, no offset: no tsubasa asked.
- **Anything else** (hato's `extracted` / `untimed`, a `timed` record that doesn't hold all five — a `reference`
  absent, `subtitle` (v1's, named no tsubasa reference) or unknown included — or no pairing: your own placement):
  tsubasa's command line when
  it's installed (`tsubasa --pair VIDEO SUB --dry-run --json --no-results`, P0.2: about a second an episode, never a
  write): `CONFIDENT` with one segment → mine; anything else (`REFUSED`, `ERROR`, two segments or none, an answer it
  can't read) → not timed; no answer at all (it timed out, or couldn't start) → asked again at the runner's next look.
  Its offset (`_offset`: the answer's `offset`, else its one [start, offset] segment's) is the shift Anki Miner cuts
  the lines by (`subtitle_offset`, RUNBOOK-P1.3 1.3.4); none readable → not timed (never cut at 0.0): tsubasa
  checks with `--dry-run`, so the check never re-times the copy. Two segments (`PART_WAY`: its timing changes
  part-way, a broadcast cut otherwise) → the runner has tsubasa re-time the library copy once a job (`retime`, into
  the job's own folder; Michi-NT2, based on Mattias's #364), and it is checked again.
- **An audio file's own subtitle, heard** (Michi-AB AB-Q5, Sonic 2026-11-02, PROVISIONAL: `spot`, the runner's
  `lineup.spot_check` through Anki Miner's speech model): a few places of it heard and compared with its lines —
  they match → mine at its own times (no shift); they don't → not timed (never a wrong clip: *Mine anyway* stays
  yours); the model's question passed on as it is; no answer now → the rules below, as before (tsubasa has no
  reference inside an audio file). *Trust my subtitles' timing* is asked first: you said they are synced.
- **A raw video heard** (Tsu-W, tsubasa 0.1.13's `--vad`; based on Mattias's #452; PROVISIONAL): tsubasa's ERROR
  for a video with no subtitle track inside, in a Japanese library, and Anki Miner's own speech files on this PC
  (`speech_setup`: its `whisper.dll` and Silero model and one of its whisper models, the small one first — found, never
  downloaded) → tsubasa asked again with `--vad`: the timing from the speech in the video's own audio, its words
  checked by whisper (minutes, not a second: `Speech.timeout`; the row says so, `listening`). CONFIDENT with one
  segment → mine at its offset; two → part-way, re-timed as a track's (`retime` listens to a raw too); a refusal → not
  timed in plain words (`SPEECH_REFUSED`); the speech not measured (another whisper.cpp) → the raw's reason as before.
  An answer on the speech is kept per subtitle, video and model (`_listen_once`): an episode is listened to once.
  A video with a track is asked exactly as before (one quick run, no `--vad`); Chinese, an audio file, hato's own
  record and *Trust my subtitles' timing* (which mines a raw at once) never listen with `--vad` (a video found timed
  may still be spot-checked: next bullet).
- **A timed video, heard** (audio quality, Tier 1; PROVISIONAL, 2026-11-17): a video hato, its own track or tsubasa
  found timed is listened to as an audio file's subtitle is (`heard`, the runner's `lineup.spot_check` at the offset
  found), but only where Anki Miner already has a speech model (never asked, never downloaded, never waited for):
  timed against a text or picture track says nothing about what the audio says, and a dubbed or wrong audio track
  passes it. Its lines heard → as before; not heard → not timed (`SPOT_NOT_SAID`; *Mine anyway* stays yours); no
  answer now → as before. Kept per subtitle, video and offset. A subtitle transcribed from the audio itself, and
  *Trust my subtitles' timing*, are never listened to.
- **Neither** → not timed. 2.x lists it once in *Needs you*, with no button (E16; 3.0: *Mine anyway*, G1.3-6).
- **Trust my subtitles' timing** (`connect_trust_timing`, off by default; laptop try row 9, P-LF-9): with nothing to
  check it — no tsubasa on this PC, or tsubasa's ERROR for a video with no subtitle track inside (a raw; P0.2) — and no
  pairing program's record (`others`), the episode mines at its subtitle's own times (no shift), as *Mine anyway*
  would. Only Surasura's own records are released (`OWN_PRODUCERS`): a Library folder's or + Add's origin (`source`),
  a *Link…* (`surasura`) and its own YouTube download (`youtube`) are no timing anyone was asked to check. Every other record waits — hato's (no producer, or `hato`, as
  `rules.rule_for` reads them) and any program's registered through `connect register` — as do tsubasa's REFUSED and
  any other ERROR.

tsubasa decides by `outcome` and `segments` only (P0.2: on `ERROR` its other fields carry defaults). It is GPL, so it
is run as a program, never imported (K1). Found beside Surasura's own exe when frozen (3.0 ships `tsubasa.exe` in its
bundle, T1), else on PATH (`tsubasa`, or `tsubasa.exe`); a test hands its own.

**A pairing's version** (`version`): a short hash of the record as hato wrote it. The runner keeps it with the pick and
looks again before mining: a pairing changed since (hato re-timed it, a new subtitle) → picked again (E17); after
mining it is left alone.

Standard library only; no Tk.
"""
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
from collections import namedtuple

from app.connect import stopping

log = logging.getLogger("surasura-cli")

TIMED, NOT_TIMED, RETRY = "timed", "not timed", "retry"
TIMEOUT_S = 120             # a file without a usable index is read whole: 10–30 s over a network share (P0.2)
CREATE_NO_WINDOW = 0x08000000
REFERENCES = ("text-track", "picture-track", "speech-mask")     # what tsubasa timed against (09-hato-layer v2 P13)
SOURCE = "source"               # a source folder's origin record's producer (library_store.SOURCE_PRODUCER)
NO_TRACK = "no subtitle track"   # tsubasa's ERROR for a raw video: nothing inside it to time against (P0.2)
TRUST_LABEL = "Trust my subtitles’ timing"                         # Settings → Anki & mining (settings_strings)
NO_CHECKER = ("Nothing on this PC can check its timing (no tsubasa), so no cards yet. If your subtitles are synced, "
              f"turn on {TRUST_LABEL} in Settings → Anki & mining.")
SPOT_MATCHED, SPOT_NOT_MATCHED = "match", "no-match"      # `lineup.MATCHED` / `NOT_MATCHED`
# tsubasa sure of the timing, but it changes part-way (two segments or more: a broadcast cut otherwise than the
# subtitle's source) — one shift can't cut it: not timed, and the runner has tsubasa re-time the library copy itself
# (`retime`; Michi-NT2, based on Mattias's #364)
PART_WAY = "Its timing changes part-way through the {media}, so no cards."
# Tsu-W: a raw video's speech — tsubasa didn't confirm its subtitle's timing by listening (its words or timing disagreed,
# or the words couldn't be checked); tsubasa's own reason goes to the log (PROVISIONAL)
SPEECH_REFUSED = ("Connect listened to its video and couldn't confirm the subtitle's timing, so no cards. Mine anyway "
                  "only if you know it plays in time.")
LISTENING = "listening"         # the job's saved progress step while tsubasa listens (`status.LISTENING`'s words)
SPOT_NOT_SAID = ("Connect listened to its video and the speech doesn't say its subtitle's lines (another language, a "
                 "dub, or another cut), so no cards: a card's audio would hold something else. Mine anyway only if "
                 "you know its audio says its lines.")
# Michi-T1 (PROVISIONAL words): the same, heard at another episode of its release (`runner.Steps._heard`)
SPOT_RELEASE_NOT_SAID = ("Connect listened to another episode of this release, and its speech doesn't say its "
                         "subtitle's lines (another language, a dub, or another cut), so no cards: a card's audio would "
                         "hold something else. Mine anyway only if you know its audio says its lines.")
# the verdicts a timed video is listened to after (`heard`): none of them heard its audio's words
HEARD_AFTER = frozenset(("hato", "track", "tsubasa"))
SPOT_NO_MATCH = ("Its subtitle doesn't match its audio where Connect listened, so no cards: a card's audio would hold "
                 "another line. Mine anyway only if you know it plays in time.")


def version(pairing):
    """A short, stable hash of a pairing record (None: no pairing)."""
    if not pairing:
        return None
    text = json.dumps(pairing, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# Tsu-W (tsubasa 0.1.13 `--vad`, based on Mattias's #452): the speech files tsubasa reads a raw video with — found where
# Anki Miner installs them for its own subtitle making, never bundled, never downloaded. Its whisper.cpp
# (`<its program's folder>\_internal\whisper.dll`) and, under its home's `asr_models\ggml` (3.10.1's
# `ggml_model_installer`), its Silero model and a whisper model, by the exact names Anki Miner writes — the ones
# tsubasa was measured with. The small model first: Tsu-V measured it separating right from wrong as cleanly as
# large-v3 at about a fifth of the time (~2 min an episode on CPU against ~11); large alone still listens, given longer.
SPEECH_LANGUAGES = ("ja",)      # Chinese is unmeasured on tsubasa's speech path (Sonic, 2026-11-15: wait)
SPEECH_LIBRARY = {"win32": "whisper.dll", "darwin": "libwhisper.dylib"}     # else libwhisper.so
SPEECH_VAD = "ggml-silero-v6.2.0.bin"
SPEECH_ASR = (("ggml-small-q5_1.bin", 20 * 60), ("ggml-large-v3-q5_0.bin", 60 * 60))    # (model, its check's timeout)
Speech = namedtuple("Speech", "args env timeout")


def speech_setup(language, settings=None, library=None, models=None):
    """Tsu-W: `Speech(["--vad"], the environment with TSUBASA_WHISPER / TSUBASA_VAD_MODEL / TSUBASA_ASR_MODEL, the
    listening run's timeout)` when a `language` library can listen and Anki Miner's whisper.cpp and both its models are
    on this PC, else None (tsubasa as before). `library` (the folder holding whisper.cpp) defaults to Anki Miner's
    program's own `_internal` (`anki_miner.find(settings)`: none under a test root), `models` to its home's
    `asr_models/ggml` (`anki_miner.home()`). Only looks: nothing is made or written."""
    if language not in SPEECH_LANGUAGES:
        return None
    try:
        return _speech_files(settings, library, models)
    except Exception:               # a look that fails (the registry, the home folder) is no speech: tsubasa as before
        log.warning("Connect couldn't look for Anki Miner's speech files", exc_info=True)
        return None


def _speech_files(settings, library, models):
    from app.connect import anki_miner
    if library is None:
        program = anki_miner.find(settings or {})
        if not program:
            return None
        library = os.path.join(os.path.dirname(program), "_internal")
    if models is None:
        models = os.path.join(anki_miner.home(), "asr_models", "ggml")
    if not os.path.isfile(os.path.join(library, SPEECH_LIBRARY.get(sys.platform, "libwhisper.so"))):
        return None
    vad = os.path.join(models, SPEECH_VAD)
    asr = next(((os.path.join(models, name), timeout) for name, timeout in SPEECH_ASR
                if os.path.isfile(os.path.join(models, name))), None)
    if not os.path.isfile(vad) or asr is None:
        return None
    env = dict(os.environ, TSUBASA_WHISPER=library, TSUBASA_VAD_MODEL=vad, TSUBASA_ASR_MODEL=asr[0])
    return Speech(["--vad"], env, asr[1])


def find_tsubasa():
    """tsubasa's program: the one Surasura's bundle ships beside its own exe (frozen: `tsubasa.exe` beside
    `Surasura.exe` and `surasura-cli.exe`, sharing `_internal`; T1), else one on PATH (a developer's pip install), else
    None (nothing here checks timing)."""
    from app.path_utils import is_frozen, program_beside
    if is_frozen():
        bundled = program_beside("tsubasa")
        if os.path.isfile(bundled):
            return bundled
    return shutil.which("tsubasa")


def check(pairing, video, subtitle, tsubasa=None, run=None, timeout=TIMEOUT_S, trust=False):
    """-> (TIMED, NOT_TIMED or RETRY, who decided: `hato` · `track` · `tsubasa` · `you` (`trust`) · None, the reason in plain
    words when not timed). RETRY: tsubasa didn't answer (timed out, couldn't start) — the runner asks again at its next
    look. `tsubasa`: its program (default: found on PATH); `run`: `subprocess.run`'s stand-in (tests); `trust`:
    `connect_trust_timing`. The job's *Stop* ends tsubasa within a second: `stopping.Stopped` (row 56)."""
    return fit(pairing, video, subtitle, tsubasa, run, timeout, trust)[:3]


def _sha256(path):
    digest = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
    except OSError:
        return None
    return digest.hexdigest()


# Surasura's own verdicts on a source folder's video (`library_store.fill_track`): its own track copied out (Michi-ST),
# a subtitle made from its own audio (Michi-NS)
OWN_VERDICTS = ("extracted", "transcribed")


def track_timed(pairing, subtitle):
    """Michi-ST (`app/tracks.py`): the subtitle is the video's own track, copied out by Surasura — its own record (a
    source folder's origin, `producer` "source"), `verdict` "extracted", and the library copy is that very file (its
    sha256): timed to that video, nothing to check. A copy changed since is checked as any other. Michi-NS
    (`app/no_subs.py`, Q5 ✅ Sonic 2026-10-31: mined like any timed subtitle): a subtitle Anki Miner made from the
    video's own audio (`verdict` "transcribed") is timed to that audio the same way."""
    pairing = pairing if isinstance(pairing, dict) else {}
    want = pairing.get("subtitle_sha256")
    if pairing.get("producer") != SOURCE or pairing.get("verdict") not in OWN_VERDICTS or             not isinstance(want, str) or not want or not subtitle:
        return False
    return _sha256(subtitle) == want.lower()


def hato_timed(pairing, subtitle):
    """hato's own verdict holds (09-hato-layer v2 *Connect's gate*): schema 1, `timed`, one segment, a reference
    Surasura knows (`REFERENCES`), and the library copy is the file hato timed (its sha256)."""
    pairing = pairing if isinstance(pairing, dict) else {}     # a row of another shape is no verdict of hato's
    timing = pairing.get("timing") if isinstance(pairing.get("timing"), dict) else {}
    if pairing.get("schema") != 1 or pairing.get("verdict") != "timed" or timing.get("segments") != 1:
        return False
    if timing.get("reference") not in REFERENCES:   # an unknown one means "check it yourself"
        return False
    want = pairing.get("subtitle_sha256")
    if not isinstance(want, str) or not want or not subtitle:
        return False
    return _sha256(subtitle) == want.lower()


# Released by the switch: Surasura's own records — a folder's or + Add's origin (library_store.SOURCE_PRODUCER) and a
# *Link…* (link.PRODUCER), which `connect register` refuses from any other program (connect_verbs.RESERVED) — and a
# YouTube / bilibili download's (`youtube`: Surasura's own, app/qt/windows.youtube_record, or a downloader the placing
# rules name): its transcript is that very video's, so no timing is in doubt whoever registered it.
OWN_PRODUCERS = ("source", "surasura", "youtube")


def others(pairing):
    """Did a pairing program write this record — hato (no producer named, or `hato`: `rules.rule_for` reads them so) or
    any other registering through `connect register`? Then its verdict stands and the switch never releases it. Only
    Surasura's own records (`OWN_PRODUCERS`) and no record at all (None) are released. A row that is there but empty, or
    of a shape Surasura doesn't know, waits."""
    if pairing is None:
        return False
    if not isinstance(pairing, dict):
        return True
    return str(pairing.get("producer") or "hato").strip() not in OWN_PRODUCERS


def fit(pairing, video, subtitle, tsubasa=None, run=None, timeout=TIMEOUT_S, trust=False, spot=None, speech=None,
        listening=None):
    """`check`, with the shift to cut by -> (verdict, who, why, offset in seconds: tsubasa's one segment's, else
    0.0). `spot()`: an audio file's spot-check (AB-Q5) -> SPOT_MATCHED / SPOT_NOT_MATCHED / None (no answer now), or a
    whole answer of its own (the speech model's question), passed on. `speech` (`speech_setup`'s, Tsu-W): a raw video
    is asked again with it, `listening()` called first (the row's words)."""
    if hato_timed(pairing, subtitle):
        return TIMED, "hato", None, 0.0
    if track_timed(pairing, subtitle):
        return TIMED, "audio" if pairing.get("verdict") == "transcribed" else "track", None, 0.0
    if spot is not None and _media(video) == "audio":
        heard = spot()
        if heard == SPOT_MATCHED:
            return TIMED, "spot-check", None, 0.0
        if heard == SPOT_NOT_MATCHED:
            return NOT_TIMED, "spot-check", SPOT_NO_MATCH, 0.0
        if isinstance(heard, tuple):
            return heard
    exe = tsubasa if tsubasa is not None else find_tsubasa()
    if not exe:
        if others(pairing):         # a pairing program paired it but didn't time it: the switch never releases that
            return NOT_TIMED, None, f"Not timed to its {_media(video)}, so no cards.", 0.0
        if trust:                   # you said your subtitles are synced: cut where the subtitle puts the lines
            return TIMED, "you", None, 0.0
        return NOT_TIMED, None, NO_CHECKER, 0.0
    command = [exe, "--pair", video, subtitle, "--dry-run", "--json", "--no-results"]
    try:
        stdout = _ask(command, timeout, run)
    except subprocess.TimeoutExpired:
        # no answer in time (a file read whole over a slow share or a slow disk): asked again — the hourglass says so
        # (LF56-1: Sonic's laptop sat at *Checking the timing* with no word why)
        return RETRY, "tsubasa", (f"Checking its timing took longer than {_span(timeout)}; Connect tries again at its "
                                  "next look."), 0.0
    except (OSError, subprocess.SubprocessError) as e:
        # no answer this time (a program that wouldn't start): asked again
        return RETRY, "tsubasa", (f"tsubasa couldn't check its timing this time ({type(e).__name__}); Connect tries "
                                  "again at its next look."), 0.0
    answer = _answer(stdout)
    outcome = (answer or {}).get("outcome")
    if outcome == "CONFIDENT":
        return _confident(answer, video)
    reason = (answer or {}).get("reason")
    raw = outcome == "ERROR" and isinstance(reason, str) and NO_TRACK in reason and not others(pairing)
    if raw and trust:               # nothing inside the video to time against, and you trust your subtitles
        return TIMED, "you", None, 0.0
    if raw and speech is not None and _media(video) == "video":
        heard = _listen_once(command, speech, run, listening, video, subtitle)
        if isinstance(heard, tuple):            # no answer this time: asked again
            return heard
        if heard is not None and heard.get("reference_kind") == SPEECH_MASK:
            if heard.get("outcome") == "CONFIDENT":     # read as any CONFIDENT answer: one segment, two, or none
                return _confident(heard, video)
            log.info("Connect: tsubasa listened to %s and didn't confirm its subtitle: %s", os.path.basename(video),
                     heard.get("reason"))
            return NOT_TIMED, "tsubasa", SPEECH_REFUSED, 0.0
        if heard is not None:                   # its speech not measured (an ERROR): the raw's reason, said as before
            outcome, reason = heard.get("outcome"), heard.get("reason")
            raw = outcome == "ERROR" and isinstance(reason, str) and NO_TRACK in reason
    if outcome in ("REFUSED", "ERROR"):
        return NOT_TIMED, "tsubasa", f"Not timed to its {_media(video)} ({outcome.lower()}), so no cards." + (
            f" tsubasa: {reason}" if isinstance(reason, str) and reason else "") + (
            f" If your subtitles are synced, turn on {TRUST_LABEL} in Settings → Anki & mining." if raw else ""), 0.0
    return NOT_TIMED, "tsubasa", "tsubasa gave no answer, so no cards.", 0.0


def heard(answer, video, spot):
    """Tier 1: `fit`'s answer for `video`, listened to (the module's *A timed video, heard*). `spot(offset)` ->
    SPOT_MATCHED / SPOT_NOT_MATCHED / None (no answer now). Anything but a video timed by hato, its track or tsubasa
    is answered as it was, never listened to."""
    verdict, who, _why, offset = answer
    if verdict != TIMED or who not in HEARD_AFTER or spot is None or _media(video) != "video":
        return answer
    if spot(offset) == SPOT_NOT_MATCHED:
        return NOT_TIMED, "spot-check", SPOT_NOT_SAID, 0.0
    return answer


def _confident(answer, video):
    """tsubasa's CONFIDENT answer -> `fit`'s: one segment timed at its offset, two or more part-way, none no timing."""
    segments = answer.get("segments")
    if isinstance(segments, list) and len(segments) == 1:
        offset = _offset(answer)
        if offset is None:          # nothing to cut by: 0.0 could be seconds off, so not timed
            return NOT_TIMED, "tsubasa", "tsubasa gave no shift to cut its lines by, so no cards.", 0.0
        return TIMED, "tsubasa", None, offset
    if isinstance(segments, list) and len(segments) > 1:
        return NOT_TIMED, "tsubasa", PART_WAY.format(media=_media(video)), 0.0
    return NOT_TIMED, "tsubasa", "tsubasa found no timing to cut its lines by, so no cards.", 0.0


def part_way(why):
    """Is `why` `fit`'s reason for a subtitle whose timing changes part-way (`PART_WAY`)? Only that one can be
    re-timed: a refusal, an error or no answer has no timing tsubasa could write."""
    return isinstance(why, str) and why in (PART_WAY.format(media="video"), PART_WAY.format(media="audio"))


# NEEDS-PLAY: where tsubasa's refusal says the timing goes wrong — its own words (verdict.py's one-stretch reason):
# "… but the first 18:00 wants its timing moved…", "… but 2:00-4:00 and 8:00-10:00 wants…", clocks M:SS or H:MM:SS
_STRETCH = re.compile(r"\bbut (?:(?P<first>the first )|(?P<clock>-?\d+(?::\d{2}){1,2})-)[^.]*? wants its timing moved")


def stretch_at(why):
    """NEEDS-PLAY: the second the first stretch tsubasa flagged starts at (0 for "the first …", and for a stretch it
    starts before 0: "-0:05-0:40"), or None — a reason that names no stretch (part-way, speech, gave up, no checker),
    one whose start tsubasa couldn't tell ("?"), or none at all."""
    got = _STRETCH.search(why) if isinstance(why, str) else None
    if got is None:
        return None
    if got.group("first"):
        return 0
    seconds = 0
    for part in got.group("clock").lstrip("-").split(":"):
        seconds = seconds * 60 + int(part)
    return 0 if got.group("clock").startswith("-") else seconds


RETIME_EXTENSIONS = (".srt", ".ass", ".ssa")     # what tsubasa writes back in its own format (place.EXTENSIONS)
# tsubasa's re-timed copy: its path, and the cues it dropped (in a stretch the video doesn't hold, or before its
# start: its answer's `dropped_in_gap` + `dropped_before_zero` — a cut broadcast's own)
Retimed = namedtuple("Retimed", "path dropped undetermined")
# `undetermined` (Tsu-U, from tsubasa 0.1.12's field; based on Mattias's Tsubasa-sync #2): [(lo, hi)] seconds of the
# written file where a line may sit on the wrong side of a cut (`unsure_in_written`), so no card is cut from a line
# starting inside one (`pick.pick`'s `unsure`). Empty from a tsubasa before 0.1.12.


def retime(video, subtitle, out_dir, tsubasa=None, run=None, timeout=TIMEOUT_S, speech=None):
    """Michi-NT2 (based on Mattias's #364): tsubasa's re-timed copy of `subtitle` for `video` -> `Retimed`, else None;
    RETRY when tsubasa gave no answer this time (it timed out, or couldn't start).
    `tsubasa --pair VIDEO SUB --out DIR --json --no-results`: every segment its own shift, written under `out_dir`
    only (emptied first) — an explicit pair never trashes anything, `--out` never writes beside the video or over
    the subtitle, `--no-results` records nothing of tsubasa's. None: not a text subtitle, no tsubasa, a refusal or
    an error, a write that failed, or no file inside `out_dir` where it says it wrote one. The job's *Stop* ends it as
    the check does (`stopping.Stopped`). `speech` (Tsu-W): a video tsubasa says has no subtitle track (its ERROR naming
    `NO_TRACK`) is asked again with `--vad` and its files — a video with a track is re-timed exactly as before."""
    if not subtitle or os.path.splitext(subtitle)[1].lower() not in RETIME_EXTENSIONS:
        return None
    exe = tsubasa if tsubasa is not None else find_tsubasa()
    if not exe:
        return None
    shutil.rmtree(out_dir, ignore_errors=True)
    os.makedirs(out_dir, exist_ok=True)
    command = [exe, "--pair", video, subtitle, "--out", out_dir, "--json", "--no-results"]
    try:
        answer = _answer(_ask(command, timeout, run)) or {}
        reason = answer.get("reason")
        if answer.get("outcome") == "ERROR" and isinstance(reason, str) and NO_TRACK in reason and \
                speech is not None and _media(video) == "video":
            answer = _answer(_ask(command + list(speech.args), max(timeout, speech.timeout), run, speech.env)) or {}
    except (subprocess.TimeoutExpired, OSError, subprocess.SubprocessError):
        return RETRY
    path = answer.get("output_path")
    if answer.get("outcome") != "CONFIDENT" or answer.get("write_failed") or not isinstance(path, str) or not path:
        return None
    root = os.path.normcase(os.path.realpath(out_dir)).rstrip("\\/") + os.sep
    if not os.path.normcase(os.path.realpath(path)).startswith(root) or not os.path.isfile(path):
        return None                 # never a file outside the job's own folder
    dropped = [answer.get(k) for k in ("dropped_in_gap", "dropped_before_zero")]
    return Retimed(path, sum(n for n in dropped if isinstance(n, int) and not isinstance(n, bool) and n > 0),
                   unsure_in_written(answer))


def undetermined(answer):
    """tsubasa's `undetermined` spans in its answer -> [(lo, hi)] seconds; anything not a pair of numbers, lo <= hi,
    left out (never a guess at what it meant)."""
    spans = answer.get("undetermined") if isinstance(answer, dict) else None
    out = []
    for span in spans if isinstance(spans, list) else ():
        if isinstance(span, (list, tuple)) and len(span) == 2:
            lo, hi = (_number(v) for v in span)
            if lo is not None and hi is not None and lo <= hi:
                out.append((lo, hi))
    return out


def unsure_in_written(answer):
    """Where, in the file tsubasa WROTE, a line may sit on the wrong side of a cut -> [(lo, hi)] seconds. Per cut,
    tsubasa's span (`undetermined`: the video's time) and that span moved by the jump (`d`, the next part's offset
    minus this one's): a line given the other part's offset is written there (Tsu-U review: on a +40 s jump a line
    written at 141 s for a span of 98-115 s). Segments that don't line up with the spans: the spans alone."""
    spans = undetermined(answer)
    segments = answer.get("segments") if isinstance(answer, dict) else None
    offsets = [_number(s[1]) if isinstance(s, (list, tuple)) and len(s) == 2 else None
               for s in (segments if isinstance(segments, list) else ())]
    out = []
    for i, (lo, hi) in enumerate(spans):
        out.append((lo, hi))
        if len(offsets) == len(spans) + 1 and None not in (offsets[i], offsets[i + 1]):
            d = offsets[i + 1] - offsets[i]
            if d:
                out.append((lo + d, hi + d))
    return out


def _media(path):
    """What the lines are cut from, in the reasons' words: "audio" for an audio file (Z-16: tsubasa 0.1.11 has no
    reference inside one — its ERROR names no subtitle track, a raw's — so it waits for *Trust my subtitles' timing*
    or *Mine anyway*, as a raw video does), else "video"."""
    from app.connect.anki_miner import is_audio
    return "audio" if is_audio(path) else "video"


def _span(seconds):
    """`timeout` in plain words: "2 minutes", "90 seconds"."""
    seconds = int(seconds)
    if seconds >= 60 and seconds % 60 == 0:
        return f"{seconds // 60} minute{'' if seconds == 60 else 's'}"
    return f"{seconds} second{'' if seconds == 1 else 's'}"


SPEECH_MASK = "speech mask"     # tsubasa's `reference_kind` for a pair timed against the speech (0.1.13, verdict.py)


def _listen(command, speech, run, listening):
    """Tsu-W: tsubasa asked again with `--vad` -> its answer (a dict; None: unreadable), or RETRY's whole tuple when it
    gave none this time (it took longer than `speech.timeout`, or wouldn't start). `listening()` first: minutes, not a
    second, and the row says so."""
    if listening is not None:
        listening()
    try:
        return _answer(_ask(command + list(speech.args), max(TIMEOUT_S, speech.timeout), run, speech.env))
    except subprocess.TimeoutExpired:
        return RETRY, "tsubasa", (f"Listening to its audio took longer than {_span(speech.timeout)}; Connect tries "
                                  "again at its next look."), 0.0
    except (OSError, subprocess.SubprocessError) as e:
        return RETRY, "tsubasa", (f"Listening to its audio didn't start this time ({type(e).__name__}); Connect tries "
                                  "again at its next look."), 0.0


def _listen_once(command, speech, run, listening, video, subtitle):
    """`_listen`, once an episode (RR-FIX: a Swap's job listened for 8.5 minutes, then the episode's own mining again):
    an answer on its speech (`SPEECH_MASK`, CONFIDENT or REFUSED) is kept per the subtitle's bytes, the video's size and time, the whisper
    model and tsubasa's own file (`lineup.listen_key`, in `spot.json`) and read by every later job of it. No answer,
    or speech that couldn't be measured, is never kept: asked again, as before."""
    from app.connect import lineup
    key = lineup.listen_key(video, subtitle, (speech.env or {}).get("TSUBASA_ASR_MODEL"), command[0])
    kept = lineup.listen_kept(key) if key else None
    if kept is not None:
        return kept
    heard = _listen(command, speech, run, listening)
    if key and isinstance(heard, dict) and heard.get("reference_kind") == SPEECH_MASK and heard.get("outcome") in (
            "CONFIDENT", "REFUSED"):
        lineup.keep_listen(key, heard)
    return heard


def _ask(command, timeout, run=None, env=None):
    """tsubasa's stdout: `_run`, or `run` (`subprocess.run`'s stand-in, tests) given `env` only when there is one."""
    if run is None:
        return _run(command, timeout) if env is None else _run(command, timeout, env)
    extra = {"env": env} if env is not None else {}
    return run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
               **extra).stdout


def _run(command, timeout, env=None):
    """tsubasa's stdout, waited for in slices (row 56, `stopping.wait`): the job's *Stop* ends it within a second and
    raises `stopping.Stopped` (the job stops before its fit check); past `timeout` it is ended and TimeoutExpired
    raised (asked again). `env`: its environment (Tsu-W's speech files), else Connect's own."""
    options = {"creationflags": CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    if env is not None:
        options["env"] = env
    proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            **options)
    if env is not None:             # Tsu-W: minutes of listening end with Connect, however it ends (as Anki Miner does)
        from app.connect import anki_miner
        anki_miner._bind(proc)
    try:
        return stopping.wait(proc, timeout, look_up=True)[0]
    except subprocess.TimeoutExpired:
        stopping.end(proc)
        raise


def _number(value):
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _offset(answer):
    """The shift, in seconds, tsubasa's answer says to cut its lines by, or None. Its real `--json` (0.1.10,
    `cli.as_json`): a top-level `offset` (the first segment's), read first, and `segments` as [start, offset] pairs.
    Anki Miner adds it to every subtitle time (`subtitle_offset`): a subtitle 2.4 s late reads -2.4."""
    offset = _number(answer.get("offset"))
    if offset is None:
        segments = answer.get("segments")
        first = segments[0] if isinstance(segments, list) and segments else None
        offset = _number(first[1]) if isinstance(first, list) and len(first) == 2 else None
    return offset


def _answer(stdout):
    """tsubasa's JSON line: the last line of its output that starts with `{`, or None."""
    text = stdout.decode("utf-8", errors="replace") if isinstance(stdout, bytes) else (stdout or "")
    for line in reversed(text.splitlines()):
        if line.lstrip().startswith("{"):
            try:
                value = json.loads(line)
            except ValueError:
                return None
            return value if isinstance(value, dict) else None
    return None
