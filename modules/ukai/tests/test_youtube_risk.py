# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 The YouTube risk tick from Ukai (UKAI-TIDY; Ukai's CONTRACT.md v8, `GET` / `POST /v1/youtube/risk`): one setting,
Surasura's own (`youtube_risk_acknowledged`, the downloader's tick), read and set from Ukai's ⚙ page and its popup over
the pairing. Ukai keeps no copy, and its words are the downloader's own, sent with each answer.

Through the real door's Ukai class (paired), the module's routes, and once the window's real settings service.

What a wrong answer would cost a learner: a web page or another extension ticking "I understand the risks" for him
(yt-dlp then runs on his PC past an OK he never gave); a tick in Ukai that Surasura doesn't hold, or the reverse, so
the two say different things; Ukai showing words that drift from the downloader's own; a popup offering *Send* while
Surasura would still refuse it.
"""
import http.client
import json
import socket
import sys
import threading
from types import SimpleNamespace

import pytest

from app import door
from modules import ukai
from modules.ukai import youtube
from modules.youtube_downloader import qt_strings
from tests.test_library_store_support import LANGUAGES

ORIGIN = "chrome-extension://kbmfpngjjgdllneeigpgjifpgocmfgmb"
TOKEN = "U" * 32
LINK = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def _free_port():
    with socket.socket() as s:
        s.bind((door.HOST, 0))
        return s.getsockname()[1]


def _keeper(settings, writes):
    """`SettingsService.set_if` over a plain dict: decide and write in one step; each write recorded."""
    one = threading.Lock()

    def set_if(decide):
        with one:
            changes = dict(decide(dict(settings)) or {})
            settings.update(changes)
            if changes:
                writes.append(changes)
            return changes
    return set_if


@pytest.fixture(params=LANGUAGES)
def door_(request, tmp_path, monkeypatch):
    """The door's Ukai class over a plain settings dict (the downloader switched on, its tick not given), an open
    library of each language, and a stand-in for the window's thread that records the links it is handed."""
    settings = {"enable_youtube_transcripts": True}
    writes, started = [], []
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    ext = door.Extension(ukai.routes(writer=lambda: SimpleNamespace(language=request.param),
                                     settings=lambda: settings, youtube=lambda urls, release: started.append(urls),
                                     change=_keeper(settings, writes), clips=str(tmp_path / "clips")),
                         lambda: (ORIGIN, TOKEN))
    d = door.Door({}, str(tmp_path / "results"), listen=True, extension=ext).start()
    yield SimpleNamespace(door=d, settings=settings, writes=writes, started=started)
    d.stop()


def _ask(d, method, path, body=None, token=TOKEN, origin=ORIGIN, raw=None):
    conn = http.client.HTTPConnection(door.HOST, d.door.ext_port, timeout=30)
    headers = {"Host": f"{door.HOST}:{d.door.ext_port}", "Content-Type": "application/json"}
    if origin:
        headers["Origin"] = origin
    if token is not None:
        headers[door.EXT_TOKEN_HEADER] = token
    data = raw if raw is not None else (None if body is None else json.dumps(body).encode("utf-8"))
    conn.request(method, path, body=data, headers=headers)
    r = conn.getresponse()
    got = json.loads(r.read().decode("utf-8"))
    conn.close()
    return r.status, got


def _tick(d, ticked, **kw):
    return _ask(d, "POST", "/v1/youtube/risk", {"schema": 1, "ticked": ticked}, **kw)


def test_only_the_paired_ukai_reads_or_sets_the_tick(door_):
    """No token, a wrong one, another extension, a web page: refused before the tick is read or written — the OK is
    his alone to give."""
    for kw in ({"token": None}, {"token": "W" * 32}):
        assert _ask(door_, "GET", "/v1/youtube/risk", **kw)[0] == 401
        assert _tick(door_, True, **kw)[0] == 401
    for origin in ("chrome-extension://aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa", "https://www.youtube.com", None):
        assert _tick(door_, True, origin=origin)[0] == 403
    assert door_.writes == [] and "youtube_risk_acknowledged" not in door_.settings


