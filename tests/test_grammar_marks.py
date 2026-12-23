"""YARDSTICK: *✓ I know this* on a grammar point (`app/services/grammar_marks.py`, the lead's ruling 2026-12-18) —
kept in `User Files/<lang>/KnownGrammar.json` by OpenJLPT point id, a dated copy before every write, the toast's Undo
taking back exactly its press.

What a wrong answer would cost a learner: a press that loses an earlier mark, an Undo that takes back a later press
too (or nothing), a file a damaged byte made unreadable written over with only the new mark, a write with no copy kept.
"""
import glob
import json
import os
import threading

import pytest

from app import jlpt
from app.services import grammar_marks as G


@pytest.fixture(autouse=True)
def _own_undo_stack(monkeypatch):
    monkeypatch.setattr(G, "_UNDO", {})         # the process's stack: each test its own (any order, any company)


def _ids(n):
    return [p.id for p in jlpt.points() if p.found][:n]


def _trash(language):
    return glob.glob(os.path.join(os.path.dirname(G.path(language)), ".trash", "KnownGrammar.*.json"))


def test_a_press_marks_its_points_known_and_its_undo_takes_back_only_that_press():
    a, b, c = _ids(3)
    first = G.apply("ja", [a, b])
    assert first.error is None and [d[0] for d in first.done] == [a, b] and first.undo_id
    assert G.known("ja") == {a, b}
    assert first.backups == [] and _trash("ja") == []        # no file before: nothing to copy
    second = G.apply("ja", [b, c])                            # b known already: only c changes
    assert [d[0] for d in second.done] == [c]
    assert len(second.backups) == 1 and os.path.exists(second.backups[0])
    with open(second.backups[0], encoding="utf-8") as f:
        assert set(json.load(f)["points"]) == {a, b}          # the copy is the file as it was before the write
    assert G.undo("ja", first.undo_id).done                   # the first press, after a later one
    assert G.known("ja") == {c}
    assert G.undo("ja", first.undo_id).done == []             # gone from the stack: nothing twice
    G.undo("ja")
    assert G.known("ja") == set() and not G.can_undo("ja")


def test_unmarking_a_point_and_a_point_the_table_does_not_hold_kept():
    a, b = _ids(2)
    G.apply("ja", [a, b, "a-later-revisions-point"])
    G.apply("ja", [a], known=False)
    assert G.known("ja") == {b, "a-later-revisions-point"}
    assert G.apply("ja", [a], known=False).done == []         # not known: nothing to write
    assert G.apply("ja", ["", "  "]).done == []


def test_a_file_that_cant_be_read_whole_is_never_written_over():
    a, = _ids(1)
    p = G.path("ja")
    os.makedirs(os.path.dirname(p), exist_ok=True)
    raw = b'{"version": 1, "points": {"x": {"at": "\xff\xfe"}}}'
    with open(p, "wb") as f:
        f.write(raw)
    got = G.apply("ja", [a])
    assert got.error and got.done == [] and got.undo_id is None
    with open(p, "rb") as f:
        assert f.read() == raw
    assert G.known("ja") == set()


def test_each_language_keeps_its_own_file():
    a, = _ids(1)
    G.apply("zh", [a])
    assert G.known("zh") == {a} and G.known("ja") == set()
    assert os.path.basename(os.path.dirname(G.path("zh"))) == "zh"


def test_the_undo_waits_for_a_read_in_flight_and_still_takes_the_press_back(monkeypatch):
    # Why: the Stats page re-reads the marks on a worker right after a press; the toast's Undo, pressed meanwhile,
    # replaced the file while that read held it open — Windows refuses the replace (WinError 5): the Undo wrote
    # nothing, said nothing, and the mark stayed (FLAKE-YARDSTICK: GitHub's core 4/8 on #1099, the stats flow)
    a, b = _ids(2)
    G.apply("ja", [a])
    pressed = G.apply("ja", [b])
    reading, undone = threading.Event(), threading.Event()
    real = G.path_utils.read_text

    def held_read(p, *args, **kwargs):
        with open(p, "rb"):                     # the file held open, as a read in flight holds it
            reading.set()
            undone.wait(1)                      # the undo, if nothing stops it, replaces the file meanwhile
        return real(p, *args, **kwargs)

    monkeypatch.setattr(G.path_utils, "read_text", held_read)
    seen = []
    reader = threading.Thread(target=lambda: seen.append(G.known("ja")))
    reader.start()
    assert reading.wait(5)
    monkeypatch.setattr(G.path_utils, "read_text", real)   # (the undo's own read: as ever)
    undo = G.undo("ja", pressed.undo_id)
    undone.set()
    reader.join(5)
    assert undo.error is None and [d[0] for d in undo.done] == [b]
    assert G.known("ja") == {a} and G.can_undo("ja")          # only that press taken back: a's still on the stack
    assert seen == [{a, b}]                     # the read saw the file whole, as it was before the undo
