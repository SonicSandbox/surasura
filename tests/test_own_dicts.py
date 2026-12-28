"""The learner's own Anki Miner dictionaries, read for the journey's *Yours* (J-DATA; SPEC §5.1, §5.2):
`app/own_dicts.py` — read-only, in chain order, first hit; a missing, locked or foreign index is no hit, quietly.

What a wrong answer would cost a learner: the page saying something other than what their card will say (the wrong
dictionary first, a disabled one read), a page that fails to build because Anki Miner changed its format, markup from
a dictionary running inside the page, or a write into Anki Miner's folder."""
import json
import os
import sqlite3

import pytest

from app import own_dicts

SCHEMA = ("CREATE TABLE entries (id INTEGER PRIMARY KEY, term TEXT NOT NULL, reading TEXT, content TEXT NOT NULL, "
          "tags TEXT NOT NULL DEFAULT '', rules TEXT NOT NULL DEFAULT '', score INTEGER DEFAULT 0, sequence INTEGER);"
          "CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT);")


def _dict(root, dict_id, title, rows):
    folder = os.path.join(root, "dicts", dict_id)
    os.makedirs(folder, exist_ok=True)
    conn = sqlite3.connect(os.path.join(folder, "index.sqlite"))
    conn.executescript(SCHEMA)
    conn.execute("INSERT INTO meta VALUES ('source_name', ?)", (title,))
    conn.executemany("INSERT INTO entries (term, reading, content, score, sequence) VALUES (?, ?, ?, ?, ?)", rows)
    conn.commit()
    conn.close()


def _chain(root, *entries):
    with open(os.path.join(root, "gui_config.json"), "w", encoding="utf-8") as f:
        json.dump({"dictionary_chain": [{"kind": "indexed", "dict_id": d, "enabled": on} for d, on in entries]}, f)


@pytest.fixture
def home(tmp_path):
    root = str(tmp_path / ".anki_miner")
    _dict(root, "daijirin", "大辞林", [
        ("冒険", "ぼうけん", '<li><div>危険を冒して行うこと。</div><div>成功の確かでないことをあえてすること。</div></li>', 5, 10),
        ("支度", "したく", "<ul><li>用意すること。準備。</li></ul>", 5, 11)])
    _dict(root, "jmdict-english", "JMdict", [
        ("冒険", "ぼうけん", "<li>adventure</li>", 1, 20), ("峠", "とうげ", "<li>mountain pass</li>", 1, 21)])
    own_dicts._MEMO.clear()
    return root


def test_the_first_dictionary_in_the_chain_with_a_hit_wins_as_main_definition(home):
    _chain(home, ("daijirin", True), ("jmdict-english", True))
    found = own_dicts.lookup([("冒険", "ボウケン"), ("峠", "トウゲ"), ("未知語", "ミチゴ")], root=home)
    assert found[("冒険", "ボウケン")] == ("大辞林", "危険を冒して行うこと。\n成功の確かでないことをあえてすること。")
    assert found[("峠", "トウゲ")] == ("JMdict", "mountain pass")
    assert ("未知語", "ミチゴ") not in found


def test_a_disabled_dictionary_is_never_read(home):
    _chain(home, ("daijirin", False), ("jmdict-english", True))
    assert own_dicts.lookup([("冒険", "ボウケン")], root=home) == {("冒険", "ボウケン"): ("JMdict", "adventure")}


def test_markup_comes_out_as_plain_text_never_html(home):
    _dict(home, "odd", "Odd", [("冒険", "ぼうけん", '<script>alert(1)</script><b onclick="x">冒</b>&amp;険', 9, 1)])
    _chain(home, ("odd", True))
    title, text = own_dicts.lookup([("冒険", "ボウケン")], root=home)[("冒険", "ボウケン")]
    assert "<" not in text and ">" not in text and text.endswith("冒&険")


