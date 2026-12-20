"""Walking the setup route on the page (the Settings revamp, S4; BUILD-PLAN § 2's S4 row; DESIGN-LANGUAGE § 2.1
*Walking it*): *▶ Walk it again* / *▶ Carry on*, one chapter at a time with the route pinned over it, *n of 8 · ‹ Back ·
Next ›* under it, the route's progress in local data.

What a wrong answer would cost: a walk that writes a setting nobody pressed (each step's chapter built and shown must
never save); a walk Esc or Back can't leave (or one they leave by closing the window); stones that say a newcomer has
answered what he never saw, or an upgrader that his finished setup is still to do; *Carry on* that starts over; the
progress kept in settings.json (it would travel in an export); Tab never reaching Back and Next; a chapter that shows
nothing (Card look with 順 off) walked to as an empty page.
"""
import json

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QApplication, QWidget

from app.qt import settings_catalog as catalog
from app.qt import settings_strings as S
from app.qt import settings_walk as walk
from tests.qt.conftest import wait_until
from tests.qt.test_settings_page import ALL_ON, make_page

DONE = dict(ALL_ON, onboarding_completed=True)          # set up once (the first run, or 2.x brought over)


def _page(data=ALL_ON, language="ja"):
    page, store = make_page(data, language)
    assert wait_until(lambda: page.walk.loaded, 10)    # the progress read on its worker
    return page, store


def _states(page):
    return {c: s.state for c, s in page.route.stones.items()}


def _shown_slabs(page):
    return [c for c in catalog.CHAPTERS if (s := page.slabs.get(c)) is not None and s.isVisibleTo(page)]


# --- the progress (Qt-free) ----------------------------------------------------------------------------------------- #
def test_no_progress_kept_yet_reads_none_and_a_written_one_reads_back_cleaned(tmp_path):
    path = str(tmp_path / walk.STATE_FILE)
    assert walk.read(path) is None
    # a chapter the route doesn't hold, a duplicate and an order of its own: kept as the route's own, in its order
    assert walk.write({"done": ["length", "know", "tools", "know"], "at": "spoil"}, path=path)
    assert walk.read(path) == {"done": ["know", "length"], "at": "spoil"}
    with open(path, encoding="utf-8") as f:
        assert json.load(f)["version"] == walk.STATE_VERSION


@pytest.mark.parametrize("text", ["", "{", "[]", '{"version": 99, "done": ["know"]}', '{"version": 1, "done": "know"}'])
def test_a_broken_or_foreign_progress_file_never_breaks_the_route(tmp_path, text):
    path = tmp_path / walk.STATE_FILE
    path.write_text(text, encoding="utf-8")
    got = walk.read(str(path))
    assert got is None or got == {"done": [], "at": None}


def test_an_older_write_landing_after_a_newer_one_is_dropped(tmp_path):
    # why: each step's write goes to a worker; two quick Nexts can land out of order — the newest must stand
    path = str(tmp_path / walk.STATE_FILE)
    assert walk.write({"done": ["know", "level"], "at": "focus"}, seq=11, path=path)
    assert not walk.write({"done": ["know"], "at": "level"}, seq=10, path=path)
    assert walk.read(path) == {"done": ["know", "level"], "at": "focus"}


def test_a_read_beside_the_writes_never_loses_a_step(tmp_path):
    # why: on Windows a replace fails while another handle has the file open (PermissionError) — the page's read on
    # its worker beside a step's write (a walk begun before the read landed) lost that step; a reader polling the file
    # lost about a quarter of 400 writes before reads and writes shared the writer's lock
    import threading
    path = str(tmp_path / walk.STATE_FILE)
    assert walk.write({"done": [], "at": "know"}, path=path)
    stop, reads = threading.Event(), []

    def reader():
        while not stop.is_set():
            reads.append(walk.read(path))

    t = threading.Thread(target=reader)
    t.start()
    try:
        steps = list(catalog.ROUTE)
        for i in range(400):
            assert walk.write({"done": steps[:i % 8], "at": steps[i % 8]}, path=path)
    finally:
        stop.set()
        t.join()
    assert len(reads) > 10 and None not in reads         # (and every read saw a whole file)
    assert walk.read(path) == {"done": steps[:399 % 8], "at": steps[399 % 8]}


