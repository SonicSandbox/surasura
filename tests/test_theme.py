"""The 3.0 window's theme tokens (`app/theme.py`, W1.3; the window's spec 04 §4.2, 05 §5.5, A4; the redesign scope).

What a wrong answer would cost: a colour that drifts from the redesign Sonic signed (2026-10-14, RS-1: the new palette,
flat, one theme); a retired theme name (an old settings.json) that fails the first paint instead of painting the night;
a mix the Qt shell paints differently from the browser's `color-mix(in oklab)`; body text under the contrast floor; a
surface darker than what it lies on (the brief's first rule); a status colour (learned / heads-up / problem) or a gem's
colour that stops meaning one thing.
"""
import os
import re

import pytest

from app import theme

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# The redesign's foundation brief (§3–4) and its reference page (list-r14m :651, :1742–1746, :1975; gem-kit.js :31),
# copied verbatim: the module must equal them.
BRIEF_ROOM = {
    "ground": "#070a0f", "content": "#04060a", "frame": "#0c1017", "goal-bar": "#10151e", "slab": "#0a0e15",
    "cut": "#05070c", "overlay": "#111a2b", "overlay-cut": "#090e18", "overlay-hover": "#182439", "ring": "#26d1cf",
}
REFERENCE_NIGHT = {
    "bg": "#04060a", "surface": "#0a0e14", "raised": "#101621", "line": "#161e2a", "line-hi": "#243044",
    "ink": "#e6ecf5", "ink-dim": "#7d8aa2", "ink-faint": "#56627a",
}
GEM_KIT = {"sapphire": ("#1d4fae", "#4b8ff0", "#d6e7ff"), "emerald": ("#13744f", "#3cc48f", "#d8f8ea"),
           "ruby": ("#98203a", "#e2546f", "#ffdbe3")}


def test_one_theme_ships_the_night():
    """RS-1: one theme in 3.0; Blue, Lighter blue and Sapphire are retired with their picker (themes return in 3.1)."""
    assert theme.THEMES == ("night",) and theme.DEFAULT_THEME == "night"
    assert set(theme.THEME_NAMES) == set(theme.THEMES)
    for table in (theme.IRIS, theme.GLOW, theme.TITLE_BAR):
        assert set(table) == {"night"}


def test_the_room_is_the_briefs():
    """The surfaces by layer, as the brief writes them (slate navy ✅, the rest ✍ used as written)."""
    c = theme.colours()
    assert {k: c[k] for k in BRIEF_ROOM} == BRIEF_ROOM
    assert c["dim"] == "#04060acc"                                   # the room dims: content at 80 %


def test_the_painters_tokens_are_the_references_night_set():
    """The names every painter reads take the night set the reference lays over the mock; `bg` is the content."""
    c = theme.colours()
    assert {k: c[k] for k in REFERENCE_NIGHT} == REFERENCE_NIGHT
    assert c["bg"] == c["content"]


def test_nearer_is_lighter_never_darker_than_what_it_lies_on():
    """The brief's first rule: the frame is lighter than the content, the overlay lighter than the frame, the Goal bar
    lighter than the frame it lifts from; a cut is darker than its surface (rule 4)."""
    c = theme.colours()

    def lum(name):
        r, g, b, _ = theme.parse(c[name])
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    assert lum("content") < lum("frame") < lum("goal-bar") < lum("overlay") < lum("overlay-hover")
    assert lum("cut") < lum("frame") and lum("overlay-cut") < lum("overlay")
    assert lum("content") < lum("ground") < lum("frame")


def test_the_iris_and_the_gems_are_the_briefs():
    """The iris `#36c9cf → #4f9cf0 → #a98bff` (✅, purple kept); the gems as gem-kit draws them, by kind (✅)."""
    assert [colour for _pos, colour in theme.IRIS["night"]] == ["#36c9cf", "#4f9cf0", "#a98bff"]
    assert dict(theme.GEM) == GEM_KIT
    assert dict(theme.KIND_GEM) == {"shows": "sapphire", "reading": "emerald", "videos": "ruby"}


def test_the_percent_bands_are_the_status_colours():
    """% ≥ 97 learned green, 93–96 ink, < 93 amber (brief §3 ✅): the same colours as the statuses."""
    assert theme.STATUS["ok"] == "#7fcf9f" and theme.STATUS["warn"] == "#e7bf72"


