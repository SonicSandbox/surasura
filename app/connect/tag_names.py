# SPDX-License-Identifier: GPL-3.0-or-later
"""TAGS-118: the one-time rename of a card's Surasura source tags (OPEN-FOR-SONIC 118, Sonic 2026-11-28; the names
PROVISIONAL, `runfile.FIRST_MET_PREFIX` …).

Before, a card carried `Surasura::from::<show>` (where it was first made), `surasura::learned::<show>::sXXeYY` (the
same, with its episode, put on at its first in-place swap) and Junban's `Surasura::for::<show>`; a swapped card's
`from` read as where its sentence is from, and *learned* puzzled. Cards made since carry `first-met` + `sentence`
(`runfile.card_tags`) and Junban's `up-next`. This rename brings every card made before over, once:

- **first-met:** the episode the ledger says the note was first made from (`library.source`: show + place), else the
  old `learned` tag's show and episode, else the old `from` tag's show — never over a first-met the note has;
- **sentence:** the episode of the note's last in-place swap standing, else its first-met episode for a card never
  swapped in place; none when that can't be told (a `learned` tag and no ledger row): no tag, never a wrong one;
- **up-next:** each old `for` label under its new name (Junban's next re-order moves it, as before);
- the old `from`, `learned` and `for` tags off.

Run once per ledger by Connect's run (`Steps.rename_tags`), before its first look, under Anki's write lock and never
while you review; the plan is recorded in the ledger's `meta` (`RECORD_KEY`) before Anki is touched, the new tags go
on before the old come off, so a kill midway leaves both and the next run finishes it (each write is Anki's
idempotent `addTags` / `removeTags`). `undo` puts every tag back as it was (the record's adds off, its removes on).

Cost: one `findNotes`, `notesInfo` in chunks, two ledger queries, one store read per distinct item (k ≪ N notes), then
one `addTags` / `removeTags` per distinct set of notes in chunks — never a request per note.
"""
import json
import logging
import os
import sqlite3
import time
import unicodedata

from app.connect import runfile, sentence_audio

log = logging.getLogger("surasura-cli")

RECORD_KEY = "tag_names"
STATE_KEY = "tag_names_state"              # the record's state alone: `done` reads it, never the plan
WRITING, DONE, UNDONE = "writing", "done", "undone"
VERB = "Surasura's tag names"
CHUNK = 500
OLD = (runfile.FROM_PREFIX, runfile.LEARNED_PREFIX, runfile.FOR_PREFIX)
QUERY = " OR ".join(f'"tag:{p}*"' for p in OLD)


class AnkiTags(sentence_audio.AnkiConnectNotes):
    """The rename's Anki: the one field writer's adapter (the writer lock, the review check, reads, tags) and a search."""

    def find(self, query):
        from app import anki_connect
        return anki_connect.find_notes(self.url, query)


def _fold(tag):
    return unicodedata.normalize("NFC", str(tag)).casefold()


_FOLDED = {p: _fold(p) for p in OLD + (runfile.FIRST_MET_PREFIX, runfile.SENTENCE_PREFIX)}   # folded once


def _rest(tag, prefix):
    return str(tag)[len(prefix):]


def plan(notes, firsts, sentences):
    """`{"add": {tag: [note ids]}, "remove": {tag: [note ids]}}` — pure. `notes` {note id: [tags]}; `firsts` {note id:
    (show, place)} the item its first card was made from; `sentences` {note id: (show, place)} its last in-place swap's.
    Only a tag the note hasn't is added; only an old tag it has is removed."""
    add, remove = {}, {}
    for note, tags in sorted(notes.items()):
        pairs = [(str(t), _fold(t)) for t in tags or ()]            # each tag folded once
        held = {f for _t, f in pairs}
        old = {p: [t for t, f in pairs if f.startswith(_FOLDED[p])] for p in OLD}
        if not any(old.values()):
            continue
        met = next((t for t, f in pairs if f.startswith(_FOLDED[runfile.FIRST_MET_PREFIX])), None)
        first = None
        if met is None:
            if firsts.get(note):
                first = runfile.source_tag(runfile.FIRST_MET_PREFIX, *firsts[note]) or None
            if first is None and old[runfile.LEARNED_PREFIX]:
                first = runfile.FIRST_MET_PREFIX + _rest(old[runfile.LEARNED_PREFIX][0], runfile.LEARNED_PREFIX)
            if first is None and old[runfile.FROM_PREFIX]:
                first = runfile.FIRST_MET_PREFIX + _rest(old[runfile.FROM_PREFIX][0], runfile.FROM_PREFIX)
        wanted = [first] if first else []
        if not any(f.startswith(_FOLDED[runfile.SENTENCE_PREFIX]) for _t, f in pairs):
            if sentences.get(note):
                wanted.append(runfile.source_tag(runfile.SENTENCE_PREFIX, *sentences[note]))
            elif not old[runfile.LEARNED_PREFIX]:           # never swapped in place: its sentence is its first's
                if first or met:
                    wanted.append(runfile.SENTENCE_PREFIX + _rest(first or met, runfile.FIRST_MET_PREFIX))
        wanted += [runfile.UP_NEXT_PREFIX + _rest(t, runfile.FOR_PREFIX) for t in old[runfile.FOR_PREFIX]]
        for tag in wanted:
            if tag and _fold(tag) not in held:
                held.add(_fold(tag))
                add.setdefault(tag, []).append(note)
        for tag in (t for p in OLD for t in old[p]):
            remove.setdefault(tag, []).append(note)
    return {"add": add, "remove": remove}


