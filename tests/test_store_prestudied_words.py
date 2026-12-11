"""PRESTUDY-NEW (3.0.27; tracks/window/work/prestudy-new/SPEC.md §3, §4, §7): the library store keeps, for each
pre-studied episode, the words the learner has gone through and the words waiting for a look.

When he marks an episode pre-studied, the journey sends the words it showed him for it (gone through); each word he
steps onto later is gone through too. Generate's draw finds the words its list has for the episode now that he hasn't
gone through — waiting — and writes them; Connect holds those while *Mine only episodes I've pre-studied* is on. An
episode marked before this shipped (no rows yet) takes its list at the next draw as gone through (Sonic's answer 7).

What a wrong answer would cost a learner: a word he stepped onto that a draw sets waiting again (Connect never makes its
card); a card made for a word he never looked at (the leak this closes); an un-marked episode still holding words; the
words lost on a new PC or a Repair; a store an older build can't open; a draw that holds the library's lock for long.

Every test runs for Japanese and Chinese alike under the per-test SURASURA_TEST_ROOT, on libraries named with real words
from tests/Test Resources/, keyed by real list rows: the Japanese list's (Word, Reading), the Chinese list's words with
an empty Reading (a Chinese list's own; the page shows pinyin there and must send the key as it is).
"""
import csv
import json
import os
import sqlite3
import time

import pytest

from app import library_store as ls
from tests.test_library_store_support import LANGUAGES, library, migrated, roots, schema1_store

RESOURCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Test Resources")


def _keys(language, n=12):
    """`n` distinct (Word, Reading) keys as the language's real lists hold them."""
    if language == "ja":
        with open(os.path.join(RESOURCES, "ja", "expected_output.csv"), encoding="utf-8-sig", newline="") as f:
            rows = [(r["Word"], r["Reading"]) for r in csv.DictReader(f) if r["Word"]]
    else:                   # (the subtitles' list holds 8 words: then the library's list, its keys "Word|Reading")
        with open(os.path.join(RESOURCES, "zh", "frequency_list_subtitles.csv"), encoding="utf-8-sig", newline="") as f:
            rows = [(r["Word"], "") for r in csv.DictReader(f) if r["Word"]]
        with open(os.path.join(RESOURCES, "zh", "word_list", "library_frequency.json"), encoding="utf-8") as f:
            rows += [tuple(k.split("|", 1)) for k in json.load(f)["words"]]
    out = list(dict.fromkeys(rows))[:n]
    assert len(out) == n, "the real list holds enough words"
    return out


def _versions(store):
    meta = store.meta()
    return {k: meta.get(k) for k in ("state_version", "order_version", "pins_version", "availability_version")}


