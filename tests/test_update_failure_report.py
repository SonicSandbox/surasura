"""A failed in-app update must say why, and leave a report the user can send.

The packaged app has no console, so an update failure's reason only ever existed in a dialog — and
the failed-download dialog never appeared at all: its callback read `e` after the except block had
ended, when Python has already deleted it, so the UI thread raised NameError and the user saw the
status line quietly return to "Ready". These tests pin the three failure paths (the download,
starting updater.exe, the install itself) and the report behind them: update_report.txt in the update folder,
appended so no failure is lost, and never able to stop the dialog when it can't be written.

Headless: the dashboard is built with __new__ (no Tk), like tests/test_band_slider_debounce.py,
inside a NON-ASCII install root — users install under Japanese folder names. The reasons are the
real Japanese Windows error messages a user's system produces.
"""
import os
import pytest

from app import __version__
from app import updater
from app import path_utils


@pytest.fixture
def install_root(tmp_path, monkeypatch):
    """A fake install root with a Japanese name; the updater's paths all resolve inside it."""
    root = tmp_path / "スラスラ ライブラリ"
    internal = root / "_internal"
    os.makedirs(str(internal), exist_ok=True)
    monkeypatch.setattr(path_utils, "get_user_data_path", lambda: str(root))
    monkeypatch.setattr(path_utils, "get_base_path", lambda: str(internal))
    return str(root)


def _read(path):
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


# --- The report itself ---------------------------------------------------------------------------
def test_report_records_versions_system_and_the_install_folder(install_root):
    path = updater.write_report("download", "<urlopen error timed out>", to_version="2.3")

    # S3.1 D9: the report lives in the update folder (<Houseki local root>/update), never the program folder.
    assert path == os.path.join(path_utils.local_data_root(), "update", "update_report.txt")
    text = _read(path)
    assert f"From version: {__version__}" in text, "defaults to the running version"
    assert "To version: 2.3" in text
    assert "Reason: <urlopen error timed out>" in text
    assert "System: " in text
    assert "Packaged build: no" in text
    assert "updater.exe present: no" in text
    assert f"Install folder: {install_root}" in text, "the Japanese path survives the round trip"


def test_report_appends_so_an_earlier_failure_is_kept(install_root):
    """A helper that never started is reported again ("did not complete") on the next launch;
    appending keeps the first, more useful reason as well."""
    first = updater.write_report("start updater", "[WinError 2] 指定されたファイルが見つかりません。",
                                 to_version="2.3")
    second = updater.write_report("install", "update did not complete", to_version="2.3")

    assert first == second == updater.report_path()
    text = _read(first)
    assert text.index("Stage: start updater") < text.index("Stage: install")
    assert "指定されたファイルが見つかりません" in text

