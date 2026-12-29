"""FIRST-DOOR: a list the open window didn't make (Connect's Generate, `surasura-cli generate`) is followed by itself.

The window read its numbers, *Journey ↗*, the guide's first step and the known count again only at the end of its own
Generate; Connect runs one in its own process. A new learner's very first list was missed until Surasura was closed and
opened, and so was every later one that moved no order. Now `cli.verbs.generate` (Connect's too) rings the library
store's bell at its end, the library reader looks at the run stamp (`subscribe_lists`) and `Services._list_made`
follows it.

What a wrong answer would cost a learner: *not analysed yet* on a book whose cards are made, and no way into their
first journey; or half a list read while it is being written; or everything read twice after their own Generate.
"""
import json
import os
import threading
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")
from app import analyzer, path_utils, run_args
from app.cli import verbs
from app.qt import shell
from app.services import library_reader
from app.services.library_reader import LibraryReader
from tests.qt.conftest import wait_until
from tests.qt.test_jobs_bar import World
from tests.test_journey_stones import _library
from tests.test_journey_stones_quiet import _argv, _the_childs_token_store  # noqa: F401  (an autouse fixture)

STAMP = analyzer.RUN_STAMP_FILE


def _stamp(text):
    """The run stamp as a Generate leaves it: `text`, or None: taken away (it is writing)."""
    path = os.path.join(path_utils.get_user_file("results"), STAMP)
    if text is None:
        os.remove(path)
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def test_a_generate_rings_the_librarys_bell_once_its_list_is_whole(monkeypatch):
    # why: the store's own bell rings before the journey is drawn; a window that looked then has nothing to wake it after
    from app import library_store, library_watch
    from app.path_utils import get_data_path
    rung = []
    monkeypatch.setattr(library_watch, "ring", lambda path: rung.append((path, library_reader.list_key())))
    monkeypatch.setattr(verbs.subprocess, "Popen", lambda *a, **k: SimpleNamespace(pid=1, wait=lambda: _stamp("run") or 0))
    monkeypatch.setattr(run_args, "analyzer_args", lambda settings, language=None, **k: _argv(language))
    _library("zh")
    os.makedirs(verbs.contract.log_folder(), exist_ok=True)              # (the command line's own start makes it)
    verbs.generate(SimpleNamespace(lang="zh", wait=60, full=False, force=True))
    assert [path for path, _key in rung[-1:]] == [library_store.library_db_path("zh", get_data_path("zh"))]
    assert rung[-1][1] is not None, "after the list, not before"


# --- the reader: a finished list, told once ------------------------------------------------------------------------- #
def test_a_list_is_told_once_when_it_is_whole_and_never_while_one_is_written():
    assert library_reader.RUN_STAMP == STAMP                # (named apart: the engine isn't imported for it)
    reader, told = LibraryReader(None, language="ja"), []
    reader._list_key = library_reader.list_key()            # (as `_run` begins)
    reader.subscribe_lists(told.append)
    reader._list_made()
    assert told == [], "no list yet"
    _stamp("run-1")
    reader._list_made()
    reader._list_made()
    assert len(told) == 1, "the first list, once"
    _stamp(None)
    reader._list_made()
    _stamp("")                                              # made, its words not written yet
    reader._list_made()
    assert len(told) == 1, "nothing while a Generate writes"
    _stamp("run-2, longer")
    reader._list_made()
    assert len(told) == 2 and told[0] != told[1], "a later one too"


def test_the_list_on_disk_at_the_start_is_no_news():
    # why: the window reads it at its start anyway; told, every start would read everything twice
    _stamp("yesterday's")
    reader, told = LibraryReader(lambda: None, language="ja"), []
    reader.subscribe_lists(told.append)
    looked = threading.Event()
    reader._look = looked.set
    reader.start()
    try:
        assert looked.wait(10)
        assert told == []
        _stamp("today's, longer")
        reader._wake.set()
        assert wait_until(lambda: told, 10)
    finally:
        reader.stop()


