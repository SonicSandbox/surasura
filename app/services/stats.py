"""The Stats page's figures (Sonic's feature 1, 2026-12-13): counted only from what Surasura already keeps — no new
stored data; the one file written is the bank, a cache of these figures (below). The rules are plain functions over
plain rows (this module's first half); `read` (its second half) gathers those rows for a language, read only. The
window only draws what they return.

- **Words known over time** (`known_over_time`): KnownWord.json's known entries by `created`, the date the word became
  known (`anki_sync._entry`). A word once, at its earliest date (known again after a lapse appends an entry).
- **Cards made** (`made_over_time`): the library store's `made_words` rows by `made_at`.
- **Hours watched** (`hours_watched`): each watched item's file hours (`word_selection.file_hours`' rule) by the month
  of `watched_at` (Kura-WD: NULL for a mark made before the dates; counted, under *before dates*).
- **Coverage per show** (`coverage_by_show`): each show's items' newest-Generate snapshot (the growth table's `last`),
  summed known over summed counted, as the window's own row (`view_rows._row`, `pct_of`); in library order.

The Stats tab's Overview (the user's mock, 2026-12-17) adds: what you know of Current (`current_known`), the hours of
Finished (`finished_hours`), a figure's this month (`this_month`), the known words' milestones (`milestones`) and
Piyo's progress (`practice_rounds.progress`, read only while rounds are kept).

A month is "YYYY-MM"; a figure's months run from its first to its last with none skipped, so a chart's steps are even.

Round 3 (STATS-ADAPT, Sonic 12-17): a title's time counts once — the larger of its own length (a timed file its
seconds, a read file its characters at *Reading speed*) and the minutes 鵜 Ukai timed on it; Ukai's videos outside the
library are added (`hours_watched`' `timed`, `ukai_split`). The one thing written is the **bank** (`bank`, `banked`): the
last figures, a small JSON beside the library store, so the tab paints at once and only then reads again.
"""
import math
import time
from datetime import datetime, timezone

from app.services import window_idle

CURRENT = ("now", "soon")                            # the Current tab's tiers (`library_store.CURRENT`)
FINISHED = "graduated"                                # the Finished tab's
MILESTONES = (1000, 2500, 5000, 7500, 10000, 15000, 20000, 30000)     # known words: the road's stops (PROVISIONAL)
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
EMPTY = {"total": 0, "undated": 0, "months": []}      # (read only: `empty()` for a figure of one's own)
FIRST_YEAR = 2000                                     # a date before it (0, a placeholder) or past next year: undated


def empty():
    return {"total": 0, "undated": 0, "months": []}


# --- the rules ---------------------------------------------------------------------------------------------------- #
def month_of(when):
    """A date as Surasura writes one -> "YYYY-MM", or None when it can't be read. An ISO text ("2026-10-03T09:00:00",
    `anki_sync._now_iso`; the store's `_now()`), or a number of milliseconds (or seconds) since 1970, UTC (an imported
    entry's)."""
    if isinstance(when, bool) or when is None:
        return None
    head = None
    if isinstance(when, (int, float)):
        try:
            seconds = when / 1000.0 if abs(when) > 1e11 else float(when)
            head = datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m")
        except (OverflowError, OSError, ValueError):
            return None
    elif isinstance(when, str) and len(when) >= 7:
        head = when[:7]
        try:
            datetime.strptime(head, "%Y-%m")
        except ValueError:
            return None
    if head is None or not FIRST_YEAR <= int(head[:4]) <= datetime.now().year + 1:
        return None                                   # a placeholder (0, 1970) or a far year: never a chart's span
    return head


def _months_between(first, last):
    """Every month from `first` to `last` ("YYYY-MM"), both in."""
    y, m = int(first[:4]), int(first[5:7])
    out = []
    while True:
        here = f"{y:04d}-{m:02d}"
        out.append(here)
        if here >= last:
            return out
        m += 1
        if m > 12:
            y, m = y + 1, 1


def _by_month(dated, running=False, start=0):
    """{month: amount} -> [[month, amount], …] from the first month to the last, none skipped (a missing month 0);
    `running`: each month the total so far, from `start`."""
    if not dated:
        return []
    months = _months_between(min(dated), max(dated))
    out, total = [], start
    for m in months:
        here = dated.get(m, 0)
        if running:
            total += here
            out.append([m, total])
        else:
            out.append([m, here])
    return out


def known_over_time(entries, language=None, record=None):
    """KnownWord.json's entries -> {"total", "undated", "months": [[month, words known by its end], …]}: the words the
    app counts known, as the figure counts them (`anki_sync.known_figure`, so `total` is `anki_sync.count_known`'s):
    each word row once at its earliest readable date (`anki_sync._is_known`: KNOWN or on a card; `_norm`: NFKC, spaces
    trimmed; a word written two ways once, `record`'s twins); with `language`, a sentence row is no word (its mark or
    shape: `anki_sync.figure_keys`) and the words only sentences make
    known come from `record` (`anki_sync.taught`: each at the date of the first sentence holding it) while a
    sentence row is there. One with no readable date counted from the start (in every month's total, and `undated`)."""
    from app.anki_sync import _folded, _is_known, _norm, _sentence_key, marked_sentences, taught, twin_pairs
    first, sentences = {}, False
    marked = marked_sentences([e for e in entries or () if isinstance(e, dict)]) if language is not None else set()
    for entry in window_idle.paced(entries or (), 500):       # (19,000 words: 0.1-0.2 s)
        if not _is_known(entry) or not isinstance(entry.get("dictForm"), str):
            continue
        word = _norm(entry.get("dictForm"))
        if not word:
            continue
        if language is not None and (word in marked or _sentence_key(word, language)):
            sentences = True
            continue
        m = month_of(entry.get("created"))
        if word not in first:
            first[word] = m
        elif m is not None and (first[word] is None or m < first[word]):
            first[word] = m
    by_sentence = taught(record, set(first)) if sentences else ()
    if isinstance(record, dict):        # (a word written two ways once, at the earlier of its two dates)
        kept_of = {}
        for folded, kept_key in twin_pairs(record):
            kept_of.setdefault(folded, kept_key)
        for word in _folded(record, set(first)):
            m, kept_key = first.pop(word), kept_of[word]
            if kept_key in first:
                kept = first[kept_key]
                first[kept_key] = None if None in (m, kept) else min(m, kept)
    months = list(first.values())
    for created, n in by_sentence:
        months += [month_of(created)] * n
    if not months:
        return empty()
    undated = sum(1 for m in months if m is None)
    dated = {}
    for m in months:
        if m is not None:
            dated[m] = dated.get(m, 0) + 1
    return {"total": len(months), "undated": undated, "months": _by_month(dated, running=True, start=undated)}


