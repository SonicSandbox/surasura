"""SUBS-ASK-2, the three other *Needs you* cards that could ask before their own worker was done, in the real window:

- *file gone*: a copy gone from `Library` is put back from its original by the start's folder look (item 8a);
- *no video*: Connect's reason is from its last start; the start's folder look finds the video that came since;
- *Which book is it?* / *Is this audiobook that book?*: an audiobook is taken in before the folder that holds its book is
  looked at (the second: another edition, unsure, is in the first folder).

What a wrong answer would cost: a learner points a "gone" file somewhere else, or says *It has no book*, about something
Surasura settles by itself seconds later. Real store, window and looks, each folder's look held until the test lets it
go. ja + zh.
"""
import os
import threading
import time

import pytest

from app import library_store as ls, no_subs, settings_manager, sources
from app.connect import runner
from app.qt import strings
from app.services import needs as service
from tests.qt import test_drag
from tests.qt.conftest import wait_until
from tests.qt.test_drag import real  # noqa: F401 (the fixture, by name)
from tests.test_audiobook_items import _audio_folder, _epub, _fit
from tests.test_library_store_support import LANGUAGES
from tests.test_sources_scan import _drive, _empty, _look, _settle, _start_afresh, _text, _video, _write

EARLY = (service.GONE, service.FILES_FOLDER, service.LIBRARY_GONE, service.NO_VIDEO, service.AUDIOBOOK_FIND,
         service.AUDIOBOOK_ASK)
SHOW = {"ja": "葬送のフリーレン", "zh": "慶余年"}
BOOK = {"ja": "銀河鉄道の夜", "zh": "孔乙己"}


class _Held:
    """`sources.scan`, each folder's look held until `let_go(folder)` (or `all`): (`begun`: the folders reached)."""

    def __init__(self):
        self.real, self.open, self.begun, self.all = sources.scan, {}, [], threading.Event()

    def __call__(self, store, language, root_id, **kw):
        path = next(r["path"] for r in store.sources(all=True, counts=False) if r["id"] == root_id)
        name = os.path.basename(path)
        self.begun.append(name)
        gate = self.open.setdefault(name, threading.Event())
        while not gate.wait(0.02) and not self.all.is_set():
            pass
        return self.real(store, language, root_id, **kw)

    def let_go(self, name):
        self.open.setdefault(name, threading.Event()).set()


@pytest.fixture
def start(real, monkeypatch):  # noqa: F811
    """`start(language, prepare)` -> the window opened on the library `prepare(store, data_dir)` left, its folders'
    first looks held."""
    held = _Held()

    def make(language, prepare, connect=None):
        def library(lang):
            store, data_dir = _empty(lang)
            return prepare(store, data_dir) or store
        monkeypatch.setattr(test_drag, "migrated", library)
        monkeypatch.setattr(sources, "scan", lambda *a, **k: held(*a, **k) if threading.current_thread() is not
                            threading.main_thread() else held.real(*a, **k))
        store, win, _writer = real(language)
        ny, shown = win.needs_you, []
        if connect is not None:
            settings_manager.save_keys({"connect_enabled": True})
            ny.read_settings = lambda: dict(settings_manager.load_settings(), connect_enabled=True)
            record = connect(store)                 # (read here: a store handle is its own thread's)
            ny.read_connect = lambda _lang: record
        ny.changed.connect(lambda *_a: shown.extend(e for e in ny.shown_entries() if e.kind in EARLY))
        if win.looks is None:
            win._open_looks(win.services.writer)
        win.looks.asked(refreshed=True)
        return store, win, shown
    yield make, held
    held.all.set()


def _cards(win):
    return [e for e in win.needs_you.shown_entries() if e.kind in EARLY]


def _asked_again(win):
    """The page gathered afresh now (as opening its tab or any other change does)."""
    ny = win.needs_you
    n = ny.gathers
    ny.refresh()
    assert wait_until(lambda: ny.gathers > n and not ny._running, 15)


