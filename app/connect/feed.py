"""The window's Connect feed (P4.1 row 4.1.2): what the library's rows show of Connect — the *Mining* / *Waiting* /
*No video* stones and their hover — and Connect's line, from its status record (`app/connect/status.py`), in one read.

- `Feed`: `on` (Connect may run: `settings_manager.connect_on`; off, the line says why nothing runs — IK N4 — and the
  stones offer no action, IK S7), `mining` (the item ids whose cards are being made: `LibraryReader`'s `mining()`
  hook), `items` (`{item_id: Item}`: each item with an open job), `line` / `state` (U1's line: the quiet mark),
  `unseen` (*Needs you*'s badge) and `updating` (*Connect is updating your list*, F9: row 4.1.7's record flag).
- `Item(kind, words, tip, job, made, total)`: `kind` one of KINDS; `words` the status read out (hover, keyboard
  focus, a screen reader: `WORDS`); `tip` the job's own reason in plain words (a waiting stone's hover, C7; one with
  none says when Connect comes to it: NEXT_LOOK / NEXT_START, T2); `title` the episode's name (T3); `job`
  its id (*Mine anyway*'s); `made` / `total` its cards so far of the words picked (*Mining 3 of 12*); `progress` /
  `doing` a mining item's percent through the whole episode and its step in words (`status._progress`; laptop round
  5 #23), else None; `stoppable` True while *Stop* can be pressed (#47); `stopping` True from that press until the
  job has stopped (#56); `writing_cards` True while a stopping job's Anki Miner adds its cards (#BS0A1K).
- Kinds are told by the runner's and the Anki session's named reasons (`runner.NO_VIDEO`, `anki_session.CLOSED`, …)
  and the job's own `kind` (`asked`, row 4.1.3), never by a wording a test can't see.
- `Provider(language, settings_get)`: one per window and language, a worker's call. Off → the off Feed, nothing read.
  Each look takes Connect's `stamp` (two stats and a look at its lock) and reads the record only when it moved —
  keyed on the stamp the read itself took — so an unchanged Connect is the same `Feed` object (S19).

The window's own strings stay Mado's: `WORDS` are the words for what Connect is doing. Light (02 §5): the standard
library, the status record and the runner's names; no Qt, no Tk.
"""
import time
from collections import namedtuple

EVERY_S = 3                     # the window's tick while Connect is on (the Tk row's; `services.status.TICKS`)

Feed = namedtuple("Feed", "on mining items line state unseen updating")
# `miner` (Michi-U): the Anki Miner Connect knows of — the setup record's stat and its installer's version, the status
# stamp's last two parts (`miner_of`) — so a Feed moves when it does: the reader builds the rows' *Waits for Anki Miner*
# again and *Needs you* gathers again (an update by hand, or *Update*'s, followed). None before any look
Feed = namedtuple("Feed", Feed._fields + ("miner",), defaults=(None,))
# `asks` (NEEDS-LATE): what Connect asks of the learner now (`asks_of`), so a question that comes alone, the line and
# the rows as they were, still moves the Feed and *Needs you* gathers again. None before any look
Feed = namedtuple("Feed", Feed._fields + ("asks",), defaults=(None, None))
# `progress` / `doing` (laptop round 5 #23): a mining item's percent (0–99) and its step in words, else None
# `stoppable` (laptop round 8 #47): True while the item's job can still be stopped (`actions.stop`: before its cards
# are made, and not stopped already), else None
# `stopping` (laptop round 9 #56): True from your *Stop* until the job has stopped (*Stopping…*: no second Stop), else None
# `moved` (MV-2): a *No video* item whose video left its folder — that folder (`runner.moved_folder`), else None
# `title` (alpha 2's try, T3): the episode as Connect's record names it (the store's title, else its file's name) — the
# phase strip's 鉱 line names the episode being mined; else None
# `writing_cards` (#BS0A1K): True while a stopping job's Anki Miner is in its card-writing stage (never ended there:
# it finishes adding the cards it has ready), else None
# `since` (help cards): when its wait's reason was set (the ledger's `reason_at`, UTC "…Z"), else None
# `source` (Kantan-SD 6): the other episode a mining item's sentence is being cut from just now (Best), else None
Item = namedtuple("Item", "kind words tip job made total progress doing stoppable stopping moved title writing_cards "
                          "since source", defaults=(None, None, None, None, None, None, None, None, None))
