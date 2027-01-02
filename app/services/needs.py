"""*Needs you*'s entries (W3.2 S3; the window's spec A2 #69–70, G4–G7, 06 E8 / E10 / E11, G1.6's n15, P1.2-1; RUNBOOK
§1's *Needs you* row and §5a IK-2, IK-3, IK-8): what the page lists, in order, as plain tuples the window paints. Qt-free,
Tk-free, pandas-free (the import guard); nothing here reads or writes the store.

`entries(view, failures, connect, seen, offline_roots, asks, answered)` -> [Entry], in the page's order:
- **the bulk answer** at the top: *Find all missing videos (N in M shows)* once two shows or more have no video, *Keep
  all their words* · *Remove all* once two shows or more have files gone (lean 4). *Remove all* never counts a file
  under an offline root (IK-8): those are the offline entry's, never a show's.
- **each show, two kinds of card, never one** (IK-2): *a file gone* (`file-gone`: the content file itself isn't on disk,
  the store's `availability` = missing — the view's `Episode.missing`; one line per missing file of Current, wherever
  it stands: *Choose file…* · *Choose a folder…* → the writer's `relink`, *Keep its words*, *Remove*) and *no
  video* (`no-video`: the content is there and Connect's job for it waits on its video, `runner.NO_VIDEO`: *Find
  videos* · *Link these · N* → the writer's `link_video`, never `relink`; alpha 4 M1: never a book's, and no *Mine
  the text only*). Shows in Current's order; a show with both gets both cards, its gone files first.
- **9a's questions** (IK-3, `Store.rename_asks()` read on the reader's worker by `asks_of`): *Is this the one from …?*
  with the missing files it may be; *This one* → `relink`, *It's new* → `its_new`.
- **a source folder that is GONE** (T6, Sonic 2026-10-24: "Yes your lean is exactly what i'd do"): one card per
  folder the looks found moved or deleted while its drive is there (`source_looks.gone`: the summary's rows, handed in
  by the window as `gone_folders`) — never one only away (an unplugged drive, a NAS down: the offline line's). It names
  the folder, where it was and the shows it held: *Find its new folder…* (`SourceLooks.find_new_folder`, MV-1's join),
  *Stop reading it* (the writer's `stop_reading`, one Undo) and *Keep waiting* (the offline line's own dismissal). A
  Finished show's folder, or one whose episodes a look already reads elsewhere, leads with *Stop reading it*.
- **a folder whose files are mostly gone as ONE entry** (K3, alpha 4: a moved or deleted folder of copies made one card
  per show it held — 3,000 of them for Mattias): a library folder holding FOLDER_MIN gone files of two shows or more,
  more than half of its files gone, is one `files-folder` card (the top-most such folder) holding every gone line under
  it — *Choose a folder…* (`match_tree`: each file by its place under the folder, then by its name) · *Remove* (one
  Undo); its shows' cards keep only the files left outside it. **The library mostly gone** (K1, Mattias's note 3: a
  reinstall over the same folder found the old record with every file gone): LIBRARY_MIN gone files of two shows or
  more, more than half of Current's files, never under an offline root, is ONE `library-gone` card first, folding in
  every show's and folder's — *Start fresh* (`SourceLooks.fresh`: the old library backed up in the trash, never
  deleted) · *Choose a folder…*; a card until answered (asked once, Sonic 2026-10-27: "Your lean is good").
  **The library folder emptied** (A5K-2, Sonic ✅ 2026-10-28: Mattias's "fresh start" — he deleted Surasura's folder and
  unzipped it again in the same place; the record, kept elsewhere, came back with his removed files kept out): the
  store's note (`Store.note_emptied`, the run's first look, before a copy is put back; handed in as `emptied`) is ONE
  `library-emptied` card first — *Start fresh* (K1's: the old library in one dated backup, nothing deleted) · *Keep my
  old library* (the card off for good, `stop_asking`; emptied again later, it asks again).
- **an offline root as ONE entry** (E8, IK-8): *Drive E: is offline — 312 files* (`find_offline` finds the roots on a
  worker: the library folder not there, or a folder in it that links to a drive or share that isn't); it offers *Keep
  their words* and never *Remove*.
- **the failures** (`status.Snapshot.needs_you`, W3.5's: seen once looked at, still listed): *Open the logs folder* ·
  *Save logs to a file…*; one card per text, *· 2 times* when it came again (Kantan-B1); a failed Generate's (the
  window's, `source` `generate`) offers *Generate again* · *Report a problem* first, its log's path in its hover.
- **Connect's entries** (`read_connect`: `connect.status`'s record, newest first, plus the ledger's gaps): its own words
  and its kind's action — `not-timed` *Check again* (`connect.actions.check_again`, the row's own: Kantan-B2, AUDIT
  B4), *Change its video…* (Kantan-B5, Mattias's #421: the window's `mine_actions.change_video`, hidden until it is
  hooked — `WIRED_LATER`) then *Mine anyway* (`connect.actions.mine_anyway`), `no-pairing` *Ask hato again*
  (`connect.hato.backfill`), a failure Connect logged *Open the logs folder*; every one *Dismiss* (`status.dismiss`). A
  gap (*lost track*) offers *Make their cards* (no callable yet: hidden, `WIRED_LATER`) and *Leave them* (answered here).
- **Known from Anki's one-time question** (laptop round 7 #43, ⭐ B3-1 A): the cards you had already suspended / marked
  when *Count as known in Anki* first read them (or first after its states, decks or profile changed) are kept as an
  offer, never marked by themselves (`connect/known_signal.py`); this is where 3.0 asks it — *You'd already suspended
  and marked 40 cards in Anki: mark their words known?* · *Mark them known* (`known_signal.accept_offer`) · *Leave them*
  (`decline_offer`). Read with Connect's record (`known_offer`, read-only); answered, it is gone.
- **The cards already green** (SWAP-GREEN b, PROVISIONAL words): the cards carrying the Swap flag, unsuspended, when a
  flag alone came to mean Swap (`connect/review_loop.py`'s first read) — *12 cards already had a green flag: swap them
  too?* · *Swap them* (`review_loop.accept_offer`, then a sync) · *Leave them* (`decline_offer`). Read with Connect's
  record (`green_offer`, read-only); answered, it is gone.
- **the shows behind the backlog** (Michi-C, A7B-1…A7B-3 PROVISIONAL; Sonic 2026-10-29 "Genius"): ONE card while a
  show 順's deck's new cards came from is on this PC and waits in New arrivals (`backlog_offer`: `modules/junban/
  backlog_shows`' last offer, read-only) — *Your 2,300 new cards come from 14 shows; 12 are on this PC. Add the 3
  that aren't in your list yet?* · *Add them* (the window's writer, `place(ids, "soon")`: one Undo) · *Leave them*
  (answered; a show placed since, or a new one waiting, asks again).
- **Anki Miner out of date** (Michi-U, alpha 9.1 try): ONE line while titles wait only because the Anki Miner installed
  is older than the approved one (`miner_update(view)`: `am_release.update_for` the kinds the view's unmined items wait
  on — books and texts, audiobooks and podcasts) — *Update Anki Miner to 3.11.0 to make cards from your books and
  texts* · *Update* (Surasura's own install route: the approved release, checked by its sha256; it asks first). No
  *Dismiss*: it goes by itself once Anki Miner is updated, by that button or by hand (`setup.follow_install`).
- **Connect's cards outside Surasura's deck** (Michi-DK, PROVISIONAL): ONE card while cards Connect made for this
  language are in another deck than the one Surasura shows for new cards and 順 keeps in order (`deck_strays`:
  `connect/decks.strays`, read-only) — made before a run named that deck, in Anki Miner's own — *12 cards Surasura made
  are in "Japanese::Anki Miner", not "Japanese::Mining Deck", the deck Surasura keeps in order.* · *Move them to …*
  (`connect/decks.move`: a snapshot, its toast's Undo) · *Leave them* (answered: these decks; another deck asks again).
- **Connect's shelf** (Kyou-SH, PROVISIONAL): ONE card while cards Connect made sit on its shelf (Connect's record's
  `shelf`; Connect no longer shelves at the cap — Sonic 2026-11-20 — so these are the cards an older version, or a
  show's *remove*, set aside) — *236 cards made for you are set aside.* · *Put back* (`connect/switch.put_back`: each restore point
  still holding cards) · *Leave them* (answered until the shelf takes more); only while Cards made for you is on.
- **Tidy** (Kyou-SH2, PROVISIONAL): ONE card after Tidy deleted cards Connect made that you never studied (by itself past
  1.5 × your limit, or your *Tidy now*; Connect's record's `tidied`, the newest not undone) — *12 unstudied cards
  deleted, a copy kept.* · *Undo* (`connect/tidy.act_undo`: the backup put back, byte for byte) · *OK* (answered: this
  tidy; the next asks again); only while Cards made for you is on. Kyou-SH3: a tidy whose backup didn't read back
  (`tidy_unsaved`: nothing deleted) is ONE card too — *Nothing deleted: …* · *OK*.
- **setup's first cards** (SRC S1 + D1, Sonic ✅ 2026-10-16): setup's first scan of the folders the shows and books are in
  logs nothing, so Connect makes no card for them by itself; once its sort screen put some in the mine line
  (`setup_wizard.sorted_offer`, Mado-O), it offers ONE line (`offer`, kept in the seen file): *Make cards for your first 20 episodes?* · *Not now* — either answer takes it off for good.

An entry's `actions` are names only; the window maps each to its call and hides the names in `WIRED_LATER` until a
callable is set. `badge(entries)` counts the unseen ones (P1.2-1: seen ones stay listed and stop counting).

**Seen and answered** (lean 5): the store's entries' keys live in the local data folder, `needs_seen_<lang>.json`
(never settings.json), written whole and atomically, on the window's worker (`mark_seen`, `answer`). An entry's key
names what it holds (a show's key moves when another of its files goes missing, so it counts again). *Keep its words*
and *Leave them* are answers kept in the same file (the file stays missing and counted, L2.2 05 §9b: nothing in the
store changes); Connect's entries are seen through Connect's own `seen_at` (`status.mark_seen`, `mark_all_seen`). No
key falls off by age or count: `prune` takes out those whose trouble is gone (a file back on disk, a drive plugged in
again — asked again the next time it goes offline).

`find_videos(language, need, settings)` (a worker; never writes, never opens a video, never a cloud placeholder): for each
line of a *no video* card, the show's own folder, then the library's own folders (the sources the store reads, as
Connect's video index reads them; alpha 6 try #5 — they hold every show, so only a video named like this one: a folder
on its path, the source's own or its file name), then the video folders you added (`connect_video_folders`) — each
with its subfolders `videos.DEPTH` deep — for a video whose episode number (`view_rows.episode_number`) is the line's
-> [(label, path or None, why)]. The first place with one wins; two in one place is no answer (Connect never
guesses), unless one of them sits in a folder named like the show. `find_all` does every card with one listing.
"""
import hashlib
import json
import os
import re
import threading
import time
from collections import namedtuple

from app import ankiconnect_addon, library_store, manga_pages, path_utils
from app.services import view_rows

Entry = namedtuple("Entry", "key kind title lines actions unseen say data", defaults=("", None))
#   key: stable while it holds the same things (its seen key); kind: one of KINDS or Connect's own kind; lines:
#   NeedLine; actions: names (the window maps them); say: the card's line of plain words; data: what its actions act on
NeedLine = namedtuple("NeedLine", "key text item_id label number rel_path actions")
#   one episode (or a 9a candidate): `item_id` the item its actions act on, `rel_path` its file in the library
Root = namedtuple("Root", "path rel label files", defaults=(None,))
#   an offline root: `path` the folder that isn't there, `rel` its place in the library ('' the whole library),
#   `label` *Drive E:*; `files` (None: Current's files under it, as the view holds them)

BULK, GONE, NO_VIDEO, ASK, OFFLINE, FAILURE, GAP = ("bulk", "file-gone", "no-video", "rename-ask", "offline", "failure",
                                                    "gap")
FIRST_CARDS = "first-cards"         # D1: setup's first scan took shows in; their cards are made only if you say so
# Kantan-B2b (Sonic 2026-11-19: "Not now is not a yes"): D1's *Not now*, kept as its own key — FIRST_CARDS stays
# unanswered, so nothing mines by itself (`inbox.first_run_waits`), and its line stays, only *Make cards* on it
FIRST_CARDS_NOT_NOW = "first-cards:not-now"
KNOWN_OFFER = "known-offer"         # #43: Known from Anki's first read, asked once (B3-1 A)
GREEN_OFFER = "green-offer"         # SWAP-GREEN b: cards already green when green alone meant Swap, asked once
SPOILER_OFFER = "spoiler-offer"     # SPOILER-SAFE D2: never-studied cards with a sentence from what you haven't watched
# A3W-6 (Sonic, 2026-10-24 night): Connect's episodes wait on Anki for you (closed, a permission prompt, another
# profile or none: `runner.anki_needs_you`) — one line, read from Connect's record, gone by itself once Anki opens
ANKI_WAIT = "anki-wait"
# T6 (Sonic 2026-10-24): a source folder moved or deleted while its drive is there — never one only away
FOLDER_GONE = "folder-gone"
# K3 / K1 (alpha 4): a library folder's files mostly gone, and the library's — one card each, never one per show
FILES_FOLDER = "files-folder"
LIBRARY_GONE = "library-gone"
LIBRARY_EMPTIED = "library-emptied"   # A5K-2: the library folder held none of the record's files at this run's start
AUDIOBOOK_ASK = "audiobook-ask"       # Hon (H-8): is this audiobook that book? Asked once per pair, the answer kept
AUDIOBOOK_FIND = "audiobook-find"     # Hon (a5-2): after a *No*, find its book — or it has none (never asked again)
AUDIOBOOK_TRANSCRIPT = "audiobook-transcript"   # Hon (a6, H-13): an audiobook's transcript isn't its book's: not used
AUDIOBOOK_LINEUP = "audiobook-lineup"   # Michi-AB Stage B: nothing of an audiobook lined up with its book — together?
BACKLOG_SHOWS = "backlog-shows"       # Michi-C (A7B-3): the shows behind 順's deck's new cards, on this PC, not listed
SETTINGS_FOLDER = "settings-folder"   # a6 settings import (SI-3): a video folder the imported settings name isn't here
# Michi-U (alpha 9.1 try): titles wait only because the Anki Miner installed is older than the approved one
MINER_UPDATE = "miner-update"
DECK_STRAYS = "deck-strays"           # Michi-DK: Connect's cards in another deck than the one Surasura shows
# Michi-NS (3.0.1, SPEC no-subs §3; NS-2): videos with no subtitles, ONE card: *Find them with hato* (once hato takes a
# list and you haven't said yes) and, per show, *Make them from the audio* (Anki Miner 3.11's `transcribe`)
NO_SUBS = "no-subs"
# 06-manga-read-the-pages.md (PROVISIONAL words): manga volumes that are only page images, ONE card, a line per volume:
# *No text yet* · *Read its pages* (Anki Miner 3.13's `ocr`)
MANGA_RAW = "manga-raw"
SHELVED = "shelved"                   # Kyou-SH (PROVISIONAL): cards Connect made sit on its shelf — said, Put back
TIDIED = "tidied"                     # Kyou-SH2 (PROVISIONAL): Tidy deleted Connect's never-studied cards — said, Undo
DELETED = "deleted"                   # Kyou-DW (PROVISIONAL): cards you deleted in Anki — asked why, an Undo each
OLD_DELETES = "old-deletes"           # Kyou-DW (PROVISIONAL): the deletes from before it asked — forget them, once
SWAPPED = "swapped"                   # Kantan-SL (PROVISIONAL): Swap made a card from another line — said, Undo
SWAP_WAITS = "swap-waits"             # Kantan-SL (PROVISIONAL): a swap's word has no other line yet — said once
SWAP_MEND = "swap-mend"               # SWAP-KEEP s4 (PROVISIONAL): words with two cards from earlier swaps — suspend?
MORE_CARDS = "more-cards"             # ONB-4 (PROVISIONAL): a small start's cards nearly studied — *Ready for more?*, once
MORE_AT = 10                    # new cards waiting in Anki (the bar's *Anki · N waiting*) at most: "nearly studied"
VOICE_SETUP = "voice-setup"           # VOICE-SETUP (PROVISIONAL): cards first wait for the AI voice — *set it up*, once
CARD_SOUND = "card-sound"             # AUDIO-FILL (PROVISIONAL): cards with no sentence audio your library has — *Add sound*
AUTO_MOVED = "auto-moved"             # AUTO-SAY (PROVISIONAL): Automatic moved your level — said once a move, *OK*
FOLDER_MIN = 10                 # gone files (of two shows or more) before a folder is one card
LIBRARY_MIN = 20                # gone files (of two shows or more) before the library is one card
KINDS = (BULK, GONE, NO_VIDEO, ASK, OFFLINE, FAILURE, GAP, FIRST_CARDS, KNOWN_OFFER, ANKI_WAIT, FOLDER_GONE,
         FILES_FOLDER, LIBRARY_GONE, LIBRARY_EMPTIED, AUDIOBOOK_ASK, AUDIOBOOK_FIND, AUDIOBOOK_TRANSCRIPT, SETTINGS_FOLDER,
         BACKLOG_SHOWS, AUDIOBOOK_LINEUP, MINER_UPDATE, NO_SUBS, MANGA_RAW, DECK_STRAYS, SHELVED, TIDIED, DELETED, OLD_DELETES,
         SWAPPED, SWAP_WAITS, MORE_CARDS, VOICE_SETUP, CARD_SOUND, GREEN_OFFER, AUTO_MOVED, SWAP_MEND, SPOILER_OFFER)
# action names the window hides until P4.1 sets their callable (RUNBOOK §2). Alpha 4 M1: *Mine the text only* is gone
# (it opened Anki Miner's own window — Sonic 2026-10-27: "I honestly don't want to ever have to open anki miner. Ever.")
WIRED_LATER = frozenset(("make_cards", "try_again", "change_video"))   # (K1's *Start fresh*: `SourceLooks.fresh`)
GENERATE_ACTIONS = ("generate_again", "report")      # Kantan-B1 (A1): a failed Generate's way on, before its logs
# Connect's kinds and their one action beside *Dismiss* (`connect_window.HOW`'s, as the Qt window offers them now)
# Kantan-B2 (AUDIT B4, Sonic's yes 2026-11-12): *Not timed* offers *Check again* first — a subtitle re-timed by hand
# Kantan-B5 (Mattias's #421; PROVISIONAL): then *Change its video…* — an episode linked to another episode's video picks
# again (the rows' own `mine_actions.change_video`: the pick linked, its timing checked again), before *Mine anyway*
# NEEDS-PLAY (PROVISIONAL): then *Play* (*Check again* stays first, Sonic's yes) — look before you decide: ▶'s
# press, the video Connect checked opened in your player with the subtitle it checked, at the stretch tsubasa flagged
# (the window's `NeedsYou._do_play_timing`)
CONNECT_ACTIONS = {"not-timed": ("check_again", "play_timing", "change_video", "mine_anyway"),
                   "no-pairing": ("ask_hato",),
                   # FRICTION-SETTINGS (UXDEBT-CONNECT 11, PROVISIONAL): *Report a problem* first, its line written
                   # in (as a failed Generate's, GENERATE_ACTIONS), then the logs
                   "repick": ("report", "open_logs"),
                   # Mattias #5: a part Anki Miner stopped on twice — *Try again* (the rows' own ask, `mine_actions`)
                   "mine-failed": ("try_again", "open_logs"), "error": ("report", "open_logs"),
                   # Michi-RM3: words Anki refused alone — *Skip this word* (`connect.actions.skip_refused`). Kantan-B2
                   # (AUDIT B5, Sonic's yes): never *Try again* — Anki refused them for good (not transient), so a try
                   # fails the same way (#ZHFKV0: 24 of them); the row's own *Try again* stays for the part
                   "mine-refused": ("skip_words",),
                   # Michi-AB Stage B (AB-Q2): the speech model's one question — *Download it* · *Not now*
                   "speech-model": ("get_speech_model", "no_speech_model"),
                   # Kura-AB2 (PROVISIONAL): a book about to be mined with no audiobook paired — *Pick its audiobook…*
                   # · *Mine without audio*
                   # (Iro-AA's *Make AI audio (beta)* between them retired, AUDIO-FILL: Card sound voices a book's
                   # cards as they come due, whatever the answer)
                   "book-audiobook": ("pick_audiobook", "no_audiobook"),
                   # Kura-AB3 A2 (PROVISIONAL): a book lined up — its earlier text-only cards get the narrator's voice
                   "book-add-audio": ("add_audio",),
                   # AM-FIX 2 (the lead's ruling 2): a swap an Anki Miner without `render` can't make — *Update*
                   # (Michi-U's route: the approved release, asked first; `runner.SWAP_UPDATE_NEED`)
                   "swap-update": ("update_miner",),
                   # AM-DICT: the learner's own dictionaries after Anki Miner's update: its window, once
                   "anki-miner-reimport": ("open_miner",),
                   # ... and what Surasura sets up itself (its recommended ones after that update): run from here
                   "anki-miner-setup": ("finish_miner_setup",)}
SEEN_VERSION = 1
_NO_VIDEO_REASON = "No video: its video isn't on this computer (or isn't downloaded yet)."   # runner.NO_VIDEO's words

