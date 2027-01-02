"""Known and Ignore, marked by hand (Kotoba-K, 3.0.12; the lead's draft for Sonic, leans PROVISIONAL): two categories,
kept apart, each in the file it already lives in.

- **Known** — you know it: an entry in `User Files/<lang>/KnownWord.json` (`source: "Surasura"`, `MARKED_SOURCE`), so
  it counts as known everywhere the known words count (the bar's figure, % known, Piyo's checks) and leaves your list.
  A Replace from Anki keeps it, as it keeps a past Graduate's word (`anki_sync.kept_graduated`).
- **Ignore** — not a word to learn (a name, a noise, a mis-parse): a line of `User Files/<lang>/IgnoreList.txt`, so it
  leaves your list but is never one of your known words.
- **Still learning** (`"learning"`, the review loop's way back, Kyou-LR; NOTES WL ⑦ / WL-22) — a word you had as known
  that you don't know yet: this module's Known entry goes, and every other source's known entry of it (an Anki card the
  sync read, a Known move) is **kept, turned not known** — `knownStatus` "LEARNING", `hasCard` 0, and what it was under
  `notKnown` (with the time, `ms`) — so every reader, older versions too, reads it as not known, and clearing the mark
  (None, or Known) puts those entries back as they were. The known-words sync never reads it known again from a note
  made before the mark (`anki_sync._sync`: a note's id is its creation time): only a new card for it, or a fresh Known
  move on its card (`app/connect/known_signal.py`), makes it known again.

    apply(language, marks)      [(word, mark)], mark "known" · "ignore" · "learning" · None (clears what this module
                                marked); `unknow=True` (the review loop's Ignore move): an Ignore also turns another
                                source's known entries not known, as Still learning does
                                -> a `Marked`; one write of each file that changes, in the order given (the last
                                mark of a word wins); pushed on the language's undo stack (`Marked.undo_id`)
    undo(language, undo_id)     that write (else the last) put back as it was -> a `Marked` (`done` empty: none)
    marks(language)             {word: "known" | "ignore"}: what is marked now (our known entries, the Ignore list)
    learning(language)          the words Still learning now (entries turned not known, none of the word known)
    left_out(language)         the words the window's numbers leave out at once (`Numbers.leave_out`): marks' words

A word known some other way (Anki, an import) is known already: Known writes nothing for it, and clearing never takes
another source's entry (Still learning turns it not known, never takes it out). Ignore and Known are one or the other:
marking one clears this module's other.

Every write follows the word lists' rules (`app/services/word_lists.py`, CLAUDE.md §4): KnownWord.json's lock held for
the read-modify-write (one hold covers both files), each file read again under it, a file no encoding reads whole never
written, one dated byte-verified copy of each file per session before its first write (`word_lists._backup_once`: a
copy that fails writes nothing), atomic replace. A write that only
adds this module's own entries moves the sync's recorded signature with it, so the next sync stays a delta (one
that takes an entry out leaves the next sync a full one: a word Anki studied meanwhile is read again).
Qt-free and Tk-free: every call blocks on the files — the window calls it on a worker.
"""
import hashlib
import itertools
import json
import os
import secrets
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime

from app import anki_sync
from app.services import word_lists

MARKS = ("known", "ignore", "learning")
NOT_KNOWN = "notKnown"              # on an entry turned not known (Still learning): what it was, when ("at", "ms")
NOT_KNOWN_STATUS = "LEARNING"       # Migaku's own word for it: every reader's rule (`anki_sync._is_known`) reads it
                                    # not known, `hasCard` 0 too
MARKED_SOURCE = anki_sync.MARKED_SOURCE     # a KnownWord.json entry marked known here ("Surasura")
VERB = "Marking words"
UNDO_DEPTH = 40
WORD_MAX = 64                       # a word longer than this is no word of a list

_UNDO = {}                          # language -> [(undo id, [(word, before, as left, the write that marked it before)])]
_WROTE = {}                         # language -> {word (`_norm`): the id of the write that changed it last}
_UNDO_LOCK = threading.Lock()
_IDS = itertools.count(1)


@dataclass
class Marked:
    done: list = field(default_factory=list)      # [(word, before, after)]: each word whose mark changed
    error: "str | None" = None                     # a plain sentence: nothing was changed
    busy: bool = False                             # another program held the known words' lock
    backups: list = field(default_factory=list)    # the dated copies this write made (the session's first)
    undo_id: "int | None" = None                   # this write on the undo stack (`undo(language, undo_id)`)
    now: dict = field(default_factory=dict)        # {word: its mark now}, each word asked (no error: else as nothing was)


