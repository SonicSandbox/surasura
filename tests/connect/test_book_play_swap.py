"""⇄ and *Add now* on a book's line (BOOK-PLAY step 2, 3.0.22; #806), with or without an audiobook (BOOK-LINE).

The journey's ▶ plays a lined-up book's line from its own chapter file (step 1); its ⇄ and *Add now* were still
refused with *"it has no time in its file"* — the door only knew a subtitle's lines, and the time the page now sends
for a book line (`<item>:<ms>`) names no line at all in an audiobook split in chapter files: every file's times start
at 0, so one part's id can match a cue in each. Now the door finds a book's line by its item and its text
(`door_routes._book_line` → `swap.book_line`: is it a line of the book's own text?), asks Swap with
`b<item>` and the text, and Swap's look finds it again by both — Connect's job on the part then makes its card with
the narrator's clip, as every lined-up book's card is cut (`lineup.split`).

What each test holds still, the learner's flow over the real door, store, ledger and line-up:
  - a lined-up book's line pressed (⇄ or *Add now*) is asked from that very line, and Swap's look queues the part's
    job with it — the narrator's own chapter cuts it, a VBR chapter's line too (⇄ cuts; only ▶ seeks);
  - the page's time is never read for a book: a line of chapter 2 sent with chapter 1's first cue's time is still
    chapter 2's line;
  - BOOK-LINE: a book with no audiobook, one not lined up yet, and a line its audiobook never says are asked too — the
    press was refused there while Connect's own job made such a card from the same volume: its card is the book's (the
    sentence card), now, its sound *Card sound*'s; only a line no longer in the book's text is *gone*; a store busy
    just now is *busy*.

What a wrong answer costs: ⇄ refused on every line of a book the learner has the audiobook of (the report); a card made
from a line they didn't press, or with another line's voice; a press held for hours while an audiobook is listened to.
Real data: the suite's Japanese and Chinese sentences (`context_test.txt`) in a real EPUB, paired with a real folder of
three chapter MP3s by a real look (step 1's `_book`).
"""
import pytest

from app import cues
from app.connect import door_routes, library, lineup, pick, runner, sentences, sound_source, swap
from tests import cli_helpers as h
from tests.connect.test_kantan_sl_swap import Anki, _lists, ledger  # noqa: F401  (`ledger`: the fixture)
from tests.connect.test_lineup import _record_miner
from tests.connect.test_sound_source import MAPPING
from tests.connect.test_swap_time import _post, _settings, opened  # noqa: F401  (`opened`: the fixture)
from tests.test_journey_render_book_play import _book


def _ready(language, tmp_path, lined=True):
    """The book (step 1's: three chapters, the third VBR, the 8th sentence never said) with Connect on -> (book, its
    first part's item id)."""
    book = _book(language, tmp_path, lined=lined)
    h.write_settings(target_language=language, connect_enabled=True)
    _lists(language)
    from tests import connect_helpers as c
    with c.store(language) as s:
        item = next(i for i in s.ids("now") if s.item(i)["rel_path"] == book["rel"])
    return book, item


def _word(line):
    """A word of the line: two of its characters (the ask records the word; Known / Ignored lists are empty)."""
    return next(line[i:i + 2] for i in range(len(line) - 1) if line[i:i + 2].strip() and lineup.clean(line[i:i + 2]))


