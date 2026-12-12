"""Which settings make Generate run again: a full analysis when a setting the run reads changes (the run signature,
analyzer.compute_run_signature), a re-render when only the report shows it (compute_render_signature), nothing else.

The user's report: after a change in the Junban window, Preview turned into "Generate & preview" and Generate did a full
run although nothing the analysis reads had changed. The window saved every loaded default, which put back the retired
`reinforce_segmentation` the dashboard's own save drops — and the run signature hashed settings.json as written. So:

- The run signature hashes the settings AS THE RUN READS THEM (settings_manager.load_settings: the defaults filled in, a
  saved value always winning). A key written at its default and one left out are then the same settings, as they are to
  the run; a saved value that isn't the default counts, and changing it is a new run.
- Settings no run reads are out of it; the report's own are in the render signature instead; each language's run
  signature holds that language's settings only.
- The windows that save settings.json write only their own keys onto the file as it is (settings_manager.save_keys).
- The Rarity slider counts with the three library-name switches as Settings has them now.
- Every setting is placed — analysis, report or neither — and checked by flipping it (the last test). A setting nobody
  placed still counts as analysis (compute_run_signature hashes it): forgetting costs a needless run, never a stale list.

Real Japanese and Chinese text from tests/Test Resources; every file in the per-test sandbox (SURASURA_TEST_ROOT).
"""
import copy
import json
import os
import re
import shutil
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app import analyzer, settings_manager

RESOURCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Test Resources")
LIBRARY = {"ja": ("context_test.txt", "runaway_transcript.txt", "phrases_sample.srt"), "zh": ("chinese_text_1.txt",)}
KNOWN = {"ja": "KnownWord.json", "zh": "KnownWords.json"}
LANGUAGES = ("ja", "zh")
JAPANESE_ONLY = {"exclude_single": False, "logic.paren_readings": "any", "logic.names_katakana": False,
                 "logic.names_recurring": False, "logic.names_kanji": False, "logic.names_work_terms": False,
                 "logic.phrases_and_titles": False, "logic.pronoun_bases": False, "logic.phrase_rows": False}
# (logic.ignore_names left it with NAMES-ZH-1: a Chinese run hides Chinese names too — tests/test_names_zh.py.)
OLD_ZH_ENDS = "。！？!?\n；;……｡"     # 2.3's Chinese sentence ends: …… and ； ended one


# --- the sandbox ------------------------------------------------------------------------------------------------ #
def _root():
    return os.environ["SURASURA_TEST_ROOT"]


def _write(settings):
    with open(os.path.join(_root(), "settings.json"), "w", encoding="utf-8") as f:
        json.dump(settings, f, indent=4)


def _read():
    with open(os.path.join(_root(), "settings.json"), encoding="utf-8") as f:
        return json.load(f)


def _get(settings, path):
    for part in path.split("."):
        settings = settings[part]
    return settings


def _put(settings, path, value):
    parts = path.split(".")
    for part in parts[:-1]:
        settings = settings.setdefault(part, {})
    settings[parts[-1]] = value


def _with(path, value, base=None):
    """`base` (default: a file holding only the language) with the setting at `path` set to `value`."""
    settings = copy.deepcopy(base) if base is not None else {"target_language": "ja"}
    _put(settings, path, value)
    return settings


@pytest.fixture
def library():
    """A Japanese and a Chinese library in the sandbox — files from tests/Test Resources — with their known words."""
    for lang, names in LIBRARY.items():
        folder = os.path.join(_root(), "data", lang, "HighPriority")
        os.makedirs(folder, exist_ok=True)
        for name in names:
            shutil.copy2(os.path.join(RESOURCES, lang, name), os.path.join(folder, name))
        user_files = os.path.join(_root(), "User Files", lang)
        os.makedirs(user_files, exist_ok=True)
        shutil.copy2(os.path.join(RESOURCES, lang, KNOWN[lang]), os.path.join(user_files, "KnownWord.json"))
    return _root()


def _argv(lang, settings=None):
    """The analyzer's argv as Generate builds it (`run_args.analyzer_args`, the window's and the command line's one
    builder) over `settings` (default: settings.json as loaded)."""
    from app import run_args
    s = settings_manager.load_settings() if settings is None else settings
    return run_args.analyzer_args(s, lang)


