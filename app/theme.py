"""The 3.0 window's look as data: one theme (the redesign's night palette, flat), every colour it mixes, the type
scale, sizes, radii, shadows and the motion tokens (W1.3; the window's spec 04 §4.2, 05 §5.5, A4; the redesign scope).

Qt-free and Tk-free (a test imports this module alone and checks): the Qt shell builds its stylesheet and its dark
palette from these plain values (W2.1), the painters read the same names, and nothing else spells a colour.

**One theme in 3.0** (Sonic, 2026-10-14, RS-1: new layout + the new palette flat, one theme): Blue, Lighter blue and
Sapphire are retired with their picker; themes (a light one included) return in 3.1, with the stone texture, the light
and the celebrations. Sources: the redesign's foundation brief (Design Doctrine `trials/surasura-2026-10-09/
95-foundation-brief.md` §3–4: the room, the surfaces, the iris, the gems, the % bands; its ✍ values used as written,
slate navy ✅), its reference page `worlds/list-r14m.html` (the night token set it lays over the mock, line 651; the
overlays' stone, `.f-sv1`, line 1975; the frame, `.f-near`, lines 1741–1746) and `worlds/gem-kit.js` (`GEM`, line 31).
Qt has no colour mixing, so each mix is worked out here once, the way a browser does it (CSS Color 5: OKLab,
premultiplied alpha); a mix with `transparent` keeps its alpha (`#rrggbbaa`), and `over()` lays such a colour on a
ground when an opaque one is needed. A theme argument anywhere still reads the one theme: an old settings.json naming
Sapphire paints the night, and never fails.
"""
import math
from types import MappingProxyType

THEMES = ("night",)                         # one theme in 3.0 (RS-1); themes return in 3.1
DEFAULT_THEME = "night"
THEME_NAMES = {"night": "Night"}

# --- Colours: the theme's own tokens ---------------------------------------------------------------------------- #
# The names every painter and the stylesheet read: the night set the reference lays over the mock (list-r14m :651,
# `#win.theme-hb`), whose accents are the mock's Blue ones; `bg` is the content's ground (`.f-near .body`, :1742):
# the list, Finished, Needs you and Settings sit deepest.
_OWN = {
    "night": {
        "bg": "#04060a", "surface": "#0a0e14", "raised": "#101621", "line": "#161e2a", "line-hi": "#243044",
        "ink": "#e6ecf5", "ink-dim": "#7d8aa2", "ink-faint": "#56627a",
        "accent": "#62b6f2", "accent-2": "#b894ff", "accent-deep": "#2a6fa8", "accent-wash": "#1a2a3a",
    },
}
# The room and its surfaces by layer (brief §4): 0 the content's ground; 1 the frame (header, tabs, footer, the dock),
# nearer and a shade lighter; 1 cut (New arrivals, search, the buckets' wells), darker than its surface; 2 the overlays
# in slate navy (✅) with their cuts and the item under the hand; 3 a dialog, dimming the room. Nearer is lighter and
# bluer, never darker than what it lies on (rule 1); edges top and bottom only (rule 3).
ROOM = MappingProxyType({
    "ground": "#070a0f",                    # the room itself, behind everything
    "content": "#04060a",                   # layer 0: the list's ground (= `bg`)
    "frame": "#0c1017",                     # layer 1: header, tabs, footer, the dock
    "goal-bar": "#10151e",                  # Goal's bar, lifted very slightly off the dock
    "goal-bar-edge": "#1a2230",             # its edge (list-r14m :1746)
    "slab": "#0a0e15",                      # layer 0 slab: a Needs-you card
    "cut": "#05070c",                       # layer 1 cut: a floor (New arrivals, search, a bucket's well)
    "overlay": "#111a2b",                   # layer 2: menus, the level pop, the tray, results, tooltips, toasts ✅
    "overlay-cut": "#090e18",               # layer 2 cut: the pop's well, a dialog's input
    "overlay-hover": "#182439",             # layer 2: a menu item or tray row under the hand
    "overlay-edge-top": "#283752",          # an overlay's lit top edge (`.f-sv1` --ov-et)
    "overlay-edge-side": "#1a253a",         # its sides' hairline, as quiet as the face (--ov-es)
    "overlay-edge-bottom": "#0a101b",       # its darkest, bottom edge (--ov-eb)
    "ring": "#26d1cf",                      # the cyan ring: next (✅)
    # text on an overlay (list-r14m :1979 lightens the faint one inside overlays): grey text that says something
    # clears 4.5:1 on the overlay and on its item under the hand (Sonic: "Readability is critical"); the faint one is
    # for what's disabled or decorative
    "overlay-ink-dim": "#8693ab",
    "overlay-ink-faint": "#6d7b97",
    "dim": "#04060acc",                     # a dialog dims the room: the content's colour at 80 %
})
# The iris (90°): Surasura's run carried into the purple — the wordmark's second half, the tab's vein, progress (✅).
IRIS = {"night": ((0.0, "#36c9cf"), (0.45, "#4f9cf0"), (1.0, "#a98bff"))}
# The glow (`--glow`): a 1 px ring, then a soft drop (x, y, blur, spread, colour) — on the active thing only.
GLOW = {"night": ("#62b6f255", (0, 10, 34, -10, "#3f8fe07a"))}
# Windows 11's title bar: caption, border, caption text (05 §5.5), in the frame's colour. Windows 10 takes the dark bar.
TITLE_BAR = {"night": {"caption": "#0c1017", "border": "#161e2a", "text": "#e6ecf5"}}

# Never themed: the status colours (glyph + label, no accent may look like them) and the source chips (theme.css
# :113–121; mock.html :519–521). `ok` and `warn` are also the % bands (brief §3 ✅: ≥ 97 learned, 93–96 ink, < 93
# heads-up; `view_rows.pct_tone`), and amber is *needs you*. `bad` is a fill only, with `bad-type` on it.
STATUS = MappingProxyType({"ok": "#7fcf9f", "warn": "#e7bf72", "bad": "#c02040", "bad-type": "#f8f0e0"})
SOURCE_INK = MappingProxyType({"hato": "#f8a890", "youtube": "#ff6f7a", "anilist": "#5ec6ff"})
# Never themed either: Anki's own flag colours, 1 red … 7 purple (as Anki's dark mode paints them, near enough), so a
# chip beside a flag's name looks like the flag the learner put on in Anki (REMAKE-KEEP's sheet). Always with words.
ANKI_FLAG = MappingProxyType({1: "#e5484d", 2: "#f5a340", 3: "#46a758", 4: "#3e83f5", 5: "#e05db7", 6: "#12a594",
                              7: "#8e4ec6"})
# The gems, by kind (brief §3: ✅ kinds, ✍ hexes; gem-kit.js `GEM`): base, light, edge. Sapphire = shows, emerald =
# reading (and Anki's *connected* light), ruby = videos.
GEM = MappingProxyType({
    "sapphire": ("#1d4fae", "#4b8ff0", "#d6e7ff"),
    "emerald": ("#13744f", "#3cc48f", "#d8f8ea"),
    "ruby": ("#98203a", "#e2546f", "#ffdbe3"),
})
KIND_GEM = MappingProxyType({"shows": "sapphire", "reading": "emerald", "videos": "ruby"})
# The stones' fixed colours (gem-kit.js, flat: rockFaces, rawFaces, GRAPHITE, crystalStops, the unlinked trillion):
# what a stone is made of whatever its kind (W3.1a, `app/qt/stones.py`).
STONE = MappingProxyType({
    "black": "#000000", "white": "#ffffff",
    "rock-dark": "#22262c", "rock-lit": "#6a717c", "rock-rim": "#181b20",
    "raw-pale": "#8a94a3", "raw-shade": "#2a2f37",
    "graphite-0": "#14171b", "graphite-1": "#262a31", "graphite-2": "#434a54", "graphite-3": "#6d7581",
    "ore-rim": "#0c0f13",
    "crystal-0": "#0a0e14", "crystal-1": "#1e2530", "crystal-2": "#3e4858",
    "unlinked-base": "#2a313c", "unlinked-light": "#56627a", "unlinked-edge": "#9aa6b8",
    "pre": "#b3c8ff", "pre-spark": "#eef3ff",     # J-STONES: pre-studied's cool sheen and its sparkle (the mock's --pre)
})
# Hard-coded, not tokens: the same whatever the theme. Tooltips and toasts are overlays: slate navy, solid (brief §4).
FIXED = MappingProxyType({
    "tooltip": ROOM["overlay"], "toast": ROOM["overlay"], "scrim": ROOM["dim"], "on-accent": "#0b1018",
    "cover-badge": "#000000b0", "cover-badge-hi": "#000000b8", "cover-badge-border": "#ffffff40",
    "watched-track": "#00000070", "cover-ink": "#f4efe6", "mark-shadow": "#1e83b940", "page": "#070a0f",
    "cover-ground": "#04060a",
    "card-panel": "#00000046", "card-slot": "#0000003c", "tile-sketch": "#00000032",   # S8: Card look's shades
})

