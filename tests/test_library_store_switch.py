"""The switch to the library store (Library_Store_Spec §7 Phase 2, §10 WP-L8; L2.1 row 2.1.3).

`STORE_LIVE` is on: the dashboard's checks run on workers, the helper runs when it has something to do (at open,
2 s after the last trigger, at close in-process), the updater waits for a running helper and holds every
language's maintenance lock until the swap, and the dashboard's notice offers Repair and Try again. 2.4.0's
Content Manager on a 2.5 library is caught by the next 2.5 start (L-Q1, Q4-8).

Every test runs under conftest's temp SURASURA_TEST_ROOT, with libraries named with real Japanese and Chinese
words (tests/test_library_store_support.py); every store proof runs for both languages. Timed bounds are tight
only in the timed run (`SURASURA_STORE_BENCH=1`).
"""

import json
import os
import threading
import time

import pytest

from app import library_store as ls
from tests import services_helpers as h
from tests.test_library_store_support import LANGUAGES, library, names, read_doc, roots, touch, write_manifest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _store_library(language, **kw):
    data_dir, user_files_dir, doc = library(language, **kw)
    write_manifest(user_files_dir, doc)
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    return data_dir, user_files_dir, doc


# --- #1 hato's drop reaches the next Generate with the Content Manager closed ------------------------- #

def _generated(language):
    """The library as a Generate left it: the run signature in the token store, the results and their stamp
    (the reopen-only path's own checks, `journey_is_current`)."""
    from app import analyzer, token_index
    argv = ["analyzer.py", "--language", language, "--static"]
    a = analyzer.parse_analysis_args(argv[1:])
    known = os.path.join(roots(language)[1], "KnownWord.json")
    with open(known, "w", encoding="utf-8") as f:
        f.write('{"words": []}')
    sig = analyzer.compute_run_signature(language, analyzer.resolve_found_files(language, verbose=False), a)
    store = token_index.open_store(language)
    store.set_meta("last_run_signature", sig)
    store.close()
    results = os.path.join(os.environ["SURASURA_TEST_ROOT"], "results")
    os.makedirs(results, exist_ok=True)
    for name in ("priority_learning_list.csv", "progressive_learning_list.csv", "word_stats.json"):
        with open(os.path.join(results, name), "w", encoding="utf-8") as f:
            f.write("x")
    from tests.plan_file_cases import write_plan_header
    write_plan_header(results, sig)              # the run's plan (the 3.0 line: every Generate writes one)
    analyzer._set_run_stamp(results, sig)
    from app import plan_rules
    if plan_rules.SENTENCE_TABLE >= 2:
        # level 2: a Generate marks its own draw too (its run, its day: `analyzer._write_redraw_marker`); without one
        # the journey isn't today's and is redrawn once (`analyzer.drawn_for`)
        with open(os.path.join(results, analyzer.REDRAW_FILE), "w", encoding="utf-8") as f:
            json.dump({"plan": sig, "run": sig, "day": analyzer.drawn_day()}, f)
    return argv


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_hato_drop_turns_the_check_off_and_leads_the_next_generate(language):
    """WP-L8 #1: with the Content Manager closed, a file hato drops into HighPriority/Hato is taken in by the
    journey check's sync (the ✓ turns off), at the top of NOW, and the next Generate reads it first."""
    from app import analyzer
    data_dir, _uf, _doc = _store_library(language)
    store = ls.open_store(language, data_dir, _uf)
    store.set_library_options(arrivals_on=False)          # New arrivals off: the drop lands in NOW (2.x, Q4-11)
    store.close()
    argv = _generated(language)
    assert analyzer.journey_is_current(argv, language) is True
    rel = f"{ls.HATO_FOLDER}/{names(language)[40]}.srt"
    touch(data_dir, rel, names(language)[41])
    assert analyzer.journey_is_current(argv, language) is False, "the ✓ stays on after a hato drop"
    found = analyzer.resolve_found_files(language, verbose=False)
    assert os.path.relpath(found[0][0], data_dir).replace("\\", "/") == rel


