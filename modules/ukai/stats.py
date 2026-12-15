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
  An item out of the learning order (New arrivals, Finished) is fresh with no *N new* (`why` says so): no Generate
  gives it one; one the plan counted before it moved out keeps the plan's % (the table's, as the window).
- Cards only for the tiers whose rows show them (Current, Finished: `library_reader`'s count).

**The item by its video, one lookup:** Netflix's and Disney+'s by their pairing record (`Store.paired_item`,
`netflix:<id>`: one primary-key read); YouTube's by the file name's `[<id>]` the downloader writes
(`path_utils._YOUTUBE_ID_RE`: one SQL match on the items' paths, no file read). Only the library open in the window
is asked. Nothing is tokenized or generated on the request; nothing here contacts anything.

**A video in Removed** (UKAI-YT-AUTO-3; Sonic, 2026-12-15: he may want to recheck its figures): its line still comes,
`in_library` false with `removed` true, read the same way from the item it was (`removed_of`: the trash row of a Remove
not put back, whose file can still come back). Its figures are the numbers' while they still hold that item (until the
next Generate drops it), else a dash.
"""
import json
import os
from types import SimpleNamespace

SITES = ("netflix", "disneyplus", "youtube")
SHOWN = 10                      # words a list in the ? shows; the rest is "+N more" (Ukai's)
NOT_COUNTED = "not counted: Generate first"
OUT_OF_ORDER = "not in the learning order"      # (New arrivals, Finished: no Generate gives it an *N new*)
CARD_TIERS = ("now", "soon", "graduated")       # the rows that show cards (`library_reader`'s card count: Current,
                                                # Finished)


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
    """The open library's Removed entry for `site`'s video `video`, or None: the newest trash row not put back whose item
    was that video — its pairing record `<site>:<video>` in the row's kept state (`Store.remove` keeps an item's records
    there), a YouTube one also by its file's `[<id>]` (as `item_of`) — taken out by a Remove (his own, or the short
    watch's: the state's `why` none), with nothing at its place again and its file still in the data folder's trash (the
    30-day purge not passed): `Store.removed`'s own rules, so Put back can bring it. A video whose file was purged is in
    no Removed: it comes in again as any new one. -> {"trash_id", "item", "tier", "rel", "title"}."""
    from app import library_store, path_utils
    key = f"{site}:{video}"
    glob = f"*[[]{video}]*" if site == "youtube" and len(video) == 11 else None
    with store._reading():
        rows = store.conn.execute("SELECT id, item_id, tier, rel_path, trashed_path, item_state FROM trash "
                                  "WHERE restored_at IS NULL AND (instr(item_state, ?) > 0 OR rel_path GLOB ?) "
                                  "ORDER BY id DESC", (json.dumps(key), glob or "")).fetchall()
        for trash_id, item, tier, rel, trashed, raw in rows:
            try:
                state = json.loads(raw)
            except ValueError:
                continue
            if not isinstance(state, dict) or state.get("why") not in (None, "remove"):
                continue                            # (a folder skipped, a book's part given up, an add undone)
            ours = any(isinstance(p, list) and p and p[0] == key for p in state.get("pairings") or ())
            if not ours and glob:
                found = path_utils._YOUTUBE_ID_RE.search(os.path.splitext(rel.rsplit("/", 1)[-1])[0])
                ours = bool(found) and found.group(1) == video
            if not ours or not trashed or store.conn.execute("SELECT 1 FROM items WHERE rel_key = ?",
                                                             (library_store.path_key(rel),)).fetchone():
                continue
            if not os.path.isfile(os.path.join(store.data_dir, *trashed.split("/"))):
                continue
            cols = state.get("columns") if isinstance(state.get("columns"), dict) else {}
            return {"trash_id": trash_id, "item": item, "tier": tier, "rel": rel,
                    "title": cols.get("title") or rel.rsplit("/", 1)[-1]}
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


def _capped(words):
    return list(words[:SHOWN]), max(0, len(words) - SHOWN)


def stats(writer, site, video, settings=None):
    """The route's answer for `site`'s video `video` in the library open now. `writer`: the window's writer (its
    `opener`, `language`, `numbers`); `settings`: the window's settings (`known_score`). Not in the library:
    {"in_library": False, "language"}; in it: `pct` (rounded; None with no figure) and its `band` (`view_rows`'
    tone: ok · warn · plain), `score` (words or sentences), `new` (None while not fresh, or out of the order) with
    `new_words` / `new_more`, `young_words` / `young_more`, `cards`, `fresh` and `why` (None when fresh and in the
    order). In Removed (`removed_of`): the same figures of the item it was, `in_library` False and `removed` True."""
    from app.services import view_rows
    language = writer.language
    store = writer.opener.handle()
    try:
        if store is None:
            return None
        item = item_of(store, site, video)
        gone = removed_of(store, site, video) if item is None else None
        if item is None and gone is None:
            return {"in_library": False, "language": language}
        if gone is None:
            with store._reading():
                row = store.item(item)
        else:
            item, row = gone["item"], {"tier": gone["tier"], "rel_path": gone["rel"]}
        cards = len(store.cards_of([item]).get(item) or ()) if (row or {}).get("tier") in CARD_TIERS else 0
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
    known, counted = (got or (0, 0))[:2]
    ks = got[3] if got is not None and len(got) > 3 else None
    score = "sentences" if (settings or {}).get("known_score") == "sentences" else "words"
    pct, band = view_rows.shown(SimpleNamespace(pct=view_rows.pct_of(known, counted), ks=ks), score)
    rel = (row or {}).get("entry", {}).get("physical_path") or (row or {}).get("rel_path") or ""
    data_dir = getattr(writer.opener, "data_dir", None)
    counts = _counts(language, os.path.join(data_dir, *rel.split("/"))) if data_dir and rel else {}
    answer = None
    if not stale:
        answer = numbers.words([item])
        if answer is None or answer.kept:   # (a plan read in between that can't be followed)
            stale, why, answer = True, numbers.why() or "not read yet", None
    new, n_new = [], None
    if answer is not None and placed:
        uses = {w: -counts.get(w.word, 0) for w in answer.new}          # (sorted is stable: the list's order next)
        new = [w.label for w in sorted(answer.new, key=uses.__getitem__)]
        n_new = len(new)                    # (the same read as the words: `len(new)` is the row's *N new*)
    new_words, new_more = _capped(new)
    young_words, young_more = _capped(_young(language, counts, answer))
    out = {"in_library": gone is None, "language": language, "pct": None if pct is None else round(pct),
           "band": band, "score": score, "new": n_new, "new_words": new_words, "new_more": new_more,
           "young_words": young_words, "young_more": young_more, "cards": cards, "fresh": not stale,
           "why": why if stale else (None if placed else OUT_OF_ORDER)}
    if gone is not None:
        out["removed"] = True
    return out