def _show(language, src, n=3):
    show = SHOW[language]
    paths = [_write(os.path.join(src, show, f"{show} - {e:02d}.{language}.srt"), _text(language, e))
             for e in range(1, n + 1)]
    _settle(src)
    return paths


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_copy_the_starts_look_puts_back_is_never_said_gone(start, language):
    make, held = start
    src = _drive("shows")

    def prepare(store, data_dir):
        _show(language, src)
        with store:
            _look(store, language, store.add_source(src), first=True)
        return _start_afresh(language, store, data_dir)
    store, win, shown = make(language, prepare)
    assert wait_until(lambda: held.begun, 15)
    _asked_again(win)
    assert _cards(win) == [] and shown == [], [e.title for e in shown]
    held.all.set()
    assert win.looks.idle(20)
    assert set(a for (a,) in store.conn.execute("SELECT availability FROM items")) == {"available"}
    _asked_again(win)
    assert shown == [], [e.title for e in shown]


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_video_the_starts_look_finds_is_never_asked_for(start, language):
    make, held = start
    src = _drive("shows")

    def prepare(store, _data_dir):
        paths = _show(language, src, n=2)
        with store:
            _look(store, language, store.add_source(src), first=True)
        for n, p in enumerate(paths):
            _video(p[:-len(f".{language}.srt")] + ".mkv", body=b"\x1a\x45\xdf\xa3 fake %d " % n)
        _settle(src)
        sources._LOOKED.clear()
        return ls.open_store(language, store.data_dir, store.user_files_dir)
    store, win, shown = make(language, prepare, connect=lambda s: {"jobs": [
        {"item": i, "job": i, "state": "waiting", "reason": runner.NO_VIDEO} for i in s.ids("now")],
        "needs": [], "gaps": []})
    assert wait_until(lambda: held.begun, 15)
    _asked_again(win)
    assert _cards(win) == [] and shown == [], [e.title for e in shown]
    held.all.set()
    assert win.looks.idle(20)
    _asked_again(win)                       # Connect hasn't looked again yet: its reason is still the old one
    assert shown == [], [e.title for e in shown]


@pytest.mark.parametrize("unsure", [False, True])
@pytest.mark.parametrize("language", LANGUAGES)
def test_an_audiobook_whose_book_is_in_the_next_folder_is_never_asked_about(start, language, unsure):
    make, held = start
    audio, books = _drive("a-audio"), _drive("b-books")

    def prepare(store, _data_dir):
        _audio_folder(os.path.join(audio, BOOK[language]), BOOK[language], _fit(language))
        _epub(os.path.join(books, f"{BOOK[language]}.epub"), BOOK[language], language)
        _settle(books)
        if unsure:                              # an edition three times as long: *Is this audiobook that book?*
            _settle(_epub(os.path.join(audio, "Books", f"{BOOK[language]}.epub"), BOOK[language], language, repeat=60))
        _show(language, _drive("shows"))
        with store:
            _look(store, language, store.add_source(_drive("shows")), first=True)
            store.add_source(audio)
            store.add_source(books)
        return ls.open_store(language, store.data_dir, store.user_files_dir)
    store, win, shown = make(language, prepare)
    held.let_go("shows")
    held.let_go("a-audio")
    assert wait_until(lambda: store.audiobooks() and "b-books" in held.begun, 20), held.begun
    _asked_again(win)
    assert _cards(win) == [] and shown == [], [e.title for e in shown]
    held.all.set()
    assert win.looks.idle(20)
    _asked_again(win)
    assert shown == [], [e.title for e in shown]
    (r,) = store.audiobooks()
    assert r["audiobook"]["book"] and not r["audiobook"]["ask"]


def test_a_folder_whose_look_fails_or_hangs_holds_no_card(start, monkeypatch):
    """Why: a card held for a look that never ends would never be asked: a real gone file, never said."""
    make, held = start
    src = _drive("shows")

    def prepare(store, data_dir):
        paths = _show("ja", src)
        with store:
            _look(store, "ja", store.add_source(src), first=True)
        for p in paths:                                     # the originals gone too: nothing brings them back
            os.remove(p)
        return _start_afresh("ja", store, data_dir)
    store, win, shown = make("ja", prepare)
    assert wait_until(lambda: held.begun, 15)
    _asked_again(win)
    assert shown == []
    monkeypatch.setattr(win.looks, "_clock", lambda: time.monotonic() + no_subs.STUCK_S + 1)
    win.looks.asked()                                       # 15 minutes with no sign of life: the window's tick
    assert wait_until(lambda: [e.kind for e in _cards(win)] == [service.GONE], 10)
    monkeypatch.setattr(held, "real", lambda *a, **k: 1 / 0)
    held.all.set()                                          # ... and a look that fails outright: the card stays
    assert win.looks.idle(20)
    _asked_again(win)
    assert [e.kind for e in _cards(win)] == [service.GONE]


