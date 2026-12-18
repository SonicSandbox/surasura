"""One line, one card — everywhere (ONE-LINE, Sonic 2026-12-17: "sometimes sentences are repeated (i get the same one
for different words)"; his ruling: a line that already gave a card is never used for another word, in any job, any
step, any mode, swaps included; a word whose only lines are taken waits for a fresh one).

CARDS-1213 made it one card per line inside one pick. What each test holds here: the lines Connect's cards hold now
are the ledger's record (`ledger.used_lines`: each note's newest made outcome; a deleted, tidied or undone note frees
its line; an in-place swap moves its note to the new line, and its Undo back) · a later job never cuts another word's
card from such a line (`line-taken`, it waits), nor the second step of an episode mined before and after its Generate,
nor *Every new word* (it was a preference there) · the job's own picks count for its next pick (Best's other
episodes) · the one picker (`sentences.choose`: the library search and the score) never offers such a line, so Best
moves no word onto it and Swap's new card is cut elsewhere.

Real lines: tests/Test Resources/ja/library_episode.ass and tests/Test Resources/zh/night_market.srt.
"""
import json
import os
from types import SimpleNamespace

import pytest

from app import analyzer, cues
from app.cli import verbs
from app.connect import deleted, ledger as ledger_mod, pick, sentences
from app.connect.ledger import Ledger

RESOURCES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Test Resources")
# A line with two new words, and the word each card is made for: (file, the line, the first card's word, the other)
SHARED = {"ja": ("ja/library_episode.ass", "お名前と住所を書いてください。", "名前", "住所"),
          "zh": ("zh/night_market.srt", "這家店的牛肉麵非常有名，", "牛肉麵", "有名")}
# A word said in two lines of the file (Swap and Best: one line taken, the other free)
TWICE = {"ja": ("借りる", "すみません、この本を借りたいんですが。", "ペンを借りてもいいですか？"),
         "zh": ("我们", "今天我们要去台北的夜市吃东西。", "我们先点一碗牛肉面，")}
NOTE = 1_700_000_000_000


@pytest.fixture(autouse=True)
def _a_run(monkeypatch):
    analyzer.SANITIZE_JA = True             # as analyzer.main sets it (conftest restores the global)


def _tok(language):
    analyzer.SANITIZE_JA = (language == "ja")
    return analyzer.JapaneseTokenizer() if language == "ja" else analyzer.ChineseTokenizer()


def _key(line, lemma, language):
    return next((t[0], t[1]) for _t, tokens in _tok(language).tokenize_sentences(line) for t in tokens
                if t[0] == lemma)


def _lemmas(line, language):
    return {(t[0], t[1]) for _t, tokens in _tok(language).tokenize_sentences(line) for t in tokens}


@pytest.fixture
def book(tmp_path, monkeypatch):
    """Connect's ledger where every reader looks (`ledger.path`)."""
    path = str(tmp_path / "connect" / "ledger.sqlite")
    monkeypatch.setattr(ledger_mod, "path", lambda: path)
    with Ledger(path) as led:
        yield led


def _made(led, language, item, cards, job_kind=None):
    """A job of `item` that made `cards` [(word, reading, its line, note id)] -> the job's id."""
    job = led.queue(language, item, "test", None, **({"kind": job_kind} if job_kind else {}))
    with led.transaction():
        led.record_outcomes(job, 1, [{"word": w, "reading": r, "sentence": line, "outcome": "made", "note_id": n,
                                      "line_start": 1.0, "line_end": 2.0} for w, r, line, n in cards])
    led.set_state(job, "done")
    return job


