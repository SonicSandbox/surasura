"""Swap, the simple version (Kantan-SL, 3.0.18; ROLES.md's *Swap*: gives a card a better sentence — simple: a new card;
the full Swap, 3.1 #385, rewrites the old card in place from the same record). The review loop's ⇄ (a Green
flag, WL-46b) queues the word (Kyou-LR's `swap_queue`); Swap makes it a NEW card from another line, through Connect's
own maker — a job of kind `swap` (`ledger.SWAP`) that picks, cuts, fills and orders as every Connect card does, and so
waits as every one does (never while you review, the cap, Anki closed): there is no second path into Anki — **but
one, named** (AM-FIX, the lead's ruling 1, 2026-11-23): when the old card is of the note type Connect's cards are
made in, Anki Miner's `mine` refuses the new card as the old card's duplicate (its check before adding: 3.13 and 3.5.0
alike), so that card is added here, beside the old one (`add_new_card`: the old card's word side, `render`'s sentence side for the
new line, AnkiConnect `addNote` with the duplicate allowed) — through Connect's own AnkiConnect writer
(`app/anki_connect.py`, the field writer's lock), never a transport of its own, and in the same job, so it waits as
any card does. An Anki Miner without `render` (older than 3.11) can't make that card: the swap waits on *Needs you*'s
*Update Anki Miner to swap this card's sentence* (`UPDATE_TO_SWAP`), which leads to Connect's update offer.

- **The one maker** (`make_card`): "a new card for this word from another line" — the swap queue's entries and Kyou-DW's
  *Bad card* both call it. It records the ask (Connect's ledger, table `swaps`) and wakes Connect; Connect's next look
  (`look`) turns it into a job. Never for a word now Ignored, nor Known except a ⇄ in *Same card, new sentence*
  (`word_state`, `swaps_known`: the entry dropped, with why).
- **The line** (`choose_line`): the line the learner picked (`line_id`), else **only the one picker's** (Kantan-SD's
  `sentences.choose`, over Generate's list: Swap ranks and searches nothing itself) whose episode Connect can cut —
  **never a line the old card holds** (the picker's `sentences.same_line`, by its text: the old card's sentence from Connect's record, else
  from Anki), **nor one holding another new word** (SWAP-I1, Sonic 2027-01-01: as Connect's own cards, `LEFT_NOT_I1`;
  the line the learner picked is theirs, whatever it holds). No picker yet, or no such line: the ask waits, said once
  on *Needs you* (`WAITS`), and is looked at again when the library has changed (`RETRY_S`).
- **Made** (by the job's `mine`, or beside the old card — `add_new_card`, above): the swap queue's entry marked made
  with the new note (`swap_queue.made`: the pair old note → new note, the
  record the full Swap reads); the old card gains the tag `surasura::swapped` (`SWAP_TAG`) and keeps the learner's
  flag; its cards still in reviews (a green flag alone: SWAP-GREEN c) are suspended as the journey's ⇄ suspends its
  old card (`LOOP_TAKES_OLD`, `_take_old`: recorded first, `took`). Said on *Needs you*: *A new card for 「…」 ·
  Undo · OK*.
  **The journey's ⇄** (`BY_JOURNEY`) is the same ask from the page, so it is one out, one in too: once its new card is
  made (never at the press), Swap suspends the old card's cards still in reviews, as the learner would have, through
  the shelf's writer (`JOURNEY_TAKES_OLD`, `_take_old`: the cards it took recorded first, `took`), and never flags them.
- **The cap:** the swap's job carries its time as an ask (`asked_at`): never held by the cap, the learner's move is the
  yes — the old card left the count when it was suspended, the new one counts as any Connect card (one out, one in).
  Tidy never takes it by itself: you asked for it (`new_cards`, read by `tidy.asked_for`); only its Undo does.
- **Undo** (`undo`): the new card removed with a backup, as Tidy removes one (`tidy.run`, why `swap`: notes, media and
  an Anki package kept; a card you studied or changed stays, and then nothing is undone), the old card as it was
  before the swap: the loop's flagged card (Suspend + Green: its suspend was the move) and the cards Swap suspended
  (`took`, recorded before it acted) unsuspended — any other the learner had suspended or buried stays so (lead
  ruling (a), SWAP-KEEP 12-17) —, its Swap flag off (the learner's pick,
  `review_loop.move_flags`) and its tag gone — a journey ⇄'s old card gets
  back only the cards the press took (`took`), its flags untouched: as it was before the press —, then the queue's entry `undone`
  (`swap_queue.undone`) with the ledger's row in one step. Twice: nothing more.

**The one record of a swap is the swap queue's entry** (waiting · made · dropped · undone, with why). The ledger's
`swaps` holds what Connect's job needs (the line, what to avoid, the episodes tried, the job, the new note, the tag
written, the backup), keyed by the entry's id (`ref`); its `state` is the job's phase — asked → queued (its job) →
waits (no other line) — and, once over, the queue's outcome copied (made · dropped · undone, with the queue's why),
written with the queue's in one step (Undo: the queue's write inside the ledger's transaction) or followed from the
queue at every look (`_follow`: an entry the reader dropped — taken back, its sync undone — or a write that failed
half-way). An ask with no queue entry (`ref` None) has the ledger's record only.
Qt-free; Anki only through the adapter handed in (tests hand a fake).
"""
import base64
import datetime
import json
import logging
import os
import re
import time

from app.connect import sentences, swap_queue, tidy

log = logging.getLogger("surasura-cli")

SWAP_TAG = "surasura::swapped"
BY_SWAP, BY_BAD_CARD = "swap", "bad card"
BY_JOURNEY, BY_ADD_NOW = "journey", "add now"   # the journey page's ⇄ and *Add now* (`door_routes`): the line pressed
BY_CHOSEN = "chosen line"       # ASK-MOVE-2: a word Connect was sending anyway, from the line chosen on the page (`take_chosen`)
JOURNEY_TAKES_OLD = True        # a journey ⇄ is one out, one in: its old card suspended once the new one is made (the
                                # lead's ruling, PROVISIONAL — OPEN-FOR-SONIC 72 a); False: two cards, the old one tagged only
LOOP_TAKES_OLD = True           # SWAP-GREEN c (Sonic 2026-12-02): the loop's flag with *A new card* is one out, one in
                                # too: the old card's cards still in reviews (a green flag alone) suspended once the new
                                # one is made
ASKED, QUEUED, MADE, WAITS, DROPPED, UNDONE = "asked", "queued", "made", "waits", "dropped", "undone"
TRIES = 3                       # episodes tried before an ask waits (each cut no card: its lines were the old card's)
RETRY_S = 6 * 3600              # a waiting ask is looked at again this long after, when the library has more files,
                                # or after a Generate (NEEDS-FIX: the picker reads Generate's list)
GREEN = 3                       # Anki's flag numbers: 3 green (Swap's move by default: the learner's pick is
                                # `review_loop.move_flags`), 0 none
VERB = "Swap"
NO_LINE = "no other line"       # (before NEEDS-FIX every wait's why; now each its own: `sentences.why_none`, TRIED)
TRIED = sentences.TRIED         # NEEDS-FIX: the episodes tried, none made a card (TRIES of them, or every one left)
# CARD-SENT: a line pressed on the journey is the card's or no card's (`pressed`): why there is none — it isn't in its
# file now · another word's card holds it · the word's card holds it already · Connect tried it, no card came
LINE_GONE, LINE_TAKEN, LINE_OWN, LINE_FAILED = "line gone", "line taken", "line own", "line failed"
LINE_UNHEARD = "line unheard"   # ONLINE-LINE: an online title's video says something else there
LINE_SAID = LINE_FAILED + ": "  # ASK-WHY: ... and why no card came, in the words Connect has for it already (`line_failed`)
# #817 (PROVISIONAL words): Anki Miner's own answer for the word in the episodes tried, said in TRIED's place — its
# dictionary has no entry for it, or it couldn't find it in its line (`ledger.LEFT_WHY`'s words on the card)
NO_DEFINITION, NOT_FOUND = "no_definition", "not_found"
GONE = "That swap can't be undone now."
ALREADY = "That swap is undone already."
NOT_MADE = "That swap's card isn't made yet."
KEPT = "The new card stays: you've studied or changed it."
NOT_SWAPPED = "That card was made from this line already: nothing to undo."   # SWAP-KEEP dup-a (PROVISIONAL words)
# FS-1 (the full Swap, 3.1; SCOPE.md § 8, Sonic 2026-11-23): a swap's kind, decided when its job is made (`_kind_of`)
IN_PLACE, NEW_CARD = "in place", "new card"
# SWAP-FALLBACK (the lead, 2026-12-14): `write_in_place`'s answer when render's note can't be written (no sentence, a
# clip it didn't hand over) — a failed render, tried again as any batch, never a new card (never a row's kind)
RENDER_AGAIN = "render again"
SETTING = "swap_in_place"       # settings.json: True = *Same card, new sentence*; False = *A new card* (True the default since 3.0.18)
MARK = "（前の文）"               # before a kept translation of the old line, until Piyo writes the new one's (decision 2)
CHANGED = "This card changed since the swap: nothing was undone."
HAND_EDITED = "its sentence was changed by hand: a new card instead"     # decision 5 (the row's why, said once)
NOT_CONNECTS = "Surasura didn't make that card: a new card instead"     # decision 6 (answered *A new card*)
# *Cards Surasura didn't make* (`NOT_OURS`): what a swap does to a card Surasura didn't make. SWAP-KEEP (Sonic
# 2026-12-17) retired SWAP-ASK's *Ask* (its ask on *Needs you*): the setting alone decides
NOT_OURS = "swap_not_ours"      # settings.json: SUSPEND (the default) · SAME
ASK, SAME, NEW = "ask", "same", "new"   # (ASK / NEW: values from before, read as SUSPEND; NEW and SAME also a swap's
#                                         `answer` given on SWAP-ASK's card, still honoured by `_kind_of`)
SUSPEND = "suspend"             # SWAP-KEEP (Sonic 2026-12-17): ⏸ a new card, the old one suspended (Undo brings it back)
NOT_OURS_CHOICES = (SUSPEND, SAME)      # the catalog row's options (`test_the_rows_choices_are_swaps_own…`)
KEEP_PREFIX = "keep-"           # SWAP-KEEP: an ✎ write's kept folder on a card Surasura didn't make, never purged
SNAPSHOT = "snapshot.json"      # ... with the note's every field and tag as read before the write (its dated copy)
ONLY_NEW = "ask-new"            # SWAP-ASK's `answer` while it asked when only a new card could be made (its note type)
WAITING_ANSWER = (ASK, ONLY_NEW)    # a swap SWAP-ASK held for an answer: decided by the setting at its next look
NOT_FITS = "its note type isn't the one Surasura's cards are made in: a new card instead"
WORD_EDITED = "its word was changed by hand: a new card for the word, that card left as it is"   # CONNECT-KEYS
NO_RENDER = "Update Anki Miner to keep the same card: a new card instead"      # decision 12
# SWAP-KEEP s0: a new card where the setting says the same card always says why (PROVISIONAL words)
PUT_AWAY = "you suspended its card: a new card, that one left as it is"      # PRESS-POWER (PROVISIONAL words)
CARD_GONE = "its card is gone from Anki: a new card instead"
NO_SENTENCE_FIELD = "its note type has no sentence field: a new card instead"
# SWAP-KEEP dup-a: an *Add now* whose word was carded from the very line pressed — the ask is done with that card
CARDED = "its card was made from this line already"
# AM-FIX 2 (the lead's ruling 2, 2026-11-23): an old card of Connect's note type with an Anki Miner without `render`
# (3.5-3.10): its `mine` refuses the card as the old card's duplicate, so the swap waits on this, said once (`runner`)
UPDATE_TO_SWAP = "Update Anki Miner to swap this card's sentence"
NOT_APPLIED = "Close the card in Anki's editor: Surasura rewrites it after."
MEND_ANSWERED = "Already answered · nothing changed"     # SWAP-KEEP s4: the mend pressed twice
TOO_OLD = "That swap is too old to undo: its old clip and picture were kept 30 days."     # decision 7
KEPT_DIR = "swap-kept"          # in Connect's folder: an in-place swap's old media, one folder a write (decision 7)
# The sentence side (SCOPE § 1): the only roles an in-place swap writes — everything else of the note is the word's or
# the learner's and is never written (an allow-list: a role not here is never touched)
SENTENCE_SIDE = ("sentence", "audio", "picture")
TRANSLATIONS = ("sentence_translation",)
HINT = "Hint"                   # Lapis: the 翻訳 toggle (`card_translations.HINT`)
FURIGANA = "SentenceFurigana"   # the layout's sentence furigana (AJT's colours): emptied, Backfill's ふりがな refills it
# Anki Miner's source line (`<title> - 02 @ 00:17:27`): the source field is rewritten only while it holds one (decision 4)
# — one line, no markup; a title's brackets are its own (a release group's `[SubsPlease]`, a YouTube id: RR-FIX review B4)
MINER_SOURCE = re.compile(r"^[^<>\r\n]* @ \d{1,2}:\d{2}:\d{2}(?:[.,]\d+)?[ \t]*$")

_SQL = """CREATE TABLE IF NOT EXISTS swaps (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  language TEXT NOT NULL,
  word TEXT NOT NULL,
  reading TEXT NOT NULL DEFAULT '',
  old_note INTEGER,
  old_card INTEGER,
  line_id TEXT,
  ref TEXT,
  by TEXT NOT NULL,
  state TEXT NOT NULL,
  why TEXT,
  item_id INTEGER,
  line TEXT,
  avoid TEXT,
  tried TEXT,
  job_id INTEGER,
  new_note INTEGER,
  tagged INTEGER NOT NULL DEFAULT 0,
  at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  tried_at REAL,
  tried_files INTEGER,
  tidy_id INTEGER,
  took TEXT)"""


def ensure(ledger):
    ledger.conn.execute(_SQL)
    have = {r[1] for r in ledger.conn.execute("PRAGMA table_info(swaps)")}
    if "took" not in have:
        ledger.conn.execute("ALTER TABLE swaps ADD COLUMN took TEXT")   # a journey ⇄'s cards it suspended (JSON ids)
    if "kind" not in have:      # FS-1: IN_PLACE / NEW_CARD (none: an ask from before, a new card as it was made)
        ledger.conn.execute("ALTER TABLE swaps ADD COLUMN kind TEXT")
    if "wrote" not in have:     # FS-1: the field writer's record of an in-place swap (`sentence_audio.replace`)
        ledger.conn.execute("ALTER TABLE swaps ADD COLUMN wrote TEXT")
    if "kind_why" not in have:  # FS-1: why a swap the setting would make in place makes a new card (said once)
        ledger.conn.execute("ALTER TABLE swaps ADD COLUMN kind_why TEXT")
    if "card_word" not in have:  # SWAP-FIX: the card's word as written, when Swap asks by another key (塊 -> 固まり)
        ledger.conn.execute("ALTER TABLE swaps ADD COLUMN card_word TEXT")
    if "page_line" not in have:  # JOURNEY-PENDING: the line's key as the journey page sent it (its pending mark)
        ledger.conn.execute("ALTER TABLE swaps ADD COLUMN page_line TEXT")
    if "answer" not in have:     # SWAP-ASK: a card Surasura didn't make — WAITING_ANSWER while asked, then SAME / NEW
        ledger.conn.execute("ALTER TABLE swaps ADD COLUMN answer TEXT")
    if "next_line" not in have:  # ASK-MOVE: the line pressed since Connect made this ask's job (JSON; `_move`)
        ledger.conn.execute("ALTER TABLE swaps ADD COLUMN next_line TEXT")
    if "pressed_at" not in have:    # ASK-MOVE-2: the newest press on the ask (ms): one kept while Surasura was closed is older
        ledger.conn.execute("ALTER TABLE swaps ADD COLUMN pressed_at INTEGER")
    if "asked_since" not in have:   # NEEDS-TRUE: the newest job when the learner pressed: only later ones answer the press
        ledger.conn.execute("ALTER TABLE swaps ADD COLUMN asked_since INTEGER")
    ledger.conn.execute("CREATE TABLE IF NOT EXISTS chosen_lines (language TEXT NOT NULL, word TEXT NOT NULL, line_id TEXT "
                        "NOT NULL, page_line TEXT, line TEXT, at INTEGER NOT NULL, PRIMARY KEY (language, word))")


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def new_cards(ledger, language, note_ids):
    """The notes of `note_ids` that are a made swap's new card (the ledger's `swaps`, state made) -> frozenset; none
    before any swap was asked. Tidy's `asked_for` reads it: your green flag asked for that card."""
    ids = {int(n) for n in note_ids}
    if not ids or not ledger.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'"
                                          ).fetchone():
        return frozenset()
    return frozenset(int(n) for (n,) in ledger.conn.execute(
        "SELECT DISTINCT new_note FROM swaps WHERE language = ? AND state = ? AND new_note IS NOT NULL",
        (language, MADE)) if int(n) in ids)


def asked_first(language, db_path=None):
    """The new notes of the made *Add now* asks (journey v3 D3: `BY_ADD_NOW`, the journey's pick for a word with no
    card), in the order they were asked (the swaps' `id`), each once -> [note id]: Junban's order puts their cards
    first (`modules/junban`, `plan(asked=)`) — but one of a pre-studied episode, which takes its place in that round
    (PRESTUDY-ORDER: a press chooses the sentence, not the place). An undone ask is none. Read-only as `ledger.listed_of` (never made, no
    schema written, no write lock); [] with no ledger, one from a newer Surasura (never read, as `TooNew` says) or
    before any swap was asked; raises sqlite3.Error when it can't be read just now (busy, locked).
    PRESS-POWER: an ask whose job made its card counts from that moment, its job still open: the job's own re-order
    (`runner._order`) runs before `_finish` marks the ask made, and would place every card asked but the last one's."""
    import sqlite3
    from pathlib import Path
    from app.connect import ledger as ledger_mod
    db_path = db_path or ledger_mod.path()
    if not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(Path(os.path.abspath(db_path)).as_uri() + "?mode=rw", uri=True, timeout=2.0)
    try:
        conn.execute("PRAGMA query_only=ON")
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'").fetchone():
            return []
        schema = conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
        if schema and str(schema[0]).isdigit() and int(schema[0]) > ledger_mod.SCHEMA:
            return []
        rows = conn.execute(
            "SELECT CASE s.state WHEN ? THEN s.new_note ELSE (SELECT o.note_id FROM outcomes o WHERE o.job_id = s.job_id "
            "AND o.outcome = 'made' AND o.word = s.word ORDER BY o.rowid DESC LIMIT 1) END FROM swaps s WHERE "
            "s.language = ? AND s.by = ? AND s.state IN (?, ?) ORDER BY s.id",
            (MADE, language, BY_ADD_NOW, MADE, QUEUED)).fetchall()
    finally:
        conn.close()
    return list(dict.fromkeys(int(n) for (n,) in rows if n is not None))


MADE_READ = 50                  # `journey_asks`: the newest made asks read back at most (a page's render is newer
                                # than the rest: it shows their cards itself)


