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
    d = door.Door({}, str(tmp_path / "results"), extension=ext).start()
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


def test_the_paired_extension_reads_the_line_and_nobody_else(opened, run):
    """A paired GET (the token; Chrome sends an extension's GET with no Origin) answers the figures; no token, the
    wrong one, a web page's Origin: refused before anything is read. A site that isn't one of the three: no route."""
    d, held = opened
    status, got = _get(d, f"/v1/stats/netflix/{NF}")
    assert status == 200 and got["ok"] and got["in_library"] and got["fresh"]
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
