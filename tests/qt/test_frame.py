"""The frame (W3.1a package E; the RUNBOOK §1 *Frame*, *Header*, *Level ▾*, *Tabs*, *Footer*, *Goal dock*).

What a wrong answer would cost:
  * a frame drawn with lines and side edges again, or an edge that is a live effect (repainted with the list under it,
    or turning off the list's fast scroll by lying over it);
  * a level ▾ whose pop Esc can't close, whose Generate or journey does nothing, or whose mark hides a failed
    Generate (amber) behind a stale one;
  * a vein that never stops the clock (a laptop's battery), overshoots its tab, or travels under Reduced motion;
  * an emerald lit while Anki is closed — Sonic would believe his known words are current;
  * a Goal hand that greys every cover at every paint, shows more than nine, or a wells API that offers Goal when the
    drag comes from Goal, or lights Finished for a split's first part;
  * a tab switch or a dock hover repainting the whole window (S19).
"""
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QEvent, QObject, QPoint, QPointF
from PyQt6.QtTest import QTest
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QFrame, QVBoxLayout, QWidget

from app import theme
from app.qt import frame, motion, rows, shell, strings
from app.services import generate as G
from app.services.jobs import JobRegistry
from app.services.view_rows import Goal
from tests.qt.conftest import wait_until
from tests.qt.pixels import count, rgb_array

TITLES = ("ひとり・で・ぽっぷ！", "星送りのリーフェン", "茶屋のないしょごと", "ソライロファミリア", "ハガネノコウジョウ",
          "符術奇譚", "その仕立て屋は夢をみる", "よあけのうた", "月影の子", "迷宮ごはん", "からかい名人の小林さん",
          "奏でて！セレナーデ")


def _goal(n=12, files=128):
    covers = TITLES[:n]
    return Goal(titles=n, files=files, covers=covers, line=f"{n} titles · {files} files", tip="Someday, in no order")


class Paints(QObject):
    """Counts the paint events each watched widget gets."""

    def __init__(self, *widgets):
        super().__init__()
        self.seen = {w: 0 for w in widgets}
        for w in widgets:
            w.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Paint and obj in self.seen:
            self.seen[obj] += 1
        return False

    def reset(self):
        for w in self.seen:
            self.seen[w] = 0


def _settle(n=20):
    for _ in range(n):
        QApplication.processEvents()


@pytest.fixture
def window(qapp):
    services = shell.Services()
    win = shell.open_window(qapp, services)
    win.resize(1280, 800)
    win.show()
    _settle()
    yield win
    win.close()
    services.shutdown(0.5)


@pytest.fixture
def world(qapp, tmp_path):
    from tests.qt.test_jobs_bar import World
    w = World(qapp, logs_folder=str(tmp_path / "logs"))
    yield w
    w.close()


@pytest.fixture
def dock(qapp):
    host = QWidget()
    host.setGeometry(240, 180, 1280, 120)                 # off the screen's corner: a point is mapped, never assumed
    box = QVBoxLayout(host)
    box.setContentsMargins(0, 0, 0, 0)
    box.addStretch(1)
    d = frame.GoalDock(host)
    box.addWidget(d)
    host.show()
    d.set_goal(_goal())
    _settle()
    yield d
    host.close()


@pytest.fixture
def test_clock(qapp):
    """The clock on test time, motion not frozen (a motion test drives the time itself)."""
    from app.qt import freeze
    freeze.set_frozen(False)
    c = motion.clock()
    c.mode.set_setting("full")
    c.use_test_time()
    yield c
    c.use_real_time()
    c.mode.set_setting("follow")


# --- the bands and their edges ------------------------------------------------------------------------------------- #
def test_the_frame_has_no_separators_and_its_edges_stand_in_the_layout(window):
    # W3.1a: header and tabs one band, the footer the bottom one; the old 1 px separators are gone, the edges are
    # strips in the layout — never a sibling over a list (which turns off the list's fast scroll)
    central = window.centralWidget()
    assert central.findChildren(QFrame, "separator") == []
    layout = central.layout()
    order = [layout.itemAt(i).widget() for i in range(layout.count())]
    assert order.index(window.edge_top) == order.index(window.findChild(QWidget, "tabbar")) + 1
    assert order[order.index(window.edge_top) + 1] is window.pages
    for name, page in window.page_widgets.items():
        strips = page.findChildren(frame.EdgeStrip)
        assert len(strips) == 1 and strips[0].side == "bottom", name
        lay = page.layout()
        assert lay.indexOf(strips[0]) >= lay.count() - 2, name       # at the page's foot (above Current's dock)


def test_the_top_edge_is_a_shadow_falling_onto_the_content_with_no_side_edges(window):
    strip = window.edge_top
    arr = rgb_array(strip.grab()).astype(int)
    mid = arr.shape[1] // 2
    top, bottom = arr[0, mid].sum(), arr[-1, mid].sum()
    ground = sum(int(v) for v in theme.parse(theme.colours()["bg"])[:3])
    assert top < bottom <= ground + 3                               # darkest under the band, fading to the ground
    assert (abs(arr[:, 0] - arr[:, mid]) <= 2).all()                # the same at the window's side: no side edge
    bottom_strip = window.page_widgets["current"].findChildren(frame.EdgeStrip)[0]
    arr = rgb_array(bottom_strip.grab()).astype(int)
    assert arr[-1, mid].sum() < arr[0, mid].sum()                   # the bottom band's shadow rises


def test_an_edge_is_baked_once_per_width_and_ratio(window):
    strip = window.edge_top
    built = strip.pictures
    strip.repaint()
    strip.repaint()
    assert strip.pictures == built                                  # repainting blits: nothing drawn afresh
    window.resize(1100, 800)
    _settle()
    strip.repaint()
    assert strip.pictures == built + 1


# --- the header's progress ------------------------------------------------------------------------------------------ #
def test_the_progress_hairline_draws_generates_share_and_is_whole_and_quiet_without_one(window):
    p = window.progress
    assert p.height() == 1 and p.y() == window.header.height() - 1 and p.width() == window.header.width()
    assert p.set(True, 50)
    arr = rgb_array(p.grab()).astype(int)
    w = arr.shape[1]
    assert arr[0, w // 4].sum() > arr[0, 3 * w // 4].sum() + 30     # lit up to half, not past it
    assert not p.set(True, 50)                                      # the same share: no repaint
    painted = p.paints
    p.set(False)
    assert p.paints == painted + 1 and not p.busy


# --- the level ▾ and its pop ---------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("failed, stale, journey, mark", [
    (False, False, False, None), (False, False, True, "journey"), (False, True, False, "stale"),
    (False, True, True, "stale"), (True, False, False, "failed"), (True, True, True, "failed"),
    (True, False, True, "failed"),
])
def test_the_level_mark_is_failed_then_stale_then_the_journey(failed, stale, journey, mark):
    assert frame.level_mark(failed, stale, journey) == mark


