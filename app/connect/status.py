"""Connect's status record (P2.5 row 2.5.2; P1.5 03-actors §4, 05-surface U1–U3; RUNBOOK-P2.5 *The status contract*):
what the window shows — Connect's line, *Needs you*, *Undo this batch*, the shelf — and what `surasura-cli status`
answers under `connect`.

- **Read-only** (W3): the ledger opened `mode=ro` and never made (no ledger → the empty record: *Up to date*), the
  library store `mode=ro` for the episodes' titles and places. The window reads it on a worker, never the Tk thread.
- **Only what changed** (S19, charter): `stamp()` is a few `stat` calls, the ledger's wal-index header (and, just after
  a write with no connection holding it, the ledger's crc32) and a look at Connect's lock; the window reads the
  record again only when it differs from the last one.
- **Keyed by language** (D31): every part of the record is one language's; the rows carry their language.
- **The window's two writes** (short, the ledger's own): `mark_seen` when *Needs you* is shown (the badge stops
  counting them; they stay listed), `dismiss` (the entry leaves the list until it happens again after its fix).

Light: the standard library, the ledger's names and the store's file name; nothing here starts Anki or Connect.
"""
import datetime
import json
import os
import pathlib
import sqlite3
import time
import zlib

from app.connect import ledger as book

SCHEMA = 1
LANGUAGES = ("ja", "zh")
# The step a working job is at, in plain words (U1's parenthesis)
STEP_WORDS = {"picking": "choosing words", "fit-check": "checking the timing", "mining": "Anki Miner",
              "filling": "filling fields", "ordering": "ordering"}
UNDO_SHOWN = 100                # *Undo this batch*: the newest batches listed (any batch can be undone by its job)
SHELF_WORDS = 20                # words named per shelf restore point
FINISHED_WITH_CARDS = ("done", "failed", "skipped")
# A file's time moves once a clock tick (15.6 ms on Windows' default clock, 2 s on FAT): a ledger written this
# recently may have been written again inside the same tick at the same size, so its stamp carries its bytes' crc32
# too (flakes-2026-11-05 #1). Older, it is two stats again: one more read once it settles, the Feed equal, no redraw.
SETTLE_NS = 2 * 10 ** 9


def _today():
    return datetime.datetime.now().astimezone().date()


def _local_day(utc_text):
    try:
        at = datetime.datetime.strptime(utc_text[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc)
    except (TypeError, ValueError):
        return None
    return at.astimezone().date()


def _file_stat(path):
    try:
        st = os.stat(path)
    except OSError:
        return None
    return [st.st_size, st.st_mtime_ns]


def _ledger_stat(path, crc=True):
    """`_file_stat`, and while the file is within SETTLE_NS of its last write (or dated ahead of the clock), its
    bytes' crc32 (`crc`): two writes inside one clock tick at one size still give two stamps."""
    out = _file_stat(path)
    if crc and out is not None and time.time_ns() - out[1] < SETTLE_NS:
        out.append(_digest(path))
    return out


SHM_HEAD = 48                   # SQLite's wal-index header: its change counter, last frame and salts


def _ledger_parts(path):
    """The ledger's two parts of the stamp: the file, then [its WAL, the wal-index header] (None when neither is
    there). A commit is seen by a reader only once SQLite writes the wal-index (`-shm`), after the WAL's bytes are
    final: its header moves exactly then, so a look between the two never keeps a stamp of a record it couldn't read
    (adversary A1). While it is there every commit moves it (a writer always goes through it): no crc needed. It stays
    after a read-only reader (`read`'s own) closes the ledger last: one more read after the first, then steady. With
    none, the file and its WAL are what moved (a close checkpoints them)."""
    try:
        with open(path + "-shm", "rb") as f:
            shm = f.read(SHM_HEAD).hex()
    except FileNotFoundError:
        shm = None
    except OSError:                 # held just now: a stamp no later look equals, so the next one reads
        shm = ("unread", time.time_ns())
    crc = not isinstance(shm, str)
    wal = _ledger_stat(path + "-wal", crc)
    return [_ledger_stat(path, crc), None if wal is None and shm is None else [wal, shm]]


def _digest(path):
    try:
        crc = 0
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                crc = zlib.crc32(chunk, crc)
        return crc
    except OSError:                 # gone or held just now: a stamp no later look equals, so the next one reads
        return ("unread", time.time_ns())


def running():
    """Is Connect running now? Two quick looks at its lock (a holder holds it all along)."""
    from app import locks
    from app.connect import kick
    return locks.in_use(kick.LOCK, looks=2, gap=0.0)


def stamp(path=None, languages=None):
    """What the record is read from, as it stands: the ledger's and its WAL's size and modified time, whether Connect
    runs, today's date (*cards made today*), each language's library file (the titles), and Anki Miner's release
    state, the setup record and the installer's version in the registry (P3.2-AMN: the update notice; a hand update
    moves the stamp, ~10 µs a look). The same stamp → the same record: the window reads and redraws nothing (S19).
    The ledger's part also carries its wal-index header and, with no connection holding it, the bytes' crc32 of a file
    written in the last SETTLE_NS (`_ledger_parts`: a commit is seen once the wal-index has it; one clock tick can
    hold two writes of one size)."""
    path = path or book.path()
    out = _ledger_parts(path) + [running(), _today().isoformat()]
    for lang in languages or LANGUAGES:
        db = _store_path(lang)
        out += [_file_stat(db), _file_stat(db + "-wal")] if db else [None, None]
    return out + _release_stat()


def _release_stat():
    try:
        from app.connect import am_release, anki_miner, setup
        return [_file_stat(am_release.path()), _file_stat(setup.record_path()), anki_miner.installed_version()]
    except Exception:
        return [None, None, None]


def anki_miner_update():
    """P3.2-AMN: {"version", "url"} when a newer Anki Miner is out than the one installed, else None. No fetch (the
    check is Connect's, once a day); never raises."""
    try:
        from app.connect import am_release
        return am_release.notice(am_release.installed())
    except Exception:
        return None


def language_record(record, lang):
    """One language's record from `read`'s, with the Anki Miner notice the window and the row show."""
    return dict(record["languages"][lang], anki_miner_update=record.get("anki_miner_update"))


def _store_path(lang):
    try:
        from app import library_store
        from app.path_utils import get_data_path
        return library_store.library_db_path(lang, get_data_path(lang))
    except Exception:
        return None


def _empty(lang):
    return {"line": "Up to date", "state": "idle", "jobs": [], "needs": [], "unseen": 0, "undo": [],
            "shelf": {"on_shelf": 0, "runs": [], "swap_ins": 0}, "made_today": 0, "updating": False, "failed": [],
            "nothing": [], "waits": [], "tidied": None, "tidy_unsaved": None,
            "deleted": {"asked": [], "known": 0, "ignored": 0, "old": []},
            "swaps": {"made": [], "waits": []}, "gap": None, "spoilers": None}


def read(languages=None, words=False, path=None):
    """The status record (RUNBOOK-P2.5): {"schema", "running", "stamp", "anki_miner_update", "languages": {lang:
    {...}}}. `words`: each job's not-made words too (N7, `status --words`). A ledger made by a newer Surasura → each
    language says so. `anki_miner_update` (P3.2-AMN): null, or {"version", "url"} when a newer Anki Miner is out."""
    path = path or book.path()
    languages = tuple(languages or LANGUAGES)
    out = {"schema": SCHEMA, "running": False, "stamp": stamp(path, languages),
           "anki_miner_update": anki_miner_update(), "languages": {}}
    out["running"] = out["stamp"][2]
    if out["stamp"][0] is None:
        out["languages"] = {lang: _empty(lang) for lang in languages}
        return out
    conn = sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True, timeout=2.0, isolation_level=None)
    try:
        conn.execute("PRAGMA query_only=1")
        conn.execute("BEGIN")               # one read: a job and its outcomes as one moment
        try:
            schema = int((conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone() or ["0"])[0])
        except (sqlite3.Error, ValueError, TypeError):
            schema = book.SCHEMA + 1
        for lang in languages:
            if schema > book.SCHEMA:
                rec = _empty(lang)
                rec.update(line="Connect's records are newer than this Surasura reads. Update Surasura.",
                           state="waiting")
                out["languages"][lang] = rec
                continue
            out["languages"][lang] = _language(conn, lang, out["running"], words)
        conn.execute("COMMIT")
    except sqlite3.Error:
        out["languages"] = {lang: dict(_empty(lang), line="Connect's status can't be read just now.",
                                       state="waiting") for lang in languages}
    finally:
        conn.close()
    return out


