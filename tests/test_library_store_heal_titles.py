"""Finished's rows named by a path, cut, or one show split in two (FINISHED-ROWS; Sonic's Finished on 12-13: a show
cut at 60 characters beside its whole name, `Overlord/S01/Overlord S1 (01-13)` as a title with no cover, hato's second
cour beside the learner's own season, books named with a download site's tag). Sonic ruled: fix the rule, and repair
the titles already made once, with Undo.

- a new folder whose name is a longer one's cut (`extract.NAME_LIMIT`) is that show's title, and the reverse
  (`Store._same_show_folder`);
- hato's drop naming a show no title holds, its video in the learner's own season folder, joins the ONE title beside
  it — never in a source's top folder (`Downloads`: loose files of many shows), never another season's
  (`Store._beside_show`), in both orders hato and the disk sync meet;
- a book's title is its file's name, uncut, without the shop's tag (`library_store.book_name`);
- `Store.heal_titles`, the helper's one-time repair: path titles, book tags, cut names, an id beside its cover's title,
  one show by today's key, hato's titles beside one title — each refused for the learner's own answers (his name, his
  group, *Keep apart*, two ids, two types); once (a mark); ONE Undo back to the rows as they were, the mark kept.

What a wrong answer costs: one show in two rows of Finished (Connect mining two titles, a cover missing), or two shows
made one, or the learner's own name / group / answer undone by a repair nobody asked for. Every store test runs for
Japanese and Chinese with real texts from tests/Test Resources/ (invented show names in his rows' shapes, never his),
under the per-test SURASURA_TEST_ROOT.
"""
import hashlib
import json
import os

import pytest

from app import extract
from app import library_store as ls
from tests.test_library_store_hato_series import (ANILIST, _arrivals_on, _drop, _record, _season_show, _share,
                                                  _titles, _work)
from tests.test_library_store_same_show import _take, _work_of, _works
from tests.test_library_store_sources import _copied, _empty, _origin, _sha, _source_root  # noqa: F401
from tests.test_library_store_sources import _fresh_module_state  # noqa: F401  (each look a new run of the app)
from tests.test_library_store_support import LANGUAGES, migrated, names, pieces_ok, roots

# made-up show names longer than the folder-name cut, as release groups write them (his row's shape: a long romaji title)
_LONG = {"ja": "Hoshizora Kissa no Tensei Juukishi wa Game Chishiki de Musou suru",
         "zh": "Lanterns of Qinghe and the Night Market Scholar Who Remembered Spring"}


def _cut(language):
    return extract.clean_name(_LONG[language])


def _unmark(store, *keys):
    """The store as a library from before the fix: the one-time marks the test library's own run set taken off."""
    with store._writing():
        for key in keys:
            store.conn.execute("DELETE FROM meta WHERE key = ?", (key,))


def _as_before(store, titles):
    """Titles as the older rules left them ({work id: title}), each searched by it (`_rekey_work`)."""
    with store._command("test_old_titles", "sync") as cmd:
        for wid, title in titles.items():
            store.conn.execute("UPDATE works SET title = ?, titles = '[]' WHERE id = ?", (title, wid))
            store._rekey_work(wid)
        cmd.touch()


def _rows(store):
    """Every row a heal and its Undo touch (the titles, the items' titles, the pairings), as bytes -> its sha256. A
    title's `feed_in` is left out: it is the window's "read me again" version, and an Undo moves it on (the window
    re-reads the titles it put back) — it never goes back."""
    h = hashlib.sha256()
    cols = [r[1] for r in store.conn.execute("PRAGMA table_info(works)") if r[1] != "feed_in"]
    for sql in (f"SELECT {', '.join(cols)} FROM works ORDER BY id", "SELECT id, work_id, tier, ord, piece_id, "
                "rel_path FROM items ORDER BY id", "SELECT * FROM pairings ORDER BY item_id, content_key"):
        for row in store.conn.execute(sql):
            h.update(repr(tuple(row)).encode("utf-8"))
    return h.hexdigest()


def test_the_long_names_here_are_longer_than_the_cut():
    """(The cut tests prove nothing unless the cut changes these names.)"""
    for show in _LONG.values():
        assert len(show) > extract.NAME_LIMIT and extract.clean_name(show) != show


