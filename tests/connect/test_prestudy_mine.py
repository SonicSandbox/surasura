"""A pre-studied round's words each end in a card or a reason, and a waiting word is looked at again (PRESTUDY-MINE).

The gate that keeps every card i+1 (CONNECT-IPLUS1) read "known" as KnownWord.json holds it now. A round is learned in
order: 台座's only line 彼女の四肢は台座に固定されていた。 also says 四肢, a word of the same list with its own card. Junban
shows 四肢 first (its unlocking word rule), so 台座's card is i+1 when it comes, yet the gate refused it and nothing
looked again. The earlier tests handed the runner a made-up `other_new`, one word at a time, so no test ever had two
new words of one list in one line.

Real sentences through the cue reader, the tokenizer, `verbs.pick`, the runner and a real ledger, Japanese and Chinese;
Anki is a stand-in. What a wrong answer costs: half a round with no card and no word said, or a card with a second
word the learner hasn't met.
"""
import json
import os
from types import SimpleNamespace

import pytest

from app import analyzer, anki_sync, cues, path_utils
from app.cli import connect_verbs, verbs
from app.connect import book_units, ledger as L, level, pick, runner, sentences
from app.connect.ledger import Ledger
from tests.connect.fake_steps import FakeSteps

SHISHI, DAIZA, KIRETSU = ("四肢", "シシ"), ("台座", "ダイザ"), ("亀裂", "キレツ")
DENGLONG, YESHI = ("灯笼", ""), ("夜市", "")
JA = {1: ["壁に亀裂がある。"], 2: ["彼女の四肢は台座に固定されていた。", "四肢が動かない。"]}
ZH = {1: ["这个灯笼很漂亮。"], 2: ["我们在夜市看到了灯笼。"]}


class RealPick(FakeSteps):
    """FakeSteps whose pick is Connect's own (`verbs.pick`) over real subtitles."""

    def pick(self, lang, job, video, **_kw):
        self.log.append(("pick", lang, job["item_id"]))
        path = os.path.join(self.folder, f"{job['item_id']}.{lang}.srt")
        made = {n["word"] for n in self.anki.notes().values()}
        out = verbs.pick(SimpleNamespace(lang=lang, file=path, video=None, words="list", job=str(job["id"]), wait=0.0,
                                         made=made, listed=dict(self.plan["listed"]), reading=None))
        return {"words": out["words"], "file": path, "subtitle": path, "profile": "p1", "anki_miner": "3.7.0",
                "not_offered": out["not_offered"]}


@pytest.fixture
def rounds(monkeypatch, tmp_path):
    """run(lang, lines, new, listed, items) -> the steps, after Connect mined those items' rounds."""
    monkeypatch.setattr(verbs, "_results_dir", lambda: str(tmp_path / "results"))
    monkeypatch.setattr(verbs, "require_set_up", lambda lang: None)
    monkeypatch.setattr(verbs, "_anki_miner_setup", lambda *a, **k: None)
    monkeypatch.setattr(verbs, "_connect_folder", lambda: str(tmp_path / "connect"))
    monkeypatch.setattr(pick, "carded", lambda *a, **k: (set(), "anki"))
    monkeypatch.setattr(runner, "_best", lambda steps, ledger, lang, job, words, here: (words, []))
    path = str(tmp_path / "ledger.sqlite")
    monkeypatch.setattr(L, "path", lambda: path)

    def run(lang, lines, new, listed, items, order="priority", reorder=True, **plan):
        analyzer.SANITIZE_JA = lang == "ja"
        verbs._COUNTED.clear()
        monkeypatch.setattr(verbs, "settings", lambda: {"target_language": lang, "study_order": order,
                                                        "junban_auto_reorder": reorder})
        monkeypatch.setattr(verbs, "_known_test", lambda *a: (lambda key: key[0] not in {w for w, _r in new}))
        monkeypatch.setattr(anki_sync, "load_backlog", lambda _l: {})
        for item, texts in lines.items():
            (tmp_path / f"{item}.{lang}.srt").write_text("".join(
                f"{n}\n00:00:{n * 10:02d},000 --> 00:00:{n * 10 + 3:02d},000\n{t}\n\n"
                for n, t in enumerate(texts, 1)), encoding="utf-8")
        steps = RealPick(str(tmp_path), {"line": {lang: items}, "queue": {lang: items},
                                         "listed": {k: n for n, k in enumerate(listed)}, **plan})
        with Ledger(path) as ledger:
            runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)
        return steps
    run.path = path
    return run


