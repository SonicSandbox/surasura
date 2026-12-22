"""LEDGER-ASIDE: a damaged ledger is set aside and Connect starts again.

What a wrong answer would cost: Connect dead until a file is removed by hand; or, worse, a second card for a word it
carded already, the damaged file lost, or a whole ledger thrown away because it was only busy. Real pages are
overwritten here, found by SQLite's own page map (`rootpage`), never an error raised by hand.
"""
import datetime
import glob
import json
import os
import shutil
import sqlite3
import subprocess
import sys

import pytest

from app.connect import inbox, ledger_aside, level, library, runner, swap, swap_queue
from app.connect.ledger import SCHEMA, Ledger, TooNew, path
from tests import cli_helpers as h
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)
from tests.connect.fake_steps import TAG, WORDS, FakeSteps


@pytest.fixture(autouse=True)
def _a_run_of_its_own(monkeypatch):
    monkeypatch.setattr(ledger_aside, "READ_AT", {})        # (a process is one Connect; the tests share one)


def _smash(table):
    """The root page of `table` overwritten on the disk, everything else as it was."""
    conn = sqlite3.connect(path())
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    size = conn.execute("PRAGMA page_size").fetchone()[0]
    root = conn.execute("SELECT rootpage FROM sqlite_master WHERE name = ?", (table,)).fetchone()[0]
    conn.close()
    with open(path(), "r+b") as f:
        f.seek((root - 1) * size)
        f.write(b"\x5a" * size)


def _header():
    with open(path(), "r+b") as f:
        f.write(b"\0" * 4096)


def _jobs():
    with Ledger() as ledger:
        return [(j["item_id"], j["state"]) for j in ledger.jobs()]


def _steps(tmp_path, **plan):
    return FakeSteps(str(tmp_path), dict({"line": {"ja": [1]}, "queue": {"ja": [1]}}, **plan))


def _run(steps):
    return runner.run({}, ["ja"], steps=steps, sleep=lambda s: None, looks=1)


def _kept(ext="sqlite"):
    return glob.glob(os.path.join(os.path.dirname(path()), ".trash", f"ledger.*.{ext}"))


def _connect_folder():
    return sorted(f for f in os.listdir(os.path.dirname(path())) if f != ".trash" and not f.endswith(("-wal", "-shm")))


def _says(lang="ja"):
    with Ledger() as ledger:
        return [n["say"] for n in ledger.needs(lang) if n["kind"] == ledger_aside.KIND]


@pytest.mark.parametrize("table", ["jobs", "outcomes", "meta", "swaps", "header"])
def test_a_damaged_ledger_is_kept_byte_for_byte_and_the_next_start_works(tmp_path, table):
    _run(_steps(tmp_path))
    with Ledger() as ledger:
        swap.ensure(ledger)
    _header() if table == "header" else _smash(table)
    with open(path(), "rb") as f:
        damaged = f.read()
    got = ledger_aside.heal(["ja"])
    assert got and ledger_aside.wrong(full=True) is None
    assert [open(k, "rb").read() for k in _kept()] == [damaged]
    assert len(_says()) == 1 and _says()[0].startswith(ledger_aside.SAY)
    assert ledger_aside.heal(["ja"]) is None, "once: the new ledger is whole"
    assert len(_says()) == 1


def test_only_the_history_lost_a_job_cut_mid_batch_makes_no_second_card(tmp_path):
    steps = _steps(tmp_path, kill="mid-batch:2")            # two cards in Anki, nothing recorded of them
    with pytest.raises(SystemExit):
        _run(steps)
    assert len(steps.anki.words()) == 2
    _smash("outcomes")
    assert ledger_aside.heal(["ja"])["lost"] == ["batches", "outcomes"]
    steps.plan["kill"] = None
    _run(steps)
    assert sorted(steps.anki.words()) == sorted(w for w, _r in WORDS[1]), "each word once"
    with Ledger() as ledger:
        assert ledger.jobs("ja")[0]["state"] == "done"
        assert sum(o["outcome"] == "made" for o in ledger.outcomes(ledger.jobs("ja")[0]["id"])) == 3


