# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's three options both ways (UKAI-SYNC-2WAY; Ukai's CONTRACT.md v6 § *Both ways*): *% on the icon*,
*Record by itself* and *Add YouTube videos I open* are the same in Surasura's Settings and in Ukai, the newer change
winning. `hello` carries each option's value and its change time; Ukai's own change comes in on `POST /v1/settings`.

Through the real door's Ukai class (paired), the real Settings row's change (`settings_catalog.change`) and the window's
real settings service (`SettingsService`: its pending changes, its write, its listeners).

What a wrong answer would cost a learner: a box ticked in Ukai that Surasura never shows (or the reverse); an older
change, sent late by a Ukai that was offline, undoing the one he just made; the two sides flipping each other back and
forth; an older Ukai or an older Surasura that stops working; a sync that keeps waking his computer to ask.
"""
import http.client
import json
import socket
import threading
import time
from types import SimpleNamespace

import pytest

from app import door
from modules import ukai
from modules.ukai import say

ORIGIN = "chrome-extension://kbmfpngjjgdllneeigpgjifpgocmfgmb"
TOKEN = "U" * 32
FIELDS = ("badge", "auto_record", "youtube_add")


def _free_port():
    with socket.socket() as s:
        s.bind((door.HOST, 0))
        return s.getsockname()[1]


def _keeper(settings):
    """`SettingsService.set_if` over a plain dict: decide and write in one step (the window's real service:
    `test_the_windows_settings_service_*`)."""
    one = threading.Lock()

    def set_if(decide):
        with one:
            changes = dict(decide(dict(settings)) or {})
            settings.update(changes)
            return changes
    return set_if


@pytest.fixture
def door_(tmp_path, monkeypatch):
    """The door's Ukai class over a plain settings dict, kept as the window's settings service keeps it."""
    settings = {}
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    ext = door.Extension(ukai.routes(writer=lambda: None, settings=lambda: settings, youtube=None,
                                     change=_keeper(settings), clips=str(tmp_path / "clips")), lambda: (ORIGIN, TOKEN))
    d = door.Door({}, str(tmp_path / "results"), listen=True, extension=ext).start()
    yield SimpleNamespace(door=d, settings=settings)
    d.stop()


def _ask(d, method, path, body=None, token=TOKEN, origin=ORIGIN):
    conn = http.client.HTTPConnection(door.HOST, d.door.ext_port, timeout=30)
    headers = {"Host": f"{door.HOST}:{d.door.ext_port}", "Content-Type": "application/json"}
    if origin:
        headers["Origin"] = origin
    if token is not None:
        headers[door.EXT_TOKEN_HEADER] = token
    data = None if body is None else json.dumps(body).encode("utf-8")
    conn.request(method, path, body=data, headers=headers)
    r = conn.getresponse()
    got = json.loads(r.read().decode("utf-8"))
    conn.close()
    return r.status, got


def _hello(d):
    status, got = _ask(d, "GET", "/v1/hello", token=None, origin=None)
    assert status == 200
    return got


def _post(d, **fields):
    """Ukai's post: each field (value, at)."""
    return _ask(d, "POST", "/v1/settings",
                {"schema": 1, "settings": {f: {"value": v, "at": at} for f, (v, at) in fields.items()}})


def _row(row_id):
    from app.qt import settings_catalog as catalog
    return next(r for r in catalog.ROWS if r.id == row_id)


# --- hello ---------------------------------------------------------------------------------------------------------- #
def test_hello_carries_all_three_options_with_their_change_times_and_no_say_by_default(door_):
    """A fresh Surasura has no say on any (null, never changed: 0) — Ukai's own boxes decide, as before. v5's two fields
    stay for an older Ukai, the contract number goes up to 6 (7 since UKAI-PAIR-1, 8 since UKAI-TIDY)."""
    got = _hello(door_)
    assert got["contract"] == ukai.CONTRACT >= 8          # (v8 or later: each keeps the one before)
    assert got["settings"] == {f: {"value": None, "at": 0} for f in FIELDS}
    assert got["auto_record"] is None and got["youtube_add"] is None and "badge" not in got


