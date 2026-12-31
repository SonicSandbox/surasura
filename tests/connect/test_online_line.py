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
from types import SimpleNamespace

import pytest

from app import analyzer, cues, library_store, youtube_hold
from app.connect import anki_miner, clips, door_routes, online, pick, runner, swap
from app.services import needs
from modules.youtube_downloader import downloader
from tests import cli_helpers as h
from tests import connect_helpers as c
from tests.connect.fake_steps import FakeSteps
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
        f.write(_srt(blocks))
    return path


def _srt(blocks):
    return "".join(f"{n}\n{online._stamp(a)} --> {online._stamp(b)}\n{t}\n\n" for n, (a, b, t) in enumerate(blocks, 1))


# The picked line, its word, the captions around it that break it over two cues; the line as a speech model may write it
# (other spellings, the other script, joined to the next words); what it may hear instead
HEARD = {"ja": ("ペンを借りてもいいですか", "借りる", ["すみません", "ペンを", "借りてもいいですか", "はいどうぞ"],
                ["ペンお借りても良いですか", "ペン借りてもいいですか", "ぺんをかりてもいいですか", "ペンを借りてもいいですか。はいどうぞ"],
                ["ペンを貸してもいいですか", "ペンを借りても悪いですか", "明日は学校へ行きます"]),
         "zh": ("我们先点一碗牛肉面", "牛肉面", ["今天很热", "我们先点", "一碗牛肉面", "谢谢"],
                ["我們先點一碗牛肉麵", "我们先点一碗牛肉面吧，谢谢"], ["我们先点一碗炒米粉", "今天晚上有点冷"])}


def _heard_at(tmp_path, lang, blocks, at, line=None):
    read = cues.read(_captions(tmp_path, blocks), lang)
    tokenizer = analyzer.ChineseTokenizer() if lang == "zh" else analyzer.JapaneseTokenizer()
    return online.heard_at(read, lang, line or HEARD[lang][0], at, tokenizer)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_line_the_captions_break_is_timed_whole_and_never_by_its_twin(tmp_path, lang):
    # why: the captions that come with the video break the sentence over cues, and it is said twice: its sound is the
    # whole sentence's at the time pressed, not its first saying's, nor its neighbours'
    times = [(1000 + 2000 * i, 2900 + 2000 * i) for i in range(4)]
    blocks = [(a + late, b + late, t) for late in (0, 60000) for (a, b), t in zip(times, HEARD[lang][2])]
    blocks.reverse()        # (a file may keep its cues in any order)
    assert _heard_at(tmp_path, lang, blocks, 63000) == (63000, 66900)
    assert _heard_at(tmp_path, lang, blocks, 3000) == (3000, 6900)
    assert _heard_at(tmp_path, lang, blocks, 5000) == (3000, 6900), "the transcript's second is a whole one"
    assert _heard_at(tmp_path, lang, blocks, 30000) is None, "nothing near its time: another saying is another line"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_same_sentence_heard_in_another_spelling_is_its_time_another_sentence_is_none(tmp_path, lang):
    # why: Anki Miner hears a machine-captioned video itself and writes it its own way; a sentence that differs by the
    # very word picked, or another one, must never give the picked line its sound
    line, _word, parts, same, other = HEARD[lang]
    for text, want in [(t, (4000, 6900)) for t in same] + [(t, None) for t in other]:
        blocks = [(1000, 3900, parts[0]), (4000, 6900, text), (7000, 9900, parts[3])]
        assert _heard_at(tmp_path, lang, blocks, 4000) == want, text


@pytest.mark.parametrize("lang, line, heard", [
    ("ja", "来週の土曜日は学校に行きます", "えっと来週の土曜日は、あの、学校に、まあ、行きます"),
    ("ja", "本当にそう思っている", "本当に、うん、そう思ってる"),
    ("ja", "思っている", "思ってる"), ("zh", "我的朋友", "我朋友"),
    ("ja", "もう一回言ってください", "もう1回言ってください"),
    ("ja", "うん、もう一回言ってください", "うん、もう1回言ってください、先生お願いします"),
    ("ja", "全部で百円ぐらいです", "全部で100円ぐらいです"),
    ("zh", "这个大概要一百块钱吧", "這個大概要100塊錢吧"),
    ("zh", "嗯我们今天晚上去吃牛肉面", "我們今天晚上去吃牛肉麵"),
    ("ja", "駅まで二十分ぐらいです", "駅まで20分ぐらいです"),
    ("ja", "毎日youtubeを見たりします", "毎日YouTube見たりします"),
    ("zh", "我想吃一碗牛肉面", "嗯，我那个想吃，呃，1碗牛肉麵"),
    ("zh", "他说的很好我很喜欢明天再去听一次", "她说得很好我很喜欢明天再去听一次")])
