"""CONNECT-KEYS (3.0.22): the keys Connect finds a card and a word by.

What each test holds still:
- **a hand-edited card belongs to its new word** (`deleted._newer_cards`, read by the journey's door): a new card the
  learner edited in Anki (its Word field, as the last sync read it into the backlog) is that word's card, not the word
  Connect made it for. *Add now* on the old word makes a new card (never ⇄ of the edited card, which would suspend
  it); ⇄ on the new word swaps the edited card. A card whose word is still the made word in another spelling (the
  card's 投げつける for the list's 投げ付ける, a kana fold, 认真地 for 认真) stays the made word's;
- **Swap asks the picker by the list's word** (`sentences.list_word`, through `anki_match.card_key`, the one
  card-matching rule): a swap from Anki's ⇄ carries the card's spelling, 投げつける, and the list's row is
  投げ付ける — the ask finds the row's lines instead of waiting with none;
- **flags in one call** (`AnkiSwap.set_flag`): one AnkiConnect `multi` per 150 cards, never a round trip a card.

What a wrong answer costs: a card the learner corrected taken out of reviews by a press on another word, a ⇄ that
makes a second card beside the one it should swap, a swap that waits forever with lines in the library, or an Undo
that waits on 300 round trips. Real Japanese and Chinese words and lines (the 棘 → 毒棘 edit is a learner's report);
the ledger and the library store are real; Anki is Tidy's fake.
"""
import json
import os

import pytest

from app import anki_connect, anki_sync
from app.connect import deleted, sentences, swap
from tests.connect.test_full_swap import Anki as FullAnki, MAPPING, _card as _full_card, _job_made, _made_by_connect
from tests.connect.test_full_swap import _rendered, _to_job as _full_to_job
from tests.connect.test_j_swap_door import JourneyAnki, _library, _line, _press, _row
from tests.connect.test_kantan_sl_swap import (CASES, JA, ZH, Anki, Steps, _lists, _make_the_job,
                                               ledger)  # noqa: F401  (`ledger`: the fixture)
from tests.connect.test_kantan_sd_list import _no_library_search, placed  # noqa: F401  (`placed`: the fixture)
from tests.connect.test_kantan_sd_list import _place, _plan, _write


def _made(ledger, lang, word, note, item, orth=None, sentence=None, reading=""):
    """Connect's card for `word` (its batch's made outcome; `orth` the spelling its line wrote)."""
    job = ledger.queue(lang, item, "user", None, store_id="s1")
    ledger.end_batch(job, 1, "done", [{"word": word, "reading": reading, "orth": orth, "outcome": "made",
                                       "note_id": note, "sentence": sentence}], deck="日本語::Mining")
    ledger.set_state(job, "done")


def _backlog(lang, notes):
    """The new cards as the last sync read them: {note id: the card's Word now} (`anki_sync.sync_backlog`'s file)."""
    path = anki_sync._backlog_path(lang)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": anki_sync.BACKLOG_VERSION, "decks": ["日本語::Mining"], "fields": [],
                   "notes": {str(n): {"word": w, "keys": [w]} for n, w in notes.items()}}, f, ensure_ascii=False)


# --------------------------------------------------------------------------- #
# 1. A hand-edited card belongs to its new word
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang, made, edited", [("ja", "棘", "毒棘"), ("zh", "夜市", "台北夜市")])
def test_a_card_edited_to_another_word_is_that_words_card_never_the_word_connect_made_it_for(ledger, lang, made,
                                                                                            edited):
    # why: the learner's report — a new card's Word edited 棘 → 毒棘 in Anki; Connect's record still said 棘, so the
    # journey's Add now on 棘 swapped (suspended) the learner's 毒棘 card, and ⇄ on 毒棘 found no card to swap
    _made(ledger, lang, made, 900, 1)
    _backlog(lang, {900: edited})
    current = anki_sync.note_words(lang)
    assert deleted._newer_cards(ledger.conn, lang, {made}, current) == {}
    assert deleted._newer_cards(ledger.conn, lang, {edited}, current) == {edited: {900}}
    assert deleted._newer_cards(ledger.conn, lang, {made, edited}, current) == {edited: {900}}
    # without the sync's read (none yet, or the caller doesn't ask): the word Connect made it for, as before
    assert deleted._newer_cards(ledger.conn, lang, {made}) == {made: {900}}


