"""UNDO-AGAIN, Anki's side: which refused Undo is worth a second press, and an Undo's tags with the card open in Anki's
Browser.

What a wrong answer would cost: a press that can only fail offered for ever, or one that would work never offered; a
card back on its old sentence that is still tagged as swapped, or has lost its own sentence's tag, so the next swap's
Undo leaves that tag for good.

The Browser is a stand-in that does what the real one did 8 times of 8 on a test profile (2027-01-01): at the start of
every write its editor reads the open note, and a moment after the last one it saves the note with the tags it read.
"""
import pytest

from app import anki_connect, locks
from app.connect import runfile, sentence_audio as sa, swap, tidy
from tests.connect.test_card_undo_true import _kept_in, _press, door, notes, owed  # noqa: F401  (fixtures)
from tests.connect.test_full_swap import CASES, _swapped, ledger  # noqa: F401

LANGS = pytest.mark.parametrize("lang", ["ja", "zh"])
OLD, NEW = runfile.SENTENCE_PREFIX + "Toshokan::S01E02", runfile.SENTENCE_PREFIX + "Toshokan::S01E05"


def _raise(error):
    def act(*_a, **_k):
        raise error
    return act


@LANGS
@pytest.mark.parametrize("error, why", [
    (tidy.Refused(sa.NOT_APPLIED), sa.NOT_APPLIED),
    (tidy.Reviewing(), anki_connect.REVIEWING),
    (sa.Reviewing(), anki_connect.REVIEWING),           # the in-place swap's: it got past, and the window said nothing why
    (anki_connect.AnkiError("closed"), "Anki didn't answer (closed)."),
])
def test_an_undo_refused_for_now_says_it_can_be_pressed_again(ledger, lang, monkeypatch, tmp_path, owed, error, why):
    _kept_in(tmp_path, monkeypatch)
    anki, _first, row = _swapped(ledger, lang, tmp_path, monkeypatch)
    monkeypatch.setattr(swap, "undo", _raise(error))
    assert _press(anki, lang, row, monkeypatch) == {"why": why, "again": True}


@LANGS
def test_an_undo_while_anki_is_written_can_be_pressed_again_and_a_changed_card_never(ledger, lang, monkeypatch,
                                                                                     tmp_path, owed):
    _kept_in(tmp_path, monkeypatch)
    anki, _first, row = _swapped(ledger, lang, tmp_path, monkeypatch)
    monkeypatch.setattr(swap, "undo", _raise(locks.Busy("anki-writer", None)))
    assert _press(anki, lang, row, monkeypatch)["again"] is True
    for why in (swap.CHANGED, swap.TOO_OLD, swap.ALREADY, swap.KEPT):
        monkeypatch.setattr(swap, "undo", _raise(tidy.Refused(why)))
        assert _press(anki, lang, row, monkeypatch) == {"why": why}


class Browser:
    """Anki's Browser with note `n` open, over the stand-in's door."""

    def __init__(self, door, n, monkeypatch):
        self.door, self.n, self.read = door, n, None
        for name in ("_updateNoteFields", "_addTags", "_removeTags"):
            monkeypatch.setattr(door, name, self._first(getattr(door, name)))

    def _first(self, write):
        def act(**p):
            self.read = list(self.door.notes[self.n]["tags"])
            return write(**p)
        return act

    def saves(self):
        self.door.notes[self.n]["tags"] = self.read


@LANGS
@pytest.mark.parametrize("extra, was", [((NEW,), [OLD]), ((), [])])
def test_an_undos_tags_stay_as_it_left_them_with_the_card_open_in_ankis_browser(door, notes, ledger, lang, monkeypatch,
                                                                                extra, was):
    _word, old, new = CASES[lang]
    door.add(900, Sentence=old)
    door.notes[900]["tags"] = list(was)
    got = sa.replace(notes, ledger, 900, {"Sentence": new}, {"Sentence": old}, tag=swap.SWAP_TAG, extra=extra,
                     drop=(runfile.SENTENCE_PREFIX,))
    assert swap.SWAP_TAG in door.notes[900]["tags"]
    browser = Browser(door, 900, monkeypatch)
    assert sa.undo(notes, ledger, got["id"])["emptied"] == [900]
    browser.saves()
    assert door.notes[900]["tags"] == was and door.notes[900]["fields"]["Sentence"] == old
