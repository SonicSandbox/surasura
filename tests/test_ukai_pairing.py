"""鵜 Ukai's pairing (app/services/ukai_pairing.py; Ukai SPEC §0 U4, §6 U-S1; the token's file adapted from #474):
`POST /v1/pair` from one of Ukai's pinned ids -> the window's Allow card (no code since contract 7, UKAI-PAIR-1)
-> `GET /v1/pair/<id>` hands the token over once; any other extension is refused before a card.

What a wrong answer would cost a learner: a web page, another extension or a replayed request getting the token (and
with it posting into their library or reading what waits to be recorded); a pairing nobody allowed; a *Not now* that
pairs anyway; another extension (not Ukai) getting as far as a card the learner might allow; *Forget Ukai* that
still lets the old token in until a restart; the token in settings.json (it ships in
the release and leaves with every export) or a log; a card opened again and again by one Ukai asking in a loop; and
(UKAI-SETUP, 3.0.28: the switch on, Ukai inside) a door listening for Ukai on a learner's PC who never chose it.

Through the real door on a free loopback port (EXT_PORT moved off 27631 whenever the class is on). Ukai's own
requests carry no lines of a language: the paired route is fed real ja / zh subtitle lines from `tests/Test Resources`.
"""
import http.client
import json
import os
import threading

import pysrt
import pytest

from app import door
from app.services import ukai_pairing as up

ID = up.DEV_ID                                       # every unpacked Ukai's id (its manifest's "key")
ORIGIN = "chrome-extension://" + ID
OTHER_ID = "aapbdbdomjkkjkaonfhkkikfgjllcleb"        # a second Ukai: pinned as a store's id by the fixture
OTHER = "chrome-extension://" + OTHER_ID
FOREIGN = "chrome-extension://kbmfpngjjgdllneeigpgjifpgocmfgmb"   # an extension that isn't Ukai (or an older Ukai,
                                                                  # its id from its folder)
NOT_UKAI = up.NOT_UKAI
# Ukai's manifest.json "key" (the public half; the private one is in the keystore, never a repo): Chrome's id is the
# first 32 hex of sha256(its DER bytes), 0-f written a-p. Ukai's test/pack.test.js checks its manifest gives DEV_ID too.
UKAI_KEY = ("MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAuso/7A6a2cRTdzRIxFpreoHSxx1SDevNahvjQ3g6o0C13H3pbTd4Bm21"
            "o4H0v4AlaZXvh3nvoA2v/ARJHSFzUX82FHcOnDA8TaZEsVKXIZc7GwclaB1bT5G8gMJnQhAR6qTXSctI/cikqXnWj8R7LophYvhg"
            "P5Q/LiZKFn3RUlSVhYENT7vOdmXZvQxP+NqlycWK55sWFVB+FJ8QerxCyWkUesL9XU2XHYjS+lFIPffKa1WJuoPsZvIMkzy/31Qx"
            "7lEyE7sjeYHk5QiBSiS/4BV5TJzXEwySGoZUXnfqcgbV0tJy3RUG1onbkxSoofYdGqbG1HoLfR/5qZZCvVbNVwIDAQAB")


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def _free_port():
    import socket
    with socket.socket() as s:
        s.bind((door.HOST, 0))
        return s.getsockname()[1]


@pytest.fixture
def ukai(tmp_path, monkeypatch):
    """A door with Ukai's class on, its pairing's routes + one paired route (`POST /v1/echo`); `asked` the cards the
    window was asked to open; `clock` the pairing's."""
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    monkeypatch.setitem(up.STORE_IDS, OTHER_ID, "Edge Add-ons")
    asked, clock = [], Clock()
    pairing = up.Pairing(asked.append, where=str(tmp_path / "roaming" / up.FILE), clock=clock)
    echoed, errors = [], []

    def echo(call):
        body = call.json()
        echoed.append(body)
        return {"echo": body}

    d = door.Door({}, str(tmp_path / "results"), on_error=lambda path, e: errors.append((path, e)),
                  listen=True, extension=pairing.extension({"POST /v1/echo": echo})).start()
    d.pairing, d.asked, d.clock, d.echoed, d.errors = pairing, asked, clock, echoed, errors
    d.file = tmp_path / "roaming" / up.FILE
    yield d
    d.stop()


def _ask(d, method, path, body=None, origin=ORIGIN, token=None):
    conn = http.client.HTTPConnection(door.HOST, d.ext_port, timeout=10)
    headers = {"Host": f"{door.HOST}:{d.ext_port}"}
    if origin is not None:
        headers["Origin"] = origin
    if token is not None:
        headers[door.EXT_TOKEN_HEADER] = token
    data = None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode("utf-8"))
    if data is not None:
        headers["Content-Type"] = "application/json"
    conn.request(method, path, body=data, headers=headers)
    r = conn.getresponse()
    got = r.read()
    conn.close()
    return r.status, (json.loads(got.decode("utf-8")) if got else None)


def _pair_asked(d, origin=ORIGIN, version="1.0.0"):
    status, got = _ask(d, "POST", "/v1/pair", {"version": version}, origin=origin)
    assert status == 200, got
    return got


