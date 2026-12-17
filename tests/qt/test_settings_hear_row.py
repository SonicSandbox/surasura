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


def test_an_ask_that_could_not_reach_anki_miner_leaves_the_row_as_it_was(qapp, speech):
    """Busy or failed (`SPEECH_UNASKED`): never a guess either way — dimmed stays dimmed, lit stays lit."""
    page, _store = _page(speech, catalog.SPEECH["speech"])
    _settle(page, True)
    speech["answers"]["ja"] = settings_live.SPEECH_UNASKED
    n = len(speech["asked"])
    page.hide()
    page.show()
    assert wait_until(lambda: len(speech["asked"]) > n, 10)
    QApplication.processEvents()
    assert _dimmed(page) and page.rows[ROW].mark.toolTip() == S.QUIET["speech"]
    page.hide()                                              # busy a moment ago: the next show doesn't ask again
    page.show()
    assert not wait_until(lambda: len(speech["asked"]) > n + 1, 0.3)
    page.live._speech_unasked -= settings_live.SPEECH_AGAIN_S          # a minute on: asked again
    speech["answers"]["ja"] = None
    page.hide()
    page.show()
    _settle(page, False)
    page.close()


def test_shows_in_quick_succession_ask_anki_miner_once_at_a_time(qapp, speech, monkeypatch):
    """Two checks side by side would find Anki Miner busy: a show while an ask is under way starts none; the
    answer, once in, paints."""
    from app.qt import bridge
    page, _store = _page(speech, None)
    held = []
    monkeypatch.setattr(bridge, "run_in_worker", lambda fn, *a, then=None, failed=None, **k: held.append((fn, a, then)))
    for _ in range(3):
        page.hide()
        page.show()
    asks = [h for h in held if h[0] is settings_live.read_speech]
    assert len(asks) == 1
    fn, args, then = asks[0]
    speech["answers"]["ja"] = catalog.SPEECH["speech"]
    then(fn(*args))                                          # its answer lands: painted, the next show asks again
    _settle(page, True)
    page.hide()
    page.show()
    assert len([h for h in held if h[0] is settings_live.read_speech]) == 2
    page.close()


def test_a_switch_to_a_language_anki_miner_could_not_be_asked_about_lights_the_row(qapp, speech):
    """The other language's dim is never carried over: no answer for this one is no guess — lit."""
    page, _store = _page(speech, catalog.SPEECH["speech_large"])
    _settle(page, True)
    speech["answers"]["zh"] = settings_live.SPEECH_UNASKED
    page.set_language("zh")
    _settle(page, False)
    assert page.rows[ROW].mark.toolTip() == S.ROWS[ROW][1]
    page.close()


def test_a_language_switch_while_an_ask_is_under_way_asks_for_the_new_one_when_it_answers(qapp, speech, monkeypatch):
    """Japanese's ask still out, the page switched to Chinese (no second check beside it): Japanese's answer is
    dropped and Chinese is asked then — its answer paints."""
    from app.qt import bridge
    page, _store = _page(speech, None)
    held = []
    monkeypatch.setattr(bridge, "run_in_worker", lambda fn, *a, then=None, failed=None, **k: held.append((fn, a, then)))
    page.hide()
    page.show()                                              # Japanese asked
    speech["answers"].update(ja=None, zh=catalog.SPEECH["speech"])
    page.set_language("zh")                                  # while it is out: nothing started beside it
    asks = [h for h in held if h[0] is settings_live.read_speech]
    assert [a[1] for _f, a, _t in asks] == ["ja"]
    fn, args, then = asks[0]
    then(fn(*args))                                          # Japanese's answer lands: Chinese asked now
    asks = [h for h in held if h[0] is settings_live.read_speech]
    assert [a[1] for _f, a, _t in asks] == ["ja", "zh"]
    fn, args, then = asks[1]
    then(fn(*args))
    _settle(page, True)
    page.close()


def test_a_language_switch_asks_for_that_language(qapp, speech):
    page, _store = _page(speech, None)
    assert not _dimmed(page)
    speech["answers"]["zh"] = catalog.SPEECH["speech"]
    page.set_language("zh")
    _settle(page, True)
    assert speech["asked"][-1][0] == "zh"
    page.close()
