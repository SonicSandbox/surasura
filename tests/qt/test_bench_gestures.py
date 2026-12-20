"""The smoothness probe runs and reports (`tests/qt/bench_gestures.py`): one child, offscreen, counted, on a fresh test
root — every gesture it can make there named, none failed, and the counts a keystroke in Settings' search may cost.

Why: a probe that silently stops measuring (a gesture an API change broke, a meter that counts nothing) passes every
budget. The timed budgets are a timed run's (testing.md); this holds what never depends on the machine's speed."""
import json
import os
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
PROBE = os.path.join(HERE, "bench_gestures.py")

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="the probe's child sets a Windows timer period")


@pytest.fixture(scope="module")
def counted(tmp_path_factory):
    out = tmp_path_factory.mktemp("gestures") / "counted.json"
    env = dict(os.environ)
    env.pop("SURASURA_TEST_ROOT", None)                   # the probe makes its own fresh root
    proc = subprocess.run([sys.executable, PROBE, "--offscreen", "--mode", "counted", "--reps", "1",
                           "--only", "tabs,settings-search", "--timeout", "150", "--json", str(out)],
                          env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    assert out.exists(), proc.stdout[-2000:] + proc.stderr[-2000:]
    with open(out, encoding="utf-8") as f:
        return json.load(f)["results"][0]


def test_the_probe_reports_every_gesture_it_was_asked_for_on_a_fresh_root(counted):
    assert not counted.get("error"), counted.get("error")
    names = set(counted["gestures"])
    assert {"idle", "tab-current", "tab-settings", "settings-search-key", "settings-search-back", "idle-late"} <= names
    assert not [s for s in counted["skipped"] if "Error" in s], counted["skipped"]


def test_the_meters_count_something_and_a_search_keystroke_makes_no_widget(counted):
    # (the build of the Settings tab makes hundreds: the meter sees widgets made; a key must make none — S3's rule)
    assert counted["gestures"]["tab-settings"]["counts"].get("widget-made", 0) > 50
    key = counted["gestures"]["settings-search-key"]["per_rep"]
    assert key.get("widget-made", 0) == 0
    assert key.get("setStyleSheet", 0) == 0


def test_the_settled_window_paints_nothing(counted):
    # idle-late: every start-up chore done, nothing moving — a paint here is a timer or a spinner left running
    assert counted["gestures"]["idle-late"]["counts"].get("paint", 0) == 0
