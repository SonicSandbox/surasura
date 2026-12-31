"""STATS-WAITS: Stats never shows a figure made without the window's own counts.

What a wrong answer would cost a learner: Surasura closed on Stats and opened again says 55 new words an episode where
11 is right, *Lines you follow* "–" and the titles in the wrong order, and it stays so. The counts here are held back by
the test, never by luck."""
import json
import os
import threading
from types import SimpleNamespace

import pytest

pytest.importorskip("PyQt6")

from app import path_utils, run_args
from app.qt import shell, strings
from app.services import moves, stats
from tests.qt.conftest import wait_until
from tests.qt.test_stats_page import FIGURES, main  # noqa: F401  (the main window fixture)
from tests.test_journey_stones import LANGUAGES, _library
from tests.test_journey_stones_quiet import _argv, _generate, _the_childs_token_store  # noqa: F401  (an autouse fixture)


@pytest.fixture
def held(monkeypatch):
    """The window's counts wait at a gate -> the gate."""
    gate, load = threading.Event(), moves.Numbers._load_plan
    monkeypatch.setattr(moves.Numbers, "_load_plan", lambda self: (gate.wait(60), load(self))[1])
    yield gate
    gate.set()


def _made(language):
    """A library of real text, generated with the arguments the window checks its list by."""
    with open(path_utils.get_user_file("settings.json"), "w", encoding="utf-8") as f:
        json.dump({"target_language": language, "onboarding_completed": True, "setup_seen": "3.0"}, f)
    _library(language)


def _start(qapp):
    """Surasura started as `main` starts it, closed on Stats the last time."""
    services = shell.open_services()
    win = shell.open_window(qapp, services)
    win._restore_state({"tab": "stats", "geometry": [40, 40, 1280, 900]})
    win.first_frame.connect(win.start_duties)               # (in `main`'s order: the page is made in the first ...)
    win.first_frame.connect(services.load_numbers)          # (... the counts are asked for in the second)
    win.show_first()
    assert wait_until(lambda: win.stats_page is not None and services.writer.numbers._asked, 30)
    return services, win, win.stats_page


def _whole(page):
    return page.figures is not None and page.landed == page.reads and page.reads > 0


def _live(services):
    return services.writer.numbers()[1]


