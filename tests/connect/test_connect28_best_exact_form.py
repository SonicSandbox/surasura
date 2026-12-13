"""Under *Card sentences: Best*, a word borrows another episode's line only when that line gives its card the word's
own form (CONNECT-28 s5; OPEN 30 a, 2026-12-12).

Best cut それじゃ from episode 03's でも それじゃあ 私の気が… on the Bocchi library: the line names the card それじゃあ
(`pick.card_front`, the form Anki Miner makes and checks for a duplicate), so the learner, who has a それじゃ card,
got a near-copy that Nearest's own line (a duplicate there) never made. Now such a word keeps its own line and its
duplicate check; a word whose line there gives the same front is still cut there, and an inflected line (食べた, 食べ
ます) is the same front (食べる). Under *Spoilers* too (s6, Sonic 2026-12-13): a word whose own line is past what
you've watched has no own line to keep, so it borrows only a watched line with its own front — with none, it waits
for its episode.

Against `FakeSteps` and a real ledger (its pick names each episode's front from the plan's `fronts`), and the real
pick over real Japanese and Chinese lines for what a front is. No live Anki, no Anki Miner, no sleeps.
"""
import pytest

from app import analyzer, cues
from app.connect import level, pick, runfile, runner
from app.connect.ledger import Ledger, waiting_of
from tests.connect.fake_steps import FakeSteps

pytestmark = pytest.mark.usefixtures("_no_real_backoff")

# (the word, its reading), its own line's front, the other episode's front: a longer form, another script
NEAR = {"ja": (("それじゃ", "ソレジャ"), "それじゃあ"), "zh": (("排队", "páiduì"), "排隊")}
# a word whose line there gives the same front: still cut there
SAME = {"ja": ("溜め息", "タメイキ"), "zh": ("夜市", "yèshì")}


@pytest.fixture
def _no_real_backoff(monkeypatch):
    monkeypatch.setattr(runfile.time, "sleep", lambda s: None)


def _best_from(monkeypatch, keys, item=2, unwatched=False):
    """`_best` as the dial answers when every word of `keys` has its clearest sentence in episode `item`."""
    def best(steps, ledger, lang, job, words, here):
        out = []
        for w in words:
            if (w["word"], w["reading"]) in keys:
                w = dict(w, **{"from": item})
                if unwatched:
                    w[runner.UNWATCHED] = True
            out.append(w)
        return out, []
    monkeypatch.setattr(runner, "_best", best)


def _steps(tmp_path, lang, words, fronts):
    """Episode 1 (mined) and episode 2 (never queued) both say `words`; episode 2's lines name them by `fronts`."""
    plan = {"line": {lang: [1]}, "queue": {lang: [1]}, "words": {"1": words, "2": words},
            "fronts": {"2": fronts}}
    return FakeSteps(str(tmp_path), plan)


def _run(steps, path, lang):
    with Ledger(path) as ledger:
        runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
        jobs = [(j["id"], j.get("kind") or "mine", j["state"]) for j in ledger.jobs(lang)]
        picked = ledger.picked(jobs[0][0])
        made = sorted(o["word"] for o in ledger.outcomes(jobs[0][0]) if o["outcome"] == "made")
    return jobs, picked, made