def _left(lang, items, path):
    return {w["word"]: w["why"] for words in L.left_of(lang, items, path).values() for w in words}


@pytest.mark.parametrize("listed", [[KIRETSU, SHISHI, DAIZA], [KIRETSU, DAIZA, SHISHI]], ids=["before", "after"])
def test_two_rounds_every_word_gets_its_card_though_one_line_holds_two_words_of_the_list(rounds, listed):
    # why: the learner's own case; whichever of the two the list puts first, Junban shows 四肢 before 台座
    steps = rounds("ja", JA, [KIRETSU, SHISHI, DAIZA], listed, [1, 2])
    assert sorted(steps.anki.words()) == sorted(["亀裂", "四肢", "台座"])
    assert _left("ja", [1, 2], rounds.path) == {}


def test_a_neighbour_carded_in_an_earlier_round_and_placed_above_counts_as_learned_zh(rounds):
    # why: the round before gave 灯笼 its card; it waits in Anki, not known yet, and comes before 夜市
    steps = rounds("zh", ZH, [DENGLONG, YESHI], [DENGLONG, YESHI], [1, 2])
    assert sorted(steps.anki.words()) == sorted(["灯笼", "夜市"])


@pytest.mark.parametrize("lang, listed, order, reorder, made", [
    ("ja", [SHISHI, DAIZA], "content", True, ["台座", "四肢"]),     # Junban brings 四肢 right before it
    ("ja", [DAIZA, SHISHI], "content", True, ["台座", "四肢"]),
    ("ja", [DAIZA, SHISHI], "content", False, ["四肢"]),            # no re-order: 台座's card, made first, would show first
    ("ja", [SHISHI, DAIZA], "content", False, ["台座", "四肢"]),
    ("zh", [DENGLONG, YESHI], "content", True, ["灯笼"]),           # placed by its first episode: 夜市 may show first
    ("zh", [DENGLONG, YESHI], "content", False, ["夜市", "灯笼"]),
    ("zh", [YESHI, DENGLONG], "priority", True, ["灯笼"]),
])
def test_a_neighbours_card_counts_only_where_anki_shows_it_first(rounds, lang, listed, order, reorder, made):
    # why: "above on the list" is not "shown first" in every order; a card shown before its neighbour's isn't i+1
    lines = {2: JA[2]} if lang == "ja" else {2: ["这个灯笼很漂亮。"] + ZH[2]}
    steps = rounds(lang, lines, listed, listed, [2], order=order, reorder=reorder)
    assert sorted(steps.anki.words()) == sorted(made)
    assert set(_left(lang, [2], rounds.path)) == {w for w, _r in listed} - set(made)


def test_a_card_made_and_put_away_before_the_last_sync_is_not_on_its_way(rounds, monkeypatch, tmp_path):
    # why: with no new card waiting, every card Connect ever made counted as waiting, one suspended long ago too
    made_at, synced = 1_700_000_000_000, "2026-12-01T10:00:00"
    with Ledger(rounds.path) as ledger:
        job = ledger.queue("ja", 9, "test", None)
        with ledger.transaction():
            ledger.record_outcomes(job, 1, [{"word": w, "reading": "", "outcome": "made", "note_id": n} for w, n in (
                ("四肢", made_at), ("亀裂", 1_900_000_000_000))])
    monkeypatch.setattr(anki_sync, "load_backlog", lambda _l: {"notes": {}, "synced_at": synced})
    assert verbs.coming_words("ja") == {"亀裂"}, "made since the sync alone"
    monkeypatch.setattr(anki_sync, "load_backlog", lambda _l: {})
    assert verbs.coming_words("ja") == {"亀裂", "四肢"}, "never synced: nothing says otherwise"


@pytest.mark.parametrize("lang, lines, listed", [
    ("ja", {2: JA[2][:1]}, [DAIZA]), ("zh", {2: ZH[2]}, [YESHI])])
def test_a_neighbour_with_no_card_coming_still_holds_the_word_and_every_word_is_accounted_for(rounds, lang, lines,
                                                                                              listed):
    # why: the i+1 rule stands: 四肢 is on no list and has no card, so nothing teaches it before 台座
    new = [SHISHI, DAIZA] if lang == "ja" else [DENGLONG, YESHI]
    steps = rounds(lang, lines, new, listed, [2])
    assert steps.anki.words() == []
    assert _left(lang, [2], rounds.path) == {listed[0][0]: L.LEFT_NOT_I1}