# --------------------------------------------------------------------------- #
# A folder named by a longer name's cut is that show (`_same_show_folder`)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("first", ("whole", "cut"))
def test_a_folder_named_by_the_cut_and_one_by_the_whole_name_are_one_title(language, first):
    """His row: `…Musou sur` (loose files from Downloads, their folder named by the cut) beside `…Musou suru` (the
    show's own folder). Whichever came in first, the second folder's episode is the first's title — never a second
    row."""
    store, data_dir = _empty(language)
    src = _source_root()
    whole, cut = _LONG[language], _cut(language)
    order = (whole, cut) if first == "whole" else (cut, whole)
    with store:
        root = store.add_source(src)
        one = _take(store, language, data_dir, root, src, {order[0]: (11,)}, before_a8=False)[order[0]][0]
        two = _take(store, language, data_dir, root, src, {order[1]: (15,)}, before_a8=False)[order[1]][0]
        assert _work_of(store, one) == _work_of(store, two)
        assert pieces_ok(store) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_name_that_only_starts_like_a_long_name_is_another_show(language):
    """A short name (well under the cut) that a long name starts with is another show: `<show>` beside `<show> Gaiden
    …` stays two titles (only a name the cut could have made counts)."""
    store, data_dir = _empty(language)
    src = _source_root()
    whole = _LONG[language]
    short = whole.split()[0]
    with store:
        root = store.add_source(src)
        one = _take(store, language, data_dir, root, src, {whole: (1,)}, before_a8=False)[whole][0]
        two = _take(store, language, data_dir, root, src, {short: (1,)}, before_a8=False)[short][0]
        assert _work_of(store, one) != _work_of(store, two)


# --------------------------------------------------------------------------- #
# hato's drop naming a new show, beside the learner's season (`_beside_show`)
# --------------------------------------------------------------------------- #
def _seasoned(record, season):
    record["show"]["season"] = season
    return record


def _season_of(store, work, language, show, episode, season, share, n=0, folder_season="Season 02"):
    """hato's drop of the learner's own show, its record naming his title and `season`: the title then says its season.
    -> the item id."""
    title = store.conn.execute("SELECT title FROM works WHERE id = ?", (work,)).fetchone()[0]
    path = _drop(roots(language)[0], title, title, episode)
    video = os.path.join(share, f"{show} ({2021 + n}) [tvdbid-{388200 + n}]", folder_season,
                         f"{show} - {episode:02d}.mkv").replace("\\", "/")
    store.register(path, _seasoned(_record(language, title, episode, anilist=None, video_path=video), season))
    item = store.conn.execute("SELECT id FROM items WHERE rel_key = ?",
                              (ls.path_key(ls.library_rel(roots(language)[0], path)),)).fetchone()[0]
    assert _work(store, item) == work
    return item


