"""Every Connect card is i+1 (CONNECT-IPLUS1, 2026-12-20): a card's sentence holds no new word but its own.

An audit of a learner's profile found Connect's cards whose sentence held two to four other new words — words that
sentence then marked known, so they never got a card of their own. Each card's line was the best Connect had, never
an i+1 one: i+1 was a preference, never a rule (the register's C1); the score's order went before the cut's own count
of a card's other new words (C3), which counts the line *and* the lines its card adds (C4) against what the learner
knows now — the score counts the line alone, and a co-word placed above in the list as known (C5).

So: the cut (`pick.pick`) takes an i+1 line first, the score ordering the i+1 lines among themselves; a word whose
best line still holds another new word is told by its `other_new`, and the runner never sends it — it waits, said in
the job's *left out* (`ledger.LEFT_NOT_I1`, PROVISIONAL), and a word Best cuts from another episode only goes back to
its own line when that line is i+1. A word whose own line isn't i+1 is looked for in another episode even when the
score doesn't call that line strictly better.

Real subtitles written into a temp folder, read with the cue reader and the tokenizer as a mine does; the runner
against `FakeSteps` and a real ledger. Japanese and Chinese.
"""
import pytest

from app import analyzer, cues
from app.connect import ledger as L
from app.connect import pick, runner, sentences
from app.connect.ledger import Ledger
from tests.connect.fake_steps import FakeSteps

TIMES = ("00:00:01,000 --> 00:00:02,500", "00:00:02,600 --> 00:00:04,000", "00:00:30,000 --> 00:00:32,000")

# (language, the word, its new co-word, lines: the score's first holds the co-word in its own line, the last is i+1)
IN_LINE = [
    ("ja", ("掲げる", "カカゲル"), "紋章", ["塔のてっぺんに紋章の旗が掲げられています。", None, "広場に旗が掲げられています。"]),
    ("zh", ("夜市", ""), "灯笼", ["我们在夜市看到了灯笼。", None, "夜市好热闹。"]),
]
# ...the score's first line is i+1 alone, but it runs on: its card adds the next line, which holds the co-word
IN_CARD = [
    ("ja", ("掲げる", "カカゲル"), "紋章", ["旗が掲げられていて", "紋章が描かれています。", "広場に旗が掲げられています。"]),
    ("zh", ("夜市", ""), "灯笼", ["我们在夜市", "看到了灯笼。", "夜市好热闹。"]),
]


def _srt(tmp_path, lang, lines):
    path = tmp_path / f"episode.{lang}.srt"
    rows = [(t, line) for t, line in zip(TIMES, lines) if line is not None]
    path.write_text("".join(f"{n}\n{t}\n{line}\n\n" for n, (t, line) in enumerate(rows, 1)), encoding="utf-8")
    return str(path)


def _cut(path, lang, key, new, first):
    """`pick.pick` with the score's lines of the file (`ranked`): `first` the score's first, then the file's others —
    `key` the only word it may send (`allowed`: the co-word stays new, never a card taking the line first)."""
    analyzer.SANITIZE_JA = lang == "ja"
    read = cues.read(path, lang)
    tokens = cues.tokens(read, lang)
    texts = [c.text for c in read]
    order = [first] + [t for t in texts if t != first]
    got = pick.pick(read, tokens, lang, lambda k: k[0] not in new, mode="unknown", allowed={key},
                    ranked=lambda keys: {k: order for k in keys})
    return {w["word"]: w for w in got["words"]}


@pytest.mark.parametrize("lang, key, co, lines", IN_LINE)
def test_the_cut_takes_an_i1_line_over_the_scores_first_when_that_line_holds_another_new_word(tmp_path, lang, key,
                                                                                               co, lines):
    # why (C3): the score's first line went before the cut's own "no other new word" — 料理店's card held four
    path = _srt(tmp_path, lang, lines)
    words = _cut(path, lang, key, {key[0], co}, lines[0])
    assert words[key[0]]["line_text"] == lines[2], "the i+1 line, though the score put the other first"
    assert words[key[0]]["other_new"] == 0


@pytest.mark.parametrize("lang, key, co, lines", IN_CARD)
def test_a_line_i1_alone_whose_card_adds_a_line_with_a_new_word_loses_to_an_i1_card(tmp_path, lang, key, co, lines):
    # why (C4): the score counts the word's line; the card holds the lines it runs into (掲げる's card: 紋章 and a
    # name, one line before and one after) — what counts is what the card holds
    path = _srt(tmp_path, lang, lines)
    words = _cut(path, lang, key, {key[0], co}, lines[0])
    assert words[key[0]]["line_text"] == lines[2], "the card that holds no other new word"
    assert words[key[0]]["other_new"] == 0


