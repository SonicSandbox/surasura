# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's watch-first flow (UKAI-WATCH-FIRST, Ukai's CONTRACT.md v13; Sonic 12-18 A–C, OPEN 70): ▶'s page adds a
video it studies (`study/cards` with `place: false`, land only), and Ukai's finish (`POST /v1/study/<site>/<id>/
finished`: reached 90 % with 60 % really played) marks a studied video ✓ Done with its cards first (the pin, its change
following the watch's: one Undo) — or, not studied, sends it to 🏁 Finished.

On a real migrated library of each language (Japanese and Chinese show names and real subtitle lines from
tests/Test Resources), the window's real writer (`moves.Writer`: set_watched, pin, finish, undo), through the real
door's Ukai class; the window's half (`qt_youtube.finished`) given a stand-in for the drag controller that hands each
ticket's command to that writer and tells it saved as the window's does.

What a wrong answer would cost a learner: a video he studied and finished left where it was (his cards not first); a
finish he can't take back with one Undo; a video marked done while the setting is off; a seek to the end counted as
watching it; a second finish pinning twice; a short watch throwing out a video he studied.
"""
import http.client
import json
import os
import socket
import time
from types import SimpleNamespace

import pytest

from app import door, library_store as ls
from app.qt import drag
from app.qt.strings import MOVE_WORDS as WORDS
from app.services import moves as M
from modules import ukai
from modules.ukai import qt_youtube, study, subtitles, youtube
from modules.ukai.tests.test_score import lines_of
from tests import services_helpers as h
from tests.test_library_store_support import LANGUAGES, migrated, names, roots

ORIGIN = "chrome-extension://kbmfpngjjgdllneeigpgjifpgocmfgmb"
TOKEN = "U" * 32
VIDEO = "k3GuCkTa3V4"
NF = "81590001"                         # a Netflix episode not in the library (its lines: the real test subtitle)
ON = {"enable_youtube_transcripts": True, "youtube_risk_acknowledged": True, "placing_rules": {}}
DONE = {"schema": 1, "reach": 0.93, "covered": 1312.4, "length": 1420, "at": None}


def _free_port():
    with socket.socket() as s:
        s.bind((door.HOST, 0))
        return s.getsockname()[1]


class _Moves:
    """The drag controller as `qt_youtube.finished` uses it: `_give(ticket, command, toast)` hands the command to the
    real writer; the writer's `on_saved` sets the ticket's change and runs what waited for it (`then`), as
    `DragController._saved` does."""

    def __init__(self):
        self.writer, self.tickets, self.given, self.toasts = None, [], [], []

    def _give(self, ticket, command, toast=True):
        self.tickets.append(ticket)
        self.given.append(ticket)
        if toast:
            self.toasts.append(ticket)
        return command(ticket)

    def _settle_ticket(self, ticket):
        if ticket in self.tickets:
            self.tickets.remove(ticket)

    def saved(self, change, label):
        if isinstance(label, drag.Ticket):
            label.change = change
            then, label.then = label.then, None
            if then is not None:
                then()
            self._settle_ticket(label)


@pytest.fixture(params=LANGUAGES)
def lib(request, tmp_path, monkeypatch):
    """A real library, the window's real writer behind the door's Ukai class, and the window's half of the finish run
    as the bridge would (queued on the window's thread: here at once, on the door's)."""
    language = request.param
    store = migrated(language)
    data_dir, uf = roots(language)
    moves = _Moves()
    writer = M.Writer(ls.StoreOpener(language, data_dir, uf, role="window"), language, words=WORDS, retry=0.05,
                      journal_file=M.journal_path(language), on_saved=moves.saved)
    writer.start()
    moves.writer = writer
    settings = dict(ON)
    jobs, started = [], []
    shell = SimpleNamespace(moves=moves)

    def finished(job):
        jobs.append(job)
        qt_youtube.finished(shell, job)

    def start(urls, release, *more):
        started.append((urls, more))
        release()
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    monkeypatch.setattr(study, "_FINISHING", {})
    ext = door.Extension(ukai.routes(writer=lambda: writer, settings=lambda: settings, youtube=start,
                                     finished=finished), lambda: (ORIGIN, TOKEN))
    d = door.Door({}, str(tmp_path / "results"), listen=True, extension=ext).start()
    yield SimpleNamespace(door=d, store=store, writer=writer, language=language, settings=settings, jobs=jobs,
                          moves=moves, started=started, data_dir=data_dir)
    d.stop()
    writer.finish(time.monotonic() + 5)
    store.close()


def _ask(lib, method, path, body=None):
    conn = http.client.HTTPConnection(door.HOST, lib.door.ext_port, timeout=30)
    headers = {"Host": f"{door.HOST}:{lib.door.ext_port}", "Content-Type": "application/json", "Origin": ORIGIN,
               door.EXT_TOKEN_HEADER: TOKEN}
    data = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
    conn.request(method, path, body=data, headers=headers)
    r = conn.getresponse()
    got = json.loads(r.read().decode("utf-8"))
    conn.close()
    if r.status == 200:
        got.pop("ok", None)                 # (the door's own mark on every 200)
    return r.status, got


def _finish(lib, site, video, **kw):
    return _ask(lib, "POST", f"/v1/study/{site}/{video}/finished", dict(DONE, language=lib.language, **kw))


def _row(lib, item):
    with lib.store._reading():
        return lib.store.item(item)


def _settled(lib, item=None):
    """The writer idle, and (`item`) its pin landed: the pin is given as the watch's change lands (`then`), so the
    writer may be idle a moment between the two."""
    assert h.until(lambda: lib.writer.idle(1) and (item is None or _row(lib, item)["pinned"] is not None))


def _netflix_in(lib):
    """A real subtitle (the language's test episode) landed as Ukai's Netflix subtitle lands -> its item id."""
    sub = subtitles.subtitle({"schema": 1, "site": "netflix", "video_id": NF, "language": lib.language,
                              "url": f"https://www.netflix.com/watch/{NF}", "title": names(lib.language)[3],
                              "cues": lines_of(lib.language)})
    _added, item = subtitles.take_in(lib.writer, sub, {})
    assert item is not None
    return item


# --- the finish rule and the body ---------------------------------------------------------------------------------- #
@pytest.mark.parametrize("change, why", [
    ({"reach": 0.5}, "not finished"),                      # stopped half way
    ({"covered": 0.59 * 1420}, "not finished"),            # a seek to the end: reached, but too little played
    ({"length": -3}, "length"), ({"reach": float("nan")}, "reach"), ({"covered": True}, "covered"),
    ({"schema": 2}, "schema"), ({"studied": "yes"}, "studied"), ({"language": "fr"}, "language"),
    ({"reach": 2.0}, "reach")])
def test_a_body_that_isnt_a_finish_is_400_and_nothing_is_written(lib, change, why):
    # one rule (FINISH_REACH, FINISH_COVERED), checked again door-side: never a seek or a bad number taken as a watch
    item = _netflix_in(lib)
    body = dict(DONE, **dict({"language": lib.language}, **change))
    if change.get("reach") != change.get("reach"):          # (NaN: json writes it, the door's parser refuses it)
        body["reach"] = "NaN"
    status, got = _ask(lib, "POST", f"/v1/study/netflix/{NF}/finished", body)
    assert status == 400 and got["kind"] == "body" and why in got["why"], got
    assert lib.jobs == [] and not _row(lib, item)["watched"]


def test_the_rule_is_ninety_percent_reached_and_sixty_percent_played():
    ok = dict(DONE)
    assert study.finish_of(ok)["studied"] is True                      # (an older Ukai's body: studied by default)
    assert study.finish_of(dict(ok, reach=0.9, covered=0.6 * 1420))["reach"] == 0.9    # the edges count
    for bad in (dict(ok, reach=0.8999), dict(ok, covered=0.5999 * 1420)):
        with pytest.raises(ValueError):
            study.finish_of(bad)
    assert (study.FINISH_REACH, study.FINISH_COVERED) == (0.9, 0.6)     # (Ukai's test mirrors these two)


# --- a studied video: ✓ Done + its cards first, one Undo ----------------------------------------------------------- #
def test_a_studied_video_finished_is_marked_done_and_pinned_and_one_undo_takes_both_back(lib):
    # a Netflix episode Ukai brought in, studied with ▶ and watched to its end: found by its pairing (`stats.item_of`)
    item = _netflix_in(lib)
    assert h.until(lambda: lib.writer.idle(1))
    status, got = _finish(lib, "netflix", NF)
    assert status == 200 and got == {"done": True, "item": item, "watched": True, "pinned": True}, got
    _settled(lib, item)
    row = _row(lib, item)
    assert row["watched"] and row["pinned"] is not None, row
    assert item in [p.item_id for p in lib.store.pinned()]
    tier = row["tier"]
    # one toast (the watch's) with 🃏 Mine it too (no card made or asked), the pin riding it
    assert [t.text for t in lib.moves.toasts] == [study.FINISHED_DONE.format(title=row["title"])]
    assert lib.moves.toasts[0].buttons and lib.moves.toasts[0].buttons[0][0] == study.MINE_TOO
    first, then = lib.moves.given
    assert then.follows is first and then.rides and then.change is not None
    assert then.change.follows is first.change and first.change.follow_up is then.change
    # the toast's Undo (the watch's change): both taken back, the item still in the library where it was
    lib.writer.undo(first.change)
    assert h.until(lambda: lib.writer.idle(1))
    row = _row(lib, item)
    assert not row["watched"] and row["pinned"] is None and row["tier"] == tier, row


def test_already_watched_and_pinned_does_nothing_and_says_so(lib):
    item = _netflix_in(lib)
    lib.writer.set_watched([item])
    lib.writer.pin([item])
    assert h.until(lambda: lib.writer.idle(1))
    status, got = _finish(lib, "netflix", NF)
    assert status == 200 and got == {"done": True, "item": item, "watched": False, "pinned": False}, got
    assert lib.jobs == [] and lib.moves.toasts == []


def test_watched_already_pins_alone_and_mine_it_too_only_without_cards(lib):
    item = _netflix_in(lib)
    lib.writer.set_watched([item])
    lib.writer.ask_mining([item])                           # (*Mine it too* asked: no second offer)
    assert h.until(lambda: lib.writer.idle(1))
    status, got = _finish(lib, "netflix", NF)
    assert got == {"done": True, "item": item, "watched": False, "pinned": True}, got
    assert h.until(lambda: lib.writer.idle(1))
    assert _row(lib, item)["pinned"] is not None
    assert len(lib.moves.toasts) == 1 and lib.moves.toasts[0].buttons == ()


def test_the_setting_off_writes_nothing_and_ukai_forgets_it(lib):
    item = _netflix_in(lib)
    lib.settings[study.SETTING] = False
    status, got = _finish(lib, "netflix", NF)
    assert (status, got) == (200, {"off": True}) and lib.jobs == []
    assert not _row(lib, item)["watched"] and _row(lib, item)["pinned"] is None


def test_a_finish_sent_again_while_the_first_is_queued_queues_one_pair(lib):
    item = _netflix_in(lib)
    calls = []
    real = lib.writer.set_watched
    lib.writer.set_watched = lambda *a, **k: calls.append(a) or real(*a, **k)
    _s1, one = _finish(lib, "netflix", NF)
    _s2, two = _finish(lib, "netflix", NF)                  # (before the writer took the first, or after: one pair)
    assert one["done"] and two["done"] and len(calls) == 1 and len(lib.jobs) == 1, (one, two)


def test_hello_says_contract_13_and_the_setting(lib):
    status, got = _ask(lib, "GET", "/v1/hello")
    assert status == 200 and got["contract"] == 13 and got["watch_first"] is True
    lib.settings[study.SETTING] = False
    assert _ask(lib, "GET", "/v1/hello")[1]["watch_first"] is False


def test_no_library_another_language_or_no_window_is_busy_and_kept(lib, monkeypatch):
    _netflix_in(lib)
    other = "zh" if lib.language == "ja" else "ja"
    status, got = _ask(lib, "POST", f"/v1/study/netflix/{NF}/finished", dict(DONE, language=other))
    assert status == 503 and got["kind"] == "busy" and lib.jobs == []
    held = study.finished_route(lambda: None, lambda: {}, lambda job: None)
    post = next(iter(held.values()))
    with pytest.raises(door.RouteError) as e:
        post(SimpleNamespace(groups=("netflix", NF), json=lambda limit=None: dict(DONE), note=None))
    assert e.value.status == 503
    post = next(iter(study.finished_route(lambda: lib.writer, lambda: {}, None).values()))
    with pytest.raises(door.RouteError) as e:               # no window to give it to: kept by Ukai, sent again
        post(SimpleNamespace(groups=("netflix", NF), json=lambda limit=None: dict(DONE, language=lib.language),
                             note=None))
    assert e.value.status == 503 and study._FINISHING == {}


# --- not in the library: landed first ------------------------------------------------------------------------------- #
def test_a_studied_netflix_title_not_in_lands_from_its_kept_score_then_is_done_and_pinned(lib, monkeypatch):
    monkeypatch.setattr(study, "SCORES", study.Scores())
    study.SCORES.put((lib.language, "netflix", NF), {"study": True}, title=names(lib.language)[5],
                     body={"language": lib.language, "cues": [tuple(c) for c in lines_of(lib.language)]})
    status, got = _finish(lib, "netflix", NF)
    assert status == 200 and got["done"] and got["watched"] and got["pinned"], got
    item = got["item"]
    _settled(lib, item)
    row = _row(lib, item)
    assert row["watched"] and row["pinned"] is not None and row["tier"] == "arrivals", row


def test_not_in_with_no_text_is_none_and_never_starts_a_download(lib, monkeypatch):
    # a finish is no press: it lands a title only from text Surasura already has (the body's captions, the kept
    # score's cues) — never the downloader's run (yt-dlp is a press's or Add-YouTube-videos-I-open's, behind its tick)
    monkeypatch.setattr(study, "SCORES", study.Scores())
    assert _finish(lib, "netflix", NF)[1] == {"none": True, "why": study.NOT_IN}
    lib.settings["youtube_risk_acknowledged"] = True          # a studied YouTube video, no captions kept, the tick given
    status, got = _finish(lib, "youtube", VIDEO)
    assert (status, got) == (200, {"none": True, "why": study.NOT_IN}), got
    # its score came from a download (rung 3: no cues kept in the body): still no run started
    study.SCORES.put((lib.language, "youtube", VIDEO), {"study": True}, title=names(lib.language)[7],
                     body={"language": lib.language, "title": names(lib.language)[7]}, source="download")
    assert _finish(lib, "youtube", VIDEO)[1] == {"none": True, "why": study.NOT_IN}
    # kept page cues in another language than the library's: not usable, and no run for them either
    other = "zh" if lib.language == "ja" else "ja"
    study.SCORES.put((lib.language, "youtube", VIDEO), {"study": True}, title=names(lib.language)[7],
                     body={"language": other, "cues": [tuple(c) for c in lines_of(other)], "source": "page", "asr": False})
    assert _finish(lib, "youtube", VIDEO)[1] == {"none": True, "why": study.NOT_IN}
    assert lib.started == [] and lib.jobs == []


def test_a_studied_youtube_video_scored_from_its_page_lands_from_those_captions_no_download(lib, monkeypatch):
    # UKAI-CAPTIONS' landing: the run gets the captions (no yt-dlp, no tick, no hold) — here the window's run is the
    # downloader's writing of them, then the register as `_from_page` lands them
    from modules.ukai import captions as page
    from app.qt import windows
    monkeypatch.setattr(study, "SCORES", study.Scores())
    lib.settings["youtube_risk_acknowledged"] = False         # (captions need no tick)
    cues = [tuple(c) for c in lines_of(lib.language)]
    study.SCORES.put((lib.language, "youtube", VIDEO), {"study": True}, title=names(lib.language)[7],
                     body={"language": lib.language, "cues": cues, "source": "page", "asr": False})

    def start(urls, release, auto, caps):
        assert auto is False and caps["video"] == VIDEO and caps["hear"] is False
        info, text, side = page.transcript(caps, lib.language)
        path = page.write(page.place(lib.data_dir, caps), text, side)
        lib.writer.register([path], lambda p: windows.youtube_record(p, lib.language), rules={})
        release()
    monkeypatch.setitem(study.SEND, "start", start)
    status, got = _finish(lib, "youtube", VIDEO)
    assert status == 200 and got["done"], got
    _settled(lib, got["item"])


# --- not studied (OPEN 70's browser half): 🏁 Finished --------------------------------------------------------------- #
def test_a_video_watched_to_its_end_not_studied_goes_to_finished_with_undo(lib):
    item = _netflix_in(lib)
    status, got = _finish(lib, "netflix", NF, studied=False)
    assert status == 200 and got == {"done": True, "item": item, "finished": True}, got
    assert h.until(lambda: lib.writer.idle(1))
    assert _row(lib, item)["tier"] == "graduated"
    assert [t.text for t in lib.moves.toasts] == [study.TO_FINISHED.format(title=_row(lib, item)["title"])]
    assert _finish(lib, "netflix", NF, studied=False)[1] == {"done": True, "item": item, "finished": False}
    lib.writer.undo(lib.moves.given[0].change)
    assert h.until(lambda: lib.writer.idle(1))
    assert _row(lib, item)["tier"] == "arrivals"


def test_not_studied_ignores_the_watch_first_setting(lib):
    # the setting is watch-first's (✓ Done + pin); Sonic's one rule for a finished video stands on its own
    item = _netflix_in(lib)
    lib.settings[study.SETTING] = False
    assert _finish(lib, "netflix", NF, studied=False)[1]["finished"] is True


def test_in_removed_is_none(lib):
    item = _netflix_in(lib)
    lib.writer.remove([item])
    assert h.until(lambda: lib.writer.idle(1))
    assert _finish(lib, "netflix", NF)[1] == {"none": True, "why": study.REMOVED}
    assert lib.jobs == []


# --- + Add to my library: study/cards with place false --------------------------------------------------------------- #
def test_add_to_my_library_lands_it_without_placing_and_names_its_tier(lib, monkeypatch):
    monkeypatch.setattr(study, "SCORES", study.Scores())
    study.SCORES.put((lib.language, "netflix", NF), {"study": True}, title=names(lib.language)[5],
                     body={"language": lib.language, "cues": [tuple(c) for c in lines_of(lib.language)]})
    placed = []
    lib.writer.place = lambda *a, **k: placed.append(a)
    app = SimpleNamespace(services=SimpleNamespace(writer=lib.writer, settings=SimpleNamespace(get=lambda: ON)))
    got = study.door_route({"site": "netflix", "video": NF, "place": False}, app)
    assert got["placed"] is False and got["tier"] == "arrivals" and placed == [], got
    again = study.door_route({"site": "netflix", "video": NF, "place": False}, app)    # in already: the same item
    assert again["item"] == got["item"] and again["placed"] is False and placed == []


# --- the short watch keeps a studied video -------------------------------------------------------------------------- #
def test_the_watch_report_says_studied_and_the_short_watch_keeps_it(monkeypatch):
    assert youtube.report({"schema": 1, "video": VIDEO, "seconds": 30, "studied": True})[3] is True
    assert youtube.report({"schema": 1, "video": VIDEO, "seconds": 30})[3] is False
    with pytest.raises(youtube.Bad):
        youtube.report({"schema": 1, "video": VIDEO, "seconds": 30, "studied": 1})


def test_one_pair_per_item_until_the_claim_lapses(monkeypatch):
    # `_claim`: a finish sent again before the writer took the first queues nothing (one pair of commands); the claim
    # lapses after FINISHING_S, so a later finish (after an Undo) counts again
    now = [1000.0]
    monkeypatch.setattr(study.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(study, "_FINISHING", {})
    key = ("C:/library", 7)
    assert study._claim(key) is True
    assert study._claim(key) is False                       # (sent again meanwhile)
    assert study._claim(("C:/library", 8)) is True          # (another item: its own)
    now[0] += study.FINISHING_S - 1
    assert study._claim(key) is False
    now[0] += 2
    assert study._claim(key) is True                        # (lapsed: counts again)


def test_a_finish_heard_long_after_it_happened_says_while_surasura_was_closed(lib):
    # Ukai's `at` is in ms: a finish 20 minutes old reads "while Surasura was closed", one just now the plain words
    item = _netflix_in(lib)
    assert h.until(lambda: lib.writer.idle(1))
    _finish(lib, "netflix", NF, at=(time.time() - 20 * 60) * 1000)
    _settled(lib, item)
    title = _row(lib, item)["title"]
    assert [t.text for t in lib.moves.toasts] == [study.FINISHED_CLOSED.format(title=title)]