def test_defaults_have_no_say_and_are_never_a_run():
    from app import analyzer, settings_manager, settings_placement
    d = settings_manager.DEFAULT_SETTINGS
    signed = analyzer.settings_signature(dict(d), "ja")
    for key in say.FIELDS.values():
        assert d[key] == "ukai" and d[say.stamp(key)] == 0
        for k, v in ((key, "off"), (say.stamp(key), 1_765_000_000_000)):
            assert settings_placement.PLACED[k] == "neither"
            assert analyzer.settings_signature(dict(d, **{k: v}), "ja") == signed, f"{k} must never stale a run"


# --- a change in Surasura reaches Ukai --------------------------------------------------------------------------- #
@pytest.mark.parametrize("row_id, field", [("ukai_badge", "badge"), ("ukai_auto_record", "auto_record"),
                                           ("ukai_youtube_add", "youtube_add")])
def test_a_change_on_surasuras_settings_row_carries_its_time_and_reaches_ukais_hello(door_, row_id, field):
    """The row's pick writes its value and the time beside it; the next hello (Ukai's own, no new call) says both."""
    from app.qt import settings_catalog as catalog
    before = say.now_ms()
    changes, update = catalog.change(_row(row_id), door_.settings, "ja", "off")
    assert update is None and changes[row_id] == "off" and before <= changes[row_id + "_at"] <= say.now_ms()
    door_.settings.update(changes)
    got = _hello(door_)["settings"][field]
    assert got == {"value": False, "at": changes[row_id + "_at"]}
    # picking what it already holds writes nothing: no new time, so Ukai is not told again
    assert catalog.change(_row(row_id), door_.settings, "ja", "off") == ({}, None)
    # In Ukai again: Surasura gives its say back, with the time (Ukai keeps its box and never sends an older change)
    door_.settings.update(catalog.change(_row(row_id), door_.settings, "ja", "ukai")[0])
    got = _hello(door_)["settings"][field]
    assert got["value"] is None and got["at"] >= changes[row_id + "_at"]


def test_an_older_ukai_still_hears_surasuras_say_and_a_say_ukai_set_here(door_):
    """A v5 Ukai reads only `auto_record` / `youtube_add`: a value that came from a newer Ukai's post is said there too."""
    assert _post(door_, auto_record=(True, 1_700_000_000_000), youtube_add=(False, 1_700_000_000_000))[0] == 200
    got = _hello(door_)
    assert (got["auto_record"], got["youtube_add"]) == (True, False)


# --- a change in Ukai reaches Surasura ---------------------------------------------------------------------------- #
def test_a_change_made_in_ukai_is_kept_in_surasuras_settings_and_shown_on_its_row(door_):
    at = say.now_ms() - 5000
    status, got = _post(door_, badge=(False, at), youtube_add=(True, at))
    assert status == 200 and got["settings"]["badge"] == {"value": False, "at": at}
    assert got["settings"]["youtube_add"] == {"value": True, "at": at}
    assert got["settings"]["auto_record"] == {"value": None, "at": 0}, "an option not sent is left as it is"
    s = door_.settings
    assert (s["ukai_badge"], s["ukai_badge_at"], s["ukai_youtube_add"], s["ukai_youtube_add_at"]) == ("off", at, "on", at)
    from app.qt import settings_catalog as catalog
    assert catalog.value(_row("ukai_badge"), s, "ja") == "off", "the row shows Ukai's change"
    assert _hello(door_)["settings"]["badge"] == {"value": False, "at": at}, "and the next hello says it back"


def test_a_post_needs_the_pairing(door_):
    assert _ask(door_, "POST", "/v1/settings", {"schema": 1, "settings": {
        "badge": {"value": False, "at": 5}}}, token="X" * 32)[0] == 401
    assert "ukai_badge" not in door_.settings


