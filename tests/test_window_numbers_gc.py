"""E-L2W (3.0.19): the window's numbers load with Python's collector paused, through the library reader's one pause.

What a wrong answer would cost a learner: at 20,000 files the window opens while the numbers' worker reads the plan
and builds its engine; every full collection that load set off walked the whole library under Python's lock, and the
window's own thread waited for it (the open's worst gap 68-102 ms at level 2 against 51-73 at level 0). The window's
process pauses the collector for that load and freezes what it built after, as its library reader does for each view
(A4 P-gil) — and the two share ONE pause: a reader's look that ends while the numbers still load (or the other way
round) never turns the collector back on under the other.

Runs on a real `library_store` (a small migrated library; Japanese and Chinese show names from tests/Test Resources)
and a plan file shaped like a Generate's whose words are real (a learner's known words; the Chinese tokenizer's golden
cut of real text). The collector's thresholds are lowered so an unpaused load collects many times: the count is the
proof, never a timing.
"""
import gc
import gzip
import json
import os
import threading
import time

import pytest

from app import plan_engine
from app.services import journey
from app.services import library_reader
from app.services import moves as M
from app.services import view_rows
from tests.test_library_store_support import LANGUAGES, migrated, roots
from tests.test_services_moves import write_plan

RESOURCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Test Resources")


def _real_words(language):
    """[(form, reading)]: a learner's known words (ja), every word of the tokenizer's golden cut of real Chinese text
    (zh)."""
    if language == "ja":
        with open(os.path.join(RESOURCES, "ja", "KnownWord.json"), encoding="utf-8") as f:
            words = json.load(f)["words"]
        return list(dict.fromkeys((w["dictForm"], w["secondary"]) for w in words))[:3000]
    with open(os.path.join(RESOURCES, "zh", "asis_tokens_golden.json"), encoding="utf-8") as f:
        files = json.load(f)["files"]
    out = []
    for sentences in files.values():
        for _text, tokens in sentences:
            out += [(t[0], t[1]) for t in tokens if any("一" <= ch <= "鿿" for ch in t[0])]
    return list(dict.fromkeys(out))


def _write_plan(path, rel_paths, tiers, language):
    """`write_plan`'s plan (a Generate's shape), its invented words replaced by real ones (`_real_words`)."""
    words = _real_words(language)
    write_plan(path, rel_paths, tiers, language=language, n_words=len(words))
    with gzip.open(path, "rt", encoding="utf-8") as f:
        lines = [json.loads(line) for line in f if line.strip()]
    for key, row, (form, reading) in zip(lines[2]["keys"], lines[3]["rows"], words):
        key[0], key[1], row[4] = form, reading, form
    with open(path, "wb") as f:
        f.write(gzip.compress(("\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n").encode("utf-8")))


def _wait(pred, timeout):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if pred():
            return True
        time.sleep(0.02)
    return pred()


@pytest.fixture
def window_library(language, monkeypatch):
    """The window's library over a migrated store and a plan of real words: (numbers, reader) from `open_library` with
    the window process's `freeze_gc` — nothing started. The collector is put back as it was, whatever the test did."""
    monkeypatch.setattr(library_reader, "_THAWED", [False])     # this process: no reader stopped yet
    monkeypatch.setattr(library_reader, "_PAUSES", [0], raising=False)  # (a red test's stuck pause never outlives it)
    store = migrated(language)
    with store:
        order = store.scheduled_ids()
        rel = {i: store.item(i)["rel_path"] for i, _t in order}
    plan_file = os.path.join(roots(language)[1], "plan.json.gz")
    _write_plan(plan_file, [rel[i] for i, _t in order], [t for _i, t in order], language)
    made = []

    def make(freeze_gc=True):
        _opener, numbers, reader = M.open_library(language, cache_file=None, poll=0.02, freeze_gc=freeze_gc)
        numbers.plan_file = plan_file
        made.append((numbers, reader))
        return numbers, reader
    threshold = gc.get_threshold()
    gc.unfreeze()
    try:
        yield make
    finally:
        try:
            for numbers, reader in made:                      # (each ended before the patched switch goes back: a
                reader.stop(timeout=30)                       # look or a load still running would give its pause
                numbers.idle(30)                              # back to the module's own count)
                numbers.close()
        finally:
            gc.set_threshold(*threshold)
            gc.unfreeze()
            gc.enable()


