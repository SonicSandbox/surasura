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

import pytest

from app import sentence_score as SS
from app.connect import sentences
from tests.test_sentence_score import FESTIVAL, NIGHT, PREPARE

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
    for mode, only in (("none", [watched]), ("next", [watched]), ("allowed", None)):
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

def test_the_row_is_one_choice_of_three_steps_in_sentences_main_rows():
    from app.qt import settings_catalog as catalog, settings_strings as S
    row = next(r for r in catalog.ROWS if r.id == "spoilers")
    assert (row.section, row.kind, row.keys, row.adv) == ("sentences", "choice", ("logic.spoilers",), False)
    assert row.options == ("allowed", "next", "none")
    assert [S.OPTIONS["spoilers"][o] for o in row.options] == ["Allowed", "Next episode only", "None"]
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
