"""Settings' Tools, *What's taking space?* (`app/qt/settings_tools.py`'s `SpaceArea`; Settings revamp S15, Tools r2):
measured on a worker only after the page's first build turn and once Space shows, kept for the session; one line per
thing found, biggest first, with the total and the free space; *Remove* only through the owner's own remove, asked
first (AI voice: its row's own question; Covers: asked here), measured again once it ends; a tool with no remove opens
its panel; AI voice's panel foot says its size; the list's *Space* line says the total and brings it into view.

What a wrong answer would cost: gigabytes walked on the window's thread as Settings opens, a remove with no question,
a second delete path beside the owner's, a size still shown for what was removed, Space over a search's results."""
import os
import threading

import pytest

from PyQt6.QtWidgets import QApplication, QWidget

from app.qt import confirm
from app.qt import press as qpress
from app.qt import settings_tools as st
from app.qt import settings_tools_strings as T
from app.qt import strings
from app.services import tools_space
from tests.qt.conftest import wait_until
from tests.qt.test_settings_page import ALL_ON, every_door, make_page  # noqa: F401 (every_door: a fixture)

MEASURES_SPACE = True        # (tests/qt/conftest.py holds every other file's measure: here each test sets its own)
GB, MB = 1_000_000_000, 1_000_000
FOUND = tools_space.Space({"ai_voice": tools_space.Size(int(4.9 * GB), 31_208),
                           "covers": tools_space.Size(512 * MB, 1204), "anki_miner": tools_space.Size(140 * MB, 2310),
                           "hato": tools_space.Size(86 * MB, 412), "youtube": tools_space.Size(31 * MB, 1)},
                          212 * GB, 0.4)


@pytest.fixture(autouse=True)
def fresh():
    """Each test starts with no measure kept (the session's cache is a module's: another file's page may have kept
    one) and leaves none behind."""
    tools_space.forget()
    yield
    tools_space.forget()


@pytest.fixture
def measured(monkeypatch):
    """`tools_space.measure` answering `FOUND` (or what a test sets), each call's thread kept. Its line in the app's log
    is not written: a disk that kept that one write waiting past a test's 5 s kept the answer too (tests/FLAKES.md)."""
    calls, answer = [], {"space": FOUND}
    monkeypatch.setattr(st.applog, "log", lambda area, msg: None)

    def measure(settings, language=None, clock=None):
        calls.append(threading.current_thread())
        return answer["space"]
    monkeypatch.setattr(tools_space, "measure", measure)
    return calls, answer


def _tools(page):
    page.set_side("tools")
    page._finish_build_of("tools")
    QApplication.processEvents()
    return page.slabs["tools"]


def _shown(slab):
    return [t for t, line in slab.space.lines.items() if line.isVisibleTo(slab.space)]


def _in_order(slab):
    lines = [slab.space.box.itemAt(i).widget() for i in range(slab.space.box.count())]
    return [line.thing for line in lines if line is not None and not line.isHidden()]


# --- when it measures ----------------------------------------------------------------------------------------------- #
def test_nothing_is_measured_at_the_making_nor_on_the_settings_side_then_once_on_a_worker(qapp, measured):
    calls, _answer = measured
    page, _store = make_page(ALL_ON, "ja", wait=False)
    assert calls == []                                                   # the making measures nothing
    assert wait_until(lambda: page.built, 20)
    QApplication.processEvents()
    assert calls == [], "a page never on Tools walks no folder"
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    assert len(calls) == 1 and calls[0] is not threading.main_thread()
    page.set_side("settings")
    QApplication.processEvents()
    assert not slab.space.isVisibleTo(page)
    _tools(page)
    QApplication.processEvents()
    assert len(calls) == 1, "kept for the session: shown again, not measured again"
    page.close()


def test_a_second_page_of_the_library_shows_the_kept_measure_and_the_other_library_measures_its_own(qapp, measured):
    calls, _answer = measured
    page, _store = make_page(ALL_ON, "ja")
    assert wait_until(lambda: _tools(page).space.space is FOUND, 5)
    page.close()
    again, _store = make_page(ALL_ON, "ja")
    slab = _tools(again)
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    assert len(calls) == 1
    again.close()
    other, _store = make_page(ALL_ON, "zh")                  # (Covers are a library's: its own measure)
    slab = _tools(other)
    assert wait_until(lambda: len(calls) == 2 and slab.space.space is FOUND, 5)
    other.close()


