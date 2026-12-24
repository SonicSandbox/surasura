# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's episode line (UKAI-STATS; its CONTRACT.md v4, `GET /v1/stats/<site>/<id>`): the figures Surasura's rows
show for the video the browser's tab is on, read from the window's own numbers — never counted again.

On RP-2's real Japanese and Chinese libraries (tests/plan_file_cases.py), each through one full Generate: one file
named as the YouTube downloader names a transcript (`… [<id>].txt`), one episode carrying Ukai's Netflix pairing record.
The window's real numbers provider (`moves.Numbers`) over the real library store answers; the route is asked through
the real door's Ukai class.

What a wrong answer would cost a learner: a % or a *N new* in the popup that isn't the one Surasura's row shows (two
numbers for one episode, and the badge on every tab lying); a stale count shown as if current; another episode's
figures (a YouTube id that differs only in case); young words that aren't in the episode; any page or extension but
the paired one reading the library.
"""
import gzip
import http.client
import json
import os
import shutil
import socket
import types
from types import SimpleNamespace

import pytest

from app import anki_sync, door, library_store as ls
from app.services import moves as M, view_rows
from modules import ukai
from modules.ukai import stats, subtitles
from tests import plan_file_cases as cases

ORIGIN = "chrome-extension://kbmfpngjjgdllneeigpgjifpgocmfgmb"
TOKEN = "U" * 32
YT = "k3GuCkTa3V4"                      # a YouTube id as the downloader's file names carry it (mixed case, 11)
NF = "81947281"
# (the file renamed to a YouTube transcript's name, its new name; the episode Ukai sent from Netflix)
FILES = {"ja": ("novel_school_part1.txt", f"蜘蛛の糸 第1部 [{YT}].txt", "gotoubun_ep02.srt"),
         "zh": ("zh_high_2.txt", f"从百草园到三味书屋 [{YT}].txt", "news_part1.txt")}


def _env(root):
    return {"SURASURA_TEST_ROOT": root, "APPDATA": os.path.join(root, "appdata"),
            "LOCALAPPDATA": os.path.join(root, "localappdata")}


@pytest.fixture(scope="module", params=["ja", "zh"])
def run(request, tmp_path_factory):
    """One RP-2 library: its YouTube-named file, its Generate (a child process, as the dashboard runs it), then Ukai's
    Netflix record on an episode — `register`'s pairing of a file already in (never a second item)."""
    language = request.param
    old, new, netflix = FILES[language]
    root = str(tmp_path_factory.mktemp(f"stats-{language}"))
    cases.build(root, f"rp2-{language}")
    data_dir, uf = os.path.join(root, "data", language), os.path.join(root, "User Files", language)
    manifest = os.path.join(uf, "master_manifest.json")
    with open(manifest, encoding="utf-8") as f:
        doc = json.load(f)
    for phase in doc["schedule"].values():
        for e in phase:
            if e["physical_path"].endswith("/" + old):
                folder = e["physical_path"].rsplit("/", 1)[0]
                os.replace(os.path.join(data_dir, folder, old), os.path.join(data_dir, folder, new))
                os.utime(os.path.join(data_dir, folder, new), (cases.MTIME, cases.MTIME))
                e["physical_path"], e["title"] = f"{folder}/{new}", new
            elif e["physical_path"].endswith("/" + netflix):
                netflix_rel = e["physical_path"]
    with open(manifest, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=2)
    os.utime(manifest, (cases.MTIME, cases.MTIME))
    cases.generate(root, f"rp2-{language}")
    with pytest.MonkeyPatch.context() as mp:
        for k, v in _env(root).items():
            mp.setenv(k, v)
        assert ls.maintain(language, data_dir, uf) in (ls.EXIT_DONE, ls.EXIT_NOTHING)
        store = ls.open_store(language, data_dir, uf)
        try:
            sub = {"site": "netflix", "video_id": NF, "url": f"https://www.netflix.com/watch/{NF}",
                   "title": netflix.rsplit(".", 1)[0], "show": {"title": netflix.rsplit("_", 1)[0], "season": 1,
                                                                      "episode": 2}}
            store.register(os.path.join(data_dir, *netflix_rel.split("/")), subtitles.record(sub, language))
            nf_item = store.paired_item(f"netflix:{NF}")
            yt_item = store.item_id(next(e["physical_path"] for p in doc["schedule"].values() for e in p
                                         if e["physical_path"].endswith(new)))
        finally:
            store.close()
    assert nf_item is not None and yt_item is not None
    return types.SimpleNamespace(language=language, root=root, data_dir=data_dir, uf=uf, nf=nf_item, yt=yt_item,
                                 plan=os.path.join(root, "results", "plan.json.gz"))


class _Writer:
    """The window's writer as the route reads it: its `opener` (a handle a thread), `language`, `numbers`."""

    def __init__(self, run, plan=None):
        self.language = run.language
        self.opener = ls.StoreOpener(run.language, run.data_dir, run.uf, role="window")
        assert self.opener.check() == "store"          # (the window's open: its mode settled before any route)
        self.numbers = M.Numbers(self.opener, run.language, plan_file=plan or _plan(run))
        self.numbers.load()
        assert self.numbers.idle(60)

    def close(self):
        self.numbers.close()


def _plan(run):
    from app import analyzer
    return os.path.join(run.root, "results", analyzer.PLAN_FILE)


