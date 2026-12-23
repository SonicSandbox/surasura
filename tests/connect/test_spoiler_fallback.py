"""SPOILER-FALLBACK (3.0.27; TheForge `3.0/research/optimize-2026-12-11/CONNECT.md`): under *Spoilers* a word of an
episode past what you've watched is cut from a watched episode's line (`runner._best` names it `from`) or waits — and
it must still wait when that line fails later, never go back to the unwatched episode's own line.

Three fallbacks put a word cut from another episode back on its own line (`own`, the mined episode's, `_own_lines`):
  1. the other episode's pick gives no subtitle or not the word (`_borrow`, at the pick);
  2. the other episode's timing check fails, or its pairing changed between the pick and the check (`_fit_sources`);
  3. Anki Miner answers not found, media failed or a run error on that line (`_back_home`): the job's very next batch
     in the same call, and a restart from the saved pick.
Each is run through the whole job (pick → fit → mine), for an automatic and a level job, in Japanese and Chinese, with
a mixed batch (one word's line fails, another's on the same episode is made) and the word with no watched line at all.
Each attempt Anki Miner gets is recorded with the item its line is cut from (`from`, else the job's own item).

The controls keep today's fallback: *Allowed*, an episode you've watched, and *Mine this* / *Mine now* (an ask) still
use the episode's own line; a pairing change after the check re-picks (already safe).

Against `FakeSteps` and a real ledger, with the real `_best`, `_borrow`, `_fit_sources` and `_back_home`; only the
sentences (`sentences.choose`) and the watched files (`sentences.spoiler_files`) are stood in. Real Japanese and
Chinese words; no live Anki, no library, no learner data, no sleeps.
"""
import os

import pytest

from app.connect import fit_check, level, runfile, runner, sentences
from app.connect.ledger import Ledger, _now, waiting_of
from tests.connect.fake_steps import FakeAnki, FakeSteps, Killed

pytestmark = pytest.mark.usefixtures("_no_real_backoff")

HERE, THERE = 7, 2              # the mined episode 7 (unwatched) · episode 3, watched (its item id 2, as the fixture's)
ELSE = 3                        # another watched episode (episode 2 of the show, item 3): the two-episode batch
# per language: the word whose watched line fails, a word with no watched line at all, a word whose watched line works
WORDS = {"ja": (("冒険", "ボウケン"), ("迷宮", "メイキュウ"), ("気配", "ケハイ")),
         "zh": (("冒险", "màoxiǎn"), ("迷宫", "mígōng"), ("气氛", "qìfēn"))}
LINE = {"ja": "明日から冒険に出かけよう。気配がする。", "zh": "我们明天去冒险吧，气氛很好。"}
FAILURES = ["no-word", "no-subtitle", "not-timed", "pairing-before-fit", "not_found", "media_failed", "run-error"]
WHOLE = ("no-subtitle", "not-timed", "pairing-before-fit")    # episode 3 itself fails: every word cut there loses it


@pytest.fixture
def _no_real_backoff(monkeypatch):
    monkeypatch.setattr(runfile.time, "sleep", lambda s: None)


def _file(item):
    return f"/library/{item}.ja.srt"            # FakeSteps.pick's file for an item


def _watched(monkeypatch, *items):
    """*Spoilers*' safe files: `items`' (none: nothing watched — episode 7 is past what you've watched)."""
    safe = frozenset(os.path.normcase(os.path.abspath(_file(i))) for i in items)
    monkeypatch.setattr(sentences, "spoiler_files", lambda language, ai, mode: safe)


def _sentences(monkeypatch, lang, ok_from=THERE):
    """The score's answer: the failing word has a line in episode 3 (item 2, a video on this PC), the working one
    there too (or in `ok_from`); the waiting word has none in anything watched. (Best at Allowed compares it with the
    episode's own line: the other one is the better.)"""
    far, waits, ok = WORDS[lang]
    line = {item: sentences.Choice(_file(item), item, LINE[lang], 0, 0.1, False, True) for item in (THERE, ELSE)}
    monkeypatch.setattr(sentences, "choose", lambda language, keys, **kw: {
        k: ([line[THERE]] if k == far else [line[ok_from]] if k == ok else []) for k in keys})
    monkeypatch.setattr(sentences, "context_of", lambda language, here: 0.0)
    monkeypatch.setattr(sentences, "better", lambda a, b: True)


