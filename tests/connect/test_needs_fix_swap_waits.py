"""NEEDS-FIX (3.0.22): a waiting swap says each word's own reason, and is tried again after each Generate.

The report: *No other sentence yet for 4 words* named none of them and said "one sentence only" for all four, while two
were said dozens of times — in books (one 65 lines, 64 of them in books; one 28, all in books). `sentences.why_none`
asks the one picker again, for every line it can read, only once an ask gave nothing; Swap keeps the answer as the
wait's why (`swap._start`), the TRIES path its own (`TRIED`); *Needs you* names each word with it. A wait is looked at
again once a Generate wrote the list since its last try (`swap._due`), not only after 6 h.

What a wrong answer costs a learner: a card that names no word, a reason that isn't true ("one sentence only" for a
word said 66 times), or a swap that waits 6 hours after the Generate that gave it a line. Real Japanese lines; the
plan file as a Generate leaves it (Kantan-SD's helpers); the ledger is real."""
import os
import time

import pytest

from app import sentence_table
from app.connect import sentences, swap
from app.path_utils import get_user_file
from app.services import needs
from tests.connect.test_kantan_sd_list import BOUKEN, EASY, HARD, placed  # noqa: F401
from tests.connect.test_kantan_sd_list import _place, _plan, _write
from tests.connect.test_kantan_sl_swap import Anki, Steps, _lists, _queued, ledger  # noqa: F401

THIRD = "壮絶な冒険の話を聞いた。"            # a third line that says 冒険 (real Japanese, as the others)


@pytest.fixture(autouse=True)
def _fresh():
    sentences._KEPT.clear()
    yield
    sentences._KEPT.clear()


def test_a_word_said_only_in_its_old_cards_line_is_one_line(placed):
    here = _write("ja", "第01話.srt", [HARD])
    _place(placed, here, 1)
    _plan("ja", [here], {BOUKEN: [(0, 0, HARD, 3)]})
    assert sentences.why_none("ja", BOUKEN, [HARD]) == sentences.ONE_LINE


def test_a_word_whose_other_lines_are_all_in_books_says_books_not_one_line(placed):
    # why: the report's 大男 and 切り倒す — dozens of lines, all in books: "one sentence only" was false
    book, other = _write("ja", "冒険の本 第01巻.txt", [EASY, THIRD]), _write("ja", "第01話.srt", [HARD])
    _place(placed, book, 1, text="text")
    _place(placed, other, 2)
    _plan("ja", [other, book], {BOUKEN: [(0, 0, HARD, 3), (1, 0, EASY, 0), (1, 1, THIRD, 1)]})
    assert sentences.why_none("ja", BOUKEN, [HARD]) == sentences.IN_BOOKS


def test_a_word_with_other_lines_in_episodes_says_its_video_wasnt_found(placed):
    here, there = _write("ja", "第01話.srt", [HARD]), _write("ja", "第02話.srt", ["……", EASY])
    _place(placed, here, 1)
    _place(placed, there, 2)
    _plan("ja", [here, there], {BOUKEN: [(0, 0, HARD, 3), (1, 1, EASY, 0)]})
    assert sentences.why_none("ja", BOUKEN, [HARD]) == sentences.NO_VIDEO


def test_a_phrase_or_another_spelling_the_list_has_no_row_for_is_not_listed(placed):
    # why: 好きになる (a phrase) and 投げつける (the list holds 投げ付ける) — nothing anywhere to pick from
    here = _write("ja", "第01話.srt", [HARD])
    _place(placed, here, 1)
    _plan("ja", [here], {BOUKEN: [(0, 0, HARD, 3)]})
    assert sentences.why_none("ja", ("好きになる", ""), ["誰が好きになるの？"]) == sentences.NOT_LISTED


def test_a_picker_that_fails_says_none_now_never_raises(monkeypatch):
    def broken(*a, **k):
        raise OSError("the store is busy")
    monkeypatch.setattr(sentences, "choose", broken)
    assert sentences.why_none("ja", BOUKEN, [HARD]) == sentences.NONE_NOW


