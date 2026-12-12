"""SOURCE-PREF (*Sentences from*, Settings › Sentences › More options): the learner leans a card's sentence toward some
kinds of content — one term in the sentence score's cost, by the kind of the line's title — and, Japanese only, a spoken
word's lean counts double (TheForge `tracks/connect/work/source-pref/SPEC.md` §§ 3, 5).

What these prove, on real lines (tests/Test Resources: placed_episode.srt, night_market.srt and the score's own set):
  - ▲ more costs SOURCE (0.1) less, ▼ less 0.1 more, by the line's title's kind; *Video* is a title no kind is known for;
  - all Normal (no setting, {}, or only kinds and values the score doesn't know) is today's cost to the bit, and the run
    signature is the one it was before the setting existed;
  - a clearer sentence still always wins: ▼ i+1 beats ▲ i+2; only a close call moves;
  - the spoken-word rule is Japanese-wide (kana lemmas, set-phrase rows, grammar words, sound shapes), counts double,
    and is worked out once a table;
  - Connect's library walk gives each file its title's kind (stored, else the store's guess, else *Video*), and the
    card and the level-2 list read the same setting through one door (`connect.sentences.source_levels`).
"""
import os

import numpy as np
import pytest

from app import sentence_score as SS
from app import spoken_words
from tests.test_sentence_score import FESTIVAL, MAYBE, NIGHT, NOTICED, PREPARE, L, Library, Table

FEST = ("文化祭", "ぶんかさい")
READY = ("準備", "じゅんび")
MARKET = ("夜市", "yèshì")
TOMORROW = "我们明天去夜市吃牛肉面吧"            # night_market.srt: 12 characters
LENGTH = (14, 25)


def _moment(lib, kinds, **kw):
    """The moment with each episode's title of the kind given ({rel: kind})."""
    return lib.moment({rel: SS.Seen(n + 1, kind=kind) for n, (rel, kind) in enumerate(kinds.items())}, **kw)


def _costs(tab, moment, length=LENGTH):
    arrays, _files = SS._moment_arrays(tab, moment, None, moment.root or os.getcwd())
    cols = tab.take(sorted(tab.rows().values()))
    return SS.cost(cols, arrays, *length)[0], arrays


# --- the rate and the kinds ------------------------------------------------------------------------------------------ #

def test_the_lean_is_one_named_rate_and_a_spoken_word_counts_double():
    r = SS.rates()
    assert (r.source, r.spoken) == (0.1, 2.0)
    # the two come last: the rates before them keep their places
    assert r._fields[-2:] == ("source", "spoken") and tuple(r)[:16] == (
        1.0, 1.0, 0.03, 2, 0.5, 2 / 3, 0.3, 0.5, 5, 0.9, 0.8, 0.0, 0.15, 0.4, 0.3, 4)


def test_the_kinds_are_the_librarys_own_and_video_last():
    # why: *Sentences from*'s lines are *What is it?*'s kinds; a kind added to the store and not here would read Normal
    from app import library_store
    assert SS.KINDS == library_store.MEDIA_TYPES + ("video",)


@pytest.mark.parametrize("kind, levels, expected", [
    ("anime", {"anime": "less"}, 0.1),
    ("anime", {"anime": "more"}, -0.1),
    ("anime", {"movie": "more"}, 0.0),               # another kind's lean never touches this one
    (None, {"video": "less"}, 0.1),                  # a title no kind is known for is *Video*
    ("youtube", {"youtube": "more", "anime": "less"}, -0.1),
])
def test_more_and_less_move_a_line_a_tenth_by_its_titles_kind(tmp_path, kind, levels, expected):
    lib = Library(tmp_path)
    tab = lib.table([FEST], [("ep01", [FESTIVAL])], lambda f, n, t: L(0, f, n, t, "文化祭"))
    total, _arrays = _costs(tab, _moment(lib, {"show/ep01.srt": kind}, levels=levels))
    assert float(total[0]) == pytest.approx(expected)


