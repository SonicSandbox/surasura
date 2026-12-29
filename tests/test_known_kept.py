"""KNOWN-KEPT: a ✓ never lowers a known count. A ✓ changes KnownWord.json, so the known words the last Generate kept in
the token store no longer fit the file, and a look before the next Generate (Stats, the Rarity slider, *Your word list*,
the paste box) counts without a tokenizer. It read every known word by its bare spelling: する (kept as 為る), 時間 (known
through 時間帯) and とても (迚も) dropped out, and a ✓ on an N5 word took N3 from 50 to 43 until the next Generate.

What a wrong answer would cost: progress that looks lost; or a word taken off the known words still counted known."""
import json
import os

import pytest

from app import analyzer, jlpt, word_list, zh_script
from app import token_index as ti
from app.path_utils import get_user_files_path
from app.services import word_lists

# known words whose spelling is not the word they are read as, or that make another word known
JA_KNOWN = ["する", "それ", "とても", "映画館", "時間帯", "お店", "アイリス-iris", "友達と学校へ行きました。", "先生"]
JA_LINES = ("友達と学校へ行きました。\nそれはとても面白い映画館だ。\nこの時間帯はお店が静かだ。\n勉強をする。\n"
            "先生の本を読む。\n雨の日は冒険をしない。\n新しい車を買う。\n")
ZH_KNOWN = ["電影院", "圖書館", "他們", "我喜歡學習中文。"]
ZH_LINES = "他们去电影院看电影。\n我喜欢学习中文。\n图书馆很大。\n今天下雨，我们不去冒险。\n"


class Library:
    """One title, its known words and its token store, the known words read as a Generate reads them."""

    def __init__(self, language, script, folder):
        self.language, self.script = language, script
        self.folder = get_user_files_path(language)
        os.makedirs(self.folder, exist_ok=True)
        self.path = os.path.join(self.folder, "KnownWord.json")
        self.rows, self.edits = {}, 0
        self.store = ti.open_store(language)
        self.tok = analyzer.JapaneseTokenizer() if language == "ja" else analyzer.ChineseTokenizer(script=script)
        title = folder / "title.txt"
        title.write_text(JA_LINES if language == "ja" else ZH_LINES, encoding="utf-8")
        self.store.reconcile([str(title)], ti.make_tokenizer(language, script=script))

    def write(self, **rows):
        """`word=status` rows written into the file (None: taken out), as a ✓ or its Undo leaves it."""
        for word, status in rows.items():
            self.rows.pop(word, None) if status is None else self.rows.__setitem__(word, status)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"words": [{"dictForm": w, "hasCard": 1} if s == "CARD" else {"dictForm": w, "knownStatus": s}
                                 for w, s in self.rows.items()]}, f, ensure_ascii=False)
        self.edits += 1                                 # (another time a write: the clock's step is never the test's)
        os.utime(self.path, (1_790_000_000 + self.edits, 1_790_000_000 + self.edits))

    def generate(self):
        return analyzer.read_known_words(self.store, self.path, ti.known_signature(self.path, self.script), self.tok)

    def look(self):
        lists = ti.preview_lists(self.store, self.language, self.folder, self.script)
        return lists["known_tuples"], lists["known_lemmas"]

    def known(self):
        """The library's words a look counts known."""
        tuples, lemmas = self.look()
        counts, _total = self.store.word_counts()
        return {key for key in counts if key in (tuples or ()) or key[0] in lemmas}


@pytest.fixture(params=[("ja", "asis"), ("zh", "s")], ids=["ja", "zh"])
def library(request, tmp_path, monkeypatch):
    language, script = request.param
    monkeypatch.setattr(analyzer, "SANITIZE_JA", language == "ja")
    monkeypatch.setattr(zh_script, "effective", lambda lang, wanted=None: script if lang == "zh" else "asis")
    for name in ("_KNOWN_KEPT", "_KNOWN_APPROX", "_IGNORED_ENTRIES"):
        monkeypatch.setattr(ti, name, {}, raising=False)
    got = Library(language, script, tmp_path)
    got.write(**{w: ("CARD" if i % 2 else "KNOWN") for i, w in enumerate(JA_KNOWN if language == "ja" else ZH_KNOWN)})
    got.generate()
    yield got
    got.store.close()


NEW = {"ja": "冒険", "zh": "冒險"}


def test_a_mark_takes_no_word_out_of_the_counts_and_its_undo_gives_back_what_stood(library):
    before, words = library.look(), library.known()
    assert len(words) > 5
    library.write(**{NEW[library.language]: "KNOWN"})
    tuples, lemmas = library.look()
    assert (tuples or set()) >= before[0] and lemmas >= before[1], "a ✓ lowers nothing"
    assert library.known() - words == {k for k in library.store.word_counts()[0] if k[0] in ("冒険", "冒险")}, \
        "and the marked word is known at once"
    library.write(**{NEW[library.language]: None})
    assert library.look() == before, "Undo: exactly what stood before"


def test_after_the_generate_nothing_moves_but_the_new_words_own_reading(library):
    library.write(**{NEW[library.language]: "KNOWN"})
    soon = library.look()
    done = library.generate()
    assert library.look() == done
    assert (soon[0] or set()) <= done[0] and soon[1] <= done[1]
    own = library.store.known_terms(library.script)[NEW[library.language]]
    assert done[0] - (soon[0] or set()) <= own[0] and done[1] - soon[1] <= own[1]


@pytest.mark.parametrize("status", [None, "UNKNOWN", "IGNORED"])
def test_a_word_taken_off_the_known_words_is_not_counted_by_its_kept_reading(library, status):
    word = "時間帯" if library.language == "ja" else "圖書館"
    gone = {"時間", "時間帯"} if library.language == "ja" else {"图书馆"}
    assert gone <= library.look()[1]
    library.write(**{word: status})
    tuples, lemmas = library.look()
    assert not gone & lemmas and not gone & {t[0] for t in tuples or ()}
    assert (tuples, lemmas) == library.generate(), "the very sets the next Generate reads"


