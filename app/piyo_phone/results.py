"""A phone's results (piyo-results/0, the Piyo app's `docs/formats.md`) into the practice rounds.

The phone sends every round it has at every sync, so each is taken once, by its own id. That id is written inside the
round's file, in the same write as its results: the file is the only record of what was received, and a crash can
neither count a round twice nor lose one. `practice_rounds.save` isn't used: it dates everything now, and a round
belongs to the day it was played.

What the phone adds to a round's file, beside what every round holds, is `phone`: a list with one entry per play
{id, pack, started, ended, counted, checked[, rated, practice, ai, chat, results]}. `ai` and `chat` are what the online
tutor and the learner wrote; nothing has checked them yet (`checked` false). An entry that isn't `counted` (the round
had ended already, or it was practice only) keeps its own results there, out of every score.

`tests/test_piyo_phone_results.py`.
"""
import hashlib
import logging
import os
import re
from datetime import datetime

from app import practice_reviews
from app import practice_rounds as pr
from app.piyo_phone import packs

FORMAT = "piyo-results/0"
LANGUAGES = ("ja", "zh")
FIELDS = ("attempt", "pattern", "rule", "review")
AI_CHARS = 600                      # one of the tutor's answers, kept
ENTRIES_MOST = 200                  # a play's tutor answers or chat lines, kept
WORD_KINDS = ("cloze", "dictation", "produce")      # a pack's rounds whose items are named by the word practised
OLDEST = datetime(2020, 1, 1)       # a play before this isn't a time (a phone whose clock was never set)
TRIALS = ("sample-", "test-")       # a pack made to try the app with: its rounds aren't practice
_PHONE_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}\Z")

log = logging.getLogger(__name__)


def receive(data, settings=None, now=None):
    """Take a results file's rounds -> {"received": [the ids of every round now on this PC, and of the TRIALS, which aren't
    kept], "problems": [why a round wasn't taken]}. A round that isn't one, or can't be saved now, never stops the others. ValueError: not a results
    file."""
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("rounds"), list):
        raise ValueError(f"This isn't a {FORMAT} file.")
    if not pr.keeps(settings):
        return {"received": [], "problems": ["Surasura isn't keeping practice rounds, so none was saved."]}
    now = (now or datetime.now()).replace(microsecond=0)
    received, problems, backed_up = [], [], set()
    for raw in data["rounds"]:
        try:
            play = _play(raw, now)
            if play["trial"]:                   # (received, so the phone stops sending it; never kept or counted)
                log.info("a sample or test pack's round wasn't kept: %s", play["id"])
                received.append(play["id"])
                continue
            if play["language"] not in backed_up:
                pr.backup_today(play["language"])
                backed_up.add(play["language"])
            _take(play)
        except Exception as e:                  # (one round's trouble is its own: it is sent again at the next sync)
            log.warning("a phone's round wasn't taken: %s", e)
            problems.append(str(e) or type(e).__name__)
        else:
            received.append(play["id"])
    return {"received": received, "problems": problems}


# --- what the phone sent, checked ------------------------------------------------------------------------------------ #
def _play(raw, now):
    """A round as the phone wrote it -> its play, every field checked. ValueError when it isn't one."""
    if not isinstance(raw, dict):
        raise ValueError("A round in the file isn't one.")
    phone_id, language = raw.get("id"), raw.get("language")
    if not isinstance(phone_id, str) or not _PHONE_ID.match(phone_id):
        raise ValueError("A round in the file has no id.")
    if language not in LANGUAGES:
        raise ValueError(f"{phone_id}: its language isn't one of {', '.join(LANGUAGES)}.")
    started, ended = pr._when(raw.get("started")), pr._when(raw.get("ended"))
    if started is None or ended is None or started < OLDEST:
        raise ValueError(f"{phone_id}: it doesn't say when it was played.")
    kind = raw.get("kind") if isinstance(raw.get("kind"), str) else ""
    end = min(ended, now)                       # a phone's clock ahead of this one: never a day to come
    start = min(started, end)
    results, notes = _split(raw.get("results"), kind, language, start, end)
    if kind == "scene":
        notes += [{"text": _cut(f"{s.get('word')}: said {s.get('tries')}x", pr.TEXT_CHARS), "at": _iso(end)}
                  for s in raw.get("spoken") or [] if isinstance(s, dict)]
    return {"id": phone_id, "language": language, "kind": kind, "practice": raw.get("practice") is True,
            "trial": any(str(raw.get(k) or "").startswith(TRIALS) for k in ("pack_id", "from_round")),
            "from_round": raw.get("from_round"), "own_id": _own_id(phone_id, started),
            "started": _iso(start), "ended": _iso(end),
            "pack": _cut(raw.get("pack_id"), 80), "results": results, "notes": notes,
            "ai": _entries(raw.get("ai"), ("word", "helper", "model", "asked", "reply", "verdict", "via"), AI_CHARS),
            "chat": _entries(raw.get("chat"), ("who", "text", "correction", "via"), pr.TEXT_CHARS)}


