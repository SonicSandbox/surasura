"""YARDSTICK (option D, the lead's ruling 2026-12-18 19:2x): the grammar table off the Generate. A Generate writes only
each counted file's clear lines, one bit a sentence (`jlpt.ClearLines` → `results/grammar_clear_ja.bin`); the table is
folded from them by the window's background step (`jlpt.refresh`: the one-time grammar fill a batch a transaction,
then `fold`) or at once by the Grammar view (`jlpt.grammar_now`), and kept until the next Generate's lines.

What a wrong answer would cost a learner: a Generate slowed for a table it doesn't need (the fill on the way to a fresh
list: +4 min on a 20k library after an update), a grammar point ranked by another file's or another line's clearness
(a batch edge or a byte edge moving a bit), a stop mid-fill losing every file found (the 4 minutes again at each start),
a Grammar view showing an older Generate's table as current, or the step running beside the learner's Generate.
On real Japanese: an episode from `tests/Test Resources/ja` (test_jlpt's library).
"""
import json
import os
import random

import numpy as np
import pytest

from app import jlpt
from app.services import chores as C
from app.services import jobs as J
from app.services.jobs import JobRegistry
from tests import services_helpers as h
from tests.test_jlpt import _library as _episode
from tests.test_services_chores import _Popen, _Settings, _Timers, _Clock


def DATA(tmp_path):
    return str(tmp_path / "data" / "ja")


def _rel(tmp_path, path):
    """`path` as the run's rows name it: from the data folder, with "/" (`analyzer._row_path`)."""
    return os.path.relpath(path, DATA(tmp_path)).replace("\\", "/")


def _walks(n, seed=7, files=7):
    """Seven walks of one episode of `n` sentences, each its own counted and unclear lines (sorted, real numbers)."""
    rng = random.Random(seed)
    out = []
    for place in range(1, files + 1):
        counted = sorted(rng.sample(range(n), rng.randint(0, n)))
        unclear = sorted(rng.sample(counted, rng.randint(0, len(counted))))
        out.append((place, counted, unclear))
    return out


def test_clear_lines_keep_one_bit_a_sentence_whatever_the_batch(tmp_path, monkeypatch):
    # Why: the Generate packs a batch of files at once (one bool array, one packbits); a file's bits must be what its
    # own clear_bits gives — counted minus unclear, a file's bits ending on a byte — at any batch size, a file with no
    # sentences and a counted number past the file's count included (never clear, never another file's bit).
    walks = [(p, c, u, 23) for p, c, u in _walks(23)] + [(8, [], [], 0), (9, [0, 1, 40], [1], 3), (10, [7], [], 8),
                                               (11, [0, 8], [], 8), (12, [], [], 8)]   # a line AT the count: never the next file's
    want = b"".join(jlpt.clear_bits(n, c, u) for _p, c, u, n in walks)
    assert jlpt.clear_bits(3, [0, 1, 40], [1]) == np.packbits([1, 0, 0, 0, 0, 0, 0, 0]).tobytes()
    files = []
    for batch in (1, 3, 256):
        monkeypatch.setattr(jlpt, "_BATCH", batch)
        lines = jlpt.ClearLines()
        for place, counted, unclear, n in walks:
            lines.file(f"/lib/HighPriority/第{place}話.srt", f"HighPriority/第{place}話.srt", place, n, counted, unclear)
        lines.met = ["/lib/Finished/最終話.srt"]
        path = str(tmp_path / f"clear{batch}.bin")
        lines.write(path)
        with open(path, "rb") as f:
            files.append(f.read())
        os.replace(path, tmp_path / jlpt.CLEAR_FILE)
        head, bits, _digest = jlpt.read_clear(str(tmp_path))
        assert bits == want
        assert head["files"][0] == ["HighPriority/第1話.srt", 1, 23], "a row path only: the bytes name no folder"
        assert head["lines"] == sum(n for *_x, n in walks) and head["met"] == ["/lib/Finished/最終話.srt"]
    assert files[0] == files[1] == files[2], "the same input writes the same bytes (the plan-file hash list)"