def _signatures(lang="ja"):
    """(run, render) for `lang`, as Generate — and the dashboard's fast path — computes them now."""
    args = analyzer.parse_analysis_args(_argv(lang)[1:])
    found = analyzer.resolve_found_files(lang, verbose=False)
    return analyzer.compute_run_signature(lang, found, args), analyzer.compute_render_signature(args)


def _run_sig(lang="ja"):
    signature = _signatures(lang)[0]
    assert signature, "the run signature could be computed"
    return signature


def _pre_24_settings():
    """settings.json as 2.3's dashboard saved it: every key it knew at its default — but none of the seven 2.4 added
    (Ignore names, the work-terms switch, phrase rows, phrases and titles, pronouns with a suffix, Automatic rarity and
    its line), the old Chinese sentence ends, and the retired reinforce_segmentation."""
    settings = copy.deepcopy(settings_manager.DEFAULT_SETTINGS)
    settings["reinforce_segmentation"] = False
    logic = settings["logic"]
    for key in ("ignore_names", "names_work_terms", "phrase_rows", "phrases_and_titles", "pronoun_bases"):
        del logic[key]
    del logic["selection"]["auto"], logic["selection"]["auto_max_words"]
    logic["sentence_boundaries"]["zh"] = OLD_ZH_ENDS
    logic["hide_audio_button"] = False
    return settings


def _youtube_ack(value):
    """The YouTube downloader opened from the Content Manager (no dashboard): the one-time risk acknowledgment."""
    from modules.youtube_downloader.gui import YoutubeDownloaderGui
    YoutubeDownloaderGui._ack_set(SimpleNamespace(app=None), value)


@pytest.fixture
def speech_sandbox(tmp_path, monkeypatch):
    """Speech keeps its key and client token in the persistent data dir, which SURASURA_TEST_ROOT doesn't cover."""
    persistent = tmp_path / "persistent"
    persistent.mkdir()
    monkeypatch.setattr("app.path_utils.get_persistent_user_data_path", lambda: str(persistent), raising=False)


# === 1. The settings as the run reads them ========================================================================= #
def test_a_key_written_at_its_default_leaves_the_run_signature(library):
    """A key left out of settings.json and the same key written at its default are the same settings to the run
    (load_settings fills the default in). They are the same to the run signature now — 2.4's first start writes seven new
    defaults into every file and the dashboard's start drops the retired key, and neither is a new analysis."""
    sparse = {"target_language": "ja", "logic": {"selection": {"band": "occasional"}}}
    written = {"target_language": "ja", "reinforce_segmentation": False,
               "logic": {"phrase_rows": True, "phrases_and_titles": True, "ignore_names": False,
                         "names_work_terms": True, "pronoun_bases": True,
                         "selection": {"band": "occasional", "auto": False, "auto_max_words": 850}}}
    for lang in LANGUAGES:
        _write(sparse)
        before = _run_sig(lang)
        _write(written)
        assert _run_sig(lang) == before, f"{lang}: the defaults written out are no new analysis"
        _write(settings_manager.load_settings())
        assert _run_sig(lang) == before, f"{lang}: every default written out, as a window that saves them all does"

    _write(_with("logic.sentence_boundaries.zh", OLD_ZH_ENDS))
    old_ends = _run_sig("zh")
    _write({"target_language": "ja"})
    assert _run_sig("zh") == old_ends, "2.3's Chinese sentence ends read as today's default, by the run and its signature"


def test_only_i_plus_one_retired_reads_as_off_in_the_run_and_its_signature(library):
    """SETTINGS-PASS (3.0.22): *Only i+1 sentences* is retired — a learner's saved `true` reads as off: the window's
    argv has no `--only-i-plus-one` (no word leaves the list for want of an i+1 line) and the run signs as the
    defaults' (a key no run reads is placed *neither*)."""
    _write({"target_language": "ja"})
    defaults = _run_sig("ja")
    _write({"target_language": "ja", "only_i_plus_one": True})
    assert "--only-i-plus-one" not in _argv("ja")
    assert _run_sig("ja") == defaults


