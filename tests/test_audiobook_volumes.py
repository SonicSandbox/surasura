"""AB-VOLUMES (PROVISIONAL): a book that is one EPUB of the whole novel and its audiobook in volumes (上.m4b + 下.m4b)
are paired with no question, and every reader hears the volumes as ONE audiobook — 上 then 下, chapters and seconds
running on — with no file joined. A book in volumes (an EPUB a volume) still pairs volume to volume.

Why these matter: the learner drops 世界の終りとハードボイルド・ワンダーランド (one EPUB, 440K characters, its metadata a
code and an unknown author) with its two-part audiobook (上 13 h, 下 12.4 h). Before, each volume was asked about on its
own, and even with both answered Yes only 上 was read, so the cards of the novel's second half got no narrator audio.
The edges: a set with a gap, two editions, volume EPUBs beside it, a length that doesn't fit, a *No*, a rename after
pairing, and a Chinese 上册 / 下册 and 第1部 / 第2部.
"""
import itertools
import os

import pytest

from app import audiobooks as ab
from app import library_store as ls
from app import sources
from app.connect import library as connect_library
from app.services import needs
from tests.test_audiobook_items import _chars, _epub, _record, _settle
from tests.test_audiobooks import _epub as _bare_epub
from tests.test_audiobooks import _m4b
from tests.test_sources_scan import _drive, _empty, _look

SEKAI = "世界の終りとハードボイルド・ワンダーランド"
KONOSUBA = "この素晴らしい世界に祝福を！"
HEIFAN = "平凡的世界"                                      # 路遥, three parts: 第一部 … 第三部
WEICHENG = "围城"


@pytest.fixture(autouse=True)
def _fresh_module_state():
    """Each test starts as a new run of the app: no look made yet this run."""
    sources._LOOKED.clear()
    sources._RUNNING.clear()
    sources._EMPTIED.clear()
    yield
    sources._LOOKED.clear()
    sources._RUNNING.clear()
    sources._EMPTIED.clear()


# --- builders ------------------------------------------------------------------------------------------------------ #
_MADE = itertools.count(3)


def _volume(folder, title, vol, hours, chapters=None, sep=" "):
    """One `.m4b` volume (`<title> 上.m4b`, its album tag the same), its own Nero chapters — a count of its own, so no
    two volumes are the same size (an audiobook's identity is its files' sizes, as real volumes' always differ) —,
    settled."""
    seconds = hours * 3600
    chapters = chapters or next(_MADE)
    path = _m4b(os.path.join(str(folder), f"{title}{sep}{vol}.m4b"), seconds, {"album": f"{title}{sep}{vol}"},
                chapters=[(f"第{n + 1}章", n * seconds / chapters) for n in range(chapters)])
    _settle(path)
    return path


def _found(*folders):
    return [a for f in folders for a in ab.find(str(f))]


def _by_volume(found):
    return sorted(found, key=lambda a: ab.volume_rank(a.volume))


def _whole(path, title, chars):
    """The book as the look weighs it: its metadata broken (a code for its title, author Unknown), its file's name the
    title, its characters."""
    return ab.book_of(_bare_epub(str(path), "9784101001340", "Unknown"), book_id=1, chars=chars, sha256="sha-" + title)


# --- the names: Chinese volumes too -------------------------------------------------------------------------------- #
@pytest.mark.parametrize("name, forms, vol", [
    (f"{SEKAI} 上", {SEKAI.replace("・", "")}, "上"),
    (f"{SEKAI} 下", {SEKAI.replace("・", "")}, "下"),
    ("三体 上册", {"三体"}, "上"),                         # Chinese: 册 / 冊 as 巻
    ("三體 下冊", {"三體"}, "下"),
    (f"{WEICHENG}（下册）", {WEICHENG}, "下"),
    (f"{HEIFAN} 第2部", {HEIFAN}, "2"),                    # a part's 第N部
    ("三体 第3卷", {"三体"}, "3"),                         # 卷 (never NFKC's 巻)
    ("三体 全3册", {"三体"}, None),                        # a set of three, never volume 3
    ("上部", {"上部"}, None),                              # 上 inside a word is no volume
])
def test_volume_names_in_japanese_and_chinese(name, forms, vol):
    got, got_vol = ab.clean(name)
    assert got_vol == vol
    assert forms <= got


