# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's ▶ *Study this now* (UKAI-SCORE §8, CONTRACT.md v10 `POST /v1/study/<site>/<id>`): the journey's own page on
one title, as if it were first in NOW — the score's words (the same estimate), each with the line its card would be cut
from — and its 🃏 *Make its cards* (the journey door's `study/cards`).

On RP-2's real Japanese and Chinese libraries (test_stats' `run`: one full Generate each) through the real warm
arrivals worker (its `tray`), a real episode's lines from tests/Test Resources scored as a Netflix title outside the
library, the YouTube-named file in it. The browser is never opened (the opener is a list).

What a wrong answer would cost a learner: a page whose words aren't the score's (two answers for one video), a page
that writes his library, store or results/, a library video's page with no stone to press or no pre-studied dots, a
🃏 that places twice or that one Undo can't take back, a folder of pages that grows for ever."""
import base64
import gzip
import hashlib
import json
import os
import queue
import re
import types

import pytest

from app import door, library_store as ls
from app import path_utils
from app.arrivals_worker import study_facts, study_rows
from app.qt.strings import MOVE_WORDS as WORDS
from app.services import moves as M
from modules.ukai import score, stats, study
from modules.ukai.tests.test_score import Call, lines_of
from modules.ukai.tests.test_stats import YT, at, run, tray  # noqa: F401 (the shared fixtures)

NF_OUT = "90000001"                     # a Netflix title not in the library (scored from Ukai's lines)
WAIT = 300.0                            # a cold worker's first estimate on a slow shard


def _head(page):
    with open(page, encoding="utf-8") as f:
        text = f.read()
    head = json.loads(re.search(r'<script type="application/json" id="j-head">(.*?)</script>', text, re.S).group(1))
    words = []
    for blob in re.findall(r'<script type="application/gzip-base64" id="j-c\d+">(.*?)</script>', text, re.S):
        words += json.loads(gzip.decompress(base64.b64decode(blob)).decode("utf-8"))["w"]
    return head, words


def _files(root, skip):
    """{relative path: sha256} of every file under `root`, but those under `skip` (the scratch pages) and the
    process's own logs and locks."""
    out = {}
    for here, _dirs, names in os.walk(root):
        for name in names:
            path = os.path.join(here, name)
            rel = os.path.relpath(path, root).replace("\\", "/")
            if rel.startswith(skip) or name.endswith((".log", ".lock")):
                continue
            with open(path, "rb") as f:
                out[rel] = hashlib.sha256(f.read()).hexdigest()
    return out


def _estimate(client, path):
    got = queue.Queue()
    client.estimate(path, callback=got.put)
    return got.get(timeout=WAIT)


@pytest.fixture
def scored(run, at, tray):
    """The run's library open as the window holds it, the real worker, and one Netflix title outside the library
    scored from a real episode's lines (Test Resources) — its answer kept as the score's route keeps it."""
    numbers, client = tray
    held = at()
    scores = score.Scores()
    raw = {"schema": 1, "language": run.language, "title": "外の話" if run.language == "ja" else "外面的故事",
           "cues": lines_of(run.language)}
    answer = score.score(scores, held, "netflix", NF_OUT, score.body_of(raw, "netflix"), client, {}, wait=WAIT)
    assert answer.get("study") is True, answer
    opened = []
    table = study.routes(lambda: held, lambda: types.SimpleNamespace(client=client), scores, wait=WAIT,
                         opener=opened.append)
    post = next(fn for k, fn in table.items() if k.startswith("POST"))
    return types.SimpleNamespace(held=held, client=client, scores=scores, answer=answer, opened=opened, title=raw["title"],
                                 post=lambda site, video, body=None: post(Call((site, video), body or {"schema": 1})))


