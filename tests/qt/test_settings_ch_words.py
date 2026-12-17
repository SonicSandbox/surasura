"""The *Your words* chapters (the Settings revamp, S5): Known words' picture, Level's own control, One word's passage.

What a wrong answer would cost:
- a known count that disagrees with the route stone's, or a head start counted twice (a word both Anki and a list
  hold);
- a level whose % or *every N h* belong to another band than the one the gem sits in, or the hours said twice (box
  and line);
- a passage whose marks don't follow the switches, or another language's passage under this one's switches.
"""
import json
import os

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication

from app.qt import settings_catalog as catalog
from app.qt import settings_ch_words as words
from app.qt import settings_controls as sc
from app.qt import settings_live
from app.qt import settings_page as sp
from tests.qt.test_settings_page import ALL_ON, make_page
from tests.qt.conftest import wait_until

# r7's passage, cut as the shipped file holds it: (line, start, end, kind)
PASSAGE = {"format": 1, "language": "ja",
           "lines": [{"text": "立川さんが駅で待ってるって。", "song": False},
                     {"text": "先生の話を聞いて、やっと腑に落ちた。", "song": False},
                     {"text": "夜明けの風が背中を押す", "song": True}],
           "cuts": {}}
_BASE = [[0, 5, 6, "word"], [0, 7, 9, "word"], [1, 0, 2, "word"], [1, 3, 4, "word"], [1, 5, 7, "word"],
         [1, 9, 12, "word"]]


def _cut(names, phrases, songs):
    spans = list(_BASE)
    if not names:
        spans.append([0, 0, 2, "word"])                                   # 立川 learnt
    spans += [[1, 12, 17, "phrase"]] if phrases else [[1, 12, 13, "word"], [1, 14, 16, "word"]]   # 腑に落ちた / 腑 + 落ち
    if songs:
        spans += [[2, 0, 2, "word"], [2, 3, 4, "word"], [2, 5, 7, "word"], [2, 8, 9, "word"]]
    return {"spans": sorted(spans), "count": len(spans)}


for _n in (0, 1):
    for _p in (0, 1):
        for _s in (0, 1):
            PASSAGE["cuts"][f"{_n}{_p}{_s}"] = _cut(_n, _p, _s)


def _known(root_files, language, entries):
    """A KnownWord.json of `entries` ((dictForm, source)) where `anki_sync` reads it."""
    from app import anki_sync
    path = anki_sync._known_path(language)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    words_ = [{"dictForm": w, "knownStatus": "KNOWN", "language": language, "source": source} for w, source in entries]
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"exportDate": "2026-12-16", "words": words_}, f, ensure_ascii=False)


# --- the reads ------------------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("language, anki, lists", [
    ("ja", ["出来る", "家族", "懐かしい"], [("宿題", "List"), ("猶予", "Jiten API"), ("家族", "List"), ("盲点", "Surasura")]),
    ("zh", ["夜市", "朋友"], [("小吃", "List"), ("朋友", "Jiten API")]),
])
def test_the_known_split_counts_each_word_once_and_a_word_anki_holds_on_ankis_side(language, anki, lists):
    """家族 / 朋友 are in Anki and a list: counted once, as Anki's — the head start is only what the list added."""
    _known(None, language, [(w, "AnkiConnect") for w in anki] + lists)
    total, listed = words.read_known_split(language)
    from app import anki_sync
    assert total == anki_sync.count_known(language)              # the route stone's count
    assert listed == len({w for w, _s in lists} - set(anki))


def test_the_known_split_of_no_file_is_nothing():
    assert words.read_known_split("ja") == (0, 0)


def test_band_words_name_the_commonest_word_each_band_adds_and_none_where_a_band_adds_none():
    """Bands grow rarer: each stop's word sits under the commoner band's floor and at its own; a band that adds no word
    shows none (never the commoner band's again); a phrase row's name shows its words."""
    from app import word_selection
    total = 2_000_000
    floors = [word_selection.band_floor_count(b, total) for b in word_selection.BANDS_ORDER]
    unknown = [("出来る|動詞", floors[0] + 50), ("家族|名詞", floors[0]), ("腑に落ちる", floors[1]),
               ("猶予|名詞", floors[2] + 1)]
    found = settings_live.band_words({"total_tokens": total, "unknown": unknown})
    assert found[word_selection.BANDS_ORDER[0]] == "出来る"
    assert found[word_selection.BANDS_ORDER[1]] == "腑に落ちる"
    assert found[word_selection.BANDS_ORDER[2]] == "猶予"
    assert found[word_selection.BANDS_ORDER[3]] is None
    assert settings_live.band_words({"total_tokens": 0, "unknown": []}) == {b: None for b in word_selection.BANDS_ORDER}


def test_the_cut_key_reads_the_three_switches_and_chinese_never_has_idioms():
    on = {"logic": {"ignore_names": True, "phrase_rows": True, "count_song_lyrics": False}}
    assert words.cut_key(on, "ja") == "110" and words.cut_key(on, "zh") == "100"


