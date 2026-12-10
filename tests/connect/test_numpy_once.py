"""numpy imported once, whole, whichever thread asks first (RR-FIX NUMPY-ONCE; a 3.0.26 Send report: `module 'numpy'
has no attribute 'frombuffer'` in `sentence_table._read`, inside a Connect run).

Two threads asking for numpy at once is not the fault by itself: Python's import lock makes the second wait for the
first. The fault is the first import *failing* partway (a C extension or a DLL that won't load that moment) while the
second waits on it: Python then hands the waiter the first one's module, never finished, already out of `sys.modules`
and no longer marked as importing, hence the report's message (not "partially initialized"). `sentence_table._np`
kept it for the process, so every later table read failed. The door (`sentence_score.numpy_one_thread`) now imports
one thread at a time, takes only the module `sys.modules` holds (another thread's dead one is imported again) and logs
a failure with its thread.

Each test runs a fresh interpreter (numpy is long imported in pytest's own): a finder at the front of `sys.meta_path`
fails the racing thread's first look for `numpy.core` (half a second in, so the asker is waiting by then)."""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RACE = """
import json, logging, sys, threading, time
logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(message)s")
racer_door, always = sys.argv[1], sys.argv[2] == "always"
failed = []
class Fail:
    def find_spec(self, name, path=None, target=None):
        if name == "numpy.core" and (always or (not failed and threading.current_thread().name == "racer")):
            failed.append(threading.current_thread().name)
            time.sleep(0.5)                     # the asker is waiting on numpy by now
            raise ImportError("a DLL load failed (injected)")
        return None
sys.meta_path.insert(0, Fail())
from app import sentence_score, sentence_table
out = {}
def racer():
    try:
        if racer_door == "door":
            sentence_score.numpy_one_thread()   # the dates thread's way in
        else:
            import numpy                        # pandas' way in: not through the door
        out["racer"] = "ok"
    except ImportError:
        out["racer"] = "failed"
thread = threading.Thread(target=racer, name="racer")
thread.start()
time.sleep(0.2)
try:
    np = sentence_table._np()                   # the report's door: `_read`'s
    out["asker"] = int(np.frombuffer(b"\\x02\\x00\\x00\\x00", "<i4", 1, 0)[0])
except AttributeError as e:
    out["asker"] = "AttributeError: " + str(e)
except ImportError as e:
    out["asker"] = "ImportError"
thread.join()
out["failed_on"] = failed
print(json.dumps(out))
"""


def _race(tmp_path, racer_door, always=False):
    env = dict(os.environ)
    env.update(PYTHONPATH=ROOT, SURASURA_TEST_ROOT=str(tmp_path), APPDATA=str(tmp_path / "appdata"),
               LOCALAPPDATA=str(tmp_path / "local"), XDG_DATA_HOME=str(tmp_path / "xdg"), PYTHONIOENCODING="utf-8")
    done = subprocess.run([sys.executable, "-c", RACE, racer_door, "always" if always else "once"], cwd=ROOT, env=env,
                          capture_output=True, text=True, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr[-2000:]
    return json.loads(done.stdout.strip().splitlines()[-1]), done.stderr


@pytest.mark.parametrize("racer_door", ["door", "plain"])
def test_a_thread_waiting_on_another_threads_failed_numpy_import_gets_a_whole_numpy(tmp_path, racer_door):
    # why: the report's run kept a numpy without frombuffer for the whole process; whether the other thread came in
    # through the door (the dates read ahead) or not (pandas), the asker must end up with numpy whole
    got, _ = _race(tmp_path, racer_door)
    assert got["failed_on"] == ["racer"]        # the injected failure hit the other thread, once
    assert got["racer"] == "failed"
    assert got["asker"] == 2                    # np.frombuffer read the bytes


def test_a_numpy_that_will_not_import_raises_and_names_the_thread_never_a_dead_module(tmp_path):
    # why: a failure that stays (numpy broken on the machine) must be an ImportError the callers already handle (the
    # table read's "weren't read" path), logged with its thread — once a process, not at every pick — never an
    # AttributeError at every later read
    got, err = _race(tmp_path, "door", always=True)
    assert got["asker"] == "ImportError"
    assert got["failed_on"] == ["racer", "MainThread"]      # both tried
    assert err.count("numpy's import failed (thread") == 1 and "numpy's import failed (thread racer)" in err