def test_a_title_outside_the_library_opens_the_journeys_page_on_the_scores_own_words(run, scored):
    """One press: one page, opened once, in `<local data>/ukai/study/` and nowhere else — its head one episode with
    the study scope (its kind, its title, `in_library` false, no item), its words exactly the estimate's (the same set
    and count as the score's `new_words` + the rest), each word's first line one of this title's lines. The library
    store, the token store, the plan and results/ are byte for byte as they were."""
    before = _files(run.root, "local/")
    got = scored.post("netflix", NF_OUT)
    assert got == {"opened": True}
    assert len(scored.opened) == 1
    page = scored.opened[0]
    assert os.path.dirname(page) == study.folder() and os.path.basename(page) == f"netflix-{NF_OUT}.html"
    assert _files(run.root, "local/") == before                         # nothing of his written
    assert os.listdir(study.folder()) == [os.path.basename(page)]       # the one page, no temp left
    head, words = _head(page)
    assert len(head["eps"]) == 1 and head["minor"] >= 4
    scope = head["scope"]
    assert scope["kind"] == "study" and scope["in_library"] is False and scope["item"] is None
    assert scope["site"] == "netflix" and scope["video"] == NF_OUT and scope["title"] == scored.title
    assert head["eps"][0][0] is None                                    # no item: no stone to press
    est = _estimate(scored.client, scored.scores.get((run.language, "netflix", NF_OUT))["path"])
    assert est["cached"]                                                # the score's answer: nothing counted again
    assert sorted(w[0] for w in words) == sorted(w for w, _r in est["words"])
    assert len(words) == scope["words"] == len(est["words"]) == scored.answer["new"]
    shown = scored.answer["new_words"]
    assert set(shown) <= {w[0] for w in words} and len(shown) + scored.answer["new_more"] == len(words)
    assert set(scope["times"]) == {f"{w}\t{r}" for w, r in est["words"]}   # each word's lines, timed
    assert sum(1 for t in scope["times"].values() if t) >= len(words) // 2


def test_a_library_video_is_its_own_episode_with_its_stone_and_its_pre_studied_mark(run, scored):
    """The YouTube-named file in the library: its own file, `in_library` true, and its episode the journey's own — the
    item's id (its stone presses), its pre-studied mark drawn (the lead's ruling) — never a second episode by name."""
    store = ls.open_store(run.language, run.data_dir, run.uf)
    try:
        store.set_prestudied([run.yt], True, "press")
    finally:
        store.close()
    try:
        got = scored.post("youtube", YT)
        if got != {"opened": True}:
            pytest.fail(f"the library video's page didn't open: {got}")
        head, words = _head(scored.opened[-1])
        assert head["scope"]["in_library"] is True and head["scope"]["item"] == run.yt
        store = ls.open_store(run.language, run.data_dir, run.uf)
        try:                                                            # (W9: the banner names where it is)
            assert head["scope"]["tier"] == store.item(run.yt)["tier"]
        finally:
            store.close()
        assert len(head["eps"]) == 1 and head["eps"][0][0] == run.yt
        assert head["eps"][0][11] is not None                           # the pre-studied mark: its date
        assert words and all(w[5] == 0 for w in words)                  # every word at its one episode
    finally:
        store = ls.open_store(run.language, run.data_dir, run.uf)
        try:
            store.set_prestudied([run.yt], False, "press")
        finally:
            store.close()


class _Client:
    """A worker that answers `study` with `answer` (the route's own rules, no count)."""

    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def study(self, path, title, scope, callback=None, facts=None):
        self.asked.append((path, scope, facts))
        callback(dict(self.answer, path=path))


def _route(client, scores, opened):
    held = types.SimpleNamespace(language="ja", opener=types.SimpleNamespace(data_dir="unused",
                                                                             handle=lambda: None, close=lambda: None))
    table = study.routes(lambda: held, lambda: types.SimpleNamespace(client=client), scores, wait=5,
                         opener=opened.append)
    return next(fn for k, fn in table.items() if k.startswith("POST"))


def _kept(scores, path):
    scores.put(("ja", "netflix", "1"), {"study": True}, path=path, title="テスト", body={})


