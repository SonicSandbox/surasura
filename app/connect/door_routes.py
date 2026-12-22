"""Connect's and Swap's routes on the journey's door (journey v3 SPEC §3.3; the registry is `journey_door.ROUTES`, the
transport `app/door.py`). Two presses on the page, one maker: both ask Swap's `swap.make_card` with the line the
learner pressed (SPEC row 11: no second card maker), and Connect's next look makes the card as it makes every one.

- `swap/queue` {lang, word, line_id, item, line} — ⇄ on a word that has a card: a new card for it from this line (the simple
  Swap: a new card; one out, one in — once the new one is made, Swap suspends and tags the old one, and its Undo puts
  it back as it was: `swap.JOURNEY_TAKES_OLD`, the one place that turns, PROVISIONAL).
  The old card is the newest one Connect made for the word that may still be in Anki (`deleted._newer_cards`), else
  the newest card of your own the known sync reads as the word (SWAP-KEEP s2, `swap.old_card_of`: *Cards Surasura
  didn't make* decides — ⏸ suspended, or ✎ edited); a card you edited to another word in Anki is that word's
  (`anki_sync.note_words`: the sync's own read of it).
- `card/make` {lang, word, line_id, item, line} — *Add now* on a word with no card: its card from this line. Pinned as every
  swap's card is (`tidy.asked_for` reads Swap's record), and it counts in the cap as any Connect card (D3).

A subtitle line the page gave no time (its video not found at the render, or *Play a line's own audio* off: the
page's own key, `p<hash>`) is found at the press in its one subtitle from the line's item and text (`_line_id`,
SWAP-TIME): Swap is never refused for want of a time the subtitle holds, whatever the audio switch says (it governs ▶
only). Each answer says whether the line's episode has its video on this computer (`video`): without it the ask is
kept all the same, Connect's job for it waits on *No video*, and Needs you's *Find video* asks where it is.

A book's line (BOOK-PLAY ⇄, 3.0.22) is found by its item and text, never a time (an audiobook split in files starts
each file at 0): a lined-up book's line its audiobook says is asked as `b<item>` with its text (`swap.book_line`), and
Connect's job on the part makes its card with the narrator's clip; a book with no usable line-up, or a line its
audiobook doesn't say, is refused in its own words (NO_BOOK_LINEUP, NOT_SAID).

Both refuse in plain words, nothing recorded, when: Connect is off (no one would make it), the line has no time in
any file (the page's key with no item, a file that is neither a subtitle nor a book), the line isn't in its file now, it is the old card's own line, the word is Known or Ignored now (Swap's own rule). *Add now* on a word Connect has a
card for already is ⇄ (`card_route`: the page's in-Anki mark missed the card). The library store busy with another save just now is told apart from a line gone (`busy`:
press again; `_line`). A second press for a word whose ask is still open answers that ask (`already`), never a
second card. Not queued on the page (SPEC §3.5: an action that needs the app), so `at` is not read.

And `clip/cut` {lang, line_id} — ▶ on a line the browser can't play: its clip, cut on the press and kept
(`app/connect/clips.py`, J-CLIP); {lang, line_ids, ahead: true} — the shown lines cut before they are pressed.

Inert until the journey v3 page ships (J-CUT): the door doesn't listen before then (`journey_door.ON`), so nothing
calls these. Runs on the door's thread: opens the ledger and the store there, never a widget. Qt-free.
"""
import logging
import os
import sqlite3

log = logging.getLogger("surasura-cli")

LANGS = ("ja", "zh")
WORD_MAX = 64                   # a word longer than this isn't one the page sends: refused, never written
LINE_MAX = 40                   # `<item>:<ms>` is far shorter: a longer id is no line (and never a 4300-digit int())
TEXT_MAX = 2000                 # a line's text the page sends with its own key: a longer one is no line it shows