def test_a_swap_whose_card_was_made_is_not_made_again_once_its_record_is_lost(tmp_path):
    with Ledger() as ledger:
        swap.ensure(ledger)
        with ledger.transaction():
            job = ledger.queue_swap("ja", 1, "気配", "ケハイ", "2026-12-20T10:00:00Z", store_id="store-1")
        ledger.conn.execute("INSERT INTO swaps (language, word, reading, by, state, at, updated_at, job_id) VALUES ('ja', "
                            "'気配', 'ケハイ', 'journey', 'queued', '2026-12-20T10:00:00Z', '2026-12-20T10:00:00Z', ?)", (job,))
        picked = {"words": [{"word": "気配", "reading": "ケハイ", "line_start": 93.1, "line_text": "気配がする"}],
                  "profile": "p1"}
        ledger.set_state(job, "mining", picked=picked)
        ledger.start_batch(job, 1, "x")
        ledger.end_batch(job, 1, "done")
        ledger.set_state(job, "done")
    _smash("outcomes")
    ledger_aside.heal(["ja"])
    with Ledger() as ledger:
        now = ledger.job_by_id(job)
        assert now["state"] == "mining" and ledger.batches(job)[-1]["state"] == "running", "read back by its tag first"
    # ... and on to its end: the card found in Anki, no other made, the swap done with it
    steps = _steps(tmp_path, line={"ja": []}, queue={}, words={"1": [("気配", "ケハイ")]})
    note = steps.anki.add("気配", TAG + now["tag"])
    with Ledger() as ledger:
        ledger.set_state(job, "mining", picked=picked)
    _run(steps)
    assert steps.anki.words() == ["気配"] and not [e for e in steps.log if e[0] == "mine"]
    with Ledger() as ledger:
        row = swap._rows(ledger, "1 = 1")[0]
        assert ledger.job_by_id(job)["state"] == "done"
        swap._finish(ledger, "ja", row, {"made": 0, "waits": 0, "dropped": 0})
        row = swap._rows(ledger, "1 = 1")[0]
        assert (row["state"], row["new_note"]) == ("made", note)


class _Anki:
    def __init__(self, notes):
        self.all, self.asked = notes, 0

    def find_notes(self, query):
        self.asked += 1
        assert "surasura::connect::" in query
        return list(self.all)

    def notes(self, ids):
        return [{"noteId": n, "word": self.all[n]} for n in ids]


@pytest.mark.parametrize("anki, held, state", [
    ({1_798_000_000_000: "気配"}, True, "made"),            # made after the press: it is this ask's card
    ({1_700_000_000_000: "気配"}, False, "asked"),          # the old card, made long before the press
    ({1_798_000_000_000: "約束"}, False, "asked"),          # another word's
    (None, True, "asked")])                                 # Anki closed: not started, looked at again
def test_an_ask_from_before_the_damage_looks_for_its_card_first(tmp_path, monkeypatch, anki, held, state):
    monkeypatch.setattr(swap.tidy, "card_word_of", lambda settings, language: lambda info: info["word"])
    with Ledger() as ledger:
        swap.ensure(ledger)
        ledger.conn.execute("INSERT INTO swaps (language, word, by, state, at, updated_at) VALUES ('ja', '気配', 'journey', "
                            "'queued', '2026-12-20T10:00:00Z', '2026-12-20T10:00:00Z')")
    _smash("jobs")
    ledger_aside.heal(["ja"])
    with Ledger() as ledger:
        row = swap._rows(ledger, "1 = 1")[0]
        assert row["state"] == "asked" and row["job_id"] is None, "kept, though the jobs are lost"
        assert swap._made_before(ledger, "ja", row, None if anki is None else _Anki(anki), {"made": 0}) is held
        assert swap._rows(ledger, "1 = 1")[0]["state"] == state


@pytest.mark.parametrize("old, notes, state, why", [
    (900, {1_798_000_000_000: "気配"}, "made", None),       # beside its old card: a swap's own card
    (None, {1_798_000_000_000: "気配"}, "made", swap.CARDED),       # it may be its episode's own card: Undo refuses
    (1_798_000_000_000, {1_798_000_000_000: "気配"}, "asked", None)])       # the card it replaces is never its new one