def journey_asks(language, since_ns=None, db_path=None):
    """The journey page's asks (⇄ `BY_JOURNEY`, *Add now* `BY_ADD_NOW`; JOURNEY-PENDING), read back for its marks ->
    [{"id", "word" (the card's word as the page sent it: `card_word` once Swap asks by another key), "line" (the key
    the page sent, `page_line`; an ask from before it: its `line_id`), "line_id", "item_id", "state", "why",
    "job_state", "job_reason" (Connect's job for it, once queued: its step, its wait in Connect's words), "next" (set
    while the learner moved it to another line than its job's: "line" is that one's), "making" (its job's batch is at
    Anki Miner, or was), "old_note" (the word's card, when it has one)}], oldest
    first: every one still open (asked · queued · waits) and the newest made since `since_ns` (the page's render, ns,
    to the ledger's whole second — one made in the render's own second is read too, its card's line the same; None:
    the newest `MADE_READ`; a later write to a made ask, its tag, reads it again: still the line it was made from). Dropped and undone asks are none. Read-only as `asked_first`; [] with no ledger,
    one from a newer Surasura or before any swap was asked; raises sqlite3.Error when it can't be read just now."""
    import sqlite3
    from pathlib import Path
    from app.connect import ledger as ledger_mod
    db_path = db_path or ledger_mod.path()
    if not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(Path(os.path.abspath(db_path)).as_uri() + "?mode=rw", uri=True, timeout=2.0)
    try:
        conn.execute("PRAGMA query_only=ON")
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'").fetchone():
            return []
        schema = conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
        if schema and str(schema[0]).isdigit() and int(schema[0]) > ledger_mod.SCHEMA:
            return []
        have = {r[1] for r in conn.execute("PRAGMA table_info(swaps)")}     # each ALTER of `ensure` is its own
        word = "COALESCE(s.card_word, s.word)" if "card_word" in have else "s.word"
        line = "COALESCE(s.page_line, s.line_id)" if "page_line" in have else "s.line_id"
        pressed = "s.next_line" if "next_line" in have else "NULL"
        # (a review flag's ask the learner moved to a line of the page's has that line's key: marked as any)
        mine = "(s.by IN (?, ?, ?)" + (" OR s.page_line IS NOT NULL)" if "page_line" in have else ")")
        cols = (f"SELECT s.id, {word}, {line}, s.line_id, s.item_id, s.state, s.why, j.state, j.reason, {pressed}, "
                "EXISTS (SELECT 1 FROM batches b WHERE b.job_id = s.job_id AND b.state != 'refused'), s.old_note FROM swaps s "
                f"LEFT JOIN jobs j ON j.id = s.job_id WHERE s.language = ? AND {mine} AND s.line_id IS NOT NULL")
        rows = conn.execute(cols + " AND s.state IN (?, ?, ?) ORDER BY s.id",
                            (language, BY_JOURNEY, BY_ADD_NOW, BY_CHOSEN, ASKED, QUEUED, WAITS)).fetchall()
        try:                            # (the ledger's UTC seconds; a time past what a date holds: none made since)
            since = "" if since_ns is None else datetime.datetime.fromtimestamp(
                since_ns / 1e9, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        except (ValueError, OverflowError, OSError):
            since = "~"
        made = conn.execute(cols + " AND s.state = ? AND s.updated_at >= ? ORDER BY s.id DESC LIMIT ?",
                            (language, BY_JOURNEY, BY_ADD_NOW, BY_CHOSEN, MADE, since, MADE_READ)).fetchall()
    finally:
        conn.close()
    names = ("id", "word", "line", "line_id", "item_id", "state", "why", "job_state", "job_reason", "next", "making",
             "old_note")
    out = [dict(zip(names, r)) for r in sorted(rows + made, key=lambda r: r[0])]
    for r in out:
        if r["next"]:                       # ASK-MOVE: the line the learner moved the ask to is the word's one mark
            pressed = json.loads(r["next"])
            r["line"] = pressed.get("page_line") or pressed["line_id"]
    return [r for r in out if r["line"]]    # (taken back, its job not let go yet: no mark)


def in_place_words(language, db_path=None):
    """OPEN 67 a (Sonic 2026-12-19; RR-1219 § 1): the words a swap made in place -> {(word, reading)} — the card kept
    its note, rewritten with a new sentence (`write_in_place`), and is back in reviews, so its word has a card though
    it is in no backlog (a studied card) and a flag's swap left it *Still learning* (`review_loop`): the journey reads
    them as carded. Every MADE swap of kind IN_PLACE in `language`, whoever asked it; an undone one is none. Read-only
    as `journey_asks`; set() with no ledger, one from a newer Surasura, or none made; raises sqlite3.Error when it
    can't be read just now."""
    return {(str(w), str(r or "")) for w, r in _read_in_place(
        language, "SELECT word, reading FROM swaps WHERE language = ? AND kind = ? AND state = ?", (MADE,), db_path)}


def in_place_cards(language, db_path=None):
    """KNOWN-AGAIN: the cards a swap wrote a new sentence on, whoever asked it (the loop's flag or the journey's ⇄) ->
    {note: (its word as the card writes it, its card or None, when it was written, ms)}, the newest write per note. From
    the write itself, not from *made* (the look after it): the card holds the new sentence from then on. One undone, or
    a write Anki didn't keep, is none. A journey ⇄ names no card (`make_card`). Read as `in_place_words`."""
    from app.connect import sentence_audio
    out = {}
    for word, card_word, note, card, value in _read_in_place(
            language, "SELECT s.word, s.card_word, s.old_note, s.old_card, m.value FROM swaps s JOIN meta m ON m.key = "
            "? || s.wrote WHERE s.language = ? AND s.kind = ? AND s.state != ? AND s.old_note IS NOT NULL ORDER BY s.id",
            (UNDONE,), db_path, (sentence_audio.RECORD,)):
        try:
            rec = json.loads(value)
            if rec.get("state") == sentence_audio.UNDONE:
                continue
            at = datetime.datetime.strptime(rec["at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        except (ValueError, TypeError, KeyError, AttributeError):
            continue
        ms = int(at.timestamp()) * 1000
        if note not in out or ms > out[note][2]:
            out[note] = (card_word or word, card, ms)
    return out


def _read_in_place(language, sql, after, db_path=None, first=()):
    """The rows of `sql` (its values: `first`, the language, IN_PLACE, `after`), read-only as `in_place_words` says."""
    import sqlite3
    from pathlib import Path
    from app.connect import ledger as ledger_mod
    db_path = db_path or ledger_mod.path()
    if not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(Path(os.path.abspath(db_path)).as_uri() + "?mode=rw", uri=True, timeout=2.0)
    try:
        conn.execute("PRAGMA query_only=ON")
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'").fetchone():
            return []
        schema = conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
        if schema and str(schema[0]).isdigit() and int(schema[0]) > ledger_mod.SCHEMA:
            return []
        have = {r[1] for r in conn.execute("PRAGMA table_info(swaps)")}
        if "kind" not in have:
            return []                       # (before FS-1 every swap made a new card)
        if "card_word" not in have:         # (a ledger from before SWAP-FIX, Connect not started since)
            sql = sql.replace("s.card_word", "NULL")
        return conn.execute(sql, (*first, language, IN_PLACE, *after)).fetchall()
    finally:
        conn.close()


def _rows(ledger, where, params=()):
    cur = ledger.conn.execute(f"SELECT * FROM swaps WHERE {where} ORDER BY id", params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def _set(ledger, swap_id, **values):
    with ledger.transaction():
        _update(ledger.conn, swap_id, **values)


def _update(conn, swap_id, **values):
    """`_set` inside a transaction the caller holds. `updated_at`: when the swap came to its state (made: *Needs you*'s
    news, told once, and the page's marks) — what is only noted on it since (`took`, `tagged`) is no news of it."""
    if "state" in values:
        values["updated_at"] = _now()
    conn.execute(f"UPDATE swaps SET {', '.join(f'{k} = ?' for k in values)} WHERE id = ?",
                 list(values.values()) + [swap_id])


def pressed(row):
    """Did the learner press this ask's line on the journey (⇄, *Add now*; a review's ask moved there)? Its card holds
    that sentence, or none is made and the page says why (CARD-SENT) — never another line in its place."""
    return bool(row.get("line_id")) and (row.get("by") in (BY_JOURNEY, BY_ADD_NOW, BY_CHOSEN) or bool(row.get("page_line")))


def asked_since(ledger, job):
    """NEEDS-TRUE: the newest job there was when the learner pressed the ask `job` is for, or None (no press of its own: a
    sentence chosen for a word Connect was sending anyway, `take_chosen`; an ask from before this). What Anki Miner said
    before that press never answers it (its dictionaries may have changed); what it said since does, so a press is asked
    once, and one whose run broke before an answer is still owed one."""
    ensure(ledger)
    got = ledger.conn.execute("SELECT asked_since FROM swaps WHERE job_id = ? ORDER BY id DESC LIMIT 1",
                              (job["id"],)).fetchone()
    return got[0] if got else None


def after_failed(ledger, job):
    """What the swap whose `job` just failed does next (`look`'s own rule, not run yet) -> "other": another line;
    "same": the learner's own line again at a later look; "none": TRIES of them tried. A newer line pressed meanwhile
    (`next_line`) is asked next."""
    got = ledger.conn.execute("SELECT * FROM swaps WHERE job_id = ? ORDER BY id DESC LIMIT 1", (job["id"],))
    row = got.fetchone()
    row = dict(zip([d[0] for d in got.description], row)) if row is not None else {}
    tried = (json.loads(row["tried"]) if row.get("tried") else []) + [job["item_id"]]
    if row.get("next_line"):
        return "other"
    if pressed(row):
        return "same" if tried.count(job["item_id"]) < TRIES else "none"
    return "other" if len(tried) < TRIES else "none"


def _same_word(a, b):
    """Two swaps of one word: the same lemma, and the same reading where both say one (生 なま is not 生 せい), in
    either kana (a reading Swap read from the old line is the tokenizer's katakana: SWAP-FIX)."""
    from app.anki_match import fold_kana
    return a["word"] == b["word"] and (not a.get("reading") or not b.get("reading")
                                       or fold_kana(a["reading"]) == fold_kana(b["reading"]))


def line_id(item_id, start_s):
    """A line's id, as the journey's door and the swap queue carry it: `<item id>:<start ms>` (PROVISIONAL)."""
    return f"{int(item_id)}:{int(round(float(start_s) * 1000))}"


def say_why(ledger, swap_id, why):
    """ONLINE-LINE: why an ask can't go yet, known at the press (None: nothing known) — kept while it is only ASKED: once
    Connect has a job for it, the job's own reason is the one said (`door_routes.swaps_state`)."""
    with ledger.transaction():
        if ledger.conn.execute("SELECT 1 FROM swaps WHERE id = ? AND state = ? AND why IS NOT ?",
                               (swap_id, ASKED, why)).fetchone():
            _update(ledger.conn, swap_id, why=why)


def _parse_line_id(text):
    m = re.fullmatch(r"\s*(\d+):(\d+)\s*", str(text or ""))
    return (int(m.group(1)), int(m.group(2))) if m else None


# BOOK-PLAY ⇄ (3.0.22): a book's line is its part's item and its text — a time names no line in a book whose audiobook
# is split in files (each file's times start at 0) —, so its ask carries `b<item>` as its line id and the text as its
# line (`make_card`'s `line`); Swap's look finds it again by both (`book_line`), and Connect's job on the part makes its
# card as every card of a book: the narrator's clip where its line-up says the line (`lineup.split`), else the book's
# sentence card, its sound Card sound's (BOOK-LINE).
BOOK_GONE = "book line gone"


def book_line_id(item_id):
    return f"b{int(item_id)}"


def _parse_book_id(text):
    m = re.fullmatch(r"b(\d+)", str(text or ""))
    return int(m.group(1)) if m else None


def book_line(steps, language, item_id, text):
    """BOOK-PLAY ⇄: the line `text` of the library's item `item_id` as a book's line -> (item id, the line as the
    book's file writes it) when the item is a part of a book or a text (`library.waits_for` "books") and its text holds
    the line; BOOK_GONE when it doesn't now; None when the item isn't a book's (a subtitle's line: its time finds it)
    or is gone. Never a look at its audiobook (BOOK-LINE): none, one not lined up yet or one that doesn't say the line
    makes a card all the same, as Connect's own job on the part does — what its sound is cut from is the job's
    question. One store read, then the part's own text; a busy store, or the part's file held open by another program,
    raises `runner.Wait`, as the line's every store read does."""
    from app.connect import library, runner
    with runner._held():
        item = runner.row_of(steps, language, item_id)
        if item is None or library.waits_for(item) != "books":
            return None
        path = steps.subtitle(language, {"id": 0, "item_id": item_id})
    try:
        line = _written(path, language, text) if path and os.path.isfile(path) else None
    except OSError as e:                        # (its file held open just now: no line gone, never another line)
        log.info("Swap: a book's file couldn't be read just now (%r)", e)
        raise runner.Wait(runner.LIBRARY_BUSY) from None
    return (item_id, line) if line else BOOK_GONE


def _written(path, language, text):
    """The line `text`, as the page shows it, in the book's or text's file as the file writes it — spaces and line
    breaks aside, in the learner's Chinese script too (the pick compares an ask with the file's own writing) -> the
    line, or None when the file doesn't hold it (the pick's own test last: `sentences.norm_line`)."""
    from app import analyzer, settings_manager, zh_script
    body = analyzer.extract_text(str(path), language) or ""
    script = zh_script.effective(language, settings_manager.load_settings().get("zh_script"))
    keep = [i for i, ch in enumerate(body) if not ch.isspace()]
    want = "".join(str(text or "").split())
    for shown in dict.fromkeys((body, zh_script.convert(body, script))):    # (length-preserving: one place in both)
        at = "".join([shown[i] for i in keep]).find(want) if want else -1
        if at >= 0:
            return re.sub(r"\s*\n\s*", "" if language == "ja" else " ", body[keep[at]:keep[at + len(want) - 1] + 1])
        line = sentences.norm_line(text)
        if len(line) >= 2 and line in sentences.norm_line(shown):
            return text
    return None


# --------------------------------------------------------------------------- #
# Known · Ignored
# --------------------------------------------------------------------------- #
def states(language):
    """A word -> "ignored" (on your Ignore list), "known" (known by the analyzer's rule: the pick's own test), or None;
    the lists read once (one look's)."""
    from app import settings_manager
    from app.cli import verbs
    loaded = settings_manager.load_settings()
    tokenizer, script = verbs._reading(loaded, language)
    ignored = verbs._ignored(language, script)
    known = verbs._known_test(language, tokenizer, script)
    return lambda word, reading="": "ignored" if word in ignored else ("known" if known((word, reading or "")) else None)


def swaps_known(by, settings=None):
    """Does a swap asked `by` this press get its new sentence though its word is known? SWAP-FIX (Sonic, 2026-12-04:
    "The whole point of swapping is to swap it"): a ⇄ — the review loop's flag, the journey's — in *Same card, new
    sentence* (`in_place_on`) swaps known or not; in *A new card*, and for a *Bad card* or *Add now*, "known" drops it
    as before. "ignored" always drops it."""
    return by in (BY_SWAP, BY_JOURNEY) and in_place_on(settings)


def _dropped(why, by, settings=None):
    """`states`' answer for a swap asked `by` -> the why it is dropped with, or None (`swaps_known`)."""
    return None if why == "known" and swaps_known(by, settings) else why


def word_state(language, word, reading=None):
    """`states` for one word."""
    return states(language)(word, reading or "")


# --------------------------------------------------------------------------- #
# The one maker
# --------------------------------------------------------------------------- #
def make_card(language, word, reading=None, old_note=None, old_card=None, line_id=None, by=BY_SWAP, ref=None,
              ledger=None, wake=True, state_of=None, line=None, page_line=None, open_ask=False, at=None):
    """**A new card for this word from another line** — the one function the swap queue (`look`) and Kyou-DW's *Bad
    card* call. `old_note` / `old_card`: the card it replaces (its line is never used; a deleted one's line too, from
    Connect's record); `line_id`: the line the learner picked (`line_id()`'s form), else Swap picks; `ref`: the swap
    queue's entry id (one ask an entry). Records the ask and wakes Connect (`wake`) -> {"id", "state", "why"}:
    `asked` (Connect makes it at its next look), `dropped` with why "known" / "ignored" (nothing asked; a queue entry
    dropped with that why; "known" only where `swaps_known` says so), or the ask already recorded for `ref` (`new`
    False). `state_of`: `states`' tester.
    `line`: a book's line's text, with its `book_line_id` (BOOK-PLAY ⇄: the line is found again by both).
    `page_line`: the line's key as the journey page sent it (JOURNEY-PENDING: `journey_asks` hands it back, so the
    page finds the line it marked pending even where the door turned its key into a time or a book's id).
    `open_ask` (the journey's presses): the word's ask still open, looked for in the write's own transaction, takes the
    line pressed (`_move`: the newest press wins) and is the answer (`new` False), nothing recorded beside it: two
    presses at once (a double click, two tabs) end on one ask. It takes the word's chosen line's place (`choose`): an ask or
    a choice, never both. `at`: when it was pressed (ms; now when None)."""
    from app.connect import ledger as ledger_mod
    own = ledger is None
    ledger = ledger or ledger_mod.Ledger()
    try:
        ensure(ledger)
        if ref is not None:
            had = _rows(ledger, "language = ? AND ref = ?", (language, str(ref)))
            if had:
                last = had[-1]
                if last["state"] == DROPPED:            # the queue's entry still waits: its earlier write failed
                    _queue_drop(language, ref, last["why"])     # (only a waiting entry moves: idempotent)
                elif last["state"] in (MADE, UNDONE) and last.get("new_note"):
                    _queue_made(language, ref, last["new_note"])
                return {"id": last["id"], "state": last["state"], "why": last["why"], "new": False}
        why = _dropped(state_of(word, reading or "") if state_of is not None else word_state(language, word, reading),
                       by)
        now = _now()
        with ledger.transaction():
            if open_ask:
                open_ = open_ask_of(ledger, language, str(word))
                if open_ is not None:
                    return _move(ledger, open_, line_id, line, page_line, at)
                ledger.conn.execute("DELETE FROM chosen_lines WHERE language = ? AND word = ?", (language, str(word)))
            cur = ledger.conn.execute(
                "INSERT INTO swaps (language, word, reading, old_note, old_card, line_id, ref, by, state, why, at, "
                "updated_at, line, page_line, pressed_at, asked_since) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (language, str(word), str(reading or ""), _int(old_note), _int(old_card), line_id,
                 None if ref is None else str(ref), by, DROPPED if why else ASKED, why, now, now, line, page_line,
                 None if line_id is None else at or _now_ms(),      # (an ask that names no line is no press on one)
                 ledger.newest_job()))
            swap_id = cur.lastrowid
    finally:
        if own:
            ledger.close()
    if why:
        _queue_drop(language, ref, why)
    elif wake:
        try:
            from app.connect import kick
            kick.wake()
        except Exception:
            log.info("Swap: Connect wasn't woken (it reads the ask at its next look)", exc_info=True)
    return {"id": swap_id, "state": DROPPED if why else ASKED, "why": why, "new": True}


# --------------------------------------------------------------------------- #
# ASK-MOVE: one word, one chosen sentence — the word's open ask owns it, and the newest press moves it
# --------------------------------------------------------------------------- #
MOVED_ON = "another sentence was picked for its word"       # why Connect let a swap's job go
TAKEN_BACK = "taken back"               # the page's Undo, before the card was made: the ask's why


def open_ask_of(ledger, language, word):
    """The word's open ask that its card will come from -> its row, or None: the one Connect has a job for, else the
    first asked, else one that waits. Found by the card's spelling too (Swap renamed it: 塊 -> 固まり). One taken back is
    none (`_taken_back`)."""
    rows = [r for r in _rows(ledger, "language = ? AND (word = ? OR card_word = ?) AND state IN (?, ?, ?)",
                             (language, word, word, ASKED, QUEUED, WAITS)) if not _taken_back(r)]
    return min(rows, key=lambda r: ((QUEUED, ASKED, WAITS).index(r["state"]), r["id"]), default=None)


def _taken_back(row):
    """UNDO-ASK: an ask the learner took back whose job Connect hasn't let go yet (`take_back`'s note on it) is over: a
    sentence chosen since is kept beside it and a press is a new ask, never written over the note."""
    return bool(row.get("next_line")) and json.loads(row["next_line"])["line_id"] is None


def send_again(language, need_id, path=None):
    """NEEDS-TRUE: *Try again* on a ⇄'s own *Needs you* line (its new sentence couldn't be made, `mine-failed`): that
    one word's ask, as a press on its line again — its tries begin anew, Connect makes its job at its next look (the
    caller kicks it) — never its episode's other words. True: asked (or on its way already); False: no such open line, or the
    word has no ask left (its card was made, or it is known now). The line goes once that try ends (`_finish`)."""
    from app.connect import ledger as ledger_mod
    path = path or ledger_mod.path()
    if not os.path.exists(path):
        return False
    with ledger_mod.Ledger(path) as ledger:
        ensure(ledger)
        with ledger.transaction():
            got = ledger.conn.execute("SELECT j.words, j.id FROM needs n JOIN jobs j ON j.id = n.job_id WHERE n.id = ? "
                                      "AND n.language = ? AND n.fixed_at IS NULL AND j.kind = ?",
                                      (need_id, language, ledger_mod.SWAP)).fetchone()
            words = ledger_mod._words(got[0]) if got else None
            row = open_ask_of(ledger, language, words[0][0]) if words else None
            if row is None:
                return False
            if row["state"] == WAITS or row["state"] == QUEUED and row["job_id"] == got[1]:    # (not looked at since)
                _update(ledger.conn, row["id"], state=ASKED, why=None, job_id=None, item_id=None, tried=None,
                        tried_at=None, asked_since=ledger.newest_job())
    return True


def _ended_at_once(ledger, language, row):
    """NEEDS-TRUE: *Try again* on a failed ⇄ that came to no job (its word is known now, its sentence is gone): its
    failed line is over too, never beside the ask's own; one that just failed keeps its line (`tried`)."""
    now = _rows(ledger, "id = ?", (row["id"],))
    if now and (now[0]["state"] in (MADE, DROPPED) or now[0]["state"] == WAITS and not json.loads(now[0]["tried"] or "[]")):
        _failed_lines_over(ledger, language, now[0])


def _failed_lines_over(ledger, language, row):
    """NEEDS-TRUE: a job of `row`'s word ended: the *Needs you* lines of its earlier jobs that failed are over (its card
    is made, or its own line says why not): one line a word."""
    over = [need for need, kind, job, word in _failed_words(ledger.conn, language)       # (another reading's keeps its own)
            if kind == "mine-failed" and job != row["job_id"] and _same_word(word, row)]
    if over:
        with ledger.transaction():
            ledger.conn.executemany("UPDATE needs SET fixed_at = ? WHERE id = ?", [(_now(), need) for need in over])


def _failed_words(conn, language):
    """The failed ⇄s' *Needs you* lines not over yet, one put away with its ✕ too -> [(its id, its kind, its job's id,
    {"word", "reading"})]. Read-only."""
    from app.connect import ledger as ledger_mod
    from app.connect.runner import FAILED_KINDS
    return [(need, kind, job, dict(zip(("word", "reading"), (ledger_mod._words(words) or [("", "")])[0])))
            for need, kind, job, words in conn.execute(
                "SELECT n.id, n.kind, j.id, j.words FROM needs n JOIN jobs j ON j.id = n.job_id WHERE n.language = ? AND "
                "n.kind IN (?, ?) AND n.fixed_at IS NULL AND j.kind = ? ORDER BY n.id",
                (language,) + FAILED_KINDS + (ledger_mod.SWAP,)).fetchall()]


def move_ask(ledger, language, word, line_id, line=None, page_line=None, at=None, by=None):
    """The word's open ask takes the line pressed, in one write (`_move`) -> `make_card`'s answer, or None when the word
    has none open. Connect is woken when it moved. `by`: a press that asks for the card (⇄, *Add now*) on an ask only a
    chosen line made (BY_CHOSEN) makes it the learner's own."""
    with ledger.transaction():
        row = open_ask_of(ledger, language, word)
        got = None if row is None else _move(ledger, row, line_id, line, page_line, at)
        if row is not None and by and row["by"] == BY_CHOSEN:
            _update(ledger.conn, row["id"], by=by)
    if got and got["moved"]:
        _wake()
    return got


def _wake():
    try:
        from app.connect import kick
        kick.wake()
    except Exception:
        log.info("Swap: Connect wasn't woken (it reads the ask at its next look)", exc_info=True)


def _now_ms():
    return int(time.time() * 1000)


def pressed_at(ledger, language, word):
    """The newest press on the word's asks or its chosen line (ms), or None: a press kept while Surasura was closed that
    is older never writes over it (`door_routes`)."""
    got = ledger.conn.execute(
        "SELECT MAX(at) FROM (SELECT MAX(pressed_at) AS at FROM swaps WHERE language = ? AND (word = ? OR card_word = ?) "
        "UNION ALL SELECT at FROM chosen_lines WHERE language = ? AND word = ?)", (language, word, word) + (language, word))
    return got.fetchone()[0]


def choose(ledger, language, word, line_id, line=None, page_line=None, at=None):
    """ASK-MOVE-2: the sentence lit on the page is the one the word's card will take -> {"chosen": True, "moved",
    "after"}. An open ask moves to it (`_move`); with none it is kept beside the asks (`chosen_lines`), never one: no job,
    no wake and no card for a word Connect wouldn't have mined (`take_chosen` reads it when Connect sends the word)."""
    with ledger.transaction():              # (one write: an ask Connect makes meanwhile is moved, never a choice beside it)
        row = open_ask_of(ledger, language, word)
        got = None if row is None else _move(ledger, row, line_id, line, page_line, at)
        if row is None:
            ledger.conn.execute("INSERT INTO chosen_lines (language, word, line_id, page_line, line, at) VALUES (?, ?, ?, ?, "
                                "?, ?) ON CONFLICT (language, word) DO UPDATE SET line_id = excluded.line_id, page_line = "
                                "excluded.page_line, line = excluded.line, at = excluded.at WHERE excluded.at >= at",
                                (language, word, line_id, page_line, line, at or _now_ms()))
    if got and got["moved"]:
        _wake()
    return {"chosen": True, "moved": bool(got and got["moved"]), "after": bool(got and got["after"])}


def chosen(language, db_path=None):
    """The kept choices (`choose`) -> [{"word", "line" (the key the page sent)}]. Read-only as `journey_asks`: [] with no
    ledger, one from a newer Surasura or before any line was chosen; raises sqlite3.Error when it can't be read just now."""
    import sqlite3
    from pathlib import Path
    from app.connect import ledger as ledger_mod
    db_path = db_path or ledger_mod.path()
    if not os.path.exists(db_path):
        return []
    conn = sqlite3.connect(Path(os.path.abspath(db_path)).as_uri() + "?mode=rw", uri=True, timeout=2.0)
    try:
        conn.execute("PRAGMA query_only=ON")
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'chosen_lines'").fetchone():
            return []
        schema = conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
        if schema and str(schema[0]).isdigit() and int(schema[0]) > ledger_mod.SCHEMA:
            return []
        rows = conn.execute("SELECT word, COALESCE(page_line, line_id) FROM chosen_lines WHERE language = ? ORDER BY at",
                            (language,)).fetchall()
    finally:
        conn.close()
    return [{"word": word, "line": line} for word, line in rows]


def take_chosen(ledger, language, words):
    """Connect is about to send `words` ([(word, reading)]): each one the learner chose a line for becomes an ask from
    exactly that line (BY_CHOSEN; the choice gone in the same write), and one whose ask from a line is still open is left
    to it, one that waits (its line gives no card, said on the page) too -> {(word, reading): its item id}: the words the
    job leaves out. One maker for a chosen sentence, so it is the one on the card, or the page says why not: never
    another line in silence. (A word with two readings here: one ask, its reading read from the sentence.)"""
    out, names = {}, [word for word, _reading in words]
    with ledger.transaction():
        kept = {r[0]: r[1:] for r in ledger.conn.execute(
            "SELECT word, line_id, page_line, line, at FROM chosen_lines WHERE language = ?", (language,))}
        asked = {word: r["line_id"] for r in _open_asks(ledger, language) for word in (r["word"], r["card_word"])}
        for word, reading in words:
            line_id = asked.get(word)
            if line_id is None and word in kept:
                line_id, page_line, line, at = kept[word]
                now = _now()
                ledger.conn.execute(
                    "INSERT INTO swaps (language, word, reading, line_id, line, page_line, by, state, at, updated_at, "
                    "pressed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (language, word, (reading or "") if names.count(word) == 1 else "", line_id, line, page_line, BY_CHOSEN,
                     ASKED, now, now, at))
                asked[word] = line_id
            if line_id is not None:
                ledger.conn.execute("DELETE FROM chosen_lines WHERE language = ? AND word = ?", (language, word))
                out[(word, reading)] = _parse_book_id(line_id) if _parse_book_id(line_id) is not None else (
                    _parse_line_id(line_id) or (None,))[0]
    return out


def asked_words(ledger, language):
    """The words every job leaves to their own ask now (`take_chosen`'s rule) -> {word}: once taken back, `level.relook`
    has their episode's own job make their card."""
    ensure(ledger)
    return {word for r in _open_asks(ledger, language) for word in (r["word"], r["card_word"])}


def _open_asks(ledger, language):
    """The asks from a line that hold their word from every job (no old card named: a new word's)."""
    return [r for r in _rows(ledger, "language = ? AND state IN (?, ?, ?) AND line_id IS NOT NULL AND old_note IS NULL",
                             (language, ASKED, QUEUED, WAITS))
            if (r["state"] != WAITS or pressed(r)) and not _taken_back(r)]


def has_card(ledger, language, word):
    """Has Connect made `word` a card that may still be in Anki (`old_card_of`)? Its own record first: the sync's words
    are read only for a word it made one for."""
    return ledger.conn.execute(
        "SELECT 1 FROM outcomes o JOIN jobs j ON j.id = o.job_id WHERE j.language = ? AND o.word = ? AND o.outcome = 'made' "
        "AND o.note_id IS NOT NULL LIMIT 1", (language, word)).fetchone() is not None \
        and old_card_of(ledger.conn, language, word) is not None


def _chosen_carded(ledger, language):
    """The kept choices whose word Connect made a card for meanwhile (chosen while its episode's batch ran): each is an ask
    now, so that card gets the sentence, as one moved while its card was being made (`_carded_since`) -> [(word, "")]."""
    return [(word, "") for word, in ledger.conn.execute("SELECT word FROM chosen_lines WHERE language = ?", (language,)).fetchall()
            if has_card(ledger, language, word)]


def _move(ledger, row, line_id, line, page_line, at=None):
    """(The caller holds the transaction.) The open ask `row` takes the line pressed -> {"id", "state", "why", "new":
    False, "moved", "after"}. Not started yet: its line is the new one, its tries begin again. Connect has a job for it:
    the line is kept beside it (`next_line`) and Connect, the one writer of its jobs, takes it (`take_next`) before
    anything reaches Anki Miner; past that (`after`) the card is made, then swapped to it (`_finish`). The line it has
    already, or none (an ask for any line): nothing moves — but on an ask that waits for good (`_due`: no dictionary
    entry), any press asks again."""
    def key(at):                            # (a book's lines share one id, an online title's in one second too: its
        return at["line_id"], at.get("line") if line is not None else None      # text, kept with those alone, tells them apart)
    out = {"id": row["id"], "state": row["state"], "why": None, "new": False, "moved": False, "after": False}
    again = row["state"] == WAITS and row["why"] == NO_DEFINITION
    if line_id is None and not again or at is not None and at < (row["pressed_at"] or 0):   # (two pages at one moment:
        return out                                                                          # the newest press)
    pressed = {"line_id": line_id, "line": line, "page_line": page_line} if line_id is not None else {}
    if pressed:
        _update(ledger.conn, row["id"], pressed_at=at or _now_ms())
    queued = row["state"] == QUEUED
    now = json.loads(row["next_line"]) if queued and row.get("next_line") else row
    if not again and key(pressed) == key(now):
        if page_line and now is row and page_line != row.get("page_line"):
            _update(ledger.conn, row["id"], page_line=page_line)    # (the same line under a newer page's key)
        return out
    if not queued:
        _update(ledger.conn, row["id"], state=ASKED, why=None, tried=None, tried_at=None, item_id=None, next_line=None,
                asked_since=ledger.newest_job(), **pressed)
        return dict(out, state=ASKED, moved=True)
    back = key(pressed) == key(row)         # the line its job is for, pressed again: the later choice goes
    _update(ledger.conn, row["id"], next_line=None if back else json.dumps(pressed, ensure_ascii=False))
    return dict(out, moved=True, after=not back and _making(ledger, row["job_id"]))


def take_back(ledger, language, word, line_id):
    """The page's Undo of an ask whose card isn't made: the word's open ask, still on the line pressed, goes (DROPPED,
    TAKEN_BACK) -> True; one Connect has a job for goes through `take_next`, as a moved one (`next_line` with no line).
    False: its card is being made or is made, it was moved since, or it isn't the page's own (a review flag's)."""
    with ledger.transaction():
        row = open_ask_of(ledger, language, word)
        if row is None or row.get("ref") is not None or row["by"] not in (BY_JOURNEY, BY_ADD_NOW):
            return False
        now = json.loads(row["next_line"]) if row.get("next_line") else row
        if line_id not in (now.get("page_line"), now["line_id"]) or _making(ledger, row["job_id"]):
            return False
        if row["state"] == QUEUED:
            _update(ledger.conn, row["id"], next_line=json.dumps({"line_id": None}))
        else:
            _update(ledger.conn, row["id"], state=DROPPED, why=TAKEN_BACK, job_id=None)
    return True


def _making(ledger, job_id):
    """Has the job sent anything to Anki Miner (a batch it didn't refuse)? Until then it can be let go."""
    return job_id is not None and any(b["state"] != "refused" for b in ledger.batches(job_id))


def _take_line(ledger, swap_id):
    """(The caller holds the transaction.) The ask goes on from the line pressed since its job was made, as if just
    asked -> False when there is none."""
    got = ledger.conn.execute("SELECT next_line FROM swaps WHERE id = ?", (swap_id,)).fetchone()
    if not got or not got[0]:
        return False
    if json.loads(got[0])["line_id"] is None:                   # taken back (`take_back`): no card is asked any more
        _update(ledger.conn, swap_id, state=DROPPED, why=TAKEN_BACK, job_id=None, next_line=None)
        return True
    _update(ledger.conn, swap_id, state=ASKED, why=None, job_id=None, item_id=None, tried=None, tried_at=None,
            next_line=None, asked_since=ledger.newest_job(), **json.loads(got[0]))
    return True


def take_next(ledger, job):
    """Connect, before a swap's job starts and before its batch: the learner picked another line for the word meanwhile
    -> True: the job let go (`MOVED_ON`; its own troubles with it, never the episode's own job beside it) and the ask on
    the new line, in one write.
    False: nothing newer, or its card is being made (`_finish` swaps it after)."""
    from app.connect import ledger as ledger_mod
    ensure(ledger)
    with ledger.transaction():
        rows = _rows(ledger, "job_id = ? AND state = ? AND next_line IS NOT NULL", (job["id"], QUEUED))
        if not rows or _making(ledger, job["id"]):
            return False
        if not ledger.drop(job["language"], job["item_id"], MOVED_ON, job_id=job["id"]):    # (a step it stood in when
            #                                                                                 Connect ended)
            ledger.set_state(job["id"], ledger_mod.DROPPED, reason=MOVED_ON)
        return _take_line(ledger, rows[-1]["id"])


def undone_before(ledger, job):
    """UNDO-ASK: Connect, its batch just begun (from here on `take_back` refuses): did an Undo come since `take_next`?"""
    ensure(ledger)
    return any(_taken_back(r) for r in _rows(ledger, "job_id = ?", (job["id"],)))


def _moved_since(ledger, row):
    """(The caller holds the transaction.) Did the learner move the ask to another line since `row` was read?"""
    now = ledger.conn.execute("SELECT line_id, page_line, line, state FROM swaps WHERE id = ?", (row["id"],)).fetchone()
    return now is None or now[3] == DROPPED or tuple(now[:3]) != (row.get("line_id"), row.get("page_line"),
                                                                  row.get("line"))


def _int(value):
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _queue_drop(language, ref, why):
    if ref is None:
        return
    try:
        swap_queue.drop(language, str(ref), why)
    except Exception:
        log.warning("Swap: the swap queue's entry %s wasn't dropped (%s)", ref, why, exc_info=True)


def _queue_made(language, ref, note):
    if ref is None:
        return
    try:
        swap_queue.made(language, str(ref), int(note))
    except Exception:
        log.warning("Swap: the swap queue's entry %s wasn't marked made", ref, exc_info=True)


# --------------------------------------------------------------------------- #
# The line (the one seam until Kantan-SD's picker)
# --------------------------------------------------------------------------- #
def choose_line(language, word, avoid=(), reachable=None, skip_items=(), reading=None, used=None):
    """The word's other line -> (item id, line text), or None: **only the one picker's** (Kantan-SD's
    `sentences.choose`, over Generate's list, the one source of a word's sentences) — never one `sentences.same_line` finds in
    `avoid`, never an item of `skip_items`, only one `reachable(item id)` says Connect can cut, never one that holds
    another new word (SWAP-I1). Swap has no ranking or search of its own: no picker yet, or nothing it offers, is None
    (the swap waits, as for a word with one line)."""
    return _chosen(language, {(word, reading or "")}, avoid, None, set(skip_items or ()), reachable, used)


def _picker():
    """Kantan-SD's one picker (`app/connect/sentences.py`): the one seam Swap's choice goes through (a test hands
    None: no picker, the swap waits)."""
    return sentences


def _chosen(language, keys, avoid, files, bad, reachable, used=None):
    """The picker's best line for the word with no other new word (the picker's count) -> (item id, text), or None (no
    picker, nothing it can offer, an error, each line holding another new word: SWAP-I1)."""
    picker = _picker()
    if picker is None:
        return None

    def reach(item):
        return item is not None and item not in bad and (reachable is None or bool(reachable(item)))
    try:                                # a set phrase (SWAP-FIX): the library search looks for its run of words
        runs = sentences.phrase_runs(language, keys)
    except Exception:
        runs = {}
    # The score's line first, one asked (every line returned is read); one it can't use (a file outside the library:
    # no item; another new word in it) -> asked again for the best TOP of every line with none (`clean`). Today's path
    # answers whole the first time
    # ONE-LINE (Sonic, 2026-12-17): never a line another card of Connect's holds (`ledger.used_lines`: read here once,
    # or handed in by a caller asking for many words)
    if used is None:
        from app.connect import ledger as ledger_mod
        used = ledger_mod.used_lines(language)
    for top in (1, sentences.TOP):
        try:
            ranked = picker.choose(language, sorted(keys), never={k: set(avoid) for k in keys}, files=files,
                                   reach=reach, top=top, used=used, **({"runs": runs} if runs else {}),
                                   **({"clean": True} if top > 1 else {}))
        except Exception:
            log.info("Swap: the sentence picker didn't answer for a word; the swap waits", exc_info=True)
            return None
        for key in sorted(keys):
            for c in ranked.get(key) or ():
                if c.item_id is not None and c.item_id not in bad and not c.others and \
                        not sentences.same_line(c.text, avoid):
                    return c.item_id, c.text
        if not any(getattr(c, "cost", None) is not None for key in keys for c in ranked.get(key) or ()):
            return None                 # (not the score's: nothing more to ask for)
    return None


def _resolve_line_id(steps, language, text, word=None, line=None):
    """The learner's picked line -> (item id, its text), or None when it no longer exists (the item gone, its subtitle
    gone or re-timed past it; a line no longer in the book's text). `word`: the word it was picked
    for (`line_cue`); `line`: a book's line's text (its id `b<item>`: `book_line`)."""
    book = _parse_book_id(text)
    if book is not None:
        if not line:
            return None
        from app.connect import runner
        try:
            got = book_line(steps, language, book, line)
        except runner.Wait:
            raise                       # a store busy now: the ask waits for the next look, never another line
        except Exception:
            log.info("Swap: a picked book line couldn't be read", exc_info=True)
            return None
        return got if isinstance(got, tuple) else None
    got = line_cue(steps, language, text, word)
    if got is None and line and _parse_line_id(text):      # an online title's line, kept with the page's sentence
        from app.connect import runner
        try:
            found = online_line(steps, language, _parse_line_id(text)[0], line)
            return found and found[:2]
        except runner.Wait:
            raise
        except Exception:
            log.info("Swap: a picked transcript line couldn't be read", exc_info=True)
            return None
    return (got[0], got[1].text) if got else None


def online_line(steps, language, item_id, text):
    """ONLINE-LINE: the sentence `text` as an online title's line (a YouTube or bilibili transcript: `online.is_online`)
    -> (item id, `text`, its start in ms: the transcript keeps whole seconds), None when the item isn't one (Netflix and
    Disney+ keep the time path: their lines are the file's own cues), or its transcript doesn't say it now. The page's own
    reader of its times (`cues.timeline`). Connect's job finds where the video says it (`online.heard_at`). A busy store
    raises `runner.Wait`."""
    from app import cues, settings_manager, zh_script
    from app.connect import online, runner
    item = runner.row_of(steps, language, item_id)
    if not text or not online.is_online(item) or item["source_type"] in online.BROWSER_SITES:
        return None
    path = steps.subtitle(language, {"id": 0, "item_id": item_id})
    if not path or not os.path.isfile(path):
        return None
    script = zh_script.effective(language, settings_manager.load_settings().get("zh_script"))
    found = cues.timeline(path, language, script).line(text)
    return None if found is None else (item_id, text, found[0])


def _read_now(steps, language, text):
    """Raises when the file of the line id `text` can't be read just now (the library busy, the file held open): its
    line isn't gone then, and the ask stays for the next look."""
    got = _parse_line_id(text)
    path = steps.subtitle(language, {"id": 0, "item_id": got[0] if got else _parse_book_id(text)})
    if path and os.path.isfile(path):
        with open(path, "rb"):
            pass


def line_cue(steps, language, text, word=None):
    """A line id (`line_id()`'s form) -> (item id, its `cues.Cue`, the subtitle it is in), or None when it no longer
    exists — the one way a picked line is found: Swap's (`_resolve_line_id`) and the journey's clip (`clips.cut`).
    The cue at the id's own start, else the nearest within 5 ms (a subtitle re-timed a little); two that start
    together (two speakers at once) share one id: `word`, the word the line was pressed for, tells them apart
    (`_pressed`)."""
    got = _parse_line_id(text)
    if got is None:
        return None
    item_id, ms = got
    try:
        subtitle = steps.subtitle(language, {"id": 0, "item_id": item_id})
        if not subtitle or not os.path.isfile(subtitle):
            return None
        from app import cues
        from app.cues import seconds
        near = []
        for cue in cues.read(subtitle, language):
            off = abs(int(round(seconds(cue.start) * 1000)) - ms)
            if off <= 5:
                near.append((off, cue))
        if near:
            least = min(off for off, _cue in near)
            return item_id, _pressed([cue for off, cue in near if off == least], language, word), subtitle
    except Exception:
        log.info("Swap: a picked line couldn't be read", exc_info=True)
    return None


def _pressed(same, language, word):
    """Of the cues at one start (in the file's order) the line pressed. With `word` (the door's, a swap's: the list's
    word, its dictionary form) the first the analyzer reads it in — 読む in 読んでない, never 本 inside 日本 — else the
    first that writes it (a set phrase the tokenizer reads as parts), else the first. With none (the page's ▶ asks a
    clip by its id alone) the one that ends last: its span holds every voice said then (E-JOURNEY 3)."""
    if len(same) == 1:
        return same[0]
    if not word:
        return max(same, key=lambda cue: cue.end)       # (the first of those that end together)
    texts = [cue.text or "" for cue in same]
    try:
        from app import analyzer
        if language == "zh":            # the list's words are in the learner's script: the lines read in it too
            from app import settings_manager, zh_script
            script = zh_script.effective(language, settings_manager.load_settings().get("zh_script"))
            texts = [zh_script.convert(t, script) for t in texts]
            tokenize = analyzer.ChineseTokenizer().tokenize
        else:
            tokenize = analyzer.JapaneseTokenizer().tokenize
        for cue, t in zip(same, texts):
            if any(word in (token[0], token[3]) for token in tokenize(t)):
                return cue
    except Exception:
        log.info("Swap: the words of a line pressed couldn't be read", exc_info=True)
    return next((cue for cue, t in zip(same, texts) if word in t), same[0])


# --------------------------------------------------------------------------- #
# The old card's line
# --------------------------------------------------------------------------- #
def _old_lines(ledger, row, anki=None):
    """The old card's sentence(s): Connect's record of the note (`outcomes`), else the note's Sentence field in Anki (a
    card Connect didn't make); [] when neither has one (a deleted card Connect didn't make), None when Anki can't be read
    now: the swap then waits for a look that can (never a new card with nothing to avoid)."""
    out = []
    note = row.get("old_note")
    if note is not None:
        out = [r[0] for r in ledger.conn.execute("SELECT sentence FROM outcomes WHERE note_id = ? AND outcome = 'made' "
                                                 "AND sentence IS NOT NULL", (int(note),)) if r[0]]
        if not out and anki is None:
            return None
        if not out:
            try:
                for info in anki.notes([int(note)]) or ():
                    fields = info.get("fields") or {}
                    names = sorted(fields, key=lambda n: (n.lower() != "sentence", n))
                    for name in names:
                        low = name.lower()
                        if "sentence" in low and not any(x in low for x in ("audio", "furigana", "translat", "hint")):
                            value = fields[name].get("value") if isinstance(fields[name], dict) else fields[name]
                            if value:
                                out.append(value)
                                break
            except Exception:
                log.info("Swap: the old card's sentence couldn't be read from Anki", exc_info=True)
                return None
    return out


def _line_now(ledger, note, lines):
    """The line the card `note` holds now, for a line the learner picked: Connect's newest record of it (an in-place
    swap's; its Undo gives the one before back) -> [line]; `lines` (`_old_lines`) for a card Connect didn't make. A line
    the card left is the learner's to pick again; Swap itself never goes back to one (`_avoid`)."""
    got = None if note is None else ledger.conn.execute(
        "SELECT sentence FROM outcomes WHERE note_id = ? AND outcome = 'made' AND sentence IS NOT NULL ORDER BY job_id DESC, "
        "rowid DESC LIMIT 1", (int(note),)).fetchone()
    return [got[0]] if got and got[0] else lines


def _avoid(ledger, row, anki=None):
    """Every line the swap's new card must not be cut from: its old card's, those of the other asks of the same word
    still open (one new card serves them all), and every line a made swap of the word moved away from (Kyou-DW 3: a
    line swapped away from — a deleted card's *Only in this sentence*, a Bad card, a ⇄ — is never used for the word
    again; an undone swap gives its line back) -> a list, or None while one of them can't be read."""
    out = []
    rows = [row] + [r for r in _rows(ledger, "language = ? AND word = ? AND state IN (?, ?) AND id != ?",
                                     (row["language"], row["word"], ASKED, WAITS, row["id"])) if _same_word(r, row)]
    for r in rows:
        lines = json.loads(r["avoid"]) if r.get("avoid") else _old_lines(ledger, r, anki)
        if lines is None:
            return None
        out += [x for x in lines if x not in out]
    for r in _rows(ledger, "language = ? AND word = ? AND state = ? AND id != ? AND avoid IS NOT NULL",
                   (row["language"], row["word"], MADE, row["id"])):
        if _same_word(r, row):
            out += [x for x in json.loads(r["avoid"]) if x not in out]
    return out


# --------------------------------------------------------------------------- #
# Connect's look (the runner calls it before its jobs and after a swap's job)
# --------------------------------------------------------------------------- #
def look(steps, ledger, language, store_id=None, anki=None, files=None):
    """One look: the swaps whose job ended finished (`_finish`), the swap queue's new entries asked (`make_card`), each
    ask turned into a job (`_start`), the old cards' tags written where they wait. Never raises: a swap that can't go
    now is looked at again. -> {"queued", "made", "waits", "dropped"} counts."""
    out = {"queued": 0, "made": 0, "waits": 0, "dropped": 0}
    entries = _entries(language)
    waiting = [e for e in (entries or {}).values() if e.get("state") == swap_queue.WAITING]
    if not waiting and not ledger.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'"
                                               ).fetchone():
        return out                          # nothing ever asked: an idle look writes nothing (S19)
    ensure(ledger)
    _purge_kept()
    anki = anki if anki is not None else _anki(steps)
    _follow(ledger, language, entries)
    for row in _rows(ledger, "language = ? AND state = ?", (language, QUEUED)):
        try:
            _finish(ledger, language, row, out, anki=anki)
        except Exception:
            log.warning("Swap: swap %s wasn't finished this look", row["id"], exc_info=True)
    _put_back(anki, ledger, language, out)
    state_of = None
    for entry in waiting:
        try:
            state_of = state_of or states(language)
            got = make_card(language, entry.get("word"), old_note=entry.get("note"), old_card=entry.get("card"),
                            line_id=entry.get("line_id"), ref=entry.get("id"), ledger=ledger, wake=False,
                            state_of=state_of)
            out["dropped"] += int(got["new"] and got["state"] == DROPPED)
        except Exception:
            log.warning("Swap: a swap queue entry wasn't read (%s)", entry.get("id"), exc_info=True)
    try:
        take_chosen(ledger, language, _chosen_carded(ledger, language))
    except Exception:
        log.warning("Swap: the sentences chosen for words with a card weren't read this look", exc_info=True)
    count = files                           # the library's file count, read once a look (when a wait needs it)
    generated = False                       # ... and the last Generate's time (one stat a look, NEEDS-FIX)
    for row in _rows(ledger, "language = ? AND state IN (?, ?)", (language, ASKED, WAITS)):
        if row["state"] == WAITS:
            if count is None:
                count = _file_count(language) if files is None else files
            if generated is False:
                generated = _generated_at()
            if not _due(row, count, generated):
                continue
        try:
            state_of = state_of or states(language)
            _start(steps, ledger, language, row, store_id, anki, out, count, state_of)
            _ended_at_once(ledger, language, row)
        except Exception:
            log.warning("Swap: swap %s wasn't started this look", row["id"], exc_info=True)
    if out["made"]:
        _follow(ledger, language, _entries(language))  # a swap taken back while its job ran: never tagged
    _tag_waiting(ledger, language, anki, flag=_swap_flag)
    _find_pairs(ledger, language, anki)
    return out


def kept_folder():
    """Where an in-place swap keeps the old clip and picture it replaced (`sentence_audio.replace`'s `keep_dir`)."""
    from app.cli.verbs import _connect_folder
    return os.path.join(_connect_folder(), KEPT_DIR)


_PURGED = {}                    # kept_folder() -> when this process last purged it (`_purge_kept`)
PURGE_EVERY_S = 12 * 60 * 60


def _purge_kept():
    """Decision 7: the kept copies go 30 days after they were written (the trash clock's rule and its one purge,
    `path_utils.cleanup_trash_async`, by each file's time: a copy is written, never moved, so its clock starts then);
    an Undo past it is refused (`TOO_OLD`). Never raises."""
    try:
        folder = kept_folder()
        if os.path.isdir(folder) and time.time() - _PURGED.get(folder, 0) >= PURGE_EVERY_S:
            _PURGED[folder] = time.time()           # a 30-day clock needs no look every few minutes
            from app import path_utils
            path_utils.cleanup_trash_async(folder, keep_prefix=KEEP_PREFIX)    # SWAP-KEEP: ✎'s kept for good
    except Exception:
        log.info("Swap: the kept copies weren't looked at this time", exc_info=True)


def _swap_flag():
    """The learner's Swap flag (`review_loop.move_flags`), read when an in-place swap puts its card back in reviews."""
    from app import settings_manager
    from app.connect import review_loop
    return review_loop.move_flags(settings_manager.load_settings())[review_loop.SWAP]


def _entries(language):
    """The swap queue's entries by id, or None when it can't be read (the look then follows nothing)."""
    try:
        return {str(e.get("id")): e for e in swap_queue.load(language)}
    except Exception:
        log.info("Swap: the swap queue couldn't be read this look", exc_info=True)
        return None


def _follow(ledger, language, entries):
    """The ledger follows the queue, the one record: an entry dropped (the reader: taken back, its sync undone) drops an
    ask not now a job's and a made one; an entry undone undoes a made one; a ledger outcome the queue didn't take (its
    write failed) is written to it again (a waiting entry: `make_card`'s look; a made one: here, `undone`). A swap
    whose job is running is followed when the job ends (Connect never stops a mining job)."""
    if not entries:
        return
    for row in _rows(ledger, "language = ? AND ref IS NOT NULL AND state != ?", (language, QUEUED)):
        e = entries.get(str(row["ref"]))
        if e is None:
            continue
        q = e.get("state")
        if q == swap_queue.DROPPED and row["state"] != DROPPED:
            _set(ledger, row["id"], state=DROPPED, why=e.get("why"))
        elif q == swap_queue.UNDONE and row["state"] != UNDONE:
            _set(ledger, row["id"], state=UNDONE)
        elif q == swap_queue.MADE and row["state"] == UNDONE:
            try:
                swap_queue.undone(language, str(row["ref"]))
            except Exception:
                log.warning("Swap: the swap queue's entry %s wasn't marked undone", row["ref"], exc_info=True)


def _anki(steps):
    url = getattr(steps, "url", None)
    if not url:
        return None
    return AnkiSwap(url)


def _file_count(language):
    try:
        from app import sentence_corpus
        return len(sentence_corpus.library_files(language))
    except Exception:
        return None


def _generated_at():
    """When the last Generate wrote the list the picker reads (`results/sentences.bin`, `sentence_score._table`'s
    file) -> its time (seconds since the epoch), or None (none written, unreadable): one stat."""
    try:
        from app.path_utils import get_user_file
        from app.sentence_table import TABLE_FILE
        return os.path.getmtime(os.path.join(get_user_file("results"), TABLE_FILE))
    except Exception:
        return None


def _due(row, count, generated=None):
    """A waiting ask is looked at again once RETRY_S has passed, the library holds another number of files, or a
    Generate wrote the list since it was last tried (`generated`: `_generated_at`'s time; NEEDS-FIX — a word the list
    now has lines for never waits 6 h for them)."""
    if row.get("why") == NO_DEFINITION:     # no other line helps a word Anki Miner's dictionary lacks: a press asks again
        return False
    if row.get("tried_at") is None:
        return True
    if count is not None and row.get("tried_files") is not None and count != row["tried_files"]:
        return True
    if generated is not None and generated > float(row["tried_at"]):
        return True
    return time.time() - float(row["tried_at"]) >= RETRY_S


def due(ledger, language):
    """SWAP-WHEN: would a `look` turn a swap into a job now? -> True for a swap queue entry not asked yet (a green flag
    a sync read), an ask not started (`ASKED`: the journey's ⇄, *Add now*, *Bad card*) or a waiting one whose time
    came (`_due`, without the library's file count: a stat of every file — a file the library gained reaches the
    picker's table only through a Generate, which `_generated_at` sees). Connect's run looks at a language with no
    open job for these alone (`runner.run`): one read of the queue's file, one pass over the language's swaps (a
    swap a row: never many), no write. A queue that can't be read is none (the look reads it at the next job)."""
    try:
        refs = {str(e["id"]) for e in swap_queue.waiting(language) if e.get("id") is not None}
    except swap_queue.Unreadable:
        refs = set()
    if not ledger.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'").fetchone():
        return bool(refs)                   # nothing asked yet: only the queue's entries
    ensure(ledger)
    rows = ledger.conn.execute("SELECT ref, state, tried_at, tried_files, why FROM swaps WHERE language = ?",
                               (language,)).fetchall()
    if refs - {str(ref) for ref, *_rest in rows if ref is not None}:
        return True
    if any(state == ASKED for _r, state, *_rest in rows) or _chosen_carded(ledger, language):
        return True
    for (job_id,) in ledger.conn.execute("SELECT job_id FROM swaps WHERE language = ? AND state = ? AND next_line IS "
                                         "NOT NULL", (language, QUEUED)).fetchall():
        if not _making(ledger, job_id):     # ASK-MOVE: moved to another line while its job waits (parked: no video)
            return True
    waits = [{"tried_at": t, "tried_files": f, "why": why} for _r, state, t, f, why in rows if state == WAITS]
    if not waits:
        return False
    generated = _generated_at()
    return any(_due(row, None, generated) for row in waits)


def old_card_of(conn, language, word, current=None):
    """The card a press on `word` swaps — SWAP-KEEP, one rule for the journey's door (`door_routes._asked`) and
    `_start` (dup-a) -> its note id, or None: the newest card Connect made for the word that may still be in Anki
    (`deleted._newer_cards`: a card edited to another word is that word's); else (s2) the newest note the known sync
    reads as the word — a card of the learner's own, or another tool's — that Connect didn't make: the same letters,
    or in Japanese the same kana (`anki_match.fold_kana`). Connect's own card always wins. `current`: the sync's read
    (`anki_sync.note_words`, read here when None); no Anki call."""
    from app import anki_match
    from app.connect import deleted
    if current is None:
        from app import anki_sync
        current = anki_sync.note_words(language)
    notes = deleted._newer_cards(conn, language, {word}, current).get(word)
    if notes:
        return max(notes)
    fold = anki_match.fold_kana if language == "ja" else (lambda w: w)
    key = fold(word)
    own = sorted((n for n, w in (current or {}).items() if w == word or fold(w) == key), reverse=True)  # vet: ok — one pass over the sync's notes, only for a press with no card of Connect's
    if not own:
        return None
    made = {int(r[0]) for r in conn.execute(
        f"SELECT note_id FROM outcomes WHERE outcome = 'made' AND note_id IN ({','.join('?' * len(own[:500]))})",
        own[:500])} if deleted._has(conn, "outcomes") else set()
    return next((n for n in own if n not in made), None)


def _carded_since(steps, ledger, language, row, anki, out):
    """SWAP-KEEP dup-a: an *Add now* (or a ⇄ the door found no card for) whose word has a card now — made by a job after
    the press (its queued episode's), or the learner's own — is never a second card: on the card's own line the ask
    is done with that card (MADE, CARDED: no job, nothing to tag or undo); on another line it is a ⇄ on that card
    (`old_note`, by the journey: the setting decides, in place or one out, one in). -> the row to start, or None
    (done, or the card's line can't be read now: the next look)."""
    note = old_card_of(ledger.conn, language, row["word"])
    if note is None:
        return row
    lines = _old_lines(ledger, {"old_note": note}, anki)
    if lines is None:
        return None
    picked = _resolve_line_id(steps, language, row["line_id"], row["word"], row.get("line")) \
        if row.get("line_id") else None
    if picked is not None and lines and sentences.same_line(picked[1], _line_now(ledger, note, lines)):
        with ledger.transaction():
            if _moved_since(ledger, row):
                return None                 # ASK-MOVE: another line pressed meanwhile: the next look reads it
            _update(ledger.conn, row["id"], state=MADE, why=None, new_note=note, item_id=picked[0], line=picked[1],
                    kind=NEW_CARD, kind_why=CARDED, tagged=1, job_id=None)
        _queue_made(language, row["ref"], note)
        out["made"] += 1
        return None
    _set(ledger, row["id"], old_note=note, by=BY_JOURNEY, avoid=None, tried=None)     # (its lines read again; the
    return dict(row, old_note=note, by=BY_JOURNEY, avoid=None, tried=None)             # episodes refused as twins: again)


def _made_before(ledger, language, row, anki, out):
    """LEDGER-ASIDE: an ask from before a damaged ledger was set aside may have its card already, with no record of it
    (the ledger broke as the card was made) — and Anki takes a swap's second card. A card of Connect's for the word, made
    since the ask (a note's id is when it was made), is the ask's: the swap is done with it. -> True when it isn't to be
    started now (done, or Anki can't be read: the next look). No Anki call for any other ask."""
    from app.connect import deleted, runfile
    from app.connect.ledger import ASIDE_AT
    aside = _meta(ledger, ASIDE_AT)
    if not aside:
        return False
    asked = _utc(row["at"])
    if row.get("ref"):                  # its record lost, a flag's ask is read from the queue again, as new
        asked = min([asked] + [_utc(e["queued"]) for e in [(_entries(language) or {}).get(str(row["ref"]))]
                               if e and e.get("queued")])
    if asked > _utc(aside):
        return False
    if anki is None:
        return True
    since = int(asked.timestamp() * 1000)
    try:
        from app import settings_manager
        read = tidy.card_word_of(settings_manager.load_settings(), language)
        new = sorted(n for n in anki.find_notes(f'"tag:{runfile.TAG_PREFIX}*"') if n >= since and n != row.get("old_note"))
        infos = [n for n in anki.notes(new) or () if isinstance(n, dict) and n.get("noteId")] if new else []
    except Exception:
        log.info("Swap: Anki couldn't be looked in for swap %s's card", row["id"], exc_info=True)
        return True
    words = [w for w in (row["word"], row.get("card_word")) if w]
    note = next((int(n["noteId"]) for n in infos for now in [read(n)] if now and any(     # vet: ok — one or two words
        now == w or deleted._same_word(now, w, None, row.get("reading"), language) for w in words)), None)
    if note is None:
        return False
    # (no old card on record: it may be its episode's own card, never this ask's Undo to delete, as `_carded_since`)
    own = {} if row.get("old_note") else {"kind_why": CARDED, "tagged": 1}
    with ledger.transaction():
        if _moved_since(ledger, row):
            return True
        _update(ledger.conn, row["id"], state=MADE, why=None, new_note=note, kind=NEW_CARD, job_id=None, **own)
    _queue_made(language, row["ref"], note)
    out["made"] += 1
    return True


def _utc(text):
    """The ledger's stamp (UTC, `Z`) or the swap queue's (this PC's own time), to the second."""
    at = datetime.datetime.fromisoformat(text[:19])
    return at.replace(tzinfo=datetime.timezone.utc) if text.endswith("Z") else at.astimezone(datetime.timezone.utc)


def _start(steps, ledger, language, row, store_id, anki, out, count=None, state_of=None):
    from app.connect import ledger as ledger_mod
    if row.get("old_note") and any(r["old_note"] == row["old_note"] for r in _unrecorded(ledger, language)):
        return                              # its card isn't put back yet (`_put_back`): the next look
    if _made_before(ledger, language, row, anki, out):
        return
    if not row.get("old_note") and row.get("by") in (BY_ADD_NOW, BY_JOURNEY, BY_CHOSEN):
        row = _carded_since(steps, ledger, language, row, anki, out)
        if row is None:
            return
    state_of = state_of or states(language)
    own = json.loads(row["avoid"]) if row.get("avoid") else None
    if own is None:
        why = _dropped(state_of(row["word"], row.get("reading") or ""), row.get("by"))
        if why:                             # dropped as the card spells it: no Anki read for an ask that won't be made
            _set(ledger, row["id"], state=DROPPED, why=why)
            _queue_drop(language, row["ref"], why)
            out["dropped"] += 1
            return
        own = _old_lines(ledger, row, anki)
        if own is None:
            return                          # the old card's sentence can't be read now: the next look
        _set(ledger, row["id"], avoid=json.dumps(own, ensure_ascii=False))     # read once: never again at a later look
    # SWAP-FIX: one key for the card's word (Anki's ⇄ carries its spelling, no reading: 塊, フリをする) — the list's
    # row, the word as its old sentence reads it, read alone, a set phrase (`sentences.swap_key`); the known test, the
    # line, the job, its pick and `_finish` all ask by it
    word, reading = sentences.swap_key(language, row["word"], row.get("reading") or "", own)
    row = dict(row, avoid=json.dumps(own, ensure_ascii=False))     # (read once: `_avoid` takes them from here)
    if (word, reading) != (row["word"], row.get("reading") or ""):
        _set(ledger, row["id"], word=word, reading=reading, card_word=row.get("card_word") or row["word"])
        row = dict(row, word=word, reading=reading, card_word=row.get("card_word") or row["word"])
    why = _dropped(state_of(row["word"], row.get("reading") or ""), row.get("by"))
    if why:
        _set(ledger, row["id"], state=DROPPED, why=why)
        _queue_drop(language, row["ref"], why)
        out["dropped"] += 1
        return
    if any(_same_word(r, row) for r in _rows(ledger, "language = ? AND word = ? AND state = ? AND id != ?",
                                             (language, row["word"], QUEUED, row["id"]))):
        return                              # two greens for one word: the first's card serves both (`_finish`)
    avoid = _avoid(ledger, row, anki)
    if avoid is None:
        return                              # an old card's sentence can't be read now: the next look
    tried = json.loads(row["tried"]) if row.get("tried") else []
    asked_at = time.time()                  # (before the picker reads the list: a Generate meanwhile is newer, `_due`)
    picked = _resolve_line_id(steps, language, row["line_id"], row["word"], row.get("line")) \
        if row.get("line_id") else None
    refused = None
    if pressed(row):                        # CARD-SENT: the line pressed, or no card and why
        if picked is None:
            _read_now(steps, language, row["line_id"])      # (raises while it can't be read: the next look)
            refused = LINE_GONE
        elif sentences.same_line(picked[1], _line_now(ledger, row.get("old_note"), own)):
            refused = LINE_OWN
        elif tried.count(picked[0]) >= TRIES:
            refused = _line_why(ledger, language, row, picked[0])
        else:                               # (a line an earlier swap of the word left: the press wants it again)
            avoid = [x for x in avoid if not sentences.same_line(picked[1], [x])]
    elif picked is not None and (sentences.same_line(picked[1], avoid) or picked[0] in tried):
        picked = None                       # never the old card's line, even picked
    if picked is None and refused is None:
        def reachable(item):
            job = {"id": 0, "item_id": item, "kind": ledger_mod.SWAP}
            try:
                return bool(steps.video(language, job) or steps.reading(language, job))
            except Exception:
                return False
        picked = choose_line(language, row["word"], avoid, reachable, skip_items=tried, reading=row.get("reading"))
    if picked is None or refused:           # (why, said per word on Needs you: the picker's own answer, NEEDS-FIX)
        why = refused or sentences.why_none(language, (row["word"], row.get("reading") or ""), avoid, tried, reachable)
        if why == TRIED:
            why = _tried_why(ledger, language, row, tried)
        files = count if count is not None else _file_count(language)
        with ledger.transaction():
            if _moved_since(ledger, row):
                return                      # ASK-MOVE: another line pressed meanwhile: the next look starts from it
            _update(ledger.conn, row["id"], state=WAITS, why=why,
                    avoid=json.dumps(own if refused else avoid, ensure_ascii=False), tried_at=asked_at,
                    tried_files=files)
        out["waits"] += 1
        return
    item_id, text = picked
    kind, kind_why = _kind_of(ledger, row, anki)
    if kind is None:
        return                              # the old card can't be read now: the next look decides
    turned = _as_add_now(row) if kind_why == WORD_EDITED else {}
    with ledger.transaction():              # the job and its swap together: a job of kind swap never without its record
        if _moved_since(ledger, row):
            return                          # ASK-MOVE: another line pressed meanwhile: the next look starts from it
        job_id = ledger.queue_swap(language, item_id, row["word"], row.get("reading") or "", row["at"],
                                   store_id=store_id)
        if job_id is not None:
            _update(ledger.conn, row["id"], state=QUEUED, why=None, item_id=item_id, line=text, job_id=job_id,
                    avoid=json.dumps(avoid, ensure_ascii=False), kind=kind, kind_why=kind_why, **turned,
                    **({"answer": None} if row.get("answer") in WAITING_ANSWER else {}))  # SWAP-KEEP: the setting's
    if job_id is None:
        return                              # the episode has an open job: tried again after it
    out["queued"] += 1


def in_place_on(settings=None):
    """The learner's *Swap gives a card a better sentence* (`SETTING`): True = *Same card, new sentence*, False = *A new
    card* — True the default (decision 1; on since 3.0.18). A value that isn't True or False reads as the default
    (`DEFAULT_SETTINGS`, the one place it turns)."""
    from app import settings_manager
    if settings is None:
        settings = settings_manager.load_settings()
    value = (settings or {}).get(SETTING)
    return value if isinstance(value, bool) else settings_manager.DEFAULT_SETTINGS[SETTING] is True


def not_ours(settings=None):
    """The learner's *Cards Surasura didn't make* (`NOT_OURS`) -> SUSPEND (the default, SWAP-KEEP: a new card, theirs
    suspended) or SAME (✎ edited in place). A saved "new" or "ask" (SWAP-ASK's, retired by SWAP-KEEP) and anything not
    one of `NOT_OURS_CHOICES` read as SUSPEND: never SAME unpicked."""
    from app import settings_manager
    if settings is None:
        settings = settings_manager.load_settings()
    value = (settings or {}).get(NOT_OURS)
    return value if value in NOT_OURS_CHOICES else SUSPEND


def _ours_type(ledger, language):
    """The newest note Connect made in `language` (the ledger's `outcomes`) -> its id, or None: its note type is the
    one Connect's cards are made in (Anki Miner's, `fields.Mapping.note_type`), read with the old card in one call."""
    got = ledger.conn.execute("SELECT o.note_id FROM outcomes o JOIN jobs j ON j.id = o.job_id WHERE j.language = ? "
                              "AND o.outcome = 'made' AND o.note_id IS NOT NULL ORDER BY o.rowid DESC LIMIT 1",
                              (language,)).fetchone()
    return int(got[0]) if got and got[0] is not None else None


def _sentence_of(info):
    """A note's sentence field's value (notesInfo's shape): `Sentence`, else the first field named like a sentence that
    isn't its audio, furigana or translation (`_old_lines`' rule) — or None."""
    fields = info.get("fields") or {}
    for name in sorted(fields, key=lambda n: (n.lower() != "sentence", n)):
        low = name.lower()
        if "sentence" in low and not any(x in low for x in ("audio", "furigana", "translat", "hint")):
            value = fields[name].get("value") if isinstance(fields[name], dict) else fields[name]
            return value or ""
    return None


def _kind_of(ledger, row, anki, settings=None):
    """The swap's kind when its job is made (decision 10: a waiting swap follows the setting then) -> (kind, why):
    IN_PLACE only with the setting on, for the loop's flag or the journey's ⇄ (a *Bad card*'s card is gone: decision
    11; *Add now* has none), on a card Connect made (decision 6) whose sentence still holds Connect's line (`same_line`
    against its record: a card changed there by hand gets a new card, decision 5); else NEW_CARD with why. A card
    Connect didn't make (FS-1): the swap's own `answer` given on SWAP-ASK's card (retired), else *Cards
    Surasura didn't make* (`not_ours`) — SUSPEND / NEW (⏸, SWAP-KEEP): a new card, NOT_CONNECTS (the old one suspended
    once it is made: `_tag_waiting`); SAME (✎): in place when its note type is the one Connect's cards are made in
    (else NOT_FITS: ⏸). A new card where the setting says the
    same card always says why (s0: CARD_GONE, NO_SENTENCE_FIELD …). (None, None) while Anki can't be read now (the
    next look decides)."""
    if not in_place_on(settings) or row.get("by") not in (BY_SWAP, BY_JOURNEY) or not row.get("old_note"):
        return NEW_CARD, None
    made = [r[0] for r in ledger.conn.execute("SELECT sentence FROM outcomes WHERE note_id = ? AND outcome = 'made' "
                                              "AND sentence IS NOT NULL", (int(row["old_note"]),)) if r[0]]
    choice = None
    if not made:                            # FS-1: the swap's own answer (from before), else the setting's
        choice = row.get("answer") if row.get("answer") in (SAME, NEW) else not_ours(settings)
        if choice in (NEW, SUSPEND):
            return NEW_CARD, NOT_CONNECTS   # ⏸ (SWAP-KEEP): the new card made, `_tag_waiting` suspends this one
    if anki is None:
        return None, None
    ours = _ours_type(ledger, row.get("language")) if not made else None
    try:
        got = [n for n in anki.notes([int(row["old_note"])] + ([ours] if ours else [])) or ()
               if isinstance(n, dict) and n.get("noteId")]
    except Exception:
        log.info("Swap: the old card couldn't be read to choose the swap's kind", exc_info=True)
        return None, None
    info = next((n for n in got if int(n["noteId"]) == int(row["old_note"])), None)
    if info is None:
        return NEW_CARD, CARD_GONE          # deleted since the flag: nothing to rewrite (s0: said)
    if _another_word(ledger, row, info, settings):
        return NEW_CARD, WORD_EDITED        # edited to another word in Anki: never written over (nor taken: `_start`)
    try:                                    # a ⇄ on a card the learner put away: rewritten in place it would stay
        away = row.get("by") == BY_JOURNEY and put_away(anki, info, settings)      # suspended, never met — and
    except Exception:                       # Surasura never un-suspends it by itself
        log.info("Swap: the old card's state couldn't be read", exc_info=True)
        return None, None
    if away:
        return NEW_CARD, PUT_AWAY
    now = _sentence_of(info)
    if now is None:
        return NEW_CARD, NO_SENTENCE_FIELD  # a note type with no sentence field: not one Swap rewrites (s0: said)
    if not made:
        # rewritten in place only in the note type Connect's cards are made in (its fields are the ones the writer
        # names: `write_in_place` holds the same rule against the run's own mapping); none made yet: the write decides
        model = next((n.get("modelName") for n in got if ours and int(n["noteId"]) == ours), None)
        fits = model is None or info.get("modelName") == model
        return (IN_PLACE, None) if fits else (NEW_CARD, NOT_FITS)
    if not sentences.same_line(now, made):
        return NEW_CARD, HAND_EDITED
    return IN_PLACE, None


def put_away(anki, info, settings=None):
    """PRESS-POWER: did the learner put the note's card away — every card of it suspended with no flag (Sonic's table,
    2026-12-20: a bad sentence, so a new card may come)? Never one Surasura suspended or a leech (the known sync's own
    tags, `known_signal._never`, and a made swap's `SWAP_TAG`: it may come back by itself or by an Undo), nor a
    flagged one (the review loop's Ignore, Swap)."""
    from app.connect import known_signal
    never = {t[len("-tag:"):].lower() for t in known_signal._never(settings) if t.startswith("-tag:")}
    never.add(SWAP_TAG)
    if any(tag.lower() == t or tag.lower().startswith(t + "::") for tag in info.get("tags") or () for t in never):
        return False
    cards = [c for c in (anki.cards([int(c) for c in info.get("cards") or ()]) if info.get("cards") else ()) or ()
             if isinstance(c, dict) and c.get("cardId")]
    return bool(cards) and all(c.get("queue") == -1 and not c.get("flags") for c in cards)


def _another_word(ledger, row, info, settings=None):
    """Is the swap's old card (`info`, notesInfo's note: the caller's own read, no Anki call here) now another word —
    its Word edited by the learner in Anki since the card was made (棘 → 毒棘)? Its word now as the known sync reads
    it (`tidy.card_word_of`) against the swap's word and every word Connect made the note for, through the one same-word
    rule (`deleted._same_word`: the spelling its line wrote, a kana fold, the made word's reading, `anki_match.card_key`
    — 投げつける is still 投げ付ける). A word that can't be read, or a card that can't be judged, is no other word: as
    before (never raises: a look that can't judge goes on as it did)."""
    language, word = row.get("language"), row.get("word")
    if not language or not word:
        return False
    try:
        from app import settings_manager
        from app.connect import deleted
        if settings is None:
            settings = settings_manager.load_settings()
        now = tidy.card_word_of(settings, language)(info)
        if not now:
            return False
        made = ledger.conn.execute("SELECT word, orth, reading FROM outcomes WHERE note_id = ? AND outcome = 'made' "
                                   "AND word IS NOT NULL", (int(info["noteId"]),)).fetchall()
        return not any(now == w or deleted._same_word(now, w, orth, reading, language)
                       for w, orth, reading in [(word, None, row.get("reading")),
                                                (row.get("card_word"), None, None)] + made if w)
    except Exception:
        log.info("Swap: the old card's word couldn't be judged", exc_info=True)
        return False


def _as_add_now(row):
    """A swap whose old card is another word now (`_another_word`) -> the record's values that make it what the learner
    would have pressed had the door known: a journey ⇄ is *Add now* for the word (no old card: never suspended or
    tagged, and Junban places its card as an ask's, `asked_first`); the loop's flag stays that card's (the learner flagged it)."""
    return {"by": BY_ADD_NOW, "old_note": None, "old_card": None} if row.get("by") == BY_JOURNEY else {}


def in_place_row(ledger, job_id):
    """The in-place swap a job of kind `swap` is for (its `swaps` row, kind IN_PLACE, the job's own), or None — the
    runner's batch renders it instead of mining (`runner.Steps.swap_in_place`)."""
    if not ledger.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'").fetchone():
        return None
    ensure(ledger)
    rows = _rows(ledger, "job_id = ? AND state = ? AND kind = ?", (int(job_id), QUEUED, IN_PLACE))
    return rows[-1] if rows else None


def new_card_row(ledger, job_id):
    """AM-FIX: the simple swap a job of kind `swap` is for when it has an old card on record (its `swaps` row, the job's
    own, not in place), or None — the runner's batch makes its card beside the old one (`add_new_card`) when that card
    is of the note type Connect's cards are made in (`runner.Steps.swap_new_card`)."""
    if not ledger.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'").fetchone():
        return None
    ensure(ledger)
    rows = [r for r in _rows(ledger, "job_id = ? AND state = ?", (int(job_id), QUEUED))
            if r.get("kind") != IN_PLACE and r.get("old_note")]
    return rows[-1] if rows else None


# RR-FIX (A; Sonic's yes, 2026-12-10, a tester's Migaku `Notes` copied onto every swap's new card): the fields a new
# card beside its old one takes from it — those the card layout names (`Anki_Card_Layout_Spec.md` § 2 and § 6, the
# Lapis note type's) and every field Connect's mapping names (`_twin_keeps`). A field of the learner's own (`Notes`,
# `MigakuCardId`) stays on the old card only.
LAYOUT_FIELDS = frozenset((
    "Expression", "ExpressionFurigana", "ExpressionReading", "ExpressionAudio", "SelectionText", "MainDefinition",
    "DefinitionPicture", "Sentence", "SentenceFurigana", "SentenceAudio", "Picture", "Glossary", "Hint",
    "IsWordAndSentenceCard", "IsClickCard", "IsSentenceCard", "IsAudioCard", "PitchPosition", "PitchCategories",
    "Frequency", "FreqSort", "MiscInfo", "Patterns", "ExampleSentences"))


def _twin_keeps(mapping):
    named = {mapping.word, mapping.sentence, mapping.source, mapping.frequency_sort, mapping.quiet_mark,
             mapping.sound_mark} | set((mapping.fields or {}).values())
    return LAYOUT_FIELDS | {n for n in named if n}


def twin_fields(info, rendered, mapping):
    """AM-FIX: the simple swap's new card, made beside its old card of the same note type (`add_new_card`) -> {field:
    value}: the old card's own fields the layout or Connect's mapping names (`_twin_keeps`; any other field empty) —
    its word side (the word, its reading, definitions, word audio, pitch, with their media already in Anki) — with the
    sentence side `render` gave for the new line (`new_fields`, the full Swap's allow-list), the translation render's
    or none (never the old line's behind `MARK`), and the source render's (the new line's episode) where the old card
    held Anki Miner's source line or nothing (never over a ヒント)."""
    keeps, have = _twin_keeps(mapping), _values(info)
    out = {k: (v if k in keeps else "") for k, v in have.items()}
    out.update(new_fields(info, rendered, mapping))
    for name in {mapping.fields.get(r) for r in TRANSLATIONS} | {HINT}:
        if name and name in out and out[name].startswith(MARK):
            out[name] = ""
    source = mapping.source
    # RR-FIX (the MiscInfo guard; Sonic's yes, 2026-12-10): only over Anki Miner's own source line or nothing — never
    # over a ヒント /anki-miscinfo wrote there (the new card keeps it, as `new_fields`' own rule, decision 4)
    if source and source in out and str(rendered.get(source) or "").strip() and (
            not str(have.get(source) or "").strip() or MINER_SOURCE.match(have.get(source) or "")):
        out[source] = str(rendered[source])
    return out


def add_new_card(anki, info, rendered, mapping, tags):
    """AM-FIX: the simple swap's new card beside its old card (`twin_fields`), in Connect's deck (`mapping.deck`) with
    `tags` (the job's, as a mined card's) -> its note id. Anki Miner's `mine` can't make this one: its check before
    adding refuses a note whose first field another note of its note type holds — the old card — and its
    `allow_duplicate_cards` only narrows that to the deck (3.13 `services/anki_service.py` `_probe_duplicates`,
    `services/anki_note_builder.py` `build_note`; 3.5.0 the same, drilled). So the note is added here, holding the
    writer, never while you review, with the duplicate allowed (AnkiConnect `addNote`, `allowDuplicate`): the line's
    clip and picture stored first under their names (`rendered["named"]` / `files`), and taken back out when Anki
    refuses the note. A note of this job's already there (`tags[0]`, the job's own tag: an earlier try's `addNote` that
    went through, its answer lost) is the answer: never a second card. Raises sentence_audio.Reviewing, the writer's
    Busy, AnkiConnect's errors, ValueError (render gave no sentence, or a file its fields name can't be read: nothing
    written)."""
    from app.connect import sentence_audio
    fields = rendered.get("fields") or {}
    side = new_fields(info, fields, mapping)
    files = {os.path.basename(p): p for p in rendered.get("files") or ()}
    files.update(rendered.get("named") or {})
    named = sorted({m for v in side.values() for m in sentence_audio.media_in(v)})
    if not str(side.get(mapping.fields.get("sentence")) or "").strip() or \
            any(m not in files or not os.path.isfile(files[m]) for m in named):
        raise ValueError("render gave no sentence, or not the files it names")
    try:
        data = {}
        for name in named:
            with open(files[name], "rb") as f:
                data[name] = base64.b64encode(f.read()).decode("ascii")
    except OSError as e:
        raise ValueError(f"a file render named can't be read: {e}") from None
    values = twin_fields(info, fields, mapping)
    writer = anki.field_writer()
    if writer.reviewing():
        raise sentence_audio.Reviewing()
    with writer.writer(VERB):
        if writer.reviewing():
            raise sentence_audio.Reviewing()
        mine = tags[0] if tags else ""
        before = [int(n) for n in (anki.find_notes(f'"tag:{mine}"') if mine else ()) or ()
                  if int(n) != int(info.get("noteId") or 0)]
        word = values.get(mapping.word)             # (an episode's job tags all its cards: this word's alone)
        before = [int(n["noteId"]) for n in (anki.notes(before) if before else ()) or ()
                  if isinstance(n, dict) and n.get("noteId") and _values(n).get(mapping.word) == word]
        if before:
            return before[0]                        # an earlier try's note: its answer was lost, never a second card
        stored, sent = [], False
        try:
            for name in named:
                got = writer.store(name, data[name])
                got = got if isinstance(got, str) and got else name
                stored.append(got)
                if got != name:                     # Anki's name for it is the one written
                    values = {k: v.replace(name, got) for k, v in values.items()}
            note = {"deckName": mapping.deck, "modelName": info.get("modelName") or mapping.note_type,
                    "fields": values, "tags": [t for t in tags if t], "options": {"allowDuplicate": True}}
            sent = True
            return int(anki.add_note(note))
        except BaseException as e:
            if sent and getattr(e, "kind", None) == "offline":
                e.maybe_added = True                # no answer came: it may be in Anki, with its clip
            for name in stored:                     # stored for a note Anki didn't take: none left behind
                try:
                    if not writer.users(name):
                        writer.delete_media(name)
                except Exception:
                    log.info("Swap: a clip stored for a refused new card couldn't be taken out", exc_info=True)
            raise


def fall_back(ledger, row, why):
    """An in-place swap that can't rewrite its card makes a new card instead, said once (`why`: decisions 5, 6, 12, the
    word or note type; none when the card is gone) — never for a failed render (SWAP-FALLBACK: that is tried again, `runner.Steps.swap_in_place`)."""
    _set(ledger, row["id"], kind=NEW_CARD, kind_why=why)


def _values(info):
    return {k: (v.get("value") if isinstance(v, dict) else v) or "" for k, v in (info.get("fields") or {}).items()}


def new_fields(info, rendered, mapping):
    """The old card's new sentence side (SCOPE § 1) from `render`'s note (`rendered` {Anki field: value}) -> {field:
    value}: the sentence, its audio and picture (render's; a field render left out is emptied — a book's line has no
    picture); the sentence furigana emptied (Backfill's ふりがな refills it; AJT's colours of the old line never stay
    under a new sentence — a blank one too, so what Backfill writes
    there goes with its Undo); the translation render's when it gives one, else the old one kept behind `MARK`; the source
    field only while it holds what Anki Miner wrote (`MINER_SOURCE`), else a ヒント there kept behind `MARK`
    (Sonic's 54 a: never rewritten, never cleared). Never another field: the word's side, pitch, パターン / 例文,
    `Is*Card` (an allow-list)."""
    have = _values(info)
    out = {}
    for role in SENTENCE_SIDE:
        name = mapping.fields.get(role)
        if name and name in have:
            out[name] = str(rendered.get(name) or "")
    furigana = mapping.fields.get("sentence_furigana") or FURIGANA
    if furigana in have:
        out[furigana] = ""
    for name in {mapping.fields.get(r) for r in TRANSLATIONS} | {HINT}:
        if not name or name not in have:
            continue
        given = str(rendered.get(name) or "")
        if given.strip():
            out[name] = given
        elif have[name].strip() and not have[name].startswith(MARK):
            out[name] = MARK + have[name]
    source = mapping.source
    if source and source in have and source not in out and MINER_SOURCE.match(have[source] or "") \
            and str(rendered.get(source) or "").strip():
        out[source] = str(rendered[source])
    elif source and source in have and source not in out and have[source].strip() \
            and not MINER_SOURCE.match(have[source]) and not have[source].startswith(MARK):
        # FRICTION-SETTINGS (Sonic's 54 a, 2026-12-18): a ヒント written for the old line is kept behind `MARK`, as the
        # old translation is, so the hint run (/anki-miscinfo, the AI card fill: `hint_waits`) finds it first and
        # writes it fresh. Swap never writes its own words there (the 12-10 guard): the learner's text, marked
        out[source] = MARK + have[source]
    return out


def hint_waits(value):
    """Does a ヒント field's `value` wait for the hint run — empty, or the old line's kept behind `MARK` by a swap
    (`new_fields`)? The one rule the hint run's pickers read (FRICTION-SETTINGS, Sonic's 54 a)."""
    value = str(value or "").strip()
    return not value or value.startswith(MARK)


def first_met_tag(ledger, note, open_store):
    """Decision 15 (*it keeps what it came from*: the episode you learned it from) -> the tag naming the episode a card
    was first made from — `Surasura::first-met::<show>::s<season>e<episode>` (TAGS-118, PROVISIONAL; it replaced
    `surasura::learned::`): the show and place of the item its first card was made from (`library.source`,
    `runfile.source_tag`) — or None when the ledger or the store can't say (no tag, never a wrong one). A card mined
    since TAGS-118 carries it from its mining; this one is for a card made before, at its first in-place swap."""
    got = ledger.conn.execute("SELECT j.item_id FROM outcomes o JOIN jobs j ON j.id = o.job_id WHERE o.note_id = ? "
                              "AND o.outcome = 'made' ORDER BY o.job_id, o.rowid LIMIT 1", (int(note),)).fetchone()
    if got is None or got[0] is None or open_store is None:
        return None
    from app.connect import library, runfile
    try:
        store = open_store()
        if store is None:
            return None
        with store:
            found = library.source(store, int(got[0]))
    except Exception:
        log.info("Swap: the episode a card was first made from couldn't be read", exc_info=True)
        return None
    return (runfile.source_tag(runfile.FIRST_MET_PREFIX, *found) or None) if found else None


def _first_in_place(ledger, row, info):
    """Is this the card's first in-place swap (decision 15's tag written then, never changed after)? No other in-place
    swap of the note standing, and no first-met tag on it — nor the older `surasura::learned::`, which the rename
    turns into one (one its Undo took off is written again; one the learner took off stays off)."""
    from app.connect import runfile
    if any(str(t).lower().startswith((runfile.FIRST_MET_PREFIX.lower(), runfile.LEARNED_PREFIX))
           for t in info.get("tags") or ()):
        return False
    return not ledger.conn.execute("SELECT 1 FROM swaps WHERE old_note = ? AND kind = ? AND wrote IS NOT NULL AND "
                                   "state != ? AND id != ?",
                                   (int(row["old_note"]), IN_PLACE, UNDONE, int(row["id"]))).fetchone()


def _refills(language):
    """`sentence_audio.undo_all`'s `refills`: the readings Backfill is known to have written since a swap, by the
    first-touch journal (without the module: none known)."""
    def find(note, since_ms):
        try:
            from modules.junban import first_touch
        except ImportError:
            return {}
        return first_touch.filled(language, note, since_ms)
    return find


def written(anki, ledger, row):
    """Did the swap's job rewrite its card already, Connect ended before the batch was on record -> the note's id (only to
    be recorded: never written twice, never a second card), else None. The card still holds all the swap's own record
    wrote (but its `loose` furigana: Backfill's, or the learner's own): a sentence no outcome names yet, but no hand edit
    of it either."""
    from app.connect import sentence_audio
    rec = sentence_audio.record(ledger, row["wrote"]) if row.get("wrote") else None
    if rec is None or rec.get("state") != sentence_audio.DONE:
        return None
    note = int(row["old_note"])
    info = next((n for n in anki.notes([note]) or () if isinstance(n, dict) and n.get("noteId")), None)
    return note if info and sentence_audio.holds_written(info, rec, note) else None


def _unrecorded(ledger, language):
    """The swaps whose job ended with their card rewritten and never recorded (a swap once made, then dropped by the
    queue, is on record: `new_note`)."""
    return [r for r in _rows(ledger, "language = ? AND kind = ? AND wrote IS NOT NULL AND new_note IS NULL AND state IN "
                             "(?, ?, ?)", (language, IN_PLACE, ASKED, WAITS, DROPPED))
            if not r.get("job_id") or not any(o.get("outcome") == "made" for o in ledger.outcomes(r["job_id"]))]


def _put_back(anki, ledger, language, out):
    """Each card a job left rewritten but never recorded (Connect ended in between, and the job never went on: its video
    gone, the ask moved or dropped) put back as it was, before its ask goes on — else the new sentence, which no outcome
    names, reads as a hand edit (a second card) and no Undo knows it. A card whose reading was corrected by hand since is
    never put back over it: the swap is made with that card (`_keep_written`). One changed otherwise stays. Anki closed or
    busy, or you reviewing: at a later look, and the ask waits for it (`wrote` stands until then)."""
    from app.connect import sentence_audio
    for row in _unrecorded(ledger, language) if anki is not None else ():
        try:
            writer = anki.field_writer() if hasattr(anki, "field_writer") else anki
            got = sentence_audio.settle(writer, ledger, row["wrote"], verb=VERB, refills=_refills(language))
            if not got:
                kept = sentence_audio.undo_all(writer, ledger, [row["wrote"]], verb=VERB,
                                               refills=_refills(language))["kept"]
                got = sentence_audio.NOT_APPLIED if sentence_audio.NOT_APPLIED in kept.values() else None
            if got == sentence_audio.NOT_APPLIED:
                continue                        # the card open in Anki's editor: at a later look
            if written(anki, ledger, row) is None or not _keep_written(ledger, language, row, out):
                _set(ledger, row["id"], wrote=None)
        except Exception:
            log.info("Swap: swap %s's card wasn't put back this look", row["id"], exc_info=True)


def _keep_written(ledger, language, row, out):
    """A rewritten card that stays as it is (its reading corrected by hand) put on record under the job that wrote it, so
    its sentence is known as the swap's -> False when no such job is found. The ask is made with that card; one moved to
    another line, or dropped, meanwhile goes on from it instead (that line in place, on the same card)."""
    from app.connect import ledger as ledger_mod
    from app.connect import sentence_audio
    note = int(row["old_note"])
    job = ledger.conn.execute(
        "SELECT id, item_id FROM jobs WHERE language = ? AND kind = ? AND words = ? AND id NOT IN (SELECT job_id FROM "
        "outcomes WHERE outcome = 'made') ORDER BY id = ? DESC, item_id IS ? DESC, id DESC LIMIT 1",
        (language, ledger_mod.SWAP, json.dumps([[row["word"], row.get("reading") or ""]], ensure_ascii=False),
         row.get("job_id") or 0, row.get("item_id"))).fetchone()
    if job is None:
        return False
    value = sentence_audio.record(ledger, row["wrote"])["notes"][str(note)]
    made = row["state"] in (ASKED, WAITS) and row.get("item_id") == job[1]
    with ledger.transaction():
        made = made and not _moved_since(ledger, row)
        ledger.record_outcomes(job[0], max([b["attempt"] for b in ledger.batches(job[0])] or [1]), [
            {"word": row["word"], "reading": row.get("reading") or "", "outcome": "made", "note_id": note,
             "sentence": row["line"] if made else _sentence_of({"fields": value})}])
        if made:
            _update(ledger.conn, row["id"], state=MADE, why=None, new_note=note, job_id=job[0])
        else:
            _update(ledger.conn, row["id"], wrote=None)
    if made:
        _queue_made(language, row["ref"], note)
        out["made"] += 1
    return True


def write_in_place(anki, ledger, row, rendered, mapping, keep_dir, learned=None, sentence=None):
    """The in-place swap's one write (the field writer's replace mode, `sentence_audio.replace`): the old card's
    sentence side rewritten from `render`'s note (`rendered` {"fields", "files"}), only while each field still holds
    what was read here, its old media kept in `keep_dir` first, tagged `SWAP_TAG` -> (IN_PLACE, the note id), or
    (NEW_CARD, why) when the card can't be rewritten (gone, its sentence changed by hand since the look), (None,
    NOT_APPLIED) when Anki didn't keep the write (the note open in its editor: tried again), or (RENDER_AGAIN, None)
    when render's note can't be written (no sentence, a clip it didn't hand over: rendered again). `learned`: the card's
    first-episode tag (`first_met_tag`), put on with the write at its first in-place swap only (a card made before
    TAGS-118), and taken off by that swap's Undo (the writer's record holds it). `sentence` (TAGS-118): the sentence
    tag of the episode the new line is cut from (`runfile.card_tags`), put on with the write, every other sentence tag
    taken off with it — None (the store couldn't say): the old one off all the same, no tag rather than a wrong one;
    that swap's Undo puts them back. The learner's own tags are never touched."""
    from app.connect import runfile
    from app.connect import sentence_audio
    note = int(row["old_note"])
    writer = anki.field_writer() if hasattr(anki, "field_writer") else anki
    settled = sentence_audio.settle(writer, ledger, row["wrote"], refills=_refills(row["language"])) \
        if row.get("wrote") else None   # a write a kill or an error stopped is put back first
    if settled == sentence_audio.NOT_APPLIED:
        return None, NOT_APPLIED        # not kept, tried again
    if settled == sentence_audio.DONE:
        return IN_PLACE, note           # its reading corrected by hand since: that write finished, never put back
    info = next((n for n in writer.notes([note]) or () if isinstance(n, dict) and n.get("noteId")), None)
    if info is None:
        return NEW_CARD, CARD_GONE
    if _another_word(ledger, row, info):
        return NEW_CARD, WORD_EDITED
    made = [r[0] for r in ledger.conn.execute("SELECT sentence FROM outcomes WHERE note_id = ? AND outcome = 'made' "
                                              "AND sentence IS NOT NULL", (note,)) if r[0]]
    if not made:                            # SWAP-ASK: a card Connect didn't make, answered *Same card*: only in the
        if info.get("modelName") != mapping.note_type:  # note type the run's fields are named in (AM-FIX's own rule)
            return NEW_CARD, NOT_FITS
    elif not sentences.same_line(_sentence_of(info) or "", made):
        return NEW_CARD, HAND_EDITED
    new = new_fields(info, rendered.get("fields") or {}, mapping)
    have = _values(info)
    files = {os.path.basename(p): p for p in rendered.get("files") or ()}
    files.update(rendered.get("named") or {})          # the line's names (`media_names.by_line`): what is stored
    named = [m for v in new.values() for m in sentence_audio.media_in(v)]
    if not str(new.get(mapping.fields.get("sentence")) or "").strip() or             any(m not in files or not os.path.isfile(files[m]) for m in named):
        return RENDER_AGAIN, None               # render gave no sentence, or a clip it didn't hand over: never written
    media = {m: files[m] for m in named}
    if not made:                            # SWAP-KEEP ✎ on a card Surasura didn't make: its backup kept for good
        keep_dir = _keep_for_good(keep_dir, note, info)
    first = (learned,) if learned and _first_in_place(ledger, row, info) else ()
    first += (sentence,) if sentence else ()
    try:
        got = sentence_audio.replace(writer, ledger, note, new, {f: have[f] for f in new}, media=media,
                                     keep_dir=keep_dir, tag=SWAP_TAG, by=BY_SWAP, verb=VERB, extra=first,
                                     drop=(runfile.SENTENCE_PREFIX,),     # the old one off, even with no new
                                     on_record=lambda rid: _set(ledger, row["id"], wrote=rid),   # before Anki
                                     loose=(mapping.fields.get("sentence_furigana") or FURIGANA,))  # Backfill's after
    except BaseException as e:
        if getattr(e, "sentence_audio_id", None):
            _set(ledger, row["id"], wrote=e.sentence_audio_id)     # its record: settled when it is tried again
        raise
    if got.get("id"):
        _set(ledger, row["id"], wrote=got["id"])    # tagged with its fields; `_tag_waiting` puts it back in reviews
        return IN_PLACE, note
    why = (got.get("skipped") or {}).get(note)
    _set(ledger, row["id"], wrote=None)         # its record closed undone: nothing of it on the card
    if why == sentence_audio.NOT_APPLIED:
        return None, NOT_APPLIED
    return NEW_CARD, {sentence_audio.CHANGED: HAND_EDITED, sentence_audio.GONE: CARD_GONE}.get(why, NO_SENTENCE_FIELD)


def _keep_for_good(keep_dir, note, info):
    """SWAP-KEEP: the kept folder of an ✎ write on a card Surasura didn't make — `<keep_dir>/keep-<note>-<time>/`, which
    `_purge_kept` never purges (its Undo is never TOO_OLD) — with the note's every field and tag as read before the
    write (`SNAPSHOT`: its dated copy; `path_utils.backup_to_trash` copies files, not Anki's notes), written first.
    -> the folder (the write's `keep_dir`). Raises OSError: no write without its backup."""
    folder = os.path.join(keep_dir, f"{KEEP_PREFIX}{int(note)}-{datetime.datetime.now():%Y%m%d-%H%M%S-%f}")
    os.makedirs(folder, exist_ok=True)
    snap = {"noteId": int(note), "modelName": info.get("modelName"), "fields": _values(info),
            "tags": list(info.get("tags") or ()), "at": _now()}
    tmp = os.path.join(folder, SNAPSHOT + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(snap, f, ensure_ascii=False, indent=1)
    os.replace(tmp, os.path.join(folder, SNAPSHOT))
    return folder


def _finish(ledger, language, row, out, state_of=None, anki=None):
    from app.connect.ledger import OPEN
    job = ledger.job_by_id(row["job_id"]) if row.get("job_id") else None
    if job is not None and job.get("state") in OPEN:
        if row.get("next_line"):
            take_next(ledger, job)          # ASK-MOVE: its job let go; this look asks again from the newer line
        return
    if job is not None:
        _failed_lines_over(ledger, language, row)
    note = None
    if job is not None:
        for o in ledger.outcomes(job["id"]):
            if o.get("outcome") == "made" and o.get("note_id") and o.get("word") == row["word"]:
                note = int(o["note_id"])
    if note is not None:
        # another ask of the same word shares its card, unless the card's line is that ask's own old card's, or can't be
        # read now (it then gets its own job: never the same line)
        twins = [row]
        for r in _rows(ledger, "language = ? AND word = ? AND state IN (?, ?) AND id != ?",
                       (language, row["word"], ASKED, WAITS, row["id"])):
            if pressed(r) and r["line_id"] != row.get("line_id"):
                if _same_word(r, row) and row.get("kind") != IN_PLACE:      # its line is still to come: this card's ⇄ now
                    with ledger.transaction():
                        if _rows(ledger, "id = ? AND state IN (?, ?)", (r["id"], ASKED, WAITS)):    # (not taken back since)
                            _update(ledger.conn, r["id"], state=ASKED, why=None, old_note=note, by=BY_JOURNEY, avoid=None)
                continue
            if row.get("kind") == IN_PLACE and r.get("old_note") != row.get("old_note"):
                continue                    # an in-place card is its own old card's: never another card's swap
            lines = json.loads(r["avoid"]) if r.get("avoid") else _old_lines(ledger, r, anki)
            if _same_word(r, row) and lines is not None and not sentences.same_line(row.get("line") or "", lines):
                twins.append(r)
        for r in twins:
            own = {"kind_why": row.get("kind_why")} if r["id"] == row["id"] else {}
            own["wrote"] = row.get("wrote")             # a twin of an in-place swap (the same card): one write, one Undo
            with ledger.transaction():
                if r["id"] != row["id"] and _moved_since(ledger, r):
                    continue                # ASK-MOVE: a line pressed on that ask meanwhile: its own card's, next look
                later = ledger.conn.execute("SELECT next_line FROM swaps WHERE id = ?", (r["id"],)).fetchone()[0]
                _update(ledger.conn, r["id"], state=MADE, why=None, new_note=note, job_id=row["job_id"],
                        item_id=row["item_id"], line=row["line"], kind=row.get("kind"), next_line=None, **own)
                if later and json.loads(later)["line_id"]:      # ASK-MOVE: pressed while the card was made: now a ⇄ of that very card
                    _ask_after(ledger, r, note, json.loads(later))
            _queue_made(language, r["ref"], note)
            out["made"] += 1
        return
    why = _dropped((state_of or states(language))(row["word"], row.get("reading") or ""), row.get("by"))
    if why:
        _set(ledger, row["id"], state=DROPPED, why=why)
        _queue_drop(language, row["ref"], why)
        out["dropped"] += 1
        return
    # no card cut from that episode (its lines were the old card's, sung, unsure; the job failed or was dropped):
    # another episode next look — after TRIES of them, the ask waits
    tried = (json.loads(row["tried"]) if row.get("tried") else []) + [row["item_id"]]
    # (a line pressed: that line again at a later look, TRIES in all, and why it has no card said from the first)
    why = _line_why(ledger, language, row, row["item_id"]) if pressed(row) else _tried_why(ledger, language, row, tried)
    state = WAITS if len(tried) >= TRIES or pressed(row) or why == NO_DEFINITION else ASKED
    why = why if state == WAITS else None
    with ledger.transaction():
        if _take_line(ledger, row["id"]):   # ASK-MOVE: a newer line pressed: that one next, none of the old one's tries
            return                          # (in the write that counts them: a press comes before it or after it)
        _update(ledger.conn, row["id"], state=state, why=why, tried=json.dumps(tried), job_id=None,
                tried_at=time.time() if state == WAITS else None)
    out["waits"] += int(state == WAITS)


def _ask_after(ledger, row, note, pressed):
    """The line pressed while `row`'s card was being made: a journey ⇄ of that card (`note`), asked in the write that
    records it made, so the press is never lost and the word keeps one card."""
    now = _now()
    ledger.conn.execute("INSERT INTO swaps (language, word, reading, old_note, line_id, line, page_line, by, state, at, "
                        "updated_at, card_word, asked_since) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (row["language"], row["word"], row.get("reading") or "", note, pressed["line_id"], pressed["line"],
                         pressed["page_line"], BY_JOURNEY, ASKED, now, now, row.get("card_word"), ledger.newest_job()))


def _tried_why(ledger, language, row, tried):
    """#817: why the episodes tried made no card from the word — NO_DEFINITION when Anki Miner's dictionary has no
    entry for it (its answer in a tried episode, or in any two: `Ledger.uncardable`, after which no pick sends it), else
    NOT_FOUND when it couldn't find it in a tried episode's line, else TRIED (the lines were the old card's, sung, unsure;
    a job that failed). A learner's press is answered by what Anki Miner said since it (`asked_since`), never by an
    older answer. Read only when the ask waits: one read of the tried episodes' answers each, one of the language's
    no-definition words."""
    def same(word, reading):
        return _same_word({"word": word, "reading": reading}, row)
    said, since = set(), row.get("asked_since")
    for item in dict.fromkeys(tried):
        answers = ledger.declined_outcomes(language, item) if since is None else ledger.declined_since(language, item, since)
        said |= {o for key, o in answers.items() if same(*key)}
    if NO_DEFINITION in said or since is None and any(same(*key) for key in ledger.uncardable(language)):
        return NO_DEFINITION
    return NOT_FOUND if NOT_FOUND in said else TRIED


def line_failed(said):
    """ASK-WHY: the why of a pressed line no card came from, for a reason said elsewhere already (`pick.REASONS`,
    `ledger.LEFT_WHY`, a job's own end); `line_said` reads it back. None: LINE_FAILED alone, never a guess."""
    return LINE_SAID + said if said else LINE_FAILED


def line_said(why):
    """The reason a why of `line_failed`'s holds, or None: any other why."""
    return why[len(LINE_SAID):] if isinstance(why, str) and why.startswith(LINE_SAID) else None


def names_a_card(why):
    """SAYS-SO: does a wait's `why` itself say that the word has a card (*No card yet* over it would be untrue)?"""
    from app.connect.ledger import LEFT_WHY
    return why in (sentences.ONE_LINE, LINE_OWN) or line_said(why) == LEFT_WHY["duplicate"]


def failed_alone(why):
    """Does a wait's `why` say no more than that its job failed (its failed ⇄'s own *Needs you* card says that)?"""
    from app.connect import runner
    return why in (TRIED, LINE_FAILED) or line_said(why) in (runner.MINE_FAILED, runner.CRASH_FAILED)


def _line_why(ledger, language, row, item_id):
    """CARD-SENT: why Connect made no card from the line pressed (its job on `item_id`): Anki Miner's answer
    (`_tried_why`), else the newest pick's own (`pick.REASONS`: the line gone, or another word's card's), else
    LINE_FAILED — with its reason (ASK-WHY, `line_failed`) wherever one is on record: the pick's, Anki Miner's other
    answers for the word (`ledger.LEFT_WHY`), what the job failed or was set aside with."""
    from app.connect import pick
    from app.connect.ledger import LEFT_WHY, _words
    why = _tried_why(ledger, language, row, [item_id])
    if why != TRIED:
        return why
    job, state, reason = next((r[:3] for r in ledger.conn.execute(      # (this word's newest: never another's on that line)
        "SELECT id, state, reason, words FROM jobs WHERE language = ? AND item_id = ? AND kind = 'swap' ORDER BY id DESC",
        (language, item_id)) if any(_same_word({"word": w, "reading": rd}, row) for w, rd in _words(r[3]) or ())),
        (None, None, None))
    said = [w["why"] for w in ((ledger.picked(job) or {}) if job else {}).get("left") or ()
            if w.get("word") == row["word"] and w.get("why")]
    own = next((ours for reason_, ours in (("line-gone", LINE_GONE), ("line-taken", LINE_TAKEN), ("only-line", LINE_OWN),
                                           ("line-unheard", LINE_UNHEARD))
                if pick.REASONS[reason_] in said), None)     # vet: ok — one word's reasons, one or two
    if own or said:
        return own or line_failed(said[0])
    answered = [LEFT_WHY[o["outcome"]] for o in (ledger.outcomes(job) if job else ())
                if o["outcome"] in LEFT_WHY and _same_word(o, row)]
    return line_failed(answered[-1] if answered else reason if state in ("failed", "skipped") else None)


def _tag_waiting(ledger, language, anki, flag=None):
    """The old cards of made swaps tagged `SWAP_TAG` (Swap's only write to them), under Anki's write lock and never while
    you review; Anki closed or busy: looked at again. A deleted old card: nothing to tag. An in-place swap (its tag
    written with its fields) from the loop's flag: its card back in your reviews — unsuspended, its Swap flag off
    (`flag()`: the learner's pick; decision 8) — a journey ⇄'s card was never out of them: nothing."""
    where = ("language = ? AND state = ? AND tagged = 0", (language, MADE))
    if anki is None or not _rows(ledger, *where):
        return
    try:
        with anki.writer(VERB):
            if anki.reviewing():
                return
            rows = _rows(ledger, *where)    # again under the lock: an Undo that held it may have undone one
            notes = sorted({int(r["old_note"]) for r in rows if r.get("old_note")})
            infos = [n for n in anki.notes(notes) if isinstance(n, dict) and n.get("noteId")] if notes else []
            info_of = {int(n["noteId"]): n for n in infos}
            have = set(info_of)
            back_flag, turned, take = None, set(), []
            for r in rows:
                if r.get("by") == BY_JOURNEY and r.get("kind") != IN_PLACE and r.get("took") is None and r.get(
                        "old_note") and int(r["old_note"]) in have and _another_word(ledger, r,
                                                                                    info_of[int(r["old_note"])]):
                    turned.add(int(r["old_note"]))      # edited to another word since its start: never taken
                    # (one an earlier look took — `took` — stands: its Undo puts it back)
                    _set(ledger, r["id"], kind_why=WORD_EDITED, **_as_add_now(r))
                    continue
                if r.get("kind") == IN_PLACE:
                    if r.get("by") == BY_SWAP and r.get("old_note") and int(r["old_note"]) in have:
                        if back_flag is None:
                            back_flag = flag() if callable(flag) else GREEN
                        _old_back(anki, r, keep_tag=True, flag=back_flag)
                    continue
                if r.get("by") == BY_JOURNEY and JOURNEY_TAKES_OLD:
                    take.append(r)
                elif (r.get("by") == BY_SWAP and LOOP_TAKES_OLD and r.get("kind_why") != WORD_EDITED
                      and r.get("old_note") and int(r["old_note"]) in have):
                    take.append(r)              # SWAP-GREEN c: a new card for the loop's flag, one out, one in
            if take:
                _take_old(anki, ledger, take, infos)
            have -= {int(r["old_note"]) for r in rows if r.get("kind") == IN_PLACE and r.get("old_note")} | turned
            if have:
                anki.add_tags(sorted(have), SWAP_TAG)
    except Exception:
        log.info("Swap: the old cards weren't tagged this look", exc_info=True)
        return
    for r in rows:
        _set(ledger, r["id"], tagged=1)


def _take_old(anki, ledger, rows, infos):
    """The old cards of made swaps out of reviews (one out, one in: a journey ⇄'s, and the loop's flag with *A new
    card*, SWAP-GREEN c), under the caller's write lock: each row's cards in reviews now are added to its record first
    (`took`: a retry after a failed write keeps the cards it suspended), then suspended through Junban's door — one
    cardsInfo and one suspend for every row of the look. A card the learner had suspended or buried isn't taken, so
    Undo leaves it as it was (the swap's own Undo gives back only `took`: lead ruling (a), SWAP-KEEP 12-17)."""
    cards_of = {int(n["noteId"]): [int(c) for c in n.get("cards") or ()] for n in infos}
    wanted = sorted({c for r in rows for c in cards_of.get(int(r["old_note"] or 0), ())})
    in_reviews = {int(c["cardId"]) for c in (anki.cards(wanted) if wanted else [])
                  if isinstance(c, dict) and c.get("cardId") and int(c.get("queue") or 0) >= 0}   # (suspended -1,
    out = set()                         # buried -2 / -3: the learner's — a suspend there would drop the bury for good)
    for row in rows:
        now = in_reviews & set(cards_of.get(int(row["old_note"] or 0), ()))
        took = sorted(set(_took(row)) | now)
        if row.get("took") is None or now - set(_took(row)):
            _set(ledger, row["id"], took=json.dumps(took))
            row["took"] = json.dumps(took)
        out |= set(took)
    out &= in_reviews                   # only what is in reviews now: a card taken before (suspended) or deleted since
    if out:                             # is never asked again (a deleted id fails the whole write, every row's tag)
        anki.suspend(sorted(out))


# --------------------------------------------------------------------------- #
# Anki
# --------------------------------------------------------------------------- #
class AnkiSwap(tidy.AnkiConnectTidy):
    """Swap's Anki: Tidy's adapter (reads, the writer, the package backup) plus tags, unsuspend and the flag."""

    def field_writer(self):
        """The one field writer's Anki (`sentence_audio.AnkiConnectNotes`): an in-place swap's write and its Undo."""
        from app.connect import sentence_audio
        return sentence_audio.AnkiConnectNotes(self.url)

    def add_note(self, note):
        """AM-FIX: a simple swap's new card added beside its old card (`add_new_card`) -> its note id."""
        from app import anki_connect
        return anki_connect.invoke("addNote", self.url, note=note)

    def add_tags(self, note_ids, tag):
        from app import anki_connect
        anki_connect.invoke("addTags", self.url, notes=list(note_ids), tags=tag)

    def remove_tags(self, note_ids, tag):
        from app import anki_connect
        anki_connect.invoke("removeTags", self.url, notes=list(note_ids), tags=tag)

    def suspend(self, card_ids):
        """A journey ⇄'s old card out of reviews, through the app's one suspend door (Junban's `ankiconnect.suspend`,
        the shelf's adapter's too); a card Anki didn't take raises, so the look tries again."""
        from app import anki_connect
        from modules.junban import ankiconnect
        failures = (ankiconnect.suspend(self.url, card_ids) or ((), ()))[1]
        if failures:
            raise anki_connect.AnkiError(f"Anki didn't take suspend for {len(failures)}: {failures[0][1]}")

    def unsuspend(self, card_ids):
        from app import anki_connect
        anki_connect.invoke("unsuspend", self.url, cards=list(card_ids))

    def set_flag(self, card_ids, flag):
        """Every card's flag through the app's one flag writer (Junban's `ankiconnect.set_flags`: one `multi` per 150
        cards, each card's answer judged); a card Anki didn't take raises, so the Undo is tried again."""
        from app import anki_connect
        from modules.junban import ankiconnect
        failures = ankiconnect.set_flags(self.url, [(card, flag) for card in card_ids])[1]
        if failures:
            raise anki_connect.AnkiError(f"Anki didn't change the card's flag for {len(failures)}: {failures[0][1]}")


# --------------------------------------------------------------------------- #
# Undo
# --------------------------------------------------------------------------- #
def undo(anki, ledger, language, swap_id, open_store=None, ours=None, flag=GREEN, wrote=lambda: None):
    """One swap undone -> {"undone": True, "word"}: the new card removed with a backup (`tidy.run`, why "swap": a card
    you studied or changed stays — moved to a deck of your own too — `tidy.Refused`, and nothing here changes), then
    the old card as the swap found it (the loop's flagged card and the cards it took unsuspended, never another the
    learner had suspended or buried;
    its Swap flag off — `flag`, the learner's pick — `SWAP_TAG` gone; a journey ⇄'s: no flag; while another made
    swap keeps it out, none: `_old_back`), then
    the swap `undone` in the queue and the ledger together (the queue's write fails: neither changes, and a retry
    finishes it — the new card isn't deleted twice). `ours`: the deck Surasura shows for the language's new cards (`fields.surasura_deck`), handed to
    Tidy as an ordinary tidy hands it — a card with no home on record is Surasura's only there. `wrote()`: called once
    Anki's cards changed, whatever fails after (its sync is owed: `act_undo`). Refused (`Refused`)
    when it isn't made or is undone already (the queue's word first); Anki's Reviewing / Busy / errors, and a queue
    that can't be read or written, raise as Tidy's do."""
    ensure(ledger)
    rows = _rows(ledger, "id = ? AND language = ?", (int(swap_id), language))
    if not rows:
        raise tidy.Refused(GONE)
    row = rows[0]
    entry = _entry(language, row)
    if entry is not None and entry.get("state") == swap_queue.UNDONE and row["state"] != UNDONE:
        _set(ledger, row["id"], state=UNDONE)               # the ledger follows the queue (its write failed after)
        row["state"] = UNDONE
    if row["state"] == UNDONE:
        raise tidy.Refused(ALREADY)
    if row["state"] != MADE or not row.get("new_note") or (entry or {}).get("state") == swap_queue.DROPPED:
        raise tidy.Refused(NOT_MADE)
    if row.get("kind_why") == CARDED:
        raise tidy.Refused(NOT_SWAPPED)     # dup-a: the card its line already had — never deleted by this Undo
    if entry is not None and entry.get("state") == swap_queue.WAITING:
        _queue_made(language, row["ref"], row["new_note"])  # the queue's made write had failed: it takes it first
    if row.get("kind") == IN_PLACE:
        return _undo_in_place(anki, ledger, language, row, entry, open_store, wrote)
    others = _rows(ledger, "language = ? AND new_note = ? AND state = ? AND id != ?",
                   (language, row["new_note"], MADE, row["id"]))
    gone = not any(isinstance(n, dict) and n.get("noteId") for n in anki.notes([int(row["new_note"])]) or ())
    if not others and not row.get("tidy_id") and not gone:     # a card two greens share goes with the last of them;
        try:                                                    # one you deleted yourself: nothing to delete
            tidied = tidy.run(anki, ledger, language, [int(row["new_note"])], why=BY_SWAP, open_store=open_store,
                              ours=ours)
        except tidy.Refused as e:
            raise tidy.Refused(KEPT if e.say == tidy.ALL_KEPT else e.say) from None
        wrote()
        _set(ledger, row["id"], tidy_id=tidied.get("id"))   # a retry after the old card's write failed skips it
    with anki.writer(VERB):
        if anki.reviewing():
            raise tidy.Reviewing()
        row = _rows(ledger, "id = ?", (row["id"],))[0]     # again under the lock: a look in the gap may have taken it
        still = _rows(ledger, "language = ? AND old_note = ? AND state = ? AND id != ?",
                      (language, row["old_note"], MADE, row["id"]))
        journey = [r for r in still if r.get("by") == BY_JOURNEY]
        loop = row.get("by") != BY_JOURNEY      # the loop's moves (its flag, Bad card): the move's card + `took`
        took = sorted(set(_took(row)) - {c for r in still for c in _took(r)}) if loop else _took(row)
        back = _old_back(anki, row, keep_tag=bool(still), flag=flag, took=took,   # a card another made swap took
                         hold=bool(journey) if loop else bool(still), unflag=loop, move=loop)  # stays out: its own
        #                                                                         Undo gives it back
        wrote()
        with ledger.transaction():      # under the lock (a look never tags it again), the queue's write inside the
            _update(ledger.conn, row["id"], state=UNDONE)       # ledger's: either fails, neither changes
            if journey and back:        # a journey ⇄ still holds the old card out: these go back with its Undo
                _update(ledger.conn, journey[-1]["id"], took=json.dumps(sorted(set(back) | set(_took(journey[-1])))))
            if entry is not None:
                if swap_queue.undone(language, str(row["ref"])) is None:
                    raise RuntimeError(f"the swap queue's entry {row['ref']} isn't made: nothing was undone there")
    return {"undone": True, "word": row["word"]}


def _undo_in_place(anki, ledger, language, row, entry, open_store=None, wrote=lambda: None):
    """An in-place swap undone: the field writer's record put back (`sentence_audio.undo`: every old value, the old
    clip and picture stored again, the tag off — only while every field still holds what the swap wrote, else
    `CHANGED` and nothing changes; the card read again first — one Anki didn't change, its editor open, is
    `sentence_audio.NOT_APPLIED` and the swap stays as it was); the swap job's made outcome for the card marked `undone` (the card's line is its
    old one again for the deleted-card look and Swap's own avoid list); the card left in your reviews (decision 8);
    then the queue's entry `undone` with the ledger's row in one step (a retry after the queue's write failed finds the
    record undone already and only finishes); last, the store's made words: the card back under the item its line is
    from again (`_store_back`). A kept copy past its 30 days: `TOO_OLD`, nothing changes."""
    from app.connect import sentence_audio
    writer = anki.field_writer() if hasattr(anki, "field_writer") else anki
    rec = sentence_audio.record(ledger, row["wrote"]) if row.get("wrote") else None
    if rec is None:
        raise tidy.Refused(GONE)
    if rec.get("state") != sentence_audio.UNDONE:
        got = sentence_audio.undo_all(writer, ledger, [row["wrote"]], verb=VERB, refills=_refills(language))
        if got.get("refused") == sentence_audio.TOO_OLD:
            raise tidy.Refused(TOO_OLD)
        if sentence_audio.NOT_APPLIED in (got.get("kept") or {}).values():
            raise tidy.Refused(sentence_audio.NOT_APPLIED)      # open in Anki's editor: nothing closed, press again
        if got.get("kept") or not got.get("emptied"):
            raise tidy.Refused(CHANGED)
        wrote()
    with ledger.transaction():
        _update(ledger.conn, row["id"], state=UNDONE)
        ledger.conn.execute("UPDATE outcomes SET outcome = 'undone' WHERE job_id = ? AND note_id = ? AND outcome = "
                            "'made'", (int(row["job_id"]), int(row["new_note"])))
        if entry is not None and swap_queue.undone(language, str(row["ref"])) is None:
            raise RuntimeError(f"the swap queue's entry {row['ref']} isn't made: nothing was undone there")
    _store_back(ledger, row, open_store)
    return {"undone": True, "word": row["word"], "kind": IN_PLACE}


def rewritten(ledger, job_id):
    """The notes a swap job rewrote in place (its in-place swaps' old cards, written) -> [note id]: the runner records
    them under the job's item alone (`library.record_batch`'s `moved`) and hands them to Backfill as cards whose
    sentence is new (`run_named`'s `rewritten`: a studied card's ふりがな refilled)."""
    if not ledger.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'").fetchone():
        return []
    ensure(ledger)
    return sorted({int(r[0]) for r in ledger.conn.execute(
        "SELECT old_note FROM swaps WHERE job_id = ? AND kind = ? AND wrote IS NOT NULL AND old_note IS NOT NULL AND "
        "state != ?", (int(job_id), IN_PLACE, UNDONE))})


def _store_back(ledger, row, open_store):
    """An undone in-place swap's card recorded under the item of the line it shows again (the note's newest made
    outcome left, its first job's or an earlier swap's) and out of the swap job's (`library.record_batch`'s `moved`).
    Tidiness of the record (the word stays made either way, G1.3-4): a store that can't be written now is logged."""
    if open_store is None:
        return
    got = ledger.conn.execute("SELECT j.item_id, o.word, j.id FROM outcomes o JOIN jobs j ON j.id = o.job_id WHERE "
                              "o.note_id = ? AND o.outcome = 'made' ORDER BY o.job_id DESC LIMIT 1",
                              (int(row["new_note"]),)).fetchone()
    if got is None or got[0] is None:
        return
    try:
        from app.connect import library
        store = open_store()
        if store is None:
            return
        with store:
            library.record_batch(store, int(got[0]), {got[1]: [int(row["new_note"])]}, None, ledger.tag_id(got[2]),
                                 moved=[int(row["new_note"])])      # that job's batch, as its record named it
    except Exception:
        log.warning("Swap: the library's record of an undone swap's card wasn't moved back", exc_info=True)


def _entry(language, row):
    """The swap's queue entry, or None (an ask with no entry); raises when the queue can't be read (an Undo then
    changes nothing: it can't keep the one record)."""
    if row.get("ref") is None:
        return None
    return next((e for e in swap_queue.load(language) if str(e.get("id")) == str(row["ref"])), None)


def _took(row):
    return [int(c) for c in json.loads(row["took"])] if row.get("took") else []


def _old_back(anki, row, keep_tag=False, flag=GREEN, took=None, hold=False, unflag=None, move=False):
    """The old card back as the swap found it, `SWAP_TAG` gone -> the suspended cards it puts back. `took` None (an
    in-place swap from the loop's flag, at its look: its new sentence wants study): the card back in reviews. An Undo hands
    `took`, the cards the swap suspended (recorded before it acted): only those come back — any other card of the note
    the learner had suspended or buried stays as it was (lead ruling (a), SWAP-KEEP 12-17) — and with `move` the
    loop's card itself (`old_card`; a Bad card's: its note's): Suspend + Green's suspend was the move, so its Undo puts
    it back to study (SWAP-GREEN c, a).
    `unflag` (default: `took` None; the loop's Undo too): its Swap flag off. `hold`: another made
    swap still keeps the card out (its Undo puts them back: `undo` hands a journey ⇄ the list), so none unsuspended."""
    cards = [int(row["old_card"])] if row.get("old_card") else []
    if row.get("old_note") and not cards:
        for info in anki.notes([int(row["old_note"])]) or ():
            cards = [int(c) for c in info.get("cards") or ()]
    own = set(cards)
    extra = sorted({int(c) for c in took or ()} - own)      # (a card the swap took beside the one on record)
    infos = [c for c in (anki.cards(cards + extra) if cards or extra else [])
             if isinstance(c, dict) and c.get("cardId")]
    back = [int(c["cardId"]) for c in infos if c.get("queue") == -1 and (
        took is None or int(c["cardId"]) in took or (move and int(c["cardId"]) in own))]
    flagged = [int(c["cardId"]) for c in infos if c.get("flags") == flag and int(c["cardId"]) in own] \
        if (took is None if unflag is None else unflag) else []
    if back and not hold:
        anki.unsuspend(back)
    if flagged:
        anki.set_flag(flagged, 0)
    if row.get("old_note") and infos and not keep_tag:      # the note's other card still swapped: its tag stays
        anki.remove_tags([int(row["old_note"])], SWAP_TAG)
    return back


def act_undo(settings, language, swap_id):
    """*Undo* on a swap (Needs you) -> {"undone": True} or {"why": plain words}, `again` where a second try can
    work (UNDO-AGAIN: you're reviewing, Anki is in use or closed, the card is open in its editor); anything else (a disk
    or ledger error) raises to the window's press, which says it failed. Anki's sync is owed once its cards changed, as after every
    other Undo — also when the queue's own write failed then (the next press only finishes the record, and owes none)."""
    from app import anki_connect, locks
    from app.connect import fields, library, review_loop, sentence_audio
    from app.connect import undo as undoing
    from app.connect.ledger import Ledger, TooNew, path
    from app.connect.undo import NO_ANKI, NO_LEDGER, Reviewing
    if os.environ.get("SURASURA_NO_ANKI_SYNC"):
        return {"why": NO_ANKI}
    if not os.path.exists(path()):
        return {"why": NO_LEDGER}
    written = []
    try:
        with Ledger() as ledger:
            return undo(AnkiSwap(anki_connect.address(settings)), ledger, language, swap_id,
                        lambda: library.open_store(language), ours=fields.surasura_deck(settings, language),
                        flag=review_loop.move_flags(settings)[review_loop.SWAP], wrote=lambda: written.append(True))
    except tidy.Refused as e:
        return {"why": e.say, "again": True} if e.say == sentence_audio.NOT_APPLIED else {"why": e.say}
    except (Reviewing, sentence_audio.Reviewing):
        return {"why": anki_connect.REVIEWING, "again": True}
    except locks.Busy as e:
        return {"why": anki_connect.busy_message(e), "again": True}
    except anki_connect.AnkiError as e:
        return {"why": f"Anki didn't answer ({e}).", "again": True}
    except TooNew as e:
        return {"why": str(e)}
    finally:
        if written:
            undoing.owe_sync(settings)


# --------------------------------------------------------------------------- #
# The mend (SWAP-KEEP s4, Sonic 2026-12-17): the pairs earlier swaps left — a new card beside an old one still in
# reviews, from before the old card was taken (JOURNEY_TAKES_OLD, LOOP_TAKES_OLD) — put away once, on the learner's
# press only (*Needs you*), each older card suspended as `_take_old` does (recorded in `took` first, so the swap's own
# Undo and the mend's *Undo all* give back only what it took; a card the learner suspended is never taken). Answered
# once — the press or its ✕ — it is never asked again (`MEND_DONE`). Under either *Cards Surasura didn't make*.
# --------------------------------------------------------------------------- #
MEND_FOUND = "swap_mend:"       # the ledger's meta + language: {"rows": [the made rows looked at], "ids": [the pairs]}
MEND_DONE = "swap_mend_done:"   # ... {"answer": MENDED / MEND_NO / MEND_BACK, "ids": [the rows it took], "at"}
MENDED, MEND_NO, MEND_BACK = "mended", "dismissed", "undone"
MENDING = "mending"             # the press's rows recorded, their suspend not yet answered: a press again finishes them


def _meta(ledger, key):
    got = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    try:
        return json.loads(got[0]) if got else None
    except ValueError:
        return None


def _set_meta(ledger, key, value):
    if value is None:
        ledger.conn.execute("DELETE FROM meta WHERE key = ?", (key,))
    else:
        ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                            (key, json.dumps(value, ensure_ascii=False)))