@pytest.fixture
def verb(monkeypatch, tmp_path):
    """`verbs.pick` as Connect's runner calls it (the list handed in, Anki Miner absent), the learner's new words set
    per call."""
    monkeypatch.setattr(verbs, "_results_dir", lambda: str(tmp_path / "results"))
    monkeypatch.setattr(verbs, "require_set_up", lambda lang: None)
    monkeypatch.setattr(verbs, "_anki_miner_setup", lambda *a, **k: None)
    monkeypatch.setattr(pick, "carded", lambda *a, **k: (set(), "anki"))
    verbs._COUNTED.clear()

    def run(language, file, listed, new, job="2", context=None, made=(), only=None):
        monkeypatch.setattr(verbs, "settings", lambda: {"target_language": language})
        monkeypatch.setattr(verbs, "_known_test", lambda *a: (lambda key: key not in new))
        return verbs.pick(SimpleNamespace(lang=language, file=file, video=None, words="list", job=job, wait=0.0,
                                          made=set(made), listed=listed, reading=None, context=context,
                                          only=only))
    return run


def _cue(lang):
    """The file and the cue holding SHARED's line, as the pick reads it (its rows joined: the card's `line_text`)."""
    rel, line, _first, _other = SHARED[lang]
    file = os.path.join(RESOURCES, *rel.split("/"))
    return file, next(c.text for c in cues.read(file, lang) if line in (c.text or ""))


def _left(out):
    return {n["word"]: n["reason"] for n in out["not_offered"]}


# --------------------------------------------------------------------------- #
# The ledger's record of the lines Connect's cards hold
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_lines_cards_hold_are_each_notes_newest_made_line_and_a_gone_note_frees_its_own(book, lang):
    # why: one source — the ledger's made outcomes (the pick's line_text) — read once a job; a card the learner
    # deleted (the deleted-card look), one a Tidy deleted and one *Undo this batch* took back free their lines
    _file, line, first, _other = SHARED[lang]
    _w, one, two = TWICE[lang]
    _made(book, lang, 1, [(first, "", "<b>" + line + "</b>", NOTE), ("a", "", one, NOTE + 1), ("b", "", two, NOTE + 2),
                          ("c", "", "とても長い一行の台詞。" if lang == "ja" else "一个很长的句子。", NOTE + 3),
                          ("d", "", "？", NOTE + 4), ("e", "", "え？" if lang == "ja" else "嗯？", NOTE + 5)])
    _made(book, "en" if lang == "ja" else "ja", 1, [("x", "", "Another language's line.", NOTE + 9)])
    got = ledger_mod.used_lines(lang)
    assert sentences.norm_line(line) in got, "a card's line, its markup and marks aside"
    assert {sentences.norm_line(one), sentences.norm_line(two)} <= got and len(got) == 4, \
        "a line of one mark or one character: none (`same_line`'s floor)"
    assert book.used_lines(lang) == got, "the same on an open ledger"
    # the deleted-card look's note
    deleted.seen(lang, [NOTE + 1], state_of=lambda w, r: None, ledger=book, likely_of=lambda *a: {})
    # a done Tidy's note, and one whose Tidy was undone (its notes back in Anki: still held)
    book.conn.execute("CREATE TABLE IF NOT EXISTS tidies (id INTEGER PRIMARY KEY, language TEXT, state TEXT, "
                      "deleted TEXT)")
    book.conn.execute("INSERT INTO tidies (language, state, deleted) VALUES (?, 'done', ?)", (lang, json.dumps([NOTE + 2])))
    book.conn.execute("INSERT INTO tidies (language, state, deleted) VALUES (?, 'undone', ?)", (lang, json.dumps([NOTE])))
    # *Undo this batch*: finished frees, unfinished (a kill mid-way: maybe still in Anki) not yet
    undo = book.start_undo(1, lang, [NOTE + 3], [])
    assert sentences.norm_line(SHARED[lang][1]) in ledger_mod.used_lines(lang)
    assert len(ledger_mod.used_lines(lang)) == 2, "the deleted and the tidied note's lines are free"
    with book.transaction():
        book.finish_undo(undo, [NOTE + 3], [])
    assert ledger_mod.used_lines(lang) == {sentences.norm_line(line)}


