"""Sentence audio put on cards that have none — ONE field-writing path (Kura-AB3, 2026-11-11; shared on purpose with
Iro-AA's AI sentence audio): `fill`, and its one `undo`. *Add audio to these cards* (a book's text-only cards, once its
audiobook is lined up: spec `tracks/pipeline/work/AB3/add-audio-spec.md`) calls it with Anki Miner's clips; the AI audio
calls it with its own. Neither ever writes the field another way. **Any field, a text** (Piyo-TR, 2026-11-12): `texts`
in place of `clips` writes a text as given — Piyo's translations into the field the card's 翻訳 toggle shows
(`app/card_translations.py`) — by the same contract, and `field` may name each note's own field ({note id: field}: one
batch across note types is still one call and one Undo). One writer for every field Surasura fills on a card.

**The contract** — `fill(anki, ledger, clips, field=FIELD, tag=TAG, by=..., texts=None, verb=VERB)`:
- **In:** `clips` {note id: an audio file on this computer} (who made the clip is the caller's business) — or `texts`
  {note id: the field's new value, as written}, never both; `field`: the note field the card layout plays as its
  sentence's audio (`SentenceAudio`, `Anki_Card_Layout_Spec.md` row 4R — the caller's field mapping may name another),
  or {note id: field}; `tag`: put on every note filled (which path filled it); `by`: who asked, kept in the record.
- **Only an empty field is filled:** each note read again under Anki's write lock just before it is written; a note
  gone, one whose type has no such field, or one whose field holds anything (sound, text, a space) is skipped with its
  why — never overwritten; and once more right before its group is written (`CHUNK`), its clips stored: a field saved
  in Anki meanwhile is skipped the same way. Nothing else of a note is written: one `updateNoteFields` naming that
  field alone, then `addTags` with `tag`. **Counted once read back** (one question for the whole call): a note Anki didn't change (open
  in its editor) is skipped, `NOT_APPLIED`, never tagged or put on record; an Undo counts the same way.
- **The clip** is stored once by its bytes (`surasura-sa-<sha1>.<ext>`; `deleteExisting` false: a file of the
  learner's is never replaced; the same clip for two notes is one file).
- **One Undo record a call**, written to the ledger's meta BEFORE Anki is (`RECORD` + its id → {at, field, tag, by,
  notes {id: what was written}, media [names], state}); `undo(anki, ledger, id)` empties the field only where it still
  holds exactly what was written (an edit of yours since keeps it), takes the tag off those notes, then deletes each
  clip no note names any more. A call killed mid-way leaves its record `writing`: its Undo works the same.
- **Never while you review** in Anki (`Reviewing`); every write holds `anki_connect.writer` (the one writer).
- **Out:** {"id", "filled": [note ids], "skipped": {note id: why}}. Anki's sync is owed by the caller (its session's
  rule, `anki_sync_rule`).

**Its one replace mode** (FS-1, the full Swap: a card's sentence side rewritten in place) — `replace(anki, ledger,
note_id, new, was, media=, keep_dir=, tag=, by=)`: the fields of `new` written over **only while each still holds
exactly its value in `was`** (what the caller read when it decided; anything else, a space too, refuses the whole note:
`CHANGED`; asked again once its media are stored, right before the write), the same lock, review checks and one record
before Anki (`mode` `replace`, the old values in `was`). The media `was` names and `new` doesn't are copied into `keep_dir` and read back by sha1 BEFORE the record, removed from
Anki after the write only when no note names them; `undo` then puts every old value back — only while every field
still holds what was written — stores a kept file again, takes `tag` off unless the note had it, and deletes each new
file no note names; once a kept copy is gone (the caller purges its folder 30 days on, the trash clock's rule) it is
refused, `TOO_OLD`, and nothing is written. A write Anki didn't keep (a note open in its editor) is read back: `NOT_APPLIED`, nothing undone
needed. Fill-only-empty stays every other caller's mode (Piyo's, the AI voice's).

**A swap's old text** (FRICTION-SETTINGS, Sonic's 54 a, 2026-12-18): `fill(..., marked=swap.MARK)` also takes a field
that starts with `marked` — the old line's text a swap kept behind （前の文） for the next fill to write again — as one
waiting to be filled (`texts` only: Piyo's translations). Its old value goes into the record (`prior`), and its Undo
puts it back instead of emptying the field.

Light: the standard library; Anki through the adapter handed in (`AnkiConnectNotes`; tests hand a fake).
"""
import base64
import calendar
import hashlib
import json
import os
import re
import time
import unicodedata
import uuid

