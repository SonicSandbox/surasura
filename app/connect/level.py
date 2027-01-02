"""The level raise (P2.2 row 2.2.6; HC-N38 / N53; P1.5 06-edges E23) — since TOP-UP (3.0.21, Sonic § 114: "We should
be able to mine from them") a raise **tops up the episodes already mined**, under the cap.

When the list gains words — the level raised by hand, automatic rarity moving it, new content, a re-Generate — each
episode Connect has already mined and that is still ahead of you gets a `level` job naming only its **newly listed**
words (`TOP_UP`, its source): the same cap and the same order as a first mining — the cap's window holds it
(`runner._full`: it carries no ask; placed by its own words, `Steps._job_rank`), the soonest episode first (the top 20,
then the rest of Current and Goal, `library.ahead`, as `runner._ordered` runs them), *Mine only episodes I've
pre-studied* holds it as any of Connect's own picks (`runner.held_by_prestudy`). Only a word with no card anywhere: a
word Connect ever made from any episode or show (`library.made_words_all`, a deleted card's too: G1.3-4) is never
named, and the job's pick still skips a word any card holds by then (the known-words sync's carded set) — never a
second card for a word, never an existing card touched. A watched episode, or one taken out of the learning order,
gets none (`wants`); an episode never mined gets none either (its first mining reads the list as it is now).

Until 3.0.17 a raise queued such a job for every mined episode with no cap's window; Kantan-MO (3.0.18) then mined
none again (the newly listed words joined the study order only, so a word met only in mined episodes was never carded:
a tester's Dungeon Meshi episodes at 15–42 *new* each, 2026-11-28). The window is what keeps a move to Rare from
mining a lot at once: past it the jobs wait until you study (`Your N cards are waiting`).

**The press** (`actions.top_up`, *Mine the new words* on a mined episode's ⋯ and its show's): the same rule at once —
`new_words`, the episode's listed words no card holds and Connect never made (a card you deleted is never remade:
*Mine again* does that), read against the whole list rather than one raise's new words, so an episode whose words
joined while no top-up was queued (3.0.18–3.0.20 recorded those raises) is reached too. One rule, two triggers; the
job carries the press's time, so it goes first and past the cap as any press does (Sonic's M-3 A).

Lowering the level mines nothing (N38: the words that left keep their cards). Either way the deck is re-sorted
(`resort_due`, paid by the runner's ordering step, P2.4): the list's words moved.

**New files:** a new episode placed on top is mined before its Generate, from the re-plan's list (`replan`'s
"new-files"); the Generate after mining then lists words only that episode brought. Those episodes (`Ledger.
mark_new_files`, taken here) get their newly listed words as `NEW_FILES` jobs, as P4.1 C5 built it.

- **Newly listed** = the list's keys now (`(Word, Reading)`: the pick's identity) minus the keys of the list Connect
  last looked at (the ledger's `listed`). The first look records the list (✅ G1.1-2: from the moment Connect is on,
  never your history); switched on again, `forget` makes the next look a first look. A look at the same run signature
  does nothing.

Pure apart from the ledger and the store it is handed; the caller reads the list under `results`
(`app/cli/connect_verbs.py`). Light: the standard library only.
"""
import os
import time

from app.connect import library
from app.connect.ledger import Ledger


# A level job for an episode mined before its own Generate (new files): kept by the runner, unlike a raise's
NEW_FILES = "new-files"
# Kantan-SD: a level job for a word whose best sentence is in this episode (the sentence dial's Best, `runner._best`)
# — kept by the runner, watched or finished too (the context you remember is why it was chosen)
BEST = "best-sentence"
# TOP-UP (3.0.21, Sonic § 114): an episode already mined, its newly listed words no card holds (a raise, new content,
# a re-Generate) — with the press's time: *Mine the new words*
TOP_UP = "top-up"
# ... and the press's own (`actions.top_up`): its `asked_at` is the press's, never a store ask the inbox would undo —
# so a *Mine again* undone on an episode whose automatic top-up it moved first puts that one back in its place
TOP_UP_PRESS = "top-up-press"
TOP_UPS = (TOP_UP, TOP_UP_PRESS)
# MINE-STUDIED (3.0.29): an episode never mined, its first mining asked for by its pre-studied mark
PRESTUDIED = "prestudied"
MARKS_BACK_DAYS = 7     # the first look at the marks asks for these last days' alone, never for every old one (PROVISIONAL)
KEPT = (NEW_FILES, BEST) + TOP_UPS


