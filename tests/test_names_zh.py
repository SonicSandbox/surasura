"""Chinese names (app/names.py § Chinese, analyzer.chinese_cut; Settings -> Language & Parsing).

jieba's dictionary cuts a name it lacks into single characters that then count as words (莫雷蒂 holds 雷 'thunder'),
and a show's own terms too (魔药 is 魔 'demon' + 药 'medicine'). Three rules keep them whole:

- the address-term cue: a run of 2+ single characters right before 先生 / 小姐 / 女士 / 太太 / 夫人 is one name
  (阿兹克先生), less the pronoun, preposition, conjunction, particle and modal characters and 是 off its left;
- a show's own names and terms (logic.names_zh_terms, on by default): a run of single characters the library keeps
  using together is one word — a table the token store computes after indexing, applied to its cached tokens and to
  live text alike, never a spelling jieba's dictionary or CC-CEDICT holds;
- Ignore names (logic.ignore_names, off by default) reads Chinese: a person-tagged or unknown word of 2+ characters
  that CC-CEDICT lists as no common word (克莱恩, 班森, 阿兹克 — never 谢谢, 小姐 or 愚者).

Made-up sentences throughout; the names are common transliterations (莫雷蒂 Moretti, 凡森特 Vincent) or made up.
"""
import json
import os
import pathlib
from collections import Counter

import pytest

from app import analyzer, names, settings_manager
from app import token_index as ti

# A made-up show in three files (nested folders, one CRLF): 莫雷蒂 four times and the term 魔药 three, each cut into
# single characters by jieba; 克莱恩 and 班森, names jieba keeps whole; 阿兹克 once, before 先生 (the cue's).
EPISODES = {
    "show/season 1/ep1.txt": "莫雷蒂今天来了。\n我看见莫雷蒂。\n克莱恩和班森去买面包。\n他喝了一瓶魔药。\n",
    "show/season 1/ep2.txt": "莫雷蒂在家里看书。\n魔药的味道很苦。\n谢谢阿兹克先生。\n",
    "show/season 2/ep3.txt": "莫雷蒂和朋友一起去教堂。\r\n这瓶魔药很贵。\r\n今天雷声很大。\r\n",
}


@pytest.fixture(autouse=True)
def _fresh_tables():
    """Each test reads its own tables: none from another test's store or pin."""
    names.forget_library_tables()
    yield
    names.forget_library_tables()


def _cut(text):
    return analyzer.chinese_cut(text)


def _words(tokenizer, text):
    return [[t[2] for t in tokens] for _s, tokens in tokenizer.tokenize_sentences(text)]


def _write(folder, files):
    paths = []
    for name, text in files.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))      # as written: the CRLF file keeps its CRLF
        paths.append(str(path))
    return paths


def _store(tmp_path, files=EPISODES):
    """The show indexed into a Chinese token store of its own, as the indexer and Generate index one."""
    paths = _write(tmp_path / "lib", files)
    store = ti.open_store("zh", path=str(tmp_path / "zh.db"))
    store.reconcile(paths, ti.make_tokenizer("zh"), build_signature=ti.build_signature("zh"))
    return store, paths


def _raw(store, path):
    """A file's cached sentences as the store keeps them: as it reads alone, no table applied."""
    return store._stored(*store.conn.execute("SELECT texts, ids FROM files WHERE path=?", (ti._norm(path),)).fetchone())


def _surfaces(sentences):
    return [[t[2] for t in tokens] for _s, tokens in sentences]


def _settings(**logic):
    settings = settings_manager.load_settings()
    return dict(settings, logic=dict(settings["logic"], **logic))


def _save(**logic):
    """A switch as the Settings page saves it: settings.json's logic block, in the test's own sandbox."""
    settings_manager.save_settings(_settings(**logic))