FIELD = "SentenceAudio"
TAG = "surasura::audio-added"
RECORD = "sentence_audio:"            # ledger meta: `sentence_audio:<id>` -> the call's Undo record (JSON)
# AUDIO-FILL (3.0.21): a reader's fold of the records up to an id ({"upto": id, …}: Card sound's `ai_held` snapshot,
# so a look reads only the records after it). A record at or before `upto` written again (an Undo) drops the fold.
FOLD = "sentence_audio_fold"
FOLD_UPTO = "sentence_audio_fold_upto"  # (its `upto` alone, JSON: read at each write again without the snapshot)
VERB = "Adding sentence audio"
CHUNK = 50                            # notes written between two looks at whether you're reviewing
WRITING, DONE, UNDONE = "writing", "done", "undone"
GONE, NO_FIELD, HAS_AUDIO, NO_CLIP = ("not in Anki", "its note type has no {field} field",
                                      "it has sentence audio already", "its clip isn't on this computer")
HAS_TEXT, NO_TEXT = "its {field} has something in it already", "nothing to write"     # `texts` (Piyo-TR)
REPLACE = "replace"                   # a record's `mode` for `replace` (FS-1): the old values kept, put back by Undo
CHANGED, NOT_APPLIED = "changed since it was read", "Anki didn't take the change (is the card open in its editor?)"
TOO_OLD = "its kept clip and picture are gone (kept 30 days)"    # a `replace` record past its copies' purge (FS-1)
_MEDIA = (re.compile(r"\[sound:([^\]]+)\]"), re.compile(r"<img[^>]*?\bsrc=[\"']([^\"']+)[\"']", re.I))


class Reviewing(Exception):
    """You're reviewing in Anki: nothing written (press again when you're done)."""


class AnkiConnectNotes:
    """`fill`'s and `undo`'s Anki: AnkiConnect, loopback."""

    def __init__(self, url):
        self.url = url

    def reviewing(self):
        from app import anki_connect
        return anki_connect.reviewing(self.url)

    def writer(self, verb):
        from app import anki_connect
        return anki_connect.writer(verb, wait=10.0)

    def notes(self, ids):
        from app import anki_connect
        return anki_connect.notes_info(self.url, ids)

    def look(self, ids):
        """(`reviewing`, `notes`) in one question, for the moment right before a write. One Anki can't answer so (busy
        with its collection): asked apart, `reviewing` waiting it out."""
        from app import anki_connect
        got = [r.get("result") if isinstance(r, dict) and r.get("error") is None else None for r in anki_connect.multi(
            [{"action": "guiReviewActive"}, {"action": "notesInfo", "params": {"notes": [int(n) for n in ids]}}], self.url)]
        if len(got) != 2 or not isinstance(got[0], bool) or not isinstance(got[1], list):
            return self.reviewing(), self.notes(ids)
        return anki_connect.review_on(self.url, got[0]), got[1]

    def store(self, name, data):
        """-> the name Anki stored it under (its own, when a file of that name was there already)."""
        from app import anki_connect
        return anki_connect.invoke("storeMediaFile", self.url, filename=name, data=data, deleteExisting=False)

    def update(self, note_id, fields):
        from app import anki_connect
        anki_connect.invoke("updateNoteFields", self.url, note={"id": int(note_id), "fields": fields})

    def tag(self, ids, tag, on=True):
        from app import anki_connect
        anki_connect.invoke("addTags" if on else "removeTags", self.url, notes=[int(n) for n in ids], tags=tag)

    def users(self, name):
        from app.connect import media_names
        return media_names.AnkiConnectMedia(self.url).users(name)

    def delete_media(self, name):
        from app import anki_connect
        anki_connect.invoke("deleteMediaFile", self.url, filename=name)

    def read_media(self, name):
        """A media file's bytes, or None when Anki has no such file (`replace` keeps a copy of what it replaces)."""
        from app import anki_connect
        got = anki_connect.invoke("retrieveMediaFile", self.url, filename=name)
        return base64.b64decode(got) if isinstance(got, str) and got else None


def sound(name):
    return f"[sound:{name}]"


def clip_name(path):
    """The clip's name in Anki's media: by its bytes -> (name, its base64)."""
    with open(path, "rb") as f:
        data = f.read()
    ext = os.path.splitext(path)[1].lower() or ".mp3"
    return f"surasura-sa-{hashlib.sha1(data).hexdigest()[:16]}{ext}", base64.b64encode(data).decode("ascii")


def _why_not(note, field, full=HAS_AUDIO, marked=None):
    """Why `note` (a notesInfo entry, or None) isn't filled, or None when its `field` is there and empty — or, with
    `marked`, starts with it (a swap's kept old text)."""
    if not isinstance(note, dict) or not note.get("noteId"):
        return GONE
    fields = note.get("fields") or {}
    if field not in fields:
        return NO_FIELD.format(field=field)
    value = fields[field].get("value") if isinstance(fields[field], dict) else fields[field]
    value = str(value or "")
    return full.format(field=field) if value != "" and not (marked and value.startswith(marked)) else None