@pytest.mark.parametrize("damage", ["magic", "short", "head", "missing"])
def test_clear_lines_that_dont_read_are_none(tmp_path, damage):
    # Why: a Generate killed mid-write, or a file from another build: the view falls back to the table there (or none),
    # never folds a table from the wrong bits
    lines = jlpt.ClearLines()
    lines.file("/lib/a.srt", "a.srt", 1, 20, list(range(20)), [3])
    lines.write(str(tmp_path / jlpt.CLEAR_FILE))
    path = tmp_path / jlpt.CLEAR_FILE
    data = path.read_bytes()
    if damage == "magic":
        path.write_bytes(b"SURASURA-CLEAR 9\n" + data[len(b"SURASURA-CLEAR 1\n"):])
    elif damage == "short":
        path.write_bytes(data[:-1])
    elif damage == "head":
        path.write_bytes(data.replace(b'"files"', b'"filez"'))
    else:
        path.unlink()
    assert jlpt.read_clear(str(tmp_path)) is None
    assert jlpt.grammar_now({}, str(tmp_path)) is None


def test_the_fold_from_a_generates_clear_lines_is_the_table_counted_from_the_walk(tmp_path):
    # The oracle: the tally fed each walk's numbers directly (what the Generate summed before option D). Folded from
    # the written clear lines, the same table — points, lines, clear lines, files, first places, examples — plus its
    # stamp: the clear lines' digest and the length window.
    store, _user_files = _episode(tmp_path, [])
    try:
        store.update_grammar()
        path = store.conn.execute("SELECT path FROM files").fetchone()[0]
        n = len(store.file_tokens(path))
        walks = _walks(n)
        direct = jlpt.GrammarTally(store)
        lines = jlpt.ClearLines()
        for place, counted, unclear in walks:
            direct.file(path, place, n, counted, unclear)
            lines.file(path, _rel(tmp_path, path), place, n, counted, unclear)
        lines.met = [_rel(tmp_path, path)]
        direct.met([path])
        results = tmp_path / "results"
        results.mkdir()
        lines.write(str(results / jlpt.CLEAR_FILE))
        want = direct.table({}, lambda p: _rel(tmp_path, p))
        got = jlpt.fold(str(results), store, {}, data_dir=str(tmp_path / "data" / "ja"))
        assert {k: v for k, v in got.items() if k not in ("clear", "range")} == want
        assert want["points"] and any(p["clear"] for p in want["points"]) and want["met"]
        assert got["clear"] == jlpt.read_clear(str(results))[2]
        assert json.loads((results / jlpt.GRAMMAR_FILE).read_text(encoding="utf-8")) == got
    finally:
        store.close()


def test_a_fill_stopped_midway_keeps_its_batches_and_the_next_step_goes_on(tmp_path, monkeypatch):
    # Why: the one-time fill is ~4 min on a 20k library, in the background — a Generate asked, a quit or a crash
    # stops it; what it found must stay found (a transaction a batch), and the next step reads only the rest.
    import shutil
    from app import token_index as ti
    from tests.test_jlpt import EPISODE, ROOT
    data = tmp_path / "data" / "ja" / "HighPriority"
    data.mkdir(parents=True)
    episodes = []
    for n in (1, 2, 3):
        episodes.append(str(data / f"第{n}話.srt"))
        shutil.copy(os.path.join(ROOT, "tests", "Test Resources", "ja", EPISODE), episodes[-1])
    ti.reconcile_language("ja", episodes, path=str(tmp_path / "store.db")).close()
    store = ti.open_store("ja", str(tmp_path / "store.db"))
    try:
        real = ti._grammar_blob
        calls = []

        def second_stops(hits):             # the step stopped as it kept its second batch (a store error, a kill)
            calls.append(1)
            if len(calls) == 2:
                raise MemoryError("stopped")
            return real(hits)
        monkeypatch.setattr(ti, "_grammar_blob", second_stops)
        assert store.update_grammar(batch=1) == 1                  # never fatal, and the first batch is kept
        assert len(store.grammar_arrays(episodes)) == 1
        monkeypatch.setattr(ti, "_grammar_blob", real)
        assert store.update_grammar(batch=1) == 2                  # the next step: only the rest
        assert len(store.grammar_arrays(episodes)) == 3
        assert store.update_grammar(batch=1) == 0 and not store.grammar_missing()
        with store.conn:                    # a file that changed (its stamp) is found again, alone
            store.conn.execute("UPDATE files SET mtime = mtime + 1 WHERE rowid = (SELECT min(rowid) FROM files)")
        assert store.update_grammar(batch=1) == 1
    finally:
        store.close()


