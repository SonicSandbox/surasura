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
    main, got = threading.main_thread(), {"ready": manga_pages.READY, "read": [], "langs": [], "asked": [], "said": [], "answer": {
        "done": True, "pages": 180, "pages_failed": 0}, "release": threading.Event()}
    seed, win, writer, ny = world()

    def ready(lang, settings):
        got["asked"].append(threading.current_thread() is not main)
        return got["ready"]

    def read(registry, lang, volume, settings, title, yes, cancel, said=None):
        got["say"], got["cancel"] = said, cancel
        got["read"].append((threading.current_thread() is not main, volume, yes))
        got["langs"].append(lang)
        got["release"].wait(10)
        return got["answer"]
    ny.pages_pressed, ny.read_pages = ready, read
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
    assert got["asked"] == [True] and got["read"] == [(True, volume, None)]
    got["release"].set()
    came = wait_until(lambda: looked, 5)
    win.looks = was                                 # (its own closing is not this test's)
    assert came
    assert looked == [((7, ny.language), {"full": False})]
    assert got["said"] == [strings.NEEDS_PAGES_DONE.format(title=entry.lines[0].label)]


def test_a_volume_two_folders_list_has_its_press_and_the_folder_that_can_read_it_is_looked_at(page, monkeypatch):
    """Why: *Add the folder above it* done, the old line won: still no press."""
    got, win, ny = page
    monkeypatch.setattr(sources, "SETTLE_S", -1)
    got["release"].set()
    looked = []
    ny.manga_in([{"path": ONE, "pages": 180, "outside": True, "root": 3},
                 {"path": ONE, "pages": 180, "outside": False, "root": 7}])
    assert wait_until(lambda: len(entry_of(ny, service.MANGA_RAW).lines) == 1, 5)
    with monkeypatch.context() as here:             # (its own closing is not this test's)
        here.setattr(win, "looks", type("Looks", (), {"look_at": lambda self, *a, **k: looked.append(a)})())
        _button(ny).click()
        assert wait_until(lambda: looked, 5)
    assert looked == [(7, ny.language)]


@pytest.mark.parametrize("met, said", [(manga_pages.BUSY, strings.NEEDS_PAGES_BUSY),
                                       (manga_pages.BY_HAND, strings.NEEDS_PAGES_BY_HAND)])
def test_a_press_that_can_start_nothing_says_why_and_asks_nothing(page, monkeypatch, met, said):
    from app.qt import confirm
    got, _win, ny = page
    got["ready"] = met
    monkeypatch.setattr(confirm, "ask", lambda *a, **k: pytest.fail("asked"))
    _button(ny).click()
    assert wait_until(lambda: got["said"], 5)
    assert got["said"] == [said] and not got["read"]


def test_the_press_keeps_its_library_when_another_is_shown_before_the_yes(page, monkeypatch):
    """Why: a Japanese volume was read as Chinese."""
    from app.qt import confirm
    got, win, ny = page
    got["ready"] = manga_pages.NO_READER
    got["release"].set()
    asks, was = [], ny.language
    other = "zh" if was == "ja" else "ja"
    monkeypatch.setattr(confirm, "ask", lambda *a, on_answer=None, **k: asks.append(on_answer))
    _button(ny).click()
    assert wait_until(lambda: asks, 5)
    monkeypatch.setattr(win, "language", other)
    ny._switched()
    assert ny.language == other and ny.manga == (), "the library left keeps no volume here"
    asks[0](True)
    assert wait_until(lambda: got["read"], 5)
    assert got["langs"] == [was]


def test_a_card_of_the_library_left_still_on_screen_reads_nothing(page, monkeypatch):
    """Why: until the next gather its button is there, and the press would read its volume as the library shown now."""
    got, win, ny = page
    got["release"].set()
    entry = entry_of(ny, service.MANGA_RAW)
    monkeypatch.setattr(win, "language", "zh" if ny.language == "ja" else "ja")
    ny._switched()
    ny._do_read_pages(entry, entry.lines[0])
    assert not wait_until(lambda: got["asked"] or got["read"], 0.5)


@pytest.mark.parametrize("yes", [True, False])
def test_the_reading_models_missing_are_asked_about_before_anything_is_downloaded(page, monkeypatch, yes):
    from app.qt import confirm
    got, _win, ny = page
    got["ready"] = manga_pages.NO_MODELS
    got["release"].set()
    asks = []
    monkeypatch.setattr(confirm, "ask", lambda win, head, body, *a, on_answer=None, **k: asks.append((body, on_answer)))
    _button(ny).click()
    assert wait_until(lambda: asks, 5)
    assert "1 GB" in asks[0][0] and not got["read"]
    asks[0][1](yes)
    if yes:
        assert wait_until(lambda: got["read"], 5)
    assert [r[2] for r in got["read"]] == ([manga_pages.NO_MODELS] if yes else [])


