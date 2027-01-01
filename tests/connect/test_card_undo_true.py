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
            self.notes[note["id"]]["fields"].update(note["fields"])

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
    assert door.asked.count("notesInfo") == 2, "one read for all of them, not one a note"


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
    for _look in range(2):
        swap.look(Steps(), ledger, lang, store_id="s1", anki=anki, files=5)
    now = _row(ledger, row["id"])
    assert (now["state"], now["kind"], now["new_note"], now["wrote"]) == (swap.MADE, swap.IN_PLACE, 900, wrote)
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
