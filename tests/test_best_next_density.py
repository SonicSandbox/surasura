"""WL-5: *Best to mine next*'s figures (`app/services/density.py`; WHITELIST SPEC § 5 + Part 2).

New words an hour = the words not known yet in a title's unwatched files, counted as if it were at the top of Current
(`plan_engine.Engine.held_new`, the word card's own walk), over those files' hours (`word_selection.file_hours`, from
`token_index.Store.lengths_by_path`). Two views: the whole show from its next file, and its next 2 hours. Real libraries:
`tests/test_title_words.py`'s Generated ja / zh cases (`run`); the ranking's rules on titles made to measure.
"""
import os
import types

import pytest

from app import token_index, word_selection as ws
from app.services import density as D
from tests.test_title_words import TITLES, _engine, _ids, run  # noqa: F401  (the Generated library: a fixture)

Ep = types.SimpleNamespace


# --- the count: the word card's walk -------------------------------------------------------------------------------- #
def test_held_new_is_the_word_cards_new_and_before_together_whatever_the_order(run):
    """One rule: a title's words not known yet are what the card lists (new + learned on the way), and the count never
    depends on the order its files are walked in (the density is order-free: a move changes nothing)."""
    plan, eng = _engine(run)
    for title, names in TITLES[run.language].items():
        ids = _ids(plan, names)
        fs = sorted((eng._f_of[i] for i in ids), key=eng._pos.__getitem__)
        new, before = eng.words_of(ids)
        at = eng.held_new(fs)
        assert set(at) == {w.k for w in new} | {w.k for w in before}, title
        # every word counted has a first place (a file in the order gives each of its words one; a marked word leaves
        # the file's uses: held_new's `first[k] is not None` never decides here — mutant M1 is equivalent)
        assert all(eng._first[k] is not None for k in at), title
        assert set(eng.held_new(fs[::-1])) == set(at)
        for k, f in at.items():                  # each word's file: the first of the walk that holds it
            assert k in eng._uses[f][0] and not any(k in eng._uses[g][0] for g in fs[:fs.index(f)])


def test_a_word_marked_known_leaves_the_count_and_comes_back_with_its_undo(run):
    plan, eng = _engine(run)
    names = next(iter(TITLES[run.language].values()))
    fs = [eng._f_of[i] for i in _ids(plan, names)]
    before = eng.held_new(fs)
    k = next(iter(before))
    eng.leave_out({eng._lemma[k]})
    assert k not in eng.held_new(fs) and len(eng.held_new(fs)) < len(before)
    eng.leave_out(set())
    assert eng.held_new(fs) == before


def test_a_file_out_of_the_order_counts_nothing(run):
    """A file the order doesn't hold (Finished) adds no word, as the card leaves it out."""
    plan, eng = _engine(run)
    names = next(iter(TITLES[run.language].values()))
    fs = [eng._f_of[i] for i in _ids(plan, names)]
    eng._numbers([(entry[0], entry[1]) for entry in plan.files if entry[0] != plan.files[fs[0]][0]])
    assert fs[0] not in set(eng.held_new(fs).values())
    assert eng.held_new([fs[0]]) == {}


def test_an_empty_title_counts_nothing(run):
    _plan, eng = _engine(run)
    assert eng.held_new([]) == {}


