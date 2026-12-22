"""⇄ and *Add now* on a line of a YouTube or bilibili title (ONLINE-LINE, 2026-12-22).

Connect makes cards from these titles itself, yet a line picked on the journey was always refused (*can't find that line
in its file now*): the look-up read .srt / .ass alone, and a downloaded title's file is a transcript. What is held here:
the door over HTTP takes the press and keeps it (video fetched already or not), Swap's look makes its job, and the card's
line is the pressed sentence's in the captions that come down with the video — which break it into other lines, or word
it otherwise; one fetch serves the title's own job and every press on it; a title Connect can never fetch is refused in
its own words. What a wrong answer costs: a press refused for a card Connect would make, a card from another sentence, or
the same video downloaded once a word.

Real Japanese and Chinese lines (tests/Test Resources), written as the downloader writes a transcript. Never the network.
"""
import os

import pytest

from app import analyzer, cues, library_store
from app.connect import door_routes, online, pick, runner, swap
from modules.youtube_downloader import downloader
from tests import cli_helpers as h
from tests import connect_helpers as c
from tests.connect.test_kantan_sl_swap import CASES, JA, ZH, Anki, _lists, ledger  # noqa: F401  (`ledger`: the fixture)
from tests.connect.test_online_video import JOB, WEB, steps  # noqa: F401  (`steps`: the fixture)
from tests.connect.test_swap_time import _post, _settings, opened  # noqa: F401  (`opened`: the fixture)

LINKS = {"youtube": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
         "bilibili.com": "https://www.bilibili.com/video/BV1xx411c7mD",
         "bilibili": "https://www.bilibili.tv/en/video/4786094886751232"}


