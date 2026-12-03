"""REMAKE-KEEP (3.0.22): *Make my new cards again…*'s second tick — *Also flagged cards and ones you asked for* — and
the counts its sheet shows.

What each test holds still:
- **the clauses** (`tidy.why_kept`'s REMAKE mode with `wide`, one function): with the tick on, a never-studied card
  carrying a flag (the loop's Ignore and Swap, Junban's purple *later*, the learner's own) and a card the learner asked
  for (a swap's new card, *Add now*'s) go too; **still never** a studied card (a reset one included), a card carrying
  Known's move (read before its flag, the learner's own terms too), a filtered deck's card or a deck of yours. Off:
  as 3.0.19 (they stay);
- **the loop's read before the delete**: with the tick on, the review loop reads the flags (Ignore -> the Ignore list,
  Swap -> its queue) after the last sync and before the delete, in the known-words sync's own decks; one that can't
  read deletes nothing. The plain remake (tick off) never needs it;
- **a queued swap whose old card goes is dropped** (Swap would make the word a card while the remake makes it again:
  never two cards for one word); a swap of a card that stays waits as before;
- **the plan's counts** (`remake_plan`): the flags by colour with what each means, the asked-for count, what always
  stays — from ONE read (one `check` a chunk), and **the sheet's number equals what the remake then deletes** in every
  state of the two ticks.

What a wrong answer costs a learner: his Known or studied cards deleted, an Ignore or Swap lost (the word mined
again, or two cards for one word), or a sheet that promises one number and deletes another. ja + zh; the fake Anki and
helpers are REMAKE's (`test_remake.py`), the ledger and the store are real.
"""
import pytest

from app.connect import swap, swap_queue, tidy, undo
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)
from tests.connect.test_kyou_sh2_tidy import _mined, _opener, ledger  # noqa: F401  (the fixture)
from tests.connect.test_remake import DECK, RemakeAnki, _anki, _legacy

LATER_TAG = "Surasura::later"


class LoggedAnki(RemakeAnki):
    """REMAKE's fake, the delete logged too (where it falls in the order)."""

    def delete_notes(self, ids):
        self.log.append(("delete", tuple(int(i) for i in ids)))
        return super().delete_notes(ids)


def _keep_anki(lang, tag, done_at):
    anki = LoggedAnki()
    src = _anki(lang, tag, done_at)                             # REMAKE's six notes 101-106, never studied
    anki.notes_, anki.cards_, anki.media = src.notes_, src.cards_, src.media
    return anki


def _asked(monkeypatch, *notes):
    """Swap's record says the learner asked for `notes` (a ⇄'s new card, *Add now*'s)."""
    monkeypatch.setattr(swap, "new_cards", lambda ledger, language, ids: frozenset(int(n) for n in ids
                                                                                   if int(n) in notes))


def _flags(anki, lang):
    """101 Ignore (suspended + red) · 102 Swap (suspended + green) · 103 Junban's set aside (purple + its tag) ·
    104 asked for · 105 Known's move (suspended + marked) carrying a flag too · 106 answered once, reset to new
    (studied) with the learner's own blue flag."""
    anki.cards_[1010].update(queue=-1, flags=1)
    anki.cards_[1020].update(queue=-1, flags=3)
    anki.cards_[1030].update(flags=7)
    anki.notes_[103]["tags"].append(LATER_TAG)
    anki.cards_[1050].update(queue=-1, flags=2)
    anki.notes_[105]["tags"].append("marked")
    anki.cards_[1060].update(flags=4)
    anki.history.add(1060)


def _remake(anki, ledger, lang, before=False, wide=False, settings=None):
    return tidy.remake(anki, ledger, lang, settings or {}, _opener(lang), before=before, wide=wide)


# --------------------------------------------------------------------------- #
# The clauses
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_tick_on_takes_flagged_and_asked_for_cards_and_never_a_known_or_studied_one(ledger, monkeypatch, lang):
    # why: Sonic (12-01) keeps only his Known cards and the ones he studied; Junban's purple *later* flags (and the
    # loop's moves, once read) kept 844 of his never-studied cards
    item, tag, done_at = _mined(ledger, lang)
    anki = _keep_anki(lang, tag, done_at)
    _flags(anki, lang)
    _asked(monkeypatch, 104)
    done = _remake(anki, ledger, lang, wide=True)
    assert sorted(done["deleted"]) == [101, 102, 103, 104]
    kept = dict((n, w) for n, w in done["kept"])
    assert kept == {105: tidy.KNOWN_MOVE, 106: undo.STUDIED}, "Known's move wins over its flag; a reset card is studied"
    assert {105, 106} <= set(anki.notes_)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_tick_off_keeps_every_flagged_and_asked_for_card_as_before(ledger, monkeypatch, lang):
    item, tag, done_at = _mined(ledger, lang)
    anki = _keep_anki(lang, tag, done_at)
    _flags(anki, lang)
    _asked(monkeypatch, 104)
    with pytest.raises(tidy.Refused) as e:
        _remake(anki, ledger, lang)
    assert e.value.say == tidy.REMAKE_ALL_KEPT and anki.deleted == []


