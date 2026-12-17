"""SPOILER-SAFE (*Spoilers: Allowed · Next episode only · None*, Settings › Sentences): a chosen sentence never comes
from content past what the learner has watched (TheForge `tracks/connect/work/spoiler-safe/SCOPE.md` §§ 3, 7; Sonic
2026-12-08, every lean taken).

What these prove, on real lines (tests/Test Resources' episodes, the score's own set) and a real library store:
  - safe = the watched mark (any tier), Finished, and the earlier episodes of a started show (B2: a read rule, no mark
    written); pre-studied is never watched; *Next episode only* adds each started show's next episode;
  - every door obeys it: the score's reader (the card, Swap, REMAKE, the list), the library search's file list (Piyo,
    Backfill's 例文) and the sentence dictionary's — and the mined episode past what you've watched is no source;
  - *Allowed* is today to the bit: the run signature and the redraw marker are what they were before the setting;
  - the setting is placed analysis, and a watched mark under it owes the journey a redraw from the plan;
  - the Settings page: one row in Sentences' main rows, the three steps, and *Card sentences* greyed under *None*.
"""
import copy
import json
import os
import sqlite3

import pytest

from app import sentence_score as SS
from app.connect import sentences
from tests.test_sentence_score import FESTIVAL, NIGHT, PREPARE
from tests import services_helpers as h
from tests.test_services_moves import (Heard, Library, LockHolder, journalled, lib, make_writer,  # noqa: F401
                                       short_lock_wait)  # (the writer's fixtures, by name)

FEST = ("文化祭", "ぶんかさい")
MARKET = ("夜市", "yèshì")
TOMORROW = "我们明天去夜市吃牛肉面吧"            # night_market.srt
LINES = {"ja": (FEST, "文化祭", FESTIVAL, PREPARE), "zh": (MARKET, "夜市", NIGHT, TOMORROW)}


# --- what is safe: the library's own walk ---------------------------------------------------------------------------- #

def _episodes(store):
    """{show folder: [item ids in the order you meet them]} of the store's Current episodes."""
    out = {}
    for item_id, rel in store.conn.execute("SELECT id, rel_path FROM items WHERE tier = 'now' AND rel_path LIKE "
                                           "'%.srt' ORDER BY ord, id"):
        out.setdefault(rel.replace("\\", "/").split("/")[-2], []).append(item_id)
    return [ids for _show, ids in sorted(out.items(), key=lambda kv: kv[1][0])]


def _flags(store, language):
    """{item id: (safe, next)} as `_library`'s walk reads them."""
    info = sentences._library(language, store, scored=True)
    return {v[0]: (v[7], v[8]) for v in info.values()}


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_safe_is_the_mark_finished_and_the_earlier_episodes_of_a_started_show(language):
    # why: Q3 (B2) — a learner who added a show at episode 5 and marked it never has to mark 1–4; Finished counts; a
    # show not started gives nothing; the next one you'll watch is its first episode past the safe ones
    from tests.test_library_store_support import migrated
    store = migrated(language, shows=3, episodes=4, loose=0, tiers=("now",))
    with store:
        first, second, third = _episodes(store)
        store.set_watched([first[2]])                      # episode 3 of the first show: 1 and 2 count by themselves
        store.finish([second[0]])                          # episode 1 of the second show into Finished
        flags = _flags(store, language)
    assert [flags[i][0] for i in first] == [True, True, True, False]
    assert flags[first[3]] == (False, True), "the first show's next episode"
    assert flags[second[0]] == (True, False), "Finished is watched"
    assert flags[second[1]] == (False, True), "a show some of which is Finished is started: its next episode"
    assert [flags[i][0] for i in second[2:]] == [False, False]
    assert not any(flags[i][0] for i in third), "a show you haven't started is not safe"


def test_pre_studied_is_never_watched_and_nothing_watched_is_nothing_safe():
    # why: the journey's ✓ (pre-studied) is study, not watching (SCOPE § 3); a new learner has no safe file at all, and
    # only the very next episode of the order ahead is *next*
    from tests.test_library_store_support import migrated
    store = migrated("ja", shows=2, episodes=3, loose=0, tiers=("now",))
    with store:
        first, second = _episodes(store)
        store.set_prestudied([first[0], first[1]], True, "press")
        flags = _flags(store, "ja")
    assert not any(safe for safe, _next in flags.values())
    assert [i for i, (_safe, nxt) in flags.items() if nxt] == [first[0]], "the order's next episode, only"


def test_an_unwatched_mark_takes_its_episodes_back():
    from tests.test_library_store_support import migrated
    store = migrated("ja", shows=1, episodes=3, loose=0, tiers=("now",))
    with store:
        (eps,) = _episodes(store)
        store.set_watched([eps[1]])
        assert [_flags(store, "ja")[i][0] for i in eps] == [True, True, False]
        store.set_watched([eps[1]], False)
        assert [_flags(store, "ja")[i][0] for i in eps] == [False, False, False]


# --- the setting's one reading and the files it lets in -------------------------------------------------------------- #

@pytest.mark.parametrize("settings, mode", [
    ({}, "allowed"), (None, "allowed"), ({"logic": {}}, "allowed"), ({"logic": {"spoilers": "next"}}, "next"),
    ({"logic": {"spoilers": "none"}}, "none"), ({"logic": {"spoilers": "None"}}, "allowed"),
    ({"logic": {"spoilers": True}}, "allowed"), ({"logic": "none"}, "allowed"),
])
def test_the_setting_is_read_through_one_door(settings, mode):
    assert sentences.spoilers_of(settings) == mode


def _info(*rows):
    """`_library`'s scored answer: (path, item, safe, next) each."""
    return {os.path.normcase(os.path.abspath(p)): (item, 0.0, sentences.REAL, False, False, None, None, safe, nxt)
            for p, item, safe, nxt in rows}


def test_none_lets_in_the_safe_files_next_the_next_episodes_too_and_allowed_every_one(monkeypatch, tmp_path):
    watched, nxt, later = (str(tmp_path / f"ep0{n}.srt") for n in (1, 2, 3))
    info = _info((watched, 1, True, False), (nxt, 2, False, True), (later, 3, False, False))
    monkeypatch.setattr(sentences, "_dates", lambda language, ai, wait=True: (info, {}))
    sentences._SAFE.clear()
    norm = lambda *ps: frozenset(os.path.normcase(os.path.abspath(p)) for p in ps)
    assert sentences.spoiler_files("ja", False, "none") == norm(watched)
    assert sentences.spoiler_files("ja", False, "next") == norm(watched, nxt)
    assert sentences.spoiler_files("ja", False, "allowed") is None
    # the file-list doors: in their order, only the ones let in; Allowed hands them back as they came
    files = [later, nxt, watched]
    assert sentences.spoiler_filter("ja", files, {"logic": {"spoilers": "next"}}) == [nxt, watched]
    assert sentences.spoiler_filter("ja", files, {"logic": {"spoilers": "allowed"}}) is files


def test_a_failure_to_read_the_safe_files_lets_nothing_in(monkeypatch, tmp_path):
    # why: never a spoiler — what can't be told safe isn't
    def broken(language, ai, wait=True):
        raise OSError("the store is busy")
    monkeypatch.setattr(sentences, "_dates", broken)
    sentences._SAFE.clear()
    assert sentences.spoiler_filter("ja", [str(tmp_path / "a.srt")], {"logic": {"spoilers": "none"}}) == []


def test_the_library_search_and_the_dictionary_read_the_filtered_list(monkeypatch, tmp_path):
    # S4 / S7 / S8 (`library_files`) and S9 (`build`'s list) take one door
    from app import analyzer, sentence_corpus
    watched, later = str(tmp_path / "ep01.srt"), str(tmp_path / "ep02.srt")
    monkeypatch.setattr(analyzer, "resolve_sentence_files", lambda language, **k: ([later], [watched]))
    monkeypatch.setattr(sentences, "spoiler_files", lambda language, ai, mode: frozenset(
        [os.path.normcase(os.path.abspath(watched))]))
    from app import settings_manager
    monkeypatch.setattr(settings_manager, "load_settings", lambda *a, **k: {"logic": {"spoilers": "none"}})
    assert sentence_corpus.library_files("ja") == [watched]
    monkeypatch.setattr(settings_manager, "load_settings", lambda *a, **k: {"logic": {"spoilers": "allowed"}})
    assert sentence_corpus.library_files("ja") == [later, watched]


# --- the card (Connect's door: the score) ---------------------------------------------------------------------------- #

def _world(monkeypatch, language, spoilers):
    from tests.connect.test_e_connect_score import SETTINGS, World
    logic = dict(SETTINGS["logic"], spoilers=spoilers)
    w = World(monkeypatch, language, settings={"logic": logic})
    sentences._SAFE.clear()
    key, word, here_line, other_line = LINES[language]
    w.table(key, [("ep07", [here_line]), ("ep03", [other_line])], word)
    return w, key, here_line, other_line


