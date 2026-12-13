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
    assert stats.coverage_by_show(items, works, last) == [["w2", "夜市の味", 92.5, 1850, 2000],
                                                          ["w1", "星屑ステーション", 90.0, 45, 50]]


def test_coverage_leaves_out_a_show_with_nothing_counted():
    items = [_item(1, work=1)]
    last = {1: {"known": 0, "counted": 0}}
    assert stats.coverage_by_show(items, {1: {"id": 1, "title": "空"}}, last) == []
    assert stats.coverage_by_show([], {}, {}) == []


def test_coverage_names_and_groups_shows_as_the_window_does():
    # a work with no title, only its channel; a folder of loose files with no work (one show); a lone file
    items = [dict(_item(1, work=1), parent_folder="夜市"), dict(_item(2, work=None), parent_folder="冒険"),
             dict(_item(3, work=None), parent_folder="冒険"),
             dict(_item(4, work=None), parent_folder=None, rel_path="授業.srt", title=None)]
    works = {1: {"id": 1, "title": None, "youtube_channel": "台北チャンネル"}}
    last = {1: {"known": 8, "counted": 10}, 2: {"known": 3, "counted": 4}, 3: {"known": 3, "counted": 4},
            4: {"known": 1, "counted": 2}}
    assert stats.coverage_by_show(items, works, last) == [["w1", "台北チャンネル", 80.0, 8, 10],
                                                          ["f冒険", "冒険", 75.0, 6, 8], ["f4", "授業", 50.0, 1, 2]]


# --- the reader, on a real store ------------------------------------------------------------------------------------ #
import hashlib  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402

from app import library_store as ls  # noqa: E402
from tests.test_library_store_support import LANGUAGES, migrated, roots  # noqa: E402


class _Tokens:
    """A token store reader: each watched file's (seconds, spoken, chars), as `token_index.Store.lengths_by_path`."""
    def __init__(self, lengths):
        self.lengths, self.closed = lengths, False

    def lengths_by_path(self, paths):
        return {p: self.lengths[p] for p in paths if p in self.lengths}

    def close(self):
        self.closed = True


def _hashes(*paths):
    out = {}
    for p in paths:
        for suffix in ("", "-wal"):
            if os.path.exists(p + suffix):
                with open(p + suffix, "rb") as f:
                    out[p + suffix] = hashlib.sha256(f.read()).hexdigest()
    return out


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_reader_reads_the_four_figures_from_the_store_and_the_known_file_and_writes_nothing(language):
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    ids = [i for i, _tier in store.scheduled_ids()]
    feed = {row["id"]: row for row in store.read_feed()["items"]}
    a, b, c = ids[:3]
    store.set_watched([a, b])
    store.record_made(a, [("冒険", [501]), ("準備", [502])])
    store.record_made(c, [("授業", [503])])
    store.record_growth({feed[a]["rel_path"]: (90, 100, 5), feed[b]["rel_path"]: (45, 50, 2)})
    watched = {i: store.watched_dates([i])[i] for i in (a, b)}
    made_month = store.made_dates()[0][:7]
    store.close()
    known = os.path.join(user_files_dir, "KnownWord.json")
    with open(known, "w", encoding="utf-8") as f:
        json.dump([{"dictForm": "冒険", "knownStatus": "KNOWN", "created": "2026-10-03T09:00:00"},
                   {"dictForm": "準備", "knownStatus": "KNOWN", "created": "2026-11-03T09:00:00"}], f, ensure_ascii=False)
    full = {i: os.path.join(data_dir, *feed[i]["rel_path"].split("/")) for i in (a, b)}
    tokens = _Tokens({full[a]: (1440.0, 1, 0), full[b]: (1800.0, 1, 0)})          # 24 min and 30 min
    before = _hashes(ls.library_db_path(language, data_dir), known)

    out = stats.read(language, data_dir, user_files_dir, settings={}, open_tokens=lambda: tokens)

    assert out["store"] is True
    assert out["known"] == {"total": 2, "undated": 0, "months": [["2026-10", 1], ["2026-11", 2]]}
    assert out["made"]["total"] == 3 and out["made"]["months"] == [[made_month, 3]]
    assert out["hours"]["total"] == pytest.approx(0.9) and out["hours"]["undated"] == 0
    assert {m for m, _h in out["hours"]["months"]} == {watched[a][:7], watched[b][:7]}
    assert tokens.closed, "the token reader is closed after its one read"
    # a's and b's show(s): known over counted summed, as the window's row
    shows = {row[0]: row for row in out["coverage"]}
    assert feed[a]["work_id"] is not None and feed[a]["work_id"] == feed[b]["work_id"], "one show's two episodes"
    assert set(shows) == {f"w{feed[a]['work_id']}"}
    assert shows[f"w{feed[a]['work_id']}"][2:] == [90.0, 135, 150]
    assert _hashes(ls.library_db_path(language, data_dir), known) == before, "the reader writes nothing"


@pytest.mark.parametrize("language", LANGUAGES)
def test_with_no_store_the_reader_still_reads_the_known_words_and_the_rest_is_empty(language, tmp_path):
    data_dir, user_files_dir = str(tmp_path / "data"), str(tmp_path / "uf")
    os.makedirs(user_files_dir)
    with open(os.path.join(user_files_dir, "KnownWord.json"), "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": "夜市", "knownStatus": "KNOWN", "created": "2026-11-05T10:00:00"}]}, f)
    out = stats.read(language, data_dir, user_files_dir, settings={}, open_tokens=lambda: None)
    assert out == {"known": {"total": 1, "undated": 0, "months": [["2026-11", 1]]}, "made": stats.EMPTY,
                   "hours": stats.EMPTY, "coverage": [], "store": False}


