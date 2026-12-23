"""The journey's ▶ on a book's line, from its lined-up audiobook (BOOK-PLAY, 3.0.22; #806).

A learner reading a book with its audiobook paired and lined up saw no ▶ on any of the book's lines: the journey's ▶
took only a subtitle's or an audiobook transcript's lines, so a book's never reached a look-up. Now a book line the
line-up says plays from the cue that says it — in its own audio file, so an audiobook split in chapter files plays
each line from its own chapter (#806: one book, several files).

What a wrong answer would cost a learner: no ▶ on a book they have the audiobook of (the report); a ▶ on another
line's words (a neighbour's cue, or an mp3 whose bit rate varies: a browser seeks in one a second or two off); a ▶
on a book with no usable line-up; a whole audiobook's transcript read again on every render (the journey's speed).

Real data: a real EPUB of the suite's Japanese and Chinese sentences (`context_test.txt`), paired by a real look into a
real store with a folder of three chapter MP3s (Hon's helpers); the line-up is the sync's state as Connect keeps it,
each chapter's SRT of its own sentences. Two chapters are constant bit rate, the third variable (its Xing frame).
"""
import gzip
import json
import os
from unittest.mock import patch

import pytest

from app import journey_render as jr
from app import static_html_generator as gen
from app.connect import add_audio, lineup
from tests.test_audiobook_items import _audio_folder, _audio_items, _epub, _fit, _lines, _record
from tests.test_audiobook_transcripts import _srt
from tests.test_audiobooks import _mp3
from tests.test_journey_render_times import _facts
from tests.test_sources_scan import _drive, _empty, _look

TITLE = {"ja": "星屑の剣士になりたくて！", "zh": "星尘剑士物语"}


def _book(language, tmp_path, lined=True):
    """The EPUB and its audiobook (three chapter MP3s, the first two constant bit rate) paired by a real look; lined
    up (`lined`: the sync's DONE state, grade A, each chapter's SRT of three or four of the book's sentences) or not.
    -> {rel: a part's rel path, lines, files, srts, key}"""
    store, _data_dir = _empty(language)
    src = _drive("driveA")
    title = TITLE[language]
    epub = _epub(os.path.join(src, "Books", f"{title}.epub"), title, language)
    files = _audio_folder(os.path.join(src, "Books", title), title, _fit(language))
    with store:
        _look(store, language, store.add_source(src), first=True)
        [item] = _audio_items(store)
        rec = _record(store, item["id"])
        parts = add_audio.book_items(store, epub)
        rel = store.item(parts[0])["rel_path"]
    assert rec["book"]["epub"] == os.path.abspath(epub) and parts
    for path in files[:2]:                      # (after the pairing: its lengths were read from the Xing frames)
        _mp3(path, cbr_bytes=4170)
    lines = _lines(language)
    said = [lines[0:4], lines[4:7], lines[8:11]]           # (the 8th sentence is in the book, never in its audiobook)
    srts = [_srt(str(tmp_path / "lineup" / f"{n:02d}.srt"), chapter) for n, chapter in enumerate(said, 1)]
    key = rec["book"]["key"]
    if lined:
        lineup.write(key, {"status": lineup.DONE, "key": key, "grade": "A",
                           "files": [{"audio_file": a, "subtitle_file": s, "status": "synced", "units": {}}
                                     for a, s in zip(files, srts)]})
    return {"rel": rel, "lines": lines, "files": files, "srts": srts, "key": key, "rec": rec}


def _render(tmp_path, language, book, shown, settings=None, store_facts=False):
    """The journey's render of one word a line of `shown` (each said in the book's first part). `store_facts`: the
    store's own facts, read as the window's render reads them (the part's item on its source row), else a stand-in's."""
    results = tmp_path / "results"
    results.mkdir(parents=True, exist_ok=True)
    rel = book["rel"]
    source_map = {rel: {"name": rel.rsplit("/", 1)[-1], "type": "epub", "abs": rel}}
    words = []                                  # each line's word: two of its characters no other row has
    for line in shown:
        words.append(next(line[i:i + 2] for i in range(len(line) - 1) if line[i:i + 2] not in words))
    rows = [{"Sequence": n, "Source File": rel.rsplit("/", 1)[-1], "Word": word, "Orth": word, "Forms": word,
             "Reading": "", "Occurrences (File)": 2.0, "Count (High)": 1.0, "Count (Low)": 0.0,
             "Context 1": line, "Src 1": rel} for n, (word, line) in enumerate(zip(words, shown), 1)]
    stats = [{"File": rel.rsplit("/", 1)[-1]}]
    with patch.object(gen, "RESULTS_DIR", str(results)), patch.object(gen, "_load_source_map", lambda: source_map):
        return jr.render(language, rows, stats=stats, settings=settings or {}, facts=None if store_facts else _facts({}),
                         stamp="s")


