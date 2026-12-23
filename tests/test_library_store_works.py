"""Works, pieces and search (L3.1 row 3.1.4; the L2.2 pack 05 §5.2–5.3, 06 §6.5, 06 §6.8).

Why these matter: 3.0's window draws one row per title with its cover, and each block of episodes placed together as
one piece. A work is found the same way every time — a record's ids, then its show's title, then the folder below the
tier folder — so a new episode lands in its title and a show split across tier folders stays one title; one AniList or
TMDB id is never two titles (G2.2-6); a match by title alone is asked, never joined. A piece stays one contiguous run of
one title in one tier through every command — a foreign drop splits it, an episode put back beside its own rejoins it,
an undo puts rows back in their pieces. Search folds the title and the query alike: katakana as hiragana, NFKC, case,
and Chinese Traditional as Simplified. Every test runs for Japanese and Chinese, under the per-test SURASURA_TEST_ROOT,
with real words from tests/Test Resources/; the 200k search holds its budget in the timed run (SURASURA_STORE_BENCH=1).
"""

import json
import os
import random
import time

import pytest

from app import library_store as ls
from tests.test_library_store_support import (LANGUAGES, arrivals_off, big_store, migrated, names, pieces_ok, roots,
                                              touch)

BENCH = os.environ.get("SURASURA_STORE_BENCH") == "1"


def _work(store, item_id):
    return store.item(item_id)["work_id"]


def _record(key, **more):
    record = {"schema": 1, "content_key": key, "producer": "hato", "verdict": "timed"}
    record.update(more)
    return record


# --- search_fold --------------------------------------------------------------------------------- #

def test_search_fold_katakana_hiragana_nfkc_case():
    """05 §5.3: one fold for keys and queries — NFKC (half-width and full-width forms), case-folded, katakana as
    hiragana, whitespace runs as one space."""
    fold = ls.search_fold
    assert fold("フリーレン", "ja") == fold("ふりーれん", "ja") == "ふりーれん"
    assert fold("ﾌﾘｰﾚﾝ", "ja") == "ふりーれん", "half-width katakana"
    assert fold("ＦＲＩＥＲＥＮ", "ja") == fold("Frieren", "ja") == "frieren"
    assert fold("  葬送の   フリーレン\t第2期 ", "ja") == "葬送の ふりーれん 第2期"
    assert fold("", "ja") == "" and fold(None, "ja") == ""


def test_search_fold_zh_traditional_simplified():
    """06 §6.8: a Chinese title and query are read as Simplified (app/zh_script's tables, no new data), so a
    Traditional query finds a Simplified title and back; a Japanese fold never converts."""
    fold = ls.search_fold
    assert fold("學習中文", "zh") == fold("学习中文", "zh") == "学习中文"
    assert fold("臺灣新聞", "zh") == fold("台湾新闻", "zh")
    assert fold("學習", "ja") == "學習"


# --- works: the find order ------------------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_add_and_sync_find_the_work_by_folder(language):
    """05 §5.3 (3)–(4): a new episode — by Add or by the disk sync — joins the title of its folder, wherever that title's
    other episodes sit (another tier folder too); a new folder is a new title, a loose file a title of its own, named by
    the show its file name reads as (SRC-11: here the name less its extension)."""
    store = migrated(language, shows=2, episodes=3)
    data_dir, _u = roots(language)
    w = names(language)
    show = next(i for i in store.ids("goal") if store.item(i)["parent_folder"])
    folder = store.item(show)["rel_path"].split("/", 1)[1].rsplit("/", 1)[0]       # the folder below GoalContent
    added = store.insert([touch(data_dir, f"HighPriority/{folder}/{w[70]}_第09話.srt")], "now").added[0]
    assert _work(store, added) == _work(store, show), "the same folder below another tier folder: one title"
    touch(data_dir, f"GoalContent/{folder}/{w[71]}_第10話.srt")
    synced = store.sync_disk()["added"][0]
    assert _work(store, synced) == _work(store, show)
    fresh = store.insert([touch(data_dir, f"LowPriority/{w[72]}/{w[73]}.srt")], "soon").added[0]
    loose = store.insert([touch(data_dir, f"LowPriority/{w[74]}.srt")], "soon").added[0]
    assert len({_work(store, i) for i in (show, fresh, loose)}) == 3
    titles = dict(store.conn.execute("SELECT id, title FROM works"))
    assert titles[_work(store, fresh)] == w[72] and titles[_work(store, loose)] == w[74]
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_register_finds_the_work_by_record_then_show_then_folder(language):
    """05 §5.3 (1)–(4), `register` only for (1)–(2): a drop whose record names an AniList id joins the title holding it
    (wherever its file sits); one naming only a show joins the title by that name (folded); else its folder decides; a
    loose drop with a show starts a title named by it. The record's ids and show title fill the work."""
    store = migrated(language, shows=2, episodes=3)
    data_dir, _u = roots(language)
    w = names(language)
    show = next(i for i in store.ids("now") if store.item(i)["parent_folder"])
    work = _work(store, show)
    store.register(os.path.join(data_dir, store.item(show)["rel_path"]),
                   _record("k0", anilist_id=154587, show={"title": "Sousou no Frieren", "episode": 1}))
    row = store.conn.execute("SELECT anilist_id, titles FROM works WHERE id = ?", (work,)).fetchone()
    assert row[0] == 154587 and "Sousou no Frieren" in json.loads(row[1]), "the record fills its work"
    by_id = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[75]}.srt"), _record("k1", anilist_id=154587))
    assert _work(store, by_id.added[0]) == work, "(1) the id"
    by_show = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[76]}.srt"),
                             _record("k2", show={"title": "SOUSOU NO FRIEREN", "episode": 2}))
    assert _work(store, by_show.added[0]) == work, "(2) the show's title, folded"
    folder = store.item(show)["rel_path"].rsplit("/", 1)[0]
    by_folder = store.register(touch(data_dir, f"{folder}/{w[77]}.srt"), _record("k3"))
    assert _work(store, by_folder.added[0]) == work, "(3) the folder"
    new = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[78]}.srt"),
                         _record("k4", show={"title": w[79], "episode": 1}))
    assert dict(store.conn.execute("SELECT id, title FROM works"))[_work(store, new.added[0])] == w[79], \
        "(4) a loose drop: a title named by its show"
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_record_never_renames_a_users_work(language):
    """03 §3.3 #2: a title the user renamed (`title_by_user`) is never renamed by a record — its ids and other titles
    are added, its name stays; nor is a user's media type overwritten by hato's (06 §6.6)."""
    store = migrated(language)
    data_dir, _u = roots(language)
    w = names(language)
    show = next(i for i in store.ids("now") if store.item(i)["parent_folder"])
    work = _work(store, show)
    store.rename_work(work, w[80])
    with store._writing():
        store.conn.execute("UPDATE works SET media_type = 'drama', media_type_by = 'user' WHERE id = ?", (work,))
    store.register(os.path.join(data_dir, store.item(show)["rel_path"]),
                   _record("k5", tmdb_id="tv:209867", media_type="anime", show={"title": "Some Show", "episode": 3}))
    row = store.conn.execute("SELECT title, title_by_user, titles, tmdb_id, media_type, media_type_by FROM works "
                             "WHERE id = ?", (work,)).fetchone()
    assert row[0] == w[80] and row[1] == 1 and "Some Show" in json.loads(row[2]) and row[3] == "tv:209867"
    assert (row[4], row[5]) == ("drama", "user")
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_second_title_with_the_same_id_merges_into_the_first(language):
    """G2.2-6 ("one title, never two"): a record that would give a second work an AniList id another work holds makes
    them one title — the lower id kept — and an undo of the merge-by-hand puts both back."""
    store = migrated(language, shows=2, episodes=2)
    data_dir, _u = roots(language)
    shows = [i for i in store.ids("soon") if store.item(i)["parent_folder"]]
    a, b = shows[0], next(i for i in shows if _work(store, i) != _work(store, shows[0]))
    wa, wb = _work(store, a), _work(store, b)
    store.register(os.path.join(data_dir, store.item(a)["rel_path"]), _record("ka", anilist_id=21))
    store.register(os.path.join(data_dir, store.item(b)["rel_path"]), _record("kb", anilist_id=21))
    keep = min(wa, wb)
    assert _work(store, a) == _work(store, b) == keep
    assert store.conn.execute("SELECT COUNT(*) FROM works WHERE anilist_id = 21").fetchone()[0] == 1
    assert not store.conn.execute("SELECT 1 FROM works WHERE id = ?", (max(wa, wb),)).fetchone()
    assert ("work", max(wa, wb)) in [tuple(r) for r in store.conn.execute("SELECT kind, id FROM gone")]
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("block", [150, 250])
def test_a_large_foreign_drop_splits_the_run_it_lands_in(language, block):
    """05 §5.2 rule 5 for a block: dropped inside a title's run, the run splits there — whether the piece is checked gap
    by gap (150 rows land inside a 12-episode run: wider than the one look at its span) or from the tier's order a big
    move reads once (250 rows)."""
    store = big_store(language, 2000)
    soon = store.ids("soon")
    piece_of = lambda i: store.item(i)["piece_id"]                 # noqa: E731
    a = next(i for n, i in enumerate(soon[:-1]) if piece_of(i) is not None and piece_of(soon[n + 1]) == piece_of(i))
    b = soon[soon.index(a) + 1]
    store.move(store.ids("goal")[:block], "soon", after_id=a)
    assert piece_of(a) != piece_of(b)
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_merge_by_a_records_id_keeps_the_users_name_type_and_cover(language):
    """G2.2-6 with G4 (L3.1's intent review #1): a record whose id another title holds makes the two one title, the
    lower id kept — and what the user chose on the merged-away title (its name, *What is it?*, a locked cover) is what
    the title shows; the kept title's own name stays among its other titles, so search still finds it."""
    store = migrated(language, shows=2, episodes=2)
    data_dir, _u = roots(language)
    w = names(language)
    shows = [i for i in store.ids("soon") if store.item(i)["parent_folder"]]
    pair = {_work(store, i): i for i in shows}
    low, high = sorted(pair)[:2]
    store.register(os.path.join(data_dir, store.item(pair[low])["rel_path"]), _record("u1", anilist_id=31,
                                                                                      media_type="anime"))
    store.set_cover(low, "anilist", ref="31", path="cache:31.jpg")
    old_name = store._work_row(low)["title"]
    store.rename_work(high, w[90])
    store.set_media_type([high], "drama")
    store.set_cover(high, "user", path="user:mine.jpg", locked=True)
    store.register(os.path.join(data_dir, store.item(pair[high])["rel_path"]), _record("u2", anilist_id=31))
    assert _work(store, pair[high]) == low
    row = store._work_row(low)
    assert (row["title"], row["title_by_user"]) == (w[90], 1), "the user's name"
    assert store.media_type(low) == ("drama", "user")
    assert (row["cover_source"], row["cover_path"], row["cover_locked"]) == ("user", "user:mine.jpg", 1)
    assert old_name in json.loads(row["titles"]) and w[90] not in json.loads(row["titles"])
    assert low in store.search(old_name)[0], "the kept name still finds it"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_title_only_match_is_asked_never_joined(language):
    """05 §5.3: two titles that share only a name (no id says they're one) are never joined by Add or the sync: they
    are listed as *Same title?* until the user answers — *Join* (`merge_works`) or *Keep apart* (`keep_apart`)."""
    store = migrated(language, shows=1, episodes=2)
    data_dir, _u = roots(language)
    w = names(language)
    one = store.insert([touch(data_dir, f"HighPriority/{w[81]}/{w[82]}.srt")], "now").added[0]
    two = store.insert([touch(data_dir, f"GoalContent/Extra/{w[81]}/{w[83]}.srt")], "goal").added[0]
    store.rename_work(_work(store, two), w[81])
    assert _work(store, one) != _work(store, two), "never joined by a name alone"
    assert sorted([_work(store, one), _work(store, two)]) in store.same_titles()
    assert store.keep_apart([_work(store, one), _work(store, two)])
    assert store.same_titles() == []
    store.close()


