"""FIRST-START (3.0.29; Sonic's six yeses, 2026-12-18): the first start after an update that must read every file
again — a token-store schema change, or a tokenizer identity (`build_sig`) the store wasn't built with.

What a wrong answer costs: on lib20k as 3.0.28 shipped, the journey keeper's quiet Generate reached the emptied store
first and read all 20,000 files again on about one core: the list was still out of date at 28 minutes (the scoping
study's measure). Held — the indexer first, on every core, the other circles waiting — it was fresh in 4 min 34 s.
A hold that never ends costs the opposite: a list that never refreshes, Connect never kicked.

The scheduler (`services.gentle.Gentle`) owns the order: every reading is a stand-in here (the machine, the CPU, the
clock); the watcher's thread is never started (`attach(watch=False)`, the test calls `tick`). The store check reads a
real token store made at a temp path, its words from `tests/Test Resources` (ja + zh).
"""
import os
import sqlite3

import pytest

from app.services import gentle as G
from app.services import jobs

HERE = os.path.dirname(__file__)
JA = os.path.join(HERE, "Test Resources", "ja", "context_test.txt")
ZH = os.path.join(HERE, "Test Resources", "zh", "chinese_text_1.txt")


class _Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class _Load:
    share = 0.1

    def sample(self):
        return self.share


class _World:
    """One window's registry and scheduler; `gentle`: a laptop's (one heavy job at a time) or a desktop's."""

    def __init__(self, gentle=False):
        self.registry = jobs.JobRegistry()
        self.clock = _Clock()
        self.lines = []
        self.stages, self.asked = [], []
        self.g = G.Gentle(self.registry, machine=lambda: (gentle, "8 logical CPUs" if gentle else None),
                          load=_Load(), clock=self.clock, log=self.lines.append).attach(watch=False)
        self.g.on_reread(self.stages.append, self.asked.append)

    def later(self, seconds):
        self.clock.now += seconds
        self.g.tick()

    def submit(self, kind, automatic=True, label=None):
        started = []
        job = self.registry.submit(kind, label or kind.title(), start=lambda j: started.append(j),
                                   automatic=automatic)
        return job, started


@pytest.fixture(autouse=True)
def _detached():
    yield
    G._current[0] = None


# --- the indexer first, every other circle waits ------ ------------------------------------------------------ #
@pytest.mark.parametrize("gentle", [False, True])
def test_a_whole_reread_puts_the_indexer_first_and_holds_the_keepers_generate_and_the_other_circles(gentle):
    # why: lib20k as shipped — the keeper's Generate, asked first, read every file on one core for 28+ minutes
    w = _World(gentle=gentle)
    w.g.reread("ja")
    assert G.rereading() == G.FILES and w.stages == [G.FILES]
    w.g.ready()
    w.later(G.SETTLE_S + 1)
    generate, _ = w.submit("generate", label="Generating")
    # YARDSTICK: the grammar step (lib20k's one-time fill, ~4 min) never lengthens the getting-ready screen
    held = {kind: w.submit(kind)[0] for kind in ("replan", "anki-sync", "arrivals-ja", "sentence-corpus", "grammar")}
    assert (generate.state, generate.reason) == (jobs.WAITING, G.REREAD_WAIT), "the keeper's Generate waits"
    for kind, job in held.items():
        assert (job.state, job.reason) == (jobs.WAITING, G.REREAD_WAIT), kind
    indexer, started = w.submit("indexer", label="Indexing")
    assert indexer.state == jobs.RUNNING and started, "the indexer goes first, never behind the held Generate"
    assert G.hold("replan") == G.REREAD_WAIT, "a step outside the registry (順's catch-up) waits too"
    assert G.hold("covers") == G.REREAD_WAIT


def test_the_indexer_is_never_held_for_a_busy_computer_during_the_reread():
    # why: the re-read is the one job running; a busy CPU here is the re-read itself (its pool on every core)
    w = _World(gentle=True)
    w.g.reread("zh")
    w.g.ready()
    w.g.busy = True
    w.later(G.SETTLE_S + 1)
    w.g.busy = True
    indexer, _ = w.submit("indexer")
    assert indexer.state == jobs.RUNNING


