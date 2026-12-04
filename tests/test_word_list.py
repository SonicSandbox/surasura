"""*Your word list* (WHITELIST, WL-1; `app/word_list.py`): the list file, its import and how its entries are found
among the library's words — on a real Japanese idol-story list and a real Chinese night-market list
(`tests/Test Resources/<lang>/word_list/`), each beside the library map a run over such content writes.

What a wrong answer would cost: an entry lost to the file's encoding (a BOM, UTF-16, Windows' CP932) or to a CSV's
header; a spelling with two readings listed once (流行: リュウコウ and ハヤリ); a word typed in kana that the library
writes in kanji never found (がんばる → 頑張る); an entry that only starts a longer word matched as if it were it (一回 is
not 一回戦); a learner's list overwritten or deleted with no copy; another language's map read as this one's; the
library map read again on every pick.
"""
import os
import shutil

import pytest

from app import anki_match, frequency_lists, path_utils, word_list

# The run's (lemma, reading) keys each Japanese entry of idol.txt reaches in its library map.
JA_REACHED = {
    "アイドル": {("アイドル", "アイドル")},
    "流行": {("流行", "リュウコウ"), ("流行", "ハヤリ")},       # both readings: Sonic's 7 (12-03)
    "練習": {("練習", "レンシュウ")},
    "ステージ": {("ステージ", "ステージ")},
    "緊張": {("緊張", "キンチョウ")},
    "応援": {("応援", "オウエン")},
    "きらきら": {("キラキラ", "キラキラ")},                     # typed in hiragana, written in katakana: the kana fold
    "引きずる": {("引き摺る", "ヒキズル")},                     # the content's spelling, not UniDic's lemma
    "お伽話": {("御伽話", "オトギバナシ")},
    "がんばる": {("頑張る", "ガンバル")},                       # typed in kana, the library writes it in kanji
    "笑顔": {("笑顔", "エガオ")},
    "夢": {("夢", "ユメ")},                                     # a one-character word that is its own lemma
}
JA_ALL = set(JA_REACHED) | {"一回", "宇宙飛行士", "可愛い"}


@pytest.fixture
def ja_list(ja_resources_dir):
    return os.path.join(ja_resources_dir, "word_list", "idol.txt")


@pytest.fixture
def ja_map(ja_resources_dir):
    return os.path.join(ja_resources_dir, "word_list", "library_frequency.json")


@pytest.fixture
def zh_list(zh_resources_dir):
    return os.path.join(zh_resources_dir, "word_list", "night_market.txt")


@pytest.fixture
def zh_map(zh_resources_dir):
    return os.path.join(zh_resources_dir, "word_list", "library_frequency.json")


def _text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _write(tmp_path, name, text, encoding="utf-8", newline="\n"):
    path = tmp_path / name
    with open(path, "w", encoding=encoding, newline=newline) as f:
        f.write(text)
    return str(path)


def _trash(language):
    folder = os.path.join(path_utils.get_user_files_path(language), ".trash")
    return sorted(os.listdir(folder)) if os.path.isdir(folder) else []


# --- reading the file ----------------------------------------------------------------------------------------------- #
def test_a_japanese_list_reads_each_line_once_without_its_comment(ja_list):
    assert word_list.read(ja_list, "ja") == JA_ALL


@pytest.mark.parametrize("encoding", ["utf-8-sig", "utf-16", "cp932"])
def test_a_list_saved_with_a_bom_as_utf16_or_in_cp932_reads_the_same_words(ja_list, tmp_path, encoding):
    """Windows' Notepad saves a BOM or UTF-16, an older tool Shift_JIS: the first entry is never lost to a BOM, and no
    entry to a legacy encoding."""
    path = _write(tmp_path, "idol.txt", _text(ja_list), encoding=encoding, newline="\r\n")
    assert word_list.read(path, "ja") == JA_ALL