STRINGS = {
    # a6 settings import (SI-3, PROVISIONAL)
    "settings_folder_title": "A video folder in your imported settings isn't on this computer: {path}",
    "settings_folder_say": "Surasura looks there for an episode's video. Find where it is on this computer, or stop "
                           "looking there.",
    # Hon (H-8 PROVISIONAL): an audiobook Surasura isn't sure reads that book
    "abook_title": "Is this audiobook 「{audio}」 the book 「{book}」?",
    "abook_say": "{files}. Surasura isn't sure they're the same book: your answer is kept, and it never asks about "
                 "these two again.",
    "abook_files_one": "1 file", "abook_files": "{n} files", "abook_files_more": "{first} … {last}",
    # Hon (a5-2, Sonic 2026-10-28: after a *No*, "offer that they find the book")
    "abook_find_title": "Which book does the audiobook 「{audio}」 read?",
    "abook_find_say": "{files}. Not 「{book}」, you said. Find its book in your library or on your computer, or tell "
                      "Surasura it has none: it won't ask again.",
    "abook_find_say_none": "{files}. Not that book, you said. Find its book in your library or on your computer, or "
                           "tell Surasura it has none: it won't ask again.",
    # Kantan-B3 (PROVISIONAL; Mattias 2026-11-12): an audiobook brought in alone, asked about at once
    "abook_alone_title": "「{audio}」 is an audiobook. Which book is it?",
    "abook_alone_say": "{files}. Find its book in your library or on your computer, or tell Surasura it has none: it "
                       "won't ask again.",
    # Hon (a6, H-13 PROVISIONAL): a transcript beside an audiobook that its book doesn't hold — never used in silence
    "abook_transcript_title": "The transcript beside 「{audio}」 doesn't match 「{book}」",
    "abook_transcript_say": "Only {share} of its lines are in that book, so it's another edition's or another "
                            "book's: Surasura doesn't use it. The book's words count, as they did.",
    "abook_transcript_say_none": "Its lines aren't in that book, so it's another edition's or another book's: "
                                 "Surasura doesn't use it. The book's words count, as they did.",
    # Michi-AB Stage B (Sonic 2026-11-02, PROVISIONAL): Anki Miner lined up nothing of an audiobook with its book
    "abook_lineup_title": "This audiobook doesn't match 「{book}」",
    "abook_lineup_say": "{files}: Anki Miner listened and found none of the book's sentences in it. Keep them "
                        "together (listen alongside; the book's cards come without sentence audio), or separate them "
                        "(the audiobook becomes its own title again)?",
    "anki_closed_title": "Anki isn't open: {n} wait for it",
    "anki_needs_title": "Anki needs you: {n} wait for it",
    # Mado-N (Sonic 2026-10-31, MA-1 / MA-2): AnkiConnect may be missing — Mado-A's words (`ankiconnect_addon`)
    "anki_no_addon_title": ankiconnect_addon.NO_CONNECT + ": {n} wait for it",
    "anki_unsure_title": ankiconnect_addon.UNSURE + ": {n} wait for it",
    "anki_one": "1 episode", "anki_n": "{n:,} episodes",
    # Michi-U (alpha 9.1 try, Sonic: "if anki miner has an update, it would show in needs you right?")
    # Michi-NS (PROVISIONAL words, SPEC §9; Mado tunes them)
    "no_subs_title": "{n} videos have no subtitles yet", "no_subs_title_one": "A video has no subtitles yet",
    "no_subs_line": "{title} ({n})",
    "manga_title": "{n} manga volumes have no text yet", "manga_title_one": "A manga volume has no text yet",
    "manga_line": "{title}: No text yet", "manga_line_why": "{title}: No text yet. {why}",
    "manga_line_outside": "{title}: No text yet. Add the folder above it to Surasura's folders to read it: its text is "
                          "written beside it",
    "manga_say": "Anki Miner can read their pages on this computer, one volume at a time. Each then comes in as a book "
                 "does, in parts of about 20 pages.",
    "manga_say_one": "Anki Miner can read its pages on this computer. It then comes in as a book does, in parts of "
                     "about 20 pages.",
    "manga_say_none": "Anki Miner reads a volume's pages, and it isn't on this computer: get it in Settings → Tools.",
    "manga_say_old": "Reading a volume's pages needs a newer Anki Miner: update it in Settings → Tools.",
    "no_subs_say_both": "hato can look for them online, by each show's title. Anki Miner can make each one's subtitle "
                        "from its audio, on this computer: a misheard word can happen.",
    "no_subs_say_make": "Anki Miner can make each one's subtitle from its audio, on this computer, a show at a time: "
                        "a misheard word can happen.",
    "no_subs_say_hato": "hato can look for them online, by each show's title (jimaku.cc, with your jimaku key).",
    # Zh-H (PROVISIONAL): a Chinese library's card — hato 1.3's Chinese sites, each on the learner's own free key
    "no_subs_say_both_zh": "hato can look for them online, by each show's title (assrt.net, then OpenSubtitles, with "
                           "your own keys in hato). Anki Miner can make each one's subtitle from its audio, on this "
                           "computer: a misheard word can happen.",
    "no_subs_say_hato_zh": "hato can look for them online, by each show's title (assrt.net, then OpenSubtitles, with "
                           "your own keys in hato).",
    "miner_update_title": "Update Anki Miner to {version} to make cards from your {what}",
    "miner_update_say": "{n} for it. Surasura downloads Anki Miner {version} from its own GitHub release, checks it "
                        "and opens its installer: it asks first. Surasura makes their cards by itself once it's updated.",
    "miner_update_one": "1 title waits", "miner_update_n": "{n:,} titles wait",
    "bulk_title_files": "{n:,} files are gone in {m:,} shows",
    "bulk_title_videos": "{n:,} episodes in {m:,} shows have no video",
    "bulk_title_both": "{m:,} shows are missing files or videos",
    "bulk_say": "One answer for every show below, or answer each card on its own.",
    "find_all": "Find all missing videos ({n:,} in {m:,} shows)", "keep_all": "Keep all their words ({n:,})",
    "remove_all": "Forget every missing file ({n:,})",
    "gone_title_one": "{title} · {ep}'s file is gone", "gone_title_n": "{title} · {n:,} {unit}' files are gone",
    "gone_say": "Its words still count until you choose: point it at its file, keep its words, or remove it to the "
                "trash (30 days).",
    "gone_line": "{label} · not at {rel}",
    "ask_title_one": "Is {name} the one from {old}?", "ask_title_n": "Is {name} one of these {n} missing files?",
    "ask_say": "It turned up at {rel} with the name, size and date of a missing file. Surasura never guesses: choose "
               "the one it is, or say it's new.",
    "ask_line": "{title} · was {rel}",
    "folder_title": "{name} isn't in {parent} any more",
    "folder_held": "It held {shows} · {episodes}.", "folder_held_none": "It held {shows}.",
    "folder_finished": "It held {shows} · {episodes}, all Finished: nothing is left to mine from it.",
    "folder_read_now": "Its episodes are read from {found} now: stop reading the old folder.",
    "folder_found": "They're in {found} too: Find its new folder… joins them there, never as a second copy.",
    "folder_found_finished": "They're read from {found} too: stop reading the old folder, or Find its new folder… "
                             "joins them there.",
    "folder_moved": "Moved it? Find its new folder…: its episodes join their show there, never as a second copy.",
    "folder_stay": "Whatever you choose, its episodes stay in your library.",
    "shows_more": "{shows} and {n:,} more", "shows_and": "{a} and {b}",
    "episode_one": "1 episode", "episode_n": "{n:,} episodes",
    "offline_title": "{label} is offline — {n} files", "offline_title_one": "{label} is offline — 1 file",
    "files_folder_title": "{n} files are gone from {folder}",
    "files_folder_title_library": "{n} files are gone from your library folder",
    "files_folder_say": "{shows} were in it. Moved it? Choose its folder… to point them at their files there, or "
                        "remove them from your library (Undo brings them back).",
    "library_title": "Most of your library's files are gone ({n} of {total})",
    "library_say": "Was Surasura installed again, or its library moved? Sort my library again clears its order "
                   "into a backup (nothing is deleted) and reads your folders again; choose a folder… if you moved "
                   "its files.",
    "emptied_title": "Your library folder was emptied: sort your library again?",
    "emptied_say": "Surasura found this library from before ({n} files), but its folder holds none of them now. "
                   "Sort my library again clears its order into a backup (nothing is deleted) and reads your folders "
                   "again. Keep my old library carries on with it: its places, and the files you removed stay out.",
    "offline_say": "Its files keep their places and their words. They come back by themselves once it's connected.",
    "drive": "Drive {d}", "folder": "The folder {p}",
    "gap_title": "Surasura lost track of your moves {span}: {n} {noun} in the top 20 {have} no cards",
    "gap_span": "from {a} to {b}", "gap_until": "until {b}",
    # MINED-BY-PRESS (PROVISIONAL): the one gap that is no lost track — episodes an older Surasura took for mined
    "gap_pressed": "{n} {noun} in the top 20 {have} only the cards you picked one by one",
    "gap_uncarded": "{n} {noun} in the top 20 {have} no cards of {own} own",     # (one holds none: its press moved away)
    "first_title": "Make cards for your first {n} episodes?", "first_title_one": "Make cards for your first episode?",
    "first_say": "Your shows came in from your folders without cards: Surasura asks before it makes any.",
    "first_say_later": "No cards are made until you press Make cards. Mine now makes one episode's.",
    # ONB-4 (PROVISIONAL): a small start's one-time *Ready for more?*
    "more_title": "Your first {n} episodes' cards are nearly studied. Ready for more?",
    "more_title_one": "Your first episode's cards are nearly studied. Ready for more?",
    # VOICE-SETUP (PROVISIONAL words, Sonic § 108): cards first wait for the AI voice
    "voice_title": "Some cards need the AI voice: set it up",
    "voice_say": "{n} of your cards have no real sound to cut from. The AI voice can read their sentences, made on this "
                 "computer.",
    # NEEDS-FIX (PROVISIONAL): the same card while the voice's setup runs — where it is, and *Show it* opens it there
    "voice_running_title": "Setting up the AI voice · step {step} of {of}",
    "voice_testing_title": "Setting up the AI voice · trying it here",
    "voice_running_say": ("The AI voice is being set up in the background: you can go on using Surasura. Show it opens "
                          "its setup where it is."),
    "voice_show_it": "Show it",
    "voice_say_one": "1 of your cards has no real sound to cut from. The AI voice can read its sentence, made on this "
                     "computer.",
    "more_say": "Next {to} episodes makes cards for your next {to} episodes by themselves, up to {cap} waiting. Keep "
                "it small keeps {n} at a time. Either way this isn't asked again: Settings › Ahead changes "
                "it any time.",
    "known_title": "You'd already {states} {n} cards in Anki: mark their words known?",
    "known_title_one": "You'd already {states} a card in Anki: mark its word known?",
    "known_say": "Count as known in Anki (Settings › Known words) found them there when it first looked, so it asks "
                 "once. Every card you {states} from now on counts by itself.",
    # SWAP-GREEN b (PROVISIONAL): the cards already carrying the Swap flag when a flag alone came to mean Swap
    "green_title": "{n} cards already had a {colour} flag: swap them too?",
    "green_title_one": "A card already had a {colour} flag: swap it too?",
    "green_say": "A {colour} flag alone now means Swap. These had it before, so Surasura asks once.",
    # SPOILER-SAFE D2 (PROVISIONAL; SCOPE's mock): *Spoilers* switched on — the cards made before it, asked once
    "spoiler_title": "{n} cards waiting in Anki have a sentence from something you haven't watched",
    "spoiler_title_one": "A card waiting in Anki has a sentence from something you haven't watched",
    "spoiler_say": "None studied yet. Give them a sentence from what you've watched? Each stays the same card.",
    "spoiler_say_none": "None studied yet. Give {n} a sentence from what you've watched? {k} have none yet: they stay "
                        "as they are.",
    # Michi-C (A7B-1…A7B-3 PROVISIONAL): the shows behind the backlog
    "behind_cards": "Your {n:,} new cards", "behind_cards_one": "Your new card",
    "behind_cards_some": "{n:,} of your new cards",
    "behind_from": "{cards} {come} from {s} shows; {found} are on this PC.",
    "behind_from_found_one": "{cards} {come} from {s} shows; one is on this PC.",
    "behind_from_none": "{cards} {come} from {s} shows; none of them is on this PC.",
    "behind_from_one": "{cards} {come} from 1 show, on this PC.",
    "behind_from_one_away": "{cards} {come} from 1 show, not on this PC.",
    "behind_add": "Add the {k} that aren't in your list yet?", "behind_add_one": "Add the one that isn't in your list yet?",
    "behind_add_all": "Add them to your list?", "behind_add_it": "Add it to your list?",
    "behind_waiting": "Waiting in New arrivals: {names}.", "behind_away": "Not on this PC: {names}.",
    "behind_name": "{title} ({n:,})", "behind_more": "and {k} more",
    # AUDIO-FILL (PROVISIONAL): cards with no sentence audio that the library can give
    "sound_title": "{n:,} cards have no sentence audio, and your library has their lines.",
    "sound_title_one": "A card has no sentence audio, and your library has its line.",
    "sound_say": "The sound is cut from your own episodes and books and put on these cards. The cards with no line "
                 "anywhere get the AI voice as they come due, while it is on.",
    # Michi-DK (PROVISIONAL): Connect's cards outside the deck Surasura shows
    "strays_title": "{n:,} cards Surasura made are in {where}, not “{deck}”, the deck Surasura keeps in order.",
    "strays_title_one": "A card Surasura made is in {where}, not “{deck}”, the deck Surasura keeps in order.",
    "strays_where": "“{deck}”", "strays_where_n": "{k} other decks", "strays_move": "Move them to “{deck}”",
    "strays_say": "Surasura's new cards go to “{deck}” now.",
    # Kyou-SH (PROVISIONAL): the shelf's cards, said
    "shelved_title": "{n:,} cards made for you are set aside.",
    "shelved_title_one": "A card made for you is set aside.",
    "shelved_say": ("Surasura suspended them in Anki (tagged surasura::shelf) when your card cap was full. It no longer "
                    "does that by itself. One comes back by itself when its word comes up."),
    # Kyou-SH2 (PROVISIONAL): Tidy, said
    # Kyou-SH3 (PROVISIONAL): deleted with a copy kept — never "set aside" (that is the old shelf's suspended cards)
    "tidied_title": "{n:,} unstudied cards deleted, a copy kept.",
    "tidied_title_one": "An unstudied card deleted, a copy kept.",
    "tidied_say": ("More cards waited than 1.5 × your limit, so Surasura deleted the ones it made that you never "
                   "studied, down to your limit, lowest in your study order first. A copy is kept: Undo puts them "
                   "back."),
    "tidied_say_now": ("You pressed Tidy now: Surasura deleted the cards it made past your limit that you never "
                       "studied. A copy is kept: Undo puts them back."),
    "tidy_unsaved_title": "Nothing deleted: the copy of {n:,} cards didn't save.",
    "tidy_unsaved_title_one": "Nothing deleted: the copy of a card didn't save.",
    # Kyou-DW (PROVISIONAL): a deleted card asks why (WL ⑧ / WL-35); the old deletes, once
    "deleted_title_one": "A card you deleted · add a note",
    "deleted_title": "{n:,} cards you deleted · add a note",
    "deleted_title_many": "{n:,} cards you deleted · note a few",
    "deleted_say": ("Surasura made these cards and you deleted them in Anki. Say why and it does the rest: Known and "
                    "Ignore go to your word lists; Parsing mistake asks if the word is wrong (it's ignored) or only "
                    "this sentence (a new card from another one) — either way the sentence goes in Send report's list "
                    "for us and is never used again; Bad card makes a new card from another sentence. Leave any: it "
                    "stays deleted and is never made again."),
    # Kyou-DW 3 (PROVISIONAL): Parsing mistake's follow-up, one more line under its card's line (all: first on the card)
    "deleted_how": "「{word}」: no word at all, or wrong only in this sentence?",
    "deleted_how_all": "All {n:,}: no words at all, or wrong only in their sentences?",
    "old_deletes_title_one": "A card you deleted before Surasura asked why",
    "old_deletes_title": "{n:,} cards you deleted before Surasura asked why",
    "old_deletes_say": ("If you deleted some because Surasura cut their words wrong, Forget lets their cards be made "
                        "again once the cut is fixed. Keep them leaves every one deleted, and this card goes for "
                        "good."),
    "tidy_unsaved_say": ("Before deleting, Surasura reads back the copy it keeps of the cards. This copy was missing or "
                         "damaged, so every card stays in Anki. It tries again next time."),
    # Kantan-SL (PROVISIONAL): Swap, said
    "swapped_title": "A new card for 「{word}」 from another sentence.",
    # SWAP-GREEN c (PROVISIONAL): a green flag alone leaves the old card in reviews until the new one is made
    "swapped_say": ("You flagged its old card green: it left your reviews when this one was made, tagged "
                    "surasura::swapped. Undo deletes the new card (a copy is kept) and puts the old one back in your "
                    "reviews."),
    # FS-2 (PROVISIONAL): the full Swap, said — the same card with a new sentence; a fall-back to a new card says why
    "swapped_same_title": "「{word}」 has a better sentence, on the same card.",
    "swapped_same_say": "You flagged it: it keeps its reviews and is back in them. Undo puts the old sentence back.",
    "swapped_same_say_journey": ("The line you picked on the journey: the card keeps its reviews. Undo puts the old "
                                 "sentence back."),
    "swapped_say_journey": ("The line you picked on the journey: the old card left your reviews when this one was "
                            "made. Undo deletes the new card (a copy is kept) and puts the old one back."),
    # FS-2 2 (PROVISIONAL): *Bad card*'s (and *Only in this sentence*'s) swap — its old card was deleted, not flagged
    "swapped_say_deleted": "You deleted its old card in Anki. Undo deletes this new card too (a copy is kept).",
    "swapped_why_hand": "You'd changed its sentence by hand, so it got a new card.",                 # decision 5
    "swapped_why_not_ours": "Surasura didn't make its card, so it got a new card.",                  # decision 6
    "swapped_why_not_fits": ("Its note type isn't the one Surasura's cards are made in, so it got a new card."),
    "swapped_why_render": "Update Anki Miner to keep the same card: this time it got a new card.",   # decision 12
    # CONNECT-KEYS (PROVISIONAL): its old card had been changed to another word in Anki — never rewritten or taken
    "swapped_why_word": "You'd changed its old card to another word in Anki, so it got a new card.",
    "swapped_why_gone": "Its card was gone from Anki, so it got a new card.",                    # SWAP-KEEP s0
    "swapped_why_no_field": "Its note type has no sentence field, so it got a new card.",         # SWAP-KEEP s0
    # PRESS-POWER (PROVISIONAL): the whole line — that card was out of reviews before, and Undo leaves it so
    "swapped_why_put_away": ("You'd suspended its old card: that one stays as it is, and the word got a new card. Undo "
                             "deletes the new one (a copy is kept)."),
    # CONNECT-KEYS (PROVISIONAL): *Add now*'s own line — the word had no card to flag, suspend or put back
    "swapped_say_add_now": "You asked for a card for this word. Undo deletes it (a copy is kept).",
    # ADDNOW-TITLE (PROVISIONAL): *Add now*'s own title — the card was asked for; its sentence isn't "another"
    "swapped_title_add_now": "A new card for 「{word}」, as you asked.",
    # #817 (PROVISIONAL): "no new card", true for every reason a line names (Anki Miner's answer among them)
    "swapped_many_title": "Swapped {n:,} words' sentences",                       # RR-G2HMMV (2): one card for many
    "swapped_many_line": "「{word}」 · {how}",
    "swapped_how": {"same": "same card", "new": "new card", "add_now": "Add now"},
    "swapped_many_say": "Each row's Undo puts that one back; Undo all puts every one back. Keep all keeps them.",
    "swap_waits_title": "No new card for 「{word}」 yet.",
    "swap_waits_title_many": "No new card yet for {n:,} words you swapped.",
    # UXDEBT-CONNECT 8 (FRICTION-SETTINGS, PROVISIONAL): never "your next Generate" — it runs by itself
    "swap_waits_say": ("Each new card is made once a new episode or book says its word again, or once your library "
                       "is read again."),
    "swap_waits_say_never": ("No other sentence can help. Once Anki Miner has a dictionary with it, press ⇄ in the "
                             "journey again."),      # (every word: no dictionary entry)
    # NEEDS-TRUE (PROVISIONAL): a sentence the learner picked is the card's or none is (CARD-SENT): no new episode helps
    "swap_waits_say_line": ("Each new card is made from the sentence you picked, no other. To change it, press ⇄ on "
                            "another one in the journey."),
    # … several words on one card: the parts that hold for one of them
    "swap_waits_say_some": {"never": "A word with no entry isn't tried again by itself.",
                            "line": ("Where you picked the sentence, no other makes the card: press ⇄ on another in the "
                                     "journey."),
                            "other": ("Any other word's card is made once a new episode or book says it again, or once "
                                      "your library is read again.")},
    # NEEDS-FIX (PROVISIONAL): each word's own reason (Connect's `sentences.why_none`, Swap's TRIED)
    "swap_waits_line": "「{word}」: {why}",
    # SWAP-KEEP s4 (PROVISIONAL; Sonic 2026-12-17: once, on his press): earlier swaps left an old card in reviews
    # beside its new one; its line behind the ?
    "swap_mend_title": "「{word}」 has two cards: suspend the older one?",
    "swap_mend_title_many": "{n:,} words have two cards: suspend the older ones?",
    "swap_mend_say": ("An earlier swap made a new card and left the old one in your reviews. Suspend puts each "
                      "older card away: nothing is deleted, and Undo all brings them back. Asked once."),
    "swap_mend_line": "「{word}」",
    # SWAP-ASK (PROVISIONAL): several swaps stopped by one cause are one card (Connect's `error` needs, folded)
    "swaps_stopped": "{n} swaps stopped: {say}",
    "swap_why": {"one line": "your library says it in one sentence only, the one on its card",
                 "books": "its other sentences are all in books, and no card can be made from them now",
                 "no video": "its other sentences are in episodes whose video wasn't found",
                 "not listed": "it isn't in your word list as written (a phrase, or another spelling)",
                 "none now": "its other sentences can't be read now: they're read again by themselves",
                 "tried": "the episodes tried made no card from it",
                 # #817 (PROVISIONAL): Anki Miner's own answer in the episodes tried (`ledger.LEFT_WHY`'s words)
                 "no_definition": "Anki Miner's dictionary has no entry for it",
                 "not_found": "Anki Miner couldn't find it in its line",
                 # SWAP-I1: Connect's own reason (`ledger.LEFT_NOT_I1`'s words)
                 "not i1": "no easy sentence yet: each of its lines holds another new word",
                 # CARD-SENT (PROVISIONAL): the sentence picked in the journey is the card's, or no card is made
                 "line gone": "the sentence you picked isn't in its file now",
                 "line taken": "another card already has the sentence you picked",
                 "line own": "its card already has the sentence you picked",
                 "line unheard": "its video says something else where the sentence you picked is",    # (ONLINE-LINE)
                 "line failed": "no card could be made from the sentence you picked"},
    "swap_why_other": "no other sentence found yet",
    "why_found": "→ …\\{name} ✓ found", "why_found_own": "→ …\\{name} ✓ found in its own folder ({k} more in your "
                                                         "video folders)",
    "why_found_named": "→ …\\{name} ✓ found: the one in a folder named like the show",
    "why_none": "✗ nothing with \"{n}\" in its name", "why_many": "✗ {k} videos have \"{n}\" in their names: choose one",
    # VIDEO-SEASON (PROVISIONAL): the same number in another season, or in one its names disagree on — never *found*
    "why_season": "…\\{name} · Season {s}?", "why_season_unsure": "…\\{name} · which season?",
    "why_cloud": "✗ \"{n}\" is still in the cloud: download it first",
    "why_no_number": "✗ its name has no episode number to look for",
    # alpha 4 D2: one line over 3+ cards that share a reason (`_reason_lines`)
    "reason_ask": "{n} new files may be ones you had", "reason_folder": "{n} source folders are gone",
    "reason_offline": "{n} drives or folders are offline", "reason_failure": "{n} things didn't finish",
    "reason_not_timed": "{n} episodes' subtitles aren't timed to their video",
    "reason_no_pairing": "{n} episodes wait for hato's videos", "reason_cards": "{n} cards couldn't be made",
    "reason_gap": "{n} times Surasura lost track of your moves",
    "reason_say": "One answer for all of them, or answer each card below on its own.",
    # Kantan-B1 (A1, PROVISIONAL): the same failure again is one card, counted
    "failure_times": "{text} · {n} times",
    # AUTO-SAY (PROVISIONAL): Automatic moved the level — the move, then its line behind the ?: a rarer level (more
    # words) or a commoner one (fewer); with Connect on, what it means for cards
    "auto_title": "Automatic moved to {band}: {words:,} words on your list (was {was:,}).",
    "auto_title_band": "Automatic moved to {band}: {words:,} words on your list (was {was}).",
    "auto_up": "More words per episode.",
    "auto_up_cards": "More words per episode; your cards waiting stay at your limit (Keep up to {cap:,}).",
    "auto_up_cards_free": "More words per episode; Keep up to has no limit, so each one can get a card.",
    "auto_down": "Fewer words per episode.",
    "auto_down_cards": "Fewer words per episode; the words that left keep their cards.",
}
# kinds whose cards share a reason (3+ of one: one line over them, `_reason_lines`), and its words
REASONS = {ASK: "reason_ask", FOLDER_GONE: "reason_folder", OFFLINE: "reason_offline", FAILURE: "reason_failure",
           "not-timed": "reason_not_timed", "no-pairing": "reason_no_pairing",
           "repick": "reason_cards", "mine-failed": "reason_cards", "mine-refused": "reason_cards", "error": "reason_cards",
           GAP: "reason_gap"}
