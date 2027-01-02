"""Packs made for a phone (app/piyo_phone/prepare.py), with a stand-in for Claude Code and for the voice. What a wrong
answer would cost: the learner's plan spent for nothing, a job nobody can stop, a half pack on the phone."""
import json
import os
import sys
import textwrap
import time
import zipfile
from datetime import datetime

import pytest

from app import piyo_phone
from app import practice_rounds as pr
from app.piyo_phone import days, packs, prepare, rules, voices

NOW = datetime(2026, 11, 21, 20, 0, 0)
ON = {"piyo_phone": True, "piyo_phone_claude": True}
ROUND = {"kind": "cloze", "title": "Dagens ord", "items": [
    {"type": "cloze", "word": "飲む", "line": "毎朝コーヒーを{}。", "accepted": ["飲む", "のむ"], "audio": "audio/c1.mp3"}]}
GOOD = {"pack.json": {"rounds": [ROUND]}, "voice.json": {"c1": "毎朝コーヒーを飲む。"}}
ASKED = rules.asked
WRITE = """
    def write(files):
        for name, value in files.items():
            json.dump(value, open(name, "w", encoding="utf-8"))
    """


class FakeVoice:
    said, faults = [], 0

    def __init__(self, _settings):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        pass

    def rest(self):
        return 0

    def speak(self, line):
        if FakeVoice.faults:
            FakeVoice.faults -= 1
            raise RuntimeError("the voice's server is down")
        self.said.append(line)
        return b"wav"


@pytest.fixture
def made(tmp_path, monkeypatch):
    """made(body) -> a Prepare whose Claude Code is a script: `day` its work folder's name, `asked` the prompt."""
    monkeypatch.setenv(piyo_phone.PREVIEW, "1")
    monkeypatch.setattr(voices, "why_not", lambda _s: None)
    monkeypatch.setattr(voices, "usable", lambda _line: None)
    monkeypatch.setattr(voices, "Voice", FakeVoice)
    monkeypatch.setattr(voices, "to_mp3", lambda wav, path: open(path, "wb").write(b"mp3" + wav))
    FakeVoice.said, FakeVoice.faults = [], 0
    monkeypatch.setattr(rules, "asked", lambda _day: ({}, []))         # (GOOD is one small round)
    monkeypatch.setattr(days, "read", lambda n, start, _s, now=None: [
        {"date": f"2026-11-{22 + i}", "new": ["飲む"], "reviews": []} for i in range(int(n))])
    log, script, kept = tmp_path / "asked.txt", tmp_path / "standin.py", []

    def make(body):
        script.write_text("import json, os, sys, time\nday = os.path.basename(os.getcwd())\n"
                          "asked = sys.stdin.buffer.read().decode('utf-8')\n"
                          f"open({str(log)!r}, 'a', encoding='utf-8').write(day + '\\n')\n"
                          "def end(text='ok', error=False):\n"
                          "    print(json.dumps(dict(type='result', session_id='s', result=text, is_error=error)))\n"
                          "    sys.stdout.flush(); sys.exit()\n"
                          f"GOOD = json.loads({json.dumps(GOOD)!r})\n" + textwrap.dedent(WRITE)
                          + textwrap.dedent(body), encoding="utf-8")
        p = prepare.Prepare(lambda: ON, program=[sys.executable, str(script)], now=lambda: NOW)
        p.asked = lambda: log.read_text(encoding="utf-8").split() if log.exists() else []
        kept.append(p)
        return p
    yield make
    for p in kept:
        p.close()


def _finish(p, job, seconds=40):
    end = time.monotonic() + seconds
    while p.running() and time.monotonic() < end:
        time.sleep(0.02)
    assert not p.running()
    return p.view(job)["days"]


def _in(pack_id):
    with zipfile.ZipFile(packs.path_of(pack_id)) as z:
        return json.loads(z.read("pack.json").decode("utf-8")), z.namelist()


def test_each_day_becomes_a_pack_and_no_practice_round_is_kept_for_it(made):
    p = made("write(GOOD); end()")
    assert p.preview("2", "")["days"][0] == {"date": "2026-11-22", "new": 1, "reviews": 0}
    job = p.start(2, "")
    assert _finish(p, job) == [{"date": f"2026-11-{n}", "state": "done", "pack": f"2026-11-{n}-day"} for n in (22, 23)]
    pack, names = _in("2026-11-22-day")
    assert (pack["format"], pack["id"], pack["date"], pack["made"]) == (
        "piyo-pack/0", "2026-11-22-day", "2026-11-22", "2026-11-21T20:00:00")
    assert names == ["pack.json", "audio/c1.mp3"] and pr._ID.match(pack["rounds"][0]["round_id"])
    assert FakeVoice.said == ["毎朝コーヒーを飲む。"] * 2
    assert {x["id"]: x["date"] for x in packs.listing()} == {f"2026-11-{n}-day": f"2026-11-{n}" for n in (22, 23)}
    assert not [f for f in os.listdir(pr.folder("ja")) if f.endswith(".json")]
    assert os.listdir(os.path.join(packs.folder("ja"), "making")) == ["job.json"]


