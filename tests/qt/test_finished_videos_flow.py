"""FINISHED-VIDEOS, the learner's whole flow in the real window (lane rule: a flow walked as a learner walks it): Finished
› *Add what you finished before…* › *A folder…* (the dialog stubbed) → the folder's look on the real looks' worker →
the toast *Added 3 to Finished · 2 wait for subtitles* with *Undo* → Finished's rows show the waiting episodes → a
stand-in hato writes one subtitle beside its video and the folder's next look fills that episode in place → Undo →
everything it took in gone, its copies in the trash, the folder no longer read, the videos untouched. Then *Stop
adding* during the look, a language switch mid-look (E9) and a store that can't be written (E13).

Why: every piece (the store's placement, the look, the bar's line, Undo) passes on its own; a learner's press goes
through all of them at once, and only the whole flow shows a toast without its Undo or rows that never say they wait.
Real store and window (`real`), real subtitles from tests/Test Resources/, tiny fake .mkv bytes, made-up show names.
"""
import os
import threading
import time

import pytest

from app import library_store as ls, no_subs
from app.qt import bridge, strings
from tests.qt.conftest import wait_until
from tests.qt.test_drag import real  # noqa: F401 (the fixture, by name)
from tests.qt.test_finished import fin, finished_rows  # noqa: F401 (the fixture, by name)
from tests.test_library_store_support import names
from tests.test_sources_scan import _drive, _text, _video, _write


def _finished_folder(language="ja", n=3, subtitled=(1,)):
    """A folder of what he finished: `n` episodes as (fake) videos, a real subtitle beside the ones in `subtitled`."""
    show = names(language)[90]
    src = _drive("finished-shows")
    folder = os.path.join(src, show)
    videos = []
    for e in range(1, n + 1):
        videos.append(_video(os.path.join(folder, f"{show} - {e:02d}.mkv"), body=b"\x1a\x45\xdf\xa3 fake %d " % e))
        if e in subtitled:
            _write(os.path.join(folder, f"{show} - {e:02d}.{language}.srt"), _text(language, e))
    return src, show, videos


def _looks(win, monkeypatch, hato=None):
    """The window's real looks, their tracks' fill a no-op and hato stood in for (`hato(store)` -> its answer)."""
    from app.services import source_looks
    monkeypatch.setattr(source_looks.tracks, "fill", lambda *a, **k: {})
    monkeypatch.setattr(source_looks.no_subs, "find", lambda store, *a, **k: hato(store) if hato else {})
    if win.looks is None:
        win._open_looks(win.services.writer)
    assert win.looks is not None
    return win.looks


def _pick_folder(win, monkeypatch, folder):
    """Finished's button, then *A folder…* in its menu, the dialog answering `folder`."""
    from app.qt import finished
    monkeypatch.setattr(finished.QFileDialog, "getExistingDirectory", lambda *a, **k: folder)
    win.show_tab("finished")
    win.page_widgets["finished"].importer.click()
    menu = win.finished.last_menu
    assert menu is not None
    act = [a for a in menu.actions() if a.text() == strings.FIN_IMPORT_FOLDER[0]]
    assert act, [a.text() for a in menu.actions()]
    act[0].trigger()
    menu.close()


def _fin_episodes(win):
    return [e for _i, row in finished_rows(win) for e in row.episodes]