@pytest.mark.parametrize("lang, key, co, lines", IN_LINE)
def test_a_word_with_no_i1_line_in_the_file_is_still_told_with_its_count_for_the_runner_to_judge(tmp_path, lang, key,
                                                                                                  co, lines):
    # why: the cut never drops it — Best may find an i+1 line in another episode (`runner._best`); the count says
    path = _srt(tmp_path, lang, [lines[0], None, None])
    words = _cut(path, lang, key, {key[0], co}, lines[0])
    assert words[key[0]]["line_text"] == lines[0] and words[key[0]]["other_new"] == 1


# --- the runner: a word whose line isn't i+1 is never sent -------------------------------------------------------- #

WORDS = {"ja": [("迷宮", "メイキュウ"), ("大衆", "タイシュウ")], "zh": [("迷宫", "mígōng"), ("大众", "dàzhòng")]}


def _steps(tmp_path, lang, other_new):
    """One episode holding WORDS[lang]; `other_new` {word: the other new words its card's line holds}."""
    steps = FakeSteps(str(tmp_path), {"line": {lang: [1]}, "queue": {lang: [1]}, "words": {"1": WORDS[lang]}})
    real = steps.pick

    def picked(*a, **kw):
        got = real(*a, **kw)
        for w in got["words"]:
            w["other_new"] = other_new.get(w["word"], 0)
        return got
    steps.pick = picked
    return steps


def _run(steps, path, lang):
    with Ledger(path) as ledger:
        runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
        return [(j["id"], j["state"]) for j in ledger.jobs(lang)]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_word_whose_line_holds_another_new_word_is_not_sent_and_waits_said(tmp_path, monkeypatch, lang):
    # why (C1): 心の底's card was cut from the best line its episode had — 無鉄砲 and 驚かす new beside it; nothing
    # stopped it and nothing said so. It waits for an easier sentence; the episode's i+1 word is made as before
    monkeypatch.setattr(runner, "_best", lambda steps, ledger, lang, job, words, here: (words, []))
    clean, crowded = WORDS[lang]
    steps, path = _steps(tmp_path, lang, {crowded[0]: 2}), str(tmp_path / "ledger.sqlite")
    jobs = _run(steps, path, lang)
    assert [state for _id, state in jobs] == ["done"]
    assert [e[3] for e in steps.log if e[0] == "mine"] == [[clean[0]]], "only the i+1 word goes to Anki Miner"
    assert L.left_of(lang, [1], path) == {1: [{"word": crowded[0], "why": L.LEFT_NOT_I1}]}


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_episode_whose_every_word_waits_for_an_easier_sentence_makes_nothing_and_says_why(tmp_path, monkeypatch,
                                                                                             lang):
    # why: the empty state — no i+1 word at all is a finished job with nothing to make, each word named
    monkeypatch.setattr(runner, "_best", lambda steps, ledger, lang, job, words, here: (words, []))
    steps, path = _steps(tmp_path, lang, {w: 1 for w, _r in WORDS[lang]}), str(tmp_path / "ledger.sqlite")
    jobs = _run(steps, path, lang)
    assert [state for _id, state in jobs] == ["done"]
    assert not [e for e in steps.log if e[0] == "mine"], "no Anki Miner call for no word"
    assert sorted(x["word"] for x in L.left_of(lang, [1], path)[1]) == sorted(w for w, _r in WORDS[lang])
    assert {x["why"] for x in L.left_of(lang, [1], path)[1]} == {L.LEFT_NOT_I1}


def test_a_borrowed_word_goes_back_only_to_an_i1_own_line_else_it_waits():
    # why: Best cut it from another episode's i+1 line; that episode gave no card — its own line holds another new
    # word, so it waits rather than going back there (C1 through `_back_home`)
    own_ok = {"word": "迷宮", "reading": "メイキュウ", "line_text": "迷宮の奥へ", "other_new": 0}
    own_crowded = {"word": "大衆", "reading": "タイシュウ", "line_text": "大衆の前で", "other_new": 1}
    picked = {"words": [dict(own_ok, **{"from": 2, "own": own_ok}), dict(own_crowded, **{"from": 2, "own": own_crowded})],
              "sources": {"2": {"file": "/library/2.ja.srt"}}}
    back = runner._own_lines(picked, lambda w: True)
    assert sorted(back) == [("大衆", "タイシュウ"), ("迷宮", "メイキュウ")]
    assert picked["words"] == [own_ok], "the i+1 own line is taken back; the other is not"
    assert picked["left"] == [{"word": "大衆", "reading": "タイシュウ", "why": L.LEFT_NOT_I1}]
    assert "sources" not in picked


