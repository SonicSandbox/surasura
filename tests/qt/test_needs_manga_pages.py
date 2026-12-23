"""06-manga-read-the-pages.md in the window: *Needs you*'s card for manga volumes with no text yet, each with its own
*Read its pages*. The press asks Anki Miner on a worker whether its page reader is there, asks once in the window
before 3 GB (7 GB) are downloaded, then reads that one volume on a worker as one job with a percent and a Cancel.

What a wrong answer would cost: gigabytes downloaded with no yes; the window frozen while a volume is read; a second
press starting a second run; a volume read whose text comes in only at the next Refresh. The worker steps are stood in for."""
import os
import threading

import pytest

pytest.importorskip("PyQt6")
from app import manga_pages, sources
from app.qt import needs as qneeds
from app.qt import strings
from app.services import needs as service
from tests.qt.conftest import wait_until
from tests.qt.test_needs_you import button, entry_of, world  # noqa: F401  (world: the fixture)

ONE, TWO = os.path.join("D:", "m", "星の歌 第01巻"), os.path.join("D:", "m", "二巻.cbz")


@pytest.fixture
def page(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(manga_pages, "offer", lambda *_a, **_k: manga_pages.READY)
    main, got = threading.main_thread(), {"ready": True, "read": [], "asked": [], "said": [], "answer": {
        "done": True, "pages": 180, "pages_failed": 0}, "release": threading.Event()}
    seed, win, writer, ny = world()

    def ready(lang, settings):
        got["asked"].append(threading.current_thread() is not main)
        return got["ready"]

    def read(registry, lang, volume, settings, title, install, cancel):
        got["read"].append((threading.current_thread() is not main, volume, install))
        got["release"].wait(10)
        return got["answer"]
    ny.pages_ready, ny.read_pages = ready, read
    monkeypatch.setattr(ny, "_say", got["said"].append)
    ny.manga_in([{"path": ONE, "pages": 180, "outside": False, "root": 7},
                 {"path": TWO, "pages": 20, "outside": False, "root": 7}])
    assert wait_until(lambda: any(e.kind == service.MANGA_RAW for e in ny.shown_entries()), 5)
    yield got, win, ny
    got["release"].set()
    wait_until(lambda: not ny._running, 5)


def _button(ny, n=0):
    entry = entry_of(ny, service.MANGA_RAW)
    return next(b for b in ny.cards.buttons(entry.key) if b.property("action") == "read_pages"
                and b.property("line") == entry.lines[n].key)


def test_each_volume_has_its_line_and_its_press_with_a_tip(page):
    _got, _win, ny = page
    entry = entry_of(ny, service.MANGA_RAW)
    assert entry.title == "2 manga volumes have no text yet"
    assert {ln.text for ln in entry.lines} == {"星の歌 第01巻: No text yet", "二巻: No text yet"}
    assert _button(ny).text() == "Read its pages" and _button(ny).toolTip()


def test_a_press_reads_that_volume_off_the_windows_thread_once_and_its_folder_is_looked_at_after(page, monkeypatch):
    got, win, ny = page
    monkeypatch.setattr(sources, "SETTLE_S", -1)
    looked = []

    class Looks:
        def look_at(self, *args, **kw):
            looked.append((args, kw))
    was, win.looks = win.looks, Looks()
    entry = entry_of(ny, service.MANGA_RAW)
    volume = entry.data["paths"][entry.lines[0].key]
    _button(ny).click()
    assert wait_until(lambda: got["read"], 5)
    _button(ny).click()
    assert got["asked"] == [True] and got["read"] == [(True, volume, False)]
    got["release"].set()
    came = wait_until(lambda: looked, 5)
    win.looks = was                                 # (its own closing is not this test's)
    assert came
    assert looked == [((7, ny.language), {"full": False})]
    assert got["said"] == [strings.NEEDS_PAGES_DONE.format(title=entry.lines[0].label)]


@pytest.mark.parametrize("yes", [True, False])
def test_the_page_reader_missing_is_asked_about_before_anything_is_downloaded(page, monkeypatch, yes):
    from app.qt import confirm
    got, _win, ny = page
    got["ready"] = False
    got["release"].set()
    asks = []
    monkeypatch.setattr(confirm, "ask", lambda win, head, body, *a, on_answer=None, **k: asks.append((body, on_answer)))
    _button(ny).click()
    assert wait_until(lambda: asks, 5)
    assert "3 GB" in asks[0][0] and "7 GB with an NVIDIA card" in asks[0][0] and not got["read"]
    asks[0][1](yes)
    if yes:
        assert wait_until(lambda: got["read"], 5)
    assert [r[2] for r in got["read"]] == ([True] if yes else [])


@pytest.mark.parametrize("answer, words", [
    ({"failed": "mokuro failed"}, "星の歌 第01巻's pages couldn't be read: mokuro failed"),
    ({"busy": True}, strings.NEEDS_PAGES_BUSY),
    ({"stopped": True}, "Stopped reading 星の歌 第01巻's pages"),
    ({"done": True, "pages": 9, "pages_failed": 3}, "Read 星の歌 第01巻's pages, but 3 pages couldn't be read: it comes in "
                                                    "in a moment")])
def test_how_it_ended_is_said_and_the_press_is_there_again(page, answer, words):
    got, _win, ny = page
    got["answer"] = answer
    got["release"].set()
    n = next(i for i, ln in enumerate(entry_of(ny, service.MANGA_RAW).lines) if ln.label == "星の歌 第01巻")
    _button(ny, n).click()
    assert wait_until(lambda: got["said"], 5)
    assert got["said"] == [words] and _button(ny, n).isEnabled()


def test_the_job_says_reading_its_pages_its_percent_and_its_cancel_stops_it(monkeypatch):
    said = []

    class Job:
        def progress(self, *a):
            said.append(a)

        def finish(self, **kw):
            said.append(kw)

    class Registry:
        def record(self, kind, label, cancel=None, on_quit=None):
            said.append((kind, label, on_quit))
            self.cancel = cancel
            return Job()
    registry, stop = Registry(), threading.Event()

    def read(lang, volume, settings, stop=None, on_progress=None):
        on_progress(40)
        registry.cancel(None)
        assert stop()
        return {"stopped": True}
    monkeypatch.setattr(manga_pages, "read", read)
    got = qneeds._default_read_pages(registry, "ja", ONE, {}, "星の歌", False, stop)
    assert got == {"stopped": True} and said[0] == ("read-pages", "Reading its pages · 星の歌", "cancel")
    assert ("Reading its pages · 星の歌", 40, 100) in said and said[-1]["cancelled"] is True


def test_the_shell_hands_the_looks_volumes_to_the_page(page):
    _got, win, ny = page
    given = []
    ny.manga_in = lambda volumes, language=None: given.append(volumes)
    win._sources_looked({"language": win.language, "sources": [
        {"id": 3, "path": "D:/m", "on": True, "reachable": True, "raw": [{"path": ONE, "pages": 12, "outside": False}]},
        {"id": 4, "path": "D:/n", "on": False, "reachable": True, "raw": [{"path": TWO, "pages": 12, "outside": False}]}]})
    assert given == [[{"path": ONE, "pages": 12, "outside": False, "root": 3}]]
