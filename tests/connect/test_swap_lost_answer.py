"""A ⇄'s new card was added and its answer lost: Anki closed at that very moment.

What a wrong answer would cost: the batch counted as never sent, so the swap could be dropped or given another line with
a card in Anki nobody knows of. It is in doubt instead, and looked for by its job's tag before it is sent again.

The runner's real loop and the swap's real step (`runner.Steps.swap_new_card`) over real Japanese and Chinese lines.
"""
import pytest

from app import anki_connect
from app.connect import runner, swap
from tests.connect.test_am_fix_swap_duplicate import Anki, _simple_swap, _steps, _words
from tests.connect.test_full_swap import MAPPING, _card, _rendered
from tests.connect.test_kantan_sl_swap import ledger  # noqa: F401
from tests.connect.test_swap_new_card_retry import _LoopSteps, _mining


class _Closing(_LoopSteps):
    """Anki, open until the card's answer is lost (`gone`)."""
    gone = False

    def blocked(self, lang):
        return runner.ANKI_CLOSED if self.gone else None

    session_blocked = blocked

    def by_tag(self, lang, job, picked, words):
        if self.gone:
            raise runner.Wait(runner.ANKI_CLOSED)
        self.log.append(("by_tag", job["item_id"]))
        new = [n for n in self.real_anki.notes_ if n != 900]
        return [dict(runner._unsure(w), **({"outcome": "made", "note_id": new[0]} if new else {})) for w in words]


def _look(steps, ledger, lang):  # noqa: F811
    runner.run({}, [lang], steps=steps, ledger=ledger, sleep=lambda s: None, looks=1)


@pytest.mark.parametrize("landed", [True, False])
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_swaps_card_whose_answer_was_lost_is_in_doubt_and_made_once(ledger, tmp_path, monkeypatch, lang,  # noqa: F811
                                                                      landed):
    anki = _card(Anki(), lang)
    row = _simple_swap(ledger, lang, anki, monkeypatch)
    steps = _Closing(str(tmp_path / "loop"), _steps(tmp_path, monkeypatch, anki, _rendered(tmp_path, lang)),
                     _words(lang)[0]["word"])
    steps.real_anki = anki
    _mining(ledger, lang, row, steps)
    real = anki.add_note

    def lost(note):
        if landed:
            real(note)
        steps.gone = True
        raise anki_connect.AnkiError("Could not reach Anki.", kind="offline")
    anki.add_note = lost
    _look(steps, ledger, lang)
    assert ledger.batches(row["job_id"])[-1]["state"] == "uncertain", "never *refused*: it may be in Anki"
    anki.add_note, steps.gone = real, False
    _look(steps, ledger, lang)
    now = swap._rows(ledger, "id = ?", (row["id"],))[0]
    assert (now["state"], [n for n in anki.notes_ if n != 900]) == (swap.MADE, [now["new_note"]]), "one card"
    assert any(e[0] == "by_tag" for e in steps.log), "looked for before it was sent again"


def test_anki_closed_before_the_card_was_sent_is_no_doubt(tmp_path):
    # its clip couldn't be stored: nothing was sent, so nothing is to be looked for
    anki = _card(Anki(), "ja")

    def closed(*_a):
        raise anki_connect.AnkiError("Could not reach Anki.", kind="offline")
    anki.store = closed
    with pytest.raises(anki_connect.AnkiError) as e:
        swap.add_new_card(anki, anki.notes([900])[0], _rendered(tmp_path, "ja"), MAPPING, ())
    assert not getattr(e.value, "maybe_added", False)
