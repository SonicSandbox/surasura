"""The Settings page as data (W3.3 P1: `app/qt/settings_catalog.py`, its strings, `app/credits.py`).

What a wrong answer would cost: a setting no row shows is a setting 3.0 users can no longer change (the RUNBOOK's "every
setting placed"); a key two rows draw is two controls that fight; a `change()` that writes more than its own key, or a
whole per-language value from a stale copy, puts back what another window or program just saved (CLAUDE.md §6, D31); a
row shown in the wrong language or without its module is a switch that does nothing; and the credits are what the data
licences ask for wherever the data goes.

The catalog reads no library: the values here are settings as a user's file holds them (real deck names, real folders).
"""
import ast
import importlib.util
import os
import subprocess
import sys

import pytest

from app import plan_rules, settings_manager, settings_placement
from app.connect import settings_values
from app.qt import settings_catalog as catalog
from app.qt import settings_strings as S
from app.services.settings import FrozenDict, FrozenList, freeze
from app.settings_placement import OWNERS, PLACED

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EVERYTHING = frozenset(catalog.MODULES) | {"koe_revealed", "hato_found", "miner_found"}   # + row 13's tools
NOTHING = frozenset()


def _found(name):
    try:
        return importlib.util.find_spec(name) is not None
    except ImportError:
        return False


# rows that read a module's own data (its options, its defaults) are checked where the modules are: the local --all;
# GitHub's checkout has none of them (the page then never shows those rows: `found` leaves them out). Koe is shelved
# (3.0.18): no checkout holds it, and its rows read no module data (only the ctx: `modules.koe` + `koe_revealed`), so
# it is not waited for.
SHELVED = {"modules.koe"}
WITH_MODULES = pytest.mark.skipif(not all(_found(m) for m in catalog.MODULES if m not in SHELVED),
                                  reason="the optional modules aren't in this checkout (the local --all runs this)")


def _placed(key):
    """A key PLACED holds, or one under a placed block (`logic.selection.bands_ppm.rare`)."""
    path = key
    while path not in PLACED and "." in path:
        path = path.rsplit(".", 1)[0]
    return path in PLACED


def _places():
    """key -> where it shows: each row whose keys or door hold it, and NOT_SHOWN. A list setting's switches (Q31: one
    of its values each) are one place — a value two switches draw still counts twice."""
    places, values = {}, {}
    for row in catalog.ROWS:
        for key in row.keys + row.reaches:
            if catalog._member(row):
                held = values.setdefault(key, set())
                first, value = not held, row.options[0]
                if not first and value not in held:
                    held.add(value)
                    continue                         # another value of the same list: the same place
                held.add(value)
            places.setdefault(key, []).append(row.id)
    for key in catalog.NOT_SHOWN:
        places.setdefault(key, []).append("NOT_SHOWN")
    return places


def _switches_apart():
    """AD-8: a list setting's switches (Q31) count as one place only while they sit together — next to each other in
    `ROWS`, in one section; -> {key: [(row id, section)]} for each key whose switches don't."""
    by_key = {}
    for i, row in enumerate(catalog.ROWS):
        if catalog._member(row):
            by_key.setdefault(row.keys[0], []).append((i, row.id, row.section))
    return {key: [(row_id, section) for _i, row_id, section in found] for key, found in by_key.items()
            if len({section for _i, _r, section in found}) > 1
            or [i for i, _r, _s in found] != list(range(found[0][0], found[0][0] + len(found)))}


def test_one_list_settings_switches_sit_together_or_the_one_place_rule_fails(monkeypatch):
    """AD-8: the rule above counts a list's switches as one place; split across sections, or with another row between
    them, they are two places a person has to find — the check says so. (S8 drew Backfill's four switches as one row
    of chips, so no list has switches today: two are made here, from *Surasura adds*' own key.)"""
    assert _switches_apart() == {}
    rows = list(catalog.ROWS)
    i = next(n for n, row in enumerate(rows) if row.id == catalog.CARD_ADDS)
    one, two = (rows[i]._replace(id=f"backfill_{fill}", kind="toggle", keys=("junban_backfill_fills",),
                                 options=(fill,)) for fill in ("patterns", "pitch"))
    monkeypatch.setattr(catalog, "ROWS", tuple(rows[:i] + [one, two] + rows[i:]))
    assert _switches_apart() == {}                                                       # side by side: one place
    monkeypatch.setattr(catalog, "ROWS", tuple(rows[:i] + [one, rows[i], two] + rows[i + 1:]))   # a row between them
    assert "junban_backfill_fills" in _switches_apart()
    monkeypatch.setattr(catalog, "ROWS", tuple(rows[:i] + [one] + rows[i:] + [two._replace(section="tools")]))
    assert _switches_apart()["junban_backfill_fills"][-1] == ("backfill_pitch", "tools")


def _owner(key):
    return next((module for prefix, module in OWNERS if key.startswith(prefix)), None)


# --- every setting in exactly one place ------------------------------------------------------------------------------ #
def test_every_installed_placed_setting_is_in_exactly_one_row_or_not_shown():
    """Each setting 3.0 has is reachable from one place: one row's control or door, or NOT_SHOWN with its reason — never
    both, never two rows (A5 found three drawn twice in the mock)."""
    places = _places()
    installed = [key for key in PLACED if settings_placement._installed(key)]
    missing = sorted(key for key in installed if key not in places)
    assert not missing, f"no row shows these and NOT_SHOWN doesn't name them: {missing}"
    twice = {key: where for key, where in places.items() if len(where) > 1}
    assert not twice, f"settings in more than one place: {twice}"
    apart = _switches_apart()
    assert not apart, f"one list setting's switches not side by side in one section: {apart}"
    assert all(reason.strip() for reason in catalog.NOT_SHOWN.values()), "every NOT_SHOWN key says why"
    unfilled = _unfilled_slots()
    assert not unfilled, f"rows the page leaves an empty slot for that nothing fills: {unfilled}"


SLOT_KINDS = ("status", "custom", "action")      # the page's PLACEHOLDER_KINDS: an empty slot each


def _unfilled_slots():
    """The intent keeper's B2: a status / custom / action row is an empty slot on the page until its package
    fills it, and `reachable()` counts its keys either way — so each names its filler in `catalog.FILLED_BY`: a module
    whose source names the row (it asks `custom_row` / its tables for it), or "pending: <who>". -> {row id: why}."""
    found = {}
    for row in catalog.ROWS:
        if row.kind not in SLOT_KINDS:
            continue
        filler = catalog.FILLED_BY.get(row.id)
        if not filler:
            found[row.id] = "no filler named"
        elif filler.startswith("pending: "):
            if not filler[len("pending: "):].strip():
                found[row.id] = "pending with nobody named"
        else:
            path = os.path.join(ROOT, *filler.split(".")) + ".py"
            if filler.startswith("modules.") and not os.path.isdir(os.path.join(ROOT, *filler.split(".")[:2])):
                continue        # an optional module absent from this checkout (Iro-AA's): its row hides with it
            if not os.path.exists(path):
                found[row.id] = f"{filler} isn't there"
            else:
                with open(path, encoding="utf-8") as f:
                    if f'"{row.id}"' not in f.read():
                        found[row.id] = f"{filler} never names it"
    stray = set(catalog.FILLED_BY) - {row.id for row in catalog.ROWS if row.kind in SLOT_KINDS}
    found.update({row_id: "named as filled, but it is no slot row" for row_id in stray})
    return found


def test_an_empty_slot_row_with_no_filler_fails_the_placement_proof(monkeypatch):
    """The proof can fail: the placing rules' filler taken out, or pointed at a module that never names the row."""
    assert "placing_rules" not in _unfilled_slots()
    monkeypatch.delitem(catalog.FILLED_BY, "placing_rules")
    assert _unfilled_slots() == {"placing_rules": "no filler named"}
    monkeypatch.setitem(catalog.FILLED_BY, "placing_rules", "app.qt.settings_connect")
    assert _unfilled_slots() == {"placing_rules": "app.qt.settings_connect never names it"}
    monkeypatch.setitem(catalog.FILLED_BY, "placing_rules", "pending: ")
    assert _unfilled_slots() == {"placing_rules": "pending with nobody named"}
    with open(os.path.join(ROOT, "app", "qt", "settings_page.py"), encoding="utf-8") as f:      # Qt-free: its text
        kinds = next(node.value for node in ast.parse(f.read()).body if isinstance(node, ast.Assign)
                     and getattr(node.targets[0], "id", None) == "PLACEHOLDER_KINDS")
    assert ast.literal_eval(kinds) == SLOT_KINDS, "the proof walks the kinds the page leaves a slot for"


def test_every_row_key_and_every_not_shown_key_is_a_placed_setting():
    """A row writing a key PLACED doesn't hold would write a setting nothing reads — or one the signatures don't know."""
    stray = sorted(key for key in _places() if not _placed(key))
    assert not stray, f"keys the catalog names that PLACED doesn't: {stray}"


def test_without_the_optional_modules_every_core_setting_still_has_its_place_and_no_module_row_shows(monkeypatch):
    """A checkout without modules/ (the `_installed` rule): the core settings are all placed, and no row of a module's
    setting shows — Junban and Backfill leave the page and the nav."""
    real_find = settings_placement.importlib.util.find_spec
    monkeypatch.setattr(settings_placement.importlib.util, "find_spec",
                        lambda name, *a: None if name.startswith("modules.") else real_find(name, *a))
    installed = [key for key in PLACED if settings_placement._installed(key)]
    assert "enable_junban" not in installed and "logic.automation" in installed
    places = _places()
    assert all(len(places.get(key, ())) == 1 for key in installed)
    for language in ("ja", "zh"):
        settings = {"target_language": language, "enable_koe": True, "connect_enabled": True}
        shown = [row for row in catalog.ROWS if catalog.visible(row, settings, language, NOTHING)]
        module_keys = sorted(key for row in shown for key in row.keys + row.reaches if _owner(key))
        assert not module_keys, module_keys
        ids = [section.id for section in catalog.sections(settings, language, NOTHING)]
        assert "junban" not in ids and "backfill" not in ids and "know" in ids and "setup" not in ids   # (S3: the route)


def test_the_catalogs_modules_are_the_ones_the_placement_rule_knows():
    assert set(catalog.MODULES) == {module for _prefix, module in OWNERS} - {"modules.reels"}


# --- doors ------------------------------------------------------------------------------------------------------------ #
def test_every_door_opens_a_registered_window_or_one_still_to_come():
    """A door row's opener is in `windows.OPENERS` or listed as pending with the row that brings it (S8: `pending()` is
    empty at release). A landed one may linger in the table — the rows land on their own clocks — but never a door
    nobody brings."""
    pytest.importorskip("PyQt6")
    from app.qt import windows
    registered = {opener.name for opener in windows.OPENERS}
    waiting = catalog.pending(registered)
    assert "nobody" not in waiting.values(), f"doors no opener holds and nothing brings: {waiting}"
    assert {"frequency-lists", "sentence-dictionary"} <= registered and not set(waiting) & registered
    # Speech's door (koe) has no row since the Settings before the cut-over retired (J-RETIRE; D15: speaking left the
    # journey; the shelved Koe module's own window)
    doors = catalog.doors() | {"koe"}
    assert set(catalog.PENDING_OPENERS) <= doors


def test_settings_held_by_a_window_are_reached_through_its_door_row():
    """Decks, fields, the deck pickers, Speech's tunables and Backfill's note types live in their windows (🧭 call 3): each
    is listed once, on the door row that opens that window — never in NOT_SHOWN too."""
    reached = {key: row.id for row in catalog.ROWS for key in row.reaches}
    assert reached["anki_sync_decks"] == reached["anki_sync_fields"] == "anki_decks"
    # a9.1: Junban's and Backfill's windows have one door each, on their *Which cards* row
    assert reached["junban_word_fields"] == reached["junban_deck"] == "junban_scope"
    assert reached["junban_backfill_deck"] == reached["junban_backfill_fields"] == "junban_backfill_cards"
    assert reached["junban_backfill_note_languages"] == "junban_backfill_cards"
    for opener in ("junban", "backfill"):
        assert [row.id for row in catalog.ROWS if opener in row.door] == [
            "junban_scope" if opener == "junban" else "junban_backfill_cards"]
    for key in ("koe_voice", "koe_model", "koe_style", "koe_temperature", "koe_daily_cap"):   # Speech's (D15): no row
        assert key not in reached and key in catalog.NOT_SHOWN, key
    for row in catalog.ROWS:
        if row.reaches:
            # (a program row reaches its program, which its own picker writes: Sonic 2026-11-05)
            assert row.door or row.id in catalog.PROGRAM_ROWS,                 f"{row.id} reaches a window's settings without a door to it"


