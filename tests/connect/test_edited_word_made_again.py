"""MADE-EDITED: a card the learner corrected to a longer word frees the word Connect made it for.

A learner's report: Connect made a card for 棘 (とげ) from 毒棘が射出され, where the parser had missed 毒棘; the learner
corrected the card's Word to 毒棘. The made-words record still held 棘, so 棘 stayed on the journey and no card was ever
made for it.

What each test holds still:
- the word is free again for every reader of the record (Connect's own pick, *Mine this*, *Mine the new words*), from
  the sync's own record of what the card holds now: a mature card's too (only the sync's state names it);
- the next look at the list queues it for the mined episodes, once, never at every Generate;
- **anything not shown to be such a correction stays made**: a card in Anki Miner's own spelling, an inflection, a card
  deleted, another card still on the word, nothing synced, a file that can't be read.

What a wrong answer costs: a word never carded (the report), or a second card for a word in another spelling. The store
and the ledger are real; no Anki.
"""
import json
import os

import pytest

from app import anki_sync
from app.connect import actions, level, library
from app.connect.ledger import ASKED, LEVEL, Ledger
from tests import connect_helpers as c

CASES = {"ja": ("棘", "トゲ", "毒棘"), "zh": ("夜市", "yè shì", "台北夜市")}
NOTE = 1795871687184


def _mined(lang, word, note=NOTE, reading="", orth=None, sent=None, item=0):
    """Connect's card for `word`: the ledger's outcome and its pick (`sent`: the spellings sent to Anki Miner), and the
    store's made word and receipt -> (item id, its file name)."""
    with c.store(lang) as s:
        item_id = s.ids("now")[item]
        name = os.path.basename(s.item(item_id)["rel_path"])
        library.record_batch(s, item_id, {word: [note]}, "2026-11-28T13:14:53Z", batch=f"t-{note}")
        store_id = library.store_id(s)
    with Ledger() as ledger:
        job = ledger.queue(lang, item_id, "user", None, store_id=store_id)
        picked = {"words": [{"word": word, "reading": reading, "orth": orth or word, "surface": orth or word,
                             "sent": sent or [orth or word]}]}
        ledger.set_state(job, "done", picked=picked)
        ledger.end_batch(job, 1, "done", [{"word": word, "reading": reading, "orth": orth or word, "outcome": "made",
                                           "note_id": note, "sentence": "x"}], deck="日本語::Mining")
        ledger.set_state(job, "done")
    return item_id, name


def _synced(lang, terms=None, young=None, backlog=None):
    """What the last sync read each card to hold: the studied cards (its state), the young ones, the new ones."""
    def write(path, data):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
    if terms is not None:
        write(anki_sync._state_path(lang), {"version": 1, "note_terms": {str(n): [w] for n, w in terms.items()}})
    if young is not None:
        write(anki_sync._young_path(lang), {"version": 1, "notes": {str(n): {"word": w, "interval": 3}
                                                                    for n, w in young.items()}})
    if backlog is not None:
        write(anki_sync._backlog_path(lang), {"version": anki_sync.BACKLOG_VERSION, "decks": [], "fields": [],
                                              "notes": {str(n): {"word": w, "keys": [w]} for n, w in backlog.items()}})


def _records(lang, word):
    """Is `word` made, as (Connect's own pick, *Mine this*'s, the press's record) read it?"""
    with c.store(lang) as s:
        return (word in library.made_words_for(s, {"kind": LEVEL}), word in library.made_words_for(s, {"kind": ASKED}),
                word in library.made_items_all(s))


FREE, MADE = (False,) * 3, (True,) * 3


@pytest.mark.parametrize("where", ["terms", "young", "backlog"])
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_card_corrected_to_a_longer_word_frees_the_word_it_was_made_for(lang, where):
    # why: the report — the card is 毒棘's, so 棘 has none; a mature card is named by the sync's state alone
    word, reading, longer = CASES[lang]
    c.library(lang)
    _mined(lang, word, reading=reading)
    assert _records(lang, word) == MADE, "nothing synced: made, as before"
    _synced(lang, **{where: {NOTE: word}})
    assert _records(lang, word) == MADE, "the card still holds its word"
    _synced(lang, **{where: {NOTE: longer}})
    assert _records(lang, word) == FREE
    with c.store(lang) as s:
        assert s.conn.execute("SELECT note_ids FROM made_words WHERE word = ?", (word,)).fetchone()[0] == f"[{NOTE}]", \
            "the record itself is untouched (Tidy, Add audio and Undo read its note)"
    _synced(lang, **{where: {NOTE: word}})
    assert _records(lang, word) == MADE, "corrected back"


@pytest.mark.parametrize("word, reading, orth, sent, card", [
    ("身に付ける", "ミニツケル", "身につける", ["身に着ける"], "身に着ける"),   # Anki Miner's front, as it was sent
    ("人懐こい", "ヒトナツコイ", "人懐こい", ["人懐っこい"], "人懐っこい"),
    ("報う", "ムクウ", "報う", ["報う"], "報われる"),                          # an inflection the learner chose
    ("たじろぐ", "タジログ", "たじろぐ", ["たじろぐ"], "たじろがす"),
    ("棘", "トゲ", "棘", ["棘"], "とげ"),                                      # its reading
    ("身に付ける", "ミニツケル", "身に付ける", ["身に付ける"], "身に着ける"),   # another kanji of the same word
    ("勢い良い", "イキオイヨク", "勢い良く", ["勢いよく"], "勢いよく"),
    ("棘", "トゲ", "棘", ["毒棘"], "毒棘"),                                    # sent so: never the learner's edit
])
def test_a_card_in_another_spelling_or_form_stays_the_words_card(word, reading, orth, sent, card):
    # why: a second card for a word in another spelling is worse than none — measured on a real library, 32 of the 33
    # made words whose card read otherwise were spellings or forms
    c.library("ja")
    _mined("ja", word, reading=reading, orth=orth, sent=sent)
    _synced("ja", terms={NOTE: card})
    assert _records("ja", word) == MADE