def test_a_file_whose_tokens_cant_be_read_is_left_and_never_its_neighbours(tmp_path, monkeypatch):
    # Why: one damaged file's tokens must never keep every later file of the library unread (each start would run
    # the step again and the view would stay "getting ready")
    import shutil
    from app import token_index as ti
    from tests.test_jlpt import EPISODE, ROOT
    data = tmp_path / "data" / "ja" / "HighPriority"
    data.mkdir(parents=True)
    episodes = []
    for n in (1, 2, 3):
        episodes.append(str(data / f"第{n}話.srt"))
        shutil.copy(os.path.join(ROOT, "tests", "Test Resources", "ja", EPISODE), episodes[-1])
    ti.reconcile_language("ja", episodes, path=str(tmp_path / "store.db")).close()
    store = ti.open_store("ja", str(tmp_path / "store.db"))
    try:
        real = jlpt.file_points
        calls = []

        def second_damaged(sentences):
            calls.append(1)
            if len(calls) == 2:
                raise ValueError("damaged tokens")
            return real(sentences)
        monkeypatch.setattr(jlpt, "file_points", second_damaged)
        assert store.update_grammar(batch=64) == 3
        kept = store.grammar_arrays(episodes)
        assert sorted(len(kept[e][0]) > 0 for e in episodes) == [False, True, True], "its neighbours found, it: none"
        # review s6: the same bytes never read better — asked again, every start ran the step and its whole fold
        # (≈ 3 s on lib20k) with nothing changed; it is found again once it changes
        assert not store.grammar_missing() and store.update_grammar(batch=64) == 0
    finally:
        store.close()


def test_the_grammar_view_folds_a_stale_table_once_and_reads_a_current_one(tmp_path, monkeypatch):
    # Why: the view may open before the background step ran (option D: "or at once when the Grammar view opens
    # first"): it folds then, from the store read only; a second open reads the table it wrote; a new Generate's lines
    # or another length window make it stale again.
    from app import token_index as ti
    store, _user_files = _episode(tmp_path, [])
    db = store.path
    try:
        store.update_grammar()
        path = store.conn.execute("SELECT path FROM files").fetchone()[0]
        n = len(store.file_tokens(path))
    finally:
        store.close()
    results = tmp_path / "results"
    results.mkdir()

    def generate(unclear):
        lines = jlpt.ClearLines()
        lines.file(path, _rel(tmp_path, path), 1, n, range(n), unclear)
        lines.write(str(results / jlpt.CLEAR_FILE))
    folds = []
    real = jlpt.fold
    monkeypatch.setattr(jlpt, "fold", lambda *a, **k: folds.append(1) or real(*a, **k))
    generate([])
    first = jlpt.grammar_now({}, str(results), path=db, data_dir=DATA(tmp_path))
    assert folds == [1] and first["unread"] == 0 and first["points"]
    assert jlpt.grammar_now({}, str(results), path=db, data_dir=DATA(tmp_path)) == first and folds == [1]   # current: read
    generate(list(range(n)))                                                           # a new Generate: every line
    again = jlpt.grammar_now({}, str(results), path=db, data_dir=DATA(tmp_path))    # unclear now
    assert folds == [1, 1] and all(p["clear"] == 0 for p in again["points"])
    longer = {"logic": {"context": {"min_chars": 2, "preferred_max_chars": 90}}}
    jlpt.grammar_now(longer, str(results), path=db, data_dir=DATA(tmp_path))
    assert folds == [1, 1, 1], "another length window: another example pick"
    assert ti.open_reader("ja", db) is not None


