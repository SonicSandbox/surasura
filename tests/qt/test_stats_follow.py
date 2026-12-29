"""STATS-FOLLOW: Stats follows a ✓, walked as a learner walks it — the real window on a real library, the JLPT grid's ✓
pressed several times, the page left open.

What a wrong answer would cost a learner: twenty ✓ and not one number that moved (a laptop, preview .22), a grid that
jumps away under the next ✓, a new list nobody says is coming."""
import itertools
import json
import time
import types

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from app import jlpt, path_utils, run_args
from app.qt import bridge, shell, stats_page, strings
from app.services import grammar_marks, journey, stats, word_marks
from tests.qt.conftest import wait_until
from tests.qt.test_stats_page import _settle, main  # noqa: F401  (the main window fixture)
from tests.qt.test_yardstick_loanwords import library  # noqa: F401  (a real episode in a real token store)
from tests.qt.test_yardstick_stats import _grammar_table
from tests.test_journey_stones import _library
from tests.test_journey_stones_quiet import _argv, _the_childs_token_store  # noqa: F401  (an autouse fixture)


def _open(qapp, settings):
    with open(path_utils.get_user_file("settings.json"), "w", encoding="utf-8") as f:
        json.dump(settings, f)
    services = shell.open_services()
    win = shell.open_window(qapp, services)
    win.first_frame.connect(win.start_duties)
    win.first_frame.connect(services.load_numbers)
    win.resize(1280, 900)
    win.show_first()
    page = win.page_widgets["current"]
    assert wait_until(lambda: page.view_model is not None and page.view_model.state == "full", 20)
    return services, win


def _press(section, beside, cell):
    grid = beside.grid
    grid.ensure(10 ** 6)
    QTest.mouseClick(grid, Qt.MouseButton.LeftButton, pos=grid.items[grid._at[cell.key]][0].center().toPoint())
    assert beside.panel.cell.key == cell.key
    QTest.mouseClick(beside.panel.know, Qt.MouseButton.LeftButton)


def _chips(section):
    return {key: int(b.text().split()[-1].replace(",", "")) for key, b in section.chips.buttons.items()}


def _tile(page):
    return {level[0]: tuple(level) for level in page.figures["jlpt"]}


def _heads(section):
    return sum(int(head.split("·")[-1].replace(",", "")) for head in section.grid.heads.values())


def _rest(keeper, seconds):
    """The rest after the last Generate, from now on: never as long as that one took on this machine. A look on its way
    is taken again and sees it; none is made, so a mark the keeper missed stays missed."""
    with keeper._lock:
        keeper._rest_until = journey.time.monotonic() + seconds
        if keeper._timer is not None:
            keeper._arm(0.0)


