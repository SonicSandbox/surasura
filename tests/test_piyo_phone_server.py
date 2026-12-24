"""The listener a linked phone calls (app/piyo_phone/server.py), over real TLS on 127.0.0.1 only. What a wrong answer
would cost: a stranger on the network reading or writing the learner's practice, one silent caller shutting the others
out, or a phone told its rounds are safe when they aren't."""
import hashlib
import http.client
import ipaddress
import json
import os
import socket
import ssl
import threading
import time
from datetime import date

import pytest

from app import practice_rounds as pr
from app.piyo_phone import Refused
from app.piyo_phone import link as linking
from app.piyo_phone import days, packs, server
from tests.piyo_phone_net import CAFE, HOME, on_loopback  # noqa: F401 (the autouse guard)
from tests.test_piyo_phone_packs import _pack
from tests.test_piyo_phone_results import _file, _keep, _played


@pytest.fixture
def link(tmp_path):
    return linking.Link(where=str(tmp_path / linking.FILE))


@pytest.fixture
def pc(link):
    said = []
    s = server.Server(link, HOME, ports=(0,), on_call=said.append)
    s.said = said
    s.start()
    yield s
    s.stop()


@pytest.fixture
def token(link):
    return link.take(link.code()["code"], "Pixel 9", HOME.id)


def _connect(pc, link):
    """As the phone does: any certificate, then its pin, by itself."""
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    c = http.client.HTTPSConnection("127.0.0.1", pc.port, context=context, timeout=10)
    c.connect()
    seen = linking._b32(hashlib.sha256(c.sock.getpeercert(binary_form=True)).digest())[:16]
    assert seen == link.certificate_pin()
    return c


def _call(pc, link, method, path, token=None, body=None):
    c = _connect(pc, link)
    try:
        if body is not None and not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        c.request(method, path, body, {"Authorization": f"Bearer {token}"} if token else {})
        answer = c.getresponse()
        data = answer.read()
    finally:
        c.close()
    if answer.headers.get("Content-Type", "").startswith("application/json"):
        data = json.loads(data.decode("utf-8"))
    return answer.status, data


def test_a_phone_links_sends_its_rounds_and_fetches_a_pack(pc, link, monkeypatch):
    monkeypatch.setattr(days, "anki_day", lambda _now: date(2026, 11, 29))
    _pack("2026-11-21-day.piyo", date="2026-11-21")                 # (over a week old: the phone has dropped it)
    round_id, pack = _keep(), _pack("2026-11-22-day.piyo", date="2026-11-22")
    status, answer = _call(pc, link, "POST", "/v0/pair", body={"code": link.code()["code"], "phone": "Pixel 9"})
    assert status == 200 and answer["pc"] == socket.gethostname()
    token = answer["token"]
    assert _call(pc, link, "POST", "/v0/results", token, _file(_played(round_id))) == (
        200, {"received": ["phone-0b8e3b1e-0001"]})
    assert len(pr.load("ja", round_id)["results"]) == 3
    status, listed = _call(pc, link, "GET", "/v0/packs", token)
    data = open(pack, "rb").read()
    assert listed == [{"id": "2026-11-22-day", "date": "2026-11-22", "size": len(data),
                       "sha256": hashlib.sha256(data).hexdigest()}]
    assert _call(pc, link, "GET", "/v0/pack", token)[1]["id"] == "2026-11-22-day"
    assert _call(pc, link, "GET", "/v0/pack/2026-11-22-day", token) == (200, data)


def test_no_packs_is_an_empty_list_and_no_newest_one(pc, link, token):
    assert _call(pc, link, "GET", "/v0/packs", token) == (200, [])
    assert _call(pc, link, "GET", "/v0/pack", token)[0] == 204


@pytest.mark.parametrize("method,path", [("GET", "/v0/packs"), ("GET", "/v0/pack"), ("GET", "/v0/pack/x"),
                                         ("POST", "/v0/results"), ("POST", "/v0/live"), ("GET", "/")])
