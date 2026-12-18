"""SPOILER-SAFE D2 (Q6, Sonic 2026-12-08: every lean taken; words PROVISIONAL): the once-only offer at switch-on.

When *Spoilers* (Settings › Sentences, `logic.spoilers`) is turned from *Allowed* to *Next episode only* or *None*,
Connect's next look works out once which cards it made are still waiting in Anki never studied with a sentence from
something you haven't watched (the card's line's item outside `sentences.spoiler_items`), and how many of them a line
from what you've watched can replace (`swap.choose_line`: the one picker, which obeys the setting). *Needs you* asks
once (`services.needs.SPOILER_OFFER`): *Swap N sentences* (`accept`: one full Swap ask each, `swap.make_card` — in place
by Swap's own setting, its own Undo) or *Leave them* (`decline`). Studied cards are never in it; a card with no such
line yet stays as it is. Back at *Allowed* the answer is forgotten: switched on again, it is worked out afresh.

The record is one ledger meta row a language (`spoiler_offer:<lang>`, JSON; no schema change: an older Surasura never
reads it). `check` runs in Connect's look beside Swap's (`runner._swap_look`): one read of the ledger's made cards, one
store read of their lines (`made_lines`), AnkiConnect's two reads for the cards outside (`find_cards` / `cards_info`),
one pick per card left (only once a switch-on). Anki closed or a read failing: nothing recorded, the next look tries.
"""
import json
import logging
from datetime import datetime, timezone

log = logging.getLogger(__name__)

PENDING, ACCEPTED, DECLINED, EMPTY = "pending", "accepted", "declined", "empty"
KEY = "spoiler_offer:{}"
CHUNK = 500                     # notes a store read or a `nid:` search names at once


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _load(conn, language, strict=False):
    """The record, or None (none, or a value not ours). A read that fails: None — or, `strict` (Connect's look, which
    writes after it), raised, so a transient failure never reads as "never asked" and re-offers an answered one."""
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (KEY.format(language),)).fetchone()
    except Exception:           # (a ledger without the table: no offer)
        if strict:
            raise
        return None
    try:
        got = json.loads(row[0]) if row else None
    except (TypeError, ValueError):
        return None
    return got if isinstance(got, dict) else None


def _save(ledger, language, state):
    with ledger.transaction():
        ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                            (KEY.format(language), json.dumps(state, ensure_ascii=False)))


def _forget(ledger, language):
    with ledger.transaction():
        ledger.conn.execute("DELETE FROM meta WHERE key = ?", (KEY.format(language),))


def _made(conn, language):
    """{note id: (word, reading, sentence, the job's item)} — every card Connect made in `language` (its newest
    outcome a note), never one a made swap has replaced since (its sentence is a swap's choice)."""
    out = {}
    for note, word, reading, sentence, item in conn.execute(
            "SELECT o.note_id, o.word, o.reading, o.sentence, j.item_id FROM outcomes o JOIN jobs j ON j.id = o.job_id "
            "WHERE j.language = ? AND o.outcome = 'made' AND o.note_id IS NOT NULL ORDER BY o.job_id", (language,)):
        out[int(note)] = (word, reading or "", sentence, item)
    if out and conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'").fetchone():
        for (note,) in conn.execute("SELECT old_note FROM swaps WHERE language = ? AND old_note IS NOT NULL AND "
                                    "state = 'made'", (language,)):
            out.pop(int(note), None)
    return out


def _line_items(language, notes, store=None):
    """{note id: the item its line was cut from} (the store's `made_lines`; a note it doesn't hold: absent), or None
    when the store can't be read now (the caller records nothing: a card's line may be another episode's)."""
    from app.connect import library
    own = store is None
    try:
        store = store if store is not None else library.open_store(language)
    except Exception:
        log.info("Spoilers: the store wasn't read for the cards' lines (%s)", language, exc_info=True)
        return None
    if store is None:
        return {}
    try:
        if not store._has_table("made_lines"):
            return {}
        out, ids = {}, sorted(notes)
        with store._reading():
            for at in range(0, len(ids), CHUNK):
                chunk = ids[at:at + CHUNK]
                out.update(store.conn.execute(f"SELECT note_id, item_id FROM made_lines WHERE note_id IN "
                                              f"({','.join('?' * len(chunk))})", chunk).fetchall())
        return out
    finally:
        if own:
            store.close()


def _never_studied(url, notes, studied=None):
    """{note id: card id} of `notes`' cards never reviewed (`reps` 0); raises AnkiError when Anki can't be read.
    `studied` (a set): filled with the notes a card of which was reviewed (a note in neither is gone from Anki)."""
    from app import anki_connect
    ids = sorted(notes)
    cards = []
    for at in range(0, len(ids), CHUNK):
        cards += anki_connect.find_cards(url, "nid:" + ",".join(str(n) for n in ids[at:at + CHUNK]))
    seen, out = set(), {}
    for c in anki_connect.cards_info(url, cards):
        if not isinstance(c, dict) or c.get("note") is None:
            continue
        note = int(c["note"])
        if c.get("reps"):
            seen.add(note)                      # a note any card of which you studied is never touched
        else:
            out.setdefault(note, c.get("cardId"))
    if studied is not None:
        studied.update(seen)
    return {n: c for n, c in out.items() if n not in seen}