# --- change(): only the row's own keys ------------------------------------------------------------------------------- #
def _other(row, settings, language):
    """A new value for `row` that differs from what it shows."""
    shown = catalog.value(row, settings, language)
    if row.kind == "slider":
        return "rare" if settings_manager.DEFAULT_SETTINGS["logic"]["selection"]["band"] != "rare" else "core"
    if row.kind == "range":
        low, high = shown.values()
        return (low + 2, high + 3)
    if row.id == catalog.CARD_ADDS:                     # S8: its value is the chips pressed
        return [key for key in catalog.card_chips(language) if key not in shown]
    if row.kind == "tablets" and len(row.keys) > 1:
        return [key for key in row.keys if not shown[key]]
    if row.kind == "tablets":
        return [v for v in row.options if v not in shown] or row.options[:1]
    if row.kind == "list":
        return list(shown) + [r"D:\Anime\ひとり・で・ぽっぷ！"]
    if row.id == "placing_rules":
        return ("hato", "top")
    if row.kind == "levels":        # *Sentences from*: other lines than shown (anime ▼, or ▲ when it is already ▼)
        lines_key, tick_key = row.keys
        lines = {"anime": "more"} if catalog.source_lines(shown[lines_key]) == {"anime": "less"} else {"anime": "less"}
        return {lines_key: lines, tick_key: shown[tick_key] is True}
    if row.kind == "custom" and len(row.keys) > 1:      # a row of its own controls (the AI voice's): its switch flipped
        return dict(shown, **{row.keys[0]: not shown[row.keys[0]]})
    if row.kind in ("choice", "cards", "select"):
        return next(v for v, _l, _line in catalog.options(row, settings, language) if v != shown)
    if row.kind == "toggle" or isinstance(shown, bool):
        return not shown
    if row.kind == "number" or isinstance(shown, int):
        low, high = row.bounds or (0, None)
        return shown - 1 if high is not None and shown >= high else shown + 1
    if row.kind == "text" or isinstance(shown, str) and not row.options and row.id != "anki_sync_delay_min":
        return (shown or "") + "日本語"
    choices = [v for v, _l, _line in catalog.options(row, settings, language)]
    return next(v for v in choices if v != shown)


@WITH_MODULES
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_each_rows_change_writes_its_own_keys_and_nothing_else(language):
    """Every row with a setting, each kind: a new value writes only that row's key(s) — the dotted `logic.` path, never
    the whole block — and the value it gives back reads as the new value."""
    settings = settings_manager.load_settings()
    settings["target_language"] = language
    for row in catalog.ROWS:
        if not row.keys:
            assert catalog.change(row, settings, language, "x") == ({}, None)
            continue
        new = _other(row, settings, language)
        changes, update = catalog.change(row, settings, language, new)
        assert changes, f"{row.id}: a new value wrote nothing"
        # *Count as known in Anki*'s one rider here: Kantan-B3's marker, beside a pick (the sync's switch rides only
        # with Connect on, `_wanted`)
        riders = {catalog.CHOSEN} if row.id == "known_from_anki" else set()
        riders |= {"junban_off_list"} if row.id in catalog.ASIDE_TICKS else set()     # Kyou-MO: the switch's pin
        riders |= {catalog.SWAP_CHOSEN} if row.id == "swap_in_place" else set()      # FS-2: *Swap gives*' marker
        # S10: Swap on Ignore's flag (or Ignore on Swap's) swaps the two — never one flag for both
        riders |= {"loop_swap_flag", "loop_ignore_flag"} if row.id in catalog.FLAG_KEYS_OF else set()
        riders |= {row.id + "_at"} if row.id in catalog.UKAI_SYNCED else set()      # UKAI-SYNC-2WAY: the change's time
        riders |= {"junban_frequency_field"} if row.id == "junban_write_frequency" else set()
        #                                                       (C13: on names the layout's Frequency when none is named)
        if row.id == "sentence_length" and plan_rules.SENTENCE_TABLE >= 1:      # E-LENGTH: with the table on, the
            riders |= {settings_manager.SENTENCE_LENGTH_CHOSEN}               # pair and the learner's mark
        assert set(changes) <= set(row.keys) | riders, f"{row.id} wrote {sorted(changes)}"
        assert (update is not None) == (row.keys[0] in catalog.PER_LANGUAGE), row.id
        for key in changes:
            assert not key.startswith("logic.") or key.count(".") >= 1 and key != "logic"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_sentences_from_writes_only_its_lines_and_its_tick(language):
    """*Sentences from* (SOURCE-PREF), the one `levels` row: new lines write only its own dotted keys, the ones that
    changed — the lines as the score reads them (a kind or a level it doesn't know dropped), the tick as a bool. Not `@WITH_MODULES`: GitHub runs
    it (train 126 found the row missing from the all-rows test above, which only a run with the modules reaches)."""
    row = catalog.ROW["sentence_sources"]
    settings = settings_manager.load_settings()
    settings["target_language"] = language
    new = _other(row, settings, language)
    assert new[catalog.SOURCE_LINES_KEY] != catalog.control_value(row, settings, language)[catalog.SOURCE_LINES_KEY]
    changes, update = catalog.change(row, settings, language, new)
    # the tick as held: not written again (S19), only the new lines
    assert changes == {"logic.sentence_sources": new[catalog.SOURCE_LINES_KEY]}
    assert update is None                                   # one value for both languages, not per language
    changes, _ = catalog.change(row, settings, language,
                                {catalog.SOURCE_LINES_KEY: {"movie": "more", "番組": "more", "anime": "loud"},
                                 catalog.SOURCE_SPOKEN_KEY: True})
    assert changes == {"logic.sentence_sources": {"movie": "more"}, "logic.sentence_sources_spoken": True}


@WITH_MODULES
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_value_set_to_what_is_already_there_writes_nothing(language):
    """Picking the value shown, retyping the same number, re-picking the same tablets: nothing to write (S19)."""
    settings = freeze(settings_manager.load_settings())
    for row in catalog.ROWS:
        if not row.keys:
            continue
        shown = catalog.value(row, settings, language)
        if row.kind == "slider":
            shown = {"logic.selection.auto": shown["logic.selection.auto"]}
        elif row.kind == "range":
            shown = tuple(shown.values())
        elif row.kind == "tablets" and len(row.keys) > 1 and row.id != catalog.CARD_ADDS:
            shown = [key for key, on in shown.items() if on]
        elif row.id == "placing_rules":
            shown = dict(shown or {})
        assert catalog.change(row, settings, language, shown) == ({}, None), row.id


def test_a_row_of_its_own_controls_with_several_keys_writes_only_its_keys_that_moved():
    # why: the AI voice's row (its switch, its voice, its days) took a whole {key: value} as the switch's one value —
    # `{"enable_irodori": {...}}` — so a change of the shown value wrote a dict into the switch (AUDIO-FILL d's reds)
    row = catalog.ROW["ai_audio"]
    settings = {"target_language": "ja", "enable_irodori": True, "irodori_card_voice": "man", "card_sound_days": 3}
    shown = catalog.value(row, settings, "ja")
    assert shown == {"enable_irodori": True, "irodori_card_voice": "man", "card_sound_days": 3}
    assert catalog.change(row, settings, "ja", shown) == ({}, None)
    assert catalog.change(row, settings, "ja", dict(shown, card_sound_days=7, ui_theme="dark")) == (
        {"card_sound_days": 7}, None)
    with pytest.raises(ValueError):
        catalog.change(row, settings, "ja", True)


def test_toggles_choices_numbers_and_text_write_their_value():
    settings = {"target_language": "ja", "logic": {"names_kanji": True}}
    assert catalog.change(catalog.ROW["names_kanji"], settings, "ja", False) == ({"logic.names_kanji": False}, None)
    assert catalog.change(catalog.ROW["zh_script"], settings, "zh", "t") == ({"zh_script": "t"}, None)
    assert catalog.change(catalog.ROW["connect_every_word"], settings, "ja", True)[0] == {"connect_every_word": True}
    assert catalog.change(catalog.ROW["study_order"], settings, "ja", "priority")[0] == {"study_order": "priority"}
    assert catalog.change(catalog.ROW["connect_open_anki"], settings, "ja", True)[0] == {"connect_open_anki": True}
    # the look and *Sentences per word*: the journey v3 rows (J-CUT) write the keys the old rows wrote
    assert catalog.change(catalog.ROW["journey_theme"], settings, "ja", "Modern Light")[0] == {"theme": "Modern Light"}
    assert catalog.change(catalog.ROW["sentences_per_word"], settings, "ja", 5)[0] == {"logic.context.max_contexts": 5}
    assert catalog.change(catalog.ROW["sentences_per_word"], settings, "ja", 0)[0] == {"logic.context.max_contexts": 0}
    # a number past its bounds is held to them (2.4's spinbox: a coverage of at most 100 %)
    assert catalog.change(catalog.ROW["target_coverage"], settings, "ja", "95")[0] == \
        {"sentence_target_by_language": {"ja": 95}}                     # WL-4 + COVERAGE-SENT: the language's own
    # typed text is kept without the spaces around it (Junban's own windows strip it too)
    assert catalog.change(catalog.ROW["junban_tag"], settings, "ja", "  immersion ")[0] == \
        {"junban_tag": "immersion"}
    assert catalog.change(catalog.ROW["new_cards_a_day"], settings, "ja", 20)[0] == {"words_per_day": 20}
    with pytest.raises(ValueError):
        catalog.change(catalog.ROW["zh_script"], settings, "zh", "simplified")       # the mock's word, not a value


# why: proves level 0's rule (one end written); with the sentence table on, a Length change writes the pair and
# `sentence_length_chosen` (E-LENGTH, tests/test_e_length.py) — E-RETIRE removes the old one
@pytest.mark.usefixtures("level_0")
def test_the_sentence_length_range_writes_only_the_end_that_moved():
    settings = {"logic": {"context": {"min_chars": 10, "preferred_max_chars": 50}}}
    row = catalog.ROW["sentence_length"]
    assert catalog.change(row, settings, "ja", (12, 50)) == ({"logic.context.min_chars": 12}, None)
    assert catalog.change(row, settings, "ja", (10, 60)) == ({"logic.context.preferred_max_chars": 60}, None)


def test_tablets_write_a_list_in_the_settings_order_or_only_the_bool_keys_that_flipped():
    settings = {"known_from_anki": ["suspended"], "junban_backfill_fills": ["patterns"]}
    # known_from_anki: every state picked must hold ("and"), saved in the setting's own order; none picked is off
    # (+ Kantan-B3's marker: a pick, never read as an old default)
    assert catalog.change(catalog.ROW["known_from_anki"], settings, "ja", {"flag:3", "suspended"})[0] == \
        {"known_from_anki": ["suspended", "flag:3"], "known_from_anki_chosen": True}
    assert catalog.change(catalog.ROW["known_from_anki"], settings, "ja", [])[0] == \
        {"known_from_anki": [], "known_from_anki_chosen": True}
    # S8: *Surasura adds* — the chips pressed write the fills in Backfill's order and the marks' switch, only what moved
    adds = catalog.ROW[catalog.CARD_ADDS]
    settings = dict(settings, junban_tag_markers=False)          # (the marks' default is on: set off here)
    assert catalog.change(adds, settings, "ja", ["sentence", "patterns"])[0] == \
        {"junban_backfill_fills": ["patterns", "sentence"]}
    assert catalog.change(adds, settings, "ja", [])[0] == {"junban_backfill_fills": []}
    assert catalog.change(adds, settings, "ja", ["patterns"]) == ({}, None)                        # already there
    assert catalog.change(adds, settings, "ja", ["patterns", "marks"])[0] == {"junban_tag_markers": True}
    # a value the file holds that no chip names (hand-edited) is kept, never dropped
    assert catalog.change(adds, {"junban_backfill_fills": ["patterns", "glossary"], "junban_tag_markers": False}, "ja",
                          ["patterns", "sentence"])[0] == {"junban_backfill_fills": ["patterns", "sentence", "glossary"]}
    # a fill this language shows no chip for (Readings in a Chinese library) is kept as the file holds it
    assert catalog.change(adds, {"junban_backfill_fills": ["furigana", "patterns"], "junban_tag_markers": False}, "zh",
                          ["sentence"])[0] == \
        {"junban_backfill_fills": ["sentence", "furigana"]}
    assert catalog.value(adds, {"junban_backfill_fills": ["sentence"], "junban_tag_markers": True}, "ja") == \
        ["sentence", "marks"]
    assert catalog.value(adds, {"junban_backfill_fills": "patterns", "junban_tag_markers": False}, "ja") == []
    # IK-4: ✦ ⚖ 📖 are glyph tablets again, written in the marks' order
    assert catalog.change(catalog.ROW["junban_only_markers"], {}, "ja", ["reading", "star"])[0] == \
        {"junban_only_markers": ["star", "reading"]}
    # several bool keys: a switch each, only its own key written
    flag = catalog.ROW["junban_later_flag"]
    assert catalog.change(flag, {}, "ja", True) == ({"junban_later_flag": True}, None)
    # (Kyou-MO: the flag that made an unset switch read *Set aside*, unticked, pins it — never flips it to *Leave*)
    assert catalog.change(flag, {"junban_later_flag": True}, "ja", False)[0] == {"junban_later_flag": False,
                                                                                  "junban_off_list": "aside"}


