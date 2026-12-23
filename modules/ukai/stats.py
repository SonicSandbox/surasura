# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's episode line (UKAI-STATS; its CONTRACT.md v4, `GET /v1/stats/<site>/<id>`): the figures Surasura's own
rows show for the episode or video the browser's tab is on, for Ukai's popup line (`72% known · 48 new · 🃏 12 cards`,
its ? the words) and its toolbar badge.

**One source, never counted again here** (Generate is the backbone): every figure is one the window already shows,
read from the same object.
- *% known* and *N new*: the window's numbers provider (`moves.Numbers`, the writer's `numbers`): its table is what
  the rows paint (`view_rows._episode`); the % and its band by `view_rows.shown` for the learner's `known_score`
  (*Known sentences*, COMPREHENSION-1, when that is the score shown).
- The new words: Hover-W's (`Numbers.words`; `len(new)` is always the row's *N new*), the episode's most used first
  (the token store's per-file counts, `title_words.counts_of`; the list's order among equals).
- The young words: the saved young cards' record (`anki_sync.young_words`, written by the known-words sync: no Anki
  call), matched to the episode's words by the word card's rule (`title_words.anki_part`).
- Cards made: `Store.cards_of`, the count the row's ✓ *N cards in Anki* shows.
- **Fresh or not:** while the numbers can't follow the plan (none yet, stale, standing aside: `Numbers.why`) the
  window keeps the last *N new*, faded; here it is None, and no new words — Ukai shows a dash, never a stale count.
  An item out of the learning order (Finished) is fresh with no *N new* (`why` says so): no Generate gives it one;
  one the plan counted before it moved out keeps the plan's % (the table's, as the window).
- **In New arrivals** (UKAI-YT-AUTO-5: the video Ukai just added waits there): the % and *N new* are New arrivals' own
  estimate — the warm arrivals worker's answer for that file (`arrivals.estimate`: the file's plan line counted as a
  Generate would, % = known tokens ÷ counted tokens, *N new* at the top of Current), asked once by the window as the
  file shows in New arrivals and kept beside the tray's number (`ArrivalNumbers.figures`). Not asked again here, never
  at Surasura's start: a request reads what was kept. Until it comes the line says *counting* (`pending`), and while an
  automatic add's transcript still downloads, *transcript* — never a 0 %.
