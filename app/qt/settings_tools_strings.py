"""Every user string of Settings' Tools screen (the Settings revamp, S13–S15; Tools r2) — its own table beside
`settings_strings.py`, as Settings keeps its own beside `strings.py`. No Qt.

Words PROVISIONAL where r2 drew none (Sonic answers what a learner sees). A tile says its tool's name, ≤ 4 words and
one state; nothing names the veiled tile (Sonic, 2026-12-15: "just the outline of the torii image, that's all").
"""

# --- the screen ---------------------------------------------------------------------------------------------------- #
HEAD = "Your tools"
NEEDS_ONE = "1 needs you"
NEEDS_MANY = "{n} need you"
NEEDS_TIP = "{names}\n• Opens it"
NEEDS_TIP_NONE = "Nothing needs you"        # its tip while hidden (every button carries one)

# The quiet list on Tools: its heads, then the tools' names (r2: APPS · IN SURASURA · ON THIS PC)
LIST_HEADS = {"apps": "Apps", "in_surasura": "In Surasura"}
LIST_NAME = "Your tools"

# --- the tools: name, the small native name beside it (or ""), ≤ 4 words ------------------------------------------- #
TOOLS = {
    "anki_miner": ("Anki Miner", "", "Makes your cards"),
    "hato": ("hato", "鳩", "Finds missing subtitles"),
    "ukai": ("Ukai", "鵜飼", "Netflix · Disney+ lines"),
    "piyo": ("Piyo", "ぴよ", "Practice with your AI"),
    "card_order": ("Card order", "", "New cards, your order"),
    "backfill": ("Backfill", "", "Fills your cards"),
    "ai_voice": ("AI voice", "", "Voices silent cards"),
    "youtube": ("YouTube", "", "A video’s subtitles"),
    "tsubasa": ("tsubasa", "", "Times your subtitles"),
    "torii": ("Torii", "", "Your cards, Anki closed"),
}
GLYPHS = {"card_order": "順", "backfill": "補", "ai_voice": "彩"}     # a small tile's glyph (YouTube: its play mark)
BETA = "Beta"                                                       # AI voice's tag on its tile
BETA_TAGGED = ("ai_voice",)

# A tile's one state (`services.tools_shelf`'s codes)
STATES = {
    "on": "On", "off": "Off", "by_itself": "By itself", "on_press": "On a press", "installed": "Installed",
    "get": "Get", "version": "{value}", "pair": "Pair it", "paired": "Paired", "ready": "Ready",
    "not_found": "Not found", "reads": "Reads only",
}
# A tile's tooltip: what a press does (an open tile: shuts it); tsubasa's opens nothing (r2: its hover says so)
TILE_TIP = "{name}: {state}\n• Opens its settings"
TILE_TIP_OPEN = "{name}: {state}\n• Shuts it"
TILE_TIP_PLAIN = "{name}: {state}"
TSUBASA_TIP = "tsubasa: {state}\nShips inside Surasura. Nothing to set."
TORII_TIP = "Torii: {state}\nSurasura reads your known words and new cards through it while Anki is closed.\nIt never writes there."
NOTHING_TO_SET_TORII = "Used by itself while Anki is closed. Nothing to set."
NOTHING_TO_SET = "Ships inside Surasura. Nothing to set."   # tsubasa's line when a search finds it
STATE_UNKNOWN = "…"

# --- a panel (S14): its setup stones, its foot, its fold -------------------------------------------------------------- #
# An app's steps (`tools_shelf.STEPS`), each a word under its stone (PROVISIONAL where r2's words name a step Surasura
# can't read: Anki Miner's four are its card's own checks)
STEPS = {
    "installed": "Installed", "up_to_date": "Up to date", "profile": "Profile", "set_up": "Set up",
    "finds": "Finds subtitles", "in_chrome": "In Chrome", "pair": "Pair", "lines": "Lines arrive",
}
STEP_TIP = "{step}: {state}"
STEP_STATES = {"done": "done", "next": "next", "later": "not yet", "unknown": "not read yet"}
FOOT = {
    "browser": "In your browser · nothing installed here", "paired": "Paired", "paired_version": "Paired · {value}",
    "inside": "Inside Surasura", "version": "{value}", "size": "{value} on this PC",
}

