"""YT3-ROW (Sonic 12-17): *Hear auto-captions* (Tools › YouTube) stays on by default, but while YT3's gate finds no
speech model Anki Miner could hear with (`hearing.model_missing`) the row is dimmed — its switch greyed, its stored
value kept and never written, its ? saying *Needs Anki Miner's speech model* (never a visible line under it) — and it
comes alive at Settings' next show once the model is there.

Why these matter: the switch is on for everyone, so a learner without the model must see at a glance that it does
nothing yet, without the page writing their choice away; the check starts Anki Miner, so it never runs on the window's
thread. The page's answers are handed in here (`settings_live.read_speech` faked: the suite never asks a real Anki
Miner); the gate's own answers are `modules/youtube_downloader/tests/test_hearing.py`'s."""
import threading

import pytest

from PyQt6.QtWidgets import QApplication

from app.qt import settings_catalog as catalog
from app.qt import settings_live
from app.qt import settings_strings as S
from tests.qt.conftest import wait_until
from tests.qt.test_settings_page import ALL_ON, make_page

ROW = "youtube_hear_auto"
YOUTUBE = dict(ALL_ON, youtube_risk_acknowledged=True)


@pytest.fixture
def speech(monkeypatch):
    """The page's speech read: `answers[language]` (a `catalog.SPEECH` token, or None: it hears), each ask recorded
    with the thread it ran on."""
    state = {"answers": {}, "asked": []}

    def read(settings, language):
        state["asked"].append((language, threading.current_thread() is threading.main_thread(), dict(settings)))
        return state["answers"].get(language)
    monkeypatch.setattr(settings_live, "read_speech", read)
    return state


def _page(speech, answer, language="ja", data=YOUTUBE):
    speech["answers"][language] = answer
    page, store = make_page(data, language)
    page.set_side("tools")
    page._finish_build_of("tools")
    QApplication.processEvents()
    assert wait_until(lambda: speech["asked"], 10)
    return page, store


def _dimmed(page):
    return not page.rows[ROW].controls[0].isEnabled()


def _settle(page, dimmed):
    assert wait_until(lambda: _dimmed(page) is dimmed, 10), f"dimmed {_dimmed(page)}, wanted {dimmed}"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_without_the_speech_model_the_row_dims_keeps_its_value_and_says_why_behind_its_question_mark(
        qapp, speech, language):
    page, store = _page(speech, catalog.SPEECH["speech"], language)
    _settle(page, True)
    view = page.rows[ROW]
    assert view.controls[0].value() is True                  # on by default, shown as it is
    assert view.mark.toolTip() == S.QUIET["speech"] == "Needs Anki Miner’s speech model"
    assert not view.help.isVisibleTo(page)                   # no subtitle line: the why is behind the ? only
    assert view.label.text() == S.ROWS[ROW][0] and not view.label.isEnabled()      # its name greyed with it
    assert view.mark.isEnabled()                             # the ? still answers a hover
    assert store.calls == []                                 # nothing written: the stored value stays
    asked = speech["asked"][-1]
    assert asked[0] == language and asked[1] is False        # asked on a worker, never the window's thread
    page.close()


def test_with_the_speech_model_the_row_is_live_and_its_question_mark_says_what_it_does(qapp, speech):
    page, store = _page(speech, None)
    QApplication.processEvents()
    assert not _dimmed(page)
    assert page.rows[ROW].mark.toolTip() == S.ROWS[ROW][1]   # its own description
    page.rows[ROW].controls[0]._toggle()                     # live: a press (Space) writes the switch
    assert wait_until(lambda: store.calls, 5) and store.calls[-1][0] == {ROW: False}
    page.close()


def test_a_japanese_librarys_small_model_says_it_needs_the_large_one(qapp, speech):
    page, _store = _page(speech, catalog.SPEECH["speech_large"])
    _settle(page, True)
    assert page.rows[ROW].mark.toolTip() == S.QUIET["speech_large"] == "Needs Anki Miner’s large speech model"
    page.close()


def test_the_switch_off_stays_off_while_dimmed_and_the_ask_never_changes_it(qapp, speech):
    page, store = _page(speech, catalog.SPEECH["speech"], data=dict(YOUTUBE, youtube_hear_auto=False))
    _settle(page, True)
    assert page.rows[ROW].controls[0].value() is False
    assert speech["asked"][-1][2].get(ROW) is False          # the page hands the stored settings, untouched
    assert store.calls == []
    page.close()


def test_the_model_installed_meanwhile_lights_the_row_at_settings_next_show(qapp, speech):
    """Settings shown again (from another page) asks again: the row comes alive with its ? back to its description,
    the value as it was; the model gone again dims it again."""
    page, store = _page(speech, catalog.SPEECH["speech"])
    _settle(page, True)
    speech["answers"]["ja"] = None                           # Anki Miner's speech model installed
    page.hide()
    page.show()
    _settle(page, False)
    view = page.rows[ROW]
    assert view.mark.toolTip() == S.ROWS[ROW][1] and view.controls[0].value() is True and view.label.isEnabled()
    speech["answers"]["ja"] = catalog.SPEECH["speech"]
    page.hide()
    page.show()
    _settle(page, True)
    assert view.mark.toolTip() == S.QUIET["speech"]
    assert store.calls == []
    page.close()


def test_a_language_switch_asks_for_that_language(qapp, speech):
    page, _store = _page(speech, None)
    assert not _dimmed(page)
    speech["answers"]["zh"] = catalog.SPEECH["speech"]
    page.set_language("zh")
    _settle(page, True)
    assert speech["asked"][-1][0] == "zh"
    page.close()
