"""#808: the journey's "On your card" is the sentence the word's Anki card holds, never just the word's first line.

The known-words sync keeps each waiting card's sentence in the backlog (`anki_sync._backlog_entry`: a kana card's raw
`sentence`, every other card's `line`, BACKLOG_VERSION 5); the render reads the backlog once
(`static_html_generator.anki_backlog_keys(saved=)`, `journey_render.card_sentences`) and gives a carded word an 11th
field, the number of its line the card holds (`journey_render.card_line`, Swap's own `same_line` rule). No match: no
11th field, and the page marks the first line *Surasura's pick* (PROVISIONAL). Real lines from the bundled samples,
Japanese and Chinese.

What a wrong answer costs a learner: a page that says the first line is on their card when the card holds another —
so ⇄ "swaps" to the sentence the card already has, or they study the page's line thinking it is the card's."""
import gzip
import json
import os

import pytest

from app import anki_sync
from app import journey_render as jr
from app import static_html_generator as gen

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(REPO, "tests", "Test Resources")
SAMPLE = {"ja": "placed_episode.srt", "zh": "night_market.srt"}
WORD = {"ja": ("授業", "ジュギョウ"), "zh": ("夜市", "")}
OTHER = {"ja": ("文化祭", "ブンカサイ"), "zh": ("频道", "")}


def _lines(language):
    with open(os.path.join(RES, language, SAMPLE[language]), encoding="utf-8-sig") as f:
        return [l for l in f.read().splitlines() if l.strip() and not l[0].isdigit() and "-->" not in l]


def _row(language, word, reading, lines):
    row = {"Sequence": 1, "Source File": "ep01.srt", "Word": word, "Orth": word, "Forms": word, "Reading": reading,
           "Kana": "", "Occurrences (Global)": 6.0, "Occurrences (File)": 2.0, "Count (High)": 3.0,
           "Count (Low)": 1.0, "Modality": "", "Score": 40.0}
    for n, text in enumerate(lines, 1):
        row[f"Context {n}"] = text
        row[f"Src {n}"] = "Show/ep01.srt"
    return row


class _NoPitch:
    def of(self, word, reading="", pinyin=""):
        return None


def _words(out):
    return {w[0]: w for chunk in out.chunks for w in json.loads(gzip.decompress(chunk).decode("utf-8"))["w"]}


def _build(language, rows, saved, keys):
    cards = jr.card_sentences(saved, language)
    return _words(jr.build(language, rows, [{"File": "ep01.srt", "Total Words": 400, "Known Count": 360}],
                           settings={}, backlog=keys, cards=cards, pitch=_NoPitch()))


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_on_your_card_is_the_line_the_card_holds_not_the_first(language):
    # the card holds the word's SECOND line (as Anki keeps it: the word bold, with markup): field 11 says 1
    lines = _lines(language)
    word, reading = WORD[language]
    mine = [l for l in lines if word in l][:1] + [l for l in lines if word not in l][:2]
    held = mine[1].replace(mine[1][:2], f"<b>{mine[1][:2]}</b>", 1) + "&nbsp;"
    rows = [_row(language, word, reading, mine)]
    saved = {"notes": {"1": {"word": word, "keys": [word], "line": held}}}
    w = _build(language, rows, saved, [word])[word]
    assert w[6] & 8 and len(w) == 11 and w[10] == 1, w


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_card_none_of_whose_lines_is_shown_and_a_word_with_no_card_have_no_card_line(language):
    # the card's sentence is from elsewhere: no 11th field (the page: Surasura's pick on the first line); a word
    # with no card never has one, even when its line is some card's sentence
    lines = _lines(language)
    (word, reading), (other, oreading) = WORD[language], OTHER[language]
    rows = [_row(language, word, reading, lines[:3]), _row(language, other, oreading, lines[:3])]
    elsewhere = "これはどのエピソードにもない文です。" if language == "ja" else "这句话不在任何一集里。"
    # the other word's spelling keys a card whose sentence is its first line, but the report labels no card to it
    saved = {"notes": {"1": {"word": word, "keys": [word], "line": elsewhere},
                       "2": {"word": other, "keys": [other], "line": lines[0]}}}
    words = _build(language, rows, saved, [word])
    assert words[word][6] & 8 and len(words[word]) == 10
    assert not words[other][6] & 8 and len(words[other]) == 10


