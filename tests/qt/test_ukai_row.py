"""鵜 Ukai's row in Settings › Connections › Houseki tools (UKAI-S2, Ukai SPEC U9): whether Ukai is paired, and
*Forget Ukai* — shown only while the door's Ukai class is on (`door.EXTENSION_ON`, on since 3.0.28) and its module
is here.

What a wrong answer would cost a learner: a row for an extension that can't pair yet (off, it must not show at all); a
row that says *not paired* while Ukai sends into their library (or *paired* after they forgot it); a *Forget* that
leaves Ukai able to send; a forget whose file couldn't go said as done for good.
"""
import json
import threading
from types import SimpleNamespace

import pytest

from PyQt6.QtCore import QCoreApplication, QEvent
from PyQt6.QtWidgets import QApplication, QLabel

from app import door
from app.qt import settings_catalog as catalog
from app.qt import settings_page as sp
from app.qt import settings_strings as S
from app.qt.bridge import Bridge
from app.services import ukai_pairing as up
from tests.qt.conftest import wait_until
from tests.qt.test_settings_live import Shell, Status, Updates, fakes  # noqa: F401 (the fixture)
from tests.qt.test_settings_page import EVERYTHING, Recorder, _no_direct_save  # noqa: F401 (the autouse guard)

ORIGIN = "chrome-extension://kbmfpngjjgdllneeigpgjifpgocmfgmb"
TOKEN = "U" * 32
ON = EVERYTHING | {"ukai_on"}                   # the page's ctx with Ukai's class on and its module here


def _paired_file(tmp_path, version="1.0.0"):
    where = tmp_path / "roaming" / up.FILE
    where.parent.mkdir(parents=True, exist_ok=True)
    kept = {"origin": ORIGIN, "token": TOKEN, "at": 1.0}
    if version is not None:
        kept["version"] = version
    where.write_text(json.dumps(kept), encoding="utf-8")
    return where


def _make(fakes, tmp_path, pairing=None, found=ON, language="ja"):
    """The Settings page on a shell that holds Ukai's pairing (`ShellWindow.ukai_pairing`, built by the window only
    while the door's Ukai class is on) and the window's bridge (its `ukai_paired`)."""
    store = Recorder({"target_language": language})
    services = SimpleNamespace(settings=store, status=Status(), automation=None)
    services.updates = Updates(store)
    shell = Shell(services)
    shell.bridge = Bridge()
    shell.ukai_pairing = pairing
    page = sp.SettingsPage(shell, language, found=found)
    page.resize(1100, 700)
    page.show()
    assert wait_until(lambda: page.built, 20)
    QApplication.processEvents()
    return page, shell


def _mark(page):
    return page.live.parts["ukai"]["mark"]


def _forget(page):
    return page.live.parts["ukai"]["forget"]


def test_while_off_the_row_never_shows_and_the_page_finds_no_ukai(qapp, monkeypatch):
    """On as shipped (3.0.28: Ukai inside) the page's own look finds `ukai_on` and the row shows (the press that
    chooses Ukai is on its panel); switched off, the row's `when` hides it — and with the module gone, the same even
    while on."""
    assert door.EXTENSION_ON is True
    row = next(r for r in catalog.ROWS if r.id == "ukai")
    assert sp._ukai_on() == {"ukai_on"} and catalog.visible(row, {}, "ja", ON)
    monkeypatch.setattr(door, "EXTENSION_ON", False)
    assert sp._ukai_on() == set()
    assert not catalog.visible(row, {}, "ja", frozenset(EVERYTHING) | sp._ukai_on())
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    import importlib.util
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a: None if name == "modules.ukai" else real(name, *a))
    assert sp._ukai_on() == set(), "no module: no row (Surasura runs as before)"


def test_off_the_page_never_shows_ukais_row_and_reads_no_pairing(qapp, fakes, tmp_path):
    """Off, the window builds no pairing (`ShellWindow.ukai_pairing` None) and the page's ctx has no `ukai_on`: the
    row is hidden (every row is built, its `when` hides it) and says nothing paired."""
    page, _shell = _make(fakes, tmp_path, pairing=None, found=EVERYTHING)
    assert page.row("ukai") is not None and page.row("ukai").isHidden()
    hato = page.row("hato")
    assert not hato.isHidden(), "the section is shown: only Ukai's row is hidden"
    assert wait_until(lambda: _mark(page).words() == S.UKAI_NOT_PAIRED) and _forget(page).isHidden()
    page.close()