def test_a_redirect_row_is_followed_one_hop(home):
    _dict(home, "jitendex", "Jitendex", [("気付く", "きづく", "⟶ 気づく", 9, -30), ("気づく", "きづく", "<li>to notice</li>", 1, 30)])
    _chain(home, ("jitendex", True))
    assert own_dicts.lookup([("気付く", "キヅク")], root=home)[("気付く", "キヅク")] == ("Jitendex", "to notice")


def test_without_anki_miner_or_with_a_foreign_index_nothing_is_found_quietly(home, tmp_path):
    assert own_dicts.lookup([("冒険", "ボウケン")], root=str(tmp_path / "nobody")) == {}
    folder = os.path.join(home, "dicts", "broken")
    os.makedirs(folder)
    with open(os.path.join(folder, "index.sqlite"), "wb") as f:
        f.write(b"not a database")
    _dict(home, "otherschema", "Other", [])
    conn = sqlite3.connect(os.path.join(home, "dicts", "otherschema", "index.sqlite"))
    conn.execute("DROP TABLE entries")
    conn.commit()
    conn.close()
    _chain(home, ("broken", True), ("otherschema", True), ("../escape", True), ("jmdict-english", True))
    assert own_dicts.lookup([("冒険", "ボウケン")], root=home) == {("冒険", "ボウケン"): ("JMdict", "adventure")}
    with open(os.path.join(home, "gui_config.json"), "w", encoding="utf-8") as f:
        f.write("{ not json")
    assert own_dicts.lookup([("冒険", "ボウケン")], root=home) == {}


def test_a_dictionary_whose_path_sqlite_cannot_take_is_no_hit_never_an_error(home, monkeypatch):
    # A relative home (ANKI_MINER_HOME set to "dicts") can't become a file: URI; the lookup must still answer.
    _chain(home, ("daijirin", True), ("jmdict-english", True))
    real = own_dicts._open
    monkeypatch.setattr(own_dicts, "_open", lambda path: real("relative/index.sqlite") if "daijirin" in path else real(path))
    assert own_dicts.lookup([("冒険", "ボウケン")], root=home) == {("冒険", "ボウケン"): ("JMdict", "adventure")}


def test_nothing_is_written_into_anki_miner_s_folder(home):
    _chain(home, ("daijirin", True))
    before = {os.path.join(d, f): os.stat(os.path.join(d, f)).st_mtime_ns for d, _s, fs in os.walk(home) for f in fs}
    own_dicts.lookup([("冒険", "ボウケン"), ("支度", "シタク")], root=home)
    after = {os.path.join(d, f): os.stat(os.path.join(d, f)).st_mtime_ns for d, _s, fs in os.walk(home) for f in fs}
    assert after == before                               # no journal, no wal, no file touched


def test_a_changed_dictionary_is_read_again(home):
    _chain(home, ("jmdict-english", True))
    assert own_dicts.lookup([("峠", "トウゲ")], root=home)
    conn = sqlite3.connect(os.path.join(home, "dicts", "jmdict-english", "index.sqlite"))
    conn.execute("UPDATE entries SET content = '<li>(mountain) pass; ridge</li>' WHERE term = '峠'")
    conn.commit()
    conn.close()
    os.utime(os.path.join(home, "dicts", "jmdict-english", "index.sqlite"), ns=(1, 1))
    assert own_dicts.lookup([("峠", "トウゲ")], root=home)[("峠", "トウゲ")][1] == "(mountain) pass; ridge"


def test_the_learner_s_kanjium_copy_is_read_as_it_is(home):
    folder = os.path.join(home, "pitch", "kanjium-pitch")
    os.makedirs(folder)
    with open(os.path.join(folder, "source.txt"), "w", encoding="utf-8", newline="\r\n") as f:
        f.write("一生懸命\tいっしょうけんめい\t5\n遠く\tとおく\t(副)0,(名)3\n")
    table = own_dicts.kanjium(home)
    assert table["一生懸命"] == {"いっしょうけんめい": "5"} and table["遠く"]["とおく"] == "(副)0,(名)3"
    assert own_dicts.kanjium(os.path.join(home, "none")) == {}


