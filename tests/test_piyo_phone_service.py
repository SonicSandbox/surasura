"""The window's side of the phone (app/piyo_phone/service.py): it listens while the switch is on and at no other time,
and says why when it can't."""
import socket
import time

import pytest

from app import piyo_phone
from app.piyo_phone import link as linking
from app.piyo_phone import server, service


@pytest.fixture
def settings():
    return {"piyo_phone": False}


@pytest.fixture
def phone(tmp_path, settings, monkeypatch):
    monkeypatch.setenv(piyo_phone.PREVIEW, "1")
    monkeypatch.setattr(server, "PORTS", (0,))
    monkeypatch.setattr(server, "local_address", lambda: "192.168.20.100")
    heard = []
    p = service.Phone(lambda: settings, changed=lambda: heard.append(1), host="127.0.0.1",
                      where=str(tmp_path / linking.FILE))
    p.heard = heard
    yield p
    p.close()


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
    assert phone.state() == {"on": False, "port": None, "fault": None, "phones": []}
    assert not (tmp_path / linking.FILE).exists()


def test_the_switch_starts_and_stops_it(phone, settings):
    settings["piyo_phone"] = True
    phone.follow()
    port = phone.state()["port"]
    assert phone.state()["on"] and _open(port) and phone.heard
    phone.follow()                                                  # another setting written: it goes on as it was
    assert phone.state()["port"] == port
    settings["piyo_phone"] = False
    phone.follow()
    assert not phone.state()["on"] and not _open(port)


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
        phone.follow()
        assert phone.state()["on"] is False and phone.state()["fault"]
        with pytest.raises(service.NotNow):
            phone.invitation()
    assert phone.invitation()["text"].startswith("piyo-link:192.168.20.100:")
    assert phone.state()["fault"] is None


def test_an_invitation_is_the_link_to_scan_and_its_time_left(phone, settings):
    settings["piyo_phone"] = True
    phone.follow()
    shown = phone.invitation()
    port, code = shown["text"].split(":")[2].split("/")[:2]
    assert int(port) == phone.state()["port"] and 590 < shown["left"] <= 600
    phone.end_invitation()
    assert phone.link().take(code, "Pixel 9") is None


def test_without_a_network_there_is_no_invitation_and_the_reason_is_said(phone, settings, monkeypatch):
    settings["piyo_phone"] = True
    phone.follow()
    monkeypatch.setattr(server, "local_address", lambda: None)
    with pytest.raises(service.NotNow) as e:
        phone.invitation()
    assert e.value.why == "network"


def test_the_phones_are_listed_and_unlinked(phone, settings):
    settings["piyo_phone"] = True
    phone.follow()
    link = phone.link()
    token = link.take(link.code()["code"], "Pixel 9")
    (one,) = phone.state()["phones"]
    assert one["name"] == "Pixel 9"
    phone.unlink(one["id"])
    assert phone.state()["phones"] == [] and link.phone_of(token) is None


def test_the_last_phone_unlinked_ends_what_it_asked_for(phone, settings, monkeypatch):
    settings["piyo_phone"] = True
    phone.follow()
    stopped, link = [], phone.link()
    for what in ("prepare", "live", "tutor"):
        monkeypatch.setattr(getattr(phone, "_" + what), "stop", lambda what=what: stopped.append(what))
    for name in ("Pixel 9", "Tablet"):
        link.take(link.code()["code"], name)
    first, second = phone.state()["phones"]
    phone.unlink(first["id"])
    assert not stopped                                              # (it may be the other one's)
    phone.unlink(second["id"])
    assert sorted(stopped) == ["live", "prepare", "tutor"]


def test_closed_at_quit_it_never_starts_again(phone, settings):
    settings["piyo_phone"] = True
    phone.follow()
    port = phone.state()["port"]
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
    monkeypatch.setattr(service, "HOST", "127.0.0.1")
    monkeypatch.setattr(linking, "path", lambda: str(tmp_path / linking.FILE))
    store = SettingsService()
    window = SimpleNamespace(services=SimpleNamespace(settings=store), bridge=SimpleNamespace(tell_phone=lambda: None))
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


def test_packs_being_made_stop_with_their_switch_and_at_quit(phone, settings, monkeypatch):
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
    phone.link().take(phone.link().code()["code"], "Pixel 9")
    assert _changed(phone, monkeypatch, answer) == ["2026-11-24", "2026-11-26"]
    monkeypatch.setattr(phone._prepare, "running", lambda: True)
    assert _changed(phone, monkeypatch, answer) == []                           # packs are being made: not now
    monkeypatch.setattr(phone._prepare, "running", lambda: False)
    settings["piyo_phone_claude"] = False
    assert _changed(phone, monkeypatch, answer) == []


def test_a_queue_that_cannot_be_read_calls_no_day_changed(phone, settings, monkeypatch):
    settings.update(piyo_phone=True, piyo_phone_claude=True)
    phone.follow()
    phone.link().take(phone.link().code()["code"], "Pixel 9")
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