def test_undo_can_only_delete_a_card_that_is_surely_the_swaps(monkeypatch, old, notes, state, why):
    monkeypatch.setattr(swap.tidy, "card_word_of", lambda settings, language: lambda info: info["word"])
    with Ledger() as ledger:
        swap.ensure(ledger)
        ledger.conn.execute("INSERT INTO swaps (language, word, old_note, by, state, at, updated_at) VALUES ('ja', '気配', ?, "
                            "'journey', 'asked', '2026-12-20T10:00:00Z', '2026-12-20T10:00:00Z')", (old,))
    _smash("jobs")
    ledger_aside.heal(["ja"])
    with Ledger() as ledger:
        swap._made_before(ledger, "ja", swap._rows(ledger, "1 = 1")[0], _Anki(notes), {"made": 0})
        row = swap._rows(ledger, "1 = 1")[0]
        assert (row["state"], row["kind_why"]) == (state, why)
        if why:
            with pytest.raises(swap.tidy.Refused):
                swap.undo(None, ledger, "ja", row["id"])


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_jobs_lost_what_stood_in_line_is_asked_about_never_queued(lang):
    c.library(lang)
    with c.store(lang) as s:
        s.bookkeeping({"mine_line": 2}, copy_carries=True)
        with Ledger() as ledger:
            inbox.consume(s, lang, ledger)
        _header()
        ledger_aside.heal([lang])
        with Ledger() as ledger:
            out = inbox.consume(s, lang, ledger)
            waiting = [i for i in library.mine_line(s) if library.mined_at(s, i) is None
                       and not inbox._waits_for_books(s, i)]
            assert out["queued"] == [] and waiting and out["missed"] == waiting
            assert len(ledger.gaps(lang)) == 1 and ledger.gaps(lang)[0]["id"] > 1000, "never an id answered before"
            assert ledger.asks_from(lang), "an ask used up before the damage is never read as new"
            assert inbox.consume(s, lang, ledger)["missed"] == []


def test_a_busy_a_whole_and_an_absent_ledger_are_left_alone(tmp_path):
    assert ledger_aside.heal(["ja"]) is None and not os.path.exists(path())
    _run(_steps(tmp_path))
    with Ledger() as ledger, ledger.transaction():
        assert ledger_aside.heal(["ja"]) is None
    assert not os.path.isdir(os.path.join(os.path.dirname(path()), ".trash")) and _says() == []


def test_held_open_elsewhere_the_damaged_file_stays_and_no_copy_piles_up(tmp_path, monkeypatch):
    _run(_steps(tmp_path))
    _header()
    monkeypatch.setattr(ledger_aside, "HELD_S", 0.2)
    with open(path(), "rb") as held:                        # (Windows: a file open elsewhere can't be moved)
        before = held.read()
        if os.name == "nt":
            with pytest.raises(OSError):
                ledger_aside.heal(["ja"])
            assert open(path(), "rb").read() == before and _kept() == []
    assert ledger_aside.heal(["ja"]) and len(_kept()) == 1 and _connect_folder() == ["ledger.sqlite"]


def test_a_kill_between_the_two_renames_is_finished_by_the_next_start(tmp_path):
    _run(_steps(tmp_path))
    os.replace(path(), path() + ledger_aside.NEW)
    Ledger().close()                                        # another program's look made an empty one meanwhile
    ledger_aside.heal(["ja"])
    with Ledger() as ledger:
        assert ledger.jobs("ja")[0]["state"] == "done"


def test_damage_under_the_run_ends_it_before_another_card_is_made(tmp_path):
    steps = _steps(tmp_path, line={"ja": [1, 3]}, queue={"ja": [1, 3]})
    steps.plan["on_word"] = lambda n, job: _smash("outcomes") if n == 0 and len(steps.anki.words()) == 0 else None
    with pytest.raises(sqlite3.DatabaseError):
        _run(steps)
    assert not {w for w, _r in WORDS[3]} & set(steps.anki.words())
    assert ledger_aside.heal(["ja"], full=True)
    steps.plan["on_word"] = None
    _run(steps)
    words = steps.anki.words()
    assert len(words) == len(set(words)) == 5 and all(TAG in t for n in steps.anki.notes().values() for t in n["tags"])