OFF = "Cards made for you is off: turn it on in Connect, then press again."
NO_LINE = "Surasura can't make a card from that line (it has no time in its file)."
GONE = "Surasura can't find that line in its file now: the journey may be older than your library."
BUSY = "Surasura's library is busy just now: press again in a moment."
SAME = "That's the line your card already has: pick another one."
KNOWN = "「{}」 is known now: no card is made."
IGNORED = "「{}」 is on your Ignore list: no card is made."
NOT_READ = "Surasura couldn't read that."
NOT_SAVED = "Surasura couldn't keep that ask ({}). Nothing was made."
# BOOK-PLAY ⇄ (PROVISIONAL words): a book's line makes a card with the narrator's clip, so only from a lined-up audiobook
NO_BOOK_LINEUP = "Surasura makes a card from a book's line once the book's audiobook is lined up with it."
NOT_SAID = "The book's audiobook doesn't say that line, so its card would have no voice: pick another line."


def swap_route(body, app):
    """`swap/queue` {lang, word, line_id, item, line} -> {queued: True, id, already, same, video}: ⇄, a carded word's
    card from the line pressed (Swap's `make_card`, by `BY_JOURNEY`); `video`: `_video_here`. `same` (FS-2): the learner's *Swap gives* asks for the same card
    with this sentence (`swap.in_place_on`, read at the press: the page's words; the kind itself is decided when the
    job is made, decision 10)."""
    from app import settings_manager
    from app.connect import swap
    got = _ask(body, journey=True)
    try:                                    # the ask is kept: words read after it never turn it into a failure
        same = swap.in_place_on(settings_manager.load_settings())
    except Exception:
        same = False
    return {"queued": True, "id": got["id"], "already": not got["new"], "same": same, "video": got.get("video")}


def card_route(body, app):
    """`card/make` {lang, word, line_id, item, line} -> {asked: True, id, already, video, swapped}: *Add now*, a card
    for a word with none from the line pressed (Swap's `make_card`, by `BY_ADD_NOW`). A word Connect has a card for
    already (the page didn't know: a kana card ぐぐっ the list reads as ぐぐっと) is ⇄ instead (`swapped`): its card
    gets this line, never a refusal naming a ⇄ the page doesn't show."""
    got = _ask(body, journey=False)
    out = {"asked": True, "id": got["id"], "already": not got["new"], "video": got.get("video"),
           "swapped": bool(got.get("swapped"))}
    if out["swapped"]:                          # the toast says ⇄'s words, *Swap gives* as ⇄'s own answer says it
        from app import settings_manager
        from app.connect import swap
        try:
            out["same"] = swap.in_place_on(settings_manager.load_settings())
        except Exception:
            out["same"] = False
    return out


def _ask(body, journey):
    from app import door, settings_manager
    from app.connect import runner, swap
    lang, word, line_id = body.get("lang"), body.get("word"), body.get("line_id")
    word = word.strip() if isinstance(word, str) else ""
    if lang not in LANGS or not word or len(word) > WORD_MAX:
        raise door.RouteError(NOT_READ, "refused")
    if not isinstance(line_id, str) or len(line_id) > LINE_MAX:
        raise door.RouteError(NO_LINE, "refused")
    page_line = line_id                                 # the page's own key: its pending mark's (`swaps_state`)
    timed = swap._parse_line_id(line_id) is not None
    item, text = body.get("item"), body.get("line")
    pressed = type(item) is int and item >= 0 and isinstance(text, str) and bool(text.strip()) and len(text) <= TEXT_MAX
    if not timed and not pressed:
        raise door.RouteError(NO_LINE, "refused")     # the page's own key with no item: a line no file times
    settings = settings_manager.load_settings()
    if not settings_manager.connect_on(settings):
        raise door.RouteError(OFF, "off")
    steps = runner.Steps(settings)
    picked = _book_line(steps, lang, item, text) if pressed else None
    if picked is not None:
        line_id = swap.book_line_id(item)               # a book's line: its item and text (BOOK-PLAY ⇄)
    else:
        if not timed:
            line_id = _line_id(steps, lang, item, text, settings)
        picked = _line(steps, lang, line_id, word)
    if picked is None:
        raise door.RouteError(GONE, "gone")
    got = _asked(lang, word, line_id, picked, journey, page_line)
    if got["state"] == swap.DROPPED:
        raise door.RouteError((IGNORED if got["why"] == "ignored" else KNOWN).format(word), got["why"] or "refused")
    book = swap._parse_book_id(line_id) is not None
    # (the ledger closed: the video look may list folders; a book's card has no video: nothing said of one)
    got["video"] = None if book else _video_here(steps, lang, picked[0])
    _start_connect(settings)        # new or open: a press again is the retry of a start that didn't happen
    return got


