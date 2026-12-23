"""Saved practice rounds (H9, Sonic 2026-10-28: "save their past ones (as an option) so they can choose to do it again,
as well as ask to save the responses as context for later").

One JSON file per round in `User Files/<lang>/practice/` (user data: never committed, never deleted or trimmed by
Surasura): the round's choices (role, kind, source), its words with their lines, so it can be done again exactly as it
was, and what the learner asked to keep — lines (the AI's checked replies, the learner's answers) and notes ("mixes up
冒険 and 危険"). A later round reads back only a little of it (`context`: the newest rounds' newest lines and notes,
CONTEXT_CHARS at most), so saved rounds never flood the AI's context. A round also keeps its `results`: each attempt
as the AI judged it (a produce round's `ERROR_TYPES`; any kind's category, severity and score), a log — produce's
word picking reads its own (`recent_results`), and `progress` sums every kind's (top mistakes, accuracy by week, days
in a row, a level per skill); nothing schedules from it. Beside the rounds, `profile.json`: what the learner told Piyo
about themselves (`profile` / `set_profile`).

Writes are Surasura's own files only: each save reads the round, adds to it and writes it whole with a temp file and
os.replace (`anki_sync._atomic_write_json`), under the `practice` lock, so a crash mid-save leaves the round as it was
and two AI sessions saving at once never lose each other's lines. Every other round is a file of its own, never
touched by a save. A file that can't be read is left alone: never listed, never written over.

The switch is `practice_keep_rounds` (settings.json, Settings → Connections; on by default, PROVISIONAL A6P-6): off,
nothing is saved and nothing saved is read back to the AI. The MCP server (app/cli/mcp_server.py) is the only caller.
`tests/test_practice_rounds.py`.
"""
import json
import os
import re
import secrets
from datetime import datetime, timedelta

FOLDER = "practice"
SETTING = "practice_keep_rounds"
TEXT_CHARS = 300                # one saved line or note, at most (an instruction to shorten it otherwise)
PER_SAVE = 20                   # lines (and notes) one save may add
CONTEXT_ROUNDS = 3              # the newest rounds with something kept that a new round reads back
CONTEXT_ITEMS = 6               # of each, its newest lines and notes
CONTEXT_CHARS = 1500            # everything a brief carries back, at most
CONTEXT_SCAN = 30               # the newest round files looked in for it (a round kept with nothing added is passed)
LIST_LIMIT = 50                 # past rounds one listing may give
LAST_SCAN = 5                   # round files `last_round` reads at most, newest first (unreadable ones passed over)
# A produce round's results (Piyo's output drills): how each attempt went, as the AI judged it — a log, read by no
# scheduler. One result: the round word (WORD_CHARS at most), its error type, which try it was (1 to TRIES_MOST), and
# whether it passed; a note (TEXT_CHARS at most) when the AI adds one.
ERROR_TYPES = ("retrieval_miss", "reading_error", "morphological_error", "collocation_mismatch", "tone_drift", "ok")
WORD_CHARS = 30
TRIES_MOST = 20
# Every kind's results (PIYO-FLUENT, 2026-12-12; after Fluent's feedback format, github.com/m98/fluent, MIT — the idea,
# none of its text): an attempt may also carry the mistake's category, its severity and a score out of SCORE_MOST.
# The categories by language (PROVISIONAL names): five shared, then each language's own. A produce round's error
# types each fall into one (`category_of`), so every kind's mistakes can be counted together.
CATEGORIES = {
    "ja": ("word_choice", "word_order", "grammar", "politeness", "spelling", "particles", "reading"),
    "zh": ("word_choice", "word_order", "grammar", "politeness", "spelling", "measure_words", "aspect"),
}
_ERROR_CATEGORY = {"retrieval_miss": "word_choice", "reading_error": "reading", "morphological_error": "grammar",
                   "collocation_mismatch": "word_choice", "tone_drift": "politeness", "ok": None}
SEVERITIES = ("red", "yellow", "green")         # 🔴 the meaning is lost · 🟡 understood, but wrong · 🟢 polish
SCORE_MOST = 10
PRODUCE = "produce"                             # its results keep their own shape: error_type and attempt required
# A word passed (ok) in a produce round is left out of the next produce rounds for this long (live testing,
# 2026-11-21: known gave 俳優, 跳躍, トロール three rounds running, all ok the first time): `recent_results`
FRESH_DAYS = 7
LABEL_CHARS = 60                # a result's pattern or rule (practice_reviews.LABEL_CHARS)
# Progress (PIYO-FLUENT s2, 2026-12-12; after Fluent's progress view, github.com/m98/fluent, MIT — the idea, none of
# its text; every name, count and level PROVISIONAL): read from the kept round files alone, no store of its own, and
# nothing schedules from it (Anki does). `progress`.
PROGRESS_DAYS = 90              # the rounds saved in this many days are read; a streak counts back this far at most
WEEKS = 4                       # accuracy per kind, the newest 4 weeks
PATTERNS_MOST = 5               # the top mistake patterns given (a round's brief takes the first AIM_AT)
AIM_AT = 3
AIM_SCAN = 60                   # a round's brief reads only the newest 60 round files for them (90 days of 20 a day: ~0.3 s)
EXAMPLE_CHARS = 120             # a pattern's example note, at most
# Each kind's skill (a result may say its own kind: a workout's steps); a level 0-5 per skill from its newest
# LEVEL_RESULTS answers: none yet 0; then by the share right (LEVELS), at most LEVEL_FEW_MOST under LEVEL_MIN answers
SKILLS = {"chat": "conversation", "reading": "reading", "quiz": "recognition", "recognize": "recognition",
          "cloze": "recognition", "produce": "output", "write": "writing", "review": "review",
          "dictation": "listening", "passage": "reading",
          "listen": "listening"}        # a result only: a question on a reading the learner heard (READING_QUESTIONS)
LEVEL_RESULTS = 20
LEVELS = ((90, 5), (80, 4), (65, 3), (50, 2), (0, 1))
LEVEL_MIN = 10
LEVEL_FEW_MOST = 2
TREND_ROUNDS = 3                # a skill's trend: its newest 3 rounds with answers (PROVISIONAL)
FEWER_FROM = 2                  # a pattern eased: fewer mistakes this week than the week before's (at least 2)
TREND_STEP = 10                 # points of accuracy between the oldest and the newest of them
# The learner's practice profile (a Piyo tool; no Settings row): what to explain in, their level, their interests,
# in practice/profile.json — user data, written whole under the `practice` lock, never deleted
PROFILE = "profile.json"
PROFILE_CHARS = 40
INTERESTS_MOST = 10
# PIYO-FLUENT s3 (after Fluent's setup; PROVISIONAL): the setup's fields — texts of PROFILE_CHARS, the day to reach the
# target level, minutes a day, and short lists (how many, how long each)
PROFILE_TEXTS = ("name", "explain_in", "level", "target_level", "goal", "style")
PROFILE_ABOUT = {"name": "what to call them", "explain_in": "the language to explain in",
                 "level": "the learner's own words: beginner, N3, HSK 4…", "target_level": "the level they aim at",
                 "goal": "why they learn: travel, work, an exam…", "style": "conversational, academic, immersive or "
                                                                         "balanced"}
