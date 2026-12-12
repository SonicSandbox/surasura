"""A run started from source in a lane copy never reaches the real profile (TOOLS-1205, 2026-12-08).

On 2026-12-08 a DevTest drill ran from a lane copy with the real %APPDATA%, and the real token store's files were
touched while it ran. A lane copy (its .git folder holds `path_utils.LANE_COPY_MARK`, written by the developer's copy
tools) now refuses a run whose per-user bases are this user's own: at its start (app_entry.py, surasura-cli, every
live drill: exit 4, the text on stderr), and wherever app code would name a folder under the real bases
(`_local_base` / `_roaming_base` raise). A frozen program, a checkout without the mark and a pytest run never are.

"The real profile" is stood in for by a temp `home` (USERPROFILE / HOME and the bases under it), so no test here ever
names the true one.
"""
import json
import os
import subprocess
import sys

import pytest

from app import path_utils

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _profile(home):
    """The bases as this user's own profile names them, `home` standing in for the user's folder."""
    return {"USERPROFILE": str(home), "HOME": str(home), "APPDATA": str(home / "AppData" / "Roaming"),
            "LOCALAPPDATA": str(home / "AppData" / "Local"), "XDG_DATA_HOME": str(home / ".local" / "share")}


@pytest.fixture
def lane(monkeypatch):
    """This checkout taken for a lane copy, the per-value memo empty (a test's values never meet another's)."""
    monkeypatch.setattr(path_utils, "_LANE_COPY", True)
    monkeypatch.setattr(path_utils, "_REAL_PROFILE", {})


def _stand_in(monkeypatch, home):
    """`home` as this user's folder for the process (`~` reads USERPROFILE / HOME), so the profile's bases are its."""
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("HOME", str(home))


def test_a_lane_copy_with_the_real_bases_is_refused_and_moved_bases_a_test_or_no_mark_never_are(tmp_path, lane,
                                                                                                  monkeypatch):
    home = tmp_path / "home"
    _stand_in(monkeypatch, home)
    real = _profile(home)
    moved = dict(real, **{name: str(tmp_path / "lane-env" / name)
                          for name in ("APPDATA", "LOCALAPPDATA", "XDG_DATA_HOME")})
    said = path_utils.real_profile_refusal(real)
    assert said and "refused" in said and "env.sh" in said and "LOCALAPPDATA" in said, said
    assert path_utils.real_profile_refusal({k: v for k, v in real.items() if k in ("USERPROFILE", "HOME")}), \
        "unset bases fall back to the profile's own"
    assert path_utils.real_profile_refusal(moved) is None
    assert path_utils.real_profile_refusal(dict(real, PYTEST_CURRENT_TEST="t.py::t (call)")) is None
    if sys.platform == "win32":                                         # one of the two still the user's own: refused
        assert path_utils.real_profile_refusal(dict(moved, APPDATA=real["APPDATA"]))
        assert path_utils.real_profile_refusal(dict(moved, LOCALAPPDATA=real["LOCALAPPDATA"]))
    monkeypatch.setattr(path_utils, "_LANE_COPY", False)                # a contributor's clone, a frozen program
    assert path_utils.real_profile_refusal(real) is None


def test_the_answer_is_kept_per_set_of_values_and_read_again_when_they_change(tmp_path, lane, monkeypatch):
    # The bases are read on every path a run names; their answer is kept per set of values (two realpath calls a
    # set), so a run that moves them meets the new answer at once.
    home = tmp_path / "home"
    _stand_in(monkeypatch, home)
    real = _profile(home)
    calls = []
    plain = path_utils.names_the_real_profile
    monkeypatch.setattr(path_utils, "names_the_real_profile", lambda environ=None: calls.append(1) or plain(environ))
    for _ in range(3):
        assert path_utils.real_profile_refusal(real)
    assert len(calls) == 1
    moved = {name: str(tmp_path / "elsewhere" / name) for name in ("APPDATA", "LOCALAPPDATA", "XDG_DATA_HOME")}
    assert path_utils.real_profile_refusal(dict(real, **moved)) is None
    assert len(calls) == 2


def test_every_root_under_the_real_bases_raises_before_it_is_named_and_works_once_they_are_moved(tmp_path, lane,
                                                                                                   monkeypatch):
    # The backstop for any other script run by hand from a lane copy (a screenshot run, a bench, a probe): no folder
    # under the real bases is ever named, so nothing there is opened or made.
    home = tmp_path / "home"
    for name, value in _profile(home).items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("SURASURA_TEST_ROOT", raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)            # as a run outside pytest
    monkeypatch.delenv("GITBASH", raising=False)                        # and outside with-lock.sh
    for root in (path_utils.tools_root, path_utils.persistent_root, path_utils.legacy_local_root,
                 path_utils.legacy_persistent_root, path_utils.local_data_root, path_utils._local_data_root):
        with pytest.raises(RuntimeError, match="refused"):
            root()
    for name in ("APPDATA", "LOCALAPPDATA", "XDG_DATA_HOME"):
        monkeypatch.setenv(name, str(tmp_path / "lane-env" / name))
    assert path_utils.tools_root().startswith(str(tmp_path / "lane-env"))
    assert path_utils.persistent_root().startswith(str(tmp_path / "lane-env"))
    assert not home.exists()


