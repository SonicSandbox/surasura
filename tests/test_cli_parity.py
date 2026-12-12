"""The command line and the window agree (P0.3 03; P1.2 rows 1.2.2 and 1.2.6): one argv builder (`app/run_args.py`),
so a headless Generate and the window's hash to the same run signature and skip each other's finished run; and
`junban --dry-run` previews exactly what the 順 window's preview shows.

What a wrong answer would cost: a command-line Generate that hashes differently re-runs the whole analysis every time
the window and Connect take turns (minutes each), and a dry run that disagrees with the window's preview makes Connect
plan a reorder the user never saw.
"""

import pytest

from app import analyzer, run_args, settings_manager
from tests import cli_helpers as h
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)
from tests.test_settings_signatures import _argv as window_argv

VARIANTS = [
    {},
    {"strategy": "coverage", "sentence_target": 85},
    {"strategy": "coverage", "sentence_target": 70, "study_order": "priority"},     # COVERAGE-SENT: the order's arg
    {"exclude_single": False, "only_i_plus_one": True, "ensure_audio_example": True},
    {"logic": {"context": {"min_chars": 6, "preferred_max_chars": 70, "max_contexts": 5}}},
    {"open_app_mode": True, "theme": "Zen Mode", "zen_limit": 30},          # presentation only: never in the hash
    {"target_language": "zh", "zh_script": "t"},
]


@pytest.mark.parametrize("values", VARIANTS, ids=["defaults", "coverage", "coverage by leverage", "switches", "context", "presentation",
                                                  "chinese, traditional"])
def test_the_window_and_the_command_line_hash_the_same_run(values):
    lang = values.get("target_language", "ja")
    h.seed_library(lang, templates=False)
    h.write_settings(**values)
    loaded = settings_manager.load_settings()
    window, headless = window_argv(lang), run_args.analyzer_args(loaded, lang, headless=True)
    assert "--no-open" in headless and "--app-mode" not in headless, "nothing opens on the desktop"
    found = analyzer.resolve_found_files(lang, verbose=False)
    assert found
    sign = lambda argv: analyzer.compute_run_signature(lang, found, analyzer.parse_analysis_args(argv[1:]))
    assert sign(window) == sign(headless) is not None
    # the builder is the window's own: without `headless` it gives the window's argv exactly
    assert run_args.analyzer_args(loaded, lang) == window


def test_a_setting_that_changes_the_analysis_changes_the_hash_for_both():
    """The parity is not two builders ignoring the same thing: a real change moves both hashes."""
    h.seed_library("ja", templates=False)
    h.write_settings()
    found = analyzer.resolve_found_files("ja", verbose=False)
    sign = lambda argv: analyzer.compute_run_signature("ja", found, analyzer.parse_analysis_args(argv[1:]))
    before = sign(run_args.analyzer_args(settings_manager.load_settings(), "ja", headless=True))
    h.write_settings(ensure_audio_example=True)        # (SETTINGS-PASS: *Only i+1* is retired, no change)
    after_cli = sign(run_args.analyzer_args(settings_manager.load_settings(), "ja", headless=True))
    assert before != after_cli == sign(window_argv("ja"))