REASON_AT = 3                       # cards of one reason that bring its line (the bulk answer's own: two shows)
# the cards whose own two answers both end them: no ⋯ (its *Not now* would say the same as their own)
NO_LATER = frozenset((FIRST_CARDS, KNOWN_OFFER, BACKLOG_SHOWS, MINER_UPDATE,   # (Michi-U: the rows' tip points here)
                      DECK_STRAYS, MORE_CARDS, VOICE_SETUP, CARD_SOUND, GREEN_OFFER, AUTO_MOVED,
                      SWAP_MEND, SPOILER_OFFER,   # (SWAP-KEEP s4: asked once; its ✕ is the *no*)
                      # FRICTION-SETTINGS (UXDEBT-CONNECT 2): cards that only report something done — *Stop asking*
                      # asks nothing there, *Not now* hid a done thing until tomorrow: both said what *OK* says
                      SWAPPED, SWAP_WAITS, TIDIED))


def later_offered(entry):
    """Does `entry`'s ⋯ offer *Not now* · *Stop asking*? Never on a `NO_LATER` card, nor on Connect's (UXDEBT-CONNECT
    3: their ✕ *Dismiss* is the one way off — *Stop asking* repeated it, and a second *Not now* beside the speech
    model's own meant the opposite)."""
    return entry.kind not in NO_LATER and not (entry.data or {}).get("connect")


# --- small pieces ---------------------------------------------------------------------------------------------------- #
def _digest(values):
    return hashlib.sha1(",".join(str(v) for v in values).encode("utf-8")).hexdigest()[:10]


def _norm(rel):
    return (rel or "").replace("\\", "/").strip("/")


def shown(rel):
    """A library path as a learner reads it: the tier folder left out (HighPriority/Hato/1.srt → Hato/1.srt). A 2.x
    tier folder is never a place in 3.0 (an item dragged to Goal still lives in HighPriority/…), so naming it, or its
    tier, could name the wrong place (Sonic's lean, 2026-10-24, PROVISIONAL; CLAUDE.md §6: never the folder names). A
    bare tier folder reads as its tier's name. Words only; the path itself is never changed."""
    head, sep, rest = _norm(rel).partition("/")
    tier = library_store.TIER_OF_FOLDER.get(head)
    return (rest or library_store.TIER_LABELS[tier]) if tier else _norm(rel)


def _under(rel, prefix):
    """Is library path `rel` under the library folder `prefix` ('' = the whole library)?"""
    rel, prefix = _norm(rel).casefold(), _norm(prefix).casefold()
    return not prefix or rel == prefix or rel.startswith(prefix + "/")


def _group(row):
    return row.work_id if row.work_id is not None else row.key


def _unit(media):
    return view_rows.STRINGS["unit_eps"] if media in view_rows.EPISODIC else view_rows.STRINGS["unit_files"] \
        if media == "youtube" else view_rows.STRINGS["unit_parts"]


def _no_video_reason():
    try:
        from app.connect.runner import NO_VIDEO
        return NO_VIDEO
    except Exception:
        return _NO_VIDEO_REASON


def _waits_on_video(reason):
    """A Connect job's reason that is *No video* — `runner.NO_VIDEO`, or MV-2's line naming the folder its video left
    (`runner.no_video`)."""
    try:
        from app.connect.runner import no_video
    except Exception:
        return reason == _NO_VIDEO_REASON
    return no_video(reason)


def video_waits(connect):
    """The items Connect's record says wait on their video -> {item id}."""
    return {j["item"] for j in (connect or {}).get("jobs") or ()
            if j.get("item") is not None and _waits_on_video(j.get("reason"))}


def less_found(connect, store):
    """(A worker.) SUBS-ASK-2: `connect` without the waits whose video is on this computer by now, as the item's record
    names it (a folder's look wrote it) — Connect's reason is from its last start, and it goes on by itself at the next."""
    from app.connect import library, runner
    found = set()
    for item in video_waits(connect):                   # vet: ok — the few episodes on *No video*, one indexed read each
        named = (library.pairing_of(store, item) or {}).get("video_path")
        if isinstance(named, str) and runner._on_disk(named):
            found.add(item)
    return dict(connect, jobs=[j for j in connect["jobs"] if j.get("item") not in found or
                               not _waits_on_video(j.get("reason"))]) if found else connect


def back_here(view, store):
    """(A worker.) SUBS-ASK-2: the files `view` says are gone that the store no longer does -> {item id}: a look that
    put them back is told to the window before the view that shows it."""
    ids = [e.id for r in view.rows for e in r.episodes if e.missing] if view is not None and view.mode == "store" else []
    back = set(ids)
    for at in range(0, len(ids), 400):
        part = ids[at:at + 400]
        back.difference_update(i for (i,) in store.conn.execute(
            f"SELECT id FROM items WHERE availability = 'missing' AND id IN ({','.join('?' * len(part))})", part))
    return back


def item_key(item_id):
    """The answer key of one file (*Keep its words*)."""
    return f"item:{item_id}"


# --- the entries ----------------------------------------------------------------------------------------------------- #
def entries(view, failures=(), connect=None, seen=frozenset(), offline_roots=(), asks=(), answered=frozenset(),
            mine_line=20, offers=frozenset(), cards_on=False, miner_found=True, gone_folders=(), settled=False,
            hidden=frozenset(), emptied=None, settings_folders=(), backlog=None, miner_update=None, no_subs=None,
            generate_log=None, strays=None, asking=frozenset(), waiting=None, ai_waiting=None, sound=None,
            voice_running=None, auto_move=None, cap=None, wait=False, standing=frozenset(),
            back=frozenset(), manga=None):
    """The page's entries in order (see the module's doc). `view`: the reader's `View` (None: no library); `failures`:
    `status` Entries (text, at, seen); `connect`: one language's Connect record (`read_connect`; None: Connect off);
    `seen` / `answered`: `read_seen` / `read_answered`; `offline_roots`: `find_offline`'s Roots; `asks`: `asks_of`'s
    (or `Store.rename_asks()` as it is: candidates by id); `offers`: `read_offers` (D1's line); `cards_on`: Connect's
    switch (`connect_enabled`, setup's page 5) — on, D1's line asks only about these episodes (its `_on` actions);
    `miner_found`: Anki Miner is installed (`anki_miner.find`) — without it D1's line waits, kept offered (row 13: its
    cards could never be made); `gone_folders` (T6): the looks' rows of the source folders that are GONE
    (`source_looks.gone`, those *Keep waiting* hid left out by the window), one card each; `settled` (K1): every folder
    read had its look this run (the window's `gone_in(judged=True)`) — a copy a look can put back from its original
    (item 8a) is gone only until then, so the library's card waits for it; `hidden` (alpha 4 D2: `read_hidden`, *Not now* today and *Stop asking*): the cards
    left out, and every count for many with them; `emptied` (A5K-2): the store's `emptied()` note, the first card;
    `settings_folders` (a6, SI-3): the video folders an imported settings file names that this PC lacks
    (`settings_io.missing_folders`), one card each beside the gone source folders';
    `backlog` (Michi-C): `backlog_offer`'s record — one card while a show behind 順's deck's new cards waits in New
    arrivals (only the files New arrivals still holds), until *Leave them* (a new show asks again); `miner_update`
    (Michi-U): `miner_update(view)`'s answer — ONE line while titles wait only for the approved Anki Miner; `no_subs`
    (Michi-NS): `no_subs_offer`'s answer — ONE card while videos have no subtitle and a way to get one is here;
    `generate_log` (Kantan-B1): the window's Generate log, a Generate failure's hover (never its line); `strays`
    (Michi-DK): `deck_strays`' answer — ONE card while Connect's cards are outside the deck Surasura shows;
    `asking` (Kyou-DW 3): the deleted cards whose *Parsing mistake* was pressed (note ids; the card's own key for
    *All parsing mistakes*), each asked its follow-up (`_deleted_entries`); `waiting` (ONB-4): the new cards waiting in
    Anki, the bar's *Anki · N waiting* (`status.anki_backlog`; None: no backlog saved) — a small start's one-time
    *Ready for more?* (`_more_entry`) once they are nearly studied; `ai_waiting` (VOICE-SETUP): the cards that wait
    for the AI voice while it isn't set up (Card sound's count, `sound_source.tally`'s "ai", handed in by the window
    only then; None: nothing known) — the one-time *Some cards need the AI voice* (`_voice_entry`; `voice_running`,
    NEEDS-FIX: the voice's setup run while it runs — the card then says its step); `sound`
    (AUDIO-FILL): Card sound's count (`card_sound.counted`) — ONE card while cards can get real sound now, until *Not
    now* (more of them ask again); `auto_move` (AUTO-SAY): Automatic's last move (`library_store.read_auto_move`,
    handed in only while Automatic is on) — ONE card a move, until *OK*; `cap`: Connect's *Keep up to* for this
    language (`settings_values.cap_of`), which its line names while Connect is on; `wait` (SUBS-ASK-2, the one gate of
    every card a folder's look may settle by itself): a look is still to come or under way (`shell.folders_looked`) —
    a file gone (its copy put back), a video missing (found) and an audiobook alone, or an unsure one (its book read) aren't asked about
    yet, but for the cards already on the page (`standing`, their keys): those stay;
    `back`: the files `view` still says are gone that are here again (`back_here`);
    `manga` (06): `manga_pages.offered`'s answer — ONE card while a source holds a manga volume with no text."""
    seen, answered, hidden = frozenset(seen or ()), frozenset(answered or ()), frozenset(hidden or ())
    rows = tuple(view.rows) if view is not None and view.mode == "store" else ()
    by_id = {e.id: (r, e) for r in rows for e in r.episodes}
    order = dict.fromkeys(_group(r) for r in rows)
    roots = [r if isinstance(r, Root) else Root(*r) for r in offline_roots or ()]

    def offline(rel):
        return any(_under(rel, r.rel) for r in roots)

    # a file gone: every file of Current the store marks missing (E8) — not only `view.needs`' (W2.2's rule: in the
    # top, unmined, before the last file on disk), which hides a show whose every file is gone, E8's moved folder —
    # never one under an offline root (that root's entry holds it) nor one the user kept
    gone = {}
    for r in rows:
        for e in r.episodes:
            if e.missing and e.id not in back and not offline(e.rel_path) and item_key(e.id) not in answered:
                gone.setdefault(_group(r), []).append((r, e))
    # no video: Connect's jobs waiting on their video, by show; Finished's and New arrivals' titles too (UX-FLOW 12: an
    # episode asked for there — Connect drops every other job of theirs — has no other place that asks)
    novideo, unplaced, beside, waits = {}, [], None, set()
    for job in (connect or {}).get("jobs") or ():
        if not _waits_on_video(job.get("reason")) or job.get("item") is None or job["item"] in waits:
            continue                        # (its own job and a press's wait on one video: one episode, PRESS-POWER)
        waits.add(job["item"])
        hit = by_id.get(job["item"])
        if hit is None:
            if beside is None:
                beside = {e.id: (r, e) for r in _beside_rows(view) for e in getattr(r, "episodes", None) or ()}
            hit = beside.get(job["item"])
            if hit is not None:
                order.setdefault(_group(hit[0]))
        if hit is None:
            unplaced.append(job)
            continue
        if hit[1].text:
            continue                        # alpha 4 M1: a book waits for Anki Miner (Connect's next look sets it aside)
        novideo.setdefault(_group(hit[0]), []).append(hit)
    big, folded = ([], set()) if view is None or getattr(view, "cached", False) else \
        _fold_gone(rows, gone, offline, seen, getattr(view, "counts", None), settled and not roots)   # K3 / K1
    #                                                         (never the first screen's cache: a part of Current)
    if folded:
        gone = {g: [hit for hit in hits if hit[1].id not in folded] for g, hits in gone.items()}
        gone = {g: hits for g, hits in gone.items() if hits}
    shows = []
    for group in order:
        if group in gone:
            shows.append(_gone_entry(group, gone[group], seen))
        if group in novideo:
            shows.append(_video_entry(group, novideo[group], seen, mine_line,
                                      asked=not any(e.id in by_id for _r, e in novideo[group])))
    shows = [e for e in shows if e.key not in hidden and (not wait or e.key in standing)]
    big = [e for e in big if not wait or e.key in standing]
    out = []
    if emptied:
        out.append(_emptied_entry(emptied, seen))   # A5K-2 leads the page (hidden: off below, as every card)
    if big and big[0].kind == LIBRARY_GONE:
        if big[0].key not in hidden:
            out.append(big[0])                      # K1 leads the page
        big = big[1:]
    offers = frozenset(offers or ())
    if FIRST_CARDS in offers and FIRST_CARDS not in answered and miner_found:
        out.append(_first_cards_entry(rows, seen, mine_line, cards_on, later=FIRST_CARDS_NOT_NOW in answered))
    more = _more_entry(view, waiting, seen) if cards_on and MORE_CARDS in offers and \
        MORE_CARDS not in answered else None
    if more is not None:
        out.append(more)
    voice = _voice_entry(ai_waiting, seen, voice_running) if VOICE_SETUP not in answered else None
    if voice is not None:
        out.append(voice)
    offer = (connect or {}).get("known_offer")
    if offer:
        out.append(_known_entry(offer, seen))
    green = (connect or {}).get("green_offer")
    if green:
        out.append(_green_entry(green, seen))
    spoiled = (connect or {}).get("spoiler_offer")
    if spoiled:
        out.append(_spoiler_entry(spoiled, seen))
    behind = _backlog_entry(backlog, view, seen, answered) if backlog else None
    if behind is not None:
        out.append(behind)
    stray = _strays_entry(strays, seen, answered) if strays else None
    if stray is not None:
        out.append(stray)
    sounded = _sound_entry(sound, seen, answered) if sound and cards_on else None
    if sounded is not None:
        out.append(sounded)
    shelved = _shelf_entry(connect, seen, answered) if cards_on and connect else None    # Kyou-SH: Connect's restore
    if shelved is not None:
        out.append(shelved)
    tidied = _tidy_entry(connect, seen, answered) if cards_on and connect else None     # Kyou-SH2: Tidy, said
    if tidied is not None:
        out.append(tidied)
    unsaved = _tidy_unsaved_entry(connect, seen, answered) if cards_on and connect else None    # Kyou-SH3
    if unsaved is not None:
        out.append(unsaved)
    out.extend(_deleted_entries(connect, seen, answered, asking) if cards_on and connect else ())    # Kyou-DW: why
    out.extend(_swap_entries(connect, seen, answered) if cards_on and connect else ())    # Kantan-SL: Swap, said
    moved = _auto_entry(auto_move, seen, answered, cards_on, cap) if auto_move else None  # AUTO-SAY: said once
    if moved is not None:
        out.append(moved)
    anki = _anki_entry(connect, seen) if cards_on else None    # Connect may run (it clears the line by itself: A-5)
    if anki is not None:
        out.append(anki)
    update = _miner_entry(miner_update, rows, seen) if miner_update and cards_on else None    # Connect may run
    if update is not None:
        out.append(update)
    subs = _no_subs_entry(view, no_subs, seen, hidden) if no_subs else None            # Michi-NS: with Connect off too (Q3)
    if subs is not None:
        out.append(subs)
    pages = _manga_entry(manga, seen, hidden) if manga else None                      # 06: with Connect off too
    if pages is not None:
        out.append(pages)
    bulk = _bulk(shows)
    if bulk is not None:
        out.append(bulk)
    lines_at = len(out)                                         # the lines for many other reasons go here
    for row in gone_folders or ():                              # (alpha 4: on top — 届's press opens the page at it)
        out.append(_folder_entry(row, seen))
    for path in settings_folders or ():
        out.append(_settings_folder_entry(path, seen))
    out += [e for e in big if e.key not in hidden]
    out += shows
    for ask in asks or ():
        entry = _audiobook_entry(ask, seen) if ask.get("kind") == AUDIOBOOK_ASK else \
            _audiobook_find_entry(ask, seen) if ask.get("kind") == AUDIOBOOK_FIND else \
            _transcript_entry(ask, seen) if ask.get("kind") == AUDIOBOOK_TRANSCRIPT else \
            _lineup_entry(ask, seen) if ask.get("kind") == AUDIOBOOK_LINEUP else _ask_entry(ask, by_id, seen)
        if entry is not None and not (wait and entry.kind in (AUDIOBOOK_ASK, AUDIOBOOK_FIND) and
                                      ask.get("said_no") is None and      # (after a *No* it answers you: at once)
                                      entry.key not in standing):
            out.append(entry)
    for root in roots:
        entry = _offline_entry(root, by_id, seen)
        if entry.key not in answered:
            out.append(entry)
    for f, n, unseen in _folded(failures):
        key = f"failure:{f.at}:{_digest([f.text])}"
        generate = getattr(f, "source", None) == "generate"
        title = STRINGS["failure_times"].format(text=f.text, n=n) if n > 1 else f.text
        out.append(Entry(key=key, kind=FAILURE, title=title, lines=(),
                         actions=(GENERATE_ACTIONS if generate else ()) + ("open_logs", "save_logs"), unseen=unseen,
                         say="", data={"at": f.at, "text": f.text, "log": generate_log if generate else None}))
    failed = {w["failed"]: w for w in ((connect or {}).get("swaps") or {}).get("waits") or () if w.get("failed")}
    for n in _one_per_cause((connect or {}).get("needs") or ()):
        kind = n.get("kind")
        title = n.get("paused" if connect.get("paused") else "lining") or n.get("say") or ""    # (*Line it up* pressed:
        #                                                                                 the line says how it goes)
        ids = n.get("need_ids") or (n["id"],)
        if len(ids) > 1:
            title = STRINGS["swaps_stopped"].format(n=f"{len(ids):,}", say=title)
        lines, say = (), ""
        if n["id"] in failed and kind == "mine-failed":
            title, lines, say = _failed_swap(title, failed[n["id"]])
        out.append(Entry(key=f"connect:{n['id']}", kind=kind, title=title, lines=lines,
                         actions=(() if n.get("lining") else CONNECT_ACTIONS.get(kind, ())) + ("dismiss",),
                         unseen=not n.get("seen_at"), say=say,
                         data={"need_id": n["id"], "item_id": n.get("item"), "connect": True, "at": n.get("at"),
                               **({"need_ids": tuple(ids)} if len(ids) > 1 else {}),
                               **({"swap": True} if n.get("swap") and kind == "mine-failed" else {}),
                               **({"wait": _swap_wait_key(failed[n["id"]])} if n["id"] in failed else {}),
                               **({"part": n["part"]} if n.get("part") is not None else {}),
                               **_episode_of(by_id, n.get("item")), **_update_version(kind)}))
    for gap in reversed((connect or {}).get("gaps") or ()):
        entry = _gap_entry(gap, seen, [i for i, _n in connect.get("pressed") or ()])
        if entry.key not in answered and (gap.get("items") or not gap.get("pressed")):
            out.append(entry)
    out = [e for e in out if e.kind == BULK or e.key not in hidden]
    out[lines_at:lines_at] = _reason_lines(out)
    return out


def _one_per_cause(needs):
    """SWAP-ASK (Sonic 2026-12-08: several swaps failing from one cause → one card): Connect's needs in their order,
    the swap jobs' failures (`swap`, kind `error`) with the same words folded into the first one's place — {"need_ids":
    every one of them, newest first, "seen_at": None while any is unseen}. A need whose cause clears leaves the count;
    the last one left is its own card again. One pass, a dict by the words."""
    out, first = [], {}
    for n in needs:
        if not (n.get("swap") and n.get("kind") == "error"):
            out.append(n)
            continue
        say = n.get("say") or ""
        if say not in first:
            first[say] = len(out)
            out.append(dict(n, need_ids=[n["id"]]))
            continue
        held = out[first[say]]
        held["need_ids"].append(n["id"])
        if not n.get("seen_at"):
            held["seen_at"] = None
    return out


def _update_version(kind):
    """AM-FIX 2: the release a Connect line's *Update* asks for (`update_miner`, `NeedsPage._do_update_miner` reads it)
    -> {"version"} for a line that offers it, else {}."""
    if "update_miner" not in CONNECT_ACTIONS.get(kind, ()):
        return {}
    from app.connect import am_release
    return {"version": am_release.APPROVED, "reimport": am_release.reimports(), "again": am_release.downloads_again()}