def test_known_s_move_in_the_learners_own_terms_is_never_taken_even_when_it_is_a_flag(ledger, monkeypatch):
    # why: *Count as known in Anki* can be a flag (`known_from_anki` "flag:N"): with the tick on that card is still
    # Known, never "a flag"
    item, tag, done_at = _mined(ledger, "ja")
    anki = _keep_anki("ja", tag, done_at)
    anki.cards_[1010].update(queue=-1, flags=4)
    anki.cards_[1020].update(flags=4)                           # the flag alone, not suspended: not Known's move
    done = _remake(anki, ledger, "ja", wide=True, settings={"known_from_anki": ["suspended", "flag:4"]})
    assert [101, tidy.KNOWN_MOVE] in done["kept"] and 101 in anki.notes_
    assert 102 in done["deleted"]


def test_with_the_tick_a_filtered_card_and_one_in_a_deck_of_yours_still_stay(ledger):
    item, tag, done_at = _mined(ledger, "zh")
    anki = _keep_anki("zh", tag, done_at)
    anki.cards_[1010].update(flags=1)
    anki.filtered.add(1010)
    info, cards = anki.notes([102])[0], {1020: dict(anki.cards_[1020], flags=5)}
    base = dict(info=info, cards=cards, made={102}, reviewed=set(), filtered=set(), done_at=done_at, shelf={},
                home=DECK, ours=frozenset({DECK}), mode=tidy.REMAKE, asked=frozenset({102}))
    assert tidy.why_kept(**base) == tidy.ASKED and tidy.why_kept(**dict(base, wide=True)) is None
    assert tidy.why_kept(**dict(base, wide=True, home="Mine::Elsewhere", ours=frozenset())) == tidy.MOVED
    assert tidy.why_kept(**dict(base, wide=True, reviewed={1020})) == undo.STUDIED
    assert tidy.why_kept(**dict(base, wide=True, mode=None)) == tidy.ASKED, "plain Tidy never loosens"
    done = _remake(anki, ledger, "zh", wide=True)
    assert [101, tidy.FILTERED] in done["kept"] and 101 in anki.notes_


# --------------------------------------------------------------------------- #
# The loop's read before the delete
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_loops_read_runs_after_the_last_sync_and_before_the_delete_in_the_syncs_decks(ledger, monkeypatch,
                                                                                         lang):
    # why: an Ignore card deleted before the loop read it never reaches the Ignore list (the word is mined again), a
    # Swap's never reaches its queue; the remake's own sync is AnkiWeb's, which reads no move — so the read is asked
    item, tag, done_at = _mined(ledger, lang)
    anki = _keep_anki(lang, tag, done_at)
    anki.url = "http://127.0.0.1:8765"
    _flags(anki, lang)
    reads = []
    from app import anki_sync

    def read_known_signal(language, url, decks, fields, settings, known=None):
        reads.append((language, url, decks, fields))
        anki.log.append(("loop",))
        return {"marked": [], "loop": {"sync": "1", "known": 0, "swap": 1, "ignored": 1, "unknown": 0}}
    monkeypatch.setattr(anki_sync, "read_known_signal", read_known_signal)
    settings = {"connect_enabled": True, "anki_sync_decks": {lang: [DECK]}, "anki_sync_fields": {lang: ["Word"]}}
    done = _remake(anki, ledger, lang, wide=True, settings=settings)
    assert reads == [(lang, anki.url, [DECK], ["Word"])], "once, in the known-words sync's own decks and fields"
    names = [e[0] for e in anki.log]
    last_sync = len(names) - 1 - names[::-1].index("sync")
    assert names.count("sync") == 2 and last_sync < names.index("loop") < names.index("delete")
    assert {101, 102, 103} <= set(done["deleted"])
    reads.clear()
    item2, tag2, done2 = _mined(ledger, "zh" if lang == "ja" else "ja")
    plain = _keep_anki("zh" if lang == "ja" else "ja", tag2, done2)
    _remake(plain, ledger, "zh" if lang == "ja" else "ja", settings=settings)
    assert reads == [], "the tick off: no flagged card goes, nothing to read first"