@pytest.fixture
def at(run, monkeypatch):
    """The run's library as this test's data roots (the store, the token store, User Files)."""
    for k, v in _env(run.root).items():
        monkeypatch.setenv(k, v)
    young = os.path.join(run.uf, anki_sync.YOUNG_FILE)
    if os.path.exists(young):
        os.remove(young)                    # (a test that wrote one: never the next one's)
    made = []

    def writer(plan=None):
        w = _Writer(run, plan)
        made.append(w)
        return w
    yield writer
    for w in made:
        w.close()


def test_an_episode_answers_the_figures_its_row_shows(run, at):
    """The % and its band, *N new* and the new words are the window's own: the numbers' table (what `view_rows`
    paints), `Numbers.words` (Hover-W: `len(new)` is the row's figure). The words the episode uses most come first,
    ten shown and the rest a count."""
    w = at()
    _v, table = w.numbers()
    assert w.numbers.why() is None, w.numbers.why()
    for site, video, item in (("youtube", YT, run.yt), ("netflix", NF, run.nf)):
        got = stats.stats(w, site, video)
        known, counted, n_new = table[item][:3]
        assert got["in_library"] and got["fresh"] and got["why"] is None
        assert got["pct"] == round(view_rows.pct_of(known, counted))
        assert got["band"] == view_rows.pct_tone(view_rows.pct_of(known, counted)) and got["score"] == "words"
        answer = w.numbers.words([item])
        assert got["new"] == n_new == len(answer.new) > 0, site
        assert len(got["new_words"]) == min(stats.SHOWN, n_new) and got["new_more"] == n_new - len(got["new_words"])
        labels = [x.label for x in answer.new]
        assert set(got["new_words"]) <= set(labels)
        counts = stats._counts(run.language, _path(run, item))
        assert counts, "the token store holds the episode's counts after its Generate"
        by_label = {x.label: counts.get(x.word, 0) for x in answer.new}
        uses = [by_label[label] for label in got["new_words"]]
        assert uses == sorted(uses, reverse=True) and any(uses), (site, got["new_words"], uses)
        assert got["cards"] == _cards(run, item) and got["young_words"] == [] and got["young_more"] == 0


def test_the_popups_list_is_every_new_word_with_its_reading_in_the_lines_order(run, at):
    """UKAI-POPUP: the popup's *N new ›* lists every new word (up to LISTED), each with the reading the plan keys it
    by — the same words in the same order as `new_words` (the ten the ? showed), from the same read: never a second
    source. Japanese words carry a reading; Chinese ones carry the plan's own, empty (no pinyin is made up here)."""
    w = at()
    for site, video, item in (("youtube", YT, run.yt), ("netflix", NF, run.nf)):
        got = stats.stats(w, site, video)
        answer = w.numbers.words([item])
        listed = got["new_list"]
        assert len(listed) == min(stats.LISTED, got["new"]) and got["new_list_more"] == got["new"] - len(listed)
        assert [pair[0] for pair in listed[:len(got["new_words"])]] == got["new_words"], "the ten the ? showed lead it"
        assert len({pair[0] for pair in listed}) == len(listed)
        readings = {x.label: x.reading or "" for x in answer.new}
        assert all(pair[1] == readings[pair[0]] for pair in listed), "each word's own reading, as the plan keys it"
        if run.language == "ja":
            assert any(pair[1] for pair in listed), listed[:5]
        else:
            assert all(pair[1] == "" for pair in listed), listed[:5]


def test_a_list_past_listed_is_cut_with_its_rest_counted(monkeypatch):
    """A 200-new episode lists LISTED words and counts the rest (`new_list` + `new_list_more` == `new`)."""
    many = [(f"語{n}", f"ゴ{n}") for n in range(stats.LISTED + 37)]
    listed, more = stats._listed(many)
    assert len(listed) == stats.LISTED and more == 37 and listed[0] == ["語0", "ゴ0"]
    assert stats._listed([]) == ([], 0)


def _cards(run, item):
    store = ls.open_store(run.language, run.data_dir, run.uf)
    try:
        return len(store.cards_of([item])[item])
    finally:
        store.close()


def _path(run, item):
    store = ls.open_store(run.language, run.data_dir, run.uf)
    try:
        return os.path.join(run.data_dir, *store.item(item)["rel_path"].split("/"))
    finally:
        store.close()


def test_a_video_not_in_the_library_says_so_and_nothing_else(run, at):
    """Another id, the same id on another site, a YouTube id differing only in case (another video), or one that
    isn't eleven characters: not in the library — never another episode's figures."""
    w = at()
    for site, video in (("netflix", "80000001"), ("disneyplus", NF), ("youtube", YT.lower()), ("youtube", YT[:10]),
                        ("youtube", "dQw4w9WgXcQ")):
        assert stats.stats(w, site, video) == {"in_library": False, "language": run.language}, (site, video)


def test_cards_made_are_the_count_its_row_shows(run, at):
    """🃏 N cards: `Store.cards_of`, the count behind the row's ✓ *N cards in Anki* — Connect's made words."""
    w = at()
    store = ls.open_store(run.language, run.data_dir, run.uf)
    try:
        before = len(store.cards_of([run.nf])[run.nf])
        assert stats.stats(w, "netflix", NF)["cards"] == before
        n = 1700000000100 + before          # (new notes each time: the module's library is shared)
        store.record_made(run.nf, [(f"語{n}", [n + 1]), (f"句{n}", [n + 2, n + 3])])
        assert stats.stats(w, "netflix", NF)["cards"] == before + 3
    finally:
        store.close()