def _value_of(note, field):
    got = (note.get("fields") or {}).get(field) if isinstance(note, dict) else None
    return str((got.get("value") if isinstance(got, dict) else got) or "")


def _not_as(note, was):
    """Why a `replace` may not write `note` over (gone, a field missing, one that no longer holds its value in `was`), or
    None."""
    if note is None:
        return GONE
    for field, value in was.items():
        if field not in (note.get("fields") or {}):
            return NO_FIELD.format(field=field)
        if _value_of(note, field) != str(value or ""):
            return CHANGED
    return None


def _field_of(field, n):
    """The field note `n` is written in: `field` itself, or its entry when `field` is {note id: field}."""
    return field.get(n) if isinstance(field, dict) else field


def _holds(note, values):
    """Does the note hold every one of `values` {field: value}? As Anki keeps a text: composed (NFC)."""
    return all(unicodedata.normalize("NFC", _value_of(note, f)) == unicodedata.normalize("NFC", str(v))
               for f, v in values.items())


def _look(anki, ids):
    """The notes `ids` once more, right before they are written -> {note id: note}. Raises Reviewing when you started
    reviewing meanwhile. What is saved in Anki between this and the write can still be written over: nothing closes that."""
    active, notes = anki.look(ids) if hasattr(anki, "look") else (anki.reviewing(), anki.notes(ids))
    if active:
        raise Reviewing()
    return _by_id(notes)


def _held(anki, want):
    """What a write is counted by: the notes of `want` {note id: {field: value}} that hold it, read again after the
    writes in one question for all of them. One open in Anki's editor may not have taken it."""
    now = _by_id(anki.notes(sorted(want))) if want else {}
    return {n for n, values in want.items() if n in now and _holds(now[n], values)}


def _unused(anki, names):
    """Each media file of `names` no note names, deleted -> those."""
    gone = [name for name in names if not anki.users(name)]
    for name in gone:
        anki.delete_media(name)
    return gone


def _only(rec, notes):
    """A `fill`'s record naming `notes` alone."""
    keep = {str(n) for n in notes}
    return dict(rec, **{k: {n: v for n, v in rec[k].items() if n in keep} for k in ("notes", "fields", "prior") if k in rec})


def _utc_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _by_id(notes):
    return {int(n["noteId"]): n for n in notes or () if isinstance(n, dict) and n.get("noteId")}


def new_id(ledger, prefix=RECORD):
    """A new id under the ledger meta's `prefix`, `<ns>-<8 hex>`, its ns past the newest one's there (one read, by the
    key's index; a call's record takes it under the write lock, so no other call writes between). They are read in id
    order (Card sound's `ai_held` and `last_run`, `pending`): two in one step of the clock (Windows': up to ~16 ms), or after
    it stepped back, got one ns and their random tails ordered them — a real clip written after an AI one read as
    written before it (FLAKES-1127)."""
    ns = time.time_ns()
    row = ledger.conn.execute("SELECT key FROM meta WHERE key > ? AND key < ? ORDER BY key DESC LIMIT 1",
                              (prefix, prefix[:-1] + chr(ord(prefix[-1]) + 1))).fetchone()
    try:
        ns = max(ns, int(row[0][len(prefix):].split("-")[0]) + 1) if row else ns
    except ValueError:
        pass                                               # (an id not of this shape: the clock's alone)
    return f"{ns}-{uuid.uuid4().hex[:8]}"


def _write_record(ledger, rid, record, new=False):
    """A call's record: its first write a plain INSERT (an id met twice raises, never overwrites an Undo: r2 N2). An
    older record written again (an Undo) inside the fold drops it (FOLD: the next look reads every record again)."""
    ledger.conn.execute(("INSERT" if new else "INSERT OR REPLACE") + " INTO meta (key, value) VALUES (?, ?)",
                        (RECORD + rid, json.dumps(record, ensure_ascii=False)))
    if not new:
        row = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (FOLD_UPTO,)).fetchone()
        try:
            upto = str(json.loads(row[0]) or "") if row else ""
        except (TypeError, ValueError):
            upto = "~"                                     # (a fold that can't be read: dropped too)
        if upto and str(rid) <= upto:
            ledger.conn.execute("DELETE FROM meta WHERE key IN (?, ?)", (FOLD, FOLD_UPTO))