def test_the_pop_opens_from_the_level_and_esc_closes_it(world):
    level, pop = world.d.level, world.d.pop
    assert not pop.isVisible()
    level.click()
    assert wait_until(pop.isVisible)
    assert level.open and pop.geometry().top() >= level.mapTo(world.win.centralWidget(), level.rect().bottomLeft()).y()
    QTest.keyClick(world.win, Qt.Key.Key_Escape)
    assert not pop.isVisible() and world.win.isVisible() and not level.open
    level.click()
    assert wait_until(pop.isVisible)
    level.click()                                                   # the ▾ again closes it
    assert not pop.isVisible()


def test_a_press_outside_the_pop_closes_it(world):
    world.d.level.click()
    assert wait_until(world.d.pop.isVisible)
    QTest.mouseClick(world.win.centralWidget(), Qt.MouseButton.LeftButton, pos=QPoint(20, 400))
    assert not world.d.pop.isVisible()


def test_the_pops_generate_and_the_headers_journey_act(world, monkeypatch):
    import os
    from app import path_utils, static_html_generator
    opened = []
    monkeypatch.setattr(static_html_generator, "open_report",
                        lambda app_mode=False, file=None, item=None: opened.append(app_mode) or True)
    world.d.level.click()
    assert wait_until(world.d.pop.isVisible)
    world.d.generate.button.click()
    assert wait_until(lambda: world.controller.called("controller.request"))
    results = path_utils.get_user_file("results")
    os.makedirs(results, exist_ok=True)
    with open(os.path.join(results, shell.JOURNEY_FILE), "w", encoding="utf-8") as f:
        f.write("<html></html>")
    world.start()
    assert wait_until(lambda: not world.d.journey_button.isHidden())     # a9.1: the header's, the one way in
    world.d.journey_button.click()
    assert wait_until(lambda: opened)


def test_the_pop_shows_the_band_and_automatics_state(world):
    world.services.settings.set({"logic.selection.band": "rare"}, now=True)
    world.start()
    assert wait_until(lambda: world.d.level.text() == "Rare")
    assert world.d.pop.slider.value() == "rare" and not world.d.pop.auto_toggle.value()     # W3.1b: the slider
    assert world.d.level.toolTip().startswith(strings.BAR_LEVEL_TIP.format(band="Rare"))


def automation_off(win):
    """D29 off, as its read on a worker would say (a read still on its way is dropped: `_d29_read`): the stale mark
    and Generate's glow ask for a press only then (FRICTION-WINDOW L2)."""
    win._d29_asked += 1
    win._d29 = False


def test_the_level_mark_follows_generate_and_the_journey(world):
    level = world.d.level
    automation_off(world.win)
    world.controller.push(state=G.STALE)
    assert wait_until(lambda: level.mark == "stale")
    assert strings.LEVEL_MARKS["stale"] in level.toolTip()
    accent = theme.colours()["accent"]
    assert count(rgb_array(level.grab()), accent, 12) > 0
    world.controller.push(state=G.FAILED, message="Generate stopped (exit code 1).")
    assert wait_until(lambda: level.mark == "failed")
    assert count(rgb_array(level.grab()), theme.STATUS["warn"], 12) > 0          # amber when failed
    world.controller.push(state=G.CURRENT)
    assert wait_until(lambda: level.mark is None)
    _journey_on_disk()                                   # the mark shows only beside a journey (Fresh-U row 16)
    world.win._check_journey()
    world.win._poll.stop()
    world.status.providers["journey"] = lambda: True
    world.status.refresh_soon("journey")
    assert wait_until(lambda: level.mark == "journey")
    assert strings.LEVEL_MARKS["journey"] in level.toolTip()


@pytest.mark.parametrize("on", [True, False])
def test_an_out_of_date_list_is_a_calm_soon_while_it_generates_by_itself(world, on):
    """FRICTION-WINDOW L2 (Sonic 12-18: "things happen by themselves"): with D29 on, the journey keeper Generates by
    itself seconds after a move, an arrival or a sync — so the button never glows "out of date · Click" for work already
    lined up, and the ▾ carries no stale mark; off, both ask for the press as before. Switching it repaints at once."""
    level, button = world.d.level, world.d.generate.button
    if not on:
        automation_off(world.win)
    world.controller.push(state=G.STALE)
    want = ("idle", strings.GENERATE_SOON, strings.GENERATE_SOON_TIP, None) if on else \
        ("stale", strings.GENERATE, strings.GENERATE_STALE_TIP, "stale")
    assert wait_until(lambda: (button.property("look"), button.text(), button.toolTip(), level.mark) == want)
    assert button.isEnabled(), "a press still runs it now"
    if on:
        world.win._d29_read((world.win._d29_asked, False))     # the switch turned off: the glow comes back
        assert (button.property("look"), level.mark) == ("stale", "stale")
    button.click()
    assert wait_until(lambda: world.controller.called("controller.request"))


def test_a_list_says_soon_only_while_a_generate_is_really_on_its_way(world, monkeypatch):
    """GENERATE-OWES: with D29 on the button said *soon* for every out of date list, and nothing came for a changed
    setting, a run stopped by hand or words Anki brought in while their own switch is off. Now it asks what is coming,
    at a state and at the poll, and paints only on a change."""
    from types import SimpleNamespace
    world.win._poll.stop()
    coming, words = [True], SimpleNamespace(pending=False)
    monkeypatch.setattr(world.services, "replan", SimpleNamespace(generate_coming=lambda: coming[0],
                                                                  list_owed=lambda: None), raising=False)
    monkeypatch.setattr(world.services.automation, "generate", words, raising=False)
    level, generate = world.d.level, world.d.generate
    world.win._d29_read((world.win._d29_asked, True))
    world.controller.push(state=G.STALE)
    look = lambda: (generate.button.text(), generate.button.property("look"), level.mark)  # noqa: E731
    soon, press = (strings.GENERATE_SOON, "idle", None), (strings.GENERATE, "stale", "stale")
    assert wait_until(lambda: look() == soon)
    coming[0] = False                                       # the last look found nothing it may run
    world.win._poll_status()
    assert look() == press
    painted = generate.paints, world.d.paints.get(level, 0)
    for _ in range(3):
        world.win._poll_status()
    assert (generate.paints, world.d.paints.get(level, 0)) == painted, "a poll that finds the same paints nothing"
    words.pending = world.win.language                      # Anki's words, their switch on: their own Generate waits
    world.win._poll_status()
    assert look() == soon
    words.pending = "zh" if world.win.language == "ja" else "ja"
    world.win._poll_status()
    assert look() == press, "the other language's words bring nothing here"
    coming[0] = True
    world.win._d29_read((world.win._d29_asked, False))
    world.win._poll_status()
    assert look() == press, "the automation off promises nothing"


