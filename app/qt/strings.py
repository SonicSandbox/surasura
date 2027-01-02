"""Every user string of the window (W2.1 on; the window's spec 05 §5.12, 01 §1.5: one table, so the app can be
translated later). Code under `app/qt/` names a string from here, never writes one inline. Log lines are not user
strings and stay with their code.
"""

# The window (G1.2-17: the subtitle lives in the title, not the header).
WINDOW_TITLE = "Surasura — The Immersion Architect"
WORDMARK = ("Sura", "sura")                   # the second half wears the iris
WORDMARK_NAME = "Surasura"
LANGUAGE_NAMES = {"ja": "日本語", "zh": "中文"}

# The tabs: name, tooltip (D17: every button and toggle has one).
TABS = {
    "current": ("Current", "What you're working through now, in the order you'll meet it"),
    "finished": ("Finished", "What you've finished: a record, and still a source of sentences"),
    "stats": ("Stats", "How far you've come: words, hours, cards and practice, for this language"),
    "needs": ("Needs you", "Something here waits for a look or a decision from you"),
    "settings": ("Settings", "Every setting, on one page"),
}
TABS_NAME = "Sections"

# Each page until its step builds it (W2.2 Current, W3.2 Finished and Needs you, W3.3 Settings).
PAGE_WAITING = "This page arrives in a later build of 3.0."

# --- W2.2: the first screens (Current, Finished, Needs you; the painted rows) ------------------------------------ #
CURRENT_HEADING = "Current"
CURRENT_HEADING_TIP = "What you're working through, in the order you'll watch and read it"
CURRENT_EMPTY = ("Nothing in Current yet", "What you'll watch and read next shows here, in order")
FINISHED_HEADING = "Finished"
FINISHED_HELP_NAME = "About Finished"
FINISHED_HELP_TIP = ("<b>A record of what you've worked through.</b> Your list is ordered by how often a word turns up "
                     "in what you're <i>going</i> to watch and read. You won't meet a finished show again, so its words "
                     "stop pushing your list around — but its sentences can still be your examples"
                     "<br>• Click: its help card")
FINISHED_EMPTY = ("Nothing finished yet", "What you finish is kept here: a record, and a source of sentences")
# --- W3.2 Q4: Finished's actions (app/qt/finished.py): Put back, ⋯, *What if I added it back?*, the importer -------- #
FIN_PUT_BACK = "Put back"
FIN_PUT_BACK_TIP = ("Put back: to the top of Current, its cards back in your order\n"
                    "• Click to put it back (Undo takes it back to Finished)")
FIN_MORE_TIP = "More\n• Click for options (Enter on the keyboard)."
FIN_MENU_NAME = "What you can do with {title}"
FIN_MENU = {
    "what-if": ("What if I added it back?", "How many new words it would bring at the top of Current — nothing moves"),
    "put-back": ("Put back", "To the top of Current, its cards back in your order"),
    "pin": ("Study its cards first", "Its cards come first in your Anki order"),
    "unpin": ("Done with its cards", "Its cards go back to their place in your order"),
    "cards": ("Its {n} cards in Anki", "What happens to its new cards"),
    "cards-none": ("Its cards in Anki", "What happens to its new cards"),
    # P4.1 L2 (TF fix 10, IK #6; W1.2: "unstudied cards suspended and tagged, never deleted"): what Anki sees
    "cards-out": ("Leave its cards out",                 # FRICTION-WINDOW L5 (54 b): the finish toast's words
                  "Its new cards leave your order: suspended in Anki and tagged, never deleted. Put back brings them "
                  "back"),
    "cards-in": ("Put them back in the order", "Its new cards come back into your order, unsuspended in Anki"),
    "mine": ("Mine", "Make its cards"),
    "mine-too": ("Mine it too", "Make cards for what isn't mined yet"),
    "folder": ("Open its folder", "Open the folder its files are in"),
}
FIN_REFUSED_TIP = "Your library can't be saved right now: {reason}"
FIN_PUT_BACK_DONE = "{title} is back at the top of Current"
FIN_PINNED = "{title}: its cards come first"
FIN_UNPINNED = "{title}: done with its cards"
FIN_CARDS_OUT = "{title}: its new cards are out of your order"
FIN_CARDS_IN = "{title}: its new cards are back in your order"
FIN_NO_FOLDER = "{title}'s folder isn't there any more"
# Choice 24 (Sonic, 2026-11-09: "yes"): *Open its folder* opened another folder, its own gone (`own_folder.read_how`)
FOLDER_GONE = {"up": "That folder is gone: opened the one above it",
               "copy": "That folder is gone: opened Surasura's copy of it"}
WHATIF_NAME = "What if you added {title} back"
WHATIF_HEADING = "WHAT IF I ADDED IT BACK?"
WHATIF_LINE = "At the top of Current it would bring {n} new words · {pct} known"
WHATIF_LINE_SENTENCES = "At the top of Current it would bring {n} new words · {pct} of its sentences known"   # PROVISIONAL
WHATIF_DASH = "—"
WHATIF_PCT = "{pct} %"
WHATIF_WORDS = "The first new words you'd meet: {words}"
WHATIF_NO_WORDS = "No new words in it: you know every word of it on your list"
WHATIF_NO_PLAN = "Generate once and it can count the new words too"
WHATIF_NO_PLAN_AUTO = "Once your list is ready, it counts the new words too"     # UXDEBT-WINDOW 6: D29 on (PROVISIONAL)
WHATIF_NONE = "Can't count it right now"
WHATIF_PUT_BACK_TIP = "Put back: top of Current, cards in your order."
WHATIF_JOURNEY = "Open your journey"
WHATIF_JOURNEY_TIP = "Open your journey: your list with its sentences, in its own window"
WHATIF_CLOSE_TIP = "Close: nothing moves (Esc)"
WHATIF_CLOSE_NAME = "Close"
FIN_IMPORT = "Add what you finished before…"
FIN_IMPORT_TIP = "Add what you finished before Surasura. Its sentences can be your examples."
FIN_IMPORT_FILES = ("Files…", "Choose subtitles, texts or books (EPUB) you finished")   # (HELP-1213: books too)
FIN_IMPORT_FOLDER = ("A folder…", "Choose a folder of what you finished: videos stay where they are, and their "
                                   "subtitles are found")   # (FINISHED-VIDEOS, PROVISIONAL words)
FIN_IMPORT_PICK = "Add what you finished before"
FIN_IMPORT_STOP = "Stop adding"
FIN_IMPORT_STOP_TIP = "Stop adding: what was copied goes to the trash."
FIN_IMPORTED = "Added {n} to Finished"
FIN_IMPORTED_ONE = "Added {name} to Finished"
FIN_IMPORT_NOTHING = "Nothing new to add: it's in Finished already"
FIN_IMPORT_STOPPED = "Stopped: nothing was added"
FIN_IMPORT_LATER = "Still saving what you finished before: it's added once the library can be saved"
FIN_IMPORT_FAILED = "Couldn't add it to Finished: {why}"
FIN_MINE_PART = "{title} · {ep}"                      # FRICTION-WINDOW L9: part of a row finished from a pick
FIN_IMPORT_IN_LIBRARY = "{name} is in your library already: finish it from its row, with the choice for its cards"
FIN_IMPORT_IN_LIBRARY_N = "{n} of these are in your library already: finish them from their rows"
# HELP-1213 (PROVISIONAL words): Files…' filter, and what the import couldn't take — by its name, never "nothing new"
FIN_IMPORT_FILTER = "Subtitles, texts and books ({patterns});;All files (*)"
FIN_IMPORT_CANT = "Can't add {name}: {why}"
# FINISHED-VIDEOS (PROVISIONAL words): a folder of videos is read where it is, into Finished; a video picked alone
FIN_IMPORTED_WAITING = "Added {n} to Finished · {w} wait for subtitles"
FIN_IMPORT_NONE_FOUND = "Nothing to add in {name}: no videos, subtitles or texts"
FIN_IMPORT_VIDEO_FILE = "Add videos by their folder: A folder…"
FIN_IMPORT_BUSY = "Still adding what you gave it before: drop {name} again once that's done"    # SUBS-ASK-2 (PROVISIONAL)
FIN_IMPORT_READING = "Reading {name} into Finished…"
FIN_IMPORT_NEXT = "Next in line: {name}"            # SUBS-ASK-2 (PROVISIONAL): a folder dropped while another is read
# FINISHED-COPIES (PROVISIONAL words): Finished rows copied in before that found their videos in the folder read (▶:
# their lines play), and a folder that couldn't be read — one plain line, the error in the log (Q6a, Sonic 12-17)
FIN_IMPORT_PAIRED = "▶ {n} finished episodes found their videos"
FIN_IMPORT_PAIRED_TOO = "{line} · ▶ {n} found their videos"
FIN_IMPORT_UNREADABLE = "Couldn't read {name}: nothing was added"
FIN_IMPORT_UNREADABLE_LEFT = "Couldn't read all of {name}"
FIN_IMPORT_CANT_N = "Can't add {n} of these. The first, {name}: {why}"
FIN_IMPORT_CANT_WHY = {"kind": "not a subtitle, text or book (EPUB)",
                       "locked": "the book is locked by its shop (DRM)",
                       "text": "it holds no text in this library's language",
                       "empty": "no subtitles, texts or books in it"}
# --- end W3.2 Q4
# --- W3.2 Q8: the rest of Current's ⋯ (app/qt/item_menu.py), the ✂ seam and drop-to-join -------------------------- #
ITEM_MENU = {
    "pin": ("Study its cards first", "Its cards come first in your Anki order"),
    "unpin": ("Done with its cards", "Its cards go back to their place in your order"),
    "type": ("What is it?", "Say what it is: its words, its icon and how it counts follow"),
    "split": ("Split here…", "Make what comes after this point a part of its own (one Undo joins it back)"),
    "join": ("Join with…", "Join another part of the same title to this one, in order"),
    "cover": ("Change cover…", "Choose the picture it shows"),
    # Kura-AB3 A2 (PROVISIONAL): a book lined up with its audiobook after some of its cards were made
    # Kura-TX (PROVISIONAL; the audit's ask 2): any book's row names its audiobook up front
    "audiobook": ("Its audiobook…", "Pick the audiobook that reads this book aloud: its cards get their sentences in "
                                    "the narrator's voice"),
    "folder": ("Open its folder", "Open the folder its files are in"),
    "remove": ("Remove…", "Take it out of your library: its files go to the trash for 30 days\n"
                          "• Undo puts them back"),
    # a7 (DIAGNOSIS 11): every file not watched yet, marked at once ({n}: how many)
    "watched-all": ("Mark all watched", "Mark every file of it watched: {n} not watched yet\n"
                                        "• One Undo takes them all back"),
    # LM11b G4: on what Ctrl+click picked ({n}: the rows and episodes picked)
    "group": ("Group…", "Put these {n} into one row in Current\n• Undo takes them apart again"),
    # LM11b G3: on a group's ⋯ (IK-5), and *Same show as…* on a show's own row (IK-6)
    "rename": ("Rename…", "Give this group a name of its own (left empty, it is named after its shows again)"),
    # Kura-AB5 (Sonic's yes, 11-20 report; PROVISIONAL words): a book's own name
    "rename-book": ("Rename…", "Give this book a name of your own: search still finds it by its old one\n"
                               "• Undo gives its old name back"),
    "ungroup": ("Ungroup", "Put each show back in a row of its own, where it is: nothing is lost\n"
                           "• Undo groups them again"),
    "same-show": ("Same show as…", "Make this part of another show: it and its new episodes go into that show\n"
                                   "• Undo takes it back"),
    # Kura-HJ (Sonic 2026-11-19): a row that looks like a show already there ({title}: that show) — one press, Undo
    "join-show": ("Join {title}", "Make this part of {title}: it and its new episodes go into that show\n"
                                  "• Undo takes it back"),
    # SPOILER-SAFE (Q4; PROVISIONAL words): a title you saw elsewhere — its sentences count as watched under *Spoilers*
    # (only while it filters); nothing else changes
    "seen": ("Seen it before", "You've seen it before: its sentences count as watched\n"
                               "• Still mined; its marks stay as they are"),
}
# a submenu longer than a page (`item_menu.MENU_PAGE`) goes on in a submenu of its own, page by page
MENU_MORE = ("More…", "The rest of this list")
# row 28: an opened row's episode's own ⋯ ({ep}: the episode as ⋯ names it; {action}: its stone's click,
# `ROWS_STONE_ACTION`) — its *Play* is ▶'s own verb and tip
ITEM_EP_MARK = ("Mark {action}", "Mark {ep} {action}\n• Undo takes it back")
# a7 (DIAGNOSIS 11): {ep} and every file before it not watched yet ({n} in all), marked at once — *Mark watched*'s
# extension, right under it (Sonic 2026-10-30)
ITEM_EP_UPTO = ("…and everything before it", "Mark {ep} and the files before it watched: {n} at once\n"
                                            "• One Undo takes them all back")
ITEM_EP_MENU_NAME = "What you can do with {ep}"
ITEM_UNGROUPED = "Ungrouped {title}"
ITEM_RENAME_ASK = "Rename this group"
ITEM_RENAME_BODY = "Leave it empty to name it after its shows again."
ITEM_RENAME_YES = "Rename"
ITEM_RENAME_YES_TIP = "Give the group this name"
ITEM_RENAMED = "Renamed {title} to {name}"
ITEM_RENAME_BOOK_ASK = "Rename this book"                       # Kura-AB5 (PROVISIONAL)
ITEM_RENAME_BOOK_BODY = "Search still finds it by its old name."
ITEM_RENAME_BOOK_YES_TIP = "Give the book this name"
ITEM_RENAME_CLEARED = "{title} is named after its shows again"
ITEM_SAME_SHOW_PICK = "{title} · {where}"
ITEM_SAME_SHOW_PICK_TIP = "Make this part of {title}: one show from now on"   # FRICTION-WINDOW L7 (PROVISIONAL):
# one press, its toast's Undo — as *Join {title}* (Kura-HJ); the confirm (GW-1) retired
ITEM_SAME_SHOW_DONE = "{b} is now part of {a}"
ITEM_GROUPED = "Grouped {n} into one row"
ITEM_TYPES = {"anime": "Anime", "drama": "Drama", "movie": "Movie", "youtube": "YouTube", "podcast": "Podcast",
              "audiobook": "Audiobook", "book": "Book", "lightnovel": "Light novel", "manga": "Manga", "game": "Game",
              "text": "Text"}
ITEM_TYPE_TIP = "It's a {kind}"
ITEM_TYPE_GUESS = ("Let Surasura tell", "Surasura works it out from its files again")
ITEM_TYPE_DONE = "{title} is now {kind}"
ITEM_TYPE_GUESSED = "Surasura tells what {title} is again"
ITEM_SPLIT_AFTER = "After {ep}"
ITEM_SPLIT_AFTER_TIP = "Split it after {ep}: {rest} becomes a part of its own"
ITEM_SPLIT_HERE = "Split here (after {ep})"
ITEM_SPLIT_DONE = "Split {title}: {rest} is a part of its own"
ITEM_JOIN_PART = "{range} · {where}"
ITEM_JOIN_PART_TIP = "Join {range} to this part, in order"
ITEM_JOIN_WHERE = {"now": "#{n} in Current", "soon": "#{n} in Current (Soon)", "goal": "in Goal",
                   "graduated": "in Finished", "arrivals": "in New arrivals"}
ITEM_JOINED = "Joined {range}"
ITEM_RANGE_FILES = "{n} files"
ITEM_RANGE_FILES_ONE = "1 file"
ITEM_PINNED = "{title}: its cards come first"
ITEM_UNPINNED = "{title}: done with its cards"
ITEM_SEEN_ON = "{title}: seen before, its sentences count as watched"          # SPOILER-SAFE (Q4; PROVISIONAL)
ITEM_SEEN_OFF = "{title}: not seen before"
ITEM_REMOVED = "{title} is in Removed for 30 days"     # Kantan-B4: + the toast's *Removed…*
# Kura-AB5 (Sonic's yes, 11-20 report: a book in three rows took three Removes; PROVISIONAL words): the whole book
ITEM_REMOVE_BOOK_ASK = "Remove 「{title}」?"
ITEM_REMOVE_BOOK_BODY = "All its {n} parts go to the trash for 30 days. Undo puts them back where they were."
ITEM_REMOVE_BOOK_YES = "Remove the whole book"
ITEM_REMOVE_BOOK_YES_TIP = "Remove every part of it, in every row, as one: one Undo puts it all back"
ITEM_REMOVE_BOOK_ONLY = "Only this row's {k} parts"
ITEM_REMOVE_BOOK_ONLY_TIP = "Remove just the parts in this row; the rest of the book stays"
SEAM_LABEL = "✂ Split here"
SEAM_TIP = "✂ Split here\n• Click to make {rest} a part of its own"
JOIN_LABEL = "Join as one"                       # only after the hand holds on the part (`item_menu.JOIN_REST_MS`)
# LM11b G2: another show dropped on a show once the hand rests on it (`item_menu.JOIN_REST_MS`): one row of both
JOIN_GROUP_LABEL = "Drop to group"
ITEM_GROUPED_WITH = "Grouped {other} with {title}"
# --- end W3.2 Q8
# K6: ⋯ › *Never read this folder* › the item's folder and each one above it inside its source folder
ITEM_SKIP = ("Never read this folder", "Leave a folder out of your library for good: pick it")
ITEM_SKIP_TIP = "Never read {path}: it leaves your library (trash 30 days; Undo)."
ITEM_SKIPPED = "{name} won't be read again"
NEEDS_HEADING = "Needs you"
NEEDS_EMPTY = ("Nothing needs you", "When something waits on you, it shows here")
TAB_COUNT = "{name}  {count}"                   # Finished's records, Needs you's unseen entries
GOAL_NAME = "Goal"
LIST_NAMES = {"current": "Current", "finished": "Finished", "needs": "Needs you"}
STATE_LINES = {
    # (W3.2 P0, IK0-1: no line promises rows the window can't show — it reads no JSON copy; G1.2-18's rows from the
    # copy are a named follow-up)
    "getting-ready": "Getting your library ready… Your list shows here once it's done; until then nothing can be moved.",
    "busy": "Updating your library…",
    "read-only": "Read-only: {reason}. Nothing can be moved until it's fixed.",
    "migration-failed": "Your library couldn't be brought into 3.0's store, so it can't show here yet. "
                        "Send it in with Report a problem (the bug, top right: it carries the logs); nothing of "
                        "yours was changed.",
}
READ_ONLY_REASONS = {
    "damaged": "the library needs a repair — press Repair at the top of Current",
    "made by a newer Surasura": "your library was saved by a newer Surasura — update Surasura to change it",
    "busy": "another program is saving your library — it opens as soon as that's done",
}
READ_ONLY_IO = "Surasura can't read the library's file — check its drive is there, then restart Surasura"
# --- REPAIR-3 (every word PROVISIONAL): *Repair* on the read-only line, and what it did
DAMAGED_LINE = "Read-only: the library needs a repair. Your files are safe; nothing can be moved until then."
REPAIR = "Repair"
REPAIR_TIP = "Mends your library from what still reads and its last good copy. The damaged files are kept"
REPAIRING = "Repairing your library…"
REPAIR_NOT = {
    "busy": "Not repaired yet: something still has your library open. Try again once what's running is done.",
    "update": "Not repaired yet: an update is waiting. Restart Surasura, then press Repair.",
    "newer": "Not repaired: this library was saved by a newer Surasura. Update Surasura, then press Repair.",
    "failed": "The repair didn't finish. Nothing more was lost: try again, or use Report a problem.",
}
REPAIRED = {
    "done": "✓ Library repaired",
    "whole": "✓ Nothing was wrong with your library",
    "nothing": "✓ Library repaired · nothing lost",
    "since": "✓ Library repaired · changes since {when} may be missing",
    "marks": "✓ Library repaired · your lists are back; ✓ Done marks, Finished and added folders may be missing",
    "order": "✓ Library repaired, but its order couldn't be read. Your files are untouched",
}
REPAIRED_TIP = "The damaged files are kept beside your library"


def repaired(note):
    """What a Repair did, in a line (`library_store.take_repair_note`'s)."""
    from app.services import causes
    line = REPAIRED.get(note.get("lost")) or REPAIRED["done"]          # (never "nothing lost" for what isn't known)
    return line.format(when=causes.when(note.get("since")) or "your last copy")
# --- end REPAIR-3


STORE_BUSY_NOW = "your library is busy for a moment — try again"          # P-1: a store busy past its wait


def store_reason(reason):
    """A read-only or refused store's reason in plain words (`READ_ONLY_REASONS`; a disk error as `READ_ONLY_IO`; a
    reason it doesn't know, as it is)."""
    reason = reason or ""
    return READ_ONLY_REASONS.get(reason) or (READ_ONLY_IO if reason.startswith("io") else reason)


PLAY_FAILED = "Couldn't open {name}: {why}"
PLAY_NOT_A_PROGRAM = "{program} isn't a program ▶ can start (Settings › Library: choose its .exe)"
PLAY_NO_PROGRAM = "{program} isn't there any more (Settings › Library › Videos open in / Books open in)"
GOAL_ACCESSIBLE = "{name}: {line}"
ROWS_PCT = "{pct}%"
ROWS_FIN_PCT_TIP = "{pct}% known · counted before you finished it"     # FRICTION-WINDOW L1 (PROVISIONAL)
ROWS_DOT = "·"
ROWS_NEW_WORD = "new"
ROWS_UP_NEXT = "UP NEXT"
ROWS_SOURCE = {"hato": "Hato", "youtube": "YouTube", "anilist": "AniList"}
ROWS_HERO_STATS_NONE = "not analysed yet"
ROWS_HERO_WATCHED = "✓ Watched it · finished with it? Press Done"   # Fresh-U row 5: every file watched, still here
ROWS_HERO_WATCHED_MIX = "✓ Watched it"                               # … hato's mix never finishes (G3.2)
ROWS_NO_MEDIA_BUTTON = "No {word}"
ROWS_NO_MEDIA_LINK_BUTTON = "No {word} · Link…"    # Kantan-B2 (AUDIT A3, finding 15; PROVISIONAL): Up Next's, a press
ROWS_ONLINE_BUTTON = "Online"
ROWS_LOOKING_BUTTON = "Looking…"                   # R55-A: Up Next before the video check answered
ROWS_STUDYING = "Studying its cards first"         # after a painted up arrow (G2.3 R3)
ROWS_SIDE_PILL = "side by side"                    # Kyou-D (PROVISIONAL): the pill on the two titles side by side has on
ROWS_STUDYING_TIP = "Its new cards go first in Anki until they're studied"
ROWS_FAILURE_LINE = "Its details are in the logs (Settings › App › Folders › Logs)"
# The string of stones, read out for a screen reader (W3.1a; `stone_plan.words`): "8 of 12 watched, 3 in Anki".
STRING_WORDS = {
    "of_watched": "{k} of {n} watched", "in_anki": "{n} in Anki",
    "one_watched": "Watched", "one_not": "Not watched yet", "one_in_anki": "in Anki",
    "join": ", ",
}
# --- end W2.2 ---------------------------------------------------------------------------------------------------------- #

# The bottom bar.
BAR_NAME = "Status"
BAR_FAILURE_PREFIX = "⚠ "
BAR_LOGS = "Open the logs folder"
BAR_LOGS_TIP = "Surasura's logs\n• Click: open their folder."
BAR_FAILURE_TIP = "The newest command-line problem. Details are in the logs folder."
STANDING_HIDE = "✕"                                         # round 8 row 54: every standing line's (app/qt/standing.py)
STANDING_HIDE_TIP = "Hide this until it changes"
STANDING_HIDE_NAME = "Hide"

# The look (G1.2-21): shown only if a live switch is ever too slow.
RESTART_TO_APPLY = "Restart Surasura to apply"

# The frame-time HUD (a developer's overlay, SURASURA_HUD=1).
HUD_LINE = "step p95 {sp} max {sm} >4ms {so}  ·  frame p95 {fp} max {fm}"

# --- M2.1: toasts (05 §5.4) and the motion
TOAST_UNDO = "Undo"
TOAST_UNDO_TIP = "Undo this change"
TOAST_WHY = "Why?"                                   # help cards (HG-2): on a toast for what Surasura did by itself
TOAST_WHY_TIP = "Why this happened\n• Click: its help card."
TOAST_WHY_NAME = "Why did this happen?"

# --- W3.5: the dashboard's duties (the header's Generate and journey, the bar's marks, the update) ------------------ #
GENERATE = "Generate"
GENERATE_CURRENT = "Generate ✓"
GENERATE_SAME = "Generate ✓ · nothing changed"      # SAYS-SO (PROVISIONAL): your own press, and there was nothing to do
GENERATE_QUEUED = "Generate · waiting"
GENERATE_RUNNING = "Generating… {pct} %"
GENERATE_RUNNING_NO_PCT = "Generating…"
GENERATE_STOPPING = "Stopping…"
GENERATE_FAILED = "Generate ⚠"
GENERATE_WAITING = "Waiting to start"
GENERATE_TIP = "Build your list and journey from your library and known words.\n• Click to generate"
GENERATE_CURRENT_TIP = "Your list is up to date.\n• Click to generate again anyway."
GENERATE_STALE_TIP = "Something changed; your list is out of date.\n• Click to generate."
# FRICTION-WINDOW L2 (PROVISIONAL): out of date while the automatic Generate is on (D29): it updates by itself
GENERATE_SOON = "Generate · soon"
GENERATE_SOON_TIP = "⏳ Your list updates by itself in a moment.\n• Click to update it now"
GENERATE_QUEUED_TIP = "{line}\n• Click to cancel"
GENERATE_RUNNING_TIP = "Generating your list: {step}\n• Click to stop before your list is written"
GENERATE_WRITING_TIP = "Generating: {step}. It can't stop part-way and ends in a moment."
GENERATE_FAILED_TIP = "Generate didn't finish: {message}\n• Click to try again"
GENERATE_AUTO_TIP = "Updating your list by itself: {step}.\n• Click to run yours."     # UXDEBT-WINDOW 2: any cause
GENERATE_LOG = "Open the log"
GENERATE_LOG_TIP = "The last Generate's log\n• Click: open it."
GENERATE_PROGRESS_NAME = "Generate's progress"
JOURNEY_TIP = "Your list with its sentences, in its own window.\n• Click to open."
JOURNEY_NONE_TIP = "Your journey appears after your first Generate"
JOURNEY_NONE_TIP_AUTO = "Your journey appears once your list is ready"          # UXDEBT-WINDOW 6: D29 on (PROVISIONAL)
JOURNEY_FAILED = "Couldn't open your journey: {why}"
JOURNEY_NOT_YET = "{ep} isn't in your journey yet: it comes in at the next Generate"    # JO-1 (Sonic 2026-10-24)
JOURNEY_JOINS = "{ep} joins your journey in a moment"     # FRICTION-WINDOW L4 (PROVISIONAL): D29 on, the keeper asked
JOURNEY_LOOK_LATER = "Your journey's new look shows after your next Generate"    # a6 #5, A6W-2 (PROVISIONAL)
JOURNEY_LOOK_LATER_AUTO = "Your journey's new look shows once your list updates by itself"     # UXDEBT-WINDOW 6
# The header's button beside the level ▾ (laptop fixes: the journey never opens by itself, only from here or a link)
HEADER_JOURNEY = "Journey ↗"
HEADER_JOURNEY_NAME = "Open your journey"
HELP = "?"
HELP_NAME = "Help"
HELP_TIP = "Help for this screen.\n• Click: its help card."

# The bottom bar's marks: statuses with tooltips (W3.3 makes them open Settings' sections).
BAR_KNOWN = "{n:,} known"
BAR_KNOWN_TIP = "The words you know: from Anki and your own known-words list"
BAR_ANKI = {
    "syncing": "Anki: syncing…",
    "synced": "Anki ✓",
    "anki-closed": "Anki closed — work waits",
    "failed": "Anki ⚠",
    "off": "Automatic sync off",
}
BAR_ANKI_TIP = {
    "syncing": "Reading the words you know from Anki",
    "synced": "Your known words are up to date with Anki",
    "synced-moved": "Known words are up to date with Anki: {moved}.",
    "anki-closed": "Anki isn't open: the sync and Anki's re-order wait until it is",
    "failed": "The last sync from Anki didn't finish: {message}",
    "off": "Known words aren't read from Anki by itself: automatic sync is off.",
}
BAR_LEVEL_AUTO = "Auto · {band}"
BAR_LEVEL_AUTO_NONE = "Auto"
BAR_LEVEL_TIP = "Your level: your list holds the words at least as common as {band}"
BAR_LEVEL_AUTO_TIP = "Your level, chosen for you: {band} now."
BAR_LEVEL_AUTO_NONE_TIP = "Your level is chosen for you after your first Generate"
BAR_LEVEL_AUTO_NONE_TIP_AUTO = "Your level is chosen for you once your list is ready"     # UXDEBT-WINDOW 6 (D29 on)


def by_itself(win, pressed, auto):
    """UXDEBT-WINDOW 6: the words for a step Surasura takes by itself while D29 (the automatic Generate) is on —
    `auto` — else `pressed`, the Generate wording. `win`: the main window (its `_d29`, the journey dot's own flag)."""
    return auto if getattr(win, "_d29", False) else pressed
# Kantan-B1 (B1, Sonic ✅ 2026-11-12; PROVISIONAL): the list's size, never a band's name ("Native" to a beginner)
BAR_LEVEL_AUTO_WORDS = "Auto · ≈{words:,} words"
BAR_LEVEL_AUTO_WORDS_TIP = "Your level, chosen for you: ≈{words:,} words ({band})."
# W3.5 row 7: the journey dot (the re-order's and Connect's lines are 順's and Anki Miner's hovers since alpha 3).
JOURNEY_DOT = "●"
JOURNEY_DOT_NAME = "Your journey's sentences are catching up"
# The dot's tip: "by itself" only while the automation is on (D29: the journey's Generate runs), else press Generate.
# F7: after a move the journey is redrawn from the plan in a moment, no Generate — PROVISIONAL (the lead, 2026-11-06).
JOURNEY_DOT_TIP = "Your journey is catching up by itself. It opens now."
JOURNEY_DOT_TIP_PRESS = "Your journey is behind your list: press Generate to update it."