def test_a_burst_of_checks_moves_every_number_keeps_the_grid_and_brings_one_generate(qapp, monkeypatch):
    monkeypatch.setattr(run_args, "analyzer_args", lambda settings, language=None, **k: _argv(language))
    monkeypatch.setattr(journey, "on_battery", lambda: False)
    monkeypatch.setattr(grammar_marks, "_UNDO", {})
    _library("ja")
    services, win = _open(qapp, {"target_language": "ja", "onboarding_completed": True, "setup_seen": "3.0"})
    toasts = []
    try:
        assert wait_until(lambda: services.has_duties() and win.duties is not None, 20)
        monkeypatch.setattr(win.toasts, "show", lambda message, undo=None, **_k: toasts.append((message, undo)))
        bridge.run_in_worker(services.generate)
        assert wait_until(lambda: services.controller.state().state == "current", 180)
        win.show_tab("stats")
        page = win.stats_page
        assert wait_until(lambda: page.figures and page.figures.get("jlpt") and page.landed == page.reads, 30)
        page.open_section("jlpt")
        s = page.sections["jlpt"]
        assert wait_until(lambda: s.detail is not None and s.detail.get("read") and s.grid.cells, 20)
        shown, was, chips, heads = list(s.grid.cells), _tile(page), _chips(s), _heads(s)
        reads, asked_here, stale, tall = page.reads, s.asked, s.detail, s.grid.height()
        twice = next(c for c in shown if len(s._levels_of(c.key)) > 1)
        burst = [c for c in shown if c.key != twice.key][:4] + [twice]
        page._follow.setInterval(60_000)                                    # (one burst, however slow this machine is)
        keeper = services.replan.keeper
        assert wait_until(lambda: keeper._running_since is None, 10)        # (the first Generate's end is heard)
        _rest(keeper, 30)                                                   # (... and no Generate in the middle of it)
        for k, cell in enumerate(burst, 1):
            _press(s, s.beside, cell)
            now = _tile(page)                                               # at the press, before any write or read
            assert (now["N5"][2], now["N5"][3]) == (was["N5"][2] + k, was["N5"][3] - k)
            assert _chips(s)["waiting"] == chips["waiting"] - k and _chips(s)["known"] == chips["known"] + k
            assert _heads(s) == heads - k, "the group's count"
            assert strings.STATS_ANSWER["jlpt"].split("{")[0] in page.rail.figures["jlpt"] and f"{now['N5'][3]} N5" in \
                page.board.small_parts["jlpt"][2].text(), "the tile"
            assert s.grid.cells == shown and s.grid.height() >= tall, "nothing jumps"
            assert wait_until(lambda: len(toasts) == k, 10)
        other = next(name for name in s._levels_of(twice.key) if name != "N5")
        assert _tile(page)[other][2] == was[other][2] + 1, "a word of two levels is known in both"
        assert page.reads == reads and s.asked == asked_here, "no read a press"
        assert page._follow.isActive()
        page._follow.start(stats_page.FOLLOW_MS)                            # the burst is over
        assert wait_until(lambda: win.bar_line.full() == strings.LIST_OWED["soon"], 2), win.bar_line.full()
        asked = keeper.asked
        assert wait_until(lambda: page.figures["known"]["total"] == 5 and page.reads == reads + 1, 10), "one read after"
        _rest(keeper, 0)
        assert wait_until(lambda: keeper.asked == asked + 1, 15)
        assert wait_until(lambda: services.controller.state().state == "current" and page.reads >= reads + 2
                          and s.detail is not stale, 60), "the page follows the Generate"
        assert keeper.asked == asked + 1 and s.grid.cells == shown, "one Generate; the grid in place"
        assert _chips(s)["waiting"] == chips["waiting"] - 5
        assert wait_until(lambda: not win.bar_line.full(), 10), win.bar_line.full()
        toasts[0][1]()                                                      # Undo, after those reads
        assert wait_until(lambda: _tile(page)["N5"][2] == was["N5"][2] + 4, 10)
        assert _chips(s)["waiting"] == chips["waiting"] - 4 and _heads(s) == heads - 4 and s.grid.cells == shown
        s._filtered("known")                                                # another view: each word where it belongs
        assert {c.key for c in s.grid.cells} == {c.key for c in burst[1:]}
        s._filtered("waiting")
        assert burst[0].key in {c.key for c in s.grid.cells} and burst[1].key not in {c.key for c in s.grid.cells}
    finally:
        win.close()
        services.shutdown(2.0)


class _Controller:
    """The controller's face to the keeper: a state to set."""
    def __init__(self):
        self.now, self.ends, self.heard = "current", [], []

    def state(self):
        return types.SimpleNamespace(state=self.now, quiet=True)

    def on_end(self, call):
        self.ends.append(call)

    def subscribe(self, call):
        self.heard.append(call)

    def unsubscribe(self, _call):
        pass


@pytest.mark.parametrize("battery, enabled, rest, want", [
    (False, True, 0, ("soon", 0)), (True, True, 0, ("battery", 30)), (False, True, 200, ("rest", 3)),
    (False, False, 0, ("off", 0)), (True, False, 0, ("off", 0))])
def test_what_holds_the_list_after_a_check_is_said(battery, enabled, rest, want, monkeypatch):
    # Why: on a laptop's battery, in the rest after a run or with the switch off the list waited and nothing said so
    monkeypatch.setattr(journey, "FIRST_LOOK_S", 0.01)
    keeper = journey.JourneyKeeper(_Controller(), "ja", settings=lambda: {"journey_settle_s": 3},
                                   battery=lambda: battery, enabled=lambda: enabled, pending=lambda: True)
    try:
        assert keeper.owed() is None
        keeper.changed("store")
        assert keeper.owed() is None, "a move is no hand's mark"
        if rest:
            keeper._rest_until = journey.time.monotonic() + rest
        keeper.changed("marked")
        assert wait_until(lambda: keeper.owed() == want, 5), keeper.owed()
        assert strings.LIST_OWED[want[0]].format(n=want[1])
        if not enabled:
            monkeypatch.setattr(journey, "OFF_SAID_S", 0.0)
            assert keeper.owed() is None, "said, never for good"
    finally:
        keeper.close()
    assert keeper.owed() is None


