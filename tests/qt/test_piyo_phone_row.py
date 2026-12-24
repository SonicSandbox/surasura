"""Piyo on the phone in Settings (its switch, *Linked phones* and *Link a phone*'s card). What a wrong answer would
cost: a row for a thing this Surasura hasn't, a code that works after the card is closed, or an *Unlink* that leaves
the phone able to call."""
from types import SimpleNamespace

import pytest
from PyQt6.QtCore import Qt
from PyQt6.QtTest import QTest

from app import piyo_phone
from app.piyo_phone import link as linking
from app.piyo_phone import qr, server, service
from app.qt import settings_page as sp
from app.qt import settings_strings as S
from app.qt.bridge import Bridge
from tests.piyo_phone_net import CAFE, HOME, on_loopback  # noqa: F401 (the autouse guard)
from tests.qt.conftest import wait_until
from tests.qt.test_settings_live import Shell, Status, Updates, fakes  # noqa: F401 (the fixture)
from tests.qt.test_settings_page import EVERYTHING, Recorder, _no_direct_save  # noqa: F401 (the autouse guard)

HERE = EVERYTHING | {"piyo_phone_on"}


@pytest.fixture
def made(qapp, fakes, tmp_path, monkeypatch):
    """The page on a shell with a real phone service (127.0.0.1, any port), its switch on."""
    monkeypatch.setenv(piyo_phone.PREVIEW, "1")
    monkeypatch.setattr(server, "PORTS", (0,))
    open_ = []

    def make(on=True, found=HERE):
        store = Recorder({"target_language": "ja", "piyo_phone": on})
        services = SimpleNamespace(settings=store, status=Status(), automation=None)
        services.updates = Updates(store)
        shell = Shell(services)
        shell.bridge = Bridge()
        shell.piyo_phone = service.Phone(lambda: {"piyo_phone": on}, changed=shell.bridge.tell_phone,
                                         where=str(tmp_path / linking.FILE))
        shell.piyo_phone.follow()
        page = sp.SettingsPage(shell, "ja", found=found)
        page.resize(1100, 900)
        page.show()
        open_.append((page, shell))
        assert wait_until(lambda: page.built, 20)
        return page, shell.piyo_phone
    yield make
    for page, shell in open_:
        if page.live.phone_card is not None:
            page.live.phone_card.close()
        page.close()
        shell.piyo_phone.close()


def _words(page):
    return page.live.parts["piyo_phone_link"]["mark"].words()


def _card(page):
    page.live.parts["piyo_phone_link"]["link"].click()
    assert wait_until(lambda: page.live.phone_card is not None and page.live.phone_card.text.text())
    return page.live.phone_card


def test_a_surasura_without_the_phone_shows_neither_row(made):
    page, _phone = made(on=False, found=EVERYTHING)
    assert page.row("piyo_phone").isHidden() and page.row("piyo_phone_link").isHidden()


def test_the_page_finds_the_phone_only_where_it_is(monkeypatch):
    monkeypatch.delenv(piyo_phone.PREVIEW, raising=False)
    assert sp._phone_on() == set()
    monkeypatch.setenv(piyo_phone.PREVIEW, "1")
    assert sp._phone_on() == {"piyo_phone_on"}


def test_a_chinese_library_shows_neither_row(made):
    from app.qt import settings_catalog as catalog
    rows = {r.id: r for r in catalog.ROWS if r.id in ("piyo_phone", "piyo_phone_link")}
    assert len(rows) == 2
    for row in rows.values():
        assert row.when({"piyo_phone": True}, "ja", HERE) and not row.when({"piyo_phone": True}, "zh", HERE)


def test_on_another_wifi_the_row_says_so(made, on_loopback):
    page, phone = made()
    phone.link().take(phone.link().code()["code"], "Pixel 9", HOME.id)
    on_loopback[:] = [CAFE]
    phone.follow()
    page.live._read_phone()
    assert wait_until(lambda: _words(page) == S.PHONE_AWAY.format(linked=S.PHONE_ONE))


