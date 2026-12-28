"""Writing through Torii (`app/torii.writing`): a learner's press with Anki closed.

What a wrong answer would cost, in order:
  * a card changed in another profile, or by an action nobody tried: the route takes the named ones alone, says whose
    collection it means with every call, and holds the write lock as ever;
  * a change made twice, or lost without a word: an answer that never came is Anki closed, and nothing is sent again;
  * anything at all changed for a learner without it.

No service runs here: a fake wire (`Wire`) answers for both addresses, over real Japanese and Chinese words.
"""
import json
import sys
import urllib.error
from unittest import mock

import pytest

from app import anki_connect, anki_sync, torii
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)
from tests.test_torii import ANKI, PORT, TORII, _entry, _library, started  # noqa: F401

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Torii is a Windows program: find() is None elsewhere")


class Reply:
    def __init__(self, body):
        self.body = json.dumps(body).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def read(self):
        return self.body


class Wire:
    """AnkiConnect (`anki`) and Torii behind `urlopen`: a `mind` each ({action: answer or call}), None = closed.
    `sent`: (port, the request, its time limit)."""

    def __init__(self, shut=None, anki=None, mode="shut", profile="Yuki"):
        self.minds = {PORT: shut, 18765: anki}
        self.minds[PORT] = shut and dict({"toriiStatus": {"mode": mode}, "getActiveProfile": profile,
                                          "requestPermission": {"permission": "granted", "version": 6}}, **shut)
        self.sent = []

    def __call__(self, request, timeout=None):
        asked, port = json.loads(request.data.decode("utf-8")), int(request.full_url.rsplit(":", 1)[1])
        self.sent.append((port, asked, timeout))
        if self.minds[port] is None:
            raise urllib.error.URLError(ConnectionRefusedError(10061, "No connection could be made"))
        said = self.minds[port][asked["action"]]
        said = said(**asked["params"]) if callable(said) else said
        if isinstance(said, Exception):
            raise said
        return Reply(said if isinstance(said, dict) and "error" in said else {"result": said, "error": None})

    def writes(self, port=PORT):
        return [(a, t) for p, a, t in self.sent if p == port and a["action"] not in anki_connect.READ_ACTIONS]


@pytest.fixture
def shut(started, monkeypatch):  # noqa: F811
    """A learner whose Anki is closed, with a Torii: `shut(mind, ...)` -> its wire."""
    _library()

    def on(mind, **more):
        wire = Wire(mind, **more)
        monkeypatch.setattr("urllib.request.urlopen", wire)
        return wire
    _entry()
    return on


def _press(url=ANKI, action="changeDeck", **params):
    with torii.writing(url, "ja"), anki_connect.writer("a test"):
        return anki_connect.invoke(action, url, **(params or {"cards": [1], "deck": "日本語"}))


def test_a_press_with_anki_closed_goes_to_torii_named_and_only_into_its_own_profile(shut):
    wire = shut({"changeDeck": None})
    _press()
    (asked, limit), = wire.writes()
    assert asked["torii"] == {"client": "Surasura", "ownProfile": True}
    assert limit >= 60, "it may wait for Anki (12 s) and for a sync (20 s) first"
    assert wire.writes(18765) == []


def test_only_a_named_action_and_only_under_the_write_lock(shut):
    wire = shut({"addNotes": [5], "deleteNotes": None, "multi": [], "changeDeck": None})
    hidden = [{"action": "changeDeck", "params": {"cards": [1], "deck": "日本語"}}, {"action": "addNotes", "params": {}}]
    for action, params in (("addNotes", {"notes": []}), ("deleteNotes", {"notes": [5]}), ("multi", {"actions": hidden})):
        with pytest.raises(anki_connect.AnkiError) as said:
            _press(action=action, **params)
        assert said.value.kind == "refused"
    with torii.writing(ANKI, "ja"), pytest.raises(anki_connect.AnkiError) as said:
        anki_connect.invoke("changeDeck", ANKI, cards=[1], deck="日本語")
    assert said.value.kind == "refused" and wire.writes() == []


