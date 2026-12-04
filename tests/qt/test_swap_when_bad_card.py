"""SWAP-WHEN: *Needs you*'s deleted-card question, answered *Bad card*, starts Connect for Swap's ask.

`swap.make_card` records the ask and only wakes a Connect already running; with none running the new card waited for
some episode's job (the journey's door kicks Connect itself). The answer's worker now kicks it as the door does; the
answers that ask Swap nothing (Known, Ignore) start nothing.
"""
import threading

import pytest

from app.connect import deleted
from app.services import needs as service
from tests.qt.conftest import wait_until
from tests.qt.test_kyou_dw_deleted_needs import ASKED, _connect, _lines
from tests.qt.test_needs_you import world  # noqa: F401 (the fixture)


@pytest.mark.parametrize("action, kicked", [("dw_bad", True), ("dw_ignore", False)])
def test_a_bad_card_answer_starts_connect_and_an_ignore_does_not(world, monkeypatch, action, kicked):  # noqa: F811
    main, kicks, answered = threading.main_thread(), [], []

    def answer(lang, notes, why):
        answered.append(why)
        return {"done": [(n, a["word"]) for n in notes for a in ASKED if a["note_id"] == n], "skipped": [],
                "error": None}
    monkeypatch.setattr(deleted, "answer", answer)
    _seed, win, _writer, ny = world(connect=_connect())
    ny.connect_calls["kick"] = lambda settings: kicks.append(threading.current_thread() is not main)
    monkeypatch.setattr(win.toasts, "show", lambda *a, **k: None)
    entry = next(e for e in ny.entries if e.kind == service.DELETED)
    chip = next(b for b in _lines(ny, entry.key, action) if b.property("line") ==
                service.deleted_line_key(ASKED[1]["note_id"]))
    chip.click()
    assert wait_until(lambda: answered, 5)
    assert wait_until(lambda: service.deleted_line_key(ASKED[1]["note_id"]) in service.read_answered("ja"), 5)
    assert kicks == ([True] if kicked else []), "Bad card starts Connect on the answer's worker; Ignore asks Swap nothing"