- Cards only for the tiers whose rows show them (Current, Finished: `library_reader`'s count).

**The item by its video, one lookup:** Netflix's and Disney+'s by their pairing record (`Store.paired_item`,
`netflix:<id>`: one primary-key read); YouTube's by the file name's `[<id>]` the downloader writes
(`path_utils._YOUTUBE_ID_RE`: one SQL match on the items' paths, no file read). Only the library open in the window
is asked. Nothing is tokenized or generated on the request; nothing here contacts anything.

**A video in Removed** (UKAI-YT-AUTO-3; Sonic, 2026-12-15: he may want to recheck its figures): its line still comes,
`in_library` false with `removed` true, read the same way from the item it was (`removed_of`: the trash row of a Remove
not put back, whose file can still come back — YouTube's by its file name, Netflix's and Disney+'s by their pairing
record, UKAI-YT-AUTO-5). Its figures are the numbers' (or New arrivals' estimate) while they still hold that item
(until the next Generate drops it), else a dash.
"""
import os
import re
import threading
from collections import OrderedDict
from types import SimpleNamespace

SITES = ("netflix", "disneyplus", "youtube")
_YOUTUBE = re.compile(r"[A-Za-z0-9_-]{11}")       # a YouTube video id (`removed_of`)
SHOWN = 10                      # words a list in the ? shows; the rest is "+N more" (Ukai's)
LISTED = 200                    # words the popup's *N new ›* lists, each with its reading (UKAI-POPUP); the rest a count
NOT_COUNTED = "not counted: Generate first"
OUT_OF_ORDER = "not in the learning order"      # (New arrivals, Finished: no Generate gives it an *N new*)
ARRIVALS = "arrivals"                           # New arrivals' tier: its *N new* is New arrivals' own estimate
COUNTING = "counting"                           # `pending`: in New arrivals, its estimate not come yet
TRANSCRIPT = "transcript"                       # `pending`: an automatic add's transcript still downloading
HELD = "held"                                   # `pending`: kept through YouTube's hold, in by itself after it
CARD_TIERS = ("now", "soon", "graduated")       # the rows that show cards (`library_reader`'s card count: Current,
                                                # Finished)
FINISHED = "graduated"                          # Finished's tier: its % New arrivals' worker's estimate (FRICTION-UKAI)
FINISHED_KEPT = 200                             # Finished items' estimates kept (this process), the oldest dropped
_ASKED = "asked"
_FINISHED = OrderedDict()                       # (language, file, mtime, numbers' version) -> figures, or _ASKED
_FINISHED_LOCK = threading.Lock()


def item_of(store, site, video):
    """The open library's item for `site`'s video `video`, or None. Netflix / Disney+: its pairing record (one
    primary-key read); YouTube: the file whose name ends `[<id>]` (case kept: a YouTube id is case-sensitive; one on
    disk before one missing)."""
    if site != "youtube":
        return store.paired_item(f"{site}:{video}")
    from app import path_utils
    if len(video) != 11:
        return None
    with store._reading():
        rows = store.conn.execute("SELECT id, rel_path FROM items WHERE rel_path GLOB ? "
                                  "ORDER BY availability != 'available', id",
                                  (f"*[[]{video}]*",)).fetchall()
    for item, rel in rows:
        stem = os.path.splitext(rel.rsplit("/", 1)[-1])[0]
        found = path_utils._YOUTUBE_ID_RE.search(stem)
        if found and found.group(1) == video:
            return item
    return None


def removed_of(store, site, video):
    """The open library's Removed entry for `site`'s video `video`, or None: the newest of his Removes not put back
    (`Store._removed_rows`, the Removed list's own rules: his Remove or the short watch's, its place not an item again)
    whose file was that video's, and whose file is still in the data folder's trash (the 30-day purge not passed), so
    Put back can bring it. YouTube's by the `[<id>]` the downloader writes in its name (as `item_of`; the read is
    narrowed to those rows by SQLite's GLOB on the trash rows' paths, never every removed item's state); Netflix's and
    Disney+'s by the pairing record the item carried when it went (`netflix:<id>`, as `item_of`'s `paired_item`: the
    trash row keeps it; UKAI-YT-AUTO-5). A video whose file was purged is in no Removed: it comes in again as any new
    one. -> {"trash_id", "item", "tier", "rel", "title"}."""
    from app import path_utils
    if site == "youtube":
        if not _YOUTUBE.fullmatch(video):
            return None
        rows = store._removed_rows(glob=f"*[[]{video}]*")
    elif site in SITES:
        rows = store._removed_rows(key=f"{site}:{video}")
    else:
        return None
    for trash_id, rel, trashed, _at, title, _work, _roots, _keys in rows:
        if site == "youtube":
            found = path_utils._YOUTUBE_ID_RE.search(os.path.splitext(rel.rsplit("/", 1)[-1])[0])
            if not found or found.group(1) != video:
                continue
        if not trashed or not os.path.isfile(os.path.join(store.data_dir, *trashed.split("/"))):
            continue
        with store._reading():
            got = store.conn.execute("SELECT item_id, tier FROM trash WHERE id = ?", (trash_id,)).fetchone()
        if got is not None:
            return {"trash_id": trash_id, "item": got[0], "tier": got[1], "rel": rel, "title": title}
    return None


def _counts(language, path):
    """{lemma: uses} of the item's file from the token store (the word card's read), or {} when it isn't there."""
    from app import token_index
    from app.services import title_words
    try:
        store = token_index.open_reader(language)
    except Exception:
        return {}
    if store is None:
        return {}
    try:
        return title_words.counts_of(store, [path])
    finally:
        try:
            store.close()
        except Exception:
            pass


def _young(language, counts, answer=None):
    """The episode's young words (cards still being learned), its most used first: the saved record's words matched
    by the word card's rule (a lemma, or the list's spelling of one of `answer`'s words, exactly). [] with no record,
    or no word of it in the episode."""
    from app import anki_sync
    from app.services import title_words
    words = anki_sync.young_words(language)
    if not words or not counts:
        return []
    standing = {w: SimpleNamespace(leech=False, lapses=0, young=True, mature=False) for w, _interval in words}
    return [a.word for a in title_words.anki_part(standing, counts, answer) or ()]


def tier_of(writer, item):
    """The tier `item` is in now (the store's own, as the row's: now · soon · goal · graduated · arrivals), or None
    (no library, no such item, the store busy). One read on this thread's handle, closed after."""
    try:
        store = writer.opener.handle() if writer is not None and item is not None else None
    except Exception:
        return None
    if store is None:
        return None
    try:
        with store._reading():
            row = store.item(item)
        return (row or {}).get("tier") or None
    except Exception:
        return None
    finally:
        writer.opener.close()


