"""The level's "about every N hours" from each file's real length (HOURS-REAL, 3.0.22; TheForge
tracks/engine/work/hours-real/SPEC.md).

Why these matter: the readout charged 18 minutes for every file, so a library of short book parts read as if every
6-minute part were an episode (Rare "every 85 hours" for a learner whose real hours make it ~28). Now each file counts
its own length — a subtitle's last line on screen, a downloaded transcript's header (else its sidecar), a book part's
characters at the learner's reading speed — read once by the reader at index time into the token store's `lengths`,
and a store from before gets them from a one-time back-fill. What a wrong answer would cost: a sign timed to 9:59:59
making a 10-hour episode; a kept or set-aside file counted; a changed file's old length counted; a store from before
reading zero hours (or a gap) until its back-fill; a rebuilt-from-kept-text file losing its times; a Generate's text,
words or run signature moving (none may: no ENGINE_REVISION, no SCHEMA_VERSION). Real data: tests/Test Resources/ja|zh.
"""
import json
import os
import shutil

import pytest

from app import analyzer, settings_manager, word_selection as ws
from app import token_index as ti
from tests.test_library_store_support import roots

RES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Test Resources")
SRT = os.path.join(RES, "ja", "placed_episode.srt")
ASS = os.path.join(RES, "ja", "library_episode.ass")
BOOK = os.path.join(RES, "ja", "books", "split_2x")
TRANSCRIPT_TEXT = os.path.join(RES, "ja", "runaway_transcript.txt")
ZH_SRT = os.path.join(RES, "zh", "night_market.srt")
ZH_TEXT = os.path.join(RES, "zh", "chinese_text_1.txt")


@pytest.fixture(autouse=True)
def _a_run():
    analyzer.SANITIZE_JA = True             # as analyzer.main sets it (conftest restores the global)


def _srt_expected(path):
    """An .srt's length worked out the slow, obvious way (pysrt's cues): the latest moment a cue is on screen, each held
    a minute at most."""
    import pysrt
    subs = pysrt.open(path, encoding="utf-8-sig")
    return max(min(s.end.ordinal, s.start.ordinal + 60_000) for s in subs) / 1000


def _facts(path, language):
    facts = {}
    text = analyzer.extract_text(path, language, facts)
    return text, facts


# --- each source's length ------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("path, language", [(SRT, "ja"), (ZH_SRT, "zh")])
def test_a_subtitle_counts_its_last_line_on_screen(path, language):
    """An .srt (ja and zh) is spoken, its length the latest moment a cue shows — the reader's and the raw file's the
    same (the back-fill reads the raw file)."""
    _text, facts = _facts(path, language)
    assert facts["spoken"] is True
    assert facts["seconds"] == pytest.approx(_srt_expected(path))
    assert analyzer.file_length(path, language) == (True, facts["seconds"])


def test_an_ass_counts_dialogue_only_and_a_sign_to_9_59_59_is_held_a_minute(tmp_path):
    """An .ass reads Dialogue events only: a Comment timed past the end adds nothing, and a sign Dialogue running from
    0:00:05 to 9:59:59 (the 'forever' end typesetters write) counts as one minute on screen, never a 10-hour file."""
    _text, facts = _facts(ASS, "ja")
    assert facts["spoken"] is True and facts["seconds"] == pytest.approx(130.0)     # its last line ends at 0:02:10.00
    with open(ASS, encoding="utf-8-sig") as f:
        content = f.read()
    extra = ("Comment: 0,0:30:00.00,0:31:00.00,Default,,0,0,0,,翻訳メモ：ここは後で直す\n"
             "Dialogue: 0,0:00:05.00,9:59:59.00,Sign,,0,0,0,,{\\an8}図書館\n")
    copy = tmp_path / "library_episode_signs.ass"
    copy.write_text(content.rstrip("\n") + "\n" + extra, encoding="utf-8")
    text, facts2 = _facts(str(copy), "ja")
    assert facts2["seconds"] == pytest.approx(130.0)
    assert analyzer.file_length(str(copy), "ja") == (True, pytest.approx(130.0))
    assert "翻訳メモ" not in text                       # (the Comment is no text either, as before)
    # A Dialogue-shaped line in a section after [Events] is no event (parse_ass reads [Events] alone too)
    after = tmp_path / "library_episode_after.ass"
    after.write_text(content.rstrip("\n") + "\n\n[Fonts]\nDialogue: 0,0:40:00.00,0:41:00.00,Default,,0,0,0,,外\n",
                     encoding="utf-8")
    assert analyzer.file_length(str(after), "ja") == (True, pytest.approx(130.0))


