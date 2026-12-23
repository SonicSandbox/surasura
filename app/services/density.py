"""*Best to mine next* (WHITELIST WL-5; spec TheForge `tracks/connect/work/whitelist/SPEC.md` § 5 + Part 2): each title's
**new words an hour**, ranked, for the sheet the link in Current's heading opens while *Word list* is chosen.

- **New** = not known yet, on the list Generate made (your word list while it picks your words): the rows' rule,
  counted **as if the title were at the top of Current** (`plan_engine.Engine.held_new`, the walk the word card does),
  so the order never changes it and a move costs nothing.
- **Hours** = HOURS-REAL's per file (`word_selection.file_hours`: a timed file its seconds, a book its characters at
  *Reading speed*, a spoken file with no times at *Episode length when a file has no times*), from the token store's
  lengths (`token_index.Store.lengths_by_path`, one statement).
- **Two views** (Sonic 12-04): *Whole show* — every new word from the title's next unwatched file to its end ÷ those
  hours (the yield of starting it and finishing it); *Next 2 hours* — the same over its next files until 2 hours are
  reached (the last file in whole). A title under 30 minutes in all is listed after the rest, by its own figure.
- Only files the plan holds count (words and hours alike): a file not analysed yet has no words to count.

Worked out on its own worker (`Density`), never inside Generate: per plan or mark (the numbers' stamp) one walk of each
title's unwatched files; per view (a move, a Done) the titles are regrouped and each one's count looked up by its
files; per paint or hover nothing (`Pick` carries its figures). Qt-free (`tests/test_import_guard.py`).
"""
import os
import threading
from collections import namedtuple

from app import word_selection
from app.services import window_idle
from app.services.automation import Worker

WINDOW_H = 2.0                  # *Next 2 hours*
SHORT_H = 0.5                   # under 30 minutes in all: listed after the rest (a 3-minute clip reads as noise)
SHOWN = 20                      # the sheet's first rows; *Show all* the rest
VIEWS = ("whole", "next")

Title = namedtuple("Title", "work_id title tier item_ids row goal")
#   one title of Current, Soon or Goal with a file not watched yet: `item_ids` those files in its order, `tier` the
#   tier of the first ("now" · "soon" · "goal"); `row` the Current / Soon row that file is on (↑ = its ⋯ *Up next*),
#   else `goal` its Goal tile's work (↑ = Goal's sheet's *Move to the top*)
Pick = namedtuple("Pick", "work_id title tier n hours rate files short row goal")
#   a title's figures in one view: `n` new words over `hours` (its `files` files), `rate` n / hours; `short` under 30
#   minutes in all
Ranked = namedtuple("Ranked", "whole next")      # each a tuple of Picks: best first, the short ones after


def titles_of(view):
    """The view's titles with a file not watched yet, in the list's order — Current and Soon's rows (a group's row:
    each file under its own show), then Goal's tiles — each one's unwatched files in its order. hato's mix (it never
    finishes) is left out, as Finished is."""
    found, order = {}, []
    for row in getattr(view, "rows", None) or ():
        if getattr(row, "source", None) == "hato":
            continue
        for e in getattr(row, "episodes", None) or ():
            if e.watched:
                continue
            work_id = getattr(e, "work_id", None) or row.work_id
            t = found.get(work_id)
            if t is None:
                title = (getattr(e, "show", None) or row.title) if getattr(row, "group", None) else row.title
                t = found[work_id] = Title(work_id, title, row.tier, [], row, None)
                order.append(work_id)
            t.item_ids.append(e.id)
    goal = getattr(view, "goal", None)
    for w in getattr(goal, "works", None) or ():
        if getattr(w, "source", None) == "hato":
            continue
        t = found.get(w.work_id)
        if t is None:
            t = found[w.work_id] = Title(w.work_id, w.title, "goal", [], None, w)
            order.append(w.work_id)
        t.item_ids.extend(w.item_ids)
    return [found[k] for k in order if found[k].item_ids]


def ranked(titles, counted, hours):
    """Both views' Picks, ranked. `counted`: per title [(item id, n new first met in it)] for its files the plan holds,
    in its order; `hours`: {item id: that file's hours}. A title with no file counted is left out."""
    whole, nxt = [], []
    for t, files in zip(titles, counted):
        if not files:
            continue
        hs = [hours.get(i, 0.0) for i, _n in files]
        total = sum(hs)
        if total <= 0:
            continue
        short = total < SHORT_H
        n_all = sum(n for _i, n in files)
        whole.append(Pick(t.work_id, t.title, t.tier, n_all, total, n_all / total, len(files), short, t.row, t.goal))
        h = n = k = 0
        for (_i, c), fh in zip(files, hs):
            h, n, k = h + fh, n + c, k + 1
            if h >= WINDOW_H:
                break
        nxt.append(Pick(t.work_id, t.title, t.tier, n, h, n / h if h > 0 else 0.0, k, short, t.row, t.goal))

    def key(p):
        return p.short, -p.rate, -p.n, p.title or ""
    return Ranked(tuple(sorted(whole, key=key)), tuple(sorted(nxt, key=key)))


def selection(settings):
    """(*Episode length when a file has no times*, *Reading speed*) as the level's readout reads them."""
    sel = ((settings or {}).get("logic") or {}).get("selection") or {}
    return (sel.get("minutes_per_file", word_selection.MINUTES_PER_FILE),
            sel.get("chars_per_minute", word_selection.DEFAULT_CHARS_PER_MINUTE))


