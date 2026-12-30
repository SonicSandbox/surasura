"""NEEDS-TRUE 1: ⇄ on a word Anki Miner's dictionary lacked is asked of Anki Miner again, once a press.

*Needs you* tells the learner to press ⇄ again once a dictionary has the word. That press was answered from the old
answer: Anki Miner was never asked, and the same card stood there for good.

What a wrong answer costs: a promise that can't come true (the word never gets its card), or the other way round Anki
Miner asked for a hopeless word at every look (#19), a word the learner skipped sent again, or two cards of one word.
The runner's real loop, the real ledger and the page's real door over real Japanese and Chinese lines.
"""
import json

import pytest

from app import anki_connect
from app.connect import door_routes, runner, swap
from app.connect.ledger import Ledger, left_of
from app.services import needs
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_am_fix_swap_duplicate import Anki, _simple_swap, _steps, _words
from tests.connect.test_full_swap import _card, _rendered
from tests.connect.test_j_swap_door import _asks, _library, _line, _press
from tests.connect.test_kantan_sl_swap import CASES, JA, ZH, _row, ledger  # noqa: F401
from tests.connect.test_swap_in_place_stop import Killed
from tests.connect.test_swap_new_card_retry import _LoopSteps

LANGS = pytest.mark.parametrize("lang", ["ja", "zh"])
NO = "no_definition"


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    monkeypatch.setattr(door_routes, "_start_connect", lambda settings: None)
    monkeypatch.setattr(door_routes, "_connect_running", lambda: True)


class _Connect(FakeSteps):
    """The runner's fake steps on the case's real file: the pick names the ask's word, `mine` answers for it."""

    def __init__(self, folder, lang, item, words):
        folder.mkdir()
        super().__init__(str(folder), {"words": {str(item): words}, "line": {lang: []}})
        self._file = JA if lang == "ja" else ZH

    def subtitle(self, lang, job):
        return self._file

    def reading(self, lang, job):
        return None

    @property
    def sent(self):
        return [e[3] for e in self.log if e[0] == "mine"]


def _run(steps, ledger, lang):  # noqa: F811
    runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)


def _refused(ledger, lang, item, word, reading="", outcome=NO, app="3.7.0"):  # noqa: F811
    """An episode's own job of before: Anki Miner turned the word down."""
    job = ledger.queue(lang, item, "user", None, store_id="store-1")
    ledger.start_batch(job, 1, "run")
    ledger.end_batch(job, 1, "done", [{"word": word, "reading": reading, "outcome": outcome}], app)
    ledger.set_state(job, "done")
    return job


def _world(ledger, tmp_path, lang):  # noqa: F811
    """A word Anki Miner's dictionary lacked in two episodes, ⇄ pressed on its line -> (steps, item, word, its line)."""
    word, _old, other = CASES[lang]
    item = _library(lang)
    for at in (item, item + 50):
        _refused(ledger, lang, at, word)
    steps = _Connect(tmp_path / "steps", lang, item, [(word, "")])
    steps.plan["no_definition"] = [word]
    return steps, item, word, _line(lang, item, other)[0]


def _waits(ledger, lang):  # noqa: F811
    return swap.status_of(ledger.conn, lang)["waits"]


@LANGS
def test_a_press_asks_anki_miner_again_once_and_the_card_is_made_once_a_dictionary_has_the_word(ledger, tmp_path, lang):  # noqa: F811
    steps, item, word, line = _world(ledger, tmp_path, lang)
    ask = _press("card/make", lang, word, line)["id"]
    _run(steps, ledger, lang)
    assert steps.sent == [[word]], "the learner's press: Anki Miner is asked, whatever it said before"
    for _look in range(3):
        _run(steps, ledger, lang)
    assert steps.sent == [[word]], "once a press: no look of its own sends it again"
    assert (_row(ledger, ask)["state"], [(w["id"], w["why"]) for w in _waits(ledger, lang)]) == \
        (swap.WAITS, [(ask, swap.NO_DEFINITION)]), "still lacking: the true reason, one ask"
    [card] = needs._swap_entries({"swaps": {"made": [], "waits": _waits(ledger, lang)}}, frozenset())
    assert "press ⇄ in the journey again" in card.say

    steps.plan["no_definition"] = []                    # the dictionary has it now
    _run(steps, ledger, lang)
    assert steps.sent == [[word]], "a dictionary alone asks nothing: the press does"
    assert _press("card/make", lang, word, line)["id"] == ask, "the same ask, never a second one"
    _run(steps, ledger, lang)
    _run(steps, ledger, lang)
    assert steps.sent == [[word], [word]]
    assert _row(ledger, ask)["state"] == swap.MADE and len(_asks(ledger)) == 1 and _waits(ledger, lang) == []
    assert steps.anki.words() == [word], "one card"
    # the old answer stands nowhere: not for the word, nor under either episode that gave it
    assert ledger.uncardable(lang) == set() == ledger.uncardable(lang, "3.7.0")
    assert left_of(lang, [item, item + 50]) == {item: [], item + 50: []}
    assert ledger.refusals(lang, [item, item + 50]) == {}


