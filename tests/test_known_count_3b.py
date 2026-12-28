"""KNOWN-COUNT package 3b: the figure counts each word once, and a card's sentence once (Sonic, 2026-12-20).

Why, from the laptop audit of his real file:
- **Spelling twins** (QUESTIONS § ~01:0x local, 1): "the same word written two ways counts once; never different
  words". いじめ / 虐め and 近づく / 近付く were two rows, two words. JMdict alone is too wide (it files 速い / 早い,
  上手い / 旨い, 歳 / 年 in one entry), so two rows are one word only when they share a reading, one dictionary entry, and
  differ only in writing kanji or kana — two forms with different kanji never merge (`anki_sync.twins`).
- **A sentence twice** (596 of his rows): a card's word field gives its sentence bare and its "Also read" field the same
  sentence with its 。, so the sync wrote both. Now one; the ⁂ count counts a sentence once.
- **Sentence by provenance**: a fragment an "Also read" field gave (日本や日本文化との接点は) looked like a set phrase
  and counted as one word. A row the sync writes from a sentence is marked (`SENTENCE`); older rows by the first pass.
- **Speaker labels** (Host:…, Learner:…): "Host" and "Learner" were known words through every line they opened.

Real lines of tests/Test Resources/<lang>/sentence_words.txt and real Japanese spellings; the files in the test root
(conftest's `_isolate_user_data_root`). The figure only: what Generate marks known is unchanged by the twins.
"""
import json
import os
from unittest import mock

import pytest

from app import analyzer, anki_sync
from app.path_utils import get_user_files_path
from app.services import stats
from tests.test_known_count import _recount, _resources_line, _write
from tests.test_known_follow import FIELDS, MarkedCollection, _as_before, _path, _rows, _sync, _trash

JA_SENTENCE = "私は昨日駅で友達に会いました。"
JA_SENTENCE_2 = "彼は本を読んでいる。"
ZH_SENTENCE = "我昨天在商店买了一本书。"


def _tokenizer(language):
    analyzer.SANITIZE_JA = language == "ja"
    return analyzer.JapaneseTokenizer() if language == "ja" else analyzer.ChineseTokenizer()


def _word_rows(words, language="ja"):
    """`twins`' input: each word with its (lemma, reading)s as the analyzer reads it alone."""
    tokenizer = _tokenizer(language)
    return [(w, {(lemma, reading) for lemma, reading, _, _ in tokenizer.tokenize(w)}) for w in words]


# --------------------------------------------------------------------------- #
# Spelling twins: one word written two ways, never two words
# --------------------------------------------------------------------------- #
ONE_WORD = [("いじめ", "虐め"),           # kana form JMdict lacks: its letters are the kanji form's reading
            ("近づく", "近付く"),         # the same kanji, one written in kana
            ("しのぐ", "凌ぐ"), ("なるべく", "成る可く"), ("受け付け", "受付")]
TWO_WORDS = [("速い", "早い"), ("上手い", "旨い"), ("歳", "年"), ("推す", "押す"), ("斬る", "切る"),
             ("見る", "観る")]            # (one JMdict entry and one reading for some — different kanji all the same)


@pytest.mark.parametrize("pair", ONE_WORD)
@pytest.mark.parametrize("flip", [False, True])
def test_one_word_written_two_ways_is_one_twin_whichever_came_first(pair, flip):
    a, b = pair[::-1] if flip else pair
    assert anki_sync.twins(_word_rows([a, b]), "ja") == [[b, a]], "the later row folds into the earlier"


@pytest.mark.parametrize("pair", TWO_WORDS)
@pytest.mark.parametrize("flip", [False, True])
def test_two_forms_with_different_kanji_are_never_one_word(pair, flip):
    a, b = pair[::-1] if flip else pair
    assert anki_sync.twins(_word_rows([a, b]), "ja") == []


def test_a_kana_form_never_joins_two_kanji_words_it_sounds_like():
    # Why: みる is 見る and 観る alike (one entry), but 見る and 観る are two words — a group holds only rows that are one
    # word with every row in it.
    assert anki_sync.twins(_word_rows(["みる", "見る", "観る"]), "ja") == [["見る", "みる"]]


def test_each_rule_alone_keeps_two_words_apart():
    # Why (mutants): each rule must hold on its own, not only through the others.
    assert not anki_sync._written_alike("付近", "近付く"), "the same kanji in another order is another word"
    assert not anki_sync._one_entry("暑い", "熱い", frozenset({"あつい"}), frozenset({"あつい"})), "two JMdict entries"
    # a kana form JMdict has decides by its entries, never by sounding like the kanji form (はな is 花 / 鼻 / 端 …,
    # never 糊, even read so)
    assert not anki_sync._one_entry("はな", "糊", frozenset({"はな"}), frozenset({"はな"}))
    assert anki_sync._one_entry("はな", "花", frozenset({"はな"}), frozenset({"はな"}))


