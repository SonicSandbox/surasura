"""M1 (05-manga-mokuro.md, 2026-11-28): a `.mokuro` volume is a book — read as Anki Miner 3.13.0 reads it (its pages, its
blocks: `mokuro_source.py`), split into parts of about 20 pages, each part's record holding its pages, and taken in by
the look as an EPUB is. Every `.mokuro` is built here from the repository's own lines (tests/Test Resources/), never
from a published manga.
"""
import json
import os
import time

import pytest

from app import library_store as ls
from app import path_utils, sources
from tests.test_library_store_support import RESOURCES
from tests.test_sources_scan import _drive, _empty, _fresh_module_state, _library_files, _look  # noqa: F401


def _lines(language, name="context_test.txt"):
    with open(os.path.join(RESOURCES, language, name), encoding="utf-8") as f:
        return [line.strip().lstrip("　") for line in f if line.strip()]


_JA = _lines("ja") + _lines("ja", os.path.join("books", "toshisyun_book.txt"))[2:]
_ZH = _lines("zh")


def _block(*lines):
    return {"box": [10, 10, 60, 200], "vertical": True, "font_size": 20, "lines": list(lines),
            "lines_coords": [[[0, 0], [1, 0], [1, 1], [0, 1]] for _ in lines]}


def _page(*blocks, n=1, img=None):
    return {"version": "0.2.5", "img_width": 1000, "img_height": 1500, "img_path": img or f"{n:03d}.jpg",
            "blocks": list(blocks)}


def _pages(count, language="ja", empty=()):
    """`count` pages, each holding one balloon of the language's next line (a page in `empty` holds none)."""
    lines = _JA if language == "ja" else _ZH
    return [_page(n=n) if n in empty else _page(_block(lines[n % len(lines)]), n=n) for n in range(1, count + 1)]


def _mokuro(path, pages, age=60, bom=False, **top):
    """A volume's `.mokuro` as mokuro 0.2 writes it (its required keys, then `pages`), its time `age` seconds back."""
    stem = os.path.splitext(os.path.basename(path))[0]
    data = {"version": "0.2.5", "title": "星の歌", "title_uuid": "0d7c3a1e-0000-4000-8000-000000000001",
            "volume": stem, "volume_uuid": "0d7c3a1e-0000-4000-8000-000000000002", "pages": pages}
    data.update(top)
    data = {k: v for k, v in data.items() if v is not None}
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8-sig" if bom else "utf-8", newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=False))
    t = time.time() - age
    os.utime(path, (t, t))
    return path


def _parts(path, language="ja"):
    from app import extract
    pages, why = extract.mokuro_pages(path, language)
    assert why is None, why
    return extract.page_split(pages)


def _lines_of(part):
    return [line for line in part.text.split("\n") if line]


def _page_of(part, offset):
    """The page `page_starts` gives the character at `offset` of the part's text."""
    return [n for n, at in part.chapter["page_starts"] if at <= offset][-1]


# --- 1 · the success path ---------------------------------------------------------------------------------------- #
def test_a_45_page_volume_is_two_parts_of_its_pages_each_balloon_a_line_and_two_columns_one_word(tmp_path):
    """45 pages: pages 1–23 and 24–45 (the longer part first); each block one line, in the file's order; a balloon's
    columns join with nothing (冒険の準 / 備は… → 準備, one line)."""
    pages = _pages(45)
    pages[4]["blocks"] = [_block("冒険の準", "備はできていますか？"), _block("冒険だ。")]
    parts = _parts(_mokuro(str(tmp_path / "星の歌 第01巻.mokuro"), pages))
    assert [p.chapter["pages"] for p in parts] == [[1, 23], [24, 45]]
    assert [p.chapter["by"] for p in parts] == ["pages", "pages"]
    assert "冒険の準備はできていますか？\n冒険だ。" in parts[0].text and "冒険の準\n" not in parts[0].text
    assert sum(len(_lines_of(p)) for p in parts) == 46
    for part in parts:
        first, last = part.chapter["pages"]
        assert [n for n, _at in part.chapter["page_starts"]] == list(range(first, last + 1))
        assert part.chapter["hrefs"] == [f"{n:03d}.jpg" for n in range(first, last + 1)]
        for n, at in part.chapter["page_starts"]:            # each page starts where its first balloon is written
            assert part.text[at:].startswith(pages[n - 1]["blocks"][0]["lines"][0])