@LANGS
def test_a_pick_by_itself_never_sends_the_word_again(ledger, tmp_path, lang):  # noqa: F811
    """#19 stands: an episode's own job, a level job, and a sentence chosen on the page (no card asked for)."""
    steps, item, word, line = _world(ledger, tmp_path, lang)
    steps.plan["level"] = [(lang, item, [(word, "")])]
    _run(steps, ledger, lang)
    ledger.queue(lang, item, "user", None, store_id="store-1")
    _run(steps, ledger, lang)
    with ledger.transaction():
        swap.ensure(ledger)
        now = swap._now()
        ledger.conn.execute("INSERT INTO swaps (language, word, reading, line_id, page_line, by, state, at, updated_at) "
                            "VALUES (?, ?, '', ?, ?, ?, ?, ?, ?)", (lang, word, line, line, swap.BY_CHOSEN, swap.ASKED, now, now))
    _run(steps, ledger, lang)
    assert steps.sent == [], steps.sent


@LANGS
def test_a_word_the_learner_skipped_stays_skipped_at_a_press(ledger, tmp_path, lang):  # noqa: F811
    steps, item, word, line = _world(ledger, tmp_path, lang)
    ledger.conn.execute("UPDATE outcomes SET outcome = 'skipped' WHERE job_id = 1")
    _press("card/make", lang, word, line)
    _run(steps, ledger, lang)
    assert steps.sent == []


@LANGS
def test_a_press_whose_run_broke_before_an_answer_is_still_owed_one(ledger, tmp_path, lang):  # noqa: F811
    """Why: Anki Miner crashed at the press's job; the next look took the old answer for this press's and said *no
    entry* for good, though nobody had been asked."""
    steps, _item, word, line = _world(ledger, tmp_path, lang)
    steps.plan.update(no_definition=[], crash_mid_batch=0, crash_always=True)
    ask = _press("card/make", lang, word, line)["id"]
    _run(steps, ledger, lang)
    assert _row(ledger, ask)["why"] != swap.NO_DEFINITION, "never an answer nobody gave"
    steps.plan["crash_mid_batch"] = None
    if _row(ledger, ask)["state"] == swap.WAITS:
        swap._set(ledger, ask, tried_at=1.0)            # its next look's time
    _run(steps, ledger, lang)
    _run(steps, ledger, lang)
    assert _row(ledger, ask)["state"] == swap.MADE and steps.anki.words() == [word]


@LANGS
@pytest.mark.parametrize("at", ["pick", "mine", "mid-batch:0", "after-mine", "fill", "order"])
def test_a_stop_at_any_step_of_the_press_never_leaves_two_cards_or_loses_it(ledger, tmp_path, lang, at):  # noqa: F811
    from tests.connect.fake_steps import Killed as Ended
    steps, _item, word, line = _world(ledger, tmp_path, lang)
    steps.plan.update(no_definition=[], kill=at)
    ask = _press("card/make", lang, word, line)["id"]
    with pytest.raises(Ended):
        _run(steps, ledger, lang)
    steps.plan["kill"] = None
    for _start in range(3):
        _run(steps, ledger, lang)
    assert steps.anki.words() == [word], "one card"
    assert (_row(ledger, ask)["state"], len(_asks(ledger)), _waits(ledger, lang)) == (swap.MADE, 1, [])


