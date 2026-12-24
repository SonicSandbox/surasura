"""The window's side of the phone (app/piyo_phone/service.py): it listens while the switch is on and at no other time,
and says why when it can't."""
import socket
import threading
import time

import pytest

from app import piyo_phone
from app.piyo_phone import link as linking
from app.piyo_phone import network, server, service
from tests.piyo_phone_net import CAFE, HOME, on_loopback  # noqa: F401 (the autouse guard)


@pytest.fixture
def settings():
    return {"piyo_phone": False}


@pytest.fixture
def phone(tmp_path, settings, monkeypatch):
    monkeypatch.setenv(piyo_phone.PREVIEW, "1")
    monkeypatch.setattr(server, "PORTS", (0,))
    heard = []
    p = service.Phone(lambda: settings, changed=lambda: heard.append(1), where=str(tmp_path / linking.FILE))
    p.heard = heard
    yield p
    p.close()


@pytest.fixture
def linked(phone, settings):
    """The switch on and a phone linked at home -> (the phone's token, the port)."""
    settings["piyo_phone"] = True
    code = phone.invitation()["text"].split("/")[1]
    token = phone.link().take(code, "Pixel 9", HOME.id)
    phone.end_invitation()
    return token, phone.state()["port"]


def _open(port):
    try:
        socket.create_connection(("127.0.0.1", port), timeout=1).close()
        return True
    except OSError:
        return False


def wait_for(test, seconds=10):
    end = time.monotonic() + seconds
    while not test() and time.monotonic() < end:
        time.sleep(0.02)
    return test()


def test_nothing_listens_and_nothing_is_written_while_it_is_off(phone, tmp_path):
    phone.follow()
    assert phone.state() == {"on": False, "port": None, "fault": None, "away": False, "phones": []}
    assert not (tmp_path / linking.FILE).exists()
    with pytest.raises(service.NotNow) as e:
        phone.invitation()
    assert e.value.why == "off" and not phone.state()["on"]


def test_the_switch_alone_opens_nothing_and_never_asks_for_the_network(phone, settings, monkeypatch, tmp_path):
    """No phone could call: no port, no key on the disk, and so no question from Windows' firewall yet."""
    monkeypatch.setattr(network, "networks", lambda *_a: pytest.fail("asked"))
    settings["piyo_phone"] = True
    phone.follow()
    assert not phone.state()["on"] and phone._watcher is None and not (tmp_path / linking.FILE).exists()


def test_it_listens_while_the_card_is_open_and_goes_with_it_when_no_phone_was_linked(phone, settings):
    settings["piyo_phone"] = True
    port = int(phone.invitation()["text"].split(":")[2].split("/")[0])
    assert phone.state()["on"] and _open(port)
    phone.end_invitation()
    assert not phone.state()["on"] and not _open(port)


def test_with_a_phone_linked_it_follows_the_switch(phone, settings, linked):
    _token, port = linked
    assert phone.state()["on"] and _open(port) and phone.heard
    phone.follow()                                                  # another setting written: it goes on as it was
    assert phone.state()["port"] == port
    settings["piyo_phone"] = False
    phone.follow()
    assert not phone.state()["on"] and not _open(port)
    settings["piyo_phone"] = True
    phone.follow()
    assert phone.state()["port"] == port and _open(port)            # (the port the phone knows)


def test_in_a_chinese_library_where_its_switch_is_out_of_sight_it_is_off(phone, settings, linked):
    settings["target_language"] = "zh"
    phone.follow()
    assert not phone.state()["on"] and not _open(linked[1])
    settings["target_language"] = "ja"
    phone.follow()
    assert phone.state()["on"]


def test_at_a_cafe_it_closes_and_at_home_it_opens_again(phone, linked, on_loopback):
    on_loopback[:] = [CAFE]                                         # (the same address: only the router tells)
    phone.follow()
    state = phone.state()
    assert not state["on"] and state["away"] and len(state["phones"]) == 1 and not _open(linked[1])
    on_loopback[:] = []
    phone.follow()
    assert phone.state()["away"]
    on_loopback[:] = [HOME]
    phone.follow()
    assert phone.state()["on"] and not phone.state()["away"] and _open(linked[1])


def test_the_first_call_at_a_cafe_is_refused_before_any_look_and_closes_it(phone, linked, on_loopback):
    """Between two looks the laptop was carried: the call itself finds out."""
    on_loopback[:] = [CAFE]
    with socket.create_connection(("127.0.0.1", linked[1]), timeout=5) as c:
        try:
            assert c.recv(1) == b""
        except ConnectionResetError:
            pass
    assert wait_for(lambda: not phone.state()["on"])


def test_it_looks_at_the_network_again_by_itself(phone, settings, monkeypatch, on_loopback):
    monkeypatch.setattr(service, "WATCH_S", 0.05)
    settings["piyo_phone"] = True
    phone.link().take(phone.link().code()["code"], "Pixel 9", HOME.id)
    phone.follow()
    on_loopback[:] = [CAFE]
    assert wait_for(lambda: not phone.state()["on"])
    on_loopback[:] = [HOME]
    assert wait_for(lambda: phone.state()["on"])
    phone.unlink(phone.state()["phones"][0]["id"])
    assert wait_for(lambda: phone._watcher is None)                 # (nobody may call: nothing is looked at)