class _Steps(FakeSteps):
    """FakeSteps with the settings `_best` reads (*Spoilers*, the dial), another episode's pick as its own (whatever
    the job's kind), and every Anki Miner attempt recorded as (job item, attempt, [(word, item its line is cut
    from)]). Plan keys of its own: `fail` (the outcome Anki Miner gives the failing word on episode 3's line, its
    first batch only), `no_subtitle` (episode 3's pick has none), `kill_after_write` (killed after the first batch
    that made a card, its outcomes saved), `retime_at_fit` (episode 3 re-timed while episode 7's own check runs),
    `retime_after_fit` (… once episode 3's own check passed), `stop` (the batch with the failed line ends at your
    *Stop*: Anki Miner read its cancel file); `read_back` records each tag read-back's words."""

    def __init__(self, folder, plan, spoilers="none", dial="nearest"):
        super().__init__(folder, plan)
        self.settings = {"connect_sentence_dial": dial, "logic": {"spoilers": spoilers}}
        self.attempts, self.read_back = [], []

    def _settings(self, lang):
        return self.settings

    def pick(self, lang, job, video):
        if job["item_id"] == HERE:
            return super().pick(lang, job, video)
        got = super().pick(lang, dict(job, kind="new"), video)      # (FakeSteps picks a level job's own words)
        if job["item_id"] == THERE and self.plan.get("no_subtitle"):
            got["subtitle"] = None
        return got

    def fit(self, lang, job, pairing, video, subtitle):
        got = super().fit(lang, job, pairing, video, subtitle)
        if job["item_id"] == THERE and self.plan.get("not_timed"):
            return (fit_check.NOT_TIMED, "tsubasa", "Not timed to its video, so no cards.", 0.0)
        if job["item_id"] == HERE and self.plan.pop("retime_at_fit", None):
            self.plan["pairings"] = {str(THERE): {"sha256": "b2"}}
        if job["item_id"] == THERE and self.plan.pop("retime_after_fit", None):
            self.plan["pairings"] = {str(THERE): {"sha256": "b2"}}
        return got

    def mine(self, lang, job, picked, words, attempt):
        self.attempts.append((job["item_id"], attempt, [(w["word"], w.get("from") or job["item_id"]) for w in words]))
        far = WORDS[lang][0]
        fail = self.plan.pop("fail", None)
        there = [w for w in words if fail and w.get("from") == THERE and (w["word"], w["reading"]) == far]
        got = super().mine(lang, job, picked, [w for w in words if w not in there], attempt)
        for w in there:
            row = {"word": w["word"], "reading": w["reading"], "note_id": None, "line_start": w["line_start"]}
            got["outcomes"].append(dict(row, outcome="not_attempted", run_error="VIDEO_UNREADABLE")
                                   if fail == "run-error" else dict(row, outcome=fail))
        if there and self.plan.pop("stop", None):
            got["stopped"] = True
        return got

    def by_tag(self, lang, job, picked, words):
        self.read_back.append([w["word"] for w in words])
        return super().by_tag(lang, job, picked, words)

    def after_write(self, lang):
        super().after_write(lang)
        if self.plan.pop("kill_after_write", None):
            raise Killed("after-write")


def _plan(lang, kind, failure=None):
    far, waits, ok = WORDS[lang]
    plan = {"line": {lang: [HERE]}, "words": {str(HERE): [far, waits, ok], str(THERE): [far, ok], str(ELSE): [ok]}}
    if kind == "level":
        plan["level"] = [(lang, HERE, [far, waits, ok])]
    else:
        plan["queue"] = {lang: [HERE]}
    if failure == "no-word":
        plan["words"][str(THERE)] = [ok]
    elif failure == "no-subtitle":
        plan["no_subtitle"] = True
    elif failure == "not-timed":
        plan["not_timed"] = True
    elif failure == "pairing-before-fit":
        plan["pairings"], plan["retime_at_fit"] = {str(THERE): {"sha256": "a1"}}, True
    elif failure == "pairing-after-fit":
        plan["pairings"], plan["retime_after_fit"] = {str(THERE): {"sha256": "a1"}}, True
    elif failure:
        plan["fail"] = failure
    return plan


def _run(steps, path, lang):
    with Ledger(path) as ledger:
        runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
        return [(j["id"], j.get("kind") or "mine", j["state"]) for j in ledger.jobs(lang)]


def _tried(steps):
    """Every (word, item its line is cut from) Anki Miner was sent, in order."""
    return [pair for _item, _attempt, words in steps.attempts for pair in words]


