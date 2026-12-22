"""SUBS-ASK-2: `SourceLooks.reading`, what *Needs you* waits for — a folder's look may settle a file gone, a video missing
or an audiobook's book by itself. True from the ask to the summary that tells the window of its end, with no gap (a card
asked in one is a question about something settled a second later); False once it is told, and for one that hangs (a
card would never come). A hato that hangs is not a folder that doesn't answer. ja + zh where a library is read.
"""
import os
import threading

import pytest

from app import library_store as ls, no_subs, sources
from app.services import source_looks
from tests import services_helpers as h
from tests.test_library_store_support import LANGUAGES
from tests.test_sources_scan import _drive, _empty, _fresh_module_state, _settle, _text, _write  # noqa: F401

SHOW = {"ja": "葬送のフリーレン", "zh": "慶余年"}


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def made(monkeypatch):
    """`made(language, folders)` -> (looks, told, ended, roots): the looks over a library reading `folders`; `told`:
    what `reading` said as each summary came."""
    opened = []

    def make(language, folders=("one",), read=True):
        store, data_dir = _empty(language)
        roots = []
        for name in folders:
            _write(os.path.join(_drive(name), SHOW[language], f"{SHOW[language]} - 01.{language}.srt"), _text(language, 1))
            _settle(_drive(name))
            if read:
                with store:
                    roots.append(store.add_source(_drive(name)))
        monkeypatch.setattr(source_looks.tracks, "fill", lambda *a, **k: {})
        monkeypatch.setattr(source_looks.no_subs, "find", lambda *a, **k: {})
        looks = source_looks.SourceLooks(ls.StoreOpener(language, data_dir, store.user_files_dir), language,
                                         kind=lambda _p: "network", clock=_Clock())
        told, ended = [], []
        looks.on_result = lambda summary: told.append(looks.reading())
        looks.on_ended = lambda ok, why: ended.append((ok, why))
        opened.append(looks)
        return looks, told, ended, roots
    yield make
    for looks in opened:
        looks.close()
        looks._worker.idle(10)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_folder_added_is_read_from_the_press_to_its_summary_with_no_gap(made, monkeypatch, language):
    looks, told, ended, _roots = made(language, ("one", "two"), read=False)
    before, real = [], ls.Store.add_source

    def add_source(store, *a, **k):                 # (after the worker took the add, before its folder's look)
        before.append(looks.reading())
        return real(store, *a, **k)
    monkeypatch.setattr(ls.Store, "add_source", add_source)
    assert not looks.reading()
    answers = []
    assert looks.add(_drive("one"), lambda a: answers.append(looks.reading())) and looks.reading()
    assert looks.add(_drive("two"), lambda a: answers.append(looks.reading()))
    assert looks.idle(20)
    assert before == [True, True] and answers == [True, True]
    assert told == [True, False], "the first's summary: the second still waits; the second's: done"
    assert ended == [] and not looks.reading()


def test_a_look_behind_another_summary_is_still_waited_for(made, monkeypatch):
    """The listing (Settings opens, a language switch) tells its summary while a look waits its turn."""
    looks, told, _ended, _roots = made("ja")
    go = threading.Event()
    looks._worker.put(go.wait, 20)                              # the worker busy: both asks below wait behind it
    assert looks.listing() and looks.asked(refreshed=True)
    go.set()
    assert looks.idle(20)
    assert told == [True, False]


def test_a_look_that_hangs_is_not_waited_for_and_one_that_goes_on_is(made, monkeypatch):
    looks, told, ended, _roots = made("ja")
    begun, go, passed, end = (threading.Event() for _n in range(4))

    def scan(store, language, root_id, stop=None, **_k):
        begun.set()
        go.wait(20)
        stop()                                                  # a file passed: alive again
        passed.set()
        end.wait(20)
        return {"added": 0, "waiting": 0, "reachable": True}
    monkeypatch.setattr(sources, "scan", scan)
    assert looks.asked(refreshed=True) and begun.wait(20)
    looks._clock.now += no_subs.STUCK_S - 1
    assert looks.reading() and not looks.asked() and ended == []
    looks._clock.now += 2
    assert not looks.reading()
    looks.asked()                                               # the window's tick says it
    assert ended == [(False, "a folder doesn't answer")]
    go.set()
    assert passed.wait(20) and looks.reading()
    looks.asked()
    assert len(ended) == 1
    end.set()
    assert looks.idle(20) and told == [False] and ended[1:] == [(True, None)]


def test_a_hato_that_hangs_never_fails_a_refresh_nor_lets_the_cards_ask_early(made, monkeypatch):
    """The finders' round is overdue (hato hangs) as Refresh is pressed: the folders answer, so nothing says they don't."""
    looks, told, ended, _roots = made("ja")
    begun, go, real = threading.Event(), threading.Event(), sources.scan

    def scan(*a, **k):
        begun.set()
        go.wait(20)
        return real(*a, **k)
    monkeypatch.setattr(sources, "scan", scan)
    monkeypatch.setattr(no_subs, "overdue", lambda _lang: True)
    looks.asked(refreshed=True)
    assert begun.wait(20) and looks._asks.idle(20)
    assert ended == [] and looks.reading()
    go.set()
    assert looks.idle(20) and ended == [(True, None)] and told == [False]


@pytest.mark.parametrize("press", ["add", "find"])
def test_a_press_that_tells_no_summary_still_says_its_end(made, monkeypatch, press):
    """No store (busy, damaged): no summary comes, so a card held for it would wait for the next hour's look."""
    looks, told, ended, roots = made("ja")
    monkeypatch.setattr(looks, "_store", lambda: None)
    answers = []
    if press == "add":
        looks.add(_drive("two"), answers.append)
    else:
        looks.find_new_folder(roots[0], _drive("two"), answers.append)
    assert h.until(lambda: answers, seconds=10) and looks.idle(10)
    assert told == [] and ended == [(False, None)] and not looks.reading()