def test_a_stranger_gets_nothing_not_even_which_paths_there_are(pc, link, token, method, path):
    body = b"{}" if method == "POST" else None
    assert _call(pc, link, method, path, None, body)[0] == 401
    assert _call(pc, link, method, path, token + "x", body)[0] == 401


def test_an_unlinked_phone_sending_all_its_rounds_hears_that_it_is_unlinked(pc, link, token):
    """Not a broken connection, which the app would call a network fault."""
    link.unlink(link.phones()[0]["id"])
    assert _call(pc, link, "POST", "/v0/results", token, b"x" * 3_000_000)[0] == 401


@pytest.mark.parametrize("method,path", [("POST", "/v0/prepare"), ("GET", "/v0/prepare/preview?days=3"),
                                         ("POST", "/v0/live"), ("POST", "/v0/live/ab/end"), ("GET", "/v0/live/audio/l1.mp3"),
                                         ("POST", "/v0/tutor"), ("GET", "/v0/pack/unknown"),
                                         ("GET", "/v0/pack/..%2f..%2fsettings"), ("GET", "/v0/pack/../../x")])
def test_what_this_surasura_cannot_do_yet_answers_404(pc, link, token, method, path):
    assert _call(pc, link, method, path, token, b"{}" if method == "POST" else None)[0] == 404


@pytest.mark.parametrize("body", [b"", b"not json", b"[]", b'{"format": "other", "rounds": []}', b"\xff\xfe{}",
                                  b"[" * 200_000], ids=["empty", "text", "list", "other", "bytes", "deep"])
def test_a_body_that_is_not_a_results_file_is_400(pc, link, token, body):
    assert _call(pc, link, "POST", "/v0/results", token, body)[0] == 400


def test_a_round_that_was_not_taken_is_said_with_why(pc, link, token):
    bad = dict(_played(_keep()), id="phone-2", started="never")
    status, told = _call(pc, link, "POST", "/v0/results", token, _file(_played(_keep()), bad))
    assert status == 200 and told["received"] == ["phone-0b8e3b1e-0001"]
    assert told["problems"] == ["phone-2: it doesn't say when it was played."]


def test_a_wrong_code_is_403_and_the_sixth_try_with_the_right_one_too(pc, link):
    code = link.code()["code"]
    for _ in range(5):
        assert _call(pc, link, "POST", "/v0/pair", body={"code": "AAAAAAAAAA", "phone": "x"})[0] == 403
    assert _call(pc, link, "POST", "/v0/pair", body={"code": code, "phone": "x"})[0] == 403
    assert link.phones() == []


def test_a_file_past_the_cap_is_refused(pc, link, token, monkeypatch):
    monkeypatch.setattr(server, "RESULTS_MOST", 1000)
    assert _call(pc, link, "POST", "/v0/results", token, b"x" * 2000)[0] == 413


def test_with_rounds_not_kept_the_phone_is_not_told_they_are_safe(link, token):
    s = server.Server(link, HOME, ports=(0,), settings=lambda: {"practice_keep_rounds": False}).start()
    try:
        assert _call(s, link, "POST", "/v0/results", token, _file(_played(_keep()))) == (200, {
            "received": [], "problems": ["Surasura isn't keeping practice rounds, so none was saved."]})
    finally:
        s.stop()


def test_silent_callers_never_hold_up_the_phone(pc, link, token):
    silent = [socket.create_connection(("127.0.0.1", pc.port)) for _ in range(5)]
    try:
        began = time.monotonic()
        assert _call(pc, link, "GET", "/v0/packs", token)[0] == 200
        assert time.monotonic() - began < 3
    finally:
        for s in silent:
            s.close()


def test_a_silent_caller_is_let_go(link, monkeypatch):
    monkeypatch.setattr(server, "QUIET_S", 0.3)
    s = server.Server(link, HOME, ports=(0,)).start()
    try:
        with socket.create_connection(("127.0.0.1", s.port), timeout=5) as c:
            try:
                assert c.recv(1) == b""
            except ConnectionResetError:
                pass
    finally:
        s.stop()