@WITH_MODULES
def test_your_own_cards_first_is_one_switch_and_their_tag_is_not_shown_but_still_kept():
    """Q29: *Your own cards first* was a tag field and *Order all cards by the list* a toggle — the tag read as the
    "first". S12 (Sonic 2026-12-16): one switch, on, writing `junban_order_all` the other way round (On → False,
    first; Off → True, in your list's order). FRICTION-SETTINGS (2026-12-18): *Their tag* under it is not shown (found
    by itself after the first card Connect makes); its key stays a setting, and a link to it lands on the switch."""
    row = catalog.ROW["junban_order_all"]
    assert (row.kind, row.keys, row.section) == ("toggle", ("junban_order_all",), "ahead")
    assert "junban_own_tag" not in catalog.ROW and "junban_own_tag" in catalog.NOT_SHOWN
    assert catalog.locate("junban_own_tag") == ("ahead", "junban_order_all")
    assert catalog.change(row, {}, "ja", False) == ({"junban_order_all": True}, None)
    assert catalog.change(row, {"junban_order_all": True}, "ja", True) == ({"junban_order_all": False}, None)
    assert catalog.change(row, {"junban_order_all": False}, "ja", True) == ({}, None)
    assert catalog.change(row, {}, "zh", True) == ({}, None)          # (unset reads first: the switch on already)
    for order_all in (False, True):
        shown = _shown({"connect_enabled": True, "junban_order_all": order_all}, "ja")
        assert "junban_order_all" in shown and "junban_own_tag" not in shown, order_all


def test_phrases_is_a_switch_for_japanese_and_i_plus_one_first_is_no_switch_any_more():
    """Q31: *Idioms and set phrases* is a plain switch, its own key, hidden for Chinese (Junban's reorder doesn't use
    it there). Kyou-MO: the unlocking word always comes first — *i+1 first* has no row, and *At the back* (your own
    cards only now) no longer hides the phrases."""
    assert "junban_ready_first" not in catalog.ROW and "junban_ready_first" not in S.ROWS
    for row_id in ("junban_phrases",):
        row = catalog.ROW[row_id]
        assert (row.kind, row.keys, row.group) == ("toggle", (row_id,), None)
        assert catalog.change(row, {row_id: False}, "ja", True) == ({row_id: True}, None)
        assert catalog.change(row, {row_id: True}, "ja", False) == ({row_id: False}, None)
        for unlisted in ("list_first", "journey", "back"):
            assert row_id in _shown({"junban_unlisted": unlisted}, "ja"), (row_id, unlisted)
        assert row_id not in _shown({}, "zh")
        assert row_id not in _shown({"enable_junban": False}, "ja")
        # IK-3: Junban's own rule — a marker filter moves only the chosen words, so neither switch is asked then
        assert row_id not in _shown({"junban_only_markers": ["star"]}, "ja")
        assert row_id not in _shown({"junban_only_markers": ["Reading"]}, "ja")      # hand-edited, read as Junban does
        assert row_id in _shown({"junban_only_markers": ["sparkle"]}, "ja")         # no mark Junban knows: no filter
    assert "junban_first" not in catalog.ROW and "junban_first" not in S.ROWS


@WITH_MODULES
def test_your_own_cards_not_on_the_list_are_one_switch_with_set_asides_two_ticks_under_it():
    """Kyou-MO (F24): *Cards too rare for your list go* and the three ticks are one row — *Leave them · At the back ·
    Set aside* — shown as Junban reads the file (3.0.17's keys while it is unset); the flag and suspend ticks show only
    under *Set aside*, and the tag tick is gone (set aside always tags)."""
    row = catalog.ROW["junban_off_list"]
    assert (row.kind, row.keys, row.options, row.group) == ("choice", ("junban_off_list",), ("leave", "back", "aside"),
                                                            "not_on_list")
    assert not {"junban_unlisted", "junban_later_tag"} & set(catalog.ROW)
    assert catalog.value(row, {}, "ja") == "leave"
    assert catalog.value(row, {"junban_unlisted": "back"}, "ja") == "back"
    assert catalog.value(row, {"junban_later_suspend": True}, "ja") == "aside"
    assert catalog.value(row, {"junban_off_list": "leave", "junban_later_suspend": True}, "ja") == "leave"
    for tick in ("junban_later_flag", "junban_later_suspend"):
        assert catalog.ROW[tick].sub is True
        assert tick not in _shown({}, "ja")
        assert tick in _shown({"junban_off_list": "aside"}, "ja")
        assert tick in _shown({"junban_later_flag": True}, "ja"), "an old file's set aside shows its ticks"
        assert tick not in _shown({"junban_off_list": "back", "junban_later_flag": True}, "ja")
    assert catalog.change(row, {}, "ja", "aside") == ({"junban_off_list": "aside"}, None)
    # Unset, the switch is read from the old ticks: unticking the flag that made it *Set aside* pins it, so it stays
    # set aside (never flips to *Leave*); the value shown picked again writes nothing (S19)
    old = {"junban_later_flag": True}
    assert catalog.change(row, old, "ja", "aside") == ({}, None)
    flag = catalog.ROW["junban_later_flag"]
    assert catalog.change(flag, old, "ja", False) == ({"junban_later_flag": False, "junban_off_list": "aside"}, None)
    assert catalog.change(flag, dict(old, junban_off_list="aside"), "ja", False) == ({"junban_later_flag": False},
                                                                                     None)


@WITH_MODULES
def test_the_first_switches_ask_junbans_own_rule_and_hide_when_it_cant_be_asked(monkeypatch):
    """IK-3: the page asks `reposition.first_applies` — the one rule the run decides by — never a copy of it; a Junban
    that can't be imported (an optional module, half there) hides both rows, never breaks the page."""
    from modules.junban import reposition
    asked = []
    monkeypatch.setattr(reposition, "first_applies", lambda settings, language: asked.append(language) or False)
    assert "junban_phrases" not in _shown({}, "ja") and asked
    monkeypatch.setitem(sys.modules, "modules.junban.reposition", None)          # an import that fails
    assert "junban_phrases" not in _shown({}, "ja")
    assert "junban_scope" in _shown({}, "ja")                                    # the rest of Junban's rows stay


@WITH_MODULES
def test_only_words_marked_reads_the_file_as_junbans_filter_does():
    """IK-5: one reader — `anki_match.normalize_markers`, the one Junban filters by — so a hand-edited "Star" shows ✦
    lit (Junban moves only starred words), a mark this version doesn't know shows nothing, a lone string is one mark."""
    row = catalog.ROW["junban_only_markers"]
    assert catalog.value(row, {"junban_only_markers": ["Reading", "star", "sparkle"]}, "ja") == ["star", "reading"]
    assert catalog.value(row, {"junban_only_markers": "lopsided"}, "ja") == ["lopsided"]
    assert catalog.value(row, {"junban_only_markers": 3}, "ja") == []
    assert catalog.value(row, {}, "ja") == []


def test_no_multi_pick_reads_as_a_pick_one():
    """Q31 (IK-1): no multi-pick looks like a pick-one — a tablets row is one list value's picks, each lit one ticked
    and never veined (the control's rule, proven where the page draws them); several bool keys are a switch each; a
    list's switches each name one of its values."""
    tablets = [row for row in catalog.ROWS if row.kind == "tablets"]
    # S8: *Surasura adds* is the one tablets row over two keys (the fills' list and the marks' switch): its chips are
    # the card's parts, the language's own (`card_chips`), so it has no fixed options
    assert all(len(row.keys) == 1 and row.options for row in tablets if row.id != catalog.CARD_ADDS), \
        [row.id for row in tablets]
    assert {row.id for row in tablets} == {"known_from_anki", "junban_only_markers", catalog.CARD_ADDS}
    assert catalog.ROW[catalog.CARD_ADDS].keys == ("junban_backfill_fills", "junban_tag_markers")
    assert [row.id for row in catalog.ROWS if catalog._member(row)] == []     # (Backfill's four switches: chips now)


def test_a_hand_picked_level_turns_automatic_off_in_the_same_change():
    """S2: with Automatic on, a band picked by hand writes the band and Automatic off together; Automatic alone writes
    only itself."""
    row = catalog.ROW["level"]
    auto_on = {"logic": {"selection": {"band": "occasional", "auto": True}}}
    assert catalog.change(row, auto_on, "ja", "rare")[0] == {"logic.selection.band": "rare",
                                                             "logic.selection.auto": False}
    assert catalog.change(row, auto_on, "ja", "occasional")[0] == {"logic.selection.auto": False}
    manual = {"logic": {"selection": {"band": "rare", "auto": False}}}
    assert catalog.change(row, manual, "ja", "rare") == ({}, None)
    assert catalog.change(row, manual, "ja", {"logic.selection.auto": True})[0] == {"logic.selection.auto": True}
    with pytest.raises(ValueError):
        catalog.change(row, manual, "ja", "Very Rare")                                   # a label, not a band


def test_placing_rules_wait_removes_a_source_without_a_default_and_writes_a_defaults_wait():
    """D30: a line set to Wait leaves the dict, another source's rule stays — but the rules merge per key (SRC W1
    fix), so hato's and the folders' Wait is written (left out, after-show would come back), and what is written is
    the merged dict: a file's {} reads as the defaults, so hato's Wait there moves it."""
    row = catalog.ROW["placing_rules"]
    channel = "youtube:UCgx8nPpXp9c0Kv4bUk1D3ng"
    settings = {"placing_rules": {"hato": "top", channel: "soon"}}
    assert catalog.change(row, settings, "ja", ("hato", "wait"))[0] == \
        {"placing_rules": {"hato": "wait", "source": "after-show", channel: "soon"}}
    assert catalog.change(row, settings, "ja", (channel, "wait"))[0] == \
        {"placing_rules": {"hato": "top", "source": "after-show"}}
    assert catalog.change(row, settings, "ja", ("hato", "after-show"))[0] == \
        {"placing_rules": {"hato": "after-show", "source": "after-show", channel: "soon"}}
    for empty in ({"placing_rules": {}}, {}):                                   # {} and no key: the defaults
        assert catalog.change(row, empty, "ja", ("hato", "after-show")) == ({}, None), "nothing moved"
        assert catalog.change(row, empty, "ja", ("hato", "wait"))[0] == \
            {"placing_rules": {"hato": "wait", "source": "after-show"}}
        assert catalog.change(row, empty, "ja", ("source", "wait"))[0] == \
            {"placing_rules": {"hato": "after-show", "source": "wait"}}
    waiting = {"placing_rules": {"hato": "wait", "source": "after-show"}}
    assert catalog.change(row, waiting, "ja", ("hato", "wait")) == ({}, None)
    # the whole dict handed in is merged too: one naming only a default's own place moved nothing
    assert catalog.change(row, {}, "ja", {"hato": "after-show"}) == ({}, None)
    assert catalog.change(row, {}, "ja", {"hato": "top"})[0] == {"placing_rules": {"hato": "top", "source": "after-show"}}
    assert catalog.value(row, {"placing_rules": {"hato": "top"}}, "ja") == {"hato": "top", "source": "after-show"}
    with pytest.raises(ValueError):
        catalog.change(row, settings, "ja", ("hato", "graduated"))


def test_placing_rules_a_hand_edited_value_never_blocks_a_pick_and_another_lines_target_stays_as_written():
    """A target no place names on one line (hand-edited; `rules.py` skips it) doesn't refuse a pick on another line,
    and stays; a `placing_rules` that isn't a dict reads as the defaults, the pick laid over them; a source that is no
    text is refused."""
    row = catalog.ROW["placing_rules"]
    edited = {"placing_rules": {"youtube:UCgx8nPpXp9c0Kv4bUk1D3ng": "graduated"}}
    assert catalog.change(row, edited, "ja", ("hato", "finished"))[0] == \
        {"placing_rules": {"hato": "finished", "source": "after-show", "youtube:UCgx8nPpXp9c0Kv4bUk1D3ng": "graduated"}}
    assert catalog.change(row, {"placing_rules": ["hato", "top"]}, "ja", ("hato", "top"))[0] == \
        {"placing_rules": {"hato": "top", "source": "after-show"}}
    for source in ("", "  ", None, 3):
        with pytest.raises(ValueError):
            catalog.change(row, {}, "ja", (source, "top"))


