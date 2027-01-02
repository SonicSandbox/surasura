"""Every word the setup wizard shows (W3.5 part 3; the signed draft `wizard-draft/WIZARD-DRAFT.md`, WZ-1…WZ-7, RS-7).

One table, so the wizard can be translated with the rest of the window (`app/qt/strings.py` is the window's; the wizard
keeps its own, as a module keeps its `qt_strings.py`). RS-7: the title says the benefit, at most one short line under
it, nothing about what's under the hood; anything longer is a tooltip, with its action on a "• " line of its own.
"""
from app import ankiconnect_addon as _addon

# --- the frame -------------------------------------------------------------------------------------------------------- #
NAME = "Setting up Surasura"
FINISH_LATER = "Finish later"
# FIRST-HOUR (PROVISIONAL): a first setup comes back by itself at the next start (`setup_wizard.reopen_at`), never in
# Settings' own walk; a finished one, or one brought over from Surasura 2 (shown once), doesn't come back
FINISH_LATER_TIP = ("Close setup, go to your list.\n• It comes back the next time you open Surasura, after the last step "
                    "you saved.")
CLOSE_SETUP_TIP = "Close setup. What you saved stays.\n• The rest any time: Settings"
BACK = "Back"
BACK_TIP = "The step before. Your choices stay as you left them."
SKIP = "Skip"
SKIP_TIP = "Skip this step; nothing changes. Set it in Settings later."
NEXT = "Next"
NEXT_TIP = "Keep these choices and go on.\n• Enter"
# Fresh library 3.0.1: *Change folders…* (the folders page alone, from Settings' *Sort again or start over…*)
RESORT_NEXT = "Sort again"
RESORT_NEXT_TIP = ("Back up the order, re-read these folders, sort each title.\n• Your known words and settings "
                   "stay\n• Enter")
RESORT_BACK = "Back"
PUT_BACK_LINK_NAME = "Put back what you had"
PUT_BACK_LINK = "Put back what you had (from {date})"                       # page 1, after a Start over (Q2)
PUT_BACK_LINK_TIP = ("Bring back your library, settings and known words.\n• Surasura restarts; what you set up since "
                     "is backed up")
RESORT_BACK_TIP = "Back to Sort again or start over. Nothing is changed."
GENERATE = "Generate"
GENERATE_TIP = "Make your list from your shows now, then open it.\n• Enter"
ADD_TITLE = "Add a title"                   # FIRST-HOUR (PROVISIONAL): the last page's, while the library is empty
ADD_TITLE_TIP = "Your library is empty: go to Your shows and add one.\n• Enter\n• Skip ends setup"
KEY_ENTER = "Enter"
STEPS_NAME = "Setup steps"
STEP_DONE_NAME = "{name}, done"
STEP_HERE_NAME = "{name}, this step"
STEPS = {"language": "Your language", "known": "What you know", "shows": "Your shows", "order": "Card order",
         "cards": "Cards made for you", "watching": "Watching now", "level": "Your list",
         "start": "Your start"}
RECOMMENDED = "RECOMMENDED"
SWITCH_TIP = "{name}\n{tip}"                # a switch has no words of its own: its tip names it first
ANKI_CLOSED = "Anki isn't open"
# §C11: Anki open, AnkiConnect not answering (an Anki process seen) — or a look that can't tell the two apart. The
# words and the steps beside *Copy code* are the one set Settings' row and Connect's check show (`app/ankiconnect_addon`)
ANKI_NO_CONNECT = _addon.NO_CONNECT
ANKI_NO_CONNECT_HOW = _addon.steps_line()
ANKI_NO_CONNECT_CARD = "AnkiConnect isn't answering"          # the From Anki card's short line
ANKI_UNSURE = _addon.UNSURE
ANKI_UNSURE_CARD = "Anki closed, or no AnkiConnect"
ANKI_UNSURE_HOW = _addon.steps_line(unsure=True)
CHECK_AGAIN = "Check again"
CHECK_AGAIN_TIP = "Look for Anki again.\n• It also looks every few seconds."
CHECKING = "Looking for Anki…"
# Brought over from Surasura 2 (WZ-8): the whole setup once, each page showing the choices already made there
UPGRADE_LINE = ("Welcome to Surasura 3. Your choices from Surasura 2 are already picked; "
                "what's new starts at the recommended choice.")

# --- 1 · your language ------------------------------------------------------------------------------------------------ #
LANGUAGE_TITLE = "What are you learning?"
LANGUAGE_LINE = "Surasura builds your word list from the shows, books and videos you choose."
LANGUAGE_HINT = "← → to choose · Enter to go on"
LANGUAGE_GLYPHS = {"ja": "日本語", "zh": "中文"}
LANGUAGE_WORDS = {"ja": "Japanese", "zh": "Chinese"}
LANGUAGE_TIPS = {"ja": "Japanese: your list, your example sentences and your cards in Japanese.",
                 "zh": "Chinese: your list, your example sentences and your cards in Chinese."}
LANGUAGE_CHOICE_NAME = "Language"

