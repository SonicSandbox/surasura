"""A card was made and its answer lost: Anki Miner's `addNotes` went through, then Anki (or Torii, with Anki closed) was
gone before anyone heard, and gone still when Connect asked by the job's tag.

What a wrong answer would cost: the next look sends the word again. Anki Miner mostly calls it a duplicate, but not
where its profile takes them (the deck left out of its known words, duplicates allowed): a second card for one word. So
Anki is asked by the job's tag before a word in doubt is sent again, and a word found there is never sent.

Against FakeSteps (real words), whose Anki Miner takes every duplicate; never a live Anki.
"""
import pytest

from app.connect import runner
from app.connect.ledger import Ledger
from tests.connect.fake_steps import TAG, FakeSteps, _unsure


@pytest.fixture
def ledger(tmp_path):
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        yield led


class _Lost(FakeSteps):
    """The first `lost` calls: `landed` of the words are in Anki, no answer comes, and the tag can't be asked."""
    lost, landed, gone = 1, (), False

    def mine(self, lang, job, picked, words, attempt):
        if self.lost:
            self.lost -= 1
            self.gone = True
            self.log.append(("mine", job["item_id"], attempt, [w["word"] for w in words]))
            for w in words:
                if w["word"] in self.landed:
                    self.anki.add(w["word"], TAG + job["tag"])
            return {"outcomes": [_unsure(w) for w in words], "app": "3.15.0", "doubt": True}
        return super().mine(lang, job, picked, words, attempt)

    def by_tag(self, lang, job, picked, words):
        if self.gone:
            raise runner.Wait(runner.ANKI_CLOSED)
        return super().by_tag(lang, job, picked, words)


def _steps(tmp_path, landed):
    steps = _Lost(str(tmp_path), {"line": {"ja": [1]}, "queue": {"ja": [1]},
                                  "words": {"1": [("図書館", "としょかん"), ("懐かしい", "なつかしい")]}})
    steps.landed = landed
    return steps


def _look(steps, ledger):
    runner.run({}, ["ja"], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
    return ledger.jobs("ja")[0]


@pytest.mark.parametrize("landed", [(), ("図書館",), ("図書館", "懐かしい")], ids=["none", "one", "both"])
def test_a_word_whose_answer_was_lost_has_one_card_after_the_next_look(tmp_path, ledger, landed):
    steps = _steps(tmp_path, landed)
    job = _look(steps, ledger)
    assert job["state"] == "waiting" and {o["outcome"] for o in ledger.outcomes(job["id"])} == {"uncertain"}, \
        "nothing is said to be made that nobody saw"
    steps.gone = False
    job = _look(steps, ledger)
    notes = steps.anki.notes()
    assert sorted(n["word"] for n in notes.values()) == ["図書館", "懐かしい"], "one card a word, never two, never none"
    assert {o["word"]: o["note_id"] for o in ledger.outcomes(job["id"])} == {n["word"]: k for k, n in notes.items()}
    sent = [entry[3] for entry in steps.log if entry[0] == "mine"][1:]
    assert sent == ([[w for w in ("図書館", "懐かしい") if w not in landed]] if len(landed) < 2 else [])


def test_while_anki_cannot_be_asked_nothing_is_sent_again(tmp_path, ledger):
    steps = _steps(tmp_path, ("図書館",))
    _look(steps, ledger)
    job = _look(steps, ledger)
    assert job["state"] == "waiting" and len([e for e in steps.log if e[0] == "mine"]) == 1
    assert [n["word"] for n in steps.anki.notes().values()] == ["図書館"]
