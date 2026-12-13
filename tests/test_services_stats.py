"""The Stats page's figures (Sonic's feature 1, 2026-12-13): read only from what Surasura already keeps — no new
stored data. Four figures, each from one existing source, counted here by plain rules the window only draws:

- **Words known over time:** KnownWord.json's entries, each with its `created` (the date the word became known,
  `anki_sync._entry`); a word once however many entries it has, at its earliest date; by month, running total.
- **Cards made:** the library store's `made_words` rows (`made_at`), by month.
- **Hours watched:** the watched items, each its file's hours by `word_selection.file_hours`' rule, by the month of
  `watched_at` (NULL before Kura-WD's dates: counted, under *before dates*).
- **Coverage per show:** each show's items' newest-Generate snapshot (the growth table's `last`), summed known over
  summed counted as the window's own row does (`view_rows.pct_of`), in library order.
"""
import pytest

from app.services import stats


# --- words known over time ------------------------------------------------------------------------------------------ #
def _known(word, created, status="KNOWN"):
    return {"dictForm": word, "knownStatus": status, "created": created}


def test_known_words_count_by_the_month_they_became_known_as_a_running_total():
    entries = [_known("冒険", "2026-10-03T09:00:00"), _known("準備", "2026-10-20T21:15:00"),
               _known("授業", "2026-12-01T08:00:00")]
    assert stats.known_over_time(entries) == {"total": 3, "undated": 0,
                                              "months": [["2026-10", 2], ["2026-11", 2], ["2026-12", 3]]}


def test_a_word_known_again_counts_once_at_its_first_date():
    # still learning, then known again: the sync appends a second entry (its own `created`), the word is one
    entries = [_known("冒険", "2026-11-05T10:00:00"), _known("冒険", "2026-10-01T10:00:00"),
               _known("準備", "2026-11-06T10:00:00")]
    assert stats.known_over_time(entries) == {"total": 2, "undated": 0, "months": [["2026-10", 1], ["2026-11", 2]]}


def test_only_known_entries_count_and_a_word_with_no_readable_date_is_counted_before_the_dates():
    entries = [_known("冒険", "2026-11-05T10:00:00"), _known("文化祭", "2026-11-05T10:00:00", status="TRACKED"),
               _known("準備", None), _known("授業", "someday"), _known("夜市", 1762300800000)]   # ms: 2025-11-05
    out = stats.known_over_time(entries)
    assert out["total"] == 4 and out["undated"] == 2
    # the undated words are there from the start: every month's running total holds them
    assert out["months"] == [["2025-11", 3], ["2025-12", 3], ["2026-01", 3], ["2026-02", 3], ["2026-03", 3],
                             ["2026-04", 3], ["2026-05", 3], ["2026-06", 3], ["2026-07", 3], ["2026-08", 3],
                             ["2026-09", 3], ["2026-10", 3], ["2026-11", 4]]


def test_no_known_words_is_an_empty_figure():
    assert stats.known_over_time([]) == {"total": 0, "undated": 0, "months": []}
    assert stats.known_over_time(None) == {"total": 0, "undated": 0, "months": []}


# --- cards made ----------------------------------------------------------------------------------------------------- #
def test_cards_made_count_by_month_with_a_gap_month_shown_as_none():
    made = ["2026-10-02T10:00:00", "2026-10-30T10:00:00", "2026-12-02T10:00:00", None]
    assert stats.made_over_time(made) == {"total": 4, "undated": 1,
                                          "months": [["2026-10", 2], ["2026-11", 0], ["2026-12", 1]]}
    assert stats.made_over_time([]) == {"total": 0, "undated": 0, "months": []}


# --- hours watched -------------------------------------------------------------------------------------------------- #
def _item(n, watched=1, at=None, work=1, ord_=None):
    return {"id": n, "rel_path": f"Show/ep{n:02}.srt", "watched": watched, "watched_at": at, "work_id": work,
            "ord": ord_ if ord_ is not None else n}


def test_hours_watched_sum_each_watched_files_hours_by_the_month_it_was_watched():
    items = [_item(1, at="2026-10-04T20:00:00"), _item(2, at="2026-10-05T20:00:00"), _item(3, at="2026-11-01T20:00:00"),
             _item(4, watched=0), _item(5, at=None)]
    hours = {"Show/ep01.srt": 0.4, "Show/ep02.srt": 0.4, "Show/ep03.srt": 0.5, "Show/ep04.srt": 9.0,
             "Show/ep05.srt": 0.25}
    out = stats.hours_watched(items, hours.get)
    assert out == {"total": pytest.approx(1.55), "undated": pytest.approx(0.25),
                   "months": [["2026-10", pytest.approx(0.8)], ["2026-11", pytest.approx(0.5)]]}


def test_a_watched_file_with_no_hours_known_adds_nothing():
    out = stats.hours_watched([_item(1, at="2026-10-04T20:00:00")], lambda path: None)
    assert out == {"total": 0.0, "undated": 0.0, "months": [["2026-10", 0.0]]}


# --- coverage per show ---------------------------------------------------------------------------------------------- #
def test_coverage_per_show_sums_known_over_counted_of_its_items_in_library_order():
    items = [_item(1, work=2, ord_=1), _item(2, work=2, ord_=2), _item(3, work=1, ord_=3), _item(4, work=3, ord_=4)]
    works = {1: {"id": 1, "title": "星屑ステーション"}, 2: {"id": 2, "title": "夜市の味"}, 3: {"id": 3, "title": "空"}}
    last = {1: {"known": 900, "counted": 1000}, 2: {"known": 950, "counted": 1000}, 3: {"known": 45, "counted": 50}}
    # show 2: 1850 / 2000 = 92.5 %; show 1: 45 / 50 = 90 %; show 3: no snapshot (never Generated) — left out
    assert stats.coverage_by_show(items, works, last) == [[2, "夜市の味", 92.5, 1850, 2000],
                                                          [1, "星屑ステーション", 90.0, 45, 50]]


def test_coverage_leaves_out_a_show_with_nothing_counted_and_a_work_it_cannot_name():
    items = [_item(1, work=1), _item(2, work=9)]
    works = {1: {"id": 1, "title": "空"}}
    last = {1: {"known": 0, "counted": 0}, 2: {"known": 5, "counted": 10}}
    assert stats.coverage_by_show(items, works, last) == []
    assert stats.coverage_by_show([], {}, {}) == []