# --------------------------------------------------------------------------- #
# ⇄ on a card: the real step (`Steps.swap_new_card`), its old card in Anki
# --------------------------------------------------------------------------- #
class _Swap(_LoopSteps):
    """The runner's loop with the real new-card step, its pick the case's word on its other line."""

    def __init__(self, folder, real, lang):
        super().__init__(folder, real, CASES[lang][0])
        self.lang, self.gone = lang, False

    def pick(self, lang, job, video):
        return dict(super().pick(lang, job, video), words=_words(lang))

    def blocked(self, lang):
        return runner.ANKI_CLOSED if self.gone else None

    session_blocked = blocked

    def by_tag(self, lang, job, picked, words):
        if self.gone:
            raise runner.Wait(runner.ANKI_CLOSED)
        self.log.append(("by_tag", job["item_id"]))
        new = [n for n in self.real_anki.notes_ if n != 900]
        return [dict(runner._unsure(w), **({"outcome": "made", "note_id": new[0]} if new else {})) for w in words]


STOPS = ("the pick", "the render", "the card sent", "its answer lost", "its batch", "its record", "made")


@LANGS
@pytest.mark.parametrize("at", STOPS)
def test_a_swap_pressed_again_and_stopped_at_any_step_ends_with_one_new_card(ledger, tmp_path, monkeypatch, lang,  # noqa: F811
                                                                             at):
    anki = _card(Anki(), lang)
    row = _simple_swap(ledger, lang, anki, monkeypatch)
    word = CASES[lang][0]
    item = ledger.job_by_id(row["job_id"])["item_id"]
    renders = []
    steps = _Swap(str(tmp_path / "loop"), _steps(tmp_path, monkeypatch, anki, _rendered(tmp_path, lang), renders), lang)
    steps.real_anki = anki
    # its first ask: turned down (here as the job of that press recorded it), and again in another episode
    ledger.start_batch(row["job_id"], 1, "run")
    ledger.end_batch(row["job_id"], 1, "done", [{"word": word, "reading": "", "outcome": NO}], "3.7.0")
    ledger.set_state(row["job_id"], "done")
    _refused(ledger, lang, item + 50, word)
    swap._finish(ledger, lang, _row(ledger, row["id"]), {"queued": 0, "made": 0, "waits": 0, "dropped": 0},
                 state_of=lambda *_a: None)
    assert (_row(ledger, row["id"])["why"], renders) == (swap.NO_DEFINITION, [])
    got = swap.make_card(lang, word, by=swap.BY_JOURNEY, ledger=ledger, open_ask=True, wake=False)
    assert got["id"] == row["id"]

    def ended(*a, **k):
        raise Killed()
    real = anki.add_note
    with monkeypatch.context() as m:
        if at == "the pick":
            m.setattr(steps, "pick", ended)
        elif at == "the render":
            m.setattr(steps.real, "swap_new_card", ended)
        elif at == "the card sent":
            m.setattr(anki, "add_note", ended)
        elif at == "its answer lost":
            def lost(note):
                real(note)
                steps.gone = True
                raise anki_connect.AnkiError("Could not reach Anki.", kind="offline")
            m.setattr(anki, "add_note", lost)
        elif at == "its batch":
            m.setattr(Ledger, "end_batch", ended)
        elif at == "its record":
            m.setattr(steps, "record", ended)
        else:
            m.setattr(swap, "_queue_made", ended)
        if at == "its answer lost":
            _run(steps, ledger, lang)                   # (Anki gone: Connect waits)
        else:
            with pytest.raises(Killed):
                _run(steps, ledger, lang)
    steps.gone = False
    for _start in range(3):
        _run(steps, ledger, lang)
    now = _row(ledger, row["id"])
    new = [n for n in anki.notes_ if n != 900]
    assert (now["state"], new) == (swap.MADE, [now["new_note"]]), f"{at}: one new card beside the old, and it is the ask's"
    assert _waits(ledger, lang) == []


# --------------------------------------------------------------------------- #
# What is said while it waits
# --------------------------------------------------------------------------- #
def _said(*waits):
    [card] = needs._swap_entries({"swaps": {"made": [], "waits": list(waits)}}, frozenset())
    return card.say