def test_a_line_with_its_reading_after_a_space_or_in_decomposed_kana_reads_as_the_word(tmp_path):
    """A list typed with each word's reading after it (流行 りゅうこう) is cut as a run cuts a term; a file saved with
    decomposed kana (a Mac's が = か + ゛) reads as the composed word the library holds."""
    import unicodedata
    text = "流行 りゅうこう\n" + unicodedata.normalize("NFD", "がんばる") + "\nアイドル-idol\n"
    assert word_list.read(_write(tmp_path, "typed.txt", text), "ja") == {"流行", "がんばる", "アイドル"}


def test_an_empty_list_and_a_list_of_only_comments_hold_no_words(tmp_path):
    assert word_list.read(_write(tmp_path, "empty.txt", ""), "ja") == frozenset()
    only = _write(tmp_path, "notes.txt", "# アイドルの単語\n\n   \n# あとで足す\n")
    assert word_list.read(only, "ja") == frozenset()


def test_a_csv_gives_its_first_column_and_skips_a_header_holding_no_word(tmp_path):
    with_header = _write(tmp_path, "idol.csv", "Word,Reading,Meaning\nアイドル,アイドル,idol\n"
                                               "流行,りゅうこう,\"trend, fashion\"\n\"お伽話\",おとぎばなし,fairy tale\n")
    assert word_list.read(with_header, "ja") == {"アイドル", "流行", "お伽話"}
    without = _write(tmp_path, "plain.csv", "アイドル,アイドル\r\n流行,はやり\r\n", newline="")
    assert word_list.read(without, "ja") == {"アイドル", "流行"}     # its first row is a word: kept


def test_a_csv_skips_empty_rows_before_its_header_and_keeps_a_cell_holding_a_line_end(tmp_path):
    """A spreadsheet's export: an empty row first (`,,`) is no header, so the real header still goes; a quoted cell
    with a line end in it is one cell, never two entries."""
    path = _write(tmp_path, "export.csv", ',,\nWord,Note\n練習,"毎日\n二時間"\n"ステージ",\n')
    assert word_list.read(path, "ja") == {"練習", "ステージ"}


def test_a_chinese_list_reads_in_the_librarys_script(zh_list):
    """Typed in Traditional, read for a library Surasura reads in Simplified (zh_script "s"), so 牛肉麵 is 牛肉面."""
    assert word_list.read(zh_list, "zh") >= {"牛肉麵", "排隊", "老闆"}
    simplified = word_list.read(zh_list, "zh", script="s")
    assert {"牛肉面", "排队", "老板", "宇航员"} <= simplified and "牛肉麵" not in simplified


def test_a_list_over_the_size_cap_is_refused_unread(ja_list, monkeypatch):
    monkeypatch.setattr(word_list, "MAX_BYTES", 16)
    with pytest.raises(ValueError):
        word_list.read(ja_list, "ja")


# --- the file in User Files: one list a language ------------------------------------------------------------------ #
def test_adding_a_list_puts_it_beside_ignorelist_as_this_languages_only(ja_list):
    name, kept = word_list.add(ja_list, "ja")
    assert name == "word_list_ja_idol.txt" and kept == []
    assert word_list.path("ja") == os.path.join(path_utils.get_user_files_path("ja"), name)
    assert word_list.path("zh") is None
    assert word_list.display_name(name, "ja") == "idol"
    assert frequency_lists.listed("ja") == []                  # never read as a frequency list


def test_a_second_list_replaces_the_first_which_goes_to_trash(ja_list, tmp_path):
    word_list.add(ja_list, "ja")
    major = _write(tmp_path, "Major Idol.CSV", "Word\nプロデューサー\n事務所\n")
    name, kept = word_list.add(major, "ja")
    assert name == "word_list_ja_Major Idol.csv"
    assert frequency_lists.listed("ja", word_list.PREFIX, word_list.EXTENSIONS) == [name]
    assert len(kept) == 1 and _trash("ja")[0].startswith("word_list_ja_idol.")
    assert word_list.read(word_list.path("ja"), "ja") == {"プロデューサー", "事務所"}


