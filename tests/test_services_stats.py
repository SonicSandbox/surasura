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
    month, piyo, _today, history = out.pop("month"), out.pop("piyo"), out.pop("today"), out.pop("piyo_history")
    assert out == {"known": {"total": 1, "undated": 0, "months": [["2026-11", 1]]}, "made": stats.EMPTY,
                   "hours": stats.EMPTY, "coverage": [], "store": False,
                   "current": {"pct": None, "titles": 0, "known": 0, "counted": 0}, "hours_finished": 0.0,
                   "milestones": [], "piyo_keeping": True, "titles": [], "sweep": {"count": 0, "first": None, "title": None},
                   "library": {"known": 0, "counted": 0}, "passed": 0, "then_now": {}, "needed": [], "reach": [], "kept_since": None,
                   "ukai": out["ukai"], "jlpt": None}   # (round 2's figures: none without a store; Ukai's own log
    #                                                      decides its; YARDSTICK's JLPT levels: none without a store)
    assert len(month) == 7 and (piyo is None or isinstance(piyo, dict)) and (history is None or "rounds" in history)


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


# --- the Stats tab's Overview (the user's mock, 2026-12-17) ----------------------------------------------------------- #
def _tiered(n, tier, **kw):
    return dict(_item(n, **kw), tier=tier)


def test_current_known_sums_the_current_tabs_items_and_counts_their_titles():
    # Current is Now and Soon (`library_store.CURRENT`); a Finished title and one never Generated count for nothing
    items = [_tiered(1, "now", work=1), _tiered(2, "soon", work=1), _tiered(3, "now", work=2),
             _tiered(4, "graduated", work=3), _tiered(5, "now", work=4)]
    last = {1: {"known": 90, "counted": 100}, 2: {"known": 40, "counted": 50}, 3: {"known": 70, "counted": 100},
            4: {"known": 10, "counted": 10}}
    assert stats.current_known(items, last) == {"pct": 80.0, "titles": 2, "known": 200, "counted": 250}


def test_current_known_with_nothing_counted_has_no_percent():
    assert stats.current_known([_tiered(1, "now")], {}) == {"pct": None, "titles": 0, "known": 0, "counted": 0}


def test_finished_hours_count_every_finished_title_marked_watched_or_not():
    """FIN-WALL: what was *finished before* came in unmarked: 200 old shows read 0 hours. A file in Finished counts
    once, in Stats' hours too (undated: no month it was watched in); one only waiting on the list still doesn't."""
    items = [_tiered(1, "graduated"), _tiered(2, "now", watched=0), _tiered(3, "graduated", watched=0)]
    hours = {"Show/ep01.srt": 0.5, "Show/ep02.srt": 0.4, "Show/ep03.srt": 9.0}
    assert stats.finished_hours(items, hours.get) == pytest.approx(9.5)
    every = stats.hours_watched(items, hours.get)
    assert every["total"] == pytest.approx(9.5) and every["undated"] == pytest.approx(9.5)


def test_this_months_figure_is_the_newest_month_only_when_it_is_this_month():
    made = {"total": 9, "undated": 0, "months": [["2026-11", 4], ["2026-12", 5]]}
    assert stats.this_month(made, "2026-12") == 5
    assert stats.this_month(made, "2027-01") == 0, "nothing made this month yet"
    known = {"total": 120, "undated": 0, "months": [["2026-11", 100], ["2026-12", 120]]}
    assert stats.this_month(known, "2026-12", running=True) == 20, "a running total: the month's gain"
    first = {"total": 30, "undated": 10, "months": [["2026-12", 30]]}
    assert stats.this_month(first, "2026-12", running=True) == 20, "its first month gains over what came undated"
    assert stats.this_month(stats.empty(), "2026-12") == 0


def test_milestones_are_the_first_month_the_known_words_reached_each_tier():
    known = {"total": 2600, "undated": 300, "months": [["2026-01", 900], ["2026-02", 1000], ["2026-03", 1700],
                                                        ["2026-04", 2600]]}
    assert stats.milestones(known) == [["2026-02", 1000], ["2026-04", 2500]]
    # a tier passed before the dates began has no month of its own: not on the road
    assert stats.milestones({"total": 1200, "undated": 1100, "months": [["2026-05", 1200]]}) == []
    assert stats.milestones(stats.empty()) == []