@LANGS
def test_a_sentence_the_learner_picked_is_never_promised_a_new_episodes(ledger, tmp_path, lang):  # noqa: F811
    """Why: Swap makes that card from the picked sentence or from none (CARD-SENT): no new episode or book brings it."""
    word, _old, other = CASES[lang]
    item = _library(lang)
    line = _line(lang, item, other)[0]
    ask = _press("card/make", lang, word, line)["id"]
    swap._set(ledger, ask, state=swap.WAITS, why=swap.LINE_TAKEN, tried_at=1.0)
    [wait] = _waits(ledger, lang)
    assert "once a new episode" not in _said(wait) and "press ⇄" in _said(wait)
    free = {"id": 90, "word": word, "why": swap.TRIED}
    lacking = {"id": 91, "word": word, "why": swap.NO_DEFINITION}
    assert "once a new episode" in _said(free) and "press ⇄" not in _said(free)
    both = _said(wait, free, lacking)
    assert "once a new episode" in both and "press ⇄" in both and "isn't tried again" in both
    assert "once a new episode" not in _said(wait, lacking)


def test_the_answer_of_another_reading_stands(tmp_path):
    """Why: 生 (なま) made says nothing of 生 (せい), which has no entry; and an answer newer than the card is the true one."""
    with Ledger(str(tmp_path / "ledger.sqlite")) as led:
        for item in (1, 2):
            _refused(led, "ja", item, "生", "セイ")
        _refused(led, "ja", 3, "生", "ナマ", outcome="made")
        assert led.uncardable("ja") == {("生", "セイ")}
        _refused(led, "ja", 5, "生", "セイ", outcome="made")
        assert led.uncardable("ja") == set()
        _refused(led, "ja", 4, "生", "セイ")
        assert led.uncardable("ja") == {("生", "セイ")}
        assert led.refusals("ja", [4]) == {4: {("生", "セイ"): NO}}
        _refused(led, "ja", 6, "生", "ナマ")
        _refused(led, "ja", 7, "生", "ナマ", outcome="made")
        path = str(tmp_path / "ledger.sqlite")
        # the same Anki Miner's own card takes its answer away; a newer one's never the older one's (another dictionary)
        for item in (8, 9):
            _refused(led, "ja", item, "杖", "ツエ")
        _refused(led, "ja", 10, "杖", "ツエ", outcome="made", app="3.11.0")
        assert ("杖", "ツエ") in led.uncardable("ja", "3.7.0") and ("杖", "ツエ") not in led.uncardable("ja")
        _refused(led, "ja", 11, "杖", "ツエ", outcome="made")
        assert ("杖", "ツエ") not in led.uncardable("ja", "3.7.0")
        for item in (12, 13):
            _refused(led, "ja", item, "剣", "ケン")
        _refused(led, "ja", 14, "剣", "ケン", outcome="made", app=None)      # (a ⇄'s own card: its batch names no version)
        assert ("剣", "ケン") not in led.uncardable("ja", "3.7.0")
    left = left_of("ja", [4, 6], path)
    assert [w["word"] for w in left[4]] == ["生"], "せい: its *no* is the newest, though なま has its card"
    assert left[6] == [], "なま has its card since"


# --- *Try again* on a ⇄ that failed ----------------------------------------------------------------------------------- #
def _failed(ledger, tmp_path, lang):  # noqa: F811
    """A ⇄ Anki Miner stopped on twice -> (steps, item, word, the ask, its *Needs you* line's id)."""
    steps, item, word, line = _world(ledger, tmp_path, lang)
    steps.plan.update(no_definition=[], crash_mid_batch=0, crash_always=True)
    ask = _press("card/make", lang, word, line)["id"]
    for _look in range(3):
        _run(steps, ledger, lang)
    [need] = _lines(ledger, lang)
    return steps, item, word, ask, need


def _lines(ledger, lang):  # noqa: F811
    return [n["id"] for n in ledger.needs(lang) if n["kind"] == "mine-failed"]


