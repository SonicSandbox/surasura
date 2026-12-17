# SPDX-License-Identifier: GPL-3.0-or-later
"""Michi-YT3: a YouTube video whose only captions are YouTube's own speech recognition is heard before it comes in.

Why these matter: what comes in is what New arrivals, Generate's words and % known count — YouTube's machine captions
misspell what is said, so the video waits until Anki Miner has heard it, then arrives once with the heard words. Every
failure must still bring the video in (with YouTube's captions), a stop must lose nothing, and nothing but a
machine-captioned YouTube video in the library's own language may ever be held or have its sound downloaded. yt-dlp
and Anki Miner are faked; the folders are the suite's temp SURASURA_TEST_ROOT. Real Japanese and Chinese lines.
"""
import json
import os

import pytest

from app import path_utils
from modules.youtube_downloader import downloader as core
from modules.youtube_downloader import downloader_view as view
from modules.youtube_downloader import hearing

VID = "dQw4w9WgXcQ"
URL = f"https://www.youtube.com/watch?v={VID}"
MINER = ("C:/AnkiMiner/anki_miner.exe", "surasura")

# YouTube's machine captions of a ja vlog (rolling, no punctuation), and what large-v3 heard in the same sound
JA_VTT = ("WEBVTT\nKind: captions\nLanguage: ja\n\n00:00:01.000 --> 00:00:04.000\nえーと今日はですね秋葉原に来てます\n\n"
          "00:00:04.000 --> 00:00:08.000\nあのー新しいお店ができたので見に行きたいと思います\n")
JA_HEARD = [(1.0, 4.2, "えーと、今日はですね、秋葉原に来てます。"), (4.2, 8.0, "新しいお店ができたので、見に行きたいと思います")]
ZH_VTT = ("WEBVTT\n\n00:00:01.000 --> 00:00:03.500\n大家好今天我们去北京的胡同\n\n"
          "00:00:03.500 --> 00:00:07.000\n这里有很多好吃的小吃\n")
ZH_HEARD = [(1.0, 3.5, "大家好，今天我们去北京的胡同"), (3.5, 7.0, "这里有很多好吃的小吃。")]


def _info(kind="native auto", code="ja", url=URL, vid=VID, title="秋葉原を歩く"):
    caps = {code: [{"ext": "vtt"}]}
    info = {"id": vid, "title": title, "channel": "東京さんぽ", "webpage_url": url, "upload_date": "20261201",
            "duration": 300, "subtitles": {}, "automatic_captions": {}}
    if kind == "manual":
        info["subtitles"] = caps
    elif kind == "auto-translated":
        info["automatic_captions"] = {f"{code}-en": [{"ext": "vtt"}]}
        info["language"] = "en"
    else:
        info["automatic_captions"] = caps
    return info


def _fake_captions(monkeypatch, infos, vtt=JA_VTT, calls=None):
    """yt-dlp's captions call: each info's JSON and its captions written where `-o` says."""
    def run(args, timeout=0, **_k):
        if calls is not None:
            calls.append(args)
        out = os.path.dirname(args[args.index("-o") + 1])
        for info in infos:
            with open(os.path.join(out, f"{info['id']}.info.json"), "w", encoding="utf-8") as f:
                json.dump(info, f, ensure_ascii=False)
            code, _kind = core.resolve_caption(info, core.LANGS[core.LANG_BY_CODE[_lang(info)]])
            with open(os.path.join(out, f"{info['id']}.{code}.vtt"), "w", encoding="utf-8") as f:
                f.write(vtt)
        return None
    monkeypatch.setattr(core, "_run_ytdlp", run)


def _lang(info):
    names = list(info.get("subtitles") or {}) + list(info.get("automatic_captions") or {})
    return "zh" if any(n.startswith("zh") for n in names) else "ja"


def _wanted(monkeypatch, miner=MINER, why=None):
    monkeypatch.setattr(hearing, "_can_hear", lambda settings, language, out, found=None: (miner, why))


def _bucket(tmp_path, gate, language="ja"):
    target = tmp_path / "data" / language / "YouTube" / "東京さんぽ"
    summary = {"written": 0, "no_transcript": 0, "errors": 0}
    lines = []
    core._download_bucket([URL], str(target), core.LANGS[core.LANG_BY_CODE[language]], core.LANG_BY_CODE[language],
                          False, True, lines.append, summary, hearing=gate)
    return target, summary, lines