# The update: the bar's mark, the sheet, Needs you's cards.
UPDATE_READY = "Update ready"
UPDATE_DOWNLOADING = "Downloading update {pct} %"
UPDATE_DOWNLOADING_NO_PCT = "Downloading update…"
# The wait, on the bar: what it waits for, never "Restart" — a click opens the sheet, it restarts nothing
# (a Send report, 2026-11-18; PROVISIONAL, Sonic sees it)
UPDATE_WAITS_FOR = "Update waits for: {name}"
UPDATE_WAITS_FOR_MANY = "Update waits for {count} tasks"
UPDATE_HANDING = "Restarting to update…"
UPDATE_MARK_IDLE_TIP = "Shown when a new Surasura is ready to install"
UPDATE_MARK_TIP = "v{version} is ready\n• Click to see and update."
UPDATE_MARK_DOWNLOADING_TIP = "Downloading Surasura v{version}\n• Click to see its progress"
UPDATE_MARK_WAIT_TIP = "v{version} is downloaded; waiting for running jobs.\n• Click to see."
UPDATE_MARK_HANDING_TIP = "Surasura closes, the update installs, and Surasura opens again by itself"
UPDATE_SHEET_TITLE = "Surasura v{version}"
UPDATE_SHEET_CRITICAL = "Surasura v{version}: an important update"
# A preview build's mark on the name's line (BETA-CHANNEL; CARD-BUILD, Sonic 12-19: the red gem, `frame.PreviewGem`,
# in place of the 🔥 chip): its number after the gem, the version in its hover
PREVIEW_GEM = ".{n}"
PREVIEW_GEM_TIP = "Preview v{version}: ahead of the next release.\n• What's new: the ✦."
PREVIEW_GEM_NAME = "Preview .{n}"
# BETA-CHANNEL's ↩ Back (the update's own path, no download: this version's files are checked first)
UPDATE_BACK_TITLE = "↩ Back to Surasura v{version}"
UPDATE_BACK_LINE = "Getting v{version} ready… {pct} %"
UPDATE_BACK_LINE_NO_PCT = "Getting v{version} ready…"
UPDATE_BACK_MARK = "↩ Going back {pct} %"
UPDATE_BACK_MARK_NO_PCT = "↩ Going back…"
UPDATE_BACK_WAITING_LINE = "v{version} is ready. Surasura goes back by itself once these finish:"
UPDATE_BACK_MARK_WAIT_TIP = "Going back to v{version}; waiting for running jobs.\n• Click to see."
UPDATE_DOWNLOADING_LINE = "Downloading the update… {pct} %"
UPDATE_DOWNLOADING_LINE_NO_PCT = "Downloading the update…"
UPDATE_WAITING_LINE = "The update is downloaded. Surasura restarts by itself to install it once these finish:"
UPDATE_INSTALLING_LINE = "Installing: Surasura closes and opens again by itself"
UPDATE_PROGRESS_NAME = "The update's download"
UPDATE_NOTES = "What's new ↗"
UPDATE_NOTES_TIP = "Open this version's release notes in your browser"
UPDATE_NOW = "Update now"
UPDATE_NOW_TIP = "Download and install the update; Surasura restarts briefly."
# A download the connection let down: the same press, said as what it is (PROVISIONAL, a Send report 2026-11-18)
UPDATE_TRY_AGAIN = "Try again"
UPDATE_TRY_AGAIN_TIP = "Download the update again: it goes on from what already arrived"
UPDATE_DOWNLOAD = "Download"
UPDATE_DOWNLOAD_TIP = "Open the release page in your browser, to download this version yourself"
UPDATE_SKIP = "Skip this version"
UPDATE_SKIP_TIP = "Don't offer this version again (a newer one is still offered)"
UPDATE_LATER = "Later"
UPDATE_LATER_TIP = "Close this: the update stays offered in the bar"
UPDATE_STOP = "Stop it"
UPDATE_STOP_NAME = "Stop it: {name}"
UPDATE_STOP_TIP = "Stop {name} now, so the update can install"
UPDATE_STOP_ALL = "Stop all and update now"
UPDATE_STOP_ALL_TIP = "Stop everything listed that can be stopped, then install the update"
UPDATE_CANCEL = "Cancel"
UPDATE_CANCEL_TIP = "Don't install it now: the update stays offered (Esc does the same)"
NEEDS_UPDATE_TITLE = "Install the update"
NEEDS_UPDATE_LINE = "Surasura v{version} is ready to install"
NEEDS_UPDATE_FAILED_TITLE = "The update didn't finish"
UPDATED = "Updated to v{version} ✓"
# BETA-AUTO: the start after a preview went in by itself at the close (PROVISIONAL: OPEN 71's words; CARD-BUILD: the
# gem stays in the header, so the words say *Preview*, Sonic 12-19)
PREVIEW_UPDATED = "Preview .{n} — what's new"
PREVIEW_UPDATED_OPEN = "What's new"
PREVIEW_UPDATED_TIP = "Each line's Show me takes you there."
PREVIEW_UPDATED_BACK = "↩ Back to {version}"
PREVIEW_UPDATED_BACK_TIP = "The program goes back; your words, cards and moves stay. A copy is in Backups."
# The review loop's payoff (Kyou-LR; the WL mocks' 03-payoff-toast; PROVISIONAL): after a known-words sync that read
# your moves in Anki — ✓ Known · ⇄ Swap · ✕ Ignore — once, with Undo (that sync's moves; your cards stay as they are)
LOOP_PAYOFF = "From your phone: {known} known · {swap} to swap · {ignored} ignored"
LOOP_PAYOFF_TIP = "Saved in Surasura: delete known and ignored cards in Anki freely."
LOOP_UNDONE = "Put back: your phone's moves are undone"
LOOP_UNDO_FAILED = "Couldn't undo your phone's moves just now."
# Rows follow their card (KNOWN-COUNT; PROVISIONAL words): the one-time pass that withdrew the known rows of cards you
# suspended, flagged green or edited — once, with Undo (those rows back, kept)
WITHDRAWN_PASS = "↩ {n} words & sentences taken back: suspended, swapped, edited or deleted cards"
WITHDRAWN_PASS_TIP = "Kept in your known words file, marked. Un-suspend or un-flag a card and its words come back."
WITHDRAWN_UNDONE = "Put back: those rows count again"
WITHDRAWN_UNDO_FAILED = "Couldn't put those rows back just now."

# Closing while an Anki write runs (E20: it finishes its batch first, and a line says so) — the bar's one line, and
# the reason a job asked for meanwhile waits.
QUIT_FINISHING = "Finishing with Anki first… the window closes by itself"
QUIT_FINISHING_LIST = "Finishing your list first… the window closes by itself"
QUIT_HELD = "Surasura is closing"
QUIT_CLOSING_TIP = "Closing: finishes what can't stop part-way, then closes."
# --- row 35: closing while helpers go on without the window (`jobs.detached_at_quit`; the shell's sheet)
QUIT_DETACHED_TITLE = "Still finishing: {labels}"
QUIT_DETACHED_JOIN = " · "
QUIT_DETACHED_BODY = "They finish by themselves."
QUIT_DETACHED_CONNECT = "Surasura finishes the cards it's making for you by itself."
QUIT_DETACHED_QUIT = "Quit"
QUIT_DETACHED_QUIT_TIP = "Close now: unfinished jobs end by themselves (Esc does the same)."
QUIT_DETACHED_STOP = "Stop and quit"
QUIT_DETACHED_STOP_TIP = "Stop the library's upkeep, then close. Cards made for you keep going."
# --- end row 35

# --- W3.1a frame (app/qt/frame.py): the level ▾ and its pop, the footer's emerald and known corner, the Goal dock and
# its wells. The level's words are the old chip's (BAR_LEVEL_*); Generate's are the button's (GENERATE_*).
LEVEL_WAITING = "Level"                               # the ▾ before the level is first read
LEVEL_NAME = "Your level: {level}"
LEVEL_TIP = "{level}\n• Click to change your level, Generate, or open your journey"
LEVEL_TIP_MARK = "{level}\n{mark}\n• Click to change your level, Generate, or open your journey"
LEVEL_MARKS = {
    "failed": "⚠ The last Generate didn't finish",
    "stale": "Something changed since your last Generate: your list is out of date",
    "journey": "Your journey's sentences are catching up",
}
LEVEL_POP_NAME = "Your level, Generate and your journey"
# W3.1b: the Level menu (the brief's pop: only words, %, how often, the slider, Automatic)
LEVEL_POP_HEADING = "Level"
LEVEL_POP_HELP = "?"
LEVEL_POP_HELP_NAME = "What the level is"
LEVEL_POP_HELP_TIP = ("How rare a word can be and still make your list.\nRaise it: more words join your list. "
                      "Lower it: nothing is deleted.\n• Click: its help card, with Open its settings")
LEVEL_POP_AUTO_WORD = "Automatic"
LEVEL_POP_AUTO_TIP = "Picks your level and moves it as you learn.\n• Click to toggle."
LEVEL_POP_SLIDER_NAME = "Your level"
LEVEL_POP_SLIDER_TIP = ("Your level: common on the left, rare on the right\n• Drag the gem or click a chamber; "
                        "picking one turns Automatic off")
LEVEL_POP_READ_HOURS = "≈{words} words · {coverage}% · every {hours} h"
LEVEL_POP_READ_MINUTES = "≈{words} words · {coverage}% · every {minutes} min"
LEVEL_POP_READ_NO_TIME = "≈{words} words · {coverage}%"
LEVEL_POP_AUTO_WAITING = "Automatic picks your level after your first Generate"
LEVEL_POP_COVERAGE = "Your list follows its coverage target: {n}% of sentences"    # COVERAGE-SENT
LEVEL_POP_COVERAGE_TIP = "Level is off while coverage sets your list.\n• 💬 Sentences with no new word.\n• Settings › Level."
# WL-4 (WHITELIST § 3.2, his 8; PROVISIONAL): the menu and the chip while your word list picks the words
LEVEL_POP_LIST = "Your word list picks your words: {n:,} to learn"
LEVEL_POP_LIST_NONE = "Your word list picks your words"
LEVEL_POP_LIST_TIP = "Level is off while your word list picks your words.\n• Settings › Level."
BAR_LEVEL_LIST = "Word list"
BAR_LEVEL_LIST_TIP = "Your word list picks your words: {n:,} to learn.\n• Settings › Level"
BAR_LEVEL_LIST_NONE_TIP = "Your word list picks your words.\n• Settings › Level"
LEVEL_POP_GEAR_NAME = "Level settings"
LEVEL_POP_GEAR_TIP = "Level settings\n• Click to open them in Settings"
FOOT_ANKI = "Anki"
FOOT_ANKI_NAME = "Anki: {words}"
FOOT_ANKI_TIP = "{words}\n{tip}"
FOOT_ANKI_ANKIWEB = "{tip}\n\n{ankiweb}"
FOOT_KNOWN = "known"
FOOT_KNOWN_TIP = "{tip}\n{left:,} to {next:,}\n{click}"
FOOT_KNOWN_NAME = "Known words"                              # the count's button before a count is read
FOOT_KNOWN_NONE_TIP = "{name}: not counted yet\n{click}"
FOOT_KNOWN_CLICK = "Click to sync now"                       # Q30: the count's click, through the one sync path
FOOT_KNOWN_CLICK_ANKI = "Click to open the Anki window: choose your decks there"     # no decks yet (IK-7)
FOOT_KNOWN_SYNCING = "Syncing with Anki now…"
# A click's sync refused (AD-6): AutoSync's own answer, said in the bar ("no-decks" / "never-synced" open the Anki window)
FOOT_KNOWN_REFUSED = {"update-staged": "Not synced: an update is waiting to install, and Anki waits for it",
                      "running": "A sync with Anki is running already",
                      "off": "Not synced: Anki is switched off for this run",
                      "failed": "Not synced: the sync with Anki couldn't be started (the log says why)"}
WELLS = {"soon": "Soon", "goal": "Goal", "finished": "Finished"}
WELL_SUBS = {"soon": "next in line", "goal": "someday · in no order", "finished": "newest first"}
WELL_TIPS = {"soon": "Soon: next in line\n• Drop a row here",
             "goal": "Goal: someday, no order; it still counts.\n• Drop a row here.",
             "finished": "Finished: done with it; its words leave your list.\n• Drop a row here"}
WELL_UNLIT_SPLIT = "Finished: a split's first part finishes with its last part, not on its own"
WELL_UNLIT_MIX = "Finished: hato's mix never finishes, it keeps bringing new videos"
WELLS_NAME = "Where it can go: {wells}"

# --- W3.1a rows (app/qt/rows.py): Current's one-line row, the string on it, Up Next flat, the grooves. A row's other
# words are W2.2's (ROWS_*) and view_rows'.
ROWS_MORE_TIP = "More\n• Click for what you can do with it"
ROWS_EP_MORE_TIP = "More: this episode\n• Click for what you can do with it"
ROWS_MOVE_TIP = {"up": "Move up one\n• Click to move it up one place",
                 "down": "Move down one\n• Click to move it down one place"}
# a click that asks for more than one file says how many (AD-2: Up Next's status acts on its whole row, as every row's
# does), one string with the count as the toasts' (`MAKE_CARDS_QUEUED`): {one file?: words}
ROWS_WAITING_TIP = "{label}\n{tip}"                  # row 38: *Waiting* is its icon alone; its hover names it first
ROWS_MINE_NOW_TIP = {True: "{tip}\n• Click to mine it now", False: "{tip}\n• Click to mine its {n} waiting files now"}
# --- P4.1 L2: the stones' actions (4.1.11): Mine this, No video's Link… (alpha 4 M1: no Mine text), and why nothing happens while
# Connect is off (IK S7); the window's routing (`app/qt/mine_actions.py`)
ROWS_MINE_THIS_TIP = {True: "{tip}\n• Click to mine it now", False: "{tip}\n• Click to mine its {n} files now"}
ROWS_NO_MEDIA_TIP = "{tip}\n• Click to link its video"
ROWS_NO_MEDIA_MOVED_TIP = "{tip}\n• Click to find its folder or link its video"   # MV-2
ROWS_ACTION_OFF = "{tip}\n{why}"
ROWS_ACTION_KEY = "→ then Enter: {action}"
ROWS_ACTION_NAMES = {"mine-now": "Mine now", "mine-this": "Mine this", "no-media": "Link…"}
# Mattias's field report (3.0.0, #5; PROVISIONAL words): a file Anki Miner stopped on twice — asked again (C2's one ask)
ROWS_ACTION_NAMES["try-again"] = "Try again"
ROWS_TRY_AGAIN_TIP = {True: "{tip}\n• Click to try again: its cards made so far are kept",
                      False: "{tip}\n• Click to retry its {n} files; cards made so far are kept"}
# Michi-NT (Mattias #XP44T6; PROVISIONAL words): a *Not timed* pill checks its timing again — its subtitle, or the same
# subtitle re-timed beside its video (where tsubasa writes one it fixed)
ROWS_ACTION_NAMES["check-again"] = "Check again"
ROWS_CHECK_AGAIN_TIP = {True: "{tip}\n• Click to recheck its timing.",
                        False: "{tip}\n• Click to recheck the timing of its {n} episodes."}
CHECK_AGAIN_NOTHING = "Nothing to check again: its episode isn't waiting on its timing any more."
CHECK_AGAIN_FAILED = "Its timing couldn't be checked again: {why}"
# round 8 row 45 (trial): *Mine now* pressed — its pill turns from the frame of the press until Connect says more; its
# hover is the one place words show (Sonic: "there are sometimes when text may be useful but be intentional")
ROWS_ASKED_TIP = "Asked · starting…"
# --- R47 (laptop rows 47 + 56, PROVISIONAL words): a Mining pill's *Stop* — on hover *■ Stop*, pressed *Stopping…*
# (the pill keeps its box: the words elide in it); the episode's ⋯ entry; a stop Connect refused, or couldn't be asked
ROWS_ACTION_NAMES["stop"] = "Stop"
ROWS_STOP = "Stop"
ROWS_STOPPING = "Stopping…"
ROWS_STOP_TIP = "{tip}\n• Click to stop mining this episode; cards made so far are kept"
MINE_STOP_ENTRY = "Stop mining"
MINE_STOP_REFUSED = "It can't be stopped now: it is finishing its cards, or they are done"
MINE_STOP_FAILED = "Stop didn't reach Surasura's card-maker: {why}"
# R47-A1 (PROVISIONAL): Connect took the stop, then began naming the clips before it could act on it
MINE_STOP_TOO_LATE = "Too late to stop: its cards are already being finished"
# --- end R47
ROWS_LINK = "Link…"
ROWS_LINK_TIP = "Choose its video: its cards get their pictures and audio from it"
# MV-2 (Sonic: yes, 2026-10-23): an episode whose video left the folder it was in (Connect's line names it). The
# folder you pick is added as one Surasura reads (Settings' *Add a folder…*, the one way in); the show then finds its
# episodes there, never as a second show (MV-1)
ROWS_FIND_FOLDER = "Find its folder…"
ROWS_FIND_FOLDER_TIP = "It was in {folder}. Choose its new folder; episodes are found there."
FIND_FOLDER_TITLE = "Find the folder {label} is in now"
# VIDEO-FOUND (PROVISIONAL words): the journey's ▷, a line whose video Surasura can't find — the video is asked for, its
# folder goes to *Videos kept elsewhere* (FINDS-1230: one picker, which shows the files; a folder's shows none)
SHOW_VIDEO_TITLE = "Choose {label}'s video"
SHOW_VIDEO_LOOKING = "Looking for {label}'s video…"
SHOW_VIDEO_FOUND = "Found {label}'s video: its lines play in your journey now"
MINE_ASKED = "{title}: its cards come next"
# LM11b G5 (K67): a group of videos and other files — only its videos asked
MINE_ASKED_VIDEOS = "{title}: its videos' cards come next · Anki Miner mines video only, so its other files are left out"
MINE_ASKED_N = "{n} files: their cards come next"
# LM11b fix round: New arrivals' *Mine them too* with videos and other files — only the videos asked (`videos_of`)
MINE_ASKED_N_VIDEOS = {True: "1 video: its cards come next · Anki Miner mines video only, so the other files are left out",
                       False: "{n} videos: their cards come next · Anki Miner mines video only, so the other files are "
                              "left out"}
# --- P4.1 WF (the reviews' word fixes, IK S5): one file said as one; a book's button opens Anki Miner (never "mine it
# now"); C6's toast says Connect waits while Anki Miner's window is open (the N1 disposition); a bulk ask with nothing
# left to ask for; a gap's *Make their cards* as Connect's ordinary work (D-1 lean (a)), counted, no title pasted
MINE_ASKED_ONE = "1 file: its cards come next"
MINE_NOTHING = "Nothing to ask for: their cards are in Anki already, being made, or were deleted"
# --- Kantan-B2 (a new tester, 2026-11-18; every word PROVISIONAL): an episode's ⋯ *Mine again*, and the words
# Surasura won't mine again (cards you deleted in Anki) with *Allow again* (app/qt/unmined_words.py)
MINE_AGAIN = "Mine again"
MINE_AGAIN_TIP = ("Make this episode's cards again: the words whose cards you deleted in Anki come back, the cards "
                  "still there stay as they are\n• The show's earlier episodes never mined are queued too"
                  "\n• Undo takes the ask back")
MINE_AGAIN_ASKED = "{label}: mined again next · only the cards that aren't in Anki now"
# TOP-UP (3.0.21, Sonic § 114 B; every word PROVISIONAL): a mined episode's ⋯ and its show's ⋯ — the words that joined
# the list since it was mined, the same ones Connect tops up by itself (`connect.actions.top_up`)
TOP_UP = "Mine the new words"
TOP_UP_TIP = ("Make cards for its words that joined your list since it was mined\n• Only words with no card yet: "
              "a card you deleted stays deleted (Mine again brings those back)\n• Its cards in Anki stay as they are")
TOP_UP_SHOW_TIP = ("Make cards for the words that joined your list since its episodes were mined\n• Only words with "
                   "no card yet: a card you deleted stays deleted\n• Their cards in Anki stay as they are")
TOP_UP_ASKED = {True: "{label}: its new words' cards come next",
                False: "{n} episodes: their new words' cards come next"}
TOP_UP_NOTHING = "Nothing new to mine: every word of it on your list has a card, or had one"
# NOTHING-WHY (§ 58 d ⭐ 2026-11-22, a tester's report #PZW73B; PROVISIONAL words): the words with no card from it,
# counted — Anki Miner turned them down, or their card is from another episode — listed in the ⋯'s window
TOP_UP_NOTHING_WHY = "Nothing new to mine · {parts} — see ⋯"
TOP_UP_TURNED = "{n} couldn't be made"
TOP_UP_CARDED = "{n} carded elsewhere"
TOP_UP_FAILED = "Its new words couldn't be asked for: {why}"
UNMINED_ENTRY = "Words it won't mine again…"
UNMINED_ENTRY_TIP = "This episode's words with no card from it: deleted, carded elsewhere, or ones it couldn't make"
# Kantan-MA (a tester's report 2026-11-21: *Mine again* made no card and said nothing; PROVISIONAL words): the words of
# an episode Connect couldn't make a card for, each with why (`ledger.left_of`)
UNMINED_LEFT = "Not made from this episode"
UNMINED_LEFT_LINE = "{word} · {why}"
UNMINED_NAME = "Words Surasura won't mine again"
UNMINED_LINE = "Cards you deleted in Anki. Surasura never makes these words again, unless you allow one."
UNMINED_LINE_OF = "Cards of {label} you deleted in Anki. Surasura never makes these words again, unless you allow one."
UNMINED_LOOKING = "Looking…"
UNMINED_NONE = "None: every card Surasura made is still in Anki"
UNMINED_NONE_OF = "None from this episode: its cards are still in Anki"
UNMINED_UNREADABLE = "The list couldn't be read: your library is busy or can't be opened. Try again in a moment"
UNMINED_FROM = "from {label}"
UNMINED_FROM_MORE = "from {label} and {n} more"
UNMINED_MORE = "{n:,} more not shown"
UNMINED_ALLOW = "Allow again"
UNMINED_ALLOW_NAME = "Allow {word} again"
UNMINED_ALLOW_TIP = ("Let Surasura make a card for {word} again, from the next episode that has it\n"
                     "• Undo keeps it out again")
UNMINED_ALLOWED = "{word} may be mined again"
MINE_WAITS = "Asked · your cards wait"           # Mado-PZ: *Mine now* while Anki Miner is paused (PAUSED_WAITS)
MAKE_CARDS_QUEUED = {True: "1 episode's cards come next", False: "{n} episodes' cards come next"}
MAKE_CARDS_WAIT = {True: "1 episode's cards wait", False: "{n} episodes' cards wait"}    # Mado-PZ2: Anki Miner paused
MAKE_CARDS_NONE = "Nothing left to make: each of those episodes has its cards made for you already"
MAKE_CARDS_GONE = "Surasura has no record of those episodes' cards now: nothing was made"
# --- end P4.1 WF
# alpha 4 M1: a book's or a text's *Mine* while Anki Miner reads no book — never its window
MINE_BOOKS_WAIT = ("Anki Miner makes cards from videos only for now: Surasura makes these cards by itself once it can "
                   "read books and texts")
# IK-6: the window's start look at Anki (its line in the bar while it runs; *Opening Anki for you…* says the rest)
SESSION_JOB_LABEL = "Looking at Anki"
# A4M1-3: an audiobook's or a podcast's *Mine*, the same way
MINE_AUDIO_WAIT = ("Anki Miner makes cards from videos only for now: Surasura makes these cards by itself once it can "
                   "mine audio")
LINK_TITLE = "Choose the video for {label}"
LINK_FILTER = "Videos ({patterns});;All files (*)"   # FINDS-1230: a file of another kind is seen, then refused in words
LINKING_ONE = "Linking {label}'s video"
# Kantan-B5 (Mattias's PR 421, PROVISIONAL words): an episode linked to the wrong video picks again — *Not timed*'s
# *Needs you* card and its ⋯; the pick is linked (Undo puts the old one back), then its timing is checked again
ROWS_CHANGE_VIDEO = "Change its video…"
ROWS_CHANGE_VIDEO_TIP = "Wrong video? Choose the right one; timing is rechecked. Undo reverts."
CHANGE_VIDEO_SAME = "That's the video it has already: nothing changed"
CHANGE_VIDEO_LINKED = "Its new video is linked: its timing is checked when its turn comes"
CHANGE_VIDEO_LINKED_OFF = "Its new video is linked · {why}"
CHANGE_VIDEO_EPISODE = "this episode"           # (a card whose episode the view doesn't list just now)
# --- end P4.1 L2
ROWS_STONE_TIP = "{label}{state}\n• Click to mark it {action}"
ROWS_STONE_STATE = {"cut": " · watched", "raw": " · {n} cards in Anki", "rock": "",
                    "nothing": " · nothing new: Anki had every word"}      # Kura-NT (PROVISIONAL, the lead's lean)
ROWS_STONE_MISSING = " · no {word} on disk"
ROWS_STONE_ACTION = {True: "not watched", False: "watched"}
from app.services.view_rows import STRINGS as _ROWS_STRINGS   # noqa: E402  one sentence, the report's panel's too
ROWS_STONE_LEAVES = "\n" + _ROWS_STRINGS["watched_leaves"]    # W-1: while *Keep studying watched episodes* is off
ROWS_DONE = "Done"
ROWS_DONE_TIP = "Mark {ep} watched\n• Click: the one after it comes up next"
ROWS_DONE_ALL_TIP = "Every file watched\n• Click to move it to Finished."
ROWS_DONE_ALL_MIX_TIP = "Every file of it is watched"         # hato's mix never finishes (G3.2)
# Kantan-B1 (AUDIT B1, Sonic ✅; PROVISIONAL): the % is the analyzer's coverage — the words you know AND those with
# nothing to learn (ignored words; in Japanese with the one-character rule on, の は を …) — so *37% known* beside
# *0 known* misread; "won't need to learn" is true in both languages, with the rule on or off
ROWS_HERO_KNOWN = "{pct}% of its words you won't need to learn · "     # (view_rows' "pct_hero" says it the same)
ROWS_HERO_SENTENCES = "{pct}% of its sentences have no new word · "    # COMPREHENSION-1 (PROVISIONAL words)
ROWS_HERO_PCT_TIP = ("The words you know, the words you ignore and, in Japanese, the small one-character words "
                     "(の, は, を…) with nothing to learn: together {pct}% of its words")
ROWS_HERO_NEW_LINK = "{n} new words ↗"
ROWS_JOURNEY_TIP = "• Open your journey"           # JO-2 (Sonic 2026-10-24): short; it opens on the episode unsaid
# --- Hover-W: the word card over *N new* (app/qt/word_peek.py; Sonic's yes to the look 2026-11-14; words PROVISIONAL) --
WORDS_NAME = "Its words"
WORDS_PARTS = ("New here", "In Anki, not mature yet", "Learned on the way")
WORDS_HELP = ("Words you'll meet first here, most useful first",
              "You have cards for these, not yet mature: watching helps them stick.",
              "New today, but an earlier title teaches them first.")
WORDS_HELP_MARK = "?"
WORDS_NEW_WHEN = "new when you get here"
WORDS_NOTHING_NEW = "Nothing new when you get here"
WORDS_NOTHING_HERE = "Nothing new here"
WORDS_TODAY = "{n} today"
WORDS_MORE = "+{n} more"
WORDS_KEEP = "• Click to keep it open"
WORDS_READING = "Reading its words…"
WORDS_JOURNEY = "Open in the journey ↗"
WORDS_JOURNEY_TIP = "Your journey, at this title"
WORDS_CLOSE = "✕"
WORDS_CLOSE_TIP = "Close"
WORDS_WAITING = "Waiting to update"
WORDS_WAITING_LINE = "Shows the last Generate's words"
WORDS_ANKI_CLOSED = "Anki is closed · open it to see these"
WORDS_STRUGGLING = "Struggling"
WORDS_YOUNG = "Young"
WORDS_FORGOT = "forgot {n}×"
WORDS_LEECH = "leech"
WORDS_SCOPE = "{tier} · {n} files"
WORDS_GROUP = "{title} · {n}"
WORDS_PLACE = "  — {place}"
WORDS_EPISODE_TITLE = "{title} · {ep}"
WORDS_MENU = "Its words"
WORDS_MENU_TIP = "The words you'll meet in it, kept open"
# Kotoba-K: Known / Ignore on the kept card (leans PROVISIONAL)
WORDS_MARK_GLYPH = {"known": "✓", "ignore": "⊘", "learning": "○"}     # Mado-LT: ○ Still learning (violet, accent-2)
# Mado-LT (WL ⑦, PROVISIONAL): an In Anki word's lit ✓ cleared — the toast, its Undo the write's own
WORDS_STILL_LEARNING = "{word}: still learning"
WORDS_LEARNING_TIP = "Known through Anki\n• Click: still learning — you don't really know it yet"
WORDS_STILL_LEARNING_TIP = "Surasura keeps it still learning until you Suspend + Mark its card again"
WORDS_MARK_TIP = {"known": "Known: you know it\n• Leaves your list as known · click again to undo",
                  "ignore": "Ignore: not a word to learn (a name, a noise)\n• Leaves your list, never known · click "
                            "again to undo"}
WORDS_ALL_KNOWN = "I know all of these"
WORDS_ALL_KNOWN_TIP = "Mark every New here word of this title known\n• Undo puts them back"
WORDS_ALL_UNDO = "Undo · {n} marked known"
WORDS_ALL_UNDO_TIP = "Put back the words I know all of these marked"
WORDS_MARK_FAILED = "Nothing was marked: {why}"
ROWS_TOP_LINE_WHERE = "{tip}\n• Click to change it: Settings → Ahead"     # P4.1 L2 (row 4.1.14)
ROWS_SOON_LINE_WHERE = "{tip}\nWhere Soon starts is a setting: Settings → Library"
ROWS_ACCESSIBLE_STRING = "{line} · {string}"

# --- W3.1a footer (W31A-2): the cards waiting in Anki beside the emerald. (The re-order's and Connect's lines left
# their quiet marks ⇅ ⇄ for 順's and Anki Miner's hovers: alpha 3, Sonic 2026-10-24.)
FOOT_ANKI_WAITING = "Anki · {n:,} waiting"
FOOT_ANKI_WAITING_TIP = "{n:,} new notes wait in Anki, in the decks the sync reads"   # backlog notes, not cards (AD-8)

# --- the phase strip (Sonic 2026-10-23, build 6; `app/qt/phase_strip.py`): five circles at the bar's bottom left, each
# one's hover its name and what it does, what it is doing now, then the last thing that ended. Alpha 3 (Sonic
# 2026-10-24: "I'd actually prefer if pressing it opened up their settings"): a press opens the circle's settings.
PHASE_STRIP_NAME = "What's running"
PHASE_DECK_WHEN_ANKI = "Card order: pick your deck once Anki is open"    # Kantan-B1 (B3, PROVISIONAL): 順 grey
PHASE_NAMES = {"arrivals": "Arrivals", "surasura": "Surasura", "miner": "Anki Miner", "junban": "Junban 順",
               "anki": "Anki"}
PHASE_MARKS = {"arrivals": "届", "surasura": "ス", "junban": "順"}       # Anki Miner and Anki show their logos
PHASE_ABOUT = {                                    # beside the name: what it is, a few words (help cards, HC-2)
    "arrivals": "new files in your folders",
    "surasura": "your word list",
    "miner": "cards made for you",
    "junban": "Anki's order",
    "anki": "your known words",
}
PHASE_IDLE = "Nothing running now"
PHASE_DONE = "Last: {what} — done {time}"
PHASE_STOPPED = "Last: {what} — stopped {time}"
PHASE_FAILED = "Last: {what} — failed {time}: {why}"
PHASE_FAILED_NOW = "Failed: {why}"
PHASE_NEEDS = "Needs you: {why}"
PHASE_ENDED_WAITING = "Last: {what} — stopped {time}: {why}"   # a7: it ended waiting, with nothing for you to decide
# Help cards (HG-2, *Why?* first; spec §5.1): under a job Surasura started by itself, why it did; an ended one keeps
# its cause on its *Last:* line. The time is `causes.when`'s (today 14:02 · yesterday 21:14 · Oct 30, 21:14).
PHASE_WHY = "Why: {line}"
PHASE_WHY_AT = "Why: {line} · {time}"
PHASE_LAST_WHY = "{last} · {line}"
# try a9 #5 (Sonic: "How about an Icon for what is running at the right side to the left of Anki? … Like the windows
# that you can still get back by clicking it"): the bottom bar's icons, one per open tool window (`app/qt/tool_icons.py`)
TOOL_ICONS_NAME = "Open windows"
TOOL_MARKS = {"junban": "順", "put-back": "戻", "backfill": "補", "youtube-downloader": "▶",
              "koe": "声", "anki": "A", "report": "報", "frequency-lists": "頻", "sentence-dictionary": "辞",
              "word-lists": "除", "library-folders": "棚", "removed": "削"}    # else its name's first letter
