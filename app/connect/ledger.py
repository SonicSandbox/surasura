"""Connect's ledger (P1.5 02-data-model §1 N4, §3): `<local data>/connect/ledger.sqlite`, per install, never in the
library or a cloud folder (K58, RD-D15). It holds work in flight — the jobs, one per item mined — and nothing that
lasts: lose it and Connect rebuilds what it needs from the store and Anki's tags, and mines nothing twice.

P2.1 builds the jobs table the inbox fills (`queued`, `dropped`); the rest of a job's life (`waiting` → … → `done`,
word outcomes, undo records) is P2.4's, on the same table. Short transactions, standard library `sqlite3`, like the
store.

P2.2 (SCHEMA 2, a SCHEMA 1 ledger upgraded in place): a job's `kind` — `mine` (an item's first cards) or `level` (the
newly listed words of an item already mined, HC-N38) — and its `words` (a level job's `[[word, reading], …]`; None: the
whole list); the list Connect last looked at (`listed`, with its run signature), so a level raise is told from the
first look; and `resort_due`, a re-sort owed after the list moved (the runner's ordering step pays it, P2.4).

P2.4 (SCHEMA 3, a SCHEMA 2 ledger upgraded in place by added columns and tables; one newer than this Surasura reads is
refused, never used — `TooNew`, P2.2 adversary #12): the runner's whole job (02 §2): its states, each saved before and
after its step (`set_state`; a job waiting mid-way keeps the step it resumes at, `resume`); the store it was queued
from (`store_id`: a store set up again can't mine another item under the same id, P2.1 adversary #12); what its pick
chose (`picked`, with the pairing's version and the Anki Miner profile it picked for); its batches (N5: the run folder,
the attempt, the Anki Miner that ran it); each word's outcome (N6: word, spelling, reading, its line's start, end and
sentence, the predicted class, the outcome, the note id — ✅ D1: the line stays here); the undo record (N9: the note ids
a job made, `undo_record`); and what Connect needs you for (`needs`: each named once, P2.5 shows them).

P2.5 (SCHEMA 4, a SCHEMA 3 ledger upgraded in place): *Needs you* as 03 §4 rules it — seen ≠ gone (`seen_at`: shown,
no longer counted, still listed), `dismissed_at` (left the list), `fixed_at` (its cause went away: `fix`); one open
entry per language + kind + item (open = not fixed), so a need raised again while open writes nothing (S19) and one
raised after its fix is new and counts again. `undos`: each *Undo this batch* (N9, Q2-6), what it deleted and what it
kept and why. `run:<lang>` in meta: when the run working on the language began (the status line's *i of n*).

P4.1 (still SCHEMA 4: one added column and one meta key, both read as absent by a Surasura before them — an older one
reads an asked job as a first mining, never a wrong write): a job's `asked_at`, the ask it answers (C2 / C3: the
store's `mine_asked` — *Mine now*, *Mine this*, *Mine it too*), kept whatever way the job ends so an ask is used up
once (IK S4); a job an ask made is of kind `asked`. `asks_from:<lang>` in meta: the asks watermark (asks made before it
— while Connect was off — are never mined; written by `resume.turned_on` at every off → on, never by a look: none
set, every unanswered ask counts, F-2).
Also P4.1: `generating:<lang>` in meta, set while Connect's own Generate runs (F9: the status line's
*Connect is updating your list*), cleared when it ends and by the next run when a crash left it.

The help cards (still SCHEMA 4, the P4.1 way: a SCHEMA bump would make a 3.0.0 refuse the ledger): a job's
`reason_at`, when its `reason` was last set — the window's *since 14:02* on a wait. Kept by one SQLite trigger over
every writer (`drop`, the wait, `set_state`, `reopen_skipped`, and any later): a new reason stamps it, the same reason
written again keeps it, a cleared reason clears it; a job inserted with a reason is stamped too. Rows from before stay
NULL (their wait shows no *since*). A Surasura before it ignores the column, and the trigger still runs harmlessly.
"""
import datetime
import functools
import json
import logging
import os
import sqlite3
import time
import uuid

_log = logging.getLogger("surasura-cli")
SCHEMA = 4
# A job's states (02 §2). Open = not finished one way or the other; not started = still droppable.
OPEN = ("queued", "waiting", "picking", "fit-check", "mining", "filling", "ordering")
NOT_STARTED = ("queued", "waiting")
IN_FLIGHT = tuple(s for s in OPEN if s not in NOT_STARTED)
DONE = "done"
DROPPED = "dropped"
FINISHED = (DONE, DROPPED, "failed", "undone", "skipped")
STATES = OPEN + FINISHED
# The steps a job waiting mid-way resumes at (`resume`): before mining it can still be dropped (02 §2: an item that
# leaves the top 20 before mining; once mining has started, it finishes).
BEFORE_MINING = (None, "picking", "fit-check")
BOOK_AUDIO_NEED = "book-audiobook"      # `runner.BOOK_AUDIO_NEED`: a book's one audiobook question (Kura-AB2)
# A job's kinds (P2.2): an item's first cards, or the newly listed words of one already mined; P4.1: one an ask made
# (*Mine this*, *Mine it too*: C3) — the only kind that makes again a word whose card you deleted (N15, IK S1).
MINE, LEVEL, ASKED = "mine", "level", "asked"
# Michi-EO (2026-11-17: a show is one unit): an earlier part of a show Connect queued a later part of, never mined and
# never a job before — queued with that part, by its person and its event (`event_id`), and mined ahead of it
# (`runner._ordered`); kept below the top 20 while it is in Current (`inbox.keeps`)
SHOW = "show"
# Kantan-SL (Swap, the simple version, 3.0.18): one word's new card from another line, the old card's line never
# (`app/connect/swap.py`): it carries the swap's time as its `asked_at` — the learner's own move, never held by the cap
# nor dropped off the top 20 — makes no receipt (as a level job), and no ask of the store moves onto it
SWAP = "swap"
# P4.1: the asks watermark's meta key, `asks_from:<lang>` (C1 / IK B2: `resume.turned_on` writes it at every off → on)
ASKS_FROM = "asks_from:"
# Laptop round 8 #47 (*Stop*): `stop:<job id>` — you asked the job to stop (the window's press, `ask_stop`); `stopped:<job
# id>` — the runner stopped it, holding the ask it carried then: it waits until a newer ask (*Mine now*) (`held_by_stop`)
STOP, STOPPED = "stop:", "stopped:"
STOPPED_REASON = "Stopped: its cards so far are kept. Press Mine now to go on."      # `runner.STOPPED_BY_YOU`
# Kantan-B2b: a job the placement log queued, set aside by the first run's *Not now* (`set_aside_first_run`):
# nothing mines by itself until your yes; *Make cards* queues it again (`back_from_aside`)
FIRST_RUN_ASIDE = "Set aside: you said Not now to the first cards"
# Laptop round 8 #52 (review A6): a word Anki Miner had no definition for in this many episodes is no card anywhere
UNCARDABLE_AFTER = 2


def stoppable(state, resume=None, progress=None):
    """Can a job in `state` (waiting at `resume`; mining at `progress`, its saved step) still be stopped? Until its
    cards are made: queued, waiting before filling, picking, the fit check, mining up to Anki Miner's run's end.
    Naming the clips, filling and ordering finish (review A3; row 56: naming is past the stop point — its cards are
    made, and their clips are named before Anki's next sync — so too a job whose naming waits, you reviewing: round 2),
    and a job waiting to fill or order (Anki closed) finishes too once it can."""
    if naming(progress) and (state == "mining" or (state == "waiting" and resume == "mining")):
        return False
    if state == "waiting":
        return resume not in ("filling", "ordering")
    return state in ("queued", "picking", "fit-check", "mining")


def naming(progress):
    """Row 56: is a mining job naming its clips (Anki Miner's run over)? `progress`: the job's saved progress, as the
    ledger keeps it (JSON text) or read (a dict; the status record's carries the same `step`)."""
    if isinstance(progress, str):
        try:
            progress = json.loads(progress)
        except ValueError:
            return False
    return isinstance(progress, dict) and progress.get("step") == "naming"

# One open job per item (N4): a re-read of the same events can never queue it twice. A swap's one-word job isn't counted
# (PRESS-POWER): a press goes ahead of its episode's own job while that one waits (`queue_swap`). Made once the columns
# are in (`_swap_beside`): a SCHEMA 1 ledger has no `kind` before
ONE_OPEN_JOB = "CREATE UNIQUE INDEX IF NOT EXISTS one_open_job ON jobs (language, item_id) WHERE state IN ({}) "\
               "AND kind != '{}'".format(", ".join(f"'{s}'" for s in OPEN), SWAP)
# The item's job (PRESS-POWER): its own open one before any press's (a swap's, newer, open beside it or over), else the
# latest
ITS_JOB = "ORDER BY (state IN ({}) AND kind != '{}') DESC, id DESC LIMIT 1".format(", ".join(f"'{s}'" for s in OPEN), SWAP)
# MINED-BY-PRESS: one card made from an episode never stands for its episode's own mining — a press's (⇄, *Add now*: a
# swap's) nor a level job's (a Best sentence's may be cut from an episode never mined). The one answer to "is this episode
# mined?" (`has_work`, `mined`, `mined_items`, `mined_since`, `status`): a finished job of any other kind
NOT_ITS_OWN = (LEVEL, SWAP)
MINED = "state = '{}' AND kind NOT IN ({})".format(DONE, ", ".join(f"'{k}'" for k in NOT_ITS_OWN))
LEFT_TOP = "left the top 20"            # a job's reason once its episode left the line before its mining (`drop`)
# LEDGER-ASIDE (`ledger_aside`): a new ledger's marks — `jobs_lost:<lang>`: the damaged one's jobs couldn't be read, so the
# next look at the inbox names the top 20's episodes with no cards; `aside_at`: when the damaged one was set aside
JOBS_LOST, ASIDE_AT = "jobs_lost:", "aside_at"
READ_AS = "read_as"             # meta: the readings table the kept pairs were last read by (`_read_again`)
ELSEWHERE = "notes_elsewhere:"          # meta, `notes_elsewhere:<lang>`: the notes of an Anki profile left (ANKI-PROFILE)
PAST_STOPS = "raise_past_stops:"         # meta, `raise_past_stops:<lang>`: `first_past_stops` answered
MARKS = "marks_asked:"                   # meta, `marks_asked:<lang>`: the pre-studied marks cards were asked for (MINE-STUDIED)
OWED = "mining_owed:"                     # meta, `mining_owed:<lang>`: the minings a level job stood in the way of (`owed`)
HELD_BACK = "held_back:"                # meta, `held_back:<lang>`: the gap that asks about those an older Surasura let pass
_SCHEMA_SQL = (
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
    """CREATE TABLE IF NOT EXISTS jobs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      language TEXT NOT NULL,
      item_id INTEGER NOT NULL,
      state TEXT NOT NULL,
      reason TEXT,
      source TEXT,
      event_id INTEGER,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      kind TEXT NOT NULL DEFAULT 'mine',
      words TEXT)""",
    # A gap in the placement log (✅ P2.1-3): the top-20 episodes with no cards when Connect lost track, from its last
    # read (`since`) to the gap's read (`until`) — never mined; named once (2.x: the start-up notice; 3.0: Needs you)
    """CREATE TABLE IF NOT EXISTS gaps (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      language TEXT NOT NULL,
      since TEXT,
      until TEXT NOT NULL,
      items TEXT NOT NULL,
      noticed INTEGER NOT NULL DEFAULT 0)""",
    # The list Connect last looked at (P2.2): its keys, the pick's identity (Word, Reading); its run signature is in
    # meta (`listed:<lang>`). A level raise is the words listed now and not then.
    """CREATE TABLE IF NOT EXISTS listed (
      language TEXT NOT NULL,
      word TEXT NOT NULL,
      reading TEXT NOT NULL,
      PRIMARY KEY (language, word, reading))""",
)
# SCHEMA 1 -> 2 -> 3: the columns P2.2 and P2.4 add to a ledger made before them (the table above has P2.2's).
_ADDED_COLUMNS = (("kind", "TEXT NOT NULL DEFAULT 'mine'"), ("words", "TEXT"),
                  ("store_id", "TEXT"), ("resume", "TEXT"), ("picked", "TEXT"),
                  ("attempt", "INTEGER NOT NULL DEFAULT 0"), ("failures", "INTEGER NOT NULL DEFAULT 0"),
                  ("skipped", "TEXT"), ("tag_pending", "TEXT"),
                  ("asked_at", "TEXT"),         # P4.1: the ask the job answers (no SCHEMA bump: see the docstring)
                  ("progress", "TEXT"),         # laptop round 5 #23: where Anki Miner's run stands (JSON; as above)
                  ("reason_at", "TEXT"))        # help cards: when `reason` was last set (the trigger below; as above)