def _rows(conn, sql, params=()):
    cur = conn.execute(sql, params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def _has(conn, table, column=None):
    if column is None:
        return conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (table,)).fetchone() \
            is not None
    return column in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}


def _language(conn, lang, is_running, words):
    rec = _empty(lang)
    marks = ",".join("?" * len(book.OPEN))
    open_jobs = _rows(conn, f"SELECT * FROM jobs WHERE language = ? AND state IN ({marks}) ORDER BY id",
                      (lang,) + book.OPEN)
    _chosen_since(open_jobs)
    fin = ",".join("?" * len(FINISHED_WITH_CARDS))
    undoable = _rows(conn, f"SELECT j.id, j.item_id, j.kind, j.updated_at, COUNT(o.note_id) AS made FROM jobs j JOIN "
                           f"outcomes o ON o.job_id = j.id AND o.outcome = 'made' AND o.note_id IS NOT NULL WHERE "
                           f"j.language = ? AND j.state IN ({fin}) GROUP BY j.id "
                           f"ORDER BY j.updated_at DESC, j.id DESC LIMIT ?", (lang,) + FINISHED_WITH_CARDS + (UNDO_SHOWN,))
    needs = _needs(conn, lang)
    failed = _failed(conn, lang)
    waiting = book.waiting_of(conn, lang)       # SPOILER-SAFE: read once, for `_nothing` and `_waits`
    nothing = _nothing(conn, lang, waiting)
    topped = _topped(conn, lang)
    items = _items(lang, {j["item_id"] for j in open_jobs} | {u["item_id"] for u in undoable}
                   | {n["item_id"] for n in needs if n["item_id"] is not None})

    for job in open_jobs:
        counts = {}
        for outcome, n in conn.execute("SELECT outcome, COUNT(*) FROM outcomes WHERE job_id = ? GROUP BY outcome",
                                       (job["id"],)):
            counts[outcome] = n
        entry = {"job": job["id"], "item": job["item_id"], "title": items.get(job["item_id"], {}).get("title"),
                 "kind": job.get("kind") or "mine", "state": job["state"], "reason": job.get("reason"),
                 "since": job.get("reason_at") if job.get("reason") else None,   # help cards: the wait's *since*
                 "resume": job.get("resume"),  # row 56: the step a waiting job goes on at (the feed's Stop rule)
                 "step": STEP_WORDS.get(job["state"]) or STEP_WORDS.get(job.get("resume") or ""),
                 "words": len(_picked_words(job.get("picked"))), "made": counts.pop("made", 0),
                 "not_made": counts, "progress": _progress(job) if job["state"] in book.IN_FLIGHT else _naming(job),
                 # laptop round 9 #56: *Stop* pressed, the job not stopped yet (the window shows *Stopping…*): from
                 # the press until the runner has stopped it (it keeps the press through the tidy-up), only while
                 # Connect runs, and never past the stop point (naming the clips)
                 "stopping": bool(is_running and job["state"] in book.IN_FLIGHT
                                  and book.stoppable(job["state"], job.get("resume"), job.get("progress"))
                                  and conn.execute("SELECT 1 FROM meta WHERE key = ?",
                                                   (f"{book.STOP}{int(job['id'])}",)).fetchone() is not None)}
        if entry["kind"] == book.SWAP:     # RR-FIX (B): the row names a Swap's one word (`queue_swap`'s)
            entry["word"] = next(iter(book._words(job.get("words")) or ()), ("",))[0] or None
        if words:
            entry["not_made_words"] = _rows(conn, "SELECT word, reading, outcome FROM outcomes WHERE job_id = ? AND "
                                                  "outcome != 'made' ORDER BY rowid", (job["id"],))
        rec["jobs"].append(entry)
    marks = {k for (k,) in conn.execute("SELECT key FROM meta WHERE key IN (?, ?)", (f"working:{lang}",
                                                                                        f"generating:{lang}"))}
    # A2: between two of one look's episodes — never while Connect's own Generate runs (*updating your list* says so)
    _turns(rec["jobs"], is_running, f"working:{lang}" in marks and f"generating:{lang}" not in marks)

    swapping = _swap_jobs(conn, {n.get("job_id") for n in needs if n["kind"] in ("error", "mine-failed")})  # (errors
    #                                                       fold; a failed ⇄'s *Try again* sends that ⇄: NEEDS-TRUE)
    rec["needs"] = [{"id": n["id"], "kind": n["kind"], "say": n["say"], "item": n["item_id"],
                     "title": items.get(n["item_id"], {}).get("title") if n["item_id"] is not None else None,
                     "at": n["at"], "seen_at": n.get("seen_at"),
                     "swap": n.get("job_id") in swapping} for n in reversed(needs)]   # SWAP-ASK: one card a cause
    for need in rec["needs"]:
        if need["kind"] == "book-add-audio":        # *Line it up* pressed: how its book's first part stands
            need.update(_lining(conn, lang, need["item"], rec["jobs"]))
    rec["unseen"] = sum(1 for n in needs if not n.get("seen_at"))
    rec["skipped"] = _skipped(conn, lang)       # T2 (alpha 2's try): refusals you dismissed — no waiting episode
    rec["failed"] = failed                      # Mattias #5: parts Anki Miner stopped on — the rows' *Try again*
    rec["nothing"] = nothing                    # Kura-NT: parts mined with nothing new to make — *Nothing new to mine*
    rec["waits"] = _waits(conn, lang, waiting)  # SPOILER-SAFE (D1): words that wait for what you've watched
    rec["pressed"] = _pressed(conn, lang)       # MINED-BY-PRESS: episodes never mined that hold a card all the same
    rec["topped"] = topped                      # SWAP-WHEN: a *Mine the new words* press that made nothing — the same
    rec["undo"] = [{"job": u["id"], "item": u["item_id"], "title": items.get(u["item_id"], {}).get("title"),
                    "kind": u["kind"] or "mine", "made": u["made"], "at": u["updated_at"],
                    "not_made": _not_made(conn, u["id"])} for u in undoable]
    if words:                               # N7: each finished batch's not-made words too (IK P2.5 #9)
        for entry in rec["undo"]:
            entry["not_made_words"] = _rows(conn, "SELECT word, reading, outcome FROM outcomes WHERE job_id = ? AND "
                                                  "outcome != 'made' ORDER BY rowid", (entry["job"],))
    rec["made_today"] = _made_today(conn, lang)
    rec["shelf"] = _shelf(conn, lang)
    rec["tidied"] = _tidied(conn, lang)         # Kyou-SH2: the newest tidy still to undo, *Needs you*'s card
    rec["tidy_unsaved"] = _tidy_unsaved(conn, lang)     # Kyou-SH3: a tidy whose backup didn't read back, said
    from app.connect import deleted
    rec["deleted"] = deleted.status_of(conn, lang)  # Kyou-DW: the cards you deleted, asked why; the old deletes, once
    from app.connect import swap
    rec["swaps"] = swap.status_of(conn, lang)   # Kantan-SL: the newest swaps to undo, the ones with no other line
    # NEEDS-LATE: *Needs you*'s two questions the record didn't hold, by their id (`feed.asks_of`: the page looks again)
    rec["gap"] = conn.execute("SELECT MAX(id) FROM gaps WHERE language = ?", (lang,)).fetchone()[0] \
        if _has(conn, "gaps") else None
    from app.connect import spoiler_offer
    rec["spoilers"] = (spoiler_offer.offer(lang, conn) or {}).get("id")
    # F9 (P4.1 row 4.1.7): Connect's own Generate under way — only while Connect runs (a mark a crash left says nothing)
    rec["updating"] = bool(is_running and (conn.execute("SELECT value FROM meta WHERE key = ?",
                                                         (f"generating:{lang}",)).fetchone() or [None])[0])
    rec["line"], rec["state"] = _line(conn, lang, rec, open_jobs, items, is_running, {n["say"] for n in needs})
    return rec