def test_ukai_reads_the_tick_with_the_downloaders_own_words_and_why_send_would_be_refused(door_):
    """One source of the words: the downloader's own label and tip, as its window shows them. `why` is the 409's
    words while a send would still be refused, so Ukai offers *Send* only when it would be taken."""
    status, got = _ask(door_, "GET", "/v1/youtube/risk")
    assert status == 200
    assert got == {"ok": True, "ticked": False, "words": qt_strings.RISK, "tip": qt_strings.RISK_TIP,
                   "note": youtube.RISK_NOTE, "why": youtube.TICK}
    door_.settings["enable_youtube_transcripts"] = False                  # the switch off: the tick alone won't do
    assert _ask(door_, "GET", "/v1/youtube/risk")[1]["why"] == youtube.OFF
    door_.settings.update(enable_youtube_transcripts=True, youtube_risk_acknowledged=True)
    got = _ask(door_, "GET", "/v1/youtube/risk")[1]
    assert (got["ticked"], got["why"]) == (True, None)
    assert door_.writes == [], "a read writes nothing"


def test_a_tick_in_ukai_is_surasuras_own_setting_and_its_links_are_taken_at_once(door_):
    """Before: the send is refused with the kind `risk` (a v8 Ukai offers the tick in place). The tick from Ukai
    writes the downloader's own key, the same one its window and setup write; the very next send is taken. Ukai
    keeps no copy: hello carries nothing of it."""
    status, got = _ask(door_, "POST", "/v1/youtube", {"schema": 1, "urls": [LINK]})
    assert (status, got["kind"], got["why"]) == (409, "risk", youtube.TICK)
    status, got = _tick(door_, True)
    assert status == 200 and (got["ticked"], got["why"]) == (True, None)
    assert door_.settings["youtube_risk_acknowledged"] is True
    assert door_.writes == [{"youtube_risk_acknowledged": True}]
    assert _ask(door_, "POST", "/v1/youtube", {"schema": 1, "urls": [LINK]}) == (200, {"ok": True, "queued": 1})
    assert door_.started == [[LINK]]
    hello = _ask(door_, "GET", "/v1/hello", token=None, origin=None)[1]
    assert hello["contract"] == ukai.CONTRACT >= 8          # (v8 or later)
    assert not any("risk" in key for key in hello) and not any("risk" in key for key in hello["settings"])


def test_an_untick_in_ukai_takes_the_ok_back_and_the_same_tick_twice_writes_once(door_):
    """Ukai's ⚙ box goes both ways, as the downloader's own ⋯ menu does. A tick already held writes nothing."""
    assert _tick(door_, True)[0] == 200
    assert _tick(door_, True)[1]["ticked"] is True
    assert door_.writes == [{"youtube_risk_acknowledged": True}], "the same tick again: no second write"
    status, got = _tick(door_, False)
    assert status == 200 and (got["ticked"], got["why"]) == (False, youtube.TICK)
    assert door_.settings["youtube_risk_acknowledged"] is False
    assert _ask(door_, "POST", "/v1/youtube", {"schema": 1, "urls": [LINK]})[0] == 409
    assert door_.started == []


def test_the_contract_tells_an_unticked_ok_from_the_downloader_being_off(door_):
    """Only the missing tick is the kind `risk`: a switched-off downloader stays `refused` (no tick would help)."""
    door_.settings["enable_youtube_transcripts"] = False
    status, got = _ask(door_, "POST", "/v1/youtube", {"schema": 1, "urls": [LINK]})
    assert (status, got["kind"], got["why"]) == (409, "refused", youtube.OFF)


@pytest.mark.parametrize("body", [{"ticked": True}, {"schema": 2, "ticked": True}, {"schema": 1},
                                  {"schema": 1, "ticked": "yes"}, {"schema": 1, "ticked": 1},
                                  {"schema": 1, "ticked": None}])