def _episode_of(by_id, item_id):
    """Kantan-B5: a Connect entry's episode as the view lists it — {"label", "rel_path"} (*Change its video…*'s picker
    title and its copy), else {}."""
    found = by_id.get(item_id) if item_id is not None else None
    return {"label": found[1].label, "rel_path": found[1].rel_path} if found is not None else {}


def _folded(failures):
    """Kantan-B1 (A1: two Generates stopping the same way made two identical cards): the failures as one card per text
    -> [(the newest of them, how many times it came, whether any is unseen)], newest first as the status service lists
    them — the newest's time is the card's key, so the same failure coming again after *Not now* shows again."""
    by = {}
    for f in failures or ():
        got = by.get(f.text)
        if got is None:
            by[f.text] = [f, 1, not f.seen]
        else:
            got[1] += 1
            got[2] = got[2] or not f.seen
    return [tuple(v) for v in by.values()]


def _reason_lines(cards):
    """Alpha 4 D2 (Sonic: "what do they do if they have a hundred of these?"): ONE line for every reason 3+ cards
    share (`REASONS`; a show's gone files and missing videos have the bulk answer) — *38 source folders are gone ·
    Not now for all · ⋯* — in the order the reasons' first cards come. Its `data["keys"]`: the cards it answers."""
    by = {}
    for e in cards:
        if e.kind in REASONS:
            by.setdefault(REASONS[e.kind], []).append(e)
    out = []
    for words, group in by.items():
        if len(group) < REASON_AT:
            continue
        keys = tuple(e.key for e in group)
        out.append(Entry(key=f"bulk:{words}", kind=BULK, title=STRINGS[words].format(n=view_rows.thousands(len(group))),
                         lines=(), actions=("later_all",), unseen=False, say=STRINGS["reason_say"],
                         data={"keys": keys, "reason": words}))
    return out


def _anki_waits(connect):
    """{reason: episodes} of Connect's episodes waiting on Anki for you, told as the strip tells them (`feed.build`'s
    ANKI items: one an episode, never a not-timed one or a refusal you dismissed that a blanket wait reached —
    review A-3), in the record's order."""
    if not (connect or {}).get("jobs"):
        return {}
    try:
        from app.connect import feed
        items = feed.build({"running": True, "languages": {"_": connect}}, "_").items
    except Exception:
        return {}
    out = {}
    for it in items.values():
        if it.kind == feed.ANKI:
            out[it.tip] = out.get(it.tip, 0) + 1
    return out


def _fresh_waits(waits, look):
    """RR-G2HMMV (4): `waits` with Connect's *isn't open* episodes taken off when the window's own look (`read_connect`'s
    `anki_look`, taken only while that reason shows) found Anki answering — usable, or open and busy: no line for them,
    they go once Connect looks again. One that answered but kept Surasura out (a version, no permission: `probe`) is
    open and needs you: those episodes count as a permission prompt's (`anki_session.UNUSABLE`). No answer (refused,
    or no look) keeps them."""
    look = look or {}
    closed = _anki_closed()
    if closed not in waits or not (look.get("ok") or look.get("timed_out") or look.get("version") is not None):
        return waits
    waits = dict(waits)
    n = waits.pop(closed)
    if not (look.get("ok") or look.get("timed_out")):
        from app.connect import anki_session
        waits[anki_session.UNUSABLE] = waits.get(anki_session.UNUSABLE, 0) + n
    return waits


def _anki_entry(connect, seen):
    """A3W-6: ONE line while Connect's episodes wait on Anki for you — *Anki isn't open: 19 episodes wait for it* (with
    *Open Anki* where Surasura can start it: `anki_openable`, `read_connect`'s), or *Anki needs you* with Anki's own
    reason (a permission prompt; another profile, with *Use “B” from now on*: ANKI-PROFILE). No *Dismiss*: it goes by itself once Anki opens (Connect's next look
    gives its episodes another reason). Its key holds the reason: closed again later after it went, it counts again
    (`prune`).
    Mado-N (Sonic 2026-10-31, MA-1 / MA-2): Connect can't tell a closed Anki from AnkiConnect missing (and its answer
    may be two minutes old), so the closed line takes a look of its own (`read_connect`'s `anki_look`: AnkiConnect and
    the process list together) and Mado-A's one rule (`ankiconnect_addon.needs_addon`): an Anki seen running is *Anki is open, but AnkiConnect isn't answering* with
    *Copy code* and the three steps (`data["steps"]` "no_addon"; no *Open Anki*: it is open), one it can't tell is
    *Anki isn't open, or AnkiConnect isn't answering* with *Open Anki* first in the steps ("unsure"), one seen closed
    the plain line. The key stays the reason's: the words changing never count it again.
    RR-G2HMMV (4): Connect's closed reason can be minutes old (its run busy elsewhere: a Generate let in, its swaps);
    that look answering is the fresher word (`_fresh_waits`)."""
    waits = _fresh_waits(_anki_waits(connect), (connect or {}).get("anki_look"))
    if not waits:
        return None
    n = sum(waits.values())
    episodes = STRINGS["anki_one"] if n == 1 else STRINGS["anki_n"].format(n=n)
    closed = _anki_closed() in waits
    reason = _anki_closed() if closed else max(waits, key=waits.get)
    look = ((connect or {}).get("anki_look") or {}) if closed else {}
    steps = (("unsure" if look["running"] is None else "no_addon") if ankiconnect_addon.needs_addon(look) else None)
    title = STRINGS[{"no_addon": "anki_no_addon_title", "unsure": "anki_unsure_title"}.get(
        steps, "anki_closed_title" if closed else "anki_needs_title")].format(n=episodes)
    if n == 1:
        title = title.replace(" wait for it", " waits for it")
    key = f"anki:{_digest([reason])}:{_SESSION}"     # this window's run: closed again after a restart, it counts again
                                                      # (A-4); `prune` takes an earlier run's key out
    actions = ("open_anki",) if closed and steps != "no_addon" and (connect or {}).get("anki_openable") else ()
    other = _other_profile(reason)                  # ANKI-PROFILE: (Connect's profile, the one open)
    if other:
        actions = ("use_profile",)
    return Entry(key=key, kind=ANKI_WAIT, title=title, lines=(), actions=actions, unseen=key not in seen,
                 say="" if closed else reason,
                 data={"episodes": n, "reason": reason, "closed": closed, "steps": steps,
                       "running": look.get("running", False), "use_profile": other[1] if other else None})


def _other_profile(reason):
    from app.connect import anki_session
    return anki_session.other_profile(reason)


def _waiting(e):
    """What an unmined, present episode waits for Anki Miner to mine — "books", "audio" (the rows' `Episode.text`,
    Connect's `library.waits_for`) — else None. An audiobook's own item with no text (`waiting`, Hon's H-7) waits on
    its text whatever Anki Miner mines: never one an update would open (review r2 #2)."""
    if any(getattr(e, name, False) for name in ("cards", "mined", "deleted", "missing", "waiting")):
        return None
    return getattr(e, "text", None) or None


def waiting_kinds(view):
    """The kinds the view's unmined items wait on (Michi-U) -> a set; empty for no store view."""
    if view is None or view.mode != "store":
        return set()
    return {k for r in view.rows for e in r.episodes for k in (_waiting(e),) if k}


def miner_update(view):
    """(A worker.) Michi-U: `am_release.update_for` the kinds the view's items wait on — {"version", "kinds"} when
    the approved Anki Miner would let Connect make their cards, else None. Never raises."""
    kinds = waiting_kinds(view)
    if not kinds:
        return None
    try:
        from app.connect import am_release
        update = am_release.update_for(kinds)
        if update:                      # AM-DICT: said before the yes
            said = {"reimport": am_release.reimports(), "again": am_release.downloads_again()}
            update = dict(update, **{k: names for k, names in said.items() if names})
        return update
    except Exception:
        return None


def _miner_entry(update, rows, seen):
    """Michi-U: ONE line while titles wait only because the Anki Miner installed is older than the approved one —
    *Update Anki Miner to 3.11.0 to make cards from your books and texts* · *Update* (Surasura's own install route:
    the approved release, its sha256). No *Dismiss*: it goes by itself once Anki Miner is updated (`am_release.opens`
    says no more). Its key holds the version and the kinds: a later approved release counts again."""
    kinds = tuple(k for k in update.get("kinds") or () if k)
    n = sum(1 for r in rows if any(_waiting(e) in kinds for e in r.episodes))
    if not kinds or not n:
        return None
    from app.connect import am_release
    version = update.get("version") or am_release.APPROVED
    what = " and ".join(am_release.KIND_WORDS.get(k, k) for k in kinds)
    key = f"{MINER_UPDATE}:{version}:{'+'.join(kinds)}"
    wait = STRINGS["miner_update_one"] if n == 1 else STRINGS["miner_update_n"].format(n=n)
    return Entry(key=key, kind=MINER_UPDATE, title=STRINGS["miner_update_title"].format(version=version, what=what),
                 lines=(), actions=("update_miner",), unseen=key not in seen,
                 say=STRINGS["miner_update_say"].format(n=wait, version=version),
                 data={"version": version, "kinds": kinds, "titles": n, "reimport": update.get("reimport") or [],
                       "again": update.get("again") or []})


def _no_subs_all(view):
    """Every waiting video of the view, once (its audiobooks and files gone left out): what the card's key holds, so
    the card keeps its key while one of them is being made (alpha 4 D2: *Not now* holds until a NEW video waits).
    FINISHED-VIDEOS (Q4, PROVISIONAL): Finished's too — a finished folder's videos wait there, and this one card is
    where the learner says yes to hato or makes them from the audio."""
    if view is None or view.mode != "store":
        return []
    out, seen = [], set()
    for r in tuple(view.rows) + _beside_rows(view):
        for e in getattr(r, "episodes", None) or ():
            if e.id not in seen and getattr(e, "waiting", False) and not e.missing and not view_rows._heard(e):
                seen.add(e.id)
                out.append((r, e))
    return out


def _subs_kind(e):
    """(the kind an episode's subtitle note says, else None; every finder had a turn for it before)."""
    said = getattr(e, "subs", None)
    return (said[0], bool(said[2:3] and said[2] is True)) if isinstance(said, (tuple, list)) and said else (said, False)


def subs_key(item_id):
    """One waiting video's own answer (UX-FLOW 11): *Not now*, *Stop asking* and *seen* are kept for each video the card
    named, so a video that gets its subtitle never brings the card back — only one not answered yet does."""
    return f"{NO_SUBS}-item:{item_id}"


def own_keys(entry):
    """The keys an answer or a look at `entry` is kept under: the card's, and each video's (`subs_key`; those of the
    card's a finder or a make has in hand just now too: empty-handed, they never bring it back) or swap's."""
    data = entry.data or {}
    if entry.kind == NO_SUBS:
        return (entry.key,) + tuple(subs_key(i) for i in data.get("held_ids") or ())
    if entry.kind == MANGA_RAW:
        return (entry.key,) + tuple(data.get("held") or ())
    return (entry.key,) + (tuple(data.get("rows") or ()) if entry.kind == SWAPPED else ())


def waits_read(rows):
    """What the no-subtitles card reads of `rows` (the window: did another tab's change move it?) -> a set."""
    return {(e.id, e.subs, e.missing) for r in rows for e in getattr(r, "episodes", None) or ()
            if getattr(e, "waiting", False)}


def no_subs_waiting(view):
    """Michi-NS: the view's waiting videos a way could get a subtitle for -> [(row, episode)] (Current's rows, then New
    arrivals', then Finished's — FINISHED-VIDEOS —, each once): never an audiobook's own item, a file gone, one being
    made now, one a finder still has its turn for (SUBS-ASK: `no_subs.FINDING`, until the round ends), or one Anki
    Miner already heard no speech in or couldn't open (`no_subs.DONE_NOTES`: offered again once a subtitle file
    comes)."""
    from app import no_subs
    out = []
    for r, e in _no_subs_all(view):
        said = _subs_kind(e)[0]
        if said != no_subs.MAKING and said not in no_subs.DONE_NOTES + no_subs.FINDING:
            out.append((r, e))
    return out


def no_subs_offer(view, settings):
    """(A worker.) Michi-NS: which ways can get the waiting videos a subtitle now -> {"make": Anki Miner makes them
    from the audio (`no_subs.can_make`: 3.11's `transcribe`), "hato": hato takes a list and you haven't said yes yet},
    or None (no waiting video, or neither way: the rows say *No subtitles yet*, as in 3.0). Never raises."""
    if not no_subs_waiting(view):
        return None
    try:
        from app import no_subs
        make = no_subs.can_make(settings) is not None
        lang = getattr(view, "language", "ja")       # Zh-C / Zh-H: Chinese only from a hato that finds it (1.3)
        hato = not (settings or {}).get(no_subs.setting(lang)) and no_subs.hato_finds(language=lang) is not None
    except Exception:
        return None
    return {"make": make, "hato": hato} if make or hato else None


def _no_subs_entry(view, offer, seen, hidden=frozenset()):
    """Michi-NS: ONE card for every video with no subtitle — a line per show (*Frieren (3)*, its own *Make them from
    the audio* while Anki Miner can), *Find them with hato* on the card while hato takes a list and you haven't said
    yes. Its key holds the videos' ids: a new one brings it back after *Not now* (SPEC §6), alone (`subs_key`); *Stop
    asking* (⋯) ends it. A video looked for the first time is no part of the key yet (SUBS-ASK: the card already there
    never counts again for it); one hato looks for again stays in it."""
    from app import no_subs
    hits = [(r, e) for r, e in no_subs_waiting(view) if subs_key(e.id) not in hidden]
    if not hits:
        return None
    shows = {}
    for r, e in hits:
        shows.setdefault(_group(r), (r, []))[1].append(e)
    make = bool(offer.get("make"))
    lines = tuple(NeedLine(key=f"subs:{g}", text=STRINGS["no_subs_line"].format(title=r.title, n=len(eps)),
                           item_id=None, label=r.title, number=len(eps), rel_path=None,
                           actions=("make_from_audio",) if make else ())
                  for g, (r, eps) in shows.items())
    ids = sorted(e.id for _r, e in hits)
    held = [e.id for _r, e in _no_subs_all(view) if subs_key(e.id) not in hidden and
            (_subs_kind(e)[0] not in no_subs.FINDING or _subs_kind(e)[1])]
    key = f"{NO_SUBS}:{_digest(sorted(held))}"
    zh = "_zh" if getattr(view, "language", "ja") == "zh" else ""      # Zh-H: the Chinese card's own sites and yes
    say = STRINGS[f"no_subs_say_both{zh}" if make and offer.get("hato") else "no_subs_say_make" if make else
                  f"no_subs_say_hato{zh}"]
    if any(_subs_kind(e)[0] == no_subs.FAILED for _r, e in hits):       # KNOWN-SMALL: hato's run failed: the row's words
        say = f"{view_rows.STRINGS['subs_failed']}. {say}"
    title = STRINGS["no_subs_title_one"] if len(ids) == 1 else STRINGS["no_subs_title"].format(n=len(ids))
    return Entry(key=key, kind=NO_SUBS, title=title, lines=lines,
                 actions=(f"find_with_hato{zh}",) if offer.get("hato") else (),
                 unseen=key not in seen and not all(subs_key(i) in seen for i in ids), say=say,
                 data={"shows": {f"subs:{g}": tuple(e.id for e in eps) for g, (_r, eps) in shows.items()},
                       "item_ids": tuple(ids), "held_ids": tuple(sorted(held))})


def pages_key(path):
    """06: one volume's own answer, as `subs_key` is a video's: *Not now* holds until another volume comes."""
    return f"{MANGA_RAW}-item:{_digest([library_store.path_key(path)])}"


def _manga_entry(manga, seen, hidden=frozenset()):
    """06: ONE card for every manga volume with no text (`manga_pages.offered`): a line each — its name, *No text yet*,
    why its last read ended — with its own *Read its pages* while the Anki Miner here reads pages; else the card says what
    it needs. A source folder that is the volume itself has no press: its `.mokuro` would land where no look reads."""
    left = [v for v in manga.get("volumes") or () if pages_key(v["path"]) not in hidden]
    if not left:
        return None
    offer, whys = manga.get("offer"), manga.get("why") or {}
    lines, paths = [], {}
    say = {manga_pages.NO_MINER: "manga_say_none", manga_pages.OLD_MINER: "manga_say_old"}.get(offer)
    for v in left:
        name = os.path.basename(v["path"])
        title = os.path.splitext(name)[0] if name.lower().endswith((".cbz", ".zip")) else name
        why = whys.get(v["path"])
        why = why and why[:1].upper() + why[1:]
        text = STRINGS["manga_line_outside" if v.get("outside") else "manga_line_why" if why else "manga_line"].format(
            title=title, why=why)
        key = pages_key(v["path"])
        if key in paths:                             # (two sources, one inside the other)
            continue
        paths[key] = v["path"]
        lines.append(NeedLine(key=key, text=text, item_id=None, label=title, number=v.get("pages"), rel_path=None,
                              actions=(("read_pages",) if offer == manga_pages.READY and not v.get("outside") else ())
                              + ("not_manga",)))
    return _manga_card(lines, paths, say, seen)


def _manga_card(lines, paths, say, seen):
    """The card of the volumes `lines` ({their keys: their paths}); `say`: what Anki Miner lacks, or None."""
    one = len(paths) == 1
    key = f"{MANGA_RAW}:{_digest(sorted(paths))}"
    return Entry(key=key, kind=MANGA_RAW, lines=tuple(lines), actions=(),
                 title=STRINGS["manga_title_one"] if one else STRINGS["manga_title"].format(n=len(paths)),
                 say=STRINGS[say or ("manga_say_one" if one else "manga_say")],
                 unseen=key not in seen and not all(k in seen for k in paths),
                 data={"paths": paths, "held": tuple(paths), "say": say})


def manga_without(entry, hidden):
    """The manga card as it is once its lines `hidden` were answered with their ✕ (the page at the press, before the
    next gather) -> an Entry; None: no line left."""
    left = {k: p for k, p in entry.data["paths"].items() if k not in hidden}
    if len(left) == len(entry.data["paths"]):
        return entry
    return _manga_card([ln for ln in entry.lines if ln.key in left], left, entry.data.get("say"),
                       () if entry.unseen else left) if left else None


def _gone_entry(group, hits, seen):
    hits = sorted(hits, key=lambda hit: hit[1].id)   # order-free (C1, the M4.1 adversary's N1): two pieces of one work
    row = hits[0][0]                                 # swapped in Current keep the card's key, lines, title and folder
    word = view_rows.MEDIA_WORD.get(row.media, "video")
    ids = [e.id for _r, e in hits]
    if len(hits) == 1:
        title = STRINGS["gone_title_one"].format(title=row.title, ep=hits[0][1].label)
    else:
        title = STRINGS["gone_title_n"].format(title=row.title, n=len(hits), unit=_unit(row.media))
    lines = tuple(NeedLine(key=item_key(e.id), text=STRINGS["gone_line"].format(label=e.label, rel=shown(e.rel_path)),
                           item_id=e.id, label=e.label, number=e.number, rel_path=e.rel_path,
                           actions=("choose_file", "keep_words", "remove")) for _r, e in hits)
    key = f"gone:{group}:{_digest(ids)}"
    return Entry(key=key, kind=GONE, title=title, lines=lines, actions=("choose_folder", "keep_words", "remove"),
                 unseen=key not in seen, say=STRINGS["gone_say"],
                 data={"work_id": row.work_id, "title": row.title, "media_word": word, "item_ids": tuple(ids),
                       "folder": _folder(hits[0][1].rel_path), "group": group})


def _beside_rows(view):
    """New arrivals' and Finished's rows of a store view (Current's are `view.rows`)."""
    if view is None or view.mode != "store":
        return ()
    return tuple(getattr(view, "arrivals", None) or ()) + tuple(
        r for m in getattr(view, "finished", None) or () for r in getattr(m, "rows", None) or ())


def _video_entry(group, hits, seen, mine_line, asked=False):
    row = hits[0][0]
    word = view_rows.MEDIA_WORD.get(row.media, "video")
    ids = [e.id for _r, e in hits]
    s = view_rows.STRINGS
    if len(hits) == 1:
        title = s["need_title_one"].format(title=row.title, ep=hits[0][1].label, word=word)
        say = s["need_line_one_asked" if asked else "need_line_one"].format(line=mine_line, word=word)
    else:
        title = s["need_title_n"].format(title=row.title, n=len(hits), unit=_unit(row.media), word=word)
        say = s["need_line_n_asked" if asked else "need_line_n"].format(line=mine_line, word=word)
    lines = tuple(NeedLine(key=item_key(e.id), text=f"{e.label} · " + s["need_ep"].format(word=word), item_id=e.id,
                           label=e.label, number=e.number, rel_path=e.rel_path,
                           actions=("choose_video",)) for _r, e in hits)
    key = f"video:{group}:{_digest(ids)}"
    return Entry(key=key, kind=NO_VIDEO, title=title, lines=lines,
                 actions=("find_videos", "choose_videos", "link_these"),
                 unseen=key not in seen, say=say,
                 data={"work_id": row.work_id, "title": row.title, "media_word": word, "item_ids": tuple(ids),
                       "folder": _folder(hits[0][1].rel_path), "group": group})


def _folder(rel):
    rel = _norm(rel)
    return rel.rsplit("/", 1)[0] if "/" in rel else ""


def _line(e):
    return NeedLine(key=item_key(e.id), text=STRINGS["gone_line"].format(label=e.label, rel=shown(e.rel_path)),
                    item_id=e.id, label=e.label, number=e.number, rel_path=e.rel_path,
                    actions=("choose_file", "keep_words", "remove"))


def _prefixes(rel):
    """A library path's folders, top first, as (key, as written): `Library/A/ep01.srt` -> Library, Library/A."""
    parts = _norm(rel).split("/")[:-1]
    return [("/".join(parts[:i]).casefold(), "/".join(parts[:i])) for i in range(1, len(parts) + 1)]


