"""The window's half of Kyou-SH2 (PROVISIONAL words): a tidy is said in a toast (C5, FRICTION-SETTINGS: never a *Needs
you* card) — its *Undo* runs Tidy's Undo (`tidy.act_undo`, that tidy's id) on a worker and says it in the bar; one
that couldn't says why. Settings › Anki & mining's *Tidy waiting cards* row under the cap: *Tidy now* runs `tidy.act` on a
worker and says what it did. On the window's seed.

What a wrong answer would cost a learner: Anki written from the window's thread, an Undo of another tidy than the card
named, the card gone though nothing came back, or a press that says nothing.
"""
import threading

import pytest

pytest.importorskip("PyQt6")

from app.connect import tidy
from app.qt import settings_catalog as catalog
from app.qt import settings_strings as S
from app.qt import strings
from app.services import needs as service
from tests.qt.conftest import wait_until
from tests.qt.test_needs_you import button, world  # noqa: F401 (the fixture)

CONNECT = {"tidied": {"id": 4, "cards": 37, "at": "2026-11-21T06:00:00Z", "why": "auto"}, "needs": [], "gaps": []}


@pytest.fixture
def card(world, monkeypatch):  # noqa: F811
    """C5 (FRICTION-SETTINGS, PROVISIONAL): an automatic Tidy is said in a toast with its Undo — no *Needs you* card."""
    main, got, answer, toasted = threading.main_thread(), [], {"back": 37, "missing": []}, []

    def act_undo(settings, lang, tidy_id):
        got.append((lang, tidy_id, threading.current_thread() is not main))
        return dict(answer)
    monkeypatch.setattr(tidy, "act_undo", act_undo)
    from app.qt import toast
    monkeypatch.setattr(toast.ToastHost, "show", lambda self, message, undo=None, buttons=(), **k:
                        toasted.append((message, undo, buttons)))
    _seed, win, _writer, ny = world(connect=CONNECT)
    assert wait_until(lambda: toasted, 5)
    return win, ny, toasted, got, answer


def test_a_tidy_is_a_toast_with_its_undo_and_never_a_card(card):
    _win, ny, toasted, _got, _answer = card
    assert [(m, u is not None) for m, u, _b in toasted] == [("37 unstudied cards deleted, a copy kept.", True)]
    assert not any(e.kind == service.TIDIED for e in ny.entries)           # nothing waits in Needs you
    key = f"{service.TIDIED}:4:2026-11-21T06:00:00Z"
    assert wait_until(lambda: key in service.read_answered("ja"), 5)       # answered: never a card after a restart
    ny.refresh()
    assert wait_until(lambda: ny.gathers >= 2, 5) and len(toasted) == 1      # once


def test_undo_runs_that_tidys_undo_on_a_worker_and_says_it(card):
    win, _ny, toasted, got, _answer = card
    said = []
    win.say = said.append
    toasted[0][1]()
    assert wait_until(lambda: got and said, 5)
    assert got == [("ja", 4, True)], "that tidy, never from the window's thread"
    assert said == [strings.NEEDS_TIDY_BACK.format(n=37)]


def test_an_undo_that_couldnt_says_why(card):
    win, _ny, toasted, _got, answer = card
    answer.clear()
    answer["why"] = "You're reviewing in Anki. Undo once you've finished."
    said = []
    win.say = said.append
    toasted[0][1]()
    assert wait_until(lambda: said, 5)
    assert said == [strings.NEEDS_TIDY_NOT_BACK.format(why="You're reviewing in Anki. Undo once you've finished.")]


def test_a_tidy_whose_backup_didnt_read_back_is_still_a_card(world, monkeypatch):  # noqa: F811
    # C5: *Needs you* only when its backup didn't read back (nothing deleted, nothing to undo: OK only)
    from app.qt import toast
    toasted = []
    monkeypatch.setattr(toast.ToastHost, "show", lambda self, message, **k: toasted.append(message))
    connect = {"tidy_unsaved": {"id": 5, "cards": 12, "at": "2026-11-21T06:00:00Z"}, "needs": [], "gaps": []}
    _seed, _win, _writer, ny = world(connect=connect)
    entry = next(e for e in ny.entries if e.kind == service.TIDIED)
    assert entry.data.get("unsaved") and entry.unseen and toasted == []


def test_tidy_now_sits_in_aheads_fold_beside_the_cap_and_is_filled_by_the_live_page():
    # S2: *Tidy now* is Ahead's fold's, a row of its own (no longer indented under *Keep up to*); S10: the cap is the
    # fold's too (*Waiting at most*), the three start tiles in sight write it
    row, cap = catalog.ROW["connect_tidy"], catalog.ROW["connect_backlog_cap"]
    assert (cap.section, cap.adv) == ("ahead", True) and (row.section, row.adv, row.sub) == ("ahead", True, False)
    assert row.kind == "action" and catalog.FILLED_BY["connect_tidy"] == "app.qt.settings_live"
    assert S.TIDY_NOW == "Tidy now" and row.label and row.tip


def test_tidy_now_runs_on_a_worker_and_says_what_it_did(qapp, monkeypatch):
    # why: the press reacts at once (its arc), Anki is written off the window's thread, and the bar says the count —
    # or why nothing was tidied
    from tests.qt.test_settings_live import Fakes, make
    fakes = Fakes(monkeypatch)
    page, store, shell_ = make(fakes, data={"connect_enabled": True})
    main, got, answer = threading.main_thread(), [], {"cards": 12, "id": 3}

    def act(settings, lang, steps=None):
        got.append((lang, threading.current_thread() is not main))
        return dict(answer)
    monkeypatch.setattr(tidy, "act", act)
    button = page.live.parts["connect_tidy"]["tidy"]
    assert button.toolTip() and button.text() == S.TIDY_NOW
    button.click()
    assert wait_until(lambda: shell_.bar_line.lines[-1:] == [S.TIDY_DONE.format(n=12)], 5)
    assert got == [("ja", True)] and store.calls == [], "on a worker; the press writes no setting"
    answer.clear()
    answer.update(cards=0, say=tidy.NOTHING)
    button.click()
    assert wait_until(lambda: shell_.bar_line.lines[-1:] == [S.TIDY_NONE.format(why=tidy.NOTHING)], 5)


def test_a_tidy_seen_before_is_never_toasted_again(world, monkeypatch):  # noqa: F811
    # C5: news already seen (an older version's card, looked at) is no news: no toast, and no card either
    from app.qt import toast
    toasted = []
    monkeypatch.setattr(toast.ToastHost, "show", lambda self, message, **k: toasted.append(message))
    service.mark_seen("ja", [f"{service.TIDIED}:4:2026-11-21T06:00:00Z"])
    _seed, _win, _writer, ny = world(connect=CONNECT)
    assert ny.gathers >= 1 and toasted == []
    assert not any(e.kind == service.TIDIED for e in ny.entries)
