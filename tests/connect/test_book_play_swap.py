"""⇄ and *Add now* on a book's line, from its lined-up audiobook (BOOK-PLAY step 2, 3.0.22; #806).

The journey's ▶ plays a lined-up book's line from its own chapter file (step 1); its ⇄ and *Add now* were still
refused with *"it has no time in its file"* — the door only knew a subtitle's lines, and the time the page now sends
for a book line (`<item>:<ms>`) names no line at all in an audiobook split in chapter files: every file's times start
at 0, so one part's id can match a cue in each. Now the door finds a book's line by its item and its text
(`door_routes._book_line` → `swap.book_line`: the line-up's own gate, `lineup.reach` / `said`), asks Swap with
`b<item>` and the text, and Swap's look finds it again by both — Connect's job on the part then makes its card with
the narrator's clip, as every lined-up book's card is cut (`lineup.split`).

What each test holds still, the learner's flow over the real door, store, ledger and line-up:
  - a lined-up book's line pressed (⇄ or *Add now*) is asked from that very line, and Swap's look queues the part's
    job with it — the narrator's own chapter cuts it, a VBR chapter's line too (⇄ cuts; only ▶ seeks);
  - the page's time is never read for a book: a line of chapter 2 sent with chapter 1's first cue's time is still
    chapter 2's line;
  - a book with no usable line-up, and a line its audiobook never says, are refused in their own plain words (never
    *no time in its file*), nothing asked; a store busy just now is *busy*.

What a wrong answer costs: ⇄ refused on every line of a book the learner has the audiobook of (the report); a card made
from a line they didn't press, or with another line's voice; a card that will never have a voice said *queued*.
Real data: the suite's Japanese and Chinese sentences (`context_test.txt`) in a real EPUB, paired with a real folder of
three chapter MP3s by a real look (step 1's `_book`).
"""
import pytest

from app.connect import door_routes, lineup, runner, swap
from tests import cli_helpers as h
from tests.connect.test_kantan_sl_swap import Anki, _lists, ledger  # noqa: F401  (`ledger`: the fixture)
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


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_book_not_lined_up_and_a_line_its_audiobook_never_says_are_refused_in_their_own_words(tmp_path, ledger,
                                                                                              language, opened):
    # why: the message must say why — the old *no time in its file* told the learner nothing about a book; and a card
    # that could never get the narrator's voice is never asked
    book, item = _ready(language, tmp_path)
    unsaid = book["lines"][7]                   # (in the book, never in its audiobook)
    got = _post(opened, "swap/queue", language, {"word": _word(unsaid), "line_id": "p1a2b3c4d", "item": item,
                                                 "line": unsaid, "at": 1})
    assert (got.get("kind"), got.get("error")) == ("refused", door_routes.NOT_SAID), got
    lineup.write(book["key"], {"status": lineup.NONE, "key": book["key"]})     # the line-up gone (a re-sync)
    line = book["lines"][5]
    for body in ({"line_id": "p1a2b3c4d"}, {"line_id": f"{item}:1000"}):
        got = _post(opened, "swap/queue", language, dict(body, word=_word(line), item=item, line=line, at=1))
        assert (got.get("kind"), got.get("error")) == ("refused", door_routes.NO_BOOK_LINEUP), (body, got)
    assert not _asked(ledger)
    # and Swap's look of an ask made before the line-up went never cuts it from a line no audiobook says now
    assert swap._resolve_line_id(runner.Steps(_settings()), language, swap.book_line_id(item), line=line) is None
    assert swap._resolve_line_id(runner.Steps(_settings()), language, swap.book_line_id(item)) is None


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
def test_a_line_not_a_books_goes_the_time_path_and_a_book_unpaired_is_refused_as_not_lined_up(tmp_path, language,
                                                                                            monkeypatch):
    # why: mutants M1 / M2 — the audiobook's own transcript line (its item waits for audio, not a book) must reach the
    # time path untouched (None: never "not lined up"); a book whose audiobook was unpaired since says why, never the
    # time path's *no time in its file*
    from app.connect import library
    from tests import connect_helpers as c
    from tests.test_audiobook_items import _audio_items
    book, item = _ready(language, tmp_path)
    steps = runner.Steps(_settings())
    with c.store(language) as s:
        [audio] = _audio_items(s)
    assert swap.book_line(steps, language, audio["id"], book["lines"][5]) is None
    assert swap.book_line(steps, language, item, book["lines"][5]) == (item, book["lines"][5])
    monkeypatch.setattr(library, "paired_parts", lambda store: {})
    assert swap.book_line(steps, language, item, book["lines"][5]) == swap.BOOK_UNLINED