def test_no_generate_yet_is_409_no_plan_and_no_page(tmp_path):
    scores, opened = score.Scores(), []
    _kept(scores, str(tmp_path / "netflix-1.srt"))
    post = _route(_Client({"reason": "no-plan"}), scores, opened)
    with pytest.raises(door.RouteError) as e:
        post(Call(("netflix", "1"), {"schema": 1}))
    assert (e.value.status, e.value.kind) == (409, "no-plan") and opened == []


def test_no_kept_score_or_one_with_no_new_word_is_409_none_and_the_worker_never_asked(tmp_path):
    scores, opened = score.Scores(), []
    client = _Client({"elements": ""})
    post = _route(client, scores, opened)
    with pytest.raises(door.RouteError) as e:
        post(Call(("netflix", "1"), {"schema": 1}))
    assert (e.value.status, e.value.kind) == (409, "none") and client.asked == [] and opened == []
    scores.put(("ja", "netflix", "1"), {"study": False}, path=str(tmp_path / "x.srt"), title="t", body={})
    with pytest.raises(door.RouteError):
        post(Call(("netflix", "1"), {"schema": 1}))
    assert client.asked == []
    _kept(scores, str(tmp_path / "netflix-1.srt"))
    post = _route(_Client({"reason": "none"}), scores, opened)
    with pytest.raises(door.RouteError) as e:
        post(Call(("netflix", "1"), {"schema": 1}))
    assert (e.value.status, e.value.kind) == (409, "none") and opened == []


def test_a_body_that_isnt_schema_1_is_400(tmp_path):
    post = _route(_Client({"elements": ""}), score.Scores(), [])
    for body in (None, [], {"schema": 2}):
        with pytest.raises(door.RouteError) as e:
            post(Call(("netflix", "1"), body))
        assert e.value.status == 400


def test_a_title_outside_the_library_sends_no_facts_and_no_library_open_is_busy(tmp_path, monkeypatch):
    monkeypatch.setattr(path_utils, "get_local_data_path", lambda: str(tmp_path))
    scores, opened = score.Scores(), []
    _kept(scores, str(tmp_path / "netflix-1.srt"))
    client = _Client({"elements": "<x>"})
    post = _route(client, scores, opened)
    assert post(Call(("netflix", "1"), {"schema": 1})) == {"opened": True}
    assert client.asked[0][2] is None and client.asked[0][1]["in_library"] is False
    assert client.asked[0][1]["item"] is None and len(opened) == 1
    table = study.routes(lambda: None, None, scores)
    with pytest.raises(door.RouteError) as e:                           # no library open: busy, never a page
        next(iter(table.values()))(Call(("netflix", "1"), {"schema": 1}))
    assert e.value.status == 503 and len(opened) == 1


def test_the_sixth_page_removes_the_oldest_and_none_is_left_half_written(tmp_path, monkeypatch):
    monkeypatch.setattr(path_utils, "get_local_data_path", lambda: str(tmp_path))
    from app import journey_render
    template = "<html>" + journey_render.MARKER + "</html>"
    import time
    now = time.time()
    for n in range(6):
        study.write(f"<p>{n}</p>", f"youtube-v{n}.html", template=template)
        os.utime(os.path.join(study.folder(), f"youtube-v{n}.html"), (now - 60 + n, now - 60 + n))
    names = sorted(os.listdir(study.folder()))
    assert len(names) == study.KEEP and "youtube-v0.html" not in names and "youtube-v5.html" in names
    assert not [n for n in names if n.endswith(".tmp")]
    with open(os.path.join(study.folder(), "youtube-v5.html"), encoding="utf-8") as f:
        assert f.read() == "<html><p>5</p></html>"
    for n in (3, 4, 5):
        os.remove(os.path.join(study.folder(), f"youtube-v{n}.html"))
    old = os.path.join(study.folder(), "youtube-v1.html")
    os.utime(old, (now - 8 * 86400, now - 8 * 86400))                   # a week and a day: it goes at the next write
    study.write("<p>6</p>", "youtube-v6.html", template=template)       # (three pages: under the count)
    assert sorted(os.listdir(study.folder())) == ["youtube-v2.html", "youtube-v6.html"]
    with pytest.raises(ValueError):                                     # a template without its marker: no page
        study.write("<p>x</p>", "youtube-bad.html", template="<html></html>")
    assert "youtube-bad.html" not in os.listdir(study.folder())