@pytest.mark.parametrize("lang, made, orth, card", [
    ("ja", "投げ付ける", None, "投げつける"),         # the card's spelling of the list's word (JMdict: one entry)
    ("ja", "投げ付ける", "投げつける", "投げつける"),  # the spelling its line wrote, kept as the outcome's orth
    ("ja", "ヒトリ", None, "ひとり"),                  # the kana fold
    ("zh", "认真", None, "认真地"),                    # a 地 written on it (card_key's L7)
], ids=["ja-spelling", "ja-orth", "ja-fold", "zh-de"])
def test_a_card_still_spelling_the_made_word_stays_that_words_card(ledger, lang, made, orth, card):
    # why: Anki Miner writes the card's front, not always the list's spelling; a card is moved to another word only
    # when it IS another word (the one card-matching rule, anki_match.card_key), never for its spelling
    _made(ledger, lang, made, 901, 2, orth=orth)
    _backlog(lang, {901: card})
    current = anki_sync.note_words(lang)
    assert deleted._newer_cards(ledger.conn, lang, {made}, current) == {made: {901}}


def test_a_kanji_card_retyped_in_kana_is_still_its_word_by_the_reading_connect_made_it_with(ledger):
    # why: 棘 retyped とげ on the card is the same word (its reading), never another word's card
    _made(ledger, "ja", "棘", 904, 5, reading="トゲ")
    _backlog("ja", {904: "とげ"})
    assert deleted._newer_cards(ledger.conn, "ja", {"棘"}, anki_sync.note_words("ja")) == {"棘": {904}}


def test_a_note_the_backlog_doesnt_hold_keeps_the_word_it_was_made_for_and_a_gone_note_stays_gone(ledger):
    # why: a studied card isn't in the backlog (its word is the made one's, as before); a card the look saw deleted is
    # never a word's card, whatever its last read word
    _made(ledger, "ja", "棘", 902, 3)
    _made(ledger, "ja", "借りる", 903, 4)
    _backlog("ja", {903: "毒棘"})
    ledger.conn.execute("CREATE TABLE IF NOT EXISTS deleted (note_id INTEGER, language TEXT)")
    ledger.conn.execute("INSERT INTO deleted (note_id, language) VALUES (903, 'ja')")
    current = anki_sync.note_words("ja")
    assert deleted._newer_cards(ledger.conn, "ja", {"棘", "毒棘", "借りる"}, current) == {"棘": {902}}


def test_note_words_reads_the_backlog_and_the_young_cards_and_nothing_when_neither_is_there(tmp_path):
    # why: no sync yet -> {} (every card keeps its made word); the young cards (studied, not mature) are read again
    # when edited, as the backlog is
    assert anki_sync.note_words("ja") == {}
    _backlog("ja", {910: "毒棘"})
    with open(anki_sync._young_path("ja"), "w", encoding="utf-8") as f:
        json.dump({"version": 1, "notes": {"911": {"word": "冒険", "interval": 3}, "bad": {"word": "x"},
                                           "912": "not an entry"}}, f, ensure_ascii=False)
    assert anki_sync.note_words("ja") == {910: "毒棘", 911: "冒険"}
    with open(anki_sync._backlog_path("ja"), "w", encoding="utf-8") as f:
        f.write("{not json")
    assert anki_sync.note_words("ja") == {911: "冒険"}



def test_with_no_tokenizer_or_a_card_it_cant_read_the_letters_alone_decide(ledger, monkeypatch):
    # why: the safe side — a card not shown to be the made word is its own; a missing tokenizer or one that fails on
    # the card must never read an edited card as the made word (a press would then swap the learner's card)
    from app import anki_match
    with monkeypatch.context() as patched:
        patched.setattr(sentences, "card_tokenize", lambda language: None)
        assert deleted._same_word("投げつける", "投げ付ける", None, "", "ja") is False
        assert deleted._same_word("投げつける", "投げ付ける", "投げつける", "", "ja") is True     # its line's spelling
    assert deleted._same_word("投げつける", "投げ付ける", None, "", "ja") is True, "the tokenizer reads it as one word"

    def broken(*a, **k):
        raise ValueError("a card the analyzer can't read")
    with monkeypatch.context() as patched:
        patched.setattr(anki_match, "card_key", broken)
        assert deleted._same_word("投げつける", "投げ付ける", None, "", "ja") is False