def test_the_views_fold_never_writes_over_a_current_table_the_step_wrote_meanwhile(tmp_path, monkeypatch):
    # Why: the view's fold and the step's may cross; the step's (every file found) must stay on disk, never a view's
    # fold that read the store before the fill's last batches (it said "getting ready" until the next start)
    store, _user_files = _episode(tmp_path, [])
    db = store.path
    try:
        store.update_grammar()
        path = store.conn.execute("SELECT path FROM files").fetchone()[0]
        n = len(store.file_tokens(path))
    finally:
        store.close()
    results = tmp_path / "results"
    results.mkdir()
    lines = jlpt.ClearLines()
    lines.file(path, _rel(tmp_path, path), 1, n, range(n), [])
    lines.write(str(results / jlpt.CLEAR_FILE))
    real = jlpt.GrammarTally.table
    stepped = {}

    def table_then_the_step_writes(self, settings, rel):
        got = real(self, settings, rel)
        if not stepped:                 # the step's own fold lands while the view's is between its read and write
            from app import sentence_corpus
            stepped["table"] = {**got, "unread": 0, "mine": "the step's", "clear": jlpt.read_clear(str(results))[2],
                                "range": list(sentence_corpus.length_range({}))}
            (results / jlpt.GRAMMAR_FILE).write_text(json.dumps(stepped["table"]), encoding="utf-8")
        return got
    monkeypatch.setattr(jlpt.GrammarTally, "table", table_then_the_step_writes)
    shown = jlpt.grammar_now({}, str(results), path=db, data_dir=DATA(tmp_path))
    assert shown["points"] and "mine" not in shown                  # the view shows its own fold ...
    assert jlpt.read_grammar(str(results))["mine"] == "the step's"  # ... and the step's table stays


def test_the_views_fold_never_writes_over_a_newer_generates_table(tmp_path, monkeypatch):
    # Why (review s6): a Generate that ends while the view folds writes newer clear lines and its step a table for
    # them; the view's fold of the older lines must leave both (it wrote the older table back over the newer one)
    store, _user_files = _episode(tmp_path, [])
    db = store.path
    try:
        store.update_grammar()
        path = store.conn.execute("SELECT path FROM files").fetchone()[0]
        n = len(store.file_tokens(path))
    finally:
        store.close()
    results = tmp_path / "results"
    results.mkdir()
    lines = jlpt.ClearLines()
    lines.file(path, _rel(tmp_path, path), 1, n, range(n), [])
    lines.write(str(results / jlpt.CLEAR_FILE))
    real = jlpt.GrammarTally.table
    newer = {}

    def table_then_a_generate_lands(self, settings, rel):
        got = real(self, settings, rel)
        if not newer:                   # the newer Generate (one line unclear now) and its step's table, mid-fold
            from app import sentence_corpus
            again = jlpt.ClearLines()
            again.file(path, _rel(tmp_path, path), 1, n, range(n), [0])
            again.write(str(results / jlpt.CLEAR_FILE))
            newer["table"] = {**got, "unread": 0, "mine": "the newer step's",
                              "clear": jlpt.read_clear(str(results))[2], "range": list(sentence_corpus.length_range({}))}
            (results / jlpt.GRAMMAR_FILE).write_text(json.dumps(newer["table"]), encoding="utf-8")
        return got
    monkeypatch.setattr(jlpt.GrammarTally, "table", table_then_a_generate_lands)
    shown = jlpt.grammar_now({}, str(results), path=db, data_dir=DATA(tmp_path))
    assert shown["points"] and "mine" not in shown
    assert jlpt.read_grammar(str(results))["mine"] == "the newer step's"