PROFILE_LISTS = {"interests": (INTERESTS_MOST, PROFILE_CHARS), "focus": (5, PROFILE_CHARS), "plan": (12, 120)}
DAILY_MINUTES = (5, 240)
SETUP_KEYS = ("name", "explain_in", "level", "target_level", "daily_minutes", "goal", "plan")
SESSIONS = "sessions"
BACKUPS = "backups"
SESSION_CHARS = 120             # a strength or a focus, at most
STRENGTHS_MOST = 5
FOCUS_MOST = 3
ROUND_MINUTES_MOST = 120        # a round counts this many minutes at most (left open overnight)
PAUSE_MINUTES_MOST = 20         # a gap between a round's saves counts this many minutes at most: a pause is no practice
# A round file's shape: `round` is there and every key that is there holds this type, else the file "isn't a round" and is left alone (a save
# never writes over it, a listing and a read-back pass it over).
_SHAPE = (("round", dict), ("words", list), ("lines", list), ("notes", list), ("results", list))
_ID = re.compile(r"\d{8}-\d{6}-[0-9a-f]{8}\Z")


def keeps(settings):
    """Whether rounds are kept: settings.json's `practice_keep_rounds`, on unless it is set to false."""
    return (settings or {}).get(SETTING, True) is not False


def folder(language):
    from app.path_utils import get_user_files_path
    return os.path.join(get_user_files_path(language), FOLDER)


def shown(language, path):
    """A path in the language's practice/ as the AI may see it: from practice/ on, / between its parts (practice,
    practice/sessions/<file>.md) — never the full path, which holds the learner's account name."""
    from app.path_utils import get_user_files_path
    return os.path.relpath(path, get_user_files_path(language)).replace(os.sep, "/")


def new_id(now=None):
    """A round's id: when it started, and eight random hex digits (rounds started in one second never share one: two
    that did would be saved into one file)."""
    return (now or datetime.now()).strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(4)


def _path(language, round_id):
    if not isinstance(round_id, str) or not _ID.match(round_id):
        raise ValueError(f"No saved round {round_id!r}: pass a round_id from surasura_rounds or surasura_practice_start.")
    return os.path.join(folder(language), round_id + ".json")


def _read(path, language):
    """A round file -> its dict; None when there is none. ValueError when it is there but unreadable (it is left alone)."""
    from app.path_utils import read_text
    if not os.path.isfile(path):
        return None
    try:
        data = json.loads(read_text(path, language, errors="strict"))
    except (OSError, ValueError, UnicodeDecodeError) as e:
        raise ValueError(f"The saved round {os.path.basename(path)} can't be read, so it was left as it is ({e}).")
    if (not isinstance(data, dict) or not isinstance(data.get("round"), dict)
            or any(key in data and not isinstance(data[key], kind) for key, kind in _SHAPE)):
        raise ValueError(f"The saved round {os.path.basename(path)} isn't a round, so it was left as it is.")
    return data


def words(data):
    """A saved round's words as a brief uses them, each {word, orth, reading, lines: [{line, from}]} (and `kana`, the
    reading of `orth`, where the round kept it: 3.0.1); an entry that isn't one (a hand-edited file) is passed over."""
    out = []
    for w in data.get("words") or []:
        if isinstance(w, dict) and isinstance(w.get("word"), str) and w["word"]:
            lines = [{"line": x["line"], "from": x.get("from") if isinstance(x.get("from"), str) else ""}
                     for x in w.get("lines") or [] if isinstance(x, dict) and isinstance(x.get("line"), str)]
            out.append({"word": w["word"], "orth": w.get("orth") if isinstance(w.get("orth"), str) else w["word"],
                        "reading": w.get("reading") if isinstance(w.get("reading"), str) else "",
                        "lines": lines if isinstance(w.get("lines"), list) else []})
            if isinstance(w.get("kana"), str):
                out[-1]["kana"] = w["kana"]
    return out


def _texts(values, what):
    """The lines or notes a save adds, each stripped; too many or too long -> ValueError saying what to do."""
    if values is None:
        return []
    if isinstance(values, str):
        values = [values]
    out = [str(v).strip() for v in values if v is not None and str(v).strip()]
    if len(out) > PER_SAVE:
        raise ValueError(f"At most {PER_SAVE} {what} in one save: save the rest in another call.")
    for text in out:
        if len(text) > TEXT_CHARS:
            raise ValueError(f"Each of the {what} is kept short, {TEXT_CHARS} characters at most: shorten "
                             f"\"{text[:30]}…\" and save again. Nothing was saved.")
    return out


def category_of(error_type, language):
    """The category (CATEGORIES) a produce round's error type falls into, None for ok: a reading error is a reading
    one in Japanese, a spelling one (the character, its tone) in Chinese."""
    category = _ERROR_CATEGORY.get(error_type)
    return "spelling" if category == "reading" and language == "zh" else category


def _int_in(value, low, high):
    return not isinstance(value, bool) and isinstance(value, int) and low <= value <= high