def pending(ledger):
    """The ids of the calls a failure or a kill left `writing` (their Undo works as any: r2 S4), oldest first."""
    out = []
    for key, value in ledger.conn.execute("SELECT key, value FROM meta WHERE key LIKE ? ORDER BY key",
                                          (RECORD + "%",)):
        try:
            if json.loads(value).get("state") == WRITING:
                out.append(key[len(RECORD):])
        except (TypeError, ValueError, AttributeError):
            continue
    return out


def record(ledger, rid):
    """A call's Undo record, or None."""
    row = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (RECORD + str(rid),)).fetchone()
    try:
        got = json.loads(row[0]) if row else None
    except (TypeError, ValueError):
        return None
    return got if isinstance(got, dict) else None


def fill(anki, ledger, clips, field=FIELD, tag=TAG, by="connect", texts=None, verb=VERB, marked=None):
    """The contract above -> {"id" (None when nothing was written), "filled", "skipped"}. Raises Reviewing, the
    writer's Busy, AnkiConnect's errors (a record already written is undone as any). `texts` in place of `clips`: each
    note's field gets its text as given, no media; `verb`: what the write lock says is writing; `marked`: a field
    starting with it is filled too, its old value kept for the Undo (a swap's old text, `texts` only)."""
    if clips and texts:
        raise ValueError("fill writes clips or texts, never both in one call")
    if marked and not texts:
        raise ValueError("only a text is written over a swap's kept old text")
    if isinstance(field, dict):
        field = {int(n): f for n, f in field.items()}
    if texts:
        texts = {int(n): v for n, v in texts.items()}
        skipped = {n: NO_TEXT for n, v in texts.items() if not (isinstance(v, str) and v.strip())}
        ready, full = {n: v for n, v in texts.items() if n not in skipped}, HAS_TEXT
    else:
        clips = {int(n): p for n, p in (clips or {}).items()}
        skipped = {n: NO_CLIP for n, p in clips.items() if not (isinstance(p, str) and os.path.isfile(p))}
        ready, full = {n: p for n, p in clips.items() if n not in skipped}, HAS_AUDIO
    if not ready:
        return {"id": None, "filled": [], "skipped": skipped}
    if anki.reviewing():
        raise Reviewing()
    with anki.writer(verb):
        if anki.reviewing():
            raise Reviewing()
        info = _by_id(anki.notes(sorted(ready)))              # read again under the lock: only an empty field
        todo = {}
        for n, p in sorted(ready.items()):
            why = _why_not(info.get(n), _field_of(field, n), full, marked)
            if why:
                skipped[n] = why
            else:
                todo[n] = p
        if not todo:
            return {"id": None, "filled": [], "skipped": skipped}
        named = {} if texts else {n: clip_name(p) for n, p in todo.items()}
        rid = new_id(ledger)
        rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "field": _field_of(field, min(todo)),
               "tag": tag, "by": by, "notes": {str(n): todo[n] if texts else sound(named[n][0]) for n in todo},
               "media": sorted({v[0] for v in named.values()}), "state": WRITING}
        if isinstance(field, dict):                           # each note's own field, for its Undo
            rec["fields"] = {str(n): field[n] for n in todo}
        prior = {str(n): v for n in todo for v in (_value_of(info.get(n), _field_of(field, n)),) if v}
        if prior:                                             # a swap's kept old text: its Undo puts it back
            rec["prior"] = prior
        _write_record(ledger, rid, rec, new=True)             # before Anki: a kill after a write is undone as any
        try:
            stored, order = {}, sorted(todo)
            for k in range(0, len(order), CHUNK):
                part = order[k:k + CHUNK]
                if k and not texts and anki.reviewing():
                    raise Reviewing()                         # you started reviewing meanwhile: the rest wait
                for n in () if texts else part:
                    name, data = named[n]
                    if name not in stored:
                        got = anki.store(name, data)
                        stored[name] = got if isinstance(got, str) and got else name    # Anki's name for it (r2 N1)
                    value = sound(stored[name])
                    if value != rec["notes"][str(n)]:         # recorded before it is written, as the rest
                        rec = dict(rec, notes=dict(rec["notes"], **{str(n): value}),
                                   media=sorted(set(rec["media"]) | {stored[name]}))
                        _write_record(ledger, rid, rec)
                if k or not texts:                            # (the first texts: read just now)
                    now = _look(anki, part)
                    since = {n: why for n in part for why in (_why_not(now.get(n), _field_of(field, n), full, marked) or (
                        CHANGED if _value_of(now[n], _field_of(field, n)) != prior.get(str(n), "") else None),) if why}
                    skipped.update(since)                     # saved in Anki meanwhile: theirs (off the record below)
                    todo = {n: v for n, v in todo.items() if n not in since}
                for n in part:
                    if n in todo:
                        anki.update(n, {_field_of(field, n): rec["notes"][str(n)]})
            held = _held(anki, {n: {_field_of(field, n): rec["notes"][str(n)]} for n in todo})
            if held:
                anki.tag(sorted(held), tag)
            if len(held) < len(order):                        # a note Anki didn't change: never counted, tagged, undone
                skipped.update({n: NOT_APPLIED for n in todo if n not in held})
                rec = _only(rec, held)
                played = {m for v in rec["notes"].values() for m in media_in(v)}
                _unused(anki, [m for m in rec["media"] if m not in played])
                rec["media"] = [m for m in rec["media"] if m in played]
        except BaseException as e:
            e.sentence_audio_id = rid                         # the caller's way to its Undo (`pending` too: r2 S4)
            raise
        _write_record(ledger, rid, dict(rec, state=DONE) if held else dict(rec, state=UNDONE, not_applied=True))
    return {"id": rid if held else None, "filled": sorted(held), "skipped": skipped}