def _pair_rows(ledger, language):
    """The made swaps that left a pair: a new card (kind NEW_CARD, or none: made before FS-1) from the loop's flag or
    the journey's ⇄, its old card tagged and never taken (`took` NULL), its new card on record — never one edited to
    another word since (WORD_EDITED: two words, not a pair) nor dup-a's card made from its own line (CARDED)."""
    return _rows(ledger, "language = ? AND state = ? AND (kind IS NULL OR kind = ?) AND by IN (?, ?) AND took IS NULL "
                 "AND tagged = 1 AND old_note IS NOT NULL AND new_note IS NOT NULL AND new_note != old_note "
                 "AND (kind_why IS NULL OR kind_why NOT IN (?, ?))",
                 (language, MADE, NEW_CARD, BY_SWAP, BY_JOURNEY, WORD_EDITED, CARDED))


def _find_pairs(ledger, language, anki):
    """The look's part of the mend: once its rows change (and never once answered), the pairs whose old card still has
    a card in reviews and whose new card is still in Anki — one notesInfo and one cardsInfo — recorded for *Needs
    you* (`MEND_FOUND`). Nothing to look at, or Anki closed: no Anki call. Never raises."""
    try:
        if anki is None or _meta(ledger, MEND_DONE + language) is not None:
            return
        rows = _pair_rows(ledger, language)
        ids = [r["id"] for r in rows]
        found = _meta(ledger, MEND_FOUND + language)
        found = found if isinstance(found, dict) else None    # (a value of another shape: looked at again)
        if (found or {}).get("rows") == ids or (not rows and found is None):
            return                          # nothing new since the last look: no Anki read (S19)
        pairs = []
        if rows:
            notes = sorted({int(r["old_note"]) for r in rows} | {int(r["new_note"]) for r in rows})
            infos = {int(n["noteId"]): n for n in anki.notes(notes) or () if isinstance(n, dict) and n.get("noteId")}
            def of(note):
                return {int(c) for c in (infos.get(int(note)) or {}).get("cards") or ()}
            cards = sorted({c for r in rows for c in of(r["old_note"]) | of(r["new_note"])})
            live = {int(c["cardId"]) for c in (anki.cards(cards) if cards else []) or ()
                    if isinstance(c, dict) and c.get("cardId") and c.get("queue") != -1}
            pairs = [r["id"] for r in rows if live & of(r["old_note"]) and live & of(r["new_note"])]   # (both in
            #                                     reviews: never the word's only card in reviews)
        with ledger.transaction():
            _set_meta(ledger, MEND_FOUND + language, {"rows": ids, "ids": pairs})
    except Exception:
        log.info("Swap: the pairs weren't looked for this time", exc_info=True)