def _cards(tmp_path):
    return sorted(FakeAnki(str(tmp_path / "anki.json")).words())


def _assert_waits(path, lang, words):
    """One waiting entry for each of `words` (no duplicate), on the mined episode, and nothing else waits."""
    with Ledger(path) as ledger:
        got = waiting_of(ledger.conn, lang)
    assert sorted(got.get(HERE) or ()) == sorted(words) and len(got.get(HERE) or ()) == len(words), got
    assert set(got) <= {HERE}, got


# --- the three fallbacks under *None*: the word waits, never its unwatched episode's own line ----------------------- #

@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("kind", ["new", "level"])
@pytest.mark.parametrize("failure", FAILURES)
def test_under_none_a_watched_line_that_fails_never_hands_the_word_its_unwatched_line(tmp_path, monkeypatch, lang,
                                                                                    kind, failure):
    # why: CONNECT.md's three paths — the pick knew episode 7 is unwatched and cut 冒険 from episode 3's line; when that
    # line failed after the pick, `_borrow` / `_own_lines` gave 冒険 back its line in episode 7: a card from an episode
    # the learner hasn't watched. It waits instead (counted once, with 迷宮, which never had a watched line). Where only
    # 冒険's line failed, the word whose line on episode 3 works is still made there, in the same job (a mixed batch);
    # where episode 3 itself failed, that word lost its line too and waits with it
    far, waits, ok = WORDS[lang]
    _watched(monkeypatch)
    _sentences(monkeypatch, lang)
    steps, path = _Steps(str(tmp_path), _plan(lang, kind, failure)), str(tmp_path / "ledger.sqlite")
    jobs = _run(steps, path, lang)
    assert [state for _id, _kind, state in jobs] == ["done"], jobs
    tried = _tried(steps)
    assert [pair for pair in tried if pair[1] == HERE] == [], f"an attempt cut from unwatched episode 7: {tried}"
    if failure in WHOLE:
        assert tried == [] and _cards(tmp_path) == []
        _assert_waits(path, lang, [waits, far, ok])
    else:
        assert (ok[0], THERE) in tried and waits[0] not in {w for w, _i in tried}
        assert _cards(tmp_path) == [ok[0]], "the working line's word made once; nothing else"
        _assert_waits(path, lang, [waits, far])


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("kind", ["new", "level"])
@pytest.mark.parametrize("failure", WHOLE)
def test_under_none_one_episode_failing_leaves_the_other_episodes_words_on_their_lines(tmp_path, monkeypatch, lang,
                                                                                     kind, failure):
    # why: a batch cut from two watched episodes — episode 3 fails whole (no subtitle, not timed, re-timed), episode 2
    # (item 3) is fine: only episode 3's word waits; the other is made from its own watched line in the same job
    far, waits, ok = WORDS[lang]
    _watched(monkeypatch)
    _sentences(monkeypatch, lang, ok_from=ELSE)
    steps, path = _Steps(str(tmp_path), _plan(lang, kind, failure)), str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    assert _tried(steps) == [(ok[0], ELSE)]
    assert _cards(tmp_path) == [ok[0]]
    _assert_waits(path, lang, [waits, far])


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("kind", ["new", "level"])
def test_under_none_a_restart_after_the_failed_line_never_sends_the_unwatched_line(tmp_path, monkeypatch, lang, kind):
    # why: the lead's 18:28 note — `_mine` keeps its `words` across batches AND reads the saved pick on a restart:
    # Connect stopped right after the batch whose line failed (its outcomes and the changed pick saved) must not
    # resume with 冒険 on episode 7's line either; nothing is made twice
    far, waits, ok = WORDS[lang]
    _watched(monkeypatch)
    _sentences(monkeypatch, lang)
    path = str(tmp_path / "ledger.sqlite")
    plan = dict(_plan(lang, kind, "not_found"), kill_after_write=True)
    first = _Steps(str(tmp_path), plan)
    with pytest.raises(Killed):
        _run(first, path, lang)
    again = _Steps(str(tmp_path), _plan(lang, kind))
    jobs = _run(again, path, lang)
    assert [state for _id, _kind, state in jobs] == ["done"], jobs
    tried = _tried(first) + _tried(again)
    assert [pair for pair in tried if pair[1] == HERE] == [], f"an attempt cut from unwatched episode 7: {tried}"
    assert _cards(tmp_path) == [ok[0]]
    _assert_waits(path, lang, [waits, far])


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("kind", ["new", "level"])
@pytest.mark.parametrize("failure", ["not_found", "run-error"])
def test_a_pick_the_old_fallback_already_sent_home_is_not_resumed_on_the_unwatched_line(tmp_path, monkeypatch, lang,
                                                                                         kind, failure):
    # why: the lead's s4 card — a build before this fix restored 冒険's own line in place (no `from`, no `own`, no mark)
    # and saved that pick before its next batch; stopped there (an update staged between two batches), the fixed
    # build resumes the saved pick and sends 冒険 from unwatched episode 7. Run 1 is the old writer: this file's
    # harness with `_unwatched_of` answering "allowed" (fa960c19's `_back_home` had no such check; its saved pick is
    # the same, checked against fa960c19's own runner by the s5 evidence script), the mark stripped as it never wrote it,
    # and *Spoilers*' mode too (`runner.SPOILERS`: no older build saved one) — so the resumed job is picked again
    far, waits, ok = WORDS[lang]
    _watched(monkeypatch)
    _sentences(monkeypatch, lang)
    path, MARK = str(tmp_path / "ledger.sqlite"), getattr(runner, "UNWATCHED", None)
    with monkeypatch.context() as old:
        old.setattr(runner, "_unwatched_of", lambda *a: (lambda w: False))
        first = _Steps(str(tmp_path), dict(_plan(lang, kind, failure), staged_after="mine"))
        _run(first, path, lang)
    with Ledger(path) as ledger:
        (job,) = ledger.jobs(lang)
        picked = ledger.picked(job["id"])
        for w in picked["words"]:
            w.pop(MARK, None)
            (w.get("own") or {}).pop(MARK, None)
        picked.pop(getattr(runner, "SPOILERS", None), None)
        ledger.set_state(job["id"], job["state"], picked=picked)
        assert [w for w in picked["words"] if w["word"] == far[0]][0].get("from") is None, "the bare own line saved"
    assert [pair for pair in _tried(first) if pair[1] == HERE] == [], "run 1 stopped before its next batch"
    again = _Steps(str(tmp_path), _plan(lang, kind, failure))      # (episode 3's line answers the same again)
    _run(again, path, lang)
    tried = _tried(again)
    assert again.log.count(("pick", HERE)) == 1, "picked again"
    assert tried == [(far[0], THERE)], f"only 冒険, from watched episode 3: {tried}"
    assert _cards(tmp_path) == [ok[0]]
    _assert_waits(path, lang, [waits, far])


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_older_saved_pick_without_the_mark_still_waits(tmp_path, monkeypatch, lang):
    # why: a job picked by a Surasura before this fix (its saved pick carries no word of its own line being unwatched)
    # and resumed by this one: the fallback asks *Spoilers* again for the mined episode, so it waits too
    far, waits, ok = WORDS[lang]
    _watched(monkeypatch)
    _sentences(monkeypatch, lang)
    path, MARK = str(tmp_path / "ledger.sqlite"), getattr(runner, "UNWATCHED", None)
    first = _Steps(str(tmp_path), dict(_plan(lang, "new"), kill="fit"))     # stopped at its own timing check
    with pytest.raises(Killed):
        _run(first, path, lang)
    with Ledger(path) as ledger:
        (job,) = ledger.jobs(lang)
        picked = ledger.picked(job["id"])
        for w in picked["words"]:                   # as a 3.0.26 pick saved it
            w.pop(MARK, None)
            (w.get("own") or {}).pop(MARK, None)
        ledger.set_state(job["id"], job["state"], picked=picked)
    again = _Steps(str(tmp_path), _plan(lang, "new", "not_found"))
    _run(again, path, lang)
    tried = _tried(again)
    assert [pair for pair in tried if pair[1] == HERE] == [], f"an attempt cut from unwatched episode 7: {tried}"
    assert _cards(tmp_path) == [ok[0]]
    _assert_waits(path, lang, [waits, far])


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("failure", ["not-timed", "not_found"])
def test_a_waiting_word_is_made_once_after_you_watch_the_episode(tmp_path, monkeypatch, lang, failure):
    # why: waiting is no loss — once episode 7 is watched, the look's level job on it (`level.unwait`'s: Best, the
    # waiting words only) makes each of them from its own line, exactly once; a word Anki Miner's line answer
    # touched is never kept as turned down (`declined`) for the episode
    far, waits, ok = WORDS[lang]
    _watched(monkeypatch)
    _sentences(monkeypatch, lang)
    path = str(tmp_path / "ledger.sqlite")
    _run(_Steps(str(tmp_path), _plan(lang, "new", failure)), path, lang)
    _assert_waits(path, lang, [waits, far] + ([ok] if failure in WHOLE else []))
    _watched(monkeypatch, HERE)                     # you watch episode 7
    with Ledger(path) as ledger, ledger.transaction():
        keys = waiting_of(ledger.conn, lang)[HERE]
        assert ledger.queue_level(lang, HERE, keys, source=level.BEST, store_id="store-1") is not None
    later = _Steps(str(tmp_path), {"line": {lang: [HERE]}, "words": _plan(lang, "new")["words"]})
    _run(later, path, lang)
    lost = [far, waits] + ([ok] if failure in WHOLE else [])
    assert sorted(_tried(later)) == sorted((w, HERE) for w, _r in lost)
    assert _cards(tmp_path) == sorted([far[0], waits[0], ok[0]]), "each word once"
    with Ledger(path) as ledger:
        assert waiting_of(ledger.conn, lang) == {}


