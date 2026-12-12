"""Connect's backlog and its shelf (P2.4 Part B rows 2.4.10–2.4.12; Sonic, 2026-10-07 *restart, the backlog's size*,
*Windows' change reports; Connect's card rules*, *the shelf*, *the swap-in*; 2026-10-08 *P2.4's six*, *the big gap*).

- **The cap** (`connect_backlog_cap`, default 300, "keep up to N Surasura cards waiting"), **one per language** (✅
  SD4 changed, charter D31: a number is each language's, `{lang: n}` each its own): *waiting* = **every new, unsuspended
  note in the decks you chose plus Connect's own** (laptop round 7 #41, Sonic's B3-2 A, 2026-10-22: one count, the
  bottom bar's; `runner.Steps.waiting_count` over `anki_sync.backlog_query`) — before, Connect's own notes alone. Connect tops up:
  it mines while fewer than N wait, checked before a job's first batch (never mid-episode), and waits (*Your N cards are waiting*) at the cap; as
  you study, the next look tops up. A whole episode at a time: one batch can take it over N by its own words. The
  learner's own cards count toward N but are never touched (they don't carry Connect's tag).
- **The shelf** (in 2.x too, ✅ P2.4-1): at the cap, once a run, Connect's waiting cards are ranked by Junban's order
  (the list's: a word's place on it, a word no longer listed behind every listed one) against the words the next batch
  needs. Only on **a big gap** — at least a quarter of the cap (75 at 300, ✅ P2.4-2) of the waiting
  cards rank behind every word the batch needs — the lowest go to the shelf (suspended, tagged `surasura::shelf`),
  as many as make room for the batch, never more than rank behind it. **A pinned show's cards never** (✅ N7: "if
  they are pinned then they are at the front"). Nothing else moves a card on its own; nothing is ever deleted here.
  **Not at the cap any more** (Kyou-SH, a tester's 236 cards suspended with *Suspend them* off; Sonic 2026-11-20:
  ranking and suspending are Junban's, Connect only makes cards): the runner no longer asks the shelf, and Connect
  waits at the cap; the cap counts only the cards still on your list (`runner.Steps.waiting_count`). The cards
  already on the shelf stay, said in *Needs you* (`app/services/needs.py`'s `SHELVED`: *Put back* · *Leave them*).
  Lean 2 took the shelving itself out (`plan`, `shelve`, `shelve_item`): what remains reads and undoes it.
- **The swap-in** (✅ P2.4-5 ⭐): a shelved word one of the top 20 needs again comes back from the shelf (un-suspended,
  its tag taken off), never made again. Its card's line still from the journey (its show not finished or removed) →
  only that; from a finished or dropped show → also marked for 3.1's rewrite (Swap, P6.1), with the journey item that
  holds the word now (the ledger's `rewrites`). No media is removed here.
- **A shelved card you un-suspended in Anki** → its shelf tag taken off; it counts as waiting again.
- **The restore point**: every shelving is recorded in Connect's ledger (`shelf`, its run id) before Anki is
  written (adversary B #12); `restore(run)` puts every card of a run back (un-suspended, tag off) — the cards still
  suspended by the shelf only. P2.5 shows the restore points (`status`) and puts one back (`undo.restore_shelf`,
  `surasura-cli undo --shelf RUN`). Each row records who took its card off the shelf (`back_by`, ✅ P2.5-2): you (put
  back, or un-suspended in Anki) → never shelved again; the swap-in → it may be shelved again later.
- **The tag is the note's**: taking a card off the shelf (the swap-in, a restore, a card you un-suspended) leaves
  the tag on a note whose other card is still shelved (review B #10, adversary B #13).

Every write holds Anki's write lock (`anki-writer`, Junban's writer) and asks `guiReviewActive` first (K88). Pure apart
from the `Anki` adapter it is handed (`AnkiConnectAnki` for the real one; tests hand a fake), the ledger and the
store's reads.
"""
import datetime
import json

SHELF_TAG = "surasura::shelf"
SHELVED_QUERY = f'"tag:{SHELF_TAG}"'

