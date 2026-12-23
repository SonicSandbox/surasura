"""PICK-SLOW: the `sieves` table — which words a file may hold, so a look for the files holding some words opens only
the few it can't rule out. What a wrong answer would cost: a sieve that says *no* of a file that holds the word loses
that file's sentences, silently. So a sieve is believed only for the very row it was made from, and every way a file's
counts can change is walked here; each answer is compared with the look that reads no sieve.

Real data: the suite's Japanese and Chinese files (`tests/Test Resources/ja|zh`) through the real tokenizers.
"""
import os
import shutil
import sqlite3
import zlib

import pytest

from app import token_index as ti
from tests.test_token_holding import JA, RES, ZH, _reference, _words

NAMES = {"ja": JA, "zh": ZH}


@pytest.fixture(autouse=True)
def asked_at_once(monkeypatch):
    """The sieves asked from the first file on, however few there are."""
    monkeypatch.setattr(ti, "HOLDING_SIEVED_AT", 0)
    monkeypatch.setattr(ti, "HOLDING_CHUNK", 1)


def _library(tmp_path, language, names=None):
    """Copies of the real files, so a test may change them: [paths]."""
    folder = tmp_path / "data" / language / "HighPriority" / "作品"
    folder.mkdir(parents=True, exist_ok=True)
    out = []
    for name in names or NAMES[language]:
        source = os.path.join(RES, language, name)
        if os.path.isfile(source):
            shutil.copy2(source, folder / name)
            out.append(str(folder / name))
    return out


def _open(tmp_path, language="ja"):
    return ti.open_store(language, path=str(tmp_path / f"store_{language}.db"))


def _filled(tmp_path, language="ja", names=None):
    store, paths = _open(tmp_path, language), _library(tmp_path, language, names)
    _read(tmp_path, store, paths)
    return store, paths


def _read(tmp_path, store, paths, **more):
    store.reconcile(paths, ti.make_tokenizer(store.language), workers=1, data_dir=str(tmp_path / "data"),
                    **{"build_signature": "one", **more})


def _checked(store, step=1):
    """Every file has its sieve, and each word any file holds, asked alone, gets the byte search's answer."""
    assert not store.sieves_missing()
    paths = store.files()
    for key in _words(store)[::step]:
        assert store.holding(paths, keys=[key]) == _reference(store, paths, keys=[key]) != [], key


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_look_through_the_sieves_is_the_byte_searchs_answer(tmp_path, language):
    """Every word alone, runs of words from every file and across files, a word nobody says, `most`, an unknown path."""
    store, paths = _filled(tmp_path, language)
    try:
        _checked(store)
        words = _words(store)
        lemmas = sorted({w[0] for w in words})
        asked = paths + [paths[0], str(tmp_path / "not_in_the_store.srt")]
        cases = [dict(runs=[lemmas[i:i + 3]]) for i in range(0, len(lemmas), 7)]
        cases += [dict(runs=[[t[0] for t in tokens[:3]]]) for p in paths for _s, tokens in store.file_tokens(p)[:9]]
        cases += [dict(keys=words[i:i + 5] + [("存在しない語彙", "ゾン")], runs=[lemmas[i:i + 2], []])
                  for i in range(0, len(words) - 5, 23)]
        cases += [dict(keys=[(words[0][0], "ベツ")]), dict(runs=[["存在しない語彙"]]), dict(runs=[["a|b"]]), dict()]
        assert len(cases) > 40
        for case in cases:
            for most in (None, 0, 1, 2):
                assert store.holding(asked, most=most, **case) == _reference(store, asked, most=most, **case), (most, case)
    finally:
        store.close()


def test_only_the_files_that_may_hold_the_word_are_opened(tmp_path):
    """Red before the sieves: a word one file holds opened every file's counts."""
    store, paths = _filled(tmp_path)
    try:
        opened = []
        store.conn.set_trace_callback(lambda sql: opened.append(sql) if "counts FROM files" in sql else None)
        counted = {p: {k.split("|")[0] for k in store.file_counts(p)} for p in paths}
        alone = [w for w in sorted(set.union(*counted.values())) if sum(w in c for c in counted.values()) == 1]
        assert len(paths) == 7 and len(alone) > 50
        opened.clear()
        for word in alone:
            assert len(store.holding(paths, runs=[[word]])) == 1
        assert len(opened) < len(alone) * 1.3, "the file, and by chance one in some tens"
        opened.clear()
        for a, b in zip(alone, alone[1:]):
            if not any({a, b} <= c for c in counted.values()):
                assert store.holding(paths, runs=[[a, b]]) == []
        assert len(opened) < 5
    finally:
        store.conn.set_trace_callback(None)
        store.close()