def test_a_per_language_cap_keeps_the_other_language_and_merges_onto_the_file_at_write_time():
    """`connect_backlog_cap`: a plain number is every language's; changing Japanese's makes it {"ja", "zh"} keeping
    Chinese's effective cap. The update re-applies only Japanese's entry onto the file's value when written, so a
    Chinese cap another window saved meanwhile is kept (S1, D31)."""
    row = catalog.ROW["connect_backlog_cap"]
    changes, update = catalog.change(row, {"connect_backlog_cap": 300}, "ja", 200)
    assert changes == {"connect_backlog_cap": {"ja": 200, "zh": 300}}
    on_file = {"connect_backlog_cap": {"ja": 300, "zh": 120}, "target_language": "ja"}
    update(on_file)
    assert on_file == {"connect_backlog_cap": {"ja": 200, "zh": 120}, "target_language": "ja"}
    legacy = {"connect_backlog_cap": 250}
    update(legacy)
    assert legacy == {"connect_backlog_cap": {"ja": 200, "zh": 250}}
    nothing = {}
    update(nothing)
    assert nothing == {"connect_backlog_cap": {"ja": 200, "zh": 300}}          # the default, for the other language
    # a dict: Chinese's own entry changes, Japanese's stays; Japanese's value shown as itself
    changes, _ = catalog.change(row, {"connect_backlog_cap": {"ja": 200, "zh": 300}}, "zh", 80)
    assert changes == {"connect_backlog_cap": {"ja": 200, "zh": 80}}
    assert catalog.value(row, {"connect_backlog_cap": {"ja": 200}}, "zh") == 300


def test_per_language_video_folders_keep_the_other_language():
    row = catalog.ROW["connect_video_folders"]
    ja_folder, zh_folder = r"D:\Anime\ひとり・で・ぽっぷ！", r"D:\剧集\云笺传"
    changes, update = catalog.change(row, {"connect_video_folders": [r"D:\Downloads"]}, "ja", [ja_folder])
    assert changes == {"connect_video_folders": {"ja": [ja_folder], "zh": [r"D:\Downloads"]}}
    on_file = {"connect_video_folders": {"ja": [], "zh": [zh_folder]}}
    update(on_file)
    assert on_file == {"connect_video_folders": {"ja": [ja_folder], "zh": [zh_folder]}}
    assert catalog.value(row, {"connect_video_folders": {"zh": [zh_folder]}}, "zh") == [zh_folder]


def test_blank_folder_lines_are_never_written_and_a_list_only_blank_lines_longer_writes_nothing():
    """A folder line left empty (or spaces) is no folder: it is dropped before the compare, so the list shown with one
    blank line more is the same list and nothing is written (S19)."""
    row = catalog.ROW["connect_video_folders"]
    ja_folder = r"D:\Anime\ひとり・で・ぽっぷ！"
    changes, _update = catalog.change(row, {}, "ja", [ja_folder, "", "   "])
    assert changes["connect_video_folders"]["ja"] == [ja_folder]
    held = {"connect_video_folders": {"ja": [ja_folder], "zh": []}}
    assert catalog.change(row, held, "ja", [ja_folder, " "]) == ({}, None)


def test_a_change_never_writes_a_key_outside_its_own_row():
    """A mapping handed in (the level's {auto}, several switches' {key: bool}) that carries a key the row doesn't
    draw: only the row's own keys are written — a stray key would put back what another window saved (D31)."""
    level = catalog.ROW["level"]
    manual = {"logic": {"selection": {"band": "rare", "auto": False}}, "words_per_day": 12}
    assert catalog.change(level, manual, "ja", {"logic.selection.auto": True, "words_per_day": 40})[0] == \
        {"logic.selection.auto": True}
    known = catalog.ROW["known_from_anki"]
    # its one rider: Kantan-B3's marker, written beside a pick (never a key of the mapping handed in)
    assert set(catalog.change(known, {}, "ja", ["marked"])[0]) == {"known_from_anki", "known_from_anki_chosen"}


def test_values_read_dotted_paths_per_language_entries_and_defaults_from_a_frozen_copy():
    """What the page reads is the settings service's frozen copy: read-only dicts and lists (FROZEN-READS)."""
    settings = freeze({"logic": {"selection": {"band": "rare"}}, "anki_sync_decks": {"ja": ["日本語::Mining"]},
                       "connect_backlog_cap": {"zh": 80}})
    assert type(settings) is FrozenDict and type(settings["anki_sync_decks"]["ja"]) is FrozenList
    assert catalog.value(catalog.ROW["level"], settings, "ja") == {"logic.selection.band": "rare",
                                                                    "logic.selection.auto": False}
    assert catalog.value(catalog.ROW["anki_decks"], settings, "ja") == ["日本語::Mining"]
    assert catalog.value(catalog.ROW["anki_decks"], settings, "zh") == []
    assert settings_manager.automation(settings) is True             # D29's default: on (C7: the row went, the key read)
    assert catalog.value(catalog.ROW["connect_backlog_cap"], settings, "zh") == 80
    assert catalog.value(catalog.ROW["known_road"], settings, "ja") == "anki"
    assert catalog.value(catalog.ROW["known_road"], settings, "zh") == "import"


def test_the_sync_delay_is_not_shown_and_a_held_value_stays_the_files():
    """S9 showed 順's "5 minutes after" (5) as itself beside Settings' three. FRICTION-SETTINGS (C14, 2026-12-18): not
    shown — a minute is right for everyone; the held value stays the file's (`anki_sync_rule.delay_s` reads it), and a
    link to it lands on Ahead, where it sat."""
    assert "anki_sync_delay_min" not in catalog.ROW and "anki_sync_delay_min" in catalog.NOT_SHOWN
    assert catalog.locate("anki_sync_delay_min") == ("ahead", None)
    for gone in ("anki_connect_url", "connect_card_pace", "connect_anki_miner_profile", "logic.automation"):
        assert gone in catalog.NOT_SHOWN and catalog.locate(gone) is not None, gone


# --- visible() -------------------------------------------------------------------------------------------------------- #
def _shown(settings, language, ctx=EVERYTHING):
    return {row.id for row in catalog.ROWS if catalog.visible(row, settings, language, ctx)}


def test_updates_is_one_app_choice_over_the_check_and_update_automatically_both_ways():
    """S11 (BUILD-PLAN § 5.2 call 13): *Updates* — Off · Tell me · One click — is one choice over *Check for updates*
    and *Update automatically* (on by default: One click). Each choice reads back from the two keys and writes only the
    key that moves; Off writes the check alone (no request at all: `update_check_on`), so *Update automatically* is
    kept for the day it is back on. Reset never touches either (each sends a request or installs by itself)."""
    row = catalog.ROW["updates"]
    assert (row.section, row.kind, row.keys) == ("app", "choice", ("update_check_enabled", "auto_update_enabled"))
    assert settings_manager.DEFAULT_SETTINGS["update_check_enabled"] is True
    assert settings_manager.DEFAULT_SETTINGS["auto_update_enabled"] is True
    read = {(): "auto", (True, True): "auto", (True, False): "tell", (False, True): "off", (False, False): "off"}
    for pair, choice in read.items():
        settings = dict(zip(row.keys, pair))
        assert catalog.control_value(row, settings, "ja") == choice, pair
        assert catalog.control_value(row, freeze(settings), "zh") == choice, pair      # the service's frozen copy
    assert catalog.change(row, {}, "ja", "off") == ({"update_check_enabled": False}, None)
    assert catalog.change(row, {}, "ja", "tell") == ({"auto_update_enabled": False}, None)
    assert catalog.change(row, {}, "ja", "auto") == ({}, None)                        # already so: nothing written
    assert catalog.change(row, {"update_check_enabled": False, "auto_update_enabled": False}, "ja", "auto") == \
        ({"update_check_enabled": True, "auto_update_enabled": True}, None)
    assert catalog.change(row, {"update_check_enabled": False}, "ja", "tell") == \
        ({"update_check_enabled": True, "auto_update_enabled": False}, None)
    with pytest.raises(ValueError):
        catalog.change(row, {}, "ja", "sometimes")
    assert [label for _v, label, _l in catalog.options(row, {}, "ja")] == ["Off", "Tell me", "One click"]
    assert not catalog.resets(row) and catalog.is_default(row, {}, "ja")
    assert catalog.reset_changes([row], {"update_check_enabled": False}, "ja") == {}
    for old in ("update_check_enabled", "auto_update_enabled"):     # an old target lands on the one choice
        assert catalog.locate(old) == ("app", "updates")
    for language in ("ja", "zh"):
        assert "updates" in _shown({"update_check_enabled": False}, language)


def test_update_check_on_reads_only_a_saved_false_as_off():
    """`settings_manager.update_check_on`: missing, None or a frozen copy read as on (the default); only False is off."""
    on = settings_manager.update_check_on
    assert on({}) and on(None) and on(freeze({"update_check_enabled": True}))
    assert not on({"update_check_enabled": False}) and not on(freeze({"update_check_enabled": False}))


def test_japanese_rows_hide_for_chinese_and_the_script_shows_only_for_chinese():
    japanese_only = {"paren_readings", "names_katakana", "names_recurring", "names_kanji", "names_work_terms",
                     "phrases_and_titles", "pronoun_bases", "phrase_rows", "exclude_single"}
    chinese_only = {"zh_script", "names_zh_terms"}
    assert japanese_only <= _shown({}, "ja") and not chinese_only & _shown({}, "ja")
    assert not japanese_only & _shown({}, "zh") and chinese_only <= _shown({}, "zh")
    assert "ignore_names" in _shown({}, "ja") and "ignore_names" in _shown({}, "zh"), "both since NAMES-ZH-1"
    assert "how_parsing_works" in _shown({}, "zh")
    # every Japanese-only setting PLACED names ("analysis:ja") hides for Chinese, and the reverse
    for row in catalog.ROWS:
        places = {PLACED.get(key) for key in row.keys}
        if places == {"analysis:ja"}:
            assert row.id not in _shown({}, "zh"), row.id
        if places == {"analysis:zh"}:
            assert row.id not in _shown({}, "ja"), row.id


@WITH_MODULES
def test_module_rows_hide_without_their_module():
    def check(row_ids):
        without = {row for row in _shown({"enable_koe": True}, "ja", frozenset({"koe_revealed"}))}
        for row_id in row_ids:
            assert row_id not in without, row_id
            assert row_id in _shown({"enable_koe": True}, "ja"), row_id
    check(("enable_junban", "junban_scope", "put_back", "card_adds", "enable_youtube_transcripts",
           "youtube_hear_auto"))


@WITH_MODULES
def test_hearing_a_machine_captioned_video_is_one_switch_in_youtubes_tools_panel_on_by_default():
    """YT3: *Hear auto-captions* is the downloader's own switch — its row sits in Tools › YouTube beside the
    downloader's switch (never a chapter of its own), a toggle over the one key, on by default (Sonic 12-13), shown in
    either language (both have machine captions); what it needs (the risk tick, the large model) is said behind its ?."""
    from app.qt import settings_tools
    row = catalog.ROW["youtube_hear_auto"]
    assert (row.section, row.kind, row.keys, row.adv) == ("tools", "toggle", ("youtube_hear_auto",), False)
    assert settings_tools.TOOL_OF["youtube_hear_auto"] == "youtube"
    assert catalog.defaults()["youtube_hear_auto"] is True
    for language in ("ja", "zh"):
        assert "youtube_hear_auto" in _shown({}, language), language
    label, help_, tip, _words = S.ROWS["youtube_hear_auto"]
    assert label and help_ and "risk" in tip and "model" in tip


@WITH_MODULES
def test_playing_a_youtube_line_is_one_switch_beside_the_hearing_on_by_default():
    """LINE-SOUND: Tools › YouTube, either language, on (the risk tick is the yes); what it downloads, its 5 GB and the
    tick it needs are behind its ?."""
    from app.qt import settings_tools
    row = catalog.ROW["youtube_line_sound"]
    assert (row.section, row.kind, row.keys, row.adv) == ("tools", "toggle", ("youtube_line_sound",), False)
    assert settings_tools.TOOL_OF["youtube_line_sound"] == "youtube" and catalog.defaults()["youtube_line_sound"] is True
    for language in ("ja", "zh"):
        assert "youtube_line_sound" in _shown({}, language), language
    label, help_, tip, _words = S.ROWS["youtube_line_sound"]
    assert label and help_ and "risk tick" in tip and "5\u00a0GB" in tip and "downloads" in tip
    assert "Ukai" in tip and "only on this computer" in tip                 # LINE-SOUND 2: what it keeps of Netflix