def _part_two(store, language, order, share, show, episode, season=1, n=0, folder_season="Season 02", top=False):
    """hato's drop of S01's second cour, named as a show no title holds (`<show> Part 2`, an id none holds), its video
    in the learner's season folder (`top`: straight in the source's folder). -> the item id."""
    data_dir = roots(language)[0]
    series = f"{show} Part 2"
    path = _drop(data_dir, series, series, episode)
    folder = share if top else os.path.join(share, f"{show} ({2021 + n}) [tvdbid-{388200 + n}]", folder_season)
    video = os.path.join(folder, f"{show} - {episode:02d}.mkv").replace("\\", "/")
    if order == "sync_first":
        assert store.sync_disk()["added"], "the sync made its row for hato's copy"
    store.register(path, _seasoned(_record(language, series, episode, anilist=ANILIST + 77, video_path=video), season))
    return store.conn.execute("SELECT id FROM items WHERE rel_key = ?",
                              (ls.path_key(ls.library_rel(data_dir, path)),)).fetchone()[0]


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("order", ("handoff_first", "sync_first"))
def test_hatos_second_cour_beside_the_learners_season_joins_it(language, order):
    """His Mushoku row: the learner's season folder holds E01–E02 with their videos; hato names the next episodes'
    show `<show> Part 2` (a show no title holds) and their videos sit in that same folder. They are his title's —
    never a title of their own — whether the disk sync saw the copy first or not; his title's name unchanged."""
    store = _arrivals_on(migrated(language))
    data_dir, _u = roots(language)
    share = _share()
    show = names(language)[90]
    title = _season_show(store, data_dir, share, language, show, (1, 2))
    before = _titles(store)[title][0]
    items = [_part_two(store, language, order, share, show, e) for e in (13, 14)]
    assert [_work(store, i) for i in items] == [title, title]
    assert _titles(store)[title][0] == before
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("order", ("handoff_first", "sync_first"))
def test_a_drop_whose_video_is_loose_in_the_sources_own_folder_is_a_title_of_its_own(language, order):
    """A source's own folder (his `Downloads`) holds loose videos of many shows: a title whose videos sit there is no
    evidence, and hato's new show is a title of its own."""
    store = _arrivals_on(migrated(language))
    data_dir, _u = roots(language)
    share = _share()
    show = names(language)[91]
    root = store.add_source(share)
    found = []
    for e in (1, 2):                                  # loose in the source's own folder, each beside its video
        origin = _origin(language, share, "", f"{show} - 0{e}.srt", e)
        st = os.stat(origin)
        found.append({"origin": origin, "size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha256": _sha(origin),
                      "show": show, "rel": _copied(data_dir, origin, show),
                      "video_path": os.path.join(share, f"{show} - 0{e}.mkv"), "video_size": 1300000000 + e})
    added = store.take_in(root, found).added
    loose = _work(store, added[0])
    item = _part_two(store, language, order, share, show, 13, top=True)
    assert _work(store, item) != loose
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("order", ("handoff_first", "sync_first"))
def test_another_seasons_drop_beside_the_learners_season_is_a_title_of_its_own(language, order):
    """The title beside the video says season 1 (an episode of it hato named so); hato's new show says season 2:
    another season is another title, its video's folder notwithstanding."""
    store = _arrivals_on(migrated(language))
    data_dir, _u = roots(language)
    share = _share()
    show = names(language)[92]
    title = _season_show(store, data_dir, share, language, show, (1, 2))
    _season_of(store, title, language, show, 3, 1, share)
    item = _part_two(store, language, order, share, show, 1, season=2)
    assert _work(store, item) != title
    store.close()


# --------------------------------------------------------------------------- #
# A book's title (`book_name`, the look's)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("stem,name", (
    ("星降る町の喫茶店 (z-library.sk, 1lib.sk, z-lib.sk)", "星降る町の喫茶店"),
    ("星降る町の喫茶店で働く元勇者の静かな日々と猫の話 第二巻 (z-library.sk, 1lib", "星降る町の喫茶店で働く元勇者の静かな日々と猫の話 第二巻"),
    ("夜市书生 (Z-Lib)", "夜市书生"),
    ("夜市书生 (1lib.sk)", "夜市书生"),
    ("夜市书生（上）", "夜市书生（上）"),           # a book's own brackets stay
    ("Zlib Stories (2019)", "Zlib Stories (2019)"),  # (a word that only starts like the shop's: no tag)
    ("(z-library.sk)", "(z-library.sk)"),          # nothing else left: the name as it is
    ("", ""),
))
def test_a_books_name_loses_a_download_sites_tag_whole_or_cut_only(stem, name):
    assert ls.book_name(stem) == name


def test_a_book_read_where_it_is_is_titled_by_its_uncut_name_without_the_tag():
    """His books: `<long name> (z-library.sk, 1lib.sk, z-lib.sk).epub` — its parts' folder is the name's cut (Windows'
    paths), its title the book's whole name without the shop's tag; the folder's name kept among its names."""
    from tests.test_audiobook_items import NEKO, _epub
    from tests.test_sources_scan import _drive, _look
    language = "ja"
    store, _data = _empty(language)
    with store:
        books = _drive("books")
        long_name = f"{NEKO}と星降る町の喫茶店で働く元勇者の静かな日々"
        epub = _epub(os.path.join(books, f"{long_name} (z-library.sk, 1lib.sk, z-lib.sk).epub"), long_name, language)
        _look(store, language, store.add_source(books), first=True)
        lo = ls.SOURCE_KEY + ls.path_key(os.path.abspath(epub)) + "#"
        (work,) = {w for (w,) in store.conn.execute(
            "SELECT DISTINCT i.work_id FROM pairings p JOIN items i ON i.id = p.item_id WHERE p.content_key >= ? AND "
            "p.content_key < ?", (lo, lo[:-1] + "$"))}
        title, titles = store.conn.execute("SELECT title, titles FROM works WHERE id = ?", (work,)).fetchone()
        assert title == long_name
        assert extract.clean_name(f"{long_name} (z-library.sk, 1lib.sk, z-lib.sk)") in json.loads(titles)


