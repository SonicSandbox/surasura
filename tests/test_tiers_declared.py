"""Every start declares its tier (HIER-DECLARE, K3; TheForge 3.0 tracks/window/work/timing-inspector/SPEC.md v4 § 1.1,
K3-DELTA D1–D7). Sonic, 2026-12-19: every process is identified and declares a tier; undeclared work fails a test.

The guard reads the source (`tests/tier_sites.py`, AST, never imported): every thread, pool, timer, queue and child
start in the app and the public modules is either **declared by its own start** — `bridge.run_in_worker(…, tier=)`,
`Worker(name, tier=)`, `window_idle.thread(target, name=, tier=)`, `power.popen_below_normal` / `popen_idle` (T2); a
timer by its row in `tests/tiers_pending.py`'s TIMERS — or one of the **old ones** its PENDING lists, which only gets
shorter (`grown`). A declared T1 is listed in `TIER1`
with its reason: a new T1 is a reviewed diff here ("wrong T1" is the costly mistake). The rest of the file holds the
runtime half's red tests — the registry's kinds (`jobs.TIERS`), the strict ledger (`window_idle`) and the conftest's
reconciler — each proved on its own fixture.
"""
import functools
import os
import threading
import time

import pytest

from app.services import jobs, phase, window_idle
from app.services.automation import Worker
from tests import flake_lints, tier_sites
from tests.tiers_frozen import FROZEN
from tests.tiers_pending import PENDING, TIMERS

TIER_NAMES = ("T0", "T1", "T2", "x")

# The declared T1 starts (file, function, kind, call, target|tier) -> (count, why it is what the learner looks at).
TIER1 = {
    ('app/qt/finished.py', 'FinishedActions.figures', 'pool', 'run_in_worker', 'stats.finished_page|T1'): (
        1, "the hours in the heading of the page they look at"),
    ('app/qt/covers.py', 'Tiles.ask', 'pool', 'run_in_worker', 'self._work|T1'): (1, "the covers of the wall they look at"),
    ('app/qt/title_art.py', 'TitleArt._go', 'pool', 'run_in_worker', '_picture|T1'): (1, "the art of the title they open"),
    ('app/qt/needs.py', 'sound_added.offer', 'pool', 'run_in_worker', '<lambda>|T1'): (1, "the toast's Undo: they wait for "
                                                                                   "the answer it shows"),
    ('app/qt/needs.py', 'NeedsYou._do_swap_mend.undo', 'pool', 'run_in_worker', '<lambda>|T1'): (
        1, "the toast's Undo all: they wait for the answer it shows"),
    ('app/qt/stones.py', '_start', 'pool', 'run_in_worker', '<lambda>|T1'): (
        1, "the stones beside the rows in view: they stand without them until it lands"),
    ('app/services/settings.py', 'SettingsService._start_unread', 'thread', 'window_idle.thread', 'self._read_late|T1'): (
        1, "the settings the open window stands on: until they are read it shows the defaults, and says so"),
    ('app/qt/stats_jlpt.py', 'JlptSection._know', 'pool', 'run_in_worker', 'grammar_marks.apply|T1'): (
        1, "the learner's own ✓ on a grammar point: its toast waits for the write"),
    ('app/qt/stats_jlpt.py', 'JlptSection._undo', 'pool', 'run_in_worker', 'grammar_marks.undo|T1'): (
        1, "the toast's Undo of that ✓: the point is back once it is written"),
    ("app/qt/needs.py", "NeedsYou._do_finish_miner_setup", "thread", "window_idle.thread", "run|T1"):
        (1, "Finish its setup, pressed on the card: its arc turns until it ends (the setup page's own press)"),
    ("app/qt/first_run.py", "rebuild_dictionaries", "thread", "window_idle.thread", "run|T1"):
        (1, "the rest of an Anki Miner update's press: its dictionaries made ready, listed in the bar till they are"),
    ('app/qt/stats_jlpt.py', 'JlptSection._know_word.done', 'pool', 'run_in_worker', 'undo|T1'):
        (1, "the word he just marked, taken back while its cell and level bar are in view"),
    ('app/qt/stats_page.py', 'StatsPage._read_needed', 'pool', 'run_in_worker', 'work|T1'):
        (1, "the Stats tab in view: its words you needed and its JLPT levels"),
    ('app/qt/word_lists_window.py', 'WordListsWindow._send', 'pool', 'run_in_worker', 'services.mark_asked|T1'):
        (1, "the marks still waiting as *Your words* closed: the bar says what was done"),
    ("app/qt/word_peek.py", "PeekHost._write", "queue", "Worker", "|T1"):
        (1, "a word card's ✓ written while the card is open in front of him"),
    ("app/qt/settings_live.py", "Live._unlink_phone", "pool", "run_in_worker", "self.shell.piyo_phone.unlink|T1"):
        (1, "the phone he just unlinked, leaving the list he is looking at"),
    ("app/services/card_chip.py", "Chips.__init__", "queue", "Worker", "|T1"): (1, "the card chips on the rows he sees"),
    ("app/services/density.py", "Density.__init__", "queue", "Worker", "|T1"):
        (1, "the new words / hour figure on the page he opened"),
    ("app/services/moves.py", "Numbers.__init__", "queue", "Worker", "|T1"):
        (1, "the plan's numbers behind the rows he just moved (REGISTRY D7: not a lane)"),
    ("app/services/moves.py", "Writer.__init__", "queue", "Worker", "|T1"):
        (1, "an Explorer drop's copies: the files he just dropped"),
    ("app/services/play.py", "Looks.__init__", "queue", "Worker", "|T1"): (1, "▶'s looks for the row he points at"),
    ("app/services/search.py", "Searcher.__init__", "queue", "Worker", "|T1"): (1, "the search he is typing"),
    ("modules/youtube_downloader/line_sound.py", "door_route", "thread", "window_idle.thread", "_run|T1"):
        (1, "the YouTube line whose ▶ he just pressed: its sound"),
    ("app/services/title_words.py", "TitleWords.__init__", "queue", "Worker", "|T1"):
        (1, "the word card of the title he opened"),
}


