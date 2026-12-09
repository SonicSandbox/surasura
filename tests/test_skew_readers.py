"""Every reader of the token store reads a store of another schema as not built (SKEW-READERS).

The token store's writer builds any store whose `user_version` isn't SCHEMA_VERSION again from nothing
(`token_index._schema_ready`), and `open_reader` reads one as not there (None). The meta readers that open the file
themselves read it raw: an older store's `last_run_signature` / `last_render_sig` (the report's "current" check, surasura-cli
`status`), its name tables and names (the window's names, Ignore names) and its sums (Backfill's library size) were
another schema's values. Here each is read from a real store — real ja and zh files from tests/Test Resources indexed
by the real indexer, its meta written as a run writes it — first at this schema (the values are there), then stamped as
an older and a newer Surasura left it: every reader answers "no store yet", and reads nothing into the file.
"""
import os
import shutil
import sqlite3

import pytest

from app import analyzer
from app import token_index as ti

RESOURCES = os.path.join(os.path.dirname(__file__), "Test Resources")
# Real episodes in nested folders, as a library holds them: Japanese with a person's name (立川さん), Chinese subtitles
# and prose.
LIBRARY = {
    "ja": ("readings_sample.srt", "placed_episode.srt", "library_episode.ass"),
    "zh": ("night_market.srt", "chinese_text_1.txt", "traditional_news.txt"),
}


def _library(tmp_path, language):
    """The language's real files under a nested show folder, indexed into its token store (the real reconcile), and
    the meta a Generate and its render leave (`last_run_signature`, `last_render_sig`). -> the store's path."""
    paths = []
    for number, name in enumerate(LIBRARY[language], 1):
        folder = tmp_path / "data" / language / "HighPriority" / "番組" / f"第{number}話"
        folder.mkdir(parents=True)
        shutil.copy(os.path.join(RESOURCES, language, name), folder / name)
        paths.append(str(folder / name))
    ti.reconcile_language(language, paths)
    store = ti.open_store(language)
    try:
        store.set_meta("last_run_signature", f"run-{language}-その前の実行")
        store.set_meta("last_render_sig", f"render-{language}-描いた頁")
    finally:
        store.close()
    return ti.store_path_for(language)


def _stamp(path, version):
    """The store as another Surasura left it: its tables and values as they are, its schema `version`."""
    conn = sqlite3.connect(path)
    try:
        conn.execute(f"PRAGMA user_version = {version}")
        conn.commit()
    finally:
        conn.close()