def made_over_time(made_at):
    """The cards' dates (`Store.made_dates`: one a card) -> {"total", "undated", "months": [[month, cards made in it],
    …]}."""
    dated, total, undated = {}, 0, 0
    for when in made_at or ():
        total += 1
        m = month_of(when)
        if m is None:
            undated += 1
        else:
            dated[m] = dated.get(m, 0) + 1
    return {"total": total, "undated": undated, "months": _by_month(dated)}


def gone_through(item):
    """Whether the learner has been through a library item: marked watched, or in Finished."""
    return bool(item.get("watched") or item.get("tier") == FINISHED)


def hours_watched(items, hours_of, timed=None):
    """The library's items and `hours_of(rel_path)` -> hours or None -> {"total", "undated", "months": [[month, hours
    watched in it], …]}: every watched item's hours (none known: 0), by the month it was marked watched. `timed`: {item
    id: [hours, month]} Ukai timed on it — the item counts once, the larger of the two (a rewatch or a part watched
    never adds a second time), and an item Ukai timed but not marked watched counts its timed hours, in Ukai's month.
    An item in Finished counts as watched whether it was marked or not (FIN-WALL: what was *finished before* came in
    unmarked and read 0 hours), undated without a date."""
    dated, total, undated = {}, 0.0, 0.0
    for item in items or ():
        clock = (timed or {}).get(item.get("id"))
        done = gone_through(item)
        if not done and not clock:
            continue
        hours = 0.0
        if done:
            try:
                hours = float(hours_of(item.get("rel_path")) or 0.0)
            except (TypeError, ValueError):
                hours = 0.0
            if not math.isfinite(hours) or hours < 0:
                hours = 0.0                               # one file's odd length: none, never the figure's
        m = month_of(item.get("watched_at")) if done else None
        if clock:
            hours = max(hours, float(clock[0] or 0.0))
            m = m or clock[1]
        total += hours
        if m is None:
            undated += hours
        else:
            dated[m] = dated.get(m, 0.0) + hours
    return {"total": total, "undated": undated, "months": _by_month(dated)}


def ukai_split(sessions, item_of):
    """Ukai's sessions [(content_key, started_ms, seconds)] and `item_of(content_key)` -> the library's item id or None
    -> ({item id: [hours, month of its last session]}, {"total", "undated": 0, "months"}: the hours of videos outside
    the library, by their session's month). One pass; `item_of` once per video."""
    on, rest, ids = {}, {}, {}
    for key, started, seconds in sessions or ():
        if key not in ids:
            ids[key] = item_of(key)
        try:
            hours = max(0.0, float(seconds or 0)) / 3600.0
            m = datetime.fromtimestamp(int(started) / 1000.0, timezone.utc).strftime("%Y-%m")
        except (OverflowError, OSError, TypeError, ValueError):
            continue
        item = ids[key]
        if item is None:
            rest[m] = rest.get(m, 0.0) + hours
            continue
        held = on.setdefault(item, [0.0, m])
        held[0] += hours
        held[1] = max(held[1], m)
    return on, {"total": sum(rest.values()), "undated": 0.0, "months": _by_month(rest)}


def add_hours(a, b):
    """Two hours figures summed, month by month (the library's and Ukai's videos outside it)."""
    if not (b or {}).get("total"):
        return a
    dated = {}
    for fig in (a, b):
        for m, v in fig.get("months") or ():
            dated[m] = dated.get(m, 0.0) + v
    return {"total": (a.get("total") or 0.0) + b["total"], "undated": a.get("undated") or 0.0,
            "months": _by_month(dated)}


def coverage_by_show(items, works, last):
    """The library's items, its works {id: {"title", …}} and each item's newest-Generate snapshot {item id: {"known",
    "counted"}} -> [[show key, its name, % known (to a tenth), known, counted], …] in library order (a show's first
    item's `ord`): known over counted summed per show, as the window's row. A show is the window's own
    (`view_rows._show_key`: its work, else its folder, else the file) and named as the window names it
    (`_show_name`: the work's title, else its channel, else the folder, else the file). A show with nothing counted
    (never Generated) is left out. The key is "w<work id>", "f<folder>" or "f<item id>"."""
    from app.services.view_rows import _show_key, _show_name, pct_of
    shows = {}
    for item in sorted(items or (), key=lambda it: (it.get("ord") is None, it.get("ord") or 0, it.get("id") or 0)):
        kind, value = _show_key(item)
        key = f"{kind}{value}"
        row = shows.get(key)
        if row is None:
            row = shows[key] = [_show_name((works or {}).get(item.get("work_id")) or {}, item), 0, 0]
        snap = (last or {}).get(item.get("id"))
        if snap:
            try:
                known, counted = int(snap.get("known") or 0), int(snap.get("counted") or 0)
            except (TypeError, ValueError):
                continue                                  # one odd snapshot: that file not counted, never the table
            row[1] += known
            row[2] += counted
    out = []
    for key, (name, known, counted) in shows.items():
        pct = pct_of(known, counted)
        if pct is None:
            continue
        out.append([key, name, round(pct, 1), known, counted])
    return out


def current_known(items, last):
    """The items (each with its `tier`) and each one's newest-Generate snapshot {item id: {"known", "counted"}} ->
    {"pct" (None with nothing counted), "titles", "known", "counted"}: what you know of the Current tab — known over
    counted summed across its items (Now and Soon), and how many of its titles (shows, as `coverage_by_show` groups
    them) have anything counted."""
    from app.services.view_rows import _show_key, pct_of
    known = counted = 0
    titles = set()
    for item in items or ():
        if item.get("tier") not in CURRENT:
            continue
        snap = (last or {}).get(item.get("id"))
        if not snap:
            continue
        try:
            k, c = int(snap.get("known") or 0), int(snap.get("counted") or 0)
        except (TypeError, ValueError):
            continue
        if c <= 0:
            continue
        known += k
        counted += c
        titles.add(_show_key(item))
    pct = pct_of(known, counted)
    return {"pct": pct, "titles": len(titles), "known": known, "counted": counted}     # unrounded: the page rounds down


def finished_hours(items, hours_of, timed=None):
    """The watched hours of the Finished tab's items (`hours_watched`' rule, its total only)."""
    return hours_watched([it for it in items or () if it.get("tier") == FINISHED], hours_of, timed)["total"]


def this_month(figure, month, running=False):
    """A figure's amount in `month` ("YYYY-MM", this month): its newest month's, when that is `month`, else 0.
    `running` (known words): the month's gain over the month before (its first month: over what came undated)."""
    months = (figure or {}).get("months") or []
    if not months or months[-1][0] != month:
        return 0
    value = months[-1][1]
    if not running:
        return value
    before = months[-2][1] if len(months) > 1 else (figure.get("undated") or 0)
    return value - before