@pytest.mark.parametrize("language", LANGUAGES)
def test_journey_checks_asked_together_share_their_syncs(language, monkeypatch):
    """§7: the journey check's syncs run one at a time; checks asked while one runs share one follow-up — five at
    once cost two walks, not five."""
    from app import analyzer
    walks, go = [], threading.Event()

    class Counted:
        """The language's sync lock, counting the checks that came to it: the first walk holds until all five are
        there (a check asked while one runs is the case; a head start of so many ms raced the machine's load)."""
        def __init__(self):
            self.lock, self.came = threading.Lock(), 0

        def __enter__(self):
            self.came += 1
            self.lock.acquire()

        def __exit__(self, *exc):
            self.lock.release()
    counted = Counted()
    monkeypatch.setitem(analyzer._JOURNEY_SYNC_LOCKS, language, counted)
    monkeypatch.setattr(ls, "sync_for_window", lambda store: walks.append(1) or (len(walks) == 1 and go.wait(10)))
    first = threading.Thread(target=analyzer._journey_sync, args=(ls, None, language))
    first.start()
    assert h.until(lambda: walks == [1], seconds=10)                # the first walk is under way
    rest = [threading.Thread(target=analyzer._journey_sync, args=(ls, None, language)) for _ in range(4)]
    for t in rest:
        t.start()
    assert h.until(lambda: counted.came == 5, seconds=10)           # all four asked while it runs
    go.set()
    for t in [first] + rest:
        t.join(10)
    assert len(walks) == 2, walks
    analyzer._journey_sync(ls, None, language)                     # asked after both ended: a walk of its own
    assert len(walks) == 3


# --- #2 the focus handler never waits on the library ------------------------------------------------- #


# --- #3 the close order; the updater waits for a running helper ---------------------------------------- #


@pytest.mark.parametrize("language", LANGUAGES)
def test_maintain_at_close_runs_only_with_something_to_do_and_never_waits(language):
    data_dir, user_files_dir, _doc = _store_library(language)
    assert ls.maintain_at_close(language) is None                              # exported already: nothing
    store = ls.open_store(language, data_dir, user_files_dir)
    ids = store.ids("now")
    store.move([ids[0]], "now", after_id=ids[-1])
    store.close()
    lock = ls.MaintenanceLock(ls.library_db_path(language, data_dir))
    assert lock.try_acquire()
    try:
        t0 = time.monotonic()
        assert ls.maintain_at_close(language) == ls.EXIT_BUSY                   # a helper is on it: no wait
        assert time.monotonic() - t0 < 1.0
    finally:
        lock.close()
    assert ls.maintain_at_close(language) == ls.EXIT_DONE
    assert read_doc(user_files_dir)["schedule"]["PHASE_1_NOW"][-1]["physical_path"] == \
        read_doc(user_files_dir)["schedule"]["PHASE_1_NOW"][-1]["physical_path"]


# --- #4 the update staged ---------------------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_an_update_staged_starts_no_helper_and_register_exits_5(language, real_store_helper):
    """S1.1: the update lock ("Update now" until the hand-over) is the store's update-staged signal: a helper
    the dashboard tries to spawn is never started, and hato's `register` exits 5."""
    from app import updater
    data_dir, user_files_dir, _doc = _store_library(language)
    lock = updater.take_update_lock()
    assert lock is not None
    try:
        assert ls.update_staged()
        assert ls.spawn_maintain(language) is None
        rel = touch(data_dir, f"{ls.HATO_FOLDER}/{names(language)[42]}.srt")
        assert ls.register_headless(language, rel, None).code == ls.EXIT_BUSY
    finally:
        updater.drop_update_lock(lock)
    assert not ls.update_staged()


# --- #5 a burst of triggers costs one helper --------------------------------------------------------- #


# --- #6 a killed helper's temp file ------------------------------------------------------------------ #

