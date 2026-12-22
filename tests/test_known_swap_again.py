"""KNOWN-AGAIN: a card whose sentence was swapped on the same card counts again at its next review after the swap.

Why: Swap in place writes the new sentence on the old card, so the note is older than the Still learning its swap set, and
the sync never read its word known again, however often it was reviewed. The other way round, a card whose rows the
sync had withdrawn (its green flag seen) counted the moment the flag came off, its new sentence never studied. One rule
for both: not at the swap, not at a review from before it — at the first review after it. A green flag still waiting
and a suspended card stay out, reviewed or not (`test_known_follow.py` pins the marks themselves).

Real sentences of tests/Test Resources/<lang>/; the fake AnkiConnect of tests/test_anki_sync.py; files in the test root.
"""
import json
import os
import time
from unittest import mock

import pytest

from app import anki_sync
from app.connect import sentence_audio, swap, swap_queue
from app.connect import ledger as ledger_mod
from app.connect.ledger import Ledger
from app.services import word_marks
from tests.test_anki_sync import URL, _ok
from tests.test_known_follow import FIELDS, MarkedCollection, _row, _rows, _sync

CARDS = {"ja": ("友達", "私は昨日駅で友達に会いました。", "彼は本を読んでいる。"),
         "zh": ("书", "我昨天在商店买了一本书。", "你吃饭了吗？")}
BOTH = pytest.mark.parametrize("language", ["ja", "zh"])
CARD = 5000                                     # a card's id is its note's + this: never the same number


class ReviewedCollection(MarkedCollection):
    """The fake AnkiConnect with a review log: {card id: [review ids, ms]}."""
    refuse = False

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.log = {}

    def review(self, note, ms, ease=3):
        self.log.setdefault(note + CARD, []).append({"id": ms, "ease": ease, "type": 1})

    def _answer(self, payload):
        if payload["action"] == "getReviewsOfCards":
            if self.refuse:
                return {"result": None, "error": "unsupported action"}
            return _ok({str(c): self.log.get(int(c), []) for c in payload["params"]["cards"]})
        return super()._answer(payload)

    no_cards = False                            # (True: an answer that names no card)

    def _info(self, n):
        return dict(super()._info(n), **({} if self.no_cards else {"cards": [n["noteId"] + CARD]}))

    def asked_reviews(self):
        return [r["params"]["cards"] for r in self.requests if r["action"] == "getReviewsOfCards"]


def _swap(fake, language, note, line, later=0):
    """Swap made in place, as Connect leaves it: the new sentence on the same card, its flag off, the ledger's row, the
    field writer's record and the queue's entry made -> the time it was written (ms; `later`: that many seconds on).
    The real press, look and write: tests/connect/test_known_again_journey.py."""
    word = CARDS[language][0]
    fake.edit(note, [("Expression", word), ("Sentence", line)])
    fake.note(note).update(flag=0, suspended=False)
    at = int(time.time()) + later
    _record(language, note, swap.IN_PLACE, note, at)
    return at * 1000


