"""A book's card sentence is the sentence that holds the word (Michi-BS, Mattias's field report: a card of
カラフル took a 241-character 「…」 speech where Surasura had named one 33-character sentence of it).

Anki Miner's splitter never ends a sentence inside 「…」, so a long speech is one of its units, and the card took the
whole unit. Surasura names the sentence (`line_text`, the analyzer's split, 。！？ inside 「」 included); Anki Miner's
side of the cure (Mattias's PR 0xzerolight/anki_miner#148) cuts the unit around a `line_text` it holds EXACTLY. So the
sentence Surasura sends must be: one sentence, an exact piece of the paragraph as the book writes it (its inner spaces
kept; only line breaks and the paragraph's indent out), and clean — a quote mark the split left with no partner at the
sentence's start or end dropped (「おれは…好い。 → おれは…好い。), which keeps it an exact piece. And, PROVISIONAL (a
lean): a book's word is cut from a sentence within the learner's *Length* (logic.context min_chars /
preferred_max_chars, and *Never longer than*'s max_chars: based on the approach in #372 by Mattias) when it has one
there — a longer or shorter one only later, never cut short. Video and audio cards
keep the card-line rules (Michi-CL) unchanged.

What a wrong answer would cost: the learner's book cards carry a paragraph-sized sentence (Mattias's report), a stray
「 or 」 on every seventh card, or a sentence Anki Miner can't find exactly (the whole speech again). Real text:
芥川龍之介「杜子春」 (public domain, `Test Resources/ja/books/toshisyun_book.txt`) and the suite's `placed_episode.srt`.
"""
import os
import re
from types import SimpleNamespace

import pytest

from app import cues
from app.cli import verbs
from app.connect import pick, runfile

RESOURCES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Test Resources")
# a folder of its own: test_library_store_support.names makes the store tests' file names from every .txt beside
# the others, so a new one there changes their random library
BOOK = os.path.join(RESOURCES, "ja", "books", "toshisyun_book.txt")
EPISODE = os.path.join(RESOURCES, "ja", "placed_episode.srt")
# 鉄冠子's speech: one paragraph, one 「…」, five sentences — one unit for Anki Miner
SPEECH = ("「おれはこれから天上へ行つて、西王母に御眼にかかつて来るから、お前はその間ここに坐つて、おれの帰るのを待つてゐるが好い。"
          "多分おれがゐなくなると、いろいろな魔性が現れて、お前をたぶらかさうとするだらうが、たといどんなことが起らうとも、"
          "決して声を出すのではないぞ。もし一言でも口を利いたら、お前は到底仙人にはなれないものだと覚悟をしろ。好いか。"
          "天地が裂けても、黙つてゐるのだぞ。」")
OPENERS, CLOSERS = "「『（", "」』）"


def _paragraphs(path):
    """The book's paragraphs as Anki Miner holds them: each line, its indent and ends out."""
    with open(path, encoding="utf-8") as f:
        return [line.strip().lstrip("　") for line in f.read().splitlines() if line.strip()]


def _cut(paragraphs, needle):
    """Anki Miner's cut (PR #148, `runs.cut_at_named_lines`): the unit holding `needle` exactly becomes the text
    before, the needle and the text after -> the card's sentence, or the whole unit when nothing holds it exactly."""
    for unit in paragraphs:
        if needle in unit:
            return needle
    return next((u for u in paragraphs if "".join(needle.split()) in "".join(u.split())), None)


def _lone(text):
    """The quote marks of `text` with no partner inside it."""
    stack, lone = [], []
    for i, ch in enumerate(text):
        if ch in OPENERS:
            stack.append(i)
        elif ch in CLOSERS:
            if stack and OPENERS.index(text[stack[-1]]) == CLOSERS.index(ch):
                stack.pop()
            else:
                lone.append(i)
    return lone + stack


def _book_words():
    read, tokens = cues.reading(BOOK, "ja")
    return read, tokens, pick.pick(read, tokens, "ja", lambda key: False, mode="unknown")["words"]