def test_a_filler_the_page_left_out_or_another_spelling_is_the_same_sentence(tmp_path, lang, line, heard):
    # why: a page leaves えっと and 那个 out and Anki Miner writes them down; refusing those lost a quarter of such lines
    blocks = [(1000, 3900, HEARD[lang][2][0]), (4000, 6900, heard), (7000, 9900, HEARD[lang][2][3])]
    assert _heard_at(tmp_path, lang, blocks, 4000, line) == (4000, 6900)


@pytest.mark.parametrize("lang, line, heard", [
    ("ja", "昨日からずっと左の手がとても痛いです", "昨日からずっと左の目がとても痛いです"),          # one sound changed
    ("ja", "昨日からずっと手がとても痛いです", "昨日からずっと手が胃がとても痛いです"),              # a word put in
    ("ja", "昨日からずっと手と胃がとても痛いです", "昨日からずっと手とがとても痛いです"),            # a word gone
    ("ja", "はい、来週の土曜日は学校に行きます", "いいえ、来週の土曜日は学校に行きます"),            # the page's own answer
    ("ja", "来週の土曜日は大きい学校にも行きますから", "来週の土曜日は大きい学校行きますから"),      # two sounds together
    ("ja", "もう三回も言いましたよね", "もう四回も言いましたよね"),
    ("ja", "手だよね", "目だよね"), ("ja", "だよね", "だね"), ("zh", "我也去", "我去"),
    ("zh", "我们今天晚上先点一碗牛肉面", "我们今天晚上先点两碗牛肉面"),
    ("zh", "我们今天晚上点一碗牛肉面", "我们今天晚上不点一碗牛肉面")])
def test_one_word_missing_put_in_or_changed_is_another_sentence(tmp_path, lang, line, heard):
    # why: one sound in a long line is a small part of it, yet the card would say 手 over a voice that says 目
    assert _heard_at(tmp_path, lang, [(4000, 6900, heard)], 4000, line) is None


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("spelled", [False, True])
def test_the_clip_starts_where_the_line_does_though_its_neighbour_is_nearer(tmp_path, lang, spelled):
    # why: a transcript's second may fall in the cue before; the neighbour's words must not open the card's sound. Said
    # twice close by, the saying nearest the time pressed is the one
    line, _word, parts, same, _other = HEARD[lang]
    text = same[0] if spelled else line
    assert _heard_at(tmp_path, lang, [(3000, 3900, parts[0]), (4000, 6900, text)], 3200) == (4000, 6900)
    assert _heard_at(tmp_path, lang, [(2500, 4400, text), (4500, 4900, parts[3]), (5000, 7400, text)], 4000) == (5000, 7400)


def test_a_short_line_is_its_own_cue_and_a_long_cue_begun_before_it_still_says_it(tmp_path):
    # why: うん。 stands inside other sentences; Anki Miner may cut one long line that starts well before the transcript's
    at = lambda blocks, ms, line: online.heard_at(cues.read(_captions(tmp_path, blocks), "ja"), "ja", line, ms,    # noqa: E731
                                                  analyzer.JapaneseTokenizer())
    assert at([(3000, 5000, "そうか、うん、それなら行こうよ"), (5200, 6000, "うん")], 4000, "うん。") == (5200, 6000)
    assert at([(1000, 9000, "それなら明日一緒に行こうよ、うん、そうしよう")], 5000, "うん、そうしよう。") == (1000, 9000)
    assert at([(4000, 4000, "うん")], 4000, "うん。") is None


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_subtitle_for_the_card_says_the_picked_line_alone(tmp_path, lang):
    line = HEARD[lang][0]
    out = online.line_alone(str(tmp_path / "dQw4w9WgXcQ.ja.srt"), line[:4] + "\n" + line[4:], (4000, 6900), str(tmp_path / "line"))
    [cue] = cues.read(out, lang)
    assert (cue.start, cue.end, cue.text) == (4000, 6900, line[:4] + " " + line[4:])
    assert os.path.basename(out) == "dQw4w9WgXcQ.ja.srt" and os.path.dirname(out) == str(tmp_path / "line")


