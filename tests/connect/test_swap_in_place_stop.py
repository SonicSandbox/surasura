"""Connect ended right after a ⇄ rewrote its card in place, before that was on record.

What a wrong answer would cost: the next look read Surasura's own new sentence as the learner's hand edit and made a new
card beside it — the one in reviews without a single review, the one with the learner's history left suspended. Now the
card is recognised as the swap's own work and only recorded; a sentence the learner did change stays theirs.

The runner's real loop and the swap's real step (`runner.Steps.swap_in_place`) over real Japanese and Chinese lines, Anki
open; the end of Connect is an exception nothing here catches, raised between two writes.
"""
import pytest

from app import anki_connect
from app.connect import fit_check, runner, sentence_audio, swap, swap_queue
from app.connect.ledger import Ledger
from tests.connect.test_am_fix_swap_duplicate import Anki as _AddAnki, _simple_swap, _steps, _words
from tests.connect.test_full_swap import _card, _rendered, _value
from tests.connect.test_kantan_sl_swap import CASES, Steps, _lists, _row, ledger  # noqa: F401
from tests.connect.test_swap_fallback import PICKED, _in_place_swap
from tests.connect.test_swap_new_card_retry import _LoopSteps as _NewCardSteps

LANGS = pytest.mark.parametrize("lang", ["ja", "zh"])
THIRD = {"ja": "図書館でまんがを借りてきた。", "zh": "我们明天再来吧。"}
STOPS = ("its record", "its batch")


class Anki(_AddAnki):
    def suspend(self, ids):
        for i in ids:
            self.cards_[int(i)]["queue"] = -1


class Killed(BaseException):
    """Surasura ended: nothing after it runs."""


class _Loop(_NewCardSteps):
    url = "http://127.0.0.1:9"              # the look puts cards back and away through `swap.AnkiSwap` (the fake Anki)

    def swap_in_place(self, *a):
        return self.real.swap_in_place(*a)

    def fill(self, lang, job, ids, **k):    # a rewritten card is handed on too
        return super().fill(lang, job, ids)


def _mining(ledger, lang, row, steps, line=None):  # noqa: F811
    job = ledger.job_by_id(row["job_id"])
    words = [dict(w, line_text=line or w["line_text"]) for w in _words(lang)]
    ledger.set_state(job["id"], "mining", picked=dict(
        PICKED, words=words, pairing=fit_check.version(steps.pairing(lang, job)), profile="p1"))


def _look(steps, ledger, lang):  # noqa: F811
    runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)


def _stopped(ledger, lang, tmp_path, monkeypatch, at="its batch"):  # noqa: F811
    """A flagged card rewritten in place, Connect ended just before `at` was written -> (anki, steps, row, renders)."""
    anki, renders = _card(Anki(), lang), []
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    steps = _Loop(str(tmp_path / "loop"), _steps(tmp_path, monkeypatch, anki, _rendered(tmp_path, lang), renders),
                  CASES[lang][0])
    _mining(ledger, lang, row, steps)

    def ended(*a, **k):
        raise Killed()
    with monkeypatch.context() as m, pytest.raises(Killed):
        if at == "its batch":
            m.setattr(Ledger, "end_batch", ended)
        else:                               # the write's record is `done`; the row's own last write never came
            write = sentence_audio._write_record
            m.setattr(sentence_audio, "_write_record", lambda led, rid, rec, new=False: (
                write(led, rid, rec, new=new), ended() if rec["state"] == sentence_audio.DONE else None))
        _look(steps, ledger, lang)
    assert _value(anki, "Sentence") == _rendered(tmp_path, lang)["fields"]["Sentence"], "written, and nobody recorded it"
    assert [b["state"] for b in ledger.batches(row["job_id"])] == ["running"] and len(renders) == 1
    return anki, steps, row, renders


def _notes(anki):
    return sorted(anki.notes_)


@LANGS
@pytest.mark.parametrize("at", STOPS)
def test_the_card_a_stopped_swap_rewrote_is_recorded_never_given_a_second_card(ledger, tmp_path, monkeypatch,  # noqa: F811
                                                                               lang, at):
    anki, steps, row, renders = _stopped(ledger, lang, tmp_path, monkeypatch, at)
    _look(steps, ledger, lang)
    row = _row(ledger, row["id"])
    assert _notes(anki) == [900], "one card, the one with the reviews"
    assert (row["state"], row["kind"], row["kind_why"], row["new_note"]) == (swap.MADE, swap.IN_PLACE, None, 900)
    card = anki.cards_[9000]
    assert (card["queue"], card["flags"], card["reps"], card["ivl"]) == (0, 0, 5, 21), "back in reviews, as it was"
    assert len(renders) == 1, "written once: nothing rendered or written again"
    assert ledger.outcomes(row["job_id"])[0]["sentence"] == CASES[lang][2]
    assert swap.undo(anki, ledger, lang, row["id"])["undone"]
    assert _value(anki, "Sentence") == _value(_card(Anki(), lang), "Sentence")
    assert _value(anki, "SentenceAudio") == "[sound:sl-old.mp3]"
    assert _value(anki, "Hint") == "the old line's" and anki.media["sl-old.mp3"] == b"ID3 old clip"
    assert "am-clip.mp3" not in "".join(anki.media) and _notes(anki) == [900]