def _claim(d, pair_id, origin=None):
    return _ask(d, "GET", "/v1/pair/" + pair_id, origin=origin)     # (Chrome's GET carries no Origin)


def _cues(resources, lang, name):
    subs = pysrt.open(os.path.join(resources, lang, name), encoding="utf-8")
    return [[s.start.ordinal / 1000, s.end.ordinal / 1000, s.text] for s in subs[:3]]


# --- on as shipped, listening only for a learner who chose Ukai (UKAI-SETUP) --------------------------------------- #
def test_the_door_class_is_on_as_shipped_so_ukai_inside_can_pair():
    """3.0.28 ships Ukai inside Surasura (Sonic, 2026-12-17): the build's switch is on; whether anything listens is
    the learner's choice (below)."""
    assert door.EXTENSION_ON is True


def _start_door_with(monkeypatch, on, chosen=False):
    """`shell.start_door` with a stand-in window and door.start recorded -> ([(the extension it was handed,
    listen)], built)."""
    from app.qt import shell
    from app.services import journey_door
    monkeypatch.setattr(door, "EXTENSION_ON", on)
    monkeypatch.setattr(journey_door, "enabled", lambda: True)
    monkeypatch.setattr(shell, "refresh_ukai", lambda: None)
    started, built = [], []
    monkeypatch.setattr(door, "start", lambda routes, folder, on_error=None, extension=None, listen=True, on_call=None:
                        started.append((extension, listen)))

    class Window:
        def door_routes(self):
            return {}

        def ukai_extension(self):
            built.append(True)
            return "ukai's class"

        def ukai_chosen(self):
            return chosen

    shell.start_door(Window()).join(10)
    return started, built


def test_while_off_the_window_hands_the_door_no_ukai_class_and_builds_no_pairing(monkeypatch):
    """The switch off (a build without Ukai): no pairing made, no card possible, nothing on 27631."""
    started, built = _start_door_with(monkeypatch, False, chosen=True)
    assert started == [(None, False)] and built == []


def test_on_the_window_hands_the_door_ukais_class_listening_only_once_chosen(monkeypatch):
    """On: the class and its pairing are built (no socket: the pairing is a file read), and the door is told to
    listen only when the learner chose Ukai."""
    assert _start_door_with(monkeypatch, True) == ([("ukai's class", False)], [True])
    assert _start_door_with(monkeypatch, True, chosen=True) == ([("ukai's class", True)], [True])


class _Settings:
    """The window's settings service as `ukai_chosen` / `want_ukai` use it (`get()`, `set(changes)`)."""

    def __init__(self, values=None):
        self.values = dict(values or {})

    def get(self):
        return dict(self.values)

    def set(self, changes):
        self.values.update(changes)


def _chooser(tmp_path, settings):
    """A stand-in window with the real `ShellWindow.ukai_chosen` / `want_ukai` and a real pairing in `tmp_path`."""
    from types import SimpleNamespace

    from app.qt import shell

    class Window:
        ukai_chosen = shell.ShellWindow.ukai_chosen
        want_ukai = shell.ShellWindow.want_ukai

        def __init__(self):
            self.services = SimpleNamespace(settings=settings)

        def door_routes(self):
            return {}

        def ukai_extension(self):
            self.ukai_pairing = up.Pairing(lambda request: None, where=str(tmp_path / "roaming" / up.FILE))
            return self.ukai_pairing.extension({})

    return Window()


def _real_door(monkeypatch, window):
    """`shell.start_door` with the real door on a free port -> the door (stopped by the caller)."""
    from app.qt import shell
    from app.services import journey_door
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    monkeypatch.setattr(journey_door, "enabled", lambda: True)
    monkeypatch.setattr(shell, "refresh_ukai", lambda: None)
    shell.start_door(window).join(10)
    return door.current()


def test_a_fresh_profile_has_nothing_listening_for_ukai_until_the_press_opens_it(tmp_path, monkeypatch):
    """The lead's rule (3.0.28): a learner who never pressed *Add Ukai to your browser* and holds no pairing has no
    listener on EXT_PORT — then the press (`want_ukai(True)`, as Tools' buttons call it) opens it at once, keeps the
    choice in settings, and Ukai's hello is answered; *Forget Ukai* (`want_ukai(False)`) closes it at once."""
    settings = _Settings()
    window = _chooser(tmp_path, settings)
    d = _real_door(monkeypatch, window)
    try:
        assert d is not None and d.port is not None, "the page's class opens all the same"
        assert d.ext_port is None and not [t for t in threading.enumerate() if t.name == "ukai-door"]
        window.want_ukai(True)
        assert settings.values == {"ukai_chosen": True}
        assert d.ext_port is not None
        assert _ask(d, "GET", "/v1/hello")[0] == 200
        port = d.ext_port
        window.want_ukai(False)
        assert settings.values == {"ukai_chosen": False} and d.ext_port is None
        import socket
        with pytest.raises(OSError):
            socket.create_connection((door.HOST, port), timeout=2).close()
        window.want_ukai(True)                          # pressed again: open again (once)
        assert d.ext_port is not None
        window.want_ukai(True)
        assert len([t for t in threading.enumerate() if t.name == "ukai-door"]) == 1
    finally:
        door.stop()