def media_in(value):
    """The media file names a field's value plays or shows (`[sound:…]`, `<img src=…>`), in order, each once."""
    out = []
    for pattern in _MEDIA:
        out += [m for m in pattern.findall(str(value or "")) if m not in out]
    return out


def _keep(anki, names, keep_dir):
    """Each media file of `names` Anki has, copied into `keep_dir` and read back -> {name: sha1}; a copy that doesn't
    read back the same raises OSError (nothing is written to Anki then). A name Anki has no file for: not kept."""
    kept = {}
    for name in names:
        data = anki.read_media(name)
        if not data:
            continue
        os.makedirs(keep_dir, exist_ok=True)
        path = os.path.join(keep_dir, os.path.basename(name))
        with open(path, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        with open(path, "rb") as f:
            if hashlib.sha1(f.read()).hexdigest() != hashlib.sha1(data).hexdigest():
                raise OSError(f"the copy of {name} didn't read back the same")
        kept[name] = hashlib.sha1(data).hexdigest()
    return kept


def replace(anki, ledger, note_id, new, was, media=None, keep_dir=None, tag=None, by="swap", verb=VERB, extra=(),
            on_record=None, loose=(), drop=()):
    """The replace mode (the docstring above) -> {"id" (None when nothing was written), "filled": [note id] or [],
    "skipped": {note id: why}}. `new` {field: value}; `was` {field: the value it must still hold}, one per field of
    `new`; `media` {name: a file on disk} stored under that name (Anki's own answer is the name written); `keep_dir`:
    where the replaced media are copied first; `extra`: more tags put on with `tag` (FS-1: the first-episode tag),
    each only when the note hasn't it — those, recorded, are the ones its Undo takes off; `drop` (TAGS-118: the old
    sentence tag): tag prefixes — the note's tags under one, other than `extra`'s, are taken off with the write and
    recorded, and its Undo puts them back; `on_record(id)`: called with
    the record's id once it is written, before Anki is touched (the caller keeps it: a kill or an error anywhere after
    leaves a record it can settle); `loose`: fields of `new` another fill writes after this one (FS-1: the sentence
    furigana it empties, Backfill's ふりがな refills) — Undo puts them back too, over that fill's own value as over what
    was written (`_by_hand`), never over one corrected by hand.
    Raises Reviewing, the
    writer's Busy, AnkiConnect's errors, OSError (a copy that didn't read back), ValueError (a field of `new` with no
    `was`)."""
    n = int(note_id)
    if set(new) - set(was):
        raise ValueError("replace needs each field's old value")
    if anki.reviewing():
        raise Reviewing()
    with anki.writer(verb):
        if anki.reviewing():
            raise Reviewing()
        note = _by_id(anki.notes([n])).get(n)                 # read again under the lock: only what was read
        why = _not_as(note, {f: was[f] for f in new})
        if why:
            return {"id": None, "filled": [], "skipped": {n: why}}
        stored_new = {name: path for name, path in (media or {}).items() if os.path.isfile(path)}
        gone = [m for f in new for m in media_in(was[f]) if m not in {x for v in new.values() for x in media_in(v)}]
        rid = new_id(ledger)
        kept = _keep(anki, gone, os.path.join(keep_dir, rid)) if keep_dir and gone else {}
        had = any(str(t).lower() == str(tag or "").lower() for t in note.get("tags") or ())
        on = {str(t).lower() for t in note.get("tags") or ()}
        keep = {str(t).lower() for t in extra or () if t}
        rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "mode": REPLACE, "field": None,
               "tag": tag, "had_tag": had, "extra": [t for t in extra or () if t and t.lower() not in on],
               "dropped": [str(t) for t in note.get("tags") or () if str(t).lower() not in keep
                           and str(t).lower().startswith(tuple(str(p).lower() for p in drop or ()))],
               "loose": sorted(f for f in loose or () if f in new),
               "by": by, "notes": {str(n): dict(new)},
               "was": {str(n): {f: str(was[f] or "") for f in new}}, "media": sorted(stored_new), "kept": kept,
               "keep_dir": os.path.join(keep_dir, rid) if kept else None, "state": WRITING}
        _write_record(ledger, rid, rec, new=True)             # before Anki: a kill after a write is undone as any
        if on_record is not None:
            on_record(rid)
        try:
            value = dict(new)
            for name, path in sorted(stored_new.items()):
                with open(path, "rb") as f:
                    got = anki.store(name, base64.b64encode(f.read()).decode("ascii"))
                if isinstance(got, str) and got and got != name:     # Anki's name for it is the one written
                    value = {f: v.replace(name, got) for f, v in value.items()}
                    rec = dict(rec, notes={str(n): value}, media=sorted(set(rec["media"]) - {name} | {got}))
                    _write_record(ledger, rid, rec)
            why = _not_as(_look(anki, [n]).get(n), {f: was[f] for f in new})     # its media stored: as it was read still?
            if not why:
                anki.update(n, value)
                if not _holds(_by_id(anki.notes([n])).get(n), value):
                    why = NOT_APPLIED
            if why:
                _unused(anki, rec["media"])                   # stored for a write that isn't there: none left behind
                _write_record(ledger, rid, dict(rec, state=UNDONE, not_applied=True))
                return {"id": None, "filled": [], "skipped": {n: why}}
            _written(anki, n, rec)
        except BaseException as e:
            e.sentence_audio_id = rid
            raise
        _write_record(ledger, rid, dict(rec, state=DONE))
    return {"id": rid, "filled": [n], "skipped": {}}


