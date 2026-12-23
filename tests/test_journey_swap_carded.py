"""OPEN 67 a (Sonic 2026-12-19; RR-1219 § 1): a word whose card a swap rewrote in place counts as carded on the journey.

A ⇄ Swap flag on a studied card turns its word *Still learning* (`review_loop`, `word_marks`), and an in-place swap keeps
the old note — a studied card, so in no backlog (`anki_sync.backlog_query`: `is:new`). The journey's "has a card" bit
read only the backlog, so the word showed as new with no card. Swap's own record (`swap.in_place_words`: its MADE
in-place rows) is now read beside the backlog (`journey_render.build`'s `swapped`).

What a wrong answer costs a learner: a word on a card in reviews that the journey offers to *Add now* — a second card for
it. Real lines from the bundled samples (placed_episode.srt, night_market.srt), Japanese and Chinese; the ledger is real.
"""
import gzip
import json
import os

import pytest

from app import journey_render as jr
from app.connect import ledger as ledger_mod, swap

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RES = os.path.join(REPO, "tests", "Test Resources")
SAMPLE = {"ja": "placed_episode.srt", "zh": "night_market.srt"}
WORD = {"ja": ("授業", "ジュギョウ"), "zh": ("夜市", "")}
OTHER = {"ja": ("文化祭", "ブンカサイ"), "zh": ("频道", "")}


class _NoPitch:
    def of(self, word, reading="", pinyin=""):
        return None


def _lines(language):
    with open(os.path.join(RES, language, SAMPLE[language]), encoding="utf-8-sig") as f:
        return [l for l in f.read().splitlines() if l.strip() and not l[0].isdigit() and "-->" not in l]


def _row(word, reading, lines):
    row = {"Sequence": 1, "Source File": "ep01.srt", "Word": word, "Orth": word, "Forms": word, "Reading": reading,
           "Kana": "", "Occurrences (Global)": 6.0, "Occurrences (File)": 2.0, "Count (High)": 3.0,
           "Count (Low)": 1.0, "Modality": "", "Score": 40.0}
    for n, text in enumerate(lines, 1):
        row[f"Context {n}"], row[f"Src {n}"] = text, "Show/ep01.srt"
    return row


def _words(out):
    return {w[0]: w for chunk in out.chunks for w in json.loads(gzip.decompress(chunk).decode("utf-8"))["w"]}


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    path = str(tmp_path / "connect" / "ledger.sqlite")
    monkeypatch.setattr(ledger_mod, "path", lambda: path)
    book = ledger_mod.Ledger(path)
    try:
        yield book
    finally:
        book.close()


def _swapped(ledger, language, word, reading, kind, state, by=swap.BY_SWAP):
    """A swap of `word`'s studied card (note 1_700_000_000_000: an old note, made before the flag's mark), asked `by`,
    then set to `kind` and `state` as Swap's own look does when it writes it."""
    got = swap.make_card(language, word, reading, old_note=1_700_000_000_000, old_card=1_700_000_000_001, by=by,
                         ledger=ledger, wake=False)
    with ledger.transaction():
        ledger.conn.execute("UPDATE swaps SET kind = ?, state = ? WHERE id = ?", (kind, state, got["id"]))
    return got["id"]


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_word_whose_studied_card_was_swapped_in_place_has_a_card_on_the_journey(ledger, language):
    (word, reading), (other, oreading) = WORD[language], OTHER[language]
    _swapped(ledger, language, word, reading, swap.IN_PLACE, swap.MADE)
    swapped = swap.in_place_words(language)
    assert swapped == {(word, reading)}
    lines = _lines(language)
    rows = [_row(word, reading, lines[:3]), _row(other, oreading, lines[3:6])]
    stats = [{"File": "ep01.srt", "Total Words": 400, "Known Count": 360}]
    # no backlog at all (the card is studied): before, both words read "no card"
    words = _words(jr.build(language, rows, stats, settings={}, pitch=_NoPitch(), swapped=swapped))
    assert words[word][6] & 8, "the in-place swap's card is a card"
    assert not words[other][6] & 8, "a word no swap touched keeps its own answer"
    # with a backlog beside it (another word's new card): both read, neither in the way of the other
    words = _words(jr.build(language, rows, stats, settings={}, backlog={other}, pitch=_NoPitch(), swapped=swapped))
    assert words[word][6] & 8 and words[other][6] & 8


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_only_a_made_in_place_swap_counts_and_no_ledger_reads_none(ledger, language, tmp_path):
    (word, reading), (other, oreading) = WORD[language], OTHER[language]
    _swapped(ledger, language, word, reading, swap.IN_PLACE, swap.UNDONE)      # undone: the card is as it was
    _swapped(ledger, language, other, oreading, swap.NEW_CARD, swap.MADE)     # a new card: in the backlog already
    assert swap.in_place_words(language) == set()
    _swapped(ledger, language, other, oreading, swap.IN_PLACE, swap.QUEUED)   # asked, not written yet
    assert swap.in_place_words(language) == set()
    assert swap.in_place_words("zh" if language == "ja" else "ja") == set(), "another language's swaps are its own"
    assert swap.in_place_words(language, db_path=str(tmp_path / "none.sqlite")) == set()