# --- works: the user's corrections ----------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_rename_merge_and_split_works_and_undo_each(language):
    """04 §4.2: `rename_work` keeps the old name among the other titles (search still finds it); `merge_works` moves the
    others' items and ids to the kept title; `split_work` makes a new title of some items and splits their pieces where
    the title changes. Each undoes by the value check."""
    store = migrated(language, shows=2, episodes=4)
    w = names(language)
    shows = [i for i in store.ids("goal") if store.item(i)["parent_folder"]]
    a = shows[0]
    wa = _work(store, a)
    b = next(i for i in shows if _work(store, i) != wa)
    wb = _work(store, b)
    old = dict(store.conn.execute("SELECT id, title FROM works"))[wa]
    renamed = store.rename_work(wa, w[84])
    assert store.search(old)[0] == [wa] and store.search(w[84])[0] == [wa]
    store.undo(renamed)
    assert dict(store.conn.execute("SELECT id, title FROM works"))[wa] == old
    members_b = [i for i in store.ids("goal") if _work(store, i) == wb]
    merged = store.merge_works(wa, [wb])
    assert all(_work(store, i) == wa for i in members_b) and pieces_ok(store) is None
    store.undo(merged)
    assert all(_work(store, i) == wb for i in members_b)
    assert store.conn.execute("SELECT title FROM works WHERE id = ?", (wb,)).fetchone()
    members_a = [i for i in store.ids("goal") if _work(store, i) == wa]
    split = store.split_work(members_a[1:3], w[85])
    new = _work(store, members_a[1])
    assert new not in (wa, wb) and _work(store, members_a[2]) == new and _work(store, members_a[0]) == wa
    assert pieces_ok(store) is None, "the pieces split where the title changes"
    store.undo(split)
    assert all(_work(store, i) == wa for i in members_a)
    assert not store.conn.execute("SELECT 1 FROM works WHERE id = ?", (new,)).fetchone()
    assert pieces_ok(store) is None
    store.close()


# --- pieces ------------------------------------------------------------------------------------------ #

def _piece(store, item_id):
    return store.item(item_id)["piece_id"]


def _members(store, piece):
    return [r[0] for r in store.conn.execute("SELECT id FROM items WHERE piece_id = ? ORDER BY ord, id", (piece,))]


@pytest.mark.parametrize("language", LANGUAGES)
def test_pieces_follow_their_rules(language):
    """05 §5.2: a whole piece moved keeps its id (4); a foreign item dropped inside a piece splits it there (5);
    items moved out start a piece of their own (4) and, put back beside their own, rejoin it; a new episode landing
    beside its show joins its piece (3); an emptied piece row is deleted (7)."""
    store = migrated(language, shows=3, episodes=4)
    data_dir, _u = roots(language)
    goal = store.ids("goal")
    shows = []
    for i in goal:
        p = _piece(store, i)
        if store.item(i)["parent_folder"] and p not in shows:
            shows.append(p)
    p1, p2 = shows[0], shows[1]
    m1, m2 = _members(store, p1), _members(store, p2)
    assert store.move(m1, "goal", after_id=store.ids("goal")[-1]) is not None   # the whole piece to the end
    assert _members(store, p1) == m1, "a whole piece moved keeps its id"
    store.move(m1, "goal")                                      # and back to the top
    loose = next(i for i in goal if not store.item(i)["parent_folder"])
    store.move([loose], "goal", after_id=m2[1])                 # a foreign drop inside p2: split there
    assert _members(store, p2) == m2[:2] and _piece(store, m2[2]) == _piece(store, m2[3]) != p2
    store.move([loose], "goal")                                 # moved away again: the split stays split
    tail = _piece(store, m2[2])
    assert _members(store, tail) == m2[2:]
    store.move([m1[3]], "goal", after_id=store.ids("goal")[-1])  # an episode moved out: a piece of its own
    alone = _piece(store, m1[3])
    assert alone != p1 and _members(store, alone) == [m1[3]]
    store.move([m1[3]], "goal", after_id=m1[2])                 # put back beside its own: rejoins
    assert _piece(store, m1[3]) == p1 and not store.conn.execute("SELECT 1 FROM pieces WHERE id = ?", (alone,)).fetchone()
    soon_show = next(i for i in store.ids("soon") if store.item(i)["parent_folder"])
    folder = store.item(soon_show)["rel_path"].rsplit("/", 1)[0]
    last = [i for i in store.ids("soon") if store.item(i)["rel_path"].rsplit("/", 1)[0] == folder][-1]
    new = store.insert([touch(data_dir, f"{folder}/{names(language)[86]}_第05話.srt")], "soon").added[0]
    assert store.ids("soon")[store.ids("soon").index(last) + 1] == new
    assert _piece(store, new) == _piece(store, last), "a new episode after its show's last row joins its piece"
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_join_across_tiers_moves_then_joins_in_one_undo(language):
    """05 §5.2 #6 (W1.2 §8.2: "a join across sections lands where the target part is"): joining a title's piece in
    6+ Months onto its piece in Soon moves its items to just after the target's last, makes one piece, and one undo
    puts both pieces and every row back; a join of two titles' pieces is refused."""
    store = migrated(language, shows=2, episodes=4)
    goal_show = [i for i in store.ids("goal") if store.item(i)["parent_folder"]]
    target = _piece(store, goal_show[0])
    members = _members(store, target)
    store.set_soon_line(len(store.ids("now")))                  # keep the tiers where the test puts them
    store.move(members[2:], "soon")
    away = _piece(store, members[2])
    assert away != target and store.item(members[2])["tier"] == "soon"
    order = {t: store.ids(t) for t in ls.TIERS}
    pieces = {i: _piece(store, i) for i in members}
    change = store.join([away, target])                         # onto the Soon part: the 6+ Months part moves
    assert all(store.item(i)["tier"] == "soon" for i in members)
    assert _members(store, away) == members[2:] + members[:2]
    assert pieces_ok(store) is None
    store.undo(change)
    assert {t: store.ids(t) for t in ls.TIERS} == order
    assert {i: _piece(store, i) for i in members} == pieces
    other = next(i for i in store.ids("goal") if store.item(i)["parent_folder"] and _work(store, i) != _work(store, members[0]))
    with pytest.raises(ValueError):
        store.join([target, _piece(store, other)])
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_P_LF_4_a_title_joined_onto_another_is_one_title_one_piece_and_one_undo_makes_them_two_again(language):
    """P-LF-4 (Sonic's laptop: three folders of one show were three titles, and a drop of one onto another did
    nothing): `join(..., how="titles")` (LM11's one piece rule) merges the others' titles into the first piece's title
    (`merge_works`' body: its name kept, the other's among its other titles) and joins the pieces after the target's
    last, in one command; one undo puts back both titles, every item's title, both pieces and every row's place. A third
    piece of the dragged title elsewhere comes to the kept title but keeps its own piece. A parts join (the default)
    still refuses it."""
    store = migrated(language, shows=2, episodes=4)
    store.set_soon_line(len(store.ids("now")))                  # keep the tiers where the test puts them
    shows = [i for i in store.ids("goal") if store.item(i)["parent_folder"]]
    wa = _work(store, shows[0])
    b = next(i for i in shows if _work(store, i) != wa)
    wb = _work(store, b)
    target, away = _piece(store, shows[0]), _piece(store, b)
    ma, mb = _members(store, target), _members(store, away)
    store.split(away, mb[3])                                    # the dragged title's last episode: a piece of its own
    rest = _piece(store, mb[3])
    away_members = _members(store, away)
    titles = dict(store.conn.execute("SELECT id, title FROM works"))
    works = lambda: [r for r in store.conn.execute(f"SELECT {cols} FROM works ORDER BY id")]  # noqa: E731
    cols = ", ".join(r[1] for r in store.conn.execute("PRAGMA table_info(works)") if r[1] != "feed_in")
    works_before = works()
    order = {t: store.ids(t) for t in ls.TIERS}
    pieces = {i: _piece(store, i) for i in ma + mb}
    with pytest.raises(ValueError):
        store.join([target, away])
    assert {t: store.ids(t) for t in ls.TIERS} == order and _work(store, mb[0]) == wb
    assert store.keep_apart([wa, wb])                           # an earlier *Keep apart* answer: his drop wins
    change = store.join([target, away], how="titles")
    assert change is not None and change.works is not None
    assert all(_work(store, i) == wa for i in ma + mb), "one title: the dragged title's other piece too"
    assert not store.conn.execute("SELECT 1 FROM works WHERE id = ?", (wb,)).fetchone()
    kept = store.conn.execute("SELECT title, titles FROM works WHERE id = ?", (wa,)).fetchone()
    assert kept[0] == titles[wa] and titles[wb] in json.loads(kept[1]), "the dropped-on title's name; the other's kept"
    assert _members(store, target) == ma + away_members, "one piece, the dragged part after the target's last"
    assert _members(store, rest) == [mb[3]]
    assert json.loads(store.meta().get("kept_apart") or "[]") == [], "the merged-away title forgotten there"
    assert pieces_ok(store) is None
    store.undo(change)
    assert {t: store.ids(t) for t in ls.TIERS} == order
    assert {i: _piece(store, i) for i in ma + mb} == pieces
    assert all(_work(store, i) == wa for i in ma) and all(_work(store, i) == wb for i in mb)
    assert works() == works_before, "every title as it was (its feed version apart)"
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_H_Bo1_a_part_never_joins_a_finished_one_so_nothing_reaches_finished_unfinished(language):
    """W3.2 H (Bo1): joined onto a part that is wholly in Finished, a Current part's episodes went to Finished with no
    watched mark, no finished date and no `finished` event — a show "finished" that Finished's own rules never
    finished. The window joins onto Current rows only; a stale row's race is refused, nothing written."""
    store = migrated(language, shows=2, episodes=4)
    show = [i for i in store.ids("goal") if store.item(i)["parent_folder"]]
    members = _members(store, _piece(store, show[0]))
    store.split(_piece(store, members[0]), members[2])
    done, rest = _piece(store, members[0]), _piece(store, members[2])
    store.finish(members[:2], keep_cards=True)
    assert {store.item(i)["tier"] for i in members[:2]} == {"graduated"}
    order = {t: store.ids(t) for t in ls.TIERS}
    with pytest.raises(ValueError):
        store.join([done, rest])
    assert {t: store.ids(t) for t in ls.TIERS} == order and _piece(store, members[2]) == rest
    assert store.join([rest, done]) is not None                 # the other way: the finished part comes back
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_pieces_stay_contiguous_runs_of_one_work(language):
    """The property (05 §5.2 rule 1), over random command sequences with the Soon line kept: moves anywhere (into
    pieces, across the line, across tiers), set_tier, Adds into show folders and loose, removes and Put back, undos of
    earlier changes, splits and joins, the line dragged, a title split off and merged back — after every step each
    piece is one run of one work in one tier and every item has a work and a piece."""
    store = arrivals_off(migrated(language, shows=4, episodes=5, loose=2))
    data_dir, _u = roots(language)
    rng = random.Random(20261006)
    words = names(language)
    changes, trash = [], []
    for step in range(300):
        tiers = [t for t in ls.ANALYSED if store.ids(t)]
        tier = rng.choice(tiers)
        ids = store.ids(tier)
        op = rng.choice(["move", "move", "move", "tier", "insert", "remove", "restore", "undo", "split", "join",
                         "line", "rework"])
        out = None
        if op == "move":
            target = rng.choice(ls.ANALYSED)
            anchors = store.ids(target)
            picked = rng.sample(ids, min(len(ids), rng.randint(1, 3)))
            anchor = rng.choice([a for a in anchors if a not in picked] or [None])
            out = store.move(picked, target, after_id=anchor) if anchor and rng.random() < 0.5 else \
                store.move(picked, target, before_id=anchor) if anchor else store.move(picked, target)
        elif op == "tier":
            out = store.set_tier(rng.sample(ids, 1), rng.choice(["now", "soon", "goal", "graduated"]))
        elif op == "insert":
            some = rng.choice(ids)
            folder = store.item(some)["rel_path"].rsplit("/", 1)[0] if rng.random() < 0.7 else \
                ls.FOLDER_OF_TIER[tier]
            out = store.insert([touch(data_dir, f"{folder}/{words[step % len(words)]}_{step:04d}.srt")], tier)
        elif op == "remove" and len(ids) > 2:
            out = store.remove(rng.sample(ids, 1))
            trash += out.trash_ids
        elif op == "restore" and trash:
            try:
                out = store.restore([trash.pop(rng.randrange(len(trash)))])
            except ls.StoreConflict:                            # an undo put it back already
                pass
        elif op == "undo" and changes:
            try:
                store.undo(changes.pop(rng.randrange(len(changes))))
            except (ls.StoreConflict, ValueError):
                pass
        elif op == "split":
            piece = _piece(store, rng.choice(ids))
            members = _members(store, piece)
            if len(members) > 1:
                out = store.split(piece, rng.choice(members[1:]))
        elif op == "join":
            item = rng.choice(ids)
            mates = [_piece(store, i) for t in ls.ANALYSED for i in store.ids(t)
                     if _work(store, i) == _work(store, item) and _piece(store, i) != _piece(store, item)]
            if mates:
                out = store.join([_piece(store, item), rng.choice(mates)])
        elif op == "line":
            out = store.set_soon_line(rng.randint(0, len(store.ids("now")) + len(store.ids("soon")) + 2))
        elif op == "rework" and len(ids) > 1:
            out = store.split_work(rng.sample(ids, min(2, len(ids))), words[(step * 3) % len(words)])
        if out is not None and op not in ("restore",):
            changes.append(out)
        problem = pieces_ok(store)
        assert problem is None, f"step {step}: {op} — {problem}"
        n = store.meta()["soon_line"]
        current = store.ids("now") + store.ids("soon")
        assert store.ids("now") == current[:n], f"step {step}: {op} — the tiers left the line"
    store.close()