# --- The hold ----------------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("language,vtt", [("ja", JA_VTT), ("zh", ZH_VTT)])
def test_a_machine_captioned_youtube_video_waits_instead_of_coming_in(tmp_path, monkeypatch, language, vtt):
    _wanted(monkeypatch)
    _fake_captions(monkeypatch, [_info(code=language)], vtt)
    gate = hearing.Gate({}, language)
    target, summary, lines = _bucket(tmp_path, gate, language)
    assert not list(target.glob("*.txt")) if target.exists() else True, "not in its folder until heard"
    assert summary.get("waiting") == 1 and summary["written"] == 0 and gate.held == 1
    assert any(line.startswith("  [waits] (hearing) ") for line in lines)
    [entry] = hearing.read(language)
    assert entry["id"] == VID and entry["origin"] == hearing.PRESS and entry["target"].startswith(str(target))
    machine, side = hearing._waiting_files(language, entry)
    assert "(native auto)" in open(machine, encoding="utf-8").read()
    assert json.load(open(side, encoding="utf-8"))["video_id"] == VID


@pytest.mark.parametrize("kind", ["manual", "auto-translated"])
def test_a_persons_captions_or_a_machine_translation_come_in_at_once(tmp_path, monkeypatch, kind):
    """A person's captions are right as they are; a machine translation's sound is another language: never held."""
    _wanted(monkeypatch)
    _fake_captions(monkeypatch, [_info(kind)])
    target, summary, _lines = _bucket(tmp_path, hearing.Gate({}, "ja"))
    assert summary["written"] == 1 and not summary.get("waiting") and not hearing.read("ja")
    assert len(list(target.glob("*.txt"))) == 1


def test_bilibili_videos_are_never_held(tmp_path, monkeypatch):
    """bilibili.com's own `ai-zh` is filed as `native auto`, but its sound is never fetched by this module's hearing."""
    _wanted(monkeypatch)
    info = _info(code="zh", url=f"https://www.bilibili.com/video/BV1xx411c7mD", vid="BV1xx411c7mD")
    _fake_captions(monkeypatch, [info], ZH_VTT)
    _target, summary, _lines = _bucket(tmp_path, hearing.Gate({}, "zh"), "zh")
    assert summary["written"] == 1 and not hearing.read("zh")


def test_with_no_gate_or_one_not_wanted_the_video_comes_in_at_once(tmp_path, monkeypatch):
    _fake_captions(monkeypatch, [_info()])
    target, summary, _l = _bucket(tmp_path, None)
    assert summary["written"] == 1
    for f in target.iterdir():
        f.unlink()
    _wanted(monkeypatch, None, hearing.NO_MODEL)
    gate = hearing.Gate({}, "ja")
    _target, summary, _l = _bucket(tmp_path, gate)
    assert summary["written"] == 1 and not hearing.read("ja")
    assert gate.said() == hearing.CANT_HEAR.format(n=1, why=hearing.NO_MODEL), "said once a run, with why"


# --- The gate ----------------------------------------------------------------------------------------------------- #
def _anki_miner(monkeypatch, miner=MINER, ready=True, model="large-v3"):
    """`ready` / `model`: Anki Miner's answers — a str `ready` is the kind of the AnkiMinerError its check raises, a
    `model` of "busy" the settings export's."""
    from app import no_subs
    from app.connect import anki_miner
    anki_miner._SPEECH.clear()
    asked = []

    def speech_ready(exe, lang, profile, folder, *_a, **_k):
        if isinstance(ready, str):
            raise anki_miner.AnkiMinerError(ready, f"Anki Miner: {ready}")
        return ready

    def settings_export(exe, lang, out, profile=None, **_k):
        asked.append(lang)
        if model == "busy":
            raise anki_miner.AnkiMinerError("busy", "Anki Miner: busy")
        return {"settings": {"asr_model": model}}
    monkeypatch.setattr(no_subs, "can_make", lambda settings, path=None: miner)
    monkeypatch.setattr(anki_miner, "speech_ready", speech_ready)
    monkeypatch.setattr(anki_miner, "settings_export", settings_export)
    monkeypatch.setattr(anki_miner, "setup", lambda *a, **k: pytest.fail("a model downloaded"), raising=False)
    return asked


ON = {"youtube_hear_auto": True, "youtube_risk_acknowledged": True}