def check(store, language, listed, signature, file_words, ledger=None, waiting=None):
    """One look at the list -> {"queued": [item ids], "new": n newly listed, "first": bool, "waiting": bool}.

    `listed`: the list's keys `{(word, reading), …}` (None: no list of this language in `results/`); `signature`: the
    run that wrote it (`read_run_stamp`); `file_words`: `{file name: [lemma, …]}` (the last Generate's
    `file_words.json`). Queued: the mined episodes' new words, soonest first (the module's docstring). `waiting`
    (PRESTUDY-NEW): the words waiting for a look while *Mine only episodes I've pre-studied* is on — named in no job
    (a step on one tops it up: `top_up_seen`)."""
    out = {"queued": [], "new": 0, "first": False, "waiting": False}
    if listed is None or not signature:
        return out
    own = ledger is None
    ledger = ledger or Ledger()
    try:
        now = {(str(w), str(r)) for w, r in listed}
        with ledger.transaction():
            recorded_signature, recorded = ledger.recorded_list(language)
            if recorded_signature == signature:
                ledger.first_past_stops(language)   # (looked at all along: a Stop from now on holds no word back)
                return out
            if recorded_signature is None:
                ledger.first_past_stops(language)
                ledger.take_new_files(language)  # a first look (Connect on again too) lists every word: none lacks its own
                ledger.record_list(language, signature, now)
                out["first"] = True
                return out
            if ledger.in_flight(language):
                out["waiting"] = True
                return out
            if ledger.first_past_stops(language):   # MINE-STUDIED: recorded as it is, never weeks of words at once
                recorded = now
            new = now - recorded
            out["new"] = len(new)
            marked = ledger.take_new_files(language)    # taken whatever the raise: a mark is one look's
            if new:                              # TOP-UP: each mined episode ahead of you, its new words (the cap's)
                out["queued"] = _queue(store, language, ledger, new - set(waiting or ()), file_words or {}, marked)
            ledger.record_list(language, signature, now)
            ledger.owe_resort(language)
        return out
    finally:
        if own:
            ledger.close()


def unwait(store, language, ledger, listed, let_in):
    """SPOILER-SAFE (D1, Q2's C1): the words that waited for a sentence from what you've watched (`ledger.waiting_of`:
    as the newest pick of the episode that names each says) are made once their episode's lines are let in — `let_in`,
    the item ids *Spoilers* lets a line come from now (`sentences.spoiler_items`; None: Allowed, every one) — from that
    episode's own line: one `level` job on it naming them (`BEST`: kept on a watched episode, never held for
    pre-study, placed by its own words), only the ones still on the list (`listed`: you may have learned or ignored
    one since), never an episode with an open job (its job picks again) nor one taken out of the learning order (D14)
    or gone -> [item ids queued]. A watched mark moves no list, so every look calls it (one read of the jobs; a store
    read per waiting item let in). Sonic (12-09): a waiting word off the list (learned, ignored, its watched episode
    no longer counting while *Keep studying watched episodes* is off) never gets a card here, so it stops waiting
    (`Ledger.unwait_gone`), let in or not: no episode says *1 word waits* for a word that will never come.
    CONNECT-SWEEP 2: `listed` is the last Generate's list, so while the order moved since it (`journey_pending`: the
    watched mark that let an episode in may also have taken its words off the list, keep off) the list is older than
    what lets in — this look neither makes nor clears a word; the first look after the Generate decides."""
    queued = []
    with ledger.transaction():
        waiting = ledger.waiting_words(language)
        if not waiting or store.journey_pending():
            return queued
        store_id = library.store_id(store)
        for item_id, keys in waiting.items():
            gone = [k for k in keys if k not in listed]
            if gone:
                ledger.unwait_gone(language, item_id, gone)
            if let_in is not None and item_id not in let_in:
                continue
            keys = [k for k in keys if k in listed]
            item = store.item(item_id) if keys else None
            if item is None or item.get("in_learning_order") == 0:
                continue
            if ledger.queue_level(language, item_id, keys, source=BEST, store_id=store_id) is not None:
                queued.append(item_id)
    return queued


