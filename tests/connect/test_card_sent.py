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
    own = _line(tmp_path, lang, [line, after], word, pressed=False)[0]["line_expansion"]
    assert own == ([0, 0] if lang == "ja" else [0, 1]), "Connect's own pick: an order ends its line (引き抜け); zh as before"


def test_a_pressed_sentence_the_page_shows_over_two_lines_keeps_both(tmp_path):
    # why: the other way round — a caption's arrow joins its lines on the page, so the card must hold both
    got, tokens = _line(tmp_path, "ja", ["ツェダカの鍛冶職人を➡", "引き抜け。"], "鍛冶職人", pressed=True)
    assert {t.sentence for t in tokens if t.cue == 0} == {t.sentence for t in tokens if t.cue == 1}
    assert got["line_expansion"] == [0, 1]


@pytest.mark.parametrize("lang, word, line, after, new", PRESSED)
def test_a_pressed_line_the_file_no_longer_has_makes_no_card_from_another(tmp_path, lang, word, line, after, new):
    # why: the word said elsewhere in the episode took the card, and the learner found a sentence they never picked
    path = tmp_path / "episode.srt"
    path.write_text(f"1\n00:00:01,000 --> 00:00:03,000\n{line}\n\n", encoding="utf-8")
    read = cues.read(str(path), lang)
    tokens = cues.tokens(read, lang)
    key = next(t for t in tokens if word.endswith(t.lemma))
    swap = {"word": key.lemma, "reading": key.reading, "avoid": [], "line": after, "pressed": True}
    got = pick.pick(read, tokens, lang, lambda k: False, mode="unknown", swap=swap)
    assert got["words"] == [] and [w["reason"] for w in got["not_offered"]] == ["line-gone"]
    free = pick.pick(read, tokens, lang, lambda k: False, mode="unknown", swap=dict(swap, pressed=False))
    assert free["words"][0]["line_text"] == line, "Swap's own choice may still take another"


LED = {"ja": ("待て。……職人を呼べ。", "……職人を呼べ。"), "zh": ("等等。……工匠来了。", "……工匠来了。")}


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("quoted", [False, True])
def test_a_sentence_led_in_by_dots_is_named_without_them_as_anki_miner_splits_it(tmp_path, lang, quoted):
    # why: Anki Miner ends the sentence before at its dots, so no unit held this one and its card came from elsewhere
    speech, line = LED[lang]
    epub, _text = _book(tmp_path, f"<p>{QUOTES[lang].format(speech) if quoted else speech}</p>")
    card = book_units.of(epub, lang).card(line)
    assert card is not None and card.named == line.lstrip("…") and (card.before, card.after) == (0, 0)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_pressed_book_line_anki_miner_has_no_unit_for_is_refused_never_cut_from_the_words_first_place(tmp_path, lang):
    # why: sent all the same, its card would hold the first sentence of the book that says the word
    from app.connect import sentences
    word, chosen, _after, _new, easy = CASES[lang]
    line = chosen.format("")
    epub, text = _book(tmp_path, f"<p>{easy.format('')}</p><p>{line}</p>")
    units = book_units.of(epub, lang)
    read, tokens = cues.reading(text, lang)
    at = next(i for i, cue in enumerate(read) if sentences.norm_line(cue.text) == sentences.norm_line(line))
    key = next(t for t in tokens if t.cue == at and word.endswith(t.lemma))
    swap = {"word": key.lemma, "reading": key.reading, "avoid": [], "line": read[at].text, "pressed": True}
    ask = lambda: pick.pick(read, tokens, lang, lambda k: False, mode="unknown", swap=swap, units=units)      # noqa: E731
    assert [w["line_text"] for w in ask()["words"]] == [read[at].text]
    real = units.card
    units.card = lambda said: None if said == read[at].text else real(said)
    got = ask()
    assert got["words"] == [] and [w["reason"] for w in got["not_offered"]] == ["line-uncut"]


@pytest.mark.parametrize("lang, word, short, long", [("ja", "職人", "職人だ！", "あの職人だ、間違いない。"),
                                                     ("zh", "工匠", "工匠！", "那位工匠来了。")])