def _lines_of(out):
    """{line text: (its source row's play, start, end, the row's kind)} as the chunks carry them."""
    found = {}
    for chunk in out.chunks:
        data = json.loads(gzip.decompress(chunk).decode("utf-8"))
        for word in data["w"]:
            for line in word[9] or ():
                line = line + [None] * (4 - len(line))
                row = data["src"][line[1]]
                found[line[0]] = (row[3], line[2], line[3], row[1])
    return found


def _cue(srt, line):
    [(start, end)] = [(s, e) for s, e, t in lineup.srt_cues(srt) if t == line]
    return start, end


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_lined_up_book_line_plays_from_its_own_chapter_file_at_its_cue(tmp_path, language):
    """#806's case: a line the second chapter says plays from 02.mp3 at that cue; one the first says, from 01.mp3 —
    two rows of one part, each its own file. The third chapter is VBR: no ▶ (never the words around the line). A line
    the audiobook never says gets none."""
    book = _book(language, tmp_path)
    first, second, third, unsaid = book["lines"][3], book["lines"][5], book["lines"][9], book["lines"][7]
    out = _render(tmp_path, language, book, [first, second, third, unsaid])
    got = _lines_of(out)
    dirs = out.head["dirs"]
    assert len(dirs) == 1 and dirs[0] == gen.pathlib.Path(os.path.dirname(book["files"][0])).as_uri().rstrip("/")
    assert got[first] == ("0/01.mp3",) + _cue(book["srts"][0], first) + ("epub",)
    assert got[second] == ("0/02.mp3",) + _cue(book["srts"][1], second) + ("epub",)
    assert got[third] == ("", None, None, "epub")           # 03.mp3 varies its bit rate
    assert got[unsaid] == ("", None, None, "epub")


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_book_with_no_usable_line_up_renders_byte_for_byte_as_before(tmp_path, language):
    """Paired but never lined up: every line as before the change — no ▶, no time, the same chunks as a render that
    never asks for a book's lines — and no memo written."""
    book = _book(language, tmp_path, lined=False)
    shown = [book["lines"][3], book["lines"][5]]
    out = _render(tmp_path / "a", language, book, shown)
    with patch.object(gen, "BOOK_TYPES", ()):
        before = _render(tmp_path / "b", language, book, shown)
    assert out.chunks == before.chunks and out.head["dirs"] == before.head["dirs"] == []
    assert all(v[:3] == ("", None, None) for v in _lines_of(out).values())
    assert not (tmp_path / "a" / "results" / gen.BOOK_LINES_MEMO).exists()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_the_audio_switch_off_gives_a_book_line_no_play(tmp_path, language):
    """*Play a line's own audio* off (`line_player`): no book line is looked up, as no subtitle line is."""
    book = _book(language, tmp_path)
    with patch("app.services.play.book_lines", side_effect=AssertionError("looked up")):
        out = _render(tmp_path, language, book, [book["lines"][3]], settings={"line_player": False})
    assert _lines_of(out)[book["lines"][3]][:3] == ("", None, None)


def test_a_second_render_reads_no_transcript_and_a_changed_chapter_is_read_again(tmp_path):
    """The speed rule: the line-up's SRTs are read for a line the memo lacks, never again while its files are as they
    were; a chapter re-synced (its SRT rewritten) is read again and its new times given."""
    book = _book("ja", tmp_path)
    line = book["lines"][5]
    first = _lines_of(_render(tmp_path, "ja", book, [line]))[line]
    with patch.object(lineup, "srt_cues", side_effect=AssertionError("a transcript read")):
        again = _lines_of(_render(tmp_path, "ja", book, [line]))[line]
    assert again == first
    shifted = [book["lines"][5], book["lines"][6], book["lines"][4]]     # the chapter re-synced: other cues
    _srt(book["srts"][1], shifted)
    os.utime(book["srts"][1], ns=(1, 10 ** 18))                 # (a time no earlier write had)
    moved = _lines_of(_render(tmp_path, "ja", book, [line]))[line]
    assert moved[0] == "0/02.mp3" and moved[1:3] == _cue(book["srts"][1], line) != first[1:3]


