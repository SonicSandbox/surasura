"""Linking a phone (app/piyo_phone/link.py): the certificate the phone pins, the code that pairs it, and the phones
that may call. A wrong answer here lets a stranger on the network in, or locks the learner's own phone out."""
import base64
import hashlib
import json
import os
import re
import ssl

import pytest

from app import path_utils
from app.piyo_phone import link as linking
from app.report import is_secret


class Clock:
    now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def link(tmp_path, clock):
    return linking.Link(where=str(tmp_path / linking.FILE), clock=clock)


def _again(link, clock):
    return linking.Link(where=link.where, clock=clock)


def test_the_pin_is_the_certificates_and_stays_the_same_after_a_restart(link, clock):
    der = ssl.PEM_cert_to_DER_cert(link.certificate())
    pin = base64.b32encode(hashlib.sha256(der).digest()).decode()[:16]
    assert link.certificate_pin() == pin and _again(link, clock).certificate_pin() == pin
    assert link.tls_context().minimum_version == ssl.TLSVersion.TLSv1_2


def test_the_link_reads_as_the_app_expects_it():
    text = linking.link_text("192.168.20.100", 47652, "K7Q2X6MFAB", "QA3CFZD2JE6BT7QW")
    assert text == "piyo-link:192.168.20.100:47652/K7Q2X6MFAB/QA3CFZD2JE6BT7QW"


def test_the_right_code_links_the_phone_once(link, clock):
    code = link.code()["code"]
    assert re.fullmatch(r"[A-Z2-7]{10}", code)
    token = link.take(code.lower(), "Pixel 9")
    assert link.phone_of(token)["name"] == "Pixel 9"
    assert link.take(code, "someone else") is None
    assert _again(link, clock).phone_of(token)["name"] == "Pixel 9"


def test_no_code_is_open_until_the_learner_asks_for_one_or_after_the_card_closed(link):
    assert link.take("", "x") is None and link.take("AAAAAAAAAA", "x") is None
    code = link.code()["code"]
    link.close_code()
    assert link.take(code, "x") is None


def test_a_code_lasts_ten_minutes_then_the_card_gets_another(link, clock):
    code = link.code()["code"]
    clock.now += 599
    assert link.code()["code"] == code and link.code()["left"] == 1
    clock.now += 2
    assert link.take(code, "x") is None
    assert link.code()["code"] != code


def test_five_wrong_codes_spend_the_right_one(link):
    code = link.code()["code"]
    wrong = "A" * 10 if code != "A" * 10 else "B" * 10
    for _ in range(5):
        assert link.take(wrong, "x") is None
    assert link.take(code, "x") is None
    assert link.code()["code"] != code


@pytest.mark.parametrize("given", [None, 7, "", "あ" * 10, ["K7Q2X6MFAB"]])
def test_a_code_that_is_not_text_is_only_wrong(link, given):
    link.code()
    assert link.take(given, "x") is None


def test_an_unlinked_phone_is_out_at_once_and_after_a_restart(link, clock):
    first = link.take(link.code()["code"], "Pixel 9")
    second = link.take(link.code()["code"], "Pixel 9")
    gone = link.phone_of(first)["id"]
    link.unlink(gone)
    for each in (link, _again(link, clock)):
        assert each.phone_of(first) is None and each.phone_of(second)
    assert [p["id"] for p in link.phones()] == [link.phone_of(second)["id"]]


def test_neither_a_token_nor_a_key_leaves_the_file(link):
    token = link.take(link.code()["code"], "Pixel 9")
    kept = open(link.where, encoding="utf-8").read()
    assert token not in kept
    assert set(link.phones()[0]) == {"id", "name", "linked"}
    assert is_secret(linking.FILE)


def test_the_file_is_one_start_over_keeps():
    assert any(name.startswith(linking.FILE) and rule == path_utils.STAYS
               for _where, name, _role, rule, _again in path_utils.PARTS)


@pytest.mark.parametrize("name,shown", [("  Pixel\n9 ", "Pixel 9"), ("x" * 200, "x" * 40), (None, "Phone"), ("", "Phone")])
def test_a_phones_name_is_short_and_on_one_line(link, name, shown):
    link.take(link.code()["code"], name)
    assert link.phones()[0]["name"] == shown


@pytest.mark.parametrize("token", [None, "", "x", "é", 7])
def test_no_token_or_a_strange_one_is_no_phone(link, token):
    link.take(link.code()["code"], "Pixel 9")
    assert link.phone_of(token) is None


@pytest.mark.parametrize("broken", ["", "{", "[]", '{"certificate": "x", "key": "y", "phones": 3}'])
def test_a_broken_file_is_set_aside_and_a_new_link_made(link, clock, broken):
    link.take(link.code()["code"], "Pixel 9")
    open(link.where, "w", encoding="utf-8").write(broken)
    again = _again(link, clock)
    assert again.phones() == [] and again.certificate_pin()
    assert [f for f in os.listdir(os.path.dirname(link.where)) if ".broken" in f]


def test_a_phone_that_could_not_be_kept_is_not_linked(link, monkeypatch):
    code = link.code()["code"]
    link.certificate_pin()
    monkeypatch.setattr(linking.os, "replace", lambda *_a: (_ for _ in ()).throw(OSError("full")))
    with pytest.raises(OSError):
        link.take(code, "Pixel 9")
    assert link.phones() == []


def test_the_port_is_remembered(link, clock):
    assert link.port() is None
    link.keep_port(47653)
    assert _again(link, clock).port() == 47653
    assert json.load(open(link.where, encoding="utf-8"))["port"] == 47653


def test_the_window_hears_when_a_phone_is_linked_or_unlinked(tmp_path, clock):
    heard = []
    link = linking.Link(where=str(tmp_path / "k.json"), clock=clock, changed=lambda: heard.append(1))
    link.take(link.code()["code"], "Pixel 9")
    link.unlink(link.phones()[0]["id"])
    assert len(heard) == 2


def test_the_card_hears_that_its_code_is_spent(tmp_path, clock):
    heard = []
    link = linking.Link(where=str(tmp_path / "k.json"), clock=clock, changed=lambda: heard.append(1))
    code = link.code()["code"]
    for _ in range(5):
        link.take("A" * 10 if code != "A" * 10 else "B" * 10, "x")
    assert heard == [1]