# --- 2 · what you know ------------------------------------------------------------------------------------------------ #
KNOWN_TITLE = "Skip the words you already know"
KNOWN_LINE = "Words you know fade out, so only the new ones are left to learn."
# the faded sentence: (words, the one new word's index) per language; the new word is the one the vein marks
KNOWN_SENTENCE = {"ja": (("この", "店", "の", "ラーメン", "は", "本当", "に", "絶品", "だ"), 7),
                  "zh": (("这", "家", "店", "的", "拉面", "真", "是", "绝品"), 7)}
KNOWN_SENTENCE_NAME = "A sentence where only the new word stays bright"
KNOWN_HOW_NAME = "Where your known words come from"
FROM_ANKI = "From Anki"
FROM_ANKI_OPEN = "Anki is open · stays in sync"
FROM_ANKI_TIP = "Read known words from your studied Anki decks.\n• Anki is never changed."
IMPORT_LIST = "Import a list"
IMPORT_LIST_LINE = {"ja": "Migaku · Jiten · a file", "zh": "Migaku · a file"}      # Jiten is Japanese only
IMPORT_LIST_TIP = {"ja": "Bring in known words from Migaku, Jiten or an Anki deck file.",
                   "zh": "Bring in known words from Migaku or an Anki deck file."}
START_FRESH = "Start fresh"
START_FRESH_LINE = "Nothing to bring in"
START_FRESH_TIP = "Start with no known words. Surasura learns them as you go."
DECKS = "Read these decks"
DECKS_NAME = "Decks to read"
DECK_CARDS = "{n:,} cards"
DECK_TIP = "{deck}: {n:,} studied cards.\n• Click to read it or leave it out."
NO_DECKS = "Anki has no decks with studied cards yet."
# Kantan-B3 (Sonic 2026-11-18; PROVISIONAL): what says "I know this" in Anki, from the first page that reads it
KNOWN_FROM_ANKI_SIGNAL = "Know a card's word? Suspend and mark it in Anki."
IMPORT_MIGAKU = "Migaku or a list…"
IMPORT_MIGAKU_TIP = "Open the import: the words you know, from Migaku's export or a list of words."
IMPORT_JITEN = "Jiten…"
IMPORT_JITEN_TIP = "Open the Jiten import: the words you know, from your Jiten account."
IMPORT_FILE = "An Anki deck file…"
IMPORT_FILE_TIP = "Open the deck-file import: the words you know, from an .apkg file."
IMPORT_OPTIONAL = "No list? Just press Next."                     # PROVISIONAL
KNOWN_LOANS = "Loanwords…"                       # YARDSTICK (PROVISIONAL): Your words' loanword sheet, offered here
KNOWN_LOANS_TIP = "Mark the loanwords you'd know by sight (カメラ, テーブル) as known, in one press, after a look"
SYNC_STARTED = "Reading the words you know from Anki…"
UPGRADE_KNOWN_LINE = "The words you know came over from Surasura 2."
KEEP_CAME_OVER = "Keep what came over"
KEEP_CAME_OVER_LINE = "Nothing more to bring in"
KEEP_CAME_OVER_TIP = "Keep the known words from Surasura 2.\n• Add more any time: Settings."

# --- 3 · your shows --------------------------------------------------------------------------------------------------- #
SHOWS_TITLE = "Bring in what you'll watch and read"
SAMPLES = "Try it with samples first"
SAMPLES_TIP = "Not sure yet? Add a few short free samples to try it."
SAMPLES_ADDED_LINE = "Added {n:,} samples: they show here in a moment."     # (W3.2 Q3: page 3 takes + Add's actions)
SAMPLES_NONE = "Samples go into an empty library only: yours has files already."
ROWS_NAME = "What's in your library"
ROW_COUNT = {"shows": ("1 episode", "{n:,} episodes"), "reading": ("a book", "a book · {n:,} parts"),
             "videos": ("1 video", "{n:,} videos")}
ROW_FILES = ("1 file", "{n:,} files")
ROW_LINE = "{count} · {folder}"
ROW_LINE_OURS = "{count} · copied into Surasura"          # a copy in its own data folder: never HighPriority (Hon-SM)
ROWS_MORE = "and {n:,} more"
COVERS = "Show covers"
# what goes online, in two lines at most (PROVISIONAL). A bilibili.com video's picture comes from Bilibili in a Japanese
# library too: rare there, so its hover says it, and its line never says "Nothing else."
COVERS_LINE = {"ja": "Gets covers online: AniList sees show names or ids; YouTube, which videos.",
               "zh": "Gets covers online: AniList sees show names or ids; YouTube and Bilibili, which videos. "
                     "Nothing else."}
COVERS_TIP = {"ja": "Also asks AniList if a show still airs.\n• A bilibili.com video's picture comes from Bilibili\n"
                    "• Turn it off any time: Settings",
              "zh": "Also asks AniList if a show still airs.\n• Turn it off any time: Settings"}
COVERS_PICTURE_NAME = "A plain tile becomes the show's cover"
UPGRADE_SHOWS_LINE = ("Your known words and settings came over from Surasura 2. "
                      "Add the folders your shows and books are in.")