def test_a_word_in_a_long_quoted_speech_is_named_by_its_own_sentence_without_a_stray_quote_mark():
    # why: Mattias's report — the speech is one unit for Anki Miner, so the sentence Surasura names is all the card
    # can be cut to; with a 「 the split left behind, every first sentence of a speech would carry it onto the card
    _read, _tokens, words = _book_words()
    in_speech = [w for w in words if w["line_text"] in SPEECH]
    lines = {w["line_text"] for w in in_speech}
    assert "おれはこれから天上へ行つて、西王母に御眼にかかつて来るから、お前はその間ここに坐つて、おれの帰るのを待つてゐるが好い。" in lines
    assert "天地が裂けても、黙つてゐるのだぞ。" in lines
    assert len(lines) >= 4, "the speech's sentences, each its own"
    for w in in_speech:
        assert len(re.findall("[。！？]", w["line_text"])) == 1 and w["line_text"][-1] == "。", w["line_text"]
        assert not _lone(w["line_text"]), w["line_text"]
        assert w["surface"] in w["line_text"] and w["line_expansion"] == [0, 0]


def test_every_sentence_a_book_sends_is_an_exact_piece_of_its_paragraph_so_anki_miner_cuts_the_card_to_it():
    # why: PR #148 cuts only around an exact match; a sentence a byte off (a squeezed space, an added 」) gets the
    # whole unit back — the bug again, silently
    paragraphs = _paragraphs(BOOK)
    _read, _tokens, words = _book_words()
    sent = runfile.word_requests(words, ["reading"], book=True)
    assert sent and all(set(s) == {"word", "line_text"} for s in sent)
    for s in sent:
        assert _cut(paragraphs, s["line_text"]) == s["line_text"], s["line_text"]
    assert all(len(_cut(paragraphs, s["line_text"])) < len(SPEECH) for s in sent)


def test_a_lone_mark_stays_when_without_it_the_sentence_would_name_an_earlier_unit(tmp_path):
    # why (adversary SHOULD 1): Anki Miner takes the FIRST unit holding the sentence named; 畜生め。 without its 「
    # also sits inside the first speech, so the card would come from that other sentence — keep 「畜生め。, which only
    # its own speech holds. A trim as unique as the sentence itself still goes (あいつは逃げたな。)
    book = tmp_path / "畜生.txt"
    book.write_text("　「なるほど、畜生め。」と彼は呟いた。\n　「畜生め。あいつは逃げたな。」\n", encoding="utf-8")
    read, tokens = cues.reading(str(book), "ja")
    lines = {w["line_text"] for w in pick.pick(read, tokens, "ja", lambda key: False, mode="unknown")["words"]}
    assert "「畜生め。" in lines and "畜生め。" not in lines
    assert "あいつは逃げたな。" in lines


def test_a_sentences_inner_space_is_kept_as_the_book_writes_it_and_its_indent_and_line_breaks_go(tmp_path):
    # why: Anki Miner's unit keeps a space inside a paragraph (「叔父さん‼　只今帰りました。…」, an Aozora novel) and
    # its cut is exact; the old squeezed sentence named no unit exactly (the 6 misses in 4,070 measured on 30 works)
    book = tmp_path / "杜子春.txt"
    book.write_text("　「大丈夫です‼　決して声なぞは出しはしません。」\r\n　今夜は 冒険。　\r\n", encoding="utf-8")
    read, _tokens = cues.reading(str(book), "ja")
    texts = [c.text for c in read]
    assert texts[0] == "「大丈夫です‼　決して声なぞは出しはしません。」", "the full-width space kept, the indent out"
    # a half-width space the tokenizer itself takes out of its sentence: the sentence as the tokenizer gives it, as
    # before (rare in a Japanese book: 31 of 16,371 sentences measured, nearly all a Latin phrase's)
    assert texts[1] == "今夜は冒険。"
    assert all(t == t.strip() and "\n" not in t and "\r" not in t for t in texts)