def test_after_a_restart_the_choice_or_a_pairing_on_record_opens_the_listener(tmp_path, monkeypatch):
    """The next start reads what the learner did: `ukai_chosen` kept by the press, or a pairing on record from
    before that key (a learner who paired) — either opens the listener; Forget left neither, so the start after it
    has none."""
    window = _chooser(tmp_path, _Settings({"ukai_chosen": True}))
    d = _real_door(monkeypatch, window)
    try:
        assert d.ext_port is not None
    finally:
        door.stop()
    keystore = tmp_path / "roaming" / up.FILE
    keystore.parent.mkdir(parents=True)
    keystore.write_text(json.dumps({"origin": ORIGIN, "token": "t" * 32, "version": "1.0.0", "at": 0}),
                        encoding="utf-8")
    window = _chooser(tmp_path, _Settings())
    d = _real_door(monkeypatch, window)
    try:
        assert d.ext_port is not None, "paired before the key: still listening"
        window.ukai_pairing.forget()
        window.want_ukai(False)
        assert d.ext_port is None
    finally:
        door.stop()
    d = _real_door(monkeypatch, _chooser(tmp_path, window.services.settings))
    try:
        assert not keystore.exists() and d.ext_port is None, "forgotten: nothing listens at the next start"
    finally:
        door.stop()


def test_a_press_while_the_door_was_starting_is_followed_once_it_is_up(tmp_path, monkeypatch):
    """The press can land between the start's read of the choice and the door opening: the window reads the choice
    again once its door is up and follows it — both ways (a press opens it, a Forget closes it)."""
    settings = _Settings()
    window = _chooser(tmp_path, settings)
    real = window.ukai_chosen
    reads = []

    def chosen():                                       # the press lands right after the start's first read
        reads.append(real())
        if len(reads) == 1:
            settings.values["ukai_chosen"] = True
        return reads[-1]
    window.ukai_chosen = chosen
    d = _real_door(monkeypatch, window)
    try:
        assert reads == [False, True] and d.ext_port is not None
    finally:
        door.stop()
    reads.clear()
    settings.values["ukai_chosen"] = True

    def forgot():
        reads.append(real())
        if len(reads) == 1:
            settings.values["ukai_chosen"] = False
        return reads[-1]
    window.ukai_chosen = forgot
    d = _real_door(monkeypatch, window)
    try:
        assert reads == [True, False] and d.ext_port is None
    finally:
        door.stop()


# --- one Allow ----------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang, name", [("ja", "phrases_sample.srt"), ("zh", "night_market.srt")])
def test_it_pairs_in_one_allow_and_the_token_then_opens_the_paired_routes(ukai, test_resources_dir, lang, name):
    asked = _pair_asked(ukai)
    assert set(asked) == {"ok", "pair", "wait_s"}, "no code to match: Surasura knows Ukai by its id"
    [card] = ukai.asked
    assert (card.id, card.origin, card.ext_id, card.store, card.version) == (asked["pair"], ORIGIN, ID, None, "1.0.0")
    assert not hasattr(card, "code")
    assert _claim(ukai, asked["pair"]) == (200, {"ok": True, "state": "waiting"}), "no token before the Allow"
    assert ukai.pairing.answer(card.id, True) is True
    status, got = _claim(ukai, asked["pair"])
    assert status == 200 and got["state"] == "allowed" and len(got["token"]) >= 32
    cues = _cues(test_resources_dir, lang, name)
    assert _ask(ukai, "POST", "/v1/echo", {"cues": cues}, token=got["token"]) == (
        200, {"ok": True, "echo": {"cues": cues}})


def test_the_token_is_handed_over_once_and_a_replayed_claim_gets_nothing(ukai):
    asked = _pair_asked(ukai)
    ukai.pairing.answer(asked["pair"], True)
    assert _claim(ukai, asked["pair"])[1]["state"] == "allowed"
    status, got = _claim(ukai, asked["pair"])
    assert status == 404 and got["kind"] == "gone" and "token" not in got


def test_another_extension_claiming_the_pairing_gets_nothing_and_the_asker_still_can(ukai):
    asked = _pair_asked(ukai)
    ukai.pairing.answer(asked["pair"], True)
    status, got = _claim(ukai, asked["pair"], origin=OTHER)
    assert status == 403 and "token" not in got
    assert _claim(ukai, asked["pair"], origin=ORIGIN)[1]["state"] == "allowed", "its own Origin, when it sends one"


def test_a_guessed_or_malformed_id_gets_nothing(ukai):
    asked = _pair_asked(ukai)
    ukai.pairing.answer(asked["pair"], True)
    wrong = ("A" if asked["pair"][0] != "A" else "B") + asked["pair"][1:]
    assert _claim(ukai, wrong)[0] == 404
    assert _claim(ukai, asked["pair"][:-1])[0] == 404, "not an id's shape: no such route"
    assert not ukai.file.exists()


