"""YARDSTICK: the grammar table (`results/grammar_ja.json`, `app/jlpt.py` `GrammarTally`), folded off the Generate
from the clear lines it writes (`results/grammar_clear_ja.bin`, `ClearLines`; option D) — each JLPT grammar
point the counted files hold, its lines, its **clear** lines (the walk's *Known sentences*: the lines where the point
is the one new thing), its files, its first file in the study order, an example line; the set-aside files' points
as met. On real Japanese: the bundled samples split into two shows (test_generate_watched's library) and an episode
from `tests/Test Resources/ja`.

What a wrong answer would cost a learner: a grammar point ranked by lines it doesn't unlock (another sentence's
number read as this one's: the walk and the store numbering a file's sentences differently), an example line that
isn't the point's or isn't in the library, a point counted twice for one file, or a Chinese library shown a grammar
table.
"""
import json
import os

import numpy as np

from app import analyzer, jlpt
from app import token_index as ti
from tests.test_generate_watched import _generate, _library as _shows
from tests.test_jlpt import _library as _episode


def _table(root):
    with open(os.path.join(root, "results", jlpt.GRAMMAR_FILE), encoding="utf-8") as f:
        return json.load(f)


def test_a_generate_writes_each_points_lines_files_and_first_file_as_the_store_kept_them():
    # The oracle is the token store's own kept grammar, file by file in the study order (the progressive list's
    # order of first meeting): every line of a point summed once, its files counted once, its first file the
    # earliest; the clear lines never more than its lines; an example a sure line of the point, its text the store's.
    # Option D: the Generate itself finds no grammar and writes no table — only its clear lines; the background step
    # (`jlpt.refresh`) fills the store's grammar once and folds the table from them.
    root = os.environ["SURASURA_TEST_ROOT"]
    _store, paths, _ids = _shows("ja")
    _list, said = _generate(root, "ja", said=True)
    results = os.path.join(root, "results")
    assert os.path.exists(os.path.join(results, jlpt.CLEAR_FILE)), said[-3000:]
    assert not os.path.exists(os.path.join(results, jlpt.GRAMMAR_FILE)), "the table is folded off the Generate"
    db = os.path.join(root, "index", "token_store_ja.db")     # the child's (conftest points this process elsewhere)
    tokens = ti.open_store("ja", db)
    try:
        order = _study_order(root, paths)
        assert tokens.grammar_hits(order) == {}, "a Generate finds no grammar (never on the way to a fresh list)"
        data = os.path.join(root, "data", "ja")
        filled, got = jlpt.refresh("ja", {}, results, store=tokens, data_dir=data)
        assert filled == len(order) and got == _table(root)
        assert got["version"] == jlpt.GRAMMAR_VERSION and got["unread"] == 0
        assert jlpt.refresh("ja", {}, results, store=tokens, data_dir=data) == (0, got), "current: nothing again"
        hits = tokens.grammar_hits(order)
        assert set(hits) == set(order), "the step found every file's grammar"
        every = jlpt.points()
        want = {}
        for place, path in enumerate(order, 1):
            for index, (lines, _sure) in hits[path].items():
                row = want.setdefault(every[index].id, [0, 0, place])
                row[0] += len(lines)
                row[1] += 1
        assert {p["id"]: [p["lines"], p["files"], p["first"]] for p in got["points"]} == want
        assert want, "the samples hold grammar"
        assert all(0 <= p["clear"] <= p["lines"] for p in got["points"])
        assert got["lines"] == sum(len(tokens.file_tokens(p)) for p in order)
        by_rel = {os.path.relpath(p, os.path.join(root, "data", "ja")).replace("\\", "/"): p for p in order}
        shown = [p for p in got["points"] if p["example"]]
        assert shown
        for point in shown:
            rel, line, text = point["example"]
            index = next(p.index for p in every if p.id == point["id"])
            assert line in hits[by_rel[rel]][index][1], "a sure line of the point, in that file"
            assert tokens.file_tokens(by_rel[rel])[line][0] == text
        # 2A (the Stats grammar card): each point keeps up to EXAMPLES lines, its example first, every one a sure line
        # of the point in its file — a point met in several files keeps more than one
        for point in got["points"]:
            assert point["examples"][:1] == ([point["example"]] if point["example"] else [])
            assert len(point["examples"]) <= jlpt.EXAMPLES
            index = next(p.index for p in every if p.id == point["id"])
            for rel, line, text in point["examples"]:
                assert line in hits[by_rel[rel]][index][1] and tokens.file_tokens(by_rel[rel])[line][0] == text
        assert any(len(p["examples"]) > 1 for p in got["points"]), "a point in several files keeps several lines"
        assert got["met"] == []                                 # nothing set aside
    finally:
        tokens.close()


def _study_order(root, paths):
    """The counted files in the order the run walked them: file_statistics.json's rows (`Path`, from the data
    folder)."""
    with open(os.path.join(root, "results", "file_statistics.json"), encoding="utf-8") as f:
        rows = json.load(f)
    data_dir = os.path.join(root, "data", "ja")
    return [os.path.join(data_dir, *row["Path"].split("/")) for row in rows]


