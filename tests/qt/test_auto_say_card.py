"""AUTO-SAY's card on the Needs-you page (PROVISIONAL words; `app/qt/needs.py`'s `generated`, `_do_auto_ok`,
`_do_auto_level`; `app/qt/shell.py`'s `_show_generate`), in the real window, ja and zh, with the move recorded in a real
library store as Generate records it (`library_store.record_auto_band(..., was=)`).

What a wrong answer would cost a learner: Automatic moves their level at a Generate and the page never says so (or says
it only at the next unrelated refresh); the card's explainer as a line under its title (the Qt guide: behind a ?);
buttons with no tip; a card that comes back after *OK*; a card for a move made while Automatic was on, still there after
switching it off; and a gather of the whole page at every Generate's end even when nothing moved.
"""
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication

from app import library_store as ls
from app.qt import strings
from app.services import generate
from app.services import needs as service
from tests.qt.conftest import wait_until
from tests.qt.test_needs_gone_folder import world  # noqa: F401 — the window, ja and zh
from tests.qt.test_onb_more_card import gather, view
from tests.test_library_store_support import LANGUAGES, migrated, roots

AUTO_ON = {"logic": {"selection": {"auto": True}}, "connect_enabled": True, "connect_backlog_cap": 300}


def opened(world, language, monkeypatch, settings=None, move=True):
    """The window on Needs you, Automatic on, Connect on; with `move`, Automatic's move from Common (812 words) to Rare
    (4,431) recorded in this language's real library store, as a Generate records it."""
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    store.close()
    if move:
        assert ls.record_auto_band(language, data_dir, user_files_dir, "rare", 4431, was=("common", 812))
    seed, win, _writer, ny = world(language)
    ny.data_dir = data_dir
    box = {"settings": dict(settings or AUTO_ON)}
    ny.read_settings = lambda: box["settings"]
    ny.read_connect = lambda _lang: {"needs": [], "jobs": [], "gaps": []}
    ny.find_offline = lambda _lang, _rels, _data: []
    said, opened_at = [], []
    monkeypatch.setattr(win, "say", lambda text, hold=None: said.append(text))
    monkeypatch.setattr(win, "open_setting", lambda target: opened_at.append(target))
    gather(ny, view(language))
    win.show_tab("needs")
    return win, ny, said, opened_at, box, (data_dir, user_files_dir)


def card_of(ny):
    return next((e for e in ny.entries if e.kind == service.AUTO_MOVED), None)


def button(ny, key, name):
    return next(b for b in ny.cards.buttons(key) if b.property("action") == name)


def settle():
    for _ in range(5):
        QApplication.processEvents()


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_move_is_said_with_two_tipped_buttons_and_its_line_behind_a_mark(world, language, monkeypatch):
    win, ny, _said, _at, _box, _dirs = opened(world, language, monkeypatch)
    e = card_of(ny)
    assert e is not None and e.title == "Automatic moved to Rare: 4,431 words on your list (was 812)."
    assert e.say == "More words per episode; your cards waiting stay at your limit (Keep up to 300)."
    assert e.unseen, "a new move counts on the tab until the page is opened"
    assert [b.text() for b in ny.cards.buttons(e.key)] == ["OK", "Level…"]
    assert all(b.toolTip() for b in ny.cards.buttons(e.key))
    card = ny.cards.card(e.key)
    assert getattr(card, "about", None) is not None, "its line stands behind a ?, never under the title"
    assert getattr(card, "more", None) is None, "OK ends it: no ⋯"


@pytest.mark.parametrize("language", LANGUAGES)
def test_ok_takes_this_move_off_for_good_and_the_next_move_is_said_again(world, language, monkeypatch):
    win, ny, said, _at, _box, (data_dir, user_files_dir) = opened(world, language, monkeypatch)
    key = card_of(ny).key
    button(ny, key, "auto_ok").click()
    assert wait_until(lambda: key in service.read_answered(language), 10)
    assert wait_until(lambda: strings.NEEDS_AUTO_OK in said, 5)
    gather(ny)
    assert card_of(ny) is None, "the same move is never said twice"
    # weeks later, new content grows a commoner level past the line: Automatic moves back
    assert ls.record_auto_band(language, data_dir, user_files_dir, "uncommon", 1180, was=("rare", 4431))
    gather(ny)
    e = card_of(ny)
    assert e is not None and e.title == "Automatic moved to Uncommon: 1,180 words on your list (was 4,431)."
    assert e.say == "Fewer words per episode; the words that left keep their cards."


