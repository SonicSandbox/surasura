# SPDX-License-Identifier: GPL-3.0-or-later
"""*Card order* with Anki closed, through Torii (`junban_view.anki` -> `app/torii.writing`).

What a wrong answer would cost: thousands of cards placed otherwise than with Anki open, or an order nobody can take
back. So the same press is held against itself, Anki open and closed; its Undo goes the other way round; and Torii dying
in the middle leaves the way back whole. An automatic re-order still waits for an open Anki.

No service and no Anki: one fake collection behind both addresses, over real words from a real list.
"""
import json
import sys
import urllib.error

import pytest

from app import anki_connect, anki_sync, anki_sync_rule
from modules.junban import ankiconnect, junban_view, reposition, spaced
from modules.junban.tests.test_reposition import (  # noqa: F401
    _FakeResponse, _settings, backlog, priority_rows, ranked_words, write_priority_csv)
from tests.test_torii import ANKI, PORT, _entry, started  # noqa: F401

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Torii is a Windows program: find() is None elsewhere")


class Both:
    """The one collection, at AnkiConnect's address while `open`, else at Torii's. `sent`: (port, action), a `multi`'s too."""

    def __init__(self, fake):
        self.fake, self.open, self.sent = fake, False, []

    def __call__(self, request, timeout=None):
        asked, port = json.loads(request.data.decode("utf-8")), int(request.full_url.rsplit(":", 1)[1])
        inner = asked["params"]["actions"] if asked["action"] == "multi" else []
        self.sent += [(port, one["action"]) for one in [asked] + inner]
        if (port == PORT) == self.open:
            raise urllib.error.URLError(ConnectionRefusedError(10061, "No connection could be made"))
        said = {"toriiStatus": {"mode": "shut"}, "getActiveProfile": "Yuki"}
        if asked["action"] == "guiBrowse" and port == PORT:
            return _FakeResponse(json.dumps({"result": None, "error": "Anki has to be open for this.",
                                             "torii": {"code": "needs_anki"}}).encode())
        if asked["action"] in said:
            return _FakeResponse(json.dumps({"result": said[asked["action"]], "error": None}).encode())
        return self.fake(request, timeout)

    def writes(self, port):
        return [a for p, a in self.sent if p == port and a not in anki_connect.READ_ACTIONS and a != "multi"]


@pytest.fixture
def anki(started, backlog, monkeypatch):  # noqa: F811
    """-> (the wire, the window's settings, its cards' places and tags). Synced once, on the profile Torii names."""
    _entry()
    anki_sync._save_state("ja", {"last_sync": "2026-10-01T10:00:00", "profile": "Yuki"})
    wire = Both(backlog)
    monkeypatch.setattr("urllib.request.urlopen", wire)

    def places():
        return {c: (r["due"], tuple(backlog.notes[r["note"]].get("tags") or ())) for c, r in backlog.cards.items()}
    return wire, _settings(anki_connect_url=ANKI, junban_url=ANKI), places


def test_the_same_order_with_anki_open_and_closed_and_its_undo_the_other_way_round(anki):
    wire, settings, places = anki
    before, orders = places(), []
    for is_open in (True, False):
        wire.open, wire.sent = is_open, []
        stats, checks = junban_view.preview_work(settings)
        assert checks["ok"] and stats["to_write"], checks
        said = junban_view.reorder_work(settings, "ja", None)
        assert said["ok"] and len(said["written"]) == stats["to_write"], said
        orders.append(places())
        here, there = (18765, PORT) if is_open else (PORT, 18765)
        assert set(wire.writes(here)) - {"sync"} == {"setSpecificValueOfCard", "addTags"} and wire.writes(there) == []
        assert ("sync" in wire.writes(here)) is is_open, "with Anki closed Torii syncs around its writes itself"
        wire.open = not is_open
        assert junban_view.restore_work(settings)["ok"] and places() == before
    assert orders[0] == orders[1] != before
    assert not anki_sync_rule.read_state().get("s1_failed_at")


def test_an_order_torii_dies_in_keeps_the_whole_way_back(anki):
    wire, settings, places = anki
    before, wire.fake.fail_write_chunk = places(), 2
    said = junban_view.reorder_work(dict(settings, junban_chunk_size=5), "ja", None)
    assert not said["ok"] and said["written"] and said["failures"] and places() != before
    wire.fake.fail_write_chunk = None
    assert not junban_view.reorder_work(settings, "ja", None)["ok"], "the half order is put back first"
    wire.open = True
    assert junban_view.restore_work(settings)["ok"] and places() == before


def test_try_it_moves_the_first_cards_with_anki_closed_and_says_the_browser_needs_anki(anki):
    wire, settings, places = anki
    before = places()
    said = junban_view.try_work(settings, "ja", None)
    assert said["ok"] and said["written"] and said["browsed"] is None and "open" in said["browse_problem"]
    assert junban_view.restore_work(settings)["ok"] and places() == before


def test_an_automatic_order_waits_for_an_open_anki(anki):
    wire, settings, places = anki
    before = places()
    said = reposition.run(settings, job=spaced.Job(automatic=True), unattended=True)
    assert not said["ok"] and places() == before and [p for p, _a in wire.sent if p == PORT] == []


def test_an_add_on_that_took_places_its_own_way_is_not_asked_that_way_while_anki_is_closed(anki, monkeypatch):
    """AnkiConnect Extended's address is remembered for the process; with Anki closed Torii answers there instead."""
    wire, settings, _places = anki
    monkeypatch.setattr(ankiconnect, "_REPOSITION_NATIVELY", {ANKI})
    assert junban_view.reorder_work(settings, "ja", None)["ok"]
    assert "repositionNewCards" not in wire.writes(PORT) and ankiconnect._REPOSITION_NATIVELY == {ANKI}