def test_the_walk_numbers_a_files_sentences_as_the_store_kept_its_grammar(tmp_path):
    # The grammar's line numbers are `file_tokens`' (the indexer's); the clear lines are the walk's (`WalkFile`): the
    # two must name the same sentence by the same number, or a point is ranked by another line's clearness.
    store, _user_files = _episode(tmp_path, [])
    try:
        path = store.conn.execute("SELECT path FROM files").fetchone()[0]
        walk = ti.Walk(store, lambda token: (ti.W_UNKNOWN, (token[0], token[1])))
        walked = walk.file(path)
        kept = store.file_tokens(path)
        assert len(walked) == len(kept) > 5
        assert [walked[n][0] for n in range(len(walked))] == [text for text, _t in kept]
        assert [[t[0] for t in walked[n][1]] for n in range(len(walked))] == [[t[0] for t in toks] for _x, toks in kept]
        # and `counted_lines` is `lines()` named: every sentence with a counted token, nothing else
        counted = walked.counted_lines()
        assert len(counted) == walked.lines()
        assert list(counted) == [n for n in range(len(walked)) if walked[n][1]]
    finally:
        store.close()


class _Kept:
    """A store's two reads the tally makes, from a real store's grammar (`grammar_arrays`, `some_texts`), counting the
    queries."""

    def __init__(self, store):
        self.store, self.asked = store, 0

    def grammar_arrays(self, paths):
        self.asked += 1
        return self.store.grammar_arrays(paths)

    def some_texts(self, asked):
        return self.store.some_texts(asked)


def test_the_tally_counts_a_points_clear_lines_as_its_lines_the_walk_left_clear(tmp_path):
    # clear = the point's lines ∩ (counted lines − unclear lines): the same episode three ways — every line clear,
    # none, and one line left unclear — and a point counts that file once per pass.
    store, _user_files = _episode(tmp_path, [])
    try:
        store.update_grammar()
        path = store.conn.execute("SELECT path FROM files").fetchone()[0]
        hits = store.grammar_hits([path])[path]
        n = len(store.file_tokens(path))
        everything = np.arange(n)
        pick = max(hits, key=lambda i: len(hits[i][0]))     # the point with the most lines
        lines = hits[pick][0]

        def tally(unclear, counted=everything):
            kept = _Kept(store)
            t = jlpt.GrammarTally(kept)
            t.file(path, 1, n, counted, unclear)
            got = t.table({}, lambda p: "ep.srt")
            return {p["id"]: p for p in got["points"]}, got, kept.asked

        point_id = jlpt.points()[pick].id
        rows, got, asked = tally([])
        assert rows[point_id]["clear"] == rows[point_id]["lines"] == len(lines) and asked == 1
        assert got["lines"] == n and got["files"] == 1
        rows, _got, _a = tally(list(range(n)))
        assert all(p["clear"] == 0 for p in rows.values())
        rows, _got, _a = tally([lines[0]])
        assert rows[point_id]["clear"] == len(lines) - 1
        rows, _got, _a = tally([], counted=np.array([lines[0]]))    # a line with no counted word is never clear
        assert rows[point_id]["clear"] == 1
    finally:
        store.close()


def test_an_empty_library_a_file_not_read_and_a_set_aside_file(tmp_path):
    store, _user_files = _episode(tmp_path, [])
    try:
        path = store.conn.execute("SELECT path FROM files").fetchone()[0]
        empty = jlpt.GrammarTally(store).table({}, str)
        assert empty["points"] == [] and empty["lines"] == empty["files"] == empty["unread"] == 0 and not empty["met"]
        t = jlpt.GrammarTally(store)
        t.file(path, 1, 3, np.arange(3), [])                # its grammar not found yet: counted next time
        assert t.table({}, str)["unread"] == 1
        store.update_grammar()
        t = jlpt.GrammarTally(store)
        t.met([path])                                       # watched / Finished: met, never counted
        got = t.table({}, str)
        assert got["points"] == [] and got["met"]
        order = [p.id for p in jlpt.points()]
        assert got["met"] == sorted(got["met"], key=order.index)
    finally:
        store.close()


def test_a_chinese_generate_writes_no_grammar_table():
    root = os.environ["SURASURA_TEST_ROOT"]
    _shows("zh")
    _generate(root, "zh")
    assert not os.path.exists(os.path.join(root, "results", jlpt.GRAMMAR_FILE))
    assert not os.path.exists(os.path.join(root, "results", jlpt.CLEAR_FILE))
    assert jlpt.read_grammar(os.path.join(root, "results")) is None
    assert jlpt.refresh("zh", {}, os.path.join(root, "results")) == (0, None)


