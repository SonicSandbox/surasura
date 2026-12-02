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


# --- the review's fixes (session 2) ------------------------------------------------------------------------------- #
def test_a_word_whose_other_lines_are_in_episodes_already_tried_says_tried_not_video_not_found(placed):
    # why: a retry (or a wait before TRIES) of a word whose other lines sit in episodes Swap already cut and that made no
    # card said "whose video wasn't found" — those videos were found; Swap's picker skipped them as tried
    here, there = _write("ja", "第01話.srt", [HARD]), _write("ja", "第02話.srt", ["……", EASY])
    _place(placed, here, 1)
    _place(placed, there, 2)
    _plan("ja", [here, there], {BOUKEN: [(0, 0, HARD, 3), (1, 1, EASY, 0)]})
    assert sentences.why_none("ja", BOUKEN, [HARD], tried=[2]) == sentences.TRIED == swap.TRIED
    assert sentences.why_none("ja", BOUKEN, [HARD], tried=[7]) == sentences.NO_VIDEO, "another episode tried: as before"


def test_no_list_or_a_list_that_cant_be_read_says_none_now_never_not_listed(placed, monkeypatch):
    # why: with no plan file (no Generate yet) or one held open, every waiting word said "it isn't in your word list as
    # written" — a reason it may not be
    here = _write("ja", "第01話.srt", [HARD])
    _place(placed, here, 1)
    assert sentences.why_none("ja", BOUKEN, [HARD]) == sentences.NONE_NOW, "no plan file"
    _plan("ja", [here], {BOUKEN: [(0, 0, HARD, 3)]})
    sentences._KEPT.clear()
    from app import plan_engine
    monkeypatch.setattr(plan_engine, "candidates", lambda path, language: None)     # (held open: the read failed)
    assert sentences.why_none("ja", ("好きになる", ""), ["誰が好きになるの？"]) == sentences.NONE_NOW


def test_a_failing_type_look_says_none_now_and_the_ask_still_waits(placed, monkeypatch):
    here, there = _write("ja", "第01話.srt", [HARD]), _write("ja", "第02話.srt", ["……", EASY])
    _place(placed, here, 1)
    _place(placed, there, 2)
    _plan("ja", [here, there], {BOUKEN: [(0, 0, HARD, 3), (1, 1, EASY, 0)]})
    from app.connect import library

    def broken(item):
        raise OSError("the store is busy")
    monkeypatch.setattr(library, "text_only", broken)
    assert sentences.why_none("ja", BOUKEN, [HARD]) == sentences.NONE_NOW


def test_a_generate_written_while_the_picker_ran_still_makes_the_wait_due(ledger, monkeypatch):
    # why: the try's time was stamped after the picker read the list, so a Generate that replaced the list meanwhile
    # looked older than the try and the word waited 6 h on a list it never read
    _lists("ja")
    _queued("ja", BOUKEN[0])
    results = get_user_file("results")
    os.makedirs(results, exist_ok=True)
    table = os.path.join(results, sentence_table.TABLE_FILE)
    calls = []

    def picker(*a, **k):
        calls.append(1)
        if len(calls) == 1:                     # a Generate lands while the first pick runs (past a file time's
            time.sleep(0.05)                    # ... coarse clock on Windows, ~16 ms: a real Generate takes seconds)
            with open(table, "wb") as f:
                f.write(b"\0")
            time.sleep(0.02)
    monkeypatch.setattr(swap, "choose_line", picker)
    monkeypatch.setattr(sentences, "why_none", lambda *a, **k: sentences.ONE_LINE)
    monkeypatch.setattr(swap, "_avoid", lambda ledger, row, anki: [HARD])
    swap.look(Steps(), ledger, "ja", anki=Anki(), files=5)
    swap.look(Steps(), ledger, "ja", anki=Anki(), files=5)
    assert len(calls) == 2, "the Generate came after the try began: tried again"
    swap.look(Steps(), ledger, "ja", anki=Anki(), files=5)
    assert len(calls) == 2, "and once only"


def test_a_word_with_lines_in_books_and_in_an_episode_says_video_not_found_not_books(placed):
    # why: a mixed word — a book line can't be cut now, but an episode's could be once its video is found: the reason
    # the learner can act on is the video's
    book = _write("ja", "冒険の本 第01巻.txt", [EASY])
    here, there = _write("ja", "第01話.srt", [HARD]), _write("ja", "第02話.srt", ["……", THIRD])
    _place(placed, book, 3, text="text")
    _place(placed, here, 1)
    _place(placed, there, 2)
    _plan("ja", [here, book, there], {BOUKEN: [(0, 0, HARD, 3), (1, 0, EASY, 0), (2, 1, THIRD, 1)]})
    assert sentences.why_none("ja", BOUKEN, [HARD]) == sentences.NO_VIDEO


def test_swap_hands_its_tried_episodes_to_the_reason(ledger, placed, monkeypatch):
    # the whole path: an ask whose one other episode was tried already (it made no card) waits as TRIED, never as
    # "video not found" — the episode's video was there
    here, there = _write("ja", "第01話.srt", [HARD]), _write("ja", "第02話.srt", ["……", EASY])
    _place(placed, here, 1)
    _place(placed, there, 2)
    _plan("ja", [here, there], {BOUKEN: [(0, 0, HARD, 3), (1, 1, EASY, 0)]})
    _lists("ja")
    _queued("ja", BOUKEN[0])
    monkeypatch.setattr(swap, "_avoid", lambda ledger, row, anki: [HARD])

    class NoVideo(Steps):
        def video(self, lang, job):
            return None
    swap.look(NoVideo(), ledger, "ja", anki=Anki(), files=2)         # (the ask's record: it waits, the video lost)
    swap._set(ledger, swap._rows(ledger, "1 = 1")[0]["id"], tried="[2]", tried_at=None)    # episode 2 cut since
    swap.look(Steps(), ledger, "ja", anki=Anki(), files=2)
    row = swap._rows(ledger, "1 = 1")[0]
    assert (row["state"], row["why"]) == (swap.WAITS, swap.TRIED)
