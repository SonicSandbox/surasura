"""The smoothness probe runs and reports (`tests/qt/bench_gestures.py`): one child, offscreen, counted, on a fresh test
root — every gesture it can make there named, none failed, and the counts a keystroke in Settings' search may cost.

Why: a probe that silently stops measuring (a gesture an API change broke, a meter that counts nothing) passes every
budget. The timed budgets are a timed run's verdict (the probe's exit code under `--budgets`, testing.md § 7), never
this file's: a build over a budget stays green here; this holds what never depends on the machine's speed — the probe
runs, says each gesture, its budgets parse, and a run that measured nothing can never pass them."""
import importlib.util
import json
import os
import subprocess
import sys

import pytest

from tests.qt.test_yardstick_loanwords import library  # noqa: F401  (a real episode in a real token store)

HERE = os.path.dirname(os.path.abspath(__file__))
PROBE = os.path.join(HERE, "bench_gestures.py")

windows = pytest.mark.skipif(sys.platform != "win32", reason="the probe's child sets a Windows timer period")


def _probe():
    spec = importlib.util.spec_from_file_location("bench_gestures_under_test", PROBE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bench = _probe()


@pytest.fixture(scope="module")
def counted(tmp_path_factory):
    out = tmp_path_factory.mktemp("gestures") / "counted.json"
    env = dict(os.environ)
    env.pop("SURASURA_TEST_ROOT", None)                   # the probe makes its own fresh root
    proc = subprocess.run([sys.executable, PROBE, "--offscreen", "--mode", "counted", "--reps", "1",
                           "--only", "tabs,settings-search,settings-scroll", "--timeout", "150", "--json", str(out)],
                          env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert out.exists(), proc.stdout[-2000:] + proc.stderr[-2000:]
    with open(out, encoding="utf-8") as f:
        return json.load(f)["results"][0]


@windows
def test_the_probe_reports_every_gesture_it_was_asked_for_on_a_fresh_root(counted):
    assert not counted.get("error"), counted.get("error")
    assert not counted.get("timed_out"), "the child's --timeout stopped it before its last gesture"
    names = set(counted["gestures"])
    assert {"idle", "tab-current", "tab-settings", "settings-search-key", "settings-search-back", "settings-scroll",
            "idle-late"} <= names
    assert not [s for s in counted["skipped"] if "Error" in s], counted["skipped"]
    assert names <= set(bench.MOMENTS), names - set(bench.MOMENTS)


@windows
def test_the_meters_count_something_and_a_search_keystroke_makes_no_widget(counted):
    # (the build of the Settings tab makes hundreds: the meter sees widgets made; a key must make none — S3's rule)
    assert counted["gestures"]["tab-settings"]["counts"].get("widget-made", 0) > 50
    key = counted["gestures"]["settings-search-key"]["per_rep"]
    assert key.get("widget-made", 0) == 0
    assert key.get("setStyleSheet", 0) == 0


@windows
def test_the_settled_window_paints_nothing(counted):
    # idle-late: every start-up chore done, nothing moving — a paint here is a timer or a spinner left running
    assert counted["gestures"]["idle-late"]["counts"].get("paint", 0) == 0


@windows
def test_a_level_press_is_measured_with_the_pointer_off_the_words(library, tmp_path):  # noqa: F811
    # the hover left the pointer on a word 200 ms before the level presses: the word's rest fell due in the first one,
    # and its read (the whole library searched for one word) was written down as the press's own stall. A learner's
    # pointer is on the bars by then: no press reads a word, and a rest still does
    from app import jlpt, path_utils, token_index
    root = os.environ["SURASURA_TEST_ROOT"]
    os.makedirs(os.path.join(root, "index"), exist_ok=True)     # the child's own store (this process's is set aside)
    token_index.reconcile_language("ja", [os.path.join(path_utils.get_data_path("ja"), "HighPriority", "episode.srt")],
                                   os.path.join(root, "index", "token_store_ja.db"))
    found = jlpt.read("ja").counts                        # the episode's words, all known: no level has one coming up,
    with open(library, "w", encoding="utf-8") as f:       # so the grid shows every word and the hover ends on one
        json.dump({"words": [{"dictForm": w.key[0], "secondary": "", "knownStatus": "KNOWN", "language": "ja"}
                             for w in jlpt.words() if w.key in found]}, f, ensure_ascii=False)
    env = {k: v for k, v in os.environ.items() if k not in ("SURASURA_TEST_ROOT", "SURASURA_NO_UI_TIMERS")}
    out = tmp_path / "stats.json"
    proc = subprocess.run([sys.executable, PROBE, "--offscreen", "--mode", "counted", "--reps", "1", "--only", "stats",
                           "--profile", root, "--timeout", "150", "--json", str(out)],
                          env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert out.exists(), proc.stdout[-2000:] + proc.stderr[-2000:]
    with open(out, encoding="utf-8") as f:
        got = json.load(f)["results"][0]
    assert not got.get("error") and not got.get("timed_out"), got.get("error")
    assert {"jlpt-level", "jlpt-rest"} <= set(got["gestures"]), (list(got["gestures"]), got["skipped"])
    counts = {name: got["gestures"][name]["counts"] for name in ("jlpt-level", "jlpt-rest")}
    assert counts["jlpt-rest"].get("worker:jlpt_words.look", 0) > 0, "the count sees a word read"
    assert counts["jlpt-level"].get("worker:jlpt_words.look", 0) == 0


class _Clock:
    """perf_counter by hand, in ms: the meter's arithmetic without the machine's speed."""
    def __init__(self):
        self.ms = 0.0

    def __call__(self):
        return self.ms / 1000


def _timed(monkeypatch, steps):
    """("at", ms): a tick of the 1 ms timer at that time; ("in", ms): an input sent now, its handling `ms` long;
    ("send_at", ms): an input sent at that time, before the timer's next tick."""
    clock = _Clock()
    monkeypatch.setattr(bench.time, "perf_counter", clock)
    meter = bench.Meter("timed")
    meter.begin("settings-search-key")
    for kind, value in steps:
        if kind == "at":
            clock.ms = value
            meter.tick()
        else:
            if kind == "send_at":
                clock.ms = value
            meter.before_input()
            meter.input_took(0.4 if kind == "send_at" else value)
    return meter.summary()["settings-search-key"]


def test_each_input_s_frame_is_its_longest_gap_until_the_next_input(monkeypatch):
    # a key at 1 ms, the loop away 28 ms after it, then a second key whose frame is short: p95 is the first's 28
    m = _timed(monkeypatch, [("at", 1), ("in", 0.5), ("at", 2), ("at", 30), ("in", 0.4), ("at", 31)])
    assert m["inputs"] == 2 and m["input_p95_ms"] == 0.5
    assert m["frame_p95_ms"] == 28.0 and m["frame_p50_ms"] == 1.0
    assert m["gap_max_ms"] == 28.0 and m["over_16"] == 1 and m["over_33"] == 0 and m["dropped"] == 1


def test_a_stall_the_loop_ends_by_sending_an_input_is_the_frame_before_it(monkeypatch):
    # the loop away from 2 to 40 ms, back to send the second key before the 1 ms timer fires: the stall followed the
    # first key, so it is the first key's frame — never the second's (whose own frame is the 1 ms after it)
    m = _timed(monkeypatch, [("at", 1), ("in", 0.5), ("at", 2), ("send_at", 40), ("at", 41)])
    assert m["inputs"] == 2 and m["gap_max_ms"] == 38.0
    assert m["frame_p95_ms"] == 38.0 and m["frame_p50_ms"] == 1.0


def test_a_gap_before_the_first_input_is_no_input_s_frame(monkeypatch):
    # the loop away 40 ms before anything is typed: dropped frames, but no keystroke's
    m = _timed(monkeypatch, [("at", 40), ("in", 0.3), ("at", 41), ("at", 42)])
    assert m["frame_p95_ms"] == 1.0
    assert m["gap_max_ms"] == 40.0 and m["over_33"] == 1 and m["dropped"] == 2


def test_a_moment_the_probe_cannot_name_is_refused():
    with pytest.raises(ValueError):
        bench.Meter("timed").begin("settings-serch-key")


def test_an_unknown_gesture_in_only_is_refused_before_any_child_runs(capsys, monkeypatch):
    # a typo would run only idle and idle-late, and pass their budgets
    monkeypatch.setattr(bench, "one_child", lambda *a: pytest.fail("a child ran for a gesture that is not one"))
    with pytest.raises(SystemExit) as e:
        bench.main(["--only", "settings", "--budgets"])
    assert e.value.code == 2 and "settings" in capsys.readouterr().err


def test_the_budgets_parse_and_name_only_moments_and_figures_the_probe_reports(monkeypatch):
    budgets = bench.read_budgets(bench.BUDGETS)
    figures = set(_timed(monkeypatch, [("at", 1), ("in", 0.5), ("at", 2)]))
    assert budgets and set(budgets) <= set(bench.MOMENTS), set(budgets) - set(bench.MOMENTS)
    for name, limits in budgets.items():
        assert limits and set(limits) <= figures, (name, set(limits) - figures)
        assert all(isinstance(v, (int, float)) and v > 0 for v in limits.values()), name


def _run(scale=150, laptop=True, job="none", wanted=("settings-search",), **gesture):
    return {"mode": "timed", "scale": scale, "laptop": {"affinity": "0b101"} if laptop else None, "job": job,
            "wanted": list(wanted), "skipped": [], "gestures": {"settings-search-key": gesture}}


def _budgets(tmp_path, timed):
    path = tmp_path / "budgets.json"
    path.write_text(json.dumps({"timed": timed}), encoding="utf-8")
    return path


def test_a_gesture_over_its_budget_is_named_and_one_at_or_under_it_is_not(tmp_path):
    path = _budgets(tmp_path, {"settings-search-key": {"input_p95_ms": 10.0}})
    assert bench.check_budgets({"results": [_run(input_p95_ms=10.0)]}, path) == []
    over = bench.check_budgets({"results": [_run(input_p95_ms=17.9)]}, path)
    assert over == ["150 % settings-search-key: input_p95_ms 17.9 > 10.0"]


def test_only_the_budgets_condition_is_judged_other_scales_and_a_job_are_figures_to_read(tmp_path):
    # testing.md's command runs 150 and 250 %: a 250 % figure (or a job's, or a full-core run's) over a 150 % limit
    # is no verdict
    path = _budgets(tmp_path, {"settings-search-key": {"input_p95_ms": 10.0}})
    results = [_run(input_p95_ms=9.0), _run(scale=250, input_p95_ms=20.7), _run(job="mining", input_p95_ms=22.7),
               _run(laptop=False, input_p95_ms=30.0), dict(_run(input_p95_ms=17.9), mode="counted")]
    assert bench.check_budgets({"results": results}, path) == []


def test_a_run_that_measured_nothing_never_passes_its_budgets(tmp_path):
    # a crashed child (the 0xC0000005 under a job), one stopped by its timeout, a gesture an API change broke, a
    # budgeted figure never measured, no child at the budgets' condition at all
    path = _budgets(tmp_path, {"settings-search-key": {"input_p95_ms": 10.0},
                               "settings-search-back": {"input_p95_ms": 13.0}})
    within = dict(_run(input_p95_ms=1.0), gestures={"settings-search-key": {"input_p95_ms": 1.0},
                                                    "settings-search-back": {"input_p95_ms": 1.0}})
    assert bench.check_budgets({"results": [within]}, path) == []
    crashed = {"error": "no result (exit 3221225477): ", "scale": 150, "mode": "timed"}
    assert bench.check_budgets({"results": [crashed, within]}, path) == ["150 % timed: no result (exit 3221225477): "]
    stopped = dict(within, timed_out=True)
    assert bench.check_budgets({"results": [stopped]}, path) == ["150 %: stopped by --timeout before its last gesture"]
    broken = dict(within, skipped=["stats: AttributeError: 'StatsPage' object has no attribute 'scroll'",
                                   "stats: no Stats tab in this build"])
    assert bench.check_budgets({"results": [broken]}, path) == [
        "150 % stats: AttributeError: 'StatsPage' object has no attribute 'scroll'"]
    unmeasured = _run(input_p95_ms=None)                     # no key reached the search; its other moment never began
    assert bench.check_budgets({"results": [unmeasured]}, path) == [
        "150 % settings-search-key: input_p95_ms not measured", "150 % settings-search-back: input_p95_ms not measured"]
    nothing = ["no timed child at 150 % --laptop with no job: nothing judged"]
    assert bench.check_budgets({"results": []}, path) == nothing
    assert bench.check_budgets({"results": [_run(scale=250, input_p95_ms=1.0)]}, path) == nothing


def test_a_budget_of_a_gesture_not_asked_for_is_not_due(tmp_path):
    # --only settings-search: Stats' rows are not this run's to judge
    path = _budgets(tmp_path, {"settings-search-key": {"input_p95_ms": 10.0}, "stats-open": {"gap_max_ms": 1600.0}})
    assert bench.check_budgets({"results": [_run(input_p95_ms=1.0)]}, path) == []
    assert bench.check_budgets({"results": [_run(wanted=("settings-search", "stats"), input_p95_ms=1.0)]}, path) == [
        "150 % stats-open: gap_max_ms not measured"]
