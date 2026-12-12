"""*Your word list* chooses Generate's words (WHITELIST WL-2): the third value of *Choose words by*, per language (Q7).

`settings_manager.picks(settings, language)` is the one reader of the choice: the language's own value in
`strategy_by_language`, else the top-level `strategy` (the default, and all an older build reads); "list" only while
that language has a list file. `run_args` passes `--word-list` for it; the analyzer then lists the list's words the
library holds and the learner doesn't know, in place of the level's (matched as `word_list.keys` reads the run's map),
signs the list's file with the run, and marks its plan (`word_list` in the header) so the arrival gates hold the
list's gate in the floor's place.

What a wrong answer would cost a learner: a list that quietly ignores their words (or lists the level's on top), a
Chinese library suddenly chosen by a Japanese list, a list edit that never reaches the next Generate, an older build
broken by a value it doesn't know, a coverage target fighting the list, a re-plan shown as exact while a word of their
list has just arrived unplanned.
"""
import csv
import gzip
import json
import os
import shutil
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import pytest

from app import analyzer, arrivals, replan_preview, run_args, settings_manager, word_list
from tests.test_arrivals_gates import _gates, _rec, _Phrase, _PhraseSet

# Real words of the sample libraries (samples/<lang>): two on the list and in the library, one on the list and known,
# one on the list the library never meets, one met often in the library and not on the list.
WORDS = {
    "ja": {"listed": ("地獄", "蜘蛛"), "known": "極楽", "absent": "宇宙飛行士", "unlisted": "蓮池"},
    "zh": {"listed": ("孔乙己", "茴香豆"), "known": "故乡", "absent": "宇航员", "unlisted": "掌柜"},
}


def _root():
    return Path(os.environ["SURASURA_TEST_ROOT"])


def _list_file(language, lines, name="mine.txt", encoding="utf-8"):
    """`language`'s word list, written where `word_list.path` finds it (User Files/<lang>/word_list_<lang>_…)."""
    folder = _root() / "User Files" / language
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"word_list_{language}_{name}"
    path.write_text("\n".join(lines) + "\n", encoding=encoding)
    return path


# --- picks: the one reader of the choice ------------------------------------------------------------------------ #

def test_picks_reads_the_languages_own_choice_else_the_top_level_one():
    # Why (Q7): each language has its own *Choose words by*; a learner's current value starts as every language's.
    assert settings_manager.picks({"strategy": "coverage"}, "ja") == "coverage"
    assert settings_manager.picks({"strategy": "coverage", "strategy_by_language": {"zh": "freq"}}, "zh") == "freq"
    assert settings_manager.picks({"strategy": "coverage", "strategy_by_language": {"zh": "freq"}}, "ja") == "coverage"
    assert settings_manager.picks({"strategy": "freq", "strategy_by_language": {"ja": "coverage"}}, "ja") == "coverage"


def test_picks_reads_a_word_list_only_while_that_language_has_one():
    # Why: a list chosen with no file for this language is the level (§ 2.3), never an empty Generate; Japanese's list
    # never chooses Chinese words.
    chosen = {"strategy": "freq", "strategy_by_language": {"ja": "list", "zh": "list"}}
    assert settings_manager.picks(chosen, "ja") == "freq", "no list file yet: the level"
    _list_file("ja", ["地獄"])
    assert settings_manager.picks(chosen, "ja") == "list"
    assert settings_manager.picks(chosen, "zh") == "freq", "Chinese has no list: the level"
    assert settings_manager.picks({"strategy": "freq"}, "ja") == "freq", "a list file alone chooses nothing"


@pytest.mark.parametrize("settings", [None, {}, {"strategy": "rarity"}, {"strategy_by_language": "list"},
                                      {"strategy_by_language": {"ja": 3}, "strategy": "coverage"},
                                      {"strategy_by_language": {"ja": None}}])
def test_picks_reads_a_value_no_choice_names_as_a_run_reads_it(settings):
    # Why: a hand-edited or partial settings.json never breaks Generate: anything unnamed is the level (or the
    # top-level value when only the language's own is unreadable).
    want = "coverage" if (settings or {}).get("strategy") == "coverage" else "freq"
    assert settings_manager.picks(settings, "ja") == want