def _written(anki, n, rec):
    """What follows a `replace`'s fields once its note `n` holds them: its tags on, the dropped ones off, each old file
    no note names any more deleted (a copy kept)."""
    if rec.get("tag") and not rec.get("had_tag"):
        anki.tag([n], rec["tag"])
    for t in rec.get("extra") or ():
        anki.tag([n], t)
    for t in rec.get("dropped") or ():
        anki.tag([n], t, on=False)
    _unused(anki, rec.get("kept") or ())


def holds_written(note, rec, n):
    """Does the note still hold all a `replace` record wrote in it — its `loose` fields aside, which another fill or the
    learner may have written since?"""
    wrote = (rec.get("notes") or {}).get(str(n))
    return bool(wrote) and _holds(note, {f: v for f, v in wrote.items() if f not in (rec.get("loose") or ())})


def settle(anki, ledger, rid, verb=VERB, refills=None):
    """A `replace` record a kill or an error left `writing` (its note maybe written, maybe not) put right before the
    same write is tried again: undone as any (`undo`: every old value back where the note holds the write), then
    closed `undone`, each new file no note names deleted -> True when it was one to settle; `NOT_APPLIED` when Anki
    didn't keep the put-back (the note open in its editor): the record stays, nothing may be written over it yet;
    `DONE` when its note holds the whole write and a reading corrected by hand since (`loose`; `refills`: `undo_all`'s):
    never put back over that, so the write is finished (`_written`) and the record closed `done`."""
    rec = record(ledger, rid)
    if rec is None or rec.get("mode") != REPLACE or rec.get("state") != WRITING:
        return False
    if NOT_APPLIED in undo_all(anki, ledger, [rid], verb=verb, refills=refills)["kept"].values():
        return NOT_APPLIED
    rec = record(ledger, rid)
    if rec is not None and rec.get("state") != UNDONE:
        with anki.writer(verb):
            if anki.reviewing():
                raise Reviewing()
            n = int(next(iter(rec["notes"])))
            if holds_written(_by_id(anki.notes([n])).get(n), rec, n):
                _written(anki, n, rec)
                _write_record(ledger, rid, dict(rec, state=DONE))
                return DONE
            for name in rec.get("media") or ():
                if not anki.users(name):
                    anki.delete_media(name)
            _write_record(ledger, rid, dict(rec, state=UNDONE, settled=True))
    return True


def _by_hand(note, rec, n, refills):
    """Did a hand change one of the `loose` fields a `replace` record wrote? Not while each holds what was written, or a
    value its other fill is known to have written since (`refills(note id, since ms)` -> {field: {values}}). None to ask,
    or nothing known: by hand, never guessed."""
    since = {f: v for f, v in rec["notes"][str(n)].items()
             if f in (rec.get("loose") or ()) and not _holds(note, {f: v})}
    if not since:
        return False
    known = refills(n, calendar.timegm(time.strptime(rec["at"], "%Y-%m-%dT%H:%M:%SZ")) * 1000) if refills else {}
    return any(not any(_holds(note, {f: v}) for v in known.get(f) or ()) for f in since)


