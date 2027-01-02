"""surasura-cli's library verbs for Connect (P2.1; P1.5 09-hato-layer §2, P0.3 03-verbs): `register`, `place`, `finish`,
and `connect` (in P2.1: `--consume-only`, the inbox read once); P2.5's `undo` (a batch, the shelf) and `logs`.

- `register` takes hato's pairing record v1 on stdin (`--pairing -`) or from a file — never on the command line, which
  is logged — and registers it in the library store. **With Connect's preview off it answers `skipped` and writes
  nothing** (master_manifest.json and the window's undo stack untouched): the preview off is 2.5. Its body after the
  read is `register_record`, which hato's back-fill (`app/connect/hato.py`, P3.2) calls for each of hato's pairings.
  **A video in a folder the learner skipped** (*Never read this folder*: the record's `video_path`, or the subtitle
  hato wrote beside it) answers `skipped` too (`folder skipped`), nothing written (Kura-NA).
- `connect` (P2.4) runs Connect's loop (`app/connect/runner.py`) until no job is left; `--consume-only` reads the
  inbox once and exits (P2.1).
- `place` and `finish` are a person's verbs, accepted from any program: each placement is logged with `--source`
  (✅ G1.3-5: another program's placement counts like yours, its name recorded). `finish` comes with Surasura 3.0
  (✅ P2.1-1): through 2.x the window's Graduate still marks an item's words known, and finish never does (✅ Q2-5).

Every store write is one short transaction (02 §9, S-R-6); with no store (JSON mode, read-only) nothing is written
(G1.1-10). Light by rule (02 §5): no Tk, Qt, pandas or requests; every import is inside the verb that needs it.
"""
import codecs
import hashlib
import json
import os
import re
import sqlite3
import sys
import time

from app.cli import contract
from app.cli.contract import CliError
from app.cli.verbs import LANGUAGES, add_language, add_wait, language, require_set_up, settings

RECORD_MAX = 64 * 1024          # a record is well under 4 KiB; over 64 KiB is refused (09 §1)
_KEY = re.compile(r"v1-[0-9a-f]{64}")
_SHA = re.compile(r"[0-9a-f]{64}")
# The record v1's fields (09 §1): every one present (null where the table allows it)
REQUIRED = ("schema", "content_key", "producer", "producer_version", "language", "video_path", "video_size",
            "subtitle_path", "library_path", "subtitle_sha256", "verdict", "picked_by", "show", "jimaku_entry_id",
            "anilist_id", "tmdb_id", "subtitle_source", "paired_at")
_TEXT = ("producer", "producer_version", "video_path", "subtitle_path", "library_path", "verdict", "picked_by",
         "paired_at")
PREVIEW_OFF = "connect preview off"
FOLDER_SKIPPED = "folder skipped"           # Kura-NA: the video lies in a folder the learner skipped (`Store.skipped_holding`)
AUTOMATION_OFF = "automation off"           # D29's switch (`logic.automation`): Connect mines nothing by itself
PAUSED = "paused"                           # Mado-PZ: Anki Miner's circle paused at the bar
TIER_OF = {"now": "now", "soon": "soon", "later": "goal"}


# --------------------------------------------------------------------------- #
# Shared
# --------------------------------------------------------------------------- #
def _bad(message, **context):
    return CliError("bad-data", message, **context)


def _open_store(lang):
    """The language's library store, or `needs-you` (none yet, JSON mode or read-only: nothing may be written)."""
    from app.connect import library
    store = library.open_store(lang, role="register")
    if store is None:
        raise CliError("needs-you", "Surasura's library isn't ready for this yet.", ask="Open Surasura once")
    return store


def _store_write(write, wait):
    """Run one short store write, retried while another program holds the library's write lock, for up to `wait`
    seconds (`--wait`) -> its result; still held -> `busy`."""
    from app import library_store
    deadline = time.monotonic() + max(0.0, wait or 0.0)
    while True:
        try:
            return write()
        except library_store.StoreBusy:
            if time.monotonic() >= deadline:
                raise CliError("busy", "Another Surasura program is changing the library. Try again in a moment.",
                               lock="library", held_by=None) from None
            time.sleep(0.25)
        except library_store.StoreReadOnly:
            raise CliError("failed", "Surasura's library can't be written just now. Open Surasura to see why.") \
                from None


def _read_new(lang, loaded):
    """CLOSED-1: the drop's words read now, with no window open (`indexer.wake`); never fails the verb."""
    try:
        from app import indexer
        indexer.wake(lang, loaded)
    except Exception:
        contract.log.exception("The new file isn't read yet; the next open does")


def _kick(loaded):
    """Start Connect if it should run (P2.1 row 2.1.5); never fails the verb."""
    try:
        from app.connect import kick
        kick.kick(loaded)
    except Exception:
        contract.log.exception("Connect wasn't started")