def test_removing_the_list_moves_it_to_trash(ja_list):
    word_list.add(ja_list, "ja")
    where = word_list.remove("ja")
    assert len(where) == 1 and os.path.isfile(where[0])
    assert word_list.path("ja") is None and _text(where[0]) == _text(ja_list)
    assert word_list.remove("ja") == []                         # nothing left: nothing to move


def test_a_file_of_another_kind_or_too_big_is_refused_and_nothing_changes(ja_list, tmp_path, monkeypatch):
    word_list.add(ja_list, "ja")
    with pytest.raises(ValueError):
        word_list.add(_write(tmp_path, "idol.json", "[]"), "ja")
    monkeypatch.setattr(word_list, "MAX_BYTES", 16)
    with pytest.raises(ValueError):
        word_list.add(_write(tmp_path, "big.txt", "アイドル\n" * 10), "ja")
    assert os.path.basename(word_list.path("ja")) == "word_list_ja_idol.txt" and _trash("ja") == []


def test_an_old_list_that_cant_be_put_away_leaves_the_new_one_as_the_list(ja_list, tmp_path, monkeypatch):
    """The old list open in an editor (Windows refuses the move): the add still succeeds, the new list is the list,
    and the next add puts the old one away. Nothing is deleted."""
    word_list.add(ja_list, "ja")
    real = frequency_lists.remove

    def refused(*args):
        raise PermissionError(13, "in use")
    monkeypatch.setattr(frequency_lists, "remove", refused)
    major = _write(tmp_path, "major.txt", "プロデューサー\n")
    old = word_list.path("ja")
    os.utime(old, (1_000_000_000, 1_000_000_000))               # older than the list just added
    name, kept = word_list.add(major, "ja")
    assert kept == [] and os.path.basename(word_list.path("ja")) == name and os.path.isfile(old)
    monkeypatch.setattr(frequency_lists, "remove", real)
    word_list.add(_write(tmp_path, "major.txt", "プロデューサー\n事務所\n"), "ja")
    assert frequency_lists.listed("ja", word_list.PREFIX, word_list.EXTENSIONS) == [name] and len(_trash("ja")) == 2


def test_adding_the_list_that_is_already_there_changes_nothing(ja_list):
    name, _kept = word_list.add(ja_list, "ja")
    with pytest.raises(shutil.SameFileError):
        word_list.add(word_list.path("ja"), "ja")
    assert _trash("ja") == []


def test_frequency_lists_keep_their_own_names_beside_a_word_list(ja_list, ja_resources_dir):
    """`frequency_lists` by prefix: its own calls (no prefix given) see only the frequency lists, as before."""
    word_list.add(ja_list, "ja")
    frequency_lists.add(os.path.join(ja_resources_dir, "frequency_list_novels.csv"), "ja")
    assert frequency_lists.listed("ja") == ["frequency_list_ja_novels.csv"]
    assert frequency_lists.dest_name("Novel.CSV", "ja") == "frequency_list_ja_Novel.csv"
    assert os.path.basename(word_list.path("ja")) == "word_list_ja_idol.txt"
    with pytest.raises(FileNotFoundError, match="is not one of the ja frequency lists$"):   # the window shows it
        frequency_lists.remove("word_list_ja_idol.txt", "ja")


# --- the library's names -> keys ---------------------------------------------------------------------------------- #
def test_library_keys_hold_every_reading_by_load_librarys_own_names(ja_map):
    keys = anki_match.library_keys(ja_map, "ja")
    assert set(keys["流行"]) == {("流行", "リュウコウ"), ("流行", "ハヤリ")}
    assert keys["引きずる"] == (("引き摺る", "ヒキズル"),) and keys["引き摺る"] == keys["引きずる"]
    assert keys["きらきら"] == keys["キラキラ"] == (("キラキラ", "キラキラ"),)
    assert set(keys) == set(anki_match.load_library(ja_map, "ja"))   # one walk: the two maps never drift


def test_library_keys_of_another_languages_map_or_none_are_empty(ja_map, tmp_path):
    assert anki_match.library_keys(ja_map, "zh") == {}
    assert anki_match.library_keys(str(tmp_path / "library_frequency.json"), "ja") == {}
    assert anki_match.load_library(ja_map, "zh")               # load_library reads it as before (Junban's)


