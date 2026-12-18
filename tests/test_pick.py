"""Which of a subtitle's words become cards, and the line each is cut from (app/connect/pick.py, P1.3 row 1.3.3).

Real subtitles: the bundled café episode (喫茶店の朝.srt, written for Surasura: speaker labels, a name, 家庭教師), the library episode (.ass, with a karaoke OP and two speakers), the
phrases sample (set phrases), the readings sample (fronts a line spells unlike the dictionary), the utterances sample
(sighs, laughs and fillers beside real interjections) and a Chinese
night-market vlog. The learner's known words and list are made per test
from the words the files hold, so each rule is seen on its own.
"""
import os

import pytest

from app import analyzer, cues, phrases
from app.connect import pick

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLE = os.path.join(PROJECT_ROOT, "samples", "ja", "HighPriority", "喫茶店の朝.srt")
RESOURCES = os.path.join(PROJECT_ROOT, "tests", "Test Resources")
EPISODE = os.path.join(RESOURCES, "ja", "library_episode.ass")
PHRASES = os.path.join(RESOURCES, "ja", "phrases_sample.srt")
NIGHT_MARKET = os.path.join(RESOURCES, "zh", "night_market.srt")
READINGS = os.path.join(RESOURCES, "ja", "readings_sample.srt")
UTTERANCES = os.path.join(RESOURCES, "ja", "utterances_sample.srt")


@pytest.fixture(autouse=True)
def _a_japanese_run():
    analyzer.SANITIZE_JA = True             # as analyzer.main sets it (conftest restores the global)


def _read(path, language="ja"):
    read = cues.read(path, language)
    return read, cues.tokens(read, language)


def _known(*lemmas):
    return lambda key: key[0] in lemmas


def _srt(tmp_path, lines, name="episode.ja.srt"):
    """An .srt of `lines` [(start s, end s, text)]."""
    def stamp(s):
        ms = int(round(s * 1000))
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    body = "\n".join(f"{n}\n{stamp(a)} --> {stamp(b)}\n{text}\n" for n, (a, b, text) in enumerate(lines, 1))
    path = tmp_path / name
    path.write_text(body, encoding="utf-8")
    return str(path)


def _by_word(chosen):
    return {w["word"]: w for w in chosen["words"]}


def _every_word(read, tokens, language, is_known, **kw):
    """*Every new word*'s pick, each word that waits for a line of its own (`line-taken`: one card a line, ONE-LINE)
    then asked alone, as its own job would pick it — for the tests of what each word's entry says, not of the line."""
    got = pick.pick(read, tokens, language, is_known, mode="unknown", **kw)
    words = list(got["words"])
    for n in got["not_offered"]:
        if n["reason"] == "line-taken":
            words += pick.pick(read, tokens, language, is_known, mode="unknown", allowed={(n["word"], n["reading"])},
                               **kw)["words"]
    return {"words": words, "not_offered": [n for n in got["not_offered"] if n["reason"] != "line-taken"]}


def _left_reasons(chosen):
    return {w["word"]: w["reason"] for w in chosen["not_offered"]}


# --------------------------------------------------------------------------- #
# Which words
# --------------------------------------------------------------------------- #
def test_list_mode_sends_only_the_lists_words_in_the_lists_order():
    read, tokens = _read(EPISODE)
    listed = {("延長", "エンチョウ"): 0, ("用紙", "ヨウシ"): 1, ("図書カード", "トショカード"): 2,
              ("雨宿り", "アマヤドリ"): 3}                                   # not said in this episode
    chosen = pick.pick(read, tokens, "ja", _known(), mode="list", listed=listed)
    assert [w["word"] for w in chosen["words"]] == ["延長", "用紙", "図書カード"]
    assert chosen["not_offered"] == []


def test_unknown_mode_sends_every_word_not_known_and_never_a_known_one():
    read, tokens = _read(EPISODE)
    chosen = _every_word(read, tokens, "ja", _known("用紙", "延長", "です"))
    words = _by_word(chosen)
    assert "図書カード" in words and "小説" in words
    assert not {"用紙", "延長", "です"} & set(words)


def test_i1_mode_sends_only_words_with_a_line_whose_other_words_are_known(tmp_path):
    path = _srt(tmp_path, [(1, 3, "この小説は面白い。"), (4, 6, "延長して小説を読む。")])
    read, tokens = _read(path)
    known = _known("此の", "は", "面白い", "て", "を", "読む", "為る")
    chosen = pick.pick(read, tokens, "ja", known, mode="i1")
    words = _by_word(chosen)
    # 小説 has a line where it's the only new word; 延長's only line also holds 小説
    assert set(words) == {"小説"} and words["小説"]["line_start"] == 1.0 and words["小説"]["other_new"] == 0


def test_a_word_with_a_card_is_never_sent_and_says_where_the_card_was_seen():
    read, tokens = _read(EPISODE)
    chosen = pick.pick(read, tokens, "ja", _known(), mode="unknown", carded={"用紙", "えんちょう"},
                       carded_source="backlog")
    left = {n["word"]: n for n in chosen["not_offered"]}
    assert "用紙" not in _by_word(chosen) and left["用紙"]["reason"] == "in-backlog"
    # a card written as the episode writes the word is its card, whatever its Word (いろいろ is 色々's)
    read, tokens = _read(SAMPLE)
    chosen = pick.pick(read, tokens, "ja", _known(), mode="unknown", carded={"いろいろ"}, carded_source="anki")
    assert {n["word"]: n["reason"] for n in chosen["not_offered"]}["色々"] == "has-card"


