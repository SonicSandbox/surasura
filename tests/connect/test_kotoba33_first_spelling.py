"""A word whose episode writes it another way first (KOTOBA-33): かつお節 on one line, 鰹節 on the one its card is cut from.

Anki Miner merges the words that share one dictionary entry and keeps the first its file writes; a named word it merged
away is never made from its line: `not_found` (seen live, 2026-12-17: 鰹節 named on its line, かつお節 earlier — no
card). The pick now says so (`first_spelling`), and Connect hands that word its line apart: an episode of the same call
on the same file, with a copy holding only its own lines (`runfile.near_lines(tight=True)`), its outcome back in its
place. The fake Anki Miner models the merge (plan "spellings"). Real lines from `tests/Test Resources/ja/first_spelling/`
and the Chinese night market; never a live Anki.
"""
import json
import os
from types import SimpleNamespace

import pytest

from app import analyzer, cues
from app.connect import anki_miner, fields, pick, runfile, sentences
from tests.connect.fake_anki_miner import LAPIS_EXPORT, _srt_lines

RESOURCES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Test Resources")
SAMPLE = os.path.join(RESOURCES, "ja", "first_spelling", "first_spelling_sample.srt")
FIRST = "かつお節を用意します。"          # the sample's line 2: the word's first spelling
APP = "3.13.0"


class _Every:
    """Every word unknown."""

    def __contains__(self, _word):
        return True


def _pick(path, lang, unknown, used=()):
    analyzer.SANITIZE_JA = lang == "ja"
    try:
        read = cues.read(path, lang)
        return pick.pick(read, cues.tokens(read, lang), lang, lambda key: key[0] not in unknown, mode="unknown",
                         used={sentences.norm_line(u) for u in used})["words"]
    finally:
        analyzer.SANITIZE_JA = False


def test_a_word_cut_from_a_line_after_another_spelling_of_it_carries_that_spelling():
    # why: the line かつお節 is on is taken (another card's), so 鰹節's card is cut from the later 鰹節 line — the one
    # Anki Miner's merge never makes
    (word,) = _pick(SAMPLE, "ja", {"鰹節"}, used=[FIRST])
    assert (word["word"], word["surface"], word["line_start"]) == ("鰹節", "鰹節", 6.5)
    assert word["first_spelling"] == "かつお節"


def test_a_word_cut_from_its_first_spelling_carries_none():
    # why: cut from the かつお節 line itself, it is the spelling Anki Miner keeps: nothing to hand apart
    (word,) = _pick(SAMPLE, "ja", {"鰹節"})
    assert (word["surface"], word["first_spelling"]) == ("かつお節", None)


def test_a_kana_only_first_spelling_is_no_merge(tmp_path):
    # why: わかる in kana is no dictionary headword to Anki Miner (dry run, 3.13: わかった then 分かった both made), so
    # 分かる stays in the episode — handing it apart would only cost a run
    path = tmp_path / "wakaru.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:02,500\nうん、わかった。\n\n2\n00:00:03,000 --> 00:00:05,000\n"
                    "その話はもう分かったから大丈夫だよ。\n", encoding="utf-8")
    words = _pick(str(path), "ja", {"分かる"}, used=["うん、わかった。"])
    assert [(w["word"], w["first_spelling"]) for w in words] == [("分かる", None)]


def test_a_chinese_word_carries_no_first_spelling():
    # why: one spelling a Chinese word in Surasura's pick; the rule must never split a Chinese episode
    words = _pick(os.path.join(RESOURCES, "zh", "night_market.srt"), "zh", _Every())
    assert words and all(w["first_spelling"] is None for w in words)


@pytest.fixture
def mine(tmp_path, fake_miner, monkeypatch):
    monkeypatch.setattr(anki_miner, "POLL_S", 0.05)
    video = tmp_path / "第01話.mkv"
    video.write_bytes(b"\x1aE\xdf\xa3")                 # the fake never opens it

    def run(words, subtitle=SAMPLE, media=video, **kw):
        return anki_miner.mine_batch(fake_miner.path, "ja", "job-1", str(media), subtitle, words,
                                     fields.from_export(LAPIS_EXPORT), "Surasura", str(tmp_path / "runs" / "job-1"),
                                     "http://127.0.0.1:9", **kw)
    return run


def _sent_lines(episode):
    return [text for _a, _z, text in _srt_lines(episode["subtitle_file"])]


