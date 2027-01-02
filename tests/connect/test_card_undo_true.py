"""A card put back is put back, and what the learner corrected in Anki by hand is never written over: the one field
writer (`sentence_audio`), the in-place swap and Card sound's run, each with its Undo.

What a wrong answer would cost: *Needs you* says the old sentence is back while the card keeps the new one, and the only
way back is gone; a reading, a sentence or a recording the learner saved in Anki is replaced and no Undo knows it; a
swap Connect was cut off from gets a second card beside the first.

The learner's own words are real Japanese and Chinese lines (the simple Swap's CASES, tests/Test Resources). Anki is a
stand-in at AnkiConnect's own door (`invoke`), so the real adapter is under test and each question to Anki is counted;
the swap's tests keep the full Swap's fake. A note open in Anki's editor is a note whose update changes nothing.
"""
import base64
import contextlib
import unicodedata

import pytest

from app import anki_connect
from app.connect import card_sound, sentence_audio as sa, swap, tidy
from tests.connect.test_full_swap import (CASES, MAPPING, _card, _made_by_connect, _rendered, _row, _swapped, _to_job,
                                          _value, Anki as SwapAnki, ledger)  # noqa: F401

LANGS = pytest.mark.parametrize("lang", ["ja", "zh"])
FIRST, LAST = 900, 950
ALL = list(range(FIRST, LAST + 1))                      # 51 notes: one more than a chunk


class Door:
    """AnkiConnect's answers over notes held here. `asked`: the actions in order (a `multi` is one question);
    `open_`: notes open in the editor; `when(action, params)`: called after each action, the learner's own hands."""

    def __init__(self):
        self.notes, self.media, self.asked, self.open_, self.when = {}, {}, [], set(), None
        self.reviewing, self.renames = False, {}

    def add(self, nid, **fields):
        self.notes[nid] = {"fields": dict(fields), "tags": []}

    def __call__(self, action, _url, timeout=None, **params):
        self.asked.append(action)
        if action == "multi":
            return [{"result": self.one(a["action"], a.get("params") or {}), "error": None} for a in params["actions"]]
        return self.one(action, params)

    def one(self, action, p):
        out = getattr(self, "_" + action)(**p)
        if self.when is not None:
            self.when(action, p)
        return out

    def _guiReviewActive(self):
        return self.reviewing

    def _notesInfo(self, notes):
        return [{"noteId": n, "modelName": "Lapis", "tags": list(self.notes[n]["tags"]), "cards": [n * 10],
                 "fields": {k: {"value": v, "order": i} for i, (k, v) in enumerate(self.notes[n]["fields"].items())}}
                if n in self.notes else {} for n in notes]

    def _updateNoteFields(self, note):
        if note["id"] not in self.open_:
            self.notes[note["id"]]["fields"].update({k: unicodedata.normalize("NFC", v) for k, v in note["fields"].items()})

    def _addTags(self, notes, tags):
        for n in notes:
            self.notes[n]["tags"] = sorted({*self.notes[n]["tags"], tags})

    def _removeTags(self, notes, tags):
        for n in notes:
            self.notes[n]["tags"] = [t for t in self.notes[n]["tags"] if t != tags]

    def _storeMediaFile(self, filename, data, deleteExisting):
        name = self.renames.get(filename, filename)
        self.media[name] = data
        return name

    def _retrieveMediaFile(self, filename):
        return self.media.get(filename)

    def _deleteMediaFile(self, filename):
        self.media.pop(filename, None)

    def _findNotes(self, query):
        return [n for n, note in self.notes.items()
                if any(name and name in query for v in note["fields"].values() for name in sa.media_in(v))]


@pytest.fixture
def door(monkeypatch):
    anki = Door()
    monkeypatch.setattr(anki_connect, "invoke", anki)
    monkeypatch.setattr(anki_connect, "writer", lambda *a, **k: contextlib.nullcontext())
    return anki


@pytest.fixture
def notes(door):
    return sa.AnkiConnectNotes("http://127.0.0.1:9")


def _silent_cards(door, lang, tmp_path, ids=ALL):
    """`ids` silent cards of the language's line and a clip on disk for each."""
    clips = {}
    for n in ids:
        door.add(n, Sentence=CASES[lang][1], SentenceAudio="", Hint="")
        path = tmp_path / f"{n}.mp3"
        path.write_bytes(b"ID3" + f"{CASES[lang][1]} {n}".encode("utf-8"))
        clips[n] = str(path)
    return clips


def _sound(door, n):
    return door.notes[n]["fields"]["SentenceAudio"]