def test_real_window_a_finished_folder_of_videos_waits_fills_and_undoes_whole(real, monkeypatch):
    store, win, writer = real()
    src, show, videos = _finished_folder()
    filled = []

    asked = []

    def hato(s):                                            # writes ep 2's subtitle beside its video, once
        asked.append(1)
        if filled or not no_subs.waiting(s):                # as hato: only for videos already waiting (a fill asks
            return {}                                       # ... it after every look, the folder's or not)
        _write(os.path.splitext(videos[1])[0] + ".ja.srt", _text("ja", 2))
        filled.append(1)
        root = next(r for r in s.sources(counts=False) if r["placement"] == ls.FINISHED_PLACEMENT)
        return {"asked": 1, "found": 1, "roots": {root["id"]: root["path"]}}
    looks = _looks(win, monkeypatch, hato)
    looks._ask_tracks()                                     # an ask before the folder is picked (GitHub: an earlier
    assert wait_until(lambda: asked and looks.idle(1), 10)  # ... look's fill came that late; tests/FLAKES.md)
    before = set(store.ids("graduated"))
    _pick_folder(win, monkeypatch, src)
    toast = strings.FIN_IMPORTED_WAITING.format(n="3", w="2")
    assert wait_until(lambda: win.toasts.shown and win.toasts.card.base == toast, 20), win.bar_line.full()
    assert win.page_widgets["finished"].importer.text() == strings.FIN_IMPORT     # its look answered
    mine = sorted(set(store.ids("graduated")) - before)
    assert len(mine) == 3 and all(store.item(i)["graduated_at"] is None for i in mine)
    assert wait_until(lambda: filled and looks.idle(1), 20)                       # hato, then the folder's look
    assert wait_until(lambda: sorted(store.item(i)["availability"] for i in mine) ==
                      ["available", "available", "waiting"], 20)
    assert sorted(set(store.ids("graduated")) - before) == mine                   # filled in place, still Finished
    assert wait_until(lambda: sum(1 for e in _fin_episodes(win) if e.waiting) == 1, 10)
    from app.services.view_rows import STRINGS as ROW_WORDS                     # E10: the row says it, Current's words
    assert wait_until(lambda: [r.line.endswith(" · " + ROW_WORDS["no_subs"]) for _i, r in finished_rows(win)]
                      == [True], 10), [r.line for _i, r in finished_rows(win)]     # (SUBS-ASK: once nothing looks)
    copies = [os.path.join(store.data_dir, *store.item(i)["rel_path"].split("/")) for i in mine
              if store.item(i)["availability"] == "available"]
    assert len(copies) == 2 and all(os.path.isfile(p) for p in copies)
    win.toasts.card.buttons[0].click()                                            # Undo
    assert wait_until(lambda: set(store.ids("graduated")) == before, 15)
    assert wait_until(lambda: store.sources(all=True, counts=False) == [], 5)
    assert not any(os.path.exists(p) for p in copies)                             # to the trash (30 days)
    assert all(os.path.isfile(v) for v in videos)                                 # his videos never touched
    assert wait_until(lambda: not any(e.waiting for e in _fin_episodes(win)), 10)


def test_real_window_stop_adding_during_the_look_takes_the_read_back_whole(real, monkeypatch):
    store, win, writer = real()
    src, _show, videos = _finished_folder(subtitled=(1, 2))
    _looks(win, monkeypatch)
    from app.services import source_looks
    scan, started = source_looks.sources.scan, threading.Event()

    def slow_scan(*a, **kw):                                # the look waits for *Stop adding*, then reads
        started.set()
        deadline = time.monotonic() + 10
        while not kw["stop"]() and time.monotonic() < deadline:
            time.sleep(0.01)
        return scan(*a, **kw)
    monkeypatch.setattr(source_looks.sources, "scan", slow_scan)
    before = set(store.ids("graduated"))
    _pick_folder(win, monkeypatch, src)
    assert started.wait(10)
    importer = win.page_widgets["finished"].importer
    assert wait_until(lambda: importer.text() == strings.FIN_IMPORT_STOP, 5)
    importer.click()                                                              # *Stop adding*
    assert wait_until(lambda: win.bar_line.full() == strings.FIN_IMPORT_STOPPED, 15)
    assert wait_until(lambda: store.sources(all=True, counts=False) == [] and
                      set(store.ids("graduated")) == before, 10)
    assert importer.text() == strings.FIN_IMPORT and not win.toasts.shown
    assert all(os.path.isfile(v) for v in videos)


def test_E9_a_finished_folders_answer_from_the_library_left_says_nothing_here(fin):
    """A language switch mid-look: the answer of the library left (its own store keeps the folder, its next start
    reads the rest) paints nothing over the library open now — no line, no toast whose Undo would reach the wrong
    store."""
    _seed, win, _writer, _e = fin()
    other = "zh" if win.finished.language == "ja" else "ja"
    win.finished.reading["X:\\shows"] = None
    said = []
    win.finished._say = said.append
    answer = {"path": "X:\\shows", "language": other, "refused": None, "change": object(), "waiting": 1,
              "result": {"added": 2, "found": 2, "reachable": True}}
    win.finished._finished_read("shows", answer, bridge.Relay(win))
    assert said == [] and not win.toasts.shown and win.finished.reading == {}