def pairs_of(conn, language):
    """*Needs you*'s mend line: [{"id", "word"}] — the pairs the look found, each still a pair on record (made, never
    taken since), while the mend is unanswered; read-only on `conn`."""
    try:
        values = {k: json.loads(v) for k, v in conn.execute(
            "SELECT key, value FROM meta WHERE key IN (?, ?)", (MEND_FOUND + language, MEND_DONE + language))}
        done, found = values.get(MEND_DONE + language), values.get(MEND_FOUND + language)
        mending = isinstance(done, dict) and done.get("answer") == MENDING
        if done is not None and not mending:
            return []                       # answered
        ids = [int(i) for i in ((done if mending else found) or {}).get("ids") or ()]
    except (ValueError, TypeError, AttributeError):
        return []
    if not ids:
        return []
    shown = "COALESCE(card_word, word)" if "card_word" in {r[1] for r in conn.execute("PRAGMA table_info(swaps)")} \
        else "word"
    marks = ",".join("?" * len(ids))
    return [{"id": r[0], "word": r[1]} for r in conn.execute(
        f"SELECT id, {shown} FROM swaps WHERE language = ? AND state = ? "
        f"{'' if mending else 'AND took IS NULL '}AND id IN ({marks}) ORDER BY id", [language, MADE, *ids])]


