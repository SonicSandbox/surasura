"""A swap Surasura picks the sentence for waits for an i+1 one (SWAP-I1, 2027-01-01).

Connect's own cards wait when each line of a word holds another new word (`ledger.LEFT_NOT_I1`); a flag's swap took the
picker's first line all the same. Its sentence then marked that other word known, and the learner saw a card that
wasn't i+1. Now `swap._chosen` gives no such line: the ask waits with Connect's reason, its old card untouched, and is
looked at again as every other wait is. A sentence the learner clicked (⇄, *Add now*) is theirs: made as before.

What each test holds is in its name. The sentence table is the score's own in-memory one over real subtitle files in the
sandbox; the ledger is real; Anki is Tidy's fake. Japanese and Chinese.
"""
import copy
import os
import time

import pytest

from app import sentence_score as SS
from app.connect import ledger as L
from app.connect import sentences, swap
from app.path_utils import get_user_file
from app.sentence_table import TABLE_FILE
from app.services import needs
from tests.connect.test_e_connect_score import World
from tests.connect.test_e_fast_reads import LINES
from tests.connect.test_kantan_sl_swap import Anki, Steps, _lists, _old_card, _queued, ledger  # noqa: F401
from tests.test_sentence_score import L as Line

WORDS = {"ja": ("文化祭", "ぶんかさい"), "zh": ("夜市", "yèshì")}
PHRASES = {"ja": ("気がつく", ""), "zh": ("好吃的", "")}
OTHERS, BOTH = (needs.STRINGS["swap_why"].get(k) for k in (sentences.NOT_I1, sentences.NOT_I1 + " both"))
LANGS = pytest.mark.parametrize("lang", ["ja", "zh"])


@pytest.fixture(autouse=True)
def _plain(monkeypatch):
    monkeypatch.setattr(sentences, "young_weights", lambda language, read=None: {})
    monkeypatch.setattr(swap, "not_ours", lambda settings=None: swap.NEW)