def _marked(language, n=1):
    store = migrated(language)
    eps = store.ids("now")[:n]
    store.set_prestudied(eps, True, "press")
    return store, eps


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_marked_episode_with_no_rows_is_seeded_at_the_draw_and_a_marks_keys_win(language):
    """Answer 7: an episode marked before this shipped has no rows; the draw's seed keeps its list as gone through, so
    no dot and no hold. A second seed (the next draw, a longer list) never overwrites them — nor does a seed after the
    mark's own keys arrived: what he saw wins."""
    store, (ep, other) = _marked(language, 2)
    keys = _keys(language)
    assert store.prestudy_rows() == {}
    assert store.record_prestudy(seed={ep: keys[:8]}) == 8
    assert store.prestudy_rows() == {ep: (frozenset(keys[:8]), frozenset())}
    assert store.prestudy_waiting() == {}
    store.record_prestudy(seed={ep: keys})                        # a later draw: rows exist, the seed passes by
    assert store.prestudy_rows()[ep][0] == frozenset(keys[:8])
    store.add_seen(other, keys[:3])                               # the mark's keys arrive first …
    store.record_prestudy(seed={other: keys})                     # … the draw's seed never adds to them
    assert store.prestudy_rows()[other] == (frozenset(keys[:3]), frozenset())
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_words_joining_wait_and_a_step_turns_each_seen_and_says_it_was_waiting(language):
    """A draw adds the words new since the mark as waiting; Connect's reader lists them in the list's order. A step
    (`add_seen`) turns a waiting word seen and answers it (Connect then mines it); a word stepped onto that wasn't
    waiting is kept seen and answers nothing; a word that left the list is dropped from waiting."""
    store, (ep,) = _marked(language)
    keys = _keys(language)
    store.record_prestudy(seed={ep: keys[:6]})
    store.record_prestudy(add={ep: keys[6:9]})
    assert store.prestudy_waiting() == {ep: keys[6:9]}
    assert store.add_seen(ep, [keys[7], keys[0], keys[10]]) == [keys[7]]
    assert store.prestudy_waiting() == {ep: [keys[6], keys[8]]}
    assert keys[10] in store.prestudy_rows()[ep][0], "a word stepped onto that wasn't waiting is kept seen"
    store.record_prestudy(drop={ep: [keys[8]]})
    assert store.prestudy_waiting() == {ep: [keys[6]]}
    assert store.add_seen(ep, [keys[7]]) == [], "sent twice: nothing waits"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_step_on_a_waiting_word_is_owed_its_top_up_until_connect_settles_it(language):
    """The s2 review's F1: a step turns a waiting word owed — gone through (no dot, never held; a draw neither drops nor
    re-adds it) yet listed for Connect's top-up until it is queued (`settle_owed`), so a busy ledger or another open job
    at the step never loses its card. Owed once however often he steps; an un-marked episode shows none."""
    store, (ep,) = _marked(language)
    keys = _keys(language)
    store.record_prestudy(seed={ep: keys[:3]})
    store.record_prestudy(add={ep: keys[3:6]})
    assert store.add_seen(ep, [keys[3], keys[4]]) == [keys[3], keys[4]]
    assert store.prestudy_owed() == {ep: [keys[3], keys[4]]}
    assert store.prestudy_waiting() == {ep: [keys[5]]}
    seen, waiting = store.prestudy_rows()[ep]
    assert {keys[3], keys[4]} <= seen and waiting == {keys[5]}
    store.record_prestudy(add={ep: [keys[3]]}, drop={ep: [keys[4]]})   # a draw's write from a read before the step
    assert store.prestudy_owed() == {ep: [keys[3], keys[4]]}
    assert store.add_seen(ep, [keys[3]]) == [], "stepped onto again: owed once"
    assert store.settle_owed(ep, [keys[3], keys[0]]) == 1, "only owed rows settle"
    assert store.prestudy_owed() == {ep: [keys[4]]} and keys[3] in store.prestudy_rows()[ep][0]
    assert store.prestudy_owed(ids=[ep + 1]) == {}
    store.set_prestudied([ep], False, "press")
    assert store.prestudy_owed() == {}, "un-marked: nothing owed shows"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_episode_seeded_with_the_empty_key_has_rows_and_nothing_waits_or_is_owed(language):
    """F2: an episode marked with no word of its own is seeded with the draw's empty key — it has rows (the next draw
    adds words that join as waiting, never seeds them), and the key is neither waiting, owed, nor a step's."""
    store, (ep,) = _marked(language)
    assert store.record_prestudy(seed={ep: [("", "")]}) == 1
    assert store.prestudy_rows() == {ep: (frozenset({("", "")}), frozenset())}
    assert store.prestudy_waiting() == {} and store.prestudy_owed() == {}
    store.record_prestudy(seed={ep: _keys(language)[:2]})
    assert store.prestudy_rows()[ep][0] == {("", "")}, "rows already: no seed over them"
    store.record_prestudy(add={ep: _keys(language)[:2]})
    assert store.prestudy_waiting() == {ep: _keys(language)[:2]}
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_step_between_the_draws_read_and_its_write_is_never_undone(language):
    """The race (SPEC §7): the draw reads the rows, he steps onto a waiting word, then the draw writes from its older
    read — dropping that word from waiting and adding it again. The word stays seen: a draw never deletes a seen row
    nor sets one waiting."""
    store, (ep,) = _marked(language)
    keys = _keys(language)
    store.record_prestudy(seed={ep: keys[:4]})
    store.record_prestudy(add={ep: keys[4:6]})
    read = store.prestudy_rows()                                   # the draw's read
    assert store.add_seen(ep, [keys[4]]) == [keys[4]]             # the step lands meanwhile
    seen, waiting = read[ep]
    assert keys[4] in waiting
    store.record_prestudy(add={ep: [keys[4]]}, drop={ep: [keys[4]]})   # the draw's write from its older read
    assert keys[4] in store.prestudy_rows()[ep][0]
    assert store.prestudy_waiting() == {ep: [keys[5]]}
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_only_marked_episodes_count_and_an_un_mark_keeps_the_rows_for_a_re_mark(language):
    """Rows count only while their episode is marked: an un-mark hides its waiting words from Connect, a re-mark shows
    them again (the rows were kept). A draw's write for an episode no longer marked writes nothing."""
    store, (ep, other) = _marked(language, 2)
    keys = _keys(language)
    store.record_prestudy(seed={ep: keys[:3], other: keys[:3]})
    store.record_prestudy(add={ep: keys[3:5]})
    store.set_prestudied([ep], False, "press")
    assert store.prestudy_waiting() == {} and ep not in store.prestudy_rows()
    store.set_prestudied([other], False, "press")
    assert store.record_prestudy(add={other: keys[5:7]}) == 0, "not marked: nothing written"
    store.set_prestudied([ep], True, "press")
    assert store.prestudy_waiting() == {ep: keys[3:5]}
    assert store.prestudy_waiting(ids=[other, ep]) == {ep: keys[3:5]}
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_no_version_moves_a_seed_dirties_the_copy_and_a_step_does_not(language):
    """Bookkeeping (S19): neither write moves a version (no redraw, no re-plan). A seed sets `copy_dirty` (the copy
    carries seen rows); a step doesn't (one a write: the copy takes it at its next write)."""
    store, (ep,) = _marked(language)
    keys = _keys(language)
    versions, dirty = _versions(store), int(store.meta().get("copy_dirty") or 0)
    store.record_prestudy(seed={ep: keys[:4]})
    assert int(store.meta().get("copy_dirty") or 0) == dirty + 1
    store.record_prestudy(add={ep: keys[4:6]})
    store.add_seen(ep, keys[4:5])
    assert int(store.meta().get("copy_dirty") or 0) == dirty + 1
    assert _versions(store) == versions
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_copy_carries_the_seen_rows_never_the_waiting_through_a_rebuild_and_a_repair(language):
    """A new PC (the store rebuilt from its JSON copy) and a Repair read the words he went through; the waiting ones
    stay out of the copy (the next draw makes them again)."""
    store, (ep,) = _marked(language)
    data_dir, user_files_dir = roots(language)
    keys = _keys(language)
    store.record_prestudy(seed={ep: keys[:5]})
    store.record_prestudy(add={ep: keys[5:7]})
    store.add_seen(ep, [keys[9]])
    store.add_seen(ep, [keys[6]])                                   # owed (its top-up not queued yet): carried too
    seen = store.prestudy_rows()[ep][0]
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    db = store.db_path
    store.close()
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(db + suffix):
            os.rename(db + suffix, db + suffix + ".elsewhere")
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    store = ls.open_store(language, data_dir, user_files_dir)
    assert store.prestudy_rows() == {ep: (seen, frozenset())}
    assert store.prestudy_owed() == {ep: [keys[6]]}
    store.close()
    ls.mark_damaged(db, "a test")
    assert ls.maintain(language, data_dir, user_files_dir, repair=True) == ls.EXIT_DONE
    store = ls.open_store(language, data_dir, user_files_dir)
    assert store.prestudy_rows()[ep][0] == seen
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_table_is_in_the_copy_only_with_rows_and_an_older_build_reads_such_a_copy_as_before(language, monkeypatch):
    """master_manifest.json keeps its shape for older builds and every reader (CLAUDE.md §4): a library with nothing
    pre-studied (the table made, no rows) copies byte for byte as before — no `prestudied_words` key. One with rows
    carries them; an older build, which knows only its own table names, rebuilds from that copy as from one without
    them (the content hash never covers the tables), and its next draw seeds the marked episodes (answer 7)."""
    store, (ep,) = _marked(language)
    data_dir, user_files_dir = roots(language)
    path = ls.manifest_path(user_files_dir)

    def copy():
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    assert ls.maintain(language, data_dir, user_files_dir) in (ls.EXIT_DONE, ls.EXIT_NOTHING)
    assert ls.PRESTUDIED_WORDS not in copy()["surasura_library"]["tables"]      # marked, nothing recorded yet
    keys = _keys(language)
    store.record_prestudy(seed={ep: keys[:4]})
    store.record_prestudy(add={ep: keys[4:6]})                                 # waiting: never in the copy
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    doc = copy()
    table = doc["surasura_library"]["tables"][ls.PRESTUDIED_WORDS]
    assert len(table["rows"]) == 4 and all(r[table["fields"].index("waiting")] != 1 for r in table["rows"])
    without = json.loads(json.dumps(doc))
    del without["surasura_library"]["tables"][ls.PRESTUDIED_WORDS]
    assert ls.content_sha(without) == ls.content_sha(doc) == doc["surasura_library"]["content_sha"]
    order = {tier: store.ids(tier) for tier in ("now", "soon", "goal")}
    db = store.db_path
    store.close()
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(db + suffix):
            os.rename(db + suffix, db + suffix + ".elsewhere")
    monkeypatch.setattr(ls, "COPY_WHEN_ROWS", ())                    # an older build: the name isn't one it knows
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    store = ls.open_store(language, data_dir, user_files_dir)
    assert {tier: store.ids(tier) for tier in order} == order
    assert store.prestudy_rows() == {}                                # read as a store from before the table
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_removed_episode_put_back_keeps_its_words_and_a_reset_empties_them(language):
    """Remove leaves the rows (readers join items: a removed episode holds nothing); Put back keeps the id, so they
    count again. A fresh library (*Start over*) empties them with its marks."""
    store, (ep,) = _marked(language)
    keys = _keys(language)
    store.record_prestudy(seed={ep: keys[:3]})
    store.record_prestudy(add={ep: keys[3:4]})
    store.remove([ep])
    assert store.prestudy_waiting() == {}
    trash = store.conn.execute("SELECT id FROM trash WHERE item_id = ? AND restored_at IS NULL", (ep,)).fetchone()[0]
    store.restore([trash])
    assert store.prestudy_waiting() == {ep: keys[3:4]}
    assert ls.PRESTUDIED_WORDS in ls.RESET_TABLES
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_2x_store_upgraded_by_the_helper_keeps_words_and_reads_none_before(language):
    """A 2.5–2.7 store (schema 1): before anything wrote the table the readers answer nothing (never raise); after the
    helper's upgrade, a mark's words are kept and read (SPOILER-SAFE's 12-09 red: an added make inside a 2.x upgrade)."""
    _d, _u, doc = library(language, shows=2, episodes=3)
    data_dir, user_files_dir, db = schema1_store(language, doc)
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    store = ls.open_store(language, data_dir, user_files_dir)
    try:
        ep = store.ids("now")[0]
        assert store.prestudy_waiting() == {} and store.prestudy_rows() == {}
        store.set_prestudied([ep], True, "press")
        keys = _keys(language)
        assert store.add_seen(ep, keys[:2]) == []
        store.record_prestudy(add={ep: keys[2:3]})
        assert store.prestudy_waiting() == {ep: keys[2:3]}
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_empty_and_unknown_input_writes_nothing(language):
    """No keys, a key with no word, an id the library doesn't hold (a reset meanwhile): nothing written, no error."""
    store, (ep,) = _marked(language)
    assert store.add_seen(ep, []) == [] and store.add_seen(ep, [("", "")]) == []
    assert store.add_seen(10 ** 9, _keys(language)[:2]) == []
    assert store.record_prestudy() == 0 and store.record_prestudy(add={ep: []}) == 0
    assert store.prestudy_rows() == {}
    store.close()