def test_a_body_that_isnt_the_contracts_is_a_400_and_writes_nothing(door_, body):
    status, got = _ask(door_, "POST", "/v1/youtube/risk", body)
    assert status == 400 and got["kind"] == "body"
    assert door_.writes == []


def test_a_body_that_isnt_json_is_a_400(door_):
    assert _ask(door_, "POST", "/v1/youtube/risk", raw="ticked".encode("utf-8"))[0] == 400
    assert door_.writes == []


def test_without_the_downloader_there_is_no_tick_to_give(door_, monkeypatch):
    """The downloader's folder gone: 409 with its words (Ukai shows no tick), nothing written."""
    monkeypatch.setitem(sys.modules, "modules.youtube_downloader", None)
    for status, got in (_ask(door_, "GET", "/v1/youtube/risk"), _tick(door_, True)):
        assert (status, got["kind"], got["why"]) == (409, "refused", youtube.ABSENT)
    assert door_.writes == []


def test_the_note_under_ukais_tick_is_a_short_line_of_its_own_about_ukais_videos(door_):
    """Ukai's ⚙ page shows one line of what the OK is for there (Sonic, 2026-12-17: its own short line). The
    downloader's tip's first line named bilibili.tv, which Ukai never sends: the note now names only YouTube and Ukai,
    starts with a glyph, and is short; still Surasura's words (Ukai keeps none of its own)."""
    got = _ask(door_, "GET", "/v1/youtube/risk")[1]
    assert got["note"] == youtube.RISK_NOTE
    assert "bilibili" not in got["note"].lower() and "YouTube" in got["note"] and "Ukai" in got["note"]
    assert not got["note"][0].isalnum() and len(got["note"]) <= 60
    assert got["note"] not in qt_strings.RISK_TIP, "a line of its own, not the tip's"


def test_a_downloader_whose_words_cant_load_takes_no_links_from_ukai(door_, monkeypatch):
    """Its folder there but its own words broken (the tick then can't be shown, nor taken back, from Ukai): the
    downloader reads as absent everywhere Ukai asks — its links refused too, never taken on a tick Ukai can't show."""
    door_.settings["youtube_risk_acknowledged"] = True
    monkeypatch.setattr(youtube, "risk_words", lambda: None)
    status, got = _ask(door_, "POST", "/v1/youtube", {"schema": 1, "urls": [LINK]})
    assert (status, got["kind"], got["why"]) == (409, "refused", youtube.ABSENT)
    assert _ask(door_, "GET", "/v1/youtube/risk")[0] == 409
    assert door_.started == [] and door_.writes == []


def test_with_no_window_to_keep_it_a_tick_is_busy_and_the_read_still_answers():
    """`change` None (no settings service): Ukai keeps its popup's tick unpressed and may try again."""
    get, post = youtube.risk_routes(lambda: {"enable_youtube_transcripts": True}, None)
    assert get(None)["ticked"] is False
    with pytest.raises(door.RouteError) as e:
        post(SimpleNamespace(json=lambda: {"schema": 1, "ticked": True}))
    assert (e.value.status, e.value.kind) == (503, "busy")


def test_the_windows_settings_service_takes_ukais_tick_and_writes_the_downloaders_own_key():
    """The real `SettingsService.set_if` from the door's thread: the next read sees it at once, the file gets the
    downloader's own key, and its listeners hear it (the downloader's window, setup's links box read that key)."""
    from app import settings_manager
    from app.services.settings import SettingsService
    service = SettingsService(delay=0.01)
    heard = []
    service.subscribe(lambda keys: heard.append(set(keys)))
    _get, post = youtube.risk_routes(service.get, service.set_if)
    got = post(SimpleNamespace(json=lambda: {"schema": 1, "ticked": True}))
    assert got["ticked"] is True
    assert service.get()["youtube_risk_acknowledged"] is True, "seen at once, before the write lands"
    assert service.flush(10)
    assert settings_manager.load_settings()["youtube_risk_acknowledged"] is True
    assert any("youtube_risk_acknowledged" in keys for keys in heard)