def test_the_young_words_are_the_episodes_own_most_used_first(run, at):
    """The saved young cards' record (the known-words sync's), matched to the episode's words by the word card's rule:
    a young word the episode never uses isn't shown; the episode's most used first; ten, then a count."""
    w = at()
    counts = stats._counts(run.language, _path(run, run.yt))
    assert counts, "the token store holds the episode's counts after its Generate"
    mine = sorted(counts, key=lambda k: (-counts[k], k))[:13]
    elsewhere = "鵜飼" if run.language == "ja" else "鸬鹚"
    assert elsewhere not in counts
    notes = {str(1700000000000 + i): {"word": word, "interval": i % 5} for i, word in enumerate(mine + [elsewhere])}
    with open(os.path.join(run.uf, anki_sync.YOUNG_FILE), "w", encoding="utf-8") as f:
        json.dump({"notes": notes}, f, ensure_ascii=False)
    got = stats.stats(w, "youtube", YT)
    shown = got["young_words"]
    assert elsewhere not in shown and len(shown) == stats.SHOWN and got["young_more"] == len(mine) - stats.SHOWN
    assert [counts[x] for x in shown] == sorted((counts[x] for x in shown), reverse=True)
    assert set(shown) <= set(mine)


def test_a_young_card_written_as_the_lists_spelling_is_the_episodes_word_too(run, at):
    """The word card's second match: a card whose word is the list's spelling of an episode's word (とうとう for the
    lemma 到頭), not the token's lemma, is shown as the window's card shows it. (Chinese words are their own lemma.)"""
    w = at()
    for site, video, item in (("youtube", YT, run.yt), ("netflix", NF, run.nf)):
        counts = stats._counts(run.language, _path(run, item))
        spelled = [x for x in w.numbers.words([item]).new if x.label != x.word and x.label not in counts
                   and x.word in counts]
        if spelled:
            break
    else:
        assert run.language == "zh", "RP-2's Japanese YouTube episode holds とうとう (到頭)"
        pytest.skip("Chinese: every word is spelled as its lemma")
    with open(os.path.join(run.uf, anki_sync.YOUNG_FILE), "w", encoding="utf-8") as f:
        json.dump({"notes": {"1700000000500": {"word": spelled[0].label, "interval": 2}}}, f, ensure_ascii=False)
    assert stats.stats(w, site, video)["young_words"] == [spelled[0].label]


def test_no_young_record_shows_no_young_words(run, at):
    """Never synced (no record), or an unreadable one: none, and the rest answers as ever."""
    w = at()
    assert stats.stats(w, "youtube", YT)["young_words"] == []
    with open(os.path.join(run.uf, anki_sync.YOUNG_FILE), "w", encoding="utf-8") as f:
        f.write("{not json")
    got = stats.stats(w, "youtube", YT)
    assert got["young_words"] == [] and got["fresh"]


def test_with_no_plan_the_line_has_no_figure_and_says_why(run, at, tmp_path):
    """No Generate yet: no %, no *N new*, no new words — a dash in Ukai, never 0 %; still in the library."""
    w = at(plan=str(tmp_path / "none.json.gz"))
    got = stats.stats(w, "netflix", NF)
    assert got["in_library"] and not got["fresh"] and got["why"] == "no plan: Generate first"
    assert got["pct"] is None and got["band"] == "plain" and got["new"] is None and got["new_words"] == []


def test_a_stale_plan_keeps_the_rows_percent_but_never_a_new_count(run, at, tmp_path):
    """A plan the numbers can't follow (here: another engine's, as after an update) — the window keeps the % and
    fades the last *N new*; the line shows the % and a dash, never the faded count as current."""
    plan = str(tmp_path / "plan.json.gz")
    with gzip.open(_plan(run), "rb") as f:
        lines = f.read().decode("utf-8").split("\n")
    head = json.loads(lines[0])
    head["store"] = {"epoch": "another library"}               # (the library rebuilt since: `_stale`'s epoch rule)
    lines[0] = json.dumps(head, ensure_ascii=False)
    with gzip.open(plan, "wb") as f:
        f.write("\n".join(lines).encode("utf-8"))
    w = at(plan=plan)
    assert w.numbers.why() and w.numbers.why().startswith("stale")
    _v, table = w.numbers()
    known, counted = table[run.nf][:2]
    got = stats.stats(w, "netflix", NF)
    assert not got["fresh"] and got["why"].startswith("stale")
    assert got["pct"] == round(view_rows.pct_of(known, counted)) and got["new"] is None and got["new_words"] == []


def test_an_episode_out_of_the_order_keeps_its_percent_but_has_no_new_count(run, at):
    """An episode moved out of the order a Generate counts (here into New arrivals): its row's % stays the plan's
    (the numbers' table keeps it, as the window), its *N new* isn't counted (no Generate would) — a dash, and why;
    its cards as its row: none shown there."""
    w = at()
    store = ls.open_store(run.language, run.data_dir, run.uf)
    try:
        tier = store.item(run.yt)["tier"]
        store.move([run.yt], "arrivals")
    finally:
        store.close()
    try:
        w.numbers.resync()
        assert w.numbers.idle(60)
        _v, table = w.numbers()
        assert table[run.yt][2] is None                     # (the numbers' own: no place in the order, no *N new*)
        got = stats.stats(w, "youtube", YT)
        assert got["in_library"] and got["pct"] == round(view_rows.pct_of(*table[run.yt][:2]))
        assert got["new"] is None and got["new_words"] == [] and got["fresh"] and got["why"] == stats.OUT_OF_ORDER
        assert got["cards"] == 0                            # (New arrivals' rows show no cards: none said here)
    finally:
        store = ls.open_store(run.language, run.data_dir, run.uf)
        try:
            store.move([run.yt], tier)
        finally:
            store.close()