def test_the_default_settings_choose_by_level_with_no_language_of_its_own():
    # Why: an older build reads only `strategy`, so the default keeps it the level and adds an empty per-language map.
    assert settings_manager.DEFAULT_SETTINGS["strategy"] == "freq"
    assert settings_manager.DEFAULT_SETTINGS["strategy_by_language"] == {}


# --- coverage_target: Coverage %'s number, per language too (Q7) ---------------------------------------------------- #

def test_coverage_target_reads_the_languages_own_number_else_the_top_level_one():
    # Why (Q7, the lead's call 2026-12-04): the choice is per language, so Coverage %'s number is too; a learner's
    # current top-level target is every language's until a language has its own (no migration, nothing rewritten).
    assert settings_manager.coverage_target({"target_coverage": 85}, "zh") == 85
    own = {"target_coverage": 85, "target_coverage_by_language": {"ja": 95}}
    assert settings_manager.coverage_target(own, "ja") == 95
    assert settings_manager.coverage_target(own, "zh") == 85, "Chinese keeps the top-level number"
    assert settings_manager.coverage_target({"target_coverage_by_language": {"zh": 70}}, "zh") == 70
    assert settings_manager.coverage_target({}, "ja") == 90 and settings_manager.coverage_target(None, "zh") == 90
    for edge in (1, 100):       # both ends of the range are a target of the language's own
        assert settings_manager.coverage_target({"target_coverage": 85, "target_coverage_by_language": {"zh": edge}},
                                                "zh") == edge


@pytest.mark.parametrize("hand_edited", ["80", True, False, 0, -5, 101, 92.5, 100.0, float("nan"), None, [80]])
def test_coverage_target_reads_a_number_no_target_could_be_as_the_top_level_one(hand_edited):
    # Why: a hand-edited per-language value never breaks Generate (92.5 would fail the run's int option) or sets a
    # target of 0 / 101 %: the top-level stands.
    settings = {"target_coverage": 88, "target_coverage_by_language": {"ja": hand_edited}}
    assert settings_manager.coverage_target(settings, "ja") == 88
    assert settings_manager.coverage_target({"target_coverage": 88, "target_coverage_by_language": "ja"}, "ja") == 88


_UNSET = object()


@pytest.mark.parametrize("hand_edited, read", [(0, 90), (101, 90), ("80", 90), (92.5, 90), (True, 90), (_UNSET, 90),
                                                (85, 85)])
def test_the_top_level_coverage_target_is_held_to_a_whole_number_1_to_100_else_90(hand_edited, read):
    # Why (Sonic, 2026-12-06): the top-level number had no check, so a hand-edited 0, 101 or "80" reached the readout
    # (and 92.5 the run's int option). It gets the per-language number's check; anything else is 90, the default.
    settings = {} if hand_edited is _UNSET else {"target_coverage": hand_edited}
    for language in ("ja", "zh"):
        assert settings_manager.coverage_target(settings, language) == read
        assert settings_manager.coverage_target(dict(settings, target_coverage_by_language={language: "x"}),
                                                language) == read      # a language's own unusable: the same


def test_the_default_settings_have_no_coverage_target_of_a_languages_own():
    # Why: an older build reads only `target_coverage`; the per-language map starts empty.
    assert settings_manager.DEFAULT_SETTINGS["target_coverage"] == 90
    assert settings_manager.DEFAULT_SETTINGS["target_coverage_by_language"] == {}


# --- run_args: Generate's argv ------------------------------------------------------------------------------------ #

def test_run_args_pass_each_languages_own_coverage_target():
    # Why: Japanese at 95 % and Chinese at the top-level 85 % are two runs with their own targets (and signatures).
    # COVERAGE-SENT (3.0.27): the target counts sentences (`sentence_target*`), the study order beside it.
    settings = {"strategy": "coverage", "sentence_target": 85, "sentence_target_by_language": {"ja": 95}}
    assert "--target-coverage=95" in run_args.analyzer_args(settings, "ja")
    zh = run_args.analyzer_args(settings, "zh")
    assert "--target-coverage=85" in zh and "--target-coverage=95" not in zh and "--coverage-order=content" in zh
    level = {"strategy": "freq", "sentence_target_by_language": {"ja": 95}}
    assert not any(a.startswith(("--target-coverage", "--coverage-order")) for a in run_args.analyzer_args(level, "ja")), \
        "a language's own number does nothing while its choice is the level"
    assert run_args.analyzer_args({"strategy": "coverage", "sentence_target": 85}, "ja") == \
        run_args.analyzer_args({"strategy": "coverage", "sentence_target": 85, "sentence_target_by_language": {}}, "ja"), \
        "no number of its own: the argv (and signature) as before"
    old = {"strategy": "coverage", "target_coverage": 85, "target_coverage_by_language": {"ja": 95}}
    assert "--target-coverage=80" in run_args.analyzer_args(old, "ja"), "the retired word target: the default 80"


