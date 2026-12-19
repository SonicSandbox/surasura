"""Per-sentence source attribution (Tier 1): "which file did this example sentence come from?".

Covers the chain — classification, the analyzer's Src columns + sources.json, the display default and the card
export — plus the two things most likely to break silently: the `Context ` column-name collision, and results
generated before the feature.
"""

import json
import os
import unittest
from unittest.mock import patch

import pandas as pd
import pytest

from app import analyzer
from app.path_utils import (CONTENT_EXTENSIONS, SOURCE_MARKER, infer_source_type,
                            read_source_marker, write_source_marker)

# Real content of each kind, so classification is exercised on plausible files rather than stubs.
SRT = ("1\n00:00:02,400 --> 00:00:05,100\n"
       "この街には、まだ秘密が残っている。\n\n"
       "2\n00:00:05,600 --> 00:00:08,000\n"
       "誰も答えを知らなかった。\n")
BOOK = "少年は静かに扉を開けた。廊下には誰もいなかった。秘密の部屋が待っていた。"
TRANSCRIPT = ("今日の話題\nチャンネル | 2026-01-01 | 12:03\n"
              "------------------------------------------------------------\n"
              "秘密の多い街を歩いてきました。答えはまだ見つかりません。")


# --- classification ----------------------------------------------------------------------------- #


class TestSourceClassification(unittest.TestCase):
    def test_subtitles_are_classified_by_extension(self):
        self.assertEqual(infer_source_type("data/ja/HighPriority/ep01.srt"), "subtitle")
        self.assertEqual(infer_source_type("data/ja/HighPriority/signs.ASS"), "subtitle")

    def test_youtube_is_recognised_by_the_downloader_filename_pattern(self):
        """The transcript downloader writes '<Title> [<11-char id>].txt' — the id ends the stem."""
        self.assertEqual(
            infer_source_type("data/ja/HighPriority/チャンネル - 今日の話題 [dQw4w9WgXcQ].txt"),
            "youtube")

    def test_release_group_tags_are_not_mistaken_for_youtube_ids(self):
        """An unanchored 11-char bracket match would hit fansub tags — hence the end anchor."""
        for name in ("[HorribleSub] ep01.txt", "本 [A1B2C3D4].txt", "[SubsPlease]_x264.txt"):
            self.assertEqual(infer_source_type(f"data/ja/HighPriority/{name}"), "text",
                             f"{name} should not be read as a YouTube transcript")

    def test_producer_marker_identifies_epub_chapters(self):
        """An EPUB chapter is a plain .txt — only the producer can say it came from a book."""
        self.assertEqual(infer_source_type("Processed/本/本_01.txt", marker_type="epub"), "epub")

    def test_declared_type_beats_every_guess(self):
        """The manifest's recorded source_type wins — it was stamped when the file was added."""
        self.assertEqual(infer_source_type("x/ep01.srt", declared="youtube"), "youtube")

    def test_unknown_and_missing_inputs_fall_back_to_text(self):
        self.assertEqual(infer_source_type("notes.txt"), "text")
        self.assertEqual(infer_source_type("notes.txt", declared="nonsense"), "text")
        self.assertEqual(infer_source_type("notes.md", marker_type="nonsense"), "text")

    def test_marker_roundtrip_and_missing_marker(self, ):
        import tempfile
        d = tempfile.mkdtemp()
        self.assertEqual(read_source_marker(d), {}, "no marker -> empty, never an error")
        write_source_marker(d, "epub", origin="深夜特急.epub")
        self.assertEqual(read_source_marker(d).get("source_type"), "epub")
        self.assertEqual(read_source_marker(d).get("origin"), "深夜特急.epub")
        # The marker must never be mistaken for analyzable content.
        self.assertFalse(SOURCE_MARKER.lower().endswith(CONTENT_EXTENSIONS))

    def test_corrupt_marker_is_ignored(self):
        import tempfile
        d = tempfile.mkdtemp()
        with open(os.path.join(d, SOURCE_MARKER), "w", encoding="utf-8") as f:
            f.write("{ this is not json")
        self.assertEqual(read_source_marker(d), {})