@pytest.mark.parametrize("origin", [None, "https://www.netflix.com", "null", "chrome-extension://",
                                    "chrome-extension://" + up.DEV_ID.upper(),
                                    "chrome-extension://" + up.DEV_ID[:-1],
                                    "chrome-extension://" + up.DEV_ID + "/",
                                    "moz-extension://" + up.DEV_ID])
def test_only_an_extensions_own_origin_may_ask_to_pair(ukai, origin):
    status, got = _ask(ukai, "POST", "/v1/pair", {"version": "1.0.0"}, origin=origin)
    assert status == 403 and ukai.asked == [], origin


@pytest.mark.parametrize("version", ["１．０", "1.0.0; rm -rf", "x" * 33, 1, None])
def test_a_version_that_isnt_one_is_refused_before_any_card(ukai, version):
    status, got = _ask(ukai, "POST", "/v1/pair", {"version": version})
    assert status == 400 and ukai.asked == []


def test_a_version_left_out_still_pairs(ukai):
    status, got = _ask(ukai, "POST", "/v1/pair", {})
    assert status == 200 and ukai.asked[0].version == ""


def test_not_now_is_said_once_and_nothing_is_paired(ukai):
    asked = _pair_asked(ukai)
    assert ukai.pairing.answer(asked["pair"], False) is True
    assert _claim(ukai, asked["pair"]) == (200, {"ok": True, "state": "denied"})
    assert _claim(ukai, asked["pair"])[0] == 404
    assert ukai.pairing.pairing() is None and not ukai.file.exists()


def test_one_card_at_a_time_for_the_same_ukai_and_another_waits(ukai):
    """Ukai asking in a loop opens one card; a second extension can't stack a card over it."""
    first = _pair_asked(ukai)
    assert _pair_asked(ukai) == first and len(ukai.asked) == 1, "the same id and code, no second card"
    status, got = _ask(ukai, "POST", "/v1/pair", {"version": "1.0.0"}, origin=OTHER)
    assert status == 409 and got["kind"] == "busy" and len(ukai.asked) == 1
    ukai.pairing.answer(first["pair"], False)
    _claim(ukai, first["pair"])
    assert _pair_asked(ukai, origin=OTHER)["pair"] != first["pair"], "once answered and read, the next may ask"


def test_a_card_left_unanswered_lets_go_and_a_late_allow_pairs_nothing(ukai):
    asked = _pair_asked(ukai)
    ukai.clock.now += up.WAIT_S + 1
    assert _claim(ukai, asked["pair"])[0] == 404
    assert ukai.pairing.answer(asked["pair"], True) is False
    assert ukai.pairing.pairing() is None


def test_ukai_asking_again_after_the_allow_keeps_the_allow(ukai):
    """Review S-1: a retried POST between the learner's Allow and Ukai's GET is the same pairing, never a second
    card that throws the Allow away."""
    asked = _pair_asked(ukai)
    ukai.pairing.answer(asked["pair"], True)
    assert _pair_asked(ukai) == asked and len(ukai.asked) == 1
    assert _claim(ukai, asked["pair"])[1]["state"] == "allowed"


def test_ukai_asking_again_after_not_now_opens_a_new_card(ukai):
    """The learner pressed *Pair* in Ukai's menu again: a fresh card, a fresh code."""
    first = _pair_asked(ukai)
    ukai.pairing.answer(first["pair"], False)
    second = _pair_asked(ukai)
    assert second["pair"] != first["pair"] and len(ukai.asked) == 2


def test_an_answer_given_twice_counts_once(ukai):
    asked = _pair_asked(ukai)
    assert ukai.pairing.answer(asked["pair"], False) is True
    assert ukai.pairing.answer(asked["pair"], True) is False, "a Not now isn't turned into an Allow"
    assert _claim(ukai, asked["pair"])[1]["state"] == "denied"


def test_an_allow_nobody_claims_in_time_writes_no_token(ukai):
    asked = _pair_asked(ukai)
    ukai.clock.now += up.WAIT_S - 1                      # (a card open nearly the whole wait is still answered)
    assert ukai.pairing.answer(asked["pair"], True) is True
    ukai.clock.now += up.CLAIM_S + 1
    assert _claim(ukai, asked["pair"])[0] == 404 and not ukai.file.exists()


def test_a_card_the_window_couldnt_open_leaves_no_pairing_waiting(tmp_path):
    def broken(_request):
        raise RuntimeError("the window is gone")

    pairing = up.Pairing(broken, where=str(tmp_path / up.FILE))
    call = _Call({"Origin": ORIGIN}, {"version": "1.0.0"})
    with pytest.raises(RuntimeError):
        pairing.ask(call)
    assert pairing._pending is None, "the next ask opens a card again"


class _Call:
    def __init__(self, headers, body, groups=()):
        self.headers, self._body, self.groups = headers, body, groups

    def json(self, limit=None):
        return self._body


# --- the pairing file ---------------------------------------------------------------------------------------------- #
def _paired(d, origin=ORIGIN):
    asked = _pair_asked(d, origin=origin)
    d.pairing.answer(asked["pair"], True)
    return _claim(d, asked["pair"])[1]["token"]


