"""Settings -> Language & Parsing -> "Idioms and set phrases on your list" (logic.phrase_rows), and Settings -> Data &
System -> Data credits.

The switch is on by default; the dashboard rebuilds settings.json from scratch on every save, so the key must be in
its list or a save would drop it. It changes what a run lists, so it is in the run signature (never a
presentation-only setting); it reads no file differently, so it is not in the token store's build signature. The
credits hover lists every data source the app ships or is built from — the licences ask for it wherever the data goes,
and an in-place update carries only the app, never README.
"""


import pytest

from app import analyzer, settings_manager
from app import token_index as ti


@pytest.fixture
def settings(tmp_path, monkeypatch):
    path = tmp_path / "settings.json"
    monkeypatch.setattr(settings_manager, "get_settings_path", lambda: str(path))
    return path


def test_on_by_default_and_a_missing_key_reads_as_on(settings):
    assert settings_manager.DEFAULT_SETTINGS["logic"]["phrase_rows"] is True
    settings.write_text('{"logic": {"names_katakana": true}}', encoding="utf-8")
    assert settings_manager.load_settings()["logic"]["phrase_rows"] is True
    settings.write_text('{"logic": {"phrase_rows": false}}', encoding="utf-8")
    assert settings_manager.load_settings()["logic"]["phrase_rows"] is False
    assert ti.phrase_rows_on("ja") is False and ti.phrase_rows_on("zh") is False


def test_flipping_it_is_a_new_analysis_but_no_new_index(settings):
    """In the run signature (a flip analyzes again); never in the build signature — every file reads the same."""
    assert ti.build_signature("ja") == "ja|reinforce=False"
    settings.write_text('{"logic": {"phrase_rows": false}}', encoding="utf-8")
    assert ti.build_signature("ja") == "ja|reinforce=False"


def test_it_is_in_the_run_signature():
    """Saved as the dashboard saves it, into the sandbox's own settings.json: flipped, Generate analyzes again."""
    def save(on):
        current = settings_manager.load_settings()
        settings_manager.save_settings(dict(current, logic=dict(current["logic"], phrase_rows=on)))

    save(True)
    args = analyzer.parse_analysis_args(["--language", "ja", "--static"])
    found = analyzer.resolve_found_files("ja", verbose=False)
    on = analyzer.compute_run_signature("ja", found, args)
    save(False)
    off = analyzer.compute_run_signature("ja", found, args)
    assert on and off and on != off