# --- the address-term cue ------------------------------------------------------------------------------------------ #
@pytest.mark.parametrize("text, cut, why", [
    ("谢谢阿兹克先生。", ["谢谢", "阿兹克", "先生", "。"], "a name cut into single characters before 先生 is one"),
    ("是凡森特先生吗？", ["是", "凡森特", "先生", "吗", "？"], "the copula 是 comes off the run's left"),
    ("谢谢凯茜女士。", ["谢谢", "凯茜", "女士", "。"], "女士 is an address term too"),
    ("谢谢兹克先生。", ["谢谢", "兹克", "先生", "。"], "a name of two characters; 兹 (rg) never comes off its left"),
    ("我见过凯茜太太。", ["我", "见", "过", "凯茜", "太太", "。"], "the name starts after the run's last grammar character"),
    ("正义小姐来了。", ["正义", "小姐", "来", "了", "。"], "a whole word before one stays the word (per-use names: not built)"),
    ("王先生好。", ["王先生", "好", "。"], "a word jieba's dictionary holds with its address term stays as cut"),
    ("我们三个先生走了。", ["我们", "三", "个", "先生", "走", "了", "。"], "a number and a measure word are no name"),
    ("我和你他先生", ["我", "和", "你", "他", "先生"], "a run of nothing but pronouns and a conjunction trims to nothing"),
])
def test_the_address_term_cue(text, cut, why):
    assert _cut(text) == cut, why


def test_a_cut_without_an_address_term_is_handed_back_untouched():
    """Only a cut holding an address term is looked at: any other comes back as it went in, the same list."""
    pieces = ["莫", "雷", "蒂", "来", "了"]
    assert analyzer._address_names(pieces) is pieces
    assert analyzer._address_names([]) == []


# --- what a run may hold -------------------------------------------------------------------------------------------- #
@pytest.mark.parametrize("piece, ok, why", [
    ("莫", True, "an adverb's character starts names (莫雷蒂)"),
    ("魔", True, "a noun's character"),
    ("兹", True, "jieba's rg — a classical pronoun morpheme — is written in names (阿兹克), never beside one"),
    ("是", False, "the copula"),
    ("我", False, "a pronoun"),
    ("和", False, "a conjunction"),
    ("在", False, "a preposition"),
    ("的", False, "a particle"),
    ("吗", False, "a modal particle"),
    ("哎", False, "an interjection"),
    ("三", False, "a number"),
    ("3", False, "no Chinese character"),
    ("莫雷", False, "two characters: no single piece"),
])
def test_what_may_stand_in_a_run(piece, ok, why):
    assert analyzer._zh_run_piece(piece) is ok, why


def test_the_index_records_each_run_and_its_characters_uses():
    """The token store's tokenizer records every run of 2+ single characters (its sentence, its counted tokens, its
    spelling) and each run character's uses; a run breaks at 和, and 兹 stays inside 阿兹克."""
    record = names.Record()
    tok = analyzer.ChineseTokenizer(library=False)
    sentences = list(tok.tokenize_sentences("莫雷蒂和阿兹克一起去。\n今天雷声很大。\n", names=record))
    assert len(sentences) == 2
    data = record.data()
    runs = [(span[3], span[4], span[6]) for span in data["s"] if span[0] == 0]
    assert runs == [(0, 3, "莫雷蒂"), (4, 7, "阿兹克")]
    assert data["q"]["雷"] == 1, "雷 in the word 雷声 is no run character's use"
    assert data["q"]["兹"] == 1 and "和" not in data["q"]


def test_the_index_records_each_name_the_cue_joined_as_its_run():
    """A name the address cue joins (谢谢阿兹克先生) reaches the index as one piece, no run of single characters: it is
    recorded apart ("c") with its characters' uses, so the table can learn it; a whole word before 先生 (王 alone) and
    a text with no address term record none — and a Japanese record never carries the key (its data unchanged)."""
    cued = set()
    assert analyzer.chinese_cut("谢谢阿兹克先生", cued) == ["谢谢", "阿兹克", "先生"] and cued == {1}
    record = names.Record()
    tok = analyzer.ChineseTokenizer(library=False)
    list(tok.tokenize_sentences("谢谢阿兹克先生。\n阿兹克先生在家。\n是凡森特先生吗？\n王先生来了。\n", names=record))
    data = record.data()
    assert data["c"] == {"阿兹克": 2, "凡森特": 1}
    assert not [span for span in data["s"] if span[6] in ("阿兹克", "凡森特")], "never a run span: nothing to join"
    assert data["q"]["阿"] == 2 and data["q"]["特"] == 1 and "王" not in data["q"]
    plain = names.Record()
    list(tok.tokenize_sentences("莫雷蒂和阿兹克一起去。\n", names=plain))
    assert "c" not in plain.data()
    assert "c" not in names.Record().data()



