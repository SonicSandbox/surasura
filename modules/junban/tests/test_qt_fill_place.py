# SPDX-License-Identifier: GPL-3.0-or-later
"""Card look's fill in place (`qt_fill_place.py`, the Settings revamp S9): *Fill cards…* → the cards Backfill would fill
→ *Fill* → *✓ N cards filled* → *↺ Restore*, through Backfill's own engine.

What a wrong answer would cost, most costly first: a write the list never showed (a note changed since, a field the
preview didn't name); his own text written over without being shown struck; Readings or Pitch written over; a restore
that puts back more (or less) than the fill wrote; a write while Anki is closed, or a list that says nothing; a press
that shows nothing until the worker answers.

Anki is the engine's fake collection behind a patched `urlopen` (never Anki); the databases and the tagger are the
engine tests' `_Session`; the page is a stand-in (its settings, language and a job registry).
"""
from types import SimpleNamespace
from unittest import mock

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint, Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from tests.qt.conftest import _per_test_window_state, qapp, wait_until  # noqa: E402,F401  (the window harness)

from app import anki_connect  # noqa: E402
from app.qt import confirm, press  # noqa: E402
from app.services import jobs  # noqa: E402
from modules.junban import backfill, undo  # noqa: E402
from modules.junban import qt_fill_place as F  # noqa: E402
from modules.junban import qt_strings as S  # noqa: E402
from modules.junban.tests.test_backfill import FIELD, FIRST_NOTE, URL, _fake, _lapis, _Session  # noqa: E402
from modules.junban.tests.test_reposition import _patched  # noqa: E402
from modules.junban.tests import test_reading_fills as R, test_sentence_pitch_fills as P  # noqa: E402

SETTINGS = {"target_language": "ja", "junban_url": URL, "junban_chunk_size": 150, "enable_junban": True,
            "junban_backfill_fills": ["patterns"], "junban_backfill_replace": False, "junban_auto_backfill": False}


class _NoAnki:
    def __call__(self, *args, **kwargs):
        import urllib.error
        raise urllib.error.URLError("Anki is closed in this test")


@pytest.fixture(autouse=True)
def _anki_closed():
    with _patched(_NoAnki()), mock.patch.object(backfill, "Session", lambda settings: _Session()):
        yield


@pytest.fixture
def place(qapp):  # noqa: F811
    """A `FillPlace` on a stand-in page: its settings (changed by the test), Japanese, a job registry of its own."""
    registry = jobs.JobRegistry()
    saved = dict(SETTINGS)
    page = SimpleNamespace(language="ja", _settings=lambda: dict(saved), services=SimpleNamespace(registry=registry))
    widget = F.FillPlace(page)
    widget.saved = saved
    widget.resize(620, 520)
    widget.show()
    yield widget
    widget.close()
    widget.deleteLater()
    from PyQt6.QtCore import QThreadPool
    QThreadPool.globalInstance().waitForDone(5000)
    QApplication.processEvents()


def _anki():
    """探検 empty, 大切 with his own パターン line, 話が弾む (the lookup has nothing for it: it stays)."""
    return _fake(_lapis(0, "探検", "たんけん"), _lapis(1, "大切", "たいせつ", patterns="<div>大切にする（授業）</div>"),
                 _lapis(2, "話が弾む", "はなしがはずむ"))


def _previewed(widget, fake):
    with _patched(fake):
        widget.on_ask()
        assert wait_until(lambda: widget.is_open or widget.said.text())
    QApplication.processEvents()


def _question(widget):
    """The Restore question open in `widget` (it opens once the worker read what Restore would put back)."""
    assert wait_until(lambda: [c for c in widget.findChildren(confirm.Confirm) if c.answer is None])
    return [c for c in widget.findChildren(confirm.Confirm) if c.answer is None][-1]


def _restored(widget, fake, yes=True):
    with _patched(fake):
        widget.restore.click()
        card = _question(widget)
        assert card.default is card.no                         # No by default, as Backfill's window
        (card.yes if yes else card.no).click()
        assert wait_until(lambda: widget.writing is None and not press.live(None, "card_fill:restore:ja"), 10)
        QApplication.processEvents()


def _wait_report(widget, fake, start):
    with _patched(fake):
        start()
        assert wait_until(lambda: not press.live(None, f"card_fill:fill:ja")
                          and not press.live(None, f"card_fill:restore:ja"), 10)
        QApplication.processEvents()