def test_a_new_note_goes_and_the_media_folder_is_read_without_the_lock(shut):
    wire = shut({"addNote": 1700000000000, "getMediaFilesNames": ["借りる.mp3"]})
    assert _press(action="addNote", note={"fields": {"Front": "借りる"}}) == 1700000000000
    with torii.writing(ANKI, "ja"):
        assert anki_connect.invoke("getMediaFilesNames", ANKI, pattern="借りる.mp3") == ["借りる.mp3"]
    assert [a["action"] for a, _ in wire.writes()] == ["addNote"]


def test_a_read_through_it_still_writes_nothing(shut):
    wire = shut({"changeDeck": None})
    with anki_connect.through(PORT), anki_connect.writer("a test"), pytest.raises(anki_connect.AnkiError) as said:
        anki_connect.invoke("changeDeck", ANKI, cards=[1], deck="日本語")
    assert said.value.kind == "refused" and wire.writes() == []
    with pytest.raises(anki_connect.AnkiError):
        _press(url=TORII)                           # its address typed in by hand: as before
    assert wire.writes() == []


@pytest.mark.parametrize("held", [{"mode": "open"}, {"mode": "blocked"}, {"mode": "waiting"}, {"profile": "Taro"}],
                         ids=["anki-just-opened", "a-version-or-full-sync", "anki-half-open", "another-profile"])
def test_what_is_held_is_a_closed_anki_and_nothing_is_written(shut, held):
    wire = shut({"changeDeck": None}, **held)
    with pytest.raises(anki_connect.AnkiError) as said:
        _press()
    assert said.value.kind == "offline" and wire.writes() == []


@pytest.mark.parametrize("code, busy", [("other_profile", False), ("no_ankiconnect", False), ("full_sync", False),
                                        ("uncertain", False), ("anki_busy", True)])
def test_its_refusals_are_a_closed_or_busy_anki_in_its_own_words_and_sent_once(shut, code, busy):
    why = "Anki has another profile open, so it wasn't done."
    wire = shut({"changeDeck": {"result": None, "error": why, "torii": {"code": code}}})
    with pytest.raises(anki_connect.AnkiError) as said:
        _press()
    assert (said.value.kind, str(said.value), anki_connect.is_busy(said.value)) == ("offline", why, busy)
    assert len(wire.writes()) == 1


def test_a_torii_that_dies_with_the_write_in_hand_is_a_closed_anki_and_nothing_is_sent_again(shut):
    wire = shut({"changeDeck": ConnectionResetError(10054, "reset")})
    with pytest.raises(anki_connect.AnkiError) as said:
        _press()
    assert said.value.kind == "offline" and len(wire.writes()) == 1


def test_with_anki_open_or_without_torii_the_write_is_the_same_as_ever(shut, monkeypatch):
    wire = shut({"changeDeck": None}, anki={"requestPermission": {"permission": "granted", "version": 6}, "changeDeck": None})
    _press()
    (asked, limit), = wire.writes(18765)
    assert set(asked) == {"action", "version", "params"} and limit == 30 and wire.writes() == []
    monkeypatch.setattr(torii, "find", lambda: None)
    wire = shut({"changeDeck": None})
    with pytest.raises(anki_connect.AnkiError):
        _press()
    assert [a["action"] for _p, a, _t in wire.sent] == ["changeDeck"] and wire.writes() == [], "no probe, nothing more"


# --- *Move them to your deck* (`connect/decks`) and its Undo --------------------------------------------------------- #
OURS, THEIRS = "Japanese::Mining Deck", "Japanese::Anki Miner"