def test_a_mark_during_any_run_is_said_until_its_list_is_in(monkeypatch):
    # Why: ✓ pressed while a Generate already ran: the bar said nothing until that run's rest was over
    monkeypatch.setattr(journey, "FIRST_LOOK_S", 0.01)
    controller = _Controller()
    keeper = journey.JourneyKeeper(controller, "ja", settings=lambda: {"journey_settle_s": 3}, battery=lambda: False,
                                   enabled=lambda: True, pending=lambda: True)
    try:
        controller.now = "running"
        keeper.changed("marked")
        assert keeper.owed() == ("running", 0)
        controller.now = "queued"
        assert keeper.owed() is None, "waiting its turn, or for a paused circle: the job's own line says for what"
        controller.now = "current"
        assert keeper.owed() == ("soon", 0)
    finally:
        keeper.close()


@pytest.mark.parametrize("began_first", [False, True])
def test_a_generate_pressed_after_a_check_leaves_nothing_owed(began_first, monkeypatch):
    # Why: ✓, then Generate by hand: the new list was in, and the bar went on promising it for the rest after that run
    monkeypatch.setattr(journey, "FIRST_LOOK_S", 60)                         # (no look of the keeper's own meanwhile)
    ticks = itertools.count(1000)                                            # (a clock that moves at each look)
    monkeypatch.setattr(journey, "time", types.SimpleNamespace(monotonic=lambda: next(ticks) / 100, time=time.time))
    controller = _Controller()
    keeper = journey.JourneyKeeper(controller, "ja", settings=lambda: {"journey_settle_s": 3}, battery=lambda: False,
                                   enabled=lambda: True, pending=lambda: True)

    def now(state):
        controller.now = state
        controller.heard[0](controller.state())
    try:
        if began_first:
            now("running")
        keeper.changed("marked")
        if began_first:
            keeper.changed("move")                          # (the newest reason alone is asked again at the run's end)
        else:
            now("running")
        now("current")
        assert (keeper.owed() is not None) == began_first, "a run begun before the ✓ never read it"
    finally:
        keeper.close()


@pytest.mark.parametrize("broken", ["settings", "request"])
def test_a_look_that_fails_leaves_no_line_that_never_ends(broken, monkeypatch):
    # Why: settings.json unreadable, or the ask refused: nothing comes until the next move, the bar said *in a moment*
    monkeypatch.setattr(journey, "FIRST_LOOK_S", 0.01)

    def settings():
        if broken == "settings":
            raise OSError("in use")
        return {"journey_settle_s": 0.02}
    keeper = journey.JourneyKeeper(_Controller(), "ja", settings=settings, battery=lambda: False, enabled=lambda: True,
                                   pending=lambda: True)      # (_Controller has no `request`: the ask raises)
    try:
        keeper.changed("marked")
        assert wait_until(lambda: keeper.owed() is None, 5), keeper.owed()
    finally:
        keeper.close()


@pytest.mark.parametrize("found", ["current", "drawn"])
def test_a_look_that_finds_nothing_to_make_ends_the_line(found, monkeypatch):
    # Why: a list already as it should be, its order drawn too: no Generate comes, the bar said *in a moment* for good
    monkeypatch.setattr(journey, "FIRST_LOOK_S", 0.01)
    keeper = journey.JourneyKeeper(_Controller(), "ja", settings=lambda: {"journey_settle_s": 0.02},
                                   battery=lambda: False, enabled=lambda: True, pending=lambda: found == "drawn",
                                   only_moved=lambda: "drawn")
    try:
        keeper.changed("marked")
        assert wait_until(lambda: keeper.owed() is None, 5), keeper.owed()
        assert keeper.asked == 0
    finally:
        keeper.close()


def test_undo_after_the_language_went_and_came_leaves_no_word_known(main, section):
    page, cell = main.stats_page, next(c for c in section._made("N5")[0] if c.state == "absent")
    section._mark(cell, True)
    section.detail = {"language": "zh", "read": None, "grammar": None}       # another language's read came
    section.marks.clear()
    section.beside.panel.show_word(cell, True, None, False, False)
    section._unknow(cell)
    assert not section.beside.panel.known
    section.load()
    assert cell.key not in section.grid.known_now