# `waits` (SPOILER-SAFE, D1): how many of its words wait for a sentence from what you've watched (a `WAITS` item's)
Item = namedtuple("Item", Item._fields + ("waits",), defaults=tuple(Item._field_defaults.values()) + (None,))
# --- RR-FIX (B; Sonic's yes, 2026-12-10, a 3.0.26 Send report's *Mining · 4%* for 8.5 minutes): a MINING job's words
# while tsubasa listens to its audio (`listening_words`), shown in place of its percent, else None: `listening` the
# whole line (the hover, the bottom line: the Swap and its word, the minutes so far), `listening_pill` the pill's short
# one (an open row's pill ends at the ▶ before it: the whole line is ~316 px at 100 %, its room ~184)
Item = namedtuple("Item", Item._fields + ("listening", "listening_pill"),
                  defaults=tuple(Item._field_defaults.values()) + (None, None))
# `pressed` (MINED-BY-PRESS): how many cards were made one by one from an episode never mined itself (`status._pressed`),
# else None — on whatever item it has, or on one of kind PRESSED (its only news)
Item = namedtuple("Item", Item._fields + ("pressed",), defaults=tuple(Item._field_defaults.values()) + (None,))
# The words (PROVISIONAL): the minutes counted from the runner's saved start (`status._progress`'s `listening_at`),
# only on the hover and the bottom line. The pill (Sonic, 12-10: just the swap icon): ⇄ the app's swap mark
# (`loop_swap_flag`) — no ear, no minutes, never 🎧 (an audiobook's, `rows.HEADPHONES`); a plain job's pill one word
LISTEN_ROW = "Checking its subtitles match the audio"
LISTEN_PILL = "Checking"
LISTEN_MINUTES = "{doing} · {n} min so far"
LISTEN_UNDER_A_MINUTE = "{doing} · < 1 min so far"
SWAP_ROW = "Swap · 「{word}」 · {doing}"
SWAP_ROW_NO_WORD = "Swap · {doing}"
SWAP_PILL = "⇄"

# ANKI waits on Anki for you to act (closed, a prompt, another profile or none: `runner.anki_needs_you`, amber);
# ANKI_WAIT waits on Anki for something that clears by itself (you reviewing, Anki busy, another writer, one slow
# answer: a plain wait — alpha 2's try, T1). HELD waits on another of Connect's *Needs you* entries (its reason is the
# entry's words: amber, never a plain wait). SKIPPED: refused as not timed to its video and that entry dismissed —
# skipped until its timing, subtitle or video changes (or *Mine anyway*): no waiting episode (T2, Sonic's correction)
MINING, WAITING, ANKI, ANKI_WAIT, NO_VIDEO, NOT_TIMED, HELD, SKIPPED, BATTERY, ASKED = (
    "mining", "waiting", "anki", "anki_wait", "no_video", "not_timed", "held", "skipped", "battery", "asked")
# Michi-AB Stage B (AB-Q3): a book waiting while Anki Miner lines it up with its audiobook (`runner.lining_up`) — its
# line is the stone's words (*Lining up its audiobook… file 2 of 6*), with *Stop* while it can be stopped
LINING_UP = "lining_up"
# Mattias's field report (3.0.0, #5): an item whose newest job ended failed (Anki Miner stopped twice on its batch),
# no open job — `status`'s `failed`; its row offers *Try again* (`view_rows._connected`), whatever cards it made
FAILED = "failed"
# Kura-NT (based on Mattias's #454): an item whose newest job found no word to make a card from, no open job, no card
# ever made of it — `status`'s `nothing`: every word it holds has a card in Anki already; its row says so
# (`view_rows._connected`), never "cards you deleted". The strip and *Needs you* pass it by (no slot, no entry)
NOTHING = "nothing"
TOPPED = "top-up-press"     # a NOTHING item's `source`: a *Mine the new words* press made nothing (`level.TOP_UP_PRESS`)
# SPOILER-SAFE (D1, PROVISIONAL words): an item no open job holds whose newest pick left words waiting for a sentence
# from what you've watched (`status`'s `waits`) — its row says how many (`view_rows`); the strip and *Needs you* pass it
# by: Connect makes them by itself once their episode's lines are let in (`level.unwait`)
WAITS = "waits"
# MINED-BY-PRESS: an item with no other news that holds cards made one by one (⇄, *Add now*) and was never mined itself:
# its row and stone read as not mined (`stone_plan.not_mined`); the strip and *Needs you* pass it by
PRESSED = "pressed"
KINDS = (MINING, WAITING, ANKI, ANKI_WAIT, NO_VIDEO, NOT_TIMED, HELD, SKIPPED, BATTERY, ASKED, LINING_UP, FAILED,
         NOTHING, WAITS, PRESSED)