# --- the hours: HOURS-REAL's rule, per file ------------------------------------------------------------------------- #
def test_a_files_hours_follow_the_readouts_rule():
    """A timed file its own seconds; a book its characters at *Reading speed* (three speeds); a spoken file with no
    times, and one with no length yet, at *Episode length when a file has no times*; a bad speed reads as the default."""
    assert ws.file_hours((1440.0, 1, 0), 18, 300) == pytest.approx(0.4)
    for speed in (150, 300, 600):
        assert ws.file_hours((None, 0, 9000), 18, speed) == pytest.approx(9000 / speed / 60)
    assert ws.file_hours((None, 1, 0), 18, 300) == pytest.approx(0.3)
    assert ws.file_hours(None, 24, 300) == pytest.approx(0.4)
    assert ws.file_hours((None, 0, 9000), 18, 0) == ws.file_hours((None, 0, 9000), 18, "fast") == \
        pytest.approx(9000 / ws.DEFAULT_CHARS_PER_MINUTE / 60)
    # a hand-edited episode length: a word reads as the default, below zero as nothing (never negative hours)
    assert ws.file_hours((None, 1, 0), "long", 300) == pytest.approx(ws.MINUTES_PER_FILE / 60)
    assert ws.file_hours((None, 1, 0), -30, 300) == 0.0 and ws.file_hours(None, None, 300) == 0.0


def test_the_library_hours_are_its_files_hours_summed(run):
    """The readout's total and the sheet's per-file hours can't drift: the same store gives the same hours."""
    store = token_index.open_reader(run.language, run.store_path)
    try:
        paths = [p for (p,) in store.conn.execute("SELECT path FROM files WHERE counted = 1")]
        got = store.lengths_by_path(paths)
        total = sum(ws.file_hours(got.get(p), 18, 300) for p in paths)
        assert total == pytest.approx(ws.library_hours(store.lengths(), 18, 300))
    finally:
        store.close()


def test_lengths_by_path_reads_every_asked_file_in_one_statement_and_leaves_unknown_paths_out(run):
    plan, _eng = _engine(run)
    store = token_index.open_reader(run.language, run.store_path)
    seen = []
    store.conn.set_trace_callback(seen.append)
    try:
        full = [os.path.join(run.data_dir, *entry[0].split("/")) for entry in plan.files]
        missing = os.path.join(run.data_dir, "HighPriority", "まだない.srt")
        got = store.lengths_by_path(full + [missing])
        assert len([s for s in seen if s.lstrip().upper().startswith("SELECT")]) == 1
        assert missing not in got and set(got) <= set(full) and got
        for path, (seconds, spoken, chars) in got.items():
            if path.endswith(".srt"):
                assert spoken == 1 and seconds and seconds > 0, path
            if spoken == 0:
                assert seconds is None and chars > 0, path
        assert store.lengths_by_path([]) == {}
    finally:
        store.close()


def test_lengths_by_path_leaves_out_a_file_the_back_fill_could_not_read(run, tmp_path):
    """A row the back-fill couldn't read (`_UNREAD`) holds no length: left out, so the caller counts it as a file with
    no times (*Episode length*), never as zero seconds. Made on a copy of the run's store (the fixture's stays whole)."""
    import sqlite3
    src = token_index.open_reader(run.language, run.store_path)
    copy = str(tmp_path / "tokens.sqlite")
    dst = sqlite3.connect(copy)
    try:
        src.conn.backup(dst)
        read = [p for (p,) in dst.execute("SELECT f.path FROM files f JOIN lengths l ON l.path = f.path "
                                          "AND l.mtime = f.mtime AND l.size = f.size WHERE l.spoken != ?",
                                          (token_index._UNREAD,))]
        assert len(read) >= 2, "the case needs two files with a length"
        dst.execute("UPDATE lengths SET spoken = ?, seconds = NULL WHERE path = ?", (token_index._UNREAD, read[0]))
        dst.commit()
    finally:
        dst.close()
        src.close()
    store = token_index.open_reader(run.language, copy)
    try:
        got = store.lengths_by_path(read)
        assert read[0] not in got and read[1] in got
    finally:
        store.close()


# --- the ranking ---------------------------------------------------------------------------------------------------- #
def _title(work_id, n_files):
    return D.Title(work_id, work_id, "goal", [f"{work_id}/{i}" for i in range(n_files)], None, None)


