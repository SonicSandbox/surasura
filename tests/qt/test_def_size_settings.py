"""*Meaning size* on Settings › Journey page (DEF-SIZE, Sonic 2026-12-19; PROVISIONAL): its row beside *Word size* and
*Sentence size*, its pick written as one key, and the chapter's picture drawing the sample's meaning at that size —
ja + zh — while the picture's height never moves (a pick never moves the page).

What a wrong answer would cost: a row that writes another key; a picture that grows and pushes the rows down at each
pick; the picture's meaning drawn at today's size while the journey shows another.
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtGui import QFontMetricsF
from PyQt6.QtWidgets import QApplication

from app.qt import settings_ch_shelf as shelf
from app.qt import settings_controls as sc
from app.services import journey_settings as J
from tests.qt.test_settings_page import change
from tests.qt.test_settings_shelf import _shelf

KEY = J.MEANING_SIZE


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_row_shows_the_step_the_page_reads_and_a_pick_writes_only_its_key(qapp, language):
    page, store, _chapters = _shelf({KEY: 120}, language)               # a hand-edited 120: the page reads 115
    view = page.rows["journey_meaning_size"]
    assert view.isVisibleTo(page)                                       # in sight, beside the other two sizes
    control = view.controls[0]
    assert isinstance(control, sc.Select) and control.value() == 115
    assert [v for v, _label, _tip in control._options] == list(J.MEANING_SIZES)
    store.calls.clear()
    change(control, 175)
    assert [changes for changes, _u in store.calls] == [{KEY: 175}]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_picture_draws_the_meaning_at_the_meaning_size_and_its_height_holds(qapp, language):
    page, store, chapters = _shelf({}, language)
    word = chapters.word
    assert word.look[KEY] == 100 and word.look["language"] == language
    base = word._meaning_font().pointSizeF()
    heights, sizes = set(), []
    for step in J.MEANING_SIZES:
        store.outside({KEY: step})                                      # a write from either side lands in the picture
        QApplication.processEvents()
        assert word.look[KEY] == step
        sizes.append(word._meaning_font().pointSizeF())
        heights.add(word.sizeHint().height())
    assert len(heights) == 1                                            # always its largest: the page holds still
    assert sizes == sorted(sizes) and sizes[1] == pytest.approx(base)   # bigger each step; 100 % is today's
    assert sizes[-1] == pytest.approx(2 * base) and sizes[0] == pytest.approx(0.9 * base)
    # the largest look (every size at its top, the source named) fits inside that height, with room under its last line
    def room(step):                                                     # the room left under the last line drawn
        word.set_look(dict(word.look, journey_word_size="l", journey_sentence_size="l", source_display="icon_name",
                           **{KEY: step}))
        word.resize(word.sizeHint())
        word.grab()
        assert 0 < word.bottom <= word.sizeHint().height() - 10
        return word.sizeHint().height() - word.bottom
    # the height is the 200 % one: at the largest meaning the room under the last line is still the paint's 22f
    assert room(max(J.MEANING_SIZES)) >= 22 * shelf._f() - 1 and room(100) > room(max(J.MEANING_SIZES))
    # and the meaning line is that size's line: taller at 200 % than at 100 %
    tall = QFontMetricsF(word._meaning_font(200)).height()
    assert tall > QFontMetricsF(word._meaning_font(100)).height()


def test_a_garbage_meaning_size_draws_todays_size(qapp):
    _page, _store, chapters = _shelf({KEY: "enormous"}, "ja")
    word = chapters.word
    assert word.look[KEY] == 100
    assert word._meaning_font().pointSizeF() == pytest.approx(word._meaning_font(100).pointSizeF())
    assert KEY in shelf.JOURNEY_KEYS