# --- what the list shows (Qt-free) --------------------------------------------------------------------------------- #
def test_the_list_holds_each_card_with_a_write_and_counts_the_ones_that_stay():
    fake = _anki()
    with _patched(fake):
        result = backfill.preview(dict(SETTINGS, junban_backfill_replace=True), _Session())
    listed = F.listing(result)
    assert [card.word for card in listed.cards] == ["探検", "大切"]          # 話が弾む: nothing to add, it stays
    assert listed.cards[1].lines == [("patterns", "<div>大切にする（授業）</div>", FIELD["大切"])]
    assert listed.replace == 1 and listed.stay == 1


def test_empty_fields_lists_only_empty_ones_and_his_own_text_is_never_in_the_list():
    fake = _anki()
    with _patched(fake):
        result = backfill.preview(dict(SETTINGS), _Session())
    listed = F.listing(result)
    assert [card.word for card in listed.cards] == ["探検"] and listed.replace == 0 and listed.stay == 2


def test_a_value_reads_as_one_line_a_reading_after_its_kanji_and_no_markup():
    assert F.text(FIELD["探検"]) == "〜に 34% · 〜を 24%"
    assert F.text(" 距離[きょり]を 取[と]った") == "距離（きょり）を取（と）った"
    assert F.text("<div>一</div><div>二</div>") == "一 · 二"
    assert F.text("") == ""


def test_the_lit_cards_note_carries_what_the_fill_writes_and_nothing_else_changes():
    fake = _anki()
    with _patched(fake):
        result = backfill.preview(dict(SETTINGS), _Session())
    note = F.card_note(result, FIRST_NOTE)
    assert note["noteId"] == FIRST_NOTE and note["modelName"] == "Lapis"
    assert note["fields"]["Patterns"]["value"] == FIELD["探検"]
    assert note["fields"]["Expression"]["value"] == "探検"
    assert F.card_note(result, 42) is None


def test_readings_and_pitch_are_never_struck_even_under_every_field():
    """The planner's rule (`backfill.MAKING`): a filled ふりがな / アクセント field is left alone under Every field, so
    the list never shows it struck."""
    note, card = _lapis(0, "探検", "たんけん")
    note["fields"]["SentenceFurigana"] = {"value": "探検[たんけん]", "order": 9}
    fake = _fake((note, card))
    fake.models["Lapis"] = list(fake.models["Lapis"]) + ["SentenceFurigana"]
    with _patched(fake):
        result = backfill.preview(dict(SETTINGS, junban_backfill_replace=True,
                                       junban_backfill_fills=["patterns", "furigana"]), _Session())
    lines = [line for card in F.listing(result).cards for line in card.lines]
    assert all(key not in backfill.MAKING for key, _before, _after in lines)


# --- the widget ---------------------------------------------------------------------------------------------------- #
def test_fill_cards_opens_the_list_lights_the_first_card_and_back_writes_nothing(place):
    opened, lit = [], []
    place.opened.connect(opened.append)
    place.lit.connect(lit.append)
    assert place.ask.text() == S.FP_ASK and not place.is_open
    fake = _anki()
    _previewed(place, fake)
    assert place.is_open and opened == [True] and place.title.text() == "Fill 1 card"
    assert place.go.text() == "Fill 1 card" and place.stay.text() == "2 stay as they are"
    assert place.replacing.isHidden()
    assert lit and lit[-1]["noteId"] == FIRST_NOTE
    place.back.click()
    assert not place.is_open and opened == [True, False] and lit[-1] is None
    assert place.ask.text() == S.FP_ASK_ONE                     # the button knows how many now
    assert fake.note_writes == []


def test_every_field_says_how_many_replace_yours_and_the_struck_row_is_his(place):
    place.saved["junban_backfill_replace"] = True
    _previewed(place, _anki())
    assert place.title.text() == "Fill 2 cards" and place.replacing.text() == "1 replace yours"
    assert place.list.cards[1].lines[0][1] == "<div>大切にする（授業）</div>"


def test_a_click_and_the_arrows_light_another_card(place):
    place.saved["junban_backfill_replace"] = True
    lit = []
    place.lit.connect(lit.append)
    _previewed(place, _anki())
    y = (place.list.tops[1] + place.list.tops[2]) // 2
    QTest.mouseClick(place.list, Qt.MouseButton.LeftButton, pos=QPoint(20, y))
    assert place.list.at == 1 and lit[-1]["noteId"] == FIRST_NOTE + 1
    QTest.keyClick(place.list, Qt.Key.Key_Up)
    assert place.list.at == 0 and lit[-1]["noteId"] == FIRST_NOTE
    QTest.keyClick(place.list, Qt.Key.Key_Up)                    # the first stays lit
    assert place.list.at == 0