# --------------------------------------------------------------------------- #
# `heal_titles`: the one-time repair, with its Undo
# --------------------------------------------------------------------------- #
def _split_cut(store, language, data_dir, root, src):
    """His row 18 + 19: the cut name's folder and the whole name's, two titles (made before the cut rule). -> (whole,
    cut) work ids."""
    whole, cut = _LONG[language], _cut(language)
    with pytest.MonkeyPatch.context() as patched:
        patched.setattr(ls.Store, "_same_show_folder", lambda self, fk, rel, cache=None, **_kw: None)
        rels = _take(store, language, data_dir, root, src, {whole: (11, 13), cut: (15, 16)}, before_a8=False)
    return _work_of(store, rels[whole][0]), _work_of(store, rels[cut][0])


def _path_titles(store, language, data_dir, root, src, show):
    """His rows 80 + 81: `<show>/S01/<show> S1 (01-13)` and `…/S02/<show> S2 (01-13) (Webrip)`, titled by their paths
    (the old `folder_title`). -> {work id: path}."""
    paths = [f"{show}/S01/{show} S1 (01-13)", f"{show}/S02/{show} S2 (01-13) (Webrip)"]
    rels = _take(store, language, data_dir, root, src, {p: (1, 2) for p in paths}, before_a8=False)
    old = {_work_of(store, rels[p][0]): p for p in paths}
    _as_before(store, old)
    return old