def test_the_youtube_preview_is_retired_no_row_door_words_or_default_left():
    """PREVIEW-RETIRE (3.0.28): the YouTube preview went whole — its switch's row, its *Preview a video…* door,
    their words, its place in Tools › YouTube and its default (a default would put the key back into every
    settings.json a window saves). What a wrong answer would cost: a switch that opens nothing, a search that finds a
    dead row, or the old key written back forever. A settings.json that still holds it is ignored
    (test_settings_signatures)."""
    from app.qt import settings_tools
    key = "enable_youtube_preview"
    assert key not in catalog.ROW and key not in S.ROWS and key not in settings_tools.TOOL_OF
    assert "youtube-preview" not in catalog.doors() and "youtube-preview" not in catalog.PENDING_OPENERS
    assert "youtube-preview" not in S.DOORS
    assert key not in catalog.defaults() and key not in settings_manager._optional_module_defaults()
    assert key not in PLACED
    assert key not in catalog.find("preview a video", {}, "ja", EVERYTHING)


def test_speech_shows_only_once_revealed_in_settings_json():
    """The reveal gate (`koe.is_revealed`: the key present in the file): its module alone shows nothing."""
    # Speech left the journey (D15) and the Settings before the cut-over retired (J-RETIRE): not even revealed
    assert not {"enable_koe", "koe_door"} & _shown({}, "ja", frozenset(catalog.MODULES))
    assert not {"enable_koe", "koe_door"} & _shown({"enable_koe": False}, "ja", EVERYTHING)


@WITH_MODULES
def test_junban_rows_follow_its_switch_but_put_anki_back_stays_and_backfill_leaves_with_it():
    """N3: the way back from what Surasura did to Anki stays shown with Junban off; Backfill hides with it (2.4)."""
    off = _shown({"enable_junban": False}, "ja")
    assert {"enable_junban", "put_back"} <= off
    assert not {"junban_scope", "junban_order", "junban_door", "junban_chunk_size"} & off
    # S2: Backfill's rows are Card look's; with Junban off only the fold's Connect rows could show there
    on = {row.id for row in catalog.rows("card")} & _shown({"enable_junban": True}, "ja")
    assert {"card_adds", "junban_backfill_replace"} <= on
    # S8: the card leaves with them (the chapter's stone lands on 順's switch); without the module it shows alone
    assert not {row.id for row in catalog.rows("card")} & off
    assert {row.id for row in catalog.rows("card")} & _shown({}, "ja", frozenset()) == {"card_picture"}


def test_connects_rows_show_only_with_its_switch_on():
    connect_rows = {"connect_every_word", "mine_line", "connect_send_grammar", "connect_open_anki",
                    "connect_backlog_cap", "connect_trust_timing", "junban_order_all"}
    assert not connect_rows & _shown({}, "ja")
    assert connect_rows <= _shown({"connect_enabled": True}, "ja")
    # the switch itself and (Kotoba-WS2) *Count as known in Anki* show either way — the latter on the Anki road
    # (FRICTION-SETTINGS: its picks are read only in the decks chosen there)
    decks = {"anki_sync_decks": {"ja": ["日本語::Mining"]}}
    assert {"connect_enabled", "known_from_anki"} <= _shown(decks, "ja")
    # FRICTION-SETTINGS: rows a learner could only get wrong, or that run by themselves — never shown, either way
    gone = {"junban_own_tag", "connect_anki_miner_profile", "anki_sync_delay_min", "automation", "anki_connect_url",
            "connect_card_pace"}
    assert not gone & (_shown({"connect_enabled": True}, "ja") | _shown({}, "ja"))


def test_the_coverage_number_shows_only_on_the_coverage_road():
    assert "target_coverage" not in _shown({"strategy": "freq"}, "ja")
    assert "target_coverage" in _shown({"strategy": "coverage"}, "ja")


def test_the_known_words_road_starts_on_anki_with_decks_and_the_page_can_turn_it():
    decks = {"anki_sync_decks": {"ja": ["日本語::Mining"], "zh": []}}
    # S5: *Start from a list* (known_import) is a head start beside Anki (r7): on either road
    anki_rows, import_rows = {"anki_decks", "anki_sync_auto", "anki_auto_generate"}, {"known_import"}
    assert anki_rows <= _shown(decks, "ja") and import_rows <= _shown(decks, "ja")
    assert import_rows <= _shown(decks, "zh") and not anki_rows & _shown(decks, "zh")
    turned = _shown(decks, "ja", EVERYTHING | {"road:import"})
    assert import_rows <= turned and not anki_rows & turned
    assert "road:import" not in str(catalog.change(catalog.ROW["known_road"], decks, "ja", "import"))
    assert catalog.change(catalog.ROW["known_road"], decks, "ja", "import") == ({}, None)        # page state


def test_rows_waiting_for_their_owner_and_the_anki_label_without_decks_stay_hidden():
    assert "keep_watched" in _shown({}, "ja")               # its owner landed (W-1: `settings_store`)
    assert "anki_backlog_on_generate" not in _shown({}, "ja")
    assert "anki_backlog_on_generate" in _shown({"anki_sync_decks": {"zh": ["中文::挖矿"]}}, "ja")


# --- W3.2 L3: the covers' switch in Connections -------------------------------------------------------------------- #
def test_download_covers_is_a_connections_toggle_writing_only_its_key_and_remove_is_an_action_under_it():
    """The window's spec 01 §1.3 C1: *Download covers* (its own key, nothing else) with *Remove downloaded covers*
    under it — shown in both languages, the switch off or on (old covers can be removed). In Content since Fine-tune
    (Mado-EZA, EZ-4 §2.4: the covers read with the library)."""
    row, remove = catalog.ROW["covers_download"], catalog.ROW["remove_downloaded_covers"]
    assert (row.section, row.kind, row.keys) == ("library", "toggle", ("covers_download",))
    # S11 (BUILD-PLAN § 1.1): *Remove downloaded covers* in Library's fold, the switch in sight
    assert (remove.section, remove.kind, remove.keys, remove.adv) == ("library", "action", (), True)
    assert not row.adv
    for language in ("ja", "zh"):
        for on in (False, True):
            assert {"covers_download", "remove_downloaded_covers"} <= _shown({"covers_download": on}, language)
    assert catalog.change(row, {"covers_download": False}, "ja", True) == ({"covers_download": True}, None)
    assert catalog.FILLED_BY["remove_downloaded_covers"] == "app.qt.settings_live"
    assert "covers_download" not in catalog.NOT_SHOWN and "covers_download" not in catalog.FILLED_BY
    # what is sent (3.0.1; EZ-12's shorter line: the airing check asks AniList by the same name) — and nothing else
    assert row.help == ("Sends AniList a show's name or id, YouTube a video's id; gets bilibili.com pictures from "
                        "Bilibili's server. Nothing else.")


def test_anki_miner_card_credits_zero_in_sonics_words_on_two_lines():
    """Sonic's words for Zero, whole (2026-10-30): the line breaks before *He's*, so the card never wraps mid-sentence,
    and Settings search still finds the card by either line. A no-break space keeps ":)" with *love* (an RC capture
    wrapped it onto a line of its own); search folds it to a plain space, so "love :)" typed still finds the card."""
    row = catalog.ROW["anki_miner"]
    assert row.help == ("Makes your cards from your own videos. Free, made by Zero.\n"
                        "He's awesome. Please give him some love :)")
    assert "anki_miner" in catalog.find("made by zero", {}, "ja", EVERYTHING)
    assert "anki_miner" in catalog.find("give him some love", {}, "ja", EVERYTHING)
    assert "anki_miner" in catalog.find("some love :)", {}, "ja", EVERYTHING)


# --- find()------------------------------------------------------------------------------------------------------------ #
def test_find_matches_labels_help_search_words_and_choice_labels():
    assert "ignore_names" in catalog.find("ignore names", {}, "ja", EVERYTHING)
    assert "paren_readings" in catalog.find("ruby", {}, "ja", EVERYTHING)                 # its help line
    assert "word_search_enabled" in catalog.find("Nadeshiko", {}, "ja", EVERYTHING)
    assert "zh_script" in catalog.find("traditional", {}, "zh", EVERYTHING)                # a choice's label
    assert "zh_script" not in catalog.find("traditional", {}, "ja", EVERYTHING)            # not shown for Japanese
    assert "theme" not in catalog.find("sapphire", {}, "ja", EVERYTHING)                    # no theme picker


def test_zh_s_the_nadeshiko_lookup_rows_show_for_japanese_only():
    """Zh-S (2026-11-09): the ⌕ lookup is Nadeshiko's, Japanese sentences only: a Chinese report has none (the
    template's `wordSearchEnabled`), so Chinese Settings offer neither its switch nor its category."""
    assert "word_search_enabled" in catalog.find("Nadeshiko", {}, "ja", EVERYTHING)
    assert "word_search_category" in catalog.find("lookup examples", {}, "ja", EVERYTHING)
    assert "word_search_enabled" not in catalog.find("Nadeshiko", {}, "zh", EVERYTHING)
    assert "word_search_category" not in catalog.find("lookup examples", {}, "zh", EVERYTHING)


@WITH_MODULES
def test_find_reads_japanese_and_full_width_letters():
    assert "card_adds" in catalog.find("パターン", {}, "ja", EVERYTHING)
    assert "card_adds" in catalog.find("例文", {}, "ja", EVERYTHING)
    assert "phrase_rows" in catalog.find("腑に落ちる", {}, "ja", EVERYTHING)
    assert catalog.find("ＩＧＮＯＲＥ　ＮＡＭＥＳ", {}, "ja", EVERYTHING) == catalog.find("ignore names", {}, "ja",
                                                                                     EVERYTHING)


def test_an_empty_search_is_every_visible_row_and_a_miss_is_none():
    everything = catalog.find("", {}, "ja", EVERYTHING)
    assert everything == [row.id for row in catalog.ROWS if catalog.visible(row, {}, "ja", EVERYTHING)]
    assert catalog.find("   ", {}, "ja", EVERYTHING) == everything
    assert catalog.find("ｚｚｚ no such setting", {}, "ja", EVERYTHING) == []


def test_reveal_targets_and_written_keys_find_their_rows():
    assert catalog.locate("know") == ("know", None)
    assert catalog.locate("known") == ("know", None)                    # S2: a section id from before the chapters
    assert catalog.locate("mine_line") == ("ahead", "mine_line")
    assert catalog.locate("soon_line") == ("library", "soon_line")
    assert catalog.locate("logic.names_kanji") == ("words", "names_kanji")
    assert catalog.locate("koe_voice") is None and "koe_voice" in catalog.NOT_SHOWN    # Speech's: no row (D15)
    assert catalog.locate("app_theme") is None
    assert catalog.rows_for(["logic.selection.auto"]) == ["level"]


# --- the strings ------------------------------------------------------------------------------------------------------ #
def test_every_row_section_choice_and_door_has_its_words():
    """Tooltips on every button and toggle (D17); a help line is one line; the readout never says "% known" (S4)."""
    for row in catalog.ROWS:
        if row.id in catalog.PICTURES:      # S2: a chapter's picture, hidden until its chapter file draws it
            continue
        assert row.id in S.ROWS and row.tip, row.id
        assert "\n" not in row.label, row.id
        # Anki Miner's card alone: Sonic's two lines for Zero, broken before "He's" (2026-10-30)
        assert "\n" not in row.help or row.id == "anki_miner", row.id
        if row.options and row.kind != "slider":
            labels = S.OPTIONS[row.id]
            assert all(v in labels for v in row.options), row.id
        if row.group:
            assert row.group in S.GROUPS
    for name in catalog.doors():
        assert name in S.DOORS and all(S.DOORS[name]), name
    for section in catalog.SECTIONS:
        assert section.name == S.SECTIONS[section.id]
    words = [w for entry in S.ROWS.values() for w in entry]
    assert not any("% known" in w for w in words)
    assert all(len(catalog.options(catalog.ROW["level"], {}, "ja")) == 7 for _ in (0,))