@pytest.mark.parametrize("path, saved, again", [
    ("exclude_single", False, None),
    ("logic.weights.high", 12, 15),
    ("logic.tiers.thresholds", [2000, 4000, 6000, 9000], [2500, 5000, 7500, 12000]),
    ("logic.context.max_chars", 120, 90),
    ("logic.context.recency_files", 3, -1),
    ("logic.selection.band", "rare", "core"),
    ("logic.selection.bands_ppm", {"rare": 5}, {"rare": 6}),
    ("logic.selection.min_count", 3, 4),
    ("logic.modality.target_hours", 40, 80),
    ("logic.names_kanji", False, None),
    ("logic.paren_readings", "any", "off"),
    ("logic.sentence_boundaries.ja", "。｡．！？!?\n…", "。｡．！？!?\n～"),
])
def test_a_saved_value_always_wins_in_the_run_signature(library, path, saved, again):
    """The user, approving this fix: it must not ignore their saved setting. The signature hashes what load_settings
    returns, where a value saved in settings.json always wins over the default — the value the run itself reads. So a
    saved value that isn't the default counts (its signature is not the defaults'), and counts the same however the
    rest of the file is written; every change to it is a new run; and taking it out of the file again is the defaults'
    run again."""
    _write({"target_language": "ja"})
    defaults = _run_sig("ja")

    _write(_with(path, saved))
    loaded = _get(settings_manager.load_settings(), path)
    if isinstance(saved, dict):
        assert {k: loaded[k] for k in saved} == saved, "the saved floors win; the bands left out keep their default"
    elif path.startswith("logic.sentence_boundaries."):
        assert set(saved) <= set(loaded), "the saved sentence ends are kept (the essential ones added to them)"
    else:
        assert loaded == saved, "the run reads the saved value"
    first = _run_sig("ja")
    assert first != defaults, f"a saved {path} that isn't the default counts"
    _write(settings_manager.load_settings())
    assert _get(settings_manager.load_settings(), path) == loaded
    assert _run_sig("ja") == first, "the same saved value with every default written out beside it: the same run"

    if again is not None:
        _write(_with(path, again))
        assert _run_sig("ja") not in (first, defaults), f"changing the saved {path} again is a new run"

    _write({"target_language": "ja"})
    assert _run_sig("ja") == defaults, "out of the file again, the default is back — and so is its run"


def test_a_file_with_its_defaults_written_out_generates_byte_identical_output(library):
    """Hashing the settings as the run reads them is right only if the run reads them that way: a settings.json without
    2.4's defaults and the same settings with every default written out must be the same analysis, byte for byte.
    Two Generates over the Japanese test library, each from a cold store into empty results: every output — the lists,
    the stats, the report, and the results stamp (the run signature itself) — is identical."""
    from app import static_html_generator, token_index
    results = os.path.join(_root(), "results")
    outputs = []
    for settings in (_pre_24_settings(), "written out"):
        _write(settings_manager.load_settings() if settings == "written out" else settings)
        shutil.rmtree(results, ignore_errors=True)
        os.makedirs(results)
        for suffix in ("", "-wal", "-shm"):
            if os.path.exists(token_index.store_path_for("ja") + suffix):
                os.remove(token_index.store_path_for("ja") + suffix)
        analyzer.LOGIC.update(settings_manager.load_settings()["logic"])   # as a fresh analyzer process loads it
        with patch.object(analyzer, "RESULTS_DIR", results), \
                patch.object(analyzer, "OUTPUT_CSV", os.path.join(results, "priority_learning_list.csv")), \
                patch.object(analyzer, "OUTPUT_STATS", os.path.join(results, "file_statistics.txt")), \
                patch.object(analyzer, "OUTPUT_PROGRESSIVE", os.path.join(results, "progressive_learning_list.csv")), \
                patch.object(static_html_generator, "RESULTS_DIR", results), \
                patch.object(static_html_generator, "PROGRESSIVE_CSV",
                             os.path.join(results, "progressive_learning_list.csv")), \
                patch.object(static_html_generator, "PRIORITY_CSV",
                             os.path.join(results, "priority_learning_list.csv")), \
                patch.object(static_html_generator, "OUTPUT_FILE", os.path.join(results, "reading_list_static.html")), \
                patch("sys.argv", _argv("ja") + ["--no-open"]):
            analyzer.main()
        written = {}
        for name in sorted(os.listdir(results)):
            with open(os.path.join(results, name), "rb") as f:
                written[name] = f.read()
        # The v3 journey's head names its render time (`stamp`, ms since the epoch): the rest of the page byte for byte
        if "reading_list_static.html" in written:
            written["reading_list_static.html"] = re.sub(rb'"stamp":"\d+"', b'"stamp":""',
                                                         written["reading_list_static.html"], count=1)
        outputs.append(written)

    first, second = outputs
    assert {"priority_learning_list.csv", "progressive_learning_list.csv", "reading_list_static.html",
            "run_signature.txt"} <= set(first)
    assert len(first["priority_learning_list.csv"].splitlines()) > 1, "the test library lists words"
    assert set(first) == set(second)
    for name in first:
        assert first[name] == second[name], f"{name} differs between the two files of the same settings"