@pytest.mark.parametrize("vols, whole", [
    (("上", "下"), True), (("下", "上"), True), (("上", "中", "下"), True), (("前", "後"), True),
    (("1", "2"), True), (("3", "1", "2"), True),
    (("上",), False),                                     # one volume is no set
    (("上", "中"), False), (("1", "3"), False),           # a gap
    (("上", "上"), False), (("上", "2"), False),          # a repeat, a mix
    (("2", "3"), False),                                  # no first volume
])
def test_a_whole_set_of_volumes(vols, whole):
    assert ab.whole_set(vols) is whole


# --- decide: volumes of one reading -------------------------------------------------------------------------------- #
@pytest.mark.parametrize("title, hours, chars", [(SEKAI, (13, 12.4), 440_000), (KONOSUBA, (5.5, 5.2), 180_000)])
def test_a_whole_novel_and_its_two_volume_audiobook_pair_with_no_question(tmp_path, title, hours, chars):
    """Sonic's book: one EPUB (440K characters, metadata a code) beside 上 (13 h) and 下 (12.4 h). Each volume alone
    is a volume on one side only — asked (as before AB-VOLUMES); with its other volume beside it, the set is whole and
    their summed length fits: both sure, the same book."""
    folder = tmp_path / title
    _volume(folder, title, "上", hours[0])
    _volume(folder, title, "下", hours[1])
    book = _whole(folder / f"{title}.epub", title, chars)
    upper, lower = _by_volume(_found(folder))
    assert (upper.volume, lower.volume) == ("上", "下")
    assert ab.decide(upper, [book]).how == ab.ASK                 # alone: the volume on one side only
    for audio, other in ((upper, lower), (lower, upper)):
        pair = ab.decide(audio, [book], siblings=[audio, other])
        assert pair.how == ab.SURE and pair.book is book
        assert pair.key == ab.answer_key(audio, book)             # each volume keeps its own answer key


@pytest.mark.parametrize("language", ("ja", "zh"))
def test_a_set_of_three_and_a_chinese_set_pair(tmp_path, language):
    """上 中 下 (and Chinese 第1部 … 第3部: 平凡的世界's three parts) of one title, one folder: whole — each sure."""
    title, vols = (SEKAI, ("上", "中", "下")) if language == "ja" else (HEIFAN, ("第1部", "第2部", "第3部"))
    folder = tmp_path / title
    for v in vols:
        _volume(folder, title, v, 8)
    book = _whole(folder / f"{title}.epub", title, 3 * 8 * 3600 * 6)
    found = _found(folder)
    assert len(found) == 3 and all(a.volume for a in found)
    assert all(ab.decide(a, [book], siblings=found).how == ab.SURE for a in found)


def test_a_set_with_a_gap_is_asked(tmp_path):
    """上 + 下 of a 上中下 whose 中 sits in another folder far off, and 1 + 3 with no 2: never whole — asked."""
    folder = tmp_path / "Audio" / SEKAI
    _volume(folder, SEKAI, "上", 8)
    _volume(folder, SEKAI, "下", 8)
    far = tmp_path / "Other" / "Elsewhere" / SEKAI
    _volume(far, SEKAI, "中", 8)
    book = _whole(tmp_path / "Audio" / f"{SEKAI}.epub", SEKAI, 3 * 8 * 3600 * 6)
    found = _found(folder, far)
    for audio in found:
        assert ab.decide(audio, [book], siblings=found).how == ab.ASK, audio.title
    numbered = tmp_path / "SAO"
    _volume(numbered, "ソードアート・オンライン", "1", 8)
    _volume(numbered, "ソードアート・オンライン", "3", 8)
    sao = _whole(numbered / "ソードアート・オンライン.epub", "ソードアート・オンライン", 2 * 8 * 3600 * 6)
    found = _found(numbered)
    assert len(found) == 2 and all(ab.decide(a, [sao], siblings=found).how == ab.ASK for a in found)