_SOURCE = re.compile(r"[a-z0-9_-]{1,32}")
# the names the store and the window log their own placements under, and the producers of the records only Surasura
# writes (a folder's origin, a *Link…*: another program claiming one would be released by *Trust my subtitles'
# timing*, `fit_check.OWN_PRODUCERS`). `youtube` stays open: the placing rules name it for a downloader that registers
RESERVED = ("user", "undo", "sync", "source", "surasura")


def _source(value):
    """`--source`: a short program name (as the placement log keeps it), never one the store or a person uses."""
    if not _SOURCE.fullmatch(value or "") or value in RESERVED or value.startswith("rule"):
        raise CliError("usage", "--source is your program's name: lowercase letters, digits, - or _, up to 32 "
                                f"(not {', '.join(RESERVED)} or rule…).")
    return value


# --------------------------------------------------------------------------- #
# register (09-hato-layer §2)
# --------------------------------------------------------------------------- #
def register_args(parser):
    add_language(parser)
    add_wait(parser)
    parser.add_argument("--pairing", required=True, metavar="-|FILE",
                        help="the pairing record (JSON): - to read it from stdin, or a file's path")
    parser.add_argument("--backfill", action="store_true",
                        help="a pairing made before Connect was switched on: recorded, never mined because of it")


def _no_constant(name):
    raise ValueError(f"{name} isn't JSON")          # NaN, Infinity: never into the store or its copy


def _read_record(source):
    """The record's bytes from stdin (`-`) or a file, strict UTF-8 (a BOM accepted) -> a dict, or `bad-data`."""
    if source == "-":
        stream = getattr(sys.stdin, "buffer", None)
        if stream is None:
            raise _bad("No pairing record on stdin.")
        data = stream.read(RECORD_MAX + 1)
    else:
        try:
            with open(source, "rb") as f:
                data = f.read(RECORD_MAX + 1)
        except OSError as e:
            raise _bad("The pairing record's file can't be read.", detail=str(e)) from None
    if len(data) > RECORD_MAX:
        raise _bad(f"The pairing record is over {RECORD_MAX // 1024} KiB.")
    if data.startswith(codecs.BOM_UTF8):
        data = data[len(codecs.BOM_UTF8):]
    try:
        record = json.loads(data.decode("utf-8"), parse_constant=_no_constant)
    except (UnicodeDecodeError, ValueError) as e:
        raise _bad("The pairing record isn't JSON in UTF-8.", detail=str(e)) from None
    if not isinstance(record, dict):
        raise _bad("The pairing record isn't a JSON object.")
    return record


def _check_record(record):
    """The record v1's shape (09 §1): `version-skew` for a newer schema, `bad-data` for anything malformed."""
    schema = record.get("schema")
    if isinstance(schema, bool) or not isinstance(schema, int) or schema < 1:
        raise _bad("The pairing record has no schema number.")
    if schema > 1:
        raise CliError("version-skew", f"This pairing record (schema {schema}) is newer than this Surasura reads. "
                                       "Update Surasura.", schema=schema)
    missing = [k for k in REQUIRED if k not in record]
    if missing:
        raise _bad("The pairing record is missing fields.", missing=missing)
    wrong = [k for k in _TEXT if not isinstance(record[k], str) or not record[k].strip()]
    if not isinstance(record["content_key"], str) or not _KEY.fullmatch(record["content_key"]):
        wrong.append("content_key")
    if not isinstance(record["subtitle_sha256"], str) or not _SHA.fullmatch(record["subtitle_sha256"]):
        wrong.append("subtitle_sha256")
    if record["language"] not in LANGUAGES:
        wrong.append("language")
    if isinstance(record["video_size"], bool) or not isinstance(record["video_size"], int) or record["video_size"] < 0:
        wrong.append("video_size")
    if record["show"] is not None and not isinstance(record["show"], dict):
        wrong.append("show")
    producer = record["producer"]
    if isinstance(producer, str) and (not _SOURCE.fullmatch(producer) or producer in RESERVED
                                      or producer.startswith("rule")):
        wrong.append("producer")        # a short program name: the placement log records it as who registered
    if wrong:
        raise _bad("The pairing record has fields Surasura can't read.", fields=wrong)


def _in_library(path, lang):
    """Is `path` an absolute path under the language's data folder? (checked before anything is written; the store
    refuses it too)"""
    from app.path_utils import get_data_path
    if not os.path.isabs(path):
        return False
    try:
        rel = os.path.relpath(os.path.abspath(path), get_data_path(lang))
    except ValueError:              # another drive (Windows)
        return False
    return not (rel in (os.curdir, os.pardir) or rel.startswith(os.pardir + os.sep) or os.path.isabs(rel))


def _sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def register(args):
    """hato's verb: the pairing record → the store (`library_store.register_headless`) → where the item is."""
    return register_record(_read_record(args.pairing), args.lang, backfill=args.backfill, wait=args.wait)