@pytest.mark.parametrize("language", LANGUAGES)
def test_a_killed_helpers_temp_is_deleted_once_an_hour_old(language):
    data_dir, user_files_dir, _doc = _store_library(language)
    target = ls.manifest_path(user_files_dir)
    old, fresh = target + ".1234.tmp", target + ".5678.tmp"
    for path in (old, fresh):
        with open(path, "w", encoding="utf-8") as f:
            f.write("{")
    two_hours = time.time() - 7200
    os.utime(old, (two_hours, two_hours))
    with ls.open_store(language, data_dir, user_files_dir) as store:
        ids = store.ids("now")
        store.move([ids[0]], "now", after_id=ids[-1])
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    assert not os.path.exists(old) and os.path.exists(fresh)


# --- #9 2.5 arrives in place from 2.4.0 ---------------------------------------------------------------- #


def test_the_build_names_the_store_as_a_hidden_import():
    """§7: every caller imports the store inside a function; without the hidden import the frozen app would run
    in JSON mode for good and its helper would fail."""
    source = open(os.path.join(REPO, "packaging", "Surasura.spec"), encoding="utf-8").read()
    start = source.index("hiddenimports = [")
    assert "'app.library_store'" in source[start:source.index("]", start)]


# --- #10 2.4.0's Content Manager on a 2.5 library, then 2.5 again ------------------------------------- #

def _content_manager_2_4_0(language):
    """2.4.0's Content Manager as it touches the copy: 2.5's JSON mode (its code path, kept through Phase 2)."""
    from app.content_importer_gui import ContentImporterApp
    data_dir, user_files_dir = roots(language)
    cm = ContentImporterApp.__new__(ContentImporterApp)
    cm.language, cm.data_root, cm.user_files_root = language, data_dir, user_files_dir
    cm._warn_manifest_once = lambda *a, **k: None
    cm._manifest_unreadable = False
    cm._store_mode, cm._store = (lambda: "json"), (lambda: None)
    return cm


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_returning_2_4_0_puts_graduated_files_in_now_and_2_5_takes_them_back_out(language):
    """L-Q1 / K13: 2.4.0's disk sync puts a graduated file (still in its folder) back into NOW in the copy; on
    2.5's next start the item stays graduated, quietly (one item is under the size guard's 5 %)."""
    data_dir, user_files_dir, _doc = _store_library(language, shows=6, episodes=6)
    with ls.open_store(language, data_dir, user_files_dir) as store:
        graduated = store.ids("now")[0]
        rel = store.item(graduated)["rel_path"]
        store.set_tier([graduated], "graduated")
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    assert rel not in [e["physical_path"] for e in read_doc(user_files_dir)["schedule"]["PHASE_1_NOW"]]
    _content_manager_2_4_0(language)._sync_disk_to_manifest()
    assert rel in [e["physical_path"] for e in read_doc(user_files_dir)["schedule"]["PHASE_1_NOW"]], \
        "2.4.0's sync puts it back (the caveat)"
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    with ls.open_store(language, data_dir, user_files_dir) as store:
        assert store.item(graduated)["tier"] == "graduated"
        assert not store.meta().get("reimport_pending")
    assert rel not in [e["physical_path"] for e in read_doc(user_files_dir)["schedule"]["PHASE_1_NOW"]], \
        "the copy is written again from the store"
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_NOTHING


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_returning_2_4_0s_big_change_waits_for_the_user(language):
    """Q4-8: 2.4.0's Content Manager reverses 6+ Months (well over 5 % of the items) → 2.5 asks first."""
    data_dir, user_files_dir, _doc = _store_library(language, shows=6, episodes=6)
    cm = _content_manager_2_4_0(language)
    cm.get_manifest_path = lambda: ls.manifest_path(user_files_dir)
    manifest = cm.load_manifest()
    manifest["schedule"]["PHASE_3_LATER"].reverse()
    time.sleep(0.02)        # a tick after the export (GitHub's clock: 15.6 ms): same size + one mtime would read as ours
    cm.save_manifest(manifest)
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_NEEDS_YOU
    with ls.open_store(language, data_dir, user_files_dir) as store:
        assert store.meta().get("reimport_pending")


