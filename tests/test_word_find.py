"""The journey's search beyond the page (app/services/word_find.py, J-FIND): the words the learner knows and the
library's sentences, asked through the door's own HTTP as the page asks them.

What a wrong answer would cost: a word the learner knows that finds nothing (the search looked broken), a word found
only by the dictionary's spelling and never by the one studied, a known word that opens on no sentence though the
library holds one, a sentence of a file *Spoilers* keeps back, a search that writes, or one slow enough to be felt.

Real Japanese and Chinese lines (natural sentences written for these tests), a real token store as the indexer leaves
it, and the real known-words samples of Test Resources for the speed row.
"""
import http.client
import json
import os
import shutil
import time

import pytest

from app import door, sentence_corpus
from app.services import journey_door, word_find

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Test Resources")

LIB = {"ja": {"第1話.txt": ["彼女は毎朝パンを食べた。", "見ると、彼女の四肢は台座に固定されていた。", "ツェダカの鍛冶職人を引き抜け。"],
              "第2話.txt": ["古い台座の上に石像が立っている。", "土の塊を手に取って眺めた。", "パンを食べながら本を読む。"]},
       "zh": {"第1集.txt": ["我每天早上都喝咖啡。", "他打开窗户看外面的风景。"], "第2集.txt": ["这里的风景真的很漂亮。"]}}
KNOWN = {"ja": ["食べる", "塊", "本", "台座"], "zh": ["风景", "咖啡"]}


@pytest.fixture(autouse=True)
def _fresh():
    word_find._KNOWN[0] = None
    yield
    word_find._KNOWN[0] = None
    door.stop()


def _known_file(language):
    folder = os.path.join(os.environ["SURASURA_TEST_ROOT"], "User Files", language)
    os.makedirs(folder, exist_ok=True)
    return os.path.join(folder, "KnownWord.json")


def _write_known(language, words):
    with open(_known_file(language), "w", encoding="utf-8") as f:
        json.dump({"words": [{"dictForm": w, "knownStatus": "KNOWN"} for w in words]}, f, ensure_ascii=False)