def register_record(record, lang, *, backfill=False, wait=0.0, loaded=None):
    """`register`'s body once the record is read (one code path: the verb and hato's back-fill, `app/connect/hato.py`)
    -> the verb's answer, or `CliError`. `lang`: the caller's `--lang` (None: the record's). `loaded`: settings.json as
    read, else read here, strictly — the back-fill hands None, so a switch turned off part-way stops it at the next
    line. `backfill`: a pairing made before Connect was on, recorded with no placement event (never mined because of
    it), never placed by a rule, never a kick."""
    _check_record(record)
    if lang and lang != record["language"]:
        raise CliError("usage", f"--lang {lang} but the record's language is {record['language']}.")
    lang = record["language"]
    key = record["content_key"]
    if loaded is None:
        loaded = settings()
    from app import tools_entry
    if not tools_entry.registers(loaded, lang):     # set-up, not automation (P4.1 row 4.1.1): registers with it off
        return {"file_id": None, "landed": "skipped", "tier": None, "position": None, "pairing": None,
                "content_key": key, "skipped": PREVIEW_OFF}
    require_set_up(lang)

    path = record["library_path"]
    if not _in_library(path, lang):
        raise _bad("The subtitle's copy isn't inside Surasura's library folder.", library_path=path)
    if not os.path.isfile(path):
        raise _bad("The subtitle's copy in Surasura's library isn't there.", library_path=path)
    if _sha256(path) != record["subtitle_sha256"]:
        raise _bad("The subtitle's copy in Surasura's library isn't the file hato paired.", library_path=path)

    from app import library_store, settings_manager
    from app.connect import library, rules
    # Connect's watermark set before the registration (a store this call builds too), so the drop is logged after it
    reader = None if backfill else library.READER
    done = _store_write(lambda: library_store.register_headless(lang, path, record, backfill=backfill,
                                                                  looks=library_store.PROBE_LOOKS, reader=reader),
                        wait)
    if done.code == library_store.EXIT_BUSY:
        if library_store.update_staged(looks=library_store.PROBE_LOOKS):
            raise CliError("update-staged", "Surasura is installing an update. Try again once it has restarted.")
        raise CliError("busy", "Surasura's library is being looked after by another Surasura program. Try again "
                               "in a moment.", lock="library-maintenance", held_by=None)
    if done.code == library_store.EXIT_NEEDS_YOU:
        raise CliError("needs-you", "Surasura's library isn't set up yet.", ask="Open Surasura once")
    if done.code == library_store.EXIT_BAD_DATA:
        raise _bad("The subtitle's copy isn't inside Surasura's library folder.", library_path=path)
    if done.code != library_store.EXIT_DONE:
        raise CliError("failed", f"Surasura's library couldn't take the pairing (code {done.code}).")

    out = {"file_id": done.file_id, "landed": done.landed, "tier": done.tier, "position": done.position,
           "pairing": done.pairing, "content_key": key}
    if done.landed == "skipped":                    # Kura-NA: a skipped folder's video — nothing written, as hato's
        out["skipped"] = FOLDER_SKIPPED             # `skipped` answer records it (its file left where it is)
        return out
    if backfill:
        return out
    work = False
    store = library.open_store(lang, role="register")
    if store is not None:
        with store:
            if done.tier == "arrivals" and settings_manager.paused(loaded, "arrivals"):
                # Kantan-G (Sonic 2026-11-19: a pause stops all a circle runs by itself): New arrivals paused — the
                # drop waits there, placed by its rule at the circle's resume (`rules.place_held`)
                _store_write(lambda: store.hold_drops([{"id": done.file_id, "producer": record.get("producer"),
                                                         "channel_id": record.get("channel_id")}]), wait)
                out["waits"] = PAUSED
                try:
                    fresh = settings()
                except CliError:
                    fresh = None
                if fresh is not None and not settings_manager.paused(fresh, "arrivals"):
                    # resumed while it was being taken in (the resume's own look may have missed it): placed now
                    try:
                        rule = _store_write(lambda: rules.apply(store, done.file_id, record, fresh), wait)
                    except ValueError:
                        rule = None
                    _store_write(lambda: store.forget_drops([done.file_id]), wait)
                    if rule:
                        out.pop("waits")
                        out["rule"] = rule
                        out["tier"], out["position"] = store.place_of(done.file_id)
            elif done.tier == "arrivals":
                # Every call while the item waits, so a retry after a failed first try still places it
                try:
                    rule = _store_write(lambda: rules.apply(store, done.file_id, record, loaded), wait)
                except ValueError:          # its anchor moved meanwhile: it waits, and hato's retry places it
                    contract.log.warning("a placing rule's anchor moved; item %s waits", done.file_id)
                    rule = None
                if rule:
                    out["rule"] = rule
                    out["tier"], out["position"] = store.place_of(done.file_id)
            from app.connect import inbox
            work = inbox.pending(store)
    _read_new(lang, loaded)
    if work:
        _kick(loaded)       # also on a retry: a crash after the commit never leaves the drop unread
    return out


