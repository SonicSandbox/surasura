"""Words whose pieces don't give their meaning (どうして, ようこそ, すみません, 二度と), a person word with its plural in kanji
(俺達, 彼等, 奴等), and a fansub's Chinese lines in a Japanese file (ENGINE_REVISION 77)."""
import pytest

from app import analyzer, cues

ZH = ("你们不想确认下吗", "让你们久等了 外卖到了", "虽然近在身旁 却觉得远在天边", "兰花")
JA = ("確かめたくないの", "お待たせしました", "近くにいるのに", "蘭の花")


@pytest.fixture(scope="module")
def words():
    tagger, joins = analyzer.Tagger(), analyzer.affix_joins()
    return lambda text: [analyzer.word_lemma(w) for w in analyzer.join_affixes(tagger(text), joins, library=False)]


@pytest.mark.parametrize("text, word", [
    ("どうしてここにいるの？", "どうして"), ("どうしてですか？", "どうして"), ("どうして？", "どうして"), ("どうしてか分からない", "どうして"),
    ("どうして来なかったの？", "どうして"), ("どうしてもっと早く言わないの", "どうして"), ("ようこそ、日本へ。", "ようこそ"),
    ("我が家へようこそ。", "ようこそ"), ("すみません、道を教えてください。", "すみません"), ("遅れてすみません。", "すみません"),
    ("すいません、通してください。", "すみません"), ("昨日はすみませんでした。", "すみません"), ("本当にすみませんでした。", "すみません"),
    ("もう二度と行かない。", "二度と"), ("２度と来るな！", "二度と"), ("二度とごめんだ。", "二度と"),
])
def test_a_word_whose_pieces_are_not_said_there_is_one_word(words, text, word):
    found = words(text)
    assert word in found
    assert not {"どう", "為る", "済む"} & set(found) or "為る" in found and "する" in text


@pytest.mark.parametrize("text, pieces", [
    ("どうしていいか分からない。", ("どう", "為る")), ("あの人はどうしているかな。", ("どう", "為る")), ("どうしてほしいの？", ("どう", "為る")),
    ("どうしてくれるんだ。", ("どう", "為る")), ("今までどうしてきたの。", ("どう", "為る")), ("最近どうしてた？", ("どう", "為る")),
    ("どうしても行きたい。", ("どう", "為る")), ("どうしてもって言うなら。", ("どう", "為る")), ("どう して", ("どう", "為る")),
    ("それでは気がすみません。", ("済む",)), ("ただではすみませんよ。", ("済む",)), ("まだすみませんか。", ("済む",)),
    ("支払いは済みません。", ("済む",)), ("どうもすみません。", ("済む",)), ("二度と三度では違う。", ("度",)), ("一度と二度と", ("度",)),
    ("二度とも負けた。", ("度",)), ("彼は二度と言った。", ("度",)),
])
def test_where_the_pieces_can_be_meant_they_stay(words, text, pieces):
    found = words(text)
    assert set(pieces) <= set(found)
    assert not {"どうして", "すみません", "二度と"} & set(found)


@pytest.mark.parametrize("text, person", [("俺達は行く。", "俺"), ("彼等を呼べ。", "彼"), ("奴等は敵だ。", "奴"), ("僕等の町だ。", "僕")])
def test_a_plural_in_kanji_counts_its_person_word_as_kana_does(text, person):
    for spelled in (text, text.replace("達", "たち").replace("等", "ら")):
        (sentence, tokens), = analyzer.JapaneseTokenizer().tokenize_sentences(spelled)
        i = [t[0] for t in tokens].index(person)
        assert i not in analyzer.unoffered(sentence, tokens)


@pytest.mark.parametrize("text, word", [("猫等を飼う。", "猫"), ("俺人を待つ。", "俺")])
def test_a_one_kanji_word_glued_to_anything_else_is_still_a_piece(text, word):
    (sentence, tokens), = analyzer.JapaneseTokenizer().tokenize_sentences(text)
    assert [t[0] for t in tokens].index(word) in analyzer.unoffered(sentence, tokens)


def _file(tmp_path, ext, captions):
    path = tmp_path / f"episode{ext}"
    if ext == ".srt":
        text = "\r\n\r\n".join(f"{i}\r\n00:00:{i:02d},000 --> 00:00:{i:02d},900\r\n" + "\r\n".join(rows)
                               for i, rows in enumerate(captions, 1))
    elif ext == ".ass":
        text = ("[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
                + "\n".join(f"Dialogue: 0,0:00:{i:02d}.00,0:00:{i:02d}.90,Default,,0,0,0,," + "\\N".join(rows)
                            for i, rows in enumerate(captions, 1)))
    else:
        text = "\n".join(row for rows in captions for row in rows)
    path.write_bytes(text.encode("utf-8"))
    return str(path)


@pytest.mark.parametrize("ext", [".srt", ".ass", ".txt"])
def test_chinese_lines_in_a_japanese_file_are_skipped_and_kanji_only_japanese_stays(tmp_path, ext):
    kept = [("東京都知事",), ("緊急事態発生",), ("題名",)]
    text = analyzer.extract_text(_file(tmp_path, ext, kept + list(zip(JA, ZH)) + [(zh,) for zh in ZH]), "ja")
    assert all(line in text for line in JA + ("東京都知事", "緊急事態発生", "題名"))
    assert not analyzer._chinese_only().search(text)


@pytest.mark.parametrize("ext", [".srt", ".ass", ".txt"])
def test_japanese_typed_with_a_chinese_font_stays(tmp_path, ext):
    """One character only Chinese uses is no proof (查 for 査, 濑 for 瀬), nor are two Chinese lines a Chinese file."""
    lines = ("緊急調查", "岩濑君", "行くぞ", ZH[0], ZH[1])
    text = analyzer.extract_text(_file(tmp_path, ext, [(line,) for line in lines]), "ja")
    assert all(line in text for line in lines)


def test_a_chinese_library_reads_every_line(tmp_path):
    path = _file(tmp_path, ".srt", [(zh,) for zh in ZH])
    assert all(zh in analyzer.extract_text(path, "zh") for zh in ZH)


@pytest.mark.parametrize("ext", [".srt", ".ass"])
def test_the_line_player_shows_a_chinese_cue_but_counts_none_of_it(tmp_path, ext):
    """As a line in English: one of the file's lines, with no word in it."""
    read = cues.read(_file(tmp_path, ext, [(ja,) for ja in JA] + [(zh,) for zh in ZH]), "ja")
    assert [cue.text for cue in read] == list(JA + ZH)
    text = "".join(sentence for sentence, _tokens in
                   analyzer.JapaneseTokenizer().tokenize_sentences(analyzer.extract_text(
                       _file(tmp_path, ext, [(ja,) for ja in JA] + [(zh,) for zh in ZH]), "ja")))
    assert all(ja in text for ja in JA) and not any(zh in text for zh in ZH)


def test_empty_and_wordless_files_read_as_before(tmp_path):
    empty = tmp_path / "empty.srt"
    empty.write_bytes(b"")
    assert analyzer.extract_text(str(empty), "ja") == ""
    assert analyzer.counted_rows("", "ja")("東京") and not analyzer.counted_rows("", "ja")("hello")
