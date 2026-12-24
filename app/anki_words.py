"""What Anki knows of the learner's words (Piyo-AK, 2026-11-14): each studied note of the decks the known-words sync
reads, as young or mature, how often it was forgotten (lapses), whether Anki tagged it a leech, how hard it is, and
whether it was first studied today — read live through AnkiConnect, read-only, in one request of searches.

Piyo's rounds practise from it (`practise`: the sources in SOURCES, `app/cli/mcp_server.py`), and the word hover is
the next reader (`word_states`). Like the young cards' sync (`anki_sync.sync_young`), nothing is rendered: no
cardsInfo, no search per card — each search names the notes with a card of one standing (Anki's `prop:lapses=n`,
`prop:ivl`, `prop:d`, `prop:ease`, `tag:leech`, `introduced:1`), so a note's standing is the searches it is found by,
and a note with two cards (recognition and production) is one note: its worst card for lapses and hardness, mature
only once every studied card is, learned today only when no card of it was studied before Anki's today — and a word
learned today only when no other note of it was either (Piyo-T). The word of a note is the known sync's
(`anki_sync._note_word`: the chosen word field, read as Junban reads a card), and two notes of one word count once.

Qt-free and Tk-free; no settings key of its own (the decks and fields are the known sync's, `anki_sync_decks` /
`anki_sync_fields`). Never writes Anki. `tests/test_anki_words.py`.
"""
import re
from dataclasses import dataclass

from app import anki_connect, anki_sync
from app.anki_connect import AnkiError

MATURE_DAYS = anki_sync.MATURE_DAYS     # Anki's own line: a card is mature from a 21-day interval
LAPSES_MOST = 10                        # lapses are read 1 to 9 apiece, then "10 or more"
# How hard a card is, as tie-breaks among equal lapses (each a step that counts once): FSRS's difficulty (Anki's
# `prop:d`, 0 to 1; an Anki before FSRS refuses the search and it counts as none) or SM-2's ease (`prop:ease`).
HARD_D = (0.5, 0.6, 0.7, 0.8, 0.9)
HARD_EASE = (2.2, 1.9, 1.6)
# Today's new cards still waiting (`waiting_today`): read with cardsInfo only once a deck's new cards are this few,
# else narrowed first by position (Anki's `prop:pos`), in POSITION_STEPS steps a request
FEW_NEW = 300
POSITION_STEPS = 16
POSITION_MOST = 2 ** 31 - 1

# Where a round's words come from in Anki (Sonic's list, 2026-11-14: the names PROVISIONAL — a rename is one key here;
# every tool text, choice and message is made from this table): name -> `short`, the tools' words for it; `what`, the
# answer's words for those cards; `none`, why a round has none; `rule`, the line a round's brief gives the AI.
SOURCES = {
    "struggling": {"short": "the cards they struggle with in Anki: leeches first, then the most forgotten",
                   "what": "the learner's struggling Anki cards",
                   "none": "No card in the learner's Anki decks is a leech or has been forgotten yet",
                   "rule": "These are words the learner keeps forgetting in Anki: use each one more than once, in "
                           "easy sentences, so it sticks."},
    "today": {"short": "the words learned today: Anki's new cards today, studied or waiting",
              "what": "the learner's new cards of the day in Anki",
              "none": "Anki has no new card for the learner today",
              "rule": "These are the learner's new words of the day in Anki (studied_today: met there already, or "
                      "still waiting there today): use each one more than once."},
    "known": {"short": "the cards they know well (mature in Anki)",
              "what": "the learner's well-known Anki cards",
              "none": "No card in the learner's Anki decks is mature yet (a 21-day interval)",
              "rule": "These are words the learner knows well (mature in Anki): use them freely, as the round's frame."},
}


class NoDecks(ValueError):
    """No deck is chosen for the known-words sync in this language: there is nothing to read."""