def _asked(ledger):
    if not ledger.conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'swaps'").fetchone():
        return []
    return swap._rows(ledger, "1 = 1")


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_lined_up_book_line_pressed_is_asked_from_that_line_and_queued_on_its_part(tmp_path, ledger, language,
                                                                                    opened):
    # why: #806's book — the learner presses ⇄ on a line the second chapter says; the card must come from that very
    # line of the part, its clip from 02.mp3 (the chapter that says it), and the page must say nothing of a video
    book, item = _ready(language, tmp_path)
    line = book["lines"][5]
    word = _word(line)
    got = _post(opened, "swap/queue", language, {"word": word, "line_id": f"{item}:1000", "item": item,
                                                 "line": line, "at": 1})
    assert got.get("queued") is True and got.get("video") is None, got
    [row] = _asked(ledger)
    assert (row["line_id"], row["line"], row["state"]) == (swap.book_line_id(item), line, swap.ASKED)
    swap.look(runner.Steps(_settings()), ledger, language, anki=Anki(), files=5)
    [row] = _asked(ledger)
    assert (row["state"], row["item_id"], row["line"]) == (swap.QUEUED, item, line), row
    job = ledger.job_by_id(row["job_id"])
    assert job["item_id"] == item and job["kind"] == "swap"
    # Connect's cut of a lined-up book's card (`lineup.split`): this line's word goes as chapter 2's audio episode
    groups, rest = lineup.split([{"word": word, "surface": word, "line_text": line}], lineup.read(book["key"]))
    assert not rest and list(groups) == [(book["files"][1], book["srts"][1])]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_pages_time_never_names_a_book_line_its_text_does(tmp_path, ledger, language, opened):
    # why: every chapter's times start at 0 — chapter 1's first cue's time sent with a chapter-3 line (a VBR chapter:
    # no ▶ there, but ⇄ cuts) must still ask for the chapter-3 line, never chapter 1's; *Add now* takes the same path
    book, item = _ready(language, tmp_path)
    first_start = lineup.srt_cues(book["srts"][0])[0][0]
    line = book["lines"][9]
    got = _post(opened, "card/make", language, {"word": _word(line), "line_id": f"{item}:{round(first_start * 1000)}",
                                                "item": item, "line": line, "at": 1})
    assert got.get("asked") is True, got
    [row] = _asked(ledger)
    assert (row["line_id"], row["line"]) == (swap.book_line_id(item), line)
    assert swap._resolve_line_id(runner.Steps(_settings()), language, row["line_id"], line=row["line"]) == (item, line)


def _unpaired(language):
    """The same book with no audiobook at all: its pairing taken off, as *Not this book's audiobook* leaves it."""
    from tests import connect_helpers as c
    from tests.test_audiobook_items import _audio_items
    with c.store(language) as s:
        [audio] = _audio_items(s)
        assert s.pair_audiobook(audio["id"], None)
        assert not library.paired_parts(s)


def _pressed_to_its_job(opened, ledger, language, item, line, route="swap/queue"):
    """The learner's press over the door, then Connect's next look -> (the runner's steps, the swap's job)."""
    got = _post(opened, route, language, {"word": _word(line), "line_id": "p1a2b3c4d", "item": item, "line": line,
                                          "at": 1})
    assert got.get("ok") and got.get("error") is None, got
    steps = runner.Steps(_settings())
    swap.look(steps, ledger, language, anki=Anki(), files=5)
    [row] = _asked(ledger)
    assert (row["state"], row["item_id"], row["line"]) == (swap.QUEUED, item, line), row
    return steps, ledger.job_by_id(row["job_id"])


def _picks(steps, job, language, line):
    """What the job's pick is handed and sends: the swap's own record (`swap.spec_of`) over the part's text as Connect
    reads it (`cues.reading`), its word named by the reading -> the picked words."""
    read, tokens = cues.reading(steps.subtitle(language, job), language)
    spec = swap.spec_of(job["id"], language)
    said = next(t for t in tokens if sentences.norm_line(read[t.cue].text) == sentences.norm_line(line)
                and len(t.lemma) > 1)
    return pick.pick(read, tokens, language, lambda key: False, listed={}, swap=dict(spec, word=said.lemma,
                                                                                     reading=said.reading))["words"]