# --- the newer change wins --------------------------------------------------------------------------------------- #
def test_two_changes_race_and_the_newer_wins_on_either_side(door_):
    """Surasura's change at t2, then Ukai's older one (made at t1 while it couldn't reach Surasura) arrives: Surasura
    keeps its own and answers it, so Ukai takes it. Then Ukai's newer one (t3) wins. The same time twice: nothing
    changes (no flip-flop)."""
    t1, t2, t3 = (say.now_ms() - n for n in (30000, 20000, 10000))
    door_.settings.update(ukai_auto_record="on", ukai_auto_record_at=t2)
    status, got = _post(door_, auto_record=(False, t1))
    assert status == 200 and got["settings"]["auto_record"] == {"value": True, "at": t2}
    assert door_.settings["ukai_auto_record"] == "on"
    got = _post(door_, auto_record=(False, t3))[1]
    assert got["settings"]["auto_record"] == {"value": False, "at": t3} and door_.settings["ukai_auto_record"] == "off"
    got = _post(door_, auto_record=(True, t3))[1]
    assert got["settings"]["auto_record"] == {"value": False, "at": t3}, "a tie keeps what is held"


def test_a_say_from_before_v6_beats_ukais_old_box_but_not_a_change(door_):
    """On / Off set here before v6 has no time: it counts as 1 ms — newer than Ukai's box from before v6 (0, which
    Ukai never sends), older than any change he makes now."""
    door_.settings.update(ukai_youtube_add="off")
    assert _hello(door_)["settings"]["youtube_add"] == {"value": False, "at": 1}
    at = say.now_ms() - 1000
    assert _post(door_, youtube_add=(True, at))[1]["settings"]["youtube_add"] == {"value": True, "at": at}


def test_a_clock_run_ahead_never_wins_for_good(door_):
    """A change time in the future (a clock put back since) is kept as now: Surasura's next change still wins."""
    ahead = say.now_ms() + 86_400_000
    got = _post(door_, badge=(False, ahead))[1]["settings"]["badge"]
    assert got["value"] is False and got["at"] <= say.now_ms()


def test_a_concurrent_pair_of_posts_keeps_the_newer(door_):
    """Two posts at once (the options page and the background): compared and kept one at a time."""
    base = say.now_ms() - 60000
    out = []
    threads = [threading.Thread(target=lambda n=n: out.append(_post(door_, badge=(n % 2 == 0, base + n))))
               for n in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert all(status == 200 for status, _ in out)
    assert (door_.settings["ukai_badge"], door_.settings["ukai_badge_at"]) == ("off", base + 7)


# --- bodies it can't take ---------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("body", [
    {}, {"schema": 2, "settings": {"badge": {"value": True, "at": 5}}}, {"schema": 1}, {"schema": 1, "settings": {}},
    {"schema": 1, "settings": []}, {"schema": 1, "settings": {"badge": {"value": "on", "at": 5}}},
    {"schema": 1, "settings": {"badge": {"value": None, "at": 5}}},
    {"schema": 1, "settings": {"badge": {"value": True, "at": 0}}},
    {"schema": 1, "settings": {"badge": {"value": True, "at": True}}},
    {"schema": 1, "settings": {"badge": {"value": True, "at": 1.5}}},
    {"schema": 1, "settings": {"badge": True}},
])
def test_a_body_it_cant_take_is_400_and_changes_nothing(door_, body):
    status, got = _ask(door_, "POST", "/v1/settings", body)
    assert status == 400 and got["ok"] is False
    assert not door_.settings


def test_an_option_this_surasura_doesnt_know_is_let_go(door_):
    """A newer Ukai's option: the rest of its post is still kept."""
    at = say.now_ms() - 1000
    status, got = _post(door_, badge=(True, at), subtitles_size=(True, at))
    assert status == 200 and "subtitles_size" not in got["settings"] and door_.settings["ukai_badge"] == "on"