def test_a_step_with_nothing_new_found_folds_nothing(tmp_path, monkeypatch):
    # Why: the step runs after every Japanese Generate; with every file found and the table current for these clear
    # lines, a second fold (≈ 3 s on lib20k) would change nothing
    store, _user_files = _episode(tmp_path, [])
    try:
        path = store.conn.execute("SELECT path FROM files").fetchone()[0]
        n = len(store.file_tokens(path))
        results = tmp_path / "results"
        results.mkdir()
        lines = jlpt.ClearLines()
        lines.file(path, _rel(tmp_path, path), 1, n, range(n), [])
        lines.write(str(results / jlpt.CLEAR_FILE))
        _filled, table = jlpt.refresh("ja", {}, str(results), store=store, data_dir=DATA(tmp_path))
        assert table["points"] and not table["unread"]
        monkeypatch.setattr(jlpt, "fold", lambda *a, **k: pytest.fail("folded again with nothing new"))
        assert jlpt.refresh("ja", {}, str(results), store=store, data_dir=DATA(tmp_path)) == (0, table)
    finally:
        store.close()


def test_the_view_shows_the_table_there_when_the_store_cant_be_read(tmp_path):
    # Why: a fold that can't read the store (none yet, locked) must leave the table as it was, never raise into the view
    lines = jlpt.ClearLines()
    lines.file("/lib/a.srt", "a.srt", 1, 5, range(5), [])
    results = tmp_path / "results"
    results.mkdir()
    lines.write(str(results / jlpt.CLEAR_FILE))
    assert jlpt.grammar_now({}, str(results), path=str(tmp_path / "none.db")) is None


# --- the window's step (chores) --------------------------------------------------------------------------------- #
@pytest.fixture
def stepping(monkeypatch):
    monkeypatch.delenv("SURASURA_NO_AUTOINDEX", raising=False)


def _chores(lang="ja"):
    registry, popen = JobRegistry(), _Popen()
    chores = C.Chores(registry, _Settings(target_language=lang), lang, update_staged=lambda: False, clock=_Clock(),
                      timer=_Timers(), popen=popen, needed=lambda language, script: False,
                      log_folder=os.path.join(h.root(), "logs"))
    return chores, registry, popen


class _Run:
    def __init__(self, language):
        self.language = language


def test_a_japanese_list_starts_the_grammar_step_below_the_window(stepping):
    # A Japanese Generate that wrote its list → one `grammar` job, the indexer's program with --grammar (the frozen
    # app's `index` verb too), started below normal priority; a stale, failed or Chinese run starts none.
    chores, registry, popen = _chores()
    for run, outcome in ((_Run("zh"), "current"), (_Run("ja"), "stale"), (_Run("ja"), "failed")):
        chores.after_generate(run, outcome)
    assert not registry.snapshot() and popen == []
    chores.after_generate(_Run("ja"), "current")
    assert h.until(lambda: len(popen) == 1, seconds=5)
    assert popen[0].args[-1] == "--grammar" and popen[0].args[:-1] == C.indexer_command("ja")
    # (the job names its pid just after the child starts — `_bind` first: waited for, never read at once)
    assert h.until(lambda: registry.live("grammar") and registry.live("grammar")[0].pid == popen[0].pid, seconds=5)
    assert registry.live("grammar")[0].automatic
    popen[0].end(0)
    assert h.until(lambda: not registry.live("grammar"), seconds=5)
    chores.close()


def test_a_generate_asked_stops_the_grammar_step_and_its_end_starts_it_again(stepping):
    # Why: "never during the next Generate" — a Generate asked (the learner's or the keeper's) stops the step at once
    # (it goes on from its last batch); the step never holds the Generate back for its minutes.
    chores, registry, popen = _chores()
    chores.grammar()
    assert h.until(lambda: len(popen) == 1 and chores._grammar_proc is not None, seconds=5)
    generate = registry.submit("generate", "Generating", start=lambda job: None)
    assert h.until(lambda: popen[0].terminated, seconds=5)
    assert h.until(lambda: registry.live("generate")[0].state == J.RUNNING, seconds=5)
    assert not registry.live("grammar")
    ended = [v for v in registry.snapshot() if v.kind == "grammar"][-1]
    assert ended.cancelled and ended.state == J.DONE                # a stop, not a failure the bar shows
    chores.grammar()                                                # asked beside the Generate: none queued
    assert not registry.live("grammar") and len(popen) == 1         # behind it (the Generate's end asks)
    generate.finish(ok=True)
    chores.after_generate(_Run("ja"), "current")                    # (the controller's `on_end`)
    assert h.until(lambda: len(popen) == 2, seconds=5)
    popen[1].end(0)
    chores.close()


