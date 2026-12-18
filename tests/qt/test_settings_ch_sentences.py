"""The *Your sentences* chapters (Settings revamp S7): Practising, Card line, Length, Spoilers — each its value row's
own control (`settings_page.CONTROLS`), drawn with real lines.
What a wrong answer would cost:
- a tile that writes other lines than the preset it names (Practising's tiles must write what the presets wrote), or a
  tile that drops *Spoken words count double*;
- a length band that writes on every move (a settings write per pixel) or never marks the pick as the learner's own;
- a card line or a practising line from the wrong tile (Nearest's other new word unmarked; a Chinese Anime tile with no
  line left empty);
- spoilers' tiles writing another value than the one they name.
"""
import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QTextCharFormat
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app import settings_manager
from app.qt import settings_catalog as catalog
from app.qt import settings_ch_sentences as sent
from app.qt import settings_live
from app.qt import settings_strings as S
from app.services import settings_examples
from tests.qt.conftest import wait_until
from tests.qt.test_settings_page import ALL_ON, make_page

LINES, TICK = catalog.SOURCE_LINES_KEY, catalog.SOURCE_SPOKEN_KEY


def _line(text, word, other=(), kind=None, title=None, episode=None, sample=False):
    """A line as `settings_examples` gives it: the word's span by its text (real lines, never offsets by hand)."""
    start = text.index(word)
    spans = [[text.index(o), text.index(o) + len(o)] for o in other]
    return {"text": text, "word": [start, start + len(word)], "other": spans, "others": len(spans), "title": title,
            "episode": episode, "kind": kind, "sample": sample}


# r7's lines (real: tests/Test Resources/ja), Best from a library title, the rest as a library would give them
LONG = "そうすれば、もう針の山へ追い上げられる事もなくなれば、血の池に沈められる事もある筈はございません。"
JA = {"from": "library",
      "length": {"short": _line("少年は首を傾げた。", "傾げた"),
                 "medium": _line("次にお鍋にだしと醤油とみりんを入れて、火にかけます。", "醤油", kind="youtube"),
                 "long": _line(LONG, "針", kind="book")},
      "line": {"best": _line("この地図、どこで手に入れたの？", "地図", kind="anime", title="星祭り", episode=3),
               "nearest": _line("この地図によると、川沿いの道のほうが近いみたい。", "地図", ["川沿い"], kind="anime",
                                title="夜明けの旅団", episode=1)},
      "focus": {"balanced": _line("やっと気がついた。", "気がつい"),
                "speaking": _line("ごめん、ぼーっとしてて気がつかなかった。", "気がつか", kind="drama"),
                "reading": _line("ふと気がつくと、もう夜だった。", "気がつく", kind="book"),
                "anime": _line("気がついたら、もう外は暗かった。", "気がつい", kind="anime")}}


@pytest.fixture
def lines(monkeypatch):
    """The examples service answers `JA` (zh: its shipped lines, which hold no anime line) — no Generate needed."""
    def examples(language):
        return JA if language == "ja" else settings_examples.shipped(language)
    monkeypatch.setattr(settings_examples, "examples", examples)
    monkeypatch.setattr(settings_live, "read_piyo", lambda language: None)


def _page(data, language="ja"):
    page, store = make_page(dict(ALL_ON, connect_enabled=True, **data), language, wait=False)
    sent.attach(page)                 # (before the build, as `attach_later` runs it: the controls are its)
    assert wait_until(lambda: page.built, 20)
    QApplication.processEvents()
    return page, store


def _control(page, row_id):
    return page.row(row_id).controls[0]


def _written(store, since):
    return [changes for changes, _update in store.calls[since:]]