# === 2. The retired key ============================================================================================ #
def test_the_retired_reinforce_setting_never_changes_the_run_signature(library):
    """`reinforce_segmentation` is retired: ChineseTokenizer ignores it. It is out of the defaults, so no window writes
    it back, and out of the run signature, so a file that still holds it — any value — is the same analysis."""
    assert "reinforce_segmentation" not in settings_manager.DEFAULT_SETTINGS
    _write({"target_language": "ja"})
    plain = {lang: _run_sig(lang) for lang in LANGUAGES}
    for value in (False, True):
        _write({"target_language": "ja", "reinforce_segmentation": value})
        assert {lang: _run_sig(lang) for lang in LANGUAGES} == plain, value


VALUE_DICTS = {"bands_ppm", "anki_sync_decks", "anki_sync_fields", "junban_word_fields", "junban_backfill_fields",
               "junban_backfill_note_languages", "placing_rules", "strategy_by_language",
               "target_coverage_by_language", "sentence_target_by_language", "coverage_moved"}


def _paths(settings, prefix=""):
    """Every setting in `settings` as a dotted path. A block of settings is descended into; a dict that is ONE setting's
    value (the Rarity floors, the decks or fields per language or note type) is not."""
    out = []
    for key, value in settings.items():
        path = prefix + key
        if isinstance(value, dict) and value and key not in VALUE_DICTS:
            out += _paths(value, path + ".")
        else:
            out.append(path)
    return out


# === 3. Settings no run reads ====================================================================================== #
@pytest.mark.parametrize("path, value", [
    ("telemetry_enabled", False),
    ("auto_update_enabled", False),
    ("update_check_enabled", False),         # Check for updates (3.0, Settings → App): GitHub asked at start, no run
    ("onboarding_completed", True),
    ("split_length", 5000),
    ("add_graduated_words", False),
    ("logic.gui.tooltip_delay", 900),
    ("logic.importer.split_overflow", 400),
    ("logic.context.search_range", 40),
    ("logic.context.max_extra", 5),
    ("logic.context.min_words", 6),
    ("app_theme", "hb"),                     # the 3.0 window's look (W2.1; one theme since RS-1, "night"): no run
    ("text_size", "L"),
    ("app_motion", "reduced"),               # the 3.0 window's motion (M2.1): no run, no report
    ("journey_settle_s", 10),                # when the background Generate starts (E3.2): no run, no report
    ("journey_settle_battery_s", 60),
])
def test_app_and_importer_settings_never_change_the_run_signature(library, path, value):
    """The app's own (telemetry, automatic updates, the welcome guide), the importers' (the EPUB part size and its split,
    Add Words on 'Graduate'), the tooltip delay, and three context keys no code reads: no run reads any of them, so
    changing one is no new analysis — and no new report."""
    _write({"target_language": "ja"})
    before = {lang: _signatures(lang) for lang in LANGUAGES}
    _write(_with(path, value))
    assert {lang: _signatures(lang) for lang in LANGUAGES} == before


def test_the_automation_switch_never_moves_a_signature(library):
    """D29's one switch (`logic.automation`, W3.5 row 7) gates the automatic Anki writes, the sync and the background
    Generate — no run and no report reads it. Absent, on and off are the same run and the same report in both
    languages, or every flip would cost every user a full Generate."""
    for lang in LANGUAGES:
        _write({"target_language": "ja"})
        absent = _signatures(lang)
        _write(_with("logic.automation", True))
        assert _signatures(lang) == absent, f"{lang}: automation written on is the default"
        _write(_with("logic.automation", False))
        assert _signatures(lang) == absent, f"{lang}: automation off is no new analysis and no new report"