def test_run_args_passes_word_list_for_the_language_that_chose_it():
    # Why (row 1): the flag alone, the file found by the analyzer; no coverage target beside it.
    _list_file("ja", ["地獄"])
    settings = {"strategy": "coverage", "sentence_target": 85, "strategy_by_language": {"ja": "list"}}
    ja = run_args.analyzer_args(settings, "ja")
    assert "--word-list" in ja and not any(a.startswith(("--target-coverage", "--coverage-order")) for a in ja)
    zh = run_args.analyzer_args(settings, "zh")
    assert "--word-list" not in zh and "--target-coverage=85" in zh, "Chinese keeps the top-level choice"


def test_run_args_with_a_list_chosen_and_no_file_are_the_levels_exactly():
    # Why: the same argv is the same run signature, so a list chosen before its file is in never costs a Generate.
    level = run_args.analyzer_args({"strategy": "freq"}, "zh")
    assert run_args.analyzer_args({"strategy": "freq", "strategy_by_language": {"zh": "list"}}, "zh") == level
    assert run_args.analyzer_args({"strategy": "list"}, "zh") == level, "a top-level list (never written) too"


def test_the_preview_is_refused_only_for_coverage_in_the_decks_language():
    # Why (row 2): a list's words don't hang on the order, so Junban's preview stays; Coverage % still refuses it — the
    # choice of the deck's language, not the other one's.
    base = {"junban_scope": "deck", "junban_deck": "Mining"}
    _list_file("ja", ["地獄"])
    assert replan_preview.unavailable(dict(base, strategy_by_language={"ja": "list"})) is None
    assert replan_preview.unavailable(dict(base, strategy="coverage")) == replan_preview.NOT_COVERAGE
    assert replan_preview.unavailable(dict(base, strategy="coverage", strategy_by_language={"ja": "freq"})) is None
    assert replan_preview.unavailable(dict(base, strategy_by_language={"ja": "coverage"})) == \
        replan_preview.NOT_COVERAGE


def test_the_list_wins_over_a_coverage_target_on_the_command_line():
    # Why: one choice (§ 3) — a hand-typed `--word-list --target-coverage=80` is a list run, in main() and in the
    # window's signature check alike (both parse through `parse_analysis_args`).
    args = analyzer.parse_analysis_args(["--language=ja", "--word-list", "--target-coverage=80"])
    assert args.word_list and args.target_coverage == 0
    assert analyzer.parse_analysis_args(["--language=ja", "--target-coverage=80"]).target_coverage == 80


# --- the run's signature ------------------------------------------------------------------------------------------ #

@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_list_signs_the_run_only_while_it_chooses(language):
    # Why: Level and Coverage sign exactly as before (no re-analysis for anyone without a list); with a list, its file
    # is in `lists` (an edit re-plans: plan_engine's "lists" part) and the flag in `args` (switching it is a Generate).
    (_root() / "User Files" / language).mkdir(parents=True, exist_ok=True)
    level = analyzer.parse_analysis_args([f"--language={language}"])
    flag = analyzer.parse_analysis_args([f"--language={language}", "--word-list"])
    before = analyzer.run_signature_parts(language, [], level, settings={})
    assert analyzer.run_signature_parts(language, [], flag, settings={}) == before, "no list file: the level's run"
    path = _list_file(language, WORDS[language]["listed"])
    with_list = analyzer.run_signature_parts(language, [], flag, settings={})
    assert with_list["lists"][:3] == before["lists"] and len(with_list["lists"]) == 4
    assert with_list["args"] == before["args"] + ["word_list"]
    assert analyzer.run_signature_parts(language, [], level, settings={}) == before, "a list file alone moves nothing"
    path.write_text("\n".join(WORDS[language]["listed"] + (WORDS[language]["absent"],)) + "\n", encoding="utf-8")
    assert analyzer.run_signature_parts(language, [], flag, settings={})["lists"] != with_list["lists"], \
        "an edit to the list is a new run"