def test_a_month_is_named_as_the_page_shows_it():
    assert stats.month_name("2026-12") == "Dec 2026" and stats.month_name("2027-01") == "Jan 2027"
    assert stats.month_name(None) == "" and stats.month_name("odd") == "odd"
    assert stats.month_name("2026-00") == "2026-00" and stats.month_name("2026-13") == "2026-13"


def test_current_known_is_never_rounded_up_to_all():
    items = [_tiered(1, "now")]
    assert stats.current_known(items, {1: {"known": 9996, "counted": 10000}})["pct"] < 100


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_reader_reads_current_and_finished_and_this_month(language):
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    ids = [i for i, _tier in store.scheduled_ids()]
    feed = {row["id"]: row for row in store.read_feed()["items"]}
    a, b = ids[:2]
    store.record_growth({feed[a]["rel_path"]: (90, 100, 5), feed[b]["rel_path"]: (45, 50, 2)})
    store.close()

    out = stats.read(language, data_dir, user_files_dir, settings={}, open_tokens=lambda: _Tokens({}))

    assert feed[a]["tier"] in ("now", "soon") and feed[b]["tier"] in ("now", "soon")
    assert out["current"] == {"pct": 90.0, "titles": 1, "known": 135, "counted": 150}
    assert out["hours_finished"] == 0
    assert out["milestones"] == [] and len(out["month"]) == 7 and out["month"][4] == "-"


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_reader_reads_piyos_progress_only_while_rounds_are_kept(language, monkeypatch, tmp_path):
    from app import practice_rounds
    monkeypatch.setattr(practice_rounds, "progress", lambda lang, *a, **k: {"rounds": 3, "for": lang})
    out = stats.read(language, str(tmp_path / "d"), str(tmp_path / "u"), settings={})
    assert out["piyo"] == {"rounds": 3, "for": language} and out["piyo_keeping"] is True
    out = stats.read(language, str(tmp_path / "d"), str(tmp_path / "u"),
                     settings={practice_rounds.SETTING: False})
    assert out["piyo"] is None and out["piyo_keeping"] is False, "rounds not kept: never read"

    def broken(*_a, **_k):
        raise OSError("locked")
    monkeypatch.setattr(practice_rounds, "progress", broken)
    out = stats.read(language, str(tmp_path / "d"), str(tmp_path / "u"), settings={})
    assert out["piyo"] is None and out["piyo_keeping"] is True, "an unreadable round folder costs only Piyo's card"


# --- the Stats tab's Media (the user's mock, 2026-12-17) ------------------------------------------------------------- #
def _ep(n, tier, work, **kw):
    it = dict(_tiered(n, tier, work=work), title=f"ep{n:02}", source_type="subtitle", graduated_at=None)
    it.update(kw)
    return it


WORKS = {1: {"id": 1, "title": "夜市の味", "media_type": "anime"},
         2: {"id": 2, "title": "星屑ステーション", "media_type": "movie"},
         3: {"id": 3, "title": "旅の手帖", "media_type": None, "youtube_channel": "旅の手帖"}}


def _media_fixture():
    items = [_ep(1, "graduated", 1, watched=1, graduated_at="2026-11-02T10:00:00"),
             _ep(2, "now", 1, watched=0), _ep(3, "soon", 1, watched=0),
             _ep(4, "graduated", 2, watched=1, graduated_at="2026-12-01T10:00:00"),
             _ep(5, "now", 3, watched=0, source_type="youtube"), _ep(6, "now", 3, watched=0, source_type="youtube"),
             _ep(7, "arrivals", 4, watched=0)]
    snaps = {1: {"known": 95, "counted": 100, "unknown": 5}, 2: {"known": 90, "counted": 100, "unknown": 12},
             3: {"known": 80, "counted": 100, "unknown": 20}, 4: {"known": 99, "counted": 100, "unknown": 1},
             5: {"known": 50, "counted": 100, "unknown": 40}, 6: {"known": 60, "counted": 100, "unknown": 30}}
    numbers = {2: (90, 100, 0, (10, 7, 1)), 3: (80, 100, 6, (10, 5, 2)), 5: (50, 100, 40, (10, 1, 1)),
               6: (60, 100, 30, None)}
    hours = {"Show/ep01.srt": 0.4, "Show/ep04.srt": 1.8}
    return items, snaps, numbers, hours, {1: 3, 2: 0, 4: 5, 5: 1}