def test_a_sign_starting_past_five_hours_reads_as_no_times(tmp_path):
    """A file whose latest line is past 5 hours is read as no times (Minutes per file counts it), not as a long one."""
    path = tmp_path / "far.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:03,000\nおはよう。\n\n2\n06:00:00,000 --> 06:00:02,000\nまたね。\n",
                    encoding="utf-8")
    _text, facts = _facts(str(path), "ja")
    assert facts["spoken"] is True and facts["seconds"] is None


def _transcript(tmp_path, duration, cues=None, name="video"):
    """A downloaded transcript: runaway_transcript.txt's real text under the downloader's own header (build_text),
    `duration` its header's length; `cues` a sidecar's [[text, second]] when given."""
    downloader = pytest.importorskip("modules.youtube_downloader.downloader")
    with open(TRANSCRIPT_TEXT, encoding="utf-8") as f:
        body = f.read()
    info = {"title": "パン屋さんに聞いてみた", "channel": "森のパン工房", "upload_date": "20261101",
            "duration_string": duration, "webpage_url": "https://www.youtube.com/watch?v=abcdefghijk"}
    path = tmp_path / f"{name}.txt"
    path.write_text(downloader.build_text(info, body, "ja", "manual"), encoding="utf-8")
    if cues is not None:
        (tmp_path / f"{name}.surasura.json").write_text(json.dumps({"cues": cues}, ensure_ascii=False),
                                                        encoding="utf-8")
    return str(path)


@pytest.mark.parametrize("duration, seconds", [("12:34", 754.0), ("1:02:03", 3723.0), ("45", 45.0)])
def test_a_transcript_counts_its_headers_length(tmp_path, duration, seconds):
    path = _transcript(tmp_path, duration)
    text, facts = _facts(path, "ja")
    assert facts["spoken"] is True and facts["seconds"] == seconds
    assert analyzer.file_length(path, "ja") == (True, seconds)
    assert text == analyzer.extract_text(path, "ja")


def test_a_transcript_with_no_length_in_its_header_reads_its_sidecar_then_none(tmp_path):
    """No duration in the header: the sidecar's last cue second + 5; no sidecar either: spoken with no times."""
    with_sidecar = _transcript(tmp_path, "", cues=[["醍醐味ってどこにあるのかな", 3], ["パン作り", 95]], name="a")
    assert _facts(with_sidecar, "ja")[1]["seconds"] == 100.0
    assert analyzer.file_length(with_sidecar, "ja") == (True, 100.0)
    bare = _transcript(tmp_path, "", name="b")
    facts = _facts(bare, "ja")[1]
    assert facts["spoken"] is True and facts["seconds"] is None
    assert analyzer.file_length(bare, "ja") == (True, None)


def _chars_of(path, language):
    """A text's characters as a book counts them: its sentences' text, whitespace out (the slow way: every char)."""
    tok = analyzer.JapaneseTokenizer(library=False) if language == "ja" else analyzer.ChineseTokenizer()
    return sum(1 for s_text, _t in tok.tokenize_sentences(analyzer.extract_text(path, language))
               for ch in s_text if not ch.isspace())


@pytest.mark.parametrize("language, path", [("ja", os.path.join(BOOK, "蜘蛛の糸_01.txt")),
                                            ("ja", os.path.join(BOOK, "蜘蛛の糸_02.txt")), ("zh", ZH_TEXT)])
def test_a_book_part_counts_its_characters_crlf_and_lf_alike(tmp_path, language, path):
    """A book part (CRLF, as the importer writes it) and the same part with LF: one character count, whitespace out,
    read (spoken False, no times)."""
    with open(path, "rb") as f:
        raw = f.read()
    lf = tmp_path / ("lf_" + os.path.basename(path))
    lf.write_bytes(raw.replace(b"\r\n", b"\n"))
    tokenize = ti.make_tokenizer(language)
    got = []
    for one in (path, str(lf)):
        result = tokenize(one)
        assert result["length"] == {"seconds": None, "spoken": False}
        got.append(ti._chars(s for s, _t in result["sentences"]))
    assert got[0] == got[1] == _chars_of(path, language) > 0