def _start_connect(settings):
    """A press's ask, new or still open, starts Connect when it isn't running (`kick.kick`: Connect on, not paused, no
    update staged, one instance). `make_card`'s wake only ends a running Connect's pause: one that had exited (no job
    left) read the ask only at the next thing that started it — a journey ⇄ said *Queued* and nothing came. A press
    on an open ask is the retry of a start that didn't happen. Never raises."""
    try:
        from app.connect import kick
        kick.kick(settings)
    except Exception:
        log.info("Door: Connect wasn't started for the ask (its next start reads it)", exc_info=True)


def _asked(lang, word, line_id, picked, journey, page_line=None):
    """The ask recorded through Swap's one maker -> `make_card`'s answer, or the word's ask still open (`new` False).
    `page_line`: the line's key as the page sent it, kept on the ask for its pending mark."""
    from app import anki_sync, door
    from app.connect import ledger as ledger_mod, sentences, swap
    try:
        with ledger_mod.Ledger() as ledger:
            swap.ensure(ledger)
            open_ = swap._rows(ledger, "language = ? AND (word = ? OR card_word = ?) AND state IN (?, ?, ?)",
                               (lang, word, word, swap.ASKED, swap.QUEUED, swap.WAITS))   # (Swap renamed it: 塊 -> 固まり)
            if open_:
                return {"id": open_[-1]["id"], "state": open_[-1]["state"], "new": False}
            # the card's word now, as the last sync read it: a card the learner edited to another word is that
            # word's (CONNECT-KEYS: *Add now* on 棘 never swaps their 毒棘 card; ⇄ on 毒棘 swaps it); none of
            # Connect's: the learner's own the sync reads as the word (SWAP-KEEP s2: the setting decides ⏸ / ✎)
            old_note = swap.old_card_of(ledger.conn, lang, word, anki_sync.note_words(lang))
            swapped = not journey and old_note is not None
            if swapped:
                journey = True                  # *Add now* on a word with Connect's card: the press is ⇄ (`card_route`)
            if old_note is not None:
                lines = swap._old_lines(ledger, {"old_note": old_note})
                if lines and sentences.same_line(picked[1], lines):
                    raise door.RouteError(SAME, "refused")
            got = swap.make_card(lang, word, old_note=old_note, line_id=line_id, ledger=ledger,
                                 by=swap.BY_JOURNEY if journey else swap.BY_ADD_NOW,
                                 line=picked[1] if swap._parse_book_id(line_id) is not None else None,
                                 page_line=page_line, open_ask=True)
            return dict(got, swapped=True) if swapped else got
    except door.RouteError:
        raise
    except (ledger_mod.TooNew, OSError, sqlite3.Error) as e:
        raise door.RouteError(NOT_SAVED.format(e), "refused")


def _book_line(steps, lang, item, text):
    """BOOK-PLAY ⇄: the line pressed as a book's line, found by its item and text (`swap.book_line`: never by a time,
    which names no line in an audiobook split in files) -> (item id, text) for a lined-up book's line its audiobook
    says, None when the item isn't a book's (a subtitle's line: the time path finds it). Refused in plain words: a book
    with no usable line-up (NO_BOOK_LINEUP), a line its audiobook doesn't say (NOT_SAID); the store busy just now is
    BUSY, as every line's read."""
    from app import door
    from app.connect import runner, swap
    try:
        got = swap.book_line(steps, lang, item, text)
    except Exception as e:
        if (isinstance(e, runner.Wait) and e.reason == runner.LIBRARY_BUSY) or (
                isinstance(e, sqlite3.OperationalError) and ("locked" in str(e).lower() or "busy" in str(e).lower())):
            raise door.RouteError(BUSY, "busy") from None
        log.info("Door: a book's line pressed couldn't be looked up", exc_info=True)
        return None                                     # (the time path then answers, as for any line)
    if got == swap.BOOK_UNLINED:
        raise door.RouteError(NO_BOOK_LINEUP, "refused")
    if got == swap.BOOK_UNSAID:
        raise door.RouteError(NOT_SAID, "refused")
    return got