# The help cards' *since*: `reason_at` follows `reason` through every writer (made after the column exists). The time
# is `_now()`'s shape, in UTC, by SQLite's clock — the same clock as the rest of the ledger's times.
_REASON_AT_SQL = (
    """CREATE TRIGGER IF NOT EXISTS reason_since AFTER UPDATE OF reason ON jobs WHEN NEW.reason IS NOT OLD.reason
       BEGIN UPDATE jobs SET reason_at = CASE WHEN NEW.reason IS NULL THEN NULL
                                              ELSE strftime('%Y-%m-%dT%H:%M:%SZ', 'now') END WHERE id = NEW.id; END""",
    """CREATE TRIGGER IF NOT EXISTS reason_since_new AFTER INSERT ON jobs WHEN NEW.reason IS NOT NULL
       BEGIN UPDATE jobs SET reason_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = NEW.id; END""",
)
# P2.4's tables (made IF NOT EXISTS, like the rest)
_RUNNER_SQL = (
    # N5, one Anki Miner call: `state` running · done · uncertain (words in doubt) · refused (it never ran)
    """CREATE TABLE IF NOT EXISTS batches (
      job_id INTEGER NOT NULL,
      attempt INTEGER NOT NULL,
      run_dir TEXT NOT NULL,
      anki_miner TEXT,
      state TEXT NOT NULL,
      started_at TEXT NOT NULL,
      ended_at TEXT,
      PRIMARY KEY (job_id, attempt))""",
    # N6, one word's outcome (made · duplicate · not_found · no_definition · uncertain · …), its line kept here (D1)
    """CREATE TABLE IF NOT EXISTS outcomes (
      job_id INTEGER NOT NULL,
      word TEXT NOT NULL,
      reading TEXT NOT NULL,
      orth TEXT,
      line_start REAL,
      line_end REAL,
      sentence TEXT,
      predicted TEXT,
      outcome TEXT NOT NULL,
      note_id INTEGER,
      attempt INTEGER NOT NULL,
      PRIMARY KEY (job_id, word, reading))""",
    # REMAKE (3.0.19): a made note's outcome found by its note (Tidy's `_done_ats`, every note of a tidy in one query a
    # chunk; a scan per note before). No schema change: an older Surasura keeps the index as it is.
    "CREATE INDEX IF NOT EXISTS outcomes_note ON outcomes (note_id)",
    # What Connect needs you for (03 §4; P2.5's columns are added by `_needs_v4`): one open entry per kind + item
    """CREATE TABLE IF NOT EXISTS needs (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      language TEXT NOT NULL,
      item_id INTEGER,
      job_id INTEGER,
      kind TEXT NOT NULL,
      say TEXT NOT NULL,
      at TEXT NOT NULL,
      seen INTEGER NOT NULL DEFAULT 0)""",
    # P2.5: each *Undo this batch*, written before Anki is (the notes it will delete), finished after (`finished_at`;
    # `deleted`: the notes gone then; `kept`: [[note id, word, why], ...]) — one a kill left unfinished is finished
    # by the next look (`undo.finish_pending`)
    """CREATE TABLE IF NOT EXISTS undos (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      job_id INTEGER NOT NULL,
      language TEXT NOT NULL,
      at TEXT NOT NULL,
      deleted TEXT NOT NULL,
      kept TEXT NOT NULL,
      finished_at TEXT)""",
    # Kyou-SH4 (Sonic 2026-11-22: a card you moved into a deck of your own is yours): the deck Surasura last put each
    # note's cards in — made there by its batch (`end_batch`), moved there by *Move them to X* (`decks.move`) — so
    # Tidy tells your move from Surasura's own (`tidy.why_kept`). No schema change: an older Surasura ignores it.
    "CREATE TABLE IF NOT EXISTS homes (note_id INTEGER PRIMARY KEY, deck TEXT NOT NULL)",
)
# SCHEMA 3 -> 4: *Needs you*'s own columns (P2.5)
_NEEDS_COLUMNS = (("seen_at", "TEXT"), ("dismissed_at", "TEXT"), ("fixed_at", "TEXT"))
# The language's own needs, fixed by a run whose sync, known-sync and Generate went through (03 §4: fixed by itself)
PREPARE_KINDS = ("known-sync", "generate", "no-store", "no-profile")
# Needs that are a standing state (it stays until its cause goes): raised again while open, nothing is written (S19).
# Every other kind is a failure: one that happens again after you've seen it counts again, with its new words (03 §4)
STANDING = ("not-timed", "no-profile", "no-store", "no-subtitle")
# The columns `set_state` may write beside the state
_STATE_COLUMNS = frozenset(("reason", "resume", "picked", "attempt", "failures", "skipped", "store_id", "tag_pending",
                            "asked_at", "progress"))
# Anki Miner's outcomes that settle a word without a card (it turned it down): never sent again for the item
_NOT_MADE = ("made", "uncertain", "not_attempted")


class TooNew(Exception):
    """The ledger was written by a newer Surasura (its schema above SCHEMA): refused, never read or written — Connect
    says so in *Needs you* (P2.2 adversary #12)."""

    def __init__(self, schema):
        self.schema = schema
        super().__init__(f"Connect's ledger (schema {schema}) is newer than this Surasura reads. Update Surasura.")


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def folder():
    from app.path_utils import get_local_data_path
    return os.path.join(get_local_data_path(), "connect")


def path():
    return os.path.join(folder(), "ledger.sqlite")


# Kantan-MA (a tester's report 2026-11-21: *Mine again* made no card and said nothing; PROVISIONAL words): why a word
# of an episode Connect could have made a card for has none — Anki Miner's answer, kept per word (`declined_outcomes`),
# or the pick's own reason (`pick.REASONS`), each kept in the job's `picked` as `left` and read back by `left_of`
LEFT_WHY = {"not_found": "Anki Miner couldn't find it in its line",
            "no_definition": "Anki Miner's dictionary has no entry for it",
            "duplicate": "Anki Miner found a card for it already",
            "media_failed": "its sound or picture couldn't be cut",
            "refused": "Anki refused its card",
            "skipped": "you skipped it"}
LEFT_OTHER = "Anki Miner made no card for it"      # any other answer it gave
# Kantan-SD (the sentence dial's Best, PROVISIONAL words): a word of this episode cut from another episode's line
LEFT_ELSEWHERE = "its card comes from a better sentence elsewhere"
# ASK-MOVE-2 (PROVISIONAL words): a word the learner chose a sentence for on the journey: its own ask makes its card
LEFT_CHOSEN = "its card comes from the sentence you chose"
NEEDS_NO_ASK = "no ask"         # ... and what its wait needs: that ask gone (taken back), so its own job makes its card again
# SPOILER-SAFE (*Spoilers*, PROVISIONAL words; D1 counts them on the episode): a word of an episode past what you've
# watched with no line in anything you have — its card waits until you watch it
LEFT_WAITS = "no sentence yet from what you've watched: its card comes after you watch this"
# CONNECT-IPLUS1 (every card i+1, Sonic's rule 2026-12-20; PROVISIONAL words and the wait itself): a word whose every
# line here holds another new word — no card from it; it stays new and on the list, and a later episode's pick makes
# its card from an i+1 line (Best: the score's first anywhere, this one's too once its other words are known), and so
# does this episode's *Mine the new words* (`level.new_words`: no outcome row, never declined);
# and, once what blocks it is learned, by itself (`level.relook`)
LEFT_NOT_I1 = "no easy sentence yet: each of its lines holds another new word"
# PRESTUDY-MINE: the whys a word waits with until something moves, looked at again by itself then (`level.relook`); the
# second is `pick.REASONS`' line-taken (the pick imports the analyzer: named here too)
LEFT_LINE_TAKEN = "said here only in lines another word's card already has"
LEFT_LOOKS = (LEFT_NOT_I1, LEFT_LINE_TAKEN, LEFT_CHOSEN)
# SPOILER-SAFE (Sonic, 12-09; PROVISIONAL words): a waiting word that left the list (learned, ignored, its watched
# episode no longer counting) — never a card, so it no longer waits (`Ledger.unwait_gone`)
LEFT_OFF_LIST = "no longer on your list"
# NOTHING-WHY (§ 58 d ⭐ 2026-11-22, a tester's report #PZW73B; PROVISIONAL words): a word of this episode Connect
# carded from another one (`level.not_here`) — {label}: that episode's file name
LEFT_CARDED = "its card is from {label}"
LEFT_CARDED_ANY = "its card is from another episode"      # (that episode's record unreadable)
BEST_SOURCE = "best-sentence"                   # `level.BEST` (level imports the ledger: named here too)


def left_of(language, item_ids, db_path=None):
    """{item_id: [{"word", "why"}]} — the words of each item's newest pick that have no card from it, and why (the
    newest pick of the whole episode, then each later level job's — a top-up's, a look's — for the words it names alone:
    PRESTUDY-MINE, one word looked at again hid every other; a press's pick is never the episode's): the
    pick's `left` (left out before Anki Miner, or turned down by it in an earlier job), then every word Anki Miner
    turned down for the item in any of its jobs (NOTHING-WHY: the press counts them, `refusals`): its newest answer
    decides — a refusal (`LEFT_WHY`) names it, a later `made` (a refused card *Try again* made), `has-card` or
    `undone` never. Read-only, without the ledger's own open, as `listed_of`; [] for an item with neither, every item
    [] with no ledger, one from a newer Surasura or one older than `picked`. Raises
    sqlite3.Error when it can't be read just now."""
    db_path = db_path or path()
    out = {i: [] for i in item_ids}
    if not out or not os.path.exists(db_path):
        return out
    from pathlib import Path
    conn = sqlite3.connect(Path(os.path.abspath(db_path)).as_uri() + "?mode=rw", uri=True, timeout=2.0)
    try:
        conn.execute("PRAGMA query_only=ON")
        try:
            schema = conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
            cols = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
        except sqlite3.OperationalError as e:
            if "no such table" in str(e):
                return out
            raise
        if (schema and str(schema[0]).isdigit() and int(schema[0]) > SCHEMA) or "picked" not in cols:
            return out
        named, ids, of = {i: {} for i in out}, list(out), {}        # `of`: the reading a *no* was said for, where one is
        for k in range(0, len(ids), 500):
            chunk, marks = ids[k:k + 500], ",".join("?" * min(500, len(ids) - k))
            for item_id, raw, asked in conn.execute(        # only from each item's newest pick of the whole episode on
                    f"SELECT j.item_id, j.picked, j.words FROM jobs j JOIN (SELECT item_id, MAX(CASE WHEN kind != "
                    f"? THEN id END) AS whole FROM jobs WHERE language = ? AND picked IS NOT NULL AND kind != ? AND "
                    f"item_id IN ({marks}) GROUP BY item_id) n ON n.item_id = j.item_id WHERE j.language = ? AND "
                    f"j.picked IS NOT NULL AND j.kind != ? AND j.id >= COALESCE(n.whole, 0) ORDER BY j.id",
                    [LEVEL, language, SWAP] + chunk + [language, SWAP]):
                try:
                    picked = json.loads(raw) or {}
                    left = picked.get("left") or ()
                    sent = [str(w["word"]) for w in picked.get("words") or () if isinstance(w, dict) and w.get("word")]
                except (ValueError, AttributeError, TypeError):
                    left, sent = (), []
                for word in sent + [w for w, _r in _words(asked) or ()]:
                    named[item_id].pop(word, None)
                for w in left if isinstance(left, list) else ():
                    if isinstance(w, dict) and w.get("word") and w.get("why"):
                        named[item_id][str(w["word"])] = str(w["why"])
                        of[item_id, str(w["word"])] = w.get("reading")
            decided = set()                 # (item, word) its newest answer read: it decides (`refusals`)
            for item_id, word, reading, outcome in conn.execute(     # every job's answers, the newest first
                    f"SELECT j.item_id, o.word, o.reading, o.outcome FROM outcomes o JOIN jobs j ON j.id = o.job_id WHERE "
                    f"j.language = ? AND j.item_id IN ({marks}) ORDER BY o.rowid DESC", [language] + chunk):
                if not word or (item_id, word) in decided or outcome in ("uncertain", "not_attempted"):
                    continue
                decided.add((item_id, word))
                if outcome in LEFT_WHY:
                    if str(word) not in named[item_id]:
                        of[item_id, str(word)] = reading
                    named[item_id].setdefault(str(word), LEFT_WHY[outcome])
        over = _defined_since(conn, language)
        words_over = {w for w, _r in over}
        for item_id, words in named.items():
            out[item_id] = [{"word": w, "why": why} for w, why in words.items()
                            if not (why == LEFT_WHY["no_definition"] and (
                                (w, of[item_id, w]) in over if of.get((item_id, w)) else w in words_over))]
    finally:
        conn.close()
    return out


def _defined_since(conn, language, app=None):
    """NEEDS-TRUE: the (word, reading) Anki Miner answered *no definition* for whose card was made after that, anywhere (a
    ⇄ pressed again once a dictionary had the word): that answer stands nowhere any more. A newer *no* is the true
    one; another reading's card says nothing (生 なま / せい), one with no reading named is the word's. `app`: only a
    card that Anki Miner version made, or one whose version isn't on record (a ⇄'s own, `render`'s) — `uncardable`:
    another version's says nothing of this one's dictionary."""
    said = conn.execute("SELECT o.word, o.reading, MAX(o.rowid) FROM outcomes o JOIN jobs j ON j.id = o.job_id WHERE "
                        "j.language = ? AND o.outcome = 'no_definition' GROUP BY o.word, o.reading", (language,)).fetchall()
    if not said:
        return set()
    made = {}
    of_app = ("JOIN batches b ON b.job_id = o.job_id AND b.attempt = o.attempt AND (b.anki_miner = ? OR b.anki_miner IS "
              "NULL) ") if app is not None else ""
    for w, r, at in conn.execute("SELECT o.word, o.reading, MAX(o.rowid) FROM outcomes o JOIN jobs j ON j.id = o.job_id "
                                 + of_app + "WHERE j.language = ? AND o.outcome IN ('made', 'undone') "
                                 "GROUP BY o.word, o.reading", ((str(app),) if of_app else ()) + (language,)):
        made.setdefault(w, []).append((r, at))
    return {(w, r) for w, r, at in said
            if any(then > at and (r == of or not r or not of) for of, then in made.get(w, ()))}    # vet: ok (1-2 readings)


def held_back_of(conn, language, item_ids):
    """MINED-BY-PRESS: the items among `item_ids` (the top 20) whose entry an older Surasura let pass because one card
    was made from them (its press read as their mining) -> [item id], in their order: a job that isn't their own, and
    none of their own ever — but ones dropped when they left the line, which they are in again. One queued, mined,
    undone, stopped short or failed has a job of its own: never named. `conn`: the ledger's own or a read-only one."""
    own = {}
    for item_id, state, reason, kind in conn.execute(
            "SELECT item_id, state, reason, kind FROM jobs WHERE language = ? AND item_id IN (SELECT item_id FROM jobs "
            "WHERE language = ? AND kind IN (?, ?))", (language, language) + NOT_ITS_OWN):
        own[item_id] = own.get(item_id, False) or (kind not in NOT_ITS_OWN and (state, reason) != (DROPPED, LEFT_TOP))
    return [i for i in item_ids if own.get(i) is False]


