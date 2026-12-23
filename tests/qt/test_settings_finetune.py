"""Fine-tune (Mado-EZA: the Settings redesign's EZ-4 / EZ2-9 / §0.5 — every learner-visible word PROVISIONAL).

What a wrong answer would cost: a search box that scrolls away, so a learner deep in the page can't find a setting
(Sonic, 2026-11-18: "the search bar still there"); a left list that lights a section the learner isn't reading; a
*↺ Reset this chapter* that turns usage counts, the update check, automatic updates or *Run things by themselves* back
on after the learner turned them off, or changes their language or folders (EZ-4: never); a per-row changed mark the
ruling took away (S3: B, Sonic 2026-12-15 — none at all); a save with no way back (EZ2-9: *Saved · Undo*); a fold that
moves the page as its values change (brief §2: "It shouldn't move").

Real settings as a learner's file holds them (decks, folders), in Japanese and Chinese; the settings service is the page
tests' recorder (`Recorder`), so nothing touches a real settings.json.
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication, QWidget

from app.qt import settings_catalog as catalog
from app.qt import settings_strings as S
from tests.qt.conftest import wait_until
from tests.qt.test_settings_page import ALL_ON, change, make_page

# What EZ-4 says a reset never touches: each one turned the other way from its default, so a reset that touched it
# would show in the write
KEPT_OFF = {
    "telemetry_enabled": False, "update_check_enabled": False, "auto_update_enabled": False,
    "logic": {"automation": False}, "enable_junban": False,
}


# --- the heads, the order, the nav following the scroll -------------------------------------------------------- #
def test_the_chapters_stand_under_four_acts_each_once_in_page_order_then_tools():
    # S2 (the Settings revamp): Your words · Your sentences · Your cards · Your shelf over r7's 13 chapters; S3: the
    # route took ★ Your setup's place (no section), Tools after them, under no act, on its own screen
    heads = [head for head, _sections in catalog.HEADS]
    assert heads == ["words", "sentences", "cards", "shelf"]
    order = [s.id for s in catalog.SECTIONS]
    headed = [section for _head, sections in catalog.HEADS for section in sections]
    assert sorted(headed) == sorted(set(order) - {"tools"})           # every chapter once
    assert order == headed + ["tools"]                              # the page's order is the acts' order
    assert [S.HEADS[h] for h in heads] == ["Your words", "Your sentences", "Your cards", "Your shelf"]
    # the round-1 placing (EZ-4 §2.4): the covers' two rows read with the library
    assert catalog.ROW["covers_download"].section == catalog.ROW["remove_downloaded_covers"].section == "library"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_nav_shows_each_head_above_its_sections_and_hides_a_head_with_none(qapp, language):
    page, store = make_page(ALL_ON, language)
    box = page.list_scroll.widget().layout()                     # (S3: the quiet list in its own scroll)
    items = [box.itemAt(i).widget() for i in range(box.count()) if box.itemAt(i).widget() is not None]
    for head, sections in catalog.HEADS:
        label = page.nav_heads[head]
        assert label.text() == S.HEADS[head].upper()
        first = min(items.index(page.nav[s]) for s in sections)
        assert items.index(label) == first - 1                       # just above its first section
        assert label.isVisibleTo(page) == any(page.nav[s].isVisibleTo(page) for s in sections)


def test_the_nav_lights_each_section_as_the_page_is_scrolled_to_it(qapp):
    page, store = make_page(ALL_ON, "ja", size=(1100, 600))
    bar = page.scroll.verticalScrollBar()
    shown = [s.id for s in catalog.SECTIONS if page.slabs[s.id].isVisibleTo(page)]
    assert len(shown) >= 10
    third = page.scroll.viewport().height() // 3     # the spy's line (`_light_nav`, kept as it is: SPEC-r2 §0.5)
    for section_id in shown:
        top = max(0, page._y_in_body(page.slabs[section_id]) - third)
        if top > bar.maximum():
            continue                                  # the page's last screen: it can't reach the line
        bar.setValue(top)
        QApplication.processEvents()
        assert [s for s, b in page.nav.items() if b.isChecked()] == [section_id]
    bar.setValue(bar.maximum())                       # the very end: the last section the page reaches is lit
    QApplication.processEvents()
    lit = [s for s, b in page.nav.items() if b.isChecked()]
    assert len(lit) == 1 and shown.index(lit[0]) >= shown.index(max(
        (s for s in shown if page._y_in_body(page.slabs[s]) - third <= bar.maximum()), key=shown.index))


# --- the search, pinned above the scroll ------------------------------------------------------------------------- #
def test_the_search_stays_in_view_at_every_scroll_position(qapp):
    page, store = make_page(ALL_ON, "ja", size=(1100, 600))
    bar = page.scroll.verticalScrollBar()
    assert bar.maximum() > 1000
    assert not page.scroll.isAncestorOf(page.search)            # it never scrolls: it stands above the page
    where = None
    for value in (0, bar.maximum() // 3, bar.maximum() // 2, bar.maximum()):
        bar.setValue(value)
        QApplication.processEvents()
        at = page.search.mapTo(page, QPoint(0, 0))
        assert page.search.isVisible() and 0 <= at.y() and at.y() + page.search.height() <= page.height()
        assert where is None or at == where
        where = at


def test_slash_focuses_the_search_from_deep_in_the_page_without_moving_it(qapp):
    page, store = make_page(ALL_ON, "ja", size=(1100, 600))
    bar = page.scroll.verticalScrollBar()
    bar.setValue(900)
    page.setFocus()
    QTest.keyClick(page, Qt.Key.Key_Slash)
    assert page.search.edit.hasFocus()
    assert bar.value() == 900                                   # the search was in view: nothing to bring there
    assert store.calls == []


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_search_typed_deep_in_the_page_shows_its_matches_from_the_top(qapp, language):
    # "anki" matches more rows than the view holds: the page stays long, so only the jump to the top shows the first
    page, store = make_page(ALL_ON, language, size=(1100, 600))
    bar = page.scroll.verticalScrollBar()
    bar.setValue(bar.maximum())
    QTest.keyClicks(page.search.edit, "anki")
    assert wait_until(lambda: page._query == "anki", 2)              # (typed: answered once the typing pauses)
    QApplication.processEvents()
    assert bar.maximum() > page.scroll.viewport().height()          # (still longer than its view)
    assert bar.value() == 0
    assert page._in_view(page.rows["anki_connection"])              # Known words' match, the page's first chapter
    assert store.calls == []


# --- a changed row's dot, and back to it ------------------------------------------------------------------------- #
def test_at_the_defaults_no_value_row_reads_changed_in_either_language():
    defaults = catalog.defaults()
    for language in ("ja", "zh"):
        changed = [row.id for row in catalog.ROWS if catalog.holds_value(row)
                   and not catalog.is_default(row, defaults, language)]
        assert changed == [], (language, changed)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_changed_row_carries_no_mark_and_the_list_no_gem_the_mark_is_ruled_b(qapp, language):
    """S3 (ruled B, 2026-12-15): no per-row mark at all — a row changed from its default (*Send grammar words* off, a
    per-language cap) looks as a row at its default does: no dot, no gem, nothing pressable beside its words."""
    page, store = make_page(dict(ALL_ON, connect_send_grammar=False), language)
    page.fold("card")
    page.fold("ahead")
    QApplication.processEvents()
    for row_id in ("connect_send_grammar", "connect_backlog_cap", "junban_tag"):
        view = page.rows[row_id]
        assert not hasattr(view, "dot") and not hasattr(page, "back_to_default")
        assert not view.findChildren(QWidget, "settingsdot")
    assert not hasattr(S, "CHANGED_NAME") and not hasattr(S, "CHANGED_TIP")
    # *Sentences from*'s lines carry none either (a line at ▲ reads as one at Normal but for its ▲)
    levels = page.rows["sentence_sources"].controls[0]
    assert not hasattr(levels, "dots")


# --- saved at once, with Undo ------------------------------------------------------------------------------------ #
def test_a_rows_change_saves_at_once_and_its_toast_undo_puts_the_old_value_back(qapp):
    page, store = make_page(ALL_ON, "ja")
    view = page.rows["ensure_audio_example"]   # (SETTINGS-PASS: Only i+1 retired)
    change(view.controls[0], True)
    assert store.calls == [({"ensure_audio_example": True}, None)]
    message, undo = page.last_toast
    assert message == S.SAVED and undo is not None
    store.land()
    store.calls.clear()
    undo()
    assert store.calls == [({"ensure_audio_example": False}, None)]
    store.land()
    assert view.controls[0].value() is False


def test_undo_of_a_per_language_change_puts_back_this_languages_entry_only(qapp):
    page, store = make_page(ALL_ON, "ja")
    view = page.rows["connect_backlog_cap"]
    change(view.controls[0], 120)
    store.land()
    store.calls.clear()
    page.last_toast[1]()
    (changes, update), = store.calls
    on_file = {"connect_backlog_cap": {"ja": 120, "zh": 25}}
    update(on_file)
    assert on_file["connect_backlog_cap"] == {"ja": 40, "zh": 25}


def test_nothing_unchanged_makes_a_toast(qapp):
    page, store = make_page(ALL_ON, "ja")
    view = page.rows["ensure_audio_example"]
    change(view.controls[0], False)                             # the value it already holds
    assert store.calls == [] and page.last_toast is None


# --- Reset section ----------------------------------------------------------------------------------------------- #
def test_reset_never_touches_usage_counts_updates_automation_language_folders_or_a_per_language_value():
    settings = dict(ALL_ON, target_language="zh", **KEPT_OFF)
    for language in ("ja", "zh"):
        for section in catalog.SECTIONS:
            rows = [row for row in catalog.rows(section.id) if catalog.holds_value(row)]
            changes = catalog.reset_changes(rows, settings, language)
            touched = set(changes)
            assert not touched & {"telemetry_enabled", "update_check_enabled", "auto_update_enabled",
                                  "logic.automation", "target_language", "enable_junban"}, (section.id, touched)
            assert not touched & set(catalog.PER_LANGUAGE), (section.id, touched)


def test_reset_puts_a_sections_rows_back_including_two_switches_of_one_list():
    # Backfill's two switches share `junban_backfill_fills`: both flipped, the reset makes one list of both defaults
    settings = {"junban_backfill_fills": ["sentence"], "junban_backfill_replace": True}
    rows = catalog.rows("card")                         # (Card look's, Backfill's rows since S2)
    changes = catalog.reset_changes(rows, settings, "ja")
    defaults = catalog.defaults()
    assert changes == {"junban_backfill_fills": catalog.plain(defaults["junban_backfill_fills"]),
                       "junban_backfill_replace": False}


def test_reset_section_writes_once_keeps_the_exceptions_and_its_undo_puts_every_value_back(qapp):
    # the Journey's rows since the journey v3 cut-over (J-CUT): a switch, a choice and a choice whose page word
    # differs from what it stores (*Where a sentence came from*: hover)
    data = dict(ALL_ON, **KEPT_OFF, line_player=False, source_display="hover", journey_word_size="l")
    page, store = make_page(data, "ja")
    slab = page.slabs["journey"]
    assert not slab.reset.isVisibleTo(page)              # S3: the fold's last line — closed, out of sight
    page.fold("journey")
    adv = slab.adv.layout()
    assert slab.reset.isVisibleTo(page) and adv.indexOf(slab.reset_line) == adv.count() - 2     # (then its stretch)
    assert all(slab.reset_line.mapTo(slab, QPoint(0, 0)).y() >= w.mapTo(slab, QPoint(0, 0)).y()
               for w in slab.flowed)                     # under every fold row
    slab.reset.click()
    (changes, update), = store.calls
    assert update is None
    # (*Where a sentence came from* back to its default in the page's words: the icon; "off" read so before the cut)
    assert changes == {"line_player": True, "source_display": "icon", "journey_word_size": "m"}
    message, undo = page.last_toast
    assert message == S.RESET_DONE.format(section=S.SECTIONS["journey"])
    store.land()
    store.calls.clear()
    undo()
    assert store.calls == [({"line_player": False, "source_display": "hover", "journey_word_size": "l"}, None)]
    # the App section: usage counts and both update switches are left as the learner set them
    store.land()
    store.calls.clear()
    page.fold("app")
    page.slabs["app"].reset.click()
    for changes, _update in store.calls:
        assert not set(changes) & {"telemetry_enabled", "update_check_enabled", "auto_update_enabled"}


def test_reset_with_nothing_to_put_back_writes_nothing_and_says_so(qapp):
    # always lit, so a row's click never repaints the section's head (S19); pressed in vain it says so
    page, store = make_page({}, "ja")
    slab = page.slabs["length"]
    page.fold("length")                                   # (a chapter with no fold rows still folds its Reset)
    assert slab.reset.isVisibleTo(page) and slab.reset.isEnabled() and slab.reset.toolTip() == S.RESET_SECTION_TIP
    assert slab.reset.text() == "↺ Reset this chapter"
    slab.reset.click()
    assert store.calls == [] and page.last_toast == (S.RESET_NOTHING, None)


def test_reset_while_searching_puts_back_only_the_rows_the_search_shows(qapp):
    page, store = make_page(dict(ALL_ON, line_player=False, journey_word_size="l"), "ja")
    page.fold("journey")                                  # (S3: Reset is the fold's last line)
    page.search.edit.setText("audio")                     # Journey shows its audio row, not *Word size*
    QApplication.processEvents()
    assert page.rows["line_player"].isVisibleTo(page) and not page.rows["journey_word_size"].isVisibleTo(page)
    page.slabs["journey"].reset.click()
    assert store.calls == [({"line_player": True}, None)]


# --- the fold: a glyph and its count, two columns in place ----------------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_fold_is_a_glyph_with_its_count_and_opens_in_two_columns_without_moving_the_page(qapp, language):
    """S3 (DESIGN-LANGUAGE § 2.2): three gems, the count, a chevron — no words, no values line; its tooltip names it.
    Opened, its rows stand two to a line (Level's: *Rarest words seen at least* beside the next), Reset last. A value
    written in a closed fold never moves the handle."""
    page, store = make_page(ALL_ON, language)
    slab = page.slabs["level"]
    glyph = slab.more
    shown = [row for row in catalog.rows("level") if row.adv
             and catalog.visible(row, page._settings(), language, page._ctx())]
    assert glyph.count == len(shown) > 1 and glyph.text() == "" and glyph.toolTip() == S.MORE_TIP
    assert glyph.accessibleName() == S.MORE_TIP and not glyph.opened
    assert not hasattr(slab, "folded")
    height = slab.more_row.height()
    store.outside({"logic.selection.min_count": 7})
    QApplication.processEvents()
    assert slab.more_row.height() == height
    page.fold("level")
    QApplication.processEvents()
    assert glyph.opened and glyph.toolTip() == S.FEWER_TIP
    views = [page.rows[row.id] for row in shown]
    ys = [v.mapTo(slab, QPoint(0, 0)).y() for v in views]
    xs = {v.mapTo(slab, QPoint(0, 0)).x() for v in views}
    assert len(xs) == 2 and len(set(ys)) < len(ys)            # two columns: rows side by side
    assert store.calls == []                                  # opening writes nothing


def test_a_per_language_undo_after_the_language_changed_writes_nothing(qapp):
    # the cap's Undo stands for Japanese's entry: once the window shows Chinese, it must not write Chinese's
    page, store = make_page(ALL_ON, "ja")
    change(page.rows["connect_backlog_cap"].controls[0], 120)
    store.land()
    undo = page.last_toast[1]
    store.outside({"target_language": "zh"})
    assert page.language == "zh"
    store.calls.clear()
    undo()
    assert store.calls == []