# --- laptop fixes: the journey opens only when asked (*Journey ↗* beside the level ▾) -------------------------------- #
def _journey_on_disk():
    import os
    from app import path_utils
    results = path_utils.get_user_file("results")
    os.makedirs(results, exist_ok=True)
    with open(os.path.join(results, shell.JOURNEY_FILE), "w", encoding="utf-8") as f:
        f.write("<html><title>ひとり・で・ぽっぷ！</title></html>")


def test_the_journey_button_sits_beside_the_level_and_opens_the_journey_once_per_click(world, monkeypatch):
    """Sonic (laptop try): "there should be a button by auto right now to open the journey". The header's *Journey ↗*
    stands right of the level ▾, in the header's button look, with a tooltip, an accessible name and a Tab stop; it
    shows once a journey is on disk (a button that would do nothing isn't shown). One click opens one journey; a click
    while that one is still opening adds none."""
    import threading
    from PyQt6.QtWidgets import QToolButton
    b, level = world.d.journey_button, world.d.level
    row = world.win.header.layout()
    assert isinstance(b, QToolButton) and b.parent() is world.win.header
    assert row.indexOf(b) == row.indexOf(level) + 1 and row.indexOf(b) < row.indexOf(world.win.add_stone)
    assert b.isHidden()                                             # no journey yet: nothing to open
    gate, calls = threading.Event(), []

    def opener():
        calls.append(threading.current_thread() is threading.main_thread())
        gate.wait(5)
        return True
    monkeypatch.setattr(world.services, "open_journey", opener)
    _journey_on_disk()
    world.start()
    assert wait_until(lambda: not b.isHidden())
    assert b.text() == strings.HEADER_JOURNEY and b.toolTip() == strings.JOURNEY_TIP
    assert b.accessibleName() == strings.HEADER_JOURNEY_NAME and b.focusPolicy() == Qt.FocusPolicy.TabFocus
    b.click()
    assert wait_until(lambda: calls == [False])                     # opened on a worker
    b.click()                                                       # while the first still opens: not a second
    _settle()
    assert calls == [False]
    gate.set()
    assert wait_until(lambda: not world.win.presses.find("journey:open").live())   # its press ended
    b.click()
    assert wait_until(lambda: len(calls) == 2)                      # the next click opens it again


def test_no_journey_opens_by_itself_at_start_after_a_generate_or_a_level_change(world, monkeypatch):
    """Sonic (laptop try): "the journey should never automatically pop up anymore. It pops up after the first one on
    load". Nothing in the window opens it by itself: not the start, not a Generate ending, not a level change — and
    the runs the window asks for (the setup wizard's first Generate, the button's) write it with `--no-open`."""
    import webbrowser
    from app import static_html_generator
    from app.services import setup_wizard
    from app.services.generate import GenerateController
    opened = []
    monkeypatch.setattr(static_html_generator, "open_report",
                        lambda app_mode=False, file=None, item=None: opened.append("report") or True)
    monkeypatch.setattr(webbrowser, "open", lambda url, *a, **k: opened.append(url))
    monkeypatch.setattr(world.services, "open_journey", lambda *file: opened.append("window") or True)
    _journey_on_disk()
    world.start()                                                   # the start
    assert wait_until(lambda: not world.d.journey_button.isHidden())
    world.controller.push(state=G.RUNNING, step="Counting words", done=1, total=2)
    world.controller.push(state=G.CURRENT)                          # a Generate ended (the first load's too)
    world.d.pop.picked.emit("rare")                                 # a level change
    assert wait_until(lambda: world.services.settings.get().get("logic", {}).get("selection", {}).get("band")
                      == "rare")
    _settle(40)
    assert opened == []
    argvs = []

    class Capturing(GenerateController):
        def request(self, *args, **kw):
            def launcher(run):
                argvs.append(list(run.argv))
                raise OSError("stand-in: the argv is all this test reads")
            kw.setdefault("launcher", launcher)
            return super().request(*args, **kw)
    monkeypatch.setattr(world.services, "controller", Capturing(JobRegistry(), settle=0))
    assert setup_wizard.generate(world.services)                    # the setup wizard's first Generate
    world.d.generate.button.click()                                 # the button's
    assert wait_until(lambda: len(argvs) == 2, 10)
    assert all("--no-open" in argv for argv in argvs)
    assert opened == []


# --- the vein -------------------------------------------------------------------------------------------------------- #
def test_the_vein_sits_under_the_current_tab(window):
    vein, tab = window.vein, window.tab_buttons["current"]
    assert (vein.left, vein.right) == vein.span(tab)
    assert vein.y() + vein.height() == window.findChild(QWidget, "tabbar").height()


def test_the_vein_travels_on_its_springs_reaches_the_tab_and_stops_the_clock(window, test_clock):
    vein = window.vein
    start = (vein.left, vein.right)
    target = vein.span(window.tab_buttons["finished"])
    window.show_tab("finished")
    assert window.pages.currentWidget() is window.page_widgets["finished"]      # the page is there at once
    assert vein.moving()
    test_clock.advance(32)
    lead = (vein.right - start[1]) / (target[1] - start[1])                   # rightwards: the right end leads
    tail = (vein.left - start[0]) / (target[0] - start[0])
    assert 0 < tail < lead < 1
    widest = 0
    for _ in range(100):
        test_clock.advance(16)
        assert vein.right <= target[1] + 1e-6 and vein.left <= target[0] + 1e-6  # never past
        widest = max(widest, vein.right - vein.left)
        if not vein.moving():
            break
    assert (vein.left, vein.right) == target and not vein.moving()
    assert not any(isinstance(a, motion.Spring) for a in test_clock.active)   # at rest: off the clock


def test_under_reduced_motion_the_vein_jumps(window, test_clock):
    test_clock.mode.set_setting("reduced")
    window.show_tab("finished")
    assert (window.vein.left, window.vein.right) == window.vein.span(window.tab_buttons["finished"])
    assert not window.vein.moving()


def test_the_vein_takes_a_fixed_set_of_shapes_cached_per_width(qapp):
    frame._VEINS.clear()
    a = frame.vein_picture(0, 60, 1.0)
    assert frame.vein_picture(0, 60, 1.0) is a                       # cached
    assert frame.vein_picture(1, 60, 1.0) is not a                   # another seed, another shape
    assert frame.vein_points(3, 100) == frame.vein_points(3, 100)    # seeded: the same shape every time
    top, bottom, nodes = frame.vein_points(3, 100)
    assert top[0].y() == pytest.approx(bottom[0].y()) and top[-1].y() == pytest.approx(bottom[-1].y())  # tapered
    assert len(nodes) == 3