# --- a pick remembers its *Spoilers* mode: picked under another one, the job is picked again ----------------------- #

def _switch(monkeypatch, tmp_path, lang, kind, before, after, dial, run1):
    """Run 1 picks under *Spoilers* `before` and stops (`run1`: killed at its timing check, or an update staged after
    its first batch, whose watched line for the far word answers not found); you set `after`; run 2 resumes it."""
    _watched(monkeypatch)
    _sentences(monkeypatch, lang)
    path = str(tmp_path / "ledger.sqlite")
    if run1 == "fit":
        with pytest.raises(Killed):
            _run(_Steps(str(tmp_path), dict(_plan(lang, kind), kill="fit"), before, dial), path, lang)
    else:
        _run(_Steps(str(tmp_path), dict(_plan(lang, kind, "not_found"), staged_after="mine"), before, dial), path,
             lang)
    again = _Steps(str(tmp_path), _plan(lang, kind), after, dial)
    jobs = _run(again, path, lang)
    assert [state for _id, _kind, state in jobs][:1] == ["done"], jobs
    return again, path


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("kind", ["new", "level"])
@pytest.mark.parametrize("dial", ["best", "nearest"])
def test_a_job_picked_under_allowed_and_resumed_under_none_is_picked_again_from_watched_lines(tmp_path, monkeypatch,
                                                                                             lang, kind, dial):
    # why: LONGSENT-FIX s5's case B — picked under *Allowed* (Nearest: every word on episode 7's own line; Best's
    # level job: the same), stopped at its timing check, and *None* set before it resumes: the saved pick was made for a
    # mode that no longer holds, so it is picked again (the re-pick path, E17's) — each word cut from a watched line or
    # waiting, never sent from unwatched episode 7
    far, waits, ok = WORDS[lang]
    again, path = _switch(monkeypatch, tmp_path, lang, kind, "allowed", "none", dial, "fit")
    assert again.log.count(("pick", HERE)) == 1, "picked again"
    assert again.log.count(("fit", HERE)) == 1, "picked again before its timing check: the old pick is never checked"
    tried = _tried(again)
    assert [pair for pair in tried if pair[1] == HERE] == [], f"an attempt cut from unwatched episode 7: {tried}"
    assert sorted(tried) == sorted([(far[0], THERE), (ok[0], THERE)])
    assert _cards(tmp_path) == sorted([far[0], ok[0]])
    _assert_waits(path, lang, [waits])


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("reoffered", [False, True])
def test_a_job_switched_to_none_between_two_batches_is_picked_again_and_makes_nothing_twice(tmp_path, monkeypatch,
                                                                                           lang, reoffered):
    # why: case B's other door — Best under *Allowed* sent 迷宮 from episode 7 (allowed then), 気配 from episode 3, and
    # 冒険's line there answered not found, so it went back home; an update stopped the job before its next batch and
    # *None* was set: resumed, it is picked again and 冒険 is cut from episode 3, never sent from episode 7. The cards
    # made before the switch stay (never sent again, never counted as waiting) — also where the pick offers them again
    # (`reoffered`: Connect's own pick reads the store's made words, which a job writes only at its end)
    far, waits, ok = WORDS[lang]
    if reoffered:
        monkeypatch.setattr(_Steps, "_carded", lambda self: set())
    again, path = _switch(monkeypatch, tmp_path, lang, "new", "allowed", "none", "best", "update")
    assert again.log.count(("pick", HERE)) == 1, "picked again"
    assert _tried(again) == [(far[0], THERE)]
    assert _cards(tmp_path) == sorted([far[0], waits[0], ok[0]]), "each word once"
    with Ledger(path) as ledger:
        assert waiting_of(ledger.conn, lang) == {}


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("before, after, picks", [("none", "none", 0), ("allowed", "allowed", 0),
                                                   ("none", "allowed", 1), ("next", "none", 1)])
