"""PRESS-POWER part 2: a card the learner suspended (no flag: a bad sentence, Sonic's table of 2026-12-20) blocked its
word's new one — Anki Miner's `mine` calls it a duplicate, and nothing looked again.

Held here: the new card is made beside it and the old one stays as it is (never un-suspended, never rewritten); never
beside a card in reviews, a flagged one, one Surasura suspended itself, or on the old card's own line; a ⇄ on such a card
makes a new one. Real lines (the Kantan-SL cases), ja and zh; Anki is the suite's fake.
"""
import pytest

from app import anki_connect
from app.connect import runner, swap
from tests.connect.test_am_fix_swap_duplicate import Anki, _steps, _words
from tests.connect.test_full_swap import MAPPING, _card, _made_by_connect, _rendered
from tests.connect.test_kantan_sl_swap import CASES, Steps, _lists, ledger  # noqa: F401


class FieldAnki(Anki):
    """`find_notes` by the word field too (`suspended_twin`'s search)."""

    def find_notes(self, query):
        self.asked = query
        if not query.startswith('"note:'):
            return super().find_notes(query)
        return [i for i, n in self.notes_.items() if f'"Word:{n["fields"]["Word"]["value"]}"' in query]


def _away(lang, queue=-1, flags=0, tag=None):
    anki = _card(FieldAnki(), lang)
    anki.cards_[9000].update(queue=queue, flags=flags)
    if tag:
        anki.notes_[900]["tags"].append(tag)
    return anki


def _refused(ledger, lang, anki, tmp_path, monkeypatch, line=None, rendered=True):
    """An episode's batch Anki Miner answered `duplicate` for, then the look beside it -> its outcome row."""
    steps = _steps(tmp_path, monkeypatch, anki, _rendered(tmp_path, lang) if rendered else None)
    steps._mapping = MAPPING
    job = ledger.job_by_id(ledger.queue(lang, 7, "user", None, store_id="s1"))
    words = [dict(w, line_text=line or w["line_text"]) for w in _words(lang)]
    got = {"outcomes": [dict(runner._unsure(words[0]), outcome="duplicate")], "doubt": False}
    runner._beside_suspended(steps, ledger, lang, job, {"video": "a.mkv", "subtitle": "a.ass"}, words, 1, got)
    return got["outcomes"][0], got


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_word_whose_card_you_suspended_gets_a_new_card_and_that_one_stays_as_it_is(ledger, lang, tmp_path,  # noqa: F811
                                                                                     monkeypatch):
    anki = _away(lang)
    fields, card = {k: dict(v) for k, v in anki.notes_[900]["fields"].items()}, dict(anki.cards_[9000])
    row, _got = _refused(ledger, lang, anki, tmp_path, monkeypatch)
    assert row["outcome"] == "made" and row["note_id"] != 900 and row["note_id"] in anki.notes_
    assert anki.notes_[900]["fields"] == fields and anki.cards_[9000] == card, "the old card: nothing written"
    assert not [e for e in anki.log if e[0] in ("unsuspend", "suspend", "set_flag", "update")]


@pytest.mark.parametrize("state", [dict(queue=2), dict(queue=0), dict(queue=-2), dict(flags=1), dict(flags=3),
                                   dict(tag="surasura::shelf"), dict(tag="Surasura::out::Toshokan"), dict(tag="leech"),
                                   dict(tag="surasura::swapped")],
                         ids=str)
def test_never_beside_a_card_in_reviews_a_flagged_one_or_surasuras_own_suspend(ledger, tmp_path, monkeypatch,  # noqa: F811
                                                                              state):
    anki = _away("ja", **state)
    row, _got = _refused(ledger, "ja", anki, tmp_path, monkeypatch)
    assert row["outcome"] == "duplicate" and not [e for e in anki.log if e[0] == "add_note"]


def test_never_the_suspended_cards_own_line_again_nor_a_render_that_gave_none(ledger, tmp_path, monkeypatch):  # noqa: F811
    row, _got = _refused(ledger, "ja", _away("ja"), tmp_path, monkeypatch, line=CASES["ja"][1])
    assert row["outcome"] == "duplicate"


