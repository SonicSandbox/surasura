"""The word card's *Undo* of a batch while the journey's page, in the browser, lands a mark on one of its words.

The card, its writer and the word lists are real, and so is the page's route into Surasura. What a wrong answer would
cost a learner: an Ignore pressed on the journey undone by the batch's Undo, or a card showing what isn't saved.
"""
import threading
import time

import pytest

pytest.importorskip("PyQt6")
from app import anki_sync
from app.services import word_marks
from tests.qt.conftest import wait_until
from tests.qt.test_drag import world  # noqa: F401 (a fixture)
from tests.qt.test_word_peek import (BATCH, _batch, _fresh, _open_on, _settled, listed,  # noqa: F401 (fixtures)
                                     peek)
from tests.test_journey_queue_lands import _call


def _waited(language, word, at):
    """A ⊘ pressed on the page at `at` (ms), sent from its queue now."""
    return _call("words/mark", {"marks": [{"word": word, "mark": "ignore", "was": "known", "at": at}]}, language)


def _later():
    """The clock in ms, a millisecond on from every write before (a press is older or newer, never the same instant)."""
    then = int(time.time() * 1000)
    while int(time.time() * 1000) <= then + 1:
        time.sleep(0.001)
    return int(time.time() * 1000)


@pytest.mark.parametrize("first", ["the mark", "the undo", "both at once"])
def test_a_batch_undone_while_the_journeys_queue_marks_one_of_its_words(listed, first, monkeypatch):  # noqa: F811
    win, card, (row, _second), saved, language = listed
    a, b, c = BATCH[language]
    for _round in range(6 if first == "both at once" else 1):
        word_marks._CHANGED.clear()
        _open_on(win, row)
        _batch(win, card)
        at, answer = _later(), {}                               # (the press is after the batch)
        land = threading.Thread(target=lambda: answer.update(_waited(language, b, at)))
        if first == "the mark":
            land.start(), land.join(20)
            card.all_known.click()
        elif first == "the undo":
            _later()
            card.all_known.click()
            _settled(win)
            land.start(), land.join(20)
        else:                                                   # a sync holds the known words: both wait for it
            held, refused = anki_sync.hold_known_words(language, "a sync")
            assert refused is None
            asked, hold = [], anki_sync.hold_known_words
            with monkeypatch.context() as m:
                m.setattr(anki_sync, "hold_known_words", lambda *args, **kw: asked.append(args) or hold(*args, **kw))
                try:
                    card.all_known.click()
                    land.start()
                    assert wait_until(lambda: len(asked) == 2, 10)
                    assert land.is_alive() and set(saved()[w] for w in (a, b, c)) == {"known"}
                finally:
                    held.release()
            land.join(20)
        _settled(win)
        assert wait_until(lambda: card.all_done is None, 5) and _fresh(card)
        now = saved()
        assert (now[a], now[c]) == (None, None), "the batch is taken back"
        # the page is told the truth of its press: kept, or older than what Surasura did since (it draws what is saved)
        assert (now[b], answer["stale"]) in (("ignore", []), (None, [b])), (now[b], answer)
        if first == "the mark":
            assert now[b] == "ignore" and card.marked == {b: "ignore"}
        card.close()
        word_marks.apply(language, [(w, None) for w in (a, b, c)])
