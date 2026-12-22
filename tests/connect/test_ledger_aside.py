"""LEDGER-ASIDE: a damaged ledger is set aside and Connect starts again.

What a wrong answer would cost: Connect dead until a file is removed by hand; or, worse, a second card for a word it
carded already, the damaged file lost, or a whole ledger thrown away because it was only busy. Real pages are
overwritten here, found by SQLite's own page map (`rootpage`), never an error raised by hand.
"""
import glob
import os
import sqlite3

import pytest

from app.connect import inbox, ledger_aside, library, runner, swap
from app.connect.ledger import Ledger, path
from tests import connect_helpers as c
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)
from tests.connect.fake_steps import TAG, WORDS, FakeSteps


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


def _steps(tmp_path, **plan):
    return FakeSteps(str(tmp_path), dict({"line": {"ja": [1]}, "queue": {"ja": [1]}}, **plan))


def _run(steps):
    return runner.run({}, ["ja"], steps=steps, sleep=lambda s: None, looks=1)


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
    kept = glob.glob(os.path.join(os.path.dirname(path()), ".trash", "ledger.*.sqlite"))
    assert kept and all(open(k, "rb").read() == damaged for k in kept)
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
        ledger.set_state(job, "mining", picked={"words": []})
        ledger.start_batch(job, 1, "x")
        ledger.end_batch(job, 1, "done")
        ledger.set_state(job, "done")
    _smash("outcomes")
    ledger_aside.heal(["ja"])
    with Ledger() as ledger:
        now = ledger.job_by_id(job)
        assert now["state"] == "mining" and ledger.batches(job)[-1]["state"] == "running", "read back by its tag first"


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
            assert open(path(), "rb").read() == before
            assert glob.glob(os.path.join(os.path.dirname(path()), ".trash", "*")) == []
    assert ledger_aside.heal(["ja"])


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
