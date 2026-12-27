"""REPAIR-3: *Repair* on the line that says the library needs one, in the real window with the real helper.

What a wrong answer would cost: a library locked with nothing to press (as the 3.0 window was); a press that shows
nothing while it works, or never ends because the window itself holds the damaged file open; or a Repair that lost
something and doesn't say so. Real files, really damaged, ja and zh; nothing opens on the desktop."""

import json
import os
import sqlite3
import threading

import pytest

pytest.importorskip("PyQt6")

from PyQt6.QtWidgets import QApplication

from app import library_store as ls
from app.qt import strings
from app.services import chores as chores_module
from tests.qt.conftest import wait_until
from tests.qt.test_shell_library import _settings, opened  # noqa: F401  (a fixture)
from tests.test_library_store_support import LANGUAGES, corrupt_table, migrated, roots

PAGES = ("current", "finished", "needs")


def _library(language, damaged=True, copied=True):
    """`language`'s library, one move past its copy (`copied`: the copy has it too), then damaged on the disk."""
    _settings(target_language=language)
    store = migrated(language)
    dirs = roots(language)
    ids = store.ids("now")
    ls.maintain(language, *dirs)
    store.move([ids[0]], "now", after_id=ids[-1])
    order, db = store.ids("now"), store.db_path
    store.close()
    if copied:
        ls.maintain(language, *dirs)
    if damaged:
        corrupt_table(db, "trash")
        ls.maintain(language, *dirs, check_integrity=True)
        assert os.path.exists(ls.damaged_marker(db))
    return db, dirs, order


def ls_ids(language, dirs):
    with ls.open_store(language, *dirs) as store:
        return store.ids("now")


def _bars(win):
    return [win.page_widgets[n].state_bar for n in PAGES]


def _shows(win, line):
    return all(b.text() == line and not b.isHidden() for b in _bars(win))


def _helper_asked(win, services):
    """What the window's start asks of the library's helper (`Chores._maintain`), its bridge attached; no other duty."""
    if services.chores is None:
        services.chores = chores_module.Chores(services.registry, services.settings, services.language)
        win.bridge.attach(chores=services.chores)
        win.bridge.repaired.connect(lambda told: win._say_repaired(*told))
    services.chores._maintain()


@pytest.fixture
def toasts(monkeypatch):
    """Every toast's words, as it is shown."""
    from app.qt import toast
    said, real = [], toast.ToastHost.show

    def show(self, text, *a, **k):
        said.append(text)
        return real(self, text, *a, **k)
    monkeypatch.setattr(toast.ToastHost, "show", show)
    return said


# --- the whole way, with the real helper ------------------------------------------------------------------------------ #