# A7N-3 (Sonic 2026-10-30): Connect's needs that are faults, nothing to decide — its own Generate failed. Red, never
# amber: ス says it as a Generate you start does (the window, `shell._connect_fault`); its card stays on *Needs you*,
# and an episode it holds is a plain wait (never HELD)
FAULT_KINDS = ("generate",)

# The status read out — the stone's words on hover and keyboard focus, and what a screen reader says (RS-6)
WORDS = {
    MINING: "Making its cards",
    WAITING: "Waiting to make its cards",
    ANKI: "Waiting for Anki",
    ANKI_WAIT: "Waiting for Anki",
    NO_VIDEO: "No video",
    NOT_TIMED: "Not timed to its video",
    HELD: "Waiting for you: see Needs you",
    SKIPPED: "Skipped: not timed to its video",
    BATTERY: "Waiting: on battery",
    ASKED: "Asked: its cards come next",
    LINING_UP: "Lining up its audiobook",
    FAILED: "Anki Miner stopped before its cards were made",
    NOTHING: "Nothing new to mine",
    WAITS: "Its words wait for a sentence from what you've watched",
    PRESSED: "Not mined yet",
}
# *Mine anyway* on a pairing hato placed by its name only (`verdict: untimed`, 09-hato-layer v2 §1.2; hato's
# wrong-episode finding): the warning W3.2's *Needs you* entry carries (row 4.1.9)
UNTIMED_WARNING = ("hato matched this subtitle to its video by name only: it may be another episode's. Mine anyway "
                   "only once you've checked it plays in time.")
WORDS["untimed"] = UNTIMED_WARNING
# The line while Connect may not run (IK N4: it says why nothing runs)
OFF_CONNECT = "Cards made for you is off: no cards are made."
OFF_AUTOMATION = "Everything is paused: no cards are made until you resume."     # C7 (PROVISIONAL): an old file's D29 off
UNREADABLE = "The cards' status can't be read just now."
# A waiting episode with no reason of its own, nothing in flight (alpha 2's try, T2: its words were the kind's alone):
# queued since Connect's last look — read at its next look while it runs (`runner.LOOK_EVERY_S`, or at once after a
# kick), else at its next start (a press such as *Mine now* starts it); while Connect updates your list, that
NEXT_LOOK = "Waiting its turn: within 2 minutes."   # runner.LOOK_EVERY_S (a test holds them equal)
NEXT_START = "Waiting for Surasura to start making cards: Mine now starts it."
NEXT_UPDATING = "Waiting while Surasura updates your list."
# Before the window's first look (laptop fixes B2-8, Michi's call): Connect not known to be on — `on` False, so the rows
# show no top line and no *Waiting* until a look finds it on (no flash of them with Connect off). Its `line` None: the
# status line never shows it (that line is the look's own)
NOT_LOOKED = Feed(on=False, mining=frozenset(), items={}, line=None, state="unknown", unseen=0, updating=False)


def _off(settings):
    why = OFF_AUTOMATION if (settings or {}).get("connect_enabled") else OFF_CONNECT
    return Feed(on=False, mining=frozenset(), items={}, line=why, state="off", unseen=0, updating=False)