# --- Generate on the sample libraries ------------------------------------------------------------------------------ #

@pytest.fixture
def library_env(project_root, request):
    """samples/<lang> as the sandbox's library; the learner knows one of the list's words."""
    language = request.param
    root = _root()
    shutil.copytree(os.path.join(project_root, "samples", language), str(root / "data" / language))
    uf = root / "User Files" / language
    uf.mkdir(parents=True, exist_ok=True)
    (uf / "KnownWord.json").write_text(json.dumps(
        {"words": [{"dictForm": WORDS[language]["known"], "knownStatus": "KNOWN"}]}, ensure_ascii=False),
        encoding="utf-8")
    (root / "results").mkdir()
    return root, language


def _generate(root, language, *flags):
    results = root / "results"
    with patch("app.analyzer.RESULTS_DIR", str(results)), \
         patch("app.analyzer.OUTPUT_CSV", str(results / "priority_learning_list.csv")), \
         patch("app.analyzer.OUTPUT_STATS", str(results / "file_statistics.txt")), \
         patch("app.analyzer.OUTPUT_PROGRESSIVE", str(results / "progressive_learning_list.csv")), \
         patch("sys.argv", ["analyzer.py", "--language", language, *flags]):
        return analyzer.main()


def _rows(root):
    with open(root / "results" / "priority_learning_list.csv", encoding="utf-8-sig", newline="") as handle:
        return [(row["Word"], row["Reading"]) for row in csv.DictReader(handle)]


def _header(root):
    with gzip.open(root / "results" / analyzer.PLAN_FILE, "rt", encoding="utf-8") as handle:
        return json.loads(handle.readline())


@pytest.mark.parametrize("library_env", ["ja", "zh"], indirect=True)
def test_a_generate_by_the_list_lists_its_words_the_library_holds_and_no_others(library_env):
    # Why (§ 0 line 1): the list's words in the library and not known are the list — the known one, the one the library
    # never meets and the library's own frequent words not on it are not; the rows are exactly what `word_list.keys`
    # (Connect, the coverage line) reads from this run's map, so every reader agrees; the plan says a list chose it.
    root, language = library_env
    words = WORDS[language]
    _list_file(language, ["# my words", *words["listed"], words["known"], words["absent"], ""])
    assert _generate(root, language, "--word-list") is None
    rows = _rows(root)
    lemmas = {word for word, _reading in rows}
    assert set(words["listed"]) <= lemmas, "every listed word the library holds is a row"
    assert words["known"] not in lemmas and words["absent"] not in lemmas and words["unlisted"] not in lemmas
    assert set(rows) == set(word_list.keys(language)), "Generate matched as the run's map reads"
    assert len(rows) == len(set(rows))
    assert _header(root).get("word_list") is True


def _progressive(root):
    with open(root / "results" / "progressive_learning_list.csv", encoding="utf-8-sig", newline="") as handle:
        return {row["Word"] for row in csv.DictReader(handle)}


@pytest.mark.parametrize("library_env", ["ja", "zh"], indirect=True)
def test_a_list_word_rarer_than_the_level_allows_is_a_row_with_its_sentences(library_env):
    # Why (§ 0, the list replaces the level): a learner's list word met once in the library is theirs to learn, whatever
    # the level's cut-off — a row, with an example sentence kept for it in the walk (never dropped because the level's
    # cut-off would not have reached it). The control: the same cut-off at the level lists none of them.
    root, language = library_env
    _list_file(language, WORDS[language]["listed"])
    high = {"band": "native", "min_count": 100000}          # a cut-off no word of the samples reaches
    with patch.dict(analyzer.LOGIC, selection=high):
        assert _generate(root, language) is None
        assert not (root / "results" / "priority_learning_list.csv").exists() or _rows(root) == [],             "the level at this cut-off lists nothing"
        assert _generate(root, language, "--word-list") is None
    with open(root / "results" / "priority_learning_list.csv", encoding="utf-8-sig", newline="") as handle:
        rows = {row["Word"]: row for row in csv.DictReader(handle)}
    for word in WORDS[language]["listed"]:
        assert word in rows, f"{word}: on the list, so a row"
        assert rows[word].get("Context 1", "").strip(), f"{word}: its example sentence was kept"


@pytest.mark.parametrize("selection", [None, {"band": "native", "bands_ppm": {"native": 0}, "min_count": 0}],
                         ids=["level-cut-off", "cut-off-zero"])
