"""Every way into Settings still lands, and search still finds what it found (S2 of the Settings revamp: the catalog
re-homed into 13 chapters, `app/qt/settings_catalog.py`).

What a wrong answer would cost: a help card's *Open its settings*, a path step, a footer circle, a What's new line or a
*Show me* that opens Settings at the top (or nowhere) instead of the row it names — the learner is dropped on a page of
13 chapters and left to hunt. And a search that stops finding a row it found before is a setting the learner can no
longer reach by its name: `settings_find_c4b758ce.json` holds what `find` returned at 3.0-dev c4b758ce, before S2, for
the same queries, settings and languages.
"""
import importlib.util
import json
import os
import re

import pytest

from app.qt import settings_catalog as catalog
from app.qt import settings_ch_cards_strings as CS
from app.qt import settings_strings as S

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FROZEN = os.path.join(ROOT, "tests", "settings_find_c4b758ce.json")
TOOLS = frozenset({"koe_revealed", "hato_found", "miner_found", "looked"})
EVERYTHING = frozenset(catalog.MODULES) | TOOLS
ON = dict(catalog.defaults(), connect_enabled=True, enable_junban=True, anki_sync_decks={"ja": ["Mining"]})
OLD_SECTIONS = ("setup", "known", "anki", "junban", "backfill", "level", "parsing", "content", "arrivals", "connect",
                "reading", "sentences", "export", "app")
OLD_ONLY = set(OLD_SECTIONS) - {"setup", "level", "app"}


def _found(name):
    try:
        return importlib.util.find_spec(name) is not None
    except ImportError:
        return False


def _literals():
    """Every Settings target written in the app's source: `open_setting("…")` and every "settings:…" place (the shell's
    *Show me* places, the path's steps, What's new's items) — read from the files, so a new caller is walked too."""
    found = {}
    for folder in ("app", "modules"):
        for dirpath, _dirs, files in os.walk(os.path.join(ROOT, folder)):
            for name in files:
                if not name.endswith((".py", ".json")):
                    continue
                path = os.path.join(dirpath, name)
                with open(path, encoding="utf-8") as f:
                    text = f.read()
                # (a press's own name — `press.run(…, "settings:…")`, `press.begin`, a `key=` — names it, not a place)
                text = "\n".join(line for line in text.splitlines()
                                  if not re.search(r'press\.\w+\(|key="settings:', line))
                for target in re.findall(r'(?:open_setting|reveal)\(["\']([\w.]+)["\']\)', text) + \
                        re.findall(r'["\']settings:([\w.]+)', text):
                    found.setdefault(target, os.path.relpath(path, ROOT))
    return found


def _tables():
    """The targets kept in tables: the path's ④ press, the help cards' (and their off-switch's), the footer circles',
    each summary row's *Change ›* and the page's fallbacks."""
    from app.services import help_cards, path
    targets = {path.YOURS_PRESS.partition(":")[2]: "path.YOURS_PRESS", help_cards.OFF_SETTINGS: "help_cards"}
    targets.update({row.target: f"catalog.{row.id}" for row in catalog.ROWS if row.target})
    targets.update({card.settings: f"help_cards.{card.id}" for card in help_cards.CARDS if card.settings})
    try:
        from app.qt import phase_strip
    except ImportError:                         # (no Qt here: the footer's table is walked where Qt is)
        return targets
    targets.update({target: "phase_strip.SETTINGS" for target in phase_strip.SETTINGS.values()})
    return targets


def test_every_settings_target_in_the_app_lands_on_a_chapter_and_its_row():
    """Each target resolves (`locate`) to a section the page draws; a row id or a key lands on that row."""
    targets = {**_literals(), **_tables()}
    assert len(targets) > 30, "the walk found the callers (What's new, the path, the shell, the help cards)"
    ids = {section.id for section in catalog.SECTIONS}
    for target, where in sorted(targets.items()):
        landed = catalog.locate(target)
        assert landed is not None, f"{where}: settings target {target!r} lands nowhere"
        section_id, row_id = landed
        assert section_id in ids, f"{where}: {target!r} lands on {section_id!r}, no section of the page"
        if row_id is not None:
            assert catalog.ROW[row_id].section == section_id
        if where.endswith(".py") or where.startswith(("catalog.", "help_cards", "phase_strip")):
            # new code names a chapter or a row — an old section id lands only for a shipped What's new file
            assert target not in OLD_ONLY, f"{where}: {target!r} is a section id from before the chapters"
        # a press lands on a chapter showing something (all tools found, Connect and 順 on; a row that its own choice
        # hides is the page's to fall back from)
        def seen(row):                  # in the language it is for
            return any(catalog.visible(row, ON, language, EVERYTHING) for language in ("ja", "zh"))
        assert any(seen(row) for row in catalog.rows(section_id)), f"{where}: {target!r} lands on nothing shown"