def test_media_has_a_row_a_title_with_what_the_tab_shows_of_it():
    items, snaps, numbers, hours, cards = _media_fixture()
    # the last Generate's words to learn (`journey_render.to_learn`): ep 2 every listed word learned, ep 3 four left
    rows = {r["title"]: r for r in stats.titles(items, WORKS, snaps, numbers, hours.get, cards, learn={2: 0, 3: 4})}
    assert set(rows) == {"夜市の味", "星屑ステーション", "旅の手帖"}, "New arrivals aren't titles yet"
    show = rows["夜市の味"]
    assert show["status"] == "current" and show["kind"] == "shows" and show["episodes"] == 3
    assert show["pct"] == pytest.approx(265 / 300 * 100)
    # the live *N new* where the window has it (the Current list's), else the last Generate's unknown words
    assert show["eps"] == [5, 0, 6] and show["new"] == pytest.approx(11 / 3)
    assert show["ready"] == 1 and show["next_learn"] == 0, "an unwatched episode in Current, every word learned"
    assert show["lines"] == pytest.approx(12 / 20 * 100), "Known sentences summed where counted"
    assert show["hours"] == pytest.approx(0.4) and show["cards"] == 3 and show["done"] is None
    film = rows["星屑ステーション"]
    assert film["status"] == "finished" and film["kind"] == "films" and film["done"] == "2026-12"
    assert film["lines"] is None and film["hours"] == pytest.approx(1.8) and film["cards"] == 5
    assert rows["旅の手帖"]["kind"] == "youtube", "no type set: the app's own guess from its files"


def test_each_sort_has_its_own_order_and_a_title_with_no_figure_goes_last():
    rows = [{"title": "A", "new": 9.0, "pct": 95.0, "lines": 60.0, "hours": 1.0, "cards": 9, "done": "2026-10"},
            {"title": "B", "new": 2.0, "pct": 80.0, "lines": None, "hours": 9.0, "cards": 1, "done": None},
            {"title": "C", "new": None, "pct": 99.0, "lines": 90.0, "hours": 3.0, "cards": 4, "done": "2026-12"},
            {"title": "D", "new": 5.0, "pct": None, "lines": 10.0, "hours": 0.0, "cards": 0, "done": "2026-11"}]
    order = {k: [r["title"] for r in stats.sort_titles(rows, k)] for k in stats.SORTS}
    # `lines` (PR 990's sort: the most lines followed) joins the others; B has no Known sentences yet: last
    assert order == {"easiest": ["B", "D", "A", "C"], "known": ["C", "A", "B", "D"], "lines": ["C", "A", "D", "B"],
                     "hours": ["B", "C", "A", "D"], "cards": ["A", "C", "B", "D"], "recent": ["C", "D", "A", "B"]}
    assert len({tuple(o) for o in order.values()}) == len(order), "no two sorts the same order"


def test_the_filters_keep_a_status_and_a_kind():
    rows = [{"title": "A", "status": "current", "kind": "shows"}, {"title": "B", "status": "finished", "kind": "films"},
            {"title": "C", "status": "current", "kind": "youtube"}]
    assert [r["title"] for r in stats.filter_titles(rows, "current", None)] == ["A", "C"]
    assert [r["title"] for r in stats.filter_titles(rows, "all", "films")] == ["B"]
    assert [r["title"] for r in stats.filter_titles(rows, "finished", "youtube")] == []
    rows[2]["ready"] = 2
    assert [r["title"] for r in stats.filter_titles(rows, "ready", None)] == ["C"], "Current's with a ready episode"


