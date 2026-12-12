"""SPOILER-SAFE (B2, mock B2): the window's stones show an episode whose sentences count as watched without its mark.

Under *Spoilers* (Settings › Sentences: *Next episode only* or *None*) an episode of a started show before its newest
watched one counts as watched by itself (a read rule: nothing is marked), as does every episode of a title marked ⋯
*Seen it before*. Its stone keeps its state (in Anki or not) and wears a dashed ring with a faint ✓, its tip says
*Before {episode}: its sentences can be used*. At *Allowed* (today) nothing of it shows.

What a wrong answer would cost a learner: a stone that looks unwatched while its lines already feed their cards (or
the other way round); a dashed ring left after switching back to *Allowed*.

On the window's synthetic seed (invented titles; Japanese and Chinese libraries), through the stand-in store.
"""
import pytest

pytest.importorskip("PyQt6")

from app.qt import rows  # noqa: E402
from app.services import stone_plan  # noqa: E402
from tests.qt.conftest import wait_until  # noqa: E402
from tests.qt.test_current import _settings, _stones_sheet, current, seeded  # noqa: E402,F401 (fixtures)
from tests.qt.test_rows_prestudied import _parts, window  # noqa: E402,F401 (fixtures)

LANGUAGES = ("ja", "zh")


def _counted_row(seed, lst):
    """(entry index, row, the stone counted) after marking the stone past the next one watched: the next one (still
    unwatched, before a watched one) is the one B2 counts."""
    for i, (k, row, _lines) in enumerate(lst.model().entries):
        if k != rows.ROW:
            continue
        plan = stone_plan.plan_of(row)
        singles = {it.index for it in plan.items if it.kind == "stone"}
        nxt = plan.next
        if nxt is None or nxt + 1 not in singles or row.episodes[nxt + 1].watched:
            continue
        seed.library.commit(items=[{"id": row.episodes[nxt + 1].id, "watched": 1}])
        assert wait_until(lambda: lst.model().entries[i][1] is not row)
        return i, lst.model().entries[i][1], nxt
    raise AssertionError("no row with two unwatched stones in play")


def _dashed(monkeypatch):
    """Every dashed ✓ the delegate paints from now on: the stone's centre."""
    drawn = []
    real = rows.RowDelegate._paint_counted
    monkeypatch.setattr(rows.RowDelegate, "_paint_counted",
                        lambda self, p, rect: drawn.append(rect) or real(p, rect))
    return drawn


def _tip(lst, i, ep):
    tips = [tip for name, _r, tip, payload in _parts(lst, i) if name == "stone" and payload.id == ep.id]
    assert len(tips) == 1
    return tips[0]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_dashed_stone_and_its_line_show_only_while_spoilers_filters(window, monkeypatch, language):
    """An episode before a watched one: at *Allowed* its stone and tip are as before; switched to *None* its row is
    painted again once with the dashed ✓ and its tip names the episode it is before; back at *Allowed* both go."""
    seed, win = window(language)
    lst = current(win)
    i, row, k = _counted_row(seed, lst)
    ep, after = row.episodes[k], row.episodes[k + 1]
    assert ep.counted == after.label and not ep.watched
    line = rows.strings.ROWS_STONE_COUNTED.format(label=after.label)
    drawn = _dashed(monkeypatch)
    lst.viewport().repaint()
    assert drawn == [] and line not in _tip(lst, i, ep)
    renders = lst.delegate.renders
    win.spoilers_changed({"logic": {"spoilers": "none"}})
    lst.viewport().repaint()
    assert len(drawn) == 1, "one dashed ✓: the one episode before the watched one"
    assert lst.delegate.renders > renders, "its row painted again"
    tip = _tip(lst, i, ep).split("\n")
    assert line in tip and tip[-1].startswith("• Click to mark it"), "the line before what a click does"
    drawn.clear()
    win.spoilers_changed({"logic": {}})
    lst.viewport().repaint()
    assert drawn == [] and line not in _tip(lst, i, ep)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_window_opened_with_spoilers_on_paints_the_dashed_stone_from_the_start(qapp, seeded, monkeypatch, language):
    """The setting as saved is read when the window opens: no switch needed for the stones to say it."""
    extra = {"target_language": "zh", "zh_script": "s"} if language == "zh" else {}
    _settings(logic={"spoilers": "next"}, **extra)
    seed, win = seeded(language=language)
    lst = current(win)
    assert lst.delegate.spoilers is True
    _i, row, k = _counted_row(seed, lst)
    drawn = _dashed(monkeypatch)
    lst.viewport().repaint()
    assert len(drawn) == 1


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_title_marked_seen_before_wears_the_dashed_stone_on_every_unwatched_episode(window, monkeypatch, language):
    """⋯ *Seen it before* as the store writes it (the title's date) reaches the row through the feed: the row reads
    `seen`, every unwatched episode of it counts, and more dashed ✓ are painted; the unmark takes them back."""
    seed, win = window(language)
    lst = current(win)
    win.spoilers_changed({"logic": {"spoilers": "none"}})
    i, row = next((n, e[1]) for n, e in enumerate(lst.model().entries) if e[0] == rows.ROW and e[1].episodes
                  and sum(not ep.watched for ep in e[1].episodes) >= 2 and not e[1].seen)
    drawn = _dashed(monkeypatch)
    lst.scrollTo(lst.model().index(i, 0))
    lst.viewport().repaint()
    before = len(drawn)

    def row_now():
        return next(e[1] for e in lst.model().entries if e[0] == rows.ROW and e[1].key == row.key)

    seed.library.commit(works=[{"id": row.work_id, "seen_before": "2026-12-09T12:00:00"}])
    assert wait_until(lambda: row_now().seen), "the feed carries the title's mark to its row"
    assert [ep.counted for ep in row_now().episodes] == [""] * len(row.episodes)
    drawn.clear()
    lst.viewport().repaint()
    assert len(drawn) > before, "the title's unwatched stones are dashed"
    seed.library.commit(works=[{"id": row.work_id, "seen_before": None}])
    assert wait_until(lambda: not row_now().seen)
    assert all(ep.counted != "" for ep in row_now().episodes), "the unmark takes them back"


def test_the_settings_page_hands_a_spoilers_write_to_the_rows():
    """A *Spoilers* pick on the Settings page reaches the window's rows at once (the write's hook, beside the score's)."""
    from types import SimpleNamespace
    from app.qt import settings_page
    told, written = [], []
    fake = SimpleNamespace(store=SimpleNamespace(set=written.append),
                           shell=SimpleNamespace(score_changed=None, spoilers_changed=told.append))
    settings_page.SettingsPage._write(fake, {}, {"logic.spoilers": "none"})
    assert written == [{"logic.spoilers": "none"}] and told == [{"logic": {"spoilers": "none"}}]
