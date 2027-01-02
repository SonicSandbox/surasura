"""CARDS-SAY (look A): an opened episode's pill and a Finished row draw the card's own sign beside the cards left to
study, as the closed row and Up Next do; the plain ✓ only where no card is left.

What a wrong answer costs: a ✓ beside *1* reads as done, where a card still waits. Every other pill stays as it was, and
no pill gets wider. Japanese and Chinese rows.
"""
import pytest
from PyQt6.QtCore import QRect
from PyQt6.QtGui import QImage, QPainter

from app.qt import rows
from app.services import view_rows as vr
from tests.qt.test_swap_pill_mark_alone import _painted_icons
from tests.test_view_rows import WORKS
from tests.test_view_rows_card_chip import _three_shows


def _status(left):
    return vr.Status("in_anki", str(left) if left else "", "", "ok")


def test_a_pill_with_cards_left_draws_the_card_sign_and_one_with_none_the_check(qapp, monkeypatch):
    assert _painted_icons(_status(1), monkeypatch) == ["anki"]
    assert _painted_icons(_status(24), monkeypatch) == ["anki"]
    assert _painted_icons(_status(0), monkeypatch) == ["check"]


@pytest.mark.parametrize("kind, label, drawn", [("mining", "Mining…", "mining"), ("waiting", "Waiting", "waiting"),
                                                ("mine_rest", "2/5 · Mine rest", "check"), ("mine", "Mine", "mine"),
                                                ("no_media", "No video", "no_media"), ("retry", "Try again", "mine")])
def test_every_other_pill_draws_what_it_drew(qapp, monkeypatch, kind, label, drawn):
    status = vr.Status(kind, label, "", "warn" if kind in ("no_media", "retry") else "dim")
    assert _painted_icons(status, monkeypatch) == [drawn]


def test_the_sign_takes_the_checks_room(qapp):
    """The pill's width is its number's: the sign is drawn where the ✓ was (13 px), never a wider pill."""
    other = vr.Status("mine_rest", "24", "", "ok")                     # a pill of the same words that keeps its ✓
    assert rows.pill_size(_status(24)) == rows.pill_size(other)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_closed_row_up_next_the_episodes_and_finished_draw_one_sign(qapp, monkeypatch, language):
    WORKS.clear()
    answers = {1: (1, 10), 2: (0, 4), 3: (24, 2), (1, 2, 3): (25, 16), 4: (0, 5), 5: (0, 1), (4, 5): (0, 6), 6: (3, 1),
               7: (4, 2), 8: (1, 2), (7, 8): (5, 3)}
    view = vr.build(_three_shows(language, finished=True), WORKS, {}, cards=dict.fromkeys(range(1, 9), 2),
                    elsewhere=answers, language=language)
    lst = rows.RowsView("Current")
    drawn, real = [], rows.icon
    monkeypatch.setattr(rows, "icon", lambda p, kind, *a, **k: (kind in ("anki", "check") and drawn.append(kind),
                                                                real(p, kind, *a, **k)))
    image = QImage(1100, 200, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(0)
    p = QPainter(image)

    def painted(draw):
        drawn.clear()
        draw()
        return list(drawn)
    try:
        d, box = lst.delegate, QRect(0, 0, 1100, 40)
        hero, second, third = view.rows
        for row, sign in ((hero, "anki"), (second, "check"), (third, "anki")):      # the closed row's and Up Next's
            assert painted(lambda: d._paint_stat(p, row.status, QRect(900, 0, 60, 40), 20, 1.0)) == [sign]
        assert [painted(lambda: d._paint_episode(p, box, e, 1.0)) for e in hero.episodes] == [["anki"], ["check"], ["anki"]]
        fin = view.finished[0].rows[0]
        assert painted(lambda: d._paint_row(p, rows.FINISHED, fin, QRect(0, 0, 1100, 60), False, 1.0)) == ["anki"]
    finally:
        p.end()
        lst.deleteLater()
        WORKS.clear()


def test_the_windows_library_gives_its_counter_the_numbers_its_rows_show(qapp):
    from app.qt import shell
    from app.services import settings as settings_service
    reader, writer = shell.library_for("ja", settings_service.SettingsService())
    try:
        assert reader.chips.new_words == reader.numbers.new_words
    finally:
        reader.stop()
        writer.opener.close()
