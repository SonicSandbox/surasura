# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's watch-time log (UKAI-YT-AUTO-3; `POST /v1/watch-log`): his watch sessions of videos in a library's
language, kept locally beside that language's library store for a later immersion time — no reader UI yet.

On a real migrated library of each language, through the real door's Ukai class (paired), with Japanese titles'
real video ids (the Y1 probe's YouTube videos; a Netflix and a Disney+ id as their players' addresses carry them).

What a wrong answer would cost a learner: his watching counted twice when a report is sent again; a log that leaks
what he watches (into Send report's zip, User Files or the data folder); a log that needs the library open, or
*Add YouTube videos I open* on, to count; a broken body that writes half its sessions.
"""
import http.client
import json
import os
import socket
import sqlite3
import time

import pytest

from app import door
from modules import ukai
from modules.ukai import watch_log
from tests.test_library_store_support import LANGUAGES, migrated, roots

ORIGIN = "chrome-extension://kbmfpngjjgdllneeigpgjifpgocmfgmb"
TOKEN = "U" * 32
NOW_MS = int(time.time() * 1000)
YUKKURI = "3QQAOfnEcJg"                 # 【ゆっくり解説】… (the Y1 probe's)
DUBBED = "rilgdFUWzt8"
NETFLIX = "81234567"
DISNEY = "0f6d2e2a-6a4b-4c1e-9d8e-3b5a7c9e1f20"


def _free_port():
    with socket.socket() as s:
        s.bind((door.HOST, 0))
        return s.getsockname()[1]


@pytest.fixture(params=LANGUAGES)
def door_(request, tmp_path, monkeypatch):
    """A real library of the language and the door's Ukai class with NO library open in the window (`writer` None)
    and *Add YouTube videos I open* off: the log needs neither."""
    language = request.param
    store = migrated(language)
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    ext = door.Extension(ukai.routes(writer=lambda: None, settings=lambda: {"ukai_youtube_add": "off"}, youtube=None),
                         lambda: (ORIGIN, TOKEN))
    d = door.Door({}, str(tmp_path / "results"), listen=True, extension=ext).start()
    d.language = language
    yield d
    d.stop()
    store.close()


def _post(d, body, token=TOKEN, origin=ORIGIN):
    conn = http.client.HTTPConnection(door.HOST, d.ext_port, timeout=30)
    headers = {"Host": f"{door.HOST}:{d.ext_port}", "Content-Type": "application/json", "Origin": origin}
    if token is not None:
        headers[door.EXT_TOKEN_HEADER] = token
    conn.request("POST", "/v1/watch-log", body=json.dumps(body, ensure_ascii=False).encode("utf-8"), headers=headers)
    r = conn.getresponse()
    got = json.loads(r.read().decode("utf-8"))
    conn.close()
    return r.status, got


def _session(site="youtube", video=YUKKURI, language="ja", start=NOW_MS - 600000, seconds=312.4):
    return {"site": site, "video": video, "language": language, "start": start, "seconds": seconds}


def _rows(language):
    if not os.path.isfile(watch_log.path(language)):
        return []
    conn = sqlite3.connect(watch_log.path(language))
    try:
        return conn.execute("SELECT content_key, started_ms, seconds FROM sessions ORDER BY started_ms").fetchall()
    finally:
        conn.close()


def test_sessions_are_kept_beside_the_store_keyed_as_the_stores_pairings_and_a_resend_never_counts_twice(door_):
    """One row per session, its key the store's own pairing key (a video in the library joins its item). The same
    report sent again (its answer lost) rewrites the same rows; a later report of the same session (its tab hidden,
    then left) replaces its seconds."""
    lang = door_.language
    if lang not in ukai.libraries():
        pytest.skip("no library of this language")
    body = {"schema": 1, "sessions": [_session(language=lang), _session("netflix", NETFLIX, lang, NOW_MS - 300000, 1500),
                                      _session("disneyplus", DISNEY, lang, NOW_MS - 100000, 45)]}
    assert _post(door_, body) == (200, {"ok": True, "kept": 3, "skipped": 0})
    assert _post(door_, body) == (200, {"ok": True, "kept": 3, "skipped": 0})
    later = dict(body["sessions"][0], seconds=900)
    assert _post(door_, {"schema": 1, "sessions": [later]}) == (200, {"ok": True, "kept": 1, "skipped": 0})
    assert _rows(lang) == [(f"youtube:{YUKKURI}", NOW_MS - 600000, 900.0), (f"netflix:{NETFLIX}", NOW_MS - 300000, 1500.0),
                           (f"disneyplus:{DISNEY}", NOW_MS - 100000, 45.0)]
    assert watch_log.total(lang) == (2445.0, 3)
    assert watch_log.total(lang, since_ms=NOW_MS - 200000) == (45.0, 1)
    folder = os.path.dirname(watch_log.path(lang))
    assert os.path.basename(folder) == "index" and any(n.startswith(f"library_{lang}_") for n in os.listdir(folder))


def test_a_session_of_a_language_with_no_library_is_let_go(door_):
    """Only a library's language is logged: Ukai sends Japanese now, and a learner with only a Chinese library keeps
    nothing of it."""
    other = "zh" if door_.language == "ja" else "ja"
    have = set(ukai.libraries())
    status, got = _post(door_, {"schema": 1, "sessions": [_session(language=other)]})
    assert status == 200 and got["kept"] == (1 if other in have else 0)
    assert (_rows(other) != []) == (other in have)


@pytest.mark.parametrize("session", [
    _session(site="vimeo"),
    _session(video="../../x.db"),
    _session(video="ｋ３ＧｕＣｋＴａ３Ｖ４"),                 # full-width: not an id
    _session(site="netflix", video=YUKKURI),
    _session(language="en"),
    _session(start=NOW_MS / 1000),                          # seconds, not milliseconds
    _session(start=NOW_MS + 7 * 86400000),
    _session(start=True),
    _session(seconds=0),
    _session(seconds=-3),
    _session(seconds=1e300),
    _session(seconds="312"),
    "a session",
])
def test_a_session_the_contract_doesnt_take_is_skipped_and_the_reports_others_kept(door_, session):
    """One bad session (a clock gone wrong, a bad id) never costs the report's good ones: Ukai lets a 400's whole batch
    go, so it is skipped and counted, and the good one is kept."""
    lang = door_.language
    if lang not in ukai.libraries():
        pytest.skip("no library of this language")
    status, got = _post(door_, {"schema": 1, "sessions": [_session(language=lang), session]})
    assert (status, got) == (200, {"ok": True, "kept": 1, "skipped": 1})
    assert _rows(lang) == [(f"youtube:{YUKKURI}", NOW_MS - 600000, 312.4)]


@pytest.mark.parametrize("body", [{"schema": 2, "sessions": [_session()]}, {"schema": 1, "sessions": []},
                                  {"schema": 1, "sessions": [_session()] * (watch_log.MAX_SESSIONS + 1)},
                                  {"schema": 1}])
def test_a_report_of_no_sessions_too_many_or_another_schema_is_a_400(door_, body):
    assert _post(door_, body)[0] == 400


def test_the_log_needs_the_pairing(door_):
    assert _post(door_, {"schema": 1, "sessions": [_session()]}, token="W" * 32)[0] == 401
    assert _post(door_, {"schema": 1, "sessions": [_session()]}, origin="https://www.youtube.com")[0] == 403
    assert _rows(door_.language) == []


def test_send_reports_zip_never_takes_the_log_and_it_lives_outside_user_files_and_the_data_folder(door_):
    """The zip is a list of named files plus the logs folder (`report.plan`): the watch log is in neither."""
    from app import report
    lang = door_.language
    assert _post(door_, {"schema": 1, "sessions": [_session(language=lang)]})[1]["kept"] == 1
    log = os.path.normcase(os.path.abspath(watch_log.path(lang)))
    p = report.plan(lang, include_results=True)
    names = [e.name for e in p.entries]
    sources = [os.path.normcase(os.path.abspath(e.source)) for e in p.entries if getattr(e, "source", None)]
    assert not any("watch" in n for n in names) and log not in sources
    data_dir, user_files = roots(lang)
    for folder in (data_dir, user_files):
        assert not log.startswith(os.path.normcase(os.path.abspath(folder)) + os.sep)


def test_no_log_yet_reads_as_nothing(door_):
    assert watch_log.total(door_.language) == (0.0, 0)


def test_the_log_goes_where_its_store_goes_on_a_move_and_a_start_over(door_):
    """Keyed by the data folder's path as the store is: *Move my library* carries it (`library_move._keyed`), and
    *Start over* counts it this install's own (moved aside with the store, never left for a fresh library)."""
    from app import library_move, library_store, path_utils
    lang = door_.language
    assert _post(door_, {"schema": 1, "sessions": [_session(language=lang)]})[0] == 200
    log = watch_log.path(lang)
    assert log == library_store.watch_log_path(lang, path_utils.get_data_path(lang))
    library = path_utils.get_user_data_path()
    assert ("watch_log", library_store.watch_log_path(lang, os.path.join(library, "data", lang))) in \
        library_move._keyed(library, lang)
    if os.path.isfile(log):
        part = [p for p in path_utils.profile_parts() if os.path.normcase(p["path"]) == os.path.normcase(log)]
        assert [(p["role"], p["start_over"]) for p in part] == [("library_store", path_utils.MOVES)]