# --- search -------------------------------------------------------------------------------------------- #

@pytest.mark.parametrize("language", LANGUAGES)
def test_search_finds_titles_first_then_items_in_every_place(language):
    """05 §5.3: a search gives the titles whose name or other names hold the folded query, then the files whose own
    title does — over Current, 6+ Months, New arrivals and Finished; nothing for an empty query."""
    store = migrated(language, shows=2, episodes=2)
    data_dir, _u = roots(language)
    w = names(language)
    show = next(i for i in store.ids("goal") if store.item(i)["parent_folder"])
    work = _work(store, show)
    with store._writing():                                      # a romaji title, as hato's record or a match brings one
        store.conn.execute("UPDATE works SET titles = ? WHERE id = ?", (json.dumps(["Sousou no Frieren"]), work))
    store._cmd = None
    with store._command("test") as cmd:
        store._rekey_work(work)
        cmd.touch()
    store.set_tier([show], "graduated")
    works, items = store.search("sousou no FRIEREN")
    assert works == [work] and items == []
    title = store.item(show)["title"]
    works, items = store.search(title[:3])
    assert show in items, "a Finished file is found too"
    assert store.search("   ") == ([], [])
    arrived = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[87]}.srt"), _record("ks")).added[0]
    assert store.item(arrived)["tier"] == "arrivals" and arrived in store.search(w[87])[1]
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_search_200k_under_30ms(language):
    """05 §5.3's measurement as a proof: a search scans the stored keys — at 200k files under 30 ms, 3.0's figure
    (23–26 ms measured over the keys' covering index; the pack's 20 ms came from a two-column bench; L3.1-1). The window
    debounces 120 ms on top. The budget holds in the timed run (200k); otherwise 20k, unbudgeted."""
    n = 200_000 if BENCH else 20_000
    store = big_store(language, n)
    word = names(language)[3]
    times = []
    for _ in range(9):
        t0 = time.perf_counter()
        works, items = store.search(word)
        times.append(time.perf_counter() - t0)
    assert works and items
    if BENCH:
        median = sorted(times)[4]
        print(f"\nsearch {language} {n}: median {median * 1000:.1f} ms")
        assert median <= 0.030, median
    store.close()


# ================================================================================================ #
# Media type, covers, the pin, Finished, placing (L3.1 row 3.1.5; the L2.2 pack 05 §5.4–5.8, 5.12)
# ================================================================================================ #

@pytest.mark.parametrize("language", LANGUAGES)
def test_the_users_media_type_is_never_overwritten(language):
    """05 §5.4, 06 §6.6: the user's *What is it?* is per title and wins — a hato record saying otherwise, a sync and a
    merge leave it; clearing it gives the guess back; undo by the value check."""
    store = migrated(language)
    data_dir, _u = roots(language)
    show = next(i for i in store.ids("now") if store.item(i)["parent_folder"])
    work = _work(store, show)
    change = store.set_media_type([work], "drama")
    assert store.media_type(work) == ("drama", "user")
    store.register(os.path.join(data_dir, store.item(show)["rel_path"]), _record("km", media_type="anime"))
    other = next(i for i in store.ids("goal") if store.item(i)["parent_folder"])
    store.merge_works(work, [_work(store, other)])
    store.sync_disk()
    assert store.media_type(work) == ("drama", "user")
    store.undo(change)
    assert store.media_type(work)[1] is None, "back to the guess"
    with pytest.raises(ValueError):
        store.set_media_type([work], "podcastz")
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_every_episode_shows_its_titles_type(language):
    """05 §5.4: the type is the title's — every episode of it reads the same, so *What is it?* is answered once; a type
    hato's record carries is kept as hato's (until the user says)."""
    store = migrated(language, shows=2, episodes=4)
    data_dir, _u = roots(language)
    show = next(i for i in store.ids("soon") if store.item(i)["parent_folder"])
    work = _work(store, show)
    episodes = [i for t in ls.TIERS for i in store.ids(t) if _work(store, i) == work]
    store.register(os.path.join(data_dir, store.item(show)["rel_path"]), _record("kt", media_type="anime"))
    assert {store.media_type(_work(store, i)) for i in episodes} == {("anime", "hato")}
    store.set_media_type([work], "movie")
    assert {store.media_type(_work(store, i)) for i in episodes} == {("movie", "user")}
    store.close()