def test_every_mix_is_worked_out_and_none_is_left_for_a_retired_part():
    """Every mix resolves to a hex; the old mock's mixes for parts the redesign drops are gone, the new parts' (the
    frame's edge, the groove and its lip, a cut's walls, the well) are there."""
    c = theme.colours()
    for name in theme.MIXES:
        assert re.fullmatch(r"#[0-9a-f]{6}([0-9a-f]{2})?", c[name]), name
    for retired in ("arrivals-fill", "settings-even", "join-on", "finished-bucket-lit", "tab-bar", "header-top"):
        assert retired not in theme.MIXES
    for new in ("frame-edge", "groove", "groove-lip", "cut-wall-top", "cut-wall-low", "well-lit", "row-picked"):
        assert new in theme.MIXES


def test_the_mixes_land_on_the_browsers_values():
    """Qt can't mix colours: each `color-mix(in oklab)` is worked out here, as a browser does (these answers are
    Edge's own, headless, 2026-10-14, for the same inputs; one step at most per channel, for rounding)."""
    browser = {"top20-line": "#32536f", "watched-chip-fill": "#132230", "watched-chip-border": "#375d7d",
               "frame-edge": "#020305", "cut-wall-low": "#19212f", "well-lit": "#101a1b"}
    c = theme.colours()
    for name, expected in browser.items():
        got = c[name]
        assert all(abs(int(got[i:i + 2], 16) - int(expected[i:i + 2], 16)) <= 1 for i in (1, 3, 5)), (name, got)


def test_a_mix_with_transparent_keeps_the_colour_at_its_share_as_alpha():
    """`color-mix(in oklab, X p%, transparent)` is X at p % alpha (premultiplied): the browser's rule."""
    assert theme.mix("#7fcf9f", 12, "transparent") == "#7fcf9f1f"
    assert theme.mix("#62b6f2", 70, "transparent") == "#62b6f2b3"


def test_two_shares_under_100_scale_the_alpha():
    """raised 70 % + accent 12 %: 82 % in all, so 82 % alpha (Generate's hover), as CSS Color 5 says."""
    assert theme.colours()["generate-hover"].endswith("d1")


def test_body_text_passes_the_contrast_floor_on_every_surface():
    """ink and ink-dim at least 4.5:1 on the content, a row, a raised control, the frame and an overlay (05 §5.5);
    ink-faint is decoration only. Under the hand (an overlay's hovered item) the text is ink."""
    c = theme.colours()
    for ink in ("ink", "ink-dim"):
        for ground in ("bg", "surface", "raised", "frame", "overlay"):
            assert theme.contrast(c[ink], c[ground]) >= 4.5, (ink, ground)
    assert theme.contrast(c["ink"], c["overlay-hover"]) >= 7


def test_grey_text_on_an_overlay_clears_the_floor_even_under_the_hand():
    """A menu or tray row's grey line says something (Sonic: "Readability is critical"): at least 4.5:1 on the overlay
    and on its item under the hand. The overlay's faint text (disabled items) is the reference's lighter grey, never
    under the page's own faint."""
    c = theme.colours()
    for ground in ("overlay", "overlay-hover"):
        assert theme.contrast(c["overlay-ink-dim"], c[ground]) >= 4.5, ground
    assert theme.contrast(c["overlay-ink-faint"], c["overlay"]) > theme.contrast(c["ink-faint"], c["overlay"])
    assert c["overlay-ink-faint"] == "#6d7b97"                     # list-r14m :1979


def test_a_picked_row_still_reads_and_shows_on_every_ground_it_lies_on():
    """LM11b G4: the pick's wash lies on a row and Up Next (`surface`), a row under the hand (`row-hover`) and an opened
    row's episodes (`open-row`): its text still clears the floor (Sonic: "Readability is critical"), the wash is seen
    and its accent ring stands out as a control's edge does (3:1)."""
    c = theme.colours()
    for ground in ("surface", "row-hover", "open-row"):
        under = c[ground] if ground in c else theme.ROW_COLOURS[ground]
        washed = theme.over(c["row-picked"], under)
        for ink in ("ink", "ink-dim"):
            assert theme.contrast(c[ink], washed) >= 4.5, (ink, ground)
        assert theme.contrast(washed, under) > 1.1, ground
        assert theme.contrast(c["accent"], washed) >= 3, ground


def test_a_hovered_row_takes_the_references_ground_as_written():
    assert theme.colours()["row-hover"] == "#0d121a"