def test_ready_is_the_journeys_one_meaning_and_with_none_ready_each_titles_next_one_shows():
    # OPEN 73 (Sonic 2026-12-19): ready = every word on the list in it learned — the journey's count, never *N new*
    # (words first met there) nor the snapshot's every unknown word. ep 2's *N new* is 0 (nothing first met there)
    # but 3 of its words are still to learn: not ready. OPEN 72 (c): with no title ready, ✓ Ready lists each Current
    # title by its next episode's words to learn
    items, snaps, numbers, hours, cards = _media_fixture()
    rows = stats.titles(items, WORKS, snaps, numbers, hours.get, cards, learn={2: 3, 3: 0, 5: 7, 6: 2})
    show, film, channel = (next(r for r in rows if r["title"] == t) for t in ("夜市の味", "星屑ステーション", "旅の手帖"))
    assert show["ready"] == 1 and show["next_learn"] == 3, "ep 3 is ready; the show's next one (ep 2) has 3 left"
    assert channel["ready"] == 0 and channel["next_learn"] == 7
    assert film["next_learn"] is None, "a finished title has no next one in Current"
    assert [r["title"] for r in stats.filter_titles(rows, "ready", None)] == ["夜市の味"]
    rows = stats.titles(items, WORKS, snaps, numbers, hours.get, cards, learn={2: 3, 3: 1, 5: 7, 6: 2})
    assert [r["title"] for r in stats.filter_titles(rows, "ready", None)] == ["夜市の味", "旅の手帖"], \
        "none ready: each Current title by its next one, never an empty filter"
    assert [r["title"] for r in stats.filter_titles(rows, "ready", "youtube")] == ["旅の手帖"]
    # no Generate's counts (an older one, or none): nothing is counted, so nothing is ready and there's no fallback
    rows = stats.titles(items, WORKS, snaps, numbers, hours.get, cards)
    assert all(r["ready"] == 0 and r["next_learn"] is None for r in rows)
    assert stats.filter_titles(rows, "ready", None) == []


def test_a_kind_is_grouped_as_the_tab_filters_it():
    assert [stats.kind_of(t) for t in ("anime", "drama", "movie", "youtube", "podcast", "audiobook", "book",
                                       "lightnovel", "manga", "text", "game", None)] == \
        ["shows", "shows", "films", "youtube", "audio", "audio", "reading", "reading", "reading", "reading",
         "other", "shows"]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_reader_reads_each_titles_row_with_the_windows_live_numbers(language):
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    ids = [i for i, _tier in store.scheduled_ids()]
    feed = {row["id"]: row for row in store.read_feed()["items"]}
    a, b = ids[:2]
    assert feed[a]["work_id"] == feed[b]["work_id"]
    store.record_made(a, [("冒険", [501]), ("準備", [502])])
    store.record_growth({feed[a]["rel_path"]: (90, 100, 5), feed[b]["rel_path"]: (45, 50, 2)})
    assert store.made_by_item() == {a: 2}
    store.close()

    _counts_table(language, {feed[a]["rel_path"]: 3, feed[b]["rel_path"]: 0})

    out = stats.read(language, data_dir, user_files_dir, settings={}, open_tokens=lambda: _Tokens({}),
                     numbers={b: (45, 50, 0, (8, 6, 1))})

    row = next(r for r in out["titles"] if r["key"] == f"w{feed[a]['work_id']}")
    assert row["cards"] == 2 and row["status"] == "current" and row["pct"] == pytest.approx(90.0)
    assert row["eps"][:2] == [5, 0] and row["ready"] >= 1 and row["lines"] == pytest.approx(75.0)


def _counts_table(language, to_learn, signature="run-1"):
    """The last Generate's plan header and its counts table in the sandbox's results/ (`journey_render.to_learn`
    reads them): each file `to_learn[rel]` listed words still to learn (real words, the bundled samples')."""
    import gzip
    from app.path_utils import get_user_file
    from app.plan_engine import COUNTS_FILE, CountsTable, FORMATS  # noqa: F401
    words = ["冒険", "文化祭", "準備", "授業", "夜市", "频道", "排队", "牛肉面"]
    results = get_user_file("results")
    os.makedirs(results, exist_ok=True)
    with gzip.open(os.path.join(results, "plan.json.gz"), "wt", encoding="utf-8") as f:
        f.write(json.dumps({"format": FORMATS[-1], "language": language, "run_signature": signature}) + "\n")
    table = CountsTable()
    paths = [rel.replace("\\", "/") for rel in to_learn]
    table.start([[w, ""] for w in words], [1] * len(words), paths)
    for n in to_learn.values():
        table.add([x for k in range(n) for x in (k, 2)], [], (100, 90))
    assert table.write(results, signature)
    return results