def _home(site):
    """Where `site`'s rows live: (PENDING and TIMERS, TIER1). A private module's are beside its own tests."""
    if site[0].startswith("modules/") and not site[0].startswith(tuple(f"{top}/" for top in tier_sites.SCANNED)):
        own = "/".join(site[0].split("/")[:2]) + "/tests/tiers_pending.py"
        return own, own
    return "tests/tiers_pending.py", "tests/test_tiers_declared.py"


def how(site, n=1):
    """The three tiers, and the exact thing to write for a start at `site`: what a builder reads when the guard fails."""
    _file, _function, kind, callee, target = site
    rows, tier1 = _home(site)
    if kind == "timer":
        return (f"  A timer's row is its declaration. Pick its tier and add the row to TIMERS in {rows} (there already: change it):\n"
                f"    T0  the press's own frames       {site!r}: ({n}, \"T0\"),\n"
                f"    T1  what the learner looks at    {site!r}: ({n}, \"T1\"),\n"
                f"    T2  behind the scenes            {site!r}: ({n}, \"T2\"),")
    work = target if target and not target.startswith("<") else "fn"
    if kind == "child":
        t1 = "the pool call that waits for the child says T1; the child itself is started as T2's"
        t2 = ("power.popen_below_normal([...])   (or popen_idle)\n"
              "  Another program, a folder or a link the learner opens: press.open(...)")
    else:
        call = {"thread": f'window_idle.thread({work}, name="...", tier=window_idle.%s)',
                "queue": 'Worker("...", tier=window_idle.%s)'}.get(kind, f"bridge.run_in_worker({work}, ..., tier=window_idle.%s)")
        named = {"thread": "window_idle.thread", "queue": "Worker"}.get(kind, "run_in_worker")
        row = (*site[:2], kind, named, ("" if kind == "queue" else target) + "|T1")
        t1 = (call % "T1" + f"\n        and its row in TIER1 ({tier1}):\n"
              f"        {row!r}: ({n}, \"why the learner is looking at it\"),")
        t2 = call % "T2"
    return (f"  Pick its tier and write it in the call:\n"
            f"    T0  the press itself: they wait on it   press.run(control, \"key\", {work}, ...)\n"
            f"    T1  what the learner looks at           {t1}\n"
            f"    T2  behind the scenes                   {t2}")