def test_the_word_goes_apart_with_its_own_lines_and_its_card_is_made(mine, fake_miner):
    # why: sent with the episode it is merged into かつお節 and comes back not_found (the live drill's miss); apart,
    # with only its line, Anki Miner meets no other spelling first and makes it — and the outcomes stay in the words'
    # order, which the runner reads them by
    fake_miner.plan(app=APP, features=["word-from-line"], spellings={"鰹節": ["かつお節"]})
    words = _pick(SAMPLE, "ja", {"鰹節", "冷や奴", "醤油"}, used=[FIRST])
    assert [w["word"] for w in words] == ["冷や奴", "鰹節", "醤油"]
    done = mine(words)
    (sent,) = fake_miner.run_files()
    own, apart = sent["episodes"]
    assert [e["run_id"] for e in sent["episodes"]] == ["job-1-1", "job-1-1-s1"], "one call, one start"
    assert [w["word"] for w in own["words"]] == ["冷奴", "醤油"] and own["subtitle_file"] == os.path.abspath(SAMPLE)
    assert [w["word"] for w in apart["words"]] == ["鰹節"] and apart["video_file"] == own["video_file"]
    assert apart["tags"] == own["tags"] and apart["subtitle_offset"] == own["subtitle_offset"]
    assert _sent_lines(apart) == ["冷やした豆腐の上に、削りたての鰹節とねぎをたっぷりのせてください。"]
    assert [(o["word"], o["outcome"]) for o in done["outcomes"]] == [("冷や奴", "made"), ("鰹節", "made"),
                                                                    ("醤油", "made")]


def test_every_word_apart_hands_the_episode_its_lines_only(mine, fake_miner):
    # why: an episode of no words is refused whole (API.md): with every word apart the episode itself takes the copy
    fake_miner.plan(app=APP, features=["word-from-line"], spellings={"鰹節": ["かつお節"]})
    words = _pick(SAMPLE, "ja", {"鰹節"}, used=[FIRST])
    done = mine(words)
    (sent,) = fake_miner.run_files()
    (episode,) = sent["episodes"]
    assert _sent_lines(episode) == ["冷やした豆腐の上に、削りたての鰹節とねぎをたっぷりのせてください。"]
    assert [(o["word"], o["outcome"]) for o in done["outcomes"]] == [("鰹節", "made")]


def test_a_tight_copy_keeps_the_lines_its_expansion_adds():
    # why: the card's sentence and clip are its named line and the lines its expansion adds — a copy without them
    # would cut another card
    words = [{"word": "鰹節", "line_start": 6.5, "line_expansion": [1, 1]}]
    import tempfile
    with tempfile.TemporaryDirectory() as out:
        got = runfile.near_lines(SAMPLE, words, out, tight=True)
        lines = [t for _a, _z, t in _srt_lines(got)]
    assert lines == [FIRST, "冷やした豆腐の上に、削りたての鰹節とねぎをたっぷりのせてください。",
                                "最後に醤油をかけたら完成です。"]


def test_a_tight_copy_keeps_a_zero_length_named_line_and_the_line_tied_at_its_start(tmp_path):
    # why: a cue whose end is its start overlaps nothing, yet it is the card's line, and a cue starting at the same
    # instant is the same moment on screen (a tie at one start) — the copy keeps both and nothing before or after
    path = tmp_path / "tie.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:03,500\nかつお節を用意します。\n\n2\n00:00:06,500 --> 00:00:06,500\n"
                    "削りたての鰹節です。\n\n3\n00:00:06,500 --> 00:00:09,000\nねぎもたっぷりのせてください。\n\n"
                    "4\n00:00:11,000 --> 00:00:13,500\n最後に醤油をかけたら完成です。\n", encoding="utf-8")
    got = runfile.near_lines(str(path), [{"word": "鰹節", "line_start": 6.5}], str(tmp_path / "out"), tight=True)
    assert [t for _a, _z, t in _srt_lines(got)] == ["削りたての鰹節です。", "ねぎもたっぷりのせてください。"]


def test_a_set_phrase_or_a_compounds_part_is_never_handed_apart():
    # why: Anki Miner names a set phrase or a compound by itself, never merged into a word's other spelling — only a
    # plain word's first plain use counts (a phrase use of かつお節 before it is not its first spelling)
    def use(front, phrase=None, inside=False):
        return SimpleNamespace(front=front, phrase=phrase, inside=inside)
    plain, phrase, part = use("鰹節"), use("鰹節", phrase="鰹節を削る"), use("鰹節", inside=True)
    assert pick.first_spelling([use("かつお節"), plain], plain) == "かつお節"
    assert pick.first_spelling([use("かつお節"), phrase], phrase) is None
    assert pick.first_spelling([use("かつお節"), part], part) is None
    assert pick.first_spelling([use("かつお節", phrase="かつお節を削る"), plain], plain) is None