def check(ledger, language, settings, url, store=None):
    """Connect's look: at *Allowed* the answer is forgotten; switched on with nothing recorded, the offer is worked
    out once (`PENDING` with its cards, or `EMPTY`). Never raises; a read that fails records nothing."""
    from app.connect import sentences, swap
    try:
        mode = sentences.spoilers_of(settings)
        state = _load(ledger.conn, language, strict=True)
        if mode == sentences.ALLOWED:
            if state is not None:
                _forget(ledger, language)
            return
        if state is not None:
            return                              # asked once a switch-on
        made = _made(ledger.conn, language)
        let_in = sentences.spoiler_items(language, sentences.ai_voice(settings, language), mode) if made else None
        lines = _line_items(language, made, store) if made else {}
        if lines is None:
            return                              # the store not read: the next look tries
        outside = {n: v for n, v in made.items() if lines.get(n, v[3]) not in (let_in or ())}
        fresh = _never_studied(url, outside) if outside and url else {}
        if outside and not url:
            return                              # no Anki to ask: the next look with one
        cards, none = [], 0
        used = ledger.used_lines(language) if fresh else None     # (ONE-LINE: read once for every word asked)
        for note, card in sorted(fresh.items()):
            word, reading, sentence, _item = outside[note]
            if swap.choose_line(language, word, avoid=[sentence] if sentence else (), reading=reading,
                                used=used) is None:
                none += 1
                continue
            cards.append({"note": note, "card": card, "word": word, "reading": reading})
        _save(ledger, language, {"state": PENDING if cards else EMPTY, "mode": mode, "at": _now(), "cards": cards,
                                 "none": none})
    except Exception:
        log.info("Connect: the spoilers offer wasn't worked out this look (%s)", language, exc_info=True)


def offer(language, conn=None):
    """The offer still to answer -> {"cards": n, "none": k, "id": its cards' key}, or None. Read-only (`conn`: a
    read-only connection to the ledger; None: one of its own)."""
    own = conn is None
    if own:
        try:
            conn = _read_only()
        except Exception:
            return None
        if conn is None:
            return None
    try:
        got = _load(conn, language) or {}
    finally:
        if own:
            conn.close()
    cards = [c for c in got.get("cards") or () if isinstance(c, dict) and not c.get("asked")]
    if got.get("state") != PENDING or not cards:
        return None
    return {"cards": len(cards), "none": int(got.get("none") or 0),
            "id": ",".join(str(c.get("note")) for c in cards)}


def _read_only():
    import os
    import pathlib
    import sqlite3
    from app.connect import ledger as book
    path = book.path()
    if not os.path.exists(path):
        return None
    return sqlite3.connect(pathlib.Path(os.path.abspath(path)).as_uri() + "?mode=ro", uri=True, timeout=2.0)


def accept(language, ledger=None, url=None, studied=None):
    """*Swap N sentences*: one Swap ask a card offered (`swap.make_card`, the old card named: the full Swap, in place
    by its own setting), Connect woken once -> how many were asked (0: nothing pending). Anki is asked again first
    (CONNECT-SWEEP 1; `url` None: Settings' address): a card studied since the offer is never swapped (`studied`, a
    list: filled with its word, for the press's words), nor one gone from Anki; Anki closed raises AnkiError with
    nothing asked (the offer stays on *Needs you*)."""
    from app.connect import ledger as book, swap
    own = ledger is None
    ledger = ledger or book.Ledger()
    try:
        state = _load(ledger.conn, language) or {}
        if state.get("state") != PENDING:
            return 0
        todo = [c for c in state.get("cards") or () if isinstance(c, dict) and c.get("word") and not c.get("asked")
                and c.get("note") is not None]
        if url is None:
            from app import anki_connect, settings_manager
            url = anki_connect.address(settings_manager.load_settings())
        was = set()             # the notes studied since the offer
        now = _never_studied(url, {int(c["note"]) for c in todo}, was) if todo else {}
        asked = 0
        try:                    # each card asked once: one that fails leaves the rest pending, never asks one twice
            for c in state.get("cards") or ():
                if not isinstance(c, dict) or not c.get("word") or c.get("asked"):
                    continue
                if c.get("note") is not None and int(c["note"]) not in now:
                    c["studied" if int(c["note"]) in was else "gone"] = True    # left as it is, never asked
                    if int(c["note"]) in was and studied is not None:
                        studied.append(c["word"])
                    continue
                got = swap.make_card(language, c["word"], c.get("reading") or None, old_note=c.get("note"),
                                     old_card=c.get("card"), by=swap.BY_SWAP, ledger=ledger, wake=False)
                c["asked"] = True
                asked += int(got.get("state") == swap.ASKED)
            state.update(state=ACCEPTED, answered=_now())
        finally:
            _save(ledger, language, state)
    finally:
        if own:
            ledger.close()
    if asked:
        try:
            from app.connect import kick
            kick.wake()
        except Exception:
            log.info("Spoilers: Connect wasn't woken (it reads the asks at its next look)", exc_info=True)
    return asked


def decline(language, ledger=None):
    """*Leave them*: the offer answered; never asked again while *Spoilers* stays on."""
    from app.connect import ledger as book
    own = ledger is None
    ledger = ledger or book.Ledger()
    try:
        state = _load(ledger.conn, language) or {}
        if state.get("state") == PENDING:
            state.update(state=DECLINED, answered=_now())
            _save(ledger, language, state)
    finally:
        if own:
            ledger.close()