def _norm(word):
    return unicodedata.normalize("NFKC", str(word or "")).strip()


def _ours(entry):
    return isinstance(entry, dict) and entry.get("source") == MARKED_SOURCE and anki_sync._is_known(entry)


def _turned(entry):
    """An entry Still learning turned not known (and nothing has made it known since)."""
    return isinstance(entry, dict) and isinstance(entry.get(NOT_KNOWN), dict) and not anki_sync._is_known(entry)


def clean(marks):
    """[(word, mark)] with every word trimmed and checked (a blank, a comment or an over-long word dropped, a mark not
    known to this module refused) -> the list, in order. ValueError for a mark that isn't one."""
    out = []
    for word, mark in marks:
        word = str(word or "").strip()
        if mark not in MARKS and mark is not None:
            raise ValueError(f"no such mark: {mark!r}")
        if (word and not word.startswith("#") and len(word) <= WORD_MAX and len(_norm(word)) <= WORD_MAX
                and "\n" not in word and "\r" not in word):
            out.append((word, mark))
    return out


def apply(language, marks, undoable=True, unknow=False, known=None, on_wait=None, cancel=None):
    """Each word marked as asked (see the module docstring) -> a `Marked`. `unknow`: an Ignore turns another source's
    known entries of the word not known too (the review loop's Ignore move: an ignored word is no known word).
    `known`: the caller's `anki_sync.KnownFile` (the review loop's one parse a sync: DSA-SYNC; a press's, read on by
    the numbers and the count after it), read and written through: read again under the lock, parsed again when
    anything wrote the file since. `on_wait`, `cancel`: `anki_sync.hold_known_words`' (the write has to wait)."""
    try:
        wanted = clean(marks)
    except ValueError as e:
        return Marked(error=str(e))
    result = Marked()
    if not wanted:
        return result
    held, refused = anki_sync.hold_known_words(language, VERB, on_wait=on_wait, cancel=cancel)
    if refused is not None:
        result.error, result.busy = refused[0], True
        return result
    try:
        _apply_held(language, wanted, result, known if known is not None else anki_sync.KnownFile(language), unknow)
        if result.done and result.error is None:    # (the lock still held: the writes are numbered in their order)
            with _UNDO_LOCK:
                write, wrote = next(_IDS), _WROTE.setdefault(language, {})
                words = [(word, before, result.now[word], wrote.get(_norm(word))) for word, before, _mark in result.done]
                wrote.update((_norm(word), write) for word, *_was in words)
                if undoable:
                    result.undo_id = write
                    stack = _UNDO.setdefault(language, [])
                    stack.append((write, words))
                    del stack[:-UNDO_DEPTH]
    finally:
        if held is not None:
            held.release()
    if result.done and result.error is None:
        _door_changed(language, result.done)
    return result


def undo(language, undo_id=None, known=None):
    """The write `undo_id` of `language` (else its last) put back — its words' marks as they were before it — and taken
    off the stack (a review's finding: a batch's Undo after another mark must undo the batch, not that mark). Only the
    words still that write's: one marked anew since stays as it is, even marked the same again (UNDO-MARKS: a batch's
    Undo took out a newer Ignore). -> a `Marked`, `now` what each of its words is; nothing to undo (none, or that
    write is gone from the stack): an empty `done`. A refused or failed undo stays where it was on the stack (the next
    asks again). `known`: as `apply`'s."""
    result = Marked()
    entry = _undoable(language, undo_id)
    if entry is None:
        return result
    held, refused = anki_sync.hold_known_words(language, VERB)
    if refused is not None:
        result.error, result.busy = refused[0], True
        return result
    try:
        entry = _undoable(language, entry[0])       # (asked again: another Undo of it may have held the lock)
        if entry is None:
            return result
        with _UNDO_LOCK:
            wrote = dict(_WROTE.get(language, ()))
        mine = {word: (after, was) for word, _before, after, was in entry[1] if wrote.get(_norm(word)) == entry[0]}
        _apply_held(language, [(word, before) for word, before, _after, _was in reversed(entry[1])], result,
                    known if known is not None else anki_sync.KnownFile(language),
                    only={word: after for word, (after, _was) in mine.items()})
        if result.error is None:
            with _UNDO_LOCK:
                _UNDO[language] = [e for e in _UNDO.get(language, ()) if e[0] != entry[0]]
                for word, _before, _after in result.done:   # the word is the earlier write's again
                    _WROTE[language][_norm(word)] = mine[word][1]
    finally:
        if held is not None:
            held.release()
    if result.done and result.error is None:
        _door_changed(language, result.done)
    return result