def waiting_of(conn, language, whys=(LEFT_WAITS,), needs=False):
    """SPOILER-SAFE (D1): {item_id: [(word, reading), …]} — the words of each item that wait for a sentence from what
    you've watched (a pick's `left` with why `LEFT_WAITS`), in the order first named; items with none left out.
    The newest pick that names a word decides it (its `words`, sent to Anki Miner; its `left`, any reason; its
    `elsewhere`): a later pick that never named it — a top-up's, for the episode's newly listed words — leaves it
    waiting, so no waiting word is lost (the lead's s2 ruling). One read of the language's picks of the items that ever
    waited (none under Allowed), in job order; `conn`: the ledger's own or a read-only one (the status record's).
    PRESTUDY-MINE: `whys`: the reasons read (`LEFT_LOOKS`); `needs`: {item_id: {key: what it waits for, None when its
    pick didn't say (an older Surasura's)}} — and a level job that named a word its own pick then didn't (it has its
    card, is known, isn't said there any more) ended that word's wait. A press's own answer (⇄, *Add now*: a line that
    can't be cut) ends none: only the word it sends, never one let go (its ask taken back before anything was sent)."""
    out = {}
    try:
        rows = conn.execute(
            "SELECT item_id, picked, words, kind FROM jobs WHERE language = ? AND picked IS NOT NULL AND NOT (kind = ? "
            "AND state = ?) AND item_id IN "
            f"(SELECT item_id FROM jobs WHERE language = ? AND ({' OR '.join(['picked LIKE ?'] * len(whys))})) ORDER BY id",
            (language, SWAP, DROPPED, language, *(f"%{why}%" for why in whys))).fetchall()
    except sqlite3.OperationalError as e:
        if "no such column" in str(e):
            return out                  # a ledger older than `picked`: nothing ever waited in it
        raise
    state = {}                          # {item_id: {(word, reading): waits?}}, insertion = first named
    for item_id, raw, asked, kind in rows:
        try:
            picked = json.loads(raw) or {}
        except ValueError:
            continue
        if not isinstance(picked, dict):
            continue
        words = state.setdefault(item_id, {})
        if needs and kind != SWAP:
            words.update(dict.fromkeys(words.keys() & set(_words(asked) or ()), False))
        parts = ("words",) if kind == SWAP else ("words", "elsewhere", "left")
        for part in parts:                                  # `left` last: a waiting word is `left`'s alone
            named = picked.get(part)
            for w in named if isinstance(named, list) else ():
                if isinstance(w, dict) and w.get("word"):
                    key = (str(w["word"]), str(w.get("reading") or ""))
                    words[key] = (w.get("needs") if needs else True) if (
                        part == "left" and w.get("why") in whys) else False
    for item_id, words in state.items():
        keys = [k for k, waits in words.items() if waits is not False]
        if keys:
            out[item_id] = {k: words[k] for k in keys} if needs else keys
    return out


def made_since(language, note_id):
    """PRESTUDY-MINE: the words Connect made cards for after note `note_id` (the last sync's newest waiting card): made
    in this run, not in the backlog yet. Read-only; empty with no ledger or one that can't be read now."""
    if not os.path.exists(path()):
        return set()
    from pathlib import Path
    try:
        conn = sqlite3.connect(Path(os.path.abspath(path())).as_uri() + "?mode=ro", uri=True, timeout=2.0)
        try:
            return {w for (w,) in conn.execute(
                "SELECT o.word FROM outcomes o JOIN jobs j ON j.id = o.job_id WHERE j.language = ? AND o.outcome = "
                "'made' AND o.note_id > ?", (language, int(note_id)))}
        finally:
            conn.close()
    except sqlite3.Error:
        return set()


def listed_of(language, item_ids, db_path=None):
    """{item_id: {word: True / False}} — whether each word a job of the item picked was on the list then (`pick`'s
    `listed`; a later job's pick over an earlier one's), read-only, without the ledger's own open (no schema written,
    no write lock): the ✓ chip's *at your level* / *below it* (Michi-CK2). Words picked before the pick said so are
    left out; none at all with no ledger, one from a newer Surasura (never read, as `TooNew` says) or one older than
    the `picked` column. Raises sqlite3.Error when it can't be read just now (busy, locked)."""
    db_path = db_path or path()
    out = {i: {} for i in item_ids}
    if not out or not os.path.exists(db_path):
        return out
    from pathlib import Path
    conn = sqlite3.connect(Path(os.path.abspath(db_path)).as_uri() + "?mode=rw", uri=True, timeout=2.0)
    try:
        conn.execute("PRAGMA query_only=ON")
        try:
            schema = conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
            cols = {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}
        except sqlite3.OperationalError as e:
            if "no such table" in str(e):
                return out                             # a ledger never set up
            raise
        if (schema and str(schema[0]).isdigit() and int(schema[0]) > SCHEMA) or "picked" not in cols:
            return out                                 # (review L-C1, L-C3) newer: never read; older: no marks yet
        ids = list(out)
        for k in range(0, len(ids), 500):
            chunk = ids[k:k + 500]
            for item_id, raw in conn.execute(
                    f"SELECT item_id, picked FROM jobs WHERE language = ? AND picked IS NOT NULL AND item_id IN "
                    f"({','.join('?' * len(chunk))}) ORDER BY id", [language] + chunk):
                try:
                    words = (json.loads(raw) or {}).get("words") or ()
                except (ValueError, AttributeError):
                    continue
                if not isinstance(words, list):
                    continue                           # (review L-S2) an odd record: no marks, never an error
                for w in words:
                    if isinstance(w, dict) and w.get("word") and isinstance(w.get("listed"), bool):
                        out[item_id][w["word"]] = w["listed"]
    finally:
        conn.close()
    return out


def homes_of(note_ids, db_path=None):
    """{note id: the deck Surasura last put its cards in} (`homes`, Kyou-SH4) for those of `note_ids` with a record,
    read-only as `listed_of` (no schema written, no write lock): *Move them to X*'s strays (`decks._find`). {} with no
    ledger or one never set up. Raises TooNew for one from a newer Surasura (its homes unknown here), sqlite3.Error
    when it can't be read just now."""
    db_path = db_path or path()
    ids = sorted({int(n) for n in note_ids})
    if not ids or not os.path.exists(db_path):
        return {}
    from pathlib import Path
    conn = sqlite3.connect(Path(os.path.abspath(db_path)).as_uri() + "?mode=rw", uri=True, timeout=2.0)
    out = {}
    try:
        conn.execute("PRAGMA query_only=ON")
        try:
            schema = conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
            if schema and str(schema[0]).isdigit() and int(schema[0]) > SCHEMA:
                raise TooNew(int(schema[0]))
            for k in range(0, len(ids), 500):
                chunk = ids[k:k + 500]
                out.update((int(n), str(d)) for n, d in conn.execute(
                    f"SELECT note_id, deck FROM homes WHERE note_id IN ({','.join('?' * len(chunk))})", chunk))
        except sqlite3.OperationalError as e:
            if "no such table" in str(e):
                return {}                              # a ledger never set up, or one from before homes
            raise
    finally:
        conn.close()
    return out



def note_lines(ledger_path, ids, language="ja", strict=False):
    """{note id: (item id, line start s, line end s, sentence)} of the notes Connect made (`outcomes`, this
    language's jobs: item ids are the language's store's), read only; {} when there's none or it can't be read now.
    The item is the one whose line the card was cut from: the job's own, or (Kantan-SD 6, *Card sentences: Best*) the
    other episode its pick names for the word (`from`). The one reader of a card's line: Piyo's translations
    (`card_translations`) and the card's sound (`sound_source`, AUDIO-FIND) ask it. `strict`: a ledger that can't be
    read just now (busy, damaged) raises its sqlite3.Error instead of answering {} — "no record" would be a wrong
    answer there. An id that isn't a number is no note."""
    if not ledger_path or not os.path.isfile(ledger_path) or not ids:
        return {}
    from pathlib import Path
    conn = sqlite3.connect(Path(ledger_path).as_uri() + "?mode=ro", uri=True, timeout=2.0, isolation_level=None)
    try:
        conn.execute("PRAGMA query_only=1")
        picks = "j.picked" if "picked" in {r[1] for r in conn.execute("PRAGMA table_info(jobs)")} else "NULL"
        ids, out, cut = sorted({int(n) for n in ids if isinstance(n, int) or str(n).isdigit()}), {}, {}
        for at in range(0, len(ids), 500):
            part = ids[at:at + 500]
            for note, item, start, end, sentence, word, reading, job, picked in conn.execute(
                    f"SELECT o.note_id, j.item_id, o.line_start, o.line_end, o.sentence, o.word, o.reading, j.id, "
                    f"{picks} FROM outcomes o JOIN jobs j ON j.id = o.job_id WHERE o.outcome = 'made' AND "
                    f"j.language = ? AND o.note_id IN ({','.join('?' * len(part))})", [language] + part):
                if job not in cut:
                    cut[job] = cut_from(picked)
                out[int(note)] = (cut[job].get((word, reading), item), start, end, sentence)
        return out
    except sqlite3.Error:
        if strict:
            raise
        return {}
    finally:
        conn.close()


def _read_only(read, db_path, none):
    """`read(conn)` on the ledger opened read only; `none` when there's no ledger, None when it can't be read now."""
    db_path = db_path or path()
    if not os.path.isfile(db_path):
        return none
    from pathlib import Path
    try:
        conn = sqlite3.connect(Path(os.path.abspath(db_path)).as_uri() + "?mode=ro", uri=True, timeout=2.0,
                               isolation_level=None)
    except (sqlite3.Error, ValueError):
        return None
    try:
        conn.execute("PRAGMA query_only=1")
        return read(conn)
    except sqlite3.Error:
        return None
    finally:
        conn.close()


def used_lines(language, db_path=None, own=None):
    """ONE-LINE (Sonic, 2026-12-17: a line that gave a card is never another word's sentence, in any job): the lines
    the cards Connect made in `language` hold now, each `sentences.norm_line`d -> a frozenset, built once a job (one
    query over the language's made outcomes; each pick then tests a line in O(1)). A note's line is its newest made
    outcome's (an in-place swap's job writes the note's new line; its Undo marks that outcome `undone`, so the old
    line is the note's again). A note the ledger knows is gone frees its line: the deleted-card look's (`deleted`),
    a done Tidy's, a finished *Undo this batch*'s — the gone notes `deleted._newer_cards` reads, and the batch undos.
    A card deleted in Anki that no look has seen yet still holds its line. Read only; an empty set when there's no
    ledger or it can't be read now (the pick's own per-job rule still holds). `Ledger.used_lines`: the same on an
    open ledger. `own` ((word, reading)): a swap's word — its own cards hold no line against it (ASK-MOVE-2: a line it
    was swapped away from, picked again; the swap's `avoid` keeps the others out)."""
    return _read_only(lambda conn: _used_lines(conn, language, own), db_path, frozenset()) or frozenset()


def held_lines(language, db_path=None):
    """ASK-WHY 2: `used_lines` with whose card holds each -> {its `norm_line`: [the words, the oldest card's first]}, for
    the journey page (`door_routes.held_route`); {} when there's no ledger, None when it can't be read now."""
    return _read_only(lambda conn: _held_lines(conn, language), db_path, {})


def _has(conn, table):
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone() \
        is not None


def _note(value):
    """A note id as the gone-set compares it: a whole number, else its text (a record edited by hand: never a reason
    to fail, and never equal to a real note's id)."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return str(value)


def _used_lines(conn, language, own=None):
    """`used_lines` on an open connection; raises its sqlite3.Error."""
    return frozenset(_held_lines(conn, language, own))


@functools.lru_cache(maxsize=1 << 15)
def _normed(sentence):
    """A card's sentence, `norm_line`d once a run: the page asks again at every return to it, and half the time went here."""
    from app.connect import sentences
    return sentences.norm_line(sentence)


def _held_lines(conn, language, own=None):
    """`held_lines` on an open connection, `own`'s cards left out (`used_lines`); raises its sqlite3.Error."""
    if not _has(conn, "outcomes"):
        return {}
    gone = set()
    if _has(conn, "deleted"):
        gone.update(_note(n) for (n,) in conn.execute("SELECT note_id FROM deleted WHERE language = ?", (language,)))
    for table, where in (("tidies", "state = 'done'"), ("undos", "finished_at IS NOT NULL")):
        if not _has(conn, table):
            continue
        for (notes,) in conn.execute(f"SELECT deleted FROM {table} WHERE language = ? AND {where} AND deleted IS NOT "
                                     "NULL", (language,)):
            try:
                gone.update(_note(n) for n in json.loads(notes) or ())
            except (TypeError, ValueError):
                continue            # (a record that can't be read frees nothing)
    line = {}
    for note, sentence, word in conn.execute(
            "SELECT o.note_id, o.sentence, o.word FROM outcomes o JOIN jobs j ON j.id = o.job_id WHERE j.language = ? AND "
            "o.outcome = 'made' AND o.note_id IS NOT NULL ORDER BY o.job_id, o.rowid", (language,)):
        line[note] = (None if own and word == own[0] else sentence, word)   # (the note's newest made outcome last)
    out = {}
    for note, (sentence, word) in line.items():
        if _note(note) in gone or not isinstance(sentence, str) or not sentence:
            continue
        text = _normed(sentence)
        if len(text) >= 2:                  # (`same_line`'s two at least: an empty line is no line)
            out.setdefault(text, []).append(word)
    return out


def timing_pick(ledger_path, language, item_id):
    """NEEDS-PLAY: (video, subtitle) Connect's latest job of the item checked the timing of — its pick's `video` and
    the library's copy of its subtitle (`copy` once the one beside its video was tried too, else `file`) — read only;
    (None, None) when there's no ledger or no such job or pick; None when it can't be read now (busy, damaged)."""
    if not ledger_path or not os.path.isfile(ledger_path) or item_id is None:
        return None, None
    from pathlib import Path
    try:
        conn = sqlite3.connect(Path(ledger_path).as_uri() + "?mode=ro", uri=True, timeout=2.0, isolation_level=None)
    except (sqlite3.Error, ValueError):
        return None
    try:
        conn.execute("PRAGMA query_only=1")
        row = conn.execute(f"SELECT picked FROM jobs WHERE language = ? AND item_id = ? {ITS_JOB}",
                           (language, item_id)).fetchone()
    except sqlite3.Error:
        return None
    finally:
        conn.close()
    try:
        picked = json.loads(row[0]) if row and row[0] else {}
    except (TypeError, ValueError):                 # (a pick that can't be read: none)
        return None, None
    if not isinstance(picked, dict):
        return None, None
    video, subtitle = picked.get("video"), picked.get("copy") or picked.get("file")
    return (video if isinstance(video, str) and video else None,
            subtitle if isinstance(subtitle, str) and subtitle else None)