def problems(found, declared, pending=PENDING, tier1=TIER1, timers=TIMERS):
    """What the tree breaks, in plain words (empty: every start declared). `found` / `declared`: tier_sites' scan."""
    out = []
    for site, n in sorted(found.items()):
        listed = sum(rows[site][0] for rows in (pending, timers) if site in rows)
        if n > listed:
            also = f" ({listed} of {n} such calls there are listed: the new one isn't)" if listed else ""
            new = n - (pending.get(site, (0,))[0] if site[2] == "timer" else listed)     # (TIMERS' row holds them all)
            out.append(f"This start has no tier: {site[3]} in {site[0]}, {site[1]}{also}\n{how(site, new)}")
        elif n < listed:
            out.append(f"{_home(site)[0]} lists {listed} of {site}, the code has {n}: lower the row "
                       f"(a timer in both tables: PENDING's goes)")
    for rows, name in ((pending, "PENDING"), (timers, "TIMERS")):
        for site, (n, tier) in sorted(rows.items()):
            if site not in found:
                out.append(f"{_home(site)[0]}: {name} lists {site}, which the scan no longer finds: delete the row "
                           f"(it is gone, or it names its tier itself now)")
            if tier not in TIER_NAMES:
                out.append(f"{_home(site)[0]}: {site}'s tier {tier!r} is not one of {TIER_NAMES}")
            if rows is timers and site[2] != "timer":
                out.append(f"{_home(site)[0]}: TIMERS holds timers only, not {site}\n{how(site, n)}")
    for site, n in sorted(declared.items()):
        target, tier = site[4].rsplit("|", 1)
        if tier == "T0":
            out.append(f"{site} says T0: a press's work is handed over by press.run(control, \"key\", fn, ...)")
        elif tier not in ("T1", "T2"):
            out.append(f"{site}: its tier must be window_idle.T1 or T2 by name, never computed (the guard reads the name)")
        elif tier == "T1" and tier1.get(site, (None,))[0] != n:
            out.append(f"{site[3]} in {site[0]}, {site[1]} says T1, what the learner looks at. Say why in TIER1 "
                       f"({_home(site)[1]}), or make it T2:\n        {site!r}: ({n}, \"why the learner is looking at it\"),")
    for site in sorted(set(tier1) - set(declared)):
        out.append(f"TIER1 lists {site}, which the scan no longer finds declared T1: remove the row")
    return out


def grown(pending=PENDING, frozen=FROZEN):
    """PENDING only gets shorter: every call it lists that isn't one of the old ones (`tests/tiers_frozen.py`)."""
    return [f"{_home(site)[0]}: PENDING only gets shorter, and this row is new (or its count went up): {site}\n{how(site)}"
            for site, (n, _tier) in sorted(pending.items())
            if any(tier_sites.mark(site, i) not in frozen for i in range(1, n + 1))]


def _said(got):
    """The problems as a failing test shows them, whole."""
    return "\n\n" + "\n\n".join(got) + "\n"


def _scan_text(tmp_path, text, rel="app/fixture_mod.py"):
    """`text` written as a fixture tree's file and scanned: (found, declared)."""
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    flake_lints._TEXT.pop((str(tmp_path), rel), None)                  # (written again: read again, not the cache's)
    flake_lints._TREE.pop((str(tmp_path), rel), None)
    return tier_sites.scan(rel, root=str(tmp_path))


_tree = functools.cache(tier_sites.every_site)          # (the tree read once for the guards: ~2 s of their budget)


# --- the guard, on the real tree -------------------------------------------------------------------------------- #
def test_every_start_in_the_app_is_declared_or_listed_and_no_listing_is_left_over():
    """The rule itself: the scan's starts == the rows (count for count) + the declared ones (TIER1 for T1), and no row
    of PENDING is a new one."""
    found, declared = _tree()
    got = problems(found, declared) + grown()
    assert not got, _said(got)


def test_the_registry_rows_and_the_guards_sites_are_one_list():
    """(j, D7) The registry's rows are PENDING's: a row with no site is reported, and so is a site with no row."""
    found, declared = _tree()
    site = next(iter(found))
    rowless = dict(PENDING)
    rowless.pop(site)
    assert any("has no tier" in p and site[0] in p and site[1] in p for p in problems(found, declared, rowless))
    ghost = ("app/services/moves.py", "Writer.gone", "thread", "threading.Thread", "self._gone")
    assert any("no longer finds" in p and repr(ghost) in p
               for p in problems(found, declared, {**PENDING, ghost: (1, "T2")}))


# --- the guard, on fixture trees -------------------------------------------------------------------------------- #
def test_an_aliased_thread_a_chained_single_shot_and_an_unlisted_t1_each_fail_the_guard(tmp_path):
    """(b) `from threading import Thread as T`, a self-chaining `QTimer.singleShot`, a Worker declared T1 with no
    TIER1 row: three problems, each named."""
    found, declared = _scan_text(tmp_path, "\n".join([
        "from threading import Thread as T",
        "from PyQt6.QtCore import QTimer",
        "from app.services import window_idle",
        "from app.services.automation import Worker",
        "def go():",
        "    T(target=go, daemon=True).start()",
        "class Page:",
        "    def _slice(self):",
        "        QTimer.singleShot(0, self._slice)",
        "    def __init__(self):",
        "        self.worker = Worker('page', tier=window_idle.T1)",
    ]))
    assert ("app/fixture_mod.py", "go", "thread", "threading.Thread", "go") in found
    assert ("app/fixture_mod.py", "Page._slice", "timer", "QTimer.singleShot", "self._slice") in found
    got = problems(found, declared, pending={}, tier1={}, timers={})
    assert len([p for p in got if p.startswith("This start has no tier")]) == 2
    assert any("Say why in TIER1" in p for p in got)