def test_the_catalog_its_strings_and_the_credits_bring_in_no_qt_tk_or_pandas():
    """The page decides nothing: what a value means is Qt-free code a headless test or tool can import."""
    modules = ["app.qt.settings_catalog", "app.qt.settings_strings", "app.credits", "app.connect.settings_values"]
    probe = (f"import sys, json; [__import__(m) for m in {modules!r}]; "
             "print(json.dumps([m for m in ('tkinter', '_tkinter', 'PyQt6', 'pandas') if m in sys.modules]))")
    proc = subprocess.run([sys.executable, "-c", probe], cwd=ROOT, env=dict(os.environ, PYTHONPATH=ROOT),
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stderr[-2000:]
    assert proc.stdout.strip().splitlines()[-1] == "[]"


def test_the_tk_panel_still_has_the_moved_values():
    """The pure move: Connect's Tk panel reads the same functions from their Tk-free home."""
    from app.connect import settings_panel
    for name in ("cap_value", "cap_of", "folders_value", "sync_choices", "sync_label", "known_value", "WORDS", "SYNC",
                 "KNOWN", "LANGUAGES"):
        assert getattr(settings_panel, name) is getattr(settings_values, name), name


# --- the credits -------------------------------------------------------------------------------------------------- #
# 2.4's DATA_CREDITS as app/main.py held it before W3.3 moved it (`git show e8d4ca72^:app/main.py`, 2026-10-15). Kept here,
# not read from git: GitHub's checkout is shallow, so the history read skipped there and a credits line went red only
# in a train's join run (TESTKIT-1219, 2026-12-19; the pin checked against that commit's text byte for byte).
CREDITS_AT_2_4 = """Data credits — what Surasura ships or is built from

Dictionaries
• JMdict and JMnedict (JMdict created {jmdict}) — the Electronic Dictionary Research and Development Group (EDRDG), CC BY-SA 4.0: the set phrases, which compounds are phrases or titles, the お / ご words of their own, the words the tokenizer cuts at their grammar (くだらない, いつも), kanji spellings, the one-kanji words the list can offer, and person names (via anki_miner's name lists). Those tables are shared under the same licence.
• UniDic, as unidic-lite — the UniDic Consortium, BSD licence; read by MeCab (BSD) through fugashi (MIT): how Japanese is split into words.
• jieba — MIT licence: how Chinese is split into words.
• OpenCC 1.4.2 — Carbo Kuo and contributors, Apache License 2.0: Simplified and Traditional Chinese, Traditional in Taiwan's standard characters.
• CC-CEDICT — MDBG, CC BY-SA 4.0: which of jieba's phrases are words, the numbers and doubled forms Chinese counts as their word, the Traditional spellings read as their Simplified pair, the surnames a name jieba guesses starts with, and the Chinese measure words. Those tables (app/cedict_data.py, and those phrases of app/zh_script_data.py) are shared under the same licence.
• Universal Dependencies Chinese treebanks (GSDSimp, HK, CFL) — CC BY-SA 4.0: which Chinese counts are a number and a measure word (一个 is 一 + 个).

Frequency lists (ranks only)
• JPDB 2024 and Jiten: which compounds, affixed words, set phrases, adverbs cut at their particles and one-kanji words are words, and which words live only inside a phrase.
• TMW Netflix, Anime & J-drama, Novels and VN lists: the 文 reading-word badge.

Text, counted into statistics only (never a sentence)
• RealPersonaChat — Yamashita et al. (2023), CC BY-SA 4.0.
• Aozora Bunko — public-domain works, via aozorabunko-clean (CC BY 4.0).
• Japanese and Chinese Wikipedia — Wikipedia contributors, CC BY-SA 4.0.
• Leipzig Corpora Collection — Universität Leipzig, CC BY 4.0: Japanese news and web text, Chinese news.
• Tatoeba — CC BY 2.0 FR. KdConv — Zhou et al. (2020), Apache License 2.0. Chinese Wikinews — CC BY 4.0.

The shared パターン data is shared under CC BY-SA 4.0."""


# Lines added to the credits since 2.4, each with the data it credits (a new shipped table must be credited).
ADDED_SINCE_2_4 = (
    "• KANJIDIC2 (EDRDG), with JMdict and CC-CEDICT — CC BY-SA 4.0: the journey's English meanings and each kanji's meanings and readings (app/gloss_ja_data.py, app/gloss_zh_data.py, app/kanji_data.py). Those tables are shared under the same licence.\n",
    "• OpenJLPT 0.3.0 — its contributors (from Jonathan Waller's JLPT lists, CC BY, and JMdict / KANJIDIC2), CC BY-SA 4.0: the JLPT levels of words and grammar points on the Stats page, and with JMdict the loanwords Your words offers (app/jlpt_data.py). That table is shared under the same licence. There is no official JLPT list: the levels are the community's.\n",
    # Piyo's reviews (PIYO-FLUENT s3): the FSRS-7 port and the practice loop it follows
    "Piyo's reviews\n• ts-fsrs — Open Spaced Repetition, MIT licence (its FSRS-7, from fsrs-rs): how Piyo schedules a mistake's next review (app/fsrs7.py, licenses/ts-fsrs-MIT.txt).\n• Fluent — m98, MIT licence: the ideas of Piyo's practice loop, setup and hooks.\n\n",
    "readings (鍛冶 かじ), ",        # READING-RULE: app/reading_data.py, in JMdict's line
)


def test_the_credits_are_2_4s_text_byte_for_byte_and_the_tk_window_still_reads_them():
    from app import credits, dictionary_data
    import app.main as main_module
    now = credits.DATA_CREDITS
    for line in ADDED_SINCE_2_4:
        assert line in now
        now = now.replace(line, "", 1)
    assert now == CREDITS_AT_2_4
    assert credits.data_credits() == credits.DATA_CREDITS.replace("{jmdict}", dictionary_data.JMDICT_CREATED or "unknown")
    assert main_module.DATA_CREDITS is credits.DATA_CREDITS
    assert main_module.data_credits is credits.data_credits


def test_readmes_data_credits_are_all_named_in_the_app():
    """S11: an in-place update ships no README, so the in-app credits must name every source the project credits —
    since 2026-11-09 on its own page, docs/CREDITS.md, which README links."""
    from app import credits
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        assert "(docs/CREDITS.md)" in f.read()
    with open(os.path.join(ROOT, "docs", "CREDITS.md"), encoding="utf-8") as f:
        page = f.read()
    sources = credits.readme_sources(page)
    assert {"JMdict", "JMnedict", "CC-CEDICT", "Tatoeba"} <= set(sources)
    assert credits.missing_from_credits(page) == []
    made_up = "## 🙏 Data Credits\n\n- [Kanjidic2](https://www.edrdg.org/) — CC BY-SA 4.0\n\n## 📜License\n"
    assert credits.missing_from_credits(made_up) == ["Kanjidic2"]
    assert credits.missing_from_credits("no credits here") == []


def test_the_credits_card_ends_with_the_users_own_content_and_readme_has_its_section():
    """Sonic, 2026-11-02: the user's content is theirs to answer for. The Data credits card (Settings › App) ends with
    one line pointing at README's *Your content*, which the installer's agreement page says in full."""
    from app import credits
    assert credits.all_credits().endswith("\n\n" + credits.CONTENT_NOTE)
    note = credits.CONTENT_NOTE.splitlines()
    assert note[0] == "Your content" and len([line for line in note if line.strip()]) == 2
    assert "you are responsible for the content you use" in note[-1] and "own or have the right to use" in note[-1]
    with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as f:
        assert "\n## 📂 Your content\n" in f.read()


def test_the_licence_line_is_the_licence_files_first_and_copyright_lines(monkeypatch, tmp_path):
    from app import credits, path_utils
    # The repo's LICENSE is the GPL's own text since 3.0: Settings names the licence as Surasura applies it (version 3
    # or later) with Surasura's copyright line — never the Free Software Foundation's copyright on the licence's words.
    monkeypatch.setattr(credits, "_LICENCE", [])
    assert credits.LICENCE_LINE == ("GNU General Public License, version 3 or later (GPL-3.0-or-later) · "
                                    "Copyright (C) 2026 SonicSandbox")
    assert "Free Software Foundation" not in credits.LICENCE_LINE
    # frozen: the program's folder, where README sits; none there -> no line at all, never a guess
    monkeypatch.setattr(credits, "_LICENCE", [])
    monkeypatch.setattr(path_utils, "is_frozen", lambda: True)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "Surasura.exe"))
    assert credits.licence_line() == ""
    # the GPL without the exception beside it: the name alone (its own copyright line is the FSF's, never shown)
    with open(os.path.join(ROOT, "LICENSE"), encoding="utf-8") as f:
        (tmp_path / "LICENSE").write_text(f.read(), encoding="utf-8")
    monkeypatch.setattr(credits, "_LICENCE", [])
    assert credits.licence_line() == "GNU General Public License, version 3 or later (GPL-3.0-or-later)"
    # an older licence (2.5.x and before: MIT) reads as it always did: its first line and its copyright line
    (tmp_path / "LICENSE").write_text("MIT License\n\nCopyright (c) 2026 SonicSandbox\n\nPermission is hereby…\n",
                                      encoding="utf-8")
    monkeypatch.setattr(credits, "_LICENCE", [])
    assert credits.licence_line() == "MIT License · Copyright (c) 2026 SonicSandbox"


# --- row 13 (laptop fixes): the rows of a tool not here yet hide; a saved value is never touched --------------------- #
LOOKED = EVERYTHING | {"looked"}
NO_MINER = LOOKED - {"miner_found"}


def test_placeholders_for_tools_not_built_yet_never_show_and_download_covers_stays():
    """Row 13: jimaku (*coming with hato*), AniList (*coming later*) and More from Houseki (*coming later*) are words
    with nothing behind them — hidden, whatever is found. Download covers (which does reach AniList) and hato's own
    row stay. The rows stay in the catalog (strings, logos), so nothing they name is lost."""
    for ctx in (LOOKED, frozenset()):
        shown = _shown({}, "ja", ctx)
        assert not {"jimaku", "anilist", "more_from_houseki"} & shown
        assert {"hato", "covers_download", "anki_miner"} <= shown
    assert {"jimaku", "anilist", "more_from_houseki"} <= set(catalog.ROW)


def test_make_cards_for_me_waits_for_anki_miner_as_one_line_that_says_so():
    """Row 13: Anki Miner found → *Make cards for me* (Connect's switch), no needs line. Not found and Connect off →
    the switch hides and one line says it needs Anki Miner (the wizard's ORDER_OFF) — only once the look answered, so
    a learner with Anki Miner never sees it flash. Not found but Connect already on → the switch stays: it is the
    learner's way off, and the saved `connect_enabled` is never flipped by hiding."""
    found = _shown({}, "ja", LOOKED)
    assert "connect_enabled" in found and "connect_needs_miner" not in found
    missing = _shown({}, "ja", NO_MINER)
    assert "connect_enabled" not in missing and "connect_needs_miner" in missing
    before_look = _shown({}, "ja", EVERYTHING - {"miner_found"})
    assert "connect_enabled" not in before_look and "connect_needs_miner" not in before_look
    on = _shown({"connect_enabled": True}, "ja", NO_MINER)
    assert "connect_enabled" in on and "connect_needs_miner" not in on
    assert {"connect_every_word", "mine_line"} <= on                       # Connect's own rows follow its switch
    row = catalog.ROW["connect_needs_miner"]
    assert row.section == "ahead" and row.keys == () and row.label == "Cards made for you"
    assert row.help == S.CARDS_WHY and row.tip                       # what you get: behind its ? (Kantan-S2)
    assert catalog.help_line(row, {}, "ja") == S.NEEDS_MINER             # what it needs: its line, in sight
    assert "connect_needs_miner" in catalog.find("needs anki miner", {}, "ja", NO_MINER)   # the line in sight finds it


def test_B2_7_one_look_says_which_tools_are_here_and_one_rule_when_make_cards_is_offered(monkeypatch, tmp_path):
    """B2-7 / IK2-3: hato's and Anki Miner's presence is one look (`services.tools_found`) — Settings' gates, hato's
    row, Needs you and Anki Miner's card ask it — and *Make cards for me* is offered by one rule the wizard shares:
    Anki Miner installed (any fuller look's state but missing), or the switch already on (M3: its way off)."""
    from app import tools_entry
    from app.connect import anki_miner
    from app.qt import settings_live, settings_page
    from app.services import tools_found as T
    monkeypatch.setattr(tools_entry, "read", lambda tool: {"version": "1.2"} if tool == "hato" else None)
    exe = tmp_path / "AnkiMiner.exe"
    exe.write_bytes(b"")
    found = T.tools_found({"connect_anki_miner_path": str(exe)})
    assert found == T.Found(hato=True, miner=T.INSTALLED) and T.hato_version() == "1.2"
    assert settings_page._tools_found({"connect_anki_miner_path": str(exe)}) == {"hato_found", "miner_found"}
    assert settings_live.read_hato() == "1.2"
    monkeypatch.setattr(tools_entry, "read", lambda tool: None)
    monkeypatch.setattr(anki_miner, "find", lambda settings: None)
    assert T.tools_found({}) == T.Found(hato=False, miner=T.MISSING) and settings_page._tools_found({}) == set()

    def broken(_settings):
        raise OSError("stand-in: the look failed")
    monkeypatch.setattr(anki_miner, "find", broken)
    said = []
    assert T.tools_found({}, log=said.append).miner == T.MISSING and said    # absent, and said; never a raise
    # the one scale for a fuller look (the wizard's states, the card's) and the one rule
    assert [T.miner_level(s) for s in (None, "missing", "too-old", "needs-setup", "setup", "ready")] == [
        T.MISSING, T.MISSING, T.INSTALLED, T.INSTALLED, T.INSTALLED, T.READY]
    assert [T.make_cards_shown(level) for level in (T.MISSING, T.INSTALLED, T.READY)] == [False, True, True]
    assert T.make_cards_shown(T.MISSING, on=True)
    # the wizard's answer (WZ-4): ready only, whatever the switch
    assert [T.make_cards_shown(level, ready=True) for level in (T.MISSING, T.INSTALLED, T.READY)] == [
        False, False, True]
    assert not T.make_cards_shown(T.INSTALLED, on=True, ready=True)


