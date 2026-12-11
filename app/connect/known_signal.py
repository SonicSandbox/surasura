"""Known from Anki (P2.4 Part B row 2.4.15; Sonic, 2026-10-07 *known from Anki*: "Default to suspend, and give them the
option to select with dropdown (an 'and' logic so they could pick marked + and or something)"; "you can suspend with
one tap on Ankidroid"; 2026-10-08 P2.4-6 ✅: undo un-suspends).

A card you suspend and mark in Anki says "I know this": at Surasura's next known-words sync its word becomes known.

- **The signal is a setting** (`known_from_anki`, a list; every term must hold — "and"): `suspended` · `marked` ·
  `flag:1` … `flag:7`; `[]` is off. The default is `suspended` + `marked` (Kantan-B3, Sonic 2026-11-18: a plain suspend
  often says "a bad sentence, I still want the word", so it never counts by itself); a learner's own terms are kept. Read in the decks the known-words sync already reads. A setting with a
  term this doesn't know is off (said once a read), never a wider signal (review B #21).
- **Never counted:** Surasura's own suspensions — Junban's "later" (`Surasura::later`, and `<junban_tag>::later` when
  you named Junban's tag otherwise: adversary B #4), *Take its new cards out*'s (`Surasura::out`, and
  `<junban_tag>::out`: P4.1 L2, `unlisted.out_tag`) and Connect's shelf (`surasura::shelf`) — and Anki's leeches
  (`leech`). A Connect-made card **you** suspend counts like any (Anki's tag
  search ignores case). **A red or a green flag never counts** (Kotoba-WS2; Sonic 2026-11-20, the review loop's moves:
  Suspend + Red flag is *Ignore*, a Green flag is *Swap*, WL-46 / 46b), whatever the terms — red and green win
  over every other state, so a pick naming one of them counts no card. (The two flags are the learner's pick since
  Mado-LT, Settings' move cards: `not_known_flags`.)
- **Newly signalled since the last read → known**: appended to KnownWord.json as the sync appends (append-only, under
  its `known-words-<lang>` lock), each entry marked `knownBy: "anki-signal"`; recorded here per language (the word, its
  card, when) for undo.
- **The word only** (intent keeper P2.4-B, ⭐ lean, asked of Sonic): a signalled card marks its Word field's one
  word (`anki_match.card_word`), never its "Also read" lines — a suspension says "I know this word", not every word
  of its sentence. A word field that holds a sentence is read as the sync reads it, whole (`anki_match.holds_sentence`:
  the deck keeps its sentence where the word goes). `SIGNAL_WORD_ONLY` switches it back to the sync's fields.
- **The one-time offer**: the first read finds cards already signalled → none marked; they are kept as an offer
  (*Mark their words known?*), shown until answered (`accept_offer` / `decline_offer`; accepted, only the cards that
  still carry the signal); a card you declined is never offered again, even after a profile or deck change. A changed signal (other terms, or off and on again) is a first read again: a new offer, never a
  flood of marks (review B #16, #20).
- **Undo per word** (`undo`): never while you review (adversary B #7); its cards un-suspended if still suspended and
  `suspended` is part of the signal it was marked by (a flagged card you also suspended stays as you left it:
  adversary B #10; ✅ P2.4-6), then the word taken out of
  KnownWord.json **only if this signal added it** (a word also known another way stays known), after a dated backup
  (`path_utils.backup_to_trash`).
- **The record** is read and written under the known-words lock (one writer across programs and threads); one that
  exists but can't be read stops the read and is never written over (review B #17, #19).
- **2.x:** only while Connect's preview is on (`connect_enabled`); off, no request and nothing written — byte-identical
  to 2.5. In 3.0 the setting alone decides.

The record lives in Connect's local data (`<local data>/connect/known-signal-<lang>.json`), never in User Files.
Standard library only; Anki through `app/anki_connect` (loopback).
"""
import contextlib
import datetime
import json
import os