def test_a_look_answered_by_its_first_files_never_reads_the_sieves(tmp_path, monkeypatch):
    """A common word's `most` is met within the first files, a short list is cheaper opened, and many words asked at
    once may be anywhere: none of them reads the sieves."""
    store, paths = _filled(tmp_path)
    try:
        asked = []
        monkeypatch.setattr(ti.Store, "_may_hold", lambda self, looks: asked.append(looks) or {})
        monkeypatch.setattr(ti, "HOLDING_SIEVED_AT", 3)
        common = next(k.split("|")[0] for k in store.file_counts(paths[0]) if all(
            any(o.startswith(k.split("|")[0] + "|") for o in store.file_counts(p)) for p in paths))
        assert store.holding(paths * 9, runs=[[common]], most=2) == paths[:2] and asked == []
        store.holding(paths * 9, keys=_words(store)[:ti.HOLDING_SET_AT])
        monkeypatch.setattr(ti, "HOLDING_CHUNK", 500)
        store.holding(paths * 9, runs=[["存在しない語彙"]])
        assert asked == []
        store.holding(paths * 90, runs=[["存在しない語彙"]])
        assert len(asked) == 1
    finally:
        store.close()


# --- a sieve follows its file ----------------------------------------------------------------------------------- #
def _swap_text(path, other):
    shutil.copyfile(other, path)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_sieve_follows_every_way_a_files_counts_change(tmp_path, language):
    """Changed · read again under another tokenizer identity · moved · another file in its old place · set aside and
    kept · gone from the disk, then a wipe · removed · the whole store started over."""
    store, paths = _filled(tmp_path, language)
    try:
        def sieve(path):
            return store.conn.execute("SELECT bits, build FROM sieves WHERE path=?", (ti._norm(path),)).fetchall()
        first, second, third = paths[:3]
        before = sieve(first)
        _swap_text(first, paths[3])                                         # changed
        _read(tmp_path, store, paths)
        assert len(sieve(first)) == 1 and sieve(first) != before
        _checked(store, 5)

        _swap_text(first, paths[4])                                         # changed, by a caller that names no identity
        _read(tmp_path, store, paths, build_signature=None)
        _checked(store, 5)

        before = sieve(second)
        _read(tmp_path, store, paths, build_signature="two")                # another tokenizer identity
        assert len(sieve(second)) == 1 and sieve(second)[0][1] != before[0][1]
        _checked(store, 5)

        moved = os.path.join(os.path.dirname(os.path.dirname(second)), os.path.basename(second))
        shutil.move(second, moved)                                          # moved, and another file in its place
        shutil.copyfile(third, second)
        paths[1] = moved
        _read(tmp_path, store, paths + [second], build_signature="two")
        assert sieve(moved)[0][0] != sieve(second)[0][0] == sieve(third)[0][0]
        _checked(store, 5)

        there = os.path.join(str(tmp_path / "data" / language), os.path.basename(moved))
        os.rename(moved, there)                                             # moved alone: its row follows, never re-read
        made, paths[1] = sieve(moved), there
        store.reconcile(paths + [second], None, build_signature="two", workers=1, data_dir=str(tmp_path / "data"))
        assert sieve(there) == made and sieve(moved) == []
        _checked(store, 5)
        moved = there

        _read(tmp_path, store, paths[2:], aside=[first], kept=[moved], build_signature="two")     # set aside, kept
        assert sieve(second) == []                                          # (in no list: removed)
        _checked(store, 5)

        os.remove(third)                                                    # gone, then read back from its kept text
        _read(tmp_path, store, paths[2:], aside=[first], kept=[moved], build_signature="two")
        _read(tmp_path, store, paths[2:], aside=[first], kept=[moved], build_signature="three")
        assert ti._norm(third) in store.files()
        _checked(store, 5)
    finally:
        store.close()
    ti._delete_db(str(tmp_path / f"store_{language}.db"))                    # started over
    store = _open(tmp_path, language)
    try:
        _read(tmp_path, store, paths[3:])
        _checked(store, 5)
    finally:
        store.close()