# --------------------------------------------------------------------------- #
# surasura-cli connect itself, the way the window starts it
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("args", [("--looks", "1"), ("--consume-only",)], ids=["the loop", "consume-only"])
@pytest.mark.parametrize("damage", ["jobs", "header", "cut short"])
def test_connect_starts_on_a_damaged_ledger_and_says_so_once(args, damage):
    c.library()
    assert h.call("connect", *args)[0] == 0
    with Ledger() as ledger:
        swap.ensure(ledger)
    if damage == "cut short":
        with open(path(), "r+b") as f:
            f.truncate(os.path.getsize(path()) // 2 + 100)
    else:
        _header() if damage == "header" else _smash(damage)
    damaged = open(path(), "rb").read()
    for _start in range(2):
        code, line = h.call("connect", *args)
        assert code == 0, line
    assert [open(k, "rb").read() for k in _kept()] == [damaged] and len(_says()) == 1
    assert not [f for f in _connect_folder() if f.startswith("ledger.sqlite.")]


@pytest.mark.parametrize("args", [("--looks", "1"), ("--consume-only",)], ids=["the loop", "consume-only"])
@pytest.mark.parametrize("table", ["", " FUTURE"], ids=["a damaged page", "a table this SQLite can't read"])
def test_a_newer_surasuras_ledger_is_never_set_aside(args, table):
    # SQLite says *malformed database schema* (its damage code) of a table written in words it doesn't know yet
    c.library()
    with Ledger() as ledger:
        ledger.conn.execute("UPDATE meta SET value = ?", (str(SCHEMA + 1),))
        if table:
            ledger.conn.execute("PRAGMA writable_schema=ON")
            ledger.conn.execute("UPDATE sqlite_master SET sql = sql || ? WHERE name = 'gaps'", (table,))
    if not table:
        _smash("jobs")
    before = open(path(), "rb").read()
    code, line = h.call("connect", *args)
    assert code != 0 and "newer than this Surasura reads" in json.dumps(line, ensure_ascii=False)
    with pytest.raises(TooNew):
        ledger_aside.heal(["ja"], full=True)
    assert open(path(), "rb").read() == before and _kept() == []
    assert not [f for f in _connect_folder() if f.startswith("ledger.sqlite.")]


def test_errors_that_arent_damage_are_never_taken_for_it(tmp_path, monkeypatch):
    # each a real error of SQLite's, not one raised by hand
    errors = []

    def error(do):
        with pytest.raises(sqlite3.Error) as e:
            do()
        errors.append(str(e.value))
        assert not ledger_aside.damaged(e.value), errors[-1]
    _run(_steps(tmp_path))
    held, other = sqlite3.connect(path(), isolation_level=None), sqlite3.connect(path(), timeout=0.05,
                                                                                    isolation_level=None)
    held.execute("BEGIN IMMEDIATE")
    error(lambda: other.execute("BEGIN IMMEDIATE"))
    held.execute("ROLLBACK")
    pages = held.execute("PRAGMA page_count").fetchone()[0]
    held.execute(f"PRAGMA max_page_count={pages}")
    held.execute("CREATE TEMP TABLE t (x)")
    error(lambda: held.execute("CREATE TABLE big AS SELECT zeroblob(9000000) x"))
    held.close(), other.close()
    error(lambda: sqlite3.connect(str(tmp_path)).execute("SELECT 1 FROM jobs"))
    assert ["locked" in errors[0], "full" in errors[1], "unable to open" in errors[2]] == [True] * 3
    only = sqlite3.connect(path(), isolation_level=None)    # the file itself locked, no reader let in
    only.execute("PRAGMA journal_mode=DELETE")
    only.execute("BEGIN EXCLUSIVE")
    monkeypatch.setattr(ledger_aside, "_reader", lambda p: sqlite3.connect(p, timeout=0.05))
    assert ledger_aside.wrong() is None and ledger_aside.heal(["ja"]) is None
    only.close()
    assert _kept() == []


@pytest.mark.parametrize("what", ["the copy", "the new ledger"])
def test_a_full_disk_leaves_the_damaged_file_where_it_is_and_the_next_start_goes_on(tmp_path, monkeypatch, what):
    _run(_steps(tmp_path))
    _smash("outcomes")
    before = open(path(), "rb").read()
    with monkeypatch.context() as m:
        if what == "the copy":
            m.setattr(shutil, "copyfile", lambda a, b: (_ for _ in ()).throw(OSError(28, "No space left on device")))
        else:
            real = Ledger._set_up
            m.setattr(Ledger, "_set_up", lambda self: (real(self), self.conn.execute("PRAGMA max_page_count=1")))
            m.setattr(ledger_aside, "_read_back_all", lambda conn: conn.execute(
                "CREATE TABLE big AS SELECT zeroblob(9000000) x"))
        with pytest.raises((OSError, sqlite3.OperationalError)) as e:
            ledger_aside.heal(["ja"])
    assert "space" in str(e.value) or "full" in str(e.value)
    assert open(path(), "rb").read() == before and _kept() == [] and not os.path.exists(path() + ledger_aside.READ)
    assert ledger_aside.heal(["ja"])["lost"] == ["batches", "outcomes"] and _jobs() == [(1, "done")]


# --------------------------------------------------------------------------- #
# Killed between any two steps; a press meanwhile
# --------------------------------------------------------------------------- #
CHILD = """
import os, shutil, sys
last, seen = int(sys.argv[1]), [0]
def dies(module, name):
    real = getattr(module, name)
    def step(*args, **more):
        if "ledger" in str(args[0]):
            seen[0] += 1
            if seen[0] == last:
                os._exit(9)
        return real(*args, **more)
    setattr(module, name, step)
from app.connect import ledger_aside
for one in ((shutil, "copyfile"), (os, "rename"), (os, "replace"), (os, "remove")):
    dies(*one)
print(ledger_aside.heal(["ja"])["lost"], seen[0])
"""


def test_killed_between_any_two_steps_nothing_is_lost(tmp_path):
    _run(_steps(tmp_path))
    with Ledger() as ledger:                    # its newest row only in the -wal, as a killed Connect leaves it
        swap.ensure(ledger)
        ledger.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        ledger.conn.execute("PRAGMA wal_autocheckpoint=0")
        ledger.queue("ja", 7, "user", None)
        for ext in ("", "-wal"):
            shutil.copyfile(path() + ext, str(tmp_path / f"was{ext}"))
    _smash("outcomes")
    shutil.copyfile(path(), str(tmp_path / "smashed"))
    root = sqlite3.connect(str(tmp_path / "was")).execute(
        "SELECT rootpage FROM sqlite_master WHERE name = 'outcomes'").fetchone()[0]
    with open(str(tmp_path / "was"), "r+b") as f:
        f.seek((root - 1) * 4096)
        f.write(b"\x5a" * 4096)
    damaged = {ext: open(str(tmp_path / f"was{ext}"), "rb").read() for ext in ("", "-wal")}
    assert len(damaged["-wal"]) > 4096
    folder, step, early = os.path.dirname(path()), 0, 0
    while True:
        step += 1
        shutil.rmtree(folder)
        os.makedirs(folder)
        for ext, data in damaged.items():
            with open(path() + ext, "wb") as f:
                f.write(data)
        child = subprocess.run([sys.executable, "-c", CHILD, str(step)], cwd=h.PROJECT_ROOT, env=h.child_env(),
                               capture_output=True, text=True, timeout=60)
        assert child.returncode in (0, 9), child.stderr
        for ext, data in damaged.items():       # at this very moment: in its place or in the trash, every byte of it
            places = [path() + ext] + _kept("sqlite" + ext)
            assert any(os.path.exists(p) and open(p, "rb").read() == data for p in places), (step, ext)
        pressed = False
        try:                                    # the window is the first to open it: a press
            with Ledger() as ledger:
                ledger.conn.execute("INSERT INTO swaps (language, word, by, state, at, updated_at) VALUES ('ja', '約束', "
                                    "'journey', 'asked', '2026-12-22T10:00:00Z', '2026-12-22T10:00:00Z')")
                pressed = True
        except sqlite3.DatabaseError as e:
            assert ledger_aside.damaged(e)
        early += not _kept()
        ledger_aside.heal(["ja"])
        assert ledger_aside.wrong(full=True) is None and _jobs() == [(1, "done"), (7, "queued")], step
        with Ledger() as ledger:
            assert len(swap._rows(ledger, "word = '約束'")) == int(pressed), step
        assert len(_kept()) == 1 and _connect_folder() == ["ledger.sqlite"], (step, _connect_folder())
        if child.returncode == 0:
            break
    assert early >= 2 and step - early >= 4, "killed both before and after the damaged file's move"


def test_a_press_the_window_writes_while_the_damaged_ledger_is_read_is_carried_over(tmp_path, monkeypatch):
    _run(_steps(tmp_path))
    with Ledger() as ledger:
        swap.ensure(ledger)
    _smash("outcomes")
    real, reads = ledger_aside._read_out, []

    def read(copy):
        out = real(copy)
        if not reads:
            conn = sqlite3.connect(path())
            conn.execute("INSERT INTO swaps (language, word, by, state, at, updated_at) VALUES ('ja', '気配', 'journey', "
                         "'asked', '2026-12-22T10:00:00Z', '2026-12-22T10:00:00Z')")
            conn.commit()
            conn.close()
        reads.append(1)
        return out
    monkeypatch.setattr(ledger_aside, "_read_out", read)
    assert ledger_aside.heal(["ja"]) and len(reads) == 2
    with Ledger() as ledger:
        assert [r["word"] for r in swap._rows(ledger, "1 = 1")] == ["気配"]


# --------------------------------------------------------------------------- #
# What is lost, and what that may never bring back
# --------------------------------------------------------------------------- #
def test_a_bad_page_of_an_index_loses_nothing_and_says_nothing(tmp_path):
    _run(_steps(tmp_path))
    with Ledger() as ledger:
        ledger.conn.execute("INSERT INTO outcomes (job_id, word, reading, outcome, attempt, note_id) VALUES (1, '約束', "
                            "'ヤクソク', 'made', 1, 77)")
    _smash("outcomes_note")
    got = ledger_aside.heal(["ja"])
    assert got["lost"] == [] and _says() == [] and _jobs() == [(1, "done")]
    with Ledger() as ledger:
        assert len(ledger.outcomes(1)) == 4 and ledger_aside.wrong(full=True) is None


def test_the_recorded_list_lost_no_word_of_a_mined_episode_reads_as_newly_listed(tmp_path):
    _run(_steps(tmp_path))
    with Ledger() as ledger, ledger.transaction():
        ledger.record_list("ja", "run-1", {("気配", "ケハイ"), ("約束", "ヤクソク")})
    _smash("listed")
    assert ledger_aside.heal(["ja"])["lost"] == ["listed"]
    with Ledger() as ledger:
        got = level.check(None, "ja", {("気配", "ケハイ"), ("約束", "ヤクソク")}, "run-2", {}, ledger=ledger)
        assert got["first"] and got["queued"] == [] and _jobs() == [(1, "done")]


def test_a_flags_ask_read_again_from_the_queue_looks_for_the_card_it_may_have_made(tmp_path, monkeypatch):
    # its record lost, the queue's entry still says *waiting*: asked again as of now, its card made long before
    monkeypatch.setattr(swap.tidy, "card_word_of", lambda settings, language: lambda info: info["word"])
    monkeypatch.setattr(swap, "states", lambda language: lambda word, reading: None)
    monkeypatch.setattr(swap_queue, "_now", lambda: "2026-12-20T10:00:00")
    os.makedirs(os.path.dirname(path()), exist_ok=True)
    entry = swap_queue.add("ja", "気配", 9000, 900, "sync-1")
    with Ledger() as ledger:
        swap.ensure(ledger)
    _smash("swaps")
    ledger_aside.heal(["ja"])
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: pytest.fail("no second card's line is looked for"))
    with Ledger() as ledger:
        ledger.conn.execute("UPDATE meta SET value = '\"2026-12-21T00:00:00Z\"' WHERE key = 'aside_at'")
        made = 1_797_800_000_000                            # (2026-12-20, after the flag, before the damage)
        swap.look(None, ledger, "ja", store_id="s1", anki=_Anki({made: "気配"}), files=5)
        row = swap._rows(ledger, "1 = 1")[0]
        assert (row["state"], row["new_note"], row["ref"]) == ("made", made, entry["id"])
        assert ledger.jobs("ja") == []
    assert [e["state"] for e in swap_queue.load("ja")] == ["made"]