def test_with_no_window_to_keep_it_a_post_answers_busy(tmp_path, monkeypatch):
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    ext = door.Extension(ukai.routes(writer=lambda: None, settings=lambda: {}, youtube=None), lambda: (ORIGIN, TOKEN))
    d = SimpleNamespace(door=door.Door({}, str(tmp_path / "results"), listen=True, extension=ext).start())
    try:
        assert _post(d, badge=(True, 5))[0] == 503
    finally:
        d.door.stop()


# --- the window's real settings service -------------------------------------------------------------------------- #
def test_requests_ukai_already_makes_bring_surasuras_change_too(door_):
    """The minute's look for clips (`GET /v1/jobs`, while Record by itself is on) and the episode line's figures carry
    `settings`: an Off picked here reaches Ukai's background without a request of its own (no library open: the
    figures answer busy, nothing else)."""
    door_.settings.update(ukai_auto_record="off", ukai_auto_record_at=1_765_000_000_000)
    status, got = _ask(door_, "GET", "/v1/jobs")
    assert status == 200 and got["jobs"] == [] and got["settings"]["auto_record"] == {"value": False,
                                                                                       "at": 1_765_000_000_000}
    assert _ask(door_, "GET", "/v1/stats/youtube/k3GuCkTa3V4")[0] == 503


# --- every change here carries its time ------------------------------------------------------------------------- #
def test_an_undo_or_a_reset_writes_the_old_value_with_a_new_time_so_ukai_follows_it():
    """*✓ Saved*'s Undo writes the keys back as they were, the old time with them: written so, Ukai's newer time would
    win at its next hello and the Undo would come undone. `ukai_stamped` (the page's every write) stamps it now."""
    from app import settings_manager as sm
    held = {"ukai_badge": "on", "ukai_badge_at": 1_765_000_000_900}
    undo = {"ukai_badge": "off", "ukai_badge_at": 1_765_000_000_000}
    out = sm.ukai_stamped(held, undo)
    assert out["ukai_badge"] == "off" and out["ukai_badge_at"] > held["ukai_badge_at"]
    assert undo["ukai_badge_at"] == 1_765_000_000_000, "the caller's dict is left as it is"
    assert sm.ukai_stamped(held, {"ukai_badge": "on", "theme": "dark"}) == {"ukai_badge": "on", "theme": "dark"}, \
        "the same value again: no new time"


def test_a_clock_set_back_still_makes_a_change_here_the_newer():
    from app import settings_manager as sm
    ahead = say.now_ms() + 3_600_000                    # held from before the clock went back an hour
    out = sm.ukai_stamped({"ukai_youtube_add": "on", "ukai_youtube_add_at": ahead}, {"ukai_youtube_add": "off"})
    assert out["ukai_youtube_add_at"] == ahead + 1


def test_the_settings_page_stamps_every_write_undo_and_reset_included():
    """The page's one write (`SettingsPage._write`: a pick, its Undo, *Reset section* and its Undo) goes through
    `ukai_stamped`."""
    import inspect
    from app.qt import settings_page
    src = inspect.getsource(settings_page.SettingsPage._write)
    assert "settings_manager.ukai_stamped(settings, changes)" in src.split("self.store.set(changes)")[0]


def test_an_imported_settings_file_is_a_change_made_now_for_ukais_options(tmp_path):
    """An older export holding On, imported after a later Off: On with the import's time (else Ukai's later Off would
    win at its next hello and undo the import). An option the import leaves as it is keeps its time."""
    from app import settings_manager as sm
    from app.services import settings_io
    sm.save_keys({"ukai_badge": "on", "ukai_badge_at": 1_765_000_000_000,
                  "ukai_youtube_add": "off", "ukai_youtube_add_at": 1_765_000_000_500})
    out = str(tmp_path / settings_io.default_name())
    assert settings_io.export(out).ok
    later = say.now_ms() - 1000                         # his Off since, from Ukai; Add YouTube's Off said again there
    sm.save_keys({"ukai_badge": "off", "ukai_badge_at": later, "ukai_youtube_add_at": later})
    before = say.now_ms()
    assert settings_io.apply(settings_io.read(out, isdir=lambda p: True)).ok
    held = sm.load_settings()
    assert held["ukai_badge"] == "on" and held["ukai_badge_at"] >= before
    assert (held["ukai_youtube_add"], held["ukai_youtube_add_at"]) == ("off", later), "never the export's older time"


