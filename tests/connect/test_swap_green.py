"""SWAP-GREEN (3.0.23; ruled 2026-12-02, a–f): a green flag on its own means Swap, suspended or not.

Pinned here — the cards in a stand-in Anki → the known-words sync (`anki_sync.sync_all`) → the swap queue, and Swap's
own writes to the old card:
- **a.** green alone queues a swap (the card stays in reviews while it waits: the reader writes nothing to Anki);
  Suspend + Green still does; an in-place swap clears the flag (and unsuspends a suspended card), as before;
- **b.** only flags put on after the update count: cards already green and unsuspended at the first read are kept as a
  one-time offer (*Swap them* → read at the next sync, with its toast and Undo; *Leave them* → never offered again);
  a changed Swap flag is a first read again;
- **c.** with *A new card*, once the new card is made Swap suspends the old card's cards still in reviews, recorded
  first (`took`), the flag left as the learner put it; Undo gives back what it took;
- **d.** a card that loses its Swap flag before Swap made its card drops its entry (green alone too);
- **e.** a red flag alone does nothing but keep its word out of the known words; Ignore is still Suspend + Red;
- green never counts known from a new card; a studied card whose swap waits on it in *Same card, new sentence* (the
  default) counts again from the next sync (the user, 2026-12-21: Still learning only while the card is new).

What a wrong answer would cost: a learner's old green flags (put on for their own reasons, before green alone meant
Swap) turning into a flood of new cards, a swap the learner took back still made, two cards for one word in reviews,
or an Undo that leaves a card out of reviews. Real words (ja + zh, tests/Test Resources' sentences); every record in
the test's temp root; stand-in Ankis, never a live one (the live drill: DevTest, in the register).
"""
import json
import os

import pytest

from app import anki_sync
from app.connect import review_loop, swap, swap_queue, tidy
from app.services import needs
from tests import connect_helpers as c
from tests.connect.test_j_swap_door import JourneyAnki
from tests.connect.test_kantan_sl_swap import (CASES, MINING, Steps, _lists, _make_the_job, _opener, _queued, _row,
                                               ledger)  # noqa: F401  (`ledger`: the fixture)
from tests.connect.test_kyou_lr_review_loop import (DECK, GREEN, RED, WORDS, WRITES, _ignored, _known, _settings,
                                                    _sync, _waiting, anki, connect_on)  # noqa: F401  (fixtures)
from app.path_utils import get_settings_path

BLUE = 4


def _offer(language):
    return (review_loop.load(language).get("offer") or {})


def _offered(language):
    offer = _offer(language)
    return sorted((c_["word"], c_["card"]) for c_ in offer.get("cards") or ()) if offer.get("state") == "pending" \
        else []


def _set_swap_flag(flag):
    path = get_settings_path()
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    data["loop_swap_flag"] = flag
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f)


# --- a: green alone ------------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_green_alone_queues_a_swap_and_the_card_stays_in_reviews(anki, language):
    # why (a): a flag is one tap on a phone; suspending too was the step learners missed — the card keeps being
    # reviewed until its new sentence lands (the reader only reads Anki)
    word, other, *_ = WORDS[language]
    _sync(language)                                                    # the first read: nothing green yet
    anki.add(1, word, flag=GREEN)                                      # studied, in reviews, green
    anki.add(2, other, suspended=True, flag=GREEN)                     # Suspend + Green still works
    result, _ = _sync(language)
    assert _waiting(language) == [(word, 1), (other, 2)]
    assert result.loop["swap"] == 2 and _offered(language) == []
    assert not WRITES & set(anki.asked), anki.asked
    assert anki.cards[1]["suspended"] is False