def test_two_editions_in_one_folder_are_asked(tmp_path):
    """Two 上 (another narrator's, other sizes) beside one 下: a volume twice is no set — asked."""
    folder = tmp_path / SEKAI
    _volume(folder, SEKAI, "上", 13)
    _volume(folder, SEKAI, "下", 12.4)
    _volume(folder, SEKAI, "上", 11, sep="（朗読 別版） ")
    found = _found(folder)
    assert len(found) == 3
    book = _whole(folder / f"{SEKAI}.epub", SEKAI, 440_000)
    assert all(ab.decide(a, [book], siblings=found).how == ab.ASK for a in found)


def test_two_editions_far_apart_each_read_as_their_own_folders_volumes(tmp_path):
    """Each edition's 上 + 下 in its own folder, far apart, both paired with the book: read back, the book's reading is
    ONE edition's volumes (the first's folder), never a mix."""
    a, b = tmp_path / "A" / "x" / SEKAI, tmp_path / "B" / "y" / SEKAI
    for folder, hours in ((a, (13, 12.4)), (b, (11, 10.5))):
        _volume(folder, SEKAI, "上", hours[0])
        _volume(folder, SEKAI, "下", hours[1])
    found = _found(a, b)
    book = _whole(tmp_path / f"{SEKAI}.epub", SEKAI, 440_000)
    recs = [(n, dict(ab.record(x), book={"epub": book.path, "key": f"k{n}"})) for n, x in enumerate(found, 1)]
    item, rec = ab.reading(recs)
    assert item == recs[0][0] or item == recs[1][0]
    assert [os.path.dirname(f) for f in rec["files"]] == [str(a)] * 2 and rec["volumes"] == ["上", "下"]


def test_volume_epubs_keep_pairing_volume_to_volume(tmp_path):
    """The book in volumes too (上.epub, 下.epub), and even the whole novel's EPUB beside them: each audio volume pairs
    with its own volume's EPUB (SAME outranks the set), never the whole one."""
    folder = tmp_path / SEKAI
    _volume(folder, SEKAI, "上", 13)
    _volume(folder, SEKAI, "下", 12.4)
    found = _found(folder)
    vols = [ab.book_of(_bare_epub(str(folder / f"{SEKAI} {v}.epub"), f"{SEKAI} {v}"), book_id=v, chars=220_000,
                       sha256=f"sha-{v}") for v in ("上", "下")]
    whole = _whole(folder / f"{SEKAI}.epub", SEKAI, 440_000)
    for books in (vols, vols + [whole]):
        for audio in found:
            pair = ab.decide(audio, books, siblings=found)
            assert pair.how == ab.SURE and pair.book.id == audio.volume


def test_a_summed_length_that_does_not_fit_or_is_unknown_is_asked(tmp_path):
    """A whole set whose summed length is far from the book's characters (an abridged reading, another book), or
    unknown (no characters counted): asked."""
    folder = tmp_path / SEKAI
    _volume(folder, SEKAI, "上", 13)
    _volume(folder, SEKAI, "下", 12.4)
    found = _found(folder)
    for chars in (40_000, 2_000_000, None):
        book = _whole(folder / f"{SEKAI}.epub", SEKAI, chars)
        assert all(ab.decide(a, [book], siblings=found).how == ab.ASK for a in found), chars


def test_a_no_to_one_volume_is_never_overruled_by_its_set(tmp_path):
    """*No* said to 上 with this book: 上 is never paired with it, and 下's set (holding that 上) is no set — asked."""
    folder = tmp_path / SEKAI
    _volume(folder, SEKAI, "上", 13)
    _volume(folder, SEKAI, "下", 12.4)
    upper, lower = _by_volume(_found(folder))
    book = _whole(folder / f"{SEKAI}.epub", SEKAI, 440_000)
    answers = {ab.answer_key(upper, book): False}
    assert ab.decide(upper, [book], answers, siblings=[upper, lower]) is None
    assert ab.decide(lower, [book], answers, siblings=[upper, lower]).how == ab.ASK