def test_the_text_is_the_same_with_facts_and_without():
    """No ENGINE_REVISION: the reader's facts are a side channel — every resource's text is the same either way."""
    for language in ("ja", "zh"):
        folder = os.path.join(RES, language)
        for name in sorted(os.listdir(folder)):
            path = os.path.join(folder, name)
            if os.path.splitext(name)[1].lower() in (".srt", ".ass", ".ssa", ".txt", ".md"):
                assert analyzer.extract_text(path, language, {}) == analyzer.extract_text(path, language), name


# --- the store --------------------------------------------------------------------------------------------------- #
def _library(language, names):
    """Real files copied into the test root's data folder: {name: path}."""
    data_dir, _u = roots(language)
    out = {}
    for name, source in names.items():
        path = os.path.join(data_dir, "HighPriority", "作品", name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        shutil.copy2(source, path)
        out[name] = path
    return out


def _store(tmp_path, language):
    return ti.open_store(language, str(tmp_path / f"store_{language}.db"))


def _row(store, path):
    return store.conn.execute("SELECT seconds, chars, spoken FROM lengths WHERE path=?", (ti._norm(path),)).fetchone()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_reconcile_writes_lengths_and_the_read_sums_counted_files_only(tmp_path, language):
    """Counted: a subtitle and a text. Kept and set aside: another of each — never in the sums."""
    sub, text = (SRT, os.path.join(BOOK, "蜘蛛の糸_01.txt")) if language == "ja" else (ZH_SRT, ZH_TEXT)
    other_sub = ASS if language == "ja" else os.path.join(RES, "zh", "repeated_lines.zh.srt")
    other_text = os.path.join(BOOK, "蜘蛛の糸_02.txt") if language == "ja" else os.path.join(RES, "zh",
                                                                                           "traditional_news.txt")
    files = _library(language, {"ep.srt": sub, "part.txt": text, "kept" + os.path.splitext(other_sub)[1]: other_sub,
                                "aside.txt": other_text})
    store = _store(tmp_path, language)
    try:
        store.reconcile([files["ep.srt"], files["part.txt"]], ti.make_tokenizer(language),
                        kept=[files["kept" + os.path.splitext(other_sub)[1]]], aside=[files["aside.txt"]],
                        data_dir=roots(language)[0], workers=1)
        seconds = _srt_expected(sub)
        chars = _row(store, files["part.txt"])[1]
        assert _row(store, files["ep.srt"]) == (pytest.approx(seconds), _row(store, files["ep.srt"])[1], 1)
        assert _row(store, files["aside.txt"])[2] == 0 and _row(store, files["aside.txt"])[1] > 0   # (it has its row)
        assert store.lengths() == {"timed_seconds": pytest.approx(seconds), "untimed_spoken": 0, "chars": chars,
                                   "missing": 0}
        assert not store.lengths_missing()
    finally:
        store.close()


def test_a_transcript_with_no_length_counts_as_an_episode_never_by_its_characters(tmp_path):
    """A downloaded transcript whose header names no length and with no sidecar is spoken with no times: it counts at
    Episode length (untimed_spoken), and its characters never add reading time."""
    path = _transcript(tmp_path, "", name="no_length")
    assert analyzer.file_length(path, "ja") == (True, None)
    files = _library("ja", {"ep.srt": SRT, "talk.txt": path})
    store = _store(tmp_path, "ja")
    try:
        store.reconcile(list(files.values()), ti.make_tokenizer("ja"), workers=1)
        assert _row(store, files["talk.txt"])[1] > 0           # (it has characters)
        lengths = store.lengths()
        assert lengths["untimed_spoken"] == 1 and lengths["chars"] == 0 and lengths["missing"] == 0
        assert lengths["timed_seconds"] == pytest.approx(_srt_expected(SRT))
    finally:
        store.close()


def test_a_changed_file_reads_as_missing_until_it_is_read_again(tmp_path):
    files = _library("ja", {"ep.srt": SRT, "part.txt": os.path.join(BOOK, "蜘蛛の糸_01.txt")})
    store = _store(tmp_path, "ja")
    try:
        tokenize = ti.make_tokenizer("ja")
        store.reconcile(list(files.values()), tokenize, workers=1)
        before = store.lengths()
        with open(files["part.txt"], "a", encoding="utf-8") as f:
            f.write("そして、また朝が来た。\n")
        # The store's row still has the old stamp; reading it as missing needs the row's stamp moved — a reconcile:
        store.conn.execute("UPDATE files SET size = size + 1 WHERE path = ?", (ti._norm(files["part.txt"]),))
        store.conn.commit()
        stale = store.lengths()
        assert stale["missing"] == 1 and stale["chars"] == 0 and stale["timed_seconds"] == before["timed_seconds"]
        store.reconcile(list(files.values()), tokenize, workers=1)
        after = store.lengths()
        assert after["missing"] == 0 and after["chars"] > before["chars"]
    finally:
        store.close()


def test_a_store_from_before_reads_todays_hours_then_the_real_ones_after_one_back_fill(tmp_path):
    """A store made before `lengths` (its rows, no table): every counted file reads as missing — the readout's hours
    exactly today's (files × Minutes per file) — and the indexer's back-fill (cached texts + the raw files' times, no
    tokenizer) gives the same lengths a fresh read does."""
    files = _library("ja", {"ep.srt": SRT, "ep2.ass": ASS, "part.txt": os.path.join(BOOK, "蜘蛛の糸_01.txt")})
    store = _store(tmp_path, "ja")
    tokenize = ti.make_tokenizer("ja")
    store.reconcile(list(files.values()), tokenize, workers=1)
    fresh = {p: _row(store, p) for p in files.values()}
    store.conn.execute("DROP TABLE lengths")
    store.conn.commit()
    store.close()
    store = _store(tmp_path, "ja")               # (the table back, empty: `_add_counted`)
    try:
        lengths = store.lengths()
        assert lengths == {"timed_seconds": 0.0, "untimed_spoken": 0, "chars": 0, "missing": 3}
        freqs = ti.preview_frequencies(store, "ja", roots("ja")[1])
        assert freqs["lengths"] == lengths
        avg = freqs["total_tokens"] / store.file_count()
        today = ws.band_previews({k: v for k, v in freqs.items() if k != "lengths"}, avg_file_tokens=avg)
        now = ws.band_previews(freqs, avg_file_tokens=avg)
        for band in ws.BANDS_ORDER:
            assert now[band]["hours_between"] == pytest.approx(today[band]["hours_between"])
        assert store.lengths_missing()
        assert store.backfill_lengths("ja") == 3
        assert {p: _row(store, p) for p in files.values()} == {
            p: (pytest.approx(r[0]) if r[0] is not None else None, r[1], r[2]) for p, r in fresh.items()}
        assert not store.lengths_missing() and store.backfill_lengths("ja") == 0
        assert store.lengths()["missing"] == 0
    finally:
        store.close()


def test_the_back_fill_works_in_batches_and_drops_rows_whose_file_left(tmp_path):
    files = _library("ja", {"a.srt": SRT, "b.srt": os.path.join(RES, "ja", "phrases_sample.srt"),
                            "c.txt": os.path.join(BOOK, "蜘蛛の糸_02.txt")})
    store = _store(tmp_path, "ja")
    try:
        store.reconcile(list(files.values()), ti.make_tokenizer("ja"), workers=1)
        store.conn.execute("INSERT INTO lengths VALUES('c:\\gone.srt', 1.0, 10, 30.0, 5, 1)")
        store.conn.execute("DELETE FROM lengths WHERE path != 'c:\\gone.srt'")
        store.conn.commit()
        assert store.backfill_lengths("ja", limit=2) == 2         # a full batch: there may be more
        assert store.backfill_lengths("ja", limit=2) == 1
        assert store.backfill_lengths("ja", limit=2) == 0
        assert store.conn.execute("SELECT COUNT(*) FROM lengths").fetchone()[0] == 3    # (the gone file's row went)
    finally:
        store.close()


def test_a_file_read_back_from_its_rebuilt_text_keeps_its_length(tmp_path):
    """A counted file gone from the disk keeps its row; its text is kept rebuilt from the cached sentences (no times).
    A wipe (a new tokenizer identity) reads it back from that text: its length row, read from the file, stays."""
    files = _library("ja", {"ep.srt": SRT})
    store = _store(tmp_path, "ja")
    data_dir = roots("ja")[0]
    try:
        tokenize = ti.make_tokenizer("ja")
        store.reconcile([files["ep.srt"]], tokenize, build_signature="one", data_dir=data_dir, workers=1)
        row = _row(store, files["ep.srt"])
        os.remove(files["ep.srt"])
        store.reconcile([files["ep.srt"]], tokenize, build_signature="one", data_dir=data_dir, workers=1)
        assert store._kept_text(data_dir).held()[ti._norm(files["ep.srt"])] is True      # (rebuilt)
        store.reconcile([files["ep.srt"]], tokenize, build_signature="two", data_dir=data_dir, workers=1)
        assert _row(store, files["ep.srt"]) == row and row[0] == pytest.approx(_srt_expected(SRT))
        assert store.lengths()["timed_seconds"] == pytest.approx(row[0])
    finally:
        store.close()


def test_an_empty_store_reads_no_hours(tmp_path):
    store = _store(tmp_path, "zh")
    try:
        assert store.lengths() == {"timed_seconds": 0.0, "untimed_spoken": 0, "chars": 0, "missing": 0}
        assert not store.lengths_missing() and store.backfill_lengths("zh") == 0
        assert ti.preview_frequencies(store, "zh", roots("zh")[1]) is None
        assert ws.library_hours(store.lengths()) == 0.0
    finally:
        store.close()


def test_the_lengths_read_walks_the_covering_index_and_the_primary_key(tmp_path):
    """The level read's one statement reads no blob page: the counted files through `files_head`, each length by
    its primary key."""
    store = _store(tmp_path, "ja")
    try:
        plan = " ".join(r[-1] for r in store.conn.execute(
            "EXPLAIN QUERY PLAN SELECT TOTAL(l.seconds) FROM files f LEFT JOIN lengths l ON l.path = f.path AND "
            "l.mtime = f.mtime AND l.size = f.size WHERE f.counted = 1"))
        assert "COVERING INDEX files_head" in plan and "SEARCH l USING PRIMARY KEY" in plan, plan
    finally:
        store.close()


# --- the formula ------------------------------------------------------------------------------------------------- #
FREQS = {"total_tokens": 200_000, "known_tokens": 120_000,
         "unknown": [(f"w{i}|w", c) for i, c in enumerate([90, 40, 22, 12, 9, 6, 4, 3, 2, 2, 1])]}


def test_the_hours_are_the_librarys_real_hours_over_the_floor_words_uses():
    lengths = {"timed_seconds": 46 * 3600.0, "untimed_spoken": 3, "chars": 3_000_000, "missing": 2}
    for cpm, mpf in ((300, 18), (200, 24), (450, 10)):
        hours = 46 + 5 * mpf / 60 + 3_000_000 / cpm / 60
        assert ws.library_hours(lengths, mpf, cpm) == pytest.approx(hours)
        previews = ws.band_previews(dict(FREQS, lengths=lengths), avg_file_tokens=100, minutes_per_file=mpf,
                                    chars_per_minute=cpm)
        for band in ws.BANDS_ORDER:
            floor = ws.band_floor_count(band, FREQS["total_tokens"])
            assert previews[band]["hours_between"] == pytest.approx(hours / floor)
            # the rest of the numbers are the word counts' alone
            assert {k: v for k, v in previews[band].items() if k != "hours_between"} == \
                {k: v for k, v in ws.preview(FREQS, band, avg_file_tokens=100).items() if k != "hours_between"}


def test_without_lengths_the_hours_are_todays_bit_for_bit():
    """An old caller (no "lengths"): today's formula, the same floats."""
    for band in ws.BANDS_ORDER:
        old = ws.preview(FREQS, band, avg_file_tokens=85.5, minutes_per_file=18)
        assert ws.band_previews(FREQS, avg_file_tokens=85.5, minutes_per_file=18)[band] == old
        occ = old["floor_ppm"] / 1_000_000 * 85.5
        assert old["hours_between"] == (18 / 60.0) / occ


@pytest.mark.parametrize("cpm", [0, -5, "fast", None])
def test_a_reading_speed_that_is_no_speed_reads_as_the_default(cpm):
    lengths = {"timed_seconds": 0.0, "untimed_spoken": 0, "chars": 90_000, "missing": 0}
    assert ws.library_hours(lengths, 18, cpm) == pytest.approx(90_000 / ws.DEFAULT_CHARS_PER_MINUTE / 60)


def test_no_hours_reads_as_no_time():
    zero = {"timed_seconds": 0.0, "untimed_spoken": 0, "chars": 0, "missing": 0}
    assert all(p["hours_between"] is None for p in ws.band_previews(dict(FREQS, lengths=zero)).values())


# --- the setting ------------------------------------------------------------------------------------------------- #
def test_reading_speed_moves_no_run():
    """Placed `neither`: the run signature is the same at any reading speed, and the same as with the key left out
    (the signature of every settings.json from before is unmoved)."""
    base = settings_manager.load_settings()
    sigs = set()
    for value in (None, 120, 300, 700):
        settings = json.loads(json.dumps(base))
        if value is None:
            settings["logic"]["selection"].pop("chars_per_minute", None)
        else:
            settings["logic"]["selection"]["chars_per_minute"] = value
        sigs.add(analyzer.settings_signature(settings, "ja"))
    assert len(sigs) == 1


def test_a_generates_automatic_rarity_reads_no_lengths(tmp_path, monkeypatch):
    """The analyzer's own preview read asks none (it picks by word counts): a Generate does no extra work."""
    files = _library("ja", {"ep.srt": SRT})
    store = _store(tmp_path, "ja")
    try:
        store.reconcile(list(files.values()), ti.make_tokenizer("ja"), workers=1)
        asked = []
        monkeypatch.setattr(ti.Store, "lengths", lambda self: asked.append(1) or {})
        assert "lengths" not in ti.preview_frequencies(store, "ja", roots("ja")[1], lengths=False)
        assert not asked
    finally:
        store.close()


def test_the_analyzers_own_preview_read_asks_no_lengths():
    """Automatic rarity's read in a Generate (main's nested `_floor_count`) passes lengths=False: the run does no extra
    work for the readout's hours. Read from the source: the call sits inside main."""
    import inspect
    import re
    calls = re.findall(r"preview_frequencies\(([^)]*)\)", inspect.getsource(analyzer))
    assert calls and all("lengths=False" in call for call in calls), calls


def test_the_back_fill_is_the_indexers_and_a_store_missing_lengths_asks_for_it(tmp_path, monkeypatch):
    """`chores.index_needed` says yes for a store with rows missing a length (once), so the indexer runs its
    back-fill; with every row filled it says no again."""
    from app.services import chores
    store = _store(tmp_path, "ja")
    store.close()
    monkeypatch.setattr(ti, "store_path_for", lambda language: str(tmp_path / "store_ja.db"))
    calls = []
    monkeypatch.setattr(ti.Store, "lengths_missing", lambda self: calls.append(1) or True)
    monkeypatch.setattr(ti.Store, "needs_reconcile", lambda self, files, **more: False)
    monkeypatch.setattr(ti.Store, "get_cached_known", lambda self, *a, **k: ("known", "lemmas"))
    monkeypatch.setattr(ti.Store, "get_meta", lambda self, key: ti.build_signature("ja", script="asis"))
    assert chores.index_needed("ja", "asis") is True and calls


# --- the index check can't loop ------------------------------------------------------------------------------------ #
def _never_timed_library(tmp_path):
    """A library of files that can never have times, each a kind the back-fill must still close: a subtitle with no
    times, one whose only line is past 5 hours, an empty subtitle, an empty text, an unreadable book (an .epub that is
    no zip), and a real book part and episode beside them. The indexer's own folders (test_indexer.py's pattern)."""
    high = tmp_path / "data" / "ja" / "HighPriority" / "作品"
    high.mkdir(parents=True)
    shutil.copy2(SRT, high / "ep.srt")
    shutil.copy2(os.path.join(BOOK, "蜘蛛の糸_01.txt"), high / "part.txt")
    (high / "no_times.srt").write_text("おはようございます。\n今日はいい天気ですね。\n", encoding="utf-8")
    (high / "far.srt").write_text("1\n06:00:00,000 --> 06:00:02,000\nまたね。\n", encoding="utf-8")
    (high / "empty.srt").write_bytes(b"")
    (high / "empty.txt").write_bytes(b"")
    (high / "broken.epub").write_bytes("これは本ではない。".encode("utf-8"))
    uf = tmp_path / "User Files" / "ja"
    uf.mkdir(parents=True)
    (uf / "KnownWord.json").write_text(json.dumps({"words": [{"dictForm": "今日", "knownStatus": "KNOWN"}]},
                                                  ensure_ascii=False), encoding="utf-8")
    return high


def _as_the_window(tmp_path, call):
    """`call()` with the indexer's and the window's check's paths on `tmp_path`, argv as the indexer's process has it
    (the token store is the conftest's isolated one for both)."""
    import sys
    from unittest.mock import patch

    def gdp(lang=None):
        return str(tmp_path / "data" / lang) if lang else str(tmp_path / "data")

    def gufp(lang=None):
        return str(tmp_path / "User Files" / lang) if lang else str(tmp_path / "User Files")
    with patch("app.path_utils.get_data_path", side_effect=gdp), \
            patch("app.path_utils.get_user_files_path", side_effect=gufp), \
            patch.object(sys, "argv", ["indexer.py", "--language", "ja"]):
        return call()


def test_files_that_can_never_have_a_length_still_close_the_index_check(tmp_path, monkeypatch):
    """The window launches the indexer while `index_needed` says yes, and it says yes while any row lacks a length:
    a file that never gets one would launch the indexer at every focus, forever. One indexer run closes it — a fresh
    library, and a store from before whose back-fill meets a file gone from the disk and one whose read raises."""
    from app import indexer
    from app.services import chores
    high = _never_timed_library(tmp_path)
    _as_the_window(tmp_path, indexer.main)
    store = ti.open_store("ja")
    try:
        assert not store.lengths_missing()
        assert store.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0] == \
            store.conn.execute("SELECT COUNT(*) FROM lengths").fetchone()[0]
    finally:
        store.close()
    assert _as_the_window(tmp_path, lambda: chores.index_needed("ja", "asis")) is False

    # A store from before: no lengths. One file has left the disk, one raises on its read (a fault the back-fill can
    # never get past: the same each time).
    store = ti.open_store("ja")
    store.conn.execute("DROP TABLE lengths")
    store.conn.commit()
    store.close()
    assert _as_the_window(tmp_path, lambda: chores.index_needed("ja", "asis")) is True   # (the lengths alone)
    os.remove(high / "far.srt")
    real = analyzer.file_length

    def raising(path, language="ja"):
        if path.endswith("no_times.srt"):
            raise RuntimeError("a fault in the read")
        return real(path, language)
    monkeypatch.setattr(analyzer, "file_length", raising)
    assert _as_the_window(tmp_path, lambda: chores.index_needed("ja", "asis")) is True
    _as_the_window(tmp_path, indexer.main)
    assert _as_the_window(tmp_path, lambda: chores.index_needed("ja", "asis")) is False
    store = ti.open_store("ja")
    try:
        assert not store.lengths_missing() and store.backfill_lengths("ja") == 0
        assert store.lengths()["missing"] == 1                  # (the fault's row: unread, today's minutes)
        assert _row(store, str(high / "no_times.srt")) == (None, 0, ti._UNREAD)
        # A counted row whose file is gone (a library store keeps it counting until the learner decides): the
        # back-fill alone, as it meets it, closes it too (unread: read again next run).
        store.conn.execute("DROP TABLE lengths")
        store.conn.commit()
        store.close()
        store = ti.open_store("ja")
        os.remove(high / "ep.srt")
        rows = store.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0]
        assert store.backfill_lengths("ja") == rows and not store.lengths_missing()
        assert _row(store, str(high / "ep.srt")) == (None, _row(store, str(high / "ep.srt"))[1], ti._UNREAD)
    finally:
        store.close()