@pytest.fixture
def section(main, library, monkeypatch):
    monkeypatch.setattr(grammar_marks, "_UNDO", {})
    toasts = []
    monkeypatch.setattr(main.toasts, "show", lambda message, undo=None, **_k: toasts.append((message, undo)))
    _grammar_table(["HighPriority/episode.srt", 3, "明日から毎朝走ることにした。"])
    main.show_tab("stats")
    page = main.stats_page
    assert wait_until(lambda: page.figures is not None and page.figures.get("jlpt"), 15)
    page.open_section("jlpt")
    s = page.sections["jlpt"]
    s.set_level("N5")
    assert wait_until(lambda: s.detail is not None and s.detail.get("read") and s.grid.cells, 10)
    _settle(page)
    s.toasts = toasts
    return s


def _cell(section, level, word, reading):
    return next(c for c in section._made(level)[0] if (c.word, c.reading) == (word, reading))


def _all_words(section, level="N5"):
    section.set_level(level)
    if section.filter is not None:
        section._filtered(section.filter)                   # (the lit chip again: every word)
    if section.filter is not None:
        section._filtered(None)


def test_a_check_counts_the_spellings_other_reading_as_the_next_read_will(main, section):
    # Why: 明日 あした marked: its bar moved by one, then a second later あす's level moved too, by itself
    page, was = main.stats_page, _tile(main.stats_page)
    _all_words(section)
    cell = _cell(section, "N5", "明日", "あした")
    other = _cell(section, "N4", "明日", "あす")
    _press(section, section.beside, cell)
    now = _tile(page)
    assert now["N5"][2] == was["N5"][2] + 1 and now["N4"][2] == was["N4"][2] + 1 and other.key in section.grid.known_now
    reads = page.reads
    assert wait_until(lambda: page.reads == reads + 1 and page.landed == page.reads, 15)
    assert _tile(page) == now, "the read says what the press said"
    stale = section.detail
    section.load()                                          # a read with the ✓ in it, the marks let go: then Undo
    assert wait_until(lambda: section.detail is not stale, 10)
    section.set_level("N4")
    stale = section.detail
    section.load()
    assert wait_until(lambda: section.detail is not stale and not section.marks, 10)
    section.toasts[0][1]()
    assert wait_until(lambda: _tile(page) == was, 10), "both back as they were"
    assert _cell(section, "N4", "明日", "あす").state == other.state
    _settle(page)
    assert wait_until(lambda: not page._follow.isActive() and page.landed == page.reads, 10) and _tile(page) == was


def test_the_hundredth_check_makes_no_level_again(section, monkeypatch):
    # Why: every ✓ made its levels again and looked each earlier one up in the whole table: a burst grew slower
    _all_words(section, "N1")
    cells = [c for c in section.grid.cells if c.state != "known"][:100]
    assert len(cells) == 100
    made = []
    monkeypatch.setattr(jlpt, "in_order", lambda c, real=jlpt.in_order: (made.append(1), real(c))[1])
    monkeypatch.setattr(jlpt, "words", lambda: pytest.fail("the whole table read under a ✓"))
    was = _level(section)
    for cell in cells:
        section._mark(cell, True)
    assert _level(section)[2] >= was[2] + 100 and len(made) <= len(jlpt.LEVELS), "each once at most"


def _level(section):
    return next(level for level in section.levels if level[0] == section.level)


def test_a_failed_write_after_another_view_puts_every_number_back(main, section, monkeypatch):
    # Why: the ✓'s place was let go by then: the word stood known in its list though nothing was written
    page, was = main.stats_page, _tile(main.stats_page)
    _all_words(section)
    gate = []
    monkeypatch.setattr(word_marks, "apply", lambda *_a, **_k: (wait_until(lambda: gate, 0) or _held(gate),
                                                                word_marks.Marked(error="full"))[1])
    cell = next(c for c in section.grid.cells if c.state == "absent")
    _press(section, section.beside, cell)
    assert _tile(page) != was
    section._filtered("known")
    assert cell.key in {c.key for c in section.grid.cells}
    gate.append(1)
    assert wait_until(lambda: _tile(page) == was, 10)
    section._filtered("absent")
    assert cell.key in {c.key for c in section.grid.cells} and not section.toasts


