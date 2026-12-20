"""KNOWN-COUNT — the one-time pass of rows following their card, in the window (words PROVISIONAL).

The first sync that withdraws the known rows of cards the learner suspended, swapped (green) or edited says so once —
*↩ N words & sentences taken back* with *Undo* (those rows back and kept, through the automation's worker) and a
tooltip that they stay in the file; the same state again shows nothing new; another language's isn't shown here. The
service side: a sync whose result carries the pass publishes it (`AutoSync.ended`); a later withdrawal (no pass) and a
sync that withdrew nothing publish none, and any withdrawal or put-back reads the known words again.

What a wrong answer would cost: a learner whose known count drops by hundreds with no word why and no way back, or a
toast at every sync. A stand-in automation (tests/qt/test_jobs_bar.py's World), never a live sync.
"""
import pytest

pytest.importorskip("PyQt6")

from app import anki_sync
from app.qt import strings
from app.services import automation as A
from tests.qt.conftest import wait_until
from tests.qt.test_jobs_bar import World
from tests.qt.test_kyou_lr_payoff import _Owner


@pytest.fixture
def world(qapp, tmp_path):
    w = World(qapp, logs_folder=str(tmp_path / "logs"))
    yield w
    w.close()


def _state(withdrawn, seq=1):
    return A.State(A.SYNCED, "ja", 0, 1200, None, None, seq, None, None, withdrawn)


def test_the_pass_toasts_once_with_undo_for_that_pass_and_its_tooltip(world):
    asked = []
    world.automation.undo_withdrawn = lambda language, at, then=None: asked.append((language, at))
    win = world.win
    win._show_automation(_state(("ja", "2026-12-20T02:10:00", 42)))
    assert win.toasts.text == strings.WITHDRAWN_PASS.format(n=42)
    assert win.toasts.card.toolTip() == strings.WITHDRAWN_PASS_TIP
    win.toasts.card._press(0)                                         # its one button: Undo
    assert asked == [("ja", "2026-12-20T02:10:00")]
    win.toasts.show("something else")
    win._show_automation(_state(("ja", "2026-12-20T02:10:00", 42), seq=2))   # the same pass again: nothing new
    assert win.toasts.text == "something else"


@pytest.mark.parametrize("answer, said", [(3, strings.WITHDRAWN_UNDONE), (0, strings.WITHDRAWN_UNDONE),
                                          (None, strings.WITHDRAWN_UNDO_FAILED)])
def test_the_undos_answer_is_said_and_another_languages_pass_is_shown_too(world, answer, said):
    # Why: the pass is made once per language — a Chinese sync in the background while Japanese is open must still
    # offer its Undo; 0 put back (a sync put them back first) is no failure.
    asked = []
    world.automation.undo_withdrawn = lambda language, at, then=None: asked.append(language) or then(answer)
    win = world.win
    win._show_automation(_state(("zh", "1", 3)))
    assert win.toasts.text == strings.WITHDRAWN_PASS.format(n=3)
    win.toasts.card._press(0)
    assert asked == ["zh"] and wait_until(lambda: win.toasts.text == said)


def test_a_sync_with_the_pass_publishes_it_and_later_withdrawals_publish_none():
    owner = _Owner()
    sync = A.AutoSync(owner)
    sync.ended(anki_sync.SyncResult(withdrawn=5, withdraw_undo="2026-12-20T02:10:00", total_known=40), "ja")
    assert {"withdrawn": ("ja", "2026-12-20T02:10:00", 5)} in owner.published
    owner.published.clear()
    sync.ended(anki_sync.SyncResult(withdrawn=2, total_known=40), "ja")          # a later one: a mark, no toast
    assert not [p for p in owner.published if "withdrawn" in p]
    sync.ended(anki_sync.SyncResult(withdrawn=5, withdraw_undo="t", total_known=40), "zh")   # another language's
    assert {"withdrawn": ("zh", "t", 5)} in owner.published


@pytest.mark.parametrize("moved", [{"withdrawn": 1}, {"restored": 1}, {}])
def test_a_withdrawal_or_a_put_back_reads_the_known_words_again(moved):
    # Why: the known set changed with no word added — Generate (or the indexer) must read it, as after an append.
    owner = _Owner()
    owner.index, ran = None, []
    owner.generate = type("G", (), {"known_words_changed": lambda self, language: ran.append(language) or True})()
    owner.recheck = lambda: None
    A.AutoSync(owner).result(anki_sync.SyncResult(**moved), "ja")
    assert ran == (["ja"] if moved else [])