@LANGS
def test_a_write_stopped_before_its_tags_is_written_again_whole_never_taken_as_done(ledger, tmp_path,  # noqa: F811
                                                                                    monkeypatch, lang):
    anki, renders = _card(Anki(), lang), []
    row = _in_place_swap(ledger, lang, anki, monkeypatch, tmp_path)
    steps = _Loop(str(tmp_path / "loop"), _steps(tmp_path, monkeypatch, anki, _rendered(tmp_path, lang), renders),
                  CASES[lang][0])
    _mining(ledger, lang, row, steps)

    def ended(*a, **k):
        raise Killed()
    with monkeypatch.context() as m, pytest.raises(Killed):
        m.setattr(anki, "tag", ended)
        _look(steps, ledger, lang)
    assert swap.SWAP_TAG not in anki.notes_[900]["tags"]
    _look(steps, ledger, lang)
    assert _notes(anki) == [900] and swap.SWAP_TAG in anki.notes_[900]["tags"]
    assert (_row(ledger, row["id"])["state"], len(renders)) == (swap.MADE, 2)


@LANGS
@pytest.mark.parametrize("field, value", [("Sentence", {"ja": "手で書き換えた文。", "zh": "我自己改的句子。"}),
                                          ("Hint", {"ja": "自分のメモ", "zh": "我的笔记"})])
def test_a_card_the_learner_changed_after_the_stop_is_still_theirs(ledger, tmp_path, monkeypatch, lang,  # noqa: F811
                                                                    field, value):
    anki, steps, row, _renders = _stopped(ledger, lang, tmp_path, monkeypatch)
    anki.notes_[900]["fields"][field]["value"] = value[lang]
    before = {k: v["value"] for k, v in anki.notes_[900]["fields"].items()}
    _look(steps, ledger, lang)
    row = _row(ledger, row["id"])
    assert (row["kind"], row["kind_why"]) == (swap.NEW_CARD, swap.HAND_EDITED)
    assert {k: v["value"] for k, v in anki.notes_[900]["fields"].items()} == before, "nothing of theirs written over"


@LANGS
def test_furigana_filled_after_the_stop_is_no_edit(ledger, tmp_path, monkeypatch, lang):  # noqa: F811
    # Backfill's ふりがな may reach the card before Connect's next look: it is Surasura's too
    anki, steps, row, _renders = _stopped(ledger, lang, tmp_path, monkeypatch)
    anki.notes_[900]["fields"]["SentenceFurigana"]["value"] = "新[あたら]しい 行[ぎょう]"
    _look(steps, ledger, lang)
    assert _notes(anki) == [900] and _row(ledger, row["id"])["state"] == swap.MADE


@LANGS
def test_a_later_swap_of_that_card_is_in_place_and_each_undo_gives_the_line_before(ledger, tmp_path,  # noqa: F811
                                                                                   monkeypatch, lang):
    anki, steps, first, _renders = _stopped(ledger, lang, tmp_path, monkeypatch)
    old = {k: v["value"] for k, v in _card(Anki(), lang).notes_[900]["fields"].items()}
    _look(steps, ledger, lang)
    word = CASES[lang][0]
    once = {k: v["value"] for k, v in anki.notes_[900]["fields"].items()}
    anki.cards_[9000].update(queue=-1, flags=3)
    entry = swap_queue.add(lang, word, 9000, 900, "sync-2")
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: (8, THIRD[lang]))
    swap.look(Steps(), ledger, lang, store_id="s1", anki=anki, files=5)
    row = swap._rows(ledger, "ref = ?", (entry["id"],))[-1]
    assert (row["state"], row["kind"]) == (swap.QUEUED, swap.IN_PLACE)
    third = _rendered(tmp_path, lang)
    third["fields"]["Sentence"] = THIRD[lang]
    steps.real = _steps(tmp_path, monkeypatch, anki, third)
    _mining(ledger, lang, row, steps, THIRD[lang])
    _look(steps, ledger, lang)
    assert _notes(anki) == [900] and _value(anki, "Sentence") == THIRD[lang]
    assert swap.undo(anki, ledger, lang, row["id"])["undone"]
    assert {k: v["value"] for k, v in anki.notes_[900]["fields"].items()} == once
    assert swap.undo(anki, ledger, lang, first["id"])["undone"]
    assert {k: v["value"] for k, v in anki.notes_[900]["fields"].items()} == old