class NoneStudied(ValueError):
    """The chosen decks hold no studied card at all: Anki open on another profile, or the decks renamed — never "you
    have none" (the young cards' sync reads it the same way, `anki_sync._young_notes`)."""


class NoWords(ValueError):
    """The source has cards, but none of them holds a word in the known sync's word field (the field chosen wrong)."""


@dataclass
class Standing:
    """One studied note's standing in Anki (its cards together)."""
    note_id: int
    leech: bool = False
    lapses: int = 0         # its most forgotten card's lapses (LAPSES_MOST for 10 or more)
    hard: int = 0           # how many of HARD_D / HARD_EASE's steps its hardest card is past
    young: bool = False     # a studied card under MATURE_DAYS
    mature: bool = False    # every studied card mature
    today: bool = False     # learned today: a card first studied today (Anki's `introduced:1`), none before it
    sentence: str = ""      # a kana card's sentence, its word read there (`anki_sync._note_sentence`; the ✓ chip)


def _terms(decks):
    terms = " OR ".join(f'deck:"{anki_connect.escape_query(d)}"' for d in anki_sync._clean_decks(decks))
    return f"({terms})"


def _searches(decks):
    """[(slot, query, needed)]: every search one read asks, in one `multi`. `needed`: a refused search fails the read
    (a missing one would rank wrongly); the others (FSRS's difficulty, `introduced:`) an older Anki may not know.
    Learned today is two searches: a card first studied today (`introduced:1`, Anki's own day — its rollover hour, never
    midnight or a clock of ours; a card put away since still counts), and the notes with a card studied before it
    (`-introduced:1`, a put-away card too: a new card never was) — Anki's `introduced:` is a card's, and a word whose
    recognition card was learned last week is no word learned today when its production card first comes up today."""
    studied = f"{_terms(decks)} -is:new -is:suspended"
    # a leech Anki suspended (its default leech action in older versions) is still a struggling card
    worked = f"{_terms(decks)} -is:new (-is:suspended OR tag:leech)"
    out = [("leech", f"{_terms(decks)} -is:new tag:leech", True)]
    out += [(("lapses", n), f"{worked} prop:lapses={n}", True) for n in range(1, LAPSES_MOST)]
    out.append((("lapses", LAPSES_MOST), f"{worked} prop:lapses>={LAPSES_MOST}", True))
    out += [(("hard", "d", d), f"{worked} prop:d>={d}", False) for d in HARD_D]
    out += [(("hard", "ease", e), f"{worked} prop:ease<{e}", True) for e in HARD_EASE]
    out.append(("young", f"{studied} prop:ivl<{MATURE_DAYS}", True))
    out.append(("mature", f"{studied} prop:ivl>={MATURE_DAYS}", True))
    out.append(("today", f"{_terms(decks)} -is:new introduced:1", False))
    out.append(("before", f"{_terms(decks)} -is:new -introduced:1", False))
    return out


@dataclass
class Reading:
    """One read of the decks: each studied note's Standing, whether Anki could say what was learned today, and the
    notes with a card studied before today (`before`: an older note of a word learned today makes it no new word)."""
    notes: dict
    today_known: bool = True
    before: frozenset = frozenset()