@pytest.mark.parametrize("line, sent", [
    ("「大丈夫です。", "大丈夫です。"),                                         # a speech's first sentence
    ("命がなくなつても、黙つてゐます。」", "命がなくなつても、黙つてゐます。"),          # its last
    ("「『行くぞ。", "行くぞ。"),                                              # two openers, both alone
    ("それは本当だ。』」", "それは本当だ。"),
    ("「日は暮れるし、腹は減るし――死んでしまつた方がましかも知れない。」",              # a whole quote: kept
     "「日は暮れるし、腹は減るし――死んでしまつた方がましかも知れない。」"),
    ("次第によっては危険なことになりはしないかな」蕗屋はそれを色々と考えて見た。",       # a mark mid-sentence: kept
     "次第によっては危険なことになりはしないかな」蕗屋はそれを色々と考えて見た。"),
    ("「お止しよ」と言って「はい。", "「お止しよ」と言って「はい。"),                   # its lone 「 is inside: kept
    ("「はい。」と言って「お止しよ。", "「はい。」と言って「お止しよ。"),
    ("「　お止しよ。", "お止しよ。"),                                           # the space it leaves goes too
    ("彼は「もう帰る。", "彼は「もう帰る。"),                                     # an opener inside: kept
    ("（注。", "注。"),
    ("「行くぞ。』", "行くぞ。"),                                              # another family's closer: no partner
    ("「", "「"),                                                          # nothing left: as it was
    ("", ""),
])
def test_a_book_line_drops_only_a_lone_quote_mark_at_its_start_or_end(line, sent):
    # why: dropping a lone mark at an end keeps the sentence an exact piece of its paragraph (Anki Miner still cuts to
    # it); adding the partner or dropping one inside would make it no piece at all, and the card the whole speech
    assert pick.book_line(line) == sent


def test_a_books_word_is_cut_from_a_sentence_within_the_learners_length_before_an_earlier_one_outside_it(tmp_path):
    # why (PROVISIONAL, lean: cards honour the Length setting too): Mattias set 10–50 and got a 200-character card;
    # among a word's sentences one in the range comes first, as the report's examples do — a word whose sentences are
    # all outside it still gets the earliest, whole, never cut short. 空 in three sentences: 51, 3 and 38 characters
    book = tmp_path / "杜子春.txt"
    book.write_text("　空には、もう細い月が、うらうらと靡いた霞の中に、まるで爪の痕かと思ふ程、かすかに白く浮んでゐるのです。\n"
                    "　空だ。\n"
                    "　しかし杜子春は相変らず、門の壁に身を凭せて、ぼんやり空ばかり眺めてゐました。\n", encoding="utf-8")
    read, tokens = cues.reading(str(book), "ja")
    key = next((t.lemma, t.reading) for t in tokens if t.surface == "空")

    def line(lengths):
        # every other word known: each sentence is i+1 for 空, so only the Length tells them apart
        got = pick.pick(read, tokens, "ja", lambda k: k != key, mode="list", listed={key: 0}, sentence_length=lengths)
        return got["words"][0]["line_text"]
    assert line(None).startswith("空には、"), "no setting handed in: as before, the earliest"
    assert line((10, 50, 150)).startswith("しかし杜子春は"), "the one within 10–50"
    assert line((10, 60, 150)).startswith("空には、"), "both within: the earliest"
    assert line((0, 4, 150)) == "空だ。", "a short range: the short one"
    assert line((40, 45, 150)).startswith("空には、"), "none within: too long before too short, as the report's go"
    assert line((60, 80, 150)).startswith("空には、"), "every one too short: the earliest, whole"
    assert line((3, 37, 150)) == "空だ。", "its bounds are inside it: 3 characters is not too short for 3"
    assert line((4, 38, 150)).startswith("しかし杜子春は"), "nor 38 too long for 38"
    # *Never longer than* (max_chars, Based on the approach in #372 by Mattias): past it only as the last resort —
    # behind a sentence too short, where one merely too long goes before it
    assert line((40, 45, 50)) == "空だ。", "51 is past the cap of 50: the too-short one first"
    assert line((40, 45, 0)).startswith("空には、"), "no cap: too long before too short"


SPIDER = os.path.join(RESOURCES, "ja", "books", "split_2x", "蜘蛛の糸_02.txt")


@pytest.mark.parametrize("cap, past", [(100, False), (0, True)])
def test_a_books_word_with_a_sentence_within_never_longer_than_never_gets_one_past_it_though_others_took_it(cap, past):
    # why (LONGSENT-FIX, a tester's 154-character card; RR-LONGSENT F2): *Never longer than* is the learner's own
    # "never", so it goes before "a line no other word took". 芥川「蜘蛛の糸」: 血の池 is in three sentences, 59, 84
    # and 102 characters; 甲斐 and 這い上る take the 59 and the 84 first — today 血の池 then got the 102. With a cap
    # of 100 it waits (CARDS-1213, 2026-12-13: one card per line — it shared the 59 before); with no cap (0) the
    # pick is as before
    read, tokens = cues.reading(SPIDER, "ja")
    keys = {t.lemma: (t.lemma, t.reading) for t in tokens if t.lemma in ("甲斐", "這い上る", "血の池")}
    listed = {keys["甲斐"]: 0, keys["這い上る"]: 1, keys["血の池"]: 2}
    got = pick.pick(read, tokens, "ja", lambda k: k not in listed, mode="list", listed=listed,
                    sentence_length=(14, 25, cap))
    lines = {w["word"]: w["line_text"] for w in got["words"]}
    assert [len(lines["甲斐"]), len(lines["這い上る"])] == [59, 84], "the setup: they took the two within 100"
    assert sorted(len(pick.book_line(read[t.cue].text)) for t in tokens if t.lemma == "血の池") == [59, 84, 102]
    if past:
        assert len(lines["血の池"]) == 102
    else:
        assert "血の池" not in lines and [w["reason"] for w in got["not_offered"] if w["word"] == "血の池"] == ["too-long"]