def test_the_pair_survives_a_rename_of_the_volumes_folder(tmp_path):
    """Renamed after pairing: each volume's answer key and the reading's key are the same (its files' sizes, never
    their names) — the line-up kept, nothing asked again."""
    folder = tmp_path / SEKAI
    _volume(folder, SEKAI, "上", 13)
    _volume(folder, SEKAI, "下", 12.4)
    book = _whole(tmp_path / f"{SEKAI}.epub", SEKAI, 440_000)
    before = _by_volume(_found(folder))
    os.rename(folder, tmp_path / "村上春樹 朗読")
    after = _by_volume(_found(tmp_path / "村上春樹 朗読"))
    assert [ab.answer_key(a, book) for a in before] == [ab.answer_key(a, book) for a in after]
    assert all(ab.decide(a, [book], siblings=after).how == ab.SURE for a in after)

    def key(found):
        return ab.reading_key(ab.answer_key(a, book) for a in found)
    assert key(before) == key(after) and key(before) not in [ab.answer_key(a, book) for a in before]


# --- reading back: one audiobook of the volumes -------------------------------------------------------------------- #
def _recs(found, book):
    return [(n, dict(ab.record(a), book={"epub": book.path, "key": f"key-{a.volume}", "title": SEKAI,
                                          "how": ab.SURE}))
            for n, a in enumerate(found, 10)]


def test_the_volumes_read_as_one_audiobook_in_volume_order(tmp_path):
    """下 found first (its item older): the reading is still 上 then 下 — files, the length summed, each 下 chapter
    after 上's last second, the item 上's, its key the reading's own, every volume named once."""
    folder = tmp_path / SEKAI
    _volume(folder, SEKAI, "上", 13)
    _volume(folder, SEKAI, "下", 12.4)
    found = sorted(_found(folder), key=lambda a: a.volume != "下")            # 下 first
    book = _whole(folder / f"{SEKAI}.epub", SEKAI, 440_000)
    recs = _recs(found, book)
    item, rec = ab.reading(recs)
    assert item == 11 and rec["items"] == [11, 10] and rec["volumes"] == ["上", "下"]
    assert [os.path.basename(f) for f in rec["files"]] == [f"{SEKAI} 上.m4b", f"{SEKAI} 下.m4b"]
    assert rec["sizes"] == list(recs[1][1]["sizes"]) + list(recs[0][1]["sizes"])
    assert rec["seconds"] == pytest.approx((13 + 12.4) * 3600)
    upper_ms = int(round(13 * 3600 * 1000))
    assert len(rec["chapters"]) == len(recs[0][1]["chapters"]) + len(recs[1][1]["chapters"])
    first = len(recs[1][1]["chapters"])                                          # 上's own chapters, then 下's
    assert rec["chapters"][first - 1]["start_ms"] < upper_ms == rec["chapters"][first]["start_ms"]
    assert rec["book"]["key"] == ab.reading_key(["key-上", "key-下"]) and rec["book"]["epub"] == book.path
    assert rec["title"] == f"{SEKAI} 上 + 下" and rec["transcript"] is None
    assert recs[0][1]["book"]["key"] == "key-下"                               # the records themselves unchanged


def test_one_audiobook_or_a_volume_twice_or_none_reads_as_before(tmp_path):
    """One paired audiobook, two of one volume, one with no volume, or a mix of kinds: the first (by item), as before."""
    folder = tmp_path / SEKAI
    _volume(folder, SEKAI, "上", 13)
    _volume(folder, SEKAI, "下", 12.4)
    book = _whole(folder / f"{SEKAI}.epub", SEKAI, 440_000)
    recs = _recs(_by_volume(_found(folder)), book)
    assert ab.reading(recs[:1]) == recs[0]
    for change in ({"volume": "上"}, {"volume": None}, {"volume": "2"}):
        odd = [recs[0], (recs[1][0], dict(recs[1][1], **change))]
        assert ab.reading(odd) == odd[0], change