def test_the_waiting_card_names_each_word_with_its_own_reason():
    record = {"made": [], "waits": [{"id": 1, "word": "大男", "why": sentences.IN_BOOKS},
                                    {"id": 2, "word": "投げつける", "why": sentences.NOT_LISTED},
                                    {"id": 3, "word": "切り倒す", "why": swap.TRIED},
                                    {"id": 4, "word": "好きになる", "why": swap.NO_LINE}]}      # (kept before reasons)
    entries = needs._swap_entries({"swaps": record}, frozenset())
    assert [e.kind for e in entries] == [needs.SWAP_WAITS]
    e = entries[0]
    assert e.title == "No other sentence yet for 4 words you swapped."
    assert [ln.text for ln in e.lines] == [
        "「大男」: its other sentences are all in books, and no card can be made from them now",
        "「投げつける」: it isn't in your word list as written (a phrase, or another spelling)",
        "「切り倒す」: the episodes tried made no card from it",
        "「好きになる」: no other sentence found yet"]
    assert "one sentence only" not in e.say


def test_a_swap_whose_other_lines_cant_be_cut_waits_with_that_reason_on_the_card(ledger, placed, monkeypatch):
    # the whole path: Connect's look asks the picker (nothing it can cut), keeps the picker's reason, the record
    # carries it, the card says it
    here, there = _write("ja", "第01話.srt", [HARD]), _write("ja", "第02話.srt", ["……", EASY])
    _place(placed, here, 1)
    _place(placed, there, 2)
    _plan("ja", [here, there], {BOUKEN: [(0, 0, HARD, 3), (1, 1, EASY, 0)]})
    _lists("ja")
    _queued("ja", BOUKEN[0])
    monkeypatch.setattr(swap, "_avoid", lambda ledger, row, anki: [HARD])

    class NoVideo(Steps):
        def video(self, lang, job):
            return None                         # (the episode's video wasn't found)
    swap.look(NoVideo(), ledger, "ja", anki=Anki(), files=2)
    row = swap._rows(ledger, "1 = 1")[0]
    assert (row["state"], row["why"]) == (swap.WAITS, sentences.NO_VIDEO)
    record = swap.status_of(ledger.conn, "ja")
    assert record["waits"] == [{"id": row["id"], "word": "冒険", "why": sentences.NO_VIDEO}]
    line = needs._swap_entries({"swaps": record}, frozenset())[0].lines[0].text
    assert line == "「冒険」: its other sentences are in episodes whose video wasn't found"


def test_a_waiting_swap_is_tried_again_after_a_generate_not_only_after_six_hours(ledger, monkeypatch):
    # why: the report asked at 19:07 and Generated at 19:38; the swap still waited 42 h later — the picker reads
    # Generate's list, so a Generate since the last try makes it due
    _lists("ja")
    _queued("ja", BOUKEN[0])
    calls = []
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: calls.append(1))
    monkeypatch.setattr(sentences, "why_none", lambda *a, **k: sentences.ONE_LINE)
    monkeypatch.setattr(swap, "_avoid", lambda ledger, row, anki: [HARD])
    swap.look(Steps(), ledger, "ja", anki=Anki(), files=5)
    swap.look(Steps(), ledger, "ja", anki=Anki(), files=5)
    assert len(calls) == 1, "nothing new: not tried again"
    results = get_user_file("results")
    os.makedirs(results, exist_ok=True)
    table = os.path.join(results, sentence_table.TABLE_FILE)
    with open(table, "wb") as f:
        f.write(b"\0")
    later = swap._rows(ledger, "1 = 1")[0]["tried_at"] + 0.001      # (written just after the try: a Generate since)
    os.utime(table, (later, later))
    swap.look(Steps(), ledger, "ja", anki=Anki(), files=5)
    assert len(calls) == 2, "a Generate since its last try: tried again"
    swap.look(Steps(), ledger, "ja", anki=Anki(), files=5)
    assert len(calls) == 2, "and once only for that Generate"


def test_due_counts_a_generate_only_after_the_last_try_and_an_unreadable_list_changes_nothing(monkeypatch):
    row = {"tried_at": time.time(), "tried_files": 5}
    assert not swap._due(row, 5, None) and not swap._due(row, 5, row["tried_at"] - 1)
    assert swap._due(row, 5, row["tried_at"] + 1) and swap._due(row, 6, None)

    def held(path):
        raise OSError("held open")
    monkeypatch.setattr(swap.os.path, "getmtime", held)
    assert swap._generated_at() is None
