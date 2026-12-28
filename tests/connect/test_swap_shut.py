"""A ⇄ made with Anki closed, through Torii: Connect's look goes in for the swaps alone.

What a wrong answer would cost, in order:
  * a second card for the word, or a card Surasura says was made and that isn't there;
  * an episode mined, filled or re-ordered on the way: only a swap's own card is written there, the rest waits for Anki;
  * anything at all changed for a learner without Torii.

The runner's real loop and the swap's real step (`runner.Steps.swap_new_card`) over real Japanese and Chinese lines.
"""
import contextlib

import pytest

from app import anki_connect
from app.connect import anki_session, runner, swap
from tests.connect.test_am_fix_swap_duplicate import Anki, _simple_swap, _steps, _words
from tests.connect.test_full_swap import _card, _rendered
from tests.connect.test_kantan_sl_swap import ledger  # noqa: F401
from tests.connect.test_swap_new_card_retry import _LoopSteps, _mining


class _Shut(_LoopSteps):
    """Anki closed; `torii`: whether the way opens. Every step after the card is Anki's, so it is named here."""
    url = "http://127.0.0.1:18765"
    torii = True

    gone = False                # Torii ended with the card's answer on its way

    def blocked(self, lang):
        return None if self.open or anki_connect.writes_shut() and not self.gone else anki_session.CLOSED

    def by_tag(self, lang, job, picked, words):
        if self.gone:
            raise runner.Wait(runner.ANKI_CLOSED)
        self.log.append(("by_tag", job["item_id"]))
        new = [n for n in self.real_anki.notes_ if n != 900]
        return [dict(runner._unsure(w), **({"outcome": "made", "note_id": new[0]} if new else {})) for w in words]

    session_blocked = blocked
    open = False

    @contextlib.contextmanager
    def anki_shut(self, lang):
        self.log.append(("way", lang))
        with anki_connect.through(18770 if self.torii else None, writes=True):
            yield


@pytest.fixture
def press(ledger, tmp_path, monkeypatch):  # noqa: F811
    """`press(lang)` -> (steps, anki, the swap's row): a ⇄ whose line is picked, its card still to make."""
    def on(lang):
        anki = _card(Anki(), lang)
        row = _simple_swap(ledger, lang, anki, monkeypatch)
        real = _steps(tmp_path, monkeypatch, anki, _rendered(tmp_path, lang))
        steps = _Shut(str(tmp_path / "loop"), real, _words(lang)[0]["word"])
        steps.real_anki = anki
        _mining(ledger, lang, row, steps)
        return steps, anki, row
    return on


def _look(steps, ledger, lang):  # noqa: F811
    runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)


def _row(ledger, row):  # noqa: F811
    return swap._rows(ledger, "id = ?", (row["id"],))[0]


def _did(steps):
    return [e[0] for e in steps.log if e[0] in ("prepare", "mine", "fill", "order", "generate_after")]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_swap_pressed_with_anki_closed_is_made_and_the_rest_waits_for_anki(ledger, press, lang):  # noqa: F811
    steps, anki, row = press(lang)
    _look(steps, ledger, lang)
    job, now = ledger.job_by_id(row["job_id"]), _row(ledger, row)
    assert (now["state"], now["new_note"]) == (swap.MADE, 951), "the card is there, and so is its Undo"
    assert (job["state"], job["resume"], job["reason"]) == ("waiting", "filling", anki_session.CLOSED)
    assert _did(steps) == [], "nothing read ahead, mined, filled or ordered while Anki is closed"
    assert swap.SWAP_TAG in anki.notes_[900]["tags"], "the old card is marked at once: one out, one in"
    steps.log.clear()
    _look(steps, ledger, lang)
    assert ("way", lang) not in steps.log, "what is left is Anki's: Torii isn't woken for it at every look"
    steps.open = True
    _look(steps, ledger, lang)
    assert ledger.job_by_id(row["job_id"])["state"] == "done" and _did(steps)[-2:] == ["fill", "order"]
    assert [op[0] for op in anki.log].count("add_note") == 1, "one card, never a second"
    assert _row(ledger, row)["new_note"] == 951