TOOL_WORKING = "Working"
TOOL_OPEN = "Open"
TOOL_TIP = "{name}: {doing}"
TOOL_BACK_TIP = "Click to bring it back"
TOOL_FRONT_TIP = "Click to bring it to the front"
TOOL_MENU_TIP = "Right-click: Show · Stop · Close"           # try a9.1: the icon's own menu
TOOL_SHOW = ("Show", "Bring the window back")
TOOL_STOP = ("Stop", "Stop what it is doing — the window stays open")
TOOL_CLOSE = ("Close", "Close the window — anything it is doing stops too")
# a7 (Sonic 2026-10-29): an amber circle's last line — what waits for your decision, and where a press takes you to it
PHASE_PRESS_NEEDS = "• Click: decide it in Needs you"
PHASE_PRESS_DECK = "• Click: pick your deck in 順's window"
PHASE_PRESS_RESTORE = "• Click: undo the unfinished reorder in 順's window"
# T6: 届's words while a source folder is gone (its *Needs you* card stands)
PHASE_FOLDER_GONE = "{name} was moved or deleted: Needs you asks what to do"
PHASE_FOLDERS_GONE = "{n} folders were moved or deleted: Needs you asks what to do"
PHASE_FIRST_CARDS = "No cards until you say yes: Needs you asks"    # Kantan-B2b: 鉱 amber (PROVISIONAL)
PHASE_STARTING = "Starting…"                       # lit by a press whose job hasn't begun, with no words of its own
# try a9.1 (Sonic's report: "junban and anki miner are spinning but i don't know what they are doing"): a circle whose
# work is under way and can be seen somewhere — the title Anki Miner makes cards for, 順's window — opens there; its
# right-click is the bottom bar's one icon menu (`tool_icons.menu_of`): *Show* · *Stop* (where a stop exists) ·
# *Settings*
PHASE_MENU_TIP = "• Right-click: {items}"
PHASE_SHOW = ("Show", "Go to where it is happening: the title Anki Miner is making cards for, or 順's window")
PHASE_STOP = ("Stop", "Stop what it is doing now. Cards already made stay; one being written to Anki is finished first")
PHASE_SETTINGS = ("Settings", "Open its settings")
# Mado-PZ (2026-11-18, a tester's ask: what runs by itself taxes the PC; PROVISIONAL words): a click on a circle pauses
# what it runs by itself — its ring takes the paused colour with two bars on it — and a second click resumes it; kept
# across a restart, said at the start. Amber still means a decision: an amber circle's click goes to it (a7).
PHASE_PAUSED = "Paused · click to resume"          # the hover's line while paused (and the strip's read-out)
PHASE_PAUSED_DECIDE = "Paused · right-click to resume"   # Mado-PZ3 (PROVISIONAL): paused and amber — its click
#   opens the decision (a7), so its hover never says a click resumes it
PHASE_PRESS_PAUSE = "• Click: pause what it runs by itself"
PHASE_PAUSE = ("Pause", "Nothing starts here by itself until you resume it. What runs now stops at its next safe point")
PHASE_RESUME = ("Resume", "What waited starts again. A step it stopped begins again")
# Mado-PZ2 (Sonic 2026-11-19: no *Pause all* bubble — it's in each circle's right-click, under *Pause* / *Resume*, and a
# Shift-click on any circle does it; PROVISIONAL words): each does to all five what the click does to that one (an
# amber circle's too: Shift pauses, it never opens the decision)
PHASE_PAUSE_ALL = ("Pause all", "Pause what all five circles run by themselves, until you resume")
PHASE_RESUME_ALL = ("Resume all", "Resume all five circles: what waited starts again")
PHASE_SHIFT_PAUSE_ALL = "• Shift-click: pause all five"
PHASE_SHIFT_RESUME_ALL = "• Shift-click: resume all five"
# ... and each circle's hover says what its pause holds (the map's model: Mado-PZ's table)
PHASE_HOLDS_LINE = "Its pause holds {what}"
# Kantan-G (Sonic 2026-11-19: a pause stops all a circle runs by itself; PROVISIONAL words): Connect's own steps are
# held by the circle they belong to (its Generate by ス, its Backfill and re-order by 順, its syncs by Anki), hato's new
# files wait in New arrivals while 届 is paused, and Anki's pause holds the window's own look at Anki too
PHASE_HOLDS = {
    "arrivals": "New arrivals' reading, YouTube downloads, hato's look and placing hato's new files",  # (not folder looks)
    "surasura": "every automatic Generate (for Cards made for you too) and reading your files",
    "miner": "the cards Anki Miner makes by itself",
    "junban": "the automatic re-order and Backfill (for Cards made for you too)",
    "anki": "the automatic syncs (known words and AnkiWeb), Open Anki for me and the count of cards waiting in Anki",
}
# A press held by a pause, said where it was pressed: one shared line naming the circle to click (Mado-PZ's Decision 2,
# Sonic kept it) — the circle as the strip shows it: its mark, or a logo's name
PAUSED_WAITS = "{what} · {circle} is paused · click it to resume"
PAUSED_CIRCLE = {"arrivals": "届", "surasura": "ス", "miner": "Anki Miner", "junban": "順", "anki": "Anki"}
# STATS-FOLLOW: after a ✓ by hand, the bar's line until the list it changes is new
LIST_OWED = {"soon": "✓ Your list updates in a moment", "battery": "✓ On battery: your list updates {n} s after your last ✓",
             "rest": "✓ Your list updates in about {n} min", "running": "✓ Updating your list…",
             "off": "✓ Automatic Generate is off: press Generate to update your list"}
PAUSED_HELD = "paused"                              # a paused circle's job waiting at the gate: *Generating · paused*
PAUSED_AT_START = "Paused: {names} · click a circle at the bottom left to resume"
# A job's plain name in the hover, by its kind (else by its label) where the job's own label is a word for us
PHASE_JOB_NAMES = {
    "indexer": "Reading your files",
    "sentence-corpus": "Making the sentence dictionary",
    "mine-wait": "Making cards",
    "mine-anki": "Making cards",
    "Journey: updating sentences…": "Updating your journey's sentences",
}

# SETTINGS-KEEP: the bar's lines while the settings can't be written, or couldn't be read since the start
SETTINGS_HELD = "Your last change isn't saved yet: Surasura's settings file can't be written just now. Trying again…"
SETTINGS_UNREAD = "Your settings can't be read just now: another program may be using them. Nothing is changed. Trying again…"

# --- W3.1a drag: the window's writer (app/services/moves.py `Writer(words=MOVE_WORDS)`, its notes: moves.WORDS's keys)
MOVE_WORDS = {
    "saving": "Saving your moves…",
    "cant_undo": "Can't undo — that item changed since",
    "nearest": "That spot changed meanwhile — placed next to the nearest item instead",
    "top": "That spot changed meanwhile — placed at the top instead",
    "crash_one": "1 move from before the crash couldn't be applied",
    "crash_many": "{n} moves from before the crash couldn't be applied",
    "read_only": "Your library can't be saved right now: {reason}",
    "failed": "That change couldn't be saved: {error}",
    "not_content": "Only text and subtitle files can be added — left out: {names}",
    "already_in": "Already in your library: {titles}",   # SRC K3: a drop whose bytes are an item's
}
# --- W3.2 S2: the writer's new commands (moves.WORDS) --------------------------------------------------------------- #
MOVE_WORDS.update({
    "put_back_as": "Put back under a new name (the old one was taken): {names}",
})
# --- end W3.2 S2
# --- W3.2 B: the YouTube downloader's files into New arrivals (its status line and the bottom bar, once they land)
YT_ARRIVED_WAITING = "{what} in New arrivals"
YT_ARRIVED_PLACED = "{what} placed by your rules for new arrivals"
YT_ARRIVED_BOTH = "{waiting} in New arrivals · {placed} placed by your rules"
YT_ARRIVED_LABEL = "New transcripts"
YT_READ_ONLY = "your library can't be saved right now ({reason}): the transcripts wait in your library folder"
YT_NO_LIBRARY = "no library is open: the transcripts wait in your library folder"
YT_OTHER_LIBRARY = "the language changed while they downloaded: the transcripts wait in the other library's folder"
YT_NOT_ADDED = "{what} couldn't be added (gone, or not in your library folder)"


def yt_transcripts(n):
    return f"{n} transcript" if n == 1 else f"{n} transcripts"
# --- end W3.2 B
# the drag in the window (app/qt/drag.py): its toasts (A2's toast list), the ⋯ menu, the bar's lines
DRAG_UP_NEXT = "{title} is up next"
DRAG_PLACED = "{title} placed at #{n}"
DRAG_PLACED_MINES = "{title} placed at #{n} · it mines itself"
DRAG_SOON = "{title} → Soon"                     # FRICTION-WINDOW L11 (PROVISIONAL): no store count, no "#n"
DRAG_SOON_SHOW = "{title} → Soon · with its show"     # Kura-SO: once saved in its show's episode order (never "#n")
DRAG_GOAL = "{title} moved to Goal · its cards keep their place"
# FRICTION-WINDOW L5 (54 b, Sonic 2026-12-18 "I would streamline this"): *✓ {title} finished*, its cards kept; one
# button, *⏸ Leave its cards out* — none, and no cards line, when the title has no cards (a New arrivals title)
DRAG_FINISHED = "✓ {title} finished"
DRAG_TAKE_OUT = "⏸ " + FIN_MENU["cards-out"][0]              # IK-1: Finished's ⋯ words, one name for one action
PICKS_TAKE_OUT = "⏸ Leave their cards out"                   # (many picks: PROVISIONAL)
# P4.1 L2 (TF fix 10, IK #6)
DRAG_TAKE_OUT_TIP = "Its new cards: suspended in Anki and tagged, never deleted. Undo brings them back."
DRAG_TAKEN_OUT = "{title}: its new cards are out of your order"
ANKI_WAIT_GENERATE_FAILED = "Generate didn't finish, so Anki wasn't changed: {message}"   # finish-pending: its press
ANKI_WAIT_GENERATE_STOPPED = "Generate was stopped, so Anki wasn't changed"     # ... a Generate stopped from the bar
ANKI_WAIT_TIP = "Anki moves once its new order is ready"   # FP-1 (PROVISIONAL): the bar's arc, hovered — a finish
# moves Anki in seconds (Haya-FN), a Put back after its Generate waits for one: words true for both
# FRICTION-WINDOW L3 (PROVISIONAL): while the automatic Generate is on (D29) it counts them by itself, in seconds
DRAG_ADDED = "Added {name} at #{n} · counted in a moment"
DRAG_ADDED_N = "Added {count} files at #{n} · counted in a moment"
DRAG_ADDED_LATER = "Added {name} at #{n} · analysed on the next Generate"          # ... automation off
DRAG_ADDED_N_LATER = "Added {count} files at #{n} · analysed on the next Generate"
DRAG_GONE = "That item was removed"
DRAG_REFUSED = "Your library can't be saved right now: {reason}"
# W3.2 P0: a language switch, and a library that couldn't be opened
SWITCHING = "Switching to {name}… Nothing can be moved until its library is open"
MOVE_NOT_SAVED = "That change wasn't saved: try it again"
LIBRARY_NOT_OPENED = "Your library couldn't be opened. Send it in with Report a problem: it carries the logs"
DONE_NEXT = "✓ {title} {ep} watched · next: {next}"
DONE_ONE = "✓ {title} {ep} watched"
DONE_MANY = "✓ {title}: {n} marked watched"        # a7: ⋯'s mark-many, one toast, one Undo
DONE_MANY_LEFT = "✓ {title}: {n} marked watched — their words left your list."   # ... W-1's first mark (DONE_LEFT)
DONE_UNDONE = "{title} {ep} marked not watched"
# UPDATE-START (3.0.21, PROVISIONAL): a title's last Done on the first screen's cache — the mark saved at once; whether it
# finishes, joins its next part or asks is told once your library is read (Goal, New arrivals and Finished aren't yet)
DONE_UPDATING = "{text} · updating your library…"
DONE_UPDATING_ALONE = "Updating your library… {title} follows once it's read"
# --- W-1 (Sonic 2026-10-22, Q4): while *Keep studying watched episodes* is off — the first mark (once per library), the
# un-mark
DONE_LEFT = "✓ {ep} watched — its words left your list."
DONE_KEEP = "Keep studying them"
DONE_KEEP_TIP = "Turns on Keep studying watched episodes · Undo turns it off"     # UXDEBT-WINDOW 11 (PROVISIONAL)
DONE_KEPT = "✓ Keep studying watched episodes · on"                                 # its toast (PROVISIONAL)
DONE_UNDONE_BACK = "{ep} not watched — its words are back."
# --- end W-1
# Surasura's star ask (Sonic 2026-10-31; `app/qt/star_ask.py`): once, ever, when cards from your own show first land
STAR_ASK = "Surasura is free and made by one person. A ⭐ on GitHub helps other learners find it."
STAR_ASK_STAR = "⭐ Star Surasura on GitHub"
STAR_ASK_STAR_TIP = "Opens Surasura's GitHub page in your browser"
STAR_ASK_NOT_NOW = "Not now"
STAR_ASK_NOT_NOW_TIP = "Closes this; it isn't asked again"
DONE_ALL = "✓ All {n} watched — finished with it?"
DONE_ALL_ONE = "✓ Watched it — finished with it?"                 # Fresh-U row 5: one file, never "All 1 watched"
DONE_ALL_ONE_WHY = "✓ Watched it · {why} — finished with it?"
DONE_ASK = " — finished with it?"                                 # … every offer ends so; W-1's first mark says why
DONE_ASK_LEFT = " — its words left your list. Finished with it?"  # … the next rows' counts rise
# 3.0.1 item 5 (AA-3, PROVISIONAL): why AniList held a show back from finishing by itself
DONE_ALL_WHY = "✓ All {n} watched · {why} — finished with it?"
DONE_WHY_AIRING = "Still airing (AniList)"
DONE_WHY_MORE = "AniList lists {n} episodes; you have up to {m}"
DONE_WHY_ASKING = "Still asking AniList whether it's airing"     # alpha 9 #JNFJ8Q: no answer yet
DONE_MOVE_FINISHED = "Move to Finished"
DONE_MOVE_FINISHED_TIP = "Move it to Finished: a record of what you've worked through"
# L6.3: what the last file's Done does by itself (its toast's Undo takes it back; the ✓ stays)
DONE_FINISHED = DRAG_FINISHED                      # (the same toast: FRICTION-WINDOW L5)
DONE_JOINED = "✓ Joined to {line}"                 # a split's part, onto its next part in Current
DONE_CAME_UP = "✓ {line} came up from Goal"        # its next part, up from Goal after it
# Help cards (spec §5.2): the *Why?* of a toast for what Surasura did more than the press said — fixed rules, no time
WHY_DONE = {
    "finish": "Last episode watched: the show moves to Finished. Its cards stay.",
    # UXDEBT-WINDOW row 4: the Why? says what the toast says — *Leave them out*'s, and a title with no cards' (L5)
    "finish_out": "Last episode watched: the show moves to Finished. Its new cards leave your order.",
    "finish_bare": "Last episode watched: the show moves to Finished.",
    "joined": "A watched part of a split show joins its next part.",
    "came_up": "Its next part comes up from Goal after it",
}
WHY_MINES = "Above your top-cards line, so its cards are made by themselves."
WHY_NOTICE = "Another program (hato, a downloader) added these while Surasura was closed."
# --- LM11b G5: one show of a group all watched, the group's other shows not yet (GW-2 ⭐ A)
DONE_SHOW_IN_GROUP = "✓ {show}: all {n} watched — finished with it?"
DONE_MOVE_SHOW_FINISHED = "Move {show} to Finished"
DONE_MOVE_SHOW_FINISHED_TIP = "Move {show}'s {n} files to Finished\n• The group keeps the rest."
# --- end LM11b G5
MENU_NAME = "What you can do with {title}"
MENU_ITEMS = {
    "up-next": ("Up next", "Make it the next thing you watch or read"),
    "soon": ("Soon", "Move it to Soon: next in line in Current, after what's at its top"),
    "goal": ("Goal", "Move it to Goal: someday, in no order"),
    "finished": ("Finished", "Move it to Finished: you're done with it"),
    "journey": ("See it in your journey", "Open your journey"),                     # JO-2: short
}
MENU_REFUSED_TIP = "Your library can't be saved right now: {reason}"
ROWS_SAVING = "saving…"
# --- W3.2 Q1: New arrivals — the header's inset and its tray (app/qt/arrivals.py) ---------------------------------- #
ARRIVALS = "New arrivals"
ARRIVALS_NAME = "New arrivals · {n} files"
ARRIVALS_NAME_ONE = "New arrivals · 1 file"
ARRIVALS_TIP = "New arrivals: {n} files waiting.\n• Open the tray to place them."
ARRIVALS_TIP_ONE = "New arrivals: 1 file waiting.\n• Open the tray to place it."
# alpha 4 (Mattias #8, A4K-6): the tray's foot — new files a look left out because they match files he removed
ARRIVALS_KEPT_OUT = "{n:,} files you removed earlier were left out"
ARRIVALS_KEPT_OUT_ONE = "A file you removed earlier was left out"
ARRIVALS_KEPT_OUT_TIP = "Copies of files you removed stay out.\n• Bring back restores them."
ARRIVALS_KEPT_OUT_NAME = "{arrivals} · {line}"                     # the inset's accessible name, while no arrival waits
ARRIVALS_KEPT_OUT_INSET_TIP = "{line}\n• Open the tray to bring them back"     # the inset, while no arrival waits
ARRIVALS_BRING_BACK = "Bring back"
ARRIVALS_BRING_BACK_NAME = "Bring back what you removed"
ARRIVALS_BRING_BACK_TIP = "Put back the files you removed\n• Undo removes them again."
ARRIVALS_BROUGHT_BACK = "The files you removed are back in your library"
TRAY_NAME = "New arrivals: what came in, newest first"
TRAY_CLOSE = "✕"
TRAY_CLOSE_NAME = "Close"
TRAY_CLOSE_TIP = "Close the tray (Esc, Back or a click outside close it too)"
TRAY_ALL_FINISHED = "✓ All to Finished"
TRAY_ALL_FINISHED_TIP = "Record every watched arrival as finished"     # (an arrival has no cards: L5, no choice)
TRAY_ALL_TITLES = "{n} watched titles"
TRAY_MINE_TOO = "Mine them too"
TRAY_MINE_TOO_TIP = "Make cards from the already-watched arrivals as well"
TRAY_ICON = {
    "top": ("Top", "Top · Add to the top of Current, the next thing you watch or read\n• An episode of a show "
                   "already there joins it in episode order"),           # Kura-EO (PROVISIONAL)
    "finished": ("Finished", "Finished · Record it as finished: you've watched it already"),
}
TRAY_MORE_TIP = "More · Place it elsewhere, open its folder, or remove it"
TRAY_MENU_NAME = "Where {title} goes"
TRAY_MENU = {
    "top": ("Top of Current", "The top of Current: the next thing you watch or read. An episode of a show already "
                              "there joins it in episode order"),             # Kura-EO (PROVISIONAL)
    "soon": ("Soon", "Soon: next in line in Current, after what's at its top"),
    "goal": ("Goal", "Goal: someday, in no order"),
    "finished": ("Finished", "Record it as finished: you've watched it already"),
    "folder": ("Open its folder", "Show its files in Explorer"),
    "remove": ("Remove…", "Send its files to the trash (kept 30 days)\n• Undo puts them back"),
}
# Kura-AB5 (Sonic's yes, 11-20 report; PROVISIONAL words): a new version of a book here (the same folder and title)
#   Kura-AB6 (Sonic 2026-11-20: keep the Finished parts and their dates, replace only the unread; PROVISIONAL words):
#   the tip is TRAY_REPLACE[1] with {gone} (TRAY_REPLACE_GONE) and {kept} (TRAY_REPLACE_KEPT, "" when none) filled
TRAY_REPLACE = ("Replace 「{old}」", "A new version of 「{old}」: it takes its name, its place and its audiobook"
                                     "{gone}{kept}\n• Undo puts it all back")
TRAY_REPLACE_GONE = {1: "\n• The old one's unread part goes to Removed for 30 days",
                     0: "\n• The old one's {n} unread parts go to Removed for 30 days"}
TRAY_REPLACE_KEPT = {1: "\n• The part you've read (Finished or ✓ Done) stays as it is, its date too",
                     0: "\n• The {n} parts you've read (Finished or ✓ Done) stay as they are, their dates too"}
TRAY_REPLACED = "The new version is 「{old}」 now · the old one's unread parts are in Removed for 30 days"
TRAY_SORT_ALL = "Sort them all…"            # Mado-O: the sort screen, New arrivals' full view
TRAY_SORT_ALL_TIP = ("Every new title large, one at a time: Current, Soon, Goal, Finished or Remove, by a key each.\n"
                     "• Anything you don't sort stays here")
TRAY_PLACED = {
    "top": "{title} is at the top of Current",
    "soon": "{title} → Soon",
    "goal": "{title} moved to Goal",
}
# Kura-EO (PROVISIONAL): *Top* when part of its show is in Current already — it joins the show in episode order there
# (`Store._into_show`), so "at the top" would be wrong
TRAY_PLACED_WITH_SHOW = "{title} is in Current with its show"
TRAY_REMOVE_TITLE = "Remove {title}?"
TRAY_REMOVE_BODY = "Its {n} files go to the trash, kept there for 30 days. Undo puts them back."
TRAY_REMOVE_BODY_ONE = "Its file goes to the trash, kept there for 30 days. Undo puts it back."
TRAY_REMOVE_YES = "Remove {n} files"
TRAY_REMOVE_YES_ONE = "Remove 1 file"
TRAY_REMOVE_YES_TIP = "Trash them. Undo on the next message brings them back."
TRAY_REMOVED = "{title} is in Removed for 30 days"
TRAY_NO_FOLDER = "Couldn't open its folder: {path}"
TRAY_NUMBER_NONE = "—"
TRAY_NUMBER_UNIT = "new / {unit}"
# --- end W3.2 Q1
# --- A4: the tray's picks (Ctrl / Shift+click, Ctrl+A) and its groups' All to Soon / All to Goal ------------------ #
TRAY_ALL_SOON = "All to Soon"
TRAY_ALL_SOON_TIP = "Move this group's arrivals to Soon.\n• Undo puts them back"
TRAY_ALL_GOAL = "All to Goal"
TRAY_ALL_GOAL_TIP = "Move this group's arrivals to Goal\n• Undo puts them back"
TRAY_LOADING = "Loading…"                              # IK-6: a big tray's rows still coming in
TRAY_LOADING_TIP = "Arrivals are loading into the list; the first are here."
TRAY_TITLES = "{n} titles"                            # the picks or a group, named in a toast or a drag
TRAY_PICKS_MENU_NAME = "What you can do with the {n} picked"
TRAY_PICKS_MENU = {
    "top": ("Up next", "Put all {n} at the top of Current, in the tray's order\n• Episodes of a show already "
                       "there join it in episode order"),                     # Kura-SO
    "soon": ("Soon", "Move all {n} to Soon, in the tray's order"),
    "goal": ("Goal", "Move all {n} to Goal"),
    "finished": ("Finished", "Record all {n} as finished: you've watched them already"),
    "remove": ("Remove…", "Send all {n} to the trash (kept 30 days; Undo puts them back). Asks first"),
}
# --- end A4
# --- W3.2 Q2: Goal's sheet (goal_sheet.py) ------------------------------------------------------------------------ #
GOAL_SHEET_NAME = "Goal: everything you'll get to someday"
GOAL_SHEET_CLOSE = "✕"
GOAL_SHEET_CLOSE_NAME = "Close Goal"
GOAL_SHEET_CLOSE_TIP = "Close Goal (Esc, or click anywhere outside it)"
GOAL_TILE_MORE = "⋯"
GOAL_TILE_MORE_NAME = "What you can do with {title}"
GOAL_TILE_MORE_TIP = "What you can do with {title}: move, open its folder, remove (Enter)."
GOAL_MENU_ITEMS = {
    # Kura-SO (train 44's keeper, note 4): the top unless its show is there — then in episode order
    "top": ("Move to the top", "Bring {first} up to the top of Current; the rest stays in Goal\n• An episode "
                               "of a show already there joins it in episode order"),
    "top-all": ("Move to the top", "Bring it up to the top of Current\n• An episode of a show already there "
                                   "joins it in episode order"),
    "soon": ("Move to Soon", "Bring {first} up to the top of Soon; the rest stays in Goal\n• An episode of a "
                             "show already there joins it in episode order"),
    "soon-all": ("Move to Soon", "Bring it up to the top of Soon\n• An episode of a show already there joins "
                                 "it in episode order"),
    "finished": ("Move to Finished", "Move all of it to Finished: you're done with it"),
    "folder": ("Open its folder", "Show its files in File Explorer"),
    "remove": ("Remove…", "Send its {n} files to the trash (kept 30 days)\n• Undo puts them back"),
}
GOAL_UP = "{title} {first} moved up from Goal · #{n} · the rest stays in Goal"
GOAL_UP_ALL = "{title} moved up from Goal · #{n}"
# Kura-EO (PROVISIONAL): the same, once saved, when the store put it in its show's episode order (never "#1")
GOAL_UP_SHOW = "{title} {first} moved up from Goal · in Current with its show · the rest stays in Goal"
GOAL_UP_ALL_SHOW = "{title} moved up from Goal · in Current with its show"
GOAL_SOON = "{title} {first} → Soon · #{n} · the rest stays in Goal"
GOAL_SOON_ALL = "{title} → Soon · #{n}"
# Kura-SO (train 44's keeper, note 3): the same, once saved, when the store put it in its show's episode order there
GOAL_SOON_SHOW = "{title} {first} → Soon · with its show · the rest stays in Goal"
GOAL_SOON_ALL_SHOW = "{title} → Soon · with its show"
GOAL_REMOVED = "{title} is in Removed for 30 days · {n} files"
GOAL_REMOVED_ONE = "{title} is in Removed for 30 days"
GOAL_FOLDER_FAILED = "Couldn't open the folder of {title}"
# --- end W3.2 Q2

# --- W3.4: the ported windows — the base (windows.py, confirm.py) and row 1 (the frequency lists, the sentence
# dictionary). The Settings tab lists the ported windows' doors until W3.3 / W3.2 give each its row (IK-16).
SECONDARY_TITLE = "{name} — Surasura"
WINDOW_STATUS_NAME = "What this window is doing"
LAUNCHERS_NAME = "Windows that open from here until their Settings rows arrive"
OPEN_FAILED = "{name} couldn't open: {why}"
CONFIRM_NO = "Cancel"
CONFIRM_NO_TIP = "Leave everything as it is (Esc does the same)"

# The Stats tab (Sonic's feature 1, 2026-12-13; a main tab after the user's mock, 2026-12-17): read only
STATS_SECTIONS = {"overview": "Overview", "media": "Media", "hours": "Hours",
                  "words": "Words & cards", "piyo": "Piyo",
                  "achievements": "Achievements", "jlpt": "JLPT"}                # the side menu, in order
STATS_SECTIONS_NAME = "Stats sections"
STATS_READING = "Reading your stats…"
STATS_READ_FAILED = "Your stats couldn't be read: {why}"
STATS_YOUR = "Your {language}"
STATS_SINCE = "Your {language}, since {since}"
STATS_HERO = "You know {pct} % of the words in what you're watching now"
STATS_HERO_NONE = "Generate what's in Current to see how much of it you know"
STATS_KNOWN = "Known words"
STATS_GAIN = "+{n} this month"
STATS_HOURS = "Hours watched"
STATS_HOURS_VALUE = "≈ {h:.1f} h"
STATS_PIYO = "Practice with Piyo"
STATS_DAYS = "{n} days"
STATS_DAY = "1 day"
STATS_ROUNDS = ("{n} round", "{n} rounds")                    # (one, many): stats_parts.plural
STATS_PIYO_OFF = "Off"
STATS_CHART = "Known words over time"
STATS_CHART_TIP = "{month}: {n} words"
STATS_CHART_TIP_GAIN = "{month}: {n} words · +{gain}"
STATS_CHART_MARK = "{n} words"
STATS_CHART_EMPTY = "Your known words show here by month, once Surasura has their dates"
STATS_SPAN = "{first} – {last}"
# Media
STATS_MEDIA = "Media"
STATS_MEDIA_SUMMARY = ("{n} title · about {h} hours · {pct} % of words known on average",
                       "{n} titles · about {h} hours · {pct} % of words known on average")
STATS_MEDIA_SUMMARY_SHORT = ("{n} title · about {h} hours", "{n} titles · about {h} hours")
STATS_SORT = "Sort"
STATS_SORT_HELP = {
    "easiest": "Easiest to watch: fewest new words per episode, so short and gentle episodes come first even when the "
               "show as a whole is harder.",
    "known": "Most words known: the share of all its words you know. A long drama can rank high here and still bring "
             "many new words per episode.",
    "lines": "Most lines followed: the share of its lines where you know every word.",
    "hours": "Most hours: where your time went.",
    "cards": "Most cards: the titles your cards came from.",
    "recent": "Recently finished: Finished titles, newest first; the rest after.",
}
STATS_STATUS_TIP = "Shows only these titles"
STATS_STATUS_NAMES = {"current": "Current", "finished": "Finished", "goal": "Goal"}
STATS_KINDS = {"shows": "Shows", "films": "Films", "youtube": "YouTube", "reading": "Reading", "audio": "Audio",
               "other": "Other"}
STATS_UNITS = {"shows": ("episode", "ep"), "films": ("film", "film"), "youtube": ("video", "video"),
               "reading": ("chapter", "ch."), "audio": ("episode", "ep"), "other": ("episode", "ep")}
STATS_COLUMNS = ("Title", "Words you know", "Lines you follow", "New / episode", "Hours")
STATS_COLUMN_TIPS = ("The title, its kind and where it is", "Share of the words in it that you know, from your last "
                     "Generate", "Share of its lines where you know every word", "New words per episode, on average",
                     "Hours watched, about")
STATS_ROW_SUB = "{kind} · {status}"
STATS_PCT = "{pct} %"
STATS_NEW_PER = "{n} / {unit}"
STATS_HOURS_ABOUT = "≈ {h:.1f}"
STATS_NOTHING_MATCHES = "Nothing matches. Try another filter."
STATS_NO_TITLES = "No titles yet: add something to watch, then Generate."
STATS_DETAIL_NAME = "Selected title"
STATS_DETAIL_SUB = "{kind} · {n} {units}"
STATS_DETAIL_KNOWN = "words known"
STATS_DETAIL_CARDS = "cards made"
STATS_DETAIL_HOURS = "watched, about"
STATS_DETAIL_HOURS_VALUE = "{h:.1f} h"
STATS_DETAIL_EPS = "New words per {unit}"
STATS_DETAIL_EP_TIP = ("{unit} {i}: {n} new word", "{unit} {i}: {n} new words")
STATS_NOTE_FINISHED = "Finished. Its sentences still feed your cards."
STATS_NOTE_READY = "{n} {units} ready, every word learned: an easy evening."
STATS_NOTE_READY_ONE = "1 {unit} ready, every word learned: an easy evening."
STATS_NOTE_GENTLEST = ("The gentlest {unit} has {n} new word.", "The gentlest {unit} has {n} new words.")
STATS_NOTE_ZERO = "{n} {units} with no new words already."
STATS_NOTE_ZERO_ONE = "1 {unit} with no new words already."
STATS_NOTE_NONE = "Generate to see its new words per {unit}."
# Hours
STATS_ALL_TIME = "All time"
STATS_SINCE_SHORT = "since {since}"
STATS_IN_FINISHED = "In Finished"
STATS_PARTLY_TIP = "Its hours also count the finished episodes of {names}"     # FRICTION-WINDOW L6 (PROVISIONAL)
STATS_PARTLY_MORE = " + {n} more"
STATS_IN_CURRENT = "In Current"
STATS_N_TITLES = ("{n} title", "{n} titles")
STATS_N_TITLES_GOING = ("{n} title going", "{n} titles going")
STATS_A_MONTH = "A month, lately"
STATS_HOURS_BY_MONTH = "Hours per month"
STATS_HOURS_MONTH_TIP = "{month}: ≈ {h:.1f} h"
STATS_HOURS_YEAR = "These 12 months ≈ {h:.0f} h · your best month · {month}"
STATS_HOURS_UNDATED = "{line} · ≈ {h:.0f} h from before Surasura kept dates"
STATS_UNDATED_HOURS = "≈ {h:.0f} h from before Surasura kept dates"
STATS_FIN_REST = ("…and {n} more title, ≈ {h:.1f} h", "…and {n} more titles, ≈ {h:.1f} h together")
STATS_BY_KIND = "By kind"
STATS_HOURS_VALUE_ROW = "≈ {h:.1f} h"
# Words & cards
STATS_LINES = "Lines you follow"
STATS_LINES_SUB = "of lines in Current, every word known"
STATS_NEW_A_MONTH = "New words a month"
STATS_NEW_A_MONTH_VALUE = "≈ {n}"
STATS_CARDS_BY_MONTH = "Cards made per month"
STATS_CARDS_MONTH_TIP = ("{month}: {n} card", "{month}: {n} cards")
STATS_CARDS_YEAR = ("These 12 months {n} card", "These 12 months {n} cards")
STATS_CARD_SOURCES = "Where your cards came from"
STATS_CARDS_PER_HOUR = "cards per hour watched"
STATS_WORDS_PER_HOUR = "known words gained per hour watched"
STATS_CARDED = "of the words you gained had a card made by Surasura"
STATS_ABOUT = "≈ {v}"
# Piyo
STATS_PIYO_PILLS = {"full": "Full practice", "light": "Light exercises", "none": "Not used yet", "off": "Not kept"}
STATS_PIYO_PILL_TIP = "Worked out from the kinds of rounds Surasura keeps"
STATS_PIYO_OFF_TEXT = "Turn on keeping practice rounds in Settings, and your next rounds show here."
STATS_DAYS_SUB = "practise today to keep it"
STATS_ROUNDS_KEPT = "Rounds kept"
STATS_ANSWERS = "Answers"
STATS_LATELY_VALUE = "{right} of {of}"
STATS_CALENDAR = "Last five weeks"
STATS_WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
STATS_DAY_TIP = ("{day}: {n} answer", "{day}: {n} answers")
STATS_DAY_TIP_TODAY = ("Today: {n} answer", "Today: {n} answers")
STATS_DAY_NAME = "{weekday} {day} {month}"
STATS_SKILLS = "Piyo skills"
STATS_SKILL_NAMES = {"recognition": "Recognition", "reading": "Reading", "conversation": "Conversation",
                     "output": "Output", "writing": "Writing", "listening": "Listening"}