def test_on_the_row_shows_under_houseki_tools_with_its_tag(qapp, fakes, tmp_path):
    page, _shell = _make(fakes, tmp_path, pairing=None)
    assert not page.row("ukai").isHidden() and page.row("ukai").tag.text() == "鵜 Ukai"
    page.close()


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("found", [ON, EVERYTHING], ids=["ukai-on", "ukai-off"])
def test_houseki_tools_is_named_once_above_hatos_row(qapp, fakes, tmp_path, language, found):
    # CONNECTIONS-FIXES 3 (the Ukai try): with Ukai's row on, *HOUSEKI TOOLS* stood twice — above hato's row and again
    # above Ukai's. One group, one name, above its first row (as every other group in the catalog); off, the same.
    page, _shell = _make(fakes, tmp_path, pairing=None, found=found, language=language)
    name = S.GROUPS["houseki"].upper()
    shown = [g for g in page.findChildren(QLabel, "settingsgroup") if g.text() == name and not g.isHidden()]
    assert len(shown) == 1, f"{len(shown)} headings say {name}"
    # S13: hato's and Ukai's rows now sit in their own panels under the shelf's tiles, so the name no longer stands
    # right above hato's row; what this test guards (the name never twice) holds as it was
    assert page.row("ukai").isHidden() == (found is EVERYTHING)
    page.close()


def test_paired_says_so_with_its_version_and_offers_forget(qapp, fakes, tmp_path):
    pairing = up.Pairing(None, where=str(_paired_file(tmp_path)))
    page, _shell = _make(fakes, tmp_path, pairing)
    assert page.row("ukai") is not None
    assert wait_until(lambda: _mark(page).words() == S.UKAI_PAIRED.format(version="1.0.0")) and _mark(page).value()
    assert wait_until(lambda: not _forget(page).isHidden())
    page.close()


def test_paired_without_a_version_says_paired_plainly(qapp, fakes, tmp_path):
    pairing = up.Pairing(None, where=str(_paired_file(tmp_path, version=None)))
    page, _shell = _make(fakes, tmp_path, pairing)
    assert wait_until(lambda: _mark(page).words() == S.UKAI_PAIRED_PLAIN) and _mark(page).value()
    page.close()


@pytest.mark.parametrize("held", ["none", "no-file"])
def test_not_paired_says_so_and_hides_forget(qapp, fakes, tmp_path, held):
    """No pairing object (the window built none) or no pairing file: *not paired*, nothing to forget."""
    pairing = None if held == "none" else up.Pairing(None, where=str(tmp_path / "roaming" / up.FILE))
    page, _shell = _make(fakes, tmp_path, pairing)
    assert wait_until(lambda: _mark(page).words() == S.UKAI_NOT_PAIRED) and not _mark(page).value()
    assert _forget(page).isHidden()
    page.close()


def test_forget_unpairs_at_once_says_so_and_the_row_turns(qapp, fakes, tmp_path):
    where = _paired_file(tmp_path)
    pairing = up.Pairing(None, where=str(where))
    page, shell = _make(fakes, tmp_path, pairing)
    pairing._changed = shell.bridge.ukai_changed            # the window's wiring (`ShellWindow.ukai_extension`)
    chosen = []
    shell.want_ukai = chosen.append                         # (UKAI-SETUP: the door stops listening for Ukai)
    assert wait_until(lambda: not _forget(page).isHidden())
    _forget(page).click()
    assert wait_until(lambda: S.UKAI_FORGOTTEN in shell.bar_line.lines)
    assert pairing.pairing() is None and not where.exists()
    assert chosen == [False], "no pairing left: the learner's choice of Ukai let go, the door's listener closed"
    assert wait_until(lambda: _mark(page).words() == S.UKAI_NOT_PAIRED and _forget(page).isHidden())
    page.close()