def test_a_planted_stale_sieve_is_never_believed(tmp_path):
    """A sieve that says no to everything, under each stamp but the file's own: the answers don't move. Under the
    file's own stamp it does lose the file — so these answers do come through the sieves, and only the stamp guards."""
    store, paths = _filled(tmp_path)
    try:
        words = _words(store)[::9]
        path = ti._norm(paths[0])
        mtime, size, total, build = store.conn.execute(
            "SELECT mtime, size, total, build FROM sieves WHERE path=?", (path,)).fetchone()
        empty = bytes(64)
        own = [w for w in words if paths[0] in _reference(store, paths, keys=[w])]
        assert own
        for stamp in ((mtime + 1, size, total, build), (mtime, size + 1, total, build), (mtime, size, total + 1, build),
                      (mtime, size, total, build + 1), (mtime, size, None, build)):
            ti._write_sieves(store.conn, [(path, *stamp, empty)])
            for word in words:
                assert store.holding(paths, keys=[word]) == _reference(store, paths, keys=[word]), stamp
            assert store.sieves_missing()
        ti._write_sieves(store.conn, [(path, mtime, size, total, build, empty)])
        assert all(paths[0] not in store.holding(paths, keys=[word]) for word in own)
    finally:
        store.close()


def test_a_version_without_sieves_that_reads_a_file_again_leaves_none_believed(tmp_path):
    """A learner back on an older version for a day: it reads files again and never writes here. Same file, same
    stamp, another tokenizer identity: the old sieve is not believed, and the back-fill replaces it."""
    store, paths = _filled(tmp_path)
    try:
        other = ti._encode_counts({"寄り寄り|ヨリヨリ": 1})
        total = store.conn.execute("SELECT total FROM files WHERE path=?", (ti._norm(paths[0]),)).fetchone()[0]
        store.conn.execute("UPDATE files SET counts=? WHERE path=?", (other, ti._norm(paths[0])))
        store.conn.execute("UPDATE meta SET value='two' WHERE key='build_sig'")
        store.conn.commit()
        assert total and store.holding(paths, keys=[("寄り寄り", "ヨリヨリ")]) == paths[:1]
        assert store.sieves_missing() and store.backfill_sieves() == len(paths)
        _checked(store, 5)
    finally:
        store.close()


# --- the back-fill ------------------------------------------------------------------------------------------------- #
def _from_before(tmp_path, language="ja"):
    """A store made before the table: its files, no `sieves`."""
    store, paths = _filled(tmp_path, language)
    rows = dict(store.conn.execute("SELECT path, bits FROM sieves"))
    store.conn.execute("DROP TABLE sieves")
    store.conn.commit()
    store.close()
    return paths, rows


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_store_from_before_answers_as_it_did_and_the_back_fill_makes_the_same_sieves(tmp_path, language):
    paths, rows = _from_before(tmp_path, language)
    reader = ti.open_reader(language, path=str(tmp_path / f"store_{language}.db"))      # no writer yet: no table
    try:
        for key in _words(reader)[::9]:
            assert reader.holding(paths, keys=[key]) == _reference(reader, paths, keys=[key])
    finally:
        reader.close()
    store = _open(tmp_path, language)
    try:
        assert store.sieves_missing()
        for key in _words(store)[::9]:                                      # none yet
            assert store.holding(paths, keys=[key]) == _reference(store, paths, keys=[key])
        assert store.backfill_sieves() == len(paths) == len(rows)
        assert dict(store.conn.execute("SELECT path, bits FROM sieves")) == rows
        _checked(store)
        assert store.backfill_sieves() == 0
    finally:
        store.close()