@LANGS
def test_try_again_on_a_failed_swap_sends_that_swap_again_and_its_line_goes_with_its_card(ledger, tmp_path, lang):  # noqa: F811
    """Why: it asked for a *Mine* of the whole episode: cards the learner never asked for, and the ⇄'s own sentence
    still not made, its line standing."""
    from app.connect import status
    steps, item, word, ask, need = _failed(ledger, tmp_path, lang)
    [entry] = [n for n in status.read([lang])["languages"][lang]["needs"] if n["id"] == need]
    assert entry["swap"] is True, "the window knows it for a ⇄'s"
    asked = len(steps.sent)
    steps.plan["crash_mid_batch"] = None
    assert swap.send_again(lang, need) is True
    row = _row(ledger, ask)
    assert (row["state"], row["tried"], len(_asks(ledger))) == (swap.ASKED, None, 1)
    assert swap.send_again(lang, need) is True, "a second press: on its way already, never a second ask"
    _run(steps, ledger, lang)
    _run(steps, ledger, lang)
    assert steps.sent[asked:] == [[word]], "that word alone, once"
    assert _row(ledger, ask)["state"] == swap.MADE and steps.anki.words() == [word] and _lines(ledger, lang) == []
    assert ledger.conn.execute("SELECT COUNT(*) FROM jobs WHERE item_id = ? AND kind != 'swap' AND state != 'done'",
                               (item,)).fetchone()[0] == 0, "never a Mine of its episode"
    assert swap.send_again(lang, need) is False, "its card is made: nothing to ask for"


@LANGS
@pytest.mark.parametrize("over", ["skipped", "its line is gone"])
def test_try_again_that_comes_to_no_job_takes_the_failed_line_with_it(ledger, tmp_path, monkeypatch, lang, over):  # noqa: F811
    """Why: *Asked again: its new sentence comes next*, nothing came, and the failed line stood there for good."""
    steps, _item, _word, ask, need = _failed(ledger, tmp_path, lang)
    asked = len(steps.sent)
    assert swap.send_again(lang, need) is True
    if over == "skipped":
        monkeypatch.setattr(swap, "states", lambda language: lambda word, reading: "ignored")
    else:
        monkeypatch.setattr(swap, "_resolve_line_id", lambda *a, **k: None)
        monkeypatch.setattr(swap, "_read_now", lambda *a, **k: None)
    _run(steps, ledger, lang)
    row = _row(ledger, ask)
    assert (row["state"], row["why"]) == ((swap.DROPPED, "ignored") if over == "skipped" else (swap.WAITS, swap.LINE_GONE))
    assert _lines(ledger, lang) == [] and len(steps.sent) == asked


@LANGS
def test_a_swap_that_just_failed_with_no_other_line_left_keeps_its_failed_line(ledger, tmp_path, monkeypatch, lang):  # noqa: F811
    """Why: its *Try again* is the one way on; only a try that came to nothing takes it away."""
    steps, item, _word, ask, need = _failed(ledger, tmp_path, lang)
    swap._set(ledger, ask, state=swap.ASKED, line_id=None, tried=json.dumps([item]))
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: None)
    _run(steps, ledger, lang)
    assert _row(ledger, ask)["state"] == swap.WAITS and _lines(ledger, lang) == [need]


@LANGS
def test_try_again_asks_anki_miner_though_the_episodes_own_job_was_told_no_meanwhile(ledger, tmp_path, lang):  # noqa: F811
    steps, item, word, ask, need = _failed(ledger, tmp_path, lang)
    job = ledger.queue_level(lang, item, [(word, "")], store_id="store-1")      # (a top-up's own job, since the press)
    ledger.start_batch(job, 1, "run")
    ledger.end_batch(job, 1, "done", [{"word": word, "reading": "", "outcome": NO}], "3.7.0")
    ledger.set_state(job, "done")
    asked = len(steps.sent)
    steps.plan["crash_mid_batch"] = None
    assert swap.send_again(lang, need) is True
    _run(steps, ledger, lang)
    _run(steps, ledger, lang)
    assert steps.sent[asked:] == [[word]] and _row(ledger, ask)["state"] == swap.MADE


@pytest.mark.parametrize("reading, stays", [("ナマ", False), ("なま", False), ("", False), ("セイ", True)])
def test_a_swaps_end_takes_the_failed_line_of_its_own_reading_alone(ledger, tmp_path, reading, stays):  # noqa: F811
    """Why: 生 (せい)'s card made took away *Try again* of 生 (なま), whose sentence is still to make."""
    failed = ledger.queue_swap("ja", 1, "生", "ナマ", 1.0, store_id="store-1")
    ledger.need("ja", "mine-failed", "Anki Miner stopped", item_id=1, job_id=failed)
    swap._failed_lines_over(ledger, "ja", {"word": "生", "reading": reading, "job_id": failed + 1})
    assert bool(_lines(ledger, "ja")) is stays