@pytest.mark.parametrize("settings,miner,ready,model,language,wanted,why", [
    (ON, MINER, True, "large-v3", "ja", True, None),
    (ON, MINER, True, "large-v3-turbo", "ja", True, None),
    (ON, MINER, True, "small", "ja", False, hearing.SMALL),          # Japanese: large only (Connect's rule)
    (ON, MINER, True, "small", "zh", True, None),                   # Chinese: any model
    (ON, MINER, False, "large-v3", "ja", False, hearing.NO_MODEL),
    (ON, MINER, "busy", "large-v3", "ja", True, None),              # busy now: held, the worker asks again
    (ON, MINER, True, "busy", "ja", True, None),                    # its export busy: held too, never "the small one"
    (ON, MINER, "crashed", "large-v3", "ja", False, hearing.UNASKED),   # broken, not busy: let in, never held for good
    (ON, None, True, "large-v3", "ja", False, hearing.NO_MINER),
    ({**ON, "youtube_hear_auto": False}, MINER, True, "large-v3", "ja", False, None),     # switch off: said nowhere
    ({**ON, "youtube_risk_acknowledged": False}, MINER, True, "large-v3", "ja", False, None),
])
def test_the_gate_holds_only_with_the_switch_the_tick_and_a_model_it_has(monkeypatch, settings, miner, ready, model,
                                                                        language, wanted, why):
    _anki_miner(monkeypatch, miner, ready, model)
    gate = hearing.Gate(settings, language)
    assert gate.wanted() is wanted
    assert gate.why == why


@pytest.mark.parametrize("settings,miner,ready,model,language,missing", [
    (ON, MINER, True, "large-v3", "ja", None),                      # it hears: the row lit
    (ON, MINER, True, "small", "ja", hearing.SMALL),                # Japanese hears with a large one only
    (ON, MINER, True, "small", "zh", None),
    (ON, MINER, False, "large-v3", "ja", hearing.NO_MODEL),
    (ON, MINER, False, "large-v3", "zh", hearing.NO_MODEL),
    (ON, None, True, "large-v3", "ja", hearing.NO_MODEL),           # no Anki Miner that hears: no model either
    (ON, MINER, "busy", "large-v3", "ja", hearing.UNASKED),         # couldn't be asked now: never dimmed on a guess
    (ON, MINER, True, "busy", "ja", hearing.UNASKED),               # (its export busy: never "the small one")
    (ON, MINER, "crashed", "large-v3", "ja", hearing.UNASKED),
    # the stored switch and tick never decide it: a learner who turns them on later finds the row as it will be
    ({"youtube_hear_auto": False, "youtube_risk_acknowledged": False}, MINER, False, "large-v3", "ja", hearing.NO_MODEL),
    ({"youtube_hear_auto": False}, MINER, True, "large-v3", "ja", None),
])
def test_model_missing_is_the_gates_own_answer_about_the_speech_model_alone(monkeypatch, settings, miner, ready, model,
                                                                            language, missing):
    """YT3-ROW: Settings dims *Hear auto-captions* by the gate's own answer (never a second check), asked with the switch
    and the tick read as on; the settings handed in are never changed and nothing is downloaded (`_anki_miner`)."""
    _anki_miner(monkeypatch, miner, ready, model)
    before = dict(settings)
    assert hearing.model_missing(settings, language) == missing
    assert settings == before


def test_model_missing_never_reads_a_failed_anki_miner_look_up_as_no_anki_miner(monkeypatch):
    """`can_make`'s None is no Anki Miner here, or one whose look-up failed (busy beside a mine, crashed): only an
    answer it kept (`no_subs._MINERS`) or no program at all says "no model"; a failed look-up is no answer."""
    from app import no_subs
    from app.connect import anki_miner
    _anki_miner(monkeypatch, None)
    monkeypatch.setattr(no_subs, "_MINERS", {})
    monkeypatch.setattr(anki_miner, "find", lambda settings: MINER[0])
    assert hearing.model_missing(ON, "ja") == hearing.UNASKED            # its look-up failed: nothing kept
    monkeypatch.setattr(no_subs, "_MINERS", {MINER[0]: {"stamp": 1, "miner": None}})
    assert hearing.model_missing(ON, "ja") == hearing.NO_MODEL           # kept: it makes no subtitles from audio
    monkeypatch.setattr(anki_miner, "find", lambda settings: None)
    assert hearing.model_missing(ON, "ja") == hearing.NO_MODEL           # no Anki Miner here


def test_the_switch_is_on_by_default(monkeypatch):
    from modules import youtube_downloader
    assert youtube_downloader.SETTINGS_DEFAULTS[hearing.SETTING] is True
    _anki_miner(monkeypatch)
    assert hearing.Gate({"youtube_risk_acknowledged": True}, "ja").wanted() is True, "a key never set is on"


# --- The heard words ---------------------------------------------------------------------------------------------- #
def _machine_text(timed=False, vtt=JA_VTT, code="ja"):
    cues = core.clean_vtt_cues(vtt, timed)
    body = "\n".join(t for t, _s in cues) if timed else " ".join(t for t, _s in cues)
    return core.build_text(_info(code=code), body, core.LANG_BY_CODE[code], "native auto")