# --------------------------------------------------------------------------- #
# 1 · An Undo (and a fill) is read back before it counts
# --------------------------------------------------------------------------- #
@LANGS
def test_an_undo_anki_did_not_keep_is_not_undone_and_works_once_the_editor_is_closed(ledger, lang, tmp_path,
                                                                                     monkeypatch):
    """Before: the swap, its record and its outcome all said undone, the tag and the new clip were gone, and pressing
    again answered *undone already*, with the new sentence still on the card."""
    monkeypatch.setattr(swap, "kept_folder", lambda: str(tmp_path / "swap-kept"))
    word, old, other = CASES[lang]
    anki, _first, row = _swapped(ledger, lang, tmp_path, monkeypatch)
    media = dict(anki.media)
    anki.editor_open.add(900)
    with pytest.raises(tidy.Refused) as refused:
        swap.undo(anki, ledger, lang, row["id"])
    assert refused.value.say == sa.NOT_APPLIED
    assert _value(anki, "Sentence") == other.replace(word, f"<b>{word}</b>")
    assert (_row(ledger, row["id"])["state"], sa.record(ledger, row["wrote"])["state"]) == (swap.MADE, sa.DONE)
    assert [o["outcome"] for o in ledger.outcomes(row["job_id"])] == ["made"]
    assert swap.SWAP_TAG in anki.notes_[900]["tags"]
    assert anki.media == media, "the card's clip still there, the old one not left without a card"
    anki.editor_open.clear()
    assert swap.undo(anki, ledger, lang, row["id"])["undone"]
    assert _value(anki, "Sentence") == old.replace(word, f"<b>{word}</b>")
    assert _row(ledger, row["id"])["state"] == swap.UNDONE and swap.SWAP_TAG not in anki.notes_[900]["tags"]


@LANGS
@pytest.mark.parametrize("what", ["clips", "texts"])
def test_a_fill_counts_and_tags_only_the_notes_anki_kept(door, notes, ledger, lang, tmp_path, what):
    clips = _silent_cards(door, lang, tmp_path)
    door.open_.add(LAST)
    field = "SentenceAudio" if what == "clips" else "Hint"
    got = sa.fill(notes, ledger, clips if what == "clips" else None, field=field, tag="t",
                  texts={n: f"{CASES[lang][1]} {n}" for n in ALL} if what == "texts" else None)
    assert got["filled"] == ALL[:-1] and got["skipped"] == {LAST: sa.NOT_APPLIED}
    assert [n for n in ALL if door.notes[n]["tags"]] == ALL[:-1]
    assert len(door.media) == (50 if what == "clips" else 0), "no clip left that no card plays"
    assert str(LAST) not in sa.record(ledger, got["id"])["notes"]
    last = len(door.asked) - door.asked[::-1].index("updateNoteFields")
    assert door.asked[last:].count("notesInfo") == 1, "one read for all of them, not one a note"


@LANGS
def test_a_fill_anki_kept_nothing_of_has_no_undo_to_offer(door, notes, ledger, lang, tmp_path):
    clips = _silent_cards(door, lang, tmp_path, [FIRST])
    door.open_.add(FIRST)
    got = sa.fill(notes, ledger, clips, tag="t")
    assert got == {"id": None, "filled": [], "skipped": {FIRST: sa.NOT_APPLIED}}
    assert not door.media and not door.notes[FIRST]["tags"] and not sa.pending(ledger)


@LANGS
def test_a_fills_undo_stays_open_for_the_note_anki_did_not_empty(door, notes, ledger, lang, tmp_path):
    got = sa.fill(notes, ledger, _silent_cards(door, lang, tmp_path), tag="t")
    door.open_.add(LAST)
    door.asked.clear()
    back = sa.undo(notes, ledger, got["id"])
    assert back["emptied"] == ALL[:-1] and back["kept"] == {LAST: sa.NOT_APPLIED}
    assert door.asked.count("notesInfo") == 2
    assert door.notes[LAST]["tags"] == ["t"] and list(door.media) == sa.media_in(_sound(door, LAST))
    door.open_.clear()
    again = sa.undo(notes, ledger, got["id"])
    assert (again["emptied"], again["kept"]) == ([LAST], {}), "the fifty put back before aren't named again"
    assert not _sound(door, LAST) and not door.notes[LAST]["tags"] and not door.media
    assert sa.undo(notes, ledger, got["id"])["refused"]


@LANGS
def test_an_undo_cut_off_after_its_write_finishes_though_anki_renamed_the_old_clip(door, notes, ledger, lang, tmp_path,
                                                                                   monkeypatch):
    """The old clip's name was taken meanwhile: Anki stores it under another, so the card holds neither what the swap
    wrote nor the very text it had. The second press knew neither and refused for good."""
    old, new = CASES[lang][1:]
    door.add(FIRST, Sentence=old, SentenceAudio="[sound:sl-old.mp3]")
    door.media["sl-old.mp3"] = base64.b64encode(b"ID3 old").decode()
    was = dict(door.notes[FIRST]["fields"])
    got = sa.replace(notes, ledger, FIRST, {"Sentence": new, "SentenceAudio": ""}, was, keep_dir=str(tmp_path), tag="t")
    door.renames["sl-old.mp3"] = "sl-old-1.mp3"

    class Killed(BaseException):
        pass

    def ended(*_a):
        raise Killed()
    with monkeypatch.context() as m, pytest.raises(Killed):
        m.setattr(sa, "_tags_off", ended)
        sa.undo(notes, ledger, got["id"])
    assert sa.undo(notes, ledger, got["id"])["emptied"] == [FIRST]
    assert door.notes[FIRST] == {"fields": {"Sentence": old, "SentenceAudio": "[sound:sl-old-1.mp3]"}, "tags": []}
    assert list(door.media) == ["sl-old-1.mp3"]


