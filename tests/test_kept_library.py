"""The kept library (`plan_file_cases.kept_library`): a Generate once per key, a clean copy for each test.

Many tests set up with one full Generate of the same library. The helper runs it once a pytest process and puts a clean
copy back at the same path for each test. What would go wrong without these tests: a test reading what the one before it
left (a move, a mark, a deleted file), a library that reads as out of date in its new test, or two settings sharing one
Generate.

RP-2's libraries (real Japanese and Chinese text). The up-to-date test runs a real Generate; the others stand in for it
(`stand_in`: the library is really built, its result one file), as what they prove is the keeping, not the analysis.
"""
import os
import shutil
import sqlite3
import sys
import threading
import time

import pytest

from tests import plan_file_cases as cases

REUSED = "Nothing affecting the analysis changed"      # the analyzer's own words for a run it doesn't need


@pytest.fixture(params=["ja", "zh"])
def language(request):
    return request.param


@pytest.fixture
def stand_in(monkeypatch):
    """Each Generate asked for, without the analyzer: [root]. The libraries kept are this test's alone."""
    ran = []

    def generate(root, case, extra_env=None, extra_args=(), argv=None):
        ran.append(root)
        os.makedirs(os.path.join(root, "results"), exist_ok=True)
        with open(os.path.join(root, "results", "priority_learning_list.csv"), "w", encoding="utf-8") as f:
            f.write("Word\n眼鏡\n")
    monkeypatch.setattr(cases, "generate", generate)
    monkeypatch.setattr(cases, "_KEPT_FOR", {})
    # part of the key, so a folder of these tests' own: a real library kept for the same settings (test_update_start's)
    # would else be built over, and its next test handed this one-file stand-in
    monkeypatch.setenv("KEPT_STAND_IN", "1")
    return ran


def _argv(language, settings):
    from app import run_args
    return run_args.analyzer_args(settings, language, headless=True)[1:]


def _ask(factory, monkeypatch, language, argv=None, extra_env=None, **over):
    settings = dict({"target_language": language, "anki_connect_url": "http://127.0.0.1:9"}, **over)
    return cases.kept_library(factory, f"rp2-{language}", monkeypatch, settings,
                              _argv(language, settings) if argv is None else argv, extra_env=extra_env)


def _tree(root):
    """{relative path: (its bytes, its time in ns)} of every file, and every folder's name."""
    out = {}
    for folder, dirs, files in os.walk(root):
        for name in dirs:
            out[os.path.relpath(os.path.join(folder, name), root)] = "folder"
        for name in files:
            path = os.path.join(folder, name)
            with open(path, "rb") as f:
                out[os.path.relpath(path, root)] = (f.read(), os.stat(path).st_mtime_ns)
    return out


def test_two_asks_with_one_key_run_one_generate_at_one_path(stand_in, tmp_path_factory, monkeypatch, language):
    first = _ask(tmp_path_factory, monkeypatch, language)
    second = _ask(tmp_path_factory, monkeypatch, language)
    assert len(stand_in) == 1
    assert second == first, "a run's signature holds the folder: another path reads as out of date"
    for name, folder in (("SURASURA_TEST_ROOT", ""), ("APPDATA", "appdata"), ("LOCALAPPDATA", "localappdata")):
        assert os.environ[name] == os.path.join(first, folder).rstrip("\\/"), "this test's data root"


def test_what_the_last_test_changed_added_or_deleted_is_back_with_its_time(stand_in, tmp_path_factory, monkeypatch,
                                                                         language):
    root = _ask(tmp_path_factory, monkeypatch, language)
    as_left = _tree(root)
    texts = [path for path, held in as_left.items() if path.startswith("data") and held != "folder"]
    known = os.path.join(root, "User Files", language, "KnownWord.json")
    size = os.path.getsize(known)
    with open(known, "r+b") as f:                       # the same size: only its bytes and time say it changed
        f.write(b" ")
    assert os.path.getsize(known) == size
    os.remove(os.path.join(root, texts[0]))
    with open(os.path.join(root, "results", "left_behind.csv"), "w", encoding="utf-8") as f:
        f.write("図書館\n")
    shutil.rmtree(os.path.join(root, "templates"))
    assert _tree(root) != as_left
    assert _tree(_ask(tmp_path_factory, monkeypatch, language)) == as_left