# The mixes the painters read: name -> (where it comes from, expression). An expression is a colour (a token, room or
# fixed name, `#hex` or "transparent") or ("mix", a, pa, b, pb) — `pb` None when CSS leaves it out. The old mock's
# mixes for parts the redesign drops are retired with the themes (git history keeps them).
# **Invented here, not the brief's values:** frame-edge, groove, groove-lip, cut-wall-top, cut-wall-low and well-lit
# are Mado's flat stand-ins for what the brief describes in words (rule 3's edge, rule 4's groove, §5's lit lower wall
# of a hole, the well under the hand); the reference draws them with shadows and lighting a flat window can't. Each is
# one line to change once Sonic (or his design tools) names a value.
MIXES = {
    # the frame meets the list along its edge (top and bottom only); a divider is a groove: 1 px dark, then a lit lip
    "frame-edge": ("brief §4 rule 3", ("mix", "frame", 55, "#000000", None)),
    "groove": ("brief §4 rule 4", ("mix", "content", 45, "#000000", None)),
    "groove-lip": ("brief §4 rule 4", ("mix", "line-hi", 45, "transparent", None)),
    # a cut (New arrivals, search, a bucket's well): the top wall in shadow, the lower wall lit (brief §5: in a hole)
    "cut-wall-top": ("brief §5", ("mix", "cut", 40, "#000000", None)),
    "cut-wall-low": ("brief §5", ("mix", "line-hi", 55, "frame", None)),
    "well-lit": ("brief §2, the buckets", ("mix", "ok", 12, "cut", None)),
    # a row under the hand: the reference's ground for it, as written (list-r14m :663); W3.1a adds the lift
    "row-hover": ("list-r14m :663", "#0d121a"),
    # a row or an episode picked for *Group…* (LM11b G4): a breath of the accent over it, ringed in the accent
    "row-picked": ("LM11b G4: the selection", ("mix", "accent", 8, "transparent", None)),
    # Generate (W3.1a moves it into the level pop) and its stale state
    "generate-hover": ("mock.html :228", ("mix", "raised", 70, "accent", 12)),       # sums to 82 %
    "generate-stale-glow": ("mock.html :230", ("mix", "accent", 70, "transparent", None)),
    # the statuses (glyph + label; W3.1a makes them icons and stones)
    "status-in": ("mock.html :321", ("mix", "ok", 12, "transparent", None)),
    "status-part-ring": ("mock.html :322", ("mix", "ok", 40, "transparent", None)),
    "status-mining": ("mock.html :323", ("mix", "accent", 12, "transparent", None)),
    "status-nomedia-border": ("mock.html :334", ("mix", "warn", 55, "transparent", None)),
    # the top-20 line (W3.1a: a groove, really subtle) and the watched chips (W3.1a: the string's stones)
    "top20-line": ("mock.html :348", ("mix", "accent", 38, "line", None)),
    "watched-chip-fill": ("mock.html :375", ("mix", "accent", 20, "bg", None)),
    "side-pill-fill": ("Kyou-D: side by side's pill (PROVISIONAL)", ("mix", "accent", 14, "transparent", None)),
    "side-pill-border": ("Kyou-D: side by side's pill (PROVISIONAL)", ("mix", "accent", 45, "line", None)),
    "watched-chip-border": ("mock.html :375", ("mix", "accent", 45, "line", None)),
    "needs-row-border": ("mock.html :548", ("mix", "line", 60, "transparent", None)),
}

# Opaque versions of the alpha mixes, laid on the ground they show on.
OVER = {"status-in": "surface", "status-mining": "surface"}


# --- Colour arithmetic (CSS Color 4 / 5) --------------------------------------------------------------------------- #
def parse(color):
    """`#rgb`, `#rrggbb` or `#rrggbbaa` (or "transparent") -> (r, g, b, a), channels 0–255, alpha 0–1."""
    if color == "transparent":
        return (0.0, 0.0, 0.0, 0.0)
    h = color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    if len(h) not in (6, 8):
        raise ValueError(f"not a colour: {color!r}")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    a = int(h[6:8], 16) / 255 if len(h) == 8 else 1.0
    return (float(r), float(g), float(b), a)


def hex_of(r, g, b, a=1.0):
    """(r, g, b[, a]) -> `#rrggbb`, or `#rrggbbaa` when not opaque. Channels rounded and clamped, as a browser does."""
    def byte(v):
        return max(0, min(255, int(math.floor(v + 0.5))))       # half up, as a browser rounds (never to even)
    out = "#%02x%02x%02x" % (byte(r), byte(g), byte(b))
    return out if a >= 1.0 - 1e-9 else out + "%02x" % byte(a * 255)


def _to_linear(c):
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _from_linear(c):
    c = c * 12.92 if c <= 0.0031308 else 1.055 * (c ** (1 / 2.4)) - 0.055
    return c * 255.0


def _cbrt(x):
    return x ** (1 / 3) if x >= 0 else -((-x) ** (1 / 3))


def to_oklab(r, g, b):
    r, g, b = _to_linear(r), _to_linear(g), _to_linear(b)
    l = _cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b)
    m = _cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b)
    s = _cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b)
    return (0.2104542553 * l + 0.7936177850 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.4285922050 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.8086757660 * s)


def from_oklab(L, a, b):
    l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3
    m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3
    s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3
    return (_from_linear(4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s),
            _from_linear(-1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s),
            _from_linear(-0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s))


def _mix(c1, p1, c2, p2=None):
    """`mix` before rounding: (r, g, b, a) floats."""
    for p in (p1, p2):
        if p is not None and not 0 <= p <= 100:
            raise ValueError(f"a color-mix percentage is 0-100, not {p}")
    if p2 is None:
        p2 = 100 - p1
    total = p1 + p2
    if total <= 0:
        raise ValueError("color-mix percentages sum to zero")
    scale = min(total, 100) / 100.0
    w1, w2 = p1 / total, p2 / total
    (r1, g1, b1, a1), (r2, g2, b2, a2) = parse(c1), parse(c2)
    lab1, lab2 = to_oklab(r1, g1, b1), to_oklab(r2, g2, b2)
    alpha = a1 * w1 + a2 * w2
    if alpha <= 0:
        return (0.0, 0.0, 0.0, 0.0)
    lab = [(x1 * a1 * w1 + x2 * a2 * w2) / alpha for x1, x2 in zip(lab1, lab2)]
    r, g, b = from_oklab(*lab)
    return (r, g, b, alpha * scale)


def mix(c1, p1, c2, p2=None):
    """CSS `color-mix(in oklab, c1 p1%, c2 p2%)`: each percentage 0–100; one left out is the rest of 100; two that sum
    over 100 are scaled down to it, two that sum under 100 scale the alpha by their sum; premultiplied alpha.
    -> `#rrggbb` or `#rrggbbaa`."""
    return hex_of(*_mix(c1, p1, c2, p2))


def over(color, ground):
    """`color` (a hex, or unrounded (r, g, b, a)) laid on an opaque `ground`, in sRGB as a browser composites ->
    `#rrggbb`."""
    r, g, b, a = parse(color) if isinstance(color, str) else color
    gr, gg, gb, _ = parse(ground)
    return hex_of(r * a + gr * (1 - a), g * a + gg * (1 - a), b * a + gb * (1 - a))


# PRESTUDY-NEW (3.0.27; Sonic's pick (a), 12-11): the lit core of a pre-studied stone with words new since its mark —
# the stone's own blue lit from inside: the sapphire's light face (halo), mixed toward its edge (core), a white heart.
# Worked out once here from the gem's tokens (`mix` is defined above); the journey page spells the same three.
STONE = MappingProxyType({**STONE, "pre-core-halo": GEM["sapphire"][1],
                          "pre-core": mix(GEM["sapphire"][1], 45, GEM["sapphire"][2], 55),
                          "pre-core-heart": STONE["white"]})