# the folders your shows and books are in (SRC W1a): read where they are, each text copied into your library
FOLDERS = "Where are your shows and books?"
FOLDERS_NAME = "The folders your shows and books are in"
PICK_FOLDER = "Choose a folder…"
PICK_ANOTHER = "Add another folder…"
PICK_FOLDER_TIP = ("Choose a folder your shows and books are in: Surasura reads them where they are.\n"
                   "• You sort it show by show next; the rest wait in New arrivals (Surasura 2 tiers are kept)\n"
                   "• Nothing in it is changed; each new episode joins your library by itself")
PICK_WHERE_THEY_ARE = "Read where they are: nothing in your folders is moved or changed."   # Kantan-B1, PROVISIONAL
PICK_TITLE = "Where are your shows and books?"
# Alpha 8 (Sonic: "You just pick the file or you pick the folder"): a file, a folder, or YouTube links — each kind found
PICK_FILE = "Choose a file…"
PICK_FILE_TIP = "Choose subtitles, video, text, EPUB or audiobook; it goes to Current."
PICK_FILE_TITLE = "Choose a file"
PICK_FILE_FILTER = "Subtitles, videos, texts, books and audiobooks ({patterns});;All files (*)"
FILE_NOT_READ = "{name}: Surasura reads subtitles, texts and EPUBs only."
# Kantan-B3 (PROVISIONAL; Mattias 2026-11-12: "has to be srt then I guess"): an audiobook chosen as a file
FILE_AUDIOBOOK = ("{name} is audio: Surasura reads an audiobook in its folder, then asks which book it is. Choose "
                  "its folder.")
FILE_AUDIOBOOK_PLAIN = "{name} is audio: an audiobook comes in with its folder, from + Add → A folder… after setup."
AUDIOBOOK_ITS_FOLDER_TIP = "Read the audiobook's whole folder.\n• It joins its book."
# alpha 8 (A8P-L6, Sonic "Yes do that"): a video chosen as a file — its subtitle found beside it by the library's rule
VIDEO_LOOKING = "Looking beside {name} for its subtitle…"
VIDEO_SUBTITLE = "{name}: its subtitle {subtitle} comes in."
VIDEO_SUBTITLE_BEST = "{name}: {subtitle} comes in (the best of {n} subtitles beside it)."
VIDEO_NO_SUBTITLE = ("{name}: no subtitle beside it, and Surasura reads a video's subtitle file, not the video. "
                     "Choose its folder to look through it, its Subs folder too.")
VIDEO_NO_SUBTITLE_PLAIN = ("{name}: no subtitle beside it, and Surasura reads a video's subtitle file, not the video. "
                           "Choose its subtitle file instead.")
VIDEO_STILL_LOOKING = "Still looking for your video's subtitle: Next again in a moment."
VIDEO_ITS_FOLDER = "Choose its folder"
VIDEO_ITS_FOLDER_NAME = "Choose the folder {folder}"
VIDEO_ITS_FOLDER_TIP = "Read the video's whole folder.\n• Subtitles are found by name."
FILES_ADDED = "Bringing in {what}: they go at the top of Current."
FILES_N = ("1 file", "{n:,} files")
BOOK_ADDED = "{name} is in Current: {parts} parts."
BOOK_FAILED = "{name} couldn't be brought in: {why}"
YOUTUBE = "YouTube…"
YOUTUBE_TIP = "Paste YouTube links, one a line.\n• A playlist's rest comes in after."
YOUTUBE_NAME = "YouTube links, one a line"
YOUTUBE_HINT = "One link a line: a video, or a playlist (first video now)."
YOUTUBE_RISK_LINE = "YouTube can turn requests away for a while; it's for your own study."
YOUTUBE_NEEDS_RISK = "Tick “{risk}” to bring in from YouTube, or clear the links."
# (BILIBILI s3, PROVISIONAL) setup's pointer to the one place bilibili.com's sign-in and tick are set
YOUTUBE_BILIBILI_SIGN_IN = ("bilibili.com links sign in as you: set that up in Video Transcripts › ⋯ › bilibili.com "
                            "sign-in, or clear those links.")
YOUTUBE_NONE = "Paste a YouTube link first: one a line."
YOUTUBE_BUSY = "Your last links are still coming in: press Next again once they're in, or add these later."
YOUTUBE_HAD = "already in your library: nothing new came in"
YOUTUBE_NOT_ADDED = "couldn't be added to your library: they wait in your library folder"
FILES_NOT_ADDED = "Your files couldn't be added just now: your library can't be saved. Try Next again in a moment."
FOLDER_REMOVE = "Remove"
FOLDER_REMOVE_NAME = "Remove {folder}"
FOLDER_REMOVE_TIP = "Leave it out: nothing is read from it."
FOLDER_REFUSED = "{folder}: {why}"
# K6: a folder inside the ones picked that is never read (a backup, a game's files), skipped before the first look
SKIP_FOLDER = "Skip a folder…"
SKIP_FOLDER_TIP = ("Choose a folder inside one you picked to never read.\n• Nothing in it changes; Settings › Library "
                   "reads it again")
