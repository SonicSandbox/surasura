"""SWAP-FIX: a swapped word gets its new sentence. A swap from Anki's ⇄ or the journey's ⇄ carries the card's word as
written and no reading (塊, フリをする); Swap asked the picker by it, and no row of the list nor any file's counts holds
that key (the token store keys 固まり|カタマリ), so the swap waited forever with "can't be read now". And since level 2
every plan a Generate writes is format 5, which `plan_engine.candidates` refuses: `why_none`, `list_word` and
`files_saying` read no list at all.

What each test holds still, on the plan and table a real Generate writes (format 5), Japanese and Chinese:
- **one key:** `sentences.swap_key` turns the card's word into the token key — the list's row, the word as the old
  card's sentence reads it, the word read alone, a set phrase — and the picker finds the library's other line by it,
  known or not (a known word is no row of the list: the library search);
- **the list read again at format 5:** `why_none` says NOT_LISTED for a word nowhere (never "can't be read now"),
  `list_word` places a card's spelling on the list, `files_saying` counts a row's files;
- **NONE_NOW only for a real read failure:** no plan or table at all.

What a wrong answer costs: a swap that never gets its sentence, and a reason that sends the learner to Generate again
for nothing. Real Japanese and Chinese lines; the library, the plan and the table are a real Generate's.
"""
import json
import os

import pytest

from app import analyzer, plan_engine, sentence_corpus as sc
from app.connect import sentences
from tests import services_helpers as h
from tests.test_sentence_table import _generate_at

# Japanese: the old cards' lines (episode 1) and the library's other lines of each word (episode 2)
JA_OLD = {"塊": "大きな塊を見つけたんだ。", "やたら": "彼はやたらと元気だった。",
          "就職する": "来年、東京の会社に就職するつもりだ。", "フリをする": "知らないフリをするのはやめて。",
          "そのうえ": "そのうえ雨まで降ってきた。", "侍女": "王女に仕える侍女が部屋に入ってきた。"}
JA_OTHER = ["氷の塊が川をゆっくり流れていった。", "机の上に粘土の塊が置いてあった。", "最近やたら眠いんだよね。",
            "兄は去年、銀行に就職した。", "聞こえないふりをしていた。", "そのうえ、財布までなくしてしまった。",
            "侍女は静かにお茶を運んだ。", "子供がボールを壁に投げ付けた。", "怒った彼は皿を床に投げ付けた。"]
JA_KEYS = {"塊": ("固まり", "カタマリ"), "やたら": ("矢鱈", "ヤタラ"), "就職する": ("就職", "シュウショク"),
           "フリをする": ("振りを為る", "フリヲスル"), "そのうえ": ("其の上", "ソノウエ"), "侍女": ("侍女", "ジジョ")}
# His case (FINDINGS): these words are known, so they are no rows of the list
JA_KNOWN = ["固まり", "矢鱈", "就職", "振り", "上", "侍女"]

ZH_OLD = {"认真地": "他每天都认真地学习中文。"}
ZH_OTHER = ["她认真地听老师讲课。", "我们要认真对待这个问题。", "晚上我们去夜市吃小吃。", "夜市里人很多，很热闹。"]


def _generated(lang, old, other, known=()):
    """A real library (episode 1: the old cards' lines; episode 2: the other lines), the learner's known words, then a
    real Generate at level 2 — its plan is format 5, its sentence table beside it — and the token store indexed."""
    folder = os.path.join(h.root(), "data", lang, "HighPriority")
    os.makedirs(folder, exist_ok=True)
    name = "第01話.txt" if lang == "ja" else "第01集.txt"
    with open(os.path.join(folder, name), "w", encoding="utf-8") as f:
        f.write("\n".join(old) + "\n")
    with open(os.path.join(folder, name.replace("01", "02")), "w", encoding="utf-8") as f:
        f.write("\n".join(other) + "\n")
    user_files = os.path.join(h.root(), "User Files", lang)
    os.makedirs(user_files, exist_ok=True)
    with open(os.path.join(user_files, "KnownWord.json"), "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": w, "knownStatus": "KNOWN"} for w in known]}, f, ensure_ascii=False)
    os.makedirs(os.path.join(h.root(), "results"), exist_ok=True)
    h.write_settings({"target_language": lang, "anki_connect_url": "http://127.0.0.1:9"})
    _generate_at(lang, 2)
    sc.build(lang, os.path.join(h.root(), "corpus.zip"), progress=lambda message: None)
    path = os.path.join(h.root(), "results", analyzer.PLAN_FILE)
    assert plan_engine.candidates(path, lang) is None       # format 5: no candidate tables (the plan Generate writes)
    return path


def _other_line(lang, key, old):
    runs = sentences.phrase_runs(lang, [key])
    got = sentences.choose(lang, [key], dial=sentences.BEST, never={key: {old}}, **({"runs": runs} if runs else {}))
    return [c.text for c in got.get(key) or ()]


@pytest.fixture(autouse=True)
def _a_run():
    analyzer.SANITIZE_JA = True             # as analyzer.main sets it (conftest restores the global)