def read(url, decks):
    """Every studied note of `decks` (their subdecks too; never a deck outside them) with its Standing, in ONE request
    to Anki. Raises NoDecks without a deck, AnkiError when Anki is closed or a needed search fails."""
    if not anki_sync._clean_decks(decks):
        raise NoDecks("no Anki deck chosen")
    searches = _searches(decks)
    replies = list(anki_connect.multi([{"action": "findNotes", "params": {"query": q}} for _s, q, _n in searches],
                                      url or anki_connect.DEFAULT_URL)) + [None] * len(searches)
    notes, today_known = {}, True
    found = {}
    for (slot, _query, needed), reply in zip(searches, replies):
        ok = isinstance(reply, dict) and reply.get("error") is None and isinstance(reply.get("result"), list)
        if not ok:              # through `refusal`: a slot refused only while Anki is busy is marked busy
            refused = anki_connect.refusal("findNotes", (reply.get("error") if isinstance(reply, dict) else None)
                                           or "no answer")
            if needed or anki_connect.is_busy(refused):     # busy is busy, never "too old" (Piyo-T)
                raise refused
            if slot in ("today", "before"):     # either missing: today's words can't be told from older ones
                today_known = False
            continue
        found[slot] = set(anki_connect._int_ids(reply["result"]))

    def note(note_id):
        return notes.setdefault(note_id, Standing(note_id))
    for note_id in found.get("leech", ()):
        note(note_id).leech = True
    for n in range(1, LAPSES_MOST + 1):
        for note_id in found.get(("lapses", n), ()):
            note(note_id).lapses = max(note(note_id).lapses, n)
    for slot, ids in found.items():
        if isinstance(slot, tuple) and slot[0] == "hard":
            for note_id in ids:
                note(note_id).hard += 1
    for note_id in found.get("young", ()):
        note(note_id).young = True
    for note_id in found.get("mature", set()) - found.get("young", set()):
        note(note_id).mature = True
    before = frozenset(found.get("before", ())) if today_known else frozenset()
    if today_known:
        for note_id in found.get("today", set()) - before:
            note(note_id).today = True
    return Reading(notes, today_known, before)