# --- the page's memo on disk (JOURNEY-SPEED, 3.0.22) ------------------------------------------------------------- #
# A render is a process of its own, so `_MEMO` never answers it: at 20,000 files the journey asked every dictionary for
# every word at every redraw (1,775 queries, 0.14 s) and scanned the whole Kanjium copy (0.04 s). `Memo` keeps the
# page's answers in the local data folder; a warm render must be the cold one, byte for byte.

PAGE = [("冒険", "ボウケン"), ("峠", "トウゲ"), ("未知語", "ミチゴ")]    # the first's, the second's only, nobody's


def _never(*_a, **_k):
    raise AssertionError("a warm render asked a dictionary again")


def test_a_saved_memo_answers_the_next_render_without_asking_a_dictionary(home, tmp_path, monkeypatch):
    _chain(home, ("daijirin", True), ("jmdict-english", True))
    path = str(tmp_path / "local" / "journey" / "own-ja.json")
    plain = own_dicts.lookup(PAGE, root=home)
    own_dicts._MEMO.clear()
    cold_memo = own_dicts.Memo(path)
    cold = own_dicts.lookup(PAGE, root=home, memo=cold_memo)
    cold_memo.save()
    assert cold == plain and cold[("峠", "トウゲ")] == ("JMdict", "mountain pass") and len(cold) == 2
    own_dicts._MEMO.clear()                                   # the next render: a new process
    monkeypatch.setattr(own_dicts, "_entry", _never)
    monkeypatch.setattr(own_dicts, "_open", _never)
    warm = own_dicts.lookup(PAGE, root=home, memo=own_dicts.Memo(path))
    assert warm == plain and list(warm) == list(plain)        # the same answers, in the same order


def test_a_changed_dictionary_or_chain_order_is_never_answered_from_the_memo(home, tmp_path):
    path = str(tmp_path / "own-ja.json")
    _chain(home, ("daijirin", True), ("jmdict-english", True))
    memo = own_dicts.Memo(path)
    own_dicts.lookup(PAGE, root=home, memo=memo)
    memo.save()
    own_dicts._MEMO.clear()
    _chain(home, ("jmdict-english", True), ("daijirin", True))          # the learner put English first
    memo = own_dicts.Memo(path)
    assert own_dicts.lookup(PAGE, root=home, memo=memo)[("冒険", "ボウケン")] == ("JMdict", "adventure")
    memo.save()
    own_dicts._MEMO.clear()
    db = os.path.join(home, "dicts", "jmdict-english", "index.sqlite")
    conn = sqlite3.connect(db)
    conn.execute("UPDATE entries SET content = '<li>(mountain) pass; ridge</li>' WHERE term = '峠'")
    conn.commit()
    conn.close()
    os.utime(db, ns=(1, 1))                                             # re-indexed by Anki Miner
    found = own_dicts.lookup(PAGE, root=home, memo=own_dicts.Memo(path))
    assert found[("峠", "トウゲ")] == ("JMdict", "(mountain) pass; ridge")


def test_a_word_met_with_a_failed_read_is_never_kept_for_the_next_render(home, tmp_path, monkeypatch):
    # A dictionary locked mid-index is no hit for this page, quietly; never "no hit" for every page after it
    _chain(home, ("daijirin", True), ("jmdict-english", True))
    path = str(tmp_path / "own-ja.json")
    real = own_dicts._entry

    def locked(conn, word, reading):
        if word == "冒険" and own_dicts._title(conn, "") == "大辞林":      # the first dictionary only
            raise sqlite3.OperationalError("database is locked")
        return real(conn, word, reading)
    monkeypatch.setattr(own_dicts, "_entry", locked)
    memo = own_dicts.Memo(path)
    assert own_dicts.lookup(PAGE, root=home, memo=memo)[("冒険", "ボウケン")] == ("JMdict", "adventure")
    memo.save()
    monkeypatch.setattr(own_dicts, "_entry", real)
    own_dicts._MEMO.clear()
    found = own_dicts.lookup(PAGE, root=home, memo=own_dicts.Memo(path))
    assert found[("冒険", "ボウケン")][0] == "大辞林" and found[("峠", "トウゲ")] == ("JMdict", "mountain pass")