def test_heard_text_keeps_the_header_names_it_transcribed_and_closes_each_cue():
    from app import analyzer
    text, cues = hearing.heard_text(_machine_text(), JA_HEARD)
    head = text.split("\n", 6)
    assert head[0] == "秋葉原を歩く" and head[2] == "Captions: Japanese (transcribed)" and head[3] == URL
    assert analyzer.caption_kind(text) == analyzer.TRANSCRIBED
    assert head[6] == "えーと、今日はですね、秋葉原に来てます。新しいお店ができたので、見に行きたいと思います。\n"
    assert cues == [["えーと、今日はですね、秋葉原に来てます。", 1], ["新しいお店ができたので、見に行きたいと思います", 4]]


def test_heard_text_keeps_timed_lines_when_the_machine_text_was_timed():
    text, _cues = hearing.heard_text(_machine_text(timed=True), JA_HEARD)
    assert text.split("\n", 6)[6] == ("[00:00:01] えーと、今日はですね、秋葉原に来てます。\n"
                                      "[00:00:04] 新しいお店ができたので、見に行きたいと思います\n")


def test_heard_text_of_nothing_heard_is_none():
    """#457's M12: an empty SRT writes nothing."""
    assert hearing.heard_text(_machine_text(), []) is None
    assert hearing.heard_text(_machine_text(), [(1.0, 2.0, "  <i></i> ")]) is None


@pytest.mark.parametrize("language,heard,machine,kept", [
    ("ja", "きょうはあきはばらにきてます", "えーときょうはですねあきはばらにきてます", False),    # 14 of 20 kana: 70 %
    ("ja", "あきはばら", "えーときょうはですねあきはばらにきてます", True),
    ("zh", "大家好今天我们", "大家好今天我们去北京的胡同", True),                      # 7 of 13 Han
    ("zh", "大家好今天我们去北京的", "大家好今天我们去北京的胡同", False),
])
def test_the_guard_keeps_the_captions_when_the_heard_words_hold_far_less(language, heard, machine, kept):
    assert (hearing._share(language, heard, machine) < hearing.GUARD) is kept


# --- The worker --------------------------------------------------------------------------------------------------- #
def _hold(tmp_path, language="ja", vid=VID, origin=hearing.PRESS, title="秋葉原を歩く"):
    target = tmp_path / "data" / language / "YouTube" / "東京さんぽ" / f"東京さんぽ - {title} [{vid}].txt"
    info = _info(code=language, vid=vid, title=title, url=f"https://www.youtube.com/watch?v={vid}")
    vtt = JA_VTT if language == "ja" else ZH_VTT
    cues = core.clean_vtt_cues(vtt)
    return hearing.hold(language, info, _machine_text(vtt=vtt, code=language), core.build_sidecar(info, cues),
                        str(target), origin)


def _fake_sound(monkeypatch, fetched=None, fail=None):
    def fetch(url, here, language, video_id, should_stop=None, **_k):
        if fetched is not None:
            fetched.append(video_id)
        if fail is not None:
            raise fail
        os.makedirs(here, exist_ok=True)
        path = os.path.join(here, f"{video_id}.webm")
        with open(path, "wb") as f:
            f.write(b"\x1aE\xdf\xa3" + b"\x00" * 64)
        return path
    monkeypatch.setattr(core, "fetch_sound", fetch)


def _fake_hearing(monkeypatch, said="heard", cues=JA_HEARD, seen=None):
    def transcribe(language, miner, sound, run_dir, should_stop):
        os.makedirs(run_dir, exist_ok=True)
        if seen is not None:
            seen.append((sound, os.path.isfile(sound)))
        return (said, cues if said == "heard" else None)
    monkeypatch.setattr(hearing, "_transcribe", transcribe)