def milestones(known):
    """The known words' figure -> [[month, tier], …]: each of `MILESTONES` with the first month whose total reached it.
    A tier reached before the dates began (by the undated words alone) has no month: left out."""
    out = []
    start = (known or {}).get("undated") or 0
    for tier in MILESTONES:
        if start >= tier:
            continue
        for month, total in (known or {}).get("months") or ():
            if total >= tier:
                out.append([month, tier])
                break
    return out


# --- Media: a row a title, its sorts and filters ------------------------------------------------------------------ #
SORTS = ("easiest", "known", "lines", "hours", "cards", "recent")
STATUSES = ("all", "current", "finished", "ready")
KINDS = ("shows", "films", "youtube", "reading", "audio", "other")
_KIND = {"anime": "shows", "drama": "shows", "movie": "films", "youtube": "youtube", "podcast": "audio",
         "audiobook": "audio", "book": "reading", "lightnovel": "reading", "manga": "reading", "text": "reading",
         "game": "other", None: "shows"}       # no type and no guess: a video (*Video*, G2.2-5), a show's


def kind_of(media_type):
    """A title's media type (`library_store.MEDIA_TYPES`, or None) -> the tab's kind filter."""
    return _KIND.get(media_type, "other")


def titles(items, works, snaps, numbers, hours_of, cards, timed=None, learn=None):
    """The library's titles for Media -> [{key, title, status, kind, episodes, pct, lines, new, eps, ready, hours,
    cards, finished_hours, done}], in library order. A title is a show as `coverage_by_show` groups them; New arrivals' aren't titles
    yet. `snaps`: {item id: newest-Generate {"known", "counted", "unknown"}}; `numbers`: the window's live numbers
    {item id: (known, counted, n_new, ks)} (the Current list's *N new* and *Known sentences*), {} without the window;
    `hours_of(rel_path)`; `cards`: {item id: cards made from it}.

    - status: "current" with an episode in Current, else "finished" with one in Finished, else "goal".
    - kind: the work's media type, else the app's guess from its files (`library_store.media_type_guess`).
    - pct: known over counted summed (the last Generate's); lines: Known sentences' clear over sentences summed.
    - eps: each episode's new words, in order — the live *N new*, else the snapshot's unknown words; new: their mean.
    - ready: Current's unwatched episodes there whose every listed word is learned (`learn`'s 0: the journey's one
      meaning of ready, OPEN 73); next_learn: its next one's words to learn (its first such episode in order; None
      without a count) — the ✓ Ready filter's fallback when no title has a ready one (OPEN 72 (c)); done: the month
      its last episode was finished, when finished.
    - finished_hours: the hours of its episodes in Finished (`finished_hours`' rule, by title: the titles' sum is it,
      a show half in Finished included — STATS-ADAPT, Sonic 12-17: *In Finished* and its titles count one thing).
    - seen: the newest month one of its episodes was marked watched (or Ukai timed it); cover: its work's cover record
      (`view_rows.cover_of`, a list), None without a work — the covers strip paints what is cached, never asks.
    `timed`: Ukai's {item id: [hours, month]} (`hours_watched`' rule: a title's time counts once); `learn`: {item id:
    its words still to learn} (`journey_render.to_learn`'s, by item), None without a Generate's counts."""
    from app.library_store import media_type_guess
    from app.services.view_rows import _show_key, _show_name, cover_of, pct_of
    shows = {}
    for item in sorted(items or (), key=lambda it: (it.get("ord") is None, it.get("ord") or 0, it.get("id") or 0)):
        if item.get("tier") not in CURRENT + (FINISHED, "goal"):
            continue
        shows.setdefault(_show_key(item), []).append(item)
    out = []
    for key, eps in shows.items():
        work = (works or {}).get(eps[0].get("work_id")) or {}
        tiers = {it.get("tier") for it in eps}
        status = "current" if tiers & set(CURRENT) else ("finished" if FINISHED in tiers else "goal")
        media = work.get("media_type")
        if not media:
            counts = {}
            for it in eps:
                counts[it.get("source_type")] = counts.get(it.get("source_type"), 0) + 1
            media = media_type_guess(counts, work.get("anilist_id"), work.get("tmdb_id"))
        known = counted = sentences = clear = 0
        new, ready, next_learn = [], 0, None
        for it in eps:
            if it.get("tier") in CURRENT and not it.get("watched") and it.get("availability") != "missing":
                k = (learn or {}).get(it.get("id"))
                if k == 0:
                    ready += 1
                if next_learn is None:
                    next_learn = -1 if k is None else k      # (-1: the next one has no count)
            snap = (snaps or {}).get(it.get("id")) or {}
            live = (numbers or {}).get(it.get("id"))
            try:
                known += int(snap.get("known") or 0)
                counted += int(snap.get("counted") or 0)
            except (TypeError, ValueError):
                pass
            n = live[2] if live and len(live) > 2 and live[2] is not None else snap.get("unknown")
            if isinstance(n, (int, float)) and not isinstance(n, bool):
                new.append(int(n))
            ks = live[3] if live and len(live) > 3 else None
            if ks and ks[0]:
                sentences += ks[0]
                clear += ks[1]
        dates = [month_of(it.get("graduated_at")) for it in eps if it.get("tier") == FINISHED]
        dates = [d for d in dates if d]
        seen = [month_of(it.get("watched_at")) for it in eps if it.get("watched")] + \
            [((timed or {}).get(it.get("id")) or [0, None])[1] for it in eps]
        seen = [d for d in seen if d]
        ref = cover_of(work)
        out.append({"key": f"{key[0]}{key[1]}", "title": _show_name(work, eps[0]), "status": status,
                    "kind": kind_of(media), "episodes": len(eps), "pct": pct_of(known, counted),
                    "lines": pct_of(clear, sentences), "eps": new, "new": sum(new) / len(new) if new else None,
                    "ready": ready, "next_learn": next_learn if next_learn is not None and next_learn >= 0 else None,
                    "hours": hours_watched(eps, hours_of, timed)["total"],
                    "finished_hours": hours_watched([it for it in eps if it.get("tier") == FINISHED], hours_of,
                                                    timed)["total"],
                    "seen": max(seen) if seen else None, "cover": list(ref) if ref is not None else None,
                    "cards": sum(int((cards or {}).get(it.get("id")) or 0) for it in eps),
                    "done": max(dates) if status == "finished" and dates else None})
    return out