@pytest.mark.parametrize("mode", ["unknown", "i1"])
def test_names_follow_ignore_names_and_grammar_words_their_own_switch(mode):
    # G1.3 (Sonic: "based on their setting in surasura"): a name goes unless Ignore names is on; grammar words go
    # unless Send grammar words is off
    read, tokens = _read(SAMPLE)
    known = _known() if mode == "unknown" else (lambda key: key[0] not in ("ハヤカワ", "から", "家庭教師"))
    sent = _by_word(pick.pick(read, tokens, "ja", known, mode=mode))
    assert "ハヤカワ" in sent and "から" in sent
    assert sent["ハヤカワ"]["name"] is True and sent["家庭教師"]["name"] is False
    off = pick.pick(read, tokens, "ja", known, mode=mode, ignore_names=True, send_grammar=False)
    reasons = {n["word"]: n["reason"] for n in off["not_offered"]}
    assert reasons["ハヤカワ"] == "name" and reasons["から"] == "grammar"
    assert "ハヤカワ" not in _by_word(off) and "家庭教師" in _by_word(off)
    names_only = pick.pick(read, tokens, "ja", known, mode=mode, ignore_names=True)
    assert "から" in _by_word(names_only) and "ハヤカワ" not in _by_word(names_only)


def test_a_name_is_what_surasura_calls_a_name_on_the_list_too():
    read, tokens = _read(SAMPLE)
    listed = {("ハヤカワ", "ハヤカワ"): 0, ("家庭教師", "カテイキョウシ"): 1}
    chosen = pick.pick(read, tokens, "ja", _known(), mode="list", listed=listed, ignore_names=True)
    assert [w["word"] for w in chosen["words"]] == ["家庭教師"]
    assert [n["reason"] for n in chosen["not_offered"]] == ["name"]


def test_a_word_said_only_in_a_song_is_never_sent():
    read, tokens = _read(EPISODE)
    chosen = pick.pick(read, tokens, "ja", _known(), mode="unknown")
    reasons = {n["word"]: n["reason"] for n in chosen["not_offered"]}
    assert reasons["声"] == "sung" and reasons["聞こえる"] == "sung"      # karaoke OP
    assert "声" not in _by_word(chosen)


def test_a_word_said_only_in_an_opening_styled_opjp_is_never_sent_and_one_also_said_is_cut_from_its_line():
    # 風の歌 (songs_styled): its opening in OPJP, a style the cue reader read as dialogue before Kotoba-OP2 —
    # 越える is only sung; 海 is sung and said (海に行きたいな。): its card is cut from the line said
    read, tokens = _read(os.path.join(RESOURCES, "ja", "songs_styled", "Kaze no Uta - 01.ja.ass"))
    chosen = pick.pick(read, tokens, "ja", _known(), mode="unknown")
    reasons = {n["word"]: n["reason"] for n in chosen["not_offered"]}
    assert reasons["越える"] == "sung" and "越える" not in _by_word(chosen)
    said = next(c for c in read if c.text == "海に行きたいな。")
    assert _by_word(chosen)["海"]["line_start"] == cues.seconds(said.start)


def test_a_one_kanji_piece_is_never_offered():
    # ５人: 人 after a number is a piece of the count, not the word 人 (analyzer.unoffered)
    read, tokens = _read(SAMPLE)
    chosen = pick.pick(read, tokens, "ja", _known(), mode="unknown")
    five = next(c.index for c in read if "５人" in c.text)
    assert not any(w["word"] == "人" and w["line_start"] == cues.seconds(read[five].start) for w in chosen["words"])


def test_chinese_words_go_as_written_with_no_second_entry():
    read = cues.read(NIGHT_MARKET, "zh")
    tokens = cues.tokens(read, "zh", script="s")
    chosen = _every_word(read, tokens, "zh", _known("我", "的", "是"))
    words = _by_word(chosen)
    assert "夜市" in words and words["夜市"]["sent"] == ["夜市"] and words["夜市"]["predicted_class"] is None


def test_no_cues_no_words():
    assert pick.pick([], [], "ja", _known(), mode="unknown") == {"words": [], "not_offered": []}
    with pytest.raises(ValueError):
        pick.pick([], [], "ja", _known(), mode="all")


# --------------------------------------------------------------------------- #
# The card front, and Surasura's Word
# --------------------------------------------------------------------------- #
def test_a_verb_goes_by_its_dictionary_form_as_written_anything_else_exactly_as_written():
    read, tokens = _read(EPISODE)
    words = _by_word(_every_word(read, tokens, "ja", _known()))
    assert words["借りる"]["sent"] == ["借りる"]                   # 借り(たい) -> its dictionary form
    assert words["下さる"]["sent"] == ["くださる", "下さる"]        # written in kana: its Word goes too
    assert words["図書カード"]["sent"] == ["図書カード"]           # a joined word, whole (IS-R2)


def test_the_card_fronts_reading_is_said_as_its_line_says_it_in_hiragana():
    # P1.3-AM37: Anki Miner 3.7 takes a word's `reading` as the card's own (it picks the dictionary entry), so it is
    # the occurrence's dictionary-form kana as Anki Miner reads a front itself, never the row's lemma reading
    read, tokens = _read(SAMPLE)
    words = _by_word(_every_word(read, tokens, "ja", _known()))
    said = words["矢張り"]                                               # the file says やっぱり
    assert said["reading"] == "ヤハリ" and said["front_reading"] == said["surface"] != "やはり"
    assert words["反応"]["front_reading"] == "はんのう"
    assert words["家庭教師"]["front_reading"] == "かていきょうし"         # a joined word: the join's reading
    read, tokens = _read(EPISODE)
    words = _by_word(_every_word(read, tokens, "ja", _known()))
    assert words["借りる"]["front_reading"] == "かりる"                   # 借り(たい): its dictionary form's
    assert words["下さる"]["front_reading"] == "くださる" and words["下さる"]["surface"].startswith("くださ")