def _job_gone(ledger, row):  # noqa: F811
    """The stopped job never gets back to its card: its video went."""
    ledger.end_batch(row["job_id"], 1, "uncertain")
    ledger.set_state(row["job_id"], "failed", reason="the video is gone")


def _state(anki):
    return ({k: v["value"] for k, v in anki.notes_[900]["fields"].items()}, sorted(anki.notes_[900]["tags"]),
            {k: anki.cards_[9000][k] for k in ("queue", "flags", "reps", "ivl")}, dict(anki.media))


@LANGS
def test_another_line_after_the_stop_goes_on_the_same_card_and_undo_gives_the_first_one(ledger, tmp_path,  # noqa: F811
                                                                                        monkeypatch, lang):
    """The swap asked another line once the stopped job had failed: the write nobody recorded is put back first, so the
    card is never judged hand-edited and Undo gives the learner's own line, not the one between."""
    anki, steps, row, _renders = _stopped(ledger, lang, tmp_path, monkeypatch)
    old = _state(_card(Anki(), lang))
    _job_gone(ledger, row)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: (8, THIRD[lang]))
    swap.look(Steps(), ledger, lang, store_id="s1", anki=anki, files=5)
    row = _row(ledger, row["id"])
    assert (row["state"], row["kind"], row["line"]) == (swap.QUEUED, swap.IN_PLACE, THIRD[lang])
    assert _state(anki) == old
    third = _rendered(tmp_path, lang)
    third["fields"]["Sentence"] = THIRD[lang]
    steps.real = _steps(tmp_path, monkeypatch, anki, third)
    _mining(ledger, lang, row, steps, THIRD[lang])
    _look(steps, ledger, lang)
    assert _notes(anki) == [900] and _value(anki, "Sentence") == THIRD[lang]
    assert swap.undo(anki, ledger, lang, row["id"])["undone"]
    assert _state(anki)[:2] == old[:2]


@LANGS
@pytest.mark.parametrize("ignored", [False, True], ids=["no other line", "the word ignored"])
def test_with_no_line_left_after_the_stop_the_card_is_as_the_learner_left_it(ledger, tmp_path, monkeypatch,  # noqa: F811
                                                                             lang, ignored):
    anki, _steps_, row, _renders = _stopped(ledger, lang, tmp_path, monkeypatch)
    _job_gone(ledger, row)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: None)
    if ignored:
        _lists(lang, ignored=[CASES[lang][0]])
    monkeypatch.setattr(anki, "busy", True, raising=False)          # reviewing: nothing written, asked again
    swap.look(Steps(), ledger, lang, store_id="s1", anki=anki, files=5)
    now = _row(ledger, row["id"])
    assert now["wrote"], "still to be put back"
    assert now["state"] == (swap.DROPPED if ignored else swap.ASKED), "and nothing started before that"
    monkeypatch.setattr(anki, "busy", False, raising=False)
    swap.look(Steps(), ledger, lang, store_id="s1", anki=anki, files=5)
    row = _row(ledger, row["id"])
    assert row["state"] == (swap.DROPPED if ignored else swap.WAITS) and row["wrote"] is None
    assert _state(anki) == _state(_card(Anki(), lang)), "its sentence, tags, clips, and still put away with its flag"


@LANGS
def test_another_press_on_that_card_waits_until_it_is_put_back(ledger, tmp_path, monkeypatch, lang):  # noqa: F811
    # the first swap is over (its word ignored, then not), its card not put back while the learner reviews: a new ask
    # on the same card read the leftover sentence as a hand edit
    anki, _steps_, first, _renders = _stopped(ledger, lang, tmp_path, monkeypatch)
    _job_gone(ledger, first)
    swap._set(ledger, first["id"], state=swap.DROPPED)
    swap._queue_drop(lang, first["ref"], "ignored")
    entry = swap_queue.add(lang, CASES[lang][0], 9000, 900, "sync-2")
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: (8, THIRD[lang]))
    anki.busy = True
    swap.look(Steps(), ledger, lang, store_id="s1", anki=anki, files=5)
    assert swap._rows(ledger, "ref = ?", (entry["id"],))[-1]["state"] == swap.ASKED
    anki.busy = False
    swap.look(Steps(), ledger, lang, store_id="s1", anki=anki, files=5)
    row = swap._rows(ledger, "ref = ?", (entry["id"],))[-1]
    assert (row["state"], row["kind"]) == (swap.QUEUED, swap.IN_PLACE)