@LANGS
def test_a_failed_swap_that_fails_again_keeps_one_line(ledger, tmp_path, lang):  # noqa: F811
    steps, _item, word, ask, need = _failed(ledger, tmp_path, lang)
    assert swap.send_again(lang, need) is True
    for _look in range(3):
        _run(steps, ledger, lang)
    [again] = _lines(ledger, lang)
    assert again != need, "a new try's failure is news"
    assert steps.anki.words() == [] and len(_asks(ledger)) == 1


def test_try_again_of_a_failed_episode_or_a_line_of_another_language_is_no_swaps(ledger, tmp_path):  # noqa: F811
    steps, item, _word, _ask, need = _failed(ledger, tmp_path, "ja")
    assert swap.send_again("zh", need) is False and swap.send_again("ja", need + 99) is False
    job = ledger.queue("ja", item + 7, "user", None, store_id="store-1")
    ledger.set_state(job, "failed")
    ledger.need("ja", "mine-failed", "Ep 7: Anki Miner stopped", item_id=item + 7, job_id=job)
    [other] = [n for n in _lines(ledger, "ja") if n != need]
    assert swap.send_again("ja", other) is False
    assert swap.send_again("ja", need, path=str(tmp_path / "none.sqlite")) is False
    steps.plan["crash_mid_batch"] = None
    assert swap.send_again("ja", need) is True
    _run(steps, ledger, "ja")
    _run(steps, ledger, "ja")
    assert _lines(ledger, "ja") == [other], "an episode's own failed line stays: its words are still to make"


# --- NEEDS-LATE: one failed ⇄ is one card ---------------------------------------------------------------------------- #
def _cards(lang, answered=frozenset()):
    """The cards *Needs you* shows of Connect's record as its status reads it now."""
    from app.connect import status
    return needs.entries(None, connect=status.read([lang])["languages"][lang], cards_on=True, answered=answered)


@LANGS
def test_a_failed_swap_is_one_card_that_says_whats_true_with_try_again(ledger, tmp_path, lang):  # noqa: F811
    """Why (WALK-23, R2): the failure's card said *It is tried again later* and, below it, a second card said *No new
    card for 「…」 yet*, each with half of what holds; ✕ on one left the other."""
    _steps_, _item, word, ask, need = _failed(ledger, tmp_path, lang)
    [card] = _cards(lang)
    assert card.data["need_id"] == need and card.actions == ("try_again", "open_logs", "dismiss") and card.data["swap"]
    assert f"「{word}」" in card.title and card.title.endswith(runner.SWAP_NEXT["same"]), "a picked line: tried again, true"
    assert card.say == needs.STRINGS["swap_waits_say_line"] and card.lines == (), "and what else he can do"
    from app.connect import status
    status.dismiss(need)
    assert _cards(lang) == [], "✕ takes the failure off, never a second card in its place"
    # its own line over (a new try ended without a card for another reason): the waiting card says why, as before
    ledger.conn.execute("UPDATE needs SET fixed_at = at")
    swap._set(ledger, ask, why=swap.LINE_GONE)
    [card] = _cards(lang)
    assert card.kind == needs.SWAP_WAITS and word in card.title


@LANGS
def test_a_failed_swap_whose_next_line_never_came_no_longer_says_one_is_looked_for(ledger, tmp_path, lang):  # noqa: F811
    """A flag's ⇄: *Another line is looked for next* is over once none was found — the card says why, and what helps."""
    from app.connect import sentences
    _steps_, item, word, ask, need = _failed(ledger, tmp_path, lang)
    swap._set(ledger, ask, by="flag", line_id=None, page_line=None, why=sentences.ONE_LINE)
    ledger.conn.execute("UPDATE needs SET say = replace(say, ?, ?)", (runner.SWAP_NEXT["same"], runner.SWAP_NEXT["other"]))
    [card] = _cards(lang)
    assert runner.SWAP_NEXT["other"] not in card.title and card.title.endswith("tried twice.")
    assert [ln.text for ln in card.lines] == [needs.STRINGS["swap_waits_line"].format(
        word=word, why=needs.STRINGS["swap_why"][sentences.ONE_LINE])]
    assert card.say == needs.STRINGS["swap_waits_say"]
    swap._set(ledger, ask, why=swap.NO_DEFINITION)                      # no line helps a word with no entry
    [card] = _cards(lang)
    assert card.say == needs.STRINGS["swap_waits_say_never"] and "again later" not in card.title