# --- Practising ------------------------------------------------------------------------------------------------------ #
def test_the_practising_tiles_write_their_presets_lines_and_keep_the_tick(qapp, lines):
    """Each tile writes the lines its preset wrote (`source_value`), Reading too (books, light novels, texts ▲); the
    tick (*Spoken words count double*) is its own line and a tile keeps it."""
    page, store = _page({"logic": {"sentence_sources": dict(catalog.SOURCE_PRESETS["real_speech"][0]),
                                   "sentence_sources_spoken": True}})
    focus = _control(page, "sentence_sources")
    assert isinstance(focus, sent.PractisingControl)
    assert focus.tiles.value() == "real_speech" and focus.tick.value() is True        # Spoken words: Speaking + tick
    assert page.row("focus_picture") is None or not page.row("focus_picture").isVisible()
    for preset in ("reading", "anime", "all_normal"):
        at = len(store.calls)
        focus.tiles._choose([v for v, _l, _k in sent.T.FOCUS_TILES].index(preset))
        written = _written(store, at)
        assert written and written[-1].get(LINES, {}) == catalog.source_value(preset)[LINES]
        assert TICK not in written[-1]                          # the tick unchanged: never written
    assert catalog.source_preset(focus.value(), "ja") == "all_normal" and focus.tick.isEnabled() is False
    page.close()


def test_each_practicing_tile_carries_its_r7_mark_lit_only_with_its_tile(qapp, lines):
    """S12 (r7): every Practicing tile draws its own mark over its name (`T.FOCUS_ICONS`) — bright on the chosen tile
    and the one under the pointer, dim on the rest — and the brightness follows a choice and the pointer."""
    page, _store = _page({"logic": {"sentence_sources": dict(catalog.SOURCE_PRESETS["real_speech"][0])}})
    focus = _control(page, "sentence_sources")
    presets = [v for v, _l, _k in sent.T.FOCUS_TILES]

    def marks():
        return [next(p for p in tile.slot.findChildren(sent._TileIcon) if p.parent() is tile.slot)
                for tile in focus.tiles.tiles]

    assert [m.icon for m in marks()] == [sent.T.FOCUS_ICONS[p] for p in presets]
    assert all(not m.pixmap().isNull() for m in marks())
    assert [m.bright for m in marks()] == [p == "real_speech" for p in presets]
    focus.tiles._choose(presets.index("reading"))
    assert [m.bright for m in marks()] == [p == "reading" for p in presets]
    focus.tiles._hover = presets.index("anime")                 # the pointer over another tile: it brightens too
    focus.tiles._light()
    assert [m.bright for m in marks()] == [p in ("reading", "anime") for p in presets]
    page.close()


def test_the_tile_rows_stand_bare_with_their_chapter_and_keep_their_title_without_it(qapp, lines, monkeypatch):
    """S12 (r7): a tile row whose chapter draws it (`catalog.UNTITLED`) shows no label, ? or line above its tiles —
    the slab's question is its title; a page without the chapter's control keeps the row's title (never nameless)."""
    from app.qt import settings_page as sp
    page, _store = _page({})
    for row_id in catalog.UNTITLED:
        view = page.row(row_id)
        assert view is not None and view.bare, row_id
        assert not view.label.isVisibleTo(page) and not view.mark.isVisibleTo(page), row_id
        assert view.controls and view.controls[0].isVisibleTo(page), row_id
    page.close()
    for row_id in catalog.UNTITLED:
        monkeypatch.delitem(sp.CONTROLS, row_id, raising=False)
    plain = sp.RowView(catalog.ROW["sentence_length"])
    plain.set_words(S.ROWS["sentence_length"][0], "")
    assert not plain.bare and plain.label.text() == S.ROWS["sentence_length"][0]
    plain.deleteLater()


def test_a_chip_press_makes_the_mix_your_own_and_lights_no_tile(qapp, lines):
    """A kind pressed: ▲ more, then ▼ less, then as the others — each press one write; no tile is lit while the
    lines are no preset's, and the line shown is Balanced's, *from anywhere*."""
    page, store = _page({"logic": {"sentence_sources": {"anime": "more"}}})
    focus = _control(page, "sentence_sources")
    assert focus.tiles.value() == "anime"
    assert wait_until(lambda: focus.line.text() == JA["focus"]["anime"]["text"], 10)
    drama = next(chip for chip in focus.chips.chips if chip.kind == "drama")
    at = len(store.calls)
    focus.chips._press(drama)
    assert _written(store, at) == [{LINES: {"anime": "more", "drama": "more"}}]
    assert focus.tiles.value() is None and drama.words().endswith("▲")
    assert focus.line.text() == JA["focus"]["balanced"]["text"] and focus.source.text() == sent.T.FROM_ANYWHERE
    focus.chips._press(drama)
    focus.chips._press(drama)
    assert _written(store, at)[-1] == {LINES: {"anime": "more"}} and focus.tiles.value() == "anime"
    assert focus.source.text() == "from an anime"
    page.close()


