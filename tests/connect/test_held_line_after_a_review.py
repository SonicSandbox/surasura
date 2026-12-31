"""A card asked for in a review is made seconds after it, and its sentence counts as taken at once, everywhere.

Three changes meet here: Connect's pause ends when Anki is free again (`runner._AnkiFree`), the journey page asks which
sentences cards have (`lines/held`), and a sentence refused says its own reason (`swap._line_why`). Each has its own
tests; these hold them together, over one real ledger: what the page is told, what the ring says and what *Needs you*
says of the same sentence.

What a wrong answer costs a learner: a ☆ on a sentence the card just made has, or a *!* that names one reason on the
journey and another in *Needs you*. Real lines (the reported one; tests/Test Resources/zh/night_market.srt).
"""
import threading
import time

import pytest

from app.connect import anki_session, deleted, door_routes, pick, runner, sentences, swap
from app.connect import ledger as ledger_mod
from app.connect.ledger import SWAP, Ledger
from app.services import needs
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_anki_free import Evening, Listening
from tests.connect.test_ask_why import _left, _ring
from tests.connect.test_kantan_sl_swap import Anki
from tests.connect.test_own_pick_held import _held

# (the line, the word whose card is made from it, the word pressed on it after)
CASES = {"ja": ("そんなに無防備だと　お触りしちゃうぞ～。", "触る", "無防備"), "zh": ("這家店的牛肉麵非常有名，", "牛肉麵", "有名")}


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    path = str(tmp_path / "connect" / "ledger.sqlite")
    monkeypatch.setattr(ledger_mod, "path", lambda: path)
    monkeypatch.setattr(swap, "states", lambda _l: lambda _w, _r="": None)
    monkeypatch.setattr(swap, "old_card_of", lambda *a, **k: None)
    monkeypatch.setattr(swap, "_resolve_line_id", lambda _s, lang, _id, word=None, line=None: (1, CASES[lang][0]))
    monkeypatch.setattr(sentences, "swap_key", lambda _l, word, reading, _own: (word, reading))
    with Ledger(path) as book:
        yield book


class Steps(FakeSteps):
    """The swap job's one word, its card holding the line pressed."""

    def pick(self, lang, job, video):
        got = super().pick(lang, dict(job, kind="level") if job.get("kind") == SWAP else job, video)
        return dict(got, words=[dict(w, line_text=CASES[lang][0]) for w in got["words"]])


def _press(ledger, lang, word):
    return swap.make_card(lang, word, line_id="1:10000", by=swap.BY_ADD_NOW, ledger=ledger, wake=False)["id"]


def _row(ledger, ask):
    return swap._rows(ledger, "id = ?", (ask,))[0]


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_the_card_after_a_review_takes_its_sentence_at_once_and_the_next_word_on_it_is_told_why(ledger, tmp_path, lang):
    line, first, second = CASES[lang]
    evening, told = Evening((0, anki_session.REVIEWING), (22, None)), []
    steps = Steps(str(tmp_path), {"line": {lang: []}})
    steps.blocked = lambda _l: evening.passes.append(evening.now) or evening.why()
    steps.anki_free = evening.free
    real = evening.wait
    evening.wait = lambda s: told.append((evening.now, _held(lang)["lines"])) or real(s)     # the page's own question
    ask = _press(ledger, lang, first)
    runner.run({}, [lang], steps=steps, ledger=ledger, cancel=evening, looks=3)

    assert evening.passes[:2] == [0, 25], "seconds after the review, never at the 2 minutes"
    assert _row(ledger, ask)["state"] == swap.MADE
    key = sentences.norm_line(line)
    assert {tuple(map(tuple, lines)) for at, lines in told if at < 25} == {()}, "no card yet: the sentence is free"
    assert _held(lang)["lines"] == [[key, first]], "the page's very next question names its card"

    # the other word of the line, pressed on it: Connect's own pick leaves it, and the three places say one thing
    other = _press(ledger, lang, second)
    look = lambda: swap.look(steps, ledger, lang, anki=Anki(), files=5)  # noqa: E731
    look()
    _left(ledger, _row(ledger, other), pick.REASONS["line-taken"])
    look()
    row = _row(ledger, other)
    assert (row["state"], row["why"]) == (swap.WAITS, swap.LINE_TAKEN)
    why = needs.STRINGS["swap_why"][swap.LINE_TAKEN]
    asks = {a["word"]: a for a in door_routes.swaps_state(lang, None, None)}
    assert asks[second]["why"] == door_routes.ASK_NONE.format(why)
    [wait] = swap.status_of(ledger.conn, lang)["waits"]
    [card] = needs._swap_entries({"swaps": {"waits": [wait]}}, set(), set())
    assert [ln.text for ln in card.lines] == [needs.STRINGS["swap_waits_line"].format(word=second, why=why)]
    assert _held(lang)["lines"] == [[key, first]], "a refused press holds nothing"

    # the first card deleted: the sentence is free on the page, and the word still waiting on it is made from it
    [note] = [n for n, in ledger.conn.execute("SELECT note_id FROM outcomes WHERE outcome = 'made'")]
    deleted.seen(lang, [note], state_of=lambda w, r: None, ledger=ledger, likely_of=lambda *a: {})
    assert _held(lang)["lines"] == []
    swap._set(ledger, other, tried_at=0)            # (its next turn: a Generate since, or RETRY_S over)
    look()
    assert _row(ledger, other)["state"] == swap.QUEUED


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_reason_of_its_own_is_never_said_as_another_cards(ledger, tmp_path, lang):
    # why: both changes speak of one ring; a sentence no card has must not read as taken, nor the reverse
    _line, _first, second = CASES[lang]
    ask = _press(ledger, lang, second)
    steps = Steps(str(tmp_path), {"line": {lang: []}})
    swap.look(steps, ledger, lang, anki=Anki(), files=5)
    _left(ledger, _row(ledger, ask), pick.REASONS["unsure"])
    swap.look(steps, ledger, lang, anki=Anki(), files=5)
    assert _ring(lang) == door_routes.ASK_NONE.format(pick.REASONS["unsure"])
    assert _held(lang)["lines"] == []


def test_a_press_in_the_new_pause_still_brings_what_connect_asks(ledger, tmp_path, monkeypatch):
    # why: a kick is answered at the next look (NEEDS-LATE); the pause now ends by the press itself, not by the look
    # that took the kick, and the clock alone would keep the question for ten minutes
    from app.connect import kick
    steps, looks, offers = Listening(str(tmp_path), {"line": {"ja": []}}), [], []
    steps.anki_free = lambda: False

    def blocked(_lang):
        looks.append(time.monotonic())
        if len(looks) == 1:
            threading.Timer(0.3, kick.wake).start()
        return anki_session.CLOSED
    steps.blocked = blocked
    monkeypatch.setattr(runner, "_add_audio_offers", lambda *_a: offers.append(len(looks)))
    _press(ledger, "ja", "無防備")
    runner.run({}, ["ja"], steps=steps, ledger=ledger, looks=2)
    assert len(looks) == 2 and looks[1] - looks[0] < 4, "the press ends the pause"
    assert len(offers) == 2, "and its look asks, though ten minutes haven't passed"