# --- what it says ---------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_one_line_per_thing_biggest_first_with_the_total_and_the_free_space(qapp, measured, language):
    page, _store = make_page(ALL_ON, language)
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    assert slab.space.isVisibleTo(page)
    assert _in_order(slab) == ["ai_voice", "covers", "anki_miner", "hato", "youtube"]
    assert slab.space.total.text() == "5.7 GB" and slab.space.free.text() == T.SPACE_FREE.format(free="212 GB")
    covers = slab.space.lines["covers"]
    assert covers.size.text() == "512 MB" and covers.small.text() == "1,204"
    assert slab.space.lines["youtube"].small.text() == "its helper"
    assert slab.space.lines["ai_voice"].bar.share == 100 and 0 < slab.space.lines["youtube"].bar.share < 5
    assert [l.ruled for t, l in slab.space.lines.items() if t in _shown(slab)] == [False, True, True, True, True]
    # only an owner with a remove of its own offers *Remove*; the rest open their panel (the lead's ruling)
    assert {t for t, l in slab.space.lines.items() if l.action.text() == T.SPACE_REMOVE} == {"ai_voice", "covers",
                                                                                                   "line_sounds"}
    assert all(l.action.text() == T.SPACE_OPEN and l.action.toolTip() for t, l in slab.space.lines.items()
               if t in ("anki_miner", "hato", "youtube"))
    page.close()


def test_a_thing_not_on_this_computer_has_no_line_and_nothing_at_all_says_so(qapp, measured):
    calls, answer = measured
    answer["space"] = tools_space.Space({"covers": tools_space.Size(3 * MB, 12)}, None, 0.01)
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is answer["space"], 5)
    assert _shown(slab) == ["covers"] and slab.space.free.text() == "", "no free read: no words"
    assert not slab.space.lines["covers"].ruled
    answer["space"] = tools_space.Space({}, 212 * GB, 0.01)
    slab.measure_again()
    assert wait_until(lambda: slab.space.space is answer["space"], 5)
    assert _shown(slab) == [] and slab.space.none.isVisibleTo(page) and slab.space.total.text() == "0 B"
    page.close()


# --- AI voice not here: its install's dim line (the lead's ruling, S15) ------------------------------------------- #
NO_VOICE = tools_space.Space({k: v for k, v in FOUND.sizes.items() if k != "ai_voice"}, 212 * GB, 0.4,
                             (5 * GB, int(8.5 * GB)))


def _voice_module_found(monkeypatch):
    """The look finds the AI voice's module even where it isn't (GitHub's public checkout has no `modules/irodori`):
    its tile shows, as on a learner's computer."""
    from app.qt import settings_catalog as catalog
    found = catalog.installed_modules
    monkeypatch.setattr(catalog, "installed_modules", lambda: found() | {"modules.irodori"})


def test_ai_voice_not_installed_shows_its_install_dim_and_last_and_install_opens_its_panel(qapp, measured,
                                                                                           monkeypatch):
    """r2's *AI voice · + 5.0 GB · Install*: dim, a dashed bar, after the lines; a door to AI voice's own panel (its
    install is the one the learner starts there: no install here, nothing fetched)."""
    _voice_module_found(monkeypatch)
    calls, answer = measured
    answer["space"] = NO_VOICE
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is NO_VOICE, 5)
    line = slab.space.install
    assert line.isVisibleTo(page) and line.name.text() == "AI voice" and line.size.text() == "+ 5.0 GB"
    assert line.action.text() == T.SPACE_INSTALL and line.bar.dashed and line.ruled
    assert "5.0 GB" in line.action.toolTip() and "8.5 GB" in line.action.toolTip()
    assert not line.name.isEnabled() and not line.size.isEnabled(), "greyed: not on this computer"
    assert slab.space.total.text() == "769 MB", "not counted in what takes space"
    lines = [slab.space.box.itemAt(i).widget() for i in range(slab.space.box.count())]
    assert [w for w in lines if w is not None and not w.isHidden()][-1] is line, "last"
    line.action.click()
    QApplication.processEvents()
    assert slab.opened == "ai_voice" and slab.panels["ai_voice"].isVisibleTo(page)
    assert len(calls) == 1, "a door: nothing measured, nothing installed"
    page.close()


def test_the_empty_card_says_nothing_takes_space_only_while_no_install_line_stands(qapp, measured, monkeypatch):
    # why: the tile's look may answer after the measure (a fresh install: nothing measured yet) — the card said
    # *Nothing here* over the install line, or stood empty once the tile went (the review's finding)
    _voice_module_found(monkeypatch)
    _calls, answer = measured
    answer["space"] = tools_space.Space({}, 212 * GB, 0.1, (5 * GB, int(8.5 * GB)))
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is answer["space"], 5)
    area = slab.space
    area.offer_install(False)
    assert area.none.isVisibleTo(page) and not area.install.isVisibleTo(page)
    area.offer_install(True)
    assert area.install.isVisibleTo(page) and not area.none.isVisibleTo(page)
    page.close()