def test_a_module_alias_a_context_pool_an_executor_and_a_wrapper_caller_are_each_a_site(tmp_path):
    """(D1) `import subprocess as sp`, a multiprocessing context's Pool, an executor, `run_in_worker` at its caller,
    `threading.Timer`, a repeating QTimer made: each a site, at the function it sits in."""
    found, _ = _scan_text(tmp_path, "\n".join([
        "import subprocess as sp, threading, multiprocessing",
        "from concurrent.futures import ThreadPoolExecutor as Ex",
        "from PyQt6 import QtCore",
        "from app.qt import bridge",
        "def a():",
        "    sp.run(['x'])",
        "    context = multiprocessing.get_context('spawn')",
        "    context.Pool(2)",
        "    Ex(4)",
        "    threading.Timer(1.0, a).start()",
        "    bridge.run_in_worker(a)",
        "    QtCore.QTimer()",
    ]))
    kinds = sorted((s[2], s[3]) for s in found)
    assert kinds == sorted([("child", "subprocess.run"), ("pool", "context.Pool"),
                            ("pool", "concurrent.futures.ThreadPoolExecutor"), ("thread", "threading.Timer"),
                            ("pool", "run_in_worker"), ("timer", "QTimer")])
    assert {s[1] for s in found} == {"a"}


def test_a_listed_site_removed_while_another_is_added_still_fails(tmp_path):
    """(c) PENDING is identities, never a count: one start gone and a new one added elsewhere is two problems."""
    before, _ = _scan_text(tmp_path, "import threading\ndef old():\n    threading.Thread(target=old).start()\n")
    pending = {site: (n, "T2") for site, n in before.items()}
    after, declared = _scan_text(tmp_path, "import threading\ndef new():\n    threading.Thread(target=new).start()\n")
    got = problems(after, declared, pending=pending, tier1={}, timers={})
    assert any(p.startswith("This start has no tier") and "fixture_mod.py, new" in p for p in got)
    assert any("no longer finds" in p and "'old'" in p for p in got)


def test_a_second_call_of_the_same_kind_in_one_function_fails_until_it_is_declared(tmp_path):
    """(f) kick.py's shape: three Popen in one function. A fourth beside them is undeclared, though the row exists."""
    three = "import subprocess\ndef kick():\n" + "    subprocess.Popen(['a'])\n" * 3
    found, declared = _scan_text(tmp_path, three)
    pending = {site: (n, "T2") for site, n in found.items()}
    assert problems(found, declared, pending=pending, tier1={}, timers={}) == []
    found, declared = _scan_text(tmp_path, three + "    subprocess.Popen(['b'])\n")
    got = problems(found, declared, pending=pending, tier1={}, timers={})
    assert len(got) == 1 and "3 of 4 such calls" in got[0] and "power.popen_below_normal" in got[0]
    found, declared = _scan_text(tmp_path, three.rsplit("    ", 1)[0])
    got = problems(found, declared, pending=pending, tier1={}, timers={})
    assert len(got) == 1 and "lower the row" in got[0]                    # (one of the three gone)


def test_a_tier_named_none_or_left_out_declares_nothing(tmp_path):
    """`Worker(name)` and `window_idle.thread(…, tier=None)` are undeclared starts, never declared ones."""
    found, declared = _scan_text(tmp_path, "\n".join([
        "from app.services import window_idle",
        "from app.services.automation import Worker",
        "def f():",
        "    Worker('w')",
        "    window_idle.thread(f, name='t', tier=None)",
        "    bridge.run_in_worker(f, tier=None)",
    ]))
    assert not declared and {s[2] for s in found} == {"queue", "thread", "pool"}


# --- the door for a new feature (TIER-DOOR) ---------------------------------------------------------------------- #
FEATURE = """
from PyQt6.QtCore import QTimer
from app.qt import bridge
from app.services import window_idle
class Words:
    def show(self):
        bridge.run_in_worker(self._read%s)
"""