@LANGS
def test_a_write_cut_off_and_then_not_put_back_waits_never_a_second_card(ledger, lang, tmp_path, monkeypatch):
    """Connect ended before its write was on record; at its next look the card is open in the editor, so putting it back
    first isn't kept. Its new sentence was then read as a hand edit: a new card beside it."""
    monkeypatch.setattr(swap, "kept_folder", lambda: str(tmp_path / "swap-kept"))
    anki = _card(SwapAnki(), lang)
    _made_by_connect(ledger, lang)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)

    class Killed(BaseException):
        pass

    def ended(*_a, **_k):
        raise Killed()
    with monkeypatch.context() as m, pytest.raises(Killed):
        m.setattr(anki, "tag", ended)
        swap.write_in_place(anki, ledger, row, _rendered(tmp_path, lang), MAPPING, swap.kept_folder())
    row = _row(ledger, row["id"])
    anki.editor_open.add(900)
    assert swap.write_in_place(anki, ledger, row, _rendered(tmp_path, lang), MAPPING, swap.kept_folder()) == (
        None, swap.NOT_APPLIED)
    assert _row(ledger, row["id"])["wrote"] == row["wrote"] and sa.pending(ledger) == [row["wrote"]]
    anki.editor_open.clear()
    assert swap.write_in_place(anki, ledger, row, _rendered(tmp_path, lang), MAPPING, swap.kept_folder()) == (
        swap.IN_PLACE, 900)


def _run_of_flips(door, notes, ledger, lang):
    """51 cards whose type followed their sound, one record each, as Card sound's run leaves them -> the run's id."""
    records = []
    for n in ALL:
        door.add(n, Sentence=CASES[lang][1], SentenceAudio="[sound:a.mp3]", IsSentenceCard="x", IsAudioCard="")
        assert card_sound._replace(notes, ledger, n, {"IsSentenceCard": "", "IsAudioCard": "x"},
                                   {"IsSentenceCard": "x", "IsAudioCard": ""}, records)
    rid = card_sound._new_run(ledger)
    card_sound._save_run(ledger, rid, {"language": lang, "records": records, "state": sa.DONE})
    door.asked.clear()
    return rid


@LANGS
def test_a_runs_undo_reads_its_cards_back_together_and_stays_open_for_the_one_left(door, notes, ledger, lang):
    rid = _run_of_flips(door, notes, ledger, lang)
    door.open_.add(LAST)
    got = card_sound.undo(notes, ledger, rid)
    assert got["emptied"] == ALL[:-1] and got["kept"] == {LAST: sa.NOT_APPLIED}
    assert door.asked.count("notesInfo") <= len(ALL) + 2, "51 cards never cost 51 questions more"
    assert card_sound.run_record(ledger, rid)["state"] == sa.DONE
    door.open_.clear()
    assert card_sound.undo(notes, ledger, rid)["emptied"] == [LAST]
    assert {door.notes[n]["fields"]["IsSentenceCard"] for n in ALL} == {"x"}
    assert card_sound.run_record(ledger, rid)["state"] == sa.UNDONE


def test_the_sounds_undo_says_anki_did_not_take_it_and_offers_itself_again(monkeypatch):
    monkeypatch.setattr(card_sound, "act", lambda *a, **k: {"emptied": ALL[:-1], "kept": {LAST: sa.NOT_APPLIED}})
    got = card_sound.press_undo("ja", "r1", {})
    assert (got["ok"], got["say"], got["again"]) == (False, sa.NOT_APPLIED, True)
    monkeypatch.setattr(card_sound, "act", lambda *a, **k: {"emptied": ALL[:-1], "kept": {LAST: "changed since"}})
    assert card_sound.press_undo("ja", "r1", {}) == {"ok": True, "emptied": 50, "kept": 1, "say": None}


# --------------------------------------------------------------------------- #
# 2 · A reading corrected by hand stops the Undo
# --------------------------------------------------------------------------- #
FILLED = {"ja": "新[あたら]しい 行[ぎょう]", "zh": "新[xīn]的 一行[yīháng]"}       # Backfill's reading of the new line
BY_HAND = {"ja": "新[あら]たな 行[くだり]", "zh": "新[xīn]的 一行[yīxíng]"}         # the learner's


def _backfill(anki, lang, reading=None):
    """Backfill's fill of the sentence's reading: its line in the first-touch journal, then the field."""
    from modules.junban import first_touch
    after = reading or FILLED[lang]
    first_touch.note(lang, "backfill", "User 1", "Mining", fields={
        900: {"SentenceFurigana": {"before": _value(anki, "SentenceFurigana"), "after": after}}})
    anki.notes_[900]["fields"]["SentenceFurigana"]["value"] = after


def _fields(anki):
    return {k: v["value"] for k, v in anki.notes_[900]["fields"].items()}


def _kept_in(tmp_path, monkeypatch):
    monkeypatch.setattr(swap, "kept_folder", lambda: str(tmp_path / "swap-kept"))