class Density:
    """The sheet's provider (one per window and language, while *Word list* is chosen), on its own worker. `numbers`:
    the window's `moves.Numbers`; `settings`: () -> the settings dict; `open_store`: () -> a token store reader
    (default: `token_index.open_reader`)."""

    def __init__(self, numbers, language="ja", settings=None, open_store=None):
        self.numbers, self.language = numbers, language
        self._settings = settings or dict
        self._open_store = open_store
        self._lock = threading.Lock()
        self._asked = None                       # (view, done): the newest ask; an older one is never worked out
        self._stamp = None                       # the numbers' stamp the kept counts and lengths are for
        self._counts = {}                        # tuple(item ids) -> [(item id, plan path, n new)]: a title's, this stamp
        self._hours = {}                         # item id -> its hours, this plan and these speeds
        self._speeds = None                      # (minutes a file with no times, reading speed) the hours are for
        self._store = None
        self._closed = False
        self.latest = None                       # the last Ranked worked out (None: no *N new* to count from)
        self.walks = 0                           # titles walked (tests: a move walks none)
        self.reads = 0                           # length statements (tests)
        self.worker = Worker(f"window-density-{language}", tier=window_idle.T1)

    def ask(self, view, done):
        """(Any thread.) The view's ranking -> `done(Ranked or None)` on the worker; asks that pile up are answered
        once, with the newest view."""
        with self._lock:
            first = self._asked is None
            self._asked = (view, done)
        if first:
            self.worker.put(self._run)

    def _run(self):
        with self._lock:
            asked, self._asked = self._asked, None
        if asked is None or self._closed:
            return
        view, done = asked
        try:
            out = self.work(view)
        except Exception:
            out = self.latest                    # (a store or plan read that failed: the last figures stay, never a
            #                                      "Generate first" over a plan that is there)
        if self._closed:
            return                               # (closed meanwhile: a language left or the link gone — never shown)
        self.latest = out
        done(out)

    def work(self, view):
        """(The worker.) The ranking for `view`; None while the rows show no *N new*."""
        titles = titles_of(view)
        wanted = list(dict.fromkeys(tuple(t.item_ids) for t in titles))
        for _try in range(3):                    # a Generate or a mark in the middle of a walk: walked again, twice at most
            got = self.numbers.held_new([])
            if got is None:
                return None
            stamp, data_dir, _ = got
            self._restamp(stamp)
            missing = [ids for ids in wanted if ids not in self._counts]
            if not missing:
                break
            got = self.numbers.held_new([list(ids) for ids in missing])
            if got is None:
                return None
            if got[0] != self._stamp:            # what was kept is another stamp's: walk again under the new one
                continue
            data_dir = got[1]
            for ids, files in zip(missing, got[2]):
                self._counts[ids] = files
            self.walks += len(missing)
            break
        else:
            return None
        if len(self._counts) > len(wanted):      # a title watched on: its old files' count goes
            self._counts = {ids: self._counts[ids] for ids in wanted}
        minutes, speed = selection(self._settings())
        if (minutes, speed) != self._speeds:         # the hours follow *Reading speed* / *Episode length*
            self._speeds, self._hours = (minutes, speed), {}
        hours = self._hours
        asked = {i: rel for ids in wanted for i, rel, _n in self._counts[ids] if i not in hours}
        if asked:
            lengths = self._lengths(data_dir, asked)
            if lengths is None:                  # no store, or its read failed: counted as files with no times this
                hours = dict(hours)              # once, never kept (asked again at the next view)
                lengths = {}
            for i in asked:
                hours[i] = word_selection.file_hours(lengths.get(i), minutes, speed)
        counted = [[(i, n) for i, _rel, n in self._counts[tuple(t.item_ids)]] for t in titles]
        return ranked(titles, counted, hours)

    def _restamp(self, stamp):
        """Another stamp: every count may differ (a mark, a Generate); the hours only with another plan (a file's length
        is its own, whatever is marked)."""
        if stamp == self._stamp:
            return
        if self._stamp is None or stamp[1] != self._stamp[1]:
            self._hours = {}
        self._stamp, self._counts = stamp, {}

    def _lengths(self, data_dir, rels):
        """{item id: (seconds, spoken, chars)} for `rels` ({item id: plan path}), one statement (a file the store holds
        no length for left out: counted as a file with no times)
        -> None when there is no store to read, or its read failed (busy, closed): nothing kept from it."""
        store = self._token_store()
        if store is None or not data_dir:
            return None
        full = {i: os.path.join(data_dir, *rel.split("/")) for i, rel in rels.items()}
        self.reads += 1
        try:
            got = store.lengths_by_path(full.values())
        except Exception:
            return None
        return {i: got[p] for i, p in full.items() if p in got}

    def _token_store(self):
        if self._closed:
            return None
        if self._store is None:
            try:
                if self._open_store is not None:
                    self._store = self._open_store()
                else:
                    from app import token_index
                    self._store = token_index.open_reader(self.language)
            except Exception:
                self._store = None
        return self._store

    def idle(self, timeout=None):
        return self.worker.idle(timeout)

    def close(self):
        """The store reader closed on the worker that opened it (SQLite's thread rule), then the worker."""
        self._closed = True

        def shut():
            store, self._store = self._store, None
            if store is not None:
                try:
                    store.close()
                except Exception:
                    pass
        self.worker.put(shut)
        self.worker.close()