STATS_SKILL_LINE = "{skill}: level {level} of 5"
STATS_SKILL_WEEK = "{line} · {now} % right this week"
STATS_SKILL_WEEKS = "{line} · {now} % right this week, {then} % four weeks ago"
STATS_SKILL_NO_WEEK = "{line} · no answers this week yet"
STATS_WEEKLY = "Right answers per week"
STATS_WEEK_COLUMNS = ("Kind", "4 weeks ago", "3 weeks", "2 weeks", "This week")
STATS_KIND_NAMES = {"chat": "Chat", "reading": "Reading", "quiz": "Quiz", "recognize": "Recognize", "cloze": "Fill the gap",
                    "produce": "Say it", "write": "Writing", "passage": "Passage", "workout": "Workout",
                    "review": "Reviews", "dictation": "Dictation"}
STATS_WEEKLY_NONE = "Your right answers show here week by week."
STATS_TRIPS = "What trips you up"
STATS_TRIPS_N = "{n} mistakes"
STATS_TRIPS_ONE = "1 mistake"
STATS_TRIPS_NONE = "No mistakes kept in the last 90 days."

# The frequency lists (from the Tk Frequency List Manager)
FREQ_NAME = "Frequency lists"
FREQ_TIP = "Add or remove general frequency lists (CSV)."
FREQ_LIST_NAME = "Your frequency lists for this language"
FREQ_LIST_TIP = "General lists add a column: how common each word is elsewhere."
FREQ_EMPTY = "No frequency lists yet: get one, then add it"
FREQ_ADD = "Add…"
FREQ_ADD_TIP = "Add CSV frequency lists\n• A same-named list replaces the old one (kept in the trash)"
FREQ_REMOVE = "Remove…"
FREQ_REMOVE_TIP = "Remove the selected lists\n• They go to the trash folder: nothing is deleted"
FREQ_REMOVE_NONE_TIP = "Select a list to remove it"
FREQ_GET = "Get lists ↗"
FREQ_GET_TIP = "Open jiten.moe/other in your browser: frequency lists to download"
FREQ_GET_URL = "https://jiten.moe/other"
FREQ_CREDIT = "Credit to mattias ↗"
FREQ_CREDIT_TIP = "Open the page of mattias in your browser"
FREQ_CREDIT_URL = "https://github.com/mattias"
FREQ_PICK_TITLE = "Add frequency lists"
FREQ_PICK_FILTER = "CSV files (*.csv)"
FREQ_ADDED = "Added: {n}"
FREQ_KEPT = "the old {name} is in the trash folder"
FREQ_SAME = "{name} is this list already"
FREQ_ADD_FAILED = "{name} couldn't be added: {why}"
FREQ_REMOVE_ONE = "Remove {name}?"
FREQ_REMOVE_MANY = "Remove {n} frequency lists?"
FREQ_REMOVE_BODY_ONE = "It moves to the trash folder in User Files, never deleted. Your next Generate reads without it."
FREQ_REMOVE_BODY_MANY = ("They move to the trash folder in User Files, never deleted. Your next Generate reads without "
                         "them.")
FREQ_REMOVE_YES = "Remove"
FREQ_REMOVE_YES_TIP = "Move the lists to the trash folder"
FREQ_REMOVED = "Removed: {n}, kept in the trash folder"
FREQ_REMOVE_FAILED = "{name} couldn't be removed: {why}"
FREQ_READ_FAILED = "The lists couldn't be read: {why}"

# The sentence dictionary (from the Tk dashboard's export dialog)
DICT_NAME = "Sentence dictionary"
DICT_TIP = ("A Yomitan dictionary of up to 8 of the best sentences for every word in your library — hover a word in "
            "your browser to see them")
DICT_SOURCE = "Show where each sentence came from"
DICT_SOURCE_TIP = "Adds each sentence's file name. Off: hovering a sentence still shows it."
DICT_EXPORT = "Export…"
DICT_EXPORT_TIP = "Choose where to save the dictionary, then build it"
DICT_EXPORT_BUSY_TIP = "The dictionary is being built: its progress is in the bar"
DICT_SAVE_TITLE = "Save the sentence dictionary"
DICT_SAVE_FILTER = "Zip files (*.zip)"
DICT_CHECKING = "Looking at your library…"
DICT_EMPTY = "Add content to your library first: the dictionary is built from your own files"
DICT_JOB = "Building the sentence dictionary"
DICT_RUNNING = "Building {title}…"
DICT_READY = "{title} is ready. {summary}"
DICT_NOTE = "In Yomitan: Settings → Dictionaries → Import. Delete an older one there first."
DICT_NOTE_TIP = "Import {file}\n• Delete an older same-named dictionary in Yomitan first."
DICT_FAILED = "The dictionary couldn't be made: the log says why"
DICT_STOPPED = "Stopped: nothing was made"
DICT_WAITING_FOR = "Waiting its turn: {what} runs first, then the dictionary builds"
DICT_WAITING = "Waiting to start: {reason}"
DICT_REPLACE_ONE = "Replace {name}?"
DICT_REPLACE_BODY = "A file with that name is there already. The new dictionary takes its place."
DICT_REPLACE_YES = "Replace"
DICT_REPLACE_YES_TIP = "Build the dictionary over the file that is there"
DICT_OPEN_FOLDER = "Open folder"
DICT_OPEN_FOLDER_TIP = "Open the folder the dictionary was saved in"
DICT_OPEN_LOG = "Open the log"
DICT_OPEN_LOG_TIP = "Open the export's log: it says why it stopped"

# --- W3.4 row 6: 順 Junban (+ Put Anki back) — the doors on the Settings tab's list (until W3.3 gives them rows)
JUNBAN_DOOR = "順 Junban"
JUNBAN_DOOR_TIP = "Reorder Anki's new cards to learn order: preview, then Reorder. Needs Anki."
PUT_BACK_DOOR = "Put Anki back…"
PUT_BACK_DOOR_TIP = ("Put Anki's new cards back the way they were before Surasura changed them. Asks first, with the "
                     "counts. Needs Anki open.")

# --- W3.4 row 5: Backfill (its door; the window's own words are Junban's: modules/junban/qt_strings.py)
BACKFILL_DOOR = "Anki Backfill"
BACKFILL_DOOR_TIP = "Fill fields on your Anki cards from Surasura: パターン and 例文"
# --- W3.4 row 2: the known-word importers (.apkg, Migaku, Jiten) and Extract (app/qt/importers.py) ---------------- #
IMPORTERS_LAUNCH_APKG = "Known words from a deck…"
IMPORTERS_LAUNCH_APKG_TIP = "Words in one field of an .apkg become known.\n• Offline: every note."
IMPORTERS_LAUNCH_MIGAKU = "Migaku or a list…"
IMPORTERS_LAUNCH_MIGAKU_TIP = "Add or replace your known words from Migaku's export or a list of words"
IMPORTERS_LAUNCH_JITEN = "Jiten…"
IMPORTERS_LAUNCH_JITEN_TIP = "Replace your known words with your Jiten account's (Japanese only)"
IMPORTERS_LAUNCH_EXTRACT = "Extract…"
IMPORTERS_LAUNCH_EXTRACT_TIP = "Split an EPUB, text, subtitle file or deck into parts."
IMPORTERS_LOG = "Open the log"
IMPORTERS_LOG_TIP = "Open what the last run printed, line by line"
IMPORTERS_BUSY = "Working… (it carries on if you close this window)"
IMPORTERS_WAITING_FOR = "Waiting its turn: {what} runs first"
IMPORTERS_WAITING = "Waiting to start: {reason}"
IMPORTERS_FAILED = "That didn't work: {why}"
IMPORTERS_FAILED_PLAIN = "That didn't work. Open the log to see why"
IMPORTERS_READ_FAILED = "That file couldn't be read: {why}"
KNOWN_CHANGED = "Your known words changed since you said yes, so nothing was changed: here are the numbers now"
KNOWN_UNREADABLE = ("Your known words file can't be read, so nothing is replaced: fix it, or put a backup from its "
                    "trash folder back first")

# .apkg known words
APKG_NAME = "Known words from a deck"
APKG_LINE = "Every word in the field you choose becomes a known word"
APKG_FILE_NAME = "The deck file"
APKG_FILE_HINT = "An exported Anki deck (.apkg)"
APKG_BROWSE = "Choose a deck…"
APKG_BROWSE_TIP = "Choose an exported Anki deck (.apkg) to read."
APKG_PICK_TITLE = "Choose an Anki deck"
APKG_PICK_FILTER = "Anki decks (*.apkg);;All files (*.*)"
APKG_FIELD_NAME = "The field whose words become known"
APKG_PREVIEW_NAME = "The first notes of that field"
APKG_EVERY_NOTE = "Imports every note in the file. To import only studied cards, use Sync now in Anki known words."
APKG_IMPORT = "Import"
APKG_IMPORT_TIP = "Add the chosen field's words to your known words. Ignored stay ignored."
APKG_READING = "Reading the deck…"
APKG_READ = "{notes:,} notes · {fields} fields"
APKG_NOT_A_DECK = "Choose an .apkg file: an Anki deck you exported"
APKG_ASK_TITLE = "Add these words to your known words ({language})?"
APKG_ASK_BODY = ("Every word in the “{field}” field of all {notes:,} notes becomes a known word, studied or not — words "
                 "you are still learning too. Words you know stay as they are; ignored words stay ignored. Your list "
                 "is backed up first.")
APKG_ASK_YES = "Add the words"
APKG_ASK_YES_TIP = "Read the deck and add its words to your known words"
APKG_DONE = "Added {added:,} new words and marked {raised:,} known · {total:,} words in your list"
APKG_NOTHING = "No new words: your known words are as they were"

# Migaku or a list (MIGAKU-LIST, 2026-12-04: one import reads either; every word below the console line PROVISIONAL)
MIGAKU_NAME = "Known words from Migaku or a list"
MIGAKU_STEP1 = "1  In Migaku's browser, open the console (F12), paste this and press Enter:"
MIGAKU_CODE_NAME = "The line that downloads Migaku's database"
MIGAKU_COPY = "Copy"
MIGAKU_COPY_TIP = "Copy the line, paste it in the browser console (F12), press Enter."
MIGAKU_COPIED = "Copied: paste it into the console (F12) and press Enter"
MIGAKU_STEP2 = "2  Import the downloaded .db file, or a list of words (.txt, .csv):"
MIGAKU_FIND = "Find it for me"
MIGAKU_FIND_TIP = "Look for Migaku's export among the 3 newest .db files in Downloads."
MIGAKU_CHOOSE = "Choose a file…"
MIGAKU_CHOOSE_TIP = "Choose Migaku's export (.db) or a list: one word a line, or a CSV column"
MIGAKU_PICK_TITLE = "Choose Migaku's export or a list of words"
MIGAKU_PICK_FILTER = "Migaku exports and word lists (*.db *.txt *.csv *.tsv);;All files (*.*)"
MIGAKU_LOOKING = "Looking in Downloads…"
MIGAKU_NO_DB = "No .db files in your Downloads folder"
MIGAKU_NOT_MIGAKU = "Found .db files, but none is a Migaku export (no word list in it)"
MIGAKU_NOT_A_DB = "That file isn't a Migaku export (no word list in it)"
MIGAKU_EMPTY = "That export has no words for this language: nothing to import"
LIST_EMPTY = "No words for this language in that file: nothing to import"
MIGAKU_SAVED = "%Y-%m-%d %H:%M"                 # the export's time, as its question shows it
MIGAKU_SAVED_UNKNOWN = "?"
# A replace's lines (one, many), each said only when there are any: past Graduates' words kept; the words ignored in
# Migaku it drops (every replace is a clean slate from its source; only Migaku writes ignored words, the Ignore list
# file is never touched). IGNORED_BACK is the one wording of all three replaces: Anki's lines below are made from it.
KEPT_GRADUATED = ("{n:,} word from past Graduates kept", "{n:,} words from past Graduates kept")
IGNORED_BACK = ("{n:,} word you ignored in Migaku is no longer ignored (the backup keeps it)",
                "{n:,} words you ignored in Migaku are no longer ignored (the backup keeps them)")
# How the export splits (MIGAKU-KNOWN, 2026-12-04: only Migaku's Known words count), each part said only when there are
# any; MIGAKU_KNOWN_ONLY follows when some words are still learning or on a card (an earlier import counted the carded
# ones known, so importing again corrects that list).
MIGAKU_SPLIT = "In Migaku: {known:,} known"
MIGAKU_SPLIT_LEARNING = " · {n:,} still learning or on a card (not counted)"
MIGAKU_SPLIT_DELETED = " · {n:,} deleted (skipped)"
MIGAKU_SPLIT_LEFT_OUT = (" · {n:,} sentence (left out)", " · {n:,} sentences (left out)")
MIGAKU_KNOWN_ONLY = "Only Migaku's Known words count as known: importing again corrects a list an earlier import made."
MIGAKU_KNOWN_ONLY_CHOICE = "Only Migaku's Known words count as known: a replace corrects a list an earlier import made."
# A list's split: its words, and the lines left out (a sentence, or no Japanese / Chinese word: a list's notes)
LIST_SPLIT = ("In the list: {known:,} word", "In the list: {known:,} words")
LIST_SPLIT_LEFT_OUT = (" · {n:,} line left out (a sentence, or not a word)",
                       " · {n:,} lines left out (sentences, or not words)")
# No known words yet: nothing to choose, it imports (Sonic 2026-12-04)
IMPORT_FIRST_TITLE = "Import {n:,} known words ({language})?"
IMPORT_FIRST_BODY = "{file} · saved {time}{split}\nKnown words: {now:,} → {after:,}.{kept}"
IMPORT_FIRST_YES = "Import"
IMPORT_FIRST_YES_TIP = "Make these your known words."
# Known words already there: add (the default) or replace, the tick choosing replace (Sonic 2026-12-04: ask only then)
KNOWN_ASK_TITLE = "Add to your known words ({language}), or replace them?"
KNOWN_ASK_BODY = ("{file} · saved {time}{split}\n"
                  "Add: known words {now:,} → {added:,}. Every word you know stays.\n"
                  "Replace: known words {now:,} → {after:,}: words from Anki, Jiten or earlier imports that this file "
                  "doesn't have are removed.{kept}\n"
                  "Your current list is backed up first.")
KNOWN_ASK_ADD = "Add to known words"
KNOWN_ASK_ADD_TIP = "Add these words to your known words; your list is backed up."
KNOWN_ASK_REPLACE = "Replace my known words instead"
KNOWN_ASK_REPLACE_TIP = "Your known words become this file's alone; your list is backed up first."
KNOWN_ADDED = "Words added to your known words · the old list is backed up in the trash folder"
MIGAKU_ASK_YES = "Replace known words"
MIGAKU_ASK_YES_TIP = "Replace your known words with this file's; your list is backed up."
MIGAKU_DONE = "Known words replaced · the old list is backed up in the trash folder"

# Jiten
JITEN_NAME = "Known words from Jiten"
JITEN_KEY_NAME = "Your Jiten API key"
JITEN_KEY_HINT = "Paste your Jiten API key"
JITEN_GET_KEY = "Get a key ↗"
JITEN_GET_KEY_TIP = "Open jiten.moe API settings\n• Copy your key, paste it here."
JITEN_SHOW = "Show"
JITEN_SHOW_TIP = "Show the key as you type it (it's never saved)"
JITEN_IMPORT = "Import"
JITEN_IMPORT_TIP = "Fetch your Jiten words first, then decide\n• Nothing changes until you confirm."
JITEN_CREDIT = "Credit to mattias"
JITEN_CREDIT_TIP = "Open mattias's GitHub page in your browser"
JITEN_NO_KEY = "Paste your API key first"
JITEN_JAPANESE_ONLY = "Jiten holds Japanese words only: switch to Japanese to import"
JITEN_FETCHING = "Fetching your Jiten words…"
JITEN_ASK_TITLE = "Replace your known words with Jiten's?"
JITEN_ASK_BODY = ("Known words: {now:,} → {after:,}.{kept}\n"
                  "Words from Anki, Migaku or earlier imports that Jiten doesn't have are removed. Your current list "
                  "is backed up first.")
JITEN_ASK_YES = "Replace known words"
JITEN_ASK_YES_TIP = "Replace your known words with Jiten's; your list is backed up."
JITEN_EMPTY = "Jiten returned no words: nothing to import"
JITEN_DONE = "Known words replaced with Jiten's · the old list is backed up in the trash folder"
JITEN_URL = "https://jiten.moe/settings/api"
JITEN_CREDIT_URL = "https://github.com/mattias"

# Extract
EXTRACT_NAME = "Extract"
EXTRACT_FILE_NAME = "The file to extract"
EXTRACT_FILE_HINT = "An EPUB, a manga's .mokuro, a text or subtitle file, or an Anki deck"
EXTRACT_BROWSE = "Choose a file…"
EXTRACT_BROWSE_TIP = "Choose an EPUB, a manga's .mokuro, a text or subtitle file, or an .apkg deck."
EXTRACT_PICK_TITLE = "Choose a file to extract"
EXTRACT_PICK_FILTER = ("Supported files (*.epub *.mokuro *.txt *.md *.srt *.ass *.ssa *.apkg);;Anki decks (*.apkg);;"
                       "EPUB files (*.epub);;Manga text (*.mokuro);;Text files (*.txt *.md);;Subtitle files (*.srt *.ass *.ssa);;"
                       "All files (*.*)")
EXTRACT_OUT_NAME = "The new folder's name"
EXTRACT_OUT_HINT = "Name of the new folder"
EXTRACT_BY_LENGTH = "By length"
EXTRACT_BY_LENGTH_TIP = "Parts of about this many characters, each ended at a sentence's end"
EXTRACT_BY_PATTERN = "By pattern"
EXTRACT_BY_PATTERN_TIP = "A new part starts wherever this pattern (a regular expression) matches"
EXTRACT_VALUE_NAME = "The length, or the pattern"
EXTRACT_GROUP = "Group output into parts"
EXTRACT_GROUP_TIP = "Put the parts into this many folders inside the new one"
EXTRACT_PARTS_NAME = "How many folders"
EXTRACT_FIELD_NAME = "The field holding the sentences"
EXTRACT_PREVIEW_NAME = "The first notes of that field"
EXTRACT_DECK_LINE = "Only a deck of 100 % immersion content"
EXTRACT_UNDERSTAND = "I understand"
EXTRACT_UNDERSTAND_TIP = "Use an Anki deck only if it is all immersion content."
EXTRACT_SECTION_NAME = "The section the parts go to"
EXTRACT_SECTION_LINE = "The parts go into Current unless you pick another section"     # a7 (DIAGNOSIS 2)
EXTRACT_SECTIONS = {"now": "Current", "soon": "Soon", "goal": "Goal"}
EXTRACT_GO = "Extract"
EXTRACT_GO_TIP = "Split the file into parts and add them to the chosen section"
EXTRACT_CHECKING = "Checking the name…"
EXTRACT_BAD_NAME = "That name can't be a folder's name: try another"
EXTRACT_TAKEN = "“{name}” is taken in your library, so nothing would be replaced: “{proposal}” is filled in"
# Kantan-B4 (Mattias 2026-11-12: a removed book added again said only "taken"; words PROVISIONAL): what he adds is a
# title in Removed (by its name or its bytes) → Put back (the Removed list's command, with its Undo) or Add as new
EXTRACT_IN_REMOVED = "「{title}」 is in Removed ({left})"
EXTRACT_IN_REMOVED_TAKEN = "「{title}」 is in Removed ({left}) · its name is taken too: “{proposal}” is filled in"
EXTRACT_PUT_BACK = "Put back"
EXTRACT_PUT_BACK_TIP = "Put 「{title}」 back with its progress.\n• Undo returns it to Removed."
EXTRACT_ADD_NEW = "Add as new"
EXTRACT_ADD_NEW_TIP = "Add as a new title\n• The removed one stays in Removed."
EXTRACT_ADD_NEW_FREE_TIP = "Add as a new title “{name}”.\n• The removed one stays in Removed as “{proposal}”"
EXTRACT_PUT_BACK_DONE = "「{title}」 is back in your library"
EXTRACT_PUT_BACK_FAILED = "「{title}」 wasn't put back: open 🗑 Removed… in Settings › Library › Library folders"
EXTRACT_FREED = " · the removed one is “{freed}” in Removed"
EXTRACT_REMOVED_GONE = "“{name}” was a title you removed; its files have left Removed since"
EXTRACT_PUTTING_BACK = "Putting 「{title}」 back…"
EXTRACT_FREE_BUSY = "The removed 「{name}」 couldn't give up its name (a file of it open?): nothing was added · try again"
EXTRACT_FAULTS = {"length": "The length must be a whole number of at least 1",
                  "pattern": "The pattern isn't a usable regular expression",
                  "parts": "The number of folders must be a whole number of at least 1"}
EXTRACT_DONE = "Extracted {parts:,} parts into {section}: “{name}”"
EXTRACT_DONE_PROCESSED = "Extracted {parts:,} parts into Processed › {name}"
EXTRACT_PROCESSED_ONLY = ("Extracted {parts:,} parts into Processed › {name}: the library didn't take them, so "
                          "nothing was added to {section}")
EXTRACT_ALREADY = "Already in your library: “{title}” · the {parts:,} parts stay in Processed › {name}"   # SRC K3
EXTRACT_EMPTY = "No text was found in it: nothing was saved"

# --- W3.4 row 3: the Anki window (app/qt/anki_window.py; its rules in app/anki_window.py) ---------------------------
ANKI_NAME = "Anki known words"
ANKI_DOOR = "Anki known words"
ANKI_DOOR_TIP = "Read known words from studied Anki cards: decks, fields, Sync, Replace."
ANKI_LANGUAGES = {"ja": "Japanese", "zh": "Chinese"}
ANKI_HEADING_TIP = ("Sync adds the words from {language} cards you've studied; never removes.\n• Replace rebuilds "
                    "them (backed up first).")
ANKI_STATE_UNCHECKED = "● not checked yet"
ANKI_STATE_CHECKING = "● checking…"
ANKI_STATE_CONNECTED = "● connected"
ANKI_STATE_CLOSED = "● not connected"
ANKI_STATE_NAME = "Anki's state"
ANKI_STATE_TIP = "Anki is running."
ANKI_STATE_TIP_VERSION = "Anki is running (AnkiConnect {version})."
ANKI_CLOSED_LINE = "Anki isn't running."      # FRICTION-SETTINGS UXC 4 (PROVISIONAL): its ▶ Open Anki beside, the look by itself
ANKI_OPEN = "▶ Open Anki"
ANKI_OPEN_TIP = "Start Anki on your cards' profile; this window looks again by itself"
ANKI_OPEN_FAILED = "Anki couldn't be started from here: open it yourself, and this window looks again by itself."
ANKI_RECHECK = "⟳"
ANKI_RECHECK_NAME = "Check again"
ANKI_RECHECK_TIP = "Recheck Anki: running with AnkiConnect? Reload the deck list."
ANKI_BACKFILL = "Backfill cards…"
ANKI_BACKFILL_TIP = "Fill fields on your cards from Surasura"
ANKI_DECKS = "Decks"
ANKI_DECKS_TIP = "Words come from these decks and subdecks\n• ✕ or Delete removes one."
ANKI_NO_DECKS = "No decks chosen yet — add one below."
ANKI_STUDIED = "{n:,} studied"
ANKI_REMOVE = "✕"
ANKI_REMOVE_NAME = "Remove {deck}"
ANKI_REMOVE_TIP = "Remove {deck}: no longer read (known words stay known)."
ANKI_ADD = "Add a deck…"
ANKI_ADD_NONE = "No other decks"
ANKI_ADD_TIP = "Add another deck to read known words from"
ANKI_FIELD = "Word field"
ANKI_FIELD_AUTO = "Auto — first field"
ANKI_FIELD_TIP = "The field holding the word. Auto: each note type's first field."
ANKI_ALSO = "Also read"
ANKI_ALSO_NONE = "—"
ANKI_ALSO_TIP = "Optionally read a second field. Pick a word field first."
ANKI_RESOLVED = "{model} → {fields}"
ANKI_RESOLVED_JOIN = "   ·   "
ANKI_FIELDS_JOIN = " + "
ANKI_SKIPPED = "{model} → (no such field — skipped)"
ANKI_SENTENCES = ("This field holds sentences: every word in it counts as known. For the card's own word, choose "
                  "{field}.")                                       # a9r2: a word field holding sentences (⭐ lead)
ANKI_SENTENCES_PLAIN = ("This field holds sentences: every word in it counts as known. For the card's own word, choose "
                        "the field that holds it.")
# FRICTION-SETTINGS C4 (PROVISIONAL): the same two switches by the Settings page's names (`settings_strings.ROWS`)
ANKI_AUTO = "Keep in sync while Anki is open"
ANKI_AUTO_TIP = "Adds new known words by itself when Anki is open."
ANKI_GENERATE = "Re-generate when new words come in"
ANKI_GENERATE_TIP = "Re-generates by itself after new known words arrive."
ANKI_KNOWN = "known words"
ANKI_KNOWN_TIP = "Every word Surasura counts as known, from all your sources"
ANKI_TOTAL_NAME = "Known words"
ANKI_DELTA = {1: "+{n:,}", -1: "−{n:,}"}
ANKI_MOVED = {"up": "+{n:,} words", "up1": "+1 word", "same": "no change", "down": "−{n:,} words",
              "down1": "−1 word"}         # SYNC-PLUS-N (PROVISIONAL)


def moved_words(n):
    """How far a sync moved the known-words count (`anki_sync.moved_since_sync`), in words; "" with no number (None)."""
    if n is None:
        return ""
    key = "same" if not n else ("up" if n > 0 else "down") + ("1" if abs(n) == 1 else "")
    return ANKI_MOVED[key].format(n=abs(n))


ANKI_BACKLOG = {1: "{n:,} new card in your backlog", 0: "{n:,} new cards in your backlog"}
ANKI_BACKLOG_TIP = "New cards waiting in these decks, read each sync. 順 can reorder."
ANKI_AGO = {"now": "just now", "min": "{n} min ago", "h": "{n} h ago", "days": "{n} days ago", "day": "1 day ago"}
ANKI_LAST = "Last synced {ago}"
ANKI_PICKED = "Picked the decks you've studied cards in — remove any that aren't vocabulary, then press Sync now."
ANKI_APKG = "Import an .apkg instead…"
ANKI_APKG_TIP = "Offline: read an exported deck file. Imports every note, studied or not."
ANKI_RESTORE = "Restore previous…"
ANKI_RESTORE_TIP = "Put back the known words saved before your last Replace. Asks first."
ANKI_REPLACE = "Replace with Anki…"
ANKI_REPLACE_TIP = "Rebuild known words from Anki only. Backup first.\n• Asks first, with the numbers"
ANKI_SYNC = "Sync now"
ANKI_SYNC_TIP = "Add words from newly studied cards.\n• Shift-click: re-read every card."
ANKI_SYNCING = "Syncing…"
ANKI_REREADING = "Re-reading every card…"
ANKI_READING = "Reading Anki…"
ANKI_REPLACING = "Replacing…"
ANKI_RESTORING = "Restoring…"
ANKI_READING_BACKUP = "Reading your previous list…"
ANKI_SCOPE_FAILED = "Couldn't read your decks from Anki: {error}"
ANKI_UPDATE_WAITS = "An update is waiting to install, so Anki isn't read now: try again once it's installed or cancelled."
ANKI_SYNCED = "Synced just now · {moved} · {scanned:,} cards checked"
ANKI_REPLACED = "Replaced: {total:,} known words now — {anki:,} from Anki"
ANKI_REPLACED_GRADUATED = " · {graduated:,} from past Graduates"
ANKI_REPLACED_IGNORED = {1: " · " + IGNORED_BACK[0], 0: " · " + IGNORED_BACK[1]}
ANKI_RESTORED = "Restored your previous known words: {total:,} known"
ANKI_NOTHING_TO_RESTORE = "There is no previous list to restore."
ANKI_JOB_SYNC = "Syncing known words from Anki"
ANKI_JOB_DRY = "Reading Anki for Replace"
ANKI_JOB_REPLACE = "Replacing your known words with Anki's"
ANKI_JOB_RESTORE = "Restoring your previous known words"
ANKI_REPLACE_TITLE = "Replace your known words with Anki's?"
ANKI_REPLACE_AGAIN_TITLE = "Anki changed since you looked: replace with these numbers?"
# The Replace confirmation's body, a line each; the Graduates' and the ignored line only when there are any (IK-44).
ANKI_REPLACE_HEAD = "Known words: {now:,} → {after:,}"
ANKI_REPLACE_ANKI = "• {n:,} from Anki"
ANKI_REPLACE_GRADUATED = {1: "• 1 word from past Graduates kept", 0: "• {n:,} words from past Graduates kept"}
ANKI_REPLACE_IGNORED = {1: "• " + IGNORED_BACK[0], 0: "• " + IGNORED_BACK[1]}
ANKI_REPLACE_TAIL = ("Known words from Migaku, Jiten or other imports that Anki doesn't have are removed. Your current "
                     "list is backed up first; Restore previous puts it back.")
ANKI_REPLACE_YES = "Replace"
ANKI_REPLACE_YES_TIP = "Go ahead. Your list is backed up first: KnownWord.<date>.json in .trash."
ANKI_WAITING_FOR = "Waiting its turn: {what} runs first"
ANKI_WAITING = "Waiting to start: {reason}"
ANKI_REPLACE_MOVED_JOB = "Nothing replaced: Anki changed"
ANKI_RESTORE_MOVED_JOB = "Nothing restored: your known words changed"
ANKI_REPLACE_MOVED_CLOSED = ("Nothing replaced: Anki changed after you said yes. Open Anki known words to see the new "
                             "numbers.")
ANKI_RESTORE_MOVED_CLOSED = "Nothing restored: your previous known words changed after you said yes."
ANKI_KEEP_TIP = "Stop here. Your known words are unchanged (Esc or Enter)."
ANKI_RESTORE_TITLE = "Put back your known words from {when}?"
ANKI_RESTORE_TITLE_UNDATED = "Put back your previous known words?"
ANKI_WHEN = "%d %b %Y, %H:%M"
ANKI_RESTORE_BODY = "Known words: {now:,} → {then:,}\nYour current list is backed up first, so this can be undone too."
ANKI_RESTORE_BODY_UNREAD = ("Known words now: {now:,}. The previous list couldn't be counted.\nYour current list is "
                            "backed up first, so this can be undone too.")