# --------------------------------------------------------------------------- #
# The whole way: the press, Connect's run, its fetch, its pick, what Anki Miner is handed
# --------------------------------------------------------------------------- #
class Whole(FakeSteps):
    """The runner's fake (Anki, mining, filling) with everything of an online title real: `Steps`' own look-up, download
    (the fake Anki Miner's `fetch`; bilibili's written here), pick, and the video's end. `sent`: what each batch was
    handed -> (its item, its lines [(start, end, text)], its words' lines, whether the video was there)."""

    REAL = ("_open", "_settings", "subtitle", "online", "download", "drop_online", "sweep_online")

    def __init__(self, folder, plan, settings):
        super().__init__(folder, plan)
        self.real, self.sent = runner.Steps(settings), []
        for name in self.REAL:
            setattr(self, name, getattr(self.real, name))

    _fetched = property(lambda self: getattr(self.real, "_fetched", {}))
    _fetched_item = property(lambda self: getattr(self.real, "_fetched_item", {}))
    fetched_with = property(lambda self: getattr(self.real, "fetched_with", {}))

    def pick(self, lang, job, video, subtitle=None):
        self.log.append(("pick", job["item_id"]))
        return self.real.pick(lang, job, video, subtitle=subtitle)

    def mine(self, lang, job, picked, words, attempt):
        lines = [(q.start, q.end, q.text) for q in cues.read(picked["subtitle"], lang)]
        self.plan["profile_at_mine"] = picked["profile"]
        self.sent.append((job["item_id"], lines, [w["line_text"] for w in words], os.path.isfile(picked["video"])))
        return super().mine(lang, job, picked, words, attempt)


@pytest.fixture
def whole(ledger, opened, fake_miner, tmp_path, monkeypatch):      # noqa: F811
    """(lang, site, kind, the caption file's text) -> (its item, its lines, `run(…)`: one run of Connect)."""
    from tests.connect.test_book_card import _export
    monkeypatch.setattr(pick, "carded", lambda *a, **k: (set(), "backlog"))
    monkeypatch.setattr(runner.Steps, "_plan_now", lambda self, lang: None)         # (no list: a press needs none)
    monkeypatch.setattr(anki_miner, "POLL_S", 0.05)

    def make(lang, site, kind, srt, **settings):
        item, said = _title(lang, site, kind)
        fake_miner.plan(app="3.14.0", features=["fetch", "word-from-line"], export=_export(lang),
                        fetch={"subtitle": srt, "heard": srt})
        loaded = h.write_settings(target_language=lang, connect_enabled=True, connect_anki_miner_path=fake_miner.path,
                                  **{"youtube_risk_acknowledged": True, "bilibili_risk_acknowledged": True,
                                     "bilibili_cookies": "firefox", **settings})
        fetched = []

        def bilibili(language, job_id, url, login, ffmpeg, **_kw):
            fetched.append(url)
            out = os.path.join(online.place(job_id), "fetch-1")
            os.makedirs(out, exist_ok=True)
            for name, text in (("BV1xx411c7mD.mp4", "a video"), ("BV1xx411c7mD.srt", srt)):
                with open(os.path.join(out, name), "w", encoding="utf-8") as f:
                    f.write(text)
            return os.path.join(out, "BV1xx411c7mD.mp4"), os.path.join(out, "BV1xx411c7mD.srt")
        monkeypatch.setattr(online, "fetch_bilibili", bilibili)
        monkeypatch.setattr(clips, "_binaries", lambda miner: (str(tmp_path / "ffmpeg.exe"),) * 2)

        def run(looks=1, plan=None, steps=None, ledger=ledger):
            steps = steps or Whole(str(tmp_path), {"line": {lang: [item]}, "queue": {lang: []}, **(plan or {})}, loaded)
            summary = runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=looks)
            return steps, summary
        run.fetches = lambda: len(fetched) + fake_miner.commands().count("fetch")
        return item, said, run
    return make


def _around(lang, said, text):
    """The title's captions as they come down with it: a cue a line, `text` (a list: its cues) in the picked line's place
    -> (the SubRip, the picked line, its second, (its start, its end) there)."""
    at = next(n for n, (t, _s) in enumerate(said) if CASES[lang][2] in t)
    second, blocks = said[at][1], []
    for t, s in said[:at]:
        blocks.append((s * 1000, s * 1000 + 700, t))
    step = 1800 // len(text)
    mine = [(second * 1000 + 100 + n * step, second * 1000 + 50 + (n + 1) * step, t) for n, t in enumerate(text)]
    for t, s in said[at + 1:]:
        blocks.append((max(s, second + 3) * 1000, max(s, second + 3) * 1000 + 700, t))
    line = said[at][0].split("。 ")[-1]         # (the page's sentence: 「分かりました。」 before it in its cue is another)
    return _srt(blocks[:at] + mine + blocks[at:]), line, second, (mine[0][0], mine[-1][1])