def test_a_resumed_job_is_picked_again_only_when_spoilers_changed_since_its_pick(tmp_path, monkeypatch, lang, before,
                                                                                 after, picks):
    # why: the mode saved with the pick is compared with today's (a pick saved without one: Allowed's) — the same mode
    # resumes the saved pick as before (no extra pick, no library read); any change picks again. Back to *Allowed*,
    # the words go home to episode 7 as Allowed lets them; a resumed pick never sends a word twice
    far, waits, ok = WORDS[lang]
    again, path = _switch(monkeypatch, tmp_path, lang, "new", before, after, "nearest", "fit")
    assert again.log.count(("pick", HERE)) == picks
    tried = _tried(again)
    if after == "allowed":
        assert sorted(tried) == sorted([(far[0], HERE), (waits[0], HERE), (ok[0], HERE)])
    else:
        assert [pair for pair in tried if pair[1] == HERE] == [], tried
    cards = _cards(tmp_path)
    assert len(cards) == len(set(cards)), f"each word once: {cards}"


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_spoilers_switched_to_none_while_the_job_is_being_picked_picks_it_again(tmp_path, monkeypatch, lang):
    # why: the review's stamp race — *None* set while Best picks under *Allowed* (here: as episode 3's line is picked,
    # after Best chose 迷宮's own line in episode 7): the pick saves the mode it began under, so the job is picked
    # again before its timing check, never sent as picked for Allowed
    far, waits, ok = WORDS[lang]
    _watched(monkeypatch)
    _sentences(monkeypatch, lang)

    class Switched(_Steps):
        def pick(self, lang_, job, video):
            if job["item_id"] == THERE:
                self.settings = dict(self.settings, logic={"spoilers": "none"})
            return super().pick(lang_, job, video)
    steps, path = Switched(str(tmp_path), _plan(lang, "new"), "allowed", "best"), str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    assert steps.log.count(("pick", HERE)) == 2, "picked again"
    tried = _tried(steps)
    assert [pair for pair in tried if pair[1] == HERE] == [], f"an attempt cut from unwatched episode 7: {tried}"
    _assert_waits(path, lang, [waits])


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_mine_now_on_a_job_picked_under_allowed_is_not_picked_again_under_none(tmp_path, monkeypatch, lang):
    # why: an ask (*Mine now* moved onto the open job) mines the episode's own lines by the learner's press — a
    # *Spoilers* change since the pick never re-picks it (SPOILER-SAFE leaves asks alone)
    far, waits, ok = WORDS[lang]
    _watched(monkeypatch)
    _sentences(monkeypatch, lang)
    path = str(tmp_path / "ledger.sqlite")
    with pytest.raises(Killed):
        _run(_Steps(str(tmp_path), dict(_plan(lang, "new"), kill="fit"), "allowed"), path, lang)
    with Ledger(path) as ledger, ledger.transaction():
        assert ledger.ask(lang, HERE, _now(), store_id="store-1")[0] == "moved"
    again = _Steps(str(tmp_path), _plan(lang, "new"))
    _run(again, path, lang)
    assert again.log.count(("pick", HERE)) == 0, "resumed as picked"
    assert sorted(_tried(again)) == sorted([(far[0], HERE), (waits[0], HERE), (ok[0], HERE)])