def test_a_card_the_sync_read_no_word_from_keeps_the_word_connect_made_it_for(ledger):
    # why: the sync keeps a note with no usable word as "" (so it isn't read again); "" is no word to move a card to
    _made(ledger, "ja", "棘", 900, 1)
    _backlog("ja", {900: "", 901: "毒棘"})
    current = anki_sync.note_words("ja")
    assert current == {901: "毒棘"}
    assert deleted._newer_cards(ledger.conn, "ja", {"棘"}, current) == {"棘": {900}}


@pytest.mark.parametrize("lang, edited", [("ja", "本"), ("zh", "夜市")])
def test_add_now_on_the_old_word_makes_a_new_card_and_swap_on_the_new_word_swaps_the_edited_card(ledger, lang,
                                                                                                 edited):
    # why: the whole press through the journey's door — Add now on the word Connect made the card for, after the
    # learner edited that card to another word of its sentence, asks a new card (nothing to suspend); ⇄ on the word
    # the card holds now swaps that very card
    word, old, other = CASES[lang]
    item = _library(lang)
    _made(ledger, lang, word, 900, item, sentence=old)
    _backlog(lang, {900: edited})
    line_id, _text = _line(lang, item, other)
    got = _press("card/make", lang, word, line_id)
    assert got["asked"] and not got["swapped"] and not got["already"]
    row = _row(ledger, got["id"])
    assert (row["by"], row["old_note"]) == (swap.BY_ADD_NOW, None), "a new card: the edited card is left alone"
    got = _press("swap/queue", lang, edited, line_id)
    assert got["queued"] and not got["already"]
    row = _row(ledger, got["id"])
    assert (row["by"], row["old_note"], row["word"]) == (swap.BY_JOURNEY, 900, edited)


def test_add_now_on_a_word_whose_card_is_unedited_in_the_backlog_is_still_a_swap_of_it(ledger):
    # why: the backlog naming the card by the made word changes nothing (#810's ⇄ stands)
    lang, (word, old, other) = "ja", CASES["ja"]
    item = _library(lang)
    _made(ledger, lang, word, 900, item, sentence=old)
    _backlog(lang, {900: word})
    got = _press("card/make", lang, word, _line(lang, item, other)[0])
    assert got["swapped"] and _row(ledger, got["id"])["old_note"] == 900


# --------------------------------------------------------------------------- #
# 2. Swap asks the picker by the list's word
# --------------------------------------------------------------------------- #
NAGETSUKERU = ("投げ付ける", "ナゲツケル")      # the list's row (the token store keys this spelling)
NAGE_LINES = ("彼は怒ってボールを壁に投げつけた。", "犬に石を投げつけるな。")
NAGE_OLD = "枕を投げつけて笑った。"
NINZHEN = ("认真", "")
NINZHEN_LINES = ("他每天都认真地学习中文。", "她做事一向很认真。")
NINZHEN_OLD = "老师说我们要认真听课。"


