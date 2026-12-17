"""S10 (the Settings revamp): Ahead's three starts and Flags' rules, Qt-free — the catalog's `flag_swap`, `ahead_start`
and *I know it*'s write, against the readers that act on them (`review_loop.move_flags`, `known_signal.terms`,
setup's `_start_writes`)."""
import itertools

import pytest

from app.connect import known_signal, review_loop
from app.connect.settings_values import cap_of
from app.qt import settings_catalog as catalog
from app.qt import settings_strings as S
from app.services import setup_wizard

SWAP, IGNORE, KNOWN = (catalog.ROW[r] for r in ("loop_swap_flag", "loop_ignore_flag", "known_from_anki"))


def _apply(settings, changes):
    return dict(settings, **changes)


# --- Flags ------------------------------------------------------------------------------------------------------------ #
def test_swap_on_ignores_red_swaps_the_two_flags_and_never_shares_one():
    # why: one flag on a card means one move (`move_flags`); the picker offers the other move's flag as a swap
    changes, update = catalog.change(SWAP, {}, "ja", 1)
    assert changes == {"loop_swap_flag": 1, "loop_ignore_flag": 3} and update is None
    assert review_loop.move_flags(changes) == {review_loop.SWAP: 1, review_loop.IGNORE: 3}
    changes, _update = catalog.change(IGNORE, {}, "ja", 3)               # the same from Ignore's side
    assert changes == {"loop_ignore_flag": 3, "loop_swap_flag": 1}


def test_a_free_flag_writes_only_its_move_and_its_own_flag_writes_nothing():
    assert catalog.change(SWAP, {}, "zh", 4)[0] == {"loop_swap_flag": 4}
    assert catalog.change(IGNORE, {"loop_ignore_flag": 6}, "zh", 6)[0] == {}
    assert catalog.change(SWAP, {}, "ja", 3)[0] == {}                     # green is Swap's by default


@pytest.mark.parametrize("bad", [0, 8, "3", None, True])
def test_a_pick_that_isnt_one_of_ankis_seven_flags_is_refused(bad):
    with pytest.raises(ValueError):
        catalog.change(SWAP, {}, "ja", bad)


def test_a_flag_i_know_it_holds_is_never_a_moves_pick():
    # why: *I know it*'s blue would then count a Swap card as known (and Swap's and Ignore's never count, `_never`)
    settings = {"known_from_anki": ["suspended", "flag:4"]}
    with pytest.raises(ValueError):
        catalog.change(SWAP, settings, "ja", 4)
    assert 4 not in [v for v, _l, _line in catalog.options(IGNORE, settings, "ja")]
    assert [v for v, _l, _line in catalog.options(SWAP, settings, "ja")] == [1, 2, 3, 5, 6, 7]


def test_every_pick_from_every_pair_of_flags_leaves_the_two_moves_on_different_flags():
    # why: the rule holds whatever the two held before (a hand-edited clash included: the reader's view is swapped)
    for ignore, swap, row, new in itertools.product(range(1, 8), range(1, 8), (SWAP, IGNORE), range(1, 8)):
        settings = {"loop_ignore_flag": ignore, "loop_swap_flag": swap}
        after = _apply(settings, catalog.change(row, settings, "ja", new)[0])
        flags = review_loop.move_flags(after)
        mine = review_loop.SWAP if row is SWAP else review_loop.IGNORE
        assert flags[mine] == new and flags[review_loop.SWAP] != flags[review_loop.IGNORE], (ignore, swap, row.id, new)
        assert after.get("loop_ignore_flag") != after.get("loop_swap_flag")


@pytest.mark.parametrize("held", [{"loop_swap_flag": 5, "loop_ignore_flag": 5}, {"loop_swap_flag": True}])
def test_a_hand_edited_clash_shows_and_keeps_the_flags_the_reader_acts_on(held):
    # why (review S10 #1): a picker lit by the file's clash showed a flag the reader doesn't use, and a pick on the
    # other move silently moved Swap onto it
    flags = review_loop.move_flags(held)
    assert catalog.value(SWAP, held, "ja") == flags[review_loop.SWAP]
    assert catalog.value(IGNORE, held, "ja") == flags[review_loop.IGNORE]
    free = next(n for n in range(1, 8) if n not in flags.values())
    after = _apply(held, catalog.change(IGNORE, held, "ja", free)[0])
    assert review_loop.move_flags(after) == {review_loop.IGNORE: free, review_loop.SWAP: flags[review_loop.SWAP]}