def _rows(page):
    return {t["title"]: (t["eps"], t["lines"]) for t in page.figures["titles"]}


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_start_on_stats_waits_for_the_counts_then_follows_each_change_once(qapp, held, monkeypatch, language):
    monkeypatch.setattr(run_args, "analyzer_args", lambda settings, language=None, **k: _argv(language))
    _made(language)
    _generate(os.environ["SURASURA_TEST_ROOT"], language)
    services, win, page = _start(qapp)
    try:
        qapp.processEvents()
        assert not wait_until(lambda: page.figures is not None, 1.5), "a figure made without the counts"
        assert page.since.text() == strings.STATS_READING and page.reads == 0
        assert not os.path.exists(stats.bank_path(language)), "nor kept for the next start"
        held.set()
        assert wait_until(lambda: _whole(page), 20)
        live = _live(services)
        assert live and all(v[2] is not None and v[3] for v in live.values()), "(the counts are in, every file's)"
        eps = [n for new, _lines in _rows(page).values() for n in new]
        assert sorted(eps) == sorted(v[2] for v in live.values())
        assert all(lines is not None for _new, lines in _rows(page).values())
        assert not wait_until(lambda: page.reads > 1, 1.6), "one read, and it was whole"
        assert wait_until(lambda: (stats.banked(language) or {}).get("titles") == page.figures["titles"], 5)
        # Words marked known: the counts change under the open page
        was, item = dict(live), max(live, key=lambda i: live[i][2])
        words = [w.word for w in services.writer.numbers.words([item]).new][:3]
        services.writer.numbers.leave_out(words)
        assert wait_until(lambda: _live(services) != was, 10)
        assert wait_until(lambda: page.reads == 2 and _whole(page), 10)
        eps = [n for new, _lines in _rows(page).values() for n in new]
        assert sorted(eps) == sorted(v[2] for v in _live(services).values()) and sum(eps) < sum(v[2] for v in was.values())
        assert not wait_until(lambda: page.reads > 2, 1.6), "once"
    finally:
        held.set()
        win.close()
        services.shutdown(2.0)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_section_first_opened_before_the_counts_come_draws_them_once(qapp, held, monkeypatch, language):
    # Why: a section is made at its first opening, here with nothing to draw yet: it must not stay empty, nor keep
    # stand-ins, once the counts are in; and one made after them has the same figures from its first moment
    monkeypatch.setattr(run_args, "analyzer_args", lambda settings, language=None, **k: _argv(language))
    _made(language)
    _generate(os.environ["SURASURA_TEST_ROOT"], language)
    services, win, page = _start(qapp)
    try:
        assert not page.sections, "(none is made by the start)"
        page.open_section("media")
        media = page.sections["media"]
        assert not wait_until(lambda: page.figures is not None, 1.0) and media.isVisible() and media.rows == []
        assert page.waits and page.reads == 0 and "media" not in page.drawn
        held.set()
        assert wait_until(lambda: _whole(page), 20)
        live = _live(services)
        right = sorted(v[2] for v in live.values())
        assert right and sorted(n for r in media.rows for n in r["eps"]) == right
        assert all(r["lines"] is not None for r in media.rows) and media.table.topLevelItemCount() == len(media.rows)
        page.open_section("words")
        words = page.sections["words"]
        assert words.isVisible() and not media.isVisible() and words.figures == page.figures
        assert not wait_until(lambda: page.reads > 1, 1.6) and page.drawn["media"] == 1, "one read, drawn once"
        assert words.figures == page.figures and page.sections["media"] is media
    finally:
        held.set()
        win.close()
        services.shutdown(2.0)


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("none", ["never generated", "the read breaks"])
def test_with_no_counts_to_come_the_page_says_what_it_can(qapp, monkeypatch, language, none):
    _made(language)
    if none == "the read breaks":
        def broken(_self):
            raise RuntimeError("a read refused")
        monkeypatch.setattr(moves.Numbers, "_load_plan", broken)
    services, win, page = _start(qapp)
    try:
        assert wait_until(lambda: _whole(page), 20), "never a wait for ever"
        assert page.since.text() != strings.STATS_READING
        assert len(page.figures["titles"]) == 2 and all(not eps for eps, _lines in _rows(page).values())
        assert not wait_until(lambda: os.path.exists(stats.bank_path(language)), 0.5), "never kept without its counts"
    finally:
        win.close()
        services.shutdown(2.0)


# --- the rules one by one, on a stand-in for the window's counts -------------------------------------------------- #
class Counts:
    """`moves.Numbers`' face to Stats: on their way until `land`."""
    def __init__(self, services, language, to_come=True):
        self.services, self.language, self.to_come, self.version = services, language, to_come, 0
        self.table = {} if to_come else {1: (9, 10, 8, (4, 3, 1))}

    def __call__(self):
        return self.version, self.table

    def awaited(self):
        return self.to_come

    def land(self, new):
        self.to_come, self.version, self.table = False, self.version + 1, {1: (9, 10, new, (4, 3, 1))}
        self.services._numbers_moved(self.language)


@pytest.fixture
def asked(main, monkeypatch):  # noqa: F811
    """Each read's (language, counts); what the page draws tells which counts it was made with (`passed`)."""
    out = []

    def read(language, *a, **_k):
        out.append((language, a[-1]))
        return dict(FIGURES, passed=(a[-1] or {1: (0, 0, -1)})[1][2])
    monkeypatch.setattr(stats, "read", read)
    monkeypatch.setattr(stats, "read_needed", lambda *_a, **_k: FIGURES["needed"])
    monkeypatch.setattr(stats, "jlpt_levels", lambda *_a, **_k: None)
    return out


def _open(main, counts):  # noqa: F811
    main.services.writer = SimpleNamespace(numbers=counts, language=counts.language)
    main.show_tab("stats")
    return main.stats_page