# --- a7 (Sonic's alpha 6 try, DIAGNOSIS 3–5): where three of Connect's rows sit, and what they say ------------------- #
CONNECT_ON = {"connect_enabled": True}


def test_what_counts_as_known_is_one_row_always_shown_and_red_or_green_is_never_a_pick():
    """Kotoba-WS2 (Sonic 2026-11-19): *Count suspended cards as known* folded into *Count as known in Anki* — one row, one
    key, shown with Make cards for me on or off (off, the known-words sync reads its picks for the studied cards:
    `anki_sync.counted_suspended`). Red and green are the review loop's Ignore and Swap (WL-46 / 46b): never a pick.
    Mado-LT (3.0.18): the row is the loop's ✓ Known move card, moved to Anki & mining (one home); the picks leave out
    the loop's two flags as they are now (red and green by default)."""
    row = catalog.ROW["known_from_anki"]
    assert (row.section, row.adv, row.kind, row.keys) == ("flags", False, "tablets", ("known_from_anki",))
    assert "anki_sync_include_suspended" not in catalog.ROW
    # FRICTION-SETTINGS (UXDEBT-CONNECT 12): on the Anki road, Connect on or off — its picks are read only in the
    # decks chosen there (the sync's, and Connect's signal in the same decks); on the Import road it never shows
    decks = {"anki_sync_decks": {"ja": ["日本語::Mining"]}}
    assert "known_from_anki" in _shown(dict(CONNECT_ON, **decks), "ja") and "known_from_anki" in _shown(decks, "ja")
    assert "known_from_anki" not in _shown(CONNECT_ON, "ja") and "known_from_anki" not in _shown({}, "ja")
    picks = [v for v, _label, _line in catalog.options(row, {}, "ja")]
    assert picks == ["suspended", "marked", "flag:2", "flag:4", "flag:5", "flag:6", "flag:7"]
    assert "every state you pick" in row.tip and len(row.tip.split()) <= 12 and "Suspended + Marked" in row.help
    assert "anki_sync_include_suspended" in catalog.NOT_SHOWN                      # retired, read once on load


@pytest.mark.parametrize("held, picks, wanted", [
    (["suspended"], ["suspended"], {}),                                           # unchanged: nothing written
    (["suspended"], [], {"known_from_anki": [], "known_from_anki_chosen": True}),
    (["suspended"], ["marked", "suspended"], {"known_from_anki": ["suspended", "marked"], "known_from_anki_chosen": True}),
    (["suspended", "marked"], ["marked"], {"known_from_anki": ["marked"], "known_from_anki_chosen": True}),
])
def test_count_as_known_in_anki_writes_its_own_key_alone_never_the_retired_switch(held, picks, wanted):
    row = catalog.ROW["known_from_anki"]
    for connect in (CONNECT_ON, {}):
        settings = dict(connect, known_from_anki=held, anki_sync_include_suspended=True)
        assert catalog.change(row, settings, "ja", picks)[0] == wanted


def test_count_as_known_in_anki_with_the_syncs_switch_unwritten_reads_it_as_off():
    """A settings.json without the key (the default, off): unpicking Suspended writes the picks alone (+ the marker)."""
    row = catalog.ROW["known_from_anki"]
    assert catalog.change(row, dict(CONNECT_ON), "ja", ["marked"])[0] == \
        {"known_from_anki": ["marked"], "known_from_anki_chosen": True}


def test_count_as_known_in_ankis_line_names_every_state_picked_so_an_and_is_never_silent():
    """His `["suspended", "marked"]` counted only cards both suspended AND marked — almost none — with nothing on the
    page saying so. Two states or more: the line names them, all at once; one or none: the row's own line."""
    row = catalog.ROW["known_from_anki"]
    two = dict(CONNECT_ON, known_from_anki=["suspended", "marked"])
    assert catalog.help_line(row, two, "ja") == "Counts only cards that are Suspended + Marked, all at once"
    flagged = dict(CONNECT_ON, known_from_anki=["flag:4", "marked", "suspended"])
    assert catalog.help_line(row, flagged, "zh") == ("Counts only cards that are Suspended + Marked + Flag 4 (Blue), "
                                                     "all at once")                # in the setting's order
    two_flags = dict(CONNECT_ON, known_from_anki=["flag:4", "suspended", "flag:2"])
    assert catalog.help_line(row, two_flags, "ja") == ("A card has one flag at a time: Flag 2 (Orange) + Flag 4 (Blue) "
                                                       "counts no card")           # A7S-7: never a match
    red_green = dict(CONNECT_ON, known_from_anki=["flag:3", "suspended", "flag:1"])
    assert catalog.help_line(row, red_green, "ja") == S.KNOWN_RED_GREEN          # Kotoba-WS2: they win
    for one in (["suspended"], [], "marked", ["suspended", "flag:33"]):        # a term it doesn't know is no state
        assert catalog.help_line(row, dict(CONNECT_ON, known_from_anki=one), "ja") == row.help, one
    assert catalog.help_line(catalog.ROW["connect_backlog_cap"], two, "ja") == catalog.ROW["connect_backlog_cap"].help


def test_cards_for_every_new_word_is_one_switch_under_more_options_and_the_study_order_is_the_lists():
    """Kantan-MO (the mining model): *Words to make cards from* (Your list / Every new word / Only i+1) is retired —
    Level decides, *Cards for every new word* (a switch under Connect's More options, counted in the cap) adds the
    rest; 順's *Order* is the list's *Study order*, in Settings › Level, shown with or without 順."""
    row = catalog.ROW["connect_every_word"]
    assert (row.section, row.kind, row.adv, row.keys) == ("ahead", "toggle", True, ("connect_every_word",))
    assert "connect_every_word" in _shown(CONNECT_ON, "ja") and "connect_every_word" not in _shown({}, "ja")
    assert "Keep up to" in row.help and len(row.tip.split()) <= 12
    order = catalog.ROW["study_order"]
    assert (order.section, order.kind, order.options) == ("level", "choice", ("content", "priority"))
    assert S.OPTIONS["study_order"] == {"content": "As I’ll meet it", "priority": "By leverage"}
    assert "study_order" in _shown({}, "ja") and "connect_mine_words" not in catalog.ROW


def test_videos_kept_elsewhere_is_an_extra_under_more_options_that_says_what_it_is_for():
    """DIAGNOSIS 5: *Where videos are looked for* asked for folders the library's own already are; it is an extra now,
    for videos kept elsewhere — under Anki & mining's *More options*. SETTINGS-PASS: *More video folders* read as the
    journey's search; named for what it holds. VIDEO-FOUND: ▶ on a line reads it too, so its ? says so and it shows
    with Connect off (the journey's ▷ puts a folder here: it must be there to take out)."""
    row = catalog.ROW["connect_video_folders"]
    assert (row.section, row.adv, row.kind, row.label) == ("ahead", True, "list", "Videos kept elsewhere")
    assert "sound and pictures" in row.help and "searched already" in row.help and "▶" in row.help
    assert "only for" not in row.help.lower()
    assert len(row.tip.split()) <= 12
    assert "connect_video_folders" in _shown(CONNECT_ON, "ja") and "connect_video_folders" in _shown({}, "ja")


@pytest.mark.parametrize("query, row_id", [("where videos", "connect_video_folders"),
                                           ("more video", "connect_video_folders"),
                                           ("video folders", "connect_video_folders"),     # SETTINGS-PASS's rename
                                           ("suspended", "known_from_anki"),
                                           ("count as known", "known_from_anki"),
                                           ("i+1", "connect_every_word"),
                                           ("every new word", "connect_every_word"),
                                           ("leverage", "study_order"), ("junban order", "study_order")])
def test_the_moved_rows_are_found_by_search_under_their_old_and_new_words(query, row_id):
    # (*Count as known* on the Anki road: FRICTION-SETTINGS; *While cards are made* is not shown since then)
    settings = dict(CONNECT_ON, anki_sync_decks={"ja": ["日本語::Mining"]})
    assert row_id in catalog.find(query, settings, "ja", EVERYTHING)
    assert "connect_card_pace" not in catalog.find("clips", settings, "ja", EVERYTHING)


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("query", ["card type", "audio card", "sentence card", "front"])
def test_the_card_front_switch_is_found_through_its_chapter_with_no_row_of_its_own(query, language):
    """CARD-BUILD (CARD-PICK 1 A): *front* is a switch under the card, no row of its own — its words find the Card
    chapter (through *Surasura adds*), and the chapter brings its card, the switch under it."""
    settings = dict(CONNECT_ON, enable_junban=True)
    found = catalog.find(query, settings, language, EVERYTHING | {"card_types"})
    assert "card_type" not in catalog.ROW
    assert catalog.CARD_ADDS in found and "card_picture" in found, (query, found)

# S2 (the Settings revamp, BUILD-PLAN register § Left): each chapter's rows in sight — the rest in its fold
IN_SIGHT = {
    "know": ("anki_connection", "known_road", "anki_decks", "known_import"),
    "level": ("level", "study_order"),
    "words": ("ignore_names", "phrase_rows", "count_song_lyrics"),
    "focus": ("sentence_sources",),
    "line": ("connect_sentence_dial",),
    "length": ("sentence_length", "max_chars"),
    "spoil": ("spoilers", "keep_watched"),
    "card": ("card_adds", "junban_sentence_pitch", "junban_backfill_replace", "junban_auto_backfill"),     # CARD-BUILD: *front* is under the card
    # S10: Ahead's three starts are its picture; the line, Pre-studied's switch and the cap they write sit in the fold
    "ahead": ("connect_enabled", "connect_needs_miner", "new_cards_a_day", "connect_open_anki"),
    "flags": ("loop_swap_flag", "loop_ignore_flag", "known_from_anki"),
    "library": ("library_folders", "new_episode", "finish_cards", "covers_download"),        # S11
    "journey": ("journey_word_size", "journey_sentence_size", "journey_meaning_size",   # Meaning size: DEF-SIZE, in
                "journey_pitch", "journey_meanings", "journey_source"),                  # sight beside the sizes (PROVISIONAL)
    "app": ("text_size", "updates", "update_test_versions", "app_motion", "telemetry_enabled"),   # S11 + 🧪 (BETA-CHANNEL)
}


def test_each_chapter_shows_the_rows_r7_draws_and_folds_the_rest():
    """S2: a chapter is its question, one picture, a few rows in sight and the fold (DESIGN-LANGUAGE § 4). The rows in
    sight are the design's (a row added in sight by mistake grows every learner's page); the fold takes the rest, *Trust
    my subtitles' timing* among them; no group headers inside a chapter (the fold is its
    only part)."""
    for chapter, ids in IN_SIGHT.items():
        rows = [r for r in catalog.rows(chapter) if r.id not in catalog.PICTURES]
        assert tuple(r.id for r in rows if not r.adv) == ids, chapter
        assert all(r.group is None for r in rows), chapter
    assert {"connect_trust_timing", "connect_video_folders"} <= \
        {r.id for r in catalog.rows("ahead") if r.adv}


# Junban's switch as its module's default sets it: `enable_junban`'s default lives only in modules/junban
# (SETTINGS_DEFAULTS), so with `{}` a checkout without the module (GitHub's public tree) reads the switch off and hides
# the rows EVERYTHING says are installed — written out, the case reads the same with the modules and without
JUNBAN_SWITCH_ON = {"enable_junban": True}
ANKI_ROAD = {"anki_sync_decks": {"ja": ["日本語::Mining"]}}       # FRICTION-SETTINGS: *Count as known*'s road