def test_chinese_practising_has_no_tick_and_its_anime_tile_shows_balanceds_line(qapp, lines):
    """zh: no *Spoken words count double* (Japanese only); its shipped lines hold no anime line, so Anime shows
    Balanced's (a tile is never empty)."""
    page, _store = _page({"logic": {"sentence_sources": {"anime": "more"}}}, "zh")
    focus = _control(page, "sentence_sources")
    assert focus.tick_row.isHidden()
    balanced = settings_examples.shipped("zh")["focus"]["balanced"]
    assert wait_until(lambda: focus.line.text() == balanced["text"], 10)
    assert focus.source.text() == sent.T.FROM_ANYWHERE and focus.box.toolTip() == sent.T.SAMPLE_TIP
    page.close()


def test_say_them_out_loud_shows_only_once_piyo_has_kept_a_round(qapp, lines, monkeypatch):
    page, _store = _page({})
    focus = _control(page, "sentence_sources")
    QApplication.processEvents()
    assert focus.piyo_row.isHidden()
    page.close()
    from datetime import datetime
    monkeypatch.setattr(settings_live, "read_piyo", lambda language: (datetime(2026, 12, 16, 9, 0), 12))
    page, _store = _page({})
    focus = _control(page, "sentence_sources")
    assert wait_until(lambda: not focus.piyo_row.isHidden(), 10)
    page.close()


# --- Card line ------------------------------------------------------------------------------------------------------- #
def _dotted(line_widget):
    """The texts the line underlines dotted (Nearest's other new word)."""
    out, block = [], line_widget.doc.begin()
    it = block.begin()
    while not it.atEnd():
        frag = it.fragment()
        if frag.charFormat().underlineStyle() == QTextCharFormat.UnderlineStyle.DotLine:
            out.append(frag.text())
        it += 1
    return out


def test_the_card_line_tiles_show_best_from_its_title_and_nearests_other_word_amber_dotted(qapp, lines):
    page, store = _page({"connect_sentence_dial": "best"})
    tiles = _control(page, "connect_sentence_dial")
    assert tiles.values() == ["best", "nearest"] and tiles.value() == "best"
    assert wait_until(lambda: "星祭り" in tiles.tiles[0].line.text(), 10)
    assert tiles.tiles[0].line.text() == "the cleanest · 星祭り, episode 3"
    assert "1 more new word" in tiles.tiles[1].line.text()
    nearest = tiles.slot("nearest").findChildren(sent._Line)[0]
    assert _dotted(nearest) == ["川沿い"]
    at = len(store.calls)
    tiles._choose(1)
    assert _written(store, at) == [{"connect_sentence_dial": "nearest"}]
    page.close()


@pytest.mark.parametrize("line, words", [
    (None, "the cleanest, from anywhere"),
    ({"title": "Hoshi Matsuri", "episode": 3, "sample": True}, "the cleanest, from anywhere"),   # a sample: no title
    ({"title": "星祭り", "episode": None}, "the cleanest · 星祭り"),
    ({"title": "星祭り", "episode": True}, "the cleanest · 星祭り"),                              # (not a number)
])
def test_best_names_a_library_lines_title_and_episode_only(line, words):
    assert sent.best_words(line) == words


def test_nearest_says_how_many_more_new_words():
    assert sent.nearest_words({"others": 0}) == "from where you are"
    assert "2 more new words" in sent.nearest_words({"others": 2})
    assert sent.nearest_words({"others": "x"}) == "from where you are"


# --- Length ---------------------------------------------------------------------------------------------------------- #
def test_the_sizes_are_the_examples_and_medium_is_the_default():
    assert sent.SIZES == settings_examples.SIZES
    assert settings_manager.SENTENCE_LENGTH == sent.SIZES["medium"] == (14, 30)


