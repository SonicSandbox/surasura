"""W3.5 part 3 — the start gate's decisions (`app/services/first_run.py`; S3.1 D3, D12).

What a wrong answer would cost, in order:
  * an installed library that is offline (a NAS, OneDrive, a drive unplugged) made again, empty, in its place (D3) — the
    window would then show the learner an empty library and the store would start over;
  * a library folder holding a program worked in (IK-1);
  * Controlled Folder Access refusing the library with no word of how to allow Surasura (D12).
(2.x's import is gone — lean, Sonic 2026-12-11: a first start always starts fresh.)

Every root is a temp folder: USERPROFILE, APPDATA, LOCALAPPDATA and XDG_DATA_HOME point into tmp_path, the test root
(conftest) is the library. An installed program is `path_utils.installed_library()` answering a library folder (a
frozen program reading its library.json: the one switch the layout reads)."""
import hashlib
import json
import os
import time

import pytest

from app import path_utils
from app.services import first_run


def _root():
    return os.environ["SURASURA_TEST_ROOT"]


@pytest.fixture(autouse=True)
def profile(tmp_path, monkeypatch):
    """No test reaches the real profile: Inno's folders follow USERPROFILE, path_utils' the AppData variables."""
    for name, sub in (("USERPROFILE", "profile"), ("APPDATA", "Roaming"), ("LOCALAPPDATA", "Local"),
                      ("XDG_DATA_HOME", "Roaming")):
        monkeypatch.setenv(name, str(tmp_path / sub))
    return tmp_path


def _installed(monkeypatch, library):
    monkeypatch.setattr(path_utils, "installed_library", lambda: library)
    return library


def _known(library, language):
    return os.path.join(library, "User Files", language, "KnownWord.json")


def _write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode = "wb" if isinstance(data, bytes) else "w"
    with open(path, mode, **({} if mode == "wb" else {"encoding": "utf-8"})) as f:
        f.write(data)
    return path


def _tree(folder):
    """Every file under `folder`: {relative path: sha256}, and every folder."""
    out = {}
    for dirpath, dirs, files in os.walk(folder):
        for d in dirs:
            out[os.path.relpath(os.path.join(dirpath, d), folder) + os.sep] = None
        for name in files:
            with open(os.path.join(dirpath, name), "rb") as f:
                out[os.path.relpath(os.path.join(dirpath, name), folder)] = hashlib.sha256(f.read()).hexdigest()
    return out


# --- refusals ------------------------------------------------------------------------------------------------------

def test_a_library_that_was_there_and_is_missing_is_refused_and_nothing_is_made(tmp_path, monkeypatch):
    nas = tmp_path / "NAS 共有" / "Surasura"
    library = _installed(monkeypatch, str(nas))
    os.makedirs(library)
    assert first_run.run(first_run.state())["status"] == "done"          # its first start: seen there, recorded
    os.rmdir(library)
    os.rmdir(os.path.dirname(library))                                   # the share went offline

    st = first_run.state()
    assert st["state"] == first_run.LIBRARY_MISSING and first_run.needs_run(st)
    result = first_run.run(st)
    assert result["status"] == "refused" and result["reason"] == "library_missing"
    assert not os.path.exists(os.path.dirname(library)), "never made again, not even its parent (D3)"
    assert not path_utils.library_available()


def test_a_library_folder_never_seen_here_is_made_only_when_the_user_says_so(tmp_path, monkeypatch):
    # AD-2: the installer writes only library.json (no stamp) and never makes the folder, so a new install's first
    # start looks exactly like a library offline that this PC never saw (a new PC's OneDrive Documents not synced
    # yet; the note wiped while the NAS is away). Made by itself, the user's real library would get an empty twin.
    library = _installed(monkeypatch, str(tmp_path / "OneDrive" / "Documents" / "Surasura"))
    os.makedirs(os.path.dirname(library))                                # the parent is there, the library isn't
    st = first_run.state()
    assert st["state"] == first_run.LIBRARY_NEW and st["create"] and first_run.needs_run(st)
    result = first_run.run(st)                                           # the gate's run with no answer
    assert result["status"] == "refused" and result["reason"] == "library_new"
    assert not os.path.exists(library) and first_run.read_note()["libraries"] == {}

    assert first_run.run(st, fresh=True)["status"] == "done"             # *Start with a new, empty library here*
    assert os.path.isdir(library) and os.listdir(library) == []
    st = first_run.state()
    assert st["state"] == first_run.READY and not st["create"] and not first_run.needs_run(st)