def test_known_sentences_as_the_score_shown_takes_its_own_bands(run, at):
    """The learner's `known_score` on *Known sentences* (COMPREHENSION-1): that % and its 80 / 60 bands, as the rows."""
    w = at()
    _v, table = w.numbers()
    got = stats.stats(w, "netflix", NF, {"known_score": "sentences"})
    want, band = view_rows.shown(types.SimpleNamespace(pct=view_rows.pct_of(*table[run.nf][:2]), ks=table[run.nf][3]),
                                 "sentences")
    assert got["score"] == "sentences" and got["band"] == band
    assert got["pct"] == (None if want is None else round(want))


# --- through the door --------------------------------------------------------------------------------------------- #

def _free_port():
    with socket.socket() as s:
        s.bind((door.HOST, 0))
        return s.getsockname()[1]


@pytest.fixture
def opened(run, at, tmp_path, monkeypatch):
    """The real door with Ukai's class (its pairing a stand-in) and the module's routes on the run's library."""
    held = {"writer": at(), "settings": {}}
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    ext = door.Extension(ukai.routes(writer=lambda: held["writer"], settings=lambda: held["settings"]),
                         lambda: (ORIGIN, TOKEN))
    d = door.Door({}, str(tmp_path / "results"), listen=True, extension=ext).start()
    yield d, held
    d.stop()


def _get(d, path, token=TOKEN, origin=None):
    conn = http.client.HTTPConnection(door.HOST, d.ext_port, timeout=30)
    headers = {"Host": f"{door.HOST}:{d.ext_port}"}
    if origin:
        headers["Origin"] = origin
    if token is not None:
        headers[door.EXT_TOKEN_HEADER] = token
    conn.request("GET", path, headers=headers)
    r = conn.getresponse()
    got = json.loads(r.read().decode("utf-8"))
    conn.close()
    return r.status, got


class _WarmClient:
    """New arrivals' worker client as the route sees it (`numbers.client`): its `keep_warm` counted, or broken."""

    def __init__(self, broken=False):
        self.warmed, self.broken = 0, broken

    def keep_warm(self):
        self.warmed += 1
        if self.broken:
            raise RuntimeError("the worker's client closed")

    def estimate(self, path, placed=(), callback=None, pressed=False):  # (a Finished item's own %: never answered)
        return 1


def test_each_figures_poll_keeps_new_arrivals_worker_warm_and_a_broken_client_never_fails_it(run, at, tmp_path,
                                                                                             monkeypatch):
    """HIER-P1: Ukai asking its figures (the popup's poll, the badge's alarm) is Ukai in use — New arrivals' worker
    is kept warm for its next add (`keep_warm`, once per poll); a client without it, or one that fails, still answers
    the line."""
    held = {"writer": at()}
    monkeypatch.setattr(door, "EXTENSION_ON", True)
    monkeypatch.setattr(door, "EXT_PORT", _free_port())
    box = {"numbers": SimpleNamespace(figures=lambda _item: None, client=_WarmClient())}
    ext = door.Extension(ukai.routes(writer=lambda: held["writer"], settings=lambda: {},
                                     arrivals=lambda: box["numbers"]), lambda: (ORIGIN, TOKEN))
    d = door.Door({}, str(tmp_path / "results"), listen=True, extension=ext).start()
    try:
        client = box["numbers"].client
        for n in range(1, 4):
            status, got = _get(d, f"/v1/stats/netflix/{NF}")
            assert status == 200 and got["in_library"] and client.warmed == n
        box["numbers"] = SimpleNamespace(figures=lambda _item: None, client=_WarmClient(broken=True))
        status, got = _get(d, f"/v1/stats/netflix/{NF}")
        assert status == 200 and got["in_library"] and box["numbers"].client.warmed == 1
        box["numbers"] = SimpleNamespace(figures=lambda _item: None, client=None)
        assert _get(d, f"/v1/stats/netflix/{NF}")[0] == 200
    finally:
        d.stop()


def test_the_paired_extension_reads_the_line_and_nobody_else(opened, run):
    """A paired GET (the token; Chrome sends an extension's GET with no Origin) answers the figures; no token, the
    wrong one, a web page's Origin: refused before anything is read. A site that isn't one of the three: no route."""
    d, held = opened
    status, got = _get(d, f"/v1/stats/netflix/{NF}")
    assert status == 200 and got["ok"] and got["in_library"] and got["fresh"]
    assert got.pop("settings")["badge"] == {"value": None, "at": 0}, "Ukai's options ride along (UKAI-SYNC-2WAY)"
    assert got.pop("study") is True, "in the library, fresh, nothing pending: ▶ Study this now (v10, UKAI-SCORE)"
    assert got == dict({"ok": True}, **stats.stats(held["writer"], "netflix", NF))
    assert _get(d, f"/v1/stats/youtube/{YT}")[1]["in_library"]
    assert _get(d, f"/v1/stats/netflix/{NF}", token=None)[0] == 401
    assert _get(d, f"/v1/stats/netflix/{NF}", token="W" * 32)[0] == 401
    assert _get(d, f"/v1/stats/netflix/{NF}", origin="https://www.netflix.com")[0] == 403
    assert _get(d, f"/v1/stats/hulu/{NF}")[0] == 404
    assert _get(d, "/v1/stats/netflix/" + "9" * 65)[0] == 404
    status, got = _get(d, "/v1/hello", token=None)
    assert got["contract"] == ukai.CONTRACT >= 4     # (UKAI-YT-AUTO: 5)