def _title(lang, site="youtube", kind="manual", url=None):
    """An online title in NOW, its file and sidecar as the downloader writes them from the case's real lines -> (item id,
    [(line, second)])."""
    said = [(q.text, q.start // 1000) for q in cues.read(JA if lang == "ja" else ZH, lang) if q.counted]
    vid = {"youtube": "dQw4w9WgXcQ", "bilibili.com": "BV1xx411c7mD", "bilibili": "4786094886751232"}[site]
    info = {"id": vid, "title": "毎日の会話" if lang == "ja" else "夜市小吃日记", "channel": "ゆっくり日本語",
            "webpage_url": LINKS[site] if url is None else url}
    folder = h.seed_library(lang, files=[], templates=False)
    body = "".join(analyzer.close_cue(t) for t, _s in said) if site != "youtube" else " ".join(t for t, _s in said)
    path = os.path.join(folder, downloader.transcript_name(info, site, True))
    with open(path, "w", encoding="utf-8") as f:
        f.write(downloader.build_text(info, body, lang, kind))
    downloader.write_sidecar(path, info, said)
    h.write_settings(target_language=lang, connect_enabled=True)
    data_dir, user_files = c.dirs(lang)
    assert library_store.maintain(lang, data_dir, user_files, from_folders=True) == library_store.EXIT_DONE
    _lists(lang)
    with c.store(lang) as s:
        item = next(i for i in s.ids("now") if str(s.item(i)["rel_path"]).endswith(os.path.basename(path)))
        assert s.item(item)["source_type"] == ("youtube" if site == "youtube" else "bilibili")
    return item, said


def _press(opened, lang, route, item, line, second=None):       # noqa: F811
    lid = "p1a2b3c4d" if second is None else f"{item}:{second * 1000}"
    return _post(opened, route, lang, {"word": CASES[lang][0], "line_id": lid, "item": item, "line": line, "at": 1})


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("site", ["youtube", "bilibili.com"])
@pytest.mark.parametrize("route, kind, timed", [("swap/queue", "manual", True), ("card/make", "native auto", False)])
def test_a_transcripts_line_is_kept_and_its_job_made_from_that_line(ledger, opened, lang, site, route, kind,  # noqa: F811
                                                                    timed):
    # why: each of these was refused as gone, though Connect mines the title itself
    item, said = _title(lang, site, kind)
    line, second = next((t, s) for t, s in said if CASES[lang][2] in t)
    got = _press(opened, lang, route, item, line, second if timed else None)
    assert got.get("ok"), got
    swap.look(runner.Steps(_settings()), ledger, lang, anki=Anki(), files=5)
    row = swap._rows(ledger, "id = ?", (got["id"],))[0]
    assert (row["state"], row["item_id"], row["line"]) == (swap.QUEUED, item, line), row
    assert row["line_id"] == f"{item}:{second * 1000}"
    spec = swap.spec_of(row["job_id"], lang)
    assert spec["pressed"] and spec["at"] == second * 1000


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_line_not_in_the_transcript_is_gone_and_a_title_never_fetched_says_so(ledger, opened, lang):      # noqa: F811
    # why: a refusal says which: the line gone, or a video Connect can never fetch (bilibili.tv); nothing is asked
    item, said = _title(lang)
    assert _press(opened, lang, "swap/queue", item, "無い台詞無い台詞" if lang == "ja" else "没有这句话没有这句话")[
        "error"] == door_routes.GONE
    assert not ledger.conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'swaps'").fetchone() or \
        not swap._rows(ledger, "1 = 1")


def test_a_bilibili_tv_line_is_refused_in_its_own_words(ledger, opened):     # noqa: F811
    item, said = _title("zh", "bilibili")
    got = _press(opened, "zh", "swap/queue", item, said[0][0])
    assert (got.get("kind"), got.get("error")) == ("refused", online.BILIBILI), got


def _captions(tmp_path, blocks):
    path = str(tmp_path / "captions.srt")
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(f"{n}\n{online._stamp(a)} --> {online._stamp(b)}\n{t}\n\n" for n, (a, b, t) in
                        enumerate(blocks, 1)))
    return path


SPLIT = {"ja": ("ペンを借りてもいいですか", ["すみません", "ペンを", "借りてもいいですか", "はいどうぞ"], ("借りる", "カリル"), 1),
         "zh": ("我们先点一碗牛肉面", ["今天很热", "我们先点", "一碗牛肉面", "谢谢"], ("牛肉面", ""), 1)}


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_card_is_the_pressed_sentence_where_the_captions_break_it_and_never_its_twin(tmp_path, lang):
    # why: the captions that come with the video break the sentence over cues, and it is said twice: the card holds the
    # whole sentence at the time pressed, not its first saying
    line, parts, key, _n = SPLIT[lang]
    times = [(1000 + 2000 * i, 2900 + 2000 * i) for i in range(4)]
    blocks = [(a, b, t) for (a, b), t in zip(times, parts)] + [(a + 60000, b + 60000, t) for (a, b), t in zip(times, parts)]
    read = cues.read(_captions(tmp_path, blocks), lang)
    assert swap.said_in(read, lang, line, 63000) == [5, 6] and swap.said_in(read, lang, line, 3000) == [1, 2]
    spec = {"word": key[0], "reading": "", "avoid": [], "line": line, "pressed": True, "known": True, "at": 63000,
            "cues": swap.said_in(read, lang, line, 63000)}
    got = pick.pick(read, cues.tokens(read, lang), lang, lambda k: False, mode="unknown", swap=spec)
    assert len(got["words"]) == 1, got
    word = got["words"][0]
    start = word["line_start"] * 1000 - 2000 * word["line_expansion"][0]
    assert start == 63000 and sum(word["line_expansion"]) == 1


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_captions_worded_otherwise_are_found_by_their_time_and_none_there_is_none(tmp_path, lang):
    # why: Anki Miner hears a machine-captioned video itself: its words differ from the transcript's the page showed
    line, parts, _key, _n = SPLIT[lang]
    heard = {"ja": ["すいません", "ペンお借りてもいいですか", "はい"], "zh": ["今天热", "我们先点一碗牛肉麵吧", "谢谢"]}[lang]
    read = cues.read(_captions(tmp_path, [(1000 + 3000 * i, 3900 + 3000 * i, t) for i, t in enumerate(heard)]), lang)
    assert swap.said_in(read, lang, line, 4000) == [1]
    assert swap.said_in(read, lang, line, 90000) == []


def test_one_fetch_serves_the_titles_own_job_and_the_press_beside_it(steps, fake_miner, ledger):      # noqa: F811
    # why: the press's job and the title's own (waiting beside it) are two jobs of one video: downloaded once, kept while
    # either needs it, gone with the last
    own = ledger.queue("ja", JOB["item_id"], "inbox", None)
    ledger.set_state(own, "waiting", reason=runner.NO_VIDEO)
    press = ledger.queue_swap("ja", JOB["item_id"], "借りる", "", 1.0)
    first, second = ledger.job_by_id(press), ledger.job_by_id(own)
    got = steps.download("ja", first, dict(WEB))
    ledger.set_state(press, "done")
    runner._drop_online(steps, first, ledger)
    assert os.path.isfile(got[0]) and steps.download("ja", second, dict(WEB)) == got
    assert fake_miner.commands().count("fetch") == 1
    ledger.set_state(own, "done")
    runner._drop_online(steps, second, ledger)
    assert not os.path.exists(online.place(press)) and not os.path.exists(got[0])


def test_a_video_is_never_kept_for_a_job_parked_until_the_next_start(steps, fake_miner, ledger):      # noqa: F811
    own = ledger.queue("ja", JOB["item_id"], "inbox", None)
    press = ledger.queue_swap("ja", JOB["item_id"], "借りる", "", 1.0)
    got = steps.download("ja", ledger.job_by_id(press), dict(WEB))
    runner._drop_online(steps, ledger.job_by_id(press), ledger, {own: None})
    assert not os.path.exists(got[0])


def test_a_second_word_pressed_on_the_title_keeps_its_video_for_its_turn(steps, fake_miner, ledger):      # noqa: F811
    press = ledger.queue_swap("ja", JOB["item_id"], "借りる", "", 1.0)
    job = ledger.job_by_id(press)
    got = steps.download("ja", job, dict(WEB))
    ledger.set_state(press, "done")
    asked = swap.make_card("ja", "食べる", line_id=f"{JOB['item_id']}:3000", by=swap.BY_ADD_NOW, ledger=ledger, wake=False,
                           state_of=lambda w, r: None, line="ご飯を食べる")
    runner._drop_online(steps, job, ledger)
    assert os.path.isfile(got[0])
    swap._set(ledger, asked["id"], state=swap.DROPPED)
    runner._drop_online(steps, job, ledger)
    assert not os.path.exists(got[0])