def test_a_kana_cards_raw_sentence_and_its_hiragana_fold_find_the_line():
    # a kana card keeps its raw sentence (`sentence`, the ✓ chip's) and is the katakana row's through the fold
    lines = ["ごめん、ぼーっとしてて気がつかなかった。", "するりと抜けていった。", "文化祭まで、あと三日しかないよ。"]
    rows = [_row("ja", "スルリ", "スルリ", lines)]
    saved = {"notes": {"7": {"word": "するり", "keys": ["するり"], "sentence": "<b>するり</b>と抜けていった"}}}
    w = _build("ja", rows, saved, ["するり"])["スルリ"]
    assert len(w) == 11 and w[10] == 1, w


def test_a_chinese_card_in_traditional_finds_its_line_in_a_simplified_list():
    # the report's script (zh_script "s"): the card's key and its sentence read in it, as the keys already are
    saved = {"notes": {"1": {"word": "頻道", "keys": ["頻道"], "line": "大家好，歡迎回到我的頻道。"}}}
    cards = jr.card_sentences(saved, "zh", "s")
    assert cards == {"频道": {"大家好欢迎回到我的频道"}}             # normalised once, as Swap compares lines
    rows = [_row("zh", "频道", "", ["今天我们要去台北的夜市吃东西。", "大家好，欢迎回到我的频道。"])]
    out = jr.build("zh", rows, [], settings={}, backlog=["频道"], cards=cards, pitch=_NoPitch())
    assert _words(out)["频道"][10] == 1


def test_card_sentences_take_the_line_then_the_kana_sentence_and_skip_empty_or_broken_entries():
    saved = {"notes": {"1": {"word": "授業", "keys": ["授業"], "line": "二時間目の授業、ちゃんと聞いてた？"},
                       "2": {"word": "まく", "keys": ["まく"], "sentence": "水を<b>まく</b>"},
                       "3": {"word": "準備", "keys": ["準備"], "line": "   "},
                       "4": {"word": "冒険", "keys": ["冒険"]},
                       "5": "not an entry"}}
    # normalised once, as Swap compares lines (markup and punctuation out); each card's sentence a key holds kept once
    assert jr.card_sentences(saved, "ja") == {"授業": {"二時間目の授業ちゃんと聞いてた"}, "まく": {"水をまく"}}
    twice = {"notes": {"1": {"keys": ["授業", "授業"], "line": "授業だ。"}, "2": {"keys": ["授業"], "line": "授業だ！"}}}
    assert jr.card_sentences(twice, "ja") == {"授業": {"授業だ"}}
    assert jr.card_sentences({}, "ja") == {} and jr.card_sentences({"notes": []}, "ja") == {}
    assert jr.card_line({"Word": "授業"}, [("授業",)], {}, "ja") is None


def test_a_form_another_row_owns_never_gives_this_row_that_rows_card_line():
    # 生きる's card (its own key 生き, a Form of 生きる that the row 生き owns) is 生き's, as `in_anki` reads it: its
    # sentence is never 生きる's "On your card", even when that sentence is one of 生きる's lines
    rows = [{"Word": "生きる", "Reading": "イキル", "Forms": "生き|生きて"}, {"Word": "生き", "Reading": "イキ"}]
    owners = jr.anki_owners(rows, "ja")
    cards = {"生き": {"生きのいい魚だ"}, "生きる": {"毎日を大切に生きていく"}}
    lines = [("生きのいい魚だ",), ("毎日を大切に生きていく。",)]
    assert jr.card_line(rows[0], lines, cards, "ja", owners) == 1      # its own card's line, never 生き's
    assert jr.card_line(rows[1], lines, cards, "ja", owners) == 0
    assert jr.card_line(rows[0], lines, {"生き": {"生きのいい魚だ"}}, "ja", owners) is None