@pytest.mark.parametrize("landed", [True, False])
def test_an_answer_that_never_came_is_looked_for_before_the_card_is_sent_again(ledger, press, landed):  # noqa: F811
    """The job counts as begun: it can't be dropped, or given another line, with a card in Anki nobody knows of."""
    steps, anki, row = press("ja")
    real = anki.add_note

    def lost(note):
        if landed:
            real(note)
        steps.gone = True
        raise anki_connect.AnkiError("Torii made this write and then couldn't look at it.", kind="offline")
    anki.add_note = lost
    _look(steps, ledger, "ja")
    job = ledger.job_by_id(row["job_id"])
    assert (_row(ledger, row)["state"], job["resume"]) == (swap.QUEUED, "mining"), "nobody saw it: not said to be made"
    anki.add_note, steps.gone = real, False
    steps.log.clear()
    _look(steps, ledger, "ja")
    assert (_row(ledger, row)["state"], _row(ledger, row)["new_note"]) == (swap.MADE, 951)
    assert [n for n in anki.notes_ if n != 900] == [951] and ("by_tag", job["item_id"]) in steps.log


def test_without_torii_a_swap_waits_for_anki_as_ever(ledger, press):  # noqa: F811
    steps, anki, row = press("ja")
    steps.torii = False
    _look(steps, ledger, "ja")
    job = ledger.job_by_id(row["job_id"])
    assert (job["state"], job["resume"], job["reason"]) == ("waiting", None, anki_session.CLOSED)
    assert _did(steps) == [] and "add_note" not in [op[0] for op in anki.log]


def test_a_swap_only_anki_miner_can_make_waits_for_anki(ledger, press, monkeypatch):  # noqa: F811
    steps, anki, row = press("ja")
    monkeypatch.setattr(swap, "new_card_row", lambda ledger, job_id: None)      # an *Add now*: no old card beside it
    _look(steps, ledger, "ja")
    assert _did(steps) == [] and ledger.job_by_id(row["job_id"])["reason"] == anki_session.CLOSED
    assert ("way", "ja") not in steps.log


def test_a_kill_after_the_card_leaves_one_card_and_no_second(ledger, press, monkeypatch):  # noqa: F811
    """Surasura itself is ended between Anki's answer and its own record."""
    steps, anki, row = press("ja")
    real = anki.add_note

    def killed(note):
        real(note)
        raise SystemExit(1)
    anki.add_note = killed
    with pytest.raises(SystemExit):
        _look(steps, ledger, "ja")
    anki.add_note = real
    _look(steps, ledger, "ja")
    assert (_row(ledger, row)["state"], [n for n in anki.notes_ if n != 900]) == (swap.MADE, [951])


@pytest.mark.parametrize("stopped", ["before its record", "before the old card is put away"])
def test_a_stop_after_the_card_is_finished_at_the_next_look_with_anki_still_closed(ledger, press, monkeypatch,  # noqa: F811
                                                                                   stopped):
    """Else the word has two cards in reviews until Anki is opened."""
    steps, anki, row = press("ja")
    name = "_finish" if stopped == "before its record" else "_tag_waiting"
    real, hit = getattr(swap, name), []

    def killed(*a, **k):
        if ledger.job_by_id(row["job_id"])["state"] == "filling" or _row(ledger, row)["state"] == swap.MADE \
                or ledger.job_by_id(row["job_id"]).get("resume") == "filling":
            hit.append(1)
            raise SystemExit(1)
        return real(*a, **k)
    monkeypatch.setattr(swap, name, killed)
    with pytest.raises(SystemExit):
        _look(steps, ledger, "ja")
    monkeypatch.setattr(swap, name, real)
    assert hit and swap.SWAP_TAG not in anki.notes_[900]["tags"]
    ledger.conn.execute("UPDATE jobs SET state = 'filling', resume = NULL WHERE id = ?", (row["job_id"],))  # as a kill left it
    _look(steps, ledger, "ja")
    now = _row(ledger, row)
    assert (now["state"], now["new_note"], now["tagged"]) == (swap.MADE, 951, 1)
    assert swap.SWAP_TAG in anki.notes_[900]["tags"] and [op[0] for op in anki.log].count("add_note") == 1
    steps.log.clear()
    _look(steps, ledger, "ja")
    assert ("way", "ja") not in steps.log, "nothing of it is left for Torii"


def test_a_swap_found_to_be_anki_miners_wakes_torii_once_not_at_every_look(ledger, press):  # noqa: F811
    steps, anki, row = press("ja")
    anki.notes_[900]["modelName"] = "日本語 (recognition)"           # its note type changed since the ⇄
    _look(steps, ledger, "ja")
    assert ("way", "ja") in steps.log and "add_note" not in [op[0] for op in anki.log]
    steps.log.clear()
    _look(steps, ledger, "ja")
    assert ("way", "ja") not in steps.log, "Torii may sleep: only Anki Miner can make it, with Anki open"
    assert ledger.job_by_id(row["job_id"])["reason"] == anki_session.CLOSED