def test_the_back_fill_stops_between_batches_keeps_them_and_goes_on(tmp_path, monkeypatch):
    """Stopped for a Generate (or the child ended by a quit) half-way: what is written stays, half the files answer
    through their sieve and half as before, and the next run does only the rest."""
    paths, _rows = _from_before(tmp_path)
    monkeypatch.setattr(ti, "BACKFILL_BATCH", 2)
    store = _open(tmp_path)
    try:
        looks = []
        assert store.backfill_sieves(stop=lambda: looks.append(1) or len(looks) > 1) == 4
        store.close()
        store = _open(tmp_path)
        assert store.conn.execute("SELECT COUNT(*) FROM sieves").fetchone()[0] == 4 and store.sieves_missing()
        for key in _words(store)[::5]:
            assert store.holding(paths, keys=[key]) == _reference(store, paths, keys=[key])
        assert store.backfill_sieves(stop=lambda: True) == 2                # never none: a wait can't hold it for good
        assert store.backfill_sieves() == len(paths) - 6
        _checked(store, 5)
    finally:
        store.close()


def test_a_file_whose_counts_cant_be_a_sieve_is_always_looked_at_and_closes_the_check(tmp_path):
    """Damaged, missing, not the writer's shape, or a word JSON writes with a backslash: its row says nothing, the
    byte search answers, and the index check doesn't ask for the indexer forever."""
    paths, _rows = _from_before(tmp_path)
    store = _open(tmp_path)
    try:
        odd = [b"not zlib", None, zlib.compress(b'{"abc": 1, "p|q": {"a|b": 1}}'),
               ti._encode_counts({'言"う|イウ': 1, "普通|フツウ": 3}), zlib.compress(b"[1, 2]"), zlib.compress('{"p|q": {"a|b": 1}}'.encode())]
        for path, blob in zip(paths, odd):
            store.conn.execute("UPDATE files SET counts=? WHERE path=?", (blob, ti._norm(path)))
        store.conn.commit()
        assert store.backfill_sieves() == len(paths) and not store.sieves_missing()
        assert store.conn.execute("SELECT COUNT(*) FROM sieves WHERE bits IS NULL").fetchone()[0] == len(odd)
        for run in (["普通"], ['言"う'], ["う"], ["a"], ["p"], ["存在しない語彙"]):
            assert store.holding(paths, runs=[run]) == _reference(store, paths, runs=[run]), run
        # a bar in a lemma: which part of the key is the lemma can't be told, so it is asked of every file
        store.conn.execute("UPDATE files SET size=size+1, counts=? WHERE path=?",
                           (ti._encode_counts({"棒|線|ボウ": 1}), ti._norm(paths[0])))
        store.conn.commit()
        assert store.backfill_sieves() == 1
        for case in (dict(runs=[["棒|線"]]), dict(keys=[("棒|線", "ボウ")]), dict(keys=[("棒", "線|ボウ")])):
            assert store.holding(paths, **case) == _reference(store, paths, **case) == paths[:1], case
    finally:
        store.close()


def test_the_back_fill_never_holds_the_store_while_it_works_and_skips_what_changed_meanwhile(tmp_path, monkeypatch):
    """A press that writes the store (or a Generate) while a batch is worked out never waits: another connection
    writes at once. That file changed under the back-fill: no sieve is written for the row it was; the next run does."""
    paths, _rows = _from_before(tmp_path)
    store = _open(tmp_path)
    other = sqlite3.connect(str(tmp_path / "store_ja.db"), timeout=0)
    try:
        real, wrote = ti._sieve_of, []

        def slow(blob):
            if not wrote:
                other.execute("BEGIN IMMEDIATE")                            # "database is locked" if it were held
                other.execute("UPDATE files SET size=size+1, counts=? WHERE path=?",
                              (ti._encode_counts({"寄り寄り|ヨリヨリ": 1}), ti._norm(paths[0])))
                other.commit()
                wrote.append(1)
            return real(blob)
        monkeypatch.setattr(ti, "_sieve_of", slow)
        store.backfill_sieves()
        assert store.conn.execute("SELECT COUNT(*) FROM sieves").fetchone()[0] == len(paths) - 1
        assert store.holding(paths, keys=[("寄り寄り", "ヨリヨリ")]) == paths[:1] and store.sieves_missing()
        assert store.backfill_sieves() == 1
        _checked(store, 5)
        # a look while another writer holds the store: answered at once, from what is written
        other.execute("BEGIN IMMEDIATE")
        store.conn.execute("PRAGMA busy_timeout=0")
        assert store.holding(paths, keys=[("寄り寄り", "ヨリヨリ")]) == paths[:1]
        other.rollback()
    finally:
        other.close()
        store.close()