def _place(w, name, item, safe, nxt=False, ctx=0.0):
    at = os.path.normcase(os.path.abspath(w.path(name)))
    w.info[at] = (item, ctx, sentences.REAL, False, False, None, None, safe, nxt)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_under_none_a_card_never_takes_an_unwatched_line_even_its_own_episodes(monkeypatch, language):
    w, key, here_line, other_line = _world(monkeypatch, language, "none")
    _place(w, "ep07", 7, safe=False, nxt=True, ctx=0.9)     # the episode being mined: next, unwatched
    _place(w, "ep03", 3, safe=True)
    for dial in (sentences.BEST, sentences.NEAREST):        # Nearest has no line to give: Best's (Q7)
        got = sentences.choose(language, [key], here=w.path("ep07"), dial=dial, young={}, reach=lambda item: True)[key]
        assert [c.text for c in got] == [other_line], dial
        assert not any(c.here for c in got)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_under_none_a_word_with_no_safe_line_gets_none(monkeypatch, language):
    w, key, _here_line, _other = _world(monkeypatch, language, "none")
    _place(w, "ep07", 7, safe=False, nxt=True)
    _place(w, "ep03", 3, safe=False)
    got = sentences.choose(language, [key], here=w.path("ep07"), dial=sentences.BEST, young={},
                           reach=lambda item: True)
    assert got[key] == []


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_next_episode_only_keeps_the_next_episodes_own_line_never_a_later_ones(monkeypatch, language):
    w, key, here_line, other_line = _world(monkeypatch, language, "next")
    _place(w, "ep07", 7, safe=False, nxt=True, ctx=0.9)
    _place(w, "ep03", 3, safe=False)                        # a later episode, never watched
    got = sentences.choose(language, [key], here=w.path("ep07"), dial=sentences.BEST, young={},
                           reach=lambda item: True)[key]
    assert [c.text for c in got] == [here_line]
    w.settings = {"logic": dict(w.settings["logic"], spoilers="allowed")}
    sentences._DATES.clear()
    got = sentences.choose(language, [key], here=w.path("ep07"), dial=sentences.BEST, young={},
                           reach=lambda item: True)[key]
    assert sorted(c.text for c in got) == sorted([here_line, other_line]), "Allowed: every line, as today"


# --- the list (Generate's door) and the run signature ----------------------------------------------------------------- #

def test_the_lists_sentences_are_asked_inside_the_files_let_in(monkeypatch, tmp_path):
    # S1: the level-2 list asks the one reader (`sentence_score.choose`, whose `only=` the card tests above prove)
    # inside the files *Spoilers* lets in — and at Allowed exactly as before (`only` None, no stamp)
    from app import analyzer, settings_manager
    watched = os.path.normcase(os.path.abspath(os.path.join(analyzer.get_data_path("ja"), "HighPriority", "ep02.srt")))
    monkeypatch.setattr(sentences, "files_seen", lambda language, ai: {})
    monkeypatch.setattr(sentences, "spoiler_files", lambda language, ai, mode: None if mode == "allowed"
                        else frozenset([watched]))
    asked = []
    monkeypatch.setattr(SS, "choose", lambda language, keys, **kw: asked.append(kw.get("only")) or {})
    table = type("Table", (), {"head": {"run_signature": "run-1"}})()
    for mode, only in (("none", {watched}), ("next", {watched}), ("allowed", None)):
        settings = copy.deepcopy(settings_manager.DEFAULT_SETTINGS)
        settings["logic"]["spoilers"] = mode
        chooser = analyzer.ListSentences("ja", 3, results_dir=str(tmp_path), table=table, young={}, settings=settings)
        assert chooser([FEST]) == {}
        assert asked[-1] == only, mode
        assert (chooser.spoil_at is None) is (mode == "allowed")


def test_allowed_signs_as_the_run_before_the_setting_existed_and_the_others_as_themselves():
    from app import analyzer, settings_manager, settings_placement as P
    base = copy.deepcopy(settings_manager.DEFAULT_SETTINGS)
    assert base["logic"]["spoilers"] == "allowed"
    assert P.kind("logic.spoilers", "ja") == P.kind("logic.spoilers", "zh") == "analysis"
    for language in ("ja", "zh"):
        today = analyzer.settings_signature(base, language)
        assert "spoilers" not in today
        gone = copy.deepcopy(base)
        del gone["logic"]["spoilers"]
        odd = copy.deepcopy(base)
        odd["logic"]["spoilers"] = "sideways"
        assert analyzer.settings_signature(gone, language) == analyzer.settings_signature(odd, language) == today
        signs = set()
        for mode in ("next", "none"):
            on = copy.deepcopy(base)
            on["logic"]["spoilers"] = mode
            signs.add(analyzer.settings_signature(on, language))
        assert len(signs) == 2 and today not in signs


# --- a watched mark owes the journey a redraw from the plan ------------------------------------------------------------ #

def test_the_redraw_marker_names_the_files_let_in_and_allowed_writes_none(monkeypatch, tmp_path):
    from app import analyzer, plan_rules
    monkeypatch.setattr(plan_rules, "SENTENCE_TABLE", 2)
    monkeypatch.setattr(analyzer, "RESULTS_DIR", str(tmp_path))
    analyzer._write_redraw_marker("p", "r", young=None, spoil=None)
    marker = analyzer.redrawn_for(str(tmp_path))
    assert "spoil" not in marker, "Allowed: the marker of before, no key"
    one = analyzer.spoil_stamp(frozenset(["c:\\a\\ep01.srt", "c:\\a\\ep02.srt"]))
    assert one == analyzer.spoil_stamp(frozenset(["c:\\a\\ep02.srt", "c:\\a\\ep01.srt"])), "order-free"
    assert analyzer.spoil_stamp(frozenset()) != one and analyzer.spoil_stamp(None) is None
    analyzer._write_redraw_marker("p", "r", spoil=one)
    with open(os.path.join(str(tmp_path), analyzer.REDRAW_FILE), encoding="utf-8") as f:
        assert json.load(f)["spoil"] == one


def test_a_watched_mark_under_spoilers_makes_the_journey_drawn_with_the_old_files_stale(monkeypatch):
    from app import analyzer
    files = {"now": frozenset(["c:\\a\\ep01.srt"])}
    monkeypatch.setattr(sentences, "spoiler_files", lambda language, ai, mode: None if mode == "allowed"
                        else files["now"])
    on = {"logic": {"spoilers": "none"}}
    drawn = {"plan": "p", "run": "p", "spoil": analyzer.spoil_stamp(files["now"])}
    assert analyzer.spoil_drawn("ja", drawn, on)
    files["now"] = frozenset(["c:\\a\\ep01.srt", "c:\\a\\ep02.srt"])         # episode 2 marked watched
    assert not analyzer.spoil_drawn("ja", drawn, on)
    # Allowed: a marker with no stamp is drawn (as before); one drawn under a step since switched off is not
    assert analyzer.spoil_drawn("ja", {"plan": "p", "run": "p"}, {"logic": {"spoilers": "allowed"}})
    assert not analyzer.spoil_drawn("ja", drawn, {"logic": {"spoilers": "allowed"}})


def test_a_generate_with_nothing_else_changed_redraws_when_the_files_let_in_moved(monkeypatch, tmp_path):
    from app import analyzer, plan_rules
    monkeypatch.setattr(plan_rules, "SENTENCE_TABLE", 2)
    monkeypatch.setattr(analyzer, "read_run_stamp", lambda results_dir: "sig")
    marker = {"plan": "sig", "run": "sig", "day": analyzer.drawn_day(), "spoil": "old"}
    monkeypatch.setattr(analyzer, "redrawn_for", lambda results_dir: marker)
    monkeypatch.setattr(analyzer, "spoil_drawn", lambda language, m, settings=None: m.get("spoil") == "new")
    assert analyzer._drawn_another_day(str(tmp_path), "sig", "ja", {}) is True
    marker["spoil"] = "new"
    assert analyzer._drawn_another_day(str(tmp_path), "sig", "ja", {}) is False


# --- the Settings page's row ------------------------------------------------------------------------------------------ #

def test_the_row_is_one_choice_of_three_steps_in_sight_in_the_spoilers_chapter():
    from app.qt import settings_catalog as catalog, settings_strings as S
    row = next(r for r in catalog.ROWS if r.id == "spoilers")
    assert (row.section, row.kind, row.keys, row.adv) == ("spoil", "choice", ("logic.spoilers",), False)   # S2
    assert row.options == ("allowed", "next", "none")
    assert [S.OPTIONS["spoilers"][o] for o in row.options] == ["Any", "Next episode", "None"]      # S7: r7's tiles
    assert row.label == "Spoilers" and row.tip


@pytest.mark.parametrize("mode, quiet", [("none", "spoilers"), ("next", None), ("allowed", None), (None, None)])
def test_card_sentences_greys_out_under_none_only(mode, quiet):
    from app.qt import settings_catalog as catalog, settings_strings as S
    row = next(r for r in catalog.ROWS if r.id == "connect_sentence_dial")
    settings = {"logic": {"spoilers": mode}} if mode else {}
    assert catalog.quiet(row, settings, "ja") == quiet
    if quiet:
        assert catalog.help_line(row, settings, "ja") == S.QUIET["spoilers"]


# --- Connect's episode job: a safe line wherever it is, or the word waits -------------------------------------------- #