def test_two_words_that_need_each_other_wait(rounds):
    # why: a loop: neither card can come first, so neither counts for the other
    rounds("ja", {2: JA[2][:1]}, [SHISHI, DAIZA], [SHISHI, DAIZA], [2])
    assert _left("ja", [2], rounds.path).get("四肢") == L.LEFT_NOT_I1
    assert "台座" in _left("ja", [2], rounds.path)


def test_a_neighbour_refused_after_the_pick_takes_its_word_back_to_waiting():
    # why: 台座 leaned on 四肢's card; 四肢 was turned down (declined), so 台座 isn't i+1 any more
    word = {"word": "台座", "reading": "ダイザ", "other_new": 0, "leans": [list(SHISHI)]}
    assert runner._gate([word]) == ([], [word])
    first = {"word": "四肢", "reading": "シシ", "other_new": 0}
    assert runner._gate([word, first]) == ([word, first], [])


class _Store:
    def journey_pending(self):
        return False

    def meta(self):
        return {"store_id": "store-1"}

    def item(self, item_id):
        return {"id": item_id, "in_learning_order": 1}


def _look(ledger, lang, listed, stamp, learned=(), coming=(), first=True):
    """Connect's look over the left-out words, the list best first."""
    return level.relook(_Store(), lang, ledger, {k: n for n, k in enumerate(listed)}, stamp,
                        lambda: ((lambda key: key in learned), (lambda key: key[0] in coming), first))


def _needs(ledger, lang, item):
    return ledger.waiting_words(lang, L.LEFT_LOOKS, needs=True).get(item)


def _forget_needs(ledger):
    """The picks as an older Surasura wrote them: why, never what for."""
    for job, raw in ledger.conn.execute("SELECT id, picked FROM jobs WHERE picked IS NOT NULL").fetchall():
        picked = json.loads(raw)
        for w in picked.get("left") or ():
            w.pop("needs", None)
        ledger.conn.execute("UPDATE jobs SET picked = ? WHERE id = ?", (json.dumps(picked, ensure_ascii=False), job))


def test_a_waiting_word_is_queued_again_once_its_blocker_has_its_card_above_it_and_only_once(rounds):
    # why: nothing looked again (the wait had no end); a look where 四肢 is still new queues nothing
    rounds("ja", {2: JA[2][:1]}, [SHISHI, DAIZA], [DAIZA], [2])
    with Ledger(rounds.path) as ledger:
        assert _look(ledger, "ja", [SHISHI, DAIZA], "s1") == []
        assert _look(ledger, "ja", [DAIZA, SHISHI], "s2", coming={"四肢"}) == [], "四肢 comes after 台座"
        assert _look(ledger, "ja", [SHISHI, DAIZA], "s2b", coming={"四肢"}, first=False) == [], "shown in another order"
        assert _look(ledger, "ja", [SHISHI, DAIZA], "s3", coming={"四肢"}) == [2]
        (job,) = [ledger.job_by_id(j["id"]) for j in ledger.jobs("ja") if j["kind"] == L.LEVEL]
        assert job["words"] == [DAIZA]
        assert _look(ledger, "ja", [SHISHI, DAIZA], "s4", coming={"四肢"}) == [], "its job is open"


@pytest.mark.parametrize("lang, lines, blocker, word", [
    ("ja", {2: JA[2][:1]}, SHISHI, DAIZA), ("zh", ZH, DENGLONG, YESHI)])
def test_a_blocker_off_the_list_ends_the_wait_once_it_is_learned_and_the_card_is_made(rounds, lang, lines, blocker,
                                                                                     word):
    # why: a word the list never offers (below the cut-off) is learned from reading alone; the list can't say so
    lines = {2: lines[2]}
    assert rounds(lang, lines, [blocker, word], [word], [2]).anki.words() == []
    with Ledger(rounds.path) as ledger:
        assert _needs(ledger, lang, 2) == {word: [[[*blocker, ""]]]}
        assert _look(ledger, lang, [word], "s1") == [], "still new"
        assert _look(ledger, lang, [word], "s2", learned={blocker}) == [2]
    assert rounds(lang, lines, [word], [word], [2]).anki.words() == [word[0]]
    assert _left(lang, [2], rounds.path) == {}