@pytest.mark.parametrize("language", LANGUAGES)
def test_one_press_mends_a_damaged_library_and_says_what_was_lost(opened, toasts, language, real_store_helper):
    db, dirs, order = _library(language)
    services, win = opened()
    assert wait_until(lambda: _shows(win, strings.DAMAGED_LINE), 10)
    bar = win.page_widgets["current"].state_bar
    assert bar.repair.isVisible() and bar.repair.toolTip() == strings.REPAIR_TIP and bar.repair.text() == strings.REPAIR
    bar.repair.click()
    assert _shows(win, strings.REPAIRING), "said on every page in the frame of the press"
    assert bar.cross.isHidden() and win.presses.find(("repair", language)).live()
    assert bar.repair.isEnabled() and not any(b.repair.isEnabled() for b in _bars(win)[1:])
    assert wait_until(lambda: toasts, 60), bar.text()
    assert toasts == [strings.REPAIRED["nothing"]]
    assert wait_until(lambda: all(b.isHidden() for b in _bars(win)), 10), [b.text() for b in _bars(win)]
    view = win.page_widgets["current"].view_model
    assert view.state == "full" and not os.path.exists(ls.damaged_marker(db))
    with ls.open_store(language, *dirs) as store:
        assert store.ids("now") == order, "the move made before the damage stands"
        assert ls.quick_check(store.conn, db) == "ok"
        assert ls.repair_note(store, untold=True) is None, "told once"
    assert [n for n in os.listdir(os.path.dirname(db)) if ".corrupt." in n], "the damaged file is kept"
    assert all(b.repair.isEnabled() and b.repair.isHidden() for b in _bars(win))


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_library_open_in_the_window_when_it_turns_damaged_is_mended_there(opened, toasts, language,
                                                                            real_store_helper):
    """The window's own threads (the view's, the writer's, the sync worker's, the looks') hold the file as it is found
    damaged: each lets go, or Windows would never let the file be set aside."""
    db, dirs, order = _library(language, damaged=False, copied=False)
    services, win = opened()
    assert wait_until(lambda: win.page_widgets["current"].view_model is not None
                      and win.page_widgets["current"].view_model.state == "full", 10)
    services.writer.move([ls_ids(language, dirs)[0]], "now", end=True)
    assert services.writer.idle(20)
    order = ls_ids(language, dirs)
    assert wait_until(lambda: services.library._syncer is not None, 10)     # (the open's own full sync)
    win.search.edit.setText("a")                            # every worker that keeps a handle has opened one: a search,
    win.search._ask()                                       # the numbers, a move of the writer's, the looks
    assert wait_until(lambda: win.search.searcher is not None and win.search.searcher.runs, 10)
    corrupt_table(db, "trash")
    ls.maintain(language, *dirs, check_integrity=True)
    services.library.refresh()
    assert wait_until(lambda: _shows(win, strings.DAMAGED_LINE), 10)
    win.page_widgets["finished"].state_bar.repair.click()
    assert wait_until(lambda: toasts, 60), _bars(win)[0].text()
    assert "changes since" in toasts[0] and wait_until(lambda: _shows(win, toasts[0]), 10), "what may be missing stands"
    assert all(b.repair.isHidden() for b in _bars(win))
    with ls.open_store(language, *dirs) as store:
        assert store.ids("now") == order


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_library_marked_for_one_bad_read_is_let_go_with_nothing_pressed(opened, toasts, language, real_store_helper):
    db, dirs, order = _library(language, damaged=False)
    ls.mark_damaged(db, "one wrong read")
    services, win = opened()
    assert wait_until(lambda: _shows(win, strings.DAMAGED_LINE), 10)
    _helper_asked(win, services)
    assert wait_until(lambda: not os.path.exists(ls.damaged_marker(db)), 60)
    assert wait_until(lambda: all(b.isHidden() for b in _bars(win)), 20), [b.text() for b in _bars(win)]
    assert toasts == [], "nobody pressed: nothing to say"
    with ls.open_store(language, *dirs) as store:
        assert store.ids("now") == order


@pytest.mark.parametrize("language", LANGUAGES)
def test_repair_pressed_on_a_whole_library_says_nothing_was_wrong(opened, toasts, language, real_store_helper):
    db, dirs, order = _library(language, damaged=False)
    ls.mark_damaged(db, "one wrong read")
    services, win = opened()
    assert wait_until(lambda: _shows(win, strings.DAMAGED_LINE), 10)
    _bars(win)[0].repair.click()
    assert wait_until(lambda: toasts, 60)
    assert toasts == [strings.REPAIRED["whole"]]
    assert not [n for n in os.listdir(os.path.dirname(db)) if ".corrupt." in n]


# --- what the line says when it couldn't, and who else asks ------------------------------------------------------------ #