def test_the_guess_by_source_and_record():
    """05 §5.4's table (the guess, computed, never stored): YouTube / bilibili → youtube; epub → book; text → text;
    subtitles → anime with an AniList id, drama with a TMDB tv: id, movie with movie:; else None (*Video*, G2.2-5)."""
    guess = ls.media_type_guess
    assert guess({"youtube": 3}) == guess({"bilibili": 1}) == "youtube"
    assert guess({"epub": 2}) == "book" and guess({"text": 5}) == "text"
    assert guess({"subtitle": 12}, anilist_id=154587) == "anime"
    assert guess({"subtitle": 12}, tmdb_id="tv:1396") == "drama"
    assert guess({"subtitle": 1}, tmdb_id="movie:603") == "movie"
    assert guess({"subtitle": 12}) is None and guess({}) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_locked_cover_refuses_the_fetch(language):
    """05 §5.5, 06 §6.6: the fetch fills an unlocked cover; once the user chose one (locked), a fetch landing later is
    refused — no write, no error — and the user's choice undoes by the value check."""
    store = migrated(language)
    work = _work(store, store.ids("now")[0])
    fetched = store.set_cover(work, "anilist", ref="154587", path="cache:154587.jpg")
    assert fetched is not None
    row = store._work_row(work)
    assert (row["cover_source"], row["cover_locked"]) == ("anilist", 0) and row["cover_fetched_at"]
    mine = store.set_cover(work, "user", path="user:frieren.png", locked=True)
    assert store.set_cover(work, "tmdb", ref="tv:209867", path="cache:209867.jpg") is None, "refused"
    assert store._work_row(work)["cover_path"] == "user:frieren.png"
    store.undo(mine)
    assert store._work_row(work)["cover_path"] == "cache:154587.jpg" and store._work_row(work)["cover_locked"] == 0
    with pytest.raises(ValueError):
        store.set_cover(work, "user", path="C:/Users/x.png", locked=True)
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_generated_lock_lets_go_only_at_the_users_look_again_and_a_newer_choice_replaces_it(language):
    """Mado-CV (3.0.17): *Use a generated cover* locks the painted cover and a fetch is refused while it holds; the
    user's *Look for a cover again* (`unlock`) lets it go — the user's write, undone by the value check — so a fetch
    may fill it again; and the user's own newer choice (a pick, a paste: locked) always replaces the lock."""
    store = migrated(language)
    work = _work(store, store.ids("now")[0])
    store.set_cover(work, "generated", locked=True)
    assert store.set_cover(work, "anilist", ref="154587", path="cache:154587.jpg") is None, "refused while locked"
    again = store.set_cover(work, "generated", unlock=True)
    assert again is not None
    row = store._work_row(work)
    assert (row["cover_source"], row["cover_path"], row["cover_locked"]) == ("generated", None, 0)
    store.undo(again)
    assert store._work_row(work)["cover_locked"] == 1, "its Undo locks it again"
    again = store.set_cover(work, "generated", unlock=True)
    fetched = store.set_cover(work, "anilist", ref="154587", path="cache:154587.jpg")
    assert fetched is not None and store._work_row(work)["cover_source"] == "anilist", "a fetch fills it now"
    store.undo(fetched)
    store.undo(again)
    mine = store.set_cover(work, "anilist", ref="154587", path="user:anilist-154587.jpg", locked=True)
    assert mine is not None, "a paste over the generated lock: the newer choice wins"
    row = store._work_row(work)
    assert (row["cover_source"], row["cover_path"], row["cover_locked"]) == ("anilist", "user:anilist-154587.jpg", 1)
    assert store.set_cover(work, "generated", unlock=True) is None, "a stale view's press never undoes the newer pick"
    assert store._work_row(work)["cover_path"] == "user:anilist-154587.jpg"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_forget_downloaded_keeps_user_images(language):
    """05 §5.5: *Remove downloaded covers* clears the fetched, unlocked covers' paths; a user's image (user data) and a
    locked choice stay."""
    store = migrated(language, shows=3, episodes=2)
    works = sorted({_work(store, i) for i in store.ids("now") + store.ids("soon")})[:3]
    store.set_cover(works[0], "anilist", ref="1", path="cache:1.jpg")
    store.set_cover(works[1], "user", path="user:mine.png", locked=True)
    store.set_cover(works[2], "anilist", ref="2", path="cache:2.jpg", locked=True)
    assert store.forget_downloaded_covers() == [works[0]]
    assert store._work_row(works[0])["cover_path"] is None
    assert store._work_row(works[1])["cover_path"] == "user:mine.png"
    assert store._work_row(works[2])["cover_path"] == "cache:2.jpg"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_nothing_automatic_writes_pinned(language):
    """05 §5.6 (G1.6-10: "nothing is automatic"): only the user's pin, unpin and *Take its new cards out* write the
    pin — a register, a sync, a re-import, Connect's receipt and made words, a merge, the line, Reset, the upgrade's
    tidy leave every pinned item's pin as it was; a new episode of a pinned title is not pinned."""
    store = migrated(language, shows=2, episodes=3)
    data_dir, user_files_dir = roots(language)
    show = next(i for i in store.ids("now") if store.item(i)["parent_folder"])
    work = _work(store, show)
    episodes = [i for t in ls.TIERS for i in store.ids(t) if _work(store, i) == work]
    store.pin(episodes)
    pins = {i: store.item(i)["pinned"] for i in episodes}
    folder = store.item(show)["rel_path"].rsplit("/", 1)[0]
    new = store.register(touch(data_dir, f"{folder}/{names(language)[88]}.srt"), _record("kp")).added[0]
    store.receipt(show, "2026-10-06T11:00:00Z")
    store.record_made(show, [(names(language)[5], [1700000000009])], "b9")
    store.sync_disk()
    store.set_soon_line(1)
    store.merge_works(work, [_work(store, store.ids("goal")[0])])
    store.reset_order()
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    store.tidy_works()
    assert {i: store.item(i)["pinned"] for i in episodes} == pins
    assert store.item(new)["pinned"] is None, "a new episode of a pinned title: not pinned"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_pin_survives_finish_put_back_and_rebuild(language):
    """05 §5.6: the pin goes on through Finish ("stays on through Finish"), Remove → Put back and a rebuild from the
    copy; `pinned()` lists it in any tier, the oldest pin first, with what the re-plan needs."""
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    a, b = store.ids("now")[:2]
    store.pin([a])
    store.pin([b])
    stamp = store.item(a)["pinned"]
    store.finish([a])
    removed = store.remove([b])
    store.restore(removed.trash_ids)
    pins = store.pinned()
    assert [(p.item_id, p.tier, p.pinned_at) for p in pins] == [(a, "graduated", stamp),
                                                                 (b, store.item(b)["tier"], store.item(b)["pinned"])]
    assert pins[0].rel_path == store.item(a)["rel_path"]
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    db = store.db_path
    store.close()
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(db + suffix):
            os.rename(db + suffix, db + suffix + ".elsewhere")
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    store = ls.open_store(language, data_dir, user_files_dir)
    assert [(p.item_id, p.pinned_at) for p in store.pinned()] == [(a, stamp), (b, pins[1].pinned_at)]
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_taking_cards_out_ends_the_pin(language):
    """G2.2-8 (the later click wins): *Take its new cards out* at Finish — or after it — ends the pin and leaves the
    cards out of the learning order; its undo puts the pin and the cards' place back."""
    store = migrated(language)
    a, b = store.ids("now")[:2]
    store.pin([a, b])
    stamp = store.item(a)["pinned"]
    change = store.finish([a], keep_cards=False)
    assert store.item(a)["tier"] == "graduated" and store.item(a)["pinned"] is None
    assert store.item(a)["in_learning_order"] == 0
    store.undo(change)
    assert store.item(a)["tier"] == "now" and store.item(a)["pinned"] == stamp and store.item(a)["in_learning_order"] == 1
    store.finish([b])
    later = store.finish([b], keep_cards=False)                 # the toast's button, after Finish
    assert later is not None and store.item(b)["pinned"] is None and store.item(b)["tier"] == "graduated"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_finish_never_writes_a_known_word_or_a_card(language):
    """Q2-5, Q2-6 (05 §5.7): Finish moves the item to Finished, dated now, and writes nothing else — KnownWord.json,
    the word lists and the Anki records the store holds are unchanged byte for byte, in either keep-cards choice."""
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    known = os.path.join(user_files_dir, "KnownWord.json")
    with open(known, "w", encoding="utf-8") as f:
        json.dump({"words": [names(language)[1], names(language)[2]]}, f, ensure_ascii=False)
    with store._writing():
        store.conn.execute("INSERT INTO anki_links VALUES (?, 1700000000100, 'connect', 't')", (store.ids("now")[0],))
    before = (open(known, "rb").read(), store.conn.execute("SELECT * FROM anki_links").fetchall(),
              store.conn.execute("SELECT * FROM anki_changes").fetchall())
    a, b = store.ids("now")[:2]
    store.finish([a])
    store.finish([b], keep_cards=False)
    assert store.item(a)["tier"] == store.item(b)["tier"] == "graduated" and store.item(a)["graduated_at"]
    after = (open(known, "rb").read(), store.conn.execute("SELECT * FROM anki_links").fetchall(),
             store.conn.execute("SELECT * FROM anki_changes").fetchall())
    assert after == before
    assert a not in [e["physical_path"] for e in store.schedule()["PHASE_1_NOW"]], "not analysed: never counted"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_put_back_restores_exactly_the_recorded_card_changes(language):
    """05 §5.7 (D14's recorded default): the re-plan records every card it changes at Finish in `anki_changes`; Put
    back reads exactly the open records of those items — never another item's, never one already reverted — and marks
    them reverted. The store keeps the record; Anki's side is the re-plan's."""
    store = migrated(language)
    a, b = store.ids("now")[:2]
    store.finish([a, b], keep_cards=False)
    ids = store.record_anki_changes([(a, "suspend", [11, 12], {"queue": 0}, {"queue": -1}),
                                     (b, "suspend", [13], {"queue": 0}, {"queue": -1})])
    open_a = store.anki_changes_of([a])
    assert [(r["item_id"], r["notes"]) for r in open_a] == [(a, [11, 12])]
    store.move([a], "now")                                      # Put back
    assert store.mark_anki_reverted([r["id"] for r in open_a]) == 1
    assert store.anki_changes_of([a]) == [] and [r["notes"] for r in store.anki_changes_of([b])] == [[13]]
    assert len(ids) == 2
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_mine_it_too_is_answered_by_the_receipt(language):
    """05 §5.7 (A2 #31): *Mine it too* records when the user asked; Connect reads it and its receipt answers it (the
    window shows asked-and-not-mined); undo by the value check."""
    store = migrated(language)
    item = store.ids("now")[0]
    store.finish([item])
    asked = store.ask_mining([item])
    row = store.item(item)
    assert row["mine_asked"] and row["mined_at"] is None
    store.receipt(item, "2026-10-06T12:30:00Z")
    row = store.item(item)
    assert row["mined_at"] == "2026-10-06T12:30:00Z" and row["mined_at"] >= "2026" and row["mine_asked"]
    store.undo(asked)
    assert store.item(item)["mine_asked"] is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_folder_picked_inside_the_library_lists_its_files_as_they_are(language):
    """05 §5.8, L3.1's adversarial review: a folder already in the library picked in the Finished importer is never copied — its
    content files are listed as they are, so `import_finished` takes them to Finished in the store only."""
    store = migrated(language, shows=2, episodes=3)
    data_dir, _u = roots(language)
    show = next(i for i in store.ids("goal") if store.item(i)["parent_folder"])
    folder = store.item(show)["rel_path"].rsplit("/", 1)[0]
    inside = sorted(store.item(i)["rel_path"] for t in ls.TIERS for i in store.ids(t)
                    if store.item(i)["rel_path"].startswith(folder + "/"))
    listed = ls.copy_into_finished(data_dir, [os.path.join(data_dir, *folder.split("/"))])
    assert sorted(listed) == inside and inside
    change = store.import_finished(listed)
    assert all(store.item(store.item_id(r))["tier"] == "graduated" for r in inside) and change.added == []
    assert not os.path.exists(os.path.join(data_dir, ls.GRADUATED_FOLDER, folder.rsplit("/", 1)[-1])), "nothing copied"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_title_without_stamped_types_is_guessed_by_its_files(language):
    """05 §5.4, L3.1's adversarial review: items Reset or a rebuild added carry no source type; the guess reads their files'
    extensions, so subtitles with an AniList id show *Anime*, not *Video*."""
    store = migrated(language)
    data_dir, _u = roots(language)
    show = next(i for i in store.ids("goal") if store.item(i)["parent_folder"])
    work = _work(store, show)
    with store._writing():
        store.conn.execute("UPDATE items SET source_type = NULL WHERE work_id = ?", (work,))
        store.conn.execute("UPDATE works SET anilist_id = 77 WHERE id = ?", (work,))
    assert store.media_type(work) == ("anime", None)
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_import_finished_copies_outside_the_write_lock_and_never_re_adds(language, tmp_path):
    """05 §5.8: the importer's copying job (no store, no lock) copies files from outside the library into Graduated/,
    folders keeping their name; one short command records them in Finished, dated *Earlier*, each with its work and a
    piece; a file already in the library goes to Finished in the store only; the disk sync never re-adds them; one
    undo takes them out as an Add."""
    store = migrated(language)
    data_dir, _u = roots(language)
    w = names(language)
    outside = tmp_path / "finished-before"
    season = outside / w[90]
    season.mkdir(parents=True)
    for n in (1, 2):
        (season / f"{w[90]}_第{n:02d}話.srt").write_text(f"{w[91]} {n}\n", encoding="utf-8")
    single = outside / f"{w[92]}.txt"
    single.write_text(w[93] + "\n", encoding="utf-8")
    already = store.ids("soon")[0]
    copied = ls.copy_into_finished(data_dir, [str(season), str(single),
                                              os.path.join(data_dir, store.item(already)["rel_path"])])
    assert sorted(copied) == sorted([f"Graduated/{w[90]}/{w[90]}_第01話.srt", f"Graduated/{w[90]}/{w[90]}_第02話.srt",
                                     f"Graduated/{w[92]}.txt", store.item(already)["rel_path"]])
    assert season.exists(), "a copy: the user's files stay where they were"
    change = store.import_finished(copied)
    assert len(change.added) == 3 and store.item(already)["tier"] == "graduated"
    for item in change.added + [already]:
        row = store.item(item)
        assert row["tier"] == "graduated" and row["graduated_at"] is None and row["work_id"] and row["piece_id"]
    assert _work(store, change.added[0]) == _work(store, change.added[1]) != _work(store, change.added[2])
    assert store.sync_disk() is None, "never walked, never re-added"
    assert store.import_finished(copied) is None
    store.undo(change)
    assert all(store.item(i) is None for i in change.added) and store.item(already)["tier"] == "soon"
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_each_rule_target_for_hato_youtube_a_channel_and_another_tool(language):
    """05 §5.12 (Q2-3, G1.2-12): `register` places a drop waiting in New arrivals by the user's rule for its source —
    hato, YouTube, one channel (`youtube:<id>` over `youtube`), another tool by its producer name — in the same command:
    top (Current's first row), soon, goal, finished, after-show; `wait` and no rule leave it in New arrivals. A drop
    naming no order (no episode, no list place) goes after what is there: the end of Soon / 6+ Months (Kura-SO, Sonic
    2026-11-19)."""
    store = migrated(language, shows=2, episodes=3)
    data_dir, _u = roots(language)
    w = names(language)
    rules = {"hato": "top", "youtube": "goal", "youtube:UC123": "soon", "my-tool": "finished", "another": "wait"}
    top = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[94]}.srt"), _record("r1"), rules=rules)
    assert store.ids("now")[0] == top.added[0] and top.rule == "top"
    yt = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[95]}.srt"), _record("r2", producer="youtube"), rules=rules)
    assert store.ids("goal")[-1] == yt.added[0], "no order: the end of 6+ Months"
    ch = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[96]}.srt"),
                        _record("r3", producer="youtube", channel_id="UC123"), rules=rules)
    assert store.ids("soon")[-1] == ch.added[0], "the channel's line wins; no order: the end of Soon"
    done = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[97]}.srt"), _record("r4", producer="my-tool"),
                          rules=rules)
    assert store.item(done.added[0])["tier"] == "graduated"
    waits = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[98]}.srt"), _record("r5", producer="another"),
                           rules=rules)
    assert store.ids("arrivals") == waits.added
    show = next(i for i in store.ids("soon") if store.item(i)["parent_folder"] and i != ch.added[0])
    folder = store.item(show)["rel_path"].rsplit("/", 1)[0]
    last = [i for i in store.ids("soon") if store.item(i)["rel_path"].rsplit("/", 1)[0] == folder][-1]
    after = store.register(touch(data_dir, f"{folder}/{w[99]}.srt"), _record("r6", producer="tool"),
                           rules={"tool": "after-show"})
    soon = store.ids("soon")
    assert soon[soon.index(last) + 1] == after.added[0], "after its title's last episode in Current"
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_rules_off_means_new_arrivals(language):
    """D30, RD-S16: with no rule (the default: `placing_rules` empty in settings.json) every drop waits in New
    arrivals — nothing places itself, nothing writes settings.json; a back-fill places by no rule."""
    store = migrated(language)
    data_dir, _u = roots(language)
    w = names(language)
    settings = os.path.join(os.environ["SURASURA_TEST_ROOT"], "settings.json")
    before = open(settings, "rb").read() if os.path.exists(settings) else None
    one = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[100]}.srt"), _record("o1"))
    two = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[101]}.srt"), _record("o2"), backfill=True,
                         rules={"hato": "top"})
    assert store.ids("arrivals") == one.added + two.added
    assert (open(settings, "rb").read() if os.path.exists(settings) else None) == before
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_rule_placement_is_the_users_own_and_mined(language):
    """D30, P1.5-8: a rule the user turned on places the drop as the user's own action — logged as its source's,
    explicit — so it enters the mine line like any of the user's placements; without a rule it waits, logged as the
    producer's, never explicit, and nothing mines it there."""
    store = migrated(language)
    data_dir, _u = roots(language)
    store.register_reader("connect")
    mark = store.conn.execute("SELECT COALESCE(MAX(id), 0) FROM placement_log").fetchone()[0]
    placed = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{names(language)[102]}.srt"), _record("m1"),
                            rules={"hato": "top"}).added[0]
    waiting = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{names(language)[103]}.srt"), _record("m2"),
                             rules={}).added[0]
    log = [tuple(r) for r in store.conn.execute("SELECT item_id, kind, by, explicit FROM placement_log WHERE id > ? "
                                                "ORDER BY id", (mark,))]
    assert (placed, "placed", "hato", 1) in log and (placed, "entered_mine_line", "hato", 1) in log
    assert [e for e in log if e[0] == waiting] == [(waiting, "placed", "hato", 0)]
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_sync_lands_a_hato_drop_in_new_arrivals(language):
    """Michi's P2.1 review #6 (K82), ✅ L3.1 call b: with New arrivals on, a file the disk sync finds in hato's drop
    folder before its `register` waits in New arrivals by no rule — even with a rule for hato turned on in
    settings.json — so a show's own rule gets its turn: only hato's hand-off (`register`, which knows the show) applies
    the placing rules, and a drop whose hand-off never comes keeps waiting. With them off, 2.x's rule: the top of NOW
    (Q4-11)."""
    from app.path_utils import get_user_file
    store = migrated(language)
    data_dir, _u = roots(language)
    w = names(language)
    with open(get_user_file("settings.json"), "w", encoding="utf-8") as f:
        json.dump({"placing_rules": {"hato": "top"}}, f)
    touch(data_dir, f"{ls.HATO_FOLDER}/{w[104]}.srt")
    first = store.sync_disk()["added"][0]
    assert store.item(first)["tier"] == "arrivals", "the scan applies no rule"
    change = store.register(os.path.join(data_dir, ls.HATO_FOLDER, f"{w[104]}.srt"), _record("s1"))
    assert change.added == [] and store.item(first)["tier"] == "arrivals", "a hand-off without rules: it waits"
    touch(data_dir, f"{ls.HATO_FOLDER}/{w[105]}.srt")
    ruled = store.sync_disk()["added"][0]
    touch(data_dir, f"{ls.HATO_FOLDER}/{w[107]}.srt")
    never = store.sync_disk()["added"][0]
    assert store.ids("arrivals")[-2:] == [ruled, never]
    change = store.register(os.path.join(data_dir, ls.HATO_FOLDER, f"{w[105]}.srt"), _record("s2"),
                            rules={"hato": "top"})
    assert change.rule == "top" and store.ids("now")[0] == ruled, "hato's hand-off places it by the caller's rules"
    assert store.item(never)["tier"] == "arrivals", "no hand-off: it waits"
    store.set_library_options(arrivals_on=False)
    touch(data_dir, f"{ls.HATO_FOLDER}/{w[106]}.srt")
    old = store.sync_disk()["added"][0]
    assert store.ids("now")[0] == old
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_hatos_hand_off_titles_a_drop_the_scan_found_first(language):
    """✅ L3.1 call b, the intent review #2: the scan files a loose drop in a title of its own, named by its file; hato's
    hand-off then names its show, so the drop joins that title (by its id, or its show's name) and an *after the show*
    rule finds the show. A drop whose title the user already touched stays where the user put it."""
    store = migrated(language, shows=2, episodes=3)
    data_dir, _u = roots(language)
    w = names(language)
    show = [i for i in store.ids("soon") if store.item(i)["parent_folder"]]
    work = _work(store, show[0])
    mates = [i for i in store.ids("soon") if _work(store, i) == work]
    store.register(os.path.join(data_dir, store.item(mates[0])["rel_path"]), _record("h0", anilist_id=41))
    drop = f"{ls.HATO_FOLDER}/{w[120]}.srt"
    touch(data_dir, drop)
    found = store.sync_disk()["added"][0]
    scanned = _work(store, found)
    assert store.item(found)["tier"] == "arrivals" and scanned != work
    change = store.register(os.path.join(data_dir, drop), _record("h1", anilist_id=41, show={"title": w[121]}),
                            rules={"hato": "after-show"})
    assert _work(store, found) == work, "the show's title takes it"
    assert change.rule == "after-show"
    soon = store.ids("soon")
    assert soon.index(found) == soon.index(mates[-1]) + 1, "after the show's last episode in Current"
    assert scanned in store.tidy_works(), "the scan's own title goes in the helper's run"
    named = f"{ls.HATO_FOLDER}/{w[122]}.srt"                     # a show only named: a title of that name
    touch(data_dir, named)
    second = store.sync_disk()["added"][0]
    store.register(os.path.join(data_dir, named), _record("h2", show={"title": w[123]}))
    assert store._work_row(_work(store, second))["title"] == w[123]
    kept = f"{ls.HATO_FOLDER}/{w[124]}.srt"                      # the user named it first: never re-homed …
    touch(data_dir, kept)
    third = store.sync_disk()["added"][0]
    store.rename_work(_work(store, third), w[125])
    store.register(os.path.join(data_dir, kept), _record("h3", show={"title": w[121]}))
    assert _work(store, third) != work and store._work_row(_work(store, third))["title"] == w[125]
    store.register(os.path.join(data_dir, kept), _record("h4", anilist_id=41))   # … but one id is one title (G2.2-6)
    row = store._work_row(_work(store, third))
    assert _work(store, third) == work and (row["title"], row["title_by_user"]) == (w[125], 1), "the user's name"
    typed = f"{ls.HATO_FOLDER}/{w[129]}.srt"                     # the user said what it is: it stays in its title
    touch(data_dir, typed)
    fourth = store.sync_disk()["added"][0]
    own = _work(store, fourth)
    store.set_media_type([own], "movie")
    store.register(os.path.join(data_dir, typed), _record("h5", show={"title": w[121]}))
    assert _work(store, fourth) == own
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_drop_below_hatos_folder_waits_too_and_read_only_mode_agrees(language):
    """K82 (the intent review #6): a file in a folder below hato's drop folder is a hato drop like one directly in it —
    the scan files it in New arrivals; read-only mode, reading a 3.0 copy with New arrivals on, leaves an untracked
    drop out of the lists Generate reads (it waits), and with New arrivals off puts it at NOW's top, as 2.x does."""
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    w = names(language)
    touch(data_dir, f"{ls.HATO_FOLDER}/{w[126]}/{w[127]}.srt")
    got = store.sync_disk()["added"][0]
    assert store.item(got)["tier"] == "arrivals"
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    untracked = f"{ls.HATO_FOLDER}/{w[128]}.srt"
    touch(data_dir, untracked)

    def listed():
        schedule = ls.read_only_schedule(language, data_dir, user_files_dir)
        return [e.get("physical_path") for t in ls.ANALYSED for e in schedule[ls.TIERS[t][0]] if isinstance(e, dict)]
    assert untracked not in listed(), "it waits"
    store.set_library_options(arrivals_on=False)
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    schedule = ls.read_only_schedule(language, data_dir, user_files_dir)
    assert schedule[ls.TIERS["now"][0]][0]["physical_path"] == untracked, "2.x: NOW's top"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_place_soon_and_after_show(language):
    """04 §4.2: `place --where soon` is the first slot below the Soon line; `after-show` goes after the title's episode
    before it in Current, before the next when only later episodes are there, and to Current's top when its title is
    only in Finished or 6+ Months (Q4-9). Each is one undoable command. The line takes Soon's first file up as the
    item leaves NOW, so it then runs through that show: the slot is after the show's Soon files, never between its
    halves (alpha 9 #JNFJ8Q: Soon's very top here was the bug — the show shown as two rows around the item)."""
    store = migrated(language, shows=2, episodes=4)
    now, soon = store.ids("now"), store.ids("soon")
    cut = [i for i in soon if store.item(i)["work_id"] == store.item(soon[0])["work_id"]]
    assert len(cut) > 1, "the setup: the show the line takes a file up from has more files in Soon"
    change = store.place([now[0]], "soon")
    assert store.ids("now") == now[1:] + cut[:1]
    assert store.ids("soon")[:len(cut)] == cut[1:] + [now[0]]
    store.undo(change)
    assert store.ids("now") == now
    goal_show = [i for i in store.ids("goal") if store.item(i)["parent_folder"]]
    work = _work(store, goal_show[0])
    mates = [i for i in goal_show if _work(store, i) == work]
    placed = store.place([mates[-1]], "after-show")
    assert store.ids("now")[0] == mates[-1], "its title only in 6+ Months: Current's top"
    soon_show = [i for i in store.ids("soon") if store.item(i)["parent_folder"]]
    mates = [i for i in soon_show if _work(store, i) == _work(store, soon_show[0])]
    store.move([mates[1]], "goal")
    store.place([mates[1]], "after-show")
    soon = store.ids("soon")
    assert soon[soon.index(mates[-1]) + 1] == mates[1], "after the title's last item in Current (no episode numbers)"
    assert placed is not None and pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_cards_of_and_made_words(language):
    """05 §5.6, 04 §4.3 #7: `cards_of` = an item's Anki links ∪ the notes Connect made for it; `record_made` keeps a
    word's first record (never made again, even with its notes deleted) and records for an item removed meanwhile."""
    store = migrated(language)
    a, b = store.ids("now")[:2]
    with store._writing():
        store.conn.execute("INSERT INTO anki_links VALUES (?, 500, 'miner', 't')", (a,))
    assert store.record_made(a, [(names(language)[1], [501, 502]), (names(language)[2], [503])], "b1") == \
        [names(language)[1], names(language)[2]]
    assert store.record_made(a, [(names(language)[1], [999])], "b2") == []
    assert store.cards_of([a, b]) == {a: [500, 501, 502, 503], b: []}
    assert store.made(a)[names(language)[1]] == [501, 502]
    store.remove([b])
    assert store.record_made(b, [(names(language)[3], [504])], "b3") == [names(language)[3]]
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_card_made_again_after_its_notes_went_is_recorded_on_its_emptied_row(language):
    """IK-6 (L3.3 intent review, §12.10; G1.3-4): `notes_gone` empties a made word's note list but keeps its row, so the
    word is never made again automatically. A card the learner asks for again must then be recorded: `record_made` adds
    its notes to the emptied row (an odd entry `notes_gone` kept stays) — while a row still holding a live note keeps
    its first record, and a record with no notes changes nothing. Why: without it the remade card is never in Anki for
    the store (`cards_of`, `made`), and the next deletion of it is never seen."""
    store = migrated(language)
    try:
        a = store.ids("now")[0]
        w1, w2, w3 = names(language)[1:4]
        assert store.record_made(a, [(w1, [601]), (w2, [602, 603]), (w3, [604])], "b1") == [w1, w2, w3]
        with store._writing():
            store.conn.execute("UPDATE made_words SET note_ids = ? WHERE item_id = ? AND word = ?",
                               (json.dumps([604, None]), a, w3))
        assert store.notes_gone([601, 602, 604]) == [601, 602, 604]
        assert store.made(a) == {w1: [], w2: [603], w3: [None]}, "each made word keeps its row"
        v0 = store.versions()

        assert store.record_made(a, [(w1, [611]), (w2, [612]), (w3, [614])], "b2") == [w1, w3]
        assert store.made(a) == {w1: [611], w2: [603], w3: [None, 614]}, \
            "an emptied row takes the remade card's notes; a row with a live note keeps its first record"
        assert store.versions()["state_version"] == v0["state_version"] + 1
        assert {603, 611, 614} <= set(store.cards_of([a])[a]), "the remade cards are in Anki for the store again"
        batch = store.conn.execute("SELECT batch FROM made_words WHERE item_id = ? AND word = ?", (a, w1)).fetchone()
        assert batch == ("b2",), "the row names the batch that made its card now"

        v1 = store.versions()
        assert store.record_made(a, [(w1, [621]), (w2, [622])], "b3") == [], "rows with live notes: first record kept"
        assert store.notes_gone([611]) == [611]
        assert store.record_made(a, [(w1, [])], "b4") == [], "no notes: nothing to add to the emptied row"
        assert store.made(a)[w1] == []
        assert store.versions()["state_version"] == v1["state_version"] + 1, "only notes_gone wrote"
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_each_cards_line_is_kept_by_its_address_and_fingerprint(language):
    """D1 (Sonic, 2026-10-07: 3.1's journey plays a card's line): per note Connect made from a line — its item, the
    line's start and end and a fingerprint of its text, never the text; empty until Connect fills it; the same words
    give the same fingerprint whatever their spacing, line breaks or full-width digits; a note recorded again takes its
    newer line (a re-sync shifted it); `cards_of` counts the note; an item removed keeps its lines (Put back finds
    them)."""
    store = migrated(language)
    w = names(language)
    a, b = store.ids("now")[:2]
    assert store.card_lines([a, b]) == {a: [], b: []}, "empty by default"
    line = f"{w[1]}{w[2]} 12"
    assert ls.line_fingerprint(line) == ls.line_fingerprint(f"{w[1]}\n{w[2]}１２") != ls.line_fingerprint(w[3])
    assert len(ls.line_fingerprint(line)) == 12
    assert store.record_lines(a, [(701, 61_250, 63_900, line), (702, 12_000, 14_500, w[3])]) == [701, 702]
    assert store.card_lines([a]) == {a: [(702, 12_000, 14_500, ls.line_fingerprint(w[3])),
                                         (701, 61_250, 63_900, ls.line_fingerprint(line))]}
    assert not store.conn.execute("SELECT 1 FROM made_lines WHERE line_fp = ?", (line,)).fetchone(), "no text kept"
    store.record_lines(a, [(701, 61_500, 64_100, line)])                  # hato re-synced the episode
    assert store.card_lines([a])[a][-1] == (701, 61_500, 64_100, ls.line_fingerprint(line))
    assert store.cards_of([a]) == {a: [701, 702]}
    store.remove([a])
    assert [n for n, *_r in store.card_lines([a])[a]] == [702, 701], "kept for Put back"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_register_headless_applies_the_callers_rules_and_says_so(language):
    """05 §5.12 (3.0: the rule inside `register`, the command line's own step goes): `register_headless(rules=)` —
    the rules the caller read from settings.json — places the drop in the same command and answers which rule did;
    without rules it waits, as before."""
    store = migrated(language)
    data_dir, user_files_dir = roots(language)
    store.close()
    placed = ls.register_headless(language, touch(data_dir, f"{ls.HATO_FOLDER}/{names(language)[116]}.srt"),
                                  _record("h1"), data_dir, user_files_dir, rules={"hato": "top"})
    assert (placed.landed, placed.rule, placed.tier, placed.position) == ("arrivals", "top", "now", 1)
    waits = ls.register_headless(language, touch(data_dir, f"{ls.HATO_FOLDER}/{names(language)[117]}.srt"),
                                 _record("h2"), data_dir, user_files_dir)
    assert (waits.landed, waits.rule, waits.tier) == ("arrivals", None, "arrivals")


