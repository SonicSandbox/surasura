"""The learner's own dictionaries after Anki Miner's update, in the window: the card's *Open Anki Miner*, the update's
question naming them before its yes, and the setup page's button."""
import pytest

from app.connect import anki_miner, runner, setup
from app.qt import strings
from app.qt import wizard_strings as W
from app.services import anki_miner_setup as route
from app.services import needs as service
from tests.qt.test_needs_update_miner import ON, UPDATE, _said, stood_in  # noqa: F401  (stood_in: the fixture)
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
    assert b.text() == W.OPEN_MINER and b.toolTip() == W.OPEN_MINER_TIP, "one button, one tip, wherever it stands"
    b.click()
    assert wait_until(lambda: said in bar, 5), bar
    assert opened == ([] if open_now else ["C:/AnkiMiner/AnkiMiner.exe"])


@pytest.mark.parametrize("own, said", [(True, strings.NEEDS_MINER_UPDATED_REIMPORT),
                                       (False, strings.NEEDS_MINER_UPDATED_SETUP), (None, strings.NEEDS_MINER_UPDATED)])
def test_after_the_update_the_bar_says_the_press_still_left_and_only_then(world, stood_in, monkeypatch,  # noqa: F811
                                                                           own, said):
    """Never *by itself* while the learner's own (True) or the recommended ones (False) are still to be built again."""
    from app.connect import am_release
    monkeypatch.setattr(am_release, "reimports", lambda version=None, own_=own, own=True: OWN if own_ is own else [])
    seed, win, writer, ny = world(connect=ON)
    _said(win, stood_in)
    button(ny, entry_of(ny, service.MINER_UPDATE).key, "update_miner").click()
    ny.confirming.yes.click()
    assert wait_until(lambda: stood_in["said"], 5) and wait_until(lambda: said in stood_in["said"], 5), stood_in["said"]


SETUP_WAITS = {"jobs": [], "gaps": [], "needs": [dict(WAITS["needs"][0], kind="anki-miner-setup", say=(
    "Anki Miner's setup isn't finished — dictionary: to be built again after its update"))]}


@pytest.mark.parametrize("answer, said, wizard", [
    (("set-up", None), W.SETUP_SAID["set-up"].format(detail=""), False),
    (("busy", None), W.SETUP_SAID["busy"].format(detail=""), False),
    (("failed", "no internet"), W.SETUP_SAID["failed"].format(detail="no internet"), False),
    (("ask", {"deck": ["日本語::新しい単語"], "said": "Its dictionaries are in."}),
     W.SETUP_SAID["ask"].format(detail=" Its dictionaries are in."), True)])
def test_finish_its_setup_runs_from_the_card_once_and_says_how_it_ended(world, monkeypatch, answer, said,  # noqa: F811
                                                                        wizard):
    import threading
    from types import SimpleNamespace
    from app.qt import first_run
    from app.qt import press
    from app.services import anki_miner_setup as route
    go, runs, bar, opened = threading.Event(), [], [], []

    def job(registry, settings, language, save=None):
        runs.append((registry is not None, language))
        go.wait(5)
        return answer
    monkeypatch.setattr(route, "finish_setup_as_job", job)
    page = SimpleNamespace(show_ask=lambda asked: opened.append(asked["deck"]))
    monkeypatch.setattr(first_run, "open_again", lambda win, page_=page, page=None: SimpleNamespace(pages=[page_] * 5))
    seed, win, writer, ny = world(connect=SETUP_WAITS)
    real = win.say
    win.say = lambda text, hold=None: bar.append(text) or real(text, hold)
    entry = entry_of(ny, "anki-miner-setup")
    b = button(ny, entry.key, "finish_miner_setup")
    assert b.text() == W.FINISH_SETUP and b.toolTip() == W.FINISH_SETUP_TIP, "the setup page's own words"
    b.click()
    assert press.arc(b) is not None, "it reacts in the press's own frame"
    button(ny, entry.key, "finish_miner_setup").click()
    go.set()
    assert wait_until(lambda: said in bar, 5), bar
    assert runs == [(True, "ja")] and opened == ([["日本語::新しい単語"]] if wizard else [])
    assert press.arc(button(ny, entry.key, "finish_miner_setup")) is None, "it can be pressed again"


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
    monkeypatch.setattr(service, "miner_update", lambda view: dict(UPDATE, reimport=OWN, again=["JMdict"]))
    seed, win, writer, ny = world(connect={"jobs": [], "gaps": [], "needs": []})
    button(ny, entry_of(ny, service.MINER_UPDATE).key, "update_miner").click()
    from PyQt6.QtWidgets import QLabel, QPushButton
    said = "\n".join(lab.text() for lab in ny.confirming.findChildren(QLabel))
    assert W.INSTALL_ASK_REIMPORT.format(n=3) in said and W.INSTALL_ASK_AGAIN.format(names="JMdict") in said
    tips = [b.toolTip() for b in ny.confirming.findChildren(QPushButton) if b.text() == W.INSTALL_ASK_YES]
    assert len(tips) == 1 and all(name in tips[0] for name in OWN), "which ones: behind the yes"


@pytest.mark.parametrize("answer, own, busy, first, said", [
    (("rebuilt", None), [], False, strings.NEEDS_MINER_UPDATED_NEXT, strings.MINER_REBUILT),
    (("rebuilt", None), [], True, route.REBUILD_WAITS, strings.MINER_REBUILT),
    (("rebuilt", None), OWN, True, route.REBUILD_OWN_WAITS, strings.MINER_REBUILT_OWN),
    (("failed", "no internet"), [], False, strings.NEEDS_MINER_UPDATED_NEXT,
     strings.MINER_REBUILD_LEFT.format(why=" (no internet)")),
    (("busy", None), [], True, route.REBUILD_WAITS,
     strings.MINER_REBUILD_LEFT.format(why=f" ({strings.MINER_REBUILD_IN_USE})")),
    (("cancelled", None), [], True, route.REBUILD_WAITS, strings.MINER_REBUILD_LEFT.format(why=""))])
def test_the_updates_press_goes_on_with_the_dictionaries_and_says_how_it_ended(world, stood_in, monkeypatch,  # noqa: F811
                                                                               answer, own, busy, first, said):
    """The window the installer opened is named at once: the bar's ring alone wouldn't say to close it."""
    from app.connect import am_release
    ran = []
    monkeypatch.setattr(route, "_busy", lambda: busy)
    monkeypatch.setattr(route, "_miner_running", lambda: busy)
    monkeypatch.setattr(am_release, "reimports", lambda version=None, own_=own, own=True: own_ if own else [])
    monkeypatch.setattr(route, "begin_rebuild", lambda settings: True)
    monkeypatch.setattr(route, "rebuild_after_update", lambda registry, settings, lang: ran.append(lang) or answer)
    seed, win, writer, ny = world(connect=ON)
    _said(win, stood_in)
    button(ny, entry_of(ny, service.MINER_UPDATE).key, "update_miner").click()
    ny.confirming.yes.click()
    assert wait_until(lambda: said in stood_in["said"], 5), stood_in["said"]
    assert stood_in["said"] == [first, said] and ran == ["ja"]