# --------------------------------------------------------------------------- #
# place, finish (a person's verbs; P0.3 03-verbs)
# --------------------------------------------------------------------------- #
def _item_args(parser):
    add_language(parser)
    add_wait(parser)
    parser.add_argument("--file", type=int, required=True, metavar="ID",
                        help="the item's id (register's file_id)")
    parser.add_argument("--source", required=True, metavar="WHO",
                        help="who asks: your program's name, recorded with the placement")


def place_args(parser):
    _item_args(parser)
    parser.add_argument("--to", required=True, choices=("now", "soon", "later", "current"),
                        help="NOW, Soon or 6+ Months (2.x); current: the one Current list (Surasura 3.0)")
    parser.add_argument("--position", type=int, default=None, metavar="N",
                        help="its place there, from 1 (default: the top)")


def _item(store, item_id, lang):
    item = store.item(item_id)
    if item is None:
        raise _bad(f"There's no item {item_id} in the {lang} library.", file_id=item_id)
    return item


def _target(store, item_id, to, position):
    """Where `--to` / `--position` puts the item -> (tier, before_id, after_id): before the item now at that place,
    after the last when past the end, the top when no position (or 1). In *Current* (NOW, then Soon) a place right
    after NOW's last item stays in NOW."""
    if to == "current":
        now = [(i, "now") for i in store.ids("now") if i != item_id]
        others = now + [(i, "soon") for i in store.ids("soon") if i != item_id]
        tier = "now"
    else:
        tier = TIER_OF[to]
        now, others = [], [(i, tier) for i in store.ids(tier) if i != item_id]
    if position is None or position <= 1 or not others:
        return tier, None, None
    if position > len(others):
        return others[-1][1], None, others[-1][0]
    if now and position == len(now) + 1:
        return "now", None, now[-1][0]
    anchor, anchor_tier = others[position - 1]
    return anchor_tier, anchor, None


def place(args):
    """Put one item in a tier at a place, logged as `--source`'s placement; Connect kicked when it is on."""
    from app.connect import library
    if args.position is not None and args.position < 1:
        raise CliError("usage", "--position counts from 1.")
    source = _source(args.source)
    loaded = settings()
    lang = language(args, loaded)
    require_set_up(lang)
    store = _open_store(lang)
    with store:
        if args.to == "current" and not library.three_oh(store):
            raise CliError("usage", "--to current comes with Surasura 3.0. Use now, soon or later.")
        item = _item(store, args.file, lang)
        if item["tier"] == "graduated":
            raise _bad("That item is finished (Graduated). Bring it back from Surasura's window.", file_id=args.file)
        tier, before_id, after_id = _target(store, args.file, args.to, args.position)
        if loaded.get("connect_enabled"):       # set-up (P4.1 row 4.1.1): the watermark, never a start (`_kick`'s)
            _store_write(lambda: library.ensure_reader(store), args.wait)
        change = _store_write(lambda: library.place(store, args.file, tier, before_id=before_id, after_id=after_id,
                                                    source=source, exact=args.position is not None), args.wait)
        tier, position = store.place_of(args.file)
        if args.to == "current" and tier == "soon":
            position += len(store.ids("now"))           # its place in Current: NOW, then Soon
    if change is not None:
        _kick(loaded)
    return {"file_id": args.file, "tier": tier, "position": position, "moved": change is not None,
            "source": source}


def finish_args(parser):
    _item_args(parser)


def finish(args):
    """Move one item to *Finished* (3.0): no known word and no card changes (✅ Q2-5, Q2-6). Held to 3.0 (✅ P2.1-1)."""
    from app.connect import library
    source = _source(args.source)
    loaded = settings()
    lang = language(args, loaded)
    require_set_up(lang)
    store = library.open_store(lang, role="register")
    if store is None or not library.three_oh(store):
        if store is not None:
            store.close()
        raise CliError("usage", "finish comes with Surasura 3.0. Until then, use Graduate in Surasura's window "
                                "(it also marks the item's words known).")
    with store:
        _item(store, args.file, lang)
        change = _store_write(lambda: library.finish(store, args.file, source=source), args.wait)
        tier, position = store.place_of(args.file)
    return {"file_id": args.file, "tier": tier, "position": position, "finished": change is not None,
            "source": source}


# --------------------------------------------------------------------------- #
# connect (P2.1: the inbox, once; P2.4: the loop)
# --------------------------------------------------------------------------- #
ROUNDS = 20         # reads of the log a Connect makes before it leaves the rest to the next one


