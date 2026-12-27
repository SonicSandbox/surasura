# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's page captions (UKAI-CAPTIONS, Ukai's CONTRACT.md v11; spec TheForge 3.0/tracks/connect/work/ukai-captions,
Part 1): a YouTube video comes in from the caption track the learner's own player loaded — no yt-dlp run, no hold, no
risk tick — written as the exact file the YouTube downloader writes for it, landed through its arrivals.

Real libraries of each language (Japanese and Chinese show names, tests/Test Resources), the window's real writer
(`moves.Writer`), the real door's Ukai class; the captions are YouTube-shaped json3 bodies made from real subtitle
lines (`tests/Test Resources/<lang>/youtube_timedtext_*.json3`), read as Ukai's `parseYouTube` reads them.

What a wrong answer would cost a learner: a YouTube wall of 24 hours for a video whose captions were on his screen;
a transcript that differs from the downloader's (a second copy of it later, its cover missing, cards cut at the wrong
moment); a video added twice; a machine transcript let in that he asked to have heard first; English filed as
Japanese; a broken send that loses the video instead of downloading it.
"""
import http.client
import json
import os
import threading
import time
from types import SimpleNamespace

import pytest

from app import door, library_store as ls, path_utils
from app.qt.strings import MOVE_WORDS as WORDS
from app.services import moves as M
from modules import ukai
from modules.ukai import captions as page, qt_youtube, score, youtube
from modules.youtube_downloader import downloader as core
from tests import services_helpers as h
from tests.test_library_store_support import LANGUAGES, migrated, roots

from modules.ukai.tests.test_youtube_auto import ORIGIN, TOKEN, _ask, _free_port
from tests.qt.conftest import qapp  # noqa: F401  (the real window hop's one test)

VIDEO = "k3GuCkTa3V4"
WATCH = f"https://www.youtube.com/watch?v={VIDEO}"
RESOURCES = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(
    __file__))))), "tests", "Test Resources")
CHANNEL = {"ja": "ゆる日本語ラジオ", "zh": "台北夜市日記"}
TITLE = {"ja": "文化祭の準備　第3回", "zh": "台北夜市一日遊"}      # (a title's U+3000 stays, as yt-dlp keeps it)


def json3_cues(language, kind="manual"):
    """A json3 timedtext body (YouTube's /api/timedtext answer) -> [[start, end, text]], as Ukai's parseYouTube reads
    it: each event's segments joined, an event with no text left out."""
    with open(os.path.join(RESOURCES, language, f"youtube_timedtext_{kind}.json3"), encoding="utf-8") as f:
        body = json.load(f)
    out = []
    for ev in body["events"]:
        text = "".join(s.get("utf8", "") for s in ev.get("segs") or []).strip()
        if text:
            start = ev["tStartMs"] / 1000
            out.append([round(start, 3), round(start + ev.get("dDurationMs", 0) / 1000, 3), text])
    return out


def captions_body(language, asr=False, video=VIDEO, **over):
    cues = json3_cues(language, "asr" if asr and language == "ja" else "manual")
    body = {"schema": 1, "video": video, "language": language, "asr": asr, "source": "player",
            "title": TITLE[language], "channel": CHANNEL[language], "published": "2026-12-01",
            "seconds": int(cues[-1][1]) + 4, "cues": cues}
    body.update(over)
    return body


ON = {"enable_youtube_transcripts": True, "youtube_risk_acknowledged": True, "youtube_hear_auto": False,
      "placing_rules": {}}


@pytest.fixture(params=LANGUAGES)
def lib(request, tmp_path, monkeypatch):
    """A real library and the window's real writer behind the door's Ukai class; `start` records what would go to the
    window's thread."""
    language = request.param
    store = migrated(language)
    data_dir, uf = roots(language)
    writer = M.Writer(ls.StoreOpener(language, data_dir, uf, role="window"), language, words=WORDS, retry=0.05,
                      journal_file=M.journal_path(language))
    writer.start()
    monkeypatch.setattr(youtube, "LANDED", youtube.Landed())
    settings = dict(ON)
    started = []

    def start(urls, release, *rest):
        started.append(SimpleNamespace(urls=urls, release=release, rest=rest))
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    ext = door.Extension(ukai.routes(writer=lambda: writer, settings=lambda: settings, youtube=start),
                         lambda: (ORIGIN, TOKEN))
    d = door.Door({}, str(tmp_path / "results"), listen=True, extension=ext).start()
    yield SimpleNamespace(door=d, store=store, writer=writer, language=language, settings=settings, started=started,
                          data_dir=data_dir)
    d.stop()
    writer.finish(time.monotonic() + 5)
    store.close()


def _send(lib, caps=None, auto=False, urls=None):
    body = {"schema": 1, "urls": urls or [WATCH]}
    if auto:
        body["auto"] = True
    if caps is not None:
        body["captions"] = caps
    return _ask(lib, "POST", "/v1/youtube", body)


@pytest.fixture
def window(lib, monkeypatch):
    """`qt_youtube.run` on a stand-in window holding the real writer: New arrivals' hand-in registers through it as
    `windows.youtube_arrivals` does (the downloader's real record, Ukai's mark on an automatic add); the downloader's
    fetch is a spy (a download here is the old route); the window's-thread hop runs at once."""
    import modules.youtube_downloader as downloader
    from app.qt import windows
    seen = SimpleNamespace(fetched=[], arrivals=[], landed=[], bar=[], heard=[])
    shell = SimpleNamespace(services=SimpleNamespace(writer=lib.writer, settings=SimpleNamespace(get=lambda: lib.settings)))
    monkeypatch.setattr(windows, "say_in_bar", lambda _shell, line: seen.bar.append(line))

    def arrivals(_shell, mark=None, landed=None):
        seen.arrivals.append(mark)

        def complete(paths):
            lib.writer.register(paths, lambda p: dict(windows.youtube_record(p, lib.language), **(mark or {})),
                                rules={}, done=lambda *c: seen.landed.append(c),
                                **({"landed": landed} if landed is not None else {}))
        return complete
    monkeypatch.setattr(windows, "youtube_arrivals", arrivals)
    monkeypatch.setattr(downloader, "fetch_links",
                        lambda _shell, urls, language, said, ended: seen.fetched.append((urls, ended)))
    monkeypatch.setattr(downloader, "hear_waiting", lambda _shell, language: seen.heard.append(language))
    monkeypatch.setattr(qt_youtube, "_on_window", lambda _shell, fn: fn)
    seen.shell = shell

    def run(job):
        qt_youtube.run(shell, job.urls, job.release, *job.rest)
    seen.run = run
    return seen


_REAL_ON_WINDOW = qt_youtube._on_window


def _send_escaped(lib, caps):
    """As Ukai's JSON.stringify sends one: every character escaped, half a character (a cut emoji, "\\ud83c") too."""
    conn = http.client.HTTPConnection(door.HOST, lib.door.ext_port, timeout=30)
    conn.request("POST", "/v1/youtube", body=json.dumps({"schema": 1, "urls": [WATCH], "captions": caps}).encode("ascii"),
                 headers={"Host": f"{door.HOST}:{lib.door.ext_port}", "Content-Type": "application/json",
                          "Origin": ORIGIN, door.EXT_TOKEN_HEADER: TOKEN})
    r = conn.getresponse()
    got = json.loads(r.read().decode("utf-8"))
    conn.close()
    return r.status, got


def _hold(monkeypatch):
    from app import youtube_hold
    monkeypatch.setattr(youtube_hold, "held", lambda now=None, site=youtube_hold.YOUTUBE: time.time() + 3600)


def _item(lib):
    from modules.ukai import stats
    return stats.item_of(lib.store, "youtube", VIDEO)


# --- the file: the downloader's own ---------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language", LANGUAGES)
@pytest.mark.parametrize("asr", [False, True])
def test_page_captions_are_byte_for_byte_the_file_the_downloaders_own_run_writes(tmp_path, monkeypatch, language, asr):
    """The downloader's real run (probe → plan_buckets → its bucket → clean → write; yt-dlp stood in by the same lines
    as YouTube's WebVTT) and the page captions' write, for the same video: the same path under Processed's YouTube
    folder, the same transcript bytes and sidecar bytes — so `ids_in` sees it, a later download never fetches it
    again, the store pairs it, its cover is found by its id, Connect cuts at the same times."""
    if asr and language == "zh":
        pytest.skip("YouTube's machine captions are the Japanese library's case here (Y1)")
    caps = page.of({"captions": captions_body(language, asr)}, VIDEO)
    vtt = "WEBVTT\nKind: captions\nLanguage: " + language + "\n\n" + "".join(
        f"{page._stamp(s)} --> {page._stamp(e)}\n{t}\n\n" for s, e, t in caps["cues"])
    info = {"id": VIDEO, "title": TITLE[language], "channel": CHANNEL[language], "uploader": CHANNEL[language],
            "upload_date": "20261201", "duration": caps["seconds"], "webpage_url": WATCH,
            "subtitles": {} if asr else {language: [{"ext": "vtt"}]},
            "automatic_captions": {language: [{"ext": "vtt"}]} if asr else {}}
    code = language if language == "ja" else "zh"

    def fake(args, timeout=None, **_kw):
        r = SimpleNamespace(returncode=0, stdout="", stderr="")
        if "-J" in args:
            r.stdout = json.dumps(dict(info, _type="video"))
        elif "--write-subs" in args or "--write-auto-subs" in args:
            here = os.path.dirname(args[args.index("-o") + 1])
            with open(os.path.join(here, f"{VIDEO}.info.json"), "w", encoding="utf-8") as f:
                json.dump(info, f)
            with open(os.path.join(here, f"{VIDEO}.{code}.vtt"), "w", encoding="utf-8") as f:
                f.write(vtt)
        return r
    monkeypatch.setattr(core, "_run_ytdlp", fake)
    downloaded = tmp_path / "downloaded" / "Processed"
    downloaded.mkdir(parents=True)
    core.extract([WATCH], str(downloaded), lang=core.LANG_BY_CODE[language], channel_first=True, log=lambda *_: None)
    [theirs] = [os.path.join(d, n) for d, _s, ns in os.walk(tmp_path / "downloaded") for n in ns if n.endswith(".txt")]

    ours_dir = str(tmp_path / "ours")
    _info, text, payload = page.transcript(caps, language)
    ours = page.write(page.place(ours_dir, caps), text, payload)
    assert os.path.relpath(ours, ours_dir) == os.path.relpath(theirs, str(tmp_path / "downloaded"))
    for a, b in ((ours, theirs), (core.sidecar_path(ours), core.sidecar_path(theirs))):
        with open(a, "rb") as f1, open(b, "rb") as f2:
            assert f1.read() == f2.read(), a
    assert core.ids_in(ours_dir) == {VIDEO}
    head = open(ours, encoding="utf-8").read().splitlines()
    assert head[0] == TITLE[language] and head[2] == f"Captions: {core.LANG_BY_CODE[language]} " \
        f"({'native auto' if asr else 'manual'})" and head[3] == WATCH
    side = json.load(open(core.sidecar_path(ours), encoding="utf-8"))
    assert side["video_id"] == VIDEO and side["cues"][0][1] == int(caps["cues"][0][0])   # (whole seconds: its times)
    assert len(side["times"]) == len(side["cues"]) and side["times"][0][0] == round(caps["cues"][0][0] * 1000)   # LINE-SOUND


@pytest.mark.parametrize("channel, folder", [("", None), ("<?>", "untitled"), ("CON", "CON_"), ("★☆", "★☆")])
def test_a_channel_of_marks_or_none_lands_in_the_folder_the_downloaders_buckets_pick(tmp_path, channel, folder):
    """No channel → the YouTube folder itself (named "Unknown - …", as the downloader names it); only marks →
    `untitled` (marks a folder can't hold; ★ it can); a Windows device name → `CON_`: always `plan_buckets`' own folder."""
    caps = page.of({"captions": captions_body("ja", channel=channel)}, VIDEO)
    processed = str(tmp_path / "Processed")
    [(_urls, theirs)] = core.plan_buckets([(WATCH, {"channel": channel or None, "uploader": None})], processed)
    ours = page.place(str(tmp_path), caps)
    assert os.path.dirname(ours) == theirs
    assert os.path.basename(os.path.dirname(ours)) == (folder or path_utils_youtube())
    assert os.path.basename(ours).startswith("Unknown - " if not channel else core.slug(channel, 60) + " - ")


def path_utils_youtube():
    from app.library_store import YOUTUBE_FOLDER
    return YOUTUBE_FOLDER


def test_cue_text_with_crlf_and_a_title_with_a_line_break_and_controls_reads_as_one_line():
    body = captions_body("ja", title="文化祭\r\nの準備\x07", channel="ゆる\t日本語")
    body["cues"][0][2] = "文化祭まで、\r\nあと三日しかないよ。"
    caps = page.of({"captions": body}, VIDEO)
    assert caps["title"] == "文化祭  の準備" and caps["channel"] == "ゆる 日本語"
    assert caps["cues"][0][2] == "文化祭まで、\nあと三日しかないよ。"
    _info, text, _payload = page.transcript(caps, "ja")
    assert text.splitlines()[0] == "文化祭  の準備" and "文化祭まで、 あと三日しかないよ。" in text


@pytest.mark.parametrize("why, change", [
    ("two links", None),
    ("a cue past 24 h", lambda b: b["cues"].__setitem__(0, [0, 24 * 3600 + 1, "あと三日"])),
    ("20,001 lines", lambda b: b.__setitem__("cues", [[1, 2, "あと三日しかないよ"]] * (score.MAX_LINES + 1))),
    ("no text", lambda b: b.__setitem__("cues", [[1, 2, "  "], [3, 4, "\r\n"]])),
    ("another video", lambda b: b.__setitem__("video", "AAAAAAAAAAA")),
    ("schema 2", lambda b: b.__setitem__("schema", 2)),
    ("asr not a boolean", lambda b: b.__setitem__("asr", "no")),
    ("a date not a day", lambda b: b.__setitem__("published", "Dec 1")),
    ("a date and a line break", lambda b: b.__setitem__("published", "2026-12-01\n")),   # (never a header's broken line)
    ("a NaN length", lambda b: b.__setitem__("seconds", float("nan"))),
    ("a title past 300", lambda b: b.__setitem__("title", "文" * 301)),
    ("English language", lambda b: b.__setitem__("language", "en")),
])
def test_a_captions_body_the_contract_doesnt_take_is_a_400_and_nothing_runs(lib, why, change):
    """Ukai then sends the link alone, once: today's route."""
    body = captions_body(lib.language)
    urls = None
    if change is None:
        urls = [WATCH, "https://www.youtube.com/watch?v=AAAAAAAAAAA"]
    else:
        change(body)
    if why == "a NaN length":                               # (json.dumps writes NaN; the door's JSON refuses it too)
        body["seconds"] = 1e999
    status, got = _send(lib, body, urls=urls)
    assert status == 400, (why, got)
    assert lib.started == []


def test_hello_says_contract_11_or_later(lib):
    status, got = _ask(lib, "GET", "/v1/hello", token=None, origin=None)
    assert status == 200 and got["contract"] == ukai.CONTRACT >= 11       # (v12, FRICTION-UKAI, holds v11's captions)


# --- the route and the window: in, with no download ------------------------------------------------------------------ #
def test_a_manual_track_comes_in_while_the_hold_is_set_and_the_tick_not_given_and_nothing_is_downloaded(
        lib, window, monkeypatch):
    """The 24-hour wall and the risk tick were the download's: page captions need neither. Written as the downloader
    writes it, landed in New arrivals; the downloader never called; a second send → in, nothing written again."""
    _hold(monkeypatch)
    lib.settings["youtube_risk_acknowledged"] = False
    status, got = _send(lib, captions_body(lib.language))
    assert status == 200 and got == {"ok": True, "queued": 1, "added": 1, "from": "captions", "asr": False}
    [job] = lib.started
    assert job.rest[0] is False and job.rest[1]["video"] == VIDEO and job.rest[1]["hear"] is False
    window.run(job)
    assert window.fetched == [], "no yt-dlp run"
    path = page.place(lib.data_dir, job.rest[1])
    assert os.path.isfile(path) and os.path.isfile(core.sidecar_path(path))
    assert h.until(lambda: window.landed) and _item(lib) is not None
    item = lib.store.item(_item(lib))
    assert item["source_type"] == "youtube", "the cover is found by its id (covers_online.wants_from)"
    assert path_utils._YOUTUBE_ID_RE.search(os.path.splitext(os.path.basename(item["rel_path"]))[0]).group(1) == VIDEO
    assert core.ids_in(lib.data_dir) >= {VIDEO}
    assert _send(lib, captions_body(lib.language)) == (200, {"ok": True, "queued": 0, "added": 0, "in": True})
    assert len(lib.started) == 1


def test_a_send_and_the_automatic_add_at_once_write_it_once(lib, window):
    """His Send while Ukai's automatic add of the same video is on its way (or the other way round): one run."""
    if lib.language != "ja":
        pytest.skip("the automatic add is the Japanese library's (Y1)")
    assert _send(lib, captions_body("ja"), auto=True)[0] == 200
    status, got = _send(lib, captions_body("ja"))
    assert status == 409 and got["why"] == youtube.RUNNING
    window.run(lib.started[0])
    assert window.arrivals == [youtube.AUTO_ADDED], "the automatic add's mark (the short-watch rule's)"
    assert h.until(lambda: window.landed)
    assert _send(lib, captions_body("ja")) == (200, {"ok": True, "queued": 0, "added": 0, "in": True})


def test_a_video_already_downloaded_is_in_and_nothing_is_written(lib, window):
    path = page.place(lib.data_dir, page.of({"captions": captions_body(lib.language)}, VIDEO))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write("downloaded before\n")
    assert _send(lib, captions_body(lib.language)) == (200, {"ok": True, "queued": 0, "added": 0, "in": True})
    assert open(path, encoding="utf-8").read() == "downloaded before\n" and lib.started == []


def test_a_video_in_the_library_under_another_name_is_in_and_nothing_is_written(lib):
    """Its item found by its `[<id>]` wherever it went (a title YouTube changed since, a file he moved): never a
    second copy of the same video in his library."""
    from app.qt import windows
    elsewhere = os.path.join(core.youtube_dir(os.path.join(lib.data_dir, "Processed")), f"{TITLE[lib.language][:3]} [{VIDEO}].txt")
    os.makedirs(os.path.dirname(elsewhere), exist_ok=True)
    with open(elsewhere, "w", encoding="utf-8") as f:
        f.write(" ".join(text for _s, _e, text in json3_cues(lib.language)) + "\n")
    told = []
    assert lib.writer.register([elsewhere], lambda p: windows.youtube_record(p, lib.language), rules={},
                               done=lambda *c: told.append(c)) is not None
    assert h.until(lambda: told) and _item(lib) is not None
    assert _send(lib, captions_body(lib.language)) == (200, {"ok": True, "queued": 0, "added": 0, "in": True})
    assert not os.path.exists(page.place(lib.data_dir, page.of({"captions": captions_body(lib.language)}, VIDEO)))
    assert lib.started == []


def test_a_video_waiting_to_be_heard_is_in_and_nothing_is_written(lib, monkeypatch):
    """Held for hearing by an earlier run: the page's captions never land a second, machine copy beside it."""
    from modules.youtube_downloader import hearing
    monkeypatch.setattr(hearing, "waiting_ids", lambda language: {VIDEO})
    assert _send(lib, captions_body(lib.language)) == (200, {"ok": True, "queued": 0, "added": 0, "in": True})
    assert lib.started == []


def test_a_manual_track_comes_in_at_once_with_hearing_on(lib, window):
    """Hearing is for YouTube's machine captions only: a creator's own track is never held to be heard."""
    lib.settings["youtube_hear_auto"] = True
    status, got = _send(lib, captions_body(lib.language))
    assert status == 200 and got == {"ok": True, "queued": 1, "added": 1, "from": "captions", "asr": False}
    window.run(lib.started[0])
    assert h.until(lambda: window.landed) and window.heard == [] and window.fetched == []


def test_a_machine_track_with_hearing_wanted_is_held_to_be_heard_first(lib, window, monkeypatch):
    """Michi-YT3's rule, unchanged: switch, tick, no hold, Anki Miner able → held (the sound fetch is the one YouTube
    call left); nothing in the library until it is heard."""
    if lib.language != "ja":
        pytest.skip("machine captions: the Japanese library's case")
    from modules.youtube_downloader import hearing
    lib.settings["youtube_hear_auto"] = True
    held = []
    monkeypatch.setattr(hearing.Gate, "wanted", lambda self: True)
    monkeypatch.setattr(hearing.Gate, "hold", lambda self, info, text, payload, target: held.append((info, text, target)))
    status, got = _send(lib, captions_body("ja", asr=True))
    assert status == 200 and got == {"ok": True, "queued": 1, "added": 0, "from": "captions", "asr": True, "hear": True}
    window.run(lib.started[0])
    assert h.until(lambda: window.heard) and window.heard == ["ja"]
    [(info, text, target)] = held
    assert info["id"] == VIDEO and "Captions: Japanese (native auto)" in text
    assert target == page.place(lib.data_dir, lib.started[0].rest[1]) and not os.path.exists(target)
    assert window.fetched == [] and window.landed == []


@pytest.mark.parametrize("why", ["hold", "switch off", "no tick", "Anki Miner can't"])
def test_a_machine_track_comes_in_at_once_with_youtubes_captions_when_hearing_cant_run(lib, window, monkeypatch, why):
    if lib.language != "ja":
        pytest.skip("machine captions: the Japanese library's case")
    from modules.youtube_downloader import hearing
    lib.settings["youtube_hear_auto"] = why != "switch off"
    lib.settings["youtube_risk_acknowledged"] = why != "no tick"
    if why == "hold":
        _hold(monkeypatch)
    monkeypatch.setattr(hearing.Gate, "wanted", lambda self: why != "Anki Miner can't")
    status, got = _send(lib, captions_body("ja", asr=True))
    assert status == 200 and got["asr"] is True and got["from"] == "captions"
    window.run(lib.started[0])
    assert h.until(lambda: window.landed), why
    text = open(page.place(lib.data_dir, lib.started[0].rest[1]), encoding="utf-8").read()
    assert "Captions: Japanese (native auto)" in text and window.heard == [] and window.fetched == []


@pytest.mark.parametrize("hear", [False, True])
@pytest.mark.parametrize("error", [OSError(28, "No space left on device"),
                                   UnicodeEncodeError("utf-8", "\ud83c", 0, 1, "surrogates not allowed")])
def test_a_write_that_fails_downloads_it_as_before(lib, window, monkeypatch, error, hear):
    """Any error the write raises (a full disk; text no file takes) — on the hearing question's own thread too — runs
    the link as before: never a video lost, never its link left claimed (a 409 *already* till Surasura restarts)."""
    if hear and lib.language != "ja":
        pytest.skip("machine captions: the Japanese library's case")
    from modules.youtube_downloader import hearing
    lib.settings["youtube_hear_auto"] = hear
    monkeypatch.setattr(hearing.Gate, "wanted", lambda self: False)

    def broken(*_a):
        raise error
    monkeypatch.setattr(page, "write", broken)
    assert _send(lib, captions_body(lib.language, asr=hear))[0] == 200
    window.run(lib.started[0])
    assert h.until(lambda: window.fetched)
    [(urls, _ended)] = window.fetched
    assert urls == [WATCH] and window.landed == []


def test_half_a_character_in_the_title_or_a_line_is_left_out_and_the_video_comes_in(lib, window):
    """A title cut through an emoji (or a line holding half of one) never stops the file: that half is left out."""
    cues = json3_cues(lib.language)
    cues[0][2] += "\ud83c"
    status, got = _send_escaped(lib, captions_body(lib.language, title=TITLE[lib.language] + " \ud83c", cues=cues))
    assert status == 200 and got["from"] == "captions", got
    window.run(lib.started[0])
    assert h.until(lambda: window.landed)
    path = page.place(lib.data_dir, lib.started[0].rest[1])
    assert "\ud83c" not in path and path.endswith(f"[{VIDEO}].txt") and CHANNEL[lib.language] in path
    assert "\ud83c" not in open(path, encoding="utf-8").read() and window.fetched == []


def test_a_machine_track_lands_through_the_windows_own_thread_hop(lib, window, monkeypatch, qapp):
    """The real hop (`bridge.Relay`, its parent the window): Anki Miner is asked on a thread of its own, the landing
    and the link's release happen on the window's thread — never on the worker's (a Qt object touched off its thread)."""
    if lib.language != "ja":
        pytest.skip("machine captions: the Japanese library's case")
    from PyQt6.QtCore import QObject
    from PyQt6.QtWidgets import QApplication
    from modules.youtube_downloader import hearing
    lib.settings["youtube_hear_auto"] = True
    asked = []
    monkeypatch.setattr(hearing.Gate, "wanted", lambda self: asked.append(threading.get_ident()) and False)
    monkeypatch.setattr(qt_youtube, "_on_window", _REAL_ON_WINDOW)
    shell = QObject(QApplication.instance())        # (the window stands in: parented, deleted at the end)
    shell.services = window.shell.services
    assert _send(lib, captions_body("ja", asr=True))[1]["hear"] is True
    job, released = lib.started[0], []
    qt_youtube.run(shell, job.urls, lambda: (released.append(threading.get_ident()), job.release()), *job.rest)
    deadline = time.monotonic() + 10
    while not (window.landed and released) and time.monotonic() < deadline:
        QApplication.processEvents()
        time.sleep(0.01)
    main = threading.get_ident()
    try:
        assert window.landed and released == [main] and asked and asked[0] != main
        assert os.path.exists(page.place(lib.data_dir, job.rest[1])) and window.fetched == []
    finally:
        shell.deleteLater()


@pytest.mark.parametrize("case", ["other language", "too short", "partial", "numbers only"])
def test_captions_that_arent_the_videos_text_go_the_downloaders_way_with_its_refusals(lib, window, case):
    """Silently today's route: the downloader's switch, tick and hold apply again (the tick missing → 409 `risk`, which
    Ukai offers in place)."""
    other = "zh" if lib.language == "ja" else "ja"
    body = {"other language": lambda: captions_body(other),
            "too short": lambda: captions_body(lib.language, cues=json3_cues(lib.language)[:page.MIN_LINES - 1]),
            "partial": lambda: captions_body(lib.language, seconds=json3_cues(lib.language)[-1][1] * 20),
            "numbers only": lambda: captions_body(lib.language, cues=[[i, i + 1, str(i)] for i in range(1, 9)])}[case]()
    assert _send(lib, body) == (200, {"ok": True, "queued": 1})
    assert lib.started[0].rest == ()
    lib.settings["youtube_risk_acknowledged"] = False
    status, got = _send(lib, body)
    assert status == 409 and got["kind"] == "risk"


def test_an_automatic_add_into_a_chinese_library_is_refused_with_captions_too(lib):
    if lib.language != "zh":
        pytest.skip("Y1: the Chinese library")
    status, got = _send(lib, captions_body("zh"), auto=True)
    assert status == 409 and got["why"] == youtube.NOT_JAPANESE and lib.started == []


def test_an_automatic_add_of_a_removed_video_adds_nothing_with_captions_too(lib, monkeypatch):
    if lib.language != "ja":
        pytest.skip("the automatic add is the Japanese library's (Y1)")
    monkeypatch.setattr(youtube, "removed", lambda held, video, unless_here=False: {"id": 1})
    assert _send(lib, captions_body("ja"), auto=True) == (200, {"ok": True, "queued": 0, "removed": True})
    assert lib.started == []


def test_his_off_in_surasura_holds_for_an_automatic_add_with_captions(lib):
    if lib.language != "ja":
        pytest.skip("the automatic add is the Japanese library's (Y1)")
    lib.settings["ukai_youtube_add"] = "off"
    status, got = _send(lib, captions_body("ja"), auto=True)
    assert status == 409 and got["why"] == youtube.AUTO_OFF


def test_the_downloader_switched_off_still_refuses_captions(lib):
    """Page captions skip the tick and the hold (no YouTube call), never the downloader's own switch: it owns the file."""
    lib.settings["enable_youtube_transcripts"] = False
    status, got = _send(lib, captions_body(lib.language))
    assert status == 409 and got["why"] == youtube.OFF