def test_folder_access_denied_says_how_to_allow_surasura_and_leaves_no_folder(tmp_path, monkeypatch):
    def denied(path):
        raise PermissionError(13, "Access is denied", path)

    monkeypatch.setattr(first_run, "_write_probe", denied)
    library = _installed(monkeypatch, str(tmp_path / "Documents" / "Surasura"))
    result = first_run.run(first_run.state(), fresh=True)
    assert result["status"] == "blocked" and result["reason"] == "access_denied"
    assert result["message"] == first_run.CFA_MESSAGE.format(folder=library, exe="Surasura.exe")
    assert not os.path.exists(os.path.dirname(library))
    assert first_run.read_note()["libraries"] == {}, "a refused library is not recorded as seen"


def test_a_library_folder_holding_a_program_is_refused_and_never_written(tmp_path, monkeypatch):
    # AD-8 (IK-1): a program unzipped into the library later; Surasura would work in that program's live folder.
    library = _installed(monkeypatch, str(tmp_path / "Documents" / "Surasura"))
    _write(_known(library, "ja"), json.dumps({"words": [{"dictForm": "冒険", "knownStatus": "KNOWN"}]},
                                             ensure_ascii=False))
    _write(os.path.join(library, "Surasura.exe"), b"MZ 2.5 program")
    _write(os.path.join(library, "User Files", "ja", "Blacklist.txt"), "旅行\n")
    before = _tree(library)
    st = first_run.state()
    assert st["state"] == first_run.HOLDS_PROGRAM and first_run.needs_run(st)
    result = first_run.run(st)
    assert result["status"] == "refused" and result["reason"] == "holds_program"
    assert _tree(library) == before and first_run.read_note()["libraries"] == {}


# --- who is asked -------------------------------------------------------------------------------------------------

def test_a_2x_user_is_never_asked_to_bring_anything_over(tmp_path, monkeypatch):
    # Lean (Sonic 2026-12-11): 2.x's import is gone. 2.x's own per-user folder and install note on this PC change
    # nothing: an installed library there is ready; a new one is the welcome step, made only on the user's word.
    legacy = tmp_path / "Local" / "SonicSandbox" / "Surasura"
    _write(str(legacy / "installs.json"), json.dumps([{"data_root": str(tmp_path / "Surasura 2")}]))
    _installed(monkeypatch, _root())
    assert first_run.state()["state"] == first_run.READY
    library = _installed(monkeypatch, str(tmp_path / "Documents" / "Surasura"))
    st = first_run.state()
    assert st["state"] == first_run.LIBRARY_NEW and st["create"]
    assert first_run.run(st, fresh=True)["status"] == "done" and os.listdir(library) == []


# --- the note, and an everyday start's speed -----------------------------------------------------------------------

def test_an_unreadable_gate_note_counts_as_none_and_is_kept_beside_the_new_one(monkeypatch):
    # Haiku correctness 3: written over, its other libraries' records (a fresh start chosen) would be lost.
    _write(first_run.note_path(), "{ not json")
    assert first_run.read_note() == {"version": first_run.NOTE_VERSION, "libraries": {}}
    library = _installed(monkeypatch, _root())
    assert first_run.record(library)
    assert first_run._key(library) in first_run.read_note()["libraries"]
    folder = os.path.dirname(first_run.note_path())
    kept = [n for n in os.listdir(folder) if n.startswith(first_run.NOTE + ".unreadable-")]
    assert len(kept) == 1
    with open(os.path.join(folder, kept[0]), encoding="utf-8") as f:
        assert f.read() == "{ not json"