def test_fill_writes_what_was_shown_then_restore_puts_it_back_byte_for_byte(place):
    place.saved["junban_backfill_replace"] = True
    fake = _anki()
    before = {nid: dict((k, v["value"]) for k, v in n["fields"].items()) for nid, n in fake.notes.items()}
    _previewed(place, fake)
    _wait_report(place, fake, place.go.click)
    assert not place.is_open and place.done.text() == "✓  2 cards filled" and not place.restore.isHidden()
    assert not place.ask.isHidden()                             # new cards next week: Fill cards… still there
    assert fake.notes[FIRST_NOTE]["fields"]["Patterns"]["value"] == FIELD["探検"]
    assert fake.notes[FIRST_NOTE + 1]["fields"]["Patterns"]["value"] == FIELD["大切"]
    _restored(place, fake, yes=False)                           # No: nothing put back
    assert fake.notes[FIRST_NOTE]["fields"]["Patterns"]["value"] == FIELD["探検"] and not place.restore.isHidden()
    _restored(place, fake)
    assert wait_until(lambda: place.restore.isHidden())
    after = {nid: dict((k, v["value"]) for k, v in n["fields"].items()) for nid, n in fake.notes.items()}
    assert after == before and "Restored 2 notes." in place.said.text() and not place.ask.isHidden()


def test_a_field_changed_since_the_list_is_left_alone_and_said(place):
    fake = _anki()
    _previewed(place, fake)
    fake.notes[FIRST_NOTE]["fields"]["Patterns"]["value"] = "<div>typed by hand</div>"
    _wait_report(place, fake, place.go.click)
    assert fake.notes[FIRST_NOTE]["fields"]["Patterns"]["value"] == "<div>typed by hand</div>"
    assert "left alone" in place.said.text()


def test_anki_closed_the_bar_says_so_and_nothing_opens(place):
    place.on_ask()                                     # (Anki closed: the autouse fake)
    assert wait_until(lambda: place.said.text())
    assert not place.is_open and place.said.text().startswith("The cards weren't read")


def test_anki_closed_at_the_fill_writes_nothing_and_says_so(place):
    fake = _anki()
    _previewed(place, fake)
    _wait_report(place, _NoAnki(), place.go.click)
    assert fake.note_writes == [] and place.said.text() and place.restore.isHidden()
    assert undo.load("ja", kind="backfill") is None


def test_the_press_reacts_at_once_before_the_worker_answers(place):
    """Every press reacts at once (pending → running → done): the arc is on before the preview's worker runs."""
    seen = []
    with mock.patch.object(F, "preview_work", lambda settings, keeper: seen.append(1) or {"problem": "x"}):
        place.on_ask()
        assert press.live(None, "card_fill:preview:ja") and not seen
        assert wait_until(lambda: not press.live(None, "card_fill:preview:ja"))


def test_a_change_to_the_options_closes_a_list_it_no_longer_describes(place):
    _previewed(place, _anki())
    place.stale()
    assert not place.is_open and place.said.text() == S.FP_PREVIEW_STALE and place.ask.text() == S.FP_ASK


def test_a_language_switch_closes_the_list_and_forgets_the_count(place):
    _previewed(place, _anki())
    place.set_language("zh")
    assert not place.is_open and place.language == "zh" and place.ask.text() == S.FP_ASK


def test_restore_with_nothing_filled_says_so_and_writes_nothing(place):
    fake = _anki()
    place.filled = {"written": [1]}
    place._paint_bar()
    with _patched(fake):
        place.restore.click()
        assert wait_until(lambda: place.said.text() == S.BF_NOTHING_FILLED)
    assert fake.note_writes == [] and place.restore.isHidden()


def test_back_while_the_fill_waits_for_another_writer_calls_it_off_and_writes_nothing(place):
    """A fill pressed, then Back (or an option changed) before it could write: it never writes the old list."""
    fake = _anki()
    _previewed(place, fake)
    held, _problem = anki_connect.take_writer("another writer", URL, 0)
    assert held is not None
    try:
        with _patched(fake):
            place.go.click()
            assert wait_until(lambda: place.writing is not None and place.writing[0] is not None)
            place.wait.setText("")
            place._waiting({"verb": "another writer"})                    # (what the job's wait says, relayed)
            assert wait_until(lambda: place.wait.text())        # said in the list's foot, where Fill was pressed
            place.back.click()
            assert wait_until(lambda: place.writing is None, 10)
    finally:
        held.release()
    QApplication.processEvents()
    assert fake.note_writes == [] and not place.is_open