def test_another_program_holding_the_file_a_moment_is_waited_out(tmp_path, monkeypatch):
    # why: a virus scan or a sync client reading the file as it is replaced refuses the replace for a moment
    import os
    path = str(tmp_path / walk.STATE_FILE)
    real, refused = os.replace, []

    def held(src, dst):
        if len(refused) < 2:
            refused.append(dst)
            raise PermissionError(13, "Access is denied")
        return real(src, dst)

    monkeypatch.setattr(os, "replace", held)
    assert walk.write({"done": ["know"], "at": "level"}, seq=next(walk._SEQ), path=path)
    assert len(refused) == 2 and walk.read(path) == {"done": ["know"], "at": "level"}
    monkeypatch.setattr(os, "replace", lambda src, dst: (_ for _ in ()).throw(PermissionError(13, "Access is denied")))
    with pytest.raises(PermissionError):                 # held for good: the write fails as before (its `failed` logs)
        walk.write({"done": ["know", "level"], "at": "focus"}, seq=next(walk._SEQ), path=path)
    assert walk.read(path) == {"done": ["know"], "at": "level"}          # the old file stands


def test_an_upgrader_sees_all_eight_answered_and_a_newcomer_starts_at_the_first():
    steps = list(catalog.ROUTE)
    assert set(walk.states(None, {"onboarding_completed": True}).values()) == {"cut"}
    assert walk.resume_at(None, {"onboarding_completed": True}, steps) is None             # *Walk it again*
    newcomer = walk.states(None, {}, ring=walk.resume_at(None, {}, steps))
    assert newcomer["know"] == "ring" and {newcomer[c] for c in steps[1:]} == {"rock"}


def test_carry_on_goes_where_the_walk_was_left_else_to_the_first_not_answered():
    steps = list(catalog.ROUTE)
    assert walk.resume_at({"done": ["know", "level"], "at": "length"}, {}, steps) == "length"
    assert walk.resume_at({"done": ["know", "level"], "at": None}, {}, steps) == "focus"
    assert walk.resume_at({"done": steps, "at": None}, {}, steps) is None
    # left on a chapter that shows nothing now (Card look, 順 turned off since): the first not answered instead
    assert walk.resume_at({"done": ["know"], "at": "card"}, {}, [c for c in steps if c != "card"]) == "level"


# --- walking on the page -------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_walking_shows_one_chapter_the_route_pinned_and_its_line_lit_in_the_live_list(qapp, language):
    page, _store = _page(DONE, language)
    assert page.route.walk_button.text() == S.WALK_AGAIN
    page.route.walk_button.click()
    QApplication.processEvents()
    first = page.walk.steps()[0]
    assert page.walk.chapter == first == "know"
    assert _shown_slabs(page) == [first]
    assert not page.route.isVisibleTo(page) and not page.top.isVisibleTo(page)           # the search's place: the head
    assert page.walk.head.isVisibleTo(page) and page.walk.head.cross.isVisibleTo(page)
    assert not any(lead.isVisibleTo(page) for lead in page.leads.values())
    slab = page.slabs[first]
    assert not slab.more_row.isVisibleTo(page) and not slab.adv.isVisibleTo(page)        # the fold shut
    assert page.walk.foot.parentWidget() is slab and page.walk.foot.isVisibleTo(page)
    total = len(page.walk.steps())
    assert page.walk.foot.step.text() == S.WALK_STEP.format(n=1, total=total)
    assert not page.walk.foot.back.isVisibleTo(page)                                      # nothing before the first
    assert page.walk.foot.next.text() == S.WALK_NEXT.format(name=S.ROUTE_NAMES[page.walk.steps()[1]])
    assert page.walk.foot.next.property("kind") == "primary"                              # filled with the iris
    assert page.nav_panel.isEnabled() and page.nav[first].isChecked()               # live: a press there leaves
    assert [c for c, b in page.nav.items() if b.isChecked()] == [first]