@pytest.mark.parametrize("route", ["swap/queue", "card/make"])
@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_line_of_a_book_with_no_audiobook_is_made_as_connects_own_job_makes_it(tmp_path, ledger, language, opened,
                                                                                 route):
    # why: BOOK-LINE — the press said it needs a lined-up audiobook while the same volume's cards were being made with
    # none. Now: asked, a job on the part, no question and no wait before it, its word sent from that very line as the
    # book's sentence, and Card sound then owns its voice (Japanese the AI voice's turn, Chinese none)
    book, item = _ready(language, tmp_path, lined=False)
    _unpaired(language)
    _record_miner()                                     # (an Anki Miner that lines books up: the book's question is due)
    line = book["lines"][5]
    steps, job = _pressed_to_its_job(opened, ledger, language, item, line, route)
    source = steps.reading(language, job)
    assert source and source[1], "a part of an EPUB: the case the audiobook question is asked for"
    own = {"id": 990, "item_id": item, "kind": "mine"}
    with pytest.raises(runner.Wait):                    # the book's own mining still asks its one question...
        runner._line_up(steps, ledger, language, own, source)
    assert runner._line_up(steps, ledger, language, job, source) is None       # ... the pressed card never waits for it
    [word] = _picks(steps, job, language, line)
    # that very line, never the book's 「冒険！」 / 「冒险。」 that sits inside it
    assert sentences.norm_line(word["line_text"]) == sentences.norm_line(line)
    # the learner's own choice, ⇄ and *Add now* alike: never held for its other new words (every word is new here)
    assert job["kind"] == "swap" and word["other_new"] > 0, word
    note = {"noteId": 501, "fields": {"Expression": {"value": word["word"]}, "Sentence": {"value": word["line_text"]},
                                      "SentenceAudio": {"value": ""}}}
    got = sound_source.plan(language, [note], MAPPING, steps)[501]
    assert (got.kind, got.why) == (sound_source.NONE, sound_source.AI if language == "ja" else sound_source.SILENT)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_line_of_a_book_not_lined_up_yet_is_made_now_and_add_sound_gives_it_the_narrator_later(tmp_path, ledger,
                                                                                                language, opened,
                                                                                                monkeypatch):
    # why: BOOK-LINE's lean (PROVISIONAL) — one pressed card never waits hours while an audiobook is listened to; once
    # the book is lined up, Card sound finds the narrator's line for the card made meanwhile
    book, item = _ready(language, tmp_path, lined=False)
    _record_miner()
    line = book["lines"][5]
    steps, job = _pressed_to_its_job(opened, ledger, language, item, line)
    monkeypatch.setattr(lineup, "start_sync", lambda *a, **k: pytest.fail("a press started a line-up"))
    monkeypatch.setattr(steps, "line_up", lambda *a, **k: pytest.fail("a press waits for the line-up"))
    assert runner._line_up(steps, ledger, language, job, steps.reading(language, job)) is None
    assert not ledger.needs(language, listed=False), "nothing asked of the learner"
    lineup.write(book["key"], {"status": lineup.DONE, "key": book["key"], "grade": "A", "files": [
        {"audio_file": a, "subtitle_file": s, "status": "synced", "units": {}}
        for a, s in zip(book["files"], book["srts"])]})
    from tests import connect_helpers as c
    with c.store(language) as s:                        # (the made card, as the job's end records it)
        library.record_batch(s, item, {_word(line): [501]}, None, 1)
    note = {"noteId": 501, "fields": {"Expression": {"value": _word(line)}, "Sentence": {"value": line},
                                      "SentenceAudio": {"value": ""}}}
    got = sound_source.plan(language, [note], MAPPING, steps)[501]
    assert got.kind == sound_source.AUDIOBOOK and got.cue.audio == book["files"][1]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_line_its_audiobook_never_says_is_made_as_the_books_card_and_one_said_keeps_the_narrator(tmp_path, ledger,
                                                                                                  language, opened):
    # why: the audiobook skips a line: Connect's own job makes that word's card from the book (`lineup.split`'s rest);
    # so does the press. The job still gets the line-up, so a line it does say is cut from the narrator as before
    book, item = _ready(language, tmp_path)
    _record_miner()
    unsaid, said = book["lines"][7], book["lines"][5]
    steps, job = _pressed_to_its_job(opened, ledger, language, item, unsaid)
    lined = runner._line_up(steps, ledger, language, job, steps.reading(language, job))
    assert lined and lined["key"] == book["key"], "a usable line-up is the job's, as for the book's own"
    word = _word(unsaid)
    assert lineup.split([{"word": word, "surface": word, "line_text": unsaid}], lined) == (
        {}, [{"word": word, "surface": word, "line_text": unsaid}])
    word = _word(said)
    groups, rest = lineup.split([{"word": word, "surface": word, "line_text": said}], lined)
    assert not rest and list(groups) == [(book["files"][1], book["srts"][1])]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_line_no_longer_in_the_books_text_is_gone_and_the_log_names_the_word_and_the_book(tmp_path, ledger, language,
                                                                                          opened, caplog):
    # why: the one refusal left for a book's line — the journey older than the library; never a card from another line.
    # The log says which word and which book: a report of a refused press named neither
    book, item = _ready(language, tmp_path)
    caplog.set_level("INFO", logger="surasura-cli")
    gone = "この台詞はどこにもない。" if language == "ja" else "这句话哪里都没有。"
    for line_id in ("p1a2b3c4d", f"{item}:1000"):
        got = _post(opened, "swap/queue", language, {"word": gone[:2], "line_id": line_id, "item": item,
                                                     "line": gone, "at": 1})
        assert (got.get("kind"), got.get("error")) == ("gone", door_routes.GONE), got
    assert not _asked(ledger)
    said = [r.getMessage() for r in caplog.records if "refused" in r.getMessage()]
    assert len(said) == 2 and all(gone[:2] in m and repr(book["rel"]) in m for m in said), said
    steps = runner.Steps(_settings())
    assert swap._resolve_line_id(steps, language, swap.book_line_id(item), line=gone) is None
    assert swap._resolve_line_id(steps, language, swap.book_line_id(item)) is None