def test_a_pressed_line_whose_sound_is_unsure_never_gives_way_to_a_shorter_line_inside_it(tmp_path, lang, word, short, long):
    # why: a line that only sits inside the pressed one counted as it, so the card came from the other line in silence
    path = tmp_path / "episode.srt"
    path.write_text(f"1\n00:00:01,000 --> 00:00:03,000\n{short}\n\n2\n00:00:20,000 --> 00:00:23,000\n{long}\n\n",
                    encoding="utf-8")
    read = cues.read(str(path), lang)
    tokens = cues.tokens(read, lang)
    key = next(t for t in tokens if t.lemma == word)
    swap = {"word": key.lemma, "reading": key.reading, "avoid": [], "line": long, "pressed": True}
    ask = lambda **more: pick.pick(read, tokens, lang, lambda k: False, mode="unknown", swap=swap, **more)      # noqa: E731
    assert [w["line_text"] for w in ask()["words"]] == [long]
    cut = ask(unsure=[(19.0, 24.0)])
    assert cut["words"] == [] and [w["reason"] for w in cut["not_offered"]] == ["unsure"], "its own reason, never *gone*"


def test_only_a_line_pressed_on_the_journey_is_pressed():
    # why: Swap's own choice (a flag in Anki) has no page sentence to keep to; its row names a line all the same
    from app.connect import swap
    for by, line_id, page, want in ((swap.BY_JOURNEY, "7:1000", None, True), (swap.BY_ADD_NOW, "b7", None, True),
                                    (swap.BY_SWAP, "7:1000", None, False), (swap.BY_JOURNEY, None, None, False),
                                    (swap.BY_SWAP, "7:1000", "7:1000", True)):
        assert swap.pressed({"by": by, "line_id": line_id, "page_line": page}) is want


# --------------------------------------------------------------------------- #
# The ask, at Connect's look: the line pressed or none, and why
# --------------------------------------------------------------------------- #
@pytest.fixture
def ledger(monkeypatch):
    from app.connect import kick
    from app.connect.ledger import Ledger
    monkeypatch.setattr(kick, "wake", lambda: False)
    led = Ledger()
    yield led
    led.close()


def _ask(ledger, monkeypatch, lang, start_ms, by=None):
    """A press on the line at `start_ms` of the language's real subtitle, then Connect's look -> (the look, its row)."""
    from app.connect import swap
    from tests.connect import test_kantan_sl_swap as sl
    sl._lists(lang)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: pytest.fail("the picker was asked for a pressed line"))
    steps = sl.Steps(subtitle=sl.JA if lang == "ja" else sl.ZH)
    got = swap.make_card(lang, sl.CASES[lang][0], line_id=f"3:{start_ms}", ledger=ledger, wake=False,
                         by=by or swap.BY_ADD_NOW)

    def look(steps=steps, files=5):
        swap.look(steps, ledger, lang, anki=sl.Anki(), files=files)
        return swap._rows(ledger, "id = ?", (got["id"],))[0]
    return look


def _pressed_ms(lang):
    from tests.connect import test_kantan_sl_swap as sl
    cue = next(q for q in cues.read(sl.JA if lang == "ja" else sl.ZH, lang) if sl.CASES[lang][2] in (q.text or ""))
    return int(round(cues.seconds(cue.start) * 1000)), cue.text


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_pressed_line_gone_at_the_job_is_refused_and_the_page_says_why(ledger, monkeypatch, lang):
    # why: Connect's look took the picker's line in its place and said nothing
    from app.connect import door_routes, swap
    from app.services import needs
    row = _ask(ledger, monkeypatch, lang, 999999)()
    assert (row["state"], row["why"], row["job_id"]) == (swap.WAITS, swap.LINE_GONE, None) and ledger.jobs(lang) == []
    [shown] = door_routes.swaps_state(lang, None, None)
    assert shown["state"] == "waits" and needs.STRINGS["swap_why"][swap.LINE_GONE] in shown["why"]
    for why in (swap.LINE_TAKEN, swap.LINE_OWN, swap.LINE_FAILED):
        assert needs._swap_wait_why(why) != needs.STRINGS["swap_why_other"]