def sort_titles(rows, sort):
    """Media's rows in `sort`'s order (`SORTS`): easiest — the fewest new words an episode; known — the most known;
    lines — the most lines followed; hours; cards; recent — the latest finished. A row with no figure for it goes last,
    in its order."""
    def figure(r):
        return {"easiest": r.get("new"), "known": r.get("pct"), "lines": r.get("lines"), "hours": r.get("hours"),
                "cards": r.get("cards"), "recent": r.get("done")}[sort]
    have = [r for r in rows if figure(r) is not None]
    rest = [r for r in rows if figure(r) is None]
    return sorted(have, key=figure, reverse=sort != "easiest") + rest


def filter_titles(rows, status, kind):
    """Media's rows of `status` ("all" for any; "ready": Current's with a ready episode — and when none has one, OPEN
    72 (c)'s fallback: Current's whose next episode has a count, its words to learn shown) and `kind` (None: any)."""
    def keeps(r):
        if status == "ready":
            return r.get("status") == "current" and (r.get("ready") or 0) > 0
        return status == "all" or r.get("status") == status
    kept = [r for r in rows if keeps(r) and (kind is None or r.get("kind") == kind)]
    if status == "ready" and not kept:
        kept = [r for r in rows if r.get("status") == "current" and r.get("next_learn") is not None
                and (kind is None or r.get("kind") == kind)]
    return kept


# --- Hours and Words & cards ------------------------------------------------------------------------------------- #
def _month_back(month, k):
    y, m = int(month[:4]), int(month[5:7]) - k
    while m < 1:
        y, m = y - 1, m + 12
    return f"{y:04d}-{m:02d}"


def last_months(figure, month, count=12):
    """A figure's `count` months ending with `month` (this month), oldest first, a month without one 0."""
    have = dict((figure or {}).get("months") or [])
    return [[m, have.get(m, 0)] for m in (_month_back(month, k) for k in range(count - 1, -1, -1))]


def mean_lately(figure, month, months=3, running=False):
    """A month's mean over the last `months` (this one in): a quiet month counts as 0. `running` (known words): the
    mean gain, from the total before them (the undated words, when the figure began inside them)."""
    if not (figure or {}).get("months"):
        return 0
    if not running:
        return sum(v for _m, v in last_months(figure, month, months)) / months
    first = figure["months"][0][0]
    before_m = _month_back(month, months)
    if before_m < first:
        before = figure.get("undated") or 0
    else:
        before = max((v for m, v in figure["months"] if m <= before_m), default=figure.get("undated") or 0)
    now = max((v for m, v in figure["months"] if m <= month), default=before)
    return (now - before) / months


def top_titles(rows, field, status=None, count=5):
    """The `count` titles with the most `field` (of `status`, any when None), none with 0 -> (rows, how many more,
    their `field` summed)."""
    have = [r for r in rows or () if (status is None or r.get("status") == status) and (r.get(field) or 0) > 0]
    have.sort(key=lambda r: r.get(field) or 0, reverse=True)
    return have[:count], len(have[count:]), sum(r.get(field) or 0 for r in have[count:])


def by_kind(rows):
    """Hours by kind -> [[kind, hours], …], the most first; a kind with none left out."""
    out = {}
    for r in rows or ():
        out[r.get("kind")] = out.get(r.get("kind"), 0.0) + float(r.get("hours") or 0)
    return [[k, h] for k, h in sorted(out.items(), key=lambda kv: -kv[1]) if h > 0]


def adds_up(known, cards, hours):
    """Words & cards' *How it adds up* -> {cards_per_hour, words_per_hour (the known words gained since the first
    dated month, an hour watched), carded (cards made over those words, %)}; None where it can't be said."""
    months = (known or {}).get("months") or []
    gained = months[-1][1] - months[0][1] if len(months) > 1 else 0
    return {"cards_per_hour": cards / hours if hours > 0 else None,
            "words_per_hour": gained / hours if hours > 0 and gained > 0 else None,
            "carded": 100.0 * cards / gained if gained > 0 else None}


def sweep(items, snaps, numbers, works=None):
    """The clean sweep (Achievements): watched episodes with 0 new words now — the live *N new*, else the newest
    Generate's unknown words (the count at watch time isn't kept) -> {"count", "first": the earliest one's watched
    month, None without a date; "title": that one's title (the window's name for its show), else the first's}."""
    from app.services.view_rows import _show_name
    count, first, title = 0, None, None
    for it in items or ():
        if not it.get("watched"):
            continue
        live = (numbers or {}).get(it.get("id"))
        new = live[2] if live and len(live) > 2 and live[2] is not None else ((snaps or {}).get(it.get("id")) or {}
                                                                              ).get("unknown")
        if new == 0:
            count += 1
            m = month_of(it.get("watched_at"))
            if title is None or (m and (first is None or m < first)):
                title = _show_name((works or {}).get(it.get("work_id")) or {}, it)
                first = m or first
    return {"count": count, "first": first, "title": title}


# --- Round 2's figures (DESIGN2.md § 5): from what is already kept, nothing new tracked ----------------------------- #
THEN_DAYS = 30                  # W1: a then → now only this long after the then
THEN_POINTS = 5                 # … and only this many points apart
NEEDED_MONTHS = 12              # W4: the words known in the last this-many months
NEEDED_COUNT = 5
UKAI_SHOWN_S = 10 * 3600        # W5: Ukai's timed hours shown from 10 h (PROVISIONAL, DESIGN2 § 7 call 5)


def library_share(snaps):
    """W3: every item's newest-Generate snapshot -> {"known", "counted"} summed (running words, not different
    words; `current_known`'s rule without the tier filter). One pass, no read of its own."""
    known = counted = 0
    for snap in (snaps or {}).values():
        try:
            k, c = int(snap.get("known") or 0), int(snap.get("counted") or 0)
        except (TypeError, ValueError):
            continue
        if c > 0:
            known += k
            counted += c
    return {"known": known, "counted": counted}


def passed(items, snaps):
    """W2: the words of every watched item, as its newest Generate counted them (a rewatch counts once; today's
    tokenizer) — words heard and read. One pass over the items."""
    total = 0
    for it in items or ():
        if not it.get("watched"):
            continue
        try:
            total += int(((snaps or {}).get(it.get("id")) or {}).get("counted") or 0)
        except (TypeError, ValueError):
            continue
    return total


def _days_between(when, today):
    """Days from `when` (the store's ISO text, or ms / s since 1970) to `today` (a date); None when unreadable."""
    try:
        if isinstance(when, (int, float)) and not isinstance(when, bool):
            day = datetime.fromtimestamp(when / 1000.0 if abs(when) > 1e11 else float(when), timezone.utc).date()
        else:
            day = datetime.strptime(str(when)[:10], "%Y-%m-%d").date()
    except (OverflowError, OSError, ValueError, TypeError):
        return None
    return (today - day).days