ANKI_RESTORE_YES = "Restore"
ANKI_RESTORE_YES_TIP = "Put it back. Your current list is backed up first"
ANKI_RESTORE_CHANGED = "Your known words changed since you asked; here are the numbers now."
# --- W3.4 row 4: Koe and YouTube — their doors on the Settings tab's list (the windows' own words are each module's
# qt_strings.py)
DOOR_TRANSCRIPTS = "Video transcripts"
DOOR_TRANSCRIPTS_TIP = "Download YouTube and bilibili.tv transcripts into your library folder"
DOOR_SPEECH = "Speech"
DOOR_SPEECH_TIP = "Speech (声): Gemini key, voice and daily limit."
# --- W3.2 Q3: search your library (app/qt/search.py) and + Add (app/qt/add_menu.py) ----------------------------------- #
SEARCH_PLACEHOLDER = "Search your library"
SEARCH_NAME = "Search your library"
SEARCH_TIP = "Search titles by name (kana, kanji or romaji).\n• / or Ctrl+K."
SEARCH_TIP_ZH = "Search titles by name (simplified or traditional).\n• / or Ctrl+K."     # UXDEBT-WINDOW 14
SEARCH_KEY = "/"
SEARCH_RESULTS_NAME = "What your library holds for “{query}”"
SEARCH_NONE = "Nothing in your library matches “{query}”"
SEARCH_MORE = "and {n:,} more"
SEARCH_PLAY = "▶"
SEARCH_TOP = "⤒"
SEARCH_PLAY_NAME = "Play"
SEARCH_PLAY_TIP = "Play: open its next episode, as its row's ▶ does"
SEARCH_TOP_NAME = "Top"
SEARCH_TOP_TIP = {
    "current": "Top: make it the next thing you watch or read",
    "goal": "Top: bring its next part to the top of Current.",
    "arrivals": "Top: put it up next, out of New arrivals",
    "finished": "Top: back to the top of Current, cards in your order.",
}
SEARCH_SHOW_TIP = {
    "current": "Show it in Current",
    "goal": "Show it in Goal",
    "arrivals": "Show it in New arrivals",
    "finished": "Show it in Finished",
}
ADD_NAME = "Add"
ADD_TIP = "Add: files, a folder, a book or deck, subtitles, or pasted text."
ADD_MENU_NAME = "What you can add to your library"
ADD_ITEMS = {
    "files": ("Files…", "Add subtitle or text files: with their show when it's in Current, else at the top of Current"),
    "folder": ("A folder…", "Read a folder where it is: Surasura keeps its own copy of the text and looks there again "
                            "for new episodes\nA show it hasn't shown you yet waits in New arrivals"),
    "extract": ("EPUB or Anki deck…", "Turn an EPUB or an Anki deck into text you can add"),
    "youtube": ("YouTube or bilibili…", "Bring in a YouTube or bilibili.tv video's subtitles from its link"),
    "paste": ("Paste text…", "Paste text and give it a title: it's added as one text file"),
}
ADD_DROP_LINE = "Or drop files anywhere in your list"
ADD_PICK_FILES = "Add files to your library"
ADD_PICK_FOLDER = "Add a folder to your library"
ADD_PICK_FILTER = ("Subtitles, texts and audiobooks (*.srt *.ass *.ssa *.txt *.md *.m4b *.mp3 *.m4a *.aac *.ogg *.opus "
                   "*.flac *.wav);;All files (*)")         # Kantan-B3: audiobooks.AUDIO_EXTENSIONS shown too
ADD_NOTHING = "Nothing to add in {name}: no subtitle or text files"
# Kantan-B3 (PROVISIONAL; Mattias 2026-11-12: "has to be srt then I guess"): an audiobook dropped or picked alone
AUDIOBOOK_IN_TITLE = "「{name}」 is an audiobook"
AUDIOBOOK_IN_TITLE_N = "{n} audiobooks"
AUDIOBOOK_IN_BODY = ("Surasura reads it where it is, in {folders}, and looks there again for new files. It joins its "
                     "book, or waits in New arrivals while Needs you asks which book it is.")
AUDIOBOOK_IN_BODY_N = ("Surasura reads them where they are, in {folders}, and looks there again for new files. Each "
                       "joins its book, or waits in New arrivals while Needs you asks which book it is.")
AUDIOBOOK_IN_OTHERS = "Everything else Surasura reads in {folders} comes in too: subtitles, texts, books and videos."
AUDIOBOOK_IN_REFUSED = "「{name}」 is an audiobook: put it in a folder of its own, then add that folder ({why})"
AUDIOBOOK_IN_YES = "Read its folder"
AUDIOBOOK_IN_YES_N = "Read {n} folders"
AUDIOBOOK_IN_YES_TIP = "As + Add → A folder… does: nothing is moved"
ADD_FOLDER_FAILED = "{name} couldn't be read: {why}"
PASTE_NAME = "Paste text"
PASTE_HEADING = "Paste text"
PASTE_TITLE_PLACEHOLDER = "Its title"
PASTE_TITLE_NAME = "The text's title"
PASTE_TEXT_PLACEHOLDER = "Paste the text here"
PASTE_TEXT_NAME = "The text"
PASTE_DEFAULT_TITLE = "Pasted text"
PASTE_ADD = "Add"
PASTE_ADD_TIP = "Add as one text file, at the top of Current."
PASTE_CANCEL = "Cancel"
PASTE_CANCEL_TIP = "Close without adding anything (Esc does the same)"
PASTE_FAILED = "The pasted text couldn't be saved: {why}"
PASTE_KEPT = "The pasted text wasn't added. It is kept in {folder}"                     # W3.2 fix round (N7)
# --- end W3.2 Q3
# --- SRC W1b: the source folders Surasura reads where they are (app/services/source_looks.py, app/qt/shell.py) ------ #
SOURCES_OFFLINE = "{path} isn't reachable; its {n:,} episodes are kept"
SOURCES_OFFLINE_ONE = "{path} isn't reachable; its episode is kept"
SOURCES_OFFLINE_NONE = "{path} isn't reachable"
SOURCES_OFFLINE_TIP = "Folder away: nothing moves; Surasura rechecks when it's back."
SOURCES_KEEP_WAITING = "Keep waiting"                       # round 8 row 54: the offline line's ✕, in words
SOURCES_KEEP_WAITING_TIP = "Hide this until the folder is back"
SOURCES_READING = "Reading {name}: {found:,} found in {shows:,} shows…"
SOURCES_READ = "Reading {name} where it is: {added:,} new"
SOURCES_READ_ARRIVALS = "Reading {name} where it is: {added:,} new · the shows you haven't seen wait in New " \
                        "arrivals"
SOURCES_QUEUED = "Reading {name} where it is, after the look under way…"
SOURCES_READ_LATER = "Reading {name} where it is: its first look comes with the next one"
SOURCES_READ_NOTHING = "Reading {name} where it is: nothing new in it yet"
SOURCES_UNREACHABLE = "Reading {name} where it is: it can't be reached now · Surasura looks again later"
SOURCES_REFUSED = "{name} can't be read where it is: {reason}"
# Fresh-U row 4: a folder's loose .txt / .md under the length of a book (`sources.BOOK_MIN_CHARS`) left out — said once,
# after the look's own words
SOURCES_SHORT = (" · 1 short text left out — under {chars:,} characters of {language}",
                 " · {n:,} short texts left out — under {chars:,} characters of {language}")


def sources_short(n, language="ja"):
    """The look's tail for `n` short texts left out ("" for none); the rule counts `language`'s own characters (kana and
    kanji, or hanzi: `sources._BOOK_SCRIPT`)."""
    from app import sources
    n = int(n or 0)
    if n <= 0:
        return ""
    return (SOURCES_SHORT[0] if n == 1 else SOURCES_SHORT[1]).format(
        n=n, chars=sources.BOOK_MIN_CHARS, language=SHORT_LANGUAGES.get(language, SHORT_LANGUAGES["ja"]))


SHORT_LANGUAGES = {"ja": "Japanese", "zh": "Chinese"}
# Kantan-B2 (AUDIT A3, finding 9; Fresh-U row 4; PROVISIONAL): New arrivals' line for the loose texts the looks left out
# as too short (the inset's tip and name, the tray's foot)
ARRIVALS_SHORT = "{n:,} short texts left out (under {chars:,} characters of {language})"
ARRIVALS_SHORT_ONE = "1 short text left out (under {chars:,} characters of {language})"
ARRIVALS_SHORT_TIP = "A loose .txt/.md this short isn't read: a book's worth or nothing."
ARRIVALS_SHORT_INSET_TIP = "{line}\n• Open the tray: what was left out"


def arrivals_short(n, language="ja"):
    """New arrivals' line for `n` short texts left out ("" for none)."""
    from app import sources
    n = int(n or 0)
    if n <= 0:
        return ""
    return (ARRIVALS_SHORT_ONE if n == 1 else ARRIVALS_SHORT).format(
        n=n, chars=sources.BOOK_MIN_CHARS, language=SHORT_LANGUAGES.get(language, SHORT_LANGUAGES["ja"]))


SOURCES_NO_LIBRARY = "your library isn't open"
SOURCES_BUSY = "{name} wasn't added yet: " + STORE_BUSY_NOW          # P-1: nothing written, nothing copied in
# --- end SRC W1b
# --- W3.2 Q5: Needs you's cards, their buttons and what they say (app/qt/needs.py; the entries' own words are
# `app/services/needs.STRINGS`) ------------------------------------------------------------------------------------- #
NEEDS_EMPTY_TEXT = "\n".join(NEEDS_EMPTY)
NEEDS_ACTIONS = {   # action name -> (label, tooltip)
    "find_videos": ("Find videos", "Look in the show's folder, then your library's folders, then any more video "
                                   "folders you added, for each episode's video, by its number. Nothing is linked "
                                   "until you say so"),
    "link_these": ("Link these · {n}", "Link each video found to its episode, so its cards get their pictures and "
                                       "audio"),
    "choose_videos": ("Choose a folder…", "Choose the folder these videos are in: each is matched to its episode by its "
                                          "number. Nothing is linked until you say so"),         # VIDEO-SEASON (PROVISIONAL)
    "find_all": ("Find all missing videos", "Look for every show's missing videos at once, by episode number"),
    "choose_folder": ("Choose a folder…", "Point these files at the folder they're in now: each is matched by its "
                                          "name, else by its episode number"),
    "choose_file": ("Choose file…", "Point this episode at its file, wherever it is now in your library folder"),
    "choose_video": ("Choose file…", "Choose this episode's video yourself"),
    "keep_words": ("Keep its words", "Leave it as it is: its words still count toward your list, and it stops "
                                     "asking"),
    "keep_all": ("Keep all their words", "Leave every missing file as it is: their words still count, and they stop "
                                         "asking"),
    "remove": ("Remove", "Send it to the trash (kept 30 days): its words stop counting. Undo puts it back"),
    "remove_episode": ("Remove episode", "Send this episode to the trash (kept 30 days). Undo puts it back"),
    "remove_all": ("Forget every missing file", "Take every missing file below out of your library: to the trash, "
                                                "kept 30 days. Never a drive that's only offline. Undo puts them back"),
    "this_one": ("This one", "It's this missing file, moved or renamed: it keeps its place, its ✓ and its cards"),
    "its_new": ("It's new", "None of these: it joins your library as a new file"),
    # Hon (H-8 PROVISIONAL): an audiobook Surasura isn't sure reads that book
    "same_book": ("Yes, the same book", "The audiobook joins the book's title: one entry, the book's chapters and its "
                                        "audio. Kept: never asked again"),
    "not_book": ("No", "Not this book: never asked about these two again. Another book like it may be asked about"),
    # Hon (a5-2 PROVISIONAL): after a *No*, find its book, or it has none
    "find_book": ("Find its book…", "Pick its book from your library, or an EPUB on your computer: the audiobook joins "
                                    "it as a Yes would. Undo takes it back"),
    "no_book": ("It has no book", "It stays an audiobook of its own: Surasura never asks about its book again"),
    # Michi-AB Stage B (PROVISIONAL): Anki Miner's speech model, asked once; a pair nothing of which lined up
    "get_speech_model": ("Download it",
    "Anki Miner downloads its speech model (0.5 GB) into its own folder, then lines "
                                        "your books up with their audiobooks by itself"),
    # FRICTION-SETTINGS (UXDEBT-CONNECT 3, PROVISIONAL): its name says what it does, as *Mine without audio* does
    "no_speech_model": ("Without audio", "Their cards are made without sentence audio. Surasura doesn't ask again"),
    "keep_together": ("Keep them together", "Listen alongside: the book's cards come without sentence audio, and "
                                            "Surasura doesn't try to line them up again"),
    "separate_them": ("Separate them", "The audiobook becomes its own title again. Undo takes it back"),
    # Kura-AB2 (PROVISIONAL): a book about to be mined with no audiobook paired
    "pick_audiobook": ("Pick its audiobook…", "Pick it from your library's audiobooks, or a folder on your computer: "
                                             "the book's cards then come with the narrator's sentence audio. Undo "
                                             "takes it back"),
    "no_audiobook": ("Mine without audio", "Its cards are made without sentence audio. Surasura doesn't ask about "
                                           "this book again"),
    # Iro-AA (PROVISIONAL): the AI voice's beta, on and installed
    # Kura-AB3 A2, cut down by AUDIO-FILL (PROVISIONAL): a book paired with its audiobook after some cards were made
    "add_audio": ("Line it up", "Mines its first part again, which lines the book up with its audiobook: it "
                                "can take many hours. Then Add sound gives those cards the narrator's voice"),
    "mine_anyway": ("Mine anyway", "Make its cards without timing them to the video"),
    "ask_hato": ("Ask hato again", "Ask hato for the videos it paired, now"),
    "dismiss": ("Dismiss", "Take this off the list"),
    "leave_them": ("Leave them", "Make no cards for them: they stop asking"),
    "make_cards": ("Make their cards", "Make the cards Surasura missed"),
    # Mattias's field report (3.0.0, #5; PROVISIONAL words)
    "try_again": ("Try again", "Make the cards this part didn't get: the ones it made are kept"),     # CRASH-COUNT:
    #                                                                       both ends (Anki Miner's, Surasura's error)
    # Kantan-B2 (AUDIT B4, Sonic's yes; PROVISIONAL words): *Not timed*'s *Check again*, the row's own
    "check_again": ("Check again", "Check its timing again: a subtitle you re-timed beside its video is read first"),
    # Kantan-B5 (Mattias's PR 421, PROVISIONAL words): the episode's own ⋯ entry, the same press
    "change_video": (ROWS_CHANGE_VIDEO, ROWS_CHANGE_VIDEO_TIP),
    # NEEDS-PLAY (PROVISIONAL words): ▶'s press, at the stretch tsubasa flagged, with the subtitle it checked
    "play_timing": ("Play", "Watch it in your player with this subtitle, where its timing looks off: do the lines "
                            "match what's said?"),
    # Michi-RM3 (PROVISIONAL words)
    "skip_words": ("Skip this word", "Leave it out: the rest of the part is done, and it's never asked again"),
    "first_cards": ("Make cards",
    "Make cards for these episodes now, and for what comes into your top 20 from now on.\n"
                                  "• Change it any time: Settings › Ahead"),
    "not_now": ("Not now", "No cards are made until you say yes.\n"
                           "• This question stays on Needs you"),
    # … the same line once setup's page 5 turned *Make cards for me as I watch* on: it asks only about these episodes
    "first_cards_on": ("Make cards", "Make cards for these episodes now.\n"
                                     "• What comes into your top 20 later gets its cards already: Settings › Ahead"),
    "not_now_on": ("Not now", "No cards are made until you say yes.\n"
                              "• This question stays on Needs you"),
    # ONB-4 (PROVISIONAL words): a small start's one-time *Ready for more?*
    "more_cards": ("Next 20 episodes", "Cards for your next 20 episodes are made by themselves, up to 300 waiting.\n"
                                       "• Change it any time: Settings › Ahead"),
    "keep_small": ("Keep it small", "Cards stay a few episodes at a time, and this isn't asked again.\n"
                                    "• Change it any time: Settings › Ahead"),
    # VOICE-SETUP (PROVISIONAL words): cards first wait for the AI voice
    "voice_setup": ("Set it up", "Opens the AI voice's setup: its size first, the voices, your choices and a test here"),
    "voice_not_now": ("Not now", "Those cards stay without sound, and this isn't asked again.\n"
                                 "• Settings › Tools › AI voice has it any time"),
    "mark_known": ("Mark them known", "Their words count as known from now on: your list and journey follow at the "
                                      "next Generate"),
    "leave_known": ("Leave them", "Their words stay as they are, and these cards stop asking. Cards you suspend or "
                                  "mark from now on still count"),
    # SWAP-GREEN b (PROVISIONAL): the cards already green when a flag alone came to mean Swap
    "swap_green": ("Swap them", "Each gets a better sentence, as a flag does now: Surasura reads them at once"),
    "leave_green": ("Leave them", "They keep their flag and stop asking. Flags you put on from now on still swap"),
    # SPOILER-SAFE D2 (PROVISIONAL): *Spoilers* switched on — the cards made before it, asked once
    "swap_spoilers": ("Swap them", "Each gets a sentence from what you've watched: the same card, its sentence side "
                                   "changes (Undo on each)"),
    "leave_spoilers": ("Leave them", "They keep their sentences and stop asking. New cards already follow Spoilers"),
    # Michi-C (A7B-2 / A7B-3): the shows behind the backlog
    "add_shows": ("Add them", "Put these shows from New arrivals into your list, at Soon: their cards go in the order "
                              "you'll meet the words. Undo puts them back"),
    "leave_shows": ("Leave them", "They stay in New arrivals and this stops asking. A show that comes in later asks "
                                  "again"),
    # AUDIO-FILL (PROVISIONAL words): cards with no sentence audio the library can give
    "add_sound": ("Add sound", "Cut each card's line from your own episodes and books and put it on the card. "
                               "Your own audio is never touched.\n• Undo: the message's Undo"),
    "sound_not_now": ("Not now", "They stay as they are, and this asks again only when more cards can get sound.\n"
                                 "• Settings › Card look has it any time"),
    # Michi-DK (PROVISIONAL): Connect's cards outside the deck Surasura shows (the button names the deck)
    "move_cards": ("Move them", "Put these cards in the deck Surasura keeps in order. Their reviews stay as they "
                                "are.\n• Undo: the message's Undo"),
    "leave_cards": ("Leave them", "They stay where they are and this stops asking"),
    # Kyou-SH (PROVISIONAL): Connect's shelf, said
    "put_back_shelf": ("Put back", "Unsuspend them in Anki and take the surasura::shelf tag off: they wait with your "
                                   "new cards again"),
    "leave_shelf": ("Leave them", "They stay set aside, and this stops asking until more are set aside"),
    # Kyou-SH2 (PROVISIONAL): Tidy, said
    "undo_tidy": ("Undo", "Put those cards back in Anki from the copy Surasura kept, each in its own deck"),
    "leave_tidy": ("OK", "They stay deleted; this goes until the next tidy"),
    # Kyou-DW (PROVISIONAL): a deleted card asks why (WL-35's four chips); the old deletes, once
    "dw_known": ("Known", "You know this word: it counts as known"),
    "dw_ignore": ("Ignore", "Not a word to learn: it goes on your Ignore list"),
    "dw_parsing": ("Parsing mistake", "Surasura cut this word wrong: it asks one more thing, the word or only this "
                                      "sentence"),
    # SWAP-GREEN f (PROVISIONAL): a bad sentence or its audio
    "dw_bad": ("Bad card", "The word is fine; its sentence or audio wasn't: a new card from another sentence"),
    "dw_all_known": ("All known", "Every card here: you know their words"),
    "dw_all_ignore": ("Ignore all", "Every card here: not words to learn"),
    "dw_all_parsing": ("All parsing mistakes", "Every card here: cut wrong; it asks one more thing, for all of them"),
    # Kyou-DW 3 (PROVISIONAL): Parsing mistake's follow-up — either way the sentence goes in Send report's list and is
    # never used again; only *Only in this sentence* mines the word again
    "dw_word_wrong": ("The word is wrong", "It's no word at all: it's ignored and never mined again; the sentence goes "
                                           "in Send report's list for us"),
    "dw_only_line": ("Only in this sentence", "The word is real, this sentence read it wrong: a new card from another "
                                              "sentence; this one goes in Send report's list and is never used again"),
    "dw_all_word_wrong": ("The words are wrong", "Every card here: no words at all; ignored, never mined again, their "
                                                 "sentences in Send report's list"),
    "dw_all_only_line": ("Only in these sentences", "Every card here: real words read wrong; new cards from other "
                                                    "sentences, these in Send report's list and never used again"),
    "dw_all_bad": ("All bad cards", "Every card here: a new card for each word from another sentence"),
    "dw_leave": ("Leave them", "Nothing changes: your words stay as they are, and these cards aren't made again"),
    "dw_forget": ("Forget", "Forget this delete: its card may be made again once the word is cut right"),
    "dw_forget_all": ("Forget all", "Forget every delete here: their cards may be made again"),
    "dw_keep_old": ("Keep them", "They all stay deleted; this card goes for good"),
    # Kantan-SL (PROVISIONAL): Swap, said
    "undo_swap": ("Undo", "Delete the new card (Surasura keeps a copy) and put the old card back in your reviews"),
    "leave_swap": ("OK", "Keep the new card"),
    "leave_swap_wait": ("OK", "Take this off the list; it comes back when another word has no new card"),
    # AUTO-SAY (PROVISIONAL): Automatic moved the level, said
    "auto_ok": ("OK", "Automatic keeps choosing your level; this says so again when it moves"),
    "auto_level": ("Level…", "Choose your level yourself, or switch Automatic off, in Settings › Level"),
    # FS-2 (PROVISIONAL): the full Swap, said — the same card
    "undo_swap_same": ("Undo", "Put the old sentence, audio and picture back on the same card"),
    "leave_swap_same": ("OK", "Keep the new sentence"),
    # SWAP-KEEP s4 (PROVISIONAL; Sonic 2026-12-17): earlier swaps' pairs, once
    "swap_mend": ("⏸ Suspend", "Suspend each older card: its new card stays in your reviews. Nothing is deleted"),
    "swap_mend_drop": ("Dismiss", "Leave both cards; never asked again"),     # a ✕ (NEEDS_ICONS)
    # FS-2 2 (PROVISIONAL): *Bad card*'s swap — its old card was deleted
    "undo_swap_deleted": ("Undo", "Delete the new card (Surasura keeps a copy); the old one stays deleted"),
    # RR-G2HMMV (2; Sonic 2026-12-17): many swaps on one card
    "undo_swap_row": ("Undo",
                      "Put this one back: the old sentence on the same card, or the new card out (a copy is kept)"),
    "undo_swap_all": ("Undo all", "Put every one back, each its own way (Surasura keeps a copy of each new card)"),
    "leave_swap_all": ("Keep all", "Keep every new sentence and new card"),
    "open_logs": ("Open the logs folder",
    "Open the folder where Surasura keeps its logs, to look at them or send them"),
    "save_logs": ("Save logs to a file…", "Save the last week's logs into one zip file you can send"),
    # Kantan-B1 (A1, PROVISIONAL): a failed Generate's way on
    "generate_again": ("Generate again", "Make your list again now, as the Generate button at the top does"),
    "report": ("Report a problem", "Tell us what went wrong: Report a problem opens with this line written in, for "
                                   "you to add to and send"),
    # T6: a gone source folder's card (Sonic 2026-10-24)
    "find_folder": ("Find its new folder…", "Choose where the folder is now. Surasura reads it there and joins its "
                                            "episodes to the shows you have, never as a second copy, then stops "
                                            "reading the old place. Undo reads the old place again"),
    "stop_reading": ("Stop reading it", "Stop looking for this folder. Its episodes stay in your library with their "
                                        "words, places and cards; nothing on disk is moved or removed. Undo reads it "
                                        "again"),
    "keep_waiting": ("Keep waiting", "Hide this until the folder is back. If it goes again later, it asks again"),
    # a6 settings import (SI-3): a video folder the imported settings name isn't on this PC
    "find_settings_folder": ("Find it…", "Choose where this folder is on this computer: Surasura looks there instead"),
    "drop_settings_folder": ("Stop looking there",
    "Take this folder out of the video folders Surasura looks in. Nothing on disk "
                                                   "is touched"),
    # Michi-U: Anki Miner's line (titles wait only for the approved Anki Miner)
    "update_miner": ("Update", "Get the Anki Miner Surasura has tested, free: its installer from its own GitHub "
                               "release, checked before it opens.\n• Asks before it downloads"),
    # AM-DICT (PROVISIONAL words): the learner's own dictionaries after Anki Miner's update
    "open_miner": ("Open Anki Miner", "It asks as it opens: press Reimport All, then close it.\n• No question? "
                                      "Settings → Dictionaries → More → Reimport All, in your cards' language and "
                                      "profile"),
    # (the setup page's own button and words, `wizard_strings.FINISH_SETUP`)
    "finish_miner_setup": ("Finish its setup", "Anki Miner downloads its dictionaries; Surasura sets its deck and note "
                                               "type.\n• Nothing to open: it runs in the background"),
    # Michi-NS (PROVISIONAL words, SPEC §9): a video with no subtitle — made from its audio, or found online by hato
    "make_from_audio": ("Make them from the audio", "Anki Miner listens to each episode and writes its subtitle on "
                                                    "this computer, one at a time: the row lights up as each one is "
                                                    "done. A misheard word can happen, so their cards are tagged "
                                                    "surasura::from-audio"),
    "find_with_hato": ("Find them with hato", "hato looks for their subtitles on jimaku.cc by each show's title, with "
                                              "your jimaku key, and fits each one to its video. From then on it looks "
                                              "for every new video with no subtitle by itself"),
    # 06 (PROVISIONAL words): a manga volume that is only its page images
    "read_pages": ("Read its pages", "Anki Miner reads the text on each page, on this computer, one volume at a time, and "
                                     "writes it beside the volume (no page is changed). It then comes in as a book does.\n"
                                     "• Can take a long while without an NVIDIA card"),
    "stop_pages": ("Stop", "Stop here.\n• Pages read so far are kept: the next press goes on from there"),
    "not_manga": ("Not a manga", "Not a manga: never asked about again"),      # a ✕ (NEEDS_ICONS)
    # Zh-H (PROVISIONAL): the Chinese library's card — hato 1.3's Chinese sites, on the learner's own keys
    "find_with_hato_zh": ("Find them with hato", "hato looks for their subtitles on assrt.net, then OpenSubtitles, by "
                                                 "each show's title, with your own free keys (hato's Settings), and "
                                                 "fits each one to its video. From then on it looks for every new "
                                                 "video with no subtitle by itself"),
    # A3W-6: the Anki line's one button (where Surasura can start Anki)
    "open_anki": ("Open Anki",
    "Start Anki on your cards' profile: the waiting episodes' cards are made once it's open"),
    # ANKI-PROFILE (PROVISIONAL words): the wait for another Anki profile; {name} the one open in Anki now
    "use_profile": ("Use “{name}” from now on",
                    "New cards go to “{name}”, and the waiting episodes go on. Cards already made stay where they are"),
    # alpha 4 D2: every card's ⋯, and the line over many cards that share a reason
    "later": ("Not now", "Hide this until tomorrow. If it still needs you then, it comes back"),
    "stop_asking": ("Stop asking", "Don't ask about this while it stays so. If it's fixed and happens again later, "
                                   "it asks again. The item and its words stay in your library"),
    "later_all": ("Not now for all", "Hide every card below with this reason until tomorrow"),
    "stop_all": ("Stop asking for all", "Don't ask about any card below with this reason while it stays so. One "
                                        "that's fixed and happens again later asks again. Their items and words stay "
                                        "in your library"),
    # alpha 4 K1: most of the library's files gone at once (Settings' *Sort my library again…* sheet; A7O-6 its name)
    "start_fresh": ("Sort my library again…", "Sort again from scratch, or start Surasura over: your order goes "
                                              "into a backup, never deleted, and either can be put back. It asks "
                                              "first"),
    # A5K-2: the library folder emptied under its record
    "keep_old": ("Keep my old library", "Carry on with this library as it was: its places come back, and the files "
                                        "you removed stay out"),
}
# NEEDS-PLAY (Sonic, 12-08): the card buttons shown as an icon — action name -> (icon, tooltip naming itself first); the
# words in NEEDS_ACTIONS stay their accessible name. ⟳ is the Anki window's re-check, ▶ ▶'s own, ✕ every close's
NEEDS_ICONS = {
    "check_again": (ANKI_RECHECK, "Check again: its timing, with a subtitle you re-timed beside its video read first"),
    "play_timing": (SEARCH_PLAY, "Play: watch it in your player with this subtitle, where its timing looks off. Do the "
                                 "lines match what's said?"),
    "dismiss": ("✕", "Dismiss: take this off the list"),
    "swap_mend_drop": ("✕", "Dismiss: leave both cards; never asked again"),      # SWAP-KEEP s4: the same ✕
    "not_manga": ("✕", "Not a manga: never asked about again"),
}
NEEDS_KEPT_OLD = "Your old library is kept"
NEEDS_LOOKING = "Looking…"
NEEDS_MORE_LINES = "and {n} more"
NEEDS_MORE_NAME = "More for {title}"             # alpha 4 D2: a card's ⋯
NEEDS_MORE_TIP = "Not now · Stop asking"
NEEDS_LATER_ONE = "Not now: back tomorrow if it still needs you"
NEEDS_LATER_N = "Not now: {n:,} cards back tomorrow if they still need you"
NEEDS_STOPPED_ONE = "It won't ask again · its item and words stay"
NEEDS_NOT_MANGA = "{title}: not a manga. It won't ask again"
NEEDS_STOPPED_N = "{n:,} cards won't ask again · their items and words stay"
NEEDS_FORGET_TITLE = "Forget {n:,} missing files?"   # alpha 4 B: the line for every missing file
NEEDS_FORGET_YES = "Forget {n:,} files"
NEEDS_FORGOT_FILES = "Forgot {n:,} missing files · in the trash 30 days"     # UXDEBT-WINDOW 3: its own name (was
#   shadowed by the deleted cards' NEEDS_FORGOT below, so *Forget N files* toasted "deletes forgotten")
NEEDS_LOOK_FAILED = "Couldn't look for its videos: {why}"
NEEDS_REMOVE_TITLE_ONE = "Remove {name}?"
NEEDS_REMOVE_TITLE = "Remove {n} files?"
NEEDS_REMOVE_BODY = "They go to the trash, kept 30 days; their words stop counting. Undo puts them back where they were."
NEEDS_REMOVE_YES_ONE = "Remove it"
NEEDS_REMOVE_YES = "Remove {n} files"
NEEDS_REMOVE_YES_TIP = "Send them to the trash (30 days)"
NEEDS_REMOVED_ONE = "{name} went to the trash (30 days)"
NEEDS_REMOVED = "{n:,} files went to the trash (30 days)"
NEEDS_RELINKED = "{label} points at its file again"
NEEDS_RELINKED_N = "{k:,} of {n:,} files found in that folder and pointed at"
NEEDS_RELINKED_NONE = "Nothing in that folder has these files' names or episode numbers"
NEEDS_LINKING = "Linking {n} videos to their episodes"
NEEDS_LINKING_ONE = "Linking {label}'s video"
NEEDS_KEPT = "Kept: their words still count"
# T6: a gone source folder's answers (said in the bar, or the toast with Undo)
NEEDS_FIND_TITLE = "Where is {name} now?"
NEEDS_SETTINGS_FOLDER_TITLE = "Where is this video folder on this computer?"      # a6 settings import (SI-3)
NEEDS_SETTINGS_FOLDER_FOUND = "Surasura looks for videos in {folder} now"
NEEDS_SETTINGS_FOLDER_DROPPED = "Surasura no longer looks for videos in {folder}"
NEEDS_FIND_JOINED = "{name} is read from {folder} now · {n:,} episodes joined their show"
NEEDS_FIND_JOINED_ONE = "{name} is read from {folder} now · 1 episode joined its show"
NEEDS_FIND_JOINED_LEFT = "{name}'s episodes joined {folder}: stop reading the old folder in that language's library"
NEEDS_FIND_NONE = "{folder} is read now, but none of {show}'s episodes are in it: the old folder is still read"
NEEDS_FIND_REFUSED = "{folder} can't be read: {why}"
NEEDS_FIND_FAILED = "{folder} is read now, but its episodes weren't joined: {why}"
NEEDS_FIND_LATER = "{folder} is read from now on: its episodes join at the next look"
NEEDS_FIND_BACK = "{folder} is read now, but {name} is back where it was: nothing was joined"
NEEDS_FIND_AWAY = "{folder} is read now, but {name}'s drive isn't there now: nothing was joined"
NEEDS_FIND_CLOSED = "Surasura can't read folders now: try again in a moment"
NEEDS_STOPPED_READING = "Stopped reading {name}: its {n:,} episodes stay in your library"
NEEDS_STOPPED_READING_ONE = "Stopped reading {name}: its episode stays in your library"
NEEDS_STOPPED_READING_NONE = "Stopped reading {name}"
NEEDS_KEEP_WAITING = "Waiting for {name}: Needs you asks again if it comes back and goes again"
NEEDS_FIRST_CARDS_MADE = "Cards are made by themselves from now on · change it in Settings › Ahead"
# Kantan-B2b (Sonic 2026-11-19: Not now is no yes — nothing mines by itself until *Make cards*; PROVISIONAL words)
NEEDS_FIRST_CARDS_LATER = "No cards until you say yes · Make cards stays on Needs you"
NEEDS_FIRST_CARDS_MADE_ON = "Cards are being made for them"
NEEDS_FIRST_CARDS_MADE_PAUSED = "Their cards are made once you resume Anki Miner"   # (Anki Miner paused at the bar)
NEEDS_FIRST_CARDS_LATER_ON = NEEDS_FIRST_CARDS_LATER
NEEDS_FIRST_CARDS_NOT_ON = "No cards were made: {why}"
# ONB-4 (PROVISIONAL words): a small start's *Ready for more?*
NEEDS_MORE_MADE = "Cards for your next 20 episodes are on their way · change it in Settings › Ahead"
NEEDS_MORE_MADE_PAUSED = "Cards for your next 20 episodes are made once you resume Anki Miner"
NEEDS_MORE_NOT_NOW = "Your library can't be changed right now: try again in a moment"
NEEDS_KEPT_SMALL = "Kept small · change it any time in Settings › Ahead"
NEEDS_VOICE_NOT_NOW = "Not now · the AI voice is in Settings › Tools › AI voice any time"
NEEDS_KNOWN_MARKED = "{n} words are known now · your list follows at the next Generate"
NEEDS_KNOWN_MARKED_NONE = "Their words were known already"
NEEDS_KNOWN_LEFT = "Left as they are · cards you suspend or mark from now on still count"
NEEDS_GREEN_SWAPPED = "{n} cards asked for a better sentence · Surasura reads them now"     # SWAP-GREEN b (PROVISIONAL)
NEEDS_GREEN_SWAPPED_ONE = "A card asked for a better sentence · Surasura reads it now"
NEEDS_GREEN_SWAPPED_NONE = "Nothing left to swap"
NEEDS_GREEN_LEFT = "Left as they are · flags you put on from now on still swap"
NEEDS_SPOILERS_SWAPPED = "{n} cards asked for a sentence from what you've watched · Surasura swaps them now"  # D2
NEEDS_SPOILERS_SWAPPED_ONE = "A card asked for a sentence from what you've watched · Surasura swaps it now"
NEEDS_SPOILERS_STUDIED = " · {k} studied since: left as they are"     # CONNECT-SWEEP 1 (PROVISIONAL)
NEEDS_SPOILERS_STUDIED_ONE = " · 1 studied since: left as it is"
NEEDS_SPOILERS_LEFT = "Left as they are · new cards already follow Spoilers"
NEEDS_SHOWS_ADDED = "Added {n} shows from your Anki backlog"
NEEDS_SHOWS_ADDED_ONE = "Added a show from your Anki backlog"
NEEDS_SHOWS_LEFT = "Left in New arrivals · a show that comes in later asks again"
NEEDS_CARDS_LEFT = "Left where they are · Surasura's new cards still go to its own deck"   # Michi-DK (PROVISIONAL)
NEEDS_SHELF_BACK = "Put back · they wait with your new cards again"        # Kyou-SH (PROVISIONAL)
NEEDS_SHELF_NOT_BACK = "Not put back: {why}"
NEEDS_SHELF_LEFT = "Left set aside · one comes back by itself when its word comes up"
NEEDS_TIDY_BACK = "Put back · {n} cards are in Anki again"                    # Kyou-SH2 (PROVISIONAL)
NEEDS_TIDY_BACK_ONE = "Put back · the card is in Anki again"
NEEDS_TIDY_NOT_BACK = "Not put back: {why}"
NEEDS_TIDY_LEFT = "OK · they stay deleted; a word made again if it climbs back"
NEEDS_TIDY_SKIPPED = " · {k} left out: their words have new cards"           # Kyou-SH3 (PROVISIONAL, F5)
NEEDS_TIDY_SKIPPED_ONE = " · 1 left out: its word has a new card"
NEEDS_TIDY_UNSAVED_LEFT = "OK · nothing was deleted"                           # Kyou-SH3 (PROVISIONAL, F4)
# Kyou-DW (PROVISIONAL): a deleted card's answer, said (each with Undo in its toast)
NEEDS_ABOUT_NAME = "About {title}"
NEEDS_DELETED_DONE_ONE = {
    "known": "「{word}」 is known",
    "ignore": "「{word}」 is ignored",
    "parsing": "「{word}」 is ignored · its sentence is in Send report's list",
    "bad": "A new card for 「{word}」 from another sentence is on its way",
    "line": "A new card for 「{word}」 from another sentence is on its way · this one is in Send report's list",
}
NEEDS_DELETED_DONE = {
    "known": "{n} words are known",
    "ignore": "{n} words are ignored",
    "parsing": "{n} words are ignored · their sentences are in Send report's list",
    "bad": "New cards for {n} words from other sentences are on their way",
    "line": "New cards for {n} words from other sentences are on their way · these are in Send report's list",
}
NEEDS_DELETED_NONE = "nothing to change"
NEEDS_DELETED_NOT = "Nothing changed: {why}"
NEEDS_DELETED_SKIPPED_ONE = " · 「{word}」 left: {why}"
NEEDS_DELETED_SKIPPED = " · {n} left as they were"
NEEDS_DELETED_UNFLAGGED = " · Send report's list is full, so a sentence wasn't added"
NEEDS_DELETED_UNDONE = "Undone · asked again"
NEEDS_DELETED_NOT_UNDONE = "Not undone: {why}"
NEEDS_DELETED_LEFT = "OK · they stay deleted"
NEEDS_FORGOT_ONE = "「{word}」 forgotten · its card may be made again"
NEEDS_FORGOT = "{n} deletes forgotten · their cards may be made again"
NEEDS_FORGET_REFUSED = "Your library can't be changed just now · try again in a moment"
NEEDS_OLD_KEPT = "OK · they all stay deleted"
NEEDS_SWAP_UNDONE = "Undone · the new card is gone and the old one is back in your reviews"     # Kantan-SL (PROVISIONAL)
NEEDS_SWAP_NOT_UNDONE = "Not undone: {why}"
NEEDS_SWAP_AGAIN = "⇄ Asked again: its new sentence comes next"     # NEEDS-TRUE: *Try again* on a ⇄ that failed
NEEDS_SWAP_LEFT = "OK · the new card stays"
NEEDS_SWAP_WAIT_LEFT = "OK · off the list"
NEEDS_AUTO_OK = "OK · Automatic keeps choosing your level"          # AUTO-SAY (PROVISIONAL)
NEEDS_SWAP_SAME_UNDONE = "Undone · the card has its old sentence back"                      # FS-2 (PROVISIONAL)
NEEDS_SWAP_SAME_LEFT = "OK · the new sentence stays"
# SWAP-ASK (PROVISIONAL): the ask's tick and its answers' done lines
NEEDS_SWAP_MEND_BUSY = "Suspending…"                   # SWAP-KEEP s4 (PROVISIONAL): earlier swaps' pairs
NEEDS_SWAP_MEND_DONE = "⏸ Older cards suspended: {n:,}"
NEEDS_SWAP_MEND_UNDO = ("Undo all", "Every older card back in your reviews")
NEEDS_SWAP_MEND_BACK = "Older cards back in your reviews: {n:,}"
NEEDS_SWAP_MEND_NO = "Both cards kept · not asked again"
NEEDS_SWAP_MEND_NONE = "Nothing to suspend · the older cards are out of your reviews already"
NEEDS_SWAP_DELETED_UNDONE = "Undone · the new card is gone; the old one stays deleted"            # FS-2 2 (PROVISIONAL)
NEEDS_SWAP_ROW_UNDONE = "Undone · 「{word}」 is back as it was"                                    # RR-G2HMMV (2)
NEEDS_SWAPS_UNDONE = "Undone · {n:,} swaps are back as they were"
NEEDS_SWAPS_PART_UNDONE = "Undone {n:,} of {total:,} · not undone: {why}"
NEEDS_SWAPS_LEFT = "OK · every swap stays"
# FS-2, decision 11 (PROVISIONAL): after *Bad card*, while Swap gives the same card — a deleted card's reviews are gone
NEEDS_BAD_CARD_FLAG = " · Next time, flag it instead: the same card keeps its reviews"
NEEDS_SHOWS_NOT_ADDED = "Nothing was added: your library can't be changed just now · try again in a moment"
NEEDS_FIRST_CARDS_AUTOMATION_OFF = "automatic actions are off in Settings; turn them on, then ask again"
NEEDS_ITS_NEW = "{name} joins your library as a new file"
NEEDS_SAME_BOOK = "The audiobook joins its book"
NEEDS_NOT_BOOK = "Kept: never asked about these two again"
NEEDS_PICKED = "The audiobook joins 「{book}」"            # a5-2: *Find its book…*'s pick (its toast's Undo)
NEEDS_NO_BOOK = "Kept as an audiobook of its own: never asked again"
NEEDS_SPEECH_YES = "Anki Miner downloads its speech model, then lines up your audiobooks"   # Michi-AB Stage B
NEEDS_SPEECH_NO = "Their cards come without sentence audio"
NEEDS_KEPT_TOGETHER = "Kept together: the book's cards come without sentence audio"
NEEDS_SEPARATED = "The audiobook is its own title again"
NEEDS_NO_AUDIOBOOK = "Its cards come without sentence audio"           # Kura-AB2 (PROVISIONAL)
NEEDS_AUDIO_GONE = "Nothing to add there any more"                                # Kura-AB3 A2 (PROVISIONAL)
# AUDIO-FILL (PROVISIONAL): *Add sound*'s words
NEEDS_SOUND_ADDED = "Sound is on {n:,} cards now"
NEEDS_SOUND_ADDED_ONE = "Sound is on 1 card now"
NEEDS_SOUND_SOME = "Sound is on {n:,} cards now · {m:,} couldn't be cut: they're tried again next time"
NEEDS_SOUND_NONE = "No card here can get sound right now"
NEEDS_SOUND_UNDONE = "The sound is off {n:,} cards again"
NEEDS_SOUND_UNDONE_KEPT = "The sound is off {n:,} cards again · {k:,} you changed since keep yours"
NEEDS_SOUND_NOT_NOW = "Not now · Settings › Card look has it any time"
NEEDS_AUDIOBOOK_LINE = "{title} · {n} files"
NEEDS_AUDIOBOOK_ELSEWHERE = " · now with 「{book}」"        # Kura-AB4 (PROVISIONAL): picked, it leaves that book
NEEDS_AUDIOBOOK_GONE = "Surasura couldn't find that book in your library just now"
NEEDS_AUDIOBOOK_FOLDER = "A folder on your computer…"
NEEDS_AUDIOBOOK_FOLDER_TIP = ("Its folder joins your library's folders, and the audiobook in it joins this book "
                              "(of several, the one named like it)")         # Kura-AB4 (PROVISIONAL)