# --- the library: a look pairs them, every reader hears one reading ------------------------------------------------ #
def _drop(language):
    """The learner's drop: one EPUB of the whole novel (its title a code) and its 上 / 下 audiobook in one folder, the
    volumes' summed length one a narrator reads the book's text in (about 6 characters a second)."""
    title = SEKAI if language == "ja" else WEICHENG
    vols = ("上", "下") if language == "ja" else ("上册", "下册")
    store, data_dir = _empty(language)
    src = _drive("driveA")
    folder = os.path.join(src, "Books", title)
    book = _epub(os.path.join(folder, f"{title}.epub"), "9784101001340", language, repeat=120)
    half = _chars(language, repeat=120) / 6 / 3600 / 2
    files = [_volume(folder, title, v, half) for v in vols]
    return store, data_dir, src, title, book, files


def _heard(store):
    return [i for (i,) in store.conn.execute("SELECT id FROM items WHERE source_type = 'audio' ORDER BY id")]


@pytest.mark.parametrize("language", ("ja", "zh"))
def test_a_look_pairs_the_volumes_and_every_reader_hears_one_reading(language):
    """The drop, one look: two audio items, both paired with the book, nothing asked; Connect's readers
    (`audiobook_of_book`, `paired_parts`, `paired_books`) see ONE audiobook — 上's then 下's file, the length summed,
    the reading's key; the 🎧 hover names both volumes once."""
    store, _data_dir, src, _title, book, files = _drop(language)
    with store:
        root = store.add_source(src)
        _look(store, language, root, first=True)
        heard = _heard(store)
        assert len(heard) == 2
        recs = {i: _record(store, i) for i in heard}
        assert all(r["book"] and r["book"]["how"] == ab.SURE and r["book"]["epub"] == os.path.abspath(book)
                   for r in recs.values())
        assert needs.asks_of(store) == []                                       # no question
        upper = next(i for i, r in recs.items() if r["volume"] == "上")
        lower = next(i for i in heard if i != upper)
        got = connect_library.audiobook_of_book(store, book)
        assert got["item_id"] == upper and got["files"] == [os.path.abspath(f) for f in files]
        assert got["seconds"] == pytest.approx(sum(r["seconds"] for r in recs.values()))
        assert got["key"] == ab.reading_key([recs[upper]["book"]["key"], recs[lower]["book"]["key"]])
        parts = connect_library.paired_parts(store)
        work = store.conn.execute("SELECT work_id FROM items WHERE id = ?", (upper,)).fetchone()[0]
        rows = store.conn.execute("SELECT id, source_type FROM items WHERE work_id = ? ORDER BY tier, ord, id",
                                  (work,)).fetchall()
        assert [r[1] for r in rows[-2:]] == ["audio", "audio"]                 # both after the book's last part
        text_parts = [r[0] for r in rows if r[1] != "audio"]
        assert text_parts and set(parts) == set(text_parts)                   # never an audio item as a part
        assert all(parts[p][1] == upper and parts[p][2]["files"] == got["files"] for p in text_parts)
        assert [(e, i) for e, i, _sha in connect_library.paired_books(store)] == [(os.path.abspath(book), upper)]
        hovers = store.audiobook_hovers()
        assert all(hovers[i]["n"] == 2 and hovers[i]["title"].endswith(" + 下") for i in heard)   # (下册's volume: 下)


def test_a_library_from_before_weighs_its_asked_volumes_once_more(monkeypatch):
    """A library paired by the old rule (each volume asked on its own, no PAIR_RULE in its meta): the next look — its
    folders unchanged — weighs them once more: both sure, the questions gone, the rule said; a later look weighs
    nothing again."""
    language = "ja"
    store, _data_dir, src, _title, _book, _files = _drop(language)
    real = ab.decide
    with store:
        root = store.add_source(src)
        monkeypatch.setattr(ab, "decide", lambda audio, books, answers=None, siblings=(): real(audio, books, answers))
        _look(store, language, root, first=True)                              # (the old rule: no siblings)
        monkeypatch.setattr(ab, "decide", real)
        heard = _heard(store)
        assert all(_record(store, i)["ask"] for i in heard) and len(needs.asks_of(store)) == 2
        store.bookkeeping({ls.PAIR_RULE: 1})                                   # (as a library from before)
        sources._LOOKED.clear()
        _look(store, language, root)
        assert all(_record(store, i)["book"]["how"] == ab.SURE for i in heard)
        assert needs.asks_of(store) == []
        assert str(store.meta().get(ls.PAIR_RULE)) == str(ab.PAIR_RULE)
        calls = []
        monkeypatch.setattr(ab, "decide", lambda *a, **k: calls.append(a) or real(*a, **k))
        sources._LOOKED.clear()
        _look(store, language, root)
        assert calls == []                                                     # weighed once, never again