def _library(language, files=None, known=None):
    now = os.path.join(os.environ["SURASURA_TEST_ROOT"], "data", language, "HighPriority", "夜明けの旅団")
    os.makedirs(now, exist_ok=True)
    for name, lines in (LIB[language] if files is None else files).items():
        with open(os.path.join(now, name), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    _write_known(language, KNOWN[language] if known is None else known)
    sentence_corpus.build(language, os.path.join(os.environ["SURASURA_TEST_ROOT"], f"c-{language}.zip"),
                          progress=lambda message: None)


@pytest.fixture
def opened(tmp_path):
    app = journey_door.App(language=lambda: "ja")
    return door.start(journey_door.routes(app), str(tmp_path / "results"))


def _post(d, route, **body):
    conn = http.client.HTTPConnection("127.0.0.1", d.port, timeout=30)
    conn.request("POST", f"/v1/{route}", body=json.dumps(dict(body, token=d.token), ensure_ascii=False).encode("utf-8"),
                 headers={"Host": f"127.0.0.1:{d.port}", "Content-Type": "text/plain", "Origin": "null"})
    out = json.loads(conn.getresponse().read().decode("utf-8"))
    conn.close()
    return out


@pytest.mark.parametrize("query", ["食べる", "たべる", "タベル", "食べた", "ﾀﾍﾞ"])
def test_a_known_word_is_found_by_its_spelling_its_kana_and_a_form_of_it(opened, query):
    _library("ja")
    got = _post(opened, "find/words", lang="ja", q=query)
    assert got["ok"] and got["words"][0]["w"] == "食べる" and got["words"][0]["r"] == "たべる", got
    lines = _post(opened, "find/lines", lang="ja", key=got["words"][0]["key"], w="食べる")
    assert {n["t"] for n in lines["lines"]} == {"彼女は毎朝パンを食べた。", "パンを食べながら本を読む。"} and lines["known"]
    assert all(n["t"][n["a"]:n["b"]].startswith("食べ") for n in lines["lines"])     # the word lit in each
    assert all(n["s"] for n in lines["lines"])                                 # and where it is from, as the journey names it


def test_a_word_studied_in_another_spelling_shows_as_studied_and_opens_its_sentence(opened):
    # the token store keys 塊 as the dictionary's 固まり: the learner's own spelling is what shows
    _library("ja")
    word = _post(opened, "find/words", lang="ja", q="塊")["words"][0]
    assert word["w"] == "塊" and word["key"][0] == "固まり"
    lines = _post(opened, "find/lines", lang="ja", key=word["key"], w=word["w"])["lines"]
    assert [n["t"] for n in lines] == ["土の塊を手に取って眺めた。"] and lines[0]["t"][lines[0]["a"]:lines[0]["b"]] == "塊"


def test_chinese_known_words_and_their_sentences_and_a_traditional_query(opened):
    _library("zh")
    for query in ("风景", "風景"):
        word = _post(opened, "find/words", lang="zh", q=query)["words"][0]
        assert word["w"] == "风景", query
    lines = _post(opened, "find/lines", lang="zh", key=word["key"], w="风景")
    assert {n["t"] for n in lines["lines"]} == {"他打开窗户看外面的风景。", "这里的风景真的很漂亮。"} and lines["known"]


@pytest.mark.parametrize("query,line", [("引き抜い", "ツェダカの鍛冶職人を引き抜け。"),          # a form, not known
                                        ("台座に固定", "見ると、彼女の四肢は台座に固定されていた。")])   # words in a row
def test_a_searched_text_finds_the_librarys_sentences_holding_it(opened, query, line):
    _library("ja")
    assert line in [n["t"] for n in _post(opened, "find/lines", lang="ja", q=query)["lines"]]


def test_exact_comes_first_and_the_rest_are_counted(opened):
    _library("ja", known=["本", "日本", "本当", "本棚", "見本"])
    got = _post(opened, "find/words", lang="ja", q="本")
    assert [w["w"] for w in got["words"]][:3] == ["本", "本当", "本棚"] and got["total"] == len(got["words"]) >= 4
    _library("ja", known=["京都", "今日"])         # its own reading before one that only starts so, whatever their order
    assert [w["w"] for w in _post(opened, "find/words", lang="ja", q="きょう")["words"]] == ["今日", "京都"]


def test_a_word_marked_known_since_is_found_at_the_next_search(opened):
    _library("ja", known=["本"])
    assert not _post(opened, "find/words", lang="ja", q="台座")["words"]
    time.sleep(0.02)
    _write_known("ja", ["本", "台座"])
    assert [w["w"] for w in _post(opened, "find/words", lang="ja", q="台座")["words"]] == ["台座"]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_nothing_known_and_no_library_answer_empty_never_an_error(opened, language):
    for route in ("find/words", "find/lines"):
        got = _post(opened, route, lang=language, q="台座" if language == "ja" else "风景")
        assert got["ok"] and not got.get("words") and not got.get("lines"), (route, got)
    if language == "ja":                    # letters the tokenizer makes nothing of
        assert _post(opened, "find/lines", lang="ja", q="……")["ok"]


def test_a_known_word_the_library_never_says_answers_no_sentence(opened):
    _library("ja", known=["図書館"])
    word = _post(opened, "find/words", lang="ja", q="図書館")["words"][0]
    got = _post(opened, "find/lines", lang="ja", key=word["key"], w=word["w"])
    assert got["ok"] and got["lines"] == [] and got["known"]


def test_what_the_page_cant_have_sent_is_refused(opened):
    for body in ({"q": "本"}, {"lang": "en", "q": "本"}, {"lang": "ja"}, {"lang": "ja", "q": "　 "}, {"lang": "ja", "q": ["本"]},
                 {"lang": "ja", "q": "本" * 65}):
        for route in ("find/words", "find/lines"):
            assert _post(opened, route, **body)["kind"] == "refused", (route, body)
    for key in ([], ["本"], ["", ""], ["本", 3], "本"):
        assert _post(opened, "find/lines", lang="ja", key=key, w="本")["kind"] == "refused", key


def test_the_word_is_lit_where_the_page_counts_it(opened):
    # 𠮷 is one character here and two in the page: the light would fall a character early
    line = "𠮷野家で朝ごはんを食べた。"
    _library("ja", files={"第1話.txt": [line]})
    got = _post(opened, "find/lines", lang="ja", key=_post(opened, "find/words", lang="ja", q="食べる")["words"][0]["key"],
                w="食べる")["lines"][0]
    assert line.encode("utf-16-le")[2 * got["a"]:2 * got["b"]].decode("utf-16-le").startswith("食べ"), got


def test_the_picker_is_asked_by_the_reading_the_library_uses(opened, monkeypatch):
    # its list and its counts hold a word with its reading: asked without one, a listed word finds no sentence
    from app.connect import sentences
    asked = []
    monkeypatch.setattr(sentences, "choose", lambda language, keys, **kw: asked.append(keys[0]) or {})
    _library("ja", known=[])
    for body in ({"q": "引き抜い"}, {"key": ["引き抜く", ""], "w": "引き抜く"}, {"q": "かのじょ"}):
        _post(opened, "find/lines", lang="ja", **body)
    assert asked[:2] == [("引き抜く", "ヒキヌク")] * 2 and asked[2] == ("彼女", "カノジョ"), asked


def test_the_lines_are_the_one_pickers(opened, monkeypatch):
    # PRIOR ART: no second ranking or search of sentences — Spoilers, the length range and the order are `choose`'s
    from app.connect import sentences
    asked = []
    monkeypatch.setattr(sentences, "choose", lambda language, keys, **kw: asked.append((language, keys)) or {})
    _library("ja")
    _post(opened, "find/lines", lang="ja", key=["本", "ホン"], w="本")
    assert asked == [("ja", [("本", "ホン")])]


@pytest.mark.parametrize("language,sample,query", [("ja", "KnownWord.json", "たべ"), ("zh", "KnownWords.json", "风")])
def test_a_search_of_the_known_words_is_quick_once_they_are_read(opened, language, sample, query):
    shutil.copy(os.path.join(RES, language, sample), _known_file(language))
    _post(opened, "find/words", lang=language, q=query)                      # the first reads and folds them
    best = min(_timed(lambda: _post(opened, "find/words", lang=language, q=query)) for _ in range(5))
    assert best < 0.15, best


def _timed(fn):
    t = time.perf_counter()
    fn()
    return time.perf_counter() - t