def test_an_unrendered_line_stays_refused(ledger, tmp_path, monkeypatch):  # noqa: F811
    row, _got = _refused(ledger, "ja", _away("ja"), tmp_path, monkeypatch, rendered=False)
    assert row["outcome"] == "duplicate"


def test_anki_gone_meanwhile_leaves_the_word_to_be_tried_again(ledger, tmp_path, monkeypatch):  # noqa: F811
    anki = _away("ja")

    def closed(_ids):
        raise anki_connect.AnkiError("closed")
    monkeypatch.setattr(anki, "notes", closed)
    monkeypatch.setattr(runner, "_anki_wait", lambda *a, **k: runner.Wait(runner.ANKI_CLOSED))
    row, got = _refused(ledger, "ja", anki, tmp_path, monkeypatch)
    assert row["outcome"] in runner.UNSETTLED and got["then"].reason == runner.ANKI_CLOSED


def test_anki_gone_at_the_first_leaves_every_refused_word_after_it_to_be_tried_again(ledger, tmp_path,  # noqa: F811
                                                                                     monkeypatch):
    # why: the rest stayed `duplicate`, which is settled: nothing ever looked at them again
    steps = _steps(tmp_path, monkeypatch, _away("ja"), None)

    def closed(*_a):
        raise runner.Wait(runner.ANKI_CLOSED)
    monkeypatch.setattr(steps, "suspended_twin", closed)
    words = [_words("ja")[0], dict(_words("ja")[0], word="努力"), dict(_words("ja")[0], word="気配")]
    got = {"outcomes": [dict(runner._unsure(w), outcome=o) for w, o in zip(words, ("duplicate", "duplicate", "made"))]}
    job = ledger.job_by_id(ledger.queue("ja", 7, "user", None, store_id="s1"))
    runner._beside_suspended(steps, ledger, "ja", job, {"video": "a.mkv"}, words, 1, got)
    assert [o["outcome"] for o in got["outcomes"]] == ["not_attempted", "not_attempted", "made"]
    assert got["then"].reason == runner.ANKI_CLOSED


def test_a_new_card_whose_answer_was_lost_is_in_doubt_and_the_words_after_it_untried(ledger, tmp_path,  # noqa: F811
                                                                                     monkeypatch):
    # why: `not_attempted`, the next try reads the card just added as a duplicate in reviews and records it refused;
    # a word in doubt is found by the job's tag first
    steps = _steps(tmp_path, monkeypatch, _away("ja"), None)
    monkeypatch.setattr(steps, "suspended_twin", lambda *_a: 900)

    def lost(*_a):
        raise runner.Wait(runner.ANKI_CLOSED)
    monkeypatch.setattr(steps, "swap_new_card", lost)
    words = [_words("ja")[0], dict(_words("ja")[0], word="努力")]
    got = {"outcomes": [dict(runner._unsure(w), outcome="duplicate") for w in words]}
    job = ledger.job_by_id(ledger.queue("ja", 7, "user", None, store_id="s1"))
    runner._beside_suspended(steps, ledger, "ja", job, {"video": "a.mkv"}, words, 1, got)
    assert [o["outcome"] for o in got["outcomes"]] == ["uncertain", "not_attempted"]


@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("landed", [True, False])
def test_a_new_card_added_as_anki_closed_is_in_doubt_never_called_refused(ledger, tmp_path, monkeypatch,  # noqa: F811
                                                                          lang, landed):
    # why: still `duplicate`, it was settled: a card in Anki nobody knew of, or a word never tried again
    anki = _away(lang)
    real = anki.add_note

    def lost(note):
        if landed:
            real(note)
        raise anki_connect.AnkiError("Could not reach Anki.", kind="offline")
    monkeypatch.setattr(anki, "add_note", lost)
    row, _got = _refused(ledger, lang, anki, tmp_path, monkeypatch)
    assert row["outcome"] == "uncertain"