def test_a_store_that_cant_read_its_kept_grammar_counts_the_files_unread_and_never_stops_a_generate():
    # Why: the grammar table is a reader of the token store's cache — a locked or damaged store mid-walk must leave
    # the batch unread (the view says "still reading"), never abort the learner's Generate
    from app import jlpt

    class Broken:
        def grammar_arrays(self, paths):
            raise OSError("database is locked")
    tally = jlpt.GrammarTally(Broken())
    tally.file("HighPriority/第1話.srt", 0, 12, [0, 1, 2], [1])
    tally.flush()
    assert tally.unread == 1 and tally.pending == [] and tally.table({}, str)["points"] == []


def test_the_batched_fold_counts_as_a_file_by_file_count_whatever_the_batch(tmp_path, monkeypatch):
    # Why: Generate folds a batch of files at once (one mask, one row of segments: `GrammarTally._fold`) — a point's
    # lines, clear lines, files and first file must be what a plain file-by-file count gives, at any batch size (a
    # batch edge must never move a line to another file), and a line past the walk's own count is never clear.
    import random
    store, _user_files = _episode(tmp_path, [])
    try:
        store.update_grammar()
        path = store.conn.execute("SELECT path FROM files").fetchone()[0]
        hits = store.grammar_hits([path])[path]
        n = len(store.file_tokens(path))
        rng = random.Random(7)
        walks = [(place, np.arange(n), sorted(rng.sample(range(n), n * share // 4)))     # the same episode as seven
                 for place, share in enumerate([0, 1, 2, 3, 4, 1, 2], 1)]                # files, each its own unclear
        want = {}
        for place, counted, unclear in walks:
            clear = set(counted.tolist()) - set(unclear)
            for index, (lines, _sure) in hits.items():
                row = want.setdefault(index, [0, 0, 0, place])
                row[0] += len(lines)
                row[1] += sum(no in clear for no in lines)
                row[2] += 1

        def table(batch, files=walks, sentences=n):
            monkeypatch.setattr(jlpt, "_BATCH", batch)
            tally = jlpt.GrammarTally(store)
            for place, counted, unclear in files:
                tally.file(path, place, sentences, counted, unclear)
            return tally.table({}, lambda p: "ep.srt")

        every = jlpt.points()
        one, three, all_at_once = table(1), table(3), table(256)
        assert one == three == all_at_once
        assert {p["id"]: [p["lines"], p["clear"], p["files"], p["first"]] for p in all_at_once["points"]} \
            == {every[i].id: row for i, row in want.items()}
        assert any(p["example"] for p in all_at_once["points"])
        short = table(256, [(1, np.arange(2), [])], sentences=2)    # the walk counted two sentences only
        assert {p["id"]: p["clear"] for p in short["points"]} \
            == {every[i].id: sum(no < 2 for no in lines) for i, (lines, _s) in hits.items()}
    finally:
        store.close()


def test_a_kept_row_that_doesnt_read_as_arrays_counts_its_batch_unread():
    # Why: a damaged row (its offsets past its lines) must leave its batch unread, never stop the learner's Generate
    from app import jlpt

    class Damaged:
        def grammar_arrays(self, paths):
            return {p: (np.array([3], dtype=np.uint32), np.array([0, 9], dtype=np.uint32), np.array([], dtype=np.uint32))
                    for p in paths}
    tally = jlpt.GrammarTally(Damaged())
    tally.file("HighPriority/第1話.srt", 1, 12, np.arange(12), [1])
    tally.flush()
    assert tally.unread == 1 and tally.pending == []


def test_a_kept_line_past_the_walks_count_is_a_line_never_clear_nor_the_next_files():
    # Why: a file's kept grammar may name a line its walk didn't count (the file read longer when its grammar was found,
    # the step not run since): it counts as the point's line, never clear, and never reads the next file's bits
    from app import jlpt

    class Kept:
        def grammar_arrays(self, paths):    # point 0: line 10 of the first file (its walk counted 3), line 0 of the next
            return {paths[0]: (np.array([0], dtype=np.uint32), np.array([0, 1], dtype=np.uint32),
                               np.array([10], dtype=np.uint32)),
                    paths[1]: (np.array([0], dtype=np.uint32), np.array([0, 1], dtype=np.uint32),
                               np.array([0], dtype=np.uint32))}
    tally = jlpt.GrammarTally(Kept())
    tally.file("HighPriority/第1話.srt", 1, 3, np.arange(3), [])             # every counted line clear
    tally.file("HighPriority/第2話.srt", 2, 16, np.arange(16), [])
    tally.flush()
    assert (tally.sums[0][0], tally.sums[1][0], tally.unread) == (2, 1, 0), "two lines, the second file's clear"


def test_a_damaged_kept_row_is_left_out_and_never_takes_its_batch(tmp_path):
    # Why: one damaged row (bytes that aren't zlib) must cost that one file, never the 255 others read with it
    store, _user_files = _episode(tmp_path, [])
    try:
        store.update_grammar()
        path = store.conn.execute("SELECT path FROM files").fetchone()[0]
        assert store.grammar_arrays([path])
        with store.conn:
            store.conn.execute("UPDATE grammar SET hits = ? WHERE path = ?", (b"not zlib", path))
        assert store.grammar_arrays([path, path + ".other"]) == {}
        assert store.grammar_hits([path]) == {}
    finally:
        store.close()
