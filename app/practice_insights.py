"""What Piyo reads out of the kept rounds for the learner's goal (PIYO-FLUENT s3 extras, 2026-12-13; after Fluent's
progress and session analyser — the ideas, none of their text; every word and number PROVISIONAL):

- `pace`: against their own plan — minutes practised in the last PACE_DAYS against their daily goal, on track or
  behind and how many minutes a day would catch up, the levels still to go and the weeks per level their target date
  leaves, the plan's next milestone.
- `anki_check`: round words the learner keeps missing in Piyo, for them to look at in Anki. Read only: Piyo never
  touches their cards.
- `weekly_report`: last week in one markdown file (practice/sessions/week-YYYY-Www.md), written once when a new week
  has begun.

Nothing here changes a round, the reviews or the profile. `tests/test_piyo_insights.py`.
"""
import math
import os
import re
from datetime import date, datetime, time, timedelta

from app import practice_rounds as pr

PACE_DAYS = 28                  # the window the pace is read over (or since the profile was made, if later)
PACE_NEW_DAYS = 3               # fewer days than this since set-up: too early to say
ON_TRACK = 0.8                  # share of the daily goal's minutes that counts as on track
A_LITTLE_BEHIND = 0.5
ANKI_MISSES = 2                 # a round word missed this many times (and more often than got right) is listed
ANKI_MOST = 10
REPORT_MISTAKES = 3
_MILESTONE = re.compile(r"\((\d{4})-(\d{2})\)")


# --- the levels a target leaves ------------------------------------------------------------------------------- #
def _rung(level, language):
    """A level as a rung on its ladder (higher is further), or None: JLPT N5..N1 for Japanese, HSK 1-9 for
    Chinese; "beginner" is the rung below the first."""
    text = str(level or "").strip().lower()
    if not text:
        return None
    if "beginner" in text or "nybörjare" in text:
        return 0
    jlpt = re.search(r"\bn\s*([1-5])\b", text)
    if jlpt and language == "ja":
        return 6 - int(jlpt.group(1))           # N5 -> 1 … N1 -> 5
    hsk = re.search(r"hsk\s*([1-9])\b", text)
    if hsk and language == "zh":
        return int(hsk.group(1))
    return None


def _day_minutes(language, since, now):
    """{date: minutes} practised from `since` to `now` (the rounds started then)."""
    out = {}
    for data in pr._all_rounds(language):
        began = pr._when(data.get("started"))
        if began and since <= began.date() <= now.date():
            out[began.date()] = out.get(began.date(), 0) + pr.minutes_of(data)
    return out


def pace(language, now=None):
    """Where the learner stands against their own plan -> {status, minutes, goal_minutes, days, practice_days[,
    add_per_day, levels_to_go, weeks_left, weeks_per_level, next_milestone]}, or None without a daily goal or a
    target. status: just_started · on_track · a_little_behind · behind · target_date_passed."""
    now = now or datetime.now()
    try:
        view = pr.profile(language)
    except ValueError:
        return None
    daily = view.get("daily_minutes") if isinstance(view.get("daily_minutes"), int) else 0
    if not daily and not view.get("target_level") and not view.get("target_date"):
        return None
    out = {}
    try:
        made = pr._when((pr._profile_file(language) or {}).get("created"))   # (the view leaves it out)
    except (ValueError, OSError, AttributeError):
        made = None
    since = max(now.date() - timedelta(days=PACE_DAYS - 1), made.date() if made else date.min)
    days = (now.date() - since).days + 1
    if daily:
        minutes = _day_minutes(language, since, now)
        done, goal = sum(minutes.values()), daily * days
        out.update(minutes=done, goal_minutes=goal, days=days, practice_days=len(minutes))
        share = done / goal if goal else 1
        if days < PACE_NEW_DAYS:
            out["status"] = "just_started"
        elif share >= ON_TRACK:
            out["status"] = "on_track"
        else:
            out["status"] = "a_little_behind" if share >= A_LITTLE_BEHIND else "behind"
            out["add_per_day"] = min(daily, math.ceil((goal * ON_TRACK - done) / 7))   # caught up within a week
    now_rung, aim = _rung(view.get("level"), language), _rung(view.get("target_level"), language)
    if now_rung is not None and aim is not None and aim > now_rung:
        out["levels_to_go"] = aim - now_rung
    if view.get("target_date"):
        try:
            left = (date.fromisoformat(view["target_date"]) - now.date()).days / 7
        except ValueError:
            left = None
        if left is not None:
            out["weeks_left"] = max(0.0, round(left, 1))
            if left <= 0:
                out["status"] = "target_date_passed"
            elif out.get("levels_to_go"):
                out["weeks_per_level"] = round(left / out["levels_to_go"], 1)
    for step in view.get("plan") or []:
        found = _MILESTONE.search(step)
        if found and (int(found.group(1)), int(found.group(2))) >= (now.year, now.month):
            out["next_milestone"] = step
            break
    out.setdefault("status", "on_track" if out else "just_started")
    return out


