"""RR-FIX (C; Sonic's yes, 2026-12-10, after a 3.0.26 Send report): an episode in Anki (its ✓) can hold a word its pick
never made a card for — 心の声 in the report: Anki Miner's dictionary has no entry for it — and nothing said so. The ✓'s
hover now names such words and why (PROVISIONAL words): *1 word got no card: 「心の声」 — Anki Miner's dictionary has no
entry for it*. What it reads is what *Words it won't mine again…*'s *Not made from this episode* reads
(`ledger.left_of`), on the ✓ counter's own worker beside the pick's list marks (`card_chip`'s ("left", key) answer).

What a wrong answer costs: a word called "no card" that has one (made since from another episode, studied, or its
card coming from a better sentence elsewhere), a hover that never says it, or a ledger read on the window's thread.
"""
import json
import time

import pytest

from app.connect import ledger as L
from app.services import card_chip, view_rows as vr
from tests.test_card_chip_levels import _Lib
from tests.test_view_rows import WORKS, eps, items_of, work

NO_DEF = L.LEFT_WHY["no_definition"]
NOT_FOUND = L.LEFT_WHY["not_found"]


class _NoCard(_Lib):
    """The counter with its words-with-no-card read by hand (`left`: {item_id: [(word, why)]})."""

    def __init__(self, tmp_path):
        super().__init__(tmp_path)
        self.left, self.reads = {}, 0

    def chips(self):
        def read_left(_l, ids):
            self.reads += 1
            return {i: [{"word": w, "why": why} for w, why in self.left.get(i, ())] for i in ids}
        chips = super().chips()
        chips._read_left = read_left
        return chips


def _answers(lib, asks, rows=()):
    chips = lib.chips()
    try:
        chips.want(asks, rows)
        assert chips.idle(10)
        return chips.answers()
    finally:
        chips.close()
        assert chips.idle(10)


def test_an_episodes_words_with_no_card_are_handed_on_with_why_and_a_rows_are_its_files(tmp_path):
    # why: the report's Part 1 — its only new word 心の声 got no card (no dictionary entry), under a ✓
    lib = _NoCard(tmp_path)
    lib.made = {1: {"手紙"}, 2: {"約束"}}
    lib.flags = {1: {"手紙": True}, 2: {"約束": True}}
    lib.left = {1: [("心の声", NO_DEF)], 2: [("鏡", NOT_FOUND), ("心の声", NO_DEF)]}
    got = _answers(lib, {1: ("a.srt", 1, 1), 2: ("b.srt", 1, 1)}, [(1, 2)])
    assert got[("left", 1)] == (("心の声", NO_DEF),)
    assert got[("left", 2)] == (("鏡", NOT_FOUND), ("心の声", NO_DEF))
    assert got[("left", (1, 2))] == (("心の声", NO_DEF), ("鏡", NOT_FOUND)), "a row: each word once"


def test_a_word_with_a_card_now_or_one_coming_from_elsewhere_is_never_called_no_card(tmp_path):
    # why: made since from another episode (its card counted by the chip), a Best card from a better line, or a card
    # Anki Miner found already — each has a card: never "no card"
    lib = _NoCard(tmp_path)
    lib.made = {1: {"手紙"}, 2: {"約束"}}
    lib.flags = {1: {"手紙": True}, 2: {"約束": True}}
    lib.left = {1: [("約束", NO_DEF), ("勇気", L.LEFT_ELSEWHERE), ("気配", L.LEFT_WHY["duplicate"])]}
    got = _answers(lib, {1: ("a.srt", 1, 1), 2: ("b.srt", 1, 1)})
    assert ("left", 1) not in got


def test_the_ledger_unreadable_keeps_the_last_words_and_never_fails_the_count(tmp_path):
    lib = _NoCard(tmp_path)
    lib.made, lib.flags, lib.left = {1: {"手紙"}}, {1: {"手紙": True}}, {1: [("心の声", NO_DEF)]}
    chips = lib.chips()
    try:
        chips.want({1: ("a.srt", 1, 1)})
        assert chips.idle(10) and chips.answers()[("left", 1)] == (("心の声", NO_DEF),)
        chips._read_left = lambda _l, ids: None                         # the ledger busy just now
        lib.made = {1: {"手紙", "約束"}}
        chips.want({1: ("a.srt", 1, 2)})
        assert chips.idle(10)
        got = chips.answers()
        assert got[("left", 1)] == (("心の声", NO_DEF),)             # the last words stand
    finally:
        chips.close()
        assert chips.idle(10)