def test_E13_a_store_that_cannot_be_written_reads_no_folder_into_finished(fin, tmp_path):
    """The store read-only (another Surasura writing, a full disk): refused before `add_source` with the store's
    reason, as the copy job is — no look asked, nothing written."""
    _seed, win, writer, _e = fin(writable=False)
    asked = []

    class Looks:
        def add(self, path, then=None, **kw):
            asked.append(path)
            return True

        def __getattr__(self, name):                     # (the window's other asks of its looks: nothing)
            return lambda *a, **k: None
    win.looks = Looks()
    folder = tmp_path / names("ja")[91]
    folder.mkdir()
    (folder / "ep01.mkv").write_bytes(b"\x1a\x45\xdf\xa3 fake")
    assert win.finished.import_paths([str(folder)]) is None
    assert asked == [] and writer.calls == []


def test_a_drop_of_a_folder_of_videos_alone_is_accepted(tmp_path):
    """F6: a drop whose folders are all read where they are (none copied) is a drop taken: `files_dropped` says so,
    so the drag shows it accepted."""
    from app.qt import finished
    asked = []
    from types import SimpleNamespace
    actions = SimpleNamespace(_files=lambda event: [str(tmp_path)], reading={}, import_job=None,
                              import_paths=lambda paths: asked.append(paths) or None)
    drop = finished.FinishedActions.files_dropped
    assert drop(actions, None) is False                  # (nothing read, nothing copied: not taken)
    actions.import_paths = lambda paths: asked.append(paths) or actions.reading.update({paths[0]: object()})
    assert drop(actions, None) is True
    assert len(asked) == 2


def test_real_window_finished_copies_from_before_find_their_videos_and_undo_takes_them_off(real, monkeypatch):
    """FINISHED-COPIES (Sonic 12-17): a season copied into Finished before FINISHED-VIDEOS (no video known), then its
    videos' folder through Finished › *A folder…*: no new row, the toast *▶ 3 finished episodes found their videos*
    with *Undo*, each copy's lines now with its video (Connect's and ▶'s record); Undo takes the videos off again,
    the copies stay in Finished with their text, the folder no longer read, his videos untouched."""
    from app.connect.library import pairing_of
    store, win, writer = real()
    show = names("ja")[91]
    old = os.path.join(_drive("old-subs"), show)
    for e in (1, 2, 3):
        _write(os.path.join(old, f"{show}.S01E{e:02d}.ja.srt"), _text("ja", e))
    rels = ls.copy_into_finished(store.data_dir, [old], language="ja")
    store.import_finished([os.path.join(store.data_dir, *r.split("/")) for r in rels])
    copies = sorted(store.ids("graduated"))
    assert len(copies) == 3 and all(pairing_of(store, i) is None for i in copies)
    src = _drive("finished-videos")
    videos = [_video(os.path.join(src, show, f"[Grp] {show} - {e:02d} (1080p).mkv"),
                     body=b"\x1a\x45\xdf\xa3 fake %d " % e) for e in (1, 2, 3)]
    _looks(win, monkeypatch)
    _pick_folder(win, monkeypatch, src)
    toast = strings.FIN_IMPORT_PAIRED.format(n="3")
    assert wait_until(lambda: win.toasts.shown and win.toasts.card.base == toast, 20), win.bar_line.full()
    assert sorted(store.ids("graduated")) == copies                               # never a second row
    assert sorted((pairing_of(store, i) or {}).get("video_path") for i in copies) == sorted(
        os.path.abspath(v) for v in videos)
    win.toasts.card.buttons[0].click()                                            # Undo
    assert wait_until(lambda: all(pairing_of(store, i) is None for i in copies), 15)
    assert wait_until(lambda: store.sources(all=True, counts=False) == [], 5)
    assert sorted(store.ids("graduated")) == copies
    assert all(os.path.isfile(os.path.join(store.data_dir, *store.item(i)["rel_path"].split("/"))) for i in copies)
    assert all(os.path.isfile(v) for v in videos)