def connect_args(parser):
    import argparse
    parser.add_argument("--consume-only", action="store_true",
                        help="read the library's new placements into Connect's queue, then exit (no mining)")
    parser.add_argument("--looks", type=int, default=None, help=argparse.SUPPRESS)    # tests and drills: at most N


def connect(args):
    """Connect, one per install (its `connect` lock): a second one answers `skipped` at once. Started by `kick`. Reads
    every language's log (one lock for both: a kick for Chinese while a Japanese read runs is this run's work), and
    again after letting go of its lock while anything new was logged meanwhile — a kick that found it running is never
    lost."""
    loaded = settings()
    # `connect_on` (P4.1 row 4.1.1) as its two halves, each answered in its own words: Connect's switch first
    if not loaded.get("connect_enabled"):
        return {"skipped": PREVIEW_OFF}
    from app import settings_manager
    if not settings_manager.automation(loaded):        # 3.0 (P3.3 C1): D29 off is no automatic mining
        return {"skipped": AUTOMATION_OFF}
    if settings_manager.paused(loaded, "miner"):          # Mado-PZ: paused until the learner's click resumes it
        return {"skipped": PAUSED}
    from app import locks
    from app.connect import inbox, kick, ledger_aside, library
    from app.path_utils import get_user_files_path
    languages = [lang for lang in LANGUAGES if os.path.isdir(get_user_files_path(lang))]
    if not languages:
        raise CliError("not-set-up", "Surasura isn't set up yet. Open Surasura once to set it up.")
    from app.connect.ledger import Ledger, TooNew
    written = ledger_aside.last_write()
    try:
        Ledger().close()                    # a ledger a newer Surasura wrote: refused, said so (both paths)
    except TooNew as e:
        raise CliError("needs-you", str(e), ask="Update Surasura") from None
    except sqlite3.DatabaseError as e:
        if not ledger_aside.damaged(e):
            raise                           # (damaged: set aside below, under Connect's lock)
    if not args.consume_only:
        return _loop(loaded, languages, getattr(args, "looks", None), written)
    out = {lang: {"queued": [], "dropped": [], "reconciled": False, "read": 0, "missed": []} for lang in languages}
    rounds = 0
    while rounds < ROUNDS:
        try:
            held = locks.take(kick.LOCK, "Connect", wait=1.0)   # a kick's look holds it well under a millisecond
        except locks.Busy:
            if rounds == 0:
                return {"skipped": "already running"}
            break                                               # another Connect took over: it reads the rest
        rounds += 1
        with held:
            if rounds == 1:
                try:
                    ledger_aside.heal(languages, written=written)
                except TooNew as e:
                    raise CliError("needs-you", str(e), ask="Update Surasura") from None
            try:                            # SORT-BAR: and "mining now" while it writes the inbox's jobs
                mining = locks.take(kick.MINING, "Connect reading its inbox", wait=1.0)
            except locks.Busy:
                break                       # a Sort again or Put back runs: the inbox stays in the log for the
                                            # next Connect's look (the window kicks one at its next placement)
            with mining:
                for lang in languages:
                    store = library.open_store(lang)
                    if store is None:
                        continue                                    # no store (JSON mode, read-only): nothing written
                    with store:
                        got = _store_write(lambda: inbox.consume(store, lang), 10.0)
                        if rounds == 1:
                            out[lang]["level"] = _level(store, lang, loaded)     # P2.2: once a run, after the inbox
                    mine = out[lang]
                    mine["queued"] += got["queued"]
                    mine["dropped"] += got["dropped"]
                    mine["reconciled"] = mine["reconciled"] or got["reconciled"]
                    mine["read"] += got["read"]
                    mine["missed"] += got["missed"]
        if not any(_pending(lang) for lang in languages):
            break
    # A sync a writer verb left pending (S3) is sent before Connect exits, never once Anki has closed (P2.3; E1.1 04
    # §3: a pending sync never dies with its process). Outside Connect's lock: a kick meanwhile starts a reader.
    from app.cli.verbs import _session
    session = _session(loaded)
    if session is not None:
        from app import anki_connect
        session.settle(anki_connect.address(loaded), loaded)
    return {"languages": out, "rounds": rounds}


def _woken_since(summary):
    """Was Connect woken after its run's last look at the wake mark (`summary["wake_seen"]`)? A link made while it
    settled its sync and exited (Michi-VF review r2) puts nothing in the inbox: only the mark says so. A summary
    without the stamp (a test's stand-in run) says no."""
    if "wake_seen" not in summary:
        return False
    from app.connect import kick
    return kick.wake_stamp() != summary["wake_seen"]