@LANGS
@pytest.mark.parametrize("filled_first", [False, True], ids=["typed", "Backfill's corrected"])
def test_a_reading_corrected_by_hand_is_never_undone_over(ledger, lang, tmp_path, monkeypatch, filled_first):
    """Before: any later reading passed as Backfill's; the Undo wrote the old one over the learner's."""
    _kept_in(tmp_path, monkeypatch)
    anki, _first, row = _swapped(ledger, lang, tmp_path, monkeypatch)
    if filled_first:
        _backfill(anki, lang)
    anki.notes_[900]["fields"]["SentenceFurigana"]["value"] = BY_HAND[lang]
    before = _fields(anki)
    with pytest.raises(tidy.Refused) as refused:
        swap.undo(anki, ledger, lang, row["id"])
    assert refused.value.say == swap.CHANGED and _fields(anki) == before
    assert (_row(ledger, row["id"])["state"], sa.record(ledger, row["wrote"])["state"]) == (swap.MADE, sa.DONE)
    anki.notes_[900]["fields"]["SentenceFurigana"]["value"] = ""            # taken off again: nothing of theirs there
    assert swap.undo(anki, ledger, lang, row["id"])["undone"]


@LANGS
def test_backfills_reading_goes_with_the_swap_on_a_card_that_had_none(ledger, lang, tmp_path, monkeypatch):
    """Before: a blank reading was left out of the swap's record, so after an Undo the old sentence stood over the new
    line's reading."""
    _kept_in(tmp_path, monkeypatch)
    from tests.connect import test_full_swap
    def bare(anki, lang_):
        _card(anki, lang_).notes_[900]["fields"]["SentenceFurigana"]["value"] = ""
        return anki
    monkeypatch.setattr(test_full_swap, "_card", bare)
    anki, _first, row = _swapped(ledger, lang, tmp_path, monkeypatch)
    _backfill(anki, lang)
    assert swap.undo(anki, ledger, lang, row["id"])["undone"]
    assert _fields(anki) == _fields(bare(SwapAnki(), lang))


@LANGS
def test_with_no_one_to_ask_whose_a_reading_is_it_stays(ledger, lang, tmp_path, monkeypatch):
    _kept_in(tmp_path, monkeypatch)
    anki, _first, row = _swapped(ledger, lang, tmp_path, monkeypatch)
    _backfill(anki, lang)
    assert sa.undo(anki, ledger, row["wrote"])["kept"] == {900: "changed since"}
    assert _value(anki, "SentenceFurigana") == FILLED[lang]


@LANGS
def test_a_swap_that_changed_the_reading_alone_is_still_undone(ledger, lang):
    """The same sentence again: its old words are there before the Undo too, which is no Undo done already."""
    anki = _card(SwapAnki(), lang)
    same = {"Sentence": _value(anki, "Sentence"), "SentenceFurigana": ""}
    got = sa.replace(anki, ledger, 900, same, {f: _value(anki, f) for f in same}, loose=("SentenceFurigana",))
    assert _value(anki, "SentenceFurigana") == "" and sa.undo(anki, ledger, got["id"])["emptied"] == [900]
    assert _value(anki, "SentenceFurigana") == "AJTの色[いろ]"


@LANGS
def test_a_fill_from_before_the_swap_is_no_proof_of_the_reading_after_it(ledger, lang, tmp_path, monkeypatch):
    _kept_in(tmp_path, monkeypatch)
    monkeypatch.setattr("modules.junban.first_touch.time.time", lambda: 1_700_000_000.0)
    _backfill(_card(SwapAnki(), lang), lang, BY_HAND[lang])
    anki, _first, row = _swapped(ledger, lang, tmp_path, monkeypatch)
    anki.notes_[900]["fields"]["SentenceFurigana"]["value"] = BY_HAND[lang]
    with pytest.raises(tidy.Refused):
        swap.undo(anki, ledger, lang, row["id"])


@LANGS
def test_an_undo_cut_off_after_its_write_finishes_though_the_old_lines_reading_was_filled_since(
        ledger, lang, tmp_path, monkeypatch):
    _kept_in(tmp_path, monkeypatch)
    anki, _first, row = _swapped(ledger, lang, tmp_path, monkeypatch)

    class Killed(BaseException):
        pass

    def ended(*_a, **_k):
        raise Killed()
    with monkeypatch.context() as m, pytest.raises(Killed):
        m.setattr(sa, "_close_back", ended)
        swap.undo(anki, ledger, lang, row["id"])
    anki.notes_[900]["fields"]["SentenceFurigana"]["value"] = BY_HAND[lang]
    before = _fields(anki)
    assert swap.undo(anki, ledger, lang, row["id"])["undone"]
    assert _fields(anki) == before and _row(ledger, row["id"])["state"] == swap.UNDONE