def test_the_index_records_the_lines_each_run_is_said_in():
    """Each run keeps the lines it was said in ("l": song_lines.line_key, the line however it is punctuated or spaced):
    莫雷蒂 said in two lines, one of them twice (the second time spaced and punctuated otherwise), is two lines; a
    record with no run has no "l", and a Japanese record never carries it (ZH-CUT-2)."""
    from app import song_lines
    record = names.Record()
    tok = analyzer.ChineseTokenizer(library=False)
    list(tok.tokenize_sentences("莫雷蒂今天来了。\n莫雷蒂 今天来了！\n我看见莫雷蒂。\n", names=record))
    lines = record.data()["l"]
    assert sorted(lines["莫雷蒂"]) == sorted({song_lines.line_key("莫雷蒂今天来了"), song_lines.line_key("我看见莫雷蒂")})
    json.dumps(record.data())       # what the store keeps: plain JSON
    plain = names.Record()
    list(tok.tokenize_sentences("我们今天去学校。\n", names=plain))
    assert "l" not in plain.data()
    japanese = names.Record()
    japanese.read_line([])
    assert "l" not in japanese.data()


def test_a_run_keeps_no_more_lines_than_the_table_asks():
    """A run said in five different lines keeps FLOOR of them (3): a spelling with FLOOR lines already passes the
    table's count, so more would only grow every file's record in the store (ZH-CUT-2's review)."""
    record = names.Record()
    tok = analyzer.ChineseTokenizer(library=False)
    text = "莫雷蒂今天来了。\n我看见莫雷蒂。\n莫雷蒂在哪里？\n莫雷蒂走了。\n谢谢莫雷蒂。\n"
    list(tok.tokenize_sentences(text, names=record))
    assert len(record.data()["l"]["莫雷蒂"]) == names.FLOOR == 3

# --- the library's table -------------------------------------------------------------------------------------------- #
def _record(*runs, q=None, auto=False):
    """One file's record as the index writes it: each run (a spelling) once, and each character's run uses."""
    spans = [[0, 0, len(run), 0, len(run), "w", run, 0, "c" * len(run)] for run in runs]
    data = {"s": spans, "q": Counter(q if q is not None else "".join(runs))}
    if auto:
        data["a"] = 1
    return data


def test_a_run_used_together_three_times_joins_and_two_is_too_few():
    """莫雷蒂 three times, its characters never alone: stickiness 1, FLOOR met. 凡森特 twice: below FLOOR."""
    tables = names.zh_tables([_record("莫雷蒂", "凡森特"), _record("莫雷蒂", "凡森特"), _record("莫雷蒂")])
    assert tables["w"] == {"莫雷蒂": [1.0, "莫雷蒂", "", "莫雷蒂"]}
    assert tables["lang"] == "zh"
    assert tables["stamp"] == names.stamp_of({"w": tables["w"], "lang": "zh"})



def _lined(run, *keys):
    """One file's record with `run` said once in each of the lines `keys` (its "l")."""
    data = _record(*([run] * len(keys)))
    data["l"] = {run: sorted(set(keys))}
    return data


def test_a_line_said_again_and_again_teaches_the_table_nothing():
    """A part joins only from FLOOR distinct lines (ZH-CUT-2; the names-zh-1 register's For the lead 8): 好痛 in one
    line said in 100 files (a bench's or a show's recap line) is one context, no name; 莫雷蒂 in three lines joins, as
    does a record written before lines were kept (no "l": each use a line, as before)."""
    tables = names.zh_tables([_lined("好痛", 7) for _ in range(100)] + [_lined("莫雷蒂", 1, 2), _lined("莫雷蒂", 3)])
    assert set(tables["w"]) == {"莫雷蒂"}
    assert set(names.zh_tables([_record("好痛")] * 3)["w"]) == {"好痛"}, "no lines kept: every use counts as one"
    # Two lines are too few, even said often; a part held from the last table goes as well when it has too few.
    two = [_lined("带伞", 1, 2)] * 5
    assert names.zh_tables(two)["w"] == {}
    assert names.zh_tables(two, previous={"w": {"带伞": [1.0, "带伞", "", "带伞"]}})["w"] == {}

