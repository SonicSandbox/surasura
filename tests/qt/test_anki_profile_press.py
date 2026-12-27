"""ANKI-PROFILE's two presses in the window (PROVISIONAL words): *Use “B” from now on* on *Needs you*'s wait, and the
*Anki profile* row in Settings › Ahead. What a wrong answer would cost: a press that says nothing, Anki asked from the
window's thread, or cards sent to a profile the button didn't name.
"""
import threading

import pytest

pytest.importorskip("PyQt6")

from app.connect import anki_session, setup
from app.qt import needs, settings_catalog as catalog, settings_live, strings
from app.services import needs as service
from tests.qt.conftest import wait_until
from tests.qt.test_needs_you import button, entry_of, world  # noqa: F401 (the fixture)

FIRST, SECOND = "User 1", "日本語 2"
LABEL = "Use “日本語 2” from now on"


def _used(**more):
    return dict({"ok": True, "profile": SECOND, "open": SECOND, "missing_decks": [], "miner": None, "say": None}, **more)


def _waiting():
    reason = anki_session.OTHER_PROFILE.format(FIRST, SECOND)
    jobs = [{"item": 9000 + n, "job": n, "state": "waiting", "reason": reason} for n in range(3)]
    return {"jobs": jobs, "gaps": [], "needs": []}


def test_the_waits_press_names_the_profile_reacts_at_once_and_the_line_goes(world):  # noqa: F811
    main, asked, release, connect = threading.main_thread(), [], threading.Event(), _waiting()

    def use(settings, language, name):
        asked.append((language, name, threading.current_thread() is not main))
        release.wait(5)
        for job in connect["jobs"]:
            job["reason"] = None                            # (as `connect.status` reads them once B is chosen)
        return _used()
    _seed, win, _writer, ny = world(connect=connect, connect_calls={"use_profile": use})
    entry = entry_of(ny, service.ANKI_WAIT)
    assert entry.title == "Anki needs you: 3 episodes wait for it" and '"User 1"' in entry.say
    b = button(ny, entry.key, "use_profile")
    assert b.text() == LABEL and SECOND in b.toolTip()
    b.click()
    from app.qt import press as qpress
    assert qpress.arc(b) is not None, "its arc turns in the press's own frame"
    b.click()
    release.set()
    assert wait_until(lambda: win.bar_line.full() == strings.PROFILE_USED.format(name=SECOND), 5)
    assert wait_until(lambda: not any(e.kind == service.ANKI_WAIT for e in ny.entries), 5)
    assert asked == [("ja", SECOND, True)], "once, on a worker, the profile the button named"


def test_a_press_that_changed_nothing_says_why_and_the_line_stays(world):  # noqa: F811
    connect = _waiting()
    say = setup.NOT_OPEN.format(name=SECOND)
    _seed, win, _writer, ny = world(connect=connect, connect_calls={
        "use_profile": lambda *_a: _used(ok=False, profile=FIRST, say=say)})
    entry = entry_of(ny, service.ANKI_WAIT)
    button(ny, entry.key, "use_profile").click()
    assert wait_until(lambda: win.bar_line.full() == say, 5)
    assert button(ny, entry.key, "use_profile") is not None


def test_what_the_new_profile_lacks_is_said_plainly():
    said, more = needs.profile_said(_used(missing_decks=["日本語::Mining", "中文::挖掘", "Kaishi 1.5k"],
                                          miner={"say": "Anki Miner still needs its note type (Lapis)."}))
    assert said == "Cards go to “日本語 2” from now on"
    assert more == ["it has no deck “日本語::Mining” or 2 more",
                    "Anki Miner still needs its note type (Lapis)"]
    assert needs.profile_said(None) == (strings.PROFILE_NOT_USED, [])


def test_a_long_name_and_an_ampersand_fit_the_button():
    label, tip = needs.profile_words(*strings.NEEDS_ACTIONS["use_profile"], "Japanisch & Chinesisch für die Prüfung")
    assert label == "Use “Japanisch && Chinesisch…” from now on" and "für die Prüfung" in tip


@pytest.fixture
def ahead(qapp, monkeypatch):
    from tests.qt.test_settings_live import Fakes, make
    fakes = Fakes(monkeypatch)
    state = {"answer": (FIRST, SECOND)}
    monkeypatch.setattr(settings_live, "read_profile", lambda settings: state["answer"])
    page, store, shell_ = make(fakes, data={"connect_enabled": True})
    page.fold("ahead")                                      # the row stands in Ahead's fold: Anki is asked once it shows
    return page, store, shell_, state


