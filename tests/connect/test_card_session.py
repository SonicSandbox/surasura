"""Connect's active pass may reuse one capable Miner. Never replay a lost write."""
import json
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.connect import anki_miner as miner, stopping


@pytest.fixture
def program(tmp_path):
    # Each launch leaves its first argument. A broken pipe after a write must not start a second mine.
    path = tmp_path / "鉱山.py"
    path.write_text("""
import json, os, sys
from pathlib import Path
log = Path(__file__).with_suffix(".log")
with log.open("a") as f:
    print(sys.argv[2], file=f)

def answer(args):
    if 'crash' in args:
        sys.exit(5)
    if 'wait' in args:
        sys.stdin.readline()
    print(json.dumps(dict(schema=1, command='check' if 'wrong' in args else args[0], ok=True, result={'ready':True}, pid=os.getpid())), flush=True)

if sys.argv[2] == 'session':
    if os.environ.get("TEST_SESSION_EXIT"):
        sys.exit(1)
    for line in sys.stdin.buffer:
        answer(json.loads(line))
else:
    answer(sys.argv[2:])
""", encoding="utf-8")
    return str(path)


def check(path, enabled=True):
    info = {"features": ["card-session"] if enabled else []}
    miner.preflight(path, "ja", "", known=(info, None))


def launches(path):
    return Path(path).with_suffix(".log").read_text().splitlines()


def test_one_worker_per_pass_only_when_supported(program):
    with miner.card_session():
        check(program, False)
        check(program)
        first = miner.api(program, ["mine", "新しい本"])
        check(program)
        assert miner.api(program, ["render", "学习"])["pid"] == first["pid"]
    check(program)
    assert launches(program) == ["check", "session", "check"]


def test_failed_write_is_not_retried(program):
    with miner.card_session():
        check(program)
        with pytest.raises(miner.AnkiMinerError) as err:
            miner.api(program, ["mine", "crash"])
        assert err.value.kind == "crashed"
        assert launches(program) == ["session"]
        check(program)
    assert launches(program) == ["session", "check"]


def test_broken_session_falls_back_for_the_pass_only(program, monkeypatch):
    monkeypatch.setenv("TEST_SESSION_EXIT", "1")
    with miner.card_session():
        check(program)
        check(program)     # preflight sees the feature again
        miner.api(program, ["mine", "first"])
    assert launches(program) == ["session", "check", "check", "mine"]
    monkeypatch.delenv("TEST_SESSION_EXIT")
    with miner.card_session():
        check(program)
    assert launches(program)[-1] == "session"


def test_session_launch_failure_disables_reuse(program, monkeypatch):
    start = miner._popen
    attempts = []

    def launch(args, **kwargs):
        attempts.append(args[-1])
        if args[-1] == "session":
            raise OSError("pipe unavailable")
        return start(args, **kwargs)

    monkeypatch.setattr(miner, "_popen", launch)
    with miner.card_session():
        with pytest.raises(miner.AnkiMinerError, match="pipe unavailable"):
            check(program)
        check(program)
    assert len(attempts) == 2 and launches(program) == ["check"]


def test_abort_releases_all_pipes_without_waiting_for_a_blocked_reader(monkeypatch):
    session = miner._CardSession()
    release, closed = threading.Event(), threading.Event()
    order = []

    def blocked():
        order.append(("stdin", threading.current_thread().daemon))
        release.wait(5)

    def finished():
        order.append(("stdout", threading.current_thread().daemon))

    session.proc = SimpleNamespace(stdin=SimpleNamespace(close=blocked),
                                   stdout=SimpleNamespace(close=finished),
                                   stderr=SimpleNamespace(close=closed.set))
    monkeypatch.setattr(stopping, "end", lambda proc, collect: None)
    reply = SimpleNamespace(ready=SimpleNamespace(wait=lambda timeout: False))
    try:
        session.abort(reply)
        assert session.proc is None and not closed.is_set()
    finally:
        release.set()
    assert closed.wait(5)
    assert order == [("stdin", True), ("stdout", True)]