def test_walking_every_chapter_through_writes_no_setting(qapp):
    # why: each step builds and shows its chapter's controls; a control that saved as it was shown would write
    page, store = _page(DONE)
    page.route.walk_button.click()
    for _ in range(len(page.walk.steps())):
        page.walk.foot.next.click()
        QApplication.processEvents()
    assert page.walk.chapter is None
    assert store.calls == []
    assert "settings_route" not in json.dumps(store.file) and "done" not in store.file    # never in settings.json


def test_a_choice_while_walking_writes_only_what_was_pressed(qapp):
    page, store = _page(dict(DONE, logic={"spoilers": "none"}))
    page.route.walk_button.click()
    page.walk.go("spoil")
    QApplication.processEvents()
    control = page.rows["spoilers"].controls[0]
    assert control.isVisibleTo(page)
    control.changed.emit("allowed")                      # the learner's press on *Any*
    QApplication.processEvents()
    assert store.calls and all(set(changes) <= {"logic.spoilers"} for changes, _update in store.calls)


@pytest.mark.parametrize("how", ["cross", "escape", "back"])
def test_cross_esc_and_back_leave_the_walk_never_the_window(qapp, how):
    from app.qt.shell import EscapeRouter
    page, _store = _page(ALL_ON)
    router = EscapeRouter(page)                          # the page standing as the main window
    page.route.walk_button.click()
    router.register(page.walk.head)                      # (the shell's `register_overlay` does this when it has one)
    page.walk.foot.next.click()
    page.walk.foot.next.click()
    QApplication.processEvents()
    at = page.walk.chapter
    if how == "cross":
        page.walk.head.cross.click()
    else:
        assert router.escape(page.walk.head, back=how == "back")
    QApplication.processEvents()
    assert page.isVisible()                              # the window stays
    assert page.walk.chapter is None and page.top.isVisibleTo(page) and page.route.isVisibleTo(page)
    assert page.nav_panel.isEnabled() and not page.walk.head.isVisibleTo(page)
    assert len(_shown_slabs(page)) > 3                   # all settings again
    assert page.route.walk_button.text() == S.WALK_ON    # *Carry on* ...
    assert wait_until(lambda: (walk.read() or {}).get("at") == at, 10)     # kept (the newest write landed)
    page.route.walk_button.click()
    assert page.walk.chapter == at                       # ... where it was left


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("press", ["tools", "settings", "a chapter"])
def test_a_press_on_the_list_or_its_switch_while_walking_leaves_the_walk_and_goes_there(qapp, language, press):
    # why: 3.0.28.1's walk turned the whole left side off (the Settings · Tools switch and the list) with only ✕ as the
    # way out, so a learner's press on Tools or a chapter did nothing and the page read as frozen. A press outside the
    # walk's head is a click-away (the Qt guide): it leaves the walk, as ✕ does, and goes where it was pressed
    from PyQt6.QtTest import QTest
    page, _store = _page(DONE, language)
    page.route.walk_button.click()
    page.walk.foot.next.click()
    QApplication.processEvents()
    at = page.walk.chapter
    target = {"tools": page.side_tabs["tools"], "settings": page.side_tabs["settings"],
              "a chapter": page.nav["spoil"]}[press]
    QTest.mouseClick(target, Qt.MouseButton.LeftButton)                  # the learner's press, as a mouse gives it
    QApplication.processEvents()
    assert page.walk.chapter is None and not page.walk.head.isVisibleTo(page)       # the walk left ...
    assert page.top.isVisibleTo(page)
    assert page.side == ("tools" if press == "tools" else "settings")             # ... and the press went there
    if press == "a chapter":
        assert page.slabs["spoil"].isVisibleTo(page) and len(_shown_slabs(page)) > 3
    if press == "settings":
        assert len(_shown_slabs(page)) > 3                                          # all settings again
    assert wait_until(lambda: (walk.read() or {}).get("at") == at, 10)             # *Carry on* resumes there
    assert page.route.walk_button.text() == S.WALK_ON


