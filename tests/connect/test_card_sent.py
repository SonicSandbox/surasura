"""The card holds the sentence that was chosen, or its new words are counted over what it really holds (CARD-SENT).

A line pressed on the journey came with the next subtitle line too: the rule for lines that run on read its last word,
an order, as a form that goes on, though the page showed the sentence as ended. The page's sentence decides now.

A book's line was chosen for its one new word and the card came with the next sentence too. Anki Miner takes a whole
「…」 speech as one unit and cuts it to the sentence named only when the unit holds that sentence exactly, though it finds
the unit with spaces ignored: a half-width space the tokenizer drops was enough for the whole speech. An audiobook's cue
is such a unit as well and can't be cut at all; the sentence beside the word's was never counted.

What a wrong answer would cost: a card with a second unknown word its learner never chose, or no card for a word whose
sentence was fine. EPUBs written here as books write them; Japanese and Chinese.
"""
import zipfile

import pytest

from app import cues, extract
from app.connect import book_units, lineup, pick, runfile

# (language, the word, the chosen sentence as the book writes it, the next one with a new word, that word, an easy one)
CASES = {
    "ja": ("職人", "ツェダカの {}鍛冶職人を引き抜け。", "報酬は惜しむな。", "報酬", "「{}職人が来た。」"),
    "zh": ("工匠", "去把那位 {}工匠请来。", "报酬不是问题。", "报酬", "“{}工匠来了。”"),
}
QUOTES = {"ja": "「{}」", "zh": "“{}”"}


def _book(tmp_path, body, name="book"):
    """An EPUB of one document and its text as the library keeps it -> (the EPUB, the .txt)."""
    epub, text = tmp_path / f"{name}.epub", tmp_path / f"{name}.txt"
    with zipfile.ZipFile(epub, "w") as z:
        z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles>'
                   '<rootfile full-path="c.opf"/></rootfiles></container>')
        z.writestr("c.opf", '<package xmlns="http://www.idpf.org/2007/opf"><manifest><item id="a" href="a.xhtml" '
                   'media-type="application/xhtml+xml"/></manifest><spine><itemref idref="a"/></spine></package>')
        z.writestr("a.xhtml", f'<html xmlns="http://www.w3.org/1999/xhtml"><body>{body}</body></html>')
    text.write_text(extract.convert_epub_to_text(str(epub))[0], encoding="utf-8")
    return str(epub), str(text)


def _picked(tmp_path, lang, body, new, app="3.14.0", units=True, **more):
    """The pick of a book whose words are all known but `new` -> {word: its picked row}."""
    epub, text = _book(tmp_path, body)
    read, tokens = cues.reading(text, lang)
    known = lambda key: not any(n in key[0] for n in new)       # noqa: E731
    got = pick.pick(read, tokens, lang, known, mode="unknown",
                    units=book_units.of(epub, lang, app=app) if units else None, **more)
    return {next(n for n in new if n in w["word"]): w for w in got["words"]}


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_books_sentence_is_named_by_the_units_own_letters_so_the_card_is_cut_to_it(tmp_path, lang):
    # why: the reported card — the sentence went without the book's inner space, so the whole speech came back
    word, chosen, after, new, _easy = CASES[lang]
    speech = QUOTES[lang].format(chosen.format("") + after)
    row = _picked(tmp_path, lang, f"<p>{speech}</p>", [word])[word]
    [sent] = runfile.word_requests([row], ["reading"], book=True)
    assert sent["line_text"] in speech, "an exact piece of the unit: the only one Anki Miner cuts to"
    assert sent["line_text"].strip("「“") == chosen.format("") and after not in sent["line_text"]
    assert row["other_new"] == 0


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_where_the_card_takes_the_whole_speech_its_other_sentences_new_words_count(tmp_path, lang):
    # why: an Anki Miner before 3.13 never cuts; the line alone is i+1, its card isn't — never sent as if it were
    word, chosen, after, new, easy = CASES[lang]
    crowded = f"<p>{QUOTES[lang].format(chosen.format('') + after)}</p>"
    alone = _picked(tmp_path, lang, crowded, [word, new], app="3.12.0")[word]
    assert alone["other_new"] == 1
    assert _picked(tmp_path, lang, crowded, [word, new], app="3.13.0")[word]["other_new"] == 0, "cut: the sentence alone"
    better = _picked(tmp_path, lang, crowded + f"<p>{easy.format('')}</p>", [word, new], app="3.12.0")[word]
    assert better["other_new"] == 0 and better["line_text"] in easy.format("")


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_whole_speech_is_held_to_never_longer_than_too(tmp_path, lang):
    # why: the cap was read on the sentence named, while the card held the speech
    word, chosen, after, _new, _easy = CASES[lang]
    cap = len(chosen.format("")) + 1
    body = f"<p>{QUOTES[lang].format(chosen.format('') + after)}</p>"
    assert word not in _picked(tmp_path, lang, body, [word], app="3.12.0", sentence_length=(0, cap, cap))
    assert word in _picked(tmp_path, lang, body, [word], sentence_length=(0, cap, cap))


