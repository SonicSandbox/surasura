"""PLAY-PLACE: the journey's ▶ on a book's line plays that line's own place in the audiobook, or nothing.

▶ asked the line-up by the line's words alone: a short line said inside a longer speech had no ▶, or played the same words
from another chapter, another speaker, while the card made from it was right (SHORT-LINE). In twelve novels one short line
in seven played another place. Now the letters beside the line in its own part's text name its place, by the rule its card
is cut by; the page's data and the press are as they were.

What a wrong answer would cost: someone else's voice under the line a learner is reading; no ▶ on a line the narrator says;
a part's text read again on every render. A real EPUB's part in a real store, its audiobook lined up; Japanese and Chinese.
"""
import os
from unittest.mock import patch

import pytest

from app import analyzer, cues, path_utils
from app.connect import lineup, pick
from app.services import play
from tests.connect.test_short_line import TEXT
from tests.test_audiobook_items import _lines
from tests.test_audiobook_transcripts import _srt
from tests.test_journey_render_book_play import _book, _cue, _lines_of, _render


def _part(language, tmp_path, part, spoken, second=()):
    """The book's part holding the paragraphs `part`; its audiobook's chapters say `spoken` (01.mp3) and `second` (02.mp3),
    a cue each."""
    book = _book(language, tmp_path)
    book["text"] = os.path.join(path_utils.get_data_path(language), *book["rel"].split("/"))
    _write(book["text"], part)
    _srt(book["srts"][0], list(spoken))
    _srt(book["srts"][1], list(second) or _lines(language)[4:7])
    return book


def _write(path, part):
    assert os.path.isfile(path)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(part))


def _played(language, book, line, memo=None, rel=None):
    """Where ▶ plays `line` -> (its chapter's number, the index of its cue) or None."""
    hit = play.book_lines(language, {rel or book["rel"]: [line]}, memo=memo).get((rel or book["rel"], line))
    if hit is None:
        return None
    n = book["files"].index(hit[0])
    return n + 1, [s for s, _e, _t in lineup.srt_cues(book["srts"][n])].index(hit[1])


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("last", [False, True])
@pytest.mark.parametrize("elsewhere", [False, True])
def test_play_on_a_short_line_inside_a_speech_plays_that_speech_never_another_places_words(tmp_path, lang, last, elsewhere):
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    speech = quote.format(more + line if last else line + more)
    said = [quote.format(line)] if elsewhere else [bell]
    book = _part(lang, tmp_path, [before, speech, after], [rain] + said, [before, speech, after])
    shown = line + quote[-1] if last else quote[0] + line           # the sentence as the Generate's reading cuts it
    assert _played(lang, book, shown) == (2, 1), "red before: no ▶, or the first chapter's words"
    got = _lines_of(_render(tmp_path, lang, book, [shown]))[shown]
    assert got == ("0/02.mp3",) + _cue(book["srts"][1], speech) + ("epub",), "as the page gets it"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_play_on_a_line_said_many_times_plays_its_own_copy_a_long_one_too(tmp_path, lang):
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    long = quote.format(line.rstrip("。") + ("、" if lang == "ja" else "，") + more)
    assert len(lineup.clean(long)) >= lineup.MIN_CHARS > len(lineup.clean(line))
    for shown in (quote.format(line), long):
        book = _part(lang, tmp_path / str(len(shown)), [before, shown, after], [rain, shown, bell], [before, shown, after])
        assert _played(lang, book, shown) == (2, 1), "red before: the book's first copy"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_short_line_the_narrator_skipped_has_no_play_though_its_words_are_said_elsewhere(tmp_path, lang):
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    shown = quote.format(line)
    book = _part(lang, tmp_path, [before, shown, after], [rain, shown, bell], [before, after])
    assert _played(lang, book, shown) is None
    long = quote.format(line.rstrip("。") + more)
    _write(book["text"], [before, long, after])
    _srt(book["srts"][0], [rain, long, bell])
    assert _played(lang, book, long) == (1, 1), "a longer line: by its words, as before"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_same_words_in_two_parts_play_each_parts_own_place(tmp_path, lang):
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    shown = quote.format(line)
    book = _part(lang, tmp_path, [before, shown, after], [rain, shown, bell], [before, shown, after])
    from app import library_store
    from app.connect import library
    store = library_store.open_store(lang, path_utils.get_data_path(lang), path_utils.get_user_files_path(lang),
                                     role="reader")
    with store:
        rels = {store.item(item)["rel_path"] for item in library.paired_parts(store)}
    other = sorted(rels - {book["rel"]})[0]
    _write(os.path.join(path_utils.get_data_path(lang), *other.split("/")), [rain, shown, bell])
    memo = {}
    for _render_again in range(2):
        assert _played(lang, book, shown, memo) == (2, 1) and _played(lang, book, shown, memo, other) == (1, 1)
        asked = play.book_lines(lang, {book["rel"]: [shown], other: [shown]}, memo=memo)
        assert asked[(book["rel"], shown)][0] == book["files"][1] and asked[(other, shown)][0] == book["files"][0]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_line_whose_neighbours_arent_known_plays_nothing_when_short_and_as_before_when_long(tmp_path, lang):
    """A line its part's text doesn't hold as a sentence (はい inside another word), and a part that can't be read now:
    never the letters beside other words; what can't be read is read again at the next render."""
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    shown, bare = quote.format(line), line.rstrip("。")
    book = _part(lang, tmp_path, [before, bare + more, after], [rain, bare, bell], [before, bare + more, after])
    assert _played(lang, book, bare) is None, "only the start of another sentence there"
    tail = more.rstrip("。") + line
    _write(book["text"], [before, tail, after])
    _srt(book["srts"][1], [before, tail, after])
    assert _played(lang, book, line) is None, "only its end"
    _write(book["text"], [before, shown, after])
    _srt(book["srts"][1], [before, shown, after])
    memo, read = {}, analyzer.extract_text
    with patch.object(analyzer, "extract_text", side_effect=PermissionError("held open")):
        assert _played(lang, book, shown, memo) is None
        assert _played(lang, book, before, memo) == (2, 0) and _played(lang, book, shown, memo) is None
    with patch.object(analyzer, "extract_text", side_effect=read) as again:
        assert _played(lang, book, shown, memo) == (2, 1) and again.call_count == 1


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_book_written_with_straight_quotes_plays_its_short_lines_too(tmp_path, lang):
    """The Japanese tokenizer leaves a straight quote off the front of a sentence, the opening one of a speech and the
    closing one of the speech before; the Chinese one keeps it on. A web novel's every speech is written so."""
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    speech = f'"{line}"{more}'
    book = _part(lang, tmp_path, [before, speech, after], [rain, f'"{line}"', bell], [before, speech, after])
    shown = [c.text for c in cues.reading(book["text"], lang)[0]]
    assert shown[1:3] == ([line, more] if lang == "ja" else ['"' + line, '"' + more]), "as the page has them"
    assert all(_played(lang, book, sentence) == (2, 1) for sentence in shown[1:3])


