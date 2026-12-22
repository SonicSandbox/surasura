"""*How should your card look?* — Card look's chapter (the Settings revamp, S8: `app/qt/settings_ch_cards.py`,
`app/qt/card_picture.py`).

The chapter draws one of the learner's cards and three rows: *Surasura adds* (chips), *into* and *when* (two tiles
each). Anki is never asked here (`SURASURA_NO_ANKI_SYNC`, and the read is replaced where a test needs his cards).

What a wrong answer would cost:
- a chip that writes another key, or drops a fill the file holds (a Chinese library's Readings);
- *Every field* and *By itself* saved together (a fill by itself writing over his own text unseen);
- Readings or Pitch shown as replaceable under *Every field* (Backfill never writes over them);
- the page crashing, or the rows showing, without 順 Junban;
- a red (atamadaka) word drawn small, under 4.5:1 on the card;
- *every word* chosen and the card looking the same, or its choice standing there with Pitch pressed out.
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtGui import QPainter
from PyQt6.QtWidgets import QApplication

from app import theme
from app.qt import card_picture
from app.qt import settings_catalog as catalog
from app.qt import settings_ch_cards as ch
from app.qt import settings_page as sp
from app.services import card_look
from tests.qt.test_settings_page import ALL_ON, EVERYTHING, make_page

CARDS_ON = dict(ALL_ON, junban_backfill_fills=["patterns", "sentence"], junban_tag_markers=True,
                junban_backfill_replace=False, junban_auto_backfill=False)


@pytest.fixture
def chapter_page(qapp, monkeypatch):
    """`make_page` with Card look attached as the shell attaches it (just before its section's first row)."""
    monkeypatch.setenv("SURASURA_NO_ANKI_SYNC", "1")
    monkeypatch.setattr(sp, "CONTROLS", dict(sp.CONTROLS))
    card_look.forget()
    made = []
    real = sp.SettingsPage.__init__

    def init(self, *a, **k):
        real(self, *a, **k)
        self.attach_later(ch.attach, (ch.PICTURE,))
    monkeypatch.setattr(sp.SettingsPage, "__init__", init)

    def make(data=CARDS_ON, language="ja", found=EVERYTHING):
        page, store = make_page(dict(data), language, found=found, size=(1100, 2600))
        made.append(page)
        return page, store
    yield make
    for page in made:
        page.close()
    card_look.forget()


def _land(store):
    store.land()
    QApplication.processEvents()


# --- the chips --------------------------------------------------------------------------------------------------- #
def test_the_chips_show_the_fills_and_marks_pressed_and_write_only_those_two_keys(chapter_page):
    page, store = chapter_page()
    chips = page.card_chapter.chips
    assert isinstance(chips, ch.FillChips) and page.row(catalog.CARD_ADDS).controls[0] is chips
    assert chips.value() == ["patterns", "sentence", "marks"]
    calls = len(store.calls)
    chips._pick("pitch")
    _land(store)
    assert store.calls[calls:] == [({"junban_backfill_fills": ["patterns", "sentence", "pitch"]}, None)]
    chips._pick("marks")
    _land(store)
    assert store.calls[-1] == ({"junban_tag_markers": False}, None)
    assert "pitch" in page.card_chapter.look.picture.chips and "marks" not in page.card_chapter.look.picture.chips


def test_a_chinese_library_shows_three_chips_and_keeps_a_japanese_fill_the_file_holds(chapter_page):
    """zh: Patterns · Examples · Marks (Backfill's fills that work in it); Readings, held from a Japanese library,
    is kept when a chip is pressed."""
    page, store = chapter_page(dict(CARDS_ON, junban_backfill_fills=["furigana", "patterns"]), "zh")
    chips = page.card_chapter.chips
    assert [v for v, _l, _t in chips._options] == ["patterns", "sentence", "marks"]
    assert page.card_chapter.look.card()["word"] == "书"                   # the Chinese sample
    chips._pick("sentence")
    _land(store)
    assert store.calls[-1] == ({"junban_backfill_fills": ["patterns", "sentence", "furigana"]}, None)


# --- into and when ----------------------------------------------------------------------------------------------- #
def test_every_field_wears_the_lock_on_readings_and_pitch_and_says_when_i_press_shows_first(chapter_page):
    page, store = chapter_page()
    chapter = page.card_chapter
    assert chapter.chips.locked == frozenset()
    page.row("junban_backfill_replace").controls[0]._choose(1)            # *Every field*
    _land(store)
    assert store.calls[-1] == ({"junban_backfill_replace": True}, None)
    assert chapter.chips.locked == {"furigana", "pitch"}
    assert any("🔒" in label for _k, _v, label in chapter.chips._entries())
    when = chapter.tile_rows["junban_auto_backfill"]
    assert [t.line.text() for t in when.tiles] == [ch.CS.AUTO_EMPTY_ONLY, ch.CS.PRESS_FIRST]


def test_every_field_while_by_itself_is_on_writes_when_i_press_with_it_and_one_undo_puts_both_back(chapter_page):
    """Every field is press-only: one write holds both keys; Undo restores both as they were."""
    page, store = chapter_page(dict(CARDS_ON, junban_auto_backfill=True))
    page.row("junban_backfill_replace").controls[0]._choose(1)
    _land(store)
    assert store.calls[-1] == ({"junban_backfill_replace": True, "junban_auto_backfill": False}, None)
    assert page.row("junban_auto_backfill").controls[0].value() is False
    page.last_toast[1]()                                                     # *✓ Saved*'s Undo
    _land(store)
    assert store.get()["junban_backfill_replace"] is False and store.get()["junban_auto_backfill"] is True


def test_by_itself_while_every_field_is_on_writes_empty_fields_with_it(chapter_page):
    page, store = chapter_page(dict(CARDS_ON, junban_backfill_replace=True))
    page.row("junban_auto_backfill").controls[0]._choose(0)               # *By itself*
    _land(store)
    assert store.calls[-1] == ({"junban_auto_backfill": True, "junban_backfill_replace": False}, None)
    assert page.card_chapter.chips.locked == frozenset()


def test_the_engine_forces_empty_fields_for_a_fill_by_itself_whatever_the_file_holds():
    """Both saved by hand (an old file): Backfill's own run by itself still fills only empty fields of new cards."""
    backfill = pytest.importorskip("modules.junban.backfill")
    import inspect
    source = inspect.getsource(backfill)
    assert 'junban_backfill_replace=False' in source and 'junban_backfill_cards="new"' in source


# --- the card ---------------------------------------------------------------------------------------------------- #
def test_with_anki_closed_the_sample_shows_tagged_and_in_anki_is_hidden(chapter_page):
    page, _store = chapter_page()
    look = page.card_chapter.look
    assert look.card()["sample"] is True
    assert look.tag.isVisibleTo(page) and not look.anki.isVisibleTo(page) and not look.count.isVisibleTo(page)


def test_his_cards_replace_the_sample_with_n_of_five_and_in_anki(chapter_page, monkeypatch):
    page, _store = chapter_page()
    chapter = page.card_chapter
    cards = [dict(card_look.sample("ja"), sample=False, note_id=n, word=w) for n, w in ((9, "峠"), (8, "町"))]
    chapter._got(cards)
    look = chapter.look
    assert look.card()["note_id"] == 9 and not look.tag.isVisibleTo(page)
    assert look.anki.isVisibleTo(page) and look.count.text() == "1 of 2"
    look.on.click()
    assert look.card()["word"] == "町" and look.count.text() == "2 of 2" and not look.on.isEnabled()
    opened = []
    monkeypatch.setattr(card_look, "browse", lambda settings, card: opened.append(card["note_id"]))
    look.anki.click()
    from app.qt import bridge
    bridge.wait_for_workers(5000)
    QApplication.processEvents()
    assert opened == [8]


def test_without_junban_the_card_shows_as_it_is_and_no_chip_or_tile_is_drawn(chapter_page, monkeypatch):
    monkeypatch.setattr(catalog, "card_chips", lambda language: ())
    page, _store = chapter_page(found=EVERYTHING - {"modules.junban"})
    chapter = page.card_chapter
    assert page.row("card_picture").isVisibleTo(page)
    assert chapter.chips is None                                           # (no chips to draw: the kind's own)
    for row_id in (catalog.CARD_ADDS, ch.REPLACE, ch.AUTO):                # built maybe, never shown
        assert page.row(row_id) is None or not page.row(row_id).isVisibleTo(page), row_id
    picture = chapter.look.picture
    assert picture.fills is False and all(picture._state(c) != "empty" for c in ch.CS.CHIPS)


# --- the picture itself ------------------------------------------------------------------------------------------ #
def _drawn(qapp, picture, monkeypatch):
    """Every text the picture paints, with its pen's colour and font size."""
    drawn, real = [], QPainter.drawText

    def spy(p, *args):
        drawn.append((args[-1], p.pen().color().name(), p.font().pixelSize()))
        return real(p, *args)
    monkeypatch.setattr(QPainter, "drawText", spy)
    picture.resize(picture.sizeHint())
    picture.grab()
    return drawn


def test_a_part_the_note_type_holds_but_is_empty_is_a_dashed_slot_and_one_it_cannot_hold_is_not_drawn(qapp,
                                                                                                      monkeypatch):
    card = dict(card_look.sample("ja"), sample=False, note_id=4, patterns=[], examples=[], has=["patterns"])
    picture = card_picture.CardPicture()
    picture.show_card(card, ["patterns", "sentence"], "ja")
    assert picture._state("patterns") == "empty" and picture._state("sentence") is None
    texts = [t for t, _c, _px in _drawn(qapp, picture, monkeypatch)]
    assert len(picture._slots) == 1 and any("Patterns" in t for t in texts)
    assert not any(ch.CS.EXAMPLES_PILL["ja"] in t for t in texts)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_real_tooltip_event_over_an_empty_slot_shows_its_tip_and_elsewhere_hides_it(qapp, monkeypatch, lang):
    # FIX-PKMRZK: the handler read `QHelpEvent.position()`, which PyQt6's help event doesn't have (a pointer event's):
    # every hover over Card look's picture raised AttributeError into the log (93 in 14 s) and the tip never showed.
    # A real QHelpEvent, sent the way Qt sends it, over the dashed slot and away from it.
    from PyQt6.QtCore import QEvent, QPoint
    from PyQt6.QtGui import QHelpEvent
    from PyQt6.QtWidgets import QToolTip
    card = dict(card_look.sample(lang), sample=False, note_id=4, patterns=[], examples=[], has=["patterns"])
    picture = card_picture.CardPicture()
    picture.show_card(card, ["patterns", "sentence"], lang)
    _drawn(qapp, picture, monkeypatch)
    assert len(picture._slots) == 1
    shown, hidden = [], []
    monkeypatch.setattr(QToolTip, "showText", lambda *args: shown.append(args))
    monkeypatch.setattr(QToolTip, "hideText", lambda *args: hidden.append(args))
    inside = picture._slots[0].center().toPoint()
    assert QApplication.sendEvent(picture, QHelpEvent(QEvent.Type.ToolTip, inside, picture.mapToGlobal(inside)))
    assert len(shown) == 1 and shown[0][1] == ch.CS.EMPTY_SLOT_TIP and shown[0][0] == picture.mapToGlobal(inside)
    away = QPoint(1, 1)
    assert not picture._slots[0].contains(away.toPointF())
    assert QApplication.sendEvent(picture, QHelpEvent(QEvent.Type.ToolTip, away, picture.mapToGlobal(away)))
    assert len(shown) == 1 and len(hidden) == 1


def test_an_atamadaka_word_is_red_drawn_large_and_a_lighter_red_that_reads_in_its_sentence(qapp, monkeypatch):
    card = dict(card_look.sample("ja"), pitch="atamadaka")
    picture = card_picture.CardPicture()
    picture.show_card(card, ["pitch", "furigana"], "ja")
    red = theme.PITCH["atamadaka"]
    drawn = _drawn(qapp, picture, monkeypatch)
    in_red = [(t, px) for t, colour, px in drawn if colour == red]
    assert in_red and all(px >= card_picture.WORD_PX for _t, px in in_red)
    assert [t for t, colour, _px in drawn if colour == theme.PITCH_TEXT["atamadaka"]] == ["峠"]
    assert any(t == "とうげ" for t, _c, _px in drawn)                         # Readings on: the rubies drawn


def test_readings_and_pitch_off_draw_no_rubies_and_the_word_in_the_cards_ink(qapp, monkeypatch):
    picture = card_picture.CardPicture()
    picture.show_card(card_look.sample("ja"), [], "ja")
    drawn = _drawn(qapp, picture, monkeypatch)
    assert not any(t == "とうげ" for t, _c, _px in drawn)
    word = next(c for t, c, _px in drawn if t == "峠")
    assert word == theme.CARD["ink"]


# --- the review's cases (S8 register rows) ---------------------------------------------------------------------- #
def test_switching_the_language_brings_that_languages_chips_and_sample(chapter_page):
    """ja → zh: Readings and Pitch leave the chips (a press on one would write nothing there), the card is 书."""
    page, _store = chapter_page()
    page.set_language("zh")
    QApplication.processEvents()
    chapter = page.card_chapter
    assert [v for v, _l, _t in chapter.chips._options] == ["patterns", "sentence", "marks"]
    assert chapter.chips.value() == ["patterns", "sentence", "marks"]
    assert chapter.look.card()["word"] == "书"
    chapter._got([dict(card_look.sample("ja"), sample=False, note_id=1)], "ja")     # a read from before the switch
    assert chapter.look.card()["word"] == "书"                                        # dropped


def test_a_long_sentence_with_no_readings_wraps_inside_the_card_and_a_long_word_shrinks(qapp, monkeypatch):
    """A Chinese line (one piece, no readings) wraps by its characters; a long front fits the card's width."""
    line = "我昨天在商店买了一本关于中国历史的书，然后在咖啡馆里坐了一个下午慢慢地看完了。"
    card = dict(card_look.sample("zh"), word="一本关于中国历史的书", sentence=[(line, "", False)])
    picture = card_picture.CardPicture()
    picture.show_card(card, ["patterns"], "zh")
    spots = []
    real = QPainter.drawText

    def spy(p, rect, *args):
        spots.append((rect.left(), rect.right(), args[-1]))
        return real(p, rect, *args)
    monkeypatch.setattr(QPainter, "drawText", spy)
    picture.resize(picture.sizeHint())
    picture.grab()
    width = picture.width()
    sentence = [(l, r) for l, r, t in spots if len(t) == 1 and t in line]
    assert len(sentence) == len(line) and all(0 <= l and r <= width for l, r in sentence)
    word_font = card_picture._font("zh", card_picture.WORD_PX, bold=True)
    assert picture._height > 0 and word_font.pixelSize() > 0


# --- the fill in place (S9: the module's `FillPlace`) ------------------------------------------------------------- #
def _preview():
    """One card Backfill would fill (探検's empty パターン), as `backfill.preview` returns it."""
    note = {"id": 1789712000000, "model": "Lapis", "word": "探検", "reading": "たんけん", "new": True,
            "fields": {"Expression": "探検", "ExpressionReading": "たんけん", "Sentence": "<b>探検</b>の話をした。",
                       "Patterns": "", "Glossary": "<div>exploration</div>"}}
    after = '<div class="pat-particle">〜に 34% · 〜を 24%</div>'
    return {"scope": {"notes": [note]}, "edits": {note["id"]: {"Patterns": {"before": "", "after": after}}},
            "rows": [(note["id"], "探検", "Patterns", "fill", after, "patterns")], "counts": {"fill": 1}}


def _opened(page):
    from modules.junban import qt_fill_place as F
    place, result = page.card_chapter.place, _preview()
    place._previewed((result, F.listing(result)), page.language)
    QApplication.processEvents()
    return place


def test_fill_cards_shows_under_when_i_press_only(chapter_page):
    page, store = chapter_page()
    place = page.card_chapter.place
    assert place is not None and place.isVisibleTo(page) and place.ask.isVisibleTo(page)
    page.row(ch.AUTO).controls[0]._choose(0)               # By itself: nothing to press
    _land(store)
    assert not place.isVisibleTo(page)
    page.row(ch.AUTO).controls[0]._choose(1)               # When I press
    _land(store)
    assert place.isVisibleTo(page)


def test_the_list_stands_in_the_options_place_and_back_brings_them_again(chapter_page):
    page, _store = chapter_page(dict(CARDS_ON, junban_backfill_fills=["patterns", "sentence", "pitch"]))
    place = _opened(page)
    assert place.is_open and place.isVisibleTo(page)
    for row_id in ch.OPTION_ROWS:
        assert not page.row(row_id).isVisibleTo(page), row_id
    assert page.row(ch.PICTURE).isVisibleTo(page)            # the card stays in view
    place.back.click()
    QApplication.processEvents()
    for row_id in ch.OPTION_ROWS:
        assert page.row(row_id).isVisibleTo(page), row_id
    assert page.held_rows == frozenset()


def test_the_card_shows_the_lit_rows_card_with_what_the_fill_writes(chapter_page):
    page, _store = chapter_page()
    picture = page.card_chapter.look.picture
    assert picture.card["sample"] is True
    _opened(page)
    assert picture.card["word"] == "探検" and picture.card["patterns"] == ["〜に 34% · 〜を 24%"]
    page.card_chapter.place.back.click()
    assert picture.card["sample"] is True                    # his card (here the sample) again


def test_a_change_to_the_fill_options_closes_a_list_it_no_longer_describes(chapter_page):
    page, store = chapter_page()
    place = _opened(page)
    page.bridge.settings_written.emit(["junban_backfill_deck"])
    QApplication.processEvents()
    assert not place.is_open and page.row(ch.REPLACE).isVisibleTo(page)


def test_a_when_row_hidden_while_its_chapter_was_hides_the_bar_when_the_chapter_shows_again(chapter_page):
    """A search hides the whole chapter, then (unseen) the *when* row; a later search shows the chapter without it:
    Fill cards… never stands there alone."""
    page, _store = chapter_page()
    slab, place = page.slabs["card"], page.card_chapter.place
    slab.setVisible(False)
    page.row(ch.AUTO).setVisible(False)
    slab.setVisible(True)
    assert not place.isVisibleTo(slab)
    page.row(ch.AUTO).setVisible(True)
    assert place.isVisibleTo(slab)


def test_without_the_module_there_is_no_fill_button(chapter_page, monkeypatch):
    import sys
    import modules.junban
    monkeypatch.setitem(sys.modules, "modules.junban.qt_fill_place", None)     # (an import of it raises)
    monkeypatch.delattr(modules.junban, "qt_fill_place", raising=False)
    page, _store = chapter_page()
    assert page.card_chapter.place is None and page.row(ch.AUTO).isVisibleTo(page)


# --- *front*: the card type (66 a) -------------------------------------------------------------------------------- #
def _settle(until, rounds=300):
    """The page's worker answers landed (`bridge.run_in_worker` / `press.run`), or `until()` holds."""
    import time
    for _ in range(rounds):
        QApplication.processEvents()
        if until():
            return True
        time.sleep(0.01)
    return until()


@pytest.fixture
def card_types(monkeypatch):
    """Anki Miner's profile as the chapter's read and press reach it: what it holds, every write asked, the answer."""
    from app.services import anki_miner_setup as setup
    state = {"read": {"type": "audio", "both": True}, "writes": [], "answer": (setup.CARD_SET, None)}

    def write(settings, language, kind, save=None):
        state["writes"].append((language, kind))
        return state["answer"]
    monkeypatch.setattr(setup, "card_type", lambda settings, language: state["read"])
    monkeypatch.setattr(setup, "set_card_type", write)
    return state


def test_front_shows_the_profiles_card_type_and_a_press_writes_it_into_anki_miner_never_settings(chapter_page,
                                                                                                card_types):
    """A Kiku profile on the audio card: *front* shows with the audio card lit; pressing the sentence card asks Anki
    Miner's profile to change (no settings.json key) and says so."""
    page, store = chapter_page()
    chapter = page.card_chapter
    assert _settle(lambda: chapter.type_line.isVisibleTo(page))
    tiles = chapter.type_tiles
    assert isinstance(tiles, ch.TypeSwitch) and tiles.value() == "audio"
    calls = len(store.calls)
    tiles._choose(1)                                                    # *Sentence card*
    assert _settle(lambda: card_types["writes"] and chapter.card_type == "sentence")
    assert card_types["writes"] == [("ja", "sentence")] and store.calls[calls:] == []
    assert "Sentence card" in page.last_toast[0] and tiles.value() == "sentence"


def test_a_refused_or_busy_press_puts_the_tile_back_and_says_why(chapter_page, card_types):
    from app.services import anki_miner_setup as setup
    page, _store = chapter_page()
    chapter = page.card_chapter
    assert _settle(lambda: chapter.type_tiles is not None and chapter.type_tiles.value() == "audio")
    card_types["answer"] = (setup.BUSY, None)
    chapter.type_tiles._choose(1)
    assert _settle(lambda: card_types["writes"] and chapter.type_tiles.value() == "audio")
    assert chapter.card_type == "audio" and "busy" in page.last_toast[0]
    card_types["answer"] = (setup.SETUP_FAILED, "Anki Miner didn't take the card type from Surasura.")
    chapter.type_tiles._choose(1)
    assert _settle(lambda: len(card_types["writes"]) == 2 and chapter.type_tiles.value() == "audio")
    assert "didn't take the card type" in page.last_toast[0]


@pytest.mark.parametrize("read, data", [
    ({"type": "sentence", "both": False}, CARDS_ON),         # a note type with one mark: nothing to choose
    (None, CARDS_ON),                                        # no Anki Miner, or it couldn't be read
    ({"type": "audio", "both": True}, dict(CARDS_ON, connect_enabled=False)),    # Connect off: never read
])
def test_front_stays_hidden_without_both_marks_anki_miner_or_connect(chapter_page, card_types, read, data):
    card_types["read"] = read
    page, _store = chapter_page(data)
    from app.qt import bridge
    bridge.wait_for_workers(5000)
    _settle(lambda: False, rounds=20)
    assert not page.card_chapter.type_line.isVisibleTo(page)


@pytest.mark.parametrize("kind", ["click", "word_and_sentence"])
def test_a_profile_on_another_card_type_lights_neither_and_keeps_it_until_a_press(chapter_page, card_types, kind):
    """Anki Miner's own types beyond these two (JPMN's Click, Word + Sentence): shown as they are — neither option
    lit, no vein, nothing written (the profile's choice always wins) — until a press lights one and writes it."""
    card_types["read"] = {"type": kind, "both": True}
    page, _store = chapter_page()
    chapter = page.card_chapter
    assert _settle(lambda: chapter.type_line.isVisibleTo(page))
    switch = chapter.type_tiles
    assert switch.value() is None and not switch.lit and switch._vein_rect(switch.vein()).isEmpty()
    assert switch._ink(True) == switch._ink(False)                      # no option's text bright either
    assert card_types["writes"] == []
    switch._choose(0)                                                    # *Audio*: lit at once, then written
    assert switch.value() == "audio" and switch.lit and switch._ink(True) != switch._ink(False)
    assert _settle(lambda: card_types["writes"] == [("ja", "audio")] and chapter.card_type == "audio")


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_profile_with_no_card_type_lights_audio_the_default_and_writes_nothing(chapter_page, card_types, language):
    """CARD-BUILD (Sonic 12-19, CARD-PICK 2): Audio is the default wherever no type is set — "" (Anki Miner's own
    start): *front* lights Audio and writes nothing into the profile (a run makes the audio card for it:
    `fields.DEFAULT_CARD`); a press on Sentence writes the learner's choice, and from then on it wins."""
    card_types["read"] = {"type": "", "both": True}
    page, _store = chapter_page(language=language)
    chapter = page.card_chapter
    assert _settle(lambda: chapter.type_line.isVisibleTo(page))
    assert chapter.type_tiles.value() == "audio" and chapter.card_type == ""
    from app.qt import bridge
    bridge.wait_for_workers(5000)
    _settle(lambda: False, rounds=10)
    assert card_types["writes"] == []                                    # the default is never written
    chapter.type_tiles._choose(1)
    assert _settle(lambda: card_types["writes"] == [(language, "sentence")] and chapter.card_type == "sentence")
    assert chapter.type_tiles.value() == "sentence"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_no_type_on_a_note_type_with_no_audio_field_lights_nothing_and_writes_nothing(chapter_page, card_types,
                                                                                      language):
    """Review (CARD-BUILD s2): with no type set and a note type that has no field for the audio card's mark (the
    read's "default" False), a run makes Anki Miner's own card — so *front* lights neither, writes nothing, and a
    press still writes the learner's pick."""
    card_types["read"] = {"type": "", "both": True, "default": False}
    page, _store = chapter_page(language=language)
    chapter = page.card_chapter
    assert _settle(lambda: chapter.type_line.isVisibleTo(page))
    assert chapter.type_tiles.value() is None and chapter.card_type == ""
    from app.qt import bridge
    bridge.wait_for_workers(5000)
    _settle(lambda: False, rounds=10)
    assert card_types["writes"] == []
    chapter.type_tiles._choose(1)
    assert _settle(lambda: card_types["writes"] == [(language, "sentence")] and chapter.card_type == "sentence")


@pytest.mark.parametrize("kind", ["audio", "sentence"])
def test_a_type_set_in_anki_miner_is_lit_as_it_is_and_never_rewritten(chapter_page, card_types, kind):
    """A type the learner set in Anki Miner (audio or sentence) is what *front* lights: the default yields to it, and
    nothing is written until a press."""
    card_types["read"] = {"type": kind, "both": True}
    page, _store = chapter_page()
    chapter = page.card_chapter
    assert _settle(lambda: chapter.type_line.isVisibleTo(page) and chapter.type_tiles.value() == kind)
    from app.qt import bridge
    bridge.wait_for_workers(5000)
    _settle(lambda: False, rounds=10)
    assert card_types["writes"] == []


def test_front_is_a_small_switch_under_the_card_with_its_one_line_and_the_rows_stand_as_before(chapter_page,
                                                                                               card_types):
    """CARD-PICK 1 A (Sonic 12-19: "A is perfect. Still needs the question mark"): *front* is one line under the card —
    its name, the segmented switch (▶ Audio │ Sentence, each option's own hover) and a ? whose one line says what it
    is — inside the card's column, never a row beside it: the rows there are only *Surasura adds*, *into* and *when*
    (and the fill's bar), so the chapter stands as it did before *front* came (3.0.28.1's tiles made it 191 px taller)."""
    page, _store = chapter_page()
    chapter = page.card_chapter
    assert _settle(lambda: chapter.type_line.isVisibleTo(page))
    line, switch, look = chapter.type_line, chapter.type_tiles, chapter.look
    assert [label for _v, label, _t in switch._options] == ["▶ Audio", "Sentence"]
    assert [tip for _v, _l, tip in switch._options] == [ch.CS.OPTION_TIPS["card_type"]["audio"],
                                                        ch.CS.OPTION_TIPS["card_type"]["sentence"]]
    assert isinstance(chapter.type_mark, sp.HelpMark) and chapter.type_mark.toolTip() == ch.CS.TYPE_WHY
    assert "\n" not in ch.CS.TYPE_WHY and len(ch.CS.TYPE_WHY) <= 80                  # one succinct line
    top = look.mapTo(page, look.rect().bottomLeft())
    at = line.mapTo(page, line.rect().topLeft())
    assert at.y() >= top.y() and abs(at.x() - top.x()) <= 1                           # under the card, its left edge
    assert line.width() <= look.width() + 1                                            # within the card's column
    assert switch.height() <= round(34 * sp.sc._f())                                   # small: one line, never tiles
    assert "card_type" not in catalog.ROW                                              # no row of its own beside it
    beside = [r.id for r in catalog.rows("card") if not r.adv and r.id not in catalog.PICTURES]
    assert beside == [catalog.CARD_ADDS, ch.SENTENCE_PITCH, "junban_backfill_replace", "junban_auto_backfill"]
    assert not page.row(ch.SENTENCE_PITCH).isVisibleTo(page)                          # (Pitch's own: its chip is out)


def test_front_shows_with_the_card_while_junban_is_off(chapter_page, card_types):
    """With 順 off the chapter's rows hide (S8), but *front* still has its choice: the card shows as it is, with the
    switch under it (`catalog._card_or_front`)."""
    page, _store = chapter_page(dict(CARDS_ON, enable_junban=False))
    chapter = page.card_chapter
    assert _settle(lambda: chapter.type_line.isVisibleTo(page) and chapter.look.isVisibleTo(page))
    assert not page.row(catalog.CARD_ADDS).isVisibleTo(page)


def test_a_read_begun_before_a_press_never_undoes_it_and_a_second_press_waits_for_the_first(chapter_page, card_types,
                                                                                            monkeypatch):
    """The review's races: a read that started before a press answers after it (it read the profile before the write)
    — dropped; a press while the first is still writing changes nothing, and the tiles end on what Anki Miner holds."""
    from app.services import anki_miner_setup as setup
    page, _store = chapter_page()
    chapter = page.card_chapter
    assert _settle(lambda: chapter.type_tiles is not None and chapter.type_tiles.value() == "audio")
    turn = chapter.type_turn
    chapter.type_tiles._choose(1)                                       # *Sentence card*: written
    assert _settle(lambda: chapter.card_type == "sentence")
    chapter._typed({"type": "audio", "both": True}, "ja", turn)         # the older read lands late
    assert chapter.card_type == "sentence" and chapter.type_tiles.value() == "sentence"
    gate = __import__("threading").Event()

    def slow(settings, language, kind, save=None):
        gate.wait(5)
        card_types["writes"].append((language, kind))
        return setup.CARD_SET, None
    monkeypatch.setattr(setup, "set_card_type", slow)
    chapter.type_tiles._choose(0)                                       # *Audio card*: still writing ...
    assert chapter.type_pending == "audio"
    chapter.type_tiles._choose(1)                                       # ... a press back meanwhile: nothing
    assert chapter.type_tiles.value() == "audio"
    gate.set()
    assert _settle(lambda: chapter.type_pending is None)
    assert card_types["writes"][-1] == ("ja", "audio") and chapter.type_tiles.value() == "audio"


def test_no_anki_miner_at_the_press_is_said_in_words_never_a_code(chapter_page, card_types):
    from app.services import anki_miner_setup as setup
    page, _store = chapter_page()
    chapter = page.card_chapter
    assert _settle(lambda: chapter.type_tiles is not None and chapter.type_tiles.value() == "audio")
    card_types["answer"] = (setup.MISSING, None)
    chapter.type_tiles._choose(1)
    assert _settle(lambda: card_types["writes"] and chapter.type_pending is None)
    assert "can't find Anki Miner" in page.last_toast[0] and "missing" not in page.last_toast[0]
    assert chapter.type_tiles.value() == "audio"


# --- *Pitch*: the word · every word (PITCH-BUILD) ------------------------------------------------------------------- #
PITCH_IN = dict(CARDS_ON, junban_backfill_fills=["furigana", "pitch"])


def test_every_word_shows_under_pitch_only_and_goes_with_the_chip_junban_and_a_chinese_library(chapter_page):
    page, store = chapter_page(PITCH_IN)
    row = page.row(ch.SENTENCE_PITCH)
    assert row.isVisibleTo(page) and row.controls[0].value() == "word"
    page.card_chapter.chips._pick("pitch")                                    # pressed out: its choice goes with it
    _land(store)
    assert not row.isVisibleTo(page)
    page.card_chapter.chips._pick("pitch")
    _land(store)
    assert row.isVisibleTo(page)
    page.set_language("zh")
    assert not row.isVisibleTo(page)
    off, _store = chapter_page(dict(PITCH_IN, enable_junban=False))
    assert not off.row(ch.SENTENCE_PITCH).isVisibleTo(off)


def test_every_word_colours_the_cards_sentence_as_it_is_pressed_and_writes_its_one_key(chapter_page, qapp, monkeypatch):
    page, store = chapter_page(PITCH_IN)
    picture = page.card_chapter.look.picture
    green, orange = theme.PITCH_TEXT["odaka"], theme.PITCH_TEXT["nakadaka"]
    before, height = _drawn(qapp, picture, monkeypatch), picture._height
    assert [t for t, c, _px in before if c in (green, orange)] == ["峠", "峠"]     # the word and itself in its line
    calls = len(store.calls)
    page.row(ch.SENTENCE_PITCH).controls[0]._choose(1)
    after = _drawn(qapp, picture, monkeypatch)                                 # (before the write landed)
    assert {"次", "町"} <= {t for t, c, _px in after if c == green}
    assert "けない" in {t for t, c, _px in after if c == orange}                    # its auxiliaries with it, 。 plain
    assert ("に" in {t for t, c, _px in after if c == theme.CARD["ink"]}) and picture._height == height
    _land(store)
    assert store.calls[calls:] == [({"junban_sentence_pitch": "sentence"}, None)] and picture.every
    page.card_chapter.chips._pick("pitch")                                     # Pitch out: no colour at all
    _land(store)
    assert not [t for t, c, _px in _drawn(qapp, picture, monkeypatch) if c in (green, orange)]


def test_a_hand_edited_value_shows_the_word_as_backfill_reads_it(chapter_page):
    page, _store = chapter_page(dict(PITCH_IN, junban_sentence_pitch="all"))
    assert page.row(ch.SENTENCE_PITCH).controls[0].value() == "word"
    assert page.card_chapter.look.picture.every is False


def test_his_own_cards_are_asked_for_their_colours_once_chosen_and_the_one_on_screen_stays(chapter_page, monkeypatch):
    page, store = chapter_page(PITCH_IN)
    chapter = page.card_chapter
    plain = [dict(card_look.sample("ja"), sample=False, note_id=n, pitches=[]) for n in (9, 8)]
    chapter._got(plain)
    chapter.look.on.click()                                                    # his second card
    made = [dict(card, pitches=card_look.SAMPLES["ja"]["pitches"]) for card in plain]
    monkeypatch.setattr(card_look, "kept", lambda settings, language:
                        None if settings.get("junban_sentence_pitch") == "sentence" else plain)
    monkeypatch.setattr(card_look, "read", lambda settings, language: made)
    page.row(ch.SENTENCE_PITCH).controls[0]._choose(1)
    _land(store)
    assert _settle(lambda: chapter.cards == made)
    assert chapter.look.card() == made[1] and chapter.look.count.text() == "2 of 2"


def test_colours_on_a_card_with_an_empty_furigana_field_need_the_readings_chip(qapp):
    """Backfill colours a filled field; an empty one only as it writes its readings."""
    card = dict(card_look.sample("ja"), sample=False, note_id=4, has=["furigana"], readings=False,
                sentence=[("峠を越える。", "", False)], pitches=[(0, 1, "odaka")])
    picture = card_picture.CardPicture()
    picture.every = True
    picture.show_card(card, ["pitch"], "ja")
    assert not any(picture._tones(card))
    picture.show_card(card, ["pitch", "furigana"], "ja")
    assert picture._tones(card)[0] == "odaka"


def test_an_older_read_of_his_cards_never_lands_over_a_newer_ones(chapter_page, monkeypatch):
    """*every word* pressed while the page's first read runs: that read answers last, its cards without colours."""
    page, store = chapter_page(PITCH_IN)
    chapter, reads = page.card_chapter, []
    monkeypatch.setattr(card_look, "kept", lambda settings, language: None)
    monkeypatch.setattr(ch.bridge, "run_in_worker", lambda fn, *a, then=None, failed=None: reads.append(then))
    plain = [dict(card_look.sample("ja"), sample=False, note_id=9, pitches=[])]
    made = [dict(plain[0], pitches=card_look.SAMPLES["ja"]["pitches"])]
    chapter.read(cards_only=True)
    chapter.read(cards_only=True)
    reads[1](made)
    reads[0](plain)
    assert chapter.cards == made


@pytest.mark.parametrize("width", [700, 1000, 1100, 1200, 1500])
def test_every_chip_is_in_sight_at_every_width(chapter_page, width):
    """The chips wrapped to two lines beside the card stood one line tall: Pitch and Marks were cut off."""
    page, _store = chapter_page(PITCH_IN)
    page.resize(width, 2600)
    for _ in range(5):
        QApplication.processEvents()
    chips = page.card_chapter.chips
    last = chips._parts()[-1][3]
    assert chips.height() >= int(last.bottom()) and chips.width() >= int(last.right()), (chips.size(), last)
    assert chips.height() <= chips.heightForWidth(chips.width()) + 2             # and no taller than its lines