def sources(ledger, note_ids, open_store):
    """({note id: (show, place)} first made from, {note id: (show, place)} last in-place swap's) for `note_ids`, read
    from the ledger (two queries) and each language's store (one read per distinct item); a note the ledger or the
    store can't place is left out (its old tags speak for it). A store that is busy or can't be read raises (`run`
    records nothing then: the next run plans again), so a passing busy store never costs a card its episode."""
    wanted = set(note_ids)
    first_item, last_item = {}, {}
    for note, item, lang in ledger.conn.execute(
            "SELECT o.note_id, j.item_id, j.language FROM outcomes o JOIN jobs j ON j.id = o.job_id "
            "WHERE o.outcome = 'made' AND o.note_id IS NOT NULL ORDER BY o.job_id, o.rowid"):
        if note in wanted and note not in first_item and item is not None:
            first_item[note] = (lang, int(item))
    if ledger.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'swaps'").fetchone():
        from app.connect import swap
        for note, item, lang in ledger.conn.execute(
                "SELECT s.old_note, COALESCE(j.item_id, s.item_id), s.language FROM swaps s LEFT JOIN jobs j "
                "ON j.id = s.job_id WHERE s.kind = ? AND s.state = ? AND s.old_note IS NOT NULL ORDER BY s.id",
                (swap.IN_PLACE, swap.MADE)):
            if note in wanted and item is not None:
                last_item[note] = (lang, int(item))
    found = {}
    by_lang = {}
    for lang, item in set(first_item.values()) | set(last_item.values()):
        by_lang.setdefault(lang, set()).add(item)
    from app.connect import library
    for lang, items in sorted(by_lang.items()):
        store = open_store(lang)            # busy or unreadable: raises, nothing recorded, the next run plans again
        if store is None:                   # no library for that language: its cards' old tags speak for them
            continue
        with store:
            for item in sorted(items):
                found[(lang, item)] = library.source(store, item)
    firsts = {n: found[k] for n, k in first_item.items() if found.get(k)}
    lasts = {n: found[k] for n, k in last_item.items() if found.get(k)}
    return firsts, lasts


def record(ledger):
    row = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (RECORD_KEY,)).fetchone()
    try:
        return json.loads(row[0]) if row else None
    except ValueError:
        return None


def done(ledger):
    """Has the rename run to its end (or been undone)? One read of a small row (`STATE_KEY`; the record itself holds
    every note id): a run asks it before touching Anki."""
    row = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (STATE_KEY,)).fetchone()
    state = row[0] if row else (record(ledger) or {}).get("state")
    return state in (DONE, UNDONE)


def _write(ledger, rec):
    ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                        (RECORD_KEY, json.dumps(rec, ensure_ascii=False)))
    ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (STATE_KEY, rec.get("state")))


def _apply(anki, changes, on):
    """One `addTags` / `removeTags` per set of notes, in chunks: the tags that go on (or off) the same notes — a card's
    first-met and sentence tags of one episode — share a request (Anki's tags are space-separated)."""
    together = {}
    for tag, notes in sorted(changes.items()):
        together.setdefault(tuple(notes), []).append(tag)
    for notes, tags in sorted(together.items(), key=lambda g: g[1]):
        for i in range(0, len(notes), CHUNK):
            anki.tag(list(notes[i:i + CHUNK]), " ".join(tags), on=on)


def _still_wanted(anki, rec):
    """A resumed plan (state `writing`) -> the same, less each planned sentence tag on a note that has had another put
    on since (an in-place swap between the kill and this run: its tag names where the sentence is from now). One
    `notesInfo` of those notes, in chunks; only on a resume."""
    sentence = _FOLDED[runfile.SENTENCE_PREFIX]
    planned = {t: ids for t, ids in (rec.get("add") or {}).items() if _fold(t).startswith(sentence)}
    if not planned:
        return rec
    ids = sorted({n for notes in planned.values() for n in notes})
    now = {}
    for i in range(0, len(ids), CHUNK):
        for n in anki.notes(ids[i:i + CHUNK]) or ():
            if isinstance(n, dict) and n.get("noteId"):
                now[int(n["noteId"])] = {f for f in map(_fold, n.get("tags") or ()) if f.startswith(sentence)}
    add = dict(rec["add"])
    for tag, notes in planned.items():
        keep = [n for n in notes if not (now.get(int(n), set()) - {_fold(tag)})]
        if keep:
            add[tag] = keep
        else:
            del add[tag]
    return dict(rec, add=add)