def test_a_library_that_cant_be_read_just_now_is_no_line_gone(ledger, monkeypatch):
    # why: a busy store at the look would tell the learner their sentence is gone
    from app.connect import runner, swap
    from tests.connect import test_kantan_sl_swap as sl
    look = _ask(ledger, monkeypatch, "ja", _pressed_ms("ja")[0])

    class Busy(sl.Steps):
        def subtitle(self, language, job):
            raise runner.Wait(runner.LIBRARY_BUSY)
    assert look(Busy())["state"] == swap.ASKED
    assert look()["state"] == swap.QUEUED, "the next look reads it"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_pressed_line_that_made_no_card_waits_says_why_and_is_tried_again_itself(ledger, monkeypatch, lang):
    # why: after a job with no card the next look went to another episode's line
    from app.connect import swap
    ms, text = _pressed_ms(lang)
    look = _ask(ledger, monkeypatch, lang, ms)
    for n, (reason, why) in enumerate((("line-taken", swap.LINE_TAKEN), ("sung", swap.line_failed(pick.REASONS["sung"])),
                                       ("line-gone", swap.LINE_GONE)), 1):
        row = look()
        assert (row["state"], row["item_id"], row["line"]) == (swap.QUEUED, 3, text), n
        assert swap.spec_of(row["job_id"], lang)["pressed"] is True
        ledger.set_state(row["job_id"], "done", picked={"words": [], "left": [
            {"word": row["word"], "reading": row["reading"], "why": pick.REASONS[reason]}]})
        row = look()
        assert (row["state"], row["why"]) == (swap.WAITS, why)
        swap._set(ledger, row["id"], tried_at=0)            # RETRY_S went by
    assert look()["state"] == swap.WAITS and len(ledger.jobs(lang)) == swap.TRIES, "never a loop"


def test_another_ask_of_the_word_never_settles_a_press_on_another_line(ledger, monkeypatch):
    # why: a green flag's new card counted as the press's too, on a line the learner hadn't picked
    from app.connect import swap
    from tests.connect import test_kantan_sl_swap as sl
    ms, text = _pressed_ms("ja")
    look = _ask(ledger, monkeypatch, "ja", ms)
    word = sl.CASES["ja"][0]
    flag = swap.make_card("ja", word, line_id="4:5", ledger=ledger, wake=False, by=swap.BY_SWAP)
    job = ledger.queue_swap("ja", 4, word, "", "2026-12-22T00:00:00Z")
    swap._set(ledger, flag["id"], state=swap.QUEUED, job_id=job, item_id=4, line="別の行だ", avoid="[]", kind=swap.NEW_CARD)
    ledger.end_batch(job, 1, "done", [{"word": word, "reading": "", "outcome": "made", "note_id": 960,
                                       "sentence": "別の行だ"}], deck="Mining")
    ledger.set_state(job, "done")
    row = look()
    assert (row["state"], row["line"], row["old_note"]) == (swap.QUEUED, text, 960), "its own line, for that card"


@pytest.mark.parametrize("since", ["taken back", "moved"])
def test_a_press_changed_as_the_words_other_card_is_recorded_is_kept_as_the_learner_left_it(ledger, monkeypatch, since):
    # why: the write that makes a press the new card's ⇄ came after its read: an ask taken back between was asked again
    from app.connect import swap
    from tests.connect import test_kantan_sl_swap as sl
    ms, _text = _pressed_ms("ja")
    _ask(ledger, monkeypatch, "ja", ms)
    word = sl.CASES["ja"][0]
    [press] = swap._rows(ledger, "language = ?", ("ja",))
    flag = swap.make_card("ja", word, line_id="4:5", ledger=ledger, wake=False, by=swap.BY_SWAP)
    job = ledger.queue_swap("ja", 4, word, "", "2026-12-22T00:00:00Z")
    swap._set(ledger, flag["id"], state=swap.QUEUED, job_id=job, item_id=4, line="別の行だ", avoid="[]", kind=swap.NEW_CARD)
    ledger.end_batch(job, 1, "done", [{"word": word, "reading": "", "outcome": "made", "note_id": 960,
                                       "sentence": "別の行だ"}], deck="Mining")
    ledger.set_state(job, "done")
    [row] = swap._rows(ledger, "id = ?", (flag["id"],))
    same, done = swap._same_word, []

    def between(a, b):                      # (after `_finish` read the press, before it writes it)
        if not done:
            done.append(swap._set(ledger, press["id"], state=swap.DROPPED, why=swap.TAKEN_BACK) if since == "taken back"
                        else swap._set(ledger, press["id"], line_id="3:777"))
        return same(a, b)
    monkeypatch.setattr(swap, "_same_word", between)
    swap._finish(ledger, "ja", row, {"made": 0, "dropped": 0, "waits": 0}, anki=sl.Anki())
    [now] = swap._rows(ledger, "id = ?", (press["id"],))
    want = (swap.DROPPED, press["line_id"], None) if since == "taken back" else (swap.ASKED, "3:777", 960)
    assert done and (now["state"], now["line_id"], now["old_note"]) == want