def rooms(ledger_path, note_ids):
    """CARD-SOUND-WHOLE: {note id: {"room", "sides", "line_text"}} of the cards of `note_ids` Connect made from a book: its
    pick's `room` — how many letters around the card's sentence a clip may say before it says another word that was new
    (`lineup.crowded`) —, and (PLAY-PLACE) its `sides`, the letters beside its line in the book (`lineup.place`; None for
    a pick before they were kept), with that line; as the job that made it, or last gave it a sentence, kept them; none for
    a card picked before `room` was kept. Read only; raises `sqlite3.Error` when the ledger can't be read now; {} when
    there is none."""
    if not ledger_path or not os.path.isfile(ledger_path) or not note_ids:
        return {}
    from pathlib import Path
    ids, newest, jobs, out = sorted({int(n) for n in note_ids}), {}, {}, {}
    conn = sqlite3.connect(Path(os.path.abspath(ledger_path)).as_uri() + "?mode=ro", uri=True, timeout=2.0,
                           isolation_level=None)
    try:
        conn.execute("PRAGMA query_only=1")
        if "picked" not in {r[1] for r in conn.execute("PRAGMA table_info(jobs)")}:
            return {}                       # (an older Surasura's ledger: no pick kept)
        for at in range(0, len(ids), 500):
            part = ids[at:at + 500]
            for note, job, word, reading in conn.execute(
                    f"SELECT note_id, job_id, word, reading FROM outcomes WHERE outcome = 'made' AND note_id IN "
                    f"({','.join('?' * len(part))}) ORDER BY job_id, rowid", part):
                newest[note] = (job, word, reading)     # (the newest job's last)
        for note, (job, word, reading) in newest.items():
            jobs.setdefault(job, {})[(word, reading)] = note
        for job, words in jobs.items():
            row = conn.execute("SELECT picked FROM jobs WHERE id = ?", (job,)).fetchone()
            try:
                picked = (json.loads(row[0]) or {}).get("words") or () if row and row[0] else ()
            except (TypeError, ValueError, AttributeError):
                continue                    # (a pick that can't be read judges nothing)
            for w in picked if isinstance(picked, list) else ():
                room = w.get("room") if isinstance(w, dict) else None
                if not (isinstance(room, list) and len(room) == 2 and all(isinstance(n, int) for n in room)):
                    continue
                note = words.get((w.get("word"), w.get("reading")))
                if note is not None:
                    sides = w.get("sides")
                    if not (isinstance(sides, list) and len(sides) == 2 and all(isinstance(s, str) for s in sides)):
                        sides = None
                    out[note] = {"room": room, "sides": sides, "line_text": w.get("line_text")}
    finally:
        conn.close()
    return out


def cut_from(picked):
    """{(word, reading): item id} of a job's words cut from another episode's line (its pick's `from`, the JSON text
    the ledger keeps); {} for none, or a pick that can't be read."""
    try:
        words = (json.loads(picked) or {}).get("words") or () if picked else ()
    except (TypeError, ValueError, AttributeError):
        return {}
    out = {}
    try:
        for w in words:
            if isinstance(w, dict) and isinstance(w.get("from"), int) and not isinstance(w.get("from"), bool):
                out[(w.get("word"), w.get("reading"))] = w["from"]
    except TypeError:                   # (`words` not a list, a word that can't be a key: a pick that can't be read)
        return {}
    return out


def _put_in(db_path):
    """LEDGER-ASIDE: a kill between a damaged ledger's move to the trash and the new one's: finished before any open, so
    no empty ledger takes its place."""
    from app.connect import ledger_aside
    try:
        ledger_aside.finish(db_path)
    except OSError as e:
        raise sqlite3.OperationalError(f"Connect's new ledger can't be put in its place now: {e}") from e


