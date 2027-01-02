"""Connect's loop (P2.4 Part A; ORDER P2.4; P1.5 02-data-model §2, §2a, §4; 06-edges E1–E32): `surasura-cli connect`
without `--consume-only`. For every job the inbox queued (P2.1) and every level job (P2.2), in top-20 order, the next
day's words first:

    sync → known-sync → re-plan (generate first only when the plan can't serve) → pick → fit check → mine →
    backfill → junban → [generate after mining → junban] → sync

- **Once a run, never per episode** (02 §4): the session's sync (`anki_session.begin`, P2.3: before Connect reads
  what you studied), one known-sync, then the plan's verdict (P3.3, K78: `replan.current`). A move or a placement of
  counted items is **re-planned** — mined and ordered from the engine's re-plan, no Generate in the loop; known words
  moved, new files placed (P4.1 C5) or the level raised alone → mined first (from the provisional re-plan, or the
  list as it is), then **one Generate after mining** and a follow-up re-order from its plan, the level look on the
  new run (F11, `_after_mining`); a changed file, a lowered level, no plan, another engine → one Generate first, as
  before (`generate`'s own "nothing changed"; a failed one → *Needs you* with its log, E29, and mining waits for a
  current list). Prepared per language, the first time a language has work.
- **One Anki Miner batch at a time** (E19), each job's words in one batch. **The carded set is read again for every
  pick** (P2.2 adversary #3: a word a higher job just carded is skipped — `pick.carded` asks Anki itself), together
  with every word Connect has ever made (the store's `made_words`, G1.3-4: a card you deleted is never made again).
  **The profile is pinned from pick to mine** (P1.3-AM37 #5): Anki Miner's active profile looked at again at mine
  time; another one → picked again.
- **Every step saved before and after** (02 §2; the ledger's `set_state`): a killed Connect resumes from the last
  saved step. A batch left `running` is in doubt: its notes are found by the job's tag first (E25, E14), recorded,
  and only the words still in doubt are tried again — once; a second failure → *Needs you*. Nothing is mined twice.
- **Waiting** (02 §2, one reason at a time): Anki closed (E1), you reviewing (E2, asked before each write), another
  profile (E3) — the session's `waiting` —, on battery (E32), Anki Miner open (E8), another program writing Anki: each
  may end while Connect runs, so it **stays running and looks again every 2 minutes** at below-normal priority (02
  §2a) — or within UPDATE_LOOK_S of Anki being free again, when it was Anki that held them, and at once at a press
  (SOONER-CARDS: `_AnkiFree`, `kick.Ear`). No video (E15: a cloud placeholder is never opened), not timed (E16, named
  once in *Needs you*), a language Connect makes no cards in (E24; Chinese cards since Zh-C, 2026-11-12: `CARD_LANGUAGES`) and a setup Anki Miner lacks
  wait for the next start. Not timed (Michi-NT, Mattias #XP44T6): the same subtitle
  re-timed beside its video (tsubasa's own output) is checked in its copy's place and mined from when timed; a copy
  that changed since its check, or *Check again* (`actions.check_again`), lets it go again in this run. **It exits when no job is left**, or when every job left waits
  for the next start. **It never opens Anki** (Q4-16: only the window's *Open Anki for me*).
- **Never waiting with no window open** (Haya-CL, Mattias 3.0.2: "a bunch of surasura-cli.exe running after having
  closed Surasura"; lean, PROVISIONAL): those 2-minute looks go on only while a Surasura window is open (its running
  mark, `Steps.window_open`). When what is left only waits and no window is open — closed, crashed or killed — Connect
  exits instead of pausing, and a pause ends within UPDATE_LOOK_S of the last window closing; the window's next start
  (or hato's next hand-over) starts it again and the waits are read from the ledger as before. Work it can do now (a
  batch, a hato drop with the window closed) is still done first. And a Connect whose program folder now holds another
  build (`Steps.replaced`: Setup or a swap put a newer Surasura under it) stops at the next step boundary and starts the
  folder's own Connect (`connect_verbs._loop`): never an old version's Connect working on beside a new one.
- **One heavy job at a time on a gentle PC** (Haya-LD, 2026-11-20: `power.gentle` — few logical CPUs, little
  memory, or on battery): the next step that touches Anki waits while a Generate runs (GENERATE_FIRST, its `results`
  lock: `Steps.blocked`, after the battery), so a Generate goes in at Connect's next step boundary; an ask goes on
  (a press is the yes, as on battery). A strong PC mines beside a Generate as before.
- **A Generate the window holds for Connect goes in between two episodes** (GEN-YIELD, RR-48HWFH cause 2; Sonic's A,
  2026-12-04: the window held its automatic Generate while Connect mined, and Connect yielded only to one already
  running, so the journey and the level waited for the whole queue): before each episode that carries no ask, a
  Generate the window marks (`gentle.GENERATE_WAITS`) or one running (`Steps.generate_waits`) makes the rest wait
  with GENERATE_FIRST — never mid-episode, never mid-write — and the pause ends within UPDATE_LOOK_S of its end
  (`_generate_through`), mining going on from the same place. The rest of the window's background work that mining held
  for minutes takes its turn through the same mark and the same pause (REST-TURN, `Steps.gap_line`: REST_FIRST).
- **An item that left the top 20** before mining → dropped; once mining started → it finishes (E18). A job of another
  store (the library set up again: a new `store_id`) is dropped before mining (P2.1 adversary #12). Never one carrying
  an ask, nor a level job beyond the line on 3.0 (P4.1 C3, C4: `inbox.keeps`).
- **Asks first** (P4.1 C3): a job carrying an ask (*Mine now*, *Mine this*, *Mine it too*) goes before the top 20,
  the newest ask first; only a job an ask made (kind `asked`) makes again a word whose card you deleted (N15, IK S1);
  one for a book or a text ends skipped with K67's line (IK S3).
- **A missing tool** (🧭 Q4-2, RD-S10): Anki Miner absent → the job `skipped`, named; Backfill or Junban absent → that
  step skipped and named on the job (`skipped`), the loop goes on.
- **An update staged** (E26): the run stops at the next step boundary (the command line refuses to start one) —
  between two Anki Miner batches of a job too, and within UPDATE_LOOK_S of its 2-minute pause (P3.1 row 3.1.8, K99:
  the update waits for Connect, never kills it; the ledger resumes the job where it stopped).
- **The store:** one short write a batch (`library.record_batch`: the receipt + the made words, role `connect`); a
  write the window holds past the store's 5 s waits for the next look.

Every Anki call runs through `Steps` (the command line's own verbs, in this process); a test hands its own. Wrapped by
`app/batch_gc.py` (CLAUDE.md §6): nothing here keeps a reference cycle per job.
"""
import contextlib
import datetime
import json
import logging
import os
import shutil
import sqlite3
import threading
import time
from types import SimpleNamespace

from app import locks, path_utils, youtube_hold
from app.connect import anki_miner, browser, fit_check, inbox, level, stopping
from app.connect.lineup import SPEECH_ASK, SPEECH_FAILED     # Stage B: the speech model's question
from app.connect.ledger import (ASKED, BEFORE_MINING, FINISHED, IN_FLIGHT, LEFT_TOP, LEVEL, OPEN, PREPARE_KINDS, SHOW,
                                STOPPED_REASON, SWAP, Ledger)

log = logging.getLogger("surasura-cli")
_clock = time.monotonic          # Haya-LD: the run's and a batch's lengths (bound here: a test's own `time` stays its own)

LOOK_EVERY_S = 120              # 02 §2a: while every job waits on something outside Connect
OFFER_EVERY_S = 590             # Kura-AB3 A2 r2 S4: the paired books looked at for *Add audio* at the first look and
                                # about every 10 min after (by the clock since SOONER-CARDS: a look can come early)
EARLY_MAX = 3                   # SOONER-CARDS: `_AnkiFree`'s looks in a row on the door's word alone
UPDATE_LOOK_S = 5               # K99: inside that pause, an update staged is looked for this often
WAIT_S = 10.0                   # a verb's --wait inside the run (another Surasura writer, a Generate)
ALL_GONE_MIN = 10               # the deleted-card check: this many notes or more, all gone at once -> nothing marked

# The plain lines a waiting job shows (the status line's, never Needs you)
ON_BATTERY = "On battery: cards are made once this computer is plugged in."
# Haya-LD (3.0.18, PROVISIONAL words): on a PC that runs one heavy job at a time (`power.gentle`) the next step that
# touches Anki waits while a Generate runs (it holds `results`); the window wakes Connect at the Generate's end
GENERATE_FIRST = "Waiting for Generate to finish: this computer runs one big job at a time."
# REST-TURN (PROVISIONAL words): the same pause, for the background work the window held while cards were made
REST_FIRST = "A short break for new files and covers: this computer runs one big job at a time."
GAP_LINES = (GENERATE_FIRST, REST_FIRST)
ANKI_MINER_OPEN = "Anki Miner is open: close it to make cards."
# A2-6: told BUSY while Surasura's *Finish its setup* runs Anki Miner's setup (`anki_miner.setting_up`): nothing to close
SETTING_UP = "Anki Miner is finishing its setup: cards are made once it's done."
WRITER_BUSY = "Another program is writing to Anki."
SHELF_NO_JUNBAN = "The shelf is off: it needs Junban (順), which isn't installed. No more cards are made past the cap."
REVIEWING = "Waiting while you review in Anki."
ANKI_CLOSED = "Waiting for Anki: it isn't open."
# A call to Anki that failed while Anki answers (one slow or refused request: laptop round 5 review A1) — that
# episode's own wait on Anki — one that clears by itself (a plain wait, never amber: `anki_needs_you`) — and never
# one that holds every episode
ANKI_SLOW = "Waiting for Anki: it didn't answer in time."
LINE_ROLES = ("sentence", "sentence_furigana")      # the fields of a card that hold its sentence (`Steps.lead_lines`)
NO_VIDEO = "No video: its video isn't on this computer (or isn't downloaded yet)."
# Z-16 (Michi-AB A1/A5, PROVISIONAL): an audiobook's or a podcast's episode while Anki Miner mines audio — its audio file
# isn't found (`Steps.audio`), or one transcript spans several audio files (its lines can't be told apart by file)
NO_AUDIO = "No audio: its audio file isn't on this computer."
NO_TEXT = "Nothing to cut its cards from yet: this audiobook has no text of its own (its book's, or a question open)."
SEVERAL_FILES = ("One transcript for {n} audio files: Surasura can't tell which file each line is in, so its cards "
                 "wait. A subtitle file for each audio file, named like it, is mined.")
# Michi-AB Stage B (AB-Q2/Q3, PROVISIONAL): a book paired with its audiobook waits while Anki Miner lines them up (its
# cards then come with their sentence audio); the row says so with *Stop* (`lining_up`: the feed's LINING_UP)
LINING_UP = "Lining up its audiobook…"
LINING_UP_FILE = LINING_UP + " file {k} of {n}"
LINING_UP_MODEL = LINING_UP + " downloading Anki Miner's speech model first"
LINING_UP_BATTERY = LINING_UP + " once this computer is plugged in"
LINING_UP_STOPPING = LINING_UP + " stopping"
LINING_UP_AFTER = LINING_UP + " after another book's (one at a time)"
# NEEDS-TRUE (WALK-23's F10): what Anki Miner keeps of a line-up a stop, a pause or a close cut (PROVISIONAL words)
LINING_UP_KEPT = "Each audio file it finished stays, the one it was at begins again."
LINING_UP_STOPPED = "Lining up its audiobook stopped: press Mine now to go on. " + LINING_UP_KEPT
LINING_UP_STOPS = (LINING_UP_STOPPED, "Lining up its audiobook stopped: Mine now goes on from where it was.")   # (kept
#                                                                            in a ledger from before: a parked part's)
CHECKING_MODEL = "Checking its timing… downloading Anki Miner's speech model first"
# AB-Q2: the speech model's one question (once for the language, a standing *Needs you* line every book waiting on it
# holds: `actions.speech_model` answers it) — and, its download failed, asked again with Anki Miner's reason
SPEECH_NEED = "speech-model"
# Michi-T1 (Sonic 2026-11-17, PROVISIONAL label): every timed episode's audio heard before its mining, as #498 built it
# — off, a release is heard once, beside the mining (`Steps._heard`)
EVERY_EPISODE = "connect_spot_every_episode"
AHEAD_JOBS = 20                 # the next jobs a release is heard ahead for (`Steps.listen_ahead`: the top 20's size)
AHEAD_END_S = 8.0               # the longest the run's end waits for the check beside it (it ends within a slice)
LINEUP_PAIR = "lineup:"         # ledger meta: `lineup:<job id>` -> the pair a part waits on (its *Stop* reads it: B-9)
# AB-Q4: the one plain line of a book whose audiobook doesn't follow it closely, or skips passages (`lineup.partial_line`)
PARTIAL_NEED = "audiobook-partial"
# Mattias's field report (3.0.0, 2026-11-11 #5; PROVISIONAL words): a part Anki Miner stopped on twice — the job's
# reason (`status`'s `failed`, the row's *Try again*) and its *Needs you* line, which names the way on
MINE_FAILED = "Anki Miner stopped twice while making its cards"
MINE_FAILED_SAY = ("{title}: Anki Miner stopped twice while making its cards. Try again makes the rest; the cards "
                   "it made are kept.")
# … and a swap's (UKAI-FOLLOW item 4, PROVISIONAL words): one word's new sentence, never made, and what the swap does
# next by itself (`swap.after_failed`): another line, the learner's own again (never another in its place), or nothing
SWAP_FAILED_SAY = "{title}: ⇄ {whose} new sentence couldn't be made, tried twice. {next}"
SWAP_NEXT = {"other": "Another line is looked for next.", "same": "It is tried again later.",
             "none": "No other line is tried for now."}
# … and when its runs failed for some words alone (`ALONE`, below): which words, and Anki Miner's own words for why
# (Anki's *cannot create note …* in the field; a clip ffmpeg couldn't cut reads the same way: review r3 N1). Michi-RM3:
# its own *Needs you* kind (MINE_REFUSED: *Skip this word* beside *Try again*, `actions.skip_refused`); and when Anki's
# answer is its fields check's "unknown reason" — a cloze state, proven on DevTest: a field holds cloze marks on a note
# type that isn't a cloze one — the line says so in plain words (PROVISIONAL words)
MINE_REFUSED = "mine-refused"
MINE_REFUSED_SAY = ("{title}: Anki Miner couldn't make the cards for {words} ({why}){hint}. Skip this word and the rest "
                    "of the part is done, and it's never asked again. The cards it made are kept.")   # Kantan-B2 (B5)
UNKNOWN_REASON = "cannot create note for unknown reason"     # AnkiConnect's words for a cloze state of Anki's check
CLOZE_HINT = (": a dictionary's text for this word looks like an Anki cloze ({{c1::…}}), and Anki refuses it on "
              "this note type")      # (Mattias found it: a grammar dictionary's example sentences, 2026-11-12)
FAILED_KINDS = ("mine-failed", MINE_REFUSED)
# CRASH-COUNT (the lead, 2026-12-08, from SWAP-BOOK's register): a job that stops on the same error at every look (R15:
# the same kind of error at the same place) counts it, and at the second it ends `failed` as a part Anki Miner stopped
# on twice does (E11, `_fail_mining`: its cards kept, one *Needs you* line, the row's *Try again*) — never tried once a
# start for ever. Its own count, as FIT_TRY's: apart from `jobs.failures` (E11's Anki Miner crashes, read before every
# batch in doubt), so one of each never ends a part. And three errors in a row of any kind end it the same way (the
# lead, 12-09: A, B, A, B would loop for ever too) (PROVISIONAL words)
CRASH = "crash:"                # ledger meta: `crash:<job id>` -> {"how": its error's kind and place, "n": how many of
#                                 that one running, "all": how many errors running, any kind}
CRASH_TRIES = 2                 # the same error running
CRASH_ANY = 3                   # errors running, any kind
CRASH_FAILED = "Surasura kept stopping on an error while making its cards"
CRASH_FAILED_SAY = ("{title}: Surasura kept stopping on an error while making its cards ({error}). Try again makes "
                    "the rest; the cards it made are kept.")
LINE_UP_FAILED = ("「{title}」: Anki Miner couldn't line it up with its audiobook ({why}), so its cards are made without "
                  "sentence audio.")
# Kura-AB2 (Mattias's 3.0.0 field report, issue 3; PROVISIONAL): a book about to be mined with no audiobook paired
# asks first — ONE standing *Needs you* question a book (its first part's need: every part held by its words,
# `feed.HELD`), *Pick its audiobook…* (the window pairs it: `Store.pick_audiobook_book`) · *Mine without audio*
# (`actions.book_audiobook`) · *Dismiss* (mined as the book). Its record and answer live in the ledger's meta, by
# language: `BOOK_ASKED<lang>:<item>` -> {key, epub} (the part it is asked by), `BOOK_SAID<lang>:<key>` -> the answer
# (`book_key`: the EPUB's sha256, else its path). Never a book already paired, never once the speech model was
# declined, never without Anki Miner's `sync`.
BOOK_AUDIO_NEED = "book-audiobook"
BOOK_AUDIO_ASK = ("Do you have 「{title}」's audiobook? Its cards can carry the narrator's voice: pick it, or mine the "
                  "book without audio.")
BOOK_ASKED, BOOK_SAID = "book_audio_asked:", "book_audio_said:"
# Kura-AB3 A2, cut down by AUDIO-FILL (3.0.21, Sonic § 106 decision 10; the lead's Q1): a book paired with its
# audiobook after Connect made cards from it — text-only — needs its line-up before *Card sound* can give those cards
# the narrator (`sound_source`'s AUDIOBOOK). ONE standing *Needs you* line a book (on the audiobook's item, as AB-Q4's
# line), asked once (`ADD_AUDIO_ASKED<lang>:<book key>` -> {epub, item, title, notes, stage}) while it waits for its
# line-up: its press (`actions.add_audio`) asks *Mine now* on its first part, whose job lines it up. Looked at for each
# paired book at `run`'s looks whatever the queue (`_add_audio_offers`, every OFFER_EVERY_S: a book mined out has no
# job) and at a part's own line-up. Once lined up, nothing is asked: the line goes, and Card sound's day memo is dropped
# (`card_sound.forget`), so *Add sound*'s count holds the book's cards at the pass's end. The write is Card sound's.
ADD_AUDIO_NEED = "book-add-audio"
# AM-FIX 2 (the lead's ruling 2): a swap whose card only `render` can make, with an Anki Miner without it — ONE standing
# *Needs you* line for the language (`swap.UPDATE_TO_SWAP` · *Update*, Connect's update offer), every such swap waiting
# on it; fixed by itself at the next swap `render` answers (`Steps.swap_new_card`)
SWAP_UPDATE_NEED = "swap-update"
ADD_AUDIO_ASKED = "add_audio_asked:"
ADD_AUDIO_WAIT = ("「{title}」 has its audiobook now. Line them up, so the cards Connect made from it before can get the "
                  "narrator's voice? It can take many hours.")   # (PROVISIONAL words)
# ... once pressed, what that line says in place of its question (`status._lining`; PROVISIONAL words)
ADD_AUDIO_NEXT = LINING_UP + " it comes next"
ADD_AUDIO_TURN = LINING_UP + " after the cards being made now"
ADD_AUDIO_HELD = "Its audiobook isn't lined up yet. {why}"
ADD_AUDIO_MINING = "Its first part's cards are being made now."     # (without its line-up, or begun before the press)
ADD_AUDIO_ANSWER = "it waits for your answer about Anki Miner's speech model, on this page."
ADD_AUDIO_LONG = " · it can take many hours"
ADD_AUDIO_UNREAD_S = 30         # an ask not read by then: is it still asked, or was it undone (the question again)?
ADD_AUDIO_WAITING, ADD_AUDIO_LINED, ADD_AUDIO_GONE = "waiting", "lined", "gone"   # the record's stage: offered
# before its line-up / after / it can't be lined up any more (its line fixed)
NO_AUDIOBOOK, DISMISSED = "none", "dismissed"     # *Mine without audio*; the card dismissed
# AUDIO-FILL (3.0.21, Sonic § 106 decision 10): a part's new cards are noted for *Card sound* when it fills
# (`card_sound.queue_new`), and once the run's jobs are through its automatic pass gives them their real sound — and,
# while the AI voice is on and the PC quiet, the cards due in its window their AI clip (`_card_sound`). The book's
# *Make AI audio* answer, Best's AI mark and the AI voice's own waiting list are gone: a book's cards are mined as the
# sentence card (BOOK-CARD), and Card sound makes each one the learner's audio card again once it has sound.
# Kura-AB3 (PROVISIONAL): an audiobook's own timed subtitle lines its book up when its last cue ends inside the audio's
# length and this much (a subtitle of a longer cut is another recording's); its spot-check's answer of its own: *Trust
# my subtitles' timing* on (never listened to)
OWN_SLACK_S = 30.0
OWN_TRUSTED = "trusted"
# MV-2 (Sonic: yes, 2026-10-23): a source folder's episode whose video left the folder it was in, the source folder
# still there (`video_left`) — the same *No video* wait (`no_video`), its line naming the folder; the window's *Find
# its folder* adds the folder picked as a source, and the store's join (MV-1) does the rest
MOVED = "This episode's video isn't where it was ({folder})."
# E24: the languages Connect makes cards in — Chinese too since Zh-C (2026-11-12: Anki Miner 3.12's Chinese, Sonic's
# "Yes to the Chinese leans"). `CHINESE` is the reason a 3.0.x ledger's Chinese job may still carry: such a job is
# picked up again at Connect's next start like any waiting one
CARD_LANGUAGES = ("ja", "zh")
CHINESE = "Chinese cards come later."
# Laptop round 8 #47 (LF4-5 ⭐ A): a job you stopped waits for your next ask; the cards it made are kept
STOPPED_BY_YOU = STOPPED_REASON
# Laptop round 9 #56: an open job with no reason of its own while Connect works on another (`status` computes it for
# the record; never written to the ledger)
TURN = "Waiting its turn: Surasura is making another episode's cards now."
# Laptop round 8 #49 (LF4-1 ⭐ A, PROVISIONAL): a level raise's job for an episode you've watched, or whose video is gone
WATCHED = "you've watched it: its new words go to the episodes ahead of you"
# PRESTUDIED-MINE (3.0.20, Sonic § 101 2; PROVISIONAL words): *Mine only episodes I've pre-studied* on — an episode
# Connect would mine on its own waits for the journey's pre-studied mark (`held_by_prestudy`, `_prestudied_switch`):
# parked for the run, never dropped; a mark kicks Connect (`services.prestudied`) and any kick lets it go (`_woken`)
NOT_PRESTUDIED = "Waiting until you pre-study it in the journey (Mine only episodes I’ve pre-studied is on)."
# Kantan-MO (the mining model, dup-a): a level raise mines no episode again — a level job queued before the update and not
# started yet is dropped (one under way finishes, by its own words)
# TOP-UP (3.0.21): a raise's job from before 3.0.18 (source `level`), not started — the top-up's jobs replace it
LEVEL_DROPPED = "a level job from before 3.0.18: Connect now tops up a mined episode's new words by itself"
# The cap's window (Kantan-MO): a card's place in the study order — yours and a pinned show's first, a word off the
# list after every word on it
FRONT = -1
OFF_LIST = 10 ** 9
YOURS, PINNED = "yours", "pinned"       # a counted card that isn't an episode's: yours first, a pinned show's first
# VIDEO-SEASON (PROVISIONAL): a best sentence's job whose video isn't here, its words moved to lines that can be made
REHOMED = "Its video isn't on this computer: its words' cards come from other episodes."
LEVEL_NO_VIDEO = "Its video isn't on this computer: its new words' cards wait for it."
# Alpha 4 M1 (Sonic 2026-10-27: "I honestly don't want to ever have to open anki miner. Ever."): until Anki Miner reads
# books (`anki_miner.mines`: round 2's Z-9), a book's or a text's job — Connect's own, an ask, a gap's — is set
# aside with this line (`_books_aside`): never picked, never a *No video* card, nothing on the circles. Once Anki Miner
# reads them, they're queued again by themselves (`ledger.reopen_skipped`): nothing to undo. K67's asked-only rule is
# this one now.
BOOKS_WAIT = "Waits for Anki Miner to read books: Surasura makes its cards by itself once Anki Miner can."
# A4M1-3 (lean taken, PROVISIONAL): an audiobook's or a podcast's the same way, until Anki Miner mines audio (Z-16)
AUDIO_WAIT = "Waits for Anki Miner to mine audio: Surasura makes its cards by itself once Anki Miner can."
# M1 (PROVISIONAL words): a manga part the same way, until Connect mines manga (M3, Z-14)
MANGA_WAIT = "Surasura doesn't make cards from manga yet: it makes these by itself once an update of Surasura does."
WAIT_REASONS = {"books": BOOKS_WAIT, "audio": AUDIO_WAIT, "manga": MANGA_WAIT}   # `library.waits_for`'s kinds -> its line
# Netflix and Disney+ (鵜 Ukai SPEC §6 U-S4, by mattias in #474; `app/connect/browser.py`): their video is never fetched
# (DRM: nothing tries). The job picks its words from the transcript's own cues, hands their lines to Ukai and waits
# with this line until Ukai has recorded them in the browser (`_browser_clips`); each clip then goes to Anki Miner as a
# video of its own. The lines it couldn't record are said once (BROWSER_LOST, the first and how many more: *Needs you*
# keeps one entry an episode) and asked for again by a *Mine*.
# (PROVISIONAL words.) Only while Ukai's half is on (`door.ukai_on`, via `online.is_online`).
BROWSER_WAIT = browser.WAIT
BROWSER_LINE = "browser-line"           # *Needs you*'s kind for a line Ukai couldn't record
BROWSER_LOST = "{title}: the line at {at} (「{text}」) wasn't recorded by Ukai ({why}). Mine it to ask again."
BROWSER_LOST_MORE = ("{title}: {count} lines weren't recorded by Ukai — the first at {at} (「{text}」, {why}). Mine it to "
                     "ask again.")
BROWSER_NONE = "None of its lines were recorded by Ukai: Mine it to ask again."
BROWSER_NO_CUES = "Its transcript keeps no line times, so Ukai can't record its lines: send it again from Ukai."
# Z-9: a book or a text Anki Miner couldn't open (`SOURCE_UNREADABLE`, with its reason) — *Needs you*, plain: nothing
# here sends you to Anki Miner (alpha 4 M1); the job is tried again at Connect's next start
BOOK_UNREADABLE = "{title}: Anki Miner couldn't read this book or text ({why})."
UNKNOWN = "unknown"         # `Steps.waiting_items`: an audio item whose video can't be looked for now (never moved)
# Alpha 6 try #6: the list a Generate left unfinished (`verbs.UNFINISHED`) is a wait for the language, never *Needs
# you*: every episode waits with this line (`holds_every`), the next look prepares again (Connect Generates when no one
# else has) and a finished list ends it
NO_LIST = "Waiting for a current list: Generate didn't finish."
LIBRARY_BUSY = "Surasura's library is busy: tried again shortly."
STOPPED_FOR_UPDATE = "Surasura is installing an update."
ANKI_OFF = "Anki is switched off for this run (SURASURA_NO_ANKI_SYNC)."
NO_WORDS = "no words to make cards from"
SWITCHED_OFF = "Cards made for you was switched off."
PAUSED = "Paused: click Anki Miner's circle at the bottom left to go on"    # Mado-PZ: the run's stop and a cut job's
#   wait (never a Stop of yours: it goes on from its step at the next start, `_stopped`)
# Kantan-G (Sonic 2026-11-19: a pause stops all a circle runs by itself): Connect's own steps that belong to another
# circle wait on that circle's pause — ス its Generate, 順 its Backfill and re-order, Anki its syncs (the session's, the
# known-words sync, the pending AnkiWeb sync at its exit). The wait's words are the window's one shared line
# (`app/qt/strings.PAUSED_WAITS`, a test holds them together); a job parked on one goes on from its step once that
# circle resumes (`_woken`; the window's resume kicks Connect)
PAUSED_WAITS = "{what} · {circle} is paused · click it to resume"
GENERATE_PAUSED = PAUSED_WAITS.format(what="Your list waits for its Generate", circle="ス")
JUNBAN_PAUSED = PAUSED_WAITS.format(what="Backfill and the re-order wait", circle="順")
CIRCLE_WAITS = {"surasura": GENERATE_PAUSED, "junban": JUNBAN_PAUSED}     # its circle -> the wait's words (`_woken`)
# Haya-CL: the program folder now holds another build (a newer Surasura installed under a running Connect)
REPLACED = "Surasura was updated: the new version makes the cards from here."
# Haya-CL 3.0.17 (Sonic's laptop, #8158GX: Connect mined on after the window closed; the lead: every child the window
# starts ends with it; PROVISIONAL): a Connect that worked beside a window stops when it closes — at the next step
# boundary, and the job under way is cut as a pause cuts it (its cards so far kept), going on from its step at the
# next start (the window's start kicks Connect). One started with no window open (hato's hand-over) never saw one: it
# does the work it can do now, then ends (3.0.3's lean)
WINDOW_CLOSED = "Surasura was closed: this goes on from here when you open it again."
# START-OVER (3.0.24; the 3.0.23 cut's 323f: Start over refused while a Connect waited beside its gate's window, and
# *Try again* never ran): a Start over or Put back waiting for the other programs (`profile_reset.stopping_connect`)
# stops the run at its next step boundary — in its pause within UPDATE_LOOK_S — and cuts a job under way as a pause
# cuts it (its cards so far kept, never your Stop). A Start over that runs sets the ledger aside; one that doesn't
# (*Not now*, refused) leaves the job to go on from its step at the next start. Words PROVISIONAL
STOPPED_FOR_START_OVER = "Stopped for Start over: if it doesn't run, this goes on from here at the next start."
# MOVE-STOPS (3.0.25; Sonic 12-04: *Move my library* stops card making too): the same stop for a library move (or its
# Undo) waiting (`stopping_connect` names it LIBRARY_MOVE); only its words differ. Words PROVISIONAL
STOPPED_FOR_LIBRARY_MOVE = "Stopped while your library moved: this goes on from here at the next start."
STOPPED_FOR_MOVES = (STOPPED_FOR_START_OVER, STOPPED_FOR_LIBRARY_MOVE)
WINDOW_LOOK_S = 2               # while a program runs, the window is looked for at most this often (a few file reads)
MINER_ABSENT = "Anki Miner isn't installed"
# ASK-SONIC P2.4-8 ⭐ (a): with your list in another language, Connect waits rather than replace it with its own
# Generate (False: it goes ahead, as before)
WAIT_FOR_OTHER_LIST = True
OTHER_LIST = "Waiting: your list is in {}. Cards are made once a Japanese list is current again."
LANGUAGE_NAMES = {"ja": "Japanese", "zh": "Chinese"}

# `Steps.order`'s answer when the plan can't serve the re-order now and the Generate after mining will (P3.3, F11)
DEFERRED = "deferred"

# MEDIA-EXPECTED (DISCORD-1204 bug 1; Sonic 2026-12-04: only media the card was set to have): a card Anki Miner made
# without the sentence audio or picture its fields are mapped for (`Steps.media_fields`) is no card — Connect deletes its
# own new note and the word goes in the next batch once more (`NO_MEDIA`, unsettled); a second time it is
# `media_failed` (the episode's *Not made from this episode*) and one *Needs you* line for the episode (PROVISIONAL
# words). Ledger meta `media_short:<job id>` -> {"tried": [[word, reading]…] once short, "delete": [note id…] still to
# delete, "failed": [word…] short twice}
NO_MEDIA = "no_media"
MEDIA_SHORT = "media_short:"
NO_MEDIA_NEED = "no-media"
NO_MEDIA_SAY = ("{title}: the {cards} for {words} came out without the sound or picture {they} should have, twice, so "
                "Connect didn't keep {them}. Mine again on the episode tries once more.")

# Anki Miner's settled outcomes: a word with one of these is never sent again for the job
UNSETTLED = (None, "uncertain", "not_attempted", NO_MEDIA)
VIDEO_EXTENSIONS = (".mkv", ".mp4", ".webm", ".avi", ".m4v", ".mov", ".ts")
TS_MIN = 1 << 20                # a `.ts` under this size is TypeScript, not a video (K6, S9: by the listing's stat)


def mac_copy(name):
    """Is this a Mac's `._` copy (AppleDouble, on a NAS or exFAT drive: metadata, never a video or a text)? The one dot
    rule — Connect's video index and the library's look (`sources._listing`) both ask it; any other leading dot is a
    name (`.hack SIGN - 01.mkv`, a `.hack` folder). The folders a Mac makes are `library_store.SKIP_DIRS`'."""
    return name.startswith("._")


def video_name(name):
    """Can a file of this name be a video? One of VIDEO_EXTENSIONS, and never a Mac's `._` copy (`mac_copy`). The
    name's half of `video_file`, for a listing before its stat."""
    return not mac_copy(name) and name.lower().endswith(VIDEO_EXTENSIONS)


def video_file(name, size):
    """Is a listed file a video? `video_name`, and never a `.ts` under TS_MIN (TypeScript). `size`: the listing's stat,
    nothing read. Connect's video index (`videos._list`) reads it; the library's look and Needs you's video listing are
    to call it too (asked of their owners), so that what counts as a video file is one rule."""
    return video_name(name) and not (name.lower().endswith(".ts") and size < TS_MIN)
_PLACEHOLDER = 0x1000 | 0x40000 | 0x400000      # OFFLINE · RECALL_ON_OPEN · RECALL_ON_DATA_ACCESS (a cloud file)


class Wait(Exception):
    """A job waits: `reason` (plain words), `look` (True: it may end while Connect runs — look again in 2 minutes),
    `resume` (the step it goes on from; None: from the start)."""

    def __init__(self, reason, look=True, resume=None):
        super().__init__(reason)
        self.reason, self.look, self.resume = reason, look, resume


class Needs(Exception):
    """Something only you can fix: named once in *Needs you* (`kind`, `say`); the job waits for the next start.
    `whole`: the language's trouble, never the episode's (a setting, Anki Miner's setup, the library): recorded once
    for the language (no item), whatever the number of episodes it stops (alpha 6 try #6). `standing` (Michi-YT): the
    language's trouble recorded once as `whole` is (no item), but only the episodes it reaches wait on it (an online
    title's download: the others go on). `once` (Michi-YT): the episode's own trouble that stays as it is (a private
    video): counted once while it stands, never again at each start once seen (`Ledger.need(standing=)`)."""

    def __init__(self, kind, say, whole=False, standing=False, once=False):
        super().__init__(say)
        self.kind, self.say, self.whole, self.standing, self.once = kind, say, whole, standing, once
        self.waiting = None                 # AM-DICT: a re-import's (dictionaries, profile)


class Skip(Exception):
    """A step's tool isn't installed (`why`): the step is skipped and named."""

    def __init__(self, why):
        super().__init__(why)
        self.why = why


class Repick(Exception):
    """What the words were picked for changed (Anki Miner's profile, the pairing): pick again."""


class _Asked1:
    """A `cancel` already set: `anki_connect.patient` asks once and never waits out a busy Anki."""

    @staticmethod
    def is_set():
        return True


_NO_WAIT = _Asked1()


class _Again(Repick):
    """Pick again from the same subtitle in other bytes (`_fit`) — the one beside its video (Michi-NT), or its library
    copy re-timed by tsubasa (Michi-NT2) — never a change of what the words were picked for: it counts as none of
    `_job`'s re-picks (each at most once a pass: `_fit` never switches from the file beside, a job is re-timed once)."""


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(loaded, languages, steps=None, ledger=None, sleep=None, cancel=None, looks=None):
    """The loop, until no job is left (or every job left waits for the next start) -> a summary per language:
    {"done", "dropped", "skipped", "failed": [item ids], "waiting": {item id: reason}, "needs": [say, …]}, plus
    "looks" and, when it stopped early, "stopped". `looks`: at most this many looks (tests); `cancel`: an Event;
    `sleep`: a test's own pause, called once with the whole of it (default: `time.sleep` in UPDATE_LOOK_S steps,
    ended early by an update staged)."""
    steps = steps or Steps(loaded, live=True)
    steps.lower_priority()
    _window_gone(steps)                     # a window open as Connect starts: the one it ends with (Haya-CL 3.0.17)
    began = _clock()
    _say_machine(languages)                 # Haya-LD: the run's start, and how this PC runs its heavy jobs
    _sweep_online(steps)                    # Michi-YT: a video a killed Connect left goes before anything else
    _release_check(loaded)
    own = ledger is None
    ledger = ledger or Ledger()
    summary = {"languages": {lang: _empty() for lang in languages}, "looks": 0}
    for lang in languages:                  # F9: a crash's *updating your list* mark is cleared by the next run
        _updating(ledger, lang, False)
        _working(ledger, lang, False)       # alpha 3 A2: and its *working through the episodes* mark
    prepared = set()            # the languages whose sync, known-sync and Generate ran this run (02 §4: once)
    begun = set()               # the languages this run has worked on (the status line's *i of n* counts from then)
    undos_looked = set()        # the languages whose half-done undos this run has finished (once a run)
    parked = {}                 # jobs waiting for the next start: never tried again this run (adversary P2.4-A #11)
                                # — {job id: its ask when parked}; a newer ask tries it again (#42, review r42 #3)
    mining = None               # SORT-BAR: `kick.MINING`, held while a look works, never in the pause between looks
    kicked = False              # NEEDS-LATE: a kick no offers look answered yet
    offered = None              # when the last offers look was (`_clock`)
    early = 0                   # SOONER-CARDS: the looks in a row Anki's coming free brought, still waiting on it

    def woken():
        nonlocal kicked
        woke = _woken(steps, ledger, parked)
        kicked = kicked or bool(woke)
        return woke
    try:
        while True:
            mining = _take_mining()
            if mining is None:              # a Sort again or Put back holds it: the look waits for its end
                stop = _stop(steps)
                if stop:
                    summary["stopped"] = stop
                    return summary
                if not _pause(LOOK_EVERY_S, sleep, cancel,     # (a window gone is `_stop`'s, at the next try)
                              lambda: steps.update_staged() or _start_over(steps) or _replaced(steps)
                              or not _mining_in_use()):
                    summary["stopped"] = "cancelled"
                    break
                continue
            summary["looks"] += 1
            woken()                         # a kick before this look is answered by it: no extra look after (S19)
            offers, kicked = kicked or offered is None or _clock() - offered >= OFFER_EVERY_S, False
            if offers:
                offered = _clock()
            _copy_changed(ledger, parked)   # Michi-NT: a not-timed episode's subtitle fixed meanwhile
            outside = work = battery = unread = generate = False
            held, on_anki = False, []       # Anki held this pass at its door; its episodes' own waits on Anki
            for lang in languages:
                stop = _stop(steps)
                if stop:
                    summary["stopped"] = stop
                    return summary
                if _consume(steps, ledger, lang):
                    outside = work = unread = True      # the inbox couldn't be read: looked at again, never lost
                if lang not in undos_looked:    # an undo a kill left half-way: finished whatever else runs (#5)
                    undos_looked.add(lang)
                    _finish_undos(steps, ledger, lang)
                _answers_cut_off(ledger, lang)
                if offers:                      # Kura-AB3 A2 r2 B1: whatever the queue (a book mined out has no job);
                    _add_audio_offers(steps, ledger, lang)      # a kick's look too (an audiobook laid beside it since)
                if not _open_jobs(ledger, lang, parked) and not _swap_due(ledger, lang):
                    _gone_look(steps, lang)     # nothing to mine: the deleted-cards look all the same (once a run)
                    continue                    # (SWAP-WHEN: a swap waiting is work, its job made in `_language`)
                work = True
                if lang not in begun:
                    ledger.mark_run(lang)
                    begun.add(lang)
                out = summary["languages"][lang]
                earlier, out["waiting"] = out["waiting"], {}    # this pass's waits alone, then added to the run's
                try:
                    outside |= _language(steps, ledger, lang, prepared, parked, out)
                finally:
                    _online_pass_over(steps, ledger, lang, parked)
                    _working(ledger, lang, False)   # the pass ended: what is left waits for the next look (A2)
                battery |= ON_BATTERY in out["waiting"].values()
                generate |= any(line in GAP_LINES for line in out["waiting"].values())
                if out.pop("held", False):
                    held = True
                else:
                    on_anki += [why for why in out["waiting"].values() if anki_wait(why)]
                out["waiting"] = {**earlier, **out["waiting"]}
                _said(steps, lang, out)
                stop = _stop(steps)                 # staged or switched off while its jobs ran: this step boundary
                if stop:
                    summary["stopped"] = stop
                    return summary
            mining = _let_go(mining)        # the look's work is done: what is left only waits (Sort again may run)
            if summary.get("stopped"):
                break
            if looks is not None and summary["looks"] >= looks:
                break
            if not work or not outside:
                # nothing to look at again — unless a kick came during this pass (a video linked while Connect mined
                # another episode: Michi-VF review B1) and let a parked job go: then one more pass, never an exit
                # that leaves it parked for a start no one makes (a link puts nothing in the inbox). PRESS-WAIT: or left
                # its ask in the inbox after the pass last read it — never read only by the next Connect, after the sync
                if not (woken() and any(_open_jobs(ledger, lang, parked) or _swap_due(ledger, lang)
                                        or _unread(steps, lang) for lang in languages)):
                    if kicked:                  # NEEDS-LATE: this run spent the kick: its audiobook asked about now
                        for lang in languages:
                            _add_audio_offers(steps, ledger, lang)
                    break
                continue
            if not _window_open(steps):
                # Haya-CL: what is left only waits and no Surasura window is open: Connect ends here, never a
                # surasura-cli.exe looking every 2 minutes for hours after the window closed; the window's next start
                # (or hato's next hand-over) starts it again, and the ledger keeps every wait
                summary["no_window"] = True
                if unread:
                    summary["inbox_unread"] = True      # `connect_verbs._loop`: no start again for its pending inbox
                log.info("Connect: what is left waits and no Surasura window is open: it stops until the next start")
                break
            free = _AnkiFree(steps, held, on_anki, early)
            with _ear(steps) as ear:
                went = _pause(LOOK_EVERY_S, sleep, cancel, lambda: steps.update_staged() or _start_over(steps)
                              or _plugged_in(steps, battery) or _generate_through(steps, generate)
                              or woken() or _replaced(steps) or not _window_open(steps) or free(), ear)
            if not went:
                summary["stopped"] = "cancelled"
                break
            early = free.early
        return summary
    finally:
        _let_go(mining)
        log.info("Connect: the run ends after %.1f s (%d looks)", _clock() - began, summary["looks"])
        if own:
            ledger.close()
        getattr(steps, "end_listening", lambda: None)()     # Michi-T1: a release heard beside the mining ends
        try:
            if steps.settle():              # a pending sync is sent before Connect exits (P2.3)
                summary.pop("stopped", None)    # PRESS-WAIT: what stopped it is over, and a kick waits: the next starts
        except Exception:
            log.exception("Connect's pending sync wasn't sent")
        _sweep_online(steps)                # Michi-YT: no downloaded video outlives the run
        if hasattr(steps, "_woken"):        # the last wake mark it read: one written since (a link while it settled,
            summary["wake_seen"] = steps._woken     # Michi-VF review r2) starts the next Connect (`connect_verbs._loop`)


def _take_mining():
    """SORT-BAR: the look's `kick.MINING` hold (one try of the OS lock: no wait) -> the hold, or None while a Sort
    again or a Put back holds it (logged): the look waits for its end, never reads a library half set aside."""
    from app import locks
    from app.connect import kick
    try:
        return locks.take(kick.MINING, "Connect making cards")
    except locks.Busy:
        log.info("Connect: your library is being sorted again or put back: the next look waits for it")
        return None


def _mining_in_use():
    """Is `kick.MINING` still held (by a Sort again or a Put back)? Two quick looks, asked every UPDATE_LOOK_S of the
    pause only while one holds it."""
    from app import locks
    from app.connect import kick
    return locks.in_use(kick.MINING, looks=2, gap=0.0)


def _let_go(held):
    """`held` let go (None: nothing held) -> None."""
    if held is not None:
        held.release()
    return None


def _say_machine(languages):
    """Haya-LD: the run's start line — its languages, and whether this PC runs one heavy job at a time."""
    try:
        from app.connect import power
        gentle, why = power.gentle()
        log.info("Connect: a run begins (%s): %s", ", ".join(languages),
                 f"one heavy job at a time on this computer ({why})" if gentle else "a strong computer")
    except Exception:
        pass


def _release_check(loaded):
    """P3.2-AMN: Anki Miner's once-a-day release check (`am_release`): its attempt saved here, then GitHub asked on a
    daemon thread: mining never waits on it (Connect's exit gives it what is left of 5 s + 1 s, `connect_verbs._loop`).
    Preview off, not due → no thread. -> the thread or None."""
    try:
        from app.connect import am_release
        return am_release.start(loaded)
    except Exception:
        log.exception("Anki Miner's release check wasn't started")
        return None


def _said(steps, lang, out):
    """What the shelf did this run, in the run's summary (intent keeper P2.4-B #1, S16: an automation is seen)."""
    said = (getattr(steps, "said", None) or {}).get(lang)
    if said:
        out["shelf"] = list(said)
    aside = (getattr(steps, "stood_aside", None) or {}).get(lang)
    if aside:                               # P4.1 C8: the order step stood aside for a deck you put back
        out["stood_aside"] = aside


def _stop(steps):
    """Why the run stops at this step boundary, or None: an update staged (E26), a Start over waiting (START-OVER),
    Connect switched off (S16, D29: read again at every look and before each job, adversary P2.4-A #3)."""
    if steps.update_staged():
        return STOPPED_FOR_UPDATE
    moving = _start_over(steps)
    if moving:
        return _stopped_for(moving)
    if not steps.enabled():
        return SWITCHED_OFF
    paused = getattr(steps, "paused", None)
    if paused is not None and paused():
        return PAUSED
    if _replaced(steps):
        return REPLACED
    if _window_gone(steps):
        return WINDOW_CLOSED
    return None


def _start_over(steps):
    """START-OVER: is a move waiting for Connect to end (`Steps.start_over`: a Start over or Put back, or *Move my
    library*, MOVE-STOPS) -> its answer (truthy: which move), else False. A stand-in without the look, or a look that
    fails, says no (logged): the run goes on."""
    start_over = getattr(steps, "start_over", None)
    if start_over is None:
        return False
    try:
        return start_over() or False
    except Exception:
        log.warning("Connect couldn't look for a Start over; it goes on", exc_info=True)
        return False


def _stopped_for(moving):
    """MOVE-STOPS: the stop's words for the move waiting (`_start_over`'s answer): a library move's own, else Start
    over's (a stand-in's True too)."""
    from app import profile_reset
    return STOPPED_FOR_LIBRARY_MOVE if moving == profile_reset.LIBRARY_MOVE else STOPPED_FOR_START_OVER


def _replaced(steps):
    """Haya-CL: does this Connect's program folder hold another build now (`Steps.replaced`)? A stand-in without
    the look, or a look that fails, says no (logged)."""
    replaced = getattr(steps, "replaced", None)
    if replaced is None:
        return False
    try:
        return bool(replaced())
    except Exception:
        log.warning("Connect couldn't look at its program's build; it goes on", exc_info=True)
        return False


WINDOW_KINDS = ("window", "dashboard", None)      # app_entry's mark kinds of a start that opens a window (None: a
                                                    # record not written yet — a window just starting counts as one)


def _a_window(kind):
    """Is a running mark of `kind` a window's? The 3.0 window ("window"), the 2.x Tk window ("dashboard"), and a
    window started with a flag (`Surasura.exe --hud`: app_entry names the mark after its first argument)."""
    return kind in WINDOW_KINDS or (isinstance(kind, str) and kind.startswith("-"))


def _window_gone(steps):
    """Haya-CL 3.0.17: has the window this Connect worked beside closed — one open at a look of this run, none now
    (looked at most every WINDOW_LOOK_S)? Never for a Connect that saw no window, nor a stand-in without the look; a
    look that fails is no look (logged): neither a window seen nor one gone."""
    window_open = getattr(steps, "window_open", None)
    if window_open is None:
        return False
    now = time.monotonic()
    looked = getattr(steps, "window_look", None)
    if looked is not None and now - looked[0] < WINDOW_LOOK_S:
        open_now = looked[1]
    else:
        try:
            open_now = bool(window_open())
        except Exception:
            log.warning("Connect couldn't look for an open window; it goes on", exc_info=True)
            return False
        try:
            steps.window_look = (now, open_now)
            steps.window_seen = getattr(steps, "window_seen", False) or open_now
        except AttributeError:
            return False
    return not open_now and bool(getattr(steps, "window_seen", False))


def _window_open(steps):
    """Haya-CL: is a Surasura window open (`Steps.window_open`)? Only then does Connect wait out its 2-minute looks.
    A stand-in without the look, or a look that fails, says yes (logged): the wait as before 3.0.3, never an exit
    that leaves work for nobody."""
    window_open = getattr(steps, "window_open", None)
    if window_open is None:
        return True
    try:
        return bool(window_open())
    except Exception:
        log.warning("Connect couldn't look for an open window; it waits as before", exc_info=True)
        return True


def _ledger_whole(ledger):
    """LEDGER-ASIDE, inside an `except`: SQLite's damage error and the ledger itself damaged (not the library's store) →
    the error raised on: the run ends here, and `connect_verbs` sets the file aside. Anything else: nothing."""
    import sys
    from app.connect import ledger_aside
    if ledger_aside.damaged(sys.exc_info()[1]) and ledger_aside.wrong(_file_of(ledger), full=True):
        raise


def _file_of(ledger):
    return ledger.conn.execute("PRAGMA database_list").fetchone()[2]


def _consume(steps, ledger, lang):
    """The inbox and the level raise's look, and the jobs skipped for want of Anki Miner queued again once it's there
    (intent keeper P2.4-A #11) -> True when it failed (a busy or read-only store, a ledger error: looked at again;
    adversary P2.4-A #5)."""
    from app.connect import ledger_aside
    try:
        began = time.time()
        again = steps.consume(lang, ledger)
        ledger_aside.READ_AT[lang] = began
        if ledger.skipped_for(lang, MINER_ABSENT) and steps.miner_found():
            line = steps.mine_line(lang)
            with ledger.transaction():
                ledger.reopen_skipped(lang, line, MINER_ABSENT)
        _books_aside(steps, ledger, lang, ledger.jobs(lang, states=OPEN))
        _close_browser_folders(ledger)
    except Exception:
        _ledger_whole(ledger)
        log.exception("Connect couldn't read its inbox (%s); it looks again", lang)
        return True
    return bool(again)              # MINE-STUDIED: a mark's words wait for the list a Generate is writing


def _books_aside(steps, ledger, lang, jobs, reopen=True):
    """Alpha 4 M1 / A4M1-3: for each kind Anki Miner can't mine yet (`steps.mines`: books and texts, audio), each of
    `jobs` still before its mining (queued, waiting, or left mid-pick by a kill: `_resume_of` in BEFORE_MINING, no batch
    started) whose item is of that kind (`steps.waiting_items`: `library.waits_for`, the rows' rule too) ends `skipped`
    with its line (`WAIT_REASONS`), before any pick — so it is no open job, no *No video*, nothing on the circles; once
    it can, every job set aside for that kind is queued again (its ask kept; one beyond the line is dropped at its start
    as any). -> how many set aside. A store busy now: none set aside, none queued again (looked at again next look);
    `reopen` False (a job's own start): only the setting aside (round 2 R2-2)."""
    mines, kinds_of = getattr(steps, "mines", None), getattr(steps, "waiting_items", None)
    if mines is None or kinds_of is None:
        return 0
    waiting = {kind for kind in WAIT_REASONS if not mines(lang, kind)}
    if reopen and any(ledger.skipped_for(lang, reason) for reason in WAIT_REASONS.values()):
        # every job set aside whose item no longer waits for that kind is queued again — its kind mined now, its
        # title's type corrected, its video found (review A2-2): nothing to undo
        aside = {}
        for j in ledger.jobs(lang, states=("skipped",)):
            for kind, reason in WAIT_REASONS.items():
                if j.get("reason") == reason:
                    aside.setdefault(kind, set()).add(j["item_id"])
        still = kinds_of(lang, set().union(*aside.values())) if aside else {}
        for kind, ids in aside.items() if still is not None else ():      # a busy store: every job stays aside
            back = [i for i in ids if kind not in waiting or still.get(i) not in (kind, UNKNOWN)]
            if back:
                with ledger.transaction():
                    ledger.reopen_skipped(lang, back, WAIT_REASONS[kind])
    if not waiting:
        return 0
    jobs = [j for j in jobs if _resume_of(j) in BEFORE_MINING and not _started(ledger, j["id"])]
    kinds = (kinds_of(lang, {j["item_id"] for j in jobs}) if jobs else None) or {}
    n = 0
    for job in jobs:
        kind = kinds.get(job["item_id"])
        if kind in waiting:
            reason = WAIT_REASONS[kind]
            ledger.set_state(job["id"], "skipped", reason=reason, skipped={"mining": reason})
            n += 1
    return n


def _open_jobs(ledger, lang, parked, tried=()):
    """The open jobs this pass may try: never one `tried`, nor one parked for the next start — unless you asked for it
    since it was parked (a *Mine now* on it: your press tries it again in this run, laptop round 7 #42) — nor, while
    the first run waits for your yes, one the placement log queued (Kantan-B2b: `inbox.first_run_held`, read only
    when such a job is open)."""
    jobs = [j for j in ledger.open_jobs(lang)
            if not (j["id"] in parked and parked[j["id"]] == j.get("asked_at")) and j["id"] not in tried
            and not ledger.held_by_stop(j)]     # laptop round 8 #47: one you stopped waits for your next ask
    if any(inbox.first_run_held(j) for j in jobs) and _first_run_waits(ledger, lang):
        jobs = [j for j in jobs if not inbox.first_run_held(j)]
    return jobs


def _first_run_waits(ledger, lang):
    """`inbox.first_run_waits`, its seen file unreadable (held by the window's write past its tries) or the ledger's
    read failing read as waiting: the log's jobs wait for the next look, never mined on a read that failed (logged).
    S19 (the review's waste lens): `_open_jobs` runs many times a pass (once a sentence in the AI voice's stop
    check), so the answer is kept on the ledger while the seen file's stat (size, time) stays the same — one stat a
    call, the file read again only once the window wrote it; a waiting answer is never kept (its `mined_from_log`
    can change within the pass)."""
    from app.services import needs
    try:
        st = os.stat(needs.seen_path(lang))
        stamp = (st.st_size, st.st_mtime_ns)
    except FileNotFoundError:
        stamp = None
    except OSError:
        stamp = False                       # (no stat: read it)
    kept = getattr(ledger, "_first_run_kept", None) or {}
    if stamp is not False and kept.get(lang) == stamp:
        return False
    try:
        waits = inbox.first_run_waits(lang, ledger)
    except (OSError, sqlite3.Error):
        log.warning("Connect couldn't read whether the first cards wait for your yes; they wait", exc_info=True)
        return True
    if not waits and stamp is not False:
        ledger._first_run_kept = dict(kept, **{lang: stamp})
    return waits


def _empty():
    return {"done": [], "dropped": [], "skipped": [], "failed": [], "waiting": {}, "needs": []}


def _pause(seconds, sleep, cancel, staged, ear=None):
    """The pause between looks -> False when cancelled. Looks for an update staged every UPDATE_LOOK_S and ends at
    once when one is (the loop's next `_stop` names it): the update waits seconds for a sleeping Connect, never 2
    minutes (K99). A test's own `sleep` (no `cancel`) is called once, with the whole pause. `ear` (`_ear`): slept on, so
    a press ends the pause as it comes, one that came during the pass before it at once."""
    if cancel is None and sleep is not None:
        sleep(seconds)
        return True
    if ear is not None and ear.is_set():
        return True
    wait = cancel.wait if cancel is not None else time.sleep if ear is None else ear.wait
    waited = 0
    while waited < seconds:
        step = min(UPDATE_LOOK_S, seconds - waited)
        if wait(step):
            return cancel is None       # the Event set (time.sleep answers None), or a press heard
        waited += step
        if staged():
            break
    return True


def _ear(steps):
    """SOONER-CARDS: what a pause sleeps on, a kick since the run's last look at its wake mark (`kick.Ear`) -> a context
    manager giving it, or None for a stand-in without the mark."""
    if not hasattr(steps, "_woken"):
        return contextlib.nullcontext()
    from app.connect import kick
    return kick.Ear(steps._woken, lambda: True)


class _AnkiFree:
    """SOONER-CARDS: a pause that waits on Anki ends once Anki goes from not free to free (`Steps.anki_free`: open, on
    your profile, no review), asked every UPDATE_LOOK_S, so a card asked for meanwhile starts within seconds. The pass
    looks at Anki again itself: this never lets a card be written. `held`: Anki held the pass at its door (`_blocked`:
    not free then, nothing sent). `waits`: the waits on Anki its episodes ended with. Neither: Anki is never asked.

    Never a pass again and again on something that fails while Anki answers. `early` counts the looks in a row this
    brought that still ended waiting on Anki, until Anki is seen not free again:
    - one that ended busy or on a failed request waits the whole pause, nothing asked (its own request may be what
      keeps Anki busy, so a change seen would prove nothing);
    - any other needs Anki seen not free in the pause, the door's word standing for that EARLY_MAX times;
    - Anki free at the first look, with no change to go by: the whole pause, nothing more asked."""

    def __init__(self, steps, held, waits, early):
        from app.connect import anki_session
        failed = any(why in (ANKI_SLOW, WRITER_BUSY, anki_session.BUSY) for why in waits)
        self.early = early if held or waits else 0
        self._ask = getattr(steps, "anki_free", None) if (held or waits) and not (early and failed) else None
        self._gone = held and early < EARLY_MAX or not early and any(
            why not in (ANKI_SLOW, WRITER_BUSY) for why in waits)

    def __call__(self):
        if self._ask is None:
            return False
        try:
            free = bool(self._ask())
        except Exception:
            log.warning("Connect couldn't look whether Anki is free; the pause goes on", exc_info=True)
            self._ask = None
            return False
        if not free:
            self._gone, self.early = True, 0
            return False
        self._ask = None
        self.early += bool(self._gone)
        return bool(self._gone)


def _generate_waits(steps):
    """GEN-YIELD: does a Generate wait for Connect's next episode boundary, or run (`steps.generate_waits`)? A stand-in
    without the look, or a look that fails (logged), says no: mining goes on as before."""
    waits = getattr(steps, "generate_waits", None)
    if waits is None:
        return False
    try:
        return bool(waits())
    except Exception:
        log.warning("Connect couldn't look for a Generate waiting; it goes on", exc_info=True)
        return False


def _gap_line(steps):
    """REST-TURN: the line of what the episodes wait for now (`steps.gap_line`); a stand-in without it: a Generate."""
    line = getattr(steps, "gap_line", None)
    return line() if line is not None else GENERATE_FIRST


def _generate_through(steps, waited):
    """GEN-YIELD: episodes wait for a Generate and none waits or runs now: the pause ends, so the next look mines them,
    in order, within UPDATE_LOOK_S of the Generate's end — never 2 minutes on, and never only on the window's wake (a
    Generate stopped before it ran, or a mark let go after the wake). `waited`: the pass that just ended left one
    waiting with one of GAP_LINES (its own summary: no ledger read in the pause). A stand-in without the look, or a look
    that fails, is no wake."""
    waits = getattr(steps, "generate_waits", None)
    if not waited or waits is None:
        return False
    try:
        return not waits()
    except Exception:
        log.warning("Connect couldn't look for a Generate waiting; the pause goes on", exc_info=True)
        return False


def _plugged_in(steps, battery):
    """Episodes wait on battery and the plug is back: the pause ends now, so the next look mines them first, in order,
    within seconds (laptop round 5 #34; `_pause` asks every UPDATE_LOOK_S), never after the 2-minute look. `battery`:
    the pass that just ended left one waiting on battery (its own summary: no ledger read in the pause, S19,
    IK-r2-8). A power look that fails is no wake (logged): the run goes on (R2-10)."""
    on_battery = getattr(steps, "on_battery", None)
    if not battery or on_battery is None:
        return False
    try:
        return not on_battery()
    except Exception:
        log.warning("Connect couldn't look at the power; the pause goes on", exc_info=True)
        return False


def _kicked(steps):
    """Was Connect kicked during the pause (a *Mine now*, a placement, a setting that lets waiting episodes go:
    `kick.kick` stamps its wake mark when Connect already runs)? The pause ends, so the next look reads the ask within
    seconds, never at the 2-minute look (laptop round 7 #42). A look that fails is no wake (logged)."""
    kicked = getattr(steps, "kicked", None)
    if kicked is None:
        return False
    try:
        return kicked()
    except Exception:
        log.warning("Connect couldn't look at its wake mark; the pause goes on", exc_info=True)
        return False


def _unread(steps, lang):
    """PRESS-WAIT: does the inbox hold something the run hasn't read (`Steps.unread`)? A stand-in without the look, or
    a look that fails (logged), says no: the next Connect reads it (`connect_verbs._loop`)."""
    unread = getattr(steps, "unread", None)
    if unread is None:
        return False
    try:
        return bool(unread(lang))
    except Exception:
        log.warning("Connect couldn't look whether its inbox holds more; the next one reads it", exc_info=True)
        return False


def _woken(steps, ledger, parked):
    """`_kicked`, and a kick that may have found videos (`kick.VIDEOS`: a look that recorded videos while an episode
    waits on one — *Find its folder…*'s) lets the jobs parked on their video go again this run: a Connect running for
    other jobs tries them at its next look, never only at its next start. Any other kick (a *Mine now*, a placement,
    a setting) leaves them parked (S19: no stat of a dead share per episode per drag). -> whether it was kicked."""
    from app.connect import kick, online
    woke = _kicked(steps)
    if not woke:
        return False
    # an answer that queued a parked job again (Stage B: the speech model's question, a restarted line-up) lets it go
    # again this run — never a job still waiting as it was parked (one part-way keeps waiting, its reason cleared:
    # `actions.setup_finished`)
    for job_id in list(parked):
        job = ledger.job_by_id(job_id) or {}
        if job.get("state") == "queued" or (job.get("state") == "waiting" and not job.get("reason")):
            del parked[job_id]
    for job_id in [j for j in parked if (ledger.job_by_id(j) or {}).get("reason") == NOT_PRESTUDIED]:
        del parked[job_id]                  # PRESTUDIED-MINE: any kick (a mark, the switch) — the next look asks again
    if not _paused_now(steps):              # Mado-PZ: resumed (the resume's kick) — a job a pause cut goes on this run
        for job_id in [j for j in parked if (ledger.job_by_id(j) or {}).get("reason") == PAUSED]:
            del parked[job_id]
    if not _window_gone(steps):             # Haya-CL 3.0.17: the window open again (its start's kick) before this
        for job_id in [j for j in parked if (ledger.job_by_id(j) or {}).get("reason") == WINDOW_CLOSED]:
            del parked[job_id]              # run ended: the job its close cut goes on
    for circle, reason in CIRCLE_WAITS.items():     # Kantan-G: one parked on ス's / 順's pause, that circle resumed
        if not _circle_paused(steps, circle):
            for job_id in [j for j in parked if (ledger.job_by_id(j) or {}).get("reason") == reason]:
                del parked[job_id]
    for job_id in list(parked):             # KNOWN-STALE: a press's job whose tick or sign-in was given meanwhile (a title's
        job = ledger.job_by_id(job_id) or {}                    # own, pressed by no one, waits for the next start)
        if job.get("asked_at") and job.get("reason") in online.ASKS \
                and online.let_go(job["reason"], steps._settings(job["language"])):
            del parked[job_id]
    if woke != kick.VIDEOS:
        return True
    for job_id in [j for j in parked if no_video((ledger.job_by_id(j) or {}).get("reason"))]:
        del parked[job_id]
    return True


def _ordered(jobs, line):
    """The open jobs: those carrying an ask first, the newest ask first (*Mine now*, *Mine this*, *Mine it too*: P4.1
    C3); then the top 20's order (the next day's words first); then the rest oldest first (a level raise's beyond the
    line — the rest of Current, then Goal — in the order it queued them, C4). A show's earlier parts (Michi-EO, kind
    `show`) go just ahead of the open part that brought them (its event), the first part first; that part gone, in
    their own place."""
    from app.connect.ledger import stamp_key
    place = {item_id: n for n, item_id in enumerate(line)}
    rest = [j for j in jobs if not j.get("asked_at")]
    brought = {j["event_id"]: j["item_id"] for j in rest if j.get("kind") != SHOW and j.get("event_id") is not None}

    def turn(j):
        if j.get("kind") == SHOW and j.get("event_id") in brought:
            return (place.get(brought[j["event_id"]], len(place)), 0, j["id"])
        return (place.get(j["item_id"], len(place)), 1, j["id"])
    asked = sorted((j for j in jobs if j.get("asked_at")), key=lambda j: (stamp_key(j["asked_at"]), -j["id"]),
                   reverse=True)
    return asked + sorted(rest, key=turn)


def _waiting_all(ledger, lang, parked, out, reason, look, tried=()):
    """Every open job waits with `reason` — but one waiting for its video keeps that, its own wait (review IK #5), and
    one `tried` this pass keeps the wait it was given (an asked job's ANKI_SLOW on battery: R2-4, IK-r2-7)."""
    for job in _open_jobs(ledger, lang, parked, tried):
        if job["state"] == "waiting" and no_video(job.get("reason")):
            out["waiting"][job["item_id"]] = job["reason"]
            continue
        _wait(ledger, job, Wait(reason, look, _resume_of(job)), out, parked)
    return look


@anki_miner.card_session()
def _language(steps, ledger, lang, prepared, parked, out):
    """Every open job of one language, once -> True when one waits on something outside Connect (look again). The top
    20 and the inbox are read again before each job (adversary P2.4-A #2): an episode moved out mid-burst is dropped,
    a new first one goes next."""
    if lang not in CARD_LANGUAGES:      # E24: a language Connect makes no cards in waits (none since Zh-C)
        return _waiting_all(ledger, lang, parked, out, CHINESE, False)
    wait = door = store_now = None
    only_asked = False          # on battery with a *Mine now* waiting: this pass mines the asked ones alone (M-3)
    held = ON_BATTERY           # ... or a Generate first on a gentle PC (Haya-LD): the rest wait with its reason
    try:
        again = _reimport_wait(steps, ledger, lang)     # first: done is done, whatever Anki shows
        door = _blocked(steps, lang, None)
        wait = door or again
        if wait is not None and wait.reason in (ON_BATTERY, GENERATE_FIRST) and (_swap_due(ledger, lang) or any(
                j.get("asked_at") for j in _open_jobs(ledger, lang, parked))):
            # PRESS-POWER: a journey press (⇄, *Add now*) is no job yet — `_swap_look`, past this gate, makes it one
            only_asked, held = True, wait.reason
            wait = door = _blocked(steps, lang, None, asked=True)
        if wait is None:
            with _held():                   # two store reads, one open
                steps.mine_line(lang)       # the store answers first: never an empty top 20 for a busy one
                store_now = steps.store_id(lang)
            if lang not in prepared:
                steps.prepare(lang, ledger)
                prepared.add(lang)
                _fixed(ledger, lang, kinds=PREPARE_KINDS)     # the sync, known-sync and Generate went through
    except Wait as w:
        wait = Wait(w.reason, w.look)       # its fields only: never the caught exception's frame (#17)
    except Needs as n:
        if ledger.need(lang, n.kind, n.say):
            out["needs"].append(n.say)
        wait = Wait(n.say, look=False)
    if wait is not None:
        if wait is door and anki_wait(wait.reason):
            out["held"] = True          # SOONER-CARDS: for `run`'s pause (a journey press waiting is no job yet: no line)
        return _waiting_all(ledger, lang, parked, out, wait.reason, wait.look)
    _swap_look(steps, ledger, lang, store_now)     # Kantan-SL: the swap queue's asks become jobs before the rest
    _spoiler_offer(steps, ledger, lang)             # SPOILER-SAFE D2: switched on, its one offer worked out once
    only_marked = _prestudied_switch(steps, lang)   # PRESTUDIED-MINE: read once a pass (its change kicks a new look)
    outside = False
    tried = set()
    look = False                # the inbox and the level looked at again before the next job (after a job, or F11)
    while True:
        if look and _consume(steps, ledger, lang):
            outside = True
        if look and _swap_due(ledger, lang):        # PRESS-POWER: pressed while a job ran: it goes next, not after all
            _swap_look(steps, ledger, lang, store_now)
        jobs = _open_jobs(ledger, lang, parked, tried)
        if not jobs:
            # B-6: the episodes are through — the Generate after mining and F11's re-order are no episode's turn (a job
            # the window queues meanwhile never reads "Connect is making another episode's cards"); the next job marks
            # it again
            _working(ledger, lang, False)
            if _after_mining(steps, ledger, lang, out, on_battery=only_asked):
                look = True     # the level look on the new run: the jobs it queued run in this run (no second prepare)
                continue
            if not only_asked and _card_sound(steps, ledger, lang, parked, tried):
                look = True     # a part came in while Card sound worked: it goes first, the sound after
                continue
            break
        failed = None
        try:
            line = steps.mine_line(lang)
        except Wait as w:
            failed = (w.reason, w.look)
        except Needs as n:
            if ledger.need(lang, n.kind, n.say):
                out["needs"].append(n.say)
            failed = (n.say, False)
        if failed is not None:
            return _waiting_all(ledger, lang, parked, out, failed[0], failed[1], tried) or outside
        job = _ordered(jobs, line)[0]
        if only_asked and not job.get("asked_at"):     # the asked ones are mined: the rest still wait for the plug
            return _waiting_all(ledger, lang, parked, out, held, True, tried) or outside
        if not job.get("asked_at") and _generate_waits(steps):
            # GEN-YIELD: a Generate the window holds for Connect (or one running) goes in here, between two episodes;
            # the rest keep their places (an asked one went first: a press) and the pause ends at its end
            return _waiting_all(ledger, lang, parked, out, _gap_line(steps), True, tried) or outside
        tried.add(job["id"])
        # Michi-T1: the releases of the episodes in line heard beside this one's mining, never waited for
        getattr(steps, "listen_ahead", lambda _l, _j: None)(lang, _ordered(jobs, line)[:AHEAD_JOBS])
        look = True
        _working(ledger, lang, True)        # alpha 3 A2: the ones behind wait their turn, between two episodes too
        try:
            _job(steps, ledger, lang, job, store_now, set(line), out, only_marked)
            ended = ledger.job_by_id(job["id"]) or {}
            if ended.get("kind") == SWAP:
                _swap_look(steps, ledger, lang, store_now)     # Kantan-SL: its card made -> the swap's record, at once
                if ended.get("state") in ENDED:
                    _swap_update_gone(ledger, lang)
            if ended.get("state") in ENDED:     # its troubles went, but a step it ended without (Backfill…) stands
                keep = _skipped_says(ended)
                if ended.get("kind") in (LEVEL, SWAP):  # Mattias #5: a level raise says nothing of a failed part's words
                    #                             (nor does a press's one word, PRESS-POWER)
                    keep |= _failed_says(ledger, lang, job["item_id"])
                elif ended.get("state") in ("done", "undone"):  # Michi-RM2: the part went through: its records go
                    _forget_alone(ledger, lang, job["item_id"])     # (never skipped: reopened; nor dropped: unmined)
                keep |= _add_audio_says(ledger, lang, job["item_id"])     # Kura-AB3 A2 r1 S6: the book's line stays
                needs = ledger.needs(lang, listed=False)
                keep |= {n["say"] for n in needs     # a line Ukai didn't record: stays till a *Mine*
                         if n["kind"] == BROWSER_LINE and n["item_id"] == job["item_id"]}
                keep |= {j["reason"] for j in ledger.open_jobs(lang)     # PRESS-POWER: the episode's other job (its
                         if j["item_id"] == job["item_id"] and j.get("reason")}     # own, a press's) still asks
                keep |= {n["say"] for n in needs     # MEDIA-EXPECTED: the cards this job couldn't make whole
                         if n["kind"] == NO_MEDIA_NEED and n["job_id"] == job["id"]}
                _fixed(ledger, lang, item_id=job["item_id"], keep=keep)
                _book_orphans(ledger, lang)    # Kura-AB2: a book's question no part waits on any more
            if ended.get("state") in FINISHED:
                _forget_crash(ledger, job["id"])    # CRASH-COUNT: a job that ended after an error (`failed` too)
        except Wait as w:
            _wait(ledger, job, w, out, parked)
            outside |= w.look
            if w.reason == NO_LIST and ("again", lang) not in prepared:
                # the next look prepares again: Connect Generates if no one else has — once a run (a list that stays
                # unfinished after it waits for the next Generate, never a Generate every look)
                prepared.discard(lang)
                prepared.add(("again", lang))
            if holds_every(w.reason):
                # on battery, or a wait on Anki: every episode keeps its place and the next look starts from the top
                # (laptop round 5 #24) — never a later one (or the next show) before the one that waited
                return _waiting_all(ledger, lang, parked, out, w.reason, w.look, tried) or outside
        except Needs as n:
            if _need(ledger, lang, n, job):
                out["needs"].append(n.say)
            again = n.kind == REIMPORT_NEED
            if again:
                _reimport_said(steps, ledger, lang, n)
            _wait(ledger, job, Wait(n.say, look=again, resume=_resume_of(ledger.job_by_id(job["id"]))), out, parked)
            if n.whole:                     # the language's trouble: every episode waits on it, named once
                return _waiting_all(ledger, lang, parked, out, n.say, again, tried) or outside
        except Exception as e:              # R15: a fault of one job never ends the run nor hides it
            _ledger_whole(ledger)           # (but a damaged ledger does: no card is made that it can't record)
            log.exception("Connect's job %s stopped on an error", job["id"])
            say = f"Surasura stopped on an error while making an episode's cards ({type(e).__name__}): {e}"
            if _crashed(steps, ledger, lang, job, e, store_now):
                out["failed"].append(job["item_id"])    # CRASH-COUNT: the same error again: the part ends `failed`
                if job.get("kind") == SWAP:     # its swap looks at another line at once, as after any failed job
                    _swap_look(steps, ledger, lang, store_now)
            else:
                if ledger.need(lang, "error", say, item_id=job["item_id"], job_id=job["id"]):
                    out["needs"].append(say)
                _wait(ledger, job, Wait(say, look=False, resume=_resume_of(ledger.job_by_id(job["id"]))), out,
                      parked)
        finally:
            if not _waits_with_video(steps, ledger, job, parked):
                _drop_online(steps, job, ledger, parked, tried, only_asked)     # Michi-YT: its downloaded video goes
            #   however the job ended (a re-mine downloads it again) — kept only for a wait this run looks at again
        if _stop(steps):
            break
    return outside


def _swap_update_gone(ledger, lang):
    """AM-FIX 2: a swap job ended (made, dropped, undone): the language's *Update Anki Miner to swap this card's
    sentence* (SWAP_UPDATE_NEED, no item) goes once no open swap job waits on it — the next one that can't render says
    it again."""
    from app.connect import swap
    if not any(j.get("kind") == SWAP and j.get("reason") == swap.UPDATE_TO_SWAP for j in ledger.open_jobs(lang)):
        _fixed(ledger, lang, kinds=(SWAP_UPDATE_NEED,))


def _swap_look(steps, ledger, lang, store_now):
    """Kantan-SL (Swap, the simple version): `swap.look` — the swaps whose job ended recorded, the swap queue's new asks
    turned into jobs of kind `swap` (each a word's new card from another line, made by the steps every job takes). A
    look that can't go now is logged and tried at the next one: never a reason for mining to stop."""
    try:
        from app.connect import swap
        swap.look(steps, ledger, lang, store_id=store_now)
    except Exception:
        _ledger_whole(ledger)
        log.warning("Connect's swap look didn't go this time (%s)", lang, exc_info=True)


def _swap_moved(ledger, job):
    """ASK-MOVE: a swap's job whose word the learner gave another line, nothing sent to Anki Miner yet -> True: the job
    is let go (`swap.take_next`) and the look after it asks again from that line."""
    if job.get("kind") != SWAP:
        return False
    from app.connect import swap
    return swap.take_next(ledger, job)


def _swap_undone(ledger, job):
    """UNDO-ASK: a swap's ask taken back while Connect asked Anki its last questions before the batch just begun."""
    from app.connect import swap
    return job.get("kind") == SWAP and swap.undone_before(ledger, job)


def _spoiler_offer(steps, ledger, lang):
    """SPOILER-SAFE D2: *Spoilers* switched on — the never-studied cards with a sentence from something you haven't
    watched, offered once on *Needs you* (`spoiler_offer.check`: worked out once a switch-on, never raises). A Steps
    without settings (a stand-in) has none to read."""
    read = getattr(steps, "_settings", None)
    if read is None:
        return
    try:
        from app.connect import spoiler_offer
        spoiler_offer.check(ledger, lang, read(lang), getattr(steps, "url", None))
    except Exception:
        log.info("Connect: the spoilers offer wasn't looked at this time (%s)", lang, exc_info=True)


def _swap_due(ledger, lang):
    """SWAP-WHEN: a swap waiting to be made (`swap.due`: a green flag a sync queued, a journey ⇄, *Add now* or *Bad card*
    ask) — work for the language's pass as an open job is, so it is made at Connect's next look, never only once some
    episode's job opens the language. A look that can't read it is none (logged): the next job's look makes it."""
    try:
        from app.connect import swap
        return swap.due(ledger, lang)
    except Exception:
        log.info("Connect couldn't look at the waiting swaps this time (%s)", lang, exc_info=True)
        return False


def _after_mining(steps, ledger, lang, out, on_battery=False):
    """F11 (P3.3): this run mined from a plan that waits for a Generate (known words moved, or the level raised
    alone) — once the language's jobs have run this pass (done, or waiting): the Generate, the plan read again, one
    follow-up re-order from it (the re-sort owed until it lands) -> True when the Generate went through (the loop's
    next look is the level look on the new run). Never while stopped (an update staged, switched off — looked at
    again after the Generate, before the follow-up writes Anki); once a run (the mark is the steps'). A Generate that
    waits or fails leaves the re-sort owed; mining is already done. `on_battery`: the pass mined the asked jobs alone
    (M-3) — a *Mine now* press is the yes for its episode's cards, never for the Generate (D-r2-1 a, Sonic's lean):
    not started, it stays owed — the steps' mark, for a later pass of this run with jobs to run once plugged in; the
    next run's plan (`replan.current`) marks it again until a Generate lands — and its follow-up re-order with it, as
    that re-order waits for the plug."""
    after = getattr(steps, "generate_after", None)
    if after is None or on_battery or _stop(steps):
        return False
    try:
        ran = after(lang, ledger)
    except Wait as w:
        log.info("Connect: the Generate after mining waits (%s): %s", lang, w.reason)
        ran = None
    except Needs as n:
        if ledger.need(lang, n.kind, n.say):
            out["needs"].append(n.say)
        ran = None
    except Exception:                       # mining is done: a fault here never ends the run (R15)
        log.exception("Connect's Generate after mining stopped on an error (%s)", lang)
        ran = None
    if ran is False:
        return False
    try:
        with ledger.transaction():
            ledger.owe_resort(lang)         # the follow-up re-order: owed until it lands (the next job's step pays it)
    except Exception:                       # R15: a ledger fault here never ends the run (final adversary #3)
        log.exception("Connect couldn't mark the re-sort owed after its Generate (%s)", lang)
    if ran is None:
        return False
    if _stop(steps):                        # switched off or an update staged during the Generate: no Anki write
        return False                        # (S16, D29, E26) — the re-sort stays owed
    _follow_up(steps, lang, ledger)
    return True


def _follow_up(steps, lang, ledger):
    """F11's one re-order from the Generate's new plan (a move made meanwhile is served at its time). Anki closed, a
    review, a skip or a failure: the re-sort stays owed."""
    if _circle_paused(steps, "junban"):     # Kantan-G: 順 paused — the re-sort stays owed (the next job's step pays it)
        log.info("Connect: 順 is paused: the follow-up re-order waits (%s)", lang)
        return
    try:
        if _blocked(steps, lang, None) is not None:
            return
        deferred = steps.order(lang, None) == DEFERRED
    except (Wait, Needs, Skip) as e:
        log.info("Connect: the follow-up re-order waits (%s): %s", lang, e)
        return
    except Exception:
        log.exception("Connect's follow-up re-order stopped on an error; the re-sort stays owed")
        return
    if not deferred:
        try:
            with ledger.transaction():
                ledger.resort_paid(lang)
        except Exception:                   # R15: logged, the run goes on; the re-sort stays owed (#3)
            log.exception("Connect couldn't mark the re-sort paid (%s); it stays owed", lang)


# A job that ended one of these ways took its item's needs with it (03 §4: fixed by itself); `failed` just named one
ENDED = ("done", "dropped", "skipped", "undone")


def _fixed(ledger, lang, kinds=None, item_id=None, keep=()):
    """Needs whose cause went away (03 §4), each named once in the log -> how many."""
    rows = ledger.fix(lang, kinds=kinds, item_id=item_id, keep=keep)
    for row in rows:
        log.info("Connect: fixed by itself (%s, %s): %s", lang, row["kind"], row["say"])
    return len(rows)


# The language's needs (`Needs.whole`) each step's going through fixes: a list read, Anki Miner set up, Backfill's
# and 順's deck chosen (alpha 6 try #6: each named once, gone once it works)
# (mining: Anki Miner's own needs too, `verbs._MINER_CODES`' — its setup among them, `fields.NeedsYou`'s kind)
WHOLE_STEPS = {"picking": ("list-unreadable", "no-store", "known-words-unreadable", "mine-words-setting"),
               "mining": ("anki-refused",), "recording": ("no-store",), "filling": ("backfill-deck",),
               "ordering": ("junban-deck",)}
# AM-DICT: the learner's own dictionaries need Anki Miner's window once after its update (`setup.REIMPORT_NEED`). It
# ends while Connect runs, so it is looked at again as a wait is, never kept for the next start
REIMPORT_NEED = "anki-miner-reimport"
# The words an alpha 6 Connect recorded once per episode for these (`verbs`' constants): fixed as the step goes through
OLD_SAYS = {"picking": ("UNFINISHED",), "filling": ("BACKFILL_ONE_DECK",), "ordering": ("JUNBAN_ONE_DECK",)}


def _need(ledger, lang, need, job):
    """`need` recorded -> True when it counts (`Ledger.need`): the episode's own, or once for the language
    (`Needs.whole`: no item); the copies an earlier Connect recorded per episode go (`_fixed_said`)."""
    if getattr(need, "standing", False) and not need.whole:
        return ledger.need(lang, need.kind, need.say, job_id=job["id"], standing=True)     # Michi-YT: once
    if not need.whole:
        return ledger.need(lang, need.kind, need.say, item_id=job["item_id"], job_id=job["id"],
                           standing=bool(getattr(need, "once", False)))
    _fixed_said(ledger, lang, (need.say,))
    return ledger.need(lang, need.kind, need.say, standing=True)     # a state: never counted again while it stands


def _reimport_said(steps, ledger, lang, need):
    """AM-DICT: the re-import asked for (`need`, a Needs of REIMPORT_NEED): what it waits for kept for the run
    (`_reimport_wait`), and an older *setup isn't finished* line gone: the rest of its setup is right."""
    _fixed(ledger, lang, kinds=("anki-miner-setup",))
    try:
        steps.reimports = dict(getattr(steps, "reimports", None) or {}, **{lang: (need.say, need.waiting)})
    except AttributeError:
        pass


def _reimport_wait(steps, ledger, lang):
    """AM-DICT: a Wait while the dictionaries this run was stopped by are still as they were (a few small files read:
    no word picked again, Anki Miner not started); None once they are re-imported — the line goes then — or when it
    can't be told (one switched off, a file being written: Anki Miner is asked again, the line stays till it's right)."""
    from app import own_dicts
    said = (getattr(steps, "reimports", None) or {}).get(lang)
    if said is None:
        # asked by an earlier Connect: its line goes once no dictionary switched on is of an older index
        if ledger.conn.execute("SELECT 1 FROM needs WHERE language = ? AND kind = ? AND fixed_at IS NULL",
                               (lang, REIMPORT_NEED)).fetchone() and own_dicts.all_current(lang):
            _fixed(ledger, lang, kinds=(REIMPORT_NEED,))
        return None
    say, (waiting, profile) = said[0], said[1] or (None, None)
    done = own_dicts.reimported(waiting, lang, profile)
    if done is False:
        return Wait(say)
    steps.reimports.pop(lang)
    if done:
        _fixed(ledger, lang, kinds=(REIMPORT_NEED,))
    return None


def _through(ledger, lang, step):
    """`step` went through: the language's needs it fixes (WHOLE_STEPS) fixed by themselves, and the per-episode
    copies an alpha 6 Connect recorded of them (OLD_SAYS: *Generate didn't finish* — a wait now — and the decks)."""
    from app.cli import verbs
    kinds = WHOLE_STEPS[step]
    if step == "mining":
        kinds += tuple(f"anki-miner-{kind}" for kind, code in verbs._MINER_CODES.items() if code == "needs-you")
    _fixed(ledger, lang, kinds=kinds)
    _fixed_said(ledger, lang, tuple(getattr(verbs, name) for name in OLD_SAYS.get(step, ())))


def _fixed_said(ledger, lang, says):
    for row in ledger.fix_said(lang, says):
        log.info("Connect: fixed by itself (%s, %s, item %s): %s", lang, row["kind"], row["item_id"], row["say"])


def _failed_says(ledger, lang, item_id):
    """The words of the item's open *Anki Miner stopped* lines (Mattias #5): only a new try of its words ends them."""
    return {r[0] for r in ledger.conn.execute("SELECT say FROM needs WHERE language = ? AND item_id = ? AND kind IN "
                                              "(?, ?) AND fixed_at IS NULL", (lang, item_id) + FAILED_KINDS)}


def _skipped_says(job):
    """The words of the steps a job ended without (its `skipped` column): their needs stay open (03 §4)."""
    try:
        return set((json.loads(job.get("skipped") or "{}") or {}).values())
    except (ValueError, AttributeError):
        return set()


def _finish_undos(steps, ledger, lang):
    """`steps.finish_undos` once a run per language, before anything else; Anki not answering leaves them for the
    next run (logged, never a reason not to go on)."""
    finish = getattr(steps, "finish_undos", None)
    if finish is not None and ledger.pending_undos(lang):
        try:
            finish(lang, ledger)
        except Exception:
            log.exception("Connect couldn't finish an undo left half-way; it tries again next run")
    tidies = getattr(steps, "finish_tidies", None)     # Kyou-SH2: a tidy or its Undo a kill left half-way
    if tidies is not None:
        try:
            tidies(lang, ledger)
        except Exception:
            log.exception("Connect couldn't finish a tidy left half-way; it tries again next run")
    rename = getattr(steps, "rename_tags", None)        # TAGS-118: the cards' older tag names, once (`tag_names`)
    if rename is not None:
        from app.connect import tag_names
        try:
            # gated as every touch of Anki in a run (`_gone_look`); done, it is one ledger read
            if not tag_names.done(ledger) and _blocked(steps, lang, None, asked=True) is None:
                rename(ledger)
        except (Wait, Needs):
            pass
        except Exception as e:
            log.warning("Connect couldn't rename the cards' older tags; it tries again next run: %s", e)


def _answers_cut_off(ledger, lang):
    """Kyou-DW: a deleted card's answer the window's end cut off (`deleted.cut_off`), at every look: the window may close
    and open again within one run. No Anki; one ledger read when there is none. Logged, never a reason to stop."""
    try:
        from app.connect import deleted
        deleted.cut_off(lang, ledger)
    except Exception:
        log.exception("Connect couldn't settle an answer cut off half-way; it tries again at its next look")


def _gone_look(steps, lang):
    """Row 2.4.14's look (`steps.notes_gone`, once a run) for a language with no open job too: before, only `prepare`
    asked it, so cards deleted in Anki kept their episode's ✓ *N in Anki* until another episode was mined (Mattias,
    alpha 3). Read-only on Anki; Anki not answering leaves it for the next pass (logged, never a reason to stop)."""
    look = getattr(steps, "notes_gone", None)
    if look is None:
        return
    try:
        # Anki's own state gates it as it gates every touch of Anki in a run (`SURASURA_NO_ANKI_SYNC`, Anki closed or
        # busy, another profile, you reviewing); the battery doesn't: one read-only request (as an ask's, M-3)
        if _blocked(steps, lang, None, asked=True) is not None:
            return
        look(lang)
    except (Wait, Needs):
        pass                            # no store for this language, or it's busy: nothing to look at now
    except Exception as e:
        log.warning("Connect's deleted-card check didn't finish; it looks again: %s", e)


def _blocked(steps, lang, resume, asked=False):
    """`steps.blocked` as a Wait resuming at `resume` (it answers a reason, or a Wait of its own), or None. `asked`:
    for a job carrying an ask, on battery is no reason (Sonic 2026-10-22, M-3 A: a *Mine now* press is the yes for
    that one episode) — Anki's own state still is (`steps.session_blocked`)."""
    why = steps.blocked(lang)
    if asked and why in (ON_BATTERY, GENERATE_FIRST):
        session = getattr(steps, "session_blocked", None)
        why = session(lang) if session is not None else None
    if why is None:
        return None
    if isinstance(why, Wait):
        return Wait(why.reason, why.look, resume)
    return Wait(why, resume=resume)


def _generate_mark():
    """GEN-YIELD: is the window's mark held — a Generate it holds for Connect's turn, or one running
    (`gentle.GENERATE_WAITS`)? Never raises: a look that fails is no mark."""
    try:
        from app import locks
        from app.services import gentle
        return locks.in_use(gentle.GENERATE_WAITS)
    except Exception:
        return False


def _generate_first():
    """Haya-LD: a gentle PC (`power.gentle`) with a Generate running — `results` held by a holder whose verb is a
    Generate's (the analyzer's, the window's wait for it); a sort or a put-back of the library holds it too, briefly,
    and is no Generate. A holder that can't be read is none. Never raises."""
    try:
        from app import locks
        from app.connect import power
        if not (power.gentle()[0] and locks.in_use("results")):
            return False
        return str((locks.read_holder("results") or {}).get("verb") or "").startswith("Generate")
    except Exception:
        return False


_CPU_BUSY = [False]             # Connect's process: the busy line's last answer (its hysteresis across passes)


def _cpu_busy(load=None, clock=None, sleep=None):
    """AUDIO-FILL (A5, the lead 2026-11-26): the window scheduler's own rule for background work, for Connect's process,
    which has no scheduler (`gentle.hold` answers only in the window's) — `gentle.busy_line`, the one function both ask:
    every program's CPU share since this was made (waited out to `gentle.LOAD_WINDOW_S` when the pass's real sound took
    less), busy at or over `power.BUSY`, quiet again only under `power.QUIET` (the last answer kept for the process,
    `_CPU_BUSY`). -> `busy()`; a reading that fails keeps the last answer. Stand-ins (tests): `load` a
    `power.CpuLoad`, `clock`, `sleep`."""
    from app.connect import power
    from app.services import gentle
    load = load if load is not None else power.CpuLoad()
    clock, sleep = clock or time.monotonic, sleep or time.sleep
    began = clock()
    try:
        load.sample()
    except Exception:
        pass

    def busy():
        left = gentle.LOAD_WINDOW_S - (clock() - began)
        if left > 0:
            sleep(left)
        try:
            share = load.sample()
        except Exception:
            share = None
        _CPU_BUSY[0] = gentle.busy_line(share, _CPU_BUSY[0])
        return _CPU_BUSY[0]
    return busy


def _resume_of(job):
    if job["state"] in IN_FLIGHT:
        return job["state"]
    return job.get("resume") if job["state"] == "waiting" else None


def _started(ledger, jid):
    """Has a batch of the job reached Anki Miner (anything but a call it refused)? Until then the job can still be
    dropped, picked again and checked again (adversary P2.4-A #1)."""
    return any(b["state"] != "refused" for b in ledger.batches(jid))


def _wait(ledger, job, wait, out, parked=None):
    """The job waits with one reason. Until a batch has reached Anki Miner it keeps no step to resume at: it picks
    again from the list as it is then (so it can be dropped, its pairing is checked again, and it never holds the
    level raise's look, `ledger.in_flight`; adversary P2.4-A #1); once one has, it resumes at mining at the earliest
    (it finishes, E18). A wait for the next start parks it for this run."""
    resume = wait.resume
    if resume in BEFORE_MINING or resume == "mining":
        resume = "mining" if _started(ledger, job["id"]) else None
    if wait.reason != STOPPED_BY_YOU and ledger.is_stopped(job["id"]):
        wait = Wait(STOPPED_BY_YOU, look=False, resume=wait.resume)     # review A10: a stop's stone says so
    now = ledger.job_by_id(job["id"]) or {}
    if (now.get("state"), now.get("reason"), now.get("resume")) != ("waiting", wait.reason, resume):
        ledger.set_state(job["id"], "waiting", reason=wait.reason, resume=resume)   # the same wait: nothing written (S19)
    if now.get("reason") != wait.reason:    # one line a change, never a look's (alpha 2's try: the log never said why)
        log.info("Connect: job %s (item %s) waits: %s", job["id"], job["item_id"], wait.reason)
    out["waiting"][job["item_id"]] = wait.reason
    if parked is not None and not wait.look:
        parked[job["id"]] = now.get("asked_at")


def _held():
    """One store handle for store reads back to back (L3.3's `library_store.held()`, §6.12): each `open_store` inside
    it returns the span's handle. Only around store reads: never around Anki or AnkiConnect, Anki Miner, a lock's
    wait, the tokenizer or tsubasa (seconds to minutes: a store marked damaged meanwhile couldn't be set aside by
    Repair while the handle stays open; adversary L3.3 wiring #1-#3)."""
    from app import library_store
    return library_store.held()


def _drop_held(held):
    """Any Anki Miner failure: the run's set of look-ups (`held`, row 25) read again, and the answers kept for the
    next run with it (DSA-CONNECT 2, `verbs.drop_anki_miner_held`)."""
    from app.cli import verbs
    verbs.drop_anki_miner_held(held)


def _speech_ready(steps, lang, miner, profile):
    """`anki_miner.speech_ready` handed the settings export this run's set holds for `profile` (row 25) and the stamp
    of Anki Miner's files it was read at (DSA-CONNECT 4: while they still stamp so, the model the profile holds is never
    imported again); else none, and every model is set in turn as before. A stand-in with no set hands none."""
    from app.connect import anki_miner, lineup
    held = (getattr(steps, "_anki_miner_sets", None) or {}).get(lang) or {}
    got = held.get("set")
    export = got[3] if got and got[1] == profile else None
    return anki_miner.speech_ready(miner, lang, profile, lineup.folder(lineup.SPEECH), export=export,
                                   read_with=held.get("stamp") if export is not None else None)


def _updating(ledger, lang, on):
    """F9 (P4.1 row 4.1.7): Connect's own Generate marked (`on`) or cleared in the ledger's meta, each in its own short
    transaction; nothing written when the mark already reads so (S19). A ledger fault is logged, never a reason not to
    Generate (R15). `ledger` None: nothing to mark."""
    if ledger is None:
        return
    try:
        if not on and ledger.updating(lang) is None:
            return
        with ledger.transaction():
            if on:
                ledger.mark_updating(lang)
            else:
                ledger.updated(lang)
    except Exception:
        log.exception("Connect couldn't %s its *updating your list* mark (%s)", "set" if on else "clear", lang)


def _working(ledger, lang, on):
    """Alpha 3 A2 (the waits' adversary): this look working through the language's episodes, marked (`on`) from its
    first episode until its pass ends, or cleared, in the ledger's meta (`working:<lang>`), each in its own short
    transaction; nothing written when the mark already reads so (S19). Between two episodes nothing is in flight for
    a moment: the mark keeps the ones behind on *its turn* (`status._turns`), never a flip to *Connect's next look* at
    every episode's end. A ledger fault is logged, never a reason not to mine (R15)."""
    try:
        if (ledger.working(lang) is not None) == bool(on):
            return
        with ledger.transaction():
            if on:
                ledger.mark_working(lang)
            else:
                ledger.worked(lang)
    except Exception:
        log.exception("Connect couldn't %s its *working through the episodes* mark (%s)", "set" if on else "clear",
                      lang)


def _job(steps, ledger, lang, job, store_now, line, out, only_marked=False):
    """One job from where it stands to `done` (or a finished state). Raises Wait / Needs. `only_marked`: *Mine only
    episodes I've pre-studied* on for this pass (`_prestudied_switch`)."""
    jid, item_id = job["id"], job["item_id"]
    if _swap_moved(ledger, job):            # ASK-MOVE: the learner picked another line for its word since
        out["dropped"].append(item_id)
        return
    step = _resume_of(job)
    droppable = step in BEFORE_MINING and not _started(ledger, jid)
    foreign = bool(job.get("store_id") and store_now and job["store_id"] != store_now)
    if foreign and droppable:
        ledger.set_state(jid, "dropped", reason="the library was set up again")
        out["dropped"].append(item_id)
        return
    if not job.get("store_id") and droppable:
        # queued before SCHEMA 3 (the 2.x preview's inbox): which library it came from isn't known, so it is never
        # mined into this one (P2.1 adversary #12) — named as a gap, as a read of the log Connect can't trust is
        ledger.set_state(jid, "dropped", reason="queued before Connect kept its library's identity")
        with ledger.transaction():
            ledger.add_gap(lang, [item_id])
        out["dropped"].append(item_id)
        return
    if droppable and job.get("kind") == LEVEL and not job.get("asked_at") and job.get("source") not in level.KEPT:
        ledger.set_state(jid, "dropped", reason=LEVEL_DROPPED)
        out["dropped"].append(item_id)
        return
    current = getattr(steps, "in_current", None) if job.get("kind") == SHOW and not job.get("asked_at") else None
    if droppable and item_id not in line and not inbox.keeps(job, current=current(lang, item_id) if current else None):
        # an ask, a level raise beyond the line (P4.1), a show's earlier part while in Current (Michi-EO)
        ledger.set_state(jid, "dropped", reason=LEFT_TOP)
        out["dropped"].append(item_id)
        return
    if (droppable and job.get("kind") != ASKED and not job.get("asked_at")
            and job.get("source") != level.BEST         # Kantan-SD: chosen for the context you remember
            and not (ledger.picked(jid) or {}).get("forced")             # your *Mine anyway* on it too (round 2 B6)
            and getattr(steps, "watched", lambda _l, _j: False)(lang, job)):     # your ask on it is a yes (A1)
        # laptop round 8 #49 (LF4-1 = A): 3.0's rule, `level.WATCHED_GIVES_NO_NEW_CARDS` — no new cards on Connect's
        # own from an episode you've watched, a first mining or a level raise; its words go to the episodes that hold
        # them ahead of you
        ledger.set_state(jid, "dropped", reason=WATCHED)
        out["dropped"].append(item_id)
        return
    if droppable and _books_aside(steps, ledger, lang, [job], reopen=False):
        # alpha 4 M1: a job queued since this look read its inbox (a press's), set aside as the inbox's are
        out["skipped"].append(item_id)
        return
    hold = (droppable and only_marked and held_by_prestudy(job)
            and not (ledger.picked(jid) or {}).get("forced"))         # your *Mine anyway* on it is a yes too
    if hold and not steps.prestudied(lang, item_id):
        if job.get("source") == level.PRESTUDIED and item_id not in line:
            ledger.set_state(jid, "dropped", reason=LEFT_TOP)   # MINE-STUDIED: un-marked before its turn: nothing else
            out["dropped"].append(item_id)                      # brought it here
            return
        raise Wait(NOT_PRESTUDIED, look=False)      # PRESTUDIED-MINE: waits for its mark, parked for this run
    steps.hold_waiting = hold                       # PRESTUDY-NEW: its pick holds the words waiting for a look
    record = not foreign
    _stop_here(steps, ledger, lang, job, step, record)
    if droppable:
        # at the cap: one count, no pick and no write (S19, review B adv #2); never an ask (#42)
        full = _full(steps, lang, asked=bool(job.get("asked_at")), job=job, ledger=ledger)
        if full is not None:
            raise full
    try:
        # laptop round 9 #56: the job's Stop asked by every program waited on in these steps (`stopping.wait`): a
        # look-up still under way at a press is ended, and the job stops before the step it was in
        with stopping.watching(lambda: _stop_pressed(ledger, jid, steps)):
            repicks = 0             # a profile or pairing that changed since the pick: picked again (at most twice)
            while repicks < 3:
                try:
                    if step in (None, "picking"):
                        _stop_here(steps, ledger, lang, job, step, record)
                        got = _pick(steps, ledger, lang, job, record)
                        _through(ledger, lang, "picking")
                        if got is None:
                            out["done"].append(item_id)
                            return
                        step = "filling" if got == "filling" else "fit-check"
                    if step == "fit-check":
                        _stop_here(steps, ledger, lang, job, step, record)
                        _fit(steps, ledger, lang, job)
                        step = "mining"
                    if step == "mining":
                        _stop_here(steps, ledger, lang, job, step, record)
                        if _swap_moved(ledger, job):        # (the timing check can take minutes: pressed meanwhile)
                            out["dropped"].append(item_id)
                            return
                        _mine(steps, ledger, lang, job, record=record)
                        _drop_online(steps, job, ledger)    # Michi-YT: its clips and pictures are made: the video goes now
                        _drop_browser(steps, job)   # Netflix / Disney+: Ukai's clips too (`connect.browser`)
                        step = "filling"
                    break
                except _Again:
                    step = "picking"            # Michi-NT: the same subtitle, another file — no re-pick spent
                except Repick:
                    step = "picking"
                    repicks += 1
            else:
                raise Needs("repick", "Anki Miner's profile or the episode's pairing keeps changing; nothing was "
                            "mined.")
    except _Finished as f:
        out[f.state if f.state in ("skipped", "dropped") else "failed"].append(item_id)
        return
    except stopping.Stopped:
        ended = True                        # #56: a program it waited on ended at your press
    else:
        ended = False
    if ended:
        # outside the handler: the Wait keeps no frame of the ended program (#17)
        _stopped(steps, ledger, lang, job, step, record)
    if step == "filling":
        _fill(steps, ledger, lang, job)
        step = "ordering"
    if step == "ordering":
        _order(steps, ledger, lang, job)
    ledger.set_state(jid, "done", reason=None)
    ledger.forget_stop(jid)                 # a *Stop* pressed while its cards were filled and ordered: nothing left
    out["done"].append(item_id)
    _held_seen(steps, ledger, lang, job)


def _held_seen(steps, ledger, lang, job):
    """PRESTUDY-NEW: a job ended whose pick held words waiting for a look (`picked["held"]`) — the words of its episode
    he has stepped onto since (owed: a step during the job found it open, so its own top-up couldn't join it,
    `Ledger.queue_level` -> None) get their top-up now (`level.top_up_seen`). Best-effort: a store or ledger that can't
    be read now leaves them owed, for Connect's next look or his next step."""
    held = (ledger.picked(job["id"]) or {}).get("held")
    seen = getattr(steps, "seen_since", None)
    if not held or seen is None:
        return
    try:
        seen(lang, job, ledger)
    except Exception as e:
        log.info("Connect: the words held from job %s weren't looked at again: %s", job["id"], e)


def _stop_here(steps, ledger, lang, job, step, record):
    """Laptop round 8 #47: *Stop* pressed on this job -> it stops here, before `step` (nothing of the step done): the
    press used up, the job waits for your next ask (`Ledger.held_by_stop`), resuming at `step`."""
    if step in ("filling", "ordering"):
        return                              # its cards are made: it finishes (seconds), the press forgotten at its end
    if not ledger.stop_asked(job["id"]):
        why = _cut_now(steps)
        if not why:
            return
        _cut_by_pause(steps, job["id"], why)
    _stopped(steps, ledger, lang, job, step, record)


def _stopped(steps, ledger, lang, job, step, record):
    """The job stops before `step` at your press. Every stop comes here: `_stop_here`'s, a program ended mid-step
    (laptop round 9 #56) and the batch Anki Miner ended (`_stopped_mid_batch`). The cards its batches made so far
    are kept first (`_keep_made`); only then is the press used up, so the job reads *Stopping…* until it has
    stopped (row 56), the ask it carried kept (`Ledger.mark_stopped`) -> Wait for your next ask.
    Mado-PZ: cut by a pause of Anki Miner's circle (no press of yours; `_cut_by_pause` marked it, so a resume a moment
    after the cut is no Stop either) it is never marked stopped — its cards so far kept, it waits `PAUSED` for this run
    alone and the resume's kick goes on from `step`. Haya-CL 3.0.17: cut so by the window's close too (`_cut_now`),
    waiting WINDOW_CLOSED: the window's next start goes on from `step`."""
    why = getattr(steps, "cut_why", None) if getattr(steps, "paused_cut", None) == job["id"] else None
    why = why or _cut_now(steps)
    if not ledger.stop_asked(job["id"]) and why:
        _cut_by_pause(steps, None)
        made = _keep_made(steps, ledger, lang, job, record)
        log.info("Connect: job %s %s before %s (%d words made so far)", job["id"],
                 {PAUSED: "paused", STOPPED_FOR_START_OVER: "cut for Start over",
                  STOPPED_FOR_LIBRARY_MOVE: "cut for Move my library"}.get(why, "cut as the window closed"),
                 step or "its pick", len(made))
        raise Wait(why, look=False, resume=step)
    made = _keep_made(steps, ledger, lang, job, record)
    now = ledger.job_by_id(job["id"]) or {}
    if lining_up(now.get("reason")):        # Stage B (AB-Q3): *Stop* while its audiobook is lined up stops that too
        row = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (f"{LINEUP_PAIR}{int(job['id'])}",)).fetchone()
        if row is not None:
            from app.connect import lineup
            lineup.stop(row[0])
        elif getattr(steps, "stop_line_up", None) is not None:
            try:
                steps.stop_line_up(lang, job)
            except (Wait, Needs):
                log.info("Connect: job %s's line-up couldn't be found to stop (the library is busy)", job["id"])
    ledger.mark_stopped(job["id"], now.get("asked_at"))
    log.info("Connect: job %s stopped by you before %s (%d words made so far)", job["id"], step or "its pick",
             len(made))
    raise Wait(STOPPED_BY_YOU, look=False, resume=step)


def _keep_made(steps, ledger, lang, job, record):
    """A job you stopped keeps the cards its batches made (#47's batch you stopped; row 56: any stop once a batch has
    made some): recorded in the store (made words, no receipt: the episode isn't mined yet) and their clips named,
    before Anki's next sync. A store busy now is no matter: the resumed job records them all. -> {word: [note id]}"""
    made = _made(ledger, job["id"])
    if made and record:
        try:
            steps.record(lang, job, made, None, _tag(job))
        except (Wait, Needs):               # review A7: the resumed job records them all
            log.info("Connect: the store couldn't take job %s's cards now; they're recorded when it goes on",
                     job["id"])
        _name_media_at_end(steps, ledger, lang, job)
    return made


def lining_up(reason):
    """Is a job's reason a book waiting while its audiobook is lined up (`LINING_UP…`: the row's *Stop*)?"""
    return isinstance(reason, str) and reason.startswith(LINING_UP)


def _lining(reason, pair):
    """A wait on a pair's line-up (looked at again), naming the pair (`_line_up` keeps it for the part's *Stop*)."""
    wait = Wait(reason)
    wait.pair = pair
    return wait


def _newer(asked, at):
    """Is the ask `asked` (the ledger's or the store's stamp) newer than `at` (Connect's) — B-19: compared as keys."""
    from app.connect.ledger import stamp_key
    return bool(asked) and stamp_key(asked) > stamp_key(at)


def _keep_pair(ledger, jid, pair):
    """The pair a part waits on, kept for its *Stop* (`_stopped`: no store read at the press, review B-9) — written
    only when it changed (S19)."""
    key = f"{LINEUP_PAIR}{int(jid)}"
    row = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    if row is None or row[0] != pair:
        with ledger.transaction():
            ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, pair))


def _free_stopped(ledger, lang):
    """A stopped line-up started again (a *Mine now* on one part): the book's other parts parked on the stop are
    queued again, and the run woken so it tries them now (`_woken`: review B-8)."""
    freed = [j["id"] for j in ledger.jobs(lang, states=("waiting",)) if j.get("reason") in LINING_UP_STOPS]
    for jid in freed:
        ledger.set_state(jid, "queued")
    if freed:
        from app.connect import kick
        kick.wake()


def _line_up(steps, ledger, lang, job, book):
    """Michi-AB Stage B: a book's part whose EPUB Hon paired with its audiobook, lined up first (`steps.line_up`) -> the
    line-up its words are cut from ({key, grade, files}), or None (no audiobook, nothing to line up, given up: mined as
    the book). Raises Wait while it lines up (LINING_UP…, looked at again), and for the speech model's one question
    (SPEECH_NEED: recorded once for the language, the book held by it). AB-Q4's plain line recorded once a book.
    BOOK-LINE: a swap's one card (⇄, *Add now*) never waits here nor asks: the line-up as it stands (`steps.lined_up`,
    read only), else the book's card now — once the book is lined up, Card sound gives it the narrator (PROVISIONAL)."""
    line_up = getattr(steps, "line_up", None)
    if line_up is None or not book or not book[1]:
        return None
    if job.get("kind") == SWAP:
        from app.connect import anki_miner
        look = getattr(steps, "lined_up", None)
        got = look(lang, book[1]) if look is not None and anki_miner.mines_now("audio") else None
        return (got or {}).get("lineup") or None
    try:
        got = line_up(lang, job, book[1])
    except Wait as w:
        if getattr(w, "pair", None):
            _keep_pair(ledger, job["id"], w.pair)
        if getattr(w, "restarted", False):
            _free_stopped(ledger, lang)
        if lining_up(w.reason):
            _book_answered(ledger, lang, book[1])     # paired and lining up now: the book asks no more
        raise
    if got and got.get("book_ask"):
        if job.get("source") == level.BEST:
            return None                 # never the book's question: one sentence borrowed (Card sound voices it)
        if _book_question(ledger, lang, got):
            raise Wait(got["book_ask"])
        return None
    _book_answered(ledger, lang, book[1])
    if not got:
        return None
    if got.get("ask"):
        if ledger.need(lang, SPEECH_NEED, got["ask"], standing=True):
            log.info("Connect: asks for Anki Miner's speech model (%s)", lang)
        raise Wait(got["ask"], look=False)
    if got.get("line") and got.get("item_id") is not None:
        ledger.need(lang, PARTIAL_NEED, got["line"], item_id=got["item_id"], standing=True)
    if got.get("lineup") and got.get("item_id") is not None:
        _add_audio_offer(steps, ledger, lang, book[1], got["item_id"])
    return got.get("lineup") or None


def _queue_sound(ledger, lang, ids, rewritten=()):
    """AUDIO-FILL: a part's new cards noted for Card sound's automatic pass (`card_sound.queue_new`; never raises);
    `rewritten`: those a swap rewrote in place (VOICE-CHECK: one it left silent gets the voice before its day)."""
    from app.connect import card_sound
    card_sound.queue_new(ledger, lang, ids, rewritten)


def _card_sound(steps, ledger, lang, parked, tried=()):
    """AUDIO-FILL: once the language's jobs are through this pass, Card sound's automatic pass (`steps.card_sound`:
    the new cards' real sound, the AI voice's window). It stops between two lines or two sentences — and the pass
    goes on — when a part comes in meanwhile (an open job: *Mine now*, a placement read; sound never holds a part
    back), for Connect's stop or an update staged, on battery, and when the session can't write now (you review, Anki
    closed, another profile, a Generate first on a gentle PC: `_blocked`). -> True when it stopped for a part (the
    loop looks again). Never raises."""
    make = getattr(steps, "card_sound", None)
    if make is None or _stop(steps):
        return False
    came = []
    from app.connect import kick
    woken = kick.wake_stamp()

    def should_stop():
        # a part waiting (*Mine now*), or a kick since the pass began — a placement in the library, a press: the
        # inbox is read by the loop's next look (review r2 #3)
        if _open_jobs(ledger, lang, parked, tried) or kick.wake_stamp() != woken:
            came.append(True)
            return True
        return bool(_stop(steps) or getattr(steps, "on_battery", lambda: False)() or
                    _blocked(steps, lang, None) is not None)
    try:
        make(lang, ledger, should_stop=should_stop)
    except Exception:
        log.warning("Connect's Card sound stopped on an error (%s)", lang, exc_info=True)
    return bool(came)


def _add_audio_says(ledger, lang, item):
    """The words of `item`'s open *Add the narrator's voice* line (its job's end leaves it: r1 S6)."""
    return {r[0] for r in ledger.conn.execute("SELECT say FROM needs WHERE language = ? AND kind = ? AND item_id = ? "
                                              "AND fixed_at IS NULL", (lang, ADD_AUDIO_NEED, item))}


def _add_audio_offers(steps, ledger, lang):
    """Kura-AB3 A2 (the lead's MUST): each book paired with its audiobook whose line isn't asked yet — or waits for its
    line-up — looked at read only: lined up now (paired since, its own subtitle checked or trusted, a sync finished) →
    its earlier cards offered (`_add_audio_offer`); able to be lined up, not yet → offered too, its press asking *Mine
    now* on its first part (`actions.add_audio_book`), whose job lines it up, seen and stoppable on its row. Never a
    listen or a sync started here (review A2 r4 B1). A book asked reads the ledger alone (S19). A busy library or a
    file away: the next pass. Never fails the pass."""
    books, lined_up = getattr(steps, "paired_books", None), getattr(steps, "lined_up", None)
    lineable = getattr(steps, "lineable", None)
    if books is None or lined_up is None:
        return
    try:
        pairs = books(lang)
    except Exception as e:                      # (a Wait: the library busy) the next pass
        log.info("Connect: couldn't read the paired books (%s): %s", lang, e)
        return
    for epub, item, sha in pairs:
        rec = _json_or_none(_meta(ledger, f"{ADD_AUDIO_ASKED}{lang}:{book_key(epub, sha)}"))
        due = _earlier_due(rec)
        if rec is not None and rec.get("stage") != ADD_AUDIO_WAITING and not due:
            continue
        try:
            lined = lined_up(lang, epub)
            able = bool(lined) or (lineable is not None and lineable(lang, epub))
        except Exception as e:
            log.info("Connect: couldn't look at a book's line-up (%s): %s", lang, e)
            continue
        if lined:
            _add_audio_offer(steps, ledger, lang, epub, lined.get("item_id", item))
        elif due:                               # (asked again only once lined up: never given up for it)
            continue
        elif able and rec is None:
            _add_audio_offer(steps, ledger, lang, epub, item, lined=False)
        elif not able and rec is not None:      # waiting, and it can't be lined up any more (r5 S2): the line goes
            _add_audio_gave_up(ledger, lang, f"{ADD_AUDIO_ASKED}{lang}:{book_key(epub, sha)}", rec)


def _add_audio_gave_up(ledger, lang, key, rec):
    """A waiting book's line fixed: kept together, nothing found or given up since — never "line it up" for good."""
    with ledger.transaction():
        ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                            (key, json.dumps(dict(rec, stage=ADD_AUDIO_GONE), sort_keys=True, ensure_ascii=False)))
        ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE language = ? AND kind = ? AND item_id = ? AND "
                            "fixed_at IS NULL", (_now(), lang, ADD_AUDIO_NEED, rec.get("item")))
    log.info("Connect: a book's earlier cards can't get the narrator's voice now (%s, item %s)", lang, rec.get("item"))


def _add_audio_offer(steps, ledger, lang, epub, item, lined=True):
    """Kura-AB3 A2 / AUDIO-FILL: the book `epub` with cards Connect made before its line-up (the store's made words of
    its parts, kept in its record: `notes`). Not lined up yet (`lined` False): ADD_AUDIO_NEED on the audiobook's `item`,
    worded ADD_AUDIO_WAIT, asked once (its record's stage `waiting`). Lined up (a part's job, or found by
    `_add_audio_offers`): its open line fixed and Card sound's day memo dropped (`card_sound.forget`), so *Add sound*'s
    count holds its cards — once a book (stage `lined`). A look that changes nothing reads the ledger alone (S19).
    Never fails the mine."""
    made = getattr(steps, "made_before", None)
    try:
        got = made(lang, epub) if made is not None else None
    except Exception as e:                      # the line is a nicety: the mine goes on
        log.info("Connect: couldn't count a book's earlier cards (%s): %s", lang, e)
        return
    if got is None:
        return
    title, notes, sha = got
    key = f"{ADD_AUDIO_ASKED}{lang}:{book_key(epub, sha)}"     # by its bytes: a moved book is asked once (r1 S1)
    rec = _json_or_none(_meta(ledger, key))
    if rec is not None and (rec.get("stage") != ADD_AUDIO_WAITING or not lined) and not (lined and _earlier_due(rec)):
        return
    if not lined and not notes:
        return                                  # (no card yet: nothing waits for the narrator)
    from app.connect import card_sound
    with ledger.transaction():
        ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, json.dumps(
            {"epub": os.path.abspath(epub), "item": item, "title": title, "notes": notes,
             "stage": ADD_AUDIO_LINED if lined else ADD_AUDIO_WAITING, "earlier": True},
            sort_keys=True, ensure_ascii=False)))
        if lined:
            ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE language = ? AND kind = ? AND item_id = ? AND "
                                "fixed_at IS NULL", (_now(), lang, ADD_AUDIO_NEED, (rec or {}).get("item", item)))
            card_sound.forget(ledger, lang)
        elif ledger.need(lang, ADD_AUDIO_NEED, ADD_AUDIO_WAIT.format(title=title), item_id=item, standing=True):
            log.info("Connect: asks for a book's line-up, for its earlier cards' sound (%s, item %s)", lang, item)
    if lined:
        log.info("Connect: a book lined up: Card sound counts its earlier cards again (%s, item %s)", lang, item)


def _earlier_due(rec):
    """Kura-AB5 (#431): a book's record asked and lined up before an earlier copy's cards counted (`earlier` unset,
    3.0.8's): looked at once more for those."""
    return isinstance(rec, dict) and rec.get("stage") == ADD_AUDIO_LINED and not rec.get("earlier")


def book_key(epub, sha256=None):
    """Kura-AB2: a book's answer key — its EPUB's sha256 (the answer follows a moved or renamed book; a new edition is
    asked again), else its path."""
    from app import library_store
    return f"sha256:{sha256}" if sha256 else f"path:{library_store.path_key(os.path.abspath(epub))}"


def _meta(ledger, key):
    row = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def _json_or_none(text):
    try:
        got = json.loads(text)
    except (TypeError, ValueError):
        return None
    return got if isinstance(got, dict) else None


def _book_question(ledger, lang, got):
    """Kura-AB2: the book's one question (`Steps._book_audio`'s `got`: its words, the part it is asked by, its key and
    EPUB) -> True while it holds the book (each part held by its words, looked at again at each look: an audiobook
    paired since, by any door, lets it go); False — answered (*Mine without audio*, by its sha256 or its path), or its
    card dismissed (kept as an answer, so a later part never asks again): mined as the book. A question the same EPUB
    asked by another part before (its first part left the library) goes, so one card stands for the book; another copy
    of the same bytes elsewhere is a book of its own (its answer shared: the same key). Read first: a look that
    changes nothing writes nothing and takes no lock (S19)."""
    item, key, say, epub = got["item_id"], got["key"], got["book_ask"], os.path.abspath(got["epub"])
    if any(_meta(ledger, f"{BOOK_SAID}{lang}:{k}") for k in dict.fromkeys((key, book_key(epub)))):
        return False
    record = json.dumps({"key": key, "epub": epub}, sort_keys=True, ensure_ascii=False)
    lo = f"{BOOK_ASKED}{lang}:"
    mine = f"{lo}{item}"
    stale = [k for k, v in ledger.conn.execute("SELECT key, value FROM meta WHERE key >= ? AND key < ?",
                                               (lo, lo[:-1] + ";")).fetchall()
             if k != mine and (_json_or_none(v) or {}).get("epub") == epub]
    open_need = ledger.conn.execute("SELECT say, dismissed_at FROM needs WHERE language = ? AND kind = ? AND "
                                    "item_id = ? AND fixed_at IS NULL", (lang, BOOK_AUDIO_NEED, item)).fetchone()
    if not stale and _meta(ledger, mine) == record and open_need is not None and open_need[0] == say and \
            open_need[1] is None:
        return True                                 # asked already, as it is: nothing to write
    with ledger.transaction():
        for meta_key in stale:
            ledger.conn.execute("DELETE FROM meta WHERE key = ?", (meta_key,))
            ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE language = ? AND kind = ? AND item_id = ? AND "
                                "fixed_at IS NULL", (_now(), lang, BOOK_AUDIO_NEED, int(meta_key[len(lo):])))
        if _meta(ledger, mine) != record:
            ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (mine, record))
        if ledger.need(lang, BOOK_AUDIO_NEED, say, item_id=item, standing=True):
            log.info("Connect: asks whether a book has its audiobook (%s, item %s)", lang, item)
        elif open_need is not None and open_need[1] is not None:
            # *Dismiss*: you let it be — mined as the book, never held for good; kept, since the part whose job ends
            # takes its needs with it and the next part would ask again
            ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                                (f"{BOOK_SAID}{lang}:{key}", DISMISSED))
            return False
    return True


def _book_orphans(ledger, lang):
    """Kura-AB2: a book's question no waiting part holds any more (its parts' jobs ended without an answer — dropped,
    skipped, removed — while the part it is asked by has no job to take it along) fixed, by itself: never a card that
    nothing clears. A job's end; nothing open: the ledger read alone."""
    open_needs = [n for n in ledger.needs(lang, listed=False) if n["kind"] == BOOK_AUDIO_NEED]
    if not open_needs:
        return
    held = {j.get("reason") for j in ledger.jobs(lang, states=("waiting",))}
    for n in open_needs:
        if n["say"] not in held:
            _fixed_book(ledger, lang, n["item_id"])


def _fixed_book(ledger, lang, item):
    """The book question asked by part `item` fixed — that question alone, never the part's other needs (03 §4)."""
    with ledger.transaction():
        ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE language = ? AND kind = ? AND item_id = ? AND "
                            "fixed_at IS NULL", (_now(), lang, BOOK_AUDIO_NEED, item))
    log.info("Connect: fixed by itself (%s, %s): item %s", lang, BOOK_AUDIO_NEED, item)


def _book_answered(ledger, lang, epub):
    """Kura-AB2: the book `epub` asks no more (an audiobook paired since — *Pick its audiobook…*, a look, Hon's own
    question — or Anki Miner can't line it up now): its open question fixed, by itself; never the asking part's other
    needs. Nothing open: the ledger read alone."""
    open_ids = {n["item_id"] for n in ledger.needs(lang, listed=False) if n["kind"] == BOOK_AUDIO_NEED}
    if not open_ids:
        return
    want = os.path.abspath(epub)
    for item in sorted(open_ids):
        rec = _json_or_none(_meta(ledger, f"{BOOK_ASKED}{lang}:{item}")) or {}
        if rec.get("epub") == want:
            _fixed_book(ledger, lang, item)


def _pick(steps, ledger, lang, job, record=True):
    """The pick step -> what it picked; None when it found no word (the job done with nothing to make); "filling"
    when it found none after an earlier batch made some (those recorded, then filled and ordered: adversary #6)."""
    jid = job["id"]
    book = _reading_source(steps, lang, job)        # Z-9: a book or a text, once Anki Miner reads them
    # Stage B: its audiobook lined up first — before the step is written: a part waiting on the line-up writes its
    # row only when its line changes (review B-15)
    lined = _line_up(steps, ledger, lang, job, book) if book is not None else None
    web = _online(steps, lang, job) if book is None else None      # Michi-YT: an online title's episode
    # (an online one: no download's percent from an earlier try — in the same one write, S19)
    ledger.set_state(jid, "picking", **({"progress": None} if web is not None else {}))
    subtitle = None
    if web is not None:
        fetched = _download(steps, ledger, lang, job, web)
        if fetched is None:                         # no Anki Miner to fetch it: as a pick that finds none
            _record_made(steps, ledger, lang, job, record)
            ledger.set_state(jid, "skipped", reason=MINER_ABSENT, skipped={"mining": MINER_ABSENT})
            raise _Finished("skipped")
        video, subtitle = fetched
    else:
        video = steps.video(lang, job) if book is None else None
    heard = None                                    # Z-16: an audio item's own wait line, when nothing is found
    if book is None and video is None:
        video, heard = _audio(steps, lang, job)     # an audio file, once Anki Miner mines audio
    if book is None and video is None and job.get("kind") == LEVEL and not job.get("asked_at"):
        # laptop round 8 #49 (LF4-1 ⭐ A): a level raise never asks for a video — an episode already mined whose video
        # is gone waits quietly (its own reason: never *Needs you*'s *No video*), and goes on at a start that finds the
        # video again (review A8: its new words aren't lost); your ask on it asks for the video as any (A1)
        if not _rehome(steps, ledger, lang, job):
            raise Wait(heard or LEVEL_NO_VIDEO, look=False)
        raise _Finished("skipped")
    if book is None and video is None and heard:
        raise Wait(heard, look=False)               # parked as *No video* is: looked at again at the next start
    if book is None and video is None:
        folder = steps.video_moved(lang, job)
        raise Wait(MOVED.format(folder=folder) if folder else NO_VIDEO, look=False)
    pairing = steps.pairing(lang, job)
    before = ledger.picked(jid) or {}
    mode = _spoilers_now(steps, lang)       # (s6: read before the pick — a switch during it is a mismatch, picked again)
    # Michi-NT (Mattias #XP44T6): its library copy wasn't timed, and the same subtitle re-timed beside its video was
    # found (`_fit`, `retimed_beside`) — picked from that file, for that video, while it is there
    beside = before.get("beside") if book is None and subtitle is None else None
    if beside and (before.get("video") != video or not os.path.isfile(beside)):
        beside = None
    if book is not None:
        got = steps.pick(lang, job, None, reading=book[0])
    elif subtitle is not None:
        got = steps.pick(lang, job, video, subtitle=subtitle)      # its own captions, fetched with it
    elif beside:
        got = steps.pick(lang, job, video, subtitle=beside)
    else:
        got = steps.pick(lang, job, video)
    declined = ledger.declined(lang, job["item_id"])     # Anki Miner turned them down once: never sent again (#19)
    outcomes, skipped = ledger.declined_outcomes(lang, job["item_id"]), set()
    if got.get("anki_miner"):
        # laptop round 8 #52 (LF4-4 ⭐ A): a word this Anki Miner has no definition for, in any episode, is no card here
        # either (a name: sent once a version, never again with every episode)
        declined |= ledger.uncardable(lang, got["anki_miner"])
        skipped = ledger.skipped_words(lang, got["anki_miner"])       # Michi-RM3: *Skip this word*, any part
        declined |= skipped
    if job.get("kind") == SWAP:
        from app.connect import swap
        since = swap.asked_since(ledger, job)
        if since is not None:   # NEEDS-TRUE: a learner's own ⇄ asks Anki Miner again, once a press: only the answers since
            outcomes = ledger.declined_since(lang, job["item_id"], since)
            declined = set(outcomes) | skipped
    words = [w for w in got.get("words") or [] if (w.get("word"), w.get("reading")) not in declined]
    words, asked = _chosen_lines(ledger, lang, job, words)
    seen = _VideosOnce(steps)       # DSA-CONNECT (G6): each other episode's video looked up once in this step
    with _reads_once(steps):        # DSA-CONNECT 2: and its pairing and row read once, in one open
        words, best = _best(seen, ledger, lang, job, words, got.get("file")) if book is None else (words, [])
        words, sources = _borrow(seen, lang, job, words)
    # SPOILER-FALLBACK: a word the other episode gave no line has only its own, past what you've watched: it waits
    best += asked + [{"word": w["word"], "reading": w["reading"], "waits": True} for w in words if w.get(UNWATCHED)]
    words = [w for w in words if not w.get(UNWATCHED)]
    # CONNECT-IPLUS1: every card i+1 — a word whose line (wherever Best cut it) still holds another new word is never
    # sent: it waits for an easier sentence, said in *left out* (PROVISIONAL). A Swap is the learner's press on one
    # card, its line the learner's or Swap's own choice (`swap.choose_line`: an i+1 line when it finds one): never refused here
    if job.get("kind") != SWAP:
        from app.connect.ledger import LEFT_NOT_I1
        words, held_back = _gate(words)
        best += [{"word": w["word"], "reading": w["reading"], "waits": True, "why": LEFT_NOT_I1, **_needs(w)}
                 for w in held_back]
    if any(w.get("waits") for w in best):
        # (s6: picked again after a batch — a word this job made already has its card: it waits for nothing)
        made = {(o["word"], o["reading"]) for o in ledger.outcomes(jid) if o["outcome"] == "made"}
        best = [w for w in best if not (w.get("waits") and (w["word"], w["reading"]) in made)]
    picked = {"words": words, "file": got.get("file"), "subtitle": got.get("subtitle"),
              "video": video, "pairing": fit_check.version(pairing), "profile": got.get("profile"),
              "anki_miner": got.get("anki_miner")}
    if sources:
        picked["sources"] = sources                 # Kantan-SD 6: the other episodes its words' lines are cut from
    if mode != _ALLOWED:
        picked[SPOILERS] = mode                     # SPOILER-FALLBACK s6: the mode it was picked for (`_spoilers_moved`)
    left = _taken_by_none(ledger, lang, _left_out(got, declined, outcomes, skipped, best), words)
    if left:
        picked["left"] = left                       # Kantan-MA: why a word of it gets no card (`ledger.left_of`)
    held = [[w.get("word"), w.get("reading")] for w in got.get("not_offered") or ()
            if isinstance(w, dict) and w.get("reason") == "waiting"]
    if held:
        picked["held"] = held                       # PRESTUDY-NEW: looked at again when the job ends (`_held_seen`)
    from app.connect import online
    if (isinstance(pairing, dict) and (pairing.get("verdict") == "transcribed" or (
            pairing.get("producer") == "source" and steps.heard(lang, job)))) or (
            web is not None and web.get("fetched_with") == online.HEARD_TEXT):     # (Michi-YT3: heard at arrival)
        picked["from_audio"] = True                 # Michi-NS (Q5): its subtitle was made from its audio: tagged
        #                                             (Hato-SP: and one another tool made, by its name: `library.heard`)
    best = [w for w in best if not w.get("waits")]  # (SPOILER-SAFE: a waiting word is `left`'s alone)
    if best:
        picked["elsewhere"] = best                  # Kantan-SD: words whose card comes from a better sentence elsewhere
    if web is not None:
        picked["online"], picked["names"] = web["site"], web["names"]     # Michi-YT: its Source names the transcript
        picked["url"] = web.get("url")      # (Netflix / Disney+: the page Ukai records it on)
    if book is not None:
        picked["reading"], picked["book"] = book    # the file Anki Miner reads; the EPUB its cards are placed in
        if lined:
            picked["lineup"] = lined                # Stage B: its words cut from the audiobook where it was heard
    if beside:
        picked["beside"], picked["copy"] = beside, before.get("copy")
        picked["beside_at"] = _stamp(beside)    # the file as checked: changed or gone before a batch -> picked again
        picked["part_way"] = bool(before.get("part_way"))   # Michi-NT2: the copy's own verdict, for its re-time
    if before.get("forced") and before.get("pairing") == picked["pairing"] and before.get("video") == video:
        picked["forced"] = True     # *Mine anyway* (row 4.1.9) holds for the pairing and video you said it for (D5: a
        #                             marked origin's video standing in is another file); a new one clears it
    if got.get("absent"):
        _record_made(steps, ledger, lang, job, record)
        ledger.set_state(jid, "skipped", reason=MINER_ABSENT, picked=picked, skipped={"mining": MINER_ABSENT})
        raise _Finished("skipped")
    if not picked["words"]:
        if _made(ledger, jid):
            ledger.set_state(jid, "mining", picked=picked)
            _record_made(steps, ledger, lang, job, record)
            ledger.set_state(jid, "filling")
            return "filling"
        # an episode with nothing to make: its receipt (Mado's W2.2 ask: a finished zero-card job writes mined_at)
        steps.record(lang, job, {}, _now() if job.get("kind") not in (LEVEL, SWAP) else None, None)
        ledger.set_state(jid, "done", reason=NO_WORDS, picked=picked, skipped={"mining": NO_WORDS})
        return None
    ledger.set_state(jid, "fit-check", picked=picked)
    return picked


def _chosen_lines(ledger, lang, job, words):
    """ASK-MOVE-2: the words of a pick the learner chose a sentence for on the journey (`swap.take_chosen`): each is an
    ask of its own from exactly that sentence, made after this job, so it leaves this one -> (the words kept, [{word,
    reading, item_id, text, why}] moved, as `_best`'s). A ledger busy now: the job waits, never a card from another line."""
    if job.get("kind") == SWAP or not words:
        return words, []
    from app.connect import swap
    from app.connect.ledger import LEFT_CHOSEN, NEEDS_NO_ASK
    try:
        swap.ensure(ledger)
        out = swap.take_chosen(ledger, lang, [(w["word"], w["reading"]) for w in words])
    except sqlite3.OperationalError:
        raise Wait(LIBRARY_BUSY) from None
    return ([w for w in words if (w["word"], w["reading"]) not in out],
            [{"word": word, "reading": reading, "item_id": item, "text": "", "why": LEFT_CHOSEN,
              "needs": [NEEDS_NO_ASK]}
             for (word, reading), item in out.items()])


def _chosen_since_pick(ledger, lang, job, picked, todo):
    """ASK-MOVE-2: a sentence chosen (or asked for) since this job's pick — its timing check, or the batch before, can take
    minutes — is the one its card is made from: the word, never sent yet, leaves the job as at the pick (`_chosen_lines`),
    and the words that lean on its card wait with it (PRESTUDY-MINE's `_gate`) -> the words still to send."""
    from app.connect.ledger import LEFT_NOT_I1
    open_ = [w for w in todo if _outcome(ledger, job["id"], w) in (None, "not_attempted")]
    _kept, asked = _chosen_lines(ledger, lang, job, open_)
    if not asked:
        return todo
    gone, back = {(w["word"], w["reading"]) for w in asked}, []
    while True:
        lost = [w for w in open_ if (w["word"], w["reading"]) not in gone and any(tuple(k) in gone for k in
                                                                                  w.get("leans") or ())]
        if not lost:
            break
        back += lost
        gone |= {(w["word"], w["reading"]) for w in lost}
    picked["words"][:] = [w for w in picked["words"] if (w["word"], w["reading"]) not in gone]    # (`_mine`'s own list)
    _own_lines(picked, lambda w: False)     # (an episode only they were cut from leaves its `sources`)
    picked.setdefault("elsewhere", []).extend(asked)
    picked.setdefault("left", []).extend(
        [{k: w[k] for k in ("word", "reading", "why", "needs")} for w in asked]
        + [{"word": w["word"], "reading": w["reading"], "why": LEFT_NOT_I1, **_needs(w)} for w in back])
    ledger.set_state(job["id"], ledger.job_by_id(job["id"])["state"], picked=picked)
    return [w for w in todo if (w["word"], w["reading"]) not in gone]


STORE_READS = "store reads"     # DSA-CONNECT 2: the pick context's (made words, plan), the job's own pick's


def once_a_press(steps):
    """A journey press's own `steps` -> them, each item's pairing and row read once for that press (⛏, ⇄ and ▶ looked the
    same episode up 3 to 5 times, each a store open). They end with the press: the next one, and Connect's own work,
    read anew. A stand-in reads as it does."""
    if hasattr(steps, "_step_reads"):
        steps._step_reads = {}
    return steps


def row_of(steps, lang, item_id):
    """The item's row (`store.item`), the one already read where the reads are kept (`once_a_press`, `_reads_once`)."""
    if getattr(steps, "_step_reads", None) is not None:
        return steps._read_once(lang, {"item_id": item_id})[1]
    with steps._open(lang) as store:
        return store.item(item_id)


@contextlib.contextmanager
def _reads_once(steps):
    """DSA-CONNECT 2: while Best looks at other episodes and picks their lines (`_best`, `_borrow`), each item's pairing
    and row read once (`Steps._read_once`), whichever of `pairing`, `subtitle`, `title` and `video` asks first. A
    stand-in `steps` reads as it does."""
    if not isinstance(steps, Steps):
        yield
        return
    steps._step_reads = {}
    try:
        yield
    finally:
        steps._step_reads = None


class _VideosOnce:
    """DSA-CONNECT (G6): `steps` for one pick step's `_best` and `_borrow`, each item's video looked up once (Best's
    reach, its loop and `_borrow` asked it of the same few episodes up to 60 times, each a store open and the pairing);
    everything else is `steps`' own. It lives as long as the step: the mine step looks at the disk again."""

    def __init__(self, steps):
        self._steps, self._videos = steps, {}

    def video(self, lang, job):
        key = (lang, job["item_id"])
        if key not in self._videos:
            self._videos[key] = self._steps.video(lang, job)
        return self._videos[key]

    def __getattr__(self, name):
        return getattr(self._steps, name)


def _rehome(steps, ledger, lang, job):
    """VIDEO-SEASON: a best sentence's job (`level.BEST`: Surasura chose this episode's line, nobody asked) whose video
    isn't here: each word with an i+1 line whose video is here goes to it, a job of its own on that episode -> True when
    every word went (this job skipped, `REHOMED`), all in one write (`tidy.requeue`'s way). False: another level job, or
    a word is left — no such line, an open job in the way — and this job keeps those alone, waiting quietly as before,
    asked again at the next start; any failure moves nothing. A word known, ignored or carded since is the other
    episode's pick's to turn down. A moved word that waited here (`LEFT_WAITS`) waits no more: still waiting, each look
    would ask for it here again (`level.unwait`), and move it again, without end."""
    from app.connect import level, sentences
    from app.connect.ledger import LEFT_ELSEWHERE
    keys = [tuple(k) for k in job.get("words") or ()]
    if job.get("source") != level.BEST or not keys or ledger.outcomes(job["id"]):   # (one that made a card stays)
        return False
    mines, seen = getattr(steps, "mines", None), _VideosOnce(steps)
    try:
        # (one open for it all: a word no video is here for asks for every episode that says it, 3 opens each: 2,000 took
        # a minute, now 2 s; the picker reads kept tokens alone)
        with _held(), _reads_once(steps):
            found = sentences.choose(lang, keys, dial=sentences.BEST, top=1, used=ledger.used_lines(lang), clean=True,
                                     reach=lambda item_id: item_id != job["item_id"]
                                     and seen.video(lang, {"item_id": item_id}) is not None,
                                     books=bool(mines is not None and mines(lang, "books")))
        there, left = {}, []
        for key in keys:
            top = next(iter(found.get(key) or ()), None)
            if top is None or top.others or top.item_id in (None, job["item_id"]):
                left.append(key)        # (`others`: the gate there would refuse it, every card i+1)
            else:
                there.setdefault(top.item_id, []).append(key)
        with ledger.transaction():
            for item_id, its in sorted(there.items()):
                if ledger.queue_level(lang, item_id, its, source=level.BEST, store_id=job.get("store_id")) is None:
                    left += its         # (that episode's own open job can't take it now)
            ledger.unwait_gone(lang, job["item_id"], [k for k in keys if k not in left], why=LEFT_ELSEWHERE)
            if not left:
                ledger.set_state(job["id"], "skipped", reason=REHOMED, skipped={"mining": REHOMED})
            elif len(left) < len(keys):
                ledger.keep_words(job["id"], left)
    except Exception as e:
        log.info("Connect: job %s: its words' other lines not read (%s)", job["id"], e)
        return False
    return not left


def _best(steps, ledger, lang, job, words, here):
    """Kantan-SD, the sentence dial's Best (`app/connect/sentences.py`): each picked word whose best sentence is in
    another episode — strictly better than this one's own line (`sentences.better`), its video there — is cut from
    there instead. Kantan-SD 6: a video's line is cut inside this job — the word stays in its words, naming that
    episode's item (`from`; `_borrow` then picks its line there), so one Anki Miner call makes the episode's cards
    wherever their sentences are and every card is this job's. A line with no video (a book's, heard through its
    audiobook or the AI voice) keeps its own job: a level job of source `level.BEST` on that item names the word,
    and it leaves this job's words -> (the words kept, [{word, reading, item_id, text}] moved). Nearest, an ask
    (*Mine this*, *Mine now*: that episode's own lines), a level job, or any failure: the words as they are (a book
    or a text never calls it)."""
    if not words or not here or job.get("asked_at") or job.get("kind") == ASKED:
        return words, []
    spoiled = False
    try:
        from app.connect import sentences
        # *Spoilers* (SPOILER-SAFE): an episode past what you've watched gives no line — each word is cut from its safe
        # line wherever it is, whatever the dial (a level job too: a top-up ahead of you); one with none waits
        spoiled = _spoiled(steps._settings(lang), lang, here)
        if not spoiled and (job.get("kind") == LEVEL or sentences.dial_of(steps._settings(lang)) != sentences.BEST):
            return words, []
        own = job["item_id"]
        mines = getattr(steps, "mines", None)
        # (one line a word: the score's first and the mined episode's own are all it reads — the score's path)
        # (ONE-LINE: never a line another card holds — a line this job's pick took is refused by `_borrow`'s pick, which
        # shares its pick context: the word keeps its own line; each word's own line stays the one Best compares with)
        used = ledger.used_lines(lang)
        found = sentences.choose(lang, [(w["word"], w["reading"]) for w in words], here=here, dial=sentences.BEST,
                                 reach=lambda item_id: item_id != own and steps.video(lang, {"item_id": item_id})
                                 is not None, books=bool(mines is not None and mines(lang, "books")), top=1,
                                 used=used)
    except Exception as e:      # never the mining's fault: the episode's own lines, as Nearest (an unwatched one: wait)
        log.info("Connect: Best sentences not read (%s): %s", lang, e)
        return _all_wait(words) if spoiled else (words, [])
    kept, moved, own_weight = [], [], None
    try:
        with ledger.transaction():
            for w in words:
                key = (w["word"], w["reading"])
                choices = found.get(key) or []
                top = choices[0] if choices else None
                if spoiled:
                    if top is None:                 # no line in anything you've watched: it waits (D1 counts it)
                        moved.append({"word": key[0], "reading": key[1], "waits": True})
                        continue
                    mine = None                     # never the episode's own line: the safe one, however it compares
                else:
                    mine = next((c for c in choices if c.here), None)
                if mine is None and not spoiled:    # the list keeps no line of this episode: its own, as its episode
                    if own_weight is None:
                        own_weight = sentences.context_of(lang, here)
                    mine = sentences.Choice(here, own, w.get("line_text"), int(w.get("other_new") or 0),
                                            round(own_weight + float(w.get("young") or 0), 4), True, True)
                # (CONNECT-IPLUS1: a word whose own line isn't i+1 takes the other episode's line however the score
                # ranks the two — that episode's cut counts its card again, and the gate after says whether it goes)
                if not spoiled and (top is None or top.here or top.item_id is None
                                    or not (not_i1(w) or sentences.better(top, mine))):
                    kept.append(w)
                    continue
                if spoiled and top.item_id is None:
                    moved.append({"word": key[0], "reading": key[1], "waits": True})
                    continue                        # (a safe line outside the library: no job can cut it)
                if steps.video(lang, {"item_id": top.item_id}) is not None:
                    kept.append(dict(w, **{"from": top.item_id}))       # Kantan-SD 6: cut there, made by this job
                    if spoiled:                     # (its own line never: SPOILER-FALLBACK, kept in `own` by `_borrow`)
                        kept[-1][UNWATCHED] = True
                    continue
                if ledger.queue_level(lang, top.item_id, [key], source=level.BEST,
                                      store_id=job.get("store_id")) is None:
                    if spoiled:                     # (an open job there picks it, from what you've watched)
                        moved.append({"word": key[0], "reading": key[1], "item_id": top.item_id, "text": top.text})
                        continue
                    kept.append(w)      # an open job there already picks from the list as it is: it stays here
                    continue
                moved.append({"word": key[0], "reading": key[1], "item_id": top.item_id, "text": top.text})
    except Exception as e:              # the ledger busy: nothing moved (its transaction undone), as Nearest
        log.info("Connect: Best sentences not kept (%s): %s", lang, e)
        return _all_wait(words) if spoiled else (words, [])
    return kept, moved


# SPOILER-FALLBACK (3.0.27): a word `_best` cut from another episode's line because its own is past what you've watched
# carries this (in `own` once `_borrow` picked it there): no fallback puts it back on its own line — it waits
UNWATCHED = "unwatched"


def _all_wait(words):
    """*Spoilers*: a failure once the mined episode is known past what you've watched -> every word waits (no card
    now, never that episode's own line; made once a safe line comes)."""
    return [], [{"word": w["word"], "reading": w["reading"], "waits": True} for w in words]


def _borrow(steps, lang, job, words):
    """Kantan-SD 6: the words `_best` cuts from another episode's line (`from`: that episode's item) picked there as
    that episode's own job would pick them (`Steps.pick` with `only`: the same rule, so the same line), each kept in
    this job with its own line beside it (`own`: what Nearest would cut, where it goes back to when the other
    episode gives no card — `_own_lines`) -> (the words, {item id: {"video", "file", "subtitle", "pairing",
    "title"}}: the episodes they are cut from). An episode that can't be picked from now (its subtitle or video
    gone, the library busy, the word not offered there): its words keep their own lines, as Nearest (one whose own
    line is unwatched keeps its mark: it waits).
    CONNECT-28 s5 (OPEN 30 a, Sonic 2026-12-12): a word whose line there gives its card another form than its own
    line does (`sent`'s front, `pick.card_front`: それじゃ's own line, それじゃあ's there; 排队 here, 排隊 there) keeps
    its own line too — the card stays the word Nearest makes, and so does its duplicate check. s6 (Sonic 2026-12-13):
    under *Spoilers* too — a word whose own line is past what you've watched (`UNWATCHED`) takes the safe line only
    in its own line's form; otherwise it keeps that mark, so it waits for its episode (`_pick`), never cut there."""
    wanted, fronts = {}, {}
    for w in words:
        if w.get("from") is not None:
            key = (w["word"], w["reading"])
            wanted.setdefault(w["from"], []).append(key)
            fronts[key] = _front(w)
    if not wanted:
        return words, {}
    there, sources = {}, {}
    for item_id, keys in wanted.items():
        other = dict(job, item_id=item_id, only=keys)
        try:
            video = steps.video(lang, other)
            got = steps.pick(lang, other, video) if video is not None else None
            found = {}
            for g in (got or {}).get("words") or ():
                key = (g["word"], g["reading"])
                if key not in fronts or _front(g) == fronts[key]:
                    found[key] = g
            if got is None or got.get("absent") or not got.get("subtitle") or not any(k in found for k in keys):
                continue
            sources[str(item_id)] = {"video": video, "file": got.get("file"), "subtitle": got["subtitle"],
                                     "pairing": fit_check.version(steps.pairing(lang, other)),
                                     "title": steps.title(lang, other)}
            there.update({(item_id, key): g for key, g in found.items() if key in keys})
        except (Wait, Needs) as e:
            log.info("Connect: job %s: item %s gives no line now (%s): its words keep their own lines", job["id"],
                     item_id, getattr(e, "reason", None) or getattr(e, "say", None))
        except Exception:           # (another episode is only where a better line might be: never this job's error)
            log.warning("Connect: job %s: item %s couldn't be picked from: its words keep their own lines", job["id"],
                        item_id, exc_info=True)
    out = []
    for w in words:
        own = {k: v for k, v in w.items() if k != "from"}
        got = there.get((w.get("from"), (w["word"], w["reading"])))
        # (`listed` is the word's own: the other episode's pick was asked for it by name)
        out.append(own if got is None else dict(got, **{"from": w["from"], "own": own, "listed": own.get("listed")}))
    return out, sources


def not_i1(word):
    """CONNECT-IPLUS1: does a picked word's card hold another new word (`pick`'s `other_new`: counted over its line
    and the lines its card adds, against what you know at the pick)? A word with no count (a pick saved before it, a
    stand-in) is not judged."""
    try:
        return int(word.get("other_new") or 0) > 0
    except (TypeError, ValueError, AttributeError):
        return False


def _gate(words):
    """PRESTUDY-MINE -> (the words sent, those that wait): a word goes when its card is i+1 (`not_i1`) and every word
    of this pick it counts on (`leans`: learned from its own card first) goes too — one turned down in an earlier job,
    moved or waiting takes back the words that lean on it. (One Anki Miner turns down for the first time in this very
    batch doesn't: its answer comes with their cards.)"""
    go = [w for w in words if not not_i1(w)]
    while True:
        sent = {(w["word"], w["reading"]) for w in go}
        kept = [w for w in go if all(tuple(k) in sent for k in w.get("leans") or ())]
        if len(kept) == len(go):
            break
        go = kept
    ids = {id(w) for w in go}
    return go, [w for w in words if id(w) not in ids]


def _needs(word):
    """What a waiting word waits for, as its pick said it (`pick`'s `needs`, kept in its `left` entry for
    `level.relook`); {} for one whose pick didn't say (an older Surasura's): it gets the one look those get."""
    return {"needs": word["needs"]} if "needs" in word else {}


def _front(word):
    """The form a picked word's card is named by (its first name sent: `pick.card_front`), its word without one."""
    return (word.get("sent") or [word["word"]])[0]


def _own_lines(picked, which, unwatched=lambda w: False):
    """Kantan-SD 6: the words cut from another episode's line that `which(word)` names put back on their own lines
    (`own`, kept by `_borrow`), in place; an episode no word is cut from any more leaves `sources` -> their keys.
    SPOILER-FALLBACK: one whose own line is past what you've watched (`unwatched(word)`, `_unwatched_of`) never goes
    back: it leaves the words (the list itself: `_mine`'s next batch reads it) and waits (`left`, `LEFT_WAITS`: made
    once you've watched it, `level.unwait`) — its key returned too."""
    from app.connect.ledger import LEFT_NOT_I1, LEFT_WAITS
    words, back, kept = picked.get("words") or [], [], []
    for w in words:
        if w.get("from") is None or not w.get("own") or not which(w):
            kept.append(w)
            continue
        back.append((w["word"], w["reading"]))
        if unwatched(w):
            picked.setdefault("left", []).append({"word": w["word"], "reading": w["reading"], "why": LEFT_WAITS})
        elif not_i1(w["own"]):      # CONNECT-IPLUS1: its own line holds another new word: it waits, never goes back
            picked.setdefault("left", []).append({"word": w["word"], "reading": w["reading"], "why": LEFT_NOT_I1,
                                                  **_needs(w["own"])})
        else:
            kept.append(w["own"])
    words[:] = kept
    used = {str(w["from"]) for w in words if w.get("from") is not None}
    sources = {item: src for item, src in (picked.get("sources") or {}).items() if item in used}
    picked.pop("sources", None)
    if sources:
        picked["sources"] = sources
    return back


def _fit_sources(steps, lang, job, picked):
    """Kantan-SD 6: each other episode a word's line is cut from (`picked["sources"]`) checked as its own job's
    would be (`Steps.fit`): timed, its shift is kept (`offset`); anything else — not timed, no answer this time, a
    question, a wait, a pairing changed since the pick — and its words go back to their own lines (`_own_lines`).
    Another episode's timing is never this job's wait or *Needs you*."""
    for item_id, src in list((picked.get("sources") or {}).items()):
        other = dict(job, item_id=int(item_id))
        try:
            pairing = steps.pairing(lang, other)
            verdict, who, why, offset = steps.fit(lang, other, pairing, src.get("video"), src.get("file"))
            timed = (verdict == fit_check.TIMED and who != SPEECH_NEED
                     and fit_check.version(pairing) == src.get("pairing"))
        except (Wait, Needs) as e:
            timed, why = False, getattr(e, "reason", None) or getattr(e, "say", None)
        except Exception as e:      # (as `_borrow`: never this job's error)
            log.warning("Connect: job %s: item %s couldn't be checked", job["id"], item_id, exc_info=True)
            timed, why = False, type(e).__name__
        if timed:
            src["offset"] = offset
            continue
        log.info("Connect: job %s: item %s isn't timed (%s): its words keep their own lines", job["id"], item_id, why)
        _own_lines(picked, lambda w, item=int(item_id): w["from"] == item, _unwatched_of(steps, lang, job, picked))


def _unwatched_of(steps, lang, job, picked):
    """SPOILER-FALLBACK -> word -> is its own line (the mined episode's) past what you've watched? `_best` said so at the
    pick (`UNWATCHED`); a pick saved before it said so (an older Surasura's, resumed) asks *Spoilers* again, once, as
    `_best` does. Never for an ask (*Mine this*, *Mine now*: that episode's own lines, the learner's press)."""
    if job.get("asked_at") or job.get("kind") == ASKED:
        return lambda w: False
    now = []

    def unwatched(w):
        if w["own"].get(UNWATCHED):
            return True
        if not now:
            settings = getattr(steps, "_settings", None)    # (a stand-in steps without settings: Allowed's)
            now.append(settings is not None and _spoiled(settings(lang), lang, picked.get("file")))
        return now[0]
    return unwatched


# SPOILER-FALLBACK s6: the *Spoilers* mode a pick was made for (`_pick`; saved only when it isn't Allowed, so a pick
# saved without one — Allowed's, or an older Surasura's — reads as Allowed)
SPOILERS = "spoilers"
_ALLOWED = "allowed"            # (`sentences.ALLOWED`, without importing it at every pick)


def _spoilers_now(steps, lang):
    """*Spoilers* as it is now (`sentences.spoilers_of`); a stand-in `steps` without settings: Allowed's."""
    settings = getattr(steps, "_settings", None)
    if settings is None:
        return _ALLOWED
    from app.connect import sentences
    return sentences.spoilers_of(settings(lang))


def _spoilers_moved(steps, lang, job, picked):
    """SPOILER-FALLBACK s6: was the job's saved pick made under another *Spoilers* mode than today's (switched since,
    or saved by a Surasura that never said: Allowed's)? Then its lines may be ones *Spoilers* no longer allows (or
    keeps from it): it is picked again (`Repick`, E17's path) — its made cards kept, never sent again. Never an ask
    (the learner's press: that episode's own lines) nor a book (its pick never reads *Spoilers*)."""
    if job.get("asked_at") or job.get("kind") == ASKED or picked.get("reading"):
        return False
    return picked.get(SPOILERS, _ALLOWED) != _spoilers_now(steps, lang)


# The outcomes that are the line's (or its file's), not the word's: Anki Miner didn't find the word on that line, or
# couldn't cut its picture or clip there — on its own line the word may still get its card
BACK_HOME = ("not_found", "media_failed")


def _back_home(picked, outcomes, unwatched=lambda w: False):
    """Kantan-SD 6 (PROVISIONAL): a word cut from another episode's line that got no card there for a reason of that
    line or its file — `BACK_HOME`, or the episode's video or subtitle couldn't be read (`run_error`: its run never
    began; never CANCELLED: a Stop or a review (OPEN 40) says nothing about the line, its words wait there) — goes back to its own line (`_own_lines`), its outcome `not_attempted`: the job's next batch makes what
    Nearest would have, and only what fails there too is named *Not made from this episode*. As they are: a word
    merged into another's card (`filter`), a duplicate, no definition, Anki's own refusal, a word in doubt — its own
    line would answer the same, or its card may be there -> the keys put back. SPOILER-FALLBACK: one whose own line
    is past what you've watched (`unwatched`, `_own_lines`) waits instead — its outcome `not_attempted` too, so it is
    never kept as turned down for the episode (`Ledger.declined`) and is made once you've watched it."""
    lost = {(o["word"], o["reading"]) for o in outcomes
            if (o["outcome"] in BACK_HOME and not o.get("filter"))
            or (o["outcome"] == "not_attempted" and o.get("run_error") and o["run_error"] != "CANCELLED")}
    back = set(_own_lines(picked, lambda w: (w["word"], w["reading"]) in lost, unwatched)) if lost else set()
    for o in outcomes:
        if (o["word"], o["reading"]) in back:
            o["outcome"], o["note_id"] = "not_attempted", None
    return back


# The pick's reasons that are no "not made": the word has its card (Kantan-MA)
CARDED_REASONS = ("has-card", "in-backlog")


def _spoiled(settings, lang, here):
    """Is the mined episode `here` past what *Spoilers* lets a line come from (`connect.sentences.spoiler_files`)?
    False at Allowed; a failure to tell: True (never a spoiler — its words wait or take a safe line)."""
    from app.connect import sentences
    mode = sentences.spoilers_of(settings)
    if mode == sentences.ALLOWED or not here:
        return False
    try:
        allowed = sentences.spoiler_files(lang, sentences.ai_voice(settings, lang), mode)
    except Exception:
        log.info("Connect: the spoiler-safe files weren't read (%s)", lang, exc_info=True)
        return True
    return os.path.normcase(os.path.abspath(here)) not in allowed


def _left_out(got, declined, outcomes, skipped, elsewhere=()):
    """Kantan-MA (*Mine again* made no card and said nothing): the words of the pick that get no card from it, each
    with why, in plain words — the pick's own reason (`pick.REASONS`: a name, a grammar word, only sung, only near a
    cut), or Anki Miner's earlier answer for it (`ledger.LEFT_WHY`: not found, no definition, skipped …). A word with
    a card already is no such word; a word Best cuts from another episode's line (`_best`'s moved) says so
    (`ledger.LEFT_ELSEWHERE`, Kantan-SD). -> [{"word", "reading", "why"}]"""
    from app.connect.ledger import LEFT_ELSEWHERE, LEFT_OTHER, LEFT_WAITS, LEFT_WHY
    out = []
    for w in got.get("words") or ():
        key = (w.get("word"), w.get("reading"))
        if key in declined:
            outcome = outcomes.get(key) or ("skipped" if key in skipped else "no_definition")
            out.append({"word": key[0], "reading": key[1], "why": LEFT_WHY.get(outcome, LEFT_OTHER)})
    for w in got.get("not_offered") or ():
        if isinstance(w, dict) and w.get("reason") not in CARDED_REASONS and w.get("why"):
            out.append({"word": w.get("word"), "reading": w.get("reading"), "why": w["why"], **_needs(w)})
    out.extend({"word": w["word"], "reading": w["reading"],
                "why": w.get("why") or (LEFT_WAITS if w.get("waits") else LEFT_ELSEWHERE),
                **_needs(w)} for w in elsewhere)
    return out


def _taken_by_none(ledger, lang, left, words):
    """TAKEN-WORDS: a word of `left` kept from its lines for another word's card (`line-taken`) where no card holds one
    of them — none of `words`, the cards this job makes, and none made before: the other word waits itself, its line
    holding more new words than one. So this one says what is true of it, that each of its lines holds another new word
    (PROVISIONAL). What it waits for stands: `level.relook` looks at it again. -> `left`"""
    from app.connect.ledger import LEFT_LINE_TAKEN, LEFT_NOT_I1
    taken = [w for w in left if w.get("why") == LEFT_LINE_TAKEN and w.get("needs")]
    if taken:
        from app.connect import sentences
        held = {sentences.norm_line(w.get("line_text") or "") for w in words} | ledger.used_lines(lang)
        for w in taken:
            if not any(line in held for line in w["needs"] if isinstance(line, str)):
                w["why"] = LEFT_NOT_I1
    return left


def _online(steps, lang, job):
    """Michi-YT: the online title a job's episode is (`Steps.online`: {"site", "url", "names"}), or None — a stand-in
    Steps without the look is never one."""
    look = getattr(steps, "online", None)
    return look(lang, job) if look is not None else None


DOWNLOADING = "downloading"     # the job's saved progress step while its video comes down (`status._progress`)
TRANSCRIBING = "transcribing"   # Michi-YT2: … and while Anki Miner makes its subtitle from the audio after it


def _download(steps, ledger, lang, job, web):
    """Michi-YT: an online title's video and its captions for the job (`Steps.download`, Anki Miner's `fetch`) ->
    (video, subtitle), or None when there's no Anki Miner. On mains power only, as any mining (an ask on battery is
    its yes, M-3 A): the wait before any download. Its percent saved as it goes (`DOWNLOADING`, every PROGRESS_STEP);
    the language's download trouble fixed once a video came down. Raises Wait / Needs / `stopping.Stopped`."""
    wait = _blocked(steps, lang, None, asked=bool(job.get("asked_at")))
    if wait is not None:
        raise wait
    jid, shown = job["id"], [None]

    def progress(percent, step=None):
        step = TRANSCRIBING if step is not None else DOWNLOADING
        if (step, percent // PROGRESS_STEP) == shown[0]:
            return
        shown[0] = (step, percent // PROGRESS_STEP)
        try:
            ledger.set_state(jid, "picking", progress={"step": step, "percent": int(percent)})
        except Exception:
            log.warning("Connect couldn't save the download's progress", exc_info=True)
    progress(0)
    got = steps.download(lang, job, web, progress)
    ledger.set_state(jid, "picking", progress=None)
    from app.connect import online
    # Michi-YT2: the source this fetch asked for (`Steps.fetched_with`; none for a video kept from before)
    used = (getattr(steps, "fetched_with", None) or {}).pop(str(jid), None)
    web["fetched_with"] = used                      # (Michi-YT3: a heard title's cards are tagged from-audio)
    if used == online.CAPTIONS and online.subtitle_source(web) == online.TRANSCRIBE:
        # machine captions taken, Anki Miner having no speech model: said once (standing), never a wait
        if ledger.need(lang, online.CAPTIONS_KEPT_KIND, online.CAPTIONS_KEPT, standing=True):
            log.info("Connect: a video's machine captions used (%s): Anki Miner has no speech model", lang)
    if got is not None:
        kinds = (online.KIND,) + ((online.CAPTIONS_KEPT_KIND,) if used in (online.TRANSCRIBE, online.NOT_LARGE,
                                                                           online.HEARD_TEXT) else ())
        _fixed(ledger, lang, kinds=kinds)   # (made from its audio, or captions kept with a model there: the
        # note's cause, no speech model, gone)
    return got


def _looks_again(ledger, job, parked):
    """Michi-YT (review M1): is the job waiting on something this run looks at again (Anki Miner's window open, you
    reviewing, another writer: a 2-minute look)? Then its downloaded video stays for that look — a wait never fetches
    the whole video again each look; the run's end sweeps it. A job ended, stopped, or parked for the next start: no."""
    try:
        now = ledger.job_by_id(job["id"]) or {}
    except Exception:
        return False
    return now.get("state") == "waiting" and job["id"] not in parked and now.get("reason") != STOPPED_BY_YOU


def _waits_with_video(steps, ledger, job, parked):
    """ONLINE-LINE: `_looks_again`, for a job whose own video came down in this run: one that waits before any download
    (the cap, a hold) needs none of its title's kept."""
    fetched = getattr(steps, "_fetched", None)
    return (fetched is None or str(job["id"]) in fetched) and _looks_again(ledger, job, parked)


def _wanted_online(steps, ledger, job, parked=(), tried=(), only_asked=False):
    """ONLINE-LINE: does something else of the same title need its video in this run — a line of it pressed and not a job
    yet, or another open job of the item (its own beside a press's, PRESS-POWER) this pass still comes to, or that waits
    with it? One parked, stopped, held on battery or `tried` and waiting without it lets it go: it downloads it again."""
    from app.connect import swap
    try:
        lang, item = job["language"], job["item_id"]
        for j in _open_jobs(ledger, lang, parked):
            if j["item_id"] == item and j["id"] != job["id"] and (
                    _waits_with_video(steps, ledger, j, parked) if j["id"] in tried else
                    not only_asked or j.get("asked_at")):
                return True
        swap.ensure(ledger)
        return any((swap._parse_line_id(r["line_id"]) or (None,))[0] == item for r in swap._rows(
            ledger, "language = ? AND state = ?", (lang, swap.ASKED)))
    except Exception:
        log.info("Connect couldn't look for a title's other jobs: its video goes", exc_info=True)
        return False


def _drop_online(steps, job, ledger=None, parked=(), tried=(), only_asked=False):
    """Michi-YT: the job's downloaded video gone (none: nothing done) — never a reason for the job to fail. Kept while
    another job of the title needs it in this run (`_wanted_online`: one fetch a title)."""
    if ledger is not None and getattr(steps, "_fetched_item", None) and _wanted_online(
            steps, ledger, job, parked, tried, only_asked):
        return
    drop = getattr(steps, "drop_online", None)
    if drop is not None:
        try:
            drop(job)
        except Exception:
            log.exception("Connect couldn't remove job %s's downloaded video", job.get("id"))


def _online_pass_over(steps, ledger, lang, parked):
    """ONLINE-LINE: a language's pass ended: a video kept for a job it never came to (battery, a Generate first) goes;
    one a job waits with stays for the next look (`_looks_again`)."""
    for (language, item), (_got, _source, first) in list((getattr(steps, "_fetched_item", None) or {}).items()):
        try:                                # vet: ok — a title a turn, the one or two whose video is still here
            if language == lang and not any(j["item_id"] == item and _waits_with_video(steps, ledger, j, parked)
                                            for j in ledger.open_jobs(lang)):
                _drop_online(steps, {"id": first, "item_id": item, "language": lang})
        except sqlite3.Error:
            log.info("Connect couldn't look for a title's jobs: its video goes at the run's end", exc_info=True)


def _drop_browser(steps, job):
    """Netflix / Disney+: Ukai's clips for the job gone once its cards are made — never a reason for it to fail."""
    drop = getattr(steps, "drop_browser", None)
    if drop is not None:
        try:
            drop(job)
        except Exception:
            log.exception("Connect couldn't remove job %s's recorded clips", job.get("id"))


def _sweep_online(steps):
    sweep = getattr(steps, "sweep_online", None)
    if sweep is not None:
        try:
            sweep()
        except Exception:
            log.exception("Connect couldn't look for downloaded videos left from before")


def _audio(steps, lang, job):
    """Z-16: the audio file an episode with no video is cut from while Anki Miner mines audio (`steps.audio`, A1) ->
    (its path or None, an audio item's own wait line or None). With no path, an audio item waits with its line
    (`NO_AUDIO`, `SEVERAL_FILES`, `NO_TEXT`), parked as *No video* is (looked at again at the next start, never every
    look: review AB-1), never *No video*; any other item's *No video* follows as before."""
    audio, mines = getattr(steps, "audio", None), getattr(steps, "mines", None)
    if audio is None or mines is None or not mines(lang, "audio"):
        return None, None
    return audio(lang, job)


def _reading_source(steps, lang, job):
    """Z-9: (the file Anki Miner reads, the EPUB or None) for a job whose item is a book or a text while Anki Miner
    reads them (`steps.mines`; the item by `library.waits_for`, the rows' one rule: `steps.reading`), else None — a
    video's job, exactly as before."""
    reading, mines = getattr(steps, "reading", None), getattr(steps, "mines", None)
    if reading is None or mines is None or not mines(lang, "books"):
        return None
    return reading(lang, job)


def _part_read(steps, lang, job, picked):
    """Michi-BK (report #BS0A1K): `picked` for one Anki Miner call — a book's part reads its own copy of the book
    (`steps.part_book`, made again right before each call: every part of a book shares the copy's one place), else
    `picked` as it is (a video, a text, a copy that couldn't be made: the whole EPUB, as before). The ledger keeps
    naming the EPUB."""
    make = getattr(steps, "part_book", None)
    if make is None or not picked.get("book") or picked.get("reading") != picked["book"]:
        return picked
    named = make(lang, job, picked["book"])
    return dict(picked, reading=named) if named else picked


class _Finished(Exception):
    """The job ended here in a finished state other than done (its state already saved)."""

    def __init__(self, state):
        super().__init__(state)
        self.state = state


# LF56-1 (Sonic 2026-10-23: "One thing about the 4%, unsure"): a timing check with no answer (tsubasa timed out or
# couldn't start) is tried at this many looks running, then named in *Needs you* as not timed (*Mine anyway*)
FIT_TRIES = 3
FIT_TRY = "fit_try:"            # ledger meta: `fit_try:<job id>` -> the looks running tsubasa gave no answer
MINE_ANYWAY_HINT = "Mine anyway to cut its lines where the subtitle puts them."


def _fit_tries(ledger, jid, failed):
    """The job's timing checks with no answer running: one more when `failed` (-> the count), else forgotten (0)."""
    key = f"{FIT_TRY}{int(jid)}"
    row = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    if not failed:
        if row is not None:                     # only a count to forget is written (S19)
            with ledger.transaction():
                ledger.conn.execute("DELETE FROM meta WHERE key = ?", (key,))
        return 0
    with ledger.transaction():
        try:
            tries = int(row[0]) + 1 if row else 1
        except (TypeError, ValueError):
            tries = 1
        ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, str(tries)))
        return tries


RETIMED = "retimed:"            # ledger meta: `retimed:<job id>` -> when its library copy was given to tsubasa to re-time
RETIMED_FOLDER = "retimed"      # in a job's run folder: tsubasa's re-timed copy, until it takes the copy's place
RETIME_PART = ".retimed.part"   # beside the copy: its re-timed bytes, flushed, until `os.replace` (never S5's `.part`)
UNSURE_FILE = "undetermined.json"   # in a job's run folder: tsubasa's undetermined spans of its re-timed copy (Tsu-U)


def _retime(steps, ledger, lang, job, video, copy):
    """Michi-NT2 (based on Mattias's #364): the library copy `copy` re-timed by tsubasa in its own place (`Steps.retime`)
    -> True. Once a job (`RETIMED`, marked before tsubasa is asked: a Connect killed meanwhile never asks again and
    again) — given back when tsubasa gave no answer this time, the copy changed meanwhile, or at your *Stop*;
    *Check again* lets it be asked once more. A stand-in Steps without it, no video, or a failure: False, the
    copy as it was, the job named not timed. Your *Stop* ends it as the check does."""
    do = getattr(steps, "retime", None)
    if do is None or not video or not copy:
        return False
    key = f"{RETIMED}{int(job['id'])}"
    if ledger.conn.execute("SELECT 1 FROM meta WHERE key = ?", (key,)).fetchone() is not None:
        return False
    with ledger.transaction():
        ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)", (key, _now()))
    try:
        done = do(lang, job, video, copy)
    except stopping.Stopped:
        _unmark(ledger, key)                # your *Stop*: asked again when the job goes on
        raise
    except Exception:                       # a re-time that fails is no reason for the job to fail: not timed, named
        log.warning("Connect couldn't have tsubasa re-time job %s's subtitle", job.get("id"), exc_info=True)
        return False
    if done is None:                        # no answer this time, or its copy changed meanwhile: asked at the next check
        _unmark(ledger, key)
    if done:
        log.info("Connect: job %s: tsubasa re-timed its library copy, every part its own shift: %s", job["id"], copy)
    return bool(done)


def _unmark(ledger, key):
    with ledger.transaction():
        ledger.conn.execute("DELETE FROM meta WHERE key = ?", (key,))


def _stamp(path):
    """[path, size, modified time] of a file as it is now, or None (no path, or it can't be read)."""
    try:
        st = os.stat(path)
    except (OSError, TypeError, ValueError):
        return None
    return [path, st.st_size, st.st_mtime_ns]


def _copy_changed(ledger, parked):
    """Michi-NT (Mattias #XP44T6): a job parked as not timed whose library copy changed since it was checked (you
    re-timed it, or its original changed and the library copied it again) goes again in this run — never only at the
    next start. One stat of a local file a parked job, each look; nothing written."""
    for job_id in list(parked):
        checked = (ledger.picked(job_id) or {}).get("checked")
        if not isinstance(checked, list) or len(checked) != 3:
            continue
        now = _stamp(checked[0])
        if now is not None and now != checked:      # (a copy gone is the next start's: never let go each look)
            del parked[job_id]


def _retimed(steps, lang, job, picked):
    """The same subtitle re-timed beside the job's video (`Steps.retimed`), or None — a stand-in Steps without the
    look never has one."""
    look = getattr(steps, "retimed", None)
    video, copy = picked.get("video"), picked.get("file")
    if look is None or not video or not copy:
        return None
    try:
        return look(lang, job, video, copy)
    except Exception:                       # a look that fails is no subtitle beside it: the copy's verdict stands
        log.warning("Connect couldn't look beside job %s's video for its subtitle", job.get("id"), exc_info=True)
        return None


def retimed_beside(video, copy, language):
    """Michi-NT (Mattias #XP44T6): a subtitle beside `video`, named after it (`<video's name>.ja.srt`: where tsubasa
    writes a subtitle it re-timed to that video, as a player looks for it), with no language mark or the library's,
    that holds the very lines of the library's `copy` (the same subtitle, re-timed — never another release) in other
    bytes -> its path (the newest of several), else None. One listing of the video's folder and a read of each such
    file; asked only once the copy was found not timed. Never an audio file's."""
    from app import cues
    from app.connect.anki_miner import is_audio
    from app.episode_names import identity, video_stems
    if is_audio(video):
        return None
    folder, name = os.path.split(video)
    stem = os.path.splitext(name)[0].lower()
    try:
        names = os.listdir(folder or ".")
    except OSError:
        return None
    found = []
    for n in names:
        path = os.path.join(folder, n)
        if not n.lower().endswith(cues.SUBTITLES) or stem not in {s.lower() for s in video_stems(n)}:
            continue
        langs = identity(n).languages
        if (langs and language not in langs) or os.path.normcase(os.path.abspath(path)) == \
                os.path.normcase(os.path.abspath(copy)):
            continue
        stamp = _stamp(path)
        if stamp is not None and _on_disk(path):     # never a cloud placeholder: its read would download it (RD-S1)
            found.append((stamp[2], path))
    for _at, path in sorted(found, reverse=True):
        if same_subtitle(copy, path, language):
            return path
    return None


def same_subtitle(copy, other, language, dropped=0):
    """Is `other` the subtitle `copy` is, re-timed — the very lines (`cues.read`'s texts, in order: CRLF or LF, a BOM
    or none read alike) in other bytes, less exactly the `dropped` cues tsubasa says it left out (in a stretch its
    video doesn't hold: Michi-NT2's re-time)? No line, or a file that can't be read: no."""
    from app import cues
    try:
        with open(copy, "rb") as f, open(other, "rb") as g:
            if f.read() == g.read():
                return False
        lines = [c.text for c in cues.read(copy, language)]
        kept = [c.text for c in cues.read(other, language)]
    except (OSError, UnicodeDecodeError, ValueError):
        return False
    if not lines or not kept or len(lines) - len(kept) != dropped:
        return False
    rest = iter(lines)                      # `kept` in `lines`' order, nothing new (a subsequence)
    return all(any(line == text for line in rest) for text in kept)


def _fit(steps, ledger, lang, job):
    jid = job["id"]
    picked = ledger.picked(jid) or {}
    ledger.set_state(jid, "fit-check", progress=None)      # Tsu-W: never an earlier check's *Listening…*
    pairing = steps.pairing(lang, job)
    if fit_check.version(pairing) != picked.get("pairing"):
        raise Repick()                      # E17: hato re-timed it, or a new subtitle
    if _spoilers_moved(steps, lang, job, picked):
        raise Repick()                      # SPOILER-FALLBACK s6: picked under another *Spoilers* than today's
    if picked.get("reading"):
        picked["offset"] = 0.0              # Z-9: a book's sentences have no times: nothing to check
        ledger.set_state(jid, "mining", picked=picked)
        return
    if picked.get("online"):
        # Michi-YT: an online title's video and its captions came down together (Anki Miner's `fetch`), timed to that
        # video by YouTube — mined at their own times (as fit_check releases Surasura's own `youtube` records); a
        # video gone since (a later run: it was dropped) is fetched again by a new pick
        if not _on_disk(picked.get("video") or ""):
            raise Repick()
        picked["offset"] = 0.0
        _fit_sources(steps, lang, job, picked)
        ledger.set_state(jid, "mining", picked=picked)
        return
    if picked.get("forced"):
        # *Mine anyway* (G1.3-6, E16; P4.1 row 4.1.9): you chose to mine it not timed — tsubasa isn't asked, and the
        # lines are cut where the subtitle puts them (no shift)
        log.info("Connect: job %s mined anyway: not timed", jid)
        picked["offset"] = 0.0
        _fit_sources(steps, lang, job, picked)
        ledger.set_state(jid, "mining", picked=picked)
        return

    def listening():                    # Tsu-W: a raw video's speech heard by tsubasa — minutes: the row says so
        try:
            # RR-FIX (B): with when it began, so the row counts its minutes (`feed.listening_words`)
            ledger.set_state(jid, "fit-check", progress={"step": fit_check.LISTENING, "at": round(time.time())})
        except Exception:
            log.warning("Connect couldn't save that it's listening to an episode", exc_info=True)
    steps.on_listening = listening      # read by `Steps.fit` for this job's check only
    try:
        verdict, who, why, offset = steps.fit(lang, job, pairing, picked.get("video"), picked.get("file"))
    finally:
        steps.on_listening = None
    if who == SPEECH_NEED:                  # AB-Q5: the spot-check needs the speech model — its one question
        ledger.need(lang, SPEECH_NEED, why, standing=True)
        raise Wait(why, look=False)
    if verdict == fit_check.TIMED and who == "you":
        log.info("Connect: job %s mined at its subtitle's own times: you trust your subtitles' timing", jid)
    tries = _fit_tries(ledger, jid, verdict == fit_check.RETRY)
    if verdict == fit_check.RETRY:
        # tsubasa couldn't answer this time: asked again at the next look — FIT_TRIES looks running at most (LF56-1:
        # a check that times out on this PC every time held the episode at the hourglass for ever)
        if tries < FIT_TRIES:
            raise Wait(f"{why} (try {tries} of {FIT_TRIES})")
        if picked.pop("beside", None):      # Michi-NT: the next pick (and a *Mine anyway*) is the copy's again
            ledger.set_state(jid, "fit-check", picked=picked)
        title = steps.title(lang, job)
        gave_up = f"{why.split(';')[0]}, {FIT_TRIES} looks running, so Surasura stopped trying. {MINE_ANYWAY_HINT}"
        raise Needs("not-timed", f"{title}: {gave_up}" if title else gave_up)
    if verdict != fit_check.TIMED:
        was = picked.pop("beside", None)
        part_way = who == "tsubasa" and fit_check.part_way(why)     # this check's: the copy's, unless `was`
        if was:
            # Michi-NT: the subtitle beside its video wasn't timed either — the next check starts from the copy again
            log.info("Connect: job %s: the subtitle beside its video isn't timed either: %s", jid, was)
            part_way = picked.pop("part_way", False)                # the copy's own verdict, kept at the switch
        elif who == "tsubasa" and verdict == fit_check.NOT_TIMED:
            # Michi-NT (Mattias #XP44T6): the library's copy isn't timed — the same subtitle re-timed beside its video
            # (tsubasa's own output, named after the video) is checked in its place: timed, its cards are cut from it
            other = _retimed(steps, lang, job, picked)
            if other:
                log.info("Connect: job %s: its subtitle re-timed beside its video is checked: %s", jid, other)
                picked["beside"], picked["copy"], picked["part_way"] = other, picked.get("file"), part_way
                ledger.set_state(jid, "fit-check", picked=picked)
                raise _Again()
        copy = picked.get("copy") if was else picked.get("file")
        if part_way and _retime(steps, ledger, lang, job, picked.get("video"), copy):
            # Michi-NT2 (based on Mattias's #364): its timing changes part-way — tsubasa re-timed the library's copy
            # itself, every segment its own shift: picked again from it and checked again (a copy that still changes
            # part-way is named, never re-timed twice a job)
            ledger.set_state(jid, "fit-check", picked=picked)
            raise _Again()
        # the library's copy as checked (never one beside a video: a share is never looked at each look) — a change
        # to it lets the job go again in this run (`_copy_changed`)
        picked["checked"] = _stamp(picked.get("copy") if was else picked.get("file"))
        ledger.set_state(jid, "fit-check", picked=picked)
        title = steps.title(lang, job)
        raise Needs("not-timed", f"{title}: {why}" if title else why)
    picked["offset"] = offset               # the shift Anki Miner cuts the lines by (intent keeper P2.4-A #1)
    _fit_sources(steps, lang, job, picked)
    ledger.set_state(jid, "mining", picked=picked)


def _mine(steps, ledger, lang, job, record=True):
    """The mine step: the words not settled yet, in one batch (tried again after a batch in doubt; a second crash
    ends it), then the mining's one store write — every batch's made words and the receipt together (`record`: False
    for a job of a store set up again since). Raises Wait, Needs, Repick, and _Finished when the job ends here
    (skipped, failed)."""
    jid = job["id"]
    picked = ledger.picked(jid) or {}
    from app.connect import online
    if picked.get("online") in online.BROWSER_SITES:
        picked = _browser_clips(steps, ledger, lang, job, picked, record)    # waits until Ukai recorded them
    words = picked.get("words") or []
    by_key = {(w["word"], w["reading"]): w for w in words}
    ran = False                     # a batch ran in this call: the next one waits for an update staged meanwhile
    for _ in range(3):              # a batch in doubt is tried once more; a second failure ends it
        _drop_short(steps, ledger, lang, jid)   # MEDIA-EXPECTED: a delete a review or a busy Anki put off, first
        batches = _read_back(steps, ledger, lang, job, picked, doubt=not ran)
        todo = [w for w in words if _outcome(ledger, jid, w) in UNSETTLED]
        todo = _carded_since_pick(steps, ledger, lang, job, todo)     # SWAP-KEEP dup-b: never a second card
        todo = _chosen_since_pick(ledger, lang, job, picked, todo)    # ASK-MOVE-2: never another line than the one chosen
        if not todo:
            break
        if picked.get("online") and not _on_disk(picked.get("video") or ""):
            raise Repick()                  # Michi-YT: resumed in a later run, its video dropped: fetched again —
            #                                 only while a word is left to send (a batch in doubt read back first)
        doubt = any(_outcome(ledger, jid, w) == "uncertain" for w in todo)
        if doubt and _failures(ledger, jid) >= 2:
            _fail_mining(steps, ledger, lang, job, record)
        if fit_check.version(steps.pairing(lang, job)) != picked.get("pairing"):
            raise Repick()                  # E17 before every batch (intent keeper #7): hato re-timed it meanwhile
        if _spoilers_moved(steps, lang, job, picked):
            raise Repick()                  # SPOILER-FALLBACK s6: *Spoilers* changed since the pick (a resumed job)
        if picked.get("beside") and _stamp(picked["beside"]) != picked.get("beside_at"):
            raise Repick()                  # Michi-NT: the subtitle beside its video changed or went since its check
        if any(fit_check.version(steps.pairing(lang, dict(job, item_id=int(item)))) != src.get("pairing")
               for item, src in (picked.get("sources") or {}).items()):
            raise Repick()                  # Kantan-SD 6: E17 for each other episode a line is cut from
        wait = _blocked(steps, lang, "mining", asked=bool(job.get("asked_at")))
        if wait is not None:
            raise wait
        if not _started(ledger, jid):       # P2.4 Part B: the cap before a job's first batch, never mid-episode
            wait = _at_cap(steps, ledger, lang, todo, asked=bool(job.get("asked_at")), job=job)
            if wait is not None:
                raise wait
        _stop_here(steps, ledger, lang, job, "mining", record)     # #47: between two batches too
        if ran and steps.update_staged():
            # between two Anki Miner batches (K99): stopped here, every outcome saved; the next run resumes at mining
            # and sends only the words still unsettled
            raise Wait(STOPPED_FOR_UPDATE, look=False, resume="mining")
        had = ledger.job_by_id(jid).get("attempt") or 0
        refused = bool(batches) and batches[-1]["state"] == "refused" and batches[-1]["attempt"] == had
        attempt = had if refused else had + 1      # a call Anki Miner refused never ran: its number reused (#20)
        in_doubt = any(b["state"] == "uncertain" for b in batches)
        ledger.set_state(jid, "mining", progress=None)      # a new batch: no progress yet (laptop round 5 #23)
        ledger.start_batch(jid, attempt, steps.run_dir(job))
        if _swap_undone(ledger, job):
            ledger.end_batch(jid, attempt, "refused")       # (nothing sent: the job is let go as a moved one)
            _swap_moved(ledger, job)
            raise _Finished("dropped")
        ran = True
        steps.on_progress = _Progress(ledger, jid)
        steps.should_stop = stopping.pressed    # #47: Anki Miner's batch cancelled at a press (the job's one check)
        began = _clock()
        try:
            got = _mine_batch(steps, ledger, lang, job, picked, todo, attempt)
            _beside_suspended(steps, ledger, lang, job, picked, todo, attempt, got)
            # Haya-LD: each batch's length in the log (a startup's timeline had Connect's start and nothing after)
            log.info("Connect: job %s batch %s: %d words in %.1f s, %d made", jid, attempt, len(todo),
                     _clock() - began, sum(o.get("outcome") == "made" for o in got.get("outcomes") or ()))
        except Wait as w:
            ledger.end_batch(jid, attempt, "refused")
            raise Wait(w.reason, w.look, "mining") from None
        except (Repick, Needs, stopping.Stopped):
            # #56: a look-up ended at your press is refused too: the batch never ran, never a failure
            ledger.end_batch(jid, attempt, "refused")
            raise
        except Skip as s:
            ledger.end_batch(jid, attempt, "refused")
            _record_made(steps, ledger, lang, job, record)
            _name_media_at_end(steps, ledger, lang, job)
            ledger.set_state(jid, "skipped", reason=s.why, skipped=_skipped(ledger, jid, "mining", s.why))
            raise _Finished("skipped") from None
        finally:
            steps.on_progress = steps.should_stop = None
        _through(ledger, lang, "mining")    # Anki Miner took the batch: its setup, the deck and note type are there
        stopped = bool(got.get("stopped"))
        paused = bool(got.get("paused")) and not stopped    # OPEN 40: a review ended the batch: it waits, never stops
        if got.get("tag_pending"):          # the names' tag Anki didn't take: added before filling (adversary #7)
            pending = sorted(set(_pending(ledger, jid)) | set(got["tag_pending"]))
            ledger.set_state(jid, "mining", tag_pending=json.dumps(pending))
        if _back_home(picked, got["outcomes"], _unwatched_of(steps, lang, job, picked)):
            # Kantan-SD 6: a word another episode's line gave no card goes on its own line in the next batch — before
            # the read-back, so a Stop or Anki gone before it never leaves the other line's answer settled
            ledger.set_state(jid, "mining", picked=picked)
            by_key = {(w["word"], w["reading"]): w for w in words}
            todo = [w for w in todo if (w["word"], w["reading"]) in by_key]     # (SPOILER-FALLBACK: a word that
            #                                                                     waits is no word of this batch now)
        try:
            if stopped or paused or got.get("doubt") or any(o["outcome"] == "uncertain" for o in got["outcomes"]):
                # #47: a batch you stopped is read back by the job's tag like one in doubt: every card that reached
                # Anki recorded, none sent twice
                # a word Anki Miner doesn't account for may be in Anki: found by the job's tag first, never sent twice
                found = steps.by_tag(lang, job, picked, [w for w in todo if _row(got, w) in UNSETTLED])
                got["outcomes"] = _merge(got["outcomes"], found)
            elif in_doubt:
                # tried again after a batch in doubt: a word it calls a duplicate may be this job's own card (#4)
                dup = [w for w in todo if _row(got, w) == "duplicate"]
                if dup:
                    got["outcomes"] = _merge(got["outcomes"], steps.by_tag(lang, job, picked, dup), ("duplicate",))
        except Wait as w:
            # Anki went away before the tag check: Anki Miner's own outcomes kept, the rest in doubt (adversary #16)
            ledger.end_batch(jid, attempt, "uncertain", _enriched(got["outcomes"], by_key), anki_miner=got.get("app"),
                             deck=got.get("deck"))
            if got.get("anki_said"):        # Mattias #5 (review r2 B1): Anki's refusal kept, as below
                _keep_alone(ledger, jid, got["anki_said"], got.get("refused"))
            if got.get("doubt") and not stopped and not paused and got.get("then") is None:
                _count_failure(ledger, jid)     # (never for a word-at-a-time batch a wait cut short, nor a review)
            raise Wait(w.reason, w.look, "mining") from None
        failed = _short_of_media(steps, ledger, lang, job, picked, got["outcomes"])     # MEDIA-EXPECTED
        state = "uncertain" if any(o["outcome"] == "uncertain" for o in got["outcomes"]) else "done"
        # Kyou-SH4: the deck the batch made its cards in is each card's home (`homes`: Tidy keeps one you moved)
        ledger.end_batch(jid, attempt, state, _enriched(got["outcomes"], by_key), anki_miner=got.get("app"),
                         deck=got.get("deck"))
        if got.get("anki_said") and state == "uncertain":    # Mattias #5: Anki refused a card: next, a word at a time
            _keep_alone(ledger, jid, got["anki_said"], got.get("refused"))
        if failed:
            _no_media_need(steps, ledger, lang, job)
        then = got.get("then")              # a word-at-a-time batch a wait cut short: its words not all sent
        if then is None and paused and any(_row(got, w) in UNSETTLED for w in todo):
            then = Wait(REVIEWING, resume="mining")     # OPEN 40: its cards recorded; the rest once you've reviewed
        if got.get("doubt") and not stopped and not paused and then is None:
            _count_failure(ledger, jid)     # only a run that crashed or timed out: an unknown status is no crash
        if any(o["outcome"] == "made" for o in got["outcomes"]):
            steps.after_write(lang)         # new cards: the session's sync clock (S3), Junban or not (adversary #12)
        _drop_short(steps, ledger, lang, jid)   # MEDIA-EXPECTED: before a Stop ends the job (its batch counted)
        if stopped:
            _stopped_mid_batch(steps, ledger, lang, job, record)
        if isinstance(then, Wait):          # (its cards recorded above; it resumes at mining)
            raise Wait(then.reason, then.look, "mining")
        if then is not None:
            raise then
    _no_media_need(steps, ledger, lang, job)    # MEDIA-EXPECTED: said even when a kill came between (the same words:
    #                                             nothing written)
    left = [w for w in words if _outcome(ledger, jid, w) in UNSETTLED]
    if _failures(ledger, jid) >= 2 and any(_outcome(ledger, jid, w) == "uncertain" for w in left):
        _fail_mining(steps, ledger, lang, job, record)     # a second crash in the last try
    if left:                                # Anki Miner never accounted for them, three times: named, not mined
        never = f"{len(left)} words Anki Miner never made or turned down"
        ledger.set_state(jid, "mining", skipped=_skipped(ledger, jid, "mining", never))
    try:
        with ledger.transaction():
            ledger.set_state(jid, "mining", progress={"step": "naming"})     # the row's step (laptop round 5 #23)
            ledger.forget_stop(jid)     # row 56: naming is past the stop point (`ledger.stoppable`): a press is over
        _name_media(steps, ledger, lang, job, picked)   # P2.4-4: one file a line, before Anki's next sync
    except Wait as w:
        raise Wait(w.reason, w.look, "mining") from None
    # the store write after the rename: a rename that waits (you review) leaves nothing written to do again at every
    # look (adversary B #6, S19)
    _record_made(steps, ledger, lang, job, record)
    ledger.set_state(jid, "filling")


def _carded_since_pick(steps, ledger, lang, job, todo):
    """SWAP-KEEP dup-b: the words of `todo` Connect made a card for since this job's pick (a swap's or *Add now*'s, made
    while the job waited at the cap or for its episode: `resume="mining"` sends what it picked) settled as the pick's
    `has-card` — never sent, so never a second card whatever its front — before each batch: the pick's own rule
    (`library.made_words_for`, `Steps.made_words`: one store read). Only a word never sent (no answer, or
    `not_attempted`): one in doubt (`uncertain`) or with its media short may be this job's own card; a swap's job
    never (its word has its old card by design). -> the words still to send."""
    look = getattr(steps, "made_words", None)
    if not todo or look is None or job.get("kind") == SWAP:
        return todo
    open_ = [w for w in todo if _outcome(ledger, job["id"], w) in (None, "not_attempted")]
    if not open_:
        return todo
    try:
        made = look(lang, job)
    except Exception:                   # (the store busy or unreadable: sent as before, Anki's own check after)
        log.info("Connect: job %s: the made words weren't read before its batch", job["id"], exc_info=True)
        return todo
    carded = [w for w in open_ if w["word"] in made]
    if not carded:
        return todo
    attempt = ledger.job_by_id(job["id"]).get("attempt") or 0
    with ledger.transaction():
        ledger.record_outcomes(job["id"], attempt, [dict(w, outcome=CARDED_REASONS[0], note_id=None) for w in carded])
    log.info("Connect: job %s: %d words carded since its pick, not sent", job["id"], len(carded))
    gone = {(w["word"], w["reading"]) for w in carded}
    return [w for w in todo if (w["word"], w["reading"]) not in gone]


def _media_short(ledger, jid):
    """MEDIA-EXPECTED: the job's `media_short:` record ({"tried", "delete", "failed"}; empty ones when none)."""
    row = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (f"{MEDIA_SHORT}{int(jid)}",)).fetchone()
    try:
        got = json.loads(row[0]) if row is not None else {}
    except ValueError:
        got = {}
    got = got if isinstance(got, dict) else {}
    return {k: list(got.get(k) or ()) for k in ("tried", "delete", "failed")}


def _keep_media_short(ledger, jid, record):
    with ledger.transaction():
        ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                            (f"{MEDIA_SHORT}{int(jid)}", json.dumps(record, ensure_ascii=False)))


def _short_of_media(steps, ledger, lang, job, picked, outcomes):
    """MEDIA-EXPECTED: the batch's made cards that lack a sound or picture they were set to have — Anki Miner's
    `media_missing` for them, or (Anki didn't store some files: `media_unsure`) the field found empty — turned into
    `NO_MEDIA` (the word sent once more) or, short a second time, `media_failed`, in `outcomes` itself, each note kept
    to delete in the job's record (written before the batch's end: a kill between finds them deleted first, then not
    by the job's tag). Never a swap (its note may be your old card, rewritten), a book (no clip or picture: Z-9) nor
    a card from an Anki Miner older than `media_missing` (trusted, as before). -> the words that failed now."""
    expect = getattr(steps, "media_fields", None)
    made = [o for o in outcomes if o["outcome"] == "made" and o.get("note_id") is not None]
    if expect is None or job.get("kind") == SWAP or not made:
        return []
    sources, wanted = picked.get("sources") or {}, {}
    # Kantan-SD 6: a card cut from another episode's line was set to have that episode's media (its video or audio)
    where = {(w["word"], w["reading"]): str(w["from"]) for w in picked.get("words") or ()
             if w.get("from") is not None and str(w["from"]) in sources}

    def wanted_of(word):
        item = where.get(word)
        if item not in wanted:
            there = picked if item is None else dict(picked, video=sources[item].get("video"))
            wanted[item] = set(expect(lang, job, there))
        return wanted[item]
    short = [o for o in made if wanted_of((o["word"], o["reading"])) & set(o.get("media_missing") or ())]
    ids = {o["note_id"] for o in short}
    # (a row without `media_missing` is an older Anki Miner's: trusted, its store failures too)
    unsure = [o for o in made if o.get("media_unsure") and o.get("media_missing") is not None
              and o["note_id"] not in ids and wanted_of((o["word"], o["reading"]))]
    if unsure:      # one read of their notes (`notesInfo`); a note it couldn't read is trusted
        have = steps.note_media(lang, job, picked, [o["note_id"] for o in unsure])
        short += [o for o in unsure if o["note_id"] in have
                  and wanted_of((o["word"], o["reading"])) - set(have[o["note_id"]])]
    if not short:
        return []
    record = _media_short(ledger, job["id"])
    tried = {tuple(t) for t in record["tried"]}
    failed = []
    for o in short:
        record["delete"].append(int(o["note_id"]))
        key = (o["word"], o["reading"])
        if key in tried:
            o["outcome"] = "media_failed"
            failed.append(o["word"])
        else:
            o["outcome"] = NO_MEDIA
            record["tried"].append(list(key))
            tried.add(key)
        o["note_id"] = None
    record["failed"] = list(dict.fromkeys(record["failed"] + failed))
    _keep_media_short(ledger, job["id"], record)
    log.info("Connect: job %s: %d cards came without the media they were set to have (%d a second time)", job["id"],
             len(short), len(failed))
    return failed


def _drop_short(steps, ledger, lang, jid):
    """MEDIA-EXPECTED: the job's notes still to delete (`_short_of_media`) deleted — Connect's own, just made, never
    studied — and taken from the names' tag still owed. A review or a busy Anki: `Steps.drop_notes`' Wait, nothing
    deleted, done at the next look before anything else."""
    record = _media_short(ledger, jid)
    if not record["delete"]:
        return
    try:
        steps.drop_notes(lang, record["delete"])
    except Wait as w:
        raise Wait(w.reason, w.look, "mining") from None
    gone = set(record["delete"])
    pending = _pending(ledger, jid)
    if gone & set(pending):     # before the record forgets them: a kill between leaves the tag owed to none
        ledger.set_state(jid, "mining", tag_pending=json.dumps([n for n in pending if n not in gone]))
    record["delete"] = []
    _keep_media_short(ledger, jid, record)


def _no_media_need(steps, ledger, lang, job):
    """MEDIA-EXPECTED: the episode's one *Needs you* line naming the words short twice (its words follow: `standing`);
    an earlier job's line for the episode gives way to this one, as a failed part's does (`_fail_mining`)."""
    words = _media_short(ledger, job["id"])["failed"]
    if not words:
        return
    named = "「" + "」, 「".join(words[:3]) + "」" + (f" and {len(words) - 3} more" if len(words) > 3 else "")
    one = len(words) == 1
    say = NO_MEDIA_SAY.format(title=steps.title(lang, job) or "An episode", words=named, cards="card" if one else
                              "cards", they="it" if one else "they", them="it" if one else "them")
    with ledger.transaction():
        ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE language = ? AND item_id = ? AND kind = ? "
                            "AND fixed_at IS NULL AND COALESCE(job_id, -1) != ?",
                            (_now(), lang, job["item_id"], NO_MEDIA_NEED, job["id"]))
        ledger.need(lang, NO_MEDIA_NEED, say, item_id=job["item_id"], job_id=job["id"], standing=True)


# Mattias's field report (3.0.0, #5): ledger meta `alone:<job id>` -> {"said": what Anki said when it refused a batch of
# the job (Anki Miner's MINING_FAILED, not transient: AnkiConnect's *cannot create note …*), "words": the words it went on
# refusing a word at a time} — the job's next batches send each word in a call of its own, so one card Anki won't take
# never holds back the others, and the failure line names only the words Anki refused alone
ALONE = "alone:"


def _keep_alone(ledger, jid, said, words=()):
    had = _alone(ledger, jid) or {}
    value = {"said": str(said), "words": list(dict.fromkeys(list(had.get("words") or ()) + list(words or ())))}
    with ledger.transaction():
        ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                            (f"{ALONE}{int(jid)}", json.dumps(value, ensure_ascii=False)))


def _forget_alone(ledger, lang, item_id):
    """Michi-RM2: the item's jobs' `alone:` records removed — once one of its jobs (not a level raise) ended done or
    undone; never skipped (`ledger.reopen_skipped` queues that job again under its id, its failures kept: its record
    too) nor dropped (it dropped before mining: it tried none of the failed part's words, whose *Try again* stands —
    review r2). A failed part keeps its own (the problem report names its words). A ledger write that fails is
    logged: a record left is tidiness, never a reason to stop."""
    try:
        with ledger.transaction():
            ledger.conn.execute("DELETE FROM meta WHERE key IN (SELECT ? || id FROM jobs WHERE language = ? AND "
                                "item_id = ?)", (ALONE, lang, item_id))
    except Exception:
        log.warning("Connect couldn't tidy the alone records of item %s", item_id, exc_info=True)


def _alone(ledger, jid):
    """{"said", "words"} when Anki refused a batch of the job (`ALONE`), else None."""
    row = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (f"{ALONE}{int(jid)}",)).fetchone()
    try:
        got = json.loads(row[0]) if row is not None else None
    except ValueError:
        return None
    return got if isinstance(got, dict) else None


def _close_browser_folders(ledger):
    """Netflix / Disney+: the folder of a job that left (dropped from the top lines, failed, skipped) closed, so Ukai
    is never asked to record for it (`browser.close`) — kept while it holds clips a later job of its episode may take
    over; a folder whose job the ledger doesn't know, or holding no clip, gone. (One listing; nothing when none.)"""
    try:
        for jid in browser.folders():
            job = ledger.job_by_id(jid)
            browser.close(jid, keep=None if job is not None and job.get("state") in OPEN else job is not None,
                          language=(job or {}).get("language"))
    except Exception:
        log.exception("Connect couldn't look at Ukai's folders")


def _earlier_jobs(ledger, lang, job):
    """The episode's earlier jobs no longer open, the newest first (a job dropped when you reordered the list, or one
    that failed: its clips are taken over, `browser.take_over`) — never a newer job, nor one still waiting."""
    conn = getattr(ledger, "conn", None)
    if conn is None:
        return []
    marks = ", ".join("?" * len(OPEN))
    return [r[0] for r in conn.execute(f"SELECT id FROM jobs WHERE language = ? AND item_id = ? AND id < ? AND state "
                                       f"NOT IN ({marks}) ORDER BY id DESC", (lang, job["item_id"], job["id"], *OPEN))]


def _browser_clips(steps, ledger, lang, job, picked, record=True):
    """Netflix / Disney+ (contract v2, `connect.browser`; by mattias, #474): the job's lines handed to Ukai, then a wait
    (BROWSER_WAIT, looked at again in 2 minutes; resumed at mining by a later run) until it says it is done ->
    `picked` with `clips` {line n: {"video", "subtitle", "shift"}} and only the words whose line has a clip that holds
    it (each naming its `clip`) — and the words cut from another episode's line (`from`, Kantan-SD 6), which go with
    that episode as any job's.

    A word is matched to its line by the line's place in the video (`browser.span`), never by its order: the `n` in
    `lines.json` names that line's clip for the job's whole life. A line the words want that wasn't handed (a pick again
    after the hand-off) is added with a new `n` and Ukai asked again. A line with no clip, or a clip that doesn't hold
    its line (`browser.covers`), is said once in *Needs you* (BROWSER_LOST: which line, why; BROWSER_LOST_MORE: the
    first of several) — its words stay unmade,
    so a *Mine* asks for them again; never a clip with the line outside it. No word left: the job ends skipped
    (BROWSER_NONE). Worked out again from the folder at every look while it is there; the folder gone (its cards
    made): `picked` as it is. One look: the subtitle read once and its starts made once (`browser.index`); each word's
    line and each clip's cues found by halving."""
    jid = job["id"]
    got = browser.state(jid)
    if got is None and picked.get("clips") is not None:
        return picked
    cues = browser.read_srt(picked.get("video") or "")
    at = browser.index(cues)
    lines, index = browser.lines_for(picked.get("words") or [], cues, at[0])
    if got is None:
        name = (picked.get("names") or ["", ""])[1] or ""
        site_id = path_utils.SITE_ID_RE.search(name)
        browser.hand_off(jid, {"site": picked["online"], "url": picked.get("url"),
                               "video_id": site_id.group(2) if site_id else ""},
                         path_utils.SITE_ID_RE.sub("", name).strip(), lines)
        log.info("Connect: job %s handed %d line(s) to Ukai", jid, len(lines))
    numbered = browser.handed(jid)
    new = [ln for ln in lines if browser.span(ln) not in numbered]
    if new:
        numbered.update(browser.add_lines(jid, new))
        log.info("Connect: job %s asked Ukai for %d more line(s)", jid, len(new))
    got = browser.state(jid)
    if not isinstance(got, dict):
        # an earlier job of the episode (dropped when the list was reordered, or failed) may hold some of its clips:
        # taken over at every look while it waits, so only the lines nobody recorded wait for Ukai
        taken = browser.take_over(jid, _earlier_jobs(ledger, lang, job), language=lang)
        if taken:
            log.info("Connect: job %s took over %d clip(s) an earlier job of its episode recorded", jid, taken)
        got = browser.state(jid)
    if not isinstance(got, dict):
        raise Wait(BROWSER_WAIT, resume="mining")
    failed = {f.get("n"): f.get("why") for f in got.get("failed") or () if isinstance(f, dict)}
    clips, of_line, lost = {}, {}, []
    for line in lines:
        n = numbered[browser.span(line)]
        kept = browser.clip(jid, n)
        why = failed.get(n) or "no clip arrived"
        if kept is not None and not browser.covers(kept[1], line):
            kept, why = None, "its clip doesn't hold the line"
        if kept is None:
            lost.append((line, why))
            continue
        video, times = kept
        clips[str(n)] = {"video": video, "shift": float(times["start"]),
                         "subtitle": browser.clip_subtitle(jid, n, cues, times["start"], times["end"], at=at)}
        of_line[line["n"]] = n
    if lost:                # one entry an episode in *Needs you* (`ledger.need`): the first line, and how many
        (line, why), start = lost[0], int(lost[0][0]["start"])
        said = dict(title=steps.title(lang, job) or "", at=f"{start // 60}:{start % 60:02d}", text=line["text"], why=why)
        say = BROWSER_LOST_MORE.format(count=len(lost), **said) if len(lost) > 1 else BROWSER_LOST.format(**said)
        ledger.need(lang, BROWSER_LINE, say, item_id=job["item_id"], job_id=jid)
    words = [w if w.get("from") is not None else dict(w, clip=of_line[index[browser.line_key(w)]])
             for w in picked.get("words") or ()
             if w.get("from") is not None or index.get(browser.line_key(w)) in of_line]
    picked = dict(picked, words=words, clips=clips)
    if not words:
        browser.drop(jid, language=lang)
        _record_made(steps, ledger, lang, job, record)
        ledger.set_state(jid, "skipped", reason=BROWSER_NONE, picked=picked, skipped={"mining": BROWSER_NONE})
        raise _Finished("skipped")
    ledger.set_state(jid, "mining", picked=picked)
    return picked


def _beside_suspended(steps, ledger, lang, job, picked, todo, attempt, got):
    """PRESS-POWER: a word Anki Miner refused as a `duplicate` only because of a card the learner put away (suspended, no
    flag: a bad sentence, `swap.put_away`) gets its new card beside that one, which stays as it is — `got`'s outcome for
    it turned `made`. Never beside a card in reviews, nor on the put-away card's own line (`Steps.suspended_twin`).
    A word cut from another episode, or from a clip of Ukai's, stays refused. A wait (you review, Anki closed) leaves
    the word unsettled: the batch is recorded, then it waits (`then`)."""
    twin = getattr(steps, "suspended_twin", None)
    if twin is None or got.get("stopped") or got.get("paused") or picked.get("clips"):
        return
    rows = {(o["word"], o["reading"]): o for o in got["outcomes"]}
    refused = [w for w in todo if _row(got, w) == "duplicate" and w.get("from") is None]
    for n, word in enumerate(refused):
        row, old = rows[(word["word"], word["reading"])], None
        try:
            old = twin(lang, word, row)
            done = steps.swap_new_card(lang, job, _part_read(steps, lang, job, picked), [word], f"{attempt}-s{n + 1}",
                                       ledger, {"old_note": old}) if old is not None else None
        except Wait as w:
            for later in refused[n:]:           # this one and those not looked at yet: `duplicate` would settle them
                rows[(later["word"], later["reading"])]["outcome"] = "not_attempted"
            if old is not None:                 # its card may be in Anki, the answer lost: found by the job's tag first
                row["outcome"] = "uncertain"
            got["then"] = got.get("then") or w
            return
        except (Needs, Skip):
            return                              # an Anki Miner with no `render`: refused, as before
        if done is not None and any(o["outcome"] == "uncertain" for o in done["outcomes"]) and not done.get("doubt"):
            row["outcome"] = "uncertain"        # its card's answer was lost: found by the job's tag before a new try
        elif done is not None and not done.get("doubt"):
            got["outcomes"] = _merge(got["outcomes"], done["outcomes"], ("duplicate",))
            log.info("Connect: job %s: a new card beside note %s, which you suspended", job["id"], old)


def _mine_batch(steps, ledger, lang, job, picked, todo, attempt):
    """One batch -> `steps.mine`'s answer. Mattias #5: after Anki refused a batch of the job (`_alone`), each word goes
    in a call of its own (its own run, `<attempt>-<n>`), so the words Anki takes get their cards and only the ones it
    refuses stay in doubt (`refused`: those words) — merged as one batch, the way `Steps.mine` merges a line-up's
    calls. Not every word sent: your *Stop* between two (`stopped`); a wait, a *Needs you* or a look-up ended at a
    press before a later word (`then`: the caller records the batch, counts no failure, then raises it); a skip or a
    re-pick (the next batch meets it as itself). Every word is tried, a refusal after a refusal too (a give-up cut good
    words, every *Try again* the same way: review r2 B2): a deck, a note type or fields Anki Miner can't use are its
    setup check's before each call (`anki_miner.preflight`: *Needs you*). What still fails for every word (a video
    ffmpeg can't read, a full disk) costs one run a word once, then the part fails as any (review r3 N2)."""
    if job.get("kind") == SWAP and hasattr(steps, "swap_in_place"):
        from app.connect import swap
        row = swap.in_place_row(ledger, job["id"])  # FS-1: the old card rewritten in place, its reviews kept
        done = steps.swap_in_place(lang, job, _part_read(steps, lang, job, picked), todo, attempt, ledger, row) \
            if row is not None else None
        if done is not None:
            return done                     # None: it can't be rewritten (said once) — a new card, as any swap's
    if job.get("kind") == SWAP and hasattr(steps, "swap_new_card"):
        from app.connect import swap
        row = swap.new_card_row(ledger, job["id"])  # AM-FIX: a new card beside its old one, which Anki Miner refuses
        done = steps.swap_new_card(lang, job, _part_read(steps, lang, job, picked), todo, attempt, ledger, row)             if row is not None else None
        if done is not None:
            return done                     # None: mined as any card (Anki takes it: another note type, or gone)
    if not _alone(ledger, job["id"]):
        return steps.mine(lang, job, _part_read(steps, lang, job, picked), todo, attempt)
    got, out, refused = {}, None, []
    for n, word in enumerate(todo):
        if n and stopping.pressed():
            out["stopped"] = True           # #47: pressed between two words: the rest wait with the job
            break
        try:
            done = steps.mine(lang, job, _part_read(steps, lang, job, picked), [word], attempt if n == 0 else
                              f"{attempt}-{n}")
        except (Wait, Needs, stopping.Stopped) as e:
            if out is None:
                raise
            out["then"] = e
            break
        except (Skip, Repick):
            if out is None:
                raise
            break
        row = (done.get("outcomes") or [None])[0]
        if row is not None:
            got[(word["word"], word["reading"])] = row
        if done.get("anki_said") and (row is None or row.get("outcome") in UNSETTLED):
            refused.append(word["word"])
        if out is None:
            out = dict(done, outcomes=None)
        else:
            for flag in ("doubt", "stopped", "anki_said", "paused"):
                out[flag] = out.get(flag) or done.get(flag)
            out["tag_pending"] = list(out.get("tag_pending") or ()) + list(done.get("tag_pending") or ())
        if done.get("stopped") or done.get("paused"):
            break
    out["outcomes"] = [got.get((w["word"], w["reading"])) or dict(_unsure(w), outcome="not_attempted") for w in todo]
    out["refused"] = refused
    return out


def _stop_pressed(ledger, jid, steps=None):
    """(The job's check, `stopping.watching`: asked by every program the runner waits on, every second — Anki Miner's
    poll and look-ups, tsubasa.) Has *Stop* been pressed on the job — or Anki Miner's circle paused at the bar
    (Mado-PZ: the job is cut at the same point, resumably, `_stopped`)? A read that fails is no press (logged): the
    job goes on."""
    try:
        if ledger.stop_asked(jid):
            return True
        why = _cut_now(steps)
        if why:
            _cut_by_pause(steps, jid, why)
            return True
        return False
    except Exception:
        log.warning("Connect couldn't look for a Stop on job %s", jid, exc_info=True)
        return False


def _cut_by_pause(steps, jid, why=PAUSED):
    """Mado-PZ: the job `jid` is being cut by a pause (not your Stop) — remembered on the run's steps, so `_stopped`
    still knows it was a pause when the resume came a moment after the cut. `why`: the wait it gets (PAUSED, or
    WINDOW_CLOSED: `_cut_now`)."""
    try:
        steps.paused_cut = jid
        steps.cut_why = why
    except AttributeError:
        pass


def _cut_now(steps):
    """Is the job under way cut now, not by your Stop -> its wait: PAUSED (Anki Miner's circle paused at the bar,
    Mado-PZ), STOPPED_FOR_START_OVER (a Start over waits for Connect, START-OVER) or STOPPED_FOR_LIBRARY_MOVE (*Move my
    library* does, MOVE-STOPS), WINDOW_CLOSED (the window Connect worked beside closed, Haya-CL 3.0.17) — or None."""
    if _paused_now(steps):
        return PAUSED
    moving = _start_over(steps)
    if moving:
        return _stopped_for(moving)
    if _window_gone(steps):
        return WINDOW_CLOSED
    return None


def _circle_paused(steps, circle):
    """Kantan-G: is `circle` paused at the bar (`Steps.circle_paused`)? A stand-in without the look, or a look that
    fails: no."""
    look = getattr(steps, "circle_paused", None)
    if look is None:
        return False
    try:
        return bool(look(circle))
    except Exception:
        log.warning("Connect couldn't look for a pause of %s; it goes on", circle, exc_info=True)
        return False


def _paused_now(steps):
    """Mado-PZ: is Anki Miner's circle paused (`Steps.paused`)? A stand-in without the look, or a look that fails: no."""
    paused = getattr(steps, "paused", None)
    if paused is None:
        return False
    try:
        return bool(paused())
    except Exception:
        log.warning("Connect couldn't look for a pause; it goes on", exc_info=True)
        return False


def _stopped_mid_batch(steps, ledger, lang, job, record):
    """#47: the batch Anki Miner ended at your *Stop*: the job stops at mining as every stop does (`_stopped`: its
    cards recorded and renamed, then it waits for your next ask, the words still unmade)."""
    words = (ledger.picked(job["id"]) or {}).get("words") or []
    if not any(_outcome(ledger, job["id"], w) in UNSETTLED for w in words):
        # every word settled before the cancel took (review A3): nothing left to stop — the job finishes its cards
        ledger.forget_stop(job["id"])
        return
    _stopped(steps, ledger, lang, job, "mining", record)


PROGRESS_STEP = 5               # percent: the job's progress is saved when it moves this far, or its stage changes


class _Progress:
    """Where Anki Miner's run stands, saved in the job while it mines (laptop round 5 #23: the row moves, never *0/57*
    to the end) — only when its stage changes or its percent (`anki_miner.percent`) moves PROGRESS_STEP (S19: a few
    writes a run). Called on the runner's own thread, between its waits on Anki Miner; a write that fails is logged,
    never a reason to stop the batch."""

    def __init__(self, ledger, jid):
        self.ledger, self.jid, self.last = ledger, jid, None

    def __call__(self, progress):
        from app.connect import anki_miner
        key = (progress.get("run"), progress["stage"], anki_miner.percent(progress) // PROGRESS_STEP)
        if key == self.last:
            return
        self.last = key
        try:
            self.ledger.set_state(self.jid, "mining", progress=progress)
        except Exception:
            log.warning("Connect couldn't save the batch's progress", exc_info=True)


def _name_media(steps, ledger, lang, job, picked=None):
    """The job's made notes' clip and picture renamed by the line (every batch's: a rename a Wait put off is done
    by the next look)."""
    picked = picked if picked is not None else (ledger.picked(job["id"]) or {})
    sources = picked.get("sources") or {}
    # Kantan-SD 6: a card cut from another episode's line is named by that episode's key (the same line, the same
    # file whichever job cut it)
    where = {(w["word"], w["reading"]): str(w["from"]) for w in picked.get("words") or ()
             if w.get("from") is not None and str(w["from"]) in sources}
    groups = {}
    for o in ledger.outcomes(job["id"]):
        if o["outcome"] == "made" and o["note_id"] is not None:
            groups.setdefault(where.get((o["word"], o["reading"])), []).append(
                (o["note_id"], o["line_start"], o["line_end"], o["sentence"]))
    for item, lines in groups.items():
        if item is None:
            steps.name_media(lang, job, picked, lines)
        else:
            steps.name_media(lang, dict(job, item_id=int(item)), dict(picked, video=sources[item].get("video")), lines)
    led = {(w["word"], w["reading"]): (w["led"], w["line_text"]) for w in picked.get("words") or () if w.get("led")}
    if led:                             # KNOWN-SMALL: the dots a sentence starts with, which Anki Miner leaves out
        steps.lead_lines(lang, job, [(o["note_id"], *led[o["word"], o["reading"]]) for o in ledger.outcomes(job["id"])
                                     if o["outcome"] == "made" and o["note_id"] is not None and
                                     (o["word"], o["reading"]) in led])


def _name_media_at_end(steps, ledger, lang, job):
    """A job that ends here (skipped, failed) still renames the cards it made; one that can't now is left (logged):
    the names are tidiness, never a reason to keep the job (review B #4)."""
    try:
        _name_media(steps, ledger, lang, job)
    except Exception:
        log.warning("Connect couldn't rename the media of a job that ended", exc_info=True)


def _rewritten(ledger, job):
    """FS-1: the notes a swap job rewrote in place (`swap.rewritten`), [] for every other job."""
    if job.get("kind") != SWAP:
        return []
    from app.connect import swap
    return swap.rewritten(ledger, job["id"])


def _made(ledger, jid):
    """{word: [note id, …]} of the job's made outcomes."""
    made = {}
    for o in ledger.outcomes(jid):
        if o["outcome"] == "made" and o["note_id"] is not None:
            made.setdefault(o["word"], []).append(o["note_id"])
    return made


def _record_made(steps, ledger, lang, job, record):
    """The mining's one store write: every card the job made (G1.3-4 reads it) and the receipt — before any finished
    state too (adversary #6). A busy store → the job waits at mining (`record`: False for a store set up again)."""
    if not record:
        return
    try:
        moved = _rewritten(ledger, job)         # FS-1: a card rewritten in place is this item's alone now
        steps.record(lang, job, _made(ledger, job["id"]), _now() if job.get("kind") not in (LEVEL, SWAP) else None,
                     _tag(job), **({"moved": moved} if moved else {}))
    except Wait as w:
        raise Wait(w.reason, w.look, "mining") from None
    _through(ledger, lang, "recording")


def _pending(ledger, jid):
    try:
        return json.loads((ledger.job_by_id(jid) or {}).get("tag_pending") or "[]")
    except ValueError:
        return []


def _fail_mining(steps, ledger, lang, job, record=True):
    """A second failure (E11): the cards it did make recorded (and their order owed), the job `failed`, named once in
    Needs you; nothing is tried a third time."""
    _record_end(steps, ledger, lang, job, record)
    ledger.set_state(job["id"], "failed", reason=MINE_FAILED)
    title = _place_name(steps, lang, job)
    alone = _alone(ledger, job["id"]) or {}
    said, refused = alone.get("said"), set(alone.get("words") or ())
    words = [w["word"] for w in (ledger.picked(job["id"]) or {}).get("words") or ()
             if w["word"] in refused and _outcome(ledger, job["id"], w) in UNSETTLED]
    if said and words:              # Mattias #5: the words Anki refused alone: named, with Anki's reason
        named = ", ".join(words[:3]) + (f" and {len(words) - 3} more" if len(words) > 3 else "")
        say = MINE_REFUSED_SAY.format(title=title, words=named, why=said,
                                      hint=CLOZE_HINT if UNKNOWN_REASON in str(said) else "")
        kind = MINE_REFUSED
    elif job.get("kind") == SWAP:     # one word's new sentence: its swap tries another episode next
        from app.connect import swap
        first = next(iter((ledger.picked(job["id"]) or {}).get("words") or ()), None)
        whose = f"「{first['word']}」's" if first else "Its"
        say, kind = SWAP_FAILED_SAY.format(title=title, whose=whose,
                                           next=SWAP_NEXT[swap.after_failed(ledger, job)]), "mine-failed"
    else:
        say, kind = MINE_FAILED_SAY.format(title=title), "mine-failed"
    _failed_need(ledger, lang, job, kind, say)
    raise _Finished("failed")


def _place_name(steps, lang, job):
    """What a failed job's line calls its item: a book's title and part (`Steps.book_part`), else its title."""
    book_part = getattr(steps, "book_part", None)
    return (book_part(lang, job) if book_part is not None else None) or steps.title(lang, job) or "An episode"


def _record_end(steps, ledger, lang, job, record):
    """A failed job's end (E11, CRASH-COUNT): the cards it did make recorded, their media named, their order owed."""
    _record_made(steps, ledger, lang, job, record)
    _name_media_at_end(steps, ledger, lang, job)
    if _made(ledger, job["id"]):
        with ledger.transaction():
            ledger.owe_resort(lang)


def _failed_need(ledger, lang, job, kind, say):
    """A failed job's one *Needs you* line. A new try's failure is news (Mattias #5: every *Try again* reacts): an
    earlier job's entry for the item — seen, dismissed — gives way to this one, which counts again; and the job's own
    *stopped on an error* line goes with it (one card a job: SWAP-BOOK)."""
    with ledger.transaction():
        ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE language = ? AND item_id = ? AND kind IN (?, ?) "
                            "AND fixed_at IS NULL AND COALESCE(job_id, -1) != ?",
                            (_now(), lang, job["item_id"]) + FAILED_KINDS + (job["id"],))
        ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE language = ? AND job_id = ? AND kind = 'error' "
                            "AND fixed_at IS NULL", (_now(), lang, job["id"]))
        ledger.need(lang, kind, say, item_id=job["item_id"], job_id=job["id"])


def _crash_how(e):
    """CRASH-COUNT: an error's kind and place — its type and the traceback's innermost frame (file, function, line):
    the same fault stops the same way, whatever ids or paths its message names (no source line read)."""
    tb = e.__traceback__
    if tb is None:
        return type(e).__name__
    while tb.tb_next is not None:
        tb = tb.tb_next
    code = tb.tb_frame.f_code
    return f"{type(e).__name__} {os.path.basename(code.co_filename)}:{code.co_name}:{tb.tb_lineno}"


def _crash_count(ledger, jid, how):
    """CRASH-COUNT: the job's errors running -> (n, all): n those that stopped as `how` did, this one counted (another
    kind or place starts n again at 1); all of them, any kind. A look between that waits or goes through keeps both,
    as the same fault comes back; the job's end forgets them."""
    key = f"{CRASH}{int(jid)}"
    with ledger.transaction():
        row = ledger.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        try:
            had = json.loads(row[0]) if row else {}
            n = max(0, int(had.get("n") or 0)) + 1 if had.get("how") == how else 1
            every = max(0, int(had.get("all") or had.get("n") or 0)) + 1
        except (AttributeError, TypeError, ValueError, OverflowError):     # an unreadable record: this is the first
            log.info("Connect: job %s's error count couldn't be read: counted again from 1", jid)
            n = every = 1
        ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES (?, ?)",
                            (key, json.dumps({"how": how, "n": n, "all": every})))
    return n, every


def _forget_crash(ledger, jid):
    """CRASH-COUNT: an ended job's count goes (only a count to forget is written, S19). Never raises (R15)."""
    key = f"{CRASH}{int(jid)}"
    try:
        if ledger.conn.execute("SELECT 1 FROM meta WHERE key = ?", (key,)).fetchone() is not None:
            with ledger.transaction():
                ledger.conn.execute("DELETE FROM meta WHERE key = ?", (key,))
    except Exception:
        log.warning("Connect couldn't forget job %s's error count", jid, exc_info=True)


def _crashed(steps, ledger, lang, job, e, store_now):
    """CRASH-COUNT: one job stopped on the error `e` (R15), counted -> True when it was the same error the
    CRASH_TRIES'th time running, or any error the CRASH_ANY'th, and the job ended `failed` here, as a part Anki Miner stopped on twice does
    (`_fail_mining`): the cards it made read back and recorded, one *Needs you* line with *Try again* (the row's own
    ask: a new job, a new count). False: it waits as before (named by the caller) — the first time, an end that can't
    read back or record now (Anki gone, a busy store: the next error ends it), or a ledger that can't count or end it
    now. Never raises (R15)."""
    jid = job["id"]
    try:
        how = _crash_how(e)
        n, every = _crash_count(ledger, jid, how)
        if n < CRASH_TRIES and every < CRASH_ANY:
            return False
        if _started(ledger, jid) and not _crash_end_recorded(steps, ledger, lang, job, store_now):
            return False
        try:
            title = _place_name(steps, lang, job)
        except Exception:
            title = "An episode"
        ledger.set_state(jid, "failed", reason=CRASH_FAILED)
        _failed_need(ledger, lang, job, "mine-failed",
                     CRASH_FAILED_SAY.format(title=title, error=f"{type(e).__name__}: {e}"))
    except Exception:
        log.warning("Connect couldn't count or end job %s's error; it waits", jid, exc_info=True)
        return False
    log.info("Connect: job %s stopped on errors %d times running, %d the same (%s): failed", jid, every, n, how)
    _forget_crash(ledger, jid)
    return True


def _crash_end_recorded(steps, ledger, lang, job, store_now):
    """CRASH-COUNT: a batch reached Anki Miner — its batch left `running` read back by the job's tag and the cards
    recorded (E11's end; a job stopped before one made nothing and writes no receipt) -> False when that must wait
    (Anki gone, the store busy or read-only: the next same error ends it). An error inside the end's own step is
    logged and the part ends all the same: never the loop back (a card a read-back missed meets Anki Miner's
    duplicate check at *Try again*)."""
    jid = job["id"]
    try:
        _read_back(steps, ledger, lang, job, ledger.picked(jid) or {})
    except (Wait, Needs):
        log.info("Connect: job %s stopped on the same error again; Anki can't be read back now: it waits", jid)
        return False
    except Exception:
        log.warning("Connect couldn't read back job %s's last batch as it ended", jid, exc_info=True)
    foreign = bool(job.get("store_id") and store_now and job["store_id"] != store_now)
    try:
        _record_end(steps, ledger, lang, job, not foreign)
    except (Wait, Needs):
        log.info("Connect: job %s stopped on the same error again; its cards can't be recorded now: it waits", jid)
        return False
    except Exception:
        log.warning("Connect couldn't record job %s's cards as it ended", jid, exc_info=True)
    return True


def held_by_prestudy(job):
    """PRESTUDIED-MINE: does *Mine only episodes I've pre-studied* hold this job until its episode is marked? Only
    Connect's own picks — the line's, a show's earlier part, a gap's *Make their cards*, a level job for new files —
    never one carrying an ask (*Mine now*, *Mine it too*: your press is the yes, as for the cap), a swap's one word (⇄,
    *Add now*, the loop's), nor a Best sentence's job (`level.BEST`: Best's book line for a word of an episode already
    let through, REMAKE's re-mine of a card you had). *Mine anyway* is the runner's (`_job`: the pick's record)."""
    return not (job.get("asked_at") or job.get("kind") in (ASKED, SWAP) or job.get("source") == level.BEST)


def _prestudied_switch(steps, lang):
    """PRESTUDIED-MINE: *Mine only episodes I've pre-studied* on (`Steps.prestudied_only`) — read once a pass, never a
    job (S19: off, one settings read a pass is all it costs); steps that can't say (a stand-in without it): off. Each
    held job then asks the store for its own mark (`Steps.prestudied`: fresh up to its pick — an un-mark meanwhile
    holds it; a store that can't answer now is a Wait, never an unmarked episode mined on a read that failed)."""
    only = getattr(steps, "prestudied_only", None)
    return bool(only is not None and only(lang))


def held_by_cap(asked):
    """Does the cap hold this job? Never one carrying an ask (*Mine now*, *Mine this*, *Mine it too*): your press is the
    yes for that episode's cards, past the cap as past the battery (Sonic's M-3 A, laptop round 7 #42). The one rule
    `_full` and `_at_cap` read."""
    return not asked


def _full(steps, lang, asked=False, job=None, ledger=None):
    """Before a job's pick: a Wait when the cards waiting on your list are at the cap, else None — one request, so a
    job waiting at the cap is never picked again at every look. Kyou-SH (a tester's 236 cards suspended with *Suspend
    them* off; Sonic 2026-11-20: ranking and suspending are Junban's, Connect only makes cards): nothing is shelved
    first — Connect waits at the cap until you study. `asked`: the job carries an ask (`held_by_cap`).

    Kantan-MO (the mining model, Sonic 2026-11-21): **the cap is a window over the study order** — the next `cap`
    cards count; `job`'s episode ranking above the window's last card (`Steps.slides_in`) still goes, and the lowest
    slide out of the window — nothing suspended, nothing deleted (Tidy keeps the overflow, Kyou-SH2).

    Kyou-SH2 (Sonic 2026-11-21): with the count read, Tidy looks (`_tidy_over`: past 1.5 × the cap, the lowest of
    Connect's own never-studied cards past the window go, backed up first); a tidy that deleted cards counts again."""
    if not held_by_cap(asked):
        return None
    cap = steps.cap(lang)
    if not cap:
        return None
    count = steps.waiting_count(lang)
    if count is not None and ledger is not None and _tidy_over(steps, ledger, lang):
        count = steps.waiting_count(lang)
    if count is None or count < cap:
        return None
    slides_in = getattr(steps, "slides_in", None)
    if job is not None and slides_in is not None and slides_in(lang, job, cap):
        return None
    return Wait(f"Your {count} cards are waiting: more are made as you study them.", resume="mining")


def _at_cap(steps, ledger, lang, todo, asked=False, job=None):
    """P2.4 Part B (the cap): a Wait when the cards waiting on your list are at the learner's cap, else None — before a
    job's first batch, never mid-episode. Connect never suspends a card by itself (Kyou-SH, Sonic 2026-11-20): the
    shelf is no longer asked at the cap; *Suspend them* is Junban's. `asked`: the job carries an ask — never held
    (`held_by_cap`); `job`: its episode may slide into the window (`_full`)."""
    return _full(steps, lang, asked, job, ledger)


def _tidy_over(steps, ledger, lang):
    """Kyou-SH2: Tidy's look after the cap's count (`Steps.tidy`: no Anki call unless it tidies) -> did it delete
    cards? A tidy that can't go now (you review, another writer, Anki gone, its copy not saved) is logged and not
    tried again this run: never a reason for mining to wait."""
    tidy_ = getattr(steps, "tidy", None)
    if tidy_ is None or lang in getattr(steps, "_tidy_off", ()):
        return False
    try:
        done = tidy_(lang, ledger)
    except Exception:
        log.warning("Connect's tidy didn't go this run (%s)", lang, exc_info=True)
        try:
            steps._tidy_off = set(getattr(steps, "_tidy_off", ())) | {lang}
        except AttributeError:
            pass
        return False
    return bool(done and done.get("cards"))


def _outcome(ledger, jid, word):
    row = ledger.conn.execute("SELECT outcome FROM outcomes WHERE job_id = ? AND word = ? AND reading = ?",
                              (jid, word["word"], word["reading"])).fetchone()
    return row[0] if row else None


def _row(got, word):
    key = (word["word"], word["reading"])
    return next((o["outcome"] for o in got["outcomes"] if (o["word"], o["reading"]) == key), None)


def _merge(outcomes, found, also=()):
    """Anki Miner's outcomes, a word it left unsettled (or one of `also`) replaced by its card found by tag."""
    better = {(o["word"], o["reading"]): o for o in found if o["outcome"] == "made"}
    return [better.get((o["word"], o["reading"]), o) if o["outcome"] in UNSETTLED or o["outcome"] in also else o
            for o in outcomes]


def _read_back(steps, ledger, lang, job, picked, doubt=False):
    """The job's last batch left `running` — Connect was stopped mid-batch (its Anki Miner ended with it), or stopped on
    an error in it (CRASH-COUNT): what reached Anki is found by the job's tag first, never mined twice, and the batch
    is `uncertain`; Connect's own stop is no failure of Anki Miner's (adversary #18). -> the job's batches (read again
    only after one was ended). `doubt`: an earlier look's words still in doubt (Anki was gone before their tag check,
    #16) are found the same way: Anki Miner makes a second card where its profile takes duplicates. Raises Wait (Anki
    gone)."""
    jid = job["id"]
    batches = ledger.batches(jid)
    last = batches[-1] if batches else None
    words = picked.get("words") or []
    by_key = {(w["word"], w["reading"]): w for w in words}
    if last is None or last["state"] != "running":
        unsure = [w for w in words if _outcome(ledger, jid, w) == "uncertain"] if doubt else []
        made = [o for o in steps.by_tag(lang, job, picked, unsure) if o["outcome"] == "made"] if unsure else []
        if made:
            with ledger.transaction():
                ledger.record_outcomes(jid, last["attempt"], _enriched(made, by_key))
        return batches
    found = steps.by_tag(lang, job, picked, [w for w in words if _outcome(ledger, jid, w) in UNSETTLED])
    ledger.end_batch(jid, last["attempt"], "uncertain", _enriched(found, by_key))
    return ledger.batches(jid)


def _enriched(outcomes, by_key):
    """Anki Miner's outcomes with the pick's line (start, end, sentence) and predicted class (N6, D1)."""
    out = []
    for o in outcomes:
        w = by_key.get((o["word"], o["reading"]), {})
        out.append(dict(o, orth=w.get("orth"), line_start=w.get("line_start", o.get("line_start")),
                        line_end=w.get("line_end"), sentence=w.get("line_text"), predicted=w.get("predicted_class")))
    return out


def _failures(ledger, jid):
    return int(ledger.job_by_id(jid).get("failures") or 0)


def _count_failure(ledger, jid):
    with ledger.transaction():
        ledger.conn.execute("UPDATE jobs SET failures = failures + 1 WHERE id = ?", (jid,))


def _skipped(ledger, jid, step, why):
    """The job's skipped steps, with `step` named (its `skipped` column, read and added to)."""
    row = ledger.job_by_id(jid) or {}
    try:
        had = json.loads(row.get("skipped") or "{}")
    except ValueError:
        had = {}
    had[step] = why
    return had


def _fill(steps, ledger, lang, job):
    jid = job["id"]
    ledger.set_state(jid, "filling")
    ids = ledger.undo_record(jid)
    if not ids:
        ledger.set_state(jid, "ordering")
        return
    _queue_sound(ledger, lang, ids, _rewritten(ledger, job))     # AUDIO-FILL: Card sound's automatic pass looks at them
    if _circle_paused(steps, "junban"):     # Kantan-G: 順 paused — its cards made, Backfill and the re-order wait
        raise Wait(JUNBAN_PAUSED, look=False, resume="filling")
    wait = _blocked(steps, lang, "filling", asked=bool(job.get("asked_at")))
    if wait is not None:
        raise wait
    pending = _pending(ledger, jid)
    if pending:                             # the names' tag, before anything else touches the notes (adversary #7)
        steps.tag_names(lang, pending)
        ledger.set_state(jid, "filling", tag_pending=None)
    rewritten = [n for n in _rewritten(ledger, job) if n in set(ids)]
    try:
        steps.fill(lang, job, ids, **({"rewritten": rewritten} if rewritten else {}))
    except Wait as w:
        raise Wait(w.reason, w.look, "filling") from None
    except Skip as s:
        ledger.set_state(jid, "ordering", skipped=_skipped(ledger, jid, "filling", s.why))
        return
    except Needs as n:
        _need(ledger, lang, n, job)
        had = json.loads((ledger.job_by_id(jid) or {}).get("skipped") or "{}").get("filling")
        ledger.set_state(jid, "filling", skipped=_skipped(ledger, jid, "filling", n.say))
        if had is None and not n.whole:     # Backfill failed: tried again at the next start, once (adversary #13);
            # a setting of the language's (no deck chosen) waits for you, never the episode: it goes on unfilled
            raise Wait(n.say, look=False, resume="filling") from None
        ledger.set_state(jid, "ordering")
        return
    _through(ledger, lang, "filling")
    skipped = json.loads((ledger.job_by_id(jid) or {}).get("skipped") or "{}")
    if skipped.pop("filling", None) is not None:        # filled at its second try: nothing left to name
        ledger.set_state(jid, "ordering", skipped=skipped or None)
        return
    ledger.set_state(jid, "ordering")


def _order(steps, ledger, lang, job):
    jid = job["id"]
    ledger.set_state(jid, "ordering")
    if not ledger.undo_record(jid) and not ledger.resort_owed(lang):
        return
    if _circle_paused(steps, "junban"):     # Kantan-G: 順 paused — the re-order waits for its resume
        raise Wait(JUNBAN_PAUSED, look=False, resume="ordering")
    wait = _blocked(steps, lang, "ordering", asked=bool(job.get("asked_at")))
    if wait is not None:
        raise wait
    try:
        deferred = steps.order(lang, job) == DEFERRED
    except Wait as w:
        raise Wait(w.reason, w.look, "ordering") from None
    except Skip as s:
        ledger.set_state(jid, "ordering", skipped=_skipped(ledger, jid, "ordering", s.why))
        return
    except Needs as n:
        _need(ledger, lang, n, job)
        ledger.set_state(jid, "ordering", skipped=_skipped(ledger, jid, "ordering", n.say))
        return
    if not deferred:                        # 順 ran (a deferred order never asked it): its deck is there
        _through(ledger, lang, "ordering")
    with ledger.transaction():
        if deferred:
            ledger.owe_resort(lang)         # the Generate after mining orders Anki from its new list (F11)
        else:
            ledger.resort_paid(lang)


# --------------------------------------------------------------------------- #
# The real steps: the command line's own verbs, in this process
# --------------------------------------------------------------------------- #
class _Ahead:
    """Michi-T1: the checks Connect runs beside its mining, one at a time on a thread of their own (the run's process
    is below normal, so its programs are: `power.lower_priority`). `want(key, task)` queues a task once while it is
    queued or running (`first`: ahead of the rest); a task that answered nothing may be queued again later. `close`
    ends the one running at its program's next slice (`stopping`: every Anki Miner call it makes is a look-up) and
    drops the rest: nothing of them is kept. A task's failure is logged, never the run's."""

    def __init__(self):
        self._lock = threading.Lock()
        self._queue = []            # [(key, task)]
        self._keys = set()          # queued or running
        self._thread = None
        self._running = None        # the key whose task runs now
        self._closing = False

    def want(self, key, task, first=False):
        """-> True when queued. `first`: ahead of the rest, and in place of the same key's task still waiting (a
        fit's own: its job, its shift)."""
        with self._lock:
            if self._closing or (key in self._keys and not first) or key == self._running:
                return False
            if key in self._keys:
                self._queue = [(k, t) for k, t in self._queue if k != key]
            self._keys.add(key)
            self._queue.insert(0, (key, task)) if first else self._queue.append((key, task))
            if self._thread is None:
                self._thread = threading.Thread(target=self._work, name="connect-heard-ahead", daemon=True)
                self._thread.start()
        return True

    def _work(self):
        with stopping.watching(lambda: self._closing):
            while True:
                with self._lock:
                    if self._closing or not self._queue:
                        self._thread = None
                        return
                    key, task = self._queue.pop(0)
                    self._running = key
                try:
                    task()
                except stopping.Stopped:
                    pass                                # the run ended: nothing of it is kept
                except Exception:
                    log.warning("Connect's check beside the mining stopped on an error", exc_info=True)
                finally:
                    with self._lock:
                        self._keys.discard(key)
                        self._running = None

    def close(self, wait=None):
        with self._lock:
            self._closing = True
            self._queue.clear()
            thread = self._thread
        if thread is not None and wait:
            thread.join(wait)

    def busy(self):
        with self._lock:
            return self._thread is not None

    def running(self, key):
        with self._lock:
            return key == self._running


class Steps:
    """What the loop asks of Anki, Anki Miner, the store and the list. Each method raises Wait / Needs / Skip /
    Repick as the loop reads them; a test hands its own (`tests/connect/test_runner.py`)."""

    def __init__(self, loaded, live=False):
        self.loaded = loaded
        self.live = live            # the run's own steps: what may change while it runs (the cap) read from the file
        from app.connect import kick
        self._woken = kick.wake_stamp()     # the wake mark as the run found it: a kick since ends a pause (#42)
        self._began = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())     # the ledger's stamps' form
        from app import anki_connect
        self.url = anki_connect.address(loaded)
        self._current = {}          # {lang: replan.Current}: the plan this run mines and orders from (P3.3)
        self._after = {}            # {lang: why}: a Generate owed once this run's mining is done (F11)
        self._served = set()        # the languages whose run plan the engine serves (prepare's, the Generate after
                                    # mining's): a plan read since that it can't serve defers the re-order (#4)
        self._anki_miner_sets = {}  # {lang: the set}: this run's Anki Miner look-ups, read once (LF-mining row 25)
        self._pick_context = {}     # DSA-CONNECT (G6): the pick step's one context a job (`pick`)
        self._step_reads = None     # DSA-CONNECT 2: each item's pairing + row, read once while `_reads_once` is on
        self._gone_looked = set()   # the languages whose deleted-cards look ran this run (`notes_gone`: once a run)
        self._ahead = _Ahead()      # Michi-T1: the releases heard beside the mining, one at a time
        self._heard_with = {}       # {lang: (Anki Miner, profile)}: the last fit's, for the releases heard ahead
        self._peeked = set()        # the jobs `_peek` has looked at this run (each once)

    # --- the run ------------------------------------------------------------------------------------------- #
    def lower_priority(self):
        from app import settings_manager
        from app.connect import anki_miner, power
        power.lower_priority()
        anki_miner.LOW_PRIORITY = settings_manager.card_pace(self.loaded) == power.PACE_QUIET   # *While cards are made*

    def update_staged(self):
        from app import library_store
        return library_store.update_staged(looks=library_store.PROBE_LOOKS)

    def window_open(self):
        """Haya-CL: is a Surasura window open — any install of this data name (`locks.running_others`: a running mark
        of kind "window"; a mark whose record can't be read yet, a window just starting, counts as one)?"""
        from app import locks
        return any(_a_window(r.get("kind")) for r in locks.running_others())

    def start_over(self):
        """START-OVER: is a Start over or Put back waiting for this Connect to end (`profile_reset.stopping_connect`:
        its journal there, its mover holding the profile-move lock)? One stat while there is none."""
        from app import profile_reset
        return profile_reset.stopping_connect()

    def replaced(self):
        """Haya-CL: does the program folder hold another build than this running program (`build_info.stamp_skew`:
        Setup or a swap put a newer Surasura under it)? From source: never."""
        from app import build_info
        return build_info.stamp_skew() is not None

    def kicked(self):
        """Has a kick stamped the wake mark since the last look at it (`kick.wake_stamp`)? Then the mark is taken as
        seen: one wake a kick. -> False, True, or `kick.VIDEOS` for a kick that may have found videos (MV-2)."""
        from app.connect import kick
        now = kick.wake_stamp()
        if now == self._woken:
            return False
        self._woken = now
        if not (isinstance(now, str) and now.endswith("-" + kick.VIDEOS)):
            return True
        self._videos_again()
        return kick.VIDEOS

    def _videos_again(self):
        """A kick that may have found videos (a video linked, a video folder added: Michi-VF, Mattias 3.0.0): the
        folders settings.json holds now, and a language whose folders changed has its video index made again at its
        next use (`_videos`) — a folder you add while this run waits on an episode's video is looked in this run, never
        only at Connect's next start. Unchanged folders keep the run's index (its one re-list a run: S19). An
        unreadable settings.json keeps the folders the run had."""
        from app.connect import videos
        try:
            from app.cli import verbs
            now = verbs.settings()
        except Exception:
            log.warning("Connect couldn't read the video folders again; it keeps this run's", exc_info=True)
            return
        was = getattr(self, "_video_folders", None) or self.loaded
        made = getattr(self, "_video_index", {})
        for lang in [lang for lang in made if videos.configured(now, lang) != videos.configured(was, lang)]:
            del made[lang]
        self._video_folders = now

    def enabled(self):
        """Connect's switch as settings.json holds it now (read again at every look and before each job): off, or
        a file that can't be read, stops the run. 3.0 (P3.3 C1): D29's switch (`logic.automation`) off stops it too —
        no automatic mining with the automation off (the one gate, `settings_manager.connect_on`: P4.1 row 4.1.1)."""
        from app import settings_manager
        from app.cli import verbs
        try:
            return settings_manager.connect_on(verbs.settings())
        except Exception:
            return False

    def paused(self):
        """Mado-PZ: Anki Miner's circle paused at the bar (settings.json now: asked at each step boundary and, during a
        job, every second by its watch): the run stops there and a job under way is cut resumably (`_stopped`), its
        jobs kept in the ledger for the next start. The file is read again only when it changed (its size and time);
        one that can't be read is no pause (`enabled` says)."""
        return self.circle_paused("miner")

    def circle_paused(self, circle):
        """Kantan-G: is `circle` (a `settings_manager.PAUSABLE` name) paused at the bar, settings.json as it is now —
        read again only when it changed (its size and time; one read for every circle). A file that can't be read is
        no pause."""
        from app import path_utils, settings_manager
        from app.cli import verbs
        try:
            st = os.stat(path_utils.get_settings_path())
            stamp = (st.st_mtime_ns, st.st_size)
        except OSError:
            stamp = None
        held = getattr(self, "_paused_seen", None)
        if stamp is None or held is None or held[0] != stamp:
            try:
                held = self._paused_seen = (stamp, settings_manager.paused(verbs.settings()))
            except Exception:                   # unreadable now (held by another program): asked again next time,
                return circle in (held[1] if held is not None else ())     # the last pause read kept meanwhile
        return circle in held[1]

    def settle(self):
        """The run's last step: its pending AnkiWeb sync, waited for. PRESS-WAIT: a kick since the run's last look at
        its wake mark ends the wait at once, with nothing stopping Connect now (`_stop`): the next Connect, started by
        that mark (`connect_verbs._loop`), mines what was pressed on the settings as they are then, and its own
        `settle` sends the one sync (pending in the sync rule's state). -> was it kicked so, by the end?"""
        from app.connect import kick
        with kick.Ear(self._woken, lambda: _stop(self) is None) as ear:
            if _circle_paused(self, "anki"):    # Kantan-G: Anki's circle paused — the pending sync stays pending (S2:
                log.info("Connect: Anki's circle is paused: its pending AnkiWeb sync waits")    # Anki's close carries it)
                return ear.is_set()
            from app.cli.verbs import _session
            session = _session(self.loaded)
            if session is not None and not ear.is_set():
                session.settle(self.url, self.loaded, cancel=ear, sleep=ear.wait)
            return ear.is_set()

    # --- the library --------------------------------------------------------------------------------------- #
    def _store(self, lang):
        from app.connect import library
        store = library.open_store(lang)
        if store is None:
            raise Needs("no-store", "Surasura's library isn't ready for Connect: open Surasura once.", whole=True)
        return store

    def consume(self, lang, ledger):
        """The inbox and the level raise's look (P2.1, P2.2), as `connect --consume-only` reads them -> True: a
        pre-studied episode's new words wait for the list a Generate is writing (look again)."""
        from app import locks
        from app.cli import connect_verbs
        from app.connect import inbox, library
        store = library.open_store(lang)
        if store is None:
            return
        with store:
            connect_verbs._store_write(lambda: inbox.consume(store, lang, ledger), WAIT_S)
            got = connect_verbs._level(store, lang, self.loaded, held=self.prestudied_only(lang))
        return bool(got and got.get("marks_wait")) and locks.in_use("results")

    def unread(self, lang):
        """PRESS-WAIT: does the store hold an event or an ask Connect hasn't read (`connect_verbs._pending`)?"""
        from app.cli import connect_verbs
        return connect_verbs._pending(lang)

    def made_words(self, lang, job):
        """SWAP-KEEP dup-b: the words the job's pick counts as made, read now (`library.made_words_for`, one store read)."""
        from app.connect import library
        with self._open(lang) as store:
            return library.made_words_for(store, job)

    def _open(self, lang):
        """The language's store for a read or write the loop can't do without -> the store; a store busy past the
        store's own wait → Wait (looked at again); none to write (JSON mode, read-only, damaged) → Needs."""
        from app import library_store
        from app.connect import library
        from app.path_utils import get_data_path
        store = library.open_store(lang)
        if store is not None:
            return store
        mode, reason = library_store.check_mode(lang, get_data_path(lang), busy_wait=0.0)
        if mode == "store" or reason == "busy":
            raise Wait(LIBRARY_BUSY)
        raise Needs("no-store", "Surasura's library can't be written just now, so Connect can't make cards. Open "
                                "Surasura to see why.", whole=True)

    def mine_line(self, lang):
        from app.connect import library
        with self._open(lang) as store:
            return library.mine_line(store)

    def store_id(self, lang):
        from app.connect import library
        with self._open(lang) as store:
            return library.store_id(store)

    def waiting_items(self, lang, item_ids):
        """Alpha 4 M1 / A4M1-3 (was P4.1's K67 `text_only`): of `item_ids`, those Anki Miner can't mine yet ->
        {item id: kind} by `library.waits_for` (books and texts by their file's type, in one store read; audio by
        their title's type, and only while no video is found for it — a video podcast is mined as before, review
        A2-1); an audio item whose video lookup can't answer now is UNKNOWN (neither set aside nor queued again); a
        busy store → None (nothing moves: the next look asks again, round 2 R2-1)."""
        from app.connect import library
        try:
            store = self._open(lang)
        except (Wait, Needs):
            return None
        out, audio = {}, []
        with store:
            for i in item_ids:
                item = store.item(i) or {}
                kind = library.waits_for(item, library.media_of(store, item))
                if kind == "audio":
                    audio.append(i)
                elif kind:
                    out[i] = kind
        for i in audio:
            try:
                if self.video(lang, {"item_id": i, "language": lang}) is None:
                    out[i] = "audio"
            except (Wait, Needs):
                out[i] = UNKNOWN            # can't be told now: left as it is (round 2 R2-1)
        return out

    def mines(self, lang, kind):
        """Alpha 4 M1 / A4M1-3: can Connect make cards from `kind` ("books", "audio") now — this Surasura knows its ask
        and the Anki Miner its setup record last found names it (`anki_miner.mines`)? No record yet: no."""
        from app.connect import anki_miner
        return anki_miner.mines_now(kind)

    def source(self, lang, job):
        """TAGS-118: (the show's name, its place) the job's episode gives the cards' source tags
        (`library.source`, `runfile.card_tags`: first-met + sentence); None when the store can't say (busy, no such
        item): the cards then carry no source tag, never a wrong one."""
        from app.connect import library
        try:
            store = self._open(lang)
        except (Wait, Needs):
            return None
        try:
            with store:
                return library.source(store, job["item_id"])
        except Exception:               # round 2 B8: a store that can't be read here never fails the mining
            return None

    def watched(self, lang, job):
        """Laptop round 8 #49: is the job's episode one Connect makes no new cards from on its own (`level.watched_out`:
        marked watched, while 3.0's rule holds)? A busy store -> False (the job goes on as before)."""
        try:
            store = self._open(lang)
        except (Wait, Needs):
            return False
        with store:
            item = store.item(job["item_id"]) or {}
        from app.connect import level
        return level.watched_out(item)

    def prestudied_only(self, lang):
        """PRESTUDIED-MINE: *Mine only episodes I've pre-studied* on (`settings_manager.prestudied_only`) — the run's
        steps read settings.json as it is now (`live`, as the cap: a switch turned off reaches a waiting Connect)."""
        from app import settings_manager
        return settings_manager.prestudied_only(self._settings(lang) if self.live else self.loaded)

    hold_waiting = False    # PRESTUDY-NEW: set by `_job` for the job under way (its pick holds the waiting words)

    def seen_since(self, lang, job, ledger):
        """PRESTUDY-NEW (`_held_seen`): the words of the job's episode stepped onto while it was open (owed) get their
        top-up."""
        from app.connect import level
        with self._open(lang) as store:
            return level.top_up_seen(store, ledger, lang, [job["item_id"]])

    def prestudied(self, lang, item_id):
        """PRESTUDIED-MINE: is the episode marked pre-studied (the journey's end card or a press: `Store.prestudied_marks`,
        one id through the index on the marked rows)? A busy store raises its Wait (`_open`, or the read's own)."""
        from app import library_store
        with self._open(lang) as store:
            try:
                return item_id in store.prestudied_marks([item_id])
            except (library_store.StoreBusy, sqlite3.OperationalError):
                raise Wait(LIBRARY_BUSY) from None

    def in_current(self, lang, item_id):
        """Michi-EO: is a show's earlier part still in Current (`inbox.in_current`)? A busy store -> None (kept: the
        next look asks again)."""
        try:
            store = self._open(lang)
        except (Wait, Needs):
            return None
        with store:
            return inbox.in_current(store, item_id)

    def _read_once(self, lang, job):
        """DSA-CONNECT 2: (the item's pairing, its row), both read in one open, once while `_reads_once` is on
        (`_step_reads`): Best's borrows asked each other episode's pairing, row and title 4–5 times a pick step, each
        a store open. The mine and fit steps read again."""
        key = (lang, job["item_id"])
        if key not in self._step_reads:
            from app.connect import library
            with self._open(lang) as store:
                self._step_reads[key] = (library.pairing_of(store, job["item_id"]), store.item(job["item_id"]))
        return self._step_reads[key]

    def title(self, lang, job):
        try:
            if getattr(self, "_step_reads", None) is not None:   # (a stand-in borrowing the method has none)
                item = self._read_once(lang, job)[1] or {}
            else:
                with self._open(lang) as store:
                    item = store.item(job["item_id"]) or {}
        except (Wait, Needs):
            return None                     # a title only names the episode in a message
        entry = item.get("entry") or {}
        return entry.get("title") or (os.path.basename(item.get("rel_path") or "") or None)

    def book_part(self, lang, job):
        """`library.book_part` of the job's item; None for another kind, or while the library can't be read (a name only:
        never what stops a failed job's line)."""
        from app.connect import library
        try:
            with self._open(lang) as store:
                return library.book_part(store, job["item_id"])
        except Exception:
            return None

    def pairing(self, lang, job):
        """The item's pairing; a busy store is a Wait, never "no pairing" (adversary P2.4-A #10)."""
        if getattr(self, "_step_reads", None) is not None:   # (a stand-in borrowing the method has none)
            return self._read_once(lang, job)[0]
        from app.connect import library
        with self._open(lang) as store:
            return library.pairing_of(store, job["item_id"])

    def heard(self, lang, job):
        """Hato-SP: was the item's text made from its video's audio by another tool (`library.heard`)? A busy
        store is a Wait."""
        from app.connect import library
        with self._open(lang) as store:
            return library.heard(store, job["item_id"])

    def reading(self, lang, job):
        """Z-9: (the file Anki Miner reads, the EPUB or None) when the job's item is a book or a text
        (`library.waits_for`), else None (`connect.reading.source`: the EPUB a part was cut from, else the item's own
        text). A busy store is a Wait. Kura-TX: a part of a book 2.x split into `.txt` parts is read as itself, its
        book the parts' joined `.txt` (`library.split_book`), which stands where an EPUB's path stands — joined after
        the store is let go (review S3: `_held` only around its reads)."""
        from app.connect import library, reading
        split = None
        with _held():
            with self._open(lang) as store:
                item = store.item(job["item_id"]) or {}
                if library.waits_for(item) != "books":
                    return None
                pairing = library.pairing_of(store, job["item_id"])
            path = self.subtitle(lang, job)
            if not path:
                return None
            found, book = reading.source(path, pairing)
            if book is None and str(found).lower().endswith(".txt"):
                with self._open(lang) as store:
                    split = store.split_book(job["item_id"])
        if split is not None:
            book = library.join_book(split, lang)
        return reading.as_text(found, self.run_dir(job), lang), book

    def subtitle(self, lang, job):
        from app.path_utils import get_data_path
        if getattr(self, "_step_reads", None) is not None:   # (a stand-in borrowing the method has none)
            item = self._read_once(lang, job)[1]
        else:
            with self._open(lang) as store:
                item = store.item(job["item_id"])
        if item is None:
            return None
        return os.path.join(get_data_path(lang), *str(item["rel_path"]).replace("\\", "/").split("/"))

    def video(self, lang, job):
        """The episode's video on this computer: hato's pairing names it; else a video beside the subtitle with its
        name; else one beside the original it was copied from (K21: a folder's or + Add's origin, `beside_origin`);
        else the video index (P2.5 row 2.5.8, G1.3-12: the paired videos' folders and the ones you added — by
        name, and size when the pairing gives one). None when there's none, or only a cloud placeholder (never
        opened, RD-S1)."""
        with _held():                       # the store's two reads, one open; the disk is looked at after
            pairing = self.pairing(lang, job) or {}
            named = pairing.get("video_path")
            paired = isinstance(named, str) and bool(named)
            subtitle = None if paired else self.subtitle(lang, job)
        from app.connect import videos
        was = lambda: self.moved_videos(lang, job)      # noqa: E731  (D5: read only once its own video is gone)
        if paired:                          # the index is made (and listed) only once the named path isn't on disk
            return paired_video(pairing, lambda names, size: self._videos(lang).find(names, size), was=was)
        if not subtitle:
            return None
        names = videos.names_for(subtitle)
        origin = origin_of(pairing)
        if origin:
            names += videos.names_for(origin)   # a copy renamed `name (2)` in Library/: the original's name finds it
        moved = moved_video(was()) if pairing.get("producer") == "source" else None    # a source record's own
        return beside(subtitle) or beside_origin(pairing) or moved or self._videos(lang).find(
            names, of=(subtitle, origin), title=lambda: self._show_videos(lang, job).title) or \
            self._episode_video(lang, job, subtitle, origin)

    def _episode_video(self, lang, job, subtitle, origin):
        """#809: a video named otherwise, by the `SxxEyy` the subtitle's name writes (`videos.Index.episode`: the one
        in the show's own folders) — the show's known videos read only for such a name. None otherwise."""
        from app.episode_names import season_episode
        if season_episode(subtitle) is None and (not origin or season_episode(origin) is None):
            return None
        show = self._show_videos(lang, job)
        return self._videos(lang).episode(subtitle, origin, show.title, show.known)[0]

    def _show_videos(self, lang, job):
        """The job's episode's show (`library.show_videos`). A busy store is a Wait."""
        from app.connect import library
        with self._open(lang) as store:
            return library.show_videos(store, job["item_id"])

    def online(self, lang, job):
        """Michi-YT: the online title the job's episode is (its item a YouTube or bilibili.tv transcript) ->
        `online.of`'s {"site", "url", "names"}, else None. A busy store is a Wait."""
        from app.connect import online
        with _held():
            item = row_of(self, lang, job["item_id"]) or {}
            if not online.is_online(item):
                return None
            pairing = self.pairing(lang, job)
        return online.of(lang, item, pairing)

    def download(self, lang, job, web, on_progress=None):
        """Michi-YT (Sonic 2026-11-07): the online title's video and its captions, fetched by Anki Miner (`online.fetch`)
        into Connect's own folder for this job -> (video, subtitle); kept for the job while this run works on it (a
        pick again after a profile change fetches nothing); None when Anki Miner isn't installed. The YouTube risk tick
        (`youtube_risk_acknowledged`, the downloader's own) is its yes. Raises Needs (`online.KIND`: the language's
        trouble `standing`, else the episode's, with its title), Wait (an update staged mid-download: it ended, the
        video goes), `stopping.Stopped` (your *Stop*: Anki Miner ended within a second)."""
        from app.cli import verbs
        from app.cli.contract import CliError
        from app.connect import anki_miner, online
        kept = getattr(self, "_fetched", {}).get(str(job["id"]))
        if kept and all(_on_disk(p) for p in kept):
            return kept
        # ONLINE-LINE: one fetch a title — the video another job of it brought down in this run (`_drop_online`)
        got, source, first = getattr(self, "_fetched_item", {}).get((lang, job["item_id"])) or ((), None, None)
        if got and all(_on_disk(p) for p in got):
            self._keep_fetched(lang, job, got, source, first)
            return got
        if web.get("site") in online.BROWSER_SITES:     # never fetched (DRM): its words picked from its own cues
            with _held():
                with self._open(lang) as store:
                    rel = str((store.item(job["item_id"]) or {}).get("rel_path") or "")
            srt = browser.subtitle(job["id"], os.path.join(path_utils.get_data_path(lang), *rel.split("/"))) \
                if rel else None
            if srt is None:
                raise Needs(online.KIND, BROWSER_NO_CUES, once=True)
            return srt, srt                 # (the pick reads a file as its video: the subtitle stands in, never cut)

        def own(say):
            title = self.title(lang, job)
            return Needs(online.KIND, f"{title}: {say}" if title else say, once=True)
        if web.get("site") == online.BILIBILI_COM:      # (BILIBILI s2) its own tick and sign-in, never YouTube's
            return self._download_bilibili(lang, job, web, on_progress, own)
        if web.get("site") != "youtube":    # bilibili.tv: never fetched, whatever YouTube's tick
            raise own(online.BILIBILI)
        if self._settings(lang).get("youtube_risk_acknowledged") is not True:
            raise Needs(online.KIND, online.NOT_TICKED, standing=True)
        held = getattr(self, "_online_trouble", {}).get(lang)
        if held:                            # review S4: offline / a bot check this run: no other fetch tried
            raise Needs(online.KIND, held, standing=True)
        if not web.get("url"):
            raise own(online.NO_LINK)
        miner = anki_miner.find(self.loaded)
        if miner is None:
            return None
        try:
            setup = verbs._anki_miner_setup(self.loaded, lang, self.run_dir(job), held=self._anki_miner_held(lang))
        except CliError as e:
            raise _wait_or_needs(e, None, self.url) from None
        if setup is None:
            return None
        if "Z-8" not in anki_miner.features(setup[0]):
            raise Needs(online.KIND, online.NO_FETCH, standing=True)
        heard = None
        if web.get("heard") and str(job["id"]) not in getattr(self, "_not_heard", set()):
            # (Michi-YT3) its words heard at arrival: the video fetched with YouTube's captions (ignored), its subtitle
            # the heard words its sidecar keeps — never transcribed again; a block gone meanwhile: YT2's path
            with _held():
                with self._open(lang) as store:
                    rel = str((store.item(job["item_id"]) or {}).get("rel_path") or "")
            heard = online.heard_srt(lang, rel, job["id"]) if rel else None
        source = online.CAPTIONS if heard else self._subtitle_source(lang, web, miner, setup[1], job["id"])
        staged = []

        def should_end():
            if self.update_staged():
                staged.append(True)
                return True
            return False
        try:
            # (Michi-YT3) a fetch that hears its video takes the computer's one speech-model turn first
            turn = anki_miner.speech_turn("Connect's video", lambda: stopping.pressed() or should_end()) \
                if source == online.TRANSCRIBE else contextlib.nullcontext()
            try:
                with turn:
                    got = online.fetch(miner, setup[1], lang, job["id"], web["url"], on_progress=on_progress,
                                       should_end=should_end,
                                       source=online.CAPTIONS if source == online.NOT_LARGE else source)
            except locks.Cancelled:
                raise stopping.Stopped() from None
        except stopping.Stopped:
            if staged:
                raise Wait(STOPPED_FOR_UPDATE, look=False) from None
            raise
        except online.Trouble as t:
            if source == online.TRANSCRIBE and t.say in (online.NO_SPEECH, online.NOT_HEARD):
                # its speech model gone since it was asked (refused before anything downloaded), or it heard
                # nothing: YouTube's captions after all (said once) — the model asked about again only later
                if t.say == online.NO_SPEECH:
                    anki_miner._SPEECH.pop((miner, lang, setup[1]), None)
                    self._no_speech = dict(getattr(self, "_no_speech", {}), **{lang: time.monotonic()})
                else:
                    self._not_heard = getattr(self, "_not_heard", set()) | {str(job["id"])}
                return self.download(lang, job, web, on_progress)
            if youtube_hold.soon(t.say) and t.say not in (online.TURNED_AWAY, online.LIMITED):
                # (HOLD-WHY s3, Sonic 2026-12-18: "they should have the ability to try again soon anyway") a video's own
                # wait or the session limit's hour, its end noted, ends by itself: the episode looks again while
                # Connect runs (its 2-minute look; `fetch` asks YouTube nothing until the wait is over), never parked
                # for the next start. Its end not noted (the record unwritable: review s3 S1) — parked as before, so
                # no look asks YouTube again
                raise Wait(t.say) from None
            if t.standing:
                if t.say in online.HELD or youtube_hold.is_words(t.say):    # offline, a bot check (its hold,
                    # Yt-B), no room: no other fetch this run (review r2 S1)
                    self._online_trouble = dict(getattr(self, "_online_trouble", {}), **{lang: t.say})
                raise Needs(online.KIND, t.say, standing=True) from None
            raise own(t.say) from None
        except anki_miner.AnkiMinerError as e:
            _drop_held(self._anki_miner_held(lang))
            raise _miner_wait_or_needs(e, self.url) from None
        if heard:
            got = (got[0], heard) if os.path.isfile(heard) else got     # (gone with a drop meanwhile: its captions)
            source = online.HEARD_TEXT if got[1] == heard else online.CAPTIONS
        self._keep_fetched(lang, job, got, source)
        return got

    def _keep_fetched(self, lang, job, got, source, first=None):
        """The video `got` kept for the job, and for the title's other jobs of this run (ONLINE-LINE). `first`: the job
        that fetched it (its folder: `drop_online`), this one by default."""
        jid = str(job["id"])
        self._fetched = dict(getattr(self, "_fetched", {}), **{jid: got})
        self._fetched_item = {**getattr(self, "_fetched_item", {}), (lang, job["item_id"]): (got, source, first or job["id"])}
        self.fetched_with = dict(getattr(self, "fetched_with", {}), **{jid: source})

    def _download_bilibili(self, lang, job, web, on_progress, own):
        """BILIBILI s2 (Plan B, the lead 2026-12-08): a bilibili.com title's video and its subtitle, by the YouTube
        downloader's own yt-dlp signed in as the learner chose (`online.fetch_bilibili`; Anki Miner's `fetch` takes
        YouTube links only), joined by Anki Miner's own bundled ffmpeg (`clips._binaries`) -> (video, subtitle), kept for
        the job as YouTube's; None when Anki Miner isn't installed. bilibili's own tick and a sign-in are its yes, never
        YouTube's tick; its standing trouble stops its other fetches this run, never YouTube's (and YouTube's never it)."""
        from app.connect import anki_miner, clips, online
        settings = self._settings(lang)
        if settings.get("bilibili_risk_acknowledged") is not True:
            raise Needs(online.KIND, online.BILIBILI_NOT_TICKED, standing=True)
        login = str(settings.get("bilibili_cookies") or "").strip()
        if not login:
            raise Needs(online.KIND, online.BILIBILI_NO_LOGIN, standing=True)
        key = (lang, online.BILIBILI_COM)
        held = getattr(self, "_online_trouble", {}).get(key)
        if held:
            raise Needs(online.KIND, held, standing=True)
        if not web.get("url"):
            raise own(online.NO_LINK)
        miner = anki_miner.find(self.loaded)
        if miner is None:
            return None
        found = clips._binaries(miner)
        if found is None:
            raise own(online.BILIBILI_NO_FFMPEG)
        staged = []

        def should_end():
            if self.update_staged():
                staged.append(True)
                return True
            return False
        try:
            got = online.fetch_bilibili(lang, job["id"], web["url"], login, os.path.dirname(found[0]),
                                        on_progress=on_progress, should_end=should_end)
        except stopping.Stopped:
            if staged:
                raise Wait(STOPPED_FOR_UPDATE, look=False) from None
            raise
        except online.Trouble as t:
            if t.standing:                  # (a sign-in, offline, its hold, no room: every other video meets it)
                self._online_trouble = {**getattr(self, "_online_trouble", {}), key: t.say}
                raise Needs(online.KIND, t.say, standing=True) from None
            raise own(t.say) from None
        self._keep_fetched(lang, job, got, online.SITE_CAPTIONS)
        return got

    def _subtitle_source(self, lang, web, miner, profile, job_id):
        """Michi-YT2 (based on Mattias's #455): Anki Miner's `youtube_subtitle_source` for this video ->
        `online.subtitle_source` — TRANSCRIBE for YouTube's own speech recognition — only while Anki Miner has a
        speech model (`anki_miner.speech_ready`: one it has, never a download — `fetch` downloads none, and nothing
        here asks for one); without one, CAPTIONS (`fetched_with`: `_download`'s one note). Never a wait (review r1
        S4): Anki Miner not answering the question is CAPTIONS too; so is a video it heard nothing in this run, and
        a refusal for the model is kept as long as `speech_ready`'s own no (`SPEECH_NO_S`).
        Michi-YT5 (Sonic 2026-11-15): in `online.LARGE_ONLY`'s languages, only while that model is a large one
        (`anki_miner.listens_large`, from the profile's settings export this run read); a small one, medium or one
        not known -> `online.NOT_LARGE` (fetched with CAPTIONS, never the no-model note)."""
        from app.connect import anki_miner, online
        source = online.subtitle_source(web)
        if source != online.TRANSCRIBE or str(job_id) in getattr(self, "_not_heard", set()):
            return online.CAPTIONS
        refused = getattr(self, "_no_speech", {}).get(lang)
        if refused is not None and time.monotonic() - refused < anki_miner.SPEECH_NO_S:
            return online.CAPTIONS
        def export():
            held = self._anki_miner_held(lang).get("set")
            return held[3] if held else None
        # (Michi-YT3) the one gate, shared with the downloader's arrival: a speech model there, large for LARGE_ONLY
        return online.can_hear(miner, lang, profile, lambda: _speech_ready(self, lang, miner, profile), export)

    def drop_browser(self, job):
        """Netflix / Disney+: the job's folder of Ukai's clips gone, its recordings kept for ▶ (`browser.drop`)."""
        browser.drop(job["id"], language=job.get("language"))

    def drop_online(self, job):
        """Michi-YT: the job's downloaded video gone (`online.drop`), and forgotten."""
        from app.connect import online
        getattr(self, "_fetched", {}).pop(str(job["id"]), None)
        shared = getattr(self, "_fetched_item", {}).pop((job.get("language"), job["item_id"]), None)
        if shared is not None:              # ONLINE-LINE: every job of the title had it, in the folder of the one that fetched it
            self._fetched = {k: got for k, got in self._fetched.items() if got != shared[0]}
            if str(shared[2]) != str(job["id"]):
                online.drop(shared[2])
        online.drop(job["id"])

    def sweep_online(self):
        from app.connect import online
        self._fetched, self._fetched_item = {}, {}
        online.sweep()

    def audio(self, lang, job):
        """Z-16 (Michi-AB A1, PROVISIONAL): the audio file an episode with no video is cut from -> (path, None); else
        (None, the wait line for an audio item — `NO_AUDIO`, `SEVERAL_FILES`, `NO_TEXT` — or None for any other item:
        its *No video*). One rule: an audiobook's own item is cut from its record's one file while its transcript is
        its text (`library.audiobook_file`; several files: `SEVERAL_FILES`, A5; no text of its own: `NO_TEXT`), never
        from a file looked for beside anything (its origin is its own first file: review AB-2); any other item from an
        audio file with the subtitle's own name beside it, or beside the file it was copied from (`beside` /
        `beside_origin`, the audio extensions) — only when the item is audio (`library.waits_for`: an audiobook's or
        a podcast's title) or that file is an audiobook's the library knows (one subtitle per audio file): an anime
        episode whose video is gone is never mined from an audio file beside it (review AB-3). A cloud placeholder is
        never one (`_on_disk`)."""
        from app.audiobooks import AUDIO_EXTENSIONS
        from app.connect import library
        with _held():                       # the store's reads, one open; the disk is looked at after
            pairing = self.pairing(lang, job) or {}
            subtitle = self.subtitle(lang, job)
            with self._open(lang) as store:
                item = store.item(job["item_id"]) or {}
                heard = library.waits_for(item, library.media_of(store, item)) == "audio"
                own = library.audiobook_file(store, job["item_id"])
                known = library.audiobook_files(store) if own is None and not heard else None
        if own is not None:
            path, n = own
            if path:
                return (path, None) if _on_disk(path) else (None, NO_AUDIO)
            return None, (SEVERAL_FILES.format(n=n) if n > 1 else NO_TEXT)
        found = (beside(subtitle, AUDIO_EXTENSIONS) if subtitle else None) or \
            beside_origin(pairing, AUDIO_EXTENSIONS)
        if found and (heard or os.path.normcase(os.path.abspath(found)) in known):
            return found, None
        return None, (NO_AUDIO if heard else None)

    def moved_videos(self, lang, job):
        """D5 (MV-A5): (path, size) of the videos the item's origins marked moved named (`library.moved_videos`);
        () with no store to read (nothing marked there). A busy store is a Wait."""
        from app.connect import library
        try:
            store = self._open(lang)
        except Needs:
            return ()
        with store:
            return library.moved_videos(store, job["item_id"])

    def video_moved(self, lang, job):
        """MV-2: the folder this episode's video left (`video_left`), asked once `video` found none -> it, or None."""
        from app.connect import library
        with _held():
            pairing = self.pairing(lang, job) or {}
            try:
                store = self._open(lang)
            except Needs:
                return None
            with store:
                root = library.moved_of(store, job["item_id"], pairing).root
        return video_left(pairing, root)

    def _videos(self, lang):
        """The language's video index, refreshed once a run, the first time a video is missing (S19: only folders
        whose time moved are listed again). The folders the store reads as sources (SRC M1: the ones on) are indexed
        as the folders you added are, as deep: a subtitle in `Show/Subs/` finds `Show/ep.mkv`, and a video that came
        after its subtitle is found by name. A source offline keeps what it last listed (the index's own rule)."""
        from app.connect import videos
        made = getattr(self, "_video_index", {})
        if lang not in made:
            with self._open(lang) as store:
                # (the folders you added read again at a videos kick: Michi-VF)
                shallow, deep, sources = videos.places(store, getattr(self, "_video_folders", None) or self.loaded)
            index = videos.Index(lang)
            index.refresh(shallow, deep, sources=sources)
            made[lang] = index
            self._video_index = made
        return made[lang]

    def record(self, lang, job, made, mined_at, batch, moved=()):
        """The mining's one store write (receipt + made words): a busy store is looked at again, one that can't be
        written is Needs you — the job never goes on without its record (G1.3-4 reads it). `moved`: a swap job's
        cards rewritten in place, taken out of the item they were first made from (`record_batch`)."""
        from app import library_store
        from app.connect import library
        with self._open(lang) as store:
            try:
                library.record_batch(store, job["item_id"], made, mined_at, batch, moved=moved)
            except library_store.StoreBusy:
                raise Wait(LIBRARY_BUSY) from None
            except library_store.StoreReadOnly:
                raise Needs("no-store", "Surasura's library can't be written just now, so Connect can't record the "
                                        "cards it made. Open Surasura to see why.", whole=True) from None

    # --- Anki and its tools -------------------------------------------------------------------------------- #
    def blocked(self, lang):
        """The one reason Connect can't touch Anki now, or None: on battery first, then the session's (Anki closed,
        busy, another profile, no profile named yet, you reviewing — the session records the first one Anki names
        as Connect's, laptop round 5 #22)."""
        from app.connect import power
        if os.environ.get("SURASURA_NO_ANKI_SYNC"):     # the test suites, a developer's run: Anki is never reached
            return Wait(ANKI_OFF, look=False)
        if power.on_battery():
            return ON_BATTERY
        if _generate_first():
            return GENERATE_FIRST
        return self.session_blocked(lang)

    def generate_waits(self):
        """GEN-YIELD: a Generate the window holds for Connect's next episode boundary (its mark), or one running on a
        gentle PC (GENERATE_FIRST's own look) -> True. Asked between two episodes and in the pause; never raises."""
        return _generate_mark() or _generate_first()

    def gap_line(self):
        """REST-TURN: what the mark `generate_waits` read stands for: the rest's turn (its verb, `gentle.REST_VERB`), else
        a Generate. A holder that can't be read is a Generate's. Never raises."""
        try:
            from app import locks
            from app.services import gentle
            if not _generate_first() and (locks.read_holder(gentle.GENERATE_WAITS) or {}).get("verb") == gentle.REST_VERB:
                return REST_FIRST
        except Exception:
            pass
        return GENERATE_FIRST

    def session_blocked(self, lang):
        """The session's reason alone (Anki closed, busy, another profile, none named yet, you reviewing), or None —
        what still holds a job carrying an ask on battery (M-3)."""
        from app.connect import anki_session
        if os.environ.get("SURASURA_NO_ANKI_SYNC"):
            return Wait(ANKI_OFF, look=False)
        return anki_session.waiting(self.url, self.loaded)

    def anki_free(self):
        """SOONER-CARDS: may Connect read and write Anki now? The pause's question (`_AnkiFree`)."""
        from app.connect import anki_session
        return not os.environ.get("SURASURA_NO_ANKI_SYNC") and anki_session.free(self.url, self.loaded)

    def on_battery(self):
        from app.connect import power
        return power.on_battery()

    def card_sound(self, lang, ledger, should_stop):
        """AUDIO-FILL: Card sound's automatic pass (`card_sound.auto`) — settings.json read now, and the AI voice's
        switch again between two sentences (switched off in the window, it stops). The AI voice starts only while
        the PC is quiet (`_cpu_busy`: asked once, the window scheduler's own line). The cards it wrote: the session's sync
        clock, as any new write (S3)."""
        from app import settings_manager
        from app.connect import card_sound

        def fresh():
            try:
                return settings_manager.load_settings(strict=True)
            except Exception:
                return {}                       # unreadable now: read as off (nothing made)
        settings = fresh()
        busy = _cpu_busy()
        got = card_sound.auto(settings, lang, ledger, steps=self, should_stop=should_stop, ai_hold=busy,
                              ai_stop=lambda: bool(should_stop() or not card_sound._voice_on(fresh(), lang)))
        if got.get("id"):                   # the run's Undo is Card sound's (`card_sound.last_run`)
            log.info("Connect: sound added to %d cards (%d by the AI voice) (%s)",
                     got.get("real", 0) + got.get("swapped", 0) + got.get("ai", 0), got.get("ai", 0), lang)
            self.after_write(lang)
        return got

    def after_write(self, lang):
        """New cards made: the session's sync clock (S3; P2.3's rule), then the Anki backlog read again, so the
        window's count of new cards follows within its 3 s look (laptop round 5 #27: whoever adds cards reads the
        backlog after) — never fatal."""
        from app.cli import verbs
        from app.connect import anki_session
        try:
            anki_session.after_write(self.loaded, True)
        except Exception:
            log.exception("Connect couldn't note its write for Anki's sync")
        try:
            verbs._backlog_read(self.loaded, lang, after_cards=True)
        except Exception:
            log.exception("Connect couldn't read Anki's new cards again")

    def miner_found(self):
        from app.connect import anki_miner
        return anki_miner.find(self.loaded) is not None

    def tag_names(self, lang, note_ids):
        """The names' tag Anki didn't take after a batch, added now under Anki's write lock (never while you
        review)."""
        from app import anki_connect, locks
        from app.connect import runfile
        try:
            held = anki_connect.writer("Connect's name tags", wait=WAIT_S)
        except locks.Busy:
            raise Wait(WRITER_BUSY, resume="filling") from None
        with held:
            try:
                if anki_connect.reviewing(self.url):
                    raise Wait(REVIEWING, resume="filling")
                anki_connect.invoke("addTags", self.url, notes=list(note_ids), tags=runfile.NAME_TAG)
            except anki_connect.AnkiError as e:
                raise _anki_wait(self.url, "filling", e) from None

    def prepare(self, lang, ledger):
        """Once a run, per language: the session's sync, one known-sync, then the plan's verdict (P3.3,
        `replan.current`): a Generate first only when the plan can't serve the library as it stands (a changed file,
        no plan, another engine, a lowered level: "first"); known words, new files alone (P4.1 C5) or a level raise
        ("after"): marked, the Generate runs once mining is done (`generate_after`, F11); only the order moved
        ("no"): no Generate at all."""
        from app.cli import verbs
        from app.cli.contract import CliError
        from app.connect import anki_session
        holds = verbs._results_language()
        if WAIT_FOR_OTHER_LIST and holds and holds != lang:
            raise Wait(OTHER_LIST.format(LANGUAGE_NAMES.get(holds, holds)))
        ns = SimpleNamespace(lang=lang, wait=WAIT_S, full=False, force=False)
        if _circle_paused(self, "anki"):
            # Kantan-G: Anki's circle paused — no session sync, no known-words sync (mining's own writes still sync
            # first, S1: a write never goes over a review made on the phone); the words known so far are the run's
            log.info("Connect: Anki's circle is paused: no session or known-words sync this run (%s)", lang)
        else:
            anki_session.begin(self.url, self.loaded)
            try:
                verbs.known_sync(ns)
            except CliError as e:
                if e.code in ("anki-closed", "anki-busy", "busy", "settings-unreadable"):
                    raise (_anki_wait(self.url) if e.code == "anki-closed" else Wait(e.message)) from None
                raise Needs("known-sync", e.message) from None
        got = self.current(lang, fresh=True)        # after the known-sync: its new words are part of the verdict
        if got.generate == "first":
            if _circle_paused(self, "surasura"):    # Kantan-G: ス paused — the episodes wait for its resume
                raise Wait(GENERATE_PAUSED, look=False)
            self._generate(ns, "Generate didn't finish, so your cards wait for a current list.", ledger)
            got = self.current(lang, fresh=True)
        if got.generate == "after":
            self._after[lang] = got.reason
        else:
            self._after.pop(lang, None)
        self._serves(lang, got)
        from app.connect import sentences
        sentences.read_ahead(lang)          # the sentence choice at level >= 1: the table's head + the dates, now
        self._shelved = set()
        try:
            self.notes_gone(lang)
            self.shelf_session(lang, ledger)
        except ImportError:                 # Junban isn't installed: no shelf, named (S10)
            self._say(lang, SHELF_NO_JUNBAN)
        except Exception:                   # never a reason not to mine: looked at again next run
            log.exception("Connect's shelf look or deleted-notes check didn't finish")

    def _generate(self, ns, say, ledger=None):
        """`surasura-cli generate` in this process: a moment's state (another Generate, settings.json caught
        mid-save) is a Wait, anything else *Needs you* with its log (E29). P4.1 row 4.1.7 (F9): `ledger`'s
        `generating:<lang>` mark is set while it runs and cleared however it ends — the status line's *Connect is
        updating your list*."""
        from app.cli import verbs
        from app.cli.contract import CliError
        anki_miner.retire_worker()
        _updating(ledger, ns.lang, True)
        try:
            return verbs.generate(ns)
        except CliError as e:
            if e.code in ("busy", "settings-unreadable"):     # exit 3: a moment's state, looked at again
                raise Wait(e.message) from None
            raise Needs("generate", f"{say} {e.message}") from None
        finally:
            _updating(ledger, ns.lang, False)

    def _settings(self, lang):
        """settings.json as it is now, for `lang` (the analyzer's argv is built from it), else this run's."""
        from app.cli import verbs
        try:
            loaded = verbs.settings()
        except Exception:
            loaded = self.loaded
        return dict(loaded, target_language=lang)

    def current(self, lang, fresh=False):
        """P3.3: the plan this run mines and orders from (`replan.current`), kept for the run and read again when
        the store's order or pins, the plan file or the run stamp moved since (`replan.key`: a move mid-run is
        re-planned before the next pick or re-order), or the settings the verdict reads (`replan.settings_key`: the
        band lowered with the window closed is read again, never ordered from the old plan: #4, H10). A busy store is
        a Wait; none to read is Needs (`_open`). A key that can't be read counts as moved: `replan.current`'s guarded
        read answers (review H9)."""
        from app.connect import replan
        kept = self._current.get(lang)
        settings = self._settings(lang)
        with self._open(lang) as store:
            if kept is not None and not fresh:
                try:
                    same = (replan.key(store) == kept.key
                            and replan.settings_key(settings, lang) == kept.settings_key)
                except Exception:
                    same = False
                if same:
                    return kept
            got = replan.current(lang, settings, store, previous=kept)
        self._current[lang] = got
        return got

    def _plan_now(self, lang):
        """`current`; a busy store is a Wait (the pick, the shelf and the re-order wait and look again, as every
        busy-store read does: review H8); None only when there is no store to read (Needs: they read the list as
        today, never worse)."""
        try:
            return self.current(lang)
        except Needs:
            return None

    def generate_after(self, lang, ledger):
        """F11: the Generate a plan marked "after" owes, once this run's mining is done -> True when it ran (the
        plan read again from its new list), False when none was owed. Raises Wait / Needs from the Generate (mining
        already done: only the list's refresh waits). The Generate going through is what counts: a plan that can't
        be read again just now (a busy store) is the follow-up's to read (review H5)."""
        if lang in self._after and _circle_paused(self, "surasura"):
            raise Wait(GENERATE_PAUSED, look=False)     # Kantan-G: ス paused — owed, as a Generate that waits is
        why = self._after.pop(lang, None)
        if why is None:
            return False
        log.info("Connect: Generate after mining (%s): %s", lang, why)
        self._generate(SimpleNamespace(lang=lang, wait=WAIT_S, full=False, force=False),
                       "Generate didn't finish after its cards were made: your list catches up at the next one.",
                       ledger)
        if "new-files" in str(why).split(","):
            # Kantan-MO: the episodes this run mined before this Generate get the words it newly lists (`level`)
            with ledger.transaction():
                ledger.mark_new_files(lang, self._began)
        try:
            self._serves(lang, self.current(lang, fresh=True))
        except (Wait, Needs) as e:
            log.info("Connect: the plan after the Generate is read at the follow-up (%s): %s", lang, e)
        return True

    def _serves(self, lang, got):
        """The run's plan, read fresh (prepare's, the Generate after mining's): does the engine serve it (`_served`;
        #4)? None of it -> the re-order reads the list as today (stand-aside, coverage)."""
        if got is not None and got.result is not None:
            self._served.add(lang)
        else:
            self._served.discard(lang)

    # --- P2.4 Part B: the cap, the shelf, media names, deleted cards ------------------------------------------- #
    def _anki(self):
        from app.connect import shelf
        return shelf.AnkiConnectAnki(self.url)

    def cap(self, lang=None):
        """`connect_backlog_cap` for `lang` — one cap per language (Sonic 2026-10-08, P2.4-B-SD4 changed; charter D31):
        a number is every language's cap, `{lang: n}` each its own (300 for one it doesn't name); 0: no cap; not a
        number: the default (review B #1) — `settings_values.cap_of`, Settings' own reading. The run's steps (`live`)
        read settings.json as it is now (`_settings`), so a cap raised in Settings reaches a Connect already waiting
        at the old one (laptop round 7 #42); a test's steps read the dict they were handed."""
        from app.connect.settings_values import cap_of
        loaded = self._settings(lang) if self.live else self.loaded
        return cap_of(loaded.get("connect_backlog_cap", 300), lang)

    def waiting_count(self, lang):
        """The cards waiting in Anki for `lang` that count toward the cap (the bottom bar's count stays every note):
        every new, unsuspended note in the decks you chose for it plus Connect's own, wherever they are
        (`anki_sync.backlog_query(decks, connect=True)`, laptop round 7 #41, Sonic's B3-2 A), of which count (Kantan-MO,
        the mining model — ADVERSARY.md F3, F22; Sonic 2026-11-21):
        - **Connect's own** whose word is on your list (Kyou-SH: Junban's own off-list test, `anki_match.lookup` over
          the list's keys, `_listed_keys`) — any of them with *Cards for every new word* on — and a pinned show's always;
        - **yours** made since Connect's first card (a note id is its creation time) or carrying your own tag
          (`junban_own_tag`, Junban's *yours*, P1.4-1) whose word is on your list: your backlog from before Connect
          never blocks it.
        No list to read -> every waiting note counts, as before. A suspended card isn't waiting. One cap per language
        (D31): Connect's notes count only those this language's store made (the tag spans every language; review r2
        #2). Decks read as settings.json holds them now (`live`). Each counted card's place in the study order is kept
        for `slides_in` (the cap's window)."""
        from app import anki_connect, anki_match, anki_sync, settings_manager
        from app.connect import shelf
        loaded = self._settings(lang) if self.live else self.loaded
        decks = list((loaded.get("anki_sync_decks") or {}).get(lang) or [])
        self._window = dict(getattr(self, "_window", {}), **{lang: None})
        with self._open(lang) as store:
            made = shelf.made_notes(store)
            pinned = shelf.pinned_items(store)
        try:
            notes = set(anki_connect.find_notes(self.url, anki_sync.backlog_query(decks))) if decks else set()
            notes |= set(anki_connect.find_notes(self.url, anki_sync.backlog_query([], connect=True))) & set(made)
        except anki_connect.AnkiError as e:
            raise _anki_wait(self.url, "mining", e) from None
        keys = self._listed_keys(lang, loaded)
        if not keys:
            self._seen_waiting(lang, notes, made, pinned, notes)
            return len(notes)
        first = min(made) if made else None             # Connect's first card (F22): yours count from it
        theirs = sorted(n for n in notes if n not in made)
        try:
            read = self._note_words(lang, theirs, loaded, tags=True)
        except anki_connect.AnkiError as e:
            raise _anki_wait(self.url, "mining", e) from None
        own = str(loaded.get("junban_own_tag") or "").strip().lower()
        every = settings_manager.mine_mode(loaded, lang) == "unknown"     # (never while the word list decides)
        counted = []                    # (word, its episode | YOURS | PINNED): placed only at the cap (`slides_in`)
        ids = {}                        # Kyou-SH2: {note: (word, its place's item)} of the counted, for Tidy's look
        for n in notes:
            if n in made:
                item, word = made[n]
                if item in pinned:
                    counted.append((word, PINNED))
                    ids[n] = (word, PINNED)
                elif every or anki_match.lookup(word or "", keys, lang):
                    counted.append((word, item))
                    ids[n] = (word, item)
                continue
            word, tags = read.get(n, ("", ()))
            yours = (first is not None and n > first) or (bool(own) and any(
                str(t).lower() == own or str(t).lower().startswith(own + "::") for t in tags or ()))
            if yours and anki_match.lookup(word or "", keys, lang):
                counted.append((word, None if loaded.get("junban_order_all") is True else YOURS))
                ids[n] = (word, YOURS)
        self._window[lang] = counted
        self._seen_waiting(lang, notes, made, pinned, ids)
        return len(counted)

    def slides_in(self, lang, job, cap):
        """The cap's window (Kantan-MO, Sonic 2026-11-21: the next N cards count, and a higher word slides the lowest
        out): does `job`'s episode rank above the cap-th counted card in the study order (`waiting_count` read them
        just now)? Its rank (`_job_rank`): *As I'll meet it* — the episode's own place ahead of you; *By leverage* —
        the best place on the list of its episode's words Connect has no card for. Nothing to tell (no list, no
        episode file, a busy store) -> False: it waits, as before."""
        counted = (getattr(self, "_window", {}) or {}).get(lang)
        if not counted or len(counted) < cap:
            return False
        loaded = self._settings(lang) if self.live else self.loaded
        try:
            place = self._places(lang, loaded, self._listed_keys(lang, loaded))
            rank = self._job_rank(lang, job, loaded, place)
        except Exception as e:          # a busy store, an unreadable list: it waits, as before (never a failed run)
            log.info("Connect's cap: the window couldn't place job %s (%s): %s", job.get("id"), lang, e)
            return False
        if rank is None:
            return False
        floor = sorted(place(word, item) for word, item in counted)[cap - 1]
        return rank < floor

    def _job_rank(self, lang, job, loaded, place):
        """`job`'s place in the study order for the cap's window (`slides_in`), or None (nothing to tell)."""
        from app.connect import library
        if getattr(place, "by_item", False):            # As I'll meet it: the episode's own place ahead of you
            rank = place(None, job["item_id"], ahead_only=True)
            return None if rank >= OFF_LIST else rank
        file_words = self._file_words(lang)
        with self._open(lang) as store:
            item = store.item(job["item_id"]) or {}
            made = library.made_words_all(store)
        lemmas = file_words.get(os.path.basename(item.get("rel_path") or "")) or ()
        if job.get("source") in (level.BEST,) + level.TOP_UPS:
            # Kantan-SD: a Best job is placed by its own words, never by the other new words of the episode it borrows
            # a sentence from (often one you've watched); TOP-UP: a mined episode's top-up by the new words it names
            lemmas = {key[0] for key in job.get("words") or ()}
        best = min((place(lemma, None) for lemma in lemmas if lemma not in made), default=OFF_LIST)
        return None if best >= OFF_LIST else best

    def _places(self, lang, loaded, keys):
        """The study order as `place(word, item)` -> a number (lower: sooner) for the cap's window (Kantan-MO).
        *As I'll meet it* (`content`): a Connect card at its episode's place among the items still ahead of you
        (`library.ahead`); one from an episode behind you (watched, finished: its context already seen) first while its
        word is on your list (`keys`), last when it isn't — a finished show's rare words slide out first. *By leverage*
        (`priority`): the word's place on the list (`_list_order`, the pick's ranks), a word off it last. Either way
        yours (YOURS) and a pinned show's (PINNED) first; yours with *Your own cards: in your list's order* (`item`
        None) by the word's place on the list."""
        from app import anki_match, settings_manager
        if settings_manager.study_order(loaded) == "content":
            from app.connect import library
            with self._open(lang) as store:
                versions = getattr(store, "versions", None)
                tag = ("content", tuple(sorted((versions() or {}).items()))) if versions else None
                cached = getattr(self, "_ahead_of", {}).get(lang)
                if tag is not None and cached is not None and cached[0] == tag:
                    ahead = cached[1]           # S19: the order and pins as they were — walked once
                else:
                    ahead = {item: n for n, item in enumerate(library.ahead(store))}
                    if tag is not None:
                        self._ahead_of = dict(getattr(self, "_ahead_of", {}), **{lang: (tag, ahead)})

            def place(word, item, ahead_only=False):
                if item in (YOURS, PINNED):
                    return FRONT
                if item is None:
                    return FRONT
                if item in ahead:
                    return ahead[item]
                if ahead_only:
                    return OFF_LIST
                return FRONT if anki_match.lookup(word or "", keys, lang) else OFF_LIST
            place.by_item = True
            return place
        tag = (getattr(self, "_keys_of", {}).get(lang) or (None,))[0]
        cached = getattr(self, "_ranks_of", {}).get(lang)
        if tag is not None and cached is not None and cached[0] == tag:
            ranks = cached[1]                   # S19: the list `_plan_keys` keeps, ranked once
        else:
            ranks = {}
            for (word, _reading), n in sorted((self._list_order(lang) or {}).items(), key=lambda kv: kv[1]):
                if word:
                    ranks.setdefault(word, n)
                    if lang == "ja":
                        ranks.setdefault(anki_match.fold_kana(word), n)
            if tag is not None:
                self._ranks_of = dict(getattr(self, "_ranks_of", {}), **{lang: (tag, ranks)})

        def place(word, item, ahead_only=False):
            if item in (YOURS, PINNED):
                return FRONT
            hit = anki_match.lookup(word or "", ranks, lang)
            return ranks[hit] if hit else OFF_LIST
        return place

    def _file_words(self, lang):
        """The last Generate's `file_words.json` ({file name: [lemma]}) when results/ hold this language, else {} —
        read again only when the file changed (S19: `slides_in` asks at every job at the cap). Written atomically by
        the Generate (`analyzer._write_sidecars`), so read without the results lock."""
        from app.cli import verbs
        try:
            if verbs._results_language() != lang:
                return {}
            path = os.path.join(verbs._results_dir(), "file_words.json")
            st = os.stat(path)
        except (OSError, Exception):
            return {}
        stamp = (path, st.st_mtime_ns, st.st_size)
        cached = getattr(self, "_file_words_of", {}).get(lang)
        if cached is not None and cached[0] == stamp:
            return cached[1]
        try:
            with open(path, "r", encoding="utf-8") as f:
                words = json.load(f)
        except (OSError, ValueError):
            return {}
        words = words if isinstance(words, dict) else {}
        self._file_words_of = dict(getattr(self, "_file_words_of", {}), **{lang: (stamp, words)})
        return words

    def _seen_waiting(self, lang, notes, made, pinned, counted):
        """What the cap's count just read, kept for Tidy's look (Kyou-SH2: a quick check, no Anki call of its own):
        `counted` {note: (word, the item its place is read by — an episode, YOURS or PINNED)}, or the notes alone (no
        list: every note counts, none placed)."""
        counted = counted if isinstance(counted, dict) else {n: (None, YOURS) for n in counted}
        self._waiting_seen = dict(getattr(self, "_waiting_seen", {}),
                                  **{lang: (frozenset(notes), dict(made), frozenset(pinned), dict(counted))})

    def tidy(self, lang, ledger, now=False):
        """Kyou-SH2 (Sonic 2026-11-21): Tidy's look over what the cap's count read (`_seen_waiting`; `now`, your *Tidy
        now*: the count read again first) -> {"cards", "id"} when it tidied, else None. The pile: every card the count
        counted (the window and its overflow) + Connect's own waiting off your list + its cards on the old shelf;
        `tidy.choose` takes the lowest of Connect's own past the window — never yours, a pinned show's or an episode
        you asked for — past 1.5 × the cap (your press: past the cap). The study order's place: the cap's window's own
        (`_places`, Kantan-MO), a card the count didn't count (off your list, set aside) after every one it did.
        Raises what `tidy.run` raises."""
        from app.connect import library, shelf, tidy
        cap = self.cap(lang)
        if not cap:
            return None
        if now or lang not in getattr(self, "_waiting_seen", {}):
            self.waiting_count(lang)
        notes, made, pinned, counted = self._waiting_seen[lang]
        aside = set()
        if ledger.conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'shelf'").fetchone():
            aside = {int(n) for (n,) in ledger.conn.execute(
                "SELECT DISTINCT note_id FROM shelf WHERE language = ? AND back_at IS NULL", (lang,)) if int(n) in made}
        pile = set(counted) | {n for n in notes if n in made} | aside
        if not tidy.over(len(pile), cap, now):
            return None                     # the quick look: what the count read and the ledger, nothing more (S19)
        asked = {j["item_id"] for j in ledger.jobs(lang) if j.get("asked_at") and (
            j["state"] not in ENDED or (j.get("updated_at") or "") >= self._began)}
        with self._open(lang) as store:
            finished = shelf.finished_items(store, made)
        loaded = self._settings(lang) if self.live else self.loaded
        place = self._places(lang, loaded, self._listed_keys(lang, loaded))
        cards = []
        for n in pile:
            item, word = made.get(n, (None, None))
            mine = n in made and item not in pinned and item not in asked
            at = place(*counted[n]) if n in counted and n not in aside else OFF_LIST
            cards.append(tidy.Card(n, word, item, at if mine else FRONT, mine=mine, shelved=n in aside,
                                   finished=item in finished))
        chosen, need = tidy.candidates(cards, cap, now=now)
        if not chosen:
            return None
        from app.connect import fields
        done = tidy.run(tidy.AnkiConnectTidy(self.url, wait=0.0 if not now else 10.0), ledger, lang,
                        [c.note for c in chosen],
                        why=tidy.NOW if now else tidy.AUTO, open_store=lambda: library.open_store(lang), limit=need,
                        ours=fields.surasura_deck(loaded, lang))
        if done["deleted"]:
            self._say(lang, f"{len(done['deleted'])} waiting cards made for you were tidied away (copy kept: tidy "
                            f"{done['id']}).")
            self.after_write(lang)
        return {"cards": len(done["deleted"]), "id": done["id"]}

    def rename_tags(self, ledger):
        """TAGS-118: the cards' older source tags renamed, once (`tag_names.run`) -> its counts, or None."""
        from app.connect import library, tag_names
        got = tag_names.run(tag_names.AnkiTags(self.url), ledger, library.open_store)
        if got:
            log.info("Connect renamed the source tags of %s cards (%s added, %s taken off)", got["notes"],
                     got["added"], got["removed"])
        return got

    def finish_tidies(self, lang, ledger):
        """Kyou-SH2: a tidy (or its Undo) a kill left half-way, finished now: its cards home or its words freed."""
        from app.connect import library, tidy
        tidy.ensure(ledger)
        if not ledger.conn.execute("SELECT 1 FROM tidies WHERE language = ? AND state IN (?, ?) LIMIT 1",
                                   (lang, tidy.WRITING, tidy.RESTORING)).fetchone():
            return 0
        opener = lambda: library.open_store(lang)       # noqa: E731
        return tidy.finish_pending(tidy.AnkiConnectTidy(self.url, wait=0.0), ledger, lang, opener,
                                   then=lambda row, done: tidy.requeue(self, ledger, lang, done, self.loaded, opener))

    def _listed_keys(self, lang, loaded=None):
        """The cap's keys (Kantan-MO) -> {spelling: True} or a set of spellings, for `anki_match.lookup`: with *Your
        word list* choosing `lang`'s words (WHITELIST WL-3), the list's spellings read live (`word_list.live`: a word
        added counts at once, a word taken off stops at once), else — or while it can't be matched, or holds no word —
        the list Connect serves (`_plan_keys`), worked out either way (`_places` ranks by its tag). `loaded`: the
        caller's settings."""
        from app import settings_manager, word_list
        keys = self._plan_keys(lang)
        loaded = loaded if loaded is not None else (self._settings(lang) if self.live else self.loaded)
        if settings_manager.picks(loaded, lang) != "list":
            return keys
        try:
            got = word_list.live(lang, loaded)
        except (OSError, ValueError) as e:     # (asked again at the next look: one line, no traceback)
            log.warning("Connect's cap: the word list couldn't be read (%s); the list's rows count", e)
            return keys
        # (an emptied list: the plan's keys, as before WL-3 — its pick sends nothing)
        return (got.spellings if got is not None else None) or keys

    def _plan_keys(self, lang):
        """Junban's keys for the list Connect serves (`_list_order`: the re-plan's, else the last Generate's), each
        word and, for Japanese, its kana folded (`anki_match.build_index`'s fold), plus the last Generate's own index
        (`Orth`, `Forms`) when results/ hold this language -> {key: True}, or {} with no list to read. Built again
        only when the plan or the list's file changed (S19: `_full` asks before every job's pick)."""
        from app import anki_match
        got = self._plan_now(lang)
        listed = got.listed if got is not None else None
        path = held = None
        try:
            from app.cli import verbs
            held = verbs._results_language()
            path = os.path.join(verbs._results_dir(), verbs.PRIORITY_CSV)
            stamp = ((path, os.path.getmtime(path), os.path.getsize(path), held)
                     if (not held or held == lang) and os.path.exists(path) else None)
        except Exception:
            log.exception("Connect's cap: the list's file couldn't be looked at")
            stamp = None
        tag = (id(listed) if listed is not None else None, stamp)
        cached = getattr(self, "_keys_of", {}).get(lang)
        if cached is not None and cached[0] == tag:
            return cached[1]
        order = listed if listed is not None else (self._list_order(lang) or {})
        keys = {}
        for word, _reading in order:
            if word:
                keys[word] = True
                if lang == "ja":
                    keys.setdefault(anki_match.fold_kana(word), True)
        read = bool(keys)               # a list that couldn't be read just now (busy, mid-write) is asked again
        if keys and stamp is not None:
            index = anki_match.build_index(path, language=lang)     # an unreadable file is empty dicts, never raises
            if index.marks_of:
                keys = dict(index.marks_of, **keys)
            else:
                read = False
                log.warning("Connect's cap: the list's spellings couldn't be read just now; its words alone count")
        if read:                        # the review: a failed read is never kept until the file changes again
            self._keys_of = dict(getattr(self, "_keys_of", {}), **{lang: (tag, keys)})
        return keys

    def _note_words(self, lang, note_ids, loaded, tags=False):
        """{note id: its word} for your own waiting notes (Junban's own reading, `anki_match.target_word` with
        Junban's word fields) — {note id: (word, its tags)} with `tags` — each read from Anki once a run (S19: a
        note's word is kept by its id)."""
        cache = getattr(self, "_words_of", {}).setdefault(lang, {})
        self._words_of = dict(getattr(self, "_words_of", {}), **{lang: cache})
        unread = [n for n in note_ids if n not in cache]
        if unread:
            from app import anki_connect, anki_match
            overrides = (loaded or {}).get("junban_word_fields")
            overrides = overrides if isinstance(overrides, dict) else {}
            for at in range(0, len(unread), 500):
                for note in anki_connect.notes_info(self.url, unread[at:at + 500]):
                    if isinstance(note, dict) and isinstance(note.get("noteId"), int):
                        cache[note["noteId"]] = (anki_match.target_word(note, overrides, lang),
                                                 tuple(note.get("tags") or ()))
            for n in unread:
                cache.setdefault(n, ("", ()))
        if tags:
            return {n: cache.get(n, ("", ())) for n in note_ids}
        return {n: cache.get(n, ("", ()))[0] for n in note_ids}

    def _list_order(self, lang):
        """{(Word, Reading): place} in the list's own order (Junban's), or None: the re-plan's (P3.3) when the plan
        serves the library as it stands, else the last Generate's list."""
        from app.cli import verbs
        from app.cli.contract import CliError
        got = self._plan_now(lang)
        if got is not None and got.listed is not None:
            return got.listed
        try:
            return verbs._listed(SimpleNamespace(wait=WAIT_S), lang)
        except CliError:
            return None

    def shelve(self, lang, ledger, todo, count, cap):
        """The shelf's plan (a big gap only), shelved -> how many. A look that waits (you review, another writer, Anki
        gone) spends no try (review B #2, #3). No caller at the cap since Kyou-SH (Sonic 2026-11-20: Connect never
        suspends by itself); its shelf stays for the cards already on it (*Put back*, the swap-in)."""
        from app import anki_connect, locks
        from app.connect import shelf
        if lang in getattr(self, "_shelved", set()):
            return 0
        try:
            shelved = self._shelve(lang, ledger, todo, count, cap)
        except ImportError:                 # Junban isn't installed: the shelf is skipped and named (S10)
            self._shelved = getattr(self, "_shelved", set()) | {lang}
            self._say(lang, SHELF_NO_JUNBAN)
            return 0
        except shelf.Reviewing:
            raise Wait(REVIEWING, resume="mining") from None
        except locks.Busy:
            raise Wait(WRITER_BUSY, resume="mining") from None
        except anki_connect.AnkiError as e:
            raise _anki_wait(self.url, "mining", e) from None
        self._shelved = getattr(self, "_shelved", set()) | {lang}
        return shelved

    def shelf_tried(self, lang):
        """Has this run's shelf had its one try for `lang`?"""
        return lang in getattr(self, "_shelved", set())

    def _shelve(self, lang, ledger, todo, count, cap):
        from app.connect import shelf
        order = self._list_order(lang) or {}
        ranks = shelf.ranks(order)
        with self._open(lang) as store:
            made = shelf.made_notes(store)
            # never the cards of an episode you asked for (*Mine now*: mined past the cap, `held_by_cap`) — the shelf
            # taking them would undo your press (laptop round 7 #42, review r42 #2); the ledger keeps every ask
            pinned = shelf.pinned_items(store) | {j["item_id"] for j in ledger.jobs(lang)       # this run's asks
                                                  if j.get("asked_at") and (j["state"] not in ENDED
                                                                            or (j.get("updated_at") or "") >= self._began)}
            finished = shelf.finished_items(store, made)
            holder = self._top_words(lang, store)
        anki = self._anki()
        kept = shelf.kept(ledger)               # taken off the shelf by you: never shelved again (✅ P2.5-2)
        waiting = [c for c in shelf.cards(anki, shelf.WAITING_QUERY, made) if c.card_id not in kept]
        for card in waiting:
            card.rank = ranks.get(card.word, shelf.NOT_LISTED)
        needed = [ranks.get(w["word"], shelf.NOT_LISTED) for w in todo]
        chosen = shelf.plan(waiting, needed, cap, count, pinned, holder, finished)
        if not chosen:
            return 0
        if len(chosen) < count + len(needed) - cap:
            # the count holds your own new cards too (B3-2 A), the shelf takes only Connect's: shelving that can't
            # bring the batch under the cap suspends cards for nothing (review r2 #3) — nothing is shelved
            self._say(lang, f"the shelf can't make room: {count} cards wait, {len(chosen)} of the cards made for you could go.")
            return 0
        run = shelf.shelve(anki, ledger, lang, chosen, "the cap: less relevant than the top 20's next words")
        self._say(lang, f"{len(chosen)} waiting cards made for you went to the shelf (suspended in Anki, tagged "
                        f"{shelf.SHELF_TAG}; restore point {run}).")
        return len(chosen)

    def _say(self, lang, line):
        log.info("Connect's shelf (%s): %s", lang, line)
        self.said = getattr(self, "said", {})
        self.said.setdefault(lang, []).append(line)

    def shelf_session(self, lang, ledger):
        """Once a run: a shelved card you un-suspended loses its tag; a shelved word the top 20 needs comes back."""
        from app.connect import shelf
        anki = self._anki()
        shelf.tidy(anki, ledger)
        with self._open(lang) as store:
            made = shelf.made_notes(store)
            finished = shelf.finished_items(store, made)
            holder = self._top_words(lang, store)
        shelved = shelf.cards(anki, f"{shelf.SHELVED_QUERY} is:suspended", made)
        back = [c for c in shelved if c.word in holder]
        if back:
            done = shelf.bring_back(anki, ledger, lang, back, finished, holder.get)
            self._say(lang, f"{done['back']} shelved cards came back: the top 20 needs their words again.")

    def _top_words(self, lang, store):
        """{word: the top-20 item that holds it} — the swap-in brings these back and the shelf never takes them
        (adversary B #5): the list's words per file (`file_words.json`), by each line item's file name."""
        from app.cli import connect_verbs
        from app.connect import library
        line = library.mine_line(store)
        names = {i: os.path.basename((store.item(i) or {}).get("rel_path") or "") for i in line}
        read = connect_verbs._read_list(lang)
        file_words = (read[2] if read else {}) or {}
        holder = {}
        for item in line:
            for word in file_words.get(names.get(item), ()) or ():
                holder.setdefault(word, item)
        return holder

    def finish_undos(self, lang, ledger):
        """An *Undo this batch* a kill left half-way (recorded before Anki was written) finished now (P2.5, intent
        keeper #4): its gone notes' words freed, the job `undone`."""
        if not ledger.pending_undos(lang):
            return 0
        from app.connect import library, undo
        return undo.finish_pending(undo.AnkiConnectUndo(self.url), ledger, lang, lambda: library.open_store(lang))

    def notes_gone(self, lang):
        """Row 2.4.14: the store's note ids (yours and Connect's) checked against Anki once a run; the gone ones
        told to the store (`Store.notes_gone`, L3.3), never those of an Anki profile left (`_gone_here`). Nothing when Anki doesn't answer, when it is open on another
        profile now (known-sync and Generate ran since the run's first look), or when every one of 10 or more notes
        reads as gone (another collection answering, never a learner's day: logged, looked at again next run;
        adversary L3.3 wiring #4). Once a run per language (`prepare`'s, or `run`'s for a language with nothing to
        mine): a look Anki didn't answer is asked again."""
        if lang in self._gone_looked:
            return []
        from app.connect import anki_session, library, setup, shelf
        with self._open(lang) as store:
            ids = library.note_ids(store)
        anki = self._anki()
        profile = setup.anki_profile()
        gone = shelf.gone_notes(anki, ids)
        if gone and anki_session.waiting(self.url, self.loaded) is not None:
            return []                       # another profile now: nothing marked, asked again (never `looked`)
        if profile:
            if setup.anki_profile() != profile:
                return []                   # the learner chose another one meanwhile: asked again
            gone = self._gone_here(lang, profile, gone)
            if gone is None:
                return []                   # not kept: nothing marked, asked again next run
        if gone and len(gone) == len(ids) >= ALL_GONE_MIN:
            log.warning("Connect's deleted-card check: Anki has none of the %d notes the library holds; nothing "
                        "marked gone", len(ids))
            gone = []
        if gone and not self._ask_why(lang, gone, anki):
            return []                       # not remembered: nothing marked, asked again next run (Kyou-DW)
        if gone:
            with self._open(lang) as store:
                library.notes_gone(store, gone)
        self._gone_looked.add(lang)         # only once the look is done: one that raised is asked again
        self._keep_old(lang)
        return gone

    def _gone_here(self, lang, profile, gone):
        """ANKI-PROFILE: `gone` without the notes of a profile the learner left — a card made there isn't in this
        one, and nobody deleted it. The first look in another profile than the last look's keeps every note it lacks
        as *elsewhere* (`Ledger.keep_elsewhere`: one of them found later, imported here, is a note like any other
        again). No look kept yet: the profile changed before this version only when Connect made a card before it
        began working here. -> a list, or None when it couldn't be kept (logged)."""
        from app.connect import setup
        from app.connect.ledger import Ledger
        try:
            with Ledger() as ledger:
                kept = ledger.notes_elsewhere(lang)
                if kept is None:
                    since = setup.profile_since_ms()
                    moved = bool(gone and since and ledger.made_before(since))
                    elsewhere = {n for n in gone if n < since} if moved else set()
                else:
                    elsewhere = set(gone) if kept[0] != profile else kept[1] & set(gone)
                if kept != (profile, elsewhere):
                    ledger.keep_elsewhere(lang, profile, elsewhere)
            return [n for n in gone if n not in elsewhere]
        except Exception:
            log.warning("Connect couldn't keep which cards are in another Anki profile; it looks again next run",
                        exc_info=True)
            return None

    def _ask_why(self, lang, gone, anki=None):
        """Kyou-DW: the look's gone notes remembered as deleted by you (`deleted.seen`: *Needs you* asks why), before
        the store forgets them -> False when they couldn't be (logged: the look marks nothing and asks again next run,
        so no delete goes unasked). `anki`: the look's own, for a Swap's old card (RR-FIX)."""
        try:
            from app.connect import deleted
            deleted.seen(lang, gone, anki=anki)
            return True
        except Exception:
            log.warning("Connect couldn't keep the cards you deleted to ask why; it looks again next run",
                        exc_info=True)
            return False

    def _keep_old(self, lang):
        """Kyou-DW: once ever, the deletes from before it asked (`deleted.keep_old`: the store's deleted words).
        Never a reason for the look to fail (logged; tried again next run)."""
        try:
            from app.connect import deleted
            with self._open(lang) as store:
                deleted.keep_old(lang, store)
        except (Wait, Needs):
            log.info("Connect's store was busy: the deletes from before it asked are kept next run")
        except Exception:
            log.warning("Connect couldn't keep the deletes from before it asked; it tries next run", exc_info=True)

    def name_media(self, lang, job, picked, lines):
        """P2.4-4: the batch's clip and picture renamed by the line (`media_names.rename`). The field mapping is this
        run's, else the job's own settings export (a run after a kill: review B #4); Anki busy or gone -> a Wait
        (review B #2); some of its actions failed -> that episode's own wait (R2-1)."""
        from app import anki_connect, locks
        from app.connect import media_names
        fields = self.media_fields(lang, job, picked)
        if not lines or not fields:
            return None
        key = self._media_key(lang, job)
        try:
            return media_names.rename(media_names.AnkiConnectMedia(self.url), lines, key, fields.get("audio"),
                                      fields.get("picture"))
        except media_names.Reviewing:
            raise Wait(REVIEWING, resume="mining") from None
        except locks.Busy:
            raise Wait(WRITER_BUSY, resume="mining") from None
        except media_names.Partial:         # the rest is done: that episode's own wait, finished at the next look (R2-1)
            raise Wait(ANKI_SLOW, resume="mining") from None
        except anki_connect.AnkiError as e:
            raise _anki_wait(self.url, "mining", e) from None

    def lead_lines(self, lang, job, made):
        """KNOWN-SMALL: the dots a book's sentence starts with (……職人を呼べ。) put back on its card: Anki Miner gives them to
        the sentence before, and the card holds the line as the page shows it. `made`: [(note id, the dots, the line)].
        A card that has them, or says something else by now, is left as it is; the waits are `name_media`'s."""
        from app import anki_connect, locks
        from app.connect import book_units, media_names
        fields = getattr(self._job_mapping(job), "fields", None) or self._export_fields(lang, job)
        names = [fields[role] for role in LINE_ROLES if fields.get(role)]
        if not made or not names:
            return
        media = media_names.AnkiConnectMedia(self.url)
        try:
            with media.writer("Connect's sentences"):
                notes = {n.get("noteId"): n.get("fields") or {} for n in media.notes([m[0] for m in made])
                         if isinstance(n, dict)}
                points = [(note, book_units.led_fields({name: (notes.get(note, {}).get(name) or {}).get("value")
                                                        for name in names}, names, led, line)) for note, led, line in made]
                points = [p for p in points if p[1]]
                if points and media.reviewing():
                    raise Wait(REVIEWING, resume="mining")
                if not all(ok for ok, _answer in media.many("point", points)):
                    raise Wait(ANKI_SLOW, resume="mining")
        except locks.Busy:
            raise Wait(WRITER_BUSY, resume="mining") from None
        except anki_connect.AnkiError as e:
            raise _anki_wait(self.url, "mining", e) from None

    def media_fields(self, lang, job, picked):
        """{role: field} of the media the job's cards are set to have ("audio" the clip, "picture"): the fields mapped
        for them — this run's mapping, else the job's own settings export (a run after a kill: review B #4); none
        mapped, none expected. A book: {} (Z-9: no clip; its picture is the book's cover). An audio episode: its clip
        alone (Z-16: its picture is the audio's cover, one file for every card — never renamed per line, review AB-4).
        `name_media` renames these; the mine step's MEDIA-EXPECTED check wants them."""
        if picked.get("reading"):
            return {}
        from app.connect.anki_miner import is_audio
        fields = getattr(self._job_mapping(job), "fields", None) or self._export_fields(lang, job)
        roles = ("audio",) if is_audio(picked.get("video")) else ("audio", "picture")
        return {role: fields[role] for role in roles if fields.get(role)}

    def note_media(self, lang, job, picked, ids):
        """MEDIA-EXPECTED: {note id: the media its fields carry ("audio", "picture")} of `ids`, one `notesInfo`; Anki
        busy or gone: {} (logged: those cards are trusted, as before)."""
        from app import anki_connect
        from app.connect import media_names
        fields = self.media_fields(lang, job, picked)
        try:
            notes = media_names.AnkiConnectMedia(self.url).notes(ids)
        except anki_connect.AnkiError:
            log.warning("Connect couldn't read the media of %d new cards", len(ids), exc_info=True)
            return {}
        return {n["noteId"]: media_names.carried(n, fields) for n in notes
                if isinstance(n, dict) and n.get("noteId") is not None}

    def drop_notes(self, lang, ids):
        """MEDIA-EXPECTED: Connect's own just-made notes deleted, under Anki's writer and never while you review
        (K88, as Undo's) — a Wait otherwise, nothing deleted."""
        from app import anki_connect, locks
        try:
            with anki_connect.writer("Connect's cards without their media", wait=10.0):
                if anki_connect.reviewing(self.url):
                    raise Wait(REVIEWING, resume="mining")
                anki_connect.invoke("deleteNotes", self.url, notes=[int(n) for n in ids])
        except locks.Busy:
            raise Wait(WRITER_BUSY, resume="mining") from None
        except anki_connect.AnkiError as e:
            raise _anki_wait(self.url, "mining", e) from None
        log.info("Connect: deleted %d new cards that came without their media", len(ids))

    def _media_key(self, lang, job):
        """The episode's key its media are named by (`media_names`): hato's `content_key`, else the item's own."""
        key = (self.pairing(lang, job) or {}).get("content_key")
        if not key:
            with self._open(lang) as store:
                key = (store.item(job["item_id"]) or {}).get("rel_key") or f"item-{job['item_id']}"
        return key

    def _job_mapping(self, job):
        """The field mapping this run's `mine` set — only for the job it mined; another job (resumed with nothing left
        to mine) reads its own settings export (adversary B #16)."""
        if getattr(self, "_mapping_job", None) != job.get("id"):
            return None
        return getattr(self, "_mapping", None)

    def _export_fields(self, lang, job):
        """{role: field} from the settings export Anki Miner wrote in the job's run folder, or {}."""
        from app.connect import fields
        try:
            with open(os.path.join(self.run_dir(job), "settings-export.json"), encoding="utf-8") as f:
                return dict(fields.from_export(json.load(f), lang).fields)
        except Exception:
            return {}

    def _anki_miner_held(self, lang):
        """This run's set of Anki Miner look-ups for `lang` (version answer, profile id, field mapping, export: filled
        by `verbs._anki_miner_setup`), handed to the pick and the mine step so an episode starts Anki Miner for `check`
        and `mine` alone (row 25). Emptied by any failure of Anki Miner or of the look-ups, and read again once 15
        minutes old (`verbs.SETUP_FOR_S`)."""
        return self._anki_miner_sets.setdefault(lang, {})

    def run_dir(self, job):
        from app.cli.verbs import _connect_folder
        return os.path.join(_connect_folder(), "runs", _tag(job))

    def part_book(self, lang, job, epub):
        """Michi-BK: the copy of `epub` holding the job's part (`reading.part_book`, Hon's record from the pairing),
        written at the book's one place in Connect's folder (`books/<the EPUB's path, hashed>/<its name>`: one cover in
        Anki for the whole book, one copy on disk a book) -> its path, or None: the whole EPUB, as before — logged, and
        never a reason not to mine. A busy store is a Wait."""
        import hashlib
        from app.cli.verbs import _connect_folder
        from app.connect import reading
        record = reading.chapter(self.pairing(lang, job))
        if record is None:
            return None
        key = hashlib.sha1(os.path.normcase(os.path.abspath(epub)).encode("utf-8")).hexdigest()[:12]
        try:
            named, why = reading.part_book(epub, record, os.path.join(_connect_folder(), "books", key))
        except Exception as e:
            named, why = None, f"{type(e).__name__}: {e}"
        if named is None:
            log.info("Connect: job %s reads the whole book %s (%s)", job["id"], os.path.basename(epub), why)
        return named

    def pick(self, lang, job, video, reading=None, subtitle=None):
        """`subtitle` (Michi-YT): the file the words are picked from instead of the library's (an online title's own
        captions, fetched with its video: the transcript keeps whole seconds only)."""
        from app.cli import verbs
        from app.cli.contract import CliError
        from app.connect import library
        given = subtitle
        # DSA-CONNECT (G6): one pick context a job (`verbs.pick`'s `context`) — an episode's own pick starts it, the
        # picks `_borrow` makes for that job (`only`) read it; any other pick, and any failure, starts again
        borrow = bool(job.get("only")) and self._pick_context.get("job") == str(job["id"])
        # DSA-CONNECT 2: a borrow's made words and plan are its job's, read by the episode's own pick in this step
        kept = self._pick_context.get(STORE_READS) if borrow else None
        with _held():                       # the store's reads, one open; never around `verbs.pick` (Anki Miner)
            subtitle = given or self.subtitle(lang, job)
            waiting = None
            if kept is not None:
                made, got, waiting = kept
            else:
                with self._open(lang) as store:      # every word Connect ever made, or no pick at all
                    made = library.made_words_for(store, job)   # P4.1: an asked job makes a deleted card again (N15)
                    if getattr(self, "hold_waiting", False):     # PRESTUDY-NEW: one indexed read a held pick
                        waiting = frozenset(k for keys in store.prestudy_waiting().values() for k in keys)
                # P3.3: the re-plan's ranks (a move served), else the list's (None) — its look at the store's versions
                # in the same open; a re-plan when something moved is the engine's (sub-second, no tokenizer, no Anki)
                got = self._plan_now(lang)
        if subtitle is None or not os.path.isfile(subtitle):
            raise Needs("no-subtitle", "An episode's subtitle isn't in Surasura's library any more.")
        if not borrow:
            self._pick_context = {}
        part = None
        if reading is not None and str(reading).lower().endswith(".epub"):     # CARD-SENT: a part's own documents
            from app.connect import reading as reading_file
            part = (reading_file.chapter(self.pairing(lang, job)) or {}).get("hrefs")
        ns = SimpleNamespace(lang=lang, file=subtitle, video=video, reading=reading, words=None, job=str(job["id"]),
                             part=part,
                             waiting=waiting,       # PRESTUDY-NEW: held while *Mine only … pre-studied* holds the job
                             own_captions=given is not None and str(job["id"]) in getattr(self, "_fetched", {}),   # ONLINE-LINE
                             wait=WAIT_S, made=made, listed=got.listed if got is not None else None,
                             held=self._anki_miner_held(lang),
                             unsure=self.unsure(job, subtitle) if reading is None else [],   # Tsu-U
                             # Kantan-SD 6 (`_borrow`): another episode's line for these words only, its cleaned
                             # copy in a folder of its own inside the job's
                             only=job.get("only"), aside=f"from-{job['item_id']}" if job.get("only") else None,
                             context=self._pick_context)
        try:
            out = verbs.pick(ns)
        except CliError as e:
            _drop_held(ns.held)             # row 25: read again after any failure
            self._pick_context = {}
            holds = verbs._results_language() if e.code == "not-set-up" else None
            if WAIT_FOR_OTHER_LIST and holds and holds != lang:     # you Generated another language meanwhile
                raise Wait(OTHER_LIST.format(LANGUAGE_NAMES.get(holds, holds))) from None
            raise _wait_or_needs(e, None, self.url) from None
        except Exception:
            self._pick_context = {}         # (the next pick reads everything again)
            raise
        if not borrow:
            self._pick_context[STORE_READS] = (made, got, waiting)
        miner = out.get("anki_miner") or {}
        return {"words": out.get("words") or [], "file": subtitle, "subtitle": out.get("subtitle"),
                "profile": miner.get("profile"), "anki_miner": miner.get("app"),
                "absent": out.get("skipped") == "anki miner absent",
                "not_offered": out.get("not_offered") or []}        # Kantan-MA: why the rest get no card

    on_listening = None     # Tsu-W: `_fit`'s callback for the job being checked (the row's *Listening…*), else None

    def fit(self, lang, job, pairing, video, subtitle):
        """-> (verdict, who, why, offset): `subtitle` is the library's copy (hato's sha256 is checked on it);
        `connect_trust_timing` (off by default; read from settings.json as it is now, so a switch turned mid-run counts
        for the next episode) mines an episode nothing here can check at its own times. An audio file's subtitle is
        spot-checked by listening (AB-Q5, `_spot`) while Anki Miner can, before anything else is asked. A video with no
        subtitle track inside is heard by tsubasa through Anki Miner's speech files (Tsu-W, `fit_check.speech_setup`:
        a Japanese library only), `on_listening()` called as it starts. A video found timed is then listened to where
        Anki Miner already can (`fit_check.heard`, `_spot_video`)."""
        from app.connect import anki_miner
        settings = self._settings(lang)
        trust = settings.get("connect_trust_timing") is True
        spot = None
        if not trust and anki_miner.is_audio(video) and anki_miner.can_now(anki_miner.SPOT_CHECK):
            spot = lambda: self._spot(lang, job, video, subtitle)      # noqa: E731
        answer = fit_check.fit(pairing, video, subtitle, trust=trust, spot=spot,
                               speech=fit_check.speech_setup(lang, settings), listening=self.on_listening)
        if trust or anki_miner.is_audio(video) or not anki_miner.can_now(anki_miner.SPOT_CHECK):
            return answer
        by = []                 # Michi-T1: the verdict was its release's (another episode heard): said so
        heard = fit_check.heard(answer, video,
                                lambda offset: self._heard(lang, job, video, subtitle, offset, settings, by))
        if by and heard[1] == "spot-check":
            return heard[0], heard[1], fit_check.SPOT_RELEASE_NOT_SAID, heard[3]
        return heard

    def _heard(self, lang, job, video, subtitle, offset, settings, by=None):
        """Michi-T1: `fit_check.heard`'s answer for a timed video, which never waits (Sonic 2026-11-17: mining runs
        extremely quickly). Its release's kept verdict (`lineup.release_key`), or its own; none yet → None (mined as
        before) and its release heard beside the mining (`_ahead`), first in line: the episodes after it get the
        answer. *Check every episode's audio first* (`EVERY_EPISODE`, off by default) listens to each episode before its
        mining, as #498 did (`_spot_video`)."""
        from app.connect import lineup
        if settings.get(EVERY_EPISODE) is True:
            return self._spot_video(lang, job, video, subtitle, offset)
        kept = lineup.spot_kept(lineup.spot_key(video, subtitle, offset))
        if kept in (lineup.MATCHED, lineup.NOT_MATCHED):
            return kept
        kept = lineup.release_kept(lineup.release_key(video))
        if kept in (lineup.MATCHED, lineup.NOT_MATCHED):
            if by is not None:
                by.append(kept)
            return kept
        self._hear_release(lang, job, video, subtitle, offset, first=True)
        return None

    def _hear_release(self, lang, job, video, subtitle, offset, first=False):
        """Hear `video`'s release beside the mining (once a release: queued or running, never again) -> None. Anki
        Miner and its profile are this fit's (the pick's look-ups, row 25), else the last fit's of `lang`: `_peek` has
        none of its own; none → nothing heard (the mine step says what Anki Miner needs itself)."""
        from app.connect import lineup
        key = lineup.release_key(video)
        if key is None or self._ahead.running(key):
            return
        if lineup.answer() == "no" or lineup.look(lineup.SPEECH).get("status") == lineup.RUNNING:
            return                                      # *Not now*, or its download running: nothing to hear with
        found = None
        if job is not None:
            try:
                found = self._miner_profile(lang, job)
            except (Wait, Needs):
                found = None
            if found is not None:
                self._heard_with[lang] = found
        else:
            found = self._heard_with.get(lang)
        if found is None:
            return
        miner, profile = found
        self._ahead.want(key, lambda: self._spot_release(lang, job, video, subtitle, offset, miner, profile, key),
                         first=first)

    def _spot_release(self, lang, job, video, subtitle, offset, miner, profile, key):
        """`_ahead`'s check of one release (its thread): heard as `_spot_video` hears an episode; a verdict is kept
        for the release too (the episode's own is kept by `lineup.spot_check`)."""
        from app.connect import lineup
        got = self._listen(lang, job or {}, video, subtitle, offset, miner, profile)
        if got in (lineup.MATCHED, lineup.NOT_MATCHED):
            lineup.keep_release(key, got, video, subtitle, offset)
            log.info("Connect: %s's release heard beside the mining: %s", os.path.basename(video), got)
        return got

    def listen_ahead(self, lang, jobs):
        """Michi-T1: the releases of `jobs` (the next in line, this one first) heard beside the mining, in their
        order, after the one a fit asked for (`_heard`). Never while you trust your subtitles' timing, every episode
        is heard first (`EVERY_EPISODE`), or Anki Miner can't cut and hear (`SPOT_CHECK`). Their look-ups are
        `_peek`'s, on the check's own thread: nothing here waits."""
        from app.connect import anki_miner
        settings = self._settings(lang)
        if settings.get("connect_trust_timing") is True or settings.get(EVERY_EPISODE) is True:
            return
        if lang not in self._heard_with or not anki_miner.can_now(anki_miner.SPOT_CHECK):
            return
        fresh = [dict(j) for j in jobs if j.get("id") not in self._peeked]
        if fresh:
            self._peeked.update(j.get("id") for j in fresh)
            self._ahead.want(("peek", lang, tuple(j.get("id") for j in fresh)), lambda: self._peek(lang, fresh))

    def _peek(self, lang, jobs):
        """`listen_ahead`'s look-ups (the check's thread; the store read on its own handle): each job whose subtitle
        is timed to its video without tsubasa — hato's verdict or the video's own track (no shift to find: 0.0) — and
        whose video is where its pairing says or beside its subtitle, its release heard (`_hear_release`). Any other
        (tsubasa's shift, a book, an online title, a video looked for in the index) is heard from its own fit."""
        from app.connect import lineup
        if self.on_battery():
            for job in jobs:                            # on battery only your asks mine: each heard from its fit
                self._peeked.discard(job.get("id"))
            return
        for n, job in enumerate(jobs):
            try:
                pairing = self.pairing(lang, job) or {}
                subtitle = self.subtitle(lang, job)
            except (Wait, Needs):
                for rest in jobs[n:]:                   # the store busy: these are looked at again next time
                    self._peeked.discard(rest.get("id"))
                return
            if not subtitle or not (fit_check.hato_timed(pairing, subtitle) or (
                    fit_check.track_timed(pairing, subtitle) and pairing.get("verdict") != "transcribed")):
                continue
            named = pairing.get("video_path")
            video = named if isinstance(named, str) and named and _on_disk(named) else beside(subtitle)
            if not video or fit_check._media(video) != "video":
                continue
            if lineup.release_kept(lineup.release_key(video)) in (lineup.MATCHED, lineup.NOT_MATCHED):
                continue
            self._hear_release(lang, None, video, subtitle, 0.0)

    def end_listening(self):
        """The run's end: the release heard beside the mining ends (its program within a slice), nothing kept."""
        self._ahead.close(AHEAD_END_S)

    def retimed(self, lang, job, video, subtitle):
        """Michi-NT: the same subtitle re-timed beside the episode's video (`retimed_beside`), or None."""
        return retimed_beside(video, subtitle, lang)

    def retime(self, lang, job, video, copy):
        """Michi-NT2 (based on Mattias's #364): the library copy `copy` re-timed by tsubasa (`fit_check.retime`, written
        in the job's own run folder, removed after) put in its place by S5's own rule (`sources.put_copy`: the old copy
        into the data folder's `.trash` first, purged 30 days on; the new one written beside it, then `os.replace`)
        -> True; else False and the copy as it was; None: not now (no answer from tsubasa, or the copy changed
        while it was re-timed — the library's own re-copy wins, and its text is checked next). Only a copy inside the
        language's `Library` (`sources.inside_library`: a hato / 2.x file, a `Library` that leads elsewhere, never),
        only the same subtitle (`same_subtitle`: its very lines, less the cues tsubasa says it dropped). Written whole
        and flushed (`sources._copy_part`) under a name of its own (`RETIME_PART`: never the look's `.part`), and the
        copy checked unchanged right before its place is taken. Its original is left as it is: one that changes is
        copied over it again (S5), and checked again."""
        from app import sources
        from app.path_utils import get_data_path
        data_dir = get_data_path(lang)
        try:
            rel = os.path.relpath(copy, data_dir).replace("\\", "/")
        except ValueError:                  # another drive: never inside
            return False
        full = sources.inside_library(data_dir, rel)
        if full is None or not os.path.isfile(full):
            return False
        out_dir = os.path.join(self.run_dir(job), RETIMED_FOLDER)
        part = full + RETIME_PART
        was = _stamp(full)
        try:
            made = fit_check.retime(video, full, out_dir, speech=fit_check.speech_setup(lang, self._settings(lang)))
            if made == fit_check.RETRY:
                return None
            if made is None or not same_subtitle(full, made.path, lang, made.dropped):
                log.info("Connect: job %s: tsubasa gave no re-timed copy of the same subtitle; its copy kept", job["id"])
                return False
            sources._copy_part(made.path, part)
        except OSError:
            sources._drop(part)
            return False
        finally:
            shutil.rmtree(out_dir, ignore_errors=True)
        if _stamp(full) != was:             # the library copied its original in meanwhile (S5): that text first
            sources._drop(part)
            log.info("Connect: job %s: its copy changed while tsubasa re-timed it; checked again", job["id"])
            return None
        placed = sources.put_copy(data_dir, full, part)
        if placed:
            self._keep_unsure(job, full, made.undetermined)
        return placed

    def _keep_unsure(self, job, copy, spans):
        """Tsu-U (based on Mattias's Tsubasa-sync #2): the spans tsubasa left undetermined in the copy it just re-timed,
        kept in the job's run folder (`UNSURE_FILE`) for that copy as written — the next pick cuts no card from a line
        inside one (`unsure`). None: the file removed (a re-time with none leaves none from before). A write that fails
        is logged: the cards are then cut as they would be without it."""
        path = os.path.join(self.run_dir(job), UNSURE_FILE)
        try:
            if not spans:
                if os.path.exists(path):
                    os.remove(path)
                return
            os.makedirs(os.path.dirname(path), exist_ok=True)
            record = {"copy": os.path.normcase(os.path.abspath(copy)), "stamp": _stamp(copy),
                      "spans": [[lo, hi] for lo, hi in spans]}
            with open(path + ".part", "w", encoding="utf-8") as f:
                json.dump(record, f)
            os.replace(path + ".part", path)
            log.info("Connect: job %s: tsubasa can't place its cut within %s; no card from a line there", job["id"],
                     ", ".join(f"{lo:.1f}–{hi:.1f} s" for lo, hi in spans))
        except OSError:
            log.warning("Connect couldn't keep job %s's unsure spans", job.get("id"), exc_info=True)

    def unsure(self, job, subtitle):
        """Tsu-U: tsubasa's undetermined spans [(lo, hi)] for `subtitle`, kept at the job's re-time (`_keep_unsure`) —
        only for that very copy, unchanged since (a copy written again since is checked again: no old span); else []."""
        try:
            with open(os.path.join(self.run_dir(job), UNSURE_FILE), encoding="utf-8") as f:
                record = json.load(f)
            if (not isinstance(record, dict) or not subtitle
                    or record.get("copy") != os.path.normcase(os.path.abspath(subtitle))
                    or record.get("stamp") != _stamp(subtitle)):
                return []
            return fit_check.undetermined({"undetermined": record.get("spans")})
        except (OSError, ValueError, TypeError):
            return []

    def _miner_profile(self, lang, job):
        """(Anki Miner's path, the profile Connect mines with) for a line-up or a spot-check — the pick's look-ups
        (row 25), else read; None when Anki Miner isn't installed. Raises Wait / Needs as the mine step does."""
        from app.cli import verbs
        from app.cli.contract import CliError
        from app.connect import anki_miner
        miner = anki_miner.find(self.loaded)
        if miner is None:
            return None
        try:
            setup = verbs._anki_miner_setup(self.loaded, lang, self.run_dir(job), held=self._anki_miner_held(lang))
        except CliError as e:
            raise _wait_or_needs(e, None, self.url) from None
        return (miner, setup[1]) if setup is not None else None

    def speech(self, lang, miner, profile, downloading=LINING_UP_MODEL):
        """AB-Q1/Q2 (Sonic 2026-11-02, PROVISIONAL): may Anki Miner listen now? -> "ready" (a model it has — never a
        second download, never asked: `anki_miner.speech_ready`), "no" (you said *Not now*: no sentence audio, Anki
        Miner never asked again — review B-11), or the one question's words (unanswered; or its download failed or was
        stopped: asked again with why, the words kept until answered — B-4, B-6). Your yes: Anki Miner's own `setup
        --speech-model --model small` started (`lineup.start_speech`) and Wait while it downloads; its window open
        (BUSY) is a wait, started again, never a failure (B-5); a setup a Connect that quit left running is waited for
        (B-17)."""
        from app.connect import anki_miner, lineup
        said = lineup.answer()
        if said == "no":
            return "no"
        state = lineup.look(lineup.SPEECH)
        status = state.get("status")
        if status == lineup.RUNNING or (status == lineup.INTERRUPTED and not state.get("busy")
                                        and anki_miner.setting_up()):
            raise Wait(downloading)
        try:
            if _speech_ready(self, lang, miner, profile):
                return "ready"
        except anki_miner.AnkiMinerError as e:
            raise _miner_wait_or_needs(e, self.url) from None
        if said == "yes" and status in (lineup.FAILED, lineup.DONE, lineup.STOPPED) and not state.get("said"):
            # its download ended, stopped or failed, and still nothing to listen with: the question again, with why —
            # never a second download nobody asked for
            why = "it was stopped" if status == lineup.STOPPED else \
                state.get("message") or "Anki Miner says it still isn't ready"
            ask = lineup.SPEECH_FAILED.format(why=why)
            lineup.write(lineup.SPEECH, dict(state, said=True, ask=ask))
            lineup.clear_answer()
            return ask
        if said != "yes":
            return state.get("ask") if state.get("said") and state.get("ask") else lineup.SPEECH_ASK
        busy = state.get("busy")
        try:
            lineup.start_speech(miner, lang, profile)
        except anki_miner.AnkiMinerError as e:
            raise _miner_wait_or_needs(e, self.url) from None
        raise Wait(ANKI_MINER_OPEN if busy else downloading)

    def line_up(self, lang, job, epub):
        """Michi-AB Stage B (`runner._line_up`): the book `epub` lined up with the audiobook Hon paired with it ->
        None (none paired, Anki Miner can't, you kept them apart in sound — *Keep them together* —, you said *Not now*
        to the speech model: mined as the book); {"lineup": its usable line-up or None, "line": AB-Q4's plain line,
        "item_id": the audiobook's}; {"ask": the speech model's question}. Raises Wait while it lines up (`file k of
        n`; its `pair`), while another book's does (one at a time: review B-2), while a stopped one hasn't ended (B-1),
        downloads the model, or waits for the plug, and after your *Stop* until your next *Mine now* (`restarted`
        then). Nothing lined up at all: the store's mark (once), so *Needs you* asks the one question, and the book is
        mined as it is. Given up (TRIES failures) until a *Mine now* newer than the last failure (B-18). Kura-AB3: an
        audiobook whose own timed subtitle is the book's is lined up by it, never synced (`_own_timing`)."""
        from app.connect import anki_miner, library, lineup
        sync = anki_miner.can_now(anki_miner.LINE_UP)
        if not sync and not anki_miner.mines_now("audio"):
            return None
        with self._open(lang) as store:
            ab = library.audiobook_of_book(store, epub)
            if ab is None:
                return self._book_audio(store, epub) if sync else None
        if ab["lineup"] == "kept":
            return None                     # *Keep them together*: no sentence audio, as you said (review B1)
        own = self._own_timing(lang, job, ab)
        if own is not None:
            return own
        if not sync or not ab["key"]:
            return None
        key = ab["key"]
        state = lineup.look(key)
        status = state.get("status")
        asked = job.get("asked_at")
        if status == lineup.DONE:
            # its files as the store holds them now (review B-3: the pair's key is the files' sizes in order, so a moved
            # audiobook is the same files at their new place); a file away is never sent (`lineup.cues`)
            files = [dict(f, audio_file=ab["files"][k] if k < len(ab["files"]) else f.get("audio_file"))
                     for k, f in enumerate(state.get("files") or ())]
            line = lineup.partial_line(state, ab["title"])
            lined = {"status": lineup.DONE, "key": key, "grade": state.get("grade"), "files": files} \
                if lineup.usable(state) else None
            return {"lineup": lined, "line": line, "item_id": ab["item_id"]}
        if status == lineup.NONE:
            if ab["lineup"] != "none":
                self._mark_line_up(lang, ab, "none")
            return None
        if status == lineup.RUNNING:
            raise _lining(LINING_UP_FILE.format(k=lineup.file_line(state)[0], n=lineup.file_line(state)[1]) +
                          lineup.how_far(state), key)
        if lineup.running(key):             # stopped, its child not ended yet: never a second run on its folder
            raise _lining(LINING_UP_STOPPING, key)
        if status == lineup.STOPPED and not state.get("own_stop") and not _newer(asked, state.get("stopped_at")):
            raise Wait(LINING_UP_STOPPED, look=False)
        if status in (lineup.FAILED, lineup.NO_MODEL) and (state.get("tries") or 0) >= lineup.TRIES and \
                not _newer(asked, state.get("failed_at")):
            why = state.get("message") or state.get("code") or "no answer"
            return {"lineup": None, "item_id": ab["item_id"],
                    "line": LINE_UP_FAILED.format(title=ab["title"], why=why)}
        if lineup.other_running(key):
            raise _lining(LINING_UP_AFTER, key)
        if self.on_battery() and (not asked or job.get("kind") == SWAP):
            raise Wait(LINING_UP_BATTERY)       # hours of listening: never on battery unless you asked for it — a
            #                                     press for one card (PRESS-POWER) is no ask for that
        found = self._miner_profile(lang, job)
        if found is None:
            return None
        miner, profile = found
        said = self.speech(lang, miner, profile)
        if said == "no":
            return None
        if said != "ready":
            return {"ask": said}
        missing = [f for f in ab["files"] if not _on_disk(f)]
        if missing or not _on_disk(epub):
            return None                         # an audio file or the book away: mined as the book this time
        try:
            state = lineup.start_sync(miner, lang, profile, key, epub, ab["files"])
        except anki_miner.AnkiMinerError as e:
            raise _miner_wait_or_needs(e, self.url) from None
        log.info("Connect: lining up %s with its audiobook (%d files)", ab["title"], len(ab["files"]))
        wait = _lining(LINING_UP_FILE.format(k=lineup.file_line(state)[0], n=len(ab["files"])), key)
        wait.restarted = status == lineup.STOPPED
        raise wait

    def _own_timing(self, lang, job, ab, look_only=False):
        """Kura-AB3 (Mattias's 3.0.2 report; PROVISIONAL): the paired audiobook `ab` (`library.audiobook_of_book`) whose
        own timed subtitle Hon found this book's (`timing`: its copy in the library; Kura-AB5: else the book's own `.srt`
        beside its EPUB, `book_timing`) — one audio file, an `.srt`, both
        on this computer, its last cue inside the audio's length — is the book's line-up as it is (`lineup.own`: no
        sync) -> {"lineup", "line": None, "item_id"}; else None (lined up as before). Its timing to that audio is
        checked or trusted, the one rule an audiobook's own subtitle has alone (`fit_check.fit`, review S1): heard in
        time by the spot-check (`_own_spot`), or *Trust my subtitles' timing* on (`connect_trust_timing`: no speech
        model at all). Never a wrong clip (review B2): not heard in time, not checked now, or — once Anki Miner's own
        line-up said this audio doesn't follow the book (nothing lined up, a grade of C or D) — anything but heard in
        time, is None. A sync still running for the pair is stopped once its subtitle is used (S2). `look_only`
        (*Add audio to these cards*' plan, `lined_up`): never a listen, never a stop, nothing written."""
        from app.connect import lineup
        got = own_subtitle(lang, ab)
        if got is None or not own_in_time(got[1], ab.get("seconds")):
            return None                     # (none; or timed to a longer cut than this audio: S1)
        audio, srt = got
        synced = (lineup.read if look_only else lineup.look)(ab["key"]) if ab["key"] else {}
        # never a listen while Anki Miner's own line-up is done and good (it cuts the cards: review r2 S2) or still
        # running (each look would listen again beside it: r2 S3) — only a kept or trusted answer counts then
        listen = not look_only and not lineup.usable(synced) and not (ab["key"] and lineup.running(ab["key"]))
        said = self._own_spot(lang, job, audio, srt, listen=listen)
        if not own_fits(said, synced):
            log.info("Connect: %s's own subtitle isn't used for its timing (%s)", ab["title"], said or "unchecked")
            return None
        if not look_only and ab["key"] and lineup.running(ab["key"]):
            lineup.stop(ab["key"])
            lineup.write(ab["key"], dict(lineup.read(ab["key"]), own_stop=True))   # Connect's, never yours (r2 N5)
        return {"lineup": lineup.own(ab["key"], audio, srt), "line": None, "item_id": ab["item_id"]}

    def lineable(self, lang, epub):
        """Kura-AB3 A2 r4/r5: would a part's job line the book `epub` up with its audiobook (`line_up`'s own exits,
        mirrored — review A2 r5 S1)? Paired; Anki Miner mines books (Z-9: else the job is set aside before its pick)
        and lines them up (Z-17); not *Keep them together*, nothing found, a poor line-up kept, given up (TRIES), *Not
        now* to the speech model; its audio and the book on this computer. Read only."""
        from app.connect import anki_miner, library, lineup
        if not self.mines(lang, "books") or not anki_miner.can_now(anki_miner.LINE_UP):
            return False
        with self._open(lang) as store:
            ab = library.audiobook_of_book(store, epub)
        if ab is None or ab["lineup"] in ("kept", "none") or not ab["key"]:
            return False
        state = lineup.read(ab["key"])
        status = state.get("status")
        if status == lineup.NONE or (status == lineup.DONE and not lineup.usable(state)) or (
                status in (lineup.FAILED, lineup.NO_MODEL) and (state.get("tries") or 0) >= lineup.TRIES):
            return False
        if lineup.answer() == "no" and not (ab.get("timing") and self._settings(lang).get("connect_trust_timing")):
            return False                        # (no listen, no sync: only a trusted own subtitle would line it up)
        return all(_on_disk(f) for f in ab["files"]) and _on_disk(epub)

    def first_part(self, lang, epub):
        """Kura-AB3 A2 r4: the book's first part in the library (its *Mine now* lines the book up), or None."""
        from app.connect import library
        with self._open(lang) as store:
            return (library.book_of(store, epub) or {}).get("item")

    def paired_books(self, lang):
        """Kura-AB3 A2: [(EPUB, its audiobook's item)] the store pairs (`library.paired_books`), read only."""
        from app.connect import library
        with self._open(lang) as store:
            return library.paired_books(store)

    def made_before(self, lang, epub):
        """Kura-AB3 A2: (the book's title, the notes Connect made from its parts so far — [ids] —, its EPUB's sha256
        or None) — the store read only."""
        from app.connect import add_audio, library
        with self._open(lang) as store:
            notes = add_audio.made_notes(store, add_audio.book_items(store, epub))
            book = library.book_of(store, epub)
        return ((book or {}).get("title") or os.path.splitext(os.path.basename(epub))[0], sorted(notes),
                (book or {}).get("sha256"))

    def lined_up(self, lang, epub):
        """*Add audio to these cards* (Kura-AB3): the book `epub`'s line-up as it stands, read only -> {"lineup" (its
        cues, as the pick hands them to the mine), "item_id" (the audiobook's), "title"}, or None (no audiobook paired,
        *Keep them together*, nothing usable yet). Its own subtitle checked or trusted (`_own_timing`, look only), else
        a finished sync of grade A/B (its files where the store holds them now) — never a sync started, a listen, a
        stop or a write. A busy store is a Wait."""
        from app.connect import library, lineup
        with self._open(lang) as store:
            ab = library.audiobook_of_book(store, epub)
        if ab is None or ab["lineup"] == "kept":
            return None
        own = self._own_timing(lang, {"id": "add-audio", "asked_at": None}, ab, look_only=True)
        if own is not None:
            return dict(own, title=ab["title"])
        state = lineup.read(ab["key"]) if ab["key"] else {}
        if not lineup.usable(state):
            return None
        files = [dict(f, audio_file=ab["files"][k] if k < len(ab["files"]) else f.get("audio_file"))
                 for k, f in enumerate(state.get("files") or ())]
        return {"lineup": {"status": lineup.DONE, "key": ab["key"], "grade": state.get("grade"), "files": files},
                "item_id": ab["item_id"], "title": ab["title"]}

    def _own_spot(self, lang, job, audio, srt, listen=True):
        """AB-Q5's spot-check of an audiobook's own subtitle for `_own_timing` -> lineup.MATCHED / NOT_MATCHED (kept per
        subtitle and audio, `lineup.spot_kept`); OWN_TRUSTED (*Trust my subtitles' timing* on: never listened to, as
        `Steps.fit` asks it first); None (not checked: no speech model — the sync's path after asks the one question
        —, *Not now* said to it, Anki Miner absent, or a check that gave no verdict now: a call that failed or timed
        out — looked at again next time). Raises Wait on battery before an unasked listen (as the sync waits). A kept *not in time* wins over your trust (review r2 S1:
        never a clip heard out of time); `listen` False: only a kept or trusted answer, never a call."""
        from app.connect import anki_miner, lineup
        kept = own_said(audio, srt, lambda: self._settings(lang).get("connect_trust_timing") is True)
        if kept is not None or not listen or lineup.answer() == "no" or not anki_miner.can_now(anki_miner.SPOT_CHECK):
            return kept
        found = self._miner_profile(lang, job)
        if found is None:
            return None
        miner, profile = found
        try:
            if not _speech_ready(self, lang, miner, profile):
                return None
            if self.on_battery() and not job.get("asked_at"):
                raise Wait(LINING_UP_BATTERY)
            said = lineup.spot_check(miner, lang, profile, audio, srt)
        except anki_miner.AnkiMinerError as e:
            if e.kind == "setup":
                anki_miner._SPEECH.clear()
            log.info("Connect: the spot-check of %s couldn't run now (%s)", os.path.basename(srt), e.message)
            return None
        return said

    def _book_audio(self, store, epub):
        """Kura-AB2: the book `epub`, no audiobook paired -> None (mined as the book: *Not now* to the speech model,
        or it isn't in the library); else the one question for `runner._book_question`, which reads its answer in the
        ledger: {"book_ask": BOOK_AUDIO_ASK, "item_id": its first part, "key": `book_key`, "epub"}. Hon's own question
        about an audiobook for it (H-8) may stand beside it: *Pick its audiobook…* lists that audiobook first, and
        either answer that pairs them lets the book go."""
        from app.connect import library, lineup
        if lineup.answer() == "no":
            return None
        book = library.book_of(store, epub)
        if book is None:
            return None
        return {"book_ask": BOOK_AUDIO_ASK.format(title=book["title"]), "item_id": book["item"],
                "key": book_key(epub, book["sha256"]), "epub": os.path.abspath(epub)}

    def _mark_line_up(self, lang, ab, status):
        """The store's mark on the audiobook's records (`Store.mark_audiobook_lineup`): nothing lined up — *Needs you*
        asks the one question. A busy store: marked at the next look."""
        try:
            with self._open(lang) as store:
                store.mark_audiobook_lineup(ab["item_id"], ab["key"], status, by="connect")
        except (Wait, Needs):
            pass

    def stop_line_up(self, lang, job):
        """*Stop* on a book waiting while its audiobook is lined up (AB-Q3): its sync's cancel file (`lineup.stop`).
        The book's EPUB from its part's origin (`reading.source`); nothing else read."""
        from app.connect import library, lineup, reading
        ab = None
        with _held():
            with self._open(lang) as store:
                pairing = library.pairing_of(store, job["item_id"])
            path = self.subtitle(lang, job)
            epub = reading.source(path, pairing)[1] if path else None
            if path and epub is None:
                with self._open(lang) as store:         # Kura-TX: a split book's joined `.txt`, as it is now
                    got = store.split_book(job["item_id"])
                epub = got["path"] if got else None
            if epub:
                with self._open(lang) as store:
                    ab = library.audiobook_of_book(store, epub)
        if ab is not None and ab["key"]:
            lineup.stop(ab["key"])

    def _spot(self, lang, job, video, subtitle):
        """AB-Q5's spot-check for `fit_check.fit` -> lineup.MATCHED / NOT_MATCHED; None when it can't be checked now
        (Anki Miner absent, a call that failed: the rules after it decide, as before); (NOT_TIMED, SPEECH_NEED, the
        question, 0.0) when Anki Miner has no speech model and you haven't said *Not now* (the question; your yes
        downloads it, and the check runs then). Raises Wait while the model downloads."""
        from app.connect import anki_miner, lineup
        found = self._miner_profile(lang, job)
        if found is None:
            return None
        miner, profile = found
        kept = lineup.spot_kept(lineup.spot_key(video, subtitle))
        if kept in (lineup.MATCHED, lineup.NOT_MATCHED):
            return kept
        said = self.speech(lang, miner, profile, downloading=CHECKING_MODEL)
        if said == "no":
            return None
        if said != "ready":
            return fit_check.NOT_TIMED, SPEECH_NEED, said, 0.0
        try:
            return lineup.spot_check(miner, lang, profile, video, subtitle)
        except anki_miner.AnkiMinerError as e:
            if e.kind == "setup":
                anki_miner._SPEECH.clear()
            log.info("Connect: the spot-check of %s couldn't run now (%s)", os.path.basename(subtitle), e.message)
            return None

    def _spot_video(self, lang, job, video, subtitle, offset):
        """Tier 1's spot-check of a timed video (`fit_check.heard`) -> lineup.MATCHED / NOT_MATCHED (kept per subtitle,
        video and offset); None, mined as before, when it isn't checked now: no speech model on this PC, *Not now*
        said to it or its download running (a video never asks for one and never waits for one), on battery (checked
        once plugged in: nothing kept), Anki Miner absent or its setup waiting on something (the mine step says so
        itself: the check never waits or asks), or a call that failed (its folder unwritable too)."""
        from app.connect import lineup
        kept = lineup.spot_kept(lineup.spot_key(video, subtitle, offset))
        if kept in (lineup.MATCHED, lineup.NOT_MATCHED):
            return kept
        if lineup.answer() == "no" or lineup.look(lineup.SPEECH).get("status") == lineup.RUNNING:
            return None
        try:
            found = self._miner_profile(lang, job)
        except (Wait, Needs):
            return None
        if found is None:
            return None
        miner, profile = found
        got = self._listen(lang, job, video, subtitle, offset, miner, profile)
        key = lineup.release_key(video)
        if got in (lineup.MATCHED, lineup.NOT_MATCHED) and key:     # Michi-T1: its release's too (the latest heard)
            lineup.keep_release(key, got, video, subtitle, offset)
        return got

    def _listen(self, lang, job, video, subtitle, offset, miner, profile):
        """`_spot_video`'s listening (the release's check's too): no model, *Not now*, a download running, battery
        unasked, a call that failed -> None; else `lineup.spot_check`'s verdict."""
        from app.connect import anki_miner, lineup
        if lineup.answer() == "no" or lineup.look(lineup.SPEECH).get("status") == lineup.RUNNING:
            return None
        if self.on_battery() and not job.get("asked_at"):
            return None                     # (before Anki Miner is asked anything: nothing started on battery)
        try:
            if not _speech_ready(self, lang, miner, profile):
                return None
            return lineup.spot_check(miner, lang, profile, video, subtitle, offset=offset)
        except anki_miner.AnkiMinerError as e:
            if e.kind == "setup":
                anki_miner._SPEECH.clear()
            log.info("Connect: the spot-check of %s couldn't run now (%s)", os.path.basename(subtitle), e.message)
            return None
        except OSError as e:
            log.info("Connect: the spot-check of %s couldn't run now (%s)", os.path.basename(subtitle), e)
            return None

    def mine(self, lang, job, picked, words, attempt):
        """One Anki Miner batch -> {"outcomes", "app", "doubt"} (doubt: the run crashed or timed out — the words it
        doesn't account for are found by tag). Stage B: a book lined up with its audiobook (`picked["lineup"]`) goes
        as one call a part — each audio file's words as its audio episode, cut at their sentence's cue, the rest as
        the book (`lineup.split`); outcomes in the words' order. A call that fails after another made cards returns
        those, the rest not attempted: the next batch sends only them (and meets the failure again, as itself)."""
        lined = picked.get("lineup") if picked.get("reading") else None
        clips = picked.get("clips")
        if not lined and not clips:
            return self._mine_spread(lang, job, picked, words, attempt)
        if clips:
            # Netflix / Disney+ (contract v2, by mattias in #474): each clip Ukai recorded is a video of its own — its
            # words with their line's start in clip time, its own .srt; the cards' Source still names the transcript
            # (`names`). A word cut from another episode's line (`from`) goes with that episode (`_mine_spread`)
            groups, rest = {}, []
            for w in words:
                c = clips.get(str(w.get("clip")))
                if c is None:
                    rest.append(w)
                    continue
                groups.setdefault((c["video"], c["subtitle"]), []).append(
                    dict(w, line_start=max(0.0, round(float(w["line_start"]) - c["shift"], 3))))
                # (a clip may start up to `browser.COVER_SLACK` after its line: its .srt's cue is cut to start at 0
                # too — never a negative start, which Anki Miner's run file refuses)
        else:
            from app.cli import verbs
            from app.connect import lineup
            # LONGSENT-FIX (C2): a word whose sentence is within *Never longer than* but whose spoken unit runs past
            # it goes as the book (Anki Miner cuts it to the sentence; no sentence audio)
            # RR-48HWFH: each file's words with a copy of its subtitle holding only their lines (Anki Miner parses the
            # whole subtitle it is handed: a one-file audiobook's is the whole book's), one folder a file
            groups, rest = lineup.cut(words, lined, os.path.join(self.run_dir(job), "lines"),
                                      cap=verbs._sentence_length(self._settings(lang))[2])
        runs = [dict(picked, video=video, subtitle=srt, reading=None, offset=0.0, _words=ws)
                for (video, srt), ws in groups.items()]
        if rest:
            runs.append(dict(picked, _words=rest, _spread=bool(clips)))
        got, out = {}, None
        for n, run in enumerate(runs):
            ws = run.pop("_words")
            mine = self._mine_spread if run.pop("_spread", False) else self._mine_one
            try:
                done = mine(lang, job, run, ws, attempt if n == 0 else f"{attempt}-{n}")
            except (Wait, Needs, Skip, Repick, stopping.Stopped):
                if not got:
                    raise
                break                       # the cards made so far kept; the rest sent by the next batch
            for w, o in zip(ws, done["outcomes"]):
                got[(w["word"], w["reading"])] = o
            if out is None:
                out = dict(done, outcomes=None)
            else:
                out["doubt"] = out.get("doubt") or done.get("doubt")
                out["stopped"] = out.get("stopped") or done.get("stopped")
                out["paused"] = out.get("paused") or done.get("paused")
                out["tag_pending"] = list(out.get("tag_pending") or ()) + list(done.get("tag_pending") or ())
            if done.get("stopped") or done.get("paused"):
                break                       # your *Stop* (or a review, OPEN 40): the next files' words wait
        out["outcomes"] = [got.get((w["word"], w["reading"])) or dict(_unsure(w), outcome="not_attempted")
                           for w in words]
        return out

    def _mine_spread(self, lang, job, picked, words, attempt):
        """Kantan-SD 6: a batch whose words' lines are cut from several episodes (`picked["sources"]`, `_borrow`) goes
        as ONE Anki Miner call — the episode's own words, then each other episode's as an episode of the same call
        (`anki_miner.mine_batch`'s `more`) — outcomes in the words' order. No such word: the call as it always was."""
        sources = picked.get("sources") or {}
        groups = {}
        for w in words:
            if w.get("from") is not None and str(w["from"]) in sources:
                groups.setdefault(str(w["from"]), []).append(w)
        if not groups:
            return self._mine_one(lang, job, picked, words, attempt)
        own = [w for w in words if not (w.get("from") is not None and str(w["from"]) in sources)]
        more = [{"video": sources[item]["video"], "subtitle": sources[item]["subtitle"], "words": ws,
                 "subtitle_offset": float(sources[item].get("offset") or 0.0), "title": sources[item].get("title"),
                 **_shown(self.source(lang, dict(job, item_id=int(item))))} for item, ws in groups.items()]
        first, at, title = picked, job, None
        if not own:
            # every word left is cut elsewhere: the first of those episodes is the call's own (a call names no
            # episode without a word)
            head = more.pop(0)
            own, title = head["words"], head["title"]
            first = dict(picked, video=head["video"], subtitle=head["subtitle"], offset=head["subtitle_offset"],
                         names=None, from_audio=False)
            at = dict(job, item_id=int(next(iter(groups))))
        done = self._mine_one(lang, at, first, own, attempt, more=more, titles=[title] + [m["title"] for m in more])
        sent = own + [w for m in more for w in m["words"]]
        got = {(w["word"], w["reading"]): o for w, o in zip(sent, done.get("outcomes") or ())}
        # a call that ended in doubt (a crash, a timeout, a Stop with no verdict) may have made a word's card in a run
        # it gave no answer for: in doubt too, found by the job's tag before anything is sent again
        missing = "uncertain" if done.get("doubt") or done.get("stopped") else "not_attempted"
        done["outcomes"] = [got.get((w["word"], w["reading"])) or dict(_unsure(w), outcome=missing) for w in words]
        return done

    def _swap_setup(self, lang, job):
        """A swap job's Anki Miner and its field mapping (as `_mine_one` reads them) -> (miner, run_dir, held, setup)."""
        from app.connect import anki_miner
        from app.cli import verbs
        from app.cli.contract import CliError
        miner = anki_miner.find(self.loaded)
        if miner is None:
            raise Skip("Anki Miner isn't installed")
        run_dir = self.run_dir(job)
        held = self._anki_miner_held(lang)
        try:
            setup = verbs._anki_miner_setup(self.loaded, lang, run_dir, held=held)
        except CliError as e:
            raise _wait_or_needs(e, "mining", self.url) from None
        if setup is None:
            raise Skip("Anki Miner isn't installed")
        self._mapping = setup[2]
        self._mapping_job = job.get("id")
        return miner, run_dir, held, setup

    def _swap_render(self, lang, job, picked, words, attempt, ready):
        """A swap's word rendered on its line (`anki_miner.render_line`: nothing sent to Anki, no word audio — the card
        keeps its own: FS-R), its media named by the line -> (word, rendered, why): `rendered` None when there's none (no
        `render`: why `swap.NO_RENDER`; Anki Miner's answer, no dictionary entry or the word not on its line: that
        outcome (`_render_said`); its refusal of the line: why None). `ready`:
        `_swap_setup`'s. Raises the waits mining raises."""
        from app import settings_manager
        from app.connect import anki_miner, book_units, media_names, power, swap
        miner, run_dir, held, setup = ready
        mapping = setup[2]
        now = self._settings(lang)
        export = (held.get("set") or (None,) * 4)[3]
        lined = picked.get("lineup") if picked.get("reading") else None
        if lined:
            # SWAP-BOOK: a book lined up with its audiobook — its word placed there is cut from the audio, as `mine`
            # cuts it (`lineup.cut`, its file's lines alone); not placed, it renders on the book's line
            from app.cli import verbs
            from app.connect import lineup
            groups, _rest = lineup.cut(words, lined, os.path.join(run_dir, "lines"),
                                       cap=verbs._sentence_length(self._settings(lang))[2])
            if groups:
                (audio, srt), words = next(iter(groups.items()))
                picked = dict(picked, reading=None, video=audio, offset=0.0, subtitle=srt)
        try:
            got = anki_miner.render_line(miner, lang, _tag(job), picked.get("video"), picked.get("subtitle"), words,
                                         mapping, self.loaded.get("connect_anki_miner_profile") or "Surasura", run_dir,
                                         attempt=attempt, subtitle_offset=float(picked.get("offset") or 0.0),
                                         known=setup[:2], show=(self.source(lang, job) or (None,))[0], word_audio=False,
                                         workers=power.pace_cuts(settings_manager.card_pace(now),
                                                                 own=power.profile_cuts(export)),
                                         reading=picked.get("reading"), sentence_only=True)     # a book's or a text's line (SWAP-BOOK)
        except anki_miner.AnkiMinerError as e:
            _drop_held(held)
            if e.kind in ("no-reading", "no-audio"):    # another Anki Miner since the pick: the book (or a lined-up
                from app.connect import setup as connect_setup  # book's audio) waits, as `_mine_one`'s
                connect_setup.note_anki_miner(e.verdict)
                raise Skip(BOOKS_WAIT if e.kind == "no-reading" else AUDIO_WAIT) from None
            if e.kind in ("no-render", "refused", "failed", "crashed", "timeout", "unreadable"):
                if e.kind != "no-render":
                    log.info("Connect: job %s's swap render gave no card (%s): %s", job.get("id"), e.kind, e.message)
                return None, None, swap.NO_RENDER if e.kind == "no-render" else None
            raise _miner_wait_or_needs(e, self.url) from None
        word = words[0] if words else None
        rendered = got.get((word["word"], word["reading"])) if word else None
        if rendered is None or rendered.get("answer"):
            return word, None, (rendered or {}).get("answer")
        if not picked.get("reading"):           # a book's line has no clip; an audio episode's cover is shared (Z-16)
            values, named = media_names.by_line(
                rendered.get("fields"), {os.path.basename(p): p for p in rendered.get("files") or ()},
                self._media_key(lang, job), word.get("line_start"), word.get("line_end"), word.get("line_text"),
                mapping.fields.get("audio"), None if anki_miner.is_audio(picked.get("video")) else
                mapping.fields.get("picture"))
            rendered = dict(rendered, fields=values, named=named)  # named now: the rename after leaves it (its Undo)
        if word.get("led"):                     # (the dots too: `lead_lines` after it finds them there)
            values = rendered.get("fields") or {}
            rendered = dict(rendered, fields=dict(values, **book_units.led_fields(
                values, [mapping.fields.get(role) for role in LINE_ROLES], word["led"], word["line_text"])))
        return word, rendered, None

    def swap_in_place(self, lang, job, picked, words, attempt, ledger, row):
        """FS-1 (the full Swap): the swap's word rendered on its line (`_swap_render`: nothing sent to Anki)
        and its old card's sentence side rewritten in place (`swap.write_in_place`, the one field writer's replace
        mode) -> the batch's answer, the old card's note made (the job's other steps — the media named by the line,
        Backfill's ふりがな, the record — run as for any card); None when it can't be (the card gone, its word or
        sentence changed by hand since, its note type): the swap makes a new card instead, said once. A render that
        gave no card (Anki Miner's refusal or crash, the word not found on the line, a note it can't write) is a batch
        in doubt (`_render_again`): tried again as any, a second failure the job's (SWAP-FALLBACK), never a new card."""
        from app import anki_connect, locks
        from app.connect import runfile, sentence_audio, swap
        ready = self._swap_setup(lang, job)
        mapping = ready[3][2]
        try:
            before = swap.written(swap.AnkiSwap(self.url), ledger, row)     # Connect ended after the write, before its
        except anki_connect.AnkiError as e:                                 # record: recorded now, never a second card
            raise _anki_wait(self.url, "mining", e) from None
        if before is not None:
            return _in_place_made(words[0], before, mapping)
        word, rendered, why = self._swap_render(lang, job, picked, words, attempt, ready)
        if why == swap.NO_RENDER:               # FS-FLIP × AM-FIX: no new card can be made either (`swap_new_card`):
            raise Needs(SWAP_UPDATE_NEED, swap.UPDATE_TO_SWAP, standing=True)    # it waits, then keeps the same card
        _fixed(ledger, lang, kinds=(SWAP_UPDATE_NEED,))     # render answered: Anki Miner was updated
        if why:
            return _render_said(word, why, mapping)
        if rendered is None:
            return _render_again(job, words, mapping)
        first = swap.first_met_tag(ledger, row["old_note"], lambda: self._open(lang))     # decision 15, TAGS-118
        now = runfile.card_tags(*(self.source(lang, job) or (None,)))       # the episode its new line is cut from
        try:
            kind, said = swap.write_in_place(swap.AnkiSwap(self.url), ledger, row, rendered, mapping,
                                             swap.kept_folder(), learned=first, sentence=now[1] if now else None)
        except sentence_audio.Reviewing:
            raise Wait(REVIEWING, True, "mining") from None
        except locks.Busy as e:
            raise Wait(anki_connect.busy_message(e), True, "mining") from None
        except anki_connect.AnkiError as e:
            raise _anki_wait(self.url, "mining", e) from None
        if kind is None:
            raise Wait(said, True, "mining")        # the card open in Anki's editor: the same line once it is closed
        if kind == swap.RENDER_AGAIN:
            return _render_again(job, words, mapping)
        if kind == swap.NEW_CARD:
            swap.fall_back(ledger, row, said)
            return None
        return _in_place_made(word, said, mapping)

    def suspended_twin(self, lang, word, row):
        """PRESS-POWER: the note that made Anki Miner call `word` a duplicate (`row`: its outcome, the names it was sent
        by), when every note holding it is one the learner put away (`swap.put_away`) -> the newest one's id; None when
        any of them is in reviews, flagged or Surasura's own suspend, when one holds this very line, or none is found."""
        from app import anki_connect
        from app.connect import sentences, swap
        mapping = getattr(self, "_mapping", None)
        names = sorted({n for n in (word["word"], word.get("orth"), row.get("mined_form"), *(row.get("statuses") or ()))
                        if n})
        if mapping is None or not mapping.word:
            return None
        esc = anki_connect.escape_query
        anki = swap.AnkiSwap(self.url)
        try:
            ids = anki.find_notes(f'"note:{esc(mapping.note_type)}" (' + " OR ".join(
                f'"{esc(mapping.word)}:{esc(n)}"' for n in names) + ")")
            infos = [n for n in (anki.notes(ids) if ids else ()) or () if isinstance(n, dict) and n.get("noteId")]
            if not infos or len(infos) < len(ids) or not all(swap.put_away(anki, info, self.loaded) for info in infos):
                return None
        except anki_connect.AnkiError as e:
            raise _anki_wait(self.url, "mining", e) from None
        lines = [s for s in map(swap._sentence_of, infos) if s]
        if lines and sentences.same_line(word.get("line_text") or "", lines):
            return None
        return max(int(info["noteId"]) for info in infos)

    def swap_new_card(self, lang, job, picked, words, attempt, ledger, row):
        """AM-FIX: a simple swap's new card whose old card is of the note type Connect's cards are made in — Anki Miner's
        `mine` refuses that one as the old card's duplicate, whatever the run file says (`swap.add_new_card`) — made
        here instead: the word rendered on its line (`_swap_render`), then the note added beside the old card
        (`swap.add_new_card`: the old card's word side, the new line's sentence side, the job's tags) -> the batch's
        answer, the new note made (the job's other steps — Backfill's ふりがな, the record — run as for any card made);
        None to mine it as any card: its old card gone or of another note type (Anki takes that one). A render that gave
        no card it can add (Anki Miner's refusal or crash, the word not on its line, a note with no sentence or not its
        files) is a batch in doubt (`_render_again`), never `mine`'s refused duplicate (SWAP-NEW-CARD). No `render` (Anki Miner 3.5–3.10: its `mine` would refuse this card too) -> Needs SWAP_UPDATE_NEED,
        the language's line said once (`swap.UPDATE_TO_SWAP`): the swap waits for the update, never mined to be
        refused; the next swap render answers fixes that line."""
        from app import anki_connect, locks
        from app.connect import runfile, sentence_audio, swap
        anki = swap.AnkiSwap(self.url)
        try:
            info = next((n for n in anki.notes([int(row["old_note"])]) or ()
                         if isinstance(n, dict) and n.get("noteId")), None)
        except anki_connect.AnkiError as e:
            raise _anki_wait(self.url, "mining", e) from None
        ready = self._swap_setup(lang, job)
        mapping = ready[3][2]
        if info is None or info.get("modelName") != mapping.note_type:
            return None
        word, rendered, why = self._swap_render(lang, job, picked, words, attempt, ready)
        if why == swap.NO_RENDER:
            raise Needs(SWAP_UPDATE_NEED, swap.UPDATE_TO_SWAP, standing=True)
        _fixed(ledger, lang, kinds=(SWAP_UPDATE_NEED,))     # render answered: Anki Miner was updated
        if why:
            return _render_said(word, why, mapping)
        if rendered is None:
            return _render_again(job, words, mapping)
        tags = (runfile.job_tag(_tag(job)), *runfile.card_tags(*(self.source(lang, job) or (None,))),
                runfile.FROM_AUDIO_TAG if picked.get("from_audio") else "")
        try:
            note = swap.add_new_card(anki, info, rendered, mapping, tags)
        except ValueError:
            return _render_again(job, words, mapping)   # render's note had no sentence or not its files: nothing added
        except sentence_audio.Reviewing:
            raise Wait(REVIEWING, True, "mining") from None
        except locks.Busy as e:
            raise Wait(anki_connect.busy_message(e), True, "mining") from None
        except anki_connect.AnkiError as e:
            if getattr(e, "maybe_added", False):    # in doubt, as Anki Miner's: looked for by the job's tag before it
                return {"outcomes": [_unsure(w) for w in words], "app": None, "doubt": False,          # is sent again
                        "deck": getattr(mapping, "deck", None)}
            raise _anki_wait(self.url, "mining", e) from None
        outcome = dict(_unsure(word), outcome="made", note_id=int(note), mined_form=word["word"])
        return {"outcomes": [outcome], "app": None, "doubt": False, "deck": getattr(mapping, "deck", None)}

    def _mine_one(self, lang, job, picked, words, attempt, more=None, titles=None):
        from app.cli import verbs
        from app.cli.contract import CliError
        from app.connect import anki_miner, runfile
        miner = anki_miner.find(self.loaded)
        if miner is None:
            raise Skip("Anki Miner isn't installed")
        run_dir = self.run_dir(job)
        held = self._anki_miner_held(lang)      # row 25: the pick's look-ups, kept (the setup empties it on a failure)
        try:
            setup = verbs._anki_miner_setup(self.loaded, lang, run_dir, held=held)
        except CliError as e:
            raise _wait_or_needs(e, "mining", self.url) from None
        if setup is None:
            raise Skip("Anki Miner isn't installed")
        mapping = self._mapping = setup[2]
        self._mapping_job = job.get("id")
        # Michi-LP: how hard Anki Miner works on this batch, as settings.json says now — *While cards are made*
        # (SETTINGS-PASS): the clips it cuts at once and, Quiet, idle priority
        from app import settings_manager
        from app.connect import power
        now = self._settings(lang)
        pace = settings_manager.card_pace(now)
        anki_miner.LOW_PRIORITY = pace == power.PACE_QUIET
        export = (held.get("set") or (None,) * 4)[3]
        workers = power.pace_cuts(pace, own=power.profile_cuts(export))
        told = getattr(self, "on_progress", None)
        if more and told is not None:
            def told(progress, tell=told):          # Kantan-SD 6: the run that works names its episode (the line)
                run = progress.get("run") or 0
                tell(dict(progress, source=titles[run] if titles and run < len(titles) else None))
        try:
            done = anki_miner.mine_batch(miner, lang, _tag(job), picked["video"], picked["subtitle"], words,
                                         mapping, self.loaded.get("connect_anki_miner_profile") or "Surasura",
                                         run_dir, self.url, attempt=attempt, wait=WAIT_S,
                                         subtitle_offset=float(picked.get("offset") or 0.0),
                                         expect_profile=picked.get("profile"),
                                         on_progress=told, known=setup[:2],
                                         should_stop=getattr(self, "should_stop", None),
                                         **_shown(self.source(lang, job)), reading=picked.get("reading"),
                                         from_audio=bool(picked.get("from_audio")), names=picked.get("names"),
                                         word_audio=runfile.word_audio_on(now, lang), workers=workers, more=more,
                                         should_pause=self._reviewing)
        except anki_miner.AnkiMinerError as e:
            _drop_held(held)                    # any Anki Miner failure (a profile changed too): read again
            if e.kind == "profile-changed":
                raise Repick() from None
            if e.kind == "no-reading":          # Z-9: another Anki Miner since the pick: the book waits as before,
                from app.connect import setup   # the record told what is installed (or it is queued again at once)
                setup.note_anki_miner(e.verdict)
                raise Skip(BOOKS_WAIT) from None
            if e.kind == "no-audio":            # Z-16: the same for audio — it waits as audio does
                from app.connect import setup
                setup.note_anki_miner(e.verdict)
                raise Skip(AUDIO_WAIT) from None
            if e.kind == "unreadable" and picked.get("reading"):
                title = self.title(lang, job) or os.path.basename(picked["reading"])
                raise Needs("book-unreadable", BOOK_UNREADABLE.format(title=title, why=e.message)) from None
            if e.kind == "cancelled" and getattr(e, "stopped", False):
                # #47: you stopped it before its result was written: what reached Anki is found by the job's tag
                return {"outcomes": [dict(_unsure(w)) for w in words], "app": None, "doubt": True, "stopped": True,
                        "deck": getattr(mapping, "deck", None)}
            if e.kind == "cancelled" and getattr(e, "paused", False):
                # OPEN 40: a review began before its result was written: read back by the job's tag, as a Stop's
                return {"outcomes": [dict(_unsure(w)) for w in words], "app": None, "doubt": True, "paused": True,
                        "deck": getattr(mapping, "deck", None)}
            if e.kind in ("crashed", "timeout"):
                return {"outcomes": [dict(_unsure(w)) for w in words], "app": None, "doubt": True, "deck": getattr(mapping, "deck", None)}
            raise _miner_wait_or_needs(e, self.url) from None
        # in doubt: a crash or a timeout after the run (`error`), or a run Anki Miner itself says failed
        if picked.get("reading"):
            self._place(lang, job, picked, done.get("outcomes") or [])
        run = done.get("run") or {}
        refused = done.get("refused")       # Kantan-SD 6: the episode's own run refused, cards made from the others'
        doubt = refused is None and (bool(done.get("error")) or (bool(run) and not run.get("ok")))
        then = None
        if refused is not None and not (refused.kind == "cancelled" and done.get("stopped")):
            _drop_held(held)
            then = _miner_wait_or_needs(refused, self.url)     # raised by `_mine` once the batch is recorded
        # Mattias #5: Anki refused a card (Anki Miner's MINING_FAILED, not transient — AnkiConnect's *cannot create
        # note …*): its words, in doubt, go a word at a time next (`runner._mine_batch`); a crash is no such answer
        said = (run.get("message") or run.get("error") if run.get("error") == "MINING_FAILED" and not
                run.get("failure_is_transient") and not done.get("error") else None)
        return {"outcomes": done.get("outcomes") or [], "app": done.get("app"), "doubt": doubt,
                "tag_pending": done.get("tag_pending") or [], "stopped": bool(done.get("stopped")), "anki_said": said,
                "then": then, "paused": bool(done.get("paused")),
                "deck": getattr(mapping, "deck", None)}

    def _reviewing(self):
        """OPEN 40: is a review on in Anki now (the one check, `anki_connect.reviewing`, at Connect's own address)?
        The mine call asks it while Anki Miner works (`anki_miner.PAUSE_LOOK_S`): once, never waiting out a busy Anki
        (its sync: no review) — the call's poll also watches your *Stop*."""
        from app import anki_connect
        return anki_connect.reviewing(self.url, cancel=_NO_WAIT)

    def _place(self, lang, job, picked, outcomes):
        """Z-9: each card Anki Miner made from a book put on its part (`connect.reading.place`, Hon's chapter record):
        `part` its item id; one whose sentence lies in another part than the job's (the same sentence twice in the
        book) is `other_line`, as a video's card cut from another line is, and logged. A text (no EPUB), a book whose
        parts carry no record, a store busy now: not placed (the card is the job's part's, as it was picked)."""
        from app.connect import library, reading
        book = picked.get("book")
        if not book or not any(o.get("location") for o in outcomes):
            return
        try:
            with self._open(lang) as store:
                parts = library.book_parts(store, book)
        except (Wait, Needs):
            return
        documents = reading.documents_of(book)
        lines = {(w["word"], w["reading"]): w.get("line_text") for w in picked.get("words") or ()}
        for o in outcomes:
            if not o.get("location"):
                continue
            o["part"] = reading.place(o["location"], lines.get((o["word"], o["reading"])), parts, documents)
            o["other_line"] = o["part"] is not None and o["part"] != job["item_id"]
            if o["other_line"]:
                log.info("Connect: job %s's card for %s took its sentence from another part of the book (%s, %s)",
                         job["id"], o["word"], o["location"], o["part"])

    def by_tag(self, lang, job, picked, words):
        """Which of `words` reached Anki, found by the job's tag (read-only) -> outcomes (made / uncertain)."""
        from app import anki_connect
        from app.connect import anki_miner, fields
        field = getattr(self._job_mapping(job), "word", None)
        if field is None:
            try:
                with open(os.path.join(self.run_dir(job), "settings-export.json"), encoding="utf-8") as f:
                    field = fields.from_export(json.load(f), lang).word
            except Exception:
                field = None
        if field is None:
            return [_unsure(w) for w in words]
        for w in words:
            w.setdefault("sent", [w["word"]])
        try:
            return anki_miner.uncertain_by_tag(self.url, _tag(job), words, field)
        except anki_connect.AnkiError as e:
            raise _anki_wait(self.url, "mining", e) from None

    def fill(self, lang, job, note_ids, rewritten=()):
        from app.cli import verbs
        from app.cli.contract import CliError
        from app.connect import runfile
        # the job's tag beside its notes: the source field (K40) is read from its run folder (adversary P2.4-A #8);
        # `rewritten` (FS-1): cards a swap rewrote in place — their ふりがな filled studied or not (`run_named`)
        ns = SimpleNamespace(lang=lang, wait=WAIT_S, notes=",".join(str(n) for n in note_ids),
                             tag=runfile.job_tag(_tag(job)), dry_run=False, rewritten=list(rewritten or ()))
        try:
            out = verbs.backfill(ns)
        except CliError as e:
            raise _wait_or_needs(e, "filling", self.url) from None
        if isinstance(out.get("skipped"), str):         # absent, the preview off, Anki switched off: named
            raise Skip(out["skipped"])

    def order(self, lang, job):
        """Junban's automatic re-order (`junban --auto`'s body) — P3.3: from the engine's rows when the plan serves
        the library as it stands (`record_planned` after a clean run), with your 順 actions as every automatic
        re-order applies them on 3.0 (HY-6, C2: `positions_only` False). A plan that waits for the Generate after
        mining with no re-plan to order from (the level raised) -> DEFERRED: that Generate's follow-up orders. `job`:
        None for the follow-up.

        A newer order planned or made while this one was written (the window's host wrote one while Connect waited
        for `anki-writer`, or you moved), or a Generate that landed meanwhile without a move (known words, the band:
        `_junban_auto` tells it, review M1 and the final adversary's #2) -> re-planned and, when the re-plan's
        verdict is "no", ordered once more — once, never a loop (`Host._replan`'s own rule); any other verdict, or a
        newer one again after that second write -> DEFERRED (the re-sort stays owed: the next look re-orders, #1).
        Here, not in `_junban_auto`: the step holds the run's plan (`current`, read fresh).

        A plan read since the run's own that the engine can't serve (the settings, or a file, moved mid-run: `current`
        reads it again) -> DEFERRED: never the old plan's rows written and recorded planned (#4, H10)."""
        from app.cli import verbs
        from app.cli.contract import CliError
        got = self._plan_now(lang)
        if lang in self._after and (got is None or got.result is None):
            return DEFERRED
        if lang in self._served and got is not None and got.result is None:
            return DEFERRED
        for again in (False, True):
            ns = SimpleNamespace(lang=lang, wait=WAIT_S, auto=True, dry_run=False, current=got, positions_only=False)
            try:
                out = verbs.junban(ns)
            except CliError as e:
                raise _wait_or_needs(e, "ordering", self.url) from None
            if out.get("skipped") == "junban absent":
                raise Skip("Junban isn't installed")
            if out.get("skipped"):          # 順 off, an update waiting, the list out of date: named, the re-sort owed
                raise Skip(str(out["skipped"]))
            if out.get("stood_aside"):
                # P4.1 C8 (FT-1): you put this deck back while the step waited for `anki-writer` — nothing written, a
                # plain line in the run's summary, no job error and no re-sort owed (the deck isn't Surasura's to
                # re-order until you pick it in 順 again)
                log.info("Connect: the re-order stood aside (%s): %s", lang, out["stood_aside"])
                self.stood_aside = dict(getattr(self, "stood_aside", None) or {}, **{lang: str(out["stood_aside"])})
                return None
            if not getattr(ns, "newer", False):
                return None
            if again:                       # newer again during the second write: owed, never a third (#1)
                log.info("Connect: a newer order again while it wrote Anki's (%s): the re-sort stays owed", lang)
                return DEFERRED
            log.info("Connect: a newer order was planned while it wrote Anki's (%s): ordering once more", lang)
            got = self.current(lang, fresh=True)
            if got.generate != "no":        # the re-plan's verdict decides (#2): only one the engine serves as is
                return DEFERRED


def _tag(job):
    """The job's name in its tag and run folder (the ledger's `tag`: unique past a lost ledger)."""
    return job.get("tag") or str(job["id"])


def _shown(source):
    """`Steps.source`'s answer as Anki Miner's `show` and `place` (TAGS-118: the cards' source tags)."""
    title, place = source or (None, None)
    return {"show": title, "place": place}


def _unsure(word):
    return {"word": word["word"], "reading": word["reading"], "outcome": "uncertain", "note_id": None,
            "line_start": word.get("line_start")}


def _in_place_made(word, note, mapping):
    """An in-place swap's batch's answer: the old card's note made."""
    outcome = dict(_unsure(word), outcome="made", note_id=int(note), mined_form=word["word"])
    return {"outcomes": [outcome], "app": None, "doubt": False, "deck": getattr(mapping, "deck", None),
            "in_place": True}


def _render_again(job, words, mapping):
    """SWAP-FALLBACK (the lead, 2026-12-14): an in-place swap's render that gave no card it can write -> the batch's
    answer in doubt, as a crashed `mine`'s: `_mine` reads it back by the job's tag (render sent nothing: none), counts
    a failure and renders again; a second failure fails the job (*Try again* renders it again, still in place). The
    swap keeps its kind: a failed render is a retry, never a new card. SWAP-NEW-CARD (2026-12-17): the same for a
    new card beside its old one (`Steps.swap_new_card`), never `mine`, which refuses it as the old card's duplicate."""
    log.info("Connect: job %s's swap rendered no card: tried again", job.get("id"))
    return {"outcomes": [_unsure(w) for w in words], "app": None, "doubt": True, "deck": getattr(mapping, "deck", None)}


def _render_said(word, outcome, mapping):
    """NEEDS-22: a render Anki Miner answered with no (`outcome`: its dictionary has no entry for the word, or the line
    doesn't hold it) -> the batch's settled answer, as `mine`'s: never tried again, never *stopped*."""
    return {"outcomes": [dict(_unsure(word), outcome=outcome)], "app": None, "doubt": False,
            "deck": getattr(mapping, "deck", None)}


def anki_wait(reason):
    """Is `reason` a wait on Anki — closed, busy, not answering as it should, another profile or none named yet, you
    reviewing, another program writing to it? (The window's feed shows these as *Waiting for Anki*.)"""
    from app.connect import anki_session
    return isinstance(reason, str) and (
        reason in (ANKI_CLOSED, ANKI_SLOW, REVIEWING, WRITER_BUSY, anki_session.CLOSED, anki_session.BUSY,
                   anki_session.UNUSABLE, anki_session.REVIEWING, anki_session.NO_PROFILE_YET,
                   anki_session.NO_PROFILE_DECKS)
        or reason.startswith(anki_session.OTHER_PROFILE.split("{")[0]))


def anki_needs_you(reason):
    """Is `reason` a wait on Anki that only you can end — Anki closed, a permission prompt (it doesn't answer as
    AnkiConnect should), another profile open, or none named yet / none holding your decks? (Alpha 2's try, T1: the
    window's one rule for amber, *needs you*.) A wait that clears by itself — you reviewing, Anki busy, another program
    writing to it, one slow answer — is not: the window shows it as a plain wait."""
    from app.connect import anki_session
    return isinstance(reason, str) and (
        reason in (ANKI_CLOSED, anki_session.CLOSED, anki_session.UNUSABLE, anki_session.NO_PROFILE_YET,
                   anki_session.NO_PROFILE_DECKS)
        or reason.startswith(anki_session.OTHER_PROFILE.split("{")[0]))


def holds_every(reason):
    """Does a wait with `reason` hold every episode, not only the one it stopped (laptop round 5 #24)? On battery, a
    wait on Anki (never ANKI_SLOW: Anki answers, one request of that episode's failed), Anki Miner's window open, or
    your list in another language, a Generate first on a gentle PC (Haya-LD): the pass ends there, every episode keeps
    its place, and the next look starts from
    the top — a later episode (or the next show) is never mined before the ones that waited. A list a Generate left
    unfinished (NO_LIST) too: it is the language's, never one episode's (alpha 6 try #6)."""
    if not isinstance(reason, str) or reason == ANKI_SLOW:
        return False
    return (reason in (ON_BATTERY, *GAP_LINES, ANKI_MINER_OPEN, SETTING_UP, NO_LIST)
            or reason.startswith(OTHER_LIST.split("{")[0])
            or anki_wait(reason))


# AnkiConnect's answers that name a refusal lasting until you act (IK-r2-2, PROVISIONAL): a deck, note type (model),
# note or field not found, or a note it can't create — matched in its message, ignoring case (`lasting_refusal`)
LASTING_REFUSALS = ("deck was not found", "deck not found", "model was not found", "model not found",
                    "note type not found", "note was not found", "note not found", "field was not found",
                    "field not found", "field is missing", "cannot create note")
ONE_NOTE_REFUSALS = ("note was not found", "note not found", "cannot create note")     # one episode's, never all


def lasting_refusal(error):
    """Does AnkiConnect's answer name a refusal that lasts (LASTING_REFUSALS)? The one rule `_anki_wait` reads for
    every caller: *Needs you* for these, the episode's own wait for every other answer."""
    text = str(error).casefold()
    return any(part in text for part in LASTING_REFUSALS)


def _anki_wait(url, resume=None, error=None):
    """A call to Anki that failed, as the wait it is (laptop round 5 #26): Anki is called closed only when its port
    refuses (`anki_session.look`); one that doesn't answer in time — its own sync, a laptop under load — is *busy*;
    one that answers now (that one request failed) is ANKI_SLOW, the episode's own wait. With Anki switched off for
    the run (SURASURA_NO_ANKI_SYNC: the suites, a developer's run) it is never asked: *it isn't open*. `error`: the
    AnkiError caught — Anki answered (`action`, `protocol`): a refusal that lasts (`lasting_refusal`: a deck or note
    type gone) is no wait but *Needs you* (review IK #3: never retried every 2 minutes in silence); any other answer
    (a profile switching, a sync, Anki closing: "collection is not available") is ANKI_SLOW (IK-r2-2)."""
    from app.connect import anki_session
    if error is not None and getattr(error, "kind", None) in ("action", "protocol"):
        if lasting_refusal(error):          # a deck, note type or field gone is the language's; one note, the job's
            return Needs("anki-refused", f"Anki turned down Connect's request: {error}",
                         whole=not any(part in str(error).casefold() for part in ONE_NOTE_REFUSALS))
        return Wait(ANKI_SLOW, resume=resume)
    if os.environ.get("SURASURA_NO_ANKI_SYNC"):
        return Wait(ANKI_CLOSED, resume=resume)
    state = anki_session.look(url)
    return Wait({"closed": ANKI_CLOSED, "unusable": anki_session.UNUSABLE, "open": ANKI_SLOW}.get(
        state, anki_session.BUSY), resume=resume)


def _wait_or_needs(error, resume, url=None):
    """A verb's CliError as the loop reads it: Anki or another writer busy → Wait (look again), else → Needs. Its
    `anki-closed` (any failed probe) is named by the session's look (`_anki_wait`). A list a Generate left unfinished
    (`list: unfinished`) is NO_LIST; a need naming the language's own trouble (`need`: a deck to choose, Anki Miner's
    setup) is that kind, once for the language (`Needs.whole`, alpha 6 try #6)."""
    if error.code == "anki-closed":
        return _anki_wait(url, resume)
    context = getattr(error, "context", None) or {}
    if error.code == "busy" and context.get("list") == "unfinished":
        return Wait(NO_LIST, resume=resume)
    if context.get("need"):
        return Needs(context["need"], error.message, whole=True)
    if error.code in ("anki-busy", "busy", "anki-miner-busy", "settings-unreadable"):
        say = {"anki-busy": REVIEWING, "anki-miner-busy": _miner_busy()}.get(error.code, error.message)
        if error.code == "anki-busy" and context.get("anki") == "busy":     # Anki busy with its sync (#370)
            from app.connect import anki_session
            say = anki_session.BUSY
        return Wait(say, resume=resume)
    return Needs(error.code, error.message)


def _miner_busy():
    """Anki Miner's BUSY as the wait says it: its setup running from Surasura (A2-6), else its window open."""
    from app.connect import anki_miner
    return SETTING_UP if anki_miner.setting_up() else ANKI_MINER_OPEN


def _miner_wait_or_needs(error, url=None):
    if error.kind == "busy":
        return Wait(_miner_busy(), resume="mining")
    if error.kind == "writer-busy":
        return Wait(WRITER_BUSY, resume="mining")
    if error.kind == "reviewing":
        return Wait(REVIEWING, resume="mining")
    if error.kind == "anki-closed":
        return _anki_wait(url, "mining")
    if error.kind == "absent":
        return Skip("Anki Miner isn't installed")
    from app.cli.verbs import _MINER_CODES
    needs = Needs(f"anki-miner-{error.kind}", error.message, whole=_MINER_CODES.get(error.kind) == "needs-you")
    if error.kind == "reimport" and isinstance(error.verdict, dict):
        needs.waiting = (error.verdict.get("waiting"), error.verdict.get("profile"))
    return needs


def one_file(record):
    """An audiobook record of one audio file: the only kind whose own subtitle can be its book's line-up
    (`own_subtitle`) — a reader skips the look (and its folder listing) for the rest."""
    return len([f for f in (record or {}).get("files") or () if isinstance(f, str) and f]) == 1


def own_subtitle(lang, ab):
    """Kura-AB3 / AB5: the paired audiobook `ab`'s (`library.audiobook_of_book`'s) own timed subtitle that could be its
    book's line-up -> (its audio file, the `.srt`): one audio file, an `.srt` — its transcript's copy in the library
    (`timing`), else the book's own beside its EPUB (`book_timing`) —, both on this computer; else None. The record and
    the disk alone (no cue read: `own_in_time` reads them). One rule for Connect's cards (`Steps._own_timing`) and the
    journey's ▶ and ⇄ on the book's lines (`own_lineup`)."""
    rel, own = ab.get("timing"), ab.get("book_timing")
    if not (rel or own) or len(ab.get("files") or ()) != 1 or not (rel or own).lower().endswith(".srt"):
        return None
    if rel:
        from app.path_utils import get_data_path
        srt = os.path.join(get_data_path(lang), *rel.split("/"))
    else:
        srt = own
    audio = ab["files"][0]
    if not _on_disk(audio) or not os.path.isfile(srt):
        return None
    return audio, srt


def own_in_time(srt, seconds):
    """Review S1: the subtitle `srt` timed to this audio — cues, its last ending inside the audio's length `seconds`
    (None: not known) and OWN_SLACK_S; a subtitle of a longer cut is another recording's. Reads its cues once a
    process while the file and `seconds` are as they were (`_IN_TIME`: a ⇄ press, a job — 17,000 cues ~70 ms)."""
    from app.connect import lineup
    stamp = (lineup.stamps([srt]), seconds)
    kept = _IN_TIME.get(srt)
    if kept is not None and kept[0] == stamp:
        return kept[1]
    found = lineup.srt_cues(srt)
    fits = bool(found) and not (isinstance(seconds, (int, float)) and seconds > 0 and
                                max(end for _s, end, _t in found) > seconds + OWN_SLACK_S)
    if len(_IN_TIME) >= 64:
        _IN_TIME.clear()
    _IN_TIME[srt] = (stamp, fits)
    return fits


_IN_TIME = {}           # `own_in_time`'s answers: {subtitle: ((its stamp, the audio's length), fits)}


def own_said(audio, srt, trusted):
    """AB-Q5's answer for an audiobook's own subtitle with no listen: a kept *not in time* (review r2 S1: never a clip
    heard out of time, even trusted); OWN_TRUSTED (*Trust my subtitles' timing* on: `trusted()`, asked only then); else
    the kept verdict, or None (never checked)."""
    from app.connect import lineup
    kept = lineup.spot_kept(lineup.spot_key(audio, srt))
    if kept == lineup.NOT_MATCHED:
        return kept
    return OWN_TRUSTED if trusted() else kept


def own_fits(said, synced):
    """Whether the spot-check's answer `said` lets the own subtitle be the line-up: heard in time or trusted — and,
    once Anki Miner's own line-up `synced` said this audio doesn't follow the book (nothing lined up, a grade of C or
    D), only heard in time (review B2: never a wrong clip)."""
    from app.connect import lineup
    doubt = synced.get("status") == lineup.NONE or (
        synced.get("status") == lineup.DONE and synced.get("grade") not in lineup.GOOD)
    return said in (lineup.MATCHED, OWN_TRUSTED) and not (doubt and said != lineup.MATCHED)


def own_lineup(lang, ab, trusted, in_time=own_in_time):
    """AUDIOBOOK-PLAY: `Steps._own_timing`'s look (*look only*) with no Connect running — the paired audiobook `ab`'s
    own timed subtitle as its book's line-up (`lineup.own`), or None: *Keep them together*, no such subtitle, not timed
    to this audio, not heard in time nor trusted (`trusted()`: *Trust my subtitles' timing*). Connect cuts that book's
    cards from it and never writes it down, so a reader of the line-ups as written (`lineup.lined`, `reach`) finds
    none: the journey's ▶ and ⇄ ask here first, as Connect's pick does (`line_up`). Never a listen, a stop or a write.
    `in_time`: S1's check (its cues read) — the ▶'s render hands one it keeps by the subtitle's stamp."""
    from app.connect import lineup
    if ab.get("lineup") == "kept":
        return None
    got = own_subtitle(lang, ab)
    if got is None:
        return None
    audio, srt = got
    synced = lineup.read(ab["key"]) if ab.get("key") else {}
    if not own_fits(own_said(audio, srt, trusted), synced) or not in_time(srt, ab.get("seconds")):
        return None
    return lineup.own(ab.get("key"), audio, srt)


def _on_disk(path):
    """A file really on this computer: there, and not a cloud placeholder (whose read would download it, RD-S1)."""
    try:
        st = os.stat(path)
    except OSError:
        return False
    return not (getattr(st, "st_file_attributes", 0) & _PLACEHOLDER)


def paired_video(pairing, find, on_disk=None, was=()):
    """The video a pairing names (`video_path`), on this computer -> its path; else one its item's origins marked
    moved named (`was`: `library.Moved.was`, or a call that reads it: only once the named path is gone); else, moved, the one `find(names, size)` (a video index's
    lookup) gives by its name and size, when its bytes say it is the paired video; else None. One rule for Connect
    (`Runner.video`) and the window's ▶ (`app/services/play.py`): the two never disagree. `on_disk`: "on this
    computer" as the caller asks it (▶'s looks: a share offline waited on once a round), `_on_disk` unless given."""
    from app.connect import videos
    named = pairing.get("video_path")
    if (on_disk or _on_disk)(named):
        return named                        # the named path is trusted as it is: never read (a stat only)
    if pairing.get("producer") == "source":     # a marked row stands in for its own item's source record only: hato's
        left = moved_video(was() if callable(was) else was, on_disk)    # and a link's are judged by their bytes below
        if left:
            return left
    size = pairing.get("video_size")
    found = find([os.path.basename(named)], size if isinstance(size, int) and size > 0 else None)
    # away from its named path, a file of that name and size is the paired video only when its bytes say so
    # (09-hato-layer v2 §1.1): another episode under the same name is never mined as this one. A source
    # folder's record keeps the video's key as `video_key` (its row is keyed by the origin: SRC B1), and one
    # with no key takes no moved video; every other record is judged as before Sources (review H14)
    if pairing.get("producer") == "source":
        key = pairing.get("video_key")
        refused = found is not None and (key is None or videos.content_key(found) != key)
    else:
        refused = found is not None and videos.content_key(found) != pairing.get("content_key")
    if refused:
        log.info("Connect: %s has the paired video's name and size but not its content; not used", found)
        return None
    return found


def moved_video(was, on_disk=None):
    """D5 (Kura's MV-A5: a `moved_to` mark is never trusted alone): the first video an origin marked moved named that
    is still on this computer at the size the store recorded -> its path (a stat, as a pairing's own path is: a file
    of another size there now is another file); else None. `was`: `library.Moved.was` ((path, size), the newest origin
    first)."""
    for path, size in was or ():
        if (on_disk or _on_disk)(path):
            try:
                if size is None or os.stat(path).st_size == size:
                    return path
            except OSError:
                continue
    return None


def video_left(pairing, root, reachable=None):
    """MV-2: the folder a source folder's episode's video was in (its record's `video_path`), when the video isn't
    there any more while the source folder it was read from is (`root`: that folder's path, `library.Moved.root`; one
    that can't be reached — a drive unplugged, a share offline — is no move: the store's own rule, `sources._lost`)
    -> that folder; else None (another program's record, no video named, one outside that source folder — its own
    drive may be the one unplugged —, the video there: a cloud placeholder of it too, it isn't downloaded, it didn't
    move). A stat or two, never a listing. One rule for Connect's *No video* line
    and ▶'s. `reachable(root)`: whether the source folder is there, as the caller asks it (▶'s looks: a share
    offline waited on once a round), `os.path.isdir` unless given."""
    if (pairing or {}).get("producer") != "source" or not isinstance(root, str) or not root:
        return None
    named = pairing.get("video_path")
    if not isinstance(named, str) or not os.path.isabs(named):
        return None
    from app.library_store import path_key
    if not path_key(os.path.abspath(named)).startswith(path_key(os.path.abspath(root)).rstrip("/") + "/"):
        return None
    if not (reachable or os.path.isdir)(root):
        return None
    if os.path.lexists(named):
        return None
    return os.path.dirname(named)


_MOVED_HEAD, _MOVED_TAIL = MOVED.split("{")[0], MOVED.split("}")[1]


def moved_folder(reason):
    """The folder MV-2's line names (`MOVED`), or None for any other reason."""
    if isinstance(reason, str) and reason.startswith(_MOVED_HEAD) and reason.endswith(_MOVED_TAIL) and \
            len(reason) > len(_MOVED_HEAD) + len(_MOVED_TAIL):
        return reason[len(_MOVED_HEAD):-len(_MOVED_TAIL)]
    return None


def no_video(reason):
    """Is `reason` a wait for the episode's video — *No video* (`NO_VIDEO`), or MV-2's moved line (`MOVED`)?"""
    return reason == NO_VIDEO or moved_folder(reason) is not None


def origin_of(pairing):
    """The original an item's text was copied from, as its origin record names it (`producer` "source": a folder's
    look, or + Add's / a drop's, `via` "add") -> its path; else None. One rule for Connect and the window's ▶."""
    origin = (pairing or {}).get("origin") if (pairing or {}).get("producer") == "source" else None
    return origin if isinstance(origin, str) and origin else None


def beside_origin(pairing, exts=None, unlisted=None, listings=None):
    """K21 (laptop fixes): the video beside the original an item's text was copied from (`origin_of`), with its name,
    on disk -> its path; else None (no record, another producer's, none there, a placeholder). A listing and a stat,
    never a read. Qt-free: Connect's `video()` asks it after `beside(subtitle)`; ▶ asks it too, with `exts`,
    `unlisted` and `listings` as `beside` takes them (an audio item's ▶; a share offline; a round of ▶'s looks)."""
    origin = origin_of(pairing)
    return beside(origin, exts, unlisted, listings) if origin else None


def beside(subtitle, exts=None, unlisted=None, listings=None):
    """A video next to the subtitle with its name (`Show - 05.mkv` for `Show - 05.ja.srt`), on disk -> its path; None
    when there's none, `unlisted` when its folder can't be listed (a share offline: the window's ▶ says so). `exts`:
    what is looked for, the video extensions unless given (an audio item's ▶ looks for audio). `listings` ({folder: its
    names}, a caller's own — + Add's many files, ▶'s round of looks): each folder listed once across calls (H6), one
    that couldn't be listed too (False: a share offline is tried once, never once a file)."""
    from app.episode_names import video_stems
    folder, name = os.path.split(subtitle)
    stems = video_stems(name)               # LM1a: its stem, without the marks the one rule reads, NFC and NFD
    names = listings.get(folder) if listings is not None else None
    if names is None:
        try:
            names = {n.lower(): n for n in os.listdir(folder or ".")}
        except OSError:
            names = False
        if listings is not None:
            listings[folder] = names
    if names is False:
        return unlisted
    for s in stems:
        for ext in exts or VIDEO_EXTENSIONS:
            found = names.get((s + ext).lower())
            if found and _on_disk(os.path.join(folder, found)):
                return os.path.join(folder, found)
    return None