def test_the_parts_are_about_20_pages_never_splitting_one_and_every_page_with_text_in_one():
    from app import extract
    for n, want in ((1, 1), (19, 1), (29, 1), (30, 2), (45, 2), (50, 3), (200, 10)):
        parts = extract.page_split([extract.Page(i, f"{i}.jpg", [_JA[i % len(_JA)]]) for i in range(1, n + 1)])
        assert len(parts) == want, n
        ranges = [p.chapter["pages"] for p in parts]
        assert ranges[0][0] == 1 and ranges[-1][1] == n
        assert all(a[1] + 1 == b[0] for a, b in zip(ranges, ranges[1:]))
        sizes = [b - a + 1 for a, b in ranges]
        assert sizes == sorted(sizes, reverse=True) and max(sizes) - min(sizes) <= 1


# --- 2 · sentence ends ------------------------------------------------------------------------------------------- #
def test_a_balloon_with_no_full_stop_ends_its_sentence_and_one_with_two_sentences_gives_two(tmp_path):
    from app import analyzer
    pages = [_page(_block("冒険する？", "今夜は冒険"), _block("冒険だ"), _block("冒険だ。冒険する？"), n=1)]
    part, = _parts(_mokuro(str(tmp_path / "v.mokuro"), pages))
    path = tmp_path / "part.txt"
    path.write_text(part.text, encoding="utf-8")
    said = [s for s, _tokens in analyzer.file_sentences(None, analyzer.JapaneseTokenizer(), str(path), "ja")]
    assert said == ["冒険する？", "今夜は冒険", "冒険だ", "冒険だ。", "冒険する？"]


# --- 3 · empty states -------------------------------------------------------------------------------------------- #
def test_pages_without_blocks_and_a_run_of_empty_pages_are_dropped_and_the_page_numbers_after_them_stay(tmp_path):
    pages = _pages(45, empty=set(range(1, 24)))
    pages[0].pop("blocks")                                  # no `blocks` at all
    pages[1]["blocks"] = []
    parts = _parts(_mokuro(str(tmp_path / "v.mokuro"), pages))
    assert [p.chapter["pages"] for p in parts] == [[24, 45]]
    assert parts[0].chapter["page_starts"][0] == [24, 0]


def test_a_part_keeps_its_blank_pages_in_its_range_but_gives_them_no_start(tmp_path):
    parts = _parts(_mokuro(str(tmp_path / "v.mokuro"), _pages(23, empty={1, 2, 10})))
    assert parts[0].chapter["pages"] == [1, 23] and len(parts[0].chapter["hrefs"]) == 23
    assert [n for n, _at in parts[0].chapter["page_starts"]] == [n for n in range(1, 24) if n not in (1, 2, 10)]


def test_a_volume_with_no_text_is_no_item_and_is_not_read_again_until_it_changes(monkeypatch):
    from app import extract
    language = "ja"
    store, data_dir = _empty(language)
    src = _drive("Manga")
    vol = _mokuro(os.path.join(src, "星の歌", "星の歌 第01巻.mokuro"), _pages(30, empty=set(range(1, 31))))
    assert sources.book_parts(vol, language) == (None, "text")
    read = []
    real = extract.mokuro_pages
    monkeypatch.setattr(extract, "mokuro_pages", lambda *a, **k: read.append(a[0]) or real(*a, **k))
    with store:
        root = store.add_source(src)
        assert _look(store, language, root, first=True)["added"] == 0 and len(read) == 1
        assert _look(store, language, root, full=True)["added"] == 0 and len(read) == 1
        _mokuro(vol, _pages(30), age=30)
        assert _look(store, language, root, full=True)["added"] == 2 and len(read) == 2


# --- 4 · the page count ------------------------------------------------------------------------------------------ #
def test_a_page_that_isnt_an_object_still_counts_so_the_next_page_keeps_anki_miners_number(tmp_path):
    pages = ["not a page", {"img_path": "002.jpg", "blocks": "not a list"}] + _pages(3)
    pages[4]["img_path"] = "005.jpg"
    parts = _parts(_mokuro(str(tmp_path / "v.mokuro"), pages))
    assert [n for n, _at in parts[0].chapter["page_starts"]] == [3, 4, 5]
    assert parts[0].chapter["hrefs"][:2] == [None, "002.jpg"] and parts[0].chapter["pages"] == [1, 5]