def test_whole_show_and_next_two_hours_rank_by_new_words_an_hour():
    """A 12-episode show (24 min each, its later episodes repeating words) against a 2-hour film: whole, the show's
    rate is its 12 episodes'; its next 2 hours end at the episode that reaches 2 hours (the 5th, in whole)."""
    show = _title("ぼっち・ざ・ろっく！", 12)
    film = _title("君の名は。", 1)
    counted = [[(i, n) for i, n in zip(show.item_ids, (40, 30, 25, 20, 15, 10, 10, 8, 8, 6, 6, 5))],
               [(film.item_ids[0], 70)]]
    hours = {i: 0.4 for i in show.item_ids}
    hours[film.item_ids[0]] = 2.0
    r = D.ranked([show, film], counted, hours)
    whole = {p.work_id: p for p in r.whole}
    assert whole[show.work_id].n == 183 and whole[show.work_id].hours == pytest.approx(4.8)
    assert whole[show.work_id].rate == pytest.approx(183 / 4.8)
    nxt = {p.work_id: p for p in r.next}
    assert nxt[show.work_id].files == 5 and nxt[show.work_id].n == 130 and nxt[show.work_id].hours == pytest.approx(2.0)
    assert [p.work_id for p in r.whole] == [show.work_id, film.work_id]
    assert [p.work_id for p in r.next] == [show.work_id, film.work_id]


def test_a_title_shorter_than_two_hours_counts_whole_in_its_next_two_hours():
    t = _title("短編", 3)
    r = D.ranked([t], [[(i, 10) for i in t.item_ids]], {i: 0.4 for i in t.item_ids})
    assert r.next[0].files == 3 and r.next[0].n == 30 and r.next[0].hours == pytest.approx(1.2)


def test_a_title_under_thirty_minutes_is_listed_after_the_rest_even_at_a_higher_rate():
    clip = _title("3分クリップ", 1)
    show = _title("日常", 3)
    counted = [[(clip.item_ids[0], 5)], [(i, 10) for i in show.item_ids]]
    hours = {clip.item_ids[0]: 0.05, **{i: 0.4 for i in show.item_ids}}
    r = D.ranked([clip, show], counted, hours)
    assert r.whole[0].work_id == show.work_id and r.whole[-1].work_id == clip.work_id and r.whole[-1].short
    assert r.whole[-1].rate == pytest.approx(100.0)          # its own figure, kept: listed after, never hidden
    half = _title("30分ドラマ", 1)                          # exactly 30 minutes: not "under 30 minutes"
    r = D.ranked([half], [[(half.item_ids[0], 5)]], {half.item_ids[0]: 0.5})
    assert not r.whole[0].short and not r.next[0].short


def test_a_title_with_no_counted_file_or_no_hours_is_left_out():
    a, b = _title("未解析", 2), _title("長さなし", 1)
    r = D.ranked([a, b], [[], [(b.item_ids[0], 3)]], {b.item_ids[0]: 0.0})
    assert r.whole == () and r.next == ()