def _results(values, language="ja", kind=None):
    """The results a save adds, each checked: {word, ok[, error_type, attempt, category, severity, score, kind,
    note]} — a produce round's (`kind` PRODUCE) need error_type and attempt, as they always did; every kind may add
    the mistake's category (`language`'s CATEGORIES), its severity (SEVERITIES), a score (0 to SCORE_MOST) and the
    kind the answer was (a workout's step: one of SKILLS' kinds). Anything else -> ValueError saying what to send.
    Nothing is saved when one is wrong."""
    if values is None:
        return []
    if isinstance(values, dict):
        values = [values]
    shape = "{word, error_type, attempt, ok}" if kind == PRODUCE else "{word, ok}"
    if not isinstance(values, list):
        raise ValueError(f"results is a list of {shape}.")
    if len(values) > PER_SAVE:
        raise ValueError(f"At most {PER_SAVE} results in one save: save the rest in another call.")
    categories = CATEGORIES.get(language, CATEGORIES["ja"])
    out = []
    for value in values:
        if not isinstance(value, dict):
            raise ValueError(f"Each result is {shape}. Nothing was saved.")
        extra = set(value) - {"word", "error_type", "attempt", "ok", "note", "category", "severity", "score", "kind",
                              "pattern", "rule", "review"}
        if extra:
            raise ValueError(f"A result holds word, ok, error_type, attempt and an optional category, severity, score, "
                             f"kind, pattern, rule, review and note, not {', '.join(sorted(map(str, extra)))}. Nothing "
                             f"was saved.")
        word, error, attempt, ok = (value.get(k) for k in ("word", "error_type", "attempt", "ok"))
        if not isinstance(word, str) or not word.strip() or len(word.strip()) > WORD_CHARS:
            raise ValueError(f"A result's word is the round word (a question's or a task's: its number, Q1, task 1), "
                             f"{WORD_CHARS} characters at most. Nothing was saved.")
        if (kind == PRODUCE or error is not None) and error not in ERROR_TYPES:
            raise ValueError(f"A result's error_type is one of {', '.join(ERROR_TYPES)}, not {error!r}. Nothing was "
                             f"saved.")
        if (kind == PRODUCE or attempt is not None) and not _int_in(attempt, 1, TRIES_MOST):
            raise ValueError(f"A result's attempt is which try it was: a number from 1 to {TRIES_MOST}. Nothing was "
                             f"saved.")
        if not isinstance(ok, bool):
            raise ValueError("A result's ok is true when the attempt passed, else false. Nothing was saved.")
        category, severity, score, step = (value.get(k) for k in ("category", "severity", "score", "kind"))
        if step is not None and (not isinstance(step, str) or step not in SKILLS):
            raise ValueError(f"A result's kind (a workout's step) is one of {', '.join(SKILLS)}, not {step!r}. "
                             f"Nothing was saved.")
        if category is not None and category not in categories:
            raise ValueError(f"A result's category is one of {', '.join(categories)}, not {category!r}. Nothing was "
                             f"saved.")
        if severity is not None and severity not in SEVERITIES:
            raise ValueError(f"A result's severity is one of {', '.join(SEVERITIES)}, not {severity!r}. Nothing was "
                             f"saved.")
        if score is not None and not _int_in(score, 0, SCORE_MOST):
            raise ValueError(f"A result's score is a whole number from 0 to {SCORE_MOST}. Nothing was saved.")
        labels = {}
        for key in ("pattern", "rule"):     # a mistake to bring back (PIYO-FLUENT s3: practice_reviews)
            label = value.get(key)
            if label is None:
                continue
            label = " ".join(str(label).split()) if isinstance(label, str) else None
            if not label or len(label) > LABEL_CHARS:
                raise ValueError(f"A result's {key} is a short label for the mistake to bring back (e.g. \"は vs が for "
                                 f"a new topic\", \"〜てしまう\"), {LABEL_CHARS} characters at most. Nothing was saved.")
            labels[key] = label
        if len(labels) > 1:
            raise ValueError("A result names a pattern or a rule, not both. Nothing was saved.")
        review = value.get("review")
        if review is not None:
            from app.practice_reviews import is_id
            if not is_id(review) or labels:
                raise ValueError("A result's review is the id of the review item it answers (from the round's "
                                 "review_items), and then no pattern or rule. Nothing was saved.")
            labels["review"] = review
        item = {"word": word.strip(), **({"error_type": error} if error is not None else {}),
                **({"attempt": attempt} if attempt is not None else {}), "ok": ok,
                **{k: v for k, v in (("category", category), ("severity", severity), ("score", score),
                                     ("kind", step)) if v is not None}, **labels}
        note = value.get("note")
        if note is not None:
            note = str(note).strip()
            if len(note) > TEXT_CHARS:
                raise ValueError(f"A result's note is kept short, {TEXT_CHARS} characters at most. Nothing was saved.")
            if note:
                item["note"] = note
        out.append(item)
    return out


def _session(done, summary, strengths, focus_next):
    """A round's end as the AI sums it up (Fluent's session analyzer, in our words): {summary, strengths, focus_next},
    each checked; {} when it isn't the end."""
    if not done:
        if summary or strengths or focus_next:
            raise ValueError("summary, strengths and focus_next go with done=true, at the round's end. Nothing was "
                             "saved.")
        return {}
    out = {}
    if summary is not None and str(summary).strip():
        if len(str(summary).strip()) > TEXT_CHARS:
            raise ValueError(f"A round's summary is a few lines, {TEXT_CHARS} characters at most. Nothing was saved.")
        out["summary"] = str(summary).strip()
    for key, values, most in (("strengths", strengths, STRENGTHS_MOST), ("focus_next", focus_next, FOCUS_MOST)):
        if values is None:
            continue
        values = [values] if isinstance(values, str) else values
        if not isinstance(values, list):
            raise ValueError(f"{key} is a list of short texts. Nothing was saved.")
        kept = [str(v).strip() for v in values if v is not None and str(v).strip()]
        if len(kept) > most or any(len(v) > SESSION_CHARS for v in kept):
            raise ValueError(f"{key}: at most {most}, each {SESSION_CHARS} characters at most. Nothing was saved.")
        if kept:
            out[key] = kept
    return out


_AUDIO = {}                         # (lines folder, its mtime) -> seconds: a made round's audio read once a process


def audio_seconds(language, round_id):
    """A listening round's voiced lines (practice/<round_id>/lines/NN.wav), in seconds: each heard once. 0 before
    they are made, or when they can't be read."""
    import wave
    here = os.path.join(folder(language), str(round_id or ""), "lines")
    total = 0.0
    try:
        names = [n for n in os.listdir(here) if n.endswith(".wav")]
        key = (here, os.path.getmtime(here), len(names))
    except OSError:
        return 0
    if key in _AUDIO:
        return _AUDIO[key]
    for name in names:
        try:
            with wave.open(os.path.join(here, name), "rb") as w:
                total += w.getnframes() / float(w.getframerate() or 1)
        except (OSError, EOFError, wave.Error):
            continue
    _AUDIO[key] = total
    return total


def minutes_of(data):
    """How long a round took, in whole minutes: from its start to its end (or its last save), each gap between its
    saves PAUSE_MINUTES_MOST at most when it has saves in between (a round paused for an hour, Piyo learning 2026-12-13: 72 minutes for ~25), 1 at
    least and ROUND_MINUTES_MOST at most (a chat left open overnight is no 12-hour session); 0 without both times. A
    listening round (made on the PC, never "ended") counts its audio, each line heard once."""
    choices = data.get("round") or {}
    if choices.get("kind") == "listening" and data.get("language") and data.get("round_id"):
        if str(choices.get("title") or "").lower().startswith("dictation"):
            return 0                        # a dictation's lines: its own round counts the time
        seconds = audio_seconds(data["language"], data["round_id"])
        return max(1, min(ROUND_MINUTES_MOST, round(seconds / 60))) if seconds else 0
    start, end = _when(data.get("started")), _when(data.get("ended") or data.get("saved"))
    if not start or not end or end < start:
        return 0
    stamps = [data.get("saved")] + [item.get("at") for key in ("lines", "notes", "results")
                                    for item in data.get(key) or [] if isinstance(item, dict)]
    if not data.get("ended"):           # not closed: up to its last work within a round's time, not a save days later
        cap = start + timedelta(minutes=ROUND_MINUTES_MOST)
        end = max((when for when in map(_when, stamps) if when and start <= when <= cap), default=start)
    marks = sorted({start, end} | {when for when in map(_when, stamps) if when and start <= when <= end})
    if len(marks) > 2:                  # saves between: a long gap among them is a pause; with none, nothing says so
        pause = timedelta(minutes=PAUSE_MINUTES_MOST)
        spent = sum((min(b - a, pause) for a, b in zip(marks, marks[1:])), timedelta())
    else:
        spent = end - start
    return max(1, min(ROUND_MINUTES_MOST, round(spent.total_seconds() / 60)))