def test_each_word_s_first_line_is_the_picks_then_its_next_lines_here():
    """`study_rows`: the pick's line first (the line its card would be cut from), then this title's next lines with
    the word, never the same line twice, at most three — and a word the pick didn't offer starts at its first line met.
    Real ja lines (Test Resources)."""
    from app import cues as cue_reader
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(
        __file__))))), "tests", "Test Resources", "ja", "placed_episode.srt")
    lines = cue_reader.read(path, "ja")
    with_word = [c for c in lines if "文化祭" in c.text]
    assert len(with_word) == 3, "the episode says 文化祭 three times"
    picked_line = with_word[1]                                          # the pick's: not the first met
    est = {"words": [["文化祭", "ブンカサイ"], ["無関係", "ムカンケイ"]], "uses": [len(with_word), 0]}
    picked = {"words": [{"word": "文化祭", "reading": "ブンカサイ", "line_text": picked_line.text,
                         "line_start": picked_line.start / 1000, "orth": "文化祭"}]}
    rows = study_rows(est, {}, types.SimpleNamespace(index={}), picked, lines, "テスト", "Videos/a.srt")
    first = rows[0]
    assert first["Context 1"] == picked_line.text and first["Source Path"] == "Videos/a.srt"
    shown = [first.get(f"Context {n}") for n in (1, 2, 3) if first.get(f"Context {n}")]
    assert len(shown) == len(set(shown)) <= 3 and shown[1:] == [c.text for c in with_word if c.text != picked_line.text][:2]
    assert first["_times"][0] == round(picked_line.start / 1000, 1)
    assert rows[1].get("Context 1") is None and rows[1]["Occurrences"] == 0      # no line has it: no line shown
    assert rows[1]["Source File"] == "テスト"


def test_the_items_facts_become_one_episode_s_facts_and_bad_ones_none():
    facts = study_facts({"item": {"id": 7, "rel_path": "Videos/a [x].txt", "tier": "Current", "work_id": 3},
                         "work": {"id": 3, "media_type": "youtube", "title": "a", "youtube_channel": None},
                         "cards": 2, "pre": ["2026-12-17", "press"], "seen": [[["怪我", "ケガ"]], []]})
    assert facts.order == [7] and facts.cards == {7: 2} and facts.pre == {7: ("2026-12-17", "press")}
    assert facts.seen == {7: (frozenset({("怪我", "ケガ")}), frozenset())} and facts.counted is None
    assert study_facts({"item": {"id": 7, "rel_path": "a"}, "pre": ["d", "end"], "seen": None}).seen is None
    assert study_facts({"item": {"id": 7, "rel_path": "a"}, "pre": ["d", "end"], "seen": []}).seen == {}
    for bad in (None, {}, {"item": None}, {"item": {"id": None, "rel_path": "a"}}, {"item": {"id": 1}}):
        assert study_facts(bad) is None