def _finished(client, language, path, version):
    """FRICTION-UKAI W1 (Sonic: "even if i finished it i want to see how it stacks"): a Finished item's own % — Generate
    never counts Finished (`analyzer`, change 33), so its figure is New arrivals' worker's estimate of its file, as
    the score's and ▶'s (one source). Asked once a file, a change and a numbers' version (the plan, the known words),
    kept beside (`_FINISHED`); the answer comes on the worker's thread. -> (figures (known, counted, None, ks) or None,
    whether it is still being counted)."""
    try:
        stamp = os.stat(path).st_mtime_ns
    except OSError:
        return None, False
    key = (language, os.path.normcase(path), stamp, version)
    with _FINISHED_LOCK:
        got = _FINISHED.get(key)
        if got is not None:
            return (None, True) if got is _ASKED else (got, False)
        _FINISHED[key] = _ASKED
        while len(_FINISHED) > FINISHED_KEPT:
            _FINISHED.popitem(last=False)

    def told(answer):
        answer = answer if isinstance(answer, dict) else {}
        known, counted = answer.get("known"), answer.get("counted")
        value = (known, counted, None, answer.get("ks")) if isinstance(known, int) and isinstance(counted, int) \
            else (0, 0, None, None)             # (its answer failed: no figure, never asked again for this file)
        with _FINISHED_LOCK:
            if key in _FINISHED:
                _FINISHED[key] = value
    try:
        client.estimate(path, (), callback=told, pressed=True)
    except Exception:
        with _FINISHED_LOCK:
            _FINISHED.pop(key, None)
        return None, False
    return None, True


def _added(store, item):
    """The item's 'added' snapshot (`Store.growth_of`: the % hover's growth line), or None. Inside the caller's read."""
    try:
        return (store.growth_of([item], kinds=("added",)).get(item) or {}).get("added")
    except Exception:
        return None


def _since(snap, pct):
    """ANTICIPATE (e): the % when it came in (its 'added' snapshot, `_added`), beside today's `pct` -> {"pct", "day"}
    when it moved, else None."""
    from app.services import view_rows
    if pct is None or not snap or not snap.get("counted"):
        return None
    then = round(view_rows.pct_of(snap["known"], snap["counted"]))
    day = view_rows.day_label(snap.get("at"))
    return {"pct": then, "day": day} if day and then != pct else None


def _capped(words):
    return list(words[:SHOWN]), max(0, len(words) - SHOWN)


def _listed(pairs):
    """UKAI-POPUP: the popup's list — [[word, reading], …] of `pairs` (the same words as `new_words`, in its order),
    LISTED at most, and the rest's count. The reading is the plan's key (Japanese katakana; Chinese "")."""
    return [[w, r or ""] for w, r in pairs[:LISTED]], max(0, len(pairs) - LISTED)