def test_a_start_reads_the_gates_note_once(monkeypatch):
    # AD-13: the note is read on every installed start.
    _installed(monkeypatch, _root())
    reads = []
    real = first_run.read_note
    monkeypatch.setattr(first_run, "read_note", lambda: reads.append(1) or real())
    first_run.state()
    assert len(reads) == 1


def test_an_everyday_start_decides_in_well_under_a_frame(tmp_path, monkeypatch):
    # The gate asks on the window's thread before the first paint: file checks only (measured ~0.2 ms here).
    _installed(monkeypatch, _root())
    assert first_run.run(first_run.state())["status"] == "done"
    best = min(_timed(first_run.state) for _ in range(5))
    assert best < 0.05, best


def _timed(fn):
    t0 = time.perf_counter()
    st = fn()
    assert not first_run.needs_run(st)
    return time.perf_counter() - t0


# --- 3.0.1: Windows' Controlled folder access (app/cfa.py; the move itself: tests/test_library_move.py) -------------

def _documents_library(tmp_path, monkeypatch, on=True):
    from tests.test_cfa import fake_registry
    documents = str(tmp_path / "profile" / "Documents")
    library = os.path.join(documents, "Surasura")
    os.makedirs(os.path.join(library, "User Files", "ja"))
    _write(_known(library, "ja"), json.dumps({"words": [{"dictForm": "勉強", "knownStatus": "KNOWN"}]},
                                             ensure_ascii=False))
    fake_registry(monkeypatch, switch=1 if on else 0, documents=documents)
    _installed(monkeypatch, library)
    first_run.record(library)
    return documents, library


def test_a_library_windows_wont_let_surasura_write_is_blocked_with_both_ways_out(tmp_path, monkeypatch):
    # Mattias, 2026-11-10: Defender's Controlled folder access refused every write into Documents\Surasura.
    from app import cfa
    from tests.test_cfa import refuse_inside
    documents, library = _documents_library(tmp_path, monkeypatch)
    refuse_inside(monkeypatch, documents)
    st = first_run.state()
    assert st["state"] == first_run.READY and st["cfa"] is True and first_run.needs_run(st)
    result = first_run.run(st)
    assert result["status"] == "blocked" and result["reason"] == "cfa"
    assert result["message"] == cfa.words(library)
    assert result["cfa"] == {"library": library, "target": cfa.move_target(), "programs": cfa.programs()}
    assert result["blacklist"] is None, "nothing runs on a library Windows refuses"


def test_a_library_surasura_is_allowed_to_write_goes_on_and_leaves_no_check_file(tmp_path, monkeypatch):
    _documents, library = _documents_library(tmp_path, monkeypatch)
    before = sorted(os.listdir(library))
    st = first_run.state()
    assert st["cfa"] is True
    assert first_run.run(st)["status"] == "done"
    assert sorted(os.listdir(library)) == before


def test_with_cfa_off_an_everyday_start_makes_no_write_check(tmp_path, monkeypatch):
    from app import cfa
    _documents_library(tmp_path, monkeypatch, on=False)
    monkeypatch.setattr(cfa, "probe", lambda folder: pytest.fail("a write check with CFA off"))
    st = first_run.state()
    assert st["cfa"] is False and not first_run.needs_run(st)
    assert first_run.run(st)["status"] == "done"


def test_a_new_library_in_documents_that_windows_refuses_is_the_same_blocked_answer(tmp_path, monkeypatch):
    from tests.test_cfa import fake_registry
    documents = str(tmp_path / "profile" / "Documents")
    os.makedirs(documents)
    fake_registry(monkeypatch, switch=1, documents=documents)

    def denied(path):
        raise PermissionError(13, "Access is denied", path)
    monkeypatch.setattr(first_run, "_write_probe", denied)
    library = _installed(monkeypatch, os.path.join(documents, "Surasura"))
    result = first_run.run(first_run.state(), fresh=True)
    assert result["status"] == "blocked" and result["reason"] == "cfa" and not os.path.exists(library)