@LANGS
def test_a_swap_cut_off_then_its_reading_typed_is_finished_on_that_card(ledger, lang, tmp_path, monkeypatch):
    """Connect ended between the write and its tags; the learner typed a reading before its next look. Putting the card
    back would lose it, and leaving it read its new sentence as a hand edit: a second card."""
    _kept_in(tmp_path, monkeypatch)
    anki = _card(SwapAnki(), lang)
    _made_by_connect(ledger, lang)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)

    class Killed(BaseException):
        pass

    def ended(*_a, **_k):
        raise Killed()
    with monkeypatch.context() as m, pytest.raises(Killed):
        m.setattr(anki, "tag", ended)
        swap.write_in_place(anki, ledger, row, _rendered(tmp_path, lang), MAPPING, swap.kept_folder())
    anki.notes_[900]["fields"]["SentenceFurigana"]["value"] = BY_HAND[lang]
    row, before = _row(ledger, row["id"]), _fields(anki)
    assert swap.write_in_place(anki, ledger, row, _rendered(tmp_path, lang), MAPPING, swap.kept_folder()) == (
        swap.IN_PLACE, 900)
    assert _fields(anki) == before and swap.SWAP_TAG in anki.notes_[900]["tags"]
    assert sa.record(ledger, row["wrote"])["state"] == sa.DONE and "sl-old.mp3" not in anki.media
    anki.notes_[900]["fields"]["SentenceFurigana"]["value"] = ""
    assert sa.undo(anki, ledger, row["wrote"])["emptied"] == [900]
    assert _fields(anki) == _fields(_card(SwapAnki(), lang)) and anki.media["sl-old.mp3"] == b"ID3 old clip"


@LANGS
@pytest.mark.parametrize("state", [sa.DONE, sa.WRITING])
def test_a_swap_whose_job_ended_keeps_the_card_with_its_typed_reading(ledger, lang, tmp_path, monkeypatch, state):
    """The card was rewritten, Connect ended before it was on record, and the job never came back to it (its video
    gone). With a reading typed since, the card can't be put back: the swap is made with it, never a second card."""
    from tests.connect.test_kantan_sl_swap import Steps
    _kept_in(tmp_path, monkeypatch)
    anki = _card(SwapAnki(), lang)
    _made_by_connect(ledger, lang)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    swap.write_in_place(anki, ledger, row, _rendered(tmp_path, lang), MAPPING, swap.kept_folder())
    wrote = _row(ledger, row["id"])["wrote"]
    sa._write_record(ledger, wrote, dict(sa.record(ledger, wrote), state=state))
    anki.notes_[900]["fields"]["SentenceFurigana"]["value"] = BY_HAND[lang]
    before = _fields(anki)
    ledger.end_batch(row["job_id"], 1, "uncertain")
    ledger.set_state(row["job_id"], "failed", reason="the video is gone")
    other = ledger.queue_swap(lang, 77, row["word"], row["reading"] or "", row["at"])   # the word's other card, swapped since
    ledger.end_batch(other, 1, "done", [{"word": row["word"], "reading": row["reading"] or "", "outcome": "made",
                                         "note_id": 901, "sentence": "x"}])
    ledger.set_state(other, "done")
    gone = ledger.queue_swap(lang, 78, row["word"], row["reading"] or "", row["at"])    # ... and one taken back: no card
    ledger.set_state(gone, "dropped", reason="taken back")
    for _look in range(2):
        swap.look(Steps(), ledger, lang, store_id="s1", anki=anki, files=5)
    now = _row(ledger, row["id"])
    assert (now["state"], now["kind"], now["new_note"], now["wrote"]) == (swap.MADE, swap.IN_PLACE, 900, wrote)
    assert now["job_id"] == row["job_id"] and [o["note_id"] for o in ledger.outcomes(other)] == [901]
    assert sorted(anki.notes_) == [900] and _fields(anki) == before
    assert (anki.cards_[9000]["queue"], anki.cards_[9000]["flags"]) == (0, 0), "back in reviews, as any swap made"
    anki.notes_[900]["fields"]["SentenceFurigana"]["value"] = ""
    assert swap.undo(anki, ledger, lang, row["id"])["undone"]
    assert _fields(anki) == _fields(_card(SwapAnki(), lang))


@LANGS
def test_another_line_asked_after_that_stop_goes_on_the_same_card_too(ledger, lang, tmp_path, monkeypatch):
    from tests.connect.test_kantan_sl_swap import Steps
    _kept_in(tmp_path, monkeypatch)
    anki = _card(SwapAnki(), lang)
    _made_by_connect(ledger, lang)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    swap.write_in_place(anki, ledger, row, _rendered(tmp_path, lang), MAPPING, swap.kept_folder())
    anki.notes_[900]["fields"]["SentenceFurigana"]["value"] = BY_HAND[lang]
    ledger.end_batch(row["job_id"], 1, "uncertain")
    ledger.set_state(row["job_id"], "failed", reason="the video is gone")
    third = {"ja": "図書館でまんがを借りてきた。", "zh": "我们明天再来吧。"}[lang]
    swap._set(ledger, row["id"], next_line=swap.json.dumps({"line_id": "8:1", "line": third, "page_line": None}))
    monkeypatch.setattr(swap, "_resolve_line_id", lambda *a, **k: (8, third))
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: (8, third))
    for _look in range(2):
        swap.look(Steps(), ledger, lang, store_id="s1", anki=anki, files=5)
    now = _row(ledger, row["id"])
    assert (now["state"], now["kind"], now["kind_why"], now["line"]) == (swap.QUEUED, swap.IN_PLACE, None, third)
    assert _value(anki, "SentenceFurigana") == BY_HAND[lang]


