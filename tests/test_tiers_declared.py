"""Every start declares its tier (HIER-DECLARE, K3; TheForge 3.0 tracks/window/work/timing-inspector/SPEC.md v4 § 1.1,
K3-DELTA D1–D7). Sonic, 2026-12-19: every process is identified and declares a tier; undeclared work fails a test.

The guard reads the source (`tests/tier_sites.py`, AST, never imported): every thread, pool, timer, queue and child
start in the app and the public modules is either **declared by its own start** — `Worker(name, tier=)`,
`window_idle.thread(target, name=, tier=)`, `power.popen_below_normal` / `popen_idle` (T2) — or **listed** in
`tests/tiers_pending.py` with its count and its registry tier, until K6 moves it. A declared T1 is listed in `TIER1`
with its reason: a new T1 is a reviewed diff here ("wrong T1" is the costly mistake). The rest of the file holds the
runtime half's red tests — the registry's kinds (`jobs.TIERS`), the strict ledger (`window_idle`) and the conftest's
reconciler — each proved on its own fixture.
"""
import os
import threading
import time

import pytest

from app.services import jobs, phase, window_idle
from app.services.automation import Worker
from tests import flake_lints, tier_sites
from tests.tiers_pending import PENDING

TIER_NAMES = ("T0", "T1", "T2", "x")

# The declared T1 starts (file, function, kind, call, target|tier) -> (count, why it is what the learner looks at).
TIER1 = {
    ("app/qt/word_peek.py", "PeekHost._write", "queue", "Worker", "|T1"):
        (1, "a word card's ✓ written while the card is open in front of him"),
    ("app/services/card_chip.py", "Chips.__init__", "queue", "Worker", "|T1"): (1, "the card chips on the rows he sees"),
    ("app/services/density.py", "Density.__init__", "queue", "Worker", "|T1"):
        (1, "the new words / hour figure on the page he opened"),
    ("app/services/moves.py", "Numbers.__init__", "queue", "Worker", "|T1"):
        (1, "the plan's numbers behind the rows he just moved (REGISTRY D7: not a lane)"),
    ("app/services/moves.py", "Writer.__init__", "queue", "Worker", "|T1"):
        (1, "an Explorer drop's copies: the files he just dropped"),
    ("app/services/play.py", "Looks.__init__", "queue", "Worker", "|T1"): (1, "▶'s looks for the row he points at"),
    ("app/services/search.py", "Searcher.__init__", "queue", "Worker", "|T1"): (1, "the search he is typing"),
    ("app/services/title_words.py", "TitleWords.__init__", "queue", "Worker", "|T1"):
        (1, "the word card of the title he opened"),
}


def problems(found, declared, pending=PENDING, tier1=TIER1):
    """What the tree breaks, in plain words (empty: every start declared). `found` / `declared`: tier_sites' scan."""
    out = []
    for site, n in sorted(found.items()):
        row = pending.get(site)
        if row is None:
            out.append(f"undeclared start {site} ×{n}: declare it at its start (Worker(…, tier=), "
                       f"window_idle.thread(…, tier=), power's popen_below_normal) — tests/tiers_pending.py is frozen")
        elif row[0] != n:
            out.append(f"{site}: {n} such calls, tests/tiers_pending.py lists {row[0]} — a call added beside a "
                       f"listed one is undeclared (declare it); one removed lowers the row")
    for site, (n, tier) in sorted(pending.items()):
        if site not in found:
            out.append(f"tests/tiers_pending.py lists {site}, which the scan no longer finds: remove the row "
                       f"(or, moved onto its declaration, it is declared now)")
        if tier not in TIER_NAMES:
            out.append(f"tests/tiers_pending.py: {site}'s tier {tier!r} is not one of {TIER_NAMES}")
    for site, n in sorted(declared.items()):
        tier = site[4].rsplit("|", 1)[-1]
        if tier not in ("T0", "T1", "T2"):
            out.append(f"{site}: its tier must be T0 / T1 / T2 by name, never computed (the guard reads the name)")
        elif tier == "T1" and tier1.get(site, (None,))[0] != n:
            out.append(f"{site} ×{n} declares T1 and isn't in TIER1 (or its count moved): a T1 is reviewed — add "
                       f"it there with why it is what the learner looks at")
    for site in sorted(set(tier1) - set(declared)):
        out.append(f"TIER1 lists {site}, which the scan no longer finds declared T1: remove the row")
    return out


def _scan_text(tmp_path, text, rel="app/fixture_mod.py"):
    """`text` written as a fixture tree's file and scanned: (found, declared)."""
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    flake_lints._TEXT.pop((str(tmp_path), rel), None)                  # (written again: read again, not the cache's)
    flake_lints._TREE.pop((str(tmp_path), rel), None)
    return tier_sites.scan(rel, root=str(tmp_path))


# --- the guard, on the real tree -------------------------------------------------------------------------------- #
def test_every_start_in_the_app_is_declared_or_listed_and_no_listing_is_left_over():
    """The rule itself: the scan's starts == PENDING's rows (count for count) + the declared ones (TIER1 for T1)."""
    found, declared = tier_sites.every_site()
    assert problems(found, declared) == []


def test_the_registry_rows_and_the_guards_sites_are_one_list():
    """(j, D7) The registry's rows are PENDING's: a row with no site is reported, and so is a site with no row."""
    found, declared = tier_sites.every_site()
    site = next(iter(found))
    rowless = dict(PENDING)
    rowless.pop(site)
    assert any("undeclared start" in p and repr(site) in p for p in problems(found, declared, rowless))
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
    got = problems(found, declared, pending={}, tier1={})
    assert len([p for p in got if p.startswith("undeclared start")]) == 2
    assert any("isn't in TIER1" in p for p in got)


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
    got = problems(after, declared, pending=pending, tier1={})
    assert any(p.startswith("undeclared start") and "'new'" in p for p in got)
    assert any("no longer finds" in p and "'old'" in p for p in got)


def test_a_second_call_of_the_same_kind_in_one_function_fails_until_it_is_declared(tmp_path):
    """(f) kick.py's shape: three Popen in one function. A fourth beside them is undeclared, though the row exists."""
    three = "import subprocess\ndef kick():\n" + "    subprocess.Popen(['a'])\n" * 3
    found, declared = _scan_text(tmp_path, three)
    pending = {site: (n, "T2") for site, n in found.items()}
    assert problems(found, declared, pending=pending, tier1={}) == []
    found, declared = _scan_text(tmp_path, three + "    subprocess.Popen(['b'])\n")
    got = problems(found, declared, pending=pending, tier1={})
    assert len(got) == 1 and "4 such calls" in got[0] and "lists 3" in got[0]


def test_a_tier_named_none_or_left_out_declares_nothing(tmp_path):
    """`Worker(name)` and `window_idle.thread(…, tier=None)` are undeclared starts, never declared ones."""
    found, declared = _scan_text(tmp_path, "\n".join([
        "from app.services import window_idle",
        "from app.services.automation import Worker",
        "def f():",
        "    Worker('w')",
        "    window_idle.thread(f, name='t', tier=None)",
    ]))
    assert not declared and {s[2] for s in found} == {"queue", "thread"}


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