def test_every_section_id_from_before_the_chapters_lands_on_the_chapter_holding_its_first_rows():
    """An old section id (a What's new file shipped before S2, a learner's saved place) lands on a chapter — the one
    where most of that section's rows went (`SECTION_MOVED`), so the reveal shows what it held."""
    first = {"known": "known_road", "anki": "connect_enabled", "junban": "enable_junban",
             "backfill": "card_adds", "parsing": "ignore_names", "content": "library_folders",
             "arrivals": "placing_rules", "connect": "anki_miner", "reading": "journey_word_size",
             "sentences": "sentence_sources", "export": "sentence_dictionary"}
    for old in OLD_SECTIONS:
        section_id, row_id = catalog.locate(old)
        assert row_id is None and section_id in {s.id for s in catalog.SECTIONS}, old
        if old in first:
            assert catalog.ROW[first[old]].section == section_id, f"{old} -> {section_id}"


def test_chapters_are_r7s_thirteen_in_four_acts_then_tools():
    """S3: the route on top took ★ Your setup's place (no section); Tools last, its own screen."""
    assert catalog.CHAPTERS == ("know", "level", "words", "focus", "line", "length", "spoil", "card", "ahead",
                                "flags", "library", "journey", "app")
    assert [s.id for s in catalog.SECTIONS] == [*catalog.CHAPTERS, "tools"]
    assert [act for act, _chapters in catalog.ACTS] == ["words", "sentences", "cards", "shelf"]
    assert set(catalog.ROUTE) <= set(catalog.CHAPTERS) and len(catalog.ROUTE) == 8
    for chapter in catalog.CHAPTERS:
        assert S.SECTIONS[chapter] and (chapter == "app" or S.QUESTIONS[chapter].endswith("?")), chapter


def test_each_chapter_is_one_block_its_picture_first_then_in_sight_then_the_fold():
    """S2's rule for the chapter slices: a chapter's rows stand together (one block to edit), its picture row first."""
    order = [row.section for row in catalog.ROWS]
    blocks = [s for i, s in enumerate(order) if i == 0 or order[i - 1] != s]
    assert len(blocks) == len(set(blocks)), f"a chapter split in two: {blocks}"
    for chapter in catalog.CHAPTERS:
        rows = catalog.rows(chapter)
        assert rows[0].id == f"{chapter}_picture" and rows[0].id in catalog.PICTURES
        filled = catalog.FILLED_BY[rows[0].id]         # pending, or the chapter file that landed (S8: Card look)
        assert filled.startswith("pending: ") or importlib.util.find_spec(filled) is not None, filled
        folded = [row.adv for row in rows[1:]]
        assert folded == sorted(folded), f"{chapter}: a row in sight below its fold"
        for i, row in enumerate(rows[1:], 1):
            if row.sub:
                assert rows[i - 1].adv == row.adv, f"{row.id} is indented under a row on the fold's other side"


def test_a_picture_row_holds_no_setting_and_shows_nothing_until_its_chapter_file_lands():
    """A picture shows once its chapter file fills it — except one its chapter names as having none (App: r7 draws
    its rows alone, `settings_ch_shelf.NO_PICTURE`)."""
    from app.qt import settings_ch_shelf
    for row_id in catalog.PICTURES:
        row = catalog.ROW[row_id]
        assert not row.keys and not row.reaches and not catalog.holds_value(row)
        filler = catalog.FILLED_BY[row_id]
        for language in ("ja", "zh"):
            shown = catalog.visible(row, catalog.defaults(), language, frozenset(catalog.MODULES) | TOOLS)
            if filler.startswith("pending: ") or row_id in settings_ch_shelf.NO_PICTURE:
                assert not shown, row_id
            elif filler == "app.qt.settings_ch_shelf":      # S11's pictures always show; other chapters give their own `when`
                assert shown, row_id
    # S8: Card look's file has landed — its card shows without 順's module (his card as it is) and with 順 on
    assert catalog.visible(catalog.ROW["card_picture"], {}, "ja", frozenset())
    assert catalog.visible(catalog.ROW["card_picture"], {"enable_junban": True}, "ja", frozenset({"modules.junban"}))
    assert not catalog.visible(catalog.ROW["card_picture"], {"enable_junban": False}, "ja",
                               frozenset({"modules.junban"}))