# --------------------------------------------------------------------------- #
# 3 · A field saved in Anki while clips are stored isn't written over
# --------------------------------------------------------------------------- #
def _saves(door, after, n, **fields):
    """The learner saves `fields` of note `n` once, right after Anki's first `after`."""
    def hands(action, _p):
        if action == after:
            door.when = None
            door.notes[n]["fields"].update(fields)
    door.when = hands


@LANGS
@pytest.mark.parametrize("n", [FIRST + 1, LAST], ids=["the first 50", "the last one"])
def test_a_sound_saved_while_clips_are_stored_is_never_written_over(door, notes, ledger, lang, tmp_path, n):
    clips = _silent_cards(door, lang, tmp_path)
    _saves(door, "storeMediaFile", n, SentenceAudio="[sound:my-own.mp3]")
    got = sa.fill(notes, ledger, clips)
    assert n not in got["filled"] and len(got["filled"]) == 50 and got["skipped"] == {n: sa.HAS_AUDIO}
    assert _sound(door, n) == "[sound:my-own.mp3]" and sa.TAG not in door.notes[n]["tags"]
    assert sa.clip_name(clips[n])[0] not in door.media, "its clip, stored for nothing, is taken out again"
    assert str(n) not in sa.record(ledger, got["id"])["notes"]
    assert sa.undo(notes, ledger, got["id"])["emptied"] == got["filled"] and _sound(door, n) == "[sound:my-own.mp3]"


@LANGS
def test_a_kept_translation_edited_meanwhile_is_never_written_over(door, notes, ledger, lang, monkeypatch):
    """The 51st card's old translation, kept behind the mark for a fresh one, is rewritten by hand while the first
    ones are written: still marked, but not what was read."""
    for n in ALL:
        door.add(n, Sentence=CASES[lang][1], Hint=swap.MARK + "the old line's")
    monkeypatch.setattr(sa, "CHUNK", 17)                # (the others looked at again with it still hold their old line)
    _saves(door, "updateNoteFields", LAST, Hint=swap.MARK + "mine")
    got = sa.fill(notes, ledger, None, field="Hint", tag="t", texts={n: "the new line's" for n in ALL}, marked=swap.MARK)
    assert got["filled"] == ALL[:-1] and got["skipped"] == {LAST: sa.CHANGED}
    assert door.notes[LAST]["fields"]["Hint"] == swap.MARK + "mine"


@LANGS
def test_a_lone_card_saved_meanwhile_leaves_nothing_behind(door, notes, ledger, lang, tmp_path):
    clips = _silent_cards(door, lang, tmp_path, [FIRST])
    _saves(door, "storeMediaFile", FIRST, SentenceAudio="[sound:my-own.mp3]")
    assert sa.fill(notes, ledger, clips) == {"id": None, "filled": [], "skipped": {FIRST: sa.HAS_AUDIO}}
    assert door.media == {} and not sa.pending(ledger) and "updateNoteFields" not in door.asked


@LANGS
@pytest.mark.parametrize("gone", [False, True], ids=["edited", "deleted"])
def test_a_sentence_saved_while_its_clip_is_stored_stops_the_swap(door, notes, ledger, lang, tmp_path, gone):
    """Before: the swap wrote over it, and its Undo gave the sentence from before the edit."""
    _word, old, other = CASES[lang]
    door.add(FIRST, Sentence=old, SentenceAudio="[sound:old.mp3]")
    door.media["old.mp3"] = "SUQz"
    clip = tmp_path / "new.mp3"
    clip.write_bytes(b"ID3 " + other.encode("utf-8"))
    mine = old + {"ja": "（直した）", "zh": "（改）"}[lang]
    _saves(door, "storeMediaFile", FIRST, Sentence=mine)
    if gone:
        door.when = lambda action, _p: door.notes.pop(FIRST, None) if action == "storeMediaFile" else None
    got = sa.replace(notes, ledger, FIRST, {"Sentence": other, "SentenceAudio": "[sound:new.mp3]"},
                     {"Sentence": old, "SentenceAudio": "[sound:old.mp3]"}, media={"new.mp3": str(clip)},
                     keep_dir=str(tmp_path / "kept"), tag="t")
    assert got == {"id": None, "filled": [], "skipped": {FIRST: sa.GONE if gone else sa.CHANGED}}
    assert door.media == {"old.mp3": "SUQz"} and not sa.pending(ledger) and "updateNoteFields" not in door.asked
    assert gone or door.notes[FIRST] == {"fields": {"Sentence": mine, "SentenceAudio": "[sound:old.mp3]"}, "tags": []}