def test_span_plays_a_line_said_over_two_cues_from_the_first_to_the_last(tmp_path):
    """A book line the narrator's sync split in two cues (each MIN_CHARS or longer) plays both, never a neighbour; a
    row never runs on into the next file."""
    lines = _lines("ja")
    long = lines[4] + lines[5]                  # one line of the book, two cues of the sync's
    assert min(len(lineup.clean(lines[4])), len(lineup.clean(lines[5]))) >= lineup.MIN_CHARS
    cues = [lineup.Cue("a.mp3", "a.srt", 1.0, 2.0, lineup.clean(lines[0])),
            lineup.Cue("a.mp3", "a.srt", 2.0, 3.0, lineup.clean(lines[4])),
            lineup.Cue("a.mp3", "a.srt", 3.0, 4.5, lineup.clean(lines[5])),
            lineup.Cue("a.mp3", "a.srt", 4.5, 6.0, lineup.clean(lines[3]))]
    assert lineup.span(long, cues) == ("a.mp3", 2.0, 4.5)
    other_file = cues[:2] + [lineup.Cue("b.mp3", "b.srt", 0.0, 1.5, lineup.clean(lines[5]))]
    assert lineup.span(long, other_file) == ("a.mp3", 2.0, 3.0)
    assert lineup.span(lines[0], cues) == ("a.mp3", 1.0, 2.0) and lineup.span("", cues) is None


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_chapter_file_gone_since_its_line_up_gives_its_lines_no_play(tmp_path, language):
    """Review (failures 1): a chapter file deleted or moved after the line-up — no ▶ that plays nothing, the memo
    never trusted over the disk: the line-up's own gate (`lineup.lined`, as Connect's cut) reads a line-up with a file
    away as not usable now, so none of the book's lines plays until it is back (or lined up again)."""
    book = _book(language, tmp_path)
    first, second = book["lines"][3], book["lines"][5]
    _render(tmp_path, language, book, [first, second])          # (the memo holds both lines)
    os.remove(book["files"][1])
    got = _lines_of(_render(tmp_path, language, book, [first, second]))
    assert got[second][:3] == ("", None, None) and got[first][:3] == ("", None, None)
    assert lineup.lined(book["rec"]) is None


def test_a_memo_of_another_shape_is_placed_again_never_trusted(tmp_path):
    """Review (failures 3): a memo entry whose lines aren't the shape `book_lines` writes (a hand edit, an older
    build) — its stamp still matching — is placed again from the line-up and written back whole."""
    book = _book("ja", tmp_path)
    line = book["lines"][5]
    _render(tmp_path, "ja", book, [line])
    path = tmp_path / "results" / gen.BOOK_LINES_MEMO
    memo = json.loads(path.read_text(encoding="utf-8"))
    [key] = memo
    for bad in (["not", "a", "dict"], {line: ["02.mp3", "x", None]}, {line: True}, {line: 1}):
        memo[key]["parts"][book["rel"]]["lines"] = bad
        path.write_text(json.dumps(memo, ensure_ascii=False), encoding="utf-8")
        got = _lines_of(_render(tmp_path, "ja", book, [line]))[line]
        assert got[0] == "0/02.mp3" and got[1:3] == _cue(book["srts"][1], line), bad
        kept = json.loads(path.read_text(encoding="utf-8"))[key]["parts"][book["rel"]]
        assert kept["lines"][line][0] == book["files"][1]