NEEDS_AUDIOBOOK_FOLDER_TITLE = "The folder of 「{book}」's audiobook"
NEEDS_AUDIOBOOK_FILE = "An audio file on your computer…"       # Kura-AB5 (Sonic's yes, 11-20 report; PROVISIONAL words)
NEEDS_AUDIOBOOK_FILE_TIP = ("The audiobook that file belongs to joins this book — the one exact pick when a folder "
                            "holds several audiobooks")
NEEDS_AUDIOBOOK_FILE_TITLE = "An audio file of 「{book}」's audiobook"
NEEDS_AUDIOBOOK_READING = "Reading {name} for 「{book}」's audiobook…"
# Kura-AB4 (PROVISIONAL): what the folder picked for a book's audiobook held, once it was read
NEEDS_AUDIOBOOK_WITH = ("The audiobook in {name} is with 「{other}」: pick it for 「{book}」 under Pick its "
                        "audiobook…")
NEEDS_AUDIOBOOK_NONE_IN = "No audiobook in {name} yet: once one is there, it joins 「{book}」"
# Kura-AB5 (11-20 report; PROVISIONAL): the folder's audiobooks are with books of other titles — named, never "none"
NEEDS_AUDIOBOOK_OTHER = ("The audiobook in {name} is with 「{other}」: to give it to 「{book}」, pick one of its files "
                         "under Pick its audiobook… → An audio file…")
NEEDS_AUDIOBOOK_OTHERS = ("{n} audiobooks in {name} are with other books: pick one of 「{book}」's files under Pick its "
                          "audiobook… → An audio file…")
NEEDS_AUDIOBOOK_FILE_NONE = "{name} isn't part of an audiobook Surasura can read (20 minutes of audio or more)"
NEEDS_AUDIOBOOK_SEVERAL_IN = ("{n} audiobooks in {name}: pick 「{book}」's under Pick its audiobook… (or the book's "
                              "⋯ → Its audiobook…)")
# Kura-AB4 (PROVISIONAL): + Add → A folder…, an audiobook in it whose names are like a book's (H-8's question open)
ADD_AUDIOBOOK_PAIR = "Is this 「{book}」's audiobook?"
ADD_AUDIOBOOK_PAIR_IT = ("Pair it", "The audiobook joins 「{book}」: one entry, the book's chapters and its audio")
NEEDS_FIND_BOOK_LINE = "{title} · {n} parts"
NEEDS_FIND_FILE = "An EPUB on your computer…"
NEEDS_FIND_FILE_TIP = "Added like + Add adds an EPUB; the audiobook then joins it."
NEEDS_FIND_FILE_TITLE = "The book the audiobook 「{audio}」 reads"
NEEDS_FIND_NOT_EPUB = "That isn't an EPUB: pick the book's .epub file"
NEEDS_FIND_EXTRACT = "Add 「{name}」 in Extract: once it is in your library, the audiobook joins it"
NEEDS_ASKED_HATO = "Asked hato for its videos"
NEEDS_MINE_ANYWAY = "It mines without timing, in turn"
NEEDS_MINE_ANYWAY_NOT = "Nothing to mine there any more"
NEEDS_CHECK_AGAIN = "Its timing is checked again, in turn"                  # Kantan-B2 (PROVISIONAL)
# NEEDS-PLAY (PROVISIONAL): *Play* on a timing line, when the player couldn't be told the subtitle or where to start
NEEDS_PLAY_PLAIN = "Your player opened it plainly: load its subtitle ({subtitle}) to check the timing"
NEEDS_PLAY_PLAIN_AT = "Your player opened it plainly: load its subtitle ({subtitle}) and go to {at} to check the timing"
NEEDS_PLAY_NO_SUBTITLE = "Its subtitle isn't on disk any more: the video opened without it"
NEEDS_PLAY_NO_SUBTITLE_AT = ("Its subtitle isn't on disk any more: the video opened without it. Its timing looked off "
                             "at {at}")
NEEDS_SKIPPED = "Skipped: the rest of its cards are made next"             # Michi-RM3 (PROVISIONAL words)
NEEDS_SKIPPED_NOT = "Nothing to skip there any more"
NEEDS_SKIPPED_OWES = "Skipped: its other words still wait, Try again on its row tries them"     # (PROVISIONAL)
NEEDS_DISMISSED = "Taken off the list"
NEEDS_OPENING_ANKI = "Opening Anki · the line goes once it's open"
NEEDS_ANKI_RUNNING = "Anki is already starting or open"
# ANKI-PROFILE (PROVISIONAL words): what the press says — Settings › Ahead's too
PROFILE_USED = "Cards go to “{name}” from now on"
PROFILE_NO_DECKS = "it has no deck {decks}"         # beside *Anki known words*, where another one is chosen
PROFILE_DECKS_MORE = "{first} or {n} more"
PROFILE_NOT_USED = "Couldn't change the Anki profile: nothing changed"
NEEDS_ANKI_NOT_STARTED = "Anki couldn't be started from here: open it yourself"
NEEDS_UPDATE_MINER_ASK = "Update Anki Miner to {version}?"
# Michi-NS (PROVISIONAL words; SPEC §9): *Make them from the audio* and *Find them with hato*
NEEDS_SUBS_MODEL_ASK = "Download Anki Miner's speech model?"
NEEDS_SUBS_MODEL_BODY = ("Making subtitles from the audio needs Anki Miner's speech model: about 0.5 GB, downloaded once "
                         "from huggingface.co into Anki Miner's own folder. It can't be paused once started. Everything "
                         "after it happens on this computer.")
NEEDS_SUBS_MODEL_YES = "Download it"
NEEDS_SUBS_MODEL_YES_TIP = "Anki Miner downloads its speech model, then makes subtitles one by one."
NEEDS_SUBS_MODEL_NO = "Not now"
NEEDS_SUBS_MODEL_NO_TIP = "Nothing is downloaded: these videos keep waiting for a subtitle file"
NEEDS_SUBS_JOB = "Making subtitles from the audio · {title}"
NEEDS_SUBS_JOB_STEP = "{title}: episode {n} of {total}"
NEEDS_SUBS_JOB_MODEL = "Downloading Anki Miner's speech model"
NEEDS_SUBS_MADE = "Made {n} subtitles from the audio: their episodes count from now"
NEEDS_SUBS_MADE_ONE = "Made a subtitle from the audio: its episode counts from now"
NEEDS_SUBS_NONE = "No subtitle was made: {why}"
NEEDS_SUBS_NO_SPEECH = "Anki Miner heard no speech in them"
NEEDS_SUBS_FAILED = "Anki Miner couldn't make them now (its log says why); press again to try"
NEEDS_SUBS_STOPPED = "Stopped: the episodes made so far are kept"
NEEDS_SUBS_NO_MINER = "Anki Miner 3.11 or later makes subtitles from the audio: Settings → Ahead"
NEEDS_SUBS_BUSY = "Anki Miner is busy (its setup, or another one being made): press again in a moment"
NEEDS_SUBS_MODEL_FAILED = "Anki Miner's speech model didn't download: {why}"
NEEDS_SUBS_BESIDE = "Kept in Surasura's library only: their video folder took no copy beside the video"
# 06 (PROVISIONAL words): *Read its pages*
NEEDS_PAGES_ASK = "Install Anki Miner's page reader?"
NEEDS_PAGES_BODY = ("Anki Miner downloads these once, into its own folder:\n"
                    "• its page reader: about 3 GB, 7 GB with an NVIDIA card\n"
                    "• the models it reads with: about 1 GB more\n"
                    "• its reader for subtitles drawn in a video's picture\n"
                    "• the dictionaries it recommends that aren't there yet; yours stay as they are\n"
                    "Your pages are read on this computer and never leave it.")
NEEDS_PAGES_YES = "Install it"
NEEDS_PAGES_YES_TIP = "Anki Miner downloads all of it, then reads this volume's pages."
NEEDS_PAGES_NO = "Not now"
NEEDS_PAGES_NO_TIP = "Nothing is downloaded: the volume keeps waiting with no text"
NEEDS_PAGES_MODELS_ASK = "Download what Anki Miner reads pages with?"
NEEDS_PAGES_MODELS_BODY = ("The first time it reads a manga's pages, Anki Miner downloads its reading models: up to about "
                           "1 GB, once, into its own folder. Everything after it happens on this computer.")
NEEDS_PAGES_MODELS_YES = "Download it"
NEEDS_PAGES_MODELS_YES_TIP = "Anki Miner downloads its reading models, then reads this volume's pages."
NEEDS_PAGES_JOB = "Reading its pages · {title}"
NEEDS_PAGES_JOB_COPY = "Copying {title} to this computer first"
NEEDS_PAGES_JOB_INSTALL = "Installing Anki Miner's page reader"
# ... its volume's row meanwhile (`needs._read_pages`): {what} one of the three, or that it stops
NEEDS_PAGES_ROW, NEEDS_PAGES_ROW_PCT = "{title}: {what}", "{title}: {what} · {pct}%"
NEEDS_PAGES_ROW_READ = "Reading its pages"
NEEDS_PAGES_ROW_COPY = "Copying it to this computer first"
NEEDS_PAGES_ROW_INSTALL = NEEDS_PAGES_JOB_INSTALL
NEEDS_PAGES_ROW_STOPS = "Stopping…"
NEEDS_PAGES_ROW_IN = "Read. It comes in in a moment"       # PROVISIONAL
NEEDS_PAGES_DONE = "Read {title}'s pages: it comes in in a moment"
NEEDS_PAGES_DONE_LOST = "Read {title}'s pages, but {lost}: it comes in in a moment"
NEEDS_PAGES_BUSY = "Another volume's pages are being read: press again once it's done"
NEEDS_PAGES_STOPPED = "Stopped reading {title}'s pages"
NEEDS_PAGES_FAILED = "{title}'s pages couldn't be read: {why}"
NEEDS_PAGES_NOT_INSTALLED = "Anki Miner's page reader didn't install: {why}"
NEEDS_PAGES_NO_READER = "Anki Miner's page reader isn't ready yet: press again in a moment"
NEEDS_PAGES_BY_HAND = "Install its page reader in Anki Miner: Utilities → Manga OCR → Install mokuro. Then press again"
NEEDS_PAGES_NO_MINER = "Anki Miner 3.13 or newer reads a manga's pages: Settings → Tools"
NEEDS_PAGES_HAS_TEXT = "{title} has its text already: it comes in in a moment"
NEEDS_PAGES_GONE = "{title} isn't there any more"
NEEDS_HATO_ON = "hato looks for these subtitles now, and for every new video with none from now on"
NEEDS_HATO_WAITS = "Yes kept · hato's look waits"    # Mado-PZ2: 届 paused holds it (PAUSED_WAITS)
NEEDS_MINER_UPDATED = "Anki Miner is updated · Surasura makes the waiting cards by itself"
# AM-DICT (PROVISIONAL words)
NEEDS_MINER_UPDATED_REIMPORT = "Anki Miner is updated · press Reimport All in it, then close it: your cards go on"
NEEDS_MINER_UPDATED_NEXT = "Anki Miner is updated · its dictionaries are being made ready"
MINER_REBUILT = "Anki Miner's dictionaries are ready · your cards go on by themselves"
MINER_REBUILT_OWN = "Its recommended dictionary is ready · press Reimport All in Anki Miner for your own, then close it"
MINER_REBUILD_IN_USE = "it's still in use"            # (its wait's hour is over)
MINER_REBUILD_LEFT = "Anki Miner's dictionaries aren't ready yet{why} · press Finish its setup: your cards go on"
NEEDS_MINER_UPDATED_SETUP = "Anki Miner is updated · press Finish its setup here once: your cards go on"
NEEDS_MINER_OPENED = "Opening Anki Miner · press Reimport All, then close it"
NEEDS_MINER_IS_OPEN = "Anki Miner is already open · Settings → Dictionaries → More → Reimport All, then close it"
NEEDS_MINER_NOT_FOUND = "it isn't where Surasura looks for it"
NEEDS_MINER_NOT_OPENED = "Couldn't open Anki Miner: {why}"
NEEDS_MINER_NOT_UPDATED = "Anki Miner wasn't updated: its installer closed before it finished"
NEEDS_MINER_BUSY = "Anki Miner is in use (Surasura is making cards with it, or its window is open): Update again once it's free"
NEEDS_SAVED_LOGS = "Logs saved to {path}"
NEEDS_SAVE_LOGS_TITLE = "Save logs to a file"
NEEDS_FAILURE_LOG_TIP = "The last Generate's details are in {path}"             # Kantan-B1 (A1): a failed Generate's path, hover only
NEEDS_CHOOSE_FILE_TITLE = "Choose {label}'s file"
NEEDS_CHOOSE_VIDEO_TITLE = "Choose {label}'s video"
NEEDS_CHOOSE_FOLDER_TITLE = "Choose the folder they're in now"
NEEDS_CHOOSE_VIDEOS_TITLE = "Choose the folder its videos are in"            # VIDEO-SEASON (PROVISIONAL)
NEEDS_FAILED = "That couldn't be done: {why}"
# --- end W3.2 Q5
# --- W3.2 Q6: Change cover… (the ⋯ menu's entries, `app/qt/covers.cover_menu_entries`), its toasts and notes
COVER_MENU = {
    "choose": ("Choose an image…",
    "Use a picture from this computer as its cover. It's copied into your User Files and "
                                  "kept, even when another picture is found"),
    # Mado-CV (PROVISIONAL words for Sonic): what it is, said plainly — and its way back once kept
    "generated": ("Use a plain cover", "A plain card with its name. Surasura stops looking for a picture"),
    "again": ("Look for a cover again", "Surasura looks for its picture again, as for a new title"),
}
COVER_PICK_TITLE = "Choose a cover image"
COVER_PICK_FILTER = "Images (*.jpg *.jpeg *.png *.gif *.webp)"
COVER_CHOSEN = "New cover for {title}"
COVER_GENERATED = "{title} shows a plain cover"
COVER_AGAIN = "Looking for a cover for {title} again"
COVER_NOT_IMAGE = "That file isn't a picture Surasura can use as a cover"
COVER_CANT = "The library can't be changed right now, so its cover stays as it is"
# --- end W3.2 Q6
# --- W3.2 L3: Change cover…'s online entries (only with Download covers on) and its words
COVER_ONLINE = ("Find it online…", "Look its name up on AniList and choose one of the top five covers")
COVER_PASTE = ("Paste a link", "Use the cover of the AniList or YouTube page whose link you copied")
COVER_LOOKING = "Looking {title} up on AniList…"
COVER_CANDIDATE_TIP = "Use this cover for {title}; it stays even if others are found."
COVER_NONE_FOUND = "No cover found on AniList for {title}"
COVER_LOOKUP_FAILED = "AniList couldn't be reached, so no cover was looked up for {title}. Try again later"
COVER_FETCHING = "Fetching the cover for {title}…"
COVER_LOOKUP_BROKE = "The cover lookup for {title} stopped with an error: {why}"
COVER_PASTE_NOT_A_LINK = ("Paste a link takes an AniList or YouTube link. For a book's cover, save the "
                          "picture, then use Choose an image…")
COVER_PASTE_WHY = {
    "off": "Download covers is off in Settings › Library: nothing was fetched.",
    "no_key": "TMDB covers aren't available yet: copy an AniList or YouTube link instead",
    "failed": "That cover couldn't be fetched. Check the link, or try again later",
}
COVERS_REMOVED = "Downloaded covers removed. Pictures beside your files come back by themselves"
COVERS_REMOVE_NONE = "There's no library open, so there are no downloaded covers to remove"
SOUNDS_REMOVED = "The online lines’ sound is removed"                                   # LINE-SOUND (PROVISIONAL words)
SOUNDS_LEFT = "Some of it couldn’t be removed: close the journey, then press Remove again"
# --- end W3.2 L3
# --- round 8 row 45, P3: the shared press helpers and the main window's sweep (press.py)
OPEN_IT = "It"
OPEN_NOT_OPENED = "the system didn't open it"
REFRESH_FAILED = "Your folders couldn't be looked at just now: {why}"
REFRESH_NOT_LOOKED = "the look stopped"
# --- end round 8 row 45, P3
# --- round 8 row 45, P4: writes and menus (a toast's write waiting, an Undo on its way, + Add, Stop adding)
TOAST_SAVING = " · saving…"                                    # after a toast's words while its write waits (drag.py)
UNDOING = "Undoing…"                                           # Ctrl+Z or a toast's Undo, until the undo lands
ADDING = "Adding {name}…"                                      # the Paste card's Add, until its toast shows
FIN_IMPORT_STOPPING = "Stopping…"                              # *Stop adding* pressed, until the import ends
# --- end round 8 row 45, P4
# --- round 8 row 45, P5: Settings and the secondary windows
LANGUAGE_SWITCHING = "Switching to {name}…"       # held in the bar while Settings' language switch runs
# --- end round 8 row 45, P5
# --- Report a problem (alpha 3 on; app/qt/report.py): the header's bug and its window
REPORT_NAME = "Report a problem"                                  # the bug's name (icon-only: its tip starts with it)
REPORT_TIP = "Report a problem, or help us improve\n• A note and a picture of the window."    # SEND-EASY: PROVISIONAL
REPORT_TIP_COUNT = "Report a problem, or help us improve\n• {n} saved, ready to send in one report"
REPORT_WINDOW_NAME = "Report a problem"
REPORT_WHAT = "What can we improve?"                     # SEND-EASY (PROVISIONAL): for improving, not only bugs
REPORT_WHAT_ABOUT = ("A problem, or an idea. No note needed to send your swaps and the cards you didn't want")   # its ?
REPORT_WHAT_HINT = "A problem, or something that could be better"
REPORT_WHAT_TIP = "What can we improve: a problem, or something that could be better"
REPORT_EXPECTED = "What did you expect? (optional)"
REPORT_EXPECTED_TIP = "What you expected to happen instead (you can leave it empty)"
REPORT_LEAVE_OUT = "Leave the picture out"
REPORT_LEAVE_OUT_TIP = "Save this report without its picture of Surasura's window"
REPORT_PICTURE_TIP = "Surasura's window as you pressed the bug (never your screen)."
REPORT_NO_PICTURE = "No picture with this one"
REPORT_NO_PICTURE_TAKEN = "No picture: press the bug again to take one"
REPORT_SAVE = "Save to my list"
REPORT_SAVE_TIP = "Keep this report on your list (Ctrl+Enter). Send all with Send report."
REPORT_SAVED = "Saved to your list. Note the next one whenever you like"
REPORT_SAVE_FAILED = "That report couldn't be saved: {why}"
REPORT_WHERE = "the {tab} tab"
# Piyo's *Send report*: the learner's AI wrote the report with them and asked to send it; the window
# shows it in the form for them to read, change and send — nothing is sent until they press Send on What goes
REPORT_FROM_PIYO = ("Your AI wrote this report with you (Piyo). Read it, change anything, then press Send report: "
                    "you'll see exactly what goes before anything is sent")
REPORT_FROM_PIYO_WHERE = "{where}, written with Piyo"
REPORT_LIST_HEADING = "Your list ({n})"
REPORT_LIST_TIP = "Your noted problems, oldest first, until sent or zipped."
REPORT_LIST_NAME = "Your saved reports"
REPORT_ROW = "{when}   {what}{notes}"
REPORT_ROW_NOTES = "   · {n} note(s)"
REPORT_ROW_BUTTON_NAME = "{action}: {what}"                      # a row's Open / Remove, named with its report
REPORT_EMPTY = "Nothing to send yet: write what we can improve above"   # Fresh-U row 3: why they're grey
REPORT_READ_FAILED = "Your saved reports couldn't be read: {why}"
REPORT_OPEN = "Open"
REPORT_OPEN_TIP = "See this report, its picture and its notes, and add a note"
REPORT_REMOVE = "Remove"
REPORT_REMOVE_TIP = "Take this report off your list (you can undo it)"
REPORT_REMOVED = "Removed from your list"
REPORT_REMOVE_FAILED = "That report couldn't be changed: {why}"
REPORT_UNDO = "Undo"
REPORT_UNDO_TIP = "Put the report you removed back on your list"
REPORT_RESTORED = "Back on your list"
REPORT_NOT_RESTORED = "That report couldn't be put back: it isn't with the removed ones any more"
REPORT_GONE = "That report was already off your list"
REPORT_OPENED_TIP = "This report's words and notes"
REPORT_OPENED_NAME = "The report"
REPORT_EXPECTED_LINE = "What I expected:"
REPORT_NOTE_LINE = "Note, {when}: {text}"
REPORT_NOTE_HINT = "Something to add to this report"
REPORT_NOTE_TIP = "A note to add to this report"
REPORT_NOTE_NAME = "Add a note"
REPORT_ADD_NOTE = "Add the note"
REPORT_ADD_NOTE_TIP = "Add this note to the report"
REPORT_NOTED = "Note added"
REPORT_NOTE_FAILED = "That note couldn't be added: {why}"
REPORT_PICTURE_OPEN_TIP = "Open this picture in your picture viewer"
REPORT_BACK = "Back"
REPORT_BACK_TIP = "Back to a new report"
REPORT_SAVE_TO = "The zip goes in: {folder}"
REPORT_CHANGE = "Change…"
REPORT_CHANGE_TIP = "Pick another folder for the zip"
REPORT_PICK = "Where should the zip go?"
REPORT_RESULTS = "Include my last lists"
REPORT_RESULTS_TIP = "Your last Generate's lists and journey; they quote lines from your subtitles."
# (*Show me what's in it* went: Send's *What goes* lists the same — FRICTION-SETTINGS UXC 10)
REPORT_ZIP = "Make a zip instead"
REPORT_ZIP_TIP = ("Zip every saved report here, to post on Discord or GitHub yourself.\n• Your Windows name is taken "
                  "out; look it over first")