_SQL = (
    """CREATE TABLE IF NOT EXISTS shelf (
      card_id INTEGER NOT NULL,
      note_id INTEGER NOT NULL,
      language TEXT NOT NULL,
      item_id INTEGER,
      word TEXT,
      run TEXT NOT NULL,
      why TEXT NOT NULL,
      shelved_at TEXT NOT NULL,
      back_at TEXT,
      PRIMARY KEY (card_id, run))""",
    """CREATE TABLE IF NOT EXISTS rewrites (
      note_id INTEGER PRIMARY KEY,
      language TEXT NOT NULL,
      word TEXT,
      from_item INTEGER,
      to_item INTEGER,
      marked_at TEXT NOT NULL)""",
)


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# Who took a card off the shelf (P2.5, ✅ Sonic 2026-10-08 P2.5-2): you — put back (a restore point) or un-suspended in
# Anki — and it is never shelved again; Surasura — the swap-in, its word relevant again — and it may be shelved again
BACK_BY_YOU, BACK_IN_ANKI, BACK_BY_SURASURA = "you", "you-in-anki", "surasura"
YOURS = (BACK_BY_YOU, BACK_IN_ANKI)


# P2.5: who took a card off the shelf (`back_by`), and each note's `mod` just before the shelf's own tag write
# (shelving it: `mod_shelved`; bringing it back: `mod_back`): *Undo this batch* reads an edit you made before the
# shelf touched the note, which the shelf's write would otherwise hide (adversary P2.5 #1)
_ADDED = (("back_by", "TEXT"), ("mod_shelved", "REAL"), ("mod_back", "REAL"))


def ensure(ledger):
    for sql in _SQL:
        ledger.conn.execute(sql)
    have = {r[1] for r in ledger.conn.execute("PRAGMA table_info(shelf)")}
    for name, decl in _ADDED:
        if name not in have:
            ledger.conn.execute(f"ALTER TABLE shelf ADD COLUMN {name} {decl}")


def _mods(anki, note_ids):
    """{note id: mod} read just before a shelf write (under its writer); {} when Anki can't say — then *Undo this
    batch* keeps those notes: it never deletes a note whose edits it can't rule out."""
    reader = getattr(anki, "note_mods", None)
    if reader is None or not note_ids:
        return {}
    try:
        got = reader(sorted(set(note_ids))) or {}
    except Exception:
        return {}
    return {int(n): m for n, m in got.items() if isinstance(m, (int, float)) and not isinstance(m, bool)}


class Card:
    """One of Connect's cards in Anki: `card_id`, `note_id`, its `word` and `item_id` (the store's made words)."""

    __slots__ = ("card_id", "note_id", "word", "item_id")

    def __init__(self, card_id, note_id, word=None, item_id=None):
        self.card_id, self.note_id, self.word, self.item_id = card_id, note_id, word, item_id

    def __repr__(self):
        return f"Card({self.card_id}, {self.word})"


class AnkiConnectAnki:
    """The shelf's Anki: AnkiConnect (loopback), through Junban's own suspend and tag calls."""

    def __init__(self, url):
        self.url = url

    def find_cards(self, query):
        return self._ids("findCards", query)

    def find_notes(self, query):
        return self._ids("findNotes", query)

    def _ids(self, action, query):
        """A search's ids; an answer that isn't a list raises (never read as "none": every note would read as gone,
        review B #11)."""
        from app import anki_connect
        found = anki_connect.invoke(action, self.url, query=query)
        if not isinstance(found, list):
            raise anki_connect.AnkiError(f"{action} answered {type(found).__name__}, not a list", kind="protocol")
        return anki_connect._int_ids(found)

    def cards_info(self, ids):
        from app import anki_connect
        return anki_connect.cards_info(self.url, ids)

    def reviewing(self):
        from app import anki_connect
        return anki_connect.reviewing(self.url)

    def writer(self, verb):
        from app import anki_connect
        return anki_connect.writer(verb, wait=10.0)

    def unsuspend(self, card_ids):
        from modules.junban import ankiconnect
        _taken(ankiconnect.unsuspend(self.url, card_ids), "unsuspend")

    def remove_tag(self, note_ids, tag):
        from modules.junban import ankiconnect
        _taken(ankiconnect.remove_tags(self.url, note_ids, tag), "removeTags")

    def note_mods(self, note_ids):
        """{note id: its `mod`} (Anki's last change to the note, epoch seconds)."""
        from app import anki_connect
        return {int(n["noteId"]): n.get("mod") for n in anki_connect.notes_info(self.url, list(note_ids))
                if isinstance(n, dict) and n.get("noteId")}


def _taken(result, action):
    """Junban's write answers (done, failures), never raising: a write Anki didn't take raises here, so nothing is
    recorded as done (review B #8)."""
    from app import anki_connect
    failures = (result or ((), ()))[1]
    if failures:
        raise anki_connect.AnkiError(f"Anki didn't take {action} for {len(failures)}: {failures[0][1]}")