def test_inside_a_with_lock_ticket_the_roots_are_named_but_the_program_and_drills_still_stop(tmp_path, lane,
                                                                                            monkeypatch, capsys):
    # A with-lock.sh ticket keeps the real bases (GITBASH set for its command), and its scripts read the real roots on
    # purpose, read only: the parsing scorecard's installed パターン databases (%APPDATA%\Houseki\Surasura), a
    # variant's reach. The backstop lets them; the start checks of the program, surasura-cli and every drill (the
    # 2026-12-08 drill ran under the anki lock) still stop.
    home = tmp_path / "home"
    for name, value in _profile(home).items():
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("GITBASH", r"C:\Program Files\Git\bin\bash.exe")
    monkeypatch.delenv("SURASURA_TEST_ROOT", raising=False)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert path_utils.persistent_root() == os.path.join(_profile(home)["APPDATA"], path_utils.VENDOR,
                                                        path_utils.data_name())
    assert path_utils.tools_root().startswith(_profile(home)["LOCALAPPDATA"])
    with pytest.raises(SystemExit) as stop:
        path_utils.refuse_real_profile()
    assert stop.value.code == 4 and "refused" in capsys.readouterr().err
    assert not home.exists()


def test_start_check_exits_4_with_the_text_on_stderr(tmp_path, lane, monkeypatch, capsys):
    for name, value in _profile(tmp_path / "home").items():
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    with pytest.raises(SystemExit) as stop:
        path_utils.refuse_real_profile()
    assert stop.value.code == 4 and "refused" in capsys.readouterr().err
    monkeypatch.setenv("APPDATA", str(tmp_path / "lane-env" / "APPDATA"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "lane-env" / "LOCALAPPDATA"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "lane-env" / "XDG_DATA_HOME"))
    path_utils.refuse_real_profile()                                    # moved: no stop


# The child: this checkout taken for a lane copy, every open / connect / sqlite open / folder made recorded to a file,
# then the program run as `python <program>` would run it.
_CHILD = r"""
import atexit, json, os, runpy, sys
seen = []
def _hook(event, args):
    if event in ("open", "socket.connect", "sqlite3.connect", "os.mkdir"):
        seen.append([event, repr(args[0] if event != "socket.connect" else args[1:])])
sys.addaudithook(_hook)
out = sys.argv[1]
atexit.register(lambda: open(out, "w", encoding="utf-8").write(json.dumps(seen)))
from app import path_utils
path_utils._LANE_COPY = True
kind, target = sys.argv[2], sys.argv[3]
sys.argv = [target] + sys.argv[4:]
runpy.run_module(target, run_name="__main__", alter_sys=True) if kind == "module" else \
    runpy.run_path(target, run_name="__main__")
"""


@pytest.mark.parametrize("kind, target, args", [
    # a DevTest drill (2026-12-08's), pointed at a port nothing listens on: it never reaches it
    ("path", "tests/connect/live_full_swap_drill.py", ["--profile", "DevTest", "--url", "http://127.0.0.1:9"]),
    ("path", "tests/connect/live_word_list_drill.py", ["--profile", "DevTest", "--url", "http://127.0.0.1:9"]),
    ("path", "app_entry.py", ["--headless", "no-such-command"]),        # the program's entry, as a screenshot run starts
    ("module", "app.cli", ["version"]),                                 # surasura-cli
])
def test_a_drill_the_program_and_the_cli_started_on_the_real_profile_stop_before_they_open_anything(
        tmp_path, kind, target, args):
    home = tmp_path / "home"
    seen = tmp_path / "seen.json"
    env = dict(os.environ, PYTHONIOENCODING="utf-8", **_profile(home))
    for name in ("PYTEST_CURRENT_TEST", "SURASURA_TEST_ROOT", "PYTEST_ADDOPTS"):
        env.pop(name, None)
    out = subprocess.run([sys.executable, "-c", _CHILD, str(seen), kind, target] + args, cwd=PROJECT, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=120)
    err = out.stderr.decode("utf-8", "replace")
    assert out.returncode == 4 and "refused" in err, (out.returncode, err[-2000:])
    events = json.loads(seen.read_text(encoding="utf-8"))
    # nothing connected, no database opened, nothing made, no file opened outside the program's own checkout and
    # Python's (its modules, read to start)
    assert not [e for e in events if e[0] in ("socket.connect", "sqlite3.connect", "os.mkdir")], events
    outside = [e for e in events if e[0] == "open" and str(home).lower().replace("\\", "/")
               in e[1].lower().replace("\\\\", "/").replace("\\", "/")]
    assert not outside, outside
    assert not home.exists()


def test_every_live_drill_stops_on_the_real_profile_before_anything_else():
    # A drill is started by hand from a lane copy (a runner script, under the anki lock), never by pytest: its start
    # check is the one place that refuses the real profile before the drill's own set-up (a module-level import may
    # already read the bases). A new drill copies an older one; this keeps the check its first statements.
    import ast
    import glob
    drills = sorted(glob.glob(os.path.join(PROJECT, "tests", "connect", "live_*.py")))
    assert drills
    missing = []
    for path in drills:
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        main = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "main"]
        first = main[0].body[:4] if main else []
        calls = [s.value.func for s in first if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)]
        if not any(getattr(f, "id", None) == "refuse_real_profile" or getattr(f, "attr", None) == "refuse_real_profile"
                   for f in calls):
            missing.append(os.path.basename(path))
    assert not missing, f"these drills' main() never calls path_utils.refuse_real_profile() first: {missing}"