def _decks(cards):
    """An Anki of three calls: `cards` {card id: its deck}; a note is its card's id."""
    def of(cards_):
        out = {}
        for c in cards_:
            out.setdefault(cards[c], []).append(c)
        return out
    return {"requestPermission": {"permission": "granted", "version": 6}, "guiReviewActive": False,
            "findCards": lambda query: [c for c, d in cards.items() if d != OURS], "getDecks": lambda cards: of(cards),
            "cardsToNotes": lambda cards: list(cards), "deckNames": [OURS, THEIRS]}, cards


@pytest.mark.parametrize("made, undone", [("shut", "shut"), ("shut", "open"), ("open", "shut")])
def test_the_cards_move_to_your_deck_and_back_with_anki_closed(shut, monkeypatch, made, undone):
    """Pressed with Anki closed and undone with it open, and the other way round: the snapshot says where each came from."""
    from app.connect import decks
    monkeypatch.delenv("SURASURA_NO_ANKI_SYNC", raising=False)
    monkeypatch.setattr(decks, "_made", lambda language: [11, 12, 13])
    where = {11: THEIRS, 12: THEIRS, 13: OURS}
    mind = dict(_decks(where)[0], changeDeck=lambda cards, deck: where.update({c: deck for c in cards}))
    settings = {"junban_scope": "deck", "junban_deck": OURS, "junban_replan_deck": OURS, "junban_replan_language": "ja",
                "anki_connect_url": ANKI}

    def anki(state):
        return shut(mind, anki=mind if state == "open" else None)
    wire = anki(made)
    said = decks.move(settings, "ja", OURS)
    assert (said["ok"], said["moved"], where) == (True, 2, {11: OURS, 12: OURS, 13: OURS})
    assert [len(wire.writes(p)) for p in (PORT, 18765)] == ([1, 0] if made == "shut" else [0, 1])
    wire = anki(undone)
    back = decks.move_back(settings, said["id"])
    assert (back["ok"], back["back"], where) == (True, 2, {11: THEIRS, 12: THEIRS, 13: OURS})
    assert [len(wire.writes(p)) for p in (PORT, 18765)] == ([1, 0] if undone == "shut" else [0, 1])


def test_a_move_torii_dies_in_says_so_and_its_undo_puts_back_what_moved(shut, monkeypatch):
    from app.connect import decks
    monkeypatch.setattr(decks, "_made", lambda language: [11, 12])
    where = {11: THEIRS, 12: THEIRS}

    def half(cards, deck):
        where[11] = deck
        return ConnectionResetError(10054, "reset")
    settings = {"junban_scope": "deck", "junban_deck": OURS, "junban_replan_deck": OURS, "junban_replan_language": "ja",
                "anki_connect_url": ANKI}
    mind = _decks(where)[0]
    wire = shut(dict(mind, changeDeck=half))
    said = decks.move(settings, "ja", OURS)
    assert not said["ok"] and said["id"] and len(wire.writes()) == 1
    shut(dict(mind, changeDeck=lambda cards, deck: where.update({c: deck for c in cards})))
    assert decks.move_back(settings, said["id"])["back"] == 1 and where == {11: THEIRS, 12: THEIRS}


def test_a_tidy_with_anki_closed_asks_for_an_open_anki_before_the_first_card_moves():
    """Tidy moves the cards into a deck of its own, then has Anki export it. Torii takes the move and exports nothing: the
    cards would be left there. So it is refused before anything is asked of Anki at all."""
    from app.connect import tidy
    anki = mock.MagicMock()
    with anki_connect.through(PORT, writes=True), pytest.raises(tidy.Refused) as said:
        tidy.run(anki, None, "ja", [1])
    assert said.value.say == tidy.ANKI_CLOSED and anki.mock_calls == []