def test_the_titles_are_the_views_unwatched_files_by_show_with_goal_after_and_hatos_mix_left_out():
    """A started show's watched files are not counted; a group's row counts each file under its own show; a show split
    between Current and Goal is one title; hato's mix never finishes, so it is never a pick."""
    rows = [
        types.SimpleNamespace(work_id="w1", title="葬送のフリーレン", tier="now", source="anilist", group=False,
                              episodes=(Ep(id="a1", watched=True), Ep(id="a2", watched=False))),
        types.SimpleNamespace(work_id="g", title="group", tier="soon", source="disk", group=True,
                              episodes=(Ep(id="b1", watched=False, work_id="w2", show="薬屋のひとりごと"),
                                        Ep(id="c1", watched=False, work_id="w3", show="チェンソーマン"))),
        types.SimpleNamespace(work_id="mix", title="Hato", tier="now", source="hato", group=False,
                              episodes=(Ep(id="h1", watched=False),)),
        types.SimpleNamespace(work_id="w4", title="全部見た", tier="now", source="disk", group=False,
                              episodes=(Ep(id="d1", watched=True),)),
    ]
    goal = types.SimpleNamespace(works=(types.SimpleNamespace(work_id="w1", title="葬送のフリーレン", item_ids=("a3",),
                                                              source="anilist"),
                                        types.SimpleNamespace(work_id="w5", title="蜘蛛の糸", item_ids=("e1", "e2"),
                                                              source="disk")))
    titles = D.titles_of(types.SimpleNamespace(rows=rows, goal=goal))
    assert [(t.work_id, t.title, t.tier, t.item_ids) for t in titles] == [
        ("w1", "葬送のフリーレン", "now", ["a2", "a3"]), ("w2", "薬屋のひとりごと", "soon", ["b1"]),
        ("w3", "チェンソーマン", "soon", ["c1"]), ("w5", "蜘蛛の糸", "goal", ["e1", "e2"])]
    assert titles[0].row is rows[0] and titles[3].goal is goal.works[1]
    assert D.titles_of(types.SimpleNamespace(rows=[], goal=None)) == []


# --- the provider: one walk per plan or mark, none per move ---------------------------------------------------------- #
class _Numbers:
    """`moves.Numbers.held_new` over a real engine (moves' own lock and stamp: `test_services_moves`)."""

    def __init__(self, run, eng):
        self.run, self.eng, self.marks = run, eng, 0

    def held_new(self, titles):
        out = []
        for asked in titles:
            fs = [self.eng._f_of[i] for i in asked if i in self.eng._f_of]
            n = {}
            for f in self.eng.held_new(fs).values():
                n[f] = n.get(f, 0) + 1
            out.append([(self.eng._ids[f], self.eng.plan.files[f][0], n.get(f, 0)) for f in fs])
        return (id(self.eng), "plan", self.eng._gone), self.run.data_dir, out     # moves' stamp: engine, plan, marks


def _view(plan, language, watched=()):
    rows = []
    for title, names in TITLES[language].items():
        eps = tuple(Ep(id=i, watched=i in watched) for i in _ids(plan, names))
        rows.append(types.SimpleNamespace(work_id=title, title=title, tier="now", source="disk", group=False,
                                          episodes=eps))
    return types.SimpleNamespace(rows=rows, goal=None)


def _ask(provider, view):
    got = []
    provider.ask(view, got.append)
    assert provider.idle(30)
    return got[-1]


def test_the_provider_walks_once_a_plan_or_mark_and_a_move_only_looks_up(run):
    plan, eng = _engine(run)
    settings = {"logic": {"selection": {"minutes_per_file": 18, "chars_per_minute": 300}}}
    p = D.Density(_Numbers(run, eng), run.language, settings=lambda: settings,
                  open_store=lambda: token_index.open_reader(run.language, run.store_path))
    try:
        view = _view(plan, run.language)
        first = _ask(p, view)
        walks, reads = p.walks, p.reads
        assert walks == len(TITLES[run.language]) and reads == 1 and first.whole
        moved = types.SimpleNamespace(rows=view.rows[::-1], goal=None)        # a move: the same titles, reordered
        again = _ask(p, moved)
        assert (p.walks, p.reads) == (walks, reads)
        assert {(x.work_id, x.n, x.rate) for x in again.whole} == {(x.work_id, x.n, x.rate) for x in first.whole}
        title = first.whole[0].work_id
        watched = {next(iter(_ids(plan, TITLES[run.language][title])))}
        _ask(p, _view(plan, run.language, watched))                             # a Done: that one title walked again
        assert p.walks == walks + (1 if len(TITLES[run.language][title]) > 1 else 0)
        k = next(iter(eng.held_new([eng._f_of[i] for i in _ids(plan, TITLES[run.language][title])])))
        eng.leave_out({eng._lemma[k]})                                          # a mark: a new stamp, every title again
        marked = _ask(p, view)
        assert p.walks >= walks * 2 and p.reads == reads      # (the hours kept: a file's length is its own, marks or not)
        assert {x.work_id: x.n for x in marked.whole}[title] < {x.work_id: x.n for x in first.whole}[title]
        settings["logic"]["selection"]["chars_per_minute"] = 600                 # *Reading speed*: hours only
        w = p.walks
        faster = _ask(p, view)
        assert p.walks == w
        books = [x for x in faster.whole if x.hours != {y.work_id: y for y in marked.whole}[x.work_id].hours]
        assert all(x.hours < {y.work_id: y for y in marked.whole}[x.work_id].hours for x in books)
    finally:
        p.close()