def test_words_left_out_by_an_older_surasura_are_looked_at_once_and_then_say_what_they_wait_for(rounds):
    # why: the words waiting today carry no blocker; each gets one look, never one at every pass, and the round isn't
    # mined again: the job names the waiting words alone
    lines, new, listed = {2: ["壁に亀裂がある。"] + JA[2][:1]}, [KIRETSU, SHISHI, DAIZA], [KIRETSU, DAIZA]
    assert rounds("ja", lines, new, listed, [2]).anki.words() == ["亀裂"]
    with Ledger(rounds.path) as ledger:
        _forget_needs(ledger)
        assert _needs(ledger, "ja", 2) == {DAIZA: None}
        assert _look(ledger, "ja", listed, "s1") == [2]
        assert [j["words"] for j in map(ledger.job_by_id, [j["id"] for j in ledger.jobs("ja")])
                if j["kind"] == L.LEVEL] == [[DAIZA]]
    assert rounds("ja", lines, new, listed, [2]).anki.words() == ["亀裂"], "no card but the one it had"
    with Ledger(rounds.path) as ledger:
        assert _needs(ledger, "ja", 2) == {DAIZA: [[[*SHISHI, ""]]]}, "a word off the list: said now"
        assert _look(ledger, "ja", listed, "s2") == []


def test_the_look_after_an_update_makes_nothing_past_keep_up_to(rounds):
    # why: every waiting word of every mined episode is looked at at once then: a pile the learner never asked for
    lines, listed = {2: JA[2][:1], 3: ["壁に亀裂がある。"]}, [DAIZA, KIRETSU]
    rounds("ja", lines, [SHISHI, DAIZA, KIRETSU], listed, [2])
    with Ledger(rounds.path) as ledger:
        _forget_needs(ledger)
        assert _look(ledger, "ja", listed, "s1") == [2]
    assert rounds("ja", lines, [DAIZA], listed, [2], cap=5, waiting=5).anki.words() == []
    with Ledger(rounds.path) as ledger:
        (job,) = [j for j in ledger.open_jobs("ja") if j["kind"] == L.LEVEL]
        assert job["state"] == "waiting" and "cards are waiting" in job["reason"]
    assert rounds("ja", lines, [DAIZA], listed, [2], cap=5, waiting=4).anki.words() == ["台座"], "kept, not lost"


def test_a_word_whose_line_another_word_took_is_looked_at_again_and_ends_with_its_card(rounds):
    # why: 四肢 took the only line, then waited itself: no card holds that line, yet 台座 said "taken" for ever
    lines, both = {2: JA[2][:1]}, [SHISHI, DAIZA]
    rounds("ja", lines, both, both, [2])
    assert _left("ja", [2], rounds.path) == {"四肢": L.LEFT_NOT_I1, "台座": L.LEFT_NOT_I1}, "no card has that line"
    with Ledger(rounds.path) as ledger:
        assert _needs(ledger, "ja", 2)[DAIZA] == [sentences.norm_line(JA[2][0])]
        assert _look(ledger, "ja", both, "s1") == [2], "no card is cut from that line"
    rounds("ja", lines, both, both, [2])
    with Ledger(rounds.path) as ledger:
        assert _needs(ledger, "ja", 2)[DAIZA] == [[[*SHISHI, "above"]]], "its line is its own now: 四肢 is what it waits for"
        assert _look(ledger, "ja", both, "s2") == []
        assert _look(ledger, "ja", both, "s3", learned={SHISHI}) == [2]
    assert rounds("ja", lines, [DAIZA], both, [2]).anki.words() == ["台座"]


@pytest.mark.parametrize("lang, line, words", [("ja", JA[2][0], [SHISHI, DAIZA]), ("zh", ZH[2][0], [DENGLONG, YESHI])])
def test_a_first_library_with_no_card_never_says_another_word_has_the_lines_card(rounds, lang, line, words):
    # why: with no card at all, most words of a first episode said *only in lines another word's card already has*:
    # the line had gone to a word that got no card itself, for the line holds two new words
    rounds(lang, {2: [line]}, words, words, [2], order="priority", reorder=False)
    left = _left(lang, [2], rounds.path)
    assert set(left.values()) <= {L.LEFT_NOT_I1}, left


def test_a_line_a_card_of_this_very_job_holds_is_said_to_be_that_cards(rounds):
    # why: the other side: 台座's card is made from the line and shows the next one, 亀裂's only line
    lines = {2: ["古い台座がある。"]}
    with Ledger(rounds.path) as ledger:
        said = [{"word": "亀裂", "reading": "キレツ", "why": pick.REASONS["line-taken"],
                 "needs": [sentences.norm_line(lines[2][0])]}]
        sent = [{"word": "台座", "reading": "ダイザ", "line_text": lines[2][0]}]
        assert runner._taken_by_none(ledger, "ja", [dict(w) for w in said], sent) == said
        (told,) = runner._taken_by_none(ledger, "ja", [dict(w) for w in said], [])
        assert (told["why"], told["needs"]) == (L.LEFT_NOT_I1, said[0]["needs"]), "what it waits for stands"


