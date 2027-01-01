"""FRICTION-WINDOW (Sonic 2026-12-18: "hunt and find small things like this that bog down the experience … make things
as simple and automatic for the use case that we desire"): the library pages' small frictions (PROVISIONAL words).

- L1 a Finished row paints its % known (its figure from before the finish), with a hover saying what it counts;
- L3 an add says *counted in a moment* while the automatic Generate is on, *on the next Generate* only while it's off;
- L4 *See it in your journey* on an episode not in it yet hurries the keeper and says *joins your journey in a moment*
  only when a run is on its way;
- L5 (54 b) the finish toast: *✓ {title} finished*, its cards kept, one *⏸ Leave its cards out* — no cards line at
  all for a title with no cards (a New arrival's), and its *Why?* saying what the toast says (UXDEBT-WINDOW row 4);
- L6 the Hours readout's *In Finished · N titles* counts finished titles, the shows partly finished named in its tip;
- L9 a library file picked for Finished is found in the view by its path (case-blind), a whole row or its part.

Japanese and Chinese titles alike (tests/Test Resources/).
"""
from types import SimpleNamespace

import pytest

from app.qt import drag, finished, rows, stats_figures, strings
from app.services import view_rows


# --- L1 ---------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("title", ["海辺の図書室", "夜市的味道"])
def test_L1_a_finished_row_with_a_figure_has_a_pct_slot_before_its_date_and_one_without_has_none(qapp, title):
    from PyQt6.QtCore import QRect
    d = rows.RowDelegate.__new__(rows.RowDelegate)
    d.score = "words"
    cols = {"date": QRect(600, 0, 64, 40), "stat": QRect(680, 0, 90, 40), "acts": QRect(780, 0, 60, 40),
            "text_right": 590}
    with_pct = SimpleNamespace(pct=87.5, ks=None, title=title)
    r = d.fin_pct_rect(with_pct, cols)
    assert r is not None and r.right() < cols["date"].left() and r.width() > 0
    assert d._fin_pct_tip(with_pct) == strings.ROWS_FIN_PCT_TIP.format(pct=88)
    assert d.fin_pct_rect(SimpleNamespace(pct=None, ks=None, title=title), cols) is None, "no figure: no slot"
    d.score = "sentences"           # the snapshot keeps no sentences: the dash's rule (never the words' % renamed)
    assert d.fin_pct_rect(with_pct, cols) is None


# --- L5 ---------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("title", ["海辺の図書室", "夜市的味道"])
def test_L5_the_finish_toast_says_finished_and_names_its_cards_only_when_they_leave_the_order(title):
    """54 b: *✓ {title} finished* whether its cards are kept or there are none; only *Leave them out* adds its line."""
    assert drag.finish_words("keep").format(title=title) == f"✓ {title} finished"
    assert drag.finish_words(None).format(title=title) == f"✓ {title} finished"          # no cards: never a cards line
    assert drag.finish_words(None, many=True) == drag.finish_words("keep", many=True) == strings.PICKS_FINISHED
    assert "out of your order" in drag.finish_words("out").format(title=title)
    assert "their new cards" in drag.finish_words("out", many=True)
    assert strings.DONE_FINISHED == strings.DRAG_FINISHED, "a finish by itself is the same toast"
    assert "Keep" not in strings.DRAG_TAKE_OUT and strings.DRAG_TAKE_OUT.startswith("⏸")


def _reader(cards=(), asked=(), tiers=None, mining=()):
    from app.services import library_reader
    r = library_reader.LibraryReader.__new__(library_reader.LibraryReader)
    r._cards = {i: 6 for i in cards}
    r._cards_asked = {i: (6 if i in cards else 0) for i in asked}
    r._items = {i: {"id": i, "tier": t} for i, t in (tiers or {}).items()}
    r.mining = lambda: set(mining)
    return r


def test_L5_has_cards_is_false_only_when_every_title_was_counted_with_none_or_is_a_new_arrival():
    """The reader's rule: a counted card, a card being mined, or a title never counted (Goal's: as before L5) may
    have cards; a title counted with none, or a New arrival (Sonic: "they have no cards anyway"), has none."""
    assert _reader(cards={1}, asked={1, 2}).has_cards([2, 1]) is True
    assert _reader(asked={1, 2}, tiers={1: "graduated", 2: "now"}).has_cards([1, 2]) is False
    assert _reader(asked={1}, tiers={1: "now", 7: "goal"}).has_cards([1, 7]) is True, "never counted: may have"
    assert _reader(tiers={7: "arrivals", 8: "arrivals"}).has_cards([7, 8]) is False, "an arrival has none"
    assert _reader(asked={1}, mining={1}).has_cards([1]) is True, "being mined: its cards are coming"
    racing = _reader(asked={1})
    racing._cards_asked[1] = 3              # the reader thread counted a first card, its new counts not out yet
    assert racing.has_cards([1]) is True
    assert _reader().has_cards([]) is False