def _loop(loaded, languages, looks=None, written=None):
    """P2.4: Connect's loop under its one lock (a second Connect answers `skipped`), the cycle collector paused while
    it runs (`batch_gc`); a kick that came while it held the lock is read by the next one, started before this exits —
    and a run stopped for a newer build in the program folder starts that build's Connect (Haya-CL)."""
    from app import batch_gc, locks
    from app.connect import kick, ledger_aside, runner
    from app.connect.ledger import TooNew
    try:
        held = locks.take(kick.LOCK, "Connect", wait=1.0)
    except locks.Busy:
        return {"skipped": "already running"}
    summary = None
    try:
        try:
            with held:
                ledger_aside.heal(languages, written=written)       # LEDGER-ASIDE: a damaged ledger never stops a start
                try:
                    summary = batch_gc.without_cycle_collection(runner.run)(loaded, languages, looks=looks)
                except sqlite3.DatabaseError as e:  # damaged under the run: once more, on the new one
                    if not ledger_aside.damaged(e) or ledger_aside.heal(languages, full=True) is None:
                        raise
                    summary = batch_gc.without_cycle_collection(runner.run)(loaded, languages, looks=looks)
        except TooNew as e:
            raise CliError("needs-you", str(e), ask="Update Surasura") from None
        if summary.get("stopped") == runner.REPLACED:
            _kick(loaded)               # Haya-CL: a newer build under it: the folder's own Connect takes over
        elif not summary.get("stopped") and (_woken_since(summary) or (
                not summary.get("inbox_unread") and any(_pending(lang) for lang in languages))):
            # logged after its last read: the next Connect reads it. Ended with no window open and an inbox it couldn't
            # read (Haya-CL): only a kick since its last look starts one — that inbox waits for the next start, never
            # a Connect started again and again with no window to wait for
            _kick(loaded)
        return summary
    finally:
        _release_finish(summary, runner)


def _release_finish(summary, runner):
    """P3.2-AMN: outside the lock, a check still running gets what is left of its wait (`am_release.finish`) — after
    a run that ended or raised alike, never when the run stopped for an update or one is staged by now (looked at
    `PROBE_LOOKS` times, as the command line does): the updater waits on this exit. Nor after a run stopped for a
    Start over or *Move my library* (START-OVER, MOVE-STOPS): its mover waits on this exit too. Its attempt was saved before GitHub was asked, so a
    check cut off still counts."""
    try:
        if summary is not None and summary.get("stopped") in (runner.STOPPED_FOR_UPDATE, *runner.STOPPED_FOR_MOVES):
            return
        from app.connect import am_release
        if not am_release.running():
            return                      # no check running: nothing to wait for, no look needed
        from app import library_store
        if library_store.update_staged(looks=library_store.PROBE_LOOKS):
            return
        am_release.finish()
    except Exception:
        pass                            # a courtesy: Connect's exit never fails on it


def _level(store, lang, loaded, held=None):
    """P2.2, the level raise's look (`app/connect/level.py`) on the list `results/` holds for this language: the
    newly listed words of the episodes already mined, top 20 first, as `level` jobs; None when there's no list of it
    to read (another language's, none yet, a Generate writing it). `held`: *Mine only episodes I've pre-studied* as it
    is now (a run's: it can be turned while Connect runs, and its jobs ask it so); None: `loaded`'s."""
    from app.connect import level
    from app import settings_manager
    if held is None:
        held = settings_manager.prestudied_only(loaded)
    if held:
        try:                    # PRESTUDY-NEW: the words stepped onto whose top-up a busy ledger or an open job held
            level.top_up_seen(store, None, lang)
        except Exception as e:  # left owed for the next look
            contract.log.info("Connect: the pre-studied words stepped onto weren't topped up now (%s): %s", lang, e)
    try:
        read = _read_list(lang)
        marks_wait = _marked(store, lang, held, read)
        if read is None:
            return {"marks_wait": True} if marks_wait else None
        signature, listed, file_words = read
        waiting = None
        if held:                                        # PRESTUDY-NEW: a raise names no word waiting for a look
            waiting = {k for keys in store.prestudy_waiting().values() for k in keys}
        got = level.check(store, lang, listed, signature, file_words, waiting=waiting)
        # SPOILER-SAFE (D1): the words that waited for a sentence from what you've watched, made once their episode's
        # lines are let in — a watched mark moves no list, so on every look, whatever `check` did
        try:
            from app.connect import ledger as book, sentences
            mode = sentences.spoilers_of(loaded)
            let_in = None if mode == sentences.ALLOWED else sentences.spoiler_items(
                lang, sentences.ai_voice(loaded, lang), mode)
            own = book.Ledger()
            try:
                got["unwaited"] = level.unwait(store, lang, own, listed, let_in)
            finally:
                own.close()
        except Exception as e:  # (the safe set unread: nothing let in — they wait for the next look)
            got["unwaited_error"] = f"{type(e).__name__}: {e}"
        # PRESTUDY-MINE: the words left out until something moved (their line's other word learned, a line free again)
        try:
            from app.cli import verbs
            from app.connect import ledger as book
            with book.Ledger() as own:
                got["relooked"] = level.relook(store, lang, own, listed,
                                               verbs.relook_stamp(loaded, lang, signature, own),
                                               lambda: verbs.relook_facts(loaded, lang))
        except Exception as e:  # (looked at again at the next look: nothing was recorded)
            got["relooked_error"] = f"{type(e).__name__}: {e}"
        return got
    except Exception as e:      # a busy ledger, a store that can't be read: this look is skipped, never the run
        return {"error": f"{type(e).__name__}: {e}"}


