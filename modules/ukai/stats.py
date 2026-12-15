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
  An item the plan never counted has no %; one moved out of the order since (New arrivals, Finished) keeps the plan's
  % (the table's, as the window) and has no *N new*.

**The item by its video, one lookup:** Netflix's and Disney+'s by their pairing record (`Store.paired_item`,
`netflix:<id>`: one primary-key read); YouTube's by the file name's `[<id>]` the downloader writes
(`path_utils._YOUTUBE_ID_RE`: one SQL match on the items' paths, no file read). Only the library open in the window
is asked. Nothing is tokenized or generated on the request; nothing here contacts anything.
"""
import os
from types import SimpleNamespace

SITES = ("netflix", "disneyplus", "youtube")
SHOWN = 10                      # words a list in the ? shows; the rest is "+N more" (Ukai's)
NOT_COUNTED = "not counted: Generate first"


def item_of(store, site, video):
    """The open library's item for `site`'s video `video`, or None. Netflix / Disney+: its pairing record (one
    primary-key read); YouTube: the file whose name ends `[<id>]` (case kept: a YouTube id is case-sensitive)."""
    if site != "youtube":
        return store.paired_item(f"{site}:{video}")
    from app import path_utils
    if len(video) != 11:
        return None
    with store._reading():
        rows = store.conn.execute("SELECT id, rel_path FROM items WHERE rel_path GLOB ? ORDER BY id",
                                  (f"*[[]{video}]*",)).fetchall()
    for item, rel in rows:
        stem = os.path.splitext(rel.rsplit("/", 1)[-1])[0]
        found = path_utils._YOUTUBE_ID_RE.search(stem)
        if found and found.group(1) == video:
            return item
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


def _young(language, counts):
    """The episode's young words (cards still being learned), its most used first: the saved record's words matched
    by the word card's rule. [] with no record, or no word of it in the episode."""
    from app import anki_sync
    from app.services import title_words
    words = anki_sync.young_words(language)
    if not words or not counts:
        return []
    standing = {w: SimpleNamespace(leech=False, lapses=0, young=True, mature=False) for w, _interval in words}
    return [a.word for a in title_words.anki_part(standing, counts) or ()]


def _capped(words):
    return list(words[:SHOWN]), max(0, len(words) - SHOWN)


def stats(writer, site, video, settings=None):
    """The route's answer for `site`'s video `video` in the library open now. `writer`: the window's writer (its
    `opener`, `language`, `numbers`); `settings`: the window's settings (`known_score`). Not in the library:
    {"in_library": False, "language"}; in it: `pct` (rounded; None with no figure) and its `band` (`view_rows`'
    tone: ok · warn · plain), `score` (words or sentences), `new` (None while not fresh) with `new_words` /
    `new_more`, `young_words` / `young_more`, `cards`, `fresh` and `why` (None when fresh)."""
    from app.services import view_rows
    language = writer.language
    store = writer.opener.handle()
    try:
        if store is None:
            return None
        item = item_of(store, site, video)
        if item is None:
            return {"in_library": False, "language": language}
        with store._reading():
            row = store.item(item)
        cards = len(store.cards_of([item]).get(item) or ())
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
    if got is None or (not stale and got[2] is None):     # (no figure, or no place in the order: no *N new*)
        stale, why = True, why or NOT_COUNTED
    known, counted, n_new = (got or (0, 0, None))[:3]
    ks = got[3] if got is not None and len(got) > 3 else None
    score = "sentences" if (settings or {}).get("known_score") == "sentences" else "words"
    pct, band = view_rows.shown(SimpleNamespace(pct=view_rows.pct_of(known, counted), ks=ks), score)
    rel = (row or {}).get("entry", {}).get("physical_path") or (row or {}).get("rel_path") or ""
    data_dir = getattr(writer.opener, "data_dir", None)
    counts = _counts(language, os.path.join(data_dir, *rel.split("/"))) if data_dir and rel else {}
    new = []
    if not stale:
        answer = numbers.words([item])
        if answer is not None and not answer.kept:
            uses = {w: -counts.get(w.word, 0) for w in answer.new}      # (sorted is stable: the list's order next)
            new = [w.label for w in sorted(answer.new, key=uses.__getitem__)]
        else:
            stale, why = True, why or "not read yet"
    new_words, new_more = _capped(new)
    young_words, young_more = _capped(_young(language, counts))
    return {"in_library": True, "language": language, "pct": None if pct is None else round(pct), "band": band,
            "score": score, "new": None if stale else n_new, "new_words": new_words, "new_more": new_more,
            "young_words": young_words, "young_more": young_more, "cards": cards, "fresh": not stale,
            "why": why if stale else None}