def test_the_swaps_lost_a_job_that_may_have_made_its_card_is_read_back_one_not_begun_is_let_go(tmp_path):
    with Ledger() as ledger:
        swap.ensure(ledger)
        with ledger.transaction():
            begun = ledger.queue_swap("ja", 1, "気配", "ケハイ", "2026-12-20T10:00:00Z", store_id="store-1")
            waits = ledger.queue_swap("ja", 2, "約束", "ヤクソク", "2026-12-20T10:00:00Z", store_id="store-1")
        ledger.set_state(begun, "mining", attempt=1, picked={"profile": "p1", "words": [
            {"word": "気配", "reading": "ケハイ", "line_start": 93.1, "line_text": "気配がする"}]})
        ledger.start_batch(begun, 1, "x")
        tag = ledger.job_by_id(begun)["tag"]
    _smash("swaps")
    ledger_aside.heal(["ja"])
    assert _says() == [f"{ledger_aside.SAY} {ledger_aside.SAY_SWAPS}"]
    steps = _steps(tmp_path, line={"ja": []}, queue={})
    steps.anki.add("気配", TAG + tag)
    _run(steps)
    with Ledger() as ledger:
        assert [ledger.job_by_id(j)["state"] for j in (begun, waits)] == ["done", "dropped"]
    assert steps.anki.words() == ["気配"]