@pytest.mark.parametrize("why", ["busy", "update", "newer", "failed"])
def test_a_repair_that_did_not_finish_says_why_and_can_be_pressed_again(opened, toasts, monkeypatch, why):
    _library("ja")
    services, win = opened()
    assert wait_until(lambda: _shows(win, strings.DAMAGED_LINE), 10)
    asked, go = [], threading.Event()

    def repair(language, registry, going=None):
        asked.append(language)
        go.wait(20)
        return {"why": why, "note": None}
    monkeypatch.setattr(chores_module, "repair_library", repair)
    first = _bars(win)[0]
    at = first.repair.pos()
    first.repair.click()
    QApplication.processEvents()
    assert first.repair.pos() == at, "it stays where it was pressed"
    first.repair.click()                                    # a second press, and one from another page: one Repair
    win._repair(_bars(win)[1].repair)
    assert wait_until(lambda: asked, 5)
    go.set()
    assert wait_until(lambda: _shows(win, strings.REPAIR_NOT[why]), 10)
    assert asked == ["ja"] and toasts == []
    assert all(not b.repair.isHidden() and b.repair.isEnabled() and not b.cross.isHidden() for b in _bars(win))
    go.clear()
    _bars(win)[2].repair.click()
    assert _shows(win, strings.REPAIRING)
    go.set()
    assert wait_until(lambda: len(asked) == 2 and _shows(win, strings.REPAIR_NOT[why]), 10)
    first.cross.click()                                     # ✕ hides it, its reason too
    assert all(b.isHidden() for b in _bars(win))


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_start_on_a_damaged_library_shows_the_list_as_it_was_last_seen(opened, language, real_store_helper):
    """Nothing can be read until it is repaired: an empty page there said the whole library was gone."""
    db, dirs, order = _library(language, damaged=False)
    services, win = opened()
    current = lambda w: w.page_widgets["current"]           # noqa: E731
    assert wait_until(lambda: current(win).view_model is not None and current(win).view_model.state == "full", 10)
    cache = services.library.cache_file
    assert wait_until(lambda: os.path.exists(cache), 20)
    titles = [r.title for r in current(win).view_model.rows]
    said = current(win).view_model.subline
    win.close()
    services.shutdown(2.0)
    corrupt_table(db, "trash")
    ls.maintain(language, *dirs, check_integrity=True)
    services, win = opened()
    assert wait_until(lambda: _shows(win, strings.DAMAGED_LINE), 10)
    services.library.refresh(mode=True)
    assert not wait_until(lambda: not current(win).view_model.rows, 0.5)
    assert titles and [r.title for r in current(win).view_model.rows] == titles
    assert current(win).view_model.subline == said and "nothing added yet" not in said
    assert current(win).view_model.loading, "no other page says it is empty: nobody knows yet"
    _bars(win)[0].repair.click()
    assert wait_until(lambda: current(win).view_model.state == "full", 60), _bars(win)[0].text()
    assert [r.title for r in current(win).view_model.rows] == titles


def test_what_could_not_be_brought_back_stands_until_its_cross(opened):
    _library("ja", damaged=False)
    services, win = opened()
    assert wait_until(lambda: getattr(win.page_widgets["current"].view_model, "state", None) == "full", 10)
    note = {"lost": ls.MARKS, "aside": "x"}
    win._say_repaired("ja", note)
    assert _shows(win, strings.repaired(note)) and all(b.repair.isHidden() for b in _bars(win))
    services.library.refresh()
    assert not wait_until(lambda: any(b.isHidden() for b in _bars(win)), 0.3)
    win.language = "zh"                                     # the other language opened, and back: still there
    win._repair_lost()
    assert all(b.isHidden() for b in _bars(win))
    win.language = "ja"
    win._repair_lost()
    assert _shows(win, strings.repaired(note))
    _bars(win)[1].cross.click()
    assert all(b.isHidden() for b in _bars(win))
    win._say_repaired("ja", {"lost": ls.NOTHING})
    assert all(b.isHidden() for b in _bars(win)), "nothing lost: the toast says it all"


def test_another_languages_repair_names_it(opened, toasts, monkeypatch):
    """Pressed, then the other language opened: its end is said with its name, and never on this one's lines."""
    _library("ja")
    services, win = opened()
    assert wait_until(lambda: _shows(win, strings.DAMAGED_LINE), 10)
    go = threading.Event()
    answers = [{"why": "busy", "note": None}, {"why": None, "note": {"lost": ls.MARKS}}]

    def repair(language, registry, going=None):
        go.wait(20)
        return answers.pop(0)
    monkeypatch.setattr(chores_module, "repair_library", repair)
    for words in (strings.REPAIR_NOT["busy"], strings.REPAIRED["marks"]):
        win.language = "ja"
        win._repair(_bars(win)[0].repair)
        win.language = "zh"
        win._repair_line(None)
        go.set()
        assert wait_until(lambda: toasts and toasts[-1] == f"日本語 · {words}", 10), toasts
        go.clear()
        assert all(b.text() == strings.DAMAGED_LINE for b in _bars(win))
    win.language = "ja"