def _bytes(path):
    """The store's database file and its -wal, as they stand (a reader must change neither). A `mode=ro` open leaves
    an empty -wal behind (SQLite's way; `open_reader`'s docstring): no -wal and an empty one hold the same nothing, so
    only a written page counts."""
    def read(p):
        with open(p, "rb") as handle:
            return handle.read()
    return tuple(read(p) if os.path.exists(p) else b"" for p in (path, path + "-wal"))


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("skew", [-1, 1], ids=["older", "newer"])
def test_the_meta_readers_read_another_schemas_store_as_not_built(tmp_path, language, skew):
    """Why: an older store's meta is another schema's — its run signature, its name tables (another rule for what a
    name is), its names. The writer drops it on its next open; until then a reader must answer as it answers before
    the first index (None), as open_reader already does, never with the older values."""
    path = _library(tmp_path, language)
    # This schema: every value there, as written.
    assert analyzer._token_store_meta(language, "last_run_signature") == f"run-{language}-その前の実行"
    assert analyzer._token_store_meta(language, "last_render_sig") == f"render-{language}-描いた頁"
    tables = ti.read_names_tables(language)
    assert tables is not None, "the index writes the library's name tables"
    assert ti._read_meta(language, "names_words") is not None

    _stamp(path, ti.SCHEMA_VERSION + skew)
    before = _bytes(path)
    assert analyzer._token_store_meta(language, "last_run_signature") is None
    assert analyzer._token_store_meta(language, "last_render_sig") is None
    assert ti.read_names_tables(language) is None
    assert ti._read_meta(language, "names_words") is None
    assert _bytes(path) == before, "a reader wrote into the store"
    assert ti.open_reader(language) is None, "the rule open_reader already holds"


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_ignore_names_ignores_no_older_stores_names(tmp_path, language):
    """Why: with Ignore names on, every ignore set (the Rarity slider, 例文, the sentence dictionary) reads the
    library's names from the store when no store is handed in — an older store's names were found by another schema's
    rules. Until the store is built again it ignores none, as before the first index."""
    from app import settings_manager
    settings = settings_manager.load_settings()
    settings_manager.save_settings(dict(settings, logic=dict(settings["logic"], ignore_names=True)))
    path = _library(tmp_path, language)
    store = ti.open_store(language)
    try:
        names = store.names_words()
    finally:
        store.close()
    if language == "ja":
        assert names, "the Japanese episode names a person (立川さん): the reader has a name to give"
    assert ti.ignored_names(language) == list(names)

    _stamp(path, ti.SCHEMA_VERSION - 1)
    assert ti.ignored_names(language) == []


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_report_is_not_current_from_an_older_stores_render_signature(tmp_path, language):
    """Why: the window (`report_is_current`: the shell's start, the journey keeper, the re-plan host) asks whether the
    report was drawn from what it would be drawn from now, by the store's `last_render_sig`. An older store's is
    another schema's run: the report reads as not current (a redraw), never as drawn from it."""
    from app.path_utils import get_user_file
    path = _library(tmp_path, language)
    args = ["analyzer.py", "--language", language]
    signature = analyzer.compute_render_signature(analyzer.parse_analysis_args(args[1:]))
    assert signature
    store = ti.open_store(language)
    try:
        store.set_meta("last_render_sig", signature)
    finally:
        store.close()
    results = get_user_file("results")
    os.makedirs(results, exist_ok=True)
    with open(os.path.join(results, "reading_list_static.html"), "w", encoding="utf-8") as handle:
        handle.write("<html><body>頁</body></html>")
    assert analyzer.report_is_current(args, language) is True

    _stamp(path, ti.SCHEMA_VERSION - 1)
    assert analyzer.report_is_current(args, language) is False


def test_a_store_path_given_relative_is_still_read(tmp_path, monkeypatch):
    """Why: the old `_read_meta` opened `file:<path>` as given; the version-checked reader makes a file URI, which a
    relative path can't be — it is made absolute first (as `open_reader` does), never an error."""
    path = _library(tmp_path, "ja")
    work = tmp_path / "作業"
    work.mkdir()
    for suffix in ("", "-wal"):             # the store as it stands, its -wal too when one is left
        if os.path.exists(path + suffix):
            shutil.copy(path + suffix, work / f"token_store_ja.db{suffix}")
    monkeypatch.chdir(work)
    monkeypatch.setattr(ti, "store_path_for", lambda language: f"token_store_{language}.db")
    assert ti.read_meta_text("ja", "last_run_signature") == "run-ja-その前の実行"
    assert analyzer._token_store_meta("ja", "last_render_sig") == "render-ja-描いた頁"


def test_a_value_missing_or_not_json_at_this_schema_reads_as_none(tmp_path):
    """Why: the readers never raise — a store of this schema without the key (no render yet) answers None, and a value
    that isn't JSON (a damaged write) answers None from the JSON reader, the text as written from the text reader."""
    _library(tmp_path, "zh")
    assert ti.read_meta_text("zh", "鍵のない値") is None
    assert analyzer._token_store_meta("zh", "鍵のない値") is None
    store = ti.open_store("zh")
    try:
        store.set_meta("names_tables", "{壊れた")
    finally:
        store.close()
    assert ti.read_meta_text("zh", "names_tables") == "{壊れた"
    assert ti.read_names_tables("zh") is None


def test_no_store_and_a_damaged_one_still_read_as_none(tmp_path):
    """Why: the version look must not turn a missing or unreadable file into an error (both readers never raise)."""
    assert analyzer._token_store_meta("ja", "last_run_signature") is None
    assert ti.read_names_tables("zh") is None
    path = ti.store_path_for("ja")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(b"not a database")
    assert analyzer._token_store_meta("ja", "last_run_signature") is None
    assert ti._read_meta("ja", "names_tables") is None
