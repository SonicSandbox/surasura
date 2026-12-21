"""The strings of *Your words* (W3.3 P10, n16: `app/qt/word_lists_window.py`) — its own table beside `strings.py`, as a
module keeps its `qt_strings.py`, until Settings' table (`settings_strings.py`) takes them in. The one word standard
(Kotoba-WS2; Sonic 2026-11-19): a word is **Known** or **Ignore** (and, once the review loop has it, *Still learning*)
— never *Blacklist* (merged into the Ignore list) nor *left out* as a word's state."""

WORD_LISTS_NAME = "Your words"
WORD_LISTS_TIP = "Words you know and words you ignore stay off your list.\n• Paste text to pick."

# Mado-LT 4 (words PROVISIONAL): Known first — every word you know, newest first — then Ignore
WORD_LISTS_KINDS = (("known", "Known", "Every word you know, newest first: from Anki, marked in Surasura or imported\n"
                                       "• Kept in your known words file, KnownWord.json"),
                    ("ignore", "Ignore", "Words you never want on your list: IgnoreList.txt"))
WORD_LISTS_KINDS_NAME = "Which list"

WORD_LISTS_SEARCH = "Search the words"
WORD_LISTS_SEARCH_NAME = "Search this list"
WORD_LISTS_COUNT = "{n} words"
WORD_LISTS_COUNT_ONE = "1 word"
WORD_LISTS_COUNT_SHOWN = "{shown} of {n} words"
# KNOWN-COUNT (PROVISIONAL): the Known tab's fold of the sentences an "Also read" field synced — no words themselves
WORD_LISTS_SENTENCES = "⁂ {n} sentences"
WORD_LISTS_SENTENCES_TIP = ("Sentences from your studied cards: every word in them counts as known, each once\n"
                            "• Press to show them in the list")
WORD_LISTS_LIST_NAME = "The words on this list"
WORD_LISTS_LIST_TIP = "These words stay off your list, never counted unknown.\n• ✕ or Delete removes."
WORD_LISTS_LIST_TIPS = {"known": "The words you know, newest first.\n• Click ✓ or Delete: still learning.\n"
                                  "• Ctrl / Shift click or Ctrl+A: pick many.",
                        "ignore": WORD_LISTS_LIST_TIP}
# a Known tab's row: the word, its reading (none for a word written in kana), where it came from; its ✓ or ○
WORD_LISTS_KNOWN_ROW = "{word}   {reading}   · {origin}"
WORD_LISTS_KNOWN_ROW_BARE = "{word}   · {origin}"
WORD_LISTS_ORIGINS = {"anki": "Anki card", "surasura": "marked in Surasura", "imported": "imported"}
WORD_LISTS_KNOWN_MARK = {"known": "✓", "learning": "○"}
WORD_LISTS_KNOWN_MARK_INK = {"known": "accent", "learning": "accent-2"}      # the word card's ✓ and ○ (violet)
WORD_LISTS_ROW_KNOWN_SINCE = "{word}: known since {date}\n• Click ✓: still learning"
WORD_LISTS_ROW_KNOWN_UNDATED = "{word}: known (no date kept)\n• Click ✓: still learning"
WORD_LISTS_ROW_LEARNING = "{word}: still learning\n• Click ○: known again"
WORD_LISTS_STILL_LEARNING = "{word}: still learning · its ○ puts it back"
WORD_LISTS_KNOWN_AGAIN = "{word}: known again"
WORD_LISTS_UNCHANGED = "{word} was already that way"
# KNOWN-UNMARK (words PROVISIONAL): the picked rows' one action — the current row's word decides which — and one Undo
# for a write of many words
WORD_LISTS_PICKED_LEARNING = "Still learning · {n}"
WORD_LISTS_PICKED_KNOWN = "Known · {n}"
WORD_LISTS_PICKED_TIP = ("The words picked: still learning, or known again\n"
                         "• Ctrl / Shift click or Ctrl+A on the list picks them.")
WORD_LISTS_N_LEARNING = "{n} words: still learning"
WORD_LISTS_N_KNOWN = "{n} words: known again"
WORD_LISTS_N_WORDS = "{n} words"
WORD_LISTS_UNDO = "Undo"
WORD_LISTS_UNDO_TIP = "Put back the {n} words just marked"
WORD_LISTS_ROW_LIST = "{word}\n• ✕ takes it off the list"
WORD_LISTS_ROW_KNOWN = ("{word}: ignored in your known words file (KnownWord.json)\n"
                        "• ✕ takes it off there, after asking")
WORD_LISTS_KNOWN_REMOVE = "Take {word} off your known words file?"
WORD_LISTS_KNOWN_REMOVE_BODY = ("Its ignored entry leaves KnownWord.json. Adding the word back puts it on the Ignore "
                                "list, not back in KnownWord.json.")
