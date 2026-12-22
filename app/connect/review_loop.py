"""The review loop's reader (Kyou-LR, 3.0.18; the loop's wave 2, lane 1; design: the window track's WL notes, the
moves ruled 2026-11-20 — WL-36, WL-46, WL-46b).

The learner answers a card on their phone with one of three moves, each *suspend, plus why*:

    ✓ Known   Suspend + Mark (or the signal they chose: *Count as known in Anki*, `known_from_anki`; WL-12)
    ⇄ Swap    Green flag (flag:3), suspended or not    a better sentence, please: the word stays one to learn
    ✕ Ignore  Suspend + Red flag (flag:1)      not a word to learn

(Swap's and Ignore's flags are the learner's pick since Mado-LT, Settings' move cards: `move_flags`. **Green alone**
since SWAP-GREEN, 3.0.23 — Sonic 2026-12-02: a green flag on its own is Swap, and the card stays in reviews while it
waits; Suspend + Green still is. A red flag alone is no move: it only keeps its word out of the known words.)

A plain suspend means nothing; red and green never count as known, and win over every other state.

**Each known-words sync** (`anki_sync.sync_all` → `read_known_signal`, while Connect is on) reads them here, in the
sync's decks: Known first, as before (`known_signal.read`: its one-time offer, its record, `knownBy: anki-signal`),
then ONE `multi` of findCards for the two others (never a card Surasura suspended, nor a leech: `known_signal._never`
without its flags). A card newly carrying a move since the last read, per Anki profile, is read for its Word field's
word (`known_signal._words_of`, the word only), and:

- **Ignore** → the word on the Ignore list (`word_marks.apply(..., unknow=True)`, the list's own writer: its lock, its
  backups) — and, when another source counted it known already (a studied card the plain sync read before the flag:
  Kotoba-WS2's note a), its known entries turned not known (**the move rule**: an ignored word is no known word).
- **Swap** → the word Still learning (its known entries turned not known, the same rule; nothing when it wasn't known)
  and **a swap queued** (`app/connect/swap_queue.py`, the record Swap reads). When one word has both in one sync,
  Ignore wins (Swap never makes a card for an ignored word).
- **Known** after the loop moved that word before (a red card unflagged, then suspended and marked): the loop's mark
  is cleared, so the word is known and off the Ignore list.
- **A card's newest move wins** (red, later green: off the Ignore list, a swap queued). The list's own state machine
  does it (`word_marks`: the last mark wins).
- A swap card **taken back** (still in Anki, its Swap flag off) before Swap made its card: its entry dropped, and the
  word's Still learning the swap set cleared (`_back_words`, 2026-12-19: a word's studied card never counted again
  after a green flag came off) — only while the word is as the swap left it (Still learning: a mark the learner set
  while it waited reads as the swap's; any other mark stands), never with another swap of it waiting or made. Once
  per swap taken back (its card's record then carries `back`): a word an older reader left Still learning is put back
  at the next sync, and a Still learning set by hand after that stands. The clear is no move of the phone's: kept out
  of the sync's changes, Undo never re-marks it. A deleted card keeps its entry (the learner still wants the word).
- A swap made as a **new card the learner deleted** since, or **undone** once made, the old card back in reviews with no mark: the same clear,
  once (`_old_card_alone`, KNOWN-AGAIN-JOURNEY) — a studied card with no mark counts.
- **Only Swap flags put on after the update count** (SWAP-GREEN b): the first read with green alone, per Anki
  profile, and again whenever the Swap flag changes, reads the cards already carrying the flag **unsuspended** as an
  offer, never a swap (Suspend + Green ones were the move before too: read as always). The offer is *Needs you*'s
  one-time question (`accept_offer`: forgotten from `seen`, so the next read swaps those still flagged, its toast
  and Undo; `decline_offer`: never offered again), as Known's one-time offer is (`known_signal` § *The one-time
  offer*).

**Undo per sync** (`undo`): each read that moved something is one *sync* in the record (its id, the Known words, the
list changes with each word's state before): Undo puts each word back **while it is still as that sync left it**
(a later move of the same word stands), takes the Known words it marked out in one write
(`known_signal.undo_words(..., cards_too=False)`), and drops its waiting swaps; twice is nothing more. **No card is
ever touched** — no suspend, flag, tag, unsuspend or
delete — and Anki is only read (findCards, cardsInfo, notesInfo): so a review going on is never disturbed, and there is
nothing to hold for one (Haya-LD2's rule is for writers). An undone card stays read while it keeps its move (it isn't
moved again until it loses the move and gets it back).

**The payoff** (`read`'s `loop`: {"sync", "known", "swap", "ignored", "unknown"}) is the window's *From your phone*
toast with Undo — only when the phone sent something (WL-7).

The record: `<local data>/connect/review-loop-<lang>.json` (Connect's local data, never User Files), under the
known-words lock; one that exists but can't be read stops the read and is never written over. Standard library only;
Anki through `app/anki_connect` (loopback).
"""
import datetime
import json
import os
import time

