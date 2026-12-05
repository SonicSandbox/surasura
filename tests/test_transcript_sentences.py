"""Real sentences in a YouTube transcript whose captions carry no punctuation (SENTENCES-1, ENGINE 59 / SCHEMA 36).

The downloader joins a video's captions with spaces, one line, and a space ends no sentence: Japanese auto captions
uploaded before 2025 (YouTube punctuates the ones since) and Chinese creators' own captions have no 。！？, so such a
video read as ONE sentence of thousands of words — no example sentence (they stop at 150 characters), no i+1. The
reader (analyzer.extract_text → transcript_sentences) now cuts a downloaded transcript's stretch with no terminator
longer than 100 characters where its sentences end: Japanese auto captions by grammar and the caption joins, any
other kind (and Chinese) at each caption join as a subtitle's cue is closed (a comma runs on). Everything else — a
punctuated transcript, a short stretch, a text that is no transcript, the timestamped format — reads as before.

The transcripts in Test Resources (ja/zh `sentences/`: outside the top level the store tests' names are read from) are written for these tests in the shape the downloader writes (auto_captions_*.txt,
creator_captions_transcript.txt).
"""
import os

import pytest

from app import analyzer


@pytest.fixture(autouse=True)
def _sanitized():
    analyzer.SANITIZE_JA = True         # as every Japanese run sets it (conftest restores the global)


def _header(kind, title="動画タイトル [Xk3Tq9Lm2Pz]"):
    return "\n".join([title, "チャンネル | 2023-06-12 | 8:41", f"Captions: {kind}",
                      "https://www.youtube.com/watch?v=Xk3Tq9Lm2Pz", "", "-" * 60, ""])


def _sentences(path, language="ja"):
    """The sentences a Generate reads from the file at `path` (extract_text, then the language's tokenizer)."""
    tokenizer = analyzer.JapaneseTokenizer() if language == "ja" else analyzer.ChineseTokenizer()
    return [s for s, _tokens in tokenizer.tokenize_sentences(analyzer.extract_text(str(path), language, {}))]


def _write(tmp_path, text, name="動画 [Xk3Tq9Lm2Pz].txt", newline="\n"):
    path = tmp_path / name
    with open(path, "w", encoding="utf-8", newline=newline) as f:
        f.write(text)
    return path


# --- Japanese auto captions: grammar + the caption joins ---------------------------------------------------------- #
def test_unpunctuated_japanese_auto_captions_read_as_many_sentences_cut_by_their_grammar(ja_resources_dir):
    # One sentence of ~290 characters before; now each polite ending (思います, します, ですよね) closes one
    sentences = _sentences(os.path.join(ja_resources_dir, "sentences", "auto_captions_transcript.txt"))
    assert len(sentences) >= 10
    for whole in ("親子丼の作り方を紹介したいと思います", "玉ねぎは薄切りにします", "ここで鶏肉を入れます",
                  "卵は半熟ぐらいが一番おいしいですよね", "うんいい匂いがしてきました"):
        assert whole in sentences
    assert max(map(len, sentences)) < 60              # every one short enough to be an example (≤ 150)
    assert "".join(sentences) == "".join(analyzer.strip_text_conventions(
        open(os.path.join(ja_resources_dir, "sentences", "auto_captions_transcript.txt"), encoding="utf-8").read()).split())


def test_the_old_reading_was_one_sentence_so_the_rule_is_what_cuts_it(ja_resources_dir, monkeypatch):
    # Why the rule exists: with it off the whole video is one sentence
    monkeypatch.setattr(analyzer, "transcript_sentences", lambda text, kind, language="ja": text)
    assert len(_sentences(os.path.join(ja_resources_dir, "sentences", "auto_captions_transcript.txt"))) == 1


def test_a_punctuated_auto_transcript_reads_exactly_as_before(ja_resources_dir, monkeypatch):
    # YouTube punctuates auto captions uploaded since 2025: every stretch is under the gate, nothing moves
    path = os.path.join(ja_resources_dir, "sentences", "auto_captions_punctuated.txt")
    now = _sentences(path)
    monkeypatch.setattr(analyzer, "transcript_sentences", lambda text, kind, language="ja": text)
    assert now == _sentences(path)
    assert now[1] == "今日はですね、家でできる簡単な親子丼の作り方を紹介したいと思います。"