# --- on the page ---------------------------------------------------------------------------------------------------- #
def _page(monkeypatch, data, language="ja"):
    monkeypatch.setitem(words._passages, language, PASSAGE if language == "ja" else None)
    page, store = make_page(dict(ALL_ON, **data), language, wait=False)
    words.attach(page)               # (before the build, as `attach_later` runs it: the controls are its)
    assert wait_until(lambda: page.built, 20)
    QApplication.processEvents()
    return page, store


def test_level_draws_its_whole_picture_through_the_registry_and_says_every_n_hours_once(qapp, monkeypatch):
    """The level row's control is Level's own: the words over the stops, the % under each, the box (% · every N h ·
    words); the row's own line says nothing then (the hours once). Its picture row stays hidden."""
    page, store = _page(monkeypatch, {"logic": {"selection": {"band": "rare", "auto": False}},
                                      "strategy_by_language": {"ja": "freq"}})      # the level picks (not Coverage %)
    level = page.row("level").controls[0]
    assert isinstance(level, words.LevelControl) and level.value() == "rare"
    assert page.row("level_picture") is None or not page.row("level_picture").isVisible()
    bands = [key for key, _name in level.bands]
    previews = {b: {"word_count": 100 * (i + 1), "coverage_percent": 50.0 + 7 * i, "hours_between": 34.0,
                    "word": w} for i, (b, w) in enumerate(zip(bands, ["出来る", "家族", "懐かしい", "宿題", "猶予",
                                                                       "盲点", "朴訥"]))}
    page.live.facts.update(previews=previews, auto=False, band="rare", choice=("freq", None))
    page.live._paint_level()
    i = bands.index("rare")
    assert [label.text() for label in level.words.labels][:2] == ["出来る", "家族"]
    assert level.percents.labels[i].text() == f"{50.0 + 7 * i:.1f} %"
    assert [f.text() for f, _c in level.figures] == [f"{50.0 + 7 * i:.1f} %", "every 34 h", f"{100 * (i + 1):,}"]
    assert page.row("level").help.text() == "" and not level.box.isHidden()
    calls = len(store.calls)
    level.slider.set_value(bands[0])                          # the gem dropped in the commonest chamber
    level.slider.changed.emit(bands[0])
    assert store.calls[calls:][0][0] == {"logic.selection.band": bands[0]}
    assert level.figures[2][0].text() == "100"
    page.close()


def test_level_with_no_library_says_so_and_with_coverage_picking_its_box_hides(qapp, monkeypatch):
    page, _store = _page(monkeypatch, {"logic": {"selection": {"band": "rare", "auto": False}}})
    level = page.row("level").controls[0]
    level.set_previews(None, answered=False)          # no read answered yet: never "add something" before it
    assert level.box.isHidden() and level.empty.isHidden()
    level.set_previews(None)
    assert level.box.isHidden() and not level.empty.isHidden()
    level.set_previews({"rare": {"word_count": 5, "coverage_percent": 90.0}}, freq=False)
    assert level.box.isHidden() and level.empty.isHidden()
    page.close()


def test_one_words_switches_are_pairs_and_the_passage_follows_them(qapp, monkeypatch):
    """Names Learn | Skip, Idioms One word | Their parts, Songs Learn | Skip: a choice writes the row's key, and the
    passage above shows that cut — 腑に落ちた one mark or two, the song line marked or faint, the count with it."""
    page, store = _page(monkeypatch, {"logic": {"ignore_names": True, "phrase_rows": True,
                                                "count_song_lyrics": False}})
    picture = page.ch_words[1]
    names = page.row("ignore_names").controls[0]
    assert isinstance(names, sc.Tablets) and names.value() is True
    assert picture.key == ("ja", "110") and picture.count.text().startswith(f"<b>{PASSAGE['cuts']['110']['count']}</b>")
    assert picture.text.text().count("text-decoration:underline") == PASSAGE["cuts"]["110"]["count"]
    store.outside({"logic.phrase_rows": False, "logic.count_song_lyrics": True})
    QApplication.processEvents()
    assert picture.key == ("ja", "101")
    assert picture.text.text().count("text-decoration:underline") == PASSAGE["cuts"]["101"]["count"]
    page.close()


def test_a_language_with_no_passage_hides_the_box_and_known_words_shows_its_count(qapp, monkeypatch):
    """Chinese here has no passage (the box hides); Known words reads 小吃 as the list's head start."""
    _known(None, "zh", [("夜市", "AnkiConnect"), ("小吃", "List")])
    page, _store = _page(monkeypatch, {}, "zh")
    known, picture = page.ch_words
    assert picture.box.isHidden()
    assert wait_until(lambda: known.numbers is not None, 10)
    assert known.count.text() == "2" and known.bar.parts == (1, 1)
    assert "1" in known.anki_line.text() and "1" in known.list_line.text()
    page.close()


def test_the_words_pictures_are_filled_by_this_file_and_start_from_a_list_shows_on_either_road():
    for row_id in ("know_picture", "level_picture", "words_picture"):
        assert catalog.FILLED_BY[row_id] == "app.qt.settings_ch_words"
    row = catalog.ROW["known_import"]
    assert row.label == "Start from a list"
    assert catalog.ROW["know_picture"].when({}, "ja", frozenset())
    assert not catalog.ROW["level_picture"].when({}, "ja", frozenset())
    assert sp.CONTROLS.get("level") is None          # registered by `attach` only (the suite's fixture resets it)