@pytest.mark.parametrize("levels", [None, {}, {"anime": "sideways", "cartoon": "more", "drama": None, "movie": 1},
                                    "anime"])
def test_every_line_normal_is_todays_cost_to_the_bit_ja_and_zh(tmp_path, levels):
    # why: all Normal = today byte for byte — no term at all (not even + 0.0), so a Generate's lines are the same; an
    # older or hand-edited file (an unknown kind or value, not a dict) reads Normal
    lib = Library(tmp_path)
    ja = lib.table([FEST], [("ep01", [FESTIVAL, PREPARE]), ("ep02", [NOTICED + FESTIVAL])],
                   lambda f, n, t: L(0, f, n, t, "文化祭") if "文化祭" in t else None)
    zh = Library(tmp_path / "zh").table([MARKET], [("ep01", [NIGHT, TOMORROW])],
                                        lambda f, n, t: L(0, f, n, t, "夜市"))
    for tab, root in ((ja, lib.root), (zh, str(tmp_path / "zh"))):
        kinds = {rel: kind for (rel, _k, _d), kind in zip(tab.sources(), ("anime", "movie"))}
        plain = SS.Moment(files={os.path.normcase(os.path.abspath(os.path.join(root, *rel.split("/")))): SS.Seen(1)
                                 for rel in kinds}, root=root)
        leaned = plain._replace(files={at: seen._replace(kind=kind) for (at, seen), kind in
                                       zip(plain.files.items(), kinds.values())}, levels=levels,
                                spoken=spoken_words.is_spoken)
        before, _a = _costs(tab, plain)
        after, arrays = _costs(tab, leaned)
        assert "level" not in arrays and "spoken" not in arrays
        assert before.tobytes() == after.tobytes()


# --- a clearer sentence still always wins; a close call moves -------------------------------------------------------- #

def _two_episodes(lib, here, there, cow_there=(0,), folder="show"):
    keys = [FEST, READY]
    lines = {0: (here, (0,)), 1: (there, cow_there)}
    return lib.table(keys, [("ep01", [here]), ("ep02", [there])],
                     lambda f, n, t: L(0, f, n, t, "文化祭", cow=lines[f][1]), cowords=((0, ((0,),)), (1, ((1,),))),
                     folder=folder)


def test_a_less_i_plus_one_line_still_beats_a_more_i_plus_two_line(tmp_path):
    # anime's FESTIVAL (no other new word) set ▼, a movie's PREPARE (準備 new) set ▲: 0.1 against 0.9 — the gap rule
    lib = Library(tmp_path)
    tab = _two_episodes(lib, FESTIVAL, PREPARE, cow_there=(0, 1))
    moment = _moment(lib, {"show/ep01.srt": "anime", "show/ep02.srt": "movie"},
                     levels={"anime": "less", "movie": "more"})
    got = SS.choose("ja", [FEST], n=2, moment=moment, length=LENGTH, table=tab, shown=tab.shown())[FEST]
    assert [l.text for l in got] == [FESTIVAL, PREPARE]
    assert [l.cost for l in got] == [pytest.approx(0.1), pytest.approx(0.9)]
    assert [l.others for l in got] == [0, 1]


@pytest.mark.parametrize("lang, key, word, here, there, length", [
    ("ja", FEST, "文化祭", FESTIVAL, PREPARE, LENGTH),
    ("zh", MARKET, "夜市", NIGHT, TOMORROW, (12, 25)),
])
def test_a_close_call_goes_to_the_kind_set_more(tmp_path, lang, key, word, here, there, length):
    # two lines of equal cost: Normal keeps the files' order (ep01 first); anime ▼ and movie ▲ turn it
    lib = Library(tmp_path)
    tab = lib.table([key], [("ep01", [here]), ("ep02", [there])], lambda f, n, t: L(0, f, n, t, word))
    kinds = {"show/ep01.srt": "anime", "show/ep02.srt": "movie"}
    normal = SS.choose(lang, [key], n=2, moment=_moment(lib, kinds), length=length, table=tab, shown=tab.shown())
    leaned = SS.choose(lang, [key], n=2, moment=_moment(lib, kinds, levels={"anime": "less", "movie": "more"}),
                       length=length, table=tab, shown=tab.shown())
    assert [l.text for l in normal[key]] == [here, there]
    assert [l.text for l in leaned[key]] == [there, here], "never removed: the anime line is still there, second"


