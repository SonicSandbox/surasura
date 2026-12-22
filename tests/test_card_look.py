"""The card Card look draws (the Settings revamp, S8: `app/services/card_look.py`).

The picture shows one of the learner's own cards: the newest Surasura made (Connect's ledger), else the mining deck's
newest of the language, else the sample. AnkiConnect is faked here with notes read from the real test decks
(`ankiTest3.apkg`'s Lapis-style note, `testAnki.apkg`'s Expression / Meaning / Reading note) and a Chinese note.

What a wrong answer would cost:
- a card drawn with someone else's field as its sentence or meaning (a learner reads it as what Surasura writes);
- a part drawn that the note type can't hold (a promise the fill can't keep);
- a request to Anki while syncs are off, or anywhere but loopback (Surasura is offline);
- the page waiting on Anki: every read is bounded and answers None when Anki is closed.
"""
import sqlite3

import pytest

from app import anki_connect
from app.anki_utils import cleanup_temp_dir, load_anki_data
from app.services import card_look


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    """Each test reads Anki anew (the session's cards dropped) with syncs allowed."""
    monkeypatch.delenv("SURASURA_NO_ANKI_SYNC", raising=False)
    card_look.forget()
    yield
    card_look.forget()


def _deck_notes(path):
    """A deck's notes as AnkiConnect's `notesInfo` gives them: {noteId, modelName, tags, fields: {name: {value}}}."""
    _fields, notes, by_model, temp = load_anki_data(path)
    try:
        out = []
        for i, (mid, flds) in enumerate(notes):
            names = by_model.get(mid) or []
            values = flds.split("\x1f")
            out.append({"noteId": 1_700_000_000_000 + i, "modelName": f"Model {mid}", "tags": [],
                        "fields": {name: {"value": v, "order": k} for k, (name, v) in enumerate(zip(names, values))}})
        return out
    finally:
        cleanup_temp_dir(temp)


def _note(fields, note_id=1, tags=(), model="Mining"):
    return {"noteId": note_id, "modelName": model, "tags": list(tags),
            "fields": {name: {"value": value, "order": k} for k, (name, value) in enumerate(fields.items())}}


ZH_NOTE = {"Simplified": "书", "Pinyin": "shū", "Meaning": "book; letter; document",
           "Sentence": "我昨天在商店买了一本<b>书</b>。", "Patterns": "", "ExampleSentences": ""}


# --- placing a note ---------------------------------------------------------------------------------------------- #
def test_a_lapis_style_note_from_the_real_deck_places_its_word_sentence_and_meaning(ja_resources_dir):
    """ankiTest3's notes (front · Reading · Glossary · Sentence): the word from *front*, the meaning from *Glossary*,
    the sentence's parts with the word marked once. A Glossary holding only a pitch graph's svg gives no meaning, never
    the svg's text."""
    notes = _deck_notes(f"{ja_resources_dir}/ankiTest3.apkg")
    cards = {c["word"]: c for c in (card_look.place(note, {}, "ja") for note in notes) if c}
    card = cards["蠢く"]
    assert card["reading"] == "うごめく" and card["meaning"].startswith("小さな生き物の群れ")
    assert [t for t, _r, is_word in card["sentence"] if is_word] == ["蠢"]       # the word's stem, as the line has it
    assert "".join(t for t, _r, _w in card["sentence"]).startswith("するとその地獄の底に")
    assert card["sample"] is False and card["note_id"] is not None
    assert cards["ぶらぶら"]["meaning"] == ""                                     # (its Glossary: an svg only)
    assert all("<" not in c["meaning"] and "svg" not in c["meaning"] for c in cards.values())


def test_a_core_deck_note_with_no_sentence_field_draws_no_sentence_and_offers_nothing_it_cannot_hold(ja_resources_dir):
    """testAnki's Expression / Meaning / Reading: no sentence, no hint; the note type holds none of Backfill's parts,
    so nothing is offered as an empty slot (`has` empty)."""
    note = _deck_notes(f"{ja_resources_dir}/testAnki.apkg")[0]
    card = card_look.place(note, {}, "ja")
    assert card["word"] == "それ" and card["meaning"].startswith("that")
    assert card["sentence"] == [] and card["hint"] == ""
    assert card["patterns"] == [] and card["examples"] == []
    assert card["has"] == []