def test_a_tab_switch_repaints_the_tab_bar_and_the_page_only(window):
    spy = Paints(window.header, window.footer, window.edge_top, window.progress, window.anki_mark, window.known)
    _settle()
    spy.reset()
    window.show_tab("finished")
    _settle()
    assert all(n == 0 for n in spy.seen.values()), spy.seen


def test_no_frame_part_repaints_on_window_activation(window):
    parts = (window.header, window.footer, window.edge_top, window.progress, window.vein, window.anki_mark,
             window.known)
    spy = Paints(*parts)
    _settle()
    spy.reset()
    for w in parts:
        QApplication.sendEvent(w, QEvent(QEvent.Type.WindowDeactivate))
        QApplication.sendEvent(w, QEvent(QEvent.Type.WindowActivate))
    _settle()
    assert all(n == 0 for n in spy.seen.values()), spy.seen


# --- the footer's corner ---------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("key, lit", [("syncing", True), ("synced", True), ("anki-closed", False), ("failed", False),
                                      ("off", False), (None, False)])
def test_the_emerald_is_lit_only_while_anki_answers(key, lit):
    assert frame.emerald_lit(key) is lit


def test_every_anki_light_state_is_named_lit_or_unlit():
    """ANKI-GEM: the light's states are `strings.BAR_ANKI`'s keys (+ None: no sync word, the mark shown for the AnkiWeb
    words or the cards waiting). A new state must be placed here — lit or unlit — before it can ship."""
    assert set(strings.BAR_ANKI) == {"syncing", "synced", "anki-closed", "failed", "off"}


def _gem_shot(mark, dpr=1.0):
    """The mark painted on the footer's ground at `dpr` (Windows' 100–200 %) -> (the gem's slot as an RGB array, the
    slot's left edge and the text's left edge in device px). Rendered by hand: the same at any desktop's scale."""
    import math
    from PyQt6.QtGui import QImage
    from PyQt6.QtWidgets import QWidget as W
    f = theme.text_factor(frame.style.current()[1])
    img = QImage(math.ceil(mark.width() * dpr), math.ceil(mark.height() * dpr), QImage.Format.Format_RGB32)
    img.setDevicePixelRatio(dpr)
    img.fill(rows.c("frame"))
    mark.render(img, QPoint(), flags=W.RenderFlag.DrawChildren)
    left = round(9 * f) * dpr
    text = (round(9 * f) + frame.F["emerald"] + round(6 * f)) * dpr
    return rgb_array(img)[:, :int(text)], int(left), int(text)


def _gem_box(arr, at_least=10):
    """The box (top, bottom, left, right) of the pixels at least `at_least` (summed channels) off the footer's ground."""
    import numpy as np
    from tests.qt.pixels import rgb
    off = np.abs(arr.astype(np.int16) - rgb(rows.c("frame").name())).sum(axis=2) >= at_least
    ys, xs = np.nonzero(off)
    return (int(ys.min()), int(ys.max()), int(xs.min()), int(xs.max())) if len(ys) else None


def _gem_mask(arr, at_least=12):
    import numpy as np
    from tests.qt.pixels import rgb
    return np.abs(arr.astype(np.int16) - rgb(rows.c("frame").name())).sum(axis=2) >= at_least


def _above_ground(arr):
    """How far the picture stands off the footer's ground, summed over its pixels and channels."""
    import numpy as np
    from tests.qt.pixels import rgb
    return int(np.abs(arr.astype(np.int16) - rgb(rows.c("frame").name())).sum())


def _lit_pixels(arr):
    """Pixels of the emerald's own light or base (a lit gem has many; an unlit one none)."""
    return count(arr, theme.GEM["emerald"][1], 8) + count(arr, theme.GEM["emerald"][0], 8)


def test_the_emerald_is_the_milestones_cut_gem_never_a_second_drawing():
    """Sonic 12-19: the footer's Anki light is the app's own gem — the cut stone the journey's and Stats' milestones
    draw (`stone_shapes.stone_ops("cut", …)`), in the emerald; one recipe, made once."""
    from app import stone_shapes
    ops, cx, cy, height = frame.anki_gem()
    assert ops == tuple(stone_shapes.stone_ops("cut", "emerald", frame.ANKI_GEM_SEED))
    assert frame.anki_gem()[0] is ops and height > 0                    # made once, not per paint
    unlit, ucx, ucy, uheight = frame.anki_gem(lit=False)
    assert frame.anki_gem(lit=False)[0] is unlit
    assert {op[0] for op in ops} <= {"fill", "line"}                    # the kit's cut stone: colour at [2]
    assert [op[1] for op in unlit] == [op[1] for op in ops]              # the same faces where they were ...
    assert [op[3:] for op in unlit] == [op[3:] for op in ops] and (ucx, ucy, uheight) == (cx, cy, height)
    for a, b in zip(ops, unlit):                                         # ... each one dimmer, and green
        assert sum(b[2]) < sum(a[2]) and b[2][1] >= max(b[2][0], b[2][2])


def test_the_preview_ruby_is_the_same_gem_recipe_in_ruby_with_its_own_six_sided_cut():
    """CARD-BUILD (Sonic 12-19, CARD-PICK 3–5): the preview's red gem is the Anki gem's own recipe (`frame.gem`, one
    drawer: colour and cut its arguments), in the kit's ruby (`theme.GEM`, no new colour) and its own cut — six-sided
    like the Anki gem, but another shape, so in grey (colour-blind red / green) the two still differ."""
    from app import stone_shapes
    ops, _cx, _cy, height = frame.preview_gem()
    assert ops == tuple(stone_shapes.stone_ops("cut", "ruby", frame.PREVIEW_GEM_SEED)) and height > 0
    assert frame.preview_gem()[0] is ops                                  # made once, not per paint
    assert frame.anki_gem()[0] is frame.gem("emerald", frame.ANKI_GEM_SEED)[0]   # the Anki gem: the same function
    outline = [op[1] for op in ops if op[0] == "line"][0]
    anki_outline = [op[1] for op in frame.anki_gem()[0] if op[0] == "line"][0]
    assert len(outline) == len(anki_outline) == 6                         # six-sided, both
    assert frame.PREVIEW_GEM_SEED != frame.ANKI_GEM_SEED and outline != anki_outline   # ... never the same shape
    rubies = {theme.parse(c)[:3] for c in theme.GEM["ruby"]}
    assert any(tuple(op[2]) in rubies for op in ops)                      # the kit's ruby itself
    unlit = frame.gem("ruby", frame.PREVIEW_GEM_SEED, lit=False)[0]       # (the rule kept for any kind: toward its
    for a, b in zip(ops, unlit):                                          # own base, never green or grey)
        assert sum(b[2]) < sum(a[2]) and b[2][0] >= max(b[2][1], b[2][2])


