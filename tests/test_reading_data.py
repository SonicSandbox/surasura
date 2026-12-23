"""A word is read as the dictionary reads it where the dictionary speaks against the tagger's reading (analyzer § The
dictionary's reading; app/reading_data.py): 鍛冶 is かじ, never たんや — in its row, its compounds, its card — and no word
known, skipped, refused or gone through before the change is lost by it."""
import json

import pytest

from app import analyzer, cues, library_store, phrases, reading_data, token_index
from app.connect import deleted, pick, runfile, swap
from app.connect import ledger as ledger_mod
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
    ("逆立てた黒髪が揺れる。", "逆立てる", "サカダテル"),    # (逆立つ is さかだつ: さかたてる is no form of it)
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
    ("地元を回らされてる。", "回らす", "マワラス"),          # 回る's own form, "made to go around": never めぐらす
    ("入り込んで睨め競かよ。", "睨める", "ニラメル"),        # 睨む's, never ねめる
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
    assert parts[("睨めつける", "ネメツケル")][0] == ("睨める", "ニラメル", False)     # 睨む's own form: as before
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


def test_a_job_of_two_words_and_a_word_kept_with_no_reading_open_as_any(tmp_path):
    """A level job names its words as pairs: two of them are a list of two, no pair. And a swap's word may be kept with no
    reading (""), beside the word's two others in one job: every row stays, the stronger answer under the pair."""
    db = str(tmp_path / "ledger.sqlite")
    with ledger_mod.Ledger(db) as ledger:
        with ledger.transaction():
            ledger.queue("ja", 1, "test", None)
            job = ledger.job("ja", 1)["id"]
            ledger.conn.execute("UPDATE jobs SET words = ?, picked = ? WHERE id = ?", (
                json.dumps([["鍛冶", "タンヤ"], ["本", "ホン"]]),
                json.dumps({"words": [{"word": "鍛冶", "reading": "タンヤ"}, {"word": "本", "reading": "ホン"}],
                            "near": [["鍛冶", "タンヤ"], ["獰猛", "ネイモウ"]], "span": [[1.0, 2.0], [3.0, 4.0]]}), job))
        ledger.start_batch(job, 1, "run")
        with ledger.transaction():
            ledger.record_outcomes(job, 1, [_outcome("鍛冶", "", "not_found"), _outcome("鍛冶", "タンヤ", "skipped"),
                                            _outcome("鍛冶", "カジ", "uncertain")])
            _old(ledger)
    with ledger_mod.Ledger(db) as ledger:
        assert ledger.job_by_id(job)["words"] == [("鍛冶", "カジ"), ("本", "ホン")]
        picked = ledger.picked(job)
        assert [w["reading"] for w in picked["words"]] == ["カジ", "ホン"] and picked["span"] == [[1.0, 2.0], [3.0, 4.0]]
        assert picked["near"] == [["鍛冶", "カジ"], ["獰猛", "ドウモウ"]]
        assert {(o["reading"], o["outcome"]) for o in ledger.outcomes(job)} == {
            ("", "not_found"), ("カジ", "skipped"), ("タンヤ", "uncertain")}


