"""STATS-FOLLOW: Stats follows a ✓, walked as a learner walks it — the real window on a real library, the JLPT grid's ✓
pressed several times, the page left open.

What a wrong answer would cost a learner: twenty ✓ and not one number that moved (a laptop, preview .22), a grid that
jumps away under the next ✓, a new list nobody says is coming."""
import json

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from app import path_utils, run_args
from app.qt import bridge, shell, stats_jlpt, strings
from app.services import grammar_marks, journey
from tests.qt.conftest import wait_until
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


def test_a_burst_of_checks_moves_every_number_keeps_the_grid_and_brings_one_generate(qapp, monkeypatch):
    monkeypatch.setattr(run_args, "analyzer_args", lambda settings, language=None, **k: _argv(language))
    monkeypatch.setattr(journey, "on_battery", lambda: False)
    monkeypatch.setattr(grammar_marks, "_UNDO", {})
    _library("ja")
    services, win = _open(qapp, {"target_language": "ja", "onboarding_completed": True, "setup_seen": "3.0"})
    toasts, details = [], []
    try:
        assert wait_until(lambda: services.has_duties() and win.duties is not None, 20)
        monkeypatch.setattr(win.toasts, "show", lambda message, undo=None, **_k: toasts.append((message, undo)))
        real = stats_jlpt._read_detail
        monkeypatch.setattr(stats_jlpt, "_read_detail", lambda *a: details.append(1) or real(*a))
        bridge.run_in_worker(services.generate)
        assert wait_until(lambda: services.controller.state().state == "current", 180)
        win.show_tab("stats")
        page = win.stats_page
        assert wait_until(lambda: page.figures and page.figures.get("jlpt") and page.landed == page.reads, 30)
        page.open_section("jlpt")
        s = page.sections["jlpt"]
        assert wait_until(lambda: s.detail is not None and s.detail.get("read") and s.grid.cells, 20)
        QTest.qWait(300)
        shown, was, chips, heads = list(s.grid.cells), _tile(page), _chips(s), _heads(s)
        reads, read_details, tall = page.reads, len(details), s.grid.height()
        twice = next(c for c in shown if len(s._levels_of(c.key)) > 1)
        burst = [c for c in shown if c.key != twice.key][:4] + [twice]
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
        assert page.reads == reads and len(details) == read_details, "no read a press"
        assert wait_until(lambda: win.bar_line.full() == strings.LIST_OWED["soon"], 2), win.bar_line.full()
        asked = services.replan.keeper.asked
        assert wait_until(lambda: page.figures["known"]["total"] == 5 and page.reads == reads + 1, 10), "one read after"
        assert wait_until(lambda: services.replan.keeper.asked == asked + 1, 15)
        assert wait_until(lambda: services.controller.state().state == "current" and page.reads >= reads + 2
                          and len(details) > read_details, 60), "the page follows the Generate"
        QTest.qWait(300)
        assert services.replan.keeper.asked == asked + 1 and s.grid.cells == shown, "one Generate; the grid in place"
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
        import types
        return types.SimpleNamespace(state=self.now, quiet=True)

    def on_end(self, call):
        self.ends.append(call)

    def subscribe(self, call):
        self.heard.append(call)

    def unsubscribe(self, _call):
        pass


@pytest.mark.parametrize("battery, enabled, rest, want", [
    (False, True, 0, ("soon", 0)), (True, True, 0, ("battery", 30)), (False, True, 200, ("rest", 3)),
    (False, False, 0, ("off", 0))])
def test_what_holds_the_list_after_a_check_is_said(battery, enabled, rest, want, monkeypatch):
    # Why: on a laptop's battery, in the rest after a run or with the switch off the list waited and nothing said so
    monkeypatch.setattr(journey, "FIRST_LOOK_S", 0.01)
    keeper = journey.JourneyKeeper(_Controller(), "ja", settings=lambda: {"journey_settle_s": 0.02 if not enabled else 3},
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