@pytest.mark.parametrize("library_env", ["ja", "zh"], indirect=True)
def test_the_progressive_list_follows_the_word_list_not_the_cut_off(library_env, selection):
    # Why: the study order (the progressive list, the plan's pass) is the list's words — a word off the list never
    # enters it, whether the level's cut-off is set or is 0 (where the level itself would keep every word).
    root, language = library_env
    _list_file(language, WORDS[language]["listed"])
    with patch.dict(analyzer.LOGIC, **({"selection": selection} if selection else {})):
        assert _generate(root, language, "--word-list") is None
    rows = {word for word, _reading in _rows(root)}
    progressive = _progressive(root)
    assert progressive, "the list's words are studied in an order"
    assert progressive <= rows, f"off the list: {sorted(progressive - rows)[:5]}"
    assert WORDS[language]["unlisted"] not in progressive


@pytest.mark.parametrize("library_env", ["ja"], indirect=True)
def test_a_csv_list_the_csv_reader_refuses_runs_nothing(library_env):
    # Why (review F1): a .csv list the csv module refuses (`csv.Error`) is an unreadable list: the run stops before
    # writing, as for any unreadable list — never a crash out of main(), never the level's words under the list's name.
    # (`path_utils.list_reader` raises the field limit, so a huge cell is read; the error stays possible, so caught.)
    import csv as _csv
    root, language = library_env
    _list_file(language, ["地獄,meaning", "蜘蛛,web"], name="mine.csv")
    with patch("app.word_list.read", side_effect=_csv.Error("refused")):
        assert _generate(root, language, "--word-list") == 1
    assert not (root / "results" / analyzer.PLAN_FILE).exists(), "nothing written"


@pytest.mark.parametrize("library_env", ["ja"], indirect=True)
def test_a_set_phrase_typed_as_it_is_written_is_a_row(library_env):
    # Why: a learner types a set phrase as they see it (いつの間にか, ありがとうございます), never as the lemmas
    # joined that name its row (何時の間にか, 有り難う御座るます); the walk keeps its sentences by its dictionary
    # spelling too, so it is a row with an example. (Japanese only: Chinese has no set-phrase table.)
    root, language = library_env
    _list_file(language, ["いつの間にか", "ありがとうございます"])
    assert _generate(root, language, "--word-list") is None
    with open(root / "results" / "priority_learning_list.csv", encoding="utf-8-sig", newline="") as handle:
        rows = {row["Word"]: row for row in csv.DictReader(handle)}
    assert {"何時の間にか", "有り難う御座るます"} <= set(rows), sorted(rows)
    assert all(rows[word].get("Context 1", "").strip() for word in ("何時の間にか", "有り難う御座るます"))


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_rare_list_word_takes_its_example_from_finished_content_too(language):
    # Why (F7 with a list): a word the learner listed, met once in what they still study and once in a show they've
    # finished, keeps the finished show's line as an example sentence (finished first: the line they have heard), as a
    # level row does — even under a cut-off no word reaches: the list, not the level, says which words are rows.
    import subprocess
    import sys
    from app import path_utils
    from tests.plan_file_cases import child_env
    from tests.test_generate_finished import _shows
    from tests.test_generate_watched import SEEDS
    root = os.environ["SURASURA_TEST_ROOT"]
    store, _paths, ids = _shows(language)
    (_only, _line), (later, finished_line, ahead_line) = SEEDS[language]
    assert store.finish([ids[n] for n in ("A1", "A2", "A3")]) is not None
    store.close()
    _list_file(language, [later])
    with open(path_utils.get_settings_path(), "w", encoding="utf-8") as handle:
        json.dump({"logic": {"selection": {"band": "native", "min_count": 100000}}}, handle)
    run = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "analyzer.py"), f"--language={language}",
                          "--static", "--no-open", "--word-list"], env=child_env(root), capture_output=True, text=True,
                         encoding="utf-8", errors="replace")
    assert run.returncode == 0, (run.stdout + run.stderr)[-3000:]
    with open(os.path.join(root, "results", "priority_learning_list.csv"), encoding="utf-8-sig", newline="") as handle:
        rows = {row["Word"]: row for row in csv.DictReader(handle)}
    assert set(rows) == {later}, "the list's one word, under a cut-off nothing reaches"
    contexts = [text for column, text in rows[later].items() if column.startswith("Context ") and text]
    assert any(finished_line.rstrip("。？") in text for text in contexts), contexts
    assert any(ahead_line.rstrip("。？") in text for text in contexts), contexts