class Reviewing(Exception):
    """You started reviewing: nothing was written."""


def cards(anki, query, made):
    """[Card] for the cards `query` finds whose note Connect made (`made`: {note id: (item id, word)}): a card of a
    note it can't place (another library's, a note the store doesn't know) is never touched."""
    ids = anki.find_cards(query)
    if not ids:
        return []
    out = []
    for info in anki.cards_info(ids):
        note = info.get("note")
        if note in made:
            item_id, word = made[note]
            out.append(Card(info.get("cardId"), note, word, item_id))
    return out


def _untag(anki, cards_back):
    """The shelf tag taken off the notes of `cards_back` (cards just un-suspended), but a note with another card still
    suspended on the shelf keeps it (review B #10, adversary B #13)."""
    back = {c for c, _n in cards_back}
    still = set(anki.find_cards(f"{SHELVED_QUERY} is:suspended")) - back
    kept = {info.get("note") for info in anki.cards_info(sorted(still))} if still else set()
    notes = sorted({n for _c, n in cards_back} - kept)
    if notes:
        anki.remove_tag(notes, SHELF_TAG)


def bring_back(anki, ledger, language, back, finished_items=(), journey_item_of=None):
    """The swap-in: `back` (shelved cards) un-suspended and untagged; a card from a finished or dropped show
    (`finished_items`) also marked for 3.1's rewrite, with the journey item that holds its word now
    (`journey_item_of(word)`) -> {"back": n, "rewrite": [note ids]}."""
    if not back:
        return {"back": 0, "rewrite": []}
    with anki.writer("Connect's shelf"):
        if anki.reviewing():
            raise Reviewing()
        mods = _mods(anki, [c.note_id for c in back])
        anki.unsuspend([c.card_id for c in back])
        _untag(anki, [(c.card_id, c.note_id) for c in back])
    now, finished, rewrite = _now(), set(finished_items or ()), []
    with ledger.transaction():
        ensure(ledger)
        for c in back:
            ledger.conn.execute("UPDATE shelf SET back_at = ?, back_by = ?, mod_back = ? WHERE card_id = ? AND "
                                "back_at IS NULL", (now, BACK_BY_SURASURA, mods.get(c.note_id), c.card_id))
            if c.item_id in finished:
                to = journey_item_of(c.word) if journey_item_of else None
                ledger.conn.execute("INSERT OR REPLACE INTO rewrites (note_id, language, word, from_item, to_item, "
                                    "marked_at) VALUES (?, ?, ?, ?, ?, ?)",
                                    (c.note_id, language, c.word, c.item_id, to, now))
                rewrite.append(c.note_id)
    return {"back": len(back), "rewrite": rewrite}


def tidy(anki, ledger):
    """A shelved card you un-suspended in Anki: recorded as back by you (`back_by` you-in-anki: never shelved again,
    ✅ P2.5-2) and its shelf tag taken off (it counts as waiting again) -> how many notes lost the tag. The tag is the
    note's: a note with another card still on the shelf keeps it (review B #10), but its un-suspended card is recorded
    all the same. A card already recorded as back is not looked at again (S19: no writer taken for nothing)."""
    ensure(ledger)
    if not _not_recorded_back(ledger, anki.find_cards(f"{SHELVED_QUERY} -is:suspended")):
        return 0
    with anki.writer("Connect's shelf"):        # what it writes is read again under the writer (review B #25)
        ids = _not_recorded_back(ledger, anki.find_cards(f"{SHELVED_QUERY} -is:suspended"))
        if not ids:
            return 0
        still = set(anki.find_cards(f"{SHELVED_QUERY} is:suspended"))
        kept = {info.get("note") for info in anki.cards_info(sorted(still))} if still else set()
        note_of = {info.get("cardId"): info.get("note") for info in anki.cards_info(ids)}
        notes = sorted({n for n in note_of.values() if n is not None} - kept)
        mods = {}
        if notes:
            if anki.reviewing():
                raise Reviewing()
            mods = _mods(anki, notes)
            anki.remove_tag(notes, SHELF_TAG)
    now = _now()
    with ledger.transaction():
        ledger.conn.executemany("UPDATE shelf SET back_at = ?, back_by = ?, mod_back = ? WHERE card_id = ? AND "
                                "back_at IS NULL", [(now, BACK_IN_ANKI, mods.get(note_of.get(c)), c) for c in ids])
    return len(notes)