def test_a_line_a_card_still_holds_stays_taken_until_that_card_is_gone(rounds):
    # why: one card a line stands; only a deleted card (or one undone, tidied) gives its line back
    line = JA[2][0]
    with Ledger(rounds.path) as ledger:
        job = ledger.queue("ja", 9, "test", None)
        with ledger.transaction():
            ledger.record_outcomes(job, 1, [{"word": "固定", "reading": "コテイ", "sentence": line, "outcome": "made",
                                             "note_id": 5, "line_start": 1.0, "line_end": 2.0}])
        ledger.set_state(job, "done")
    rounds("ja", {2: [line]}, [DAIZA], [DAIZA], [2])
    assert _left("ja", [2], rounds.path) == {"台座": pick.REASONS["line-taken"]}
    with Ledger(rounds.path) as ledger:
        assert _look(ledger, "ja", [DAIZA], "s1") == []
        ledger.conn.execute("UPDATE outcomes SET outcome = 'undone' WHERE note_id = 5")
        assert _look(ledger, "ja", [DAIZA], "s2") == [2]


def test_a_look_at_one_word_leaves_the_episodes_other_reasons_said(rounds):
    # why: the episode's *not made* list read its newest pick alone: a look naming 台座 hid 亀裂, still waiting there
    lines = {2: JA[2][:1] + ["暗い洞窟の壁に亀裂がある。"]}
    new, listed = [SHISHI, DAIZA, KIRETSU, ("洞窟", "ドウクツ")], [DAIZA, KIRETSU]
    rounds("ja", lines, new, listed, [2])
    assert _left("ja", [2], rounds.path) == {"台座": L.LEFT_NOT_I1, "亀裂": L.LEFT_NOT_I1}
    with Ledger(rounds.path) as ledger:
        assert _look(ledger, "ja", listed, "s1", learned={SHISHI}) == [2]
    assert rounds("ja", lines, new[1:], listed, [2]).anki.words() == ["台座"]
    assert _left("ja", [2], rounds.path) == {"亀裂": L.LEFT_NOT_I1}


def test_a_look_that_finds_nothing_to_make_ends_the_wait(rounds):
    # why: 台座 got a card of the learner's own meanwhile: its look names it nowhere, and it is not asked again
    lines = {2: JA[2][:1]}
    rounds("ja", lines, [SHISHI, DAIZA], [DAIZA], [2])
    with Ledger(rounds.path) as ledger:
        assert _look(ledger, "ja", [DAIZA], "s1", learned={SHISHI}) == [2]
    rounds("ja", lines, [], [DAIZA], [2])                       # both known by the time the job runs
    with Ledger(rounds.path) as ledger:
        assert _needs(ledger, "ja", 2) is None
        assert _look(ledger, "ja", [DAIZA], "s2", learned={SHISHI}) == []


def test_a_look_where_nothing_moved_reads_no_pick_and_one_that_cant_tell_decides_nothing(rounds, monkeypatch):
    # why: Connect looks every 2 minutes; the picks of every episode are read only when something they wait on moved
    rounds("ja", {2: JA[2][:1]}, [SHISHI, DAIZA], [DAIZA], [2])
    with Ledger(rounds.path) as ledger:
        assert level.relook(_Store(), "ja", ledger, {DAIZA: 0}, "s1", lambda: None) == []
        assert ledger.relooked("ja") is None, "the known words weren't read: looked at again"
        assert _look(ledger, "ja", [DAIZA], "s1") == []
        monkeypatch.setattr(ledger, "waiting_words", lambda *a, **k: pytest.fail("the picks were read"))
        assert _look(ledger, "ja", [DAIZA], "s1", learned={SHISHI}) == []