def test_settings_asks_anki_only_while_the_row_is_on_screen(qapp, monkeypatch):
    # why: opening Settings must not reach for Anki for a row in a closed fold
    from PyQt6.QtWidgets import QApplication
    from tests.qt.test_settings_live import Fakes, make
    fakes = Fakes(monkeypatch)
    page, _store, _shell = make(fakes, data={"connect_enabled": True})

    def asked():
        for _ in range(5):
            QApplication.processEvents()
        return [on_window for name, on_window, _args in fakes.calls if name == "read_profile"]
    page.live._read_profile()                               # (as the window coming back to the front asks)
    page.hide()
    page.show()
    assert asked() == []
    page.fold("ahead")
    assert wait_until(lambda: asked() == [False], 5), "once, on a worker"
    page.fold("ahead")
    page.live._read_profile()
    assert asked() == [False]


def test_settings_names_the_profile_and_offers_the_open_one(ahead, monkeypatch):
    page, store, shell_, state = ahead
    row = catalog.ROW["anki_profile"]
    assert (row.section, row.adv) == ("ahead", True) and catalog.FILLED_BY["anki_profile"] == "app.qt.settings_live"
    parts = page.live.parts["anki_profile"]
    assert wait_until(lambda: parts["mark"].words() == FIRST, 5)
    assert not parts["mark"].value() and SECOND in parts["mark"].toolTip()
    assert not parts["use"].isHidden() and parts["use"].text() == LABEL
    main, got = threading.main_thread(), []

    def use(settings, language, name):
        got.append((language, name, threading.current_thread() is not main))
        return _used()
    monkeypatch.setattr(setup, "use_profile", use)
    parts["use"].click()
    assert wait_until(lambda: shell_.bar_line.lines[-1:] == [strings.PROFILE_USED.format(name=SECOND)], 5)
    assert got == [("ja", SECOND, True)] and store.calls == []
    assert parts["mark"].words() == SECOND and parts["mark"].value() and parts["use"].isHidden()


def test_settings_shows_the_profile_with_no_button_while_it_is_the_open_one_or_anki_is_closed(ahead):
    page, _store, _shell, state = ahead
    parts = page.live.parts["anki_profile"]
    assert wait_until(lambda: parts["mark"].words() == FIRST, 5)
    for answer, lit in (((FIRST, FIRST), True), ((FIRST, None), False)):
        state["answer"] = answer
        page.live._read_profile()
        assert wait_until(lambda: page.live.facts.get("profile") == answer, 5)
        assert parts["mark"].words() == FIRST and parts["mark"].value() is lit and parts["use"].isHidden()
    assert parts["mark"].toolTip() == "Your new cards go to “User 1”. Anki isn't open now"
    state["answer"] = (None, SECOND)
    page.live._read_profile()
    assert wait_until(lambda: parts["mark"].words() == "not chosen yet", 5)
    assert not parts["use"].isHidden() and parts["use"].text() == LABEL, "none holds the decks: a way out"
    state["answer"] = ("Japanisch und Chinesisch für die Prüfung", None)
    page.live._read_profile()
    assert wait_until(lambda: parts["mark"].words() == "Japanisch und Chinesisc…", 5)
    assert "für die Prüfung" in parts["mark"].toolTip()


def test_a_slow_look_from_before_the_press_never_paints_over_its_answer(ahead, monkeypatch):
    # why: back from Anki the row asks again; that answer landing after the press would bring *Use “B”* back
    page, _store, _shell, state = ahead
    parts, live = page.live.parts["anki_profile"], page.live
    assert wait_until(lambda: not parts["use"].isHidden(), 5)
    held, looks = threading.Event(), []

    def slow(settings):
        looks.append(1)
        if len(looks) == 1:
            held.wait(5)
            return FIRST, SECOND
        return SECOND, SECOND
    monkeypatch.setattr(settings_live, "read_profile", slow)
    live._read_profile()
    live._read_profile()
    live._read_profile()
    monkeypatch.setattr(setup, "use_profile", lambda *_a: _used())
    parts["use"].click()
    assert wait_until(lambda: parts["mark"].words() == SECOND, 5)
    held.set()
    assert wait_until(lambda: len(looks) == 2 and not live._profile_busy, 5), "one at a time, then once more"
    assert parts["mark"].words() == SECOND and parts["use"].isHidden()