# --- matching ------------------------------------------------------------------------------------------------------ #
def test_match_reaches_every_reading_through_spelling_kana_and_the_typed_for_word(ja_list, ja_map):
    entries = word_list.read(ja_list, "ja")
    names = anki_match.library_keys(ja_map, "ja")
    aliases = word_list.kana_words(entries, "ja")
    assert aliases.get("がんばる") == "頑張る"
    assert word_list.match(entries, names, "ja", aliases) == set().union(*JA_REACHED.values())
    assert ("頑張る", "ガンバル") not in word_list.match(entries, names, "ja")     # no tokenizer's word: typed only


def test_an_entry_only_inside_a_longer_word_is_never_matched(ja_map):
    names = anki_match.library_keys(ja_map, "ja")
    assert word_list.match({"一回"}, names, "ja") == frozenset()


def test_a_chinese_list_matches_in_the_librarys_script(zh_list, zh_map):
    names = anki_match.library_keys(zh_map, "zh")
    found = word_list.match(word_list.read(zh_list, "zh", script="s"), names, "zh")
    assert found == {(w, "") for w in ("夜市", "牛肉面", "排队", "臭豆腐", "珍珠奶茶", "老板", "好吃")}
    asis = word_list.match(word_list.read(zh_list, "zh"), names, "zh")
    assert asis == {(w, "") for w in ("夜市", "臭豆腐", "珍珠奶茶", "好吃")}    # 牛肉麵 is no word of this library


def test_an_empty_list_or_library_matches_nothing(ja_list, ja_map):
    assert word_list.match(frozenset(), anki_match.library_keys(ja_map, "ja"), "ja") == frozenset()
    assert word_list.match(word_list.read(ja_list, "ja"), {}, "ja") == frozenset()


# --- the coverage line --------------------------------------------------------------------------------------------- #
def _known(lemmas=(), keys=()):
    return lambda key: key in keys or key[0] in lemmas


def test_coverage_puts_each_entry_in_one_of_four_cells(ja_list, ja_map):
    entries = word_list.read(ja_list, "ja")
    names = anki_match.library_keys(ja_map, "ja")
    # 可愛い is known and so in no library map (a run's map holds the words the learner didn't know)
    got = word_list.coverage(entries, names, _known({"練習", "夢", "可愛い"}), "ja", word_list.kana_words(entries, "ja"))
    assert set(got.known) == {"練習", "夢", "可愛い"}
    assert set(got.learn) == set(JA_REACHED) - {"練習", "夢"}
    assert got.inside == (("一回", "一回戦"),)
    assert got.missing == ("宇宙飛行士",)
    assert sum(map(len, got)) == len(entries)


def test_a_spelling_is_to_learn_while_one_of_its_readings_is_not_known(ja_map):
    names = anki_match.library_keys(ja_map, "ja")
    one = word_list.coverage({"流行"}, names, _known(keys={("流行", "ハヤリ")}), "ja")
    assert one.learn == ("流行",)
    both = word_list.coverage({"流行"}, names, _known(keys={("流行", "ハヤリ"), ("流行", "リュウコウ")}), "ja")
    assert both.known == ("流行",)


def test_coverage_with_every_entry_known_or_every_entry_missing(ja_list, ja_map):
    entries = word_list.read(ja_list, "ja")
    names = anki_match.library_keys(ja_map, "ja")
    everything = word_list.coverage(entries, names, lambda key: True, "ja")
    assert set(everything.known) == entries and not (everything.learn or everything.inside or everything.missing)
    nothing = word_list.coverage(entries, {}, lambda key: False, "ja")
    assert set(nothing.missing) == entries
    assert word_list.coverage(frozenset(), names, lambda key: False, "ja") == ((), (), (), ())


def test_coverage_in_chinese(zh_list, zh_map):
    names = anki_match.library_keys(zh_map, "zh")
    got = word_list.coverage(word_list.read(zh_list, "zh", script="s"), names, _known({"好吃"}), "zh")
    assert got.known == ("好吃",) and got.inside == (("一起", "一起来"),) and got.missing == ("宇航员",)
    assert len(got.learn) == 6