def test_the_swap_search_is_the_flag_alone_and_ignores_is_still_suspend_plus_red():
    # why (a, e): Swap reads its flag on any card; Ignore keeps its suspend (a red flag alone is no move)
    swap_parts = review_loop.query(review_loop.SWAP, [DECK], {}).split()
    ignore_parts = review_loop.query(review_loop.IGNORE, [DECK], {}).split()
    assert "flag:3" in swap_parts and "is:suspended" not in swap_parts and "-tag:leech" in swap_parts
    assert "flag:1" in ignore_parts and "is:suspended" in ignore_parts
    assert review_loop.move_search(review_loop.SWAP, {"loop_swap_flag": BLUE}) == "flag:4"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_red_flag_alone_does_nothing_but_keep_its_word_out_of_the_known_words(anki, language):
    # why (e): Ignore is Suspend + Red, unchanged; red alone only keeps the word from counting known
    word, other, *_ = WORDS[language]
    _sync(language)
    anki.add(1, word, flag=RED)
    anki.add(2, other)
    result, _ = _sync(language)
    assert _ignored(language) == set() and _waiting(language) == [] and _known(language) == {other}
    assert result.loop is None


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_green_alone_on_a_word_the_sync_counted_known_takes_it_out_then_its_studied_card_counts_it_again(anki, language):
    # why: the move rule turns the word not known at the flag's sync; its studied card, rewritten in place when the swap
    # is made, is no new word, so the next sync counts it known again (the user, 2026-12-21: 離れ)
    word, other, *_ = WORDS[language]
    anki.add(1, word)
    anki.add(2, other)
    _sync(language)
    assert _known(language) == {word, other}
    anki.set(1, flag=GREEN)
    result, _ = _sync(language)
    assert _known(language) == {other} and result.loop["unknown"] == 1 and _waiting(language) == [(word, 1)]
    _sync(language, full=True)
    assert _known(language) == {word, other} and _waiting(language) == [(word, 1)]
    assert anki_sync.NOT_KNOWN_FLAGS == "-flag:1 -flag:3"


# --- d: taken back ------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_green_flag_taken_off_before_the_card_is_made_drops_its_swap(anki, language):
    # why (d): a mis-tap undone on the phone before the sync — today's rule, extended to green alone
    word, other, *_ = WORDS[language]
    _sync(language)
    anki.add(1, word, flag=GREEN)
    anki.add(2, other, suspended=True, flag=GREEN)
    _sync(language)
    anki.set(1, flag=0)                                                # green alone, taken off
    anki.set(2, suspended=False)                                       # unsuspended, still green: still a swap
    _sync(language)
    assert _waiting(language) == [(other, 2)]
    dropped = [e for e in swap_queue.load(language) if e["card"] == 1][0]
    assert dropped["state"] == swap_queue.DROPPED and dropped["why"] == "taken back"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_green_card_in_reviews_that_only_left_the_search_keeps_its_swap(anki, language):
    # why (d): a leech tag (or Surasura's own tag, another deck) takes a green card in reviews out of the search; the
    # learner never took the swap back — still green, unsuspended, is still the move (mutant M4: the old rule's
    # "suspended and green" would drop it)
    word, *_ = WORDS[language]
    _sync(language)
    anki.add(1, word, flag=GREEN)
    _sync(language)
    anki.set(1, tags=["leech"])
    _sync(language)
    assert _waiting(language) == [(word, 1)]


# --- b: the cards already green, asked once ------------------------------------------------------------------------ #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_cards_already_green_at_the_first_read_after_the_update_are_offered_never_swapped(anki, language):
    # why (b): a learner may have flagged cards green for their own reasons before green alone meant Swap; the
    # suspended ones were the move before the update too, and are read as they always were
    old, moved, *_ = WORDS[language]
    anki.add(1, old, flag=GREEN)                                       # green before the update, in reviews
    anki.add(2, moved, suspended=True, flag=GREEN)                     # Suspend + Green: the move, as before
    result, _ = _sync(language)
    assert _waiting(language) == [(moved, 2)] and result.loop["swap"] == 1
    assert _offered(language) == [(old, 1)]
    offer = needs.green_offer(language)
    assert offer["cards"] == 1 and offer["flag"] == GREEN
    result, _ = _sync(language)                                        # asked, never read as a move later
    assert result.loop is None and _waiting(language) == [(moved, 2)] and _offered(language) == [(old, 1)]