def relook(store, language, ledger, listed, stamp, facts):
    """PRESTUDY-MINE: the words left out for a reason that can end by itself (`ledger.LEFT_LOOKS`), looked at again once
    it has — one `level` job an episode naming them (`BEST`, as `unwait`), whose pick judges them as any pick does, so a
    card is still only ever i+1 and one a line. What each waits for is in its pick's `needs`, any one of them enough:
    - a line's other new words, [word, reading, place] each — all of them learned (on the list or off it), gone from the
      list, or placed above it with a card waiting (the pick's own rule, where the order promises it);
    - a line (a text) another card was cut from — no card's any more;
    - the ask its card was left to (`NEEDS_NO_ASK`) — taken back;
    - none said (left out by an older Surasura): looked at once; that pick says what it waits for from then on.
    Never a word learned since, off the list or with a card waiting; never a watched episode, one out of the learning
    order, one with an open job, or a list older than the order (`unwait`'s rules).

    **Cost:** a look where nothing moved is one read of the ledger's meta: `stamp` (`verbs.relook_stamp`) is the list,
    the known words, the last sync, the cards made and gone and the jobs ended, and only another one than the last
    look's reads the picks. No subtitle is read here. A look that made no card moves nothing, so none repeats itself.
    `facts()` ->
    (learned(key), has_card(key), whether a card above comes first), asked only when a word waits; None: the known
    words aren't read yet (the next Generate reads them), so this look decides nothing. `listed`: {key: its place}.
    -> [item ids queued]."""
    from app.connect import swap
    from app.connect.ledger import LEFT_LOOKS, NEEDS_NO_ASK
    if ledger.relooked(language) == stamp or store.journey_pending():
        return []
    found, waiting = {}, ledger.waiting_words(language, LEFT_LOOKS, needs=True)
    if waiting:
        now = facts()
        if now is None:
            return []
        (learned, has_card, first), used, asked = now, ledger.used_lines(language), swap.asked_words(ledger, language)

        def met(key, word, reading, place):
            other = (word, reading)
            if other not in listed:
                return bool(place) or learned(other)
            return learned(other) or (first and listed[other] < listed[key] and has_card(other))

        def again(key, needs):
            try:
                return needs is None or any(
                    key[0] not in asked if need == NEEDS_NO_ASK else need not in used if isinstance(need, str) else all(
                        met(key, *other) for other in need) for need in needs)
            except TypeError:               # a record edited by hand: that word waits, never the others with it
                return False

        for item_id, words in waiting.items():
            keys = [key for key, needs in words.items()
                    if key in listed and not learned(key) and not has_card(key) and again(key, needs)]
            if keys and wants(store.item(item_id)):
                found[item_id] = keys
    store_id = library.store_id(store) if found else None
    with ledger.transaction():
        queued = [item_id for item_id, keys in found.items() if ledger.queue_level(
            language, item_id, keys, source=BEST, store_id=store_id) is not None]
        ledger.record_relook(language, stamp)
    return queued


def _by_lemma(keys):
    """{lemma: {(word, reading), …}} of the list's keys (an episode's `file_words` are lemmas)."""
    out = {}
    for word, reading in keys:
        out.setdefault(word, set()).add((word, reading))
    return out


def new_words(item, file_words, by_lemma, made, declined=()):
    """TOP-UP's one rule for an episode's words still to card: its file's lemmas (the last Generate's `file_words`)
    that the list names (`by_lemma`: the keys looked at), none Connect ever made (`made`: any episode, any show, a
    deleted card's too), none Anki Miner already turned down for this episode (`declined`: its keys, `Ledger.
    declined_all` — a card already holds it, no definition, not found: the pick would never send it again, so naming
    it queued a job that makes nothing, at every raise and every press) -> {(word, reading)}. Words any card holds are
    the pick's to skip (its carded set)."""
    lemmas = set(file_words.get(os.path.basename((item or {}).get("rel_path") or "")) or ())
    small, big = (lemmas, by_lemma) if len(lemmas) <= len(by_lemma) else (by_lemma, lemmas)    # the smaller walked
    return {key for lemma in small if lemma in big and lemma not in made for key in by_lemma[lemma]
            if key not in declined}