def test_the_settings_part_is_settings_signature_over_the_settings_as_the_run_reads_them(library):
    """P3.3: Connect tells a level raise by signing settings.json with each other band put back
    (`analyzer.settings_signature`) — so that function over `load_settings()` must be the run signature's `settings`
    part exactly, in both languages, defaults, saved values and the other language's keys alike; and it never changes
    the dict it signs."""
    for written in ({"target_language": "ja"},
                    _with("logic.selection.band", "rare", _with("zh_script", "simplified",
                                                              _with("logic.phrase_rows", False)))):
        _write(written)
        for lang in LANGUAGES:
            args = analyzer.parse_analysis_args(_argv(lang)[1:])
            parts = analyzer.run_signature_parts(lang, analyzer.resolve_found_files(lang, verbose=False), args)
            loaded = settings_manager.load_settings()
            kept = copy.deepcopy(loaded)
            assert analyzer.settings_signature(loaded, lang) == parts["settings"] != "", (lang, written)
            assert loaded == kept, "the settings handed in are left as they were"
    banded = _with("logic.selection.band", "common", settings_manager.load_settings())
    assert analyzer.settings_signature(banded, "ja") != analyzer.settings_signature(settings_manager.load_settings(),
                                                                                    "ja"), "the band is signed"


def test_comments_never_change_the_run_signature(library):
    """settings.json's "_comment" strings are notes to whoever edits it by hand, at any depth: no code reads them."""
    comments = [path for path in _paths(settings_manager.DEFAULT_SETTINGS) if path.endswith("._comment")]
    assert len(comments) >= 8
    full = copy.deepcopy(settings_manager.load_settings())
    _write(full)
    before = {lang: _signatures(lang) for lang in LANGUAGES}
    for path in comments:
        _write(_with(path, _get(full, path) + " (edited by hand)", full))
        assert {lang: _signatures(lang) for lang in LANGUAGES} == before, path
        _write(_with(path, "", full))
        assert {lang: _signatures(lang) for lang in LANGUAGES} == before, path


def test_rarity_or_coverage_reaches_the_run_through_its_args(library):
    """`strategy` and `target_coverage` are out of the settings the run signature hashes because no run reads either key:
    their whole effect is the --target-coverage the dashboard passes in coverage mode, and the args are in the
    signature. So in Rarity mode the coverage target (its field hidden there) is no new run; switching to coverage, or
    changing the target in coverage mode, is."""
    # COVERAGE-SENT (3.0.27): the target counts sentences (`sentence_target`, default 80), with the study order beside
    # it; the old word target (`target_coverage`) is read by no run's args
    _write({"target_language": "ja"})
    rarity = _run_sig("ja")
    _write({"target_language": "ja", "sentence_target": 70, "study_order": "priority"})
    assert not any(a.startswith(("--target-coverage", "--coverage-order")) for a in _argv("ja"))
    assert _run_sig("ja") == rarity, "Rarity mode reads no coverage target and no order"
    _write({"target_language": "ja", "strategy": "coverage"})
    assert "--target-coverage=80" in _argv("ja")
    at_80 = _run_sig("ja")
    assert at_80 != rarity, "switching to coverage is a new analysis"
    _write({"target_language": "ja", "strategy": "coverage", "target_coverage": 70})
    assert _run_sig("ja") == at_80, "the retired word target moves nothing"
    _write({"target_language": "ja", "strategy": "coverage", "sentence_target": 70})
    at_70 = _run_sig("ja")
    assert at_70 not in (at_80, rarity), "a new coverage target in coverage mode is a new analysis"
    flipped = "priority" if settings_manager.study_order({}) != "priority" else "content"
    _write({"target_language": "ja", "strategy": "coverage", "sentence_target": 70, "study_order": flipped})
    assert _run_sig("ja") not in (at_70, at_80, rarity), "the order picks the words under coverage: a new analysis"


