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
    "piyo": ("Piyo", "ぴよ", "Practise with your AI"),
    "card_order": ("Card order", "", "New cards, your order"),
    "backfill": ("Backfill", "", "Fills your cards"),
    "ai_voice": ("AI voice", "", "Voices silent cards"),
    "youtube": ("YouTube", "", "A video’s subtitles"),
    "tsubasa": ("tsubasa", "", "Times your subtitles"),
}
GLYPHS = {"card_order": "順", "backfill": "補", "ai_voice": "彩"}     # a small tile's glyph (YouTube: its play mark)
BETA = "Beta"                                                       # AI voice's tag on its tile
BETA_TAGGED = ("ai_voice",)

# A tile's one state (`services.tools_shelf`'s codes)
STATES = {
    "on": "On", "off": "Off", "by_itself": "By itself", "on_press": "On a press", "installed": "Installed",
    "get": "Get", "version": "{value}", "pair": "Pair it", "paired": "Paired", "ready": "Ready",
    "not_found": "Not found",
}
# A tile's tooltip: what a press does (an open tile: shuts it); tsubasa's opens nothing (r2: its hover says so)
TILE_TIP = "{name}: {state}\n• Opens its settings"
TILE_TIP_OPEN = "{name}: {state}\n• Shuts it"
TILE_TIP_PLAIN = "{name}: {state}"
TSUBASA_TIP = "tsubasa: {state}\nShips inside Surasura. Nothing to set."
NOTHING_TO_SET = "Ships inside Surasura. Nothing to set."   # tsubasa's line when a search finds it
STATE_UNKNOWN = "…"