def test_L5_an_older_ask_each_time_reads_as_keep_and_the_settings_page_shows_keep():
    from app import settings_manager
    from app.qt import settings_catalog
    assert settings_manager.finish_cards({"finish_cards": "ask"}) == "keep"
    assert settings_manager.FINISH_CARDS == ("keep", "out")
    assert settings_catalog._one({"finish_cards": "ask"}, "finish_cards", "ja") == "keep"
    assert settings_catalog._one({"finish_cards": "out"}, "finish_cards", "zh") == "out"


# --- L3 ---------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", ["海辺の図書室 第01話.srt", "夜市的味道 第01集.srt"])
def test_L3_an_adds_toast_says_counted_in_a_moment_only_while_it_generates_by_itself(name):
    on, off = SimpleNamespace(_d29=True), SimpleNamespace(_d29=False)
    assert drag.added_text(on, 3, name) == strings.DRAG_ADDED.format(name=name, n=3)
    assert drag.added_text(off, 3, name) == strings.DRAG_ADDED_LATER.format(name=name, n=3)
    assert drag.added_text(on, 1, None, 4) == strings.DRAG_ADDED_N.format(count=4, n=1)
    assert drag.added_text(off, 1, name, 4) == strings.DRAG_ADDED_N_LATER.format(count=4, n=1)
    assert "Generate" not in strings.DRAG_ADDED and "Generate" in strings.DRAG_ADDED_LATER


# --- L4 ---------------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("brought, catching_up, joins", [(True, False, True), (False, True, True),
                                                         (False, False, False)])
def test_L4_the_journey_promises_in_a_moment_only_when_a_run_is_on_its_way(brought, catching_up, joins):
    from app.qt import shell
    asked = []
    replan = SimpleNamespace(journey_catching_up=lambda: catching_up)
    services = SimpleNamespace(journey_brought=lambda reason: asked.append(reason) or brought, replan=replan)
    win = SimpleNamespace(services=services)
    assert shell.ShellWindow._journey_coming(win) is joins
    assert asked == ["journey"], "the keeper is asked at once (no quiet time)"
    assert shell.ShellWindow._journey_coming(SimpleNamespace(services=SimpleNamespace())) is False


# --- L6 ---------------------------------------------------------------------------------------------------------- #
def test_L6_the_in_finished_tip_names_the_shows_partly_finished_and_counts_the_rest():
    partly = [{"title": t} for t in ("夜市的味道", "海辺の図書室", "雲の上の郵便屋さん", "星降る街の小さな工房")]
    assert stats_figures.partly_tip([]) == ""
    tip = stats_figures.partly_tip(partly)
    assert all(t["title"] in tip for t in partly[:3]) and partly[3]["title"] not in tip
    assert tip.endswith(strings.STATS_PARTLY_MORE.format(n=1))
    three = stats_figures.partly_tip(partly[:3])                    # exactly the shown three: never "+ 0 more"
    assert three == strings.STATS_PARTLY_TIP.format(names=" · ".join(t["title"] for t in partly[:3]))


# --- L9 ---------------------------------------------------------------------------------------------------------- #
def _ep(i, rel, label):
    return SimpleNamespace(id=i, rel_path=rel, label=label)


def test_L9_picks_are_found_by_path_a_whole_row_by_title_part_of_one_by_its_episode():
    ja = SimpleNamespace(key="p1", title="海辺の図書室", episodes=[_ep(1, "HighPriority/海辺の図書室/第01話.srt", "Ep 1"),
                                                             _ep(2, "HighPriority/海辺の図書室/第02話.srt", "Ep 2")])
    zh = SimpleNamespace(key="p2", title="夜市的味道", episodes=[_ep(3, "LowPriority/夜市的味道/第01集.srt", "Ep 1")])
    done = SimpleNamespace(key="f1", title="雲の上の郵便屋さん",
                           episodes=[_ep(4, "Graduated/雲の上の郵便屋さん/01.srt", "Ep 1")])
    arrival = SimpleNamespace(key="a1", title="星降る街", item_ids=(5, 6), rel_paths=("New/星降る街/a.srt", "New/星降る街/b.srt"))
    view = SimpleNamespace(rows=[ja, zh], finished=[view_rows.Month("December 2026", (done,))], arrivals=[arrival])
    groups, already = finished.library_picks(view, ["highpriority/海辺の図書室"])        # a folder, another case
    assert groups == [("海辺の図書室", [1, 2], ("p1",))] and not already
    groups, _ = finished.library_picks(view, ["HighPriority/海辺の図書室/第02話.srt", "LowPriority/夜市的味道/第01集.srt"])
    assert groups == [(strings.FIN_MINE_PART.format(title="海辺の図書室", ep="Ep 2"), [2], ("p1",)),
                      ("夜市的味道", [3], ("p2",))]
    groups, _ = finished.library_picks(view, ["New/星降る街/b.srt"])
    assert groups == [("星降る街", [6], ("a1",))]
    groups, already = finished.library_picks(view, ["Graduated/雲の上の郵便屋さん"])
    assert groups == [] and already
    assert finished.library_picks(view, ["HighPriority/海辺"]) == ([], False), "a name's prefix is not its folder"


