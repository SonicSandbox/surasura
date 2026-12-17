"""The *Your sentences* chapters' own words (the Settings revamp S7; r7's Practicing, Card line, Length, Spoilers).
The rows' names, tips and option labels stay in `settings_strings` (search, export and the route read them there)."""

# --- Practicing ------------------------------------------------------------------------------------------------------ #
# the four tiles: (the preset each writes, `settings_catalog.SOURCE_PRESETS`; its name; the examples' key)
FOCUS_TILES = (("all_normal", "Balanced", "balanced"), ("real_speech", "Speaking", "speaking"),
               ("reading", "Reading", "reading"), ("anime", "Anime", "anime"))
FOCUS_ICONS = {"all_normal": "scale", "real_speech": "k-drama", "reading": "k-book", "anime": "k-anime"}   # r7's marks
FOCUS_TIP = "It only tips close calls. Press a kind: ▲ more of it, ▼ less."
# the kinds as chips, in r7's order (the score's `KINDS`; *Video* = a video of no kind)
CHIP_ORDER = ("drama", "movie", "youtube", "podcast", "audiobook", "anime", "book", "lightnovel", "manga", "game",
              "text", "video")
CHIP_GLYPH = {"more": "▲", "normal": "", "less": "▼"}
CHIP_TIP = "{kind}: {level} · press: ▲ more, ▼ less, then as the others"
CHIP_LEVEL = {"more": "more of it", "normal": "as the others", "less": "less of it"}
FROM_ANYWHERE = "from anywhere"
FROM = {"anime": "from an anime", "drama": "from a drama", "movie": "from a film", "youtube": "from YouTube",
        "podcast": "from a podcast", "audiobook": "from an audiobook", "book": "from a book",
        "lightnovel": "from a light novel", "manga": "from a manga", "game": "from a game", "text": "from a text",
        "video": "from a video"}
SAY_OUT_LOUD = "Say them out loud"
PIYO = "Piyo…"
PIYO_TIP = "Practice your sentences out loud with Piyo, in your AI app"

# --- Card line ------------------------------------------------------------------------------------------------------- #
LINE_TILES = (("best", "Best"), ("nearest", "Nearest"))
BEST_LINE = "the cleanest, from anywhere"
BEST_FROM = "the cleanest · {title}"
BEST_FROM_EPISODE = "the cleanest · {title}, episode {n}"
NEAREST_LINE = "from where you are"
NEAREST_MORE = {1: "1 more new word"}
NEAREST_MORE_N = "{n} more new words"

# --- Length ---------------------------------------------------------------------------------------------------------- #
LENGTH_TILES = (("short", "Short"), ("medium", "Medium"), ("long", "Long"))
LENGTH_OWN = "Your own"
LENGTH_UNIT = "characters"
LENGTH_BAND_TIP = "Drag either end to make the length your own"
LENGTH_ENDS = ("From", "To")         # the handles' names (a screen reader's)
CAP_OWN = "Your own"                 # *Never longer than*'s fourth choice (r7), and its number field's name
CAP_OWN_TIP = "Type your own most, in characters"

# --- Spoilers -------------------------------------------------------------------------------------------------------- #
# (the value, `logic.spoilers`; its name; its line; the episodes it may draw from, of nine, three watched)
SPOIL_TILES = (("none", "None", "watched episodes only", 3), ("next", "Next episode", "and the one you’re on", 4),
               ("allowed", "Any", "the whole show", 9))

SAMPLE_TIP = "A sample line · Generate and your own lines show here"