def test_a_line_shown_in_the_learners_script_is_asked_as_the_book_writes_it(tmp_path, ledger, opened):
    # why: the journey shows a Chinese book in the learner's script; the pick compares the ask with the file's own
    # writing, so an ask in the other script would silently take another line
    from app import zh_script
    book, item = _ready("zh", tmp_path, lined=False)
    h.write_settings(target_language="zh", connect_enabled=True, zh_script="t")
    line = next(x for x in book["lines"] if zh_script.convert(x, "t") != x)
    shown = zh_script.convert(line, "t")
    got = _post(opened, "swap/queue", "zh", {"word": _word(shown), "line_id": "p1a2b3c4d", "item": item,
                                             "line": shown, "at": 1})
    assert got.get("queued") is True, got
    [row] = _asked(ledger)
    assert row["line"] == line


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_book_line_pressed_while_the_store_is_busy_says_press_again(tmp_path, ledger, language, opened, monkeypatch):
    # why: edge case — the book's part is found through the library store; a store busy with another save just now is
    # no refusal and no line gone (J-FIX's rule): the learner presses again, nothing is asked
    book, item = _ready(language, tmp_path)
    line = book["lines"][5]

    def busy(steps, lang, item_id, text):
        raise runner.Wait(runner.LIBRARY_BUSY)
    monkeypatch.setattr(swap, "book_line", busy)
    got = _post(opened, "swap/queue", language, {"word": _word(line), "line_id": "p1a2b3c4d", "item": item,
                                                 "line": line, "at": 1})
    assert (got.get("kind"), got.get("error")) == ("busy", door_routes.BUSY), got
    assert not _asked(ledger)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_book_ask_looked_at_while_the_store_is_busy_waits_for_the_next_look(tmp_path, ledger, language, opened,
                                                                            monkeypatch):
    # why: review (failures 4) — a store busy at Swap's look is no line gone: the ask stays asked for the line the
    # learner pressed, never handed to the picker for another line; the next look queues it from that line
    book, item = _ready(language, tmp_path)
    line = book["lines"][5]
    assert _post(opened, "swap/queue", language, {"word": _word(line), "line_id": "p1a2b3c4d", "item": item,
                                                  "line": line, "at": 1}).get("queued") is True
    real = swap.book_line

    def busy(steps, lang, item_id, text):
        raise runner.Wait(runner.LIBRARY_BUSY)
    monkeypatch.setattr(swap, "book_line", busy)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: pytest.fail("the picker was asked"))
    swap.look(runner.Steps(_settings()), ledger, language, anki=Anki(), files=5)
    [row] = _asked(ledger)
    assert (row["state"], row["item_id"]) == (swap.ASKED, None), row
    monkeypatch.setattr(swap, "book_line", real)
    swap.look(runner.Steps(_settings()), ledger, language, anki=Anki(), files=5)
    [row] = _asked(ledger)
    assert (row["state"], row["item_id"], row["line"]) == (swap.QUEUED, item, line), row


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_book_file_held_open_just_now_is_busy_never_a_line_gone_or_another_line(tmp_path, ledger, language, opened,
                                                                                  monkeypatch):
    # why: review — the press now reads the book's own file; one held by another program (a scan, a sync) was answered
    # *it has no time in its file*, and at Swap's look the ask went to the picker for another line
    from app import analyzer
    book, item = _ready(language, tmp_path)
    line, real = book["lines"][5], analyzer.extract_text
    body = {"word": _word(line), "line_id": "p1a2b3c4d", "item": item, "line": line, "at": 1}

    def held(*args, **kwargs):
        raise PermissionError(13, "The process cannot access the file")
    monkeypatch.setattr(analyzer, "extract_text", held)
    got = _post(opened, "swap/queue", language, body)
    assert (got.get("kind"), got.get("error")) == ("busy", door_routes.BUSY), got
    assert not _asked(ledger)
    monkeypatch.setattr(analyzer, "extract_text", real)
    assert _post(opened, "swap/queue", language, body).get("queued") is True
    monkeypatch.setattr(analyzer, "extract_text", held)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: pytest.fail("the picker was asked"))
    swap.look(runner.Steps(_settings()), ledger, language, anki=Anki(), files=5)
    assert [r["state"] for r in _asked(ledger)] == [swap.ASKED]