def _new(asked):
    return [figures[1][2] for _language, figures in asked]


def test_a_bank_the_last_version_wrote_is_not_shown_and_a_whole_one_is_while_the_counts_come(main, asked):  # noqa: F811
    # Why: .24 and .25 banked figures read without the counts; nothing in the file tells such a one from a whole one
    language = main.language
    assert stats.bank(language, stats.plain(dict(FIGURES, passed=55)))
    path = stats.bank_path(language)
    with open(path, encoding="utf-8") as f:
        kept = json.load(f)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(dict(kept, schema=2), f)
    counts = Counts(main.services, language)
    page = _open(main, counts)
    assert page.figures is None and page.since.text() == strings.STATS_READING and asked == []
    counts.land(11)
    assert wait_until(lambda: _whole(page) and stats.banked(language), 10) and page.figures["passed"] == 11
    counts.to_come = True                                   # the next start: the counts are to come again
    page._blank()
    page.figures = None
    page._from_bank()
    page.read()
    assert page.figures["passed"] == 11 and len(asked) == 1, "the last whole figures stand meanwhile"


def test_counts_that_change_out_of_sight_are_read_at_the_next_open_and_a_read_that_had_them_is_the_only_one(
        main, asked):  # noqa: F811
    counts = Counts(main.services, main.language, to_come=False)
    page = _open(main, counts)
    assert wait_until(lambda: _whole(page), 10)
    main.services._numbers_moved(main.language)             # (told, and nothing changed)
    assert not wait_until(lambda: len(asked) > 1, 1.6)
    main.show_tab("current")
    counts.land(7)
    counts.land(6)
    assert not wait_until(lambda: len(asked) > 1, 1.6), "nothing is read for a page out of sight"
    main.show_tab("stats")
    assert wait_until(lambda: _whole(page) and page.figures["passed"] == 6, 10)
    assert not wait_until(lambda: len(asked) > 2, 1.6) and _new(asked[1:]) == [6]


def test_counts_that_land_out_of_sight_are_read_at_the_next_open(main, asked):  # noqa: F811
    counts = Counts(main.services, main.language)
    page = _open(main, counts)
    main.show_tab("current")
    counts.land(5)
    main.show_tab("stats")
    assert wait_until(lambda: _whole(page), 10) and _new(asked) == [5]


def test_after_a_generate_the_banked_figures_are_drawn_and_nothing_is_read_twice(main, asked):  # noqa: F811
    # Why: the new list's counts and its banked figures both reach the open page: one read has both
    counts = Counts(main.services, main.language, to_come=False)
    page = _open(main, counts)
    assert wait_until(lambda: _whole(page) and stats.banked(main.language), 10)
    counts.land(3)
    main.services._rebank_stats(main.language)
    assert wait_until(lambda: page.figures["passed"] == 3 and not main.services.banking(), 10)
    assert not wait_until(lambda: len(asked) > 2, 1.6), "the bank's read alone"
    began = float("inf")
    counts.version += 1                                     # (the counts moved after the bank's read of them)
    page._banked((main.language, began, counts.version - 1))
    assert wait_until(lambda: len(asked) == 3, 5), "read again, with the newest"


def test_nothing_is_banked_while_the_counts_are_to_come(main, asked):  # noqa: F811
    language = main.language
    counts = Counts(main.services, language, to_come=False)
    page = _open(main, counts)
    assert wait_until(lambda: _whole(page) and stats.banked(language), 10)
    main.show_tab("current")
    was = stats.banked(language)
    for writer in (SimpleNamespace(numbers=Counts(main.services, language)), None,
                   SimpleNamespace(numbers=Counts(main.services, "xx", to_come=False))):
        main.services.writer = writer
        main.services._rebank_stats(language)
        assert wait_until(lambda: not main.services.banking(), 10)
        assert len(asked) == 1 and stats.banked(language) == was