def test_a_reading_in_parentheses_the_text_leaves_out_is_named_with_it(tmp_path):
    # why: a sentence no unit holds makes Anki Miner cut the card from the word's first place in the book
    body = "<p>職人は寝た。</p><p>「鍛冶職人（かじしょくにん）を引き抜け。報酬は惜しむな。」</p>"
    epub, _text = _book(tmp_path, body)
    card = book_units.of(epub, "ja").card("鍛冶職人を引き抜け。")
    assert card.named == "鍛冶職人（かじしょくにん）を引き抜け。" and (card.before, card.after) == (0, 0)
    assert book_units.of(epub, "ja").card("鍛冶職人が逃げた。") is None


def test_a_piece_of_a_sentence_takes_its_whole_unit_and_a_wrapped_line_is_one_paragraph(tmp_path):
    # why: Anki Miner joins a wrapped source line, the library keeps it as two; it never cuts a piece of a sentence out
    epub, _text = _book(tmp_path, "<p>「ツェダカの鍛冶\n    職人を引き抜け。報酬は惜しむな。」</p>")
    units = book_units.of(epub, "ja")
    assert units.texts == ["「ツェダカの鍛冶職人を引き抜け。報酬は惜しむな。」"]
    card = units.card("職人を引き抜け。")
    assert card.named == "職人を引き抜け。" and (card.before, card.after) == (7, 7)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_units_that_arent_the_texts_or_cant_be_read_change_nothing(tmp_path, lang):
    # why: a book this reader misreads must never lose all its cards; the pick is then the one before
    word, chosen, after, new, easy = CASES[lang]
    epub, text = _book(tmp_path, f"<p>{QUOTES[lang].format(chosen.format('') + after)}</p>")
    other, _ = _book(tmp_path, f"<p>{easy.format('')}</p>", "other")
    read, tokens = cues.reading(text, lang)
    before = pick.pick(read, tokens, lang, lambda key: False, mode="unknown")
    assert pick.pick(read, tokens, lang, lambda key: False, mode="unknown", units=book_units.of(other, lang)) == before
    assert book_units.of(str(tmp_path / "gone.epub"), lang) is None


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_audiobooks_cue_with_another_new_word_beside_the_sentence_is_not_used(tmp_path, lang):
    # why: a cue can't be cut, so its card holds the next sentence too; the word goes as the book, cut to its sentence
    word, chosen, after, new, _easy = CASES[lang]
    speech = chosen.format("") + after
    body = f"<p>{QUOTES[lang].format(speech)}</p>"
    srt, audio = tmp_path / "book.srt", tmp_path / "book.m4b"
    srt.write_text(f"1\n00:00:01,000 --> 00:00:06,000\n{speech}\n\n", encoding="utf-8")
    audio.write_bytes(b"\0")
    state = {"status": lineup.DONE, "grade": "A",
             "files": [{"status": "synced", "audio_file": str(audio), "subtitle_file": str(srt)}]}
    crowded = _picked(tmp_path, lang, body, [word, new])[word]
    assert lineup.split([crowded], state) == ({}, [crowded])
    clear = _picked(tmp_path, lang, body, [word])[word]
    groups, rest = lineup.split([clear], state)
    assert rest == [] and list(groups) == [(str(audio), str(srt))], "nothing new beside it: the narrator's clip"
    older = {k: v for k, v in crowded.items() if k != "room"}
    assert lineup.split([older], state)[1] == [], "a word picked before this isn't judged"