REPORT_ZIP_NONE_TIP = "Make a zip instead: write what we can improve first"
REPORT_ZIP_SAVES_TIP = REPORT_ZIP_TIP + "\n• What you've typed is saved to your list first"
REPORT_ZIPPED = "Made {name} in {folder}. Post it on Discord or GitHub Issues"
REPORT_ZIPPED_CHECK = ("Made {name} in {folder}. {n} file(s) may still hold your Windows name: look them over (its "
                       "MANIFEST.txt names them) before you post it")
REPORT_ZIP_FAILED = "The zip couldn't be made: {why}. Your list is as it was"
REPORT_HINT = ("A report holds Surasura's logs and settings (never a key or token), and your last lists if ticked: "
               "they name the titles in your library. Your Windows name, PC name and home folder are taken out of "
               "all of it first")
# Send report (3.0, alpha 10; tracks/ship/work/send-report/SPEC.md §3): one press builds the scrubbed zip and shows
# exactly what goes; Send sends it. Make a zip instead keeps the Discord / GitHub path by hand (SR-Q1, PROVISIONAL).
REPORT_SEND = "Send report"
REPORT_SEND_TIP = ("Send what helps us improve: your notes, flagged sentences, swaps and the cards you didn't want\n"
                   "• Shown first, before anything leaves. Only Sonic, Surasura's developer, sees it")
REPORT_SEND_NONE_TIP = "Send report: nothing to send yet\n• Write what we can improve above"
REPORT_PROMISE = "No personal data or identification is included"              # Sonic's words, as written
REPORT_PROMISE_LISTS = " · your lists name your library's titles"   # Fresh-U 18 (PROVISIONAL): while the lists go
REPORT_NAME_LABEL = "Your Discord name (optional, so Sonic can reply)"
REPORT_NAME_HINT = "Discord name"
REPORT_NAME_TIP = "Your Discord name, for a reply there. Sent only if typed; remembered here."
REPORT_NAME_GOES = "Your Discord name goes with it, so Sonic can reply."
REPORT_SENDER = "Your reports are grouped as {code}"
REPORT_SENDER_TIP = "A random code from this PC groups related reports. Names no one."
REPORT_NEW_CODE = "New code"
REPORT_NEW_CODE_TIP = "New code: later reports aren't grouped with earlier ones."
REPORT_NEW_CODE_DONE = "New code made: your next reports are grouped as {code}"
# try a9.1 (Sonic: "it lagged when i hit the button … need something to indicate that it's thinking"): What goes opens at
# the press and counts the files in while the worker scrubs them
REPORT_GATHERING = "Gathering what goes in…"
REPORT_GATHERING_N = "Gathering what goes in… {done} of {total} files, each with names and folders written as <you>"
REPORT_GATHERING_CHECK = "Checking every file once more before it can go…"
REPORT_GOES_HEADING = "This is exactly what goes"
REPORT_GOES_TIP = "Every file that goes, its size, and what's left out and why"
REPORT_GOES_PLACEHOLDERS = ("Your Windows name, PC name and home folder are written as <you>, <pc> and C:\\Users\\<you>. "
                            "What you wrote goes as you wrote it, except your Windows name and any email, written as "
                            "<you> and <email>.")
REPORT_GOES_NAME = "Discord name: {name}"
REPORT_GOES_NO_NAME = "No Discord name"
REPORT_GOES_KEPT = "Kept privately for 90 days, seen only by Surasura's developer, then deleted."
REPORT_GOES_PICTURES = "The picture(s) that go, as they go:"
REPORT_GOES_PICTURE_TIP = "The picture sent with the report; names and folders are already hidden."
REPORT_GOES_SEND = "Send"
REPORT_GOES_SEND_TIP = "Send this report to Sonic now"
REPORT_GOES_OPEN = "Open the zip"
REPORT_GOES_OPEN_TIP = "Show the zip that goes, selected in its folder: these exact bytes"
REPORT_GOES_BACK_TIP = "Back to your list. Nothing is sent"
REPORT_SENDING = "Sending… {size}"
REPORT_SENT_ID = "Sent. Your report is #{id}"
REPORT_COPY = "Copy"
REPORT_ID = "#{id}"                                              # a sent report's #ID, as copied
REPORT_COPY_TIP = "Copy #{id}, to quote it on Discord"
REPORT_COPIED = "Copied #{id}"
REPORT_INVITE = "Join us on Discord to follow it"
REPORT_INVITE_ZIP = "Post it on Surasura's Discord"
REPORT_INVITE_TIP = "Open Surasura's Discord in your browser ({url})"
REPORT_SEND_OFFLINE = "Not sent: no connection. Your report is kept: send it when you're online"
REPORT_SEND_LIMIT = "You've sent 5 today. Send it tomorrow, or make a zip instead"
REPORT_SEND_BUSY = "Not sent: reports are busy today. Your report is kept: send it later, or make a zip instead"
REPORT_SEND_TOO_BIG = "Too big to send: make a zip instead and post it on Discord"
REPORT_SEND_PAUSED = "Sending is paused for now: make a zip instead and post it on Discord"
REPORT_SEND_REFUSED = "Not sent: the report wasn't taken ({status}). It's kept: make a zip instead and post it on Discord"
REPORT_SEND_UNSAFE = "Surasura couldn't make this report safe to send. Make a zip instead and look it over"
REPORT_SEND_FAILED = "The report couldn't be sent: {why}"
REPORT_SEND_TRIED = "Tried {n} times. {words}"      # a send that failed again (Mattias 3.0.0: a same line looked like nothing)
REPORT_WAITING = "1 report waiting to send"
REPORT_SEND_NOW = "Send now"
REPORT_SEND_NOW_TIP = "Send the report that's waiting (the same one: Sonic gets it once)"
REPORT_DONT_SEND = "Don't send"
REPORT_DONT_SEND_TIP = "Delete the waiting report's zip. Your saved reports stay on your list"
REPORT_DISCARDED = "Not sent. Your saved reports are still on your list"
REPORT_SENT_HEADING = "Sent reports"
REPORT_SENT_ROW = "#{id}   {when}"
# try a9 #6 (Sonic: "I don't see anything and now I can't see the 5 nor the zip"): the done line says where they went,
# *Sent reports* sits right under it, and a sent #ID opens the reports it held
REPORT_SENT_WHERE_ONE = "Sent. Your report is #{id}. The report it held is under Sent reports, just below"
REPORT_SENT_WHERE_MANY = "Sent. Your report is #{id}. The {n} reports it held are under Sent reports, just below"
REPORT_SENT_OPEN = "Open"
REPORT_SENT_OPEN_TIP = "See report #{id} as sent: words and pictures."
REPORT_SENT_ZIP = "Open the zip"
REPORT_SENT_ZIP_TIP = "Show this report's zip in its folder (kept 90 days)."
REPORT_SENT_OPENED = "#{id}, sent {when}"
REPORT_SENT_OPENED_TIP = "The reports this send held, as they went"
REPORT_SENT_READ_FAILED = "#{id} couldn't be read: {why}"
REPORT_SENT_EMPTY = "#{id} holds no reports to show: Open the zip to see what went"
REPORT_SENT_PICTURE_TIP = "The picture this report held; names and folders were hidden."
REPORT_SEND_WHERE = "Make a zip instead keeps it on this PC, to post on Surasura's Discord or GitHub Issues yourself."
REPORT_ISSUES = "GitHub Issues works too"
REPORT_ISSUES_TIP = "Open GitHub Issues in your browser to post the zip."
REPORT_ZIP_BUSY = "A report is being made: press again once it's done"
# --- end Report a problem

# --- alpha 4 seams (P-seams: K1 / K3 / T6 option 2; app/qt/needs.py) ----------------------------------------------- #
# K3 / K1: *Choose a folder…* on a folder's or the library's card (`needs.match_tree`, one `Writer.relink_many`)
NEEDS_RELINKED_NONE_TREE = "Nothing in that folder, or the folders in it, has these files' names"
NEEDS_RELINK_LEFT = "{n:,} of them weren't pointed at: {why}"
NEEDS_RELINK_WHY = "{why} ({n:,})"
# fix2 (A4B-4): a folder picked outside the library folder — the store points an item only at a file inside it
NEEDS_RELINK_OUTSIDE = ("{n:,} of them are in {folder}, outside your library folder, so they can't be pointed at. "
                        "To read them where they are, add that folder in Settings › Library › Library folders")
NEEDS_RELINK_WHY_OUTSIDE = "outside your library folder"
NEEDS_RELINK_NONE_TAKEN = ("None of them were pointed at: each file found is another item's already, in the trash, "
                           "or not there any more")
# T6 option 2: *Find its new folder…* read a folder that held none of the show's episodes: it isn't read any more
NEEDS_FIND_DROPPED = "None of {show}'s episodes were there: {folder} isn't read"
NEEDS_FIND_DROPPED_ARRIVALS = ("None of {show}'s episodes were there: {folder} isn't read. The {n:,} files it "
                              "found wait in New arrivals, to place or remove")
NEEDS_FIND_DROPPED_ARRIVAL = ("None of {show}'s episodes were there: {folder} isn't read. The file it found "
                             "waits in New arrivals, to place or remove")
# --- end alpha 4 seams

# --- alpha 4 P-removed (D3, Mattias #6): the 🗑 Removed list and Settings' *Bring back N removed* (app/qt/removed.py)
REMOVED_NAME = "Removed"
REMOVED_OPEN = "🗑"                # the icon alone (Sonic, 2026-10-27 late: "Too many words"): its words are its name + tip
REMOVED_OPEN_NAME = "Removed…"
REMOVED_TOAST_OPEN = "Removed…"                     # Kantan-B4: a Remove's toast, the door to the list (PROVISIONAL)
REMOVED_TOAST_OPEN_TIP = "Open Removed: the last 30 days, each with Put back."
REMOVED_OPEN_TIP = "Removed in the last 30 days\nEach with Put back; after 30 days, gone for good."
REMOVED_LINE = "What you removed in the last 30 days. Put back brings a title back where it was."
REMOVED_LOOKING = "Looking in the trash…"
REMOVED_NONE = "Nothing removed in the last 30 days"
REMOVED_UNREADABLE = "The Removed list couldn't be read: your library is busy or can't be opened. Try again in a moment"
REMOVED_FILES = "{n:,} files"
REMOVED_TITLES = "{n:,} titles"                     # one Remove of several titles: one line (alpha 5)
REMOVED_FILES_ONE = "1 file"
REMOVED_DAYS = "{n} days left"
REMOVED_DAYS_ONE = "1 day left"
REMOVED_DAYS_LAST = "last day"
REMOVED_FROM_FOLDER = "from a folder Surasura reads"          # nothing in the trash: its original comes back in its stead
REMOVED_PUT_BACK = "Put back"
REMOVED_PUT_BACK_NAME = "Put back {title}"
REMOVED_PUT_BACK_TIP = "Put {title} back where it was. Undo trashes it again."
REMOVED_PUT_BACK_TIP_MANY = "Put {title} back where they were. Undo trashes them again."
REMOVED_BACK = "{title} is back in your library"
REMOVED_BACK_MANY = "{title} are back in your library"
REMOVED_BRING_BACK = "Bring back {n:,} removed"
REMOVED_BRING_BACK_NAME = "Bring back {n:,} removed files of {path}"
REMOVED_BRING_BACK_TIP = ("{n:,} removed files stay out, even when this folder is read again.\n• Bring them back "
                          "where they were (Undo: to the trash again)")
REMOVED_BROUGHT_BACK = "{n:,} removed files of {name} are back in your library"
REMOVED_BROUGHT_BACK_ONE = "A removed file of {name} is back in your library"
# --- end alpha 4 P-removed

# --- A4 picks: Ctrl / Shift+click and Ctrl+A in Current, Soon, Goal and Finished, and what the picks can do -------- #
PICKS_TITLES = "{n} titles"                           # the picks named in a toast, the drag's card and the question
PICKS_MENU_NAME = "What you can do with the {n} picked"
PICKS_MENU = {
    "top": ("Up next", "Put all {n} at the top of Current, in the list's order\n• Episodes of a show already "
                       "there join it in episode order"),                     # Kura-SO
    "soon": ("Soon", "Move all {n} to Soon, in the list's order"),
    "goal": ("Goal", "Move all {n} to Goal"),
    "finished": ("Finished", "Move all {n} to Finished: you're done with them\n• Then choose whether their new cards "
                             "stay"),
    "remove": ("Remove…", "Send all {n} to the trash (kept 30 days; Undo puts them back). Asks first"),
}
PICKS_GOAL_FIRST_TIP = "{tip}\n• A title in parts brings up its first part."
PICKS_DONE_WITH_SHOW = "{title} are in Current with their show"      # Kura-EO (PROVISIONAL): *Up next*, saved in
PICKS_DONE = {                                                       # the show's episode order
    "top": "{title} are up next",
    "soon": "{title} → Soon",
    "goal": "{title} moved to Goal",
}
PICKS_FINISHED = "✓ {title} finished"
PICKS_TAKEN_OUT = "{title}: their new cards are out of your order"
# Settings' *When you finish something* = *Leave them out*: the finish toast says so, no button (its Undo takes both
# back) — one title's, many picks' (`DragController._finish`)
FINISHED_OUT = "✓ {title} finished · its new cards are out of your order"
PICKS_FINISHED_OUT = "✓ {title} finished · their new cards are out of your order"
PICKS_REMOVE_ASK = "Remove {title}?"
PICKS_REMOVE_BODY = "Their {n} files go to the trash for 30 days. Undo puts them back where they were."
PICKS_REMOVE_YES = "Remove {n} files"
PICKS_REMOVE_YES_TIP = "Remove them; files go to the trash for 30 days."
PICKS_REMOVED = "{title} are in Removed for 30 days"
# --- end A4 picks

# --- the help cards (Sonic 2026-11-06 "Ok do it", into 3.0; spec tracks/window/work/help-cards; HG-1…HG-5, HC-1…HC-5,
# PROVISIONAL): one card per area, opened by its ?, by *Why?* and by the strip's ?; and the tour of what runs by itself
# (item 11). Each card: (title, what it is, before → after). The words describe what the app does now (3.0-dev after
# #291, #295): a plain move no longer runs a Generate — the journey catches up when you open it, or after 5 quiet
# minutes. `HELP_ALSO`: a card's extra line, where it has one.
HELP_CARDS = {
    "current": ("Current", "What you're on now, in order. Top rows get cards by themselves.",
                "Drag a show above the top-cards line → its cards get made"),
    "circles": ("What's running", "Five circles, one per part. Hover one: what it's doing, and why.",
                "Dim: resting · turning: working · still arc: waiting · ✓ done · red: failed · amber: a decision "
                "waits — press it"),
    "needs": ("Needs you", "What only you can decide, one card each.",
              "Answer a card → it goes, and Surasura carries on"),
    "finished": ("Finished", "What you've worked through. Its sentences stay as examples.",
                 "Drop a show on Finished: its words leave; you choose its cards."),
    "stats": ("Stats", "How far you've come: words, titles, hours, cards and practice.",
              "Press a tile → its details · ‹ → every tile again"),
    "stones": ("Stones and Done", "A stone is one episode. Press it once you've watched it.",
               "Press a stone → ✓, its words leave your list · the last one → the show moves to Finished, its cards "
               "stay"),
    "moving": ("Soon · Goal · Finished", "Drag a row onto a bucket to move it, cards and all.",
               "Drop on Goal → someday, in no order; it still counts"),
    "arrivals": ("New arrivals", "New files wait here until you place them, unless a rule does.",
                 "3 new → open the tray → drag one into Current"),
    "groups": ("Groups", "Several shows as one row.", "Ctrl+click two rows → ⋯ › Group… → one row"),
    "level": ("Level", "How rare a word can be and still make your list.",
              "Raise the level → more words join your list"),
    "journey": ("Your journey", "Your list with its sentences, one page per episode.",
                "Journey ↗ → the episode's page, open at once"),
    "known": ("Known words from Anki", "Cards you study in Anki become words you know.",
              "Click the known-words count → +12 known"),
    "cards": ("Cards made for you", "Anki Miner makes cards for your top episodes, by itself.",
              "Place an episode above the top-cards line → Making cards → 12 cards made today"),
    "junban": ("順 Anki's order", "Your new cards, in the order you'll meet their words.",
               "Preview → Reorder → the next cards come first"),
    "backfill": ("Backfill (パターン · 例文)", "Fills two empty fields on your cards, from your library.",
                 "Empty パターン and 例文 → filled"),
    "generate": ("Your journey catches up", "After you move things, your journey catches up by itself.",
                 "Move a row → the ● by Journey ↗ → it catches up in a moment, by itself"),
    "piyo": ("Piyo ぴよ", "A practice chat with your own AI, checked by Surasura.",
             "Copy the setup → paste it to your AI → play."),
    "automation": ("What runs by itself", "Seven things Surasura does for you. Each one can be turned off.", ""),
}
HELP_ALSO = {
    "current": "Its cards wait while Anki is closed",
    "cards": "Stops when: Anki closed · Surasura closed · day's limit · Stop · row below line.",
    "finished": "Finishing never marks a word known",
    "stats": "Each language has its own stats",
    "moving": "Undo: the toast's Undo, or Ctrl+Z",
    "arrivals": "A show's next episode joins it by itself",
    "groups": "Same title? asks once when two titles may be one show",
    "known": "Suspended cards count only with Count suspended cards as known on",
    "junban": "Undo the last reorder: in 順's window",
    "backfill": "Only empty fields: never one you wrote",
    "piyo": "What your AI is told goes to its company. Nothing else leaves.",
    "generate": "Known words, level or a new file: it catches up straight away.",
    # HOURS-REAL (PROVISIONAL words): the readout's "about every N hours"
    "level": "Every N hours: your shows and videos at their own length, books at your reading speed",
}
# DOCS-29 (PROVISIONAL): a card's extra line for a Japanese library, in place of its `HELP_ALSO` one (Stats' JLPT tile is
# Japanese's alone); Piyo's help, one for both languages, says whose it is
HELP_ALSO_JA = {"stats": "JLPT: how much of each level you know, and what's coming up in your library"}
HELP_JA_ONLY = "Japanese only: {line}"
# Kantan-B2 (AUDIT A3, finding 3; PROVISIONAL): with cards off, the two card cards say so and never promise cards; their
# *Open its settings* goes to the switch (`help_cards.live`)
HELP_CARDS_OFF = {"current": "What you're watching or reading now, in order.",
                  "cards": "On: Anki Miner makes cards for your top episodes by itself."}
HELP_CARDS_OFF_ALSO = "Cards made for you is off · Settings › Ahead"
HELP_CARDS_AUTO_OFF_ALSO = "Nothing runs by itself: all five circles are paused."     # C7 (PROVISIONAL)
# The tour's first card: the seven, one line each
HELP_AUTOMATION_LIST = ("Cards made for you: your top episodes", "Known words from Anki", "Your journey catching up",
                        "順 putting Anki's new cards in order", "Backfill filling empty fields",
                        "Placing new arrivals by your rules", "Finishing a show after its last episode")
HELP_AREAS = {"screens": "The screens", "library": "Your library", "words": "Your words",
              "anki": "Anki", "automatic": "What runs by itself", "more": "More"}
HELP_MARK = "?"                                           # the shared ? (`help_card.help_mark`)
HELP_MARK_TIP = "Help: {title}\n• Click: its help card"
HELP_MARK_NAME = "Help: {title}"
HELP_CAUSE_HEADING = "Why this happened"
HELP_CLIP_NAME = "Clip: {line}"
HELP_PLAY = "▶"
HELP_PLAY_TIP = "Play it once"
HELP_SETTINGS = "Open its settings"
HELP_SETTINGS_TIP = "Settings, at this part"
HELP_ALL = "All help"
HELP_ALL_TIP = "Every help card, by area"
HELP_GUIDE = "Online guide"
HELP_GUIDE_TIP = "The guide on GitHub, in your browser"
HELP_CLOSE = "Close"
HELP_CLOSE_TIP = "Close the help card (Esc)"
HELP_BACK = "Back"
HELP_BACK_TIP = "The card before"
HELP_NEXT = "Next"
HELP_NEXT_TIP = "The next card"
HELP_DONE = "Done"
HELP_DONE_TIP = "End the tour"
HELP_STEP = "{n} of {total}"
HELP_TOUR_FOOT = "Turn any off: Settings › Ahead."
HELP_LIT = "Now"                                          # the strip's card: every lit circle and its *Why*
HELP_LIT_NONE = "Nothing is running now"
HELP_LIT_LINE = "{name}: {line}"
HELP_LIT_WHY = "   {line}"
HELP_LIST_ITEM = "• {line}"
HELP_ALL_HEADING = "All help"
HELP_CARD_OPEN_TIP = "Open this help card"
# *Try it* (§6.5): a press the window already has — real, small, and undoable or read-only
HELP_TRY = {
    "sync_known": ("Update known words now", "Reads your known words from Anki now; Anki is unchanged."),
    "mine_top": ("Make cards for the top episode now", "Asks Anki Miner for the first episode above the line. Undo "
                                                       "reverts."),
    "junban": ("Open 順 to try it", "Opens 順: Try it on my cards moves your next 5 (Undo)."),
    "update_journey": ("Update my journey now", "Brings your journey up to date now; no file of yours changes."),
}
HELP_TRY_MISSING = {
    "sync_known": "Choose your Anki decks first: Settings › Known words",
    "mine_top": "Cards made for you is off, or Anki Miner isn't set up.",
    "junban": "順 isn't installed",
    "update_journey": "Add something to your library first",
}
HELP_TRY_BUSY = "Already running: your journey is being brought up to date"
HELP_CAUSE_WHY = "{line}"                                  # the card's cause line (its heading says *Why*)
HELP_CAUSE_WHY_AT = "{line} · {time}"
# the doors (§6.6) and the one-time hints (HC-3; §6.7)
HINT_CARD_WAIT = "Cards wait: {reason}"
HINT_AMBER = "A decision waits for you: press the amber circle"
HINT_AUTO_GENERATE = "Your journey is catching up by itself"
# Words made whole (だから was だ + から) that were known by their parts, marked known once (PROVISIONAL words)
WHOLE_WORDS_TIP = "Undo puts them back on your list as new words. Later: Settings › Known words, Your words."
WHOLE_WORDS_UNDONE = "Put back: they're new words on your list"
WHOLE_WORDS_UNDO_FAILED = "Couldn't put them back just now."



def whole_words_known(words):
    n, named = len(words), ", ".join(words[:3]) + (", …" if len(words) > 3 else "")
    if n == 1:
        return f"✓ {named} now counts as one word: known, as you knew its parts"
    return f"✓ {n} words now count whole ({named}): known, as you knew their parts"


# COVERAGE-SENT (PROVISIONAL): once, after the Generate that moved a word target over to sentences
HINT_COVERAGE_MOVED = "💬 Coverage % now counts sentences: your {words}% of words → {sentences}% of sentences"
HINT_WHY = {"first_card_wait": "Anki Miner makes cards only while Anki is open and free",
            "first_amber": "Amber: only you can decide; the circle takes you there.",
            "first_auto_generate": "After a move, new known words or files, your journey catches up."}
# --- end help cards

# --- the feature guide (Hoshi-S, 2026-11-12; app/qt/guide.py — every word PROVISIONAL, on Sonic's after-launch list)
GUIDE_MARK = "✦"
GUIDE_NAME = "What's new"
GUIDE_TIP = "What's new in this update\n• Click: see it, with yours first"
GUIDE_GLOW_NAME = "What's new: something new for you"
GUIDE_PANEL_NAME = "What's new"
GUIDE_HEADING = "What's new"
GUIDE_HEADING_ONE = "What's new in {version}"
GUIDE_RELEASE = "Surasura {version} · {date}"
GUIDE_RELEASE_NO_DATE = "Surasura {version}"
GUIDE_MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
GUIDE_FOR_YOU = "FOR YOU"
GUIDE_FIXES = "▸ {n} fixes and small changes"
GUIDE_FIXES_ONE = "▸ 1 fix or small change"
GUIDE_FIXES_OPEN = "▾ {n} fixes and small changes"
GUIDE_FIXES_OPEN_ONE = "▾ 1 fix or small change"
GUIDE_FIXES_TIP = "Fixes in this update\n• Click: show or hide."
GUIDE_SHOW_ME = "Show me"
GUIDE_SHOW_ME_TIP = "Where to try it\n• Click: go there, lit up"
GUIDE_SHOW_ME_NAME = "Show me: {text}"
GUIDE_NOT_HERE = "That isn't on this screen right now."
# --- end the feature guide
# --- the feature guide's path (Hoshi-S PR 2, Kantan-X's model; Mado-EZP's four stages, SPEC-r2 EZ2-1 / §0.2: every
# step acts from its own card; app/qt/next_card.py, app/qt/guide.py — every word PROVISIONAL)
GUIDE_TIP_PATH = "Your path, and what's new\n• Click: open them"
GUIDE_PATH_HEADING = "Your path"
GUIDE_PATH_NAME = "Your path, and what's new"
PATH_STAGES = {"board": "On board", "episode": "First episode", "automate": "Automate", "yours": "Make it yours"}
PATH_STAGE_NAME = "{stage}: {state}"                # a stone of the string, for screen readers
PATH_STAGE_STATES = {"done": "done", "now": "now", "later": "later"}
PATH_STRING_NAME = "Your path: {stages}"
PATH_NOW = "TO DO · {stage}"                         # the panel's one list: the stage to do now (never "NOW":
PATH_NOW_LATER = "TO DO"                             # 2.x's tier word) … (every stage done: later steps useful now)
PATH_NEWS = "NEW FOR YOU · {version}"                # … this update's notes …
PATH_LATER = "LATER ON YOUR PATH"                    # … the later stages, and steps that can't apply yet …
PATH_DONE = "DONE"                                   # … and what's done, to do again
PATH_TICK = "✓"
PATH_TICK_NAME = "{title}: done"
PATH_OPEN_NAME = "{title}: not done yet"
PATH_DO = "Do it"                                    # a step's own press, in the panel
PATH_DO_NAME = "{press}: {title}"                    # … for screen readers
PATH_AGAIN = "Again"                                 # … a done step's, to do it again
# Kantan-S2 (Sonic 2026-11-13: past steps to try again, steps that can't apply now; no subtitles — a step's line is
# behind its ?; every word PROVISIONAL)
PATH_ABOUT_NAME = "About {title}"                    # a step's ? (its line), for screen readers
PATH_THEN = {            # said in the bar once a press lands where the step's own press is elsewhere (S2 r2 #1)
    "audiobook": "Open the book's ⋯ → Its audiobook… to line it up",
}
PATH_LATER_NAME = "{title}: not yet. {when}"
PATH_WHEN = {            # id -> when a step applies (its ? while it can't yet)
    "words": "Once your journey is made",
    "watch": "Once a show is in your library",
    "cards": "Once a show is in your library",
    "junban": "Once Anki is connected and has your cards",
    "backfill": "Once you have cards in Anki",
    "loop": "Once your cards are in Anki and synced",
    "yours": "Once your first cards are made",
    "audiobook": "Once a book is in Current",
    "hato": "Once a new episode waits for its subtitles",
    "piyo": "Once three episodes are Done",
}
PATH_STEPS = {           # id -> (title, the line behind its ?)
    "words": ("See the words before you watch", "Open them, each with a line from the episode."),
    "watch": ("Watch it, then press Done", "Its words count as seen, and the next episode moves up."),
    "cards": ("Cards made for you", "Anki Miner makes a card for each new word: the line, its audio and a picture. "
              "It's free and needs Anki open."),
    "junban": ("Put Anki's new cards in your order", "順 orders them by how often your shows use each word."),
    "backfill": ("Let your cards show how each word is used",
                 "Your cards can carry the word's usual patterns (パターン) and more lines from your shows (例文)."),
    # Mado-LT (WL-9, PROVISIONAL words): the ? line is the loop's sheet — one line, the moves by what you do
    # SWAP-GREEN f (PROVISIONAL): only deleting a card asks why
    "loop": ("Tell Surasura from your phone", "In Anki, suspend a card and mark it, or flag it: Surasura follows at the "
             "next sync. Only deleting a card asks why."),
    "yours": ("Pick which words get a card", "Which words Anki Miner makes cards from: its choice in Settings."),
    "audiobook": ("Line up a book with its audiobook",
    "Its cards get the narrator's voice: the book's ⋯ → Its audiobook…"),
    "hato": ("Get subtitles for a video that has none", "hato finds them, on your yes."),
    "piyo": ("Practice your words with your AI", "Piyo ぴよ chats with you using the words you're learning."),
}
# each step's own press (§0.2: it does the step, from the card or the panel) -> (words, its hover)
PATH_PRESS = {
    "words": ("Open {ep}'s words ↗", "Your journey, in the browser, on this episode\n• Click: open it"),
    "words-any": ("Open your words ↗", "Your journey, in the browser\n• Click: open it"),
    "watch": ("▶ Watch {ep}", "Plays it, as Up Next's ▶ does\n• Click: play it"),
    "done": ("✓ Done", "Watched it: its words count as seen\n• Click: mark it Done, as Up Next's Done does"),
    "mine": ("Make {title}'s cards", "Anki Miner makes this episode's cards now (Undo in its toast)\n• Click: start"),
    "mine-any": ("Make your top episode's cards", "Anki Miner makes the top episode's cards now (Undo in its toast)\n"
                                                   "• Click: start"),
    "cards-on": ("Turn on cards made for you", "Anki Miner makes cards for your top episodes, by itself\n"
                                               "• Click: turn it on"),
    "automation": ("Resume all", "Everything is paused, so no cards are made\n"     # FRICTION-SETTINGS C7: an old
                                 "• Click: resume all five"),                          # file's D29 off (PROVISIONAL)
    "miner": ("Set up Anki Miner", "Anki Miner makes your cards. It's free\n• Click: set it up, here"),
    "junban": ("Preview my deck", "順's window: today's order beside yours, before anything moves\n• Click: open it"),
    "junban-again": ("See what it did", "順's window: its last run, with Undo\n• Click: open it"),
    "backfill": ("Preview", "Backfill's window: what it would fill, before anything is written\n• Click: open it"),
    "loop": ("See your moves", "What Suspend + Mark and each flag mean\n• Click: its place in Settings"),
    "yours": ("Pick your cards", "Which words get a card\n• Click: its choice in Settings"),
    "audiobook": ("Go to your book", "On Current: the book's ⋯ → Its audiobook…\n• Click: go there"),
    "hato": ("Set up hato", "hato finds subtitles on your yes\n• Click: its place in Settings"),
    "piyo": ("Set up Piyo", "Piyo chats with your AI using your words\n• Click: its place in Settings"),
}
PATH_DO_TIPS = {         # a step's *Do it* in the panel -> what its press does
    "words": "Opens your journey on Up Next's episode\n• Click: open it",
    "watch": "Plays Up Next's episode\n• Click: play it",
    "cards": "Makes the top episode's cards (or sets Anki Miner up first)\n• Click: do it",
    "junban": "Opens 順's window: your deck's order, before anything moves\n• Click: open it",
    "backfill": "Opens Backfill's window: what it would fill, before anything is written\n• Click: open it",
    "loop": "What Suspend + Mark and each flag mean\n• Click: its place in Settings",
    "yours": "Which words get a card\n• Click: its choice in Settings",
    "audiobook": "On Current: the book's ⋯ → Its audiobook…\n• Click: go there",
    "hato": "hato finds subtitles on your yes\n• Click: its place in Settings",
    "piyo": "Piyo chats with your AI using your words\n• Click: its place in Settings",
}
PATH_NO_EPISODE = "No episode is up next yet."       # the bar, when a step's press needs Up Next's episode
NEXT_NAME = "Your next step"
NEXT_ABOUT_NAME = "About this step"                  # the card's ? (its line), for screen readers
NEXT_STAGE = "NEXT · {stage}"                        # the eyebrow over the four stones
NEXT_READY = "NEW FOR YOU"
NEXT_SHOW_ME = "Show me"
NEXT_SHOW_ME_TIP = "Where this press also lives, for next time\n• Click: light it up (nothing is pressed)"
NEXT_NOT_NOW = "Not now"
NEXT_NOT_NOW_TIP = "Set this step aside\n• It stays in ✦ → Your path"
NEXT_OWN_CARDS = "I make my own cards"
NEXT_OWN_CARDS_TIP = "You mine cards by hand\n• Click: this step counts as done"
NEXT_MADE = "✓ YOUR FIRST CARDS ARE MADE"
NEXT_MADE_WHERE = "Later steps: ✦ → Your path"      # in sight: where the path lives once this card is put away
NEXT_MADE_LINE = "From here, Surasura shows a next step only when one becomes useful. The rest is under ✦."
NEXT_OK = "OK"
NEXT_OK_TIP = "Put this card away"
# --- end the feature guide's path
# --- the flagged sentences in Send report (journey v3 SPEC §4, J-FLAGS; words PROVISIONAL)
REPORT_NEXT = "Goes with your next report: {what}"         # SEND-EASY: what waits, each kind once (PROVISIONAL)
REPORT_NEXT_FLAGS = ("1 sentence you flagged", "{n} sentences you flagged")
REPORT_NEXT_SWAPS = ("1 swap", "{n} swaps")
REPORT_NEXT_CARDS = ("1 card you didn't want", "{n} cards you didn't want")
REPORT_FLAGS_LINE_TIP = ("What you flagged, swapped or didn't want, waiting to go\n"
                         "• Send report shows each one before it goes")