SKIP_TITLE = "A folder Surasura never reads"
FOLDER_STILL_CHECKING = "Still checking your folder: try again in a moment."      # (*Next* waits for it; PROVISIONAL)
SKIPPED_ROW = "Skipped: {folder}"
SKIP_REMOVE = "Read it after all"
SKIP_REMOVE_NAME = "Read {folder} after all"
SKIP_REMOVE_TIP = "Read this folder after all: it isn't skipped."
READING = "Found {episodes} in {shows}…"
# a7 (DIAGNOSIS 2), Mado-O: the first read lands in New arrivals for the sort screen: said where it happens
READ_DONE = "Found {episodes} in {shows}: any not sorted wait in New arrivals."
READ_STOPPED = "Stopped: {episodes} in {shows} came in, kept for you to sort."
# FIRST-HOUR (PROVISIONAL): a read that took nothing in, with the reason where the look knows it (`wizard.read_line`;
# a short text's is the window's own tail, `strings.sources_short`)
NOTHING_CAME = "Nothing came in"
NOTHING_NEW = "Nothing new: everything there is in your library already."
NOTHING_THERE = "Nothing came in: there is nothing Surasura reads there."
NOTHING_YET = "Nothing came in yet: the files there are still being saved, or in use."
READ_UNREACHABLE = "{folder} isn't reachable: nothing was read from it."
READ_FAILED = "{folder} couldn't be read: {why}"
READ_BUSY = "Surasura is already reading your folders: try again in a moment."
COPYING = "Copying into your library: {done:,} of {total:,} files…"                       # K5
READ_BIG = "{line} · That's a big library: over 15,000 items. You can Stop and pick fewer folders."   # K5 (A4K-4)
EVERY_CORE = "Use every core"                                                              # K5 C4
EVERY_CORE_TIP = "On: all cores, faster reads. Off: half, so the computer stays quick."
READ_WAITING = "Waiting for your library: another part of Surasura is saving. Reading goes on by itself…"   # K4
READ_NOT_READY = "Your library isn't ready yet: try again in a moment."
EPISODES = ("1 episode", "{n:,} episodes")
SHOWS_N = ("1 show", "{n:,} shows")
STOP = "Stop"
STOP_TIP = "Stop reading now. What came in so far is kept."
STOPPING = "Stopping…"

# --- 4 · card order --------------------------------------------------------------------------------------------------- #
ORDER_TITLE = "Your cards, in the order you'll meet the words"
ORDER_TODAY = "Today"
ORDER_WITH = "With\nSurasura"
ORDER_CARDS = {"ja": ("宇宙", "絶品", "約束", "匂い"), "zh": ("宇宙", "绝品", "约定", "味道")}
ORDER_EPISODES = (1, 1, 2, 5)              # the in-order row: the episode each word first comes up in
ORDER_EPISODE = "episode {n}"
ORDER_PICTURE_NAME = "Your new cards, scattered today, in the order of your shows with Surasura"
KEEP_ORDER = "Let Surasura keep them in order by itself"
KEEP_ORDER_LINE = "After each new list and each move; never while you review"
KEEP_ORDER_TIP = ("Puts your new cards in the order you'll meet the words, and tags the cards it moves Surasura.\n"
                  "• Undo: 順 → Restore")
# Fresh-U row 2: with the switch on, what it moves (the chosen deck's new cards, counted on a worker)
KEEP_ORDER_MOVES = ("It moves the 1 new card in {deck}. Another deck? Pick it below.",
                    "It moves the {n:,} new cards in {deck}. Another deck? Pick it below.")    # Kantan-T (PROVISIONAL)
DECK = "New cards are in"
DECK_PICK_TIP = ("The deck of new cards Surasura keeps in order.\n"
                 "• Change it later: Settings › Tools › Card order › Junban…")
LATER = "Cards for words not on your list"
LATER_NAME = "Cards for words not on your list"
LATER_CHOICES = {"leave": "Leave them", "mark": "Mark them", "aside": "Set them aside"}
LATER_TIPS = {"leave": "Leaves them as they are, after the list's cards.",
              "mark": "Tags them Surasura::later and flags them purple.\n• Undo: 順 → Restore",
              "aside": ("Suspends them and tags them Surasura::later.\nThey come back when the word is on your list.\n"
                        "• Undo: 順 → Restore")}
# Fresh-U row 19: what the chosen one does to those cards, said under the three (not only in a hover; PROVISIONAL)
LATER_LINES = {"leave": "Those cards stay as they are, after the ones for words on your list.",
               "mark": "Those cards stay, tagged Surasura::later and flagged purple.",
               "aside": "Those cards are suspended until their word comes onto your list."}