@pytest.mark.usefixtures("level_0")
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_swap_asked_by_the_cards_spelling_reaches_the_lists_row_and_gets_its_line(ledger, placed, lang,
                                                                                      monkeypatch):
    # why: the learner's ⇄ in Anki carries the card's Word, 投げつける; the list (and the token store) key 投げ付ける, so
    # the ask found no row, no library line, and the swap waited with no sentence though the library holds several
    key, lines, old, card = ((NAGETSUKERU, NAGE_LINES, NAGE_OLD, "投げつける") if lang == "ja"
                             else (NINZHEN, NINZHEN_LINES, NINZHEN_OLD, "认真地"))
    here, there = _write(lang, "第01話.srt", [lines[0]]), _write(lang, "第02話.srt", ["……", lines[1]])
    _place(placed, here, 1)
    _place(placed, there, 2)
    _plan(lang, [here, there], {key: [(0, 0, lines[0], 0), (1, 1, lines[1], 1)]})
    _no_library_search(monkeypatch)
    _lists(lang)
    assert sentences.list_word(lang, card) == key[0]
    assert sentences.list_word(lang, key[0]) == key[0], "the list's own word, as it is"
    # the whole ask: Swap's look keys the row by the list's word, so the line, the job and its pick all ask by it
    got = swap.make_card(lang, card, ledger=ledger, wake=False)
    swap.look(Steps(), ledger, lang, anki=Anki(), files=2)
    row = _row(ledger, got["id"])
    assert (row["word"], row["state"], row["item_id"], row["line"]) == (key[0], swap.QUEUED, 1, lines[0])
    assert swap.spec_of(row["job_id"], lang)["word"] == key[0], "the job's pick finds the word on the line"


@pytest.mark.usefixtures("level_0")
def test_a_word_the_list_places_nowhere_or_no_list_is_asked_as_it_is(placed):
    # why: no row reached (another word, no plan file yet) -> the ask stays the card's word: the library search's own
    assert sentences.list_word("ja", "投げつける") == "投げつける"           # no plan yet
    here = _write("ja", "第01話.srt", [NAGE_LINES[0]])
    _place(placed, here, 1)
    _plan("ja", [here], {NAGETSUKERU: [(0, 0, NAGE_LINES[0], 0)]})
    assert sentences.list_word("ja", "毒棘") == "毒棘"
    assert sentences.list_word("ja", "") == ""


# --------------------------------------------------------------------------- #
# 3. Flags in one call
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("n, calls", [(1, 1), (2, 1), (300, 2)])
def test_set_flag_writes_every_cards_flag_in_one_multi_per_150_cards(monkeypatch, n, calls):
    # why: Swap's Undo unflagged its cards one round trip each (the efficiency triage's REAL 1); Junban writes flags as
    # one multi (`ankiconnect.set_flags`), the app's one flag writer
    sent = []

    def invoke(action, url, timeout=30, **params):
        sent.append((action, params))
        if action == "multi":
            return [{"result": [True], "error": None} for _ in params["actions"]]
        return [True]
    monkeypatch.setattr(anki_connect, "invoke", invoke)
    cards = list(range(1_700_000_000_000, 1_700_000_000_000 + n))
    swap.AnkiSwap("http://127.0.0.1:8765").set_flag(cards, 0)
    assert len(sent) == calls and {a for a, _p in sent} == {"multi"}
    written = [s["params"]["card"] for _a, p in sent for s in p["actions"]]
    assert written == cards and {s["params"]["newValues"][0] for _a, p in sent for s in p["actions"]} == {0}


def test_a_flag_anki_refuses_raises_so_the_undo_is_tried_again(monkeypatch):
    # why: a refused write must not read as done (the old per-card check raised; the batch must too)
    def invoke(action, url, timeout=30, **params):
        return [{"result": [True], "error": None}, {"result": False, "error": None}]
    monkeypatch.setattr(anki_connect, "invoke", invoke)
    with pytest.raises(anki_connect.AnkiError):
        swap.AnkiSwap("http://127.0.0.1:8765").set_flag([1_700_000_000_001, 1_700_000_000_002], 0)


# --------------------------------------------------------------------------- #
# 4. The second guard: Swap's own read of the old card (the lead's yes, 2026-12-01)
# --------------------------------------------------------------------------- #
# The door knows a card's word only from the last sync's read (1. above). A card edited after that sync, or one
# edited, studied and matured out of both records (the backlog: new cards; Piyo's: young ones), still reads as the word
# Connect made it for, so a press on that word asks a ⇄ of it. Swap reads the old card from Anki when it starts (and
# again at its write and its tag): a card that is now another word is never suspended, tagged or rewritten — the press
# becomes *Add now* for the word, and the edited card stays the learner's.
EDITED = {"ja": "本", "zh": "夜市"}       # another word of the old card's own sentence (CASES), as a learner retypes it