def contrast(c1, c2):
    """WCAG 2 contrast ratio of two opaque colours."""
    def lum(c):
        r, g, b, _ = parse(c)
        return 0.2126 * _to_linear(r) + 0.7152 * _to_linear(g) + 0.0722 * _to_linear(b)
    hi, lo = sorted((lum(c1), lum(c2)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


# --- One theme's colours, everything worked out ---------------------------------------------------------------------- #
def _resolve(expr, own, exact=False):
    """An expression's colour: hex, or (exact) the unrounded (r, g, b, a) of a mix, for laying it on a ground."""
    if isinstance(expr, tuple):
        _, a, pa, b, pb = expr
        value = _mix(_resolve(a, own), pa, _resolve(b, own), pb)
        return value if exact else hex_of(*value)
    if expr.startswith("#") or expr == "transparent":
        return expr
    if expr in own:
        return own[expr]
    if expr in ROOM:
        return ROOM[expr]
    if expr in STATUS:
        return STATUS[expr]
    return FIXED[expr]


def _build(theme):
    own = dict(_OWN[theme])
    colours = dict(own)
    colours.update(ROOM)
    colours.update(STATUS)
    for name, (_line, expr) in MIXES.items():
        colours[name] = _resolve(expr, own)
    for name, ground in OVER.items():
        colours[name + "-opaque"] = over(_resolve(MIXES[name][1], own, exact=True), own[ground])
    return MappingProxyType(colours)


_COLOURS = {theme: _build(theme) for theme in THEMES}


def colours(theme=DEFAULT_THEME):
    """Every colour of `theme` by name (read-only): its own tokens, the status colours and every mix."""
    return _COLOURS[theme if theme in _COLOURS else DEFAULT_THEME]


def palette(theme=DEFAULT_THEME):
    """The dark palette's colours as plain hex, by Qt's role names (the Qt shell makes the QPalette from it)."""
    c = colours(theme)
    return MappingProxyType({
        "Window": c["bg"], "WindowText": c["ink"], "Base": c["surface"], "AlternateBase": c["raised"],
        "Text": c["ink"], "PlaceholderText": c["ink-faint"], "Button": c["raised"], "ButtonText": c["ink"],
        "BrightText": STATUS["bad-type"], "Highlight": c["accent-deep"], "HighlightedText": c["ink"],
        "ToolTipBase": over(FIXED["tooltip"], c["bg"]), "ToolTipText": c["ink"], "Link": c["accent"],
        "LinkVisited": c["accent-2"], "Light": c["line-hi"], "Midlight": c["line"], "Mid": c["line"],
        "Dark": c["bg"], "Shadow": "#000000", "DisabledText": c["ink-faint"],
    })


# --- Type ---------------------------------------------------------------------------------------------------------- #
FAMILY = ("Segoe UI",)
# Windows' families first; then macOS's and Linux's (05 §5.11: other systems, 3.1–3.2), which Windows skips unread.
FAMILY_BY_LANGUAGE = {"ja": ("Yu Gothic UI", "Yu Gothic", "Meiryo", "Hiragino Sans", "Noto Sans CJK JP"),
                      "zh-hans": ("Microsoft YaHei UI", "PingFang SC", "Noto Sans CJK SC"),
                      "zh-hant": ("Microsoft JhengHei UI", "PingFang TC", "Noto Sans CJK TC")}
MONO = ("Consolas", "Cascadia Mono")
# For a file's path: never a Japanese family first — Yu Gothic UI and Meiryo draw the backslash as ¥ (a path reads
# `E:¥Shows¥…`; found by the wizard's draft, 2026-10-14). Segoe UI first, then the language's own family (a Japanese
# or Chinese folder name still takes its shapes), whatever family the rest of the window takes (the brief's Yu Gothic UI,
# W3.1a, which wires every path through `path_font_families`).
PATH_FAMILY = ("Segoe UI",)


def path_font_families(language="ja", script=None):
    """The families a path is drawn in: Segoe UI first (its backslash), then the language's own."""
    return PATH_FAMILY + font_families(language, script)[1:]
LINE_HEIGHT = 1.45
TEXT_SIZES = {"S": 1.0, "M": 1.15, "L": 1.3}
DEFAULT_TEXT_SIZE = "M"
# The mock's weights 550 / 650 draw as 600 / 700 (Segoe UI has neither).
DRAWN_WEIGHT = {400: 400, 500: 500, 550: 600, 600: 600, 650: 700, 700: 700}
# name -> (base px, the mock's weight); every size × the text size.
TYPE = {
    "first-run-heading": (22, 400), "hero-title": (21, 650), "arrival-number": (19, 650), "wordmark": (18, 650),
    "page-heading": (17, 400), "panel-title": (16, 650), "dialog-title": (16, 650), "current-heading": (15, 650),
    "sheet-heading": (15, 650), "tray-heading": (14, 400), "needs-title": (14, 400), "help-mark": (14, 400),
    "row-title": (13.5, 600), "tab": (13.5, 600), "bucket": (13.5, 600), "settings-search": (13.5, 600),
    "body": (13, 550), "button": (13, 550), "button-sm": (12, 550), "menu-item": (13, 550), "input": (12.5, 400), "hero-sub": (12.5, 400),
    "segmented": (12.5, 400), "select": (12.5, 400), "number-field": (12.5, 400), "row-sub": (12, 400),
    "diff": (12, 400), "footer": (12, 400), "tooltip": (12, 500), "status-pill": (11.5, 600), "chip": (11.5, 600),
    "eyebrow": (11, 700), "badge": (11, 700), "mini": (11, 700), "group-label": (10.5, 700),
    "source-chip": (10.5, 650), "key-hint": (10.5, 700), "new-per-episode": (10, 600),
}
LETTER_SPACING_EM = {"eyebrow": 0.12, "group-label": 0.1}
# --- W2.2: the type roles the mock draws that A4 didn't name (the anatomy digest, tracks/window/work/w22) ---------- #
TYPE.update({
    "subline": (11.5, 400), "position": (12, 400), "tab-count": (12, 400), "needs-file": (11.5, 400), "month": (11.5, 700), "goal-label": (13, 650),
    "disk-mark": (11, 650), "episode-label": (13, 400), "date": (12, 400), "cover-title": (7, 700),
    "cover-title-large": (12, 700),
})
LETTER_SPACING_EM.update({"month": 0.1, "cover-title": 0.06, "cover-title-large": 0.06})
# --- end W2.2 -------------------------------------------------------------------------------------------------------- #


def font_families(language="ja", script=None):
    """Segoe UI first, then the language's own family (so Han characters take its shapes): Japanese, or Chinese in
    Simplified (`script` "s" or "hans") or Traditional ("t" or "hant")."""
    if language == "zh":
        key = "zh-hant" if script in ("t", "hant", "tw") else "zh-hans"
    else:
        key = "ja"
    return FAMILY + FAMILY_BY_LANGUAGE[key]


def text_factor(text_size=DEFAULT_TEXT_SIZE):
    return TEXT_SIZES.get(text_size, TEXT_SIZES[DEFAULT_TEXT_SIZE])


def font(name, text_size=DEFAULT_TEXT_SIZE):
    """(px, drawn weight) of a type role at a text size."""
    px, weight = TYPE[name]
    return (round(px * text_factor(text_size), 2), DRAWN_WEIGHT[weight])


# --- Sizes, spacing, radii, shadows (A4) ---------------------------------------------------------------------------- #
# name -> px, scaled by the text size unless named in FIXED_SIZES.
SIZES = {
    "row": 56, "episode-row": 36, "row-cover-w": 31, "row-cover-h": 44, "hero-cover-w": 88, "hero-cover-h": 126,
    "col-diff": 118, "col-stat": 150, "col-acts": 118, "button": 32, "button-sm": 26, "icon-button": 28,
    "icon-glyph": 12,                       # NEEDS-PLAY s3: a one-glyph button's ink height (⟳ ▶ ✕: `style.GlyphButton`)
    "press-room": 18,                       # round 8 row 45: a pressed button's padding, both sides: its arc's room
    #                                         (`press.ARC`, 14, and ~2 px of air each side; fixed, as the arc is)
    "phase-circle": 22, "phase-mark": 12, "phase-gap": 3,   # the phase strip: a circle's side, its logo or character
    #                                         inside the ring, the air between two (fixed: the footer's 39 px is)
    "status-pill": 24, "search-w": 230, "search-w-narrow": 172, "search-h": 32, "generate": 34, "footer": 39,
    "goal-strip": 46, "bucket": 58, "tray": 452, "search-results": 470, "side-panel": 360, "side-panel-narrow": 316,
    "side-rail": 330, "settings-nav": 228, "settings-card-max": 820, "settings-search-max": 520,
    "settings-search-h": 38, "menu-min": 264, "pop": 390, "dialog": 560, "tooltip-max": 300, "switch-w": 36,
    "switch-h": 20, "arrival-number": 56, "icon-square": 26, "title-to-number": 28, "channel-cap": 130,
    "wizard-steps": 244,
}
# the footer: 39 px + the 1 px line above it = the Windows taskbar's 40 px at 100 % (Windows' scale only; G2.3 C3)
FIXED_SIZES = frozenset({"hero-cover-w", "hero-cover-h", "switch-w", "switch-h", "footer", "press-room",
                         "phase-circle", "phase-mark", "phase-gap"})
ICON_PX = (13, 20)                       # icons are fixed sizes in this range
WINDOW_MIN = (1000, 620)
NARROW_BELOW = 1150
SPACING = {"header": (12, 18, 11), "current-body": (16, 24, 84), "list-gap": 2, "settings-row": (11, 16),
           "settings-sub-indent": 36, "settings-card-gap": 16, "tray-row": (7, 8)}
RADII = {"r": 12, "r-sm": 8, "button": 9, "button-sm": 7, "icon-button": 7, "pill": 99, "cover-row": 5,
         "cover-tile": 7, "cover-goal": 6, "cover-stack": 3, "tray": 14, "search-results": 14, "menu": 11,
         "tooltip": 8, "toast": 12, "dialog": 16, "sheet": 16, "source-chip": 4}
# name -> (x, y, blur, spread, colour); the ghost adds a 1 px accent ring, the primary button glows on hover.
SHADOWS = {
    "tray": (0, 30, 70, -20, "#000000"), "search-results": (0, 30, 70, -20, "#000000"),
    "menu": (0, 24, 50, -16, "#000000"), "dialog": (0, 40, 90, -20, "#000000"),
    "toast": (0, 20, 40, -14, "#000000"), "tooltip": (0, 14, 32, -12, "#000000"),
    "sheet": (0, -30, 60, -20, "#000000"), "drag-ghost": (0, 24, 50, -12, "#000000cc"),
    "hero-cover": (0, 10, 26, -10, "#000000"), "primary-button": (0, 6, 18, -8, "accent"),
    "bar-dot": (0, 0, 10, 0, "accent"),          # the bottom bar's dot glows (the mock's `.foot .dot`)
}


def size(name, text_size=DEFAULT_TEXT_SIZE):
    """A size in px at a text size (fixed sizes never scale)."""
    px = SIZES[name]
    return px if name in FIXED_SIZES else round(px * text_factor(text_size), 2)


# --- Motion (05 §5.5; A4 Motion) ------------------------------------------------------------------------------------ #
EASE = (0.2, 0.7, 0.3, 1.0)              # cubic-bezier(.2, .7, .3, 1)
FAST = 120                               # ms: hovers, the switch's track colour
SLOW = 260                               # ms
EASE_IN_OUT = (0.42, 0.0, 0.58, 1.0)     # CSS `ease-in-out`: the bar's pulse (the mock's `pulse 1.4s ease-in-out`)
MOTION = MappingProxyType({
    "gap-slide": 190, "ghost-glide": 160, "ghost-removed": 150, "tray-fade": 140, "overlay-pop": 140,
    "tray-pop": 160, "side-panel": 260, "side-panel-shift": 24, "sheet": 260, "buckets": 260, "buckets-rise": 40,
    "dialog-scrim": 160, "dialog-card": 180, "toast-rise": 260, "toast-rise-px": 12, "toast-shown": 6500,
    "toast-shown-anki": 12000, "row-flash": 1600, "switch-knob": 260, "chevron": 260, "hover": FAST,
    "mining-spin": 1200, "footer-pulse": 1400, "generate-bar": 300,
    "press-glint": 2400,                 # round 8 row 45: the known count's glint running along its underline once
    "phase-fade": 260,                   # the phase strip: a circle's done tick fading back to dim (after its 2 s)
    "help-clip": 1000,                   # help cards: the clip player's loop on the clock (it swaps at its frames' own times)
    "stats-breathe": 3600,               # Stats round 3: the next milestone's halo, 55 → 100 → 55 % (still under reduced)
    "pad-flash": 320,                    # the sort screen: a pad key flashing as its key is pressed (Mado-P)
    "mark-flap": 2800,                   # setup's load screen: the mark's wings, one slow beat down and up again
    "tooltip-delay": 380, "tooltip-again": 60,
    "tooltip-again-within": 500, "fit-debounce": 80, "drag-start-px": 6, "click-swallow-after-drag": 50,
    "auto-scroll-px-per-frame": 12, "auto-scroll-edge": 50, "auto-scroll-dock": 48,
    "auto-scroll-tick": 16,              # ms between a drag's auto-scroll steps (the hand's, kept under Reduced motion)
    # distances (px) the overlays travel as they open (M2.1; the mock's `pop` −4 px, `dlgin` +10 px)
    "pop-shift": 4, "dialog-rise": 10, "toast-bottom": 48,
})
# Springs on the one clock (W3.1a §3; the reference's touches, ref-extract §8): a preset is (ω rad/s, ζ). ζ 1 is
# critically damped (home without passing it), under 1 overshoots and settles. Distances in px.
SPRINGS = MappingProxyType({
    "hover-lift": (13.5, 1.0),           # a row on the ground lifts under the hand (97 % at ≈ .4 s)
    "hover-release": (13.5, 0.5),        # ... and falls with ζ .5 until it passes rest, then critically home from below
    "hover-neighbour": (13.5, 1.0),      # its neighbours ease apart after it
    "inset": (24.0, 1.0),                # fall into place (r5Inset): down to `inset-px` at 1/ω ≈ 42 ms, then home
    "drag-part": (22.0, 1.0),            # neighbours parting under a drag: the reference's own parting (an arrival's
                                         # covers, crit ω 22) — 92 % by the old tween's 190 ms, and never past the slot
    "slot": (28.3, 0.5),                 # a well's slot opening under the hand (2π·4.5)
    "vein-lead": (34.0, 1.0),            # the tab vein's leading end
    "vein-tail": (22.0, 1.0),            # ... and its trailing end
    "press": (36.0, 1.0),                # a press going down
    "release": (26.0, 1.0),              # ... and coming back
    "sheet": (22.0, 1.0),                # --- W3.2 Q2: Goal's sheet rising into place (critical: never past it; ≈ 260 ms)
    "lift-px": 2, "neighbour-px": 1.5, "inset-px": 1.5,
    "sub-step-ms": 6,                    # the physics' step: never longer, whatever the frame interval
    "catch-up-ms": 1000,                 # a stalled clock (a sleep, a long step) catches up at most this much
    "rest-x": 0.005, "rest-v": 0.05,     # at rest: |x − target| and |v| (per s) under these, then it snaps home
})


# --- W2.2: the generated cover (the fallback and the offline look, 05 §5.6; mock.html `pieceCover`) --------------- #
def _hsl(h, s_, l_):
    """CSS hsl() -> `#rrggbb` (h in degrees, s and l 0–1)."""
    h = (h % 360) / 360.0
    def f(n):
        k = (n + h * 12) % 12
        a = s_ * min(l_, 1 - l_)
        return 255.0 * (l_ - a * max(-1.0, min(k - 3, 9 - k, 1.0)))
    return hex_of(f(0), f(8), f(4))


def title_hue(title):
    """The mock's hue for a title with no cover: (h·31 + code point) mod 360 over its characters."""
    h = 0
    for ch in title or "":
        h = (h * 31 + ord(ch)) % 360
    return h


def generated_cover(title):
    """(top, bottom) of a title's painted cover: a 160° gradient from hsl(h 45% 30%) to hsl(h+40 40% 16%)."""
    h = title_hue(title)
    return _hsl(h, 0.45, 0.30), _hsl(h + 40, 0.40, 0.16)
# --- end W2.2 -------------------------------------------------------------------------------------------------------- #


def tokens(theme=DEFAULT_THEME, text_size=DEFAULT_TEXT_SIZE):
    """Everything the shell needs for one theme at one text size, in one read-only mapping."""
    return MappingProxyType({
        "theme": theme if theme in _COLOURS else DEFAULT_THEME, "colours": colours(theme),
        "iris": IRIS.get(theme, IRIS[DEFAULT_THEME]), "glow": GLOW.get(theme, GLOW[DEFAULT_THEME]),
        "title_bar": TITLE_BAR.get(theme, TITLE_BAR[DEFAULT_THEME]), "palette": palette(theme),
        "text_factor": text_factor(text_size), "fonts": {name: font(name, text_size) for name in TYPE},
        "sizes": {name: size(name, text_size) for name in SIZES}, "radii": dict(RADII), "shadows": dict(SHADOWS),
        "ease": EASE, "fast": FAST, "slow": SLOW, "motion": MOTION,
    })


# --- W3.1a frame --------------------------------------------------------------------------------------------------- #
# The frame (W3.1a package E, `app/qt/frame.py`; ref-extract §1–2, §8): the header + tabs band and the bottom band
# (the Goal dock over the footer), their baked edges onto the content, the vein, the level ▾, the emerald, the known
# corner, Goal's bar and the wells. Distances in px (× the text size only where said); alphas 0–1.
FRAME = MappingProxyType({
    "edge-strip": 14,               # the frame's baked shadow onto the content: its tail past 14 px is under 2 %
    "progress-alpha": 0.7,          # Generate's share, an iris hairline along the header's foot (list-r14m :1627)
    "progress-busy-alpha": 0.3,     # a job running with no share to show: the hairline whole, quieter (never pulsing)
    "vein-h": 5, "vein-inset": 10, "vein-min": 6,          # under the current tab, 10 in from each side (:1853)
    "vein-segments": 14, "vein-seeds": 8,                  # its pre-drawn shapes: 14 segments, a fixed set of 8 seeds
    "vein-top-w": 0.45, "vein-top-alpha": 0.45, "vein-node-alpha": 0.85,       # its lit top line and nodes (:8164)
    "chevron": 10, "mark-dot": 6,   # the level ▾'s chevron, and its mark (Generate stale / failed, the journey owed)
    "emerald": 16,                  # the footer's emerald: the milestones' cut gem (`stone_shapes`), this high
    "emerald-unlit": (0.45, 0.52),  # ANKI-GEM: the same gem unlit (Anki doesn't answer): each facet 45 % toward the
                                    # emerald's base (green, never grey), then at 52 % of its brightness
    "known-step": 2500,             # the known corner's milestone: the next multiple of this
    "known-hairline-alpha": 0.75,
    "dock-pad": (10, 24),           # the dock band's padding (top and bottom, the sides)
    "goal-bar": 46,                 # Goal's bar, × the text size (52.9 at Medium)
    "goal-bar-radius": 10,
    "dock-cover": (26, 37), "dock-cover-overlap": 12, "dock-cover-turn": 2.0, "dock-covers": 9,
    "dock-cover-grey": 0.62, "dock-cover-alpha": 0.8,      # the loose hand: grey at 62 % and .8, made once
    "dock-cover-grey-generated": 0.9,   # a generated cover (already a dark gradient) greyed lighter (S4); .62: real art
    "well-gap": 10, "well-covers": 3, "well-slot": 6, "well-cover-gap": 5, "well-wall": 2,
    "slot-fill-alpha": 0.08,        # an open slot's fill: its gem's light at 8 %
})
FRAME_COLOURS = MappingProxyType({
    "known-ink": "#a9b3c3",                 # the known number, large and dim (:1599)
    "milestone-left": "#1c2533",            # the milestone hairline past the progress (:7656; up to it, the iris blue)
    "vein-node": "#f2fbff",                 # the vein's three diamonds (:8170)
})
TYPE.update({"known-number": (21, 600), "foot-chip": (11.5, 400), "level": (12.5, 400)})
SHADOWS.update({
    "frame-edge": (0, 12, 14, -12, "#000000f2"),      # the header + tabs band onto the content (:1743)
    "dock-edge": (0, -12, 14, -12, "#000000f2"),      # the bottom band onto the content, upward (:1745)
    "goal-bar": (0, 3, 6, -3, "#000000f2"),           # Goal's bar keeps its lift (:1795, L14)
})


# --- W3.1a rows ---------------------------------------------------------------------------------------------------- #
# Current's one-line row, the string on it, Up Next flat, the grooves (W3.1a package D, `app/qt/rows.py`; ref-extract
# §3–§4, §6–§7, list-r14m :655–700, :808–822, :1498–1522): px, × the text size where marked `*`; alphas 0–1. Finished's
# rows keep today's layout (`SIZES["row"]`, C-scope §2.3).
ROW_LINE = MappingProxyType({
    "height": 60,                   # * a Current row (69 at Medium)
    "gap": 4,                       # between two rows: half above the slab, half below (a lift moves inside it)
    "line": 4,                      # a groove's own strip (the top-20 and Soon lines): its 2 px in the middle
    "soon-look": "iris",            # the Soon line's 1 px colours: "iris" (cyan → blue → purple) or "accent" alone
    "soon-alpha": 0.85,             # ... its strength at rest (1 under the hand)
    "soon-fade": 0.45,              # ... whole over the first 55 %, then fading out over the last 45 %
    "line-hit": 12,                 # ... and its hover area, at least (S10)
    "pos": 26,                      # * the number's column
    "art-min": 92, "art-max": 150,  # * the wide art: 10 % of the list's width, between these
    "art-share": 0.10,
    "art-fade": 0.45,               # the art is opaque for its first 45 %, then fades to nothing at its right edge
    "art-focus": 0.22,              # a cover cropped to the strip from 22 % down (a banner's centre, 30 %, when there is one)
    "gap-x": 12,                    # between the line's columns
    "string-in": 14,                # the string starts 14 px past the gap after the title
    "pad-right": 10,
    "diff": 104,                    # * % · N new
    "icon-w": 26, "icon-h": 28,     # * a status as its icon, in the hover group
    "button": 28,                   # * ▶ and ⋯ in the hover group
    "hover-pad": 4, "hover-gap": 2, # the hover group (over the string's end, holding no room)
    "hover-fade": 20,               # the string fades out under it over 20 px
    "anki-icon": 15,                # the Anki count's mark
    "mover-w": 22, "mover-h": 18, "mover-pad": 5,      # ↑ ↓ in the number's column
    "dim": 0.45,                    # a stone that won't mine itself (not mined, not watched, below the top-20 line)
    "shadow": 4,                    # the lifted row's baked shadow, inside its own gap
    "shadow-alpha": 0.62, "lift-line-alpha": 0.09,     # the shadow, and the lit top line, at the lift's share
    "open-pad": 10,                 # under an opened row's episodes
    "show-line": 26,                # * an opened group's show line, above each show's episodes (LM11b)
    "hero-pad-x": 20, "hero-pad-y": 16, "hero-pad-right": 18, "hero-gap": 18, "hero-below": 8,
    "hero-trillion": 20,            # ▶ Play's trillion, in its kind's gem
    "hero-string": 30,              # * the Up Next string's band, under its numbers
    "sheen-alpha": 0.05,            # an opened row's one sheen, at its brightest
})
ROW_COLOURS = MappingProxyType({
    "string": "#2c3a4e",            # the string's hairline (list-r14m :675)
    "open-row": "#0e141d",          # an opened row's ground (:705, flat)
    "sheen": "#ffffff",             # its sheen (at `sheen-alpha`), baked into the head's picture
    "shadow": "#000000",            # the lifted row's shadow (at `shadow-alpha`)
    "lift-line": "#ffffff",         # ... and its lit top line (at `lift-line-alpha`)
})


# --- W3.1a drag ---------------------------------------------------------------------------------------------------- #
# The drag in the window (W3.1a §2, `app/qt/drag.py`; ref-extract §8 *drag*, list-r14m :4262, :4290–4306, :4325–4331):
# the ghost (the row's cached picture, its long shadow `SHADOWS["drag-ghost"]` and a 1 px accent ring, turned and grown a
# little), the placeholder its slot leaves, and how long the window's own copy of the order waits for the store. Px;
# alphas 0–1. Its times are `MOTION`'s (drag-start-px, ghost-glide, ghost-removed, click-swallow-after-drag,
# auto-scroll-*), its springs `SPRINGS["drag-part"]`.
DRAG = MappingProxyType({
    "ghost-turn": 0.8,              # degrees
    "ghost-scale": 1.015,
    "ghost-alpha": 0.97,            # over the list
    "ghost-alpha-well": 0.45,       # over a well or the Finished tab: it is about to leave the list
    "ghost-radius": 10,
    "ghost-ring": 1,                # the accent ring
    "placeholder-ring": 1.5,        # the slot left behind: its fill and an inset accent ring at 60 %
    "placeholder-ring-alpha": 0.6,
    "placeholder-radius": 8,
    "join-fill-alpha": 0.14,        # a held join's target: its tint under the dashed outline (Sonic 2026-11-01: clear)
    "settle-ms": 300,               # the window's own order stands until the writer has been idle this long
    "answer-ms": 10000,             # ... then till the store's view read after that comes: one that never comes lets
                                    # it go this long after the ask (alpha 9.1, `drag.DragController._no_answer`)
    "message-ms": 4000,             # a line said in the footer's slot holds it this long (over the update chip)
    "near": 3,                      # painted neighbours on each side handed to the writer (an anchor gone meanwhile)
    "px-rest": 0.05,                # a px spring rests once this close (L5: its drawn value no longer changes)
    "ghosts-kept": 4,               # ghosts baked as the pointer rested on a row, kept (C5: the newest rows')
})
DRAG_COLOURS = MappingProxyType({
    "placeholder": "#1a2a3a",       # the slot's fill (list-r14m :4330)
})


# --- W3.3 (Settings) ------------------------------------------------------------------------------------------------ #
# The Settings page's controls (W3.3 P2; the foundation brief §7 *Controls*, §8 *Marks*; the old mock's CSS
# mock-g16 :585–645): the slab tint, the channel's rib and vein, the toggle's tablet and gem, the level slider's well,
# chambers and gem, the tablets, the status mark — flat (RS-1: no stone texture, no painted light; the shapes and their
# movement only). **Invented here:** every value below but the tint is Mado's flat stand-in for what the brief says in
# words; one line each to change once Sonic names a value. Contrast (Sonic: "Readability is critical here"): every text
# a control shows is ≥ 4.5:1 unchosen and ≥ 7:1 chosen on the slab, the tinted slab and the cut floors
# (tests/qt/test_settings_controls.py works it out from these values).
_W33_TINT = ("mix", "slab", 93, "accent", 7)
MIXES.update({
    # every other section, a breath toward the accent (mock.html :613, there over `surface`; here over the slab)
    "settings-slab-tint": ("mock.html :613; RUNBOOK W3.3", _W33_TINT),
    # a tablet (adding; brief §7): its face nearer than either slab (rule 1), lit when on
    "settings-tablet": ("brief §7 adding", ("mix", "line", 60, _W33_TINT, None)),
    "settings-tablet-on": ("brief §7 adding, lit", ("mix", "accent-wash", 60, "line", None)),
    # grey text that still says something: a greyed row (≥ 4.5:1 on both slabs) and a chosen card's line (≥ 7:1)
    "settings-ink-greyed": ("brief §7 contrast ≥ 4.5", ("mix", "ink-dim", 85, "ink-faint", None)),
    "settings-ink-chosen-line": ("brief §7 contrast ≥ 7", ("mix", "ink", 60, "ink-dim", None)),
    # the toggle (brief §7): a hewn channel in a slate tablet, a rough gem — dark off, the sapphire's light on
    "toggle-lit": ("brief §7 the toggle, lit", ("mix", GEM["sapphire"][1], 30, "cut", None)),
    "toggle-lip": ("brief §7 the toggle's hewn channel: its lower lip lit", ("mix", "line-hi", 70, "ink-faint", None)),
    "toggle-gem-off": ("brief §7 the toggle, dark", "ink-faint"),
    "toggle-gem-off-shade": ("brief §7 the toggle, dark", ("mix", "ink-faint", 55, "cut", None)),
    "toggle-gem-off-facet": ("brief §7 the toggle, dark", ("mix", "ink-dim", 70, "ink-faint", None)),
    "gem-sapphire-shade": ("gem-kit.js GEM sapphire base", GEM["sapphire"][0]),
    "gem-sapphire": ("gem-kit.js GEM sapphire light", GEM["sapphire"][1]),
    "gem-sapphire-facet": ("gem-kit.js GEM sapphire edge", ("mix", GEM["sapphire"][2], 60, GEM["sapphire"][1], None)),
    # the level slider's gem (brief §7): lifted, nearer and lit toward the aqua; at rest a faint light on the well
    "slider-gem-lifted": ("brief §7 the slider's gem, lifted", ("mix", GEM["sapphire"][1], 65, IRIS["night"][0][1], None)),
    "slider-glow": ("brief §7 the slider's gem at rest", ("mix", GEM["sapphire"][1], 16, "cut", None)),
    "slider-chamber": ("brief §7 a chamber at each level", ("mix", "cut", 40, "#000000", None)),
    # the emerald (brief §8 *connected*): a round cut stone, lit or dark
    "emerald": ("gem-kit.js GEM emerald light", GEM["emerald"][1]),
    "emerald-shade": ("gem-kit.js GEM emerald base", GEM["emerald"][0]),
    "emerald-facet": ("gem-kit.js GEM emerald edge", ("mix", GEM["emerald"][2], 60, GEM["emerald"][1], None)),
    "emerald-dark": ("brief §8 the emerald, dark", ("mix", GEM["emerald"][0], 45, "cut", None)),
    "emerald-dark-facet": ("brief §8 the emerald, dark", ("mix", GEM["emerald"][0], 70, "ink-faint", None)),
})
_COLOURS = {theme_: _build(theme_) for theme_ in THEMES}

# The light the painters lay over a floor (alpha 0–1): the vein is the iris at 0.75 of its light (brief §7); the level
# slider's channel runs the iris's blue → purple a little quieter, so the gem and the chosen chamber stay the brightest.
SETTINGS_LIGHT = MappingProxyType({"vein": 0.75, "channel": 0.6})
# The Titles tile's covers (TITLES-COVERS, look-titles-2): the part above the known % is the same cover greyed
# (`grey`, 0–1) at `strength`; `edge` is the quiet `ink` line where the two meet, `ring` the cover's own inner edge.
STATS_COVER_FADE = MappingProxyType({"strength": 0.24, "grey": 0.85, "edge": 0.44, "ring": 0.08})
# The two slabs every other section alternates (RUNBOOK W3.3: "every other section tinted") and the floors a control
# cuts into them: what every text role is proven against.
SETTINGS_GROUNDS = ("slab", "settings-slab-tint")
SETTINGS_FLOORS = ("cut",)
# The page's text roles (S5: P3 proves every one on both slabs) and the controls' own (proven with the controls): role ->
# a colour name of `colours()`. Unchosen text ≥ 4.5:1, chosen ≥ 7:1.
SETTINGS_TEXT = MappingProxyType({
    "label": "ink", "help": "ink-dim", "group": "ink-dim", "nav-lit": "ink", "nav-unlit": "ink-dim", "hint": "ink-dim",
    "search": "ink", "placeholder": "ink-dim", "greyed": "settings-ink-greyed",
    "chosen": "ink", "unchosen": "ink-dim", "chosen-line": "settings-ink-chosen-line", "value": "ink",
    "status": "ink", "status-off": "ink-dim",
})
SETTINGS_CHOSEN_ROLES = frozenset({"label", "nav-lit", "search", "chosen", "chosen-line", "value", "status"})
# Compact density (05 §5.12; the mock's `.segc` 5 × 11 px padding, `.num` 64 × 30, `.pill` 26 high, `.choice` 8 × 11),
# each × the text size (the toggle too: the fixed `switch-w` / `switch-h` read too small, the lead's 2026-10-15 round).
SIZES.update({
    "settings-seg-pad-y": 5, "settings-seg-pad-x": 11, "settings-num-w": 64, "settings-num-h": 30,
    "settings-pill-h": 26, "settings-pill-pad-x": 10, "settings-card-pad-y": 8, "settings-card-pad-x": 11,
    "settings-card-gap": 5, "settings-card-w": 560, "settings-text-w": 220, "settings-select-w": 180,
    "settings-slider-w": 360, "settings-slider-well": 26, "settings-gem": 15, "settings-emerald": 10,
    # the toggle's tablet: the mock's 36 × 20 at Small, × the text size (41 × 23 at Medium: the lead's ≥ 40 × 22)
    "settings-toggle-w": 36, "settings-toggle-h": 20,
})
# The controls' motion (brief §6–7; the reference's springs as the clock's durations): the vein travels as the tab's
# (its leading end there first, the trailing end catching up); the toggle's gem slides (the switch's knob, 260 ms), its
# light comes up quickly and leaves a little slower; the slider's gem lifts (ω 34, ζ 0.9: settled in about 130 ms),
# glides after the hand, then falls in (85 ms) and stops hard. Reduced motion and the freeze switch: each jumps.
SETTINGS_MOTION = MappingProxyType({
    "vein-travel": SLOW, "vein-lead": 0.6, "toggle-slide": MOTION["switch-knob"], "toggle-light-up": FAST,
    "toggle-light-down": SLOW, "slider-lift": 130, "slider-lift-omega": 34.0, "slider-lift-zeta": 0.9,
    "slider-glide": FAST, "slider-fall": 85, "slider-follow": 18.0, "slider-hold-px": 16, "slider-hold": 0.2,
})
# The page (W3.3 P3; mock.html :585–645, the RUNBOOK's measures at Medium): the nav on its own ground (the mock's
# `.set-nav`, its lit item the mock's `.navi.on`), the reveal's wash over a row (a breath of the accent: at 8 % every
# text on it still clears its floor on both slabs), its text roles, sizes, type and motion.
MIXES.update({
    "settings-nav": ("mock.html :586 .set-nav", ("mix", "surface", 45, "bg", None)),
    "settings-nav-lit": ("mock.html :594 .navi.on", "accent-wash"),
    "settings-row-wash": ("RUNBOOK W3.3 reveal: the row washed once", ("mix", "accent", 8, "transparent", None)),
    # the tile behind Anki Miner's black logo (PL; LOGOS.md: "a 1 px #2d2d2d ring or a SURFACE tile behind it, never a
    # change to its colours"): the card's own grey — 3.0's `surface` is too near black to show the tile's edge
    "logo-tile": ("LOGOS.md: Anki Miner's tile behind its logo", "#2d2d2d"),
})
_COLOURS = {theme_: _build(theme_) for theme_ in THEMES}
SETTINGS_TEXT = MappingProxyType({**SETTINGS_TEXT, "sub-label": "ink-dim", "more": "accent", "kbd": "ink-dim",
                                  "nav-head": "ink-dim"})      # (Mado-EZA: the nav's heads, Cards · Library · App)
# where the page's own roles sit besides the two slabs (S5: proven in place by tests/qt/test_settings_page.py)
SETTINGS_PAGE_GROUNDS = MappingProxyType({
    "label": SETTINGS_GROUNDS, "sub-label": SETTINGS_GROUNDS, "help": SETTINGS_GROUNDS, "group": SETTINGS_GROUNDS,
    "hint": SETTINGS_GROUNDS + ("content",), "more": SETTINGS_GROUNDS, "greyed": SETTINGS_GROUNDS,
    "value": SETTINGS_GROUNDS, "nav-lit": ("settings-nav-lit",), "nav-unlit": ("settings-nav",),
    "nav-head": ("settings-nav",), "search": ("cut",), "placeholder": ("cut",), "kbd": ("cut",),
})
TYPE.update({
    "settings-head": (12, 700), "settings-label": (13, 550), "settings-help": (11.5, 400), "settings-nav": (13, 400),
    "settings-more": (12.5, 400),
})
LETTER_SPACING_EM.update({"settings-head": 0.1})
SIZES.update({
    "settings-nav-icon": 15, "settings-head-icon": 16, "settings-search-icon": 14, "settings-more-icon": 12,
    "settings-tile-icon": 24,               # S12: a choice tile's drawn mark (Practicing's four, r7)
    # a row's words never narrower than this beside its control; narrower, they stand above it (FX-page B4 / S7)
    "settings-words-min": 200,
    # Fine-tune (Mado-EZA): a changed row's dot, drawn in the row's left margin, and the room a press of it takes
    "settings-dot": 6, "settings-dot-hit": 14,
})
SPACING.update({
    "settings-nav": (18, 10, 20, 16), "settings-main": (18, 26, 60), "settings-head": (13, 16, 11),
    "settings-group": (14, 16, 5), "settings-more": (8, 16, 12), "settings-search-gap": 14,
})
SETTINGS_MOTION = MappingProxyType({
    **SETTINGS_MOTION,
    "page-scroll": SLOW,                     # the nav's click and a reveal glide the page there; reduced: a jump
    "row-wash": MOTION["row-flash"],         # a revealed row's wash, fading once
    "row-wash-steady": 1000,                 # reduced motion: a steady wash this long, then gone
})
# --- end W3.3 ------------------------------------------------------------------------------------------------------ #
# --- W3.2 Q5: Needs you's cracked amber stone on its tab (ref-extract row 115, `rough3`; flat: no shadow, no blur) ---- #
NEEDS_STONE = MappingProxyType({
    "fill": "#24190a", "stroke": "#b9873a", "top": "#4d3613", "left": "#3a280d", "crack": "#e2b86a",
    "left-alpha": 0.7, "crack-alpha": 0.45, "number-shade": "#000000e6",
})
NEEDS_STONE_PX = 24                     # its square (viewBox 24), × the text size
TYPE.update({"needs-stone": (13, 700)})    # its number (13.2 px, 800 in the reference: drawn 700)
# --- end W3.2 Q5 -------------------------------------------------------------------------------------------------- #
# --- The Settings revamp, S1 (TheForge 3.0/tracks/window/DESIGN-LANGUAGE.md § 2.3; work/settings-revamp/BUILD-PLAN.md)
# The design language's new tokens, read by the revamp's frame (S3) and chapters (S5–S15); nothing reads them before.
# Type, sizes and spacing below are the reference page's px (r7, 1280 × 800 at the text size M) ÷ 1.15, so `size()` /
# `font()` give the page's own px at M and scale with S / L like every other size; radii and the vein are the page's px
# as they are, never scaled (as `RADII` is everywhere). The colours the page shares with the window today
# (`cut`, `settings-nav`, `settings-tablet`, `toggle-lit`, the vein's `IRIS` …) already equal § 2.3's table: not
# repeated here.
#
# The Houseki members' gems (branding/PROCESS.md § Colours taken; Tools r2 `build.py` TOOL_GEM), as GEM: base, light,
# edge. Only where that member touches the screen (§ 1.6), five touches a page at most. Torii is not here on purpose:
# its name and colour are never shown until it is out (Sonic, 2026-12-15); Tools' veiled tile is an outline in `line-hi`.
# **Invented here:** Surasura's aquamarine base and edge (the light, #4fc3e8, is the brand's), derived as the others.
SUITE = MappingProxyType({
    "hato": ("#a8483e", "#f8a890", "#ffe4da"),       # opal (its light = SOURCE_INK["hato"], the folder chip's)
    "piyo": ("#127230", "#54c072", "#c9f5d2"),       # spring jade
    "ukai": ("#a06818", "#f5b73b", "#f8e098"),       # citrine
    "tsubasa": ("#5a3fb4", "#a98bff", "#e9e0ff"),    # amethyst (the iris's violet)
    "surasura": ("#1a7690", "#4fc3e8", "#d4f3fb"),   # aquamarine: an act's lead gem
})
# The card picture (S8): one Anki card drawn in the card's own look, not the window's (r7 `--card*`), and the pitch
# accents' colours — the journey page's own (`templates/journey/page.html` --heiban … --odaka), so a word is the same
# colour on the card, in Settings and on the journey. Atamadaka is 4.0:1 on the card: a word in it is drawn large (the
# card's word), never as body text (tests/test_theme.py proves 3:1 for each, 4.5:1 for the card's ink and dim).
CARD = MappingProxyType({"ground": "#221c33", "ink": "#ece8f6", "dim": "#a59dbd"})
PITCH = MappingProxyType({"heiban": "#6f9fd8", "atamadaka": "#dc4a45", "nakadaka": "#d69a55", "odaka": "#5faa79"})
MIXES.update({
    # the fold, open: a ground a little darker than the slab it hangs from (r7 `.fine`)
    "settings-fold": ("r7 .fine", ("mix", "bg", 55, "slab", None)),
    # the big count (*9,874* known) in the bottom bar's own known ink (§ 2.3 *Type*: `known-ink`)
    "settings-count": ("DESIGN-LANGUAGE § 2.3; FRAME_COLOURS known-ink", FRAME_COLOURS["known-ink"]),
})
_COLOURS = {theme_: _build(theme_) for theme_ in THEMES}
# Type (§ 2.3 *Type*): name -> (px at S, weight). Numbers are tabular (the painters set it).
TYPE.update({
    "settings-question": (21, 600),          # a chapter's question: 24 / 600 at M, line 1.25
    "settings-route-head": (16.5, 600),      # *Your setup*: 19 / 600
    "settings-row-name": (13, 600),          # a row's name: 15 / 600 (its body 15 / 400: `settings-row-body`)
    "settings-row-body": (13, 400),
    "settings-tile-name": (14, 600),         # a tile's name: 16 / 600
    "settings-tile-line": (11.5, 400),       # a tile's one line: 13.2
    "settings-sample": (17.5, 400),          # a sample sentence in a tile / box: 20 (line 1.6)
    "settings-sample-wide": (19, 400),       # … in a two-across tile: 22
    "settings-figure": (23.5, 600),          # a readout's figure: 27 / 600
    "settings-figure-caption": (11.5, 400),  # its caption: 13.4
    "settings-count": (29.5, 600),           # the big count (*9,874*): 34 / 600
    "settings-list-line": (13, 400),         # a quiet-list line: 14.8 (lit: 600)
    "settings-act": (10.5, 700),             # an act's lead: 12 / 700, caps
    "settings-list-head": (10, 700),         # the list's act head: 11.5 / 700, caps
    "settings-state": (11.5, 400),           # a state / example line: 13.2–13.5
    "settings-fold-count": (12, 600),        # the fold's count: 13.8
})
LETTER_SPACING_EM.update({"settings-act": 0.1, "settings-list-head": 0.1})
SETTINGS_LINE_HEIGHT = MappingProxyType({"settings-question": 1.25, "settings-sample": 1.6, "settings-sample-wide": 1.6})
# Space and shape (§ 2.3 *Space and shape*). The page's roomy measures under their own names: today's compact page
# keeps reading `settings-nav` / `settings-card-max` until S3 moves it onto these (S12 retires what nothing reads).
SIZES.update({
    "settings-list-w": 209,                  # the quiet list: 240 at M
    "settings-list-line-h": 27,              # a list line: 31
    "settings-column-max": 835,              # the page column: 960
    "settings-row-min": 50.5,                # a row: ≥ 58
    "settings-fold-row-min": 38,             # a fold row: 44
    "settings-find-w": 287, "settings-find-h": 36.5,   # search: 330 × 42
    "settings-seg-h": 33,                    # a segmented choice: 38
    "settings-tablet-h": 31.5, "settings-chip-h": 26,  # tablets 36, kind chips 30
    "settings-route-stone": 31.5,            # the route's stones: 36 (26 while walking)
    "settings-route-stone-walk": 22.5,
    "settings-toggle-gem": 24.5,             # the toggle's gem: 28 (its tablet: `settings-toggle-w` / `-h`)
    "settings-card-picture-w": 282,          # the card picture: 324
    "settings-help-ring": 16.5,              # the ? beside a question: 19
})
# The Stats tab (STATS-ADAPT, 2026-12-17; its design: TheForge tracks/window/work/stats-adapt/DESIGN.md § 3): Settings'
# roomy frame, and a slab's picture beside its rows until the column is too narrow for both (then stacked).
SIZES.update({
    "stats-side-w": 261,                     # a slab's rows beside its picture: 300
    "stats-stack-at": 713,                   # under this column width the picture and its rows stack: 820
    "stats-chart-h": 174,                    # a chart's bars or line: 200
    "stats-panel-w": 240,                    # Media's picked title, beside its table: 276
    "stats-table-row": 48.5,                 # a Media row: 56
    "stats-ring": 130,                       # Achievements' ring: 150
    "stats-cell": 29.5,                      # a day of Piyo's five weeks: 34
    "stats-stone": 15.5,                     # a skill's or a badge's stone: 18
    # Round 2 (DESIGN2.md § 6): the board of six tiles, its rail, the record.
    "stats-board": 1009,                     # the board's column: 1,160
    "stats-tile-w": 244.5,                   # a small tile (Titles, Hours, Words & cards, Piyo): 281 × 180
    "stats-tile-h": 143.5,                   # (165: the window's view is 626 px at 1280 × 800, not the design's 653)
    "stats-tile-pic": 36.5,                  # a small tile's picture: 42
    "stats-tile-hero": 156.5,                # How far's tile, a floor: 180 (round 3: its content sets it, ≈ 214)
    "stats-board-chart": 80,                 # its chart: 92 (round 3, the board in one screen; 104 in round 2)
    "stats-strip": 87,                       # the milestone's tile: at least 100 (round 3: the road sets it)
    "stats-ring-small": 55.5,                # the strip's ring: 64
    "stats-road-small": 19,                  # the strip's road stones: 22
    "stats-rail": 41.5,                      # the rail a detail opens under: 48
    "stats-record-row": 38.5,                # a month of the record: 44
    "stats-record-stone": 15.5,              # its stone: 18
    "stats-reflow": 869.5,
    # round 3 (DESIGN3.md): the road's arc round the next stone (board / pane), its stones, steps and width bands
    "stats-road-next": 55.5, "stats-road-next-big": 62.5, "stats-road-halo": 9,
    "stats-road-stone": 15.5, "stats-road-stone-2": 22.5, "stats-road-stone-3": 19,
    "stats-road-step": 45, "stats-road-step-mid": 31.5, "stats-road-step-small": 21,
    "stats-road-band-wide": 782.5, "stats-road-band-mid": 608.5, "stats-road-band-small": 348,
    "stats-road-plus": 35, "stats-road-next-cell": 313,
    "stats-road-goal": 28, "stats-road-goal-big": 31.5,                         # a goal title's cover on the road: 32 / 36
    "stats-cover-w": 62.5, "stats-cover-h": 94, "stats-cover-gap": 10.5,
    "stats-cover-tile-w": 24.5, "stats-cover-tile-h": 36.5,
    # TITLES-COVERS (look-titles-2, Sonic 12-18): the Titles tile's covers, each the bar: 26 × 48, 4.6 apart
    "stats-title-cover-w": 22.5, "stats-title-cover-h": 41.5, "stats-title-cover-gap": 4,
    "stats-cover-narrow-at": 487, "stats-cover-small-at": 348,                   # under this column width the small tiles go two by two: 1,000
})
SPACING.update({
    "settings-column-gap": 29.5,             # the list → the column: 34
    "settings-slab-pad": (24.5, 29.5),       # a slab's padding, top / bottom · sides: 28 / 34
    "settings-slab-gap": 14,                 # slabs apart: 16
    "settings-chapter-gap": 19,              # question → picture → rows: 22 · 22
    "settings-row-gap": 15.5,                # a row's name → its control: 18
    "settings-tile-gap": 10.5,               # tiles apart: 12
    "settings-tile-pad": (15.5, 17.5),       # a tile's padding, top / bottom · sides: 18 / 20
    "settings-tool-pad": (22, 20, 8),        # Tools' app tile: top · bottom · its words' side inset (S14)
    "settings-tool-pad-small": (14, 14, 8),  # Tools' small tile: the same three
    "settings-fold-gap": 48.5,               # the fold's two columns apart: 56
})
RADII.update({
    "settings-list-line": 7, "settings-find": 9, "settings-tile": 9, "settings-seg": 8, "settings-tablet": 7,
    "settings-chip": 7, "settings-toggle": 5, "settings-card-picture": 14,
})
# The vein under a chosen tile / segment (§ 2.2–2.3): IRIS at SETTINGS_LIGHT["vein"] (0.75), these px, never scaled
# (a 2.5 px line is a line at every text size).
SETTINGS_VEIN = MappingProxyType({"height": 2.5, "radius": 2, "inset-tile": 20, "inset-seg": 9, "lift-tile": 7,
                                  "lift-seg": 4})
# --- end the Settings revamp, S1 ------------------------------------------------------------------------------------- #
# --- Stats, cut from stone (STATS-CUT; Sonic's round 3 look, 2026-12-19: TheForge tracks/window/work/stats-facet/
# BUILD-SPEC.md § 3) ------------------------------------------------------------------------------------------------- #
# The tones `app/stats_cut.py` names (it spells no colour). Each value is the mock's own sRGB mix (`tools/shapes3.py`),
# written out: the source says the recipe. Night only. Coming up's face is STATS-BUILD's `jlpt-coming` (#2d5f8c);
# until that lands, `stats-coming` holds the same value.
MIXES.update({
    "stats-coming": ("STATS-FACET r3: jlpt-coming (STATS-BUILD 4A), coming up's face", "#2d5f8c"),
    "stats-known-lit": ("STATS-FACET r3: accent 54 · #ffffff 46 (sRGB)", "#aad8f8"),
    "stats-known-shade": ("STATS-FACET r3: accent 50 · #0b2a4a 50", "#36709e"),
    "stats-coming-lit": ("STATS-FACET r3: jlpt-coming 66 · accent 34", "#3f7daf"),
    "stats-coming-shade": ("STATS-FACET r3: jlpt-coming 58 · cut 42", "#1c3a56"),
    # a level that is not the lit one: toward the tinted slab, then lit / shaded as above
    "stats-known-dim": ("STATS-FACET r3: accent 76 · settings-slab-tint 24", "#4e90c0"),
    "stats-known-dim-lit": ("STATS-FACET r3: stats-known-dim 70 · #ffffff 30", "#83b1d3"),
    "stats-known-dim-shade": ("STATS-FACET r3: stats-known-dim 50 · #0b2a4a 50", "#2c5d85"),
    "stats-coming-dim": ("STATS-FACET r3: jlpt-coming 64 · settings-slab-tint 36", "#234565"),
    "stats-coming-dim-lit": ("STATS-FACET r3: stats-coming-dim 74 · accent 26", "#33628a"),
    "stats-coming-dim-shade": ("STATS-FACET r3: stats-coming-dim 58 · cut 42", "#162b40"),
    # the empty well: Settings' cut, as deep under the tinted slab; its top wall a breath softer than cut-wall-top
    "stats-well": ("STATS-FACET r3: cut 5 · settings-slab-tint 95", "#0f1620"),
    "stats-well-wall": ("STATS-FACET r3: cut-wall-top 78 · settings-slab-tint 22", "#040508"),
    # a milestone's end: the gem's empty seat and its struck facet lines
    "stats-seat": ("STATS-FACET r3: cut 55 · settings-slab-tint 45", "#0a0e15"),
    "stats-seat-mark": ("STATS-FACET r3: the mock's MARK", "#2b384c"),
    "stats-glint": ("STATS-FACET r3: the crown's one short lit edge (drawn at alpha 0.5 / 0.45)", "#ffffff"),
    "stats-column-lit": ("STATS-FACET r3: jlpt-coming 38 · accent 62", "#4e95cb"),
    "stats-column-shade": ("STATS-FACET r3: jlpt-coming 70 · cut 30", "#214566"),
    "stats-slab-edge": ("STATS-FACET r3: the mock's slab edge", "#2b3a52"),
})
_COLOURS = {theme_: _build(theme_) for theme_ in THEMES}
# × the text size (the mock's px at M, as the Stats block above): a level's bar 10, Titles' and a tile's small bar 6,
# a milestone's channel 12, a chip's swatch 16 × 10, the channel's gem 21 (19 on a dim row; its seat 0.93 of it)
SIZES.update({
    "stats-bar": 8.7, "stats-bar-small": 5.2, "stats-track": 10.45,
    "stats-swatch-w": 13.9, "stats-swatch-h": 8.7, "stats-track-gem": 18.25, "stats-track-gem-dim": 16.5,
})