def test_a_length_tile_writes_both_ends_and_the_mark_and_a_drag_writes_once_at_the_release(qapp, lines, monkeypatch):
    """Sentence table on: a tile writes both ends and `sentence_length_chosen`; a drag moves the band and the name
    (*Your own*) but writes only when it is let go — once."""
    from tests.sentence_level import pin
    pin(monkeypatch, 1)
    page, store = _page({"logic": {"context": {"min_chars": 14, "preferred_max_chars": 30, "max_chars": 150}}})
    length = _control(page, "sentence_length")
    assert length.tiles.value() == "medium" and length.said.text() == "Medium"
    assert wait_until(lambda: length.lines["long"].text() == JA["length"]["long"]["text"], 10)
    at = len(store.calls)
    length.tiles._choose(0)
    assert _written(store, at) == [{"logic.context.min_chars": 8, "logic.context.preferred_max_chars": 20,
                                    settings_manager.SENTENCE_LENGTH_CHOSEN: True}]
    band = length.band
    band.resize(820, band.height())
    at = len(store.calls)
    y = band.height() // 2
    QTest.mousePress(band, Qt.MouseButton.LeftButton, pos=QPoint(round(band._x(20)), y))
    for n in (24, 28, 33):
        QTest.mouseMove(band, QPoint(round(band._x(n)), y))
    assert _written(store, at) == [] and length.said.text() == sent.T.LENGTH_OWN and length.tiles.value() is None
    QTest.mouseRelease(band, Qt.MouseButton.LeftButton, pos=QPoint(round(band._x(33)), y))
    assert _written(store, at) == [{"logic.context.min_chars": 8, "logic.context.preferred_max_chars": 33,
                                    settings_manager.SENTENCE_LENGTH_CHOSEN: True}]
    page.close()


def test_the_band_keeps_its_ends_apart_and_inside_the_scale(qapp):
    band = sent._Band((14, 30))
    band._move(0, 40)
    assert band.pair == [26, 30]                     # never past the high end, LEAST_GAP apart
    band._move(1, 500)
    assert band.pair == [26, sent.RULER]
    band._move(0, -5)
    assert band.pair == [0, sent.RULER]               # (the catalog's floor: 0)


def test_never_longer_than_offers_three_and_keeps_a_number_set_by_hand(qapp, lines):
    page, store = _page({"logic": {"context": {"max_chars": 212}}})
    cap = _control(page, "max_chars")
    assert [v for v, _l, _t in cap.choice._options] == [80, 150, 300, "own"] and cap.value() == 212
    assert cap.choice.value() == "own" and cap.field.isVisibleTo(page) and cap.field.value() == 212
    page.close()


def test_never_longer_than_your_own_opens_its_number_and_a_typed_number_writes(qapp, lines):
    """S12 (r7): *Your own* opens the field on the number now and writes nothing; a number typed writes the cap once;
    a choice of the three hides the field and writes its number."""
    page, store = _page({"logic": {"context": {"max_chars": 150}}})
    cap = _control(page, "max_chars")
    assert not cap.field.isVisibleTo(page)
    at = len(store.calls)
    cap.choice.changed.emit("own")
    assert cap.field.isVisibleTo(page) and cap.field.value() == 150 and _written(store, at) == []
    cap.field.edit.setText("240")
    cap.field._commit()
    assert _written(store, at) == [{"logic.context.max_chars": 240}] and cap.value() == 240
    store.land()
    cap.choice.changed.emit(80)
    assert _written(store, at)[-1] == {"logic.context.max_chars": 80} and not cap.field.isVisibleTo(page)
    page.close()


# --- Spoilers -------------------------------------------------------------------------------------------------------- #
def test_the_spoiler_tiles_go_none_next_any_and_write_the_value_they_name(qapp, lines):
    page, store = _page({"logic": {"spoilers": "none"}})
    tiles = _control(page, "spoilers")
    assert tiles.values() == ["none", "next", "allowed"] and tiles.value() == "none"
    assert [t.name.text() for t in tiles.tiles] == ["None", "Next episode", "Any"]
    at = len(store.calls)
    tiles._choose(2)
    assert _written(store, at) == [{"logic.spoilers": "allowed"}]
    page.close()


def test_the_spoiler_strings_reach_as_far_as_each_tile_allows():
    assert sent.spoil_states(3) == (["gem"] * 3 + ["dark"] * 6, 3)
    assert sent.spoil_states(4) == (["gem"] * 3 + ["dim"] + ["dark"] * 5, 3)
    assert sent.spoil_states(9) == (["gem"] * 3 + ["dim"] * 6, 3)