def test_send_report_shows_a_book_asks_line_as_its_new_sentence_only_once_picked():
    # why: review (state 1) — a book line's ask holds its text from the ask on; Send report's *new* sentence is the
    # picked line's, as for every swap (a waiting ask shows none), never a card not made
    line = "星屑の剣士は夜明け前に旅立った。"
    assert swap._report_sentences({"line": line, "state": swap.ASKED, "line_id": "b7"}, {}) == (None, None)
    for state in (swap.QUEUED, swap.MADE, swap.WAITS):
        assert swap._report_sentences({"line": line, "state": state, "line_id": "b7"}, {})[1] == swap._report_text(line)
    assert swap._report_sentences({"line": line, "state": swap.ASKED, "line_id": "3:1000"}, {})[1] == \
        swap._report_text(line)                 # (a subtitle line's: as before)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_line_not_a_books_goes_the_time_path_and_a_books_line_asks_nothing_of_its_audiobook(tmp_path, language):
    # why: mutant M1 — the audiobook's own transcript line (its item waits for audio, not a book) must reach the time
    # path untouched (None); a book's line is the book's whatever became of its audiobook (BOOK-LINE)
    from tests import connect_helpers as c
    from tests.test_audiobook_items import _audio_items
    book, item = _ready(language, tmp_path)
    steps = runner.Steps(_settings())
    with c.store(language) as s:
        [audio] = _audio_items(s)
    assert swap.book_line(steps, language, audio["id"], book["lines"][5]) is None
    assert swap.book_line(steps, language, item, book["lines"][5]) == (item, book["lines"][5])
    _unpaired(language)
    assert swap.book_line(steps, language, item, book["lines"][5]) == (item, book["lines"][5])