def _list_view(language="ja"):
    """A `View` as `Gates.build` reads it, for a plan *Your word list* chose (its header's `word_list`)."""
    from types import SimpleNamespace
    plan = SimpleNamespace(keys=[["地獄", "ジゴク", False, False, 5]], rows=[], ties=[], spell={},
                           header={"floor": 2, "total_tokens": 1000, "word_list": True})
    return SimpleNamespace(
        language=language, plan=plan, args=SimpleNamespace(min_freq=0, exclude_freq_one=False, target_coverage=0),
        counts={("地獄", "ジゴク"): 5}, total=1000, skip_singles=False, rare=frozenset(), script="asis",
        learning=SimpleNamespace(parts={}, credits=lambda compound: []),
        known=lambda key: False, entry_of={}, phrase_set=None)


def test_the_gates_of_a_list_plan_hold_no_automatic_and_say_when_the_list_is_gone():
    # Why: Automatic never chose a list plan's rows, so an arrival is never judged by a band Automatic would pick now
    # (that would call a list plan inexact for nothing); and a list plan whose list file is gone is no longer the
    # plan's choice — stale, said, never checked against a list that isn't there.
    from tests.test_arrivals_gates import _NamesStore

    class _Store(_NamesStore):          # a store holding no name tables yet: the gate reads its (empty) records list
        def names_records(self):
            return []

    _list_file("ja", ["地獄", "蜘蛛"])
    with patch.dict(analyzer.LOGIC, selection={"auto": True}):
        gates = arrivals.Gates.build(_list_view(), _Store([], {}), remembered=None)
    assert gates.auto is False and gates.reached and "地獄" in gates.reached
    for listed in (_root() / "User Files" / "ja").glob("word_list_ja_*"):
        listed.unlink()
    gates = arrivals.Gates.build(_list_view(), _Store([], {}), remembered=None)
    assert gates.stale == "the word list isn't the plan's" and gates.reached is None


@pytest.mark.parametrize("library_env", ["ja", "zh"], indirect=True)
def test_automatic_never_picks_the_band_while_a_list_chooses(library_env, capsys):
    # Why (SPEC § 3.7 row 2): Automatic moves the level, and the list replaces the level — so with a list the band is
    # the hand-picked one, nothing is picked, remembered or said (AUTO-SAY's *Needs you* card never fires on a list).
    # The same settings at the level do pick (the control: the test would pass vacuously if Automatic never ran here).
    root, language = library_env
    _list_file(language, WORDS[language]["listed"])
    automatic = {"auto": True, "band": "occasional", "auto_max_words": 1}
    with patch.dict(analyzer.LOGIC, selection=automatic):
        assert _generate(root, language, "--word-list") is None
        listed = capsys.readouterr().out
        assert _generate(root, language) is None
        level = capsys.readouterr().out
    assert "Selection band 'occasional' ->" in listed and "(automatic" not in listed
    assert "(automatic" in level, "the level's Generate picks the band itself"


@pytest.mark.parametrize("library_env", ["ja", "zh"], indirect=True)
def test_a_level_generate_beside_a_list_file_is_the_levels(library_env):
    # Why (Q7, both languages): the other language's choice, or a list file not chosen, changes nothing — the level's
    # rows (the frequent unlisted word among them), and a plan without the list's mark.
    root, language = library_env
    _list_file(language, WORDS[language]["listed"])
    settings = {"strategy": "freq", "strategy_by_language": {"zh" if language == "ja" else "ja": "list"}}
    argv = run_args.analyzer_args(settings, language)
    assert "--word-list" not in argv
    assert _generate(root, language) is None
    rows = _rows(root)
    assert WORDS[language]["unlisted"] in {word for word, _reading in rows}, "the level lists it"
    assert "word_list" not in _header(root)