def test_the_pairing_file_holds_the_token_origin_and_version_and_outlives_the_window(ukai):
    token = _paired(ukai)
    kept = json.loads(ukai.file.read_text(encoding="utf-8"))
    assert kept["token"] == token and kept["origin"] == ORIGIN and kept["version"] == "1.0.0" and kept["at"] > 0
    again = up.Pairing(None, where=str(ukai.file))
    assert again.pairing() == (ORIGIN, token), "the next start is still paired"
    assert not [n for n in os.listdir(ukai.file.parent) if n.endswith(".part")]


def test_the_pairing_file_is_a_part_that_stays_and_a_secret_send_report_leaves_out():
    from fnmatch import fnmatch
    from app import path_utils, report
    [row] = [r for r in path_utils.PARTS if fnmatch(up.FILE, r[1])]
    assert row[0] == "roaming" and row[3] == path_utils.STAYS, "Start over keeps the browser's Ukai paired"
    assert any(fnmatch(up.FILE, pattern) for pattern in report.SECRET_NAMES)


@pytest.mark.parametrize("text", ["", "{", "[]", json.dumps({"origin": "https://www.netflix.com", "token": "t" * 32}),
                                  json.dumps({"origin": ORIGIN, "token": "short"}),
                                  json.dumps({"origin": ORIGIN}), json.dumps({"token": "x" * 32}),
                                  # a token no answer could carry: a lone surrogate (the door's compare would raise
                                  # on it: review F-2), one of another shape
                                  '{"origin": "%s", "token": "%s"}' % (ORIGIN, "\\ud800" * 32),
                                  json.dumps({"origin": ORIGIN, "token": "ことば" * 11}),
                                  json.dumps({"origin": ORIGIN, "token": "x" * 33})])
def test_a_pairing_file_that_isnt_one_is_no_pairing(tmp_path, text):
    where = tmp_path / up.FILE
    where.write_text(text, encoding="utf-8")
    assert up.Pairing(None, where=str(where)).pairing() is None


def test_a_pairing_file_held_for_a_moment_is_read_again_at_the_next_call(tmp_path, monkeypatch):
    """Review S-5: a read that fails while another program holds the file (an antivirus scan) is no 'unpaired' for
    the whole session."""
    where = tmp_path / up.FILE
    where.write_text(json.dumps({"origin": ORIGIN, "token": "k" * 32, "version": "1.0.0", "at": 1}), encoding="utf-8")
    real, held = up._read, [True]

    def read(path):
        if held and held.pop():
            raise PermissionError(13, "held by another program")
        return real(path)

    monkeypatch.setattr(up, "_read", read)
    pairing = up.Pairing(None, where=str(where))
    assert pairing.pairing() is None
    assert pairing.pairing() == (ORIGIN, "k" * 32)


def test_the_token_is_never_written_into_settings_or_a_log(ukai, tmp_path):
    token = _paired(ukai)
    holders = []
    for where, _dirs, files in os.walk(tmp_path):
        for name in files:
            with open(os.path.join(where, name), "rb") as f:
                if token.encode("ascii") in f.read():
                    holders.append(name)
    assert holders == [up.FILE]
    root = os.environ.get("SURASURA_TEST_ROOT")
    if root:
        for where, _dirs, files in os.walk(root):
            for name in files:
                if name.endswith((".json", ".log", ".txt", ".jsonl")):
                    with open(os.path.join(where, name), "rb") as f:
                        assert token.encode("ascii") not in f.read(), name


def test_a_disk_that_wont_take_the_file_hands_no_token_leaves_no_copy_and_the_next_claim_tries_again(ukai):
    """The file's place taken by a folder: the real write fails at its replace. No token goes out, the part file
    holding it goes, the door logs nothing (its log line would name the pairing's id: review Sec-3), and once the
    place is free the same claim pairs."""
    asked = _pair_asked(ukai)
    ukai.pairing.answer(asked["pair"], True)
    ukai.file.mkdir(parents=True)
    status, got = _claim(ukai, asked["pair"])
    assert (status, got["kind"]) == (503, "busy") and "token" not in got and ukai.pairing.pairing() is None
    assert os.listdir(ukai.file.parent) == [up.FILE] and ukai.errors == []
    ukai.file.rmdir()
    assert _claim(ukai, asked["pair"])[1]["state"] == "allowed"
    assert not [n for n in os.listdir(ukai.file.parent) if n.endswith(".part")]


def test_forget_that_cant_remove_the_file_still_unpairs_this_session_and_says_so(ukai, monkeypatch):
    token = _paired(ukai)
    real = os.remove

    def held(path):
        if path.endswith(up.FILE):
            raise PermissionError(13, "held by another program")
        return real(path)

    monkeypatch.setattr(up.os, "remove", held)
    with pytest.raises(PermissionError):
        ukai.pairing.forget()
    assert _ask(ukai, "POST", "/v1/echo", {"n": 1}, token=token)[0] == 401


def test_forget_takes_a_part_file_left_by_a_crash_too(ukai):
    """A crash between the part's write and its replace leaves the token in `<file>.part`."""
    _paired(ukai)
    part = str(ukai.file) + ".part"
    with open(part, "w", encoding="utf-8") as f:
        f.write("{}")
    ukai.pairing.forget()
    assert os.listdir(ukai.file.parent) == []