def _run(language="ja", stop=lambda: False, battery=False, settings=None):
    placed, lines = [], []
    out = hearing.run(language, lambda: dict(settings or ON), stop, placed.append, on_line=lines.append,
                      on_battery=lambda: battery)
    return out, placed, lines


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_heard_video_lands_with_its_words_and_its_machine_text_kept(tmp_path, monkeypatch, language):
    _wanted(monkeypatch)
    entry = _hold(tmp_path, language)
    machine, side = hearing._waiting_files(language, entry)
    machine_bytes, side_bytes = open(machine, "rb").read(), open(side, "rb").read()
    seen = []
    _fake_sound(monkeypatch)
    _fake_hearing(monkeypatch, cues=JA_HEARD if language == "ja" else ZH_HEARD, seen=seen)
    out, placed, lines = _run(language)
    assert out == hearing.DONE and placed == [entry["target"]], "handed over once"
    text = open(entry["target"], encoding="utf-8").read()
    assert "(transcribed)" in text.split("\n")[2]
    payload = json.load(open(core.sidecar_path(entry["target"]), encoding="utf-8"))
    assert payload["video_id"] == VID and payload["cues"][0][1] == 1
    assert payload["heard"]["cues"][0][:2] == [1000, 4200 if language == "ja" else 3500]
    trash = os.path.join(os.path.dirname(entry["target"]), ".trash")
    kept = sorted(os.listdir(trash))
    assert len(kept) == 2, kept
    by_ext = {n.rsplit(".", 1)[-1]: open(os.path.join(trash, n), "rb").read() for n in kept}
    assert by_ext["txt"] == machine_bytes and by_ext["json"] == side_bytes, "byte-equal, dated"
    assert not hearing.read(language) and not os.path.exists(os.path.dirname(machine)), "the sound and folder gone"
    assert seen and seen[0][1], "the sound was there while heard"
    assert any(line.startswith("  [ok] (transcribed) ") for line in lines)


@pytest.mark.parametrize("said,why", [("no_speech", hearing.KEPT_NO_SPEECH), ("unreadable", hearing.KEPT_FAILED),
                                      ("failed", hearing.KEPT_FAILED)])
def test_a_video_not_heard_comes_in_with_its_captions_said_once(tmp_path, monkeypatch, said, why):
    _wanted(monkeypatch)
    entry = _hold(tmp_path)
    machine, _side = hearing._waiting_files("ja", entry)
    machine_text = open(machine, encoding="utf-8").read()
    _fake_sound(monkeypatch)
    _fake_hearing(monkeypatch, said=said)
    out, placed, lines = _run()
    assert out == hearing.DONE and placed == [entry["target"]]
    assert open(entry["target"], encoding="utf-8").read() == machine_text, "YouTube's captions, as a run writes them"
    assert not os.path.exists(os.path.join(os.path.dirname(entry["target"]), ".trash")), "nothing replaced, no copy"
    assert lines == [hearing.KEPT.format(why=why, title="秋葉原を歩く")]


def test_the_guard_lets_a_thin_hearing_in_with_the_captions(tmp_path, monkeypatch):
    _wanted(monkeypatch)
    entry = _hold(tmp_path)
    _fake_sound(monkeypatch)
    _fake_hearing(monkeypatch, cues=[(1.0, 2.0, "秋葉原")])
    _out, placed, lines = _run()
    assert "(native auto)" in open(placed[0], encoding="utf-8").read()
    assert lines == [hearing.KEPT.format(why=hearing.KEPT_GUARD, title="秋葉原を歩く")]


def test_a_video_with_no_sound_in_the_librarys_language_comes_in_with_its_captions(tmp_path, monkeypatch):
    _wanted(monkeypatch)
    _hold(tmp_path)
    heard = []
    _fake_sound(monkeypatch, fail=core.Unfetched(core.NO_SOUND, "Requested format is not available"))
    _fake_hearing(monkeypatch, seen=heard)
    _out, placed, lines = _run()
    assert len(placed) == 1 and not heard
    assert lines == [hearing.KEPT.format(why=hearing.KEPT_NO_SOUND, title="秋葉原を歩く")]


@pytest.mark.parametrize("kind,say", [(core.HELD, "YouTube's bot check holds every call until 10:00."),
                                      (core.OFFLINE, "getaddrinfo failed")])
def test_offline_or_the_bot_check_lets_every_waiting_video_in_at_once(tmp_path, monkeypatch, kind, say):
    """Never held a day: every waiting video comes in with its captions, said once."""
    _wanted(monkeypatch)
    _hold(tmp_path)
    _hold(tmp_path, vid="aBcDeFgHiJk", title="浅草の朝")
    fetched = []
    _fake_sound(monkeypatch, fetched=fetched, fail=core.Unfetched(kind, say))
    out, placed, lines = _run()
    assert out == hearing.LET_IN and len(placed) == 2 and len(fetched) == 1
    assert len(lines) == 1 and lines[0].startswith("  2 video(s) came in")
    assert not hearing.read("ja")


@pytest.mark.parametrize("settings", [{**ON, "youtube_hear_auto": False}, {**ON, "youtube_risk_acknowledged": False}])
def test_switch_or_tick_turned_off_lets_every_waiting_video_in_saying_nothing(tmp_path, monkeypatch, settings):
    _anki_miner(monkeypatch)
    _hold(tmp_path)
    _fake_sound(monkeypatch, fail=AssertionError("sound fetched"))
    out, placed, lines = _run(settings=settings)
    assert out == hearing.LET_IN and len(placed) == 1 and lines == []