def _line_id(steps, lang, item, text, settings):
    """A line the page keyed itself (no time on the page) -> its `<item>:<start ms>` (`swap.line_id`), found at the
    press in that item's one subtitle (SWAP-TIME, option A): its time by the render's own reader,
    `cues.timeline(...).line` — the one `AnchorFinder.line` asks for the page's ▶, the same sentence in the same
    script — so it names the line a timed page would have. One file read, nothing added to the render. Refused: an
    item whose file is no subtitle (a book's, a text's line: NO_LINE, it has no time anywhere); the item or its file
    gone, or the line no longer in it (GONE); the store busy just now (BUSY, `_watch`)."""
    from app import cues, door
    from app.connect import swap
    from app.zh_script import effective
    read, busy = steps.subtitle, _watch(steps)
    try:
        subtitle = steps.subtitle(lang, {"id": 0, "item_id": item})
    except Exception:
        subtitle = None
    finally:
        steps.subtitle = read
    if any(busy):
        raise door.RouteError(BUSY, "busy")
    if subtitle and not str(subtitle).lower().endswith(cues.SUBTITLES):
        raise door.RouteError(NO_LINE, "refused")
    found = None
    if subtitle and os.path.isfile(subtitle):
        try:
            found = cues.timeline(subtitle, lang, effective(lang, settings.get("zh_script"))).line(text)
        except Exception:
            log.info("Door: a line pressed couldn't be read in its subtitle", exc_info=True)
    if found is None:
        raise door.RouteError(GONE, "gone")
    return swap.line_id(item, cues.seconds(found[0]))


def _video_here(steps, lang, item):
    """Is the line's episode's video on this computer, as Connect's pick looks for it (`Steps.video`; an online title's
    is fetched when its card is made, `runner._online`) -> True / False; None when it couldn't be looked at now (the
    page then says nothing of it). Without it the ask waits on *No video*, and Needs you asks where it is."""
    from app.connect import ledger as ledger_mod, runner
    job = {"id": 0, "item_id": item, "kind": ledger_mod.SWAP}
    try:
        return bool(steps.video(lang, job) or runner._online(steps, lang, job))
    except Exception:
        log.info("Door: the line's video couldn't be looked for", exc_info=True)
        return None


def _line(steps, lang, line_id, word=None):
    """The line pressed -> (item id, its text), None when it is gone — or the door's *busy* (as the other routes say
    it: `kind` "busy") when the library store couldn't be read just now. `word`: the word pressed (two lines that
    start together are told apart by it: `swap.line_cue`). Swap's `_resolve_line_id` reads every failure
    as a line gone, so its one store read (`steps.subtitle`) is watched here: a store busy past its own wait (Connect's
    `Wait(LIBRARY_BUSY)` at the open, SQLite's "locked" in the read) is no line gone (J-FIX)."""
    from app import door
    from app.connect import swap
    busy = _watch(steps)
    picked = swap._resolve_line_id(steps, lang, line_id, word)
    if any(busy):
        raise door.RouteError(BUSY, "busy")
    return picked


def _watch(steps):
    """`steps.subtitle` watched for a store busy just now (`_line`'s rule) -> the list it appends to (True: busy) —
    the line's one store read, Swap's and the clip's alike."""
    from app.connect import runner
    read, busy = steps.subtitle, []

    def subtitle(language, job):
        try:
            return read(language, job)
        except runner.Wait as e:
            busy.append(e.reason == runner.LIBRARY_BUSY)
            raise
        except sqlite3.OperationalError as e:
            busy.append("locked" in str(e).lower() or "busy" in str(e).lower())
            raise
    steps.subtitle = subtitle
    return busy


# JOURNEY-PENDING (PROVISIONAL words): what an asked line's mark says while its card waits
ASK_SOON = "Card asked: Connect makes it within 2 minutes."
ASK_NEXT_START = "Card asked: Connect makes it at its next start."
ASK_WAITING = "Card asked. {}"                  # the job's wait, in Connect's own words (Anki closed, no video …)
ASK_MAKING = "Connect is making its card now."
ASK_NONE = "No card yet: {}."                   # Swap's wait, in Needs you's words (`needs._swap_wait_why`)