from app.connect import known_signal, swap_queue

VERB = "The review loop"
IGNORE, SWAP = "ignore", "swap"
MOVES = (IGNORE, SWAP)
# Mado-LT (3.0.18): each move's flag is the learner's pick on Settings' move cards — Anki's flag numbers 1 … 7; red
# and green by default (WL-46 / 46b). Read only through `move_flags`.
FLAG_KEYS = {IGNORE: "loop_ignore_flag", SWAP: "loop_swap_flag"}
FLAG_DEFAULTS = {IGNORE: 1, SWAP: 3}    # Suspend + Red · Green (suspended or not)
KEEP_SYNCS = 30             # the newest syncs kept for Undo
HELD = "held"               # green alone's first read (b): the Swap cards already suspended, the move before it
PENDING, ACCEPTED, DECLINED = "pending", "accepted", "declined"     # the one-time offer's states (b)


def _flag(value):
    if isinstance(value, bool):
        return None
    try:
        n = int(value)
    except (TypeError, ValueError):
        return None
    return n if 1 <= n <= 7 and str(value).strip() == str(n) else None


def move_flags(settings):
    """{IGNORE: n, SWAP: m}: the flag (1 … 7) that, on a suspended card, means each move — the learner's pick
    (`loop_ignore_flag`, `loop_swap_flag`), else the default. A value that isn't a flag reads as its default; Swap on
    Ignore's flag reads as Swap's default (or, Ignore holding that one, Ignore's: one flag never means both). Every
    reader of the two moves asks here — this reader's searches, the known-words sync and Connect's Known signal (those
    two flags never count as known) and Settings' picks."""
    settings = settings or {}
    ignore = _flag(settings.get(FLAG_KEYS[IGNORE]))
    ignore = FLAG_DEFAULTS[IGNORE] if ignore is None else ignore
    swap = _flag(settings.get(FLAG_KEYS[SWAP]))
    if swap is None or swap == ignore:
        swap = FLAG_DEFAULTS[SWAP] if FLAG_DEFAULTS[SWAP] != ignore else FLAG_DEFAULTS[IGNORE]
    return {IGNORE: ignore, SWAP: swap}


def move_search(move, settings):
    """The search terms of a card carrying `move`: Ignore's flag on a suspended card; Swap's flag on any card
    (SWAP-GREEN a)."""
    flag = move_flags(settings)[move]
    return f"flag:{flag}" if move == SWAP else f"is:suspended flag:{flag}"


class Unreadable(RuntimeError):
    """The record exists but can't be read: nothing is written over it."""


def record_path(language):
    from app.path_utils import get_local_data_path
    return os.path.join(get_local_data_path(), "connect", f"review-loop-{language}.json")


def _now():
    return datetime.datetime.now().isoformat(timespec="seconds")