def _count_collections(monkeypatch, from_start=True):
    """Every collection (any generation) Python runs on the numbers' worker while its `_load` runs — from its start, or
    from when the test's own hook sets `on` (a hook's wait isn't the load). -> {"runs": n, "on", "cb"}: the caller
    removes `cb` from `gc.callbacks`."""
    out = {"runs": 0, "on": False}
    real = M.Numbers._load

    def load(self):
        out["thread"] = threading.get_ident()
        out["on"] = from_start
        try:
            return real(self)
        finally:
            out["on"] = False

    def cb(phase, info):
        if phase == "start" and out["on"] and threading.get_ident() == out.get("thread"):
            out["runs"] += 1
    monkeypatch.setattr(M.Numbers, "_load", load)
    gc.callbacks.append(cb)
    out["cb"] = cb
    return out


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_windows_numbers_load_runs_with_the_collector_paused_and_frozen_after(language, window_library,
                                                                                  monkeypatch):
    """The window process's numbers (`freeze_gc`) read the plan and build the engine with no collection at all, then
    move what they built out of the collector's sight (`gc.freeze()`) and turn it back on; the same load without
    `freeze_gc` (any other process, the tests) collects as it always did — the referee that the count means something —
    and gives the same figures."""
    figures = {}
    for freeze in (False, True):
        gc.unfreeze()
        numbers, _reader = window_library(freeze_gc=freeze)
        counted = _count_collections(monkeypatch)
        gc.set_threshold(50, 1, 1)
        try:
            numbers.load()
            assert numbers.idle(60) and numbers.why() is None, numbers.why()
        finally:
            gc.callbacks.remove(counted["cb"])
        figures[freeze] = numbers.numbers()[1]
        if freeze:
            assert counted["runs"] == 0, f"{counted['runs']} collections during the window's numbers' load"
            assert gc.get_freeze_count() > 0, "what the load built is out of the collector's sight"
        else:
            assert counted["runs"] > 0, "the referee: an unpaused load collects at these thresholds"
            assert gc.get_freeze_count() == 0, "a load that isn't the window's never freezes"
        assert gc.isenabled(), "the collector on again after the load"
    assert figures[True] == figures[False] and figures[True], "the same figures either way"


class _Controller:
    """The keeper's controller, never asked for a run here."""

    def on_end(self, _callback):
        pass


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_windows_journey_keeper_reads_the_plan_with_the_collector_paused(language, window_library, monkeypatch):
    """KEEPER-GC: soon after a start the journey's keeper reads the same plan on a thread of its own; its collections
    held the window's thread 21-65 ms at a time at 20,000 files. The window's keeper reads it as the numbers do: none
    while it reads, frozen after, on again; any other keeper collects as before, and both read the same plan."""
    plan_file = window_library()[0].plan_file
    monkeypatch.setattr(plan_engine, "_shared_plan", None)
    real, seen, rows = journey._load_plan, {"runs": 0, "on": False}, {}

    def read(path):
        seen["on"] = True
        try:
            return real(path)
        finally:
            seen["on"] = False

    def cb(phase, _info):
        seen["runs"] += phase == "start" and seen["on"]
    monkeypatch.setattr(journey, "_load_plan", read)
    gc.callbacks.append(cb)
    gc.set_threshold(50, 1, 1)
    try:
        for freeze in (False, True):
            gc.unfreeze()
            seen["runs"] = 0
            plan = journey.JourneyKeeper(_Controller(), language, freeze_gc=freeze)._read_plan(plan_file)
            rows[freeze] = len(plan.keys), len(plan.files)
            assert (seen["runs"] == 0) is freeze, f"{seen['runs']} collections, freeze_gc={freeze}"
            assert (gc.get_freeze_count() > 0) is freeze
            assert gc.isenabled(), "the collector on again after the read"
            del plan                                          # (the window's readers share it while it lives)
        assert journey.JourneyKeeper(_Controller(), language, freeze_gc=True)._read_plan(plan_file + ".none") is None
        assert gc.isenabled(), "... and after a plan that can't be read"
    finally:
        gc.callbacks.remove(cb)
    assert rows[True] == rows[False] and rows[True][0] > 100