def _undoable(language, undo_id=None):
    """The write `undo_id` on `language`'s undo stack (None: the last) -> (its id, its words), or None."""
    with _UNDO_LOCK:
        stack = _UNDO.get(language) or ()
        return next((e for e in reversed(stack) if undo_id is None or e[0] == undo_id), None)


def can_undo(language):
    with _UNDO_LOCK:
        return bool(_UNDO.get(language))


def _read_known(language, known=None):
    """KnownWord.json's (data, words): from the caller's `anki_sync.KnownFile` when given (its one parse), else read."""
    return known.read() if known is not None else anki_sync._read_known_file(language)


def marks_digest(path):
    """A digest of what was marked by hand in the KnownWord.json at `path`: the words marked Known here and those Still
    learning, no other source's ("none": a file that isn't there). `token_index.RUN_HAND_META`'s. Raises for one that
    can't be read."""
    _data, words = anki_sync._read_known_file(None, path)
    held = sorted({(_norm(e.get("dictForm")), "known" if _ours(e) else "learning") for e in words or ()
                   if _ours(e) or _turned(e)})
    return hashlib.sha256(json.dumps(held).encode("ascii")).hexdigest()[:16] if held else "none"


def marks(language, known=None):
    """{word: "known" | "ignore"} — this module's known entries (as written) and the Ignore list's words, each as the
    run reads its line ({} for a file that can't be read). A word on both reads "known". `known`: as `apply`'s."""
    out = {}
    try:
        for word in word_lists._File(word_lists.list_path("ignore", language), language).words():
            out[word_lists._term(word, language)] = "ignore"    # a line's word as the run reads it (幽霊 - ghost: 幽霊)
    except (OSError, word_lists.Unreadable):
        pass
    try:
        _data, words = _read_known(language, known)
    except anki_sync._KnownFileError:
        words = None
    for e in words or ():
        if _ours(e):
            word = str(e.get("dictForm") or "").strip()
            if word:
                out[word] = "known"
    return out


def learning(language, known=None):
    """The words Still learning now: every word with an entry turned not known and no known entry (none for a file
    that can't be read), as its entry spells it. `known`: as `apply`'s."""
    file = known
    try:
        _data, words = _read_known(language, file)
    except anki_sync._KnownFileError:
        return set()
    words = [e for e in words or () if isinstance(e, dict)]
    known = file.keys() if file is not None else anki_sync._known_keys(words)
    return {str(e.get("dictForm") or "").strip() for e in words
            if _turned(e) and _norm(e.get("dictForm")) not in known and str(e.get("dictForm") or "").strip()}


def states(language, words, known=None):
    """{word: "known" | "ignore" | "learning" | None} for `words`, as `apply` reads each before it marks it. `known`:
    as `apply`'s (one parse for both reads)."""
    known = known if known is not None else anki_sync.KnownFile(language)
    marked = marks(language, known)
    ours = {_norm(w) for w, m in marked.items() if m == "known"}
    turned = {_norm(w) for w in learning(language, known)}
    out = {}
    for word in words:
        if _norm(word) in ours:
            out[word] = "known"
        elif marked.get(word_lists._term(word, language)) == "ignore":
            out[word] = "ignore"
        else:
            out[word] = "learning" if _norm(word) in turned else None
    return out


def unreadable(language, known=None):
    """Why `marks` / `states` can't be trusted now (a file of theirs can't be read), as `apply` says it; else None.
    `known`: as `apply`'s."""
    try:
        _read_known(language, known)
        word_lists._File(word_lists.list_path("ignore", language), language)
    except anki_sync._KnownFileError as e:
        return str(e)
    except word_lists.Unreadable:
        return word_lists._unreadable(word_lists.KINDS["ignore"])
    except OSError as e:
        return f"Nothing was changed: {word_lists.KINDS['ignore']} could not be read ({e})."
    return None