def _fold_gone(rows, gone, offline, seen, counts=None, settled=False):
    """K1 / K3: the cards that hold many shows' gone files -> ([Entry], {item_id folded into them}). The library
    first, once `settled` (every folder looked at this run, no root offline): LIBRARY_MIN gone files or more, of two
    shows or more, more than half of the LIBRARY's files (Current's, not under an offline root, and Goal's, Finished's
    and New arrivals' as `counts` holds them — Goal's 2,000 files never read as "most gone" for Current's 24) -> one
    `library-gone` card holding them all. Else each gone file goes to the top-most library folder
    above it holding FOLDER_MIN gone files or more, of two shows or more, more than half of its files gone -> one
    `files-folder` card each, in the order of their first gone file. Pure: the view's own flags, no file looked at."""
    hits = [hit for g in gone for hit in gone[g]]
    if len(hits) < min(FOLDER_MIN, LIBRARY_MIN) or len({_group(r) for r, _e in hits}) < 2:
        return [], set()
    files, names, total = {}, {}, 0
    for r in rows:
        for e in r.episodes:
            if offline(e.rel_path):
                continue
            total += 1
            for key, name in _prefixes(e.rel_path):
                files[key] = files.get(key, 0) + 1
                names.setdefault(key, name)
    if counts is not None:
        total += (counts.goal_files or 0) + (counts.finished or 0) + (counts.arrival_files or 0)
    if settled and len(hits) >= LIBRARY_MIN and 2 * len(hits) > total:
        return [_library_entry(hits, total, seen)], {e.id for _r, e in hits}
    lost, groups = {}, {}
    for r, e in hits:
        for key, _name in _prefixes(e.rel_path):
            lost[key] = lost.get(key, 0) + 1
            groups.setdefault(key, set()).add(_group(r))
    held = {}
    for r, e in hits:
        for key, _name in _prefixes(e.rel_path):
            if lost[key] >= FOLDER_MIN and len(groups[key]) >= 2 and 2 * lost[key] > files.get(key, 0):
                held.setdefault(key, []).append((r, e))
                break
    out = [_files_folder_entry(names[k], held[k], files.get(k, 0), seen) for k in held]
    return out, {e.id for k in held for _r, e in held[k]}


def _common_folder(rels):
    """The deepest library folder every one of `rels` lies under, as the first one writes it ('' none), compared as
    the store compares paths (a case apart is one folder)."""
    common = None
    for rel in rels:
        keys = [k for k, _n in _prefixes(rel)]
        if common is None:
            common = keys
            continue
        n = 0
        while n < len(common) and n < len(keys) and common[n] == keys[n]:
            n += 1
        common = common[:n]
    if not common:
        return ""
    return _prefixes(rels[0])[len(common) - 1][1]


def _titles(hits):
    return list(dict.fromkeys(r.title for r, _e in hits))


def _files_folder_entry(folder, hits, total, seen):
    hits = sorted(hits, key=lambda hit: hit[1].id)
    ids = [e.id for _r, e in hits]
    key = f"files:{_digest([folder.casefold()] + ids)}"
    plain = "/" not in _norm(folder) and library_store.TIER_OF_FOLDER.get(_norm(folder))   # a bare 2.x tier folder:
    title = STRINGS["files_folder_title_library" if plain else "files_folder_title"]       # never named (#7)
    return Entry(key=key, kind=FILES_FOLDER, title=title.format(n=view_rows.thousands(len(ids)), folder=shown(folder)),
                 lines=tuple(_line(e) for _r, e in hits), actions=("choose_folder", "remove"), unseen=key not in seen,
                 say=STRINGS["files_folder_say"].format(shows=_shows(_titles(hits))),
                 data={"folder": folder, "item_ids": tuple(ids), "shows": tuple(_titles(hits)), "n": len(ids),
                       "files": total})


def _emptied_entry(note, seen):
    """A5K-2: the library folder emptied under its record -> ONE card, *Start fresh* · *Keep my old library*; its key
    names the note's time (emptied again later, it asks again)."""
    key = f"emptied:{note.get('at') or ''}"
    files = note.get("files") or 0
    return Entry(key=key, kind=LIBRARY_EMPTIED, title=STRINGS["emptied_title"], lines=(),
                 actions=("start_fresh", "keep_old"), unseen=key not in seen,
                 say=STRINGS["emptied_say"].format(n=view_rows.thousands(int(files))), data={"files": files})


def _library_entry(hits, total, seen):
    hits = sorted(hits, key=lambda hit: hit[1].id)
    ids = [e.id for _r, e in hits]
    base = _common_folder([e.rel_path for _r, e in hits])
    key = f"library:{_digest(ids)}"
    return Entry(key=key, kind=LIBRARY_GONE,
                 title=STRINGS["library_title"].format(n=view_rows.thousands(len(ids)),
                                                       total=view_rows.thousands(total)),
                 lines=tuple(_line(e) for _r, e in hits), actions=("start_fresh", "choose_folder"),
                 unseen=key not in seen, say=STRINGS["library_say"],
                 data={"folder": base, "item_ids": tuple(ids), "shows": tuple(_titles(hits)), "n": len(ids),
                       "files": total})


def match_tree(folder, base, lines):
    """*Choose a folder…* on a folder's or the library's card (a worker): each gone line's file in `folder` at its own
    place under `base` (its library folder: `Library/A/ep01.srt` under `Library` is `<folder>/A/ep01.srt`), else the
    one file under `folder` with its name -> [(line, path)]. One walk of `folder`; never a name two files share, nor
    two gone lines share (each would take the one file), and never one file for two lines."""
    by_name = None
    base = [p.casefold() for p in _norm(base).split("/") if p]
    shared = {}                                      # how many gone lines carry each name
    for ln in lines:
        name = _norm(ln.rel_path).rsplit("/", 1)[-1].casefold()
        shared[name] = shared.get(name, 0) + 1
    claimed = set()
    out = []
    for ln in lines:
        parts = [p for p in _norm(ln.rel_path).split("/") if p]
        inside = parts[len(base):] if base and [p.casefold() for p in parts[:len(base)]] == base else parts
        there = os.path.join(folder, *inside) if inside else ""
        if there and os.path.isfile(there) and os.path.normcase(there) not in claimed:
            claimed.add(os.path.normcase(there))
            out.append((ln, there))
            continue
        if by_name is None:                          # walked once, only when a file isn't at its place
            by_name = {}
            for where, dirs, names in os.walk(folder):
                dirs[:] = [d for d in dirs if not d.startswith(".")]   # never the trash (its files go in 30 days)
                for name in names:
                    by_name.setdefault(name.casefold(), []).append(os.path.join(where, name))
        name = parts[-1].casefold() if parts else ""
        same = by_name.get(name) or ()
        if len(same) == 1 and shared.get(name) == 1 and os.path.normcase(same[0]) not in claimed:
            claimed.add(os.path.normcase(same[0]))
            out.append((ln, same[0]))
    return out


def _bulk(shows):
    """The one answer for many shows (lean 4: two shows or more of a kind), or None."""
    gone = [e for e in shows if e.kind == GONE]
    video = [e for e in shows if e.kind == NO_VIDEO]
    n_gone = sum(len(e.lines) for e in gone)
    n_video = sum(len(e.lines) for e in video)
    actions, labels = [], {}
    if len(video) >= 2:
        actions.append("find_all")
        labels["find_all"] = STRINGS["find_all"].format(n=n_video, m=len(video))
    if len(gone) >= 2:
        actions += ["keep_all", "remove_all"]
        labels["keep_all"] = STRINGS["keep_all"].format(n=n_gone)
        labels["remove_all"] = STRINGS["remove_all"].format(n=n_gone)
    if not actions:
        return None
    m = len({e.data["work_id"] if e.data["work_id"] is not None else e.key for e in (gone if len(gone) >= 2 else [])
             + (video if len(video) >= 2 else [])})
    if len(gone) >= 2 and len(video) >= 2:
        title = STRINGS["bulk_title_both"].format(m=m)
    elif len(gone) >= 2:
        title = STRINGS["bulk_title_files"].format(n=n_gone, m=len(gone))
    else:
        title = STRINGS["bulk_title_videos"].format(n=n_video, m=len(video))
    data = {"labels": labels, "videos": (n_video, len(video)), "files": (n_gone, len(gone)),
            "video_keys": tuple(e.key for e in video),
            "keys": tuple(sorted(e.key for e in shows if (e.kind == GONE and len(gone) >= 2) or   # order-free
                                 (e.kind == NO_VIDEO and len(video) >= 2))),                       # (C1)
            "item_ids": tuple(sorted(i for e in gone for i in e.data["item_ids"])) if len(gone) >= 2 else ()}
    return Entry(key="bulk", kind=BULK, title=title, lines=(), actions=tuple(actions), unseen=False,
                 say=STRINGS["bulk_say"], data=data)


def _ask_entry(ask, by_id, seen):
    rel = _norm(ask.get("rel"))
    if not rel:
        return None
    lines = []
    for c in ask.get("candidates") or ():
        if isinstance(c, dict):
            cid, crel, ctitle = c.get("id"), c.get("rel_path"), c.get("title")
        else:
            cid, crel, ctitle = c, None, None
        hit = by_id.get(cid)
        if hit is not None:
            ctitle = f"{hit[0].title} · {hit[1].label}"
            crel = crel or hit[1].rel_path
        crel = _norm(crel)
        ctitle = ctitle or view_rows.stem(crel.rsplit("/", 1)[-1]) or f"#{cid}"
        lines.append(NeedLine(key=item_key(cid), text=STRINGS["ask_line"].format(title=ctitle, rel=shown(crel) or "?"),
                              item_id=cid, label=ctitle, number=None, rel_path=crel, actions=("this_one",)))
    if not lines:
        return None
    name = rel.rsplit("/", 1)[-1]
    if len(lines) == 1:
        title = STRINGS["ask_title_one"].format(name=name, old=shown(lines[0].rel_path) or lines[0].label)
    else:
        title = STRINGS["ask_title_n"].format(name=name, n=len(lines))
    key = f"ask:{_digest([rel.casefold()] + [ln.item_id for ln in lines])}"
    return Entry(key=key, kind=ASK, title=title, lines=tuple(lines), actions=("its_new",), unseen=key not in seen,
                 say=STRINGS["ask_say"].format(rel=shown(rel)), data={"rel": rel})


def _offline_entry(root, by_id, seen):
    ids = tuple(sorted(i for i, (_r, e) in by_id.items() if _under(e.rel_path, root.rel)))   # order-free (C1: a
    #                                                                     reorder of Current rebuilds no card)
    n = root.files if root.files is not None else len(ids)
    title = STRINGS["offline_title_one"].format(label=root.label) if n == 1 else \
        STRINGS["offline_title"].format(label=root.label, n=view_rows.thousands(n))
    key = f"offline:{os.path.normcase(os.path.abspath(root.path)) if root.path else root.rel}"
    # IK-8: no *Remove* here — a drive that's only unplugged must never go to the trash
    return Entry(key=key, kind=OFFLINE, title=title, lines=(), actions=("keep_words",), unseen=key not in seen,
                 say=STRINGS["offline_say"], data={"path": root.path, "rel": root.rel, "files": n, "item_ids": ids})


def folder_key(path):
    """A gone folder's card key: the folder, as the store compares paths (a case or slash apart is one)."""
    return f"folder:{library_store.path_key(os.path.abspath(path))}"


def _shows(titles):
    """The shows a folder held, in plain words: *A*, *A and B*, *A, B and C*, *A, B, C and 2 more*."""
    titles = [t for t in titles or () if t]
    if len(titles) <= 2:
        return STRINGS["shows_and"].format(a=titles[0], b=titles[1]) if len(titles) == 2 else "".join(titles)
    if len(titles) == 3:
        return STRINGS["shows_and"].format(a=", ".join(titles[:2]), b=titles[2])
    return STRINGS["shows_more"].format(shows=", ".join(titles[:3]), n=len(titles) - 3)


def _folder_entry(row, seen):
    """T6: a gone source folder's card — the folder and where it was (its title), the shows it held and what each
    answer does (its line). *Stop reading it* leads where nothing is left for it to find: every episode Finished, or
    a look reads them elsewhere already (the folder holds none now)."""
    path = os.path.normpath(row["path"])
    name, parent = os.path.basename(path) or path, os.path.dirname(path) or path
    n = int(row.get("items") or 0)
    found = list(row.get("found_in") or ())
    shows = _shows(row.get("shows")) or name
    episodes = STRINGS["episode_one"] if n == 1 else STRINGS["episode_n"].format(n=n)
    finished = bool(row.get("finished"))
    if n and finished:
        said = [STRINGS["folder_finished"].format(shows=shows, episodes=episodes)]
    elif n:
        said = [STRINGS["folder_held"].format(shows=shows, episodes=episodes)]
    else:
        said = [STRINGS["folder_held_none"].format(shows=shows)]
    if found and not n:
        said.append(STRINGS["folder_read_now"].format(found=found[0]))
    elif found:
        said.append(STRINGS["folder_found_finished" if finished else "folder_found"].format(found=found[0]))
    elif not finished:
        said.append(STRINGS["folder_moved"])
    said.append(STRINGS["folder_stay"])
    stop_first = finished or bool(found and not n)
    actions = (("stop_reading", "find_folder") if stop_first else ("find_folder", "stop_reading")) + ("keep_waiting",)
    key = folder_key(path)
    return Entry(key=key, kind=FOLDER_GONE, title=STRINGS["folder_title"].format(name=name, parent=parent), lines=(),
                 actions=actions, unseen=key not in seen, say=" ".join(said),
                 data={"root": row["id"], "path": row["path"], "name": name, "items": n, "found_in": tuple(found),
                       "finished": finished, "shows": tuple(row.get("shows") or ()), "language": row.get("language")})


def _settings_folder_entry(path, seen):
    """SI-3: a video folder the imported settings name that this PC lacks — *Find it…* puts the folder picked in its
    place, *Stop looking there* takes it out of Connect's video folders (`settings_io.folder_change`); either way the
    card goes, as it does once the folder is there."""
    key = f"settings-folder:{library_store.path_key(os.path.abspath(path))}"
    return Entry(key=key, kind=SETTINGS_FOLDER, title=STRINGS["settings_folder_title"].format(path=path), lines=(),
                 actions=("find_settings_folder", "drop_settings_folder"), unseen=key not in seen,
                 say=STRINGS["settings_folder_say"], data={"path": path})


def _gap_entry(gap, seen, carded=()):
    """`carded`: the items that hold a card picked one by one (Connect's `pressed`)."""
    items = list(dict.fromkeys(gap.get("items") or ()))
    since, until = gap.get("since"), gap.get("until") or ""
    span = STRINGS["gap_span"].format(a=since[:10], b=until[:10]) if since else STRINGS["gap_until"].format(b=until[:10])
    n = len(items)
    words = "gap_title" if not gap.get("pressed") else "gap_pressed" if set(items) <= set(carded) else "gap_uncarded"
    title = STRINGS[words].format(span=span, n=n, noun="episode" if n == 1 else "episodes",
                                  have="has" if n == 1 else "have", own="its" if n == 1 else "their")
    key = f"gap:{gap.get('id')}"
    return Entry(key=key, kind=GAP, title=title, lines=(), actions=("make_cards", "leave_them"),
                 unseen=key not in seen, say="", data={"gap_id": gap.get("id"), "item_ids": tuple(items)})


def _first_cards_entry(rows, seen, mine_line, cards_on=False, later=False):
    """D1's one line: the first `mine_line` episodes of Current (fewer while Current holds fewer). `cards_on` (Connect's
    switch already on, setup's page 5 said yes): the same question, its actions' words never offering to turn it on
    (SRC W1 fix, Decision 1). `later` (Kantan-B2b: its *Not now* pressed): it stays until a yes, *Make cards* alone."""
    have = sum(1 for r in rows if r.tier in ("now", "soon") for e in r.episodes if not e.missing)
    n = min(mine_line, have) if have else mine_line
    title = STRINGS["first_title_one"] if n == 1 else STRINGS["first_title"].format(n=n)
    actions = ("first_cards_on", "not_now_on") if cards_on else ("first_cards", "not_now")
    return Entry(key=FIRST_CARDS, kind=FIRST_CARDS, title=title, lines=(), actions=actions[:1] if later else actions,
                 unseen=FIRST_CARDS not in seen, say=STRINGS["first_say_later" if later else "first_say"],
                 data={"n": n})


def _more_entry(view, waiting, seen):
    """ONB-4's one line (PROVISIONAL; offered by a small start, `setup_wizard.start_cards`, and not answered — the
    caller's check): *Your first 3 episodes' cards are nearly studied. Ready for more?* · *Next 20 episodes* (the full
    start's line and *Keep up to*, `setup_wizard.more_cards`) · *Keep it small* (answered for good). Only while the
    store's line is still a small start's (1 to its 3: a line the learner moved in Settings is their answer already),
    `waiting` (the bar's count; None: no backlog saved, nothing known) is MORE_AT or fewer, and a file of the line
    carries cards (the start's cards were made: before that, nothing waits because nothing was made). The line's walk
    ends at its last file (≤ 3 files, a row's first) -> Entry or None."""
    line = getattr(view, "mine_line", None)
    if not isinstance(waiting, int) or waiting > MORE_AT or not isinstance(line, int) or line <= 0 or \
            getattr(view, "mode", None) != "store":
        return None
    from app.services.setup_wizard import START_SIZES
    small, to, cap = START_SIZES["small"][0], *START_SIZES["full"]
    if line > small or not _line_has_cards(view.rows, line):
        return None
    title = STRINGS["more_title_one"] if line == 1 else STRINGS["more_title"].format(n=line)
    return Entry(key=MORE_CARDS, kind=MORE_CARDS, title=title, lines=(), actions=("more_cards", "keep_small"),
                 unseen=MORE_CARDS not in seen, say=STRINGS["more_say"].format(to=to, cap=cap, n=line),
                 data={"n": line, "to": to, "cap": cap})


def _auto_entry(move, seen, answered, cards_on=False, cap=None):
    """AUTO-SAY's one card (PROVISIONAL; Sonic 2026-12-03: the named levels stay, "but make sure it tells them"):
    Automatic moved the level at a Generate — *Automatic moved to Rare: 4,431 words on your list (was 812).* Its line
    behind the ?: more words per episode (a rarer level) or fewer (a commoner one); with Connect on (`cards_on`), that
    the cards waiting stay at *Keep up to* (`cap`; Connect's raise mines the new words under it, `connect/level.py`) or
    that the words that left keep their cards (N38). One card a move (its key the move's time): *OK* answers it for
    good, the next move asks again; *Level…* opens Settings › Level. `move`: `read_auto_move`'s record -> Entry or
    None (answered, or a record it can't say)."""
    from app import word_selection
    was = move.get("was") or {}
    band, old = move.get("band"), was.get("band")
    if not isinstance(band, str) or not isinstance(old, str) or band == old or not isinstance(move.get("words"), int):
        return None
    key = f"{AUTO_MOVED}:{move.get('at')}"
    if key in answered:
        return None
    order = word_selection.BANDS_ORDER
    rarer = order.index(band) > order.index(old) if band in order and old in order else \
        not isinstance(was.get("words"), int) or move["words"] > was["words"]
    name = word_selection.band_label(band)
    title = STRINGS["auto_title"].format(band=name, words=move["words"], was=was["words"]) \
        if isinstance(was.get("words"), int) else \
        STRINGS["auto_title_band"].format(band=name, words=move["words"], was=word_selection.band_label(old))
    if rarer:
        say = STRINGS["auto_up"] if not cards_on or not isinstance(cap, int) else \
            STRINGS["auto_up_cards_free"] if cap == 0 else STRINGS["auto_up_cards"].format(cap=cap)
    else:
        say = STRINGS["auto_down_cards"] if cards_on else STRINGS["auto_down"]
    return Entry(key=key, kind=AUTO_MOVED, title=title, lines=(), actions=("auto_ok", "auto_level"),
                 unseen=key not in seen, say=say, data={"band": band, "was": old, "rarer": rarer})


def _voice_entry(ai_waiting, seen, running=None):
    """VOICE-SETUP's one line (PROVISIONAL; Sonic § 108): *Some cards need the AI voice: set it up* — while `ai_waiting`
    cards have no real sound to cut from and the AI voice isn't set up (the window hands the count in only then) and
    it isn't answered (the caller's check). *Set it up* opens the voice's own guide; *Not now* answers it for good
    (Settings › Anki & mining › *Card sound* has it any time). `running` (NEEDS-FIX): the voice's setup run as it is
    now ({"phase", "step", "of"}) while it runs — the card says where it is, and its one press, *Show it*, opens the
    guide there (`voice_running`) -> Entry or None."""
    if not isinstance(ai_waiting, int) or ai_waiting <= 0:
        return None
    if running:
        testing = running.get("phase") == "testing"
        title = STRINGS["voice_testing_title"] if testing else STRINGS["voice_running_title"].format(
            step=running.get("step") or 1, of=running.get("of") or 6)
        return Entry(key=VOICE_SETUP, kind=VOICE_SETUP, title=title, lines=(), actions=("voice_setup",),
                     unseen=VOICE_SETUP not in seen, say=STRINGS["voice_running_say"],
                     data={"n": ai_waiting, "running": True, "labels": {"voice_setup": STRINGS["voice_show_it"]}})
    return Entry(key=VOICE_SETUP, kind=VOICE_SETUP, title=STRINGS["voice_title"], lines=(),
                 actions=("voice_setup", "voice_not_now"), unseen=VOICE_SETUP not in seen,
                 say=STRINGS["voice_say_one"] if ai_waiting == 1 else STRINGS["voice_say"].format(n=ai_waiting),
                 data={"n": ai_waiting})


def voice_running(entry, running):
    """NEEDS-FIX: VOICE-SETUP's card `entry` as the voice's setup run now is (`running`: its state while it installs or
    tests) — what the window shows at each of the run's steps without gathering again -> Entry (its seen state kept)."""
    n = (entry.data or {}).get("n")
    got = _voice_entry(n, (), running)
    return entry if got is None else got._replace(unseen=entry.unseen)


def sound_key(record):
    """*Not now*'s key: how many cards can get real sound — more ask again, fewer never do."""
    return f"{CARD_SOUND}:{int((record or {}).get('real') or 0)}"


def _sound_entry(record, seen, answered=frozenset()):
    """AUDIO-FILL's one card (PROVISIONAL; Sonic § 106): *N cards have no sentence audio, and your library has their
    lines* · *Add sound* · *Not now* — while Card sound's count (`card_sound.counted`, kept by Connect) has cards real
    sound can go on now. The AI voice's cards are never this card's: they get the voice by themselves while it is on
    (VOICE-SETUP's card asks for it otherwise) -> Entry or None."""
    n = int((record or {}).get("real") or 0)
    key = sound_key(record)
    if n <= 0 or any(k.startswith(CARD_SOUND + ":") and k.rpartition(":")[2].isdigit() and
                     int(k.rpartition(":")[2]) >= n for k in answered):
        return None
    return Entry(key=key, kind=CARD_SOUND, title=STRINGS["sound_title_one"] if n == 1 else
                 STRINGS["sound_title"].format(n=n), lines=(), actions=("add_sound", "sound_not_now"),
                 unseen=key not in seen, say=STRINGS["sound_say"], data={"n": n})