def test_a_record_from_before_the_update_reads_its_first_green_alone_as_a_first_read(anki):
    # why (b): the record of a learner who used the loop before has `seen` already — its first read after the update
    # still offers the unsuspended green cards, never swaps them
    old, *_ = WORDS["ja"]
    path = review_loop.record_path("ja")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"seen": {"DevTest": {"ignore": [], "swap": []}}, "cards": {}, "read": "2026-12-01T10:00:00"}, f)
    anki.add(1, old, flag=GREEN)
    result, _ = _sync("ja")
    assert result.loop is None and _waiting("ja") == [] and _offered("ja") == [(old, 1)]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_swap_them_reads_the_offered_cards_at_the_next_sync_with_its_toast_and_only_those_still_green(anki, language):
    # why (b): *Swap them* is the learner's yes; the one read path swaps them (the toast, the Undo per sync); a card
    # whose flag went since is no longer asked for
    a, b, *_ = WORDS[language]
    anki.add(1, a, flag=GREEN)
    anki.add(2, b, flag=GREEN)
    _sync(language)
    assert _offered(language) == sorted([(a, 1), (b, 2)])
    anki.set(2, flag=0)
    assert review_loop.accept_offer(language) == 2
    assert _offer(language)["state"] == "accepted" and needs.green_offer(language) is None
    result, _ = _sync(language)
    assert _waiting(language) == [(a, 1)] and result.loop["swap"] == 1
    assert review_loop.undo(language, result.loop["sync"])["undone"] and _waiting(language) == []


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_leave_them_is_never_asked_again_and_a_flag_put_on_again_later_is_a_swap(anki, language):
    # why (b): a declined card is never offered again (a changed flag included); taking its flag off and putting it
    # back is a move made after the update
    a, *_ = WORDS[language]
    anki.add(1, a, flag=GREEN)
    _sync(language)
    review_loop.decline_offer(language)
    assert needs.green_offer(language) is None
    _sync(language)
    assert _waiting(language) == [] and _offered(language) == []
    anki.set(1, flag=0)
    _sync(language)
    anki.set(1, flag=GREEN)
    result, _ = _sync(language)
    assert _waiting(language) == [(a, 1)] and result.loop["swap"] == 1


def test_a_changed_swap_flag_is_a_first_read_again_and_a_declined_card_stays_declined(anki):
    # why (b, as Known's offer): the learner picks blue for Swap — cards already blue were flagged for another reason
    a, b, c_word, *_ = WORDS["ja"]
    anki.add(1, a, flag=GREEN)
    _sync("ja")
    review_loop.decline_offer("ja")
    anki.add(2, b, flag=BLUE)
    anki.add(3, c_word, flag=BLUE, suspended=True)
    _set_swap_flag(BLUE)
    result, _ = _sync("ja")
    assert _waiting("ja") == [(c_word, 3)] and _offered("ja") == [(b, 2)]
    _set_swap_flag(GREEN)                                              # back to green: card 1 was declined
    _sync("ja")                                                        # (card 3 waiting with blue: taken back,
    assert _offered("ja") == [(b, 2)] and _waiting("ja") == []         # Mado-LT's rule for a changed flag)


def test_the_first_read_with_nothing_green_offers_nothing_and_writes_once(anki):
    _sync("ja")
    path = review_loop.record_path("ja")
    stamp = os.stat(path).st_mtime_ns
    _sync("ja")
    assert os.stat(path).st_mtime_ns == stamp and _offered("ja") == [] and needs.green_offer("ja") is None