# === 4. The report's own settings ================================================================================== #
@pytest.mark.parametrize("path, value, v3_reads", [
    ("logic.inline_completed_files", True, False),
    ("logic.hide_audio_button", True, False),
    ("logic.chunk_size", 100, False),
    ("logic.priority_markers.priority_threshold", 0.6, True),
    ("logic.priority_markers.priority_min", 5, True),
    ("logic.priority_markers.lopsided_threshold", 0.9, True),
])
def test_report_only_logic_settings_re_render_and_never_re_analyze(library, monkeypatch, path, value, v3_reads):
    """"Show 'Target Met' inline", "Hide Audio Button", the page size and the ✦ / ⚖ thresholds: the templates read them
    from the logic block the report embeds, and no run reads them. Changing one re-renders the report (about 3 s) —
    never a full analysis (about 13 s on a large library). Since the v3 cut-over (J-CUT) the journey's render reads only
    the thresholds (its ✦ / ⚖ marks): the old page's three draw nothing (the Redraw rule) — with the door off for a run
    too, since the old page and Zen retired (J-RETIRE): no switch brings its list back."""
    for door in ("0", None):
        if door:
            monkeypatch.setenv("SURASURA_DOOR", door)
        else:
            monkeypatch.delenv("SURASURA_DOOR", raising=False)
        _write({"target_language": "ja"})
        before = {lang: _signatures(lang) for lang in LANGUAGES}
        _write(_with(path, value))
        for lang in LANGUAGES:
            run, render = _signatures(lang)
            assert run == before[lang][0], f"{lang}: no new analysis"
            if v3_reads:
                assert render != before[lang][1], f"{lang}: a new report"
            else:
                assert render == before[lang][1], f"{lang}: nothing on the v3 page reads it"


# === 5. Each language's own settings =============================================================================== #
def test_the_japanese_run_signature_ignores_chinese_only_settings(library):
    """The Chinese script and the Chinese sentence ends never reach a Japanese run (its args carry no script)."""
    _write({"target_language": "ja"})
    japanese = _run_sig("ja")
    for path, value in (("zh_script", "s"), ("zh_script", "t"),
                        ("logic.sentence_boundaries.zh", "。｡！？!?\n；")):
        _write(_with(path, value))
        assert _run_sig("ja") == japanese, f"{path} = {value!r}"


def test_the_chinese_run_signature_follows_its_script_and_sentence_ends(library):
    """A Chinese run reads its script and its sentence ends — each a new analysis — and never the Japanese ones."""
    _write({"target_language": "zh"})
    chinese = _run_sig("zh")
    _write(_with("zh_script", "s", {"target_language": "zh"}))
    assert "--zh-script=s" in _argv("zh")
    assert _run_sig("zh") != chinese, "the Chinese script"
    _write(_with("logic.sentence_boundaries.zh", "。｡！？!?\n；", {"target_language": "zh"}))
    assert _run_sig("zh") != chinese, "the Chinese sentence ends"
    _write(_with("logic.sentence_boundaries.ja", "。｡．！？!?\n…", {"target_language": "zh"}))
    assert _run_sig("zh") == chinese, "the Japanese sentence ends are not Chinese's"


def test_the_chinese_run_signature_ignores_japanese_only_switches(library):
    """Measured on a Chinese Generate of the Chinese test library (every output compared byte for byte): flipping any
    of these leaves a Chinese run's output the same — each is read where a Japanese run reads it (the paren readings in
    Japanese books, the names and phrases in the Japanese tokenizer's joins, the one-character rule for Japanese). So
    each is a new analysis for Japanese only. If a Chinese run ever reads one, take it out of _JAPANESE_ONLY_LOGIC."""
    _write({"target_language": "ja"})
    before = {lang: _run_sig(lang) for lang in LANGUAGES}
    for path, value in JAPANESE_ONLY.items():
        _write(_with(path, value))
        assert _run_sig("ja") != before["ja"], f"{path}: a Japanese run reads it"
        assert _run_sig("zh") == before["zh"], f"{path}: a Chinese run doesn't"


# === 6. Speech's port ============================================================================================== #
def test_speech_and_its_port_move_no_signature(library, monkeypatch):
    """Speech left the journey (D15) and the old page that embedded its port retired (J-RETIRE): turning it on or moving
    its port is neither a new report nor a new analysis, with the door off for a run too."""
    for door in ("0", None):
        if door:
            monkeypatch.setenv("SURASURA_DOOR", door)
        else:
            monkeypatch.delenv("SURASURA_DOOR", raising=False)
        _write({"target_language": "ja", "koe_port": 8787})
        off = _signatures("ja")
        _write({"target_language": "ja", "enable_koe": True, "koe_port": 8790})
        assert _signatures("ja") == off