def _failed(conn, lang):
    """Mattias's field report (3.0.0, #5): the items whose newest job — a first mining or an ask's; a level raise mines
    only an item's newly listed words, a press its one, so they say nothing of the rest — ended `failed` (Anki Miner stopped twice on its
    batch: `runner._fail_mining`) and that no open job holds: [{"job", "item", "made", "words", "reason"}], the newest
    first. A new try (an ask's job) is the item's open job, then its newest: no longer named."""
    marks = ",".join("?" * len(book.OPEN))
    rows = _rows(conn, "SELECT j.id, j.item_id, j.reason, j.picked, (SELECT COUNT(*) FROM outcomes o WHERE o.job_id = "
                       "j.id AND o.outcome = 'made') AS made FROM jobs j WHERE j.language = ? AND j.state = 'failed' "
                       "AND j.id = (SELECT MAX(k.id) FROM jobs k WHERE k.language = j.language AND k.item_id = "
                       "j.item_id AND k.kind NOT IN (?, ?)) AND NOT EXISTS (SELECT 1 FROM jobs k WHERE k.language = "
                       f"j.language AND k.item_id = j.item_id AND k.state IN ({marks})) ORDER BY j.id DESC",
                 (lang,) + book.NOT_ITS_OWN + book.OPEN)
    return [{"job": r["id"], "item": r["item_id"], "made": r["made"], "words": len(_picked_words(r["picked"])),
             "reason": r["reason"]} for r in rows]


