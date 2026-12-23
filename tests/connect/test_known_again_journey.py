"""KNOWN-AGAIN-JOURNEY: a card changed with ⇄ on the journey page counts its new sentence at its next review, as one
swapped by a flag does — through the real press: the page's door, Connect's look, its job's write, then the known sync.

Why: the sync read "which cards were swapped in place" from the swap queue, and a press on the journey has no entry
there (Swap's own record, the ledger, is where every swap is). So the new sentence, never studied, counted every word
of it known at once. A test that writes the queue's entry by hand can't see that.

Real lines of tests/Test Resources/<lang>/; the ledger and the library store are real; Swap's fake Anki holds the card,
the fake AnkiConnect of tests/test_known_swap_again.py answers the sync, each write carried from one to the other.
"""
import time
from unittest import mock

import pytest

from app import anki_sync
from app.connect import runner, swap
from app.services import word_marks
from tests.connect.test_full_swap import MAPPING, Anki, _card, _made_by_connect, _rendered, _value
from tests.connect.test_j_swap_door import _library, _line, _press
from tests.connect.test_kantan_sl_swap import CASES, JA, ZH, Steps, _row, ledger  # noqa: F401  (`ledger`: the fixture)
from tests.test_anki_sync import URL
from tests.test_known_follow import FIELDS, _sync
from tests.test_known_swap_again import ReviewedCollection, _keys, _known

BOTH = pytest.mark.parametrize("language", ["ja", "zh"])
NOTE = 900
OTHER = {"ja": "図書館", "zh": "图书馆"}


class Journey:
    """A studied card Connect made, its word and sentence known by the sync; `press` … `made` take ⇄ through."""

    def __init__(self, ledger, language, tmp_path, monkeypatch):
        self.ledger, self.language, self.tmp_path, self.monkeypatch = ledger, language, tmp_path, monkeypatch
        self.word, self.old, self.new = CASES[language]
        self.item = _library(language)
        self.anki = _card(Anki(), language)
        self.anki.cards_[9000].update(queue=2, flags=0)                 # in reviews, unflagged
        _made_by_connect(ledger, language)
        self.fake = ReviewedCollection()
        self.fake.card(self.word, self.old, note_id=NOTE)
        self.fake.review(NOTE, 1000)                                    # studied long before
        self.sync()
        assert self.known() == _keys(self.word, self.old)

    def sync(self, **kw):
        result = _sync(self.fake, self.language, **kw)
        assert result.error is None
        return result

    def replace(self):
        if len(self.fake.notes) == 1:
            self.fake.card(OTHER[self.language], OTHER[self.language])      # (Replace writes no empty list)
        with mock.patch("urllib.request.urlopen", self.fake):
            result = anki_sync.replace(self.language, URL, ["TheBank"], FIELDS)
        assert result.error is None

    def known(self):
        return _known(self.language)

    def carry(self):
        """The card as Swap left it, read by the sync."""
        self.fake.edit(NOTE, [("Expression", _value(self.anki, "Word")), ("Sentence", _value(self.anki, "Sentence"))])

    def press(self):
        line_id, _text = _line(self.language, self.item, self.new)
        self.id = _press("swap/queue", self.language, self.word, line_id)["id"]
        swap.look(Steps(subtitle=JA if self.language == "ja" else ZH), self.ledger, self.language, anki=self.anki,
                  files=5)
        row = _row(self.ledger, self.id)
        assert (row["by"], row["ref"], row["kind"], row["state"]) == (swap.BY_JOURNEY, None, swap.IN_PLACE, swap.QUEUED)
        return row

    def choose(self):
        """A sentence clicked while Connect was making the card (ASK-MOVE-2): no ⇄, kept, then taken by the card."""
        line_id, _text = _line(self.language, self.item, self.new)
        swap.ensure(self.ledger)
        swap.choose(self.ledger, self.language, self.word, line_id)
        swap.look(Steps(subtitle=JA if self.language == "ja" else ZH), self.ledger, self.language, anki=self.anki,
                  files=5)
        row, = swap._rows(self.ledger, "1 = 1")
        assert (row["old_note"], row["kind"], row["state"]) == (NOTE, swap.IN_PLACE, swap.QUEUED)
        self.id = row["id"]

    def write(self):
        """The job's own batch (`runner.Steps.swap_in_place`), Anki Miner's `render` answered."""
        row = _row(self.ledger, self.id)
        job = self.ledger.job_by_id(row["job_id"])
        steps = runner.Steps({})
        rendered = _rendered(self.tmp_path, self.language)
        self.monkeypatch.setattr(swap, "AnkiSwap", lambda *_a: self.anki)
        self.monkeypatch.setattr(steps, "_swap_setup", lambda *_a: (None, None, None, (None, None, MAPPING)))
        self.monkeypatch.setattr(steps, "_swap_render", lambda *_a: ({"word": self.word, "reading": "", "line_text": self.new},
                                                                     rendered, None))
        self.batch = steps.swap_in_place(self.language, job, {}, [{"word": self.word}], 1, self.ledger, row)
        assert [o["note_id"] for o in self.batch["outcomes"]] == [NOTE]
        self.carry()

    def made(self):
        row = _row(self.ledger, self.id)
        self.ledger.end_batch(row["job_id"], 1, "done", [dict(o, reading="", sentence=self.new)
                                                         for o in self.batch["outcomes"]], deck=MAPPING.deck)
        self.ledger.set_state(row["job_id"], "done")
        swap.look(Steps(), self.ledger, self.language, anki=self.anki, files=5)
        assert _row(self.ledger, self.id)["state"] == swap.MADE

    def review(self):
        self.fake.review(NOTE, int(time.time() * 1000) + 60_000)

    def sentence(self):
        return self.fake.note(NOTE)["fields"][1][1]


