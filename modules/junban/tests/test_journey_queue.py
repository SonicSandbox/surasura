# SPDX-License-Identifier: GPL-3.0-or-later
"""順's record keeps Anki's new cards as its run left them, for the journey's end card (PRESTUDY-SHOW): the order is the
plan's own, the limit the one the run's checks read — no request of its own, and none kept from a run that failed or
was put back (a place that isn't so would promise a card the wrong day)."""
from modules.junban import reposition, undo
from modules.junban.tests.test_journey_helpers import _the_scene
from modules.junban.tests.test_reposition import _patched, _settings


def test_the_record_holds_the_cards_in_the_order_anki_serves_them_now(tmp_path):
    fake = _the_scene(tmp_path)
    with _patched(fake):
        report = reposition.run(_settings())
        assert report["ok"], report["problems"]
        stats = report["stats"]
        want = [stats["note_by_card"][row.card_id] for row in sorted(stats["order"], key=lambda r: r.position)]
        assert len(want) == 4 and undo.load_queue("ja") == [(stats["per_day"][stats["decks"][0]], want)]
        assert reposition.run(_settings())["ok"]                    # nothing to move: the same record, kept fresh
        assert undo.load_queue("ja")[0][1] == want
        assert reposition.restore(_settings())["ok"]
    assert undo.load_queue("ja") is None                            # put back: the order it left is gone


def test_each_deck_has_its_own_limit_and_one_with_none_read_is_left_out():
    class Row:
        def __init__(self, card_id, deck):
            self.card_id, self.deck = card_id, deck
    stats = {"decks": ["日本語", "中文", "本"], "per_day": {"日本語": 10, "中文": 5, "本": None},
             "note_by_card": {1: 11, 2: 12, 3: 13, 4: 14},
             "order": [Row(1, "日本語"), Row(2, "中文"), Row(3, "日本語"), Row(4, "本")]}
    assert reposition._new_queue(stats) == [{"per_day": 10, "notes": [11, 13]}, {"per_day": 5, "notes": [12]}]
    stats["decks"] = ["日本語"]                                      # one deck in scope: its subdecks' cards are its own
    assert reposition._new_queue(stats) == [{"per_day": 10, "notes": [11, 12, 13, 14]}]
    assert reposition._new_queue({}) == []


def test_a_run_that_left_cards_unplaced_keeps_no_queue(tmp_path, monkeypatch):
    fake = _the_scene(tmp_path)
    real = reposition._run
    monkeypatch.setattr(reposition, "_run", lambda *a, **k: {**real(*a, **k), "left": [1]})
    with _patched(fake):
        assert reposition.run(_settings())["ok"]
    assert undo.load_helpers("ja")[1] == {"眼鏡": "散歩"} and undo.load_queue("ja") is None