def _nothing(conn, lang, waiting=None):
    """Kura-NT (based on Mattias's #454, his 3.0.10 report): the items whose newest job — a first mining or an ask's,
    never a level raise's nor a press's (`ledger.NOT_ITS_OWN`: each mines only its own words) — ended `done` with no word to make a card from
    (`runner.NO_WORDS`: every word it holds has a card in Anki already, one an earlier episode of the same run made
    too), that no open job holds, and of which no job ever made a card (one that did and holds none now had its cards
    deleted: *No cards in Anki* stays true): [item id], the newest first. Its row read *No cards in Anki* — "cards you
    deleted" — when none was ever made. One pass over the language's jobs (grouped, never a look per job: such parts
    are common in a library of familiar shows, and a per-job look was 14 s over 5,000 of them; the record is read at
    every stamp that moved). SPOILER-SAFE: never an item whose words wait for a sentence from what you've watched
    (`waiting`: `ledger.waiting_of`'s answer, read here when None) — Anki had nothing: they wait for you (`_waits`)."""
    from app.connect import runner
    marks = ",".join("?" * len(book.OPEN))
    waiting = book.waiting_of(conn, lang) if waiting is None else waiting
    return [r["item_id"] for r in _rows(
        conn, "SELECT j.item_id FROM jobs j JOIN (SELECT MAX(id) AS id FROM jobs WHERE language = ? AND kind NOT IN (?, ?) "
              "GROUP BY item_id) n ON j.id = n.id WHERE j.state = 'done' AND j.reason = ? AND j.item_id NOT IN "
              f"(SELECT item_id FROM jobs WHERE language = ? AND state IN ({marks})) AND j.item_id NOT IN "
              "(SELECT k.item_id FROM jobs k JOIN outcomes o ON o.job_id = k.id AND o.outcome = 'made' WHERE "
              "k.language = ?) ORDER BY j.id DESC",
        (lang,) + book.NOT_ITS_OWN + (runner.NO_WORDS, lang) + book.OPEN + (lang,)) if r["item_id"] not in waiting]


def _waits(conn, lang, waiting=None):
    """SPOILER-SAFE (D1): [[item id, n], …] — each item with `n` words waiting for a sentence from
    what you've watched (`ledger.waiting_of`; `waiting` its answer, read here when None), by item id: the episode's one
    line (the feed's `WAITS`)."""
    waiting = book.waiting_of(conn, lang) if waiting is None else waiting
    return [[item_id, len(keys)] for item_id, keys in sorted(waiting.items())]


def _pressed(conn, lang):
    """MINED-BY-PRESS: [[item id, n], …] — the episodes no job of their own finished mining (`ledger.MINED`) that hold `n`
    cards made one by one from them (a press's, a Best sentence's: `ledger.NOT_ITS_OWN`), by item id. One holding no
    other card isn't mined (`stone_plan.not_mined`): its row, its stone and its *Mine now* say so."""
    return [[r["item_id"], r["n"]] for r in _rows(
        conn, "SELECT j.item_id, COUNT(DISTINCT o.note_id) AS n FROM jobs j JOIN outcomes o ON o.job_id = j.id AND "
              "o.outcome = 'made' AND o.note_id IS NOT NULL WHERE j.language = ? AND j.kind IN (?, ?) AND j.state != "
              f"'undone' AND j.item_id NOT IN (SELECT item_id FROM jobs WHERE language = ? AND {book.MINED}) GROUP BY "
              "j.item_id ORDER BY j.item_id", (lang,) + book.NOT_ITS_OWN + (lang,))]


def _topped(conn, lang):
    """SWAP-WHEN: the items whose newest job — of any kind — is a *Mine the new words* press's (`level.TOP_UP_PRESS`)
    that ended `done` with no word to make a card from (`runner.NO_WORDS`: every word it named has a card in Anki by
    then; `runner._pick` sets it only when the job made none) and that no open job holds: [item id], the newest first.
    Kura-NT's `_nothing` leaves out every level job and every part that ever made a card, so an already mined
    episode's press that made nothing was said nowhere (the press said its cards come next, then silence). Any later
    job of the item — a raise, *Mine again* — is its newest, and the item leaves this list. One filtered pass over the
    language's jobs (never a second grouped pass beside `_nothing`'s): only such ended presses are candidates — rare —
    each checked against the jobs after it (a key range)."""
    from app.connect import level, runner
    marks = ",".join("?" * len(book.OPEN))
    return [r["item_id"] for r in _rows(
        conn, "SELECT j.item_id FROM jobs j WHERE j.language = ? AND j.kind = ? AND j.source = ? AND j.state = 'done' "
              "AND j.reason = ? AND NOT EXISTS (SELECT 1 FROM jobs k WHERE k.id > j.id AND k.language = j.language AND "
              "k.item_id = j.item_id) AND j.item_id NOT IN (SELECT item_id FROM jobs WHERE language = ? AND state IN "
              f"({marks})) ORDER BY j.id DESC",
        (lang, book.LEVEL, level.TOP_UP_PRESS, runner.NO_WORDS, lang) + book.OPEN)]


def nothing(language, path=None):
    """One language's `nothing` alone (`stones`), the items mined with nothing new to make."""
    return stones(language, path)[0]


def stones(language, path=None):
    """One language's (`nothing`, `pressed`) alone (`_nothing`, `_pressed`) in one read-only look, for a reader that needs
    no more of the record — the journey's rail (J-TIMES), whose stones are the window's
    (`stone_plan.state_of`). ([], []) with no ledger, one a newer Surasura made, or one that can't be read just now."""
    path = path or book.path()
    if not os.path.exists(path):
        return [], []
    try:
        conn = sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True, timeout=2.0, isolation_level=None)
    except sqlite3.Error:
        return [], []
    try:
        conn.execute("PRAGMA query_only=1")
        try:
            schema = int((conn.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone() or ["0"])[0])
        except (ValueError, TypeError):
            return [], []
        return ([], []) if schema > book.SCHEMA else (_nothing(conn, language), _pressed(conn, language))
    except sqlite3.Error:
        return [], []
    finally:
        conn.close()


def _chosen_since(jobs):
    """ANKI-PROFILE: a job still saying it waits for an Anki profile Connect no longer works in (the learner chose
    another since) waits its turn like any other: no reason of its own, in the record only (never the ledger's)."""
    from app.connect import anki_session, setup
    waits = [(j, anki_session.other_profile(j.get("reason"))) for j in jobs]
    if any(names for _j, names in waits):
        mine = setup.anki_profile()
        for job, names in waits:
            if names and mine and names[0] != mine:
                job["reason"] = None