class _SpoilSteps:
    """`runner._best`'s steps: the dial and *Spoilers* in the settings, which items have a video on this PC."""

    def __init__(self, spoilers, dial="nearest", videos=(2,)):
        self.settings, self.videos = {"connect_sentence_dial": dial, "logic": {"spoilers": spoilers}}, set(videos)

    def _settings(self, lang):
        return self.settings

    def video(self, lang, job):
        return f"episode-{job['item_id']}.mkv" if job["item_id"] in self.videos else None


@pytest.mark.parametrize("kind", ["new", "level"])
def test_under_none_an_unwatched_episodes_words_are_cut_from_a_watched_line_or_wait(tmp_path, monkeypatch, kind):
    # why: D1 / Q2 (C1) — the mined episode is past what you've watched, so none of its own lines is used, whatever the
    # dial (Nearest here) and for a top-up's level job too; a word with a watched line is cut there (however its own
    # line compares), a word with none waits: no card now, counted in the pick's `left` with its own reason
    from app.connect import runner
    from app.connect.ledger import LEFT_WAITS, Ledger
    from tests.connect.test_kantan_sd_dial import EASY, _choices, _words
    adventure, maze = ("冒険", "ボウケン"), ("迷宮", "メイキュウ")
    here = str(tmp_path / "第07話.srt")
    watched = sentences.Choice("第03話.srt", 2, EASY, 0, 0.1, False, True)
    monkeypatch.setattr(sentences, "choose", _choices(here, {adventure: [watched]}))
    monkeypatch.setattr(sentences, "spoiler_files", lambda language, ai, mode: frozenset())
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        job = {"id": 9, "item_id": 7, "kind": kind, "store_id": "s-1"}
        kept, moved = runner._best(_SpoilSteps("none"), ledger, "ja", job, _words(adventure, maze), here)
    assert [(w["word"], w.get("from")) for w in kept] == [("冒険", 2)]
    assert moved == [{"word": "迷宮", "reading": "メイキュウ", "waits": True}]
    left = runner._left_out({"words": []}, set(), {}, set(), moved)
    assert left == [{"word": "迷宮", "reading": "メイキュウ", "why": LEFT_WAITS}]



def test_a_watched_or_allowed_episode_mines_as_today(tmp_path, monkeypatch):
    # why: *Allowed* (and an episode inside what you've watched) is today's path: Nearest keeps the words as they are
    from app.connect import runner
    from app.connect.ledger import Ledger
    from tests.connect.test_kantan_sd_dial import _words
    here = str(tmp_path / "第07話.srt")
    monkeypatch.setattr(sentences, "choose", lambda *a, **k: pytest.fail("Nearest at Allowed asks no sentence"))
    monkeypatch.setattr(sentences, "spoiler_files", lambda language, ai, mode: frozenset(
        [os.path.normcase(os.path.abspath(here))]))
    words = _words(("冒険", "ボウケン"))
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        for spoilers in ("allowed", "next", "none"):
            job = {"id": 9, "item_id": 7, "kind": "new", "store_id": "s-1"}
            assert runner._best(_SpoilSteps(spoilers), ledger, "ja", job, words, here) == (words, []), spoilers


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("fails", ["choose", "ledger"])
def test_under_none_a_failure_after_the_episode_is_known_unwatched_makes_its_words_wait(
        tmp_path, monkeypatch, language, fails):
    # why: decision 4 (a failure never a spoiler) — once the mined episode is known to be past what you've watched, a
    # failing sentence read or a busy ledger must not hand the words back with that episode's own lines (Nearest's
    # fallback): every word waits instead, and is made once a safe line comes
    from app.connect import runner
    from app.connect.ledger import Ledger
    from tests.connect.test_kantan_sd_dial import _words
    keys = {"ja": (("冒険", "ボウケン"), ("迷宮", "メイキュウ")), "zh": (MARKET, ("牛肉面", "niúròumiàn"))}[language]
    here = str(tmp_path / "ep07.srt")
    monkeypatch.setattr(sentences, "spoiler_files", lambda language, ai, mode: frozenset())
    if fails == "choose":
        def broken(*_a, **_k):
            raise RuntimeError("the list can't be read")
        monkeypatch.setattr(sentences, "choose", broken)
    else:                               # a safe line in a book (no video): its level job can't be queued
        line = sentences.Choice("book.txt", 3, "safe", 0, 0.1, False, True)
        monkeypatch.setattr(sentences, "choose", lambda language, keys_, **_k: {k: [line] for k in keys_})
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        if fails == "ledger":
            def busy(*_a, **_k):
                raise RuntimeError("database is locked")
            monkeypatch.setattr(ledger, "queue_level", busy)
        job = {"id": 9, "item_id": 7, "kind": "new", "store_id": "s-1"}
        kept, moved = runner._best(_SpoilSteps("none"), ledger, language, job, _words(*keys), here)
    assert kept == [], "no word keeps the unwatched episode's own line"
    assert moved == [{"word": k[0], "reading": k[1], "waits": True} for k in keys]


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("spoilers", ["none", "next"])
def test_when_the_safe_files_cant_be_read_the_mined_episode_counts_as_unwatched(tmp_path, monkeypatch, language,
                                                                               spoilers):
    # why: decision 4 (a failure never a spoiler) — when *Spoilers* can't tell which files are safe, the mined episode
    # counts as past what you've watched: its words take a safe line or wait, never its own lines (Nearest's path)
    from app.connect import runner
    from app.connect.ledger import Ledger
    from tests.connect.test_kantan_sd_dial import _words
    keys = {"ja": (("冒険", "ボウケン"), ("迷宮", "メイキュウ")), "zh": (MARKET, ("牛肉面", "niúròumiàn"))}[language]
    here = str(tmp_path / "ep07.srt")

    def unreadable(*_a, **_k):
        raise OSError("the library store can't be read")
    monkeypatch.setattr(sentences, "spoiler_files", unreadable)
    monkeypatch.setattr(sentences, "choose", lambda language, keys_, **_k: {})     # no safe line anywhere
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        job = {"id": 9, "item_id": 7, "kind": "new", "store_id": "s-1"}
        kept, moved = runner._best(_SpoilSteps(spoilers), ledger, language, job, _words(*keys), here)
    assert kept == [], "no word keeps the episode's own line"
    assert moved == [{"word": k[0], "reading": k[1], "waits": True} for k in keys]


# --- step 5's rest: the waiting word made after you watch, D1's line, the journey's *no sentence yet* ---------------- #

WAITERS = {"ja": (FEST, ("準備", "じゅんび")), "zh": (MARKET, ("牛肉面", "niúròumiàn"))}


def _left(key, why):
    return {"word": key[0], "reading": key[1], "why": why}