def test_the_reading_is_asked_and_answered_once_by_its_own_key():
    """Nothing lined up for the reading (Connect's mark under the reading's key, on 上): ONE *Needs you* card naming both
    volumes; *Keep them together* by that key keeps the reading (no line-up again); a mark under no key writes nothing."""
    language = "ja"
    store, _data_dir, src, _title, book, _files = _drop(language)
    with store:
        root = store.add_source(src)
        _look(store, language, root, first=True)
        got = connect_library.audiobook_of_book(store, book)
        assert store.mark_audiobook_lineup(got["item_id"], None, "none") is False
        assert store.mark_audiobook_lineup(got["item_id"], got["key"], "none") is True
        assert connect_library.audiobook_of_book(store, book)["lineup"] == "none"
        cards = store.audiobook_mismatches()
        assert len(cards) == 1 and cards[0]["key"] == got["key"] and cards[0]["title"].endswith(" + 下")
        assert len(cards[0]["files"]) == 2
        other = next(i for i in _heard(store) if i != got["item_id"])
        assert store.audiobook_keep_together(other, got["key"]) is False        # (下 never carries the reading's mark)
        assert store.audiobook_keep_together(got["item_id"], None) is False
        assert store.audiobook_keep_together(got["item_id"], got["key"]) is True
        assert connect_library.audiobook_of_book(store, book)["lineup"] == "kept"
        assert store.audiobook_mismatches() == []


@pytest.mark.parametrize("language", ("ja", "zh"))
def test_separate_on_the_readings_card_separates_every_volume_and_one_undo_puts_the_reading_back(language):
    """*Separate them* on the reading's card (the lead's lean, 2026-12-19): ONE press, every volume alone again, each
    pair kept *No*, all in one title of their own named as the card named the reading. Before, only 上 left and 下 stayed
    paired, read alone, so the book still heard half an audiobook the learner had said wasn't its. ONE Undo puts the
    reading, its answers and the book's title back. A volume's own key (the joined toast names one volume) still
    separates that volume only."""
    store, _data_dir, src, _title, book, files = _drop(language)
    with store:
        root = store.add_source(src)
        _look(store, language, root, first=True)
        got = connect_library.audiobook_of_book(store, book)
        heard = _heard(store)
        keys = {i: _record(store, i)["book"]["key"] for i in heard}
        book_work = store.item(got["item_id"])["work_id"]
        assert store.mark_audiobook_lineup(got["item_id"], got["key"], "none") is True
        [card] = store.audiobook_mismatches()
        before = {k: store.audiobook_answers().get(k) for k in keys.values()}
        assert store.audiobook_separate(card["item_id"], key="another") is None
        change = store.audiobook_separate(card["item_id"], key=card["key"])
        assert change is not None
        assert all(_record(store, i)["book"] is None and _record(store, i)["ask"] is None for i in heard)
        assert all(store.audiobook_answers()[k] is False for k in keys.values())
        assert connect_library.audiobook_of_book(store, book) is None and not connect_library.paired_parts(store)
        own = {store.item(i)["work_id"] for i in heard}
        assert len(own) == 1 and book_work not in own                       # one title for the reading, not two
        assert store.conn.execute("SELECT title FROM works WHERE id = ?", (*own,)).fetchone()[0] == card["title"]
        assert store.audiobook_mismatches() == [] and store.audiobook_finds() == []
        store.undo(change)
        assert all(store.item(i)["work_id"] == book_work for i in heard)
        assert {i: _record(store, i)["book"]["key"] for i in heard} == keys
        assert {k: store.audiobook_answers().get(k) for k in keys.values()} == before
        assert store.conn.execute("SELECT 1 FROM works WHERE id = ?", (*own,)).fetchone() is None
        assert connect_library.audiobook_of_book(store, book)["files"] == [os.path.abspath(f) for f in files]
        assert [a["item_id"] for a in store.audiobook_mismatches()] == [got["item_id"]], "the question is back"
        lower = next(i for i in heard if i != got["item_id"])
        assert store.audiobook_separate(lower, key=keys[lower]) is not None    # the toast's: that volume only
        assert _record(store, lower)["book"] is None and _record(store, got["item_id"])["book"]["key"] == keys[got["item_id"]]