@pytest.mark.parametrize("language", LANGUAGES)
def test_titles_ready_follows_the_journeys_count_where_the_snapshot_says_words_are_unknown(language):
    # Sonic's report (12-19): Titles' ✓ Ready showed nothing though episodes were ready. Root cause: Titles counted
    # ready from *N new* (words first met there) or, without the window's numbers, the last Generate's `unknown` —
    # every unknown word in the file, the ones the list leaves out too, almost never 0 — never the journey's count.
    # Here b is ready by the journey's count (every listed word learned) while its snapshot holds 2 unknown words, and
    # the Stats page reads with no live numbers (a bank, a start before the window's numbers): ready all the same
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    ids = [i for i, _tier in store.scheduled_ids()]
    feed = {row["id"]: row for row in store.read_feed()["items"]}
    a, b = ids[:2]
    store.record_growth({feed[a]["rel_path"]: (90, 100, 5), feed[b]["rel_path"]: (45, 50, 2)})
    store.close()
    _counts_table(language, {feed[a]["rel_path"]: 3, feed[b]["rel_path"]: 0})
    out = stats.read(language, data_dir, user_files_dir, settings={}, open_tokens=lambda: _Tokens({}), numbers=None)
    row = next(r for r in out["titles"] if r["key"] == f"w{feed[a]['work_id']}")
    assert row["ready"] == 1 and row["next_learn"] == 3, row
    assert row["eps"][:2] == [5, 2], "the bars still show the new words per episode"
    assert [r["key"] for r in stats.filter_titles(out["titles"], "ready", None)] == [row["key"]]
    # another language's plan, or another run's counts table: nothing counted
    other = "zh" if language == "ja" else "ja"
    _counts_table(other, {feed[a]["rel_path"]: 0, feed[b]["rel_path"]: 0})
    out = stats.read(language, data_dir, user_files_dir, settings={}, open_tokens=lambda: _Tokens({}), numbers=None)
    assert all(r["ready"] == 0 for r in out["titles"])


# --- the Stats tab's Hours and Words & cards ---------------------------------------------------------------------- #
def test_the_last_months_end_this_month_with_none_skipped():
    made = {"total": 9, "undated": 0, "months": [["2026-10", 4], ["2026-12", 5]]}
    assert stats.last_months(made, "2027-01", 4) == [["2026-10", 4], ["2026-11", 0], ["2026-12", 5], ["2027-01", 0]]
    assert stats.last_months(stats.empty(), "2026-12", 2) == [["2026-11", 0], ["2026-12", 0]]


def test_a_months_mean_lately_and_the_known_words_gained_a_month():
    hours = {"total": 12, "undated": 0, "months": [["2026-09", 9], ["2026-10", 3], ["2026-11", 0], ["2026-12", 6]]}
    assert stats.mean_lately(hours, "2026-12") == pytest.approx(3.0), "the last 3 months, a quiet one counted"
    known = {"total": 400, "undated": 100, "months": [["2026-10", 160], ["2026-11", 250], ["2026-12", 400]]}
    assert stats.mean_lately(known, "2026-12", running=True) == pytest.approx(100.0), "(400 - 100 undated) / 3"
    assert stats.mean_lately(stats.empty(), "2026-12") == 0


def test_the_top_titles_and_the_rest_summed():
    rows = [{"title": t, "hours": h, "status": s} for t, h, s in
            (("A", 1.0, "finished"), ("B", 5.0, "finished"), ("C", 9.0, "current"), ("D", 0.0, "finished"),
             ("E", 2.0, "finished"))]
    top, rest_n, rest = stats.top_titles(rows, "hours", "finished", 2)
    assert [r["title"] for r in top] == ["B", "E"] and rest_n == 1 and rest == pytest.approx(1.0), "a 0 isn't listed"


def test_hours_by_kind_most_first_none_left_out():
    rows = [{"kind": "shows", "hours": 2.0}, {"kind": "reading", "hours": 5.0}, {"kind": "shows", "hours": 4.0},
            {"kind": "films", "hours": 0.0}]
    assert stats.by_kind(rows) == [["shows", 6.0], ["reading", 5.0]]


def test_how_it_adds_up():
    known = {"total": 1100, "undated": 0, "months": [["2026-10", 100], ["2026-12", 1100]]}
    assert stats.adds_up(known, cards=50, hours=10.0) == {"cards_per_hour": 5.0, "words_per_hour": 100.0,
                                                          "carded": pytest.approx(5.0)}
    assert stats.adds_up(stats.empty(), cards=0, hours=0.0) == {"cards_per_hour": None, "words_per_hour": None,
                                                                "carded": None}