def test_a_parts_text_is_read_once_and_again_only_when_it_changes(tmp_path):
    word, line, more, before, after, rain, bell, quote = TEXT["ja"]
    shown = quote.format(line)
    book = _part("ja", tmp_path, [before, shown, after], [rain, shown, bell], [before, shown, after])
    memo = {}
    assert _played("ja", book, shown, memo) == (2, 1)
    with patch.object(analyzer, "extract_text", side_effect=AssertionError("read again")), \
            patch.object(lineup, "srt_cues", side_effect=AssertionError("a transcript read")):
        hit = play.book_lines("ja", {book["rel"]: [shown]}, memo=memo)
    assert hit[(book["rel"], shown)][0] == book["files"][1]
    _write(book["text"], [rain, shown, bell])                       # the book replaced: the line stands elsewhere
    os.utime(book["text"], ns=(1, 10 ** 18))
    assert _played("ja", book, shown, memo) == (1, 1)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_letters_beside_a_line_are_the_ones_its_card_keeps(tmp_path, lang):
    """▶ reads them from the text, the pick from its own reading of it: one place for both, for every sentence of the
    suite's own text, rows of marks and full-width spaces between."""
    word, line, more, before, after, rain, bell, quote = TEXT[lang]
    rows = [rain, "　" + quote.format(line + more), "…………" * 12, before] + _lines(lang) + [after, bell]
    path = tmp_path / "part.txt"
    path.write_text("\n".join(rows), encoding="utf-8")
    read, tokens = cues.reading(str(path), lang)
    texts = [lineup.clean(c.text) for c in read]
    beside, seen = play._beside(str(path), lang), 0
    for n, cue in enumerate(read):
        if texts.index(texts[n]) == n:
            want = ["".join(texts[:n])[-lineup.BESIDE:], "".join(texts[n + 1:])[:lineup.BESIDE]]
            assert beside(cue.text) == want, cue.text
            seen += 1
    assert seen > 8
    asked = {"word": word, "reading": "", "avoid": [], "line": line, "pressed": True}
    [row] = pick.pick(read, tokens, lang, lambda key: key[0] != word, mode="unknown", swap=asked)["words"]
    assert row["sides"] == beside(quote[0] + line), "the sentence as the page has it, its lone quote mark on"
    assert beside(more[:3]) == beside("") == play.NOTHING_BESIDE
