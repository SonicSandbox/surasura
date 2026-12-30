"""An answer that comes while its pop-up card still opens. A card is hidden until its opening ends (about 0.2 s:
`motion.open_overlay`), so one that asks only `isVisible()` drops what comes sooner, and nothing asks again.

What a wrong answer would cost a learner: Finished's *What if I added it back?* saying "— new words · — known" for good
on a title's second press; a word Still learning shown as known on the kept word card; or, let through too freely, one
title's numbers on another's card.
"""
import threading

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest
from PyQt6.QtWidgets import QApplication

from app import settings_manager
from app.qt import finished, motion, strings
from tests.fixtures import window_seed
from tests.qt.conftest import wait_until
from tests.qt.test_drag import open_window, settle, world  # noqa: F401 (world: a fixture)
from tests.qt.test_finished import FakeEstimator, FinWriter, _answer, finished_rows
from tests.qt.test_motion import clock  # noqa: F401 (a fixture: the motion on, moved by the test)
from tests.qt.test_word_peek import (ANKI_JA, ANKI_ZH, NEW, Marks, _anki, _new_part, _pair, _word_item,  # noqa: F401
                                     peek)


@pytest.fixture
def fin(qapp):
    """Finished shown on a library of `language`, its *What if* asked of a recording estimator."""
    made = []

    def make(language):
        seed = window_seed.build(language=language)
        settings_manager.save_keys({"target_language": language})      # the window's language is its library's (P0)
        win, services = open_window(qapp, seed, FinWriter(seed.library, apply=False))
        made.append((win, services))
        win.finished.estimator = FakeEstimator()
        win.show_tab("finished")
        page = win.page_widgets["finished"]
        assert wait_until(lambda: page.view_model is not None and page.view_model.finished, 10)
        settle()
        return win, win.finished.estimator
    yield make
    for win, services in made:
        win.close()
        services.shutdown(0.5)


# --- What if I added it back? --------------------------------------------------------------------------------------- #
# Real words, one list a language: what an added title would bring
NEW_WORDS = {"ja": [("海辺", "うみべ"), ("図書室", "としょしつ"), ("灯台", "とうだい")],
             "zh": [("海边", "hǎi biān"), ("图书馆", "tú shū guǎn"), ("灯塔", "dēng tǎ")]}


def _answer_all(est, since, words):
    """Every file asked since `since` answered, the first with `words`, and the answers brought to the window."""
    asked = range(since, len(est.asked))
    threads = [threading.Thread(target=est.asked[k][2], args=(_answer(words if k == since else [], 90, 100),),
                                daemon=True) for k in asked]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)
    settle()
    return len(est.asked)


def _whole(card):
    """The card is as tall as what it says needs (never cut)."""
    lay = card.layout()
    lay.activate()
    return card.height() >= lay.totalHeightForWidth(card.width())


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_what_if_shows_its_numbers_on_every_press_also_when_they_come_while_it_opens(fin, clock, language):
    # Why: a title's second answer is kept, so it comes sooner than the card's opening ends (about 0.2 s, the card still
    # hidden): it was dropped, and the card said "— new words · — known" for good
    win, est = fin(language)
    fa, card = win.finished, win.finished.card
    row = finished_rows(win)[0][1]
    words = NEW_WORDS[language]
    dash = strings.WHATIF_LINE.format(n="—", pct="—")
    said = strings.WHATIF_LINE.format(n="3", pct=strings.WHATIF_PCT.format(pct=90))
    since = 0
    for while_opening in (False, True, True):
        fa.what_if(row)
        assert motion.opening_of(card) is not None and not card.isVisible() and card.line.text() == dash
        clock.advance(48 if while_opening else 600)
        assert (motion.opening_of(card) is not None) == while_opening
        since = _answer_all(est, since, words)
        assert (motion.opening_of(card) is not None) == while_opening          # an answer never cuts the opening short
        clock.advance(600)
        assert card.isVisible() and card.line.text() == said
        assert card.words.text() == strings.WHATIF_WORDS.format(words=" · ".join(finished.word_text(*w) for w in words))
        assert _whole(card)
        card.close()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_what_if_an_answer_while_it_opens_never_lands_on_another_title(fin, clock, language):
    win, est = fin(language)
    fa, card = win.finished, win.finished.card
    a, b = finished_rows(win)[0][1], finished_rows(win)[1][1]
    dash = strings.WHATIF_LINE.format(n="—", pct="—")
    fa.what_if(a)
    of_a = len(est.asked)
    fa.what_if(b)                                                              # the card still opening
    assert motion.opening_of(card) is not None and card.row.key == b.key
    for k in range(of_a):
        est.answer(k, _answer(NEW_WORDS[language], 1, 100))
    settle(120)
    assert motion.opening_of(card) is not None and card.line.text() == dash
    clock.advance(600)
    assert card.isVisible() and card.line.text() == dash
    _answer_all(est, of_a, NEW_WORDS[language][:1])
    assert card.line.text() == strings.WHATIF_LINE.format(n="1", pct=strings.WHATIF_PCT.format(pct=90))


