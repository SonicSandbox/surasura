"""A timed cell is believed only with its evidence (`tests/qt/bench_validity.py`, HIER-MEASURE K2): one valid cell, then
each rule broken once -> its outcome; the lock timing's records -> who held the store; and the probe run small, offscreen,
on a made-up library of real titles, to show the evidence is really gathered.

Why: the hierarchy's next steps are built only as far as these figures say, and a run that measured nothing, the wrong
tree or another program's work reads exactly like a fast one. No machine's speed is judged here."""
import copy
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
PROBE = os.path.join(HERE, "bench_gestures.py")


def _load(name):
    spec = importlib.util.spec_from_file_location(name + "_checked", os.path.join(HERE, name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


v = _load("bench_validity")
TREE = os.path.join(ROOT, "somewhere")


def _cell(job="none", **plan):
    """A believed cell: three moves of a row on two cores, 700 ms each, painted in 40 ms and saved in 90."""
    p = {"nonce": "n1", "tree": TREE, "commit": "c1", "private": "p1", "dirty": False, "missing_base": [],
         "compiled": True, "settings": "s1", "library": "lib2k", "size": 2000, "mask": 0b101, "cores": 2,
         "priority": "below", "share": "2 cores", "job": job, "ticker": False, "gesture": "move-key", "windows": 3,
         "acts": 3, "saves": True, "motion": False, **plan}
    got = {"nonce": "n1", "app": os.path.join(TREE, "app"), "settings": "s1", "size": 2000, "exit": 0,
           "timed_out": False, "errors": [], "awake_ms": 1.0, "save_ms": [1.0], "mask": 0b101, "priority": "below",
           "warm": True, "ticker": p["ticker"], "forced_resolution": p["ticker"]}
    busy = 0 if job == "none" else 500
    windows = [{"ms": 700.0, "busy": 160.0 + busy, "ours": 150.0 + busy, "load_ms": float(busy), "work": float(busy)}
               for _ in range(3)]
    acts = [{"id": f"move-key:down:{n}", "asked": 10.0 * n, "seen": 10.0 * n + 0.04, "saves": True,
             "saved": 10.0 * n + 0.09, "refused": False, "version": 7 + n, "version_after": 8 + n,
             "until": 10.0 * n + 0.3} for n in range(3)]
    load = None if job == "none" else {"kind": job, "priority": "below", "cpu_only": True, "procs": [
        {"pid": 41, "born": 900, "born_after": 900, "mask": 0b101, "priority": "below"}]}
    return {"plan": p, "got": got, "load": load, "windows": windows, "acts": acts, "gap_ms": None}


def test_a_believed_cell_passes_idle_and_loaded_and_says_its_figures():
    for job in ("none", "mining"):
        j = v.judge(_cell(job))
        assert (j["outcome"], j["why"], j["first_ms"], j["saved_ms"]) == (v.PASSING, [], 40.0, 90.0)


def _inside(work=300.0):
    """A cell beside `landing`: the load is the window's own threads, so no process, and under half a core is no fault."""
    cell = _cell("landing")
    cell["load"].update(cpu_only=False, inside=True, procs=[],
                        rounds=[(9.0 + n / 2, 9.5 + n / 2, True) for n in range(60)])
    cell["threads"] = {"journey-landed": 3 * work, "MainThread": 90.0}
    for n, w in enumerate(cell["windows"]):
        w.update(load_ms=work, work=work, at=10.0 * n + 10)
    return cell


def test_a_load_inside_the_window_is_judged_by_the_cpu_its_threads_took_in_the_windows():
    assert v.judge(_inside())["outcome"] == v.judge(_inside(40.0))["outcome"] == v.PASSING
    idle = v.judge(_inside(0.0))
    assert idle["outcome"] == v.INVALID and idle["why"] == ["V4: the load did nothing while the gestures ran"]
    gone, short = _inside(), _inside()
    gone["load"]["rounds"] = gone["load"]["rounds"][:20]    # it died before the last two; its worker's own work goes on
    assert v.judge(gone)["why"] == ["V4: the load's rounds weren't running while the gestures were measured"]
    short["load"]["rounds"][3] = (10.5, 11.0, False)        # one round the numbers' plan was stale in
    assert v.judge(short)["why"] == ["V4: a round of the load took its short path, or never ended"]
    between = _inside()
    between["load"]["rounds"][10] = (14.0, 14.5, False)     # ... while nothing was measured: no matter
    assert v.judge(between)["outcome"] == v.PASSING
    lost = _cell("mining")
    lost["load"]["procs"] = []                              # another process' load with none watched is no evidence
    assert v.judge(lost)["why"] == ["V4: the load has no process to watch"]
    row = v.table([_cell(), _inside()]).splitlines()[3]
    assert row.endswith("| journey-landed 900, MainThread 90 |")


def _set(where, key, value):
    def do(cell):
        cell[where][key] = value
    return do


def _each(where, **values):
    def do(cell):
        for row in cell[where]:
            row.update(values)
    return do


def _proc(**values):
    def do(cell):
        cell["load"]["procs"][0].update(values)
    return do


def _twice(cell):
    cell["acts"][2] = dict(cell["acts"][1])


def _old_paint(cell):
    cell["acts"][1]["seen"] = cell["acts"][1]["asked"] - 0.01


BROKEN = [
    ("V1", "another run's result", _set("got", "nonce", "n0")),
    ("V1", "another tree's app", _set("got", "app", os.path.join(ROOT, "other", "app"))),
    ("V1", "uncommitted changes", _set("plan", "dirty", True)),
    ("V1", "a tree with K1 and not K0", _set("plan", "missing_base", ["K0"])),
    ("V1", "other settings", _set("got", "settings", "s2")),
    ("V1", "another library", _set("got", "size", 20000)),
    ("V1", "a crash after the result was written", _set("got", "exit", 3221225477)),
    ("V1", "stopped by its timeout", _set("got", "timed_out", True)),
    ("V1", "a gesture that raised", _set("got", "errors", ["move: AttributeError: list"])),
    ("V1", "awake at the save's 0.25 ms", _set("got", "awake_ms", 0.25)),
    ("V1", "a save that spins on two cores", _set("got", "save_ms", [0.25])),
    ("V2", "a repetition counted twice", _twice),
    ("V2", "an input never sent", lambda cell: cell["acts"].pop()),
    ("V2", "an old picture painted again", _old_paint),
    ("V2", "shown, then refused by the store", _each("acts", refused=True)),
    ("V2", "a save that wrote nothing", _each("acts", version_after=7, version=7)),
    ("V3", "the window on every core", _set("got", "mask", 0xFFFF)),
    ("V3", "the window at normal priority", _set("got", "priority", "normal")),
    ("V3", "the load on other cores", _proc(mask=0b1010)),
    ("V3", "the load above its class", _proc(priority="normal")),
    ("V4", "the load ended meanwhile", _proc(born_after=None)),
    ("V4", "its number is another process's now", _proc(born_after=901)),
    ("V4", "the load never ran", lambda cell: cell.update(load=None)),
    ("V4", "the load stalled", _each("windows", load_ms=0.0, work=0.0, busy=160.0, ours=150.0)),
    ("V4", "the load nearly stopped, the cores free", _each("windows", load_ms=140.0, work=140.0, busy=300.0,
                                                             ours=290.0)),
    ("V4", "a load that works by the file, and did none", lambda cell: (
        cell["load"].update(cpu_only=False), [w.update(work=0) for w in cell["windows"]])),
    ("V5", "a repetition with no window", lambda cell: cell["windows"].pop()),
    ("V5", "30 ms presses, all the load in their gaps", _each("windows", ms=30.0, busy=20.0, ours=20.0, load_ms=0.0,
                                                              work=0.0)),
    ("V6", "a counter not read", lambda cell: cell["windows"][1].update(busy=None)),
    ("V6", "a counter that went back", lambda cell: cell["windows"][1].update(ours=-5.0)),
    ("V6", "more CPU than the cores have", _each("windows", busy=9000.0)),
    ("V7", "a clock started again", _each("acts", until=0.0, asked=50.0)),
    ("V8", "the window still building its first view", _set("got", "warm", False)),
    ("V9", "a tree not compiled", _set("plan", "compiled", False)),
    ("V9", "a baseline with the probe's timer", _set("got", "ticker", True)),
    ("V9", "a baseline that forced Windows' timer", _set("got", "forced_resolution", True)),
]


@pytest.mark.parametrize("rule, how, broken", BROKEN, ids=[f"{r} {h}" for r, h, _ in BROKEN])
def test_a_broken_rule_makes_the_cell_invalid_and_is_named(rule, how, broken):
    cell = _cell("mining")
    broken(cell)
    j = v.judge(cell)
    assert j["outcome"] == v.INVALID and any(w.startswith(rule) for w in j["why"]), j


def test_no_evidence_at_all_is_invalid_never_a_pass():
    # a child that died before its result: a plan and nothing read back
    j = v.judge({"plan": _cell()["plan"], "got": {}, "windows": None, "acts": None})
    assert j["outcome"] == v.INVALID


def test_a_load_held_back_by_a_full_pair_of_cores_is_an_answer_and_is_said():
    # the window took both cores: the load got 0.2 of one. Not a stall: the press won, which is what is measured
    cell = _cell("mining")
    for w in cell["windows"]:
        w.update(busy=1380.0, ours=1375.0, load_ms=140.0, work=140.0)
    j = v.judge(cell)
    assert j["outcome"] == v.PASSING and j["starved"]
    assert " | none: it was held back | " in v.table([_cell(), cell])


def test_another_program_over_a_tenth_of_the_cores_is_suspect_and_twice_is_no_verdict():
    cell = _cell()
    for w in cell["windows"]:
        w["busy"] = w["ours"] + 0.12 * 1400
    j = v.judge(cell)
    assert j["outcome"] == v.SUSPECT
    quiet = v.judge(_cell())
    assert v.settle([j])["outcome"] == v.SUSPECT and v.settle([j, quiet])["outcome"] == v.PASSING
    for runs in ([j, copy.deepcopy(j)], [j, copy.deepcopy(j), quiet]):
        assert v.settle(runs)["outcome"] == v.SUSPECT and "no verdict" in v.settle(runs)["why"][-1]


def test_a_second_run_never_hides_a_worse_one_nor_another_library_of_the_name():
    slow = _cell()
    slow["acts"][0]["seen"] += 0.5
    for cells in ([_cell(), slow], [slow, _cell()]):
        row, = v.table(cells).splitlines()[2:]
        assert f" | {v.SLOW} | " in row
    assert len(v.table([_cell(), _cell(size=20000)]).splitlines()[2:]) == 2


def test_a_burst_in_one_repetition_is_not_lost_in_the_average():
    # 5 % over the three, 15 % in the one it fell in
    cell = _cell()
    cell["windows"][1]["busy"] = cell["windows"][1]["ours"] + 0.15 * 1400
    assert v.judge(cell)["outcome"] == v.SUSPECT


def test_short_windows_are_counted_together_never_by_one_tick():
    # 150 ms keystrokes: one 15.6 ms tick of another program is 5 % of one, and nothing over four seconds
    cell = _cell(windows=12)
    cell["windows"] = [{"ms": 150.0, "busy": 31.2 + (31.2 if n == 4 else 0), "ours": 31.2, "load_ms": 0.0, "work": 0.0}
                       for n in range(12)]
    assert v.judge(cell)["outcome"] == v.PASSING
    assert [round(g["ms"]) for g in v.grouped(cell["windows"])] == [450, 450, 450, 450]


def test_a_slow_cell_is_valid_but_slow_and_a_held_press_pays_its_whole_wait():
    late = _cell()
    late["acts"][0].update(held_until=1.4, seen=1.43, saved=1.5, until=1.6)     # held 1.4 s, then painted in 30 ms
    j = v.judge(late)
    assert j["outcome"] == v.SLOW and j["first_ms"] == 1430.0 and j["saved_ms"] == 1500.0


def test_an_answer_that_never_came_fails_at_the_wait_it_was_given():
    never = _cell()
    never["acts"][2].update(seen=None, saved=None, until=40.0)
    j = v.judge(never)
    assert j["outcome"] == v.SLOW and j["first_ms"] == 20000.0 and "2 never answered" in j["why"]


def test_a_gesture_that_moves_loses_no_frame_and_the_timer_s_run_must_say():
    scroll = dict(motion=True, ticker=True, saves=False, gesture="current-scroll")
    for gap, outcome in ((9.0, v.PASSING), (17.0, v.SLOW), (None, v.INVALID)):
        assert v.judge(dict(_cell(**scroll), gap_ms=gap))["outcome"] == outcome, gap


def test_a_pair_names_the_load_only_when_both_its_cells_are_believed():
    idle, busy = v.judge(_cell()), v.judge(_cell("mining"))
    assert v.pair(idle, busy) == {"outcome": v.PASSING, "why": [], "blames": False}
    slower = dict(busy, first_ms=60.0)                       # under the budget, and half as slow again
    assert v.pair(idle, slower)["outcome"] == v.SLOW and v.pair(idle, slower)["blames"] is True
    assert v.pair(dict(idle, first_ms=2.0), dict(busy, first_ms=3.0))["blames"] is False     # a millisecond is noise
    assert v.pair(idle, dict(busy, first_ms=46.0))["blames"] is False                        # 15 % is within 1.25x
    for bad in (v.INVALID, v.SUSPECT):
        assert v.pair(idle, dict(slower, outcome=bad))["blames"] is None
        assert v.pair(dict(idle, outcome=bad), busy)["outcome"] == bad


def test_the_matrix_names_each_missing_cell_and_two_trees():
    axes = (["lib2k"], ["2 cores"], ["none", "mining"], ["move-key"])
    cells = [_cell(j, ticker=t) for j in ("none", "mining") for t in (False, True)]
    assert v.missing(cells, *axes) == []
    assert v.missing(cells[:-1], *axes) == ["lib2k · 2 cores · mining · move-key · timer"]
    other = _cell("mining", ticker=True, commit="c2")
    assert v.missing(cells[:-1] + [other], *axes) == ["2 different trees in one set"]


def test_the_table_says_the_load_s_name_none_or_unknown():
    slow = _cell("mining")
    for a in slow["acts"]:
        a["seen"] += 0.2
    rows = v.table([_cell(), slow]).splitlines()[2:]
    assert [r.split(" | ")[8:10] for r in rows] == [[v.PASSING, "-"], [v.SLOW, "mining"]]
    alone = v.table([_cell("mining")]).splitlines()[2]
    assert alone.split(" | ")[8:10] == [v.INVALID, "unknown"]
    assert " | none | " in v.table([_cell(), _cell("mining")]).splitlines()[3]


# --- who held the store --------------------------------------------------------------------------------------------- #
def _write(who, asked, got, freed, db="library", pid=1, gave_up=None):
    return {"db": db, "pid": pid, "thread": who, "who": who, "asked": asked, "got": got, "begun": got, "freed": freed,
            "gave_up": gave_up}


def test_a_wait_is_read_with_who_held_that_store_and_nobody_recorded_is_unknown():
    helper = _write("maintain", 0.0, 0.0, 0.2, pid=2)
    window = _write("window-writer-ja", 0.05, 0.2, 0.21)
    other_store = _write("indexer", 0.0, 0.0, 5.0, db="tokens", pid=3)
    wait, = v.holders([helper, window, other_store])
    assert wait["waiter"].startswith("window-writer-ja") and wait["ms"] == 150.0 and not wait["busy"]
    assert wait["owners"] == [("maintain (maintain, 2)", 150.0)]
    alone, = v.holders([window, other_store])
    assert alone["owners"] == [("unknown", None)]
    # a save's long wait gives up at 0.1 s and asks again at once: one wait of 150 ms that got its turn, never two
    twice = [_write("window-writer-ja", 0.05, None, None, gave_up=0.1), _write("window-writer-ja", 0.1001, 0.2, 0.21)]
    wait, = v.holders([helper, *twice])
    assert (wait["ms"], wait["busy"], wait["owners"]) == (150.0, False, [("maintain (maintain, 2)", 150.0)])
    gave_up = _write("window-writer-ja", 0.05, None, None, gave_up=5.05)
    assert v.holders([gave_up])[0]["busy"] is True


_STUB = """
import os, sys, threading, time
from app import library_store as ls, lock_times, token_index
folder = sys.argv[1]
lock = ls._WriteLock(os.path.join(folder, "図書館.db"))
taken = threading.Event()
def owner():
    lock.acquire()
    taken.set()
    time.sleep(0.2)
    lock.release()
def waiter():
    taken.wait()
    lock.acquire()
    lock.release()
threads = [threading.Thread(target=owner, name="owner"), threading.Thread(target=waiter, name="waiter")]
[t.start() for t in threads]
[t.join() for t in threads]
store = token_index.open_store("ja", os.path.join(folder, "単語.db"))
store._put_meta([("題名", "葬送のフリーレン")])
conn = store.conn
conn.executemany("INSERT INTO meta(key, value) VALUES(?, ?)", [("見出し", "一")])     # (Python begins this one)
conn.commit()
try:
    conn.execute("INSERT INTO meta(key, value) VALUES(?, ?)", ("題名", "二"))          # refused, its begin still open
except Exception:
    conn.rollback()
conn.execute("DELETE FROM meta WHERE key = ?", ("見出し",))
store.close()                                                                            # (ended by the close)
"""


def _run_stub(tmp_path, **env):
    env = dict(os.environ, SURASURA_TEST_ROOT=str(tmp_path / "root"), PYTHONPATH=ROOT, PYTHONIOENCODING="utf-8", **env)
    os.makedirs(tmp_path / "root", exist_ok=True)
    proc = subprocess.run([sys.executable, "-c", _STUB, str(tmp_path)], env=env, cwd=ROOT, capture_output=True,
                          text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr[-2000:]


def test_the_lock_timing_names_the_owner_and_the_waiter_and_keeps_no_path_title_or_word(tmp_path):
    folder = tmp_path / "locks"
    _run_stub(tmp_path, SURASURA_LOCK_TIMES=str(folder))
    path, = folder.glob("*.json")
    text = path.read_text(encoding="utf-8")
    records = json.loads(text)
    wait = v.holders(records, shortest_ms=50)[0]
    assert "(waiter," in wait["waiter"] and "(owner," in wait["owners"][0][0] and wait["owners"][0][1] > 50
    assert [r["db"] for r in records if r["thread"] == "MainThread"][-4:] == ["tokens"] * 4
    assert {r["db"] for r in records} == {"library", "tokens"}
    assert all(r["got"] and r["freed"] and r["freed"] >= r["got"] >= r["asked"] for r in records)
    kept = " ".join(str(r[k]) for r in records for k in ("db", "thread", "who"))
    assert kept.isascii() and not set("/\\.") & set(kept), kept      # code's own names, no path, title or word


def test_the_lock_timing_is_off_by_default_and_writes_nothing(tmp_path):
    from app import lock_times, token_index
    assert lock_times.ON is False
    before = set(os.listdir(tmp_path))
    env = {k: "" for k in ("SURASURA_LOCK_TIMES",)}
    _run_stub(tmp_path, **env)
    assert not [n for n in set(os.listdir(tmp_path)) - before if "lock" in n and n.endswith("json")]
    assert lock_times.records() == [] and token_index is not None


# --- the probe gathers it: its two ends by hand, then whole ------------------------------------------------------------- #
# (bench_gil's: the store with its subtitle files on disk — a row whose file is missing has nothing to move past)
_LIBRARY = "import sys; from tests.qt import bench_gil; bench_gil.build_library(int(sys.argv[1]))"
# ... then a finished Generate of it, and the Stats page's bank: what the load `landing` goes over again
_GENERATED = _LIBRARY + """
import os, shutil, subprocess
from app import run_args, settings_manager
from app.services import stats
shutil.copytree("templates", os.path.join(os.environ["SURASURA_TEST_ROOT"], "templates"))      # (the report's)
argv = run_args.analyzer_args(settings_manager.load_settings(), "ja", headless=True)[1:]
subprocess.run([sys.executable, "-m", "app.analyzer", *argv], check=True)
assert stats.bank("ja", stats.plain(stats.read("ja")))
"""


def test_only_the_right_picture_painted_in_the_right_place_is_an_answer(qapp):
    from PyQt6.QtWidgets import QLabel, QWidget
    bench = _load("bench_gestures")
    page, beside = QWidget(), QLabel("設定")
    word = QLabel("映", page)
    page.show(), beside.show()
    qapp.processEvents()
    eye, act = bench.make_eye(qapp), {"asked": 0.0, "seen": None}
    eye.look(act, page, lambda: word.text() == "映画")
    word.repaint()                                       # the old picture again
    qapp.processEvents()
    assert act["seen"] is None
    word.setText("映画")
    beside.repaint()                                     # right by now, but another window's paint
    assert act["seen"] is None
    qapp.processEvents()
    eye.rested()
    assert act["seen"] is not None
    for w in (page, beside):
        w.close()
        w.deleteLater()


def test_a_child_that_died_leaves_an_invalid_cell_for_each_gesture_asked_for():
    import types
    bench = _load("bench_gestures")
    plan = {k: x for k, x in _cell()["plan"].items() if k not in ("gesture", "windows", "acts", "saves", "motion")}
    cells = bench.cells_of(types.SimpleNamespace(only="tabs,move", reps=3),
                           {"error": "no result (exit 3221225477): ", "plan": plan})
    assert [(c["plan"]["gesture"], c["plan"]["windows"], c["plan"]["acts"]) for c in cells] == [
        ("tab-current", 6, 3), ("tab-finished", 3, 3), ("tab-settings", 3, 3), ("move-key", 6, 6)]
    assert {v.judge(c)["outcome"] for c in cells} == {v.INVALID}


_COUNT = """
import subprocess, sys, time
sys.path.insert(0, sys.argv[1])
import bench_gestures as bench
cores = bench.Cores()
burner = subprocess.Popen([sys.executable, "-c", "while True: pass"], creationflags=0x4000)
try:
    cores.watch("mining", [burner.pid])
    first, end = cores.read(), time.monotonic() + 60
    d = cores.since(first)
    while d["load_ms"] < 300 and time.monotonic() < end:
        time.sleep(0.05)
        d = cores.since(first)
    alive = cores.loaded()["procs"][0]
finally:
    burner.kill()
    burner.wait()
gone = cores.loaded()["procs"][0]
after = cores.since(first)
print(d["load_ms"] >= 300, d["ours"] >= 0.8 * d["load_ms"], d["busy"] >= 0.8 * d["load_ms"],
      alive["born"] == alive["born_after"] is not None, alive["priority"], gone["born_after"],
      after["ours"] >= d["ours"])
"""


@pytest.mark.skipif(sys.platform != "win32", reason="the counters are Windows'")
def test_the_counters_see_a_burning_child_and_keep_its_cpu_once_it_is_gone():
    proc = subprocess.run([sys.executable, "-c", _COUNT, HERE], capture_output=True, text=True, timeout=120)
    assert proc.stdout.split() == ["True", "True", "True", "True", "below", "None", "True"], proc.stdout + proc.stderr


_THREADS = """
import sys, threading, time, types
sys.path[:0] = sys.argv[1:3]
import bench_gestures as bench
from app.qt import bridge
cores = bench.Cores()
cores.watch("landing", ())
cores.inside = ("journey-landed",)

def burn(ms):
    t = time.thread_time() + ms / 1000
    while time.thread_time() < t:
        pass

def one(name, ms):
    t = threading.Thread(target=burn, args=(ms,), name=name)
    t.start()
    t.join()
first = cores.read()
one("journey-landed", 300)                    # both born and gone between the two reads
one("journey-landed", 300)
one("another", 300)
timer = threading.Timer(0, burn, (300,))
timer.start()
timer.join()
job = bridge._Job(burn, (300,), types.SimpleNamespace(emit=lambda *_: None))
threading.Thread(target=job.run, name="a pool's").start()
while threading.active_count() > 1:
    time.sleep(0.01)
d = cores.since(first)
kept = cores.since(first)["threads"]["journey-landed"]
print(500 < d["load_ms"] < 900, d["work"] == d["load_ms"], 200 < d["threads"]["another"] < 500,
      abs(kept - d["threads"]["journey-landed"]) < 1, d["ours"] >= 700, cores.loaded()["inside"],
      200 < d["threads"]["timer: burn"] < 500, 200 < d["threads"]["pool: burn"] < 500, cores.loaded()["cpu_only"])
"""


@pytest.mark.skipif(sys.platform != "win32", reason="the counters are Windows'")
def test_a_thread_that_came_and_went_between_two_reads_keeps_its_cpu_under_its_name():
    proc = subprocess.run([sys.executable, "-c", _THREADS, HERE, ROOT], capture_output=True, text=True, timeout=120)
    assert proc.stdout.split() == ["True"] * 8 + ["False"], proc.stdout + proc.stderr


@pytest.mark.skipif(sys.platform != "win32", reason="the counters are Windows'")
@pytest.mark.parametrize("job", ["mining", "landing"])
def test_the_probe_s_own_cells_carry_every_piece_of_evidence_offscreen(tmp_path, job):
    root = tmp_path / "root"
    root.mkdir()
    env = dict(os.environ, SURASURA_TEST_ROOT=str(root), PYTHONPATH=ROOT, PYTHONIOENCODING="utf-8")
    made = subprocess.run([sys.executable, "-c", _LIBRARY if job == "mining" else _GENERATED, "400"], env=env, cwd=ROOT,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert made.returncode == 0, made.stderr[-2000:]
    out = tmp_path / "cells.json"
    env.pop("SURASURA_TEST_ROOT")
    proc = subprocess.run([sys.executable, PROBE, "--offscreen", "--profile", str(root), "--cells", str(out),
                           "--library", "made-up", "--size", "400", "--only", "move", "--reps", "1", "--job",
                           job, "--no-ticker", "--lock-times", "--timeout", "150"],
                          env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=400,
                          creationflags=0x20)            # NORMAL_PRIORITY_CLASS: GitHub's runner hands down below normal
    assert out.exists(), proc.stdout[-2000:] + proc.stderr[-2000:]
    data = json.loads(out.read_text(encoding="utf-8"))
    move = next(c for c in data["cells"] if c["plan"]["gesture"] == "move-key")
    # this copy may have changes in hand, and on a full machine the load gets few cores or none: neither is the
    # probe's own fault (the counters are proven above, on a process that burns until it is counted)
    move["plan"].update(dirty=False, missing_base=[])
    machine = ("V4: the load took", "V4: the load did nothing", "V6: another program", "first answer", "saved")
    assert [w for w in v.judge(move)["why"] if not w.startswith(machine)] == []
    assert len(move["acts"]) == 2 and all(a["seen"] and a["saved"] for a in move["acts"])
    assert move["got"]["save_ms"] == [v.save_ms(move["plan"]["mask"])] and move["got"]["awake_ms"] == 1.0
    assert data["locks"][0]["writes"] > 0
    if job == "landing":                                 # each of its pieces did its work, under its own name
        assert {"window-numbers-ja", "stats-bank", "automation", "journey-landed"} <= set(move["threads"])


@pytest.mark.skipif(sys.platform != "win32", reason="the counters are Windows'")
def test_a_script_that_cannot_go_on_ends_the_run_at_once_and_says_why(tmp_path):
    """The window logs an exception and goes on, so the probe's own (here: no Generate to land) left it standing until
    `--timeout`, its cells saying no more than that: read as a hang of the app for three days."""
    root = tmp_path / "root"
    root.mkdir()
    env = dict(os.environ, SURASURA_TEST_ROOT=str(root), PYTHONPATH=ROOT, PYTHONIOENCODING="utf-8")
    subprocess.run([sys.executable, "-c", _LIBRARY, "40"], env=env, cwd=ROOT, capture_output=True, timeout=120, check=True)
    out = tmp_path / "cells.json"
    env.pop("SURASURA_TEST_ROOT")
    proc = subprocess.run([sys.executable, PROBE, "--offscreen", "--profile", str(root), "--cells", str(out),
                           "--library", "made-up", "--size", "40", "--only", "move", "--reps", "1", "--job",
                           "landing", "--no-ticker", "--timeout", "60"], env=env, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=300)
    assert out.exists(), proc.stdout[-2000:] + proc.stderr[-2000:]
    got = json.loads(out.read_text(encoding="utf-8"))["cells"][0]["got"]
    assert got["timed_out"] is False
    assert got["errors"] == ["script: RuntimeError: landing: the profile holds no finished Generate"]