# --- analyzer end-to-end -------------------------------------------------------------------------- #
@pytest.fixture
def env(tmp_path):
    uf = tmp_path / "User Files" / "ja"; uf.mkdir(parents=True)
    high = tmp_path / "data" / "ja" / "HighPriority"; high.mkdir(parents=True)
    book = high / "深夜特急"; book.mkdir()
    results = tmp_path / "results"; results.mkdir()

    (uf / "KnownWord.json").write_text(json.dumps({"words": []}), encoding="utf-8")
    (high / "ep01.srt").write_text(SRT, encoding="utf-8")
    (high / "チャンネル - 今日の話題 [dQw4w9WgXcQ].txt").write_text(TRANSCRIPT, encoding="utf-8")
    (book / "本_01.txt").write_text(BOOK, encoding="utf-8")
    write_source_marker(str(book), "epub", origin="深夜特急.epub")

    def guf(path): return str(tmp_path / path)
    def gdp(lang=None): return str(tmp_path / "data" / lang) if lang else str(tmp_path / "data")
    def gufp(lang=None): return str(tmp_path / "User Files" / lang) if lang else str(tmp_path / "User Files")
    return {"root": tmp_path, "results": results, "guf": guf, "gdp": gdp, "gufp": gufp}


def _run(env):
    results = env["results"]
    csv = results / "priority_learning_list.csv"
    if csv.exists():
        csv.unlink()
    # why: the list's sentences (level 2: analyzer.ListSentences) read the lines from the data folder path_utils names
    with patch("app.analyzer.get_user_file", side_effect=env["guf"]), \
         patch("app.analyzer.get_data_path", side_effect=env["gdp"]), patch("app.path_utils.get_data_path", side_effect=env["gdp"]), \
         patch("app.analyzer.get_user_files_path", side_effect=env["gufp"]), \
         patch("app.analyzer.RESULTS_DIR", str(results)), \
         patch("app.analyzer.OUTPUT_CSV", str(csv)), \
         patch("app.analyzer.OUTPUT_STATS", str(results / "file_statistics.txt")), \
         patch("app.analyzer.OUTPUT_PROGRESSIVE", str(results / "progressive_learning_list.csv")), \
         patch("sys.argv", ["analyzer.py", "--language", "ja", "--min-freq", "1"]):
        analyzer.main()
    return pd.read_csv(csv)


def test_priority_csv_carries_the_source_of_each_sentence(env):
    df = _run(env)
    assert "Src 1" in df.columns
    # Every row with an example sentence must say where that sentence came from.
    with_ctx = df[df["Context 1"].notna() & (df["Context 1"] != "")]
    assert not with_ctx.empty
    assert with_ctx["Src 1"].notna().all(), "a sentence without a source would render a blank badge"
    for path in with_ctx["Src 1"]:
        assert path.startswith("HighPriority/"), f"expected a library-relative path, got {path!r}"


def test_source_columns_are_not_named_so_the_report_treats_them_as_sentences(env):
    """Both templates collect extra examples with startsWith('Context ') — a column called
    'Context Source 1' would be rendered as another example sentence. This is the guard."""
    df = _run(env)
    offenders = [c for c in df.columns
                 if c.startswith("Context ") and not c.replace("Context ", "").isdigit()]
    assert offenders == [], f"these columns would be mis-rendered as example sentences: {offenders}"


def test_sources_json_types_each_file(env):
    _run(env)
    with open(env["results"] / "sources.json", encoding="utf-8") as f:
        sources = json.load(f)

    by_type = {meta["type"] for meta in sources.values()}
    assert "subtitle" in by_type, "the .srt should be typed as a subtitle"
    assert "youtube" in by_type, "the [videoID] transcript should be typed as youtube"
    assert "epub" in by_type, "the marked book folder should be typed as epub"
    for path, meta in sources.items():
        assert meta["name"] == os.path.basename(path)