def then_now(items, growth, today):
    """W1: each title's then → now {title key: [pct then, pct now, "done" | "added" | "prior", month of then]}: known
    over counted summed over its items holding both snapshots — `done` (its ✓ Done or its move to Finished) when every
    such item has one, else `added` (`prior`: kept from when the snapshots began, never its add). Only with the then
    THEN_DAYS old or more and THEN_POINTS or more apart. `growth`: `growth_of`'s {item id: {kind: snapshot}}. One
    pass over the items, one over the titles."""
    from app.services.view_rows import _show_key, pct_of
    titles = {}
    for it in items or ():
        g = (growth or {}).get(it.get("id")) or {}
        if not g.get("last"):
            continue
        titles.setdefault(_show_key(it), []).append(g)
    out = {}
    for key, gs in titles.items():
        kind = "done" if all(g.get("done") for g in gs) else "added"
        pairs = [(g[kind], g["last"]) for g in gs if g.get(kind)]
        if not pairs:
            continue
        try:
            then = pct_of(sum(int(a.get("known") or 0) for a, _b in pairs), sum(int(a.get("counted") or 0) for a, _b in pairs))
            now = pct_of(sum(int(b.get("known") or 0) for _a, b in pairs), sum(int(b.get("counted") or 0) for _a, b in pairs))
        except (TypeError, ValueError):
            continue
        ats = [a.get("at") for a, _b in pairs if a.get("at") is not None]
        if then is None or now is None or not ats:
            continue
        first = min(ats, key=lambda a: str(a))
        days = _days_between(first, today)
        if days is None or days < THEN_DAYS or now - then < THEN_POINTS:
            continue
        if kind == "added" and any(a.get("prior") for a, _b in pairs):
            kind = "prior"
        out[f"{key[0]}{key[1]}"] = [round(then, 1), round(now, 1), kind, month_of(first)]
    return out


REACH_PCT = 90                  # a 6+ Months title is "within reach" at this share of its words known (Sonic 12-17)
REACH_MONTHS = 12               # ... only this many months ahead at your pace
REACH_COUNT = 2


def within_reach(rows, then, month, bar=REACH_PCT, horizon=REACH_MONTHS, count=REACH_COUNT):
    """Round 3 (Sonic 12-17: goal content on the road): the 6+ Months titles that come within reach at your pace ->
    [[title, month, key, cover]] soonest first — month None: within reach now; cover: the title's cover record (the
    road's goal stone paints it when cached), or None. No ranker of its own, Generate's numbers only: the title's
    then → now (`then_now`, the growth snapshots — its pace in points a month since the then) and the bar it must
    reach, `REACH_PCT` of its words known (round 4, Sonic: one fixed share for everyone, not Current's). A title with
    no then → now (under THEN_DAYS old or THEN_POINTS apart) or no pace is left out, never guessed. One pass."""
    if not month:
        return []
    out = []
    for t in rows or ():
        if t.get("status") != "goal":
            continue
        tn = (then or {}).get(t.get("key"))
        if not tn or tn[3] is None:
            continue
        now = t.get("pct") if t.get("pct") is not None else tn[1]
        if now >= bar:
            out.append([t, None, 0])
            continue
        gone = (int(month[:4]) - int(tn[3][:4])) * 12 + int(month[5:7]) - int(tn[3][5:7])
        pace = (tn[1] - tn[0]) / max(1, gone)
        if pace <= 0:
            continue
        ahead = math.ceil((bar - now) / pace)
        if ahead <= horizon:
            y, m = int(month[:4]), int(month[5:7]) + ahead
            out.append([t, f"{y + (m - 1) // 12:04d}-{(m - 1) % 12 + 1:02d}", ahead])
    return [[t["title"], when, t.get("key"), t.get("cover")] for t, when, _k in sorted(out, key=lambda r: r[2])[:count]]


def needed(entries, counts, today, months=NEEDED_MONTHS, count=NEEDED_COUNT, language="ja"):
    """W4: the words known in the last `months` months that your library uses most -> [[word, uses, month known]],
    the most used first. `entries`: KnownWord.json's (`known_over_time`'s rules: known, its earliest date); `counts`:
    the token store's {(lemma, reading): uses} (`word_counts`), a word's readings summed. Uses are the library's now,
    not times met before it was learned. Left out: grammar (た, れる, ば, 了: `sentence_table.grammar_words`), and a word
    whose only date is the first Anki sync's — every row that sync wrote holds its one moment, the earliest of the
    sync's own (`SOURCE`), and says when the sync ran, not when the word was learned. One pass over the entries, one
    over the counts, `heapq.nlargest`."""
    import heapq
    from app.anki_sync import SOURCE, _is_known, _norm
    from app.sentence_table import grammar_words
    y, m = today.year, today.month - months
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    since = f"{y:04d}-{m:02d}"
    first_sync = min((e["created"] for e in entries or () if isinstance(e, dict) and e.get("source") == SOURCE
                      and isinstance(e.get("created"), str) and e["created"]), default=None)
    first = {}                                            # word -> (its earliest month, that date, the first sync's?)
    for entry in window_idle.paced(entries or (), 500):       # (19,000 words: 0.1-0.2 s)
        if not _is_known(entry) or not isinstance(entry.get("dictForm"), str):
            continue
        word = _norm(entry.get("dictForm"))
        when = month_of(entry.get("created"))
        if not word or when is None:
            continue
        dated = (when, str(entry["created"]), entry.get("source") == SOURCE and entry["created"] == first_sync)
        if word not in first or dated < first[word]:
            first[word] = dated
    grammar = grammar_words(language)
    recent = {w: when for w, (when, _date, synced) in first.items()
              if when > since and not synced and w not in grammar}                           # 12 months, this one in
    if not recent:
        return []
    uses = {}
    for (lemma, _reading), k in window_idle.paced((counts or {}).items(), 5000):
        if lemma in recent and k > 0:
            uses[lemma] = uses.get(lemma, 0) + k
    return [[w, k, recent[w]] for w, k in heapq.nlargest(count, uses.items(), key=lambda wk: (wk[1], wk[0]))]


def ukai_sessions(language):
    """Ukai's sessions for `language` [(content_key, started_ms, seconds)]; [] without the module or its log."""
    try:
        from modules.ukai import watch_log
    except Exception:
        return []
    return watch_log.kept(language)


# --- Piyo ------------------------------------------------------------------------------------------------------- #
LIGHT_KINDS = ("quiz", "recognize", "cloze")    # quick recognition rounds alone: light exercises (PROVISIONAL)


def piyo_mode(progress):
    """How the learner practises with Piyo, from the kinds of rounds kept (`progress(detail=True)`'s kinds): "none"
    (no rounds), "light" (quick recognition rounds only) or "full" (workouts, chats, output or writing: the plugin).
    A guess: a round keeps no word of which client started it."""
    if not progress or not progress.get("rounds"):
        return "none"
    kinds = set(progress.get("kinds") or ())
    return "light" if kinds and kinds <= set(LIGHT_KINDS) else "full"