def test_a_chinese_note_places_its_hanzi_and_marks_the_word_in_its_sentence():
    card = card_look.place(_note(ZH_NOTE), {}, "zh")
    assert card["word"] == "书" and card["reading"] == "shū" and card["pitch"] is None
    marked = [t for t, _r, is_word in card["sentence"] if is_word]
    assert marked == ["书"]
    assert {"patterns", "examples"} <= set(card["has"])       # empty on the card, the note type holds them


def test_readings_come_from_anki_furigana_and_the_marks_from_junbans_tags():
    """SentenceFurigana's 漢字[かな] becomes rubies over the right parts; 順's Surasura::☆ tag lights the ✦ seal."""
    note = _note({"Expression": "峠", "Reading": "とうげ", "Sentence": "<b>峠</b>を越えないと。", "SentenceFurigana": " 峠[とうげ]を 越[こ]えないと。",
                  "PitchPosition": "3"}, tags=("Surasura::☆",))
    card = card_look.place(note, {}, "ja")
    assert ("峠", "とうげ", True) in card["sentence"] and ("越", "こ", False) in card["sentence"]
    assert card["readings"] is True and card["marks"] is True
    assert card["pitch"] == card_look.pitch_kind("3", "とうげ") == "odaka"


@pytest.mark.parametrize("position, reading, kind", [("0", "とうげ", "heiban"), ("1", "あめ", "atamadaka"),
                                                    ("2", "おとこ", "nakadaka"), ("2", "きょう", "odaka"),
                                                    ("[3]", "とうげ", "odaka"), ("", "とうげ", None)])
def test_pitch_kind_counts_morae_with_small_kana_joined(position, reading, kind):
    """0 heiban, 1 atamadaka, the last mora odaka, else nakadaka; きょう is two morae (きょ · う), so 2 is its last."""
    assert card_look.pitch_kind(position, reading) == kind


def test_a_note_with_no_word_field_is_not_a_card():
    assert card_look.place(_note({"Text": "{{c1::猫}}がいる", "Back Extra": ""}), {}, "ja") is None
    assert card_look.place({"noteId": 3, "fields": {}}, {}, "ja") is None


# --- reading Anki ------------------------------------------------------------------------------------------------ #
def _ledger(tmp_path, rows):
    """A Connect ledger holding `rows` (language, note_id, outcome): only its jobs and outcomes, as Connect writes."""
    path = tmp_path / "ledger.db"
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, language TEXT NOT NULL)")
    conn.execute("CREATE TABLE outcomes (job_id INTEGER, word TEXT, reading TEXT, outcome TEXT, note_id INTEGER)")
    for i, (language, note_id, outcome) in enumerate(rows):
        conn.execute("INSERT INTO jobs (id, language) VALUES (?, ?)", (i + 1, language))
        conn.execute("INSERT INTO outcomes VALUES (?, ?, '', ?, ?)", (i + 1, f"w{i}", outcome, note_id))
    conn.commit()
    conn.close()
    return str(path)


def test_the_newest_cards_surasura_made_in_this_language_come_first_five_at_most(tmp_path, monkeypatch):
    """The ledger's `made` notes of the language, newest first, ≤ 5; a skipped word and the other language's note are
    not read; one notesInfo request."""
    rows = [("ja", n, "made") for n in range(101, 108)] + [("ja", 200, "skipped"), ("zh", 300, "made")]
    path = _ledger(tmp_path, rows)
    asked = []

    def notes_info(url, ids, timeout=None):
        asked.append((url, list(ids), timeout))
        return [_note({"Expression": f"語{i}", "Sentence": f"<b>語{i}</b>です。"}, note_id=i) for i in ids]
    monkeypatch.setattr(anki_connect, "notes_info", notes_info)
    monkeypatch.setattr(anki_connect, "invoke", lambda *a, **k: pytest.fail("no deck search when the ledger answers"))
    cards = card_look.read({}, "ja", ledger_path=path)
    assert asked == [("http://127.0.0.1:8765", [107, 106, 105, 104, 103], card_look.TIMEOUT)]
    assert [c["note_id"] for c in cards] == [107, 106, 105, 104, 103]
    assert card_look.read({}, "ja", ledger_path=path) is cards and len(asked) == 1      # kept for the session