# --- Forget, and a new pairing --------------------------------------------------------------------------------------- #
def test_forget_refuses_the_very_next_call_and_the_file_goes(ukai):
    token = _paired(ukai)
    assert _ask(ukai, "POST", "/v1/echo", {"n": 1}, token=token)[0] == 200
    ukai.pairing.forget()
    assert _ask(ukai, "POST", "/v1/echo", {"n": 2}, token=token)[0] == 401
    assert not ukai.file.exists() and ukai.pairing.pairing() is None
    assert ukai.echoed == [{"n": 1}]
    ukai.pairing.forget()                                # (twice: nothing to do, no error)


def test_forget_drops_an_allow_still_waiting_for_its_claim(ukai):
    asked = _pair_asked(ukai)
    ukai.pairing.answer(asked["pair"], True)
    ukai.pairing.forget()
    assert _claim(ukai, asked["pair"])[0] == 404 and not ukai.file.exists()


def test_a_new_allow_replaces_the_pairing_and_the_old_token_is_refused(ukai):
    old = _paired(ukai)
    asked = _pair_asked(ukai, origin=OTHER)
    assert ukai.asked[-1].replaces is True, "the card says it replaces the paired Ukai"
    assert _ask(ukai, "POST", "/v1/echo", {"n": 1}, token=old)[0] == 200, "until the new one is claimed"
    ukai.pairing.answer(asked["pair"], True)
    new = _claim(ukai, asked["pair"], origin=OTHER)[1]["token"]
    assert new != old
    assert _ask(ukai, "POST", "/v1/echo", {"n": 2}, token=old)[0] == 401
    assert _ask(ukai, "POST", "/v1/echo", {"n": 3}, token=new, origin=OTHER)[0] == 200
    assert _ask(ukai, "POST", "/v1/echo", {"n": 4}, token=new, origin=ORIGIN)[0] == 403, "its token, another's Origin"


def test_the_pairing_routes_never_answer_a_token_to_a_paired_call_without_one(ukai):
    """The two pairing routes are open (no token); every other route still needs the pairing."""
    _paired(ukai)
    assert _ask(ukai, "POST", "/v1/echo", {"n": 1})[0] == 401