def test_make_its_cards_places_it_first_once_and_one_undo_takes_it_back(run, at, monkeypatch):
    """🃏 on the library's Netflix-paired episode: one `place top` command (it is first in the order after), and one
    Undo puts the order back as it was — nothing else of his changed."""
    writer = M.Writer(ls.StoreOpener(run.language, run.data_dir, run.uf, role="window"), run.language, words=WORDS,
                      retry=0.05, journal_file=M.journal_path(run.language))
    writer.start()
    try:
        store = ls.open_store(run.language, run.data_dir, run.uf)
        try:
            before = [i for i, _t in store.scheduled_ids()]
        finally:
            store.close()
        assert before[0] != run.nf, "the paired episode isn't first already"
        placed = []
        real = writer.place
        monkeypatch.setattr(writer, "place", lambda *a, **k: placed.append(a) or real(*a, **k))
        app = types.SimpleNamespace(services=types.SimpleNamespace(writer=writer, settings=types.SimpleNamespace(
            get=lambda: {})))
        got = study.door_route({"site": "netflix", "video": "81947281"}, app)
        assert got["item"] == run.nf and got["placed"] is True and len(placed) == 1
        assert placed[0][:2] == ([run.nf], "top")
        assert writer.idle(60)
        store = ls.open_store(run.language, run.data_dir, run.uf)
        try:
            assert [i for i, _t in store.scheduled_ids()][0] == run.nf
        finally:
            store.close()
        writer.undo()
        assert writer.idle(60)
        store = ls.open_store(run.language, run.data_dir, run.uf)
        try:
            assert [i for i, _t in store.scheduled_ids()] == before
        finally:
            store.close()
    finally:
        import time
        writer.finish(time.monotonic() + 5)


def test_make_its_cards_with_no_library_or_a_bad_body_says_so():
    app = types.SimpleNamespace(services=types.SimpleNamespace(writer=None))
    with pytest.raises(door.RouteError):
        study.door_route({"site": "netflix", "video": "1"}, app)
    held = types.SimpleNamespace(opener=types.SimpleNamespace(data_dir="x"))
    app = types.SimpleNamespace(services=types.SimpleNamespace(writer=held))
    for body in ({"site": "vimeo", "video": "1"}, {"site": "netflix", "video": ""}, {"site": "netflix"}):
        with pytest.raises(door.RouteError):
            study.door_route(body, app)


def test_make_its_cards_never_places_a_removed_video_and_a_youtube_video_lands_as_send_lands_it(monkeypatch):
    """🃏 on a video in Removed: refused in words (its trash row is no item to place); on a YouTube video not in, it
    lands as Ukai's Send does (spec §8.4): the Send's own run of its link (today's fetch landed by it, under the
    learner's `youtube_hear_auto` rule), refused as the Send is without the risk tick — then first in NOW."""
    held = types.SimpleNamespace(language="ja", opener=types.SimpleNamespace(data_dir="x"), place=lambda *a, **k: 1)
    values = {"youtube_hear_auto": True, "placing_rules": {}}
    app = types.SimpleNamespace(services=types.SimpleNamespace(writer=held, settings=types.SimpleNamespace(
        get=lambda: values)))
    monkeypatch.setattr(study, "_library_file", lambda _h, _s, _v: (9, "x/a.txt", "a", None, None))
    with pytest.raises(door.RouteError) as e:
        study.door_route({"site": "youtube", "video": YT}, app)
    assert e.value.kind == "removed"
    monkeypatch.setattr(study, "_library_file", lambda _h, _s, _v: (9, "x/a.txt", "a", {}, "graduated"))
    with pytest.raises(door.RouteError) as e:                           # W9: Finished is never taken back to NOW
        study.door_route({"site": "youtube", "video": YT}, app)
    assert e.value.kind == "finished"
    started, placed = [], []
    monkeypatch.setattr(study, "_library_file", lambda _h, _s, _v: None)
    monkeypatch.setattr(study, "SEND", {})
    with pytest.raises(door.RouteError) as e:                           # no Send here (no window): said, no add
        study.door_route({"site": "youtube", "video": YT}, app)
    assert e.value.kind == "refused"
    # The Send's own run of its link (it lands today's fetched transcript itself, `qt_youtube._landed_kept`)
    from modules.ukai import youtube as links
    runs = links.LinkRuns()
    monkeypatch.setattr(study, "SEND", {"start": lambda urls, release: (started.append(urls), release()),
                                        "runs": runs})
    monkeypatch.setattr(links, "refused", lambda v, hold=True: None)
    monkeypatch.setattr(links, "hold_mark", lambda: None)
    monkeypatch.setattr(stats, "item_of", lambda _s, site, video: 12 if (site, video) == ("youtube", YT) else None)
    held.opener.handle, held.opener.close = (lambda: object()), (lambda: None)
    held.place = lambda ids, where, label=None: placed.append((ids, where)) or 1
    got = study.door_route({"site": "youtube", "video": YT}, app)
    assert started == [[f"https://www.youtube.com/watch?v={YT}"]] and got["item"] == 12 and got["placed"]
    assert placed == [([12], "top")]
    monkeypatch.setattr(links, "refused", lambda v, hold=True: links.TICK)   # no risk tick: refused as the Send is
    with pytest.raises(door.RouteError) as e:
        study.door_route({"site": "youtube", "video": YT}, app)
    assert e.value.kind == "risk" and len(started) == 1
    monkeypatch.setattr(links, "refused", lambda v, hold=True: None)
    monkeypatch.setattr(links, "hold_mark", lambda: {"until": 1.0, "tip": "YouTube says wait: in by itself after 19:32"})
    with pytest.raises(door.RouteError) as e:                           # the hold: its few words (FRICTION-UKAI)
        study.door_route({"site": "youtube", "video": YT}, app)
    assert (e.value.kind, e.value.message) == ("held", "YouTube says wait: in by itself after 19:32")
    assert len(started) == 1


