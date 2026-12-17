"""Words of *How far ahead should cards be ready?* and *In Anki, how do you tell Surasura?* (the Settings revamp, S10;
r7's chapters, DESIGN-LANGUAGE § 2).

The chapters' own strings table (BUILD-PLAN § 5.2 #19): the rows' words (`ROWS`, laid over `settings_strings.ROWS` by
the catalog, same shape: label, help, tip, search words), Ahead's tiles and the flag pickers'. A glyph and a few words
(DESIGN-LANGUAGE § 2.4). The moves are what you do to a card in Anki (`app/connect/review_loop.py:1-16`).
"""
ROWS = {
    # the three moves, one formula each: what you do to the card in Anki
    "loop_swap_flag": ("⇄ Swap its sentence",
                       "At the next sync Surasura gives the word a better sentence",
                       "Flag a card, suspended or not: a different sentence, please.",
                       "swap different sentence better sentence flag green review loop daily loop move phone "
                       "how do you tell surasura flags"),
    "loop_ignore_flag": ("✕ Ignore the word",
                         "At the next sync its word goes on your Ignore list; once synced, delete freely",
                         "Suspend + flag: never asks why, its word never mined again.",
                         "ignore flag red not a word name noise review loop daily loop move phone ignored "
                         "how do you tell surasura flags"),
    "known_from_anki": ("✓ I know it",
                        "Default: Suspended + Marked. A plain suspend never counts; once synced, delete freely",
                        "A card in every state you pick turns its word known.",
                        "known from anki suspended marked flag count as known in anki count suspended cards as known "
                        "include suspended studied then suspended review loop daily loop move phone i know it "
                        "add a flag"),
    # Ahead: the number moves to the fold, under the tiles that set it
    "connect_backlog_cap": ("Waiting at most", "new cards waiting in Anki, for this language. 0: no limit",
                            "Stop making cards when this many new cards on your list wait. 0: no limit.",
                            "cap backlog waiting keep up to limit waiting at most how far ahead"),
}

# --- Ahead: the three starts (`setup_wizard.START_SIZES`) ------------------------------------------------------------ #
TILES = {           # start -> (name, line, tip)
    "small": ("Try it small", "your next {n} episodes",
              "Cards for a few episodes; up to {cap} waiting. More when you're ready."),
    "full": ("Full start", "your next {n} episodes", "Cards ready well ahead; up to {cap} waiting."),
    "prestudied": ("Pre-studied only", "what you've gone through",
                   "Cards only for episodes you've pre-studied in the journey."),
}
TILES_NAME = "How far ahead"
LINE_NOT_WRITTEN = "Your library can't be written now: {why}"

# --- Flags ----------------------------------------------------------------------------------------------------------- #
FLAG_NAMES = ("Red", "Orange", "Green", "Blue", "Pink", "Turquoise", "Purple")     # Anki's flags 1 … 7
FLAG_GLYPH = "⚑"
SWAP_LEAD = "suspended or not"           # Swap's flag works on any card (SWAP-GREEN)
IGNORE_LEAD = "Suspend"                  # Ignore = Suspend + its flag
JOIN = "+"
ADD_FLAG = "＋ flag"
ADD_FLAG_TIP = "Add a flag: a card needs it too."
FLAG_TIP = "{colour}: press to use it."
FLAG_SWAPS_TIP = "{colour} is {move}'s flag: press to swap them."
FLAG_KNOWN_TIP = "{colour} means I know it: not on offer here."
FLAG_MOVE_TIP = "{colour} is {move}'s flag: not on offer."
FLAG_OUT_TIP = "Press to take the flag away."
MOVE_NAMES = {"swap": "Swap", "ignore": "Ignore"}
WAITING_NOW = "· {n:,} now"                 # S12: beside *Waiting at most*: the cards waiting in Anki now (r7)
PAUSE = "❚❚"                             # Suspend's glyph (⏸ is drawn as a colour emoji on Windows)
KNOWN_STATES = {"suspended": (PAUSE, "Suspended"), "marked": ("★", "Marked")}