# --- spoken words ------------------------------------------------------------------------------------------------------ #

@pytest.mark.parametrize("lemma", ["おかえり", "おっと", "ちょっと", "ぺこぺこ", "ペコペコ", "ドキドキ", "ハッと", "ギュッと",
                                   "ハッキリ", "ノンビリ", "方が良い", "気が為る", "若しか為るた", "かも知れるない", "すげー"])
def test_a_spoken_word_is_known_by_japanese_wide_rules(lemma):
    # V1 hiragana lemmas · V4 sound shapes in katakana · V5 set-phrase rows (方が良い, 気がする, もしかしたら, かもしれない)
    assert spoken_words.is_spoken(lemma)


@pytest.mark.parametrize("lemma", ["スコット", "ポケット", "ホット", "ホビット", "学校", "文化祭", "食べる", "テレビ", "", None, 3])
def test_a_written_word_or_a_katakana_loanword_is_not_spoken(lemma):
    assert not spoken_words.is_spoken(lemma)


def test_the_grammar_tables_words_are_spoken():
    # V3: the analyzer's aux and particle words (their lemmas), shipped data — never a learner's sentences
    from app import dictionary_data
    lemmas = [v[0] for table in (dictionary_data.aux_words(), dictionary_data.particle_words()) for v in table.values()]
    assert lemmas, "the shipped tables are there"
    assert all(spoken_words.is_spoken(lemma) for lemma in lemmas)


def test_a_spoken_rows_lean_counts_double_and_with_every_line_normal_nothing(tmp_path):
    # rows 文化祭 (written), 気が付く and もしかしたら (set-phrase rows: spoken), each with its line in an anime episode
    lib = Library(tmp_path)
    keys = [FEST, ("気が付く", "きがつく"), ("若しか為るた", "もしかしたら")]
    lines = {FESTIVAL: (0, "文化祭"), NOTICED: (1, "気がつ"), MAYBE: (2, "もしかしたら")}
    tab = lib.table(keys, [("ep01", [FESTIVAL, NOTICED, MAYBE])],
                    lambda f, n, t: L(lines[t][0], f, n, t, lines[t][1]))
    anime = {"show/ep01.srt": "anime"}
    base, _a = _costs(tab, _moment(lib, anime))
    once, _a = _costs(tab, _moment(lib, anime, levels={"anime": "less"}))
    twice, arrays = _costs(tab, _moment(lib, anime, levels={"anime": "less"}, spoken=spoken_words.is_spoken))
    rows = tab.take(sorted(tab.rows().values()))["row"].tolist()
    assert list(arrays["spoken"][rows]) == [False, True, True]
    assert (once - base).tolist() == pytest.approx([0.1, 0.1, 0.1])
    assert (twice - base).tolist() == pytest.approx([0.1, 0.2, 0.2])
    normal, arrays = _costs(tab, _moment(lib, anime, spoken=spoken_words.is_spoken))
    assert "spoken" not in arrays and normal.tobytes() == base.tobytes()