# --- 5 · nested folders, and 6 · missing images ------------------------------------------------------------------ #
@pytest.mark.parametrize("beside", ["folder", "cbz", "nothing"])
def test_a_volume_beside_its_pages_or_none_reads_the_same(tmp_path, beside):
    pages = _pages(30)
    plain = _parts(_mokuro(str(tmp_path / "a" / "v.mokuro"), pages))
    vol = _mokuro(str(tmp_path / "b" / "v.mokuro"), pages)
    if beside == "folder":
        os.makedirs(tmp_path / "b" / "v")
        (tmp_path / "b" / "v" / "001.jpg").write_bytes(b"\xff\xd8\xff\xe0 not a real jpeg")
    elif beside == "cbz":
        (tmp_path / "b" / "v.cbz").write_bytes(b"PK\x05\x06" + b"\0" * 18)
    assert [(p.text, p.chapter) for p in _parts(vol)] == [(p.text, p.chapter) for p in plain]


def test_volumes_in_a_series_folder_and_two_folders_down_are_one_title_each_of_their_parts(monkeypatch, language="ja"):
    from app import audiobooks
    opened = []
    real = audiobooks.epub_meta
    monkeypatch.setattr(audiobooks, "epub_meta", lambda path, *a, **k: opened.append(path) or real(path, *a, **k))
    store, data_dir = _empty(language)
    src = _drive("Manga")
    first = _mokuro(os.path.join(src, "星の歌", "星の歌 第01巻.mokuro"), _pages(45))
    os.makedirs(os.path.join(src, "星の歌", "星の歌 第01巻"))
    with open(os.path.join(src, "星の歌", "星の歌 第01巻", "001.jpg"), "wb") as f:
        f.write(b"\xff\xd8\xff\xe0 not a real jpeg")
    with open(os.path.join(src, "星の歌", "星の歌 第02巻.cbz"), "wb") as f:
        f.write(b"PK\x05\x06" + b"\0" * 18)
    second = _mokuro(os.path.join(src, "星の歌", "星の歌 第02巻.mokuro"), _pages(20))
    deep = _mokuro(os.path.join(src, "棚", "古い", "灯 第01巻.mokuro"), _pages(50))
    with store:
        result = _look(store, language, store.add_source(src), first=True)
        assert result["added"] == 2 + 1 + 3
        files = _library_files(data_dir)
        assert [f for f in files if not f.endswith(path_utils.SOURCE_MARKER)] == sorted(
            [f"Library/星の歌 第01巻/星の歌 第01巻_{n:02d}.txt" for n in (1, 2)] + ["Library/星の歌 第02巻/星の歌 第02巻.txt"]
            + [f"Library/灯 第01巻/灯 第01巻_{n:02d}.txt" for n in (1, 2, 3)])
        keys = store.origins()
        for vol, count in ((first, 2), (second, 1), (deep, 3)):
            assert all(ls.path_key(os.path.abspath(vol) + f"#{n}") in keys for n in range(1, count + 1))
        marker = path_utils.read_source_marker(os.path.join(data_dir, "Library", "星の歌 第01巻"))
        assert marker == {"source_type": "manga", "origin": "星の歌 第01巻.mokuro"}
        assert opened == []                                      # no EPUB package looked for in a volume


# --- 7 · broken files -------------------------------------------------------------------------------------------- #
def _broken(tmp_path, what):
    path = str(tmp_path / "v.mokuro")
    good = _pages(3)
    if what == "json":
        _mokuro(path, good)
        with open(path, "a", encoding="utf-8") as f:
            f.write("{")
    elif what == "no pages":
        _mokuro(path, None)
    elif what == "pages not a list":
        _mokuro(path, {"1": good[0]})
    elif what == "a key missing":
        _mokuro(path, good, volume_uuid=None)
    elif what == "not an object":
        with open(path, "w", encoding="utf-8") as f:
            json.dump([good], f)
    elif what == "empty":
        open(path, "wb").close()
    elif what == "lines not a list":
        _mokuro(path, [_page({"box": [0, 0, 1, 1], "lines": "冒険だ。"})])
    elif what == "a line not a string":
        _mokuro(path, [_page(_block(7, None))])
    elif what == "a block not an object":
        _mokuro(path, [_page("冒険だ。")])
    elif what == "nested too deep":                 # json's parser gives up with a RecursionError, not a ValueError
        with open(path, "w", encoding="utf-8") as f:
            f.write("[" * 200_000 + "]" * 200_000)
    return path