def test_other_settings_arguments_environment_or_case_generate_anew(stand_in, tmp_path_factory, monkeypatch, language):
    settings = {"target_language": language, "anki_connect_url": "http://127.0.0.1:9"}
    argv = _argv(language, settings)
    roots = [_ask(tmp_path_factory, monkeypatch, language),
             _ask(tmp_path_factory, monkeypatch, language, argv=argv, connect_enabled=True),
             _ask(tmp_path_factory, monkeypatch, language, argv=argv + ["--max-contexts=5"]),
             _ask(tmp_path_factory, monkeypatch, language, extra_env={"SURASURA_SENTENCE_TABLE": "1"}),
             cases.kept_library(tmp_path_factory, f"samples-{language}", monkeypatch, settings, argv)]
    assert len(stand_in) == 5 and len(set(roots)) == 5
    monkeypatch.setenv("SURASURA_TEST_DAY", "2026-01-01")   # set by the test itself: a Generate reads it too
    _ask(tmp_path_factory, monkeypatch, language)
    assert len(stand_in) == 6


def test_an_anki_miner_home_that_isnt_there_is_one_key_and_a_real_one_another(stand_in, tmp_path_factory, monkeypatch,
                                                                            tmp_path, language):
    # why: tests/connect names an absent home of each test's own; keyed by its path, no two of its tests would share
    for name in ("one", "two"):
        monkeypatch.setenv("ANKI_MINER_HOME", str(tmp_path / name))
        _ask(tmp_path_factory, monkeypatch, language)
    assert len(stand_in) == 1
    (tmp_path / "two").mkdir()                          # its dictionaries would be read by the journey's page
    _ask(tmp_path_factory, monkeypatch, language)
    assert len(stand_in) == 2


def test_without_monkeypatch_the_tests_own_data_root_stays(stand_in, tmp_path_factory, monkeypatch, language):
    # why: a test that only starts children under the library keeps its own process at the root conftest gave it; its
    # library has no settings.json, as its Generate alone made it
    own = os.environ["SURASURA_TEST_ROOT"]
    root = cases.kept_library(tmp_path_factory, f"rp2-{language}")
    assert os.environ["SURASURA_TEST_ROOT"] == own != root
    assert not os.path.exists(os.path.join(root, "settings.json"))
    assert cases.kept_library(tmp_path_factory, f"rp2-{language}", extra_args=["--only-i-plus-one"]) != root
    assert cases.kept_library(tmp_path_factory, f"rp2-{language}") == root and len(stand_in) == 2


def test_a_generate_that_failed_is_run_again_never_kept(stand_in, tmp_path_factory, monkeypatch, language):
    works = cases.generate

    def fails(root, *args, **kwargs):
        raise RuntimeError("Generate failed (1)")
    with monkeypatch.context() as patched:
        patched.setattr(cases, "generate", fails)
        with pytest.raises(RuntimeError):
            _ask(tmp_path_factory, monkeypatch, language)
    assert cases.generate is works
    root = _ask(tmp_path_factory, monkeypatch, language)
    assert len(stand_in) == 1 and os.path.exists(os.path.join(root, "results", "priority_learning_list.csv"))


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows refuses to remove an open file")
def test_a_file_left_open_fails_and_names_it_and_its_test(stand_in, tmp_path_factory, monkeypatch, language):
    root = _ask(tmp_path_factory, monkeypatch, language)
    path = os.path.join(root, "results", "left_open.db")
    left = sqlite3.connect(path)                        # a store a test never closed
    left.execute("CREATE TABLE words (word TEXT)")
    monkeypatch.setattr(cases, "LET_GO_S", 0.3)
    try:
        with pytest.raises(AssertionError) as failed:
            _ask(tmp_path_factory, monkeypatch, language)
        assert "left_open.db" in str(failed.value)
        assert "test_a_file_left_open_fails_and_names_it_and_its_test" in str(failed.value)
    finally:
        left.close()
    assert not os.path.exists(os.path.join(_ask(tmp_path_factory, monkeypatch, language), "results", "left_open.db"))
    assert len(stand_in) == 1, "closed since: the clean copy again"


def test_a_store_written_to_and_closed_lets_the_library_go(stand_in, tmp_path_factory, monkeypatch, language):
    # why: the app keeps a store's write-lock file open for the process's life (`library_store._WriteLock`), so every
    # library a test wrote to and closed was refused to the next test on Windows; elsewhere the lock would stay on a
    # file that is gone. One a test still holds is a leak, and still fails
    from app import library_store
    root = _ask(tmp_path_factory, monkeypatch, language)
    db = os.path.join(root, "index", f"library_{language}.db")
    lock = library_store._write_lock_for(db)
    lock.acquire()                                      # one write of the store's
    lock.release()
    assert _ask(tmp_path_factory, monkeypatch, language) == root and lock.file.fd is None
    lock = library_store._write_lock_for(db)
    lock.acquire()                                      # a write that never ended
    try:
        with pytest.raises(AssertionError, match="still holds the write lock"):
            _ask(tmp_path_factory, monkeypatch, language)
    finally:
        lock.release()
    _ask(tmp_path_factory, monkeypatch, language)
    assert len(stand_in) == 1