def marks_files(language):
    """The two files `marks` reads: the known words' and the Ignore list's (a reader that keeps `left_out`'s answer
    keeps it while both are as they were: Connect's `known_since`)."""
    return anki_sync._known_path(language), word_lists.list_path("ignore", language)


def left_out(language, since_ns=None, known=None):
    """The words marked here that the window's numbers leave out at once: every mark's word (`marks`). `since_ns`: a
    plan's time — neither file written since, the plan's Generate read them all and there is nothing to leave out (the
    known words aren't parsed at every plan read). `known`: as `apply`'s."""
    if since_ns is not None:
        try:
            times = [os.stat(p).st_mtime_ns for p in marks_files(language) if os.path.exists(p)]
        except OSError:
            times = None
        if times is not None and all(t < since_ns for t in times):
            return set()
    return set(marks(language, known))


# --- the write, the lock held ------------------------------------------------------------------------------------ #
def _apply_held(language, wanted, result, known, unknow=False, only=None):
    """`only` (`undo`'s): {word: the mark it must have now}; a word that has another, or isn't in it, is left as it
    is."""
    try:
        data, words = known.read()
    except anki_sync._KnownFileError as e:
        result.error = str(e)
        return
    ignore_path = word_lists.list_path("ignore", language)
    try:
        ignore = word_lists._File(ignore_path, language)
    except word_lists.Unreadable:
        result.error = word_lists._unreadable(word_lists.KINDS["ignore"])
        return
    except OSError as e:
        result.error = f"Nothing was changed: {word_lists.KINDS['ignore']} could not be read ({e})."
        return
    words = list(words or [])
    known_any = set(known.keys())
    ours = {_norm(e.get("dictForm")) for e in words if _ours(e)}
    others = {_norm(e.get("dictForm")) for e in words if anki_sync._is_known(e) and not _ours(e)}
    turned = {_norm(e.get("dictForm")) for e in words if _turned(e)}
    listed = {word_lists._term(w, language) for w in ignore.words()}

    def state(word):
        if _norm(word) in ours:
            return "known"
        if word_lists._term(word, language) in listed:
            return "ignore"
        if _norm(word) in turned and _norm(word) not in known_any:
            return "learning"
        return None

    last = {}
    for word, mark in wanted:                       # the last mark of a word wins; each word once, in first order
        last[word] = mark
    add_known, drop_known, add_ignore, drop_ignore = [], set(), [], set()
    flip, unflip = set(), set()                     # keys whose other sources' entries turn not known / are put back
    for word, mark in last.items():
        before = state(word)
        result.now[word] = before
        if only is not None and (word not in only or only[word] != before):
            continue
        if before == mark:
            continue
        key, term = _norm(word), word_lists._term(word, language)
        if mark == "learning" and before is None and key not in others:
            continue                                # not known at all: nothing to turn back
        if before == "known":
            drop_known.add(key)
            ours.discard(key)
            known_any.discard(key)
        elif before == "ignore":
            drop_ignore.add(term)
            listed.discard(term)
        known_elsewhere = key in known_any          # before any entry is put back: Known then writes its own
        if mark == "learning" or (mark == "ignore" and unknow):
            if key in others:
                flip.add(key)
                known_any.discard(key)
            unflip.discard(key)
        elif mark in ("known", None) and key in turned and (mark == "known" or before == "learning" or unknow):
            unflip.add(key)                         # what Still learning turned is put back as it was
            flip.discard(key)
            known_any.add(key)
        if mark == "known":
            if not known_elsewhere:                 # known some other way already: nothing to write for it
                add_known.append(word)
                known_any.add(key)
            ours.add(key)
        elif mark == "ignore":
            if term not in listed:
                add_ignore.append(word)
                listed.add(term)
        result.done.append((word, before, mark))
        result.now[word] = (                        # as the files read then, not always the mark asked (Known on a word
            "known" if mark == "known" and not known_elsewhere else     # Anki knows writes no entry of ours)
            "ignore" if term in listed else
            "learning" if (key in flip or key in turned and key not in unflip) and key not in known_any else None)
    if not result.done:
        return
    known_changed = bool(add_known or drop_known or flip or unflip)
    ignore_changed = bool(add_ignore or drop_ignore)
    # Backups first, both: a copy that fails writes nothing at all.
    for path, changed in ((anki_sync._known_path(language), known_changed), (ignore_path, ignore_changed)):
        if not changed:
            continue
        try:
            made = word_lists._backup_once(path)
        except OSError as e:
            result.done = []
            result.error = f"Nothing was changed: {os.path.basename(path)} could not be backed up ({e})."
            return
        if made:
            result.backups.append(made)
    # KnownWord.json first, then the Ignore list; an Ignore list that can't be written puts the known words back as
    # they were: a write changes both files or neither.
    known_path = anki_sync._known_path(language)
    known_raw = None
    if known_changed:
        try:
            with open(known_path, "rb") as f:
                known_raw = f.read()
        except FileNotFoundError:
            known_raw = None
        except OSError as e:
            result.done = []
            result.error = f"Nothing was changed: your known words could not be read ({e})."
            return
        if not _write_known(language, known, data, words, add_known, drop_known, result, flip, unflip):
            return
    if ignore_changed:
        if drop_ignore:
            ignore.lines = [(t, raw) for t, raw in ignore.lines
                            if word_lists._entry(t) is None or word_lists._term(word_lists._entry(t), language)
                            not in drop_ignore]
        if add_ignore:
            if not ignore.exists:
                ignore.add([word_lists.HEADERS["ignore"]])
            ignore.add(add_ignore)
        try:
            anki_sync._atomic_write_bytes(ignore.path, ignore.data())
        except OSError as e:
            if known_changed:
                _put_back(language, known_path, known_raw)
            result.done = []
            result.error = f"Nothing was changed: {word_lists.KINDS['ignore']} could not be written ({e})."
            return