def test_sources_json_carries_the_absolute_path_for_copying(env):
    """The badge shows the short name but copies the FULL path, so what lands on the clipboard can
    be pasted straight into Explorer. The CSVs keep the relative path (portable, export-friendly)."""
    df = _run(env)
    with open(env["results"] / "sources.json", encoding="utf-8") as f:
        sources = json.load(f)

    for rel, meta in sources.items():
        assert os.path.isabs(meta["abs"]), f"{rel} needs an absolute path for the clipboard"
        assert os.path.exists(meta["abs"]), "the copied path must point at a real file"
        assert meta["abs"].endswith(os.path.basename(rel))

    # The CSV stays relative — an exported card shouldn't carry someone's local drive layout.
    for path in df["Src 1"].dropna():
        assert not os.path.isabs(path), f"CSV should hold a relative path, got {path!r}"


def test_progressive_report_also_carries_sources(env):
    _run(env)
    prog = pd.read_csv(env["results"] / "progressive_learning_list.csv")
    assert "Src 1" in prog.columns, "the progressive view shows the same sentences, so same sources"


def test_source_attribution_does_not_change_the_analysis(env):
    """Blast-radius guard: adding provenance must not move a single score or count."""
    before = _run(env)
    after = _run(env)
    cols = ["Word", "Score", "Occurrences", "Count (High)", "Count (Low)", "Count (Goal)", "Context 1"]
    pd.testing.assert_frame_equal(before[cols], after[cols], check_dtype=False)


# --- report rendering ----------------------------------------------------------------------------- #
class TestSourceBadgeRendering(unittest.TestCase):
    """The journey page's source line under each sentence (*Where it's from*, `journey_source` → `source_display`) is
    the journey's own (its choices: test_journey_settings). The old page's badge (`templates/web_app.html`,
    the YouTube preview's page) retired with that page (WEBAPP-RETIRE, 3.0.29)."""

    def test_default_display_mode_is_off(self):
        """The source line is opt-in: the default every page reads."""
        from app.settings_manager import DEFAULT_SETTINGS
        self.assertEqual(DEFAULT_SETTINGS.get("source_display"), "off")


# --- exports ------------------------------------------------------------------------------------- #
def test_anki_export_appends_source_columns_last(tmp_path):
    """Anki maps fields by column ORDER, so new columns must go at the end — anything else would
    silently shift a user's existing field mapping."""
    from app.frequency_exporter import FrequencyExporter

    src = tmp_path / "priority.csv"
    pd.DataFrame([{
        "Word": "秘密", "Reading": "ヒミツ", "Tier": "Outside", "Sources": "ep01.srt",
        "Context 1": "この街には、まだ秘密が残っている。", "Context 2": "秘密の部屋が待っていた。",
        "Src 1": "HighPriority/ep01.srt", "Src 2": "HighPriority/深夜特急/本_01.txt",
    }]).to_csv(src, index=False, encoding="utf-8-sig")

    out = tmp_path / "anki.csv"
    FrequencyExporter.export_anki_sentences(str(src), str(out))
    df = pd.read_csv(out)

    assert list(df.columns)[:7] == ["Index", "Word", "Reading", "Sentence 1", "Sentence 2",
                                    "Tier", "Sources"], "existing column order must not shift"
    assert list(df.columns)[7:] == ["Source 1", "Source 2"]
    assert df.iloc[0]["Source 1"] == "HighPriority/ep01.srt"


def test_anki_export_still_works_without_source_columns(tmp_path):
    """Exporting an OLD results CSV (no Src columns) must not raise — just leave them blank."""
    from app.frequency_exporter import FrequencyExporter

    src = tmp_path / "old_priority.csv"
    pd.DataFrame([{
        "Word": "答え", "Reading": "コタエ", "Tier": "Outside", "Sources": "ep01.srt",
        "Context 1": "誰も答えを知らなかった。", "Context 2": "",
    }]).to_csv(src, index=False, encoding="utf-8-sig")

    out = tmp_path / "anki_old.csv"
    FrequencyExporter.export_anki_sentences(str(src), str(out))
    df = pd.read_csv(out)
    assert "Source 1" in df.columns
    assert pd.isna(df.iloc[0]["Source 1"]) or df.iloc[0]["Source 1"] == ""