def test_the_spoiler_stones_draw_the_learners_own_show_around_the_one_theyre_on():
    """S12 (Sonic: the learner's real show): a 12-episode show on its 8th — nine stones around it (5 to 13 would run
    past the end: the window ends at the show's last), the ring on the 8th; a 5-episode show on its 2nd — five stones;
    *Any* reaches the show's end, never the sample's ninth."""
    assert sent.spoil_states(3, (12, 7)) == (["gem"] * 4 + ["dark"] * 5, 4)
    assert sent.spoil_states(4, (12, 7)) == (["gem"] * 4 + ["dim"] + ["dark"] * 4, 4)
    assert sent.spoil_states(9, (12, 7)) == (["gem"] * 4 + ["dim"] * 5, 4)
    assert sent.spoil_states(3, (5, 1)) == (["gem"] + ["dark"] * 4, 1)
    assert sent.spoil_states(4, (5, 1)) == (["gem", "dim"] + ["dark"] * 3, 1)
    assert sent.spoil_states(9, (5, 1)) == (["gem"] + ["dim"] * 4, 1)
    assert sent.spoil_states(4, (30, 0)) == (["dim"] + ["dark"] * 8, 0)      # nothing watched yet: from the first


def test_the_spoiler_show_is_currents_first_row_in_the_readers_view_else_the_sample(qapp):
    """The stones read the view the library reader already holds (`reader.view()`, no read of their own): Current's
    first row and its Up next; no reader, no view, a one-file row or a show watched to its end keep the sample's."""
    from types import SimpleNamespace as NS
    ep = lambda watched: NS(watched=watched)                         # noqa: E731

    def page(rows, reader=True):
        view = NS(rows=rows)
        return NS(services=NS(library=NS(view=lambda: view) if reader else None))

    show = NS(episodes=(ep(True),) * 3 + (ep(False),) * 9, next_index=3)
    assert sent.spoil_show(page([show, NS(episodes=(ep(False),) * 2, next_index=0)])) == (12, 3)
    assert sent.spoil_show(page([show], reader=False)) is None
    assert sent.spoil_show(page([])) is None
    assert sent.spoil_show(page([NS(episodes=(ep(False),), next_index=0)])) is None
    assert sent.spoil_show(page([NS(episodes=(ep(True),) * 4, next_index=3)])) is None
    assert sent.spoil_show(NS()) is None
    tiles = sent._spoilers(catalog.ROW["spoilers"], "none", {}, page([show]))
    stones = [s for s in tiles.findChildren(sent._Stones)]
    assert len(stones) == 3 and all(len(s.states) == 9 and s.ring == 3 for s in stones)
    assert stones[-1].states == ["gem"] * 3 + ["dim"] * 6


@pytest.mark.parametrize("row_id, bad", [("spoilers", "sometimes"), ("connect_sentence_dial", 3),
                                          ("max_chars", "150"), ("sentence_length", ("a", 3))])
def test_a_hand_edited_value_raises_so_the_page_shows_the_default(qapp, row_id, bad):
    """B2: the page catches the raise and shows the row's default; nothing written by showing it."""
    row = catalog.ROW[row_id]
    with pytest.raises((ValueError, TypeError)):
        factory = {"spoilers": sent._spoilers, "connect_sentence_dial": sent._card_line, "max_chars": sent._max_chars,
                   "sentence_length": sent._length}[row_id]
        factory(row, bad, {}, None)


# --- the catalog's side ---------------------------------------------------------------------------------------------- #
def test_reading_is_a_preset_and_the_route_names_the_tiles(qapp):
    reading = catalog.source_value("reading")
    assert reading[LINES] == {"book": "more", "lightnovel": "more", "text": "more"} and reading[TICK] is False
    assert catalog.source_preset(reading, "ja") == "reading" == catalog.source_preset(reading, "zh")
    assert [S.SOURCE_PRESETS[p] for p, _l, _k in sent.T.FOCUS_TILES] == [l for _p, l, _k in sent.T.FOCUS_TILES]
    assert S.OPTIONS["spoilers"] == {"allowed": "Any", "next": "Next episode", "none": "None"}
    assert "reading" not in catalog.source_presets("ja") and "reading" in catalog.source_presets("ja", every=True)


