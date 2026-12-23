"""BETA-CHANNEL: the formats Surasura keeps on disk, by number (`app/data_formats.py`) — the beta channel's rule that a
beta never changes data stable can't read rests on this table, so every number must be found, and read the same way
from a tree's source (the build, the cut's guard) as this program reads its own."""
import os

from app import build_info
from app import data_formats as df

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(path):
    with open(os.path.join(PROJECT, *path.split("/")), "r", encoding="utf-8") as f:
        return f.read()


def test_every_stamp_is_found_in_this_tree_as_a_plain_int():
    # A renamed constant or a computed value would leave a stamp silently out of the guard: each one must be read.
    found = df.from_source(_read)
    assert set(found) == set(df.STAMPS), set(df.STAMPS) - set(found)
    assert all(isinstance(v, int) and v > 0 for v in found.values())


def test_the_source_read_matches_the_modules_own_numbers():
    # The cut reads the beta's and the stable's trees as text; the app reads its own: both must give the same numbers.
    import importlib
    found = df.from_source(_read)
    for name, (path, attr, _kind) in df.STAMPS.items():
        module = importlib.import_module(path[:-3].replace("/", "."))
        assert getattr(module, attr) == found[name], name


def test_current_from_source_and_from_a_frozen_build(monkeypatch):
    # From source: the files'. Frozen: what the freeze wrote into build_info (no source there to read).
    monkeypatch.delattr(build_info, "DATA_FORMATS", raising=False)
    assert df.current() == df.from_source(_read)
    monkeypatch.setattr(build_info, "DATA_FORMATS", {"library_store": 9}, raising=False)
    assert df.current() == {"library_store": 9}


def test_a_source_run_reads_its_own_numbers_once_a_process(monkeypatch):
    # The update sheet asks on every state of a test version's offer, under the service's lock, and each read parsed
    # ~35,000 lines: a download's progress ticks then took seconds each, the window's state() waiting on them (GitHub's
    # core 2/8 went red twice on the update service's copy-can't-be-made test, 2026-12-19). Read once; a caller that
    # changes what it got never changes the next answer.
    monkeypatch.delattr(build_info, "DATA_FORMATS", raising=False)
    monkeypatch.setattr(df, "_HERE", [])
    reads = []
    monkeypatch.setattr(df, "_read_here", lambda path: reads.append(path) or _read(path))
    first = df.current()
    assert first == df.from_source(_read) and reads
    n = len(reads)
    first["library_store"] = -1
    assert df.current() == df.from_source(_read) and df.current() == df.from_source(_read)
    assert len(reads) == n                              # never read again


def test_number_in_reads_the_last_plain_assignment_and_skips_others():
    text = "STORE_SCHEMA = 1\n# 語彙\nSTORE_SCHEMA = 2\nOTHER = 5 if x else 4\nFLAG = True\n"
    assert df.number_in(text, "STORE_SCHEMA") == 2
    assert df.number_in(text, "OTHER") is None          # computed: not a stamp the guard can trust
    assert df.number_in(text, "FLAG") is None           # a bool is no format number
    assert df.number_in(text, "MISSING") is None


def test_from_source_of_a_tree_missing_a_file_leaves_its_stamps_out():
    # An older stable tag may predate a file (Connect's ledger): nothing is invented for it.
    def read(path):
        return None if path == "app/connect/ledger.py" else _read(path)
    found = df.from_source(read)
    assert "connect_ledger" not in found and "library_store" in found


def test_moved_names_only_a_kind_whose_number_went_up_on_both_sides():
    older = {"library_store": 2, "library_copy": 1, "word_store": 45, "engine": 72}
    newer = {"library_store": 3, "library_copy": 1, "word_store": 46, "engine": 72, "connect_ledger": 5}
    assert df.moved(newer, older) == [("library_store", 2, 3)]           # the ledger: older had none → not counted
    assert df.moved(newer, older, df.CACHE) == [("word_store", 45, 46)]
    assert df.moved(older, newer) == []                                   # going down is never a move up
    assert df.moved(newer, {}) == [] and df.moved(None, older) == []      # a release that carried none says nothing
    assert df.moved({"library_store": True}, {"library_store": 0}) == []
