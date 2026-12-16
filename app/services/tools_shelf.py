"""Tools' shelf (the Settings revamp, S13; Tools r2, ratified 2026-12-15): which tools stand on the shelf and the one
state each tile says — pure, Qt-free, read by `app/qt/settings_tools.py` (the window paints the answer).

**The shelf.** Two rows: the apps (`APPS`: Anki Miner, hato, Ukai, Piyo — and the veiled tile, which is no tool and so
not here) and the small tiles under them (`SMALL`: Card order 順, Backfill 補, AI voice 彩, YouTube, tsubasa).

**A tile's state** (`tiles`): `Tile(shows, level, say, value)`.
- `shows`: the tile stands on the shelf. A tool whose module is missing goes (Card order and Backfill without
  `modules.junban`, AI voice without `modules.irodori` or outside a Japanese library — the voice reads Japanese —,
  YouTube without `modules.youtube_downloader`, Ukai while the door's Ukai class is off); until the page's look has
  answered (`"looked"` not in ctx) a module's tool waits unshown, so a tile never shows and then goes.
- `level`: `HERE` (bright), `AWAY` (dim: not on this computer), `NEEDS` (amber: a decision waits — the Qt guide's yellow)
  or `None` (not known yet: no stone, no word).
- `say`: a code the window turns into words (`settings_tools_strings.STATES`); `value` fills it (a version).

`facts` (what the page's live reads found, each key absent until read): `hato` (its version, "" when it names none,
None when not installed), `ukai` ((paired, lines waiting): paired a dict or None), `tsubasa` (its version, "" when it names none, False when not found).
"""
from collections import namedtuple

APPS = ("anki_miner", "hato", "ukai", "piyo")
SMALL = ("card_order", "backfill", "ai_voice", "youtube", "tsubasa")
TOOLS = APPS + SMALL
HERE, AWAY, NEEDS = "here", "away", "needs"

# A built-in tool's module (its tile goes when the module is missing)
MODULE = {"card_order": "modules.junban", "backfill": "modules.junban", "ai_voice": "modules.irodori",
          "youtube": "modules.youtube_downloader"}
# A built-in's switch: its tile says On / Off
SWITCH = {"card_order": "enable_junban", "ai_voice": "enable_irodori", "youtube": "enable_youtube_transcripts"}
# Every setting a tile reads: the caller hands them in as the settings hold them, else their defaults (a module's
# default included: `enable_junban` is on when the file never names it)
KEYS = tuple(SWITCH.values()) + ("junban_auto_backfill",)

Tile = namedtuple("Tile", "shows level say value")
_UNKNOWN = Tile(True, None, "", "")


def _on(settings, key):
    return bool((settings or {}).get(key))


def _shows(tool, language, ctx):
    if tool == "ukai":
        return "ukai_on" in ctx
    module = MODULE.get(tool)
    if module is None:
        return True
    if "looked" not in ctx or module not in ctx:
        return False
    return tool != "ai_voice" or language == "ja"


def tile(tool, settings, language, ctx, facts):
    """One tool's tile (see the module's doc). Unknown tools: KeyError."""
    if tool not in TOOLS:
        raise KeyError(tool)
    ctx, facts = frozenset(ctx or ()), facts or {}
    if not _shows(tool, language, ctx):
        return Tile(False, None, "", "")
    if tool in SWITCH:
        return Tile(True, HERE, "on" if _on(settings, SWITCH[tool]) else "off", "")
    if tool == "backfill":
        return Tile(True, HERE, "by_itself" if _on(settings, "junban_auto_backfill") else "on_press", "")
    if tool == "anki_miner":
        if "looked" not in ctx:
            return _UNKNOWN
        return Tile(True, HERE, "installed", "") if "miner_found" in ctx else Tile(True, AWAY, "get", "")
    if tool == "hato":
        if "hato" not in facts:
            return _UNKNOWN
        version = facts["hato"]
        if version is None:
            return Tile(True, AWAY, "get", "")
        return Tile(True, HERE, "version", version) if version else Tile(True, HERE, "installed", "")
    if tool == "ukai":
        if "ukai" not in facts:
            return _UNKNOWN
        paired, _waits = facts["ukai"]
        if not paired:
            return Tile(True, NEEDS, "pair", "")
        version = (paired or {}).get("version") if isinstance(paired, dict) else None
        return Tile(True, HERE, "version", version) if version else Tile(True, HERE, "paired", "")
    if tool == "piyo":                                   # inside Surasura: always here
        return Tile(True, HERE, "ready", "")
    # tsubasa: ships inside Surasura (a package), its version once read
    version = facts.get("tsubasa")
    if version is None:                                  # not read yet, or its look failed: no stone, no word
        return _UNKNOWN
    if version is False:                                 # not found (a source run without its program)
        return Tile(True, AWAY, "not_found", "")
    return Tile(True, HERE, "version", version) if version else Tile(True, HERE, "installed", "")


def tiles(settings, language, ctx, facts):
    """Every tool's tile, in the shelf's order -> {tool: Tile}."""
    return {tool: tile(tool, settings, language, ctx, facts) for tool in TOOLS}


def needs(shelf):
    """The tools that need you, in the shelf's order (the head's *N needs you*; none counted on the tab: ruled)."""
    return tuple(tool for tool in TOOLS if shelf[tool].shows and shelf[tool].level == NEEDS)