def test_a_list_made_before_anyone_listens_is_told_to_the_first_who_does():
    # why: the window's duties are made seconds after the reader starts; a first list ended in between is still news
    reader, told = LibraryReader(None, language="ja"), []
    _stamp("run-1")
    reader._list_made()
    reader.subscribe_lists(told.append)
    assert reader._wake.is_set(), "looked at now, not at the next change of the library"
    reader._list_made()
    assert len(told) == 1


def test_a_listener_that_fails_never_stops_the_others():
    reader, told = LibraryReader(None, language="ja"), []

    def broken(_key):
        raise RuntimeError("closed")
    reader.subscribe_lists(broken)
    reader.subscribe_lists(told.append)
    _stamp("run-1")
    reader._list_made()
    assert len(told) == 1


# --- the services: whose list it was ---------------------------------------------------------------------------------- #
def _services(state="current"):
    log = []
    s = shell.Services(library=SimpleNamespace(language="ja", chips=None),
                       writer=SimpleNamespace(language="ja", numbers=SimpleNamespace(
                           resync=lambda: log.append("numbers"), read_growth=lambda: log.append("growth"))))
    s.controller = SimpleNamespace(state=lambda: SimpleNamespace(state=state))
    s.automation = SimpleNamespace(known_changed=lambda: log.append("known"))
    s.chores = SimpleNamespace(after_generate=lambda run, outcome: log.append(("grammar", run.language, outcome)))
    s._known_moved = lambda language: log.append(("stats", language))
    s.lists_heard.append(lambda: log.append("window"))
    return s, log


ALL = ["numbers", "growth", ("stats", "ja"), "known", ("grammar", "ja", "current"), "window"]


@pytest.mark.parametrize("state", ["idle", "current", "stale", "failed", "queued"])
def test_a_list_made_elsewhere_is_followed_once_even_while_the_windows_own_run_waits(state):
    # why "queued": a run of the window's can wait for hours (paused, you reviewing): it hasn't begun, so isn't waited for
    s, log = _services(state)
    s._list_made((1, 9))
    s._list_made((1, 9))
    assert log == ALL
    s._list_made((2, 9))
    assert log == ALL * 2, "a later one too"


def test_one_step_that_fails_never_stops_the_rest():
    s, log = _services()

    def broken(_language):
        raise RuntimeError("the store is busy")
    s._known_moved = broken
    s._list_made((1, 9))
    assert log == [x for x in ALL if x != ("stats", "ja")]


def test_the_windows_own_list_is_not_followed_a_second_time():
    s, log = _services()
    _stamp("own run")
    s._generate_ended(SimpleNamespace(language="ja"), "current")
    log.clear()
    s._list_made(library_reader.list_key())
    assert log == []


@pytest.mark.parametrize("outcome, followed", [("current", False), ("dropped", True), ("failed", True)])
def test_a_list_seen_while_the_windows_own_run_goes_is_left_to_that_runs_end(outcome, followed):
    # why: the stamp may be the run's own; a run that ends with no list of its own follows the other program's
    s, log = _services("running")
    s._list_made((1, 9))
    assert log == []
    s._generate_ended(SimpleNamespace(language="ja"), outcome)
    assert ("window" in log) is followed
    assert log.count("numbers") == 1
    log.clear()
    s._generate_ended(SimpleNamespace(language="ja"), "dropped")
    assert "numbers" not in log, "owed once"


def test_a_list_that_lands_while_a_runs_end_is_told_is_not_left_to_an_end_that_was():
    # why: the controller still says *running* while its end's listeners are told; a list left to that end then was
    # followed by nobody, and the next run that made none followed it for nothing
    s, log = _services("running")
    over = s.controller.state()
    s.controller = SimpleNamespace(state=lambda: over)
    s._generate_ended(SimpleNamespace(language="ja"), "dropped")
    log.clear()
    s._list_made((1, 9))
    assert log == ALL
    s.controller = SimpleNamespace(state=lambda: SimpleNamespace(state="running"))      # the next run
    s._list_made((2, 9))
    assert log == ALL, "left to this one's end"