def test_the_score_is_the_arrivals_estimate_and_after_send_the_arrivals_line_shows_the_same(run, at, tray, scored):
    """One source (spec §6's first bullet): the score's `new` and `pct` are the real worker's `n_new_top` and
    `known_pct` for the same file (its cached answer: never counted twice) — and once the same lines are sent (Ukai's
    Send: `subtitles.take_in`, into New arrivals), the arrival's own stats line shows the very same figures. (Last in
    the module: it adds an arrival to the shared library.)"""
    import time
    from modules.ukai import subtitles
    numbers, client = tray
    kept = scored.scores.get((run.language, "netflix", NF_OUT))
    own = _estimate(client, kept["path"])
    assert own["cached"] and own["n_new_top"] and own["n_new_top"] > 0
    assert scored.answer["new"] == own["n_new_top"]
    assert scored.answer["pct"] == round(own["known_pct"])
    writer = M.Writer(ls.StoreOpener(run.language, run.data_dir, run.uf, role="window"), run.language, words=WORDS,
                      retry=0.05, journal_file=M.journal_path(run.language))
    writer.start()
    try:
        sub = subtitles.subtitle({"schema": 1, "site": "netflix", "video_id": NF_OUT, "language": run.language,
                                  "url": f"https://www.netflix.com/watch/{NF_OUT}", "title": scored.title,
                                  "cues": lines_of(run.language)})
        added, item = subtitles.take_in(writer, sub, {})
        assert added and item is not None
    finally:
        writer.finish(time.monotonic() + 5)
    store = ls.open_store(run.language, run.data_dir, run.uf)
    try:
        row = store.item(item)
    finally:
        store.close()
    assert row["tier"] == stats.ARRIVALS
    w = scored.held
    w.numbers.resync()
    assert w.numbers.idle(60)
    numbers.want([types.SimpleNamespace(key="i1", item_ids=(item,), rel_paths=(row["rel_path"],))])
    deadline = time.monotonic() + WAIT
    while numbers.figures(item) is None and time.monotonic() < deadline:
        time.sleep(0.05)
    line = stats.stats(w, "netflix", NF_OUT, arrivals=numbers.figures)
    assert line["arrival"] is True and line["new"] == scored.answer["new"] and line["pct"] == scored.answer["pct"]