# --- round words that keep failing ---------------------------------------------------------------------------- #
def anki_check(language, now=None):
    """Round words the learner keeps missing in Piyo (the rounds of the last PROGRESS_DAYS) -> [{word, misses, right,
    last}], the most missed first, ANKI_MOST at most: missed ANKI_MISSES times or more, and more often than right.
    For the learner to look at in Anki; never sent there."""
    now = now or datetime.now()
    cutoff = now - timedelta(days=pr.PROGRESS_DAYS)
    tally = {}
    for data in pr._all_rounds(language):
        words = {w.get(k) for w in data.get("words") or [] if isinstance(w, dict) for k in ("word", "orth")
                 if isinstance(w.get(k), str)}
        for item in data.get("results") or []:
            if not isinstance(item, dict) or not isinstance(item.get("ok"), bool) or item.get("review"):
                continue
            word, when = item.get("word"), pr._when(item.get("at"))
            if word not in words or not when or when < cutoff:
                continue
            row = tally.setdefault(word, {"word": word, "misses": 0, "right": 0, "last": ""})
            row["misses" if not item["ok"] else "right"] += 1
            row["last"] = max(row["last"], when.isoformat(timespec="minutes"))
    rows = [r for r in tally.values() if r["misses"] >= ANKI_MISSES and r["misses"] > r["right"]]
    rows.sort(key=lambda r: (-r["misses"], r["right"]))
    return rows[:ANKI_MOST]


# --- the week in one file ----------------------------------------------------------------------------------------- #
def week_path(language, year, week):
    return os.path.join(pr.folder(language), pr.SESSIONS, f"week-{year}-W{week:02d}.md")


def week_markdown(language, year, week, rounds, now=None):
    """Last week's report (the rounds started in it)."""
    from app import practice_reviews
    monday = date.fromisocalendar(year, week, 1)
    daily = pr._daily_minutes(language)
    minutes, kinds, skills, mistakes, strengths, reviews = {}, {}, {}, {}, [], 0
    focus = None
    for data in sorted(rounds, key=lambda d: str(d.get("started"))):
        day = pr._when(data["started"]).date()
        minutes[day] = minutes.get(day, 0) + pr.minutes_of(data)
        kind = (data.get("round") or {}).get("kind", pr.PRODUCE)
        kinds[kind] = kinds.get(kind, 0) + 1
        for item in data.get("results") or []:
            if not isinstance(item, dict) or not isinstance(item.get("ok"), bool):
                continue
            skill = pr.SKILLS.get(item.get("kind") if item.get("kind") in pr.SKILLS else kind)
            if skill:
                row = skills.setdefault(skill, [0, 0])
                row[0], row[1] = row[0] + item["ok"], row[1] + 1
            reviews += bool(item.get("review"))
            if not item["ok"] and isinstance(item.get("category"), str):
                mistakes[item["category"]] = mistakes.get(item["category"], 0) + 1
        session = data.get("session") if isinstance(data.get("session"), dict) else {}
        for s in session.get("strengths") or []:
            if isinstance(s, str) and s not in strengths:
                strengths.append(s)
        if session.get("focus_next"):
            focus = session["focus_next"]
    total = sum(minutes.values())
    out = [f"# Week {year}-W{week:02d} · {monday.isoformat()} to {(monday + timedelta(days=6)).isoformat()}", "",
           f"- Practice: {total} min on {len(minutes)} day{'s' * (len(minutes) != 1)}"
           + (f" (goal {daily} min a day: met on {sum(m >= daily for m in minutes.values())})" if daily else ""),
           "- Rounds: " + " · ".join(f"{k} {n}" for k, n in sorted(kinds.items(), key=lambda kv: -kv[1]))]
    if skills:
        out.append("- Answers: " + " · ".join(f"{s} {r}/{o} ({round(100 * r / o)}%)" for s, (r, o) in skills.items()))
    try:
        mastered = practice_reviews.queue(language, now)["mastered"]
    except (ValueError, OSError):
        mastered = None
    out.append(f"- Reviews answered: {reviews}" + (f" · mastered so far: {mastered}" if mastered is not None else ""))
    if mistakes:
        top = sorted(mistakes.items(), key=lambda kv: -kv[1])[:REPORT_MISTAKES]
        out.append("- Most frequent mistakes: " + ", ".join(f"{c} ({n})" for c, n in top))
    if strengths:
        out.append("- Strengths: " + "; ".join(strengths[:pr.STRENGTHS_MOST]))
    if focus:
        out.append("- Next week: " + "; ".join(str(f) for f in focus))
    return "\n".join(out) + "\n"


def weekly_report(language, now=None):
    """Once a new week has begun: last week's report in practice/sessions/week-YYYY-Www.md -> its path, or None
    (written already, or no round last week). Never raises: a report that fails is logged."""
    now = now or datetime.now()
    year, week = (now - timedelta(days=7)).isocalendar()[:2]
    try:
        path = week_path(language, year, week)
        if os.path.exists(path):
            return None
        rounds = [d for d in pr._all_rounds(language) if pr._when(d["started"]).isocalendar()[:2] == (year, week)]
        if not rounds:
            return None
        from app.anki_sync import _atomic_write_bytes
        os.makedirs(os.path.dirname(path), exist_ok=True)
        _atomic_write_bytes(path, week_markdown(language, year, week, rounds, now).encode("utf-8"))
        return path
    except Exception:
        import logging
        logging.getLogger(__name__).exception("Piyo's weekly report wasn't written")
        return None