def _turns(entries, is_running, between=False):
    """Laptop round 9 #56: while Connect works on one job, every other open job with no reason of its own waits its
    turn — `reason` runner.TURN and `behind` the item in flight, in the record only (never the ledger's). Alpha 3 A2:
    also `between` two of one look's episodes (the runner's `working:<lang>` mark: nothing in flight for a moment), so
    the words stay until the wait truly changes — the look's pass over (*Connect's next look*) or Connect stopped."""
    working = next((e for e in entries if e["state"] in book.IN_FLIGHT), None)
    if not is_running or (working is None and not between):
        return
    from app.connect import runner
    for entry in entries:
        if entry is not working and entry["state"] not in book.IN_FLIGHT and not entry["reason"]:
            entry.update(reason=runner.TURN, behind=working["item"] if working is not None else None)


# An episode's way through Connect as one percent (laptop round 5 #23, Sonic 2026-10-22 M-2 A: "one number that moves
# through the whole episode", the step on hover), from each step's measured share of its time (work/LF-mining
# timing.md, after the run's look-ups are kept: Anki Miner's run about half, naming its clips about a third)
STEP_AT = {"picking": (0, "Choosing words"), "fit-check": (4, "Checking the timing"),
           "filling": (94, "Filling fields"), "ordering": (97, "Ordering your cards")}
MINE_FROM, MINE_TO = 8, 60                  # Anki Miner's own run (its percent, `anki_miner.percent`), mapped here
NAMING = (62, "Naming the clips")
DOWNLOADING = ("downloading", "Downloading its video ({pct}%)")    # Michi-YT: `runner.DOWNLOADING`'s step, its words
# Michi-YT2: `runner.TRANSCRIBING`'s — Anki Miner making its subtitle from the audio, after the download (PROVISIONAL)
TRANSCRIBING = ("transcribing", "Making its subtitles from the audio ({pct}%)")
LISTENING = ("listening", "Listening to its audio to check the timing")     # Tsu-W: `fit_check.LISTENING` (PROVISIONAL)
STAGE_WORDS = {1: "Reading the subtitles", 2: "Finding the words", 3: "Cutting clips", 4: "Looking up definitions",
               5: "Adding cards"}           # Anki Miner's stages (its progress file)


def _naming(job):
    """A waiting job's progress for the feed's Stop rule (row 56, round 2): `{"step": "naming"}` while its clips'
    naming waits (Anki busy: past the stop point), else None."""
    return {"step": "naming"} if job["state"] == "waiting" and book.naming(job.get("progress")) else None


def _progress(job):
    """Where an episode Connect is working on stands (laptop round 5 #23) -> {"percent", "doing"} (+ Anki Miner's
    "stage", "stages", "done", "total" while it runs): the job's step, and inside mining the run's own progress
    (saved by `runner._Progress`) or the clips' naming after it."""
    from app.connect import anki_miner
    if job["state"] != "mining":
        percent, doing = STEP_AT.get(job["state"], (0, "Choosing words"))
        if job["state"] == "picking":       # Michi-YT: an online title's video coming down first (`runner._download`)
            got = _saved(job)
            words = {DOWNLOADING[0]: DOWNLOADING[1], TRANSCRIBING[0]: TRANSCRIBING[1]}.get(
                got.get("step")) if isinstance(got, dict) else None
            if words and isinstance(got.get("percent"), int):
                doing = words.format(pct=max(0, min(99, got["percent"])))
        if job["state"] == "fit-check":     # Tsu-W: tsubasa hearing a raw video's speech (`fit_check._listen`)
            got = _saved(job)
            if isinstance(got, dict) and got.get("step") == LISTENING[0]:
                doing = LISTENING[1]
                at = got.get("at")      # RR-FIX (B): when it began (the runner's `listening`), for the row's minutes
                if isinstance(at, (int, float)) and not isinstance(at, bool):
                    return {"percent": percent, "doing": doing, "listening_at": at}
        return {"percent": percent, "doing": doing}
    try:
        got = json.loads(job.get("progress") or "null")
    except (TypeError, ValueError):
        got = None
    if book.naming(got):
        return {"percent": NAMING[0], "doing": NAMING[1], "step": "naming"}    # row 56: past the stop point
    keys = ("stage", "stages", "done", "total")
    if not (isinstance(got, dict) and all(isinstance(got.get(k), int) and not isinstance(got.get(k), bool)
                                          and got[k] >= 0 for k in keys)) or not got["stage"]:
        return {"percent": MINE_FROM, "doing": "Starting Anki Miner"}
    out = {k: got[k] for k in keys}
    done = anki_miner.percent(out)
    run, runs = got.get("run"), got.get("runs")
    if all(isinstance(n, int) and not isinstance(n, bool) for n in (run, runs)) and 0 <= run < runs:
        # Kantan-SD 6: one call cutting from several episodes in turn — the bar goes once over all of them
        done = (100 * run + done) // runs
    out["percent"] = MINE_FROM + (MINE_TO - MINE_FROM) * done // 100
    doing = STAGE_WORDS.get(out["stage"], "Starting Anki Miner")
    out["doing"] = f"{doing} ({out['done']} of {out['total']})" if out["total"] else doing
    if isinstance(got.get("source"), str) and got["source"].strip():
        out["source"] = got["source"]           # the other episode this sentence is cut from (`_line`)
    return out


def _source(job):
    """Kantan-SD 6: the other episode the job's sentence is being cut from just now (Best: saved with the run's
    progress by `runner.Steps._mine_one`), or None — its own lines, or not mining."""
    got = _saved(job) if job.get("state") == "mining" else None
    source = got.get("source") if isinstance(got, dict) else None
    return source if isinstance(source, str) and source.strip() else None


def _saved(job):
    """A job's saved progress (JSON text) read, or None."""
    try:
        return json.loads(job.get("progress") or "null")
    except (TypeError, ValueError):
        return None


def _not_made(conn, job_id):
    """{outcome: n} of a job's words with no card (N7: each not-made word with its reason)."""
    return {o: n for o, n in conn.execute("SELECT outcome, COUNT(*) FROM outcomes WHERE job_id = ? AND outcome != "
                                          "'made' GROUP BY outcome", (job_id,))}