WORD_LISTS_KNOWN_REMOVE_YES = "Take it off"
WORD_LISTS_KNOWN_REMOVE_YES_TIP = "Remove the word's ignored entry from KnownWord.json"
WORD_LISTS_ROW_NAMES = "{word}: a name, ignored while Ignore names is on\n• Turn Ignore names off to count names again"
WORD_LISTS_MARK_KNOWN = "{word}   · known words file"
WORD_LISTS_MARK_NAMES = "{word}   · name"
WORD_LISTS_REMOVE_MARK = "✕"
WORD_LISTS_EMPTY = "No words on this list yet: add one below, or paste text to pick its words"
WORD_LISTS_READING = "Reading the list…"
WORD_LISTS_READ_FAILED = "The list couldn't be read: {why}"

WORD_LISTS_ADD_FIELD = "Add a word"
WORD_LISTS_ADD_FIELD_NAME = "A word to add"
WORD_LISTS_ADD_FIELD_TIP = "Type a word, press Enter.\n• Several: separate with spaces."
WORD_LISTS_ADD = "Add"
WORD_LISTS_ADD_TIP = "Add the words typed beside it to this list"

WORD_LISTS_PASTE = "Paste text…"
WORD_LISTS_PASTE_TIP = ("Paste a sentence or a page: Surasura reads its words as your library does, "
                        "and you pick the ones to add\n• Click again to hide it")
WORD_LISTS_TEXT_NAME = "Text to pick words from"
WORD_LISTS_TEXT_HINT = "Paste a sentence or a page here"
WORD_LISTS_FIND = "Find words"
WORD_LISTS_FIND_TIP = "Split the text into words to keep or drop."
WORD_LISTS_FINDING = "Reading the text…"
WORD_LISTS_FIND_FAILED = "The text couldn't be read: {why}"
WORD_LISTS_FOUND_NONE = "No words to add in that text"
WORD_LISTS_CHIPS_NAME = "The words found: keep or drop each"
WORD_LISTS_CHIPS_TIP = "Each word found\n• Click or Space keeps or drops it."
WORD_LISTS_CHIP = {"new": "{spelling}\n• Kept: it goes on the list",
                   "known": "{spelling}: a word you know\n• Dropped: tick it to add it anyway",
                   "left_out": "{spelling}: ignored already\n• Dropped: tick it to add it here too",
                   "listed": "{spelling}: already on this list"}
WORD_LISTS_ADD_KEPT = "Add {n} words"
WORD_LISTS_ADD_KEPT_ONE = "Add 1 word"
WORD_LISTS_ADD_KEPT_TIP = "Add the kept words to this list\n• As dictionary forms."

# *Loanwords…* (YARDSTICK, SPEC § 2.3; words PROVISIONAL): the library's katakana loanwords, marked known in one press
WORD_LISTS_LOANS = "Loanwords…"
WORD_LISTS_LOANS_TIP = ("Katakana loanwords in your library you may know by sight (カメラ, テーブル)\n"
                        "• Look them over, then mark them known in one press\n• Click again to hide them")
WORD_LISTS_LOANS_NAME = "Loanwords in your library: keep or drop each"
WORD_LISTS_LOANS_CHIPS_TIP = "Each loanword in your library, most used first\n• Click or Space keeps or drops it."
WORD_LISTS_LOAN = {"easy": "{word} · {uses}× in your library\n• Kept: it is marked known",
                   "tricky": "{word} · {uses}× in your library: made in Japan or from another language — "
                             "its meaning may not be the English one\n• Dropped: tick it to mark it known anyway"}
WORD_LISTS_LOANS_READING = "Finding the loanwords in your library…"
WORD_LISTS_LOANS_NONE = "No loanwords waiting in your library"
WORD_LISTS_LOANS_UNREAD = "Your library isn't read yet: Generate first"
WORD_LISTS_LOANS_MARK = "Mark {n} known"
WORD_LISTS_LOANS_MARK_ONE = "Mark 1 known"
WORD_LISTS_LOANS_MARK_TIP = "Mark the kept loanwords known\n• Undo takes this press back."
WORD_LISTS_LOANS_DONE = "{n} loanwords marked known"
WORD_LISTS_LOANS_UNDONE = "Loanwords put back as they were"

WORD_LISTS_ADDED = "Added: {words}"
WORD_LISTS_ALREADY = "Already on the list: {words}"
WORD_LISTS_REMOVED = "Taken off: {words}"
WORD_LISTS_NOT_THERE = "Not on the list any more: {words}"
WORD_LISTS_BACKUP = "a copy of the list as it was is in the trash folder in User Files"
WORD_LISTS_WRITE_FAILED = "Nothing was changed: {why}"
