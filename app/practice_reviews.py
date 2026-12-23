"""Piyo's reviews (PIYO-FLUENT s3, 2026-12-13; after Fluent's spaced repetition, github.com/m98/fluent, MIT — the
idea, none of its text; every name, number and grade PROVISIONAL): the learner's mistake patterns and grammar rules
come back on a schedule, FSRS-7's (app/fsrs7.py). Never a word: Anki schedules the words, and Surasura picks them.

One file, `practice/reviews.json` beside the round files: {"items": {id: item}, "saved"}. An item is made when a
round's result misses with a `pattern` ("は vs が for a new topic") or a `rule` ("〜てしまう"), and rated by every
later result on it (its label again, or `review`: its id, in a review round). A round rates an item once, with the
worst of its grades there: the item keeps its state from before the round (`before`), and a second result in the same
round rates it again from that state. Examples (the newest EXAMPLES_MOST) and a history (HISTORY_MOST) go with it.

Written whole with a temp file and os.replace under the `practice` lock, as the round files are; a file that can't be
read is left as it is (ValueError says so). Only practice_rounds.save writes it, and only while rounds are kept.
`tests/test_practice_reviews.py`.
"""
import json
import os
import re
import unicodedata
from datetime import datetime, timedelta

from app import fsrs7

FILE = "reviews.json"
TYPES = ("pattern", "rule")
LABEL_CHARS = 60
EXAMPLE_CHARS = 120
EXAMPLES_MOST = 3
HISTORY_MOST = 50
SHOWN_MOST = 20                 # today's items one queue shows
REVIEW_MOST = 20                # the items one review round takes, at most
# Mastery 0-5 from the slow stability (days): no review yet 0, then up the steps (PROVISIONAL)
MASTERY_DAYS = ((1, 1), (7, 2), (21, 3), (60, 4))
_ID = re.compile(r"[^\W_][\w\-]{0,80}\Z")


def path(language):
    from app.practice_rounds import folder
    return os.path.join(folder(language), FILE)


def item_id(category, label):
    """An item's id: its category and label, NFKC, lowercase, spaces as -: one id for the same pattern however it's
    written (half-width kana, extra spaces)."""
    text = unicodedata.normalize("NFKC", f"{category}-{label}").strip().lower()
    text = re.sub(r"[^\w]+", "-", text).strip("-")
    return text[:80]


def is_id(value):
    return isinstance(value, str) and bool(_ID.match(value))


def grade_of(ok, score=None):
    """A result as FSRS's grade: missed → again; right with a score of 6 or less → hard; 7-8 or none → good; 9-10 →
    easy."""
    if not ok:
        return fsrs7.AGAIN
    if score is None:
        return fsrs7.GOOD
    return fsrs7.HARD if score <= 6 else fsrs7.EASY if score >= 9 else fsrs7.GOOD


def mastery_of(item):
    """0-5: 0 before any review, then by the slow stability's days (MASTERY_DAYS), 5 from 60 days up."""
    state = item.get("state") if isinstance(item, dict) else None
    if not item.get("reviews") or not isinstance(state, dict):
        return 0
    days = state.get("stability") or 0
    return next((level for most, level in MASTERY_DAYS if days < most), 5)


def _when(value):
    try:
        when = datetime.fromisoformat(str(value or ""))
    except ValueError:
        return None
    return when.astimezone().replace(tzinfo=None) if when.tzinfo else when


def _read(language):
    """reviews.json -> its dict ({"items": {}} when there is none). ValueError when it is there but can't be read or
    isn't one (it is left as it is)."""
    from app.path_utils import read_text
    file = path(language)
    if not os.path.isfile(file):
        return {"items": {}}
    try:
        data = json.loads(read_text(file, language, errors="strict"))
    except (OSError, ValueError, UnicodeDecodeError) as e:
        raise ValueError(f"Piyo's reviews ({FILE}) can't be read, so they were left as they are ({e}).")
    if not shape_ok(data):
        raise ValueError(f"Piyo's reviews ({FILE}) aren't in their shape, so they were left as they are.")
    return data


def shape_ok(data):
    """Whether `data` is a reviews file: {"items": {id: {state: {…}, …}}}; checked before every write too."""
    if not isinstance(data, dict) or not isinstance(data.get("items"), dict):
        return False
    for key, item in data["items"].items():
        if not isinstance(key, str) or not isinstance(item, dict) or not isinstance(item.get("label"), str):
            return False
        state = item.get("state")
        if state is not None and not (isinstance(state, dict) and all(
                _number(state.get(k)) for k in ("stability", "stability_fast", "difficulty"))
                and state["stability"] > 0 and state["stability_fast"] > 0):
            return False                    # (a zero stability would stop FSRS-7 rating the item ever again)
        if not all(_number(item[k]) for k in ("reviews", "lapses") if k in item):
            return False
        if not all(item[k] is None or isinstance(item[k], str) for k in ("last", "due") if k in item):
            return False
    return True


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def load(language):
    """The review items {id: item}; {} when there are none."""
    return _read(language)["items"]


def _rate(item, prior, grade, now, round_id):
    """Rate `item` with `grade` from `prior` (its state before this round, None for a new item)."""
    last = _when((prior or {}).get("last"))
    elapsed = max((now - last).total_seconds() / 86400, 0) if last else 0
    state = fsrs7.next_state((prior or {}).get("state"), elapsed, grade)
    item["state"] = state
    item["last"] = now.isoformat(timespec="seconds")
    item["due"] = (now + timedelta(days=fsrs7.next_interval(state))).isoformat(timespec="seconds")
    item["reviews"] = (prior or {}).get("reviews", 0) + 1
    item["lapses"] = (prior or {}).get("lapses", 0) + (grade == fsrs7.AGAIN)
    history = [h for h in item.get("history") or [] if isinstance(h, dict) and h.get("round_id") != round_id]
    item["history"] = (history + [{"at": item["last"], "grade": grade, "round_id": round_id}])[-HISTORY_MOST:]