def test_after_the_indexer_the_one_generate_goes_alone_then_every_circle_wakes():
    w = _World(gentle=False)
    w.g.reread("ja")
    w.g.ready()
    w.later(1)
    indexer, _ = w.submit("indexer")
    generate, gen_started = w.submit("generate")
    sync, sync_started = w.submit("anki-sync")
    w.later(1)
    indexer.finish(ok=True)
    w.later(1)
    assert G.rereading() == G.LIST and w.stages == [G.FILES, G.LIST]
    assert generate.state == jobs.RUNNING and gen_started, "the warm Generate next"
    assert (sync.state, sync.reason) == (jobs.WAITING, G.REREAD_WAIT), "the rest still waits for the fresh list"
    w.later(1)
    generate.finish(ok=True)
    w.later(1)
    assert G.rereading() is None and w.stages == [G.FILES, G.LIST, None]
    assert sync.state == jobs.RUNNING and sync_started, "every circle wakes once the list is fresh"
    assert any("re-read" in line for line in w.lines), "a Send report says what waited and why"


def test_a_press_is_never_held_by_the_reread():
    # why: every press reacts at once; a pressed Generate meets the indexer at the registry's one token-store resource
    w = _World()
    w.g.reread("ja")
    w.g.ready()
    w.later(1)
    indexer, _ = w.submit("indexer")
    pressed, _ = w.submit("generate", automatic=False)
    assert pressed.state == jobs.WAITING and pressed.reason != G.REREAD_WAIT, "waits for the indexer's store, says so"
    sync, _ = w.submit("anki-sync", automatic=False)
    assert sync.state == jobs.RUNNING, "a sync you asked for runs"


def test_no_indexer_ever_asked_lets_the_hold_go():
    # why: SURASURA_NO_AUTOINDEX, an update staged, a check that found nothing — never a list held forever
    w = _World()
    w.g.reread("ja")
    w.g.ready()
    generate, _ = w.submit("generate")
    w.later(G.REREAD_ASK_MAX_S - 1)
    assert generate.state == jobs.WAITING
    w.later(2)
    assert G.rereading() == G.LIST and generate.state == jobs.RUNNING


def test_no_generate_after_the_indexer_ends_the_reread():
    # why: D29 off (nothing automatic runs): the screen still gives way once the files are read
    w = _World()
    w.g.reread("ja")
    w.g.ready()
    w.later(1)
    indexer, _ = w.submit("indexer")
    w.later(1)
    indexer.finish(ok=False, message="Indexing ended (exit code 1)")
    w.later(1)
    assert G.rereading() == G.LIST
    w.later(G.REREAD_GENERATE_ASK_S + 1)
    assert G.rereading() is None


def test_the_window_closed_mid_reread_lets_go():
    w = _World()
    w.g.reread("ja")
    w.g.close()
    assert G.rereading() is None


def test_without_a_reread_nothing_changes():
    w = _World(gentle=False)
    w.g.ready()
    w.later(1)
    generate, _ = w.submit("generate")
    sync, _ = w.submit("anki-sync")
    assert generate.state == jobs.RUNNING and sync.state == jobs.RUNNING and G.rereading() is None


# --- when: only a whole re-read, never a version-only update ---------------------------------------------------- #
def _store(tmp_path, language, sample):
    """A real token store at a temp path, holding one file's real words, as the indexer leaves it."""
    from app import token_index
    path = str(tmp_path / f"tokens_{language}.db")
    store = token_index.open_store(language, path)
    try:
        with open(sample, encoding="utf-8") as f:
            words = f.read().split()[:5]
        store.set_meta("build_sig", token_index.build_signature(language, script="asis", settings={}))
        store.set_meta("sample", " ".join(words))
    finally:
        store.close()
    return path