# === 8. Each window writes only its own keys ====================================================================== #
def _dashboard_style_file():
    """settings.json as the dashboard writes it for someone who never turned Speech on: no koe_* key at all."""
    settings = copy.deepcopy(settings_manager.load_settings())
    for key in [key for key in settings if key.startswith("koe_")]:
        del settings[key]
    settings["logic"]["hide_audio_button"] = False
    return settings


@pytest.mark.parametrize("window", ["youtube"])
def test_module_windows_write_only_their_own_keys(library, speech_sandbox, window):
    """Each window that saves settings.json writes its own keys onto the file as it is — never the loaded settings,
    which carry every default and every installed module's: those put back a retired key (a full Generate after every
    click), and wrote Speech's hidden keys for users who never turned Speech on. After each save, every other key is
    exactly as it was. (The Tk windows that saved here, 順, Backfill and onboarding, are retired: lean 1.)"""
    saves = {
        "youtube": ("modules.youtube_downloader.gui", lambda: _youtube_ack(True), {"youtube_risk_acknowledged": True},
                    ("youtube_risk_acknowledged",)),
    }
    module, save, expected, own = saves[window]
    pytest.importorskip(module)
    before = _dashboard_style_file()
    settings_manager.save_settings(before)               # as every save writes it (no hide_satoru without the module)
    before = _read()

    save()
    after = _read()
    assert {k: after[k] for k in expected} == expected, "the window's own choices are saved"
    assert set(after) - set(before) <= set(own), "nothing new but the window's own keys"
    assert {k: v for k, v in after.items() if k not in own} == {k: v for k, v in before.items() if k not in own}, \
        "every other key exactly as it was"
    assert not [key for key in after if key.startswith("koe_")], "no Speech key for someone who never turned it on"
    assert "reinforce_segmentation" not in after


@pytest.mark.parametrize("on_disk", ["not json {", "[1, 2, 3]", None])
def test_save_keys_falls_back_to_the_loaded_settings_when_the_file_cannot_be_read(on_disk):
    """A settings.json that isn't a JSON object — or isn't there — can't take a window's keys as it is: the save falls
    back to the loaded settings (the defaults), as the Anki window's own save does, and the file is whole again."""
    path = os.path.join(_root(), "settings.json")
    if on_disk is not None:
        with open(path, "w", encoding="utf-8") as f:
            f.write(on_disk)
    saved = settings_manager.save_keys({"words_per_day": 9})
    assert saved["words_per_day"] == 9
    after = _read()
    assert after["words_per_day"] == 9 and after["logic"]["selection"]["band"] == "occasional"


def test_save_keys_reads_a_file_saved_with_a_bom():
    """Notepad saves settings.json with a byte-order mark: the window's save still writes onto that file as it is."""
    with open(os.path.join(_root(), "settings.json"), "w", encoding="utf-8-sig") as f:
        json.dump({"target_language": "zh", "theme": "Zen Mode"}, f)
    settings_manager.save_keys({"words_per_day": 7})
    assert _read() == {"target_language": "zh", "theme": "Zen Mode", "words_per_day": 7}


# === 10. Every setting placed ====================================================================================== #
# What flipping each setting must do. "analysis": a run reads it, so the run signature moves — in both languages, or in
# the one named ("analysis:ja"). "report": only the report shows it, so the render signature moves and the run's
# doesn't. "neither": no run and no report reads it. A setting missing here fails the test below: place it when you
# add it. Until it is placed, compute_run_signature hashes it — a needless run at worst, never a stale list.
from app.settings_placement import OWNERS, PLACED, _installed  # noqa: E402  (moved: W1.3, 04 §4.2)


# A setting read only in some state is flipped from that state.
WHILE = {"sentence_target": {"strategy": "coverage"},     # coverage mode only (Rarity mode reads no target: above)
         "sentence_target_by_language": {"strategy": "coverage"},
         # COVERAGE-SENT: the word target is retired — flipped in coverage mode it still moves no run
         "target_coverage": {"strategy": "coverage"}, "target_coverage_by_language": {"strategy": "coverage"},
         "study_order": {"strategy": "coverage"},         # it picks the words under Coverage % only (--coverage-order)
         "koe_port": {"enable_koe": True},                 # in the report only while Speech is on
         # *Spoken words count double* counts only beside a line of *Sentences from* that selects (a dotted path)
         "logic.sentence_sources_spoken": {"logic.sentence_sources": {"anime": "more"}}}