def test_study_rows_add_the_last_generates_sentences_after_the_videos_own_line():
    """FRICTION-UKAI (Sonic 12-19: "the other sentences that we've already gotton from the generate … extremely
    fast"): each word's line from this video comes first (its card's), then the last Generate's sentences of that word
    (`_Listed.said`, read with the list: one dict look a word), each with its own source and no time here, then the
    video's next lines. A sentence already shown from the video is never shown twice; a word the list never kept
    shows the video's lines alone. Real lines (tests/Test Resources/ja/context_test.txt)."""
    from types import SimpleNamespace as NS
    from app import arrivals_worker as aw
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))),
                        "tests", "Test Resources", "ja", "context_test.txt")
    with open(path, encoding="utf-8") as f:
        lines = [ln.strip() for ln in f if ln.strip()]
    video = [NS(text=t, start=i * 2000) for i, t in enumerate(lines[:4])]
    est = {"words": [("冒険", "ボウケン"), ("今夜", "コンヤ")], "uses": [4, 1]}
    picked = {"words": [{"word": "冒険", "reading": "ボウケン", "line_text": lines[2], "line_start": 4.0}]}
    said = {("冒険", "ボウケン"): ((lines[5], "Books/冒険の本.epub"), (lines[2], "YouTube/a [abcdefghijk].txt"),
                                  (lines[7], "Books/冒険の本.epub"))}
    rows = aw.study_rows(est, {"spc": {}}, NS(index={}), picked, video, "冒険の動画", "YouTube/x [Qm7xT2bLp9C].txt",
                         said=said)
    one, two = rows
    assert [one[f"Context {n}"] for n in range(1, 6)] == [lines[2], lines[5], lines[7], lines[0], lines[1]]
    assert [one[f"Src {n}"] for n in range(1, 6)] == ["冒険の動画", "Books/冒険の本.epub", "Books/冒険の本.epub",
                                                     "冒険の動画", "冒険の動画"]
    assert one["_times"] == [4.0, None, None, 0.0, 2.0]          # (no time for a line that isn't this video's)
    assert "Context 6" not in one
    assert [two[f"Context {n}"] for n in (1,) if f"Context {n}" in two] == [lines[2]]
    assert two["_times"] == [4.0] and "Context 2" not in two     # (the list kept none: the video's own alone)
    assert aw.study_rows(est, {"spc": {}}, NS(index={}), picked, video, "冒険の動画")[0]["Context 2"] == lines[0]


def test_the_lists_one_read_keeps_each_words_sentences(tmp_path, monkeypatch):
    """`_listed` reads the list once (its place for the pick) and keeps each word's sentences beside it, its sources'
    names shared; an unreadable list keeps none (the page shows the video's lines alone)."""
    import csv
    from app import analyzer, arrivals_worker as aw
    monkeypatch.setattr(analyzer, "RESULTS_DIR", str(tmp_path))
    with open(tmp_path / "priority_learning_list.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Word", "Reading", "Context 1", "Src 1", "Context 2", "Src 2"])
        w.writerow(["冒険", "ボウケン", "冒険だ。", "a.srt", "冒険する？", "a.srt"])
        w.writerow(["今夜", "コンヤ", "今夜は冒険。", "b.srt", "", ""])
        w.writerow(["冒険", "ボウケン", "冒険！", "c.srt", "", ""])         # (a second row: its first place kept)
    got = aw.Worker.__new__(aw.Worker)._listed()
    assert dict(got) == {("冒険", "ボウケン"): 0, ("今夜", "コンヤ"): 1}
    assert got.said == {("冒険", "ボウケン"): (("冒険だ。", "a.srt"), ("冒険する？", "a.srt")),
                        ("今夜", "コンヤ"): (("今夜は冒険。", "b.srt"),)}
    s = got.said[("冒険", "ボウケン")]
    assert s[0][1] is s[1][1]                                     # (one string for one source)
    os.remove(tmp_path / "priority_learning_list.csv")           # (none to read: no place, no sentence)
    got = aw.Worker.__new__(aw.Worker)._listed()
    assert dict(got) == {} and got.said == {}