def test_a_file_the_back_fill_couldnt_read_is_read_again_by_the_next_run(tmp_path, monkeypatch):
    """A file that can't be opened during the back-fill (its drive unplugged, the file held) is marked unread: the
    level counts it as missing (today's number) and the index check never asks for it (no loop). The next indexer run,
    started for any other reason, reads it again: its real length once it can be read."""
    from app import indexer
    from app.services import chores
    high = _never_timed_library(tmp_path)
    for gone in ("gone.srt", "gone.txt"):            # a file that isn't there raises: never "no times"
        with pytest.raises(OSError):
            analyzer.file_length(str(high / gone), "ja")
    _as_the_window(tmp_path, indexer.main)
    store = ti.open_store("ja")
    store.conn.execute("DROP TABLE lengths")         # a store from before
    store.conn.commit()
    store.close()
    real = analyzer.file_length

    def held(path, language="ja"):
        if path.endswith("ep.srt"):
            raise PermissionError("the drive is unplugged")
        return real(path, language)
    monkeypatch.setattr(analyzer, "file_length", held)
    _as_the_window(tmp_path, indexer.main)
    assert _as_the_window(tmp_path, lambda: chores.index_needed("ja", "asis")) is False   # (no loop)
    _as_the_window(tmp_path, indexer.main)          # a run while it is still unplugged: still unread
    store = ti.open_store("ja")
    try:
        assert _row(store, str(high / "ep.srt"))[2] == ti._UNREAD and store.lengths()["missing"] == 1
        assert not store.lengths_missing() and store.retry_unread("ja") == 1
    finally:
        store.close()

    # The drive is back; a new episode starts the indexer.
    monkeypatch.setattr(analyzer, "file_length", real)
    shutil.copy2(ASS, high / "ep2.ass")
    assert _as_the_window(tmp_path, lambda: chores.index_needed("ja", "asis")) is True
    _as_the_window(tmp_path, indexer.main)
    store = ti.open_store("ja")
    try:
        assert _row(store, str(high / "ep.srt"))[0::2] == (pytest.approx(_srt_expected(SRT)), 1)
        assert store.lengths()["missing"] == 0 and store.retry_unread("ja") == 0
    finally:
        store.close()
    assert _as_the_window(tmp_path, lambda: chores.index_needed("ja", "asis")) is False