def run(anki, ledger, open_store):
    """The rename, once (see the module) -> the record's counts {"notes", "added", "removed"}, or None when there was
    nothing to do now (done or undone before; you're reviewing — tried at the next run). Raises the writer's Busy and
    AnkiConnect's errors (the caller tries again at its next run)."""
    if done(ledger):
        return None
    if anki.reviewing():
        return None
    with anki.writer(VERB):
        if anki.reviewing():
            return None
        rec = record(ledger)
        if rec is None:
            ids = anki.find(QUERY)
            notes = {int(n["noteId"]): n.get("tags") or [] for n in anki.notes(ids) or ()
                     if isinstance(n, dict) and n.get("noteId")}
            firsts, lasts = sources(ledger, notes, open_store)
            planned = plan(notes, firsts, lasts)
            rec = dict(planned, state=WRITING, at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                       notes=len(notes))
            _write(ledger, rec)                     # before Anki: a kill after is finished by the next run
        elif rec.get("state") != WRITING:
            return None
        else:                                       # resumed after a kill: what changed since is the card's own
            rec = _still_wanted(anki, rec)
            _write(ledger, rec)
        _apply(anki, rec.get("add") or {}, True)    # the new names on first: a kill midway leaves both, never none
        _apply(anki, rec.get("remove") or {}, False)
        rec = dict(rec, state=DONE)
        _write(ledger, rec)
    return {"notes": rec.get("notes", 0), "added": sum(len(v) for v in (rec.get("add") or {}).values()),
            "removed": sum(len(v) for v in (rec.get("remove") or {}).values())}


def undo(anki, ledger):
    """The rename's Undo: its new tags off and its old tags back on the notes it changed -> True, or False when there is
    nothing to undo (never run, or undone already). Raises as `run`."""
    if anki.reviewing():
        return False
    with anki.writer(VERB + " (undo)"):
        rec = record(ledger)
        if rec is None or rec.get("state") not in (WRITING, DONE):
            return False
        _apply(anki, rec.get("remove") or {}, True)     # the old names back first: never a card with none
        _apply(anki, rec.get("add") or {}, False)
        _write(ledger, dict(rec, state=UNDONE))
    return True


NOTHING = "Surasura hasn't renamed your cards' tags: there's nothing to undo."
UNDONE_ALREADY = "The tag rename was undone already: your cards keep their older tag names."


def _changed(rec):
    return len({n for side in ("add", "remove") for ids in (rec.get(side) or {}).values() for n in ids})


def act(settings, confirm=False, sync=None):
    """`surasura-cli undo --tag-names` (the lead, 2026-12-01: Connect's own door, as `undo.act`) -> the answer: the
    preview off → {"skipped"}; without `confirm` the plan from the ledger's record alone (Anki not asked) —
    {"tag_names": True, "state", "cards", "say", "confirm": False}; with it `undo` and Anki's sync owed after
    (`sync(settings)`, default `undo.owe_sync`) — the same + {"undone": bool}. Raises `CliError` as `undo.act`."""
    from app.cli.contract import CliError
    from app.connect import undo as undoing
    if not (settings or {}).get("connect_enabled"):
        return {"skipped": undoing.PREVIEW_OFF}
    from app.connect.ledger import Ledger, TooNew, path
    if not os.path.exists(path()):                      # Ledger() would make one
        raise CliError("bad-data", undoing.NO_LEDGER)
    try:
        with Ledger() as ledger:
            rec = record(ledger) or {}
            state = rec.get("state")
            n = _changed(rec)
            say = (NOTHING if state not in (WRITING, DONE, UNDONE) else UNDONE_ALREADY if state == UNDONE else
                   f"Undo puts the older tag names back on {undoing.cards(n)} and takes the new ones off.")
            out = {"tag_names": True, "state": state, "cards": n, "say": say, "confirm": bool(confirm)}
            if not confirm or state not in (WRITING, DONE):
                return dict(out, undone=False) if confirm else out
            if os.environ.get("SURASURA_NO_ANKI_SYNC"):     # the test suites, a developer's run: Anki is never reached
                return {"skipped": undoing.NO_ANKI}
            from app import anki_connect, locks
            from app.cli import contract
            anki = AnkiTags(anki_connect.address(settings))
            try:
                if anki.reviewing():
                    raise CliError("anki-busy", undoing.REVIEWING)
                undone = undo(anki, ledger)
            except locks.Busy as e:
                raise contract.busy_error("anki-writer", e.holder, undoing.WRITER_BUSY) from None
            except anki_connect.AnkiError as e:
                raise CliError("anki-closed", f"Anki isn't open (or stopped answering): {e}") from None
            if undone:
                (sync or undoing.owe_sync)(settings)
                say = f"The older tag names are back on {undoing.cards(n)}."
            return dict(out, undone=undone, say=say if undone else UNDONE_ALREADY)
    except TooNew as e:
        raise CliError("needs-you", str(e), ask="Update Surasura") from None
    except (sqlite3.Error, OSError) as e:               # the ledger locked, a disk refusing a write
        raise CliError("failed", undoing.RECORDS + (str(e).splitlines() or [type(e).__name__])[0][:160]) from None