def _marked(store, lang, held, read):
    """MINE-STUDIED: the cards of the episodes marked pre-studied since the last look asked for
    (`level.ask_marked`) -> whether one waits for the list. Its own try: a busy ledger or store leaves the marks for the
    next look. The switch off: the marks kept are let go, so switching it on again never mines them all."""
    from app.connect import level
    from app.connect import ledger as book
    try:
        with book.Ledger() as own:
            if held:
                return level.ask_marked(store, lang, own, read)
            if own.marks_asked(lang) is not None:
                with own.transaction():
                    own.forget_marks(lang)
    except Exception as e:
        contract.log.info("Connect: the episodes marked pre-studied weren't asked for now (%s): %s", lang, e)
    return False


def _read_list(lang):
    """(the run signature, the list {(Word, Reading): its place}, `file_words.json`) of the last Generate, read under
    `results` (a Generate writing them is waited for 5 s, then left to the next look) — or None."""
    from app.cli import verbs
    try:
        with contract.take_lock("results", "Connect reading the list", wait=5.0):
            holds = verbs._results_language()
            folder = verbs._results_dir()
            path = os.path.join(folder, verbs.PRIORITY_CSV)
            # Only a list known to be this language's: one whose language can't be told is no look (another
            # language's list recorded as this one's would make its whole list "newly listed" at its next Generate)
            if holds != lang or not os.path.exists(path):
                return None
            signature = verbs.read_run_stamp_here()
            if signature is None:
                return None                         # a Generate that didn't finish: its list may be cut short
            rows = verbs._read_rows(path)
            try:
                with open(os.path.join(folder, "file_words.json"), "r", encoding="utf-8") as f:
                    file_words = json.load(f)
            except (OSError, ValueError):
                file_words = {}
    except CliError:
        return None
    if not isinstance(file_words, dict):
        file_words = {}
    listed = {}                                     # {key: its place}, as the pick reads it (`verbs._listed`)
    for row in rows:
        listed.setdefault((row.get("Word", ""), row.get("Reading", "")), len(listed))
    return signature, listed, file_words


def _pending(lang):
    from app.connect import inbox, library
    store = library.open_store(lang)
    if store is None:
        return False
    with store:
        return inbox.pending(store)


# --------------------------------------------------------------------------- #
# setup (P2.3: the setup checks, P1.5 04-onboarding §1)
# --------------------------------------------------------------------------- #
def setup_args(parser):
    add_language(parser)
    parser.add_argument("--use-anki-profile", action="store_true",
                        help="Connect makes cards in the Anki profile open now, from now on")


def setup(args):
    """Every piece Connect needs, in order, each missing one named in plain words with its one action
    (`app/connect/setup.py`). Exit 0 whatever is missing: the list is the answer. With Connect's preview on the setup
    record is kept (`<local data>/connect/setup.json`); off, nothing is written. Asks Anki read-only and Anki Miner its
    `--api version`, `profiles` and `check`; never syncs, writes Anki or starts Anki."""
    loaded = settings()
    lang = language(args, loaded)
    require_set_up(lang)
    if args.use_anki_profile and not loaded.get("connect_enabled"):     # set-up (P4.1 row 4.1.1), not automation
        raise CliError("usage", "--use-anki-profile is for Connect's preview: switch it on first.")
    from app.connect import setup as checking
    contract.emit_progress("checking Anki and Anki Miner", 0, 1)
    out = checking.checks(loaded, lang, use_open_profile=args.use_anki_profile)
    if args.use_anki_profile:
        anki, profile = out["checks"][0], out["checks"][1]
        if anki["state"] != checking.OK:
            raise CliError("anki-closed", f"{anki['say']} Surasura can't see which profile to use until it answers.")
        if profile["state"] != checking.OK:
            raise CliError("failed", profile["say"])
        if not out["recorded"]:
            raise CliError("failed", checking.NOT_RECORDED)
        _kick(loaded)                           # the waiting episodes go on now, as after the window's press
    contract.emit_progress("done", 1, 1)
    return dict(out, language=lang, connect=bool(loaded.get("connect_enabled")))     # set-up (P4.1 row 4.1.1)


