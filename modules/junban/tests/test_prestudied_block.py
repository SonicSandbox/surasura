# SPDX-License-Identifier: GPL-3.0-or-later
"""PRESTUDY-ORDER (3.0.30): what the pre-studied block leaves as it was — Junban's other promises, each beside it.

The block itself, day by day under a limit, is `tests/connect/test_prestudy_order.py` (the page, the store, the ledger).
Here the rounds are handed in (`reposition.prestudied_rounds`), on a scene where a wrong place would show:

- the unlocking word first: a block's card still gets the word its sentence needs right before it, from outside the
  block or from a later round, and never a chain;
- your own cards and *Study its cards first* stay ahead; two shows at once take turns after the block;
- each study order rules inside a round and after the block;
- a known word stays last, a card whose word left the list ends its round, a click takes a card out of the block.

What a wrong answer costs: a card met before the word it needs, or a round split by cards nobody pre-studied.
"""
import pytest

from modules.junban import connect, pins, plan as P, reposition
from modules.junban.tests.connect_scene import CONNECT_TAG, scene, settings
from modules.junban.tests.test_reposition import _known, _patched, _results
from modules.junban.tests.test_side_by_side_runs import SIDE, _fake

# the list's order: 冒険, 散歩, 手紙, 眼鏡, 財布 (one file each)
LIST = ["冒険", "散歩", "手紙", "眼鏡", "財布"]
PLAIN = {"冒険": "冒険が始まった。", "散歩": "毎日散歩に行く。", "手紙": "手紙を持つ。", "眼鏡": "眼鏡を毎日かける。",
         "財布": "財布を持って行く。"}


def _deck(tmp_path, listed=LIST, **sentences):
    fake = scene(tmp_path, [(word, sentences.get(word, PLAIN[word]), 5000, [CONNECT_TAG], 0) for word in reversed(LIST)])
    rows = [(n, word, word, 100 - n, 5) for n, word in enumerate(listed, 1)]
    _results(tmp_path, progressive=rows, library={}, floor=1,
             priority=[(w, w, 100 - n, 5) for n, w in enumerate(reversed(listed))])      # by leverage: the other way
    _known(tmp_path, ["持つ", "行く", "毎日", "始まる"])
    return fake


def _rounds(monkeypatch, *rounds):
    monkeypatch.setattr(reposition, "prestudied_rounds", lambda language: [frozenset(r) for r in rounds])


def _planned(fake, **over):
    with _patched(fake):
        return reposition.dry_run(settings(**over))[1]


def _words(stats):
    return [row.word for row in stats["order"]]


def test_no_pre_studied_episode_is_the_plan_it_always_was(tmp_path, monkeypatch):
    """No mark, or rounds with no card here: every row as without the block."""
    plain = _planned(_deck(tmp_path))
    assert _words(plain) == LIST
    _rounds(monkeypatch, ["図書館"], [])
    assert _planned(_deck(tmp_path))["order"] == plain["order"]


def test_connect_off_reads_no_round(tmp_path, monkeypatch):
    _rounds(monkeypatch, ["財布"])
    assert _words(_planned(_deck(tmp_path), preview=False)) == LIST


@pytest.mark.parametrize("order, inside, after", [("content", ["手紙", "財布"], ["冒険", "眼鏡"]),
                                                  ("priority", ["財布", "手紙"], ["眼鏡", "冒険"])])
def test_each_study_order_rules_inside_a_round_and_after_the_block(tmp_path, monkeypatch, order, inside, after):
    """The rounds stay in the order pre-studied under both; the words of a round and the rest follow the setting."""
    _rounds(monkeypatch, ["散歩"], ["財布", "手紙"])
    stats = _planned(_deck(tmp_path), junban_order=order)
    assert _words(stats) == ["散歩"] + inside + after
    assert stats["order"][0].why.startswith("pre-studied · list #")
    assert not stats["order"][-1].why.startswith("pre-studied")


def test_the_unlocking_word_is_brought_into_the_block_from_outside_it(tmp_path, monkeypatch):
    """財布's sentence needs 散歩, which the list has earlier: without the block it came first by itself. The block would
    leave it behind, so it is brought right before 財布."""
    _rounds(monkeypatch, ["財布"])
    stats = _planned(_deck(tmp_path, 財布="財布を持って散歩に行く。"))
    assert _words(stats) == ["散歩", "財布", "冒険", "手紙", "眼鏡"]
    assert stats["order"][0].why == "first, for 財布 · list #2"
    assert stats["ready_first"]["helps"] == {"散歩": "財布"}


def test_the_unlocking_word_is_brought_forward_from_a_later_round(tmp_path, monkeypatch):
    _rounds(monkeypatch, ["冒険", "財布"], ["手紙", "散歩"])
    assert _words(_planned(_deck(tmp_path, 財布="財布を持って散歩に行く。"))) == ["冒険", "散歩", "財布", "手紙", "眼鏡"]


def test_a_word_of_an_earlier_round_is_learned_by_then(tmp_path, monkeypatch):
    _rounds(monkeypatch, ["財布"], ["散歩"])
    stats = _planned(_deck(tmp_path, 散歩="散歩に財布を持って行く。"))
    assert _words(stats)[:2] == ["財布", "散歩"]
    assert stats["ready_first"] == {"pulled": 0, "kept": 0, "helps": {}}


def test_a_word_of_two_rounds_comes_with_the_first(tmp_path, monkeypatch):
    """財布 is met in both episodes: learned with the one pre-studied first, never held back to the later one."""
    _rounds(monkeypatch, ["財布", "手紙"], ["財布", "散歩"])
    assert _words(_planned(_deck(tmp_path))) == ["手紙", "財布", "散歩", "冒険", "眼鏡"]