def _id_and_cover(store, language, data_dir, root, src, show, long_title, aid=207329):
    """His rows 3 + 76: the learner's `<show>` (no id, its auto AniList cover 207329) and a title of that show's long
    name holding the id 207329. -> (his, the id's) work ids."""
    with pytest.MonkeyPatch.context() as patched:            # (two titles, as a store made before today's rules)
        patched.setattr(ls.Store, "_same_show_folder", lambda self, fk, rel, cache=None, **_kw: None)
        rels = _take(store, language, data_dir, root, src, {show: (1,), long_title: (2,)}, before_a8=False)
    his, ids = _work_of(store, rels[show][0]), _work_of(store, rels[long_title][0])
    assert his != ids
    with store._command("test_ids", "sync") as cmd:
        store.conn.execute("UPDATE works SET cover_source = 'anilist', cover_ref = ?, cover_locked = 0 "
                           "WHERE id = ?", (str(aid), his))
        store.conn.execute("UPDATE works SET anilist_id = ? WHERE id = ?", (aid, ids))
        cmd.touch()
    return his, ids


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_repair_names_path_titles_by_their_folders_and_keeps_the_path_findable(language):
    """`Overlord/S01/Overlord S1 (01-13)` → `<show> Season 1`, the S02 one `<show> Season 2` — the path kept among its
    names; nothing else of the titles or items changes."""
    store, data_dir = _empty(language)
    src = _source_root()
    show = names(language)[80]
    with store:
        root = store.add_source(src)
        old = _path_titles(store, language, data_dir, root, src, show)
        _unmark(store, ls.TITLES_HEALED)
        places = store.conn.execute("SELECT id, work_id, tier, ord, piece_id FROM items ORDER BY id").fetchall()
        assert store.heal_titles() is not None
        works = _works(store)
        assert sorted(works[w][0] for w in old) == [f"{show} Season 1", f"{show} Season 2"]
        assert all(old[w] in works[w][1] for w in old)
        assert store.conn.execute("SELECT id, work_id, tier, ord, piece_id FROM items ORDER BY id").fetchall() == places
        assert store.search(old[next(iter(old))])[0] == [next(iter(old))]


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_repair_joins_a_cut_name_into_its_whole_names_title(language):
    """`…Musou sur` (Ep 15–16) beside `…Musou suru` (Ep 11, 13): one title, the whole name's, every episode in it."""
    store, data_dir = _empty(language)
    src = _source_root()
    with store:
        root = store.add_source(src)
        whole, cut = _split_cut(store, language, data_dir, root, src)
        assert whole != cut
        _unmark(store, ls.TITLES_HEALED)
        assert store.heal_titles() is not None
        works = _works(store)
        assert cut not in works and works[whole][0] == _LONG[language] and _cut(language) in works[whole][1]
        assert {w for (w,) in store.conn.execute("SELECT DISTINCT work_id FROM items")} == {whole}
        assert pieces_ok(store) is None


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_repair_gives_the_ids_title_to_the_one_whose_anilist_cover_is_that_id(language):
    """`Chii Fuyo` (his, cover 207329, no id) + hato's long title holding 207329: one title — his name kept, the id
    with it."""
    store, data_dir = _empty(language)
    src = _source_root()
    w = names(language)
    with store:
        root = store.add_source(src)
        his, ids = _id_and_cover(store, language, data_dir, root, src, w[81], f"{w[81]} {w[82]} {w[83]}")
        _unmark(store, ls.TITLES_HEALED)
        assert store.heal_titles() is not None
        works = _works(store)
        assert ids not in works and works[his][0] == w[81]
        assert store.conn.execute("SELECT anilist_id FROM works WHERE id = ?", (his,)).fetchone()[0] == 207329


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_repair_joins_one_show_by_todays_key(language):
    """`Tetsunabe no Jan!` (Library) + `Tetsunabe no Jan` (a later import, after the first join had run): one title,
    the longer name kept."""
    store, data_dir = _empty(language)
    src = _source_root()
    show = names(language)[84]
    with store:
        root = store.add_source(src)
        rels = _take(store, language, data_dir, root, src, {f"{show}!": (1, 2), show: (3,)})
        bang, plain = _work_of(store, rels[f"{show}!"][0]), _work_of(store, rels[show][0])
        assert bang != plain
        _unmark(store, ls.TITLES_HEALED)
        assert store.heal_titles() is not None
        works = _works(store)
        assert plain not in works and works[bang][0] == f"{show}!"


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_repair_joins_hatos_title_beside_one_title_and_undo_brings_it_back(language, monkeypatch):
    """His Mushoku row: hato's `<show> Part 2` drops already a title of their own (made before `_beside_show`), their
    videos in his season folder. The repair gives them to his title; ONE Undo puts the rows back byte for byte, and the
    mark stays set (the next helper run never redoes it)."""
    store = _arrivals_on(migrated(language))
    data_dir, _u = roots(language)
    share = _share()
    show = names(language)[93]
    title = _season_show(store, data_dir, share, language, show, (1, 2))
    with monkeypatch.context() as patched:
        patched.setattr(ls.Store, "_beside_show", lambda *a, **k: None)
        items = [_part_two(store, language, "handoff_first", share, show, e) for e in (13, 14)]
    split = {_work(store, i) for i in items}
    assert len(split) == 1 and title not in split, "the report's state"
    _unmark(store, ls.TITLES_HEALED)
    before = _rows(store)
    change = store.heal_titles()
    assert change is not None
    assert [_work(store, i) for i in items] == [title, title]
    assert store.heal_titles() is None, "once"
    store.undo(change)
    assert _rows(store) == before
    assert store.meta().get(ls.TITLES_HEALED), "the mark kept after Undo"
    assert store.heal_titles() is None
    assert pieces_ok(store) is None
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_repair_leaves_the_learners_answers_alone(language):
    """Never his own: a cut-name title he named, a pair he grouped, a pair he kept apart, two ids (two shows), a book
    beside a show — each stays as it was; a pair of the same signs with none of his answers beside them is joined."""
    store, data_dir = _empty(language)
    src = _source_root()
    w = names(language)
    with store:
        root = store.add_source(src)
        rels = _take(store, language, data_dir, root, src, {f"{w[s]}{b}": (1,) for s in range(85, 90) for b in "!~"})
        ids = {k: _work_of(store, r[0]) for k, r in rels.items()}
        pair = lambda s: (ids[f"{w[s]}!"], ids[f"{w[s]}~"])
        _unmark(store, ls.SHOWS_JOINED)
        store.rename_work(pair(85)[1], w[95])                                 # his name on one
        pieces = [store.item(store.item_id(rels[f"{w[86]}{b}"][0]))["piece_id"] for b in "!~"]
        assert store.join(pieces, how="group") is not None                    # his group
        assert store.keep_apart(list(pair(87)))                               # kept apart by him
        with store._command("test_ids", "sync") as cmd:                       # two ids: two shows
            store.conn.execute("UPDATE works SET anilist_id = 101 WHERE id = ?", (pair(88)[0],))
            store.conn.execute("UPDATE works SET anilist_id = 202 WHERE id = ?", (pair(88)[1],))
            cmd.touch()
        store.set_media_type([pair(89)[0]], "book")                           # two types
        store.set_media_type([pair(89)[1]], "anime")
        whole, cut = _split_cut(store, language, data_dir, root, src)         # the one with none of his answers
        _unmark(store, ls.TITLES_HEALED)
        assert store.heal_titles() is not None
        works = _works(store)
        assert all(a in works and b in works for a, b in map(pair, (85, 86, 87, 88, 89)))
        assert works[pair(85)[1]][0] == w[95]
        assert cut not in works and whole in works


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_repair_is_the_helpers_and_runs_once(language):
    """The helper's run (`maintain`, after the other one-time fixes) repairs his library the first time, sets the mark,
    and a library with nothing to repair gets only the mark."""
    store, data_dir = _empty(language)
    src = _source_root()
    user_files_dir = store.user_files_dir
    with store:
        root = store.add_source(src)
        whole, cut = _split_cut(store, language, data_dir, root, src)
        _unmark(store, ls.TITLES_HEALED)
    store.close()
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    again = ls.open_store(language, data_dir, user_files_dir)
    try:
        assert cut not in _works(again) and again.meta().get(ls.TITLES_HEALED)
        assert again.heal_titles() is None
    finally:
        again.close()
    empty, _d = _empty(language)
    with empty:
        assert empty.meta().get(ls.TITLES_HEALED), "nothing to repair: the mark alone"