# --- A card swapped (`connect/swap`): the older card of a pair put away, and a swap's Undo ---------------------------- #
class Cards:
    """An Anki of notes with one card each (the card's id is the note's plus 1000), and its media. `calls`: each write."""

    def __init__(self, **notes):
        self.notes, self.media, self.calls = {}, {}, []
        for i, (word, tags) in enumerate(notes.items(), 1):
            self.notes[i] = {"fields": {"Expression": word, "Sentence": f"{word}。"}, "tags": set(tags), "queue": 2, "flags": 0}

    def _card(self, card):
        return self.notes[card - 1000]

    def mind(self):
        def note(n):
            got = self.notes[n]
            return {"noteId": n, "cards": [n + 1000], "tags": sorted(got["tags"]), "modelName": "Lapis",
                    "fields": {f: {"value": v, "order": i} for i, (f, v) in enumerate(got["fields"].items())}}

        def wrote(name, act):
            def do(**params):
                self.calls.append(name)
                return act(**params)
            return do

        def multi(actions):
            return [{"result": mind[a["action"]](**a["params"]), "error": None} for a in actions]

        def tag(notes, tags, on):
            for n in notes:
                (self.notes[n]["tags"].add if on else self.notes[n]["tags"].discard)(tags)
        mind = {
            "guiReviewActive": False, "multi": multi,
            "notesInfo": lambda notes: [note(n) if n in self.notes else {} for n in notes],
            "cardsInfo": lambda cards: [{"cardId": c, "note": c - 1000, "queue": self._card(c)["queue"], "type": 2,
                                         "flags": self._card(c)["flags"]} for c in cards],
            "findNotes": lambda query: [n for n, got in self.notes.items() for name in self.media
                                        if name in query and any(name in v for v in got["fields"].values())],
            "retrieveMediaFile": lambda filename: self.media.get(filename, False),
            "suspend": wrote("suspend", lambda cards: [self._card(c).update(queue=-1) for c in cards] and True),
            "unsuspend": wrote("unsuspend", lambda cards: [self._card(c).update(queue=2) for c in cards] and None),
            "addTags": wrote("addTags", lambda notes, tags: tag(notes, tags, True)),
            "removeTags": wrote("removeTags", lambda notes, tags: tag(notes, tags, False)),
            "updateNoteFields": wrote("updateNoteFields", lambda note: self.notes[note["id"]]["fields"].update(note["fields"])),
            "setSpecificValueOfCard": wrote("setSpecificValueOfCard", lambda card, keys, newValues: [
                self._card(card).update(zip(keys, newValues))] and [True]),
            "storeMediaFile": wrote("storeMediaFile", lambda filename, data, deleteExisting: (
                self.media.update({filename: data}), filename)[1]),
            "deleteMediaFile": wrote("deleteMediaFile", lambda filename: self.media.pop(filename, None) and None)}
        return mind


@pytest.fixture
def swaps(shut, monkeypatch):
    """`swaps(cards, **row)` -> (the ledger, a made swap's id): the old card is note 1, the new one note 2."""
    from app.connect import swap
    from app.connect.ledger import Ledger
    monkeypatch.delenv("SURASURA_NO_ANKI_SYNC", raising=False)
    books = []

    def made(**row):
        book = Ledger()
        books.append(book)
        swap.ensure(book)
        row = {"language": "ja", "word": "借りる", "old_note": 1, "old_card": 1001, "new_note": 2, "by": swap.BY_SWAP, "tagged": 1,
               "state": swap.MADE, "kind": swap.NEW_CARD, "at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-01T10:00:00Z", **row}
        with book.transaction():
            got = book.conn.execute(f"INSERT INTO swaps ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})", list(row.values()))
        return book, got.lastrowid
    yield made
    for book in books:
        book.close()


def _either(shut, cards, state):
    return shut(cards.mind(), anki=dict(cards.mind(), requestPermission={"permission": "granted", "version": 6})
                if state == "open" else None)