@pytest.mark.parametrize("lang, blocker, word", [("ja", SHISHI, DAIZA), ("zh", DENGLONG, YESHI)])
def test_connects_look_reads_the_known_words_and_moves_only_with_them(rounds, monkeypatch, tmp_path, lang, blocker,
                                                                     word):
    # why: the wiring: Connect's own look, the known words as the last Generate read them, their file its trigger
    user = tmp_path / "user"
    user.mkdir()
    monkeypatch.setattr(path_utils, "get_user_files_path", lambda *_a, **_k: str(user))
    monkeypatch.setattr(anki_sync, "_backlog_path", lambda _l: str(user / "backlog.json"))
    monkeypatch.setattr(connect_verbs, "_read_list", lambda _l: ("run-1", {word: 0}, {}))
    rounds(lang, {2: (JA if lang == "ja" else ZH)[2][:1]}, [blocker, word], [word], [2])
    known = {"now": (set(), set())}
    monkeypatch.setattr(verbs, "_cached_known", lambda *_a: known["now"])
    loaded = {"target_language": lang}
    assert connect_verbs._level(_Store(), lang, loaded).get("relooked") == []
    known["now"] = ({blocker}, set())
    assert connect_verbs._level(_Store(), lang, loaded).get("relooked") == [], "its file is the same: not read again"
    (user / "KnownWord.json").write_text(json.dumps([blocker[0]], ensure_ascii=False), encoding="utf-8")
    assert connect_verbs._level(_Store(), lang, loaded).get("relooked") == [2]


def test_a_card_that_goes_and_a_job_that_ends_ask_for_a_look_and_a_looks_own_job_never_does(rounds, monkeypatch):
    # why: a deleted card frees its line though nothing was made, and a press beside the wait may end without a card: the
    # word was then looked at only after the next card; a look that asked for the next one would never stop
    from app.connect import deleted
    with Ledger(rounds.path) as ledger:
        seen = [ledger.look_moves("ja")]
        moved = lambda: seen.append(ledger.look_moves("ja")) or seen[-1] != seen[-2]        # noqa: E731
        job = ledger.queue("ja", 2, "test", None)
        assert not moved(), "still open"
        ledger.set_state(job, "done")
        assert moved()
        look = ledger.queue_level("ja", 2, [DAIZA], source=level.BEST)
        ledger.set_state(look, "done")
        assert not moved()
        ledger.conn.execute(deleted._SQL)
        assert not moved()
        cols = [(r[1], r[2]) for r in ledger.conn.execute("PRAGMA table_info(deleted)")]
        ledger.conn.execute(f"INSERT INTO deleted ({', '.join(c for c, _t in cols)}) VALUES ({', '.join('?' * len(cols))})",
                            ["ja" if c == "language" else 5 if t == "INTEGER" else "x" for c, t in cols])
        assert moved()


def test_the_ledgers_name_for_a_taken_line_is_the_picks():
    # why: two modules write it, the look reads it by its words
    assert L.LEFT_LINE_TAKEN == pick.REASONS["line-taken"]


def test_a_word_said_in_two_lines_is_looked_at_again_when_either_of_them_is_clear(rounds):
    # why: only the best line's blocker was kept: 亀裂 learned made 台座's other line easy, and 四肢 was still waited for
    lines = {2: ["彼女の四肢は台座に固定されていた。", "台座の壁に亀裂がある。"]}
    new = [SHISHI, DAIZA, KIRETSU]
    assert rounds("ja", lines, new, [DAIZA], [2]).anki.words() == []
    with Ledger(rounds.path) as ledger:
        assert sorted(_needs(ledger, "ja", 2)[DAIZA]) == sorted([[[*SHISHI, ""]], [[*KIRETSU, ""]]])
        assert _look(ledger, "ja", [DAIZA], "s1") == []
        assert _look(ledger, "ja", [DAIZA], "s2", learned={KIRETSU}) == [2]
    assert rounds("ja", lines, new[:2], [DAIZA], [2]).anki.words() == ["台座"]


def test_a_press_whose_line_cant_be_cut_ends_no_wait(rounds):
    # why: ⇄ on a waiting word, its line gone from the file: the press's answer took the word out of the wait for good
    rounds("ja", {2: JA[2][:1]}, [SHISHI, DAIZA], [DAIZA], [2])
    with Ledger(rounds.path) as ledger:
        job = ledger.queue_swap("ja", 2, *DAIZA, "2026-12-22T08:00:00+00:00")
        ledger.set_state(job, "done", picked={"words": [], "left": [
            {"word": "台座", "reading": "ダイザ", "why": pick.REASONS["line-gone"]}]})
        assert _needs(ledger, "ja", 2) == {DAIZA: [[[*SHISHI, ""]]]}
        assert _left("ja", [2], rounds.path) == {"台座": L.LEFT_NOT_I1}, "nor does it speak for the episode"
        assert _look(ledger, "ja", [DAIZA], "s1", learned={SHISHI}) == [2]