def test_no_library_open_is_busy_and_the_line_shows_nothing(opened):
    """No library open in the window (none yet, a language switch on its way): 503 *busy*, Ukai shows nothing."""
    d, held = opened
    held["writer"] = None
    status, got = _get(d, f"/v1/stats/netflix/{NF}")
    assert status == 503 and got["kind"] == "busy"
    held["writer"] = types.SimpleNamespace(language="ja", opener=types.SimpleNamespace(data_dir=None))
    assert _get(d, f"/v1/stats/netflix/{NF}")[0] == 503


# --- New arrivals: a video Ukai added by itself (UKAI-YT-AUTO-5) -------------------------------------------------- #
# What a wrong answer would cost: the video he just opened says "In Surasura" and nothing else (his ask: the % and the
# new words of what he visits), or a 0 % while its transcript is still coming, or a second count that disagrees with
# the tray's own; or counting it moves it out of New arrivals, or into the next Generate.
AUTO = "Qm7xT2bLp9A"                    # the video Ukai adds by itself (its transcript lands in New arrivals)


def _auto_add(run):
    """The YouTube downloader's transcript of a video Ukai added by itself — its header, its cue sidecar, real text
    (Test Resources/<lang>/sentence_words.txt), CRLF as a Windows tool may write it — registered as the window's run
    hands it over (`windows.youtube_record` with Ukai's mark): into New arrivals -> (item id, its data-relative path)."""
    from app.qt import windows
    from modules.ukai import youtube
    with open(os.path.join(cases.REPO, "tests", "Test Resources", run.language, "sentence_words.txt"),
              encoding="utf-8") as f:
        body = f.read()
    title = "鵜飼の夜" if run.language == "ja" else "鸬鹚捕鱼"
    path = os.path.join(run.data_dir, "Processed", f"{title} [{AUTO}].txt")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\r\n") as f:
        f.write(f"{title}\n{title}チャンネル | 2026-12-15 | 3:21\nCaptions: {run.language} (auto)\n\n{body}")
    with open(os.path.splitext(path)[0] + ".surasura.json", "w", encoding="utf-8") as f:
        json.dump({"video_id": AUTO, "url": f"https://www.youtube.com/watch?v={AUTO}", "title": title}, f,
                  ensure_ascii=False)
    store = ls.open_store(run.language, run.data_dir, run.uf)
    try:
        item = store.paired_item(f"youtube:{AUTO}")
        if item is None:                    # (the module's library is shared: added once a language)
            store.register(path, dict(windows.youtube_record(path, run.language), **youtube.AUTO_ADDED))
            item = store.paired_item(f"youtube:{AUTO}")
        row = store.item(item)
    finally:
        store.close()
    assert row["tier"] == stats.ARRIVALS
    return item, row["rel_path"]


@pytest.fixture
def tray(run, at, monkeypatch):
    """New arrivals' numbers as the window makes them (`app/qt/arrivals.ArrivalNumbers`) over the real warm worker
    (`ArrivalsWorker`: `app_entry.py arrivals-worker`, a child process reading the run's plan), its asks run at once."""
    from app.qt.arrivals import ArrivalNumbers
    from app.services import jobs
    from app.services.arrivals import ArrivalsWorker
    for k, v in cases.child_env(run.root).items():
        monkeypatch.setenv(k, v)
    registry = jobs.JobRegistry()
    client = ArrivalsWorker(registry, run.language, args=cases.ALL_CASES[f"rp2-{run.language}"][3] or ["--static"])
    numbers = ArrivalNumbers(client, run.language, data_path=run.data_dir,
                             known_file=os.path.join(run.uf, "KnownWord.json"), run=lambda fn: fn(), every=0)
    yield numbers, client
    client.stop()
    registry.quit(timeout=30)


def _worker_stats(client):
    import queue
    got = queue.Queue()
    client.stats(callback=got.put)
    return got.get(timeout=120)