def test_one_look_that_fails_never_ends_the_looking(phone, linked, monkeypatch, on_loopback):
    """Else the listener would stay open at the next cafe, or closed at home, until the switch is pressed."""
    monkeypatch.setattr(service, "WATCH_S", 0.05)
    real, failed = network.networks, []

    def once(address=None):
        if not failed:
            failed.append(1)
            raise OSError("held for a moment")
        return real(address)
    phone._watcher = None                       # (the one the link started waits the long time)
    monkeypatch.setattr(network, "networks", once)
    phone._watcher = threading.Thread(target=phone._watch, daemon=True)
    phone._watcher.surasura_dispatch = 0
    phone._watcher.start()
    assert wait_for(lambda: failed)
    on_loopback[:] = [CAFE]
    assert wait_for(lambda: not phone.state()["on"])


def test_a_code_that_could_not_be_made_leaves_no_port_open(phone, settings, monkeypatch):
    settings["piyo_phone"] = True
    monkeypatch.setattr(linking.Link, "code", lambda _self: (_ for _ in ()).throw(OSError("full")))
    with pytest.raises(OSError):
        phone.invitation()
    assert not phone.state()["on"]


def test_a_phone_linked_elsewhere_too_is_heard_only_where_each_was_linked(phone, linked, on_loopback):
    on_loopback[:] = [CAFE]
    code = phone.invitation()["text"].split("/")[1]
    second = phone.link().take(code, "Tablet", phone._server.network.id)
    phone.end_invitation()
    assert phone.state()["on"] and phone._server.network == CAFE
    assert phone.link().phone_of(second, CAFE.id) and phone.link().phone_of(linked[0], CAFE.id) is None


def test_the_quit_never_waits_for_a_look_at_the_network(phone, linked, settings, monkeypatch):
    """A router that is gone keeps the question open for seconds; the window's thread closes the listener at once."""
    asked, answer = threading.Event(), threading.Event()

    def slow(address=None):
        asked.set()
        answer.wait(10)
        return [HOME]
    monkeypatch.setattr(network, "networks", slow)
    phone.follow_soon()
    try:
        assert asked.wait(5)
        began = time.monotonic()
        phone.close()
        assert time.monotonic() - began < 2 and not _open(linked[1])
    finally:
        answer.set()
    assert wait_for(lambda: not phone._following.locked()) and not phone.state()["on"]


def test_a_surasura_that_has_no_phone_never_listens(phone, settings, monkeypatch):
    settings["piyo_phone"] = True
    monkeypatch.delenv(piyo_phone.PREVIEW)
    phone.follow()
    assert phone.state()["on"] is False


def test_a_taken_port_is_said_and_tried_again_when_a_code_is_asked_for(phone, settings, monkeypatch):
    settings["piyo_phone"] = True
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        monkeypatch.setattr(server, "PORTS", (other.getsockname()[1],))
        with pytest.raises(service.NotNow) as e:
            phone.invitation()
        assert e.value.why == "fault" and phone.state()["on"] is False and phone.state()["fault"]
    assert phone.invitation()["text"].startswith("piyo-link:127.0.0.1:")
    assert phone.state()["fault"] is None


def test_an_invitation_is_the_link_to_scan_and_its_time_left(phone, settings):
    settings["piyo_phone"] = True
    shown = phone.invitation()
    port, code = shown["text"].split(":")[2].split("/")[:2]
    assert int(port) == phone.state()["port"] and 590 < shown["left"] <= 600
    phone.end_invitation()
    assert phone.link().take(code, "Pixel 9", HOME.id) is None


def test_without_a_network_there_is_no_invitation_and_the_reason_is_said(phone, settings, on_loopback):
    settings["piyo_phone"] = True
    on_loopback[:] = []
    with pytest.raises(service.NotNow) as e:
        phone.invitation()
    assert e.value.why == "network"


def test_the_last_phone_unlinked_closes_it(phone, linked):
    token, port = linked
    (one,) = phone.state()["phones"]
    assert one["name"] == "Pixel 9"
    phone.unlink(one["id"])
    assert phone.state()["phones"] == [] and phone.link().phone_of(token, HOME.id) is None
    assert not phone.state()["on"] and not _open(port)


def test_the_last_phone_unlinked_ends_what_it_asked_for(phone, linked, settings, monkeypatch):
    settings["piyo_phone_claude"] = True
    stopped, link = [], phone.link()
    for what in ("prepare", "live", "tutor"):
        monkeypatch.setattr(getattr(phone, "_" + what), "stop", lambda what=what: stopped.append(what))
    link.take(link.code()["code"], "Tablet", HOME.id)
    first, second = phone.state()["phones"]
    phone.unlink(first["id"])
    assert not stopped                                              # (it may be the other one's)
    phone.unlink(second["id"])
    assert set(stopped) == {"live", "prepare", "tutor"}


