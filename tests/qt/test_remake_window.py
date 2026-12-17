"""The window's half of REMAKE (3.0.19; REMAKE-KEEP 3.0.22; PROVISIONAL words): Settings › Anki & mining's *Make my
new cards again…* under *Tidy waiting cards*. The press reacts at once (its arc) and counts on a worker
(`tidy.act_remake_plan`: nothing deleted); the sheet then shows **a table** (`app/qt/remake_sheet.py`): one row per
reason with its count and **Goes** / **Stays** — made by Surasura · from before · each flag by colour and meaning
(Anki's own colour as a chip) · asked for · Known's move · studied — then the pace, the sync line and that edits go
with the cards. Two ticks, off: *from before Surasura* and *flagged and asked for*; each moves its rows between Goes
and Stays live and the title's number follows (Yes greyed while nothing goes). No is the default and the action is
painted as a danger; Yes runs `tidy.act_remake` on a worker with both ticks as given and says the count. A count that
can't run says why and opens no sheet. ja + zh. (Esc, Back and a click outside are No for every sheet through the
shell's router: `tests/qt/test_confirm.py`.)

What a wrong answer would cost a learner: cards deleted from the window's thread, flagged or from-before cards deleted
though their tick was off, a title that promises one number while the rows say another, a sheet that opens with Yes
ready under Enter, or a press that says nothing.
"""
import threading

import pytest

pytest.importorskip("PyQt6")

from app import theme
from app.connect import tidy, undo
from app.qt import remake_sheet
from app.qt import settings_catalog as catalog
from app.qt import settings_strings as S
from tests.qt.conftest import wait_until

WORDS = {"ja": ["雰囲気", "溜め息"], "zh": ["气氛", "叹气"]}
# Sonic's shape (12-01), small: made by Surasura 3 · from before 2 (+ 1 flagged from before) · Junban's purple 4 ·
# the loop's red Ignore 1 · asked for 1 · Known's move 2 · studied 1
PLAN = {"made": [101, 102, 103], "before": [201, 202],
        "flagged": [{"flag": 1, "kind": tidy.FLAG_IGNORE, "made": 1, "before": 0},
                    {"flag": 7, "kind": tidy.FLAG_LATER, "made": 3, "before": 1}],
        "asked": {"made": 1, "before": 0}, "kept": {tidy.KNOWN_MOVE: 2, undo.STUDIED: 1},
        "decks": ["日本語::Mining"], "models": ["Lapis"]}


def test_the_row_sits_right_after_tidy_in_aheads_fold_and_is_filled_by_the_live_page():
    rows = [r.id for r in catalog.ROWS]
    assert rows.index("connect_remake") == rows.index("connect_tidy") + 1
    row = catalog.ROW["connect_remake"]
    assert (row.section, row.adv) == ("ahead", True)                    # S2: Ahead's fold, beside *Tidy now*
    assert row.kind == "action" and catalog.FILLED_BY["connect_remake"] == "app.qt.settings_live"
    assert row.label and row.tip


def _page(monkeypatch, language, data=None):
    from tests.qt.test_settings_live import Fakes, make
    fakes = Fakes(monkeypatch)
    page, store, shell_ = make(fakes, data=dict({"connect_enabled": True}, **(data or {})))
    page.language = language
    return page, store, shell_


def _sheet(page):
    assert wait_until(lambda: getattr(page.live, "remake_card", None) is not None
                      and page.live.remake_card.isVisible(), 5), "the sheet opens"
    return page.live.remake_card


def _table(page):
    """{row's words: (count, Goes / Stays)} as the sheet shows them now."""
    sheet = page.live.remake_table
    return {label.text(): (count.text(), state.text()) for label, count, state in sheet.cells.values()}


def _fakes(monkeypatch, plan=PLAN, cards=3):
    main, counted, went = threading.main_thread(), [], []

    def act_remake_plan(settings, language, anki=None):
        counted.append((language, threading.current_thread() is not main))
        return dict(plan)

    def act_remake(settings, language, before=False, steps=None, anki=None, wide=False):
        went.append((language, before, wide, threading.current_thread() is not main))
        return {"cards": cards, "id": 7, "kept": 5, "queued": cards, "ahead": 0, "studied": []}
    monkeypatch.setattr(tidy, "act_remake_plan", act_remake_plan)
    monkeypatch.setattr(tidy, "act_remake", act_remake)
    return counted, went


