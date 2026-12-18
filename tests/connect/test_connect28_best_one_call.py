"""CONNECT-28 s2: under *Card sentences: Best*, a word cut from another episode's line is made there in the job's ONE
Anki Miner call — also when that line is the later of two caption events with one start.

Kantan-SD 8 (2026-11-22) measured Best at 1.5x Nearest; about 12 s of it was a second Anki Miner start for two words
whose borrowed line came back `not_found`. Both lines were a SubsPlease two-speaker caption: two Dialogue events with
one start, the word on the later one. Anki Miner names a `line_start` by the EARLIER event of a tie (3.14
`cli/api/lines.py:109` `nearest_line`), so the word wasn't there, went back to its own line (`runner._back_home`) and
waited for the job's next batch — a whole Anki Miner start and setup for one or two words. AM-FIX's
`runfile.named_by_text` (2026-11-23) names such a word by its event's text; these tests hold that for the other
episodes of Best's call too, end to end against the stand-in Anki Miner, which follows Anki Miner's tie rule here
(plan "ties").

Real lines: `ja/tv_captions.ass` (a broadcast's captions: a ruby event, then the line's two halves, one start) and the
real `zh/night_market.srt` cues written as the two-event caption a fansub makes of a two-row cue.
"""
import os

import pytest

from app import analyzer
from app.connect import anki_miner, fields, runfile, runner
from tests.connect.fake_anki_miner import LAPIS_EXPORT
from tests.connect.test_kantan_sd6_several_episodes import APP, FILES, _words

RESOURCES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Test Resources")
TV = os.path.join(RESOURCES, "ja", "tv_captions.ass")


def _zh_captions(tmp_path):
    """night_market.srt's cues 2-5 as a fansub writes them: cue 3's two rows two events with one start."""
    rows = [("0:00:04.10", "0:00:07.35", "今天我们要去台北的夜市吃东西。"),
            ("0:00:07.90", "0:00:11.00", r"{\pos(380,900)}這家店的牛肉麵非常有名，\N"),
            ("0:00:07.90", "0:00:11.00", r"{\pos(380,1020)}每天都有很多人排隊。\N"),
            ("0:00:11.40", "0:00:14.20", "我们先点一碗牛肉面，"),
            ("0:00:14.20", "0:00:16.90", "再来一杯珍珠奶茶。")]
    lines = ["[Script Info]", "ScriptType: v4.00+", "", "[Events]",
             "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"]
    lines += [f"Dialogue: 0,{a},{b},Default,,0,0,0,,{text}" for a, b, text in rows]
    path = tmp_path / "第04話.zh.ass"
    path.write_bytes("\r\n".join(lines).encode("utf-8-sig"))      # CRLF + BOM, as fansub files often are
    return str(path)


def _on_a_later_event(path, lang, word):
    """Is the picked word's line, at its start, a tie whose first event doesn't hold it (Anki Miner's `line_start`
    would name the wrong event)?"""
    events = runfile._events(path, lang)
    tied = [i for i, (start, _t) in enumerate(events) if abs(start - word["line_start"]) <= runfile.TIE_S]
    folded = [runfile._fold(analyzer.ass_dialogue_text(events[i][1], lang)) for i in tied]
    wanted = [runfile._fold(x) for x in (word.get("surface"), word["word"]) if x]
    holder = next((n for want in wanted for n, text in enumerate(folded) if want and want in text), None)
    return len(tied) > 1 and holder not in (None, 0)


@pytest.fixture
def best_call(tmp_path, fake_miner, monkeypatch):
    """mine_batch of episode 01's own words with episode 04's borrowed words in the same call (Best's `more`)."""
    monkeypatch.setattr(anki_miner, "POLL_S", 0.05)
    videos = {}
    for name in ("第01話.mkv", "第04話.mkv"):
        videos[name] = tmp_path / name
        videos[name].write_bytes(b"\x1aE\xdf\xa3")          # the stand-in never opens it

    def run(lang, source, theirs):
        here = FILES[lang][0]
        words = _words(here, lang, 2)
        more = [{"video": str(videos["第04話.mkv"]), "subtitle": source, "words": theirs, "subtitle_offset": 0.0,
                 "show": "ぼっち・ざ・ろっく！", "place": (1, 4)}]
        done = anki_miner.mine_batch(fake_miner.path, lang, "job-1", str(videos["第01話.mkv"]), here, words,
                                     fields.from_export(LAPIS_EXPORT), "Surasura", str(tmp_path / "runs" / "job-1"),
                                     "http://127.0.0.1:9", more=more)
        return done, words
    return run


def _borrowed(lang, tmp_path):
    source = TV if lang == "ja" else _zh_captions(tmp_path)
    theirs = [w for w in _words(source, lang, 60, every=True) if _on_a_later_event(source, lang, w)]
    assert theirs, "the real captions hold words on a tie's later event (the test's premise)"
    return source, theirs


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_word_best_cuts_from_a_captions_later_event_is_made_there_in_the_one_call(best_call, fake_miner, tmp_path,
                                                                                    lang):
    # why: named by its start, such a word came back not_found, went home and cost a whole second Anki Miner start
    # (Kantan-SD 8: ~12 s of Best's 1.5x); named by its event's text it is made on Best's line, in the one call
    fake_miner.plan(app=APP, features=["word-from-line"], ties=True)
    source, theirs = _borrowed(lang, tmp_path)
    done, words = best_call(lang, source, theirs)
    assert fake_miner.commands().count("mine") == 1, "one call"
    (sent,) = fake_miner.run_files()
    own, other = sent["episodes"]
    assert other["subtitle_file"] == os.path.abspath(source)
    assert other["words"] and all("line_text" in e and "line_start" not in e for e in other["words"]), \
        "every borrowed word on a later event is named by that event's text"
    assert [o["word"] for o in done["outcomes"]] == [w["word"] for w in words + theirs]
    assert [o["outcome"] for o in done["outcomes"]] == ["made"] * (len(words) + len(theirs))
    assert not {o["outcome"] for o in done["outcomes"]} & set(runner.BACK_HOME), "no word goes home: no second call"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_stand_in_names_a_ties_earlier_event_by_its_start_as_anki_miner_does(best_call, fake_miner, tmp_path,
                                                                                 lang):
    # why: the test above bites only if the stand-in answers a later event's word named by its start the way Anki
    # Miner did in Kantan-SD 8's run (not_found, a reason `_back_home` sends home). An Anki Miner without
    # word-from-line gets no `line_text` (`named_by_text` leaves the entry as it is), so the start goes as before.
    fake_miner.plan(app=APP, features=[], ties=True)
    source, theirs = _borrowed(lang, tmp_path)
    done, words = best_call(lang, source, theirs)
    (sent,) = fake_miner.run_files()
    assert all("line_start" in e and "line_text" not in e for e in sent["episodes"][1]["words"])
    borrowed = done["outcomes"][len(words):]
    assert [o["outcome"] for o in done["outcomes"][:len(words)]] == ["made"] * len(words), \
        "the episode's own words, on lines no other event shares, are made: not_found is the tie's alone"
    assert [o["outcome"] for o in borrowed] == ["not_found"] * len(theirs)
    assert {o["outcome"] for o in borrowed} <= set(runner.BACK_HOME)