def swaps_state(lang, since_ns, app):
    """`state`'s `swaps` (SPEC §3.4, JOURNEY-PENDING): the page's ⇄ / *Add now* asks read back from Swap's own record
    (`swap.journey_asks`: no second store) -> [{"id", "word", "line" (the key the page sent), "state", "why"}]:
    `pending` (asked, or its job waiting), `running`
    (Connect making its card now), `waits` (no line can make it: Needs you's reason and words) or `made` (made since
    the page's render from the line pressed: the page marks that line its card's). A pending one whose card waits for
    Connect's next start (`ASK_NEXT_START`) also says `retry`: True (19c) — the page lets a press again through, and the
    door answers the ask still open and tries Connect's start again (F4, `_start_connect`). [] when there are none;
    raises when the record can't be read now (left out: the page keeps what it shows)."""
    from app.connect import ledger as ledger_mod, swap
    out, running = [], None
    for r in swap.journey_asks(lang, since_ns):
        state, why = "pending", ""
        if r["state"] == swap.MADE:
            pressed = swap._parse_line_id(r["line_id"])
            item = pressed[0] if pressed else swap._parse_book_id(r["line_id"])
            if item is None or r["item_id"] != item:
                continue                        # made from another line: the next render shows its card
            state = "made"
        elif r["state"] == swap.WAITS:
            from app.services import needs
            state, why = "waits", ASK_NONE.format(needs._swap_wait_why(r["why"]))
        elif r["job_reason"] and r["job_state"] in ledger_mod.OPEN:
            why = ASK_WAITING.format(r["job_reason"])
        else:
            if running is None:
                running = _connect_running()
            if running and r["job_state"] in ledger_mod.IN_FLIGHT:
                state, why = "running", ASK_MAKING
            else:
                why = ASK_SOON if running else ASK_NEXT_START
        row = {"id": r["id"], "word": r["word"], "line": r["line"], "state": state, "why": why}
        if why == ASK_NEXT_START:
            row["retry"] = True                 # 19c: a press again is let through — F4's retry of Connect's start
        out.append(row)
    return out


def _connect_running():
    try:
        from app.connect import status
        return status.running()
    except Exception:
        return False


# PRESTUDY-SHOW (PROVISIONAL words): why a word of the episode has no card when nothing says it of the word itself
CARDS_REST = "no card was made from it"
CARDS_NOT_IN_LINE = "not in line for its cards yet"
CARDS_MOST = 3000               # words the page asks about at once: past it, not one episode's


def episode_cards(body, app):
    """`episode/cards` {lang, id, words} (PRESTUDY-SHOW): what became of an episode's words, for the journey's end card
    and each word's mark. `words`: the page's own words of it (its render's list, so no list is read here). Reads only
    records kept already, never Anki ->

      cards   {word: days}: each word with a card in Anki made from this episode (`Store.made`), and within how
              many days Anki shows it — 1: today or tomorrow — from the order and the *New cards/day* 順's last run
              read (`undo.load_queue`); None: not known (no run today, not placed yet, no longer new). The day counts
              today's new cards as studied already (no record says), so a card never comes later than it says
              while you study each day's.
      queue   {"limit", "ahead"}: that deck's limit, and the new cards before the first of these; None: not known
      other   {word: why}: its card is from another episode · left {word: why}: Connect made none, its own reason
              (`level.left_rows`, the ⋯'s *Not made from this episode*)
      wait    why any other word has none yet: the episode's own wait (`feed`, what its row in the window says)
      open    its cards are still to come: the page asks again"""
    from app import door
    lang, item, words = body.get("lang"), body.get("id"), body.get("words")
    if (lang not in LANGS or not isinstance(item, int) or isinstance(item, bool) or not 0 < item < 2 ** 63
            or not isinstance(words, list) or len(words) > CARDS_MOST or not all(isinstance(w, str) for w in words)):
        raise door.RouteError(NOT_READ, "refused")
    from app.connect import level
    from app.services import prestudied
    store = prestudied._open(lang)
    try:
        row = store.item(item)
        if row is None:
            raise door.RouteError("That episode isn't in your library any more.", "gone")
        made = {w: [n for n in notes if isinstance(n, int)] for w, notes in store.made(item).items()}
        name = os.path.basename(row.get("rel_path") or "")
        rows = level.left_rows(lang, (item,), store, lambda _lang: (None, {(w, "") for w in words}, {name: words}))
    finally:
        store.close()
    days, queue = _new_days(lang, {w: notes for w, notes in made.items() if notes})
    wait, still = _cards_wait(lang, item, row)
    return {"cards": days, "queue": queue, "wait": wait, "open": still,
            "other": {r["word"]: r["why"] for r in rows if r["carded"]},
            "left": {r["word"]: r["why"] for r in rows if not r["carded"]}}