OPEN_ANKI = "Open Anki when Surasura opens"
OPEN_ANKI_LINE = "So the reviews from your phone count"
OPEN_ANKI_TIP = "Starts Anki with Surasura, so phone reviews are read in."
ORDER_OFF = "Card order is switched off: turn 順 on in Settings to use it."
ORDER_ABSENT = "Card order (順) isn't part of this Surasura."
ORDER_AUTOMATION_OFF = "Automatic actions are off in Settings: this starts once they're on."
# Kantan-B1 (A2, PROVISIONAL): Anki closed — *Next* stays, and goes on as *Skip* does (nothing written)
ORDER_WHEN_OPEN = "Once Anki is open, press the amber 順 circle at the bottom of Surasura to pick your deck."
ORDER_NEXT_TIP = "Skip Card order for now; pick your deck later in 順.\n• Enter"
# Michi-C (A7B-1…A7B-3 PROVISIONAL): the shows behind the deck's new cards — the first sentence is *Needs you*'s
# (`app/services/needs.backlog_head`: *Your 2,300 new cards come from 14 shows; 12 are on this PC.*), then one of these
BEHIND_LOOKING = "Looking at where your new cards came from…"
BEHIND_WAIT = ("1 of them waits in New arrivals.", "{k} of them wait in New arrivals.")
BEHIND_IN = "They're in your list: their cards go in the order you'll meet the words."
BEHIND_NONE = "Add their subtitles to put their cards in order."
BEHIND_ADD = "Add them"
BEHIND_ADD_TIP = "Moves these shows to Soon, cards in learn order.\n• Undo: the toast, or Ctrl+Z"
BEHIND_ADDED = "Added: their cards go in the order you'll meet the words."
BEHIND_NOT_ADDED = "Nothing was added: your library can't be changed just now. Try again in a moment."

# --- 5 · cards made for you ------------------------------------------------------------------------------------------- #
CARDS_TITLE = "Cards that make themselves"
CARDS_LINE = "From the episode you're watching: the line, its audio and a picture."
# Zh-C (2026-11-12; words PROVISIONAL): Chinese cards are made too — the line's audio and picture, the word's pinyin
CARDS_LINE_ZH = "From the episode you're watching: the line, its audio, a picture and the word's pinyin."
CARDS_PICTURE_NAME = "A line from an episode becomes an Anki card with its audio and a picture"
CARDS_LINE_SAMPLE = {"ja": ("この店のラーメンは本当に絶品だ", "ぜっぴん", "絶品"),
                     "zh": ("这家店的拉面真是绝品", "juépǐn", "绝品")}
MINER_MISSING = "Anki Miner makes the cards"
MINER_MISSING_LINE = "It isn't installed yet · free"
MINER_READY = "Cards made for you as you watch"   # Kantan-B2 (B6)
MINER_READY_LINE = "Anki Miner {version} · ready for Surasura"
MINER_READY_TIP = ("Anki Miner makes a card for a new word from the episode you're watching: the line, its audio and a "
                   "picture.\n• Turn it off any time: Settings")
MINER_LOOKING = "Looking for Anki Miner…"
MINER_FIX_TIP = "Something only you can fix before cards can be made."
STAR = "★"
STAR_ASK = "Like Anki Miner?"
STAR_LINK = "Star it on GitHub"
STAR_TIP = "Anki Miner is free, by one person: a GitHub star helps."
MINER_UPDATE_FIRST = "Anki Miner 3.7 or newer needs no setup here. Update it and press Check again."
MINER_UPDATE_FIRST_HAVE = ("You have Anki Miner {version}: 3.7 or newer needs no setup here. Update it and press Check "
                           "again.")                      # Fresh-U row 8: the version found, named
MINER_BY_HAND = "Or keep this Anki Miner and make its profile by hand:"
COPY_PATH = "Copy path"
COPY_PATH_TIP = "Copy the file's path, to paste into Anki Miner's file chooser."
PATH_COPIED = "The path is copied: paste it into Anki Miner's file chooser."
PATH_NAME = "The file to choose in Anki Miner"
INSTALL = "Install Anki Miner…"
INSTALL_TIP = "Get Anki Miner, free, from GitHub.\n• Asks before it downloads"
UPDATE_MINER = "Update Anki Miner…"
UPDATE_MINER_TIP = "Get the newest Anki Miner, free, from GitHub.\n• Asks before it downloads"
INSTALL_OPENED = "Install Anki Miner from the page in your browser, then check again."
INSTALL_STOPPED = "Download stopped."
INSTALL_BUSY = "Anki Miner or Surasura's card making is running: close it, then try again."
INSTALL_ASK_TITLE = "Download Anki Miner?"
INSTALL_ASK_BODY = ("About 180 MB, from Anki Miner's own GitHub release, checked before it opens.\n"
                    "Its installer opens when it's done.")
# AM-DICT (PROVISIONAL words): said before the yes to an update that leaves the learner's own dictionaries unread
INSTALL_ASK_REIMPORT = "Then press Reimport All in it for your own dictionaries ({n}): a few minutes."
INSTALL_ASK_REIMPORT_TIP = "\n• New cards wait for the re-import: {names}"      # which ones: behind the yes


INSTALL_ASK_AGAIN = "It downloads {names} again too, for the new version."      # (its own setup's, in this press)


def install_body(names=None, again=None):
    """The question before Anki Miner's download; `names`: the learner's own dictionaries it leaves to re-import;
    `again`: the recommended ones its press downloads again (`am_release.downloads_again`)."""
    return "\n".join(filter(None, (INSTALL_ASK_BODY, again and INSTALL_ASK_AGAIN.format(names=" and ".join(again)),
                                   names and INSTALL_ASK_REIMPORT.format(n=len(names)))))


def install_yes_tip(names=None):
    return INSTALL_ASK_YES_TIP + (INSTALL_ASK_REIMPORT_TIP.format(names=", ".join(names)) if names else "")


