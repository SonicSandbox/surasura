"""Stats round 6 (STATS-ADAPT, the review's fixes before READY): a forecast too far out says no month, the words you
needed are twelve months' (this one in), the bank never leaves a half file and two writers never share one, Hours'
*In Current* leaves out what is In Finished, the Piyo tile forgets another language's week, the redraw guard knows
every figure a section reads, and the shell's rebank reads the newest language asked."""
import os
import threading
from datetime import date
from types import SimpleNamespace

import pytest

from app.services import achievements, stats


def test_a_slow_pace_says_no_month_rather_than_one_centuries_away():
    # Why: one word gained in three months, 4,000 to go: "≈ Mar 3026" reads as a broken page; no month reads as "slow"
    slow = {"total": 1001, "undated": 0, "months": [["2026-09", 1000], ["2026-12", 1001]]}
    got = achievements.next_milestone(slow, "2026-12")
    assert got["next"] == 2500 and got["pace"] > 0 and got["when"] is None
    near = {"total": 2000, "undated": 0, "months": [["2026-09", 1400], ["2026-12", 2000]]}
    assert achievements.next_milestone(near, "2026-12")["when"] == "2027-02", "500 at 200 a month: keeps its month"


@pytest.mark.parametrize("word,reading", [("相変わらず", "アイカワラズ"), ("果然", "guo3ran2")])
def test_the_words_you_needed_are_twelve_months_with_this_one_in(word, reading):
    # Why: since = the month a year back was counted too (13 months); a word known in Dec 2025 is not "the last 12"
    today = date(2026, 12, 17)
    counts = {(word, reading): 688, ("やっぱり", "ヤッパリ"): 1204}
    entries = [{"dictForm": word, "knownStatus": "KNOWN", "created": "2026-01-02T10:00:00"},
               {"dictForm": "やっぱり", "knownStatus": "KNOWN", "created": "2025-12-20T10:00:00"}]
    assert [row[0] for row in stats.needed(entries, counts, today)] == [word]


def test_a_bank_that_cant_be_written_leaves_no_part_file(tmp_path, monkeypatch):
    # Why: a figure JSON can't hold (a stray object) used to leave `stats_….json.<pid>.part` behind for good
    monkeypatch.setenv("SURASURA_TEST_ROOT", str(tmp_path))
    assert not stats.bank("ja", {"known": object()})
    folder = os.path.dirname(stats.bank_path("ja"))
    assert not [f for f in os.listdir(folder) if f.endswith(".part")]
    assert stats.banked("ja") is None