def test_the_cost_kept_for_one_lean_is_worked_out_again_for_another(tmp_path):
    # why: the cost keeps its order-free parts (the lean among them) for the same columns and moment arrays — read
    # back for another *Sentences from* (▲ then ▼, or the spoken tick added), a stale lean would cost every line by
    # the old setting. Today a new setting is a new moment and a fresh memo; this holds the cost's own promise.
    lib = Library(tmp_path)
    keys = [FEST, ("気が付く", "きがつく"), ("若しか為るた", "もしかしたら")]
    lines = {FESTIVAL: (0, "文化祭"), NOTICED: (1, "気がつ"), MAYBE: (2, "もしかしたら")}
    tab = lib.table(keys, [("ep01", [FESTIVAL, NOTICED, MAYBE])],
                    lambda f, n, t: L(lines[t][0], f, n, t, lines[t][1]))
    anime = {"show/ep01.srt": "anime"}
    cols = tab.take(sorted(tab.rows().values()))
    kept = {}
    for kw in ({"levels": {"anime": "more"}}, {"levels": {"anime": "less"}},
               {"levels": {"anime": "less"}, "spoken": spoken_words.is_spoken}, {}):
        moment = _moment(lib, anime, **kw)
        arrays, _files = SS._moment_arrays(tab, moment, None, moment.root or os.getcwd())
        got, whole = SS.cost(cols, arrays, *LENGTH, kept=kept)[0], SS.cost(cols, arrays, *LENGTH)[0]
        assert got.tobytes() == whole.tobytes(), kw


def test_the_spoken_marks_are_worked_out_once_a_table_and_a_test_that_fails_reads_not_spoken():
    tab = Table([("おかえり", ""), ("学校", "がっこう"), ("x", "")], [("show/ep01.srt", "srt", None)], [])
    asked = []

    def test(lemma):
        asked.append(lemma)
        if lemma == "x":
            raise ValueError("a broken test")
        return spoken_words.is_spoken(lemma)
    first = SS._spoken_rows(tab, test)
    again = SS._spoken_rows(tab, test)
    assert first is again and asked == ["おかえり", "学校", "x"]
    assert first.tolist() == [True, False, False]
    assert not first.flags.writeable


# --- Connect: each title's kind, and the one door to the setting ------------------------------------------------------ #

def test_each_files_kind_is_its_titles_stored_type_else_the_stores_guess_else_video():
    from tests.test_library_store_support import migrated
    from app.connect import sentences
    store = migrated("ja", shows=3, episodes=2, loose=1, tiers=("now",))
    with store:
        works = [w for (w,) in store.conn.execute(
            "SELECT DISTINCT work_id FROM items WHERE rel_path LIKE '%.srt' ORDER BY rel_path")]
        typed, matched, plain = works[:3]
        store.set_media_type([typed], "movie")
        with store._writing():
            store.conn.execute("UPDATE works SET anilist_id = 101 WHERE id = ?", (matched,))
        rows = {r: w for r, w in store.conn.execute("SELECT rel_path, work_id FROM items")}
        info = sentences._library("ja", store, scored=True)
        by_work = {}
        for at, v in info.items():
            rel = next(r for r in rows if os.path.normcase(r.replace("/", os.sep)) in at)
            by_work.setdefault(rows[rel], set()).add(v[6])
        assert by_work[typed] == {"movie"}
        assert by_work[matched] == {"anime"}, "a subtitle with an AniList id is anime (`media_type_guess`)"
        assert by_work[plain] == {None}, "a plain subtitle folder: Video"
        assert {store.media_type(w)[0] for w in works} == {"movie", "anime", None}, "the store's own answer, the same"
        loose = [w for w in by_work if w not in works]
        assert [by_work[w] for w in loose] == [{"text"}]
        # level 0's answer keeps today's shape; the score's Seen carries the kind
        assert all(len(v) == 4 for v in sentences._library("ja", store).values())
        seen = {sentences._seen_of(v, False).kind for v in info.values()}
        assert seen == {"movie", "anime", None, "text"}


def test_the_setting_reaches_the_moment_through_one_door():
    from app.connect import sentences
    on = {"logic": {"sentence_sources": {"anime": "less", "movie": "more"}, "sentence_sources_spoken": True}}
    assert sentences.source_levels(on, "ja") == ({"anime": "less", "movie": "more"}, spoken_words.is_spoken)
    assert sentences.source_levels(on, "zh") == ({"anime": "less", "movie": "more"}, None), "Chinese: none spoken"
    off = {"logic": {"sentence_sources": {"anime": "less"}, "sentence_sources_spoken": False}}
    assert sentences.source_levels(off, "ja") == ({"anime": "less"}, None)
    for nothing in ({}, None, {"logic": {}}, {"logic": {"sentence_sources": {}}},
                    {"logic": {"sentence_sources": ["anime"], "sentence_sources_spoken": True}}):
        assert sentences.source_levels(nothing, "ja") == (None, None)