def test_an_automatic_adds_line_is_new_arrivals_own_estimate_counted_once(run, at, tray):
    """Ukai's add lands in New arrivals: until the tray's estimate comes the line says *counting* (no figure, never
    0 %); then its % and *N new* are that estimate — the worker's answer for the file, the tray's very number — with
    `arrival` true (the badge's figure). Asked again, nothing is asked of the worker again (the answer kept beside the
    tray's number). Counting it leaves it in New arrivals, the plan file as it was, and the numbers' table without it."""
    import hashlib
    numbers, client = tray
    item, rel = _auto_add(run)
    with open(_plan(run), "rb") as f:
        plan_before = hashlib.sha256(f.read()).hexdigest()
    w = at()
    w.numbers.resync()
    assert w.numbers.idle(60)
    got = stats.stats(w, "youtube", AUTO, arrivals=numbers.figures)
    assert got["in_library"] and got["fresh"] and got["pending"] == stats.COUNTING
    assert got["pct"] is None and got["new"] is None and "arrival" not in got
    numbers.want([types.SimpleNamespace(key="i1", item_ids=(item,), rel_paths=(rel,))])
    import time
    deadline = time.monotonic() + 300
    while numbers.figures(item) is None and time.monotonic() < deadline:
        time.sleep(0.05)
    assert numbers.figures(item) is not None, "the warm worker answered the arrival's estimate"
    _known, _counted, n_new, _ks = numbers.figures(item)
    assert n_new == numbers.estimates()[item]                           # (the tray's number)
    asked = numbers.requests
    for _ in range(3):
        got = stats.stats(w, "youtube", AUTO, arrivals=numbers.figures)
        assert got["in_library"] and got["fresh"] and got["arrival"] is True and "pending" not in got
        assert got["new_words"] == [] and got["cards"] == 0 and got["why"] == stats.OUT_OF_ORDER
    assert numbers.requests == asked                                    # nothing asked again
    assert _worker_stats(client)["estimates"] == 1                      # the file counted once, by the window's ask
    import queue
    answers = queue.Queue()                                             # the worker's own answer (its cache: no count)
    client.estimate(os.path.join(run.data_dir, *rel.split("/")), callback=answers.put)
    own = answers.get(timeout=120)
    assert own["cached"] and _worker_stats(client)["estimates"] == 1
    assert own["counted"] > 0 and got["new"] == own["n_new_top"] and got["pct"] == round(own["known_pct"])
    assert got["band"] == view_rows.shown(types.SimpleNamespace(pct=view_rows.pct_of(own["known"], own["counted"]),
                                                                ks=own["ks"]))[1]
    held = {"writer": w}
    ext = door.Extension(ukai.routes(writer=lambda: held["writer"], settings=lambda: {}, arrivals=lambda: numbers),
                         lambda: (ORIGIN, TOKEN))
    with pytest.MonkeyPatch.context() as mp:                            # the route wired as the window wires it
        mp.setattr(door, "EXTENSION_ON", True)
        mp.setattr(door, "EXT_PORT", _free_port())
        d = door.Door({}, os.path.join(run.root, "door-results"), listen=True, extension=ext).start()
        try:
            status, line = _get(d, f"/v1/stats/youtube/{AUTO}")
            line.pop("settings")                        # (Ukai's options ride along: UKAI-SYNC-2WAY)
            assert line.pop("study") is True            # (v10: the route offers ▶ Study this now, UKAI-SCORE)
            assert (status, line) == (200, dict({"ok": True}, **got))
        finally:
            d.stop()
    store = ls.open_store(run.language, run.data_dir, run.uf)
    try:
        assert store.item(item)["tier"] == stats.ARRIVALS               # still waiting in New arrivals
    finally:
        store.close()
    with open(_plan(run), "rb") as f:
        assert hashlib.sha256(f.read()).hexdigest() == plan_before      # no Generate's plan touched
    assert item not in w.numbers()[1]                                   # the learning order's numbers: not in it


def test_ukais_line_is_counted_at_once_while_connect_mines_on_a_laptop(run, at, tray, monkeypatch):
    """UKAI-FAST (Sonic 12-18: the % should be near instant, even while mining): on a gentle PC New arrivals' own
    estimates wait their turn while Connect makes cards (`gentle`: one heavy job at a time) — before, the line said
    *counting* for the whole mining run. The line Ukai asks for asks its arrival again as a press: the real worker,
    the real scheduler, Connect's job live — the % comes while mining still runs, and the tray's own ask still waited."""
    import time
    from app.services import gentle, jobs
    numbers, client = tray
    item, rel = _auto_add(run)
    w = at()
    w.numbers.resync()
    assert w.numbers.idle(60)
    monkeypatch.setattr(gentle, "SETTLE_S", 0.0)
    quiet = types.SimpleNamespace(sample=lambda: 0.0)
    g = gentle.Gentle(client.registry, machine=lambda: (True, "8 logical CPUs"), load=quiet, log=lambda line: None)
    g.attach(watch=False)
    g.ready()
    mine = client.registry.record(jobs.CONNECT_KIND, "Connect: making cards")
    try:
        numbers.want([types.SimpleNamespace(key="i1", item_ids=(item,), rel_paths=(rel,))])     # the tray's own ask
        time.sleep(1.5)
        assert numbers.answers == 0 and not client.running             # waits its turn: Connect first
        got = stats.stats(w, "youtube", AUTO, arrivals=numbers.figures)
        assert got["pending"] == stats.COUNTING                         # Ukai's line: asked again, as a press
        deadline = time.monotonic() + 120
        while numbers.figures(item) is None and time.monotonic() < deadline:
            time.sleep(0.05)
        assert mine.state == jobs.RUNNING                               # still mining
        got = stats.stats(w, "youtube", AUTO, arrivals=numbers.figures)
        assert got["arrival"] is True and "pending" not in got and got["new"] is not None
        assert got["new"] == numbers.estimates()[item]                  # (the tray's very number)
    finally:
        mine.finish(ok=True)
        g.close()


def test_an_arrivals_line_with_no_estimate_here_or_a_stale_plan_shows_no_figure(run, at):
    """No New arrivals' numbers in this window (`arrivals` None): as before, in Surasura with no figure and no
    *counting*. A plan the numbers can't follow: a dash (`fresh` false), never the estimate as current."""
    _auto_add(run)
    w = at()
    got = stats.stats(w, "youtube", AUTO)
    assert got["in_library"] and got["pct"] is None and got["new"] is None and "pending" not in got
    stale = at(plan=os.path.join(run.root, "no-plan-here.json.gz"))
    got = stats.stats(stale, "youtube", AUTO, arrivals=lambda _i: (10, 20, 5, None))
    # FRICTION-UKAI W2: % known is order-free (the estimate's own count): shown with the plan stale, as the window
    # keeps painting it; only *N new* waits for a plan it can follow
    assert not got["fresh"] and got["pct"] == 50 and got["new"] is None and got["tier"] == stats.ARRIVALS


class _NoRow:
    """The numbers with no row for any item (a Finished title the last Generate never counted)."""
    def __call__(self):
        return 7, {}

    def why(self):
        return None

    def words(self, _ids):
        return SimpleNamespace(new=[], kept=False)