def test_a_cue_with_a_long_fraction_counts_and_a_huge_number_never_raises(tmp_path):
    """A 4-digit fraction (some tools write one) is still a cue: its first 3 digits are the ms. A number longer than
    int's digit limit can't make the reader raise: the file reads, its times as far as they make sense."""
    path = tmp_path / "frac.srt"
    path.write_text("1\n00:00:01,0000 --> 00:01:30,5000\nおはよう。\n\n2\n00:00:00,000 --> 00:00:02,000\nまたね。\n",
                    encoding="utf-8")
    assert analyzer.file_length(str(path), "ja") == (True, 61.0)        # held a minute: 1 s + 60 s
    huge = tmp_path / "huge.srt"
    huge.write_text("1\n" + "9" * 5000 + ":00:01,000 --> 00:00:03,000\n今日は。\n", encoding="utf-8")
    text, facts = _facts(str(huge), "ja")
    assert facts["spoken"] is True and facts["seconds"] == 3.0     # (a start past its end: the end counts)
    head = ["題", "森のパン工房 | 2026-11-01 | " + "9" * 5000, "Captions: manual", "", "", ""]
    assert analyzer.transcript_seconds(head) is None


def test_a_lengths_read_that_fails_leaves_the_counts_and_todays_hours(tmp_path, monkeypatch):
    """The level's counts don't hang on the hours: a lengths read that fails gives the preview without them, which
    reads today's hours (Minutes per file)."""
    import sqlite3
    files = _library("ja", {"ep.srt": SRT})
    store = _store(tmp_path, "ja")
    try:
        store.reconcile(list(files.values()), ti.make_tokenizer("ja"), workers=1)

        def broken(self):
            raise sqlite3.OperationalError("database disk image is malformed")
        monkeypatch.setattr(ti.Store, "lengths", broken)
        freqs = ti.preview_frequencies(store, "ja", roots("ja")[1])
        assert freqs is not None and "lengths" not in freqs and freqs["total_tokens"] > 0
    finally:
        store.close()