def test_a_form_anki_miner_folds_goes_by_its_lemma(tmp_path):
    # Review #3 (P1.3-AM37): UniDic reads a potential, ra-nuki or classical form as its lemma's word; its own
    # dictionary form (行ける) is a word of no one's, and Anki Miner folds it to the lemma too. One entry, the lemma.
    path = _srt(tmp_path, [(1, 3, "明日は行けるよ。"), (4, 6, "やっと辿り着けた。"), (7, 9, "ここから海が見れる。"),
                           (10, 12, "美しき花よ。")])
    read, tokens = _read(path)
    words = _by_word(_every_word(read, tokens, "ja", _known("明日", "は", "よ", "やっと", "た", "此処", "から", "海", "が",
                                                          "花")))
    for word, reading in (("行く", "いく"), ("辿り着く", "たどりつく"), ("見る", "みる"), ("美しい", "うつくしい")):
        assert words[word]["sent"] == [word] and words[word]["front_reading"] == reading, words[word]
    assert words["行く"]["surface"] == "行ける"                     # the line's own spelling, for Anki Miner's search


def test_a_chinese_word_carries_no_reading():
    read = cues.read(NIGHT_MARKET, "zh")
    chosen = pick.pick(read, cues.tokens(read, "zh", script="s"), "zh", _known("我", "的", "是"), mode="unknown")
    assert chosen["words"] and all(w["front_reading"] is None for w in chosen["words"])


def test_a_set_phrase_reads_as_the_dictionary_reads_it():
    loaded = phrases.load()
    if loaded is None:
        pytest.skip("no phrase data in this build")
    read, tokens = _read(PHRASES)
    phrase = loaded.entry(loaded.of_word("腑に落ちる"))
    (word,) = pick.pick(read, tokens, "ja", _known(), mode="list", listed={(phrase.word, phrase.reading): 0},
                        phrase_set=loaded)["words"]
    assert word["front_reading"] == "ふにおちる" and word["surface"].startswith("腑に落ち")


def _readings_sent(listed):
    """{word: front_reading} for `listed`'s words in the readings sample (a short scene: いい感じ, そんなもん, 気にすんな,
    目をつむる, それじゃあ, 大手を振って, 日本, 立川さん, 気に入った, くくっ, ウッ, ほうがいい, いつもどおり), as Connect
    sends them (list mode, the phrase table on)."""
    loaded = phrases.load()
    if loaded is None:
        pytest.skip("no phrase data in this build")
    read, tokens = _read(READINGS)
    chosen = pick.pick(read, tokens, "ja", _known(), mode="list", listed={key: n for n, key in enumerate(listed)},
                       phrase_set=loaded)
    return {w["word"]: w["front_reading"] for w in chosen["words"]}


def test_a_set_phrase_written_otherwise_than_its_row_reads_as_the_line_writes_it():
    # Sonic, 2026-11-09 (option A): the card's reading follows its front, the line's spelling — the dictionary row's
    # reading only for its kanji (plan_rules.display_reading, the journey's Kana): いい感じ is いいかんじ, not よいかんじ
    sent = _readings_sent([("良い感じ", "ヨイカンジ"), ("そんな物", "ソンナモノ"), ("気に為るな", "キニスルナ"),
                           ("目を瞑る", "メヲツブル"), ("方が良い", "ホウガヨイ")])
    assert sent == {"良い感じ": "いいかんじ", "そんな物": "そんなもん", "気に為るな": "きにすんな",
                    "目を瞑る": "めをつむる", "方が良い": "ほうがいい"}


def test_a_set_phrase_whose_line_reads_as_its_row_keeps_the_rows_reading():
    # 大手を振る is written as its row: the row's おおで stays (Anki Miner alone reads おおて); 気に入る never takes the
    # tagger's 入る (はいる); いつもどおり keeps the voicing its row has
    sent = _readings_sent([("大手を振る", "オオデヲフル"), ("気に入る", "キニイル"), ("何時も通り", "イツモドオリ")])
    assert sent == {"大手を振る": "おおでをふる", "気に入る": "きにいる", "何時も通り": "いつもどおり"}


def test_a_word_written_in_kana_alone_reads_as_itself():
    # not its lemma's kana (それじゃ, もの, とおり)
    sent = _readings_sent([("それじゃ", "ソレジャ"), ("物", "モノ"), ("通り", "トオリ")])
    assert sent == {"それじゃ": "それじゃあ", "物": "もん", "通り": "どおり"}


def test_a_laugh_and_a_gasp_get_no_card():
    # the sample's くくっ、面白くなってきた。 and ウッ、頭が痛い…… — a laugh and a gasp (the tagger's foreign name ウッ) are
    # sounds, never words (analyzer § Sounds are no words): listed or not, no card is made for them
    sent = _readings_sent([("くくく", "ククク"), ("ウッ-外国", "ウッ"), ("ウッ", "ウッ"), ("通り", "トオリ")])
    assert sent == {"通り": "どおり"}