@pytest.mark.parametrize("language, space", [("ja", FOUND), ("zh", NO_VOICE),
                                             ("ja", NO_VOICE._replace(install=None))])
def test_no_install_line_when_the_voice_is_here_in_a_chinese_library_or_without_its_module(qapp, measured, language,
                                                                                            space, monkeypatch):
    _voice_module_found(monkeypatch)
    _calls, answer = measured
    answer["space"] = space
    page, _store = make_page(ALL_ON, language)
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is space, 5)
    assert not slab.space.install.isVisibleTo(page)
    page.close()


def test_ai_voice_s_panel_foot_says_its_size_once_space_has_measured_it(qapp, measured):
    page, _store = make_page(dict(ALL_ON, enable_irodori=True), "ja")
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    assert slab.panels["ai_voice"].foot_words.text() == T.FOOT["size"].format(value="4.9 GB")
    page.close()


def test_a_search_puts_space_aside_and_gives_it_back(qapp, measured):
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    page.search.edit.setText("hato")
    QApplication.processEvents()
    assert not slab.space.isVisibleTo(page)
    page.search.edit.setText("")
    QApplication.processEvents()
    assert slab.space.isVisibleTo(page)
    page.close()


def test_the_lists_space_line_says_the_total_and_brings_space_into_view(qapp, measured):
    page, _store = make_page(ALL_ON, "ja", size=(1100, 500))
    page.set_side("settings")
    line = page.tools_list.space_line
    line.click()                                                         # from the Settings side: Tools, then Space
    QApplication.processEvents()
    slab = page.slabs["tools"]
    assert page.side == "tools"
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    assert page.tools_list.answer_of("space") == "5.7 GB"
    bar = page.scroll.verticalScrollBar()
    assert wait_until(lambda: abs(bar.value() - min(bar.maximum(), page._y_in_body(slab.space) - st._px(14))) <= 2, 5)
    assert bar.value() > 0
    page.close()


# --- removing --------------------------------------------------------------------------------------------------------- #
def _answer(monkeypatch, yes):
    asked = []

    def ask(window, title, body, yes_words, yes_tip, **how):
        asked.append((title, body, yes_words, how))
        how["on_answer"](yes)
    monkeypatch.setattr(confirm, "ask", ask)
    return asked


def _owner_press(page, key):
    """An owner's remove pressed on the window (as `qpress.run` makes it): its press, live."""
    press = qpress.presses_of(page.shell).get(key)
    press.press()
    return press


def test_covers_remove_asks_first_and_no_removes_nothing(qapp, measured, monkeypatch):
    asked = _answer(monkeypatch, False)
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    removed = []
    monkeypatch.setattr(page.live, "remove_covers", lambda: removed.append(1))
    slab.space.lines["covers"].action.click()
    (title, body, yes_words, how), = asked
    assert title == T.COVERS_ASK and how["default_no"] and how["danger"]
    assert "this library" in body and "stay" in body, "what goes, and what stays"
    assert "512 MB" in body, "the size the line counted: what the remove frees (the lead's ruling)"
    assert removed == [], "No: nothing goes"
    page.close()


def test_covers_remove_yes_runs_their_own_remove_and_measures_again_once_it_ends(qapp, measured, monkeypatch):
    calls, answer = measured
    _answer(monkeypatch, True)
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    presses = []
    monkeypatch.setattr(page.live, "remove_covers",                    # the owner's: its press, live on a worker
                        lambda: presses.append(_owner_press(page, "settings:remove_downloaded_covers")))
    answer["space"] = tools_space.Space({k: v for k, v in FOUND.sizes.items() if k != "covers"}, 213 * GB, 0.2)
    slab.space.lines["covers"].action.click()
    QApplication.processEvents()
    assert len(presses) == 1 and len(calls) == 1, "measured again only once the remove has ended"
    presses[0].done()
    assert wait_until(lambda: slab.space.space is answer["space"], 5)
    assert len(calls) == 2 and "covers" not in _shown(slab)
    page.close()


