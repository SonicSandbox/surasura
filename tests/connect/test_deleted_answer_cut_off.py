"""An answer to a deleted card that the end of the program cut off is settled at Connect's next look.

What is pinned here: `deleted.answer` records the learner's answer first, then may wait some seconds for the known
words (a sync holds them). The program ending in that wait left the card answered and its word unmarked, and nothing
ever asked again. Connect's run settles it beside the undos and tidies a kill left half-way: an answer that had landed
stands (once: one mark, one line in Send report's list, one ask of Swap's), one that hadn't is asked again, and one
still being given — by this window, or another program — is left alone.

What a wrong answer would cost: a word the learner marked known coming back as a card, or two new cards for one *Bad
card*, or a card asked about while its answer is being written.
Real lines from `tests/Test Resources/ja/library_episode.ass` and `zh/night_market.srt` (the deleted-card suite's
LINES), ja + zh.
"""
import subprocess
import sys
import threading
import time

import pytest

from app import anki_sync
from app.connect import deleted, runner, swap
from app.connect.ledger import Ledger
from app.services import flags, word_marks
from tests import cli_helpers as h
from tests.connect.fake_steps import FakeSteps
from tests.connect.test_kyou_dw_deleted import (LINES, _asked, _gone, _made, _never,  # noqa: F401
                                                swap_world)
from tests.cli_helpers import same_token_store_as_the_children  # noqa: F401  (autouse)

ANSWER = ("import sys\nfrom app import anki_sync\nfrom app.connect import deleted\n"
          "anki_sync.KNOWN_LOCK_WAIT = 300      # held through the test, however slow the PC\n"
          "print(deleted.answer(sys.argv[1], [int(sys.argv[2])], sys.argv[3], state_of=lambda w, r='': None))")


@pytest.fixture
def led():
    """The suite's own ledger, where a child process and the window's press open it."""
    with Ledger() as book:
        yield book


def _deleted(lang, led, n=1):
    """`n` cards Connect made that the learner deleted, each asked about; their mining over -> their notes."""
    _item, notes = _made(lang, led)
    for (job,) in led.conn.execute("SELECT id FROM jobs").fetchall():
        led.set_state(job, "done")
    _gone(lang, led, notes[:n])
    return notes[:n]


def _row(led, note):
    return led.conn.execute("SELECT why, undo, state FROM deleted WHERE note_id = ?", (note,)).fetchone()


def _cut(led, note, why):
    """The card as the end of the program leaves it: its answer claimed, nothing of what it did recorded (what the
    killed child of `test_an_answer_the_end_of_the_program_cut_off_is_asked_again` leaves)."""
    with led.transaction():
        led.conn.execute("UPDATE deleted SET why = ?, why_at = '2026-12-29T10:00:00Z' WHERE note_id = ?", (why, note))


def _start(lang, led, tmp_path):
    """Connect's start, one look with nothing to mine (`runner.run`, the real loop)."""
    runner.run({}, [lang], steps=FakeSteps(str(tmp_path), {"line": {lang: []}}), ledger=led,
               sleep=lambda _s: None, looks=1)


def _notes(rec):
    return [a["note_id"] for a in rec["asked"]]