def test_with_no_card_made_the_mining_decks_newest_of_the_language_are_read(tmp_path, monkeypatch):
    """No ledger: the deck's `added:30` notes, newest first, a Chinese note skipped in a Japanese library."""
    searched = []

    def invoke(action, url, timeout=30, **params):
        searched.append((action, params.get("query"), timeout))
        return [5, 9, 7]
    monkeypatch.setattr(anki_connect, "invoke", invoke)
    monkeypatch.setattr(anki_connect, "notes_info", lambda url, ids, timeout=None: [
        _note({"Expression": "猫", "Sentence": "<b>猫</b>がいる。"}, note_id=5),
        _note(ZH_NOTE, note_id=9),
        _note({"Expression": "犬", "Sentence": "<b>犬</b>が好き。"}, note_id=7)])
    cards = card_look.read({"junban_deck": "日本語::Mining"}, "ja", ledger_path=str(tmp_path / "none.db"))
    assert searched == [("findNotes", 'deck:"日本語::Mining" added:30', card_look.TIMEOUT)]
    assert [c["word"] for c in cards] == ["犬", "猫"]


def test_anki_closed_or_syncs_off_reads_nothing_and_answers_none(tmp_path, monkeypatch):
    """None (the sample stays): Anki refusing, and `SURASURA_NO_ANKI_SYNC` — that one without a single request."""
    def closed(*a, **k):
        raise anki_connect.AnkiError("unreachable", "closed")
    monkeypatch.setattr(anki_connect, "invoke", closed)
    monkeypatch.setattr(anki_connect, "notes_info", closed)
    assert card_look.read({}, "ja", ledger_path=str(tmp_path / "none.db")) is None
    monkeypatch.setenv("SURASURA_NO_ANKI_SYNC", "1")
    monkeypatch.setattr(anki_connect, "invoke", lambda *a, **k: pytest.fail("a request while syncs are off"))
    monkeypatch.setattr(anki_connect, "notes_info", lambda *a, **k: pytest.fail("a request while syncs are off"))
    assert card_look.read({}, "ja") is None


def test_an_address_off_this_machine_is_refused_before_any_request(tmp_path, monkeypatch):
    """Loopback only: a hand-set AnkiConnect address on another machine never gets a byte (the client refuses it)."""
    sent = []
    monkeypatch.setattr(anki_connect.urllib.request, "urlopen", lambda *a, **k: sent.append(a) or pytest.fail("sent"))
    assert card_look.read({"anki_connect_url": "http://192.168.1.20:8765"}, "ja",
                          ledger_path=str(tmp_path / "none.db")) is None
    with pytest.raises(anki_connect.AnkiError):
        card_look.browse({"anki_connect_url": "http://example.com:8765"}, {"note_id": 5})
    assert sent == []


def test_in_anki_opens_the_one_note_in_ankis_browser(monkeypatch):
    asked = []
    monkeypatch.setattr(anki_connect, "invoke", lambda action, url, timeout=30, **p: asked.append((action, p, timeout)))
    card_look.browse({}, {"note_id": 1_700_000_000_123})
    assert asked == [("guiBrowse", {"query": "nid:1700000000123"}, 5)]


@pytest.mark.parametrize("language, word", [("ja", "峠"), ("zh", "书")])
def test_the_sample_is_the_languages_own_card_tagged_and_never_opened_in_anki(language, word):
    card = card_look.sample(language)
    assert card["word"] == word and card["sample"] is True and card["note_id"] is None
    assert card_look.sample(language) is not card                # a copy: a change to one never reaches the next


def test_a_note_anki_answers_oddly_is_skipped_and_the_others_still_show(tmp_path, monkeypatch):
    """Fields not a mapping, a field's value not text: that note is left out, never the whole read."""
    monkeypatch.setattr(anki_connect, "invoke", lambda *a, **k: [1, 2, 3])
    monkeypatch.setattr(anki_connect, "notes_info", lambda url, ids, timeout=None: [
        {"noteId": "x", "fields": ["front", "猫"]},
        {"noteId": 2, "fields": {"Expression": "犬"}},
        _note({"Expression": "猫", "Sentence": "<b>猫</b>がいる。"}, note_id=3)])
    cards = card_look.read({}, "ja", ledger_path=str(tmp_path / "none.db"))
    assert [c["word"] for c in cards] == ["猫"]


def test_no_card_yet_is_not_kept_so_a_card_made_later_shows_at_the_next_open(tmp_path, monkeypatch):
    answers = [[], [_note({"Expression": "猫", "Sentence": "<b>猫</b>がいる。"}, note_id=4)]]
    monkeypatch.setattr(anki_connect, "invoke", lambda *a, **k: [4])
    monkeypatch.setattr(anki_connect, "notes_info", lambda url, ids, timeout=None: answers.pop(0))
    assert card_look.read({}, "ja", ledger_path=str(tmp_path / "none.db")) == []
    assert [c["word"] for c in card_look.read({}, "ja", ledger_path=str(tmp_path / "none.db"))] == ["猫"]