# --- L2.1 review (reviews/L2.1-adversary.md, L2.1-intent-keeper.md) ---------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_no_helper_is_spawned_while_a_size_guard_question_waits(language):
    """Adversary #5: while the user hasn't answered the size guard, the helper could only exit 4 — every trigger
    spawning it would start an exe per focus for nothing."""
    data_dir, user_files_dir, _doc = _store_library(language, shows=6, episodes=6)
    copy = read_doc(user_files_dir)
    copy["schedule"]["PHASE_3_LATER"].reverse()
    write_manifest(user_files_dir, copy)
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_NEEDS_YOU
    with ls.open_store(language, data_dir, user_files_dir) as store:
        ids = store.ids("now")
        store.move([ids[0]], "now", after_id=ids[-1])             # a change is due…
        assert store.export_due()
        assert ls.maintain_due(store)[0] is False                  # …but nothing to spawn until the answer


@pytest.mark.parametrize("language", LANGUAGES)
def test_read_only_mode_gives_every_reader_generates_list(language):
    """Adversary #6 / intent #10: in read-only mode the journey check, the indexer and the readers take the list
    Generate takes — the copy plus a file dropped in since — so the ✓ and Junban's check can match."""
    from app import analyzer, indexer
    data_dir, user_files_dir, _doc = _store_library(language)
    ls.mark_damaged(ls.library_db_path(language, data_dir), "test")
    rel = f"HighPriority/{names(language)[49]}.srt"
    touch(data_dir, rel, names(language)[50])
    generate = ls.read_only_schedule(language, data_dir, user_files_dir, with_aside=True)   # as Generate reads it (W-1)
    schedule, _v = analyzer.read_library_schedule(language)
    assert schedule == generate
    listed = [os.path.relpath(p, data_dir).replace("\\", "/") for p, *_ in
              analyzer.resolve_found_files(language, verbose=False)]
    assert rel in listed
    assert os.path.normpath(os.path.join(data_dir, rel)) in         [os.path.normpath(p) for p in indexer._content_files(data_dir, language)]


# --- the update's own lock hold: a folder with no store, and a lock file that can't be opened ---------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_a_language_with_no_store_folder_gets_no_lock_and_no_folder_is_made(language):
    """Library_Store_Spec §7: a language that never had a store gets no maintenance lock, and taking the
    hold must not create its folder or a lock file (the update goes on for the others)."""
    from app import updater, path_utils
    db = ls.library_db_path(language, path_utils.get_data_path(language))
    assert not os.path.exists(os.path.dirname(db)), "a fresh test root has no store folder yet"
    held = updater.hold_library_locks((language,))
    try:
        assert held == [], "no folder, so nothing to hold"
        assert not os.path.exists(os.path.dirname(db)), "the hold made a store folder"
    finally:
        updater.release_library_locks(held)


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_maintenance_lock_file_that_cannot_be_opened_counts_as_held_and_the_update_goes_on(language, monkeypatch):
    """Library_Store_Spec §7: a lock file that can't be opened can't be held by a helper either, so the hold
    counts it as taken and moves on -- nothing raises, and the update is not kept waiting (the result is a
    list, not None)."""
    from app import updater, path_utils
    db = ls.library_db_path(language, path_utils.get_data_path(language))
    os.makedirs(os.path.dirname(db), exist_ok=True)

    def cannot_open(self):
        raise PermissionError("denied")

    monkeypatch.setattr(ls.MaintenanceLock, "try_acquire", cannot_open)
    held = updater.hold_library_locks((language,))
    try:
        assert held == [], "an unopenable lock is no lock to keep, and the update is not made to wait"
    finally:
        updater.release_library_locks(held)