def not_here(item_id, item, file_words, by_lemma, made_from, declined=()):
    """NOTHING-WHY (§ 58 d ⭐, a tester's report #PZW73B): the episode's listed words `new_words` leaves out that have
    no card from it -> (carded, turned): `carded` {word: the episode its card was made from} (Connect made it only from
    other episodes: `made_from`, {lemma: {item id}}, `library.made_items_all`), `turned` {(word, reading)} Anki Miner
    turned down for it (`declined`) and Connect never made. A word made from this episode is its own card: in
    neither. What the press says when it names nothing, and the episode's *Not made from this episode* list."""
    lemmas = set(file_words.get(os.path.basename((item or {}).get("rel_path") or "")) or ())
    carded, turned = {}, set()
    for lemma in lemmas:
        if lemma not in by_lemma:
            continue
        made = made_from.get(lemma)
        if made:
            if item_id not in made:
                carded[lemma] = min(made)
            continue
        turned.update(key for key in by_lemma[lemma] if key in declined)
    return carded, turned


def left_rows(language, item_ids, store=None, read_list=None):
    """The words of the episodes with no card from them, each with why: those Connect couldn't make
    (`ledger.left_of`), then — NOTHING-WHY, what *Mine the new words* counts — its words on your list carded from
    another episode (`not_here`; `ledger.LEFT_CARDED`, that episode named; a word of `left_of` carded since says
    so too): [{"word", "why", "carded"}], `carded` True for a word whose card another episode holds. Never a word made
    from this episode (its card, or a deleted one); none when Connect's records can't be read just now (never the
    window's whole list unreadable for it); no list read (a Generate writing it, none of this language): only
    `left_of`'s. `read_list`: `connect_verbs._read_list`, or a reader of its shape (the journey's end card hands in
    the page's own words). Opens the ledger read-only: never the GUI thread's."""
    from app.connect import ledger
    try:
        found = ledger.left_of(language, tuple(item_ids))
        made = library.made_items_all(store) if store is not None else {}
    except Exception as e:
        print(f"Unmined words: Connect's record couldn't be read: {e!r}")
        return []
    if read_list is None:
        from app.cli import connect_verbs
        read_list = connect_verbs._read_list
    try:
        read = read_list(language) if store is not None else None
    except Exception as e:
        print(f"Unmined words: the list couldn't be read: {e!r}")
        read = None
    by_lemma = _by_lemma({(str(w), str(r)) for w, r in read[1] or ()}) if read else {}
    labels = {}

    def carded_from(other):
        if other not in labels:
            try:
                rel = (store.item(other) or {}).get("rel_path")
            except Exception:                       # (its record unreadable: `LEFT_CARDED_ANY`)
                rel = None
            labels[other] = os.path.splitext(os.path.basename(str(rel or "")))[0]
        return ledger.LEFT_CARDED.format(label=labels[other]) if labels[other] else ledger.LEFT_CARDED_ANY
    out = []
    for item_id in item_ids:
        named = {}                                  # word -> (why, carded)
        for w in found.get(item_id) or ():
            items = made.get(w["word"])
            if not items:
                named.setdefault(w["word"], (w["why"], False))
            elif item_id not in items:              # made since, from another episode: where its card is
                named.setdefault(w["word"], (carded_from(min(items)), True))
        try:
            carded = not_here(item_id, store.item(item_id), read[2] or {}, by_lemma, made)[0] if read else {}
            carded = {word: carded_from(other) for word, other in sorted(carded.items())}
        except Exception as e:                      # (a list or an item it can't read: Connect's own list stands)
            print(f"Unmined words: the words carded elsewhere couldn't be read: {e!r}")
            carded = {}
        for word, said in carded.items():
            named.setdefault(word, (said, True))
        out += [{"word": w, "why": why, "carded": there} for w, (why, there) in named.items()]
    return out


def mined_items(store, language, ledger):
    """Every item a first mining finished: the store's receipts (`mined_at`) and the ledger's `done` jobs, one read
    each (never a read per item)."""
    with store._reading():
        out = {row[0] for row in store.conn.execute("SELECT id FROM items WHERE mined_at IS NOT NULL")}
    return out | ledger.mined_items(language)