class Ledger:
    """One connection to the ledger; `with Ledger() as ledger:` closes it."""

    def __init__(self, db_path=None):
        db_path = db_path or path()
        os.makedirs(os.path.dirname(db_path), exist_ok=True)
        if not os.path.exists(db_path) and os.path.exists(db_path + ".new"):
            _put_in(db_path)
        self.conn = sqlite3.connect(db_path, timeout=5.0, isolation_level=None)
        try:
            self._set_up()
        except BaseException:           # (a damaged one: left open, it couldn't be set aside)
            self.conn.close()
            raise

    def _set_up(self):
        self.conn.execute("PRAGMA busy_timeout=5000")
        for wait in (0.05, 0.1, 0.2, 0.4, 0.8, 1.6, None):
            try:            # two Connects opening a new ledger at once: switching it to WAL skips the busy handler
                self.conn.execute("PRAGMA journal_mode=WAL")
                break
            except sqlite3.OperationalError as e:
                if wait is None or "locked" not in str(e):
                    raise
                time.sleep(wait)
        self._uid = None
        self._refuse_newer()
        with self.transaction():
            for sql in _SCHEMA_SQL + _RUNNER_SQL:
                self.conn.execute(sql)
            have = {row[1] for row in self.conn.execute("PRAGMA table_info(jobs)")}
            for name, decl in _ADDED_COLUMNS:
                if name not in have:
                    self.conn.execute(f"ALTER TABLE jobs ADD COLUMN {name} {decl}")
            for sql in _REASON_AT_SQL:
                self.conn.execute(sql)
            self._swap_beside()
            self._needs_v4()
            self._read_again()
            self.conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('schema', ?)", (str(SCHEMA),))
            # this ledger's own name in its jobs' tags: a ledger made again never reuses a lost one's tags
            self.conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('uid', ?)", (uuid.uuid4().hex[:8],))
            self.conn.execute("UPDATE meta SET value = ? WHERE key = 'schema' AND CAST(value AS INTEGER) < ?",
                              (str(SCHEMA), SCHEMA))

    def _swap_beside(self):
        """PRESS-POWER (inside the opening transaction, the columns in): `one_open_job` made — again, without swap jobs, in
        a ledger whose index still counts them. No SCHEMA bump: an older Surasura keeps the index it finds, and reads two
        open jobs."""
        row = self.conn.execute("SELECT sql FROM sqlite_master WHERE type = 'index' AND name = 'one_open_job'"
                                ).fetchone()
        if row is not None and "kind" not in (row[0] or ""):
            self.conn.execute("DROP INDEX one_open_job")
        self.conn.execute(ONE_OPEN_JOB)

    def _read_again(self):
        """READING-RULE (inside the opening transaction): the pairs kept from before a word was read as the dictionary
        reads it (`reading_data`: 鍛冶 タンヤ, now カジ) are its pairs now, once a table: a word skipped, refused or
        carded stays so. Where one job holds both (欠片 ケッペン and カケラ), the stronger answer takes the pair and the
        other keeps the old one: no row goes. No SCHEMA bump: an older Surasura reads them as any pair."""
        try:
            from app import reading_data
            revision = reading_data.REVISION
        except Exception:
            return
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (READ_AS,)).fetchone()
        if row is not None and row[0] == revision:
            return
        now, run = reading_data.now, self.conn.execute
        for name in ("deleted", "swaps", "listed"):
            for rowid, word, was in run(f"SELECT rowid, word, reading FROM {name} WHERE language = 'ja'").fetchall() \
                    if _has(self.conn, name) else ():
                if now(word, was) != was:
                    run(f"UPDATE OR REPLACE {name} SET reading = ? WHERE rowid = ?", (now(word, was), rowid))
        strength = {"made": 3, "skipped": 2, "uncertain": 0, "not_attempted": 0}    # (any refusal: 1)
        for rowid, job, word, was, said in run("SELECT o.rowid, o.job_id, o.word, o.reading, o.outcome FROM outcomes o "
                                               "JOIN jobs j ON j.id = o.job_id WHERE j.language = 'ja'").fetchall():
            new = now(word, was)
            if new == was:
                continue
            held = run("SELECT rowid, outcome FROM outcomes WHERE job_id = ? AND word = ? AND reading = ?",
                       (job, word, new)).fetchone()
            if held is not None:
                if strength.get(held[1], 1) >= strength.get(said, 1):
                    continue
                run("UPDATE outcomes SET reading = char(0) WHERE rowid = ?", (rowid,))     # (no word's: "" may be one)
                run("UPDATE outcomes SET reading = ? WHERE rowid = ?", (was, held[0]))
            run("UPDATE outcomes SET reading = ? WHERE rowid = ?", (new, rowid))

        def reread(x):
            """A job's words or pick, each pair in it as now: [word, reading] or {"word", "reading"}."""
            if isinstance(x, dict):
                x = {k: reread(v) for k, v in x.items()}
                if isinstance(x.get("word"), str) and isinstance(x.get("reading"), str):
                    x["reading"] = now(x["word"], x["reading"])
            elif isinstance(x, list):
                x = [reread(v) for v in x]
                if len(x) == 2 and isinstance(x[0], str) and isinstance(x[1], str):     # (two words are no pair)
                    x[1] = now(*x)
            return x

        for job, *texts in run("SELECT id, words, picked, skipped FROM jobs WHERE language = 'ja'").fetchall():
            new = []
            for text in texts:
                try:
                    old = json.loads(text) if text else None
                    again = reread(old)
                    new.append(text if again == old else json.dumps(again, ensure_ascii=False))
                except ValueError:
                    new.append(text)
            if new != texts:
                run("UPDATE jobs SET words = ?, picked = ?, skipped = ? WHERE id = ?", (*new, job))
        run("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (READ_AS, revision))

    def _needs_v4(self):
        """SCHEMA 4's *Needs you* (inside the opening transaction): its columns, and one open entry per language +
        kind + item (SCHEMA 3's index counted only unseen ones; an older duplicate is closed as fixed first)."""
        have = {row[1] for row in self.conn.execute("PRAGMA table_info(needs)")}
        for name, decl in _NEEDS_COLUMNS:
            if name not in have:
                self.conn.execute(f"ALTER TABLE needs ADD COLUMN {name} {decl}")
                if name == "seen_at" and "seen" in have:        # SCHEMA 3's shown ones stay shown
                    self.conn.execute("UPDATE needs SET seen_at = at WHERE seen = 1")
        if self.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'one_open_need'").fetchone():
            return
        self.conn.execute("DROP INDEX IF EXISTS one_need")
        self.conn.execute("UPDATE needs SET fixed_at = at WHERE fixed_at IS NULL AND id NOT IN (SELECT MAX(id) FROM "
                          "needs WHERE fixed_at IS NULL GROUP BY language, kind, COALESCE(item_id, -1))")
        self.conn.execute("CREATE UNIQUE INDEX one_open_need ON needs (language, kind, COALESCE(item_id, -1)) "
                          "WHERE fixed_at IS NULL")

    def _refuse_newer(self):
        if not self.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'meta'").fetchone():
            return
        row = self.conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
        try:
            schema = int(row[0]) if row else 0
        except (TypeError, ValueError):
            schema = SCHEMA + 1             # a schema that can't be read is no schema this Surasura knows
        if schema > SCHEMA:
            raise TooNew(row[0] if row else None)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self):
        self.conn.close()

    def transaction(self):
        return _Transaction(self.conn)

    def job(self, language, item_id):
        """The item's latest job as a dict, or None — its own open one before any press's (`ITS_JOB`)."""
        cur = self.conn.execute(f"SELECT * FROM jobs WHERE language = ? AND item_id = ? {ITS_JOB}", (language, item_id))
        row = cur.fetchone()
        return None if row is None else self._tagged(dict(zip([d[0] for d in cur.description], row)))

    def jobs(self, language=None, states=None):
        sql, params = "SELECT * FROM jobs WHERE 1 = 1", []
        if language:
            sql += " AND language = ?"
            params.append(language)
        if states:
            sql += f" AND state IN ({','.join('?' * len(states))})"
            params += list(states)
        cur = self.conn.execute(sql + " ORDER BY id", params)
        names = [d[0] for d in cur.description]
        return [self._tagged(dict(zip(names, r))) for r in cur.fetchall()]

    def tag_id(self, job_id):
        """The job's name in its Anki tag and run folder (`<ledger uid>-<job id>`): unique past a lost ledger
        (adversary P2.4-A #14), so an old job's notes are never counted as a new one's."""
        if self._uid is None:
            row = self.conn.execute("SELECT value FROM meta WHERE key = 'uid'").fetchone()
            self._uid = row[0] if row else "0"
        return f"{self._uid}-{job_id}"

    def _tagged(self, job):
        job["tag"] = self.tag_id(job["id"])
        return job

    def has_work(self, language, item_id):
        """An open job of the item's own, or its mining done (`MINED`; its receipt may not be written yet): never queue the
        item again. A press's job, open or done, is none (MINED-BY-PRESS)."""
        marks = ",".join("?" * len(OPEN))
        return self.conn.execute(f"SELECT 1 FROM jobs WHERE language = ? AND item_id = ? AND ((state IN ({marks}) AND "
                                 f"kind != ?) OR ({MINED})) LIMIT 1",
                                 (language, item_id) + OPEN + (SWAP,)).fetchone() is not None

    def own_work(self, language, item_id):
        """`has_work` without a level job: a moved word's job (`level.BEST`) is no mining of its episode."""
        marks = ",".join("?" * len(OPEN))
        return self.conn.execute(f"SELECT 1 FROM jobs WHERE language = ? AND item_id = ? AND ((state IN ({marks}) AND "
                                 f"kind NOT IN (?, ?)) OR ({MINED})) LIMIT 1",
                                 (language, item_id) + OPEN + NOT_ITS_OWN).fetchone() is not None

    def _owe(self, language, item_id, kind, source, event_id, asked_at):
        """A mining refused only because a level job is open on the item (one open job an item): owed, queued once that
        job ends (`inbox._owed`, which asks whether its reason still stands). An ask's outranks the line's."""
        if not self.own_work(language, item_id):
            owed = self.owed(language)
            if asked_at or (owed.get(item_id) or (None,))[0] != ASKED:
                self.record_owed(language, {**owed, item_id: [kind, source, event_id, asked_at]})

    def owed(self, language):
        """{item id: [kind, source, event id, asked at]} of the minings a level job stood in the way of (`_owe`)."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (OWED + language,)).fetchone()
        try:
            return {int(i): list(v) for i, v in json.loads(row[0]).items()} if row else {}
        except (ValueError, TypeError, AttributeError):
            return {}

    def record_owed(self, language, owed):
        if owed:
            self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (OWED + language, json.dumps(owed)))
        else:
            self.conn.execute("DELETE FROM meta WHERE key = ?", (OWED + language,))

    def queue(self, language, item_id, source, event_id, store_id=None, kind=MINE):
        """A `queued` job for the item -> its id, or None when it already has work. `store_id`: the store it was read
        from (the runner refuses a job of another store); `kind`: MINE, or SHOW (Michi-EO)."""
        if self.has_work(language, item_id):
            self._owe(language, item_id, kind, source, event_id, None)
            return None
        now = _now()
        cur = self.conn.execute("INSERT INTO jobs (language, item_id, state, source, event_id, created_at, updated_at, "
                                "store_id, kind) VALUES (?, ?, 'queued', ?, ?, ?, ?, ?, ?)",
                                (language, item_id, source, event_id, now, now, store_id, kind))
        return cur.lastrowid

    def queue_swap(self, language, item_id, word, reading, asked_at, store_id=None):
        """Kantan-SL: a `queued` job of kind `swap` for the item, naming one word ((word, reading); reading "" when the
        old card doesn't say) -> its id, or None while the item has another swap's job, one under way, or an asked one
        about to go (the swap is tried again at the next look). PRESS-POWER: never behind the episode's own job while
        that one only waits (the charger, the cap, its pre-study mark …) or stands in line unasked — a press goes first,
        and that job picks after it, the word made."""
        marks = ",".join("?" * len(OPEN))
        if self.conn.execute(f"SELECT 1 FROM jobs WHERE language = ? AND item_id = ? AND state IN ({marks}) AND "
                             "(kind = ? OR state NOT IN ('queued', 'waiting') OR (state = 'queued' AND asked_at IS NOT "
                             "NULL)) LIMIT 1", (language, item_id) + OPEN + (SWAP,)).fetchone():
            return None
        now = _now()
        cur = self.conn.execute("INSERT INTO jobs (language, item_id, state, source, event_id, created_at, updated_at, "
                                "kind, words, store_id, asked_at) VALUES (?, ?, 'queued', 'swap', NULL, ?, ?, ?, ?, ?, ?)",
                                (language, item_id, now, now, SWAP, json.dumps([[str(word), str(reading or "")]],
                                                                               ensure_ascii=False), store_id, asked_at))
        return cur.lastrowid

    def ever_had_job(self, language, item_id):
        """Michi-EO: has the item had any job, in any state (a show's catch-up queues only a part that never had)? One
        the first run's *Not now* set aside (Kantan-B2b) doesn't count: your *Mine now* on a later part brings it. Nor
        does one card made from it (`NOT_ITS_OWN`)."""
        return self.conn.execute("SELECT 1 FROM jobs WHERE language = ? AND item_id = ? AND NOT (state = 'skipped' "
                                 "AND reason IS ?) AND kind NOT IN (?, ?) LIMIT 1",
                                 (language, item_id, FIRST_RUN_ASIDE) + NOT_ITS_OWN).fetchone() is not None

    def held_back(self, language, item_ids):
        return held_back_of(self.conn, language, item_ids)

    def one_by_one(self, language, item_id):
        """MINED-BY-PRESS: the notes made one by one from the item (`NOT_ITS_OWN`'s jobs), as a set: none is its mining."""
        return {row[0] for row in self.conn.execute(
            "SELECT o.note_id FROM jobs j JOIN outcomes o ON o.job_id = j.id AND o.outcome = 'made' AND o.note_id IS NOT "
            "NULL WHERE j.language = ? AND j.item_id = ? AND j.kind IN (?, ?)", (language, item_id) + NOT_ITS_OWN)}

    def held_back_gap(self, language):
        """The gap whose card asks about them (0: there were none), or None: not looked for yet (`inbox._held_back`)."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (HELD_BACK + language,)).fetchone()
        return None if row is None else int(row[0])

    def record_held_back(self, language, gap_id):
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (HELD_BACK + language, str(gap_id)))

    def mined_from_log(self, language):
        """Kantan-B2b: has Connect ever finished an episode from the placement log in this language, with cards (a
        `done` job with its event, no ask, and a card made)? Only that lifts the first run's hold on an old unanswered
        line: a job only queued (3.0.15's, its episode never reached), one part-way, or one your *Mine now* moved
        first never does. An ask's, a gap's or a level job's carries no event."""
        return self.conn.execute(
            "SELECT 1 FROM jobs j WHERE j.language = ? AND j.event_id IS NOT NULL AND j.asked_at IS NULL AND "
            "j.state = ? AND EXISTS (SELECT 1 FROM outcomes o WHERE o.job_id = j.id AND o.outcome = 'made') LIMIT 1",
            (language, DONE)).fetchone() is not None

    def set_aside_first_run(self, language):
        """Kantan-B2b (*Not now* on the first run's line): every job the placement log queued that hasn't started (no
        ask on it, never reached Anki Miner) set aside — `skipped` for FIRST_RUN_ASIDE, its row the learner's *Mine*
        again — inside the caller's transaction or its own -> how many. A job part-way stays where it stopped, and one
        you stopped (*Stop*: its `stopped:` record) stays stopped, its reason kept (the review's refuter, KB2B-6)."""
        marks = ",".join("?" * (len(BEFORE_MINING) - 1))
        sql = (f"UPDATE jobs SET state = 'skipped', reason = ?, resume = NULL, updated_at = ? WHERE language = ? AND "
               f"event_id IS NOT NULL AND asked_at IS NULL AND (state = 'queued' OR (state = 'waiting' AND "
               f"(resume IS NULL OR resume IN ({marks})))) AND NOT EXISTS (SELECT 1 FROM batches b WHERE "
               f"b.job_id = jobs.id AND b.state != 'refused') AND NOT EXISTS (SELECT 1 FROM meta m WHERE "
               f"m.key = ? || jobs.id)")
        params = (FIRST_RUN_ASIDE, _now(), language) + BEFORE_MINING[1:] + (STOPPED,)
        if self.conn.in_transaction:
            return self.conn.execute(sql, params).rowcount
        with self.transaction():
            return self.conn.execute(sql, params).rowcount

    def back_from_aside(self, language):
        """Kantan-B2b (the first run's *Make cards*, after a *Not now*): the jobs it set aside queued again, oldest
        first, where the item has no other open job of its own and isn't mined (your *Mine now* mined it meanwhile) -> how many.
        One whose item left the top 20 meanwhile is dropped at its turn, as any (`runner._job`)."""
        marks = ",".join("?" * len(OPEN))
        n = 0
        with self.transaction():            # one row at a time: never two open jobs of one item (one_open_job)
            for job_id, item_id in self.conn.execute("SELECT id, item_id FROM jobs WHERE language = ? AND state = "
                                                     "'skipped' AND reason = ? ORDER BY id",
                                                     (language, FIRST_RUN_ASIDE)).fetchall():
                n += self.conn.execute(
                    f"UPDATE jobs SET state = 'queued', reason = NULL, updated_at = ? WHERE id = ? AND NOT EXISTS "
                    f"(SELECT 1 FROM jobs WHERE language = ? AND item_id = ? AND ((state IN ({marks}) AND kind != ?) OR "
                    f"({MINED})))", (_now(), job_id, language, item_id) + OPEN + (SWAP,)).rowcount
        return n

    def jobs_lost(self, language):
        """LEDGER-ASIDE: were the jobs lost with a damaged ledger, nothing asked about it yet (`inbox.consume`)?"""
        return self.conn.execute("SELECT 1 FROM meta WHERE key = ?", (JOBS_LOST + language,)).fetchone() is not None

    def notes_elsewhere(self, language):
        """ANKI-PROFILE: the deleted-card look's last answer about profiles -> (the Anki profile it looked in, {ids of
        the library's notes that are in another profile}), or None before its first look."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (ELSEWHERE + language,)).fetchone()
        try:
            kept = json.loads(row[0]) if row else None
            return (kept["profile"], {int(n) for n in kept["notes"]}) if kept else None
        except (ValueError, KeyError, TypeError):
            return None

    def keep_elsewhere(self, language, profile, notes):
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (
            ELSEWHERE + language, json.dumps({"profile": profile, "notes": sorted(notes)}, ensure_ascii=False)))

    def made_before(self, note_id):
        """Did Connect make a card older than `note_id` (Anki's note ids count time)? One indexed look."""
        return self.conn.execute("SELECT 1 FROM outcomes WHERE outcome = 'made' AND note_id < ? LIMIT 1",
                                 (int(note_id),)).fetchone() is not None

    def last_read(self, language):
        """When Connect last read the language's placement log, or None."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (f"last_read:{language}",)).fetchone()
        return row[0] if row else None

    def mark_read(self, language):
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"last_read:{language}", _now()))

    def add_gap(self, language, items):
        """A gap's record: the top-20 items with no cards, from the last read to now -> its id."""
        cur = self.conn.execute("INSERT INTO gaps (language, since, until, items) VALUES (?, ?, ?, ?)",
                                (language, self.last_read(language), _now(), json.dumps(list(items))))
        return cur.lastrowid

    def gaps(self, language, unnoticed=False):
        """Every gap recorded for the language (newest last), each {id, since, until, items, noticed}: what 3.0's
        *Needs you* offers (*Make their cards* · *Leave them*)."""
        cur = self.conn.execute("SELECT * FROM gaps WHERE language = ?" + (" AND noticed = 0" if unnoticed else "")
                                + " ORDER BY id", (language,))
        return [_gap_row(cur, r) for r in cur.fetchall()]

    def mark_noticed(self, ids):
        self.conn.executemany("UPDATE gaps SET noticed = 1 WHERE id = ?", [(i,) for i in ids])

    # --- P2.2: the level raise (HC-N38 / N53) ---------------------------------------------------------------- #

    def job_by_id(self, job_id):
        """One job as a dict (its `words` read back as a list of (word, reading)), or None."""
        cur = self.conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,))
        row = cur.fetchone()
        if row is None:
            return None
        out = self._tagged(dict(zip([d[0] for d in cur.description], row)))
        out["words"] = _words(out.get("words"))
        return out

    def in_flight(self, language):
        """Is a job of the language past its start (picking … ordering, or waiting mid-way)? Then the list it reads
        may be the one just replaced: the level raise waits for it. Never one you stopped (`held_by_stop`): it stands
        there until you ask again, for weeks (MINE-STUDIED: no mined episode got a new word meanwhile)."""
        return any(state != "waiting" or not self.held_by_stop({"id": job_id, "asked_at": asked})
                   for job_id, state, asked in self._part_way(language))

    def _part_way(self, language):
        marks = ",".join("?" * len(IN_FLIGHT))
        return self.conn.execute(f"SELECT id, state, asked_at FROM jobs WHERE language = ? AND (state IN ({marks}) OR "
                                 "(state = 'waiting' AND resume IS NOT NULL))", (language,) + IN_FLIGHT).fetchall()

    def first_past_stops(self, language):
        """MINE-STUDIED: once a language, the first look at the list since a stopped job no longer holds it up (inside the
        caller's transaction) -> True when one stands part-way: the list grew behind it, for weeks perhaps."""
        if self.conn.execute("SELECT 1 FROM meta WHERE key = ?", (PAST_STOPS + language,)).fetchone():
            return False
        self.conn.execute("INSERT INTO meta (key, value) VALUES (?, ?)", (PAST_STOPS + language, _now()))
        return bool(self._part_way(language))

    def _not_started(self, job_id):
        """Queued, or waiting with nothing picked yet: it can still gain words or be dropped."""
        row = self.conn.execute("SELECT state, resume FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return row is not None and (row[0] == "queued" or (row[0] == "waiting" and row[1] is None))

    def mined(self, language, item_id):
        """Has Connect finished mining the item (`MINED`)? The store's receipt says so too, once written."""
        return self.conn.execute(f"SELECT 1 FROM jobs WHERE language = ? AND item_id = ? AND {MINED} LIMIT 1",
                                 (language, item_id)).fetchone() is not None

    def queue_level(self, language, item_id, words, source="level", store_id=None, asked_at=None):
        """A `queued` job of kind `level` for an item already mined, naming only `words` ((word, reading) pairs) ->
        its id. A level job still waiting gains the words (-> its id). Another open job of the item's own -> None: a first
        mining not started picks from the list as it is now, so the new words are its already. Kantan-SD: a Best
        sentence's job (`level.BEST`) and a raise's never share one (each keeps its own rules: the watched drop, the
        unlisted word) -> None. TOP-UP (3.0.21): `asked_at` — *Mine the new words*' press time (`stamp`): the job goes
        first and past the cap as an ask does (`runner.held_by_cap`); a waiting job it joins gains it and `source`."""
        words = sorted({(str(w), str(r)) for w, r in words or ()})
        if not words:
            return None
        marks = ",".join("?" * len(OPEN))
        row = self.conn.execute(f"SELECT id, kind, state, words, source FROM jobs WHERE language = ? AND item_id = ? "
                                f"AND state IN ({marks}) AND kind != ? ORDER BY id DESC LIMIT 1",   # (never a press's)
                                (language, item_id) + OPEN + (SWAP,)).fetchone()
        now = _now()
        if row is not None:
            job_id, kind, state, had, was = row
            if kind != LEVEL or not self._not_started(job_id) or (was == BEST_SOURCE) != (source == BEST_SOURCE):
                return None
            merged = sorted(set(_words(had)) | set(words))
            self.conn.execute("UPDATE jobs SET words = ?, updated_at = ? WHERE id = ?",
                              (json.dumps(merged, ensure_ascii=False), now, job_id))
            if asked_at or was == "level":  # the press's job now (its source: the inbox never un-asks it); a raise's
                # job from before 3.0.18 (`runner.LEVEL_DROPPED`'s) joined by a top-up is the top-up's, never dropped
                self.conn.execute("UPDATE jobs SET asked_at = COALESCE(?, asked_at), source = ? WHERE id = ?",
                                  (asked_at, source, job_id))
            return job_id
        cur = self.conn.execute("INSERT INTO jobs (language, item_id, state, source, event_id, created_at, updated_at, "
                                "kind, words, store_id, asked_at) VALUES (?, ?, 'queued', ?, NULL, ?, ?, ?, ?, ?, ?)",
                                (language, item_id, source, now, now, LEVEL, json.dumps(words, ensure_ascii=False),
                                 store_id, asked_at))
        return cur.lastrowid

    def keep_words(self, job_id, words):
        """VIDEO-SEASON: a waiting level job keeps only `words` (the others moved to jobs of their own)."""
        self.conn.execute("UPDATE jobs SET words = ?, updated_at = ? WHERE id = ?",
                          (json.dumps(sorted(set(words)), ensure_ascii=False), _now(), job_id))

    def waiting_words(self, language, whys=(LEFT_WAITS,), needs=False):
        """SPOILER-SAFE: `waiting_of` for the items no open job of their own holds (it picks them again itself)."""
        found = waiting_of(self.conn, language, whys, needs)
        if found:
            marks = ",".join("?" * len(OPEN))
            for (item_id,) in self.conn.execute(f"SELECT DISTINCT item_id FROM jobs WHERE language = ? AND state IN "
                                                f"({marks}) AND kind != ?", (language,) + OPEN + (SWAP,)):
                found.pop(item_id, None)
        return found

    def relooked(self, language):
        """PRESTUDY-MINE: what the last look over the left-out words read (`verbs.relook_stamp`), or None."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (f"relooked:{language}",)).fetchone()
        return row[0] if row else None

    def record_relook(self, language, stamp):
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"relooked:{language}", stamp))

    def look_moves(self, language):
        """PRESTUDY-MINE: numbers that move when a card is made, when one goes (`_used_lines`'s three records: its line
        is free), when an ask is taken back and when a job ends — but a look's own (`BEST_SOURCE`), or a look that made
        nothing would ask for the next one. Counts alone: no pick is read."""
        out = [self.conn.execute("SELECT MAX(rowid) FROM outcomes").fetchone()[0], self.conn.execute(
            f"SELECT COUNT(*) FROM jobs WHERE language = ? AND state NOT IN ({','.join('?' * len(OPEN))}) AND "
            "source IS NOT ?", (language,) + OPEN + (BEST_SOURCE,)).fetchone()[0]]
        for table, where in (("deleted", "1"), ("tidies", "state = 'done'"), ("undos", "finished_at IS NOT NULL"),
                             ("swaps", "state = 'dropped'")):
            out.append(self.conn.execute(f"SELECT COUNT(*) FROM {table} WHERE language = ? AND {where}",
                                         (language,)).fetchone()[0] if _has(self.conn, table) else 0)
        return out

    def unwait_gone(self, language, item_id, keys, why=LEFT_OFF_LIST):
        """SPOILER-SAFE (Sonic, 12-09): the item's waiting `keys` that left the list stop waiting — each pick's `left`
        entry for one of them that waits says `why` instead (VIDEO-SEASON: `LEFT_ELSEWHERE`, moved to another episode's
        line; the newest pick naming it decides, as
        `waiting_of` reads; Anki Miner's answers, `outcomes`, untouched) -> the picks rewritten. Inside the caller's
        transaction; only the item's picks that ever waited are read."""
        gone, n = set(keys), 0
        for job_id, raw in self.conn.execute("SELECT id, picked FROM jobs WHERE language = ? AND item_id = ? AND picked "
                                             "LIKE ?", (language, item_id, f"%{LEFT_WAITS}%")).fetchall():
            try:
                picked = json.loads(raw)
            except ValueError:
                continue
            left = picked.get("left") if isinstance(picked, dict) else None
            hit = False
            for w in left if isinstance(left, list) else ():
                if isinstance(w, dict) and w.get("why") == LEFT_WAITS and \
                        (str(w.get("word")), str(w.get("reading") or "")) in gone:
                    w["why"], hit = why, True
            if hit:
                self.conn.execute("UPDATE jobs SET picked = ? WHERE id = ?",
                                  (json.dumps(picked, ensure_ascii=False), job_id))
                n += 1
        return n

    def marks_asked(self, language):
        """MINE-STUDIED: {item id: its mark's date} of the pre-studied marks Connect has asked cards for
        (`level.ask_marked`), or None before its first look at them."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (MARKS + language,)).fetchone()
        try:
            return {int(i): at for i, at in json.loads(row[0]).items()} if row else None
        except (ValueError, TypeError, AttributeError):
            return None

    def record_marks(self, language, asked):
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (MARKS + language, json.dumps(asked)))

    def forget_marks(self, language):
        """The next look at the marks is a first one (*Mine only episodes I've pre-studied* off)."""
        self.conn.execute("DELETE FROM meta WHERE key = ?", (MARKS + language,))

    def keep_marked(self, language, item_id, source):
        """MINE-STUDIED: the item's own first mining, not started, is its mark's now (`source`: `inbox.keeps`, its place
        never drops it) -> whether there is one."""
        job = self.job(language, item_id)
        if job is None or job["kind"] not in (MINE, SHOW) or not self._not_started(job["id"]):
            return False
        self.conn.execute("UPDATE jobs SET source = ? WHERE id = ?", (source, job["id"]))
        return True

    def mined_items(self, language):
        """TOP-UP: every item a first mining finished (`mined`, one read for all)."""
        return {row[0] for row in self.conn.execute(
            f"SELECT DISTINCT item_id FROM jobs WHERE language = ? AND {MINED}", (language,))}

    def recorded_list(self, language):
        """(the run signature of the list Connect last looked at, its keys as a set of (word, reading)), or
        (None, None) before the first look."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (f"listed:{language}",)).fetchone()
        if row is None:
            return None, None
        keys = {(w, r) for w, r in self.conn.execute("SELECT word, reading FROM listed WHERE language = ?",
                                                     (language,))}
        return row[0], keys

    def record_list(self, language, signature, keys):
        """The list as looked at now (inside the caller's transaction)."""
        self.conn.execute("DELETE FROM listed WHERE language = ?", (language,))
        self.conn.executemany("INSERT OR IGNORE INTO listed (language, word, reading) VALUES (?, ?, ?)",
                              [(language, str(w), str(r)) for w, r in keys])
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"listed:{language}", signature))

    def forget_list(self, language):
        """Connect switched on again: the next look records the list and mines nothing (inside the caller's
        transaction)."""
        self.conn.execute("DELETE FROM listed WHERE language = ?", (language,))
        self.conn.execute("DELETE FROM meta WHERE key = ?", (f"listed:{language}",))

    def mark_new_files(self, language, since):
        """Kantan-MO: Connect's own Generate after mining new files ran (`runner.Steps.generate_after`): the items
        mined since `since` (this run's start) were mined from a list that didn't have their own new words yet — the
        next list look gives them those (`level.check`). The mark names those items, never a time: an episode mined
        after it (from a list that already held its words) is never given a level job by it (train 56's keeper F1). A
        mark not yet taken keeps its items. Inside the caller's transaction."""
        items = set(self.take_new_files(language) or ()) | set(self.mined_since(language, since))
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                          (f"new_files:{language}", json.dumps(sorted(items))))

    def take_new_files(self, language):
        """The items the mark `mark_new_files` left, taken (cleared) — or None. A mark an older ledger wrote (a bare
        time) is dropped, never read as every episode mined since. Inside the caller's transaction."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (f"new_files:{language}",)).fetchone()
        if row is None:
            return None
        self.conn.execute("DELETE FROM meta WHERE key = ?", (f"new_files:{language}",))
        try:
            items = json.loads(row[0])
        except (TypeError, ValueError):
            return None
        return [i for i in items if isinstance(i, int)] if isinstance(items, list) else None

    def mined_since(self, language, since):
        """[item ids] mined (`MINED`) at or after `since`, in the order they ended."""
        rows = self.conn.execute(f"SELECT item_id, MAX(updated_at) FROM jobs WHERE language = ? AND {MINED} AND "
                                 "updated_at >= ? GROUP BY item_id ORDER BY MAX(updated_at)",
                                 (language, since)).fetchall()
        return [r[0] for r in rows]

    def owe_resort(self, language):
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"resort_due:{language}", _now()))

    def resort_owed(self, language):
        """When a re-sort became owed (the list moved), or None: the runner's ordering step pays it (P2.4)."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (f"resort_due:{language}",)).fetchone()
        return row[0] if row else None

    def resort_paid(self, language):
        self.conn.execute("DELETE FROM meta WHERE key = ?", (f"resort_due:{language}",))

    def drop(self, language, item_id, reason, swaps=True, job_id=None):
        """The item's job, if it hasn't started (an item that left the top 20 before mining) -> dropped or not. Once
        mining has started, it finishes (02 §2). `swaps` False: a press's one-word job of the item stays (PRESS-POWER:
        it names its line, not the top 20). `job_id`: that one job alone, never the item's other open one."""
        marks = ",".join("?" * (len(BEFORE_MINING) - 1))
        cur = self.conn.execute(f"UPDATE jobs SET state = 'dropped', reason = ?, resume = NULL, updated_at = ? "
                                f"WHERE language = ? AND item_id = ? AND (state = 'queued' OR (state = 'waiting' AND "
                                f"(resume IS NULL OR resume IN ({marks})))) AND (? OR kind != ?) AND (? IS NULL OR id = ?)",
                                (reason, _now(), language, item_id) + BEFORE_MINING[1:] + (bool(swaps), SWAP, job_id, job_id))
        if cur.rowcount > 0:                # its troubles went with it (03 §4: fixed by itself, IK P2.5 #3)
            # Kura-AB5 (11-20 report: the card went and came back as the parts left the top 20): a book's question
            # another waiting part still holds stays — `runner._book_orphans` lets it go once none does
            held = [r[0] for r in self.conn.execute(
                "SELECT n.say FROM needs n WHERE n.language = ? AND n.item_id = ? AND n.kind = ? AND "
                "n.fixed_at IS NULL AND EXISTS (SELECT 1 FROM jobs j WHERE j.language = n.language AND "
                "j.state = 'waiting' AND "
                "j.item_id != n.item_id AND j.reason = n.say)", (language, item_id, BOOK_AUDIO_NEED))]
            if not swaps or job_id is not None:         # the job that stays keeps its own question
                held += [r[0] for r in self.conn.execute("SELECT reason FROM jobs WHERE language = ? AND item_id = ? AND "
                                                         "state = 'waiting' AND reason IS NOT NULL", (language, item_id))]
            for row in self.fix(language, item_id=item_id, keep=held):
                _log.info("Connect: fixed by itself (%s, %s): %s", language, row["kind"], row["say"])
        return cur.rowcount > 0

    # --- P4.1: asked mining (C2 / C3) ------------------------------------------------------------------------- #

    def asks_from(self, language):
        """The asks watermark (`asks_from:<lang>`): an ask made before it is never mined, or None (never set)."""
        return asks_from_in(self.conn, language)

    def set_asks_from(self, language, at=None):
        """The asks watermark at `at` (default now, the store's stamp format), inside the caller's transaction."""
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                          (ASKS_FROM + language, at or stamp()))

    def ask(self, language, item_id, asked_at, store_id=None):
        """An ask for the item (the store's `mine_asked`, C2) -> ("queued", job id): a new job of kind `asked`, by
        `user`; ("moved", job id): the item's open job now carries it (it goes first — *Mine now* — and stays what it
        was: it makes no deleted word again, IK S1); None: a job already holds this very ask, however it ended (any
        ending uses the ask up, IK S4). Inside the caller's transaction."""
        if ask_recorded_in(self.conn, language, item_id, asked_at):
            return None
        marks = ",".join("?" * len(OPEN))
        row = self.conn.execute(f"SELECT id FROM jobs WHERE language = ? AND item_id = ? AND state IN ({marks}) "
                                "ORDER BY kind = ?, id DESC LIMIT 1",       # (the episode's own before a swap's)
                                (language, item_id) + OPEN + (SWAP,)).fetchone()
        now = _now()
        if row is not None and self.conn.execute("SELECT kind FROM jobs WHERE id = ?", (row[0],)).fetchone()[0] == SWAP:
            return None                 # Kantan-SL: a swap's one word is under way: the ask is read again after it
        if row is not None:
            self.conn.execute("UPDATE jobs SET asked_at = ?, updated_at = ? WHERE id = ?", (asked_at, now, row[0]))
            # laptop round 8 #47 (review A4): *Mine now* after a *Stop* the runner hasn't reached yet — your later
            # press wins: the pending stop is dropped (a stop already made is released by `held_by_stop`)
            self.conn.execute("DELETE FROM meta WHERE key = ?", (f"{STOP}{int(row[0])}",))
            self._owe(language, item_id, ASKED, "user", None, asked_at)     # a level job's words first, then the episode
            return "moved", row[0]
        return "queued", self._queue_ask(language, item_id, asked_at, store_id)

    def _queue_ask(self, language, item_id, asked_at, store_id):
        now = _now()
        cur = self.conn.execute("INSERT INTO jobs (language, item_id, state, source, event_id, created_at, updated_at, "
                                "kind, store_id, asked_at) VALUES (?, ?, 'queued', 'user', NULL, ?, ?, ?, ?, ?)",
                                (language, item_id, now, now, ASKED, store_id, asked_at))
        return cur.lastrowid

    # --- laptop round 8 #47: *Stop* — the current episode's job, at its next safe point ------------------------- #

    def ask_stop(self, job_id):
        """You pressed *Stop* on a job (the window, any process) -> True when the job is open: the runner stops it within
        a second or so — before its next step; a program it waits on ended within a second (tsubasa's check, Anki
        Miner's look-ups: laptop round 9 #56, `stopping`) and the job stopped before that step; or Anki Miner's batch
        cancelled (`anki_miner.cancel`), what it made kept — and it waits until you ask again. A job not under way (queued, or waiting) is stopped here
        and now, in the same transaction, so its stone says so at once even with Connect not running; the press is
        kept too, so a runner that took the job up meanwhile stops it at its next step. A job already ended -> False,
        nothing written. A press twice is one stop."""
        if self.conn.in_transaction:
            return self._ask_stop(job_id)
        with self.transaction():
            return self._ask_stop(job_id)

    def _ask_stop(self, job_id):
        row = self.conn.execute("SELECT state, asked_at, resume, progress FROM jobs WHERE id = ?",
                                (job_id,)).fetchone()
        if row is None or not stoppable(row[0], row[2], row[3]):
            return False
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"{STOP}{int(job_id)}", _now()))
        if row[0] in NOT_STARTED:
            self.conn.execute("UPDATE jobs SET state = 'waiting', reason = ?, updated_at = ? WHERE id = ?",
                              (STOPPED_REASON, _now(), job_id))
            self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                              (f"{STOPPED}{int(job_id)}", row[1] or ""))
        return True

    def stop_asked(self, job_id):
        """Has *Stop* been pressed on this job, not yet acted on? (one indexed read: the runner asks it often)"""
        return self.conn.execute("SELECT 1 FROM meta WHERE key = ?", (f"{STOP}{int(job_id)}",)).fetchone() is not None

    def mark_stopped(self, job_id, asked_at):
        """The runner stopped the job (inside the caller's transaction or alone): the press used up, the ask it carried
        then (`asked_at`, or none) kept, so only a newer ask lets it go on (`held_by_stop`)."""
        self.conn.execute("DELETE FROM meta WHERE key = ?", (f"{STOP}{int(job_id)}",))
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                          (f"{STOPPED}{int(job_id)}", asked_at or ""))

    def held_by_stop(self, job):
        """Does a job you stopped still wait (no ask newer than the one it carried when it stopped)? A newer ask — your
        *Mine now* — lets it go on: the stop's record is taken off then."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (f"{STOPPED}{int(job['id'])}",)).fetchone()
        if row is None:
            return False
        asked = job.get("asked_at")
        if not asked or (row[0] and stamp_key(asked) <= stamp_key(row[0])):
            return True                     # no ask, the one it stopped with, or an older one (an ask undone: A5)
        self.forget_stop(job["id"])         # your newer ask: the stop and any press it answered are over
        return False

    def is_stopped(self, job_id):
        """Does the job wait because you stopped it (its `stopped:` record)? A look only, nothing released."""
        return self.conn.execute("SELECT 1 FROM meta WHERE key = ?",
                                 (f"{STOPPED}{int(job_id)}",)).fetchone() is not None

    def forget_stop(self, job_id):
        """The job ended: its *Stop* records go (a press it outlived, or the stop it waited by)."""
        self.conn.execute("DELETE FROM meta WHERE key IN (?, ?)", (f"{STOP}{int(job_id)}", f"{STOPPED}{int(job_id)}"))

    def unask(self, job_id):
        """The ask a job carried, undone before its mining started: a job the ask made is dropped (*left: ask undone*);
        one it only moved first goes back to its place (inside the caller's transaction) -> "dropped" or "cleared"."""
        row = self.conn.execute("SELECT kind, language, item_id FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            return None
        if row[0] == ASKED:
            self.drop(row[1], row[2], "left: ask undone", job_id=job_id)    # (a press beside it stays)
            return "dropped"
        self.conn.execute("UPDATE jobs SET asked_at = NULL, updated_at = ? WHERE id = ?", (_now(), job_id))
        return "cleared"

    # --- P2.4: the runner's job (02 §2, N5, N6, N9) ----------------------------------------------------------- #

    def set_state(self, job_id, state, **columns):
        """A job's state, saved now in its own short transaction (or the caller's), with any of `_STATE_COLUMNS`
        (`picked` and `skipped` as JSON). Leaving `waiting` clears its resume step, and an open state its reason,
        unless given."""
        if state not in STATES:
            raise ValueError(f"unknown state {state!r}")
        unknown = set(columns) - _STATE_COLUMNS
        if unknown:
            raise ValueError(f"unknown columns {sorted(unknown)}")
        if state != "waiting":
            columns.setdefault("resume", None)
            if state not in FINISHED:
                columns.setdefault("reason", None)
        for name in ("picked", "skipped", "progress"):
            if columns.get(name) is not None and not isinstance(columns[name], str):
                columns[name] = json.dumps(columns[name], ensure_ascii=False)
        sets = "".join(f", {name} = ?" for name in columns)
        sql = f"UPDATE jobs SET state = ?, updated_at = ?{sets} WHERE id = ?"
        params = (state, _now()) + tuple(columns.values()) + (job_id,)
        if self.conn.in_transaction:
            self._set(sql, params, job_id, state)
        else:
            with self.transaction():
                self._set(sql, params, job_id, state)

    def _set(self, sql, params, job_id, state):
        self.conn.execute(sql, params)
        if state in FINISHED:               # #47 (review A9): an ended job keeps no *Stop* record
            self.forget_stop(job_id)

    def picked(self, job_id):
        """What the job's pick chose (a dict), or None."""
        row = self.conn.execute("SELECT picked FROM jobs WHERE id = ?", (job_id,)).fetchone()
        try:
            return json.loads(row[0]) if row and row[0] else None
        except ValueError:
            return None

    def open_jobs(self, language):
        """Every open job of the language (oldest first), each with its `words` read back."""
        out = self.jobs(language, states=OPEN)
        for job in out:
            job["words"] = _words(job.get("words"))
        return out

    def start_batch(self, job_id, attempt, run_dir):
        """A batch about to call Anki Miner (N5): `running` until `end_batch`. One left `running` after a kill is a
        batch in doubt — its notes are found by the job's tag before anything is tried again (E25)."""
        with self.transaction():
            self.conn.execute("INSERT OR REPLACE INTO batches (job_id, attempt, run_dir, state, started_at) "
                              "VALUES (?, ?, ?, 'running', ?)", (job_id, attempt, run_dir, _now()))
            self.conn.execute("UPDATE jobs SET attempt = ?, updated_at = ? WHERE id = ?", (attempt, _now(), job_id))

    def end_batch(self, job_id, attempt, state, outcomes=(), anki_miner=None, deck=None):
        """The batch's end and its words' outcomes, in one transaction (a kill leaves the batch running, or both);
        `deck`: the deck the batch made its cards in (None: not known — a kill's batch read back by its tag), each
        made note's home (`homes`), never over one recorded before."""
        with self.transaction():
            self.record_outcomes(job_id, attempt, outcomes)
            self.conn.execute("UPDATE batches SET state = ?, anki_miner = ?, ended_at = ? WHERE job_id = ? AND "
                              "attempt = ?", (state, anki_miner, _now(), job_id, attempt))
            if deck:
                self.conn.executemany("INSERT OR IGNORE INTO homes (note_id, deck) VALUES (?, ?)",
                                      [(int(o["note_id"]), str(deck)) for o in outcomes
                                       if o.get("outcome") == "made" and o.get("note_id") is not None])

    def set_homes(self, note_ids, deck):
        """Surasura put `note_ids`' cards in `deck` (*Move them to X*); None takes the record away (its Undo putting
        it back as it was)."""
        with self.transaction():
            if deck is None:
                self.conn.executemany("DELETE FROM homes WHERE note_id = ?", [(int(n),) for n in note_ids])
            else:
                self.conn.executemany("INSERT OR REPLACE INTO homes (note_id, deck) VALUES (?, ?)",
                                      [(int(n), str(deck)) for n in note_ids])

    def homes(self, note_ids):
        """{note id: the deck Surasura last put its cards in} for those of `note_ids` it has a record of."""
        ids, out = sorted({int(n) for n in note_ids}), {}
        for at in range(0, len(ids), 500):
            chunk = ids[at:at + 500]
            out.update((int(n), d) for n, d in self.conn.execute(
                f"SELECT note_id, deck FROM homes WHERE note_id IN ({','.join('?' * len(chunk))})", chunk))
        return out

    def carry_homes(self, id_map):
        """A note Anki gave a new id (an Undo's import) keeps the home of the note it was, inside the caller's
        transaction."""
        for old, new in id_map.items():
            if int(old) != int(new):
                self.conn.execute("INSERT OR IGNORE INTO homes (note_id, deck) SELECT ?, deck FROM homes "
                                  "WHERE note_id = ?", (int(new), int(old)))

    def record_outcomes(self, job_id, attempt, outcomes):
        """N6 rows, inside the caller's transaction: a later attempt's row replaces an earlier one's, never a word
        already `made`."""
        for o in outcomes:
            had = self.conn.execute("SELECT outcome FROM outcomes WHERE job_id = ? AND word = ? AND reading = ?",
                                    (job_id, o["word"], o["reading"])).fetchone()
            if had and had[0] == "made" and o.get("outcome") != "made":
                continue
            self.conn.execute(
                "INSERT OR REPLACE INTO outcomes (job_id, word, reading, orth, line_start, line_end, sentence, "
                "predicted, outcome, note_id, attempt) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (job_id, o["word"], o["reading"], o.get("orth"), o.get("line_start"), o.get("line_end"),
                 o.get("sentence"), o.get("predicted"), o["outcome"], o.get("note_id"), attempt))

    def batches(self, job_id):
        cur = self.conn.execute("SELECT * FROM batches WHERE job_id = ? ORDER BY attempt", (job_id,))
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]

    def outcomes(self, job_id):
        cur = self.conn.execute("SELECT * FROM outcomes WHERE job_id = ? ORDER BY rowid", (job_id,))
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]

    def used_lines(self, language):
        """ONE-LINE: `used_lines` of this ledger (the lines Connect's cards hold now); an empty set when it can't be
        read now."""
        try:
            return _used_lines(self.conn, language)
        except sqlite3.Error:
            return frozenset()

    def undo_record(self, job_id):
        """N9: the note ids the job made (its `made` outcomes), for *Undo this batch* (P2.5)."""
        return [r[0] for r in self.conn.execute("SELECT note_id FROM outcomes WHERE job_id = ? AND outcome = 'made' "
                                                "AND note_id IS NOT NULL ORDER BY rowid", (job_id,))]

    def newest_job(self):
        """The newest job's id (0: none yet): the jobs after a press are the ones that answer it (`Ledger.declined_since`)."""
        return self.conn.execute("SELECT COALESCE(MAX(id), 0) FROM jobs").fetchone()[0]

    def declined_since(self, language, item_id, job_id):
        """NEEDS-TRUE: `declined_outcomes` as a ⇄ pressed when `job_id` was the newest job reads them: the answers of the
        jobs after it, and the words you skipped, whenever (*Skip this word* holds through any press)."""
        marks = ",".join("?" * len(_NOT_MADE))
        return {(w, r): o for w, r, o in self.conn.execute(
            f"SELECT o.word, o.reading, o.outcome FROM outcomes o JOIN jobs j ON j.id = o.job_id WHERE j.language = ? "
            f"AND j.item_id = ? AND (o.outcome = 'skipped' OR j.id > ? AND o.outcome NOT IN ({marks})) ORDER BY o.rowid",
            (language, item_id, job_id) + _NOT_MADE)}

    def declined(self, language, item_id):
        """(word, reading) of every word Anki Miner turned down for the item, in any of its jobs (not found, no
        definition …): a later pick never sends them again (adversary P2.4-A #19); a learner's own ⇄ does, once
        (`declined_since`)."""
        marks = ",".join("?" * len(_NOT_MADE))
        return {(w, r) for w, r in self.conn.execute(
            f"SELECT o.word, o.reading FROM outcomes o JOIN jobs j ON j.id = o.job_id WHERE j.language = ? AND "
            f"j.item_id = ? AND o.outcome NOT IN ({marks})", (language, item_id) + _NOT_MADE)}

    def declined_all(self, language):
        """`declined` for every item of the language in one read -> {item id: {(word, reading)}} (TOP-UP: a word
        Anki Miner turned down for an episode is never named in its top-up again)."""
        marks = ",".join("?" * len(_NOT_MADE))
        out = {}
        for item_id, w, r in self.conn.execute(
                f"SELECT j.item_id, o.word, o.reading FROM outcomes o JOIN jobs j ON j.id = o.job_id WHERE "
                f"j.language = ? AND o.outcome NOT IN ({marks})", (language,) + _NOT_MADE):
            out.setdefault(item_id, set()).add((w, r))
        return out

    def refusals(self, language, item_ids):
        """NOTHING-WHY: {item id: {(word, reading): answer}} — the words of `item_ids` whose newest answer (past
        `uncertain` / `not_attempted`) is Anki Miner's refusal (`LEFT_WHY`): never one a later job made, nor `has-card`
        / `undone` (it has, or had, its card), nor a *no entry* a card made since proved over (`_defined_since`) — the
        rule `left_of` lists by. One read a 500 items."""
        out, ids, over = {}, list(dict.fromkeys(item_ids)), _defined_since(self.conn, language)
        for k in range(0, len(ids), 500):
            chunk, decided = ids[k:k + 500], set()
            for item_id, w, r, o in self.conn.execute(
                    f"SELECT j.item_id, o.word, o.reading, o.outcome FROM outcomes o JOIN jobs j ON j.id = o.job_id "
                    f"WHERE j.language = ? AND j.item_id IN ({','.join('?' * len(chunk))}) ORDER BY o.rowid DESC",
                    [language] + chunk):
                if (item_id, w, r) in decided or o in ("uncertain", "not_attempted"):
                    continue
                decided.add((item_id, w, r))
                if o in LEFT_WHY and not (o == "no_definition" and (w, r) in over):
                    out.setdefault(item_id, {})[(w, r)] = o
        return out

    def declined_outcomes(self, language, item_id):
        """{(word, reading): outcome} of `declined`'s words, the newest answer each (Kantan-MA: said with the word)."""
        marks = ",".join("?" * len(_NOT_MADE))
        return {(w, r): o for w, r, o in self.conn.execute(
            f"SELECT o.word, o.reading, o.outcome FROM outcomes o JOIN jobs j ON j.id = o.job_id WHERE j.language = ? "
            f"AND j.item_id = ? AND o.outcome NOT IN ({marks}) ORDER BY o.rowid", (language, item_id) + _NOT_MADE)}

    def uncardable(self, language, app=None):
        """(word, reading) of every word Anki Miner answered *no definition* for in this language, in any episode
        (laptop round 8 #52, LF4-4 ⭐ A: a name its dictionary has no entry for — ルーデウス — is no card in any
        episode): a pick never sends one again, and the window marks it on the journey. `app`: only the answers of that
        Anki Miner version (a new one, with another dictionary, is asked again); None: every version's."""
        query = ("SELECT o.word, o.reading FROM outcomes o JOIN jobs j ON j.id = o.job_id "
                 "JOIN batches b ON b.job_id = o.job_id AND b.attempt = o.attempt "
                 "WHERE j.language = ? AND o.outcome = 'no_definition'")
        args = (language,)
        if app is not None:
            query += " AND b.anki_miner = ?"
            args += (str(app),)
        # in two episodes or more (review A6): Anki Miner reads a word from its line, and one odd line's answer is no
        # verdict on the word
        query += " GROUP BY o.word, o.reading HAVING COUNT(DISTINCT j.item_id) >= ?"
        args += (UNCARDABLE_AFTER,)
        return {(w, r) for w, r in self.conn.execute(query, args)} - _defined_since(self.conn, language, app)

    def skipped_words(self, language, app=None):
        """Michi-RM3: (word, reading) of every word you skipped in this language (*Skip this word* on a part whose
        card Anki refused: outcome `skipped`, `actions.skip_refused`), in any part: a pick never sends one again. `app`:
        only those skipped with that Anki Miner version (a new one may write the card Anki takes: asked once more);
        None: every version's."""
        query = ("SELECT o.word, o.reading FROM outcomes o JOIN jobs j ON j.id = o.job_id "
                 "JOIN batches b ON b.job_id = o.job_id AND b.attempt = o.attempt "
                 "WHERE j.language = ? AND o.outcome = 'skipped'")
        args = (language,)
        if app is not None:
            query += " AND (b.anki_miner = ? OR b.anki_miner IS NULL)"     # (unknown: every version's, review N2)
            args += (str(app),)
        return {(w, r) for w, r in self.conn.execute(query, args)}

    def skipped_for(self, language, reason):
        """Is any job of the language `skipped` for `reason`?"""
        return self.conn.execute("SELECT 1 FROM jobs WHERE language = ? AND state = 'skipped' AND reason = ? LIMIT 1",
                                 (language, reason)).fetchone() is not None

    def reopen_skipped(self, language, item_ids, reason):
        """Jobs `skipped` for `reason` (Anki Miner wasn't installed) of these items queued again, where the item has
        no other open job of its own (a press's is Swap's to ask again) -> how many (intent keeper P2.4-A #11: installed later, they're mined in turn)."""
        marks = ",".join("?" * len(OPEN))
        n = 0
        for item_id in item_ids:
            cur = self.conn.execute(
                f"UPDATE jobs SET state = 'queued', reason = NULL, resume = NULL, skipped = NULL, updated_at = ? "
                f"WHERE id = (SELECT MAX(id) FROM jobs WHERE language = ? AND item_id = ? AND kind != ?) AND state = "
                f"'skipped' AND reason = ? AND NOT EXISTS (SELECT 1 FROM jobs WHERE language = ? AND item_id = ? AND "
                f"kind != ? AND state IN ({marks}))",
                (_now(), language, item_id, SWAP, reason, language, item_id, SWAP) + OPEN)
            n += cur.rowcount
        return n

    def need(self, language, kind, say, item_id=None, job_id=None, standing=False):
        """Something Connect needs you for (`kind` + item) -> True when it counts (again) in the badge. Open already:
        a standing state (`STANDING`, or `standing`: the language's own trouble, alpha 6 try #6) is left as it is,
        nothing written (S19); a failure you've seen happens again → it counts again with its new words (03 §4); one
        not seen yet, or dismissed (it stays dismissed until its fix), is left as it is. Fixed earlier → a new entry."""
        cur = self.conn.execute("INSERT OR IGNORE INTO needs (language, item_id, job_id, kind, say, at) "
                                "VALUES (?, ?, ?, ?, ?, ?)", (language, item_id, job_id, kind, say, _now()))
        if cur.rowcount > 0:
            return True
        if standing:
            # the language's own trouble in new words (another deck, another field): its words follow — a new
            # decision, counted again unless dismissed; the same words write nothing (S19)
            where = ("WHERE language = ? AND kind = ? AND COALESCE(item_id, -1) = COALESCE(?, -1) AND fixed_at IS NULL "
                     "AND say != ?")
            row = self.conn.execute(f"SELECT id, dismissed_at FROM needs {where}",
                                    (language, kind, item_id, say)).fetchone()
            if row is None:
                return False
            self.conn.execute("UPDATE needs SET say = ?, at = ?, job_id = ?, seen_at = CASE WHEN dismissed_at IS NULL "
                              "THEN NULL ELSE seen_at END WHERE id = ?", (say, _now(), job_id, row[0]))
            return row[1] is None
        if kind in STANDING:
            return False
        cur = self.conn.execute("UPDATE needs SET seen_at = NULL, say = ?, at = ?, job_id = ? "
                                "WHERE language = ? AND kind = ? AND COALESCE(item_id, -1) = COALESCE(?, -1) AND "
                                "fixed_at IS NULL AND seen_at IS NOT NULL AND dismissed_at IS NULL",
                                (say, _now(), job_id, language, kind, item_id))
        return cur.rowcount > 0

    def needs(self, language=None, unseen=False, listed=True):
        """The open needs (not fixed), oldest first: `listed` — not dismissed either (what *Needs you* lists);
        `unseen` — not seen yet either (the badge)."""
        sql, params = "SELECT * FROM needs WHERE fixed_at IS NULL", []
        if language:
            sql += " AND language = ?"
            params.append(language)
        if listed:
            sql += " AND dismissed_at IS NULL"
        if unseen:
            sql += " AND seen_at IS NULL"
        cur = self.conn.execute(sql + " ORDER BY id", params)
        names = [d[0] for d in cur.description]
        return [dict(zip(names, r)) for r in cur.fetchall()]

    def mark_seen(self, ids):
        """*Needs you* shown: these stop counting in the badge and stay listed -> how many changed (one seen already
        is not written again)."""
        ids = [int(i) for i in ids or ()]
        if not ids:
            return 0
        with self.transaction():
            now = _now()
            return sum(self.conn.execute("UPDATE needs SET seen_at = ? WHERE id = ? AND seen_at IS NULL",
                                         (now, i)).rowcount for i in ids)

    def dismiss(self, need_id):
        """*Dismiss*: the entry leaves the list. It stays open (raised again, it stays dismissed) until its cause goes
        away; after that, the same trouble is a new entry -> True when it changed."""
        with self.transaction():
            now = _now()
            return self.conn.execute("UPDATE needs SET dismissed_at = ?, seen_at = COALESCE(seen_at, ?) WHERE id = ? "
                                     "AND dismissed_at IS NULL AND fixed_at IS NULL",
                                     (now, now, int(need_id))).rowcount > 0

    def fix(self, language, kinds=None, item_id=None, keep=()):
        """Needs whose cause went away (03 §4: fixed by itself; nothing open → nothing written, no lock taken) -> the
        fixed rows (the caller logs each): every open need of `item_id`, or the language's own needs (no item) of
        `kinds`; never one whose words are in `keep` (a step the job ended without: its trouble stands). Nothing open →
        nothing written."""
        if item_id is not None:
            where, params = "language = ? AND item_id = ?", [language, item_id]
        elif kinds:
            where = f"language = ? AND item_id IS NULL AND kind IN ({','.join('?' * len(kinds))})"
            params = [language] + list(kinds)
        else:
            return []
        cur = self.conn.execute(f"SELECT * FROM needs WHERE fixed_at IS NULL AND {where}", params)
        names = [d[0] for d in cur.description]
        rows = [dict(zip(names, r)) for r in cur.fetchall() if r[names.index("say")] not in set(keep or ())]
        if not rows:
            return []
        now = _now()
        # exactly the rows read, with the words read: one raised again meanwhile (new words) is not fixed unread
        update = "UPDATE needs SET fixed_at = ? WHERE id = ? AND fixed_at IS NULL AND say = ?"
        if self.conn.in_transaction:
            return [r for r in rows if self.conn.execute(update, (now, r["id"], r["say"])).rowcount]
        with self.transaction():
            return [r for r in rows if self.conn.execute(update, (now, r["id"], r["say"])).rowcount]

    def fix_said(self, language, says):
        """The open needs of one episode each whose words are one of `says` — a trouble of the whole language an
        earlier Connect recorded once per episode (alpha 6 try #6) — fixed -> the fixed rows. Nothing open → nothing
        written."""
        says = tuple(says or ())
        if not says:
            return []
        cur = self.conn.execute(f"SELECT * FROM needs WHERE fixed_at IS NULL AND language = ? AND item_id IS NOT NULL "
                                f"AND say IN ({','.join('?' * len(says))})", (language,) + says)
        names = [d[0] for d in cur.description]
        rows = [dict(zip(names, r)) for r in cur.fetchall()]
        if not rows:
            return []
        now = _now()
        update = "UPDATE needs SET fixed_at = ? WHERE id = ? AND fixed_at IS NULL"
        if self.conn.in_transaction:
            return [r for r in rows if self.conn.execute(update, (now, r["id"])).rowcount]
        with self.transaction():
            return [r for r in rows if self.conn.execute(update, (now, r["id"])).rowcount]

    # --- P2.5: the run's start, the undos ------------------------------------------------------------------- #

    def mark_run(self, language):
        """A run began working on the language now (the status line counts its jobs from here)."""
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"run:{language}", _now()))

    def run_started(self, language):
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (f"run:{language}",)).fetchone()
        return row[0] if row else None

    # --- P4.1 row 4.1.7 (F9): Connect's own Generate, for the status line --------------------------------------- #

    def mark_updating(self, language):
        """Connect's own Generate for the language starts now (`generating:<lang>` in meta): the status line says
        *Connect is updating your list* while it runs."""
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"generating:{language}", _now()))

    def updating(self, language):
        """When Connect's Generate for the language began, or None (none running, or none marked)."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (f"generating:{language}",)).fetchone()
        return row[0] if row else None

    def updated(self, language):
        """Connect's Generate ended (or a run found a mark a crash left): the mark cleared."""
        self.conn.execute("DELETE FROM meta WHERE key = ?", (f"generating:{language}",))

    # --- alpha 3 A2: a look working through a language's episodes, for the status record ------------------------ #

    def mark_working(self, language):
        """This look began making the language's episodes' cards (`working:<lang>` in meta): until its pass ends, an
        episode with no reason of its own waits its turn (`status._turns`), also between two episodes."""
        self.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (f"working:{language}", _now()))

    def working(self, language):
        """When this look began working through the language's episodes, or None."""
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (f"working:{language}",)).fetchone()
        return row[0] if row else None

    def worked(self, language):
        """The look's pass over the language ended (or a run found a mark a crash left): the mark cleared."""
        self.conn.execute("DELETE FROM meta WHERE key = ?", (f"working:{language}",))

    def start_undo(self, job_id, language, planned, kept):
        """*Undo this batch* about to write Anki (its own transaction): the notes it will delete (`planned`) and those
        it keeps ([[note id, word, why], ...]) -> its id. Written first, so a kill after Anki's delete is finished
        by the next look, never read as cards you deleted (intent keeper P2.5 #4)."""
        with self.transaction():
            cur = self.conn.execute("INSERT INTO undos (job_id, language, at, deleted, kept) VALUES (?, ?, ?, ?, ?)",
                                    (job_id, language, _now(), json.dumps(sorted(planned)),
                                     json.dumps([list(k) for k in kept], ensure_ascii=False)))
            return cur.lastrowid

    def finish_undo(self, undo_id, deleted, kept):
        """The undo done (inside the caller's transaction): the notes gone now, the ones kept."""
        self.conn.execute("UPDATE undos SET deleted = ?, kept = ?, finished_at = ? WHERE id = ?",
                          (json.dumps(sorted(deleted)), json.dumps([list(k) for k in kept], ensure_ascii=False),
                           _now(), undo_id))

    def pending_undos(self, language):
        """Undos a kill left unfinished (Anki may have deleted their notes), oldest first."""
        return self._undo_rows("language = ? AND finished_at IS NULL", (language,))

    def undos(self, job_id):
        return self._undo_rows("job_id = ?", (job_id,))

    def _undo_rows(self, where, params):
        cur = self.conn.execute(f"SELECT * FROM undos WHERE {where} ORDER BY id", params)
        names = [d[0] for d in cur.description]
        out = []
        for r in cur.fetchall():
            row = dict(zip(names, r))
            row["deleted"], row["kept"] = json.loads(row["deleted"]), json.loads(row["kept"])
            out.append(row)
        return out