def test_a_put_back_stopped_after_the_fields_still_puts_the_tags_back(ledger, tmp_path, monkeypatch):  # noqa: F811
    anki, _steps_, row, _renders = _stopped(ledger, "ja", tmp_path, monkeypatch)
    _job_gone(ledger, row)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: None)

    def ended(*a, **k):
        raise Killed()
    with monkeypatch.context() as m, pytest.raises(Killed):
        m.setattr(sentence_audio, "_tags_off", ended)
        swap.look(Steps(), ledger, "ja", store_id="s1", anki=anki, files=5)
    swap.look(Steps(), ledger, "ja", store_id="s1", anki=anki, files=5)
    assert _state(anki) == _state(_card(Anki(), "ja"))


@LANGS
def test_a_card_on_record_is_never_put_back_though_its_flag_was_taken_back_since(ledger, tmp_path,  # noqa: F811
                                                                                 monkeypatch, lang):
    anki, steps, row, _renders = _stopped(ledger, lang, tmp_path, monkeypatch)
    _look(steps, ledger, lang)
    after = _state(anki)
    swap._set(ledger, row["id"], state=swap.DROPPED)                # `_follow`: the queue's entry dropped once made
    if lang == "zh":                        # a ledger healed without its answers: the swap's own row still says made
        ledger.conn.execute("DELETE FROM outcomes WHERE job_id = ?", (row["job_id"],))
    swap.look(Steps(), ledger, lang, store_id="s1", anki=anki, files=5)
    assert _state(anki) == after and _row(ledger, row["id"])["wrote"]


@LANGS
def test_a_card_surasura_did_not_make_keeps_its_own_line_for_undo(ledger, tmp_path, monkeypatch, lang):  # noqa: F811
    # rewritten in place by the learner's own setting: written a second time after the stop, Undo gave Surasura's line
    monkeypatch.setattr(swap, "not_ours", lambda settings=None: swap.SAME)
    from tests.connect import test_swap_fallback
    monkeypatch.setattr(test_swap_fallback, "_made_by_connect", lambda *a: None)
    anki, steps, row, renders = _stopped(ledger, lang, tmp_path, monkeypatch)
    _look(steps, ledger, lang)
    assert _notes(anki) == [900] and len(renders) == 1
    assert swap.undo(anki, ledger, lang, row["id"])["undone"]
    assert _value(anki, "SentenceAudio") == "[sound:sl-old.mp3]" and _value(anki, "Hint") == "the old line's"


@LANGS
def test_while_anki_cannot_be_read_after_the_stop_nothing_is_decided(ledger, tmp_path, monkeypatch, lang):  # noqa: F811
    anki, steps, row, renders = _stopped(ledger, lang, tmp_path, monkeypatch)
    real = anki.notes

    def gone(ids):
        raise anki_connect.AnkiError("Could not reach Anki.", kind="offline")
    anki.notes = gone
    _look(steps, ledger, lang)
    assert _row(ledger, row["id"])["kind"] == swap.IN_PLACE and len(renders) == 1
    anki.notes = real
    _look(steps, ledger, lang)
    assert _notes(anki) == [900] and _row(ledger, row["id"])["state"] == swap.MADE


@LANGS
def test_a_new_cards_swap_stopped_before_its_old_card_was_put_away_is_finished_at_the_next_look(  # noqa: F811
        ledger, tmp_path, monkeypatch, lang):
    """The new card is on record, Connect ends, Anki stays open: the next look puts the old card away. While Anki is
    closed nothing is reviewed, so nothing has to be finished then."""
    anki = _card(Anki(), lang)
    anki.cards_[9000]["queue"] = 2          # in reviews still: the one to put away
    row = _simple_swap(ledger, lang, anki, monkeypatch)
    steps = _Loop(str(tmp_path / "loop"), _steps(tmp_path, monkeypatch, anki, _rendered(tmp_path, lang)),
                  CASES[lang][0])
    _mining(ledger, lang, row, steps)

    def ended(*a, **k):
        raise Killed()
    with monkeypatch.context() as m, pytest.raises(Killed):
        m.setattr(swap, "_take_old", ended)
        m.setattr(runner, "_name_media", ended)
        _look(steps, ledger, lang)
    assert len(_notes(anki)) == 2 and anki.cards_[9000]["queue"] == 2
    _look(steps, ledger, lang)
    assert len(_notes(anki)) == 2 and anki.cards_[9000]["queue"] == -1, "one of the two in reviews"
    assert _row(ledger, row["id"])["state"] == swap.MADE