def _answering(lang, note, why):
    """Another program giving this answer (a real one: `deleted.answer`)."""
    return subprocess.Popen([sys.executable, "-c", ANSWER, lang, str(note), why], cwd=h.root(), env=h.child_env(),
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def _claimed(led, note, child, limit=60):
    """Waits until the child has recorded the answer (it waits for the known words now)."""
    end = time.monotonic() + limit
    while _row(led, note)[0] is None:
        assert child.poll() is None, child.stdout.read().decode("utf-8", "replace")
        assert time.monotonic() < end, "the child never recorded its answer"
        time.sleep(0.02)


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_an_answer_the_end_of_the_program_cut_off_is_asked_again(lang, led, tmp_path):
    # why: the learner pressed Known while a sync held the known words, and Surasura ended before it could write: the
    # word is not known, so its card must ask again — it was answered for good, and the word came back as new. A
    # second program still in that wait is not cut off: its card is left to it, and its mark lands once
    (note,), word = _deleted(lang, led), LINES[lang][0][0]
    held, refused = anki_sync.hold_known_words(lang, "Anki known-words sync")
    assert refused is None
    child = _answering(lang, note, deleted.KNOWN)
    try:
        _claimed(led, note, child)
        _start(lang, led, tmp_path)
        assert _row(led, note)[0] == deleted.KNOWN, "still being answered by another program: left to it"
    finally:
        child.kill()
        child.communicate()
        held.release()
    assert word_marks.states(lang, [word])[word] is None and _asked(lang, led)["asked"] == []
    _start(lang, led, tmp_path)
    assert _notes(_asked(lang, led)) == [note], "cut off: asked again at the next start"
    got = deleted.answer(lang, [note], deleted.KNOWN, ledger=led, state_of=_never)
    assert got["done"] == [(note, word)] and word_marks.states(lang, [word])[word] == "known"


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("why, mark", [(deleted.KNOWN, "known"), (deleted.IGNORE, "ignore"),
                                       (deleted.PARSING, "ignore")])
def test_a_mark_that_landed_before_the_cut_stands_once(lang, why, mark, led, tmp_path):
    # why: the program can end after the mark and before its record: the word is as the learner said, so nothing is
    # asked again and nothing is marked twice; a parsing mistake's line still reaches Send report's list, once
    (note,), (word, _r, sentence) = _deleted(lang, led), LINES[lang][0]
    _cut(led, note, why)
    word_marks.apply(lang, [(word, mark)], unknow=mark == "ignore")
    with open(anki_sync._known_path(lang), "rb") as f:
        known = f.read()
    for _look in range(2):
        _start(lang, led, tmp_path)
        assert _asked(lang, led)["asked"] == [] and _row(led, note)[0] == why, "the answer stands"
        assert word_marks.states(lang, [word])[word] == mark
        assert [(ln["line"], ln["word"]) for ln in flags.read(lang)] == \
            ([(sentence, word)] if why == deleted.PARSING else [])
    with open(anki_sync._known_path(lang), "rb") as f:
        assert f.read() == known, "the known words aren't written again"
    assert [r["note_id"] for r in deleted.report_rows(lang)[0]] == ([] if why == deleted.PARSING else [note])


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("why", [deleted.IGNORE, deleted.PARSING, deleted.BAD, deleted.LINE])
def test_a_word_known_since_the_cut_is_never_asked_again(lang, why, led, tmp_path):
    # why: WL-6 — the answer didn't land and the word became known another way meanwhile: nothing is left to ask
    (note,), word = _deleted(lang, led), LINES[lang][0][0]
    _cut(led, note, why)
    word_marks.apply(lang, [(word, "known")])
    _start(lang, led, tmp_path)
    rec = _asked(lang, led)
    assert rec["asked"] == [] and rec["known"] == 1 and _row(led, note) == (None, None, deleted.WAS_KNOWN)
    assert flags.read(lang) == [], "no line for an answer that did nothing"


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("why", [deleted.BAD, deleted.LINE])
def test_a_new_card_already_asked_for_is_never_asked_for_twice(lang, why, led, swap_world, tmp_path):  # noqa: F811
    # why: Swap took the ask, then the program ended: asked again, a second press would make the word two new cards.
    # The answer stands with that ask (its Undo finds it); *Only in this sentence*'s line reaches the list too. A card
    # whose ask never reached Swap, beside it, is asked again, and its press makes one ask
    swap_world[1](lang)
    notes = _deleted(lang, led, n=2)
    word, reading, sentence = LINES[lang][0]
    for note in notes:
        _cut(led, note, why)
    ask = swap.make_card(lang, word, reading, old_note=notes[0], by=swap.BY_BAD_CARD, ledger=led, wake=False)["id"]
    _start(lang, led, tmp_path)
    assert _notes(_asked(lang, led)) == notes[1:], "only the one Swap never heard of"
    assert deleted.answer(lang, notes[:1], why, ledger=led)["done"] == [], "a press finds nothing to answer"
    assert deleted.answer(lang, notes[1:], why, ledger=led)["done"] == [(notes[1], LINES[lang][1][0])]
    assert [r["old_note"] for r in swap._rows(led, "language = ?", (lang,))] == notes, "one ask a card"
    lines = {(ln["line"], ln["word"]) for ln in flags.read(lang)}
    assert lines == ({(sentence, word), (LINES[lang][1][2], LINES[lang][1][0])} if why == deleted.LINE else set())
    assert deleted.undo(lang, notes[:1], ledger=led)["skipped"] == [(notes[0], word, swap.NOT_MADE)], \
        "its Undo goes to the ask it left"
    assert led.conn.execute("SELECT id FROM swaps WHERE old_note = ?", (notes[0],)).fetchall() == [(ask,)]


@pytest.mark.parametrize("by, state", [(swap.BY_BAD_CARD, swap.UNDONE), (swap.BY_BAD_CARD, swap.DROPPED),
                                       (swap.BY_SWAP, swap.MADE)])
def test_an_ask_taken_back_dropped_or_not_this_answers_is_no_answer(by, state, led, swap_world, tmp_path):  # noqa: F811
    # why: *Bad card*, undone, pressed again and cut off: the ask on record is the one taken back, so no card is on its
    # way and the deleted card must ask again; so too beside a ⇄ the same card had before it was deleted
    swap_world[1]("ja")
    (note,), (word, reading, _s) = _deleted("ja", led), LINES["ja"][0]
    ask = swap.make_card("ja", word, reading, old_note=note, by=by, ledger=led, wake=False)["id"]
    with led.transaction():
        led.conn.execute("UPDATE swaps SET state = ? WHERE id = ?", (state, ask))
    _cut(led, note, deleted.BAD)
    _start("ja", led, tmp_path)
    assert _notes(_asked("ja", led)) == [note]


def test_an_answer_cut_off_while_connect_runs_is_settled_at_its_next_look(led, tmp_path):
    # why: Connect outlives the window: closed in that wait and opened again, the window finds the same Connect still
    # running, so its start alone would leave the card for another day
    (note,) = _deleted("ja", led)
    pauses = []

    class Steps(FakeSteps):
        def pick(self, lang, job, video):
            raise runner.Wait(runner.ANKI_MINER_OPEN)       # a wait that may end while Connect runs: it pauses and looks

    def pause(_seconds):
        _cut(led, note, deleted.KNOWN)
        pauses.append(_notes(_asked("ja", led)))
    steps = Steps(str(tmp_path), {"line": {"ja": [77]}, "queue": {"ja": [77]}, "absent": ["junban"]})
    runner.run({}, ["ja"], steps=steps, ledger=led, sleep=pause, looks=2)
    assert pauses == [[]], "cut off between the two looks, once"
    assert _notes(_asked("ja", led)) == [note]


def test_another_languages_cut_and_an_answer_on_record_are_left_alone(led, tmp_path):
    # why: Connect looks language by language; and an answer that ended well stays the learner's, though they cleared
    # the word's mark by hand since
    (cut,) = _deleted("zh", led)
    _cut(led, cut, deleted.KNOWN)
    _item, (answered,) = _made("ja", led, n=1, first=cut + 50)
    _gone("ja", led, [answered])
    word = LINES["ja"][0][0]
    assert deleted.answer("ja", [answered], deleted.KNOWN, ledger=led, state_of=_never)["done"]
    word_marks.apply("ja", [(word, None)])
    before = led.conn.execute("SELECT * FROM deleted ORDER BY note_id").fetchall()
    assert deleted.cut_off("ja", led) == 0
    assert led.conn.execute("SELECT * FROM deleted ORDER BY note_id").fetchall() == before
    assert deleted.cut_off("zh", led) == 1 and _notes(_asked("zh", led)) == [cut]


def test_an_answer_this_window_is_giving_is_left_alone_and_the_next_one_waits_for_it(led, monkeypatch):
    # why: a sync holds the known words while two lines are answered, one after the other: the look must not take the
    # first for cut off, and both land
    notes = _deleted("ja", led, n=2)
    going, free, got, real = threading.Event(), threading.Event(), {}, word_marks.apply

    def held_up(*a, **k):
        going.set()
        assert free.wait(60)
        return real(*a, **k)
    monkeypatch.setattr(word_marks, "apply", held_up)

    def press(n, why):
        got[n] = deleted.answer("ja", [notes[n]], why, state_of=_never)
    first = threading.Thread(target=press, args=(0, deleted.KNOWN))
    second = threading.Thread(target=press, args=(1, deleted.IGNORE))
    first.start()
    try:
        assert going.wait(60)
        second.start()
        assert deleted.cut_off("ja", led) == 0 and _row(led, notes[0])[0] == deleted.KNOWN
        assert _row(led, notes[1])[0] is None, "the second claims nothing before its turn"
    finally:
        free.set()
        first.join(60)
        second.join(60)
    words = [LINES["ja"][n][0] for n in (0, 1)]
    assert [got[n]["done"] for n in (0, 1)] == [[(notes[0], words[0])], [(notes[1], words[1])]]
    assert word_marks.states("ja", words) == {words[0]: "known", words[1]: "ignore"}
    assert deleted.cut_off("ja", led) == 0, "both on record"


def test_an_answer_that_waited_too_long_claims_nothing_and_says_so(led, monkeypatch):
    # why: the answer before it never ends: the press says *Nothing changed* and its card still asks
    (note,) = _deleted("ja", led)
    monkeypatch.setattr(deleted, "ANSWER_WAIT", 0.0)
    held, _busy = deleted._hold("ja", 0.0)
    got = []
    with held:
        press = threading.Thread(target=lambda: got.append(deleted.answer("ja", [note], deleted.KNOWN)))
        press.start()
        press.join(60)
    assert got == [{"done": [], "skipped": [], "error": deleted.REFUSED["busy"]}]
    assert _notes(_asked("ja", led)) == [note]


def test_states_that_cannot_be_read_leave_it_to_the_next_look_and_a_failure_never_stops_connect(led, tmp_path,
                                                                                                monkeypatch):
    # why: without the words' states nobody can tell a mark that landed from one that didn't: asked at a look that can
    # read them. A database error is Connect's log's, never the end of its run
    (note,) = _deleted("ja", led)
    _cut(led, note, deleted.KNOWN)
    with monkeypatch.context() as m:
        m.setattr(deleted, "_states", lambda _lang: None)
        assert deleted.cut_off("ja", led) == 0 and _row(led, note)[0] == deleted.KNOWN

        def locked(*_a, **_k):
            raise OSError("the disk is full")
        m.setattr(deleted, "cut_off", locked)
        _start("ja", led, tmp_path)
    _start("ja", led, tmp_path)
    assert _notes(_asked("ja", led)) == [note]


def test_a_ledger_with_no_deleted_card_has_nothing_to_settle(led):
    # why: every Connect look asks; a learner who deleted nothing has no table to read
    assert deleted.cut_off("ja", led) == 0 and not deleted._has(led.conn, "deleted")