def test_a_caller_past_the_most_at_once_is_hung_up_on_and_a_place_comes_free(pc, link, token, monkeypatch):
    monkeypatch.setattr(server, "CALLS_MOST", 1)
    with socket.create_connection(("127.0.0.1", pc.port)):
        time.sleep(0.2)
        with pytest.raises((OSError, http.client.HTTPException)):
            _call(pc, link, "GET", "/v0/packs", token)
    for _ in range(50):
        try:
            assert _call(pc, link, "GET", "/v0/packs", token)[0] == 200
            break
        except OSError:
            time.sleep(0.05)
    else:
        pytest.fail("no place came free")


def _shut_out(s, link):
    with pytest.raises(OSError):                        # (hung up on: no TLS, no certificate, no word)
        _connect(s, link).close()


def test_a_caller_from_outside_the_network_is_hung_up_on_before_anything_is_said(link, token):
    """A private address isn't enough: another network's is refused as the internet's is."""
    elsewhere = HOME._replace(subnet=ipaddress.ip_network("192.168.1.0/24"))
    s = server.Server(link, elsewhere, ports=(0,)).start()
    try:
        _shut_out(s, link)
    finally:
        s.stop()


def test_it_opens_on_its_networks_address_alone(pc):
    assert pc._listener.server_address[0] == HOME.address


def test_once_this_computer_is_elsewhere_nobody_is_answered(link, token):
    """Carried to a cafe that gives it the same address: the socket still works there, so each call is asked for."""
    home = [True]
    s = server.Server(link, HOME, ports=(0,), here=lambda: home[0]).start()
    try:
        assert _call(s, link, "GET", "/v0/packs", token)[0] == 200
        home[0] = False
        _shut_out(s, link)
    finally:
        s.stop()


def test_a_phone_linked_on_another_network_is_a_stranger_here(link, token):
    s = server.Server(link, CAFE, ports=(0,)).start()
    try:
        assert _call(s, link, "GET", "/v0/packs", token)[0] == 401
    finally:
        s.stop()


def _raw(pc, link, asked):
    """What comes back for `asked`, every byte of it."""
    c = _connect(pc, link)
    try:
        c.sock.sendall(asked)
        return b"".join(iter(lambda: c.sock.recv(4096), b""))
    finally:
        c.close()


@pytest.mark.parametrize("asked", [
    b"GET /v0/packs HTTP/1.1\r\n\r\n", b"POST /v0/results HTTP/1.1\r\nContent-Length: 2\r\n\r\n{}",
    b"PUT /v0/packs HTTP/1.1\r\n\r\n", b"OPTIONS * HTTP/1.1\r\n\r\n", b"GET / HTTP/9.9\r\n\r\n",
    b"POST /v0/pair HTTP/1.1\r\nContent-Length: 2\r\n\r\n{}", b"POST /v0/pair HTTP/1.1\r\nContent-Length: 1\r\n\r\n{",
    b"POST /v0/pair HTTP/1.1\r\nTransfer-Encoding: chunked\r\n\r\n", b"GET /v0/packs HTTP/1.1\r\nAuthorization: Basic eA==\r\n\r\n"])
def test_a_stranger_is_told_neither_what_answers_nor_whose_it_is(pc, link, token, asked):
    told = _raw(pc, link, asked).lower()
    assert told.startswith(b"http/1.0 4") or told.startswith(b"http/1.0 5") or not told
    for word in (b"surasura", b"piyo", b"python", b"server:", b"pixel", socket.gethostname().lower().encode()):
        assert word not in told


def test_a_stranger_cannot_tell_whether_a_code_is_open(pc, link):
    ask = b'POST /v0/pair HTTP/1.1\r\nContent-Length: 38\r\n\r\n{"code": "AAAAAAAAAA", "phone": "xxxx"}'
    ask = ask.replace(b"38", str(len(ask.split(b"\r\n\r\n")[1])).encode())
    shut = _raw(pc, link, ask)
    link.code()
    assert _raw(pc, link, ask) == shut and b" 403 " in shut