def test_stickiness_and_the_flip_guard():
    """凡森特 three times, but each of its characters used six times in runs (a share of 3/6 = 0.5): below STICKY, so
    it doesn't join — unless the last table held it, which keeps it down to KEEP (0.5)."""
    records = [_record("凡森特", q="凡森特" * 2)] * 3
    assert "凡森特" not in names.zh_tables(records)["w"]
    previous = {"w": {"凡森特": [0.8, "凡森特", "", "凡森特"]}}
    assert names.zh_tables(records, previous)["w"]["凡森特"][0] == 0.5
    sparser = [_record("凡森特", q="凡森特" * 3)] * 3          # 3/9: below KEEP too
    assert "凡森特" not in names.zh_tables(sparser, previous)["w"]


def test_a_part_nearly_always_inside_a_longer_one_is_left_to_it():
    """阿兹 is used every time 阿兹克 is: the longer one holds it, so only 阿兹克 joins (and 兹克 the same). A longer
    run used once (叫阿兹克: 叫 a verb used everywhere) is below FLOOR and leaves 阿兹克 alone."""
    tables = names.zh_tables([_record("阿兹克")] * 3 + [_record("叫阿兹克", q="叫阿兹克" + "叫" * 9)])
    assert set(tables["w"]) == {"阿兹克"}


def test_a_dictionary_word_never_joins_this_way():
    """A spelling jieba's dictionary holds is never the library's own, however sticky: 很大 (jieba's, not
    CC-CEDICT's), 面包 (both)."""
    tables = names.zh_tables([_record("很大", "面包", "莫雷蒂")] * 3)
    assert set(tables["w"]) == {"莫雷蒂"}


def test_auto_captions_count_toward_nothing_and_no_records_is_an_empty_table():
    assert names.zh_tables([_record("莫雷蒂", auto=True)] * 5)["w"] == {}
    empty = names.zh_tables([])
    assert empty["w"] == {} and empty["lang"] == "zh"


def _cued(name, times, q=None):
    """One file's record holding a name the address cue joined `times` times, as the index writes it."""
    return {"s": [], "q": Counter(q if q is not None else name * times), "c": {name: times}}


def test_a_name_met_only_before_an_address_term_joins_and_is_a_person():
    """阿兹克 met only as 阿兹克先生, three times over two files: the table learns it as it would the run (its parts
    阿兹 / 兹克 left to it) and lists it a person's ("p"); twice is below FLOOR; the term 魔药 is in no "p"; a file of
    auto-generated captions teaches nothing."""
    tables = names.zh_tables([_cued("阿兹克", 2), _cued("阿兹克", 1), _record("魔药")] + [_record("魔药")] * 2)
    assert set(tables["w"]) == {"阿兹克", "魔药"} and tables["p"] == ["阿兹克"]
    assert tables["stamp"] == names.stamp_of({k: v for k, v in tables.items() if k != "stamp"})
    below = names.zh_tables([_cued("阿兹克", 2)])
    assert "阿兹克" not in below["w"] and "p" not in below, "a cue name that doesn't join is listed nowhere"
    assert "p" not in names.zh_tables([_record("魔药")] * 3)
    assert names.zh_tables([dict(_cued("阿兹克", 3), a=1)])["w"] == {}


def test_a_name_the_cue_joins_and_runs_both_count_toward_one_stickiness():
    """凡森特 once in a run and twice before 先生: three uses, each character's uses three — it joins; with its
    characters used nine times in runs (3/9) it doesn't, cue or not."""
    tables = names.zh_tables([_record("凡森特"), _cued("凡森特", 2)])
    assert set(tables["w"]) == {"凡森特"} and tables["p"] == ["凡森特"]
    assert names.zh_tables([_record("凡森特", q="凡森特" * 7), _cued("凡森特", 2)])["w"] == {}


# --- joining live text ---------------------------------------------------------------------------------------------- #
TABLE = {"莫雷蒂": [1.0, "莫雷蒂", "", "莫雷蒂"], "阿兹克": [1.0, "阿兹克", "", "阿兹克"],
         "魔药": [1.0, "魔药", "", "魔药"]}


def _join(text, table=TABLE, starts=None):
    pieces = analyzer.chinese_cut(text)
    return names.join_zh(pieces, "".join(pieces), table, starts)