def test_the_footer_emerald_and_the_header_ruby_are_drawn_by_one_function(qapp, monkeypatch):
    """One gem drawer, never a second: the footer's Anki mark and the header's preview mark both paint through
    `frame.paint_gem`, each with its own gem (`anki_gem` lit / unlit, `preview_gem`)."""
    drawn = []
    real = frame.paint_gem
    monkeypatch.setattr(frame, "paint_gem", lambda p, x, mid, d, made: (drawn.append(made), real(p, x, mid, d, made)))
    mark, gem = frame.AnkiMark(), frame.PreviewGem("2", "3.0.29.2")
    mark.show_state("synced", strings.BAR_ANKI["synced"], strings.BAR_ANKI_TIP["synced"])
    for w in (mark, gem):
        w.resize(w.sizeHint())
        w.grab()
    assert frame.anki_gem(True) in drawn and frame.preview_gem() in drawn and len(drawn) == 2


def test_the_preview_gem_paints_the_ruby_and_its_number_and_hovers_todays_words_without_the_fire(qapp):
    """The mark: the ruby, then `.N` (the preview's own number), in the gem's slot on the frame's ground; its hover
    says *Preview v<version>: ahead of the next release* and the ✦'s line — today's words, the 🔥 gone (Q6: the
    toast and the Settings line say *Preview* in words too); a screen reader hears *Preview .N*."""
    from PyQt6.QtGui import QImage
    gem = frame.PreviewGem("12", "3.0.29.12")
    gem.resize(gem.sizeHint())
    img = QImage(gem.width(), gem.height(), QImage.Format.Format_RGB32)
    img.fill(rows.c("frame"))
    gem.render(img, QPoint(), flags=QWidget.RenderFlag.DrawChildren)
    arr = rgb_array(img)
    d = frame.F["emerald"]
    slot, after = arr[:, :d], arr[:, d + 2:]
    assert count(slot, theme.GEM["ruby"][1], 12) + count(slot, theme.GEM["ruby"][0], 12) > 5     # red, in its slot
    assert _lit_pixels(arr) == 0                                          # never the emerald
    assert _gem_mask(after).sum() > 0                                     # the number, right of the gem
    assert gem.width() >= d + rows.TEXT.metrics("chip").horizontalAdvance(".12")
    assert gem.text() == ".12" and gem.accessibleName() == "Preview .12"
    assert gem.toolTip() == "Preview v3.0.29.12: ahead of the next release.\n• What's new: the ✦."
    from app.qt import settings_strings
    from app.services import updates
    for said in (gem.toolTip(), strings.PREVIEW_UPDATED, strings.PREVIEW_GEM, settings_strings.UPDATE_CHECK_LINES["quiet"],
                 updates.PREVIEW_LINE):
        assert "🔥" not in said
    assert strings.PREVIEW_UPDATED.format(n="3").startswith("Preview .3")
    assert settings_strings.UPDATE_CHECK_LINES["quiet"].startswith("Preview") and updates.PREVIEW_LINE.startswith("Preview")


@pytest.mark.parametrize("key, waiting, ankiweb", [("syncing", None, ""), ("synced", None, ""),
                                                   ("synced", 3, ""), ("anki-closed", None, ""),
                                                   ("failed", None, ""), ("off", None, ""), ("off", 3, ""),
                                                   (None, None, "AnkiWeb: syncing in 45 s"), (None, 12, "")])
def test_each_light_state_paints_the_gem_lit_or_the_same_gem_unlit(window, key, waiting, ankiweb):
    """Every state the light has maps to one of two: the cut emerald lit (syncing, synced: Anki answers) or the same
    gem unlit (closed, failed, off, and no sync word at all while the mark shows the AnkiWeb words or the cards
    waiting). The hover says which, as before; the gem stands in its slot either way."""
    mark = window.anki_mark
    mark.set_waiting(waiting)
    mark.set_ankiweb(ankiweb)
    mark.show_state(key, strings.BAR_ANKI[key] if key else "", strings.BAR_ANKI_TIP[key] if key else "")
    _settle()
    assert not mark.isHidden() and mark.lit is frame.emerald_lit(key)
    arr, _left, _text = _gem_shot(mark)
    assert _gem_box(arr) is not None                                  # the gem is there, lit or not
    if mark.lit:
        assert _lit_pixels(arr) > 10
    else:
        assert _lit_pixels(arr) == 0
        assert int(arr.max()) < 140                                   # dim: no bright facet left
    if key:
        assert strings.BAR_ANKI[key] in mark.toolTip() and strings.BAR_ANKI_TIP[key][:20] in mark.toolTip()


def test_the_unlit_emerald_is_the_lit_one_dimmed_and_a_change_repaints_once(window):
    """Unlit is the same gem (its outline where the lit one's is), only dim — never a dark circle or another stone.
    The same state again repaints nothing."""
    mark = window.anki_mark
    mark.show_state("synced", strings.BAR_ANKI["synced"], strings.BAR_ANKI_TIP["synced"])
    _settle()
    lit, _l, _t = _gem_shot(mark)
    painted = mark.paints
    assert mark.show_state("anki-closed", strings.BAR_ANKI["anki-closed"], strings.BAR_ANKI_TIP["anki-closed"])
    assert mark.paints == painted + 1                                # a change: one repaint
    _settle()
    unlit, _l, _t = _gem_shot(mark)
    a, b = _gem_box(lit, 12), _gem_box(unlit, 12)
    assert a is not None and b is not None and all(abs(x - y) <= 1 for x, y in zip(a, b))       # one outline
    assert _above_ground(lit) > 2.5 * _above_ground(unlit) > 0                               # dim, never gone
    assert lit[:, :, 1].max() > 180 and unlit[:, :, 1].max() < 120                         # lit up vs not
    gem = unlit[_gem_mask(unlit)].astype(int).mean(axis=0)                                  # unlit is still green:
    assert gem[1] > gem[0] + 8 and gem[1] > gem[2] + 4                                     # never a grey stone
    assert strings.BAR_ANKI["anki-closed"] in mark.toolTip() and strings.BAR_ANKI_TIP["anki-closed"] in mark.toolTip()
    painted = mark.paints
    assert not mark.show_state("anki-closed", strings.BAR_ANKI["anki-closed"], strings.BAR_ANKI_TIP["anki-closed"])
    assert mark.paints == painted                                    # the same state: not repainted