# --- a9.1: nothing redundant — every door closed has its words where the door still is ---------------------------- #
@pytest.mark.parametrize("query, row_id, settings", [
    ("discord", "surasura", {}), ("website", "surasura", {}), ("surasura.dev", "surasura", {}),
    ("star", "surasura", {}), ("github", "surasura", {}), ("join the community", "surasura", {}),
    ("how parsing works", "how_parsing_works", {}),
    ("processing log", "logs", {}), ("data folder", "logs", {}), ("version", "version", {}),
    ("start over completely", "fresh_library", {}), ("new pc", "fresh_library", {}),
    ("preview order", "junban_scope", JUNBAN_SWITCH_ON), ("undo", "junban_scope", JUNBAN_SWITCH_ON),
    ("choose the deck", "junban_scope", JUNBAN_SWITCH_ON),
    ("fields", "junban_backfill_cards", JUNBAN_SWITCH_ON), ("note type", "junban_backfill_cards", JUNBAN_SWITCH_ON),
    ("restore", "junban_backfill_cards", JUNBAN_SWITCH_ON),
    ("extract", "split_length", {}), ("add from", "enable_youtube_transcripts", {}),
    ("suspended", "known_from_anki", ANKI_ROAD), ("count as known", "known_from_anki", ANKI_ROAD),
    ("count suspended cards as known", "known_from_anki", ANKI_ROAD), ("include suspended", "known_from_anki", ANKI_ROAD),
    ("blacklist", "words_to_leave_out", {}), ("leave out", "words_to_leave_out", {}),
])
def test_a_door_that_closed_is_found_under_its_old_words_where_its_way_still_is(query, row_id, settings):
    """Sonic (a9.1): "as simple to navigate as possible. Anything redundant we don't want" — the duplicate doors went
    (three link rows, Version's data folder, Start over completely, Junban's and Backfill's extra openers, Add from, the
    second known-cards answer); a search for what they said finds the one way left."""
    assert row_id in catalog.find(query, settings, "ja", EVERYTHING)


def test_the_closed_doors_are_gone_and_the_links_block_holds_three_pages_each_in_the_browser():
    gone = {"junban_door", "backfill_door", "backfill_fields", "content_doors", "discord", "website", "star_github",
            "start_over"}
    assert not gone & set(catalog.ROW)
    block = catalog.ROW["surasura"]
    assert (block.section, block.kind, block.options) == ("app", "links", ("github", "discord", "website"))
    assert catalog.rows("app")[-1] is block                            # the App chapter's last block, its own
    assert {S.LINK_URLS[p] for p in block.options} == {S.STAR_URL, S.DISCORD_URL, S.WEBSITE_URL}
    assert all(label and tip for label, tip, _url in S.LINKS.values())
    assert catalog.ROW["how_parsing_works"].section == "words"         # where it belongs, never in the block
    assert "extract" not in catalog.doors() and "youtube-downloader" not in catalog.doors()   # + Add has them


def test_count_as_known_shows_with_automation_off_too_its_picks_read_by_the_sync():
    """Review B1 (a9.1) still holds for Connect's signal (it runs only while Make cards for me AND Automation are on);
    Kotoba-WS2: with Automation off the row stays — the known-words sync reads its picks for the studied cards."""
    off = dict(CONNECT_ON, logic={"automation": False}, anki_sync_include_suspended=True,
               anki_sync_decks={"ja": ["日本語::Mining"]})
    assert "known_from_anki" in _shown(off, "ja")
    row = catalog.ROW["known_from_anki"]
    assert catalog.change(row, off, "ja", ["marked"])[0] == \
        {"known_from_anki": ["marked"], "known_from_anki_chosen": True}


@pytest.mark.parametrize("held", [["suspended", "flag:1"], ["flag:3"], ["marked", "flag:1"]])
def test_a_pick_saved_with_red_or_green_says_it_counts_no_card(held):
    """Kotoba-WS2: red (Ignore) and green (Swap) never count as known, so a pick saved before that names one counts no
    card — the line says so, never silent."""
    row = catalog.ROW["known_from_anki"]
    assert catalog.help_line(row, dict(CONNECT_ON, known_from_anki=held), "ja") == S.KNOWN_RED_GREEN
    assert catalog.help_line(row, dict(CONNECT_ON, known_from_anki=["suspended"]), "ja") == row.help


def _every_string(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _every_string(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _every_string(item)


def test_every_settings_path_a_line_names_starts_at_a_section_the_page_has():
    """A line that sends the learner to "Settings › X" must name a section the Settings page shows: Docs-T found five
    lines saying *Settings › Anki* after the section became *Anki & mining*, one *Settings › Library folders* (a row
    under Content) and the tour's *Settings › Run things by themselves* (a row under Anki & mining) — each a place the
    learner looks for and can't find (Mado-SM, 3.0.x)."""
    from app.qt import strings, wizard_strings
    sections = tuple(S.SECTIONS.values())
    seen, wrong = 0, []
    for table in (strings, S, wizard_strings):
        for name, value in vars(table).items():
            if name.startswith("_"):
                continue
            for line in _every_string(value):
                for place in line.split("Settings › ")[1:]:
                    seen += 1
                    named = max((s for s in sections if place.startswith(s)), key=len, default=None)
                    if named is None or place[len(named):len(named) + 1] not in ("", " ", ",", ".", ":", ")", "\n"):
                        wrong.append((table.__name__, name, place[:40]))     # (a section's name whole, not a prefix)
    assert seen >= 15                      # the lines are still found (a change to the arrow would pass this silently)
    assert wrong == []


# --- Mado-LT (3.0.18; WL mock 04, PROVISIONAL words): the loop's three move cards ------------------------------------ #
def test_the_three_move_cards_sit_together_in_anki_and_mining_known_swap_ignore():
    # why: one formula, one block (*Your daily loop*), in the mock's order; Swap and Ignore are read only while Connect
    # is on (`read_known_signal`), so their cards show only then — Known's always (the plain sync reads it too)
    # (FS-2: Swap's own setting, *Swap gives*, is indented under its card — a sub row, inside the block; SWAP-ASK:
    # *Cards Surasura didn't make* under it)
    # S2: the three are the Flags chapter, in sight; *Swap gives* and *Cards Surasura didn't make* in its fold
    ids = [r.id for r in catalog.rows("flags") if not r.adv and r.id not in catalog.PICTURES]
    assert ids == list(catalog.MOVE_ROWS) == ["loop_swap_flag", "loop_ignore_flag", "known_from_anki"]    # S10: r7's
    assert [r.id for r in catalog.rows("flags") if r.adv][:2] == ["swap_in_place", "swap_not_ours"]
    for rid in catalog.MOVE_ROWS[:2]:
        row = catalog.ROW[rid]
        assert (row.section, row.adv, row.kind, row.keys) == ("flags", False, "select", (rid,))
        assert rid in _shown(CONNECT_ON, "ja") and rid not in _shown({}, "ja")
        assert len(row.tip.split()) <= 12 and row.help and rid in settings_placement.PLACED
    assert [catalog.ROW[r].label for r in catalog.MOVE_ROWS] == \
        ["⇄ Swap its sentence", "✕ Ignore the word", "✓ I know it"]        # S10: r7's words
    assert "delete freely" in catalog.ROW["loop_ignore_flag"].help


def test_a_moves_picks_never_offer_a_flag_another_move_holds():
    # why: one flag on a suspended card must mean one move (the reader's rule, `review_loop.move_flags`)
    settings = {"loop_ignore_flag": 7, "known_from_anki": ["suspended", "flag:2"]}
    picks = {r: [v for v, _l, _line in catalog.options(catalog.ROW[r], settings, "ja")] for r in catalog.MOVE_ROWS}
    # S10: the other move's flag is on offer — picking it swaps the two (`flag_swap`); Known's never is
    assert picks["loop_swap_flag"] == [1, 3, 4, 5, 6, 7]                 # Ignore's purple a swap; not Known's orange
    assert picks["loop_ignore_flag"] == [1, 3, 4, 5, 6, 7]               # Swap's green a swap; not Known's orange
    assert "flag:7" not in picks["known_from_anki"] and "flag:3" not in picks["known_from_anki"]
    assert "flag:1" in picks["known_from_anki"]                          # red is free once Ignore moved off it
    labels = S.OPTIONS["loop_swap_flag"]                                 # SWAP-GREEN: Swap's flag alone, suspend optional
    assert labels[3] == "Green flag" and labels[1] == "Red flag"
    assert S.OPTIONS["loop_ignore_flag"][1] == "Suspend + Red flag" and S.OPTIONS["loop_ignore_flag"][3] ==         "Suspend + Green flag"


@pytest.mark.parametrize("rid, value", [("loop_swap_flag", 2), ("loop_ignore_flag", 7)])
def test_a_move_card_writes_only_its_own_key(rid, value):
    # why: rule 11 — one key, one write; an unchanged pick writes nothing
    changes, update = catalog.change(catalog.ROW[rid], {}, "ja", value)
    assert changes == {rid: value} and update is None
    changes, _update = catalog.change(catalog.ROW[rid], {rid: value}, "ja", value)
    assert changes == {}


def test_knowns_line_names_a_pick_the_loop_holds_now():
    # why: a Known pick of a flag the loop took (picked before the move changed) counts no card: never silent
    row = catalog.ROW["known_from_anki"]
    line = catalog.help_line(row, {"known_from_anki": ["suspended", "flag:7"], "loop_ignore_flag": 7}, "ja")
    assert line == S.KNOWN_RED_GREEN
    assert catalog.help_line(row, {"known_from_anki": ["suspended", "flag:1"], "loop_ignore_flag": 7}, "ja") != S.KNOWN_RED_GREEN
    assert set(catalog.lines_for(["loop_ignore_flag"])) == {"known_from_anki", "loop_swap_flag"}


# --- FRICTION-SETTINGS (2026-12-18): C13 and C7 ---------------------------------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_rank_switch_writes_frequency_only_and_field_shows_only_for_a_learners_own(language):
    """C13 (PROVISIONAL; the lead's ruling): *Write Surasura's rank onto the card* — on writes the rank and the layout's
    *Frequency* field when none is named (a blank field wrote nowhere: `touchup.options`); FreqSort, the number Anki
    sorts new cards by, never changes along with it (Junban's rule, touchup.py) and keeps its own row, off by default.
    *Field* shows only for a field the learner named that isn't the layout's."""
    row = catalog.ROW["junban_write_frequency"]
    assert "junban_write_freqsort" in catalog.ROW and "junban_write_freqsort" not in catalog.NOT_SHOWN
    assert catalog.value_of({}, "junban_write_freqsort") is False                # off by default, as before
    assert catalog.change(row, {}, language, True)[0] == {"junban_write_frequency": True}   # the default is the layout's
    assert catalog.change(row, {"junban_frequency_field": " "}, language, True)[0] == \
        {"junban_write_frequency": True, "junban_frequency_field": "Frequency"}
    assert catalog.change(row, {"junban_frequency_field": "Back"}, language, True)[0] == \
        {"junban_write_frequency": True}                                         # a named field is kept
    on = {"junban_write_frequency": True, "junban_write_freqsort": True, "junban_frequency_field": "Frequency"}
    assert catalog.change(row, on, language, False)[0] == {"junban_write_frequency": False}   # FreqSort stays on
    assert catalog.change(row, {"junban_write_freqsort": False}, language, True)[0] == \
        {"junban_write_frequency": True}                                         # and stays off
    assert catalog.change(row, on, language, True) == ({}, None)                 # nothing moved: nothing written
    base = dict(JUNBAN_SWITCH_ON)
    assert "junban_write_freqsort" in _shown(base, language)                     # its own row, shown with 順
    for held, shown in ((None, False), ("Frequency", False), (" Frequency ", False), ("", False), ("Back", True)):
        settings = dict(base) if held is None else dict(base, junban_frequency_field=held)
        assert ("junban_frequency_field" in _shown(settings, language)) is shown, held


def test_an_old_files_automation_off_reads_as_every_circle_paused_and_a_resume_writes_both():
    """C7 (FRICTION-SETTINGS): *Run things by themselves* is not shown — *Pause all* is the one switch. An old file's
    D29 off reads as all five circles paused (every gate that reads the pause holds); a press at the strip writes the
    pause and D29 back on together; with D29 on, the pause alone. A missing or malformed logic block reads on."""
    off = {"logic": {"automation": False}, "paused": ["miner"]}
    assert settings_manager.paused(off) == frozenset(settings_manager.PAUSABLE)
    assert all(settings_manager.paused(off, circle) for circle in settings_manager.PAUSABLE)
    assert settings_manager.pause_writes(off, frozenset()) == {"paused": [], "logic.automation": True}
    assert settings_manager.pause_writes(off, {"junban", "miner"}) == {"paused": ["junban", "miner"],
                                                                       "logic.automation": True}
    for on in ({}, {"logic": {"automation": True}}, {"logic": "x"}):
        assert settings_manager.paused(dict(on, paused=["miner"])) == {"miner"}
        assert settings_manager.pause_writes(on, {"miner", "nope"}) == {"paused": ["miner"]}
    assert "automation" not in catalog.ROW and "logic.automation" in catalog.NOT_SHOWN
    assert "logic.automation" in catalog.RESET_KEEPS                    # a chapter's reset never turns it back
