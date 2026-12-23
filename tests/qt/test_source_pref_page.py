"""SOURCE-PREF's page (Settings › Sentences › More options › *Sentences from*; the presets and the tick Sonic's, every
other word PROVISIONAL): a line per kind of content with ▲ — ▼, the presets beside the title (the lit one worked out
from the lines: *Custom* only then), *Spoken words count double* (Japanese only, greyed while every line is Normal).

What a wrong answer would cost: a preset that stores itself and then disagrees with the lines; a Custom a learner can
pick; a line that never shows what a preset moved it to; a save with no way back; a Chinese preset turning off
the Japanese tick; a hand-edited file breaking the page. In Japanese and Chinese; the settings service is the page
tests' recorder, so nothing touches a real settings.json.
"""
import pytest

pytest.importorskip("PyQt6")

from app.qt import settings_catalog as catalog
from app.qt import settings_strings as S
from tests.qt.test_settings_page import ALL_ON, make_page

LINES, TICK = catalog.SOURCE_LINES_KEY, catalog.SOURCE_SPOKEN_KEY
REAL = {"drama": "more", "movie": "more", "youtube": "more", "podcast": "more", "anime": "less"}


def _row(page):
    view = page.rows["sentence_sources"]
    return view, view.controls[0]


def test_the_row_is_the_practising_chapter_in_sight_and_reads_all_normal_by_default():
    # S2: *Sentences from* is *What are you practising?* — the chapter's one row, in sight (was Sentences' fold)
    row = catalog.ROW["sentence_sources"]
    assert (row.section, row.kind, row.adv, row.keys) == ("focus", "levels", False, (LINES, TICK))
    assert [r.id for r in catalog.rows("focus") if r.id not in catalog.PICTURES] == ["sentence_sources"]
    for language in ("ja", "zh"):
        assert catalog.is_default(row, catalog.defaults(), language)
        assert catalog.words_of(row, catalog.defaults(), language) == "Balanced"                 # S7: r7's tile names


@pytest.mark.parametrize("held, lit", [
    ({}, "all_normal"), ({LINES: REAL}, "real_speech"), ({LINES: REAL, TICK: True}, "spoken"),
    ({LINES: {"anime": "more"}}, "anime"), ({LINES: dict(REAL, drama="normal")}, "custom"),
    ({LINES: {}, TICK: True}, "all_normal"),            # (the tick with every line Normal changes nothing)
    ({LINES: {"anime": "sideways", "cartoon": "more"}}, "all_normal"),     # a hand edit it can't read: Normal
])
def test_the_lit_preset_is_worked_out_from_the_lines_and_the_tick(held, lit):
    row = catalog.ROW["sentence_sources"]
    settings = {"logic": {key.split(".", 1)[1]: v for key, v in held.items()}}
    assert catalog.source_preset(catalog.control_value(row, settings, "ja"), "ja") == lit
    # Chinese: no Spoken words preset; the tick never counts
    assert catalog.source_preset(catalog.control_value(row, settings, "zh"), "zh") == \
        ("real_speech" if lit == "spoken" else lit)


def test_a_change_saves_only_the_lines_not_normal_in_their_order():
    row = catalog.ROW["sentence_sources"]
    changes, _u = catalog.change(row, {}, "ja", {LINES: {"anime": "less", "game": "normal", "x": "more",
                                                         "movie": "more"}, TICK: False})
    assert changes == {LINES: {"anime": "less", "movie": "more"}}
    assert list(changes[LINES]) == ["anime", "movie"]
    with pytest.raises(ValueError):
        catalog.change(row, {}, "ja", "real_speech")