class _Estimator:
    """The warm worker's `estimate`, its answer handed back by the test (`tell`)."""
    def __init__(self, fail=False):
        self.asked, self.fail = [], fail

    def estimate(self, path, placed, callback=None, pressed=False):
        if self.fail:
            raise RuntimeError("the worker is gone")
        self.asked.append((path, pressed))
        self.callback = callback

    def tell(self, answer):
        self.callback(answer)


def test_a_finished_title_the_plan_never_counted_shows_new_arrivals_estimate_of_its_own_file(run, at, monkeypatch):
    """W1 (Sonic: "even if i finished it i want to see how it stacks"): Generate never counts Finished, so a title
    finished from New arrivals had no %. Its figure is now the warm worker's estimate of its own file — *counting*
    until it comes, asked once (kept by file, change and the numbers' version), its *N new* none (out of the order).
    A failed answer: no figure and no *counting*; no worker here: as before."""
    monkeypatch.setattr(stats, "_FINISHED", stats.OrderedDict())
    store = ls.open_store(run.language, run.data_dir, run.uf)
    try:
        tier = store.item(run.yt)["tier"]
        store.move([run.yt], "graduated")
    finally:
        store.close()
    try:
        w = at()
        plain = SimpleNamespace(language=w.language, opener=w.opener, numbers=_NoRow())
        client = _Estimator()
        got = stats.stats(plain, "youtube", YT, client=client)
        assert (got["in_library"], got["pct"], got["pending"], got["tier"]) == (True, None, stats.COUNTING, "graduated")
        assert client.asked == [(_path(run, run.yt), True)]
        got = stats.stats(plain, "youtube", YT, client=client)      # (asked again before the answer: still counting)
        assert (got["pct"], got["pending"]) == (None, stats.COUNTING) and len(client.asked) == 1
        client.tell({"known": 30, "counted": 40, "ks": None})
        got = stats.stats(plain, "youtube", YT, client=client)
        assert (got["pct"], got["new"], got["band"]) == (75, None, view_rows.pct_tone(75.0)) and "pending" not in got
        stats.stats(plain, "youtube", YT, client=client)
        assert len(client.asked) == 1                       # (kept: never asked again for the same file)
        path = _path(run, run.yt)                           # (the file changed: its figure is asked again)
        st = os.stat(path)
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 2_000_000_000))
        got = stats.stats(plain, "youtube", YT, client=client)
        assert got["pending"] == stats.COUNTING and len(client.asked) == 2
        monkeypatch.setattr(stats, "_FINISHED", stats.OrderedDict())
        failed = _Estimator()
        stats.stats(plain, "youtube", YT, client=failed)
        failed.tell({"reason": "no-plan"})
        got = stats.stats(plain, "youtube", YT, client=failed)
        assert got["pct"] is None and "pending" not in got and len(failed.asked) == 1
        monkeypatch.setattr(stats, "_FINISHED", stats.OrderedDict())
        for absent in (None, _Estimator(fail=True)):           # (no worker, or one that can't be asked: today's line)
            got = stats.stats(plain, "youtube", YT, client=absent)
            assert got["pct"] is None and "pending" not in got
        got = stats.stats(w, "youtube", YT, client=_Estimator())   # (the plan still holds it: its %, the worker unasked)
        assert got["pct"] is not None and got["tier"] == "graduated"
    finally:
        store = ls.open_store(run.language, run.data_dir, run.uf)
        try:
            store.move([run.yt], tier)
        finally:
            store.close()


def test_a_video_kept_through_youtubes_hold_says_it_is_on_its_way(run, at):
    """FRICTION-UKAI: a video sent during YouTube's hold is kept for its end (`held.py`): its line is in Surasura
    with *held*, never "Not in Surasura" (whose Send would keep it twice)."""
    w = at()
    other = "dQw4w9WgXcQ"
    got = stats.stats(w, "youtube", other, kept=lambda v: v == other)
    assert (got["in_library"], got["pending"], got["pct"]) == (True, stats.HELD, None)
    assert stats.stats(w, "youtube", other, kept=lambda v: False) == {"in_library": False, "language": run.language}


def test_since_says_the_percent_when_it_came_in_only_when_it_moved():
    """ANTICIPATE (e): the ✓'s hover `↑ 71% → 88% since Nov 3` reads the 'added' snapshot (the % hover's own)."""
    snap = {"known": 71, "counted": 100, "at": "2026-11-03T10:00:00"}
    assert stats._since(snap, 88) == {"pct": 71, "day": "Nov 3"}
    assert stats._since(snap, 71) is None                   # (not moved: nothing to say)
    assert stats._since(dict(snap, counted=0), 88) is None and stats._since(None, 88) is None
    assert stats._since(snap, None) is None and stats._since(dict(snap, at=None), 88) is None