KNOWN_BY = "anki-signal"
NEVER = ("-tag:Surasura::later", "-tag:Surasura::out", "-tag:surasura::shelf", "-tag:leech",
         "-flag:1", "-flag:3")       # Kotoba-WS2: red (Ignore) and green (Swap) are the loop's moves, never Known
NOT_KNOWN_FLAGS = ("flag:1", "flag:3")   # the loop's moves' default flags; the learner's: `not_known_flags(settings)`
FLAGS = tuple(f"flag:{n}" for n in range(1, 8))
TERMS = ("suspended", "marked") + FLAGS
SIGNAL_WORD_ONLY = True     # the Word field only (the lean asked of Sonic); False: the known-words sync's fields


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def signal(settings):
    """The terms picked (a clean list in the setting's order), or [] when off — and [] with Connect off (2.x: nothing
    of this runs; 3.0: D29's automation off too — `settings_manager.connect_on`, P4.1 row 4.1.1: no word marked
    known by itself while nothing automatic runs; the known-words sync then reads the picks for the studied cards you
    suspended, `anki_sync.counted_suspended`)."""
    from app import settings_manager
    if not settings_manager.connect_on(settings):
        return []
    return terms(settings)


def terms(settings):
    """*Count as known in Anki*'s terms as the setting holds them (a clean list in the setting's order), Connect on or
    off; [] when off or when it holds a term this doesn't know."""
    from app import settings_manager
    value = (settings or {}).get("known_from_anki", settings_manager.DEFAULT_SETTINGS["known_from_anki"])
    if isinstance(value, str):
        value = [value]
    if isinstance(value, tuple):        # a tuple reads as its list (frozen lists were tuples before FROZEN-READS)
        value = list(value)
    if not isinstance(value, list):
        print("Count as known in Anki is off: known_from_anki isn't a list of terms.")
        return []
    picked = list(dict.fromkeys(str(v).strip().lower() for v in value))
    wrong = [t for t in picked if t not in TERMS]
    if wrong:           # "and": a term dropped would widen the signal (review B #21)
        print(f"Count as known in Anki is off: known_from_anki holds {', '.join(wrong)}, which it doesn't know.")
        return []
    return picked


def _never(settings):
    """The tags that never count: NEVER, and Junban's later tag and *Take its new cards out*'s under the parent you
    named (`unlisted.later_tag`, `unlisted.out_tag`: P4.1 L2 — a taken-out show's suspends never say "I know this")."""
    tag = (settings or {}).get("junban_tag", "")
    tag = tag.strip() if isinstance(tag, str) else ""
    never = tuple(t for t in NEVER if not t.startswith("-flag:")) + tuple(f"-{f}" for f in not_known_flags(settings))
    try:
        from modules.junban import unlisted
        later, out = unlisted.later_tag(tag), unlisted.out_tag(tag)
    except Exception:                       # Junban absent: its rule, as written there
        later, out = f"{tag or 'Surasura'}::later", f"{tag or 'Surasura'}::out"
    for extra in (f"-tag:{later}", f"-tag:{out}"):
        if extra.lower() not in (n.lower() for n in never):
            never = never + (extra,)
    return never


def not_known_flags(settings):
    """The review loop's Ignore and Swap flags as search terms ("flag:1", "flag:3" by default; the learner's pick on
    Settings' move cards, `review_loop.move_flags`): a card carrying one is never known, whatever the terms."""
    from app.connect import review_loop
    flags = review_loop.move_flags(settings)
    return (f"flag:{flags[review_loop.IGNORE]}", f"flag:{flags[review_loop.SWAP]}")


def query(terms, decks, settings=None):
    """The search for cards that carry the signal in `decks`, or None when there's none to search."""
    if not terms or not decks:
        return None
    from app import anki_connect
    scope = " OR ".join(f'deck:"{anki_connect.escape_query(d)}"' for d in dict.fromkeys(decks))
    return f"({scope}) " + carries(terms, settings)