def test_mining_every_new_word_of_a_scene_makes_no_card_for_its_sighs_laughs_and_fillers():
    # utterances_sample.srt mined whole (every word new): ほっ, なっ (the tagger's なあ), エヘヘ, ふふっ, あははは, えっと
    # (cut えっ + と in the scene's text), あのー and え？ get no card; the words beside them, the real interjections
    # (ありがとう, うん, ええ, はい, ねえ, くそ) and the words a sound looks like (ほっと, 成る) do; a katakana word's
    # card reads in hiragana as Anki Miner writes readings (ドキドキ: どきどき)
    loaded = phrases.load()
    if loaded is None:
        pytest.skip("no phrase data in this build")
    read, tokens = _read(UTTERANCES)
    words = _by_word(_every_word(read, tokens, "ja", _known(), phrase_set=loaded))
    assert not {"ほっ", "なあ", "えへ", "ふふ", "あはは", "えっ", "えーと", "あの"} & set(words)
    assert {"良い", "なんで", "有り難う", "内緒", "件", "うん", "ええ", "はい", "ねえ", "くそ", "ほっと", "成る"} <= set(words)
    assert words["どきどき"]["front_reading"] == "どきどき"


def test_an_iteration_mark_is_no_sound_of_its_own_so_its_word_keeps_the_dictionarys_kana(tmp_path):
    # review #1: こゝろ and the name いすゞ are written in kana, but ゝ / ゞ read as the kana before them — sent as
    # written, the card's reading would hold a mark, not a sound
    path = _srt(tmp_path, [(1, 3, "こゝろが痛む。"), (4, 6, "いすゞの車に乗った。")])
    read, tokens = _read(path)
    found, _new = pick.occurrences(read, tokens, "ja", _known())
    sent = {o.key[0]: pick.front_reading(o, o.key, "ja") for o in found}
    assert sent["心"] == "こころ" and sent["イスズ"] == "いすず"


def test_a_name_keeps_its_reading_and_nihon_reads_as_people_say_it(tmp_path):
    sent = _readings_sent([("タチカワ", "タチカワ"), ("日本", "ニッポン")])
    assert sent == {"タチカワ": "たちかわ", "日本": "にほん"}     # UniDic's 日本 is ニッポン
    path = _srt(tmp_path, [(1, 3, "日本人って本当に親切だね。")])
    read, tokens = _read(path)
    words = _by_word(pick.pick(read, tokens, "ja", _known(), mode="unknown"))
    assert words["日本人"]["front_reading"] == "にほんじん"          # a join's own reading, as before


PHRASE_FRONT = os.path.join(RESOURCES, "ja", "phrase_front", "phrase_front_sample.srt")


def test_set_phrase_front_from_a_potential_form_is_the_rows_own():
    # A set phrase said in a potential or ra-nuki form (顔を出せなかった, 胸を張れる, 面倒を見れない) names its card by the
    # phrase's dictionary form, as a single word's card does (`_by_lemma`: 行ける → 行く) — never 顔を出せる: a card named
    # by the potential was a second card for the same row once a later line said 顔を出す (the has-card test reads
    # the front, the row's Word and its spelling, none of them 顔を出せる)
    loaded = phrases.load()
    if loaded is None:
        pytest.skip("no phrase data in this build")
    read, tokens = _read(PHRASE_FRONT)
    found, _new = pick.occurrences(read, tokens, "ja", _known(), phrase_set=loaded)
    fronts = {}
    for o in found:
        if o.phrase:
            fronts.setdefault(o.phrase.display, []).append((o.front, o.surface))
    assert fronts["顔を出す"] == [("顔を出す", "顔を出せ"), ("顔を出す", "顔を出す"), ("顔を出す", "顔を出し")]
    assert fronts["胸を張る"] == [("胸を張る", "胸を張れる")]
    assert fronts["面倒を見る"] == [("面倒を見る", "面倒を見れ")]
    assert fronts["気をつける"] == [("気をつける", "気をつけ")]       # 付ける is its own verb: as before


def _sample_lines(*numbers):
    """The phrase-front sample's lines `numbers` (1-based), each on its own cue: [(start, end, text)]."""
    texts = [line for line in open(PHRASE_FRONT, encoding="utf-8").read().splitlines()
             if line.strip() and not line.strip().isdigit() and "-->" not in line]
    return [(3 * k + 1, 3 * k + 3, texts[n - 1]) for k, n in enumerate(numbers)]


def test_a_card_named_by_the_phrases_dictionary_form_holds_every_form_of_it(tmp_path):
    # the card made from 顔を出せなかった alone is named 顔を出す (its reading the row's), so a later episode that says
    # 顔を出す / 顔を出した finds the row carded (has-card) — no second card for it (with 顔を出せる it found none)
    loaded = phrases.load()
    if loaded is None:
        pytest.skip("no phrase data in this build")
    face = loaded.entry(loaded.of_word("顔を出す"))
    listed = {(face.word, face.reading): 0}
    read, tokens = _read(_srt(tmp_path, _sample_lines(1), "potential.ja.srt"))
    (word,) = pick.pick(read, tokens, "ja", _known(), mode="list", listed=listed, phrase_set=loaded)["words"]
    assert word["sent"] == ["顔を出す"] and word["front_reading"] == "かおをだす" and word["surface"] == "顔を出せ"
    read, tokens = _read(_srt(tmp_path, _sample_lines(4, 5), "later.ja.srt"))
    chosen = pick.pick(read, tokens, "ja", _known(), mode="list", listed=listed, phrase_set=loaded,
                       carded=set(word["sent"]))
    assert not chosen["words"]
    assert [(w["word"], w["reason"]) for w in chosen["not_offered"]] == [(face.word, "has-card")]