def _own_id(phone_id, started):
    """The id of a round this PC doesn't know: always the same for the same play."""
    return started.strftime("%Y%m%d-%H%M%S-") + hashlib.sha256(phone_id.encode("utf-8")).hexdigest()[:8]


def _iso(when):
    return when.isoformat(timespec="seconds")


def _split(raw, kind, language, start, end):
    """The phone's results -> (attempts, notes), each with its time `at`: the phone's when it says one, kept inside the
    round, else the round's end. An answer the learner marked against the example is a note, never an attempt.
    ValueError when one isn't a result."""
    if raw is None:
        return [], []
    if not isinstance(raw, list) or any(not isinstance(x, dict) for x in raw):
        raise ValueError("A round's results aren't a list of results.")
    attempts, notes = [], []
    for x in raw:
        answer = _cut(x.get("answer"), pr.TEXT_CHARS)
        at = _iso(min(max(pr._when(x.get("at")) or end, start), end))
        if x.get("by") == "self":
            mark = "had it" if x.get("ok") is True else "not yet"
            notes.append({"text": _cut(f"{x.get('word')}: {answer} (marked '{mark}' by the learner)", pr.TEXT_CHARS),
                          "at": at})
            continue
        out = {k: x[k] for k in FIELDS if x.get(k) not in (None, "")}
        out.update(word=_cut(x.get("word"), pr.WORD_CHARS), ok=x.get("ok"))
        if out.get("review") and not practice_reviews.is_id(out["review"]):
            del out["review"]
        for extra in ("pattern", "rule") if out.get("review") else ("rule",) if out.get("pattern") else ():
            out.pop(extra, None)                # (one label at most, as every result)
        for label in ("pattern", "rule"):
            if label in out:
                out[label] = _cut(out[label], pr.LABEL_CHARS)
        note = f"judged by the tutor: {answer}" if x.get("by") == "tutor" and answer else (
            f"typed: {x['note']}" if x.get("note") else "")
        if note:
            out["note"] = _cut(note, pr.TEXT_CHARS)
        if kind == "dictation":                 # its round was made as a reading one: the answer is listening
            out["kind"] = kind
        # Checked as any result, but for one thing: a produce answer needs no error type here. Only the AI names one,
        # and the phone has none: a made-up one would be counted as the learner's mistake.
        attempts += [dict(r, at=at) for r in pr._results([out], language)]
    return attempts, notes


def _entries(raw, keys, most):
    return [{k: _cut(x[k], most) for k in keys if x.get(k)}
            for x in (raw if isinstance(raw, list) else [])[:ENTRIES_MOST] if isinstance(x, dict)]


def _cut(value, most):
    return str("" if value is None else value).strip()[:most]


# --- into the round's file --------------------------------------------------------------------------------------------- #
def _take(play):
    """The play into its round's file, once. Raises when it can't be saved (nothing of it is then)."""
    from app import anki_sync
    from app.cli import contract
    language = play["language"]
    with contract.take_lock("practice", "saving a phone's practice round", wait=5.0):
        round_id, data = _round_of(play)
        known = next((p for p in data.get("phone") or [] if isinstance(p, dict) and p.get("id") == play["id"]), None)
        if known is None:
            old_view = pr.session_path(language, data)
            known = _add(data, play)
            os.makedirs(pr.folder(language), exist_ok=True)
            anki_sync._atomic_write_json(pr._path(language, round_id), data)
            _show(language, data, old_view)
    if known.get("rated") is False:             # (still false after a sync that couldn't: rated at the next one)
        _rate(play, round_id)