def test_a_round_now_has_no_date_and_never_takes_another_s_name(made):
    p = made("write(GOOD); end()")
    for n in (1, 2):
        assert _finish(p, p.start_now({"kind": "dictation"}))[0]["pack"] == f"2026-11-21-now-{n}"
    pack, _names = _in("2026-11-21-now-2")
    assert "date" not in pack and pack["title"] == "Dagens ord"


def test_what_the_check_finds_is_put_right_in_one_more_turn(made):
    p = made("""
        if "Fix these" in asked:
            assert "--resume" in sys.argv and "no line" in asked
            write(GOOD)
        else:
            write({**GOOD, "voice.json": {"x": "あ"}})
        end()
        """)
    assert _finish(p, p.start(1, ""))[0]["state"] == "done" and len(p.asked()) == 2


def test_a_pack_still_wrong_after_that_is_a_failed_day_that_says_what(made):
    p = made("write({**GOOD, 'pack.json': [1]}); end()")
    day = _finish(p, p.start(1, ""))[0]
    assert day["state"] == "failed" and "pack.json must be" in day["why"] and packs.listing() == []


def test_a_day_that_fails_doesn_t_stop_the_next_and_can_be_made_again(made, tmp_path):
    p = made(f"""
        if day == "2026-11-22-day" and not os.path.exists({str(tmp_path / 'open')!r}):
            end("Anki is closed.")
        write(GOOD); end()
        """)
    job = p.start(2, "")
    assert _finish(p, job) == [{"date": "2026-11-22", "state": "failed", "why": "Anki is closed."},
                               {"date": "2026-11-23", "state": "done", "pack": "2026-11-23-day"}]
    assert not p.retry(job, "2026-11-23") and not p.retry("other", "2026-11-22") and not p.retry(job, None)
    (tmp_path / "open").write_text("")
    assert p.retry(job, "2026-11-22")
    assert _finish(p, job)[0] == {"date": "2026-11-22", "state": "done", "pack": "2026-11-22-day"}


def test_the_plan_s_limit_ends_the_job_without_asking_again(made):
    p = made("""
        if day == "2026-11-23-day":
            end("You've hit your session limit · resets 5am", True)
        write(GOOD); end()
        """)
    got = _finish(p, p.start(4, ""))
    assert [d["state"] for d in got] == ["done", "failed", "failed", "failed"]
    assert {d["why"] for d in got[1:]} == {"You've hit your session limit · resets 5am"}
    assert p.asked() == ["2026-11-22-day", "2026-11-23-day"]


def test_a_voice_that_fails_costs_no_new_writing(made):
    p = made("write(GOOD); end()")
    FakeVoice.faults = prepare.RETRIES
    job = p.start(1, "")
    assert "server is down" in _finish(p, job)[0]["why"]
    again = made("end('not asked')")                                    # (another start of Surasura)
    assert again.view(job)["days"][0]["state"] == "failed" and again.retry(job, "2026-11-22")
    assert _finish(again, job)[0]["state"] == "done" and again.asked() == ["2026-11-22-day"]


def test_a_line_that_fails_once_is_only_tried_again(made):
    p = made("write(GOOD); end()")
    FakeVoice.faults = 1
    assert _finish(p, p.start(1, ""))[0]["state"] == "done"


def test_a_new_job_for_the_same_day_starts_from_nothing(made):
    p = made("write(GOOD); end()")
    FakeVoice.faults = prepare.RETRIES
    _finish(p, p.start(1, ""))
    assert _finish(p, p.start(1, ""))[0]["state"] == "done" and len(p.asked()) == 2


def test_one_job_at_a_time_and_closing_ends_it_with_its_program(made):
    p = made("time.sleep(60)")
    job = p.start(2, "")
    assert p.start(1, "") is None and p.start_now({"kind": "reading"}) is None and not p.retry(job, "2026-11-22")
    end = time.monotonic() + 10
    while not p.asked() and time.monotonic() < end:
        time.sleep(0.02)
    assert p.view(job)["days"][0]["state"] == "writing"
    p.close()
    assert not p.running() and p.view(job)["days"] == [
        {"date": f"2026-11-{n}", "state": "failed", "why": prepare.STOPPED} for n in (22, 23)]
    assert p.start(1, "") is None and not p.retry(job, "2026-11-22")