def test_a_tight_copy_holds_no_earlier_line_writing_the_word_or_its_stem(tmp_path):
    # why: the wide copy keeps the first line writing the word and the lines writing its stem before it (Anki Miner's
    # first-met order); handed apart, those are the lines that would put another spelling before its own
    path = tmp_path / "hiyasu.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:03,000\n冷やした麦茶もあります。\n\n2\n00:00:04,000 --> 00:00:06,000\n"
                    "今日は冷奴を作ります。\n\n3\n00:00:06,500 --> 00:00:10,500\n豆腐をよく冷やしたら完成です。\n",
                    encoding="utf-8")
    words = [{"word": "冷やす", "surface": "冷やした", "line_start": 6.5}]
    got = runfile.near_lines(str(path), words, str(tmp_path / "out"), tight=True)
    assert [t for _a, _z, t in _srt_lines(got)] == ["豆腐をよく冷やしたら完成です。"]


def test_the_apart_episode_takes_the_shows_tags_and_the_audio_file(mine, fake_miner, tmp_path):
    # why: its card is the episode's like the others — the show's first-met and sentence tags, and an audiobook's or a
    # podcast's sound file as audio (its clips cut from it), never sent as a video
    fake_miner.plan(app=APP, features=["word-from-line", "audio-episodes"], spellings={"鰹節": ["かつお節"]})
    words = _pick(SAMPLE, "ja", {"鰹節", "醤油"}, used=[FIRST])
    sound = tmp_path / "第01話.mp3"
    sound.write_bytes(b"ID3")
    mine(words, media=sound, show="ごちそうさん", place=(1, 1))
    own, apart = fake_miner.run_files()[0]["episodes"]
    assert apart["tags"] == own["tags"] and len(own["tags"].split()) == 3
    assert apart["audio_file"] == own["audio_file"] == str(sound) and "video_file" not in apart


def test_a_books_reading_is_never_split(mine, fake_miner, tmp_path):
    # why: a book or a text goes as one reading episode, each word by its sentence (no subtitle file to copy): the
    # first spelling only matters to a subtitle's episode
    fake_miner.plan(app=APP, features=["word-from-line", "reading"], spellings={"鰹節": ["かつお節"]})
    words = _pick(SAMPLE, "ja", {"鰹節", "醤油"}, used=[FIRST])
    assert any(w["first_spelling"] for w in words)
    text = tmp_path / "cooking.txt"
    text.write_text("かつお節を用意します。冷やした豆腐の上に、削りたての鰹節とねぎをたっぷりのせてください。"
                    "最後に醤油をかけたら完成です。", encoding="utf-8")
    mine(words, subtitle=None, media=text, reading=str(text))
    (episode,) = fake_miner.run_files()[0]["episodes"]
    assert "reading_file" in episode and len(episode["words"]) == 2


def test_swaps_render_hands_the_word_its_line_apart(tmp_path, monkeypatch):
    # why: Swap's new sentence is rendered by the same Anki Miner from the same file — with the earlier かつお節 in it
    # the word would be merged away there too
    monkeypatch.setattr(anki_miner, "preflight", lambda *a, **k: ({"app": APP, "features": ["render", "word-from-line"]},
                                                                  "p1"))
    sent = []

    def api(path, args, **_kw):
        with open(args[1], encoding="utf-8") as f:
            sent.append(json.load(f))
        return {"ok": True, "runs": [{"run_id": "j7-1", "ok": True, "file": "render-001.json"}]}
    monkeypatch.setattr(anki_miner, "api", api)
    monkeypatch.setattr(anki_miner, "read_result", lambda *a: {"words": []})
    (word,) = _pick(SAMPLE, "ja", {"鰹節"}, used=[FIRST])
    anki_miner.render_line("am.exe", "ja", "j7", str(tmp_path / "ep.mkv"), SAMPLE, [word],
                           fields.from_export(LAPIS_EXPORT), "Surasura", str(tmp_path / "run"))
    assert _sent_lines(sent[0]["episodes"][0]) == ["冷やした豆腐の上に、削りたての鰹節とねぎをたっぷりのせてください。"]