def _round_of(play):
    """(id, data) of the round the play belongs to: the pack's own when it is on this PC, else one of the play's own."""
    language = play["language"]
    given = play["from_round"] if isinstance(play["from_round"], str) and pr._ID.match(play["from_round"]) else None
    for round_id in (play["own_id"], given):    # (its own first: made before the pack's round came back)
        data = pr._read(pr._path(language, round_id), language) if round_id else None
        if data is not None:
            return round_id, dict(data, round_id=round_id)
    # A round is kept once it is played: its pack says what it was, and it takes the pack's id, so another play of it
    # finds it. Its pack gone, or made again since: a round of the play's own, with the words its results name.
    made = packs.round_of(play["pack"], given) if given else None
    round_id = given if made else play["own_id"]
    words = _words_of(made or {"kind": play["kind"], "items": play["results"]})
    kind = "chat" if play["kind"] == "scene" else play["kind"] if play["kind"] in pr.SKILLS else "quiz"
    source = "reviews" if kind == "review" else "list" if words else "known"
    return round_id, {"round_id": round_id, "language": language, "started": play["started"],
                      "round": {"words": len(words), "role": "friend", "kind": kind, "source": source},
                      "words": words, "lines": [], "notes": []}


def _words_of(made):
    """The words a pack's round practises, as a round keeps them; none for one whose items only number its questions."""
    if not made or made.get("kind") not in WORD_KINDS or not isinstance(made.get("items"), list):
        return []
    found = [_cut(i.get("word"), pr.WORD_CHARS) for i in made["items"] if isinstance(i, dict)]
    return [{"word": w, "orth": w, "reading": "", "lines": []} for w in dict.fromkeys(found) if w]


def _add(data, play):
    """The play put into the round's `data` -> its `phone` entry. It counts unless the round had ended or it was
    practice only."""
    counted = not play["practice"] and not data.get("ended")
    entry = {"id": play["id"], "pack": play["pack"], "started": play["started"], "ended": play["ended"],
             "counted": counted, "checked": False}
    if play["practice"]:
        entry["practice"] = True
    for key in ("ai", "chat"):
        if play[key]:
            entry[key] = play[key]
    if counted:
        _drop_word_labels(play["results"], data)
        worked = any(data.get(key) for key in ("lines", "notes", "results"))
        if not worked:                          # made ahead for the phone: it began when the learner began it
            data["started"] = play["started"]
        at = play["ended"]
        data["notes"] = (data.get("notes") or []) + play["notes"]
        if play["results"]:
            data["results"] = (data.get("results") or []) + play["results"]
        data["saved"] = max(str(data.get("saved") or ""), at) if worked else at
        data["ended"] = at
        if any(r.get(k) for r in play["results"] for k in ("pattern", "rule", "review")):
            entry["rated"] = False
    elif play["results"] or play["notes"]:
        entry["results"], entry["notes"] = play["results"], [note["text"] for note in play["notes"]]
    data["phone"] = [p for p in data.get("phone") or [] if isinstance(p, dict)] + [entry]
    return entry


def _drop_word_labels(results, data):
    """A label that is one of the round's words goes (words come back in Anki, not here); its result stays."""
    for result in results:
        try:
            pr._no_word_labels([result], data)
        except ValueError:
            result.pop("pattern", None)
            result.pop("rule", None)


def _show(language, data, old_view):
    """The round's session file written again, moved first from the day the pack was made to the day it was played (one
    view of a round, never two; nothing of the learner's is deleted)."""
    view = pr.session_path(language, data)
    if os.path.normcase(old_view) != os.path.normcase(view):
        try:
            os.replace(old_view, view)
        except OSError:
            pass
    pr._write_session_file(language, data)


# --- the mistakes to bring back --------------------------------------------------------------------------------------- #
def _rate(play, round_id):
    """The play's reviews rated as of when it was played, then marked so. A failure is logged: the round is kept, and
    the next sync tries again (rating a round twice gives what once does: `practice_reviews.apply`)."""
    from app import anki_sync
    from app.cli import contract
    language = play["language"]
    try:
        practice_reviews.apply(language, round_id, play["results"], now=_rated_at(play))
        with contract.take_lock("practice", "saving a phone's practice round", wait=5.0):
            path = pr._path(language, round_id)
            data = pr._read(path, language)
            for entry in (data or {}).get("phone") or []:
                if isinstance(entry, dict) and entry.get("id") == play["id"]:
                    entry["rated"] = True
            if data is not None:
                anki_sync._atomic_write_json(path, data)
    except Exception:
        log.exception("Piyo's reviews weren't updated for %s", round_id)


def _rated_at(play):
    """When the play's reviews count from: its end, or an item's own last review when that is later (one done at the
    PC before the phone was synced: its day never moves back)."""
    items = practice_reviews.load(play["language"])
    keys = [r.get("review") or practice_reviews.item_id(r.get("category") or "grammar", r.get("rule") or r.get("pattern"))
            for r in play["results"] if r.get("review") or r.get("rule") or r.get("pattern")]
    last = [pr._when(items[key].get("last")) for key in keys if key in items]
    return max([pr._when(play["ended"])] + [when for when in last if when])