@pytest.mark.parametrize("language", LANGUAGES)
def test_another_season_is_another_title(language):
    """W1.2 §1.3 (a season is a title, its own cover): a record naming the same show in another season starts a title
    of its own; no season named is the first."""
    store = migrated(language)
    data_dir, _u = roots(language)
    w = names(language)
    one = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[118]}.srt"),
                         _record("s1", show={"title": "Example Show", "season": 1, "episode": 4})).added[0]
    two = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[119]}.srt"),
                         _record("s2", show={"title": "Example Show", "season": 2, "episode": 1})).added[0]
    plain = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[120]}.srt"),
                           _record("s3", show={"title": "Example Show", "season": None, "episode": 5})).added[0]
    assert _work(store, one) != _work(store, two) and _work(store, plain) == _work(store, one)
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_merge_keeps_the_kept_works_own_folder_key(language):
    """A merge takes another work's folder key only where the kept work has none: the kept work's own key stays,
    so a later scan still finds its folder under the same key."""
    store = migrated(language, shows=2, episodes=4)
    shows = [i for i in store.ids("goal") if store.item(i)["parent_folder"]]
    a = shows[0]
    wa = _work(store, a)
    b = next(i for i in shows if _work(store, i) != wa)
    wb = _work(store, b)
    fk_a = store._work_row(wa)["folder_key"]
    fk_b = store._work_row(wb)["folder_key"]
    assert fk_a is not None and fk_b is not None and fk_a != fk_b
    store.merge_works(wa, [wb])
    assert store._work_row(wa)["folder_key"] == fk_a
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_merged_title_never_lists_the_kept_name_among_its_other_titles(language):
    """Joining two works that share a name keeps that name as the title; the kept name is never also listed among the
    title's other names, so the window and search never show one name twice."""
    store = migrated(language, shows=1, episodes=2)
    data_dir, _u = roots(language)
    w = names(language)
    one = store.insert([touch(data_dir, f"HighPriority/{w[81]}/{w[82]}.srt")], "now").added[0]
    two = store.insert([touch(data_dir, f"GoalContent/Extra/{w[81]}/{w[83]}.srt")], "goal").added[0]
    store.rename_work(_work(store, two), w[81])
    assert sorted([_work(store, one), _work(store, two)]) in store.same_titles()
    k = _work(store, one)
    store.merge_works(k, [_work(store, two)])
    assert _work(store, two) == k and store.same_titles() == [], "the merge moved the item and cleared the pair"
    row = store._work_row(k)
    assert row["title"] not in json.loads(row["titles"]), "the kept name is not listed as one of its other titles"
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_merge_with_nothing_to_merge_returns_none_and_writes_nothing(language):
    """A merge that names only the kept work, or no other work at all, is no change: it returns None and the library's
    state version does not move (nothing to undo, nothing to tell the other windows)."""
    store = migrated(language, shows=2, episodes=2)
    try:
        shows = [i for i in store.ids("goal") if store.item(i)["parent_folder"]]
        wa = _work(store, shows[0])
        v = store.meta()["state_version"]
        assert store.merge_works(wa, [wa]) is None
        assert store.merge_works(wa, []) is None
        assert store.meta()["state_version"] == v
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_renaming_an_automatic_title_to_its_own_text_still_makes_it_the_users(language):
    """03 §3.3 #2: the user's name counts even when the text is unchanged. The title must stop following records
    (`title_by_user` 1); only a second rename to the same text is nothing to do, since the name is already the user's."""
    store = migrated(language, shows=2, episodes=2)
    shows = [i for i in store.ids("goal") if store.item(i)["parent_folder"]]
    wa = _work(store, shows[0])
    row = store._work_row(wa)
    assert row["title_by_user"] == 0
    assert store.rename_work(wa, row["title"]) is not None
    row = store._work_row(wa)
    assert row["title_by_user"] == 1 and row["title"] not in json.loads(row["titles"])
    assert store.rename_work(wa, row["title"]) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_merging_works_forgets_only_the_keep_apart_answers_that_name_the_merged_away_title(language):
    """05 §5.3: *Same title as …* drops the *Keep apart* answers that named a title it merged away; the answers about
    the titles that stay are kept, so those titles are still never joined by a name alone."""
    store = migrated(language, shows=3, episodes=2)
    try:
        shows = store.ids("goal") + store.ids("soon")
        ws = sorted({_work(store, i) for i in shows if store.item(i)["parent_folder"]})[:3]
        assert len(ws) == 3
        a, b, c = ws
        assert store.keep_apart([a, b, c])
        store.merge_works(a, [b])
        assert json.loads(store.meta()["kept_apart"]) == [[a, c]]
    finally:
        store.close()