def test_the_youtube_lines_sound_asks_first_then_goes_and_is_measured_again(qapp, measured, monkeypatch, tmp_path):
    """LINE-SOUND: No removes nothing; Yes removes every kept sound on a worker, and the card is measured again."""
    from app import line_sounds
    calls, answer = measured
    (tmp_path / "in.m4a").write_bytes(b"\0" * 900)
    kept = line_sounds.keep("ja", "dQw4w9WgXcQ", str(tmp_path / "in.m4a"))
    answer["space"] = tools_space.Space(dict(FOUND.sizes, line_sounds=tools_space.Size(1_200_000_000, 240)), 212 * GB, 0.2)
    asked = _answer(monkeypatch, False)
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    assert wait_until(lambda: "line_sounds" in _shown(slab), 5)
    slab.space.lines["line_sounds"].action.click()
    (title, body, _yes, how), = asked
    assert title == T.SOUNDS_ASK and "1.2 GB" in body and "stay" in body and how["default_no"] and how["danger"]
    QApplication.processEvents()
    assert os.path.exists(kept)
    _answer(monkeypatch, True)
    slab.space.lines["line_sounds"].action.click()
    assert wait_until(lambda: not os.path.exists(kept) and len(calls) == 2, 5)
    assert strings.SOUNDS_REMOVED in page.live.said
    page.close()


def test_a_remove_pressed_elsewhere_or_an_install_ending_measures_again(qapp, measured):
    # why: Space measured once a session would still show 4.9 GB after AI voice's own panel removed it, or no line
    # after the guide installed it (the review's finding 3)
    calls, answer = measured
    page, _store = make_page(dict(ALL_ON, enable_irodori=True), "ja")
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    other = _owner_press(page, "settings:somebody_else")
    other.done()
    QApplication.processEvents()
    assert len(calls) == 1, "another press: nothing measured"
    answer["space"] = tools_space.Space({k: v for k, v in FOUND.sizes.items() if k != "ai_voice"}, 217 * GB, 0.2)
    press = _owner_press(page, "irodori:remove")                        # AI voice's own row, in its panel
    press.failed("held")                                               # (a failed remove may still have freed some)
    assert wait_until(lambda: slab.space.space is answer["space"], 5)
    assert len(calls) == 2 and slab.panels["ai_voice"].foot_words.text() == ""
    answer["space"] = FOUND                    # (the voice's setup phases as its job says them; no module needed here)
    slab._voice_setup({"phase": "installing"}, "installing")
    assert len(calls) == 2
    slab._voice_setup({"phase": "done"}, "installing")                 # the guide's install ended
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    assert len(calls) == 3
    page.close()


def test_a_remove_clears_the_old_lines_at_once_and_an_older_answer_paints_nothing(qapp, measured, monkeypatch):
    calls, answer = measured
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    started = []
    monkeypatch.setattr(st.bridge, "run_in_worker", lambda fn, *a, then=None, failed=None: started.append(then))
    slab.measure_again()
    assert slab.space.space is None and _shown(slab) == [] and slab.space.total.text() == T.SPACE_MEASURING
    assert page.tools_list.answer_of("space") == ""
    slab.measure_again()                                                # a second remove before the first answer
    late = tools_space.Space({"hato": tools_space.Size(86 * MB, 412)}, 1 * GB, 0.1)
    started[0](late)                                                    # the first ask's answer, late
    QApplication.processEvents()
    assert slab.space.space is None, "an older answer paints nothing"
    started[1](FOUND)
    assert slab.space.space is FOUND
    page.close()


def test_a_measure_that_fails_says_so_and_reads_again_next_time(qapp, monkeypatch):
    def broken(settings, clock=None):
        raise OSError("the drive went away")
    monkeypatch.setattr(tools_space, "measure", broken)
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    assert wait_until(lambda: slab.space.none.text() == T.SPACE_CANT and slab.space.none.isVisibleTo(page), 5)
    assert not slab.space_asked
    monkeypatch.setattr(tools_space, "measure", lambda settings, clock=None: FOUND)
    page.set_side("settings")
    _tools(page)
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    assert not slab.space.none.isVisibleTo(page)
    page.close()


def test_a_kept_measure_paints_after_the_pass_that_shows_space_never_inside_it(qapp, measured):
    # why: painted inside the page's own pass (a nested pause and refresh), a panel laid out at a stale width — another
    # file's Anki Miner link went red in company, never alone
    calls, _answer = measured
    tools_space.keep(FOUND, "ja")
    page, _store = make_page(ALL_ON, "ja")
    page.set_side("tools")
    page._finish_build_of("tools")
    slab = page.slabs["tools"]
    assert slab.space.space is None, "not inside the pass"
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    assert calls == []
    page.close()