@pytest.mark.parametrize("dpr", [1.0, 1.25, 1.5, 2.0])
def test_the_emerald_keeps_its_size_and_place_at_100_to_200_percent(window, dpr):
    """At Windows' 100–200 % the gem is `emerald` px high (× the scale, within a device px or two), inside the
    footer's height, centred in its slot and clear of *Anki* — drawn at the scale, never a stretched picture, so
    full-strength emerald pixels are there at every scale."""
    mark = window.anki_mark
    mark.set_waiting(None)
    mark.set_ankiweb("")
    mark.show_state("synced", strings.BAR_ANKI["synced"], strings.BAR_ANKI_TIP["synced"])
    _settle()
    arr, left, text = _gem_shot(mark, dpr)
    top, bottom, x0, x1 = _gem_box(arr, 40)
    assert abs((bottom - top + 1) - frame.F["emerald"] * dpr) <= 2
    assert top >= 1 and bottom <= arr.shape[0] - 2                   # inside the footer's height
    assert x0 >= left and x1 < text                                   # in its slot, clear of the words
    assert abs((x0 + x1 + 1) / 2 - (left + frame.F["emerald"] * dpr / 2)) <= 1.5      # centred in it
    assert count(arr, theme.GEM["emerald"][1], 8) >= 6 * dpr * dpr


def test_the_known_corner_and_its_milestone_hairline(window):
    assert frame.milestone(12345) == (12500, pytest.approx(2345 / 2500))
    assert frame.milestone(0) == (2500, 0.0) and frame.milestone(2500) == (5000, 0.0)
    k = window.known
    assert k.set_known(12345, strings.BAR_KNOWN_TIP)
    _settle()
    assert k.text() == "12,345 known" and not k.isHidden()
    assert "155 to 12,500" in k.toolTip() and k.toolTip().startswith(strings.BAR_KNOWN_TIP)
    arr = rgb_array(k.grab())
    assert count(arr, theme.FRAME_COLOURS["known-ink"], 40) > 0                 # the number, large and dim
    assert not k.set_known(12345, strings.BAR_KNOWN_TIP)                         # unchanged: no repaint
    assert k.set_known(None) and k.isHidden()
    # a button names itself and says what a click does before a count is read too (the wiring check)
    assert k.accessibleName() == strings.FOOT_KNOWN_NAME and k.toolTip().startswith(strings.FOOT_KNOWN_NAME)


def test_the_known_corner_is_a_button_that_asks_for_a_sync_and_says_so(window):
    """Q30: the count clicks (the hand's cursor, one Tab stop like the bar's buttons, Space / Enter); its hover ends
    "Click to sync now", and says a sync is running while one runs. AD-7 / IK-7: a button as the level ▾ is (a screen
    reader hears a button, its name the count), its description what a click does on the road shown."""
    from PyQt6.QtWidgets import QAbstractButton
    k = window.known
    k.set_road("anki")
    k.set_known(12345, strings.BAR_KNOWN_TIP)
    _settle()
    assert isinstance(k, QAbstractButton) and issubclass(frame.LevelButton, QAbstractButton)
    assert k.accessibleName() == "12,345 known" and k.accessibleDescription() == strings.FOOT_KNOWN_CLICK
    asked = []
    k.clicked.connect(lambda: asked.append(True))
    assert k.cursor().shape() == Qt.CursorShape.PointingHandCursor
    assert k.focusPolicy() == Qt.FocusPolicy.TabFocus
    assert k.toolTip().endswith(strings.FOOT_KNOWN_CLICK) and "155 to 12,500" in k.toolTip()
    QTest.mouseClick(k, Qt.MouseButton.LeftButton)
    assert asked == [True]
    k.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(k, Qt.Key.Key_Space)
    QTest.keyClick(k, Qt.Key.Key_Return)
    assert asked == [True] * 3
    assert k.set_syncing(True) and k.toolTip().endswith(strings.FOOT_KNOWN_SYNCING)
    assert not k.set_syncing(True)
    assert k.set_known(12346, strings.BAR_KNOWN_TIP) and k.toolTip().endswith(strings.FOOT_KNOWN_SYNCING)
    assert k.set_syncing(False) and k.toolTip().endswith(strings.FOOT_KNOWN_CLICK)
    assert k.set_road("import") and k.toolTip().endswith(strings.FOOT_KNOWN_CLICK_ANKI)        # no decks yet
    assert k.accessibleDescription() == strings.FOOT_KNOWN_CLICK_ANKI and not k.set_road("import")
    assert k.set_syncing(True) and k.accessibleDescription() == strings.FOOT_KNOWN_SYNCING     # running: either road
    k.set_syncing(False)
    k.set_road("anki")


# --- the Goal dock ---------------------------------------------------------------------------------------------------- #
def test_the_hand_holds_at_most_nine_covers_turned_from_minus_eight_to_eight():
    assert frame.hand_angles(12) == [-8, -6, -4, -2, 0, 2, 4, 6, 8]
    assert frame.hand_angles(3) == [-8, -6, -4]


def test_the_dock_greys_its_hand_once_and_blits_its_picture(dock):
    dock.repaint()
    assert dock.pictures == 1 and dock.hands == 1
    dock.repaint()
    assert dock.pictures == 1                                        # a repaint blits
    dock.parentWidget().resize(1000, 120)
    _settle()
    dock.repaint()
    assert dock.pictures == 2 and dock.hands == 1                    # a new width: the hand is not greyed again
    hand, room = dock._hand
    cw, ch = theme.FRAME["dock-cover"]
    step = cw - theme.FRAME["dock-cover-overlap"]
    assert hand.width() == pytest.approx(step * 8 + cw + 2 * room, abs=1)   # nine covers, not twelve
    img = hand.toImage()
    greys = [img.pixelColor(x, y) for x in range(0, img.width(), 3) for y in range(0, img.height(), 3)]
    opaque = [c for c in greys if c.alpha() > 250]
    assert opaque and all(abs(c.red() - c.green()) <= 3 and abs(c.green() - c.blue()) <= 3 for c in opaque)