# --- the sentence's pitch colours (PITCH-BUILD) --------------------------------------------------------------------- #
SPAN = '<span class="ajt__word_info" pitch="{0}" style="color: {1};">{2}</span>'
AJT_LINE = (SPAN.format("トウゲ:odaka", "green", " 峠[とうげ]") + "を" + SPAN.format("x", "#5f5f5f", " 越[こ]えない")
            + "と、" + SPAN.format("ツギ:odaka", "green", " 次[つぎ]") + "の 町[まち]。")
EVERY = {"enable_junban": True, "junban_backfill_fills": ["furigana", "pitch"], "junban_sentence_pitch": "sentence"}


def _colours(card):
    line = "".join(t for t, _r, _w in card["sentence"])
    return [(line[a:b], kind) for a, b, kind in card["pitches"]]


def test_a_cards_own_colours_are_placed_in_its_sentence_and_ajts_grey_is_plain():
    card = card_look.place(_note({"Expression": "峠", "ExpressionReading": "とうげ", "Sentence": "<b>峠</b>を越えないと、次の町。",
                                  "SentenceFurigana": AJT_LINE}), {}, "ja")
    assert _colours(card) == [("峠", "odaka"), ("次", "odaka")]
    assert ("峠", "とうげ", True) in card["sentence"] and ("越", "こ", False) in card["sentence"]      # as without colours


def test_a_furigana_field_of_another_line_than_the_sentence_places_no_colour():
    """A field with no reading (an all-kana line) shows the Sentence field: colours of another line go nowhere."""
    note = _note({"Expression": "こと", "Sentence": "そんな<b>こと</b>はない。",
                  "SentenceFurigana": SPAN.format("ナイ:atamadaka", "red", "ない") + "ことはそんな。"})
    card = card_look.place(note, {}, "ja")
    assert card["pitches"] == [] and "".join(t for t, _r, _w in card["sentence"]) == "そんなことはない。"


def test_the_samples_colours_are_the_ones_backfills_own_rule_gives_its_line():
    fugashi = pytest.importorskip("fugashi")
    sentence_pitch = pytest.importorskip("modules.junban.sentence_pitch")
    card = card_look.sample("ja")
    line = "".join(f"<b>{t}</b>" if w else t for t, _r, w in card["sentence"])
    made = sentence_pitch.colour(line, fugashi.Tagger(), {}, ("odaka", 3))
    assert card_look._pitches(made, [("".join(t for t, _r, _w in card["sentence"]), "", False)]) == card["pitches"] != []


def test_his_cards_get_the_colours_backfill_would_add_once_every_word_is_chosen_with_anki_asked_once(tmp_path,
                                                                                                    monkeypatch):
    """On *the word* nothing is made; chosen, the cards kept are coloured (no second request) and kept so. A note type
    with no furigana field can't hold them: none shown."""
    pytest.importorskip("modules.junban.sentence_pitch")
    monkeypatch.setenv("ANKI_MINER_HOME", str(tmp_path / "miner"))            # never this PC's Kanjium copy
    plain = _note({"Expression": "峠", "ExpressionReading": "とうげ", "Sentence": "<b>峠</b>を越えないと。",
                   "SentenceFurigana": "<b>峠[とうげ]</b>を 越[こ]えないと。", "PitchPosition": "3"}, note_id=7)
    bare = _note({"Expression": "峠", "Sentence": "<b>峠</b>を越えないと。"}, note_id=6)
    asked = []
    monkeypatch.setattr(anki_connect, "notes_info", lambda url, ids, timeout=None: asked.append(ids) or [plain, bare])
    path = _ledger(tmp_path, [("ja", 7, "made"), ("ja", 6, "made")])
    word = dict(EVERY, junban_sentence_pitch="word")
    assert _colours(card_look.read(word, "ja", ledger_path=path)[0]) == []
    assert card_look.kept(word, "ja") and card_look.kept(EVERY, "ja") is None
    assert card_look.kept(dict(EVERY, junban_backfill_fills=["furigana"]), "ja")              # the chip out: nothing to make
    first, second = card_look.read(EVERY, "ja", ledger_path=path)
    assert _colours(first) == [("峠", "odaka"), ("越えない", "heiban")] and _colours(second) == []
    assert card_look.kept(EVERY, "ja") == [first, second] and len(asked) == 1