def _picked_words(text):
    try:
        return (json.loads(text) or {}).get("words") or [] if text else []
    except (ValueError, AttributeError):
        return []


def _needs(conn, lang):
    """The open needs *Needs you* lists (not fixed, not dismissed), oldest first; a SCHEMA 3 ledger (Connect hasn't
    run since this Surasura came) has only its unseen ones, none seen yet."""
    if _has(conn, "needs", "fixed_at"):
        return _rows(conn, "SELECT * FROM needs WHERE language = ? AND fixed_at IS NULL AND dismissed_at IS NULL "
                           "ORDER BY id", (lang,))
    if not _has(conn, "needs"):
        return []
    return [dict(r, seen_at=None) for r in _rows(conn, "SELECT * FROM needs WHERE language = ? AND seen = 0 "
                                                       "ORDER BY id", (lang,))]


def _lining(conn, lang, item, jobs, now=None):
    """*Line it up* pressed on the line of the audiobook `item` (`actions.add_audio` keeps the part it asked for): what
    runs, or what it waits for -> {"part": its item, "lining": the line's words, "paused": them while Anki Miner's circle
    is paused (`services.needs` picks: the window's own settings know it at the press)}; {} while it isn't pressed, once
    its job ended or was stopped (the question, and its button, again), or when the ask was undone."""
    from app.connect import runner
    rec = max((r for r in (runner._json_or_none(v) or {} for (v,) in conn.execute(
        "SELECT value FROM meta WHERE key >= ? AND key < ?", (f"{runner.ADD_AUDIO_ASKED}{lang}:",
                                                              f"{runner.ADD_AUDIO_ASKED}{lang};")))
                if r.get("item") == item and r.get("part") is not None), key=lambda r: r["pressed_at"], default=None)
    if rec is None:
        return {}
    job = next((j for j in jobs if j["item"] == rec["part"] and j["kind"] != book.SWAP), None)
    if job is None or job["reason"] in runner.LINING_UP_STOPS + (runner.STOPPED_BY_YOU,):   # (stopped, and pressed since?)
        ended = conn.execute("SELECT MAX(updated_at) FROM jobs WHERE language = ? AND item_id = ? AND kind != ?",
                             (lang, rec["part"], book.SWAP)).fetchone()[0]
        old = book.stamp_key(rec["pressed_at"]) <= book.stamp_key(_ago(runner.ADD_AUDIO_UNREAD_S, now))
        if old and not _still_asked(lang, rec["part"], rec["pressed_at"]) or ended and book.stamp_key(ended) >= book.stamp_key(rec["pressed_at"]):
            return {}
        say = runner.ADD_AUDIO_TURN if any(j["state"] in book.IN_FLIGHT for j in jobs) else runner.ADD_AUDIO_NEXT
        say += runner.ADD_AUDIO_LONG
    else:
        why = job["reason"]
        if job["state"] in book.IN_FLIGHT:      # (a line-up is a wait, before any card: `runner._pick`)
            say = runner.ADD_AUDIO_HELD.format(why=runner.ADD_AUDIO_MINING)
        elif why == runner.TURN:
            say = runner.ADD_AUDIO_TURN + runner.ADD_AUDIO_LONG
        elif not why:
            say = runner.ADD_AUDIO_NEXT + runner.ADD_AUDIO_LONG
        elif runner.lining_up(why):             # (how far, and how long at its own pace: `lineup.how_far`)
            say = why
        elif conn.execute("SELECT 1 FROM needs WHERE language = ? AND kind = ? AND say = ? AND fixed_at IS NULL",
                          (lang, runner.SPEECH_NEED, why)).fetchone():
            say = runner.ADD_AUDIO_HELD.format(why=runner.ADD_AUDIO_ANSWER[:1].upper() + runner.ADD_AUDIO_ANSWER[1:])
        else:
            say = runner.ADD_AUDIO_HELD.format(why=why)
    begun = job is not None and str(job["reason"] or "").startswith(runner.LINING_UP_FILE.partition("{")[0])
    kept = f". {runner.LINING_UP_KEPT}" if begun else ""        # (what the pause costs, once a file is under way)
    title = f"「{rec.get('title') or ''}」: "
    return {"part": rec["part"], "lining": title + say,
            "paused": title + runner.ADD_AUDIO_HELD.format(why=runner.PAUSED + kept)}


def _still_asked(lang, item_id, pressed_at):
    """Does the library still hold the *Mine now* on `item_id` that the press at `pressed_at` asked (its toast's Undo puts
    an older ask back, or none)? One that can't be read just now: yes, as it was."""
    db = _store_path(lang)
    try:
        conn = sqlite3.connect(pathlib.Path(db).as_uri() + "?mode=ro", uri=True, timeout=1.0, isolation_level=None)
        try:
            row = conn.execute("SELECT mine_asked FROM items WHERE id = ?", (item_id,)).fetchone()
        finally:
            conn.close()
    except Exception:
        return True
    return row is not None and row[0] is not None and book.stamp_key(row[0]) >= book.stamp_key(pressed_at)