def _line_has_cards(rows, line):
    """Whether a file in the mine line (`Episode.in_top`) has cards in Anki, walking Current only down to the line's
    `line`-th file."""
    from app.services import stone_plan
    top = 0
    for row in rows:
        for e in row.episodes:
            if e.in_top:
                if stone_plan.in_anki(e):           # (one card you pressed for is no first mining: MINED-BY-PRESS)
                    return True
                top += 1
                if top >= line:
                    return False
    return False


FLAG_WORDS = ("red", "orange", "green", "blue", "pink", "turquoise", "purple")


def signal_words(terms):
    """Known from Anki's states as the question says them: *suspended and marked*, *flagged red*."""
    words = []
    for term in terms or ("suspended",):
        if term.startswith("flag:") and term[5:].isdigit() and 1 <= int(term[5:]) <= len(FLAG_WORDS):
            words.append(f"flagged {FLAG_WORDS[int(term[5:]) - 1]}")
        else:
            words.append(term)
    return " and ".join(words)


def _known_entry(offer, seen):
    n, states = int(offer.get("cards") or 0), signal_words(offer.get("terms"))
    title = (STRINGS["known_title_one"].format(states=states) if n == 1
             else STRINGS["known_title"].format(states=states, n=n))
    key = f"{KNOWN_OFFER}:{offer.get('id') or n}"         # the offer's own cards: a new offer counts again
    return Entry(key=key, kind=KNOWN_OFFER, title=title, lines=(), actions=("mark_known", "leave_known"),
                 unseen=key not in seen, say=STRINGS["known_say"].format(states=states), data={"cards": n})


def _green_entry(offer, seen):
    n, flag = int(offer.get("cards") or 0), offer.get("flag")
    colour = FLAG_WORDS[flag - 1] if isinstance(flag, int) and 1 <= flag <= len(FLAG_WORDS) else FLAG_WORDS[2]
    title = (STRINGS["green_title_one"].format(colour=colour) if n == 1
             else STRINGS["green_title"].format(colour=colour, n=n))
    key = f"{GREEN_OFFER}:{offer.get('id') or n}"         # the offer's own cards: a new offer counts again
    return Entry(key=key, kind=GREEN_OFFER, title=title, lines=(), actions=("swap_green", "leave_green"),
                 unseen=key not in seen, say=STRINGS["green_say"].format(colour=colour), data={"cards": n})


def _spoiler_entry(offer, seen):
    """SPOILER-SAFE D2: *Spoilers*' one offer at switch-on (`connect/spoiler_offer.offer`) — *Swap them* / *Leave
    them*; the cards with no line from what you've watched yet are counted in the title and said to stay."""
    n, k = int(offer.get("cards") or 0), int(offer.get("none") or 0)
    title = STRINGS["spoiler_title_one"] if n + k == 1 else STRINGS["spoiler_title"].format(n=n + k)
    say = STRINGS["spoiler_say_none"].format(n=n, k=k) if k else STRINGS["spoiler_say"]
    key = f"{SPOILER_OFFER}:{offer.get('id') or n}"       # the offer's own cards: a new offer counts again
    return Entry(key=key, kind=SPOILER_OFFER, title=title, lines=(), actions=("swap_spoilers", "leave_spoilers"),
                 unseen=key not in seen, say=say, data={"cards": n})


def backlog_offer(language, settings=None):
    """The shows behind 順's deck's new cards (`modules/junban/backlog_shows`'s last offer, read-only), or None (no
    offer, 順 not in this Surasura or switched off, no deck saved, or an offer worked out for another deck — setup's
    page may look at a deck that is never saved)."""
    settings = settings or {}
    if settings.get("enable_junban") is False:
        return None
    try:
        from app.services import setup_wizard
        deck = setup_wizard.junban_deck(settings, language)
        if not deck:
            return None
        from modules.junban import backlog_shows
        return backlog_shows.offer(language, deck=deck)
    except Exception:
        return None


def behind_key(show):
    """A waiting show's *Leave them* key: its title (`plain`) — a new episode of it, or one of its files placed by hand,
    never asks again; another show waiting does."""
    import unicodedata
    title = unicodedata.normalize("NFKC", str((show or {}).get("title") or "")).casefold()
    return f"{BACKLOG_SHOWS}:{''.join(ch for ch in title if ch.isalnum())}"


def _names(shows, most=5):
    words = [STRINGS["behind_name"].format(title=s.get("title") or "?", n=int(s.get("cards") or 0))
             for s in shows[:most]]
    if len(shows) > most:
        words.append(STRINGS["behind_more"].format(k=len(shows) - most))
    return ", ".join(words)


def backlog_head(record):
    """The offer's first sentence (the card's and setup's *Card order* line): *Your 2,300 new cards come from 14 shows;
    12 are on this PC.*"""
    shows = [s for s in (record or {}).get("shows") or () if isinstance(s, dict)]
    n, every = int((record or {}).get("cards") or 0), int((record or {}).get("all") or 0)
    cards = (STRINGS["behind_cards_one"] if n == 1 and every <= 1 else
             STRINGS["behind_cards"].format(n=n) if every <= n else STRINGS["behind_cards_some"].format(n=n))
    found = sum(1 for s in shows if s.get("state") != "away")
    come = "comes" if n == 1 and every <= 1 else "come"
    if len(shows) == 1:
        return STRINGS["behind_from_one" if found else "behind_from_one_away"].format(cards=cards, come=come)
    key = "behind_from" if found > 1 else "behind_from_found_one" if found == 1 else "behind_from_none"
    return STRINGS[key].format(cards=cards, come=come, s=len(shows), found=found)


def _backlog_entry(record, view, seen, answered=frozenset()):
    """ONE card for the shows behind the backlog (A7B-3), or None when none of their files waits in New arrivals now
    (`view.arrivals`: one placed by hand, or by *Add them*, since the offer was worked out is no longer offered) or
    every show still waiting was left (*Leave them*: `behind_key`, one per show)."""
    arrivals = {i for a in (getattr(view, "arrivals", None) or ()) for i in (a.item_ids or ())}
    shows = [s for s in record.get("shows") or () if isinstance(s, dict)]
    waiting = [dict(s, ids=[i for i in s.get("ids") or () if i in arrivals])
               for s in shows if s.get("state") == "waiting" and behind_key(s) not in answered]
    waiting = [s for s in waiting if s["ids"]]
    if not waiting:
        return None
    head, found = backlog_head(record), sum(1 for s in shows if s.get("state") != "away")
    k = len(waiting)
    ask = (STRINGS["behind_add_it"] if k == 1 and found == 1 else STRINGS["behind_add_all"] if k == found else
           STRINGS["behind_add_one"] if k == 1 else STRINGS["behind_add"].format(k=k))
    away = [s for s in shows if s.get("state") == "away"]
    say = " ".join([STRINGS["behind_waiting"].format(names=_names(waiting))] +
                   ([STRINGS["behind_away"].format(names=_names(away))] if away else []))
    ids = sorted(i for s in waiting for i in s["ids"])
    left = sorted(behind_key(s) for s in waiting)
    key = f"{BACKLOG_SHOWS}:{_digest(left)}"                        # seen: these shows; another one counts again
    return Entry(key=key, kind=BACKLOG_SHOWS, title=f"{head} {ask}", lines=(), actions=("add_shows", "leave_shows"),
                 unseen=key not in seen, say=say, data={"ids": ids, "shows": len(waiting), "left": left})


def deck_strays(language, settings=None):
    """Michi-DK: the cards Connect made for `language` outside the deck Surasura shows (`connect/decks.strays`, read on
    the window's worker; Anki asked at most every few minutes), or None. Never raises."""
    try:
        from app.connect import decks
        return decks.strays(settings or {}, language)
    except Exception:
        return None


def strays_key(record):
    """*Leave them*'s key: Surasura's deck, the decks the cards are in, and how many — cards in another deck, or more
    of them, ask again; fewer (some moved or deleted by hand) never do."""
    held = {d: int(n or 0) for d, n in (record.get("from") or {}).items() if int(n or 0) > 0}
    return f"{DECK_STRAYS}:{_digest([record.get('deck') or ''] + sorted(held))}:{sum(held.values())}"


def _left(key, answered):
    """Was *Leave them* answered for these decks with as many cards or more?"""
    head, _sep, n = key.rpartition(":")
    return any(k.rpartition(":")[0] == head and k.rpartition(":")[2].isdigit() and int(k.rpartition(":")[2]) >= int(n)
               for k in answered if k.startswith(DECK_STRAYS + ":"))


def _strays_entry(record, seen, answered=frozenset()):
    held = {d: int(n) for d, n in (record.get("from") or {}).items() if int(n or 0) > 0}
    deck, n = str(record.get("deck") or ""), sum(held.values())
    key = strays_key(record)
    if not deck or not n or _left(key, answered):
        return None
    where = (STRINGS["strays_where"].format(deck=next(iter(held))) if len(held) == 1
             else STRINGS["strays_where_n"].format(k=len(held)))
    title = (STRINGS["strays_title_one"] if n == 1 else STRINGS["strays_title"]).format(n=n, where=where, deck=deck)
    return Entry(key=key, kind=DECK_STRAYS, title=title, lines=(), actions=("move_cards", "leave_cards"),
                 unseen=key not in seen, say=STRINGS["strays_say"].format(deck=deck),
                 data={"deck": deck, "cards": n, "from": held,
                       "labels": {"move_cards": STRINGS["strays_move"].format(deck=deck)}})


def _shelf_entry(connect, seen, answered=frozenset()):
    """Kyou-SH (a tester's 236 cards: the shelf said nowhere; PROVISIONAL): ONE card while cards Connect made sit on its
    shelf — Connect's record's `shelf` (`status._shelf`: `on_shelf`, its restore points newest first). Its key names
    the newest restore point (the review: never an older one once the newest is back), so *Leave them* holds until
    the shelf takes more. *Put back* puts
    back every restore point still holding cards (`data["runs"]`: the window's `switch.put_back`, the one Connect's
    switch uses)."""
    shelf = connect.get("shelf") or {}
    n = int(shelf.get("on_shelf") or 0)
    runs = [r["run"] for r in shelf.get("runs") or () if r.get("run") and (r.get("back") or 0) < (r.get("cards") or 0)]
    if n <= 0 or not runs:
        return None
    key = f"{SHELVED}:{(shelf.get('runs') or [{}])[0].get('run') or runs[0]}"
    if key in answered:
        return None
    title = STRINGS["shelved_title_one"] if n == 1 else STRINGS["shelved_title"].format(n=n)
    return Entry(key=key, kind=SHELVED, title=title, lines=(), actions=("put_back_shelf", "leave_shelf"),
                 unseen=key not in seen, say=STRINGS["shelved_say"], data={"runs": runs, "cards": n})


def _tidy_entry(connect, seen, answered=frozenset()):
    """Kyou-SH2 (PROVISIONAL): ONE card after Tidy deleted cards — Connect's record's `tidied` (`status._tidied`: the
    newest tidy not undone). Its key names that tidy, so *OK* holds until the next one; *Undo* is `tidy.act_undo`
    with `data["id"]`."""
    tidied = (connect or {}).get("tidied") or {}
    n = int(tidied.get("cards") or 0)
    if n <= 0 or not tidied.get("id"):
        return None
    key = f"{TIDIED}:{tidied['id']}:{tidied.get('at') or ''}"     # its time too: a ledger made again counts from 1
    if key in answered:
        return None
    title = STRINGS["tidied_title_one"] if n == 1 else STRINGS["tidied_title"].format(n=n)
    say = STRINGS["tidied_say_now"] if tidied.get("why") == "now" else STRINGS["tidied_say"]
    return Entry(key=key, kind=TIDIED, title=title, lines=(), actions=("undo_tidy", "leave_tidy"),
                 unseen=key not in seen, say=say, data={"id": int(tidied["id"]), "cards": n})


DELETED_ACTIONS = ("dw_known", "dw_ignore", "dw_parsing", "dw_bad")       # a line's four chips (WL-35)
DELETED_ALL = ("dw_all_known", "dw_all_ignore", "dw_all_parsing", "dw_all_bad")    # *Same for all*
DELETED_MANY = 10                       # WL-27: this many or more is a mass delete (its title asks for a few)
# Kyou-DW 3 (PROVISIONAL): *Parsing mistake*'s follow-up — The word is wrong · Only in this sentence, the look's guess
# first (`connect.deleted.likely`: "line" → Only in this sentence first); never answered for the learner
DELETED_HOW = f"{DELETED}-how"
DELETED_HOW_ALL = "all"                 # the whole card's follow-up line (`deleted_how_key(None)`)
HOW_ACTIONS = ("dw_word_wrong", "dw_only_line")
HOW_ALL = ("dw_all_word_wrong", "dw_all_only_line")


def deleted_line_key(note_id):
    return f"{DELETED}:{int(note_id)}"


def deleted_how_key(note_id):
    """The follow-up line's key: one card's (`note_id`), or the whole card's (None)."""
    return f"{DELETED_HOW}:{DELETED_HOW_ALL if note_id is None else int(note_id)}"


def _first(actions, line_first):
    return tuple(reversed(actions)) if line_first else actions


def old_line_key(word):
    return f"{OLD_DELETES}:{word}"


def _deleted_text(word, sentence):
    sentence = " ".join(str(sentence or "").split())
    return f"「{word}」 {sentence}" if sentence else f"「{word}」"


def _deleted_entries(connect, seen, answered=frozenset(), asking=frozenset()):
    """Kyou-DW (PROVISIONAL): ONE quiet card for the cards you deleted that Surasura asks about (Connect's record's
    `deleted.asked`: `connect.deleted.status_of`) — a line a card, each with Known · Ignore · Parsing mistake · Bad
    card; two or more: the same four for all, and *Leave them* (each line answered: never asked again). A line
    answered or left leaves the card (its key, `deleted_line_key`); a new delete joins it. Then ONE card, once, for
    the deletes from before it asked (`deleted.old`): *Forget* a line (the store's `allow_again`), *Forget all*,
    *Keep them* (answered for good). Kyou-DW 3: a card whose *Parsing mistake* was pressed (`asking`: its note id)
    has one more line under its own — *The word is wrong* · *Only in this sentence*, the look's guess first
    (`likely`); *All parsing mistakes* (`asking` holds the card's own key: a card that changed since — a line
    answered, a new delete — asks again) asks it once, first on the card, for every card."""
    rec = (connect or {}).get("deleted") or {}
    out = []
    asked = [a for a in rec.get("asked") or () if deleted_line_key(a["note_id"]) not in answered]
    if asked:
        lines = []
        for a in asked:
            lines.append(NeedLine(key=deleted_line_key(a["note_id"]), text=_deleted_text(a["word"], a.get("sentence")),
                                  item_id=a.get("item_id"), label=a["word"], number=int(a["note_id"]), rel_path=None,
                                  actions=DELETED_ACTIONS))
            if int(a["note_id"]) in asking:
                lines.append(NeedLine(key=deleted_how_key(a["note_id"]), text=STRINGS["deleted_how"].format(
                    word=a["word"]), item_id=a.get("item_id"), label=a["word"], number=int(a["note_id"]),
                    rel_path=None, actions=_first(HOW_ACTIONS, a.get("likely") == "line")))
        n = len(asked)
        key = f"{DELETED}:" + ",".join(str(int(a["note_id"])) for a in asked)
        if n > 1 and key in asking:
            # most cards' guess first (a tie: The word is wrong)
            line_first = 2 * sum(1 for a in asked if a.get("likely") == "line") > n
            lines.insert(0, NeedLine(key=deleted_how_key(None), text=STRINGS["deleted_how_all"].format(n=n),
                                     item_id=None, label="", number=None, rel_path=None,
                                     actions=_first(HOW_ALL, line_first)))
        lines = tuple(lines)
        title = (STRINGS["deleted_title_one"] if n == 1 else
                 STRINGS["deleted_title_many" if n >= DELETED_MANY else "deleted_title"].format(n=n))
        whole = DELETED_ALL if n > 1 else ()
        if n > 1 and key in asking:
            whole = tuple(a for a in whole if a != "dw_all_parsing")    # its follow-up stands in its place
        out.append(Entry(key=key, kind=DELETED, title=title, lines=lines,
                         actions=whole + ("dw_leave",), unseen=key not in seen,
                         say=STRINGS["deleted_say"], data={"notes": [int(a["note_id"]) for a in asked]}))
    old = [o for o in rec.get("old") or () if OLD_DELETES not in answered and old_line_key(o["word"]) not in answered]
    if old:
        lines = tuple(NeedLine(key=old_line_key(o["word"]), text=_deleted_text(o["word"], o.get("sentence")),
                               item_id=None, label=o["word"], number=None, rel_path=None, actions=("dw_forget",))
                      for o in old)
        n = len(lines)
        title = STRINGS["old_deletes_title_one"] if n == 1 else STRINGS["old_deletes_title"].format(n=n)
        out.append(Entry(key=OLD_DELETES, kind=OLD_DELETES, title=title, lines=lines,
                         actions=(("dw_forget_all",) if n > 1 else ()) + ("dw_keep_old",),
                         unseen=OLD_DELETES not in seen, say=STRINGS["old_deletes_say"],
                         data={"words": [o["word"] for o in old]}))
    return out


def _tidy_unsaved_entry(connect, seen, answered=frozenset()):
    """Kyou-SH3 (PROVISIONAL, F4): ONE card when Tidy's backup didn't read back — Connect's record's `tidy_unsaved`
    (`status._tidy_unsaved`: nothing was deleted, every card home). Nothing to undo: *OK* only (answered: this
    tidy)."""
    unsaved = (connect or {}).get("tidy_unsaved") or {}
    n = int(unsaved.get("cards") or 0)
    if n <= 0 or not unsaved.get("id"):
        return None
    key = f"{TIDIED}:unsaved:{unsaved['id']}:{unsaved.get('at') or ''}"
    if key in answered:
        return None
    title = STRINGS["tidy_unsaved_title_one"] if n == 1 else STRINGS["tidy_unsaved_title"].format(n=n)
    return Entry(key=key, kind=TIDIED, title=title, lines=(), actions=("leave_tidy",), unseen=key not in seen,
                 say=STRINGS["tidy_unsaved_say"], data={"id": int(unsaved["id"]), "cards": n, "unsaved": True})
def toasted(entry):
    """FRICTION-SETTINGS C5 / UXC 1 / UXC 7 (PROVISIONAL): news of what ran by itself is said in a toast, never asked —
    an automatic Tidy (its Undo; Settings' *Put back…* keeps it after), a swap that needs no reason said (its Undo:
    the learner asked for it), Automatic's level move (*Level…*). A tidy whose backup didn't read back and a swap that
    fell back to a new card with its reason (`kind_why`) stay cards. -> "gone" (no card: answered once toasted) or None
    (a card as before). A swap's news no window showed stays its card (`_news`)."""
    data = entry.data or {}
    if (entry.kind == AUTO_MOVED or entry.kind == TIDIED and not data.get("unsaved")
            or entry.kind == SWAPPED and not data.get("why")):
        return "gone"
    return None


def _swap():
    from app.connect import swap
    return swap


def _swap_why(why):
    """FS-2: Connect's reason a swap the setting would make in place made a new card (the record's `kind_why`) -> the
    key of its words here; None for no reason, or one this version doesn't know."""
    s = _swap()
    return {s.HAND_EDITED: "swapped_why_hand", s.NOT_CONNECTS: "swapped_why_not_ours", s.NOT_FITS: "swapped_why_not_fits",
            s.NO_RENDER: "swapped_why_render", s.WORD_EDITED: "swapped_why_word", s.CARD_GONE: "swapped_why_gone",
            s.NO_SENTENCE_FIELD: "swapped_why_no_field", s.PUT_AWAY: "swapped_why_put_away"}.get(why)


def _with_told(made, keys):
    """`keys` (the seen file's) and the key of each swap of `made` [(key, its record)] told under another time: before
    AWAY-SAYS a note on a made swap (its older card put away) renewed the time its key holds. Only since it was asked for:
    a ledger begun anew counts its swaps from 1 again."""
    told = {}                                       # a swap's id -> the newest time it was told under
    for k in keys:
        kind, _, rest = k.partition(":")
        if kind == SWAPPED:
            i, _, at = rest.partition(":")
            told[i] = max(told.get(i, ""), at)
    return frozenset(keys).union(key for key, m in made if m.get("asked") and told.get(str(m["id"]), "") >= m["asked"])


def _swap_entries(connect, seen, answered=frozenset()):
    """Kantan-SL (PROVISIONAL): one card a swap made (Connect's record's `swaps.made`, the newest not undone) — *Undo*
    is `swap.act_undo` with `data["id"]`, *OK* holds for that swap — and ONE quiet card for every swap whose word has no
    other line yet (`swaps.waits`; its key names them, so a new one asks again)."""
    swaps = (connect or {}).get("swaps") or {}
    out = _swap_mend_entries(swaps, seen)             # SWAP-KEEP s4: a decision first
    made_left = [(f"{SWAPPED}:{m['id']}:{m.get('at') or ''}", m) for m in swaps.get("made") or ()]
    answered, seen = _with_told(made_left, answered), _with_told(made_left, seen)
    made_left = [(key, m) for key, m in made_left if key not in answered]
    if len(made_left) > 1:
        out.append(_swaps_made_entry(made_left, seen))
        made_left = []
    for key, made in made_left:
        word, why = made.get("word") or "", None      # (`why`: a new card's reason — the card stays: `toasted`)
        if made.get("kind") == _swap().IN_PLACE:       # FS-2: the same card, its own Undo (the old sentence back)
            title, actions = STRINGS["swapped_same_title"].format(word=word), ("undo_swap_same", "leave_swap_same")
            say = STRINGS["swapped_same_say_journey" if made.get("by") == _swap().BY_JOURNEY else "swapped_same_say"]
        elif made.get("by") == _swap().BY_BAD_CARD:     # FS-2 2: a deleted card's — nothing to flag or put back
            title, actions = STRINGS["swapped_title"].format(word=word), ("undo_swap_deleted", "leave_swap")
            say = STRINGS["swapped_say_deleted"]
        else:                                          # a new card; why, once, when the setting asked for the same
            title, actions = STRINGS["swapped_title"].format(word=word), ("undo_swap", "leave_swap")
            why = _swap_why(made.get("kind_why"))
            if made.get("by") == _swap().BY_ADD_NOW:    # *Add now* (CONNECT-KEYS): no old card taken; a ⇄ it became says why
                title = STRINGS["swapped_title_add_now"].format(word=word)                   # ADDNOW-TITLE
                say = STRINGS[why or "swapped_say_add_now"]
            elif why == "swapped_why_put_away":
                say = STRINGS[why]
            else:
                say = (STRINGS[why] + " " if why else "") + STRINGS[
                    "swapped_say_journey" if made.get("by") == _swap().BY_JOURNEY else "swapped_say"]
        out.append(Entry(key=key, kind=SWAPPED, title=title, lines=(), actions=actions, unseen=key not in seen,
                         say=say, data={"id": int(made["id"]), "word": made.get("word"), "why": why}))
    waits = [w for w in swaps.get("waits") or () if not w.get("failed")    # NEEDS-LATE: a failed ⇄'s own card says it,
             and _swap_wait_key(w) not in answered]                        # and that card put away puts its wait away
    if waits:
        # (one tried again on a press and answered no again: said again)
        key = _swap_wait_key(*waits)
        if key not in answered:
            title = (STRINGS["swap_waits_title"].format(word=waits[0].get("word") or "") if len(waits) == 1 else
                     STRINGS["swap_waits_title_many"].format(n=len(waits)))
            lines = tuple(NeedLine(key=f"{SWAP_WAITS}:{w['id']}", text=STRINGS["swap_waits_line"].format(
                word=w.get("word") or "", why=_swap_wait_why(w.get("why"))), item_id=None, label=w.get("word") or "",
                number=None, rel_path=None, actions=()) for w in waits)      # NEEDS-FIX: each word, its own reason
            how = {_swap_wait_how(w) for w in waits}
            some = STRINGS["swap_waits_say_some"]
            say = " ".join(some[k] for k in some if k in how) if len(how) > 1 else STRINGS[SWAP_WAITS_SAY[(*how,)[0]]]
            out.append(Entry(key=key, kind=SWAP_WAITS, title=title, lines=lines, actions=("leave_swap_wait",),
                             unseen=key not in seen, say=say,
                             data={"words": [w.get("word") for w in waits]}))
    return out