def test_a_new_pool_call_with_no_tier_fails_and_the_message_is_what_to_write(tmp_path):
    """The message's own lines, pasted, pass: T2 alone, T1 with its TIER1 row."""
    found, declared = _scan_text(tmp_path, FEATURE % "")
    got = problems(found, declared, pending={}, tier1={}, timers={})
    assert len(got) == 1
    for line in ("T0  the press itself", "T1  what the learner looks at", "T2  behind the scenes",
                 "press.run(control", "bridge.run_in_worker(self._read, ..., tier=window_idle.T1)",
                 "bridge.run_in_worker(self._read, ..., tier=window_idle.T2)", "TIER1 (tests/test_tiers_declared.py)"):
        assert line in got[0], got[0]
    assert problems(*_scan_text(tmp_path, FEATURE % ", tier=window_idle.T2"), pending={}, tier1={}, timers={}) == []
    row = next(line.strip() for line in got[0].split("\n") if line.strip().startswith("("))
    written = _scan_text(tmp_path, FEATURE % ", tier=window_idle.T1")
    assert problems(*written, pending={}, tier1=eval("{" + row + "}"), timers={}) == []
    got = problems(*written, pending={}, tier1={}, timers={})
    assert len(got) == 1 and row in got[0]                                       # (T1 with no why: the same row)


def test_a_new_timer_fails_with_no_row_and_the_row_it_prints_declares_it(tmp_path):
    """A timer can't say its tier in its call: the row in TIMERS is the declaration, beside an old one too."""
    text = FEATURE % ", tier=window_idle.T2" + "        self.tick = QTimer(self)\n"
    found, declared = _scan_text(tmp_path, text)
    got = problems(found, declared, pending={}, tier1={}, timers={})
    assert len(got) == 1 and "add the row to TIMERS in tests/tiers_pending.py" in got[0]
    rows = [line[line.index("("):] for line in got[0].split("\n") if line.startswith("    T")]
    assert [eval("{" + r + "}").popitem()[1] for r in rows] == [(1, "T0"), (1, "T1"), (1, "T2")]
    timer = eval("{" + rows[1] + "}")
    assert problems(found, declared, pending={}, tier1={}, timers=timer) == []
    found, declared = _scan_text(tmp_path, text + "        self.tock = QTimer(self)\n")
    got = problems(found, declared, pending=timer, tier1={}, timers={})          # (an old one there, a second added)
    assert len(got) == 1 and "1 of 2 such calls" in got[0] and '(1, "T1"),' in got[0]
    assert problems(found, declared, pending=timer, tier1={}, timers=timer) == []
    got = problems(found, declared, pending={}, tier1={}, timers=timer)          # (a second beside a new one: its row's
    assert len(got) == 1 and '(2, "T1"),' in got[0]                              # own count, never a second row)


def test_the_timers_table_is_no_way_round_for_anything_else(tmp_path):
    found, declared = _scan_text(tmp_path, FEATURE % "")
    got = problems(found, declared, pending={}, tier1={}, timers={site: (1, "T1") for site in found})
    assert len(got) == 1 and "TIMERS holds timers only" in got[0] and "tier=window_idle.T2" in got[0]


def test_a_tier_that_is_t0_or_worked_out_is_no_declaration(tmp_path):
    """T0 is `press.run`'s, and so is `pressed=True` (first in the queue, whatever tier it names); `T1 if … else T2`
    read as T2: a T1 nobody would have looked at."""
    for tier, said in (("window_idle.T0", "press.run("), ("window_idle.T1 if self.on else window_idle.T2", "by name"),
                       ("'T1'", "by name"), ("window_idle.T2, pressed=True", "press.run(")):
        got = problems(*_scan_text(tmp_path, FEATURE % f", tier={tier}"), pending={}, tier1={}, timers={})
        assert len(got) == 1 and said in got[0], (tier, got)


def test_the_old_list_only_gets_shorter():
    """A row added to PENDING fails, one put in another's place too, and a count raised; a row deleted, or a count
    lowered, passes."""
    several = next(s for s, (n, _t) in PENDING.items() if n > 1)
    fewer = {k: v for k, v in PENDING.items() if k != several}
    assert grown(fewer) == [] and grown({**PENDING, several: (1, "T2")}) == []
    new = ("app/qt/words.py", "Words.show", "pool", "run_in_worker", "self._read")
    for rows in ({**PENDING, new: (1, "T1")}, {**fewer, new: (1, "T1")}):
        got = grown(rows)
        assert len(got) == 1 and "only gets shorter" in got[0] and "tier=window_idle.T2" in got[0]
    assert len(grown({**PENDING, several: (PENDING[several][0] + 1, "T2")})) == 1


