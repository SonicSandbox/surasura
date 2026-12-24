"""Which words and which reviews each day's pack gets (`prepare`). The new words are Anki's own queue
(`anki_words.coming`), a day at a time from Anki's today, which turns at 04:00. The reviews due now are spread over the
days in order, REVIEWS_A_DAY each at most, without those a pack still to be played already has. Reads only.

`tests/test_piyo_phone_days.py`.
"""
from datetime import date, datetime, timedelta

from app.practice_rounds import WORD_CHARS

LANGUAGE = "ja"                     # Japanese only for now
DAY_TURNS = 4                       # the hour Anki's day turns at, as the app has it
DAYS_MOST = 14
REVIEWS_A_DAY = 8


def anki_day(now):
    """The day Anki counts `now` in."""
    return (now - timedelta(hours=DAY_TURNS)).date()


def plan(days, start, today, words, reviews):
    """[{"date", "new": [words], "reviews": [items]}] for `days` days from `start`; `words` is a list a day from
    `today`."""
    skip = (start - today).days
    return [{"date": (start + timedelta(days=n)).isoformat(), "new": list(words[skip + n]),
             "reviews": list(reviews[n * REVIEWS_A_DAY:(n + 1) * REVIEWS_A_DAY])} for n in range(days)]


def read(days, start, settings, now=None):
    """The plan of `days` days from `start` (YYYY-MM-DD; "" for tomorrow). ValueError, in words for the phone: days
    that aren't, or an Anki that can't be read."""
    from app import anki_connect, anki_words, practice_reviews
    from app.piyo_phone import packs
    now = now or datetime.now()
    today = anki_day(now)
    try:
        days, start = int(days), date.fromisoformat(start) if start else today + timedelta(days=1)
    except (TypeError, ValueError):
        raise ValueError("Those aren't days Surasura can prepare.") from None
    if not 1 <= days <= DAYS_MOST or not 0 <= (start - today).days <= 366:
        raise ValueError(f"Choose 1 to {DAYS_MOST} days, from today on.")
    try:
        words = anki_words.coming(LANGUAGE, settings, (start - today).days + days)
    except anki_words.NoDecks:
        raise ValueError("Surasura reads no Anki deck yet. Choose one in its settings, under Known words.") from None
    except anki_connect.AnkiError as e:
        raise ValueError("Open Anki on the PC, then try again." if e.kind == "offline" else
                         f"Anki couldn't say which cards are next: {e}") from None
    words = [[w for w in day if len(w) <= WORD_CHARS] for day in words]     # (a longer one names no result)
    made = {(start + timedelta(days=n)).isoformat() for n in range(days)}   # (their packs are made anew)
    given = packs.reviews_from(today.isoformat(), but=made)
    due = [{k: item[k] for k in ("id", "category", "label", "examples") if item.get(k)}
           for item in practice_reviews.due(LANGUAGE, now=now, limit=days * REVIEWS_A_DAY + len(given))
           if item["id"] not in given]
    return plan(days, start, today, words, due)