class EditAnki(FullAnki, JourneyAnki):
    """The full Swap's fake (the field writer's calls) with the journey's suspend."""


def _edited_card(lang, queue=2, reps=3, ivl=1):
    """Connect's card for the case's word (FS-1's Lapis note), in reviews, its Word edited by the learner in Anki."""
    anki = _full_card(EditAnki(), lang)
    anki.cards_[9000].update(queue=queue, type=2, flags=0, reps=reps, ivl=ivl)
    anki.notes_[900]["fields"]["Word"]["value"] = EDITED[lang]
    return anki


def _in_place(monkeypatch, on):
    monkeypatch.setattr(swap, "in_place_on", lambda settings=None: on)


def _left_alone(anki, lang, queue=2):
    """The edited card as the learner left it: its word, its sentence, in reviews, unflagged, untagged by Swap."""
    word, old, _other = CASES[lang]
    assert anki.notes_[900]["fields"]["Word"]["value"] == EDITED[lang]
    assert anki.notes_[900]["fields"]["Sentence"]["value"] == old.replace(word, f"<b>{word}</b>")
    assert (anki.cards_[9000]["queue"], anki.cards_[9000]["flags"]) == (queue, 0)
    assert swap.SWAP_TAG not in anki.notes_[900]["tags"]
    assert not [e for e in anki.log if e[0] in ("suspend", "update", "set_flag")
                or (e[0] == "add_tags" and 900 in e[1])]