def test_a_chinese_books_word_with_a_sentence_within_never_longer_than_never_gets_one_past_it(tmp_path):
    # why (LONGSENT-FIX): the cap reads a book's sentence in either language — 图书馆 is in a 42-character sentence
    # and a 14-character one that 老朋友 took first; with a cap of 20 it waits (one card per line, CARDS-1213: it
    # shared the short one before), without a cap it takes the line no other word took, as before
    book = tmp_path / "图书馆.txt"
    book.write_text("　他说图书馆旁边新开了一家咖啡店，每天下午都有很多学生坐在窗边一边喝咖啡一边复习功课。\n"
                    "　昨天我在图书馆遇到了老朋友。\n", encoding="utf-8")
    read, tokens = cues.reading(str(book), "zh")
    keys = {t.lemma: (t.lemma, t.reading) for t in tokens if t.lemma in ("图书馆", "老朋友")}
    listed = {keys["老朋友"]: 0, keys["图书馆"]: 1}

    def line(lengths):
        got = pick.pick(read, tokens, "zh", lambda k: k not in listed, mode="list", listed=listed,
                        sentence_length=lengths)
        return {w["word"]: w["line_text"] for w in got["words"]}
    assert line((5, 15, 20)) == {"老朋友": "昨天我在图书馆遇到了老朋友。"}
    assert line((5, 15, 0))["图书馆"].startswith("他说图书馆"), "no cap: the line no other word took"
    assert line(None)["图书馆"].startswith("他说图书馆")


SPIDER_1 = os.path.join(RESOURCES, "ja", "books", "split_2x", "蜘蛛の糸_01.txt")


def _too_long(got):
    return [w["word"] for w in got["not_offered"] if w["reason"] == "too-long"]


@pytest.mark.parametrize("cap, sent", [(50, False), (0, True)])
def test_a_books_word_whose_every_sentence_is_past_never_longer_than_waits(cap, sent):
    # why (LONGSENT-FIX B2, Sonic 12-11: wait for a shorter sentence): 血の池's three sentences in 蜘蛛の糸_02 are 59,
    # 84 and 102 characters — past a cap of 50 it is not sent but held, with why; no cap (0): sent as before
    read, tokens = cues.reading(SPIDER, "ja")
    key = next((t.lemma, t.reading) for t in tokens if t.lemma == "血の池")
    got = pick.pick(read, tokens, "ja", lambda k: k != key, mode="list", listed={key: 0}, sentence_length=(14, 25, cap))
    assert [w["word"] for w in got["words"]] == (["血の池"] if sent else [])
    if sent:
        assert len(got["words"][0]["line_text"]) == 59
    else:
        assert got["not_offered"] == [{"word": "血の池", "reading": key[1], "orth": "血の池", "reason": "too-long",
                                       "why": pick.REASONS["too-long"]}]


def test_a_held_book_words_reason_reads_the_same_on_the_hover_and_in_the_episodes_window():
    # why (LONGSENT-FIX s7, Sonic 12-11): the reason a book word waits is said in the approved words, the same on the
    # row's ✓ hover (`view_rows.no_card_words`) and in *Not made from this episode* (`strings.UNMINED_LEFT_LINE`)
    # — both show the pick's own text, so a held word says it wherever its record is read
    from app.qt import strings
    from app.services import view_rows
    said = "All sentences in this file exceed your limit. This word waits for a shorter sentence."
    assert pick.REASONS["too-long"] == said
    assert view_rows.no_card_words([("血の池", pick.REASONS["too-long"])]) == f"\n1 word got no card: 「血の池」 — {said}"
    assert strings.UNMINED_LEFT_LINE.format(word="血の池", why=pick.REASONS["too-long"]) == f"血の池 · {said}"