@pytest.mark.parametrize("table", [{}, {1: (9, 10, None, (4, 3, 1))}])      # (no list · one out of date)
def test_a_sync_with_no_counts_to_be_had_still_reaches_the_open_page_and_leaves_the_bank(main, asked, table):  # noqa: F811
    # Why: after a language switch the list on disk is the other language's: no counts until its own Generate, and the
    # read made meanwhile took the good figures' place in the bank
    counts = Counts(main.services, main.language, to_come=False)
    page = _open(main, counts)
    assert wait_until(lambda: _whole(page) and stats.banked(main.language), 10)
    counts.table, counts.version = table, 1
    main.services._rebank_stats(main.language)
    assert wait_until(lambda: len(asked) == 2 and _whole(page), 10) and asked[-1][1] == table
    assert page.figures["passed"] != 8
    assert not wait_until(lambda: len(asked) > 2 or stats.banked(main.language)["passed"] != 8, 1.6)


def test_a_language_switch_with_stats_open_waits_for_that_languages_counts(main, asked):  # noqa: F811
    services, old = main.services, main.language
    new = "zh" if old != "zh" else "ja"
    page = _open(main, Counts(services, old, to_come=False))
    assert wait_until(lambda: _whole(page), 10)
    services.writer = None
    with services._library_lock:                            # the old library let go, the new one not open yet
        page.read()
        assert page.waits and len(asked) == 1
        counts = Counts(services, new)
        services.writer = SimpleNamespace(numbers=counts, language=new)
        page.set_language(new)
    assert page.waits and page.figures is None and page.since.text() == strings.STATS_READING
    services._numbers_moved(old)                            # (the old one's last word)
    assert not wait_until(lambda: len(asked) > 1, 0.3)
    counts.land(4)
    assert wait_until(lambda: _whole(page), 10) and asked[1:] == [(new, counts.table)]


def test_a_library_that_does_not_open_ends_the_wait(main, asked, monkeypatch):  # noqa: F811
    services, old = main.services, main.language
    page = _open(main, Counts(services, old, to_come=False))
    assert wait_until(lambda: _whole(page), 10)

    def refused(_language):
        page.read()
        assert page.waits
        raise OSError("held")
    monkeypatch.setattr(services, "library_for", refused)
    monkeypatch.setattr(services, "library", None)
    monkeypatch.setattr(services, "finish_moves", lambda _deadline: True)
    monkeypatch.setattr(services, "_join_writer", lambda _writer: None)
    assert services.language_changed("zh" if old != "zh" else "ja") == (None, None)
    assert wait_until(lambda: len(asked) == 2 and _whole(page), 10) and not page.waits


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_store_only_busy_is_asked_again_and_a_missing_list_is_an_answer(language, monkeypatch):
    # Why: rows seeded from the last screen carry no *Known sentences*: figures all the same, but not the counts
    _library(language)
    _generate(os.environ["SURASURA_TEST_ROOT"], language)
    numbers = moves.Numbers(moves.store_opener(language), language)
    told, store = [], moves.Numbers._store
    numbers.on_figures = lambda: told.append(numbers.awaited())
    try:
        assert numbers.awaited() and not stats.numbers_in(SimpleNamespace(numbers=numbers), language)
        numbers.seed({1: (1, 2, 3)})
        monkeypatch.setattr(moves.Numbers, "_store", lambda _self: None)
        monkeypatch.setattr(moves, "_state_of", lambda _opener: ("store", None))
        numbers.load()
        assert wait_until(lambda: told == [True], 20) and numbers()[1] and numbers.why() == moves.BUSY
        monkeypatch.setattr(moves.Numbers, "_store", store)
        numbers._again_at = 0.0
        numbers.ask_again()
        assert wait_until(lambda: told[-1] is False, 20) and stats.numbers_in(SimpleNamespace(numbers=numbers), language)
    finally:
        numbers.close()
    none = moves.Numbers(moves.store_opener(language), language, plan_file=os.path.join("no", "such", "plan"))
    try:
        none.load()
        assert none.wait_first(20) and not none.awaited()
    finally:
        none.close()