def test_no_plan_means_nothing_to_rank_and_a_missing_store_counts_every_file_as_an_episode(run):
    plan, eng = _engine(run)
    none = types.SimpleNamespace(held_new=lambda titles: None)
    p = D.Density(none, run.language, settings=dict, open_store=lambda: None)
    try:
        assert _ask(p, _view(plan, run.language)) is None
    finally:
        p.close()
    p = D.Density(_Numbers(run, eng), run.language, settings=dict, open_store=lambda: None)
    try:
        got = _ask(p, _view(plan, run.language))
        assert got.whole and all(x.hours == pytest.approx(x.files * ws.MINUTES_PER_FILE / 60) for x in got.whole)
    finally:
        p.close()


class _Flaky:
    """A store reader whose first lengths read fails (the indexer holding it), then reads as the real one."""

    def __init__(self, real):
        self.real, self.fails = real, 1

    def lengths_by_path(self, paths):
        if self.fails:
            self.fails -= 1
            raise token_index.sqlite3.OperationalError("database is locked")
        return self.real.lengths_by_path(paths)

    def close(self):
        self.real.close()


def test_a_lengths_read_that_failed_counts_episodes_once_and_is_read_again_at_the_next_view(run):
    # a busy store must not leave every file at *Episode length* until the next Generate: the next view reads again
    plan, eng = _engine(run)
    settings = {"logic": {"selection": {"minutes_per_file": 18, "chars_per_minute": 300}}}
    p = D.Density(_Numbers(run, eng), run.language, settings=lambda: settings,
                  open_store=lambda: _Flaky(token_index.open_reader(run.language, run.store_path)))
    try:
        view = _view(plan, run.language)
        busy = _ask(p, view)
        assert all(x.hours == pytest.approx(x.files * 18 / 60) for x in busy.whole) and p._hours == {}
        read = _ask(p, view)
        assert p.reads == 2 and p._hours
        real = D.Density(_Numbers(run, eng), run.language, settings=lambda: settings,
                         open_store=lambda: token_index.open_reader(run.language, run.store_path))
        try:
            assert [(x.work_id, x.hours) for x in read.whole] == [(x.work_id, x.hours) for x in _ask(real, view).whole]
        finally:
            real.close()
    finally:
        p.close()


def test_a_mark_in_the_middle_of_a_walk_walks_again_under_the_new_stamp(run):
    # Numbers.held_new gives the lock back between titles: a mark meanwhile ends the walk with the new stamp, and the
    # provider walks again rather than keep counts from two stamps
    plan, eng = _engine(run)
    real = _Numbers(run, eng)

    class Marking:
        calls = 0

        def held_new(self, titles):
            got = real.held_new(titles)
            if titles:
                Marking.calls += 1
                if Marking.calls == 1:
                    return ("another",) + got[0][1:], got[1], got[2][:1]
            return got
    p = D.Density(Marking(), run.language, settings=dict, open_store=lambda: None)
    try:
        got = _ask(p, _view(plan, run.language))
        assert Marking.calls == 2 and p.walks == len(TITLES[run.language]) and len(got.whole) == len(TITLES[run.language])
    finally:
        p.close()