@pytest.mark.parametrize("yes", [True, False])
def test_the_page_reader_missing_is_asked_about_before_anything_is_downloaded(page, monkeypatch, yes):
    from app.qt import confirm
    got, _win, ny = page
    got["ready"] = manga_pages.NO_READER
    got["release"].set()
    asks = []
    monkeypatch.setattr(confirm, "ask", lambda win, head, body, *a, on_answer=None, **k: asks.append((body, on_answer)))
    _button(ny).click()
    assert wait_until(lambda: asks, 5)
    assert "3 GB" in asks[0][0] and "7 GB with an NVIDIA card" in asks[0][0] and not got["read"]
    assert all(named in asks[0][0] for named in ("models", "1 GB more", "dictionaries", "subtitles drawn"))
    asks[0][1](yes)
    if yes:
        assert wait_until(lambda: got["read"], 5)
    assert [r[2] for r in got["read"]] == ([manga_pages.NO_READER] if yes else [])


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

    def read(lang, volume, settings, stop=None, on_progress=None, on_install=None, yes=None, on_copy=None):
        assert yes == manga_pages.NO_READER
        on_install(None)
        on_install(30)
        on_copy(20)
        on_progress(40)
        registry.cancel(None)
        assert stop()
        return {"stopped": True}
    monkeypatch.setattr(manga_pages, "read", read)
    rows = []
    got = qneeds._default_read_pages(registry, "ja", ONE, {}, "星の歌", manga_pages.NO_READER, stop,
                                     lambda *a: rows.append(a))
    assert rows == [("Reading its pages", None), ("Installing Anki Miner's page reader", None),
                    ("Installing Anki Miner's page reader", 30), ("Copying it to this computer first", 20),
                    ("Reading its pages", 40)], "its row says each step too"
    assert got == {"stopped": True} and said[0] == ("read-pages", "Reading its pages · 星の歌", "cancel")
    assert (strings.NEEDS_PAGES_JOB_INSTALL,) in said and (strings.NEEDS_PAGES_JOB_INSTALL, 30, 100) in said
    assert ("Copying 星の歌 to this computer first", 20, 100) in said
    assert ("Reading its pages · 星の歌", 40, 100) in said and said[-1]["cancelled"] is True


def _line(ny, n=0):
    """(what the row of the n-th volume says, its shown buttons' names)"""
    entry = entry_of(ny, service.MANGA_RAW)
    key, card = entry.lines[n].key, ny.cards.card(entry.key)
    return card.lines[key][0].text(), [b.text() for b in ny.cards.buttons(entry.key)
                                       if b.property("line") == key and not b.isHidden()]


def _named(ny, name):
    return next(i for i, ln in enumerate(entry_of(ny, service.MANGA_RAW).lines) if ln.label == name)


def test_a_volume_being_read_says_so_on_its_own_row_with_a_stop_beside_it(page):
    """Why: the row went on saying *No text yet* beside a turning arc, and only a circle in the bar could stop it."""
    got, _win, ny = page
    n, other = _named(ny, "星の歌 第01巻"), _named(ny, "二巻")
    wide = ny.cards.card(entry_of(ny, service.MANGA_RAW).key).height()
    _button(ny, n).click()
    assert wait_until(lambda: got["read"], 5)
    assert _line(ny, n) == ("星の歌 第01巻: Reading its pages", ["Stop", "Read its pages"])
    for what, pct, words in ((strings.NEEDS_PAGES_ROW_INSTALL, None, "Installing Anki Miner's page reader"),
                             (strings.NEEDS_PAGES_ROW_INSTALL, 30, "Installing Anki Miner's page reader · 30%"),
                             (strings.NEEDS_PAGES_ROW_COPY, 20, "Copying it to this computer first · 20%"),
                             (strings.NEEDS_PAGES_ROW_READ, 0, "Reading its pages · 0%"),
                             (strings.NEEDS_PAGES_ROW_READ, 40, "Reading its pages · 40%")):
        got["say"](what, pct)
        assert wait_until(lambda: _line(ny, n)[0] == f"星の歌 第01巻: {words}", 5), _line(ny, n)
    assert _line(ny, other) == ("二巻: No text yet", ["Read its pages", "✕"])
    assert ny.cards.card(entry_of(ny, service.MANGA_RAW).key).height() == wide, "nothing moves"
    stop = next(b for b in ny.cards.buttons(entry_of(ny, service.MANGA_RAW).key)
                if b.property("action") == "stop_pages" and not b.isHidden())
    assert stop.toolTip()
    stop.click()
    assert got["cancel"].is_set() and _line(ny, n)[0] == "星の歌 第01巻: Stopping…", "in the press's own frame"
    got["say"](strings.NEEDS_PAGES_ROW_READ, 41)                # (one more look before Anki Miner has ended)
    stop.click()
    got["answer"] = {"stopped": True}
    got["release"].set()
    assert wait_until(lambda: got["said"], 5)
    assert wait_until(lambda: _line(ny, n) == ("星の歌 第01巻: No text yet", ["Read its pages", "✕"]), 5), _line(ny, n)
    assert got["said"] == ["Stopped reading 星の歌 第01巻's pages"]