def test_two_kana_spellings_and_chinese_are_never_twins():
    # Why: rule 3 is kanji against kana — はったり / ハッタリ has no kanji to tell it by; Chinese has no kana.
    assert anki_sync.twins(_word_rows(["はったり", "ハッタリ"]), "ja") == []
    assert anki_sync.twins(_word_rows(["书", "書"], "zh"), "zh") == []


def test_the_next_record_asks_the_dictionary_only_of_a_new_pair(monkeypatch):
    # Why: opening the dictionary was most of the figure's cost in every Generate after a word is learned — and the
    # answers it gave last time stand, for the same dictionary and the same readings alone.
    from app import anki_match, jmdict_data
    words = [w for pair in ONE_WORD + TWO_WORDS for w in pair]
    rows = [(key, {key}, None, False, said) for key, said in _word_rows(words + ["みる", "たべる", "食べる"])]
    before = anki_sync.figure_record(rows[:-1], "ja")
    before = json.loads(json.dumps(before, ensure_ascii=False))     # (as the token store gives it back)
    real, asked = anki_sync._one_entry, []
    monkeypatch.setattr(anki_sync, "_one_entry", lambda *a: asked.append(a[:2]) or real(*a))
    alone = anki_sync.figure_record(rows, "ja")
    every = len(asked)
    asked.clear()
    assert anki_sync.figure_record(rows, "ja", last=before) == alone
    assert asked == [("食べる", "たべる")] and every > 5
    asked.clear()
    other = dict(before, pairs=["another revision", dict.fromkeys(before["pairs"][1], True)])
    for last in (other, dict(before, pairs=None), dict(before, pairs={}), None):
        assert anki_sync.figure_record(rows, "ja", last=last) == alone
    assert len(asked) == 4 * every, "another dictionary's answers, or none kept: every pair asked"
    # a dictionary that can't be read answers no, and that is never kept
    monkeypatch.setattr(anki_match, "_dictionary_entries", lambda: None)
    assert anki_sync.figure_record(rows, "ja")["pairs"][1] == {}


def test_the_figure_counts_twins_once_and_generate_still_knows_both(ja_resources_dir):
    _resources_line(ja_resources_dir, JA_SENTENCE)
    path = _write("ja", ["虐め", "近付く", "速い", "早い", "いじめ", "近づく", JA_SENTENCE])
    known = _recount("ja", path)
    figure = anki_sync.known_figure("ja", json.load(open(path, encoding="utf-8"))["words"])
    assert figure.words == 4 and figure.folded == {"いじめ", "近づく"}   # 虐め, 近付く, 速い, 早い
    assert figure.total == figure.words + figure.sentence_words
    assert {"いじめ", "近づく", "速い", "早い"} <= {anki_sync._norm(w) for w in known[1]}, "Generate unchanged"


def test_a_twin_whose_partner_is_gone_counts_again():
    # Why: a stale record (the indexer not run since a row was withdrawn) never takes a word off the count alone.
    record = {"twins": [["いじめ", "虐め"]]}
    assert anki_sync._folded(record, {"いじめ", "虐め"}) == {"いじめ"}
    assert anki_sync._folded(record, {"いじめ"}) == frozenset()
    assert anki_sync._folded({"twins": [["x"], None, ["いじめ", "いじめ"]]}, {"いじめ"}) == frozenset()


def test_stats_and_the_settings_split_count_twins_once(ja_resources_dir):
    path = _write("ja", [("虐め", "2026-11-17T10:00:00"), ("いじめ", "2026-10-02T10:00:00"), ("速い", "2026-12-01T10:00:00")])
    _recount("ja", path)
    words = json.load(open(path, encoding="utf-8"))["words"]
    record = stats._figure_record(get_user_files_path("ja"), "ja")
    over = stats.known_over_time(words, "ja", record)
    assert over["total"] == anki_sync.count_known("ja") == 2
    assert over["months"][0] == ["2026-10", 1], "the word from the earlier of its two dates"
    from app.qt.settings_ch_words import read_known_split
    assert read_known_split("ja") == (2, 0)


# --------------------------------------------------------------------------- #
# A card's sentence once: bare and with its stop
# --------------------------------------------------------------------------- #
def test_a_card_giving_its_sentence_bare_and_with_its_stop_writes_one_row(ja_resources_dir):
    _resources_line(ja_resources_dir, JA_SENTENCE)
    fake = MarkedCollection()
    fake.card(JA_SENTENCE, JA_SENTENCE)       # the word field holds the sentence (read bare), Also read with its 。
    _sync(fake)
    rows = [w["dictForm"] for w in _rows()]
    assert rows == [JA_SENTENCE.rstrip("。")], rows