def test_while_an_automatic_adds_transcript_downloads_the_line_says_so(run, at):
    """Ukai's add is running (yt-dlp fetching its transcript, `LinkRuns`): the video is on its way in — `in_library`
    with `pending` "transcript", no % (never 0 %), not "Not in Surasura · Send" (Send would only be refused: it runs).
    Through the real door: the route's own links running. Once it isn't running, a video not in is not in."""
    w = at()
    coming = "Zr8kWq3nTt0"
    got = stats.stats(w, "youtube", coming, running=lambda v: v == coming)
    assert got["in_library"] and got["pending"] == stats.TRANSCRIPT and got["pct"] is None and got["new"] is None
    assert stats.stats(w, "youtube", coming, running=lambda v: False) == {"in_library": False,
                                                                           "language": run.language}
    settings = {"enable_youtube_transcripts": True, "youtube_risk_acknowledged": True, "placing_rules": {}}
    started = []
    ext = door.Extension(ukai.routes(writer=lambda: w, settings=lambda: settings,
                                     youtube=lambda urls, release, *auto: started.append(release)),
                         lambda: (ORIGIN, TOKEN))
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(door, "EXTENSION_ON", True)
        mp.setattr(door, "EXT_PORT", _free_port())
        d = door.Door({}, os.path.join(run.root, "door-results"), listen=True, extension=ext).start()
        try:
            assert _post(d, "/v1/youtube", {"schema": 1, "urls": [f"https://www.youtube.com/watch?v={coming}"]}) == \
                (200, {"ok": True, "queued": 1})
            status, got = _get(d, f"/v1/stats/youtube/{coming}")
            assert status == 200 and got["in_library"] and got["pending"] == stats.TRANSCRIPT and got["pct"] is None
            assert _get(d, f"/v1/stats/youtube/{YT}")[1].get("pending") is None      # (another video: as ever)
        finally:
            d.stop()


def _post(d, path, body, token=TOKEN):
    conn = http.client.HTTPConnection(door.HOST, d.ext_port, timeout=30)
    data = json.dumps(body).encode("utf-8")
    conn.request("POST", path, body=data, headers={"Host": f"{door.HOST}:{d.ext_port}", "Origin": ORIGIN,
                                                   "Content-Type": "application/json", door.EXT_TOKEN_HEADER: token})
    r = conn.getresponse()
    got = json.loads(r.read().decode("utf-8"))
    conn.close()
    return r.status, got


class _Client:
    """A stand-in for the warm worker (`ArrivalsWorker.estimate`): each ask recorded and answered at once with the
    answer the test sets — what the real worker returns for a file with no countable token, or a failure."""

    def __init__(self, answer):
        self.answer, self.asked = answer, []

    def estimate(self, path, placed=(), callback=None, piece=None, pressed=False, show=None):
        self.asked.append(path)
        callback(dict(self.answer))


def test_an_arrival_with_no_percent_a_failed_estimate_another_language_or_moved_known_words_never_counts_for_ever(
        run, at, tmp_path):
    """`ArrivalNumbers.figures` tells "not answered yet" (*counting*) from "answered": an estimate that counted no
    token gives its *N new* and no % (never 0 %), a failed one no figure and no *counting* (the tray's dash). Another
    language's answer is never this library's (item ids repeat across libraries). Once the known words move (an Anki
    sync, a Generate's plan likewise) its old estimate is not shown as current: the shown files are asked again and
    the line counts until the new answer comes."""
    from app.qt.arrivals import ArrivalNumbers
    item, rel = _auto_add(run)
    arrival = types.SimpleNamespace(key="i1", item_ids=(item,), rel_paths=(rel,))
    known = tmp_path / "KnownWord.json"
    known.write_text(json.dumps(["鵜"], ensure_ascii=False), encoding="utf-8")
    os.utime(known, (cases.MTIME, cases.MTIME))
    lang = [run.language]
    w = at()

    def numbers(answer):
        client = _Client(answer)
        return client, ArrivalNumbers(client, lambda: lang[0], data_path=run.data_dir, known_file=str(known),
                                      run=lambda fn: fn(), every=0)
    client, nothing = numbers({"n_new_top": 7, "known": 0, "counted": 0, "ks": None, "plan": "p1"})
    nothing.want([arrival])
    assert nothing.figures(item) == (0, 0, 7, None)
    got = stats.stats(w, "youtube", AUTO, arrivals=nothing.figures)
    assert got["pct"] is None and got["new"] == 7 and got["arrival"] and "pending" not in got
    client, failed = numbers({"error": "the file couldn't be read"})
    failed.want([arrival])
    got = stats.stats(w, "youtube", AUTO, arrivals=failed.figures)
    assert got["pct"] is None and got["new"] is None and "pending" not in got and "arrival" not in got
    client, counted = numbers({"n_new_top": 12, "known": 30, "counted": 40, "ks": [10, 6, 2], "plan": "p1"})
    counted.want([arrival])
    assert counted.figures(item) == (30, 40, 12, (10, 6, 2))
    lang[0] = "zh" if run.language == "ja" else "ja"                    # the window switched: not this library's
    asks = len(client.asked)
    os.utime(known, (cases.MTIME + 5, cases.MTIME + 5))                  # (its known words another file: nothing asked
    assert counted.figures(item) is None and len(client.asked) == asks   # for the old library's files on its token)
    os.utime(known, (cases.MTIME, cases.MTIME))
    lang[0] = run.language
    counted.want([arrival])                                             # (back: the new library's view asks again)
    assert counted.figures(item) == (30, 40, 12, (10, 6, 2))
    asks = len(client.asked)
    known.write_text(json.dumps(["鵜", "鵜飼"], ensure_ascii=False), encoding="utf-8")
    os.utime(known, (cases.MTIME, cases.MTIME))
    client.answer = {"n_new_top": 11, "known": 31, "counted": 40, "ks": None, "plan": "p1"}
    assert counted.figures(item) is None                                # not the old one: asked again (counting)
    assert len(client.asked) == asks + 1
    assert counted.figures(item) == (31, 40, 11, None)                  # the new answer (the stand-in's came at once)
    assert counted.figures(item) == (31, 40, 11, None) and len(client.asked) == asks + 1     # and only once