@pytest.mark.parametrize("language", LANGUAGES)
def test_level_opens_settings_at_the_level_and_the_card_stays(world, language, monkeypatch):
    win, ny, _said, opened_at, _box, _dirs = opened(world, language, monkeypatch)
    key = card_of(ny).key
    button(ny, key, "auto_level").click()
    settle()
    assert opened_at == ["level"]
    gather(ny)
    assert card_of(ny) is not None and key not in service.read_answered(language)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_generate_that_moves_the_level_brings_the_card_in_by_itself(world, language, monkeypatch):
    # The page is open; a Generate ends (`generated`, the shell's call at a run's end: the next test) and Automatic
    # moved the level during it — the card comes without anything else happening. A Generate that moved nothing
    # gathers nothing (one row read, not the whole page).
    win, ny, _said, _at, _box, (data_dir, user_files_dir) = opened(world, language, monkeypatch, move=False)
    assert card_of(ny) is None
    n = ny.gathers
    ny.generated()                                                # nothing moved
    assert not wait_until(lambda: ny.gathers > n, 1.5), "a Generate that moved nothing: no gather"
    assert ls.record_auto_band(language, data_dir, user_files_dir, "rare", 4431, was=("common", 812))
    ny.generated()                                                # this one moved it
    assert wait_until(lambda: card_of(ny) is not None and not ny._running, 10)
    assert card_of(ny).title == "Automatic moved to Rare: 4,431 words on your list (was 812)."
    n = ny.gathers
    ny.generated()                                                # the same move: nothing new
    assert not wait_until(lambda: ny.gathers > n, 1.5)


def test_a_runs_end_in_the_window_asks_the_page_to_look(qapp, tmp_path, monkeypatch):
    # The learner's flow end to end in the shell: Generate's controller says running, then its end (the header's own
    # states) — and only the end asks Needs you to look for a move (never at every progress step).
    from tests.qt.test_jobs_bar import World
    w = World(qapp, logs_folder=str(tmp_path / "logs"))
    try:
        assert w.win.needs_you is None, "this window has no library: no Needs-you page"
        w.controller.push(state=generate.RUNNING, step="Counting words", done=1, total=2)
        w.controller.push(state=generate.CURRENT)                 # an end with no page: nothing to ask, no error
        assert wait_until(lambda: getattr(w.d.generate_state, "state", None) == generate.CURRENT)
        calls = []
        w.win.needs_you = SimpleNamespace(generated=lambda: calls.append(1))     # the page's one call, recorded
        w.controller.push(state=generate.RUNNING, step="Counting words", done=1, total=2)
        assert wait_until(lambda: getattr(w.d.generate_state, "state", None) == generate.RUNNING)
        w.controller.push(state=generate.RUNNING, step="Writing your list", done=2, total=2)
        settle()
        assert calls == [], "progress is no end"
        w.controller.push(state=generate.CURRENT)
        assert wait_until(lambda: calls == [1])
    finally:
        w.win.needs_you = None                                    # (the stand-in never meets the close)
        w.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_automatic_switched_off_takes_the_card_away(world, language, monkeypatch):
    win, ny, _said, _at, box, _dirs = opened(world, language, monkeypatch)
    assert card_of(ny) is not None
    n = ny.gathers
    box["settings"] = dict(AUTO_ON, logic={"selection": {"auto": False, "band": "rare"}})
    ny._settings_written(("logic.selection.auto", "logic.selection.band"))
    assert wait_until(lambda: ny.gathers > n and not ny._running, 10)
    settle()
    assert card_of(ny) is None


@pytest.mark.parametrize("language,cap", [("ja", 120), ("zh", 45)])
def test_a_per_language_keep_up_to_read_through_the_window_is_said_as_its_own_number(world, language, cap,
                                                                                      monkeypatch):
    # FROZEN-READS: the page reads the window's settings service, whose copy is frozen; a *Keep up to* set per language
    # ({"ja": 120, "zh": 45}, as Settings writes it) said "Keep up to 300" — the frozen copy failed the reader's dict
    # test and fell back to the default. The other tests hand the page a plain dict, which is how this hid.
    win, ny, _said, _at, _box, _dirs = opened(world, language, monkeypatch, move=False)
    service_ = win.services.settings
    service_.set({"logic.selection.auto": True, "connect_enabled": True, "connect_backlog_cap": {"ja": 120, "zh": 45}})
    assert service_.flush(10)
    ny.read_settings = service_.get                               # the page's own reader, as the window wires it
    data_dir, user_files_dir = _dirs
    assert ls.record_auto_band(language, data_dir, user_files_dir, "rare", 4431, was=("common", 812))
    gather(ny)
    e = card_of(ny)
    assert e is not None and e.say == f"More words per episode; your cards waiting stay at your limit (Keep up to {cap})."


def test_with_connect_off_the_card_never_speaks_of_cards(world, monkeypatch):
    win, ny, _said, _at, _box, _dirs = opened(world, "zh", monkeypatch,
                                              settings={"logic": {"selection": {"auto": True}}})
    e = card_of(ny)
    assert e is not None and e.say == "More words per episode."