@pytest.mark.parametrize("language, sample", [("ja", JA), ("zh", ZH)])
def test_whole_read_needed_only_for_another_schema_or_tokenizer_identity(tmp_path, language, sample):
    from app import token_index
    path = _store(tmp_path, language, sample)
    sig = token_index.build_signature(language, script="asis", settings={})
    assert token_index.whole_read_needed(language, sig, path) is False, "current: a version-only update reads warm"
    assert token_index.whole_read_needed(language, sig + "|other", path) is True, "a new tokenizer identity"
    c = sqlite3.connect(path)
    c.execute(f"PRAGMA user_version = {token_index.SCHEMA_VERSION - 2}")
    c.commit()
    c.close()
    assert token_index.whole_read_needed(language, sig, path) is True, "an older schema: every file again"
    c = sqlite3.connect(path)
    assert c.execute("PRAGMA user_version").fetchone()[0] == token_index.SCHEMA_VERSION - 2, "the check never drops"
    c.close()


def test_whole_read_needed_is_false_with_no_store_or_an_unreadable_one(tmp_path):
    # why: a first install's store is made by setup's own load screen; a damaged file is the store's own heal
    from app import token_index
    assert token_index.whole_read_needed("ja", "sig", str(tmp_path / "none.db")) is False
    bad = tmp_path / "bad.db"
    bad.write_bytes(b"not a database at all " * 50)
    assert token_index.whole_read_needed("ja", "sig", str(bad)) is False


def test_a_store_emptied_by_the_drop_still_needs_its_whole_read(tmp_path):
    # why: a quit mid-re-read (one transaction: nothing kept) or a drop by an earlier open — the next start holds again
    from app import token_index
    path = str(tmp_path / "tokens_ja.db")
    token_index.open_store("ja", path).close()
    assert token_index.whole_read_needed("ja", "sig", path) is True


# --- the re-read takes every core, the learner's setting untouched ------------------------------------------ #
def test_every_core_for_the_reread_alone(monkeypatch):
    from app import token_index
    monkeypatch.setattr("app.settings_manager.load_settings", lambda *a, **k: {"use_every_core": False})
    monkeypatch.delenv(token_index.EVERY_CORE_ENV, raising=False)
    assert token_index.every_core() is False
    monkeypatch.setenv(token_index.EVERY_CORE_ENV, "1")
    assert token_index.every_core() is True


@pytest.mark.parametrize("reread", [True, False])
def test_the_windows_indexer_child_takes_every_core_only_for_the_reread(monkeypatch, reread):
    # why: the pool's width is read in the child (`every_core`), the learner's `use_every_core` never written
    from app import token_index
    from tests.test_services_chores import _make
    monkeypatch.delenv("SURASURA_NO_AUTOINDEX", raising=False)
    monkeypatch.delenv(token_index.EVERY_CORE_ENV, raising=False)
    w = _World()
    if reread:
        w.g.reread("ja")
    w.g.ready()
    chores, registry, popen = _make()
    try:
        chores.index(force=True)
        from tests import services_helpers as h
        assert h.until(lambda: len(popen) == 1, seconds=5)
        assert (popen[0].kw["env"].get(token_index.EVERY_CORE_ENV) == "1") is reread
        popen[0].end(0)
        assert h.until(lambda: not registry.live("indexer"), seconds=5)
    finally:
        chores.close()


# --- a mark made while a Generate ran stays out of its list ---- ------------------------------------------------- #
from tests.test_update_start import generated, _numbers  # noqa: E402,F401  (UPDATE-START's real library, ja + zh)


def _child_store(tmp_path, monkeypatch, language):
    """The token store the Generate child wrote (its own LOCALAPPDATA), read in this process too (conftest points the
    store at a temp of its own: `_isolate_token_store`)."""
    import glob
    root = os.environ["SURASURA_TEST_ROOT"]
    found = glob.glob(os.path.join(root, "**", f"token_store_{language}.db"), recursive=True)
    assert len(found) == 1, found
    monkeypatch.setattr("app.token_index.store_path_for", lambda lang: found[0] if lang == language else
                        str(tmp_path / f"none_{lang}.db"))


def _plan(language):
    from app import analyzer
    from app.path_utils import get_user_file
    return os.path.join(get_user_file("results"), analyzer.PLAN_FILE)