def test_a_drag_or_a_menu_during_a_repair_never_asks_for_a_second_press(opened, monkeypatch):
    _library("ja")
    services, win = opened()
    assert wait_until(lambda: _shows(win, strings.DAMAGED_LINE) and win.moves is not None, 10)
    go = threading.Event()
    monkeypatch.setattr(chores_module, "repair_library",
                        lambda *_a: go.wait(20) and {"why": "failed", "note": None})
    _bars(win)[0].repair.click()
    assert win.moves.refused() == strings.REPAIRING
    go.set()
    assert wait_until(lambda: _shows(win, strings.REPAIR_NOT["failed"]), 10)


def test_a_repair_that_raised_says_so_and_never_keeps_running(opened, monkeypatch):
    _library("ja")
    services, win = opened()
    assert wait_until(lambda: _shows(win, strings.DAMAGED_LINE), 10)

    def broken(language, registry, going=None):
        raise OSError("no such helper")
    monkeypatch.setattr(chores_module, "repair_library", broken)
    _bars(win)[0].repair.click()
    assert wait_until(lambda: _shows(win, strings.REPAIR_NOT["failed"]), 10)
    assert not win._repairing()


def test_the_line_hidden_by_its_cross_stands_again_when_a_move_is_refused(opened):
    _library("ja")
    services, win = opened()
    assert wait_until(lambda: _shows(win, strings.DAMAGED_LINE), 10)
    _bars(win)[0].cross.click()
    assert all(b.isHidden() for b in _bars(win))
    assert wait_until(lambda: win.moves is not None, 10)
    said = win.moves.refused()
    assert "press Repair at the top of Current" in said
    assert _shows(win, strings.DAMAGED_LINE) and all(not b.repair.isHidden() for b in _bars(win))


def test_other_read_only_lines_carry_no_repair(opened):
    _library("ja")
    services, win = opened()
    assert wait_until(lambda: _shows(win, strings.DAMAGED_LINE), 10)
    view = win.page_widgets["current"].view_model
    for reason in ("made by a newer Surasura", "busy", "io:disk full"):
        win.page_widgets["current"].set_view(view._replace(reason=reason))
        bar = _bars(win)[0]
        assert not bar.isHidden() and bar.repair.isHidden(), reason


# --- a Repair whose window closed ------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_a_repair_whose_window_closed_is_told_at_the_next_start(opened, toasts, language):
    db, dirs, order = _library(language, copied=False)
    assert ls.maintain(language, *dirs, repair=True) in (ls.EXIT_DONE, ls.EXIT_NOTHING)       # (it ran on, unseen)
    services, win = opened()
    assert wait_until(lambda: win.page_widgets["current"].view_model is not None, 10)
    for _ in range(40):                                     # (a library busy that moment: asked again, as the window
        _helper_asked(win, services)                        # does at its next focus)
        if wait_until(lambda: toasts, 0.5):
            break
    assert toasts, "never told"
    assert toasts[0].startswith("✓ Library repaired")
    _helper_asked(win, services)
    assert not wait_until(lambda: len(toasts) > 1, 0.5), "once"


def test_a_window_closing_during_a_repair_leaves_its_word_for_the_next_start(real_store_helper):
    """The helper goes on; the worker that waited for it goes at once (the quit never waits for it), its note untold."""
    from app.services import jobs as jobs_module
    db, dirs, order = _library("ja")
    going = threading.Event()
    going.set()
    with open(db, "rb"):
        assert chores_module.repair_library("ja", jobs_module.JobRegistry(), going.is_set) is None
    assert wait_until(lambda: not os.path.exists(ls.damaged_marker(db)), 30)
    with ls.open_store("ja", *dirs) as store:
        assert ls.repair_note(store, untold=True)["lost"] == ls.NOTHING