def test_a_busy_ledger_reads_the_words_again_later_without_a_new_ask(tmp_path, monkeypatch):
    # why (review S1): the words read once with the cards that moved — a busy ledger then (None) must not leave the ✓
    # naming nothing until its card count moves again, which may not happen this session
    monkeypatch.setattr(card_chip, "RETRY_S", 0.05)
    lib = _NoCard(tmp_path)
    lib.made, lib.flags, lib.left = {1: {"手紙"}}, {1: {"手紙": True}}, {1: [("心の声", NO_DEF)]}
    chips = lib.chips()
    readable = chips._read_left
    busy = [True]
    chips._read_left = lambda lang, ids: None if busy and busy.pop() else readable(lang, ids)
    try:
        chips.want({1: ("a.srt", 1, 1)})
        assert chips.idle(10)
        for _ in range(200):                           # the retry round, by itself: no second ask
            if chips.answers().get(("left", 1)):
                break
            time.sleep(0.05)
        assert chips.answers().get(("left", 1)) == (("心の声", NO_DEF),)
    finally:
        chips.close()
        assert chips.idle(10)


def test_the_words_are_read_with_the_list_marks_never_more_often(tmp_path):
    # why: one ledger read more a round would be a cost on every round; the words ride the marks' own read (the same
    # items, the same rounds: an episode whose cards moved)
    lib = _NoCard(tmp_path)
    lib.made, lib.flags, lib.left = {1: {"手紙"}}, {1: {"手紙": True}}, {1: [("心の声", NO_DEF)]}
    marks = []
    chips = lib.chips()
    listed = chips._read_listed
    chips._read_listed = lambda lang, ids: marks.append(tuple(ids)) or listed(lang, ids)
    try:
        for cards in (1, 1, 2):
            lib.made = {1: {"手紙", "約束"}} if cards == 2 else lib.made
            chips.want({1: ("a.srt", 1, cards)})
            assert chips.idle(10)
        assert marks and lib.reads == len(marks)
    finally:
        chips.close()
        assert chips.idle(10)


def test_the_words_are_never_kept_on_disk_with_the_counts(tmp_path):
    # why: the disk keeps (left, done) pairs; a word list there would read back as a row's count
    lib = _NoCard(tmp_path)
    lib.made, lib.flags, lib.left = {1: {"手紙"}, 2: {"夜"}}, {1: {"手紙": True}, 2: {"夜": True}}, {1: [("心の声", NO_DEF)]}
    chips = lib.chips()
    try:
        chips.want({1: ("a.srt", 1, 1), 2: ("b.srt", 1, 1)}, [(1, 2)])
        assert chips.idle(10)
    finally:
        chips.close()
        assert chips.idle(10)
    chips._save(now=True)
    kept = json.load(open(lib.cache, encoding="utf-8"))
    assert not any("left" in k for k in kept["rows"]) and "left" not in json.dumps(kept["levels"])


@pytest.fixture
def _works():
    WORKS.clear()
    work(1, "かがみの孤城")
    yield
    WORKS.clear()


def test_the_check_hover_names_a_word_that_got_no_card_and_why(_works):
    items = items_of([("now", 1, 1, eps(WORKS[1]["title"], 1, 3), {})])
    cards = {1: 3, 2: 4, 3: 2}
    answers = {1: (3, 1), 2: (4, 0), 3: (2, 0), (1, 2, 3): (9, 1),
               ("left", 1): (("心の声", NO_DEF),),
               ("left", 2): (("鏡", NOT_FOUND), ("心の声", NO_DEF), ("城", NO_DEF), ("願い", NOT_FOUND)),
               ("left", (1, 2, 3)): (("心の声", NO_DEF), ("鏡", NOT_FOUND))}
    row = vr.build(items, WORKS, {}, cards=cards, elsewhere=answers, language="ja").rows[0]
    e1, e2, e3 = row.episodes
    assert e1.status.tip.endswith("\n1 word got no card: 「心の声」 — Anki Miner's dictionary has no entry for it")
    assert e2.status.tip.endswith("\n4 words got no card: 「鏡」 — Anki Miner couldn't find it in its line · 「心の声」 "
                                  "— Anki Miner's dictionary has no entry for it · 「城」 — Anki Miner's dictionary has "
                                  "no entry for it · and 1 more")
    assert "got no card" not in e3.status.tip
    assert row.status.tip.endswith("\n2 words got no card: 「心の声」 — Anki Miner's dictionary has no entry for it · "
                                   "「鏡」 — Anki Miner couldn't find it in its line")
    assert e1.status.label == "3", "the ✓'s count is unchanged"


def test_a_new_word_with_no_card_builds_its_row_again(_works):
    # why: the answers move only for it — the row cache must see it, or the hover stays silent until something else moves
    items = items_of([("now", 1, 1, eps(WORKS[1]["title"], 1, 3), {})])
    cards = {1: 3, 2: 4, 3: 2}
    answers = {1: (3, 1), 2: (4, 0), 3: (2, 0), (1, 2, 3): (9, 1)}
    cache = vr.RowCache()
    one = vr.build(items, WORKS, {}, numbers=(1, {}), cards=cards, elsewhere=answers, cache=cache, language="ja")
    two = vr.build(items, WORKS, {}, numbers=(1, {}), cards=cards, cache=cache, language="ja",
                   elsewhere={**answers, ("left", 1): (("心の声", NO_DEF),)})
    assert two.rows[0] is not one.rows[0] and "「心の声」" in two.rows[0].episodes[0].status.tip