@pytest.mark.parametrize("on", [True, False], ids=["in-place", "new-card"])
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_journey_swap_pressed_before_the_next_sync_never_takes_a_card_edited_to_another_word(ledger, lang, on,
                                                                                               monkeypatch):
    # why: the learner edits the card's Word (借りる → 本) and presses Add now on 借りる before Anki syncs again: the
    # door still reads the card as 借りる's and asks a ⇄ of it. Swap's own read of the card at its start (in place
    # on) or at its tag (a new card) shows another word: a new card for 借りる, the edited card left as it is
    word, _old, other = CASES[lang]
    _in_place(monkeypatch, on)
    anki = _edited_card(lang)
    _made_by_connect(ledger, lang)
    got = swap.make_card(lang, word, old_note=900, old_card=9000, by=swap.BY_JOURNEY, ledger=ledger, wake=False,
                         state_of=lambda w, r: None)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: (7, other))
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    row = _row(ledger, got["id"])
    assert row["state"] == swap.QUEUED and row["kind"] == swap.NEW_CARD
    if on:          # read at the start: the ask is Add now before its job is made
        assert (row["by"], row["old_note"], row["kind_why"]) == (swap.BY_ADD_NOW, None, swap.WORD_EDITED)
    _job_made(ledger, row, 950)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    row = _row(ledger, got["id"])
    assert (row["state"], row["new_note"], row["by"], row["old_note"]) == (swap.MADE, 950, swap.BY_ADD_NOW, None)
    assert row["kind_why"] == swap.WORD_EDITED
    _left_alone(anki, lang)
    assert swap.asked_first(lang) == [950], "an Add now's card: Junban puts it first, as every Add now's"
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    _left_alone(anki, lang)                                         # and at every look after


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_matured_edited_card_in_neither_record_is_never_taken_by_add_now_on_its_old_word(ledger, lang):
    # why: an edited card the learner studied to maturity is in neither the backlog nor the young cards' record, so
    # the door reads it as the word Connect made it for and answers Add now with a ⇄ — Swap's read at its start
    # makes it Add now again: a new card, the matured card never suspended
    word, old, other = CASES[lang]
    item = _library(lang)
    _made(ledger, lang, word, 900, item, sentence=old)
    _backlog(lang, {})                                              # synced: not a new card any more
    line_id, _text = _line(lang, item, other)
    got = _press("card/make", lang, word, line_id)
    assert got["swapped"], "the door can't know: no record holds the card"
    anki = _edited_card(lang, reps=40, ivl=90)                      # matured
    swap.look(Steps(subtitle=JA if lang == "ja" else ZH), ledger, lang, anki=anki, files=5)
    row = _row(ledger, got["id"])
    assert (row["state"], row["by"], row["old_note"], row["kind"], row["kind_why"]) == (
        swap.QUEUED, swap.BY_ADD_NOW, None, swap.NEW_CARD, swap.WORD_EDITED)
    _make_the_job(ledger, row)
    swap.look(Steps(), ledger, lang, anki=anki, files=5)
    assert _row(ledger, got["id"])["state"] == swap.MADE
    _left_alone(anki, lang)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_flagged_card_edited_to_another_word_is_never_rewritten_in_place(ledger, lang, monkeypatch):
    # why: in place, Swap writes a line of the word onto the card; on a card that is now another word (本) it would
    # put 借りる's line under the learner's 本 — the flag's swap makes a new card, said once, the card's side untouched
    _in_place(monkeypatch, True)
    anki = _edited_card(lang, queue=-1)
    anki.cards_[9000]["flags"] = 3                                  # the loop's green (suspended, as the loop leaves it)
    _made_by_connect(ledger, lang)
    _entry, row = _full_to_job(ledger, lang, anki, monkeypatch)
    assert (row["kind"], row["kind_why"], row["old_note"]) == (swap.NEW_CARD, swap.WORD_EDITED, 900)
    assert row["by"] == swap.BY_SWAP, "the learner's own flag stays a swap of that card (the loop's move)"
    assert not [e for e in anki.log if e[0] == "update"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_word_edit_between_the_start_and_the_write_is_never_written_over(ledger, lang, monkeypatch, tmp_path):
    # why: the card read as the word at the start (in place), then edited before Anki Miner's render came back: the
    # write reads it again (its own read) and falls back to a new card, writing nothing
    _in_place(monkeypatch, True)
    anki = _full_card(EditAnki(), lang)
    _made_by_connect(ledger, lang)
    _entry, row = _full_to_job(ledger, lang, anki, monkeypatch)
    assert row["kind"] == swap.IN_PLACE
    anki.notes_[900]["fields"]["Word"]["value"] = EDITED[lang]
    assert swap.write_in_place(anki, ledger, row, _rendered(tmp_path, lang), MAPPING, str(tmp_path / "k")) == (
        swap.NEW_CARD, swap.WORD_EDITED)
    assert not [e for e in anki.log if e[0] == "update"]



def test_a_journey_swap_whose_card_a_look_already_took_stands_though_the_card_is_edited_after(ledger, monkeypatch):
    # why: a look took the old card out of reviews (`took` recorded) but its tag write failed; the learner edits the
    # card before the next look — turned into Add now, the record would lose what was taken and the card would stay
    # suspended for good. The swap stands as it was, so its Undo still puts the card back
    _in_place(monkeypatch, False)
    word, _old, other = CASES["ja"]
    anki = _full_card(EditAnki(), "ja")
    anki.cards_[9000].update(queue=2, type=2, flags=0)
    _made_by_connect(ledger, "ja")
    got = swap.make_card("ja", word, old_note=900, old_card=9000, by=swap.BY_JOURNEY, ledger=ledger, wake=False,
                         state_of=lambda w, r: None)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: (7, other))
    swap.look(Steps(), ledger, "ja", anki=anki, files=5)
    _job_made(ledger, _row(ledger, got["id"]), 950)
    busy, add_tags = [True], anki.add_tags

    def tag(ids, name):
        if busy[0]:
            raise OSError("Anki is busy")
        return add_tags(ids, name)
    anki.add_tags = tag
    swap.look(Steps(), ledger, "ja", anki=anki, files=5)
    row = _row(ledger, got["id"])
    assert (row["tagged"], json.loads(row["took"]), anki.cards_[9000]["queue"]) == (0, [9000], -1)
    anki.notes_[900]["fields"]["Word"]["value"] = EDITED["ja"]
    busy[0] = False
    swap.look(Steps(), ledger, "ja", anki=anki, files=5)
    row = _row(ledger, got["id"])
    assert (row["by"], row["old_note"], row["tagged"], row["kind_why"]) == (swap.BY_JOURNEY, 900, 1, None)