def test_a_model_gone_since_the_check_lets_every_one_in(tmp_path, monkeypatch):
    _wanted(monkeypatch)
    _hold(tmp_path)
    _hold(tmp_path, vid="aBcDeFgHiJk", title="浅草の朝")
    _fake_sound(monkeypatch)
    _fake_hearing(monkeypatch, said="no_model")
    out, placed, lines = _run()
    assert out == hearing.LET_IN and len(placed) == 2
    assert lines == [hearing.RELEASED.format(n=2, why=hearing.NO_MODEL)]


def test_no_room_on_the_disk_lets_every_one_in(tmp_path, monkeypatch):
    _wanted(monkeypatch)
    _hold(tmp_path)
    monkeypatch.setattr(hearing, "_free", lambda path: hearing.ROOM - 1)
    _fake_sound(monkeypatch, fail=AssertionError("sound fetched"))
    out, placed, lines = _run()
    assert out == hearing.LET_IN and lines == [hearing.RELEASED.format(n=1, why=hearing.NO_ROOM)]


def test_a_busy_anki_miner_keeps_them_waiting(tmp_path, monkeypatch):
    _wanted(monkeypatch, None, hearing.BUSY)
    _hold(tmp_path)
    out, placed, _l = _run()
    assert out == hearing.BUSY and not placed and len(hearing.read("ja")) == 1


def test_a_stop_mid_hearing_keeps_the_video_waiting_and_its_sound_gone(tmp_path, monkeypatch):
    _wanted(monkeypatch)
    entry = _hold(tmp_path)
    _fake_sound(monkeypatch)
    _fake_hearing(monkeypatch, said=hearing.STOPPED)
    out, placed, _l = _run()
    assert out == hearing.STOPPED and not placed
    assert [v["id"] for v in hearing.read("ja")] == [VID]
    here = os.path.dirname(hearing._waiting_files("ja", entry)[0])
    assert sorted(n.rsplit(".", 1)[-1] for n in os.listdir(here)) == ["json", "txt"], "only the machine text stays"


def test_a_pressed_video_goes_ahead_of_a_playlists_rest_and_the_rest_waits_for_the_charger(tmp_path, monkeypatch):
    _wanted(monkeypatch)
    _hold(tmp_path, vid="RestVideo01", origin=hearing.REST, title="第1話")
    _hold(tmp_path, vid="PressVideo1", origin=hearing.PRESS, title="浅草の朝")
    fetched = []
    _fake_sound(monkeypatch, fetched=fetched)
    _fake_hearing(monkeypatch)
    out, _placed, _l = _run(battery=True)
    assert out == hearing.CHARGER and fetched == ["PressVideo1"], "a press on battery is heard; the rest waits"
    out, _placed, _l = _run(battery=False)
    assert out == hearing.DONE and fetched == ["PressVideo1", "RestVideo01"]


def test_a_file_already_at_its_place_is_kept_first(tmp_path, monkeypatch):
    _wanted(monkeypatch)
    entry = _hold(tmp_path)
    os.makedirs(os.path.dirname(entry["target"]), exist_ok=True)
    with open(entry["target"], "w", encoding="utf-8") as f:
        f.write("手で入れた版\n")
    _fake_sound(monkeypatch)
    _fake_hearing(monkeypatch)
    _run()
    trash = os.path.join(os.path.dirname(entry["target"]), ".trash")
    assert any(open(os.path.join(trash, n), encoding="utf-8").read() == "手で入れた版\n" for n in os.listdir(trash))


def test_sweep_clears_leftovers_and_keeps_the_waiting_text(tmp_path):
    entry = _hold(tmp_path)
    here = os.path.dirname(hearing._waiting_files("ja", entry)[0])
    open(os.path.join(here, f"{VID}.webm"), "wb").close()
    os.makedirs(os.path.join(here, hearing.ANKI_MINER, "h1"))
    stray = os.path.join(hearing.folder("ja"), "StrayVideo1")
    os.makedirs(stray)
    export = os.path.join(hearing.folder("ja"), "settings-export.json")   # (the gate's: a file, not a folder)
    open(export, "w", encoding="utf-8").write("{}")
    assert hearing.sweep("ja") == 4
    assert not os.path.exists(stray) and not os.path.exists(export)
    assert sorted(os.listdir(here)) == sorted(os.path.basename(p) for p in hearing._waiting_files("ja", entry))