def calendar(days, today):
    """The last five weeks, Monday first: [[date, answers, still to come], …] (35), from the Monday four weeks before
    this week's to this week's Sunday."""
    from datetime import timedelta
    start = today - timedelta(days=today.weekday() + 28)
    out = []
    for k in range(35):
        d = start + timedelta(days=k)
        out.append([d.isoformat(), int((days or {}).get(d.isoformat()) or 0), d > today])
    return out


def week_keys(today, weeks=4):
    """The newest `weeks` ISO weeks ("2026-W51"), oldest first, this one last."""
    from datetime import timedelta
    out = []
    for k in range(weeks - 1, -1, -1):
        y, w, _d = (today - timedelta(weeks=k)).isocalendar()
        out.append(f"{y}-W{w:02d}")
    return out


def weekly(accuracy, today):
    """Right answers a week by kind -> [[kind, [% or None, …four weeks, oldest first]], …] by kind's name."""
    keys = week_keys(today)
    out = []
    for kind in sorted(accuracy or {}):
        by_week = {row.get("week"): row for row in accuracy[kind] if isinstance(row, dict)}
        out.append([kind, [100.0 * by_week[k]["right"] / by_week[k]["of"] if k in by_week and by_week[k].get("of")
                           else None for k in keys]])
    return out


def skill_week(accuracy, skill, week):
    """A skill's right answers in `week`, %: its kinds' (`practice_rounds.SKILLS`) summed; None with none."""
    from app.practice_rounds import SKILLS
    right = of = 0
    for kind, rows_ in (accuracy or {}).items():
        if SKILLS.get(kind) != skill:
            continue
        for row in rows_:
            if isinstance(row, dict) and row.get("week") == week:
                right += row.get("right") or 0
                of += row.get("of") or 0
    return 100.0 * right / of if of else None


def month_name(month):
    """"2026-12" -> "Dec 2026" (as the tab names a month); anything else as it is ("" for None)."""
    if not month:
        return ""
    try:
        m = int(month[5:7])
        if 1 <= m <= 12:
            return f"{MONTHS[m - 1]} {int(month[:4])}"
    except (ValueError, TypeError):
        pass
    return str(month)


# --- the reader --------------------------------------------------------------------------------------------------- #
def read(language, data_dir=None, user_files_dir=None, settings=None, open_tokens=None, numbers=None, needed_too=True,
         kept=None):
    """The four figures for `language`, read from what Surasura keeps -> {"known", "made", "hours", "coverage",
    "store"}: `store` False when there is no ready library store (the figures that need it then empty). Read only:
    KnownWord.json parsed (never written), the library store opened as a reader (its open's own look may mark a
    damaged file, as every open does), the token store's lengths through its read-only opener. Each source alone:
    one that can't be read is that figure's empty state, never the others'. `settings`: the settings dict (*Episode
    length when a file has no times*, *Reading speed*: the hours' rule); `open_tokens`: () -> a token store reader
    (default `token_index.open_reader`); `numbers`: the window's live numbers {item id: (known, counted, n_new, ks)}
    (`moves.Numbers`' table, its snapshot), for Media's *N new* and *Known sentences*. `kept`: a dict given the known
    words' "entries", for `read_needed` after it (KnownWord.json parsed once a page's read)."""
    from app.path_utils import get_data_path, get_user_files_path
    data_dir = data_dir or get_data_path(language)
    user_files_dir = user_files_dir or get_user_files_path(language)
    out = {"known": empty(), "made": empty(), "hours": empty(), "coverage": [], "store": False,
           "current": current_known((), {}), "hours_finished": 0.0, "milestones": [],
           "month": datetime.now().strftime("%Y-%m"), "today": datetime.now().date().isoformat(), "piyo": None, "piyo_keeping": True, "titles": [],
           "sweep": {"count": 0, "first": None, "title": None}, "piyo_history": None,
           "library": {"known": 0, "counted": 0}, "passed": 0, "then_now": {}, "needed": [], "ukai": None,
           "reach": [], "kept_since": None, "jlpt": None}
    TIMES.clear()
    entries = _alone("known words", lambda: _timed("known", _known_entries, user_files_dir, language), [])
    if kept is not None and entries:             # (none read: `read_needed` looks for itself)
        kept["entries"] = entries
    record = _alone("known words", lambda: _figure_record(user_files_dir, language), None)
    out["known"] = _alone("known words", lambda: known_over_time(entries, language, record), empty())
    out["milestones"] = milestones(out["known"])
    from app import practice_rounds
    out["piyo_keeping"] = _alone("Piyo's switch", lambda: practice_rounds.keeps(settings), True)
    if out["piyo_keeping"]:
        out["piyo"] = _alone("Piyo's rounds", lambda: practice_rounds.progress(language, detail=True), None)
        out["piyo_history"] = _alone("Piyo's rounds", lambda: practice_rounds.history(language), None)
    try:
        from app import library_store
        store = library_store.open_store(language, data_dir, user_files_dir, role="reader", busy_wait=0.5)
    except Exception:
        store = None
    if store is None:
        return out
    sessions = _alone("Ukai's timed hours", lambda: _timed("ukai", ukai_sessions, language), [])
    timed, rest = {}, empty()
    try:
        with store._reading():                  # one read: the figures describe the same store
            items, works = _alone("the library", lambda: _items(store), (None, {}))
            if items is not None:
                out["store"] = True
                dates = _alone("the watched dates", store.watched_dates, {})
                for item in items:
                    item["watched_at"] = dates.get(item["id"])
            out["made"] = _alone("the cards made", lambda: made_over_time(store.made_dates()), empty())
            cards = _alone("the cards made", store.made_by_item, {})
            growth = _alone("the coverage", lambda: _timed("growth", store.growth_of,
                                                           kinds=("last", "done", "added")) or {}, {})
            out["kept_since"] = _alone("the store's start", lambda: month_of(store._meta().get("migrated_at")), None)
            if sessions:
                timed, rest = _alone("Ukai's timed hours", lambda: ukai_split(sessions, store.paired_item),
                                     ({}, empty()))
    except Exception as e:
        print(f"Warning: the Stats page couldn't read the library store: {e}")
        items, works, growth, cards = None, {}, {}, {}
    finally:
        try:
            store.close()
        except Exception:
            pass
    if items is not None:
        snaps = {i: k.get("last") for i, k in growth.items() if k.get("last")}
        out["library"] = _alone("the library's words", lambda: _timed("library", library_share, snaps), out["library"])
        out["passed"] = _alone("the words heard and read", lambda: _timed("passed", passed, items, snaps), 0)
        today = datetime.now().date()
        out["then_now"] = _alone("then and now", lambda: _timed("then_now", then_now, items, growth, today), {})
        out["coverage"] = _alone("the coverage", lambda: coverage_by_show(items, works, snaps), [])
        out["current"] = _alone("the coverage", lambda: current_known(items, snaps), out["current"])
        hours_of = _alone("the hours watched", lambda: _hours_reader(language, data_dir, items, settings, open_tokens),
                          None)
        if hours_of is not None:
            out["hours"] = _alone("the hours watched", lambda: add_hours(hours_watched(items, hours_of, timed), rest),
                                  empty())
            out["hours_finished"] = _alone("the hours watched", lambda: finished_hours(items, hours_of, timed), 0.0)
        learn = _alone("the ready episodes", lambda: _timed("learn", _to_learn, language, items), None)
        out["titles"] = _alone("the titles", lambda: titles(items, works, snaps, numbers or {},
                                                            hours_of or (lambda _rel: None), cards, timed, learn), [])
        out["reach"] = _alone("the titles within reach", lambda: within_reach(
            out["titles"], out["then_now"], out["month"]), [])
        out["sweep"] = _alone("the clean sweeps", lambda: sweep(items, snaps, numbers or {}, works), out["sweep"])
    if entries and needed_too:
        out["needed"] = read_needed(language, user_files_dir, settings, open_tokens, entries)
    if sessions:
        out["ukai"] = _alone("Ukai's timed minutes", lambda: [round(sum(float(x[2] or 0) for x in sessions)),
                                                               len(sessions), round(rest["total"] * 3600)], None)
    return out