def test_a_library_whose_copy_a_newer_surasura_saved_says_so(real_store_helper):
    import json
    from app.services import jobs as jobs_module
    db, dirs, order = _library("ja")
    with open(ls.manifest_path(dirs[1]), encoding="utf-8") as f:
        doc = json.load(f)
    doc["surasura_library"]["format"] = ls.COPY_FORMAT + 1
    with open(ls.manifest_path(dirs[1]), "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    assert chores_module.repair_library("ja", jobs_module.JobRegistry())["why"] == "newer"
    assert os.path.exists(db), "nothing moved"


def test_stop_and_quit_ends_a_repair_and_the_next_press_goes_on(monkeypatch, real_store_helper):
    """The sheet names it and its *Stop and quit* is no empty button: the helper ends, nothing is lost, and the next
    Repair mends it."""
    from app.services import jobs as jobs_module
    db, dirs, order = _library("ja")
    registry = jobs_module.JobRegistry()
    with open(db, "rb"):                                    # still open somewhere: the helper waits, so it is caught
        got = []
        t = threading.Thread(target=lambda: got.append(chores_module.repair_library("ja", registry)))
        t.start()
        assert wait_until(lambda: jobs_module.detached_at_quit(registry.live()), 20)
        assert jobs_module.detached_at_quit(registry.live())[0].label == chores_module.REPAIR_LABEL
        assert jobs_module.stop_at_quit(registry)
        t.join(20)
    assert got == [{"why": "failed", "note": None}] and not registry.live()
    assert ls.check_mode("ja", dirs[0])[1] == "damaged"
    assert chores_module.repair_library("ja", registry)["note"]["lost"] == ls.NOTHING
    assert ls_ids("ja", dirs) == order


def test_every_ending_has_its_words():
    for lost in (ls.WHOLE, ls.NOTHING, ls.SINCE, ls.MARKS, ls.ORDER):
        line = strings.repaired({"lost": lost, "since": None})
        assert line.startswith("✓") and "{" not in line
    assert "nothing lost" not in strings.repaired({"lost": "a kind a later version made"})


# --- REPAIR-4: damage only a read of the list meets ------------------------------------------------------------------- #

def _seen_then_damaged(opened, language, part):
    """`language`'s library shown once and closed, then `part` of its file (None: nothing) damaged with nothing marked.
    -> (db, dirs, order, the titles last shown)."""
    db, dirs, order = _library(language, damaged=False)
    for _open in range(2):                                  # (the first one's own sync moves the store: the second's
        services, win = opened()                            # saved screen is the library's as it stands)
        page = win.page_widgets["current"]
        assert wait_until(lambda: page.view_model is not None and page.view_model.state == "full"
                          and not page.view_model.cached, 10)
        assert wait_until(lambda: os.path.exists(services.library.cache_file), 20)
        titles = [r.title for r in page.view_model.rows]
        win.close()
        services.shutdown(2.0)
    ls.maintain(language, *dirs)
    if part is not None:
        corrupt_table(db, part)
    ls._DOUBTS.clear()
    assert titles and not os.path.exists(ls.damaged_marker(db))
    return db, dirs, order, titles


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("part", ["items", "works", "pieces", "items_order"])
def test_a_damaged_list_ends_at_the_line_with_repair_and_one_press_mends_it(opened, toasts, language, part,
                                                                            real_store_helper):
    """The open finds nothing wrong: the reader does. It stood at *Updating your library…* for good, nothing to press."""
    db, dirs, order, titles = _seen_then_damaged(opened, language, part)
    services, win = opened()
    page = win.page_widgets["current"]
    if part == "items_order":                               # (no read of an open window's needs it: the launch's look)
        _helper_asked(win, services)
    assert wait_until(lambda: _shows(win, strings.DAMAGED_LINE), 10), (part, _bars(win)[0].text())
    assert all(not b.repair.isHidden() for b in _bars(win)) and not page.view_model.busy
    assert [r.title for r in page.view_model.rows] == titles, "the list as last seen, never an empty page"
    _bars(win)[0].repair.click()
    assert wait_until(lambda: toasts, 60), _bars(win)[0].text()
    assert toasts == [strings.REPAIRED["nothing"]]
    assert wait_until(lambda: page.view_model.state == "full" and all(b.isHidden() for b in _bars(win)), 20)
    assert ls_ids(language, dirs) == order
    assert [n for n in os.listdir(os.path.dirname(db)) if ".corrupt." in n]


def _saved_screen_stands(monkeypatch):
    """The saved first screen counts as the library's as it stands (the start's own sync may move the store)."""
    from app.services import library_reader

    def key(reader, _h):
        with open(reader.cache_file, encoding="utf-8") as f:
            return json.load(f)["key"]
    monkeypatch.setattr(library_reader.LibraryReader, "_key_now", key)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_library_busy_as_the_window_opens_shows_its_last_screen_and_keeps_a_done_pressed_on_it(opened, language,
                                                                                                 monkeypatch):
    """The window's own threads open the library at once, and one of them can meet it busy: the first ask got no answer,
    and the next came 2 s later, the page empty till then. A sound library: a press at the start is never lost."""
    from app.services import library_reader
    db, dirs, order, titles = _seen_then_damaged(opened, language, None)
    _saved_screen_stands(monkeypatch)
    real, asked, first, go = ls._probe, [], [], threading.Event()

    def probe(path, wait):
        if threading.current_thread().name == "library-reader" and not asked:
            asked.append(path)
            return "read-only", "busy"
        return real(path, wait)
    publish, look = library_reader.LibraryReader._publish, library_reader.LibraryReader._look
    monkeypatch.setattr(ls, "_probe", probe)
    monkeypatch.setattr(library_reader.LibraryReader, "_publish",
                        lambda reader, view, *a: (first.append(view.cached), publish(reader, view, *a))[1])
    monkeypatch.setattr(library_reader.LibraryReader, "_look", lambda reader: (go.wait(20), look(reader))[1])
    services, win = opened()
    page = win.page_widgets["current"]
    assert wait_until(lambda: page.view_model is not None and page.view_model.rows and win.moves is not None, 10)
    assert asked and first == [True] and [r.title for r in page.view_model.rows] == titles
    held = sqlite3.connect(db, isolation_level=None)        # (busy again as it is pressed: another program writes)
    held.execute("BEGIN IMMEDIATE")
    row = page.view_model.rows[0]
    ep = next(e for e in row.episodes if not e.watched)
    win.moves.done(row, ep)
    assert ep.id in win.moves.expect_marks
    go.set()
    assert wait_until(lambda: services.writer.attempts, 10) and services.writer.pending()
    held.execute("ROLLBACK")
    held.close()
    assert services.writer.idle(20)
    assert wait_until(lambda: not page.view_model.cached, 10)
    assert next(e for r in page.view_model.rows for e in r.episodes if e.id == ep.id).watched, "its ✓ stands"
    assert not os.path.exists(ls.damaged_marker(db)) and all(b.repair.isHidden() for b in _bars(win))
    with ls.open_store(language, *dirs) as store:
        assert store.item(ep.id)["watched"]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("when", ["at the start", "while open"])
def test_a_done_pressed_before_the_damage_is_known_is_taken_back_never_shown_as_kept(opened, language, when, monkeypatch):
    """`at the start`: on the saved first screen, the library not read yet (the preview's own case)."""
    if when == "at the start":
        db, dirs, order, titles = _seen_then_damaged(opened, language, "items")
        _saved_screen_stands(monkeypatch)
    else:
        db, dirs, order = _library(language, damaged=False)
    go, real = threading.Event(), ls._look_again
    monkeypatch.setattr(ls, "_look_again", lambda *a: (go.wait(30), real(*a))[1])
    services, win = opened()
    page = win.page_widgets["current"]
    assert wait_until(lambda: page.view_model is not None and page.view_model.rows and win.moves is not None, 10)
    if when == "while open":
        assert wait_until(lambda: page.view_model.state == "full" and not page.view_model.cached, 10)
        corrupt_table(db, "items")
    row = page.view_model.rows[0]
    ep = next(e for e in row.episodes if not e.watched)
    win.moves.done(row, ep)
    assert ep.id in win.moves.expect_marks, "its ✓ at once, as ever"
    go.set()
    assert wait_until(lambda: _shows(win, strings.DAMAGED_LINE), 10), _bars(win)[0].text()
    assert wait_until(lambda: not win.moves.expect_marks and not services.writer.pending(), 10), win.moves.expect_marks
    assert page.view_model.rows, "the list still stands"
    assert not next(e for r in page.view_model.rows for e in r.episodes if e.id == ep.id).watched
    win.close()
    services.shutdown(2.0)
    assert ls.maintain(language, *dirs, repair=True) == ls.EXIT_DONE
    with ls.open_store(language, *dirs) as store:
        assert not store.item(ep.id)["watched"] and store.ids("now") == order