def test_the_look_after_one_that_failed_is_waited_for_too(start):
    """The first look couldn't run (the store busy): the next one, under way, may still put the copies back."""
    make, held = start
    src = _drive("shows")

    def prepare(store, data_dir):
        _show("ja", src)
        with store:
            _look(store, "ja", store.add_source(src), first=True)
        return _start_afresh("ja", store, data_dir)
    _store, win, shown = make("ja", prepare)
    assert wait_until(lambda: held.begun, 15)
    win._look_ended((False, "the library isn't open"))
    _asked_again(win)
    assert not win.folders_looked() and shown == [], [e.title for e in shown]


def test_a_card_already_here_stays_while_a_later_look_runs(start, monkeypatch):
    make, held = start
    src = _drive("shows")

    def prepare(store, data_dir):
        for p in _show("ja", src):
            with store:
                _look(store, "ja", store.add_source(src), first=True)
            break
        for where, _d, files in os.walk(src):
            for name in files:
                os.remove(os.path.join(where, name))
        return _start_afresh("ja", store, data_dir)
    store, win, _shown = make("ja", prepare)
    held.all.set()
    assert wait_until(lambda: [e.kind for e in _cards(win)] == [service.GONE], 20)
    assert win.looks.idle(20)
    held.all.clear()
    held.begun.clear()
    win.looks.asked(refreshed=True)
    assert wait_until(lambda: held.begun, 10) and win.looks.reading() and not win.folders_looked()
    _asked_again(win)
    assert [e.kind for e in _cards(win)] == [service.GONE], "it went away for the length of a look"


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_card_held_while_a_later_folder_is_read_is_asked_as_it_ends(start, language):
    """Why: nothing else on the page moves at a look's end; a question held for it would wait for an unrelated change."""
    make, held = start
    held.all.set()

    def prepare(store, _data_dir):
        _show(language, _drive("shows"))
        with store:
            _look(store, language, store.add_source(_drive("shows")), first=True)
        return ls.open_store(language, store.data_dir, store.user_files_dir)
    store, win, shown = make(language, prepare)
    assert win.looks.idle(20) and wait_until(win.folders_looked, 10)
    held.all.clear()
    audio, empty = _drive("a-audio"), _drive("b-empty")
    _audio_folder(os.path.join(audio, BOOK[language]), BOOK[language], _fit(language))
    os.makedirs(empty, exist_ok=True)
    assert win.looks.add(audio) and win.looks.add(empty)
    held.let_go("a-audio")
    assert wait_until(lambda: store.audiobooks() and "b-empty" in held.begun, 20)
    _asked_again(win)
    assert shown == [], [e.title for e in shown]
    held.all.set()
    assert wait_until(lambda: [e.kind for e in _cards(win)] == [service.AUDIOBOOK_FIND], 10)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_second_folder_dropped_on_finished_while_the_first_is_read_is_read_after_it(start, language):
    """UX-FLOW 17: it was refused with no word."""
    make, held = start
    show = SHOW[language]
    for n, name in ((1, "one"), (2, "two")):
        _video(os.path.join(_drive(name), f"{show} {n}", f"{show} {n} - 01.mkv"), body=b"\x1a\x45\xdf\xa3 fake %d " % n)

    def prepare(store, _data_dir):
        _show(language, _drive("shows"))
        with store:
            _look(store, language, store.add_source(_drive("shows")), first=True)
        return ls.open_store(language, store.data_dir, store.user_files_dir)
    store, win, _shown = make(language, prepare)
    held.let_go("shows")
    win.finished.import_paths([_drive("one")])
    assert wait_until(lambda: "one" in held.begun, 15)
    win.finished.import_paths([_drive("two")])
    assert len(win.finished.reading) == 2
    assert win.bar_line.full() == strings.FIN_IMPORT_NEXT.format(name="two")
    held.all.set()
    assert wait_until(lambda: len(store.ids("graduated")) == 2 and not win.finished.reading, 20)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_copy_put_back_is_not_said_gone_while_the_page_still_shows_the_view_before(start, monkeypatch, language):
    """The look's end is told at once, its rows only with the reader's next view (later on a big library, or while the
    window is busy): the store is asked."""
    make, held = start
    src = _drive("shows")

    def prepare(store, data_dir):
        _show(language, src)
        with store:
            _look(store, language, store.add_source(src), first=True)
        return _start_afresh(language, store, data_dir)
    store, win, shown = make(language, prepare)
    ny = win.needs_you
    assert wait_until(lambda: held.begun and ny.view is not None and any(
        e.missing for r in ny.view.rows for e in r.episodes), 15)
    monkeypatch.setattr(ny, "view_in", lambda _view: None)              # the next view is a long time coming
    held.all.set()
    assert win.looks.idle(20) and wait_until(win.folders_looked, 10)
    _asked_again(win)
    assert any(e.missing for r in ny.view.rows for e in r.episodes), "(the view before the look)"
    assert _cards(win) == [] and shown == [], [e.title for e in shown]