def _swaps_made_entry(made_left, seen):
    """RR-G2HMMV (2; Sonic 2026-12-17): two or more swaps made are ONE card — *Swapped N words' sentences*, a row each
    (「word」 · same card / new card / Add now) with its own Undo (`undo_swap_row`: the row's `number` is its swap),
    *Undo all* (each undone its own way, `swap.act_undo`) and *Keep all* (each row's own key answered:
    `answer_keys`, so none comes back as a card of its own). Its key names the swaps: one made later joins and
    counts again. `made_left`: [(the swap's own card key, its record)], newest first."""
    s = _swap()
    lines = []
    for key, made in made_left:
        how = ("same" if made.get("kind") == s.IN_PLACE else
               "add_now" if made.get("by") == s.BY_ADD_NOW else "new")
        word = made.get("word") or ""
        text = STRINGS["swapped_many_line"].format(word=word, how=STRINGS["swapped_how"][how])
        lines.append(NeedLine(key=key, text=text, item_id=None, label=word, number=int(made["id"]), rel_path=None,
                              actions=("undo_swap_row",)))
    key = f"{SWAPPED}:many:" + ",".join(k for k, _m in made_left)
    unseen = key not in seen and not all(k in seen for k, _m in made_left)    # a row gone (its Undo) is no news
    return Entry(key=key, kind=SWAPPED, title=STRINGS["swapped_many_title"].format(n=len(lines)), lines=tuple(lines),
                 actions=("undo_swap_all", "leave_swap_all"), unseen=unseen, say=STRINGS["swapped_many_say"],
                 data={"ids": [ln.number for ln in lines], "rows": [ln.key for ln in lines]})


def _swap_mend_entries(swaps, seen):
    """SWAP-KEEP s4 (PROVISIONAL; Sonic 2026-12-17): ONE card while earlier swaps' pairs wait (`swaps.pairs`,
    `swap.pairs_of`) — *Suspend* (`swap.act_mend` with `data["ids"]`: each older card suspended, the toast's *Undo all*)
    and its ✕ (`swap.act_mend_answer`: never asked again; its Undo asks again). Its line behind the ?. Answered, it
    never comes back (the ledger's record, not the seen file)."""
    pairs = list(swaps.get("pairs") or ())
    if not pairs:
        return []
    key = f"{SWAP_MEND}:" + ",".join(str(p["id"]) for p in pairs)
    title = (STRINGS["swap_mend_title"].format(word=pairs[0].get("word") or "") if len(pairs) == 1 else
             STRINGS["swap_mend_title_many"].format(n=len(pairs)))
    lines = () if len(pairs) == 1 else tuple(NeedLine(
        key=f"{SWAP_MEND}:{p['id']}", text=STRINGS["swap_mend_line"].format(word=p.get("word") or ""), item_id=None,
        label=p.get("word") or "", number=None, rel_path=None, actions=()) for p in pairs)
    return [Entry(key=key, kind=SWAP_MEND, title=title, lines=lines, actions=("swap_mend", "swap_mend_drop"),
                  unseen=key not in seen, say=STRINGS["swap_mend_say"],
                  data={"ids": [int(p["id"]) for p in pairs], "words": [p.get("word") for p in pairs]})]


# what makes a waiting swap's card after all: nothing by itself, the learner's own sentence, or a new one
SWAP_WAITS_SAY = {"never": "swap_waits_say_never", "line": "swap_waits_say_line", "other": "swap_waits_say"}


def _swap_wait_key(*waits):
    return f"{SWAP_WAITS}:" + ",".join(f"{w['id']}@{w['no_at']}" if w.get("no_at") else str(w["id"]) for w in waits)


def _swap_wait_how(wait):
    return "never" if wait.get("why") == "no_definition" else "line" if wait.get("picked") else "other"


def _failed_swap(title, wait):
    """NEEDS-LATE (one failed ⇄ is one card; PROVISIONAL): what a failed ⇄'s card says while its word waits (`wait`, the
    record's `swaps.waits` entry with this need's id) -> (its title, its lines, its say): the failure's own title without
    what is no longer so (*Another line is looked for next* once none was found; *tried again later* for a word with no
    entry), the wait's reason unless the title says it (it was tried, no card came), and what makes the card after all."""
    from app.connect import runner
    why, how = wait.get("why"), _swap_wait_how(wait)
    for after in ("other", "same") if how == "never" else ("other",):
        title = title.removesuffix(" " + runner.SWAP_NEXT[after])
    line = () if _swap().failed_alone(why) else (NeedLine(
        key=f"{SWAP_WAITS}:{wait['id']}", text=STRINGS["swap_waits_line"].format(
            word=wait.get("word") or "", why=_swap_wait_why(why)), item_id=None, label=wait.get("word") or "", number=None,
        rel_path=None, actions=()),)
    return title, line, STRINGS[SWAP_WAITS_SAY[how]]


def _swap_wait_why(why):
    """A waiting swap's reason in the card's words (NEEDS-FIX), or in Connect's own (ASK-WHY: `swap.line_said`); one kept
    before reasons were (NO_LINE) or unknown: the plain one — never a reason it may not be."""
    return STRINGS["swap_why"].get(why) or _swap().line_said(why) or STRINGS["swap_why_other"]


def badge(entries_):
    """The tab's number: the unseen entries (P1.2-1: a seen one stays listed and stops counting)."""
    return sum(1 for e in entries_ if e.unseen)


def answer_keys(thing):
    """What *Keep its words* / *Keep all their words* / *Leave them* records for an Entry or a NeedLine -> [key]."""
    if isinstance(thing, NeedLine):
        return [item_key(thing.item_id)]
    if thing.kind in (GONE, BULK, FILES_FOLDER, LIBRARY_GONE):
        return [item_key(i) for i in (thing.data or {}).get("item_ids") or ()]
    if thing.kind == BACKLOG_SHOWS:
        return list((thing.data or {}).get("left") or ()) or [thing.key]       # one per show it held
    if thing.kind == DELETED:
        return [deleted_line_key(n) for n in (thing.data or {}).get("notes") or ()]    # each card: never asked again
    if thing.kind == SWAPPED and (thing.data or {}).get("rows"):
        return list(thing.data["rows"])                 # RR-G2HMMV (2): *Keep all*, each swap's own key
    return [thing.key]


# --- seen and answered (the local data folder; never settings.json) ------------------------------------------------- #
_lock = threading.Lock()         # the one writer, and every read in this process (alpha 4 E: a read holding the file
#                                  open made the write's replace fail on Windows — PermissionError, the answer lost)
_FIELDS = ("seen", "answered", "offered", "stopped")   # `offered`: the lines a step asked for (D1's), until answered;
#                                                        `stopped`: *Stop asking* (alpha 4 D2), until its trouble goes
REPLACE_WAITS = (0.01, 0.03, 0.1, 0.25)   # s: another program (a virus scan, a sync, a child process) reading the file
#                                            as it is replaced — waited out, then the write fails as before


def seen_path(language):
    return os.path.join(path_utils.get_local_data_path(), f"needs_seen_{language}.json")


def _read(language):
    """The seen file's lists (and *Not now*'s days), read under `_lock`: never while it is being replaced (alpha 4 E)."""
    with _lock:
        return _load(language)


_kept = {}        # {the seen file: (its stamp, its lists)}: one gather asks for them six times, the file is read once