def _mined(ledger, language, item_id, left, words=()):
    """A finished first mining of `item_id` whose pick left `left` out (the runner's `picked`)."""
    job_id = ledger.queue(language, item_id, "line", None)
    ledger.set_state(job_id, "done", picked={"words": [{"word": w, "reading": r} for w, r in words], "left": left})
    return job_id


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_waiting_word_is_made_from_its_own_episode_once_its_lines_are_let_in(tmp_path, language):
    # why: D1 / Q2 (C1) — a word with no line in anything you've watched waits; once its episode is let in (you watched
    # it; or Allowed again) the next look makes it, from that episode's own line: a level job on it naming only the
    # waiting words, Best's (`level.BEST`: kept on a watched episode, never held for pre-study), queued once
    from app.connect import level, runner
    from app.connect.ledger import LEFT_ELSEWHERE, LEFT_WAITS, LEVEL, Ledger
    from tests.test_library_store_support import migrated
    waits, other = WAITERS[language]
    store = migrated(language, shows=1, episodes=3, loose=0, tiers=("now",))
    with store, Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        (eps,) = _episodes(store)
        _generated(store)
        item = eps[2]
        _mined(ledger, language, item, [_left(waits, LEFT_WAITS), _left(other, LEFT_ELSEWHERE)])
        listed = {waits, other}
        assert level.unwait(store, language, ledger, listed, frozenset([eps[0]])) == [], "still past what you've watched"
        assert ledger.job(language, item)["state"] == "done"
        assert level.unwait(store, language, ledger, listed, frozenset([item])) == [item]
        job = ledger.job(language, item)
        assert (job["kind"], job["source"], job["state"]) == (LEVEL, level.BEST, "queued")
        assert [tuple(w) for w in json.loads(job["words"])] == [waits], "the waiting word alone, never the other"
        assert not runner.held_by_prestudy(job)
        assert level.unwait(store, language, ledger, listed, frozenset([item])) == [], "queued once: its job holds it"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_allowed_again_lets_every_waiting_word_in_and_a_word_off_the_list_stays_out(tmp_path, language):
    # why: back at Allowed every episode is let in (`let_in` None); a word you've since learned or ignored (off the
    # list) is never mined for it
    from app.connect import level
    from app.connect.ledger import LEFT_WAITS, Ledger
    from tests.test_library_store_support import migrated
    waits, other = WAITERS[language]
    store = migrated(language, shows=1, episodes=2, loose=0, tiers=("now",))
    with store, Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        (eps,) = _episodes(store)
        _generated(store)
        _mined(ledger, language, eps[0], [_left(waits, LEFT_WAITS)])
        _mined(ledger, language, eps[1], [_left(other, LEFT_WAITS)])
        assert level.unwait(store, language, ledger, {waits}, None) == [eps[0]]
        assert ledger.job(language, eps[1])["state"] == "done"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_only_the_newest_pick_says_what_waits(tmp_path, language):
    # why: the newest pick of an episode that names the word is its record: once a later job picked it with its lines
    # let in, nothing of it waits any more — never queued again at every look
    from app.connect import level
    from app.connect.ledger import LEFT_WAITS, Ledger, waiting_of
    from tests.test_library_store_support import migrated
    waits, _other = WAITERS[language]
    store = migrated(language, shows=1, episodes=2, loose=0, tiers=("now",))
    with store, Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        (eps,) = _episodes(store)
        _generated(store)
        _mined(ledger, language, eps[0], [_left(waits, LEFT_WAITS)])
        assert waiting_of(ledger.conn, language) == {eps[0]: [waits]}
        again = ledger.queue_level(language, eps[0], [waits], source="best-sentence")    # its words let in now
        ledger.set_state(again, "done", picked={"words": [{"word": waits[0], "reading": waits[1]}]})
        assert waiting_of(ledger.conn, language) == {}
        assert level.unwait(store, language, ledger, {waits}, None) == []


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_waiting_word_outlives_a_top_up_on_its_episode_and_is_made_once_you_watch_it(tmp_path, language):
    # why: the lead's s2 ruling — the count may hide a waiting word, a card may not be lost. Under None a word of an
    # unwatched episode waits; a top-up then picks that same episode for a newly listed word (which waits too); you
    # mark the episode watched: both words are made from its own line, the first one as well as the top-up's
    from app.connect import level, status
    from app.connect.ledger import LEFT_WAITS, Ledger, waiting_of
    from tests.test_library_store_support import migrated
    waits, other = WAITERS[language]
    store = migrated(language, shows=1, episodes=3, loose=0, tiers=("now",))
    with store, Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        (eps,) = _episodes(store)
        _generated(store)
        item = eps[2]
        _mined(ledger, language, item, [_left(waits, LEFT_WAITS)])
        topped = ledger.queue_level(language, item, [other])             # the list grew: a top-up on that episode
        ledger.set_state(topped, "done", picked={"words": [], "left": [_left(other, LEFT_WAITS)]})
        assert waiting_of(ledger.conn, language) == {item: [waits, other]}, "the top-up's pick never hides the first"
        assert status._waits(ledger.conn, language) == [[item, 2]], "the count reads the same source"
        safe = lambda: frozenset(i for i, (ok, _next) in _flags(store, language).items() if ok)
        assert level.unwait(store, language, ledger, {waits, other}, safe()) == [], "not watched yet"
        store.set_watched([item])                                         # you watch it
        _generated(store)                       # the Generate the mark owes (keep off): the list as handed
        assert level.unwait(store, language, ledger, {waits, other}, safe()) == [item]
        job = ledger.job(language, item)
        assert [tuple(w) for w in json.loads(job["words"])] == [waits, other]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_2x_store_upgraded_keeps_its_prestudied_columns_and_has_seen_before_once_it_has_titles(language):
    # why: #948's GitHub red — *Seen it before*'s column is made with the pre-studied ones, but a 2.x store (schema 1)
    # has no `works` table: the ALTER failed and took the pre-studied columns' make down with it. Now each is made
    # where its table is; the store's titles, once made, carry the column
    import sqlite3
    from app import library_store as ls
    from tests.test_library_store_support import library, schema1_store
    _d, _u, doc = library(language, shows=2, episodes=3)
    data_dir, user_files_dir, db = schema1_store(language, doc)
    assert ls.maintain(language, data_dir, user_files_dir) == ls.EXIT_DONE
    conn = sqlite3.connect(db)
    try:
        assert set(ls.PRESTUDIED_COLUMNS) <= {r[1] for r in conn.execute("PRAGMA table_info(items)")}
        works = {r[1] for r in conn.execute("PRAGMA table_info(works)")}
        assert not works or "seen_before" in works
    finally:
        conn.close()


def _watch_and_list(store, item, words_of):
    """You mark `item` watched -> (did the mark move what counts: `order_version`, so a Generate follows; the list
    that Generate gives: the words of the episodes that still count, as the library's `keep_watched` says)."""
    from app.connect import library
    before = store.versions().get("order_version")
    store.set_watched([item])
    moved = store.versions().get("order_version") != before
    _generated(store)
    listed = {key for item_id, keys in words_of.items() if library.counts(store, store.item(item_id)) for key in keys}
    return moved, listed


def _generated(store):
    """A Generate read the store as it stands (`record_analysed`, at its end): the list a look is handed is its list,
    as current as the order (CONNECT-SWEEP 2: `level.unwait` holds while the list is older than the order)."""
    store.record_analysed(store.versions()["order_version"])


def _waiting_on(store, ledger, language, item, waits):
    """Under *None*: `item` (unwatched) was mined and its pick left `waits` waiting; not let in yet."""
    from app.connect import level
    from app.connect.ledger import LEFT_WAITS, waiting_of
    _mined(ledger, language, item, [_left(waits, LEFT_WAITS)])
    assert waiting_of(ledger.conn, language) == {item: [waits]}
    assert level.unwait(store, language, ledger, {waits}, _let_in(store, language)) == [], "not watched yet"


def _let_in(store, language):
    return frozenset(i for i, (ok, _next) in _flags(store, language).items() if ok)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_spoilers_none_a_waiting_word_is_made_once_watched_while_watched_episodes_keep_counting(tmp_path, language):
    # why: the lead's question (A) — *Keep studying watched episodes* on: the mark moves no list (no Generate), the
    # word is still listed, so the next look queues its episode's own job (Best, on the watched line)
    from app.connect import level
    from app.connect.ledger import Ledger
    from tests.test_library_store_support import migrated
    waits, other = WAITERS[language]
    store = migrated(language, shows=1, episodes=3, loose=0, tiers=("now",))
    with store, Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        (eps,) = _episodes(store)
        store.set_library_options(keep_watched=True)
        _generated(store)
        _waiting_on(store, ledger, language, eps[1], waits)
        moved, listed = _watch_and_list(store, eps[1], {eps[0]: [other], eps[1]: [waits], eps[2]: [other]})
        assert not moved and waits in listed
        assert level.unwait(store, language, ledger, listed, _let_in(store, language)) == [eps[1]]
        job = ledger.job(language, eps[1])
        assert [tuple(w) for w in json.loads(job["words"])] == [waits] and job["source"] == level.BEST


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_spoilers_none_a_waiting_word_only_in_its_episode_leaves_with_it_when_watched_episodes_stop_counting(
        tmp_path, language):
    # why: the lead's question (B) and Sonic's ruling (12-09) — *Keep studying watched episodes* off (the default): the
    # mark moves what counts, the Generate that follows drops the episode's words, so the look finds the word off the
    # list: no card. Its waiting record is cleared then, so the watched episode no longer says *1 word waits* for a
    # word that will never come; the window's *why no card* says it left the list. Should it come back later, the
    # episode that has it picks it itself (from what you've watched), not this record
    from app.connect import level, status
    from app.connect.ledger import LEFT_OFF_LIST, LEVEL, Ledger, left_of, waiting_of
    from tests.test_library_store_support import migrated
    waits, other = WAITERS[language]
    store = migrated(language, shows=1, episodes=3, loose=0, tiers=("now",))
    path = str(tmp_path / "ledger.sqlite")
    with store, Ledger(path) as ledger:
        (eps,) = _episodes(store)
        _generated(store)
        _waiting_on(store, ledger, language, eps[1], waits)
        moved, listed = _watch_and_list(store, eps[1], {eps[0]: [other], eps[1]: [waits], eps[2]: [other]})
        assert moved and waits not in listed
        assert level.unwait(store, language, ledger, listed, _let_in(store, language)) == []
        assert ledger.job(language, eps[1])["kind"] != LEVEL, "no job made for it"
        assert waiting_of(ledger.conn, language) == {}, "the record is cleared"
        assert status._waits(ledger.conn, language) == [], "the row no longer says it waits"
        assert left_of(language, (eps[1],), path)[eps[1]] == [{"word": waits[0], "why": LEFT_OFF_LIST}]
        assert level.unwait(store, language, ledger, listed | {waits}, _let_in(store, language)) == [], \
            "listed again later: the episode that has it picks it, not this record"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_waiting_word_of_an_unwatched_episode_that_leaves_the_list_stops_waiting_and_one_still_listed_waits_on(
        tmp_path, language):
    # why: Sonic's ruling (12-09) — a word off the list (learned, ignored, its episode no longer counting) never gets a
    # card, so its *waits* line is cleared whether or not its episode is watched yet; a word still listed keeps waiting
    from app.connect import level
    from app.connect.ledger import LEFT_WAITS, Ledger, waiting_of
    from tests.test_library_store_support import migrated
    waits, other = WAITERS[language]
    store = migrated(language, shows=1, episodes=3, loose=0, tiers=("now",))
    with store, Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        (eps,) = _episodes(store)
        _generated(store)
        _mined(ledger, language, eps[2], [_left(waits, LEFT_WAITS), _left(other, LEFT_WAITS)])
        assert level.unwait(store, language, ledger, {other}, _let_in(store, language)) == []
        assert waiting_of(ledger.conn, language) == {eps[2]: [other]}


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_spoilers_none_a_waiting_word_also_in_a_later_episode_is_made_from_the_watched_line_before_it(
        tmp_path, language):
    # why: the lead's question (C) — off as in B, but the word is also in the next episode, which still counts: the
    # list keeps it, so the look queues the watched episode's own job for it before you reach the later one (which is
    # not let in)
    from app.connect import level
    from app.connect.ledger import Ledger
    from tests.test_library_store_support import migrated
    waits, other = WAITERS[language]
    store = migrated(language, shows=1, episodes=3, loose=0, tiers=("now",))
    with store, Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        (eps,) = _episodes(store)
        _generated(store)
        _waiting_on(store, ledger, language, eps[1], waits)
        moved, listed = _watch_and_list(store, eps[1], {eps[0]: [other], eps[1]: [waits], eps[2]: [waits, other]})
        assert moved and waits in listed
        let_in = _let_in(store, language)
        assert eps[1] in let_in and eps[2] not in let_in
        assert level.unwait(store, language, ledger, listed, let_in) == [eps[1]]
        job = ledger.job(language, eps[1])
        assert [tuple(w) for w in json.loads(job["words"])] == [waits] and job["source"] == level.BEST