def _put_back(language, path, raw):
    """KnownWord.json as it was before this write (`raw`; None: there was none)."""
    before_sig = anki_sync.known_signature(path)
    try:
        if raw is None:
            os.remove(path)
        else:
            anki_sync._atomic_write_bytes(path, raw)
    except OSError as e:
        print(f"Warning: the known words couldn't be put back after a failed write ({e}).")
        return
    anki_sync.follow_known_write(language, before_sig)


def _turn(entry, now, ms):
    """`entry` turned not known (Still learning), what it was kept under NOT_KNOWN."""
    was = {k: entry[k] for k in ("knownStatus", "hasCard") if k in entry}
    return dict(entry, knownStatus=NOT_KNOWN_STATUS, hasCard=0, **{NOT_KNOWN: {"at": now, "ms": ms, "was": was}})


def _put(entry):
    """A turned entry put back as it was."""
    was = (entry.get(NOT_KNOWN) or {}).get("was")
    out = {k: v for k, v in entry.items() if k not in (NOT_KNOWN, "knownStatus", "hasCard")}
    out.update(was if isinstance(was, dict) and was else {"knownStatus": "KNOWN"})
    return out


def _write_known(language, known, data, words, add_known, drop_known, result, flip=(), unflip=()):
    path = anki_sync._known_path(language)
    before_sig = anki_sync.known_signature(path)
    now = anki_sync._now_iso()
    ms = int(time.time() * 1000)
    kept = []
    for e in words:
        key = _norm(e.get("dictForm")) if isinstance(e, dict) else None
        if _ours(e) and key in drop_known:
            continue
        if key in flip and anki_sync._is_known(e):
            e = _turn(e, now, ms)
        elif key in unflip and _turned(e):
            e = _put(e)
        kept.append(e)
    for word in add_known:
        entry = anki_sync._entry(word, None, language, now)
        entry.update(hasCard=0, source=MARKED_SOURCE)
        kept.append(entry)
    if data is None:
        data = anki_sync._fresh_file(kept)
        data["source"] = MARKED_SOURCE
    elif isinstance(data, list):
        data = kept
    else:
        data = dict(data)                           # every other top-level key kept untouched
        data["words"] = kept
    try:
        known.write(data)
    except OSError as e:
        result.done = []
        result.error = f"Nothing was changed: your known words could not be written ({e})."
        return False
    if not drop_known and not flip:                 # only adds: the sync's view holds (an entry taken out or turned: a
        anki_sync.follow_known_write(language, before_sig)   # full sync next, so a word Anki studied meanwhile comes back)
    return True