@pytest.mark.parametrize("what", ["json", "no pages", "pages not a list", "a key missing", "not an object", "empty",
                                  "lines not a list", "a line not a string", "a block not an object",
                                  "nested too deep"])
def test_a_broken_volume_is_no_text_never_a_crash(tmp_path, what):
    assert sources.book_parts(_broken(tmp_path, what), "ja") == (None, "text")


def test_a_broken_block_or_line_is_skipped_as_anki_miner_skips_it_and_the_rest_is_read(tmp_path):
    pages = [_page({"box": [0, 0, 1, 1], "lines": "冒険だ。"}, "冒険する？", _block(7, "今夜は", None, "冒険。"),
                   _block("冒険！"), n=1)]
    part, = _parts(_mokuro(str(tmp_path / "v.mokuro"), pages))
    assert _lines_of(part) == ["今夜は冒険。", "冒険！"]


def test_a_volume_over_the_cap_is_no_text_and_never_read(tmp_path, monkeypatch):
    from app import extract
    path = _mokuro(str(tmp_path / "v.mokuro"), _pages(30))
    assert extract.MOKURO_MAX_BYTES == 64 * 1024 * 1024            # Anki Miner's MAX_MOKURO_JSON_BYTES
    read, real = [], extract.read_text
    monkeypatch.setattr(extract, "read_text", lambda *a, **k: read.append(a[0]) or real(*a, **k))
    monkeypatch.setattr(extract, "MOKURO_MAX_BYTES", os.path.getsize(path) - 1)
    assert sources.book_parts(path, "ja") == (None, "text") and read == []
    monkeypatch.setattr(extract, "MOKURO_MAX_BYTES", os.path.getsize(path))
    assert sources.book_parts(path, "ja")[1] is None and read == [path]     # exactly the cap: read


# --- 8 · encoding and symbols ------------------------------------------------------------------------------------ #
def test_a_bom_zero_width_spaces_a_long_run_and_both_katakana_widths_read_as_anki_miner_reads_them(tmp_path):
    pages = [_page(_block("冒険​だ。"), _block("ー" * 12 + "冒険"), _block("ボウケン", "ﾎﾞｳｹﾝ"),
                   _block("冒険♡", "する！？"), _block("ーー"), _block("冒"), _block("ｶﾞ"), _block("ok!"), n=1)]
    part, = _parts(_mokuro(str(tmp_path / "v.mokuro"), pages, bom=True))
    assert _lines_of(part) == ["冒険だ。", "ー冒険", "ボウケンﾎﾞｳｹﾝ", "冒険♡する！？", "ーー", "ｶﾞ"]


def test_nfc_composes_and_nfkc_never_folds(tmp_path):
    pages = [_page(_block("ぽく", "１２３"), n=1)]                # ほ + the combining handakuten
    part, = _parts(_mokuro(str(tmp_path / "v.mokuro"), pages))
    assert _lines_of(part) == ["ぽく１２３"]


# --- 9 · languages ----------------------------------------------------------------------------------------------- #
def test_a_japanese_volume_is_passed_over_in_a_chinese_library_and_a_chinese_one_is_read(tmp_path):
    ja = _mokuro(str(tmp_path / "ja.mokuro"), _pages(30))
    zh = _mokuro(str(tmp_path / "zh.mokuro"), _pages(30, "zh"))
    assert sources.book_parts(ja, "zh") == (None, "text")
    parts, why = sources.book_parts(zh, "zh")
    assert why is None and len(parts) == 2
    assert parts[0].data.decode("utf-8").split("\n")[0] == _ZH[1]
    assert sources.book_parts(zh, "ja") == (None, "text")
    pages = _pages(1, "zh")
    pages[0]["blocks"].append(_block("ドキドキ"))                # kana alone: no Han, never a Chinese line
    part, = _parts(_mokuro(str(tmp_path / "zh2.mokuro"), pages), "zh")
    assert _lines_of(part) == [_ZH[1]]