# --- the review's (S7) ------------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("bad", [(30, 10), (-1, 20), ("20", 30), [1], 5])
def test_a_length_the_band_cant_show_raises_in_the_factory_and_in_set_value(qapp, bad):
    """B2: a reversed pair, a negative end, a text or a lone number — the page shows the default (never stored and
    painted: the band would raise on every paint)."""
    with pytest.raises(ValueError):
        sent._length(catalog.ROW["sentence_length"], bad, {}, None)
    with pytest.raises(ValueError):
        sent.LengthControl.__new__(sent.LengthControl)._clean(bad)


def test_a_held_arrow_writes_once_at_its_release_and_a_saved_end_past_80_stays_until_moved_below(qapp):
    band = sent._Band((14, 100))
    said = []
    band.changed.connect(said.append)
    QTest.keyPress(band, Qt.Key.Key_Right)                   # past the scale: kept (never pulled down to 80)
    QTest.keyRelease(band, Qt.Key.Key_Right)
    assert band.pair == [14, 100] and said == []
    band.pair = [14, 30]
    from PyQt6.QtGui import QKeyEvent
    from PyQt6.QtCore import QEvent
    for repeat in (False, True, True):
        band.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier,
                                     "", repeat))
    assert band.pair == [14, 33] and said == []
    band.keyReleaseEvent(QKeyEvent(QEvent.Type.KeyRelease, Qt.Key.Key_Right, Qt.KeyboardModifier.NoModifier))
    assert said == [(14, 33)]


def test_never_longer_than_takes_a_number_that_comes_later(qapp):
    cap = sent._max_chars(catalog.ROW["max_chars"], 150, {}, None)
    cap.set_value(212)
    assert cap.value() == 212 and cap.choice.value() == "own" and cap.field.value() == 212
    cap.set_value(300)
    assert cap.choice.value() == 300 and cap.field.isHidden()


def test_a_language_switch_reads_the_new_languages_lines_and_hides_the_japanese_tick(qapp, lines):
    page, _store = _page({"logic": {"sentence_sources": {"drama": "more"}}})
    focus = _control(page, "sentence_sources")
    length = _control(page, "sentence_length")
    assert wait_until(lambda: length.lines["short"].text() == JA["length"]["short"]["text"], 10)
    assert not focus.tick_row.isHidden()
    page.set_language("zh")
    zh = settings_examples.shipped("zh")
    assert wait_until(lambda: length.lines["short"].text() == zh["length"]["short"]["text"], 10)
    assert focus.tick_row.isHidden()
    page.close()


def test_your_own_picked_keeps_its_field_open_through_a_refresh_of_the_same_number(qapp):
    """S12 review: *Your own* picked writes nothing until a number is typed — a page refresh with the same cap (another
    key's write landing) never puts the preset back and closes the field under the learner."""
    cap = sent._max_chars(catalog.ROW["max_chars"], 150, {}, None)
    cap.choice.set_value("own")                         # (a press: the chips light it, then say so)
    cap.choice.changed.emit("own")
    assert cap.choice.value() == "own" and not cap.field.isHidden()
    cap.set_value(150)
    assert cap.choice.value() == "own" and not cap.field.isHidden()
    cap.set_value(300)                                  # a real change still lands
    assert cap.choice.value() == 300 and cap.field.isHidden()


def test_your_own_cap_is_never_below_the_top_of_short(qapp, lines):
    """S12 (the lead's ruling): *Your own* takes 20 at least — Short's longest — so a cap never leaves a word with no
    example but its own; a smaller number typed writes 20, and the catalog clamps any write the same."""
    assert sent.CAP_LEAST == sent.SIZES["short"][1] == 20
    page, store = _page({"logic": {"context": {"max_chars": 150}}})
    cap = _control(page, "max_chars")
    cap.choice.set_value("own")
    cap.choice.changed.emit("own")
    at = len(store.calls)
    cap.field.edit.setText("5")
    cap.field._commit()
    assert _written(store, at) == [{"logic.context.max_chars": 20}] and cap.field.value() == 20
    assert catalog.change(catalog.ROW["max_chars"], {}, "ja", 3)[0] == {"logic.context.max_chars": 20}
    page.close()