def _said(lang):
    return [(q.text, q.start // 1000) for q in cues.read(JA if lang == "ja" else ZH, lang) if q.counted]


@pytest.mark.parametrize("lang, broken", [("ja", ["ペンを", "借りてもいいですか"]), ("zh", ["我们先点", "一碗牛肉面"])])
@pytest.mark.parametrize("site", ["youtube", "bilibili.com"])
def test_a_pressed_lines_card_is_that_line_from_the_press_to_what_anki_miner_is_handed(whole, opened, ledger, lang,  # noqa: F811
                                                                                       broken, site):
    # why: the whole way, a person's captions: the press over the door, Connect's run, one fetch, its pick; the card's
    # text is the line on the page over the time the video says it; the video gone once its card is made
    srt, line, second, at = _around(lang, _said(lang), broken)
    item, _said_, run = whole(lang, site, "manual", srt)
    assert _press(opened, lang, "card/make", item, line, second).get("ok")
    steps, summary = run()
    [(sent_item, lines, texts, there)] = steps.sent
    assert (sent_item, lines, texts, there) == (item, [(*at, line)], [line], True), summary
    [row] = swap._rows(ledger, "1 = 1")
    assert ledger.job_by_id(row["job_id"])["state"] == "done" and run.fetches() == 1
    assert not os.path.isdir(online.folder()) or os.listdir(online.folder()) == []


@pytest.mark.parametrize("lang, heard, gives", [
    ("ja", "ペンお借りても良いですか", True), ("zh", "我們先點一碗牛肉麵", True),
    ("ja", "ペンを貸してもいいですか", False), ("zh", "我们先点一碗炒米粉", False)])
def test_a_machine_captioned_title_gives_the_picked_line_or_no_card_and_why(whole, opened, ledger, lang, heard,  # noqa: F811
                                                                            gives):
    # why: Anki Miner's own hearing of the video never replaces the sentence picked: the same one spelled otherwise lends
    # it its time, another one gives no card, and the page says why
    srt, line, second, at = _around(lang, _said(lang), [heard])
    item, _said_, run = whole(lang, "youtube", "native auto", srt)
    word = CASES[lang][0]
    assert _press(opened, lang, "swap/queue", item, line, second).get("ok")
    steps, _summary = run()
    [mark] = door_routes.swaps_state(lang, None, None) if not gives else [None]
    if gives:
        assert [(s[1], s[2]) for s in steps.sent] == [([(*at, line)], [line])]
    else:
        assert steps.sent == [] and mark["state"] == "waits" and mark["word"] == word
        assert mark["why"] == door_routes.ASK_NONE.format(needs.STRINGS["swap_why"][swap.LINE_UNHEARD])
    assert run.fetches() == 1


@pytest.mark.parametrize("site, settings, why", [
    ("youtube", {"youtube_risk_acknowledged": False}, online.NOT_TICKED),
    ("bilibili.com", {"bilibili_risk_acknowledged": False}, online.BILIBILI_NOT_TICKED),
    ("bilibili.com", {"bilibili_cookies": ""}, online.BILIBILI_NO_LOGIN)])
def test_a_tick_off_or_no_sign_in_keeps_the_press_and_says_which(whole, opened, ledger, site, settings, why):   # noqa: F811
    # why: the mark said *within 2 minutes* for a card that waits on the learner; now it says what it waits on, from the
    # press on and from Connect's own job after, and nothing is downloaded
    srt, line, second, _at = _around("zh", _said("zh"), ["我们先点一碗牛肉面"])
    item, _said_, run = whole("zh", site, "manual", srt, **settings)
    assert _press(opened, "zh", "card/make", item, line, second).get("ok")
    said = {"state": "pending", "why": door_routes.ASK_WAITING.format(why)}
    [mark] = door_routes.swaps_state("zh", None, None)
    assert {k: mark[k] for k in said} == said
    steps, _summary = run()
    [mark] = door_routes.swaps_state("zh", None, None)
    assert mark["state"] == "pending" and why in mark["why"], mark
    assert steps.sent == [] and run.fetches() == 0
    h.write_settings(target_language="zh", connect_enabled=True, connect_anki_miner_path=steps.real.loaded[
        "connect_anki_miner_path"], youtube_risk_acknowledged=True, bilibili_risk_acknowledged=True, bilibili_cookies="firefox")
    steps, _summary = run()
    assert [s[2] for s in steps.sent] == [[line]], "ticked: the press kept makes its card"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_hold_keeps_the_press_and_says_until_when(whole, opened, ledger, lang):      # noqa: F811
    # why: YouTube's hold after a refusal: nothing asked of it, the mark says when, and a press once it is over clears it
    srt, line, second, _at = _around(lang, _said(lang), [CASES[lang][2]])
    item, _said_, run = whole(lang, "youtube", "manual", srt)
    until = youtube_hold.hold(said="Sign in to confirm you're not a bot")
    assert _press(opened, lang, "swap/queue", item, line, second).get("ok")
    [mark] = door_routes.swaps_state(lang, None, None)
    assert mark["why"] == door_routes.ASK_WAITING.format(youtube_hold.words(until))
    steps, _summary = run()
    [mark] = door_routes.swaps_state(lang, None, None)
    assert youtube_hold.words(until) in mark["why"] and steps.sent == [] and run.fetches() == 0


@pytest.mark.parametrize("why, before, then", [
    (online.NOT_TICKED, {"youtube_risk_acknowledged": False},
     [({"youtube_risk_acknowledged": True}, None)]),
    (online.BILIBILI_NOT_TICKED, {"bilibili_risk_acknowledged": False, "youtube_risk_acknowledged": True},
     [({"bilibili_risk_acknowledged": True, "bilibili_cookies": ""}, online.BILIBILI_NO_LOGIN),
      ({"bilibili_risk_acknowledged": True, "bilibili_cookies": "firefox"}, None)])])
@pytest.mark.parametrize("queued", [False, True])
def test_the_mark_turns_as_soon_as_the_box_is_ticked(ledger, why, before, then, queued):       # noqa: F811
    # why: the box ticked, the mark went on asking for the tick until Connect's next look, days off if it wasn't running
    asked = swap.make_card("ja", "借りる", line_id="5:3000", by=swap.BY_ADD_NOW, ledger=ledger, wake=False,
                           state_of=lambda w, r: None, line="本を借りる")
    if queued:
        with ledger.transaction():
            job = ledger.conn.execute("INSERT INTO jobs (language, item_id, state, reason, created_at, updated_at) VALUES "
                                      "('ja', 5, 'waiting', ?, '2026', '2026')", (why,)).lastrowid
        swap._set(ledger, asked["id"], state=swap.QUEUED, job_id=job)
    else:
        swap.say_why(ledger, asked["id"], why)
    mark = lambda: door_routes.swaps_state("ja", None, None)[0]     # noqa: E731
    h.write_settings(**before)
    assert mark()["why"] == door_routes.ASK_WAITING.format(why)
    for settings, says in then:
        h.write_settings(**dict(before, **settings))
        got = mark()
        assert got["why"] == (door_routes.ASK_WAITING.format(says) if says else door_routes.ASK_NEXT_START)
        assert got.get("retry") is (None if says else True), "nothing left to wait for: a press starts it"


ONLINE_ASKS = [(online.NOT_TICKED, {"youtube_risk_acknowledged": True}),
               (online.BILIBILI_NOT_TICKED, {"bilibili_risk_acknowledged": True, "bilibili_cookies": "firefox"}),
               (online.BILIBILI_NO_LOGIN, {"bilibili_risk_acknowledged": True, "bilibili_cookies": "firefox"})]


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("why, given", ONLINE_ASKS)
@pytest.mark.parametrize("queued", [False, True])
def test_a_press_that_waits_for_a_tick_is_let_go_once_everything_its_site_asks_is_given(ledger, lang, why, given,  # noqa: F811
                                                                                        queued):
    # why: the box ticked, nothing started Connect: the card pressed came at its next start, days off maybe
    assert not online.pressed_waits(given), "no press: a tick starts nothing"
    word, line = {"ja": ("借りる", "本を借りる"), "zh": ("夜市", "我们去夜市吧")}[lang]
    asked = swap.make_card(lang, word, line_id="5:3000", by=swap.BY_ADD_NOW, ledger=ledger, wake=False,
                           state_of=lambda w, r: None, line=line)
    assert not online.pressed_waits(given), "a press that waits for something else"
    if queued:
        with ledger.transaction():
            job = ledger.conn.execute("INSERT INTO jobs (language, item_id, state, reason, created_at, updated_at) VALUES "
                                      "(?, 5, 'waiting', ?, '2026', '2026')", (lang, why)).lastrowid
        swap._set(ledger, asked["id"], state=swap.QUEUED, job_id=job)
    else:
        swap.say_why(ledger, asked["id"], why)
    assert online.pressed_waits(given)
    assert not online.pressed_waits({}), "the box taken back"
    if "bilibili_cookies" in given:
        assert not online.pressed_waits(dict(given, bilibili_cookies="")), "ticked, its sign-in still asked for"
    if queued:
        with ledger.transaction():
            ledger.set_state(job, "done")
        assert not online.pressed_waits(given), "a job that ended waits for nothing"


@pytest.mark.parametrize("why, given", ONLINE_ASKS)
def test_a_running_connect_tries_a_pressed_job_again_once_ticked_and_never_one_not_pressed(ledger, why, given):   # noqa: F811
    # why: Connect ran for other jobs as the box was ticked: the pressed one stayed set aside until its next start
    ids = []
    with ledger.transaction():
        for asked_at in ("2026-12-22T10:00:00Z", None):
            ids.append(ledger.conn.execute(
                "INSERT INTO jobs (language, item_id, state, reason, asked_at, created_at, updated_at) VALUES "
                "('ja', ?, 'waiting', ?, ?, '2026', '2026')", (len(ids) + 5, why, asked_at)).lastrowid)
    now = {}
    steps = SimpleNamespace(kicked=lambda: True, paused=lambda: False, _settings=lambda lang: now)
    parked = dict(zip(ids, ("2026-12-22T10:00:00Z", None)))
    runner._woken(steps, ledger, parked)
    assert list(parked) == ids, "not ticked yet"
    now.update(given)
    runner._woken(steps, ledger, parked)
    assert list(parked) == ids[1:], "the title's own job, pressed by no one, waits for the next start"


def test_why_a_press_waits_is_cleared_by_a_press_once_it_is_over_and_never_said_of_a_job(ledger):       # noqa: F811
    # why: a reason kept past its time would tell the learner to tick a box they have ticked
    asked = swap.make_card("ja", "借りる", line_id="5:3000", by=swap.BY_ADD_NOW, ledger=ledger, wake=False,
                           state_of=lambda w, r: None, line="本を借りる")
    why = lambda: door_routes.swaps_state("ja", None, None)[0]["why"]       # noqa: E731
    swap.say_why(ledger, asked["id"], online.NOT_TICKED)
    assert why() == door_routes.ASK_WAITING.format(online.NOT_TICKED)
    swap.say_why(ledger, asked["id"], None)
    assert online.NOT_TICKED not in why()
    swap._set(ledger, asked["id"], state=swap.QUEUED)
    swap.say_why(ledger, asked["id"], online.NOT_TICKED)
    assert swap._rows(ledger, "id = ?", (asked["id"],))[0]["why"] is None


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_two_words_pressed_on_a_title_are_two_cards_and_one_fetch(whole, opened, ledger, lang):      # noqa: F811
    srt, line, second, _at = _around(lang, _said(lang), [CASES[lang][2]])
    item, said, run = whole(lang, "youtube", "manual", srt)
    other, word = {"ja": ("この小説を", "小説"), "zh": ("台北", "夜市")}[lang]
    first, at = next((t, s) for t, s in said if other in t)
    assert _press(opened, lang, "card/make", item, line, second).get("ok")
    assert _post(opened, "card/make", lang, {"word": word, "line_id": f"{item}:{at * 1000}", "item": item, "line": first,
                                             "at": 2}).get("ok")
    steps, _summary = run()
    assert sorted(s[2] for s in steps.sent) == sorted([[line], [first]]) and all(s[3] for s in steps.sent)
    assert run.fetches() == 1 and os.listdir(online.folder()) == []


def test_a_video_goes_once_nothing_that_can_run_needs_it(whole, opened, ledger, tmp_path):       # noqa: F811
    # why: the title's own job waits at the card cap: it was kept on the disk until Connect's run ended, days maybe
    srt, line, second, _at = _around("ja", _said("ja"), [CASES["ja"][2]])
    item, _said_, run = whole("ja", "youtube", "manual", srt)
    own = ledger.queue("ja", item, "inbox", None, store_id="store-1")
    assert _press(opened, "ja", "card/make", item, line, second).get("ok")
    left = []

    class Capped(Whole):
        def cap(self, lang=None):
            return 5

        def waiting_count(self, lang):
            return 9
    from app.cli import verbs
    steps = Capped(str(tmp_path), {"line": {"ja": [item]}, "queue": {"ja": []}},
                   verbs.settings())
    steps.sweep_online = lambda: (left.append(os.listdir(online.folder()) if os.path.isdir(online.folder()) else []),
                                  steps.real.sweep_online())
    run(steps=steps)
    assert [s[2] for s in steps.sent] == [[line]] and ledger.job_by_id(own)["state"] == "waiting"
    assert left[-1] == [], "gone before the run's end sweeps it"


def test_a_video_kept_for_a_job_the_pass_never_came_to_goes_at_its_end(whole, opened, ledger, tmp_path, monkeypatch):  # noqa: F811
    # why: a Generate goes in between the press's job and the title's own: its video waited on the disk through it
    from app.cli import verbs
    srt, line, second, _at = _around("ja", _said("ja"), [CASES["ja"][2]])
    item, _said_, run = whole("ja", "youtube", "manual", srt)
    ledger.queue("ja", item, "inbox", None, store_id="store-1")
    assert _press(opened, "ja", "card/make", item, line, second).get("ok")
    monkeypatch.setattr(runner, "_generate_waits", lambda steps: True)
    left, steps = [], Whole(str(tmp_path), {"line": {"ja": [item]}, "queue": {"ja": []}}, verbs.settings())
    steps.sweep_online = lambda: (left.append(os.listdir(online.folder()) if os.path.isdir(online.folder()) else []),
                                  steps.real.sweep_online())
    run(steps=steps)
    assert [s[2] for s in steps.sent] == [[line]] and run.fetches() == 1
    assert left[-1] == [], "gone at the pass's end, before the run's end sweeps it"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_sentence_chosen_on_a_title_is_kept_with_its_text(ledger, opened, lang):       # noqa: F811
    # why: the sentence lit on the page goes through the same look-up as a press; kept without its text it would be read
    # as a subtitle's line when Connect sends the word, and be gone
    item, said = _title(lang)
    line, second = next((t, s) for t, s in said if CASES[lang][2] in t)
    assert _press(opened, lang, "line/choose", item, line, second).get("ok")
    word = CASES[lang][0]
    assert swap.take_chosen(ledger, lang, [(word, "")]) == {(word, ""): item}
    [row] = swap._rows(ledger, "state = ?", (swap.ASKED,))
    assert (row["line_id"], row["line"]) == (f"{item}:{second * 1000}", line)
    assert swap._resolve_line_id(runner.Steps(_settings()), lang, row["line_id"], word, row["line"]) == (item, line)


def test_a_line_that_cant_be_written_for_anki_miner_is_a_plain_refusal(whole, opened, ledger, monkeypatch):    # noqa: F811
    # why: a full disk there must read as Connect's own trouble, never as an error of Surasura's
    srt, line, second, _at = _around("ja", _said("ja"), [CASES["ja"][2]])
    item, _said_, run = whole("ja", "youtube", "manual", srt)
    assert _press(opened, "ja", "card/make", item, line, second).get("ok")

    def full(*_a):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(online, "line_alone", full)
    steps, summary = run()
    said = str(summary)
    assert steps.sent == [] and "couldn't be written for Anki Miner" in said and "stopped on an error" not in said


def test_two_lines_of_one_second_are_two_lines(ledger):     # noqa: F811
    # why: a transcript keeps whole seconds, so two short lines share an id: a press on the second changed nothing
    ask = lambda line: swap.make_card("ja", "はい", line_id="5:3000", by=swap.BY_ADD_NOW, ledger=ledger, wake=False,  # noqa: E731
                                      state_of=lambda w, r: None, line=line, open_ask=True)
    first = ask("はい、そうです")
    moved = swap.move_ask(ledger, "ja", "はい", "5:3000", "はい、どうぞ", "p1", None, swap.BY_ADD_NOW)
    assert moved["moved"] and swap._rows(ledger, "id = ?", (first["id"],))[0]["line"] == "はい、どうぞ"
    assert not swap.move_ask(ledger, "ja", "はい", "5:3000", "はい、どうぞ", "p1", None, swap.BY_ADD_NOW)["moved"]
    swap._set(ledger, first["id"], state=swap.QUEUED)       # its job made, then Undo on the page, then pressed again
    assert swap.take_back(ledger, "ja", "はい", "p1")
    assert swap.move_ask(ledger, "ja", "はい", "5:3000", "はい、どうぞ", "p1", None, swap.BY_ADD_NOW) is None    # (over: UNDO-ASK)
    again = ask("はい、どうぞ")
    assert again["new"] and swap._rows(ledger, "id = ?", (again["id"],))[0]["line"] == "はい、どうぞ"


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


def test_a_job_that_had_its_turn_keeps_the_video_only_when_it_waits_with_it(steps, fake_miner, ledger):     # noqa: F811
    # why: the title's own job, stopped at the card cap before any download, kept the video for the rest of the pass
    own = ledger.queue("ja", JOB["item_id"], "inbox", None)
    ledger.set_state(own, "waiting", reason=runner.NO_VIDEO)
    press = ledger.queue_swap("ja", JOB["item_id"], "借りる", "", 1.0)
    got = steps.download("ja", ledger.job_by_id(press), dict(WEB))
    ledger.set_state(press, "done")
    steps.download("ja", ledger.job_by_id(own), dict(WEB))
    runner._drop_online(steps, ledger.job_by_id(press), ledger, {}, {own})
    assert os.path.isfile(got[0]), "it waits with the video in hand: its next look needs it"
    steps._fetched.pop(str(own))
    runner._drop_online(steps, ledger.job_by_id(press), ledger, {}, {own})
    assert not os.path.exists(got[0]), "it never had it: it downloads its own when it can run"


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


# --------------------------------------------------------------------------- #
# Beside the other changes of the same days
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_sentence_clicked_after_a_press_still_says_why_the_card_waits(ledger, opened, lang):     # noqa: F811
    # why: the ask moves to the sentence clicked, and its reason went with the old line: the mark promised a card within
    # 2 minutes while the title's download was still switched off
    item, said = _title(lang)
    first, other = [(t, s) for t, s in said if CASES[lang][0][:1] in t][:2]
    assert _press(opened, lang, "card/make", item, *first).get("ok")
    [before] = door_routes.swaps_state(lang, None, None)
    assert online.NOT_TICKED in before["why"]
    got = _press(opened, lang, "line/choose", item, *other)
    assert got.get("ok") and got["moved"]
    [row] = swap._rows(ledger, "1 = 1")
    assert (row["state"], row["line"]) == (swap.ASKED, other[0])
    [after] = door_routes.swaps_state(lang, None, None)
    assert after["why"] == before["why"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_titles_line_swapped_onto_a_made_card_counts_at_its_next_review(ledger, opened, lang, tmp_path,  # noqa: F811
                                                                          monkeypatch):
    # why: the card's new sentence was never studied: read as known at once, every word of it would leave the journey
    from tests.connect import test_known_again_journey as again
    from tests.connect.test_known_again_journey import NOTE, Journey, _sentence_known
    from tests.test_known_swap_again import _keys
    item, said = _title(lang)
    monkeypatch.setattr(again, "_library", lambda _lang: item)      # (the journey's one item: the title)
    j = Journey(ledger, lang, tmp_path, monkeypatch)
    line, second = next((t, s) for t, s in said if j.new in t)
    got = _press(opened, lang, "swap/queue", item, line, second)
    assert got.get("ok"), got
    j.id = got["id"]
    swap.look(runner.Steps(_settings()), ledger, lang, anki=j.anki, files=5)
    [row] = swap._rows(ledger, "id = ?", (j.id,))
    assert (row["old_note"], row["kind"], row["state"], row["item_id"], row["line"]) == (
        NOTE, swap.IN_PLACE, swap.QUEUED, item, line)
    j.write()
    j.sync()
    assert j.known() == _keys(j.word), "the word stays known; its new sentence waits for a review"
    j.made()
    j.sync()
    assert j.known() == _keys(j.word)
    j.review()
    j.sync()
    assert _sentence_known(j) and j.word in j.known()


def test_a_title_that_waits_is_never_asked_about_as_a_missing_video_file():
    # why: *Needs you* offers to find a file, or to show its folder: an online title has neither
    said = [v for k, v in vars(online).items() if k.isupper() and isinstance(v, str) and " " in v]
    assert online.NOT_TICKED in said and online.BILIBILI_NO_LOGIN in said
    assert needs.video_waits({"jobs": [{"item": n, "reason": why} for n, why in enumerate(said)]}) == set()
    assert needs.video_waits({"jobs": [{"item": 1, "reason": runner.NO_VIDEO}]}) == {1}