def test_the_gate_a_stretch_of_100_characters_stays_one_sentence_101_is_cut():
    # The gate counts characters without the spaces; a caption join at 50 closes only once the stretch passes 100
    under = "あ" * 49 + "い " + "う" * 50                     # 100 characters and a join
    over = "あ" * 49 + "い " + "う" * 51                      # 101
    assert analyzer.transcript_sentences(under, "manual", "ja") == under
    assert analyzer.transcript_sentences(over, "manual", "ja") == "あ" * 49 + "い\n" + "う" * 51


def test_the_cut_keeps_the_text_verbatim_a_space_becomes_the_line_break():
    body = "今日はいい天気ですね 散歩に行きましょうか 公園に着きました 人がたくさんいます 子供たちが遊んでいます " \
           "すごく楽しそうですね 写真を撮ってもいいですか もちろんです ありがとうございます"
    body = body + " " + body                              # past the gate (100 characters)
    cut = analyzer.transcript_sentences(body, "native auto", "ja")
    assert cut.replace("\n", " ") == body                 # same length, same characters: only joins became breaks
    assert cut.split("\n")[:3] == ["今日はいい天気ですね", "散歩に行きましょうか", "公園に着きました"]


def test_an_attributive_form_ends_a_sentence_only_at_a_caption_join():
    # 見る before a noun is attributive: inside a caption it runs on (見る景色), at a join it closes (the measured rule)
    joined = " ".join(["ここから見る 景色はとてもきれいです"] * 6)
    inside = " ".join(["ここから見る景色はとてもきれいです"] * 6)
    assert "見る\n景色" in analyzer.transcript_sentences(joined, "native auto", "ja")
    assert "見る\n" not in analyzer.transcript_sentences(inside, "native auto", "ja")


def test_an_interjection_after_a_caption_join_opens_a_new_sentence():
    body = ("それで昨日はずっと家にいたんだけど はい 本当に何もしなかった 映画を見て ご飯を食べて 寝ただけ うん "
            "それがいちばん楽しかったかもしれない")
    body = body + " " + body                              # past the gate
    lines = analyzer.transcript_sentences(body, "native auto", "ja").split("\n")
    assert lines[:2] == ["それで昨日はずっと家にいたんだけど", "はい 本当に何もしなかった"]


# --- other kinds and Chinese: every caption join closes --------------------------------------------------------- #
def test_chinese_creator_captions_close_at_each_caption_and_a_comma_runs_on(zh_resources_dir):
    sentences = _sentences(os.path.join(zh_resources_dir, "sentences", "creator_captions_transcript.txt"), "zh")
    assert sentences[:4] == ["大家好", "欢迎回到我的频道", "今天我想跟大家聊一聊", "我是怎么开始学做饭的"]
    assert "其实一开始我什么都不会， 连鸡蛋都煎不好" in sentences      # the creator's comma: the caption runs on
    assert sentences[-1] == "我们下期再见"


def test_japanese_manual_and_auto_translated_captions_take_the_caption_rule_not_the_grammar():
    body = "今日は駅前の 新しいパン屋さんに 行ってきました 店内はすごく広くて 焼きたての香りが いっぱいでした " \
           "メロンパンとカレーパンを 買いました どちらもおいしかったです"
    body = body + " " + body                              # past the gate
    for kind in ("manual", "auto-translated"):
        assert analyzer.transcript_sentences(body, kind, "ja") == body.replace(" ", "\n")
    assert analyzer.transcript_sentences(body, "native auto", "ja") != body.replace(" ", "\n")


def test_chinese_auto_captions_if_ever_offered_take_the_caption_rule():
    body = "我们今天去了公园 天气特别好 小朋友们都在放风筝 我也买了一个 可是怎么也飞不起来 最后还是一个小朋友教我的 " \
           "真不好意思 下次我一定要自己学会 好了今天就到这里"
    body = body + " " + body                              # past the gate
    assert analyzer.transcript_sentences(body, "native auto", "zh") == body.replace(" ", "\n")


# --- what stays as before ----------------------------------------------------------------------------------------- #
def test_a_text_that_is_no_transcript_is_never_cut_however_long(tmp_path):
    # A book or a pasted text has no downloader header: its spaces are the author's
    body = "今日はいい天気ですね 散歩に行きましょうか 公園に着きました " * 5
    assert len(_sentences(_write(tmp_path, body, name="メモ.txt"))) == 1
    assert analyzer.transcript_sentences(body, None, "ja") == body


def test_empty_and_header_only_transcripts_read_as_nothing_without_an_error(tmp_path):
    assert _sentences(_write(tmp_path, _header("Japanese (native auto)"))) == []
    assert _sentences(_write(tmp_path, _header("Chinese (manual)") + "\n", name="空 [Zc8Wn4Rt7Qx].txt"), "zh") == []
    assert analyzer.transcript_sentences("", "native auto", "ja") == ""


