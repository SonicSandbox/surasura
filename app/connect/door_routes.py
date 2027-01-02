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
each file at 0): asked as `b<item>` with its text (`swap.book_line`), and Connect's job on the part makes its card as
it makes every card of a book — with the narrator's clip where its audiobook is lined up and says the line, else the
book's sentence card, its sound Card sound's. An audiobook is never needed for a press (BOOK-LINE).

Both refuse in plain words, nothing recorded, when: Connect is off (no one would make it), the line has no time in
any file (the page's key with no item, a file that is neither a subtitle nor a book), the line isn't in its file now, it is the old card's own line, the word is Known or Ignored now (Swap's own rule). *Add now* on a word Connect has a
card for already is ⇄ (`card_route`: the page's in-Anki mark missed the card). The library store busy with another save just now is told apart from a line gone (`busy`:
press again; `_line`). A press for a word whose ask is still open moves that ask to the line pressed (`moved`,
ASK-MOVE: one word, one chosen sentence, the newest press; `after`: its card is being made, so it is swapped once made)
or, on the line it has, answers it (`already`) — never a second card.

- `line/choose` {lang, word, line_id, item, line} (ASK-MOVE-2) — a sentence clicked: the one the word's card will take
  (`swap.choose`). An open ask moves to it; with none it is kept, an order for nothing, so Connect off refuses nothing.

A press made while Surasura was closed waits on the page (SPEC §3.5) and is sent at the next open with its own time,
`at`: older than the word's newest press, it writes nothing (`journey_door.STALE`, `_not_older`).

And `clip/cut` {lang, line_id} — ▶ on a line the browser can't play: its clip, cut on the press and kept
(`app/connect/clips.py`, J-CLIP); {lang, line_ids, ahead: true} — the shown lines cut before they are pressed.