@pytest.mark.parametrize("flipped", [True, False], ids=["as-its-switch-flips", "at-rest"])
def test_a_measure_landing_never_moves_the_open_panels_row_under_the_hand(qapp, every_door, monkeypatch, flipped):
    # why: Space's sizes come on a worker's answer while the learner may be at a switch in an open panel above it. Its
    # lines grew Space inside the page's pass, which (Space's boxes not watched) laid the page out again at the old
    # body height: YouTube's door row, its switch just flipped, squeezed 62 -> 49 px and painted so for a turn, then
    # sprang back, the shelf's tiles with it (L5f: in company only, as the real measure's timing fell; that row, the
    # preview's, retired in 3.0.28: YouTube's next switch stands in — the re-layout never needed the door). The answer
    # has no AI voice in it (its size moves a foot the pass watches, which hid the bug) and is delivered by hand, in the
    # same turn as the flip, the page scrolled to that row.
    from PyQt6.QtCore import QEvent, QObject, QPoint
    from app.qt import style
    from tests.qt.test_settings_page import change
    if style.current()[1] != "M":
        style.apply(QApplication.instance(), "night", "M", "ja")
    asks, real = [], st.bridge.run_in_worker

    def held(fn, *a, then=None, failed=None, **k):
        if fn is st.measure_space:
            asks.append(then)
            return None
        return real(fn, *a, then=then, failed=failed, **k)
    monkeypatch.setattr(st.bridge, "run_in_worker", held)
    # (1400 wide: the column takes Space's head at the test platform's wide font metrics)
    page, store = make_page(dict(ALL_ON, youtube_hear_auto=False), "ja", size=(1400, 500))
    st.open_tool(page, "youtube")
    for _ in range(3):
        QApplication.processEvents()
    slab, view = page.slabs["tools"], page.rows["youtube_hear_auto"]
    assert len(asks) == 1 and slab.space.space is None
    vp, bar = page.scroll.viewport(), page.scroll.verticalScrollBar()
    bar.setValue(view.mapTo(page.body, QPoint(0, 0)).y() - vp.height() // 2)
    QApplication.processEvents()
    assert bar.maximum() > 0 and view.isVisibleTo(page)  # (no room below to take Space's growth: the case that moved)

    def where():
        return view.mapTo(vp, QPoint(0, 0)), view.size(), bar.value()
    before, seen = where(), []

    class Watch(QObject):
        def eventFilter(self, obj, event):
            if event.type() in (QEvent.Type.Move, QEvent.Type.Resize, QEvent.Type.Paint):
                seen.append(where())
            return False
    watch = Watch()
    view.installEventFilter(watch)
    if flipped:
        change(view.controls[0], True)                    # its switch flipped (PREVIEW-RETIRE: the row was the
        #                                                   preview's, its door shown; now YouTube's next switch)
        store.land()
    found = tools_space.Space({"covers": FOUND.sizes["covers"], "hato": FOUND.sizes["hato"]}, FOUND.free, 0.4)
    asks[0](found)
    assert slab.space.space is found and _shown(slab) == ["covers", "hato"]
    for _ in range(3):
        QApplication.processEvents()
        assert where() == before
    assert all(w == before for w in seen), seen
    view.removeEventFilter(watch)
    page.close()


def test_ai_voice_remove_is_its_own_rows_with_spaces_button_and_size(qapp, measured):
    # why: one delete path — the row's (`modules.irodori.qt_settings.AiAudioRow.start_remove`, which asks first)
    page, _store = make_page(dict(ALL_ON, enable_irodori=True), "ja")
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    asked = []

    class Row(QWidget):
        def start_remove(self, control=None, size=None):
            asked.append((control, size))
            _owner_press(page, "irodori:remove").done()
    Row(page.slots["ai_audio"])
    calls, answer = measured
    answer["space"] = tools_space.Space({k: v for k, v in FOUND.sizes.items() if k != "ai_voice"}, 217 * GB, 0.2)
    slab.space.lines["ai_voice"].action.click()
    assert asked == [(slab.space.lines["ai_voice"].action, FOUND.sizes["ai_voice"].bytes)]
    assert wait_until(lambda: slab.space.space is answer["space"], 5)
    assert "ai_voice" not in _shown(slab) and slab.panels["ai_voice"].foot_words.text() == ""
    page.close()


def test_a_tool_with_no_remove_opens_its_panel(qapp, measured):
    page, _store = make_page(ALL_ON, "ja")
    slab = _tools(page)
    assert wait_until(lambda: slab.space.space is FOUND, 5)
    slab.space.lines["hato"].action.click()
    QApplication.processEvents()
    assert slab.opened == "hato"
    page.close()