@LANGS
def test_a_swap_whose_sentence_was_saved_meanwhile_leaves_that_card_to_the_learner(ledger, lang, tmp_path, monkeypatch):
    _kept_in(tmp_path, monkeypatch)
    anki = _card(SwapAnki(), lang)
    _made_by_connect(ledger, lang)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    store, mine = anki.store, CASES[lang][1] + "。"

    def stored(name, data):
        anki.notes_[900]["fields"]["Sentence"]["value"] = mine
        return store(name, data)
    monkeypatch.setattr(anki, "store", stored)
    assert swap.write_in_place(anki, ledger, row, _rendered(tmp_path, lang), MAPPING, swap.kept_folder()) == (
        swap.NEW_CARD, swap.HAND_EDITED)
    assert _value(anki, "Sentence") == mine and _row(ledger, row["id"])["wrote"] is None
    assert sorted(anki.media) == ["sl-old.mp3", "sl-old.webp"]


@LANGS
@pytest.mark.parametrize("what", ["a fill", "a swap"])
def test_a_review_begun_while_clips_are_stored_still_stops_the_write(door, notes, ledger, lang, tmp_path, what):
    clips = _silent_cards(door, lang, tmp_path, [FIRST])
    door.when = lambda action, _p: setattr(door, "reviewing", door.reviewing or action == "storeMediaFile")
    with pytest.raises(sa.Reviewing):
        if what == "a fill":
            sa.fill(notes, ledger, clips)
        else:
            sa.replace(notes, ledger, FIRST, {"SentenceAudio": "[sound:n.mp3]"}, {"SentenceAudio": ""},
                       media={"n.mp3": clips[FIRST]})
    assert _sound(door, FIRST) == "" and len(sa.pending(ledger)) == 1


@LANGS
def test_a_sound_saved_between_two_writes_is_never_written_over(door, notes, ledger, lang, tmp_path):
    """Before: the cards were looked at 50 at a time, so the last of them stood unread while the others were written."""
    clips = _silent_cards(door, lang, tmp_path, ALL[:3])
    _saves(door, "updateNoteFields", ALL[2], SentenceAudio="[sound:my-own.mp3]")
    got = sa.fill(notes, ledger, clips)
    assert got["filled"] == ALL[:2] and got["skipped"] == {ALL[2]: sa.HAS_AUDIO}
    assert _sound(door, ALL[2]) == "[sound:my-own.mp3]" and sa.TAG not in door.notes[ALL[2]]["tags"]
    assert sa.undo(notes, ledger, got["id"])["emptied"] == ALL[:2] and _sound(door, ALL[2]) == "[sound:my-own.mp3]"


@LANGS
def test_the_look_before_a_write_costs_one_question_a_sound_and_one_a_chunk_of_texts(door, notes, ledger, lang, tmp_path,
                                                                                               monkeypatch):
    clips = _silent_cards(door, lang, tmp_path)
    sa.fill(notes, ledger, clips)
    assert door.asked.count("multi") == 2 and door.asked.count("notesInfo") == 2 + len(ALL) - 2
    door.asked.clear()
    monkeypatch.setattr(sa, "CHUNK", 17)                # the 51 in three groups: the first was read just now
    sa.fill(notes, ledger, None, field="Hint", tag="u", texts={n: "x" for n in ALL})
    assert door.asked.count("multi") == 2 and door.asked.count("notesInfo") == 2
    for n in ALL:
        door.notes[n]["fields"]["Hint"] = ""
    door.asked.clear()
    got = sa.replace(notes, ledger, FIRST, {"Hint": "x"}, {"Hint": ""}, tag="t")
    assert got["filled"] == [FIRST] and door.asked == ["guiReviewActive", "guiReviewActive", "notesInfo", "multi",
                                                       "updateNoteFields", "notesInfo", "addTags"]


# か + U+3099; a compatibility 隣. Anki keeps a text composed (26.9.2, DevTest: both). An AI's translation reaches `fill`
# as given; Anki Miner 3.15's render composes its lines itself, so a swap's are only so by an older one.
LOOSE_TEXT = {"ja": "か\u3099っこうの本を借りてもいいですか。", "zh": "我们\uf9b5子上再来吧。"}


@LANGS
def test_a_line_anki_composes_is_written_found_again_and_undone(door, notes, ledger, lang):
    """Before: read back raw, such a write was *not applied*: its record closed while the card had changed."""
    new, old = LOOSE_TEXT[lang], CASES[lang][1]
    door.add(FIRST, Sentence=old, Hint="")
    got = sa.replace(notes, ledger, FIRST, {"Sentence": new}, {"Sentence": old}, tag="t")
    assert got["filled"] == [FIRST] and door.notes[FIRST]["tags"] == ["t"]
    now = door.notes[FIRST]["fields"]["Sentence"]
    assert now == unicodedata.normalize("NFC", new) != new
    assert sa.holds_written(notes.notes([FIRST])[0], sa.record(ledger, got["id"]), FIRST)
    assert swap.sentences.same_line(new, [now]), "the ledger's line and the card's are one line"
    assert sa.undo(notes, ledger, got["id"])["emptied"] == [FIRST] and door.notes[FIRST]["fields"]["Sentence"] == old
    filled = sa.fill(notes, ledger, None, field="Hint", tag="t", texts={FIRST: new})
    assert filled["filled"] == [FIRST] and sa.undo(notes, ledger, filled["id"])["emptied"] == [FIRST]
    assert door.notes[FIRST]["fields"]["Hint"] == ""