def _queue(store, language, ledger, new, file_words, marked):
    """The raise's jobs (inside the caller's transaction) -> [item ids queued], soonest first: the new files marked
    (`NEW_FILES`), then every other mined episode ahead of you (`TOP_UP`). One walk of the order, one read of the
    receipts, of the made words and of the declined words; an item read only when it was mined (one primary-key read each: ~300 on a
    library with 300 mined, once per new list)."""
    by_lemma = _by_lemma(new)
    made = library.made_words_all(store)
    store_id = library.store_id(store)
    marked = list(dict.fromkeys(marked or ()))
    first = set(marked)
    mined = mined_items(store, language, ledger)
    declined = ledger.declined_all(language)
    queued = []
    for item_id in marked + [i for i in library.ahead(store) if i in mined and i not in first]:
        item = store.item(item_id)
        if not wants(item):
            continue                        # taken out of the learning order (D14), or watched (#49): no level job
        words = new_words(item, file_words, by_lemma, made, declined.get(item_id, ()))
        source = NEW_FILES if item_id in first else TOP_UP
        if words and ledger.queue_level(language, item_id, words, source=source, store_id=store_id) is not None:
            queued.append(item_id)
    return queued


def top_up_seen(store, ledger, language, ids=None):
    """PRESTUDY-NEW (3.0.27): the words of pre-studied episodes that waited for a look and that he has since stepped
    onto (the store's owed rows, `Store.add_seen`: the journey's `episode/seen`) — a top-up of them, as a raise's
    (`TOP_UP`, the cap's), one job an episode, when it is mined and `wants` it; none Connect ever made nor Anki Miner
    turned down for it (`new_words`' rule). An episode not mined yet needs none: its first mining reads the waiting set
    as it is then, and an owed word isn't in it. Each episode's owed words are settled (`Store.settle_owed`) once its
    job is queued or it needs none; another open job of the episode (`Ledger.queue_level` -> None) leaves them owed, and
    so does a failure (a busy ledger) — the next try takes them: Connect's look (`connect_verbs._level`), a held job's
    end (`runner._held_seen`), his next step. A step's card is never lost. `ids`: those episodes only (None: every
    marked one); `ledger` None: one of its own. One indexed read when nothing is owed. -> [job ids queued]."""
    owed = store.prestudy_owed(ids)
    if not owed:
        return []
    own = ledger is None
    ledger = ledger or Ledger()
    try:
        mined = mined_items(store, language, ledger)
        made = library.made_words_all(store)        # vet: ok — once a call (a step batch, a look), never a word
        declined = ledger.declined_all(language)
        store_id = library.store_id(store)
        queued = []
        for item_id, keys in owed.items():
            words = set()
            if item_id in mined and wants(store.item(item_id)):
                words = {k for k in keys if k[0] not in made and k not in declined.get(item_id, ())}
            if words:
                with ledger.transaction():
                    job = ledger.queue_level(language, item_id, words, source=TOP_UP, store_id=store_id)
                if job is None:
                    continue                        # another open job holds the episode: owed, for the next try
                queued.append(job)
            store.settle_owed(item_id, keys)
        return queued
    finally:
        if own:
            ledger.close()


def ask_marked(store, language, ledger, read):
    """MINE-STUDIED (3.0.29; *Mine only episodes I've pre-studied* on): an episode marked pre-studied gets the cards of its
    new words, whatever its place on the list and mined before or not — each mark asked for once
    (`Ledger.marks_asked`; un-marked and marked again: again):
    - mined before: a top-up (`TOP_UP`) of `new_words` read against the whole list, as *Mine the new words* — none
      waiting for a look (`Store.prestudy_waiting`);
    - never mined: its first mining (`PRESTUDIED`), kept below the top 20 (`inbox.keeps`); one in line already is kept so.
    Both are Connect's own jobs: the cap, the pick's rules and the words waiting hold them. Never one you've watched, out
    of the learning order or Finished (`wants`, `library.counts`). Another job open on it, its file gone, the first run
    waiting for its yes: asked for at a later look. `read`: `connect_verbs._read_list`'s answer, or None -> whether an
    episode waits for that list. Nothing marked since: one indexed read and one of the ledger's meta, nothing written."""
    from app.connect import inbox
    marks, had = store.prestudied_marks(), ledger.marks_asked(language)
    asked = _marks_done(marks, had)
    waits, new = False, sorted((i for i in marks if i not in asked), key=marks.get)
    if not new:
        if asked != had:
            with ledger.transaction():
                ledger.record_marks(language, asked)
        return waits
    mined, made, declined = mined_items(store, language, ledger), library.made_words_all(store), ledger.declined_all(language)
    waiting, store_id = store.prestudy_waiting(new), library.store_id(store)
    by_lemma = _by_lemma({(str(w), str(r)) for w, r in read[1] or ()}) if read else {}
    held = inbox.first_run_waits(language, ledger)
    with ledger.transaction():
        for item_id in new:
            item = store.item(item_id)
            if not wants(item) or not library.counts(store, item):
                asked[item_id] = marks[item_id]
            elif held or item.get("availability") != "available":
                continue
            elif item_id not in mined:
                if ledger.keep_marked(language, item_id, PRESTUDIED) or \
                        ledger.queue(language, item_id, PRESTUDIED, None, store_id=store_id) is not None:
                    asked[item_id] = marks[item_id]
            elif read is None:
                waits = True
            else:
                words = new_words(item, read[2] or {}, by_lemma, made, declined.get(item_id, ())) - set(
                    waiting.get(item_id, ()))
                if not words or ledger.queue_level(language, item_id, words, source=TOP_UP, store_id=store_id) is not None:
                    asked[item_id] = marks[item_id]
        if asked != had:
            ledger.record_marks(language, asked)
    return waits