# --- Extract reads a volume too ---------------------------------------------------------------------------------- #
def test_extract_reads_a_volume_by_its_pages_and_its_delimiter_method_reads_its_lines(tmp_path):
    from app import extract
    pages = [_page(_block(_JA[1]), _block(_JA[2]), n=1), _page(n=2), _page(_block(_JA[3]), n=3)]
    vol = _mokuro(str(tmp_path / "v.mokuro"), pages)
    text, why = extract.extract_text_from_file(vol, "ja")
    assert why is None and text == f"{_JA[1]}\n{_JA[2]}\n\n{_JA[3]}" and text == _parts(vol)[0].text
    parts, why = extract.parts_of(vol, "ja", method="delimiter", value=r"\n\n")
    assert why is None and [p.text.strip() for p in parts] == [f"{_JA[1]}\n{_JA[2]}", _JA[3]]
    assert extract.parts_of(str(_broken(tmp_path, "json")), "ja", method="delimiter", value=r"\n")[0] is None


# --- 10 · the store ---------------------------------------------------------------------------------------------- #
def _record(store, path):
    row = store.conn.execute("SELECT pairing FROM pairings WHERE content_key = ?", (ls.origin_key(path),)).fetchone()
    return json.loads(row[0]) if row else None


def _items(store):
    return store.conn.execute("SELECT id, rel_path FROM items ORDER BY id").fetchall()


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_volumes_parts_are_recorded_by_their_pages_a_moved_one_keeps_its_items_and_a_new_ocr_is_switched_whole(
        language, monkeypatch):
    from app import extract
    store, data_dir = _empty(language)
    src = _drive("Manga")
    vol = _mokuro(os.path.join(src, "星の歌", "星の歌 第01巻.mokuro"), _pages(45, language))
    with store:
        root = store.add_source(src)
        ids = _look(store, language, root, first=True)["ids"]
        before = _items(store)
        assert len(ids) == len(before) == 2
        assert [rel for _i, rel in before] == [f"Library/星の歌 第01巻/星の歌 第01巻_{n:02d}.txt" for n in (1, 2)]
        record = _record(store, f"{vol}#2")
        assert record["chapter"]["by"] == "pages" and record["chapter"]["pages"] == [24, 45]
        assert set(record["chapter"]) == {"by", "chapter", "title", "part", "parts", "pages", "hrefs", "page_starts"}
        assert record["sha256"] == ls.sha256_of(vol) and record["episode"] == 2
        assert ls._group_copies(store, before[0][0]) is None     # a book's part: no folder's pick among copies
        assert store.conn.execute("SELECT DISTINCT source_type FROM items").fetchall() == [("manga",)]

        read = []
        real = extract.mokuro_pages
        monkeypatch.setattr(extract, "mokuro_pages", lambda *a, **k: read.append(a[0]) or real(*a, **k))
        moved = os.path.join(src, "棚", "星の歌 第一巻.mokuro")
        os.makedirs(os.path.dirname(moved))
        os.rename(vol, moved)
        result = _look(store, language, root, full=True)
        assert (result["added"], result["attached"]) == (0, 2) and _items(store) == before and read == []
        keys = store.origins()
        assert [keys[ls.path_key(os.path.abspath(moved) + f"#{n}")].item_id for n in (1, 2)] == [i for i, _r in before]

        pages = _pages(45, language)
        pages[0]["blocks"].append(_block((_JA if language == "ja" else _ZH)[0]))   # the OCR redone: a balloon more
        _mokuro(moved, pages, age=30)
        result = _look(store, language, root)
        assert (result["added"], result["switched"]) == (0, 2) and _items(store) == before
        first = open(os.path.join(data_dir, *before[0][1].split("/")), encoding="utf-8").read()
        assert first.count("\n") == _parts(moved, language)[0].text.count("\n")
        assert _record(store, f"{moved}#1")["sha256"] == ls.sha256_of(moved)


@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("together", [True, False], ids=["one look", "one after the other"])
def test_a_novel_and_a_manga_of_one_name_in_one_folder_are_two_books_never_editions_of_one(language, together):
    """Sonic's review of #890: `X.epub` and `X.mokuro` read as two editions of one book, so the newer one's text took
    the other's place. A new edition of either still switches its own book alone."""
    from tests.test_sources_switch_whole import _chapters, _epub
    store, data_dir = _empty(language)
    folder = os.path.join(_drive("Shelf"), "棚")
    novel = _epub(os.path.join(folder, "星の歌.epub"), _chapters(language), language, age=600)
    volume = os.path.join(folder, "星の歌.mokuro")

    def texts(kind):
        rows = store.conn.execute("SELECT rel_path FROM items WHERE source_type = ? ORDER BY id", (kind,)).fetchall()
        return {rel: open(os.path.join(data_dir, *rel.split("/")), encoding="utf-8").read() for rel, in rows}
    with store:
        root = store.add_source(os.path.dirname(folder))
        if not together:
            assert _look(store, language, root, first=True)["added"] == len(texts("epub")) >= 1
        _mokuro(volume, _pages(45, language))
        _look(store, language, root, first=together)
        novels, mangas = texts("epub"), texts("manga")
        assert novels and len(mangas) == 2 and len(novels) + len(mangas) == len(_items(store))
        assert not any(_record(store, f"{path}#1").get("version") for path in (novel, volume))
        assert {os.path.dirname(r) for r in novels}.isdisjoint({os.path.dirname(r) for r in mangas})

        _epub(os.path.join(folder, "星の歌 (第2版).epub"), _chapters(language, "改"), language, age=10)
        assert _look(store, language, root)["switched"] >= 1
        assert texts("manga") == mangas and texts("epub").keys() == novels.keys() and texts("epub") != novels