def _bar_as_one_picture(dock, dpr):
    """The bar as it was drawn before Mado-SP (8bdaaccd's `_bar_picture`, kept here): one painter, base and line."""
    import math
    from PyQt6.QtCore import QRectF
    from PyQt6.QtGui import QPainter, QPainterPath, QPixmap
    from app.qt import shadow
    F = theme.FRAME
    pix = QPixmap(max(1, math.ceil(dock.width() * dpr)), max(1, math.ceil(dock.height() * dpr)))
    pix.setDevicePixelRatio(dpr)
    pix.fill(rows.c("frame"))
    q = QPainter(pix)
    q.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    q.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    bar = dock.bar_rect()
    radius = F["goal-bar-radius"]
    shadow.paint(q, bar, "goal-bar")
    path = QPainterPath()
    path.addRoundedRect(bar, radius, radius)
    q.fillPath(path, rows.c("goal-bar"))
    q.save()
    q.setClipPath(path)
    q.setRenderHint(QPainter.RenderHint.Antialiasing, False)
    edge = max(1, round(dpr)) / dpr
    q.fillRect(QRectF(bar.left(), bar.top(), bar.width(), edge), rows.c("goal-bar-edge"))
    q.restore()
    mid = bar.center().y()
    x = bar.left() + 14
    rows.icon(q, "box", QRectF(x, mid - 8.5, 17, 17), rows.c("ink-dim"))
    x += 17 + 12
    w, _cut = rows.TEXT.draw(q, x, mid, strings.GOAL_NAME, "goal-label", 200, rows.c("ink"), dpr=dpr)
    x += w + 12
    if dock.goal.covers:
        hand, room = dock._hand_picture(dpr)
        q.setOpacity(F["dock-cover-alpha"])
        q.drawPixmap(QPointF(x - room, mid - hand.height() / dpr / 2), hand)
        q.setOpacity(1.0)
        x += hand.width() / dpr - 2 * room + 12
    rows.TEXT.draw(q, x, mid, dock.goal.line, "row-sub", bar.right() - x - 14, rows.c("ink-dim"), dpr=dpr)
    q.end()
    return pix


