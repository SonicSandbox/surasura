"""鵜 *Add Ukai to your browser* (UKAI-SETUP, 3.0.28): Ukai ships inside Surasura; its row in Tools › Ukai shows a button
per browser found and *⎘ Folder*, the steps (with a picture) behind its ?. Shown only while Ukai's class is on.

What a wrong answer would cost a learner: a button for a browser they don't have; a press that copies nothing or the
wrong thing (the page's address for a browser, the folder's path for *Load unpacked*); a press that blocks the window;
steps that name another browser's page."""
import pytest

from PyQt6.QtWidgets import QApplication

from app.qt import settings_catalog as catalog
from app.qt import settings_live
from app.qt import settings_strings as S
from app.services import ukai_setup
from tests.qt.conftest import wait_until
from tests.qt.test_settings_live import Shell, Status, Updates, fakes  # noqa: F401 (the fixture)
from tests.qt.test_settings_page import EVERYTHING, Recorder, _no_direct_save  # noqa: F401 (the autouse guard)
from tests.qt.test_ukai_row import ON, _make

CHROME, EDGE = ("chrome", r"C:\Chrome\chrome.exe"), ("edge", r"C:\Edge\msedge.exe")


def _setup(page):
    return page.live.parts["ukai_setup"]


def test_the_row_is_in_ukais_panel_first_and_only_while_ukai_is_on(qapp):
    from app.qt import settings_tools
    assert settings_tools.ROWS_OF["ukai"][:2] == ("ukai_setup", "ukai")
    row = catalog.ROW["ukai_setup"]
    assert row.section == "tools" and not catalog.visible(row, {}, "ja", frozenset(EVERYTHING))
    assert catalog.visible(row, {}, "ja", ON)


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("found", [[CHROME, EDGE], [EDGE], []], ids=["both", "edge", "none"])
def test_a_button_per_browser_found_and_the_steps_name_the_first(qapp, fakes, tmp_path, monkeypatch, language, found):
    monkeypatch.setattr(ukai_setup, "browsers", lambda: list(found))
    page, _shell = _make(fakes, tmp_path, language=language)
    part = _setup(page)
    here = {b for b, _p in found}
    assert wait_until(lambda: part["found"] == found)
    assert {b for b in S.UKAI_BROWSERS if not part[b].isHidden()} == here and not part["folder"].isHidden()
    about = page.row("ukai_setup").mark.toolTip()
    first = found[0][0] if found else "chrome"
    assert ukai_setup.PAGES[first] in about
    assert "restart" not in about.lower(), "no browser restart after an update: Ukai reloads itself (UKAI-STALE)"
    assert (S.UKAI_STEPS_NO_BROWSER in about) == (not found)
    page.close()


def test_a_browser_press_starts_it_on_a_worker_and_copies_its_page(qapp, fakes, tmp_path, monkeypatch):
    monkeypatch.setattr(ukai_setup, "browsers", lambda: [EDGE])
    asked = []
    monkeypatch.setattr(ukai_setup, "open_browser",
                        lambda browser, found: asked.append((browser, found)) or ("X:/ukai", "edge://extensions"))
    page, shell = _make(fakes, tmp_path)
    chosen = []
    shell.want_ukai = chosen.append
    assert wait_until(lambda: not _setup(page)["edge"].isHidden())
    _setup(page)["edge"].click()
    assert wait_until(lambda: QApplication.clipboard().text() == "edge://extensions")
    assert asked == [("edge", [EDGE])]
    assert chosen == [True], "the learner chose Ukai: the door listens for it from now on (UKAI-SETUP)"
    assert page.live.said[-1] == S.UKAI_PAGE_COPIED.format(page="edge://extensions", browser="Edge")
    page.close()


def test_the_folder_press_copies_the_folders_path(qapp, fakes, tmp_path, monkeypatch):
    monkeypatch.setattr(ukai_setup, "browsers", lambda: [])
    monkeypatch.setattr(ukai_setup, "open_folder", lambda: "X:/local/ukai")
    page, shell = _make(fakes, tmp_path)
    chosen = []
    shell.want_ukai = chosen.append
    _setup(page)["folder"].click()
    assert wait_until(lambda: QApplication.clipboard().text() == "X:/local/ukai")
    assert chosen == [True]
    assert page.live.said[-1] == S.UKAI_FOLDER_COPIED
    page.close()


def test_a_folder_that_cant_be_made_is_said_in_the_bar(qapp, fakes, tmp_path, monkeypatch):
    monkeypatch.setattr(ukai_setup, "browsers", lambda: [])
    page, shell = _make(fakes, tmp_path)
    chosen = []
    shell.want_ukai = chosen.append

    def refused():
        raise OSError("no Ukai inside")
    monkeypatch.setattr(ukai_setup, "open_folder", refused)
    _setup(page)["folder"].click()
    assert wait_until(lambda: page.live.said and page.live.said[-1] == S.UKAI_SETUP_FAILED.format(why="no Ukai inside"))
    assert chosen == [], "no folder to load: nothing chosen, nothing listens"
    page.close()


def test_the_steps_carry_the_picture_when_it_is_there(qapp, monkeypatch):
    import os
    from app import path_utils
    project = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    monkeypatch.setattr(path_utils, "get_resource", lambda rel: os.path.join(project, rel))
    about = settings_live.ukai_steps(["chrome"])
    assert "chrome://extensions" in about and "<img" in about and "chrome.png" in about