def stats(writer, site, video, settings=None, arrivals=None, running=None, client=None, kept=None):
    """The route's answer for `site`'s video `video` in the library open now. `writer`: the window's writer (its
    `opener`, `language`, `numbers`); `settings`: the window's settings (`known_score`). Not in the library:
    {"in_library": False, "language"}; in it: `pct` (rounded; None with no figure) and its `band` (`view_rows`'
    tone: ok · warn · plain), `score` (words or sentences), `new` (None while not fresh, or out of the order) with
    `new_words` / `new_more`, `new_list` / `new_list_more` (the popup's list: every word with its reading, UKAI-POPUP),
    `young_words` / `young_more`, `cards`, `fresh` and `why` (None when fresh and in the order). In Removed (`removed_of`): the same figures of the item it was, `in_library` False and `removed` True.

    **In New arrivals** (UKAI-YT-AUTO-5: a video Ukai just added waits there): `arrivals(item_id)` -> New arrivals'
    own estimate (`ArrivalNumbers.figures`: the warm worker's answer for the file, asked once as it landed, kept with
    the *N new* the tray shows), or None while it hasn't come. Its % and *N new* are that estimate's (the *N new* at the
    top of Current, `arrival` True; its words aren't listed: no order holds them yet); while it hasn't come, `pending`
    "counting" and no figure but one the plan counted before it moved out; an estimate that failed: no figure and no
    `pending` (the tray's dash). Nothing is counted here, and nothing moves it out of New arrivals. `running(video)`
    (YouTube, the links running: `LinkRuns.running` — an automatic add's, or his own Send's): a video not in yet whose
    transcript still downloads is `in_library` with `pending` "transcript" and no figure; `kept(video)` (the links
    kept through YouTube's hold, `held.Held.kept`): one waiting for the hold's end, `pending` "held".

    FRICTION-UKAI: `tier` (the row's: now · soon · goal · graduated · arrivals; Ukai names it); a Finished item the
    numbers hold no figure for: New arrivals' worker's estimate of its own file (`client`, `_finished`; `pending`
    "counting" until it comes); `since` {"pct", "day"}: its % when it came in (`_since`), when it moved."""
    from app.services import view_rows
    language = writer.language
    store = writer.opener.handle()
    try:
        if store is None:
            return None
        item = item_of(store, site, video)
        gone = removed_of(store, site, video) if item is None else None
        if item is None and gone is None:
            waiting = TRANSCRIPT if running is not None and running(video) else \
                HELD if kept is not None and kept(video) else None
            if waiting is not None:
                return {"in_library": True, "language": language, "pct": None, "band": "plain", "score": _score(
                    settings), "new": None, "new_words": [], "new_more": 0, "new_list": [], "new_list_more": 0,
                    "young_words": [], "young_more": 0,
                    "cards": 0, "fresh": True, "why": None, "pending": waiting}
            return {"in_library": False, "language": language}
        if gone is None:
            with store._reading():
                row = store.item(item)
        else:
            item, row = gone["item"], {"tier": gone["tier"], "rel_path": gone["rel"]}
        cards = len(store.cards_of([item]).get(item) or ()) if (row or {}).get("tier") in CARD_TIERS else 0
        snap = _added(store, item) if gone is None else None
    finally:
        writer.opener.close()               # (this thread's handle: never kept between requests)
    numbers = getattr(writer, "numbers", None)
    if numbers is not None:
        _version, table = numbers()
        why = numbers.why()
    else:
        table, why = {}, "not read yet"
    got = table.get(item)
    stale = why is not None or getattr(table, "kept", False)
    placed = got is not None and got[2] is not None
    answer = None
    if not stale:
        answer = numbers.words([item])
        if answer is None or answer.kept:   # (a plan read in between that can't be followed)
            stale, why, answer = True, numbers.why() or "not read yet", None
    arrival = pending = None
    tier = (row or {}).get("tier")
    rel = (row or {}).get("entry", {}).get("physical_path") or (row or {}).get("rel_path") or ""
    data_dir = getattr(writer.opener, "data_dir", None)
    path = os.path.join(data_dir, *rel.split("/")) if data_dir and rel else None
    if tier == FINISHED and (got is None or not got[1]) and client is not None and path and gone is None:
        fig, counting = _finished(client, language, path, _version if numbers is not None else None)
        if fig is not None:
            got = fig
        elif counting:
            pending = COUNTING
    if tier == ARRIVALS and arrivals is not None:       # (W2: New arrivals' estimate needs no fresh plan)
        arrival = arrivals(item)            # (New arrivals' own estimate: its % and its *N new*, or None yet)
        if arrival is not None:
            got = arrival
        elif gone is None:                  # (a removed one is asked no more: no figure coming)
            pending = COUNTING
    known, counted = (got or (0, 0))[:2]
    ks = got[3] if got is not None and len(got) > 3 else None
    score = _score(settings)
    pct, band = view_rows.shown(SimpleNamespace(pct=view_rows.pct_of(known, counted), ks=ks), score)
    counts = _counts(language, path) if path else {}
    pairs, n_new = [], None
    if arrival is not None:
        n_new = None if stale else arrival[2]   # (the tray's figure: its words wait for its place in the order; a
        #                                         plan the numbers can't follow: its % alone, W2)
    elif answer is not None and placed:
        uses = {w: -counts.get(w.word, 0) for w in answer.new}          # (sorted is stable: the list's order next)
        pairs = [(w.label, w.reading) for w in sorted(answer.new, key=uses.__getitem__)]
        n_new = len(pairs)                  # (the same read as the words: `len(new)` is the row's *N new*)
    new_words, new_more = _capped([w for w, _r in pairs])
    new_list, new_list_more = _listed(pairs)
    young_words, young_more = _capped(_young(language, counts, answer))
    out = {"in_library": gone is None, "language": language, "pct": None if pct is None else round(pct),
           "band": band, "score": score, "new": n_new, "new_words": new_words, "new_more": new_more,
           "new_list": new_list, "new_list_more": new_list_more, "young_words": young_words, "young_more": young_more, "cards": cards, "fresh": not stale,
           "why": why if stale else (None if placed else OUT_OF_ORDER)}
    if tier:
        out["tier"] = tier
    since = _since(snap, out["pct"])
    if since is not None:
        out["since"] = since
    if gone is not None:
        out["removed"] = True
    if arrival is not None and arrival[2] is not None:
        out["arrival"] = True               # (its estimate failed: no figure, as the tray's dash)
    if pending is not None:
        out["pending"] = pending
    return out


def _score(settings):
    return "sentences" if (settings or {}).get("known_score") == "sentences" else "words"