def test_the_contrast_figures():
    """The figures on a row's ground (WCAG), pinned so the arithmetic stays the one recorded here."""
    c = theme.colours()
    got = tuple(round(theme.contrast(c[k], c["surface"]), 1) for k in ("ink", "ink-dim", "ink-faint", "accent"))
    assert got == (16.3, 5.6, 3.2, 8.7)


def test_status_colours_and_source_chips_never_take_the_accent():
    """learned / heads-up / problem mean one thing everywhere: the accent is none of them."""
    c = theme.colours()
    assert {k: c[k] for k in theme.STATUS} == dict(theme.STATUS)
    assert c["accent"] not in theme.STATUS.values()
    assert theme.STATUS["bad"] == "#c02040"


def test_tooltips_and_toasts_are_overlays():
    """Brief §4: tooltips and toasts are layer 2, slate navy and solid (no see-through panel, rule 2 / §9)."""
    assert theme.FIXED["tooltip"] == theme.FIXED["toast"] == theme.ROOM["overlay"]
    assert theme.parse(theme.FIXED["tooltip"])[3] == 1.0


def test_the_text_size_scales_every_size_but_the_fixed_ones():
    """S 1 · M 1.15 (the default) · L 1.3: every type size and every size but the fixed ones (the hero cover, the
    switch)."""
    assert theme.TEXT_SIZES == {"S": 1.0, "M": 1.15, "L": 1.3} and theme.DEFAULT_TEXT_SIZE == "M"
    assert theme.font("row-title", "S") == (13.5, 600)
    assert theme.font("row-title", "L") == (17.55, 600)
    assert theme.font("hero-title") == (24.15, 700)          # 21 × 1.15, the mock's 650 drawn as 700
    assert theme.size("row", "L") == 72.8 and theme.size("row", "S") == 56
    assert theme.size("hero-cover-w", "L") == 88 and theme.size("switch-w", "L") == 36


def test_the_motion_tokens_are_the_mocks():
    """The easing and the two speeds, and every named duration the window's spec lists (05 §5.5)."""
    assert theme.EASE == (0.2, 0.7, 0.3, 1.0) and theme.FAST == 120 and theme.SLOW == 260
    m = theme.MOTION
    assert (m["gap-slide"], m["ghost-glide"], m["tray-fade"], m["side-panel"], m["toast-rise"]) == (190, 160, 140,
                                                                                                    260, 260)
    assert 140 <= m["overlay-pop"] <= 160 and m["toast-shown"] == 6500 and m["toast-shown-anki"] == 12000
    assert m["row-flash"] == 1600


def test_title_bar_and_palette_are_plain_hex_in_the_frames_colour():
    """The Qt shell makes the title bar and the QPalette from plain hex: nothing here is a Qt object. The caption is the
    frame's colour, so the title bar and the header read as one frame."""
    for value in list(theme.TITLE_BAR["night"].values()) + list(theme.palette().values()):
        assert re.fullmatch(r"#[0-9a-f]{6}", value), value
    assert theme.TITLE_BAR["night"] == {"caption": "#0c1017", "border": "#161e2a", "text": "#e6ecf5"}
    assert theme.palette()["Window"] == "#04060a"


@pytest.mark.parametrize("retired", ["sapphire", "hb", "sky", "am", "nonsense", None])
def test_a_retired_or_unknown_theme_paints_the_night(retired):
    """An old settings.json naming Blue, Lighter blue or Sapphire (or a hand-edited name) paints the one theme — never
    fails the first paint."""
    assert theme.colours(retired) is theme.colours("night")
    assert theme.tokens(retired)["theme"] == "night"


def test_font_families_put_each_languages_own_family_after_segoe():
    assert theme.font_families("ja")[:2] == ("Segoe UI", "Yu Gothic UI")
    assert theme.font_families("zh", "s")[1] == "Microsoft YaHei UI"
    assert theme.font_families("zh", "t")[1] == "Microsoft JhengHei UI"


def test_a_path_is_drawn_in_segoe_first_whose_backslash_is_a_backslash():
    """Yu Gothic UI and Meiryo draw the backslash as a yen sign: a path takes Segoe UI first, then the language's own
    family (a Japanese or Chinese folder name keeps its shapes)."""
    assert theme.PATH_FAMILY[0] == "Segoe UI"
    for language, script in (("ja", None), ("zh", "s"), ("zh", "t")):
        families = theme.path_font_families(language, script)
        assert families[0] == "Segoe UI" and families[1:] == theme.font_families(language, script)[1:]
    assert theme.path_font_families("ja")[0] not in ("Yu Gothic UI", "Yu Gothic", "Meiryo")