def save(language, round_id, start=None, lines=None, notes=None, results=None, done=False, summary=None,
         strengths=None, focus_next=None):
    """Keep a round: written the first time with `start` (the brief's round: its choices and words), then each later
    save adds `lines`, `notes` and `results` (`_results`, in the round's kind's shape) and marks it done again. -> the round as
    saved. ValueError (said as what to do) for an unknown round, an unreadable file, too many or too long texts, a
    result that isn't one; `contract.CliError` (busy) when the lock is held."""
    from app.anki_sync import _atomic_write_json
    from app.cli import contract
    path = _path(language, round_id)
    lines, notes = _texts(lines, "lines"), _texts(notes, "notes")
    session = _session(done, summary, strengths, focus_next)
    backup_today(language)
    now = datetime.now().isoformat(timespec="seconds")
    with contract.take_lock("practice", "saving a practice round", wait=5.0):
        data = _read(path, language)
        if data is None:
            if not start:
                raise ValueError(f"No saved round {round_id}. Start a round with surasura_practice_start, or pick one "
                                 f"from surasura_rounds.")
            data = {"round_id": round_id, "language": language, "started": now,
                    "round": dict(start.get("round") or {}), "words": list(start.get("words") or []),
                    "lines": [], "notes": []}
        # the round's kind: produce's shape (a round with no kind is an older produce one, as `recent_results` reads it)
        results = _results(results, language, data["round"].get("kind", PRODUCE))
        _no_word_labels(results, data)
        data["saved"] = now
        for key, new in (("lines", lines), ("notes", notes)):
            data[key] = data.get(key, []) + [{"text": text, "at": now} for text in new]
        if results:
            data["results"] = data.get("results", []) + [dict(item, at=now) for item in results]
        if done:
            data["ended"] = now
            if session:
                data["session"] = session
        _atomic_write_json(path, data)
        _write_session_file(language, data)
    if results:                             # the round is kept: then its mistakes to bring back (practice_reviews)
        from app import practice_reviews
        try:
            reviewed = practice_reviews.apply(language, round_id, results)
        except Exception as e:              # reviews.json can't be read or is busy: the round is saved all the same,
            import logging                  # and says so (a save that looked failed would be sent again, twice kept)
            logging.getLogger(__name__).exception("Piyo's reviews weren't updated for %s", round_id)
            data = dict(data, reviews_note=str(e) if isinstance(e, ValueError) else
                        "The round is saved; its reviews weren't updated this time (the reviews file was busy or "
                        "unreadable). Don't save the results again.")
        else:
            if reviewed:
                data = dict(data, reviewed=reviewed)
    return data


def _no_word_labels(results, data):
    """A pattern or a rule is never one of the round's words: words are Anki's (ValueError, nothing saved)."""
    import unicodedata
    def norm(text):
        return unicodedata.normalize("NFKC", str(text)).strip()
    words = {norm(w.get(key)) for w in data.get("words") or [] if isinstance(w, dict) for key in ("word", "orth")
             if w.get(key)}
    for item in results:
        label = item.get("pattern") or item.get("rule")
        if label and norm(label) in words:
            raise ValueError(f"\"{label}\" is a round word: words come back in Anki, not here. Name the pattern "
                             "behind the mistake instead (e.g. \"を vs が with 好き\"), or leave pattern out. Nothing "
                             "was saved.")


def session_markdown(data):
    """A round as a session file (Fluent's session record, in our words): what was done, the time, the answers and
    their mean score, each mistake with its category, the strengths and what to work on next."""
    choices = data.get("round") or {}
    results = [r for r in data.get("results") or [] if isinstance(r, dict) and isinstance(r.get("ok"), bool)]
    right = sum(r["ok"] for r in results)
    scores = [r["score"] for r in results if _int_in(r.get("score"), 0, SCORE_MOST)]
    session = data.get("session") if isinstance(data.get("session"), dict) else {}
    out = [f"# {str(data.get('started', ''))[:10]} · {choices.get('kind', PRODUCE)} with {choices.get('role', '?')}",
           "", f"- Round: `{data.get('round_id', '')}` · source {choices.get('source', '?')}",
           f"- Time: {minutes_of(data)} min" + ("" if data.get("ended") else " (not ended)")]
    if results:
        out.append(f"- Answers: {right} of {len(results)} right" +
                   (f" · mean score {sum(scores) / len(scores):.1f}/10" if scores else ""))
    words = [w.get("orth") or w.get("word") for w in data.get("words") or [] if isinstance(w, dict) and w.get("word")]
    if words:
        out.append("- Words: " + "、".join(map(str, words)))
    if session.get("summary"):
        out += ["", session["summary"]]
    misses = [r for r in results if not r["ok"]]
    if misses:
        out += ["", "## Mistakes", "", "| Item | Category | Severity | Pattern | Note |", "| --- | --- | --- | --- | --- |"]
        for r in misses:
            cells = [r.get("word", ""), r.get("category", ""), r.get("severity", ""),
                     r.get("pattern") or r.get("rule") or r.get("review") or "", r.get("note", "")]
            out.append("| " + " | ".join(str(c).replace("|", "/").replace("\n", " ") for c in cells) + " |")
    for key, title in (("strengths", "Strengths"), ("focus_next", "Focus next")):
        if session.get(key):
            out += ["", f"## {title}", ""] + [f"- {item}" for item in session[key]]
    return "\n".join(out) + "\n"


def session_path(language, data):
    return os.path.join(folder(language), SESSIONS, f"{str(data.get('started', ''))[:10]}-{data['round_id']}.md")


def _write_session_file(language, data):
    """The round's session file, written again from the round on every save (a view: the round file is the record).
    A failure is only logged: the round is kept."""
    from app.anki_sync import _atomic_write_bytes
    try:
        os.makedirs(os.path.join(folder(language), SESSIONS), exist_ok=True)
        _atomic_write_bytes(session_path(language, data), session_markdown(data).encode("utf-8"))
    except OSError:
        import logging
        logging.getLogger(__name__).exception("the session file of %s wasn't written", data.get("round_id"))


LAST_SESSIONS = 3


def last_session(language):
    """The newest ended round's strengths and focus_next, with the strengths of the LAST_SESSIONS newest ended rounds
    (Fluent's session analyser: what holds across sessions; the newest LAST_SCAN round files looked in) -> {round_id,
    ended, strengths, focus_next[, strengths_lately, sessions]} or None."""
    found = []
    for _mtime, path in _newest(language)[:LAST_SCAN * LAST_SESSIONS]:
        try:
            data = _read(path, language)
        except ValueError:
            continue
        session = (data or {}).get("session")
        if isinstance(session, dict) and (session.get("focus_next") or session.get("strengths")):
            found.append((data, session))
            if len(found) == LAST_SESSIONS:
                break
    if not found:
        return None
    data, session = found[0]
    out = {"round_id": data.get("round_id"), "ended": str(data.get("ended", ""))[:16],
           **{k: session[k] for k in ("strengths", "focus_next") if isinstance(session.get(k), list)}}
    if len(found) > 1:
        lately = []
        for _d, s in found:
            for strength in s.get("strengths") or [] if isinstance(s.get("strengths"), list) else []:
                if isinstance(strength, str) and strength not in lately:  # vet: ok — a few sessions' few strengths, in order
                    lately.append(strength)
        out["strengths_lately"] = lately[:STRENGTHS_MOST]
        out["sessions"] = len(found)
    return out


def load(language, round_id):
    """A saved round -> its dict. ValueError when there is none or it can't be read."""
    data = _read(_path(language, round_id), language)
    if data is None:
        raise ValueError(f"No saved round {round_id}. surasura_rounds lists the past rounds.")
    return data


def _newest(language):
    """(mtime, path) of every round file, the latest saved first; [] when there is no folder."""
    try:
        entries = [(e.stat().st_mtime, e.path) for e in os.scandir(folder(language))
                   if e.is_file() and e.name.endswith(".json") and _ID.match(e.name[:-5])]
    except OSError:
        return []
    return sorted(entries, reverse=True)