@pytest.mark.parametrize("library_env", ["ja"], indirect=True)
def test_an_empty_list_chooses_nothing_and_an_unreadable_one_runs_nothing(library_env):
    # Why (empty states): a list of comments only is a list with no words — an empty Generate, said, never the level's
    # words under the list's name; a list that can't be read stops the run before anything is written, so the next
    # Generate tries again (never a level run stamped with the list's signature).
    root, language = library_env
    path = _list_file(language, ["# nothing yet", ""])
    assert _generate(root, language, "--word-list") is None
    listed = root / "results" / "priority_learning_list.csv"
    assert not listed.exists() or _rows(root) == [], "no word listed (the run's own *No unknown words* path)"
    assert _header(root).get("word_list") is True
    plan = root / "results" / analyzer.PLAN_FILE
    stamp = plan.stat().st_mtime_ns
    with patch("app.word_list.read", side_effect=OSError("locked")):
        path.write_text("地獄\n", encoding="utf-8")
        assert _generate(root, language, "--word-list") == 1
    assert plan.stat().st_mtime_ns == stamp, "nothing written"


@pytest.mark.parametrize("library_env", ["zh"], indirect=True)
def test_a_list_saved_in_another_encoding_and_with_crlf_chooses_the_same_words(library_env):
    # Why (encodings): a list saved as GBK with Windows line ends, the way an old editor saves it, reads as UTF-8 does.
    root, language = library_env
    _list_file(language, WORDS[language]["listed"], encoding="utf-8")
    assert _generate(root, language, "--word-list") is None
    first = _rows(root)
    for old in (_root() / "User Files" / language).glob("word_list_*"):
        old.unlink()
    path = _root() / "User Files" / language / f"word_list_{language}_gbk.txt"
    path.write_bytes("\r\n".join(WORDS[language]["listed"]).encode("gbk") + b"\r\n")
    assert _generate(root, language, "--word-list") is None
    assert _rows(root) == first


# --- matching: the early superset and the exact rows --------------------------------------------------------------- #

def test_reach_and_may_match_follow_the_card_ladders_folds():
    # Why: the walk keeps examples only for words the list may reach (`_reachable`); a word it misses there can't be a
    # row, so the test must hold every name `match` would reach — a katakana name for a hiragana entry and back.
    reached = word_list.reach({"くも", "地獄", "ガッコウ"}, "ja", {"いと": "糸"})
    for name in ("くも", "クモ", "地獄", "糸", "ガッコウ", "がっこう"):
        assert word_list.may_match(name, reached, "ja"), name
    assert not word_list.may_match("極楽", reached, "ja")
    assert not word_list.may_match("クモ", {"くも"}, "zh"), "no kana fold outside Japanese"


def test_run_names_are_the_library_maps_names():
    # Why: Generate matches by the run's own names; `keys` later by the map's — one walk (`_library_names`), so the
    # spelling the content uses reaches a word whose lemma is another (スドウ written 須藤).
    names = word_list.run_names({("スドウ", "スドウ"): "須藤", ("地獄", "ジゴク"): "地獄"}, "ja")
    assert names["須藤"] == (("スドウ", "スドウ"),) and names["地獄"] == (("地獄", "ジゴク"),)
    assert word_list.match({"須藤", "すどう"}, names, "ja") == {("スドウ", "スドウ")}


class _Store:
    def __init__(self, spelled=None, fails=False):
        self.spelled, self.fails, self.asked = spelled or {}, fails, []

    def keys_spelled(self, spellings):
        self.asked.append(set(spellings))
        if self.fails:
            raise OSError("locked")
        return {key for spelling, key in self.spelled.items() if spelling in spellings}


def test_the_early_superset_takes_lemmas_and_the_stores_spellings_in_one_question():
    # Why: one statement over the store's vocabulary (never a query per entry); a word reached only through its
    # spelling is kept, one only in the store (not counted) is not; a store that can't answer keeps every word —
    # slower, never a row without examples.
    pool = {("地獄", "ジゴク"), ("スドウ", "スドウ"), ("蓮池", "ハスイケ"), ("蜘蛛", "クモ")}
    store = _Store({"須藤": ("スドウ", "スドウ"), "くも": ("雲", "クモ")})
    reached = word_list.reach({"地獄", "須藤", "くも"}, "ja")
    got = analyzer._list_superset(pool, reached, "ja", store)
    assert got == {("地獄", "ジゴク"), ("スドウ", "スドウ")}
    assert len(store.asked) == 1 and "クモ" in store.asked[0], "a kana entry asked in both scripts, once"
    assert analyzer._list_superset(pool, reached, "ja", _Store(fails=True)) == frozenset(pool)
    assert analyzer._list_superset(pool, reached, "ja", None) == frozenset(pool)
    zh = analyzer._list_superset({("孔乙己", "kong yi ji"), ("掌柜", "zhang gui")}, {"孔乙己"}, "zh", None)
    assert zh == {("孔乙己", "kong yi ji")}, "Chinese: by the word itself, no store needed"