@pytest.mark.parametrize("language", LANGUAGES)
def test_after_a_readers_stop_the_numbers_load_neither_pauses_nor_freezes(language, window_library, monkeypatch):
    """A language switch: a reader has stopped (everything thawed) and the switch may still hold the library it left —
    the new numbers' load then freezes nothing (a left library's cycles would stay in memory until the next switch)
    and leaves the collector as it was; the reader's own next freeze collects first and takes the engine too."""
    library_reader._THAWED[0] = True                          # a reader stopped since the last freeze
    numbers, _reader = window_library()
    counted = _count_collections(monkeypatch)
    gc.set_threshold(50, 1, 1)
    try:
        numbers.load()
        assert numbers.idle(60) and numbers.why() is None, numbers.why()
    finally:
        gc.callbacks.remove(counted["cb"])
    assert gc.get_freeze_count() == 0, "nothing frozen while a left library may still be held"
    assert counted["runs"] > 0, "not paused either: a pause is for a build that will be frozen"
    assert gc.isenabled() and library_reader._PAUSES[0] == 0


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_readers_stop_during_the_numbers_load_leaves_nothing_frozen_after_it(language, window_library, monkeypatch):
    """A language switch mid-load: the reader shows its first view (frozen) and stops while the numbers still load —
    everything goes back to the collector, and the load's end then freezes nothing (the switch may still hold the
    library it left); the collector is on again."""
    numbers, reader = window_library()
    views = []
    reader.subscribe(views.append)
    seen = {}
    real_stale = M.Numbers._stale

    def stale(self, *a, **k):                                 # the numbers' worker, its load half done
        reader.start()
        seen["viewed"] = _wait(lambda: views and views[-1].state == "full", 30)
        seen["frozen_by_reader"] = _wait(lambda: gc.get_freeze_count() > 0, 30)
        reader.stop(timeout=30)                               # the switch: everything given back to the collector
        seen["frozen_after_stop"] = gc.get_freeze_count()
        return real_stale(self, *a, **k)
    monkeypatch.setattr(M.Numbers, "_stale", stale)
    numbers.load()
    assert numbers.idle(60) and numbers.why() is None, numbers.why()
    assert seen["viewed"] and seen["frozen_by_reader"] and seen["frozen_after_stop"] == 0, seen
    assert gc.get_freeze_count() == 0, "nothing frozen at the end of a load a reader's stop crossed"
    assert gc.isenabled() and library_reader._PAUSES[0] == 0


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_reader_look_ending_before_the_numbers_load_ends_leaves_the_collector_paused_for_the_rest(
        language, window_library, monkeypatch):
    """One pause, two users, crossing: the reader's look starts (its build paused), the numbers' load starts inside it,
    and the look ends first — the collector stays paused for the rest of the numbers' load (no collection in it), and
    is on again once both are done."""
    numbers, reader = window_library()
    in_load, look_done = threading.Event(), threading.Event()
    seen = {}
    real_build, real_stale, real_wait = view_rows.build, M.Numbers._stale, reader._wait

    def build(*a, **k):                                       # the reader's thread, inside its paused look
        if not in_load.is_set():
            numbers.load()
            seen["in_load"] = in_load.wait(30)                # the numbers' load has started
        return real_build(*a, **k)

    def wait():
        look_done.set()                                       # (the look's own `finally` has run)
        return real_wait()

    def stale(self, *a, **k):                                 # the numbers' worker, its load half done
        in_load.set()
        seen["look_done"] = look_done.wait(30)
        seen["on_after_look"] = gc.isenabled()
        counted["on"] = True                                  # the rest of the load is counted from here
        return real_stale(self, *a, **k)
    monkeypatch.setattr(view_rows, "build", build)
    monkeypatch.setattr(M.Numbers, "_stale", stale)
    reader._wait = wait
    counted = _count_collections(monkeypatch, from_start=False)
    gc.set_threshold(50, 1, 1)
    try:
        reader.start()
        assert _wait(lambda: "on_after_look" in seen, 60)
        assert numbers.idle(60) and numbers.why() is None, numbers.why()
    finally:
        gc.callbacks.remove(counted["cb"])
    assert seen.get("in_load") and seen.get("look_done"), seen
    assert seen["on_after_look"] is False, "still paused for the numbers after the reader's look ended"
    assert counted["runs"] == 0, f"{counted['runs']} collections in the rest of the numbers' load"
    assert _wait(gc.isenabled, 5), "on again once both are done"


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_numbers_load_ending_before_the_reader_look_ends_leaves_the_collector_paused_for_the_rest(
        language, window_library, monkeypatch):
    """The other crossing: the numbers' load starts, the reader's look starts inside it (its build), and the load ends
    first — the collector stays paused for the rest of the reader's build (no collection in it), and is on again once
    both are done."""
    numbers, reader = window_library()
    in_build, load_done = threading.Event(), threading.Event()
    seen = {"runs": 0}
    real_build, real_stale, real_load = view_rows.build, M.Numbers._stale, M.Numbers._load

    def stale(self, *a, **k):                                 # the numbers' worker, inside its load
        if not in_build.is_set():
            reader.start()
            seen["in_build"] = in_build.wait(30)              # the reader's look is building
        return real_stale(self, *a, **k)

    def load(self):
        try:
            return real_load(self)
        finally:
            load_done.set()

    def build(*a, **k):                                       # the reader's thread, inside its look
        if "on_after_load" in seen:
            return real_build(*a, **k)
        in_build.set()
        seen["load_done"] = load_done.wait(30)
        seen["on_after_load"] = gc.isenabled()
        me = threading.get_ident()

        def cb(phase, info):
            if phase == "start" and threading.get_ident() == me:
                seen["runs"] += 1
        gc.callbacks.append(cb)
        try:
            return real_build(*a, **k)                        # the rest of the reader's build, counted
        finally:
            gc.callbacks.remove(cb)
    monkeypatch.setattr(view_rows, "build", build)
    monkeypatch.setattr(M.Numbers, "_stale", stale)
    monkeypatch.setattr(M.Numbers, "_load", load)
    views = []
    reader.subscribe(views.append)
    gc.set_threshold(50, 1, 1)
    numbers.load()
    assert _wait(lambda: views and views[-1].state == "full" and "on_after_load" in seen, 60)
    assert numbers.idle(60) and numbers.why() is None, numbers.why()
    assert seen.get("in_build") and seen.get("load_done"), seen
    assert seen["on_after_load"] is False, "still paused for the reader's build after the numbers' load ended"
    assert seen["runs"] == 0, f"{seen['runs']} collections in the rest of the reader's build"
    assert _wait(gc.isenabled, 5), "on again once both are done"


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_paused_read_pays_one_full_collection_at_its_end_and_freezes_nothing(monkeypatch, language):
    """`run_paused` (Stats' JLPT section, STATS-LAG): the full collections a read of real word lists set off walked
    every object it was about to let go of, or fell in the learner's next press. None runs while it reads; one, at its
    end, once those are gone; the collector on again even when the read fails; nothing frozen, so nothing is kept that
    a later read lets go of. While another build holds the pause, that build is never walked here."""
    monkeypatch.setattr(library_reader, "_PAUSES", [0])
    runs, ended, threshold, frozen = [], [], gc.get_threshold(), gc.get_freeze_count()

    def cb(phase, info):
        if phase == "start":
            runs.append((info["generation"], bool(ended)))

    def read(fail=False):
        kept = [list(word) for word in _real_words(language)]
        ended.append(True)
        if fail:
            raise OSError("the file is held open")
        return kept
    assert gc.isenabled()
    gc.set_threshold(50, 1, 1)
    gc.callbacks.append(cb)
    try:
        def counted(*args):
            del runs[:], ended[:]                           # (what ran before the pause is not the read's)
            return read(*args)
        kept = library_reader.run_paused(counted)
        first = list(runs)
        with pytest.raises(OSError):
            library_reader.run_paused(counted, True)
        failed = list(runs)
        assert gc.isenabled() and library_reader._PAUSES == [0]
        assert library_reader.pause_gc()                    # another build under way
        library_reader.run_paused(counted)
        beside = list(runs)
        assert not gc.isenabled(), "still that build's pause"
        library_reader.resume_gc()
    finally:
        gc.callbacks.remove(cb)
        gc.set_threshold(*threshold)
        if not gc.isenabled():
            gc.enable()
    assert len(kept) > 100
    for seen in (first, failed):
        assert seen and seen[0] == (2, True), f"the first collection is the full one, after the read: {seen[:3]}"
    assert beside == [], "another build's objects are its own to walk"
    assert gc.get_freeze_count() == frozen


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_words_search_sets_off_no_full_collection_and_leaves_none_owing(monkeypatch, language):
    """The panel's lines for a word (`jlpt_words.lines`): its files' words, thousands of lists let go of at once, set off
    a full collection every few words, and the window's thread waited on it (20 ms at 2,000 files, 114,000 objects).
    None runs while it searches, and none at its end (`run_paused`'s would be that same wait, at every word); on
    again after, a failed search too."""
    from app.connect import sentences
    from app.services import jlpt_words
    monkeypatch.setattr(library_reader, "_PAUSES", [0])
    runs, threshold, words = [], gc.get_threshold(), _real_words(language)

    def cb(phase, info):
        if phase == "start":
            runs.append(info["generation"])

    def choose(_language, keys, **_kw):
        if fail:
            raise OSError("the store is held open")
        for _file in range(20):
            assert [list(word) for word in words]           # (a file's words, let go of at its end)
        return {keys[0]: [sentences.Choice("a.srt", None, words[0][0], 0, 0.0, False, False, False)]}
    monkeypatch.setattr(sentences, "choose", choose)
    fail, key = False, (words[0][0], "")
    jlpt_words.lines(language, key)                         # (its imports)
    assert gc.isenabled()
    gc.collect()
    gc.set_threshold(50, 1, 1)
    gc.callbacks.append(cb)
    try:
        found = jlpt_words.lines(language, key)
        ran = list(runs)
        assert gc.isenabled() and library_reader._PAUSES == [0]
        fail = True
        with pytest.raises(OSError):
            jlpt_words.lines(language, key)
        assert gc.isenabled() and library_reader._PAUSES == [0]
        fail = False
        assert library_reader.pause_gc()                    # another build under way
        jlpt_words.lines(language, key)
        assert not gc.isenabled(), "still that build's pause"
        library_reader.resume_gc()
    finally:
        gc.callbacks.remove(cb)
        gc.set_threshold(*threshold)
        if not gc.isenabled():
            gc.enable()
    assert [line.text for line in found] == [words[0][0]]
    assert len(ran) <= 3, f"{len(ran)} collections: only what runs once it is on again"
