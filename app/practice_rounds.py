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
from datetime import datetime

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
# Each kind's skill (a result may say its own kind: a mix round's steps); a level 0-5 per skill from its newest
# LEVEL_RESULTS answers: none yet 0; then by the share right (LEVELS), at most LEVEL_FEW_MOST under LEVEL_MIN answers
SKILLS = {"chat": "conversation", "reading": "reading", "quiz": "recognition", "recognize": "recognition",
          "cloze": "recognition", "produce": "output", "write": "writing", "review": "review"}
LEVEL_RESULTS = 20
LEVELS = ((90, 5), (80, 4), (65, 3), (50, 2), (0, 1))
LEVEL_MIN = 10
LEVEL_FEW_MOST = 2
# The learner's practice profile (a Piyo tool; no Settings row): what to explain in, their level, their interests,
# in practice/profile.json — user data, written whole under the `practice` lock, never deleted
PROFILE = "profile.json"
PROFILE_CHARS = 40
INTERESTS_MOST = 10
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
    kind the answer was (a mix round's step: one of SKILLS' kinds). Anything else -> ValueError saying what to send.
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
            raise ValueError(f"A result's kind (a mix round's step) is one of {', '.join(SKILLS)}, not {step!r}. "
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


def save(language, round_id, start=None, lines=None, notes=None, results=None):
    """Keep a round: written the first time with `start` (the brief's round: its choices and words), then each later
    save adds `lines`, `notes` and `results` (`_results`, in the round's kind's shape) and marks it done again. -> the round as
    saved. ValueError (said as what to do) for an unknown round, an unreadable file, too many or too long texts, a
    result that isn't one; `contract.CliError` (busy) when the lock is held."""
    from app.anki_sync import _atomic_write_json
    from app.cli import contract
    path = _path(language, round_id)
    lines, notes = _texts(lines, "lines"), _texts(notes, "notes")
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
        _atomic_write_json(path, data)
    if results:                             # the round is kept: then its mistakes to bring back (practice_reviews)
        from app import practice_reviews
        try:
            reviewed = practice_reviews.apply(language, round_id, results)
        except ValueError as e:             # reviews.json can't be read: the round is kept, the reviews left alone
            data = dict(data, reviews_note=str(e))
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


def _when(value):
    """A saved time -> a naive local datetime (a hand edit's time with a zone, in local time), None when it isn't one."""
    try:
        when = datetime.fromisoformat(str(value or ""))
    except ValueError:
        return None
    return when.astimezone().replace(tzinfo=None) if when.tzinfo else when


def level_of(right):
    """A skill's level from its newest answers' oks (LEVEL_RESULTS at most): 0 with none; else by the share right
    (LEVELS), at most LEVEL_FEW_MOST while they are under LEVEL_MIN."""
    if not right:
        return 0
    share = 100 * sum(right) / len(right)
    level = next(level for least, level in LEVELS if share >= least)
    return min(level, LEVEL_FEW_MOST) if len(right) < LEVEL_MIN else level


def progress(language, now=None, files=None):
    """How the learner's practice is going, read from the round files saved in the last PROGRESS_DAYS whole days
    (`files`: the newest that many at most; a file that can't be read is passed over; nothing is written) -> {rounds,
    answers, lately: {right, of} (the newest LEVEL_RESULTS answers), last_practised, days_in_a_row[, or_more],
    patterns: [{category, mistakes, example: {word, kind[, note]}}] (the most mistakes first, PATTERNS_MOST),
    accuracy: {kind: [{week, right, of[, score]}]} (the newest WEEKS weeks, oldest first), levels: {skill: 0-5}}.
    A mistake is a result not ok; its category is its own, or a produce error type's (`category_of`). A result's kind is
    its own (a mix round's step), else its round's (a round with none: an older produce one). A practice day is one
    with a round started or anything saved in it."""
    from datetime import time, timedelta
    now = now or datetime.now()
    cutoff = datetime.combine(now.date() - timedelta(days=PROGRESS_DAYS), time.min)     # whole days: a day read is read whole
    weeks = {(now - timedelta(weeks=n)).isocalendar()[:2] for n in range(WEEKS)}
    days, mistakes, examples, tally, oks, every = set(), {}, {}, {}, {}, []
    rounds = answers = 0
    for mtime, path in _newest(language)[:files]:
        if datetime.fromtimestamp(mtime) < cutoff:
            break                           # newest first: every file after it is older still
        try:
            data = _read(path, language)
        except ValueError:
            continue
        if not data:
            continue
        rounds += 1
        round_kind = data["round"].get("kind", PRODUCE)
        stamps = [data.get("started"), data.get("saved")] + [item.get("at") for key in ("lines", "notes", "results")
                                                             for item in data.get(key) or [] if isinstance(item, dict)]
        days.update(when.date() for when in map(_when, stamps) if when and cutoff <= when <= now)
        for item in data.get("results") or []:
            when = _when(item.get("at")) if isinstance(item, dict) else None
            if when is None or not cutoff <= when <= now or not isinstance(item.get("ok"), bool):
                continue
            answers += 1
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
            category, error = item.get("category"), item.get("error_type")
            if not isinstance(category, str):           # (a hand edit's list or number is no category)
                category = category_of(error, language) if isinstance(error, str) else None
            if item["ok"] or category not in CATEGORIES.get(language, CATEGORIES["ja"]):
                continue
            mistakes[category] = mistakes.get(category, 0) + 1
            if category not in examples or when > examples[category][0]:
                word = item.get("word")
                example = {"word": word[:WORD_CHARS] if isinstance(word, str) else "", "kind": kind}
                note = str(item.get("note") or "").strip()
                if note:
                    example["note"] = note[:EXAMPLE_CHARS] + ("…" if len(note) > EXAMPLE_CHARS else "")
                examples[category] = (when, example)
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
           "patterns": [{"category": c, "mistakes": mistakes[c], "example": examples[c][1]} for c in ranked],
           "accuracy": accuracy,
           "levels": {skill: level_of([ok for _w, ok in sorted(oks.get(skill, ()), key=lambda x: x[0],
                                                                 reverse=True)[:LEVEL_RESULTS]])
                      for skill in dict.fromkeys(SKILLS.values())}}
    if streak and day < cutoff.date():
        out["or_more"] = True               # the run reaches the first day read: it may go back further
    return out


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