@pytest.mark.parametrize("held, language, changed", [
    ({LINES: REAL}, "ja", True), ({LINES: REAL}, "zh", True),
    ({LINES: {}, TICK: True}, "ja", False),             # the tick beside no line changes nothing: still default
    ({LINES: {}, TICK: True}, "zh", False),             # (Chinese never reads the tick)
    ({LINES: {"anime": "normal"}}, "ja", False),        # a hand edit that selects nothing
])
def test_the_row_differs_from_its_default_only_by_the_lines_that_select(held, language, changed):
    # why: *Reset this chapter* resets only what differs from the default (S3: the row's dot is retired); it must
    # agree with the lit preset (All normal = default)
    row = catalog.ROW["sentence_sources"]
    settings = {"logic": {key.split(".", 1)[1]: v for key, v in held.items()}}
    assert catalog.is_default(row, settings, language) is not changed


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_choosing_a_preset_sets_every_line_in_one_save_with_undo_and_a_hand_change_turns_it_custom(qapp, language):
    page, store = make_page(ALL_ON, language)
    view, levels = _row(page)
    assert set(levels.lines) == set(catalog.source_kinds()) and len(levels.lines) == 12
    assert [v for v, _l, _t in levels.presets._options] == catalog.source_presets(language)
    assert levels.tick.isVisibleTo(levels.head) is (language == "ja")
    assert not levels.tick.isEnabled() and levels.tick.toolTip() == S.SOURCE_SPOKEN_GREY
    levels.presets._choose(levels.presets.values().index("real_speech"))
    assert store.calls == [({LINES: REAL}, None)]                   # one save, every line at once
    message, undo = page.last_toast
    assert message == S.SAVED and undo is not None
    store.land()
    moved = {k for k, line in levels.lines.items() if line.value() != "normal"}
    assert moved == set(REAL), "each moved line shows where it moved (S3: no per-line dot)"
    assert levels.lines["movie"].value() == "more" and levels.lines["anime"].value() == "less"
    assert levels.presets.value() == "real_speech" and levels.tick.isEnabled() is True
    # a hand change: Drama back to Normal — Custom lights, an option only now
    store.calls.clear()
    levels.lines["drama"]._choose(1)
    assert store.calls == [({LINES: {k: v for k, v in REAL.items() if k != "drama"}}, None)]
    store.land()
    assert levels.presets.value() == "custom" and "custom" in levels.presets.values()
    assert catalog.words_of(view.row, store.file, language) == "Custom"
    # a line put back to Normal by hand (S3: no per-line dot) — only that line leaves the file
    store.calls.clear()
    levels.lines["anime"]._choose(1)
    assert store.calls == [({LINES: {"movie": "more", "youtube": "more", "podcast": "more"}}, None)]
    store.land()
    # Undo of the preset's save, then choosing it again: the lit preset follows, Custom gone
    store.calls.clear()
    levels.presets._choose(levels.presets.values().index("real_speech"))
    store.land()
    assert levels.presets.value() == "real_speech" and "custom" not in levels.presets.values()


def test_the_tick_and_the_spoken_words_preset_in_japanese(qapp):
    page, store = make_page(dict(ALL_ON, logic={"sentence_sources": REAL}), "ja")
    _view, levels = _row(page)
    assert levels.tick.isEnabled() and levels.tick.toolTip() == S.SOURCE_SPOKEN_ABOUT
    levels.tick.setChecked(True)
    assert store.calls == [({TICK: True}, None)]
    store.land()
    assert levels.presets.value() == "spoken"
    store.calls.clear()
    levels.presets._choose(levels.presets.values().index("all_normal"))
    assert store.calls == [({LINES: {}, TICK: False}, None)]


def test_a_chinese_preset_leaves_the_japanese_tick_as_it_is(qapp):
    page, store = make_page(dict(ALL_ON, logic={"sentence_sources": REAL, "sentence_sources_spoken": True}), "zh")
    _view, levels = _row(page)
    assert levels.presets.value() == "real_speech"
    levels.presets._choose(levels.presets.values().index("anime"))
    assert store.calls == [({LINES: {"anime": "more"}}, None)]


def test_a_hand_edited_value_the_page_cant_read_shows_all_normal_and_writes_nothing(qapp):
    page, store = make_page(dict(ALL_ON, logic={"sentence_sources": ["anime"], "sentence_sources_spoken": "yes"}), "ja")
    _view, levels = _row(page)
    assert levels.value() == {LINES: {}, TICK: False} and levels.presets.value() == "all_normal"
    assert store.calls == []


def test_each_line_is_one_tab_stop_whose_icons_name_themselves_first(qapp):
    page, _store = make_page(ALL_ON, "ja")
    _view, levels = _row(page)
    line = levels.lines["anime"]
    assert line.accessibleName() == "Anime" and levels.lines["video"].accessibleName() == S.SOURCE_VIDEO
    tips = [t for _v, _l, t in line._options]
    assert [t.split(":")[0] for t in tips] == ["More", "Normal", "Less"]
    assert line.accessibleDescription() == "Normal"



@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_presets_stand_under_the_title_and_the_tick_under_the_presets_when_the_row_is_narrow(qapp, language):
    # why: the presets and the tick beside the title are wider than a narrow page at text size L; the page never cuts
    # a control (B4): they take a line of their own under the title, the tick a line under the presets, and the row's
    # minimum is the widest part alone (test_settings_page_fixes' text-size-L page holds every row to that)
    from PyQt6.QtWidgets import QBoxLayout
    page, _store = make_page(ALL_ON, language)
    view, levels = _row(page)
    head = levels.head
    across, least = head.sizeHint().width(), head.minimumSizeHint().width()
    assert least == max(p.minimumSize().width() for p in head.parts)
    assert (least < across) is (language == "ja"), "Chinese has no tick: one part"
    assert view.minimumSizeHint().width() >= least
    view.arrange(across + 2000)
    assert view.aside_under is False, "room for both: beside the title"
    view.arrange(view.minimumSizeHint().width())
    assert view.aside_under is True
    head.fold(across)
    assert head.layout().direction() == QBoxLayout.Direction.LeftToRight
    head.fold(across - 1)
    assert head.layout().direction() == QBoxLayout.Direction.TopToBottom
    view.arrange(across + 2000)
    assert view.aside_under is False, "and back"