@pytest.mark.parametrize("made, undone", [("shut", "shut"), ("shut", "open"), ("open", "shut")])
def test_the_older_card_of_a_pair_is_put_away_and_comes_back_with_anki_closed(shut, swaps, made, undone):
    from app.connect import swap
    cards = Cards(借りる=["surasura::swapped"], 借りた=["mined"])
    _book, row = swaps()
    settings = {"anki_connect_url": ANKI}
    wire = _either(shut, cards, made)
    assert swap.act_mend(settings, "ja", [row]) == {"words": 1, "cards": 1}
    assert [cards.notes[n]["queue"] for n in (1, 2)] == [-1, 2] and cards.calls == ["suspend"]
    assert [len(wire.writes(p)) for p in (PORT, 18765)] == ([1, 0] if made == "shut" else [0, 1])
    wire = _either(shut, cards, undone)
    assert swap.act_mend_undo(settings, "ja") == {"back": 1}
    assert [cards.notes[n]["queue"] for n in (1, 2)] == [2, 2] and cards.calls == ["suspend", "unsuspend"]
    assert [len(wire.writes(p)) for p in (PORT, 18765)] == ([1, 0] if undone == "shut" else [0, 1])


def test_a_pair_torii_dies_on_is_finished_by_the_next_press(shut, swaps):
    from app.connect import swap
    cards = Cards(借りる=["surasura::swapped"], 借りた=["mined"])
    _book, row = swaps()
    wire = shut(dict(cards.mind(), suspend=ConnectionResetError(10054, "reset")))
    said = swap.act_mend({"anki_connect_url": ANKI}, "ja", [row])
    assert "why" in said and len(wire.writes()) == 1
    shut(cards.mind())
    assert swap.act_mend({"anki_connect_url": ANKI}, "ja", [row]) == {"words": 1, "cards": 1}
    assert cards.notes[1]["queue"] == -1


@pytest.mark.parametrize("state", ["shut", "open"])
def test_a_card_rewritten_in_place_gets_its_old_sentence_back_with_anki_closed(shut, swaps, tmp_path, state):
    """The swap's own record says what was there: the fields, the tags, the old clip; the new clip goes, no note names it."""
    from app import anki_connect as ac
    from app.connect import sentence_audio, swap
    cards = Cards(借りる=["mined", "surasura::sentence::old"])
    cards.notes[1]["fields"].update(Sentence="傘を借りる。", SentenceAudio="[sound:old.mp3]")
    cards.media["old.mp3"] = "b2xk"
    before = json.dumps(cards.notes, default=sorted), dict(cards.media)
    book, row = swaps(kind=swap.IN_PLACE, new_note=1)
    _either(shut, cards, "open")
    clip = tmp_path / "new.mp3"
    clip.write_bytes(b"new")
    new = {"Sentence": "本を借りる。", "SentenceAudio": "[sound:new.mp3]"}
    got = sentence_audio.replace(sentence_audio.AnkiConnectNotes(ANKI), book, 1, new, dict(cards.notes[1]["fields"]),
                                 media={"new.mp3": str(clip)}, keep_dir=str(tmp_path), tag=swap.SWAP_TAG,
                                 drop=("surasura::sentence",))
    swap._set(book, row, wrote=got["id"], job_id=1)
    assert set(cards.media) == {"new.mp3"} and cards.notes[1]["fields"]["Sentence"] == "本を借りる。"
    cards.calls.clear()
    wire = _either(shut, cards, state)
    assert swap.act_undo({"anki_connect_url": ANKI}, "ja", row)["undone"] is True
    assert (json.dumps(cards.notes, default=sorted), cards.media) == before
    assert cards.calls == ["storeMediaFile", "updateNoteFields", "removeTags", "addTags", "deleteMediaFile"]
    assert len(wire.writes(18765 if state == "open" else PORT)) == 5 and wire.writes(PORT if state == "open" else 18765) == []
    assert set(cards.calls) <= ac.SHUT_WRITES