# S11: two rows made one — a query that found either finds the one
MERGED = {"update_check_enabled": "updates", "auto_update_enabled": "updates"}
# rows new since the freeze, found by their own words (S11: *A new episode*) — exempt only where those words match
ADDED = {"new_episode", "youtube_hear_auto",     # YT3: *Hear auto-captions*, found by its own words (anki miner)
         "youtube_line_sound",                    # LINE-SOUND: *▶ YouTube lines*, found by its own words (journey)
         "swap_not_ours",                         # SWAP-KEEP: *Cards Surasura didn't make* (its ✎: the sentence)
         "anki_profile",                          # ANKI-PROFILE: *Anki profile*, found by its own words (anki, profile)
         "update_test_versions",                  # BETA-CHANNEL: *🧪 Test versions*, found by its own words (updates)
         # FRICTION-SETTINGS (C9, C13): reworded rows, found by their new words ("card": "…onto the card", "cards are
         # cut at the subtitles' own times")
         "junban_write_frequency", "connect_trust_timing",
         # VIDEO-FOUND: *Videos kept elsewhere* shows with Connect off too (▶ reads it), found by its own words
         "connect_video_folders"}
# CARD-BUILD: *front* (a switch under the card, no row) lends *Surasura adds* its words — found by those alone
FRONT_FOUND = {catalog.CARD_ADDS: CS.FRONT_WORDS}


def _own_words(row_id, settings, language):
    row = catalog.ROW[row_id]
    labels = [label for _v, label, _l in catalog.options(row, settings, language)]
    return catalog._fold(" ".join([row.label, row.help, row.words] + labels))


@pytest.mark.parametrize("variant", ["modules/default", "modules/full", "core/default", "core/full"])
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_search_finds_every_row_it_found_before_the_chapters(variant, language):
    """`find` over the real queries (a learner's words: anki, 順, furigana, per day, card order…) returns the same rows
    as at c4b758ce, and more (S3: a chapter's question or name finds its rows too) — the rows' order on the page moved,
    so compared as sets. The three rows S2 took off the page (settings.json only now) and ★ Your setup's five (S3: the
    route says them) are left out of the old answer."""
    ctx_name, settings_name = variant.split("/")
    if ctx_name == "modules" and not _found("modules.junban"):
        pytest.skip("the modules' own rows read the modules (the local --all holds them)")
    with open(FROZEN, encoding="utf-8") as f:
        frozen = json.load(f)
    settings = catalog.defaults()
    if settings_name == "full":
        settings = dict(settings, connect_enabled=True, enable_junban=True,
                        anki_sync_decks={"ja": ["Mining"], "zh": ["Mining"]})
    ctx = TOOLS | (frozenset(catalog.MODULES) if ctx_name == "modules" else frozenset())
    gone = {"journey_settle_s", "journey_settle_battery_s", "junban_chunk_size", *catalog.ROW_MOVED,
            "enable_youtube_preview"}                     # retired with the YouTube preview (PREVIEW-RETIRE, 3.0.28)
    moved = {old: new for old, new in catalog.ROW_MOVED.items() if new == catalog.CARD_ADDS}   # S8: the fills -> chips
    # FRICTION-SETTINGS: *Count as known in Anki* shows on the Anki road only (UXC 12), the rank's *Field* only for a
    # field the learner named (C13) — where hidden, no query finds them
    gone |= {r for r in ("known_from_anki", "junban_frequency_field")
             if not catalog.visible(catalog.ROW[r], settings, language, ctx)}
    before = frozen[f"{variant}/{language}"]
    for query in frozen["queries"]:
        want = {{**MERGED, **moved}.get(row_id, row_id) for row_id in before[query]} - gone
        found = set(catalog.find(query, settings, language, ctx))
        assert want <= found, query
        # S3 adds only the rows in sight of a chapter the query names (`_chapters_named`), never a flood
        named = catalog._chapters_named(catalog._fold(query))
        # (S5: *Start from a list* shows on either road now, so a query finds it on Anki's too)
        added = {r for r in ADDED if catalog._fold(query).strip() in _own_words(r, settings, language)}
        added |= {r for r, words in FRONT_FOUND.items() if catalog._fold(query).strip() in catalog._fold(words)}
        assert found - want - added - {"known_import"} - set(catalog.PICTURES) <= \
            {row.id for row in catalog.ROWS if row.section in named and not row.adv}, query
        # a chapter found or named brings its picture (Q4), and only then (Card look named in the core: its picture
        # alone, its rows Junban's)
        hit = {catalog.ROW[r].section for r in found if r not in catalog.PICTURES}
        assert {catalog.ROW[r].section for r in found if r in catalog.PICTURES} <= hit | named, query


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_search_finds_a_chapter_by_its_question_or_name_its_rows_in_sight_not_its_fold(language):
    """S3: *rare* (Level's question, *How rare is too rare?*) finds Level's rows in sight; its fold's rows only where
    their own words match. *spoilers* finds the chapter by its name."""
    settings = catalog.defaults()
    found = catalog.find("too rare", settings, language, TOOLS)
    level = [row.id for row in catalog.ROWS if row.section == "level"
             and catalog.visible(row, settings, language, TOOLS)]
    assert {r for r in level if not catalog.ROW[r].adv} <= set(found)
    assert not any(catalog.ROW[r].adv for r in found if catalog.ROW[r].section == "level")
    assert "spoilers" in catalog.find("Spoilers", settings, language, TOOLS)
    # a word every question has names no chapter: *you* finds what it found before S3, not 9 chapters' rows
    for common in ("you", "how", "your", "what"):
        assert catalog._chapters_named(common) == set(), common