def test_a_forget_whose_file_cant_go_says_unpaired_until_surasura_closes(qapp, fakes, tmp_path, monkeypatch):
    where = _paired_file(tmp_path)
    pairing = up.Pairing(None, where=str(where))
    page, shell = _make(fakes, tmp_path, pairing)
    pairing._changed = shell.bridge.ukai_changed
    assert wait_until(lambda: not _forget(page).isHidden())
    real = up.os.remove

    def held(path):
        if path.endswith(up.FILE):
            raise PermissionError(13, "held by another program")
        return real(path)

    monkeypatch.setattr(up.os, "remove", held)
    chosen = []
    shell.want_ukai = chosen.append
    _forget(page).click()
    assert wait_until(lambda: any(line.startswith(S.UKAI_FORGET_STUCK.split("{")[0]) for line in shell.bar_line.lines))
    assert S.UKAI_FORGOTTEN not in shell.bar_line.lines
    assert chosen == [], "the pairing's file is still there: the next start still listens (Ukai stays paired)"
    assert pairing.pairing() is None, "this session is unpaired all the same"
    assert wait_until(lambda: _mark(page).words() == S.UKAI_NOT_PAIRED)
    page.close()


def test_an_allow_while_settings_is_open_turns_the_row_to_paired(qapp, fakes, tmp_path):
    """Ukai paired from its menu while the page is open: the pairing's `changed` reaches the row through the bridge
    (any thread), which reads the pairing again."""
    where = tmp_path / "roaming" / up.FILE
    pairing = up.Pairing(None, where=str(where))
    page, shell = _make(fakes, tmp_path, pairing)
    assert wait_until(lambda: _mark(page).words() == S.UKAI_NOT_PAIRED)
    _paired_file(tmp_path, version="1.2.0")
    pairing._kept = up._UNREAD                              # (a claim keeps what it wrote: the same as read here)
    threading.Thread(target=shell.bridge.ukai_changed).start()     # the door's thread at a claim
    assert wait_until(lambda: _mark(page).words() == S.UKAI_PAIRED.format(version="1.2.0"))
    assert wait_until(lambda: not _forget(page).isHidden())
    page.close()


def test_a_closed_page_leaves_nothing_listening_on_the_bridge(qapp, fakes, tmp_path):
    """(Review.) Each page's row listens on the window's one bridge; a page gone must not keep its `Live` (and its
    widgets) alive, nor be painted at the next pairing."""
    from PyQt6 import sip
    pairing = up.Pairing(None, where=str(tmp_path / "roaming" / up.FILE))
    page, shell = _make(fakes, tmp_path, pairing)
    signal = shell.bridge.ukai_paired
    assert wait_until(lambda: _mark(page).words() == S.UKAI_NOT_PAIRED)
    assert shell.bridge.receivers(signal) == 1
    page.close()
    sip.delete(page)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)      # (PyQt's slot proxy goes later)
    QApplication.processEvents()
    assert shell.bridge.receivers(signal) == 0
    shell.bridge.ukai_changed()                                     # (nothing painted, nothing raised)
    QApplication.processEvents()


class _Heard:
    """One of the bridge's signals, as a page connects to it: which were heard, and which let go of too late."""

    def __init__(self, bridge, name, signal):
        self.bridge, self.name, self.signal = bridge, name, signal

    def connect(self, slot):
        self.bridge.heard.append(self.name)
        self.signal.connect(slot)

    def disconnect(self, slot):
        from PyQt6 import sip
        if sip.isdeleted(self.bridge):
            self.bridge.late.append(self.name)          # (the real call here reads freed memory: never made)
        else:
            self.signal.disconnect(slot)


class _WatchedBridge(Bridge):
    def __init__(self):
        super().__init__()
        self.heard, self.late = [], []
        self.signals = {name: _Heard(self, name, getattr(super(_WatchedBridge, self), name))
                        for name in ("ukai_paired", "phone_changed")}

    ukai_paired = property(lambda self: self.signals["ukai_paired"])
    phone_changed = property(lambda self: self.signals["phone_changed"])


def test_a_page_that_goes_after_its_windows_bridge_calls_no_signal_of_it(qapp, fakes, tmp_path, monkeypatch):
    """A window's children go in the order they were made: here the bridge first, then the page. The page's Ukai and
    phone rows then let go of a signal whose object was freed: an access violation, once in many runs."""
    import sys
    from PyQt6 import sip
    monkeypatch.setattr(sys.modules[__name__], "Bridge", _WatchedBridge)
    page, shell = _make(fakes, tmp_path, up.Pairing(None, where=str(tmp_path / "roaming" / up.FILE)))
    gone = shell.bridge
    assert sorted(gone.heard) == ["phone_changed", "ukai_paired"]
    page.close()
    sip.delete(gone)
    sip.delete(page)
    assert gone.late == []


@pytest.mark.parametrize("lines, words", [(2, "paired · 1.0.0 · 2 lines to record"),
                                          (1, "paired · 1.0.0 · 1 line to record"), (0, "paired · 1.0.0")])