# --------------------------------------------------------------------------- #
# The drill: a store shaped like his (FINISHED-ROWS s1's rows; invented names)
# --------------------------------------------------------------------------- #
def _book_names(language):
    """His books' three shapes: the tag whole after a short name (26), the cut inside the tag (41, 43, 46, 47: the name
    ~46 characters), the cut inside the name (a name past the cut)."""
    w = names(language)
    long = f"{w[41]}{w[42]}{w[43]}{w[44]}" * 6
    return w[26], long[:46].strip(), long[:80].strip()


def _his_store(language, monkeypatch):
    """One store holding each of his rows' shapes: 18/19 (a cut name beside its whole name), 80–82 (path titles), 35 (a
    show folder of its own: nothing to repair), 3/76 (an id beside its cover's title), 55/73 (`S2` / `Season 2`, the
    id beside its cover), 16/52 (`<show>!` / `<show>`), 50/78 (hato's second cour beside his season), 26/41 (books
    titled with the shop's tag, whole or cut, or cut themselves). -> (store, {his row: work id})."""
    from tests.test_audiobook_items import _epub
    from tests.test_sources_scan import _look
    store, data_dir = _empty(language)
    src = _source_root()
    w = names(language)
    root = store.add_source(src)
    rows = {}
    rows["18/19"] = _split_cut(store, language, data_dir, root, src)
    rows["80-82"] = tuple(_path_titles(store, language, data_dir, root, src, w[80]))
    rels = _take(store, language, data_dir, root, src, {w[35]: (1, 2)}, before_a8=False)
    rows["35"] = (_work_of(store, rels[w[35]][0]),)
    rows["3/76"] = _id_and_cover(store, language, data_dir, root, src, w[81], f"{w[81]} {w[82]} {w[83]}")
    rows["55/73"] = _id_and_cover(store, language, data_dir, root, src, f"{w[55]} S2", f"{w[55]} Season 2", 176314)
    rels = _take(store, language, data_dir, root, src, {f"{w[16]}!": (1, 2), w[16]: (3,)})
    rows["16/52"] = (_work_of(store, rels[f"{w[16]}!"][0]), _work_of(store, rels[w[16]][0]))
    share = _share("anime")
    title = _season_show(store, data_dir, share, language, w[50], (1, 2))
    with monkeypatch.context() as patched:
        patched.setattr(ls.Store, "_beside_show", lambda *a, **k: None)
        items = [_part_two(store, language, "handoff_first", share, w[50], e) for e in (13, 14)]
    rows["50/78"] = (title, _work(store, items[0]))
    books = _source_root("books")
    tagged = []
    for n, name in enumerate(_book_names(language)):
        epub = _epub(os.path.join(books, f"{name} (z-library.sk, 1lib.sk, z-lib.sk).epub"), name, language,
                     repeat=20 + n)                     # (other bytes: one book's parts are never the other's)
        tagged.append((epub, extract.clean_name(f"{name} (z-library.sk, 1lib.sk, z-lib.sk)")))
    _look(store, language, store.add_source(books), first=True)
    book_works = []
    for epub, old in tagged:
        lo = ls.SOURCE_KEY + ls.path_key(os.path.abspath(epub)) + "#"
        (wid,) = {x for (x,) in store.conn.execute(
            "SELECT DISTINCT i.work_id FROM pairings p JOIN items i ON i.id = p.item_id WHERE p.content_key >= ? AND "
            "p.content_key < ?", (lo, lo[:-1] + "$"))}
        _as_before(store, {wid: old})                    # as 3.0.27 titled it: its folder's (cut) name, the tag in it
        book_works.append(wid)
    rows["26/41"] = tuple(book_works)
    _unmark(store, ls.TITLES_HEALED)
    return store, rows


