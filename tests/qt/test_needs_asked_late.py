"""NEEDS-LATE (3.0.29): a question Connect asks while *Needs you* is open shows there and on its tab within seconds —
the window's own status service, Connect's own feed, its record and its real ledger; only the question is written by
the test, as Connect's process writes it.

What a wrong answer costs a learner: an audiobook laid beside a mined book is asked about, and the page says nothing
until Surasura is started again; or the page gathered again and again while nothing changed.
"""
import pytest

pytest.importorskip("PyQt6")

from app.connect import ledger as book
from app.connect import runner
from app.qt import shell, style
from app.services import needs as service
from app.services import status as status_service
from tests.fixtures import window_seed
from tests.qt.conftest import wait_until
from tests.qt.test_current import _settings
from tests.qt.test_drag import FakeWriter, open_window
from tests.qt.test_needs_you import _stones_sheet, settle  # noqa: F401 (the stones' sheet, drawn first)

SAY = runner.ADD_AUDIO_WAIT.format(title="風の又三郎")


@pytest.fixture
def world(qapp):
    """The window with Connect on and nothing asked: its line stands at *Up to date*."""
    made = []

    def make(language="ja"):
        if language == "zh":
            _settings(target_language="zh", zh_script="s")
        ledger = book.Ledger()
        seed = window_seed.build(language=language)
        win, services = open_window(qapp, seed, FakeWriter(seed.library, apply=False))
        made.append((win, services, ledger))
        services.settings.set({"connect_enabled": True})
        feed = shell.connect_feed(language, services.settings)
        shell._wake_on_feed(feed, services.library)
        services.status.providers["connect"] = status_service.connect_line(language, services.settings.get, feed=feed)
        services.status.refresh_soon("connect")
        ny = win.needs_you
        ny.read_asks = lambda: []
        ny.find_offline = lambda *_a: []
        assert wait_until(lambda: services.status.snapshot().connect == "Up to date", 10)
        wait_until(lambda: False, 1.0)      # the first view after the feed's first look gathers by itself, whatever came
        settle(ny)                          # (WALK-23's start of the three where the question did show): it is over
        return win, ny, ledger
    yield make
    for win, services, ledger in made:
        win.close()
        services.shutdown(0.5)
        ledger.close()
    style.apply(qapp, "night", "M", "ja")


def _asked(ny, say):
    return any(e.title == say for e in ny.shown_entries())


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_question_that_comes_alone_shows_on_the_open_page_and_its_tab_within_seconds(world, language):
    win, ny, ledger = world(language)
    listed = ny.counts()[0]
    line = win.services.status.snapshot().connect
    ledger.need(language, runner.ADD_AUDIO_NEED, SAY)
    assert wait_until(lambda: _asked(ny, SAY), 10), "asked, and the open page says nothing"
    assert win.services.status.snapshot().connect == line, "(the status line never moved)"
    assert ny.counts()[0] == listed + 1
    # answered or cleared by Connect itself (the book lined up): off the page as soon
    ledger.conn.execute("UPDATE needs SET fixed_at = at")
    assert wait_until(lambda: not _asked(ny, SAY), 10), "its line stays after its cause is gone"
    assert win.services.status.snapshot().connect == line


def test_nothing_is_gathered_while_nothing_is_asked_whatever_else_connects_record_says(world):
    win, ny, ledger = world()
    ledger.need("ja", runner.ADD_AUDIO_NEED, SAY)
    assert wait_until(lambda: _asked(ny, SAY), 10)
    settle(ny)
    n, reads = ny.gathers, []
    status = win.services.status
    look = status.providers["connect"]
    status.providers["connect"] = lambda: reads.append(1) or look()
    status.providers["connect"].every = look.every
    ledger.conn.execute("INSERT OR REPLACE INTO meta (key, value) VALUES ('listed:ja', 'x')")   # a write, no question
    ledger.conn.execute("UPDATE needs SET seen_at = at")              # looked at: the page's own mark
    assert wait_until(lambda: len(reads) >= 2, 12)
    wait_until(lambda: False, 0.6)
    assert ny.gathers == n, "gathered again with nothing new to show"


def test_a_gap_and_a_swap_with_no_other_line_are_questions_too(world):
    """What the page reads of Connect's record beside its needs: each moves the page by itself."""
    win, ny, ledger = world()
    ledger.conn.execute("INSERT INTO gaps (language, since, until, items) VALUES ('ja', '2026-12-01T00:00:00Z', "
                        "'2026-12-02T00:00:00Z', '[1, 2]')")
    assert wait_until(lambda: any(e.kind == service.GAP for e in ny.shown_entries()), 10)