OPEN_MINER = "Open Anki Miner"
OPEN_MINER_TIP = ("It asks as it opens: press Reimport All, then close it.\n• No question? Settings → "
                  "Dictionaries → More → Reimport All, in your cards' language and profile")
MINER_ALREADY_OPEN = "Anki Miner is already open."
MINER_NOT_FOUND = "Couldn't open Anki Miner: it isn't where Surasura looks for it"
MINER_NOT_OPENED = "Couldn't open Anki Miner: {}"
INSTALL_ASK_YES = "Download"
INSTALL_ASK_YES_TIP = "Download Anki Miner's installer and open it."
INSTALL_ASK_NO = "Not now"
INSTALL_ASK_NO_TIP = "Nothing is downloaded."
DOWNLOADING = "{mb:.0f} of {of:.0f} MB"
DOWNLOADING_NAME = "Downloading Anki Miner"
CANCEL_DOWNLOAD = "Cancel"
CANCEL_DOWNLOAD_TIP = "Stop the download. Nothing is left behind."
MINER_CHECK_TIP = "Look for Anki Miner again, once it's installed or set up."
# A4M1-2 (lean taken, PROVISIONAL): Surasura runs Anki Miner's own setup — never "open Anki Miner"
FINISH_SETUP = "Finish its setup"
FINISH_SETUP_TIP = ("Anki Miner downloads its dictionaries; Surasura sets its deck and note type.\n• Nothing to open: "
                    "it runs in the background")
# A4M1-2b: what Surasura can't tell from your settings is chosen here, never in Anki Miner's window
MINER_DECK = "New cards go in"
MINER_DECK_TIP = "The Anki deck for new cards. Set in Anki Miner for you."
MINER_NOTE_TYPE = "Note type"
MINER_NOTE_TYPE_TIP = "The card type Anki Miner makes (Lapis, Kiku…); set for you."
MINER_ASK_DECK = "Which deck should Anki Miner put your new cards in? Choose it, then press Finish its setup again."
# Choice 86 (Sonic, 2026-11-09): a deck of Surasura's own offered first (`miner_settings.NEW_DECKS`), made on the press
MINER_NEW_DECK = "{deck} (a new deck)"
MINER_ASK_NEW_DECK = ("Which deck should Anki Miner put your new cards in? A new deck keeps them apart from a course "
                      "deck. Choose it, then press Finish its setup again.")
MINER_ASK_NOTE = ("Which note type should Anki Miner make your cards with? Choose it, then press Finish its setup "
                  "again.")
# Zh-C (PROVISIONAL words): Chinese offers Anki Miner Note first (`miner_settings.AM_NOTE`), and a note type of your
# own is mapped here, field by field (`miner_settings.MAPPED`)
MINER_ASK_NOTE_ZH = ("Which note type should Anki Miner make your Chinese cards with? Anki Miner Note shows the pinyin "
                     "in tone colours, the measure word and the other script: get it, import it into Anki, then press "
                     "Finish its setup again — or choose your own note type.")
GET_AM_NOTE = "Get Anki Miner Note…"
GET_AM_NOTE_TIP = "Opens Anki Miner Note's page: download the .apkg, open it in Anki."
MINER_ASK_MAP = "Which of “{note}”'s fields gets what? Check each one, then press Finish its setup again."
MAP_PROBLEMS = {"sentence": "Choose a field for the sentence: every card needs one.",
                "word": "The first field holds the word: choose other fields for the rest.",
                "gone": "That note type has changed: check the fields again.",
                "twice": "A field is chosen twice: give each its own."}
MAP_NONE = "— none —"
MAP_ROLES = {"word": "Word", "sentence": "Sentence", "expression_reading": "Pinyin", "expression_pinyin":
             "Pinyin in tone colours", "definition": "Meaning", "glossary": "Dictionary entry", "audio":
             "Sentence audio", "picture": "Picture", "expression_audio": "Word audio", "measure_word": "Measure word",
             "expression_traditional": "Other script", "source": "Where it's from"}
MAP_WORD_TIP = "Anki Miner always puts the word in the note type's first field."
MAP_ROLE_TIP = "The field Anki Miner fills with this. None: left out."
MAP_ROLE_TIPS = {"expression_reading": "The word's pinyin with tone marks (yín háng). None: left out.",
                 "expression_pinyin": "The word's pinyin, each syllable in its tone's colour. None: left out.",
                 "expression_audio": "The word read aloud, only while Word audio from Google is on.",
                 "measure_word": "The word's measure word, from CC-CEDICT. None: left out.",
                 "expression_traditional": "The word in Traditional (or Simplified) when they differ. None: left out.",
                 "source": "The episode or book the card comes from. None: left out."}
MINER_ASK_FIELDS = ("“{note}” has no Sentence field, so Anki Miner can't make your cards with it. Choose another "
                    "note type, then press Finish its setup again.")
SETUP_SAID = {"set-up": "Anki Miner's setup is finished.{detail}",
              "busy": "Anki Miner or Surasura's card making is running: Anki Miner's setup waits until it's done. "
                      "Try again then.{detail}",
              "failed": "Anki Miner's setup didn't finish: {detail}",
              "missing": "Anki Miner isn't installed where Surasura looked.",
              "ready": "Anki Miner's setup is already finished.",
              "rest": "Anki Miner's setup went as far as Surasura can take it. Still missing: {detail}",
              "ask": "Choose where Anki Miner puts your cards, then press Finish its setup again.{detail}"}