def test_a_private_modules_start_is_found_and_its_rows_are_its_own(tmp_path):
    """A module the public repo doesn't hold is scanned when it is here; a folder with no code left in it is none."""
    (tmp_path / "modules" / "gone" / "tests").mkdir(parents=True)
    (tmp_path / "modules" / "gone" / "tests" / "test_old.py").write_text("import threading\n", encoding="utf-8")
    for name in ("koto", "junban"):
        _scan_text(tmp_path, FEATURE % "", rel=f"modules/{name}/page.py")
    assert tier_sites.private_modules(str(tmp_path)) == ["modules/koto"]
    found, declared = tier_sites.every_site(str(tmp_path), ("modules/koto",))
    assert list(found) == [("modules/koto/page.py", "Words.show", "pool", "run_in_worker", "self._read")]
    got = problems(found, declared, pending={}, tier1={}, timers={})
    assert len(got) == 1 and "TIER1 (modules/koto/tests/tiers_pending.py)" in got[0]


# --- the registry's kinds (jobs.TIERS) --------------------------------------------------------------------------- #
@pytest.fixture
def strict(monkeypatch):
    monkeypatch.setenv(window_idle.STRICT_ENV, window_idle._PID)
    window_idle.take_violations()
    window_idle.open_dispatches()
    yield
    window_idle.take_violations()
    window_idle.open_dispatches()


def test_every_kind_the_app_asks_for_has_a_tier_and_the_two_mirrors_and_the_copy_pass(strict):
    """(a, rewritten: D4) The real kinds pass in strict — RESOURCES' keys, `finished-import`, `mine-wait`,
    `mine-anki` — and a missing kind is recorded and raised before any Job: the registry's list unchanged."""
    registry = jobs.JobRegistry()
    assert set(jobs.RESOURCES) <= set(jobs.TIERS)
    # (and every kind the bar draws: the s2 survey found a test submitting `library-look`, a `phase.KINDS` kind no
    # job asks for yet, with no tier)
    assert set(phase.KINDS) <= set(jobs.TIERS)
    registry.submit("finished-import", "Copying your finished works", lambda job: None)
    registry.record("mine-wait", "Waiting for its video", automatic=True, on_quit="detach")
    registry.record("mine-anki", "Waiting for Anki", automatic=True, on_quit="detach")
    before = registry.snapshot()
    with pytest.raises(window_idle.TierError):
        registry.submit("not-a-kind", "Nothing", lambda job: None)
    with pytest.raises(window_idle.TierError):
        registry.record("not-a-kind-either", "Nothing")
    assert registry.snapshot() == before
    assert [v[0] for v in window_idle.take_violations()] == [
        "job kind 'not-a-kind' has no tier (jobs.TIERS)", "job kind 'not-a-kind-either' has no tier (jobs.TIERS)"]


def test_an_unknown_kind_runs_as_t2_in_production(monkeypatch):
    monkeypatch.delenv(window_idle.STRICT_ENV, raising=False)
    assert jobs.tier_of("not-a-kind") == window_idle.T2
    assert jobs.tier_of("update") == window_idle.T1 and jobs.tier_of("generate") == window_idle.T2


def test_a_starter_that_raises_a_tier_error_never_strands_the_next_one(strict):
    """(i, M9) Two jobs selected in one schedule, the first one's start raising TierError: the second still starts,
    both are settled (the first FAILED), the batch raises once after, and the violation is the owning test's."""
    registry = jobs.JobRegistry()
    hold = threading.Event()
    registry.gate(lambda kind: "held" if not hold.is_set() else None)
    started = []

    def bad(job):
        window_idle.thread(lambda: None, name="bad", tier="soon")      # (a tier that isn't one)

    registry.submit("generate", "Generating", bad)
    registry.submit("update", "Updating", lambda job: started.append(job.kind))
    hold.set()
    with pytest.raises(window_idle.TierError):
        registry.reschedule()
    states = {v.kind: v.state for v in registry.snapshot()}
    assert states == {"generate": jobs.FAILED, "update": jobs.RUNNING} and started == ["update"]
    assert [v[0] for v in window_idle.take_violations()] == ["tier 'soon' is not T0 / T1 / T2"]


def test_a_jobs_start_hands_its_id_to_the_thread_it_makes(strict):
    """(D5) A registry job's start runs as its dispatch: a thread it makes through window_idle.thread serves it."""
    registry = jobs.JobRegistry()
    seen, done = [], threading.Event()

    def work():
        seen.append(window_idle.current().job)
        done.set()

    def start(job):
        window_idle.thread(work, name="job-work", tier=window_idle.T2).start()

    job = registry.submit("indexer", "Reading", start, automatic=True)
    assert done.wait(5) and seen == [job.id]
    job.finish()
    assert [r["outcome"] for r in window_idle.ledger().values() if r["job"] == job.id] == ["done", "done"]