def test_a_memo_an_older_build_placed_is_placed_again_by_the_newer_rule(tmp_path):
    """LINEUP-NEAREST: a learner's memo kept by a build that placed lines by the older rule (its stamp the files' alone,
    the files unchanged since) — a line it put on another line's cue would keep that ▶ until the audiobook changed.
    The stamp carries the rule (`lineup.PLACE_RULE`): such an entry is placed again, once. LINEUP-CUE (rule 3): a memo
    LINEUP-NEAREST's build kept (rule 2: a line's short first clause cut off) is placed again too; and PLAY-PLACE (rule 4)
    one that knew a line by its words alone, whatever part it stood in ("lines", no "parts")."""
    book = _book("ja", tmp_path)
    line = book["lines"][5]
    _render(tmp_path, "ja", book, [line])
    path = tmp_path / "results" / gen.BOOK_LINES_MEMO
    memo = json.loads(path.read_text(encoding="utf-8"))
    [key] = memo
    files, stats, rule = json.loads(memo[key]["stamp"])
    assert rule == lineup.PLACE_RULE
    for older in ([files, stats], [files, stats, 2], [files, stats, 3]):   # (before LINEUP-NEAREST; its; LINEUP-CUE's)
        memo[key]["stamp"] = json.dumps(older, ensure_ascii=False)          # (the stamp as the older build wrote it)
        memo[key].pop("parts")
        memo[key]["lines"] = {line: [book["files"][0], 1.0, 2.0]}           # (another line's cue, as it placed it)
        path.write_text(json.dumps(memo, ensure_ascii=False), encoding="utf-8")
        got = _lines_of(_render(tmp_path, "ja", book, [line]))[line]
        assert got[0] == "0/02.mp3" and got[1:3] == _cue(book["srts"][1], line), older
        memo = json.loads(path.read_text(encoding="utf-8"))
        assert memo[key]["parts"][book["rel"]]["lines"][line][0] == book["files"][1] and "lines" not in memo[key]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_an_audiobook_moved_since_its_line_up_plays_from_where_the_store_holds_it_now(tmp_path, language):
    """Mutant M12: the line-up keeps the chapter files where they were when it synced; the store's record is where
    they are now (a folder moved, a drive letter changed) — ▶ plays from the record's file, by place, as Connect's cut
    (`Steps.lined_up`) takes it, never from the line-up's old path (gone: no ▶ at all)."""
    book = _book(language, tmp_path)
    old = [str(tmp_path / "moved-from" / os.path.basename(f)) for f in book["files"]]
    state = lineup.read(book["key"])
    lineup.write(book["key"], dict(state, files=[dict(f, audio_file=o) for f, o in zip(state["files"], old)]))
    second = book["lines"][5]
    got = _lines_of(_render(tmp_path, language, book, [second]))
    assert got[second] == ("0/02.mp3",) + _cue(book["srts"][1], second) + ("epub",)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_book_line_marked_silent_keeps_its_mark_with_its_own_play_row(tmp_path, language):
    """Mutant M17: a line the list marked silent (SPEC 4.5) is matched by its source's rel path — a book line that
    plays now has its own row key ("<rel>\\0<where>"), and the mark must still find it."""
    book = _book(language, tmp_path)
    second = book["lines"][5]
    with patch.object(jr, "silent_lines", lambda results_dir, settings: {(book["rel"], second)}):
        out = _render(tmp_path, language, book, [second])
    marks = {}
    for chunk in out.chunks:
        for word in json.loads(gzip.decompress(chunk).decode("utf-8"))["w"]:
            for line in word[9] or ():
                marks[line[0]] = (line[2], line[4] if len(line) > 4 else None)
    assert marks[second] == (_cue(book["srts"][1], second)[0], 1)


def test_book_lines_places_with_one_listener_a_render(tmp_path, monkeypatch):
    """LINEUP-CUE: the render hands `span` the pause listener (a shared cue's edge snapped to the pause), one a render
    (each stretch read once, ffmpeg looked for once)."""
    book = _book("ja", tmp_path)
    made, seen, span = [], [], lineup.span
    monkeypatch.setattr(lineup, "listener", lambda settings=None: made.append(object()) or made[-1])
    monkeypatch.setattr(lineup, "span", lambda line, found, hear=None, sides=None:
                        seen.append(hear) or span(line, found, hear, sides))
    _render(tmp_path, "ja", book, book["lines"][4:6])
    assert len(made) == 1 and seen and all(h is made[0] for h in seen)