ROW_IGNORE = S.REMAKE_ROW_FLAG.format(colour="Red", means=S.REMAKE_FLAG_MEANS["ignore"])
ROW_LATER = S.REMAKE_ROW_FLAG.format(colour="Purple", means=S.REMAKE_FLAG_MEANS["later"])


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_count_then_the_table_then_the_yes_with_both_ticks_off(qapp, monkeypatch, lang):
    # why: the count never deletes; the table says what goes and what stays, reason by reason; both ticks are off
    # unless ticked; Anki is written only after the yes, off the window's thread
    counted, went = _fakes(monkeypatch)
    page, store, shell_ = _page(monkeypatch, lang)
    door = page.live.parts["connect_remake"]["remake"]
    assert door.text() == S.REMAKE_NOW and door.toolTip()
    door.click()
    card = _sheet(page)
    assert counted == [(lang, True)], "counted on a worker"
    assert card.title.text() == S.REMAKE_ASK.format(n=3)
    assert _table(page) == {S.REMAKE_ROW_MADE: ("3", S.REMAKE_GOES),
                            S.REMAKE_ROW_BEFORE: ("3", S.REMAKE_STAYS),       # its flagged one with it, tick off
                            ROW_IGNORE: ("1", S.REMAKE_STAYS), ROW_LATER: ("3", S.REMAKE_STAYS),
                            S.REMAKE_ROW_ASKED: ("1", S.REMAKE_STAYS),
                            S.REMAKE_ROW_KNOWN: ("2", S.REMAKE_STAYS), S.REMAKE_ROW_STUDIED: ("1", S.REMAKE_STAYS)}
    body = card.body.text()
    assert S.REMAKE_SYNC in body and S.REMAKE_EDITS in body
    sheet = page.live.remake_table
    for tick, text in ((sheet.tick_before, S.REMAKE_BEFORE), (sheet.tick_wide, S.REMAKE_WIDE)):
        assert tick is not None and tick.text() == text and not tick.isChecked(), "off by default"
    assert card.yes.property("kind") == "danger" and card.yes.isEnabled()
    assert qapp.focusWidget() is not card.yes, "No by default: Enter never deletes"
    assert went == [], "nothing deleted before the yes"
    card.yes.click()
    assert wait_until(lambda: went, 5)
    assert went == [(lang, False, False, True)], "both ticks off as given; on a worker"
    assert wait_until(lambda: shell_.bar_line.lines[-1:] == [S.REMAKE_DONE.format(n=3, q=3)], 5)
    assert store.calls == [], "the press writes no setting"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_ticks_move_rows_live_and_the_title_follows(qapp, monkeypatch, lang):
    # why: Sonic (12-01) wants to see what goes before he says yes — the title's number is always the Goes rows' sum
    # (`remake_sheet.going`), and a flagged card from before goes only with both ticks
    _counted, went = _fakes(monkeypatch, cards=11)
    page, _store, _shell = _page(monkeypatch, lang)
    page.live.parts["connect_remake"]["remake"].click()
    card = _sheet(page)
    sheet = page.live.remake_table
    sheet.tick_wide.setChecked(True)
    table = _table(page)
    assert table[ROW_IGNORE] == ("1", S.REMAKE_GOES) and table[ROW_LATER] == ("3", S.REMAKE_GOES)
    assert table[S.REMAKE_ROW_ASKED] == ("1", S.REMAKE_GOES) and table[S.REMAKE_ROW_BEFORE] == ("3", S.REMAKE_STAYS)
    assert table[S.REMAKE_ROW_KNOWN] == ("2", S.REMAKE_STAYS) and table[S.REMAKE_ROW_STUDIED] == ("1", S.REMAKE_STAYS)
    assert card.title.text() == S.REMAKE_ASK.format(n=3 + 1 + 3 + 1)
    sheet.tick_before.setChecked(True)
    table = _table(page)
    assert table[S.REMAKE_ROW_BEFORE] == ("2", S.REMAKE_GOES) and table[ROW_LATER] == ("4", S.REMAKE_GOES)
    assert card.title.text() == S.REMAKE_ASK.format(n=3 + 2 + 1 + 4 + 1)
    sheet.tick_wide.setChecked(False)
    assert _table(page)[ROW_LATER] == ("4", S.REMAKE_STAYS) and card.title.text() == S.REMAKE_ASK.format(n=5)
    for before, wide in ((False, False), (True, False), (False, True), (True, True)):
        rows = remake_sheet.rows(PLAN, before, wide)
        assert sum(r["n"] for r in rows) == 14, "every card in one row, once, whatever is ticked"
    sheet.tick_wide.setChecked(True)
    card.yes.click()
    assert wait_until(lambda: went, 5) and went == [(lang, True, True, True)]