def test_a_job_cut_off_by_a_crash_reads_as_failed(made):
    os.makedirs(prepare._folder())
    path = os.path.join(prepare._folder(), "job.json")
    day = {"date": "2026-11-22", "id": "2026-11-22-day", "new": [], "reviews": []}
    json.dump({"job": "ab12", "days": [dict(day, state="voices"), dict(day, state="done")]}, open(path, "w"))
    assert [d["state"] for d in made("").view("ab12")["days"]] == ["failed", "done"]
    for broken in ("nope", '{"job": "ab12", "days": [{"date": "x"}]}',
                   json.dumps({"job": "ab12", "days": [dict(day, id="../..", state="failed")]})):
        open(path, "w").write(broken)
        assert made("").view("ab12") is None


def test_what_is_missing_is_said_before_anything_starts(made, monkeypatch):
    p = made("")
    monkeypatch.setattr(voices, "why_not", lambda _s: "Install the voice first.")
    for ask in (lambda: p.preview(1, ""), lambda: p.start(1, ""), lambda: p.start_now({"kind": "reading"})):
        with pytest.raises(ValueError, match="Install the voice"):
            ask()
    for off in ({}, {"piyo_phone": True}, {"piyo_phone_claude": True}):
        with pytest.raises(ValueError, match="Turn on"):
            prepare.Prepare(lambda: off, program=["x"]).preview(1, "")
    monkeypatch.setattr(prepare.claude_run, "find", lambda: None)
    with pytest.raises(ValueError, match="isn't installed"):
        prepare.Prepare(lambda: ON).preview(1, "")
    assert not p.asked()


def test_a_switch_turned_off_while_the_words_are_read_starts_nothing(made, monkeypatch):
    """Anki may take a while to answer: the stop that comes with the switch finds no job yet."""
    p, now, read = made("write(GOOD); end()"), dict(ON), days.read
    p._settings = lambda: now

    def slow(*args, **more):
        now.clear()
        p.stop()
        return read(*args, **more)
    monkeypatch.setattr(days, "read", slow)
    with pytest.raises(ValueError, match="Turn on"):
        p.start(1, "")
    assert not p.running() and not p.asked()


def test_a_day_made_again_starts_nothing_once_the_switch_is_off(made, monkeypatch):
    p, now = made("end('no')"), dict(ON)
    p._settings = lambda: now
    job = p.start(1, "")
    _finish(p, job)
    monkeypatch.setattr(p, "_ready", now.clear)                             # (turned off just after it was looked at)
    assert p.retry(job, "2026-11-22")
    assert "Turn on" in p.view(job)["days"][0]["why"] and not p.running() and len(p.asked()) == 1


def test_a_day_with_a_round_left_out_isn_t_done(made, monkeypatch):
    monkeypatch.setattr(rules, "asked", ASKED)
    p = made("write(GOOD); end()")
    day = _finish(p, p.start(1, ""))[0]
    assert (day["state"], day["why"]) == ("failed", "there is no dictation round") and len(p.asked()) == 2


def test_what_is_missing_when_a_day_is_made_again_is_that_day_s_reason(made, monkeypatch):
    p = made("end('no')")
    job = p.start(1, "")
    _finish(p, job)
    monkeypatch.setattr(voices, "why_not", lambda _s: "Install the voice first.")
    assert not p.retry(job, "2026-11-23") and p.retry(job, "2026-11-22")
    assert p.view(job)["days"] == [{"date": "2026-11-22", "state": "failed", "why": "Install the voice first."}]
    assert not p.running() and len(p.asked()) == 1


def test_a_day_made_again_keeps_its_old_pack_until_the_new_one_is_whole(made, monkeypatch):
    monkeypatch.setattr(days, "read_dates", lambda dates, _s, now=None: [
        {"date": d, "new": ["飲む"], "reviews": []} for d in dates])
    p = made("write(GOOD); end()")
    _finish(p, p.start(1, ""))
    first = _in("2026-11-22-day")[0]["rounds"][0]["round_id"]
    broken = made("end('Anki is closed', error=True)")
    assert _finish(broken, broken.start_dates(["2026-11-22"]))[0]["state"] == "failed"
    assert _in("2026-11-22-day")[0]["rounds"][0]["round_id"] == first
    again = made("write(GOOD); end()")
    assert _finish(again, again.start_dates(["2026-11-22"]))[0]["state"] == "done"
    assert _in("2026-11-22-day")[0]["rounds"][0]["round_id"] != first


def test_a_pack_being_read_is_replaced_once_it_is_let_go(made, monkeypatch):
    """Windows refuses to replace an open file, and a phone fetches packs while others are made."""
    p = made("write(GOOD); end()")
    _finish(p, p.start(1, ""))
    real, left = os.replace, [2]

    def held(a, b):
        if str(b).endswith(".piyo") and left[0]:
            left[0] -= 1
            raise PermissionError(13, "in use", b)
        return real(a, b)
    monkeypatch.setattr(prepare, "HELD_LOOK_S", 0.01)
    monkeypatch.setattr(prepare.os, "replace", held)
    assert _finish(p, p.start(1, ""))[0]["state"] == "done" and left == [0]