def test_a_book_or_an_ask_is_never_picked_again_for_spoilers():
    # why: a book's pick never reads *Spoilers* (`_best` is a video's), and an ask is the learner's press: neither is
    # picked again when the mode changed; a pick saved with no mode is Allowed's
    class S:
        def _settings(self, lang):
            return {"logic": {"spoilers": "none"}}
    assert runner._ALLOWED == sentences.ALLOWED, "an Allowed pick (none saved) reads as Allowed"
    moved = runner._spoilers_moved
    assert moved(S(), "ja", {"id": 1, "kind": "new"}, {"words": []})
    assert not moved(S(), "ja", {"id": 1, "kind": "new"}, {"words": [], runner.SPOILERS: "none"})
    assert not moved(S(), "ja", {"id": 1, "kind": "new"}, {"words": [], "reading": "/books/a.epub"})
    assert not moved(S(), "ja", {"id": 1, "kind": "new", "asked_at": _now()}, {"words": []})
    assert not moved(S(), "ja", {"id": 1, "kind": "asked"}, {"words": []})
    assert not moved(object(), "ja", {"id": 1, "kind": "new"}, {"words": []}), "a stand-in without settings: Allowed"


# --- the controls: today's fallback where the episode's own line is allowed ------------------------------------------ #

@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("failure", ["no-word", "not-timed", "not_found"])
@pytest.mark.parametrize("control", ["allowed", "watched"])
def test_allowed_or_a_watched_episode_still_goes_back_to_its_own_line(tmp_path, monkeypatch, lang, failure, control):
    # why: Best at *Allowed*, or under *None* for an episode you've watched — the episode's own line is no spoiler, so
    # a failed line elsewhere still sends the word home in the same job (Kantan-SD 6, unchanged); nothing waits
    far, waits, ok = WORDS[lang]
    _watched(monkeypatch, *((HERE,) if control == "watched" else ()))
    _sentences(monkeypatch, lang)
    spoilers = "allowed" if control == "allowed" else "none"
    steps, path = _Steps(str(tmp_path), _plan(lang, "new", failure), spoilers, "best"), str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    tried = _tried(steps)
    home = THERE if failure != "not-timed" else HERE        # (an episode not timed sends all its words home)
    assert (far[0], HERE) in tried and (ok[0], home) in tried and (waits[0], HERE) in tried, tried
    assert _cards(tmp_path) == sorted([far[0], waits[0], ok[0]])
    with Ledger(path) as ledger:
        assert waiting_of(ledger.conn, lang) == {}


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_mine_this_is_the_episodes_own_lines_under_none(tmp_path, monkeypatch, lang):
    # why: *Mine this* / *Mine now* (an ask) mines that episode's own lines by the learner's own press (SPOILER-SAFE
    # leaves asks alone): no line from elsewhere, so no fallback to guard
    far, waits, ok = WORDS[lang]
    _watched(monkeypatch)
    _sentences(monkeypatch, lang)
    path = str(tmp_path / "ledger.sqlite")
    with Ledger(path) as ledger, ledger.transaction():
        assert ledger.ask(lang, HERE, _now(), store_id="store-1")[0] == "queued"
    steps = _Steps(str(tmp_path), dict(_plan(lang, "new", "not_found"), queue={}))
    jobs = _run(steps, path, lang)
    assert [(kind, state) for _id, kind, state in jobs] == [("asked", "done")], jobs
    assert sorted(_tried(steps)) == sorted([(far[0], HERE), (waits[0], HERE), (ok[0], HERE)])
    assert _cards(tmp_path) == sorted([far[0], waits[0], ok[0]])


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_pairing_changed_after_the_check_picks_again_and_stays_on_watched_lines(tmp_path, monkeypatch, lang):
    # why: the lead's 18:28 note — a pairing change after the timing check is the mine step's re-pick (E17), which
    # runs `_best` again: already safe; pinned so a change to the re-pick can't open a fourth path
    far, waits, ok = WORDS[lang]
    _watched(monkeypatch)
    _sentences(monkeypatch, lang)
    steps, path = _Steps(str(tmp_path), _plan(lang, "new", "pairing-after-fit")), str(tmp_path / "ledger.sqlite")
    _run(steps, path, lang)
    assert ("pick", THERE) in steps.log and steps.log.count(("pick", HERE)) == 2, "picked again"
    tried = _tried(steps)
    assert [pair for pair in tried if pair[1] == HERE] == [] and sorted(tried) == sorted([(far[0], THERE),
                                                                                         (ok[0], THERE)])
    assert _cards(tmp_path) == sorted([far[0], ok[0]])
    _assert_waits(path, lang, [waits])


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_stop_in_the_batch_whose_line_failed_reads_back_only_this_jobs_words_and_the_word_still_waits(
        tmp_path, monkeypatch, lang):
    # why: #47's Stop reads the batch back by the job's tag; the word whose watched line failed now waits — it is no
    # word of this batch any more (Anki Miner said it made no card), so it is never read back as one in doubt, the
    # stop finds every word of the job settled and the job finishes its cards; nothing is sent from episode 7
    far, waits, ok = WORDS[lang]
    _watched(monkeypatch)
    _sentences(monkeypatch, lang)
    steps = _Steps(str(tmp_path), dict(_plan(lang, "new", "not_found"), stop=True))
    path = str(tmp_path / "ledger.sqlite")
    jobs = _run(steps, path, lang)
    assert [state for _id, _kind, state in jobs] == ["done"], jobs
    assert steps.read_back, "the Stop's read-back ran"
    assert all(far[0] not in asked for asked in steps.read_back), steps.read_back
    assert [pair for pair in _tried(steps) if pair[1] == HERE] == []
    assert _cards(tmp_path) == [ok[0]]
    _assert_waits(path, lang, [waits, far])


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_mine_now_on_a_job_already_picked_keeps_the_episodes_own_line_for_a_failed_one(tmp_path, monkeypatch, lang):
    # why: *Mine now* moved onto the episode's open job (`Ledger.ask`: it carries the press) is the learner's own ask
    # for that episode — as a fresh ask's pick takes its own lines (`_best` leaves asks alone), a line elsewhere that
    # fails goes back home for it, unchanged
    far, waits, ok = WORDS[lang]
    _watched(monkeypatch)
    _sentences(monkeypatch, lang)
    path = str(tmp_path / "ledger.sqlite")
    with pytest.raises(Killed):
        _run(_Steps(str(tmp_path), dict(_plan(lang, "new"), kill="fit")), path, lang)
    with Ledger(path) as ledger, ledger.transaction():
        assert ledger.ask(lang, HERE, _now(), store_id="store-1")[0] == "moved"
    again = _Steps(str(tmp_path), _plan(lang, "new", "not_found"))
    _run(again, path, lang)
    assert (far[0], HERE) in _tried(again), _tried(again)
    cards = _cards(tmp_path)
    assert len(cards) == len(set(cards)) and {far[0], ok[0]} <= set(cards), f"each word once: {cards}"