def _held(gate):
    end = time.monotonic() + 10
    while not gate and time.monotonic() < end:
        time.sleep(0.01)


def test_a_generates_figures_read_before_a_check_never_stand_over_it(main, section, monkeypatch):
    # Why: they landed during the burst, or after the ✓'s own read: the number just pressed went back, and stayed
    page = main.stats_page
    _all_words(section)
    old, began = dict(page.figures, known=dict(page.figures["known"] or {}, total=4321)), time.monotonic()
    monkeypatch.setattr(stats, "banked", lambda _language: dict(old))
    _press(section, section.beside, next(c for c in section.grid.cells if c.state == "absent"))
    now, reads = _tile(page), page.reads
    page._banked(("ja", began))
    assert _tile(page) == now and page.figures["known"]["total"] != 4321, "during the burst"
    assert wait_until(lambda: section.toasts and page.reads == reads + 1 and page.landed == page.reads
                      and not page._follow.isActive(), 15)
    page._banked(("ja", began))
    assert _tile(page) == now and page.figures["known"]["total"] != 4321, "after its read"
    assert wait_until(lambda: page.reads == reads + 2 and page.landed == page.reads, 15), "one read has both"
    page._banked(("zh", time.monotonic()))
    assert page.figures["known"]["total"] != 4321
    page._banked(("ja", time.monotonic()))
    assert page.figures["known"]["total"] == 4321, "read after it: drawn at once"


def test_a_generates_figures_landing_out_of_sight_are_read_at_the_next_open(main, section):
    # Why: back within two seconds of the last read, the page kept the old list's figures
    page = main.stats_page
    page.read()
    assert wait_until(lambda: page.landed == page.reads, 15)
    main.show_tab("current")
    reads = page.reads
    page._banked(("ja", time.monotonic()))
    assert page.reads == reads
    main.show_tab("stats")
    assert wait_until(lambda: page.reads == reads + 1, 5)


def test_the_lit_level_pressed_again_keeps_the_grid_and_the_fold(main, section):
    # Why: after a ✓ its level pressed again emptied the fold, and the next ✓ took the marked words away under the pointer
    _all_words(section)
    first, second = [c for c in section.grid.cells if c.state == "absent"][:2]
    _press(section, section.beside, first)
    shown = list(section.grid.cells)
    section.set_level(section.level)
    section.toggle_fold()
    assert section.opened and section.apart.grid.cells
    _press(section, section.beside, second)
    assert section.grid.cells == shown


def _held_read(page, monkeypatch):
    """The page's next read of the library held until the gate opens -> (the gate, one entry a read begun)."""
    gate, begun, real = [], [], stats.read

    def read(*args, **kwargs):
        begun.append(1)
        figures = real(*args, **kwargs)                     # (what it knows is what was written before it began)
        if len(begun) == 1:
            _held(gate)
        return figures
    monkeypatch.setattr(stats, "read", read)
    page.follow()
    assert wait_until(lambda: begun, 10)
    return gate, begun


def test_a_check_during_a_long_read_waits_for_it_never_a_second_beside_it(main, section, monkeypatch):
    # Why: at 20,000 files a read is long: ✓, a rest, ✓, a rest … each rest began one more whole read beside the last
    page = main.stats_page
    _all_words(section)
    was = page.figures["known"]["total"]
    gate, begun = _held_read(page, monkeypatch)
    rests = []                                              # each end of the burst's rest (`FOLLOW_MS`)
    page._follow.timeout.connect(lambda: rests.append(1))
    for k, cell in enumerate([c for c in section.grid.cells if c.state == "absent"][:2], 1):
        _press(section, section.beside, cell)
        assert wait_until(lambda: len(section.toasts) == k, 10)
        over = len(rests)
        assert wait_until(lambda: len(rests) > over, 10)
    assert len(begun) == 1, "one read at a time"
    gate.append(1)
    assert wait_until(lambda: page.landed == page.reads and page.figures["known"]["total"] == was + 2, 15)
    assert len(begun) == 2, "and one more for both"