# --- CONNECT-SWEEP 2: the race — Connect's look before the Generate a watched mark owes ----------------------------- #

@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("also_later", [False, True])
def test_a_look_before_the_marks_generate_neither_makes_nor_clears_a_waiting_word_and_the_look_after_it_decides(
        tmp_path, language, also_later):
    # why: keep off (the default), a watched mark bumps the order and owes a Generate; Connect's run looks (its inbox,
    # the level look, `unwait`) before `prepare` and before the Generate after mining, so its look still holds the OLD
    # list — the word listed (its episode counted then) and its episode let in (the mark, now): a Best job on the
    # watched episode for a word the Generate drops (Sonic's (B): no card). The look while the list is older than the
    # order makes nothing and clears nothing; the look after the Generate decides: (B) gone and cleared, or (C) the
    # word also in a later episode, still listed, made from the watched line
    from app.connect import level
    from app.connect.ledger import LEVEL, Ledger, waiting_of
    from tests.test_library_store_support import migrated
    waits, other = WAITERS[language]
    store = migrated(language, shows=1, episodes=3, loose=0, tiers=("now",))
    with store, Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        (eps,) = _episodes(store)
        _generated(store)
        _waiting_on(store, ledger, language, eps[1], waits)
        words_of = {eps[0]: [other], eps[1]: [waits], eps[2]: [waits, other] if also_later else [other]}
        old = {key for keys in words_of.values() for key in keys}           # the list before the mark: eps[1] counts
        store.set_watched([eps[1]])
        let_in = _let_in(store, language)
        assert store.journey_pending() and eps[1] in let_in, "the mark lets it in and owes a Generate"
        assert level.unwait(store, language, ledger, old, let_in) == [], "a word from the old list"
        assert ledger.job(language, eps[1])["kind"] != LEVEL
        assert waiting_of(ledger.conn, language) == {eps[1]: [waits]}, "still waiting: nothing decided on a stale list"
        _generated(store)                                                   # the Generate ends
        new = {key for item_id, keys in words_of.items() if item_id != eps[1] for key in keys}
        assert (waits in new) == also_later
        if also_later:
            assert level.unwait(store, language, ledger, new, let_in) == [eps[1]]
            job = ledger.job(language, eps[1])
            assert [tuple(w) for w in json.loads(job["words"])] == [waits] and job["source"] == level.BEST
        else:
            assert level.unwait(store, language, ledger, new, let_in) == []
            assert ledger.job(language, eps[1])["kind"] != LEVEL and waiting_of(ledger.conn, language) == {}


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_list_older_than_the_order_clears_no_waiting_word_it_lacks(tmp_path, language):
    # why: the other half of the stale list — a word it lacks is not "off the list" yet (any move since it may bring
    # it back): `unwait_gone` waits for the Generate's list as `unwait`'s making does
    from app.connect import level
    from app.connect.ledger import LEFT_WAITS, Ledger, waiting_of
    from tests.test_library_store_support import migrated
    waits, other = WAITERS[language]
    store = migrated(language, shows=1, episodes=3, loose=0, tiers=("now",))
    with store, Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        (eps,) = _episodes(store)
        _generated(store)
        _mined(ledger, language, eps[2], [_left(waits, LEFT_WAITS), _left(other, LEFT_WAITS)])
        store.set_watched([eps[0]])                                         # the order moves (keep off)
        assert level.unwait(store, language, ledger, {other}, _let_in(store, language)) == []
        assert waiting_of(ledger.conn, language) == {eps[2]: [waits, other]}, "nothing cleared on a stale list"
        _generated(store)
        assert level.unwait(store, language, ledger, {waits, other}, _let_in(store, language)) == []
        assert waiting_of(ledger.conn, language) == {eps[2]: [waits, other]}, "listed by the Generate: still waits"


def test_a_store_that_cant_say_whether_its_list_is_current_decides_nothing(tmp_path):
    # why: the staleness read failing (a busy store) raises out of the look (`connect_verbs._level` skips it, the next
    # look reads again): no job, the waiting record untouched
    import sqlite3 as _sqlite3
    from app.connect import level
    from app.connect.ledger import LEFT_WAITS, Ledger, waiting_of
    waits, other = WAITERS["ja"]

    class Busy:
        def journey_pending(self):
            raise _sqlite3.OperationalError("database is locked")

    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        _mined(ledger, "ja", 7, [_left(waits, LEFT_WAITS)])
        with pytest.raises(_sqlite3.OperationalError):
            level.unwait(Busy(), "ja", ledger, {other}, None)
        assert waiting_of(ledger.conn, "ja") == {7: [waits]} and ledger.job("ja", 7)["state"] == "done"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_connects_look_after_the_generate_makes_the_word_the_look_before_it_held(monkeypatch, tmp_path, language):
    # why: Connect's own look (`connect_verbs._level`, each look reading `results/` and the safe items afresh) — the
    # look between the mark and its Generate queues nothing; the first look after it makes the word (no word lost),
    # once (its job holds it: no job again at every look)
    from app.cli import connect_verbs
    from app.connect import ledger as book, level
    from app.connect.ledger import Ledger
    from tests.test_library_store_support import migrated
    waits, other = WAITERS[language]
    path = str(tmp_path / "ledger.sqlite")
    store = migrated(language, shows=1, episodes=3, loose=0, tiers=("now",))
    with store:
        (eps,) = _episodes(store)
        _generated(store)
        with Ledger(path) as ledger:
            _waiting_on(store, ledger, language, eps[1], waits)
        lists = {"now": ("sig-1", {waits, other}, {})}
        monkeypatch.setattr(connect_verbs, "_read_list", lambda lang: lists["now"])
        monkeypatch.setattr(level, "check", lambda *a, **k: {"queued": [], "new": 0, "first": False, "waiting": False})
        monkeypatch.setattr(sentences, "spoiler_items", lambda lang, ai, mode: _let_in(store, lang))
        monkeypatch.setattr(book, "Ledger", lambda *a, **k: Ledger(path))
        loaded = {"logic": {"spoilers": "none"}}
        store.set_watched([eps[1]])
        assert connect_verbs._level(store, language, loaded)["unwaited"] == []
        _generated(store)
        lists["now"] = ("sig-2", {waits, other}, {})        # also in eps[2], which still counts: listed
        assert connect_verbs._level(store, language, loaded)["unwaited"] == [eps[1]]
        assert connect_verbs._level(store, language, loaded)["unwaited"] == []


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_later_pick_that_names_a_waiting_word_decides_it_and_one_that_doesnt_leaves_it_waiting(tmp_path, language):
    # why: the pick that names a word last says what it is — sent to Anki Miner (made, or turned down: its own reason)
    # or cut from another episode's line is no longer waiting; a pick that never named it (a top-up's other words)
    # leaves it waiting
    from app.connect.ledger import LEFT_ELSEWHERE, LEFT_WAITS, Ledger, waiting_of
    waits, other = WAITERS[language]
    with Ledger(str(tmp_path / "ledger.sqlite")) as ledger:
        _mined(ledger, language, 7, [_left(waits, LEFT_WAITS), _left(other, LEFT_WAITS)])
        later = ledger.queue_level(language, 7, [other])
        ledger.set_state(later, "done", picked={"words": [], "left": [_left(other, LEFT_ELSEWHERE)]})
        assert waiting_of(ledger.conn, language) == {7: [waits]}
        again = ledger.queue_level(language, 7, [waits])
        ledger.set_state(again, "done", picked={"words": [{"word": waits[0], "reading": waits[1]}]})
        assert waiting_of(ledger.conn, language) == {}


def test_the_items_let_in_are_the_files_let_in(monkeypatch, tmp_path):
    watched, nxt, later = (str(tmp_path / f"ep0{n}.srt") for n in (1, 2, 3))
    info = _info((watched, 1, True, False), (nxt, 2, False, True), (later, 3, False, False))
    monkeypatch.setattr(sentences, "_dates", lambda language, ai, wait=True: (info, {}))
    sentences._SAFE.clear()
    assert sentences.spoiler_items("ja", False, "none") == frozenset([1])
    assert sentences.spoiler_items("ja", False, "next") == frozenset([1, 2])
    assert sentences.spoiler_items("ja", False, "allowed") is None


