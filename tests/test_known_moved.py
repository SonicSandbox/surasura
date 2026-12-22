"""SYNC-PLUS-N: the number a sync says is how far the known-words count moved, by the count the window shows.

Why: a sync said "+35 words" while the count beside it went up by 14: it counted the rows it wrote, a card's sentence
among them, and words a sentence had already made known. One figure (`anki_sync.known_figure`), read before and after.
A fall and "nothing moved" have words of their own. Until something else changes the known words, the number follows the
count: a new sentence's own words come in when they are read, a moment after the sync.

The walk and its cards are test_known_one_figure.py's (real sentences, the fake AnkiConnect, the test root).
"""
from unittest import mock

import pytest

from app import anki_sync
from app import anki_window as AW
from tests.test_known_count import _recount
from tests.test_known_follow import MarkedCollection
from tests.test_known_one_figure import CARDS, _collection, _new_window, _path, _sync

BOTH = pytest.mark.parametrize("language", ["ja", "zh"])


@BOTH
def test_a_sync_says_how_far_the_count_moved_everywhere(language):
    first, later, marked = CARDS[language]
    anki = _collection(first)
    auto = _new_window(language)
    result = _sync(anki, language, auto)
    assert result.added == 2 * len(first) and result.moved == len(first), "a card is one word, not two rows"
    assert auto.state().moved == AW.known_view(language).moved == len(first)
    _recount(language, _path(language))                             # its sentences read: the count goes on up ...
    auto.known_changed()
    assert auto.worker.idle(5)
    total = anki_sync.count_known(language)
    assert auto.state().moved == AW.known_view(language).moved == total > len(first), "... and the number with it"

    result = _sync(anki, language, auto)
    assert result.moved == 0 == auto.state().moved == AW.known_view(language).moved

    anki.add(later[0], fields=[("Expression", later[0]), ("Sentence", later[1])])
    result = _sync(anki, language, auto)                            # a word a sentence had already made known
    assert result.added == 2 and result.moved == 0
    assert result.total_known == total

    from app.services import word_marks
    assert word_marks.apply(language, [(marked, "known")]).done     # a mark by hand is no sync's
    auto.known_changed()
    assert auto.worker.idle(5)
    assert auto.state().moved is None and AW.known_view(language).moved is None
    auto.close()


@BOTH
def test_a_suspended_cards_words_going_out_is_a_fall(language):
    first, later, _marked = CARDS[language]
    fake = MarkedCollection()
    for word, line in first:
        fake.card(word, line)
    note = fake.card(*later)
    _sync(fake, language)
    before = anki_sync.count_known(language)
    fake.note(note)["suspended"] = True
    result = _sync(fake, language)
    assert result.withdrawn == 2 and result.moved == -1 == anki_sync.count_known(language) - before
    assert AW.known_view(language).moved == -1


def test_words_known_from_anki_are_in_the_number_and_the_last_line_agrees(monkeypatch):
    first, _later, _marked = CARDS["ja"]

    def signal(language, url, decks, fields, settings, known=None):
        data, words = known.read()
        known.write(dict(data, words=words + [{"dictForm": "冒険", "knownStatus": "KNOWN", "hasCard": 1}]))
        return {"marked": ["冒険"], "offered": 0}
    monkeypatch.setattr(anki_sync, "read_known_signal", signal)
    result = _sync(_collection(first), "ja")
    assert result.moved == len(first) + 1 == AW.known_view("ja").moved


def test_a_swap_taken_back_and_a_mark_by_hand_meanwhile(monkeypatch):
    # Why: the review loop makes a word known again without calling it new: the total beside it was the one before. A
    # word marked by hand while Anki was read is no sync's: no number once the sync's end is past.
    first, _later, marked = CARDS["ja"]
    from app.services import word_marks

    def signal(language, url, decks, fields, settings, known=None):
        data, words = known.read()
        known.write(dict(data, words=words + [{"dictForm": "準備", "knownStatus": "KNOWN", "hasCard": 1}]))
        return {"marked": [], "offered": 0}
    monkeypatch.setattr(anki_sync, "read_known_signal", signal)
    result = _sync(_collection(first), "ja")
    assert result.total_known == len(first) + 1 == anki_sync.count_known("ja")
    assert result.moved == len(first) + 1 == AW.known_view("ja").moved

    monkeypatch.setattr(anki_sync, "read_known_signal", lambda *a, **k: None)
    monkeypatch.setattr(anki_sync, "sync_backlog", lambda *a: word_marks.apply("ja", [(marked, "known")]))
    _sync(_collection(first), "ja")
    assert AW.known_view("ja").moved is None


def test_a_failed_sync_and_another_languages_say_no_number():
    first, _later, _marked = CARDS["ja"]
    auto = _new_window("ja")
    result = _sync(_collection(first), "ja", auto)
    assert auto.state().moved == len(first)
    zh = _sync(_collection(CARDS["zh"][0]), "zh")
    auto.anki_synced(zh, "zh")
    assert auto.worker.idle(5)
    assert auto.state().moved is None
    closed = _collection(first)
    closed.offline = True
    with mock.patch("urllib.request.urlopen", closed):
        result, _signal = anki_sync.sync_all("ja", "http://127.0.0.1:8765", ["TheBank"], ["Expression"], {})
    assert result.error and result.moved is None
    auto.close()


def test_a_state_from_before_says_the_time_alone():
    # Why: its number counted rows: shown once more after the update it would still be wrong.
    first, _later, _marked = CARDS["ja"]
    _sync(_collection(first), "ja")
    state = anki_sync.load_state("ja")
    for key in ("moved_from", "moved_sig"):
        state.pop(key)
    anki_sync._save_state("ja", state)
    view = AW.known_view("ja")
    assert view.last_sync and view.moved is None


@pytest.mark.parametrize("n, says", [(14, "+14 words"), (1, "+1 word"), (0, "no change"), (-1, "−1 word"),
                                     (-1200, "−1,200 words"), (None, "")])
def test_a_rise_a_fall_and_nothing_have_their_own_words(n, says):
    from app.anki_sync_gui import _moved
    from app.qt import strings
    assert strings.moved_words(n) == _moved(n) == says