def test_nothing_is_followed_once_the_quit_began():
    s, log = _services()
    s.closing.set()
    s._list_made((1, 9))
    assert log == []


# --- the window's own parts ------------------------------------------------------------------------------------------- #
def test_the_first_list_brings_the_journeys_button_and_asks_the_guides_path_again(qapp, tmp_path):
    w = World(qapp, logs_folder=str(tmp_path / "logs"))
    try:
        w.start()
        button = w.d.journey_button
        wait_until(lambda: w.win._guide_asked > 0, 10)
        assert button.isHidden()
        path = os.path.join(path_utils.get_user_file("results"), shell.JOURNEY_FILE)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write("<html></html>")
        w.win._guide_soon.stop()
        w.services._list_made((1, 9))
        assert wait_until(lambda: not button.isHidden(), 5)
        assert w.win._guide_soon.isActive(), "the path's first step needs a journey to open"
    finally:
        w.close()


# --- the scenario: a fresh library, the window open, the list made by the command line's Generate (Connect's own) ------ #
def test_the_first_list_and_a_later_one_made_by_connects_generate_reach_the_open_window(qapp, monkeypatch):
    monkeypatch.setattr(run_args, "analyzer_args", lambda settings, language=None, **k: _argv(language))
    with open(path_utils.get_user_file("settings.json"), "w", encoding="utf-8") as f:
        json.dump({"target_language": "ja", "logic": {"automation": False}}, f)
    store, _ids, _names = _library("ja")
    services = shell.open_services()
    win = shell.open_window(qapp, services)
    win.first_frame.connect(win.start_duties)         # as main() connects them
    win.first_frame.connect(services.load_numbers)
    win.resize(1280, 900)
    win.show_first()
    followed = []

    def made(**more):
        """Connect's own call (`Steps._generate`), off the window's thread and out of its controller."""
        done = []

        def run():
            try:
                done.append(verbs.generate(SimpleNamespace(lang="ja", wait=60, full=False, force=False, **more)))
            except Exception as e:                    # noqa: BLE001 (shown by the assert)
                done.append(e)
        threading.Thread(target=run, daemon=True).start()
        assert wait_until(lambda: bool(done), 180)
        assert isinstance(done[0], dict) and done[0]["ran"], done
    try:
        page = win.page_widgets["current"]
        numbers = services.writer.numbers

        def pcts():
            return [e.pct for row in page.view_model.rows for e in row.episodes]
        assert wait_until(lambda: page.view_model is not None and page.view_model.state == "full", 20)
        assert wait_until(lambda: numbers.why() == "no plan: Generate first", 20)
        assert wait_until(lambda: services.has_duties() and win.duties is not None and services.started, 20)
        services.lists_heard.append(lambda: followed.append(1))
        assert set(pcts()) == {None} and win.duties.journey_button.isHidden()
        made()
        assert wait_until(lambda: not win.duties.journey_button.isHidden(), 10), "Journey: the door"
        assert wait_until(lambda: None not in pcts(), 20), (numbers.why(), pcts())
        assert followed == [1], "once"
        first = pcts()
        # later: words learned since, no order moved — the list Connect makes again
        words = [ln.split(",")[0] for ln in open(os.path.join(path_utils.get_user_file("results"), verbs.PRIORITY_CSV),
                                                 encoding="utf-8-sig").read().splitlines()[1:200]]
        known = os.path.join(path_utils.get_user_files_path("ja"), "KnownWord.json")
        with open(known, "w", encoding="utf-8") as f:
            json.dump({"words": [{"dictForm": x, "knownStatus": "KNOWN", "hasCard": False, "language": "ja"}
                                 for x in words]}, f, ensure_ascii=False)
        made()
        assert wait_until(lambda: sum(pcts()) > sum(first), 20), (numbers.why(), first, pcts())
        assert followed == [1, 1]
        assert services.controller.state().state not in ("queued", "running"), "none of it the window's own run"
    finally:
        win.close()
        services.shutdown(2.0)
        store.close()