def test_an_in_place_swap_moves_its_note_to_the_new_line_and_its_undo_moves_it_back(book):
    # why: an in-place swap rewrites the old card's sentence (its job's made outcome names the same note): the old
    # line is free again; its Undo marks that outcome `undone`, and the note holds its old line again
    _w, one, two = TWICE["ja"]
    _made(book, "ja", 1, [("借りる", "カリル", one, NOTE)])
    swapped = _made(book, "ja", 2, [("借りる", "カリル", two, NOTE)])
    assert ledger_mod.used_lines("ja") == {sentences.norm_line(two)}
    book.conn.execute("UPDATE outcomes SET outcome = 'undone' WHERE job_id = ?", (swapped,))
    assert ledger_mod.used_lines("ja") == {sentences.norm_line(one)}


def test_no_ledger_or_one_that_cant_be_read_holds_no_line(tmp_path):
    # why: the pick's own per-job rule still holds; nothing fails for want of the record
    assert ledger_mod.used_lines("ja", str(tmp_path / "none.sqlite")) == frozenset()
    bad = tmp_path / "bad.sqlite"
    bad.write_bytes(b"not a database at all" * 100)
    assert ledger_mod.used_lines("ja", str(bad)) == frozenset()


# --------------------------------------------------------------------------- #
# The pick: across jobs, the episode's second step, every mode
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_later_job_never_cuts_another_words_card_from_a_line_an_earlier_card_holds(book, verb, lang):
    # why: the report — an earlier job's card for 名前 (牛肉麵) holds the line; a later job's 住所 (有名), said only
    # there, waits for a line of its own (`line-taken`), never the same sentence on a second card
    _rel, line, first, other = SHARED[lang]
    file, said = _cue(lang)
    key = _key(line, other, lang)
    new = {_key(line, first, lang), key}
    fresh = verb(lang, file, {key: 0}, new)
    assert [w["word"] for w in fresh["words"]] == [other], "the setup: with no card on the line, it is its card"
    assert fresh["words"][0]["line_text"] == said
    _made(book, lang, 7, [(first, _key(line, first, lang)[1], said, NOTE)])
    out = verb(lang, file, {key: 0}, new, job="3")
    assert out["words"] == [] and _left(out) == {other: "line-taken"}
    assert out["not_offered"][0]["why"] == pick.REASONS["line-taken"]
    # the card deleted (the look saw it gone): the line is free again, the word is cut from it
    deleted.seen(lang, [NOTE], state_of=lambda w, r: None, ledger=book, likely_of=lambda *a: {})
    assert [w["word"] for w in verb(lang, file, {key: 0}, new, job="4")["words"]] == [other]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_episode_mined_in_two_steps_never_gives_its_second_step_a_line_the_first_took(book, verb, lang):
    # why: OPEN 36 e — an episode mined before its Generate (the new-files step) and again after it (its level job):
    # the second step's pick read only its own lines and gave the other word the first step's line
    _rel, line, first, other = SHARED[lang]
    file, said = _cue(lang)
    key = _key(line, other, lang)
    _made(book, lang, 1, [(first, _key(line, first, lang)[1], said, NOTE)])         # the first step, item 1
    out = verb(lang, file, {key: 0}, {key}, job="2")                                 # the second step, item 1
    assert out["words"] == [] and _left(out) == {other: "line-taken"}


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_every_new_word_takes_one_card_a_line_too(lang):
    # why: OPEN 36 a — *Every new word* kept it a preference; Sonic's ruling makes it a rule there too: the line's
    # first word gets the card, the other waits for a line of its own
    _rel, line, first, other = SHARED[lang]
    file, said = _cue(lang)
    read = cues.read(file, lang)
    tokens = cues.tokens(read, lang)
    new = {_key(line, first, lang), _key(line, other, lang)}
    got = pick.pick(read, tokens, lang, lambda k: k not in new, mode="unknown")
    assert [w["line_text"] for w in got["words"]] == [said], "one card from the line"
    assert len(got["words"]) == 1 and [n["reason"] for n in got["not_offered"]] == ["line-taken"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_line_said_again_in_another_episode_is_the_same_sentence(lang, tmp_path):
    # why: the learner sees the sentence, not the episode — the same words said in another episode (a recap, a
    # repeated line) are the same sentence on a second card; the used set is by the line's text, marks aside
    _rel, line, first, other = SHARED[lang]
    path = tmp_path / f"recap.{lang}.srt"
    path.write_text(f"1\n00:00:01,000 --> 00:00:03,000\n{line.rstrip('。，')}\n", encoding="utf-8")
    read = cues.read(str(path), lang)
    key = _key(line, other, lang)
    got = pick.pick(read, cues.tokens(read, lang), lang, lambda k: k != key, mode="unknown",
                    used={sentences.norm_line(line)})
    assert got["words"] == [] and [n["reason"] for n in got["not_offered"]] == ["line-taken"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_jobs_own_pick_counts_for_its_next_pick_in_another_episode(book, verb, lang):
    # why: Best cuts a job's words from other episodes in the same job (`_borrow`, one pick context a job): a line
    # this job took is taken there too, before any card is made
    rel, line, first, other = SHARED[lang]
    file = os.path.join(RESOURCES, *rel.split("/"))
    one, two = _key(line, first, lang), _key(line, other, lang)
    context = {}
    out = verb(lang, file, {one: 0}, {one, two}, job="5", context=context)
    assert [w["word"] for w in out["words"]] == [first]
    again = verb(lang, file, {two: 0}, {one, two}, job="5", context=context)
    assert again["words"] == [] and _left(again) == {other: "line-taken"}
    # the word that took it, asked again in the same job (`_borrow`'s pick of its word in another episode, `only`):
    # its own line, never `line-taken` by itself
    own = verb(lang, file, {one: 0}, {one, two}, job="5", context=context, only=[one])
    assert [(w["word"], w["line_text"]) for w in own["words"]] == [(first, out["words"][0]["line_text"])]
    other_job = verb(lang, file, {two: 0}, {one, two}, job="6", context=context)
    assert [w["word"] for w in other_job["words"]] == [other], "another job reads the ledger again: no card yet"


# --------------------------------------------------------------------------- #
# The one picker: Swap's new sentence, Best
# --------------------------------------------------------------------------- #
from tests.connect.test_kantan_sd_dial import _library, _place, no_store      # noqa: E402,F401  (the fixture too)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_picker_never_offers_a_line_a_card_holds_and_swap_cuts_its_new_card_elsewhere(book, no_store, lang):
    # why: Swap's new card (and the journey's ⇄, *Bad card*) go through the one picker: a line another word's card
    # holds is never offered, in the library or inside the episode — the swap takes the word's other line
    word, one, two = TWICE[lang]
    first, second = _library(lang, {"第01話.txt": [one], "第02話.txt": [two]},
                             known={k[0] for k in _lemmas(one, lang) | _lemmas(two, lang)} - {word})
    _place(no_store, first, 1)
    _place(no_store, second, 2)
    key = _key(one, word, lang)
    both = sentences.choose(lang, [key], dial=sentences.BEST, files=[first, second], young={})[key]
    assert sorted(c.text for c in both) == sorted([one, two]), "the setup: both lines are choices"
    got = sentences.choose(lang, [key], dial=sentences.BEST, files=[first, second], young={},
                           used={sentences.norm_line(one)})[key]
    assert [c.text for c in got] == [two]
    from app.connect import swap
    _made(book, lang, 9, [("x", "", one, NOTE)])
    assert swap._chosen(lang, {key}, set(), [first, second], set(), None) == (2, two)
    _made(book, lang, 10, [("y", "", two, NOTE + 1)])
    assert swap._chosen(lang, {key}, set(), [first, second], set(), None) is None, "no free line: the swap waits"


@pytest.mark.parametrize("lang, key, word, here_line", [
    ("ja", ("文化祭", "ぶんかさい"), "文化祭", "文化祭の準備で忙しくて、ぼーっとしてて気がつかなかったけど、もう外は暗かった。"),
    ("zh", ("夜市", "yèshì"), "夜市", "今天晚上我们要去台北最热闹的夜市，先点一碗牛肉面，再来一杯珍珠奶茶。")])
def test_best_never_moves_a_word_onto_a_line_another_card_holds(monkeypatch, book, lang, key, word, here_line):
    # why: the score's better line elsewhere is another word's card's sentence: the word keeps its own episode's
    # line (the score's path: `as_choice` refuses it, as a line whose media can't be cut)
    from tests.connect.test_e_connect_score import FESTIVAL, NIGHT, World
    from tests.connect.test_kantan_sd_dial import _Steps
    from app.connect import runner
    better_line = FESTIVAL if lang == "ja" else NIGHT
    w = World(monkeypatch, lang)
    w.table(key, [("ep01", [here_line]), ("ep02", [better_line])], word)
    w.place("ep01", 1, ctx=0.2)
    w.place("ep02", 2, ctx=0.2)
    here = w.path("ep01")
    job = {"id": 9, "item_id": 1, "kind": "new", "store_id": "s-1"}
    words = [{"word": key[0], "reading": key[1], "line_text": here_line, "other_new": 0}]
    kept, _moved = runner._best(_Steps(videos=(2,)), book, lang, job, words, here)
    assert kept[0].get("from") == 2, "the setup: Best moves it to the better line"
    _made(book, lang, 5, [("別の語", "", better_line, NOTE)])
    kept, moved = runner._best(_Steps(videos=(2,)), book, lang, job, words, here)
    assert moved == [] and kept[0].get("from") is None and kept[0]["line_text"] == here_line


from tests.connect.test_kantan_sd_list import placed  # noqa: E402,F401  (the fixture)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_list_rows_kept_candidates_never_offer_a_line_a_card_holds(placed, monkeypatch, lang):
    # why: a word that is a row of the list gets the last Generate's kept candidates (`_from_list`), never a library
    # search: a candidate another card holds is skipped there too, and the next one is the choice
    from tests.connect import test_kantan_sd_list as sd_list
    monkeypatch.setattr(sentences, "_KEPT", {})          # (the plan's candidates, read once a process)
    word, one, two = TWICE[lang]
    key = (word, "")
    here, other = sd_list._write(lang, "第01話.srt", [two]), sd_list._write(lang, "第02話.srt", [one])
    sd_list._place(placed, here, 1)
    sd_list._place(placed, other, 2)
    sd_list._plan(lang, [here, other], {key: [(0, 0, two, 1), (1, 0, one, 0)]})
    sd_list._no_library_search(monkeypatch)
    got = sentences.choose(lang, [key], dial=sentences.BEST, young={})[key]
    assert [c.text for c in got] == [one, two], "the setup: the easier line first"
    got = sentences.choose(lang, [key], dial=sentences.BEST, young={}, used={sentences.norm_line(one)})[key]
    assert [c.text for c in got] == [two]


def test_a_card_whose_run_on_line_another_card_holds_comes_after_one_that_holds_none(tmp_path):
    # why: a card cut from 「この小説を」 runs on into 「延長して読む。」 (its sentence holds both); when another card
    # already holds that line, the word's line said on its own is taken first
    path = tmp_path / "episode.ja.srt"
    path.write_text("1\n00:00:01,000 --> 00:00:02,000\nこの小説を\n\n2\n00:00:02,000 --> 00:00:03,000\n延長して読む。\n\n"
                    "3\n00:00:10,000 --> 00:00:12,000\n小説は面白い。\n", encoding="utf-8")
    read = cues.read(str(path), "ja")
    tokens = cues.tokens(read, "ja")
    new = {"小説"}

    def first(**kw):
        got = pick.pick(read, tokens, "ja", lambda k: k[0] not in new, mode="unknown", **kw)
        return [(w["line_start"], w["line_expansion"]) for w in got["words"]]
    assert first() == [(1.0, [0, 1])], "the setup: the first line, running on"
    assert first(used={sentences.norm_line("延長して読む。")}) == [(10.0, [0, 0])]