# --- J-DOOR: the journey's door (app/door.py; the registry, app/services/journey_door.py) ------------------------ #
DOOR_MOST = 500                     # marks one door call may carry (the page's waiting marks, sent in batches)
DOOR_UNREAD = "Surasura couldn't read those marks."
_DOOR_SESSION = secrets.token_hex(4)    # this process's: an undo id the page got from an earlier one is refused
_CHANGED = {}                       # language -> {word: ns}: each word's last change by `apply` in this process
_CHANGED_LOCK = threading.Lock()


def _door_changed(language, done):
    """`apply`'s words, timed: the stale rule's record of a word changed (and changed back) in this session."""
    now = time.time_ns()
    with _CHANGED_LOCK:
        changed = _CHANGED.setdefault(language, {})
        for word, _before, _after in done:
            changed[_norm(word)] = now


def changed_here(language):
    """The words `apply` changed in this process, as `_norm` writes them."""
    with _CHANGED_LOCK:
        return set(_CHANGED.get(language, ()))


def door_route(body, app):
    """`words/mark`: {lang, marks: [{word, mark: "known" | "ignore" | "", at?, was?}]} -> {done, undo_id, stale},
    `undo_id` this session's ("<session>.<n>": `words/undo` refuses one from an earlier Surasura),
    written as the word card's are (`app.services.mark_words`: the window follows). `mark` "" clears what this module
    marked. A mark sent from the page's queue carries `at` (its press time, ms since the epoch) and `was` (the mark the
    page showed before the press): one whose word has changed since the page drew it, in a file written after the
    press, or changed by this Surasura after the press (even back again), is skipped and listed in `stale` (Charter G4: a waiting press never erases newer work; the page then draws
    the app's mark). Marks it can't read are refused (the page lets them go); a write that couldn't be made is "busy"
    (another program holds the known words) or "failed", in plain words: the page keeps those marks.
    `unless_known: true` (the page's carry-over of the old page's ignores, J-FIX 2; off by default, so a press is as
    before): a mark whose word is known by any source now (this module's Known, or an Anki card's entry the page's
    `state` never sees) is skipped and listed in `skipped` (as sent), never written: an old ignore never undoes what
    the learner knows. So is one with a dated choice since: turned Still learning, or changed by this Surasura (an old
    ignore is older than either). `done` counts only the words written."""
    from app import door
    from app.services import journey_door
    language, sent, unless_known = body.get("lang"), body.get("marks"), body.get("unless_known")
    unless_known = False if unless_known is None else unless_known      # (null: no ask, as an ordinary press)
    if (language not in journey_door.LANGS or not isinstance(sent, list) or len(sent) > DOOR_MOST
            or not isinstance(unless_known, bool)):
        raise door.RouteError(DOOR_UNREAD, "refused")
    for m in sent:
        if (not isinstance(m, dict) or not isinstance(m.get("word"), str)
                or m.get("mark") not in ("known", "ignore", "", None)
                or m.get("was") not in ("known", "ignore", "", None)):
            raise door.RouteError(DOOR_UNREAD, "refused")
    pairs, stale, skipped, now, file = [], [], [], None, None
    kept = _known_now(language, turned=True) if unless_known else ()
    if kept is None:                                # fails closed: an unchecked carry could Ignore a known word
        raise door.RouteError("Surasura couldn't read your known words just now: nothing was changed.", "failed")
    if unless_known:
        kept |= changed_here(language)
    for m in sent:
        if _norm(m["word"]) in kept:
            skipped.append(m["word"])
            continue
        if m.get("at") is not None:
            if now is None:
                file, times = anki_sync.KnownFile(language), _door_times(language)
                newer = any(journey_door.stale(x.get("at"), times["known"]) for x in sent)   # (not written since any
                now = (marks(language, file), times, _known_times(language, file) if newer else {})   # press: nothing newer)
            if _door_stale(language, m, *now):
                stale.append(m["word"])
                continue
        pairs.append((m["word"], m.get("mark") or None))
    more = {"skipped": skipped} if unless_known else {}
    if not pairs:
        return {"done": 0, "undo_id": None, "stale": stale, **more}
    result = app.services.mark_words(language, pairs, known=file)   # (the stale rule's parse: read again under the lock)
    if result.error is not None:
        raise door.RouteError(result.error, "busy" if result.busy else "failed")     # (the page keeps them)
    undo_id = f"{_DOOR_SESSION}.{result.undo_id}" if result.undo_id is not None else None
    return {"done": len(result.done), "undo_id": undo_id, "stale": stale, **more}