def test_a_word_held_for_its_long_sentences_is_sent_from_a_later_file_with_a_shorter_one():
    # why (B2: "it stays new and is picked up from a later file"; nothing is kept of it): 其処 is said in 蜘蛛の糸_01
    # only in sentences past 100 characters, and in 蜘蛛の糸_02 in one of 75 — the next file's pick sends it
    keys = {}
    for path in (SPIDER_1, SPIDER):
        _read, tokens = cues.reading(path, "ja")
        keys.update({t.lemma: (t.lemma, t.reading) for t in tokens if t.lemma == "其処"})
    key = keys["其処"]

    def picked(path):
        read, tokens = cues.reading(path, "ja")
        return pick.pick(read, tokens, "ja", lambda k: k != key, mode="list", listed={key: 0},
                         sentence_length=(14, 25, 100))
    first, later = picked(SPIDER_1), picked(SPIDER)
    assert first["words"] == [] and _too_long(first) == ["其処"]
    assert [w["word"] for w in later["words"]] == ["其処"] and len(later["words"][0]["line_text"]) <= 100


def test_no_book_card_goes_past_never_longer_than_and_each_word_it_holds_back_says_so():
    # why (B2 on RR-LONGSENT's real case): 蜘蛛の糸's two parts, every word new — at Length 14–25 and a cap of 100,
    # 34 + 16 cards went past 100 without the cap, 32 + 15 of them words with no shorter sentence in their part: no
    # card past 100 now, each of those held as too long. One card a line (ONE-LINE, 2026-12-17: *every new word* too):
    # a word held as too long has no sentence within 100 that another word's card doesn't already hold
    for path in (SPIDER_1, SPIDER):
        read, tokens = cues.reading(path, "ja")
        lines = {}
        for t in tokens:
            lines.setdefault((t.lemma, t.reading), set()).add(pick.book_line(read[t.cue].text or ""))
        uncapped = pick.pick(read, tokens, "ja", lambda k: False, mode="unknown", sentence_length=(14, 25, 0),
                             skip_single=False)
        got = pick.pick(read, tokens, "ja", lambda k: False, mode="unknown", sentence_length=(14, 25, 100),
                        skip_single=False)
        assert max(len(w["line_text"]) for w in got["words"]) <= 100
        assert _too_long(got) and not _too_long(uncapped)
        carded = {w["line_text"] for w in got["words"]}
        assert all(len(line) > 100 or line in carded for w in got["not_offered"] if w["reason"] == "too-long"
                   for line in lines[(w["word"], w["reading"])])
        named = lambda out: {w["word"] for w in out["words"]} | {w["word"] for w in out["not_offered"]}  # noqa: E731
        assert named(uncapped) == named(got), "every word is sent or says why, with the cap or without"


def test_a_154_character_sentence_makes_no_card_past_a_cap_of_100(tmp_path):
    # why (the tester's case, RR-LONGSENT): one 154-character sentence, the target its last word — with *Never longer
    # than* 100 none of its words is sent, みすぼらしい included; without the cap they are, as before
    book = tmp_path / "包み.txt"
    book.write_text("　コンビニで買えるチョコレート菓子を、前に何かの機会にお母さんが持ち帰ってきた英字新聞で包み、セロハンテープで"
                    "留めて、キャラクターもののシールを貼ったプレゼントは、作っている時にはできるだけかっこよく、といろいろなものを"
                    "かき集めて一生懸命包んだつもりだったけど、こうやって見てみると、いかにもみすぼらしかった。\n", encoding="utf-8")
    read, tokens = cues.reading(str(book), "ja")
    assert [len(pick.book_line(c.text)) for c in read] == [154]
    key = next((t.lemma, t.reading) for t in tokens if t.surface.startswith("みすぼらし"))

    def got(cap):
        return pick.pick(read, tokens, "ja", lambda k: k != key, mode="list", listed={key: 0},
                         sentence_length=(14, 25, cap))
    assert got(100)["words"] == [] and _too_long(got(100)) == [key[0]]
    assert [w["word"] for w in got(0)["words"]] == [key[0]]