def test_a_clip_another_card_still_plays_stays_when_a_swap_is_undone_with_anki_closed(shut, swaps, tmp_path):
    """Two cards on one line share its clip. The Undo asks who names it first: still played, it is not deleted."""
    from app.connect import sentence_audio, swap
    cards = Cards(借りる=["mined"], 本=["mined"])
    cards.notes[1]["fields"].update(Sentence="傘を借りる。", SentenceAudio="[sound:old.mp3]")
    cards.notes[2]["fields"].update(Sentence="本を借りる。", SentenceAudio="[sound:new.mp3]")
    cards.media.update({"old.mp3": "b2xk", "new.mp3": "bmV3"})
    book, row = swaps(kind=swap.IN_PLACE, new_note=1)
    _either(shut, cards, "open")
    clip = tmp_path / "new.mp3"
    clip.write_bytes(b"new")
    got = sentence_audio.replace(sentence_audio.AnkiConnectNotes(ANKI), book, 1,
                                 {"Sentence": "本を借りる。", "SentenceAudio": "[sound:new.mp3]"},
                                 dict(cards.notes[1]["fields"]), media={"new.mp3": str(clip)}, keep_dir=str(tmp_path),
                                 tag=swap.SWAP_TAG)
    swap._set(book, row, wrote=got["id"], job_id=1)
    cards.calls.clear()
    wire = _either(shut, cards, "shut")
    assert swap.act_undo({"anki_connect_url": ANKI}, "ja", row)["undone"] is True
    assert cards.notes[1]["fields"]["SentenceAudio"] == "[sound:old.mp3]" and wire.writes(18765) == []
    assert cards.media["new.mp3"] == "bmV3" and "deleteMediaFile" not in cards.calls


def test_undo_of_a_swap_that_made_a_card_asks_for_an_open_anki_before_anything_changes(shut, swaps):
    """Its new card goes with a backup Anki alone can make (Tidy's export)."""
    from app.connect import swap, tidy
    cards = Cards(借りる=["surasura::swapped"], 借りた=["mined"])
    _book, row = swaps()
    wire = shut(cards.mind())
    assert swap.act_undo({"anki_connect_url": ANKI}, "ja", row) == {"why": tidy.ANKI_CLOSED}
    assert wire.writes() == [] and cards.calls == []


def test_undo_whose_new_card_you_deleted_gives_the_old_one_back_with_anki_closed(shut, swaps):
    """Nothing left to delete, so nothing to back up: the old card out of its suspend, its flag and its tag off."""
    from app.connect import swap
    cards = Cards(借りる=["mined", "surasura::swapped"])
    cards.notes[1].update(queue=-1, flags=swap.GREEN)
    _book, row = swaps(took="[1001]")
    wire = shut(cards.mind())
    assert swap.act_undo({"anki_connect_url": ANKI}, "ja", row)["undone"] is True
    assert cards.notes[1] == {"fields": cards.notes[1]["fields"], "tags": {"mined"}, "queue": 2, "flags": 0}
    assert len(wire.writes()) == 3


def test_of_a_cards_values_only_its_flag_and_its_place_go_with_anki_closed(shut):
    """`setSpecificValueOfCard` reaches a card's whole schedule: here only what a writer opened."""
    wire = shut({"setSpecificValueOfCard": [True], "multi": [{"result": [True], "error": None}]})
    _press(action="setSpecificValueOfCard", card=1001, keys=["flags"], newValues=[0])
    assert len(wire.writes()) == 1
    for keys in (["ivl"], ["flags", "factor"], [], "flags", None):
        one = {"card": 1001, "keys": keys, "newValues": [1]}
        for action, params in (("setSpecificValueOfCard", one), ("multi", {"actions": [{"action": "setSpecificValueOfCard",
                                                                                      "params": one}]})):
            with pytest.raises(anki_connect.AnkiError) as said:
                _press(action=action, **params)
            assert said.value.kind == "refused"
    assert len(wire.writes()) == 1


def test_a_media_file_is_read_through_torii_as_any_read(shut):
    wire = shut({"retrieveMediaFile": "b2xk"})
    with anki_connect.through(PORT):
        assert anki_connect.invoke("retrieveMediaFile", ANKI, filename="old.mp3") == "b2xk"
    assert wire.writes() == []