def test_a_card_named_by_a_potential_before_still_holds_its_phrase(tmp_path):
    # a card made before the rule is named 顔を出せる: a line saying 顔を出せなかった (now named 顔を出す) still finds it
    # carded, as it did — while 顔を出す / 顔を出した alone never named anything 顔を出せる, so those stay as they were
    loaded = phrases.load()
    if loaded is None:
        pytest.skip("no phrase data in this build")
    face = loaded.entry(loaded.of_word("顔を出す"))
    listed = {(face.word, face.reading): 0}
    read, tokens = _read(_srt(tmp_path, _sample_lines(4, 1), "again.ja.srt"))
    chosen = pick.pick(read, tokens, "ja", _known(), mode="list", listed=listed, phrase_set=loaded,
                       carded={"顔を出せる"})
    assert not chosen["words"] and [w["reason"] for w in chosen["not_offered"]] == ["has-card"]
    read, tokens = _read(_srt(tmp_path, _sample_lines(4, 5), "later.ja.srt"))
    (word,) = pick.pick(read, tokens, "ja", _known(), mode="list", listed=listed, phrase_set=loaded,
                        carded={"顔を出せる"})["words"]
    assert word["sent"] == ["顔を出す"]


def test_named_before_is_only_a_renamed_potentials_old_name():
    found_in = phrases.PhraseSet([["顔|を|出す", "カオ|ヲ|ダス", "cgc", "顔を出す", "カオヲダス"]])
    face = found_in.entry(0)
    head = [["顔", "カオ", "顔", "顔"], ["を", "ヲ", "を", "を"]]
    assert phrases.named_before(head + [["出す", "ダス", "出せ", "出せる"]], 0, 3, face) == "顔を出せる"
    assert phrases.named_before(head + [["出す", "ダス", "出し", "出す"]], 0, 3, face) is None


def test_a_chinese_pick_has_no_set_phrase_fronts():
    # set phrases are Japanese only (the phrase data is JMdict's): a Chinese line's words stay single words even with
    # the phrase table handed in, so the Japanese front rule moves nothing there
    loaded = phrases.load()
    if loaded is None:
        pytest.skip("no phrase data in this build")
    read = cues.read(NIGHT_MARKET, "zh")
    chosen = pick.pick(read, cues.tokens(read, "zh", script="s"), "zh", _known("我", "的", "是"), mode="unknown",
                       phrase_set=loaded)
    assert chosen["words"] and all(w["kind"] == "word" for w in chosen["words"])


def test_a_phrase_spelling_that_cant_be_lined_up_with_its_row_keeps_the_rows_reading():
    # でかい声 beside the row's デカ声: 声 reads ゴエ only inside デカ声, so the row's reading stands; no node needed
    from types import SimpleNamespace
    occurrence = SimpleNamespace(front="でかい声", phrase=SimpleNamespace(display="デカ声"),
                                 token=SimpleNamespace(node=None))
    assert pick.front_reading(occurrence, ("でかい声", "デカゴエ"), "ja") == "でかごえ"
    assert pick.front_reading(occurrence, ("でかい声", "デカゴエ"), "zh") is None


def test_the_homograph_guard_keeps_word_out_when_the_episode_writes_it(tmp_path):
    # いい's Word is 良い; with 良い written in the episode, sending 良い could make that line's card instead
    path = _srt(tmp_path, [(1, 3, "それはいいね。"), (4, 6, "天気が良い日は散歩する。")])
    read, tokens = _read(path)
    words = _by_word(pick.pick(read, tokens, "ja", _known("其れ", "は", "ね", "が", "日", "為る"), mode="unknown"))
    assert words["良い"]["sent"] in (["良い"], ["いい"])           # never both: the episode spells 良い


def test_a_written_out_line_is_chosen_over_a_kana_only_one(tmp_path):
    path = _srt(tmp_path, [(1, 3, "やくそくしたよね。"), (4, 6, "約束は守るよ。")])
    read, tokens = _read(path)
    words = _by_word(pick.pick(read, tokens, "ja", _known("為る", "た", "よ", "ね", "は", "守る"), mode="unknown"))
    assert words["約束"]["line_start"] == 4.0 and words["約束"]["surface"] == "約束"


# --------------------------------------------------------------------------- #
# The line
# --------------------------------------------------------------------------- #
def test_a_line_no_other_word_took_comes_first_and_a_word_with_no_other_waits(tmp_path):
    # CARDS-1213 (the learner's ruling, 2026-12-13): one card per line — it was a preference, and 「ギブアンドテイクだ」
    # made three cards (ギブ, アンド, テイク) of one line. A word whose every line here is taken now waits for a line of
    # its own (`line-taken`: said in the job's "left out", never a refusal)
    path = _srt(tmp_path, [(1, 3, "延長と貸し出し。"), (4, 6, "延長します。")])
    read, tokens = _read(path)
    listed = {("貸し出し", "カシダシ"): 0, ("延長", "エンチョウ"): 1}
    words = _by_word(pick.pick(read, tokens, "ja", _known("と", "為る", "ます"), mode="list", listed=listed))
    assert words["貸し出し"]["line_start"] == 1.0           # its only line
    assert words["延長"]["line_start"] == 4.0               # not the line 貸し出し took
    path = _srt(tmp_path, [(1, 3, "延長と貸し出し。")], "one-line.srt")
    read, tokens = _read(path)
    got = pick.pick(read, tokens, "ja", _known("と"), mode="list", listed=listed)
    assert list(_by_word(got)) == ["貸し出し"] and _by_word(got)["貸し出し"]["line_start"] == 1.0
    assert [(w["word"], w["reason"], w["why"]) for w in got["not_offered"]] == [
        ("延長", "line-taken", pick.REASONS["line-taken"])], "no other line: it waits, never shares"
    everything = pick.pick(read, tokens, "ja", _known("と"), mode="unknown")
    assert len(everything["words"]) == 1 and everything["words"][0]["line_start"] == 1.0, \
        "*every new word* too (ONE-LINE, Sonic 2026-12-17: it was a preference there)"
    assert [(n["reason"]) for n in everything["not_offered"]] == ["line-taken"]


