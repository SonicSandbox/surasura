"""The learner's own dictionaries after Anki Miner's update, in the window: the card's *Open Anki Miner*, the update's
question naming them before its yes, and the setup page's button."""
import pytest

from app.connect import anki_miner, runner, setup
from app.qt import strings
from app.qt import wizard_strings as W
from app.services import needs as service
from tests.qt.test_needs_update_miner import UPDATE
from tests.qt.test_needs_you import button, entry_of, wait_until, world  # noqa: F401  (the fixture)
from tests.qt.test_wizard import FakeMiner, go_to, make, miner_look  # noqa: F401  (make: the fixture)

OWN = ["故事ことわざの辞典", "大辞林 第四版", "现代汉语词典"]
WAITS = {"jobs": [], "gaps": [], "needs": [{"id": 4, "kind": runner.REIMPORT_NEED, "say": setup.REIMPORT_NEED,
                                            "item": None, "at": "2026-12-26T18:00:00", "seen_at": None}]}


@pytest.mark.parametrize("open_now, said", [(False, strings.NEEDS_MINER_OPENED), (True, strings.NEEDS_MINER_IS_OPEN)])
def test_the_card_opens_anki_miner_once_and_never_a_second_window(world, monkeypatch, open_now, said):  # noqa: F811
    from app.qt import press
    opened, bar = [], []
    monkeypatch.setattr(press, "open_now", opened.append)
    monkeypatch.setattr(anki_miner, "window_open", lambda: open_now)
    monkeypatch.setattr(anki_miner, "find", lambda settings: "C:/AnkiMiner/AnkiMiner.exe")
    seed, win, writer, ny = world(connect=WAITS)
    real = win.say
    win.say = lambda text, hold=None: bar.append(text) or real(text, hold)
    entry = entry_of(ny, runner.REIMPORT_NEED)
    b = button(ny, entry.key, "open_miner")
    assert b.text() == "Open Anki Miner" and "Reimport All" in b.toolTip()
    b.click()
    assert wait_until(lambda: said in bar, 5), bar
    assert opened == ([] if open_now else ["C:/AnkiMiner/AnkiMiner.exe"])


@pytest.mark.parametrize("open_now, path, said", [
    (False, "C:/AnkiMiner/AnkiMiner.exe", None), (True, "C:/AnkiMiner/AnkiMiner.exe", W.MINER_ALREADY_OPEN),
    (False, None, W.MINER_NOT_FOUND)])
def test_the_setup_pages_button_opens_it_or_says_why_not(make, monkeypatch, open_now, path, said):  # noqa: F811
    from app.qt import press
    opened, bar = [], []
    monkeypatch.setattr(press, "open_now", opened.append)
    monkeypatch.setattr(anki_miner, "window_open", lambda: open_now)
    monkeypatch.setattr(anki_miner, "find", lambda settings: path)
    fix = {"say": setup.REIMPORT_SAY.format(named=""), "do": setup.REIMPORT_DO, "update": False, "setup": False,
           "reimport": True}
    wiz, *_ = make(miner=FakeMiner(miner_look("needs-setup", "3.15.0", fix)))
    monkeypatch.setattr(wiz, "say", bar.append)
    go_to(wiz, "cards")
    page = wiz.page
    assert wait_until(lambda: page.look is not None)
    assert not page.btn_open.isHidden() and page.btn_setup.isHidden() and page.btn_install.isHidden()
    page.btn_open.click()
    assert wait_until(lambda: opened == [path] if said is None else bar[-1:] == [said], 5), (opened, bar)


def test_the_updates_question_names_them_before_the_yes(world, monkeypatch):  # noqa: F811
    monkeypatch.setattr(service, "miner_update", lambda view: dict(UPDATE, reimport=OWN))
    seed, win, writer, ny = world(connect={"jobs": [], "gaps": [], "needs": []})
    button(ny, entry_of(ny, service.MINER_UPDATE).key, "update_miner").click()
    from PyQt6.QtWidgets import QLabel
    said = "\n".join(lab.text() for lab in ny.confirming.findChildren(QLabel))
    assert W.INSTALL_ASK_REIMPORT.format(names="故事ことわざの辞典 and 2 more") in said