def _looked_into(data):
    """Whether a round's file only keeps what was asked in a round looked into on the phone (app/piyo_phone/results.py):
    never saved as played, so no round, no day and no streak."""
    return bool(data.get("phone")) and not data.get("saved")


def recent_results(language, days=None, now=None):
    """What the produce rounds of the last `days` (FRESH_DAYS) logged -> (passed, missed): the words with an ok
    attempt, and the words with only misses. Read from the round files saved in that time (a file that can't be read
    is passed over; another kind's round too — a round with no kind is an older produce one); a result's own `at`
    must be in it too. Words as the AI logged them, NFKC."""
    import unicodedata
    from datetime import timedelta
    cutoff = (now or datetime.now()) - timedelta(days=FRESH_DAYS if days is None else days)
    passed, tried = set(), set()
    for mtime, path in _newest(language):
        if datetime.fromtimestamp(mtime) < cutoff:
            break                           # newest first: every file after it is older still
        try:
            data = _read(path, language)
        except ValueError:
            continue
        if (data or {}).get("round", {}).get("kind", PRODUCE) != PRODUCE:
            continue                        # a recognition or a cloze passed is no word said: produce's own log only
        for item in (data or {}).get("results") or []:
            if not isinstance(item, dict) or not isinstance(item.get("word"), str):
                continue
            try:
                when = datetime.fromisoformat(str(item.get("at") or ""))
            except ValueError:
                continue
            if when < cutoff:
                continue
            word = unicodedata.normalize("NFKC", item["word"]).strip()
            (passed if item.get("ok") is True else tried).add(word)
    return passed, tried - passed


def history(language):
    """Every kept round, however old (the Stats tab's Piyo achievements, 2026-12-17: totals that never go backwards)
    -> {"rounds": [each round's day, oldest first], "answers": [[day, ok], …] oldest first}. A round's day: its start,
    else its save; an answer's: its own `at`, else its round's. A file that can't be read is passed over."""
    rounds, answers = [], []
    for _mtime, path in _newest(language):
        try:
            data = _read(path, language)
        except ValueError:
            continue
        if not data or _looked_into(data):
            continue
        began = _when(data.get("started")) or _when(data.get("saved"))
        if began is not None:
            rounds.append(began)
        for item in data.get("results") or []:
            when = (_when(item.get("at")) or began) if isinstance(item, dict) else None
            if when is not None and isinstance(item.get("ok"), bool):      # (an answer with no time at all: no day)
                answers.append((when, item["ok"]))
    rounds.sort()
    answers.sort(key=lambda a: a[0])
    return {"rounds": [r.date().isoformat() for r in rounds],
            "answers": [[when.date().isoformat(), ok] for when, ok in answers]}


def _when(value):
    """A saved time -> a naive local datetime (a hand edit's time with a zone, in local time), None when it isn't one."""
    try:
        when = datetime.fromisoformat(str(value or ""))
        return when.astimezone().replace(tzinfo=None) if when.tzinfo else when
    except (ValueError, OverflowError, OSError):    # (a hand edit's year 1 with a zone can't be moved to local time)
        return None


def level_of(right):
    """A skill's level from its newest answers' oks (LEVEL_RESULTS at most): 0 with none; else by the share right
    (LEVELS), at most LEVEL_FEW_MOST while they are under LEVEL_MIN."""
    if not right:
        return 0
    share = 100 * sum(right) / len(right)
    level = next(level for least, level in LEVELS if share >= least)
    return min(level, LEVEL_FEW_MOST) if len(right) < LEVEL_MIN else level


def _fewer(halves):
    """[this week's mistakes, the week before's] -> whether the pattern eased: fewer this week than the FEWER_FROM or
    more the week before."""
    return bool(halves) and halves[1] >= FEWER_FROM and halves[0] < halves[1]