# --- Review fixes (session 2): one video's trouble never holds the queue ------------------------------------------ #
def test_an_error_hearing_one_video_lets_it_in_and_the_next_is_still_heard(tmp_path, monkeypatch):
    # An unexpected error on the queue's head (here: its sound fetch raising something no rule names) used to end the
    # worker with nothing said, and the same video failed first at every start: now it comes in with its captions.
    _wanted(monkeypatch)
    first = _hold(tmp_path)
    second = _hold(tmp_path, vid="aBcDeFgHiJk", title="浅草の朝")
    real = []

    def fetch(url, here, language, video_id, should_stop=None, **_k):
        if video_id == VID:
            raise RuntimeError("yt-dlp's child couldn't start")
        os.makedirs(here, exist_ok=True)
        path = os.path.join(here, f"{video_id}.webm")
        open(path, "wb").write(b"\x1aE\xdf\xa3" + b"\x00" * 64)
        real.append(video_id)
        return path
    monkeypatch.setattr(core, "fetch_sound", fetch)
    _fake_hearing(monkeypatch)
    out, placed, lines = _run()
    assert out == hearing.DONE and placed == [first["target"], second["target"]]
    assert "(native auto)" in open(first["target"], encoding="utf-8").read().split("\n")[2], "its captions"
    assert "(transcribed)" in open(second["target"], encoding="utf-8").read().split("\n")[2], "the next heard"
    assert lines[0] == hearing.KEPT.format(why=hearing.KEPT_FAILED, title=first["title"]) and real == ["aBcDeFgHiJk"]
    assert not hearing.read("ja")


def test_a_video_heard_before_a_crash_is_handed_over_never_heard_again(tmp_path, monkeypatch):
    # A quit or a power cut after the heard words were placed and the machine text kept, before the entry went: the
    # next start finds no machine text — the heard file is handed over, nothing downloaded, the entry gone.
    _wanted(monkeypatch)
    entry = _hold(tmp_path)
    machine, side = hearing._waiting_files("ja", entry)
    os.makedirs(os.path.dirname(entry["target"]), exist_ok=True)
    open(entry["target"], "w", encoding="utf-8").write(open(machine, encoding="utf-8").read())
    os.remove(machine)
    os.remove(side)
    _fake_sound(monkeypatch, fail=AssertionError("sound fetched"))
    out, placed, lines = _run()
    assert out == hearing.DONE and placed == [entry["target"]] and lines == []
    assert not hearing.read("ja") and not os.path.exists(os.path.dirname(machine))


def test_a_machine_text_that_cant_be_kept_never_stops_the_heard_words(tmp_path, monkeypatch):
    # The `.trash` copy is a keepsake: a file held open (antivirus) or a full second drive never undoes the heard words
    # or leaves the video queued to be heard again.
    _wanted(monkeypatch)
    entry = _hold(tmp_path)
    _fake_sound(monkeypatch)
    _fake_hearing(monkeypatch)

    def refused(path, move=False, into=None):
        raise PermissionError(13, "in use", path)
    monkeypatch.setattr(path_utils, "backup_to_trash", refused)
    out, placed, _l = _run()
    assert out == hearing.DONE and placed == [entry["target"]]
    assert "(transcribed)" in open(entry["target"], encoding="utf-8").read().split("\n")[2]
    assert not hearing.read("ja")


def test_a_hold_and_the_worker_never_read_the_queue_mid_write(tmp_path, monkeypatch):
    # Windows refuses a replace over a file another thread has open: the queue's reads take the same lock as its writes.
    seen = []
    real = hearing._write

    def write(language, videos):
        seen.append(hearing._LOCK._is_owned())
        real(language, videos)
    monkeypatch.setattr(hearing, "_write", write)
    opened = []
    real_open = open

    def watch(path, *a, **k):
        if str(path) == hearing.queue_path("ja"):
            opened.append(hearing._LOCK._is_owned())
        return real_open(path, *a, **k)
    monkeypatch.setattr("builtins.open", watch)
    _hold(tmp_path)
    hearing.read("ja")
    hearing._drop("ja", VID)
    assert seen and all(seen) and opened and all(opened)


# --- The run around it -------------------------------------------------------------------------------------------- #
def test_a_kept_copy_in_trash_is_never_new_content(tmp_path, monkeypatch):
    """A run going while the worker places a video: the `.trash` copy is never in the run's created files."""
    processed = tmp_path / "data" / "ja" / "Processed"
    channel = tmp_path / "data" / "ja" / "YouTube" / "東京さんぽ"
    (channel / ".trash").mkdir(parents=True)
    processed.mkdir(parents=True)
    (channel / ".trash" / "東京さんぽ - 秋葉原を歩く [dQw4w9WgXcQ].20261216-120000.txt").write_text("x", "utf-8")
    (channel / "東京さんぽ - 秋葉原を歩く [dQw4w9WgXcQ].txt").write_text("x", "utf-8")
    found = view._content_files(str(processed))
    assert [os.path.basename(p) for p in found] == ["東京さんぽ - 秋葉原を歩く [dQw4w9WgXcQ].txt"]