def test_a_pick_on_the_window_while_ukais_post_is_compared_is_never_lost():
    """`set_if` holds the service while the post compares: the window's pick (newer) waits and lands after it, so the
    pick wins — never the post's older value written over it."""
    from app.services.settings import SettingsService
    service = SettingsService(delay=0.01)
    take = say.route(service.set_if)
    picked = threading.Event()
    t_u = say.now_ms() - 5000
    pick = {"ukai_badge": "off", "ukai_badge_at": say.now_ms()}
    window = threading.Thread(target=lambda: (service.set(pick), picked.set()))

    def slow_json():
        return {"schema": 1, "settings": {"badge": {"value": True, "at": t_u}}}
    original_now = say.now_ms

    def now_and_press():
        if not window.is_alive() and not picked.is_set():
            window.start()
            assert not picked.wait(0.3), "the window's set came in between the post's read and its write"
        return original_now()
    say.now_ms = now_and_press
    try:
        take(SimpleNamespace(json=slow_json))
    finally:
        say.now_ms = original_now
    window.join(5)
    assert picked.is_set() and service.get()["ukai_badge"] == "off", "the newer pick holds"
    assert service.flush(10)


def test_the_windows_settings_service_shows_ukais_change_at_once_writes_it_and_tells_the_settings_page():
    """`SettingsService.set` from the door's thread: the very next read sees it (a second post right after compares
    with it), the file gets it, and its listeners hear the keys — the window's `settings_written`, which redraws the
    Settings rows showing them."""
    from app import settings_manager
    from app.services.settings import SettingsService
    service = SettingsService(delay=0.01)
    heard = []
    service.subscribe(lambda keys: heard.append(set(keys)))
    take = say.route(service.set_if)
    at = say.now_ms() - 1000
    call = SimpleNamespace(json=lambda: {"schema": 1, "settings": {"auto_record": {"value": True, "at": at}}})
    assert take(call)["settings"]["auto_record"] == {"value": True, "at": at}
    assert service.get()["ukai_auto_record"] == "on", "seen at once, before the write lands"
    older = SimpleNamespace(json=lambda: {"schema": 1, "settings": {"auto_record": {"value": False, "at": at - 1}}})
    assert take(older)["settings"]["auto_record"]["value"] is True
    assert service.flush(10)
    held = settings_manager.load_settings()
    assert (held["ukai_auto_record"], held["ukai_auto_record_at"]) == ("on", at)
    assert any({"ukai_auto_record", "ukai_auto_record_at"} <= keys for keys in heard)


# --- no timer, no thread, no request of Surasura's ---------------------------------------------------------------- #
def test_the_sync_starts_no_timer_and_no_thread(monkeypatch):
    """Sonic: it must not keep waking up to ask. hello and the post answer and are done: neither starts a timer or a
    thread (a test that fails if one is added)."""
    def refuse(*_a, **_k):
        raise AssertionError("a timer or a thread was started")
    settings = {}
    routes = ukai.routes(writer=lambda: None, settings=lambda: settings, youtube=None, change=_keeper(settings))
    monkeypatch.setattr(threading.Thread, "start", refuse)
    monkeypatch.setattr(threading, "Timer", refuse)
    monkeypatch.setattr(time, "sleep", refuse)
    routes["GET /v1/hello"](None)
    call = SimpleNamespace(json=lambda: {"schema": 1, "settings": {"badge": {"value": False, "at": 1000}}})
    assert routes["POST /v1/settings"](call)["settings"]["badge"] == {"value": False, "at": 1000}