@pytest.mark.parametrize("mode, let_in", [("none", frozenset([4])), ("allowed", None)])
def test_connects_look_makes_the_waiting_words_whatever_the_list_did(monkeypatch, mode, let_in):
    # why: a watched mark moves no list — the level raise's look (`level.check`) passes it by — so the waiting words
    # are looked at on every look, with the items *Spoilers* lets in now
    from app.cli import connect_verbs
    from app.connect import ledger, level
    seen = {}
    monkeypatch.setattr(connect_verbs, "_read_list", lambda lang: ("sig", {FEST}, {}))
    monkeypatch.setattr(level, "check", lambda *a, **k: {"queued": [], "new": 0, "first": False, "waiting": False})
    monkeypatch.setattr(sentences, "spoiler_items", lambda language, ai, m: seen.setdefault("mode", m) and let_in)

    def unwait(store, language, ledger, listed, allowed):
        seen.update(listed=listed, allowed=allowed)
        return [4]
    monkeypatch.setattr(level, "unwait", unwait)
    monkeypatch.setattr(ledger, "Ledger", lambda *a, **k: type("L", (), {"close": lambda self: None})())
    got = connect_verbs._level(object(), "ja", {"logic": {"spoilers": mode}})
    assert got["unwaited"] == [4]
    assert seen["listed"] == {FEST} and seen["allowed"] == let_in


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_status_record_counts_each_episodes_waiting_words_and_never_calls_them_nothing_new(tmp_path, language):
    # why: D1 — one line on the episode, counted from its newest pick; an episode all of whose words wait made no card,
    # and that is no *Nothing new to mine* (Anki had nothing: its words wait for you)
    from app.connect import runner, status
    from app.connect.ledger import LEFT_ELSEWHERE, LEFT_WAITS, Ledger
    waits, other = WAITERS[language]
    path = str(tmp_path / "ledger.sqlite")
    with Ledger(path) as ledger:
        _mined(ledger, language, 7, [_left(waits, LEFT_WAITS), _left(other, LEFT_WAITS)])
        _mined(ledger, language, 8, [_left(other, LEFT_ELSEWHERE)])
        for job_id in (ledger.job(language, 7)["id"], ledger.job(language, 8)["id"]):
            ledger.set_state(job_id, "done", reason=runner.NO_WORDS)
        assert status._waits(ledger.conn, language) == [[7, 2]]
    assert status.nothing(language, path) == [8]


def test_the_feed_says_an_episodes_waiting_words_and_an_open_job_speaks_first():
    from app.connect import feed
    rec = {"languages": {"ja": {"waits": [[7, 3], [9, 1]],
                                "jobs": [{"job": 5, "item": 9, "state": "queued", "kind": "level"}]}}}
    got = feed.build(rec, "ja")
    assert (got.items[7].kind, got.items[7].waits) == (feed.WAITS, 3)
    assert got.items[9].kind == feed.WAITING


def test_an_episodes_waiting_words_are_its_one_line_over_its_cards_or_alone():
    # why: D1 — mined with cards: its ✓'s hover says how many wait; none made (every word waits): its own quiet status
    # says so, never *Waiting* (Connect has nothing to do until you watch it) nor *Nothing new to mine*
    from app.connect import feed
    from app.services import view_rows as V
    said = feed.Item(kind=feed.WAITS, words=feed.WORDS[feed.WAITS], tip="", job=None, made=0, total=0, waits=4)
    in_anki = V.Status("in_anki", "18", V.STRINGS["tip_in_anki"].format(n=18), "ok")
    st = V._connected(in_anki, said, "video")
    assert (st.kind, st.label) == ("in_anki", "18")
    assert st.tip == in_anki.tip + "\n" + V.STRINGS["tip_waits"].format(n=4)
    waiting = V.Status("waiting", V.STRINGS["waiting"], "", "dim")
    st = V._connected(waiting, said, "video")
    assert (st.kind, st.label, st.tip, st.tone) == ("waits", V.STRINGS["waits"].format(n=4),
                                                    V.STRINGS["tip_waits"].format(n=4), "faint")
    one = V._connected(waiting, said._replace(waits=1), "video")
    assert (one.label, one.tip) == (V.STRINGS["waits_one"], V.STRINGS["tip_waits_one"])


def test_a_rows_waiting_words_are_summed_over_its_episodes():
    from app.connect import feed
    from app.services import view_rows as V
    said = lambda n: feed.Item(kind=feed.WAITS, words=feed.WORDS[feed.WAITS], tip="", job=None, made=0, total=0, waits=n)

    class E:
        def __init__(self, i):
            self.id, self.cards, self.deleted, self.online = i, 5, False, None
    in_anki = V.Status("in_anki", "10", "Mined · 10 cards in Anki", "ok")
    st = V._row_connected(in_anki, [E(1), E(2), E(3)], {1: said(2), 3: said(3)}, "video")
    assert st.tip == in_anki.tip + "\n" + V.STRINGS["tip_waits"].format(n=5)


def test_the_journey_head_names_spoilers_only_while_it_filters():
    # why: *Allowed* is today's page to the bit (no key); the page says *no sentence yet* only under the setting
    from app import journey_render
    assert "spoilers" not in journey_render.page_settings({})
    assert "spoilers" not in journey_render.page_settings({"logic": {"spoilers": "allowed"}})
    assert journey_render.page_settings({"logic": {"spoilers": "none"}})["spoilers"] == "none"
    assert journey_render.page_settings({"logic": {"spoilers": "next"}})["spoilers"] == "next"


def _first_unwatched_word_lines(spoilers):
    """(headless Edge) The lines' part of the first word of the first unwatched episode, on a page with no sentences
    (every word has none), its head's *Spoilers* `spoilers` (None: no key, Allowed)."""
    import sys
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path.insert(0, here)
    import tempfile
    import journey_page_fixture as fx
    from journey_page_edge import Edge
    parts = fx.build("ja", 40, sentences=0)
    if spoilers:
        parts["head"]["settings"]["spoilers"] = spoilers
    folder = tempfile.mkdtemp(prefix="spoil-page-")
    path = os.path.join(folder, "page.html")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(fx.assemble(parts))
    with Edge() as e:
        assert e.open("file:///" + path.replace("\\", "/"), seconds=60), e.errors()
        return e.evaluate("(async () => { const J = window.__J, p = J.page; let i = 0; while (i < p.count() - 1 && "
                          "p.ep(i).watched) i++; J.go(i, 0); await J.loadEp(i); J.go(i, 0); J.drawWord(); "
                          "const l = document.querySelector('[data-r=lines]'); return l ? l.innerText : null; })()")


def _edge():
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from journey_page_edge import find_edge
    return find_edge()


@pytest.mark.skipif(not _edge(), reason="Edge isn't installed")
def test_the_journey_says_no_sentence_yet_for_a_word_with_none_only_under_spoilers():
    # why: C1 — under *None* a word with no line in anything you've watched shows that it waits (its card comes after
    # you watch its episode); at Allowed a word with no line is today's page (nothing said)
    said = _first_unwatched_word_lines("none")
    assert said is not None and "No sentence yet" in said and "from what you've watched" in said, said
    plain = _first_unwatched_word_lines(None)
    assert plain is not None and "No sentence yet" not in plain, plain


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_seen_it_before_is_one_title_field_with_its_undo_and_the_feed_reads_it(language):
    # why: Q4 — *Seen it before* is the title's own mark (a column on works, made at a writer's open), one change with
    # its Undo, read by the window's feed; marking it again changes nothing
    from tests.test_library_store_support import migrated
    store = migrated(language, shows=1, episodes=2, loose=0, tiers=("now",))
    with store:
        work = store.conn.execute("SELECT work_id FROM items WHERE work_id IS NOT NULL LIMIT 1").fetchone()[0]
        assert store.seen_before_works() == set()
        change = store.set_seen_before([work], True)
        assert change is not None and store.seen_before_works() == {work}
        assert store.set_seen_before([work], True) is None, "already marked: nothing changed"
        feed = store.read_feed(None, None)
        assert next(w for w in feed["works"] if w["id"] == work)["seen_before"]
        store.undo(change)
        assert store.seen_before_works() == set()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_title_seen_before_counts_every_episode_watched_and_its_unmark_takes_them_back(language):
    # why: Q4 — ⋯ *Seen it before* on a show you saw elsewhere: every episode of it is safe (its sentences may be
    # used), none of it is *next*; its marks stay as they are (nothing watched written); another show is untouched
    from tests.test_library_store_support import migrated
    store = migrated(language, shows=2, episodes=3, loose=0, tiers=("now",))
    with store:
        first, second = _episodes(store)
        work = store.conn.execute("SELECT work_id FROM items WHERE id = ?", (second[0],)).fetchone()[0]
        assert work is not None
        store.set_seen_before([work], True)
        flags = _flags(store, language)
        assert [flags[i] for i in second] == [(True, False)] * 3
        assert not any(flags[i][0] for i in first), "another title is untouched"
        assert not store.conn.execute(f"SELECT COUNT(*) FROM items WHERE watched AND id IN ({','.join('?' * 3)})",
                                      second).fetchone()[0], "no watched mark written"
        store.set_seen_before([work], False)
        assert not any(_flags(store, language)[i][0] for i in second)