# Ukai's three settings (r2; ratified two-way): placed under → UKAI. Their keys land with UKAI-SYNC-2WAY; until then
# each row stands with *Not here yet* and no control (no key is written)
UKAI_REACH = "Ukai"
UKAI_SIGN = "→ UKAI"                        # its sign over the three: set here, used there
UKAI_REACH_TIP = "Set here, used in your browser.\nUkai shows each as “set in Surasura”."
UKAI_ROWS = {
    "ukai_badge": "% on the icon", "ukai_auto_record": "Record by itself",
    "ukai_youtube_add": "Add YouTube videos I open",
}
UKAI_NOT_YET = "Not here yet"
UKAI_NOT_YET_TIP = "Comes with Ukai’s next update."

# AI voice, by the place it is used (r2, ratified)
VOICE_PLACES = {"cards": "On your cards", "rounds": "In listening rounds"}
VOICE_ROUNDS_TIP = "Your AI picks one for each round."
PIYO_DOOR = "Listening rounds"
PIYO_DOOR_TIP = "Opens Piyo"

# --- Space (S15): *What's taking space?* under the shelf, and its line in the list (r2: ON THIS PC · Space) ---------- #
SPACE_GROUP = "On this PC"                  # its group's name over the card (shown upper-case, as r2's)
SPACE_HEAD = "What’s taking space?"
SPACE_FREE = "{free} free"
SPACE_FREE_TIP = "Free on the drive Surasura keeps its data on"
SPACE_LIST = "Space"
# A thing's name and the small words beside it ({n}: the covers counted)
SPACE_NAMES = {
    "ai_voice": ("AI voice", ""), "covers": ("Covers", "{n}"), "anki_miner": ("Anki Miner", ""),
    "hato": ("hato", ""), "youtube": ("YouTube", "its helper"), "line_sounds": ("▶ online lines", "{n}"),
}
SPACE_MEASURING = "…"
SPACE_CANT = "Sizes couldn’t be read. They’re read again next time"
SPACE_ACTION_NAME = "{name}: {action}"      # a line's button, as a screen reader names it
SPACE_NONE = "Nothing here takes space yet"
SPACE_REMOVE = "Remove"
SPACE_REMOVE_TIPS = {
    "ai_voice": "Deletes the AI voice and its programs\n• Asks first",
    "covers": "Deletes this library’s downloaded covers\n• Asks first",
    "line_sounds": "Deletes the sound kept for ▶\n• Asks first",
}
SPACE_OPEN = "Open ›"                       # a tool with no remove here: its panel
SPACE_OPEN_TIP = "{name} has no remove in Surasura\n• Opens its panel"
# AI voice not on this computer (r2's dim line): what its install takes, and a door to its panel ({size}: `words`)
SPACE_INSTALL = "Install"
SPACE_INSTALL_SIZE = "+ {size}"
SPACE_INSTALL_DOOR = "Opens AI voice to install it"
SPACE_INSTALL_TIP = SPACE_INSTALL_DOOR + "\n• {cpu} on your processor, {gpu} with an NVIDIA graphics card"
# Covers' confirm (their remove has none of its own; nothing to undo: they download again)
COVERS_ASK = "Remove downloaded covers?"
COVERS_ASK_BODY = ("Deletes the covers downloaded for this library.\nThe pictures you chose and those from your "
                   "files and books stay. While Download covers is on, they download again.")
COVERS_ASK_BODY_SIZE = ("Frees about {size}: the covers downloaded for this library.\nThe pictures you chose and "
                        "those from your files and books stay. While Download covers is on, they download again.")
COVERS_YES, COVERS_YES_TIP = "Remove", "Deletes the downloaded covers now"
# The online lines' sound (LINE-SOUND, LINE-SOUND 2; PROVISIONAL words): both languages'
SOUNDS_ASK = "Remove the online lines’ sound?"
SOUNDS_ASK_BODY = ("Frees about {size}: the sound kept for ▶ in the journey.\nYour library and cards stay. While "
                   "▶ online lines is on, YouTube’s downloads again. Lines Ukai recorded don’t come back.")
SOUNDS_YES, SOUNDS_YES_TIP = "Remove", "Deletes the kept sound now"