# (language, the word, the pressed line, the next line with a new word, that word): the first two are the reported cues
PRESSED = [("ja", "鍛冶職人", "ツェダカの鍛冶職人を引き抜け", "我らがジャイアントギルドにな", "ギルド"),
           ("zh", "夜市", "我们在夜市", "看到了灯笼。", "灯笼")]


def _line(tmp_path, lang, rows, word, pressed):
    path = tmp_path / f"episode.{lang}.srt"
    at = ("00:18:05,077 --> 00:18:06,954", "00:18:07,038 --> 00:18:09,790", "00:18:20,000 --> 00:18:21,000")
    path.write_text("".join(f"{n}\n{t}\n{text}\n\n" for n, (t, text) in enumerate(zip(at, rows), 1)), encoding="utf-8")
    read = cues.read(str(path), lang)
    tokens = cues.tokens(read, lang)
    key = next(t for t in tokens if word.endswith(t.lemma) and t.cue == 0)
    swap = {"word": key.lemma, "reading": key.reading, "avoid": [], "line": read[0].text, "pressed": pressed}
    [got] = pick.pick(read, tokens, lang, lambda k: False, mode="unknown", swap=swap)["words"]
    return got, tokens


@pytest.mark.parametrize("lang, word, line, after, new", PRESSED)
def test_a_pressed_lines_card_holds_the_sentence_the_page_showed_and_no_line_more(tmp_path, lang, word, line, after, new):
    # why: the page showed one line, the card came with the next one and its unknown word
    got, tokens = _line(tmp_path, lang, [line, after], word, pressed=True)
    assert {t.sentence for t in tokens if t.cue == 0}.isdisjoint(t.sentence for t in tokens if t.cue == 1), "the page's"
    assert got["line_expansion"] == [0, 0] and got["line_text"] == line
    [sent] = runfile.word_requests([got], ["word-from-line"])
    assert sent["line_expansion"] == [0, 0], "said, never left out: Anki Miner would then add its own"
    assert _line(tmp_path, lang, [line, after], word, pressed=False)[0]["line_expansion"] == [0, 1], "Connect's own: as before"


def test_a_pressed_sentence_the_page_shows_over_two_lines_keeps_both(tmp_path):
    # why: the other way round — a caption's arrow joins its lines on the page, so the card must hold both
    got, tokens = _line(tmp_path, "ja", ["ツェダカの鍛冶職人を➡", "引き抜け。"], "鍛冶職人", pressed=True)
    assert {t.sentence for t in tokens if t.cue == 0} == {t.sentence for t in tokens if t.cue == 1}
    assert got["line_expansion"] == [0, 1]


def test_only_a_line_pressed_on_the_journey_is_marked_pressed(tmp_path, monkeypatch):
    # why: Swap's own choice (a flag in Anki) has no page sentence to keep to
    from app.connect import ledger as ledger_mod, swap
    (tmp_path / "ledger.sqlite").write_bytes(b"")
    monkeypatch.setattr(ledger_mod, "path", lambda: str(tmp_path / "ledger.sqlite"))
    for by, line, want in ((swap.BY_JOURNEY, "旗だ。", True), (swap.BY_ADD_NOW, "旗だ。", True),
                           (swap.BY_SWAP, "旗だ。", False), (swap.BY_JOURNEY, None, False)):
        row = lambda sql, *a: _Rows(by, line) if "FROM swaps" in sql else _Rows(ledger_mod.SWAP)     # noqa: E731
        monkeypatch.setattr("sqlite3.connect", lambda *a, **k: type("C", (), {
            "execute": lambda self, sql, *a: row(sql), "close": lambda self: None})())
        assert swap.spec_of(1, "ja")["pressed"] is want


class _Rows:
    def __init__(self, *values):
        self.values = values

    def fetchone(self):
        return ("旗", "ハタ", None, self.values[1], self.values[0]) if len(self.values) == 2 else self.values