@LANGS
def test_a_swap_to_such_a_line_is_made_on_that_card_and_undone(ledger, lang, tmp_path, monkeypatch):
    _kept_in(tmp_path, monkeypatch)
    anki = _card(SwapAnki(), lang)
    _made_by_connect(ledger, lang)
    _entry, row = _to_job(ledger, lang, anki, monkeypatch)
    rendered = _rendered(tmp_path, lang)
    rendered["fields"]["Sentence"] = LOOSE_TEXT[lang]
    update = anki.update
    monkeypatch.setattr(anki, "update", lambda n, f: update(n, {k: unicodedata.normalize("NFC", v) for k, v in f.items()}))
    assert swap.write_in_place(anki, ledger, row, rendered, MAPPING, swap.kept_folder()) == (swap.IN_PLACE, 900)
    row = _row(ledger, row["id"])
    assert swap.written(anki, ledger, row) == 900
    assert sa.undo(anki, ledger, row["wrote"])["emptied"] == [900]


# --------------------------------------------------------------------------- #
# 4 · An Undo of a finished swap tells the sync
# --------------------------------------------------------------------------- #
@pytest.fixture
def owed(monkeypatch):
    """The syncs owed, by *Undo* as *Needs you* presses it."""
    from app.connect import undo as undoing
    out = []
    monkeypatch.setattr(undoing, "owe_sync", out.append)
    monkeypatch.delenv("SURASURA_NO_ANKI_SYNC", raising=False)
    return out


def _press(anki, lang, row, monkeypatch):
    monkeypatch.setattr(swap, "AnkiSwap", lambda url: anki)
    return swap.act_undo({"junban_deck": "Mining"}, lang, row["id"])


@LANGS
def test_an_undo_of_a_swap_owes_ankis_sync_once_and_a_refused_one_none(ledger, lang, tmp_path, monkeypatch, owed):
    """Before: the old sentence was back on this computer alone until some other write synced."""
    _kept_in(tmp_path, monkeypatch)
    anki, _first, row = _swapped(ledger, lang, tmp_path, monkeypatch)
    anki.editor_open.add(900)
    assert _press(anki, lang, row, monkeypatch) == {"why": sa.NOT_APPLIED, "again": True} and owed == []
    anki.editor_open.clear()
    anki.notes_[900]["fields"]["SentenceFurigana"]["value"] = BY_HAND[lang]
    assert _press(anki, lang, row, monkeypatch) == {"why": swap.CHANGED} and owed == []
    anki.notes_[900]["fields"]["SentenceFurigana"]["value"] = ""
    assert _press(anki, lang, row, monkeypatch)["undone"] and owed == [{"junban_deck": "Mining"}]
    assert _press(anki, lang, row, monkeypatch) == {"why": swap.ALREADY} and len(owed) == 1


@LANGS
def test_an_undo_whose_own_record_failed_still_owes_the_sync_and_its_second_press_none(ledger, lang, tmp_path,
                                                                                       monkeypatch, owed):
    _kept_in(tmp_path, monkeypatch)
    anki, _first, row = _swapped(ledger, lang, tmp_path, monkeypatch)
    with monkeypatch.context() as m, pytest.raises(OSError):
        m.setattr(swap.swap_queue, "undone", lambda *a: (_ for _ in ()).throw(OSError("the disk is full")))
        _press(anki, lang, row, monkeypatch)
    assert len(owed) == 1, "Anki's card is back already: that is to be synced"
    assert _press(anki, lang, row, monkeypatch)["undone"] and len(owed) == 1


@LANGS
def test_putting_old_cards_away_and_undo_all_owe_the_sync_only_when_a_card_changed(ledger, lang, monkeypatch, owed):
    """*Put away* (Needs you) suspends the older cards of earlier swaps, its *Undo all* gives them back."""
    monkeypatch.setattr(swap, "AnkiSwap", lambda url: SwapAnki())
    settings, cards = {"junban_deck": "Mining"}, [0]
    monkeypatch.setattr(swap, "mend", lambda *a: {"words": cards[0], "cards": cards[0]})
    monkeypatch.setattr(swap, "mend_undo", lambda *a: cards[0])
    assert swap.act_mend(settings, lang, [1]) == {"words": 0, "cards": 0}
    assert swap.act_mend_undo(settings, lang) == {"back": 0} and owed == []
    cards[0] = 2
    assert swap.act_mend(settings, lang, [1])["cards"] == 2 and owed == [settings]
    assert swap.act_mend_undo(settings, lang) == {"back": 2} and owed == [settings] * 2


@LANGS
def test_an_undo_of_a_swaps_new_card_owes_the_sync_too(ledger, lang, monkeypatch, owed):
    from tests.connect.test_kantan_sl_swap import SHOWN, _made_swap
    anki, swap_id = _made_swap(ledger, monkeypatch, lang, home=None, deck=SHOWN)
    monkeypatch.setattr(swap, "AnkiSwap", lambda url: anki)
    assert swap.act_undo({}, lang, swap_id) == {"why": swap.KEPT} and owed == []
    shown = {"junban_deck": SHOWN, "junban_scope": "deck"}
    assert swap.act_undo(shown, lang, swap_id)["undone"] and owed == [shown]