# A valid other value, where "not" or "add one" wouldn't be one.
FLIPS = {"theme": "Modern Light", "strategy": "coverage", "strategy_by_language": {"ja": "coverage", "zh": "coverage"},
         "target_coverage_by_language": {"ja": 80, "zh": 80}, "sentence_target_by_language": {"ja": 70, "zh": 70},
         "coverage_moved": {"ja": [90, 62], "zh": [90, 69]},
         "target_language": "zh", "zh_script": "s",
         "source_display": "icon", "word_search_category": "anime", "logic.paren_readings": "any",
         "logic.selection.band": "rare", "logic.selection.bands_ppm": {"very_rare": 3},
         "logic.sentence_boundaries.ja": "。｡．！？!?\n…",
         "logic.sentence_boundaries.zh": "。｡！？!?\n；",
         "anki_sync_decks": {"ja": ["日本語::Mining"]}, "anki_sync_fields": {"ja": ["Expression"]},
         "study_order": "priority",
         "journey_meanings": "yours_en",       # a value the page offers ("enx" reads as the default, English)
         "logic.sentence_sources": {"anime": "more"},     # a line that selects ({"x": "y"} selects nothing: all Normal)
         "logic.spoilers": "none"}              # SPOILER-SAFE: a step that filters ("allowedx" reads Allowed)


def _flip(path, value):
    if path in FLIPS:
        return FLIPS[path]
    if path.endswith("._comment"):
        return str(value) + " (edited by hand)"
    if isinstance(value, bool):
        return not value
    if isinstance(value, (int, float)):
        return value + 1
    if isinstance(value, str):
        return value + "x"
    if isinstance(value, list):
        return list(value) + ["x"]
    if isinstance(value, dict):
        return dict(value, x="y")
    return "x"


def test_every_setting_is_classified_for_the_signatures(library):
    """Every setting — the core defaults (every level), each optional module's SETTINGS_DEFAULTS, and the 2.x
    dashboard's one key past them — is placed in PLACED, and does what its place says when flipped in settings.json: an
    analysis setting moves the run signature (in the languages that read it), a report setting moves the render
    signature and never the run's, and any other moves neither. "_comment" notes are always neither."""
    _write({"target_language": "ja", "enable_koe": False})
    keys = set(_paths(settings_manager.DEFAULT_SETTINGS))
    keys |= set(_paths(settings_manager._optional_module_defaults()))
    keys |= {"logic.hide_audio_button"}         # the retired 2.x dashboard's key: an older settings.json still holds it
    unplaced = sorted(path for path in keys if path not in PLACED and not path.endswith("._comment"))
    assert not unplaced, f"place each new setting in PLACED (analysis / report / neither): {unplaced}"
    gone = sorted(path for path in PLACED if path not in keys and _installed(path))
    assert not gone, f"settings that no longer exist: take them out of PLACED: {gone}"

    base = copy.deepcopy(settings_manager.load_settings())
    base["enable_koe"] = False
    base["logic"]["hide_audio_button"] = False
    wrong = []
    for path in sorted(keys):
        place = "neither" if path.endswith("._comment") else PLACED[path]
        start = copy.deepcopy(base)
        for at, value in WHILE.get(path, {}).items():
            _put(start, at, value)
        _write(start)
        before = {lang: _signatures(lang) for lang in LANGUAGES}
        _write(_with(path, _flip(path, _get(start, path)), start))
        after = {lang: _signatures(lang) for lang in LANGUAGES}
        run = {lang for lang in LANGUAGES if after[lang][0] != before[lang][0]}
        render = {lang for lang in LANGUAGES if after[lang][1] != before[lang][1]}
        if place.startswith("analysis"):
            expected = {place.split(":")[1]} if ":" in place else set(LANGUAGES)
            if run != expected:
                wrong.append(f"{path} ({place}): the run signature moved for {sorted(run) or 'neither language'}")
        elif place == "report":
            if run or render != set(LANGUAGES):
                wrong.append(f"{path} (report): run moved for {sorted(run)}, render for {sorted(render)}")
        elif run or render:
            wrong.append(f"{path} (neither): run moved for {sorted(run)}, render for {sorted(render)}")
    assert not wrong, "\n".join(wrong)