def _put_back(anki, ledger, rid, rec, refills=None):
    """`undo` of a `replace` record, under the caller's lock, its write -> ({note id: what was put back}, the notes put
    back already, {note id: why kept}, the kept files stored): every old value back only while every field still holds
    what was written (a `loose` one, or its other fill's value: `_by_hand`); a kept file stored again (Anki's name for
    it put in the values, on record before the write). `_close_back` reads the notes again and closes the record."""
    back, already, kept, stored = {}, set(), {}, []
    wrote = {int(n): v for n, v in (rec.get("notes") or {}).items()}
    info = _by_id(anki.notes(sorted(wrote)))
    for n, value in sorted(wrote.items()):
        note = info.get(n)
        if note is None:
            kept[n] = GONE
            continue
        old = dict((rec.get("was") or {}).get(str(n)) or {})
        loose = () if holds_written(note, rec, n) else rec.get("loose") or ()
        if any(o and _holds(note, {f: v for f, v in o.items() if f not in loose})
               for o in (old, (rec.get("back") or {}).get(str(n)))):
            already.add(n)                                    # put back already (an Undo stopped after its write; a
            #                                                   reading filled since is the old line's: left)
            continue
        if not holds_written(note, rec, n) or _by_hand(note, rec, n, refills):
            kept[n] = "changed since"
            continue
        for name in rec.get("kept") or {}:
            path = os.path.join(rec.get("keep_dir") or "", os.path.basename(name))
            with open(path, "rb") as f:
                got = anki.store(name, base64.b64encode(f.read()).decode("ascii"))
            got = got if isinstance(got, str) and got else name
            stored.append(got)
            if got != name:
                old = {f: v.replace(name, got) for f, v in old.items()}
        if old != (rec.get("was") or {}).get(str(n)):
            rec["back"] = {**(rec.get("back") or {}), str(n): old}
            _write_record(ledger, rid, rec)                   # (a second press knows this text too)
        anki.update(n, old)
        back[n] = old
    return back, already, kept, stored


def _close_back(anki, ledger, owed):
    """The `replace` records an Undo has just put back (`owed`: [(id, record, `_put_back`'s answer)], no note twice),
    their notes read again in one question -> (emptied, kept, deleted). Only what Anki holds now counts: its tags off,
    each new file no note names deleted, its record closed `undone`. A note Anki didn't change (open in its editor):
    `NOT_APPLIED`, its record left open for another try, nothing of it closed or taken off. The tags are read again
    too (`_tags_stay`)."""
    held = _held(anki, {n: v for _rid, _rec, (back, *_) in owed for n, v in back.items()})
    emptied, kept, deleted, tagged = [], {}, [], []
    for rid, rec, (back, already, why, stored) in owed:
        kept.update(why)
        lost = [n for n in back if n not in held]
        done = sorted(already | (set(back) - set(lost)))
        for n in done:
            _tags_off(anki, n, rec)
        tagged += [(n, rec) for n in done if _tags_on(rec) or rec.get("dropped")]
        emptied += done
        if lost:
            kept.update({n: NOT_APPLIED for n in lost})
            _unused(anki, stored)                             # stored for a write Anki didn't keep: none left behind
        elif done:
            deleted += _unused(anki, rec.get("media") or ())
            _write_record(ledger, rid, dict(rec, state=UNDONE, undone_at=_utc_now()))
    _tags_stay(anki, tagged)
    return emptied, kept, deleted


def _tags_on(rec):
    """The tags a `replace` record put on its note: `tag` unless the note had it, and each `extra`."""
    return ([rec["tag"]] if rec.get("tag") and not rec.get("had_tag") else []) + list(rec.get("extra") or ())


def _tags_off(anki, n, rec):
    """A `replace` record's tags off its note on Undo (`_tags_on`); each tag it took off (`dropped`, TAGS-118) back on."""
    for t in _tags_on(rec):
        anki.tag([n], t, on=False)
    for t in rec.get("dropped") or ():
        anki.tag([n], t)


def _tags_stay(anki, tagged):
    """UNDO-AGAIN: the tags of an Undo's notes (`tagged`: [(note id, record)], `_tags_off` done) as the Undo left them
    though one is open in Anki's Browser. Its editor reads the note at the start of each write and saves it again a
    moment later, with the tags it read: those from before the last write. So the last write is asked once more: what
    it reads then is how the tags stay. Then they are read back in one question, and a note that isn't so is written
    once more, never again."""
    if not tagged:
        return
    _tags_off(anki, *tagged[-1])
    now = _by_id(anki.notes(sorted({n for n, _rec in tagged})))
    for n, rec in tagged:
        has = {str(t).lower() for t in (now.get(n) or {}).get("tags") or ()}
        if n in now and (has & {t.lower() for t in _tags_on(rec)} or {t.lower() for t in rec.get("dropped") or ()} - has):
            _tags_off(anki, n, rec)