def test_the_row_says_how_many_lines_wait_for_ukai_to_record(qapp, fakes, tmp_path, lines, words):
    """UKAI-S4 (U9's *what waits to be recorded*): Connect's Netflix jobs' lines still missing a clip, counted on the
    row's worker (`connect.browser.waiting_lines`); none waiting says nothing more."""
    from app.connect import browser
    if lines:
        browser.hand_off(412, {"site": "netflix", "url": "https://www.netflix.com/watch/80000003"}, "第3話",
                         [{"n": n, "start": 1.0 + 3 * n, "end": 3.2 + 3 * n, "text": "文化祭まで、あと三日しかないよ。"}
                          for n in range(lines)])
    pairing = up.Pairing(None, where=str(_paired_file(tmp_path)))
    page, _shell = _make(fakes, tmp_path, pairing)
    assert wait_until(lambda: _mark(page).words() == words), _mark(page).words()
    page.close()


# UKAI-TIDY Q3 / Q4 (Sonic's yes, 2026-12-17): Ukai's four sub-rows only while it is paired (before, nothing acts on
# them); ⏱ *Watched less than* only while *Add YouTube videos I open* isn't Off here (it acts only on Ukai's own adds)
SUBROWS = ("ukai_badge", "ukai_auto_record", "ukai_youtube_add", "ukai_short_watch_minutes")


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_ukais_sub_rows_wait_for_the_pairing_and_the_short_watch_for_the_youtube_add(language):
    def shown(row_id, settings, ctx):
        return catalog.visible(catalog.ROW[row_id], settings, language, frozenset(ctx))
    # FRICTION-SETTINGS (UXDEBT-WEB 13): *Record* only with Connect on (it records Connect's clips); the YouTube add
    # and its short watch only in a Japanese library (the add reads YouTube's Japanese audio)
    connect = {"connect_enabled": True}
    yt = language == "ja"
    assert not any(shown(r, connect, ON) for r in SUBROWS), "not paired: none of the four"
    paired = ON | {"ukai_paired"}
    want = {"ukai_badge": True, "ukai_auto_record": True, "ukai_youtube_add": yt, "ukai_short_watch_minutes": yt}
    assert {r: shown(r, connect, paired) for r in SUBROWS} == want, "paired (the add's default is In Ukai)"
    assert not shown("ukai_auto_record", {}, paired), "Connect off: nothing to record"
    assert not any(shown(r, connect, EVERYTHING | {"ukai_paired"}) for r in SUBROWS), "Ukai's class off: never"
    for add, short in (("ukai", True), ("on", True), ("off", False)):
        assert shown("ukai_short_watch_minutes", {"ukai_youtube_add": add}, paired) is (short and yt), add
        assert shown("ukai_youtube_add", {"ukai_youtube_add": add}, paired) is yt, "the add's own row stays"


def _row_shown(page, row_id):
    view = page.row(row_id)
    return view is not None and not view.isHidden()


def test_on_the_page_the_sub_rows_come_with_the_pairing_and_go_with_forget(qapp, fakes, tmp_path):
    """Through the row's own read (`settings_live._ukai` → `set_ukai_paired`): paired, the four show; *Forget Ukai*,
    they go at once — the row's *not paired* and its ? stay."""
    pairing = up.Pairing(None, where=str(_paired_file(tmp_path)))
    page, shell = _make(fakes, tmp_path, pairing)
    pairing._changed = shell.bridge.ukai_changed
    assert wait_until(lambda: all(_row_shown(page, r) for r in SUBROWS if r != "ukai_auto_record"))   # (Record: with Connect)
    _forget(page).click()
    assert wait_until(lambda: _mark(page).words() == S.UKAI_NOT_PAIRED)
    assert wait_until(lambda: not any(_row_shown(page, r) for r in SUBROWS))
    assert _row_shown(page, "ukai")
    page.close()


def test_not_paired_the_page_shows_ukais_row_alone(qapp, fakes, tmp_path):
    page, _shell = _make(fakes, tmp_path, up.Pairing(None, where=str(tmp_path / "roaming" / up.FILE)))
    assert wait_until(lambda: _mark(page).words() == S.UKAI_NOT_PAIRED)
    QApplication.processEvents()
    assert _row_shown(page, "ukai") and not any(_row_shown(page, r) for r in SUBROWS)
    page.close()