def test_two_writers_at_once_never_leave_a_mixed_or_half_bank(tmp_path, monkeypatch):
    # Why: the page's read and the shell's rebank run in one process: one `<pid>.part` for both mixed their bytes.
    # Each has its own part now; on Windows a swap can still be refused while another lands (a cache: kept or not)
    monkeypatch.setenv("SURASURA_TEST_ROOT", str(tmp_path))
    figures = stats.plain({"known": {"total": 4492, "months": [["2026-12", 4492]]},
                           "titles": [{"title": "夜市の味", "cover": None}] * 400})
    results = []
    threads = [threading.Thread(target=lambda: results.append(stats.bank("ja", figures))) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert any(results) and stats.banked("ja") == figures
    assert not [f for f in os.listdir(os.path.dirname(stats.bank_path("ja"))) if f.endswith(".part")]


def test_in_current_leaves_out_the_hours_already_in_finished(qapp):
    # Why: a show still in Current whose first episodes went to Finished counted them twice: Current + Finished > all
    from app.qt.stats_figures import HoursSection
    section = HoursSection(False)
    titles = [{"title": "こたつ日和", "status": "current", "hours": 6.0, "finished_hours": 4.0},
              {"title": "夜市の味", "status": "finished", "hours": 3.0, "finished_hours": 3.0}]
    section.show_figures({"hours": {"total": 9.0, "undated": 0.0, "months": [["2026-12", 9.0]]}, "month": "2026-12",
                          "titles": titles, "hours_finished": 7.0})
    from app.qt import strings
    current = section.readout.cells[1][1].text()
    finished = section.readout.cells[2][1].text()
    assert (current, finished) == (strings.STATS_HOURS_VALUE.format(h=2.0), strings.STATS_HOURS_VALUE.format(h=7.0))


def test_the_piyo_tile_forgets_another_languages_week(qapp):
    # Why: switching from ja (rounds kept) to zh (none) left ja's seven days under "no Piyo yet"
    from app.qt import stats_board
    board = stats_board.Board()
    _fig, cells, _state = board.small_parts["piyo"]
    ja = {"piyo": {"days_in_a_row": 3, "days": {"2026-12-15": 4, "2026-12-16": 6, "2026-12-17": 2},
                   "rounds": 12, "lately": {"right": 16, "of": 20}, "mode": "full"},
          "piyo_keeping": True, "today": "2026-12-17"}
    board._tile_piyo(ja)
    if not cells.cells:
        pytest.skip("this round shape isn't Piyo's working mode here")      # the tile's own test owns the shape
    board._tile_piyo({"piyo": {}, "piyo_keeping": True, "today": "2026-12-17"})
    assert cells.cells == []


def test_the_redraw_guard_knows_every_figure_a_section_reads(qapp):
    # Why: Words & cards' per-hour figures read the hours; Hours' "since" reads the known words — an equal read of
    # their own keys left them stale
    from app.qt import stats_page
    page = stats_page.StatsPage(None, "ja")
    page.figures = {"known": {"total": 1}, "hours": {"total": 1.0}}
    assert "words" in page.changed({"known": {"total": 1}, "hours": {"total": 2.0}})
    assert "hours" in page.changed({"known": {"total": 2}, "hours": {"total": 1.0}})


def test_the_shells_rebank_reads_the_newest_language_asked_while_it_ran(monkeypatch):
    # Why: ja's rebank running, zh asked meanwhile: the second pass read ja again and zh was never banked
    from app.qt import shell
    seen, gate = [], threading.Event()

    def rebank(language, *_a):
        seen.append(language)
        if len(seen) == 1:
            gate.wait(5)

    monkeypatch.setattr(stats, "rebank", rebank)
    monkeypatch.setattr(stats, "live_numbers", lambda *_a: {1: (3, 9, 2, None)})
    fake = SimpleNamespace(closing=threading.Event(), settings=SimpleNamespace(get=dict), _bank_lock=threading.Lock(),
                           _bank_running=False, _bank_again=False, _bank_language=None, writer=SimpleNamespace())
    shell.Services._rebank_stats(fake, "ja")
    for _ in range(100):
        if seen:
            break
        threading.Event().wait(0.02)
    shell.Services._rebank_stats(fake, "zh")
    gate.set()
    for _ in range(200):
        if len(seen) == 2 and not fake._bank_running:
            break
        threading.Event().wait(0.02)
    assert seen == ["ja", "zh"] and not fake._bank_running


def test_an_equal_read_writes_no_bank(qapp, monkeypatch):
    # Why: S19 — every show of the tab read again and wrote the same bank again; only a changed read is kept
    from app.qt import stats_page
    from tests.qt.conftest import wait_until
    written = []
    monkeypatch.setattr(stats, "bank", lambda language, figures, *a, **k: written.append(language) or True)
    page = stats_page.StatsPage(None, "ja")
    figures = {"known": {"total": 4492, "months": [["2026-12", 4492]]}, "month": "2026-12"}
    page.figures, page.reads = figures, 1
    page._bank("ja", 1)
    assert wait_until(lambda: len(written) == 1)
    page.figures = dict(figures)                           # an equal read: a new object, the same figures
    page._bank("ja", 1)
    page.figures = dict(figures, month="2027-01")
    page._bank("ja", 1)
    assert wait_until(lambda: len(written) == 2) and page.landed == 1


def test_the_fifth_finish_earns_finished_five_in_its_own_month():
    # Why: the tier is reached AT its count — exactly five finished titles earn *5 finished*, dated by the fifth
    done = ["2026-08", "2026-09", "2026-10", "2026-11", "2026-12"]
    titles = [{"key": f"w{i}", "status": "finished", "done": d, "hours": 1.0, "cards": 0} for i, d in enumerate(done)]
    got = {a["key"]: a for a in achievements.read({"titles": titles, "month": "2026-12"})}
    assert got["finished-5"]["earned"] and got["finished-5"]["month"] == "2026-12"
    assert not got["finished-10"]["earned"]


def test_each_writer_swaps_in_its_own_part_file(tmp_path, monkeypatch):
    # Why: two bank writes at the same moment (the page's, the shell's) must never write into one temp file
    monkeypatch.setenv("SURASURA_TEST_ROOT", str(tmp_path))
    parts, met = [], threading.Barrier(2, timeout=5)
    real = os.replace

    def replace(src, dst):
        parts.append(src)
        met.wait()                                         # both have written their part before either swaps
        try:
            real(src, dst)
        except OSError:
            pass

    monkeypatch.setattr(os, "replace", replace)
    threads = [threading.Thread(target=stats.bank, args=("ja", {"month": "2026-12"})) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(parts) == 2 and parts[0] != parts[1]


def _bank_services(numbers, monkeypatch, on_read):
    monkeypatch.setattr(stats, "rebank", lambda language, _settings, figures: on_read(language, figures))
    return SimpleNamespace(closing=threading.Event(), settings=SimpleNamespace(get=dict), _bank_lock=threading.Lock(),
                           _bank_running=False, _bank_again=False, _bank_language=None,
                           writer=SimpleNamespace(numbers=numbers))


def test_after_a_generate_the_bank_is_read_once_after_the_numbers_with_their_new_figures(monkeypatch):
    # Why: read beside the new plan's numbers it slowed a move's save, and kept the last plan's *N new* in the bank
    from app.qt import shell
    done, asked, reads = threading.Event(), threading.Event(), []

    class Numbers:
        language, table = "ja", {1: (3, 9, 4, None)}

        def idle(self, timeout=None):
            assert timeout and timeout <= 60                    # (never without an end)
            asked.set()
            return done.wait(timeout)

        def __call__(self):
            return 1, self.table
    numbers = Numbers()
    fake = _bank_services(numbers, monkeypatch, lambda *a: reads.append(a))
    shell.Services._rebank_stats(fake, "ja")
    assert asked.wait(5)
    shell.Services._rebank_stats(fake, "ja")                    # (the indexer's end, while it waits: the same read)
    assert reads == []
    numbers.table = {1: (3, 9, 2, None)}                        # (the new plan's)
    fake.writer = SimpleNamespace(numbers=SimpleNamespace(language="zh"))      # (switched to zh while it waited)
    done.set()
    for _ in range(200):
        if reads and not fake._bank_running:
            break
        threading.Event().wait(0.02)
    assert reads == [("ja", {1: (3, 9, 2, None)})] and not fake._bank_running


def test_the_read_behind_the_bank_pauses_before_each_of_its_figures(monkeypatch, tmp_path):
    from app.services import window_idle
    told, paused = [], []
    real = stats._alone
    monkeypatch.setattr(window_idle, "step_aside", lambda: paused.append(1))
    monkeypatch.setattr(stats, "_alone", lambda what, *a: (told.append(what), real(what, *a))[1])
    stats.read("ja", str(tmp_path / "data"), str(tmp_path / "user"), {})
    assert told and len(paused) >= len(told)
