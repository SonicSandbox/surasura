"""*Choose words by* Level · Coverage % · Word list, each language its own (WHITELIST WL-4, Q7): the catalog's reading
and writing of the choice, the rows it silences (`quiet`), Settings' line for the list (`word_list.line`: its four
cells) and what the bar's chip reads (`automation.choice`) — on the real Japanese idol-story list and the Chinese
night-market list beside the library maps a run over such content writes (`tests/Test Resources/<lang>/word_list/`).

What a wrong answer would cost: a choice in one language moving the other's; *Word list* written to the top-level key
an older build reads (it would show a raw "list" and run the level under it); a row the list overrides still lit (a
learner tuning a slider that does nothing); a count of "to learn" that counts known or ignored words; numbers from
another language's map shown under this one's list; the numbers worked out again on every read.
"""
import os
import shutil

import pytest

from app import path_utils, run_args, settings_manager, word_list
from app.qt import settings_catalog as catalog
from app.qt import settings_strings as S
from app.services import automation


@pytest.fixture
def ja_list(ja_resources_dir):
    return os.path.join(ja_resources_dir, "word_list", "idol.txt")


@pytest.fixture
def ja_map(ja_resources_dir):
    return os.path.join(ja_resources_dir, "word_list", "library_frequency.json")


@pytest.fixture
def zh_list(zh_resources_dir):
    return os.path.join(zh_resources_dir, "word_list", "night_market.txt")


@pytest.fixture
def zh_map(zh_resources_dir):
    return os.path.join(zh_resources_dir, "word_list", "library_frequency.json")


def _results(map_path):
    dest = word_list.library_path()
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    shutil.copyfile(map_path, dest)


def _user_file(language, name, text):
    folder = path_utils.get_user_files_path(language)
    os.makedirs(folder, exist_ok=True)
    with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
        f.write(text)


# --- the catalog: the choice, a language's own ------------------------------------------------------------------- #
def test_each_language_reads_its_own_choice_else_the_top_level_one():
    """Q7: Japanese on its list, Chinese still on the learner's old top-level Coverage % (no migration)."""
    settings = {"strategy": "coverage", "strategy_by_language": {"ja": "list"}}
    assert catalog.chosen(settings, "ja") == "list"
    assert catalog.chosen(settings, "zh") == "coverage"
    assert catalog.chosen({"strategy_by_language": {"ja": "bogus"}}, "ja") == "freq"    # a hand edit: the level
    # ... or, with a top-level choice, that one — as a run reads it (`picks`)
    hand_edit = {"strategy": "coverage", "strategy_by_language": {"ja": "bogus"}}
    assert catalog.chosen(hand_edit, "ja") == settings_manager.picks(hand_edit, "ja") == "coverage"


def test_a_list_chosen_whose_file_the_look_didnt_find_reads_the_level_and_before_the_look_as_saved():
    settings = {"strategy_by_language": {"zh": "list"}}
    assert catalog.chosen(settings, "zh", frozenset()) == "list"                        # not looked yet: as saved
    assert catalog.chosen(settings, "zh", frozenset({"looked"})) == "freq"              # looked, none there
    assert catalog.chosen(settings, "zh", frozenset({"looked", "list:zh"})) == "list"


def test_choosing_writes_only_this_languages_entry_never_the_top_level_key_an_older_build_reads():
    """The downgrade (§ 3.7): `strategy` stays what an older build understands, so it runs the level, never 'list'."""
    settings = {"strategy": "freq", "strategy_by_language": {"zh": "coverage"}}
    changes, update = catalog.change(catalog.ROW["strategy"], settings, "ja", "list")
    assert changes == {"strategy_by_language": {"zh": "coverage", "ja": "list"}}
    assert "strategy" not in changes
    on_file = {"strategy_by_language": {"zh": "freq"}}                  # another write landed first: kept
    update(on_file)
    assert on_file["strategy_by_language"] == {"zh": "freq", "ja": "list"}
    assert catalog.change(catalog.ROW["strategy"], settings, "zh", "coverage") == ({}, None)   # already so
    with pytest.raises(ValueError):
        catalog.change(catalog.ROW["strategy"], settings, "ja", "jlpt")