def _table(store, rows):
    """{his row: [(work id, title, episodes) of each of its works still there]}."""
    out = {}
    for row, ids in rows.items():
        out[row] = [(wid,) + tuple(store.conn.execute(
            "SELECT w.title, (SELECT COUNT(*) FROM items i WHERE i.work_id = w.id) FROM works w WHERE w.id = ?",
            (wid,)).fetchone() or ("(joined)", 0)) for wid in ids]
    return out


@pytest.mark.parametrize("language", LANGUAGES)
def test_a_store_shaped_like_his_heals_in_one_change_and_one_undo_puts_every_row_back(language, monkeypatch):
    """The drill: every one of his rows' shapes in one store; ONE repair heals each (a split → one title holding every
    episode, a path / tagged title → its name), leaves the row with nothing to repair as it was, and ONE Undo puts
    every row back byte for byte, the mark kept. (`-s` prints his rows before | after.)"""
    store, rows = _his_store(language, monkeypatch)
    with store:
        before, table = _rows(store), _table(store, rows)
        episodes = {row: sum(n for _w, _t, n in works) for row, works in table.items()}
        change = store.heal_titles()
        assert change is not None
        after = _table(store, rows)
        for row in rows:
            print(ascii(f"{language} {row}: {table[row]} | {after[row]}"))   # (a console of any code page)
            live = [(t, n) for _w, t, n in after[row] if t != "(joined)"]
            assert sum(n for _t, n in live) == episodes[row], "no episode lost"
            assert len(live) == (len(rows[row]) if row in ("80-82", "35", "26/41") else 1), row
        w = names(language)
        assert sorted(t for _w, t, _n in after["80-82"]) == [f"{w[80]} Season 1", f"{w[80]} Season 2"]
        assert after["35"] == table["35"]
        assert [t for _w, t, _n in after["26/41"]] == list(_book_names(language))
        assert [t for _w, t, _n in after["18/19"] if t != "(joined)"] == [_LONG[language]]
        assert pieces_ok(store) is None
        store.undo(change)
        assert _rows(store) == before and _table(store, rows) == table
        assert store.meta().get(ls.TITLES_HEALED) and store.heal_titles() is None


# --- the review's two (Haiku lenses, refuters confirmed): an answer carried by an earlier join, a show another holds
@pytest.mark.parametrize("language", LANGUAGES)
def test_a_keep_apart_carried_by_an_earlier_join_in_the_repair_still_holds(language):
    """He kept hato's long-titled title apart from `<show>!`; the repair's id step joins that title into his `<show>`
    (its cover's id), so his answer is now about `<show>` — and the show-key step that follows never joins `<show>!`
    into it."""
    store, data_dir = _empty(language)
    src = _source_root()
    w = names(language)
    with store:
        root = store.add_source(src)
        his, ids = _id_and_cover(store, language, data_dir, root, src, w[81], f"{w[81]} {w[82]} {w[83]}")
        with pytest.MonkeyPatch.context() as patched:
            patched.setattr(ls.Store, "_same_show_folder", lambda self, fk, rel, cache=None, **_kw: None)
            rels = _take(store, language, data_dir, root, src, {f"{w[81]}!": (3,)}, before_a8=False)
        bang = _work_of(store, rels[f"{w[81]}!"][0])
        assert store.keep_apart([ids, bang])
        _unmark(store, ls.TITLES_HEALED)
        assert store.heal_titles() is not None
        works = _works(store)
        assert ids not in works, "the id's title joined his"
        assert bang in works and his in works, "his answer, carried to his title, holds"