def test_a_line_another_words_card_holds_in_its_expansion_is_taken_too(tmp_path):
    # the card of 小説 runs on into the next line (「この小説を」 → 「延長して読む。」): that line is its sentence too
    path = _srt(tmp_path, [(1, 2, "この小説を"), (2, 3, "延長して読む。")])
    read, tokens = _read(path)
    listed = {("小説", "ショウセツ"): 0, ("延長", "エンチョウ"): 1}
    got = pick.pick(read, tokens, "ja", _known("此の", "を", "為る", "て", "読む"), mode="list", listed=listed)
    assert _by_word(got)["小説"]["line_expansion"] == [0, 1], "the setup: one card holds both lines"
    assert "延長" not in _by_word(got) and got["not_offered"][0]["reason"] == "line-taken"


def test_a_lines_other_new_words_are_counted_over_what_its_card_holds(tmp_path):
    # Intent review #2: 小説's first line runs into a line holding 延長, so its card would hold two new words
    path = _srt(tmp_path, [(1, 2, "この小説を"), (2, 3, "延長して読む。"), (10, 12, "小説は面白い。")])
    read, tokens = _read(path)
    known = _known("此の", "を", "為る", "て", "読む", "は", "面白い")
    words = _by_word(pick.pick(read, tokens, "ja", known, mode="unknown"))
    assert words["小説"]["line_start"] == 10.0 and words["小説"]["other_new"] == 0
    assert set(_by_word(pick.pick(read, tokens, "ja", known, mode="i1"))) == {"小説"}


def test_a_word_read_through_known_words_and_an_ignored_name_are_no_new_words(tmp_path):
    # Intent review #3: the one learning rule (LearningView) and Ignore names decide what's new in a line
    path = _srt(tmp_path, [(1, 3, "上杉さんの図書館。")])
    read, tokens = _read(path)
    known = _known("さん", "の")
    plain = _by_word(_every_word(read, tokens, "ja", known))
    assert plain["図書館"]["other_new"] >= 1                     # the name is a new word in the line
    names_off = _by_word(_every_word(read, tokens, "ja", known, ignore_names=True,
                                   readable=lambda key: key[0] == "図書館"))
    assert names_off["図書館"]["other_new"] == 0


def test_line_expansion_takes_the_lines_a_sentence_runs_across():
    read, tokens = _read(EPISODE)
    words = _by_word(_every_word(read, tokens, "ja", _known()))
    assert words["小説"]["line_expansion"] == [0, 1]        # …読んでから→ runs into また返しに来ます。
    assert words["返し"]["line_expansion"] == [1, 0]
    assert words["延長"]["line_expansion"] == [0, 0]        # a finished line on its own


def test_line_expansion_stops_at_two_lines_and_at_a_gap(tmp_path):
    path = _srt(tmp_path, [(1, 2, "昨日は"), (2, 3, "駅前の"), (3, 4, "本屋で"), (4, 5, "小説を"), (5, 6, "買った。"),
                           (20, 21, "それから"), (25, 26, "帰った。")])
    read = cues.read(path, "ja")
    assert pick.line_expansion(read, 2) == [2, 2]           # at most 2 each side
    assert pick.line_expansion(read, 0) == [0, 2]
    assert pick.line_expansion(read, 5) == [0, 0]           # 「それから」 runs on, but 4 s later: no
    assert pick.line_expansion(read, 4) == [2, 0]


@pytest.mark.parametrize("text, done", [("行くぞ。", True), ("本当？", True), ("待って…", True), ("「行くぞ」", True),
                                        ("読んでから→", False), ("それでしたら", False), ("我觉得，", False), ("", False)])
def test_a_line_is_finished_by_its_last_mark(text, done):
    assert pick.finished(text) is done


def test_each_word_says_its_lines_start_and_end_in_seconds():
    read, tokens = _read(EPISODE)
    words = _by_word(_every_word(read, tokens, "ja", _known()))
    assert (words["延長"]["line_start"], words["延長"]["line_end"]) == (116.4, 120.8)


# --------------------------------------------------------------------------- #
# Set phrases and the predicted classes
# --------------------------------------------------------------------------- #
def test_a_set_phrase_on_the_list_goes_by_its_own_words_never_its_lemmas():
    loaded = phrases.load()
    if loaded is None:
        pytest.skip("no phrase data in this build")
    read, tokens = _read(PHRASES)
    index = loaded.of_word("腑に落ちる")
    phrase = loaded.entry(index)
    listed = {(phrase.word, phrase.reading): 0}
    chosen = pick.pick(read, tokens, "ja", _known(), mode="list", listed=listed, phrase_set=loaded)
    (word,) = chosen["words"]
    assert word["kind"] == "phrase" and word["predicted_class"] == "IS-P5"
    assert len(word["sent"]) == 1 and word["sent"][0].startswith("腑に落ち")