def _example(item, note, now, round_id):
    note = str(note or "").strip()
    if note:
        text = note[:EXAMPLE_CHARS] + ("…" if len(note) > EXAMPLE_CHARS else "")
        examples = [e for e in item.get("examples") or [] if isinstance(e, dict)]
        item["examples"] = (examples + [{"text": text, "at": now.isoformat(timespec="seconds"),
                                         "round_id": round_id}])[-EXAMPLES_MOST:]


def apply(language, round_id, results, now=None):
    """Make and rate the review items a save's `results` name (each a checked result: practice_rounds._results) ->
    the items touched, as `view` shows them. A result without pattern, rule or review is no review; a right answer
    on a pattern never missed makes no item; a `review` id that isn't one is passed over. Writes reviews.json once.
    ValueError when it can't be read (nothing written); contract.CliError (busy) when the lock is held."""
    from app.anki_sync import _atomic_write_json
    from app.cli import contract
    named = [r for r in results or [] if isinstance(r, dict) and (r.get("pattern") or r.get("rule") or r.get("review"))]
    if not named:
        return []
    now = now or datetime.now()
    touched = {}
    with contract.take_lock("practice", "saving Piyo's reviews", wait=5.0):
        data = _read(language)
        items = data["items"]
        for result in named:
            if result.get("review"):
                key = result["review"]
                if key not in items:
                    continue
            else:
                kind = "rule" if result.get("rule") else "pattern"
                label = result.get("rule") or result.get("pattern")
                category = result.get("category") or "grammar"
                key = item_id(category, label)
                if key not in items:
                    if result.get("ok"):
                        continue                        # never missed: nothing to bring back
                    items[key] = {"id": key, "type": kind, "category": category, "label": label,
                                  "created": now.isoformat(timespec="seconds")}
            item = items[key]
            grade = grade_of(result.get("ok"), result.get("score"))
            before = item.get("before")
            if isinstance(before, dict) and before.get("round_id") == round_id:
                grades = [g for g in before.get("grades") or [] if g in fsrs7.GRADES] + [grade]
                prior = before.get("prior")
            else:
                grades = [grade]
                prior = ({k: item[k] for k in ("state", "last", "reviews", "lapses") if k in item}
                         if item.get("state") else None)
            item["before"] = {"round_id": round_id, "prior": prior, "grades": grades}
            _rate(item, prior, min(grades), now, round_id)
            if not result.get("ok"):
                _example(item, result.get("note"), now, round_id)
            touched[key] = item
        data["saved"] = now.isoformat(timespec="seconds")
        if not shape_ok(data):                          # never a file Piyo couldn't read back
            raise ValueError(f"Piyo's reviews weren't saved: they came out of shape ({FILE} left as it was).")
        _atomic_write_json(path(language), data)
    return [view(item, now) for item in touched.values()]


def view(item, now=None):
    """An item as a brief or a listing shows it."""
    out = {"id": item.get("id"), "type": item.get("type", "pattern"), "category": item.get("category"),
           "label": item.get("label"), "mastery": mastery_of(item), "reviews": item.get("reviews", 0),
           "due": str(item.get("due") or "")[:16]}
    examples = [e.get("text") for e in item.get("examples") or [] if isinstance(e, dict) and e.get("text")]
    if examples:
        out["examples"] = examples
    return out


def _due_date(item):
    when = _when(item.get("due"))
    return when.date() if when else None


def due(language, now=None, limit=10):
    """The items due now (late ones too; one missed this morning waits for its hours, not the next brief), the least
    likely remembered first (FSRS-7's retrievability now), at most `limit`, each as `view` shows it."""
    now = now or datetime.now()
    rows = []
    for item in load(language).values():
        when = _when(item.get("due"))
        if when is None or when > now or not isinstance(item.get("state"), dict):
            continue
        last = _when(item.get("last")) or now
        rows.append((fsrs7.retrievability(item["state"], max((now - last).total_seconds() / 86400, 0)), item))
    rows.sort(key=lambda row: row[0])
    return [view(item, now) for _r, item in rows[:limit]]


def queue(language, now=None):
    """The review queue as Fluent shows it: how many are due today (late ones too), tomorrow, the rest of this week
    and later; all items, the mastered ones (mastery 5), today's items (SHOWN_MOST at most) and the soonest due."""
    now = now or datetime.now()
    today = now.date()
    items = load(language)
    counts = {"today": 0, "later_today": 0, "tomorrow": 0, "this_week": 0, "later": 0}
    soonest = None
    for item in items.values():
        when = _when(item.get("due"))
        if when is None:
            continue
        day = when.date()
        bucket = ("today" if when <= now else "later_today" if day == today
                  else "tomorrow" if day == today + timedelta(days=1)
                  else "this_week" if day <= today + timedelta(days=6) else "later")
        counts[bucket] += 1
        if when > now and (soonest is None or when < soonest):
            soonest = when
    return dict(counts, items=len(items), mastered=sum(mastery_of(i) == 5 for i in items.values()),
                due=due(language, now, SHOWN_MOST), soonest=soonest.isoformat(timespec="minutes") if soonest else None)