def _cut(path, lang, new, listed, mode="list", left=False, **more):
    """`pick.pick` over a real file, every word known but `new`, the list best first -> {word: its picked row} (`left`:
    its left-out one)."""
    if path.suffix == ".txt":
        read, tokens = cues.reading(str(path), lang)
    else:
        read = cues.read(str(path), lang)
        tokens = cues.tokens(read, lang)
    got = pick.pick(read, tokens, lang, lambda key: key not in new, mode=mode,
                    listed={k: n for n, k in enumerate(listed)}, **more)
    return {w["word"]: w for w in got["not_offered" if left else "words"]}


def _episode(tmp_path, *texts, gap=10):
    path = tmp_path / "episode.srt"
    path.write_text("".join(f"{n}\n00:00:{n * gap:02d},000 --> 00:00:{n * gap + 3:02d},000\n{text}\n\n"
                            for n, text in enumerate(texts, 1)), encoding="utf-8")
    return path


BOTH, SHISHI_LINE, CRACKED = JA[2][0], JA[2][1], "四肢に亀裂がある。"


@pytest.mark.parametrize("texts, listed, more, new_beside", [
    ([BOTH], [SHISHI, DAIZA], {"coming": {"四肢"}, "waiting": {SHISHI}}, 0),                # above, its card waits
    ([BOTH], [DAIZA, SHISHI], {"coming": {"四肢"}, "waiting": {SHISHI}}, 1),                # below: shown after
    ([BOTH, SHISHI_LINE], [DAIZA, SHISHI], {"coming": set(), "unlock": True}, 0),           # below: Junban brings it
    ([BOTH, CRACKED, "壁に亀裂がある。"], [DAIZA, KIRETSU, SHISHI], {"coming": set(), "unlock": True}, 1),    # a chain
    ([BOTH, SHISHI_LINE], [DAIZA], {"coming": set(), "unlock": True, "mode": "unknown"}, 1),    # off the list: never
    ([CRACKED, BOTH], [SHISHI, DAIZA], {"coming": set()}, 1),                               # 四肢 has no easy line itself
], ids=["above", "below", "unlocked", "chain", "off-list", "no-card-itself"])
def test_which_neighbours_count_as_learned(tmp_path, texts, listed, more, new_beside):
    # why: each case is what Anki shows; a word counted too soon is a card with a second new word on it
    row = _cut(_episode(tmp_path, *texts), "ja", {SHISHI, DAIZA, KIRETSU}, listed, **more)["台座"]
    assert row["other_new"] == new_beside


def test_a_word_that_leaned_on_a_card_never_made_takes_its_own_easy_line_next(tmp_path):
    # why: 台座's line leaned on 四肢, which Anki Miner has no definition for; its other line was clear all along
    path = _episode(tmp_path, BOTH, SHISHI_LINE, "古い台座がある。")
    row = _cut(path, "ja", {SHISHI, DAIZA}, [SHISHI, DAIZA], coming=set(), ranked=lambda _k: {DAIZA: [BOTH]})["台座"]
    assert row["line_text"] == BOTH and row["leans"] == [list(SHISHI)] and row["needs"] == [[]]
    alone = _cut(path, "ja", {SHISHI, DAIZA}, [DAIZA], coming=set(), ranked=lambda _k: {DAIZA: [BOTH]})["台座"]
    assert alone["line_text"] == "古い台座がある。" and alone["other_new"] == 0


def test_a_line_inside_another_words_card_waits_for_that_cards_own_line(tmp_path):
    # why: the ledger keeps a card by the line it was cut from; the line it adds is in no record, so it read as free
    path = _episode(tmp_path, "台座の前で、", "亀裂を見つけた。", gap=3)
    row = _cut(path, "ja", {DAIZA, KIRETSU}, [DAIZA, KIRETSU], left=True)["亀裂"]
    assert row["reason"] == "line-taken" and row["needs"] == [sentences.norm_line("台座の前で、")]


def test_an_easy_line_beside_another_cards_line_is_taken_before_one_that_holds_a_new_word(tmp_path):
    # why: 洞窟's easy line shares 剣を抜いて、 with 台座's card; the pick went for the line with 四肢, which is never sent
    path, cave = tmp_path / "episode.srt", ("洞窟", "ドウクツ")
    path.write_text("".join(f"{n}\n00:00:{at:02d},000 --> 00:00:{at + 3:02d},000\n{text}\n\n" for n, (at, text) in
                            enumerate([(1, "台座の前で、"), (4, "彼は剣を抜いて、"), (7, "洞窟の奥へ走っていった。"),
                                       (30, "洞窟の中で四肢が動かない。")], 1)), encoding="utf-8")
    got = _cut(path, "ja", {DAIZA, cave, SHISHI}, [DAIZA, cave])
    assert got["台座"]["line_expansion"] == [0, 1] and got["洞窟"]["line_expansion"][0] == 1, "both hold the middle line"
    assert (got["洞窟"]["line_text"], got["洞窟"]["other_new"]) == ("洞窟の奥へ走っていった。", 0)