@pytest.mark.parametrize("outcome", ["current", "stale"])
def test_a_generate_that_ends_before_the_stopped_step_does_still_gets_its_step(stepping, outcome):
    # Why: the stopped child may still be ending when the Generate's end asks (a short Generate, a slow terminate);
    # that ask must run the step once more, never be dropped — and a Generate that wrote no list (stopped, failed)
    # after cutting a step short asks it again too (the fill goes on from its last batch).
    chores, registry, popen = _chores()
    chores.grammar()
    assert h.until(lambda: chores._grammar_proc is not None, seconds=5)
    popen[0].terminate = lambda: setattr(popen[0], "terminated", True)     # a child slow to end
    generate = registry.submit("generate", "Generating", start=lambda job: None)
    assert h.until(lambda: popen[0].terminated, seconds=5)
    assert registry.live("grammar")[0].state == J.CANCELLING
    generate.finish(ok=True)
    chores.after_generate(_Run("ja"), outcome)
    popen[0].end(-15)
    assert h.until(lambda: len(popen) == 2, seconds=5), "the Generate's ask, after the stopped one ended"
    popen[1].end(0)
    assert h.until(lambda: not registry.live("grammar"), seconds=5)
    chores.after_generate(_Run("ja"), "stale")
    assert chores.worker.idle(2) and len(popen) == 2, "a Generate that cut nothing short and wrote no list: none"
    chores.close()


def test_a_step_asked_while_one_runs_runs_once_more_and_a_quit_stops_it(stepping):
    chores, registry, popen = _chores()
    chores.grammar()
    assert h.until(lambda: chores._grammar_proc is not None, seconds=5)
    assert chores.grammar() == "busy" and chores.grammar() == "busy"
    popen[0].end(0)
    assert h.until(lambda: len(popen) == 2, seconds=5)              # once more, however many asked
    assert h.until(lambda: chores._grammar_proc is not None, seconds=5)
    left = registry.quit(timeout=5)
    assert popen[1].terminated and not left and len(popen) == 2
    chores.close()


def test_no_step_under_the_test_switch_or_for_chinese(monkeypatch):
    monkeypatch.setenv("SURASURA_NO_AUTOINDEX", "1")
    chores, registry, popen = _chores()
    assert chores.grammar() == "off"
    monkeypatch.delenv("SURASURA_NO_AUTOINDEX")
    assert chores.grammar("zh") == "off"
    assert not registry.snapshot() and popen == []
    chores.close()


def test_the_start_looks_for_a_step_a_quit_cut_short(stepping, tmp_path, monkeypatch):
    # Why: a step stopped by a quit (or a Generate) leaves a table older than the last list's lines, or files whose
    # grammar isn't found yet: the next start's look (GRAMMAR_AT on) asks the step; a current table asks nothing.
    from app import path_utils
    results = tmp_path / "results"
    results.mkdir()
    monkeypatch.setattr(path_utils, "get_user_file", lambda name: str(tmp_path / name))
    chores, registry, popen = _chores()
    chores._grammar_check()
    assert not registry.snapshot(), "no Japanese list yet: nothing"
    lines = jlpt.ClearLines()
    lines.file("/lib/a.srt", "a.srt", 1, 5, range(5), [])
    lines.write(str(results / jlpt.CLEAR_FILE))
    chores._grammar_check()
    assert h.until(lambda: len(popen) == 1, seconds=5)
    popen[0].end(0)
    assert h.until(lambda: not registry.live("grammar"), seconds=5)
    chores.close()