def _marks_done(marks, had):
    """{item id: its mark's date} of `marks` that Connect asks no cards for any more: those asked for (`had`,
    `Ledger.marks_asked`), or before its first look (None) those older than MARKS_BACK_DAYS."""
    if had is None:
        back = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(time.time() - MARKS_BACK_DAYS * 86400))
        return {i: at for i, at in marks.items() if at < back}
    return {i: at for i, at in had.items() if marks.get(i) == at}


def mark_waits(store, language, item):
    """Is the episode (a `store.item` dict) marked pre-studied and its mark not asked for yet: does Connect's next look
    (`ask_marked`) ask for its new words' cards? The switch on is the caller's. A ledger that can't be read: no."""
    from app.connect import ledger as book
    at = item.get("prestudied_at")
    if not at or not wants(item) or not library.counts(store, item) or item.get("availability") != "available":
        return False
    try:
        with book.Ledger() as own:
            return item["id"] not in _marks_done({item["id"]: at}, own.marks_asked(language))
    except Exception as e:
        print(f"The pre-studied marks asked for couldn't be read: {e!r}")
        return False


def forget(language, ledger=None):
    """Connect switched on again (the preview's switch, P3.1, beside `library.switch_on`): the list it last looked at
    is forgotten, so the next look records the list as it is and mines nothing it gained while Connect was off
    (✅ G1.1-2)."""
    own = ledger is None
    ledger = ledger or Ledger()
    try:
        with ledger.transaction():
            ledger.forget_list(language)
    finally:
        if own:
            ledger.close()


# 3.0's rule (laptop round 8 #49, LF4-1 = A; Sonic 2026-10-22: "new words never come from a watched episode YET. This
# is critical, as in 3.1, it will pick the best sentence which often may come from watched episodes / series"): Connect
# makes no new cards on its own from an episode you've watched — neither its first mining nor a level raise; your ask
# (*Mine this*, *Mine now*) always does. 3.1's best-sentence pick (P6.1, Swap and the sentence library) lifts it: False.
WATCHED_GIVES_NO_NEW_CARDS = True


def watched_out(item):
    """Is this item one Connect makes no new cards from on its own (`WATCHED_GIVES_NO_NEW_CARDS`: you've watched it)?"""
    return WATCHED_GIVES_NO_NEW_CARDS and bool((item or {}).get("watched"))


def wants(item):
    """Does a level raise mine this (already mined) item? Never one taken out of the learning order (D14), never one
    you've watched (`watched_out`: its new words go to the episodes ahead of you, so the card comes before the word; the
    runner drops a job whose episode was marked watched since, `runner.WATCHED`)."""
    return item is not None and item.get("in_learning_order") != 0 and not watched_out(item)


def restrict(listed, job):
    """A level job's list: only its words (`pick` sends Anki Miner nothing else) — a Best word not on the list
    (*Cards for every new word*) after the listed ones. Any other job: `listed` as is."""
    if not job or job.get("kind") != "level":
        return listed
    only = set(job.get("words") or ())
    kept = {key: rank for key, rank in (listed or {}).items() if key in only}
    if job.get("source") == BEST:
        kept.update((key, len(listed or {})) for key in sorted(only - set(kept)))
    return kept