# --------------------------------------------------------------------------- #
# End to end: the sentence the page showed is the card's Sentence, through the pick and the run file
# --------------------------------------------------------------------------- #
def _press_every_line(read, tokens, lang, units=None, most=60):
    """A press on each line of a text, as the page asks it -> [(the page's sentence, the picked row, its cue)]."""
    out, seen = [], set()
    for t in tokens:
        if t.cue in seen or not t.lemma or len(out) >= most:
            continue
        swap = {"word": t.lemma, "reading": t.reading, "avoid": [], "line": read[t.cue].text, "pressed": True, "known": True}
        got = pick.pick(read, tokens, lang, lambda k: False, mode="unknown", swap=swap, units=units)["words"]
        if got:
            seen.add(t.cue)
            out.append((t.sentence, got[0], t.cue))
    return out


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_every_line_pressed_in_a_real_subtitle_gives_the_card_the_pages_sentence(lang):
    # why: Sonic's rule — the sentence picked in the journey is the sentence on the card
    from app.connect import sentences
    from tests.connect import test_kantan_sl_swap as sl
    read = cues.read(sl.JA if lang == "ja" else sl.ZH, lang)
    tokens = cues.tokens(read, lang)
    kept = pick.Lines(read, tokens, lang).kept
    pressed = _press_every_line(read, tokens, lang)
    assert len(pressed) >= 8
    for page, row, _cue in pressed:
        [sent] = runfile.word_requests([row], ["word-from-line"])
        n = next(i for i, c in enumerate(kept) if abs(cues.seconds(read[c].start) - sent["line_start"]) < 0.001
                 and read[c].text == row["line_text"])      # (two speakers at once: `runfile` tells them apart by text)
        before, after = sent["line_expansion"]
        held = kept[n - before:n + after + 1]
        assert set(held) == {t.cue for t in tokens if t.sentence is page or t.cue == kept[n]}, (page, held)
        card = "".join(read[c].text for c in held).replace("→", "")     # (a caption's own arrow, which the page leaves out)
        assert sentences.norm_line(page) in sentences.norm_line(card), page


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_every_line_pressed_in_a_book_gives_the_card_the_pages_sentence_with_a_voice_or_without(tmp_path, lang):
    # why: the same rule in a book's speech, where Anki Miner's own unit holds more than the sentence pressed
    from app.connect import sentences
    word, chosen, after, new, easy = CASES[lang]
    speech = chosen.format("") + after
    epub, text = _book(tmp_path, f"<p>{QUOTES[lang].format(chosen.format(' ') + after)}</p><p>{easy.format('')}</p>")
    units = book_units.of(epub, lang, app="3.14.0")
    read, tokens = cues.reading(text, lang)
    srt, audio = tmp_path / "book.srt", tmp_path / "book.m4b"
    srt.write_text(f"1\n00:00:01,000 --> 00:00:06,000\n{speech}\n\n", encoding="utf-8")
    audio.write_bytes(b"\0")
    state = {"status": lineup.DONE, "grade": "A",
             "files": [{"status": "synced", "audio_file": str(audio), "subtitle_file": str(srt)}]}
    pressed = _press_every_line(read, tokens, lang, units)
    assert len(pressed) >= 3
    for page, row, _cue in pressed:
        [sent] = runfile.word_requests([row], ["reading"], book=True)
        assert sentences.norm_line(sent["line_text"]) == sentences.norm_line(page)
        card = units.card(row["line_text"])
        assert (card.before, card.after) == (0, 0), "Anki Miner cuts its unit to it"
        assert lineup.split([row], state) == ({}, [row]), "the narrator's cue holds more than the sentence: not used"