@pytest.mark.parametrize("held", ['{"v": 1, "d_key": ', '{"v": 1, "d_key": "x", "d": []}', "[]", "",
                                  '{"v": 99, "d_key": "x", "d": {}}'])
def test_a_damaged_memo_or_another_format_is_no_memo(home, tmp_path, held):
    _chain(home, ("daijirin", True), ("jmdict-english", True))
    path = str(tmp_path / "own-ja.json")
    with open(path, "w", encoding="utf-8") as f:
        f.write(held)
    plain = own_dicts.lookup(PAGE, root=home)
    own_dicts._MEMO.clear()
    memo = own_dicts.Memo(path)
    assert own_dicts.lookup(PAGE, root=home, memo=memo) == plain
    memo.save()
    assert json.load(open(path, encoding="utf-8"))["v"] == own_dicts.FORMAT


def test_a_damaged_answer_is_looked_up_again(home, tmp_path):
    _chain(home, ("daijirin", True), ("jmdict-english", True))
    path = str(tmp_path / "own-ja.json")
    memo = own_dicts.Memo(path)
    plain = own_dicts.lookup(PAGE, root=home, memo=memo)
    memo.save()
    data = json.load(open(path, encoding="utf-8"))
    data["d"]["冒険\tボウケン"] = ["only a title"]
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    own_dicts._MEMO.clear()
    again = own_dicts.Memo(path)
    assert own_dicts.lookup(PAGE, root=home, memo=again) == plain
    again.save()                                              # and mended, so the next render needn't ask again
    assert json.load(open(path, encoding="utf-8"))["d"]["冒険	ボウケン"] == list(plain[("冒険", "ボウケン")])


def test_the_memo_is_pruned_to_the_page_and_keeps_a_half_the_page_never_asked(home, tmp_path):
    _chain(home, ("daijirin", True), ("jmdict-english", True))
    folder = os.path.join(home, "pitch", "kanjium-pitch")
    os.makedirs(folder)
    with open(os.path.join(folder, "source.txt"), "w", encoding="utf-8") as f:
        f.write("冒険\tぼうけん\t0\n")
    path = str(tmp_path / "own-ja.json")
    memo = own_dicts.Memo(path)
    own_dicts.lookup(PAGE, root=home, memo=memo)
    own_dicts.kanjium(home, words={"冒険", "峠"}, memo=memo)
    memo.save()
    held = json.load(open(path, encoding="utf-8"))
    assert len(held["d"]) == 3 and held["d"]["未知語\tミチゴ"] is None          # a miss is kept: most words are
    assert held["k"] == {"冒険": {"ぼうけん": "0"}, "峠": None}
    fewer = own_dicts.Memo(path)                              # a page of one word, with Meanings at English
    own_dicts.kanjium(home, words={"峠"}, memo=fewer)
    fewer.save()
    held = json.load(open(path, encoding="utf-8"))
    assert held["k"] == {"峠": None} and len(held["d"]) == 3   # the dictionaries' half, never asked, kept whole


def test_a_saved_memo_answers_the_kanjium_copy_without_opening_it_and_a_new_copy_is_read(home, tmp_path, monkeypatch):
    folder = os.path.join(home, "pitch", "kanjium-pitch")
    os.makedirs(folder)
    copy = os.path.join(folder, "source.txt")
    with open(copy, "w", encoding="utf-8", newline="\r\n") as f:
        f.write("一生懸命\tいっしょうけんめい\t5\n遠く\tとおく\t(副)0,(名)3\n遠く\tえんく\t1\n")
    path = str(tmp_path / "own-ja.json")
    words = {"遠く", "一生懸命", "未知語"}
    plain = own_dicts.kanjium(home, words=words)
    memo = own_dicts.Memo(path)
    assert own_dicts.kanjium(home, words=words, memo=memo) == plain
    memo.save()

    def never(path, *a, **k):
        assert not str(path).endswith("source.txt"), "a warm render scanned the copy again"
        return open(path, *a, **k)
    monkeypatch.setattr(own_dicts, "open", never, raising=False)
    warm = own_dicts.kanjium(home, words=words, memo=own_dicts.Memo(path))
    assert warm == plain and list(warm["遠く"]) == ["とおく", "えんく"]         # the copy's order: the card's first
    monkeypatch.delattr(own_dicts, "open")
    with open(copy, "a", encoding="utf-8") as f:
        f.write("未知語\tみちご\t2\n")                           # Anki Miner downloaded a newer copy
    assert own_dicts.kanjium(home, words=words, memo=own_dicts.Memo(path))["未知語"] == {"みちご": "2"}