def test_the_stones_fill_as_the_learner_goes(qapp):
    """A newcomer (setup never finished): three Nexts → three cut, the fourth the ring, the rest rocks — on the pinned
    route while walking and on the page's route after."""
    page, _store = _page(ALL_ON)
    assert _states(page)["know"] == "ring" and page.route.walk_button.text() == S.WALK_ON
    page.route.walk_button.click()
    for _ in range(3):
        page.walk.foot.next.click()
    QApplication.processEvents()
    route = list(catalog.ROUTE)
    pinned = {c: s.state for c, s in page.walk.head.route.stones.items()}
    assert [pinned[c] for c in route] == ["cut"] * 3 + ["ring"] + ["rock"] * 4
    assert page.walk.foot.step.text() == S.WALK_STEP.format(n=4, total=len(page.walk.steps()))
    page.walk.head.cross.click()
    QApplication.processEvents()
    assert [_states(page)[c] for c in route] == ["cut"] * 3 + ["ring"] + ["rock"] * 4
    stone = page.route.stones["level"]
    assert stone.answer and stone.said() == stone.answer                         # an answered stone says it
    assert page.route.stones["spoil"].answer and page.route.stones["spoil"].said() == ""   # a rock says nothing yet


def test_an_upgrader_sees_all_eight_answered_and_walks_them_again(qapp):
    page, _store = _page(DONE)
    assert set(_states(page).values()) == {"cut"}
    assert page.route.walk_button.text() == S.WALK_AGAIN
    page.route.walk_button.click()
    page.walk.foot.next.click()
    QApplication.processEvents()
    pinned = {c: s.state for c, s in page.walk.head.route.stones.items()}
    assert pinned["level"] == "ring" and {pinned[c] for c in catalog.ROUTE if c != "level"} == {"cut"}


def test_done_on_the_last_chapter_ends_the_walk_and_says_walk_it_again(qapp):
    page, _store = _page(ALL_ON)
    page.route.walk_button.click()
    steps = page.walk.steps()
    page.walk.go(steps[-1])
    QApplication.processEvents()
    assert page.walk.foot.next.text() == S.WALK_DONE
    page.walk.foot.next.click()
    QApplication.processEvents()
    assert page.walk.chapter is None
    assert wait_until(lambda: (walk.read() or {}).get("at", "x") is None, 10)
    # only the chapters walked through with Next are answered: the rest are what *Carry on* goes to now
    assert _states(page)[steps[-1]] == "cut" and _states(page)[steps[0]] == "ring"
    assert page.route.walk_button.text() == S.WALK_ON


def test_back_goes_to_the_chapter_before_and_a_pinned_stone_walks_to_its_chapter(qapp):
    page, _store = _page(DONE)
    page.route.walk_button.click()
    page.walk.foot.next.click()
    page.walk.foot.next.click()
    steps = page.walk.steps()
    assert page.walk.chapter == steps[2]
    page.walk.foot.back.click()
    assert page.walk.chapter == steps[1]
    page.walk.head.route.stones["ahead"].click()
    QApplication.processEvents()
    assert page.walk.chapter == "ahead" and _shown_slabs(page) == ["ahead"]


def test_a_chapter_that_shows_nothing_is_never_walked_to(qapp):
    # Card look shows nothing with 順 and Connect off (S3): the walk steps over it, and counts only what it walks
    page, _store = _page(dict(DONE, enable_junban=False, connect_enabled=False))
    steps = page.walk.steps()
    assert "card" not in steps
    page.route.walk_button.click()
    page.walk.go("card")
    assert page.walk.chapter == steps[0]
    page.walk.go(steps[-1])
    assert page.walk.foot.step.text() == S.WALK_STEP.format(n=len(steps), total=len(steps))