def test_the_predicted_class_says_why_anki_miner_may_miss_a_word():
    read, tokens = _read(SAMPLE)
    words = _by_word(_every_word(read, tokens, "ja", _known()))
    assert words["から"]["predicted_class"] == "IS-P9"               # grammar (a one-character one, だ, is never offered)
    assert words["ハヤカワ"]["predicted_class"] == "IS-P2"           # a name
    assert words["家庭教師"]["predicted_class"] == "IS-P5"           # a word only Surasura joins
    assert words["色々"]["predicted_class"] == "IS-P1"               # a kana-only noun or adverb
    assert words["反応"]["predicted_class"] is None


def test_word_never_goes_when_another_words_card_front_is_word(tmp_path):
    # Review #1: 帰る's Word is 返る; 返って on another line has 返る as its card front, so naming 返る would cut a
    # second card from that line
    path = _srt(tmp_path, [(1, 3, "早く帰って！"), (4, 6, "返事が返ってこない。")])
    read, tokens = _read(path)
    words = _by_word(pick.pick(read, tokens, "ja", _known("早い", "て", "が", "来る", "ない", "返事"), mode="unknown"))
    for word in words.values():
        assert "返る" not in word["sent"][1:], word


def test_with_anki_up_a_card_deleted_since_the_last_sync_no_longer_blocks_its_word(monkeypatch):
    # Intent review #1: the backlog's keys count only while their notes are still in Anki; a new note is read
    from app import anki_connect, anki_sync
    monkeypatch.delenv("SURASURA_NO_ANKI_SYNC", raising=False)
    monkeypatch.setattr(anki_sync, "load_backlog", lambda lang: {"notes": {
        "5": {"word": "用紙", "keys": ["用紙"]}, "6": {"word": "延長", "keys": ["延長"]}}})
    monkeypatch.setattr(anki_sync, "backlog_keys", lambda lang, saved=None: {"用紙", "延長"})
    monkeypatch.setattr(anki_sync, "_read_known_file", lambda lang: (None, None))
    monkeypatch.setattr(anki_connect, "probe", lambda url, timeout=5, required=(): {"ok": True})
    monkeypatch.setattr(anki_connect, "find_notes", lambda url, query: [6, 9])      # 5 deleted, 9 new
    monkeypatch.setattr(anki_connect, "notes_info", lambda url, ids: [
        {"noteId": 9, "fields": {"Expression": {"value": "図書カード", "order": 0}}}])
    settings = {"anki_sync_decks": {"ja": ["日本語"]}, "anki_sync_fields": {"ja": []},
                "anki_connect_url": "http://127.0.0.1:8765"}
    keys, source = pick.carded("ja", settings)
    assert source == "anki" and {"延長", "図書カード"} <= keys and "用紙" not in keys     # (and its kana fold)
    # Anki closed: the backlog as the last sync saved it
    monkeypatch.setattr(anki_connect, "probe", lambda url, timeout=5, required=(): {"ok": False})
    assert pick.carded("ja", settings) == ({"用紙", "延長"}, "backlog")


def test_a_grammar_expressions_row_follows_send_grammar_a_set_phrase_always_goes():
    """かもしれない is a grammar expression's row (phrases.Phrase.grammar, ENGINE 38): with "Send grammar words" off it
    is held back as grammar, as a grammar word is; 腑に落ちる, a set phrase, goes either way."""
    loaded = phrases.load()
    if loaded is None:
        pytest.skip("no phrase data in this build")
    read, tokens = _read(PHRASES)
    may, gut = (loaded.entry(loaded.of_word(word)) for word in ("かも知れるない", "腑に落ちる"))
    assert may.grammar and not gut.grammar
    listed = {(may.word, may.reading): 0, (gut.word, gut.reading): 1}
    on = pick.pick(read, tokens, "ja", _known(), mode="list", listed=listed, phrase_set=loaded)
    assert [w["word"] for w in on["words"]] == [may.word, gut.word]
    assert on["words"][0]["kind"] == "phrase" and on["words"][0]["sent"][0].startswith("かもしれな")
    off = pick.pick(read, tokens, "ja", _known(), mode="list", listed=listed, phrase_set=loaded, send_grammar=False)
    assert [w["word"] for w in off["words"]] == [gut.word]
    assert [(n["word"], n["reason"]) for n in off["not_offered"]] == [(may.word, "grammar")]


# --------------------------------------------------------------------------- #
# A line where a cut file's timing is unsure (Tsu-U: tsubasa 0.1.12's `undetermined`)
# --------------------------------------------------------------------------- #
def _cut_episode(tmp_path):
    """Lines of a broadcast episode re-timed in two parts: the scene before the opening song, a line tsubasa can't
    place on either side of the cut (it starts inside the span, 70-160 s), and the scene after."""
    return _srt(tmp_path, [
        (60.0, 63.4, "当たり前の配慮が住みよい世界を作るんだ。"),
        (63.5, 65.8, "ご高説ありがとう。"),
        (100.0, 104.0, "この船は魔法使いしか乗れないよ。"),
        (161.0, 164.6, "魔法使いの証しを持たない者は通せないよ。"),
        (165.0, 167.5, "ここは遊び場じゃないぞ！"),
    ])


def test_a_word_said_only_where_a_cuts_timing_is_unsure_waits(tmp_path):
    """Based on Mattias's report (Tsubasa-sync #2): a card cut from a line inside tsubasa's undetermined span played
    the next scene. The word said nowhere else isn't sent — its own reason, so it waits for another episode."""
    read, tokens = _read(_cut_episode(tmp_path))
    chosen = pick.pick(read, tokens, "ja", _known(), mode="unknown", unsure=[(70.0, 160.0)])
    reasons = {n["word"]: n["reason"] for n in chosen["not_offered"]}
    assert reasons.get("船") == "unsure", reasons
    assert "船" not in _by_word(chosen)
    assert pick.REASONS["unsure"]
    # every card is cut from a line outside the span
    assert all(not 70.0 < w["line_start"] < 160.0 for w in chosen["words"]), chosen["words"]