def test_percentages_out_of_range_are_refused_and_over_100_scale_down():
    """CSS: a percentage outside 0–100 makes the mix invalid; two summing over 100 are scaled to 100 (opaque)."""
    with pytest.raises(ValueError):
        theme.mix("#62b6f2", 120, "#111419")
    with pytest.raises(ValueError):
        theme.mix("#62b6f2", -5, "#111419")
    assert theme.mix("#62b6f2", 60, "#111419", 60) == theme.mix("#62b6f2", 50, "#111419", 50)


def test_a_generated_cover_is_the_mocks_gradient_for_its_titles_hue():
    """A title with no cover gets the mock's painted one (W2.2): hsl(h 45% 30%) → hsl(h+40 40% 16%), h from the title.
    The same title always gives the same cover; two titles, two hues."""
    top, bottom = theme.generated_cover("星降る街の小さな工房")
    assert re.fullmatch(r"#[0-9a-f]{6}", top) and re.fullmatch(r"#[0-9a-f]{6}", bottom)
    assert theme.generated_cover("星降る街の小さな工房") == (top, bottom)
    assert theme.generated_cover("海辺の図书室") != (top, bottom)
    assert theme._hsl(0, 1.0, 0.5) == "#ff0000" and theme._hsl(120, 1.0, 0.25) == "#008000"
    assert theme.title_hue("") == 0 and 0 <= theme.title_hue("雷鸣之剑与见习魔女") < 360


# --- The Settings revamp, S1 (TheForge 3.0/tracks/window/DESIGN-LANGUAGE.md § 2.3) --------------------------------- #
# What a wrong answer would cost: a page built in S3 that drifts from the reference page Sonic ratified (r7, "all of
# it"); a member's colour that isn't the brand's, or Torii's colour reaching the window before Torii is out; a word on
# the card picture or in the fold too faint to read; a pitch accent a different colour in Settings than on the journey.

# The reference page's px at the text size M (§ 2.3's tables), each read back through `font()` / `size()`.
REVAMP_AT_M = {
    ("font", "settings-question"): 24, ("font", "settings-route-head"): 19, ("font", "settings-row-name"): 15,
    ("font", "settings-tile-name"): 16, ("font", "settings-tile-line"): 13.2, ("font", "settings-sample"): 20,
    ("font", "settings-sample-wide"): 22, ("font", "settings-figure"): 27, ("font", "settings-count"): 34,
    ("font", "settings-list-line"): 14.8, ("font", "settings-act"): 12, ("font", "settings-list-head"): 11.5,
    ("font", "settings-fold-count"): 13.8,
    ("size", "settings-list-w"): 240, ("size", "settings-column-max"): 960, ("size", "settings-row-min"): 58,
    ("size", "settings-fold-row-min"): 44, ("size", "settings-find-w"): 330, ("size", "settings-find-h"): 42,
    ("size", "settings-seg-h"): 38, ("size", "settings-tablet-h"): 36, ("size", "settings-route-stone"): 36,
    ("size", "settings-route-stone-walk"): 26, ("size", "settings-card-picture-w"): 324,
    ("size", "settings-list-line-h"): 31, ("size", "settings-help-ring"): 19, ("size", "settings-toggle-gem"): 28,
    ("font", "settings-figure-caption"): 13.4, ("font", "settings-state"): 13.2, ("font", "settings-row-body"): 15,
}


@pytest.mark.parametrize("kind,name", sorted(REVAMP_AT_M))
def test_the_revamps_type_and_sizes_are_the_reference_pages_at_medium_and_scale_with_the_text(kind, name):
    """At M each token is the reference page's own px (within a rounding step); at L it is 1.3 / 1.15 of that."""
    read = (lambda ts: theme.font(name, ts)[0]) if kind == "font" else (lambda ts: theme.size(name, ts))
    assert read("M") == pytest.approx(REVAMP_AT_M[(kind, name)], abs=0.6), name
    assert read("L") / read("M") == pytest.approx(1.3 / 1.15, rel=0.01)