def test_join_takes_the_tables_part_inside_a_longer_run():
    """A run holds the words around a name (叫 + 阿 / 兹 / 克): the part the table holds joins, the rest stays."""
    assert _join("他叫阿兹克。") == ["他", "叫", "阿兹克", "。"]


def test_join_takes_the_longest_part_the_table_holds():
    """阿兹 and 阿兹克 both in a table (a library that grew): the longest from the left joins."""
    table = {"阿兹": [1.0, "阿兹", "", "阿兹"], "阿兹克": [1.0, "阿兹克", "", "阿兹克"]}
    assert _join("他叫阿兹克。", table) == ["他", "叫", "阿兹克", "。"]
    assert names._inside("叫阿兹克阿兹", 0, 6, table) == [(1, 4), (4, 6)]
    assert names._inside("阿兹克莱", 0, 4, {"阿兹克": 0, "克莱": 0}) == [(0, 3)], "parts never overlap"


def test_join_two_runs_in_one_sentence_and_a_term():
    assert _join("莫雷蒂和阿兹克喝了魔药。") == ["莫雷蒂", "和", "阿兹克", "喝", "了", "魔药", "。"]


def test_join_with_an_empty_table_or_no_start_in_the_line_changes_nothing():
    assert _join("莫雷蒂来了。", table={}) == ["莫", "雷", "蒂", "来", "了", "。"]
    starts = names.zh_starts({"w": TABLE})
    pieces = analyzer.chinese_cut("今天下雨了。")
    assert names.join_zh(pieces, "".join(pieces), TABLE, starts) is pieces, "no table spelling starts in the line"
    assert names.zh_starts(None) is None and names.zh_starts({"w": {}}) is None


def test_live_text_joins_while_the_switch_is_on(monkeypatch):
    """The tokenizer every live caller reads (known words, Junban, the card matcher) joins with the library's table
    while logic.names_zh_terms is on; off, and for the token store's own tokenizer, the characters stay apart."""
    names.use_library_tables({"w": TABLE, "lang": "zh", "stamp": "t"}, pin=True, language="zh")
    text = "莫雷蒂喝了魔药。"
    monkeypatch.setitem(analyzer.LOGIC, "names_zh_terms", True)
    assert _words(analyzer.ChineseTokenizer(), text) == [["莫雷蒂", "喝", "了", "魔药"]]
    assert _words(analyzer.ChineseTokenizer(library=False), text) == [["莫", "雷", "蒂", "喝", "了", "魔", "药"]]
    monkeypatch.setitem(analyzer.LOGIC, "names_zh_terms", False)
    assert _words(analyzer.ChineseTokenizer(), text) == [["莫", "雷", "蒂", "喝", "了", "魔", "药"]]


def test_a_japanese_text_never_reads_the_chinese_table(ja_resources_dir, monkeypatch):
    """The Chinese table is the Chinese text's alone: a Japanese file reads the same with one pinned and the switch
    on as with none, token for token."""
    path = next(p for p in sorted(pathlib.Path(ja_resources_dir).glob("*.txt")) if p.stat().st_size > 200)
    text = path.read_text(encoding="utf-8")
    analyzer.SANITIZE_JA = True
    tok = analyzer.JapaneseTokenizer()
    names.use_library_tables(None, pin=True)
    names.use_library_tables(None, pin=True, language="zh")
    before = list(tok.tokenize_sentences(text))
    names.use_library_tables({"w": {"日本": [1.0, "日本", "", "日本"]}, "lang": "zh", "stamp": "t"}, pin=True,
                             language="zh")
    monkeypatch.setitem(analyzer.LOGIC, "names_zh_terms", True)
    assert before and list(tok.tokenize_sentences(text)) == before


# --- Ignore names: which words are names ---------------------------------------------------------------------------- #
@pytest.mark.parametrize("lemma, why", [
    ("克莱恩", "a name jieba keeps whole, no common word"),
    ("班森", "likewise"),
    ("阿兹克", "a name the address term showed, though it ends in 克 (tagged a numeral, 'gram')"),
    ("李明", "a name jieba's model would guess: a surname and no word"),
    ("刘备", "a person jieba's dictionary tags nrfg (CC-CEDICT's proper noun only)"),
    ("慈禧", "a person jieba's dictionary tags nrt"),
])
def test_what_is_a_name(lemma, why):
    assert names.zh_name_words([lemma]) == [lemma], why