@pytest.mark.parametrize("lang, word_now", [("ja", "借りる<br>かりる"), ("ja", "<b>借りる</b>"), ("zh", "我们")],
                         ids=["ja-reading", "ja-markup", "zh-same"])
def test_a_card_still_its_word_is_swapped_in_place_as_before(ledger, lang, word_now, monkeypatch):
    # why: the guard moves only a card shown to be another word — its word written with its reading or markup (Junban's
    # read of a card's word, `anki_match.card_word`) is still the word: in place, as before
    _in_place(monkeypatch, True)
    anki = _full_card(EditAnki(), lang)
    anki.notes_[900]["fields"]["Word"]["value"] = word_now
    _made_by_connect(ledger, lang)
    _entry, row = _full_to_job(ledger, lang, anki, monkeypatch)
    assert (row["kind"], row["kind_why"], row["old_note"]) == (swap.IN_PLACE, None, 900)



def test_with_no_tokenizer_the_spelling_connects_line_wrote_is_still_the_word(ledger, monkeypatch):
    # why: the swap asks by the list's 投げ付ける, the card says 投げつける, the spelling its line wrote (the made
    # outcome's orth) — with no tokenizer to read it, Connect's own record still shows it is the same word
    monkeypatch.setattr(sentences, "card_tokenize", lambda language: None)
    _made(ledger, "ja", "投げ付ける", 900, 1, orth="投げつける")
    info = {"noteId": 900, "fields": {"Word": {"value": "投げつける", "order": 0}}}
    assert swap._another_word(ledger, {"language": "ja", "word": "投げ付ける"}, info) is False
    info["fields"]["Word"]["value"] = "毒棘"
    assert swap._another_word(ledger, {"language": "ja", "word": "投げ付ける"}, info) is True

def test_a_card_whose_word_cant_be_read_is_judged_by_its_sentence_as_before(ledger, monkeypatch):
    # why: an empty Word (or a note type without the sync's word field) shows no other word: nothing changes
    _in_place(monkeypatch, True)
    anki = _full_card(EditAnki(), "ja")
    anki.notes_[900]["fields"]["Word"]["value"] = ""
    _made_by_connect(ledger, "ja")
    _entry, row = _full_to_job(ledger, "ja", anki, monkeypatch)
    assert (row["kind"], row["kind_why"]) == (swap.IN_PLACE, None)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_needs_you_says_a_press_made_add_now_kept_the_edited_card_never_that_it_was_suspended(lang):
    # why: the ⇄ the door asked became Add now — Needs you's swap words ("the old card stays suspended", "left your
    # reviews") would be untrue of a card Swap never touched; the loop's own flag still says its flag's words after the why
    from app.services import needs
    word = CASES[lang][0]
    made = {"id": 7, "word": word, "at": "2026-12-01T19:00:00Z", "kind": swap.NEW_CARD, "kind_why": swap.WORD_EDITED}
    (entry,) = needs._swap_entries({"swaps": {"made": [dict(made, by=swap.BY_ADD_NOW)], "waits": []}}, frozenset())
    assert entry.say == needs.STRINGS["swapped_why_word"] and word in entry.title
    assert "suspended" not in entry.say and "flagged" not in entry.say and "left your reviews" not in entry.say
    (entry,) = needs._swap_entries({"swaps": {"made": [dict(made, by=swap.BY_SWAP)], "waits": []}}, frozenset())
    assert entry.say == needs.STRINGS["swapped_why_word"] + " " + needs.STRINGS["swapped_say"]