def test_the_memo_lives_in_the_local_data_folder_never_in_results():
    path = own_dicts.memo_path("zh")
    local = os.path.join(os.environ["SURASURA_TEST_ROOT"], "local")
    assert path == os.path.join(local, "journey", "own-zh.json")


def test_an_unwritable_memo_never_fails_the_page(home, tmp_path):
    _chain(home, ("daijirin", True), ("jmdict-english", True))
    blocker = tmp_path / "journey"
    blocker.write_text("a file where the folder goes", encoding="utf-8")
    memo = own_dicts.Memo(str(blocker / "own-ja.json"))
    assert own_dicts.lookup(PAGE, root=home, memo=memo)[("峠", "トウゲ")] == ("JMdict", "mountain pass")
    memo.save()                                               # quietly nothing
    assert blocker.read_text(encoding="utf-8") == "a file where the folder goes"
    assert not [n for n in os.listdir(tmp_path) if n.endswith(".tmp")]


def test_a_title_that_could_not_be_read_is_shown_but_never_kept(home, tmp_path, monkeypatch):
    # The definition read, then the dictionary's name failed (a lock between the two queries): the page shows the
    # dictionary's id this once; the next render reads the name again, never the id from the memo
    _chain(home, ("daijirin", True), ("jmdict-english", True))
    path = str(tmp_path / "own-ja.json")
    real = own_dicts._title

    def locked(conn, dict_id, strict=False):
        if strict:
            raise sqlite3.OperationalError("database is locked")
        return real(conn, dict_id, strict)
    monkeypatch.setattr(own_dicts, "_title", locked)
    memo = own_dicts.Memo(path)
    assert own_dicts.lookup(PAGE, root=home, memo=memo)[("峠", "トウゲ")] == ("jmdict-english", "mountain pass")
    memo.save()
    monkeypatch.setattr(own_dicts, "_title", real)
    own_dicts._MEMO.clear()
    assert own_dicts.lookup(PAGE, root=home, memo=own_dicts.Memo(path))[("峠", "トウゲ")] == ("JMdict", "mountain pass")


def test_a_release_that_keeps_more_of_a_definition_never_serves_the_shorter_one(home, tmp_path, monkeypatch):
    _chain(home, ("daijirin", True))
    path = str(tmp_path / "own-ja.json")
    monkeypatch.setattr(own_dicts, "TEXT_MAX", 5)
    memo = own_dicts.Memo(path)
    assert own_dicts.lookup(PAGE, root=home, memo=memo)[("冒険", "ボウケン")][1] == "危険を冒し…"
    memo.save()
    monkeypatch.setattr(own_dicts, "TEXT_MAX", 1200)
    own_dicts._MEMO.clear()
    found = own_dicts.lookup(PAGE, root=home, memo=own_dicts.Memo(path))
    assert found[("冒険", "ボウケン")][1] == "危険を冒して行うこと。\n成功の確かでないことをあえてすること。"


# --- Anki Miner 3.14's schema 7 (2026-12-04, a tester: no definition for any word on the journey) ------------------- #
# From 3.14.0 Anki Miner keeps each definition deflated against a preset its index holds (`entries.content` a BLOB,
# table `content_dict`; its `storage.py` ContentCodec: raw deflate, level 6, the preset ~32 KiB of evenly spaced rows),
# and a learner's *Reimport All* turns every index into it. Read as text, every word was no hit (and a Jitendex
# redirect row raised), so *Yours* went blank — and the page's memo kept those misses. Built here as 3.14 builds them.