def test_a_chinese_books_word_with_only_long_sentences_waits_for_a_later_file(tmp_path):
    # why (B2, either language): 咖啡店 is said in one 42-character sentence of the first file — past a cap of 20 it
    # waits; the next file says it in 11 and sends it
    first, later = tmp_path / "第一章.txt", tmp_path / "第二章.txt"
    first.write_text("　他说图书馆旁边新开了一家咖啡店，每天下午都有很多学生坐在窗边一边喝咖啡一边复习功课。\n", encoding="utf-8")
    later.write_text("　我们去咖啡店喝点东西吧。\n", encoding="utf-8")

    def picked(path):
        read, tokens = cues.reading(str(path), "zh")
        key = next((t.lemma, t.reading) for t in tokens if t.lemma == "咖啡店")
        return pick.pick(read, tokens, "zh", lambda k: k != key, mode="list", listed={key: 0},
                         sentence_length=(5, 15, 20))
    assert picked(first)["words"] == [] and _too_long(picked(first)) == ["咖啡店"]
    assert [w["line_text"] for w in picked(later)["words"]] == ["我们去咖啡店喝点东西吧。"]


def test_a_swap_onto_a_sentence_the_learner_chose_keeps_it_though_past_the_cap():
    # why (B2's one exception): Swap's chosen line is the learner's own pick of a sentence — it is sent; a swap with no
    # line chosen follows the cap like any pick (一部始終 is said in 蜘蛛の糸_02 only in a 102-character sentence)
    read, tokens = cues.reading(SPIDER, "ja")
    key = next((t.lemma, t.reading) for t in tokens if t.lemma == "一部始終")
    line = next(pick.book_line(read[t.cue].text) for t in tokens if t.lemma == "一部始終")
    assert len(line) == 102

    def swapped(chosen):
        spec = {"word": key[0], "reading": key[1], "avoid": [], "line": chosen}
        return pick.pick(read, tokens, "ja", lambda k: False, mode="list", listed={}, carded=set(), swap=spec,
                         sentence_length=(14, 25, 100))
    assert [w["line_text"] for w in swapped(line)["words"]] == [line]
    assert swapped(None)["words"] == [] and _too_long(swapped(None)) == [key[0]]
    gone = swapped("その糸はもう見えませんでした。")         # a chosen line this file doesn't say: as any pick
    assert gone["words"] == [] and _too_long(gone) == [key[0]]


def test_a_swap_whose_only_sentence_within_the_cap_is_its_old_one_waits():
    # why (mutant N5: the cap read over every heard sentence, the old card's included): 血の池's sentences in 蜘蛛の糸_02
    # are 59, 84 and 102 characters; a Swap of its card on the 59 never takes that one again, and with a cap of 80 the
    # other two are past it — held as too long, never sent on the 84
    read, tokens = cues.reading(SPIDER, "ja")
    key = next((t.lemma, t.reading) for t in tokens if t.lemma == "血の池")
    old = next(pick.book_line(read[t.cue].text) for t in tokens if t.lemma == "血の池"
               and len(pick.book_line(read[t.cue].text)) == 59)
    spec = {"word": key[0], "reading": key[1], "avoid": [old], "line": None}
    got = pick.pick(read, tokens, "ja", lambda k: False, mode="list", listed={}, carded=set(), swap=spec,
                    sentence_length=(14, 25, 80))
    assert got["words"] == [] and _too_long(got) == [key[0]]


def test_a_videos_card_lines_never_read_the_length():
    # why: video and audio cards keep Michi-CL's rules (the line, its expansion, the 8 s cap) — a sentence length
    # there would move a learner's video mining
    read = cues.read(EPISODE, "ja")
    tokens = cues.tokens(read, "ja")
    plain = pick.pick(read, tokens, "ja", lambda k: False, mode="unknown")
    for lengths in ((10, 50, 150), (0, 4, 4), (60, 80, 0), (40, 45, 50)):
        assert pick.pick(read, tokens, "ja", lambda k: False, mode="unknown", sentence_length=lengths) == plain