def test_a_mark_made_while_the_generate_ran_is_left_out_of_its_list(generated, tmp_path, monkeypatch):
    # why: as shipped, a ✓ made mid-Generate was older than the plan it landed in: the word showed as new again until
    # the keeper's follow-up Generate (~11 s on lib2k, ~1.5 min on lib20k)
    from app import analyzer, plan_engine, token_index
    from app.services import word_marks
    language = generated
    _child_store(tmp_path, monkeypatch, language)
    plan = _plan(language)
    header = plan_engine.read_header(plan, whole=False)
    kept = token_index.read_meta_text(language, analyzer.MARKS_READ_META)
    signature, _, ns = kept.rpartition("|")
    plan_ns = os.stat(plan).st_mtime_ns
    assert signature == header["run_signature"] and int(ns) < plan_ns, "kept with its run, before its plan landed"
    word = "何か" if language == "ja" else "图书馆"   # (a word this case has not marked already)
    assert word_marks.apply(language, [(word, "known")]).error is None
    known = word_marks.marks_files(language)[0]
    os.utime(known, ns=(int(ns) + 1, int(ns) + 1))           # the mark landed after the run read the marks
    numbers = _numbers(language)
    since = numbers._marks_since(header["run_signature"], plan_ns)
    assert since == int(ns)
    assert word in word_marks.left_out(language, since), "left out of the list the Generate wrote without it"
    assert word_marks.left_out(language, plan_ns) == set(), "the plan's own time (before) found nothing to leave out"
    assert numbers._marks_since("another run's signature", plan_ns) == plan_ns, "another run's time is never used"


# --- Sonic's call 5: a version-only update runs its warm Generate by itself --------------------------------------- #
def test_the_keeper_asks_its_generate_after_a_version_only_update(generated, monkeypatch):
    from app import analyzer
    from app.services import replan_host
    language = generated
    assert replan_host.engine_moved(language) is False, "the list this engine wrote: nothing owed"
    monkeypatch.setattr(analyzer, "ENGINE_REVISION", analyzer.ENGINE_REVISION + 1)     # the update
    assert replan_host.engine_moved(language) is True
    assert replan_host.journey_pending(language) is True, "the keeper's start look asks its one Generate"
    other = "zh" if language == "ja" else "ja"
    assert replan_host.engine_moved(other) is False, "another language's list is never this one's"


def test_an_indexer_that_ends_between_two_looks_still_ends_the_files_stage():
    # why: a small library's re-read takes under a second (one watcher look): never held to REREAD_ASK_MAX_S for it
    w = _World()
    w.g.reread("zh")
    w.g.ready()
    generate, _ = w.submit("generate")
    indexer, _ = w.submit("indexer")
    indexer.finish(ok=True)                       # no look between its start and its end
    w.later(1)
    assert G.rereading() == G.LIST and generate.state == jobs.RUNNING


# --- NEEDS-TRUE: paused in the middle ------------------------------------------------------------------------------- #
class _Paused:
    """ス's pause at the registry, as `Services` holds it: what runs by itself waits at the gate; what runs is stopped."""

    def __init__(self, world):
        self.w, self.on = world, False
        world.registry.gate(lambda kind: "ス is paused" if self.on and kind in ("indexer", "generate") else None,
                            automatic=True, pause=True)

    def pause(self, *jobs_running):
        self.on = True
        for job in jobs_running:
            assert self.w.registry.cancel(job.id)

    def resume(self):
        self.on = False
        self.w.registry.reschedule()


def _reading():
    w = _World()
    p = _Paused(w)
    w.g.reread("ja")
    w.g.ready()
    w.later(1)
    indexer, _ = w.submit("indexer")
    generate, _ = w.submit("generate")
    w.later(1)
    return w, p, indexer, generate