def test_the_answers_of_a_japanese_and_a_chinese_settings_file():
    """A learner's file as saved (real deck names, a Chinese library's simplified script): each chapter's answer is
    read from settings and the figures only; an unread figure leaves its answer empty, never a guess."""
    ja = dict(catalog.defaults(), connect_backlog_cap={"ja": 50}, connect_enabled=True, enable_junban=True, connect_sentence_dial="nearest",
              logic=dict(catalog.defaults()["logic"], ignore_names=True, spoilers="none",
                         context=dict(catalog.defaults()["logic"]["context"], min_chars=8, preferred_max_chars=20)),
              junban_backfill_fills=["patterns", "sentence", "furigana"], junban_tag_markers=True,
              junban_auto_backfill=True, anki_sync_decks={"ja": ["日本語::Mining", "Core 2k"]})
    found = catalog.answers(ja, "ja", {"known": 9874, "folders": 2, "mine_line": 3})
    assert found["know"] == "9,874" and found["library"] == "2 folders"
    assert found["words"] == S.ANSWERS["words_skip"]
    assert found["length"] == "8–20" and found["line"] == S.OPTIONS["connect_sentence_dial"]["nearest"]
    assert found["spoil"] == S.OPTIONS["spoilers"]["none"]
    assert found["card"] == "4 added · by itself" and found["ahead"] == S.ANSWERS["ahead"]["small"]
    route = catalog.route_answers(ja, "ja", {"known": 9874, "folders": 2})
    assert [chapter for chapter, _a in route] == list(catalog.ROUTE)
    assert dict(route)["card"] == "4 added"

    # 順 off said here: `defaults()` holds each present module's defaults (Junban's turns 順 on), so a file that relied on
    # them read 順 off only in company that filled the cache with the modules hidden (red on GitHub, shard 7/8)
    zh = dict(catalog.defaults(), zh_script="s", target_language="zh", connect_backlog_cap={"zh": 120},
              enable_junban=False)
    found = catalog.answers(zh, "zh")
    assert found["ahead"] == "" and found["card"] == "", "no cards made, 順 off: those chapters say nothing"
    zh["connect_enabled"] = True
    found = catalog.answers(zh, "zh")
    assert found["know"] == "" and found["library"] == "", "unread figures say nothing"
    assert found["ahead"] == S.ANSWERS["ahead_cap"].format(n=120), "a hand-set cap is no start"
    assert found["focus"] == S.SOURCE_PRESETS["all_normal"]
    assert all(isinstance(v, str) for v in found.values()) and set(found) == set(catalog.CHAPTERS)
    # a hand-edited file: a list where a word was, a None — each answer empty, never a crash or "None"
    odd = dict(catalog.defaults(), connect_sentence_dial=["best"], text_size=None, loop_swap_flag="red",
               connect_enabled=True, connect_backlog_cap="lots", journey_pitch=[1])
    found = catalog.answers(odd, "ja")
    assert found["line"] == "" and found["app"] == "" and found["journey"] == "" and "None" not in found.values()