def build(record, language, now=None):
    """The Feed of one language's status record (`status.read`'s) -> Feed (on). `now`: the clock a listening row's
    minutes are counted to (`listening_words`; a test's stand-in), else the time now."""
    from app.connect import actions, anki_miner, runner
    from app.connect import ledger as book
    rec = ((record or {}).get("languages") or {}).get(language) or {}
    running = bool((record or {}).get("running"))
    not_timed = {n.get("item") for n in rec.get("needs") or () if n.get("kind") == "not-timed"}
    need_says = {n.get("say") for n in rec.get("needs") or () if n.get("say") and n.get("kind") not in FAULT_KINDS}
    skipped = set(rec.get("skipped") or ())
    items, mining = {}, set()
    for job in sorted(rec.get("jobs") or (), key=lambda j: j.get("state") not in book.IN_FLIGHT):
        item_id = job.get("item")
        if item_id is None or item_id in items:
            continue                        # one stone an item: the job under way (PRESS-POWER: a press's goes before
            #                                 the episode's own), else its first open one (the record's order)
        reason = job.get("reason") or ""
        if job.get("state") in book.IN_FLIGHT and running:
            kind = MINING
        elif runner.no_video(reason):           # *No video*, or MV-2's line naming the folder it left
            kind = NO_VIDEO
        elif item_id in not_timed:
            kind = NOT_TIMED
        elif item_id in skipped:                # T2: a refusal you dismissed, whatever blanket wait it was given since
            kind = SKIPPED
        elif reason in need_says:               # held by another *Needs you* entry: it waits on you (adversary A3)
            kind = HELD
        elif reason == runner.ON_BATTERY:
            kind = BATTERY
        elif runner.lining_up(reason):          # Stage B: its audiobook lined up first (the row's line, *Stop*)
            kind = LINING_UP
        elif runner.anki_wait(reason):                  # the runner's one rule (laptop round 5 #24) …
            kind = ANKI if runner.anki_needs_you(reason) else ANKI_WAIT     # … and its one rule for amber (T1)
        elif job.get("kind") == "asked":
            kind = ASKED
        else:
            kind = WAITING
        if kind == MINING:
            mining.add(item_id)
        step = (job.get("progress") or None) if kind == MINING else None      # `status._progress`'s
        progress, doing = (step.get("percent"), step.get("doing")) if step else (None, None)
        stopping = True if job.get("stopping") else None
        writing_cards = True if stopping and step and (step.get("stage") or 0) >= anki_miner.CARDS_STAGE else None
        stoppable = (True if job.get("job") is not None
                     and actions.stoppable(job.get("state"), job.get("resume"), job.get("progress"))
                     and reason != runner.STOPPED_BY_YOU and not stopping else None)
        tip = reason or (_next(running, rec) if kind == WAITING else WORDS[kind])
        line, pill = listening_words(step, job, now) if step else (None, None)      # RR-FIX (B)
        items[item_id] = Item(kind=kind, words=WORDS[kind], tip=tip, job=job.get("job"),
                              made=job.get("made") or 0, total=job.get("words") or 0, progress=progress, doing=doing,
                              stoppable=stoppable, stopping=stopping,
                              moved=runner.moved_folder(reason) if kind == NO_VIDEO else None,
                              title=job.get("title") or None,
                              writing_cards=writing_cards, since=job.get("since") if reason else None,
                              source=(step.get("source") or None) if step else None,
                              listening=line, listening_pill=pill)
    for failed in rec.get("failed") or ():     # Mattias #5: after the open jobs — a new try's stone is its own
        item_id = failed.get("item")
        if item_id is None or item_id in items:
            continue
        items[item_id] = Item(kind=FAILED, words=WORDS[FAILED], tip=failed.get("reason") or WORDS[FAILED],
                              job=failed.get("job"), made=failed.get("made") or 0, total=failed.get("words") or 0)
    for item_id in rec.get("nothing") or ():   # Kura-NT: after the open jobs and the failed — a new try's is its own
        if item_id is None or item_id in items:
            continue
        items[item_id] = Item(kind=NOTHING, words=WORDS[NOTHING], tip=WORDS[NOTHING], job=None, made=0, total=0)
    for item_id in rec.get("topped") or ():    # SWAP-WHEN: a *Mine the new words* press that made nothing — said over
        if item_id is None or item_id in items:     # its ✓ (`view_rows`) until its next job
            continue
        items[item_id] = Item(kind=NOTHING, words=WORDS[NOTHING], tip=WORDS[NOTHING], job=None, made=0, total=0,
                              source=TOPPED)
    for item_id, n in rec.get("waits") or ():    # SPOILER-SAFE (D1): after the rest — an open job speaks first
        if item_id is None or item_id in items:
            continue
        items[item_id] = Item(kind=WAITS, words=WORDS[WAITS], tip=WORDS[WAITS], job=None, made=0, total=0, waits=n)
    for item_id, n in rec.get("pressed") or ():  # MINED-BY-PRESS: on the item's own news, else its only one
        items[item_id] = (items.get(item_id) or Item(kind=PRESSED, words=WORDS[PRESSED], tip=WORDS[PRESSED], job=None,
                                                     made=0, total=0))._replace(pressed=n)
    return Feed(on=True, mining=frozenset(mining), items=items, line=rec.get("line"), state=rec.get("state"),
                unseen=rec.get("unseen") or 0, updating=bool(rec.get("updating")),
                miner=miner_of((record or {}).get("stamp")), asks=asks_of(rec))