DOTS = ("Anki", "AnkiWeb", "Anki Miner", "Its setup")
DOT_STATE = {"ok": "ready", "warn": "needs you", "off": "not yet"}
DOT_NAME = "{name}: {state}"

# --- 6 · your list ---------------------------------------------------------------------------------------------------- #
LEVEL_TITLE = "Your list"
LEVEL_LINE = "How much there is to learn, and how much of your shows you'll understand."
LEVEL = "Level"
AUTOMATIC = "Automatic"
AUTOMATIC_TIP = "Picks your level, 850+ words ahead, and moves it.\n• Slider: your pick."
SLIDER_NAME = "Level"
SLIDER_TIP = "Fewer, only the most common words to the left; more, rarer words to the right.\n• ← → to move"
SLIDER_LOW = "the most common words"
SLIDER_HIGH = "rarer words"
WORDS = "words to learn"
COVERAGE = "of your shows understood"
EVERY = "between meetings with each word"
WORDS_N = "{n:,}"
COVERAGE_N = "{pct:.0f}%"
EVERY_N = "{h} h"
EVERY_MIN = "{m:.0f} min"
NONE_YET = "—"
COUNTING = "Counting your shows…"
READING_FILES = ("Reading 1 file…", "Reading {n:,} files…")   # Kantan-B1 (A2, PROVISIONAL): the indexer's, while it reads
DISCORD = "Questions? Join us on Discord"                     # 3.0: the last page's one line (a link, in the browser)
DISCORD_TIP = "Surasura's Discord: ask or report.\n• Opens in your browser."
NO_SHOWS = "Add a show first, and the numbers show here."
NO_SORTED = "Your shows wait in New arrivals: sort one into Current, and the numbers show here."  # Disc-T1, PROVISIONAL
# a7 (DIAGNOSIS 1, Sonic): the first Generate reads the whole library — said in the line he watches
MAKING = "Making your list… The first time reads every show and book, so it can take a few minutes."
MAKING_PCT = "Making your list… {pct} % · The first time can take a few minutes."
NOT_STARTED = "Your list couldn't start: press Generate at the top when you're ready."

# --- ONB-1: *Your start* (Sonic § 102 / § 105, 2026-11-26; every word PROVISIONAL) — after *Your list*, while the first
# cards wait for the learner's yes: three starts on his own show, its *Start* the yes (nothing is mined before it)
START_TITLE = "How would you like to start?"
START_ABOUT = "Choose how many cards Surasura makes at first. Change it any time in Settings › Ahead."
START_ABOUT_NAME = "About how to start"
START_TOP = "{title} is at the top"
START_PACE = "{n} new cards a day"
START_CHOICE_NAME = "How would you like to start?"
START_NAMES = {"small": "Try it small", "full": "Full start", "prestudied": "Pre-studied only"}
START_TIPS = {"small": "Cards for your next 3 episodes, up to 50 waiting at a time.\n• More come as you study them.",
              "full": "Cards for your next 20 episodes, up to 300 waiting at a time.",
              "prestudied": "An episode's cards come once you've gone through it in the journey and marked it "
                            "pre-studied.\n• Mine now still makes them."}
START_DAYS = "days"
START_DAY = "day"
START_COUNTING = "counting"
START_PACE_WORD = "at your pace"
START_SHOW_EPS = "{show} {first}–{last}"
START_SHOW_EP = "{show} {first}"
START_NEXT_N = "your next {n} episodes"
START_NEXT_EPS = "{eps} · {titles}"
START_TITLES = {1: "1 title"}
START_TITLES_N = "{n} titles"
START_CARDS = "about {n} cards · {cap} wait at a time"
START_WAIT = "{cap} wait at a time"
START_PRE_LINE = "an episode's cards come once"
START_PRE_LINE_2 = "you've gone through it"
START = "Start"
START_TIP = "Start making your cards this way.\n• Enter"
START_HINT = "← → to choose · Enter to start"
MAKING_SHORT = "Making your list · {pct} %"
MAKING_SHORT_NO_PCT = "Making your list…"
START_FAILED = "Your cards couldn't start: Needs you asks again."

# --- after page 3: the load screen and the sort screen (Sonic 2026-10-30) ------------------------------------------- #
LOAD_NAME = "Getting your library ready"
LOAD_MARK_NAME = "Surasura"
LOAD_SCAN = "Reading your library · {episodes} in {shows}"
LOAD_COPY = "Bringing your files in · {done:,} of {total:,}"
LOAD_WAIT = "Waiting for your library…"
LOAD_INDEX = "Reading the words · {done:,} of {total:,}"
LOAD_INDEX_START = "Reading the words…"
LOAD_COVERS = "Finding covers · {done:,} of {total:,}"
LOAD_COVERS_START = "Finding covers…"
LOAD_ANKI = "Bringing in your known words from Anki…"
LOAD_YOUTUBE = "Bringing in your videos from YouTube…"                        # alpha 8: the load waits for it last
YOUTUBE_FETCHING = "YouTube · bringing in {what}…"
YOUTUBE_VIDEOS = ("1 video", "{n:,} videos")
YOUTUBE_DONE = "YouTube · {what} in New arrivals"
YOUTUBE_PLACED = "YouTube · {what} in your library"
YOUTUBE_FAILED = "YouTube · {why}"
YOUTUBE_SOME_FAILED = "YouTube · {what} in New arrivals · {why}"
YOUTUBE_REST = ("the first of its playlist: the rest follows in the background",           # alpha 8: a playlist's
                "the first of {n:,} playlists: the rest follows in the background")         # rest, after setup