def _load(language, strict=False):
    """`_read_file`, only when the file moved since it was last read here (its time, size and id: a write is always a
    new file). The lists are the caller's own: a write-back changes them."""
    path = seen_path(language)
    try:
        st = os.stat(path)
        stamp = (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        stamp = None                                # (not there, or not to be looked at: the read says which)
    kept = _kept.get(path)
    if stamp is None or kept is None or kept[0] != stamp:
        data, whole = _read_file(path, strict)
        if not whole or stamp is None:
            _kept.pop(path, None)
            return data
        kept = _kept[path] = (stamp, data)
    return {k: list(v) if isinstance(v, list) else dict(v) if isinstance(v, dict) else v for k, v in kept[1].items()}


def _read_file(path, strict):
    """(Under `_lock`.) The seen file's lists, and `later` ({key: the day it was put off}). `strict` (a write-back's
    read, W3.2 H W5): only a file that isn't there reads as empty — one that can't be read, isn't JSON or is another
    version raises, so a write never goes over earlier answers (a held file, a newer Surasura's). -> (the lists,
    whether they are the file's: False for the empty ones)."""
    empty = dict({k: [] for k in _FIELDS}, later={}, library=None)
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return empty, False
    except (OSError, ValueError):
        if strict:
            raise
        return empty, False
    if not isinstance(data, dict) or data.get("version") != SEEN_VERSION:
        if strict:
            raise ValueError(f"the seen file isn't version {SEEN_VERSION}: left as it is")
        return empty, False
    later = data.get("later")
    out = {k: [x for x in data.get(k) or () if isinstance(x, str)] for k in _FIELDS}
    out["later"] = {k: v for k, v in later.items() if isinstance(k, str) and isinstance(v, str)} \
        if isinstance(later, dict) else {}
    library = data.get("library")
    out["library"] = library if isinstance(library, str) and library else None    # IK-10: whose answers they are
    return out, True


def _write(language, data):
    """(Under `_lock`: the one writer.) The whole file, atomically — a temporary file, then one replace."""
    path = seen_path(language)
    tmp = path + ".tmp"
    data = {k: v for k, v in data.items() if k in ("seen", "answered") or v}   # none offered, stopped or put off:
    with open(tmp, "w", encoding="utf-8") as f:                                 # the file as it always was
        json.dump({"version": SEEN_VERSION, **data}, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    for wait in REPLACE_WAITS + (None,):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if wait is None:
                raise
            time.sleep(wait)


def _add(language, field, keys):
    keys = [k for k in dict.fromkeys(keys or ()) if isinstance(k, str)]
    if not keys:
        return 0
    with _lock:
        data = _load(language, strict=True)
        have = data[field]
        new = [k for k in keys if k not in set(have)]
        if not new:
            return 0                                # nothing new: nothing written (S19)
        data[field] = have + new                    # never capped: a key goes only with its trouble (`prune`)
        _write(language, data)
    return len(new)


def read_seen(language):
    """The store's entries' keys the user has seen -> frozenset."""
    return frozenset(_read(language)["seen"])


def mark_seen(language, keys):
    """The page was shown: `keys` stop counting (still listed) -> how many were new. A worker's call (a file write)."""
    return _add(language, "seen", keys)


def read_answered(language):
    """The answers kept here (*Keep its words*: `item:<id>`; *Leave them* and an offline root's *Keep*: the entry's key)."""
    return frozenset(_read(language)["answered"])


def answer(language, keys):
    """Record *Keep its words* / *Leave them* (`answer_keys`): those leave the page; nothing in the store changes."""
    return _add(language, "answered", keys)


def unanswer(language, keys):
    """Kantan-B2: an answer taken back (D1's *Make cards* recorded before its log, which then failed: the line asks
    again) -> how many went. Nothing there → nothing written (S19)."""
    keys = set(k for k in keys or () if isinstance(k, str))
    with _lock:
        data = _load(language, strict=True)
        kept = [k for k in data["answered"] if k not in keys]
        if len(kept) == len(data["answered"]):
            return 0
        gone, data["answered"] = len(data["answered"]) - len(kept), kept
        _write(language, data)
    return gone


def first_cards_waiting(language, tries=4, wait=0.05):
    """Kantan-B2 (Connect's first-run hold, `inbox.first_run_waits`; often another process): D1's line offered and
    not answered. Read strictly — a file being replaced by the window's write (Windows refuses the open a moment) is
    read again, `tries` times; still unreadable, the OSError goes up (Connect looks again later, never reading it as
    no line). No file: no line. Not JSON or another version: as before the hold (no line) -> bool."""
    for n in range(tries):
        try:
            with _lock:
                data = _load(language, strict=True)
            break
        except OSError:
            if n == tries - 1:
                raise
            time.sleep(wait)
        except ValueError:
            return False
    return FIRST_CARDS in data["offered"] and FIRST_CARDS not in data["answered"]


def read_offers(language):
    """The lines a step offered (`offer`) -> frozenset of their keys."""
    return frozenset(_read(language)["offered"])


def offer(language, key=FIRST_CARDS):
    """(A worker: a file write.) A step's one line offered (D1: setup's first scan took something in): listed until it
    is answered, then never again (never pruned) -> 1 when it was new."""
    return _add(language, "offered", [key])


def prune(language, view, offline_roots=None, connect=None, asks=None, lines=None, gone_folders=None):
    """(S3, N10; a worker's call, after the reads `entries` is given.) The keys whose trouble is gone leave the seen
    file — never by age or by count. Judged only by what the caller read (a key of a kind it didn't read stays): a
    file's answer (`item:`) while Current holds it missing, a show's card while it is listed; with `offline_roots`, an
    offline root's while it is still offline — back, its *Keep their words* goes, so offline again later it is asked
    again; with `connect`, the video cards' and the gaps'; with `asks`, the rename asks'. A view that isn't the
    store's prunes none of those. With `lines` (round 8 row 54: the standing lines still standing,
    `standing.not_back`), a hidden offline line's (`line:`) while its folder is still away; with `gone_folders` (T6:
    the looks' gone rows, as the window holds them), a gone folder's card while it is still gone — back, it counts
    again the next time it goes. Nothing gone → nothing written. -> how many keys went."""
    store = view is not None and view.mode == "store"
    if not store and lines is None:
        return 0
    judged = ({"item", "gone", "files", "library"} | ({"offline"} if offline_roots is not None else set()) |
              ({"video", "gap", KNOWN_OFFER, GREEN_OFFER, SPOILER_OFFER, "anki"} if connect is not None else set()) |
              ({"ask"} if asks is not None else set()) |
              ({"folder"} if gone_folders is not None else set()) |
              (set() if getattr(view, "cached", False) else {f"{NO_SUBS}-item"})) if store else set()
    if lines is not None:
        judged.add("line")
    roots = [r if isinstance(r, Root) else Root(*r) for r in offline_roots or ()]
    with _lock:
        data = _load(language, strict=True)
        present = set(lines or ())
        if store:
            present |= {item_key(e.id) for r in view.rows for e in r.episodes if e.missing}
            present |= {subs_key(e.id) for r in tuple(view.rows) + _beside_rows(view)
                        for e in getattr(r, "episodes", None) or () if getattr(e, "waiting", False)}
            present |= {e.key for e in entries(view, connect=connect, offline_roots=roots, asks=asks or (),
                                              answered=frozenset(data["answered"]), settled=True)}   # K1's card too
            present |= {_offline_entry(r, {}, frozenset()).key for r in roots}          # answered ones too
            present |= {f"gap:{g.get('id')}" for g in (connect or {}).get("gaps") or ()}
            present |= {folder_key(r["path"]) for r in gone_folders or () if r.get("path")}
        kept = {f: [k for k in data[f] if k.split(":", 1)[0] not in judged or k in present]
                for f in ("seen", "answered", "stopped")}
        gone = sum(len(data[f]) - len(kept[f]) for f in kept)
        today = _today()                                         # *Not now*: back the next day, or with its trouble
        kept["later"] = {k: d for k, d in data["later"].items()
                         if d >= today and (k.split(":", 1)[0] not in judged or k in present)}
        gone += len(data["later"]) - len(kept["later"])
        kept["offered"] = data["offered"]
        kept["library"] = data["library"]
        if gone:
            _write(language, kept)
    return gone


# --- alpha 4 D2: *Not now* (hidden until tomorrow) and *Stop asking* (never again, with Undo) --------------------- #
def _today():
    return time.strftime("%Y-%m-%d")


def read_hidden(language):
    """The cards left off the page: *Stop asking*'s, and *Not now*'s put off today -> frozenset of keys."""
    data, today = _read(language), _today()
    return frozenset(data["stopped"]) | {k for k, d in data["later"].items() if d >= today}


def put_off(language, keys):
    """*Not now*: `keys` hidden for the rest of today (local time) -> how many were new."""
    keys = [k for k in dict.fromkeys(keys or ()) if isinstance(k, str)]
    if not keys:
        return 0
    today = _today()
    with _lock:
        data = _load(language, strict=True)
        new = [k for k in keys if data["later"].get(k) != today]
        if not new:
            return 0                                # nothing new: nothing written (S19)
        data["later"] = dict({k: d for k, d in data["later"].items() if d >= today}, **dict.fromkeys(new, today))
        _write(language, data)
    return len(new)


def stop_asking(language, keys):
    """*Stop asking*: `keys` never asked again (the item and its words kept; a key goes with its trouble, `prune`)
    -> how many were new."""
    return _add(language, "stopped", keys)


def ask_again(language, keys):
    """The Undo of *Not now* / *Stop asking*: `keys` asked again -> how many were hidden."""
    keys = {k for k in keys or () if isinstance(k, str)}
    if not keys:
        return 0
    with _lock:
        data = _load(language, strict=True)
        n = sum(1 for k in data["stopped"] if k in keys) + sum(1 for k in data["later"] if k in keys)
        if not n:
            return 0
        data["stopped"] = [k for k in data["stopped"] if k not in keys]
        data["later"] = {k: d for k, d in data["later"].items() if k not in keys}
        _write(language, data)
    return n


def keep_to_library(language, library):
    """(IK-10; a worker's call, before the gather's reads.) The seen file's answers are one library's — `library`, its
    store id (`LibraryReader.store_id`). A file naming none takes it as its own, every answer kept (an older file, the
    first gather). One naming another library (a reinstall, *Start fresh*: a new store id, its item ids from 1 again)
    lets go of that library's *Stop asking* and *Not now* and of every answer keyed by a file's id (`item:`, `subs_key`:
    it names another file now); a line's or a step's answer stays. `library` None (not read yet): nothing judged. Nothing
    moved, nothing written (S19). -> how many answers went."""
    if not library:
        return 0
    with _lock:
        data = _load(language, strict=True)
        have = data["library"]
        if have == library:
            return 0
        if have is None and not any(data[f] for f in _FIELDS) and not data["later"]:
            return 0                                # nothing answered yet: nothing to tie to it
        gone = 0
        if have is not None:
            gone = len(data["stopped"]) + len(data["later"])
            data["stopped"], data["later"] = [], {}
            for f in ("seen", "answered"):
                kept = [k for k in data[f] if not k.startswith(("item:", f"{NO_SUBS}-item:"))]
                gone += len(data[f]) - len(kept)
                data[f] = kept
        data["library"] = library
        _write(language, data)
    return gone


def mark_all_seen(language, entries_, connect_path=None):
    """Every unseen entry shown, marked seen where it lives: the store's here, Connect's through `status.mark_seen`
    (failures are the status service's own: `StatusService.mark_seen`). A worker's call -> (here, Connect's)."""
    mine = [k for e in entries_ if e.unseen and e.kind not in (FAILURE,) and not (e.data or {}).get("connect")
            for k in own_keys(e)]                                                  # (2): each row, each video
    theirs = [i for e in entries_ if e.unseen and (e.data or {}).get("connect")
              for i in (e.data.get("need_ids") or (e.data["need_id"],))]      # SWAP-ASK: a folded card's every need
    n_connect = 0
    if theirs:
        try:
            from app.connect import status
            n_connect = status.mark_seen(theirs, path=connect_path)
        except Exception:
            n_connect = 0                           # Connect's ledger busy or gone: they count until the next look
    return mark_seen(language, mine), n_connect


# --- what the entries are read from (each on a worker, never the window's thread) ------------------------------------ #
def read_connect(language, path=None):
    """Connect's record for `language` (`status.read`, read-only) with its gaps (`ledger.gaps`' rows, read-only: the
    window never makes or writes the ledger here) -> dict, or None when it can't be read."""
    try:
        from app.connect import ledger, status
        rec = status.language_record(status.read([language], path=path), language)
        rec["gaps"] = _gaps(language, path or ledger.path())
        rec["known_offer"] = known_offer(language)
        rec["green_offer"] = green_offer(language)
        rec["spoiler_offer"] = spoiler_offer(language)
        waits = _anki_waits(rec)
        if _anki_closed() in waits:                     # A3W-6's *Open Anki*: Anki looked for only then
            rec["anki_openable"] = _anki_openable()
            rec["anki_look"] = _anki_look()                 # Mado-N: open without AnkiConnect? (the steps)
        return rec
    except Exception:
        return None


_SESSION = f"{os.getpid()}-{int(time.time())}"     # the Anki line's seen key holds this window's run (A-4)


def _anki_closed():
    """Connect's *Anki isn't open* reason (`runner.ANKI_CLOSED`)."""
    from app.connect.runner import ANKI_CLOSED
    return ANKI_CLOSED


def _anki_look():
    """Mado-N: AnkiConnect asked once and, unanswered, the process list (`ankiconnect_addon.look`), at the address every
    Anki caller reads -> the look, or None: under `SURASURA_NO_ANKI_SYNC` (the suites: never a live Anki) or when it
    failed. A worker's look."""
    if os.environ.get("SURASURA_NO_ANKI_SYNC"):
        return None
    try:
        from app import anki_connect, settings_manager
        return ankiconnect_addon.look(anki_connect.address(settings_manager.load_settings()))
    except Exception:
        return None


def _anki_openable():
    """Can Surasura start Anki here (`open_anki.find`: where its installers put it)? A worker's look (disk, registry)."""
    try:
        from app.connect import open_anki
        return open_anki.find() is not None
    except Exception:
        return False


def known_offer(language):
    """Known from Anki's one-time question still to answer (#43) -> {"cards": n, "terms": [...], "id": its cards'
    digest}, or None (none, an
    answered one, an empty one, a record that can't be read). Read-only: the record is `known_signal`'s."""
    try:
        from app.connect import known_signal
        state = known_signal.load(language)
    except Exception:
        return None
    offer = state.get("offer") or {}
    cards = offer.get("cards") or ()
    if offer.get("state") != "pending" or not cards:
        return None
    ids = sorted(str(c.get("card")) for c in cards if isinstance(c, dict))
    return {"cards": len(cards), "terms": list(state.get("terms") or ()), "id": _digest(ids)}


def green_offer(language):
    """SWAP-GREEN b: the review loop's one-time question still to answer -> {"cards": n, "flag": its flag, "id": its
    cards' digest}, or None. Read-only: the record is `review_loop`'s."""
    try:
        from app.connect import review_loop
        got = review_loop.offer(language)
    except Exception:
        return None
    if not got:
        return None
    return {"cards": got["cards"], "flag": got.get("flag"), "id": _digest(got["ids"])}


def spoiler_offer(language):
    """SPOILER-SAFE D2: the switch-on offer still to answer (`connect/spoiler_offer.offer`, read-only) or None."""
    try:
        from app.connect import spoiler_offer as offered
        return offered.offer(language)
    except Exception:
        return None


def _gaps(language, path):
    import pathlib
    import sqlite3
    from app.connect.ledger import HELD_BACK, held_back_of
    if not os.path.exists(path):
        return []
    conn = sqlite3.connect(pathlib.Path(path).as_uri() + "?mode=ro", uri=True, timeout=2.0)
    try:
        if conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'gaps'").fetchone() is None:
            return []
        cur = conn.execute("SELECT id, since, until, items, noticed FROM gaps WHERE language = ? ORDER BY id",
                           (language,))
        rows, out = cur.fetchall(), []
        held = conn.execute("SELECT value FROM meta WHERE key = ?", (HELD_BACK + language,)).fetchone()
        for gid, since, until, items, noticed in rows:
            try:
                items = json.loads(items)
            except (TypeError, ValueError):
                items = []
            pressed = held is not None and held[0] == str(gid)
            if pressed:                         # (those mined, or asked for, since: no longer named)
                items = held_back_of(conn, language, items)
            out.append({"id": gid, "since": since, "until": until, "items": items, "noticed": noticed, "pressed": pressed})
        return out
    finally:
        conn.close()


def asks_of(store):
    """9a's questions with their candidates' paths and titles (the reader's store handle, on its worker) -> [{rel,
    candidates: [{id, rel_path, title}]}]; a candidate no longer in the library is left out. Then H-8's (Hon): each
    audiobook asking about a book (`Store.audiobook_asks`), `kind` AUDIOBOOK_ASK."""
    out = []
    for ask in store.rename_asks():
        cands = []
        for c in ask.get("candidates") or ():
            item = store.item(c)
            if item is not None:
                cands.append({"id": c, "rel_path": item.get("rel_path"), "title": item.get("title")})
        out.append({"rel": ask.get("rel"), "candidates": cands})
    rows = store._audiobook_rows() if hasattr(store, "_audiobook_rows") else None      # read once for the four below
    if hasattr(store, "audiobook_asks"):
        out += [dict(a, kind=AUDIOBOOK_ASK) for a in store.audiobook_asks(rows)]
    if hasattr(store, "audiobook_finds"):                # a5-2: after a *No*, find its book
        out += [dict(a, kind=AUDIOBOOK_FIND) for a in store.audiobook_finds(rows)]
    if hasattr(store, "transcript_mismatches"):          # a6 (H-13): a transcript its book doesn't hold
        out += [dict(a, kind=AUDIOBOOK_TRANSCRIPT) for a in store.transcript_mismatches(rows)]
    if hasattr(store, "audiobook_mismatches"):           # Stage B: nothing lined up with its book — together?
        out += [dict(a, kind=AUDIOBOOK_LINEUP) for a in store.audiobook_mismatches(rows)]
    return out


def _audiobook_files(ask):
    """An audiobook card's files and length: `8 files (01.mp3 … 08.mp3) · 1 h 25 min`."""
    from app.audiobooks import length_text
    names = [os.path.basename(str(f)) for f in ask.get("files") or ()]
    files = STRINGS["abook_files_one"] if len(names) == 1 else STRINGS["abook_files"].format(n=len(names))
    if len(names) > 1:
        files += f" ({STRINGS['abook_files_more'].format(first=names[0], last=names[-1])})"
    elif names:
        files += f" ({names[0]})"
    length = length_text(ask.get("seconds"))
    return f"{files} · {length}" if length else files


def _audiobook_find_entry(ask, seen):
    """a5-2's card, after a *No* left an audiobook alone: *Which book does the audiobook 「…」 read?* — *Find its
    book…* (`find_book`: the library's books, likeliest first, then an EPUB on the computer; the pick pairs as a *Yes*
    does, with Undo) · *It has no book* (`no_book`: alone, never asked again). Keyed by its item. Kantan-B3: one alone
    nobody answered about (`said_no` None) — *「…」 is an audiobook. Which book is it?*, the same two answers."""
    if ask.get("item_id") is None:
        return None
    key = f"find:{_digest(['audiobook-find', str(ask['item_id'])])}"
    files = _audiobook_files(ask)
    alone = ask.get("said_no") is None
    say = STRINGS["abook_alone_say"].format(files=files) if alone else \
        STRINGS["abook_find_say"].format(files=files, book=ask["said_no"]) if ask.get("said_no") else \
        STRINGS["abook_find_say_none"].format(files=files)
    title = STRINGS["abook_alone_title" if alone else "abook_find_title"].format(audio=ask.get("title") or "?")
    return Entry(key=key, kind=AUDIOBOOK_FIND, title=title, lines=(),
                 actions=("find_book", "no_book"), unseen=key not in seen, say=say,
                 data={"item_id": ask["item_id"], "title": ask.get("title") or ""})


def _transcript_entry(ask, seen):
    """a6's line (H-13): *The transcript beside 「…」 doesn't match 「…」* — how much of it the book holds, and that it
    isn't used (the book's words count). Nothing to answer: its ⋯ (*Not now*, *Stop asking*) takes it away. Keyed by
    the transcript's bytes and the book's (another of either is a new line)."""
    if ask.get("item_id") is None or not ask.get("key"):
        return None
    key = f"transcript:{_digest(['audiobook-transcript', str(ask['key'])])}"
    share = ask.get("share")
    say = STRINGS["abook_transcript_say"].format(share=f"{share:.0%}") if isinstance(share, (int, float)) and share \
        else STRINGS["abook_transcript_say_none"]
    return Entry(key=key, kind=AUDIOBOOK_TRANSCRIPT,
                 title=STRINGS["abook_transcript_title"].format(audio=ask.get("title") or "?",
                                                                book=ask.get("book") or "?"),
                 lines=(), actions=(), unseen=key not in seen, say=say,
                 data={"item_id": ask["item_id"], "transcript": ask.get("transcript") or ""})


def _lineup_entry(ask, seen):
    """Michi-AB Stage B's one question a pair: *This audiobook doesn't match 「…」* — *Keep them together*
    (`keep_together`: an answer kept, the book's cards without sentence audio, never lined up again) · *Separate them*
    (`separate_them`: its own title again, one Undo). Keyed by the pair (its answer key)."""
    if not ask.get("key") or ask.get("item_id") is None:
        return None
    key = f"lineup:{_digest(['audiobook-lineup', str(ask['key'])])}"
    return Entry(key=key, kind=AUDIOBOOK_LINEUP,
                 title=STRINGS["abook_lineup_title"].format(book=ask.get("book") or "?"), lines=(),
                 actions=("keep_together", "separate_them"), unseen=key not in seen,
                 say=STRINGS["abook_lineup_say"].format(files=_audiobook_files(ask)),
                 data={"item_id": ask["item_id"], "key": ask["key"], "title": ask.get("title") or ""})


def _audiobook_entry(ask, seen):
    """H-8's card: *Is this audiobook 「…」 the book 「…」?* — its files (the first and last, how many) and length;
    *Yes, the same book* (`same_book`) · *No* (`not_book`), both the store's `answer_audiobook` (kept, never asked
    again). Keyed by the pair's answer key: a new edition of either is a new question."""
    if not ask.get("key") or ask.get("item_id") is None:
        return None
    names = [os.path.basename(str(f)) for f in ask.get("files") or ()]
    key = f"ask:{_digest(['audiobook', str(ask['key'])])}"
    return Entry(key=key, kind=AUDIOBOOK_ASK,
                 title=STRINGS["abook_title"].format(audio=ask.get("title") or (names[0] if names else "?"),
                                                     book=(ask.get("book") or {}).get("title") or "?"),
                 lines=(), actions=("same_book", "not_book"), unseen=key not in seen,
                 say=STRINGS["abook_say"].format(files=_audiobook_files(ask)),
                 data={"item_id": ask["item_id"], "key": ask["key"]})


def _label(path):
    target = path
    try:
        target = os.readlink(path)
    except (OSError, ValueError, NotImplementedError):
        pass
    target = str(target)
    for prefix in ("\\\\?\\UNC\\", "\\??\\UNC\\"):
        if target.startswith(prefix):
            target = "\\\\" + target[len(prefix):]
    for prefix in ("\\\\?\\", "\\??\\"):
        if target.startswith(prefix):
            target = target[len(prefix):]
    drive = os.path.splitdrive(target)[0]
    if re.fullmatch(r"[A-Za-z]:", drive or ""):
        return STRINGS["drive"].format(d=drive.upper())
    return STRINGS["folder"].format(p=drive or target)


def find_offline(language, rel_paths, data_dir=None):
    """The roots that aren't there (a worker: one stat per folder looked at) -> [Root]: the library folder itself, or a
    folder in it that is a link (a junction, a symlink) to a drive or share that isn't connected. A folder that is
    simply gone (moved, deleted) is no offline root: its files are a show's *gone* files."""
    data_dir = data_dir or path_utils.get_data_path(language)
    if not os.path.isdir(data_dir):
        return [Root(path=data_dir, rel="", label=_label(data_dir))]
    found, looked = {}, {}
    for rel in rel_paths or ():
        parts = [p for p in _norm(rel).split("/")[:-1] if p]
        for i in range(1, len(parts) + 1):
            sub = "/".join(parts[:i]).casefold()
            if sub not in looked:
                path = os.path.join(data_dir, *parts[:i])
                there = os.path.exists(path)
                looked[sub] = "there" if there else "link" if os.path.lexists(path) else "gone"
                if looked[sub] == "link":
                    found[sub] = Root(path=path, rel="/".join(parts[:i]), label=_label(path))
            if looked[sub] != "there":
                break
    return list(found.values())


# --- Find videos (a worker; never writes) ------------------------------------------------------------------------- #
class _Lister:
    """One look's folder listings (each folder listed once a call, `find_all`'s shows sharing them): the videos in a
    folder, by name — nothing opened."""

    def __init__(self):
        self._got = {}

    def videos(self, folder, deep, skip=False):
        """`skip`: a library folder's (a source's) own walk — the subfolders its look skips are never listed
        (`library_store.skip_dir`: dot folders, the recycle bins, a folder link), as Connect's index walks it."""
        key = (os.path.normcase(os.path.abspath(folder)), deep, skip)
        if key not in self._got:
            self._got[key] = self._list(folder, deep, skip) if skip else self._list(folder, deep)
        return self._got[key]

    @staticmethod
    def _list(folder, deep, skip=False):
        from app.connect import runner, videos
        from app.library_store import skip_dir
        out, todo = [], [(folder, 0)]
        while todo:
            where, depth = todo.pop()
            try:
                with os.scandir(where) as found:
                    for entry in found:
                        try:
                            if entry.is_dir(follow_symlinks=False):
                                if deep and depth < videos.DEPTH and not (skip and skip_dir(entry.name, entry)):
                                    todo.append((entry.path, depth + 1))
                            elif runner.video_file(entry.name, entry.stat(follow_symlinks=False).st_size):
                                # Connect's one rule for a video file: never a Mac `._` copy or a small `.ts`
                                out.append(entry.path)
                        except OSError:
                            continue
            except OSError:
                continue                            # offline, gone, not readable: nothing from it
        return sorted(out)


def _fold(text):
    return re.sub(r"[\W_]+", "", (text or "").casefold())


def _season_episode_label(place):
    """`episode_names.season_episode`'s (season, episodes, …) as a name writes it: `S04E14`, `S01E05-E06`."""
    season, episodes = place[0], place[1]
    label = f"S{season:02d}E{episodes[0]:02d}"
    return label + (f"-E{episodes[-1]:02d}" if len(episodes) > 1 else "")


_SUBS_FOLDER = re.compile(r"subs?|subtitles?|字幕", re.I)


def _show_name(rel_path):
    """The show's own name for the look: the nearest folder of `rel_path` that names something — never a tier, a
    season or the specials (`episode_names.season_folder`), nor a subtitles folder — folded; '' when none does."""
    from app import episode_names
    for part in reversed([p for p in _norm(rel_path).split("/")[:-1] if p]):
        if (part in library_store.TIER_OF_FOLDER or episode_names.season_folder(part) is not None
                or _SUBS_FOLDER.fullmatch(part.strip())):
            continue
        return _fold(part)
    return ""


def _telling(name):
    """Is a folded name long enough to tell one show from another (`K`, `JP` never)?"""
    return len(name) >= 3 or (len(name) == 2 and not name.isascii())


def find_videos(language, need, settings, data_dir=None, _lister=None, _sources_=None):
    """A *no video* card's lines looked for (see the module's doc) -> [(label, path or None, why)], in its order.
    `_sources_`: the library's folders read once already (`find_all`)."""
    if need.kind != NO_VIDEO:
        raise ValueError("find_videos serves the no-video card only: a gone file is relinked, never given a video")
    from app.connect import videos
    data_dir = data_dir or path_utils.get_data_path(language)
    lister = _lister or _Lister()
    sources = _sources(language, data_dir) if _sources_ is None else _sources_
    places = (sources, videos.configured(settings, language))     # the library's folders first, then the ones you add
    title = (need.data or {}).get("title")
    return [_find_one(line, data_dir, places, title, lister) for line in need.lines]


def find_all(language, entries_, settings, data_dir=None):
    """*Find all missing videos*: every *no video* card's lines, one listing per folder -> {entry key: results}."""
    lister = _Lister()
    sources = _sources(language, data_dir or path_utils.get_data_path(language))
    return {e.key: find_videos(language, e, settings, data_dir, lister, sources) for e in entries_
            if e.kind == NO_VIDEO}


def _sources(language, data_dir):
    """The library's own folders (the sources the store reads: the ones on) — [] with no store to read (JSON mode, not
    built, busy, damaged): the other places are still looked in."""
    try:
        store = library_store.open_store(language, data_dir, path_utils.get_user_files_path(language))
        if store is None:
            return []
        with store:
            return [s["path"] for s in store.sources(counts=False) if s.get("path")]
    except Exception:                               # busy, damaged: the look goes on without them
        return []


class _Wanted:
    """The video a *no video* line looks for: what its subtitle's name writes, and the season its show says."""

    def __init__(self, line, title):
        from app.episode_names import season_episode, season_of
        self.number = line.number
        self.want = want = season_episode(_norm(line.rel_path).rsplit("/", 1)[-1])
        self.season, self.sure = season_of(line.rel_path, title=title or "")    # VIDEO-SEASON: over its name's own
        self.shown = f"{line.number:02d}" if isinstance(line.number, int) else str(line.number)     # LM1a: 12.5
        if want is not None:                        # #809: a subtitle that writes `S04E14` is looked for as it
            self.shown = _season_episode_label(
                (self.season,) + want[1:] if self.sure and isinstance(self.season, int) else want)

    def judge(self, path):
        """(is it the line's episode, does its name alone say so, its season or None when not sure). #809: by the
        number (both names write `SxxEyy`: its episodes, part and special) in the line's season — VIDEO-SEASON: the one
        the show says for each (`episode_names.season_of`, Connect's own look's and ▶'s rule)."""
        from app.episode_names import season_episode, season_of
        name, want = os.path.basename(path), self.want
        its = season_episode(name)
        number = its[1:] == want[1:] if want and its else view_rows.episode_number(name) == self.number
        season, known = season_of(path)
        fits = number and self.sure and known and (None in (season, self.season) or season == self.season)
        named = number and (want is None or (its[0] if its else season) in (None, want[0], self.season))
        return fits, number if fits else named, season if known and isinstance(season, int) else None


def _of_its_season(wanted, paths):
    """Several videos of the line's number: those that say its very season, when any does (`Show S2 - 03` beside the
    first season's `Show - 03` in one folder); else all of them."""
    return [p for p in paths if wanted.judge(p)[2] == wanted.season] or paths if len(paths) > 1 else paths


def _another_season(path, season):
    """VIDEO-SEASON: a doubt's line — the video, and its season asked (`Season 1?`): never said *found*."""
    return STRINGS["why_season" if season is not None else "why_season_unsure"].format(name=os.path.basename(path),
                                                                                       s=season)


def find_in_folder(need, folder):
    """*Choose a folder…* on a *no video* card (a worker; nothing written): each line's video in `folder` and the folders
    in it, by its number -> [(label, path or None, why)] as `find_videos`. The learner chose the folder: one right in it
    is taken by its number whatever season its name says; deeper, another season's is a question, as *Find videos*'."""
    from app.connect import runner
    title, lister, out = (need.data or {}).get("title"), _Lister(), []
    top = os.path.normcase(os.path.abspath(folder))
    paths = lister.videos(folder, True)
    for line in need.lines:
        if line.number is None:
            out.append((line.label, None, STRINGS["why_no_number"]))
            continue
        wanted = _Wanted(line, title)
        judged = [(p, *wanted.judge(p)) for p in paths]
        hits = [p for p, fits, _n, _s in judged if fits] or [
            p for p, _f, named, _s in judged if named and os.path.normcase(os.path.dirname(os.path.abspath(p))) == top]
        here = _of_its_season(wanted, [p for p in hits if runner._on_disk(p)])
        if len(here) == 1:
            out.append((line.label, here[0], STRINGS["why_found"].format(name=os.path.basename(here[0]))))
            continue
        asked = next((_another_season(p, s) for p, fits, named, s in judged if named and not fits), None)
        out.append((line.label, None, STRINGS["why_many"].format(k=len(here), n=wanted.shown) if here else
                    STRINGS["why_cloud"].format(n=wanted.shown) if hits else
                    asked or STRINGS["why_none"].format(n=wanted.shown)))
    return out


def _find_one(line, data_dir, places, title, lister):
    from app.connect import runner
    from app.episode_names import _season
    if line.number is None:
        return line.label, None, STRINGS["why_no_number"]
    show = os.path.join(data_dir, *[p for p in _norm(line.rel_path).split("/")[:-1] if p])
    wanted = _Wanted(line, title)
    shown, doubtful = wanted.shown, []              # (the ones only their name's number says: shown last, as a question)

    def fits(path):
        its, named_so, season = wanted.judge(path)
        if named_so and not its:
            doubtful.append((path, season))
        return its

    def matching(paths):
        return [p for p in paths if fits(p)]

    names = [n for n in (_fold(title), _show_name(line.rel_path)) if _telling(n)]

    def named(path, top):
        return any(n and n in _fold(os.path.relpath(path, top)) for n in names)

    own = matching(lister.videos(show, False))
    seen_keys = {os.path.normcase(p) for p in own}
    cloud = any(not runner._on_disk(p) for p in own)
    tiers = []                                      # each place's matches, in its order (a video in two: its first)
    for at, folders in enumerate(places):
        others = []
        for folder in folders:
            for p in matching(lister.videos(folder, True, skip=at == 0)):
                k = os.path.normcase(p)
                if k in seen_keys:
                    continue
                if at == 0 and not named(p, os.path.dirname(os.path.abspath(folder))):
                    continue                        # the library's folders hold every show: only one named like
                seen_keys.add(k)                    # this one (a folder on its path, the source's own, or its name)
                others.append((p, folder))
        cloud = cloud or any(not runner._on_disk(p) for p, _f in others)
        tiers.append([(p, f) for p, f in others if runner._on_disk(p)])
    here = _of_its_season(wanted, [p for p in own if runner._on_disk(p)])
    if len(here) == 1:
        more = sum(len(there) for there in tiers)
        why = STRINGS["why_found_own"].format(name=os.path.basename(here[0]), k=more) if more else \
            STRINGS["why_found"].format(name=os.path.basename(here[0]))
        return line.label, here[0], why
    if len(here) > 1:
        return line.label, None, STRINGS["why_many"].format(k=len(here), n=shown)
    for there in tiers:                             # the first place holding any decides: never a later one's guess
        if len(there) == 1:
            return line.label, there[0][0], STRINGS["why_found"].format(name=os.path.basename(there[0][0]))
        if len(there) > 1:
            close = [p for p, f in there if named(os.path.dirname(p), f)]
            if len(close) == 1:
                return line.label, close[0], STRINGS["why_found_named"].format(name=os.path.basename(close[0]))
            its = _of_its_season(wanted, close or [p for p, _f in there])
            if len(its) == 1:
                return line.label, its[0], STRINGS["why_found"].format(name=os.path.basename(its[0]))
            return line.label, None, STRINGS["why_many"].format(k=len(there), n=shown)
    base = _fold(_season(title or "")[0])           # (`Overlord` of `Overlord Season 2`: a doubt is this show's)
    for path, season in doubtful:
        if runner._on_disk(path) and (_telling(base) and base in _fold(path) or any(n in _fold(path) for n in names)):
            return line.label, None, _another_season(path, season)
    if cloud:                                       # every match a cloud placeholder: never opened, never taken
        return line.label, None, STRINGS["why_cloud"].format(n=shown)
    return line.label, None, STRINGS["why_none"].format(n=shown)