@pytest.mark.parametrize("language", ("ja", "zh"))
def test_a_readings_separate_whose_volume_was_paired_again_since_is_never_half_undone(language):
    """Separate the reading, then *Find its book…* puts 下 back with the book: Undo of the Separate changes nothing.
    Half an Undo would put 上 back paired while 下 sits where the pick put it, its *No* gone, so the next look could pair
    上 again on its own. Whole or not at all, as one volume's Undo is."""
    store, _data_dir, src, _title, book, _files = _drop(language)
    with store:
        root = store.add_source(src)
        _look(store, language, root, first=True)
        got = connect_library.audiobook_of_book(store, book)
        upper, lower = got["item_id"], next(i for i in _heard(store) if i != got["item_id"])
        change = store.audiobook_separate(upper, key=got["key"])
        own = store.item(upper)["work_id"]
        assert store.pick_audiobook_book(lower, book) is not None
        lower_rec, answers = _record(store, lower), store.audiobook_answers()
        out = store.undo(change)
        assert any("changed since" in n for n in out.notes)
        assert store.item(upper)["work_id"] == own and _record(store, upper)["book"] is None
        assert _record(store, lower) == lower_rec and store.audiobook_answers() == answers


def test_a_title_ending_in_its_own_number_is_named_whole(tmp_path):
    """`reading_title`: a first title whose own number isn't its volume (`ソードアート・オンライン 51`, volume 1 by its tag)
    names every title; `… 03` (volume 3, zero-padded) names the next by its volume."""
    recs = [{"title": "ソードアート・オンライン 51", "volume": "1"}, {"title": "ソードアート・オンライン 52", "volume": "2"}]
    assert ab.reading_title(recs) == "ソードアート・オンライン 51 + ソードアート・オンライン 52"
    recs = [{"title": f"{SEKAI} 03", "volume": "3"}, {"title": f"{SEKAI} 04", "volume": "4"}]
    assert ab.reading_title(recs) == f"{SEKAI} 03 + 4"


def test_a_volumes_own_older_mark_is_never_a_second_card_and_a_record_with_no_file_never_reads():
    """A mark under a volume's own key (from before it was read with its other volume) is no card of its own: only the
    reading's, on its first volume, is asked. A paired record holding no file never stands for the book."""
    language = "ja"
    store, _data_dir, src, _title, book, _files = _drop(language)
    with store:
        root = store.add_source(src)
        _look(store, language, root, first=True)
        got = connect_library.audiobook_of_book(store, book)
        lower = next(i for i in _heard(store) if i != got["item_id"])
        own = _record(store, lower)["book"]["key"]
        assert store.mark_audiobook_lineup(lower, own, "none") is True        # (its own pair's mark, as before)
        assert store.audiobook_mismatches() == []
        assert store.mark_audiobook_lineup(got["item_id"], got["key"], "none") is True
        assert [c["item_id"] for c in store.audiobook_mismatches()] == [got["item_id"]]
    rows = [("k1", 1, {"audiobook": {"files": [], "volume": None, "book": {"epub": book, "key": "a"}}}),
            ("k2", 2, {"audiobook": {"files": ["x.m4b"], "volume": None, "book": {"epub": book, "key": "b"}}})]
    assert [i for i, _r in store.audiobook_readings(rows).values()] == [2]