def _three_titles(store):
    shows = store.ids("goal") + store.ids("soon")
    ws = sorted({_work(store, i) for i in shows if store.item(i)["parent_folder"]})[:3]
    assert len(ws) == 3
    return ws


@pytest.mark.parametrize("language", LANGUAGES)
def test_undoing_same_title_as_gives_back_the_keep_apart_answers_it_dropped_byte_for_byte(language):
    """KEEP-APART s2: *Same title as …* (`merge_works`) drops the *Keep apart* answers naming the title it merged away;
    its Undo gives both titles back, so it gives those answers back too — the list as it was, byte for byte (before the
    fix the drop was written outside the Change, and the Undo left the two titles with their answers gone)."""
    store = migrated(language, shows=3, episodes=2)
    try:
        a, b, c = _three_titles(store)
        assert store.keep_apart([a, b, c])
        before = store.meta()["kept_apart"]
        change = store.merge_works(a, [b])
        assert json.loads(store.meta()["kept_apart"]) == [[a, c]]
        store.undo(change)
        assert store.meta()["kept_apart"] == before
        assert [[a, b], [a, c], [b, c]] == json.loads(before)
        # the kept title named among the others is never merged away: its own answer about c stands
        store.merge_works(a, [a, b])
        assert json.loads(store.meta()["kept_apart"]) == [[a, c]]
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_answer_given_after_same_title_as_stays_through_its_undo(language):
    """KEEP-APART s2: a *Keep apart* answer given after the merge is the learner's newer word: the Undo gives the dropped
    answers back pair by pair beside it and never takes it out."""
    store = migrated(language, shows=4, episodes=2)
    try:
        shows = store.ids("goal") + store.ids("soon")
        a, b, c, d = sorted({_work(store, i) for i in shows if store.item(i)["parent_folder"]})[:4]
        assert store.keep_apart([a, b, c])
        change = store.merge_works(a, [b])
        assert store.keep_apart([a, c]) is False, "already kept apart: nothing new"
        assert store.keep_apart([a, d])                         # his newer answer, after the merge
        store.undo(change)
        after = json.loads(store.meta()["kept_apart"])
        assert [a, d] in after, "the answer given since stays"
        assert sorted(after) == sorted([[a, b], [a, c], [b, c], [a, d]]), "each dropped answer back, once"
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_title_joined_onto_another_keeps_and_gives_back_the_kept_titles_own_keep_apart_answers(language):
    """KEEP-APART s2: *Same show as…* (`join(how="titles")`) drops the answers naming the title it merged away — and
    only those: the kept title's answer about a third title still stands (as `merge_works` keeps it), and the join's
    one Undo gives the dropped answers back byte for byte (before the fix the join dropped the kept title's answers too,
    outside the Change)."""
    store = migrated(language, shows=3, episodes=4)
    try:
        store.set_soon_line(len(store.ids("now")))
        shows = [i for i in store.ids("goal") if store.item(i)["parent_folder"]]
        wa = _work(store, shows[0])
        b = next(i for i in shows if _work(store, i) != wa)
        wb = _work(store, b)
        wc = next(w for w in _three_titles(store) if w not in (wa, wb))
        assert store.keep_apart([wa, wb, wc])
        before = store.meta()["kept_apart"]
        change = store.join([_piece(store, shows[0]), _piece(store, b)], how="titles")
        assert change is not None and change.works is not None
        assert json.loads(store.meta()["kept_apart"]) == [sorted([wa, wc])], "his answer about the third title stands"
        store.undo(change)
        assert store.meta()["kept_apart"] == before
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_undoing_a_rename_puts_the_search_key_back_and_leaves_a_newer_rename(language):
    """Undoing a rename by the value check: the undone name stops finding the title (its search key is taken back),
    and undoing an older rename leaves the newer rename's name in place (the title still holds what that undo wrote)."""
    store = migrated(language, shows=2, episodes=4)
    try:
        w = names(language)
        shows = [i for i in store.ids("goal") if store.item(i)["parent_folder"]]
        wa = _work(store, shows[0])
        # the search key follows the rename, and the undo takes it back
        r = store.rename_work(wa, w[84])
        assert store.search(w[84])[0] == [wa]
        store.undo(r)
        assert store.search(w[84])[0] == []
        # an older rename is undone after a newer one: the newer name stays, the undo does not write over it
        r1 = store.rename_work(wa, w[84])
        store.rename_work(wa, w[85])
        store.undo(r1)
        assert store._work_row(wa)["title"] == w[85]
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_three_way_same_title_group_stays_asked_until_every_pair_is_kept_apart(language):
    """05 §5.3: three works sharing one title stay *Same title?* while only one pair is kept apart (the other two
    may still be the same work); the group leaves the list only once every pair has been kept apart."""
    store = migrated(language, shows=1, episodes=2)
    data_dir, _u = roots(language)
    w = names(language)
    ids = [store.insert([touch(data_dir, f"GoalContent/{w[k]}.srt")], "goal").added[0] for k in (81, 82, 83)]
    works = [_work(store, i) for i in ids]
    assert len(set(works)) == 3
    for work in works:
        store.rename_work(work, w[81])
    assert sorted(works) in store.same_titles()
    assert store.keep_apart(works[:2])
    assert sorted(works) in store.same_titles(), "one kept-apart pair does not settle the whole group"
    assert store.keep_apart([works[0], works[2]])
    assert store.keep_apart([works[1], works[2]])
    assert store.same_titles() == []
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_search_limited_to_some_tiers_returns_only_items_in_those_tiers(language):
    """05 §5.3: a search limited to some tiers gives only the files in those tiers, whatever the query finds; the
    whole-tier search still finds them. Why: the window's tier filter must not drop or leak items when a subset is
    asked for (a subset takes its own filter path, a full set does not)."""
    store = migrated(language, shows=2, episodes=2)
    try:
        x = store.ids("now")[0]
        title = store.item(x)["title"]
        assert x in store.search(title)[1], "precondition: the file is found by its title"
        works, items = store.search(title, tiers=("goal",))
        assert x not in items, "a Current file is not returned by a 6+ Months-only search"
        assert x in store.search(title, tiers=("now",))[1]
        goal_works = {_work(store, i) for i in store.ids("goal")}
        assert _work(store, x) not in goal_works, "precondition: no 6+ Months file shares the file's work"
        assert set(works) <= goal_works, "a 6+ Months-only search lists only works holding a 6+ Months file"
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_after_show_reads_the_newest_pairing_and_goes_after_the_episode_before_it(language):
    """`place --where after-show` reads an item's newest pairing (paired_at DESC) and goes right after the title's
    episode before that one in Current. Reading the oldest pairing (episode 4) puts it after episode 3; a rule that
    counts a same-numbered episode as earlier (episode 2) puts it after episode 2. Both are wrong: after episode 1."""
    store = migrated(language, shows=2, episodes=4)
    try:
        store.set_soon_line(len(store.ids("now")))
        s = next(i for i in store.ids("soon") if store.item(i)["parent_folder"])
        mates = [i for i in store.ids("soon") if _work(store, i) == _work(store, s)]
        assert len(mates) == 4
        assert not [i for i in store.ids("now") if _work(store, i) == _work(store, s)], "its title has no item in Current"
        m0, m1, m2, m3 = mates
        store.move([m3], "goal")
        rec = lambda n: json.dumps({"show": {"episode": n}})
        with store._writing():
            store.conn.executemany("INSERT INTO pairings (content_key, item_id, pairing, paired_at) VALUES (?, ?, ?, ?)",
                                   [("e1", m0, rec(1), "2026-01-01T00:00:00"),
                                    ("e2", m1, rec(2), "2026-01-01T00:00:00"),
                                    ("e3", m2, rec(3), "2026-01-01T00:00:00"),
                                    ("old", m3, rec(4), "2026-01-01T00:00:00"),
                                    ("new", m3, rec(2), "2026-06-01T00:00:00")])
        store.place([m3], "after-show")
        soon = store.ids("soon")
        assert soon[soon.index(m0) + 1] == m3, "after episode 1, the episode before its newest pairing (2)"
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_taking_cards_out_after_finish_bumps_pins_version_and_restamps_the_feed(language):
    """The later click wins (G2.2-8): *Take its new cards out* after Finish ends the pin, bumps
    `pins_version`, and stamps the item in the feed, so a window reading the feed by its last version sees the change."""
    store = migrated(language)
    try:
        b = store.ids("now")[0]
        store.pin([b])
        store.finish([b])
        pv = store.meta()["pins_version"]
        first = store.read_feed()
        later = store.finish([b], keep_cards=False)                 # the toast's button, after Finish
        assert later is not None
        assert store.meta()["pins_version"] == pv + 1
        rows = {r["id"]: r for r in store.read_feed(first["version"], first["epoch"])["items"]}
        assert b in rows and rows[b]["pinned"] is None and rows[b]["in_learning_order"] == 0
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_drop_a_finishing_rule_places_keeps_its_cards_and_its_pin(language):
    """05 §5.12: a rule that sends a drop to Finished only moves it there: its cards stay in the learning order and a
    pin it already has stays (taking the cards out is the user's later click, never a rule's)."""
    store = migrated(language, shows=2, episodes=3)
    data_dir, _u = roots(language)
    w = names(language)
    rules = {"my-tool": "finished", "another": "wait"}
    try:
        path = touch(data_dir, f"{ls.HATO_FOLDER}/{w[97]}.srt")
        waiting = store.register(path, _record("r4", producer="another"), rules=rules)
        item = waiting.added[0]
        assert store.ids("arrivals") == [item], "precondition: it waits in New arrivals"
        stamp = "20261010120000"
        with store._writing():                                   # a pin given by hand while it waited
            store.conn.execute("UPDATE items SET pinned = ? WHERE id = ?", (stamp, item))
        store.register(path, _record("r4", producer="my-tool"), rules=rules)
        assert store.item(item)["tier"] == "graduated"
        assert store.item(item)["in_learning_order"] == 1, "the rule took its cards out of the learning order"
        assert store.item(item)["pinned"] == stamp, "the rule took its pin away"
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_item_waiting_in_new_arrivals_keeps_its_text_and_is_never_counted(language):
    """05 §5.10: an item waiting in New arrivals keeps its text (the kept list) and is never counted toward the
    analysis. Why: the kept list reads the arrivals tier too; leaving it out drops the text of every waiting drop."""
    store = migrated(language, shows=2, episodes=3)
    data_dir, _u = roots(language)
    w = names(language)
    try:
        waits = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[98]}.srt"), _record("r5", producer="another"),
                               rules={"another": "wait"})
        assert store.ids("arrivals") == waits.added
        rel = store.item(waits.added[0])["rel_path"]
        counted, kept, _aside = store.text_lists()
        assert rel in kept and rel not in counted
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_locked_cache_cover_gets_no_fetch_time(language):
    """A cover the user locked is the user's choice, not a download to refresh: even when its path is a cache file, a
    locked cover stores no fetch time (only an unlocked fetch stamps one)."""
    store = migrated(language)
    try:
        work = _work(store, store.ids("now")[0])
        store.set_cover(work, "anilist", ref="2", path="cache:2.jpg", locked=True)
        row = store._work_row(work)
        assert row["cover_locked"] == 1 and row["cover_fetched_at"] is None
    finally:
        store.close()