@pytest.mark.parametrize("lemma, why", [
    ("谢谢", "tagged a name by jieba, but CC-CEDICT's common word"),
    ("小姐", "likewise"),
    ("愚者", "a common word ('fool') a show uses as a name: hidden everywhere if ignored"),
    ("北京", "a place"),
    ("老师", "a common word"),
    ("李明了", "a grammar character last: a phrase, not a name"),
    ("班森吗", "a question particle last, after a name no dictionary holds: a phrase"),
    ("李", "one character, even one jieba tags a person (a surname alone)"),
    ("ABC", "no Chinese"),
])
def test_what_is_not_a_name(lemma, why):
    assert names.zh_name_words([lemma]) == [], why


def test_without_cc_cedict_nothing_joins_and_nothing_is_ignored(monkeypatch):
    """CC-CEDICT can't be read (a damaged install): no spelling can be shown to be no word, so the table joins none
    and Ignore names hides none — never every word jieba tags a name (谢谢, 小姐)."""
    monkeypatch.setattr(names, "cedict_kinds", lambda spellings: None)
    assert names.zh_tables([_record("莫雷蒂")] * 3)["w"] == {}
    assert names.zh_name_words(["谢谢", "小姐", "克莱恩"]) == []


def test_a_spelling_the_library_joins_is_never_ignored_and_none_is_none():
    """魔药 is the show's term, as often a term as a person: never a name to ignore."""
    assert names.zh_name_words(["魔药", "克莱恩"], {"w": TABLE}) == ["克莱恩"]
    assert names.zh_name_words([]) == []


def test_a_spelling_the_library_joins_is_ignored_when_the_cue_named_it_a_person():
    """阿兹克 is in the table and in its people ("p": the address cue joined it), so Ignore names hides it; 魔药 and
    莫雷蒂, table spellings no cue named, stay counted."""
    tables = {"w": TABLE, "p": ["阿兹克"]}
    assert names.zh_name_words(["魔药", "莫雷蒂", "阿兹克", "克莱恩"], tables) == ["克莱恩", "阿兹克"]


# --- the token store ------------------------------------------------------------------------------------------------ #
def test_the_store_keeps_the_shows_table_and_its_names(tmp_path):
    """After indexing, the store holds the show's table (莫雷蒂, 魔药) and the names Ignore names hides — the people
    (克莱恩, 班森, 阿兹克), never the table's spellings."""
    store, _paths = _store(tmp_path)
    try:
        tables = store.names_tables()
        assert {"莫雷蒂", "魔药"} <= set(tables["w"]) and tables["lang"] == "zh"
        words = json.loads(store.get_meta("names_words"))
        assert {"克莱恩", "班森", "阿兹克"} <= set(words) and not {"莫雷蒂", "魔药"} & set(words)
    finally:
        store.close()



def test_the_store_never_learns_a_line_repeated_across_files(tmp_path):
    """The show plus a line said again in four more files (记得带伞 from the test library's repeated-lines file): the
    store's table holds the show's 莫雷蒂 and 魔药 (each said in 3+ lines) and never 带伞 (one line, four times)."""
    files = dict(EPISODES)
    for n in range(4):
        files[f"show/season 2/recap{n}.txt"] = "记得带伞，听说会下雨。\n"
    store, _paths = _store(tmp_path, files)
    try:
        tables = store.names_tables()
        assert {"莫雷蒂", "魔药"} <= set(tables["w"]) and "带伞" not in tables["w"]
    finally:
        store.close()

def test_a_name_the_library_meets_before_an_address_term_joins_everywhere(tmp_path, monkeypatch):
    """阿兹克 three times before 先生 and once alone (阿兹克喝了药): the store's table learns it from the cue's joins,
    so the cached line without 先生 reads it as one word too, and Ignore names may hide it (a person: "p")."""
    files = {"show/ep1.txt": "谢谢阿兹克先生。\n阿兹克先生在家。\n", "show/ep2.txt": "是阿兹克先生吗？\n阿兹克喝了药。\n"}
    store, paths = _store(tmp_path, files)
    try:
        tables = store.names_tables()
        assert "阿兹克" in tables["w"] and tables["p"] == ["阿兹克"]
        assert "阿兹克" in json.loads(store.get_meta("names_words"))
        monkeypatch.setitem(analyzer.LOGIC, "names_zh_terms", True)
        assert ["阿兹克", "喝", "了", "药"] in _surfaces(store.file_tokens(paths[1]))
    finally:
        store.close()


