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
from tests.connect.test_j_swap_door import _library, _line, _press, _row
from tests.connect.test_kantan_sl_swap import CASES, Anki, Steps, _lists, ledger  # noqa: F401  (`ledger`: the fixture)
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