def test_a_videos_word_keeps_its_line_whatever_its_lines_lengths(tmp_path):
    # why (mutant M6): a subtitle word said in a 3-character line, a long one and one within 10–50 — #372's own case —
    # keeps the line the card-line rules give it (the first), the Length handed in or not
    srt = tmp_path / "小説 - 01.ja.srt"
    lines = ["小説。", "昨日の夕方に駅前の大きな本屋で見つけたあの古い小説は、思っていたよりもずっと面白くて、"
             "気がついたら朝になるまで夜更かしをして読み続けてしまった。", "この小説はとても面白かった。"]
    srt.write_text("".join(f"{n}\n00:00:{s:02d},000 --> 00:00:{s + 3:02d},000\n{t}\n\n"
                           for n, (s, t) in enumerate(zip((1, 10, 20), lines), 1)), encoding="utf-8")
    read = cues.read(str(srt), "ja")
    tokens = cues.tokens(read, "ja")
    key = next((t.lemma, t.reading) for t in tokens if t.surface == "小説")

    def line(lengths):
        got = pick.pick(read, tokens, "ja", lambda k: k != key, mode="list", listed={key: 0}, sentence_length=lengths)
        return got["words"][0]["line_text"]
    assert line(None) == "小説。"
    assert line((10, 50, 100)) == "小説。" and line((0, 2, 0)) == "小説。"


def test_a_videos_line_with_a_lone_quote_mark_goes_as_the_subtitle_writes_it(tmp_path):
    # why (mutant M15): a video's line is named by its time; its text is the subtitle's own, never a book's trim
    srt = tmp_path / "小説 - 02.ja.srt"
    srt.write_text("1\n00:00:01,000 --> 00:00:03,000\n「この小説はとても面白かった。\n\n", encoding="utf-8")
    read = cues.read(str(srt), "ja")
    words = pick.pick(read, cues.tokens(read, "ja"), "ja", lambda k: False, mode="unknown")["words"]
    assert words and {w["line_text"] for w in words} == {"「この小説はとても面白かった。"}


def test_the_length_counts_the_sentence_the_card_shows_not_its_dropped_mark(tmp_path):
    # why (mutant M17): 「空だ。 is 4 characters as split, 3 as the card shows it; with a Length of up to 3 it is
    # inside, before the earlier 51-character sentence
    book = tmp_path / "空.txt"
    book.write_text("　空には、もう細い月が、うらうらと靡いた霞の中に、まるで爪の痕かと思ふ程、かすかに白く浮んでゐるのです。\n"
                    "　「空だ。きれいだ。」\n", encoding="utf-8")
    read, tokens = cues.reading(str(book), "ja")
    key = next((t.lemma, t.reading) for t in tokens if t.surface == "空")
    got = pick.pick(read, tokens, "ja", lambda k: k != key, mode="list", listed={key: 0}, sentence_length=(0, 3, 0))
    assert got["words"][0]["line_text"] == "空だ。"


class _Picked(Exception):
    pass


@pytest.mark.parametrize("logic, lengths", [
    ({"context": {"min_chars": 12, "preferred_max_chars": 40, "max_chars": 90}}, (12, 40, 90)),
    ({}, ("low", "high", 150)),                             # the settings' own defaults
    ({"context": {"min_chars": "x", "preferred_max_chars": 5}}, ("low", "low", 150)),     # not a number: its default;
    ({"context": {"min_chars": True, "preferred_max_chars": -3, "max_chars": 20}}, ("low", "high", "high")),  # a max
    ({"context": {"max_chars": 0}}, ("low", "high", 0)),   # under the min the min, a cap under it the max; 0: no cap
])
def test_the_pick_verb_hands_a_books_pick_the_learners_length(monkeypatch, logic, lengths):
    # why: the setting reaches a book's pick only through the verb — a pick never handed it orders as before.
    # "low" / "high": *Length*'s default at the tree's level (14-25 since the flip), read from its one home
    from app.settings_manager import sentence_length_default
    low, high = sentence_length_default()
    lengths = tuple({"low": low, "high": high}.get(n, n) for n in lengths)
    got = {}
    monkeypatch.setattr(verbs, "settings", lambda: {"target_language": "ja", "logic": logic})
    monkeypatch.setattr(verbs, "require_set_up", lambda lang: None)
    monkeypatch.setattr(verbs, "_anki_miner_setup", lambda *a, **k: None)
    monkeypatch.setattr(verbs, "_known_test", lambda *a: (lambda key: False))
    monkeypatch.setattr(pick, "carded", lambda *a, **k: (set(), "anki"))

    def picked(*a, **kw):
        got.update(kw)
        raise _Picked()
    monkeypatch.setattr(pick, "pick", picked)
    for reading, want in ((BOOK, lengths), (None, None)):
        got.clear()
        with pytest.raises(_Picked):
            verbs.pick(SimpleNamespace(lang="ja", file=BOOK if reading else EPISODE, video=None, words="unknown",
                                       job="bs", wait=0.0, made=set(), listed={}, reading=reading))
        assert got["sentence_length"] == want