def test_the_timestamped_format_one_caption_a_line_is_untouched(tmp_path):
    # With timestamps kept each caption is already its own line: no stretch passes the gate
    body = "[00:01:02] 今日はいい天気ですね\n[00:01:05] 散歩に行きましょうか\n[00:01:09] 公園に着きました"
    assert _sentences(_write(tmp_path, _header("Japanese (native auto)") + body + "\n")) == [
        "今日はいい天気ですね", "散歩に行きましょうか", "公園に着きました"]


def test_crlf_and_lf_transcripts_read_the_same_sentences(tmp_path, ja_resources_dir):
    text = open(os.path.join(ja_resources_dir, "sentences", "auto_captions_transcript.txt"), encoding="utf-8").read()
    lf = _sentences(_write(tmp_path, text, name="lf [Xk3Tq9Lm2Pz].txt"))
    crlf = _sentences(_write(tmp_path, text, name="crlf [Xk3Tq9Lm2Pz].txt", newline="\r\n"))
    assert lf == crlf and len(lf) >= 10


def test_the_token_store_reads_the_same_sentences_as_a_generate(ja_resources_dir):
    # One reader for every caller: the store reads extract_text with its facts ("captions" kept)
    path = os.path.join(ja_resources_dir, "sentences", "auto_captions_transcript.txt")
    facts = {}
    text = analyzer.extract_text(path, "ja", facts)
    assert facts["captions"] == "native auto"
    assert text.count("\n") >= 9


# --- the rule's edges, read straight off transcript_sentences ---------------------------------------------------- #
def test_a_manual_caption_ending_in_an_arrow_runs_on_into_the_next():
    # A creator's caption ending in → goes on in the next one, as a subtitle's cue does (close_cue): no end there,
    # while the other joins of the same stretch still close
    body = ("今日は皆さんと一緒に→ 京都の古いお寺を回っていきたいと思います 最初に来たのは清水寺です "
            "ここは観光客でいつもにぎやかな場所なんですが 朝早く来るととても静かです "
            "本堂からの景色を見てください 町全体が見渡せます 次は坂を下りて三年坂の方へ行ってみましょう")
    out = analyzer.transcript_sentences(body, "manual", "ja")
    assert "一緒に→ 京都の古いお寺" in out
    assert "最初に来たのは清水寺です\nここは観光客で" in out


def test_desu_kara_opens_a_sentence_after_a_polite_end():
    # です + から is a sentence opener (ですから: "so"): the polite end before it closes, though です is an auxiliary
    body = ("私はこの町で生まれて この町で育ったんです ですから町の人はみんな昔からの知り合いなんですよ "
            "商店街の八百屋さんも魚屋さんも 小さい頃からずっと私のことを知っています 今日はそんな町を案内していきます "
            "まずは駅前の古い喫茶店から行ってみましょう")
    out = analyzer.transcript_sentences(body, "native auto", "ja")
    assert "育ったんです\nですから町の人は" in out


def test_an_interjection_the_tagger_files_as_an_adverb_still_opens_a_sentence():
    # まあ after a noun at a caption join: UniDic reads it as an adverb (副詞), not an interjection — the rule's list
    # of interjections (by lemma) still opens a sentence there
    body = ("この店は駅の近くにある小さな定食屋さんで 看板に大きく書いてあるのはお店の名前 まあ そうなんだけど "
            "今日は焼き魚の定食を頼んでみることにしました ご飯と味噌汁はおかわりが自由なのもうれしいポイントです "
            "お店の中はお昼時なのでかなり混んでいます")
    out = analyzer.transcript_sentences(body, "native auto", "ja")
    assert "お店の名前\nまあ" in out


def test_mashou_and_kudasai_end_a_sentence_but_a_plain_volitional_does_not():
    # The polite volitional ましょう and ください close a sentence when the next word can open one; a plain volitional
    # (行こう) or another imperative is not an end of its own (the ruling took these two only)
    body = ("今日は公園を散歩しています 天気がいいので人がたくさんいますね じゃあベンチに座りましょう "
            "ここから見る景色はとてもきれいです 皆さんもぜひ一度来てみてください それでは池の方に行こう "
            "そこには大きな鯉がたくさん泳いでいるんですよ")
    out = analyzer.transcript_sentences(body, "native auto", "ja")
    assert "ベンチに座りましょう\nここから見る景色" in out
    assert "来てみてください\nそれでは池の方に" in out
    assert "池の方に行こう そこには" in out