def _mines(steps):
    return [(e[1], e[2], e[3]) for e in steps.log if e[0] == "mine"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_word_whose_better_line_gives_its_card_a_longer_form_keeps_its_own_line(tmp_path, monkeypatch, lang):
    # why: それじゃ cut from それじゃあ's line became a それじゃあ card — a near-copy of the learner's それじゃ card that
    # Nearest's line, a duplicate, never made (Bocchi, every Best run); 排队 from a traditional file's 排隊 the same
    key, there = NEAR[lang]
    _best_from(monkeypatch, {key})
    steps = _steps(tmp_path, lang, [key], {key[0]: there})
    jobs, picked, made = _run(steps, str(tmp_path / "ledger.sqlite"), lang)
    assert [(kind, state) for _id, kind, state in jobs] == [("mine", "done")]
    word = next(w for w in picked["words"] if w["word"] == key[0])
    assert "from" not in word and word["sent"] == [key[0]], "its own line: the front Nearest sends"
    assert "sources" not in picked, "no episode is cut from"
    assert ("fit", 2) not in steps.log, "the other episode isn't checked: nothing is cut there"
    assert _mines(steps) == [(1, 1, [key[0]])] and made == [key[0]], "one call, the word made on its own line"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_word_whose_line_there_gives_the_same_front_is_still_cut_there_beside_one_that_isnt(tmp_path,
                                                                                               monkeypatch, lang):
    # why: the rule is the form's, never the episode's — a word the other line names as its own line does keeps
    # Best's better sentence, in the same call, while the near form beside it stays home
    near, there = NEAR[lang]
    same = SAME[lang]
    _best_from(monkeypatch, {near, same})
    steps = _steps(tmp_path, lang, [near, same], {near[0]: there})
    jobs, picked, made = _run(steps, str(tmp_path / "ledger.sqlite"), lang)
    by_word = {w["word"]: w for w in picked["words"]}
    assert by_word[same[0]]["from"] == 2 and by_word[same[0]]["own"]["word"] == same[0], "cut there"
    assert "from" not in by_word[near[0]], "the near form keeps its own line"
    assert list(picked["sources"]) == ["2"] and ("fit", 2) in steps.log
    assert _mines(steps) == [(1, 1, [near[0], same[0]])], "one batch: one Anki Miner call"
    assert made == sorted([near[0], same[0]])


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_word_whose_own_line_is_past_what_you_watched_waits_rather_than_take_a_safe_line_in_another_form(
        tmp_path, monkeypatch, lang):
    # why: CONNECT-28 s6 (Sonic, 2026-12-13): exact form under *Spoilers* too — its own line can't be cut (SPOILER-
    # FALLBACK), so a watched line that names its card otherwise (それじゃあ for それじゃ) is no card either: the word
    # waits for its episode; a word whose watched line gives the same front is still cut there, in the same job
    near, there = NEAR[lang]
    same = SAME[lang]
    _best_from(monkeypatch, {near, same}, unwatched=True)
    steps = _steps(tmp_path, lang, [near, same], {near[0]: there})
    path = str(tmp_path / "ledger.sqlite")
    jobs, picked, made = _run(steps, path, lang)
    assert [(kind, state) for _id, kind, state in jobs] == [("mine", "done")]
    assert [w["word"] for w in picked["words"]] == [same[0]], "the near form isn't sent: not its own line, not there"
    assert picked["words"][0]["from"] == 2 and list(picked["sources"]) == ["2"]
    assert _mines(steps) == [(1, 1, [same[0]])] and made == [same[0]]
    with Ledger(path) as ledger:
        assert waiting_of(ledger.conn, lang) == {1: [near]}, "it waits on its own episode, once"


# the word, its own line's front, the other episode's front, borrowed? — the own line's front is the measure, never
# the list's spelling: 格好良い said かっこいい here and ｶｯｺいい there (Bocchi 01 / 02), or 格好良い there; a traditional
# file mined under a simplified list (排隊) against a simplified file's 排队; the same spelling both sides
OWN_FORMS = {
    "ja": [(("格好良い", "カッコウヨイ"), "かっこいい", "ｶｯｺいい", False),
           (("格好良い", "カッコウヨイ"), "かっこいい", "格好良い", False),
           (("格好良い", "カッコウヨイ"), "かっこいい", "かっこいい", True)],
    "zh": [(("排队", "páiduì"), "排隊", "排队", False),
           (("排队", "páiduì"), "排隊", "排隊", True)],
}


@pytest.mark.parametrize("unwatched", [False, True], ids=["watched", "unwatched"])
@pytest.mark.parametrize("case", [(lang, *c) for lang, cases in OWN_FORMS.items() for c in cases],
                         ids=lambda c: f"{c[0]}-{c[2]}-{c[3]}")
def test_the_measure_is_the_front_its_own_line_gives_never_the_lists_spelling(tmp_path, monkeypatch, case,
                                                                              unwatched):
    # why: Nearest's card is named by its own line's front (かっこいい), and that is the card the learner may have:
    # a line there that names it by the list's spelling (格好良い) or a half-width one is another card all the same,
    # while one that says かっこいい too is the same card with a better sentence — under *Spoilers* too (s6), where
    # the word that isn't borrowed waits instead of going home
    lang, key, own, there, borrowed = case
    _best_from(monkeypatch, {key}, unwatched=unwatched)
    steps = FakeSteps(str(tmp_path), {"line": {lang: [1]}, "queue": {lang: [1]}, "words": {"1": [key], "2": [key]},
                                      "fronts": {"1": {key[0]: own}, "2": {key[0]: there}}})
    path = str(tmp_path / "ledger.sqlite")
    jobs, picked, made = _run(steps, path, lang)
    word = next((w for w in picked["words"] if w["word"] == key[0]), None)
    if unwatched and not borrowed:
        assert word is None and made == [] and "sources" not in picked
        with Ledger(path) as ledger:
            assert waiting_of(ledger.conn, lang) == {1: [key]}
        return
    assert (word.get("from") == 2) is borrowed and word["sent"] == [there if borrowed else own]
    assert ("sources" in picked) is borrowed and made == [key[0]]


# --- with the real `_best` (only the sentences and the watched files stood in: test_spoiler_fallback's harness) --- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("spoilers", ["allowed", "none"])
def test_the_real_best_keeps_a_near_form_home_and_under_spoilers_it_waits(tmp_path, monkeypatch, lang, spoilers):
    # why: `_best` marks the word whose own line is unwatched (`UNWATCHED`) — at *Allowed* a word whose better line
    # names its card otherwise is made from its own episode, beside a word cut there; with nothing watched it has no
    # line in its own form to be cut from and waits, beside the word with no watched line at all (s6)
    from tests.connect import test_spoiler_fallback as sf
    far, waits, ok = sf.WORDS[lang]
    sf._watched(monkeypatch)
    sf._sentences(monkeypatch, lang)
    plan = dict(sf._plan(lang, "new"), fronts={str(sf.THERE): {far[0]: far[0] + "ー"}})   # (a drawn-out front there)
    steps = sf._Steps(str(tmp_path), plan, spoilers=spoilers, dial="best")
    jobs = sf._run(steps, str(tmp_path / "ledger.sqlite"), lang)
    assert [state for _id, _kind, state in jobs] == ["done"], jobs
    tried = set(sf._tried(steps))
    if spoilers == "allowed":
        assert tried == {(far[0], sf.HERE), (waits[0], sf.HERE), (ok[0], sf.THERE)}, tried
        assert sf._cards(tmp_path) == sorted([far[0], waits[0], ok[0]])
    else:
        assert tried == {(ok[0], sf.THERE)}, tried
        assert sf._cards(tmp_path) == [ok[0]]
        sf._assert_waits(str(tmp_path / "ledger.sqlite"), lang, [waits, far])


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_near_form_that_waited_is_made_once_from_its_own_line_after_you_watch_its_episode(tmp_path, monkeypatch,
                                                                                            lang):
    # why: waiting is no loss — once its episode is watched, the look's level job there (`level.unwait`'s) makes it
    # from its own line, named by its own front, exactly once (or Anki Miner finds it a duplicate, as それじゃ)
    from tests.connect import test_spoiler_fallback as sf
    far, waits, ok = sf.WORDS[lang]
    sf._watched(monkeypatch)
    sf._sentences(monkeypatch, lang)
    plan = dict(sf._plan(lang, "new"), fronts={str(sf.THERE): {far[0]: far[0] + "ー"}})
    path = str(tmp_path / "ledger.sqlite")
    sf._run(sf._Steps(str(tmp_path), plan, spoilers="none", dial="best"), path, lang)
    sf._assert_waits(path, lang, [waits, far])
    sf._watched(monkeypatch, sf.HERE)                       # you watch the mined episode
    with Ledger(path) as ledger, ledger.transaction():
        keys = waiting_of(ledger.conn, lang)[sf.HERE]
        assert ledger.queue_level(lang, sf.HERE, keys, source=level.BEST, store_id="store-1") is not None
    later = sf._Steps(str(tmp_path), {"line": {lang: [sf.HERE]}, "words": plan["words"], "fronts": plan["fronts"]},
                      spoilers="none", dial="best")
    sf._run(later, path, lang)
    assert sorted(sf._tried(later)) == sorted([(far[0], sf.HERE), (waits[0], sf.HERE)])
    assert sf._cards(tmp_path) == sorted([far[0], waits[0], ok[0]]), "each word once"
    with Ledger(path) as ledger:
        assert waiting_of(ledger.conn, lang) == {}


def test_an_older_saved_word_without_its_names_is_compared_by_its_word(monkeypatch):
    # why: a word with no `sent` (a stand-in's, or a pick saved before it carried one) is named by its word: the same
    # word there is cut there, a longer form is not — never an error out of the pick
    key, there = NEAR["ja"]
    same = SAME["ja"]

    class Steps:
        def video(self, lang, job):
            return "/library/2.mkv"

        def pick(self, lang, job, video):
            return {"subtitle": "/runs/2.srt", "file": "/library/2.ja.srt",
                    "words": [{"word": key[0], "reading": key[1], "sent": [there]},
                              {"word": same[0], "reading": same[1]}]}

        def pairing(self, lang, job):
            return None

        def title(self, lang, job):
            return "Episode 2"

    words = [{"word": key[0], "reading": key[1], "from": 2}, {"word": same[0], "reading": same[1], "from": 2}]
    out, sources = runner._borrow(Steps(), "ja", {"id": "j1", "item_id": 1}, words)
    by_word = {w["word"]: w for w in out}
    assert "from" not in by_word[key[0]] and by_word[same[0]]["from"] == 2
    assert list(sources) == ["2"]


# --------------------------------------------------------------------------- #
# What a front is: the real pick over real lines (the stand-in's premise)
def _srt(tmp_path, name, lines):
    path = tmp_path / name
    path.write_text("\n".join(f"{n}\n00:00:{a:02},000 --> 00:00:{a + 2:02},500\n{text}\n"
                              for n, (a, text) in enumerate(lines, 1)), encoding="utf-8")
    return str(path)


def _fronts(tmp_path, name, lines, lang, word, script="asis"):
    """{line start: the front the real pick names `word` by there}, one pick a line (only `word` new)."""
    out = {}
    for n, line in enumerate(lines):
        read = cues.read(_srt(tmp_path, f"{n}.{name}", [line]), lang)
        tokens = cues.tokens(read, lang, script=script)
        chosen = pick.pick(read, tokens, lang, lambda key: key[0] != word, mode="unknown")["words"]
        out[line[0]] = [(w["word"], w["sent"][0]) for w in chosen if w["word"] == word]
    return out


def test_the_real_pick_names_それじゃあs_line_by_its_longer_form_and_an_inflected_verb_by_its_dictionary_form(
        tmp_path):
    # why: the rule compares these fronts — それじゃ and それじゃあ are one list word (UniDic's lemma) with two card
    # fronts, while 食べた and 食べます are one front (食べる): inflection never stops a borrow
    analyzer.SANITIZE_JA = True             # as analyzer.main sets it (conftest restores the global)
    got = _fronts(tmp_path, "ja.srt", [(10, "それじゃ次の曲いこっか。"), (20, "でも それじゃあ 私の気が収まりません！")],
                  "ja", "それじゃ")
    assert got == {10: [("それじゃ", "それじゃ")], 20: [("それじゃ", "それじゃあ")]}
    got = _fronts(tmp_path, "ja.srt", [(10, "昨日はラーメンを食べた。"), (20, "毎朝パンを食べます。")], "ja", "食べる")
    assert got == {10: [("食べる", "食べる")], 20: [("食べる", "食べる")]}


def test_the_real_pick_names_a_traditional_lines_word_by_its_own_spelling_under_simplified(tmp_path):
    # why: with the list in simplified, 排队 is one word in both files, but a traditional file's line names the card
    # 排隊 (the file's own spelling) — another front, as それじゃあ is
    got = _fronts(tmp_path, "zh.srt", [(10, "我们在夜市排队买小吃。"), (20, "我們在夜市排隊買小吃。")], "zh", "排队",
                  script="s")
    assert got == {10: [("排队", "排队")], 20: [("排队", "排隊")]}