# --- ⋯ *Seen it before*: the window's writer, the row, the menu --------------------------------------------------- #

def test_the_windows_writer_marks_a_title_seen_before_with_its_undo_and_replays_it_after_a_crash(
        lib, make_writer, short_lock_wait):
    # why: the ⋯ press goes through the window's one writer (pending → saved, on the Undo stack); a store busy at the
    # press keeps it in the journal, and a crash before it lands replays it at the next start (the command is
    # idempotent: a title marked already keeps its date)
    w, heard = make_writer()
    work = lib.store.item(lib.ids("now")[0])["work_id"]
    w.set_seen_before([work], True, label="Seen it before")
    assert h.until(lambda: heard.saved)
    assert lib.store.seen_before_works() == {work}
    w.undo()
    assert h.until(lambda: heard.undone)
    assert lib.store.seen_before_works() == set()
    holder = LockHolder(lib.db)
    w.set_seen_before([work], True)
    assert h.until(lambda: [op for op, _ids in journalled(lib.language)] == ["set_seen_before"])
    w._abandon()                                        # the crash
    holder.release()
    w2, _heard2 = make_writer()
    assert w2.replay()
    assert h.until(lambda: lib.store.seen_before_works() == {work})


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_titles_row_carries_its_seen_it_before_mark_through_the_first_screens_cache(language):
    # why: the ⋯ entry's tick reads the row (`Row.seen`, from the title the feed reads); the first screen's cache keeps
    # it, and a cache written before the field reads it as unmarked, never an error
    import json as _json
    from app.services import view_rows as V
    from tests.test_library_store_support import migrated
    store = migrated(language, shows=2, episodes=2, loose=0, tiers=("now",))
    with store:
        first, second = _episodes(store)
        work = store.conn.execute("SELECT work_id FROM items WHERE id = ?", (second[0],)).fetchone()[0]
        store.set_seen_before([work], True)
        feed = store.read_feed(None, None)
    view = V.build({r["id"]: r for r in feed["items"]}, {w["id"]: w for w in feed["works"]}, {}, language=language)
    marks = {r.work_id: r.seen for r in view.rows}
    assert marks[work] is True and [m for w, m in marks.items() if w != work] == [False]
    back = V.from_cache(_json.loads(_json.dumps(V.to_cache(view))), language)
    assert {r.work_id: r.seen for r in back.rows} == marks
    old = V.to_cache(view)
    old["rows"] = [list(r[:V.Row._fields.index("seen")]) + [None] for r in old["rows"]]   # before: `string` here
    assert not any(r.seen for r in V.from_cache(_json.loads(_json.dumps(old)), language).rows)


# --- D2: the switch-on offer — cards waiting in Anki with a sentence from something you haven't watched ------------- #

def _made(ledger, language, item_id, cards):
    """Connect made `cards` [(note, word, reading, sentence)] from `item_id`'s lines (a finished first mining)."""
    job_id = ledger.queue(language, item_id, "line", None)
    ledger.set_state(job_id, "done")
    for note, word, reading, sentence in cards:
        ledger.conn.execute("INSERT INTO outcomes (job_id, word, reading, sentence, outcome, note_id, attempt) "
                            "VALUES (?, ?, ?, ?, 'made', ?, 1)", (job_id, word, reading, sentence, note))
    ledger.conn.commit()