# --- the ledger: enqueue → start → terminal, by id (D2) ---------------------------------------------------------- #
def test_every_call_a_worker_runs_is_matched_from_its_enqueue_to_its_end_and_a_late_put_is_rejected(strict):
    """(g) Two calls on one reused Worker are two dispatches, each done; a put after close is `rejected`; nothing open."""
    w = Worker("ledger-test", tier=window_idle.T1)
    w.put(lambda: None)
    w.put(lambda: None)
    assert w.idle(5)
    w.close()
    assert w.put(lambda: None) is False
    records = [r for r in window_idle.ledger().values() if r["queue"] == "ledger-test"]
    assert sorted(r["outcome"] for r in records) == ["done", "done", "rejected"]
    assert len({r["id"] for r in records}) == 3
    assert all(set(r) == set(window_idle.EVENT_FIELDS) for r in records)
    assert window_idle.open_dispatches() == []


def test_a_call_run_past_its_queues_enqueue_fails_the_reconciler(strict):
    """(g) A second call on a reused Worker that skipped `put` (so no enqueue in the ledger) is a violation where it
    runs: the queue's runs and the ledger's records stay one for one."""
    w = Worker("ledger-test-2", tier=window_idle.T2)
    ran = []
    w.put(lambda: ran.append(1))
    assert w.idle(5)
    w._queue.put((lambda: ran.append(2), (), window_idle.Dispatch("bypass", window_idle.T2)))   # around `put`
    assert w.idle(5)
    w.close()
    got = window_idle.take_violations()
    assert ran == [1, 2] and [v[1] for v in got] == ["bypass"] and "no enqueue" in got[0][0]


def test_a_dispatch_left_open_at_the_end_is_reported(strict):
    """(h) Work enqueued and never run nor settled is open: the test's end reports it."""
    d = window_idle.enqueue("tests:left_open", window_idle.T2, "a-queue")
    left = window_idle.open_dispatches(forget=False)
    assert [r["id"] for r in left] == [d.id]
    window_idle.settle(d, "closed")
    assert window_idle.open_dispatches() == []


def test_a_t2_step_of_100_ms_cpu_is_a_violation_and_100_ms_blocked_is_not(strict, monkeypatch):
    """(e) The runtime half (v4 § 1.11: one step a dispatch, no checkpoint inside running code): CPU, not wall time."""
    monkeypatch.setenv("SURASURA_TIERS_CPU", "fail")
    with window_idle.dispatch("tests:sleeper", window_idle.T2):
        threading.Event().wait(0.1)                                      # (blocked 100 ms: no CPU)
    assert window_idle.take_violations() == []
    with window_idle.dispatch("tests:spinner", window_idle.T2):
        end = time.thread_time() + 0.1
        while time.thread_time() < end:
            pass
    got = window_idle.take_violations()
    assert len(got) == 1 and got[0][1] == "tests:spinner" and "ms of CPU" in got[0][0]
    with window_idle.dispatch("tests:spinner-t1", window_idle.T1):
        end = time.thread_time() + 0.1
        while time.thread_time() < end:
            pass
    assert window_idle.take_violations() == []                         # (T1 is what he looks at: no step budget)


def test_a_raw_thread_started_from_an_undeclared_app_site_fails_the_reconciler(strict):
    """(d) The conftest's own count of Thread.start: a thread made at an app site in neither the declarations nor
    PENDING is a violation (here: a function in the app made on the fly, its file the app's)."""
    from tests import tiers_reconcile
    code = compile("import threading\ndef sneaky():\n    t = threading.Thread(target=lambda: None)\n    t.start()\n"
                   "    t.join()\n", os.path.join(tier_sites.ROOT, "app", "sneaky_fixture.py"), "exec")
    space = {}
    exec(code, space)
    with tiers_reconcile.counting():
        space["sneaky"]()
        threading.Thread(target=lambda: None).start()                     # (a test's own thread: exempt)
        window_idle.thread(lambda: None, name="declared", tier=window_idle.T2).start()
    got = window_idle.take_violations()
    assert [v[1] for v in got] == ["app/sneaky_fixture.py:sneaky"]