def test_a_chinese_word_with_its_particle_stays_the_words_card():
    # why: 认真地 holds 认真 and a new character, yet is the same word (`anki_match.card_key`)
    c.library("zh")
    _mined("zh", "认真", reading="rèn zhēn")
    _synced("zh", terms={NOTE: "认真地"})
    assert _records("zh", "认真") == MADE


def test_a_deleted_card_or_another_card_on_the_word_keeps_it_made():
    # why: a word whose card you deleted is made again only when you ask (G1.3-4); a word with a card has one
    c.library("ja")
    _mined("ja", "棘", reading="トゲ")
    _mined("ja", "棘", note=NOTE + 1, reading="トゲ", item=1)
    _synced("ja", terms={NOTE: "毒棘", NOTE + 1: "棘"})
    assert _records("ja", "棘") == MADE, "its other card still holds it"
    _synced("ja", terms={NOTE: "毒棘"})
    assert _records("ja", "棘") == MADE, "its other card not read by the sync"
    with c.store("ja") as s:
        s.notes_gone([NOTE + 1])
        assert "棘" in library.made_words_all(s), "its other card was deleted: the learner's no stands"
    _synced("ja", terms={NOTE: "毒棘", NOTE + 1: "毒棘"})
    with c.store("ja") as s:
        s.notes_gone([NOTE])
        assert "棘" in library.made_words_all(s), "both gone"


def test_what_cant_be_read_keeps_every_word_made(monkeypatch):
    # why: a doubt never makes a card: a broken file, two records that disagree, no tokenizer, no ledger row
    from app.connect import sentences
    c.library("ja")
    _mined("ja", "棘", reading="トゲ")
    _synced("ja", terms={NOTE: "毒棘"}, young={NOTE: "棘"})
    assert _records("ja", "棘") == MADE, "the sync's records disagree"
    _synced("ja", young={NOTE: "毒棘"})
    with monkeypatch.context() as patched:
        patched.setattr(sentences, "card_tokenize", lambda language: None)
        assert _records("ja", "棘") == MADE, "no tokenizer to tell a spelling"
    with open(anki_sync._state_path("ja"), "w", encoding="utf-8") as f:
        f.write("{broken")
    _synced("ja", young={})
    assert _records("ja", "棘") == MADE
    _synced("ja", terms={NOTE: "毒棘"})
    with Ledger() as ledger, ledger.transaction():
        ledger.conn.execute("DELETE FROM outcomes")
    assert _records("ja", "棘") == MADE, "nothing says what Connect wrote on the card"


def _look(lang, listed, signature, files):
    with c.store(lang) as s:
        return level.check(s, lang, listed, signature, files)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_next_list_look_queues_the_freed_word_once(lang):
    # why: 棘 was on the list all along, so it is no newly listed word: freed alone, no mined episode would ever get it;
    # and a word whose job made nothing is never queued at every Generate
    word, reading, longer = CASES[lang]
    c.library(lang)
    item, name = _mined(lang, word, reading=reading)
    key, files = (word, reading), {name: [word]}
    assert _look(lang, {key}, "run-1", files)["first"]
    _synced(lang, terms={NOTE: word})
    assert _look(lang, {key}, "run-2", files)["queued"] == []
    _synced(lang, terms={NOTE: longer})
    assert _look(lang, {key}, "run-3", files)["queued"] == [item]
    with Ledger() as ledger:
        (job,) = [ledger.job_by_id(j["id"]) for j in ledger.jobs(lang) if j["kind"] == LEVEL]
        assert job["words"] == [key] and job["source"] == level.TOP_UP
        ledger.set_state(job["id"], "done")                                 # (it made nothing)
    assert _look(lang, {key}, "run-4", files)["queued"] == [], "once"
    with c.store(lang) as s:
        library.record_batch(s, item, {word: [NOTE + 5]}, None, batch="t-2")
    assert _records(lang, word) == MADE, "made again: its new card is not in a sync yet"
    assert _look(lang, {key}, "run-5", files)["queued"] == []


def test_a_first_look_queues_no_freed_word_and_a_word_off_the_list_neither():
    # why: Connect switched on mines nothing of your history (G1.1-2); a word you learned needs no card
    word, reading, longer = CASES["ja"]
    c.library("ja")
    _item, name = _mined("ja", word, reading=reading)
    _synced("ja", terms={NOTE: longer})
    files = {name: [word]}
    got = _look("ja", {(word, reading)}, "run-1", files)
    assert got["first"] and got["queued"] == []
    assert _look("ja", {(word, reading)}, "run-2", files)["queued"] == []
    _synced("ja", terms={NOTE: word})
    _look("ja", set(), "run-3", files)
    _synced("ja", terms={NOTE: longer})
    assert _look("ja", set(), "run-4", files)["queued"] == []


def test_the_press_names_the_freed_word():
    # why: *Mine the new words* on the episode said there was nothing new while 棘 stood on its list with no card
    word, reading, longer = CASES["ja"]
    c.library("ja")
    item, name = _mined("ja", word, reading=reading)
    read = lambda lang: ("run-9", {(word, reading)}, {name: [word]})     # noqa: E731
    assert actions.top_up("ja", [item], read_list=read) == []
    _synced("ja", terms={NOTE: longer})
    assert actions.top_up("ja", [item], read_list=read) == [item]