# --- the Stats tab's Piyo ---------------------------------------------------------------------------------------- #
def test_piyos_mode_from_the_kinds_of_rounds_kept():
    assert stats.piyo_mode(None) == "none" and stats.piyo_mode({"rounds": 0, "kinds": []}) == "none"
    assert stats.piyo_mode({"rounds": 4, "kinds": ["cloze", "quiz"]}) == "light", "quick recognition only"
    assert stats.piyo_mode({"rounds": 4, "kinds": ["cloze", "chat"]}) == "full"


def test_the_calendar_is_five_weeks_from_a_monday_with_the_days_still_to_come_marked():
    from datetime import date
    cells = stats.calendar({"2026-12-03": 3, "2026-11-02": 1, "2026-11-01": 9}, date(2026, 12, 3))   # a Thursday
    assert len(cells) == 35 and cells[0] == ["2026-11-02", 1, False], "the Monday four weeks before this one"
    assert cells[31] == ["2026-12-03", 3, False] and cells[32] == ["2026-12-04", 0, True]


def test_right_answers_a_week_by_kind_the_newest_four_weeks():
    from datetime import date
    accuracy = {"cloze": [{"week": "2026-W49", "right": 6, "of": 8}, {"week": "2026-W51", "right": 9, "of": 10}],
                "chat": [{"week": "2026-W48", "right": 1, "of": 4}]}
    assert stats.week_keys(date(2026, 12, 17)) == ["2026-W48", "2026-W49", "2026-W50", "2026-W51"]
    assert stats.weekly(accuracy, date(2026, 12, 17)) == [["chat", [25.0, None, None, None]],
                                                          ["cloze", [None, 75.0, None, 90.0]]]
    # a skill's week: its kinds summed (cloze and quiz are both recognition)
    accuracy["quiz"] = [{"week": "2026-W51", "right": 1, "of": 10}]
    assert stats.skill_week(accuracy, "recognition", "2026-W51") == pytest.approx(50.0)
    assert stats.skill_week(accuracy, "writing", "2026-W51") is None


def test_a_clean_sweep_is_a_watched_episode_with_no_new_words_now():
    items = [{"id": 1, "watched": 1, "watched_at": "2026-11-03 10:00:00", "parent_folder": "夜市の味"},
             {"id": 2, "watched": 1, "watched_at": "2026-10-01 10:00:00", "parent_folder": "こたつ日和"},
             {"id": 3, "watched": 0, "watched_at": None},
             {"id": 4, "watched": 1, "watched_at": None}]
    snaps = {1: {"unknown": 0}, 2: {"unknown": 3}, 3: {"unknown": 0}, 4: {"unknown": 0}}
    got = stats.sweep(items, snaps, {})
    assert (got["count"], got["first"]) == (2, "2026-11"), "unwatched not counted; no date: none"
    assert got["title"] == "夜市の味", "round 2's record names the earliest dated sweep's title"
    got = stats.sweep(items, snaps, {2: (10, 10, 0, None)})
    assert (got["count"], got["first"], got["title"]) == (3, "2026-10", "こたつ日和"), "live numbers first"
    assert stats.sweep([], {}, {}) == {"count": 0, "first": None, "title": None}


# --- Round 2's figures (STATS-ADAPT 1b, DESIGN2.md § 5): from what is kept, each with its empty state ---------------- #
def test_the_library_share_and_words_heard_read_the_last_snapshots_only():
    """Why: W3 is running words (known over counted, every item); W2 counts a watched item's words once — an odd or
    empty snapshot never breaks either."""
    snaps = {1: {"known": 900, "counted": 1000}, 2: {"known": 50, "counted": 100}, 3: {"known": "x", "counted": 5},
             4: {"known": 0, "counted": 0}}
    assert stats.library_share(snaps) == {"known": 950, "counted": 1100}
    assert stats.library_share({}) == {"known": 0, "counted": 0}
    items = [{"id": 1, "watched": 1}, {"id": 2, "watched": 0}, {"id": 5, "watched": 1}]
    assert stats.passed(items, snaps) == 1000, "unwatched and snapshot-less items add nothing"
    assert stats.passed([], snaps) == 0