@pytest.mark.parametrize("refused", [False, True], ids=["ended", "refused"])
def test_the_history_lost_after_a_batch_that_made_nothing_makes_each_card_once(tmp_path, refused):
    steps = _steps(tmp_path, kill="mid-batch:0")            # sent, stopped before its first card
    with pytest.raises(SystemExit):
        _run(steps)
    if refused:
        with Ledger() as ledger:
            ledger.end_batch(1, 1, "refused")
    _smash("batches")
    ledger_aside.heal(["ja"])
    steps.plan["kill"] = None
    _run(steps)
    assert sorted(steps.anki.words()) == sorted(w for w, _r in WORDS[1]) and _jobs() == [(1, "done")]


def test_two_finishing_at_once_never_move_the_new_ledger_to_the_trash(tmp_path, monkeypatch):
    _run(_steps(tmp_path))
    os.replace(path(), path() + ledger_aside.NEW)
    real, turns = ledger_aside._files, []

    def files(p):
        if not turns and p == path():
            turns.append(1)
            ledger_aside.finish(path())                     # the other one, quicker by a moment
        return real(p)
    monkeypatch.setattr(ledger_aside, "_files", files)
    ledger_aside.finish(path())
    assert turns and _kept() == [] and _jobs() == [(1, "done")]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_mine_now_the_damaged_ledger_may_have_read_is_asked_about_one_made_since_is_queued(lang):
    c.library(lang)
    with c.store(lang) as s:
        with Ledger() as ledger:
            inbox.consume(s, lang, ledger)
        old, new = [r[0] for r in s.conn.execute("SELECT id FROM items ORDER BY id LIMIT 2")]
        found = {old: ("2026-12-01T10:00:00.000000Z", None), new: ("2026-12-03T10:00:00.000000Z", None)}
        _header()
        ledger_aside.heal([lang], written=1_796_200_000)    # (2026-12-02)
        with Ledger() as ledger, pytest.MonkeyPatch.context() as m:
            m.setattr(library, "asks", lambda store: found)
            m.setattr(library, "mine_line", lambda store: [])
            m.setattr(inbox, "_waits_for_books", lambda store, item: False)
            m.setattr(inbox, "_catch_up", lambda *a, **k: None)
            out = inbox.consume(s, lang, ledger)
            assert out["queued"] == [new] and out["missed"] == [old]
            assert [g["items"] for g in ledger.gaps(lang)] == [[old]]


def test_damage_under_a_run_an_ask_made_since_its_last_look_is_still_read(tmp_path):
    _run(_steps(tmp_path))
    looked = ledger_aside.READ_AT["ja"]
    _header()
    ledger_aside.heal(["ja"], full=True)
    with Ledger() as ledger:
        assert ledger.asks_from("ja") == datetime.datetime.fromtimestamp(
            int(looked), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S") + ".%06dZ" % int(looked % 1 * 1e6)


def test_an_ask_made_after_the_damaged_ledgers_last_write_is_kept_a_look_moves_nothing(tmp_path):
    _run(_steps(tmp_path))
    _header()
    os.utime(path(), (1_790_000_000, 1_790_000_000))
    ledger_aside.READ_AT.clear()                            # (the next start is a process of its own)
    ledger_aside.wrong()                                    # (a look leaves an empty -wal of its own time)
    assert ledger_aside.last_write() == 1_790_000_000
    ledger_aside.heal(["ja"], written=ledger_aside.last_write())
    with Ledger() as ledger:
        assert ledger.asks_from("ja").startswith("2026-09-21T")