YOUTUBE_REST_ONLY = ("its playlist follows in the background", "their {n:,} playlists follow in the background")
LOAD_STOP = "Stop"
LOAD_STOP_TIP = "Stop and sort what's read; unread folders can be read later."
LOAD_STOPPING = "Stopping…"
LOAD_LINES = ("Come back after an episode",
              "Your shows are read once, so every list after this is quick",
              "Make a tea; this part only happens once",
              "Every word you already know will fade from your list",
              "The bigger the library, the better the list")
SORT_NAME = "Sort your library"
SORT_TITLE = "Where does each one go?"
SORT_LINE = "Sort the one at the top. The next one comes up by itself."
SORT_COUNT = "{n:,} left to sort"
SORT_GROUPS = {"new": "NEW", "watched": "ALREADY WATCHED"}
# (key, label, tip, the key's name on screen): Soon first, the one key that isn't an arrow (Sonic 2026-10-30); a title is
# *Removed*, never *Ignored* — Ignore is a word's state (Kotoba-WS2, Sonic 2026-11-19; the word PROVISIONAL)
SORT_CHOICES = (("soon", "Soon", "Below Current's Soon line: after what you're on now. It still counts toward your "
                                 "list.", "S"),
                ("now", "Current", "Study it now: it goes to the top of Current.", "→"),
                ("goal", "Goal", "Someday, in no order: what you'll get to later. It counts toward your list.", "↓"),
                ("finished", "Finished", "Watched or read already: a record, and still a source of sentences. Its "
                                         "words stop pushing your list around.", "↑"),
                ("ignore", "Remove", "Never read its folder again, when the folder holds only this; otherwise it's "
                                     "taken out of your library. Your files stay where they are; Undo brings it "
                                     "back.", "←"))
SORT_UNDO = "Undo"
SORT_UNDO_TIP = "Bring back the last one you sorted.\n• Ctrl+Z"
SORT_REST = "Put the rest in…"
SORT_REST_TIP = "Put every remaining title here in one place. One Undo reverts."
SORT_DONE = "Done"
SORT_DONE_TIP = "Go on. Anything still here waits in New arrivals."
SORT_CLOSE_TIP = "Close. Anything still here waits in New arrivals.\n• Esc"
SORT_RESORT_DONE_TIP = "Done sorting: on to Current. The rest waits in New arrivals.\n• Esc"   # Sort again
SORT_DONE_TIPS = {"setup": SORT_DONE_TIP, "arrivals": SORT_CLOSE_TIP, "resort": SORT_RESORT_DONE_TIP}
SORT_MORE = "and {n:,} more"
SORT_EMPTY = "All sorted."
SORT_PLACED = {"now": "{title} → Current", "soon": "{title} → Soon", "goal": "{title} → Goal",
               "finished": "{title} → Finished", "ignore": "{title} removed"}
SORT_REST_PLACED = "{n:,} titles → {place}"
# Mado-O (alpha 8, Sonic 2026-10-31: "the ability to reset from the beginning")
SORT_OVER = "Start sorting over"
SORT_OVER_TIP = "Sort everything again from the top, removed too. Undo restores it."
SORT_OVER_SAID = "{n:,} titles back to sort"
SORT_OVER_SAYING = "Putting {n:,} titles back to sort…"
SORT_OVER_SAYING_ONE = "Putting 1 title back to sort…"
SORT_OVER_SAID_ONE = "1 title back to sort"
SORT_KEYS_NAME = "Keys"

# --- ONB-3: *What are you watching right now?* (before the sort; every word PROVISIONAL) ---------------------------- #
WATCH_TITLE = "What are you watching right now?"
WATCH_ABOUT = "It goes to the top of Current, so its cards come first. You sort the rest next."
WATCH_ABOUT_NAME = "About what you're watching"
WATCH_CHOICE_NAME = "Your shows, newest first"
WATCH_TILE_TIP = "Put {title} at the top of Current"
WATCH_NONE = "None of these"
WATCH_NONE_TIP = "Sort every show yourself next"
WATCH_SEARCH = "Search your shows"
WATCH_SEARCH_TIP = "Find a show that isn't shown here"
WATCH_NO_HIT = "No show called that"
WATCH_EPISODE = "I'm on"
WATCH_EPISODE_TIP = "The episodes before it count as watched: no cards are made for them"
WATCH_HINT = "← → to choose · Enter to go on"
WATCH_READING = "Finding your shows…"
WATCH_PLACED = "{title} is at the top of Current"
WATCH_MORE = "· {n} more in the next step"
STEP_WARN_NAME = " · {name}: a folder couldn't be read"