@LANGS
def test_another_words_wait_keeps_its_own_card_beside_the_failed_one(ledger, tmp_path, lang):  # noqa: F811
    _steps_, _item, _word, _ask, need = _failed(ledger, tmp_path, lang)
    now = swap._now()
    ledger.conn.execute("INSERT INTO swaps (language, word, reading, by, state, why, at, updated_at) VALUES "
                        "(?, '学生', '', 'flag', ?, ?, ?, ?)", (lang, swap.WAITS, swap.TRIED, now, now))
    failed, waiting = sorted(_cards(lang), key=lambda c: c.kind)
    assert failed.data["need_id"] == need and waiting.kind == needs.SWAP_WAITS and waiting.data["words"] == ["学生"]


@LANGS
def test_a_waiting_word_stands_on_its_newest_failure_and_never_behind_a_refusal_that_says_another_thing(ledger, tmp_path, lang):  # noqa: F811,E501
    """Anki's refusal of the word, from before, still stands: this ask's failure is the newer one, and a wait with a
    reason the refusal doesn't give keeps its own card."""
    from app.connect import sentences
    _steps_, _item, _word, ask, need = _failed(ledger, tmp_path, lang)
    ledger.conn.execute("UPDATE needs SET kind = ? WHERE id = ?", (runner.MINE_REFUSED, need))
    swap._set(ledger, ask, why=swap.TRIED)
    assert status_wait(ledger, lang)["failed"] == need and len(_cards(lang)) == 1       # it says it: one card
    swap._set(ledger, ask, why=sentences.ONE_LINE)
    assert "failed" not in status_wait(ledger, lang)
    assert sorted(c.kind for c in _cards(lang)) == sorted([runner.MINE_REFUSED, needs.SWAP_WAITS])
    cols = [r[1] for r in ledger.conn.execute("PRAGMA table_info(needs)") if r[1] != "id"]
    ledger.conn.execute(f"INSERT INTO needs ({', '.join(cols)}) SELECT "
                        f"{', '.join(chr(39) + 'mine-failed' + chr(39) if c == 'kind' else c for c in cols)} FROM needs WHERE id = ?",
                        (need,))
    newer = ledger.conn.execute("SELECT MAX(id) FROM needs").fetchone()[0]
    swap._set(ledger, ask, why=swap.TRIED)                              # (either card could say it: the newest)
    assert status_wait(ledger, lang)["failed"] == newer


def status_wait(ledger, lang):
    [wait] = swap.status_of(ledger.conn, lang)["waits"]
    return wait


@LANGS
def test_a_failed_swaps_card_put_away_never_comes_back_as_its_wait(ledger, tmp_path, lang):  # noqa: F811
    """Its line closes once the episode's own cards are made, and the word still waits: put away with the card that
    spoke for it, it isn't said again. Another word's wait is."""
    _steps_, _item, _word, _ask, need = _failed(ledger, tmp_path, lang)
    [card] = _cards(lang)
    ledger.conn.execute("UPDATE needs SET fixed_at = ? WHERE id = ?", (swap._now(), need))
    [waits] = _cards(lang)
    assert waits.kind == needs.SWAP_WAITS and card.data["wait"] == waits.key
    left = frozenset([card.data["wait"]])
    assert _cards(lang, left) == []
    now = swap._now()
    ledger.conn.execute("INSERT INTO swaps (language, word, reading, by, state, why, at, updated_at) VALUES "
                        "(?, '学生', '', 'flag', ?, ?, ?, ?)", (lang, swap.WAITS, swap.TRIED, now, now))
    [other] = _cards(lang, left)
    assert other.data["words"] == ["学生"]