Inert until the journey v3 page ships (J-CUT): the door doesn't listen before then (`journey_door.ON`), so nothing
calls these. Runs on the door's thread: opens the ledger and the store there, never a widget. Qt-free.
"""
import functools
import logging
import os
import sqlite3
import time

log = logging.getLogger("surasura-cli")

LANGS = ("ja", "zh")
WORD_MAX = 64                   # a word longer than this isn't one the page sends: refused, never written
LINE_MAX = 40                   # `<item>:<ms>` is far shorter: a longer id is no line (and never a 4300-digit int())
TEXT_MAX = 2000                 # a line's text the page sends with its own key: a longer one is no line it shows

OFF = "Cards made for you is off. In Surasura, open Settings › Ahead, then press again."        # FIRST-HOUR: PROVISIONAL
PAUSED = "Everything is paused in Surasura: resume it in the bar at its bottom, then press again."     # … its own words
NO_LINE = "Surasura can't make a card from that line (it has no time in its file)."
GONE = "Surasura can't find that line in its file now: the journey may be older than your library."
BUSY = "Surasura's library is busy just now: press again in a moment."
SAME = "That's the line your card already has: pick another one."
KNOWN = "「{}」 is known now: no card is made."
IGNORED = "「{}」 is on your Ignore list: no card is made."
NOT_READ = "Surasura couldn't read that."
NOT_SAVED = "Surasura couldn't keep that ask ({}). Nothing was made."
NOT_KEPT = "Surasura couldn't keep that sentence ({})."
HAS_CARD = "「{}」 has its card already: ⇄ gives it this sentence."      # (made since the page's list; PROVISIONAL words)
TWICE = "「{}」: that press came before, and its ask is over."    # (the page sent it twice: never a second card)
OLDER = "You chose another sentence for 「{}」 since: that one is kept."


def swap_route(body, app):
    """`swap/queue` {lang, word, line_id, item, line} -> {queued: True, id, already, moved, after, same, video}: ⇄, a carded word's
    card from the line pressed (Swap's `make_card`, by `BY_JOURNEY`); `video`: `_video_here`. `same` (FS-2): the learner's *Swap gives* asks for the same card
    with this sentence (`swap.in_place_on`, read at the press: the page's words; the kind itself is decided when the
    job is made, decision 10)."""
    from app import settings_manager
    from app.connect import swap
    if body.get("undo") is True:
        return _take_back(body)
    got = _ask(body, journey=True)
    try:                                    # the ask is kept: words read after it never turn it into a failure
        same = swap.in_place_on(settings_manager.load_settings())
    except Exception:
        same = False
    return {"queued": True, "id": got["id"], **_moved(got), "same": same, "video": got.get("video")}


def card_route(body, app):
    """`card/make` {lang, word, line_id, item, line} -> {asked: True, id, already, moved, after, video, swapped}: *Add now*, a card
    for a word with none from the line pressed (Swap's `make_card`, by `BY_ADD_NOW`). A word Connect has a card for
    already (the page didn't know: a kana card ぐぐっ the list reads as ぐぐっと) is ⇄ instead (`swapped`): its card
    gets this line, never a refusal naming a ⇄ the page doesn't show."""
    if body.get("undo") is True:
        return _take_back(body)
    got = _ask(body, journey=False)
    out = {"asked": True, "id": got["id"], **_moved(got), "video": got.get("video"),
           "swapped": bool(got.get("swapped"))}
    if out["swapped"]:                          # the toast says ⇄'s words, *Swap gives* as ⇄'s own answer says it
        from app import settings_manager
        from app.connect import swap
        try:
            out["same"] = swap.in_place_on(settings_manager.load_settings())
        except Exception:
            out["same"] = False
    return out


def _moved(got):
    """What the press did to the word's ask: `already` (this line's, still open), `moved` (to this line), `after` (moved,
    but its card is being made from the line before: swapped to this one once made); none of them: a new ask."""
    moved = bool(got.get("moved"))
    return {"already": not got["new"] and not moved, "moved": moved, "after": bool(got.get("after"))}


# SAYS-SO (PROVISIONAL words): why an Undo came too late, and the way out that lasts. The window's own Undo of a made card
# is a toast's, gone in seconds, and *Needs you* keeps nothing of it (`needs.toasted`): never named here
TOO_LATE = "Its card is being made, too late to undo. {}"
TOO_LATE_MADE = "Its card is made already, too late to undo. {}"
WAY_NEW = "Don't want it? Delete it in Anki."               # … an *Add now*'s card
WAY_SWAP = "Press ⇄ on another sentence to change it."      # … a ⇄'s: the card may be the old one, its reviews with it
TOO_LATE_OVER = "That ask has changed since: nothing to undo."


def _take_back(body):
    """Either route with `undo` {lang, word, line_id, item} -> {undone: True}: the toast's Undo, the ask taken back while
    its card isn't made (`swap.take_back`). Refused when nothing is left to take back, with why (`_too_late`)."""
    from app import door
    from app.connect import ledger as ledger_mod, swap
    lang, word, line_id = body.get("lang"), body.get("word"), body.get("line_id")
    if lang not in LANGS or not isinstance(word, str) or not isinstance(line_id, str) or len(line_id) > LINE_MAX:
        raise door.RouteError(NOT_READ, "refused")
    try:
        with ledger_mod.Ledger() as ledger:
            swap.ensure(ledger)
            if swap.take_back(ledger, lang, word.strip(), line_id):
                return {"undone": True}
            why = _too_late(swap, ledger, lang, word.strip())
    except (ledger_mod.TooNew, OSError, sqlite3.Error) as e:
        raise door.RouteError(NOT_SAVED.format(e), "refused")
    raise door.RouteError(why, "refused")


def choose_route(body, app):
    """`line/choose` {lang, word, line_id, item, line} -> {chosen: True, moved, after}: the sentence lit on the page is
    the one the word's card will take (`swap.choose`): an open ask moves to it as a ⇄ moves it, never to the line its
    card has; no ask: kept until Connect sends the word, or a press asks for its card."""
    return _said("line/choose", _choose, body)


def _choose(body):
    from app import door, settings_manager
    from app.connect import ledger as ledger_mod, sentences, swap
    lang, word, page_line = _named(body)
    settings = settings_manager.load_settings()
    line_id, picked, steps = _found(lang, word, page_line, body, settings)
    at = _at(body)
    try:
        with ledger_mod.Ledger() as ledger:
            swap.ensure(ledger)
            _not_older(swap, ledger, lang, word, at)
            open_ = swap.open_ask_of(ledger, lang, word)
            if open_ is not None:
                _not_its_own(swap, sentences, ledger, open_["old_note"], picked[1])
            elif swap.has_card(ledger, lang, word):
                raise door.RouteError(HAS_CARD.format(word), "carded")
            line = _own_text(swap, line_id, picked)
            got = swap.choose(ledger, lang, word, line_id, line, page_line, at)
    except (ledger_mod.TooNew, OSError, sqlite3.Error) as e:
        raise door.RouteError(NOT_KEPT.format(e), "refused")
    if got["moved"]:
        if open_ is not None and len(picked) > 2:       # (its reason went with the line before)
            _why_it_waits(steps, lang, picked[0], open_)
        _start_connect(settings)
    return got


def _ask(body, journey):
    return _said("swap/queue" if journey else "card/make", lambda b: _take(b, journey), body)


def _said(route, fn, body):
    """`fn(body)`, a refusal logged with the word and the line's file (BOOK-LINE: a report then says which book)."""
    from app import door
    try:
        return fn(body)
    except door.RouteError as e:
        log.info("Door: %s refused (%s: %s): %r from %s", route, e.kind, e,
                 str(body.get("word"))[:WORD_MAX], _file_of(body.get("lang"), body.get("item")))
        raise


def _file_of(lang, item):
    """An item's file in the library, for a log line -> its path there, or what is known of it. Never raises."""
    try:
        from app.connect import runner
        with runner.Steps({})._open(lang) as store:
            return repr((store.item(item) or {})["rel_path"])
    except Exception:
        return f"item {str(item)[:LINE_MAX]!r} (not found, or the library is busy)"


def _at(body):
    """When the press was made (ms; the page's own clock, never ahead of ours), or None when it doesn't say."""
    from app.services import journey_door
    at = body.get("at")
    return min(int(at), int(time.time() * 1000)) if journey_door._ms_time(at) else None


def _not_older(swap, ledger, lang, word, at):
    """Refuses a press older than the word's newest one (STALE): it waited on a page while a newer one was kept."""
    from app import door
    from app.services import journey_door
    newest = swap.pressed_at(ledger, lang, word)
    if at is not None and newest is not None and at < newest:
        raise door.RouteError(OLDER.format(word), journey_door.STALE)


def _named(body):
    """What a press names, its shape checked -> (lang, word, the page's own key for the line: its mark's)."""
    from app import door
    lang, word, line_id = body.get("lang"), body.get("word"), body.get("line_id")
    word = word.strip() if isinstance(word, str) else ""
    if lang not in LANGS or not word or len(word) > WORD_MAX:
        raise door.RouteError(NOT_READ, "refused")
    if not isinstance(line_id, str) or len(line_id) > LINE_MAX:
        raise door.RouteError(NO_LINE, "refused")
    return lang, word, line_id


def _take(body, journey):
    from app import door, settings_manager
    from app.connect import swap
    lang, word, page_line = _named(body)
    settings = settings_manager.load_settings()
    if not settings_manager.connect_on(settings):
        raise door.RouteError(PAUSED if settings.get("connect_enabled") else OFF, "off")
    line_id, picked, steps = _found(lang, word, page_line, body, settings)
    got = _asked(lang, word, line_id, picked, journey, page_line, _at(body))
    if got["state"] == swap.DROPPED:
        raise door.RouteError((IGNORED if got["why"] == "ignored" else KNOWN).format(word), got["why"] or "refused")
    book = swap._parse_book_id(line_id) is not None
    # (the ledger closed: the video look may list folders; a book's card has no video: nothing said of one)
    got["video"] = None if book else _video_here(steps, lang, picked[0])
    if len(picked) > 2:
        _why_it_waits(steps, lang, picked[0], got)
    _start_connect(settings)        # new or open: a press again is the retry of a start that didn't happen
    return got


def _why_it_waits(steps, lang, item, got):
    """ONLINE-LINE: an online title's ask says at once why its video can't come down just now (its tick, its sign-in, a
    hold: `online.not_now`), where the mark would say *within 2 minutes*; Connect's look takes it over. Never raises."""
    from app.connect import ledger as ledger_mod, online, swap
    try:
        web = steps.online(lang, {"id": 0, "item_id": item})
        with ledger_mod.Ledger() as ledger:
            swap.say_why(ledger, got["id"], online.not_now(web, steps._settings(lang)))
    except Exception:
        log.info("Door: why an online title's card waits couldn't be kept", exc_info=True)


def _found(lang, word, line_id, body, settings):
    """`_find`; where the library kept the press from its line (busy, or read as gone) and needs a repair, it says so in
    ▷'s own words (`play.unread`), as `clip_route` does."""
    from app import door
    from app.services import play
    try:
        return _find(lang, word, line_id, body, settings)
    except door.RouteError as e:
        if e.kind in ("busy", "gone"):
            raise play.unread(lang, e.message, e.kind) from None
        raise


def _find(lang, word, line_id, body, settings):
    """The line a press names, in its file now -> (its line id, (item id, its text), the steps it was read with); refused
    in words when it has no time in any file (NO_LINE) or isn't there now (GONE)."""
    from app import door
    from app.connect import runner, swap
    timed = swap._parse_line_id(line_id) is not None
    item, text = body.get("item"), body.get("line")
    pressed = type(item) is int and item >= 0 and isinstance(text, str) and bool(text.strip()) and len(text) <= TEXT_MAX
    if not timed and not pressed:
        raise door.RouteError(NO_LINE, "refused")     # the page's own key with no item: a line no file times
    steps = runner.once_a_press(runner.Steps(settings))
    picked = _book_line(steps, lang, item, text) if pressed else None
    if picked is not None:
        line_id = swap.book_line_id(item)               # a book's line: its item and text (BOOK-PLAY ⇄)
    else:
        picked = _online_line(steps, lang, item, text) if pressed else None
        if picked is not None:                          # an online title's line: its item, its second and its text
            line_id = swap.line_id(item, picked[2] / 1000.0)
        else:
            if not timed:
                line_id = _line_id(steps, lang, item, text, settings)
            picked = _line(steps, lang, line_id, word)
    if picked is None:
        raise door.RouteError(GONE, "gone")
    return line_id, picked, steps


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


def _own_text(swap, line_id, picked):
    """The line's text kept beside its id: a book's line and an online title's are found again by it; else None."""
    return picked[1] if swap._parse_book_id(line_id) is not None or len(picked) > 2 else None


def _asked(lang, word, line_id, picked, journey, page_line=None, at=None):
    """The ask recorded through Swap's one maker -> `make_card`'s answer, or the word's ask still open, moved to the line
    pressed (`swap.move_ask`; `new` False). `page_line`: the line's key as the page sent it, kept on the ask for its
    pending mark. `at`: when it was pressed (`_not_older`)."""
    from app import anki_sync, door
    from app.connect import ledger as ledger_mod, sentences, swap
    from app.services import journey_door
    try:
        with ledger_mod.Ledger() as ledger:
            swap.ensure(ledger)
            _not_older(swap, ledger, lang, word, at)
            line = _own_text(swap, line_id, picked)
            open_ = swap.open_ask_of(ledger, lang, word)
            if open_ is None and at is not None and at == swap.pressed_at(ledger, lang, word):
                raise door.RouteError(TWICE.format(word), journey_door.STALE)
            if open_ is not None:
                _not_its_own(swap, sentences, ledger, open_["old_note"], picked[1])
                got = swap.move_ask(ledger, lang, word, line_id, line, page_line, at,
                                    swap.BY_JOURNEY if journey else swap.BY_ADD_NOW)
                if got is not None:         # (None: over since the look: a press as any)
                    return got
            # the card's word now, as the last sync read it: a card the learner edited to another word is that
            # word's (CONNECT-KEYS: *Add now* on 棘 never swaps their 毒棘 card; ⇄ on 毒棘 swaps it); none of
            # Connect's: the learner's own the sync reads as the word (SWAP-KEEP s2: the setting decides ⏸ / ✎)
            old_note = swap.old_card_of(ledger.conn, lang, word, anki_sync.note_words(lang))
            swapped = not journey and old_note is not None
            if swapped:
                journey = True                  # *Add now* on a word with Connect's card: the press is ⇄ (`card_route`)
            _not_its_own(swap, sentences, ledger, old_note, picked[1])
            got = swap.make_card(lang, word, old_note=old_note, line_id=line_id, ledger=ledger,
                                 by=swap.BY_JOURNEY if journey else swap.BY_ADD_NOW, line=line,
                                 page_line=page_line, open_ask=True, at=at)
            return dict(got, swapped=True) if swapped else got
    except door.RouteError:
        raise
    except (ledger_mod.TooNew, OSError, sqlite3.Error) as e:
        raise door.RouteError(NOT_SAVED.format(e), "refused")


def _not_its_own(swap, sentences, ledger, old_note, text):
    """Refuses the line the word's card already has (SAME)."""
    from app import door
    lines = swap._old_lines(ledger, {"old_note": old_note}) if old_note is not None else None
    lines = swap._line_now(ledger, old_note, lines)     # (a line the card left is the learner's to pick again)
    if lines and sentences.same_line(text, lines):
        raise door.RouteError(SAME, "refused")


def _book_line(steps, lang, item, text):
    """BOOK-PLAY ⇄: the line pressed as a book's line, found by its item and text (`swap.book_line`: never by a time,
    which names no line in an audiobook split in files) -> (item id, the line as the book writes it), None when the item
    isn't a book's (a subtitle's line: the time path finds it). A line no longer in the book's text is GONE; the store
    busy just now is BUSY, as every line's read."""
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
    if got == swap.BOOK_GONE:
        raise door.RouteError(GONE, "gone")
    return got


def _online_line(steps, lang, item, text):
    """ONLINE-LINE: the line pressed as an online title's (`swap.online_line`: its transcript's) -> (item id, the line,
    its start ms), or None: not one, or a transcript kept without its times. GONE when it doesn't say it now. Refused in
    the title's own words when Connect can never fetch its video: bilibili.tv, or no link kept. A tick off, a sign-in
    missing or a hold is Connect's job's to say: the press is kept, its mark says which."""
    from app import door
    from app.connect import online, runner, swap
    from app.path_utils import SIDECAR_SUFFIX
    try:
        web = steps.online(lang, {"id": 0, "item_id": item})
        found = swap.online_line(steps, lang, item, text) if web is not None else None
        timed = web is not None and os.path.isfile(os.path.splitext(
            steps.subtitle(lang, {"id": 0, "item_id": item}) or "")[0] + SIDECAR_SUFFIX)
    except runner.Wait as e:
        raise door.RouteError(BUSY if e.reason == runner.LIBRARY_BUSY else e.reason, "busy") from None
    except Exception:
        log.info("Door: a transcript's line pressed couldn't be looked up", exc_info=True)
        return None
    if web is not None and web["site"] not in online.BROWSER_SITES:
        never = online.BILIBILI if web["site"] == "bilibili" else None if web.get("url") else online.NO_LINK
        if never:
            raise door.RouteError(never, "refused")
    if found is None and timed:
        raise door.RouteError(GONE, "gone")             # (no sidecar: the time path says it has no time)
    return found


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


def _too_late(swap, ledger, lang, word):
    """Why `take_back` took nothing back: the word's card is being made, is made, or its ask moved or ended since."""
    row = swap.open_ask_of(ledger, lang, word)
    if row is not None:
        return TOO_LATE.format(_way(row)) if swap._making(ledger, row["job_id"]) else TOO_LATE_OVER
    rows = swap._rows(ledger, "language = ? AND (word = ? OR card_word = ?)", (lang, word, word))
    newest = max(rows, key=lambda r: r["id"], default=None)
    return TOO_LATE_MADE.format(_way(newest)) if newest is not None and newest["state"] == swap.MADE else TOO_LATE_OVER


def _way(row):
    return WAY_SWAP if row["old_note"] else WAY_NEW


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
ASK_AFTER = "Card asked: its card is being made from the sentence before. This one replaces it right after."  # ASK-MOVE
ASK_NONE = "No card yet: {}."                   # Swap's wait, in Needs you's words (`needs._swap_wait_why`)
ASK_NO_NEW = "No new card yet: {}."             # SAYS-SO: … of a word that has its card (⇄), as Needs you's title says it


def _no_card(swap, row):
    """A waiting ask's `why`: no card yet, no new one (the word has its card) — or the reason alone where it says itself
    that there is a card (`swap.names_a_card`), never under *No card yet* (SAYS-SO)."""
    from app.services import needs
    why = needs._swap_wait_why(row["why"])
    if swap.names_a_card(row["why"]):
        return f"{why[0].upper()}{why[1:]}."
    return (ASK_NO_NEW if row["old_note"] else ASK_NONE).format(why)


def swaps_state(lang, since_ns, app):
    """`state`'s `swaps` (SPEC §3.4, JOURNEY-PENDING): the page's ⇄ / *Add now* asks read back from Swap's own record
    (`swap.journey_asks`: no second store) -> [{"id", "word", "line" (the key the page sent), "state", "why"}]:
    `pending` (asked, or its job waiting), `running`
    (Connect making its card now), `waits` (no line can make it: Needs you's reason and words) or `made` (made since
    the page's render from the line pressed: the page marks that line its card's). A pending one whose card waits for
    Connect's next start (`ASK_NEXT_START`) also says `retry`: True (19c) — the page lets a press again through, and the
    door answers the ask still open and tries Connect's start again (F4, `_start_connect`); so does one that waits for a
    press alone (no dictionary entry: `swap._move`). [] when there are none;
    raises when the record can't be read now (left out: the page keeps what it shows)."""
    from app import settings_manager
    from app.connect import ledger as ledger_mod, online, swap
    out, running = [], None
    settings = functools.lru_cache(None)(settings_manager.load_settings)       # (read once, only for a tick's reason)
    for r in swap.journey_asks(lang, since_ns):
        state, why = "pending", ""
        if r["state"] == swap.MADE:
            pressed = swap._parse_line_id(r["line_id"])
            item = pressed[0] if pressed else swap._parse_book_id(r["line_id"])
            if item is None or r["item_id"] != item:
                continue                        # made from another line: the next render shows its card
            state = "made"
        elif r["state"] == swap.WAITS:
            state, why = "waits", _no_card(swap, r)
        elif r["next"] and r["making"]:
            why = ASK_AFTER
        elif r["job_reason"] and r["job_state"] in ledger_mod.OPEN and not r["next"]:   # (the line before's wait: not its)
            # (its tick given or its sign-in chosen since: the job is tried again at Connect's next start, or at a press)
            said = online.still(r["job_reason"], settings)
            why = ASK_WAITING.format(said) if said else ASK_NEXT_START
        elif r["state"] == swap.ASKED and online.still(r["why"], settings):     # ONLINE-LINE: known at the press (`_why_it_waits`)
            why = ASK_WAITING.format(online.still(r["why"], settings))
        else:
            if running is None:
                running = _connect_running()
            if running and r["job_state"] in ledger_mod.IN_FLIGHT and not r["next"]:
                state, why = "running", ASK_MAKING
            else:
                why = ASK_SOON if running else ASK_NEXT_START
        row = {"id": r["id"], "word": r["word"], "line": r["line"], "state": state, "why": why}
        if why == ASK_NEXT_START or r["state"] == swap.WAITS and r["why"] == swap.NO_DEFINITION:     # (only a press asks again)
            row["retry"] = True                 # 19c: a press again is let through — F4's retry of Connect's start
        out.append(row)
    return out


def chosen_state(lang, since_ns, app):
    """`state`'s `chosen` (ASK-MOVE-2): the sentences chosen for words with no ask, each lit on the page as the one its
    card will take (`swap.chosen`) -> [{"word", "line" (the key the page sent)}]; raises when it can't be read now."""
    from app.connect import swap
    return swap.chosen(lang)


def held_route(body, app):
    """`lines/held` {lang, have} -> {stamp, lines} (ASK-WHY 2): the sentences Connect's cards hold now, as two lines are
    compared (`sentences.norm_line`), each with its cards' words, [[line, word, ...], ...] — the record every pick goes by
    (`ledger.used_lines`), so the page's ☆ never lies on one and its icon says whose it is. `have`: the stamp of the
    page's own copy: the same still, and only the stamp goes back. Chinese in the report's script, as the page's lines
    are. Refused (busy) when the record can't be read now: the page keeps what it shows."""
    import hashlib
    import json
    from app import door, settings_manager
    from app.connect import ledger as ledger_mod
    lang = body.get("lang")
    if lang not in LANGS:
        raise door.RouteError(NOT_READ, "refused")
    held = ledger_mod.held_lines(lang)
    if held is None:
        raise door.RouteError(BUSY, "busy")
    if lang == "zh" and held:
        from app.zh_script import convert, effective
        script = effective(lang, settings_manager.load_settings().get("zh_script"))
        said, held = held, {}
        for line, words in said.items():        # (two lines the card's own scripts told apart may be one here)
            held.setdefault(convert(line, script), []).extend(convert(w, script) for w in words)
    lines = [[line, *dict.fromkeys(words)] for line, words in held.items()]
    stamp = hashlib.blake2b(json.dumps(lines, ensure_ascii=False).encode("utf-8", "replace"), digest_size=8).hexdigest()
    return {"stamp": stamp} if body.get("have") == stamp else {"stamp": stamp, "lines": lines}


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
      learned the words of `cards` counted as known now, by the ✓ chip's own rule (`card_chip.known_words`): no day
              is said of them; None: not known
      queue   {"limit", "ahead"}: that deck's limit, and the new cards before the first of these not learned yet; None:
              not known
      other   {word: why}: its card is from another episode · left {word: why}: Connect made none, its own reason
              (`level.left_rows`, the ⋯'s *Not made from this episode*)
      waits   the words of `left` whose card comes all the same, no press · again: those of them Connect looks at again
              by itself (`_still_to_come`); the rest of `left` stays without one
      wait    why any other word has none yet: the episode's own wait (`feed`, what its row in the window says)
      coming  those words wait for a card (in line, or paused), not left without one
      open    its cards are still to come (not in line yet too, or not known for a moment): the page asks again
      off     *Cards made for you* is off: nothing waits"""
    from app import door
    lang, item, words = body.get("lang"), body.get("id"), body.get("words")
    if (lang not in LANGS or not isinstance(item, int) or isinstance(item, bool) or not 0 < item < 2 ** 63
            or not isinstance(words, list) or len(words) > CARDS_MOST or not all(isinstance(w, str) for w in words)):
        raise door.RouteError(NOT_READ, "refused")
    from app.connect import level
    from app.services import card_chip, prestudied
    store = prestudied._open(lang)
    try:
        row = store.item(item)
        if row is None:
            raise door.RouteError("That episode isn't in your library any more.", "gone")
        made = {w: [n for n in notes if isinstance(n, int)] for w, notes in store.made(item).items()}
        name = os.path.basename(row.get("rel_path") or "")
        rows = level.left_rows(lang, (item,), store, lambda _lang: (None, {(w, "") for w in words}, {name: words}))
        out = _cards_wait(lang, item, row, store)
    finally:
        store.close()
    made = {w: notes for w, notes in made.items() if notes}
    known = card_chip.known_words(lang) if made else None
    learned = None if known is None else [w for w in made if w in known]
    days, queue = _new_days(lang, {w: notes for w, notes in made.items() if w not in (known or ())})
    days.update(dict.fromkeys(learned or ()))   # (no day either: a page drawn before reads a day only beside `queue`)
    left = {r["word"]: r["why"] for r in rows if not r["carded"]}
    waits, again = _still_to_come(left, row)
    return {"cards": days, "learned": learned, "queue": queue, **out, "left": left, "waits": waits, "again": again,
            "other": {r["word"]: r["why"] for r in rows if r["carded"]}}


def _still_to_come(left, row):
    """(the words of `left` {word: why} whose card still comes by itself, those of them Connect looks at again): once what
    they wait for has moved (`level.relook`, never for a watched episode or one out of the order) or the episode is
    watched (`level.unwait`); a word left to its chosen or a better sentence is that one's job's."""
    from app.connect import ledger, level
    elsewhere = (ledger.LEFT_CHOSEN, ledger.LEFT_ELSEWHERE)
    looks = [word for word, why in left.items() if why == ledger.LEFT_WAITS or (
        why in ledger.LEFT_LOOKS and why not in elsewhere and level.wants(row))]
    return looks + [word for word, why in left.items() if why in elsewhere], looks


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


def _cards_wait(lang, item, row, store):
    """{"wait", "coming", "open", "off"} of `episode_cards`: why its words with no card and no reason of their own have
    none, in the words its row in the window has (`feed`), and whether their cards are still to come."""
    def said(wait, coming, still=False, off=False):
        return {"wait": wait, "coming": coming, "open": still, "off": off}
    from app import settings_manager
    from app.connect import feed as feeds, level, runner
    feed = feeds.Provider(lang, settings_manager.load_settings).feed()
    if not feed.on or feed.line == feeds.UNREADABLE:
        return said(feed.line, True, feed.on, off=feed.line == feeds.OFF_CONNECT)
    got = feed.items.get(item)
    if got is None or got.kind in (feeds.NOTHING, feeds.WAITS):
        if row.get("mined_at") or got is not None:
            if settings_manager.prestudied_only(settings_manager.load_settings()) and level.mark_waits(store, lang, row):
                return said(feeds.NEXT_LOOK, True, True)    # mined before, marked now: its new words' cards come
            return said(CARDS_REST, False)
        return said(CARDS_NOT_IN_LINE, True, True)
    if got.tip == runner.NOT_PRESTUDIED and row.get("prestudied_at"):
        return said(feeds.NEXT_LOOK, True, True)    # marked a moment ago: Connect hasn't looked since
    still = got.kind not in (feeds.FAILED, feeds.SKIPPED)
    return said(got.tip, still, still)


def clip_route(body, app):
    """`clip/cut` {lang, line_id} -> {url}: ▶ on a line the browser can't play (an .mkv) — its clip cut now, or the one
    kept (`clips.cut`), served by the door's one GET (`door.serve_file`: the URL's path, as SPEC §3.3 names it).
    {lang, line_ids, ahead: true} -> {ahead: n}: the page idle on a word asks its shown lines of the open episode cut
    before they are pressed (`clips.ahead`; answered at once — the one ask that doesn't stop a cut ahead,
    `journey_door._route`). Refused in the clip's own words (Connect off, Anki Miner absent or too old, no time in its
    file, gone, the video not on this PC, Anki Miner couldn't); the store busy is `busy`, as above, and a damaged
    library names *Repair*, in ▷'s own words (`play.unread`)."""
    from app import door, settings_manager
    from app.connect import clips, runner
    from app.services import play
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
    steps = runner.once_a_press(runner.Steps(settings))
    busy = _watch(steps)
    try:
        path = clips.cut(lang, line_id, settings=settings, steps=steps)
    except clips.Refused as e:
        said, kind = (BUSY, "busy") if any(busy) else (e.message, e.kind)
        if kind in ("busy", "gone"):        # (a damaged library's line reads as gone too: `swap.line_cue`)
            raise play.unread(lang, said, kind) from None
        raise door.RouteError(said, kind) from None
    url = door.serve_file(path, clips.kind(path))
    if url is None:
        raise door.RouteError("Surasura is closing.", "closed")
    return {"url": url[url.index(door.CLIP_PATH):]}