# --------------------------------------------------------------------------- #
# 5. The picker's carded words read the backlog once (item 4, after train 109's `backlog_keys(language, saved)`)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang, words", [("ja", {5: "用紙", 6: "延長"}), ("zh", {5: "夜市", 6: "认真"})])
def test_the_pickers_carded_words_parse_the_saved_backlog_once_a_pick(monkeypatch, lang, words):
    # why: `carded` read the backlog file for its notes and `backlog_keys` parsed it again — two parses of a file that
    # grows with every new card, on every pick; the keys must come from the dict already read
    from app.connect import pick
    _backlog(lang, words)
    reads = []
    real = anki_sync.load_backlog
    monkeypatch.setattr(anki_sync, "load_backlog", lambda language: reads.append(language) or real(language))
    monkeypatch.setenv("SURASURA_NO_ANKI_SYNC", "1")                           # Anki away: the backlog answers
    settings = {"anki_sync_decks": {lang: ["日本語::Mining"]}, "anki_sync_fields": {lang: []}}
    assert pick.carded(lang, settings) == (set(words.values()), "backlog")
    assert reads == [lang]
    # never synced: no file, still one read, no keys
    os.remove(anki_sync._backlog_path(lang))
    reads.clear()
    assert pick.carded(lang, settings) == (set(), "backlog") and reads == [lang]


# --------------------------------------------------------------------------- #
# 6. A made *Add now* says its own line on *Needs you* (the lead's word, session 3: the older bug)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_needs_you_says_a_made_add_now_was_asked_for_never_swaps_words_about_an_old_card(lang):
    # why: every made Add now (journey v3 D3) said Swap's words — "You flagged its old card green: the old card stays
    # suspended" — of a word that had no card and a flag the learner never set; its line is the ask, and Undo's truth
    # (no old card to put back). Swap's own line stays a swap's, and a ⇄ the door turned into Add now keeps its why
    from app.services import needs
    word = CASES[lang][0]
    made = {"id": 7, "word": word, "at": "2026-12-01T19:00:00Z", "kind": swap.NEW_CARD, "kind_why": None}
    (entry,) = needs._swap_entries({"swaps": {"made": [dict(made, by=swap.BY_ADD_NOW)], "waits": []}}, frozenset())
    assert entry.say == needs.STRINGS["swapped_say_add_now"] and word in entry.title
    assert entry.actions == ("undo_swap", "leave_swap")                       # Undo deletes it (a copy is kept)
    for swap_words in ("flagged", "suspended", "old card", "left your reviews"):
        assert swap_words not in entry.say
    for by, key in ((swap.BY_SWAP, "swapped_say"), (swap.BY_JOURNEY, "swapped_say_journey")):
        (entry,) = needs._swap_entries({"swaps": {"made": [dict(made, by=by)], "waits": []}}, frozenset())
        assert entry.say == needs.STRINGS[key]
    turned = dict(made, by=swap.BY_ADD_NOW, kind_why=swap.WORD_EDITED)
    (entry,) = needs._swap_entries({"swaps": {"made": [turned], "waits": []}}, frozenset())
    assert entry.say == needs.STRINGS["swapped_why_word"]


# --------------------------------------------------------------------------- #
# 7. A made *Add now*'s card on *Needs you* has its own title (ADDNOW-TITLE, after train 110)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_needs_you_titles_a_made_add_now_as_asked_for_and_a_swap_or_bad_card_keeps_swaps_title(lang):
    # why: section 6 gave a made Add now its own line, but its title stayed Swap's "A new card for 「w」 from another
    # sentence." — the learner asked for that card and its sentence is not "another". It is routed by the same marker
    # as the line (`by` add now, a turned one too); a swap, a journey ⇄ and a deleted card's *Bad card* keep Swap's
    from app.services import needs
    word = CASES[lang][0]
    made = {"id": 7, "word": word, "at": "2026-12-01T19:00:00Z", "kind": swap.NEW_CARD, "kind_why": None}
    for why in (None, swap.WORD_EDITED):
        (entry,) = needs._swap_entries({"swaps": {"made": [dict(made, by=swap.BY_ADD_NOW, kind_why=why)],
                                                  "waits": []}}, frozenset())
        assert entry.title == needs.STRINGS["swapped_title_add_now"].format(word=word)
        assert word in entry.title and "another" not in entry.title
    for by in (swap.BY_SWAP, swap.BY_JOURNEY, swap.BY_BAD_CARD):
        (entry,) = needs._swap_entries({"swaps": {"made": [dict(made, by=by)], "waits": []}}, frozenset())
        assert entry.title == needs.STRINGS["swapped_title"].format(word=word)