def test_the_longer_word_search_agrees_with_a_scan_of_every_name(ja_map, zh_map, ja_list, zh_list):
    """The binary search over the sorted names against the obvious scan, on every entry and on each name's every
    prefix (the cases a wrong bound would miss: a name equal to the entry, the last name, none)."""
    for path, lang in ((ja_map, "ja"), (zh_map, "zh")):
        names = anki_match.library_keys(path, lang)
        ordered = sorted(names)
        probes = set(word_list.read(ja_list if lang == "ja" else zh_list, lang, "s" if lang == "zh" else "asis"))
        probes |= {name[:cut] for name in names for cut in range(1, len(name) + 1)} | {"ん", "龘"}
        for probe in probes:
            slow = min((n for n in names if n.startswith(probe) and n != probe), default=None)
            assert word_list._longer(probe, ordered) == slow, probe


# --- the language's keys, kept until a file changes ---------------------------------------------------------------- #
@pytest.fixture
def results_map():
    def put(src):
        dest = word_list.library_path()
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        shutil.copyfile(src, dest)
        return dest
    word_list._KEPT.clear()
    yield put
    word_list._KEPT.clear()


def test_keys_read_the_map_once_until_the_list_or_the_map_changes(ja_list, ja_map, results_map, monkeypatch):
    reads = []
    real = anki_match.library_keys
    monkeypatch.setattr(anki_match, "library_keys", lambda *a: reads.append(a) or real(*a))
    assert word_list.keys("ja") == frozenset() and reads == []      # no list: nothing read
    word_list.add(ja_list, "ja")
    results_map(ja_map)
    first = word_list.keys("ja")
    assert first == set().union(*JA_REACHED.values())
    assert word_list.keys("ja") is first and len(reads) == 1        # the same files: kept
    listed = word_list.path("ja")
    with open(listed, "a", encoding="utf-8") as f:
        f.write("事務所\n")
    os.utime(listed, ns=(os.stat(listed).st_atime_ns, os.stat(listed).st_mtime_ns + 10**9))
    assert ("事務所", "ジムショ") in word_list.keys("ja") and len(reads) == 2


def test_keys_of_a_language_whose_map_is_another_languages_are_empty(zh_list, ja_map, results_map):
    word_list.add(zh_list, "zh")
    results_map(ja_map)                                         # results/ holds the Japanese run
    assert word_list.keys("zh", settings={"zh_script": "s"}) == frozenset()


def test_chinese_keys_follow_the_script_setting(zh_list, zh_map, results_map):
    word_list.add(zh_list, "zh")
    results_map(zh_map)
    assert len(word_list.keys("zh", settings={"zh_script": "s"})) == 7
    assert len(word_list.keys("zh", settings={"zh_script": "asis"})) == 4   # another script: worked out again


def test_a_map_that_couldnt_be_opened_is_asked_again_but_another_languages_is_read_once(
        ja_list, zh_list, ja_map, results_map, monkeypatch):
    """A virus scan holding results/library_frequency.json for a moment reads as no words: never kept until the next
    Generate. Another language's map is also no words, but a real answer: read once, not at every pick."""
    word_list.add(ja_list, "ja")
    word_list.add(zh_list, "zh")
    results_map(ja_map)
    reads = []
    real = anki_match.library_keys
    held = {"on": True}

    def library_keys(path, language):
        reads.append(language)
        return {} if held["on"] else real(path, language)
    monkeypatch.setattr(anki_match, "library_keys", library_keys)
    monkeypatch.setattr(word_list, "_opens", lambda file: not held["on"])
    assert word_list.keys("ja") == frozenset()
    held["on"] = False
    assert word_list.keys("ja") == set().union(*JA_REACHED.values()) and reads == ["ja", "ja"]
    assert word_list.keys("zh", settings={}) == frozenset() and word_list.keys("zh", settings={}) == frozenset()
    assert reads == ["ja", "ja", "zh"]
