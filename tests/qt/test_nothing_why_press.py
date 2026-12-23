"""NOTHING-WHY (3.0.29; OPEN § 58 d ⭐, a tester's report #PZW73B; PROVISIONAL words): *Mine the new words* with
nothing to make says how many couldn't be made and how many are carded elsewhere, pointing at the ⋯ — and the ⋯'s
*Words it won't mine again…* lists those same words, each with its reason.

Why: the tester's bar said *every word of it on your list has a card, or had one* while the journey showed the
episode's words with no card; the words Anki Miner had turned down had no card at all.

The whole flow as a learner walks it, on the real window over a real migrated store (`test_removed`'s `real`), helpers
from `test_top_up_press`: an episode mined (its own card), a word carded from another episode, a word Anki Miner turned
down, the ⋯'s entry, the bar, then the ⋯'s window. Real Japanese and Chinese words; no Anki, no Connect run.
"""
import os

import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QPoint

from app.connect import ledger as L
from app.connect import library
from app.connect.ledger import Ledger
from app.qt import mine_actions, strings, unmined_words
from tests.qt.conftest import wait_until
from tests.qt.test_drag import settle
from tests.qt.test_removed import real  # noqa: F401  (real: a fixture)
from tests.qt.test_top_up_press import _generate, _open, _pick, _row_of, _top_ups

# (its own card, carded from the next episode, turned down by Anki Miner): words of Test Resources' lines
WORDS = {"ja": (("彼女", "カノジョ"), ("説明", "セツメイ"), ("振り返る", "フリカエル")),
         "zh": (("频道", "pín dào"), ("夜市", "yè shì"), ("牛肉面", "niú ròu miàn"))}


def _shape(language):
    """`before(store)`: the first NOW item mined with its own card, the second carded the next word -> the hook."""
    own, elsewhere, _turned = WORDS[language]

    def before(store):
        a, b = store.ids("now")[:2]
        library.record_batch(store, a, {own[0]: [101]}, "2026-12-16T10:00:00Z", batch="t-1")
        library.record_batch(store, b, {elsewhere[0]: [201]}, "2026-12-15T10:00:00Z", batch="t-2")
        before.files = [os.path.basename(store.item(a)["rel_path"])]
        before.other = os.path.splitext(os.path.basename(store.item(b)["rel_path"]))[0]
        before.ids = [a, b]
    return before


def _turn_down(language, item_id, key):
    with Ledger() as ledger, ledger.transaction():
        jid = ledger.queue_swap(language, item_id, key[0], key[1], None)
        ledger.record_outcomes(jid, 1, [{"word": key[0], "reading": key[1], "outcome": "no_definition"}])
        ledger.set_state(jid, "done")


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_nothing_to_make_says_how_many_and_the_menus_window_lists_each_with_why(real, monkeypatch, language):
    # why: #PZW73B — the press names nothing (its words are carded elsewhere or turned down): the bar counts each
    # kind and points at the ⋯; the ⋯'s window then names those words with their reasons, never its own card's word
    own, elsewhere, turned = WORDS[language]
    before = _shape(language)
    win, kicks = _open(real, language, before, monkeypatch)
    a, _b = before.ids
    _turn_down(language, a, turned)
    from app.cli import verbs
    _generate(language, before.files, [own, elsewhere, turned])     # (its list: these three, written over it)
    with open(os.path.join(verbs._results_dir(), verbs.PRIORITY_CSV), "w", encoding="utf-8-sig", newline="") as f:
        f.write("Word,Reading,Orth\n" + "".join(f"{w},{r},{w}\n" for w, r in (own, elsewhere, turned)))
    row, ep = _row_of(win, a)
    _pick(win.items.episode_menu(row, ep, QPoint(0, 0)), strings.TOP_UP)
    said = strings.TOP_UP_NOTHING_WHY.format(parts=strings.TOP_UP_TURNED.format(n=1) + " · "
                                             + strings.TOP_UP_CARDED.format(n=1))
    assert wait_until(lambda: win.bar_line.full() == said, 10), win.bar_line.full()
    settle(50)
    assert _top_ups(language) == [] and kicks == [], "nothing queued, Connect not kicked"
    assert ep.id not in win.page_widgets["current"].list.pressed_ids, "its pill is its own again"
    entry = next(e for e in win.mine.episode_entries(row, ep) if e.name == "ep-unmined-words")
    assert entry.tip == strings.UNMINED_ENTRY_TIP
    w = unmined_words.open_window(win, item_ids=(ep.id,), label=ep.label)
    assert wait_until(lambda: not w._reading and w.reads and not w.left_lines.isHidden(), 10)
    assert sorted(w.left_lines.text().splitlines()) == sorted([
        f"{turned[0]} · {L.LEFT_WHY['no_definition']}",
        f"{elsewhere[0]} · {L.LEFT_CARDED.format(label=before.other)}"]), "the bar's two, each with why"


def test_nothing_line_counts_each_word_once_and_keeps_the_old_line_with_none():
    # why: a show's press sums its episodes — a word turned down in two of them, or carded elsewhere for two of them,
    # is one word; with no such word the old line is still true
    assert mine_actions.nothing_line({}) == strings.TOP_UP_NOTHING
    assert mine_actions.nothing_line({1: ({}, {}), 2: ({}, {})}) == strings.TOP_UP_NOTHING
    why = {1: ({"説明": 3}, {("振り返る", "フリカエル"): "no_definition"}),
           2: ({"説明": 3}, {("振り返る", "フリカエル"): "not_found", ("夜", "ヨル"): "skipped"})}
    assert mine_actions.nothing_line(why) == "Nothing new to mine · 2 couldn't be made · 1 carded elsewhere — see ⋯"
    only = {1: ({}, {("夜市", "yè shì"): "no_definition"})}
    assert mine_actions.nothing_line(only) == "Nothing new to mine · 1 couldn't be made — see ⋯"


def test_a_list_or_record_it_cant_read_leaves_connects_own_list_standing(monkeypatch):
    # why (review): the carded-elsewhere words are an addition — a list it can't use (a file's words not a list), an
    # episode's record it can't read, never turn the window's whole list unreadable; Connect's own reasons stand
    class Store:
        def item(self, item_id):
            raise ValueError("its record can't be read")
    found = {7: [{"word": "振り返る", "why": L.LEFT_WHY["no_definition"]}, {"word": "説明", "why": L.LEFT_ELSEWHERE}]}
    monkeypatch.setattr(L, "left_of", lambda language, ids, db_path=None: found)
    monkeypatch.setattr(library, "made_items_all", lambda store: {"説明": {9}})
    broken = lambda lang: ("run-9", {("説明", "セツメイ")}, {"ep.srt": 5})            # noqa: E731
    assert unmined_words.left_out("ja", (7,), Store(), read_list=broken) == [
        {"word": "振り返る", "why": L.LEFT_WHY["no_definition"]}, {"word": "説明", "why": L.LEFT_CARDED_ANY}]

    def raising(lang):
        raise OSError("results locked")
    assert unmined_words.left_out("ja", (7,), Store(), read_list=raising)[0]["word"] == "振り返る"