def test_the_cached_tokens_join_with_the_switch_on_and_stay_apart_off(tmp_path, monkeypatch):
    """The cache keeps each file as it reads alone; the table is applied as it is read — so flipping the switch needs
    no re-index — and live text reads the same."""
    store, paths = _store(tmp_path)
    try:
        monkeypatch.setitem(analyzer.LOGIC, "names_zh_terms", True)
        joined = _surfaces(store.file_tokens(paths[0]))
        assert joined[0][:1] == ["莫雷蒂"] and "魔药" in joined[3]
        raw = _surfaces(_raw(store, paths[0]))
        assert raw[0][:3] == ["莫", "雷", "蒂"], "the cache itself holds the characters"
        tables = store.names_tables()
        monkeypatch.setitem(analyzer.LOGIC, "names_zh_terms", False)
        assert _surfaces(store.file_tokens(paths[0])) == raw
    finally:
        store.close()
    monkeypatch.setitem(analyzer.LOGIC, "names_zh_terms", True)
    names.use_library_tables(tables, pin=True, language="zh")
    assert _words(analyzer.ChineseTokenizer(), EPISODES["show/season 1/ep1.txt"]) == joined


def test_the_rarity_adjustment_equals_a_recount(tmp_path, monkeypatch):
    """The Rarity slider's totals take the table's joins from the stored adjustment: it equals counting every file's
    joined tokens afresh against its tokens as read alone — and is nothing with the switch off."""
    store, paths = _store(tmp_path)
    try:
        monkeypatch.setitem(analyzer.LOGIC, "names_zh_terms", True)
        delta, total = Counter(), 0
        for path in paths:
            for sentences, sign in ((store.file_tokens(path), 1), (_raw(store, path), -1)):
                for _s, tokens in sentences:
                    for lemma, reading, surface, *_rest in tokens:
                        if analyzer.has_target_language(lemma, "zh") or analyzer.has_target_language(surface, "zh"):
                            delta[(lemma, reading)] += sign
                            total += sign
        adjust, stored_total = store._names_adjustment()
        assert {k: n for k, n in adjust.items() if n} == {k: n for k, n in delta.items() if n}
        assert stored_total == total and delta[("莫雷蒂", "")] == 4 and delta[("雷", "")] == -4
        monkeypatch.setitem(analyzer.LOGIC, "names_zh_terms", False)
        assert store._names_adjustment() == ({}, 0)
    finally:
        store.close()


def test_the_known_words_key_moves_with_the_table(tmp_path):
    """A known word reads with the table while the switch is on, so the known-words cache is keyed by its stamp."""
    store, _paths = _store(tmp_path)
    try:
        stamp = store.names_tables()["stamp"]
        reading = f"|reading={ti.KNOWN_READING}"     # (how a known term reads beyond the table: KNOWN-COUNT)
        assert store.known_suffix(_settings(names_zh_terms=True)) == f"{reading}|names=1:{stamp}"
        assert store.known_suffix(_settings(names_zh_terms=False)) == reading
    finally:
        store.close()


def test_ignore_names_hands_out_the_chinese_names_only_when_on(tmp_path):
    """The reader every ignore set calls (token_index.ignored_names) gives the Chinese library's names with Ignore
    names on, none off (the default) — and the store keeps them either way: flipping it needs no re-index."""
    ti.reconcile_language("zh", _write(tmp_path / "data" / "zh" / "HighPriority", EPISODES))
    assert settings_manager.DEFAULT_SETTINGS["logic"]["ignore_names"] is False
    assert ti.ignored_names("zh") == []
    _save(ignore_names=True)
    assert {"克莱恩", "班森", "阿兹克"} <= set(ti.ignored_names("zh"))
    assert ti.ignored_names("ja") == [], "no Japanese library indexed"
    _save(ignore_names=False)
    assert ti.ignored_names("zh") == []