def read_needed(language, user_files_dir=None, settings=None, open_tokens=None, entries=None, counts=None):
    """W4 alone (round 3: its own read, after the rest has drawn — ≈ 0.4 s at 20k files): the words you needed most.
    `entries`, `counts`: the known words and the library's uses when the caller has just read them."""
    if entries is None:
        from app.path_utils import get_user_files_path
        entries = _alone("known words", lambda: _known_entries(user_files_dir or get_user_files_path(language),
                                                               language), [])
    if not entries:
        return []
    return _alone("the words you needed", lambda: _timed("needed", _needed, entries, language, settings, open_tokens,
                                                          counts), [])


def jlpt_levels(language, settings=None, user_files_dir=None, kept=None):
    """The JLPT tile's figures (YARDSTICK, SPEC § 2.1): [[level, total, known, waiting, aside, absent, apart]] N5 → N1
    (`jlpt.levels`), or None — not Japanese, or no token store yet. Read beside W4 (the page's second read: the same
    token store counts: put in `kept`, a dict, as "counts"), never in the first."""
    from app import jlpt
    got = _alone("the JLPT levels", lambda: _timed("jlpt", jlpt.read, language, settings, None, user_files_dir), None)
    if got is not None and kept is not None:
        kept["counts"] = got.counts
    return [list(level) for level in got.levels] if got is not None else None


TIMES = {}                      # the last read's seconds by part (measured for the design's costs; never drawn)


def _timed(part, fn, *args, **kwargs):
    started = time.perf_counter()
    try:
        return fn(*args, **kwargs)
    finally:
        TIMES[part] = time.perf_counter() - started


def _needed(entries, language, settings, open_tokens, counts=None):
    """W4's read: the token store's counts (`word_counts`, its own reader, closed after; or `counts`, just read) × the
    known words."""
    if counts is not None:
        return needed(entries, counts, datetime.now().date(), language=language)
    tokens = None
    try:
        if open_tokens is not None:
            tokens = open_tokens()
        else:
            from app import token_index
            tokens = token_index.open_reader(language)
        if tokens is None:
            return []
        counts, _total = tokens.word_counts(settings)
    finally:
        if tokens is not None:
            try:
                tokens.close()
            except Exception:
                pass
    return needed(entries, counts, datetime.now().date(), language=language)


def _alone(what, fn, fallback):
    """One source's figure, or `fallback` when it can't be read (said once in the log): never another's. A save or a
    press under way goes first (`window_idle.step_aside`)."""
    window_idle.step_aside()
    try:
        return fn()
    except Exception as e:
        print(f"Warning: the Stats page couldn't read {what}: {e}")
        return fallback


def _to_learn(language, items, results_dir=None):
    """{item id: its words still to learn} from the last Generate's counts (`journey_render.to_learn`: the journey's
    one meaning of ready, OPEN 73), by each item's path; None without them."""
    from app import journey_render
    by_path = journey_render.to_learn(language, results_dir)
    if by_path is None:
        return None
    return {it["id"]: by_path[rel.replace("\\", "/")] for it in items
            if (rel := it.get("rel_path")) and rel.replace("\\", "/") in by_path}


def _items(store):
    """(The library's items as the rules read them — `ord`: the window's order, the scheduled first —, its works
    {id: row}), from one feed read."""
    feed = store.read_feed()
    works = {w["id"]: w for w in feed["works"]}
    order = {i: n for n, (i, _tier) in enumerate(store.scheduled_ids())}
    return [{"id": row["id"], "rel_path": row.get("rel_path"), "work_id": row.get("work_id"),
             "watched": row.get("watched"), "tier": row.get("tier"), "graduated_at": row.get("graduated_at"),
             "source_type": row.get("source_type"), "parent_folder": row.get("parent_folder"), "title": row.get("title"),
             "availability": row.get("availability"),
             "ord": order.get(row["id"], len(order) + (row.get("ord") or 0))} for row in feed["items"]], works


def _known_entries(user_files_dir, language):
    """KnownWord.json's entries, read only (`anki_sync`'s own reader: its encodings, its shapes); [] when there is
    none or it can't be read."""
    try:
        import os
        from app import anki_sync
        _data, words = anki_sync._read_known_file(language, os.path.join(user_files_dir, anki_sync.KNOWN_FILE))
        return words or []
    except Exception:
        return []