class _Anki:
    """AnkiConnect's two reads the offer asks (`find_cards` / `cards_info`): each note one card, `reps` its reviews."""

    def __init__(self, reps):
        self.reps, self.asked = reps, []

    def find_cards(self, _url, query):
        self.asked.append(query)
        notes = [int(n) for n in query.split(":", 1)[1].split(",")]
        return [n * 10 for n in notes if n in self.reps]

    def cards_info(self, _url, ids, chunk=250):
        return [{"cardId": c, "note": c // 10, "reps": self.reps[c // 10]} for c in ids]


def _offer_world(monkeypatch, tmp_path, language, let_in, lines):
    from app import anki_connect
    from app.connect import ledger as book, sentences, spoiler_offer, swap
    anki = _Anki({101: 0, 102: 0, 103: 4, 104: 0})
    monkeypatch.setattr(anki_connect, "find_cards", anki.find_cards)
    monkeypatch.setattr(anki_connect, "cards_info", anki.cards_info)
    monkeypatch.setattr(sentences, "spoiler_items", lambda *_a: let_in)
    monkeypatch.setattr(swap, "choose_line", lambda _lang, word, avoid=(), reading=None, **_k:
                        (1, "x") if word in lines else None)
    asked = []
    monkeypatch.setattr(swap, "make_card", lambda *a, **k: asked.append((a, k)) or {"state": swap.ASKED})
    ledger = book.Ledger(str(tmp_path / "ledger.sqlite"))
    return spoiler_offer, ledger, anki, asked


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_switching_spoilers_on_offers_once_the_never_studied_cards_with_an_unwatched_sentence(
        monkeypatch, tmp_path, language):
    # why: D2 (Q6) — at switch-on, the cards Connect made from a line of something you haven't watched and haven't
    # studied yet are offered once: *Swap N sentences* counts those a line from what you've watched can replace, the
    # rest stay as they are; a studied card, or one from a watched episode, is never in it; asked once, never again
    (fw, fr), (ow, orr) = WAITERS[language]
    offer_mod, ledger, anki, _asked = _offer_world(monkeypatch, tmp_path, language, frozenset([1]), {fw})
    with ledger:
        _made(ledger, language, 1, [(100, ow, orr, "safe line")])                     # a watched episode's card
        _made(ledger, language, 2, [(101, fw, fr, "a"), (102, ow, orr, "b")])
        _made(ledger, language, 3, [(103, fw, fr, "c")])                              # 103: studied
        settings = {"logic": {"spoilers": "none"}}
        assert offer_mod.offer(language, ledger.conn) is None, "nothing asked before Connect's look"
        offer_mod.check(ledger, language, settings, "http://127.0.0.1:8765")
        got = offer_mod.offer(language, ledger.conn)
        assert (got["cards"], got["none"]) == (1, 1), "101 can be swapped; 102 has no line from what you've watched"
        anki.asked.clear()
        offer_mod.check(ledger, language, settings, "http://127.0.0.1:8765")
        assert anki.asked == [] and offer_mod.offer(language, ledger.conn)["id"] == got["id"], "worked out once"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_swap_them_asks_the_full_swap_for_each_card_and_leave_them_never_asks_again(monkeypatch, tmp_path, language):
    # why: *Swap them* goes through the one Swap (`swap.make_card`: in place by its own setting, its Undo) for each
    # card offered, once; *Leave them* answers it; back at Allowed and on again, the offer is worked out afresh
    (fw, fr), _other = WAITERS[language]
    offer_mod, ledger, _anki, asked = _offer_world(monkeypatch, tmp_path, language, frozenset(), {fw})
    with ledger:
        _made(ledger, language, 2, [(101, fw, fr, "a")])
        _made(ledger, language, 3, [(104, fw, fr, "d")])
        on = {"logic": {"spoilers": "next"}}
        offer_mod.check(ledger, language, on, "u")
        assert offer_mod.accept(language, ledger) == 2
        assert sorted(k["old_note"] for _a, k in asked) == [101, 104] and all(a[1] == fw for a, _k in asked)
        assert offer_mod.offer(language, ledger.conn) is None and offer_mod.accept(language, ledger) == 0
        offer_mod.check(ledger, language, {"logic": {"spoilers": "allowed"}}, "u")
        offer_mod.check(ledger, language, on, "u")
        assert offer_mod.offer(language, ledger.conn)["cards"] == 2, "switched on again: asked again"
        offer_mod.decline(language, ledger)
        offer_mod.check(ledger, language, on, "u")
        assert offer_mod.offer(language, ledger.conn) is None and len(asked) == 2


def test_an_offer_with_anki_closed_waits_for_a_look_that_can_read_it(monkeypatch, tmp_path):
    # why: never an offer worked out from half a read — Anki closed, nothing is recorded, the next look tries again
    from app import anki_connect
    (fw, fr), _other = WAITERS["ja"]
    offer_mod, ledger, _anki, _asked = _offer_world(monkeypatch, tmp_path, "ja", frozenset(), {fw})

    def closed(*_a, **_k):
        raise anki_connect.AnkiError("closed")
    monkeypatch.setattr(anki_connect, "find_cards", closed)
    with ledger:
        _made(ledger, "ja", 2, [(101, fw, fr, "a")])
        offer_mod.check(ledger, "ja", {"logic": {"spoilers": "none"}}, "u")
        assert offer_mod.offer("ja", ledger.conn) is None
        assert ledger.conn.execute("SELECT COUNT(*) FROM meta WHERE key LIKE 'spoiler_offer:%'").fetchone()[0] == 0


def test_an_offer_with_the_store_unreadable_records_nothing_and_the_next_look_works_it_out(monkeypatch, tmp_path):
    # why: decision 4 — the store says which episode each card's line came from (a line may be another episode's);
    # with it unreadable the offer would be worked out from the cards' own episodes and kept for good: record nothing
    from app.connect import library
    (fw, fr), _other = WAITERS["ja"]
    offer_mod, ledger, _anki, _asked = _offer_world(monkeypatch, tmp_path, "ja", frozenset(), {fw})

    def locked(*_a, **_k):
        raise RuntimeError("database is locked")
    monkeypatch.setattr(library, "open_store", locked)
    with ledger:
        _made(ledger, "ja", 2, [(101, fw, fr, "a")])
        offer_mod.check(ledger, "ja", {"logic": {"spoilers": "none"}}, "u")
        assert ledger.conn.execute("SELECT COUNT(*) FROM meta WHERE key LIKE 'spoiler_offer:%'").fetchone()[0] == 0
        monkeypatch.setattr(library, "open_store", lambda *_a, **_k: None)         # (no store: each card's episode)
        offer_mod.check(ledger, "ja", {"logic": {"spoilers": "none"}}, "u")
        assert offer_mod.offer("ja", ledger.conn)["cards"] == 1


def test_a_look_whose_read_of_the_answer_fails_never_offers_an_answered_one_again(monkeypatch, tmp_path):
    # why: a read of the record that fails is not "never asked": the look records nothing, the answer stands
    (fw, fr), _other = WAITERS["ja"]
    offer_mod, ledger, _anki, _asked = _offer_world(monkeypatch, tmp_path, "ja", frozenset(), {fw})
    with ledger:
        _made(ledger, "ja", 2, [(101, fw, fr, "a")])
        on = {"logic": {"spoilers": "none"}}
        offer_mod.check(ledger, "ja", on, "u")
        offer_mod.decline("ja", ledger)
        real = ledger.conn

        class Busy:                     # the ledger's connection, its read of the record locked once
            def execute(self, sql, *args):
                if sql.startswith("SELECT value FROM meta"):
                    raise sqlite3.OperationalError("database is locked")
                return real.execute(sql, *args)

            def __getattr__(self, name):
                return getattr(real, name)
        ledger.conn = Busy()
        try:
            offer_mod.check(ledger, "ja", on, "u")
        finally:
            ledger.conn = real
        assert offer_mod._load(ledger.conn, "ja")["state"] == offer_mod.DECLINED


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_swap_them_failing_on_a_card_asks_the_rest_later_and_never_one_twice(monkeypatch, tmp_path, language):
    # why: one Swap ask a card — a failure on the second card leaves the offer pending for the cards not yet asked
    # (counted so), and the next *Swap them* asks only those
    from app.connect import swap
    (fw, fr), (ow, orr) = WAITERS[language]
    offer_mod, ledger, _anki, asked = _offer_world(monkeypatch, tmp_path, language, frozenset(), {fw, ow})
    real = swap.make_card
    fail = {"on": ow}

    def flaky(*a, **k):
        if a[1] == fail["on"]:
            raise RuntimeError("database is locked")
        return real(*a, **k)
    monkeypatch.setattr(swap, "make_card", flaky)
    with ledger:
        _made(ledger, language, 2, [(101, fw, fr, "a"), (102, ow, orr, "b")])
        offer_mod.check(ledger, language, {"logic": {"spoilers": "none"}}, "u")
        assert offer_mod.offer(language, ledger.conn)["cards"] == 2
        with pytest.raises(RuntimeError):
            offer_mod.accept(language, ledger)
        assert [a[1] for a, _k in asked] == [fw]
        assert offer_mod.offer(language, ledger.conn)["cards"] == 1, "the card asked is no longer counted"
        fail["on"] = None
        assert offer_mod.accept(language, ledger) == 1
        assert [a[1] for a, _k in asked] == [fw, ow], "each card asked once"
        assert offer_mod.offer(language, ledger.conn) is None


def test_the_windows_frozen_settings_read_the_same_spoilers():
    # why: the window's settings service hands frozen settings (read-only mappings, `services.settings.freeze`): the
    # one reading of the setting must see *None* there too, or the window's ⋯ entry and greyed dial never show
    from app.services.settings import freeze
    assert sentences.spoilers_of(freeze({"logic": {"spoilers": "none"}})) == sentences.NONE
    assert sentences.spoilers_of(freeze({"logic": {"spoilers": "next"}})) == sentences.NEXT



# --- B2's dashed ✓ stone: an episode counted as watched without its mark (mock B2) ------------------------------------ #

def _show_rows(store, language):
    """The view's Current rows of the store, by work id."""
    from app.services import view_rows as V
    feed = store.read_feed(None, None)
    view = V.build({r["id"]: r for r in feed["items"]}, {w["id"]: w for w in feed["works"]}, {}, language=language)
    return {r.work_id: r for r in view.rows}


def _work_of(store, item_id):
    return store.conn.execute("SELECT work_id FROM items WHERE id = ?", (item_id,)).fetchone()[0]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_b2_an_unwatched_episode_before_its_shows_newest_watched_one_counts_and_names_it(language):
    # why: B2 — a learner who added a show at episode 3 and marked it never marks 1–2: their sentences already count
    # (`_safe`), and the stone says so with a dashed ✓ while *Spoilers* filters; its hover names the episode it is
    # before. The episodes after the newest watched one, and a show not started, count for nothing.
    from app.services import stone_plan
    from tests.test_library_store_support import migrated
    store = migrated(language, shows=2, episodes=4, loose=0, tiers=("now",))
    with store:
        first, second = _episodes(store)
        store.set_watched([first[2]])
        rows_ = _show_rows(store, language)
        works = _work_of(store, first[0]), _work_of(store, second[0])
    row = rows_[works[0]]
    third = row.episodes[2].label
    assert [e.counted for e in row.episodes] == [third, third, None, None]
    stones_ = {it.index: it.counted for it in stone_plan.plan_of(row).items if it.kind == "stone"}
    assert stones_ == {0: True, 1: True, 2: False, 3: False}, "the watched one is cut, never dashed"
    other = rows_[works[1]]
    assert [e.counted for e in other.episodes] == [None] * 4
    assert not any(it.counted for it in stone_plan.plan_of(other).items if it.kind == "stone")


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_b2_every_episode_of_a_title_seen_before_counts_and_its_unmark_takes_them_back(language):
    # why: Q4 — ⋯ *Seen it before* counts the whole title's sentences as watched (no mark written): every stone of it
    # not cut wears the dashed ✓; the unmark takes them back
    from app.services import stone_plan
    from tests.test_library_store_support import migrated
    store = migrated(language, shows=2, episodes=3, loose=0, tiers=("now",))
    with store:
        first, second = _episodes(store)
        work = _work_of(store, second[0])
        store.set_watched([second[0]])
        store.set_seen_before([work], True)
        seen = _show_rows(store, language)[work]
        store.set_seen_before([work], False)
        back = _show_rows(store, language)[work]
    assert [e.counted for e in seen.episodes] == ["", "", ""], "a seen title: every episode, watched or not"
    assert {it.index: it.counted for it in stone_plan.plan_of(seen).items if it.kind == "stone"} == \
        {0: False, 1: True, 2: True}
    assert [e.counted for e in back.episodes] == [None, None, None]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_b2_a_mark_the_window_paints_ahead_counts_the_row_again(language):
    # why: a ✓ on a stone is painted at once, before the store has it (`view_rows.marked`): the dashed ✓s follow the
    # same press — a later episode watched counts the ones before it, its Undo takes them back
    from app.services import view_rows as V
    from tests.test_library_store_support import migrated
    store = migrated(language, shows=1, episodes=4, loose=0, tiers=("now",))
    with store:
        (first,) = _episodes(store)
        row = _show_rows(store, language)[_work_of(store, first[0])]
    assert [e.counted for e in row.episodes] == [None] * 4
    ahead = V.marked(row, {first[2]: True})
    third = ahead.episodes[2].label
    assert [e.counted for e in ahead.episodes] == [third, third, None, None]
    assert V.marked(ahead, {first[2]: False}).episodes == row.episodes


def test_b2_a_row_from_a_cache_written_before_the_field_counts_nothing():
    # why: the first screen's cache from an older build has no `counted`: its rows read as counting nothing, never an
    # error (the next build counts them)
    import json as _json
    from app.services import view_rows as V
    from tests.test_library_store_support import migrated
    store = migrated("ja", shows=1, episodes=3, loose=0, tiers=("now",))
    with store:
        (first,) = _episodes(store)
        store.set_watched([first[1]])
        feed = store.read_feed(None, None)
    view = V.build({r["id"]: r for r in feed["items"]}, {w["id"]: w for w in feed["works"]}, {}, language="ja")
    cached = _json.loads(_json.dumps(V.to_cache(view)))
    back = V.from_cache(_json.loads(_json.dumps(cached)), "ja")
    assert [e.counted for e in back.rows[0].episodes] == [e.counted for e in view.rows[0].episodes]
    n = V.Episode._fields.index("counted")
    for r in cached["rows"]:
        eps = r[V.Row._fields.index("episodes")]
        eps[:] = [list(e[:n]) for e in eps]
    old = V.from_cache(_json.loads(_json.dumps(cached)), "ja")
    assert [e.counted for e in old.rows[0].episodes] == [None, None, None]
