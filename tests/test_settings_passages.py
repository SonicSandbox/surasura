"""Settings' passage for *What counts as one word?* (the Settings revamp S5): app/assets/settings_passages/<lang>.json,
cut ahead of time by scripts/build_settings_passages.py with the app's own counting (the token store's reading, the
songs rule, the Rarity readout's words to learn) under every combination of Names, Idioms and Songs.

What a wrong answer would cost: a picture that marks words a Generate would not count (or hides ones it would) — the
learner flips a switch and sees the opposite of what their list will do; a count that disagrees with the marks; a span
off its line or two spans on one character, which the window would draw as garbage; a combination missing, which the
window can't show. The drift test catches the analyzer moving on (a join, a name, a phrase, a song rule) while the
shipped JSON stays: run the script again and read the change.

Real data only: the lines are tests/Test Resources' own (readings_sample.srt, phrases_sample.srt, night_market.srt and
the made-up shows' episodes, whose songs the rule finds across them).
"""
import importlib.util
import json
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_spec = importlib.util.spec_from_file_location("build_settings_passages",
                                               os.path.join(ROOT, "scripts", "build_settings_passages.py"))
B = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(B)

LANGUAGES = ("ja", "zh")


@pytest.fixture(scope="module", params=LANGUAGES)
def cut(request):
    """(language, a fresh cut by the script's own function, the shipped JSON) — one cut per language for the file."""
    language = request.param
    with open(os.path.join(B.OUT_DIR, f"{language}.json"), encoding="utf-8") as f:
        shipped = json.load(f)
    return language, B.cut(language), shipped


def _marked(data, key, line):
    """The texts a cut marks on one line, in order, each with its kind."""
    text = data["lines"][line]["text"]
    return [(text[a:b], kind) for i, a, b, kind in data["cuts"][key]["spans"] if i == line]


def test_the_shipped_passages_are_what_the_analyzer_cuts_today(cut):
    """Drift: the JSON the window reads is the script's answer now — else the analyzer moved and the picture lies."""
    _language, fresh, shipped = cut
    assert B.shipped(fresh) == shipped, "re-run python scripts/build_settings_passages.py and read the diff"


def test_every_combination_is_cut_with_sorted_spans_inside_their_lines_and_none_overlapping(cut):
    """The window draws each span over its line's text: one off its line or overlapping another breaks the picture."""
    language, _fresh, data = cut
    assert data["format"] == B.FORMAT and data["language"] == language
    assert sorted(data["cuts"]) == sorted(B.combos(language))
    assert len(data["cuts"]) == (8 if language == "ja" else 4)
    for key, c in data["cuts"].items():
        spans = c["spans"]
        assert spans == sorted(spans), key
        for line, start, end, kind in spans:
            assert 0 <= line < len(data["lines"]) and kind in ("word", "phrase"), (key, line, kind)
            assert 0 <= start < end <= len(data["lines"][line]["text"]), (key, line, start, end)
        for (l1, _s1, e1, _k1), (l2, s2, _e2, _k2) in zip(spans, spans[1:]):
            assert l1 != l2 or e1 <= s2, f"{key}: overlapping spans on line {l1}"


def test_the_count_is_the_distinct_words_to_learn_and_agrees_with_the_marks(cut):
    """`count` is distinct rows (a word met twice counts once — zh's 的, 我, 很). Without a phrase every counted word is
    marked on its own, so the count is the distinct marked words; a phrase row is additive, so a word still counted
    inside a marked phrase (落ちる in 腑に落ちる) adds to the count without a mark of its own."""
    language, fresh, data = cut
    for key, c in data["cuts"].items():
        assert c["count"] == len(fresh["rows"][key]) > 0, key
        texts = {data["lines"][i]["text"][a:b] for i, a, b, _k in c["spans"]}
        if key[1] == "0":
            assert c["count"] == len(texts), key
        else:
            assert c["count"] >= len(texts), key


def test_songs_skip_leaves_the_song_line_unmarked_and_learn_marks_its_words(cut):
    """The song line is the rule's (a ♪ line or a run of lines repeated across the show's episodes — zh's has no ♪):
    Skip leaves it dim, Learn marks its words; the spoken lines never change with the switch."""
    language, _fresh, data = cut
    sung = [i for i, line in enumerate(data["lines"]) if line["song"]]
    assert sung == [len(data["lines"]) - 1] and data["songs"] is True
    for key in data["cuts"]:
        if key[2] == "1":
            skip = key[:2] + "0"
            assert _marked(data, key, sung[0]) and not _marked(data, skip, sung[0])
            for line in range(len(data["lines"]) - 1):
                assert _marked(data, key, line) == _marked(data, skip, line)


def test_names_skip_dims_a_name_in_japanese_and_changes_nothing_in_the_chinese_passage(cut):
    """立川 is a name of the library (the store's names): Skip dims it, Learn marks it. The Chinese passage holds no
    name, so Names changes nothing there and the JSON says so."""
    language, _fresh, data = cut
    if language == "ja":
        assert data["names"] is True
        for key in data["cuts"]:
            first = [text for text, _kind in _marked(data, key, 0)]
            assert ("立川" in first) is (key[0] == "0"), key
    else:
        assert data["names"] is False
        for key in data["cuts"]:
            assert data["cuts"][key] == data["cuts"]["0" + key[1:]]


def test_idioms_one_word_marks_the_set_phrase_whole_and_their_parts_marks_its_words(cut):
    """腑に落ちる is a set phrase of the app's data: One word marks it as one span; Their parts marks its words and
    no phrase. (腑 itself is a one-kanji word the list never offers, so it stays dim in Their parts.)"""
    language, _fresh, data = cut
    if language != "ja":
        assert all(kind == "word" for c in data["cuts"].values() for *_at, kind in c["spans"])
        return
    for key in data["cuts"]:
        second = _marked(data, key, 1)
        if key[1] == "1":
            assert ("腑に落ち", "phrase") in second, key
        else:
            assert all(kind == "word" for _t, kind in second) and ("落ち", "word") in second, key


def test_a_line_its_file_does_not_hold_stops_the_script(tmp_path, monkeypatch):
    """A passage line edited out of its file must stop the build, never ship a line with no words."""
    monkeypatch.setitem(B.PASSAGES, "ja", [("先生の話を聞いて、やっと腑に落ちた。", "readings_sample.srt")])
    with pytest.raises(LookupError):
        B.cut("ja")