def test_a_stranger_who_sends_a_byte_at_a_time_is_let_go(link, monkeypatch):
    """Never silent long enough for QUIET_S: without an end to the whole call it would hold its place for good."""
    monkeypatch.setattr(server, "STRANGER_S", 0.5)
    s = server.Server(link, HOME, ports=(0,)).start()
    try:
        c = _connect(s, link)
        began = time.monotonic()
        with pytest.raises(OSError):
            while time.monotonic() - began < 8:
                c.sock.sendall(b"G")
                time.sleep(0.05)
        assert time.monotonic() - began < 5
        c.close()
    finally:
        s.stop()


def test_a_stranger_who_stops_halfway_through_the_handshake_is_let_go(link, monkeypatch):
    monkeypatch.setattr(server, "STRANGER_S", 0.3)
    s = server.Server(link, HOME, ports=(0,)).start()
    try:
        with socket.create_connection(("127.0.0.1", s.port), timeout=5) as c:
            c.sendall(b"\x16\x03\x01\x02\x00")         # (a TLS hello's first five bytes, and no more)
            try:
                while c.recv(100):
                    pass
            except ConnectionResetError:
                pass
    finally:
        s.stop()


def test_a_linked_phone_has_the_time_it_needs(link, token, monkeypatch):
    """All its rounds over a slow Wi-Fi: longer than a stranger may take."""
    monkeypatch.setattr(server, "STRANGER_S", 0.4)
    s = server.Server(link, HOME, ports=(0,)).start()
    body = json.dumps(_file(_played(_keep())), ensure_ascii=False).encode("utf-8")
    try:
        c = _connect(s, link)
        c.sock.sendall(f"POST /v0/results HTTP/1.1\r\nAuthorization: Bearer {token}\r\nContent-Length: {len(body)}"
                       "\r\n\r\n".encode())
        for start in range(0, len(body), len(body) // 8 + 1):
            time.sleep(0.15)
            c.sock.sendall(body[start:start + len(body) // 8 + 1])
        assert b" 200 " in c.sock.recv(100)
        c.close()
    finally:
        s.stop()


def test_one_address_never_takes_every_place(pc, link, token, monkeypatch):
    """A stranger's silent calls fill its own share; a phone at another address still gets in."""
    monkeypatch.setattr(server, "ADDRESS_MOST", 3)
    opened = [socket.create_connection(("127.0.0.1", pc.port)) for _ in range(8)]
    try:
        until = time.monotonic() + 5
        while len(pc._listener._inside) != 3 and time.monotonic() < until:
            time.sleep(0.02)
        time.sleep(0.2)
        assert len(pc._listener._inside) == 3
    finally:
        for c in opened:
            c.close()


def test_plain_http_is_answered_with_nothing(pc):
    with socket.create_connection(("127.0.0.1", pc.port), timeout=5) as c:
        c.sendall(b"GET /v0/packs HTTP/1.1\r\n\r\n")
        try:
            assert b"HTTP/" not in c.recv(100)
        except ConnectionResetError:
            pass


def test_the_port_is_kept_and_a_taken_one_is_not_left_for_another_while_a_phone_is_linked(link, token):
    first = server.Server(link, HOME, ports=(0,)).start()
    try:
        assert link.port() == first.port
        with pytest.raises(OSError):
            server.Server(link, HOME, ports=(0,)).start()
        assert link.port() == first.port
        link.unlink(link.phones()[0]["id"])
        second = server.Server(link, HOME, ports=(0,)).start()      # no phone to lose: another will do
        second.stop()
        assert second.port != first.port
    finally:
        first.stop()


def test_stop_lets_a_running_call_finish_and_frees_the_port(link, token, monkeypatch):
    from app.piyo_phone import results
    inside, go = threading.Event(), threading.Event()

    def slow(*_a, **_k):
        inside.set()
        go.wait(5)
        return {"received": ["phone-1"], "problems": []}
    monkeypatch.setattr(results, "receive", slow)
    s = server.Server(link, HOME, ports=(0,)).start()
    got = []
    caller = threading.Thread(target=lambda: got.append(_call(s, link, "POST", "/v0/results", token, _file())))
    caller.start()
    assert inside.wait(5)
    threading.Timer(0.3, go.set).start()
    s.stop()
    caller.join(5)
    assert got == [(200, {"received": ["phone-1"]})]
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", s.port), timeout=1)


def test_the_log_says_which_phone_by_its_number_and_never_a_token_a_code_or_a_name(pc, link, token):
    """A Send report carries the log, and a phone is often named after its owner."""
    code = link.code()["code"]
    _call(pc, link, "POST", "/v0/pair", body={"code": code, "phone": "Sora's phone"})
    _call(pc, link, "GET", "/v0/packs", token)
    _call(pc, link, "GET", "/v0/" + "Z" * 50, "not-a-token")
    text = "\n".join(pc.said)
    assert f"phone {link.phones()[0]['id'][:4]}: GET /v0/packs 200" in text and "a phone was linked" in text
    for never in (token, code, "not-a-token", "ZZZ", "Pixel", "Sora"):
        assert never not in text


def test_a_scan_of_the_port_is_one_line_in_the_log(pc, link, token):
    for n in range(5):
        _call(pc, link, "GET", f"/{n}", None)
    _call(pc, link, "GET", "/v0/packs", token)
    assert [line.split(":")[0] for line in pc.said] == ["a stranger", f"phone {link.phones()[0]['id'][:4]}"]


def test_a_fault_inside_is_a_500_and_the_next_call_is_served(pc, link, token, monkeypatch):
    with monkeypatch.context() as m:
        m.setattr(packs, "listing", lambda: 1 / 0)
        status, answer = _call(pc, link, "GET", "/v0/packs", token)
        assert status == 500 and "division" not in json.dumps(answer)
    assert _call(pc, link, "GET", "/v0/packs", token)[0] == 200


def test_a_pack_that_goes_while_it_is_asked_for_is_404(pc, link, token):
    path = _pack("gone.piyo")
    packs.listing()
    os.remove(path)
    assert _call(pc, link, "GET", "/v0/pack/gone", token)[0] == 404


class _Prepare:
    """`prepare.Prepare` as the routes see it."""
    busy, asked = False, []

    def preview(self, days, start):
        if days == "0":
            raise ValueError("Choose 1 to 14 days.")
        return {"days": [{"date": start, "new": int(days), "reviews": 0}], "minutes": 5}

    def start(self, days, start):
        self.asked.append((days, start))
        return None if self.busy else "ab12"

    def start_dates(self, dates):
        if not dates:
            raise ValueError("Choose the days.")
        self.asked.append(dates)
        return None if self.busy else "ef56"

    def start_now(self, spec):
        self.asked.append(spec)
        return "cd34"

    def view(self, job):
        return {"days": []} if job == "ab12" else None

    def retry(self, job, date):
        return (job, date) == ("ab12", "2026-11-22")


def test_a_phone_has_packs_made_and_follows_them(pc, link, token):
    pc.prepare = prepare = _Prepare()
    prepare.asked = []
    ask = lambda method, path, body=None: _call(pc, link, method, path, token, body)      # noqa: E731
    assert ask("GET", "/v0/prepare/preview?days=3&start=2026-11-22") == (
        200, {"days": [{"date": "2026-11-22", "new": 3, "reviews": 0}], "minutes": 5})
    assert ask("GET", "/v0/prepare/preview?days=0&start=x") == (400, {"error": "Choose 1 to 14 days."})
    assert ask("POST", "/v0/prepare", {"days": 3, "start": "2026-11-22"}) == (202, {"job": "ab12"})
    assert ask("POST", "/v0/prepare", {"now": {"kind": "reading"}}) == (202, {"job": "cd34"})
    assert prepare.asked == [(3, "2026-11-22"), {"kind": "reading"}]
    assert ask("POST", "/v0/prepare", {"dates": ["2026-11-24", "2026-11-26"]}) == (202, {"job": "ef56"})
    assert prepare.asked[-1] == ["2026-11-24", "2026-11-26"]
    assert ask("POST", "/v0/prepare", {"dates": []}) == (400, {"error": "Choose the days."})
    prepare.busy = True
    assert ask("POST", "/v0/prepare", {"days": 1, "start": ""})[0] == 409
    assert ask("GET", "/v0/prepare/ab12") == (200, {"days": []}) and ask("GET", "/v0/prepare/ff")[0] == 404
    assert ask("POST", "/v0/prepare/ab12/retry", {"date": "2026-11-22"})[0] == 202
    assert ask("POST", "/v0/prepare/ab12/retry", {"date": "2026-11-23"})[0] == 409
    assert ask("GET", "/v0/prepare/ab12/retry")[0] == 404 and ask("POST", "/v0/prepare/ab12", {})[0] == 404


def test_only_a_linked_phone_has_packs_made(pc, link):
    pc.prepare = prepare = _Prepare()
    prepare.asked = []
    for method, path in (("GET", "/v0/prepare/preview?days=1"), ("POST", "/v0/prepare"), ("GET", "/v0/prepare/ab12"),
                         ("POST", "/v0/prepare/ab12/retry")):
        assert _call(pc, link, method, path, "not-a-token", {} if method == "POST" else None)[0] == 401
    assert prepare.asked == []


def test_a_live_round_and_the_tutor_are_asked_and_a_refusal_reaches_the_phone_in_words(pc, link, token, tmp_path):
    voice = tmp_path / "l1.mp3"
    voice.write_bytes(b"mp3")

    class Live:
        def start(self, asked):
            if asked.get("kind") != "chat":
                raise Refused(503, 'Say "it" so')
            return {"session": "ab", "messages": []}

        def say(self, session, text, id=None):
            return {"session": session, "messages": [{"text": text + (id or ""), "audio": None}]} if session == "ab" else None

        def end(self, session):
            return {"session": session, "messages": [], "ended": True} if session == "ab" else None

        def audio(self, name):
            return {"l1": str(voice), "l2": str(voice) + "x"}.get(name)

    class Tutor:
        def ask(self, asked):
            return {"text": asked["user"], "checked": True}
    pc.live, pc.tutor = Live(), Tutor()

    def ask(method, path, body=None):
        return _call(pc, link, method, path, token, body)
    assert ask("POST", "/v0/live", {"kind": "chat"}) == (200, {"session": "ab", "messages": []})
    assert ask("POST", "/v0/live", {"kind": "x"}) == (503, {"error": "Say it so"})
    assert ask("POST", "/v0/live/ab", {"text": "雨だ"})[1]["messages"] == [{"text": "雨だ", "audio": None}]
    assert ask("POST", "/v0/live/ab", {"text": "雨だ", "id": "m1"})[1]["messages"][0]["text"] == "雨だm1"
    assert ask("POST", "/v0/live/ab/end", b"") == ask("POST", "/v0/live/ab/end", b"{}")
    assert ask("POST", "/v0/live/ff", {"text": "x"})[0] == ask("POST", "/v0/live/ff/end", b"")[0] == 404
    assert ask("GET", "/v0/live/audio/l1.mp3") == (200, b"mp3")
    assert ask("GET", "/v0/live/audio/l2.mp3")[0] == ask("GET", "/v0/live/audio/l3.mp3")[0] == 404
    assert ask("POST", "/v0/tutor", {"user": "なぜ"}) == (200, {"text": "なぜ", "checked": True})
    assert _call(pc, link, "POST", "/v0/tutor", None, {"user": "x"})[0] == 401
    assert not any("ab" in line.split(": ", 1)[1] or "雨" in line for line in pc.said)


def test_the_phone_hears_how_its_days_stand(pc, link, token, monkeypatch):
    from app.piyo_phone import days
    asked = []
    monkeypatch.setattr(days, "standing", lambda settings: asked.append(settings) or {"checked": True, "days": []})
    assert _call(pc, link, "GET", "/v0/days", token) == (200, {"checked": True, "days": []}) and asked == [{}]
    assert _call(pc, link, "GET", "/v0/days")[0] == 401 and len(asked) == 1