def carries(terms, settings=None):
    """The search terms of a card that carries the signal `terms` (every one; never a card Surasura suspended, a
    leech, or one flagged red or green: `_never`) — the signal's own query and the known-words sync's studied
    suspended cards (`anki_sync.counted_suspended`) read the one rule."""
    parts = []
    for term in terms:
        if term == "suspended":
            parts.append("is:suspended")
        elif term == "marked":
            parts.append("tag:marked")
        else:
            parts.append(term)
    return " ".join(parts) + " " + " ".join(_never(settings))


def record_path(language):
    from app.path_utils import get_local_data_path
    return os.path.join(get_local_data_path(), "connect", f"known-signal-{language}.json")


class Unreadable(RuntimeError):
    """The record exists but can't be read: nothing is written over it."""


def load(language):
    """The record, {} when there's none yet; raises `Unreadable` when it exists and can't be read (review B #17)."""
    try:
        with open(record_path(language), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise Unreadable(f"Count as known in Anki's record can't be read ({e}); it was left as it is.") from None
    if not isinstance(data, dict):
        raise Unreadable("Count as known in Anki's record isn't what it should be; it was left as it is.")
    return data


def _save(language, data):
    """Written whole through a unique temporary file, tried again while Windows holds the file (review B #19)."""
    from app import anki_sync
    path = record_path(language)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    anki_sync._atomic_write_json(path, data, indent=1)


@contextlib.contextmanager
def _held(language, verb, wait=None, on_wait=None):
    """The known-words lock around a read-modify-write of the record (and KnownWord.json); raises when another
    program keeps it. Already held by this thread: nothing more to take. `on_wait(who)` (laptop round 8 #45: the
    press shows at once): called once, before the wait, when another program holds it now — `who` its own words for
    what it does ("Anki known-words sync") — so the window can say what the press waits for."""
    from app import anki_sync
    held, refused = None, None
    if on_wait is not None:
        held, refused = anki_sync.hold_known_words(language, verb, wait=0)
        if refused is not None:
            try:
                on_wait(((refused[1] or {}).get("verb")) or "another Surasura program")
            except Exception as e:                  # the window's call never stops the work
                print(f"Count as known in Anki: the wait's notice failed ({e}).")
            held, refused = None, None
    if held is None and refused is None:
        held, refused = anki_sync.hold_known_words(language, verb, wait=wait)
    if refused is not None:
        raise RuntimeError(refused[0])
    try:
        yield
    finally:
        if held is not None:
            held.release()


CHUNK = 150                 # cards or notes a request, as Junban asks: one huge request freezes Anki's window


def _chunked(ask, url, ids):
    out = []
    for at in range(0, len(ids), CHUNK):
        out.extend(ask(url, ids[at:at + CHUNK]) or [])
    return out


def _words_of(url, card_ids, fields, language, said=None):
    """[(word, card id, note id)] for the cards: their notes' words, read as the known-words sync reads them — note by
    note, so a word on two notes keeps both its cards (review B #12); asked 150 at a time (adversary B #18). `said` (a
    dict): filled {note id: [word, raw sentence]} for each kana card the sync would keep a sentence of
    (`anki_sync.kana_said`, KANA-KNOWN), from the same notesInfo read."""
    from app import anki_connect, anki_sync
    if not card_ids:
        return []
    info = _chunked(anki_connect.cards_info, url, list(card_ids))
    by_note = {}
    for card in info:
        by_note.setdefault(card.get("note"), []).append(card.get("cardId"))
    notes = _chunked(anki_connect.notes_info, url, [n for n in by_note if n is not None])
    result = anki_sync.SyncResult()
    out = []
    for note in notes:
        for term, note_id in anki_sync._terms_from_notes([note], fields, language, result):
            for card_id in by_note.get(note_id, ()):
                out.append((term, card_id, note_id))
        if said is not None and language == "ja" and note.get("noteId") is not None:
            pair = anki_sync.kana_said(note, fields, language)
            if pair:
                said[note["noteId"]] = pair
    return out


def read(language, url, decks, fields, settings, known=None):
    """One read, beside the known-words sync -> {"marked": [words newly known], "offered": n, "skipped": why or
    None, "news": whether the window has something to show}. The first read, and the first after the signal changed,
    only records an offer. `news` is the record's, not this read's: a Connect run that read first, in a process with
    no window, leaves the window its news (adversary B #3). `known`: the sync's `anki_sync.KnownFile` (one parse a
    sync), else the file is read here."""
    terms = signal(settings)
    q = query(terms, decks, settings)
    if q is None:
        with _held(language, "Count as known in Anki"):
            state = load(language)
            if state.get("terms"):          # off now: on again later is a first read (review B #20)
                state["terms"] = []
                _save(language, state)
        return {"marked": [], "offered": 0, "skipped": "off", "news": news(state)}
    from app import anki_connect
    if SIGNAL_WORD_ONLY:
        fields = list(fields or [])[:1]     # Auto ([]) is the first field already
    with _held(language, "Count as known in Anki"):
        state = load(language)
        ids = anki_connect.find_cards(url, q)
        scope = {"query": q, "profile": anki_connect.invoke("getActiveProfile", url)}
        seen = set(state.get("seen") or ())
        new = [c for c in ids if c not in seen]
        said = {}
        found = _words_of(url, new, fields, language, said)
        now = _now()
        out = {"marked": [], "offered": 0, "skipped": None, "news": False}
        if not state.get("read") or state.get("terms") != terms or state.get("scope") != scope:
            # first, or another signal, decks or Anki profile (#16; adversary B #1): an offer, never marks; a pending
            # offer keeps its cards (adversary B #17)
            if found:
                old = state.get("offer") or {}
                kept = [c for c in old.get("cards") or () if old.get("state") == "pending"]
                have = {c["card"] for c in kept} | set(state.get("declined") or ())   # declined: never again
                state["offer"] = {"state": "pending", "query": q,
                                  "cards": kept + [dict({"word": w, "card": c, "note": n},
                                                        **({"said": said[n]} if n in said else {}))
                                                   for w, c, n in found if c not in have]}
            elif (state.get("offer") or {}).get("state") == "pending":
                # nothing new, an offer still asked: its cards are checked again under the signal now when you
                # answer (`accept_offer`), never the one it was made under (Kantan-B3: the old default's plain
                # suspends never marked known by an old question)
                state["offer"] = dict(state["offer"], query=q)
            out["offered"] = len(found)
        elif found:
            out["marked"] = _mark(language, found, state, now, "signal", terms, known=known, said=said)
        seen_now = sorted(set(ids)) if ids or not seen else sorted(seen)    # an empty answer never empties `seen`
                                                                            # (adversary B #1c: a bad reply reads as [])
        if (found or not state.get("read") or state.get("terms") != terms or state.get("seen") != seen_now
                or state.get("scope") != scope):
            state.update(read=now, seen=seen_now, terms=terms, scope=scope)
            _save(language, state)      # nothing new, nothing written (charter S19)
        out["news"] = news(state)
        out["unshown"], out["offer"] = _unshown_count(state), _offer_pending(state)
        return out


def _unshown_count(state):
    return sum(1 for m in (state or {}).get("marked") or () if not m.get("shown") and not m.get("undone"))


def _offer_pending(state):
    offer = (state or {}).get("offer") or {}
    return offer.get("state") == "pending" and bool(offer.get("cards"))


def news(state):
    """Has the window something to show: words marked and not yet shown, or an offer not yet answered (shown until
    answered; the dashboard shows it once a session: intent keeper P2.4-B #5, #10)."""
    return bool(_unshown_count(state)) or _offer_pending(state)


def _mark(language, found, state, now, why, terms=None, known=None, said=None):
    """Append the words not yet known to KnownWord.json (append-only, the sync's lock) and record each -> words. A
    word already there by this signal's own entry (a record save that failed after it) is recorded as added, so undo
    still takes it out (review B #18). Only appends: the sync's recorded view of the file follows the write
    (`anki_sync.follow_known_write`), so the next sync stays a delta (DSA-SYNC). `said` ({note id: [word, raw
    sentence]}, `_words_of`'s): each marked kana card's sentence kept as the sync keeps a studied one's
    (`anki_sync.keep_signal_sentences`, KANA-KNOWN: the known words read its word there), known before or not."""
    from app import anki_sync
    with _held(language, "Count as known in Anki"):
        file = known if known is not None else anki_sync.KnownFile(language)
        data, words = file.read()
        known = set(file.keys())
        ours = {anki_sync._norm(w.get("dictForm", "")) for w in words or ()
                if isinstance(w, dict) and w.get("knownBy") == KNOWN_BY}
        added, entries = [], []
        for word, card, note in found:
            key = anki_sync._norm(word)
            fresh = key not in known
            if fresh:
                entry = anki_sync._entry(word, note, language, now)
                entry["knownBy"] = KNOWN_BY
                entries.append(entry)
                known.add(key)
            state.setdefault("marked", []).append({"word": word, "card": card, "note": note, "at": now,
                                                   "added": fresh or key in ours, "why": why, "shown": False,
                                                   "undone": None,
                                                   "terms": list(terms) if terms is not None else None})
            if fresh:
                added.append(word)
        kana = {n: said[n] for _w, _c, n in found if said and n in said}
        before_sig = anki_sync.known_signature(file.path) if entries or kana else None
        # the sentences first, an OSError raised as KnownWord.json's own would be (as the sync's `_keep_sentences`):
        # nothing is marked or seen, so the next read marks the card and keeps its sentence together — never a word
        # known for good with its sentence lost (a sentence kept for a word not known yet is read for no one)
        kept = anki_sync.keep_signal_sentences(language, kana)
        if entries:
            if data is None:
                data = anki_sync._fresh_file(entries)
            elif isinstance(data, list):
                data = data + entries
            else:
                data = dict(data)
                data["words"] = list(words) + entries
            file.write(data)
        if entries or kept:
            anki_sync.follow_known_write(language, before_sig)
        return added


def accept_offer(language, url=None, on_wait=None):
    """The one-time offer, accepted: the words of the cards signalled at the first read become known — only the cards
    that still carry the signal when you answer (asked of Anki with `url`; review B #14). `on_wait(who)`: called
    once when the known words are being written by another program now and the answer waits for it (#45)."""
    from app import anki_connect
    with _held(language, "Count as known in Anki", on_wait=on_wait):
        state = load(language)
        offer = state.get("offer") or {}
        if offer.get("state") != "pending":
            return []
        cards = offer.get("cards") or ()
        if url and offer.get("query") and cards:
            still = set(anki_connect.find_cards(url, offer["query"]))
            cards = [c for c in cards if c["card"] in still]
        found = [(c["word"], c["card"], c["note"]) for c in cards]
        said = {c["note"]: c["said"] for c in cards if isinstance(c.get("said"), list) and len(c["said"]) == 2}
        added = _mark(language, found, state, _now(), "offer", state.get("terms"), said=said) if found else []
        offer["state"] = "accepted"
        state["offer"] = offer
        _save(language, state)
        return added


def decline_offer(language):
    with _held(language, "Count as known in Anki"):
        state = load(language)
        offer = state.get("offer") or {}
        if offer.get("state") == "pending":
            offer["state"] = "declined"
            state["offer"] = offer
            state["declined"] = sorted(set(state.get("declined") or ()) | {c["card"] for c in offer.get("cards") or ()})
            _save(language, state)


def unshown(language, why="signal"):
    """The words marked known since the window last showed them: `why="signal"`, your suspensions (the summary's *You
    suspended N cards since …*) — never the offer's, which you answered yourself (review B #15); `why="offer"`, the
    offer's words you accepted, listed under their own heading with Undo (adversary B #9)."""
    return [m for m in load(language).get("marked") or ()
            if not m.get("shown") and not m.get("undone") and (m.get("why") == "offer") == (why == "offer")]


def mark_shown(language, words=None):
    """The entries of `words` (every one when None) marked shown — a word the window listed past its first 30 stays
    unshown and is listed next time (adversary B #9). Called on the window's worker, never its screen thread (intent
    keeper P2.4-B #4); never waits for the lock (another program writing: shown again next time)."""
    try:
        with _held(language, "Count as known in Anki", wait=0):
            state = load(language)
            fresh = [m for m in state.get("marked") or ()
                     if not m.get("shown") and (words is None or m.get("word") in words)]
            for m in fresh:
                m["shown"] = True
            if fresh:
                _save(language, state)
    except Exception as e:
        print(f"Count as known in Anki: not marked shown ({e})")


def undo(language, word, url, cards_too=True):
    """Undo one word: its cards un-suspended first if still suspended and `suspended` was part of the signal (read
    under Anki's writer, never while you review: adversary B #7, #10), then out of KnownWord.json only if this signal
    added it (a dated backup first) -> {"removed": bool, "unsuspended": [card ids]}. Anki closed or busy, or you're
    reviewing: raises with nothing changed; tried again after a later failure, the cards are back already (review B
    #13, #25). `cards_too=False`: the word only — the card stays as you left it, and Anki is never asked."""
    answer = undo_words(language, [word], url, cards_too=cards_too)
    return {"removed": bool(answer["removed"]), "unsuspended": answer["unsuspended"]}


def undo_words(language, words, url=None, cards_too=True, known=None):
    """`undo` for several words at once (the review loop's Undo of a sync, `review_loop.undo`, with
    `cards_too=False`): one read of the record and of KnownWord.json, one dated backup and one write for them all
    (DSA-SYNC: before, one of each per word) -> {"removed": [the words taken out], "unsuspended": [card ids]}.
    `known`: the caller's `anki_sync.KnownFile` (its one parse), else the file is read here. Raises as `undo`, with
    nothing changed."""
    from app import anki_connect, anki_sync
    from app.path_utils import backup_to_trash
    with _held(language, "Count as known in Anki (undo)"):
        state = load(language)
        wanted = set(words)
        mine = {}
        for m in state.get("marked") or ():             # one pass over the record, whatever the words
            if m.get("word") in wanted and not m.get("undone"):
                mine.setdefault(m["word"], []).append(m)
        if not mine:
            return {"removed": [], "unsuspended": []}
        cards = [m["card"] for ms in mine.values() for m in ms if cards_too and m.get("card") is not None
                 and "suspended" in (m["terms"] if m.get("terms") is not None else state.get("terms") or ())]
        back = []
        if cards:
            with anki_connect.writer("Count as known in Anki (undo)", wait=10.0):
                if anki_connect.reviewing(url):
                    raise RuntimeError(anki_connect.REVIEWING)
                info = anki_connect.cards_info(url, cards)
                back = [c.get("cardId") for c in info if c.get("queue") == -1]      # still suspended
                if back:
                    anki_connect.invoke("unsuspend", url, cards=back)
        removed = []
        keys = {anki_sync._norm(w) for w, ms in mine.items() if any(m.get("added") for m in ms)}
        if keys:
            known = known if known is not None else anki_sync.KnownFile(language)
            data, entries = known.read()

            def ours(w):
                return isinstance(w, dict) and w.get("knownBy") == KNOWN_BY and anki_sync._norm(
                    w.get("dictForm", "")) in keys
            gone = {anki_sync._norm(w.get("dictForm", "")) for w in entries or () if ours(w)}
            if entries is not None and gone:
                keep = [w for w in entries if not ours(w)]
                backup_to_trash(known.path)
                if isinstance(data, list):
                    data = keep
                else:
                    data = dict(data)
                    data["words"] = keep
                known.write(data)
                removed = [w for w in mine if anki_sync._norm(w) in gone]
        now = _now()
        for ms in mine.values():
            for m in ms:
                m["undone"] = now
        _save(language, state)
        return {"removed": removed, "unsuspended": back}