def test_a_whole_re_read_under_the_back_fill_ends_it(tmp_path, monkeypatch):
    """Another identity's reconcile lands between a batch's read and its write: nothing of the old one is written."""
    paths, _rows = _from_before(tmp_path)
    store, second = _open(tmp_path), _open(tmp_path)
    try:
        real, ran = ti._sieve_of, []

        def slow(blob):
            if not ran:
                ran.append(1)
                _read(tmp_path, second, paths, build_signature="two")
            return real(blob)
        monkeypatch.setattr(ti, "_sieve_of", slow)
        assert store.backfill_sieves() == 0
        _checked(store, 5)
    finally:
        second.close()
        store.close()


def test_the_start_check_reads_two_indexes_and_no_row(tmp_path):
    """`sieves_missing` runs at every focus: 20,000 files answered from the two covering indexes."""
    store = _open(tmp_path)
    try:
        plan = " ".join(r[-1] for r in store.conn.execute("EXPLAIN QUERY PLAN " + ti._MISSING_SIEVES + " LIMIT 1", (1,)))
        assert "COVERING INDEX files_head" in plan and "SEARCH s USING COVERING INDEX" in plan, plan
        assert not store.sieves_missing() and store.backfill_sieves() == 0      # an empty store: nothing to do
    finally:
        store.close()


# --- who fills it ---------------------------------------------------------------------------------------------------- #
def test_the_indexer_fills_a_store_from_before_and_yields_to_a_waiting_generate(tmp_path, monkeypatch, capsys):
    """The window's check asks for the indexer once, its run fills the table and the check is closed. Told a Generate
    waits, the run ends with the rest left for the next one."""
    from app import indexer
    from app.services import chores
    from tests.test_hours_real import _as_the_window, _never_timed_library
    _never_timed_library(tmp_path)

    def dropped():
        store = ti.open_store("ja")
        store.conn.execute("DROP TABLE sieves")
        store.conn.commit()
        store.close()

    def needed():
        return _as_the_window(tmp_path, lambda: chores.index_needed("ja", "asis"))
    _as_the_window(tmp_path, indexer.main)
    assert needed() is False
    dropped()
    assert needed() is True
    asked = tmp_path / "yield"
    asked.touch()
    monkeypatch.setenv(indexer.YIELD_ENV, str(asked))
    monkeypatch.setattr(ti, "BACKFILL_BATCH", 2)
    _as_the_window(tmp_path, indexer.main)
    assert needed() is True and "skipped" not in capsys.readouterr().out
    asked.unlink()
    _as_the_window(tmp_path, indexer.main)
    assert needed() is False and "word sieves made for" in capsys.readouterr().out


def test_a_generate_asked_while_the_indexer_runs_tells_it_and_asks_it_again_after(monkeypatch):
    from app import indexer
    from app.services import chores as C
    from tests import services_helpers as h
    from tests.test_services_chores import _make
    monkeypatch.delenv("SURASURA_NO_AUTOINDEX", raising=False)
    chores, registry, popen = _make(lang="zh")
    chores.index(force=True)
    assert h.until(lambda: popen and chores._index_yield)
    path = popen[0].kw["env"][indexer.YIELD_ENV]
    registry.submit("known-import", "x", start=lambda job: job.finish(ok=True))
    assert not os.path.exists(path)                                 # nothing that waits for the store: it goes on
    registry.submit("generate", "Generating", start=lambda job: job.finish(ok=True))
    assert os.path.exists(path) and not popen[0].terminated
    popen[0].end()
    assert h.until(lambda: not chores.indexing()) and not os.path.exists(path)
    chores.after_generate(None, "current")
    assert h.until(lambda: len(popen) == 2)                      # once, whatever the language
    popen[1].end()
    assert h.until(lambda: not chores.indexing())
    chores.after_generate(None, "current")
    assert not chores.indexing() and len(popen) == 2
    assert os.path.basename(path) == C.INDEX_YIELD
    chores.close(store=False)