def test_reset_this_chapter_puts_swap_back_even_when_i_know_it_held_its_green():
    # why (review S10 #2): Swap's default refused while *I know it* still held green: one Reset left Swap as it was
    settings = {"known_from_anki": ["flag:3"], "loop_swap_flag": 5, "loop_ignore_flag": 6}
    out = catalog.reset_changes(catalog.rows("flags"), settings, "ja")
    after = _apply(settings, out)
    assert review_loop.move_flags(after) == {review_loop.IGNORE: 1, review_loop.SWAP: 3}
    assert after["known_from_anki"] == ["suspended", "marked"]


def test_i_know_it_with_a_flag_is_read_back_as_all_three_at_once():
    # why: the "and" rule (`known_signal.terms`): a card counts only with every state pressed in on it
    changes, _update = catalog.change(KNOWN, {}, "ja", ["marked", "flag:4", "suspended"])
    assert changes == {"known_from_anki": ["suspended", "marked", "flag:4"], catalog.CHOSEN: True}
    assert known_signal.terms(changes) == ["suspended", "marked", "flag:4"]
    assert known_signal.carries(known_signal.terms(changes), changes).startswith("is:suspended tag:marked flag:4 ")
    off, _update = catalog.change(KNOWN, {"known_from_anki": ["suspended"]}, "zh", [])
    assert off == {"known_from_anki": [], catalog.CHOSEN: True}            # none pressed in: off


def test_the_moves_flags_never_count_as_known_whatever_i_know_it_holds():
    settings = {"loop_swap_flag": 5, "loop_ignore_flag": 2, "known_from_anki": ["suspended", "marked"]}
    query = known_signal.carries(known_signal.terms(settings), settings)
    assert "-flag:5" in query and "-flag:2" in query
    assert [v for v, _l, _line in catalog.options(KNOWN, settings, "ja") if v.startswith("flag:")] == \
        ["flag:1", "flag:3", "flag:4", "flag:6", "flag:7"]               # Swap's and Ignore's never on offer


def test_flags_rows_are_r7s_three_in_order_and_their_answer_names_the_moves():
    ids = [r.id for r in catalog.rows("flags") if not r.adv and r.id not in catalog.PICTURES]
    assert ids == ["loop_swap_flag", "loop_ignore_flag", "known_from_anki"]
    assert catalog.ROW["flags_picture"].when is catalog._never         # r7 draws none: hidden


# --- Ahead ------------------------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("start", setup_wizard.starts())
def test_each_start_written_by_setups_own_writes_lights_its_own_tile(language, start):
    # why: *Your start* and the page can't disagree — the tile is lit by the very values setup writes
    other = "zh" if language == "ja" else "ja"
    settings = {"connect_backlog_cap": {other: 120}, setup_wizard.PRESTUDIED_KEY: False}
    changes = setup_wizard._start_writes({"start": start}, settings, language)
    after = _apply(settings, changes)
    line = setup_wizard.START_SIZES[start][0]
    assert catalog.ahead_start(after, language, line) == start
    assert catalog.ahead_start(after, language, None) == start                # the line not read yet: any
    assert cap_of(after["connect_backlog_cap"], other) == 120                   # the other language's cap kept
    on = dict(after, connect_enabled=True)                                     # (no cards made: no start to name)
    assert catalog.answers(on, language, {"mine_line": line})["ahead"] == S.ANSWERS["ahead"][start]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_hand_set_start_lights_no_tile(language):
    full = setup_wizard._start_writes({"start": "full"}, {}, language)
    assert catalog.ahead_start(full, language, 7) is None                       # the line moved by hand
    hand = {"connect_backlog_cap": {language: 120}}
    assert catalog.ahead_start(hand, language, 20) is None
    assert catalog.answers(dict(hand, connect_enabled=True), language, {"mine_line": 20})["ahead"] == \
        S.ANSWERS["ahead_cap"].format(n=120)
    small_on = dict(setup_wizard._start_writes({"start": "small"}, {}, language), connect_prestudied_only=True)
    assert catalog.ahead_start(small_on, language, 3) is None                   # small's sizes, but pre-studied
    assert catalog.answers(dict(small_on, connect_enabled=True), language, {"mine_line": 3})["ahead"] == \
        S.ANSWERS["ahead"]["prestudied"]


def test_aheads_tiles_are_its_picture_and_the_values_they_write_sit_in_the_fold():
    rows = catalog.rows("ahead")
    assert rows[0].id == "ahead_picture" and catalog.FILLED_BY["ahead_picture"] == "app.qt.settings_ch_flags"
    assert catalog.visible(rows[0], {"connect_enabled": True}, "ja", frozenset())
    assert all(catalog.ROW[r].adv for r in ("mine_line", "connect_prestudied_only", "connect_backlog_cap"))
    assert not any(catalog.ROW[r].adv for r in ("new_cards_a_day", "connect_open_anki"))