def test_a_sentence_already_kept_bare_is_never_written_again_with_its_stop(ja_resources_dir):
    # Why: his 596 pairs — a later card (or the same one read again) giving the kept sentence with its stop.
    fake = MarkedCollection()
    fake.card("駅", JA_SENTENCE.rstrip("。"))
    _sync(fake)
    fake.card("友達", JA_SENTENCE)
    _sync(fake)
    assert sorted(w["dictForm"] for w in _rows()) == sorted(["駅", "友達", JA_SENTENCE.rstrip("。")])


def test_the_fold_counts_a_sentence_once_whatever_its_stop():
    from app.services import word_lists
    rows = [(JA_SENTENCE,), (JA_SENTENCE.rstrip("。"),), (JA_SENTENCE_2,), ("「" + JA_SENTENCE_2 + "」",)]
    assert word_lists.sentence_count(rows) == 2
    assert word_lists.sentence_count([]) == 0


# --------------------------------------------------------------------------- #
# A sentence by provenance
# --------------------------------------------------------------------------- #
FRAGMENT = "日本や日本文化との接点は"        # an "Also read" fragment: the shape of a set phrase, no sentence end


def test_a_fragment_from_also_read_is_marked_and_counts_its_words_not_itself():
    fake = MarkedCollection()
    fake.card("接点", FRAGMENT)
    _sync(fake)
    row = next(w for w in _rows() if w["dictForm"] == FRAGMENT)
    assert row[anki_sync.SENTENCE] == 1
    assert anki_sync.SENTENCE not in next(w for w in _rows() if w["dictForm"] == "接点")
    assert not anki_sync._sentence_key(FRAGMENT, "ja"), "by its shape alone it was a word"
    words, sentences = anki_sync.figure_keys(_rows(), "ja")
    assert words == {"接点"} and sentences == {FRAGMENT}


def test_a_key_some_card_gives_as_its_word_is_never_marked():
    # Why: 友達 on one card's word field and alone on another's Also read line is the word 友達.
    fake = MarkedCollection()
    fake.card("友達", "駅")
    fake.card("駅", "友達")
    _sync(fake)
    assert not any(w.get(anki_sync.SENTENCE) for w in _rows())


def _before_the_mark():
    """The state a build before the sentence mark left: rows unmarked, its own pass not made (rows following their
    card already were: `withdraw_pass` and `note_terms` kept)."""
    words = [{k: v for k, v in w.items() if k != anki_sync.SENTENCE} for w in _rows()]
    with open(_path(), "w", encoding="utf-8") as f:
        json.dump({"words": words}, f, ensure_ascii=False)
    path = os.path.join(get_user_files_path("ja"), anki_sync.STATE_FILE)
    with open(path, encoding="utf-8") as f:
        state = json.load(f)
    assert state.pop("sentence_pass") and state.get("withdraw_pass") and state.get("note_terms")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f)


def test_the_first_pass_marks_older_rows_after_backing_the_file_up():
    # Why: a learner whose rows already followed their card (that pass made) still gets the mark's own pass, which
    # reads every studied card once — an unchanged card's Also read line is read too.
    fake = MarkedCollection()
    fake.card("接点", FRAGMENT)
    _sync(fake)
    _before_the_mark()
    before = _trash()
    _sync(fake)
    assert next(w for w in _rows() if w["dictForm"] == FRAGMENT)[anki_sync.SENTENCE] == 1
    assert len(_trash()) == len(before) + 1, "a dated copy before the pass changed a row"
    # a later sync marks nothing again (the pass is made once)
    with mock.patch.object(anki_sync, "_stamp", side_effect=AssertionError("no second pass")):
        _sync(fake)


def test_no_backup_no_marks():
    fake = MarkedCollection()
    fake.card("接点", FRAGMENT)
    _sync(fake)
    _before_the_mark()
    with mock.patch("app.path_utils.backup_to_trash", side_effect=OSError("disk full")):
        _sync(fake)
    assert not any(w.get(anki_sync.SENTENCE) for w in _rows()), "the pass waits for a sync whose backup works"
    _sync(fake)
    assert next(w for w in _rows() if w["dictForm"] == FRAGMENT)[anki_sync.SENTENCE] == 1, "… and comes"