def _first_by_position(url, base, need):
    """Card ids of `base`'s new cards, narrowed to the first `need` or more by position (Anki's `prop:pos<=n`), each
    request a `multi` of POSITION_STEPS; at most FEW_NEW once narrowed as far as positions allow. Raises AnkiError
    (a refused search too: an Anki without `prop:pos`)."""
    lo, hi, ids = 0, POSITION_MOST, None
    for _round in range(8):
        points = sorted({lo + (hi - lo) * k // POSITION_STEPS for k in range(1, POSITION_STEPS + 1)})
        replies = anki_connect.multi([{"action": "findCards", "params": {"query": f"{base} prop:pos<={p}"}}
                                      for p in points], url)
        found = []
        for p, reply in zip(points, replies):
            if not (isinstance(reply, dict) and reply.get("error") is None and isinstance(reply.get("result"), list)):
                raise anki_connect.refusal("findCards", (reply.get("error") if isinstance(reply, dict) else None)
                                           or "no answer")
            found.append((p, anki_connect._int_ids(reply["result"])))
        at = next((n for n, (_p, got) in enumerate(found) if len(got) >= need), len(found) - 1)
        ids = found[at][1]
        lo, hi = (found[at - 1][0] if at else lo), found[at][0]
        if len(ids) <= FEW_NEW or hi - lo <= POSITION_STEPS:
            break
    return ids or []


def waiting_today(url, decks, skip=()):
    """The note ids of the new cards Anki still shows today, in its queue order (Piyo, 2026-12-15: "today" had only
    the cards already studied — none at 0 of 12 done): per chosen deck (a deck inside another chosen one is read
    with it), its New cards a day (`getDeckConfig`) less its cards first studied today (`introduced:1`), that many of
    its new cards (not suspended or buried) by position, a note once (its siblings) and never one in `skip`. Reads
    only (never `getDeckStats`: AnkiConnect makes a deck it doesn't find). None when this Anki can't say (a search
    refused); AnkiError when it is closed or busy."""
    chosen = anki_sync._clean_decks(decks)
    have = set(anki_connect.deck_names(url))
    chosen = [d for d in chosen if d in have and not any(d.startswith(o + "::") for o in chosen if o != d)]
    out, taken = [], set(skip)
    for deck in chosen:
        config = anki_connect.invoke("getDeckConfig", url, deck=deck)
        new = config.get("new") if isinstance(config, dict) else None
        per_day = new.get("perDay") if isinstance(new, dict) else None
        if not isinstance(per_day, int) or isinstance(per_day, bool) or per_day <= 0:
            continue
        term = f'deck:"{anki_connect.escape_query(deck)}"'
        base = f"{term} is:new -is:suspended -is:buried"
        replies = anki_connect.multi([{"action": "findCards", "params": {"query": f"{term} introduced:1"}},
                                      {"action": "findCards", "params": {"query": base}}], url)
        lists = []
        for reply in replies:
            if not (isinstance(reply, dict) and reply.get("error") is None and isinstance(reply.get("result"), list)):
                refused = anki_connect.refusal("findCards", (reply.get("error") if isinstance(reply, dict) else None)
                                               or "no answer")
                if anki_connect.is_busy(refused):
                    raise refused
                return None
            lists.append(anki_connect._int_ids(reply["result"]))
        left = per_day - len(lists[0])
        ids = lists[1]
        if left <= 0 or not ids:
            continue
        if len(ids) > FEW_NEW:
            try:
                ids = _first_by_position(url, base, left * 2)       # two cards of a note: twice as many
            except AnkiError as e:
                if anki_connect.is_busy(e) or e.kind == "offline":
                    raise
                return None
        cards = sorted(anki_connect.cards_info(url, ids), key=lambda c: (c.get("due", 0), c.get("ord", 0)))
        for card in cards:
            note_id = card.get("note")
            if note_id in taken or not isinstance(note_id, int):
                continue
            taken.add(note_id)
            out.append(note_id)
            left -= 1
            if left <= 0:
                break
    return out


def coming(language, settings, days):
    """The new words of `days` days from Anki's today, in the order Anki will show them -> [[word, …], …], today first:
    today is the cards first studied today, topped up to New cards a day with those still waiting; each later day is
    the next New cards a day of the queue (not suspended or buried, by position), a word once; a note's second card
    takes a place of its own only where the deck doesn't bury it. From Junban's deck when it is one of the decks the
    known sync reads (the deck the learner's new words come in), else from all of those. Reads only. Raises NoDecks, or
    AnkiError (closed, busy, a search this Anki refuses, or a deck whose options show new cards in another order)."""
    from app import anki_deck_options
    url, decks, fields = _scope(settings, language)
    decks = anki_sync._clean_decks(decks)
    own = anki_deck_options.deck_for(settings)
    if own and any(own == d or own.startswith(d + "::") for d in decks):
        decks = [own]
    have = set(anki_connect.deck_names(url)) if decks else set()
    decks = [d for d in decks if d in have and not any(d.startswith(o + "::") for o in decks if o != d)]
    if not decks:
        raise NoDecks("no Anki deck chosen")
    blocks, taken = [[] for _ in range(days)], set()

    def notes_of(ids):
        cards = sorted(anki_connect.cards_info(url, ids), key=lambda c: (c.get("due", 0), c.get("ord", 0)))
        return [card["note"] for card in cards if isinstance(card.get("note"), int)]

    for deck in decks:
        config = anki_connect.invoke("getDeckConfig", url, deck=deck)
        new = config.get("new") if isinstance(config, dict) else None
        per_day = new.get("perDay") if isinstance(new, dict) else None
        if not isinstance(per_day, int) or isinstance(per_day, bool) or per_day <= 0:
            continue
        if config.get("newGatherPriority") in (2, 3, 4, 5) or config.get("newSortOrder") in (2, 3, 4):
            raise AnkiError(f"{deck} doesn't show its new cards by position. In its options, set New card gather order "
                            "to Ascending position and New card sort order to Order gathered.", kind="order")
        once = (lambda notes: list(dict.fromkeys(notes))) if new.get("bury", True) else list
        term = f'deck:"{anki_connect.escape_query(deck)}"'
        base = f"{term} is:new -is:suspended -is:buried"
        lists = []
        for reply in anki_connect.multi([{"action": "findCards", "params": {"query": q}}
                                         for q in (f"{term} introduced:1", base)], url):
            if not (isinstance(reply, dict) and reply.get("error") is None and isinstance(reply.get("result"), list)):
                raise anki_connect.refusal("findCards", (reply.get("error") if isinstance(reply, dict) else None)
                                           or "no answer")
            lists.append(anki_connect._int_ids(reply["result"]))
        studied, ids = once(notes_of(lists[0]))[:per_day], lists[1]
        if len(ids) > FEW_NEW:
            ids = _first_by_position(url, base, per_day * days * 2)      # two cards of a note: twice as many
        row = once(studied + notes_of(ids))
        for n in range(days):
            for note_id in row[n * per_day:(n + 1) * per_day]:
                if note_id not in taken:
                    taken.add(note_id)
                    blocks[n].append(note_id)
    every = [note_id for block in blocks for note_id in block]
    word_of = {note_id: word for word, note_id in words(url, every, fields, language, len(every))} if every else {}
    return [[word_of[n] for n in block if n in word_of] for block in blocks]


def ranked(reading, source):
    """The note ids `source` (SOURCES) practises, in its order: struggling — Anki's leeches first, then the most
    lapses, then the hardest, then the newest note; today — the notes learned today, the newest first; known —
    the mature notes (no leech), the newest first."""
    notes = reading.notes.values()
    if source == "struggling":
        picked = [s for s in notes if s.leech or s.lapses]
        return [s.note_id for s in sorted(picked, key=lambda s: (not s.leech, -s.lapses, -s.hard, -s.note_id))]
    if source == "today":
        return sorted((s.note_id for s in notes if s.today), reverse=True)
    if source == "known":
        return sorted((s.note_id for s in notes if s.mature and not s.leech), reverse=True)
    raise ValueError(f"no source {source!r}")


def words(url, note_ids, fields, language, limit, chunk=50):
    """[(word, note id)] of `note_ids` in their order, each word once (its first note), at most `limit`: notesInfo a
    chunk at a time, only as far as `limit` words need. A note with no usable word is passed over."""
    out, seen = [], set()
    note_ids = list(note_ids)
    for start in range(0, len(note_ids), max(1, chunk)):
        part = note_ids[start:start + chunk]
        by_id = {n.get("noteId"): n for n in anki_connect.notes_info(url, part)}
        for note_id in part:
            info = by_id.get(note_id)
            word = anki_sync._note_word(info, fields, language) if info else None
            if word and word not in seen:
                seen.add(word)
                out.append((word, note_id))
                if len(out) >= limit:
                    return out
    return out


def _scope(settings, language):
    decks = list(((settings or {}).get("anki_sync_decks") or {}).get(language) or [])
    fields = [str(f) for f in ((settings or {}).get("anki_sync_fields") or {}).get(language) or []]
    return anki_connect.address(settings or {}), decks, fields


def practise(language, source, limit, settings):
    """`source`'s words for a practice round, at most `limit`: [{"word", "note", "lapses", "leech"}], in its order
    (`ranked`); [] when the source has no card; None when the source is `today` and this Anki can't say (too old for
    `introduced:`). `today` is the day's new cards: those first studied today, then those Anki still shows today
    (`waiting_today`), each with `studied_today`. `today` drops a word another note of which was studied before today (a word mined twice): those
    notes' words are read only when today has a word. Raises NoDecks, NoneStudied (no studied card in the decks at
    all), NoWords (cards, but no word in any) or AnkiError (Anki closed, busy, a search refused)."""
    if source not in SOURCES:
        raise ValueError(f"no source {source!r}")
    url, decks, fields = _scope(settings, language)
    reading = read(url, decks)
    if not reading.notes:
        raise NoneStudied("no studied card in the chosen decks")
    if source == "today" and not reading.today_known:
        return None
    note_ids = ranked(reading, source)
    studied = set(note_ids)
    if source == "today":                   # every word of today's few notes, then those still waiting today; then
        found = words(url, note_ids, fields, language, len(note_ids))     # those older notes say again
        waiting = waiting_today(url, decks, skip=set(note_ids) | set(reading.before))
        if waiting:
            have = {word for word, _note in found}
            found += [(w, n) for w, n in words(url, waiting, fields, language, len(waiting)) if w not in have]
        if found and reading.before:
            older = {word for word, _note in words(url, sorted(reading.before), fields, language, len(reading.before),
                                                   chunk=250)}
            found = [(word, note_id) for word, note_id in found if word not in older]
            if not found:
                return []
        found = found[:limit]
    else:
        found = words(url, note_ids, fields, language, limit)
    if note_ids and not found:
        raise NoWords("no word in the cards' word field")
    out = []
    for word, note_id in found:
        standing = reading.notes.get(note_id) or Standing(note_id)     # a card still waiting: never studied
        row = {"word": word, "note": note_id, "lapses": standing.lapses, "leech": standing.leech}
        if source == "today":
            row["studied_today"] = note_id in studied
        out.append(row)
    return out


def named(language, wanted, settings):
    """[(word, note id)] for each of `wanted` that is a card in the chosen decks, studied or not (a new card too), in
    the order given; a word with no card there is left out. One search for every word (in any field; the word field
    then decides, as `words` reads it), then the found notes' words. Raises NoDecks or AnkiError."""
    url, decks, fields = _scope(settings, language)
    if not anki_sync._clean_decks(decks):
        raise NoDecks("no Anki deck chosen")
    wanted = [str(w) for w in wanted]
    if not wanted:
        return []
    terms = " OR ".join(f'"{anki_connect.escape_query(w)}"' for w in wanted)
    ids = anki_connect.find_notes(url or anki_connect.DEFAULT_URL, f"{_terms(decks)} ({terms})")
    have = dict(words(url, ids, fields, language, len(ids))) if ids else {}
    rest = [w for w in wanted if w not in have]
    if rest:                            # a word field with furigana (食[た]べる, <ruby>) never holds the word as it is
        between = r"(<rt>[^<]*</rt>|<[^>]*>|\[[^\]]*\]| )*"
        terms = " OR ".join('"re:%s"' % between.join(re.escape(c) for c in w).replace('"', '\\"')
                            for w in rest)
        ids = anki_connect.find_notes(url or anki_connect.DEFAULT_URL, f"{_terms(decks)} ({terms})")
        have = {**(dict(words(url, ids, fields, language, len(ids))) if ids else {}), **have}
    return [(w, have[w]) for w in wanted if w in have]


def word_states(language, settings, url=None):
    """{word: Standing} of every studied note in the known sync's decks (a word's first note, its leech / lapses /
    hardness the worst of its notes, young if any is, mature only if every one is) — for the word hover. Reads every
    note's word (notesInfo in chunks), so it is a worker's call. Raises NoDecks or AnkiError."""
    scope_url, decks, fields = _scope(settings, language)
    url = url or scope_url
    reading = read(url, decks)
    out = {}
    ids = sorted(reading.notes, reverse=True)
    by_id = {n.get("noteId"): n for n in anki_connect.notes_info(url, ids)}
    for note_id in ids:
        info = by_id.get(note_id)
        word = anki_sync._note_word(info, fields, language) if info else None
        if not word:
            continue
        s = reading.notes[note_id]
        have = out.get(word)
        if have is None:
            out[word] = Standing(note_id, s.leech, s.lapses, s.hard, s.young, s.mature, s.today,
                                 anki_sync._note_sentence(info, word, language))
        else:
            have.leech, have.lapses, have.hard = have.leech or s.leech, max(have.lapses, s.lapses), max(have.hard, s.hard)
            have.young, have.mature, have.today = have.young or s.young, have.mature and s.mature, have.today or s.today
    return out