def test_the_backlog_keeps_every_cards_sentence_once_and_its_version_reads_every_note_again():
    # a kanji card keeps its sentence as text (`line`); a kana card keeps only its raw one (`sentence`): one copy each
    def note(word, sentence):
        return {"noteId": 1, "fields": {"Expression": {"value": word, "order": 0},
                                        "Sentence": {"value": sentence, "order": 1}}}
    kanji = anki_sync._backlog_entry(note("手伝う", "準備を<b>手伝う</b>。"), ["Expression"], "ja")
    kana = anki_sync._backlog_entry(note("てつだう", "準備を<b>てつだう</b>。"), ["Expression"], "ja")
    zh = anki_sync._backlog_entry(note("学习", "我们一起<b>学习</b>。"), ["Expression"], "zh")
    assert kanji["line"] == "準備を手伝う。" and "sentence" not in kanji
    assert kana["sentence"] == "準備を<b>てつだう</b>。" and "line" not in kana
    assert zh["line"] == "我们一起学习。"
    assert "line" not in anki_sync._backlog_entry(note("手伝う", "  "), ["Expression"], "ja")
    assert anki_sync.BACKLOG_VERSION == 5, "a backlog saved before is read again once, every card's sentence in"


def test_the_render_hands_the_backlog_it_read_to_the_keys_never_a_second_read(monkeypatch):
    # one parse of anki_backlog.json a render: the keys read the backlog handed to them
    saved = {"notes": {"1": {"word": "授業", "keys": ["授業"], "line": "二時間目の授業、ちゃんと聞いてた？"}}}

    def no_read(_language):
        raise AssertionError("the backlog was read again")
    monkeypatch.setattr(anki_sync, "load_backlog", no_read)
    assert anki_sync.backlog_keys("ja", saved) == {"授業"}
    assert gen.anki_backlog_keys("zh", {}, None, saved={"notes": {"1": {"word": "夜市", "keys": ["夜市"]}}}) == ["夜市"]



@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_card_whose_sentence_holds_its_lines_neighbour_finds_the_line_inside_it(language):
    # Swap's rule: one inside the other — a card cut with the line before it still holds the word's line
    lines = _lines(language)
    word, reading = WORD[language]
    saved = {"notes": {"1": {"word": word, "keys": [word], "line": lines[0] + lines[1]}}}
    cards = jr.card_sentences(saved, language)
    assert jr.card_line({"Word": word, "Reading": reading}, [(lines[2],), (lines[1],)], cards, language) == 1


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_render_gives_a_carded_word_the_line_its_card_holds(tmp_path, language):
    # the whole render: the backlog read once, its cards' sentences matched — the word's second line is its card's
    from unittest.mock import patch
    from tests.test_journey_render_shape import _rows, _stats
    rows = _rows(language, 3)
    row = next(r for r in rows if r.get("Context 2"))
    word = row["Word"]
    saved = {"notes": {"1": {"word": word, "keys": [word], "line": row["Context 2"]}}}
    with patch.object(gen, "RESULTS_DIR", str(tmp_path)), \
            patch.object(gen, "PRIORITY_CSV", os.path.join(str(tmp_path), "priority_learning_list.csv")), \
            patch.object(gen, "anki_backlog_keys", return_value=[word]), \
            patch.object(anki_sync, "load_backlog", return_value=saved):
        out = jr.render(language, rows=rows, priority=rows, stats=_stats(3), settings={})
    w = _words(out)[word]
    assert w[6] & 8 and len(w) == 11 and w[9][w[10]][0] == row["Context 2"], w