def _not_recorded_back(ledger, card_ids):
    """Of `card_ids` (shelved cards not suspended now), those the ledger doesn't hold as back yet: a row still on the
    shelf (a card shelved again after an earlier comeback included, adversary P2.5 #4), or a card it never
    recorded."""
    card_ids = list(card_ids or ())
    if not card_ids:
        return []
    back = set()                # cards whose every shelf row is closed (one shelved again has an open row)
    for at in range(0, len(card_ids), 500):
        part = card_ids[at:at + 500]
        back |= {r[0] for r in ledger.conn.execute(
            f"SELECT card_id FROM shelf WHERE card_id IN ({','.join('?' * len(part))}) GROUP BY card_id "
            "HAVING SUM(back_at IS NULL) = 0", part)}
    return [c for c in card_ids if c not in back]


def restore(anki, ledger, run):
    """The restore point put back by you: every card shelved in `run` still suspended by the shelf goes back -> how
    many; each of its rows records you (`back_by`: never shelved again, ✅ P2.5-2). Called by `undo.restore_shelf`
    (`surasura-cli undo --shelf RUN`; P3.1's window)."""
    ensure(ledger)
    rows = ledger.conn.execute("SELECT card_id, note_id FROM shelf WHERE run = ? AND back_at IS NULL",
                               (run,)).fetchall()
    if not rows:
        return 0
    with anki.writer("Connect's shelf (restore)"):
        still = set(anki.find_cards(f"{SHELVED_QUERY} is:suspended"))
        cards_back = [c for c, _n in rows if c in still]
        if anki.reviewing():                    # review B #9
            raise Reviewing()
        mods = {}
        if cards_back:
            mods = _mods(anki, [n for c, n in rows if c in still])
            anki.unsuspend(cards_back)
            _untag(anki, [(c, n) for c, n in rows if c in still])
    now = _now()
    with ledger.transaction():
        ledger.conn.executemany("UPDATE shelf SET back_at = ?, back_by = ?, mod_back = ? WHERE card_id = ? AND "
                                "run = ?", [(now, BACK_BY_YOU, mods.get(n), c, run) for c, n in rows])
    return len(cards_back)


def runs(ledger, language=None):
    """The shelf's restore points, newest first: [{run, cards, why, at, back}]."""
    ensure(ledger)
    sql = ("SELECT run, COUNT(*), MIN(why), MIN(shelved_at), SUM(back_at IS NOT NULL) FROM shelf"
           + (" WHERE language = ?" if language else "") + " GROUP BY run ORDER BY MIN(shelved_at) DESC")
    return [{"run": r, "cards": n, "why": why, "at": at, "back": back}
            for r, n, why, at, back in ledger.conn.execute(sql, (language,) if language else ())]


def made_notes(store):
    """{note id: (item id, word)} from the store's made words (N15): the notes Connect made, placed."""
    if not store.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'made_words'").fetchone():
        return {}
    out = {}
    for item_id, word, ids in store.conn.execute("SELECT item_id, word, note_ids FROM made_words"):
        try:
            for note in json.loads(ids):
                out[int(note)] = (item_id, word)
        except (ValueError, TypeError):
            continue
    return out


def pinned_items(store):
    return {r[0] for r in store.conn.execute("SELECT id FROM items WHERE pinned IS NOT NULL")}


def finished_items(store, made):
    """The items of `made` whose show is finished or gone (Graduated, or no longer in the library)."""
    items = {item for item, _w in made.values()}
    out = set()
    for item in items:
        row = store.conn.execute("SELECT tier FROM items WHERE id = ?", (item,)).fetchone()
        if row is None or row[0] == "graduated":
            out.add(item)
    return out


GONE_CHUNK = 500


def gone_notes(anki, ids, chunk=GONE_CHUNK):
    """Which of `ids` (note ids the store holds) are no longer in Anki (row 2.4.14): `findNotes "nid:…"` in chunks of
    500 — Anki answers the ids of notes still there. Raises AnkiConnect's error when Anki doesn't answer: nothing is
    then marked gone."""
    ids = sorted({int(i) for i in ids or ()})
    there = set()
    for at in range(0, len(ids), chunk):
        part = ids[at:at + chunk]
        there.update(int(n) for n in anki.find_notes("nid:" + ",".join(str(n) for n in part)))
    return [n for n in ids if n not in there]