def test_every_control_has_a_short_tip_and_each_flag_wears_ankis_colour(qapp, monkeypatch):
    # why: the Qt guide — a tooltip on every control (the card: 12 words at most); a flag's chip is Anki's own colour
    # beside its words (never themed, never the only copy)
    _fakes(monkeypatch)
    page, _store, _shell = _page(monkeypatch, "ja", {"connect_backlog_cap": {"ja": 40}})
    page.live.parts["connect_remake"]["remake"].click()
    card = _sheet(page)
    sheet = page.live.remake_table
    for control in (sheet.tick_before, sheet.tick_wide, card.yes, card.no):
        tip = control.toolTip()
        assert tip and len(tip.split()) <= 12, tip
    chips = sheet.table.findChildren(remake_sheet.Chip)
    assert sorted(ch.flag for ch in chips) == [1, 7]
    for chip in chips:
        img = chip.grab().toImage()
        got = img.pixelColor(img.width() // 2, img.height() // 2)
        assert got.name() == theme.ANKI_FLAG[chip.flag], (chip.flag, got.name())
    ring = card.ring()
    assert ring == [sheet.tick_before, sheet.tick_wide], "Tab reaches both ticks inside the card"
    card.no.click()


@pytest.mark.parametrize("lang, cap, said", [("ja", {"ja": 40, "zh": 0}, 40), ("zh", {"ja": 40, "zh": 0}, 0),
                                             ("ja", None, 300), ("zh", 120, 120)])
def test_the_pace_is_the_learners_own_backlog_cap_never_a_daily_rate(qapp, monkeypatch, lang, cap, said):
    # why: Connect makes the freed words again up to *Keep up to* (`connect_backlog_cap`, one per language, default
    # 300, 0 = no limit), then more as the learner studies — a sheet that says "a few a day", or another language's
    # number, tells the learner a pace their own setting doesn't have
    _fakes(monkeypatch)
    page, _store, _shell = _page(monkeypatch, lang, {} if cap is None else {"connect_backlog_cap": cap})
    page.live.parts["connect_remake"]["remake"].click()
    card = _sheet(page)
    body, tip = card.body.text(), card.yes.toolTip()
    if said:
        assert S.REMAKE_PACE.format(cap=said) in body and tip == S.REMAKE_YES_TIP.format(cap=said)
    else:
        assert S.REMAKE_PACE_ALL in body and tip == S.REMAKE_YES_TIP_ALL
    assert "Keep up to" in body and "Keep up to" in tip, "the sheet names the setting that sets the pace"
    assert not any("a day" in v for k, v in vars(S).items() if k.startswith("REMAKE_") and isinstance(v, str))
    card.no.click()


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_tick_from_before_and_a_card_studied_meanwhile_is_named(qapp, monkeypatch, lang):
    went = []
    monkeypatch.setattr(tidy, "act_remake_plan", lambda s, language, anki=None: {"made": [101], "before": [201],
                                                                                  "kept": {}, "decks": [], "models": []})

    def act_remake(settings, language, before=False, steps=None, anki=None, wide=False):
        went.append((before, wide))
        return {"cards": 1, "id": 8, "kept": 2, "queued": 1, "ahead": 0, "studied": WORDS[lang]}
    monkeypatch.setattr(tidy, "act_remake", act_remake)
    page, _store, shell_ = _page(monkeypatch, lang)
    page.live.parts["connect_remake"]["remake"].click()
    card = _sheet(page)
    sheet = page.live.remake_table
    assert card.title.text() == S.REMAKE_ASK_ONE and sheet.tick_wide is None, "no flagged card: no second tick"
    sheet.tick_before.setChecked(True)
    assert card.title.text() == S.REMAKE_ASK.format(n=2)
    card.yes.click()
    assert wait_until(lambda: went, 5) and went == [(True, False)]
    line = S.REMAKE_DONE.format(n=1, q=1) + S.REMAKE_STUDIED.format(words="、".join(WORDS[lang]))
    assert wait_until(lambda: shell_.bar_line.lines[-1:] == [line], 5)


def test_the_yes_runs_for_the_language_it_counted_even_after_a_switch(qapp, monkeypatch):
    # why: the counts on the sheet are one language's; a switch while it is open never deletes the other's cards
    _counted, went = _fakes(monkeypatch)
    page, _store, _shell = _page(monkeypatch, "ja")
    page.live.parts["connect_remake"]["remake"].click()
    card = _sheet(page)
    page.language = "zh"
    card.yes.click()
    assert wait_until(lambda: went, 5) and [w[0] for w in went] == ["ja"]


def test_only_cards_from_before_the_sheet_asks_about_them_alone_and_a_busy_library_is_said(qapp, monkeypatch):
    # why: review (contract lens #3) — with nothing Surasura made waiting, a sheet that counted the cards from before
    # but deleted nothing on Yes would mislead; it asks about them alone (no tick: the sheet is the choice)
    went = []
    monkeypatch.setattr(tidy, "act_remake_plan", lambda s, language, anki=None: {"made": [], "before": [201, 202],
                                                                                  "kept": {}, "decks": [], "models": []})
    monkeypatch.setattr(tidy, "act_remake", lambda settings, language, before=False, steps=None, anki=None, wide=False:
                        went.append((before, wide)) or {"cards": 2, "queued": 0, "ahead": 0, "pending": True})
    page, _store, shell_ = _page(monkeypatch, "ja")
    page.live.parts["connect_remake"]["remake"].click()
    card = _sheet(page)
    sheet = page.live.remake_table
    assert card.title.text() == S.REMAKE_ASK_BEFORE.format(n=2) and sheet.tick_before is None
    assert sheet.tick_wide is None and _table(page) == {S.REMAKE_ROW_BEFORE: ("2", S.REMAKE_GOES)}
    card.yes.click()
    assert wait_until(lambda: went, 5) and went == [(True, False)]
    assert wait_until(lambda: shell_.bar_line.lines[-1:] == [S.REMAKE_DONE_LATER.format(n=2)], 5)


def test_only_flagged_cards_yes_waits_for_the_tick(qapp, monkeypatch):
    # why: with nothing going until a tick is on, Yes would delete nothing: it is greyed and the title says to tick
    went = []
    plan = {"made": [], "before": [], "flagged": [{"flag": 7, "kind": tidy.FLAG_LATER, "made": 5, "before": 0}],
            "asked": {"made": 0, "before": 0}, "kept": {}, "decks": [], "models": []}
    monkeypatch.setattr(tidy, "act_remake_plan", lambda s, language, anki=None: dict(plan))
    monkeypatch.setattr(tidy, "act_remake", lambda settings, language, before=False, steps=None, anki=None, wide=False:
                        went.append((before, wide)) or {"cards": 5, "queued": 5})
    page, _store, _shell = _page(monkeypatch, "zh")
    page.live.parts["connect_remake"]["remake"].click()
    card = _sheet(page)
    sheet = page.live.remake_table
    assert card.title.text() == S.REMAKE_ASK_NONE and not card.yes.isEnabled() and sheet.tick_before is None
    sheet.tick_wide.setChecked(True)
    assert card.title.text() == S.REMAKE_ASK.format(n=5) and card.yes.isEnabled()
    card.yes.click()
    assert wait_until(lambda: went, 5) and went == [(False, True)]


def test_no_deletes_nothing_and_a_count_that_cant_run_opens_no_sheet(qapp, monkeypatch):
    from app.cli.contract import CliError
    went, answers = [], [{"made": [101], "before": [], "kept": {}, "decks": [], "models": []}]

    def act_remake_plan(settings, language, anki=None):
        got = answers.pop(0)
        if isinstance(got, Exception):
            raise got
        return got
    monkeypatch.setattr(tidy, "act_remake_plan", act_remake_plan)
    monkeypatch.setattr(tidy, "act_remake", lambda *a, **k: went.append(1) or {"cards": 1})
    page, _store, shell_ = _page(monkeypatch, "ja")
    door = page.live.parts["connect_remake"]["remake"]
    door.click()
    card = _sheet(page)
    sheet = page.live.remake_table
    assert sheet.tick_before is None and sheet.tick_wide is None, "nothing a tick could move: no tick"
    card.no.click()
    assert wait_until(lambda: not card.isVisible(), 5) and went == []
    page.live.remake_card = None
    answers.append(CliError("busy", tidy.REMAKE_MINING))         # Connect mining (SORT-BAR's lock)
    door.click()
    assert wait_until(lambda: shell_.bar_line.lines[-1:] == [S.REMAKE_CANT.format(why=tidy.REMAKE_MINING)], 5)
    assert page.live.remake_card is None and went == []
    answers.append({"cards": 0, "say": tidy.NOTHING_NEW})
    door.click()
    assert wait_until(lambda: shell_.bar_line.lines[-1:] == [S.REMAKE_NONE.format(why=tidy.NOTHING_NEW)], 5)
    assert page.live.remake_card is None
    answers.append({"made": [], "before": [], "flagged": [], "asked": {}, "kept": {tidy.KNOWN_MOVE: 3},
                    "decks": [], "models": []})
    shell_.bar_line.lines.clear()
    door.click()
    assert wait_until(lambda: shell_.bar_line.lines == [S.REMAKE_NONE.format(why=tidy.NOTHING_NEW)], 5)
    assert page.live.remake_card is None, "only cards that stay: no sheet"