def _fits(value):
    return isinstance(value, str) and 0 < len(value.strip()) <= PROFILE_CHARS


def _profile_view(data):
    """The profile as a brief carries it: a value a hand edit made odd (not text, too long) left out."""
    out = {k: data[k].strip() for k in ("explain_in", "level") if _fits(data.get(k))}
    interests = data.get("interests")
    interests = [i.strip() for i in interests if _fits(i)] if isinstance(interests, list) else []
    if interests:
        out["interests"] = interests[:INTERESTS_MOST]
    return out


def profile(language):
    """The learner's practice profile -> {explain_in, level, interests} as far as it is set ({} with none; a value a
    hand edit made odd is left out). ValueError when the file can't be read (it is left alone)."""
    return _profile_view(_profile_file(language))


def _profile_text(value, what):
    if not isinstance(value, str) or len(value.strip()) > PROFILE_CHARS:
        raise ValueError(f"{what} is a few words, {PROFILE_CHARS} characters at most. Nothing was saved.")
    return value.strip()


def set_profile(language, explain_in=None, level=None, interests=None):
    """Set what is given of the practice profile (None: left as it is; "" or []: cleared), read back whole, and
    write it whole (a temp file and os.replace, under the `practice` lock); keys a later Surasura added are kept.
    -> the profile (`profile`). ValueError (said as what to do) for a value that isn't one or a file that can't be
    read; `contract.CliError` (busy) when the lock is held."""
    from app.anki_sync import _atomic_write_json
    from app.cli import contract
    given = {}
    for key, value, what in (("explain_in", explain_in, "explain_in (the language to explain in)"),
                             ("level", level, "level (the learner's own words: beginner, N3, HSK 4…)")):
        if value is not None:
            given[key] = _profile_text(value, what)
    if interests is not None:
        if isinstance(interests, str):
            interests = [interests]
        if not isinstance(interests, list):
            raise ValueError("interests is a list of a few words each. Nothing was saved.")
        kept = list(dict.fromkeys(_profile_text(i, "Each interest") for i in interests))
        kept = [i for i in kept if i]
        if len(kept) > INTERESTS_MOST:
            raise ValueError(f"At most {INTERESTS_MOST} interests. Nothing was saved.")
        given["interests"] = kept
    if not given:
        return profile(language)
    with contract.take_lock("practice", "saving the practice profile", wait=5.0):
        data = _profile_file(language)      # unreadable: ValueError, the file left as it is
        for key, value in given.items():
            if value:
                data[key] = value
            else:
                data.pop(key, None)
        data["saved"] = datetime.now().isoformat(timespec="seconds")
        _atomic_write_json(_profile_path(language), data)
    return _profile_view(data)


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