def test_restart_on_program_change_and_reject_wrong_reply(program):
    with miner.card_session():
        check(program)
        with open(program, "a", encoding="utf-8") as f:
            f.write("# upgraded")
        check(program)
        with pytest.raises(miner.AnkiMinerError) as err:
            miner.api(program, ["mine", "wrong"])
        assert err.value.kind == "crashed"
        check(program)
    assert launches(program) == ["session", "session", "check"]


def test_worker_reloads_after_priority_or_profile_changes_and_closes_on_error(program, tmp_path, monkeypatch):
    monkeypatch.setattr(miner, "home", lambda: str(tmp_path))
    procs = []
    start = miner._popen

    def launch(*args, **kwargs):
        procs.append(start(*args, **kwargs))
        return procs[-1]

    monkeypatch.setattr(miner, "_popen", launch)
    with pytest.raises(RuntimeError, match="abandoned"):
        with miner.card_session():
            check(program)
            monkeypatch.setattr(miner, "LOW_PRIORITY", True)
            check(program)
            (tmp_path / "gui_config.json").write_text("{}")
            check(program)
            raise RuntimeError("abandoned")
    assert len(procs) == 3 and all(proc.poll() is not None for proc in procs)


def test_session_obeys_stop_and_timeout(program, monkeypatch):
    with miner.card_session():
        check(program)
        monkeypatch.setattr(miner, "POLL_S", .01)
        with pytest.raises(stopping.Stopped):
            miner.api(program, ["mine", "wait"], on_poll=lambda: stopping.END)
        check(program)
        with pytest.raises(miner.AnkiMinerError) as err:
            miner.api(program, ["mine", "wait"], timeout=.05)
        assert err.value.kind == "timeout"
    assert launches(program) == ["session", "session"]


def test_only_capable_mining_preflight_skips_optional_inventory(monkeypatch):
    calls = []

    def api(path, args):
        calls.append((path, args))
        online = len(calls) != 2
        return {"ok": True, "result": {"ready": online, "items": [{"name": "anki", "ok": online}]}}

    monkeypatch.setattr(miner, "api", api)
    known = ({"features": ["card-session", "mine-readiness-v1"]}, "学習")
    args = ["check", "--language", "ja", "--profile", "学習"]
    with miner.card_session():
        assert miner.preflight("miner", "ja", "", known) == known
        with pytest.raises(miner.AnkiMinerError) as err:
            miner.preflight("miner", "ja", "", known)
        assert err.value.kind == "anki-closed"
        miner.check("miner", "ja", "学習")
        miner.preflight("older", "ja", "", ({"features": ["card-session"]}, "学習"))
        miner.preflight("single", "ja", "", ({"features": ["mine-readiness-v1"]}, "学習"))
    miner.preflight("miner", "ja", "", known)
    assert calls == [("miner", args + ["--mine-only"])] * 2 + [
        ("miner", args), ("older", args), ("single", args + ["--mine-only"]), ("miner", args + ["--mine-only"])]

@pytest.mark.parametrize("supported", [False, True])
def test_audio_only_requests(program, tmp_path, monkeypatch, supported):
    from app.connect import add_audio, lineup
    jobs = []

    def capture(path, args, **kwargs):
        jobs.append(json.loads(Path(args[1]).read_text(encoding="utf-8")))
        return {"ok": True, "runs": []}

    monkeypatch.setattr(miner, "api", capture)
    with pytest.raises(miner.AnkiMinerError, match="no answer"):
        add_audio.cut(program, "ja", None, {1: lineup.Cue("a.mkv", "b.srt", 0, 1, "本")}, str(tmp_path),
                      audio_only=supported)
    assert jobs[0].get("audio_only") is (True if supported else None)


@pytest.mark.parametrize("omit", [False, True])
def test_export_omits_connection_only_on_request(program, tmp_path, monkeypatch, omit):
    def capture(path, args, **kwargs):
        assert ("--no-keys" in args) is omit
        Path(args[args.index("--out") + 1]).write_text("{}", encoding="utf-8")
        return {"ok": True}

    monkeypatch.setattr(miner, "api", capture)
    assert miner.settings_export(program, "ja", str(tmp_path / "settings.json"), no_keys=omit) == {}
