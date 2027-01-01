"""A journey press looks its episode up in the library once: ⛏ (`card/make`), ⇄ (`swap/queue`) and ▶ (`clip/cut`) asked
the same row and pairing 3 to 5 times, each a store open.

What a wrong answer costs: a card or a sound from another line than the one pressed, or a press answered with what the one
before it read (an episode moved or its subtitle replaced meanwhile). The real store, ledger and subtitles, ja and zh;
no Anki, and no clip is cut (one is kept already).
"""
import os
import threading

import pytest

from app import cues, door, library_store, path_utils, settings_manager
from app.connect import clips, door_routes, kick, runner, swap
from tests.connect import test_j_swap_door as j
from tests.connect.test_j_swap_door import ledger  # noqa: F401  (its fixture)
from tests.test_library_store_support import corrupt_table


@pytest.fixture(params=["ja", "zh"])
def press(request, ledger, monkeypatch):  # noqa: F811
    """-> (lang, item, body, ledger, opens): the page's press on a real line, its video beside it; `opens` counts the reads."""
    lang = request.param
    monkeypatch.setattr(kick, "wake", lambda *a, **k: None, raising=False)
    monkeypatch.setattr(door_routes, "_start_connect", lambda settings: None)
    monkeypatch.setattr(door, "serve_file", lambda path, kind: door.CLIP_PATH + os.path.basename(path))
    item = j._library(lang)
    j._connects_card(ledger, lang, item)
    swap.ensure(ledger)
    line_id, text = j._line(lang, item, j.CASES[lang][2])
    opens, real = [], runner.Steps._open
    monkeypatch.setattr(runner.Steps, "_open", lambda self, language: (opens.append(language), real(self, language))[1])
    path = runner.Steps(settings_manager.load_settings()).subtitle(lang, {"id": 0, "item_id": item})
    with open(os.path.splitext(path)[0] + ".mkv", "wb") as f:
        f.write(b"mkv")
    del opens[:]
    yield lang, item, {"lang": lang, "word": j.CASES[lang][0], "line_id": line_id, "item": item, "line": text}, ledger, opens, path


def _kept_clip(lang, item, line_id, path):
    """A clip kept for the line as its file says it now -> its name."""
    _item, cue, _sub = swap.line_cue(runner.Steps(settings_manager.load_settings()), lang, line_id)
    name = clips._key(lang, os.path.splitext(path)[0] + ".mkv", cue) + ".mp3"
    os.makedirs(clips.root(), exist_ok=True)
    with open(os.path.join(clips.root(), name), "wb") as f:
        f.write(b"ID3")
    return name


@pytest.mark.parametrize("route", [door_routes.swap_route, door_routes.card_route])
def test_a_card_asked_reads_the_library_once_and_asks_the_very_line(press, route):
    lang, item, body, ledger, opens, _path = press  # noqa: F811
    got = route(body, None)
    assert opens == [lang]
    row, = [r for r in j._asks(ledger) if r["id"] == got["id"]]
    assert row["line_id"] == body["line_id"] and row["word"] == body["word"] and got["video"] is True


def test_a_line_played_reads_the_library_once_and_plays_the_very_line(press):
    lang, item, body, _ledger, opens, path = press
    name = _kept_clip(lang, item, body["line_id"], path)
    del opens[:]
    assert door_routes.clip_route(body, None)["url"].endswith(name) and opens == [lang]


def test_the_lines_cut_ahead_read_the_library_once_together(press, monkeypatch):
    # its own loop lets an earlier press's stop go before it starts (`_ahead_loop`); called alone here, it starts with none
    monkeypatch.setitem(clips._ahead, "stop", threading.Event())
    lang, item, body, _ledger, opens, path = press
    ids = [swap.line_id(item, cues.seconds(c.start)) for c in cues.read(path, lang) if c.text][:4]
    for i in ids:
        _kept_clip(lang, item, i, path)
    del opens[:]
    clips._cut_ahead(lang, ids, None, None, "no miner is asked: every line is kept")
    assert len(ids) > 2 and opens == [lang]


def test_the_next_press_reads_anew(press):
    """Nothing is kept from one press to the next: the same press after its subtitle and its video were taken away says so."""
    lang, item, body, _ledger, opens, path = press
    name = _kept_clip(lang, item, body["line_id"], path)
    del opens[:]
    assert door_routes.clip_route(body, None)["url"].endswith(name)
    os.remove(os.path.splitext(path)[0] + ".mkv")
    with pytest.raises(door.RouteError) as e:
        door_routes.clip_route(body, None)
    assert e.value.kind == "gone" and len(opens) >= 2
    os.remove(path)
    with pytest.raises(door.RouteError) as e:
        door_routes.card_route(body, None)
    assert e.value.kind == "gone"


@pytest.mark.parametrize("route", [door_routes.swap_route, door_routes.card_route, door_routes.clip_route])
def test_a_library_whose_pairings_cant_be_read_answers_the_first_press_with_repair(press, route):
    """Its episodes still read, only their pairings don't: the press says *Repair* at once, and no ask is left waiting
    for a card that can't come."""
    lang, item, body, ledger, _opens, path = press  # noqa: F811
    _kept_clip(lang, item, body["line_id"], path)
    db = library_store.library_db_path(lang, path_utils.get_data_path(lang))
    for part in ("pairings", "pairings_item", "pairings_extracted"):    # (the table alone: an item with no row never meets it)
        corrupt_table(db, part)
    for _ in range(2):
        with pytest.raises(door.RouteError) as e:
            route(body, None)
        assert e.value.kind == "damaged" and "press Repair" in e.value.message
    assert j._asks(ledger) == []