def test_an_unreadable_known_file_is_an_empty_figure(tmp_path):
    (tmp_path / "KnownWord.json").write_bytes(b"\xff\xfe{not json")
    out = stats.read("ja", str(tmp_path / "data"), str(tmp_path), settings={}, open_tokens=lambda: None)
    assert out["known"] == stats.EMPTY and out["store"] is False


# --- review (six lenses): what had no test ---------------------------------------------------------------------------- #
def test_a_month_is_read_from_text_seconds_or_milliseconds_and_a_placeholder_or_far_year_is_undated():
    assert stats.month_of("2026-10-03T09:00:00") == "2026-10" and stats.month_of(1762300800) == "2025-11"
    assert stats.month_of(1762300800000) == "2025-11"
    for odd in (0, 1.0, -5, True, None, "", "someday", "2026-13-01", "1970-01-01T00:00:00", "9999-12-01", 1e18):
        assert stats.month_of(odd) is None, odd


def test_the_months_cross_a_year_and_an_undated_entry_before_a_dated_one_takes_the_date():
    entries = [_known("冒険", None), _known("冒険", "2025-12-30T10:00:00"), _known("準備", "2026-01-02T10:00:00")]
    assert stats.known_over_time(entries) == {"total": 2, "undated": 0, "months": [["2025-12", 1], ["2026-01", 2]]}


def test_known_words_count_as_the_app_counts_them():
    # `anki_sync.count_known`'s rule: KNOWN or on a card, a word once after NFKC and its spaces trimmed; an entry
    # whose word isn't text never counts (a damaged file)
    entries = [_known("食べる", "2026-10-01T10:00:00"), _known(" 食べる ", "2026-11-01T10:00:00"),
               dict(_known("ｶﾀｶﾅ", "2026-10-02T10:00:00", status="TRACKED"), hasCard=1),
               _known("   ", "2026-10-02T10:00:00"), _known(["壊れ"], "2026-10-02T10:00:00")]
    out = stats.known_over_time(entries)
    assert out == {"total": 2, "undated": 0, "months": [["2026-10", 2]]}


def test_an_odd_length_or_snapshot_costs_only_its_own_file():
    items = [_item(1, at="2026-10-04T20:00:00"), _item(2, at="2026-10-05T20:00:00"), _item(3, at=None)]
    hours = {"Show/ep01.srt": float("nan"), "Show/ep02.srt": 0.5, "Show/ep03.srt": 0.25}
    out = stats.hours_watched(items, hours.get)
    assert out["total"] == pytest.approx(0.75) and out["undated"] == pytest.approx(0.25)
    last = {1: {"known": "n/a", "counted": 10}, 2: {"known": 9, "counted": 10}}
    assert stats.coverage_by_show(items[:2], {1: {"id": 1, "title": "空"}}, last) == [["w1", "空", 90.0, 9, 10]]


def test_coverage_follows_library_order_not_the_order_items_come_in():
    items = [_item(1, work=1, ord_=5), _item(2, work=2, ord_=1)]
    works = {1: {"id": 1, "title": "空"}, 2: {"id": 2, "title": "海"}}
    last = {1: {"known": 1, "counted": 2}, 2: {"known": 1, "counted": 4}}
    assert [r[1] for r in stats.coverage_by_show(items, works, last)] == ["海", "空"]


@pytest.mark.parametrize("language", LANGUAGES)
def test_cards_made_counts_a_word_once_for_each_episode_it_came_from(language):
    store = migrated(language)
    a, b = [i for i, _tier in store.scheduled_ids()][:2]
    store.record_made(a, [("冒険", [501])])
    store.record_made(a, [("冒険", [502])])                 # the same word again for the same episode: still one
    store.record_made(b, [("冒険", [503])])                 # from another episode: its own
    assert len(store.made_dates()) == 2
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_one_source_failing_costs_only_its_own_figure(language, monkeypatch):
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    ids = [i for i, _tier in store.scheduled_ids()]
    feed = {row["id"]: row for row in store.read_feed()["items"]}
    store.set_watched([ids[0]])
    store.record_made(ids[0], [("冒険", [501])])
    store.record_growth({feed[ids[0]]["rel_path"]: (9, 10, 1)})
    store.close()

    def broken(*_a, **_k):
        raise RuntimeError("a table from a newer version")
    with monkeypatch.context() as patched:
        patched.setattr(ls.Store, "growth_of", broken)
        out = stats.read(language, data_dir, user_files_dir, settings={}, open_tokens=lambda: None)
    assert out["store"] is True and out["coverage"] == [] and out["made"]["total"] == 1
    assert out["hours"]["total"] > 0, "a file with no length counts as the Episode length setting"

    def no_tokens():
        raise RuntimeError("the token store is busy")
    out = stats.read(language, data_dir, user_files_dir, settings={}, open_tokens=no_tokens)
    assert out["coverage"] and out["made"]["total"] == 1 and out["hours"]["total"] > 0
    # the Episode length setting is the hours of a file with no length
    ten = stats.read(language, data_dir, user_files_dir, open_tokens=lambda: None,
                     settings={"logic": {"selection": {"minutes_per_file": 10}}})
    assert ten["hours"]["total"] == pytest.approx(10 / 60)

    def store_broken(*_a, **_k):
        raise RuntimeError("no store")
    with monkeypatch.context() as patched:
        patched.setattr(ls, "open_store", store_broken)
        out = stats.read(language, data_dir, user_files_dir, settings={}, open_tokens=lambda: None)
    assert out["store"] is False and out["coverage"] == [] and out["made"] == stats.empty()