# --- UXDEBT-WINDOW (session 4) --------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language, says, never", [("ja", "romaji", "traditional"), ("zh", "traditional", "kana")])
def test_UX14_the_search_tip_speaks_the_open_librarys_language(qapp, language, says, never):
    """Row 14: a Chinese library's search has no kana or romaji (it folds traditional to simplified)."""
    from PyQt6.QtWidgets import QWidget
    from app.qt import search
    host = QWidget()                                                  # the window: its language, no library yet
    host.language, host.services = language, SimpleNamespace(library=None)
    cut = search.SearchCut(host, host)
    tip = cut.edit.toolTip()
    assert says in tip and never not in tip and cut.kbd.toolTip() == tip
    cut.shell.language = "zh" if language == "ja" else "ja"           # a language switch: the next searcher's words
    cut._tip()
    assert cut.edit.toolTip() != tip


def test_UX3_forgetting_missing_files_has_its_own_line_never_the_deleted_cards_one():
    """Row 3: two strings shared the name NEEDS_FORGOT; the later one (deleted cards) won, so *Forget N files* said
    "deletes forgotten · their cards may be made again"."""
    assert strings.NEEDS_FORGOT_FILES.format(n=1234) == "Forgot 1,234 missing files · in the trash 30 days"
    assert "cards" in strings.NEEDS_FORGOT.format(n="12") and "missing" not in strings.NEEDS_FORGOT


def test_UX2_the_automatic_generates_tip_names_no_cause_it_may_not_have():
    """Row 2: most quiet runs come after a move, an arrival or a level change, not new known words."""
    from app.qt import duties
    from app.services import generate as gen
    for s in (gen.QUEUED, gen.RUNNING):
        state = SimpleNamespace(state=s, quiet=True, message="読み込み中", step="読み込み中", percent=None,
                                done=None, total=None)
        tip = duties.generate_look(state)[1]
        assert "known words" not in tip and "by itself" in tip


@pytest.mark.parametrize("d29", [True, False])
def test_UX6_a_step_surasura_takes_by_itself_never_asks_for_a_press_while_d29_is_on(d29):
    """Row 6: with the automatic Generate on (D29), the first Generate and the one owed after a setting change come by
    themselves — the lines say *once your list is ready*; off, they keep the Generate wording."""
    win = SimpleNamespace(_d29=d29)
    for pressed, auto in ((strings.JOURNEY_NONE_TIP, strings.JOURNEY_NONE_TIP_AUTO),
                          (strings.JOURNEY_LOOK_LATER, strings.JOURNEY_LOOK_LATER_AUTO),
                          (strings.BAR_LEVEL_AUTO_NONE_TIP, strings.BAR_LEVEL_AUTO_NONE_TIP_AUTO),
                          (strings.WHATIF_NO_PLAN, strings.WHATIF_NO_PLAN_AUTO)):
        said = strings.by_itself(win, pressed, auto)
        assert ("Generate" in said) is (not d29), said
    assert strings.by_itself(object(), "a", "b") == "a", "no flag at all: the press's words"


def test_UX3_no_window_strings_file_names_a_string_twice():
    """Row 3's root cause: a second `NAME = …` silently wins over the first. Every window strings file names each
    string once (the old Stats page's shadowed ACH_NEXT went with it)."""
    import ast
    import collections
    import glob
    import os
    here = os.path.join(os.path.dirname(strings.__file__), "*strings*.py")
    twice = {}
    for path in sorted(glob.glob(here)):
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        names = collections.Counter(t.id for node in tree.body if isinstance(node, ast.Assign)
                                    for t in node.targets if isinstance(t, ast.Name))
        dup = sorted(n for n, k in names.items() if k > 1)
        if dup:
            twice[os.path.basename(path)] = dup
    assert len(glob.glob(here)) >= 10 and twice == {}


# --- SAYS-SO: a ⋯ row's tip says what its press does ------------------------------------------------------------------ #
@pytest.mark.parametrize("menu, name", [("ITEM_MENU", "remove"), ("ITEM_MENU", "same-show"), ("TRAY_MENU", "remove"),
                                        ("GOAL_MENU_ITEMS", "remove")])
def test_L7_L8_a_press_that_goes_at_once_never_says_it_asks_first_and_names_its_undo(menu, name):
    # why: one title goes at the press (`test_remove_of_one_title_…`, `test_L8_one_tiles_…`, `…same_show_as_is_one_press…`)
    tip = getattr(strings, menu)[name][1]
    assert "ask" not in tip.lower() and "Undo" in tip, tip


@pytest.mark.parametrize("menu", ["PICKS_MENU", "TRAY_PICKS_MENU"])
def test_L8_many_picks_still_ask_and_say_so(menu):
    assert "Asks first" in getattr(strings, menu)["remove"][1]