def finished_page(language, data_dir=None, user_files_dir=None, settings=None, open_tokens=None):
    """FIN-WALL: what the Finished page shows beside its covers -> {"total": the hours of everything in Finished (the
    Stats page's own figure, `finished_hours`), "hours": {item id: its hours}, "grew": {item id: (known, counted when
    it came, known, counted when it was finished)}, for an item with both snapshots}, or None without a ready store.
    Read only, on a worker."""
    from app import library_store
    from app.path_utils import get_data_path, get_user_files_path
    data_dir = data_dir or get_data_path(language)
    store = library_store.open_store(language, data_dir, user_files_dir or get_user_files_path(language),
                                     role="reader", busy_wait=0.5)
    if store is None:
        return None
    try:
        with store._reading():
            items = [it for it in _items(store)[0] if it.get("tier") == FINISHED]
            growth = store.growth_of([it["id"] for it in items], kinds=("added", "done", "last")) if items else {}
            sessions = ukai_sessions(language)
            timed = ukai_split(sessions, store.paired_item)[0] if sessions else {}
    finally:
        store.close()
    hours_of = _hours_reader(language, data_dir, items, settings, open_tokens)
    hours = {it["id"]: finished_hours([it], hours_of, timed) for it in items}
    grew = {}
    for item, kinds in growth.items():
        then, now = kinds.get("added"), kinds.get("done") or kinds.get("last")
        if then and now and then["counted"] and now["counted"]:
            grew[item] = (then["known"], then["counted"], now["known"], now["counted"])
    return {"total": sum(hours.values()), "hours": hours, "grew": grew}


def _figure_record(user_files_dir, language):
    """The known-words figure's record for the language's KnownWord.json (`token_index.known_figure_record`), or None."""
    import os
    from app import anki_sync, token_index
    found = token_index.known_figure_record(language, os.path.join(user_files_dir, anki_sync.KNOWN_FILE))
    return found[0] if found else None


def _hours_reader(language, data_dir, items, settings, open_tokens):
    """rel_path -> its file's hours by `word_selection.file_hours`' rule (the length the token store keeps; a file it
    holds none for counted as one with no times), for the items gone through, in one statement."""
    import os
    from app import word_selection
    from app.services.density import selection
    minutes, speed = selection(settings)
    rels = {it["rel_path"] for it in items if gone_through(it) and it.get("rel_path")}
    full = {rel: os.path.join(data_dir, *rel.split("/")) for rel in rels}
    lengths = {}
    tokens = None
    try:
        if open_tokens is not None:
            tokens = open_tokens()
        else:
            from app import token_index
            tokens = token_index.open_reader(language)
        if tokens is not None and full:
            got = tokens.lengths_by_path(full.values())
            lengths = {rel: got[p] for rel, p in full.items() if p in got}
    except Exception:
        lengths = {}
    finally:
        if tokens is not None:
            try:
                tokens.close()
            except Exception:
                pass
    return lambda rel: word_selection.file_hours(lengths.get(rel), minutes, speed) if rel in full else None


# --- the bank (round 3, Sonic 12-17: "stats banked / stored … so it feels instant and then updates") ------------- #
BANK_SCHEMA = 3                 # 2: `reach` rows carry the key and the cover (round 4); 3: never one of 2, which may
#                                 have been read without the window's numbers (STATS-WAITS)


def bank_path(language, data_dir=None):
    """`stats_<lang>_<key>.json` beside the library store (`library_store.library_db_path`: the local data folder,
    keyed by the data folder through `path_utils`), never in User Files or the data folder."""
    import os
    from app import library_store
    from app.path_utils import get_data_path
    db = library_store.library_db_path(language, data_dir or get_data_path(language))
    return os.path.join(os.path.dirname(db), "stats_" + os.path.basename(db)[len("library_"):-3] + ".json")


def plain(figures):
    """The figures as the bank holds them (tuples as lists, keys as text): a fresh read and a banked one compare equal
    when nothing changed."""
    import json
    return json.loads(json.dumps(figures, ensure_ascii=False))


def banked(language, data_dir=None):
    """The last figures banked for `language`, or None (none yet, another schema or language, unreadable). The
    window's thread: one small file read, no store opened."""
    import json
    try:
        with open(bank_path(language, data_dir), encoding="utf-8") as f:
            held = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(held, dict) or held.get("schema") != BANK_SCHEMA or held.get("language") != language:
        return None
    figures = held.get("figures")
    return figures if isinstance(figures, dict) else None


def bank(language, figures, data_dir=None):
    """Keep `figures` as `language`'s last (written whole, then swapped in: a reader never sees half). False when it
    can't be written (the page works on without it)."""
    import json
    import os
    import threading
    part = None
    try:
        path = bank_path(language, data_dir)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        part = f"{path}.{os.getpid()}.{threading.get_ident()}.part"     # the page's and the shell's writers: one each
        with open(part, "w", encoding="utf-8") as f:
            json.dump({"schema": BANK_SCHEMA, "language": language, "at": datetime.now().isoformat(timespec="seconds"),
                       "figures": figures}, f, ensure_ascii=False, separators=(",", ":"))
        os.replace(part, path)
        return True
    except (OSError, TypeError, ValueError) as e:
        print(f"Warning: the Stats page couldn't keep its figures: {e}")
        if part is not None:
            try:
                os.remove(part)                           # never a half file left beside the bank
            except OSError:
                pass
        return False


def live_numbers(writer, language):
    """The window's live numbers for `language` ({item id: (known, counted, n_new, ks)}: the Current list's *N new* and
    *Known sentences*), a copy; None without them (another language's, or no library yet)."""
    numbers = getattr(writer, "numbers", None)
    if numbers is None or getattr(numbers, "language", language) != language:
        return None
    try:
        return dict(numbers()[1] or {})
    except Exception:
        return None


def numbers_in(writer, language):
    """STATS-WAITS: whether `live_numbers` has its answer for `language` — the figures, or that there are none (no list
    yet, one that can't be read) —, never while they are on their way (`moves.Numbers.awaited`), another language's, or
    with no writer (a language switch under way). A read made before it takes another figure for *N new*."""
    if writer is None:
        return False
    numbers = getattr(writer, "numbers", None)
    if getattr(numbers, "language", language) != language:
        return False
    awaited = getattr(numbers, "awaited", None)
    return awaited is None or not awaited()


def counted(numbers):
    """Whether the live numbers hold an *N new* at all: without one (no list, another language's, one out of date with
    none kept) the titles' new words are another figure — shown, never banked (STATS-WAITS)."""
    return any(v[2] is not None for v in (numbers or {}).values())


def numbers_version(writer):
    """The version of the window's live numbers (`moves.Numbers.version`: another one, other figures; read without
    their lock), None without them."""
    return getattr(getattr(writer, "numbers", None), "version", None)


def rebank(language, settings=None, numbers=None):
    """After a Generate or a known-words sync (`shell.Services._known_moved`): read everything again and bank it — only
    when a bank is there already (the learner has opened Stats once: nobody else pays for it). Off the window's
    thread. -> True when banked."""
    import os
    if not os.path.isfile(bank_path(language)):
        return False
    kept = {}
    figures = read(language, settings=settings, numbers=numbers, needed_too=False, kept=kept)
    figures["jlpt"] = jlpt_levels(language, settings, kept=kept)       # (as the page's second read: one count for both)
    figures["needed"] = read_needed(language, None, settings, entries=kept.get("entries"), counts=kept.get("counts"))
    return bank(language, plain(figures))