def _generate(w, lang, crowded, lines=None, phrased=()):
    """A Generate's table: one line an episode (ep01 the best remembered), the episodes of `crowded` holding another
    new word each, those of `phrased` a new set phrase (the list's second row); its file written now."""
    lines = lines or LINES[lang][:3]
    episodes = [(f"ep{n:02d}", [text]) for n, text in enumerate(lines, 1)]
    tab = w.lib.table([WORDS[lang], PHRASES[lang]], episodes, lambda f, n, t: Line(
        0, f, n, t, WORDS[lang][0], cow=(0,) if f + 1 in crowded else (), crowd=(1,) if f + 1 in phrased else ()),
                      cowords=[(-1, [])], folder="HighPriority/show")
    for n, (name, texts) in enumerate(episodes, 1):
        w.tokens[w.path(name)] = [(t, []) for t in texts]
        w.place(name, n, ctx=max(0.0, 0.9 - n / 20))
    w.mp.setattr(SS, "_table", lambda language: tab)
    sentences._DATES.clear()
    path = os.path.join(get_user_file("results"), TABLE_FILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\0")
    return path


def _card(lang):
    """Anki with the learner's flagged card of the word (suspended, green), cut from the first line."""
    anki = _old_card(Anki(), lang, word=WORDS[lang][0])
    anki.notes_[900]["fields"]["Sentence"] = {"value": LINES[lang][0], "order": 9}
    return anki


def _flagged(lang):
    """... and its swap queued, as a sync queues a green flag."""
    _lists(lang)
    _queued(lang, WORDS[lang][0])
    return _card(lang)


def _one(ledger):
    return swap._rows(ledger, "1 = 1")[0]


@LANGS
def test_a_flags_swap_waits_while_each_other_line_holds_another_new_word(ledger, monkeypatch, lang):
    w = World(monkeypatch, lang)
    _generate(w, lang, crowded=(2, 3))
    anki = _flagged(lang)
    before = copy.deepcopy((anki.cards_, anki.notes_))
    out = swap.look(Steps(), ledger, lang, anki=anki, files=3)
    row = _one(ledger)
    assert (row["state"], row["why"], row["job_id"], out["waits"]) == (swap.WAITS, sentences.NOT_I1, None, 1)
    # the old card meanwhile: as the learner's flag left it — suspended and green, no tag, nothing written
    assert (anki.cards_, anki.notes_) == before
    assert [(c["queue"], c["flags"]) for c in anki.cards_.values()] == [(-1, swap.GREEN)]
    # *Needs you* says it waits and why: its own card's line is an easy one, so it speaks of the others
    card = needs._swap_entries({"swaps": swap.status_of(ledger.conn, lang)}, frozenset())[0]
    assert card.kind == needs.SWAP_WAITS
    assert [ln.text for ln in card.lines] == [needs.STRINGS["swap_waits_line"].format(word=WORDS[lang][0],
                                                                                     why=OTHERS)]


def _second(ledger, lang, took):
    """The flagged card is the new one of an earlier swap, whose older card it took out of reviews (`took`)."""
    swap.ensure(ledger)
    with ledger.transaction():
        ledger.conn.execute(
            "INSERT INTO swaps (language, word, by, state, kind, old_note, old_card, new_note, tagged, took, at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 800, 8000, 900, 1, ?, '2026-12-30T10:00:00Z', '2026-12-30T10:00:09Z')",
            (lang, WORDS[lang][0], swap.BY_JOURNEY, swap.MADE, swap.NEW_CARD, took))


@LANGS
@pytest.mark.parametrize("took", ["[8000]", "[]", None])
def test_a_word_whose_two_cards_are_both_out_is_said_so(ledger, monkeypatch, lang, took):
    # BOTH-OUT-SAYS, before: *each of its lines holds another new word* (two are easy: one on each of its cards), and
    # nothing said that neither card is in reviews. `took`: an older card the learner suspended themselves isn't Surasura's
    w = World(monkeypatch, lang)
    _generate(w, lang, crowded=(2, 3))
    anki = _flagged(lang)
    _second(ledger, lang, took)
    swap.look(Steps(), ledger, lang, anki=anki, files=3)
    waits = swap.status_of(ledger.conn, lang)["waits"]
    assert [(x["why"], x.get("both")) for x in waits] == [(sentences.NOT_I1, True if took == "[8000]" else None)]
    card = next(e for e in needs._swap_entries({"swaps": {"waits": waits}}, frozenset()) if e.kind == needs.SWAP_WAITS)
    assert [ln.text for ln in card.lines] == [needs.STRINGS["swap_waits_line"].format(
        word=WORDS[lang][0], why=BOTH if took == "[8000]" else OTHERS)]


@LANGS
def test_one_card_back_in_reviews_is_no_longer_both(ledger, monkeypatch, lang):
    # the earlier swap undone: its older card is in reviews again
    w = World(monkeypatch, lang)
    _generate(w, lang, crowded=(2, 3))
    anki = _flagged(lang)
    _second(ledger, lang, "[8000]")
    swap.look(Steps(), ledger, lang, anki=anki, files=3)
    with ledger.transaction():
        ledger.conn.execute("UPDATE swaps SET state = ? WHERE new_note = 900", (swap.UNDONE,))
    assert [x.get("both") for x in swap.status_of(ledger.conn, lang)["waits"]] == [None]


@LANGS
def test_it_isnt_worked_again_until_something_moved_then_goes_on_by_itself(ledger, monkeypatch, lang):
    # the picker's asks are counted: none at a look with nothing new, and none of Connect's own passes either
    w = World(monkeypatch, lang)
    table = _generate(w, lang, crowded=(2, 3))
    anki = _flagged(lang)
    asked, choose = [], sentences.choose
    monkeypatch.setattr(sentences, "choose", lambda *a, **k: asked.append(1) or choose(*a, **k))
    swap.look(Steps(), ledger, lang, anki=anki, files=3)
    first, tried = len(asked), _one(ledger)["tried_at"]
    assert 0 < first <= 3, "the line, every line, why"
    os.utime(table, (tried - 60, tried - 60))
    for _ in range(20):
        assert not swap.due(ledger, lang)
        swap.look(Steps(), ledger, lang, anki=anki, files=3)
    assert len(asked) == first and _one(ledger)["tried_at"] == tried, "nothing read, nothing written"
    # a Generate that changed nothing for the word: looked at once, and it waits on
    _generate(w, lang, crowded=(2, 3))
    os.utime(table, (time.time() + 1, time.time() + 1))
    assert swap.due(ledger, lang)
    swap.look(Steps(), ledger, lang, anki=anki, files=3)
    assert _one(ledger)["why"] == sentences.NOT_I1 and len(asked) <= 2 * first
    # the other word of the third line learned since: the next Generate's list says so, and the swap goes on
    _generate(w, lang, crowded=(2,))
    os.utime(table, (time.time() + 2, time.time() + 2))
    assert swap.due(ledger, lang)
    assert swap.look(Steps(), ledger, lang, anki=anki, files=3)["queued"] == 1
    row = _one(ledger)
    assert (row["state"], row["why"], row["item_id"], row["line"]) == (swap.QUEUED, None, 3, LINES[lang][2])


@LANGS
@pytest.mark.parametrize("held", ["crowded", "phrased"])
def test_an_i1_line_behind_many_crowded_ones_is_found_never_waited_for(monkeypatch, lang, held):
    # why: the picker's best eight may all be crowded (a show just watched weighs nearly as much as a new word costs):
    # with only those looked at, the swap would wait for a sentence the library has. A new set phrase is one too
    w = World(monkeypatch, lang)
    old, line = LINES[lang][0], LINES[lang][1]
    many = [old] + [f"{line}{n}" for n in range(11, 23)]
    _generate(w, lang, lines=many, **{"crowded": (), held: range(2, 13)})
    for n in range(2, 13):
        w.place(f"ep{n:02d}", n, ctx=1.0)
    w.place("ep13", 13, ctx=0.0, hear=sentences.SILENT)
    first = [c.others for c in sentences.choose(lang, [WORDS[lang]], never={WORDS[lang]: {old}})[WORDS[lang]]]
    assert first == [1] * sentences.TOP, "the setup: the best eight all hold another new word"
    asked, score = [], SS.choose
    monkeypatch.setattr(SS, "choose", lambda *a, **k: asked.append(k["n"]) or score(*a, **k))
    assert swap.choose_line(lang, WORDS[lang][0], [old], reading=WORDS[lang][1]) == (13, many[12])
    if held == "crowded":
        assert asked == [1, sentences.TOP], "the score told once to leave the crowded lines out, never asked for more"


@LANGS
def test_one_ask_for_an_i1_first_line_and_no_library_search_for_a_word_with_none(monkeypatch, lang):
    # why: the second look reads only the table's lines: a waiting word never has the library's files searched for it
    w = World(monkeypatch, lang)
    _generate(w, lang, crowded=(3,))
    asked, choose = [], sentences.choose
    monkeypatch.setattr(sentences, "choose", lambda *a, **k: asked.append(k["top"]) or choose(*a, **k))
    monkeypatch.setattr(sentences, "_listed", lambda language: pytest.fail("the table knows the word"))
    old = [LINES[lang][0]]
    assert swap.choose_line(lang, WORDS[lang][0], old, reading=WORDS[lang][1]) == (2, LINES[lang][1])
    assert asked == [1]
    _generate(w, lang, crowded=(2, 3))
    assert swap.choose_line(lang, WORDS[lang][0], old, reading=WORDS[lang][1]) is None
    assert asked == [1, 1, sentences.TOP]


@LANGS
def test_a_line_whose_video_is_gone_is_still_said_as_that_not_as_crowded(ledger, monkeypatch, lang):
    # why: the reason is the one the learner can act on: no line here could be cut, whatever it holds
    w = World(monkeypatch, lang)
    _generate(w, lang, crowded=(2, 3))
    anki = _flagged(lang)

    class Gone(Steps):
        def video(self, lang_, job):
            return None
    swap.look(Gone(), ledger, lang, anki=anki, files=3)
    assert _one(ledger)["why"] == sentences.NO_VIDEO


@LANGS
def test_an_i1_line_another_card_holds_is_never_called_crowded(monkeypatch, lang):
    # why: one card a line: the word's only other line is taken, with no other new word in it
    w = World(monkeypatch, lang)
    _generate(w, lang, crowded=(), lines=LINES[lang][:2])
    old, taken = LINES[lang][:2]
    assert swap._chosen(lang, {WORDS[lang]}, [old], None, set(), None, used={sentences.norm_line(taken)}) is None
    assert sentences.why_none(lang, WORDS[lang], [old], reach=lambda item: True) != sentences.NOT_I1


@LANGS
@pytest.mark.parametrize("state, by", [(swap.ASKED, swap.BY_SWAP), (swap.ASKED, swap.BY_BAD_CARD),
                                       (swap.WAITS, swap.BY_SWAP)])
def test_one_asked_or_waiting_from_before_the_update_waits_for_an_i1_line_too(ledger, monkeypatch, lang, state, by):
    w = World(monkeypatch, lang)
    _generate(w, lang, crowded=(2, 3))
    _lists(lang)
    anki = _card(lang)
    got = swap.make_card(lang, *WORDS[lang], old_note=900, by=by, ledger=ledger, wake=False)
    if state == swap.WAITS:                         # (waiting on a video, found since)
        swap._set(ledger, got["id"], state=state, why=sentences.NO_VIDEO, tried_at=1.0, tried_files=3)
    assert swap.due(ledger, lang)
    swap.look(Steps(), ledger, lang, anki=anki, files=3)
    assert (_one(ledger)["state"], _one(ledger)["why"]) == (swap.WAITS, sentences.NOT_I1)


@LANGS
@pytest.mark.parametrize("by", [swap.BY_JOURNEY, swap.BY_ADD_NOW])
def test_a_line_the_learner_clicked_is_made_whatever_it_holds(ledger, monkeypatch, lang, by):
    w = World(monkeypatch, lang)
    _generate(w, lang, crowded=(2, 3))
    _lists(lang)
    monkeypatch.setattr(swap, "_resolve_line_id", lambda *a, **k: (3, LINES[lang][2]))
    monkeypatch.setattr(swap, "choose_line", lambda *a, **k: pytest.fail("the learner clicked a line"))
    anki = _card(lang)
    swap.make_card(lang, *WORDS[lang], old_note=900 if by == swap.BY_JOURNEY else None, line_id="3:1000", by=by,
                   ledger=ledger, wake=False)
    swap.look(Steps(), ledger, lang, anki=anki, files=3)
    row = _one(ledger)
    assert (row["state"], row["item_id"], row["line"]) == (swap.QUEUED, 3, LINES[lang][2])


def test_a_swaps_reason_speaks_of_its_other_lines_and_connects_of_them_all():
    # a word with no card: none of its lines is easy (`LEFT_NOT_I1`); one with a card: its card's own may be
    assert (OTHERS, BOTH) == ("no other easy sentence yet: each of its other lines holds another new word",
                              "no other easy sentence yet, and both its cards are suspended")
    assert L.LEFT_NOT_I1 == "no easy sentence yet: each of its lines holds another new word"