def test_a_read_the_pause_stopped_is_not_the_files_read():
    # why: the pause ends the indexer half-way; the list was then made from half the files, and the screen said
    # *Making your list* while nothing ran
    w, p, indexer, generate = _reading()
    p.pause(indexer)
    w.later(1)
    indexer.finish(ok=True, cancelled=True)
    for _ in range(3):
        w.later(G.REREAD_ASK_MAX_S)
    assert G.rereading() == G.FILES and w.stages == [G.FILES], "it stands for as long as the pause"
    assert w.asked == [], "nothing asked while paused"
    p.resume()
    w.later(1)
    w.later(1)
    assert w.asked == [G.FILES], "its read asked for again, once"
    again, _ = w.submit("indexer")
    assert again.state == jobs.RUNNING and generate.state == jobs.WAITING
    w.later(1)
    again.finish(ok=True)
    w.later(1)
    assert G.rereading() == G.LIST and generate.state == jobs.RUNNING


def test_a_pause_and_its_resume_between_two_looks_still_read_nothing_to_the_end():
    w, p, indexer, generate = _reading()
    p.pause(indexer)
    p.resume()
    w.later(1)
    assert w.asked == [], "(the stopped one still ends)"
    indexer.finish(ok=True, cancelled=True)
    w.later(1)
    assert G.rereading() == G.FILES and generate.state == jobs.WAITING
    w.later(1)
    assert w.asked == [G.FILES], "the resume's own ask found the stopped one still there"


def test_the_list_the_pause_took_back_while_the_files_were_read_is_asked_for_after_them():
    # why: a pause takes the waiting Generate back too; on a battery the next was asked 30 s later, and the screen had
    # said *Your list is up to date* by then
    w, p, indexer, generate = _reading()
    p.pause(indexer, generate)
    indexer.finish(ok=True, cancelled=True)
    w.later(1)
    p.resume()
    again, _ = w.submit("indexer")
    w.later(1)
    again.finish(ok=True)
    w.later(1)
    assert G.rereading() == G.LIST
    w.later(1)
    assert w.asked == [G.LIST]
    w.later(G.REREAD_ASK_MAX_S - 5)
    assert G.rereading() == G.LIST, "waited for"
    w.later(10)
    assert G.rereading() is None, "(the switch off: none comes)"


def test_after_the_resume_no_indexer_asked_still_lets_the_hold_go():
    w, p, indexer, generate = _reading()
    p.pause(indexer)
    indexer.finish(ok=True, cancelled=True)
    w.later(1)
    p.resume()
    w.later(G.REREAD_ASK_MAX_S - 1)
    assert G.rereading() == G.FILES, "as long for the next one as at the start"
    w.later(2)
    assert G.rereading() == G.LIST and generate.state == jobs.RUNNING


def test_paused_from_the_start_the_hold_waits_for_the_resume():
    # why: 3.0.28 to this one with ス paused: after a minute the stage went on though no file was read
    w = _World()
    p = _Paused(w)
    p.on = True
    w.g.reread("ja")
    w.g.ready()
    w.later(3 * G.REREAD_ASK_MAX_S)
    assert G.rereading() == G.FILES


def test_paused_while_the_list_is_made_the_stage_stands_too():
    w, p, indexer, generate = _reading()
    indexer.finish(ok=True)
    w.later(1)
    assert G.rereading() == G.LIST and generate.state == jobs.RUNNING
    p.pause(generate)
    generate.finish(ok=True, cancelled=True)
    w.later(3 * G.REREAD_GENERATE_ASK_S)
    assert G.rereading() == G.LIST
    p.resume()
    w.later(1)
    assert w.asked == [G.LIST], "nobody else asks for the list before the stopped run's rest is over"
    w.later(G.REREAD_GENERATE_ASK_S + 20)
    assert G.rereading() == G.LIST and w.stages == [G.FILES, G.LIST], "never *up to date* before it is made"
    again, _ = w.submit("generate")
    w.later(1)
    again.finish(ok=True)
    w.later(1)
    assert G.rereading() is None


def test_your_own_stop_still_ends_the_stage():
    # (as before: *Stop* on the read drops it, so the screen gives way; only a pause goes on)
    w, _p, indexer, _generate = _reading()
    assert w.registry.cancel(indexer.id)
    indexer.finish(ok=True, cancelled=True)
    w.later(1)
    assert G.rereading() == G.LIST