def test_never_beside_a_suspended_card_while_another_note_of_the_word_cant_be_read(ledger, tmp_path,  # noqa: F811
                                                                                   monkeypatch):
    anki = _away("ja")
    real = anki.find_notes
    monkeypatch.setattr(anki, "find_notes", lambda q: real(q) + ([901] if q.startswith('"note:') else []))
    real_notes = anki.notes
    monkeypatch.setattr(anki, "notes", lambda ids: [{} if i == 901 else real_notes([i])[0] for i in ids])
    row, _got = _refused(ledger, "ja", anki, tmp_path, monkeypatch)
    assert row["outcome"] == "duplicate" and not [e for e in anki.log if e[0] == "add_note"]


def test_an_episodes_other_new_card_is_never_taken_for_this_words(ledger, tmp_path, monkeypatch):  # noqa: F811
    # why: every card of an episode's job carries its tag; only this word's note is an earlier try's answer
    anki = _away("ja")
    anki.add(940, "surasura::connect::x", "図書館", 1)
    anki.notes_[940]["fields"] = {"Word": {"value": "図書館", "order": 0}}
    monkeypatch.setattr(runner, "_tag", lambda _job: "x")
    anki.notes_[940]["tags"] = ["surasura::connect::x"]
    row, _got = _refused(ledger, "ja", anki, tmp_path, monkeypatch)
    assert row["outcome"] == "made" and row["note_id"] not in (900, 940)


@pytest.mark.parametrize("flags, kind", [(0, (swap.NEW_CARD, swap.PUT_AWAY)), (3, (swap.IN_PLACE, None))])
def test_a_journey_swap_on_a_card_you_suspended_makes_a_new_one(ledger, monkeypatch, flags, kind):  # noqa: F811
    # why: rewritten in place it stayed suspended: the pressed sentence was never met. A green one stays the loop's
    monkeypatch.setattr(swap, "in_place_on", lambda settings=None: True)
    anki = _away("ja", flags=flags)
    _made_by_connect(ledger, "ja")
    _lists("ja")
    got = swap.make_card("ja", CASES["ja"][0], old_note=900, by=swap.BY_JOURNEY, ledger=ledger, wake=False,
                         state_of=lambda w, r: None)
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: (7, CASES["ja"][2]))
    swap.look(Steps(), ledger, "ja", anki=anki, files=5)
    row = swap._rows(ledger, "id = ?", (got["id"],))[0]
    assert (row["kind"], row["kind_why"]) == kind
    assert anki.cards_[9000]["queue"] == -1


def test_the_new_cards_news_says_nothing_of_a_card_leaving_or_coming_back(monkeypatch):
    # why: *the old card left your reviews … puts the old one back*: it was suspended before the press and stays so
    from app.services import needs
    made = {"id": 1, "word": CASES["ja"][0], "at": "t", "kind": swap.NEW_CARD, "by": swap.BY_JOURNEY,
            "kind_why": swap.PUT_AWAY}
    entry, = needs._swap_entries({"swaps": {"made": [made]}}, set())
    assert entry.say == needs.STRINGS["swapped_why_put_away"]
    assert "suspended" in entry.say and "left your reviews" not in entry.say and "back" not in entry.say


@pytest.mark.parametrize("why, says", [("swapped_why_put_away", "is back as it was"),
                                       (None, "the old one is back in your reviews")])
def test_its_undo_never_says_the_suspended_card_is_back_in_reviews(monkeypatch, why, says):
    pytest.importorskip("PyQt6")
    from types import SimpleNamespace
    from app.qt import needs as page
    host = next(c for c in vars(page).values() if isinstance(c, type) and "_do_undo_swap" in vars(c))
    monkeypatch.setattr(swap, "act_undo", lambda *a: {})
    told = []
    me = SimpleNamespace(language="ja", read_settings=dict, refresh=lambda: None, _say=told.append, _stays=told.append,
                         _press=lambda name, entry, work, then, busy: then(work()))
    host._do_undo_swap(me, SimpleNamespace(data={"id": 1, "word": CASES["ja"][0], "why": why}), None)
    assert len(told) == 1 and says in told[0]