@pytest.mark.parametrize("answer", [{"marked": [], "loop": None, "loop_error": "Anki stopped answering"}, None,
                                    RuntimeError("the record can't be read")])
def test_a_loop_read_that_fails_deletes_nothing_and_puts_every_card_home(ledger, monkeypatch, answer):
    item, tag, done_at = _mined(ledger, "ja")
    anki = _keep_anki("ja", tag, done_at)
    anki.url = "http://127.0.0.1:8765"
    _flags(anki, "ja")
    from app import anki_sync

    def read_known_signal(*a, **k):
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(anki_sync, "read_known_signal", read_known_signal)
    settings = {"connect_enabled": True, "anki_sync_decks": {"ja": [DECK]}}
    with pytest.raises(tidy.Refused) as e:
        _remake(anki, ledger, "ja", wide=True, settings=settings)
    assert e.value.say == tidy.MOVES_UNREAD and anki.deleted == []
    assert all(card["deckName"] == DECK for card in anki.cards_.values()), "every card back in its own deck"
    row = ledger.conn.execute("SELECT state FROM tidies ORDER BY id DESC").fetchone()
    assert row[0] == tidy.FAILED


def test_no_deck_chosen_or_connect_off_needs_no_loop_read(monkeypatch):
    # why: the loop reads only the known-words sync's decks, and only while Connect is on: nothing would read those
    # flags anyway, so their absence never blocks the remake
    from app import anki_sync
    monkeypatch.setattr(anki_sync, "read_known_signal", lambda *a, **k: pytest.fail("never asked"))
    anki = RemakeAnki()
    anki.url = "http://127.0.0.1:8765"
    assert tidy.read_moves(anki, "ja", {"connect_enabled": True}) is True
    assert tidy.read_moves(anki, "zh", {"connect_enabled": False, "anki_sync_decks": {"zh": [DECK]}}) is True


# --------------------------------------------------------------------------- #
# A queued swap whose old card goes
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_queued_swap_whose_old_card_goes_is_dropped_and_one_that_stays_waits(ledger, monkeypatch, lang):
    # why: Swap makes a new card for a waiting swap even when its old card is gone (`swap.choose`: NEW_CARD); the
    # remake frees that word and makes it again too — two cards for one word
    item, tag, done_at = _mined(ledger, lang)
    anki = _keep_anki(lang, tag, done_at)
    _flags(anki, lang)
    words = [anki.notes_[n]["fields"]["Word"]["value"] for n in (102, 105)]
    swap_queue.add(lang, words[0], 1020, 102, "s1")             # the loop queued it: its card goes
    swap_queue.add(lang, words[1], 1050, 105, "s1")             # a card that stays (Known): its swap waits
    done = _remake(anki, ledger, lang, wide=True)
    assert 102 in done["deleted"] and done["swaps"] == 1
    assert [s["card"] for s in swap_queue.waiting(lang)] == [1050]
    dropped = [s for s in swap_queue.load(lang) if s["card"] == 1020]
    assert dropped and dropped[0]["state"] == swap_queue.DROPPED and dropped[0]["why"] == tidy.REMAKE


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_swap_whose_card_was_studied_while_the_copy_was_made_still_waits(ledger, monkeypatch, lang):
    # why: a card in the copy but studied on the phone before the last read is kept (`run`'s `meanwhile`); only the
    # cards the remake really deleted drop their swaps — never the copy's whole list
    from tests.connect.test_remake import _phone_anki
    item, tag, done_at = _mined(ledger, lang)
    anki = _phone_anki(lang, tag, done_at, phone=[103])
    words = {n: anki.notes_[n]["fields"]["Word"]["value"] for n in (102, 103)}
    swap_queue.add(lang, words[102], 1020, 102, "s1")           # its card goes
    swap_queue.add(lang, words[103], 1030, 103, "s1")           # in the copy, studied meanwhile: kept, its swap waits
    done = _remake(anki, ledger, lang)
    assert done["meanwhile"] == [[103, undo.STUDIED]] and 102 in done["deleted"]
    assert done["swaps"] == 1 and [s["card"] for s in swap_queue.waiting(lang)] == [1030]