def test_coverage_target_is_written_per_language_held_to_1_to_100():
    # COVERAGE-SENT: the row writes the sentence target (the word target's keys retired: never written, never shown)
    changes, _update = catalog.change(catalog.ROW["target_coverage"], {"sentence_target": 80}, "zh", "140")
    assert changes == {"sentence_target_by_language": {"zh": 100}}
    assert catalog.value(catalog.ROW["target_coverage"], {"sentence_target": 75}, "ja") == 75     # the top-level one
    assert catalog.value(catalog.ROW["target_coverage"], {"target_coverage": 85}, "ja") == 80, "the old word target"


def test_an_older_builds_run_reads_the_top_level_key_and_runs_the_level(ja_list):
    """What 3.0.0 – 3.0.24 read: `strategy` only. A list chosen here leaves it at the level."""
    word_list.add(ja_list, "ja")
    settings = settings_manager.load_settings()
    settings.update({"strategy": "freq", "strategy_by_language": {"ja": "list"}})
    assert settings.get("strategy") != "coverage"                       # an older run: no --target-coverage
    assert "--word-list" in run_args.analyzer_args(settings, "ja")      # today's run: the list
    settings["strategy"] = "list"                                       # a hand edit with no list for Chinese
    assert "--word-list" not in run_args.analyzer_args(settings, "zh")


def test_the_rows_a_choice_silences_are_these_and_no_others():
    """§ 3.3's table: Level and Automatic's floor go quiet for both; the floor and every-word only for the list."""
    assert catalog.QUIET == {"level": ("coverage", "list"), "auto_max_words": ("coverage", "list"),
                             "min_count": ("list",), "connect_every_word": ("list",),
                             "connect_sentence_dial": ("spoilers",),         # SPOILER-SAFE: *Spoilers: None* (Q7)
                             "youtube_hear_auto": ("speech", "speech_large")}   # YT3-ROW: no speech model (the look's)
    quiet = lambda mode: {r.id for r in catalog.ROWS if catalog.quiet(r, {"strategy": mode}, "ja")}  # noqa: E731
    assert quiet("freq") == set()
    assert quiet("coverage") == {"level", "auto_max_words"}
    assert quiet("list") == {"level", "auto_max_words", "min_count", "connect_every_word"}
    line = catalog.help_line(catalog.ROW["min_count"], {"strategy": "list"}, "ja")
    assert line == S.QUIET["list"]
    assert catalog.help_line(catalog.ROW["min_count"], {"strategy": "coverage"}, "ja") == catalog.ROW["min_count"].help


def test_the_sub_rows_follow_the_languages_choice():
    settings = {"strategy_by_language": {"ja": "list", "zh": "coverage"}}
    assert catalog.visible(catalog.ROW["word_list"], settings, "ja")
    assert not catalog.visible(catalog.ROW["target_coverage"], settings, "ja")
    assert catalog.visible(catalog.ROW["target_coverage"], settings, "zh")
    assert not catalog.visible(catalog.ROW["word_list"], settings, "zh")


# --- the list's line: its four cells ---------------------------------------------------------------------------- #
def test_the_four_cells_count_every_entry_once_known_and_ignored_apart_from_to_learn(ja_list, ja_map):
    word_list.add(ja_list, "ja")
    _results(ja_map)
    _user_file("ja", "IgnoreList.txt", "夢\n")                        # ignored: counted with the known
    found = word_list.line("ja")
    cells = found.cells
    assert found.name == "idol" and found.entries == sum(len(c) for c in cells)
    assert "夢" in cells.known and "夢" not in cells.learn
    assert "流行" in cells.learn and "がんばる" in cells.learn          # both readings; kana typed for kanji
    assert ("一回", "一回戦") in cells.inside                           # only inside a longer word: never matched
    assert set(cells.missing) == {"宇宙飛行士", "可愛い"}
    assert automation.choice({"strategy_by_language": {"ja": "list"}}, "ja") == ("list", len(cells.learn))