def test_two_ukais_asking_at_once_open_one_card(ukai):
    answers = []

    def asks(origin):
        answers.append(_ask(ukai, "POST", "/v1/pair", {"version": "1.0.0"}, origin=origin)[0])

    threads = [threading.Thread(target=asks, args=(o,)) for o in (ORIGIN, OTHER, ORIGIN, OTHER)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(10)
    assert len(ukai.asked) == 1 and sorted(answers) == [200, 200, 409, 409]


# --- the card's words ---------------------------------------------------------------------------------------------- #
def test_the_card_names_where_ukai_came_from_and_shows_no_code(ukai):
    from app.qt import strings, ukai_allow
    _pair_asked(ukai)
    built = ukai_allow.words(ukai.asked[-1])
    assert built == strings.UKAI_ALLOW_UNPACKED, "one line: loaded unpacked, its key is public: the caution"
    ukai.pairing.answer(ukai.asked[-1].id, False)
    _claim(ukai, ukai.asked[-1].id)
    _pair_asked(ukai, origin=OTHER)
    listed = ukai_allow.words(ukai.asked[-1])
    assert "Edge Add-ons" in listed and strings.UKAI_ALLOW_REPLACES not in listed and "⚠" not in listed
    assert not any(ch.isdigit() for ch in built + listed), "no code anywhere on the card"
    assert "⚠" in built, "anyone can load an extension unpacked with Ukai's public key: the card says so"


# --- UKAI-PAIR-1: only Ukai's pinned ids ----------------------------------------------------------------------- #
def test_ukais_manifest_key_gives_the_pinned_dev_id():
    """Chrome's rule over this test's copy of Ukai's manifest key gives DEV_ID (Ukai's test/pack.test.js checks its
    manifest's key gives the same id: a new key means both change)."""
    import base64
    import hashlib
    digest = hashlib.sha256(base64.b64decode(UKAI_KEY)).hexdigest()[:32]
    assert "".join(chr(ord("a") + int(h, 16)) for h in digest) == up.DEV_ID
    assert up.ukai_ids()[up.DEV_ID] is None, "the card says: loaded unpacked, with its caution"


def test_a_foreign_id_is_refused_before_any_card_and_blocks_nobody(ukai):
    """Another extension (any 32 letters a-p but Ukai's) gets 403 with words, no card, no pairing waiting: Ukai can
    still ask at once (no 409)."""
    status, got = _ask(ukai, "POST", "/v1/pair", {"version": "1.0.0"}, origin=FOREIGN)
    assert (status, got["kind"], got["why"]) == (403, "refused", NOT_UKAI) and "pair" not in got
    assert ukai.asked == [] and ukai.pairing._pending is None and not ukai.file.exists()
    assert _pair_asked(ukai)["pair"] and len(ukai.asked) == 1


def test_a_pinned_store_id_pairs_in_one_allow_and_forget_cuts_it_off(ukai):
    token = _paired(ukai, origin=OTHER)
    assert ukai.asked[-1].store == "Edge Add-ons"
    assert _ask(ukai, "POST", "/v1/echo", {"n": 1}, token=token, origin=OTHER)[0] == 200
    ukai.pairing.forget()
    assert _ask(ukai, "POST", "/v1/echo", {"n": 2}, token=token, origin=OTHER)[0] == 401


def test_an_older_ukai_already_paired_keeps_working_until_forget_but_cant_pair_again(ukai):
    """An older Ukai (no key: its id from its folder) the learner allowed with the code keeps its pairing (the lead's
    call: valid until Forget); asking anew, it gets the 403 and its words."""
    ukai.file.parent.mkdir(parents=True, exist_ok=True)
    ukai.file.write_text(json.dumps({"origin": FOREIGN, "token": "o" * 32, "version": "0.2.0", "at": 1}),
                         encoding="utf-8")
    assert ukai.pairing.paired() == {"origin": FOREIGN, "version": "0.2.0"}
    assert _ask(ukai, "POST", "/v1/echo", {"n": 1}, token="o" * 32, origin=FOREIGN)[0] == 200
    status, got = _ask(ukai, "POST", "/v1/pair", {"version": "0.2.0"}, origin=FOREIGN)
    assert (status, got["why"]) == (403, NOT_UKAI) and ukai.asked == []
    ukai.pairing.forget()
    assert _ask(ukai, "POST", "/v1/echo", {"n": 2}, token="o" * 32, origin=FOREIGN)[0] == 401
    status, _got = _ask(ukai, "POST", "/v1/pair", {"version": "0.2.0"}, origin=FOREIGN)
    assert status == 403, "after Forget it can't pair again"


def test_the_keyed_ukai_replacing_an_older_pairing_takes_one_allow(ukai):
    """Updating to the keyed Ukai changes its id: its old token is the older Ukai's, so it pairs once again."""
    ukai.file.parent.mkdir(parents=True, exist_ok=True)
    ukai.file.write_text(json.dumps({"origin": FOREIGN, "token": "o" * 32, "version": "0.2.0", "at": 1}),
                         encoding="utf-8")
    assert _ask(ukai, "POST", "/v1/echo", {"n": 1}, token="o" * 32)[0] == 403, "the old token, the new id: refused"
    token = _paired(ukai)
    assert ukai.asked[-1].replaces is True and len(ukai.asked) == 1
    assert _ask(ukai, "POST", "/v1/echo", {"n": 2}, token="o" * 32, origin=FOREIGN)[0] == 401
    assert _ask(ukai, "POST", "/v1/echo", {"n": 3}, token=token)[0] == 200


# --- UKAI-S2: what Settings' row reads, and the module's routes on the window's class ---------------------------- #
def test_changed_is_told_after_a_claim_and_after_a_forget_even_one_that_cant_remove_the_file(tmp_path, monkeypatch):
    """Settings' Ukai row paints again from `changed` (the bridge's `ukai_changed`): at the claim that pairs, and at
    every forget — one whose file is held too (this session is unpaired all the same)."""
    told = []
    pairing = up.Pairing(lambda request: None, where=str(tmp_path / up.FILE), changed=lambda: told.append(1))
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    d = door.Door({}, str(tmp_path / "results"), listen=True, extension=pairing.extension()).start()
    try:
        d.pairing = pairing
        asked = _pair_asked(d)
        assert told == [], "asking is not pairing"
        pairing.answer(asked["pair"], True)
        assert told == [], "an Allow nobody claimed yet is not paired"
        assert _claim(d, asked["pair"])[0] == 200 and told == [1]
    finally:
        d.stop()
    pairing.forget()
    assert told == [1, 1]
    real = os.remove
    monkeypatch.setattr(up.os, "remove", lambda p: (_ for _ in ()).throw(PermissionError(13, "held"))
                        if p.endswith(up.FILE) else real(p))
    (tmp_path / up.FILE).write_text(json.dumps({"origin": ORIGIN, "token": "T" * 32}), encoding="utf-8")
    with pytest.raises(PermissionError):
        pairing.forget()
    assert told == [1, 1, 1]


def test_a_changed_that_raises_never_fails_the_pairing(ukai):
    ukai.pairing._changed = lambda: 1 / 0
    token = _paired(ukai)
    assert _ask(ukai, "POST", "/v1/echo", {"n": 1}, token=token)[0] == 200
    ukai.pairing.forget()
    assert ukai.pairing.pairing() is None


def test_paired_says_who_and_which_version_never_the_token(ukai):
    assert ukai.pairing.paired() is None
    token = _paired(ukai)
    got = ukai.pairing.paired()
    assert got == {"origin": ORIGIN, "version": "1.0.0"} and token not in json.dumps(got)


class _Bridge:
    def __init__(self):
        self.connected = []
        self.ukai_asked = type("S", (), {"connect": lambda _s, slot, *a: self.connected.append(slot)})()
        self.ukai_youtube = type("S", (), {"connect": lambda _s, slot, *a: self.connected.append(slot)})()
        self.ukai_finished = type("S", (), {"connect": lambda _s, slot, *a: self.connected.append(slot)})()

    def ask_ukai(self, request):
        pass

    def ukai_changed(self):
        pass

    def run_ukai_youtube(self, urls, release):
        pass

    def run_ukai_finished(self, job):      # a video finished, to the window's thread (UKAI-WATCH-FIRST)
        pass


def _window():
    from types import SimpleNamespace
    services = SimpleNamespace(writer=None, settings=SimpleNamespace(get=lambda: {"covers_download": False}))
    return SimpleNamespace(services=services, bridge=_Bridge(), _ukai_allow=lambda request: None,
                           _ukai_youtube=lambda job: None, _ukai_finished=lambda job: None)


def test_without_ukais_module_the_window_builds_no_class_and_nothing_listens(monkeypatch):
    """CLAUDE.md §2's module rule: `modules/ukai` gone, the window hands the door no Ukai class (None) and builds
    no pairing — Surasura runs as before."""
    import sys
    from app.qt.shell import ShellWindow
    monkeypatch.setitem(sys.modules, "modules.ukai", None)          # (an import of it raises ImportError)
    window = _window()
    assert ShellWindow.ukai_extension(window) is None
    assert not hasattr(window, "ukai_pairing") and window.bridge.connected == []


def test_with_ukais_module_the_class_carries_its_subtitle_route_behind_the_pairing(monkeypatch):
    from app.qt.shell import ShellWindow
    window = _window()
    ext = ShellWindow.ukai_extension(window)
    assert isinstance(ext, door.Extension) and isinstance(window.ukai_pairing, up.Pairing)
    fn, _groups, unpaired = ext.route("POST", "/v1/online-subtitle")
    assert unpaired is False, "the subtitle route is a paired one"
    _fn, _g, unpaired = ext.route("POST", "/v1/youtube")
    assert unpaired is False, "U-S3: YouTube links only from the paired extension"
    assert window._ukai_youtube in window.bridge.connected, "the links run on the window's thread"
    assert window._ukai_finished in window.bridge.connected, "a finished video's marks run on the window's thread"
    hello, _g, open_ = ext.route("GET", "/v1/hello")
    assert open_ is True and "languages" in hello(None)


def test_forget_whose_part_file_is_held_still_removes_the_pairing_file(ukai, monkeypatch):
    """(Review.) A crash's `.part` held by another program must not keep the pairing file: the next start would be
    paired again without the learner knowing. The held one is said after both were tried."""
    _paired(ukai)
    (ukai.file.parent / (up.FILE + ".part")).write_text("{}", encoding="utf-8")
    real = os.remove

    def held(path):
        if path.endswith(".part"):
            raise PermissionError(13, "held by another program")
        return real(path)

    monkeypatch.setattr(up.os, "remove", held)
    with pytest.raises(PermissionError):
        ukai.pairing.forget()
    assert not ukai.file.exists() and up.Pairing(None, where=str(ukai.file)).pairing() is None


# --- FIX-PKMRZK: the pairing in the log ---------------------------------------------------------------------------- #
def test_a_pairing_is_logged_ask_waiting_allowed_and_a_send_without_its_id_or_token(ukai):
    """A Send report held no line of Ukai's at all: was it ever paired? Each step now says one line (the route's
    name, never its path: the pairing's id is in it; the claim's state; never the token). The card's waiting, asked
    again and again while it is open, is said once a minute at most."""
    lines = []
    ukai.on_call = lines.append
    pair = _pair_asked(ukai)["pair"]
    assert _claim(ukai, pair)[1]["state"] == "waiting"
    assert _claim(ukai, pair)[1]["state"] == "waiting"                # (polled: not said again)
    ukai.pairing.answer(pair, True)
    token = _claim(ukai, pair)[1]["token"]
    assert _ask(ukai, "POST", "/v1/echo", {"a": 1}, token=token)[0] == 200
    assert _ask(ukai, "POST", "/v1/echo", {"a": 1}, token="W" * 32)[0] == 401
    claim = "ukai GET /v1/pair/(%s)" % up.PAIR_ID
    assert lines == ["ukai POST /v1/pair → 200 · Ukai 1.0.0", f"{claim} → 200 · waiting", f"{claim} → 200 · allowed",
                     "ukai POST /v1/echo → 200", "ukai POST /v1/echo → 401 refused"]
    assert not any(pair in line or token in line for line in lines)


def test_a_claim_that_crashes_is_logged_by_its_route_name_never_its_pairing_id(ukai, monkeypatch):
    """A route's bug goes to the log through `on_error`: with the path, a claim's crash wrote the pairing's id (a
    secret: whoever holds it takes the token after the Allow) into the log a Send report carries."""
    pair = _pair_asked(ukai)["pair"]
    ukai.pairing.answer(pair, True)
    monkeypatch.setattr(ukai.pairing, "_write", lambda kept: 1 / 0)        # (not an OSError: the route's own bug)
    status, got = _claim(ukai, pair)
    assert status == 503 and got["kind"] == "crashed"
    assert [p for p, _e in ukai.errors] == ["GET /v1/pair/(%s)" % up.PAIR_ID]
    assert not any(pair in str(p) or pair in repr(e) for p, e in ukai.errors)
