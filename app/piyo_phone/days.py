"""Which words and which reviews each day's pack gets (`prepare`). The new words are Anki's own queue
(`anki_words.coming`), a day at a time from Anki's today, which turns at 04:00. The reviews due now are spread over the
days in order, REVIEWS_A_DAY each at most, without those a pack still to be played already has. A queue sorted anew
moves words to other days: `standing` says which packs no longer hold their day's. Reads only.

`tests/test_piyo_phone_days.py`.
"""
from datetime import date, datetime, timedelta

from app.practice_rounds import WORD_CHARS

LANGUAGE = "ja"                     # Japanese only for now
DAY_TURNS = 4                       # the hour Anki's day turns at, as the app has it
DAYS_MOST = 14
AHEAD_MOST = 366
REVIEWS_A_DAY = 8


def anki_day(now):
    """The day Anki counts `now` in."""
    return (now - timedelta(hours=DAY_TURNS)).date()


def plan(these, today, words, reviews):
    """[{"date", "new": [words], "reviews": [items]}] for the dates `these`; `words` is a list a day from `today`."""
    return [{"date": day.isoformat(), "new": list(words[(day - today).days]),
             "reviews": list(reviews[n * REVIEWS_A_DAY:(n + 1) * REVIEWS_A_DAY])} for n, day in enumerate(these)]


def read(days, start, settings, now=None):
    """The plan of `days` days from `start` (YYYY-MM-DD; "" for tomorrow). ValueError, in words for the phone: days
    that aren't, or an Anki that can't be read."""
    now = now or datetime.now()
    today = anki_day(now)
    try:
        days, start = int(days), date.fromisoformat(start) if start else today + timedelta(days=1)
    except (TypeError, ValueError):
        raise ValueError("Those aren't days Surasura can prepare.") from None
    if not 1 <= days <= DAYS_MOST or not 0 <= (start - today).days <= AHEAD_MOST:
        raise ValueError(f"Choose 1 to {DAYS_MOST} days, from today on.")
    return _read([start + timedelta(days=n) for n in range(days)], today, settings, now)


def read_dates(dates, settings, now=None):
    """The plan of the days in `dates` (YYYY-MM-DD, any order, holes between them or not), their packs to be made anew.
    ValueError as `read`, and for a day that would hold nothing: its old pack is better than none."""
    now = now or datetime.now()
    today = anki_day(now)
    try:
        these = sorted({date.fromisoformat(d) for d in dates}) if isinstance(dates, list) else []
    except (TypeError, ValueError):
        raise ValueError("Those aren't days Surasura can prepare.") from None
    if not 1 <= len(these) <= DAYS_MOST or len(these) != len(dates) \
            or not all(0 <= (d - today).days <= AHEAD_MOST for d in these):
        raise ValueError(f"Choose 1 to {DAYS_MOST} days, from today on.")
    made = _read(these, today, settings, now)
    for day, holds in zip(these, made):
        if not holds["new"] and not holds["reviews"]:
            raise ValueError(f"Anki has nothing new for {day:%a} {day.day} {day:%b}, and no reviews are due.")
    return made


def standing(settings, now=None):
    """How the packs from Anki's today on stand against its queue now -> {"checked": True, "days": [{"date", "pack",
    "stay", "moved", "new"}]}: the pack's words still of that day, those that aren't, and the day's words it hasn't.
    An Anki that can't be read: {"checked": False, "why", "days": [{"date", "pack"}]}. A day's order is no difference."""
    from app.piyo_phone import packs
    today = anki_day(now or datetime.now())
    ahead = [(day, line, path) for day, line, path in packs.dated(today)
             if (date.fromisoformat(day) - today).days <= AHEAD_MOST]
    found = [{"date": day, "pack": line["id"]} for day, line, _path in ahead]
    if not found:
        return {"checked": True, "days": []}
    try:
        words = _coming(settings, (date.fromisoformat(ahead[-1][0]) - today).days + 1)
    except ValueError as e:
        return {"checked": False, "why": str(e), "days": found}
    for entry, (day, _line, path) in zip(found, ahead):
        has, now_ = packs.words_of(path), words[(date.fromisoformat(day) - today).days]
        entry.update(stay=[w for w in has if w in now_], moved=[w for w in has if w not in now_],
                     new=[w for w in now_ if w not in has])
    return {"checked": True, "days": found}


def _read(these, today, settings, now):
    from app import practice_reviews
    from app.piyo_phone import packs
    words = _coming(settings, (these[-1] - today).days + 1)
    given = packs.reviews_from(today.isoformat(), but={d.isoformat() for d in these})      # (their packs are made anew)
    due = [{k: item[k] for k in ("id", "category", "label", "examples") if item.get(k)}
           for item in practice_reviews.due(LANGUAGE, now=now, limit=len(these) * REVIEWS_A_DAY + len(given))
           if item["id"] not in given]
    return plan(these, today, words, due)


def _coming(settings, days):
    """Anki's new words, a list a day from its today. ValueError, in words, when it can't say."""
    from app import anki_connect, anki_words
    try:
        words = anki_words.coming(LANGUAGE, settings, days)
    except anki_words.NoDecks:
        raise ValueError("Surasura reads no Anki deck yet. Choose one in its settings, under Known words.") from None
    except anki_connect.AnkiError as e:
        raise ValueError("Open Anki on the PC, then try again." if e.kind == "offline" else
                         f"Anki couldn't say which cards are next: {e}") from None
    return [[w.strip() for w in day if len(w) <= WORD_CHARS] for day in words]      # (a longer one names no result)