def test_a_write_that_hides_the_chapter_walked_moves_on_to_the_next(qapp):
    page, store = _page(dict(DONE, connect_enabled=False))
    page.route.walk_button.click()
    page.walk.go("card")
    assert page.walk.chapter == "card"
    store.outside({"enable_junban": False})              # 順 turned off from Tools' screen, or another window
    assert wait_until(lambda: page.walk.chapter != "card", 5)
    assert page.walk.chapter == "ahead"
    assert not page.walk.head.route.stones["card"].isVisibleTo(page)          # a stop it can't go to isn't drawn


def test_a_write_that_moves_the_stops_tells_the_foot_at_once(qapp):
    # why: Connect's switch is on *Ahead* and, with 順 off, Card look shows only while it is on — walking Ahead and
    # turning it off leaves one stop fewer: *n of N* and Next's name must follow, not keep the stop it can't go to
    page, store = _page(dict(DONE, enable_junban=False, connect_enabled=True))
    page.route.walk_button.click()
    page.walk.go("spoil")
    before = len(page.walk.steps())
    assert "card" in page.walk.steps() and page.walk.foot.next.text() == S.WALK_NEXT.format(name=S.ROUTE_NAMES["card"])
    store.outside({"connect_enabled": False})
    QApplication.processEvents()
    steps = page.walk.steps()
    assert "card" not in steps and len(steps) == before - 1
    assert page.walk.foot.step.text() == S.WALK_STEP.format(n=steps.index("spoil") + 1, total=len(steps))
    assert page.walk.foot.next.text() != S.WALK_NEXT.format(name=S.ROUTE_NAMES["card"])


def test_a_walk_begun_before_the_progress_landed_keeps_what_was_answered_before(qapp, monkeypatch):
    # why: before the read lands the button walks from a fresh start; its first write must not wipe the kept answers
    walk.write({"done": ["know", "level", "focus"], "at": None}, path=walk.state_path())
    page, _store = make_page(ALL_ON, "ja")
    kept = walk.read()                                   # (what the read brings, landing after the walk began)
    page.walk.loaded, page.walk.progress = False, None
    page.walk.start()
    page.walk._loaded(kept)
    assert page.walk.progress["done"][:3] == ["know", "level", "focus"]
    assert page.walk.chapter == "know"                   # (the walk's own place stands)
    page.walk.head.cross.click()
    assert wait_until(lambda: (walk.read() or {}).get("done", [])[:3] == ["know", "level", "focus"], 10)


def test_the_progress_is_read_on_a_worker_never_the_windows_thread(qapp, monkeypatch):
    import threading
    seen = []
    real = walk.read
    monkeypatch.setattr(walk, "read", lambda *a: seen.append(threading.current_thread() is threading.main_thread())
                        or real(*a))
    page, _store = make_page(ALL_ON, "ja")
    assert wait_until(lambda: page.walk.loaded, 10)
    assert seen == [False]


def test_leaving_by_keyboard_puts_focus_back_on_the_routes_button(qapp):
    page, _store = _page(DONE)
    page.activateWindow()
    page.route.walk_button.setFocus(Qt.FocusReason.TabFocusReason)
    page.route.walk_button.click()
    assert QApplication.focusWidget() is page.walk.foot.next          # entering by keyboard: on Next
    page.walk.foot.next.click()
    page.walk.foot.back.setFocus(Qt.FocusReason.TabFocusReason)
    page.walk.foot.next.click()
    page.walk.foot.back.click()
    assert QApplication.focusWidget() in (page.walk.foot.back, page.walk.foot.next)
    page.walk.head.cross.setFocus(Qt.FocusReason.TabFocusReason)
    page.walk.head.cross.click()
    assert QApplication.focusWidget() is page.route.walk_button


def test_a_setting_shown_from_elsewhere_leaves_the_walk_where_it_is(qapp):
    page, _store = _page(DONE)
    page.route.walk_button.click()
    page.walk.foot.next.click()
    assert page.reveal("logic.spoilers")
    assert page.walk.chapter is None and page.nav_panel.isEnabled()
    assert wait_until(lambda: page.rows["spoilers"].isVisibleTo(page), 5)
    assert page.route.walk_button.text() == S.WALK_ON


