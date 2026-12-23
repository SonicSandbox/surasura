"""SWAP-KNOWN (was KNOWN-AGAIN): a studied card whose sentence was swapped on the same card: its word counts at the next
sync, its new sentence at the next review after the swap.

Why: Swap in place writes the new sentence on the old card: the note is older than the Still learning its swap set, and
the sync never read its word known again, however often it was reviewed. The word was studied on this very card, whose
reviews the swap keeps: it is known as before. The new sentence was never studied: its words wait for the first review
after the swap. A card never answered yet gives neither until its first review. A green flag still waiting and a
suspended card stay out, reviewed or not (`test_known_follow.py` pins the marks themselves).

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
from tests.test_known_follow import _known as _generate_knows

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


def _record(language, note, kind, new_note, at=None, word=None):
    """A flag's swap of `note`'s card on record as made: the queue's entry and the ledger's row."""
    word = word or CARDS[language][0]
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


def _studied(language, how, answered=True):
    """A studied card, then flagged green and read -> (the collection, its note). `how`: "learning" = its word turned
    Still learning by the loop, as an older sync left it; "withdrawn" = its rows withdrawn as the flag was read.
    `answered` False: never answered in Anki, only given a day by hand (no new card any more, yet never studied)."""
    word, line, _new = CARDS[language]
    fake = ReviewedCollection()
    note = fake.card(word, line)
    fake.review(note, 1000, ease=3 if answered else 0)      # long before any swap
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
def test_a_word_swapped_on_its_own_card_counts_at_the_next_sync_its_new_sentence_at_the_next_review(language, how):
    word, old, new = CARDS[language]
    fake, note = _studied(language, how)
    made = _swap(fake, language, note, new)
    result = _sync(fake, language)
    assert _known(language) == _keys(word), "studied on this card: its word counts; its new sentence never was"
    assert (result.added, result.restored) == ((1, 0) if how == "learning" else (0, 1)), "its own row back, never a second"
    assert result.moved == 1
    fake.note(note)["edited"] = 9                           # days on: the sync no longer reads it as edited
    result = _sync(fake, language)
    assert _known(language) == _keys(word), "a second look is no review"
    assert result.mode == "delta" and result.scanned == 0, "its word is read once, never at every sync"

    fake.review(note, made + 60_000)
    _sync(fake, language)
    assert _known(language) == _keys(word, new), "studied with its new sentence: both count, the old one never"
    result = _sync(fake, language)
    assert _known(language) == _keys(word, new) and not (result.added or result.withdrawn)
    assert len(fake.asked_reviews()) == 3, "asked while it waits, never once it counts"
    assert result.mode == "delta" and result.scanned <= 1


@BOTH
@pytest.mark.parametrize("how", ["learning", "withdrawn"])
def test_a_card_never_answered_counts_at_its_first_review_word_and_sentence(language, how):
    word, _old, new = CARDS[language]
    fake, note = _studied(language, how, answered=False)
    made = _swap(fake, language, note, new)
    result = _sync(fake, language)
    assert _known(language) == set() and not (result.added or result.restored)
    _sync(fake, language)
    assert _known(language) == set()
    fake.review(note, made + 60_000)
    _sync(fake, language)
    assert _known(language) == _keys(word, new)


@BOTH
def test_a_new_card_swapped_before_its_first_study_counts_then(language):
    word, old, new = CARDS[language]
    fake = ReviewedCollection()
    note = fake.card(word, old, new=True)
    fake.card(*CARDS["zh" if language == "ja" else "ja"][:2])
    _sync(fake, language)
    made = _swap(fake, language, note, new)
    _sync(fake, language)
    assert not _known(language) & _keys(word, old, new)
    fake.note(note)["new"] = False
    fake.review(note, made + 60_000)
    _sync(fake, language)
    assert _known(language) >= _keys(word, new) and anki_sync._norm(old) not in _known(language)


@BOTH
def test_the_first_sync_after_the_update_frees_the_words_the_old_rule_held(language):
    # Why: an older version read the swapped card and left it waiting whole; nothing on the card changes any more.
    word, _old, new = CARDS[language]
    fake, note = _studied(language, "learning")
    _swap(fake, language, note, new)
    fake.refuse = True                                      # (as it left the list: word and sentence both held)
    _sync(fake, language)
    fake.refuse = False
    fake.note(note)["edited"] = 9
    state = anki_sync.load_state(language)
    state.pop("swaps_worded")
    anki_sync._save_state(language, state)
    assert _known(language) == set()
    result = _sync(fake, language)
    assert result.mode == "delta" and result.moved == 1 and _known(language) == _keys(word)


@BOTH
@pytest.mark.parametrize("mark", [{"flag": 3}, {"suspended": True}, {"suspended": True, "flag": 3}])
def test_a_studied_swap_flagged_again_or_suspended_before_its_review_doesnt_count(language, mark):
    word, _old, new = CARDS[language]
    fake, note = _studied(language, "learning")
    _swap(fake, language, note, new)
    _sync(fake, language)
    assert _known(language) == _keys(word)
    fake.note(note).update(mark)
    _sync(fake, language)
    assert _known(language) == set()
    fake.note(note).update(flag=0, suspended=False)
    _sync(fake, language)
    assert _known(language) == _keys(word), "the mark taken off: its word again, its sentence still waits"


@BOTH
def test_still_learning_set_by_hand_after_the_swap_stands_before_its_review_too(language):
    word, _old, new = CARDS[language]
    fake, note = _studied(language, "learning")
    made = _swap(fake, language, note, new)
    _sync(fake, language)
    assert word_marks.apply(language, [(word, "learning")]).done
    _mark_at(language, made + 86_400_000)
    for full in (False, True):
        _sync(fake, language, full=full)
        assert word not in _known(language)


def test_a_card_whose_word_field_holds_a_sentence_waits_whole_for_its_review():
    # Why: such a card has no word of its own: all it teaches is a sentence, and this one was never studied.
    _word, old, new = CARDS["ja"]
    fake = ReviewedCollection()
    note = fake.card(old, old)
    fake.review(note, 1000)
    _sync(fake)
    made = _swap(fake, "ja", note, new)
    fake.edit(note, [("Expression", new), ("Sentence", new)])
    _sync(fake)
    assert _known("ja") == set()
    fake.review(note, made + 60_000)
    _sync(fake)
    assert _known("ja") == _keys(new.strip("。"))


@BOTH
def test_a_card_anki_didnt_answer_for_gives_its_word_at_the_next_sync(language):
    word, _old, new = CARDS[language]
    fake, note = _studied(language, "learning")
    _swap(fake, language, note, new)
    fake.refuse = True                                      # read once with its new sentence, neither counted yet
    _sync(fake, language)
    fake.refuse = False
    fake.note(note)["edited"] = 9
    with mock.patch.object(fake, "_info", lambda n: {}):
        _sync(fake, language)
    assert _known(language) == set()
    _sync(fake, language)
    assert _known(language) == _keys(word)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_episode_with_a_swapped_word_can_be_ready_to_watch(language, tmp_path):
    # Why: "ready" needs every word learned; a swapped word held back kept its episode from it (the report behind this).
    from app import journey_render as jr
    from tests import test_journey_ready as ready
    word, line = ready.WORDS[language][3], ready.LINE[language]
    fake = ReviewedCollection()
    note = fake.card(word, line)
    fake.review(note, 1000)
    _sync(fake, language)

    def last_episode():
        learned = [3] if word in _generate_knows(language) else []
        rows, plan, _w = ready._setup(language, str(tmp_path), learned=learned)
        return ready._ready(jr.build(language, rows, facts=ready._facts(), plan=plan, pitch=ready._NoPitch()))[2]
    assert last_episode()
    assert word_marks.apply(language, [(word, "learning")]).done
    fake.note(note)["flag"] = 3
    _sync(fake, language)
    assert not last_episode()
    fake.edit(note, [("Expression", word), ("Sentence", CARDS[language][2])])
    fake.note(note)["flag"] = 0
    _record(language, note, swap.IN_PLACE, note, int(time.time()), word)
    _sync(fake, language)
    assert last_episode()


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


def _mark_at(language, ms):
    """The Still learning marks set at `ms` (a test runs in one second; a mark by hand comes days after its swap)."""
    path = os.path.join(os.path.dirname(anki_sync._known_path(language)), anki_sync.KNOWN_FILE)
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    for w in data["words"]:
        if isinstance(w.get("notKnown"), dict):
            w["notKnown"]["ms"] = ms
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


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
    assert word_marks.apply(language, [(word, "learning")]).done
    _mark_at(language, made + 86_400_000)
    fake.review(note, made + 90_000_000)
    _sync(fake, language, full=True)
    assert word not in _known(language), "his own word: only a new card or a Known move takes it back"


@BOTH
def test_a_swap_made_twice_keeps_its_word_and_its_sentence_waits_for_a_review_after_the_second(language):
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
    assert _known(language) == _keys(word)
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
    state["swaps_studied"] = state["swaps_worded"] = odd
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
    fake.refuse = True
    made = _swap(fake, language, note, new)
    _sync(fake, language)
    assert _known(language) == set(), "Anki can't say whether it was studied: neither counts"
    fake.refuse = False
    fake.review(note, made + 60_000, ease=0)                # Anki's line for *Set due date* / *Reset*: nothing answered
    _sync(fake, language)
    assert _known(language) == _keys(word)
    fake.review(note, made + 70_000)
    fake.refuse = True
    result = _sync(fake, language)
    assert result.error is None and _known(language) == _keys(word)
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
    assert replace() & _keys(word, new) == _keys(word), "its word was studied, its new sentence wasn't"
    _sync(fake, language)
    assert _known(language) & _keys(word, new) == _keys(word)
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