REPORT_FLAGS_HEADING = "Sentences you flagged: untick one to leave it out of this report"
REPORT_FLAGS_TIP = ("Each ticked sentence goes with this report\n• Click or Space: tick or untick\n"
                    "• Unticked: left out this time, still flagged for your next report")
REPORT_FLAGS_NAME = "Sentences you flagged"
REPORT_FLAG_REASONS = {"parsing": "Parsing looks wrong", "too_long": "Too long", "bad_audio": "Bad audio",
                       "wrong_sentence": "Wrong sentence for this word", "other": "Other"}
REPORT_FLAG_NOTE = "Note: {note}"
REPORT_FLAG_SPLIT = "Surasura read it as: {split}"
REPORT_FLAG_ROW_NAME = "{state}: {line}"           # a line, for screen readers
REPORT_FLAG_TICKED = "Goes"
REPORT_FLAG_UNTICKED = "Left out"
REPORT_FLAGS_NONE_TIP = "Nothing is ticked and no report is saved, so there's nothing to send"
# --- end the flagged sentences in Send report
# --- the learner's swaps in Send report (SWAPS-REPORT, OPEN-FOR-SONIC § 92; words PROVISIONAL)
REPORT_SWAPS_HEADING = "Swaps you asked for: untick one to leave it out of this report"
REPORT_SWAPS_TIP = ("Each ticked swap goes with this report: the word, its old sentence and the new one\n"
                    "• Click or Space: tick or untick\n• Each swap goes once; again only when it changes")
REPORT_SWAPS_NAME = "Swaps you asked for"
REPORT_SWAP_NEW = "→ {line}"
REPORT_SWAP_NO_OLD = "(its old sentence isn't known)"
REPORT_SWAP_NO_NEW = "→ (no new sentence yet)"
REPORT_SWAP_ASKED = "asked {when}"
REPORT_SWAP_STATES = {"waiting": "waiting", "made": "made", "dropped": "dropped", "undone": "undone"}
REPORT_SWAP_WHY = {"known": "the word is Known now", "ignored": "the word is Ignored now",
                   "taken back": "taken back in Anki", "undone": "undone"}
REPORT_SWAP_STATE_WHY = "{state} ({why})"
# --- end the learner's swaps in Send report
# --- the cards the learner didn't want, in Send report (SEND-EASY, 3.0.19; words PROVISIONAL)
REPORT_CARDS_HEADING = "Cards you didn't want: untick one to leave it out of this report"
REPORT_CARDS_TIP = ("Each ticked card goes with this report: its word, its sentence and why\n"
                    "• Click or Space: tick or untick\n• Each card goes once; again only when its answer changes")
REPORT_CARDS_NAME = "Cards you didn't want"
REPORT_CARD_NO_SENTENCE = "(its sentence isn't known)"
REPORT_CARD_WHY = {"ignore": "Ignore", "known": "Known"}
REPORT_CARD_BY = {"flag": "flagged in Anki {when}", "deleted": "deleted {when}"}
# --- end the cards the learner didn't want

# --- J-STONES (3.0.19; journey v3 SPEC §2.4): pre-studied on the window's stones, and *1 card* (the plural fix)
ROWS_STONE_STATE_ONE = " · 1 card in Anki"                 # `ROWS_STONE_STATE["raw"]` for one card: never *1 cards*
ROWS_STONE_PRE = "\n✧ Pre-studied on {date}"              # a stone's tip: its words gone through before it was watched
ROWS_STONE_PRE_NEW = {False: "\n● {n} new words since you pre-studied it",     # PRESTUDY-NEW: the lit core's line
                      True: "\n● 1 new word since you pre-studied it"}         # (PROVISIONAL: Sonic's Q8)
ROWS_STONE_PRE_MINE = "\n• ⋯ ⛏ Mine these {n}"                # FIX-PRESTUDY: where the lit core's words are mined
ITEM_EP_MINE_NEW = ("⛏ Mine these {n}", "● {n} new since you pre-studied {ep}\n• Their cards are made now, with its other "
                    "new words'")                    # (PROVISIONAL; on a mined part it is *Mine the new words* too)
ITEM_EP_MINING = "⛏ Mining {n} new from {ep}…"                       # at the press: pending
ITEM_EP_MINED = {"asked": "⛏ {n} new from {ep}: cards on their way", "none": "⛏ Nothing new waits in {ep}",
                 "later": "⛏ {n} new from {ep}: gone through · cards when it’s mined"}   # (no job queued now)
ITEM_EP_MINE_FAILED = "⛏ Couldn't mine the new words of {ep}: try again in a moment"
ROWS_STONE_PRE_NAMES = "✧ Pre-studied: {names}"            # a cut group's, the ore's or a Finished row's hover
ROWS_STONE_PRE_JOIN = " · "
ROWS_STONE_PRE_MORE = " …"                                 # past ROWS_STONE_PRE_SHOWN names
ROWS_STONE_PRE_SHOWN = 6
# --- end J-STONES
# --- SPOILER-SAFE (B2, mock B2; PROVISIONAL words): a stone's tip while *Spoilers* counts its sentences as watched
ROWS_STONE_COUNTED = "Before {label}: its sentences can be used"     # unwatched, before its show's newest watched one
ROWS_STONE_SEEN = "Seen before: its sentences can be used"           # a title marked ⋯ *Seen it before*

# --- 鵜 Ukai's pairing: the Allow card (UKAI-S1, Ukai SPEC §0 U4; shown only while `door.EXTENSION_ON`; words
#     PROVISIONAL)
UKAI_ALLOW_TITLE = "Allow 鵜 Ukai to send to Surasura?"
UKAI_ALLOW_STORE = "Ukai from the {store}."
UKAI_ALLOW_UNPACKED = ("⚠ Ukai loaded unpacked (Developer mode): allow it only if you loaded it yourself and just "
                       "asked to pair it from Ukai's menu.")
UKAI_ALLOW_REPLACES = "It takes the place of the Ukai paired now."
UKAI_ALLOW_YES = "Allow"
UKAI_ALLOW_YES_TIP = ("Ukai sends the subtitles you watch to your library, on this computer only\n"
                      "• Forget Ukai in Settings undoes it")
UKAI_ALLOW_NO = "Not now"
UKAI_ALLOW_NO_TIP = "Nothing is paired: ask again from Ukai's menu (Esc)"
# --- end Ukai's pairing
# --- WL-5: *Best to mine next* (WHITELIST SPEC § 5 + Part 2; every word PROVISIONAL): the link at the right end of
# Current's heading while *Word list* is chosen, and its sheet
BEST_LINK_TIP = "Best to mine next"
BEST_LINK_NAME = "Best to mine next"
BEST_HEADING = "Best to mine next"
BEST_NAME = "Best to mine next: your titles by new words an hour"
BEST_CLOSE = "✕"
BEST_CLOSE_NAME = "Close Best to mine next"
BEST_CLOSE_TIP = "Close (Esc, or click anywhere outside it)"
BEST_VIEWS = {"whole": "Whole show", "next": "Next 2 hours"}
BEST_VIEW_TIPS = {"whole": "New words an hour from where you are to its end\n• Which title to start, if you'll finish it",
                  "next": "New words an hour in each title's next 2 hours\n• Which title to watch next"}
BEST_SUB = {"whole": "New words an hour to its end · your word list",
            "next": "New words an hour in its next 2 hours · your word list"}
BEST_TIERS = {"now": "Current", "soon": "Soon", "goal": "Goal"}
BEST_META = "{n} new · {hours}"
BEST_META_REST = "rest: {n} new · {hours}"
BEST_RATE = "{rate} /h"
BEST_ROW_NAME = "{rank}. {title} · {meta} · {rate}"          # a row's accessible name
BEST_TIP = ("{title}: about {rate} new words an hour\n{n} new in {hours} ({files} files) · counted as if it were at "
            "the top of Current")
BEST_TIP_SHORT = "\nUnder 30 minutes in all: listed after the rest"
BEST_HOURS = "{h} h {m:02d}"
BEST_MINUTES = "{m} min"
BEST_UP = "↑"
BEST_UP_TIP = "To the top of Current"
BEST_UP_HERE_TIP = "At the top of Current already"
BEST_UP_NAME = "Move {title} to the top of Current"
BEST_GONE = "{title} has moved since these ranks were counted: nothing moved"
BEST_AT_TOP = "{title} is at the top of Current already"
BEST_SHOW_ALL = "Show all {n} ›"
BEST_SHOW_ALL_TIP = "Every title, ranked"
BEST_SHOW_ALL_NAME = "Show every title"          # *Show all*'s name before the first ranks (its text follows them)
BEST_COUNTING = "Counting your titles' new words…"
BEST_NOTHING = "Nothing to rank yet: Generate first"
# --- end WL-5
STATS_CATEGORY_NAMES = {"word_choice": "Word choice", "word_order": "Word order", "grammar": "Grammar",
                        "politeness": "Politeness", "spelling": "Spelling", "particles": "Particles",
                        "reading": "Readings", "measure_words": "Measure words", "aspect": "Aspect"}
# Achievements
ACH_TOGO = "{togo} words to go. At your pace, about {when}."
ACH_TOGO_NO_PACE = "{togo} words to go."
ACH_PAST_ALL = "{now} words: past the last milestone."
ACH_PACE = "You added about {n} words a month over the last three months."
ACH_NO_PACE = "No new known words in the last three months, so there's no forecast yet."
ACH_RING_WORDS = "words you know"
ACH_PIYO_DAYS = ("{n} day", "{n} days")
ACH_ROAD = "Your road so far"
ACH_ROAD_STEPS = {"started": "Started", "finished-1": "First title finished", "hours-100": "100 hours",
                  "cards-1000": "1,000 cards", "words": "{n} words", "today": "Today", "next": "{n} words"}
ACH_COUNT = "· {n} of {of} earned"
ACH_NAMES = {"words": "{need} words", "hours": "{need} hours", "finished": "{need} titles finished",
             "finished-hours": "{need} hours in Finished", "sweep": "Every word known", "cards": "{need} cards",
             "wide-net": "Wide net", "piyo-first": "First round", "piyo-answers": "{need} answers",
             "piyo-right": "{need} right", "piyo-week": "A week in a row"}
ACH_DESCS = {"words": "Know {need} words", "hours": "Watch for {need} hours", "finished": "Move {need} titles to Finished",
             "finished-hours": "{need} hours in finished titles", "sweep": "An episode you watched with no new words left",
             "cards": "Make {need} cards", "wide-net": "Cards from {need} different titles",
             "piyo-first": "Finish a practice round with Piyo", "piyo-answers": "Answer {need} practice questions",
             "piyo-right": "{need} right answers with Piyo", "piyo-week": "Practise {need} days running"}
ACH_FIRST_FINISH = ("First finish", "Move a title to Finished")
ACH_EARNED = "Earned {month}"
ACH_EARNED_UNDATED = "Earned"
ACH_PROGRESS = "{have} of {need}"
ACH_MARK_EARNED = "✓"
ACH_MARK_RARE = "★"
ACH_MARK_PCT = "{pct}%"
ACH_NAME = "{name}: {state}"
# Overview: close to unlocking
# --- STATS-ADAPT (2026-12-17): the tab in the design language — one scrolling page, a question per section, its one
# picture, a readout, the fold (TheForge tracks/window/work/stats-adapt/DESIGN.md). Every word PROVISIONAL.
STATS_HEAD_WHY = "Each language keeps its own stats: nothing is added together across languages."
STATS_QUESTIONS = {"overview": "How far have you come?", "media": "How well do you know each title?",
                   "hours": "Where did your hours go?", "words": "How do your words and cards add up?",
                   "piyo": "How is practice with Piyo going?", "achievements": "What's your next milestone?",
                   "jlpt": "How much of {level} do you know?"}
STATS_WHY = {
    "overview": "Known words come from your known-words list, by the month each became known.",
    "media": "From your last Generate. Lines you follow: lines where you know every word.",
    "hours": ("Each watched episode counts its own length; a book, your reading time from its length. A title moved "
              "into Finished counts in the month you moved it; a Finished import counts 0 h."),
    "words": "Cards are the ones Surasura made: a word counts once for each episode it came from.",
    "piyo": "Brighter days had more answers. A skill's level, 0 to 5, comes from its newest 20 answers.",
    "achievements": "Counted from what you have now: a deck change, a Demote or an unwatched episode can take one back.",
    "jlpt": "From a community word list (OpenJLPT). The JLPT itself publishes none.",
}
STATS_KNOWN_COUNT = "known"
STATS_IN_CURRENT_PCT = "of the words in Current"
STATS_WATCHED = "watched"
STATS_CARDS_MADE = "cards made"
STATS_ANSWERS_90 = "answers, last 90 days"
STATS_IN_A_ROW = "in a row"
STATS_LATELY = "lately right"
STATS_A_MONTH_TIP = "The average of the last 3 months"
STATS_CHART_STONE = "{n}"
STATS_CHART_NAME = "Known words over time"
STATS_ANSWER = {"overview": "{n} known", "media": ("{n} title", "{n} titles"), "hours": "≈ {h:.0f} h",
                "words": ("{n} card", "{n} cards"), "piyo": ("{n} day", "{n} days"), "achievements": "{n} so far",
                "jlpt": "{level} · {pct} %"}
STATS_STATUS_CHOICE = (("all", "All", "Every title"), ("current", "Current", "Titles with an episode in Current"),
                       ("finished", "Finished", "Titles in Finished"),
                       ("ready", "✓ Ready", "Titles in Current with an episode whose every word you've learned\n"
                                                    "• None yet: each title's next episode, with its words to learn"))
STATS_STATUS_CHOICE_NAME = "Which titles"
STATS_KIND_CHIP_TIP = "Shows only {kind}\n• Press it again for every kind"
STATS_SORT_TIP = "{help}\n• Press to sort by it; again for the other way"
STATS_SORT_BY = {1: "known", 2: "lines", 3: "easiest", 4: "hours"}      # a column's head -> its order
STATS_READY_ROW = "✓ {n} ready"
STATS_LEARN_ROW = "next: {n} to learn"     # ✓ Ready's fallback (OPEN 72 c): no title has a ready one
STATS_EPS_NONE = "✓ no new words"
STATS_FOLD_TIP = "More: {what}"
STATS_FOLD_FEWER = "Fewer: {what}"
STATS_FOLD_WHAT = {"media": "every title that matches", "hours": "In Finished, by title",
                   "words": "where your cards came from", "piyo": "right answers a week and what trips you up",
                   "achievements": "the ones further off", "jlpt": "the words Surasura can't count yet"}
STATS_FIN_BY_TITLE = "In Finished, by title"
STATS_BY_KIND_HEAD = "By kind"
STATS_ROUNDS_KEPT_ROW = "Rounds kept, last 90 days"
STATS_SKILL_LEVEL = "{level} of 5"
STATS_SKILL_STONES = "{skill}: level {level} of 5"
STATS_PIYO_TAG_WHY = {"light": "Quick exercises only so far. Piyo's workouts and chats fill in the other skills."}
STATS_PIYO_NONE_STATE = "No practice yet"
# --- STATS-ADAPT round 2 (2026-12-17; TheForge tracks/window/work/stats-adapt/DESIGN2.md): the board of six tiles, the
# rail a detail opens under, the record, four figures from what is kept. Every word PROVISIONAL.
STATS_TILES = {"overview": "How far", "achievements": "Milestone", "media": "Titles", "hours": "Hours",
               "words": "Words & cards", "piyo": "Piyo", "jlpt": "JLPT"}
STATS_TILE_TIP = "{name}: {figure}\n• Press to open it"
STATS_TILE_TIP_BARE = "{name}\n• Press to open it"
STATS_BOARD_NAME = "Your stats at a glance"
STATS_RAIL_NAME = "Stats sections"
STATS_RAIL_TIP = "{name}: {figure}\n• Press to open it"
STATS_RAIL_BACK = "‹"
STATS_RAIL_BACK_TIP = "Back: every section at a glance"
STATS_RAIL_CLOSE = "✕"
STATS_RAIL_CLOSE_TIP = "Close: every section at a glance"
STATS_LIBRARY_PCT = "of every word in your library"
STATS_LIBRARY_TIP = ("Running words, not different words: every word your library uses, counted each time, as your last "
                     "Generate counted it.")
STATS_PASSED_VALUE = "≈ {v}"
STATS_PASSED = "words heard and read"
STATS_PASSED_TIP = "The words of every episode you have watched, as your last Generate counted them. A rewatch counts once."
STATS_MILLIONS = "{v:.1f} M"
STATS_THOUSANDS = "{v:.0f} K"
STATS_THEN_NOW = {"done": "{then} % when you finished it → {now} % today",
                  "added": "{then} % when it came in → {now} % today",
                  "prior": "{then} % in {month} → {now} % today"}
STATS_THEN_NOW_TILE = "{title} grew {then} → {now} %"
STATS_TITLE_COVER_TIP = "{title} · {pct} % you know"       # a Titles tile cover's hover (TITLES-COVERS)
STATS_TILE_UNITS = {"media": "you know in Current", "hours": "a month, lately", "words": "cards you made",
                    "piyo": "days in a row", "jlpt": "{pct} % you know"}
# YARDSTICK (PROVISIONAL: the learner-visible words wait on Sonic's look) — the JLPT tile and its section
JLPT_WAITING_LINE = "{swatch} {n} {level} words coming up"        # STATS-BUILD 4A: the mid tone's swatch is its legend
JLPT_SWATCH = "<span style='color:{colour}'>■</span>"
JLPT_BAR_TIP = "{level} · you know {known} of {total}\n• {waiting} more are coming up in your library"
JLPT_BAR_TILE_TIP = JLPT_BAR_TIP + "\n• Press to open it"
JLPT_BAR_FIGURE = ("{pct} %", "{known} of {of}")                   # 4A: each bar's end, *83 % · 506 of 611*
JLPT_ALL_KNOWN = "You know most of every level"
JLPT_VIEWS = (("words", "Words"), ("grammar", "〜 Grammar"))
JLPT_VIEW_TIP = {"words": "The level's words: known, coming up in your library, not in it yet",
                 "grammar": "The grammar your content uses that you haven't met yet"}
JLPT_GRAMMAR_QUESTION = "Which grammar is waiting in your content?"
JLPT_FILTERS = (("known", "Known"), ("waiting", "Coming up"), ("absent", "Not in your library"))
JLPT_FILTER_TIP = "Shows only the words {what}\n• Press it again for every word"
JLPT_FILTER_WHAT = {"known": "you know", "waiting": "your library holds that you don't know yet",
                    "absent": "your library doesn't hold yet"}
JLPT_CELL_STATE = {"known": "✓ You know it", "waiting": ("In your library {n}×", "In your library {n}×"),
                   "aside": "On your Ignore list", "absent": "Not in your library yet", "apart": "Not counted yet"}
# STATS-BUILD (Sonic's 1B, 3A + 3B, 2026-12-19; PROVISIONAL words): the panel beside the grid, the grid's groups
JLPT_PANEL_NAME = "The word you rest on"
JLPT_PANEL_EMPTY = "Rest on a word: its meaning, your lines"
JLPT_PANEL_KNOW = "✓"
JLPT_PANEL_KNOW_TIP = "Known\n• You know this word: it leaves Coming up"
JLPT_PANEL_KNOW_APART_TIP = "Known\n• You know this word: it counts in its level"
JLPT_PANEL_CARD = "⛏"
JLPT_PANEL_CARD_TIP = "Card\n• Anki Miner makes its card from one of your lines"
JLPT_PANEL_ON_WAY = "⏳"
JLPT_PANEL_ON_WAY_TIP = "Card on its way"
JLPT_PANEL_NO_LINES = "None of your lines holds it yet"
JLPT_WORD_KNOWN_TOAST = "{word}: marked as known"
JLPT_CARD_DROPPED = {"known": "{word}: you know it, so no card", "ignored": "{word} is on your Ignore list: no card"}
JLPT_GROUP_FIRST = "First in {show}"
JLPT_GROUP_THEN = "Then in {show}"
JLPT_GROUP_REST = "Later"
JLPT_GROUP_COUNT = "  ·  {n}"
JLPT_APART = ("{n} word Surasura can't count yet", "{n} words Surasura can't count yet")
JLPT_APART_TIP = "Phrases, numbers and words read another way: Surasura doesn't count them as one word yet"
JLPT_READING = "Reading your library…"
JLPT_NO_GENERATE = "Run a Generate to find the grammar in your content."
JLPT_WAITING_HEAD = "Waiting in your content"
JLPT_UNLOCKS = ("unlocks {clear} line · {files} title", "unlocks {clear} lines · {files} titles")
JLPT_UNLOCKS_TIP = "Lines where you know every word: this grammar is the one new thing"
# a grammar point's example line (marked) and, quieter, the title it is from (rich text)
JLPT_EXAMPLE_LINE = "{line}&nbsp;&nbsp;<span style='color:{faint}'>{title}</span>"
JLPT_PLAIN_TIP = "≈ also an ordinary word: counted only where it ends the line"
JLPT_KNOW = "✓"
JLPT_KNOW_TIP = "I know this\n• Moves it to Met"
JLPT_KNOW_KEY = "Space: I know this"
JLPT_KNOWN_TOAST = "{pattern}: marked as known"
JLPT_MET = "✓ Met"
JLPT_MET_TIP = "Grammar in what you finished or watched, and grammar you marked known"
JLPT_BASICS = "Everywhere"
JLPT_BASICS_TIP = "Grammar on more than one line in twenty: you meet it all the time"
JLPT_ABSENT_GRAMMAR = "Not in your library yet"
JLPT_UNREAD = "Getting ready: {n} files still to read for grammar"     # PROVISIONAL (the one-time grammar fill)
STATS_TILE_HOURS = "≈ {h:.0f} h"
STATS_TILE_BEST = "best month {month}"
STATS_TILE_NO_CARDS = "No cards made yet"
STATS_TILE_RIGHT = "you got {right} of {of}"
STATS_TILE_NO_PIYO = "No practice yet"
STATS_TILE_EMPTY = "Nothing yet"
STATS_NEEDED_HEAD = "The words you needed most"
STATS_NEEDED_TIMES = ("{n} time in your library", "{n} times in your library")
STATS_NEEDED_KNOWN = "known since {month}"
STATS_NEEDED_TIP = "{word}: {times}, {known}"
STATS_NEEDED_WHY = ("Words you came to know in the last 12 months, by how often your library uses them now. "
                    "Uses are counted today, not before you learned them.\n"
                    "• Left out: grammar, and words your first Anki sync brought in")
STATS_UKAI_VALUE = "{h:.0f} h"
STATS_UKAI = "in your browser, timed by Ukai"
STATS_UKAI_TIP = "Real time on the clock, since Ukai began timing: only while Ukai is paired."
ACH_DONE_HEAD = "What you have done · {n}"     # {n}: *17 so far* or *17 of 35* (stats_ach.ACH_COUNT)
ACH_EARLIER = "Earlier"
ACH_HAVE_OF = "{have} of {need}"
ACH_ENTRY = "{name}"
ACH_JOIN = "·"
ACH_ENTRY_WHAT = "{name} · {what}"
ACH_ENTRY_TIP = "{desc}: {month}"
ACH_ENTRY_NAME = "{month}: {names}"
ACH_RECORD_NAME = "What you have done"
ACH_NEXT_NAME = "{name}: {have} of {need}"
STATS_ROAD_NAME = "Your road so far"
STATS_ROAD_MORE = "＋{n}"
# --- round 3 (STATS-ADAPT, Sonic 12-17; DESIGN3.md) -------------------------------------------------------------- #
STATS_KNOWN_WORDS = "words you know"
STATS_IMMERSED_VALUE = "≈ {h:,.0f} h"
STATS_IMMERSED = "immersed"
STATS_IMMERSED_HEAD = "Time immersed"
STATS_IMMERSED_TIP = ("Shows, audio and reading, counted once a title. A title's time is the longer of its own length "
                      "(reading from your reading speed) and the minutes Ukai timed on it; videos only Ukai saw are added.")
STATS_QUIET_LINE = "You know {pct} % of every word in your library · you have heard and read ≈ {v}"
STATS_CHART_HOURS_TIP = "{month}: ≈ {h:.0f} h"
ACH_SO_FAR = "{n} so far"
ACH_OF_TOTAL = "{n} of {of}"
ACH_LATEST = "latest · {name}"
ACH_FIRST_NEXT = "Your first is next ›"
ACH_ROAD_HEAD = "YOUR ROAD"
ACH_ROAD_EARNED_TIP = "{name} · {month}"
ACH_ROAD_MORE_TIP = "{n} earlier: see What you have done"
ACH_NEXT_TOGO = "{togo} to go · ≈ {when}"
ACH_NEXT_TOGO_NO_PACE = "{togo} to go"
ACH_REACH = "within reach ≈ {month}"
ACH_REACH_NOW = "within reach now"
ACH_REACH_TIP = ("A Goal title: you would know {pct} % of its words by then, at the pace it has been rising. "
                 "From your Generates' own numbers.")
ACH_NEXT_STONE_TIP = "{name}: {line}"
STATS_FINISHED_HEAD = "What you finished · {n}"
STATS_COVER_MONTH_BEFORE = "‹ {month}"
STATS_COVER_TIP = "{title} · finished {month} · ≈ {h:.0f} h"
STATS_COVER_TIP_BEFORE = "{title} · finished before {month}: it came in already finished · ≈ {h:.0f} h"
STATS_COVER_TIP_UNDATED = "{title} · finished · ≈ {h:.0f} h"
STATS_COVERS_MORE = "＋{n} ›"
STATS_COVERS_MORE_TIP = "{n} more finished titles: open Titles"
STATS_COVERS_NAME = "Titles you finished"
STATS_TILE_NEWEST = "you finished {title} · {month}"
STATS_UKAI_ONLY = "{h:.0f} h only Ukai saw"
STATS_READING_TIP = "From your reading speed. Press to change it, or measure it again, in Settings."
# --- round 5 (STATS-ADAPT, Sonic 12-17: "a surasura progress tracker", DESIGN5.md) ------------------------------- #
STATS_BIRD_NAME = "Surasura's bird: you, on your way"
STATS_GREET_NEW = "Month 1. It all counts from here."
STATS_GREET_MILESTONE = "{when}, and new this month: {name}."
STATS_GREET_STEADY = "{when}, and you are still here."
STATS_GREET_MONTH = "Month {n}"
STATS_GREET_YEAR = "Year {n}"
STATS_CELL_NAME = "{figure} {caption}"           # a readout cell's accessible name
STATS_FIGURE_NAME = "{title}: {words}"         # a figure row's accessible name
STATS_HEAD_SINCE = "Since {month}."
ACH_BEHIND = "{n} behind you"
# STATS-BUILD (Sonic's 6A, 2026-12-19): the opened milestone's channels, one a milestone ahead (PROVISIONAL words)
ACH_CHANNELS_NAME = "Your next milestones"
ACH_CHANNEL_GOAL = "a Goal title · {pct} % known"
ACH_CHANNEL_GOAL_NO_PCT = "a Goal title"
ACH_ROAD_SAYS = "{name}: {where} · {togo}{when}"         # a road row's accessible name ({when}: " <when>" or "")
ACH_CHANNEL_REACH = "within reach"
ACH_CHANNEL_WHEN = "≈ {when}"
ACH_CHANNEL_NOW = "now"
ACH_NEW = "✦ new · {name}"
ACH_DID_THIS = "✦ you did this · this month"
ACH_TOGO_ONLY = "{togo} to go"

# --- FIRST-START (3.0.29): the window while an update reads every file again (`getting_ready.py`; every word PROVISIONAL)
READY_TITLE = "Getting your library ready"
READY_HELP_MARK = "?"
READY_HELP = "This update reads every file once more. The rest of Surasura waits, so it goes faster."
READY_VERSION = "Surasura {version}"                        # the act's lead (caps)
READY_STONES = ("Opened", "Your files", "Your list", "Ready")
READY_DONE_MARK = "✓"                                       # under a stone done
READY_FILES_COUNT = "{done:,} / {total:,}"
READY_READING = "Reading your files"                       # before the first count
READY_READING_N = "Reading {total:,} files"                # before a time can be told (READY_GUESS_AFTER_S)
READY_PERCENT = "{percent} %"
READY_PERCENT_CAP = "done"
READY_LEFT = "≈ {minutes} min"
READY_LEFT_UNDER = "< 1 min"
READY_LEFT_CAP = "left"
READY_LIST = "Making your list"
READY_PAUSED = "{what} · paused"                           # NEEDS-TRUE: ス paused (as `PAUSED_HELD`), over PHASE_RESUME's button
READY_WAITS_NAME = "Waits"
READY_WAITS_CHIPS = (("鉱", "Cards"), ("順", "Order"), ("◆", "Anki sync"), ("届", "New arrivals"))
READY_WAITS_CIRCLES = ("miner", "junban", "anki", "arrivals")     # ... each chip's circle: paused, its tip is PAUSED_WAITS
READY_WAITS_TIP = "Waits until your library is ready, then goes on by itself"
READY_CHIP = "<span style='color:{faint}'>{glyph}</span>&nbsp;{word}"   # a Waits chip: its glyph faint
READY_CHIP_NAME = "{word}: {tip}"
READY_MEANWHILE_NAME = "Meanwhile"
READY_SETTINGS = "⚙ Settings"
READY_SETTINGS_TIP = "Open Settings while your library gets ready"
READY_TOOLS = "Tools"
READY_TOOLS_TIP = "Open Tools while your library gets ready"
READY_ANYWAY = "Open my list anyway ›"
READY_ANYWAY_TIP = "Show the list as it was before this update. It is out of date until your library is ready."
READY_DONE = "✓ Your list is up to date · {took}"