def _deflate_preset(samples):
    """Anki Miner's `build_content_dict`: evenly spaced rows, about 32 KiB of them, the last 32 KiB kept."""
    encoded = [s.encode("utf-8") for s in samples if s]
    average = sum(map(len, encoded)) / len(encoded)
    wanted = max(1, int(32 * 1024 / max(average, 1.0)))
    return b"".join(encoded[::max(1, len(encoded) // wanted)])[-32 * 1024:]


def _dict7(root, dict_id, title, rows, damaged=()):
    """A schema-7 index as Anki Miner 3.14 writes it; `damaged`: the (term, sequence) rows whose bytes are cut short."""
    import zlib
    folder = os.path.join(root, "dicts", dict_id)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "index.sqlite")
    if os.path.exists(path):
        os.remove(path)
    preset = _deflate_preset([r[2] for r in rows])
    primed = zlib.compressobj(6, zlib.DEFLATED, -15, zlib.DEF_MEM_LEVEL, zlib.Z_DEFAULT_STRATEGY, preset)

    def deflate(text):
        one = primed.copy()
        return one.compress(text.encode("utf-8")) + one.flush()
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA.replace("content TEXT NOT NULL", "content BLOB NOT NULL")
                       + "CREATE TABLE content_dict (data BLOB NOT NULL);")
    conn.execute("INSERT INTO meta VALUES ('source_name', ?)", (title,))
    conn.execute("INSERT INTO meta VALUES ('schema_version', '7')")
    conn.execute("INSERT INTO content_dict VALUES (?)", (preset,))
    conn.executemany("INSERT INTO entries (term, reading, content, score, sequence) VALUES (?, ?, ?, ?, ?)",
                     [(t, r, deflate(c)[:3] if (t, q) in damaged else deflate(c), s, q) for t, r, c, s, q in rows])
    conn.commit()
    conn.close()


JITENDEX7 = [("冒険", "ぼうけん", '<ul><li><span class="gloss">adventure</span></li><li>venture</li></ul>', 9, 40),
             ("気付く", "きづく", "⟶ 気づく", 9, -41),
             ("気づく", "きづく", '<ul><li><span class="gloss">to notice; to recognize</span></li></ul>', 1, 41),
             ("支度", "したく", '<ul><li><span class="gloss">preparation; arrangements</span></li></ul>', 5, 42)]
CEDICT7 = [("认真", "rèn zhēn", '<ul><li>conscientious</li><li>earnest</li><li>serious</li></ul>', 5, 50),
           ("冒险", "mào xiǎn", '<ul><li>to take risks</li><li>to take chances</li><li>adventure</li></ul>', 5, 51)]


def test_a_reimported_3_14_dictionary_answers_again_ja(home):
    _dict7(home, "jitendex", "Jitendex", JITENDEX7)
    _chain(home, ("jitendex", True), ("jmdict-english", True))
    found = own_dicts.lookup([("冒険", "ボウケン"), ("支度", "シタク"), ("峠", "トウゲ")], root=home)
    assert found[("冒険", "ボウケン")] == ("Jitendex", "adventure\nventure")      # the first in the chain, as before
    assert found[("支度", "シタク")] == ("Jitendex", "preparation; arrangements")
    assert found[("峠", "トウゲ")] == ("JMdict", "mountain pass")                 # a schema-6 one beside it still read


def test_a_reimported_3_14_dictionary_answers_again_zh(home):
    _dict7(home, "cc-cedict", "CC-CEDICT", CEDICT7)
    _chain(home, ("cc-cedict", True))
    found = own_dicts.lookup([("认真", "rèn zhēn"), ("冒险", "mào xiǎn"), ("没有的词", "")], root=home)
    assert found == {("认真", "rèn zhēn"): ("CC-CEDICT", "conscientious\nearnest\nserious"),
                     ("冒险", "mào xiǎn"): ("CC-CEDICT", "to take risks\nto take chances\nadventure")}


def test_a_3_14_redirect_row_is_read_then_followed_one_hop(home):
    # its arrow is inside the deflated bytes: read before the redirect check, or the whole page's Yours was lost
    _dict7(home, "jitendex", "Jitendex", JITENDEX7)
    _chain(home, ("jitendex", True))
    found = own_dicts.lookup([("気付く", "キヅク"), ("冒険", "ボウケン")], root=home)
    assert found[("気付く", "キヅク")] == ("Jitendex", "to notice; to recognize")
    assert found[("冒険", "ボウケン")] == ("Jitendex", "adventure\nventure")


def test_a_row_that_will_not_inflate_is_no_hit_there_and_never_kept(home, tmp_path):
    # one damaged row: the next dictionary answers this page, and the next render asks again (a failed read)
    _dict7(home, "jitendex", "Jitendex", JITENDEX7, damaged=(("冒険", 40),))
    _chain(home, ("jitendex", True), ("jmdict-english", True))
    path = str(tmp_path / "own-ja.json")
    memo = own_dicts.Memo(path)
    found = own_dicts.lookup([("冒険", "ボウケン"), ("支度", "シタク")], root=home, memo=memo)
    assert found[("冒険", "ボウケン")] == ("JMdict", "adventure")
    assert found[("支度", "シタク")] == ("Jitendex", "preparation; arrangements")
    memo.save()
    assert "冒険\tボウケン" not in json.load(open(path, encoding="utf-8"))["d"]


def test_misses_a_3_0_22_page_kept_from_a_3_14_dictionary_are_never_served(home, tmp_path):
    # 3.0.22's memo kept every word as a clean miss under the reimported index's stamp: that format is read no more
    _dict7(home, "jitendex", "Jitendex", JITENDEX7)
    _chain(home, ("jitendex", True))
    links = own_dicts.chain(home)
    old_key = json.dumps([1, own_dicts.TEXT_MAX, own_dicts.ROWS_MAX, home, own_dicts.stamp(links)], ensure_ascii=False)
    path = str(tmp_path / "own-ja.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"v": 1, "d_key": old_key, "d": {"冒険\tボウケン": None}, "k_key": None, "k": {}}, f)
    found = own_dicts.lookup([("冒険", "ボウケン")], root=home, memo=own_dicts.Memo(path))
    assert found == {("冒険", "ボウケン"): ("Jitendex", "adventure\nventure")}


def test_a_damaged_sense_never_shown_neither_hides_the_word_nor_is_read(home):
    # 支度's best entry is whole; another entry of it (never shown: only the best entry's rows are) is cut short
    rows = JITENDEX7 + [("支度", "したく", "<ul><li>(archaic) dressing up</li></ul>", 1, 43)]
    _dict7(home, "jitendex", "Jitendex", rows, damaged=(("支度", 43),))
    _chain(home, ("jitendex", True), ("jmdict-english", True))
    assert own_dicts.lookup([("支度", "シタク")], root=home) == {("支度", "シタク"): ("Jitendex", "preparation; arrangements")}


def test_a_preset_stored_as_text_is_no_hit_never_an_error(home):
    _dict7(home, "jitendex", "Jitendex", JITENDEX7)
    conn = sqlite3.connect(os.path.join(home, "dicts", "jitendex", "index.sqlite"))
    conn.execute("UPDATE content_dict SET data = 'not a preset'")
    conn.commit()
    conn.close()
    _chain(home, ("jitendex", True), ("jmdict-english", True))
    assert own_dicts.lookup([("冒険", "ボウケン")], root=home) == {("冒険", "ボウケン"): ("JMdict", "adventure")}


@pytest.mark.parametrize("names, slot, gone", [
    ((), None, False), (("Jitendex.org [2026-06-06]", "JMdict"), None, False), (("JMdict [2024-03-01]",), None, True),
    (("JMdict [2024-03-01]",), 7, False), (("JMdict [2024-03-01]",), 6, True)],
    ids=["none", "another's or undated", "to put in", "there and current", "of an older index"])
def test_a_dictionary_anki_miners_setup_would_delete_is_known_before(tmp_path, names, slot, gone):
    for n, name in enumerate(names):
        folder = tmp_path / "dicts" / f"own-{n}"
        folder.mkdir(parents=True)
        (folder / "meta.json").write_text(json.dumps({"source_name": name, "schema_version": "7"}), encoding="utf-8")
    if slot:
        (tmp_path / "dicts" / "jmdict-english").mkdir()
        (tmp_path / "dicts" / "jmdict-english" / "meta.json").write_text(
            json.dumps({"source_name": "JMdict [2026-12-27]", "schema_version": str(slot)}), encoding="utf-8")
    assert own_dicts.setup_deletes("ja", "3.15.0", None, str(tmp_path)) is gone


# --- OWN-RUBY: a word's furigana inside a definition ------------------------------------------------------------------ #
@pytest.mark.parametrize("content, text", [
    ("<li><ruby>友人<rt>ゆうじん</rt></ruby>に<ruby>会<rt>あ</rt></ruby>う。</li>", "友人に会う。"),
    ("<li><ruby>友人<rp>（</rp><rt>ゆうじん</rt><rp>）</rp></ruby>と話す。</li>", "友人と話す。"),
    ("<ruby>東<rt>とう</rt>京<rt>きょう</rt></ruby>へ行く。", "東京へ行く。"),
    ("<ruby>友人<rt>ゆうじん<rt>friend</ruby>と話す。", "友人と話す。"),                  # its </rt> left out, as HTML lets one
    ("<ruby>友人<rt><span>ゆう</span>じん</rt></ruby>と話す。", "友人と話す。"),
    ("<ruby>友人<rt>ゆう<br>じん</rt></ruby>と<RUBY>話<RTC><RT>はな</RT></RTC></RUBY>す。", "友人と話す。"),
    ("<li>危険を冒して行うこと。</li>", "危険を冒して行うこと。"),                          # none: as it was
    ("<li>友人（ゆうじん）と話す。</li>", "友人（ゆうじん）と話す。"),                      # a reading written out is text
    ("<div><ruby>友人<rt>ゆうじん</div><div>と話す。</div>", "友人ゆうじん\nと話す。"),       # never closed: all of it stays
    ("<ruby>友人<rt>ゆうじんと話す。", "友人ゆうじんと話す。"),
    ("<ruby>友人<rt>ゆうじん<ruby>会<rt>あ</rt></ruby>う。", "友人ゆうじん会う。"),
    ("</rt>友人</ruby>と話す。", "友人と話す。"),
])
def test_a_definitions_furigana_is_left_out_and_nothing_after_an_unclosed_one_is_lost(content, text):
    assert own_dicts.to_text(content) == text


def test_a_memo_kept_with_the_furigana_inside_is_never_served(home, tmp_path):
    _dict(home, "ruby", "国語", [("冒険", "ぼうけん", "<li><ruby>友人<rt>ゆうじん</rt></ruby>との冒険。</li>", 9, 1)])
    _chain(home, ("ruby", True))
    path, before = str(tmp_path / "own-ja.json"), 2                    # the memo's format before
    memo = own_dicts.Memo(path)
    asked = {("冒険", "ボウケン"): ("国語", "友人との冒険。")}
    assert own_dicts.lookup(list(asked), root=home, memo=memo) == asked
    memo.save()
    with open(path, encoding="utf-8") as f:
        held = f.read().replace("友人との", "友人ゆうじんとの").replace(f'"v":{own_dicts.FORMAT}', f'"v":{before}')
    with open(path, "w", encoding="utf-8") as f:
        f.write(held)
    own_dicts._MEMO.clear()
    assert own_dicts.lookup(list(asked), root=home, memo=own_dicts.Memo(path)) == asked