@pytest.mark.parametrize("own, state, why", [(True, "waits", "line own"), (False, "queued", None)])
def test_a_press_takes_a_line_the_word_once_left_but_never_its_cards_own(ledger, monkeypatch, own, state, why):
    # why: a line an earlier swap left is the learner's to pick again; the card's own line would change nothing
    from app.connect import swap
    ms, text = _pressed_ms("ja")
    look = _ask(ledger, monkeypatch, "ja", ms)
    monkeypatch.setattr(swap, "_old_lines", lambda *a, **k: [text] if own else [])
    monkeypatch.setattr(swap, "_avoid", lambda *a, **k: [text])
    row = look()
    assert (row["state"], row["why"]) == (state, why)
    if not own:
        assert swap.spec_of(row["job_id"], "ja")["avoid"] == [], "the pick isn't told to avoid it either"


def _two_chapters(path, lang):
    """A real EPUB of two long chapters: the same speech in both, the second's with the book's own inner space."""
    from ebooklib import epub
    from tests.test_audiobook_items import _lines, _settle
    _word, chosen, after, _new, _easy = CASES[lang]
    book = epub.EpubBook()
    book.set_identifier("card-sent")
    book.set_title("ギルドの職人" if lang == "ja" else "公会的工匠")
    book.set_language(lang)
    filler = "".join(f"<p>{line}</p>" for line in _lines(lang)) * 8
    docs = []
    for n, gap in ((1, ""), (2, " ")):
        doc = epub.EpubHtml(title=f"第{n}章", file_name=f"c{n}.xhtml", lang=lang)
        doc.content = f"<html><body><p>{QUOTES[lang].format(chosen.format(gap) + after)}</p>{filler}</body></html>"
        book.add_item(doc)
        docs.append(doc)
    book.toc = docs
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = docs
    path.parent.mkdir(parents=True, exist_ok=True)
    epub.write_epub(str(path), book)
    _settle(str(path))
    return str(path)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_line_pressed_in_a_book_with_no_audiobook_reaches_anki_miner_as_its_own_part_writes_it(
        ledger, fake_miner, tmp_path, monkeypatch, lang):
    # why: the whole way — the press, Connect's look, the runner's own pick, the run file Anki Miner reads. The units are
    # the pressed chapter's: the other chapter writes the same sentence without the space, and that spelling cuts nothing
    import pathlib
    from app.connect import add_audio, runner, sentences, swap
    from app.connect import pick as picking
    from tests import cli_helpers as h
    from tests.connect import test_kantan_sl_swap as sl
    from tests.connect.test_book_card import APP, _export
    from tests.test_sources_scan import _drive, _empty, _look
    store, _data_dir = _empty(lang)
    source = pathlib.Path(_drive("driveA"))
    epub = _two_chapters(source / "Books" / "guild.epub", lang)
    with store:
        _look(store, lang, store.add_source(str(source)), first=True)
        parts = add_audio.book_items(store, epub)
    assert len(parts) == 2, "each chapter is its own part"
    fake_miner.plan(app=APP[lang] if lang == "zh" else "3.14.0", features=["word-from-line", "reading"], export=_export(lang))
    loaded = h.write_settings(target_language=lang, connect_enabled=True, connect_anki_miner_path=fake_miner.path)
    sl._lists(lang)
    monkeypatch.setattr(picking, "carded", lambda *a, **k: (set(), "backlog"))
    monkeypatch.setattr(runner.Steps, "_plan_now", lambda self, lang: None)         # (no list: a press needs none)
    steps = runner.Steps(loaded)
    word, chosen, after, _new, _easy = CASES[lang]
    second = max(parts)
    read, tokens = cues.reading(steps.subtitle(lang, {"id": 0, "item_id": second}), lang)
    said = next(t for t in tokens if sentences.norm_line(read[t.cue].text) == sentences.norm_line(chosen.format(""))
                and t.lemma in word)
    got = swap.make_card(lang, said.lemma, line_id=swap.book_line_id(second), line=read[said.cue].text, ledger=ledger,
                         wake=False, by=swap.BY_ADD_NOW)
    swap.look(steps, ledger, lang, anki=sl.Anki(), files=5)
    [row] = swap._rows(ledger, "id = ?", (got["id"],))
    assert row["state"] == swap.QUEUED, row
    job = ledger.job_by_id(row["job_id"])
    asked, real = [], book_units.of
    monkeypatch.setattr(book_units, "of", lambda path, language, hrefs=None, app=None: asked.append(hrefs) or
                        real(path, language, hrefs, app))
    out = steps.pick(lang, job, None, reading=steps.reading(lang, job)[0])
    assert [len(hrefs or ()) for hrefs in asked] == [1] and "c2" in asked[0][0], "the pressed part's own document"
    [sent] = runfile.word_requests(out["words"], ["reading"], book=True)
    assert sent["line_text"].strip("「“") == chosen.format(" "), "as that chapter writes it: the piece Anki Miner cuts to"
    assert sentences.norm_line(sent["line_text"]) == sentences.norm_line(said.sentence) and after not in sent["line_text"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_card_sound_never_gives_a_sentences_card_the_whole_speech_with_another_new_word(tmp_path, lang):
    # why: the card was cut to its sentence, then Card sound gave it the whole speech's clip, its other new word and all
    from app.connect import add_audio
    from app.connect.ledger import Ledger, rooms
    word, chosen, after, new, _easy = CASES[lang]
    line = chosen.format("")
    body = f"<p>{QUOTES[lang].format(line + after)}</p>"
    cue = lineup.Cue("book.m4b", "book.srt", 1.0, 6.0, lineup.clean(line + after))
    for n, (unknown, want) in enumerate((([word, new], None), ([word], cue)), 1):
        picked = _picked(tmp_path, lang, body, unknown)[word]
        path = str(tmp_path / f"ledger-{n}.sqlite")
        with Ledger(path) as ledger:
            job = ledger.queue(lang, 1, "user", None, store_id="s1")
            ledger.set_state(job, "mining", picked={"words": [picked]})
            ledger.end_batch(job, 1, "done", [{"word": picked["word"], "reading": picked["reading"], "outcome": "made",
                                               "note_id": 500, "sentence": line}], deck="D")
        room = rooms(path, [500, 501])
        assert room == {500: {k: picked[k] for k in ("room", "sides", "line_text")}}
        assert add_audio.place(line, word, [cue], room.get(500)) == want
    assert add_audio.place(line, word, [cue]) == cue, "a card with no room kept isn't judged"
    assert rooms(str(tmp_path / "none.sqlite"), [500]) == {}


def _mined(tmp_path, monkeypatch, lang, cue, new, pressed=None):
    """What `Steps.mine` hands Anki Miner for a line of a book lined up with its audiobook -> [(the lines at its word's
    time in the subtitle sent, or None: the book; its words)]. `cue`: the lines the narrator's subtitle has it in; `pressed`: a swap the learner pressed, or one Connect asked for
    itself (False); None: Connect's own pick."""
    from app.cli import verbs
    from app.connect import runner
    word, chosen, after, _new, _easy = CASES[lang]
    srt, audio = tmp_path / "book.srt", tmp_path / "book.m4b"
    srt.write_text(f"1\n00:00:01,000 --> 00:00:06,000\n{cue}\n\n2\n00:00:07,000 --> 00:00:09,000\n{after}\n\n",
                   encoding="utf-8")
    audio.write_bytes(b"\0")
    state = {"status": lineup.DONE, "grade": "A", "key": "k",
             "files": [{"status": "synced", "audio_file": str(audio), "subtitle_file": str(srt)}]}
    more = {"swap": {"word": word, "reading": "", "avoid": [], "line": chosen.format(""),
                     "pressed": pressed}} if pressed is not None else {}
    row = _picked(tmp_path, lang, f"<p>{QUOTES[lang].format(chosen.format('') + after)}</p>", new, **more)[word]
    steps, sent = runner.Steps({}), []

    def one(lang, job, run, ws, attempt):
        said = None if run["reading"] else [(lo, hi, text) for lo, hi, text in lineup.srt_cues(run["subtitle"])
                                            if lo == ws[0]["line_start"]]
        sent.append((said, ws))
        return {"outcomes": [{"word": w["word"], "reading": w["reading"], "outcome": "made"} for w in ws],
                "app": "3.14.0", "doubt": False, "tag_pending": [], "stopped": False}
    monkeypatch.setattr(steps, "_mine_one", one)
    monkeypatch.setattr(verbs, "settings", lambda: {"target_language": lang})
    book = {"reading": "book.epub", "book": "book.epub", "video": None, "subtitle": None, "lineup": state}
    done = steps.mine(lang, {"id": 3}, book, [row], 1)
    assert [o["outcome"] for o in done["outcomes"]] == ["made"]
    return sent


def _pressed_text(line):
    """`line` as the page writes it: the tokenizer drops a half-width space inside a Japanese line."""
    return line.replace(" ", "") if "職人" in line else line


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_pressed_audiobook_lines_card_says_that_line_and_keeps_the_narrator_when_nothing_else_is_new(
        tmp_path, monkeypatch, lang):
    # why: the line pressed was one sentence of a speech read as one cue, and the card came with the whole speech
    word, chosen, after, new, _easy = CASES[lang]
    line, speech = chosen.format(""), chosen.format("") + after
    [(said, _ws)] = _mined(tmp_path, monkeypatch, lang, speech, [word], pressed=True)
    [(lo, hi, text)] = said
    assert text.strip("“") == _pressed_text(line), "the text: the pressed line, nothing of the rest"
    assert (lo, hi) == (1.0, 6.0), "the sound: the speech's own times"
    [(said, [row])] = _mined(tmp_path, monkeypatch, lang, speech, [word, new], pressed=True)
    assert said is None and lineup.clean(row["line_text"]) == lineup.clean(line), "another new word in it: the book, cut to the line"
    for own in (None, False):
        [(said, _ws)] = _mined(tmp_path, monkeypatch, lang, speech, [word], pressed=own)
        assert [t for _lo, _hi, t in said] == [speech], "Connect's own pick, its own swap: as before"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_pressed_audiobook_line_that_no_cue_can_be_written_for_goes_as_the_book(tmp_path, monkeypatch, lang):
    # why: a copy that can't be written sends the whole subtitle, and the card would hold the whole speech again
    word, chosen, after, _new, _easy = CASES[lang]
    line = chosen.format("")
    [(said, _ws)] = _mined(tmp_path, monkeypatch, lang, line, [word], pressed=True)
    [(_lo, _hi, text)] = said
    assert text.strip("“") == _pressed_text(line), "its own cue: the page's letters"
    [(said, _ws)] = _mined(tmp_path, monkeypatch, lang, f"<i>{line.rstrip('。')}…</i>", [word], pressed=True)
    assert said[0][2] == text, "the subtitle's other marks never reach the card"
    piece = line[1:]
    [(said, _ws)] = _mined(tmp_path, monkeypatch, lang, piece, [word], pressed=True)
    assert said is None, "a cue with only a piece of the line: the card would lose the rest"
    monkeypatch.setattr(lineup, "lines_only", lambda subtitle, words, folder: subtitle)
    [(said, _ws)] = _mined(tmp_path, monkeypatch, lang, line + after, [word], pressed=True)
    assert said is None


@pytest.mark.parametrize("picked, want", [
    ('{"words": [{"word": "職人", "reading": "ショクニン", "room": [0, 7]}]}', {900: {"room": [0, 7], "sides": None, "line_text": None}}),
    ('{"words": [{"word": "職人", "reading": "ショクニン", "room": 7}]}', {}), ('{"words": 5}', {}), ("[1]", {}), ("{", {}),
    (None, {}), ("no column", {})])
def test_a_pick_that_cant_be_read_or_an_older_ledger_judges_no_card(tmp_path, picked, want):
    # why: an older Surasura's ledger keeps no pick: read as busy, Card sound would wait for it for good
    import sqlite3
    from app.connect.ledger import rooms
    path = str(tmp_path / "ledger.sqlite")
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY" + (")" if picked == "no column" else ", picked TEXT)"))
    conn.execute("CREATE TABLE outcomes (job_id INTEGER, word TEXT, reading TEXT, outcome TEXT, note_id INTEGER)")
    conn.execute("INSERT INTO jobs VALUES (1)" if picked == "no column" else "INSERT INTO jobs VALUES (1, ?)",
                 () if picked == "no column" else (picked,))
    conn.execute("INSERT INTO outcomes VALUES (1, '職人', 'ショクニン', 'made', 900)")
    conn.commit()
    conn.close()
    assert rooms(path, list(range(1, 1200))) == want        # (more notes than one query takes)