@pytest.mark.parametrize("language", LANGUAGES)
def test_find_its_book_comes_at_once_after_a_no_even_while_a_look_runs(start, language):
    """Why: it answers a press; held for a look of every folder, the *No* would seem to do nothing."""
    make, held = start
    src = _drive("a-audio")

    def prepare(store, _data_dir):
        _epub(os.path.join(src, "Books", f"{BOOK[language]}.epub"), BOOK[language], language)
        _audio_folder(os.path.join(src, "Audio", BOOK[language]), BOOK[language], _fit(language) * 3)     # unsure
        _show(language, _drive("shows"))
        with store:
            _look(store, language, store.add_source(_drive("shows")), first=True)
            _look(store, language, store.add_source(src), first=True)
        return ls.open_store(language, store.data_dir, store.user_files_dir)
    store, win, _shown = make(language, prepare)
    assert wait_until(lambda: held.begun, 15) and not win.folders_looked()
    ((key, item_id, rec),) = store._audiobook_rows()
    assert rec["audiobook"]["ask"]
    with store:
        assert store.answer_audiobook(item_id, False, key=rec["audiobook"]["ask"]["key"])
    _asked_again(win)
    assert [(e.kind, e.data["item_id"]) for e in _cards(win)] == [(service.AUDIOBOOK_FIND, item_id)]
    assert win.looks.reading()


def test_a_drop_while_files_are_being_copied_says_to_drop_it_again(start, monkeypatch, tmp_path):
    """UX-FLOW 17, the other half: files are copied one import at a time, and a drop meanwhile did nothing at all."""
    make, held = start
    held.all.set()

    def prepare(store, _data_dir):
        _show("ja", _drive("shows"))
        with store:
            _look(store, "ja", store.add_source(_drive("shows")), first=True)
        return ls.open_store("ja", store.data_dir, store.user_files_dir)
    _store, win, _shown = make("ja", prepare)
    one, two = (os.path.dirname(_show("ja", str(tmp_path / n), n=1)[0]) for n in ("one", "two"))
    two_named = os.path.join(os.path.dirname(two), "二つ目")
    os.rename(two, two_named)
    begun, go = threading.Event(), threading.Event()

    def copying(_data_dir, _sources, progress=None, cancel=None, **_kw):
        begun.set()
        go.wait(20)
        return []
    monkeypatch.setattr(ls, "copy_into_finished", copying)
    try:
        assert win.finished.import_paths([one]) is not None and begun.wait(10)
        assert win.finished.import_paths([two_named]) is None
        assert win.bar_line.full() == strings.FIN_IMPORT_BUSY.format(name="二つ目")
        win.finished.import_paths([two_named, one])
        assert win.bar_line.full() == strings.FIN_IMPORT_BUSY.format(name="二つ目 +1")
    finally:
        go.set()
    assert wait_until(lambda: win.finished.import_job is None, 15)