# --- COVERAGE-SPEED C: a row the score leaves out never opens the unwatched episode --------------------------------- #

@pytest.mark.parametrize("language", ["ja", "zh"])
@pytest.mark.parametrize("listed", [True, False])
def test_a_word_the_score_leaves_out_is_looked_for_only_in_what_you_have_watched(monkeypatch, language, listed):
    # why: the lead's 12-11 card — Coverage C's score leaves out a row with no line that is off the list, and its word
    # goes to the list's own lines or the library search instead; under *None* both are handed only the watched files
    # and never the mined episode (its key cleared): a missing line can't license the unwatched one (and a word with
    # no line at all waits in the runner: `_best`, every test above's 迷宮)
    from app import analyzer, sentence_corpus
    from tests.test_spoiler_safe import _place, _world
    w, key, _here_line, _other = _world(monkeypatch, language, "none")
    _place(w, "ep07", 7, safe=False, nxt=True, ctx=0.9)
    _place(w, "ep03", 3, safe=True)
    watched = os.path.normcase(os.path.abspath(w.path("ep03")))
    from tests.connect_helpers import said_in_store
    said_in_store(language, w.path("ep07"), *key)       # said, so the library is searched (here in the unwatched one)
    monkeypatch.setattr(sentences, "_scored", lambda language_, keys, *a, **k: {("他", "ほか"): []})   # the row left out
    monkeypatch.setattr(analyzer, "resolve_sentence_files", lambda language_, **k: (
        [w.path("ep07"), w.path("ep03")], []))
    monkeypatch.setattr(sentences, "_listed", lambda language_: (None, None))
    monkeypatch.setattr(sentences, "_row_of", lambda *a: 0 if listed else None)
    asked = []
    monkeypatch.setattr(sentences, "_from_list", lambda language_, kept, rows, here, never, young, files, *a: (
        asked.append(("list", here, files)) or {}))
    monkeypatch.setattr(sentence_corpus, "files_holding", lambda language_, files, *a, **k: (
        asked.append(("library", None, files)) or []))
    got = sentences.choose(language, [key], here=w.path("ep07"), dial=sentences.BEST, young={},
                           reach=lambda item: True)
    assert got[key] == []
    ((where, here, files),) = asked
    assert where == ("list" if listed else "library") and here is None
    assert [os.path.normcase(os.path.abspath(f)) for f in files] == [watched]
