"""The Stats page's figures (Sonic's feature 1, 2026-12-13): counted only from what Surasura already keeps — no new
stored data, nothing written. The rules are plain functions over plain rows (this module's first half); `read` (its
second half) gathers those rows for a language, read only. The window only draws what they return.

- **Words known over time** (`known_over_time`): KnownWord.json's known entries by `created`, the date the word became
  known (`anki_sync._entry`). A word once, at its earliest date (known again after a lapse appends an entry).
- **Cards made** (`made_over_time`): the library store's `made_words` rows by `made_at`.
- **Hours watched** (`hours_watched`): each watched item's file hours (`word_selection.file_hours`' rule) by the month
  of `watched_at` (Kura-WD: NULL for a mark made before the dates; counted, under *before dates*).
- **Coverage per show** (`coverage_by_show`): each show's items' newest-Generate snapshot (the growth table's `last`),
  summed known over summed counted, as the window's own row (`view_rows._row`, `pct_of`); in library order.

A month is "YYYY-MM"; a figure's months run from its first to its last with none skipped, so a chart's steps are even.
"""
import math
from datetime import datetime, timezone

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


def known_over_time(entries):
    """KnownWord.json's entries -> {"total", "undated", "months": [[month, words known by its end], …]}: the entries
    the app counts known, each word as it counts one (`anki_sync._is_known`: KNOWN or on a card; `_norm`: NFKC,
    spaces trimmed — so `total` is `anki_sync.count_known`'s), a word once at its earliest readable date; one with no
    readable date counted from the start (in every month's total, and `undated`)."""
    from app.anki_sync import _is_known, _norm
    first = {}
    for entry in entries or ():
        if not _is_known(entry) or not isinstance(entry.get("dictForm"), str):
            continue
        word = _norm(entry.get("dictForm"))
        if not word:
            continue
        m = month_of(entry.get("created"))
        if word not in first:
            first[word] = m
        elif m is not None and (first[word] is None or m < first[word]):
            first[word] = m
    if not first:
        return empty()
    undated = sum(1 for m in first.values() if m is None)
    dated = {}
    for m in first.values():
        if m is not None:
            dated[m] = dated.get(m, 0) + 1
    return {"total": len(first), "undated": undated, "months": _by_month(dated, running=True, start=undated)}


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


def hours_watched(items, hours_of):
    """The library's items and `hours_of(rel_path)` -> hours or None -> {"total", "undated", "months": [[month, hours
    watched in it], …]}: every watched item's hours (none known: 0), by the month it was marked watched."""
    dated, total, undated = {}, 0.0, 0.0
    for item in items or ():
        if not item.get("watched"):
            continue
        try:
            hours = float(hours_of(item.get("rel_path")) or 0.0)
        except (TypeError, ValueError):
            hours = 0.0
        if not math.isfinite(hours) or hours < 0:
            hours = 0.0                                   # one file's odd length: none, never the figure's
        total += hours
        m = month_of(item.get("watched_at"))
        if m is None:
            undated += hours
        else:
            dated[m] = dated.get(m, 0.0) + hours
    return {"total": total, "undated": undated, "months": _by_month(dated)}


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


# --- the reader --------------------------------------------------------------------------------------------------- #
def read(language, data_dir=None, user_files_dir=None, settings=None, open_tokens=None):
    """The four figures for `language`, read from what Surasura keeps -> {"known", "made", "hours", "coverage",
    "store"}: `store` False when there is no ready library store (the figures that need it then empty). Read only:
    KnownWord.json parsed (never written), the library store opened as a reader (its open's own look may mark a
    damaged file, as every open does), the token store's lengths through its read-only opener. Each source alone:
    one that can't be read is that figure's empty state, never the others'. `settings`: the settings dict (*Episode
    length when a file has no times*, *Reading speed*: the hours' rule); `open_tokens`: () -> a token store reader
    (default `token_index.open_reader`)."""
    from app.path_utils import get_data_path, get_user_files_path
    data_dir = data_dir or get_data_path(language)
    user_files_dir = user_files_dir or get_user_files_path(language)
    out = {"known": empty(), "made": empty(), "hours": empty(), "coverage": [], "store": False}
    out["known"] = _alone("known words", lambda: known_over_time(_known_entries(user_files_dir, language)), empty())
    try:
        from app import library_store
        store = library_store.open_store(language, data_dir, user_files_dir, role="reader", busy_wait=0.5)
    except Exception:
        store = None
    if store is None:
        return out
    try:
        with store._reading():                  # one read: the figures describe the same store
            items, works = _alone("the library", lambda: _items(store), (None, {}))
            if items is not None:
                out["store"] = True
                dates = _alone("the watched dates", store.watched_dates, {})
                for item in items:
                    item["watched_at"] = dates.get(item["id"])
            out["made"] = _alone("the cards made", lambda: made_over_time(store.made_dates()), empty())
            last = _alone("the coverage", lambda: store.growth_of(kinds=("last",)) or {}, {})
    except Exception as e:
        print(f"Warning: the Stats page couldn't read the library store: {e}")
        items, works, last = None, {}, {}
    finally:
        try:
            store.close()
        except Exception:
            pass
    if items is not None:
        out["coverage"] = _alone("the coverage", lambda: coverage_by_show(
            items, works, {i: k.get("last") for i, k in last.items() if k.get("last")}), [])
        out["hours"] = _alone("the hours watched", lambda: hours_watched(
            items, _hours_reader(language, data_dir, items, settings, open_tokens)), empty())
    return out


def _alone(what, fn, fallback):
    """One source's figure, or `fallback` when it can't be read (said once in the log): never another's."""
    try:
        return fn()
    except Exception as e:
        print(f"Warning: the Stats page couldn't read {what}: {e}")
        return fallback


def _items(store):
    """(The library's items as the rules read them — `ord`: the window's order, the scheduled first —, its works
    {id: row}), from one feed read."""
    feed = store.read_feed()
    works = {w["id"]: w for w in feed["works"]}
    order = {i: n for n, (i, _tier) in enumerate(store.scheduled_ids())}
    return [{"id": row["id"], "rel_path": row.get("rel_path"), "work_id": row.get("work_id"),
             "watched": row.get("watched"), "parent_folder": row.get("parent_folder"), "title": row.get("title"),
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


def _hours_reader(language, data_dir, items, settings, open_tokens):
    """rel_path -> its file's hours by `word_selection.file_hours`' rule (the length the token store keeps; a file it
    holds none for counted as one with no times), for the watched items, in one statement."""
    import os
    from app import word_selection
    from app.services.density import selection
    minutes, speed = selection(settings)
    rels = {it["rel_path"] for it in items if it.get("watched") and it.get("rel_path")}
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
