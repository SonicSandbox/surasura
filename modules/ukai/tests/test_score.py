# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's score (UKAI-SCORE, CONTRACT.md v10): the route's own rules over a stand-in worker — the body, the answer's
shape (New arrivals' estimate as the line shows it), the wait and its `pending`, the scratch folder, the fetch's tick,
hold, once-a-day and 20-a-day — on real lines from tests/Test Resources (ja + zh).

What a wrong answer would cost a learner: a score that isn't the arrival's figure (two numbers for one video), a
YouTube call past his tick or the day's cap (a 24-hour hold on every YouTube call), a scratch file written into his
library, a count of words that isn't the list it shows."""
import json
import os
import threading
import time
import types

import pytest

from app import cues as cue_reader
from app import door
from modules.ukai import score, stats

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
FILES = {"ja": "placed_episode.srt", "zh": "night_market.srt"}


def lines_of(language):
    path = os.path.join(REPO, "tests", "Test Resources", language, FILES[language])
    return [[c.start / 1000, c.end / 1000, c.text] for c in cue_reader.read(path, language)]


class Worker:
    """The arrivals worker's client as the route asks it: answers `estimate` with `answer` after `delay` s."""

    def __init__(self, answer, delay=0.0):
        self.answer, self.delay, self.asked = answer, delay, []

    def estimate(self, path, placed=(), callback=None, pressed=False):
        self.asked.append((path, pressed))
        reply = dict(self.answer, path=path)
        if self.delay:
            threading.Timer(self.delay, callback, (reply,)).start()
        else:
            callback(reply)


def estimate(words, uses, n_new=None, known=900, counted=1000, reason=None):
    out = {"words": words, "uses": uses, "n_new_top": len(words) if n_new is None else n_new, "known": known,
           "counted": counted, "known_pct": round(known / counted * 100, 2) if counted else None, "ks": [10, 9, 0],
           "exact": True}
    if reason:
        out.update(reason=reason, n_new_top=None, words=[], uses=[])
    return out


class Call:
    def __init__(self, groups, body=None):
        self.groups, self._body = groups, body

    def json(self):
        return self._body


@pytest.fixture
def held(monkeypatch):
    """A library open in `language` (its store a stand-in: the video in it or not, by `inside`)."""
    state = {"language": "ja", "inside": False, "worker": Worker(estimate([["怪我", "ケガ"]], [3])),
             "values": {}, "libraries": ["ja", "zh"]}
    opener = types.SimpleNamespace(data_dir="unused", handle=lambda: object(), close=lambda: None)
    monkeypatch.setattr(stats, "item_of", lambda _s, _site, _v: 7 if state["inside"] else None)
    monkeypatch.setattr(stats, "removed_of", lambda _s, _site, _v: None)
    scores = score.Scores()
    table = score.routes(lambda: types.SimpleNamespace(language=state["language"], opener=opener),
                         lambda: state["values"], lambda: types.SimpleNamespace(client=state["worker"]),
                         lambda: state["libraries"], scores)
    post = next(fn for k, fn in table.items() if k.startswith("POST"))
    get = next(fn for k, fn in table.items() if k.startswith("GET"))
    state.update(post=lambda site, video, body: post(Call((site, video), body)),
                 get=lambda site, video: get(Call((site, video))), scores=scores)
    return state


def body(language, lines=None, **more):
    return dict({"schema": 1, "language": language, "title": "テスト", "cues": lines or lines_of(language)}, **more)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_line_is_the_estimates_figures_the_words_most_used_first(held, language):
    """The answer is the worker's estimate as the line shows it: `new` its *N new if started next*, the % rounded in
    its band, the words most used first (the order met among equals), never more than the count, and the words
    listed + the rest = the count."""
    words = [[f"w{n}", f"r{n}"] for n in range(14)]
    uses = [1, 5, 2, 5, 1, 1, 9, 1, 1, 1, 1, 1, 1, 1]
    held.update(language=language, worker=Worker(estimate(words, uses)))
    got = held["post"]("netflix", "81234567", body(language))
    assert got["new"] == 14 and got["pct"] == 90 and got["band"] in ("ok", "warn", "plain")
    assert got["new_words"][:4] == ["w6", "w1", "w3", "w2"]             # 9, 5, 5 (met first), 2
    assert len(got["new_words"]) == stats.SHOWN and len(got["new_words"]) + got["new_more"] == got["new"]
    assert got["study"] is True and got["fresh"] and got["why"] is None and got["lines"] == len(lines_of(language))
    assert held["worker"].asked[0][1] is True                           # pressed: before the tray's waiting asks
    assert held["get"]("netflix", "81234567") == got                    # kept for the GET
    # UKAI-POPUP: the popup's list — every word with its reading, in the same order, the ten first
    assert got["new_list"][:4] == [["w6", "r6"], ["w1", "r1"], ["w3", "r3"], ["w2", "r2"]]
    assert len(got["new_list"]) == 14 and got["new_list_more"] == 0
    assert [pair[0] for pair in got["new_list"][:stats.SHOWN]] == got["new_words"]


def test_the_popups_list_past_200_counts_the_rest(held):
    """UKAI-POPUP: a video with 230 new words lists 200 with their readings and counts 30 more (`new_list` +
    `new_list_more` == `new`), the ten of `new_words` first."""
    words = [[f"語{n}", f"ゴ{n}"] for n in range(230)]
    held["worker"] = Worker(estimate(words, [1] * 230))
    got = held["post"]("netflix", "1", body("ja"))
    assert got["new"] == 230 and len(got["new_list"]) == stats.LISTED == 200 and got["new_list_more"] == 30
    assert got["new_list"][:3] == [["語0", "ゴ0"], ["語1", "ゴ1"], ["語2", "ゴ2"]]
    assert [w for w, _r in got["new_list"][:stats.SHOWN]] == got["new_words"]


def test_a_list_longer_than_the_count_is_trimmed_to_the_count_never_the_count_to_the_list(held):
    held["worker"] = Worker(estimate([["a", "a"], ["b", "b"], ["c", "c"]], [1, 2, 3], n_new=2))
    got = held["post"]("netflix", "1", body("ja"))
    assert got["new"] == 2 and got["new_words"] == ["c", "b"] and got["new_more"] == 0
    assert got["new_list"] == [["c", "c"], ["b", "b"]] and got["new_list_more"] == 0


def test_no_generate_yet_shows_the_percent_and_says_generate(held):
    held["worker"] = Worker(estimate([], [], reason="no-plan"))
    got = held["post"]("netflix", "1", body("ja"))
    assert got["new"] is None and got["pct"] == 90 and got["why"] == stats.NOT_COUNTED
    assert got["study"] is False and got["fresh"] is False and got["new_words"] == []
    assert got["new_list"] == [] and got["new_list_more"] == 0


def test_only_music_marks_counts_nothing_and_says_no_words(held):
    held["worker"] = Worker(estimate([], [], known=0, counted=0))
    assert held["post"]("netflix", "1", body("ja", [[0, 2, "♪"], [3, 5, "[音楽]"]])) == {"none": score.NO_WORDS}


def test_a_cold_worker_answers_counting_then_the_get_has_the_figure(held, monkeypatch):
    monkeypatch.setattr(score, "WAIT_S", 0.05)
    held["worker"] = Worker(estimate([["怪我", "ケガ"]], [2]), delay=0.4)
    first = score.score(held["scores"], types.SimpleNamespace(language="ja"), "netflix", "9", score.body_of(
        body("ja"), "netflix"), held["worker"], {}, wait=0.05)
    assert first == {"pending": score.COUNTING}
    deadline = time.monotonic() + 5
    while (held["scores"].get(("ja", "netflix", "9")) or {}).get("answer", {}).get("pending") and \
            time.monotonic() < deadline:
        time.sleep(0.02)
    assert held["get"]("netflix", "9")["new"] == 1


@pytest.mark.parametrize("bad", [{"schema": 1, "language": "ja", "cues": []},
                                 {"schema": 1, "language": "ja", "cues": [[0, 1, "あ"]] * 20001},
                                 {"schema": 1, "language": "ja", "cues": [[0, "x", "あ"]]},
                                 {"schema": 1, "language": "ja", "cues": [["0", 1, "あ"]]},
                                 {"schema": 2, "language": "ja", "cues": [[0, 1, "あ"]]},
                                 {"schema": 1, "language": "en", "cues": [[0, 1, "a"]]},
                                 {"schema": 1, "language": "ja"}])          # (no cues: only YouTube's fetch)
def test_a_body_the_contract_doesnt_take_is_a_400(held, bad):
    with pytest.raises(door.RouteError) as e:
        held["post"]("netflix", "1", bad)
    assert e.value.status == 400


def test_crlf_inside_a_line_mixed_scripts_and_traditional_chinese_are_kept_as_written(held):
    """A line's own break stays one cue (CRLF read as LF); kana, kanji, Latin and Traditional script kept as sent."""
    held["post"]("netflix", "2", body("ja", [[1.5, 3, "ねえ、Tom\r\n怪我したの？"], [4, 5, "OK！大丈夫"]]))
    with open(held["scores"].get(("ja", "netflix", "2"))["path"], encoding="utf-8") as f:
        assert f.read() == ("1\n00:00:01,500 --> 00:00:03,000\nねえ、Tom\n怪我したの？\n\n"
                            "2\n00:00:04,000 --> 00:00:05,000\nOK！大丈夫\n\n")
    held["language"] = "zh"
    held["post"]("netflix", "3", body("zh", [[0, 2, "這是夜市，臺灣的味道"]]))
    with open(held["scores"].get(("zh", "netflix", "3"))["path"], encoding="utf-8") as f:
        assert "這是夜市，臺灣的味道" in f.read()


def test_another_language_or_a_video_in_the_library_is_refused_with_why(held):
    with pytest.raises(door.RouteError) as e:
        held["post"]("netflix", "1", body("zh"))
    assert e.value.status == 409 and e.value.kind == "refused" and "Japanese" in e.value.message
    held["libraries"] = ["ja"]
    with pytest.raises(door.RouteError) as e:
        held["post"]("netflix", "1", body("zh"))
    assert "no Chinese library" in e.value.message
    held["inside"] = True
    with pytest.raises(door.RouteError) as e:
        held["post"]("netflix", "1", body("ja"))
    assert (e.value.status, e.value.kind) == (409, "in")


def test_only_the_scratch_folder_is_written_40_kept_none_older_than_7_days(held, tmp_path):
    root = os.environ["SURASURA_TEST_ROOT"]
    before = {os.path.join(d, f) for d, _s, fs in os.walk(root) for f in fs}
    for n in range(41):
        held["post"]("netflix", str(n), body("ja", [[0, 1, "怪我"]]))
    where = score.folder()
    after = {os.path.join(d, f) for d, _s, fs in os.walk(root) for f in fs}
    assert all(p.startswith(where) for p in after - before)
    assert len(os.listdir(where)) == score.KEEP
    old = os.path.join(where, "netflix-40.srt")
    os.utime(old, (time.time() - 8 * 86400,) * 2)
    held["post"]("netflix", "41", body("ja", [[0, 1, "怪我"]]))
    assert not os.path.exists(old)


# --- YouTube's last rung: the fetch ----------------------------------------------------------------------------- #

@pytest.fixture
def fetched(held, monkeypatch):
    """The downloader's fetch a stand-in (no network): writes a transcript + sidecar as the downloader does."""
    import modules.youtube_downloader as yd
    from modules.ukai import youtube as links
    calls = []

    def fake(url, lang, folder):
        calls.append(url)
        if held.get("no_captions"):
            return [], "no-captions"
        here = os.path.join(folder, "Processed", "YouTube", "チャンネル")
        os.makedirs(here, exist_ok=True)
        path = os.path.join(here, f"動画 [{url[-11:]}].txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write("動画\nチャンネル | 2026-12-17 | 3:00\nCaptions: Japanese (manual)\n" + url + "\n\n" + "-" * 60 +
                    "\n\n怪我したの？\n")
        with open(os.path.splitext(path)[0] + ".surasura.json", "w", encoding="utf-8") as f:
            json.dump({"video_id": url[-11:], "cues": [["怪我したの？", 1]]}, f, ensure_ascii=False)
        return [path], None
    monkeypatch.setattr(yd, "fetch_transcript", fake)
    monkeypatch.setattr(links, "refused",
                        lambda values, hold=True: None if values.get("ok", True) is True else values["ok"])
    from app import youtube_hold
    monkeypatch.setattr(youtube_hold, "held", lambda site=None, now=None: held.get("hold"))
    return calls


def _settle(held, video):
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        got = (held["scores"].get(("ja", "youtube", video)) or {}).get("answer") or {}
        if "pending" not in got and not held["scores"]._fetching.locked():
            return got
        time.sleep(0.02)
    raise AssertionError("the fetch never ended")


def test_a_fetch_is_pending_then_scored_and_never_twice_a_day(held, fetched):
    vid = "Qm7xT2bLp9A"
    assert held["post"]("youtube", vid, {"schema": 1, "language": "ja"}) == {"pending": score.TRANSCRIPT}
    assert _settle(held, vid)["source"] == "download"
    held["post"]("youtube", vid, {"schema": 1, "language": "ja"})
    _settle(held, vid)                                              # (a second fetch would run on its thread)
    assert len(fetched) == 1                                        # the day's fetch reused: no second call
    assert score.kept_transcript(vid) is not None                   # D3: Send lands this one


def test_lines_sent_never_fetch(held, fetched):
    held["post"]("youtube", "Qm7xT2bLp9B", body("ja", asr=True, source="player"))
    assert fetched == []


def test_no_tick_is_risk_the_downloader_off_is_refused_the_hold_is_held_in_a_few_words(held, fetched, monkeypatch):
    from modules.ukai import youtube as links
    held["values"] = {"ok": links.TICK}
    with pytest.raises(door.RouteError) as e:
        held["post"]("youtube", "Qm7xT2bLp9C", {"schema": 1, "language": "ja"})
    assert (e.value.status, e.value.kind) == (409, "risk")
    held["values"] = {"ok": links.OFF}
    with pytest.raises(door.RouteError) as e:
        held["post"]("youtube", "Qm7xT2bLp9C", {"schema": 1, "language": "ja"})
    assert (e.value.kind, e.value.message) == ("refused", links.OFF)
    held["values"], held["hold"] = {}, time.time() + 3600
    with pytest.raises(door.RouteError) as e:
        held["post"]("youtube", "Qm7xT2bLp9C", {"schema": 1, "language": "ja"})
    assert e.value.kind == "held" and e.value.message.startswith("YouTube says wait")     # (FRICTION-UKAI: a few
    from app import youtube_hold                                                            # words, never the sentence)
    assert youtube_hold.HEAD not in e.value.message
    assert fetched == []


def test_no_captions_says_so_and_the_21st_automatic_fetch_waits_for_a_press(held, fetched):
    held["no_captions"] = True
    held["post"]("youtube", "Qm7xT2bLp9D", {"schema": 1, "language": "ja"})
    assert _settle(held, "Qm7xT2bLp9D") == {"none": score.NO_CAPTIONS}
    held["no_captions"] = False
    where = score.folder()
    record = score.fetches(where)
    record["auto"] = score.DAY_CAP
    score._keep_fetches(where, record)
    with pytest.raises(door.RouteError) as e:
        held["post"]("youtube", "Qm7xT2bLp9E", {"schema": 1, "language": "ja"})
    assert (e.value.status, e.value.kind) == (409, "cap")
    held["post"]("youtube", "Qm7xT2bLp9E", {"schema": 1, "language": "ja", "press": True})
    _settle(held, "Qm7xT2bLp9E")
    assert score.fetches(where)["auto"] == score.DAY_CAP             # a press isn't one of the day's 20


def test_send_lands_the_days_fetch_without_a_second_call(held, fetched, tmp_path):
    """D3 (Sonic: yes): the Send of a video scored by a fetch today copies that transcript into the library's folder
    (the downloader's layout, its sidecar beside it) — score + Send = one YouTube call."""
    vid = "Qm7xT2bLp9F"
    held["post"]("youtube", vid, {"schema": 1, "language": "ja"})
    _settle(held, vid)
    processed = str(tmp_path / "data" / "Processed")
    path = score.land_kept(vid, processed)
    assert path.startswith(processed) and os.path.isfile(path) and len(fetched) == 1
    assert os.path.isfile(os.path.splitext(path)[0] + ".surasura.json")


def test_the_routes_are_in_the_paired_set():
    """Unpaired → 401 is the door's own check: every route but hello's and the pairing's needs the token."""
    import modules.ukai as ukai
    table = ukai.routes(writer=lambda: None, settings=dict)
    assert any("/v1/score/" in k and k.startswith("POST") for k in table)
    assert any("/v1/score/" in k and k.startswith("GET") for k in table)
    assert any("/v1/study/" in k for k in table) and ukai.CONTRACT >= 10


def test_a_title_with_no_new_word_offers_no_study():
    """▶ only when there is something to study: no new word (everything known) -> `study` false, the figure kept."""
    got = score.shape(estimate([], [], n_new=0), 10, False, False, "page")
    assert got["new"] == 0 and got["study"] is False and got["fresh"] is True and got["new_words"] == []


def test_one_fetch_at_a_time_another_video_waits_and_the_same_one_is_pending(held, fetched, monkeypatch):
    """Rung 3 runs one yt-dlp call at a time (the hold's pace): while one video's fetch runs, another's answers
    *fetching another* (409), and the same video's ask again is the same `pending` — never *no captions* from the
    record its own fetch claimed."""
    import modules.youtube_downloader as yd
    go, real = threading.Event(), yd.fetch_transcript

    def slow(url, lang, folder):
        go.wait(10)
        return real(url, lang, folder)
    monkeypatch.setattr(yd, "fetch_transcript", slow)
    assert held["post"]("youtube", "Qm7xT2bLp9G", {"schema": 1, "language": "ja"}) == {"pending": score.TRANSCRIPT}
    with pytest.raises(door.RouteError) as e:
        held["post"]("youtube", "Qm7xT2bLp9H", {"schema": 1, "language": "ja"})
    assert (e.value.status, e.value.message) == (409, score.RUNNING)
    assert held["post"]("youtube", "Qm7xT2bLp9G", {"schema": 1, "language": "ja"}) == {"pending": score.TRANSCRIPT}
    go.set()
    assert _settle(held, "Qm7xT2bLp9G")["source"] == "download" and len(fetched) == 1


def test_a_fetch_that_fails_still_counts_and_isnt_asked_again_today(held, fetched, monkeypatch):
    """yt-dlp throwing is a call made all the same: the video's once-a-day and the day's cap count it, so a broken
    video never runs a fetch at every popup open."""
    import modules.youtube_downloader as yd
    calls = []

    def broken(url, lang, folder):
        calls.append(url)
        raise RuntimeError("yt-dlp exited 1")
    monkeypatch.setattr(yd, "fetch_transcript", broken)
    held["post"]("youtube", "Qm7xT2bLp9J", {"schema": 1, "language": "ja"})
    _settle(held, "Qm7xT2bLp9J")
    assert score.fetches(score.folder())["auto"] == 1
    assert held["post"]("youtube", "Qm7xT2bLp9J", {"schema": 1, "language": "ja"}) == {"none": score.NO_CAPTIONS}
    assert len(calls) == 1


def test_a_hold_set_during_the_fetch_or_no_ytdlp_gives_the_claim_back(held, fetched, monkeypatch):
    """No YouTube call made (the hold set meanwhile, yt-dlp not there): the video isn't spent for the day and the
    day's count is as it was — the next open tries again."""
    import modules.youtube_downloader as yd
    for why in ("held", "no-ytdlp"):
        monkeypatch.setattr(yd, "fetch_transcript", lambda url, lang, folder, why=why: ([], why))
        held["post"]("youtube", "Qm7xT2bLp9K", {"schema": 1, "language": "ja"})
        _settle(held, "Qm7xT2bLp9K")
        record = score.fetches(score.folder())
        assert record["auto"] == 0 and "Qm7xT2bLp9K" not in record["videos"]


def test_todays_fetched_transcript_outlives_a_full_sweep(held, fetched):
    """D3's transcript stays while the day's record names it, however many other videos are scored after it."""
    held["post"]("youtube", "Qm7xT2bLp9L", {"schema": 1, "language": "ja"})
    _settle(held, "Qm7xT2bLp9L")
    for n in range(score.KEEP + 5):
        held["post"]("netflix", f"7{n:07d}", body("ja"))
    assert score.kept_transcript("Qm7xT2bLp9L") is not None
    assert len([n for n in os.listdir(score.folder()) if n.endswith(".srt")]) <= score.KEEP