def test_the_phones_show_under_the_switch_only_while_it_is_on(made):
    page, _phone = made(on=False)
    assert not page.row("piyo_phone").isHidden() and page.row("piyo_phone_link").isHidden()
    page, _phone = made(on=True)
    assert not page.row("piyo_phone_link").isHidden()
    assert wait_until(lambda: _words(page) == S.PHONE_NONE)


def test_making_packs_is_a_switch_of_its_own_off_until_it_is_turned_on(made):
    from app.settings_manager import DEFAULT_SETTINGS
    assert DEFAULT_SETTINGS["piyo_phone_claude"] is False
    page, _phone = made(on=False)
    assert page.row("piyo_phone_claude").isHidden()
    page, _phone = made(on=True)
    assert not page.row("piyo_phone_claude").isHidden()


def test_the_card_shows_the_link_as_a_code_and_as_text(made):
    page, _phone = made()
    card = _card(page)
    text = card.text.text()
    assert text.startswith("piyo-link:127.0.0.1:") and card.qr.rows == qr.matrix(text)
    assert card.clock.text().startswith("New code in ")


def test_a_phone_linked_closes_the_card_and_is_named(made):
    page, phone = made()
    card = _card(page)
    assert phone.link().take(card.text.text().split("/")[1], "Pixel 9", HOME.id)
    assert wait_until(lambda: page.live.phone_card is None)
    assert page.live.said[-1] == "Pixel 9 is linked"
    assert wait_until(lambda: _words(page) == S.PHONE_ONE)
    card = _card(page)                                  # opened again: the phone is there to unlink
    assert len(card.unlinks) == 1


def test_a_card_is_raised_over_its_shadow_once_both_show(made):
    """Windows stacks a window shown first on top, and Qt's raise does nothing for a child that is last already: a card
    put last before it shows stays under its own shadow, which takes its clicks (*Unlink*, *Done*)."""
    page, _phone = made()
    from app.qt.phone_card import PhoneCard
    last = []

    class Seen(PhoneCard):
        def showEvent(self, event):
            last.append(self.parentWidget().children()[-1] is self)
            super().showEvent(event)
    card = Seen(page.window(), lambda: None, lambda *_a: None)
    card.open()
    assert wait_until(card.isVisible)
    assert last == [False] and page.window().children()[-1] is card
    card.close()


def test_the_code_dies_with_the_card(made):
    page, phone = made()
    card = _card(page)
    code = card.text.text().split("/")[1]
    QTest.keyClick(card, Qt.Key.Key_Escape)
    assert wait_until(lambda: page.live.phone_card is None)
    assert wait_until(lambda: phone.link()._code is None)
    assert phone.link().take(code, "x", HOME.id) is None


def test_unlink_puts_the_phone_out(made):
    page, phone = made()
    token = phone.link().take(phone.link().code()["code"], "Pixel 9", HOME.id)
    card = _card(page)
    (button,) = card.unlinks.values()
    assert "Pixel 9" in button.toolTip()
    button.click()
    assert wait_until(lambda: not card.unlinks)
    assert phone.link().phone_of(token, HOME.id) is None


def test_a_code_that_ran_out_is_replaced_by_itself(made):
    page, phone = made()
    card = _card(page)
    before = card.text.text()
    phone.link()._code["until"] = 0
    card.left = 1
    card._second()
    assert wait_until(lambda: card.text.text() != before) and card.left > 500


def test_without_a_network_it_says_so_and_opens_no_card(made, on_loopback):
    page, _phone = made()
    on_loopback[:] = []
    page.live.parts["piyo_phone_link"]["link"].click()
    assert wait_until(lambda: S.PHONE_NO_NETWORK in page.live.said)
    assert page.live.phone_card is None


def test_every_control_on_the_card_has_a_tooltip(made):
    page, phone = made()
    phone.link().take(phone.link().code()["code"], "Pixel 9", HOME.id)
    card = _card(page)
    assert card.done.toolTip() and card.text.toolTip() and all(b.toolTip() for b in card.unlinks.values())


def test_the_card_stays_inside_a_small_window(made):
    page, _phone = made()
    page.resize(700, 480)
    card = _card(page)
    assert page.window().rect().contains(card.geometry())