@pytest.mark.parametrize("opened", [False, True], ids=["closed while it opens", "closed once open"])
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_what_if_an_answer_after_its_card_closed_changes_and_shows_nothing(fin, clock, language, opened):
    win, est = fin(language)
    fa, card = win.finished, win.finished.card
    fa.what_if(finished_rows(win)[0][1])
    clock.advance(600 if opened else 48)
    assert card.isVisible() == opened
    card.close()
    _answer_all(est, 0, NEW_WORDS[language])
    clock.advance(600)
    assert not card.isVisible() and motion.opening_of(card) is None
    assert card.line.text() == strings.WHATIF_LINE.format(n="—", pct="—") and card.words.text() == ""


# --- the kept word card -------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("closed", [False, True], ids=["kept open", "closed while it opens"])
@pytest.mark.parametrize("words", [ANKI_JA, ANKI_ZH], ids=["ja", "zh"])
def test_a_kept_cards_in_anki_words_read_while_it_opens_show_what_they_are(peek, clock, words, closed):
    # Why: the read is asked once a keep and mostly answered before the card's opening ends (the card still hidden): it
    # was dropped, and a word Still learning showed its ✓ lit until the card was opened again
    win, lst, i, provider = peek
    provider.kw = dict(new=list(NEW), anki=_anki(words))
    go, asked = threading.Event(), []

    def read(ws):
        go.wait(5)
        asked.append(list(ws))
        return {words[2]: "learning"}
    win.words.states = lambda ws: lambda: read(ws)
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=_new_part(lst, i)[1].center())
    card = win.words.card
    assert card.kept and motion.opening_of(card) is not None and not card.isVisible()
    if closed:
        card.close()
    go.set()
    assert wait_until(lambda: asked, 3) and win.words._writes.idle(5)
    for _ in range(5):
        QApplication.processEvents()
    clock.advance(600)
    if closed:
        assert not card.isVisible() and card.anki_states == {}
        return
    assert card.isVisible() and card.anki_states == {words[2]: "learning"}
    assert card.lit(_word_item(card, words[2]).word) is None
    assert card.lit(_word_item(card, words[1]).word) == "known"


@pytest.mark.parametrize("words", [ANKI_JA, ANKI_ZH], ids=["ja", "zh"])
def test_a_mark_saved_while_its_card_opens_again_has_the_cards_words_asked_again(peek, clock, words):
    # Why: ✓ then ✕ then the card opened again at once: its words were asked before the mark was saved, and the mark's
    # answer, come while the card opened, asked nothing — the counts stayed the old ones
    win, lst, i, provider = peek
    provider.kw = dict(new=list(NEW), anki=_anki(words))
    marks, go = Marks(), threading.Event()

    def mark(pairs):
        go.wait(5)
        return marks.write(pairs)
    win.words.mark, win.words.undo = lambda pairs: lambda: mark(pairs), marks.undo
    at = _new_part(lst, i)[1].center()
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=at)
    clock.advance(600)
    card = win.words.card
    card.clicked(_pair(card, _word_item(card, NEW[0]), "known"))
    card.close()
    QTest.mouseClick(lst.viewport(), Qt.MouseButton.LeftButton, pos=at)
    assert motion.opening_of(card) is not None and not card.isVisible()
    before = len(provider.asked)
    go.set()
    assert win.words._writes.idle(5) and wait_until(lambda: len(provider.asked) == before + 1, 3)
    assert motion.opening_of(card) is not None