def test_a_fake_put_in_threads_name_while_the_count_runs_keeps_its_own_start(monkeypatch):
    """(s2, GitHub's run at ce0d54af: 15 reds) A test that puts a fake in `threading.Thread`'s name (connect session
    window's `Now`, telemetry's `_Inline`, the full swap's `_Now`) has it undone only after the conftest's count ends.
    The count wrote the real start back through the name, onto the fake: the next test's `Now().start()` reached
    the real Thread's (no `_bootstrap`), and the real class kept the count's wrapper, wrapped again each test (one
    start, three violations). The count puts back the class it patched."""
    from tests import tiers_reconcile

    class Fake:
        def __init__(self, target=None, daemon=None):
            self.target = target

        def start(self):
            self.target()

    own = dict(Fake.__dict__)
    before = (threading.Thread.__init__, threading.Thread.start)
    monkeypatch.setattr(tiers_reconcile, "_depth", [0])          # (as the conftest's own count: the outermost)
    with pytest.MonkeyPatch.context() as mp:
        with tiers_reconcile.counting():
            mp.setattr(threading, "Thread", Fake)                # the test's fake, undone after the count ends
        assert dict(Fake.__dict__) == own
    assert (threading.Thread.__init__, threading.Thread.start) == before
    ran = []
    Fake(target=lambda: ran.append(1)).start()
    assert ran == [1]


def test_a_start_patched_while_the_count_runs_never_leaves_a_second_count_on_the_class(strict, monkeypatch):
    """(train 160, GitHub's core 1/8) A test that patches `threading.Thread.start` itself (the store switch's burst, the
    jobs bar's quit) keeps the count's own start as the one to put back, and puts it back after the count has ended:
    a count taken off the class each time was left on it, under the next one (one start, two violations)."""
    from tests import tiers_reconcile
    before = threading.Thread.start
    monkeypatch.setattr(tiers_reconcile, "_depth", [0])          # (as the conftest's own count: the outermost)
    with pytest.MonkeyPatch.context() as mp:
        with tiers_reconcile.counting():
            real = threading.Thread.start
            mp.setattr(threading.Thread, "start", lambda thread: real(thread))     # undone after the count ends
    assert threading.Thread.start is before
    code = compile("import threading\ndef sneaky():\n    t = threading.Thread(target=lambda: None)\n    t.start()\n"
                   "    t.join()\n", os.path.join(tier_sites.ROOT, "app", "sneaky_fixture.py"), "exec")
    space = {}
    exec(code, space)
    with tiers_reconcile.counting():
        space["sneaky"]()
    space["sneaky"]()                                            # (no count running: nothing kept)
    assert [v[1] for v in window_idle.take_violations()] == ["app/sneaky_fixture.py:sneaky"]


# --- the review's rows (s1: its three lenses) ------------------------------------------------------------------- #
def test_two_starters_raising_in_one_schedule_still_start_the_third(strict):
    """(i, review F1) The first failed start's `_end` runs the next schedule, which raises for the second: kept, and
    the loop goes on — the third starts, all three settled, the batch raises once after."""
    registry = jobs.JobRegistry()
    hold = threading.Event()
    registry.gate(lambda kind: "held" if not hold.is_set() else None)
    started = []

    def bad(job):
        window_idle.thread(lambda: None, name="bad", tier="soon")

    registry.submit("generate", "Generating", bad)
    registry.submit("indexer", "Reading", bad, automatic=True)
    registry.submit("update", "Updating", lambda job: started.append(job.kind))
    hold.set()
    with pytest.raises(window_idle.TierError):
        registry.reschedule()
    states = {v.kind: v.state for v in registry.snapshot()}
    assert states["update"] == jobs.RUNNING and started == ["update"]
    assert states["generate"] == jobs.FAILED and states["indexer"] in (jobs.FAILED, jobs.WAITING)
    window_idle.take_violations()


def test_a_child_that_inherits_the_variable_runs_as_production(monkeypatch):
    """(review F4) The variable holds the tests' pid: another process's value is no strict run — no raise, no ledger."""
    monkeypatch.setenv(window_idle.STRICT_ENV, str(int(window_idle._PID) + 1))
    assert not window_idle.strict()
    assert jobs.tier_of("not-a-kind") == window_idle.T2
    assert window_idle.enqueue(lambda: None, window_idle.T2, "q").record is None


def test_an_aliased_worker_a_decorated_start_and_an_aliased_wrapper_are_each_found(tmp_path):
    """(review: the scan's lens 1, 3, 4) `Worker as W`, a start in a decorator's arguments, `run_in_worker as rw`."""
    found, _ = _scan_text(tmp_path, "\n".join([
        "import threading",
        "from app.services.automation import Worker as W",
        "from app.qt.bridge import run_in_worker as rw",
        "def deco(t):",
        "    return lambda f: f",
        "def a():",
        "    q = W('q')",
        "    rw(a)",
        "@deco(threading.Timer(1.0, a))",
        "def b():",
        "    return 1",
    ]))
    assert sorted(s[2:4] for s in found) == [("pool", "run_in_worker"), ("queue", "Worker"),
                                              ("thread", "threading.Timer")]