# --- Best: a word whose own line isn't i+1 looks elsewhere -------------------------------------------------------- #

class _BestSteps:
    def __init__(self):
        self.settings = {"connect_sentence_dial": sentences.BEST}

    def _settings(self, lang):
        return self.settings

    def video(self, lang, job):
        return f"/videos/{job['item_id']}.mkv"


class _UsedLedger:
    @staticmethod
    def used_lines(lang):
        return set()

    def transaction(self):
        import contextlib
        return contextlib.nullcontext()


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_best_moves_a_word_whose_own_line_isnt_i1_to_another_episodes_line_the_score_ranks_no_better(monkeypatch,
                                                                                                    lang):
    # why: Best moved a word only for a strictly better line by the score — a well-remembered episode's crowded line
    # kept it home; its own line isn't i+1, so the other episode is asked (its cut counts the card again)
    word, reading = WORDS[lang][0]
    here = f"/library/1.{lang}.srt"
    other = sentences.Choice(f"/library/2.{lang}.srt", 2, "迷宮の奥へ", 0, 0.1, False, True, cost=0.5)
    mine = sentences.Choice(here, 1, "迷宮の前で", 1, 0.9, True, True, cost=0.2)
    monkeypatch.setattr(runner, "_spoiled", lambda *a: False)
    monkeypatch.setattr(sentences, "choose", lambda *a, **k: {(word, reading): [other, mine]})
    assert not sentences.better(other, mine), "the score alone keeps it home"
    words = [{"word": word, "reading": reading, "line_text": "迷宮の前で", "other_new": 1}]
    kept, moved = runner._best(_BestSteps(), _UsedLedger(), lang, {"id": "j1", "item_id": 1, "kind": "mine"}, words,
                               here)
    assert moved == [] and kept == [dict(words[0], **{"from": 2})]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_best_keeps_a_word_whose_own_line_is_i1_home_unless_the_score_calls_another_better(monkeypatch, lang):
    # why: the rule only adds a look for a word that needs one — an i+1 word stays as Best ranks it today
    word, reading = WORDS[lang][0]
    here = f"/library/1.{lang}.srt"
    other = sentences.Choice(f"/library/2.{lang}.srt", 2, "迷宮の奥へ", 0, 0.1, False, True, cost=0.5)
    mine = sentences.Choice(here, 1, "迷宮の前で", 0, 0.9, True, True, cost=0.2)
    monkeypatch.setattr(runner, "_spoiled", lambda *a: False)
    monkeypatch.setattr(sentences, "choose", lambda *a, **k: {(word, reading): [other, mine]})
    words = [{"word": word, "reading": reading, "line_text": "迷宮の前で", "other_new": 0}]
    kept, moved = runner._best(_BestSteps(), _UsedLedger(), lang, {"id": "j1", "item_id": 1, "kind": "mine"}, words,
                               here)
    assert moved == [] and kept == words
    # ...and the score's strictly better line elsewhere still takes it, as Best did before (CONNECT-IPLUS1 adds a
    # look, never takes one away)
    better = sentences.Choice(f"/library/2.{lang}.srt", 2, "迷宮の奥へ", 0, 0.1, False, True, cost=0.1)
    monkeypatch.setattr(sentences, "choose", lambda *a, **k: {(word, reading): [better, mine]})
    kept, moved = runner._best(_BestSteps(), _UsedLedger(), lang, {"id": "j1", "item_id": 1, "kind": "mine"}, words,
                               here)
    assert moved == [] and kept == [dict(words[0], **{"from": 2})]


# --- Swap: its own pick takes an i+1 line first ------------------------------------------------------------------ #

class _Picker:
    """The one picker as Swap asks it: `lines[top]` the choices of each ask, best first (the score's: `cost` set)."""

    def __init__(self, lines):
        self.lines, self.asked = lines, []

    def choose(self, language, keys, top=1, **kw):
        self.asked.append(top)
        return {k: list(self.lines[top]) for k in keys}