@pytest.mark.parametrize("language, spoken", [("ja", spoken_words.is_spoken), ("zh", None)])
def test_the_door_reads_the_windows_frozen_settings(language, spoken):
    # why: inside the window the settings service hands out frozen settings (`services.settings.freeze`: read-only
    # dicts, the nested ones too; mapping proxies before FROZEN-READS) — a door that took only a dict read *Sentences
    # from* there as no preference at all
    from app.connect import sentences
    from app.services.settings import freeze
    held = freeze({"logic": {"sentence_sources": {"movie": "more", "anime": "less"}, "sentence_sources_spoken": True}})
    with pytest.raises(TypeError):                  # frozen all the way down: a reader can't change what others read
        held["logic"]["sentence_sources"]["movie"] = "less"
    assert sentences.source_levels(held, language) == ({"anime": "less", "movie": "more"}, spoken)
    assert SS.lines_of(held["logic"]["sentence_sources"]) == {"anime": "less", "movie": "more"}
    assert sentences.source_levels(freeze({"logic": {"sentence_sources": {}}}), language) == (None, None)


def test_a_cards_sentence_leans_to_the_kind_the_learner_set(monkeypatch):
    # why: Connect's card asks the same score with the learner's lean — two equal lines, the movie one set ▲ wins
    from app.connect import sentences
    from tests.connect.test_e_connect_score import SETTINGS, World
    logic = dict(SETTINGS["logic"], sentence_sources={"movie": "more", "anime": "less"})
    w = World(monkeypatch, "ja", settings={"logic": logic})
    w.table(FEST, [("ep01", [FESTIVAL]), ("ep02", [PREPARE])], "文化祭")
    for name, item, kind in (("ep01", 1, "anime"), ("ep02", 2, "movie")):
        at = os.path.normcase(os.path.abspath(w.path(name)))
        w.info[at] = (item, 0.0, sentences.REAL, False, False, None, kind)
    got = sentences.choose("ja", [FEST], dial=sentences.BEST, young={}, reach=lambda item: True)[FEST]
    assert [c.text for c in got][:2] == [PREPARE, FESTIVAL]
    w.settings = dict(SETTINGS)
    sentences._DATES.clear()
    got = sentences.choose("ja", [FEST], dial=sentences.BEST, young={}, reach=lambda item: True)[FEST]
    assert [c.text for c in got][:2] == [FESTIVAL, PREPARE], "all Normal: the files' own order"


# --- the setting: placed analysis, signed only while it selects -------------------------------------------------------- #

def test_the_setting_is_placed_analysis_and_spoken_words_japanese_only():
    from app import settings_placement as P
    assert P.kind("logic.sentence_sources", "ja") == P.kind("logic.sentence_sources", "zh") == "analysis"
    assert P.kind("logic.sentence_sources.anime", "zh") == "analysis"
    assert P.kind("logic.sentence_sources_spoken", "ja") == "analysis"
    assert P.kind("logic.sentence_sources_spoken", "zh") == "neither"


