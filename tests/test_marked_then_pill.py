"""An episode marked pre-studied and mined later, as its pill says it (MINE-STUDIED and CARDS-SAY together).

The mark's own job makes cards for an episode far below the ones Connect mines by itself, and tops up one that has cards
already, all after the Generate its *N new* is of. What the learner reads on the opened episode through it: no card sign
and no *no card yet* before its first card, *Mining…* while it is made, then the card sign with the cards left and the
new words still without one, down to none. Japanese and Chinese: the real counter over real files, the rows' own build.
"""
import pytest

from app.services import view_rows as vr
from tests.test_card_chip import _settle
from tests.test_card_chip_new_none import _New, _built, _counter, _works, lib  # noqa: F401  (fixtures)
from tests.test_view_rows import WORKS
from tests.test_view_rows_card_chip import _three_shows


def test_an_episode_marked_then_mined_says_its_cards_and_the_new_words_without_one(lib):  # noqa: F811
    new = _New(lib)
    words = new.words[1]
    chips, items = _counter(lib, new), _three_shows(lib.language)
    numbers = (1, {1: (80, 100, 4), 2: (90, 100, 3)})

    def pill(*mining):
        made = {i: len(w) for i, w in lib.made.items()}
        chips.want({1: (lib.rel[1], 1, made[1]) if made.get(1) else None}, (), new.version)
        _settle(chips)
        view = vr.build(items, WORKS, {"mine_line": 0}, numbers=numbers, cards=made, mining=mining,
                        elsewhere=chips.answers(), language=lib.language)
        return view.rows[0].episodes[0].status
    try:
        before = pill()
        assert before.kind != "in_anki" and "no card yet" not in before.tip     # marked, its job not begun
        assert pill(1).kind == "mining"
        lib.made = {1: set(words[:3])}                                          # its job made three of the four
        first = pill()
        assert (first.kind, first.label) == ("in_anki", "3") and first.tip.endswith("\n1 new word has no card yet")
        assert vr.spoken(first, (3, 0)) == "3 cards left to study"
        topping = pill(1)                                              # marked again: a top-up of the fourth
        assert topping.kind == "mining" and "no card yet" not in topping.tip
        lib.made = {1: set(words)}
        last = pill()
        assert (last.kind, last.label) == ("in_anki", "4") and "no card yet" not in last.tip
    finally:
        chips.close()
