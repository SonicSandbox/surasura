"""The note type check reads only Anki's own "no such note type" as one missing (2026-12-04: Mine again on 15 episodes).

Connect asks Anki for the note type's fields at each run's first pick (`verbs._check_note_type`). Any AnkiError was
read as the note type missing, so an Anki busy with the last episode's cards (a timeout, or its collection busy)
stopped the next episodes with *Anki has no note type "Kiku"* while Kiku was there, each waiting for a new ask. Now:
Anki's own refusal is a missing note type, as before; busy, timed out or not answering is a check left to Anki
Miner's own `check` (as when the probe finds Anki closed); busy is asked again for a while first (`patient`).
"""
import pytest

from app import anki_connect
from app.cli import verbs
from app.cli.contract import CliError
from app.connect import fields

KIKU = ["Expression", "Sentence", "SentenceAudio", "Picture"]
MAPPING = fields.Mapping(deck="Mining", note_type="Kiku", fields={}, word="Expression", sentence="Sentence",
                         source=None, frequency_sort=None)


@pytest.fixture
def anki(monkeypatch):
    """Anki up (the probe answers); `anki["answer"]` what modelFieldNames does: a list, or an AnkiError raised."""
    state = {"answer": KIKU, "asked": 0}
    monkeypatch.delenv("SURASURA_NO_ANKI_SYNC", raising=False)
    monkeypatch.setattr(anki_connect, "probe", lambda *a, **k: {"ok": True})
    monkeypatch.setattr(anki_connect, "BUSY_POLL_S", 0.0)

    def invoke(action, url, timeout=30, **params):
        assert action == "modelFieldNames" and params == {"modelName": "Kiku"}
        state["asked"] += 1
        answer = state["answer"](state["asked"]) if callable(state["answer"]) else state["answer"]
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(anki_connect, "invoke", invoke)
    return state


def _timed_out():
    e = anki_connect.AnkiError("Could not reach Anki (timed out). Is Anki running?", kind="offline")
    e.timed_out = True
    return e


def test_a_note_type_anki_has_passes(anki):
    assert verbs._check_note_type({}, MAPPING).note_type == "Kiku"


def test_anki_saying_there_is_no_such_note_type_still_needs_you(anki):
    anki["answer"] = anki_connect.refusal("modelFieldNames", "model was not found: Kiku")
    with pytest.raises(CliError) as e:
        verbs._check_note_type({}, MAPPING)
    assert 'no note type "Kiku"' in str(e.value)


@pytest.mark.parametrize("error", [_timed_out, lambda: anki_connect.AnkiError("closed", kind="offline"),
                                   lambda: anki_connect.AnkiError("odd reply", kind="protocol")])
def test_anki_not_answering_is_never_a_missing_note_type(anki, error):
    anki["answer"] = error()
    assert verbs._check_note_type({}, MAPPING) is MAPPING      # left to Anki Miner's own check, as Anki closed is


def test_anki_busy_is_asked_again(anki):
    busy = anki_connect.refusal("modelFieldNames", "a collection operation is active")
    assert busy.busy
    anki["answer"] = lambda n: busy if n == 1 else KIKU
    assert verbs._check_note_type({}, MAPPING).note_type == "Kiku"
    assert anki["asked"] == 2


def test_anki_busy_all_along_is_never_a_missing_note_type(anki, monkeypatch):
    monkeypatch.setattr(anki_connect, "BUSY_WAIT_S", 0.0)
    anki["answer"] = anki_connect.refusal("modelFieldNames", "a collection operation is active")
    assert verbs._check_note_type({}, MAPPING) is MAPPING