def stamp():
    """Now in the store's own stamp format (`library_store._now`: microseconds), so the asks watermark and the store's
    `mine_asked` compare as written."""
    t = time.time()
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%06dZ" % int((t % 1) * 1e6)


def stamp_key(text):
    """A UTC stamp as a sortable key, whichever format wrote it (the store's microseconds or Connect's seconds):
    `2026-10-15T09:00:00Z` sorts as `…00.000000`."""
    text = str(text or "").rstrip("Z")
    return text if "." in text else text + ".000000"


def asks_from_in(conn, language):
    """The asks watermark read on any connection to the ledger (the window's look opens it read-only), or None."""
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (ASKS_FROM + language,)).fetchone()
    except sqlite3.Error:
        return None
    return row[0] if row else None


def ask_recorded_in(conn, language, item_id, asked_at):
    """Does a job of the item hold this very ask (any state: an ask is used up once)? On any connection."""
    try:
        return conn.execute("SELECT 1 FROM jobs WHERE language = ? AND item_id = ? AND asked_at = ? LIMIT 1",
                            (language, item_id, asked_at)).fetchone() is not None
    except sqlite3.Error:
        return False


def _words(text):
    """A job's `words` column -> [(word, reading)], or None (the whole list)."""
    if text is None:
        return None
    try:
        return [(str(w), str(r)) for w, r in json.loads(text)]
    except (ValueError, TypeError):
        return []


def _gap_row(cur, row):
    out = dict(zip([d[0] for d in cur.description], row))
    out["items"] = json.loads(out["items"])
    return out


class _Transaction:
    """BEGIN IMMEDIATE … COMMIT, rolled back on any exception."""

    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, exc_type, exc, tb):
        if exc_type is None:
            self.conn.execute("COMMIT")
        else:
            self.conn.execute("ROLLBACK")
        return False
