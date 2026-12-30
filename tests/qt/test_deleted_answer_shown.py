"""A deleted card whose answer the end of the program cut off shows in *Needs you* again by itself, on the open window.

Two changes meet here: Connect's look gives the card back (`deleted.cut_off`), and *Needs you* gathers when what Connect
asks moves though its line stands still (`feed.asks_of`). Each has its own tests; this one holds both, with the window's
own status service and feed, Connect's own loop and ledger, and the learner's press after it.

What a wrong answer costs a learner: the word they marked Known is not known, Connect asks again, and the open window
says nothing of it until it is started once more.
Real lines (`tests/Test Resources/ja/library_episode.ass`, `zh/night_market.srt`: the deleted-card suite's LINES).
"""
import pytest

pytest.importorskip("PyQt6")

from app.connect import deleted, runner
from app.services import needs as service
from app.services import word_marks
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_kyou_dw_deleted import LINES, NOTE, _never
from tests.qt.conftest import wait_until
from tests.qt.test_needs_asked_late import world  # noqa: F401 (the window, Connect on and nothing asked)
from tests.qt.test_needs_you import _stones_sheet, settle  # noqa: F401 (the stones' sheet, drawn first)


def _shown(ny):
    return next((e for e in ny.shown_entries() if e.kind == service.DELETED), None)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_card_given_back_after_a_cut_off_answer_shows_by_itself_and_can_be_answered(world, language, tmp_path):  # noqa: F811
    win, ny, ledger = world(language)
    word, reading, sentence = LINES[language][0]
    job = ledger.queue(language, 1, "test", None)
    with ledger.transaction():
        ledger.record_outcomes(job, 1, [{"word": word, "reading": reading, "sentence": sentence, "line_start": 12.5,
                                         "line_end": 14.0, "outcome": "made", "note_id": NOTE}])
    ledger.set_state(job, "done")
    assert deleted.seen(language, [NOTE], state_of=_never, ledger=ledger) == 1
    # answered Known, and Surasura ended in the wait for the known words: what the ledger holds as the window opens again
    with ledger.transaction():
        ledger.conn.execute("UPDATE deleted SET why = ?, why_at = '2026-12-29T10:00:00Z'", (deleted.KNOWN,))
    wait_until(lambda: False, 1.5)
    settle(ny)
    listed, line = ny.counts()[0], win.services.status.snapshot().connect
    assert _shown(ny) is None, "answered, as far as anyone knows"

    runner.run({}, [language], steps=FakeSteps(str(tmp_path), {"line": {language: []}}), ledger=ledger,
               sleep=lambda _s: None, looks=1)
    assert wait_until(lambda: _shown(ny) is not None, 10), "Connect asks again, and the open page says nothing"
    entry = _shown(ny)
    assert [(ln.label, ln.number) for ln in entry.lines] == [(word, NOTE)] and ny.counts()[0] == listed + 1
    assert win.services.status.snapshot().connect == line, "(the status line never moved: the question alone did)"

    next(b for b in ny.cards.buttons(entry.key) if b.property("action") == "dw_known" and b.property("line")).click()
    assert wait_until(lambda: word_marks.states(language, [word])[word] == "known", 10), "the press lands this time"
    assert wait_until(lambda: _shown(ny) is None, 10)