def test_every_look_of_the_window_counts_by_the_kept_readings(library, monkeypatch):
    """Stats and the slider (`preview_lists`), *Your word list* and the paste box: one rule."""
    before = library.look()
    library.write(**{NEW[library.language]: "KNOWN"})
    monkeypatch.setattr(analyzer, "JapaneseTokenizer", None)        # (none of them may load a tokenizer)
    monkeypatch.setattr(analyzer, "ChineseTokenizer", None)
    assert (library.look()[0] or set()) >= before[0]
    assert word_lists._known(library.language, library.folder, library.script) == library.look()
    known = word_list._known(library.language, library.folder, library.script, None)
    assert all(known(key) for key in before[0])


def test_nothing_kept_or_another_switch_reads_the_spellings_as_before(library, monkeypatch):
    library.write(**{NEW[library.language]: "KNOWN"})
    spelled = (None, ti.preview_known_approx(library.folder, library.language, library.script))
    with monkeypatch.context() as patched:                          # a switch that decides how a word reads
        patched.setattr(ti.Store, "known_suffix", lambda self, settings=None: "|another")
        assert library.look() == spelled
    for raw in ("not a packed value", ""):                          # damaged; a store from before the readings
        library.store.set_meta("known_terms", raw)
        assert library.look() == spelled


def test_an_entry_of_another_shape_costs_no_other_word(library):
    """A hand-edited file: what isn't a word is left out alone, with the kept readings and without them."""
    library.write(**{NEW[library.language]: "KNOWN"})
    soon = library.look()
    with open(library.path, encoding="utf-8") as f:
        data = json.load(f)
    data["words"][1:1] = ["雨", None, 3, {"dictForm": 7, "knownStatus": "KNOWN"}, {"dictForm": None, "hasCard": 1}]
    with open(library.path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    assert library.look() == soon
    library.store.set_meta("known_terms", "")
    assert len(library.look()[1]) == len(data["words"]) - 5


def test_a_burst_of_marks_parses_the_file_once_a_mark_and_unpacks_the_readings_once(library, monkeypatch):
    from app import path_utils
    parsed, unpacked = [], []
    real_text, real_unpack = path_utils.read_text, ti.Store._unpacked_terms
    monkeypatch.setattr(ti, "_TERMS_READ", [None])
    monkeypatch.setattr(path_utils, "read_text", lambda path, *a, **k: parsed.append(os.path.basename(path))
                        or real_text(path, *a, **k))
    monkeypatch.setattr(ti.Store, "_unpacked_terms", staticmethod(lambda raw: unpacked.append(1) or real_unpack(raw)))
    for word in ("雨", "車", "本") if library.language == "ja" else ("雨", "大", "看"):
        library.write(**{word: "KNOWN"})
        first = library.look()
        first[0].clear()                                            # (a caller's sets are its own)
        assert library.look()[0] and word in library.look()[1]
    assert parsed.count("KnownWord.json") == 3 and len(unpacked) == 1


def test_the_readings_a_look_keeps_are_out_of_the_collectors_sight(library, monkeypatch):
    """Each read of Stats ends with a full collection, the window's thread waiting: 12,000 terms' sets were 9 ms of it."""
    import gc
    monkeypatch.setattr(ti, "_TERMS_READ", [None])
    library.write(**{"雨": "KNOWN"})
    library.look()
    for _pass in range(3):                              # (a tuple goes out of sight one pass after what it holds)
        gc.collect()
    kept = ti._TERMS_READ[0][2]
    assert kept and not [term for term, read in kept.items() if gc.is_tracked(read) or any(map(gc.is_tracked, read))]


def test_a_jlpt_mark_lowers_no_level_and_undo_gives_every_level_back(tmp_path, monkeypatch):
    """The page of the fault: ✓ on 雨 (N5), automatic Generate off."""
    monkeypatch.setattr(analyzer, "SANITIZE_JA", True)
    library = Library("ja", "asis", tmp_path)
    try:
        library.write(**dict.fromkeys(JA_KNOWN, "KNOWN"))
        library.generate()

        def levels():
            return {x.name: x.known for x in jlpt.read("ja", store=library.store, user_files=library.folder).levels}
        before = levels()
        library.write(雨="KNOWN")
        soon = levels()
        assert soon == {**before, "N5": before["N5"] + 1}
        library.generate()
        assert levels() == soon, "the Generate moves nothing more"
        library.write(雨=None)
        assert levels() == before
    finally:
        library.store.close()


def test_a_studied_kana_card_counts_for_the_word_its_sentence_shows_after_a_mark(tmp_path, monkeypatch):
    """KANA-KNOWN: かなう in 兄にかないません is 敵う, never 叶う, before a ✓ and after it."""
    monkeypatch.setattr(analyzer, "SANITIZE_JA", True)
    library = Library("ja", "asis", tmp_path)
    try:
        side = ti.kana_sentences_path(library.path)
        with open(side, "w", encoding="utf-8") as f:
            json.dump({"version": 1, "notes": {"1": ["かなう", "私は兄にかないません。"]}}, f, ensure_ascii=False)
        library.write(かなう="CARD", する="KNOWN")
        library.generate()
        before = library.look()
        assert "敵う" in before[1]
        library.write(冒険="KNOWN")
        assert library.look()[1] == before[1] | {"冒険"}
        os.remove(side)                                             # its sentence gone: the card is its spelling again
        assert "敵う" not in library.look()[1] and "かなう" in library.look()[1]
    finally:
        library.store.close()