def asks_of(rec):
    """NEEDS-LATE: every question *Needs you* reads from one language's record, to compare with the last look's — which
    needs are open and their words, the swaps, the deleted cards, the tidies, the shelf's newest run, the newest gap, the
    spoiler offer. Never when one was looked at, nor how far a line-up is (`NeedsYou._lining` follows that)."""
    deleted, shelf = rec.get("deleted") or {}, rec.get("shelf") or {}
    return ([(n.get("id"), n.get("kind"), n.get("say")) for n in rec.get("needs") or ()], rec.get("swaps"),
            deleted.get("asked"), deleted.get("old"), rec.get("tidied"), rec.get("tidy_unsaved"),
            (shelf.get("runs") or [None])[0], rec.get("gap"), rec.get("spoilers"))


def listening_words(step, job, now=None):
    """RR-FIX (B): a MINING job's words while tsubasa listens to its audio (`status._progress`: the step's `LISTENING`
    words) -> (the whole line, the pill's) — *Swap · 「降り注ぐ」 · Checking its subtitles match the audio · 3 min so
    far* and *⇄* (a Swap names itself, the line its one word too; minutes from the saved start, *< 1 min* in the first;
    none without a start, or with one in the future or unreadable; the pill never counts) — or (None, None) while it
    isn't listening."""
    from app.connect import status
    from app.connect import ledger as book
    if step.get("doing") != status.LISTENING[1]:
        return None, None
    line, pill, at = LISTEN_ROW, LISTEN_PILL, step.get("listening_at")
    if isinstance(at, (int, float)) and not isinstance(at, bool):
        gone = (time.time() if now is None else now) - at
        if gone >= 0:
            n = int(gone // 60)
            line = (LISTEN_MINUTES if n else LISTEN_UNDER_A_MINUTE).format(doing=line, n=n)
    if job.get("kind") != book.SWAP:
        return line, pill
    word = job.get("word")
    return (SWAP_ROW.format(word=word, doing=line) if word else SWAP_ROW_NO_WORD.format(doing=line)), SWAP_PILL


def miner_of(stamp):
    """Michi-U: the Anki Miner part of a status stamp (`status.stamp`: the setup record's [size, mtime] and the
    installer's version, its last two parts) as a hashable value, or None."""
    if not isinstance(stamp, (list, tuple)) or len(stamp) < 2:
        return None
    record = stamp[-2]
    return (tuple(record) if isinstance(record, (list, tuple)) else record, stamp[-1])


def _next(running, rec):
    """A waiting episode's words when its job has no reason (T2): when Connect comes to it."""
    if not running:
        return NEXT_START
    return NEXT_UPDATING if rec.get("updating") else NEXT_LOOK


def with_asks(feed, asked):
    """Laptop round 8 #45 (a press shows at once): the Feed with an ASKED stone on every item you asked for (`asked`:
    item ids — the store's unanswered asks, `library.asked`, or the ones the window just wrote) that Connect's record
    doesn't show yet. Connect reads an ask at its next look (seconds, or after the step it is in); until then the stone
    says *Asked: its cards come next* from your own press. An item Connect already shows keeps Connect's stone, but
    one you stopped shows your *Mine now* at once. Pass the asks you just made (or ones newer than Connect's asks
    watermark, `ledger.asks_from_in`): an ask made while Connect was off is never mined (C1). Off
    (`feed.on` False: Connect won't run) -> the Feed as it is (no promise it can't keep). Nothing new -> the same Feed
    object (S19)."""
    if not feed.on:
        return feed
    from app.connect import runner
    new = [i for i in dict.fromkeys(asked or ()) if i is not None
           and (i not in feed.items or feed.items[i].kind == PRESSED or feed.items[i].tip == runner.STOPPED_BY_YOU)]   # *Mine now* on a stopped one
    if not new:
        return feed
    items = dict(feed.items)
    for item_id in new:
        items[item_id] = Item(kind=ASKED, words=WORDS[ASKED], tip=WORDS[ASKED], job=None, made=0, total=0,
                              pressed=getattr(feed.items.get(item_id), "pressed", None))
    return feed._replace(items=items)


class Provider:
    """Connect's feed for one window and language. `settings_get()`: the settings now (the settings service's `get`);
    `stamp` / `read`: `status.stamp` / `status.read` (a test's stand-ins). One look at a time (the window's worker)."""

    def __init__(self, language, settings_get, stamp=None, read=None, clock=None):
        self.language, self.settings_get = language, settings_get
        self._stamp, self._read = stamp, read
        self._clock = clock or time.time    # RR-FIX (B): a listening row's minutes (a test's stand-in)
        self._last = None           # (the stamp the read took, its Feed, the record read)
        self._on = True
        # P4.1 L2 (W1): the window's side. `latest()` the Feed the last look found (the library reader builds with it:
        # no second stamp a tick, row 4.1.13); `on_change()` called by a look that found another Feed (the reader's
        # `refresh`: the stones rebuilt) — one listener, the reader open now
        self._latest = None
        self.on_change = None

    def latest(self):
        """The Feed the last look found, or `NOT_LOOKED` before any (Connect not known on: `Feed.on` the one test).
        No read."""
        return self._latest if self._latest is not None else NOT_LOOKED

    def feed(self):
        """The Feed now (`_look`), kept as `latest()`: a Feed equal to the last is the last object (S19 — off, a
        record unreadable again, a stamp moved by nothing the window shows), and a new one tells `on_change`."""
        got = self._look()
        last = self._latest
        if last is not None and (got is last or got == last):
            return last
        self._latest = got
        if self.on_change is not None:
            try:
                self.on_change()
            except Exception as e:                  # a listener's fault never stops the look
                print(f"Connect's feed listener failed: {e}")
        return got

    def _look(self):
        """The Feed now: off → the off Feed, nothing read; the stamp unchanged → the same Feed object (S19); a record
        that can't be read → its own line (Connect's record says why), never a raise."""
        from app import settings_manager
        try:
            settings = self.settings_get() or {}
        except Exception as e:                  # settings caught mid-save: the unreadable line, never a raise
            print(f"Connect's feed couldn't read the settings: {e}")
            return Feed(on=True, mining=frozenset(), items={}, line=UNREADABLE, state="waiting", unseen=0,
                        updating=False)
        if not settings_manager.connect_on(settings):
            self._on, self._last = False, None      # turned on again: its first look reads
            return _off(settings)
        self._on = True
        try:
            from app.connect import status
            now = (self._stamp or status.stamp)(languages=[self.language])
            self._follow(settings, now)
            if self._last is not None and self._last[0] == now:
                _, last, record = self._last
                if not any(item.listening for item in last.items.values()):
                    return last
                # RR-FIX (B): tsubasa listening moves nothing Connect keeps — its row's minutes are counted again
                # from the record already read (no read; `feed()` keeps the last object while the words are equal)
                return build(record, self.language, now=self._clock())
            record = (self._read or status.read)(languages=[self.language]) or {}
            feed = build(record, self.language, now=self._clock())
            self._last = (record.get("stamp", now), feed, record)
            return feed
        except Exception as e:
            print(f"Connect's status wasn't read: {e}")      # the last good read stays keyed on its own stamp
            return Feed(on=True, mining=frozenset(), items={}, line=UNREADABLE, state="waiting", unseen=0,
                        updating=False)

    def _follow(self, settings, stamp):
        """Michi-U: an Anki Miner updated by hand is followed at once — the stamp's last part is its installer's version
        (`status.stamp`), and one the setup record doesn't hold yet has the checks run again on a thread and Connect
        kicked (`setup.follow_in_background`: in memory each look, no Settings visit, no 15-minute wait)."""
        if self._stamp is not None:
            return                                  # a test's stand-in stamp: no installer's version in it
        if not isinstance(stamp, (list, tuple)) or not stamp or not isinstance(stamp[-1], str):
            return                                  # no installer's version (not installed by its installer)
        try:
            from app.connect import setup
            if setup.to_follow(stamp[-1]):          # in memory each look; the settings copied only then
                from app.services.settings import thaw
                setup.follow_in_background(thaw(settings), self.language, stamp[-1])
        except Exception as e:
            print(f"Connect's feed couldn't follow Anki Miner's update: {e}")

    def mining(self):
        """`LibraryReader`'s hook: the item ids whose cards are being made."""
        return self.feed().mining

    def line(self):
        """The quiet mark's words."""
        return self.feed().line

    def every(self):
        """The tick: EVERY_S while Connect is on, none once a look found it off (the window asks again by name when
        a switch lands)."""
        return EVERY_S if self._on else None