def test_a_word_said_again_outside_the_span_takes_that_line(tmp_path):
    read, tokens = _read(_cut_episode(tmp_path))
    known = lambda key: key[0] != "魔法使い"                # noqa: E731 — the one new word: its two lines tie
    plain = _by_word(pick.pick(read, tokens, "ja", known, mode="unknown"))
    assert plain["魔法使い"]["line_start"] == pytest.approx(100.0)       # its first line, without the span
    sent = _by_word(pick.pick(read, tokens, "ja", known, mode="unknown", unsure=[(70.0, 160.0)]))
    assert sent["魔法使い"]["line_start"] == pytest.approx(161.0)


def test_no_span_and_a_span_with_no_line_in_it_change_nothing(tmp_path):
    """tsubasa 0.1.12 places most breaks in the silence between two lines: a span there holds no line, and every
    card is the one it would be without it (an uncut file has no span at all)."""
    read, tokens = _read(_cut_episode(tmp_path))
    plain = pick.pick(read, tokens, "ja", _known(), mode="unknown")
    assert pick.pick(read, tokens, "ja", _known(), mode="unknown", unsure=[(66.0, 99.5)]) == plain
    assert pick.pick(read, tokens, "ja", _known(), mode="unknown", unsure=()) == plain
    # a line starting exactly on an edge is surely on its side: the span's edges are a line's end and a line's start
    assert pick.pick(read, tokens, "ja", _known(), mode="unknown", unsure=[(65.8, 100.0)]) == plain


def test_a_card_holding_a_line_inside_the_span_is_not_cut(tmp_path):
    """A card holds its line and the lines its expansion adds (IS:268): one of those inside the span makes the clip
    unsure too, so the word takes a card whose lines are all outside — or waits."""
    path = _srt(tmp_path, [
        (60.0, 61.6, "図書館の"),                       # runs on: the card adds the next line
        (61.7, 64.5, "延長用紙を出してください。"),
        (161.0, 164.0, "図書館は九時に閉まります。"),
    ])
    read, tokens = _read(path)
    known = lambda key: key[0] != "図書館"                   # noqa: E731
    plain = pick.pick(read, tokens, "ja", known, mode="unknown")
    first = _by_word(plain)["図書館"]
    assert first["line_start"] == pytest.approx(60.0) and first["line_expansion"] == [0, 1], first
    # the span starts after the card's own line, before the line its expansion adds
    sent = _by_word(pick.pick(read, tokens, "ja", known, mode="unknown", unsure=[(61.65, 160.0)]))
    assert sent["図書館"]["line_start"] == pytest.approx(161.0)


def test_the_line_on_a_spans_edge_is_outside_after_the_files_rounding(tmp_path):
    """Tsu-U review: the span's edges are a line's end and start as tsubasa computed them, unrounded; the written
    .srt keeps ms, so the first line after the cut can land half a ms inside. Within 10 ms of an edge: outside."""
    read, tokens = _read(_cut_episode(tmp_path))
    plain = pick.pick(read, tokens, "ja", _known(), mode="unknown")
    # the lines at 65.8 (an end) and 100.0 (a start) on edges unrounded by a hair
    assert pick.pick(read, tokens, "ja", _known(), mode="unknown", unsure=[(65.7996, 100.0005)]) == plain
    # 11 ms inside is inside
    held = pick.pick(read, tokens, "ja", _known(), mode="unknown", unsure=[(65.8, 100.011)])
    assert {n["word"]: n["reason"] for n in held["not_offered"]}.get("船") == "unsure"


def test_a_word_drawn_out_with_a_wave_dash_no_dictionary_lists_is_asked_for_without_it(tmp_path):
    # #817: the tagger reads ～ as ー, and no dictionary lists ぐぐーっと or バイバーイ: Anki Miner found no definition.
    # Where the tagger reads the stretched spelling as no one word, the front drops the dash (ぐぐっと, バイバイ); a
    # stretched spelling it reads as one word is a dictionary's and stays (うーん 'hmm' — うん is 'yes'; おーい, ずーっと);
    # a conjugated word goes by its dictionary form as before (すご～い is 凄い).
    path = _srt(tmp_path, [(1, 3, "ぐぐ～っと背中を伸ばした。"), (4, 6, "じゃあね、バイバ～イ！"), (7, 9, "う～ん、どうしようかな。"),
                           (10, 12, "お～い、こっちだよ！"), (13, 15, "ず～っと待ってたんだから。"), (16, 18, "この景色、すご～い！")])
    _read_, tokens = _read(path)
    fronts = {t.written: pick.card_front(t) for t in tokens if "～" in (t.written or "")}
    assert fronts == {"ぐぐ～っと": "ぐぐっと", "バイバ～イ": "バイバイ", "う～ん": "うーん", "お～い": "おーい",
                      "ず～っと": "ずーっと", "すご～い": "凄い"}


def test_a_wave_dash_between_digits_or_at_a_words_edge_stays():
    # A range (1～2) is no stretch; nor is a dash with kana on one side only (～さん). Neither asks the tagger.
    for written in ("1～2", "～さん", "あ～", "", None):
        assert pick._unstretched(written) is None, written
    assert pick._unstretched("ぐぐ〜っと") == "ぐぐっと"            # the wave dash 〜 (U+301C) as ～ (U+FF5E)