def test_a_fill_that_ends_after_a_language_switch_never_lights_the_other_languages_bar(place):
    place.set_language("zh")
    place._filled({"ok": True, "written": [1, 2], "message": "Filled 2 notes.", "problems": []}, "ja")
    assert place.filled is None and place.restore.isHidden()


def test_a_preview_that_lands_after_the_options_moved_never_opens(place):
    fake = _anki()
    with _patched(fake):
        result = backfill.preview(dict(SETTINGS), _Session())
    key = place._key()
    place.saved["junban_backfill_replace"] = True                 # Every field chosen while it read
    place._previewed((result, F.listing(result)), "ja", key)
    assert not place.is_open and place.said.text() == S.FP_PREVIEW_STALE
    place.saved["junban_backfill_replace"] = False
    place.saved["junban_auto_backfill"] = True                    # By itself chosen while it read
    place._previewed((result, F.listing(result)), "ja", key)
    assert not place.is_open


def test_a_fill_refused_until_an_unfinished_fill_is_restored_offers_restore(place):
    """The engine refuses while an earlier fill is unfinished ("Press Restore first"): the bar shows Restore."""
    undo.save([], ["All decks"], language="ja", fields={str(FIRST_NOTE): {"Patterns": {"before": "", "after": "x"}}},
              kind="backfill")                                  # (saved, never marked complete: cut short)
    fake = _anki()
    _previewed(place, fake)
    _wait_report(place, fake, place.go.click)
    assert fake.note_writes == []
    assert not place.restore.isHidden() and "Restore first" in place.said.text()


# --- every word's pitch colour (PITCH-BUILD) ------------------------------------------------------------------------ #
def _to_colour():
    """店, its sentence's readings plain: *every word* only adds colours. 試合, no readings yet: readings and colours."""
    fake = R._fake(R._note(0, "店", "みせ", P.SHOP, furigana=P.SHOP_READ, pitch="2", studied=True),
                   R._note(1, "試合", "しあい", P.MATCH, pitch="0", studied=True))
    settings = dict(SETTINGS, junban_backfill_fills=["furigana", "pitch"], junban_sentence_pitch="sentence")
    with _patched(fake):
        return backfill.preview(settings, R._Session())


def test_a_line_that_only_gains_colours_is_its_own_kind_and_counts_as_replacing_nothing():
    result = _to_colour()
    listed = F.listing(result)
    assert [(card.word, [line[0] for line in card.lines]) for card in listed.cards] == [
        ("店", [F.COLOUR]), ("試合", ["furigana"])]
    assert listed.replace == 0 and listed.stay == 0
    _key, before, after = listed.cards[0].lines[0]
    assert before == P.SHOP_READ and F.text(before) == F.text(after)            # the same words …
    assert not any(F.coloured(before)[1])                                       # … told apart by their colours
    line, tones = F.coloured(after)
    assert line[tones.index("odaka"):].startswith("店（みせ）") and "nakadaka" not in tones[:2]


def test_the_list_paints_a_colour_line_once_in_its_colours_with_no_arrow_and_nothing_struck(place, monkeypatch):
    from PyQt6.QtGui import QPainter
    from app import theme
    result = _to_colour()
    drawn, real = [], QPainter.drawText

    def spy(p, *args):
        drawn.append((args[-1], p.pen().color().name(), p.font().strikeOut()))
        return real(p, *args)
    monkeypatch.setattr(QPainter, "drawText", spy)
    place.saved.update(junban_backfill_fills=["furigana", "pitch"], junban_sentence_pitch="sentence")
    place._previewed((result, F.listing(result)), "ja")
    QApplication.processEvents()
    drawn.clear()                                            # (one paint, the grab's own)
    place.list.grab()
    assert not any(struck for _t, _c, struck in drawn) and not place.replacing.isVisibleTo(place)
    assert any(t.startswith("店") and c == theme.PITCH_TEXT["odaka"] for t, c, _s in drawn)
    assert sum(t.count("すごく") for t, _c, _s in drawn) == 1 == sum(t == "→" for t, _c, _s in drawn)    # (試合's arrow)


def test_choosing_every_word_while_the_list_is_read_asks_again(place):
    """The list was read for *the word*; *every word* chosen meanwhile: other writes, so it never opens."""
    place.saved["junban_backfill_fills"] = ["pitch"]
    key = place._key()
    place.saved["junban_sentence_pitch"] = "sentence"
    result = _to_colour()
    place._previewed((result, F.listing(result)), "ja", key)
    assert not place.is_open and place.said.text() == S.FP_PREVIEW_STALE