# --------------------------------------------------------------------------- #
# undo, logs (P2.5: *Undo this batch*, the shelf put back; 03-actors §4's logs)
# --------------------------------------------------------------------------- #
def undo_args(parser):
    add_language(parser)
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--job", type=int, metavar="N", help="the batch (Connect's job, as `status` lists it) to undo")
    which.add_argument("--shelf", metavar="RUN", help="a shelf restore point to put back (as `status` lists it)")
    which.add_argument("--tag-names", action="store_true",
                       help="put your cards' older Surasura tag names back (the one-time rename, TAGS-118)")
    parser.add_argument("--confirm", action="store_true",
                        help="do it (it can't be undone); without it, only what it would do")


def undo(args):
    """*Undo this batch* (`--job`): the batch's cards nobody studied or changed, deleted from Anki; the rest listed
    with why (`app/connect/undo.py`). `--shelf`: a shelf restore point put back. `--tag-names`: the one-time rename
    of the cards' source tags taken back (`app/connect/tag_names.py`; every language's cards: no window button).
    Without `--confirm`, the plan only (nothing written). The window's in 2.x; only with Connect's preview on. Never
    while you review."""
    loaded = settings()
    if not loaded.get("connect_enabled"):       # yours to ask with the automation off too (P4.1 row 4.1.1: set-up)
        return {"skipped": PREVIEW_OFF}
    if args.tag_names:
        from app.connect import tag_names
        return tag_names.act(loaded, confirm=args.confirm, sync=_owe_sync)
    from app.connect import undo as undoing
    # the window's sequence too (P3.1 row 3.1.5): the checks, the plain words and the owed sync live in one place
    return undoing.act(loaded, language(args, loaded), job=args.job, shelf_run=args.shelf, confirm=args.confirm,
                       sync=_owe_sync)


def add_audio_args(parser):
    add_language(parser)
    which = parser.add_mutually_exclusive_group(required=True)
    which.add_argument("--book", metavar="EPUB", help="the book (its EPUB in the library) to line up with its "
                                                      "audiobook, so add-sound can give its cards the narrator's voice")
    which.add_argument("--undo", metavar="ID", help="take back one *Add audio* made before 3.0.21 (its id, as the "
                                                    "answer gave it)")


def add_audio(args):
    """The book's line-up (Kura-AB3; AUDIO-FILL, 3.0.21: the write is `add-sound`'s now) — `actions.line_up`: not lined
    up yet, its first part to mine (`line_up`: the job lines it up); lined up, `add-sound` gives its cards the
    narrator. Writes nothing in Anki. `--undo ID` still takes back an *Add audio* made before (its record's)."""
    loaded = settings()
    if args.undo:
        from app.connect import add_audio as adding
        return adding.act(loaded, language(args, loaded), undo_id=args.undo)
    from app.connect import actions
    return actions.line_up(language(args, loaded), os.path.abspath(args.book), loaded)


def add_sound_args(parser):
    add_language(parser)
    which = parser.add_mutually_exclusive_group()
    which.add_argument("--undo", metavar="ID", help="take back one *Add sound* (its id, as the answer gave it)")
    which.add_argument("--remove-ai", action="store_true", help="*Remove all AI audio*: the AI voice's clips off "
                                                                "your cards (a copy kept; its answer's id undoes it)")
    parser.add_argument("--confirm", action="store_true", help="do it; without it, only how many cards it would fill")


def add_sound(args):
    """*Add sound* (AUDIO-FILL, Settings › Anki & mining › *Card sound*'s press; `app/connect/card_sound.py`): real
    sound — the card's own line in its episode, its book's audiobook, the same sentence elsewhere in the library — into
    every soundless card at once; the AI voice only for cards due in the window while it is on. Without `--confirm`,
    the counts only (nothing written). `--undo ID` takes one run back; `--remove-ai` the AI voice's clips off. Only
    empty fields (or an untouched AI clip of Surasura's) are written; never while you review."""
    loaded = settings()
    from app.connect import card_sound
    return card_sound.act(loaded, language(args, loaded), confirm=args.confirm, undo_id=args.undo,
                          remove_ai=args.remove_ai)


def _owe_sync(loaded):
    """Cards deleted or back from the shelf change tomorrow's cards: the session's sync (P2.3), sent by Connect."""
    from app.connect import undo as undoing
    undoing.owe_sync(loaded)


def logs_args(parser):
    parser.add_argument("--path", action="store_true", help="print the logs folder (the default)")
    parser.add_argument("--save", metavar="ZIP", help="save Surasura's logs and Anki Miner's results of the last "
                                                      "7 days to one zip")


def logs(args):
    """Where Surasura's logs are (`--path`), or one zip of them (`--save`): never a key or a token (CLAUDE.md §6)."""
    from app.connect import status
    if args.save:
        names = status.save_logs(args.save)
        return {"saved": args.save, "files": len(names)}
    return {"path": status.logs_folder()}