def _new_days(lang, made):
    """({word: days or None}, {"limit", "ahead"} or None) of `made` {word: [note ids]}, by 順's record of the new queue."""
    try:
        from modules.junban import undo
        decks = undo.load_queue(lang) or []
    except Exception:                           # no 順 here
        decks = []
    days, queue = dict.fromkeys(made), None
    for limit, notes in decks:
        place = {}
        for n, note in enumerate(notes):
            place.setdefault(note, n)
        found = {w: min(place[n] for n in ids if n in place) for w, ids in made.items() if any(n in place for n in ids)}
        if not found:
            continue
        if queue is None or min(found.values()) < queue["ahead"]:
            queue = {"limit": limit, "ahead": min(found.values())}
        if limit > 0:
            for w, n in found.items():
                days[w] = min(d for d in (days[w], n // limit + 1) if d is not None)
    return days, queue


def _cards_wait(lang, item, row):
    """(why its words with no card and no reason of their own have none, are its cards still to come) — in the words
    its row in the window has (`feed`)."""
    from app import settings_manager
    from app.connect import feed as feeds, runner
    feed = feeds.Provider(lang, settings_manager.load_settings).feed()
    if not feed.on or feed.line == feeds.UNREADABLE:
        return feed.line, False
    got = feed.items.get(item)
    if got is None or got.kind in (feeds.NOTHING, feeds.WAITS):
        return (CARDS_REST if row.get("mined_at") or got is not None else CARDS_NOT_IN_LINE), False
    if got.tip == runner.NOT_PRESTUDIED and row.get("prestudied_at"):
        return feeds.NEXT_LOOK, True            # marked a moment ago: Connect hasn't looked since
    return got.tip, got.kind not in (feeds.FAILED, feeds.SKIPPED)


def clip_route(body, app):
    """`clip/cut` {lang, line_id} -> {url}: ▶ on a line the browser can't play (an .mkv) — its clip cut now, or the one
    kept (`clips.cut`), served by the door's one GET (`door.serve_file`: the URL's path, as SPEC §3.3 names it).
    {lang, line_ids, ahead: true} -> {ahead: n}: the page idle on a word asks its shown lines of the open episode cut
    before they are pressed (`clips.ahead`; answered at once — the one ask that doesn't stop a cut ahead,
    `journey_door._route`). Refused in the clip's own words (Connect off, Anki Miner absent or too old, no time in its
    file, gone, the video not on this PC, Anki Miner couldn't); the store busy is `busy`, as above."""
    from app import door, settings_manager
    from app.connect import clips, runner
    lang = body.get("lang")
    if lang not in LANGS:
        raise door.RouteError(NOT_READ, "refused")
    if body.get("ahead"):
        ids = body.get("line_ids")
        ids = [i for i in ids if isinstance(i, str) and len(i) <= LINE_MAX] if isinstance(ids, list) else []
        return {"ahead": clips.ahead(lang, ids)}
    line_id = body.get("line_id")
    if not isinstance(line_id, str) or len(line_id) > LINE_MAX:
        raise door.RouteError(clips.NO_LINE, "refused")
    settings = settings_manager.load_settings()
    steps = runner.Steps(settings)
    busy = _watch(steps)
    try:
        path = clips.cut(lang, line_id, settings=settings, steps=steps)
    except clips.Refused as e:
        if any(busy):
            raise door.RouteError(BUSY, "busy") from None
        raise door.RouteError(e.message, e.kind) from None
    url = door.serve_file(path, clips.kind(path))
    if url is None:
        raise door.RouteError("Surasura is closing.", "closed")
    return {"url": url[url.index(door.CLIP_PATH):]}
