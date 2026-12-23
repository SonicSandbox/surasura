"""A word is read as the dictionary reads it where the dictionary speaks against the tagger's reading (analyzer § The
dictionary's reading; app/reading_data.py): 鍛冶 is かじ, never たんや — in its row, its compounds, its card — and no word
known, skipped, refused or gone through before the change is lost by it."""
import json

import pytest

from app import analyzer, library_store, phrases, reading_data, token_index
from app.connect import ledger as ledger_mod
from app.connect import pick, runfile
from tests.test_library_store_support import migrated


@pytest.fixture(scope="module")
def tokenizer():
    return analyzer.JapaneseTokenizer()


def _read(tokenizer, text):
    return {lemma: reading for _s, tokens in tokenizer.tokenize_sentences(text) for lemma, reading, *_ in tokens}


@pytest.mark.parametrize("text, word, reading", [
    ("鍛冶職人を引き抜け。", "鍛冶", "カジ"),
    ("獰猛な獣が森にいる。", "獰猛", "ドウモウ"),
    ("欠片も残っていない。", "欠片", "カケラ"),
    ("下品でくだらない冗談だ。", "下品", "ゲヒン"),
    ("血が迸った。", "迸る", "ホトバシル"),
    ("落書きを擦り消した。", "擦り消す", "スリケス"),        # (the new reading is the old one's own end)
])
def test_a_word_is_read_as_the_dictionary_reads_it(tokenizer, text, word, reading):
    assert _read(tokenizer, text)[word] == reading


@pytest.mark.parametrize("text, word, reading", [
    ("新しい商品を市場に出す。", "市場", "シジョウ"),        # two dictionary words: the sentence decides
    ("妹は歌が上手だ。", "上手", "ジョウズ"),
    ("あの店は人気がある。", "人気", "ニンキ"),
    ("明日は雨が降るらしい。", "明日", "アス"),              # both readings are standard
    ("早急に手を打つ。", "早急", "サッキュウ"),
    ("本田さんが来た。", "ホンダ", "ホンダ"),                # a person's name
])
def test_a_reading_the_dictionary_does_not_speak_against_stays(tokenizer, text, word, reading):
    assert _read(tokenizer, text)[word] == reading


def test_a_form_keeps_its_own_ending_and_no_accent_of_the_other_reading():
    word = next(w for w in analyzer.Tagger()("血が迸った。") if w.surface == "迸っ")
    assert (word.feature.kana, word.feature.kanaBase, word.feature.aType) == ("ホトバシッ", "ホトバシル", "*")


def test_without_the_table_the_tagger_reads_as_before(monkeypatch):
    # (a damaged install: words stay in UniDic's readings, nothing stops)
    monkeypatch.setattr(analyzer, "_DICTIONARY_READINGS", [{}])
    monkeypatch.setattr(analyzer, "_FEATURES", {})
    assert next(iter(analyzer.Tagger()("鍛冶"))).feature.lForm == "タンヤ"


def test_every_table_keyed_by_a_reading_says_the_new_one():
    old = {(word, was) for word, (was, _now) in reading_data.readings().items()}
    assert len(old) == reading_data.COUNT
    assert not old & {part[:2] for parts in analyzer.compound_parts().values() for part in parts}
    assert not old & {pair for entry in phrases.load().entries for pair in zip(entry.key, entry.readings)}
    parts = analyzer.compound_parts()
    assert parts[("悪逆無道", "アクギャクムドウ")][1] == ("無道", "ムドウ", True)
    assert parts[("睨めつける", "ネメツケル")][0] == ("睨める", "ネメル", True)        # a verb says its stem
    assert parts[("バンドウイルカ", "バンドウイルカ")][0] == ("半道", "ハンミチ", None)   # and never says はんみち


def test_a_pair_kept_from_before_is_the_words_now():
    assert reading_data.now("鍛冶", "タンヤ") == "カジ" == reading_data.now("鍛冶", "カジ")
    assert reading_data.now("鍛冶", "") == "" and reading_data.now("市場", "イチバ") == "イチバ"


def test_a_known_word_stays_known(tokenizer, tmp_path):
    path = tmp_path / "KnownWord.json"
    words = [w for w in reading_data.readings() if len(w) > 1]
    path.write_text(json.dumps({"words": [{"dictForm": w, "knownStatus": "KNOWN"} for w in words]}, ensure_ascii=False),
                    encoding="utf-8")
    pairs, lemmas = analyzer.load_known_words(str(path), tokenizer)
    assert not [w for w in words if w not in lemmas and (w, reading_data.readings()[w][1]) not in pairs]


# --- Kept from before the change ------------------------------------------------------------------ #
def _outcome(word, reading, outcome, note=None):
    return {"word": word, "reading": reading, "outcome": outcome, "note_id": note}


def _old(ledger):
    """The ledger as one before the change left it: its next open reads its pairs again."""
    ledger.conn.execute("DELETE FROM meta WHERE key = ?", (ledger_mod.READ_AS,))