@pytest.fixture
def journey(ledger, language, tmp_path, monkeypatch):               # noqa: F811
    return Journey(ledger, language, tmp_path, monkeypatch)


def _sentence_known(j):
    return anki_sync._norm(j.new.strip("。")) in {k.strip("。") for k in j.known()}


@BOTH
def test_a_line_pressed_on_the_journey_counts_at_the_next_review_never_at_the_press(journey):
    j = journey
    j.press()
    j.sync()
    assert j.known() == _keys(j.word, j.old), "asked, nothing written yet: the card is as it was"
    j.write()
    j.sync()                                    # a sync before Connect's next look says the card is made
    assert j.known() == _keys(j.word), "the word stays known; the new sentence was never studied"
    j.made()
    j.sync()
    j.sync(full=True)
    assert j.known() == _keys(j.word)
    j.review()
    result = j.sync()
    assert result.mode == "delta" and _sentence_known(j) and j.word in j.known(), "studied: both count"
    assert anki_sync._norm(j.old) not in j.known()
    asked = len(j.fake.asked_reviews())
    j.sync()
    assert _sentence_known(j) and len(j.fake.asked_reviews()) == asked, "never asked about once it counts"


@BOTH
def test_a_sentence_chosen_while_its_card_was_made_counts_at_the_next_review_too(journey):
    # Why: the card made meanwhile is rewritten with the chosen sentence, as by a ⇄: one never studied yet.
    j = journey
    j.choose()
    j.write()
    j.sync()
    assert j.known() == _keys(j.word)
    j.made()
    j.sync()
    assert j.known() == _keys(j.word)
    j.review()
    j.sync()
    assert _sentence_known(j) and j.word in j.known()


@BOTH
def test_a_word_still_learning_by_hand_counts_once_its_new_line_is_studied(journey):
    # Why: with *A new card* the new card's review would count the word; the same card with a new sentence is no less.
    j = journey
    assert word_marks.apply(j.language, [(j.word, "learning")]).done
    j.press()
    j.write()
    j.made()
    time.sleep(1.1)                             # (the mark and the write are told apart by the second)
    j.sync()
    assert j.word not in j.known() and not _sentence_known(j), "his own mark: ⇄ takes no word back, so it ends no mark"
    j.replace()
    assert j.word not in j.known() and not _sentence_known(j), "Replace says the same"
    j.review()
    j.sync()
    assert j.word in j.known() and _sentence_known(j)


@BOTH
def test_replace_keeps_the_word_of_a_line_changed_on_the_journey(journey):
    # Why: Replace starts the list over from Anki: a word it left out until the next review would be lost from the list.
    j = journey
    j.press()
    j.write()
    j.made()
    j.replace()
    assert j.word in j.known() and not _sentence_known(j)


@BOTH
def test_a_journey_swap_undone_leaves_the_card_as_it_was(journey):
    j = journey
    j.press()
    j.write()
    j.made()
    j.sync()
    assert j.known() == _keys(j.word)
    assert swap.undo(j.anki, j.ledger, j.language, j.id)["undone"]
    j.carry()
    j.sync()
    assert j.known() == _keys(j.word, j.old), "the sentence he studied is back: it counts at once"


@BOTH
def test_an_anki_that_cant_name_the_cards_leaves_the_new_sentence_waiting(journey, monkeypatch):
    # Why: a press names no card (only its note), so the sync asks Anki for the note's cards before their reviews.
    j = journey
    j.press()
    j.write()
    j.made()
    j.review()
    j.fake.no_cards = True
    j.sync()
    assert j.known() == _keys(j.word)
    j.fake.no_cards = False
    j.sync()
    assert _sentence_known(j)