def test_keys_spelled_is_one_question_over_the_vocabulary(tmp_path):
    # Why (structure D1): the store answers every spelling at once; an empty set asks nothing it can't answer.
    import sqlite3
    from app.token_index import Store
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE TABLE types (id INTEGER PRIMARY KEY, lemma TEXT, reading TEXT, surface TEXT, orth TEXT)")
    conn.executemany("INSERT INTO types (lemma, reading, surface, orth) VALUES (?, ?, ?, ?)", [
        ("スドウ", "スドウ", "須藤", "須藤"), ("スドウ", "スドウ", "須藤さん", "須藤"), ("地獄", "ジゴク", "地獄", "地獄")])
    store = Store.__new__(Store)
    store.conn = conn
    assert store.keys_spelled({"須藤", "天国"}) == {("スドウ", "スドウ")}
    assert store.keys_spelled(set()) == set()


# --- the arrival gates: the list's gate in the floor's place ------------------------------------------------------- #
# Chinese plans (no name tables to gate); the Japanese spellings on the list's own test, `_list_moves`.
KONG = ("孔乙己", "kong yi ji")
ZHANG = ("掌柜", "zhang gui")
HUI = ("茴香豆", "hui xiang dou")
SUDOU = ("スドウ", "スドウ")


def _list_gates(reached, language="zh", **kw):
    gates = _gates([[*KONG, 0, 0, 1], [*ZHANG, 0, 0, 1]], language=language, **kw)
    gates.reached = reached
    return gates


def test_a_list_plan_is_exact_while_no_word_of_the_list_arrives_unplanned():
    # Why (row 9): a list's rows are under the cut-off by design — the floor's gate would call every check inexact;
    # an arrival of the list's own words, or of words it doesn't hold however often, changes no row.
    gates = _list_gates({"孔乙己", "掌柜"})
    assert gates.check([_rec(uses={KONG: 1, HUI: 9})]) == (True, [])


def test_a_word_of_the_list_arriving_unplanned_makes_the_plan_inexact():
    # Why: the next Generate would list it.
    assert _list_gates({"孔乙己", "掌柜", "茴香豆"}).check([_rec(uses={HUI: 1})]) == (False, ["list"])


def test_the_lists_gate_reads_the_spelling_a_word_arrives_in():
    # Why: a Japanese word reached only by the spelling the content uses (スドウ written 須藤) — one spelling or several
    # met in the file (the record's `spelled`) — is still the list's; its lemma alone would miss it.
    gates = _list_gates({"須藤"}, language="ja")
    one = _rec(uses={SUDOU: 1})
    one["spelled"] = {SUDOU: ("須藤", "須藤")}
    assert gates._list_moves([one], {}) is True
    several = _rec(uses={SUDOU: 2})
    several["spelled"] = {SUDOU: [{"スドウ": None, "須藤": None}, {"スドウ": None, "須藤": None}]}
    assert gates._list_moves([several], {}) is True
    assert gates._list_moves([_rec(uses={SUDOU: 1})], {}) is False, "no spelling kept: its lemma alone"
    assert _list_gates({"すどう"}, language="ja")._list_moves([_rec(uses={SUDOU: 1})], {}) is True, "kana folded"


def test_a_phrase_of_the_list_arriving_without_a_row_makes_the_plan_inexact():
    # Why: set phrases are rows too; one on the list met for the first time would be listed — one off it would not.
    phrase_set = _PhraseSet([_Phrase("一会儿", "yi hui er", "一会儿")])
    assert _list_gates({"一会儿"}, phrase_set=phrase_set)._list_moves([], Counter({0: 1})) is True
    assert _list_gates({"孔乙己"}, phrase_set=phrase_set)._list_moves([], Counter({0: 1})) is False


def test_without_the_lists_mark_the_floors_gate_is_unchanged():
    # Why: a level plan keeps its gates as they were — a word reaching the cut-off still moves "floor".
    gates = _gates([[*KONG, 0, 0, 5]], counts={KONG: 5, HUI: 1})
    assert gates.reached is None
    assert gates.check([_rec(uses={HUI: 3})]) == (False, ["floor"])