def test_a_handle_nothing_uses_any_more_is_let_go_not_blamed(stand_in, tmp_path_factory, monkeypatch, language):
    # why: a window's reader dropped unclosed at a test's end is held by its own cycle until Python's collector comes by
    # (`moves.Numbers` over a store: test_finish_replan): no leak of the test's, yet Windows refused the folder
    root = _ask(tmp_path_factory, monkeypatch, language)
    dropped = [sqlite3.connect(os.path.join(root, "results", "reader.db"))]
    dropped[0].execute("CREATE TABLE words (word TEXT)")
    dropped.append(dropped)
    del dropped
    assert _ask(tmp_path_factory, monkeypatch, language) == root and len(stand_in) == 1


def test_a_store_the_app_is_still_closing_is_waited_for(stand_in, tmp_path_factory, monkeypatch, language):
    # why: a store write starts the app's helper and its reads ahead, which end by themselves a moment after the test
    # (test_p33_steps, one run in two): never a leak of the test's
    root = _ask(tmp_path_factory, monkeypatch, language)
    path, opened = os.path.join(root, "results", "read_ahead.db"), threading.Event()

    def read_ahead():
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE words (word TEXT)")
        opened.set()
        time.sleep(0.5)
        conn.close()
    reader = threading.Thread(target=read_ahead)
    reader.start()
    assert opened.wait(10)
    assert _ask(tmp_path_factory, monkeypatch, language) == root and not os.path.exists(path)
    reader.join(10)


def test_what_the_app_remembers_by_path_goes_with_the_library(stand_in, tmp_path_factory, monkeypatch, language):
    # why: "backed up once a session" and a store's own bumps are kept by path; with one path for every test, the
    # second would get no backup, and would take the first's changes for its own
    from app import library_store
    from app.services import word_lists
    root = _ask(tmp_path_factory, monkeypatch, language)
    listed = os.path.normcase(os.path.join(root, "User Files", language, "IgnoreList.txt"))
    store = os.path.normcase(os.path.join(root, "data", language, "library.db")).replace("\\", "/")
    monkeypatch.setattr(word_lists, "_BACKED_UP", {listed, "elsewhere"})
    monkeypatch.setattr(library_store, "_OWN_BUMPS", {store: {"order": 3}, ("elsewhere", 1): {"order": 1}})
    _ask(tmp_path_factory, monkeypatch, language)
    assert word_lists._BACKED_UP == {"elsewhere"}
    assert library_store._OWN_BUMPS == {("elsewhere", 1): {"order": 1}}, "another library's are its own"


def test_a_look_junban_remembers_by_the_lists_own_file_goes_too(stand_in, tmp_path_factory, monkeypatch, language):
    # why: "this list was looked at: no more looks for parked cards" is kept by language and deck, the list's path, time
    # and size beside it; a clean copy has all three again, so the next test's first job would look for no parked card
    cases.needs_junban()
    from modules.junban import reposition
    root = _ask(tmp_path_factory, monkeypatch, language)
    path = os.path.join(root, "results", "priority_learning_list.csv")
    st = os.stat(path)
    elsewhere = ((language, ("Another",)), (os.path.join("elsewhere", "list.csv"), 1, 1, "later", ()))
    monkeypatch.setattr(reposition, "_PARKED_READ", dict([
        ((language, ("TheBank",)), (path, st.st_mtime_ns, st.st_size, "later", ())), elsewhere]))
    _ask(tmp_path_factory, monkeypatch, language)
    assert os.stat(path).st_mtime_ns == st.st_mtime_ns, "the clean copy's list is that very file to the memo"
    assert reposition._PARKED_READ == dict([elsewhere])


def test_a_library_handed_out_again_reads_as_up_to_date(tmp_path_factory, monkeypatch, language):
    # a real Generate, then the analyzer asked again on the second hand-out: it finds nothing to do
    settings = {"target_language": language, "anki_connect_url": "http://127.0.0.1:9"}
    _ask(tmp_path_factory, monkeypatch, language)
    root = _ask(tmp_path_factory, monkeypatch, language)
    said = cases.generate(root, f"rp2-{language}", argv=_argv(language, settings))
    assert REUSED in said, said[-1500:]