def undo(anki, ledger, rid, verb=VERB):
    """A `fill`'s one Undo -> {"emptied": [note ids], "kept": {note id: why}, "deleted": [clip names]}: the field
    emptied only where it still holds what was written, the tag off those notes, then each clip no note names any
    more. A `replace` record: the old values put back instead (`_put_back`); one whose note changed since is
    kept, its record left as it was (an Undo after you put the swap's text back works). Each note is read again before
    it counts: one Anki didn't change (open in its editor) is kept, `NOT_APPLIED`, and the record stays open for it —
    pressing again tries that note. A record already undone, or none: nothing written ({"emptied": [], …, "refused":
    why})."""
    return undo_all(anki, ledger, [rid], verb)


def undo_all(anki, ledger, rids, verb=VERB, refills=None):
    """`undo` of several records in the order given (Card sound's run, newest first), under one hold of the writer ->
    one answer for all ("refused" only when no record had anything to undo). Their `replace` records are read back
    together, so 51 cards cost a question or two more, never 51 (a note named twice is read back between the two).
    `refills`: who knows what another fill wrote in a `loose` field since (`_by_hand`; the swap's: Backfill's)."""
    out = {"emptied": [], "kept": {}, "deleted": []}
    nothing = dict(out, refused="nothing to undo")

    def add(emptied, kept, deleted):
        out["emptied"] += [n for n in emptied if n not in out["emptied"]]
        out["kept"].update(kept)
        out["deleted"] += deleted

    def still(rid):
        rec = record(ledger, rid)
        return rec if rec is not None and rec.get("state") != UNDONE else None
    rids = [rid for rid in rids if still(rid)]
    if not rids:
        return nothing
    if anki.reviewing():
        raise Reviewing()
    with anki.writer(verb + " (undo)"):
        owed, refused = [], None
        for rid in rids:
            if anki.reviewing():
                raise Reviewing()
            rec = still(rid)                                  # read again under the lock: two Undos, one runs (r2 N4)
            if rec is None:
                refused = refused or nothing["refused"]
                continue
            if rec.get("mode") != REPLACE:
                add(*_close_back(anki, ledger, owed))
                owed = []
                add(*_undo_fill(anki, ledger, rid, rec))
                continue
            if any(not os.path.isfile(os.path.join(rec.get("keep_dir") or "", os.path.basename(name)))
                   for name in rec.get("kept") or {}):
                refused = TOO_OLD                             # nothing put back by halves
                continue
            if len(owed) >= CHUNK or set(rec["notes"]) & {n for _rid, other, _got in owed for n in other["notes"]}:
                add(*_close_back(anki, ledger, owed))
                owed = []
            owed.append((rid, rec, _put_back(anki, ledger, rid, rec, refills)))
        add(*_close_back(anki, ledger, owed))
    if refused and not (out["emptied"] or out["kept"]):
        out["refused"] = refused
    return out


def _undo_fill(anki, ledger, rid, rec):
    """`undo` of a `fill`'s record, under the caller's lock -> (emptied, kept, deleted)."""
    emptied, kept, back = [], {}, {}
    wrote = {int(n): v for n, v in (rec.get("notes") or {}).items()}
    fields = {int(n): f for n, f in (rec.get("fields") or {}).items()}          # a batch across note types
    info = _by_id(anki.notes(sorted(wrote)))
    for n, value in sorted(wrote.items()):
        note, field = info.get(n), fields.get(n) or rec["field"]
        if note is None:
            kept[n] = GONE
            continue
        if not _holds(note, {field: value}):
            kept[n] = "changed since" if _value_of(note, field) else "never written"
            continue
        back[n] = {field: (rec.get("prior") or {}).get(str(n), "")}
        anki.update(n, back[n])
    held = _held(anki, back)
    emptied, lost = sorted(held), sorted(set(back) - held)
    if emptied:
        anki.tag(emptied, rec.get("tag") or TAG, on=False)
    deleted = _unused(anki, rec.get("media") or ())           # a clip still named by a note stays
    if lost:                                                  # the record stays open for the notes Anki didn't change
        kept.update({n: NOT_APPLIED for n in lost})
        _write_record(ledger, rid, dict(_only(rec, lost), media=[m for m in rec.get("media") or () if m not in deleted]))
    else:
        _write_record(ledger, rid, dict(rec, state=UNDONE, undone_at=_utc_now()))
    return emptied, kept, deleted