def test_a_card_made_again_while_its_volume_is_read_still_says_so(page):
    """Why: a volume more or less is another card, and the learner comes back to it from the other library."""
    got, _win, ny = page
    _button(ny, _named(ny, "二巻")).click()
    assert wait_until(lambda: got["read"], 5)
    got["say"](strings.NEEDS_PAGES_ROW_READ, 12)
    ny.manga_in([{"path": TWO, "pages": 20, "outside": False, "root": 7}])
    assert wait_until(lambda: len(entry_of(ny, service.MANGA_RAW).lines) == 1, 5)
    assert wait_until(lambda: _line(ny) == ("二巻: Reading its pages · 12%", ["Stop", "Read its pages"]), 5), _line(ny)
    got["release"].set()
    assert wait_until(lambda: _line(ny) == ("二巻: No text yet", ["Read its pages", "✕"]), 5), _line(ny)


@pytest.mark.parametrize("answer", ({"done": True, "pages": 180, "pages_failed": 0},
                                    {"done": True, "pages": 180, "pages_failed": 2}, {"has_text": True}))
def test_a_volume_just_read_says_it_comes_in_never_that_it_has_no_text(page, tmp_path, answer):
    """Why: the row went back to *No text yet* as the read ended, as if it had failed."""
    got, _win, ny = page
    volume = tmp_path / "星の歌 第02巻"
    volume.mkdir()
    ny.manga_in([{"path": str(volume), "pages": 180, "outside": False, "root": 7},
                 {"path": TWO, "pages": 20, "outside": False, "root": 7}])
    assert wait_until(lambda: any(ln.label == volume.name for ln in entry_of(ny, service.MANGA_RAW).lines), 5)
    n, held, gather = _named(ny, volume.name), [], ny.refresh
    _button(ny, n).click()
    assert wait_until(lambda: got["read"], 5)
    ny.refresh = lambda *a, **k: held.append(True)              # (the gather after it, held back: what is said meanwhile)
    (tmp_path / (volume.name + ".mokuro")).write_text("{}", encoding="utf-8")
    manga_pages._write(ny.language, str(volume), status=manga_pages.DONE)
    got["answer"] = answer
    got["release"].set()
    assert wait_until(lambda: got["said"], 5)
    assert held and _line(ny, n)[0] == f"{volume.name}: Read. It comes in in a moment"
    assert "Stop" not in _line(ny, n)[1], "nothing runs any more"
    reads = len(got["read"])
    _button(ny, n).click()
    assert len(got["read"]) == reads, "never read twice"
    ny.refresh = gather
    ny.refresh()
    assert wait_until(lambda: [ln.label for ln in entry_of(ny, service.MANGA_RAW).lines] == ["二巻"], 5)
    assert wait_until(lambda: not ny.reading, 5), "nothing kept of it"


def test_a_volume_read_whose_text_went_again_is_offered_as_before(page):
    """Why: a row that says *it comes in* with no text beside the volume would wait for ever, its press dead."""
    got, _win, ny = page
    n = _named(ny, "二巻")
    _button(ny, n).click()
    assert wait_until(lambda: got["read"], 5)
    got["release"].set()                                        # (done, and no `.mokuro` there)
    assert wait_until(lambda: got["said"], 5)
    assert wait_until(lambda: _line(ny, n) == ("二巻: No text yet", ["Read its pages", "✕"]), 5), _line(ny, n)
    _button(ny, n).click()
    assert wait_until(lambda: len(got["read"]) == 2, 5)


def test_a_read_that_breaks_leaves_no_row_saying_it_runs(page):
    got, _win, ny = page

    def broken(*_a, **_k):
        raise RuntimeError("no")
    ny.read_pages = broken
    n = _named(ny, "二巻")
    _button(ny, n).click()
    assert wait_until(lambda: got["said"], 5)
    assert _line(ny, n) == ("二巻: No text yet", ["Read its pages", "✕"])