def _ago(seconds, now=None):
    """The ledger's stamp of `seconds` ago."""
    at = now if now is not None else datetime.datetime.now(datetime.timezone.utc)
    return (at - datetime.timedelta(seconds=seconds)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _swap_jobs(conn, ids):
    """SWAP-ASK: the swap jobs among `ids` (the needs' jobs; one read) -> set of ids — *Needs you* folds several swaps
    stopped by one cause into one card (`services.needs.entries`)."""
    ids = sorted(int(i) for i in ids if i is not None)
    if not ids or not _has(conn, "jobs", "kind"):
        return set()
    marks = ",".join("?" * len(ids))
    return {r[0] for r in conn.execute(f"SELECT id FROM jobs WHERE kind = ? AND id IN ({marks})", [book.SWAP, *ids])}


def _skipped(conn, lang):
    """The items refused as not timed to their video whose *Needs you* entry you dismissed (open, not fixed: refused
    again at each start until their timing, subtitle or video changes, or *Mine anyway*) — sorted ids. The window
    counts them as no waiting episode (alpha 2's try, T2: "Waiting to make its cards (2)" sat on the strip after Sonic
    dismissed both). [] for a ledger with no `dismissed_at` yet."""
    if not _has(conn, "needs", "dismissed_at"):
        return []
    return [r[0] for r in conn.execute("SELECT DISTINCT item_id FROM needs WHERE language = ? AND kind = 'not-timed' "
                                       "AND fixed_at IS NULL AND dismissed_at IS NOT NULL AND item_id IS NOT NULL "
                                       "ORDER BY item_id", (lang,))]


def _made_today(conn, lang):
    """Cards Connect made today (local time): its made outcomes whose batch ended today."""
    rows = conn.execute("SELECT b.ended_at, COUNT(*) FROM outcomes o JOIN jobs j ON j.id = o.job_id JOIN batches b ON "
                        "b.job_id = o.job_id AND b.attempt = o.attempt WHERE j.language = ? AND o.outcome = 'made' "
                        "AND j.state != 'undone' AND b.ended_at IS NOT NULL GROUP BY b.ended_at", (lang,)).fetchall()
    today = _today()
    return sum(n for at, n in rows if _local_day(at) == today)


def _shelf(conn, lang):
    """The shelf's restore points (newest first) with their words, how many cards are on it now and how many the
    swap-in brought back today."""
    if not _has(conn, "shelf"):
        return {"on_shelf": 0, "runs": [], "swap_ins": 0}
    runs = []
    for run, cards, why, at, back in conn.execute(
            "SELECT run, COUNT(*), MIN(why), MIN(shelved_at), SUM(back_at IS NOT NULL) FROM shelf WHERE language = ? "
            "GROUP BY run ORDER BY MIN(shelved_at) DESC", (lang,)):
        words = [r[0] for r in conn.execute("SELECT DISTINCT word FROM shelf WHERE run = ? AND word IS NOT NULL "
                                            "ORDER BY word LIMIT ?", (run, SHELF_WORDS))]
        runs.append({"run": run, "cards": cards, "back": back or 0, "why": why, "at": at, "words": words})
    on = conn.execute("SELECT COUNT(DISTINCT card_id) FROM shelf WHERE language = ? AND back_at IS NULL",
                      (lang,)).fetchone()[0]
    swap_ins = 0                            # cards Surasura itself brought back today (the swap-in, ✅ P2.5-2)
    if _has(conn, "shelf", "back_by"):
        today = _today()
        swap_ins = sum(1 for (at,) in conn.execute("SELECT back_at FROM shelf WHERE language = ? AND back_by = "
                                                   "'surasura'", (lang,)) if _local_day(at) == today)
    return {"on_shelf": on, "runs": runs, "swap_ins": swap_ins}


def _tidied(conn, lang):
    """Kyou-SH2: the newest tidy that deleted cards and isn't undone -> {"id", "cards", "at", "why"}, or None."""
    if not _has(conn, "tidies"):
        return None
    row = conn.execute("SELECT id, deleted, at, why FROM tidies WHERE language = ? AND state = 'done' AND why != 'swap' "
                       "ORDER BY id DESC LIMIT 1", (lang,)).fetchone()      # Kantan-SL: a swap's Undo isn't a tidy
    if not row:
        return None
    try:
        cards = len(json.loads(row[1] or "[]"))
    except ValueError:
        return None
    return {"id": row[0], "cards": cards, "at": row[2], "why": row[3]} if cards else None


def _tidy_unsaved(conn, lang):
    """Kyou-SH3 (F4): the newest tidy whose backup couldn't be written or didn't read back (state `unsaved`: nothing
    deleted), unless a tidy after it went through -> {"id", "cards" (the cards it would have deleted), "at", "why"},
    or None."""
    if not _has(conn, "tidies"):
        return None
    row = conn.execute("SELECT id, notes, at, why, state FROM tidies WHERE language = ? AND state IN ('done', "
                       "'restoring', 'undone', 'unsaved') ORDER BY id DESC LIMIT 1", (lang,)).fetchone()
    if not row or row[4] != "unsaved":
        return None
    try:
        cards = len(json.loads(row[1] or "{}"))
    except ValueError:
        return None
    return {"id": row[0], "cards": cards, "at": row[2], "why": row[3]} if cards else None


NEEDS_YOU_LINE = "Waiting for you: see Needs you."
UPDATING_LINE = "Connect is updating your list"     # F9: its own Generate (before mining, or after it)


def _line(conn, lang, rec, open_jobs, items, is_running, need_says=()):
    """U1's line and its state (working · waiting · idle). A job waiting on something *Needs you* lists says so in
    its own words there; the line points at it instead of repeating them (the contract: never Needs you's words).
    While Connect runs its own Generate (F9, `rec["updating"]`) and no job is mid-step: *Connect is updating your
    list*."""
    working = [j for j in open_jobs if j["state"] in book.IN_FLIGHT]
    if working and is_running:
        job = working[0]
        started = (conn.execute("SELECT value FROM meta WHERE key = ?", (f"run:{lang}",)).fetchone() or [None])[0]
        finished = 0
        if started:
            fin = ",".join("?" * len(book.FINISHED))
            finished = conn.execute(f"SELECT COUNT(*) FROM jobs WHERE language = ? AND state IN ({fin}) AND "
                                    f"updated_at >= ?", (lang,) + book.FINISHED + (started,)).fetchone()[0]
        total = finished + len(open_jobs)
        title = items.get(job["item_id"], {}).get("title") or "an episode"
        source = _source(job)
        if source:      # Kantan-SD 6 (PROVISIONAL): the episode whose words are made, and where this sentence is from
            return (f"Making cards {finished + 1} of {total} for {title} — a sentence from {source} "
                    f"({STEP_WORDS[job['state']]})"), "working"
        return f"Making cards {finished + 1} of {total} — {title} ({STEP_WORDS[job['state']]})", "working"
    if rec.get("updating"):                 # F9: a mining job's line wins; then Connect's own Generate
        return UPDATING_LINE, "working"
    if open_jobs:
        first = sorted(open_jobs, key=lambda j: (items.get(j["item_id"], {}).get("place", (9, 0.0)), j["id"]))[0]
        if first.get("reason"):
            return (NEEDS_YOU_LINE if first["reason"] in need_says else first["reason"]), "waiting"
        n = len({j["item_id"] for j in open_jobs})      # (an episode's own job and a press's beside it: one)
        noun = "episode waits" if n == 1 else "episodes wait"
        # Connect running: it comes to them at its next look (`runner.LOOK_EVERY_S`; the strip's `feed.NEXT_LOOK`),
        # else at its next start (alpha 3 intent keeper #8: the two lines never disagree) — and between two of one
        # look's episodes they wait their turn (`_turns`' `between`, A2), as the strip says
        from app.connect import runner
        when = ("Connect is making them one after another." if is_running and any(
                    e.get("reason") == runner.TURN for e in rec["jobs"])
                else "Connect comes to them within 2 minutes." if is_running else "Connect makes them at its next start.")
        return f"{n} {noun} for their cards: {when}", "waiting"
    if rec["made_today"]:
        return f"Up to date · {rec['made_today']} cards made today", "idle"
    return "Up to date", "idle"


def _items(lang, ids):
    """{item id: {"title", "place"}} from the library store, read-only (`mode=ro`): the title as Connect names an
    episode (the entry's title, else the file's name); the place NOW first, in order. {} when it can't be read."""
    ids = sorted(i for i in ids if i is not None)
    if not ids:
        return {}
    try:
        from app import library_store
        from app.path_utils import get_data_path
        db = library_store.library_db_path(lang, get_data_path(lang))
        if not os.path.exists(db):
            return {}
        conn = sqlite3.connect(pathlib.Path(db).as_uri() + "?mode=ro", uri=True, timeout=1.0, isolation_level=None)
    except Exception:
        return {}
    out = {}
    try:
        conn.execute("PRAGMA query_only=1")
        for at in range(0, len(ids), 500):
            part = ids[at:at + 500]
            for item_id, rel_path, entry, tier, ord_ in conn.execute(
                    f"SELECT id, rel_path, entry, tier, ord FROM items WHERE id IN ({','.join('?' * len(part))})",
                    part):
                try:
                    title = (json.loads(entry) or {}).get("title")
                except (ValueError, AttributeError):
                    title = None
                out[item_id] = {"title": title or os.path.basename(rel_path or "") or None,
                                "place": (0 if tier == "now" else 1, ord_)}
    except sqlite3.Error:
        return out
    finally:
        conn.close()
    return out


# --------------------------------------------------------------------------- #
# The window's two writes (*Needs you*)
# --------------------------------------------------------------------------- #
def mark_seen(ids, path=None):
    """*Needs you* was shown: `ids` stop counting in the badge, still listed -> how many changed. No ledger → 0 (the
    window never makes one)."""
    path = path or book.path()
    if not ids or not os.path.exists(path):
        return 0
    with book.Ledger(path) as ledger:
        return ledger.mark_seen(ids)


def dismiss(need_id, path=None):
    """*Dismiss*: the entry leaves the list -> True when it did. `need_id` may be several (SWAP-ASK: one card for
    several swaps stopped by one cause dismisses each of them)."""
    path = path or book.path()
    if not os.path.exists(path):
        return False
    ids = need_id if isinstance(need_id, (list, tuple)) else (need_id,)
    with book.Ledger(path) as ledger:
        return any([ledger.dismiss(i) for i in ids])


# --------------------------------------------------------------------------- #
# Logs (03 §4: *Open logs folder*, *Save logs to a file…*)
# --------------------------------------------------------------------------- #
LOG_DAYS = 7
NEVER_SAVED = ("settings-export.json",)     # Anki Miner's settings may hold a key (CLAUDE.md §6): never in the zip


def logs_folder():
    from app.cli import contract
    return contract.log_folder()


def log_files(now=None, skip=None, left_out=None):
    """The logs a saved zip takes — one rule for *Save logs to a file…* and Report a problem's zip (`app/report.py`):
    Surasura's logs folder (the command line's, Generate's) and Anki Miner's result files from Connect's run folders,
    each written in the last 7 days; never a run's `settings-export.json`, a file named like a key or a secret, a link
    (a linked folder is never walked) or a cloud placeholder (the evidence collector's rules, `app/report.py`).
    `skip`: a path never taken (the zip being written); `left_out`, a list, is told each file refused and why.
    -> [(path, name in the zip)]."""
    import time
    from app import report
    now = now or time.time()
    target = os.path.normcase(os.path.abspath(skip)) if skip else None
    out = []
    folder = logs_folder()
    for root, dirs, files in os.walk(folder):
        dirs[:] = [d for d in dirs if not report.is_link(os.path.join(root, d)) and not report.is_secret(d)]
        for name in sorted(files):
            full = os.path.join(root, name)
            arc = os.path.join("logs", os.path.relpath(full, folder))
            why = report.why_not(full)
            if why:
                if left_out is not None:
                    left_out.append(f"{arc}: {why}")
                continue
            try:
                if os.path.normcase(os.path.abspath(full)) == target or \
                        now - os.path.getmtime(full) > LOG_DAYS * 86400:
                    continue        # the zip itself, or older than 7 days
            except OSError:
                continue
            out.append((full, arc))
    runs = os.path.join(os.path.dirname(book.path()), "runs")
    for root, dirs, files in os.walk(runs):
        dirs[:] = [d for d in dirs if not report.is_link(os.path.join(root, d)) and not report.is_secret(d)]
        for name in sorted(files):
            if name in NEVER_SAVED or not (name.startswith("result") and name.endswith(".json")):
                continue
            full = os.path.join(root, name)
            why = report.why_not(full)
            if why:
                if left_out is not None:
                    left_out.append(f"{os.path.join('anki-miner', os.path.relpath(full, runs))}: {why}")
                continue
            try:
                if now - os.path.getmtime(full) > LOG_DAYS * 86400:
                    continue
            except OSError:
                continue
            out.append((full, os.path.join("anki-miner", os.path.relpath(full, runs))))
    return out


def save_logs(dest, now=None):
    """One zip at `dest` of `log_files` -> the names written."""
    import zipfile
    names = []
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for full, arc in log_files(now, skip=dest):
            z.write(full, arc)
            names.append(arc)
    return names