def test_a_folder_looked_at_before_manga_was_read_gives_its_volumes_at_the_next_look(monkeypatch):
    """Sonic's review of #890: the folder's time hasn't moved since a look that knew no `.mokuro`, so its volume
    stayed out until a Refresh."""
    store, _data_dir = _empty("ja")
    src = _drive("Manga")
    _mokuro(os.path.join(src, "星の歌", "星の歌 第01巻.mokuro"), _pages(45))
    for folder in (os.path.join(src, "星の歌"), src):
        os.utime(folder, (time.time() - 60,) * 2)
    with store:
        root = store.add_source(src)
        with monkeypatch.context() as before:
            before.setattr(sources, "BOOK_EXTENSIONS", (".epub",))
            assert _look(store, "ja", root, first=True)["added"] == 0
        with open(sources.cache_path("ja"), encoding="utf-8") as f:
            cache = json.load(f)
        with open(sources.cache_path("ja"), "w", encoding="utf-8") as f:
            json.dump(dict(cache, version=4), f, ensure_ascii=False)         # as the version before manga wrote it
        assert _look(store, "ja", root)["added"] == 2


def test_a_mangas_title_is_a_manga_and_connect_reads_its_parts_as_text_only():
    from app.connect import library
    from app.services import view_rows
    assert "manga" in path_utils.SOURCE_TYPES
    assert path_utils.file_kind("星の歌 第01巻.MOKURO") == "book" and ".epub" in path_utils.BOOK_EXTENSIONS
    assert sources.EPUB == ".epub"
    assert ls.media_type_guess({"manga": 3}) == view_rows.media_type_guess({"manga": 3}) == "manga"
    assert path_utils.infer_source_type("Library/星の歌 第01巻/星の歌 第01巻_01.txt", marker_type="manga") == "manga"
    assert library.text_only({"rel_path": "Library/星の歌 第01巻/星の歌 第01巻_01.txt", "source_type": "manga"})


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_play_opens_a_parts_first_page_beside_the_volume_never_its_json(language):
    # Sonic's review of #890: ▶ on a manga part opens its first page in the image viewer; no page folder, the volume's
    # .cbz; neither, the part's own text. Never the .mokuro (a JSON file the learner can't read).
    from app.services import play
    store, _data_dir = _empty(language)
    src = _drive("Manga")
    volume = os.path.join(src, "星の歌 第03巻.mokuro")
    _mokuro(volume, _pages(45, language))
    pages = os.path.join(src, "星の歌 第03巻")
    os.makedirs(pages)
    for n in range(1, 46):
        open(os.path.join(pages, f"{n:03d}.png" if n == 24 else f"{n:03d}.jpg"), "wb").close()  # 24: re-encoded
    with store:
        _look(store, language, store.add_source(src), first=True)
        parts = _items(store)

    def opened(i):
        item_id, rel = parts[i]
        return play.to_open(language, item_id, rel, "manga")
    assert [opened(i) for i in (0, 1)] == [(os.path.join(pages, "001.jpg"), None),
                                          (os.path.join(pages, "024.png"), None)]
    import shutil
    shutil.rmtree(pages)
    open(os.path.join(src, "星の歌 第03巻.cbz"), "wb").close()
    assert opened(0) == (os.path.join(src, "星の歌 第03巻.cbz"), None)
    os.remove(os.path.join(src, "星の歌 第03巻.cbz"))
    path, why = opened(1)
    assert why is None and not path.lower().endswith(".mokuro") and os.path.isfile(path)     # the part's own text