def _known_now(language, turned=False):
    """Every word known now, by any source (KnownWord.json's known entries, as `apply` keys them), with `turned` those
    turned Still learning too; None for a file that can't be read (none at all: an empty set)."""
    try:
        _data, words = anki_sync._read_known_file(language)
    except anki_sync._KnownFileError:
        return None
    words = [e for e in words or () if isinstance(e, dict)]
    return anki_sync._known_keys(words) | ({_norm(e.get("dictForm")) for e in words if _turned(e)} if turned else set())


def door_undo(body, app):
    """`words/undo`: {lang, undo_id} -> {done}: that write put back (`app.services.undo_marks`), never another one (a
    call without its id is refused: the window's own last write is not the page's; so is an id from an earlier
    Surasura, whose numbers this one reuses). An Undo is never queued by the page: Surasura closed, it is let go."""
    from app import door
    from app.services import journey_door
    language, sent = body.get("lang"), body.get("undo_id")
    session, _dot, number = sent.partition(".") if isinstance(sent, str) else ("", "", "")
    if language not in journey_door.LANGS or not number.isdigit() or not number.isascii():
        raise door.RouteError("Surasura couldn't read that Undo.", "refused")
    if session != _DOOR_SESSION:
        raise door.RouteError("That Undo is from before Surasura was opened again.", "refused")
    undo_id = int(number)
    result = app.services.undo_marks(language, undo_id)
    if result.error is not None:
        raise door.RouteError(result.error, "busy" if result.busy else "failed")
    return {"done": len(result.done)}


def door_state(language, since_ns, app):
    """`state`'s marks: every mark this module holds now ({word: "known" | "ignore"}: a word the render drew marked
    here that isn't in it was cleared), or None when neither file was written since the render (`since_ns`)."""
    if since_ns is not None and all(t < since_ns for t in _door_times(language).values()):   # (a file gone: read)
        return None
    return marks(language)


def _door_times(language):
    """{"known": ns, "ignore": ns}: each file's last write (a file missing now: changed now, as far as anyone can tell —
    one deleted since the render or the press is newer work)."""
    times = {}
    for mark, path in (("known", anki_sync._known_path(language)), ("ignore", word_lists.list_path("ignore", language))):
        try:
            times[mark] = os.stat(path).st_mtime_ns
        except OSError:
            times[mark] = time.time_ns()
    return times


def _known_times(language, known):
    """{word: (since when it is known, when it was turned not known)}, ns, None each when it isn't or has no date: the
    dates its KnownWord.json entries keep (Anki's too), so a change made before this start is seen as well."""
    try:
        _data, words = known.read()
    except anki_sync._KnownFileError:
        return {}
    out = {}
    for e in words or ():
        if not isinstance(e, dict):
            continue
        since, turned = out.get(_norm(e.get("dictForm")), (None, None))
        if _turned(e):
            ms = e[NOT_KNOWN].get("ms")
            turned = max(turned or 0, int(ms) * 1_000_000) if isinstance(ms, (int, float)) else turned
        elif anki_sync._is_known(e):
            try:
                ns = int(datetime.fromisoformat(e["created"]).timestamp()) * 1_000_000_000
                since = max(since or 0, ns)
            except (KeyError, TypeError, ValueError, OSError, OverflowError):
                pass                                # (another program's date, or none)
        out[_norm(e.get("dictForm"))] = (since, turned)
    return out


def _door_stale(language, m, current, times, known):
    """A waiting mark whose word changed after its press: changed by this Surasura since (`_CHANGED`: even back to what
    the page showed), known since for a mark that isn't Known, turned not known since (Still learning) (`known`:
    `_known_times`), or its mark now isn't the one the page showed (`was`) and the file that could have changed it
    was written after `at` (the word's file for a mark it has now; either file for one it lost)."""
    from app.services import journey_door
    with _CHANGED_LOCK:
        here = _CHANGED.get(language, {}).get(_norm(m["word"]))
    since, turned = known.get(_norm(m["word"]), (None, None))
    if any(journey_door.stale(m.get("at"), t) for t in (here, turned, None if m.get("mark") == "known" else since)):
        return True
    now = current.get(m["word"].strip(), "")
    if now == (m.get("was") or ""):
        return False
    changed = times.get(now) if now else max(times.values(), default=None)
    return journey_door.stale(m.get("at"), changed)