def progress(language, now=None, files=None, detail=False):
    """How the learner's practice is going, read from the round files saved in the last PROGRESS_DAYS whole days
    (`files`: the newest that many at most; a file that can't be read is passed over; nothing is written) -> {rounds,
    answers, lately: {right, of} (the newest LEVEL_RESULTS answers), last_practised, days_in_a_row[, or_more],
    patterns: [{category, mistakes, example: {word, kind[, note]}}] (the most mistakes first, PATTERNS_MOST),
    accuracy: {kind: [{week, right, of[, score]}]} (the newest WEEKS weeks, oldest first), levels: {skill: 0-5},
    skills_last: {skill: the day it was last practised}}; a pattern with fewer mistakes this week than the week before
    says fewer_lately.
    A mistake is a result not ok; its category is its own, or a produce error type's (`category_of`). A result's kind is
    its own (a workout's step), else its round's (a round with none: an older produce one). A practice day is one
    with a round started or anything saved in it. `detail` (the Stats tab, 2026-12-17) adds days: {date: answers
    that day} and kinds: the kinds of rounds kept, sorted."""
    from datetime import time, timedelta
    now = now or datetime.now()
    cutoff = datetime.combine(now.date() - timedelta(days=PROGRESS_DAYS), time.min)     # whole days: a day read is read whole
    weeks = {(now - timedelta(weeks=n)).isocalendar()[:2] for n in range(WEEKS)}
    days, mistakes, examples, tally, oks, every = set(), {}, {}, {}, {}, []
    minutes, sessions = {}, {}               # day -> minutes practised; skill -> [(when, right, of)] a round
    skill_last, halves = {}, {}             # skill -> its newest practice; category -> [mistakes this week, the week before]
    week_ago, two_weeks_ago = now - timedelta(days=7), now - timedelta(days=14)
    rounds = answers = 0
    per_day, kinds = {}, set()
    for mtime, path in _newest(language)[:files]:
        if datetime.fromtimestamp(mtime) < cutoff:
            break                           # newest first: every file after it is older still
        try:
            data = _read(path, language)
        except ValueError:
            continue
        if not data or _looked_into(data):
            continue
        rounds += 1
        round_kind = data["round"].get("kind", PRODUCE)
        if isinstance(round_kind, str):
            kinds.add(round_kind)
        stamps = [data.get("started"), data.get("saved")] + [item.get("at") for key in ("lines", "notes", "results")
                                                             for item in data.get(key) or [] if isinstance(item, dict)]
        days.update(when.date() for when in map(_when, stamps) if when and cutoff <= when <= now)
        began = _when(data.get("started"))
        if began and cutoff <= began <= now:
            minutes[began.date()] = minutes.get(began.date(), 0) + minutes_of(data)
            if isinstance(round_kind, str) and round_kind in SKILLS:
                skill = SKILLS[round_kind]
                skill_last[skill] = max(skill_last.get(skill, began), began)
        per_round = {}
        for item in data.get("results") or []:
            when = _when(item.get("at")) if isinstance(item, dict) else None
            if when is None or not cutoff <= when <= now or not isinstance(item.get("ok"), bool):
                continue
            answers += 1
            per_day[when.date().isoformat()] = per_day.get(when.date().isoformat(), 0) + 1
            every.append((when, item["ok"]))
            kind = item["kind"] if isinstance(item.get("kind"), str) and item["kind"] in SKILLS else round_kind
            if not isinstance(kind, str):
                continue
            week = when.isocalendar()[:2]
            if week in weeks:
                row = tally.setdefault((kind, week), [0, 0, []])
                row[0] += item["ok"]
                row[1] += 1
                if _int_in(item.get("score"), 0, SCORE_MOST):
                    row[2].append(item["score"])
            if kind in SKILLS:
                oks.setdefault(SKILLS[kind], []).append((when, item["ok"]))
                row = per_round.setdefault(SKILLS[kind], [when, 0, 0])
                row[0], row[1], row[2] = max(row[0], when), row[1] + item["ok"], row[2] + 1
            category, error = item.get("category"), item.get("error_type")
            if not isinstance(category, str):           # (a hand edit's list or number is no category)
                category = category_of(error, language) if isinstance(error, str) else None
            if item["ok"] or category not in CATEGORIES.get(language, CATEGORIES["ja"]):
                continue
            mistakes[category] = mistakes.get(category, 0) + 1
            if when >= two_weeks_ago:
                halves.setdefault(category, [0, 0])[0 if when >= week_ago else 1] += 1
            if category not in examples or when > examples[category][0]:
                word = item.get("word")
                example = {"word": word[:WORD_CHARS] if isinstance(word, str) else "", "kind": kind}
                note = str(item.get("note") or "").strip()
                if note:
                    example["note"] = note[:EXAMPLE_CHARS] + ("…" if len(note) > EXAMPLE_CHARS else "")
                examples[category] = (when, example)
        for skill, (when, right, of) in per_round.items():
            sessions.setdefault(skill, []).append((when, right, of))
            skill_last[skill] = max(skill_last.get(skill, when), when)
    streak, day = 0, now.date()
    if day not in days:
        day -= timedelta(days=1)            # nothing yet today: the run up to yesterday still holds
    while day in days:
        streak, day = streak + 1, day - timedelta(days=1)
    ranked = sorted(mistakes, key=lambda c: (-mistakes[c], -examples[c][0].timestamp()))[:PATTERNS_MOST]
    accuracy = {}
    for (kind, week), (right, of, scores) in sorted(tally.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        row = {"week": f"{week[0]}-W{week[1]:02d}", "right": right, "of": of}
        if scores:
            row["score"] = round(sum(scores) / len(scores), 1)
        accuracy.setdefault(kind, []).append(row)
    lately = [ok for _w, ok in sorted(every, key=lambda x: x[0], reverse=True)[:LEVEL_RESULTS]]
    out = {"rounds": rounds, "answers": answers, "lately": {"right": sum(lately), "of": len(lately)},
           "last_practised": max(days).isoformat() if days else None, "days_in_a_row": streak,
           "days_practised": len(days), "first_practised": min(days).isoformat() if days else None,
           "patterns": [dict({"category": c, "mistakes": mistakes[c], "example": examples[c][1]},
                             **({"fewer_lately": True} if _fewer(halves.get(c)) else {})) for c in ranked],
           "skills_last": {skill: when.date().isoformat() for skill, when in skill_last.items()},
           "accuracy": accuracy,
           "levels": {skill: level_of([ok for _w, ok in sorted(oks.get(skill, ()), key=lambda x: x[0],
                                                                 reverse=True)[:LEVEL_RESULTS]])
                      for skill in dict.fromkeys(SKILLS.values())}}
    if detail:
        out["days"], out["kinds"] = per_day, sorted(kinds)
    if streak and day < cutoff.date():
        out["or_more"] = True               # the run reaches the first day read: it may go back further
    week = now.isocalendar()[:2]
    daily = _daily_minutes(language)
    out["minutes"] = {"today": minutes.get(now.date(), 0),
                      "this_week": sum(m for d, m in minutes.items() if d.isocalendar()[:2] == week)}
    if daily:
        out["minutes"].update(daily_goal=daily, goal_days_this_week=sum(
            1 for d, m in minutes.items() if d.isocalendar()[:2] == week and m >= daily))
    out["trend"] = {skill: trend_of(rows) for skill, rows in sessions.items() if len(rows) >= 2}
    return out


# Achievements (PIYO-FLUENT s3, after Fluent's; every name and step PROVISIONAL): read from the kept rounds (and the
# profile and the reviews), never stored: each with the day it was first earned
ACHIEVEMENTS = (
    ("set_up", "Set up", "set up Piyo"),
    ("first_round", "First round", "finish a first round"),
    ("streak_3", "Three days running", "practise 3 days in a row"),
    ("streak_7", "A week running", "practise 7 days in a row"),
    ("streak_30", "A month running", "practise 30 days in a row"),
    ("streak_100", "A hundred days", "practise 100 days in a row"),
    ("rounds_10", "Ten rounds", "do 10 rounds"),
    ("rounds_50", "Fifty rounds", "do 50 rounds"),
    ("rounds_100", "A hundred rounds", "do 100 rounds"),
    ("every_kind", "Tried it all", "try every kind of round"),
    ("first_review", "First review", "do a first review round"),
    ("reviews_50", "Fifty reviews", "answer 50 reviews"),
    ("first_mastered", "First mastered", "take a mistake pattern to mastery 5"),
    ("goal_week", "Goal week", "meet the daily goal 7 days in a row"),
    ("clean_week", "Clean week", "a week of 3 or more practice days with no 🔴"),
)
ROUND_KINDS = ("chat", "reading", "quiz", "produce", "recognize", "cloze", "write", "workout", "review", "dictation")


def _all_rounds(language):
    """Every round file that can be read, oldest started first (a file that can't be read is passed over)."""
    out = []
    for _mtime, path in _newest(language):
        try:
            data = _read(path, language)
        except ValueError:
            continue
        if data and not _looked_into(data) and _when(data.get("started")):
            out.append(data)
    return sorted(out, key=lambda d: _when(d["started"]))


def achievements(language, now=None):
    """-> {earned: [{id, name, earned: YYYY-MM-DD}], locked: [{id, name, how}]}, replayed from every kept round."""
    from datetime import timedelta
    now = now or datetime.now()
    won = {}

    def win(key, day):
        if key not in won and day <= now.date():
            won[key] = day
    try:
        view = _profile_file(language)
    except ValueError:
        view = {}
    if not missing(_profile_view(view)):
        created = _when(view.get("created") or view.get("saved"))
        win("set_up", created.date() if created else now.date())
    days, minutes, kinds, reviews, reds = set(), {}, set(), 0, {}
    for n, data in enumerate(_all_rounds(language), 1):
        day = _when(data["started"]).date()
        if n == 1:
            win("first_round", day)
        for most in (10, 50, 100):
            if n == most:
                win(f"rounds_{most}", day)
        kind = data["round"].get("kind", PRODUCE)
        kinds.add(kind)
        if set(ROUND_KINDS) <= kinds:
            win("every_kind", day)
        if kind == "review":
            win("first_review", day)
        days.add(day)
        minutes[day] = minutes.get(day, 0) + minutes_of(data)
        for item in data.get("results") or []:
            if not isinstance(item, dict):
                continue
            if kind == "review" or item.get("review"):
                reviews += 1
                if reviews == 50:
                    win("reviews_50", day)
            if item.get("severity") == "red":
                reds.setdefault(day.isocalendar()[:2], True)
    run, last = 0, None
    for day in sorted(days):
        run = run + 1 if last and day - last == timedelta(days=1) else 1
        last = day
        for most in (3, 7, 30, 100):
            if run == most:
                win(f"streak_{most}", day)
    daily = _profile_view(view).get("daily_minutes")
    if daily:
        run, last = 0, None
        for day in sorted(d for d, m in minutes.items() if m >= daily):
            run = run + 1 if last and day - last == timedelta(days=1) else 1
            last = day
            if run == 7:
                win("goal_week", day)
    weeks = {}
    for day in days:
        weeks.setdefault(day.isocalendar()[:2], []).append(day)
    for week, in_it in sorted(weeks.items()):
        end = max(in_it) + timedelta(days=7 - max(in_it).isoweekday())
        if end < now.date() and len(in_it) >= 3 and week not in reds:
            win("clean_week", end)
    try:
        from app import practice_reviews
        mastered = [practice_reviews._when(i.get("last")) for i in practice_reviews.load(language).values()
                    if practice_reviews.mastery_of(i) == 5]
        if any(mastered):
            win("first_mastered", min(m for m in mastered if m).date())
    except ValueError:
        pass
    return {"earned": [{"id": key, "name": name, "earned": won[key].isoformat()} for key, name, _how in ACHIEVEMENTS
                       if key in won],
            "locked": [{"id": key, "name": name, "how": how} for key, name, how in ACHIEVEMENTS if key not in won]}


def goal_of(language, now=None):
    """Where the learner stands against their own goal: {level, target_level, target_date, weeks_left} as far as the
    profile says; None without a target."""
    now = now or datetime.now()
    try:
        view = profile(language)
    except ValueError:
        return None
    if not view.get("target_level") and not view.get("target_date"):
        return None
    out = {k: view[k] for k in ("level", "target_level", "target_date") if k in view}
    if "target_date" in view:
        out["weeks_left"] = max(0, round((_date(view["target_date"]) - now.date()).days / 7, 1))
    return out


def trend_of(rows):
    """A skill's way lately, from its newest TREND_ROUNDS rounds with answers [(when, right, of)]: improving when the
    newest is TREND_STEP points or more over the oldest of them, slipping when as far under, else steady."""
    newest = sorted(rows, key=lambda r: r[0])[-TREND_ROUNDS:]
    first, last = (100 * r[1] / r[2] for r in (newest[0], newest[-1]))
    return "improving" if last - first >= TREND_STEP else "slipping" if first - last >= TREND_STEP else "steady"


def _daily_minutes(language):
    try:
        return profile(language).get("daily_minutes")
    except ValueError:
        return None


def _profile_path(language):
    return os.path.join(folder(language), PROFILE)


def _profile_file(language):
    """profile.json as it is -> a dict ({} when there is none). ValueError when it is there but unreadable, or not a
    profile (it is left alone)."""
    from app.path_utils import read_text
    path = _profile_path(language)
    if not os.path.isfile(path):
        return {}
    try:
        data = json.loads(read_text(path, language, errors="strict"))
    except (OSError, ValueError, UnicodeDecodeError) as e:
        raise ValueError(f"The practice profile can't be read, so it was left as it is ({e}).")
    if not isinstance(data, dict):
        raise ValueError("The practice profile isn't one, so it was left as it is.")
    return data


def _fits(value, most=PROFILE_CHARS):
    return isinstance(value, str) and 0 < len(value.strip()) <= most


def _profile_view(data):
    """The profile as a brief carries it: a value a hand edit made odd (not text, too long, not a date) left out."""
    out = {k: data[k].strip() for k in PROFILE_TEXTS if _fits(data.get(k))}
    if isinstance(data.get("target_date"), str) and _date(data["target_date"]):
        out["target_date"] = data["target_date"]
    if _int_in(data.get("daily_minutes"), *DAILY_MINUTES):
        out["daily_minutes"] = data["daily_minutes"]
    for key, (most, chars) in PROFILE_LISTS.items():
        values = data.get(key)
        values = [v.strip() for v in values if _fits(v, chars)] if isinstance(values, list) else []
        if values:
            out[key] = values[:most]
    return out


def _date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def profile(language):
    """The learner's practice profile -> its fields as far as they are set ({} with none; a value a hand edit made odd
    is left out). ValueError when the file can't be read (it is left alone)."""
    return _profile_view(_profile_file(language))


def missing(view):
    """The setup's fields (SETUP_KEYS) a profile doesn't have yet."""
    return [k for k in SETUP_KEYS if k not in view]


def _profile_text(value, what, most=PROFILE_CHARS):
    if not isinstance(value, str) or len(value.strip()) > most:
        raise ValueError(f"{what} is a few words, {most} characters at most. Nothing was saved.")
    return value.strip()


def _given(fields):
    """The profile fields a call sets, each checked (None: left as it is; "" or []: cleared) -> {key: value}."""
    given = {}
    for key, value in fields.items():
        if value is None:
            continue
        if key in PROFILE_TEXTS:
            given[key] = _profile_text(value, f"{key} ({PROFILE_ABOUT[key]})")
        elif key == "target_date":
            if value != "" and _date(value) is None:
                raise ValueError("target_date is the day they want to reach target_level by, as YYYY-MM-DD. Nothing "
                                 "was saved.")
            given[key] = _date(value).isoformat() if value != "" else value
        elif key == "daily_minutes":
            if value != "" and value != 0 and not _int_in(value, *DAILY_MINUTES):
                raise ValueError(f"daily_minutes is how long they want to practise a day: {DAILY_MINUTES[0]} to "
                                 f"{DAILY_MINUTES[1]}. Nothing was saved.")
            given[key] = value or None
        elif key in PROFILE_LISTS:
            most, chars = PROFILE_LISTS[key]
            if isinstance(value, str):
                value = [value]
            if not isinstance(value, list):
                raise ValueError(f"{key} is a list of short texts. Nothing was saved.")
            kept = [i for i in dict.fromkeys(_profile_text(i, f"Each of {key}", chars) for i in value) if i]
            if len(kept) > most:
                raise ValueError(f"At most {most} {key}. Nothing was saved.")
            given[key] = kept
        else:
            raise ValueError(f"The profile has no {key}. Nothing was saved.")
    return given


def set_profile(language, explain_in=None, level=None, interests=None, start_over=False, **fields):
    """Set what is given of the practice profile (None: left as it is; "" or []: cleared), read back whole, and
    write it whole (a temp file and os.replace, under the `practice` lock); keys a later Surasura added are kept.
    `start_over`: the profile as it was is kept beside it first (profile-YYYYMMDD.json, never deleted) and only what
    is given now is set. -> the profile (`profile`). ValueError (said as what to do) for a value that isn't one or a
    file that can't be read; `contract.CliError` (busy) when the lock is held."""
    from app.anki_sync import _atomic_write_json
    from app.cli import contract
    given = _given(dict(fields, explain_in=explain_in, level=level, interests=interests))
    if not given and not start_over:
        return profile(language)
    with contract.take_lock("practice", "saving the practice profile", wait=5.0):
        data = _profile_file(language)      # unreadable: ValueError, the file left as it is
        if start_over and data:
            stamp, n = datetime.now().strftime("%Y%m%d"), 1
            kept = os.path.join(folder(language), f"profile-{stamp}.json")
            while os.path.exists(kept):
                n += 1
                kept = os.path.join(folder(language), f"profile-{stamp}-{n}.json")
            _atomic_write_json(kept, data)
            data = {}
        if "daily_minutes" in given and given["daily_minutes"] != data.get("daily_minutes"):
            data["daily_minutes_set"] = datetime.now().isoformat(timespec="seconds")   # the pace counts from here
        for key, value in given.items():
            if value:
                data[key] = value
            else:
                data.pop(key, None)
        data["saved"] = datetime.now().isoformat(timespec="seconds")
        data.setdefault("created", data["saved"])
        if not profile_shape_ok(data):
            raise ValueError("The practice profile wasn't saved: it came out of shape (the file was left as it was).")
        backup_today(language)
        _atomic_write_json(_profile_path(language), data)
    ensure_folders(language)
    return _profile_view(data)


BACKUP_DAYS = 30                # Piyo's own dated backups kept this long (PROVISIONAL); the round files never trimmed
_DATED = re.compile(r"\d{8}\Z")


def backup_to(language, name):
    """Copy every file of practice/ (rounds, reviews, profile: the folders in it aside) into practice/backups/<name>/,
    replacing what was there -> the folder, or None when there is nothing to copy or a file can't be copied (logged;
    the copy before it stays: a folder there is always a whole copy)."""
    import shutil
    source = folder(language)
    try:
        files = [e for e in os.scandir(source) if e.is_file() and e.name.endswith(".json")]
    except OSError:
        return None
    if not files:
        return None
    target = os.path.join(source, BACKUPS, name)
    building = target + ".part"             # copied whole first: a dated folder there is a finished one
    shutil.rmtree(building, ignore_errors=True)
    os.makedirs(building, exist_ok=True)
    for entry in files:
        try:
            shutil.copy2(entry.path, os.path.join(building, entry.name))
        except OSError:
            import logging
            logging.getLogger(__name__).exception("Piyo's backup passed over %s", entry.name)
            shutil.rmtree(building, ignore_errors=True)
            return None
    shutil.rmtree(target, ignore_errors=True)
    os.replace(building, target)
    return target


def backup_today(language, now=None):
    """Once a day, before the day's first write: a copy of practice/ in practice/backups/YYYYMMDD/ (Fluent's daily
    backup); the dated copies older than BACKUP_DAYS go — Piyo's own copies only, never another folder or a round.
    -> the folder made, or None (made already today, or nothing to copy). Never raises: a backup that fails is
    logged, and the write goes on."""
    from datetime import timedelta
    now = now or datetime.now()
    try:
        backups = os.path.join(folder(language), BACKUPS)
        made = None
        if not os.path.isdir(os.path.join(backups, now.strftime("%Y%m%d"))):
            made = backup_to(language, now.strftime("%Y%m%d"))
        oldest = (now - timedelta(days=BACKUP_DAYS)).strftime("%Y%m%d")
        for entry in os.scandir(backups) if os.path.isdir(backups) else ():
            if entry.is_dir() and _DATED.match(entry.name) and entry.name < oldest:
                import shutil
                shutil.rmtree(entry.path, ignore_errors=True)
        return made
    except OSError:
        import logging
        logging.getLogger(__name__).exception("Piyo's daily backup wasn't made")
        return None


def profile_shape_ok(data):
    """Whether `data` is a profile Piyo can read back: a dict whose known fields hold their types (checked before every
    write; a field a later Surasura added is let through)."""
    if not isinstance(data, dict):
        return False
    for key in PROFILE_TEXTS:
        if key in data and not isinstance(data[key], str):
            return False
    if "daily_minutes" in data and not _int_in(data["daily_minutes"], *DAILY_MINUTES):
        return False
    return all(isinstance(data[k], list) and all(isinstance(v, str) for v in data[k]) for k in PROFILE_LISTS
               if k in data)


def ensure_folders(language):
    """Piyo's folders, made when missing: practice/, its sessions/ (one markdown file a round) and backups/."""
    for sub in ("", SESSIONS, BACKUPS):
        os.makedirs(os.path.join(folder(language), sub), exist_ok=True)


def last_round(language):
    """Kantan-B2 (AUDIT A4, finding 10): the newest saved round as Settings' Piyo row (and Things to try's Piyo quest)
    reads it -> (when it was last saved: a datetime, its file's time; how many words it had), or None when no round is
    kept. A file that can't be read is passed over for the next (LAST_SCAN at most). One folder listing and a small read:
    a worker's call."""
    for mtime, path in _newest(language)[:LAST_SCAN]:
        try:
            data = _read(path, language)
        except ValueError:
            continue
        if data:
            return datetime.fromtimestamp(mtime), len(words(data))
    return None


def rounds(language, limit=10):
    """The past rounds, the latest saved first, at most `limit` (LIST_LIMIT): each its id, when, choices, words and how
    much is kept. A file that can't be read is passed over."""
    from app.cli import contract
    out = []
    for _mtime, path in _newest(language):
        if len(out) >= min(limit, LIST_LIMIT):
            break
        try:
            data = _read(path, language)
        except ValueError:
            contract.log.warning("practice: %s can't be read; left as it is", path)
            continue
        out.append({"round_id": os.path.basename(path)[:-5], "started": data.get("started"), "saved": data.get("saved"),
                    **_choices(data),
                    "round_words": [w["orth"] for w in words(data)],
                    "lines_kept": len(_texts_of(data, "lines")), "notes_kept": len(_texts_of(data, "notes")),
                    **({"results_kept": len(data["results"])} if data.get("results") else {})})
    return out


def _choices(data):
    """A round's role, kind, source and number of words (a listening round's voice) as listed and read back: a value a
    hand edit made long or odd is left out (it would otherwise flood the AI's context)."""
    return {k: v for k, v in data["round"].items()
            if k in ("role", "kind", "source", "words", "voice") and isinstance(v, (str, int)) and len(str(v)) <= 20}


def _texts_of(data, key):
    return [item["text"] for item in data.get(key) or [] if isinstance(item, dict) and isinstance(item.get("text"), str)]


def context(language, first=None):
    """What a new round reads back: the newest CONTEXT_ROUNDS rounds with lines or notes kept (`first`, the round done
    again, before them), each its newest CONTEXT_ITEMS notes and lines, newest first, CONTEXT_CHARS in all."""
    picked = []
    again = _path(language, first) if first else None
    others = [path for _m, path in _newest(language)[:CONTEXT_SCAN] if path != again]
    for path in ([again] if again else []) + others:
        if len([p for p in picked if p[0] != again]) >= CONTEXT_ROUNDS:
            break
        try:
            data = _read(path, language)
        except ValueError:
            continue
        if not data:
            continue
        notes, lines = _texts_of(data, "notes")[::-1], _texts_of(data, "lines")[::-1]
        if notes or lines:
            picked.append((path, data, notes[:CONTEXT_ITEMS], lines[:CONTEXT_ITEMS]))
    out, left = [], CONTEXT_CHARS
    for path, data, notes, lines in picked:
        kept = {"notes": [], "lines": []}
        for key, texts in (("notes", notes), ("lines", lines)):
            for text in texts:
                if len(text) > left:
                    continue                # too long for what is left: an older, shorter one may still fit
                kept[key].append(text)
                left -= len(text)
        if kept["notes"] or kept["lines"]:
            choices = _choices(data)
            out.append({"round_id": os.path.basename(path)[:-5], "role": choices.get("role"),
                        "kind": choices.get("kind"), **kept})
    return out