def test_then_now_needs_thirty_days_and_five_points_and_names_its_kind():
    """Why: W1 shows growth only when it is real — the then 30 days old or more and 5 points or more below now; a
    title whose items all have ✓ Done reads `done`, else `added` (`prior` when kept from when the snapshots began)."""
    from datetime import date
    today = date(2026, 12, 17)
    items = [{"id": 1, "parent_folder": "こたつ日和"}, {"id": 2, "parent_folder": "こたつ日和"},
             {"id": 3, "parent_folder": "夜市の味"}, {"id": 4, "parent_folder": "北の灯台"}]
    growth = {1: {"done": {"known": 70, "counted": 100, "at": "2026-10-01T10:00:00"}, "last": {"known": 93, "counted": 100}},
              2: {"done": {"known": 72, "counted": 100, "at": "2026-10-03T10:00:00"}, "last": {"known": 93, "counted": 100}},
              3: {"added": {"known": 60, "counted": 100, "at": "2026-11-01T10:00:00", "prior": True},
                  "last": {"known": 80, "counted": 100}},
              4: {"added": {"known": 60, "counted": 100, "at": "2026-12-10T10:00:00"}, "last": {"known": 90, "counted": 100}}}
    out = stats.then_now(items, growth, today)
    kotatsu = next(v for k, v in out.items() if v[2] == "done")
    assert kotatsu == [71.0, 93.0, "done", "2026-10"]
    assert sorted(v[2] for v in out.values()) == ["done", "prior"], "北の灯台's then is 7 days old: not shown"
    growth[3]["last"] = {"known": 63, "counted": 100}
    assert sorted(v[2] for v in stats.then_now(items, growth, today).values()) == ["done"], "3 points: not shown"
    assert stats.then_now([], {}, today) == {}


@pytest.mark.parametrize("language,words,counts", [
    ("ja", [("やっぱり", "2026-03-02T10:00:00"), ("相変わらず", "2026-05-01T10:00:00"), ("夜市", "2024-01-05T10:00:00")],
     {("やっぱり", "ヤッパリ"): 1000, ("やっぱり", "ヤッパ"): 204, ("相変わらず", "アイカワラズ"): 688, ("夜市", "ヨイチ"): 5000}),
    ("zh", [("其实", "2026-03-02T10:00:00"), ("果然", "2026-05-01T10:00:00"), ("夜市", "2024-01-05T10:00:00")],
     {("其实", "qi2shi2"): 1204, ("果然", "guo3ran2"): 688, ("夜市", "ye4shi4"): 5000}),
])
def test_the_word_you_needed_most_is_a_recent_word_its_readings_summed(language, words, counts):
    """Why: W4 names words learned in the last 12 months by how often the library uses them now — a word known for
    years never shows, however common; a word's readings add up."""
    from datetime import date
    entries = [{"dictForm": w, "knownStatus": "KNOWN", "created": c} for w, c in words]
    out = stats.needed(entries, counts, date(2026, 12, 17))
    assert [row[1] for row in out] == [1204, 688] and out[0][2] == "2026-03"
    assert all(row[0] != "夜市" for row in out), "known since 2024: not one of the last 12 months'"
    assert stats.needed([], counts, date(2026, 12, 17)) == [] and stats.needed(entries, {}, date(2026, 12, 17)) == []


def test_the_long_word_loops_let_a_save_go_first_again_and_again(monkeypatch):
    # Why: one figure alone reads every known word (0.1-0.3 s): a pause only before it left a save waiting that long
    from datetime import date
    from app.services import window_idle
    paused = []
    monkeypatch.setattr(window_idle, "step_aside", lambda: paused.append(1))
    kanji = "冒険準備授業図書館相変夜市北灯台森町駅海山川空雨雪花鳥風月星"
    words = [a + b for a in kanji for b in kanji][:800]
    entries = [_known(w, "2026-10-03T09:00:00") for w in words]
    assert stats.known_over_time(entries)["total"] == 800 and len(paused) == 2
    paused.clear()
    counts = {(w, str(n)): 1 for w in words for n in range(10)}
    assert len(stats.needed(entries, counts, date(2026, 12, 17))) == stats.NEEDED_COUNT
    assert len(paused) == 2 + 2                     # (every 500 words, every 5,000 counts)