def test_no_skip_or_refusal_comes_back(tmp_path):
    db = str(tmp_path / "ledger.sqlite")
    left = {"left": [{"word": "獰猛", "reading": "ネイモウ", "why": ledger_mod.LEFT_NOT_I1}], "words": []}
    with ledger_mod.Ledger(db) as ledger:
        with ledger.transaction():
            ledger.queue("ja", 1, "test", None)
            job = ledger.job("ja", 1)["id"]
        ledger.start_batch(job, 1, "run")
        with ledger.transaction():
            ledger.record_outcomes(job, 1, [
                _outcome("鍛冶", "タンヤ", "skipped"), _outcome("下品", "ゲボン", "not_found"),
                _outcome("欠片", "ケッペン", "skipped"), _outcome("欠片", "カケラ", "not_found"),
                _outcome("樽", "ソン", "made", 11), _outcome("樽", "タル", "made", 12),
                _outcome("市場", "イチバ", "skipped")])
            ledger.record_list("ja", "sig", {("鍛冶", "タンヤ"), ("手", "テ")})
            ledger.conn.execute("UPDATE jobs SET picked = ?, words = ? WHERE id = ?",
                                (json.dumps(left), json.dumps([["鍛冶", "タンヤ"]]), job))
            _old(ledger)
    for _open in range(2):                      # the second open changes nothing more
        with ledger_mod.Ledger(db) as ledger:
            assert ledger.skipped_words("ja") == {("鍛冶", "カジ"), ("欠片", "カケラ"), ("市場", "イチバ")}
            assert {("下品", "ゲヒン"), ("鍛冶", "カジ")} <= ledger.declined("ja", 1)
            assert ledger.undo_record(job) == [11, 12]                          # both cards still Surasura's
            assert ledger.recorded_list("ja") == ("sig", {("鍛冶", "カジ"), ("手", "テ")})   # no word newly listed
            assert ledger.job_by_id(job)["words"] == [("鍛冶", "カジ")]
            assert ledger.picked(job)["left"][0]["reading"] == "ドウモウ"


def test_another_languages_pairs_are_left_alone(tmp_path):
    db = str(tmp_path / "ledger.sqlite")
    with ledger_mod.Ledger(db) as ledger:
        with ledger.transaction():
            ledger.queue("zh", 1, "test", None)
            job = ledger.job("zh", 1)["id"]
            ledger.record_outcomes(job, 1, [_outcome("鍛冶", "タンヤ", "skipped")])
            _old(ledger)
    with ledger_mod.Ledger(db) as ledger:
        assert ledger.outcomes(job)[0]["reading"] == "タンヤ"


# --- The card --------------------------------------------------------------------------------------- #
def test_the_card_is_sent_the_dictionarys_reading(tokenizer):
    word = next(w for w in tokenizer.tagger("鍛冶職人を引き抜け。") if w.surface == "鍛冶")
    from app.cues import Token
    token = Token("鍛冶", "カジ", "鍛冶", "鍛冶", 0, None, word, "鍛冶")
    assert pick.predicted_class(token) == "READING"
    entry = runfile.word_requests([{"word": "鍛冶", "sent": ["鍛冶"], "surface": "鍛冶", "front_reading": "かじ",
                                    "predicted_class": "READING", "line_start": 1.0, "line_expansion": [0, 0]}],
                                  features=(runfile.WORD_FROM_LINE,))[0]
    assert entry["reading"] == "かじ"


def test_chinese_reads_as_before():
    text = "他是锻冶工人，去市场买葱。"
    tokens = [t for _s, ts in analyzer.ChineseTokenizer().tokenize_sentences(text) for t in ts]
    assert tokens and all(reading == "" for _l, reading, *_ in tokens)


def test_the_stores_read_every_file_again():
    assert token_index.SCHEMA_VERSION >= 46 and token_index.KNOWN_READING >= 3 and analyzer.ENGINE_REVISION >= 76
    assert library_store.READ_AS == ledger_mod.READ_AS


# --- The pre-studied episodes' words (the library store) -------------------------------------------- #
def test_a_word_gone_through_never_waits_again():
    """An episode marked before the change: 鍛冶 and 獰猛 gone through, 欠片 on two rows (seen, and waiting), 下品 waiting."""
    store = migrated("ja")
    item = store.ids("now")[0]
    store.set_prestudied([item], True, "press")
    now = reading_data.now
    store.record_prestudy(seed={item: [("鍛冶", "タンヤ"), ("獰猛", "ネイモウ"), ("欠片", "カケラ")]})
    store.record_prestudy(add={item: [("欠片", "ケッペン"), ("下品", "ゲボン")]})
    with store._writing():
        store.conn.execute("DELETE FROM meta WHERE key = ?", (library_store.READ_AS,))
    seen = {("鍛冶", "カジ"), ("獰猛", "ドウモウ"), ("欠片", "カケラ")}
    assert store.prestudy_rows()[item][0] == seen                       # before any write: read as they will be
    assert ("下品", "ゲヒン") in store.prestudy_waiting()[item]
    assert store.add_seen(item, [("下品", now("下品", "ゲボン"))]) == [("下品", "ゲヒン")]     # stepped onto now
    assert store.prestudy_rows()[item] == (frozenset(seen | {("下品", "ゲヒン")}), frozenset())
    assert store.prestudy_owed()[item] == [("下品", "ゲヒン")]
    kept = {r[0] for r in store.conn.execute("SELECT reading FROM prestudied_words")}
    assert not kept & {"タンヤ", "ネイモウ", "ケッペン", "ゲボン"}