def mend(anki, ledger, language, ids, keep_dir):
    """The mend's press -> {"words": how many swaps it took, "cards": how many cards it suspended}: under Anki's write
    lock and never while you review, the pairs `ids` names that are still pairs (both notes in Anki) — their cards kept
    first (`keep_dir/keep-mend-<language>-<time>/snapshot.json`; OSError: nothing written) — then `_take_old` (their
    `took` recorded, then one suspend), then the answer recorded (`MEND_DONE`; MENDING in between, so a suspend Anki
    refused is finished by the next press on the same line). Answered already: tidy.Refused."""
    ensure(ledger)
    done = _meta(ledger, MEND_DONE + language)
    mending = isinstance(done, dict) and done.get("answer") == MENDING
    if done is not None and not mending:
        raise tidy.Refused(MEND_ANSWERED)
    want = {int(i) for i in ids or ()}
    with anki.writer(VERB):
        if anki.reviewing():
            raise tidy.Reviewing()
        rows = [r for r in _pair_rows(ledger, language) if r["id"] in want]
        if mending:                         # a press whose suspend failed: its own rows again (`took` set already)
            again = {int(i) for i in done.get("ids") or ()} & want
            rows += [r for r in _rows(ledger, "language = ? AND state = ?", (language, MADE)) if r["id"] in again]
        notes = sorted({int(r["old_note"]) for r in rows} | {int(r["new_note"]) for r in rows})
        got = {int(n["noteId"]): n for n in (anki.notes(notes) if notes else []) or ()
               if isinstance(n, dict) and n.get("noteId")}
        new = sorted({int(c) for r in rows for c in (got.get(int(r["new_note"])) or {}).get("cards") or ()})
        live = {int(c["cardId"]) for c in (anki.cards(new) if new else []) or ()
                if isinstance(c, dict) and c.get("cardId") and c.get("queue") != -1}
        rows = [r for r in rows if int(r["old_note"]) in got and live & {   # (its new card deleted or out of reviews
            int(c) for c in got.get(int(r["new_note"]), {}).get("cards") or ()}]   # since: no pair, nothing taken)
        infos = [got[n] for n in sorted({int(r["old_note"]) for r in rows})]
        folder = os.path.join(keep_dir, f"{KEEP_PREFIX}mend-{language}-{datetime.datetime.now():%Y%m%d-%H%M%S-%f}")
        os.makedirs(folder, exist_ok=True)
        snap = {"language": language, "at": _now(), "swaps": [{k: r.get(k) for k in (
            "id", "word", "by", "old_note", "old_card", "new_note")} for r in rows],
            "notes": [{"noteId": int(n["noteId"]), "cards": [int(c) for c in n.get("cards") or ()]} for n in infos]}
        tmp = os.path.join(folder, SNAPSHOT + ".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(snap, f, ensure_ascii=False, indent=1)
        os.replace(tmp, os.path.join(folder, SNAPSHOT))
        taken = set()
        if rows:
            with ledger.transaction():      # recorded before Anki is written: a suspend that fails is finished later
                _set_meta(ledger, MEND_DONE + language, {"answer": MENDING, "ids": [r["id"] for r in rows],
                                                        "at": _now()})
            _take_old(anki, ledger, rows, infos)
            taken = {c for r in rows for c in _took(r)}
        with ledger.transaction():
            _set_meta(ledger, MEND_DONE + language, {"answer": MENDED, "ids": [r["id"] for r in rows], "at": _now()})
    return {"words": sum(1 for r in rows if _took(r)), "cards": len(taken)}


def mend_undo(anki, ledger, language):
    """The mend's *Undo all* -> how many cards came back: the cards it took (`took`) that are still suspended,
    unsuspended in one call — never one another made swap holds out; no flag, and the tag stays (the swaps are still
    made) — and their `took` cleared (the swaps as they were). A swap undone since is left (its own Undo gave them
    back). Still never asked again (`MEND_BACK`)."""
    ensure(ledger)
    done = _meta(ledger, MEND_DONE + language) or {}
    if done.get("answer") != MENDED:
        raise tidy.Refused(MEND_ANSWERED)
    ids = {int(i) for i in done.get("ids") or ()}
    with anki.writer(VERB):
        if anki.reviewing():
            raise tidy.Reviewing()
        rows = [r for r in _rows(ledger, "language = ? AND state = ?", (language, MADE)) if r["id"] in ids]
        held = {c for r in _rows(ledger, "language = ? AND state = ? AND took IS NOT NULL", (language, MADE))
                if r["id"] not in ids for c in _took(r)}
        took = sorted({c for r in rows for c in _took(r)} - held)
        back = [int(c["cardId"]) for c in (anki.cards(took) if took else []) or ()
                if isinstance(c, dict) and c.get("cardId") and c.get("queue") == -1]
        if back:
            anki.unsuspend(back)
        with ledger.transaction():
            for r in rows:
                _update(ledger.conn, r["id"], took=None)
            _set_meta(ledger, MEND_DONE + language, dict(done, answer=MEND_BACK, at=_now()))
    return len(back)


def mend_answer(ledger, language, answer):
    """The mend's ✕ (`MEND_NO`: never asked again, nothing in Anki) or its Undo (None: asked again) -> True when it
    changed; a mend pressed meanwhile stays answered."""
    ensure(ledger)
    done = _meta(ledger, MEND_DONE + language)
    if (done or {}).get("answer") not in (None, MEND_NO) or (done is None) == (answer is None):
        return False
    with ledger.transaction():
        _set_meta(ledger, MEND_DONE + language, None if answer is None else {"answer": MEND_NO, "at": _now()})
    return True


def _with_anki(settings, language, fn):
    """`fn(anki, ledger)` on Swap's Anki and Connect's ledger, the window's way (`act_undo`'s): Anki's refusals and
    waits -> {"why": plain words}, `again` where a second try can work (as `act_undo`'s). A card changed (`fn`'s
    count of them): Anki's sync is owed."""
    from app import anki_connect, locks
    from app.connect import undo as undoing
    from app.connect.ledger import Ledger, TooNew, path
    from app.connect.undo import NO_ANKI, NO_LEDGER, Reviewing
    if os.environ.get("SURASURA_NO_ANKI_SYNC"):
        return {"why": NO_ANKI}
    if not os.path.exists(path()):
        return {"why": NO_LEDGER}
    try:
        with Ledger() as ledger:
            got = fn(AnkiSwap(anki_connect.address(settings)), ledger)
        if got["cards"] if isinstance(got, dict) else got:
            undoing.owe_sync(settings)
        return got
    except tidy.Refused as e:
        return {"why": e.say}
    except Reviewing:
        return {"why": anki_connect.REVIEWING, "again": True}
    except locks.Busy as e:
        return {"why": anki_connect.busy_message(e), "again": True}
    except anki_connect.AnkiError as e:
        return {"why": f"Anki didn't answer ({e}).", "again": True}
    except TooNew as e:
        return {"why": str(e)}


def act_mend(settings, language, ids):
    """*Needs you*'s mend press -> `mend`'s {"words", "cards"}, or {"why"} (`_with_anki`); a disk or ledger error
    raises to the press."""
    return _with_anki(settings, language, lambda anki, ledger: mend(anki, ledger, language, ids, kept_folder()))


def act_mend_undo(settings, language):
    """The mend's toast *Undo all* -> {"back": how many cards}, or {"why"} (`_with_anki`)."""
    got = _with_anki(settings, language, lambda anki, ledger: mend_undo(anki, ledger, language))
    return got if isinstance(got, dict) else {"back": got}


def act_mend_answer(language, answer):
    """The mend's ✕ (`MEND_NO`) or its Undo (None) -> True when it changed; no Anki."""
    from app.connect.ledger import Ledger, path
    if not os.path.exists(path()):
        return False
    with Ledger() as ledger:
        return mend_answer(ledger, language, answer)


# --------------------------------------------------------------------------- #
# Read-only: the pick's spec, the window's record
# --------------------------------------------------------------------------- #
def spec_of(job_id, language):
    """`pick`'s `swap` for Connect's job `job_id` (a job of kind `swap` of `language`), or None — its `known`: the
    pick sends the word though it is known (`swaps_known`). Read-only (a pick never writes Connect's ledger); raises
    sqlite3.Error when the ledger can't be read."""
    import sqlite3
    from app.connect import ledger as ledger_mod
    if not os.path.exists(ledger_mod.path()):
        return None
    conn = sqlite3.connect(f"file:{ledger_mod.path()}?mode=ro", uri=True, timeout=5.0)
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'").fetchone():
            return None
        if (conn.execute("SELECT kind FROM jobs WHERE id = ? AND language = ?", (job_id, language)).fetchone()
                or (None,))[0] != ledger_mod.SWAP:
            return None
        have = {r[1] for r in conn.execute("PRAGMA table_info(swaps)")}     # each ALTER of `ensure` is its own
        page = "page_line" if "page_line" in have else "NULL"
        row = conn.execute(f"SELECT word, reading, avoid, line, by, line_id, {page} FROM swaps WHERE job_id = ? AND "
                           "language = ? ORDER BY id DESC LIMIT 1", (job_id, language)).fetchone()
    finally:
        conn.close()
    if row is None:
        return {"word": "", "reading": "", "avoid": [], "line": None}     # a swap job with no record: nothing to send
    word, reading, avoid, line, by, line_id_, page_line = row
    return {"word": word, "reading": reading or "", "avoid": json.loads(avoid) if avoid else [], "line": line,
            # CARD-SENT: a line pressed on the journey: its card holds the sentence the page showed, no line more
            "pressed": bool(line) and pressed({"by": by, "line_id": line_id_, "page_line": page_line}),
            **({"at": _parse_line_id(line_id_)[1]} if _parse_line_id(line_id_) else {}),    # ONLINE-LINE (`online.heard_at`)
            "known": swaps_known(by)}       # SWAP-FIX: the pick sends a known word only where Swap kept its ask


def status_of(conn, language, newest=5):
    """The window's record (Connect's status, *Needs you*): {"made": [{"id", "word", "at", "kind", "kind_why", "by",
    "asked"}] (the newest made swaps not undone, newest first; `at` when it was made, `asked` when it was asked for; `by`
    who asked: the flag, the journey, *Bad card* — FS-2's words),
    "waits": [{"id", "word", "why"}] (the asks with no other line, each with why: `sentences.why_none`'s, TRIED, or
    NO_LINE from before NEEDS-FIX; NO_DEFINITION with `no_at`, when it was answered; `picked`: True for one asked from
    the line the learner picked, `pressed`: no other line makes its card; `both`: True where the word's two
    cards are suspended, the flagged one and the older one its swap took; `failed`: the id of its failed ⇄'s own
    *Needs you* line, NEEDS-LATE: that card says both), "pairs": [{"id", "word"}] (SWAP-KEEP s4: the mend's pairs, `pairs_of`)} —
    read-only on `conn`."""
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'").fetchone():
            return {"made": [], "waits": [], "pairs": []}
        have = {r[1] for r in conn.execute("PRAGMA table_info(swaps)")}     # each ALTER of `ensure` is its own
        kinds = ", ".join(c if c in have else "NULL" for c in ("kind", "kind_why"))
        shown = "COALESCE(card_word, word)" if "card_word" in have else "word"     # the card's word as written
        made = [{"id": r[0], "word": r[1], "at": r[2], "kind": r[3] or NEW_CARD, "kind_why": r[4], "by": r[5], "asked": r[6]}
                for r in conn.execute(
            f"SELECT id, {shown}, updated_at, {kinds}, by, at FROM swaps WHERE language "
            "= ? AND state = ? AND by != ? " + ("AND kind_why IS NOT ? " if "kind_why" in have else "") + "ORDER BY id DESC LIMIT ?",
            (language, MADE, BY_CHOSEN) + ((CARDED,) if "kind_why" in have else ()) + (int(newest),))]    # dup-a's done: no swap
        page = "page_line" if "page_line" in have else "NULL"
        rows = conn.execute(f"SELECT id, {shown}, why, tried_at, line_id, by, {page}, word, reading, old_note FROM swaps "
                            "WHERE language = ? AND state = ? ORDER BY id", (language, WAITS)).fetchall()
        beside = {int(n) for n, took in conn.execute(      # (the new cards whose older one is out of reviews)
            "SELECT new_note, took FROM swaps WHERE language = ? AND state = ? AND new_note IS NOT NULL AND took IS NOT "
            "NULL", (language, MADE)) if json.loads(took)} if rows and "took" in have else set()
        failed = _failed_words(conn, language)[::-1] if rows else []        # the newest failure of the word says it
        waits = [{"id": r[0], "word": r[1], "why": r[2], **({"no_at": int(r[3])} if r[2] == NO_DEFINITION and r[3] else {}),
                  **({"picked": True} if pressed({"line_id": r[4], "by": r[5], "page_line": r[6]}) else {}),
                  **({"both": True} if r[5] == BY_SWAP and r[9] in beside else {}),
                  **next(({"failed": need} for need, kind, _j, word in failed
                          if (kind == "mine-failed" or failed_alone(r[2]))    # (a refusal's card gives no other why)
                          and _same_word(word, {"word": r[7], "reading": r[8]})), {})} for r in rows]
        pairs = pairs_of(conn, language)
    except Exception:
        return {"made": [], "waits": [], "pairs": []}
    return {"made": made, "waits": waits, "pairs": pairs}


# --------------------------------------------------------------------------- #
# Send report (SWAPS-REPORT, 3.0.19; Sonic's yes, OPEN-FOR-SONIC § 92): the learner's swaps, read only
# --------------------------------------------------------------------------- #
REPORT_FORMAT = 1
REPORT_LINE_MAX = 400           # a sentence as Send report carries it (the flagged lines' `flags.LINE_MAX`)


def _report_time(at):
    """The ledger's UTC stamp -> the local time the queue writes (ISO, seconds); None when there's none."""
    try:
        when = datetime.datetime.strptime(str(at), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
        return when.astimezone().replace(tzinfo=None).isoformat(timespec="seconds")
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _report_text(text):
    from app.card_translations import plain
    text = " ".join(plain(text).split())[:REPORT_LINE_MAX]
    return text or None


def _report_rows(language):
    """The ledger's swaps of `language`, read-only (as `asked_first`) -> ({ref: row}, [rows with no queue entry],
    {old note: its sentence Connect made it from}); ({}, [], {}) with no ledger or none from this Surasura. Raises
    sqlite3.Error when it can't be read now."""
    import sqlite3
    from pathlib import Path
    from app.connect import ledger as ledger_mod
    db_path = ledger_mod.path()
    if not os.path.exists(db_path):
        return {}, [], {}
    conn = sqlite3.connect(Path(os.path.abspath(db_path)).as_uri() + "?mode=rw", uri=True, timeout=2.0)
    try:
        conn.execute("PRAGMA query_only=ON")
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'").fetchone():
            return {}, [], {}
        schema = conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
        if schema and str(schema[0]).isdigit() and int(schema[0]) > ledger_mod.SCHEMA:
            return {}, [], {}
        cur = conn.execute("SELECT * FROM swaps WHERE language = ? AND by NOT IN (?, ?) ORDER BY id",
                           (language, BY_ADD_NOW, BY_CHOSEN))
        names = [d[0] for d in cur.description]
        rows = [dict(zip(names, r)) for r in cur.fetchall()]
        olds = {}
        notes = sorted({n for n in (_int(r.get("old_note")) for r in rows) if n is not None})
        for at in range(0, len(notes), 500):
            part = notes[at:at + 500]
            for note, sentence in conn.execute(
                    f"SELECT note_id, sentence FROM outcomes WHERE outcome = 'made' AND sentence IS NOT NULL AND "
                    f"note_id IN ({', '.join('?' * len(part))})", part):
                olds.setdefault(int(note), sentence)
    finally:
        conn.close()
    by_ref = {str(r["ref"]): r for r in rows if r.get("ref") is not None}
    return by_ref, [r for r in rows if r.get("ref") is None], olds


def _report_sentences(row, olds):
    """(the old card's sentence, the new card's) as the ledger holds them: the old one from Connect's record of the
    note, else the first line the swap avoided (`_avoid` puts the old card's own first); None where it holds none."""
    if row is None:
        return None, None
    old = olds.get(_int(row.get("old_note")))
    if not old and row.get("avoid"):
        try:
            avoided = json.loads(row["avoid"])
            old = avoided[0] if isinstance(avoided, list) and avoided else None
        except (TypeError, ValueError):
            old = None
    # (a book line's ask holds its text from the ask on: the new card's sentence only once picked, as every line's)
    asked_only = row.get("state") == ASKED and _parse_book_id(row.get("line_id")) is not None
    return _report_text(old), _report_text(None if asked_only else row.get("line"))


def for_report(language, sent=None, newest=200):
    """The learner's swaps for Send report's zip -> [(id, state, swap)], newest first, at most `newest` (the flagged
    sentences' cap, `flags.MAX_LINES`). `swap` is exactly what `connect/swaps.json` holds for it: `word`, `old` and
    `new` (the two sentences, plain text, or None), `asked` (when), `state` (waiting · made · dropped · undone), `why`
    (a dropped one's), `at` (when it was made, dropped or undone, where the record says) and `by` (who asked: the
    review loop's flag `swap`, the journey's ⇄ `journey`, *Bad card* `bad card`). Never a card's or note's id.

    **Read only, from the one record** (`swap_queue`, the entry: word, when, state, why) — the ledger only for what
    the entry lacks (the two sentences), and for the asks with no entry (the journey's ⇄ and *Bad card*: their ledger
    row is their record). *Add now* is no swap (no old card). `sent` ({id: state}: what Send report already sent, its
    own record) leaves out a swap sent in the state it's in now. Raises `swap_queue.Unreadable` (the queue can't be
    read); a ledger that can't be read now leaves the sentences None and the ledger-only asks out."""
    sent = dict(sent or {})
    try:
        by_ref, alone, olds = _report_rows(language)
    except Exception:
        log.info("Swap: the ledger couldn't be read for Send report", exc_info=True)
        by_ref, alone, olds = {}, [], {}
    out = []
    for e in swap_queue.load(language):
        if not e.get("id") or e.get("state") not in (swap_queue.WAITING, swap_queue.MADE, swap_queue.DROPPED,
                                                     swap_queue.UNDONE):
            continue
        row = by_ref.get(str(e["id"]))
        old, new = _report_sentences(row, olds)
        state = e["state"]
        made = e.get("made") if isinstance(e.get("made"), dict) else {}
        at = (made.get("at") if state == swap_queue.MADE else e.get("undone")
              if state == swap_queue.UNDONE else _report_time(row.get("updated_at")) if row and state ==
              swap_queue.DROPPED else None)
        out.append((f"q:{e['id']}", state, {"word": e.get("word") or "", "old": old, "new": new,
                                            "asked": e.get("queued"), "state": state, "why": e.get("why"), "at": at,
                                            "by": (row or {}).get("by") or BY_SWAP}))
    for row in alone:
        state = row["state"] if row["state"] in (MADE, DROPPED, UNDONE) else swap_queue.WAITING
        old, new = _report_sentences(row, olds)
        out.append((f"l:{row['id']}", state, {"word": row.get("word") or "", "old": old, "new": new,
                                              "asked": _report_time(row.get("at")), "state": state,
                                              "why": row.get("why") if state == DROPPED else None,
                                              "at": None if state == swap_queue.WAITING else
                                              _report_time(row.get("updated_at")), "by": row.get("by") or BY_SWAP}))
    out = [x for x in out if sent.get(x[0]) != x[1]]
    out.sort(key=lambda x: str(x[2]["asked"] or ""), reverse=True)
    return out[:max(0, int(newest))]


def report_bytes(language, swaps):
    """`connect/swaps.json`'s bytes for `swaps` (`for_report`'s third parts), UTF-8."""
    return json.dumps({"format": REPORT_FORMAT, "language": language, "swaps": list(swaps)}, ensure_ascii=False,
                      indent=1).encode("utf-8")