def test_the_line_is_kept_until_the_known_words_move_then_worked_out_again(ja_list, ja_map, monkeypatch):
    word_list.add(ja_list, "ja")
    _results(ja_map)
    first = word_list.line("ja")
    calls = []
    real = word_list.coverage
    monkeypatch.setattr(word_list, "coverage", lambda *a, **k: calls.append(1) or real(*a, **k))
    assert word_list.line("ja") is first and not calls                 # nothing moved: nothing read again
    tokenized = []
    real_kana = word_list.kana_words
    monkeypatch.setattr(word_list, "kana_words", lambda *a: tokenized.append(1) or real_kana(*a))
    _user_file("ja", "IgnoreList.txt", "練習\n")
    assert "練習" in word_list.line("ja").cells.known and calls == [1]
    assert tokenized == []                     # the list didn't move: its kana lines never tokenized again


def test_no_numbers_under_another_languages_map_and_none_without_a_list(zh_list, ja_map, zh_map):
    assert word_list.line("zh") is None
    word_list.add(zh_list, "zh")
    _results(ja_map)                                                   # results/ holds the Japanese run
    assert word_list.line("zh").cells is None
    assert automation.choice({"strategy_by_language": {"zh": "list"}}, "zh") == ("list", None)
    _results(zh_map)
    cells = word_list.line("zh").cells
    assert "夜市" in cells.learn and "宇航员" in cells.missing


def test_the_chip_reads_the_level_coverage_or_the_list_by_the_languages_choice():
    settings = {"strategy": "coverage", "sentence_target": 88, "sentence_target_by_language": {"zh": 95},
                "strategy_by_language": {"ja": "list"}}
    assert automation.choice(settings, "zh") == ("coverage", 95)
    assert automation.choice({"strategy": "coverage", "target_coverage": 88}, "zh") == ("coverage", 80), \
        "COVERAGE-SENT: the chip reads the sentence target, never the retired word one"
    assert automation.choice(settings, "ja") == ("freq", None)          # a list chosen, no file: the level
    assert automation.choice({}, "ja") == ("freq", None)


# --- the 2.x window (§ 3.7: a settings.json a 3.0 build wrote, opened by the window that has no *Word list* radio) -- #
@pytest.mark.parametrize("strategy, level_shown", [("list", True), ("freq", True), ("coverage", False)])
def test_the_2x_strategy_box_shows_the_level_for_a_list_it_has_no_radio_for(strategy, level_shown):
    """`main.update_strategy_ui`: before WL-4 only "freq" showed the level, so a "list" in the box (a hand edit, or a
    language's own value read in) showed neither the level nor the coverage target — an empty box."""
    from unittest.mock import MagicMock

    from app import main
    window = MagicMock()
    window.var_strategy.get.return_value = strategy
    main.MasterDashboardApp.update_strategy_ui(window)
    assert window.freq_frame.pack.called is level_shown
    assert window.coverage_frame.pack.called is not level_shown
    assert window._refresh_band_preview.called is level_shown
    assert window._show_sentence_target.called is not level_shown    # COVERAGE-SENT: the box's number, fresh


@pytest.mark.parametrize("saved, language, shown", [
    ({"target_coverage": 90, "sentence_target_by_language": {"zh": 70}}, "zh", "70 % of sentences"),
    ({"target_coverage": 90, "sentence_target_by_language": {"zh": 70}}, "ja", "80 % of sentences"),
    ({"target_coverage": 95, "sentence_target": 101}, "ja", "80 % of sentences"),       # a hand edit out of range
    (None, "zh", "80 % of sentences"),                                                 # no settings read yet
])
def test_the_2x_coverage_box_shows_the_sentence_target_never_the_word_one(saved, language, shown):
    """COVERAGE-SENT (the lead's call, 3.0.27): the 2.x window's coverage box used to edit the word target, which no
    Generate reads any more. It now shows this language's sentence target, as the Generate reads it."""
    from unittest.mock import MagicMock

    from app import main
    window = MagicMock()
    window._current_settings = saved
    window.var_language.get.return_value = language
    main.MasterDashboardApp._show_sentence_target(window)
    window.var_sentence_target.set.assert_called_once_with(shown)