def _line(item, text, others):
    return sentences.Choice(f"/library/{item}.ja.srt", item, text, others, 0.5, False, True, cost=float(others))


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_swap_takes_an_i1_line_from_the_wider_ask_over_the_scores_first_crowded_one(monkeypatch, lang):
    # why (C7): 表明 / 澄む / 列強 were swapped onto the picker's first line, other new words and all
    from app.connect import swap
    crowded, clean = _line(3, "知名度もある候補者が意思を表明した", 1), _line(4, "彼は意思を表明した", 0)
    picker = _Picker({1: [crowded], sentences.TOP: [crowded, clean]})
    monkeypatch.setattr(swap, "_picker", lambda: picker)
    got = swap._chosen(lang, {("表明", "ヒョウメイ")}, (), None, set(), None, used=set())
    assert got == (4, "彼は意思を表明した") and picker.asked == [1, sentences.TOP]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_swap_keeps_the_scores_first_line_when_it_is_i1_or_when_no_line_is(monkeypatch, lang):
    # why: one ask as before for an i+1 first line; no i+1 line anywhere: the picker's first, as before (the learner
    # pressed Swap on this card — the swap is never refused for it)
    from app.connect import swap
    crowded, other, clean = _line(3, "知名度もある候補者が意思を表明した", 1), _line(5, "王選の候補者が表明した", 2), \
        _line(4, "彼は意思を表明した", 0)
    first = _Picker({1: [clean], sentences.TOP: [clean]})
    monkeypatch.setattr(swap, "_picker", lambda: first)
    assert swap._chosen(lang, {("表明", "ヒョウメイ")}, (), None, set(), None, used=set())[0] == 4
    assert first.asked == [1]
    none = _Picker({1: [crowded], sentences.TOP: [crowded, other]})
    monkeypatch.setattr(swap, "_picker", lambda: none)
    assert swap._chosen(lang, {("表明", "ヒョウメイ")}, (), None, set(), None, used=set())[0] == 3


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_swap_on_a_picker_error_at_the_wider_ask_takes_the_first_asks_line(monkeypatch, lang):
    # why: the first ask's line was crowded and the wider ask failed — the swap goes on with the line it had (the
    # learner pressed Swap), never waits for nothing as it did when an error returned no line
    from app.connect import swap
    crowded = _line(3, "知名度もある候補者が意思を表明した", 1)

    class _Failing(_Picker):
        def choose(self, language, keys, top=1, **kw):
            if top != 1:
                raise RuntimeError("the token store is busy")
            return super().choose(language, keys, top=top, **kw)
    picker = _Failing({1: [crowded]})
    monkeypatch.setattr(swap, "_picker", lambda: picker)
    assert swap._chosen(lang, {("表明", "ヒョウメイ")}, (), None, set(), None, used=set()) == (3, crowded.text)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_swap_job_is_never_held_by_the_gate_its_one_word_is_made_on_a_crowded_line(tmp_path, monkeypatch, lang):
    # why: a Swap is the learner's press on one card — its line is theirs or Swap's own choice; the gate that holds a
    # mined episode's crowded words must never refuse it
    from app.connect.ledger import SWAP
    word, reading = WORDS[lang][1]

    class SwapSteps(FakeSteps):
        def pick(self, lang_, job, video):  # a swap job names its one word, as `verbs.pick` reads it for the job
            if job.get("kind") == SWAP:
                job = dict(job, kind="level")
            got = super().pick(lang_, job, video)
            for w in got["words"]:
                w["other_new"] = 2
            return got
    monkeypatch.setattr(runner, "_swap_look", lambda *a, **k: None)     # the swap queue isn't this test's
    steps = SwapSteps(str(tmp_path), {"line": {lang: [1]}, "queue": {lang: []}})
    path = str(tmp_path / "ledger.sqlite")
    with Ledger(path) as ledger:
        with ledger.transaction():
            job = ledger.queue_swap(lang, 1, word, reading, "2026-12-20T05:00:00", store_id="store-1")
        runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
        state = ledger.job_by_id(job)["state"]
    assert state == "done"
    assert [e[3] for e in steps.log if e[0] == "mine"] == [[word]], "the swap's one word goes to Anki Miner"
    assert not [x for x in (L.left_of(lang, [1], path).get(1) or ()) if x["why"] == L.LEFT_NOT_I1]