def test_a_swap_and_a_deleted_card_keep_their_word(tmp_path):
    """Both hold a pair of their own: read as the word's now, rows and answers as they were; the second open writes none."""
    db = str(tmp_path / "ledger.sqlite")
    at = "2026-12-01T10:00:00"
    with ledger_mod.Ledger(db) as ledger:
        swap.ensure(ledger)
        deleted.ensure(ledger)
        with ledger.transaction():
            for word, reading in (("鍛冶", "タンヤ"), ("市場", "イチバ")):
                ledger.conn.execute("INSERT INTO swaps (language, word, reading, old_note, by, state, at, updated_at) "
                                    "VALUES ('ja', ?, ?, 21, 'you', 'asked', ?, ?)", (word, reading, at, at))
            for note, word, reading in ((31, "欠片", "ケッペン"), (32, "欠片", "カケラ")):       # two cards, now one word
                ledger.conn.execute("INSERT INTO deleted (language, note_id, word, reading, gone_at) "
                                    "VALUES ('ja', ?, ?, ?, ?)", (note, word, reading, at))
            _old(ledger)
    for _open in range(2):
        with ledger_mod.Ledger(db) as ledger:
            assert ledger.conn.execute("SELECT word, reading, old_note, state FROM swaps ORDER BY id").fetchall() == [
                ("鍛冶", "カジ", 21, "asked"), ("市場", "イチバ", 21, "asked")]
            assert ledger.conn.execute("SELECT note_id, word, reading FROM deleted ORDER BY note_id").fetchall() == [
                (31, "欠片", "カケラ"), (32, "欠片", "カケラ")]
    kept = (tmp_path / "ledger.sqlite").read_bytes()
    with ledger_mod.Ledger(db) as ledger:
        ledger._read_again()
        assert ledger.conn.total_changes == 0
    assert (tmp_path / "ledger.sqlite").read_bytes() == kept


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
    token = cues.Token("鍛冶", "カジ", "鍛冶", "鍛冶", 0, None, word, "鍛冶")
    assert pick.predicted_class(token) == "READING"
    entry = runfile.word_requests([{"word": "鍛冶", "sent": ["鍛冶"], "surface": "鍛冶", "front_reading": "かじ",
                                    "predicted_class": "READING", "line_start": 1.0, "line_expansion": [0, 0]}],
                                  features=(runfile.WORD_FROM_LINE,))[0]
    assert entry["reading"] == "かじ"


def test_the_pick_sends_the_reading_with_a_word_read_anew_and_with_no_other(tmp_path):
    """Through Connect's own pick, off a subtitle: 鍛冶 goes with かじ, 市場 (Anki Miner reads it itself) without one."""
    path = tmp_path / "episode.ja.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:03,000\n鍛冶の仕事を習う。\n\n"
                    "2\n00:00:05,000 --> 00:00:07,000\n市場で魚を買う。\n", encoding="utf-8")
    read = cues.read(str(path), "ja")
    chosen = pick.pick(read, cues.tokens(read, "ja"), "ja", lambda key: key[0] not in ("鍛冶", "市場"), mode="unknown")
    sent = {e["word"]: e.get("reading") for e in runfile.word_requests(chosen["words"],
                                                                       features=(runfile.WORD_FROM_LINE,))}
    assert {w["word"]: w["reading"] for w in chosen["words"]}["鍛冶"] == "カジ"
    assert sent == {"鍛冶": "かじ", "市場": None}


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
    store.record_prestudy(seed={item: [("鍛冶", "タンヤ"), ("獰猛", "ネイモウ"), ("欠片", "カケラ")]})
    store.record_prestudy(add={item: [("欠片", "ケッペン"), ("下品", "ゲボン")]})
    with store._writing():
        store.conn.execute("DELETE FROM meta WHERE key = ?", (library_store.READ_AS,))
    seen = {("鍛冶", "カジ"), ("獰猛", "ドウモウ"), ("欠片", "カケラ")}
    assert store.prestudy_rows()[item][0] == seen                       # before any write: read as they will be
    assert ("下品", "ゲヒン") in store.prestudy_waiting()[item]
    assert store.add_seen(item, [("下品", "ゲボン")]) == [("下品", "ゲヒン")]     # stepped onto, on a page drawn before
    assert store.prestudy_rows()[item] == (frozenset(seen | {("下品", "ゲヒン")}), frozenset())
    assert store.prestudy_owed()[item] == [("下品", "ゲヒン")]
    kept = {r[0] for r in store.conn.execute("SELECT reading FROM prestudied_words")}
    assert not kept & {"タンヤ", "ネイモウ", "ケッペン", "ゲボン"}
    rows = store.conn.execute("SELECT * FROM prestudied_words ORDER BY 1, 2, 3").fetchall()
    with store._writing():                      # once: the next write finds nothing to read again
        changes = store.conn.total_changes
        store._read_prestudied_again()
        assert store.conn.total_changes == changes
    assert store.conn.execute("SELECT * FROM prestudied_words ORDER BY 1, 2, 3").fetchall() == rows