def test_all_normal_signs_as_the_run_before_the_setting_existed():
    # why: a key at its default and one left out are the same run (no learner's run moves until they set a line)
    import copy
    from app import analyzer, settings_manager
    base = copy.deepcopy(settings_manager.DEFAULT_SETTINGS)
    assert base["logic"]["sentence_sources"] == {} and base["logic"]["sentence_sources_spoken"] is False
    for language in ("ja", "zh"):
        today = analyzer.settings_signature(base, language)
        assert "sentence_sources" not in today
        gone = copy.deepcopy(base)
        del gone["logic"]["sentence_sources"], gone["logic"]["sentence_sources_spoken"]
        assert analyzer.settings_signature(gone, language) == today
        leaned = copy.deepcopy(base)
        leaned["logic"]["sentence_sources"] = {"anime": "less"}
        assert analyzer.settings_signature(leaned, language) != today
        both = copy.deepcopy(leaned)
        both["logic"]["sentence_sources_spoken"] = True
        moved = analyzer.settings_signature(both, language) != analyzer.settings_signature(leaned, language)
        assert moved is (language == "ja"), "the tick is Japanese only"


@pytest.mark.parametrize("lines, tick", [
    ({"anime": "normal"}, False), ({"anime": None, "drama": 1}, False), (["anime"], False), ("anime", False),
    ({"cartoon": "more", "anime": "sideways"}, False),
    ({}, True), ({"anime": "normal"}, True),                # the tick beside no line that selects: nothing changes
])
def test_a_saved_value_that_selects_nothing_signs_as_the_default(lines, tick):
    # why: the run signature says whether a Generate's outputs could change; a Normal or unknown line (a hand edit, an
    # older file) and a tick beside no line change none, so they must not mark the learner's list out of date
    import copy
    from app import analyzer, settings_manager
    base = copy.deepcopy(settings_manager.DEFAULT_SETTINGS)
    edited = copy.deepcopy(base)
    edited["logic"]["sentence_sources"], edited["logic"]["sentence_sources_spoken"] = lines, tick
    for language in ("ja", "zh"):
        assert analyzer.settings_signature(edited, language) == analyzer.settings_signature(base, language)


def test_a_line_that_selects_signs_as_itself_whatever_else_the_file_holds():
    # the signature reads the lines as the score does (`lines_of`): an unknown line beside a real one changes nothing
    import copy
    from app import analyzer, settings_manager
    clean = copy.deepcopy(settings_manager.DEFAULT_SETTINGS)
    clean["logic"]["sentence_sources"] = {"anime": "less", "movie": "more"}
    noisy = copy.deepcopy(clean)
    noisy["logic"]["sentence_sources"] = {"cartoon": "more", "movie": "more", "drama": "normal", "anime": "less"}
    for language in ("ja", "zh"):
        assert analyzer.settings_signature(noisy, language) == analyzer.settings_signature(clean, language)
    assert SS.lines_of(noisy["logic"]["sentence_sources"]) == {"anime": "less", "movie": "more"}, "in KINDS' order"


def test_the_door_reads_a_line_that_selects_nothing_or_a_broken_logic_as_all_normal():
    from app.connect import sentences
    for settings in ({"logic": {"sentence_sources": {"anime": "normal"}, "sentence_sources_spoken": True}},
                     {"logic": "hand-edited"}, {"logic": ["sentence_sources"]}):
        assert sentences.source_levels(settings, "ja") == (None, None)


def test_a_saved_lean_merges_over_the_default_and_a_normal_line_is_never_kept(tmp_path, monkeypatch):
    # the file holds only the lines not Normal; the load reads them over the default {} (logic.* is deep-merged)
    import json
    from app import settings_manager
    path = tmp_path / "settings.json"
    path.write_text(json.dumps({"logic": {"sentence_sources": {"anime": "less"}}}), encoding="utf-8")
    monkeypatch.setattr(settings_manager, "get_settings_path", lambda: str(path), raising=False)
    got = settings_manager.load_settings()
    assert got["logic"]["sentence_sources"] == {"anime": "less"}
    assert got["logic"]["sentence_sources_spoken"] is False
    assert settings_manager.DEFAULT_SETTINGS["logic"]["sentence_sources"] == {}, "the default is never written into"
    np.testing.assert_equal(SS._levels(SS.Moment(levels=got["logic"]["sentence_sources"])),
                            np.asarray([1.0 if k == "anime" else 0.0 for k in SS.KINDS] + [0.0]))