# --- c: *A new card* takes the old card; Undo gives it back ------------------------------------------------------- #
def _made_new_card(ledger, monkeypatch, lang, queue, others=(), also_queued=()):
    """A loop swap made as *A new card* (`swap_in_place` off): the old card 9000 (note 900) green, in reviews
    (`queue` 2) or suspended (-1); the new card 950 made by its job; then the look that tags the old card."""
    word, _old, other = CASES[lang]
    monkeypatch.setattr(swap, "in_place_on", lambda settings=None: False)
    c.library(lang)
    _lists(lang)
    _queued(lang, word)
    for card in also_queued:                                           # another green card of the note
        _queued(lang, word, card=card)
    with c.store(lang) as s:
        item = s.ids("now")[0]
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: (item, other))
    anki = JourneyAnki()
    anki.add(900, "Japanese", word, 1, cards=[{"reps": 3, "type": 2, "queue": queue, "flags": GREEN}, *others])
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    row = swap._rows(ledger, "1 = 1")[0]
    assert row["kind"] == swap.NEW_CARD
    _make_the_job(ledger, row, record=True)
    import calendar
    import time
    done_at = calendar.timegm(time.strptime(ledger.job_by_id(row["job_id"])["updated_at"], "%Y-%m-%dT%H:%M:%SZ"))
    tag = "surasura::connect::" + ledger.tag_id(row["job_id"])
    anki.add(950, tag, word, done_at - 60, deck=MINING, sound="swap-new.mp3")
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    return anki, row["id"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_new_card_takes_the_green_old_card_out_of_reviews_leaves_its_flag_and_undo_puts_it_back(
        ledger, monkeypatch, lang):
    # why (c): one out, one in, as the journey's ⇄ — never two cards for one word in reviews; the flag is the
    # learner's and stays; Undo gives back what Swap took
    anki, swap_id = _made_new_card(ledger, monkeypatch, lang, queue=2)
    row = _row(ledger, swap_id)
    assert (row["state"], row["tagged"], json.loads(row["took"])) == (swap.MADE, 1, [9000])
    assert (anki.cards_[9000]["queue"], anki.cards_[9000]["flags"]) == (-1, GREEN)
    assert swap.SWAP_TAG in anki.notes_[900]["tags"]
    swap.look(Steps(), ledger, lang, anki=anki, files=5)               # a later look: nothing taken twice
    assert [e for e in anki.log if e[0] == "suspend"] == [("suspend", (9000,))]
    got = swap.undo(anki, ledger, lang, swap_id, open_store=_opener(lang))
    assert got["undone"] and anki.deleted == [950]
    assert (anki.cards_[9000]["queue"], anki.cards_[9000]["flags"]) == (2, 0)
    assert swap.SWAP_TAG not in anki.notes_[900]["tags"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_new_card_takes_the_notes_other_cards_in_reviews_and_undo_gives_back_only_those(ledger, monkeypatch, lang):
    # why (c): one out, one in for the whole note — its other card still in reviews (9001) is taken too; one the
    # learner had suspended themselves (9002) is never taken, so Undo leaves it so; Undo gives back the flagged card
    # and every card Swap took, the flag off only the flagged one (mutant M6: Undo without `took` left 9001 out)
    anki, swap_id = _made_new_card(ledger, monkeypatch, lang, queue=2,
                                   others=({"reps": 2, "type": 2, "queue": 2}, {"reps": 1, "type": 2, "queue": -1}))
    assert json.loads(_row(ledger, swap_id)["took"]) == [9000, 9001]
    assert [anki.cards_[c_]["queue"] for c_ in (9000, 9001, 9002)] == [-1, -1, -1]
    assert swap.undo(anki, ledger, lang, swap_id, open_store=_opener(lang))["undone"]
    assert [anki.cards_[c_]["queue"] for c_ in (9000, 9001, 9002)] == [2, 2, -1]
    assert [anki.cards_[c_]["flags"] for c_ in (9000, 9001, 9002)] == [0, 0, 0]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_card_deleted_after_a_failed_take_never_blocks_the_next_looks_tag(ledger, monkeypatch, lang):
    # why (c): the take is recorded first (`took`), then written; a write that failed is tried again at the next look
    # — but a card deleted in between must not fail that write (and with it every row's tag, at every look)
    def busy(self, ids):
        raise RuntimeError("Anki is busy")
    real = JourneyAnki.suspend
    monkeypatch.setattr(JourneyAnki, "suspend", busy)
    anki, swap_id = _made_new_card(ledger, monkeypatch, lang, queue=2, others=({"reps": 2, "type": 2, "queue": 2},))
    row = _row(ledger, swap_id)
    assert (row["tagged"], json.loads(row["took"])) == (0, [9000, 9001])
    monkeypatch.setattr(JourneyAnki, "suspend", real)
    del anki.cards_[9001]                                               # the learner deleted the note's other card
    anki.notes_[900]["cards"] = [9000]
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert _row(ledger, swap_id)["tagged"] == 1 and swap.SWAP_TAG in anki.notes_[900]["tags"]
    assert anki.cards_[9000]["queue"] == -1


def test_undo_of_one_of_two_greens_sharing_a_new_card_leaves_the_others_card_out(ledger, monkeypatch):
    # why (c): two green cards of one note share one new card; undoing one gives back its own card only — the card
    # the other swap still holds stays out until that swap's own Undo (never two cards for one word in reviews)
    anki, _first = _made_new_card(ledger, monkeypatch, "ja", queue=2, others=({"reps": 2, "type": 2, "queue": 2,
                                                                                "flags": GREEN},), also_queued=(9001,))
    rows = {r["old_card"]: r for r in swap._rows(ledger, "1 = 1")}
    assert [rows[c_]["state"] for c_ in (9000, 9001)] == [swap.MADE, swap.MADE]
    assert [anki.cards_[c_]["queue"] for c_ in (9000, 9001)] == [-1, -1]
    swap.undo(anki, ledger, "ja", rows[9000]["id"], open_store=_opener("ja"))
    assert [(anki.cards_[c_]["queue"], anki.cards_[c_]["flags"]) for c_ in (9000, 9001)] == [(2, 0), (-1, GREEN)]
    assert anki.deleted == []                                           # the other swap still has the new card
    swap.undo(anki, ledger, "ja", rows[9001]["id"], open_store=_opener("ja"))
    assert [(anki.cards_[c_]["queue"], anki.cards_[c_]["flags"]) for c_ in (9000, 9001)] == [(2, 0), (2, 0)]
    assert anki.deleted == [950]


def test_a_new_card_for_a_suspended_green_card_takes_nothing_and_undo_is_as_before(ledger, monkeypatch):
    # why (c, a): Suspend + Green still works — nothing was in reviews to take; Undo puts the card back to study
    anki, swap_id = _made_new_card(ledger, monkeypatch, "ja", queue=-1)
    assert json.loads(_row(ledger, swap_id)["took"]) == []
    assert not [e for e in anki.log if e[0] == "suspend"]
    swap.undo(anki, ledger, "ja", swap_id, open_store=_opener("ja"))
    assert (anki.cards_[9000]["queue"], anki.cards_[9000]["flags"]) == (2, 0)


def test_tidy_reads_green_alone_as_swap_and_red_alone_as_the_learners_own():
    # why (a, e): Tidy's REMAKE sheet names each flagged card's move as the loop reads it
    moves = tidy._move_kinds({})
    info = {"cards": [1], "tags": []}
    assert tidy.flag_of(info, {1: {"flags": GREEN, "queue": 2}}, moves) == (GREEN, tidy.FLAG_SWAP)
    assert tidy.flag_of(info, {1: {"flags": GREEN, "queue": -1}}, moves) == (GREEN, tidy.FLAG_SWAP)
    assert tidy.flag_of(info, {1: {"flags": RED, "queue": 2}}, moves) == (RED, tidy.FLAG_YOURS)
    assert tidy.flag_of(info, {1: {"flags": RED, "queue": -1}}, moves) == (RED, tidy.FLAG_IGNORE)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_in_place_swap_of_a_green_card_in_reviews_clears_its_flag_and_keeps_it_in_reviews(
        ledger, monkeypatch, tmp_path, lang):
    # why (a): *Same card, new sentence* (the default) — the write clears the flag; a card never suspended stays in
    # reviews, nothing unsuspended
    from tests.connect import test_full_swap as full
    monkeypatch.setattr(swap, "_swap_flag", lambda: GREEN)
    monkeypatch.setattr(swap, "in_place_on", lambda settings=None: True)
    anki = full._card(full.Anki(), lang)
    anki.cards_[9000]["queue"] = 2                                     # green alone: in reviews
    full._made_by_connect(ledger, lang)
    _entry, row = full._to_job(ledger, lang, anki, monkeypatch)
    assert row["kind"] == swap.IN_PLACE
    kind, _note = swap.write_in_place(anki, ledger, row, full._rendered(tmp_path, lang), full.MAPPING,
                                      str(tmp_path / "kept"))
    assert kind == swap.IN_PLACE
    full._job_made(ledger, swap.in_place_row(ledger, row["job_id"]), 900)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert (anki.cards_[9000]["queue"], anki.cards_[9000]["flags"]) == (2, 0)
    assert not [e for e in anki.log if e[0] in ("suspend", "unsuspend")]
    assert _row(ledger, row["id"])["took"] is None


def test_the_words_say_swap_is_the_flag_alone_only_deleting_asks_why_and_bad_card_names_the_audio():
    # why (f, PROVISIONAL words): what the learner reads must match what the loop now does — one line each
    from app.qt import settings_strings, strings
    swap_line = settings_strings.ROWS["loop_swap_flag"][2]
    ignore_line = settings_strings.ROWS["loop_ignore_flag"][2]
    assert "suspended or not" in swap_line and "Suspend" not in settings_strings.OPTIONS["loop_swap_flag"][3]
    assert settings_strings.OPTIONS["loop_ignore_flag"][1] == "Suspend + Red flag"
    assert "never asks why" in ignore_line and "never mined again" in ignore_line
    assert strings.PATH_STEPS["loop"][1].endswith("Only deleting a card asks why.")
    assert "audio" in strings.NEEDS_ACTIONS["dw_bad"][1]


def test_another_profiles_first_read_keeps_the_first_profiles_offer(anki):
    # why (review, state lens #1): card ids are a profile's own — a second profile's offer must never drop the first's
    a, b, *_ = WORDS["ja"]
    anki.add(1, a, flag=GREEN)
    _sync("ja")
    anki.profile = "User 1"
    anki.cards.clear()
    anki.add(7, b, flag=GREEN)
    _sync("ja")
    assert _offered("ja") == sorted([(a, 1), (b, 7)])
    assert review_loop.accept_offer("ja") == 2
    anki.profile = "DevTest"
    anki.cards.clear()
    anki.add(1, a, flag=GREEN)
    result, _ = _sync("ja")
    assert _waiting("ja") == [(a, 1)] and result.loop["swap"] == 1


def test_a_first_read_whose_queue_write_fails_never_swaps_a_declined_card_later(anki, monkeypatch):
    # why (review, state lens #2): a declined card set aside at a first read stays seen even when that read's swap
    # queue write fails — it is never swapped without a yes
    a, b, *_ = WORDS["ja"]
    anki.add(1, a, flag=GREEN)
    _sync("ja")
    review_loop.decline_offer("ja")
    _set_swap_flag(BLUE)
    _sync("ja")                                                        # a first read for blue: nothing blue yet
    anki.set(1, flag=BLUE)
    anki.add(2, b, flag=BLUE, suspended=True)
    _set_swap_flag(GREEN)
    anki.set(1, flag=GREEN)
    anki.add(3, WORDS["ja"][2], flag=GREEN, suspended=True)           # a move in the same read: the queue is written
    with monkeypatch.context() as patched:
        patched.setattr(swap_queue, "add", lambda *a_, **k: (_ for _ in ()).throw(RuntimeError("queue locked")))
        out = review_loop.read("ja", "http://127.0.0.1:8765", [DECK], [], _settings())
    assert out["loop_error"]
    _sync("ja")
    assert (a, 1) not in _waiting("ja")


def test_a_card_swapped_before_the_update_is_never_offered(anki):
    # why (review, state lens #3): a card the loop read as a swap under the old rule, then unsuspended still green,
    # was a move already — never asked again
    a, *_ = WORDS["ja"]
    path = review_loop.record_path("ja")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"seen": {"DevTest": {"ignore": [], "swap": [1]}}, "read": "2026-12-01T10:00:00",
                   "cards": {"1": {"move": "swap", "word": a, "note": 1001, "sync": "1", "at": "2026-12-01"}}}, f)
    anki.add(1, a, flag=GREEN)                                         # unsuspended since, still green
    path_seen = review_loop.load("ja")["seen"]["DevTest"]["swap"]
    assert path_seen == [1]
    with open(path, "w", encoding="utf-8") as f:                       # its old seen lost the card (unsuspended)
        json.dump({"seen": {"DevTest": {"ignore": [], "swap": []}}, "read": "2026-12-01T10:00:00",
                   "cards": {"1": {"move": "swap", "word": a, "note": 1001, "sync": "1", "at": "2026-12-01"}}}, f)
    result, _ = _sync("ja")
    assert result.loop is None and _offered("ja") == [] and _waiting("ja") == []