def test_a_new_count_for_goal_draws_its_line_over_the_kept_bar_the_same_picture_as_drawn_afresh(dock):
    # Mado-SP: a press that sends a show to Goal changes the bar's line alone (*N titles · N files*); the stone, its
    # shadow, the label and the hand are kept (`_bar_base`) and only the line is drawn again, on a copy — the picture
    # the same, pixel for pixel, as one drawn from nothing for that goal
    dock.repaint()
    bases, hands = dock.bases, dock.hands
    later = _goal(n=12, files=1234)._replace(line="12 titles · 1,234 files")
    assert dock.set_goal(later)
    dock.repaint()
    assert dock.pictures == 2 and dock.bases == bases and dock.hands == hands      # the line alone drawn again
    kept = dock._pix.toImage()
    assert kept == _bar_as_one_picture(dock, dock.devicePixelRatioF()).toImage()     # as one painter drew it before
    dock._base_key = dock._hand_key = None                                           # drawn afresh, the same goal
    dock._key = None
    dock.repaint()
    assert dock.bases == bases + 1 and dock._pix.toImage() == kept
    shorter = later._replace(files=9, line="12 titles · 9 files")      # a shorter line: nothing of the last one left
    assert dock.set_goal(shorter)
    dock.repaint()
    assert dock.bases == bases + 1                                      # (the base itself never drawn on)
    assert dock._pix.toImage() == _bar_as_one_picture(dock, dock.devicePixelRatioF()).toImage()
    fewer = later._replace(covers=later.covers[:3], line="3 titles · 40 files")
    assert dock.set_goal(fewer)                                                       # another hand: the base anew
    dock.repaint()
    assert dock.bases == bases + 2 and dock.hands == hands + 2
    assert dock.set_goal(None) is True
    dock.repaint()                                                                    # no goal: the frame alone
    assert dock._pix.toImage().pixelColor(dock.width() // 2, dock.height() // 2) == rows.c("frame")


def test_the_dock_paints_goals_bar_with_its_lift(dock):
    arr = rgb_array(dock.grab())
    c = theme.colours()
    assert count(arr, c["goal-bar"], 2) > 1000 and count(arr, c["frame"], 2) > 1000
    assert count(arr, c["goal-bar-edge"], 3) > 100                  # its lit top edge (L14)


def test_the_wells_api(dock):
    assert dock.well_at(dock.mapToGlobal(QPoint(dock.width() // 2, dock.height() // 2))) is None   # no drag: none
    dock.begin_drag("current")
    assert dock.wells == ("soon", "goal", "finished")
    for name, r in dock.well_rects().items():
        assert dock.well_at(dock.mapToGlobal(r.center().toPoint())) == name
    assert dock.well_at(dock.mapToGlobal(QPoint(2, 2))) is None
    dock.end_drag()
    assert dock.wells == ()
    dock.begin_drag("goal")
    assert dock.wells == ("soon", "finished")                       # never Goal's own well for a drag from Goal
    assert frame.wells_for("goal") == ("soon", "finished") and frame.wells_for("soon") == ("soon", "goal", "finished")


def test_a_hovered_well_lights_and_opens_its_slot_and_an_unlit_one_says_why(dock):
    dock.begin_drag("current")
    dock.hover("soon")
    assert dock.lit == "soon" and dock.slot_width("soon") == theme.FRAME["dock-cover"][0]
    assert dock.toolTip() == strings.WELL_TIPS["soon"]
    dock.set_unlit("finished", strings.WELL_UNLIT_SPLIT)
    dock.hover("finished")
    assert dock.lit is None and dock.slot_width("finished") == theme.FRAME["well-slot"]
    assert dock.slot_width("soon") == theme.FRAME["well-slot"]      # the last one closed again
    assert dock.toolTip() == strings.WELL_UNLIT_SPLIT and dock.unlit_tip("finished") == strings.WELL_UNLIT_SPLIT
    dock.end_drag()
    assert dock.unlit_tip("finished") is None                       # one drag's: lit again for the next


def test_the_slot_opens_on_its_spring(dock, test_clock):
    dock.begin_drag("current")
    test_clock.advance(400)
    dock.hover("goal")
    test_clock.advance(16)
    w = dock.slot_width("goal")
    assert theme.FRAME["well-slot"] < w < theme.FRAME["dock-cover"][0]
    peak = 0
    for _ in range(100):
        test_clock.advance(16)
        peak = max(peak, dock.slot_width("goal"))
    assert peak > theme.FRAME["dock-cover"][0]                      # ζ .5: it swings past a little, then settles
    assert dock.slot_width("goal") == theme.FRAME["dock-cover"][0]


def test_the_wells_rise_on_the_clock_and_jump_under_reduced_motion(dock, test_clock):
    dock.begin_drag("current")
    assert dock.rise == theme.MOTION["buckets-rise"]
    test_clock.advance(theme.MOTION["buckets"] / 2)
    assert 0 < dock.rise < theme.MOTION["buckets-rise"]
    test_clock.advance(theme.MOTION["buckets"])
    assert dock.rise == 0
    dock.end_drag()
    test_clock.advance(theme.MOTION["buckets"] + 16)
    assert dock.wells == ()
    test_clock.mode.set_setting("reduced")
    dock.begin_drag("current")
    assert dock.rise == 0 and dock.wells


def test_gap2_the_bars_new_count_and_name_come_at_the_drop_under_the_falling_wells(dock, test_clock):
    """Gap 2 (M4.1 P3): the bar's new count showed only once the wells had fallen (260 ms after the drop), its
    accessible name too. Now both come at the drop; the wells fall over the bar as a look only."""
    dock.begin_drag("current")
    test_clock.advance(theme.MOTION["buckets"] + 16)                 # risen
    dock.end_drag()                                                  # the drop: the wells begin to fall
    new = _goal(13, 140)
    dock.set_goal(new)                                               # the drop's numbers (drag.without → the shell)
    assert dock.wells                                                # still falling
    assert dock.accessibleName() == strings.GOAL_ACCESSIBLE.format(name=strings.GOAL_NAME, line=new.line)
    assert dock.toolTip() == new.tip
    test_clock.advance(theme.MOTION["buckets"] / 2)
    assert dock.wells and 0 < dock.rise < theme.MOTION["buckets-rise"]
    arr = rgb_array(dock.grab())
    assert dock._key[0] == frame._bar_of(new)                       # the bar drawn for the new count, mid-fall
    assert count(arr, theme.colours()["goal-bar"], 2) > 500          # and seen above the falling wells
    test_clock.advance(theme.MOTION["buckets"])
    assert dock.wells == () and dock.accessibleName().endswith(new.line)


def test_a_dock_hover_repaints_the_dock_only(qapp, dock):
    host = dock.parentWidget()
    other = QWidget(host)
    other.setGeometry(0, 0, host.width(), 40)
    other.show()
    dock.begin_drag("current")
    _settle()
    spy = Paints(host, other, dock)
    spy.reset()
    dock.hover("soon")
    _settle()
    assert spy.seen[dock] >= 1 and spy.seen[other] == 0 and spy.seen[host] == 0


def test_the_dock_takes_the_goal_the_strip_takes_from_the_readers_view(qapp):
    from tests.qt.test_current import open_on
    from tests.fixtures import window_seed
    seed = window_seed.build(files=window_seed.SMALL, language="ja")
    win, services = open_on(qapp, seed)
    try:
        page = win.page_widgets["current"]
        assert wait_until(lambda: win.dock.goal is not None)
        assert win.dock.goal == page.view_model.goal and page.isAncestorOf(win.dock)
        assert win.dock.isVisibleTo(win) and win.dock.toolTip() == page.view_model.goal.tip
        covers = frame.well_covers(page.view_model)
        assert covers["goal"] == tuple(page.view_model.goal.covers[-theme.FRAME["well-covers"]:])
        win.show_tab("finished")
        assert not win.dock.isVisible()                             # Current only (it lives in the Current page)
    finally:
        win.close()
        services.shutdown(0.5)


# --- W3.1a: the footer's quiet functions, the start path, the cover treatment --------------------------------------- #
def test_the_level_mark_shows_failed_over_stale_over_the_journey_all_at_once(world):
    """With the journey's sentences owed all along, a failed Generate is the amber mark, a stale one the accent mark,
    and only with Generate clean is the mark the journey's (a failure is never hidden behind the other two)."""
    level, win = world.d.level, world.win
    _journey_on_disk()                                   # the mark shows only beside a journey (Fresh-U row 16)
    win._check_journey()
    win._poll.stop()
    world.status.providers["journey"] = lambda: True
    world.status.refresh_soon("journey")
    assert wait_until(lambda: level.mark == "journey")
    world.controller.push(state=G.FAILED, message="Generate stopped (exit code 1).")
    assert wait_until(lambda: level.mark == "failed")
    arr = rgb_array(level.grab())
    assert count(arr, theme.STATUS["warn"], 12) > 0 and strings.LEVEL_MARKS["failed"] in level.toolTip()
    automation_off(world.win)
    world.controller.push(state=G.STALE)
    assert wait_until(lambda: level.mark == "stale")
    assert count(rgb_array(level.grab()), theme.STATUS["warn"], 12) == 0
    assert strings.LEVEL_MARKS["stale"] in level.toolTip() and strings.LEVEL_MARKS["journey"] not in level.toolTip()
    world.controller.push(state=G.CURRENT)
    assert wait_until(lambda: level.mark == "journey")


@pytest.mark.parametrize("sync, auto, key", [(None, False, "off"), ("syncing", True, "syncing"),
                                             ("synced", True, "synced"), ("anki-closed", True, "anki-closed"),
                                             ("failed", True, "failed")])
def test_each_anki_state_has_its_emerald_and_its_hover_says_which(world, sync, auto, key):
    """A failed, closed or switched-off Anki is the dark emerald; its hover says which, in the sync's own words."""
    from app.services import automation as A
    mark = world.d.anki
    world.services.settings.set({"anki_sync_auto": auto}, now=True)
    if sync is not None:
        world.automation.push(sync=sync, message="AnkiConnect didn't answer")
    assert wait_until(lambda: mark.key == key)
    assert mark.lit is (key in ("syncing", "synced")) and not mark.isHidden()
    _settle()
    assert (_lit_pixels(_gem_shot(mark)[0]) > 10) is mark.lit         # ANKI-GEM: the gem painted lit / unlit to match
    assert strings.BAR_ANKI[key] in mark.toolTip()
    tip = strings.BAR_ANKI_TIP[key]
    assert (tip.format(message="AnkiConnect didn't answer") if key == "failed" else tip) in mark.toolTip()
    assert mark.toolTip() and mark.accessibleName()


def test_the_covers_grey_is_lighter_for_a_generated_cover_than_for_real_art():
    assert frame.cover_grey(generated=False) == theme.FRAME["dock-cover-grey"] == 0.62     # the reference's, real art
    assert 0.85 <= frame.cover_grey(generated=True) <= 1.0                                # S4: lighter


def _hand_luminance(dock):
    """The mean luminance (0–255) of the hand's opaque pixels, greyed as the dock draws them."""
    import numpy as np
    dock._hand_key = None
    hand, _room = dock._hand_picture(1.0)
    img = hand.toImage()
    arr = rgb_array(img)
    alpha = np.array([[img.pixelColor(x, y).alpha() for x in range(img.width())] for y in range(img.height())])
    luma = 0.2126 * arr[..., 0] + 0.7152 * arr[..., 1] + 0.0722 * arr[..., 2]
    return float(luma[alpha > 250].mean())


HAND_FLOOR = 40          # 0–255: at the reference's .62 a generated hand measures ~32 (three black tiles); at .9, ~46


def test_a_generated_cover_in_the_hand_stays_above_the_luminance_floor(dock, monkeypatch):
    """S4: the generated covers are already dark gradients — greyed at the reference's .62 they read as black tiles,
    their characters gone. Greyed lighter, the hand stays above a floor; the floor is one the old value falls under."""
    assert _hand_luminance(dock) >= HAND_FLOOR
    monkeypatch.setattr(frame, "F", dict(theme.FRAME, **{"dock-cover-grey-generated": theme.FRAME["dock-cover-grey"]}))
    assert _hand_luminance(dock) < HAND_FLOOR                                  # the floor tells the two apart