def test_tab_reaches_back_then_next_from_the_chapters_controls(qapp):
    page, _store = _page(DONE)
    page.route.walk_button.click()
    page.walk.foot.next.click()                          # (Back shows from the second chapter)
    QApplication.processEvents()
    page.activateWindow()
    slab = page.slabs[page.walk.chapter]
    target = next(w for v in page.rows.values() if v.row.section == page.walk.chapter and v.isVisibleTo(page)
                  for w in v.findChildren(QWidget)           # (the chapter's first control that takes focus: Level's
                  if w.focusPolicy() & Qt.FocusPolicy.TabFocus and w.isVisibleTo(page) and w.isEnabled())
    target.setFocus(Qt.FocusReason.TabFocusReason)           #  slider is off by Automatic; with the list live, a
    assert QApplication.focusWidget() is target              #  focus that never landed began Tab on the switch)
    seen = []
    for _ in range(60):
        page.focusNextChild()
        seen.append(QApplication.focusWidget())
        if seen[-1] is page.walk.foot.next:
            break
    assert page.walk.foot.back in seen and seen[-1] is page.walk.foot.next
    assert seen.index(page.walk.foot.back) == len(seen) - 2                              # Back, then Next
    assert all(w is None or slab.isAncestorOf(w) or page.walk.foot.isAncestorOf(w) for w in seen)


def test_slash_never_focuses_the_hidden_search_while_walking(qapp):
    page, _store = _page(DONE)
    page.route.walk_button.click()
    page.focus_search()
    assert QApplication.focusWidget() is not page.search.edit


@pytest.mark.parametrize("query", ["set up again", "setup", "wizard"])
def test_a_search_for_setup_shows_the_route_and_its_button(qapp, query):
    # why: *Set up again* was a row the search found; walking took its place — the search still lands on it
    page, _store = _page(DONE)
    page.search.edit.setText(query)
    QApplication.processEvents()
    assert page.route.isVisibleTo(page) and page.route.walk_button.isVisibleTo(page)
    assert not page.nothing.isVisibleTo(page)
    page.route.stones["spoil"].click()                   # a stone there: the search cleared, its chapter shown
    QApplication.processEvents()
    assert page._query == "" and page.slabs["spoil"].isVisibleTo(page)


@pytest.mark.parametrize("query", ["out", "ard", "zzzz"])
def test_a_search_that_only_brushes_the_setup_words_never_shows_the_route(qapp, query):
    page, _store = _page(DONE)
    page.search.edit.setText(query)
    QApplication.processEvents()
    assert not page.route.isVisibleTo(page)


def test_set_up_again_is_retired_and_its_old_target_lands_by_the_route(qapp):
    assert "set_up_again" not in catalog.ROW
    assert catalog.locate("set_up_again") == ("know", None)
    page, _store = _page(DONE)
    assert page.reveal("set_up_again")


def test_every_walk_control_is_tipped_and_named(qapp):
    page, _store = _page(DONE)
    page.route.walk_button.click()
    page.walk.foot.next.click()
    for w in (page.route.walk_button, page.walk.head.cross, page.walk.foot.back, page.walk.foot.next):
        assert w.toolTip() and w.accessibleName(), w
    for stone in page.walk.head.route.stones.values():
        assert stone.toolTip().startswith(stone.name) and stone.accessibleName() == stone.name


# --- Level's answer with Automatic on (Sonic 2026-12-16: *Auto · Rare*) ------------------------------------------- #
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_levels_answer_with_automatic_on_reads_auto_and_its_band(language):
    settings = dict(catalog.defaults(), strategy_by_language={language: "freq"},
                    logic={"selection": {"band": "rare", "auto": True}})
    off = dict(settings, logic={"selection": {"band": "rare", "auto": False}})
    band = catalog.answers(off, language)["level"]
    assert band and "Auto" not in band                    # a hand-picked band says the band alone
    assert catalog.answers(settings, language)["level"] == f"Auto · {band}"