def test_the_waiting_ids_reach_the_download_archive(tmp_path, monkeypatch):
    _hold(tmp_path, vid="Waiting0001", title="第1話")
    processed = tmp_path / "data" / "ja" / "Processed"
    processed.mkdir(parents=True)
    playlist = {"id": "PLabc", "title": "散歩", "channel": "東京さんぽ", "_type": "playlist",
                "entries": [{"id": "Waiting0001", "title": "第1話"}, {"id": "Waiting0002", "title": "第2話"}]}
    monkeypatch.setattr(core, "_probe", lambda url, log, **k: playlist)
    archived = []

    def run(args, timeout=0, **_k):
        if "--download-archive" in args:
            with open(args[args.index("--download-archive") + 1], encoding="utf-8") as f:
                archived.append(f.read())
    monkeypatch.setattr(core, "_run_ytdlp", run)
    core.extract(["https://www.youtube.com/playlist?list=PLabc"], str(processed), new_only=True,
                 log=lambda *_: None, hearing=hearing.Gate({}, "ja", hearing.REST))
    assert archived == ["youtube Waiting0001\n"], "its captions never fetched again"


def test_fetch_sound_asks_for_the_sound_only_in_the_librarys_language(tmp_path, monkeypatch):
    """Michi-YT4's finding 1: an English auto-dub beside the Japanese original — the filter names the library's
    language, so only the `ja` track can be chosen; with none tagged so, nothing comes down (NO_SOUND)."""
    asked = []

    def run(args, timeout=0, **_k):
        asked.append(args)
        out = os.path.dirname(args[args.index("-o") + 1])
        with open(os.path.join(out, f"{VID}.webm"), "wb") as f:
            f.write(b"\x1aE\xdf\xa3")

    monkeypatch.setattr(core, "_run_ytdlp", run)
    path = core.fetch_sound(URL, str(tmp_path / "here"), "ja", VID)
    assert os.path.basename(path) == f"{VID}.webm"
    fmt = asked[0][asked[0].index("-f") + 1]
    assert fmt == "ba[abr<=80][language~='^ja(-|$)']/ba[language~='^ja(-|$)']"
    assert "--no-playlist" in asked[0] and "--skip-download" not in asked[0]

    class Res:
        stderr = "ERROR: [youtube] dQw4w9WgXcQ: Requested format is not available. Use --list-formats"
    monkeypatch.setattr(core, "_run_ytdlp", lambda args, timeout=0, **_k: Res())
    with pytest.raises(core.Unfetched) as e:
        core.fetch_sound(URL, str(tmp_path / "there"), "zh", VID)
    assert e.value.kind == core.NO_SOUND


def test_transcribe_hears_the_sound_file_below_normal_under_the_speech_lock(tmp_path, monkeypatch):
    """The real call's shape: `audio_file` (never a video), `below=True`, the shared `speech` lock held while it runs,
    and the SRT (a BOM, CRLF) read into cues."""
    from app import locks
    from app.connect import anki_miner
    sound = tmp_path / f"{VID}.webm"
    sound.write_bytes(b"\x1aE\xdf\xa3")
    run_dir = tmp_path / "run"
    called = {}

    def api(exe, args, timeout=0, on_poll=None, below=False, **_k):
        job = json.load(open(args[1], encoding="utf-8"))
        called.update(job=job, below=below, held=locks.in_use(anki_miner.SPEECH_LOCK))
        rid = job["episodes"][0]["run_id"]
        here = run_dir / rid
        here.mkdir(parents=True)
        srt = here / "heard.srt"
        srt.write_bytes("\ufeff1\r\n00:00:01,000 --> 00:00:04,200\r\nえーと、今日はですね\r\n\r\n".encode("utf-8"))
        (here / "transcribe-1.json").write_text(json.dumps({"status": "ok", "subtitle_file": str(srt)}), "utf-8")
        return {"ok": True, "runs": [{"run_id": rid, "ok": True, "file": "transcribe-1.json"}]}
    monkeypatch.setattr(anki_miner, "api", api)
    said, cues = hearing._transcribe("ja", MINER, str(sound), str(run_dir), lambda: False)
    assert said == "heard" and cues == [(1.0, 4.2, "えーと、今日はですね")]
    assert called["below"] is True and called["held"]
    assert called["job"]["episodes"][0] == {"run_id": "h1", "audio_file": str(sound)}
    assert not locks.in_use(anki_miner.SPEECH_LOCK), "let go after"