@pytest.mark.parametrize("language", LANGUAGES)
def test_the_repairs_undo_gives_a_carried_keep_apart_back_byte_for_byte(language):
    """KEEP-APART: the same answer, carried to his `<show>` by the repair's join, goes back to hato's long-titled title
    with the repair's one Undo — meta.kept_apart byte for byte as it was, never a pair left on his `<show>` (it would
    keep `<show>` and `<show>!` apart for good, an answer he never gave about them)."""
    store, data_dir = _empty(language)
    src = _source_root()
    w = names(language)
    with store:
        root = store.add_source(src)
        his, ids = _id_and_cover(store, language, data_dir, root, src, w[81], f"{w[81]} {w[82]} {w[83]}")
        with pytest.MonkeyPatch.context() as patched:
            patched.setattr(ls.Store, "_same_show_folder", lambda self, fk, rel, cache=None, **_kw: None)
            rels = _take(store, language, data_dir, root, src, {f"{w[81]}!": (3,)}, before_a8=False)
        bang = _work_of(store, rels[f"{w[81]}!"][0])
        assert store.keep_apart([ids, bang])
        before = store.meta()["kept_apart"]
        _unmark(store, ls.TITLES_HEALED)
        change = store.heal_titles()
        assert change is not None and ids not in _works(store)
        assert json.loads(store.meta()["kept_apart"]) == [sorted([his, bang])], "carried to his title"
        store.undo(change)
        assert ids in _works(store)
        assert store.meta()["kept_apart"] == before, "the Undo gives his answer back as it was"


@pytest.mark.parametrize("language", LANGUAGES)
def test_hatos_title_whose_show_another_title_holds_is_never_joined_beside_its_video(language, monkeypatch):
    """hato's drops stand as a title of their own, but the show their records name is another title's (its AniList id):
    the repair leaves them to the show's own rules, never joining them into the title beside their video."""
    store = _arrivals_on(migrated(language))
    data_dir, _u = roots(language)
    w = names(language)
    share = _share()
    beside = _season_show(store, data_dir, share, language, w[94], (1, 2))
    with monkeypatch.context() as patched:
        patched.setattr(ls.Store, "_beside_show", lambda *a, **k: None)
        items = [_part_two(store, language, "handoff_first", share, w[94], e) for e in (13, 14)]
    drops = _work(store, items[0])
    other = _season_show(store, data_dir, _share("other"), language, w[96], (1,), n=1)
    with store._command("test_ids", "sync") as cmd:             # the show's id is the other title's
        store.conn.execute("UPDATE works SET anilist_id = NULL WHERE id = ?", (drops,))
        store.conn.execute("UPDATE works SET anilist_id = ? WHERE id = ?", (ANILIST + 77, other))
        cmd.touch()
    _unmark(store, ls.TITLES_HEALED)
    store.heal_titles()
    assert [_work(store, i) for i in items] == [drops, drops]
    assert beside != drops
    store.close()


@pytest.mark.parametrize("language", LANGUAGES)
def test_an_id_whose_cover_two_titles_show_joins_neither(language):
    """Two titles without an id both show the AniList cover 207329 (the fetch's answer for each): the id's title is
    neither's for sure, and the repair leaves all three as they are."""
    store, data_dir = _empty(language)
    src = _source_root()
    w = names(language)
    with store:
        root = store.add_source(src)
        his, ids = _id_and_cover(store, language, data_dir, root, src, w[81], f"{w[81]} {w[82]} {w[83]}")
        with pytest.MonkeyPatch.context() as patched:
            patched.setattr(ls.Store, "_same_show_folder", lambda self, fk, rel, cache=None, **_kw: None)
            rels = _take(store, language, data_dir, root, src, {w[97]: (1,)}, before_a8=False)
        second = _work_of(store, rels[w[97]][0])
        with store._command("test_ids", "sync") as cmd:
            store.conn.execute("UPDATE works SET cover_source = 'anilist', cover_ref = '207329', cover_locked = 0 "
                               "WHERE id = ?", (second,))
            cmd.touch()
        _unmark(store, ls.TITLES_HEALED)
        store.heal_titles()
        works = _works(store)
        assert his in works and ids in works and second in works