def test_closed_at_quit_it_never_starts_again(phone, linked):
    port = linked[1]
    phone.close()
    phone.follow()
    assert not _open(port) and phone.state()["on"] is False


def test_the_window_follows_the_switch_with_its_own_settings_service(tmp_path, monkeypatch):
    """`shell.start_phone` and `stop_phone`, on the real settings service: nothing listens at the start, the switch
    written starts it, written off stops it, and the quit does."""
    from types import SimpleNamespace

    pytest.importorskip("PyQt6")
    from app.qt import shell
    from app.services.settings import SettingsService

    monkeypatch.setenv(piyo_phone.PREVIEW, "1")
    monkeypatch.setattr(server, "PORTS", (0,))
    monkeypatch.setattr(linking, "path", lambda: str(tmp_path / linking.FILE))
    store = SettingsService()
    window = SimpleNamespace(services=SimpleNamespace(settings=store), bridge=SimpleNamespace(tell_phone=lambda: None))
    link = linking.Link()                       # (a phone linked in an earlier run)
    link.take(link.code()["code"], "Pixel 9", HOME.id)
    phone = shell.start_phone(window)
    assert phone is window.piyo_phone and not phone.state()["on"]
    store.set({"piyo_phone": True})
    assert wait_for(lambda: phone.state()["on"])
    port = phone.state()["port"]
    store.set({"piyo_phone": False})
    assert wait_for(lambda: not _open(port))
    store.set({"piyo_phone": True})
    assert wait_for(lambda: phone.state()["on"])
    port = phone.state()["port"]
    from app import practice_rounds
    assert practice_rounds.keeps(store.get())   # (what the listener hands the import: a frozen dict)
    shell.stop_phone(window)
    assert not _open(port)


def test_a_window_without_the_phone_keeps_none(monkeypatch):
    from types import SimpleNamespace

    pytest.importorskip("PyQt6")
    from app.qt import shell
    monkeypatch.delenv(piyo_phone.PREVIEW, raising=False)
    window = SimpleNamespace(piyo_phone=None)   # (nothing of it is touched)
    assert shell.start_phone(window) is None and window.piyo_phone is None
    shell.stop_phone(window)


def test_packs_being_made_stop_with_their_switch_and_at_quit(phone, linked, settings, monkeypatch):
    did = []
    monkeypatch.setattr(phone._prepare, "stop", lambda: did.append("stop"))
    monkeypatch.setattr(phone._prepare, "close", lambda: did.append("close"))
    settings.update(piyo_phone=True, piyo_phone_claude=True)
    phone.follow()
    assert did == [] and phone._server.prepare is phone._prepare
    settings["piyo_phone_claude"] = False
    phone.follow()
    assert did == ["stop"] and phone.state()["on"]
    phone.close()
    assert did == ["stop", "close"]


def _changed(phone, monkeypatch, answer):
    monkeypatch.setattr(service.days, "standing", lambda _settings: answer)
    return phone.changed_days()


def _day(when, moved=(), new=()):
    return {"date": when, "pack": f"{when}-day", "stay": ["本"], "moved": list(moved), "new": list(new)}


def test_the_days_a_new_order_changed_are_said_only_to_a_learner_who_can_have_them_made_again(
        phone, settings, monkeypatch):
    answer = {"checked": True, "days": [_day("2026-11-24", moved=["猫"]), _day("2026-11-25"),
                                        _day("2026-11-26", new=["犬"])]}
    assert _changed(phone, monkeypatch, answer) == []                           # the phone is off
    settings.update(piyo_phone=True, piyo_phone_claude=True)
    phone.follow()
    assert _changed(phone, monkeypatch, answer) == []                           # no phone is linked
    phone.link().take(phone.link().code()["code"], "Pixel 9", HOME.id)
    assert _changed(phone, monkeypatch, answer) == ["2026-11-24", "2026-11-26"]
    monkeypatch.setattr(phone._prepare, "running", lambda: True)
    assert _changed(phone, monkeypatch, answer) == []                           # packs are being made: not now
    monkeypatch.setattr(phone._prepare, "running", lambda: False)
    settings["piyo_phone_claude"] = False
    assert _changed(phone, monkeypatch, answer) == []


def test_a_queue_that_cannot_be_read_calls_no_day_changed(phone, settings, monkeypatch):
    settings.update(piyo_phone=True, piyo_phone_claude=True)
    phone.follow()
    phone.link().take(phone.link().code()["code"], "Pixel 9", HOME.id)
    assert _changed(phone, monkeypatch, {"checked": False, "why": "Open Anki.",
                                         "days": [{"date": "2026-11-24", "pack": "x"}]}) == []


def test_days_made_again_from_the_window_are_the_phones_own_job(phone, monkeypatch):
    asked = []
    monkeypatch.setattr(phone._prepare, "start_dates", lambda dates: asked.append(dates) or "ab12")
    phone.make_again(["2026-11-24"])
    assert asked == [["2026-11-24"]]
    monkeypatch.setattr(phone._prepare, "start_dates", lambda dates: None)
    with pytest.raises(ValueError, match="already making"):
        phone.make_again(["2026-11-24"])