def load(language):
    try:
        with open(record_path(language), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise Unreadable(f"The review loop's record can't be read ({e}); it was left as it is.") from None
    if not isinstance(data, dict):
        raise Unreadable("The review loop's record isn't what it should be; it was left as it is.")
    return data


def _save(language, data):
    from app import anki_sync
    os.makedirs(os.path.dirname(record_path(language)), exist_ok=True)
    anki_sync._atomic_write_json(record_path(language), data, indent=1)


def query(move, decks, settings=None):
    """The search for the cards carrying `move` in `decks` (never one Surasura suspended, never a leech), or None."""
    if not decks:
        return None
    from app import anki_connect
    scope = " OR ".join(f'deck:"{anki_connect.escape_query(d)}"' for d in dict.fromkeys(decks))
    never = [t for t in known_signal._never(settings) if not t.startswith("-flag:")]
    return f"({scope}) {move_search(move, settings)} " + " ".join(never)


def _found(url, queries):
    """{move: set of card ids} in ONE request; raises AnkiError when a slot fails (nothing is read this time)."""
    from app import anki_connect
    from app.anki_connect import AnkiError
    replies = list(anki_connect.multi([{"action": "findCards", "params": {"query": q}} for q in queries.values()],
                                      url) or [])
    out = {}
    for move, reply in zip(queries, replies + [None] * len(queries)):
        if not isinstance(reply, dict) or reply.get("error") is not None or not isinstance(reply.get("result"), list):
            error = reply.get("error") if isinstance(reply, dict) else None
            raise AnkiError(f"Anki could not search your decks: {error or 'no answer'}", kind="action")
        out[move] = set(anki_connect._int_ids(reply["result"]))
    return out


def _ints(values):
    out = set()
    for v in values or ():
        try:
            out.add(int(v))
        except (TypeError, ValueError):
            continue
    return out


def read(language, url, decks, fields, settings, known=None):
    """One read, beside the known-words sync -> `known_signal.read`'s answer, plus `loop`: the payoff
    ({"sync": its id, "known": n, "swap": n, "ignored": n, "unknown": n known words taken out}) when the phone sent
    something, else None (and `loop_error` when the moves couldn't be read or written this time). `known`: the sync's
    `anki_sync.KnownFile`: Known's mark, the lists' states and write and the read-back read its one parse (DSA-SYNC)."""
    from app import anki_sync
    known = known if known is not None else anki_sync.KnownFile(language)
    out = dict(known_signal.read(language, url, decks, fields, settings, known=known) or {})
    out["loop"] = None
    queries = {m: query(m, decks, settings) for m in MOVES}
    if not decks:
        return out
    from app import anki_connect
    from app.services import word_marks
    if known_signal.SIGNAL_WORD_ONLY:
        fields = list(fields or [])[:1]
    with known_signal._held(language, VERB):
        try:
            state = load(language)
        except Unreadable as e:                 # left as it is (never written over); the Known words stand
            out["loop_error"] = str(e)
            return out
        try:
            profile = str(anki_connect.invoke("getActiveProfile", url) or "")
            flag = move_flags(settings)[SWAP]
            first = (state.get("green") or {}).get(profile) != flag     # green alone's first read (b): this profile,
            if first:                                                   # this flag — the move's cards before it,
                queries[HELD] = f"{queries[SWAP]} is:suspended"         # in the same request
            found = _found(url, queries)
            held = found.pop(HELD, None)
            seen_all = state.setdefault("seen", {})
            seen = {m: _ints((seen_all.get(profile) or {}).get(m)) for m in MOVES}
            new = {m: sorted(found[m] - seen[m]) for m in MOVES}
            offered, aside = [], set()
            if held is not None:            # flagged before the update, unsuspended: asked once, never swapped (b);
                aside = set(new[SWAP]) - held   # never offered: one declined, or one a move read before (swapped)
                skip = _ints(state.get("declined")) | {c for c in aside if str(c) in (state.get("cards") or {})}
                offered = sorted(aside - skip)
                new[SWAP] = [c for c in new[SWAP] if c in held]
            move_of = {c: m for m in MOVES for c in new[m]}
            words = known_signal._words_of(url, new[IGNORE] + new[SWAP] + offered, fields, language) \
                if move_of or offered else []
            offer_words = [t for t in words if t[1] not in move_of]
            words = [t for t in words if t[1] in move_of]
            back = _taken_back(language, url, seen[SWAP] - found[SWAP],     # every Anki read before any write
                               move_flags(settings)[SWAP])
            alone = _old_card_alone(language, url, flag, known)
        except anki_connect.AnkiError as e:     # Anki closed or busy mid-read: the Known words stand, the rest waits
            out["loop_error"] = str(e)
            return out
        sync = str(int(time.time() * 1000))
        cards = state.setdefault("cards", {})
        # Known after a move of the loop's: the loop's own mark cleared (known, and off the Ignore list) — only while
        # the word is as a loop move left it (Ignore: "ignore", Swap: "learning"), never a mark made by hand since
        set_by = {}
        for r in cards.values():
            if not r.get("undone") and r.get("move") in MOVES:
                set_by.setdefault(r.get("word"), set()).add("ignore" if r["move"] == IGNORE else "learning")
        known_words = list(out.get("marked") or ())
        loop_known = [w for w in known_words if w in set_by]
        # A swap taken back: its Still learning cleared once, while the word is as it left it — the swap's card record
        # then carries `back` (this sync), so a Still learning the learner sets by hand later stands (ADAPT-1097)
        swapped_now = {w for w, c, _n in words if move_of.get(c) == SWAP}
        back_cards = {w: c for w, c in _back_words(language, back) + alone
                      if w not in swapped_now and _swap_record(cards, w, c)}
        back_words = [w for w in back_cards if w not in loop_known]    # vet: ok — one sync's few Known moves
        now = word_marks.states(language, loop_known + back_words, known=known) if loop_known or back_words else {}
        marks = [(w, None) for w in loop_known if now.get(w) in set_by[w]]
        cleared = {w for w in back_words if now.get(w) == "learning"}      # no move of the phone's: kept out of
        marks += [(w, None) for w in back_words if w in cleared]            # `changes`, so Undo never re-marks it
        marks += [(w, "learning") for w, c, _n in words if move_of.get(c) == SWAP]
        marks += [(w, "ignore") for w, c, _n in words if move_of.get(c) == IGNORE]    # last: Ignore wins
        changes, known_before = [], set()
        if marks:
            try:
                known.read()
                known_before = known.keys()
            except anki_sync._KnownFileError:
                pass                                        # word_marks says why below, writing nothing
            done = word_marks.apply(language, marks, undoable=False, unknow=True, known=known)
            if done.error is not None:
                out["loop_error"] = done.error              # nothing written: read again at the next sync
                return out
            # as Undo will read it (a Still learning with nothing turned reads None)
            read_back = word_marks.states(language, [w for w, _b, _a in done.done], known=known)
            changes = [{"word": w, "before": b, "mark": a, "after": read_back.get(w)} for w, b, a in done.done
                       if not (a is None and w in cleared)]
        for w, c in back_cards.items():
            cards[str(c)]["back"] = sync
        ignored = sorted({w for w, c, _n in words if move_of.get(c) == IGNORE})
        queued = []
        try:
            for w, c, n in words:
                if move_of.get(c) == SWAP and w not in ignored and swap_queue.add(language, w, c, n, sync) is not None:
                    queued.append(w)
            swap_queue.drop_cards(language, back, "taken back")
        except (swap_queue.Unreadable, RuntimeError) as e:  # the lists stand (recorded below, with their Undo); the
            out["loop_error"] = str(e)                       # swaps are queued at the next read (`seen` keeps them new)
            new[SWAP] = [c for c in new[SWAP] if c not in {cc for w, cc, _n in words if w not in queued}]
        for w, c, n in words:
            cards[str(c)] = {"move": move_of.get(c), "word": w, "note": n, "sync": sync, "at": _now()}
        unknown = sum(1 for c in changes if c["mark"] in (IGNORE, "learning")
                      and word_marks._norm(c["word"]) in known_before)     # known words the move rule took out
        payoff = {"sync": sync, "known": len(known_words), "swap": len(set(queued)),
                  "ignored": len({c["word"] for c in changes if c["after"] == IGNORE}), "unknown": unknown}
        moved = payoff["known"] or payoff["swap"] or payoff["ignored"]
        if moved:
            syncs = state.setdefault("syncs", [])
            syncs.append({"id": sync, "at": _now(), "known": known_words, "changes": changes,
                          "swaps": sorted(set(queued)), "undone": None})
            del syncs[:-KEEP_SYNCS]
            out["loop"] = payoff
        now_seen = {m: sorted(found[m]) for m in MOVES}
        if out.get("loop_error"):                           # a swap not queued stays new for the next read
            now_seen[SWAP] = sorted(set(now_seen[SWAP]) - (set(found[SWAP]) - seen[SWAP] - set(new[SWAP]) - aside))
        if held is not None:
            state.setdefault("green", {})[profile] = flag
            if offer_words:
                _offer(state, profile, flag, offer_words)
        if moved or words or back_cards or held is not None or seen_all.get(profile) != now_seen:
            seen_all[profile] = now_seen
            state["read"] = _now()
            _save(language, state)          # nothing new, nothing written (charter S19)
        return out


def _swap_record(cards, word, card):
    """The loop's record says this card's Swap move set the word's Still learning and its take-back isn't cleared yet:
    a record of `card` for `word`, move Swap, not undone, no `back`."""
    r = cards.get(str(card))
    return isinstance(r, dict) and r.get("move") == SWAP and r.get("word") == word and not r.get("undone") \
        and not r.get("back")


def _back_words(language, back):
    """The words whose newest swap was taken back -> [(word, its old card)]: an entry dropped "taken back", or a waiting
    one whose old card is in `back` (taken back in this sync, dropped below); never a word with a swap still waiting or
    made. [] when the queue can't be read (nothing cleared: the next sync asks again)."""
    try:
        entries = swap_queue.load(language)
    except swap_queue.Unreadable:
        return []
    newest = {}
    for e in entries:                                   # oldest first: the last a word's newest
        newest[e.get("word")] = e
    return [(w, e.get("card")) for w, e in newest.items() if w and (
        (e.get("state") == swap_queue.DROPPED and e.get("why") == "taken back")
        or (e.get("state") == swap_queue.WAITING and e.get("card") in back))]


def _old_card_alone(language, url, flag, known):
    """KNOWN-AGAIN-JOURNEY: the words whose newest swap made a new card the learner has deleted since, or was undone once
    made, the old card back in reviews with no mark (not suspended, no Swap flag `flag`) -> [(word, its old card)]. A
    studied card with no mark counts, so the swap's own Still learning is over, as one taken back; one set after the
    swap was made is the learner's. Asks Anki only while a word is still learning from such a swap. [] when a file can't
    be read."""
    from app import anki_connect, anki_sync
    newest = {}
    try:
        for e in swap_queue.load(language):             # oldest first, as `_back_words`
            newest[e.get("word")] = e
        held = anki_sync.turned_since(known.read()[1] or [])
    except (swap_queue.Unreadable, anki_sync._KnownFileError):
        return []
    made = {}
    for w, e in newest.items():
        since = held.get(anki_sync._norm(w))
        if not w or since is None:
            continue
        try:
            new, at = int(e["made"]["note"]), datetime.datetime.fromisoformat(e["made"]["at"]).timestamp() * 1000
        except (KeyError, TypeError, ValueError, OSError):
            continue
        if since < at + 1000:                           # (`at` is kept to the second)
            made[w] = (e.get("card"), None if e.get("state") == swap_queue.UNDONE else new)
    if not made:
        return []
    asked = sorted({n for _c, n in made.values() if n is not None})
    there = set(anki_connect.find_notes(url, "nid:" + ",".join(str(n) for n in asked))) if asked else set()
    left = {c: w for w, (c, n) in made.items() if n not in there}
    infos = known_signal._chunked(anki_connect.cards_info, url, sorted(left)) if left else ()
    return [(left[c["cardId"]], c["cardId"]) for c in infos if isinstance(c, dict) and c.get("cardId") in left
            and c.get("queue") != -1 and c.get("flags") != flag and c.get("type") != 0]


def _taken_back(language, url, gone, flag=FLAG_DEFAULTS[SWAP]):
    """The waiting swap cards gone from the search that the learner took back -> their ids: still in Anki and no longer
    carrying Swap's flag `flag` (cardsInfo's `flags`; green, 3, by default — suspended or not since SWAP-GREEN d). A
    deleted card (cardsInfo has nothing for it), or one that only left the search (a leech, Surasura's own tag, another
    deck) while still carrying that flag, keeps its entry; a card whose answer lacks the field too. (Mado-LT: Swap's
    flag changed in Settings, a card waiting with the old one reads as taken back — PROVISIONAL, the register's For
    Sonic.)"""
    if not gone:
        return set()
    try:
        waiting = {s.get("card") for s in swap_queue.waiting(language)}
    except swap_queue.Unreadable as e:
        print(f"The review loop: {e}")
        return set()
    ask = sorted(c for c in gone if c in waiting)
    if not ask:
        return set()
    from app import anki_connect
    back = set()
    for c in known_signal._chunked(anki_connect.cards_info, url, ask):
        if not isinstance(c, dict) or c.get("cardId") is None or "flags" not in c:
            continue
        if c.get("flags") != flag:
            back.add(c["cardId"])
    return back


# --- the one-time offer (SWAP-GREEN b): cards already carrying the Swap flag, unsuspended, at its first read ------ #
def _offer(state, profile, flag, found):
    """The cards found at a first read kept as the offer (pending); a pending offer of this profile keeps its cards."""
    old = state.get("offer") or {}             # each card with its Anki profile (card ids are a profile's own); a
    kept = [c for c in old.get("cards") or () if old.get("state") == PENDING and isinstance(c, dict)]   # pending
    have = {(c.get("profile", old.get("profile")), c.get("card")) for c in kept}       # offer keeps its cards
    state["offer"] = {"state": PENDING, "profile": profile, "flag": flag, "at": _now(),
                      "cards": kept + [{"word": w, "card": c, "note": n, "profile": profile} for w, c, n in found
                                       if (profile, c) not in have]}


def offer(language):
    """The one-time offer still to answer -> {"cards": n, "flag": its flag, "ids": [card ids]}, or None (none, an
    answered or empty one, a record that can't be read). Read-only."""
    try:
        state = load(language)
    except Unreadable:
        return None
    got = state.get("offer") or {}
    cards = [c for c in got.get("cards") or () if isinstance(c, dict)]
    if got.get("state") != PENDING or not cards:
        return None
    return {"cards": len(cards), "flag": got.get("flag"), "ids": sorted(str(c.get("card")) for c in cards)}


def accept_offer(language):
    """*Swap them*: the offer's cards forgotten from `seen`, so the next read (the sync the window asks at once) swaps
    each one still carrying the flag through the one read path (its toast, its Undo); a card read as a move since
    stays read -> how many cards were asked for (0: nothing pending)."""
    with known_signal._held(language, f"{VERB} (swap them)"):
        state = load(language)
        got = state.get("offer") or {}
        if got.get("state") != PENDING:
            return 0
        read = _ints((state.get("cards") or {}).keys())
        by_profile = {}
        for c in got.get("cards") or ():
            if isinstance(c, dict):
                by_profile.setdefault(c.get("profile", got.get("profile")), set()).update(_ints([c.get("card")]))
        asked = 0
        for profile, cards in by_profile.items():
            mine = (state.get("seen") or {}).get(profile)
            if isinstance(mine, dict):
                mine[SWAP] = sorted(_ints(mine.get(SWAP)) - (cards - read))
            asked += len(cards - read)
        got.update(state=ACCEPTED, answered=_now())
        state["offer"] = got
        _save(language, state)
        return asked


def decline_offer(language):
    """*Leave them*: the offer answered; its cards are never offered again (a changed flag included)."""
    with known_signal._held(language, f"{VERB} (leave them)"):
        state = load(language)
        got = state.get("offer") or {}
        if got.get("state") != PENDING:
            return
        got.update(state=DECLINED, answered=_now())
        state["offer"] = got
        state["declined"] = sorted(_ints(state.get("declined")) |
                                   _ints(c.get("card") for c in got.get("cards") or () if isinstance(c, dict)))
        _save(language, state)


def syncs(language):
    """The syncs kept for Undo, newest last."""
    return list(load(language).get("syncs") or ())


def undo(language, sync_id):
    """One sync's moves undone (see the module docstring) -> {"undone": bool, "words": [words put back], "kept":
    [words a later move changed since, left as they are]}. Raises when the known words are being written by another
    program, or a list can't be written: nothing changed then (the next press asks again)."""
    from app.services import word_marks
    with known_signal._held(language, f"{VERB} (undo)"):
        state = load(language)
        sync = next((s for s in state.get("syncs") or () if s.get("id") == sync_id), None)
        if sync is None or sync.get("undone"):
            return {"undone": False, "words": [], "kept": []}
        changes = list(sync.get("changes") or ())
        syncs = list(state.get("syncs") or ())
        later = [s for s in syncs[syncs.index(sync) + 1:] if isinstance(s, dict) and not s.get("undone")]
        moved_since = {c.get("word") for s in later for c in s.get("changes") or () if isinstance(c, dict)}
        known_since = {w for s in later for w in s.get("known") or ()}
        from app import anki_sync
        known = anki_sync.KnownFile(language)       # one parse for the lists' Undo and the Known words' (DSA-SYNC)
        now = word_marks.states(language, [c["word"] for c in changes], known=known)
        back = [(c["word"], c["before"]) for c in reversed(changes)          # a word a later sync moved again
                if now.get(c["word"]) == c["after"] and c["word"] not in moved_since]   # (to the same state too)
        kept = [c["word"] for c in changes if now.get(c["word"]) != c["after"] or c["word"] in moved_since]
        if back:
            done = word_marks.apply(language, back, undoable=False, unknow=True, known=known)   # an Ignore put back
            if done.error is not None:                                    # is the loop's: no known word
                raise RuntimeError(done.error)
        marked = [w for w in sync.get("known") or () if w not in known_since]
        if marked:                                  # one write for them all, never one a word (DSA-SYNC)
            known_signal.undo_words(language, marked, None, cards_too=False, known=known)
        swap_queue.drop_sync(language, sync_id, "undone")
        stamp = _now()
        for record in (state.get("cards") or {}).values():
            if record.get("sync") == sync_id:
                record["undone"] = stamp
        sync["undone"] = stamp
        _save(language, state)
        words = [w for w, _b in back] + list(sync.get("known") or ()) + list(sync.get("swaps") or ())
        return {"undone": True, "words": list(dict.fromkeys(words)), "kept": kept}


# --- Send report (SEND-EASY, 3.0.19): the cards the learner didn't want ------------------------------------------- #
BY_FLAG, BY_DELETED = "flag", "deleted"


def for_report(language, sent=None, newest=200):
    """The cards the learner didn't want, for Send report's zip -> [(id, why, card)], newest first, at most `newest`
    (the flagged sentences' cap, `flags.MAX_LINES`). `card` is exactly what `connect/not_wanted.json` holds for it:
    `word`, `sentence` (the card's, plain text, or None where this PC has none), `why` (`ignore` · `known`), `by`
    (`flag`: Suspend + the Ignore flag, read by this loop · `deleted`: a deleted card's answer) and `at` (when). Never a
    card's or note's id.

    **Read only, from the one record of each:** this loop's record (`cards`: an Ignore move whose sync wasn't undone)
    and the deleted-card look's rows in Connect's ledger (`deleted.report_rows`: answered Known or Ignore; its other
    answers go already, as a flagged sentence or a swap) — the ledger also for a red card's sentence, where Connect
    made that card (Send report never reads Anki). `sent` ({id: why}: Send report's own record) leaves out a card sent
    as it is now. Raises Unreadable (this record can't be read); a ledger that can't be read now leaves the deleted
    cards out and the red cards' sentences None."""
    from app.connect import deleted, swap
    sent = dict(sent or {})
    cards = load(language).get("cards")
    red = [(str(c), r) for c, r in (cards.items() if isinstance(cards, dict) else ())
           if isinstance(r, dict) and r.get("move") == IGNORE and not r.get("undone") and r.get("word")
           and isinstance(r["word"], str)]
    try:
        rows, sentences = deleted.report_rows(language, [r.get("note") for _c, r in red])
    except Exception:
        import logging
        logging.getLogger("surasura-cli").info("The review loop: the ledger couldn't be read for Send report",
                                               exc_info=True)
        rows, sentences = [], {}
    out = []
    for c, r in red:
        line = swap._report_text(sentences.get(deleted._int(r.get("note"))))
        out.append((f"r:{c}", IGNORE, {"word": r["word"], "sentence": line, "why": IGNORE, "by": BY_FLAG,
                                       "at": r.get("at")}))
    out += [(f"d:{row['note_id']}", row["why"], {"word": row["word"], "sentence": swap._report_text(row["sentence"]),
                                                 "why": row["why"], "by": BY_DELETED,
                                                 "at": swap._report_time(row["why_at"])}) for row in rows]
    out = [x for x in out if sent.get(x[0]) != x[1]]
    out.sort(key=lambda x: str(x[2]["at"] or ""), reverse=True)
    return out[:max(0, int(newest))]


def report_bytes(language, cards):
    """`connect/not_wanted.json`'s bytes for `cards` (`for_report`'s third parts), UTF-8."""
    from app.connect import swap
    return json.dumps({"format": swap.REPORT_FORMAT, "language": language, "cards": list(cards)}, ensure_ascii=False,
                      indent=1).encode("utf-8")