def test_his_known_words_swapped_from_anki_each_get_the_librarys_other_line(monkeypatch):
    # Why: the 8 words of Sonic's *Needs you* sheet — known, so no rows of the list — never got a line: the swap asked
    # by the card's spelling with no reading. Each now resolves to the token key (by its old line, read alone, or as a
    # set phrase) and the library search gives its other line, never the old card's.
    monkeypatch.delenv("SURASURA_SENTENCE_TABLE", raising=False)
    _generated("ja", list(JA_OLD.values()), JA_OTHER, known=JA_KNOWN)
    for word, old in JA_OLD.items():
        key = sentences.swap_key("ja", word, "", [old])
        assert key == JA_KEYS[word], word
        lines = _other_line("ja", key, old)
        assert lines and not any(sentences.same_line(t, {old}) for t in lines), (word, lines)
    # a word in kana alone is read by its line, never the tagger's guess alone; with no line that places it: as it is
    assert sentences.swap_key("ja", "やたら", "", []) == ("やたら", "")
    # a word read alone: 就職する is 就職 with no line at all
    assert sentences.swap_key("ja", "就職する", "", []) == JA_KEYS["就職する"]
    # a phrase read alone is the set phrase it is
    assert sentences.swap_key("ja", "フリをする", "", []) == JA_KEYS["フリをする"]
    # the ask a swap already resolved resolves to itself (a waiting swap is asked again after each Generate)
    for word, key in JA_KEYS.items():
        assert sentences.swap_key("ja", key[0], "", [JA_OLD[word]]) == key, word
    # a key with a reading (Connect's own, a *Bad card*'s) is kept as it is
    assert sentences.swap_key("ja", "固まり", "カタマリ", []) == ("固まり", "カタマリ")


def test_on_a_format_5_plan_the_reasons_read_the_list_again(monkeypatch):
    # Why: `why_none` read the list only from a format 3/4 plan, so every word got NONE_NOW ("your next Generate reads
    # them again"); `list_word` and `files_saying` never worked. At format 5 they read the sentence table's rows.
    monkeypatch.delenv("SURASURA_SENTENCE_TABLE", raising=False)
    _generated("ja", list(JA_OLD.values()), JA_OTHER)
    # a word no library line says and no row holds: not listed (a phrase, another spelling)
    assert sentences.why_none("ja", ("何時にも増して", ""), [JA_OLD["塊"]]) == sentences.NOT_LISTED
    # a listed word whose only other line is the old card's: one line
    assert sentences.why_none("ja", JA_KEYS["侍女"], ["王女に仕える侍女が部屋に入ってきた。", "侍女は静かにお茶を運んだ。"]) \
        == sentences.ONE_LINE
    # the card's spelling placed on the list's word (投げつける is 投げ付ける)
    assert sentences.list_word("ja", "投げつける") == "投げ付ける"
    # an unknown word is a row: the swap's key is the list's, and the score gives its other line
    key = sentences.swap_key("ja", "塊", "", [JA_OLD["塊"]])
    assert key == JA_KEYS["塊"] and sentences._on_list("ja", sentences._list_rows("ja"), key)
    assert _other_line("ja", key, JA_OLD["塊"])
    # each row's files other than the line's own: 塊 is said in both episodes
    said = sentences.files_saying("ja", [(key[0], key[1], JA_OLD["塊"]), ("何時にも増して", "", None)])
    assert said == {key: 1}


def test_with_no_plan_or_table_the_reason_is_none_now_and_nothing_raises(monkeypatch):
    # Why: NONE_NOW is for a real read failure only — no Generate yet: the list can't be read, never "not listed"
    monkeypatch.delenv("SURASURA_SENTENCE_TABLE", raising=False)
    os.makedirs(os.path.join(h.root(), "results"), exist_ok=True)
    h.write_settings({"target_language": "ja", "anki_connect_url": "http://127.0.0.1:9"})
    assert sentences._list_rows("ja") is None
    assert sentences.why_none("ja", ("フリをする", ""), []) == sentences.NONE_NOW
    assert sentences.files_saying("ja", [("固まり", "カタマリ", "")]) == {}
    assert sentences.swap_key("ja", "塊", "", [JA_OLD["塊"]]) == JA_KEYS["塊"]   # the line still reads it


@pytest.mark.parametrize("known", [(), ("认真",)], ids=["listed", "known"])
def test_a_chinese_card_word_is_read_as_the_lists_word_and_found_known_or_not(monkeypatch, known):
    # Why: 认真地 (Anki Miner's card word) is the list's 认真, read alone (的 / 地 off); Chinese keys carry no reading, so
    # a word with none is still found — on the list (the score) or known (the library search)
    monkeypatch.delenv("SURASURA_SENTENCE_TABLE", raising=False)
    _generated("zh", list(ZH_OLD.values()), ZH_OTHER, known=known)
    old = ZH_OLD["认真地"]
    key = sentences.swap_key("zh", "认真地", "", [old])
    assert key == ("认真", "")
    lines = _other_line("zh", key, old)
    assert lines and not any(sentences.same_line(t, {old}) for t in lines)
    assert _other_line("zh", ("夜市", ""), "")              # a word with no reading: found
    assert sentences.why_none("zh", ("火车站", ""), [old]) == sentences.NOT_LISTED
    assert sentences.swap_key("zh", "夜市", "", []) == ("夜市", "")


def test_a_lemma_listed_twice_is_read_by_its_old_line_and_a_key_with_its_reading_is_kept(monkeypatch):
    # Why: a lemma on two rows of the list (方: ほう and かた) is read by the card's old sentence, never the first row's
    # reading; a key that already carries its reading (Connect's own, a *Bad card*'s) is never re-read by the list;
    # a word asked with no reading is on the list by its lemma (why_none's NONE_NOW, never NOT_LISTED)
    rows = {("方", "ホウ"): 3, ("方", "カタ"): 9, ("投げ付ける", "ナゲツケル"): 12}
    monkeypatch.setattr(sentences, "_list_rows", lambda language: rows)
    assert sentences.swap_key("ja", "方", "", ["この方はどなたですか。"]) == ("方", "カタ")
    assert sentences.swap_key("ja", "投げ付ける", "なげつける", []) == ("投げ付ける", "なげつける")
    assert sentences._on_list("ja", rows, ("投げ付ける", ""))
    assert not sentences._on_list("ja", rows, ("固まり", ""))
