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
    wire = shut({"addNote": 5, "multi": [], "changeDeck": None})
    hidden = [{"action": "changeDeck", "params": {"cards": [1], "deck": "日本語"}}, {"action": "addNote", "params": {}}]
    for action, params in (("addNote", {"note": {}}), ("multi", {"actions": hidden})):
        with pytest.raises(anki_connect.AnkiError) as said:
            _press(action=action, **params)
        assert said.value.kind == "refused"
    with torii.writing(ANKI, "ja"), pytest.raises(anki_connect.AnkiError) as said:
        anki_connect.invoke("changeDeck", ANKI, cards=[1], deck="日本語")
    assert said.value.kind == "refused" and wire.writes() == []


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