def test_a_pressed_card_of_an_episode_taken_out_stays_first_though_pre_studied(tmp_path, monkeypatch):
    """*Take its new cards out* on a pre-studied episode, 手紙 and 眼鏡 no longer on the list: such cards go to the back,
    but never one asked for by name (as without the block). Not taken out, a pressed card keeps its round's place."""
    _rounds(monkeypatch, ["手紙", "眼鏡", "財布"])
    fake = _deck(tmp_path, listed=["冒険", "散歩", "財布"])
    out, other = fake.card_of("手紙")["cardId"], fake.card_of("眼鏡")["cardId"]
    monkeypatch.setattr(reposition, "_asked_first", lambda language, cards: [out])
    assert _words(_planned(fake)) == ["財布", "眼鏡", "手紙", "冒険", "散歩"]
    monkeypatch.setattr(connect, "PINS", True)
    monkeypatch.setattr(pins, "out_cards", lambda *a, **k: {out: [1], other: [1]})
    assert _words(_planned(fake)) == ["手紙", "財布", "冒険", "散歩", "眼鏡"]


def test_a_chain_is_never_dragged_into_the_block(tmp_path, monkeypatch):
    """財布 needs 眼鏡, whose own card needs 散歩: never two cards in front (the rule's "no chains"). 財布 keeps its place
    and says so."""
    _rounds(monkeypatch, ["財布"])
    stats = _planned(_deck(tmp_path, 財布="財布と眼鏡を持って行く。", 眼鏡="眼鏡をかけて散歩に行く。"))
    assert _words(stats) == ["財布", "冒険", "散歩", "手紙", "眼鏡"]
    assert stats["order"][0].why.startswith("needs 眼鏡 too")


def test_a_list_word_with_no_card_never_keeps_the_unlocking_word_away(tmp_path, monkeypatch):
    """手紙 has no card and stands above 財布 on the list: counted as before (by the list), so 散歩 still comes first."""
    _rounds(monkeypatch, ["財布"])
    fake = _deck(tmp_path, 財布="財布と手紙を持って散歩に行く。")
    fake.cards.pop(fake.card_of("手紙")["cardId"])
    assert _words(_planned(fake)) == ["散歩", "財布", "冒険", "眼鏡"]


def test_your_own_cards_and_a_pinned_episode_stay_ahead_of_the_block(tmp_path, monkeypatch):
    """手紙 mined by hand since Connect's first card, 冒険 of an episode under *Study its cards first*."""
    _rounds(monkeypatch, ["財布", "眼鏡"])
    fake = _deck(tmp_path)
    mine = fake.notes[fake.card_of("手紙")["note"]]
    mine["tags"] = []
    monkeypatch.setattr(connect, "PINS", True)
    monkeypatch.setattr(pins, "groups", lambda *a, **k: [[fake.card_of("冒険")["cardId"]]])
    assert _words(_planned(fake)) == ["冒険", "手紙", "眼鏡", "財布", "散歩"]


def test_two_shows_at_once_take_turns_after_the_block(tmp_path, monkeypatch):
    """老婆 (show B's, file 3) pre-studied: it leads and takes no turn. The turns then go on, A and B, as before."""
    monkeypatch.setattr(connect, "PINS", True)
    monkeypatch.setattr(pins, "read", lambda language: ([], {}, {}, set()))
    monkeypatch.setattr(pins, "read_side", lambda language: SIDE)
    over = dict(connect_every_word=True, junban_later_suspend=False)
    plain = _planned(_fake(tmp_path), **over)
    _rounds(monkeypatch, ["老婆"])
    stats = _planned(_fake(tmp_path), **over)
    head = [row.word for row in stats["order"] if row.tier == "yours"]
    assert _words(stats) == head + ["老婆"] + [w for w in _words(plain) if w not in head + ["老婆"]]
    assert stats["woven"] == plain["woven"] - 1
    assert stats["side_picks"] == plain["side_picks"], "the title still counts it as a card it has"


def test_a_known_word_stays_last_and_a_word_gone_from_the_list_ends_its_round(tmp_path, monkeypatch):
    """手紙 known since; 冒険's word no longer on the list (Surasura's own card: at the back without the block)."""
    _rounds(monkeypatch, ["冒険", "手紙", "眼鏡"])
    fake = _deck(tmp_path, listed=LIST[1:])
    _known(tmp_path, ["持つ", "行く", "毎日", "始まる", "手紙"])
    stats = _planned(fake)
    assert _words(stats) == ["眼鏡", "冒険", "散歩", "財布", "手紙"]
    assert not stats["later"].get("suspend"), "Surasura's own card is never set aside"


def test_a_click_in_the_preview_keeps_the_block_and_takes_the_clicked_card_out(tmp_path, monkeypatch):
    """`replan` works from the rows alone: the same order, less the card clicked off."""
    _rounds(monkeypatch, ["財布", "眼鏡"], ["手紙"])
    rows = _planned(_deck(tmp_path))["order"]
    assert [r.word for r in P.replan(rows)[1]["order"]] == ["眼鏡", "財布", "手紙", "冒険", "散歩"]
    clicked = next(r.card_id for r in rows if r.word == "眼鏡")
    after = P.replan(rows, exclude={clicked})[1]["order"]
    assert [r.word for r in after][:2] == ["財布", "手紙"] and after[-1].word == "眼鏡"