def test_the_revamps_spacing_is_the_reference_pages_at_medium():
    """Spacing is stored at S like the sizes (the page multiplies by the text factor): × 1.15 = the page's px."""
    at_m = {"settings-column-gap": 34, "settings-slab-gap": 16, "settings-chapter-gap": 22, "settings-row-gap": 18,
            "settings-tile-gap": 12, "settings-fold-gap": 56}
    for name, px in at_m.items():
        assert theme.SPACING[name] * 1.15 == pytest.approx(px, abs=0.6), name
    assert tuple(round(v * 1.15) for v in theme.SPACING["settings-slab-pad"]) == (28, 34)
    assert tuple(round(v * 1.15) for v in theme.SPACING["settings-tile-pad"]) == (18, 20)


def test_the_colours_the_page_shares_with_the_window_are_the_design_tables():
    """§ 2.3 names today's tokens for the page's parts; if one drifts, the design table and the page disagree."""
    c = theme.colours()
    table = {"settings-nav": "#06090e", "settings-nav-lit": "#1a2a3a", "slab": "#0a0e15",
             "settings-slab-tint": "#101721", "cut": "#05070c", "cut-wall-low": "#19212f", "raised": "#101621",
             "settings-ink-chosen-line": "#bbc4d3", "settings-tablet": "#141b26", "settings-tablet-on": "#182534",
             "toggle-lit": "#182a46", "toggle-lip": "#323e54", "gem-sapphire": "#4b8ff0", "emerald": "#3cc48f",
             "accent": "#62b6f2", "warn": "#e7bf72", "ok": "#7fcf9f"}
    assert {k: c[k] for k in table} == table
    assert [hex_ for _, hex_ in theme.IRIS["night"]] == ["#36c9cf", "#4f9cf0", "#a98bff"]


def test_every_word_on_the_fold_and_the_card_picture_reads():
    """Words ≥ 4.5:1: the page's inks on the fold's darker ground, the big count on every slab, the card's ink and dim
    on the card. The fold is darker than the slab it hangs from (it is lower), never lighter."""
    c = theme.colours()
    for ground in theme.SETTINGS_GROUNDS + ("cut",):
        assert theme.contrast(c["settings-count"], c[ground]) >= 4.5, ground
    for ink in ("ink", "ink-dim", "settings-ink-chosen-line", "accent"):
        assert theme.contrast(c[ink], c["settings-fold"]) >= 4.5, ink
    assert _lightness(c["settings-fold"]) < _lightness(c["slab"])
    for ink in ("ink", "dim"):
        assert theme.contrast(theme.CARD[ink], theme.CARD["ground"]) >= 4.5, ink


def test_the_pitch_accents_are_the_journeys_and_each_reads_on_the_card():
    """One colour per accent across the app: the journey page's own variables. Each is ≥ 3:1 on the card (a word in
    one is drawn large; atamadaka is 4.0:1, so never as body text)."""
    page = open(os.path.join(ROOT, "templates", "journey", "page.html"), encoding="utf-8").read()
    for name, hex_ in theme.PITCH.items():
        assert re.search(rf"--{name}:\s*{hex_}\b", page, re.I), name
        assert theme.contrast(hex_, theme.CARD["ground"]) >= 3, name
        small = theme.PITCH_TEXT[name]                          # as body text: every word of a card's sentence
        assert theme.contrast(small, theme.CARD["ground"]) >= 4.5 and (small == hex_ or name == "atamadaka"), name


def test_the_members_gems_are_the_brands_and_torii_never_reaches_the_window():
    """Each member's light is its brand colour (hato's = its folder chip, tsubasa's = the iris's violet); its base is
    darker and its edge lighter, as the stones draw them. Torii has no gem, no colour and no name in the theme
    (Sonic, 2026-12-15: nothing that hints at it until it is out)."""
    assert set(theme.SUITE) == {"hato", "piyo", "ukai", "tsubasa", "surasura"}
    assert theme.SUITE["hato"][1] == theme.SOURCE_INK["hato"]
    assert theme.SUITE["tsubasa"][1] == theme.IRIS["night"][-1][1]
    assert theme.SUITE["piyo"][1] == "#54c072" and theme.SUITE["ukai"][1] == "#f5b73b"
    assert theme.SUITE["surasura"][1] == "#4fc3e8"
    for member, (base, light, edge) in theme.SUITE.items():
        assert _lightness(base) < _lightness(light) < _lightness(edge), member
        assert theme.contrast(light, theme.colours()["slab"]) >= 3, member


def _lightness(hex_):
    r, g, b, _a = theme.parse(hex_)
    return theme.to_oklab(r, g, b)[0]