# --------------------------------------------------------------------------- #
# The plan's counts
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_plan_splits_flags_by_colour_and_meaning_counts_asked_and_reads_once(ledger, monkeypatch, lang):
    item, tag, done_at = _mined(ledger, lang)
    anki = _keep_anki(lang, tag, done_at)
    _flags(anki, lang)
    _asked(monkeypatch, 104)
    _legacy(anki, lang, 201)                                    # from before, plain
    _legacy(anki, lang, 202, word_at=1)                         # from before, the learner's own red (not suspended)
    anki.cards_[2020].update(flags=1)
    calls = []
    real_cards = anki.cards
    anki.cards = lambda ids: calls.append(len(ids)) or real_cards(ids)
    plan = tidy.remake_plan(anki, ledger, lang, {}, _opener(lang))
    assert plan["made"] == [] and plan["before"] == [201]
    assert plan["flagged"] == [{"flag": 1, "kind": tidy.FLAG_IGNORE, "made": 1, "before": 0},
                               {"flag": 1, "kind": tidy.FLAG_YOURS, "made": 0, "before": 1},
                               {"flag": 3, "kind": tidy.FLAG_SWAP, "made": 1, "before": 0},
                               {"flag": 7, "kind": tidy.FLAG_LATER, "made": 1, "before": 0}]
    assert plan["asked"] == {"made": 1, "before": 0}
    assert plan["kept"] == {tidy.KNOWN_MOVE: 1, undo.STUDIED: 1}
    assert len(calls) == 1, "one cardsInfo for the chunk: no per-card Anki call"
    assert anki.deleted == [] and not [e for e in anki.log if e[0] in ("change_deck", "delete")]


def test_the_move_flags_are_the_learners_pick(ledger):
    # why: Mado-LT — Swap's and Ignore's flags are the learner's pick; a suspended card with that flag is the move
    moves = tidy._move_kinds({"loop_ignore_flag": 5, "loop_swap_flag": 6})
    info = {"cards": [10], "tags": []}
    assert tidy.flag_of(info, {10: {"flags": 5, "queue": -1}}, moves) == (5, tidy.FLAG_IGNORE)
    assert tidy.flag_of(info, {10: {"flags": 6, "queue": -1}}, moves) == (6, tidy.FLAG_SWAP)
    assert tidy.flag_of(info, {10: {"flags": 1, "queue": -1}}, moves) == (1, tidy.FLAG_YOURS)
    assert tidy.flag_of(info, {10: {"flags": 5, "queue": 0}}, moves) == (5, tidy.FLAG_YOURS), "not suspended"
    assert tidy.flag_of(info, {10: {"flags": 7}}, moves) == (7, tidy.FLAG_YOURS), "purple without Junban's tag"
    assert tidy.flag_of({"cards": [10], "tags": ["Mine::later"]}, {10: {"flags": 7}}, moves) == (7, tidy.FLAG_LATER)
    assert tidy.flag_of(info, {10: {"flags": 0}}, moves) is None


@pytest.mark.parametrize("before, wide", [(False, False), (True, False), (False, True), (True, True)])
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_sheets_number_is_what_the_remake_then_deletes(ledger, monkeypatch, lang, before, wide):
    # why: the sheet's title promises a number for each state of its two ticks (`remake_sheet.going`, the rows'
    # sum); the remake must delete exactly that many — a flagged card from before goes only with both ticks
    pytest.importorskip("PyQt6")
    from app.qt import remake_sheet
    item, tag, done_at = _mined(ledger, lang)
    anki = _keep_anki(lang, tag, done_at)
    _flags(anki, lang)
    _asked(monkeypatch, 104, 201)
    _legacy(anki, lang, 201)                                    # from before, asked for: both ticks
    _legacy(anki, lang, 202, word_at=1)
    anki.cards_[2020].update(flags=4)                           # from before, flagged: both ticks
    plan = tidy.remake_plan(anki, ledger, lang, {}, _opener(lang))
    promised = remake_sheet.going(plan, before, wide)
    rows = remake_sheet.rows(plan, before, wide)
    assert sum(r["n"] for r in rows) == len(plan["made"]) + len(plan["before"]) + sum(
        f["made"] + f["before"] for f in plan["flagged"]) + sum(plan["asked"].values()) + sum(
        plan["kept"].values()), "every card in one row, once"
    try:
        done = _remake(anki, ledger, lang, before=before, wide=wide)
        deleted = len(done["deleted"])
    except tidy.Refused as e:
        assert e.say == tidy.REMAKE_ALL_KEPT
        deleted = 0
    assert deleted == promised