def test_a_chinese_library_with_no_runs_has_an_empty_table(tmp_path):
    store, _paths = _store(tmp_path, {"a.txt": "我们今天去北京。\n", "empty.txt": ""})
    try:
        assert store.names_tables()["w"] == {}
        assert json.loads(store.get_meta("names_words")) == []
    finally:
        store.close()


# --- the run's signature -------------------------------------------------------------------------------------------- #
def test_the_switches_move_the_chinese_run_signature_and_never_the_japanese_one():
    """names_zh_terms changes what a Chinese run counts and nothing of a Japanese one; ignore_names now changes both."""
    on, off = _settings(names_zh_terms=True), _settings(names_zh_terms=False)
    assert analyzer.settings_signature(on, "ja") == analyzer.settings_signature(off, "ja")
    assert analyzer.settings_signature(on, "zh") != analyzer.settings_signature(off, "zh")
    for language in ("ja", "zh"):
        assert (analyzer.settings_signature(_settings(ignore_names=True), language)
                != analyzer.settings_signature(_settings(ignore_names=False), language)), language
    assert settings_manager.DEFAULT_SETTINGS["logic"]["names_zh_terms"] is True


# --- NAMES-ZH-1 15a (Sonic 2026-12-05, both fixes taken): no count, no verbs and adverbs alone ---------------------- #
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LU_XUN = ["samples/zh/HighPriority/孔乙己（鲁迅）.txt", "samples/zh/HighPriority/从百草园到三味书屋（鲁迅）.txt",
          "samples/zh/LowPriority/故乡（鲁迅）.txt", "samples/zh/LowPriority/风筝（鲁迅）.txt",
          "tests/Test Resources/zh/chinese_text_1.txt", "tests/Test Resources/zh/night_market.srt"]
FAKES = {"个钱", "碗酒", "还欠", "有念", "都如"}


def test_a_measure_word_after_a_number_stands_in_no_run():
    """孔乙己's 还欠十九个钱 / 温一碗酒: 个 after 十九 and 碗 after 一 count, so neither starts a run (个钱, 碗酒 were
    learned as names) — as a Japanese name never starts right after a number (NAMES-KANJI)."""
    record = names.Record()
    tok = analyzer.ChineseTokenizer(library=False)
    list(tok.tokenize_sentences("孔乙己还欠十九个钱。\n温一碗酒，要一碟茴香豆。\n这个钱是你的。\n", names=record))
    runs = {span[6] for span in record.data().get("s", ())}
    assert not any(run.startswith(("个", "碗")) for run in runs), runs
    assert {"个", "碗"}.isdisjoint(record.data()["q"]), "a counting measure word is no run character's use"


def test_a_table_spelling_after_a_count_is_not_joined_live():
    """Live text (join_zh): a table that holds 个钱 still never joins it right after a number."""
    pieces = _cut("还欠十九个钱。")
    assert names.join_zh(pieces, "还欠十九个钱。", {"个钱": [1.0, "个钱", "", "个钱"]}) == pieces
    assert names.join_zh(["个", "钱"], "个钱", {"个钱": [1.0, "个钱", "", "个钱"]}) == ["个钱"], \
        "first in its line (nothing before it): no count, so it joins as before"


def test_a_spelling_made_only_of_verbs_and_adverbs_never_joins():
    """还欠 (还 d, 欠 v), 有念 (v v), 都如 (d v) are collocations, never a show's name; 倒吊人 (倒 v, 吊 v, 人 n) and 尊名
    (q q) are LoM's own, and stay."""
    tables = names.zh_tables([_record("还欠", "有念", "都如", "倒吊人", "尊名")] * 3)
    assert set(tables["w"]) == {"倒吊人", "尊名"}


def test_the_lu_xun_library_learns_its_names_and_none_of_its_collocations():
    """The zh test library indexed file by file, each table the next one's `previous` (what joined early stays at
    KEEP): 闰土 and 宏儿 join, and none of the five collocations NAMES-ZH-1 found."""
    tokenize = ti.make_tokenizer("zh")
    records, tables = [], None
    for path in LU_XUN:
        records.append(tokenize(os.path.join(REPO, *path.split("/")))["names"])
        tables = names.zh_tables(records, tables)
        assert FAKES.isdisjoint(tables["w"]), (path, sorted(tables["w"]))
    assert {"闰土", "宏儿"} <= set(tables["w"])