@pytest.mark.parametrize("lang, text, first, word", [("ja", JA[2][0], SHISHI, DAIZA), ("zh", ZH[2][0], DENGLONG, YESHI)])
def test_a_books_sentence_anki_miner_cant_cut_is_nothing_to_wait_for(tmp_path, lang, text, first, word):
    # why: its card would hold another place's sentence whatever is learned: looked at again at every sync, for nothing
    path = tmp_path / "book.txt"
    path.write_text(text + "\n", encoding="utf-8")
    for cuts, needs in ((True, [[[*first, "above"]]]), (False, [])):
        units = SimpleNamespace(fits=lambda _lines: True,
                                card=lambda line: book_units.Card(line, 0, 0, len(line)) if cuts else None)
        row = _cut(path, lang, {first, word}, [first, word], units=units, unlock=True, waiting={first})[word[0]]
        assert row["other_new"] > 0 and row["needs"] == needs


def test_a_books_sentence_anki_miner_cant_cut_is_never_sent_for_junbans_sake(tmp_path):
    # why: 四肢's card coming first clears the new word, not the place its card would be cut from
    path = tmp_path / "book.txt"
    path.write_text(BOTH + "\n" + SHISHI_LINE + "\n", encoding="utf-8")
    units = SimpleNamespace(fits=lambda _l: True, card=lambda s: None if "台座" in s else book_units.Card(s, 0, 0, len(s)))
    row = _cut(path, "ja", {SHISHI, DAIZA}, [DAIZA, SHISHI], units=units, coming=set(), unlock=True)["台座"]
    assert row["other_new"] > 0


def test_a_row_edited_by_hand_never_stops_the_other_words_look(rounds):
    # why: one unreadable row made every look fail, so no word was ever looked at again
    with _past_look(rounds, 5) as ledger:
        job = ledger.queue("ja", 3, "test", None)
        ledger.set_state(job, "done", picked={"words": [], "left": [
            {"word": "亀裂", "reading": "キレツ", "why": L.LEFT_NOT_I1, "needs": [[[*SHISHI, ""]]]}]})
        assert _look(ledger, "ja", [DAIZA, KIRETSU], "s1", learned={SHISHI}) == [3]


def _past_look(rounds, needs):
    """A ledger whose episode 2 has 台座 waiting for `needs`, as its pick wrote it."""
    ledger = Ledger(rounds.path)
    job = ledger.queue("ja", 2, "test", None)
    ledger.set_state(job, "done", picked={"words": [], "left": [
        {"word": "台座", "reading": "ダイザ", "why": L.LEFT_NOT_I1, "needs": needs}]})
    return ledger


@pytest.mark.parametrize("needs, state, again", [
    ([[[*SHISHI, "above"], [*KIRETSU, ""]]], {"learned": {SHISHI}}, False),             # one of the two is still new
    ([[[*SHISHI, "above"], [*KIRETSU, ""]]], {"learned": {SHISHI, KIRETSU}}, True),
    ([[[*SHISHI, "above"]]], {}, True),                                                 # was on the list, left it
    ([[[*SHISHI, ""]]], {}, False),                                                     # never on it, still new
    ([[[*SHISHI, ""]]], {"coming": {"四肢"}}, False),                                   # a card, but no place before it
    (["taken"], {}, True), ([], {"learned": {SHISHI}}, False), ([[]], {}, True),
    ([[[*KIRETSU, "above"]], "taken"], {"coming": {"亀裂"}}, True),                       # either way is enough
    ([[[*SHISHI, ""]]], {"learned": {SHISHI, DAIZA}}, False),                           # learned itself: no card
    ([[[*SHISHI, ""]]], {"learned": {SHISHI}, "coming": {"台座"}}, False),              # its card is there already
], ids=["one-of-two", "both", "left-the-list", "off-list-new", "off-list-card", "line-free", "nothing", "open",
        "either",
        "known", "carded"])
def test_what_ends_a_words_wait(rounds, needs, state, again):
    # why: each way a wait can end, and each that must not: a look too many is a pick for nothing, one too few a word lost
    with _past_look(rounds, needs) as ledger:
        assert _look(ledger, "ja", [DAIZA], "s1", **state) == ([2] if again else [])