def test_the_waiting_read_takes_the_partial_index():
    """S1's plan: Connect's and the door's read of the waiting words walks the partial index, never the table."""
    store, (ep,) = _marked("ja")
    store.record_prestudy(seed={ep: _keys("ja")[:2]})
    plan = " ".join(str(r) for r in store.conn.execute(
        "EXPLAIN QUERY PLAN SELECT p.item_id, p.word, p.reading FROM prestudied_words p JOIN items i ON i.id = "
        "p.item_id WHERE p.waiting = 1 AND i.prestudied_at IS NOT NULL ORDER BY p.item_id, p.rowid"))
    assert "prestudied_words_waiting" in plan, plan
    plan = " ".join(str(r) for r in store.conn.execute(
        "EXPLAIN QUERY PLAN SELECT p.item_id, p.word, p.reading FROM prestudied_words p JOIN items i ON i.id = "
        "p.item_id WHERE p.waiting = 2 AND i.prestudied_at IS NOT NULL ORDER BY p.item_id, p.rowid"))
    assert "prestudied_words_owed" in plan, plan                   # the owed read at every Connect look: its own
    store.close()


def test_a_years_rows_read_well_inside_the_draws_budget():
    """S1/S2's scale: 1.5×10⁵ rows gone through (a year's worst, SPEC §8) over 5,000 marked episodes read in one go
    — the draw's added read. The budget is 0.25 s; the bound here is 4× it (a shared test machine)."""
    store = migrated("ja")
    eps = store.ids("now")
    keys = _keys("ja")
    store.set_prestudied(eps, True, "press")
    conn = sqlite3.connect(store.db_path)
    conn.execute(ls.PRESTUDIED_WORDS_SQL[0])
    rows = [(eps[n % len(eps)], f"{keys[n % len(keys)][0]}{n}", keys[n % len(keys)][1], 0) for n in range(150_000)]
    conn.executemany("INSERT INTO prestudied_words VALUES (?, ?, ?, ?)", rows)
    conn.commit()
    conn.close()
    start = time.perf_counter()
    got = store.prestudy_rows()
    took = time.perf_counter() - start
    assert sum(len(s) for s, _w in got.values()) == 150_000
    assert took <= 1.0, took
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_feeds_count_is_the_waiting_words_of_each_marked_episode_alone(language):
    """The window's lit core reads `prestudy_counts` with its feed: how many words wait in each marked episode — never
    a word gone through or owed (stepped onto), never an episode un-marked since, and nothing at all on a store whose
    episodes have no rows."""
    store, (a, b) = _marked(language, 2)
    keys = _keys(language)
    assert store.prestudy_counts() == {}
    store.record_prestudy(seed={a: keys[:2], b: keys[:2]})
    store.record_prestudy(add={a: keys[2:5], b: keys[5:6]})
    assert store.prestudy_counts() == {a: 3, b: 1}
    store.add_seen(a, [keys[2]])                                    # stepped onto: owed, no longer waiting
    assert store.prestudy_counts() == {a: 2, b: 1}
    store.add_seen(b, [keys[5]])
    assert store.prestudy_counts() == {a: 2}, "every word of b stepped onto: no count, no core"
    store.set_prestudied([a], False, "press")
    assert store.prestudy_counts() == {}, "un-marked: its rows stay, its count doesn't show"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_store_from_before_the_table_reads_nothing_until_the_first_write_makes_it(language):
    """Every learner's store after the update: 3.0.26 made no prestudied_words table, and nothing makes it before the
    first mark's words or a draw's write. Meanwhile Connect's hold, the door's state, the feed's count and a step's owed
    read all run — each answers nothing, never an error (a raise there would stop Connect's look or the window's feed).
    The first write makes the table."""
    store, (ep,) = _marked(language)
    db = store.db_path
    store.close()
    conn = sqlite3.connect(db)
    conn.execute("DROP TABLE IF EXISTS prestudied_words")             # as 3.0.26 left it
    conn.commit()
    conn.close()
    store = ls.open_store(language, *roots(language))
    try:
        assert not store._has_table(ls.PRESTUDIED_WORDS), "nothing at the open makes it"
        assert store.prestudy_rows() == {} and store.prestudy_waiting() == {}
        assert store.prestudy_counts() == {} and store.prestudy_owed() == {}
        assert store.prestudy_waiting([ep]) == {} and store.prestudy_owed([ep]) == {}
        keys = _keys(language)
        store.record_prestudy(seed={ep: keys[:1]}, add={ep: keys[1:2]})
        assert store.prestudy_waiting() == {ep: keys[1:2]}, "the first write made it"
    finally:
        store.close()