def test_the_rows_stop_stops_the_job_the_bar_lists(page):
    """Why: the bar's circle must say *Stopping…* too, as with its own *Stop*."""
    got, win, ny = page
    registry = win.services.registry
    ny.read_pages = lambda *a: qneeds._default_read_pages(*a)
    asked = threading.Event()

    def read(lang, volume, settings, stop=None, **_kw):
        asked.set()
        got["release"].wait(10)
        return {"stopped": True} if stop() else {"done": True}
    with pytest.MonkeyPatch.context() as here:
        here.setattr(manga_pages, "read", read)
        _button(ny).click()
        assert wait_until(asked.is_set, 5)
        entry = entry_of(ny, service.MANGA_RAW)
        ny.act("stop_pages", entry, entry.lines[0])
        assert [j.state for j in registry.snapshot() if j.kind == "read-pages"] == ["cancelling"]
        got["release"].set()
        assert wait_until(lambda: got["said"], 5)
    assert [(j.state, j.cancelled) for j in registry.snapshot() if j.kind == "read-pages"] == [("done", True)]


def test_one_volume_is_spoken_of_as_one(page):
    _got, _win, ny = page
    several = entry_of(ny, service.MANGA_RAW).say
    assert several.startswith("Anki Miner can read their pages on this computer, one volume at a time.")
    ny.manga_in([{"path": TWO, "pages": 20, "outside": False, "root": 7}])
    assert wait_until(lambda: len(entry_of(ny, service.MANGA_RAW).lines) == 1, 5)
    entry = entry_of(ny, service.MANGA_RAW)
    assert (entry.title, entry.say) == ("A manga volume has no text yet", "Anki Miner can read its pages on this computer. "
                                        "It then comes in as a book does, in parts of about 20 pages.")


def test_the_shell_hands_the_looks_volumes_to_the_page(page):
    _got, win, ny = page
    given = []
    ny.manga_in = lambda volumes, language=None: given.append(volumes)
    win._sources_looked({"language": win.language, "sources": [
        {"id": 3, "path": "D:/m", "on": True, "reachable": True, "raw": [{"path": ONE, "pages": 12, "outside": False}]},
        {"id": 4, "path": "D:/n", "on": False, "reachable": True, "raw": [{"path": TWO, "pages": 12, "outside": False}]}]})
    assert given == [[{"path": ONE, "pages": 12, "outside": False, "root": 3}]]


def _shown(ny):
    return next(e for e in ny.shown_entries() if e.kind == service.MANGA_RAW)


def _drop(ny, n=0):
    entry = _shown(ny)
    return next(b for b in ny.cards.buttons(entry.key) if b.property("action") == "not_manga"
                and b.property("line") == entry.lines[n].key)


def test_a_rows_cross_takes_that_folder_off_for_good_and_undo_brings_it_back(page, monkeypatch):
    """Why: a folder of a game's pictures was asked about as a manga, and only the whole card could be hidden."""
    got, win, ny = page
    got["release"].set()
    entry = _shown(ny)
    gone, stays = entry.lines
    assert _drop(ny).text() == "✕" and _drop(ny).toolTip()
    toasts = []
    monkeypatch.setattr(win.toasts, "show", lambda text, undo=None, **k: toasts.append((text, undo)))
    _drop(ny).click()
    entry = _shown(ny)          # at the press itself: nothing waited for
    assert [ln.key for ln in entry.lines] == [stays.key] and entry.title == "A manga volume has no text yet"
    assert wait_until(lambda: gone.key in service.read_hidden(ny.language), 5)
    assert wait_until(lambda: gone.key not in ny._hidden_now, 5), "the next gather leaves it out by itself"
    assert [ln.key for ln in _shown(ny).lines] == [stays.key]
    toasts[0][1]()
    assert wait_until(lambda: len(_shown(ny).lines) == 2, 5)
    assert gone.label in toasts[0][0] and gone.key not in service.read_hidden(ny.language)


def test_a_cross_pressed_while_its_press_still_looks_starts_no_reading(page):
    """Why: *Read its pages*, then ✕ before the look had answered: the folder said to be no manga was read all the same."""
    got, _win, ny = page
    looks, ready = threading.Event(), ny.pages_pressed
    ny.pages_pressed = lambda *a: looks.wait(5) and ready(*a)
    _button(ny).click()
    _drop(ny).click()
    looks.set()
    wait_until(lambda: got["read"], 0.3)
    assert not got["read"] and not ny.reading
    got["release"].set()


def test_the_last_rows_cross_takes_the_card_with_it(page):
    got, _win, ny = page
    got["release"].set()
    for _n in range(2):
        _drop(ny).click()
    assert not any(e.kind == service.MANGA_RAW for e in ny.shown_entries())


def test_a_volume_being_read_has_no_cross(page):
    got, _win, ny = page
    _button(ny).click()
    assert wait_until(lambda: got["read"], 5)
    assert _drop(ny).isHidden() and not _drop(ny, 1).isHidden()
    got["release"].set()
    assert wait_until(lambda: not ny.reading or list(ny.reading.values())[0]["read"] is not None, 5)