def test_a_generates_figures_never_throw_away_the_read_that_knows_the_check(main, section, monkeypatch):
    # Why: a Generate's figures, read before the ✓, landed while the ✓'s own read ran: that read was dropped, and the
    # known total stood one short until the next open
    page = main.stats_page
    _all_words(section)
    old = dict(page.figures)
    _press(section, section.beside, next(c for c in section.grid.cells if c.state == "absent"))
    assert wait_until(lambda: section.toasts, 10)
    gate, _begun = _held_read(page, monkeypatch)
    monkeypatch.setattr(stats, "banked", lambda _language: dict(old))
    page._banked(("ja", 0.0))
    gate.append(1)
    assert wait_until(lambda: page.landed == page.reads and not page._follow.isActive()
                      and page.figures["known"]["total"] == old["known"]["total"] + 1, 15)


def test_a_read_that_failed_never_stops_the_next_one(main, section, monkeypatch):
    # Why: a ✓ waits for the read under way: one that failed never lands, and nothing would be read again
    page = main.stats_page
    real = stats.read
    monkeypatch.setattr(stats, "read", lambda *_a, **_k: 1 / 0)
    reads = page.reads
    page.follow()
    assert wait_until(lambda: page.reads == reads + 1 and page.status.isVisible(), 10)
    monkeypatch.setattr(stats, "read", real)
    page.follow()
    assert wait_until(lambda: page.reads == reads + 2 and not page.status.isVisible(), 10)


def test_a_grammar_check_and_its_undo_read_no_library(main, section, monkeypatch):
    from app.qt import stats_jlpt
    monkeypatch.setattr(stats_jlpt, "_detail", lambda *_a, **_k: pytest.fail("the library read for a grammar ✓"))
    section.set_view("grammar")
    assert wait_until(lambda: section.g_list.rows_model.items, 5)
    asked = section.asked
    section._know("koto-ni-suru")
    assert not section.g_list.rows_model.items and section.g_folds["met"][1].text().startswith("✓ Met  1"), "at once"
    assert wait_until(lambda: section.toasts, 5) and grammar_marks.known("ja") == {"koto-ni-suru"}
    section.toasts[0][1]()
    assert wait_until(lambda: section.g_list.rows_model.items, 5) and grammar_marks.known("ja") == set()
    monkeypatch.setattr(grammar_marks, "apply", lambda *_a, **_k: None)      # a write that failed
    section._know("koto-ni-suru")
    assert wait_until(lambda: section.g_list.rows_model.items, 5) and section.asked == asked


@pytest.mark.parametrize("language, word", [("ja", "学校"), ("zh", "学校")])
def test_a_word_marked_elsewhere_moves_the_known_total_and_a_paused_circle_is_said(qapp, monkeypatch, language, word):
    # Why: the word card's ✓ (Chinese has no JLPT page) left an open Stats as it was; ス paused: the list never came
    monkeypatch.setattr(run_args, "analyzer_args", lambda settings, language=None, **k: _argv(language))
    monkeypatch.setattr(journey, "on_battery", lambda: False)
    _library(language)
    services, win = _open(qapp, {"target_language": language, "onboarding_completed": True, "setup_seen": "3.0",
                                 "journey_settle_s": 1})
    try:
        assert wait_until(lambda: services.has_duties() and win.duties is not None, 20)
        bridge.run_in_worker(services.generate)
        assert wait_until(lambda: services.controller.state().state == "current", 180)
        win.show_tab("stats")
        page = win.stats_page
        assert wait_until(lambda: page.figures and page.landed == page.reads and not page._follow.isActive(), 30)
        assert page.board.tiles["jlpt"].isVisible() == (language == "ja")
        was = (page.figures["known"] or {}).get("total") or 0
        win.set_paused(frozenset({"surasura"}))
        bridge.run_in_worker(services.mark_words, language, [(word, "known")])
        assert wait_until(lambda: win.bar_line.full().startswith("✓ Your list updates"), 5), win.bar_line.full()
        assert wait_until(lambda: ((page.figures["known"] or {}).get("total") or 0) == was + 1, 15), "one read after"
        assert wait_until(lambda: "paused" in win.bar_line.full(), 20), win.bar_line.full()
        assert wait_until(lambda: "✓" not in win.bar_line.full(), 2), "one of the two says it (the poll's beat)"
        win.set_paused(frozenset())
        assert wait_until(lambda: services.controller.state().state == "current" and not win.bar_line.full(), 90), \
            win.bar_line.full()
    finally:
        win.close()
        services.shutdown(2.0)