def test_a_channels_wait_rule_wins_over_its_producers_own_rule():
    """05 §5.12: a channel's `wait` line is read before its producer's own line, and `wait` stops the search: the
    drop waits in New arrivals even though YouTube as a whole is set to goal. A channel with no line of its own still
    takes the producer's goal (the control)."""
    rules = {"youtube": "goal", "youtube:UCW": "wait"}
    assert ls._rule_for({"producer": "youtube", "channel_id": "UCW"}, rules) is None
    assert ls._rule_for({"producer": "youtube", "channel_id": "UCX"}, rules) == ("youtube", "goal")


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_channels_wait_rule_keeps_its_drop_in_new_arrivals_when_its_producer_is_goal(language):
    """05 §5.12: the same rule through `register`: a channel's `wait` line is read before its producer's `goal` line,
    so the drop is no rule's and stays in New arrivals, not Goal. A channel with no line of its own still takes goal
    (the control)."""
    store = migrated(language, shows=2, episodes=3)
    try:
        data_dir, _u = roots(language)
        w = names(language)
        rules = {"youtube": "goal", "youtube:UCW": "wait"}
        waits = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[130]}.srt"),
                               _record("w1", producer="youtube", channel_id="UCW"), rules=rules)
        assert getattr(waits, "rule", None) is None and store.item(waits.added[0])["tier"] == "arrivals"
        assert waits.added[0] not in store.ids("goal")
        goes = store.register(touch(data_dir, f"{ls.HATO_FOLDER}/{w[131]}.srt"),
                              _record("w2", producer="youtube", channel_id="UCX"), rules=rules)
        assert goes.rule == "goal" and store.ids("goal")[-1] == goes.added[0]     # (no order: the end, Kura-SO)
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_seed_rebuild_merges_two_works_on_one_anilist_id_into_the_lower_one(language):
    """Unit-tests the seeding pass (`_seed_schema2`, which the upgrade and the rebuild from the copy run): a pairing
    that names an AniList id another work holds merges the two works — the lower id is kept, the dropped work's row is
    deleted and its items move to the kept work, and the kept work takes the dropped work's AniList id and YouTube
    channel (each a rule of its own, pinned together here)."""
    store = migrated(language, shows=2, episodes=2)
    try:
        items = [i for t in ls.TIERS for i in store.ids(t)]
        wa = min(_work(store, i) for i in items if store.item(i)["parent_folder"])     # the lower work: a show
        wb = min(_work(store, i) for i in items if _work(store, i) > wa)
        a = next(i for i in items if _work(store, i) == wa and store.item(i)["parent_folder"])   # the pairing's item
        b_items = [i for i in items if _work(store, i) == wb]
        with store._writing():
            store.conn.execute("UPDATE works SET anilist_id = NULL, youtube_channel = NULL WHERE id = ?", (wa,))
            store.conn.execute("UPDATE works SET anilist_id = 4242, youtube_channel = 'UCdrop' WHERE id = ?", (wb,))
            store.conn.execute(
                "INSERT INTO pairings (content_key, item_id, pairing, paired_at) VALUES ('k-merge', ?, '{\"anilist_id\": 4242}', 't')",
                (a,))
        with store._writing():
            ls._seed_schema2(store, int(store.meta()["state_version"]))
        assert store.conn.execute("SELECT 1 FROM works WHERE id = ?", (wb,)).fetchone() is None
        assert all(_work(store, i) == wa for i in b_items)
        assert store.conn.execute("SELECT anilist_id, youtube_channel FROM works WHERE id = ?", (wa,)).fetchone() == \
            (4242, "UCdrop")
        assert ls._works_ok(store.conn) is None
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_finished_import_copies_and_leaves_every_source_file_where_it_was(language, tmp_path):
    """05 §5.8: the importer copies, never moves — a season folder and a single file picked from outside the library
    stay where they were after the copy (a move would leave only the empty folder)."""
    store = migrated(language)
    try:
        data_dir, _u = roots(language)
        w = names(language)
        outside = tmp_path / "finished-sources"
        season = outside / w[90]
        season.mkdir(parents=True)
        for n in (1, 2):
            (season / f"{w[90]}_第{n:02d}話.srt").write_text(f"{w[91]} {n}\n", encoding="utf-8")
        single = outside / f"{w[92]}.txt"
        single.write_text(w[93] + "\n", encoding="utf-8")
        copied = ls.copy_into_finished(data_dir, [str(season), str(single)])
        assert len(copied) == 3
        assert os.path.exists(os.path.join(data_dir, "Graduated", w[90], f"{w[90]}_第01話.srt")), \
            "the season's first episode is copied under Graduated/ with its folder name"
        assert os.path.exists(os.path.join(data_dir, "Graduated", w[90], f"{w[90]}_第02話.srt")), \
            "the season's second episode is copied under Graduated/ with its folder name"
        assert os.path.exists(os.path.join(data_dir, "Graduated", f"{w[92]}.txt")), \
            "the single file is copied under Graduated/"
        assert (season / f"{w[90]}_第01話.srt").exists(), "a copy: the user's season files stay where they were"
        assert (season / f"{w[90]}_第02話.srt").exists(), "a copy: the user's season files stay where they were"
        assert single.exists(), "a copy: the user's single file stays where it was"
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_taken_finished_name_copies_as_name_1_and_the_first_copy_stays(language, tmp_path):
    """05 §5.8: a name already taken in Graduated/ copies as `name_1.ext` (the next free number, one step at a time);
    the first copy is left exactly as it was copied."""
    store = migrated(language)
    try:
        data_dir, _u = roots(language)
        w = names(language)
        single = tmp_path / f"{w[92]}.txt"
        single.write_text(w[93] + "\n", encoding="utf-8")
        first = ls.copy_into_finished(data_dir, [str(single)])
        # Rewrite the source with different words before the second copy, so an overwrite of the first copy with
        # the source's new bytes shows (identical bytes would hide it).
        single.write_text(w[91] + "\n", encoding="utf-8")
        second = ls.copy_into_finished(data_dir, [str(single)])
        assert first == [f"Graduated/{w[92]}.txt"]
        assert second == [f"Graduated/{w[92]}_1.txt"], "the next free number is _1, not _2"
        first_copy = os.path.join(data_dir, "Graduated", f"{w[92]}.txt")
        second_copy = os.path.join(data_dir, "Graduated", f"{w[92]}_1.txt")
        assert os.path.exists(first_copy) and os.path.exists(second_copy)
        with open(first_copy, encoding="utf-8") as handle:
            assert handle.read() == w[93] + "\n"
        with open(second_copy, encoding="utf-8") as handle:
            assert handle.read() == w[91] + "\n"
    finally:
        store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_cancel_between_files_stops_the_finished_copy(language, tmp_path):
    """05 §5.8 (cancel): `cancel()` returning True stops the copying between files; the file already copied stays
    copied, and the next one is never started. Why: a user who presses Cancel on a season must not get the rest."""
    store = migrated(language)
    try:
        data_dir, _u = roots(language)
        w = names(language)
        season = tmp_path / "finished-before" / w[90]
        season.mkdir(parents=True)
        for n in (1, 2):
            (season / f"{w[90]}_第{n:02d}話.srt").write_text(f"{w[91]} {n}\n", encoding="utf-8")
        done = []
        out = ls.copy_into_finished(data_dir, [str(season)], progress=lambda d, t: done.append(d),
                                    cancel=lambda: len(done) >= 1)
        assert len(out) == 1, "cancel after the first file: the second is never copied"
        assert len(os.listdir(os.path.join(data_dir, "Graduated", w[90]))) == 1
    finally:
        store.close()