def test_a_sentence_line_never_swallows_the_same_word_on_another_card():
    # Why (review): one dedupe set for words and sentences let はい。 on one card's Also read line drop the word はい of
    # the next card, and a kept word row stopped a sentence that only looked like it.
    fake = MarkedCollection()
    fake.card("返事", "はい。")
    fake.card("はい", "彼は本を読んでいる。")
    _sync(fake)
    rows = {w["dictForm"]: w for w in _rows()}
    assert "はい" in rows and "はい。" in rows
    assert not rows["はい"].get(anki_sync.SENTENCE) and rows["はい。"][anki_sync.SENTENCE] == 1


def test_a_sentence_after_its_word_is_written_too():
    # Why (mutant): a kept word row (はい) never stops a sentence that only looks like it (はい。), sync after sync.
    fake = MarkedCollection()
    fake.card("はい", "彼は本を読んでいる。")
    _sync(fake)
    fake.card("返事", "はい。")
    _sync(fake)
    assert {"はい", "はい。"} <= {w["dictForm"] for w in _rows()}


def test_the_marks_wait_for_a_read_of_every_studied_card():
    # Why (mutant): a card the read missed may give the key as its word — no mark, no pass, until every card is read.
    fake = MarkedCollection()
    fake.card("接点", FRAGMENT)
    missed = fake.card("友達", JA_SENTENCE)
    _sync(fake)
    _before_the_mark()
    answer = fake._answer

    def lose(payload):
        if payload["action"] == "notesInfo":
            payload = dict(payload, params={"notes": [n for n in payload["params"]["notes"] if n != missed]})
        return answer(payload)
    fake._answer = lose
    _sync(fake)
    assert not any(w.get(anki_sync.SENTENCE) for w in _rows())
    fake._answer = answer
    _sync(fake)
    assert next(w for w in _rows() if w["dictForm"] == FRAGMENT)[anki_sync.SENTENCE] == 1


def test_a_stored_record_of_another_shape_never_breaks_the_count():
    for twins in (5, "x", [[["x"], "y"]], [[None, "y"]], [["a", "b", "c"]]):
        assert anki_sync._folded({"twins": twins}, {"x", "y", "a", "b"}) == frozenset()
        assert anki_sync.twin_pairs({"twins": twins}) == []
    assert anki_sync.twin_pairs(None) == []


def test_a_marked_row_of_one_word_counts_that_word():
    # Why: an "Also read" line holding one word (a field picked for its reading, say) is that word, never nothing.
    record = anki_sync.figure_record([("駅", ["駅"], "2026-12-01", True, {("駅", "エキ")})], "ja")
    assert record["words"] == 1


# --------------------------------------------------------------------------- #
# Speaker labels
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("language,sentence", [("ja", JA_SENTENCE), ("zh", ZH_SENTENCE)])
@pytest.mark.parametrize("label", ["Host:", "Learner：", "Host: "])
def test_a_speaker_label_is_no_word_of_the_sentence(language, sentence, label, request):
    _resources_line(request.getfixturevalue(f"{language}_resources_dir"), sentence)
    path = _write(language, [label + sentence])
    lemmas = {anki_sync._norm(w) for w in analyzer.load_known_words(path, _tokenizer(language))[1]}
    assert not {"Host", "Learner", "host", "learner"} & lemmas
    assert ({"駅", "友達"} if language == "ja" else {"商店"}) <= lemmas


def test_short_or_bare_labels_stay():
    assert analyzer._unlabelled("Re:ゼロから始める異世界生活") == "Re:ゼロから始める異世界生活"   # a title
    assert analyzer._unlabelled("Note: see above") == "Note: see above"                          # nothing Japanese after
    assert analyzer._unlabelled("Learner:はい、一晩で需要がゼロに") == "はい、一晩で需要がゼロに"
    assert analyzer._unlabelled(None) is None


def test_the_known_cache_reads_again_under_the_new_reading(tmp_path):
    from app import token_index as ti
    store = ti.open_store("ja")
    try:
        assert f"|reading={ti.KNOWN_READING}" in store.known_suffix()
    finally:
        store.close()


# --------------------------------------------------------------------------- #
# CONNECT-IPLUS1's view: the words only one sentence makes known
# --------------------------------------------------------------------------- #
def test_per_sentence_gives_each_sentence_the_words_no_other_row_holds():
    rows = [("駅", ["駅"], "2026-12-01"),
            (JA_SENTENCE, [JA_SENTENCE, "駅", "友達", "会う"], "2026-12-02", True),
            (JA_SENTENCE_2, [JA_SENTENCE_2, "友達", "本"], "2026-12-03", True)]
    record = anki_sync.figure_record(rows, "ja", per_sentence=True)
    assert record["own"] == {JA_SENTENCE: ["会う"], JA_SENTENCE_2: ["本"]}, "友達: two sentences hold it; 駅: a word row"
    assert record["words"] == 3
    assert "own" not in anki_sync.figure_record(rows, "ja")