def _record(language, note, kind, new_note, at=None):
    """A flag's swap of `note`'s card on record as made: the queue's entry and the ledger's row."""
    word = CARDS[language][0]
    entry = swap_queue.add(language, word, note + CARD, note, "1")
    with Ledger() as ledger:
        got = swap.make_card(language, word, old_note=note, old_card=note + CARD, ref=entry["id"], ledger=ledger,
                             wake=False, state_of=lambda *_a: None)
        wrote = None
        if at is not None:
            wrote = sentence_audio.new_id(ledger)
            sentence_audio._write_record(ledger, wrote, {
                "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(at)), "state": sentence_audio.DONE}, new=True)
        swap._set(ledger, got["id"], state=swap.MADE, kind=kind, new_note=new_note, wrote=wrote)
    swap_queue.made(language, entry["id"], new_note)
    return got["id"]


def _keys(*terms):
    return {anki_sync._norm(t) for t in terms}


def _known(language):
    return anki_sync._known_keys(_rows(language))


def _studied(language, how):
    """A studied card, then flagged green and read -> (the collection, its note). `how`: "learning" = its word turned
    Still learning by the loop, as an older sync left it; "withdrawn" = its rows withdrawn as the flag was read."""
    word, line, _new = CARDS[language]
    fake = ReviewedCollection()
    note = fake.card(word, line)
    _sync(fake, language)
    assert _known(language) == _keys(word, line)
    if how == "learning":
        assert word_marks.apply(language, [(word, "learning")]).done
    fake.note(note)["flag"] = 3
    _sync(fake, language)
    assert word not in _known(language)
    return fake, note


@BOTH
@pytest.mark.parametrize("how", ["learning", "withdrawn"])
def test_a_word_swapped_on_its_own_card_counts_again_at_its_next_review(language, how):
    word, old, new = CARDS[language]
    fake, note = _studied(language, how)
    fake.review(note, 1000)                                 # long before the swap
    made = _swap(fake, language, note, new)
    result = _sync(fake, language)
    assert _known(language) == set(), "swapped, not studied since: neither its word nor its new sentence"
    assert not (result.added or result.restored)
    _sync(fake, language)
    assert _known(language) == set(), "a second look is no review"

    fake.review(note, made + 60_000)
    _sync(fake, language)
    assert _known(language) == _keys(word, new), "studied with its new sentence: both count, the old one never"
    result = _sync(fake, language)
    assert _known(language) == _keys(word, new) and not (result.added or result.withdrawn)
    assert len(fake.asked_reviews()) == 3, "asked while it waits, never once it counts"
    assert result.mode == "delta" and result.scanned <= 1


@BOTH
@pytest.mark.parametrize("mark", [{"flag": 3}, {"suspended": True}, {"suspended": True, "flag": 3}])
def test_a_reviewed_swap_flagged_again_or_suspended_still_doesnt_count(language, mark):
    word, _old, new = CARDS[language]
    fake, note = _studied(language, "learning")
    made = _swap(fake, language, note, new)
    fake.review(note, made + 60_000)
    fake.note(note).update(mark)
    _sync(fake, language)
    assert _known(language) == set()
    fake.note(note).update(flag=0, suspended=False)         # the mark taken off: the review after the swap stands
    _sync(fake, language)
    assert _known(language) == _keys(word, new)


@BOTH
def test_a_green_flag_still_waiting_doesnt_count_however_often_it_is_reviewed(language):
    word = CARDS[language][0]
    fake, note = _studied(language, "learning")
    swap_queue.add(language, word, note + CARD, note, "1")
    fake.review(note, 4_000_000_000_000)
    _sync(fake, language)
    assert _known(language) == set() and fake.asked_reviews() == []


@BOTH
def test_still_learning_set_by_hand_after_the_swap_stands(language):
    word, _old, new = CARDS[language]
    fake, note = _studied(language, "learning")
    made = _swap(fake, language, note, new)
    fake.review(note, made + 60_000)
    _sync(fake, language)
    assert word in _known(language)
    path = os.path.join(os.path.dirname(anki_sync._known_path(language)), anki_sync.KNOWN_FILE)
    assert word_marks.apply(language, [(word, "learning")]).done
    with open(path, encoding="utf-8") as f:                 # the mark a day after the swap (this test runs in one second)
        data = json.load(f)
    for w in data["words"]:
        if isinstance(w.get("notKnown"), dict):
            w["notKnown"]["ms"] = made + 86_400_000
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    fake.review(note, made + 90_000_000)
    _sync(fake, language, full=True)
    assert word not in _known(language), "his own word: only a new card or a Known move takes it back"


@BOTH
def test_a_swap_made_twice_waits_for_a_review_after_the_second(language):
    word, old, new = CARDS[language]
    fake, note = _studied(language, "withdrawn")
    made = _swap(fake, language, note, new)
    fake.review(note, made + 1_500)
    _sync(fake, language)
    assert _known(language) == _keys(word, new)
    fake.note(note)["flag"] = 3
    _sync(fake, language)
    _swap(fake, language, note, old, later=100)
    _sync(fake, language)
    assert _known(language) == set()
    fake.review(note, made + 200_000)
    _sync(fake, language)
    assert _known(language) == _keys(word, old)


@BOTH
def test_a_review_days_after_the_swap_counts_though_the_card_was_long_since_read(language):
    # Why: the sync reads a card again only while its edit is fresh; the review it waits for is no edit.
    word, _old, new = CARDS[language]
    fake, note = _studied(language, "learning")
    made = _swap(fake, language, note, new)
    _sync(fake, language)
    fake.note(note)["edited"] = 9
    _sync(fake, language)
    fake.review(note, made + 9 * 86_400_000)
    result = _sync(fake, language)
    assert result.mode == "delta" and _known(language) == _keys(word, new)


@BOTH
def test_a_line_changed_twice_from_the_journey_waits_again(language):
    word, old, new = CARDS[language]
    third = "他のカード。" if language == "ja" else "我们一起去看书。"
    fake = ReviewedCollection()
    note = fake.card(word, old)
    _sync(fake, language)
    made = _swap(fake, language, note, new)
    fake.review(note, made + 1_500)
    _sync(fake, language)
    assert _known(language) == _keys(word, new)
    _swap(fake, language, note, third, later=100)
    _sync(fake, language)
    assert _known(language) == _keys(word)


@BOTH
def test_a_swap_that_made_a_new_card_never_brings_the_word_back_from_the_old_one(language):
    word = CARDS[language][0]
    fake, note = _studied(language, "learning")
    fake.note(note)["flag"] = 0
    _record(language, note, swap.NEW_CARD, note + 77)
    fake.review(note, 4_000_000_000_000)
    _sync(fake, language)
    assert word not in _known(language) and fake.asked_reviews() == []


@BOTH
def test_a_swap_undone_leaves_the_card_as_it_was(language):
    word, old, new = CARDS[language]
    fake, note = _studied(language, "withdrawn")
    _swap(fake, language, note, new)
    with Ledger() as ledger:
        swap._set(ledger, swap._rows(ledger, "1 = 1")[-1]["id"], state=swap.UNDONE)
    fake.edit(note, [("Expression", word), ("Sentence", old)])
    _sync(fake, language)
    assert _known(language) == _keys(word, old) and fake.asked_reviews() == []


@BOTH
def test_an_older_list_put_back_after_the_review_still_gets_its_word(language):
    # Why: the sync remembers which swaps were reviewed; a list from before that has the word Still learning again.
    word, _old, new = CARDS[language]
    fake, note = _studied(language, "learning")
    made = _swap(fake, language, note, new)
    _sync(fake, language)
    path = anki_sync._known_path(language)
    with open(path, "rb") as f:
        before = f.read()
    fake.review(note, made + 60_000)
    _sync(fake, language)
    assert word in _known(language)
    with open(path, "wb") as f:
        f.write(before)
    assert _sync(fake, language).mode == "full"
    assert _known(language) == _keys(word, new)


@pytest.mark.parametrize("odd", [[1], {"abc": 1}, {"1": None}, "x"])
def test_an_odd_state_or_answer_stops_no_sync(odd):
    word, _old, new = CARDS["ja"]
    fake, note = _studied("ja", "learning")
    _swap(fake, "ja", note, new)
    state = anki_sync.load_state("ja")
    state["swaps_studied"] = odd
    anki_sync._save_state("ja", state)
    fake.log[note + CARD] = 5
    assert _sync(fake).error is None and _known("ja") == set()


@BOTH
def test_another_studied_card_of_the_word_keeps_counting_while_the_swapped_one_waits(language):
    word, _old, new = CARDS[language]
    fake, note = _studied(language, "withdrawn")
    other = "他のカード。" if language == "ja" else "我们一起去看书。"
    fake.card(word, other)
    _swap(fake, language, note, new)
    _sync(fake, language)
    assert _known(language) == _keys(word, other)


def test_a_word_known_all_along_stays_known_when_its_line_is_changed_from_the_journey():
    # Why: ⇄ on the journey page takes no word back: only its new sentence waits for the review.
    word, old, new = CARDS["ja"]
    fake = ReviewedCollection()
    note = fake.card(word, old)
    _sync(fake)
    made = _swap(fake, "ja", note, new)
    _sync(fake)
    assert _known("ja") == {word} and _row(old)["withdrawn"]["why"] == anki_sync.EDITED
    fake.review(note, made + 60_000)
    _sync(fake)
    assert _known("ja") == {word, new}


@BOTH
def test_a_day_set_by_hand_is_no_review_and_an_anki_that_cant_say_leaves_it_waiting(language, capsys):
    word, _old, new = CARDS[language]
    fake, note = _studied(language, "learning")
    made = _swap(fake, language, note, new)
    fake.review(note, made + 60_000, ease=0)                # Anki's line for *Set due date* / *Reset*: nothing answered
    _sync(fake, language)
    assert _known(language) == set()
    fake.review(note, made + 70_000)
    fake.refuse = True
    result = _sync(fake, language)
    assert result.error is None and _known(language) == set()
    fake.refuse = False
    _sync(fake, language)
    assert _known(language) == _keys(word, new)


@BOTH
def test_replace_keeps_the_same_rule(language):
    word, _old, new = CARDS[language]
    fake, note = _studied(language, "learning")
    other = "他のカード。" if language == "ja" else "我们一起去看书。"
    fake.card("本" if language == "ja" else "商店", other)
    made = _swap(fake, language, note, new)

    def replace():
        with mock.patch("urllib.request.urlopen", fake):
            result = anki_sync.replace(language, URL, ["TheBank"], FIELDS)
        assert result.error is None
        return _known(language)
    assert replace() & _keys(word, new) == set()
    fake.review(note, made + 60_000)
    assert replace() >= _keys(word, new)


@pytest.mark.parametrize("held", [b"{", None])
def test_a_record_of_the_swaps_that_cant_be_read_or_isnt_there_stops_no_sync(held):
    word, old, _new = CARDS["ja"]
    if held is not None:
        os.makedirs(os.path.dirname(ledger_mod.path()), exist_ok=True)
        with open(ledger_mod.path(), "wb") as f:
            f.write(held)
    fake = ReviewedCollection()
    fake.card(word, old)
    assert _sync(fake).error is None and _known("ja") == {word, old}
    assert (held is not None) == os.path.exists(ledger_mod.path()), "the sync makes no ledger of its own"


@BOTH
def test_only_the_newest_write_on_a_card_is_read_and_one_anki_didnt_keep_is_none(language):
    # Why: the card holds the sentence of its newest write that stands, whichever row asked it.
    word, _old, new = CARDS[language]
    fake, note = _studied(language, "withdrawn")
    first = _swap(fake, language, note, new)
    _record(language, note, swap.IN_PLACE, note, first // 1000 + 50)
    assert swap.in_place_cards(language) == {note: (word, note + CARD, first + 50_000)}
    with Ledger() as ledger:
        row = swap._rows(ledger, "1 = 1")[-1]
        record = sentence_audio.record(ledger, row["wrote"])
        sentence_audio._write_record(ledger, row["wrote"], dict(record, state=sentence_audio.UNDONE))
    assert swap.in_place_cards(language) == {note: (word, note + CARD, first)}
    assert swap.in_place_cards("zh" if language == "ja" else "ja") == {}, "another language's cards are its own"
    with Ledger() as ledger:
        swap._set(ledger, 1, card_word=word + "（別）")
    assert swap.in_place_cards(language)[note][0] == word + "（別）", "the word as the card writes it"


def test_a_ledger_from_before_a_columns_day_is_read():
    word, _old, new = CARDS["ja"]
    fake, note = _studied("ja", "withdrawn")
    made = _swap(fake, "ja", note, new)
    with Ledger() as ledger:
        ledger.conn.execute("ALTER TABLE swaps DROP COLUMN card_word")
    assert swap.in_place_cards("ja") == {note: (word, note + CARD, made)}
    with Ledger() as ledger:
        ledger.conn.execute("ALTER TABLE swaps DROP COLUMN kind")
    assert swap.in_place_cards("ja") == {} and swap.in_place_words("ja") == set()
