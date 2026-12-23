"""66 a (Sonic 12-19, OPEN 66): the card Anki Miner makes — the audio card or the sentence card — chosen on Settings ›
Card (`app/services/anki_miner_setup.py` `card_type` / `set_card_type`).

It is Anki Miner's profile's `card_type`, read from and written into the profile Connect mines with, through the same
`settings-import` *Finish its setup* uses (`_import`): never Anki Miner's window's own profile, never a second writer.

What a wrong answer would cost: the settings Anki Miner's window uses rewritten behind the learner's back; a tile lit
for a card type the profile doesn't make; a learner told it changed when Anki Miner refused or was busy; a key left on
disk by the read (the export may hold one); a file in *Finish its setup*'s folder that reads as a setup running.

No real Anki Miner is run: its API calls are stand-ins. The profile is the kind a learner has: Lapis or Kiku, their
`IsAudioCard` / `IsSentenceCard` marks, a 日本語 deck.
"""
import os

import pytest

from app.connect import anki_miner
from app.services import anki_miner_setup as M

MINER = "C:\\Users\\learner\\AppData\\Local\\Programs\\AnkiMiner\\AnkiMiner.exe"
# Lapis' and Kiku's card-type marks, as Anki Miner's profile names them (`card_type_marker_fields`)
BOTH_MARKS = {"audio": "IsAudioCard", "sentence": "IsSentenceCard"}
PROFILE = {"anki_deck_name": "日本語::Mining", "anki_note_type": "Kiku", "card_type": "audio",
           "card_type_marker_fields": BOTH_MARKS}


@pytest.fixture
def miner(monkeypatch, tmp_path):
    """Anki Miner as its API answers: its profiles (the window's active), the export, every import recorded."""
    state = {"profiles": [{"id": "default", "name": "Default", "active": True},
                          {"id": "surasura-1", "name": "Surasura", "active": False}],
             "settings": dict(PROFILE), "imports": [], "exports": [], "busy": False, "import_raises": None,
             "export_raises": None, "found": MINER}

    def settings_export(path, language, out, profile=None, timeout=None, *, no_keys=False):
        if state["export_raises"] is not None:
            raise state["export_raises"]
        with open(out, "w", encoding="utf-8") as f:        # Anki Miner writes the file itself (it may hold a key)
            f.write("{}")
        state["exports"].append({"language": language, "profile": profile, "out": out, "no_keys": no_keys})
        return {"configured": True, "settings": dict(state["settings"])}

    def settings_import(path, language, values, folder, name=None, profile=None):
        assert os.path.isdir(folder)
        if state["import_raises"] is not None:
            raise state["import_raises"]
        state["imports"].append({"language": language, "values": values, "name": name, "profile": profile,
                                 "folder": folder})
        return {"profile": profile or "surasura-2", "created": bool(name), "invalid_fields": []}
    monkeypatch.setattr(anki_miner, "find", lambda settings: state["found"])
    monkeypatch.setattr(anki_miner, "stamp", lambda path: None)
    monkeypatch.setattr(anki_miner, "version", lambda path: {"app": "3.13.0", "features": [
        "named-words-whitelisted", "settings-import", "settings-export-no-keys"]})
    monkeypatch.setattr(anki_miner, "profiles", lambda path: [dict(p) for p in state["profiles"]])
    monkeypatch.setattr(anki_miner, "settings_export", settings_export)
    monkeypatch.setattr(anki_miner, "settings_import", settings_import)
    monkeypatch.setattr(M, "_busy", lambda: state["busy"])
    # CARD-BUILD: Anki's answer for the note type's fields (a profile with no type asks: `_makes_default`)
    state["note_fields"], state["asked"] = ["Expression", "Sentence", "SentenceAudio", "IsSentenceCard",
                                            "IsAudioCard"], []

    def invoke(action, url, timeout=30, **params):
        state["asked"].append((action, params))
        if isinstance(state["note_fields"], Exception):
            raise state["note_fields"]
        return state["note_fields"]
    from app import anki_connect
    monkeypatch.delenv("SURASURA_NO_ANKI_SYNC", raising=False)
    monkeypatch.setattr(anki_connect, "invoke", invoke)
    from app import path_utils, settings_manager
    monkeypatch.setattr(path_utils, "get_local_data_path", lambda: str(tmp_path / "local"))
    state["saved"] = []         # never the real settings.json
    monkeypatch.setattr(settings_manager, "save_keys", lambda changes, **kw: state["saved"].append(changes))
    state["staging"] = str(tmp_path / "local" / M.SETUP_STAGING)
    yield state


# --- the read ------------------------------------------------------------------------------------------------- #
def test_the_card_type_is_read_from_the_profile_connect_mines_with_and_its_export_removed(miner):
    """Connect's "Surasura" profile (not the window's): the audio card, both marks named; the export file, which
    may hold a key, is gone once read, and the no-keys export is asked where Anki Miner offers it."""
    assert M.card_type({}, "ja") == {"type": "audio", "both": True}
    [read] = miner["exports"]
    assert (read["language"], read["profile"], read["no_keys"]) == ("ja", "surasura-1", True)
    assert not os.path.exists(read["out"])
    assert not os.path.exists(miner["staging"]), "never in Finish its setup's folder (it would read as a setup)"


@pytest.mark.parametrize("marks, card_type, want", [
    ({"sentence": "IsSentenceCard"}, "sentence", {"type": "sentence", "both": False}),   # no audio mark: no choice
    ({"audio": "IsAudioCard", "sentence": " "}, "audio", {"type": "audio", "both": False}),
    (None, "", {"type": "", "both": False, "default": False}),                          # a Basic note type
    (BOTH_MARKS, "", {"type": "", "both": True, "default": True}),  # Kiku, its type cleared: Surasura's audio card
])
def test_both_marks_are_needed_for_the_choice_and_an_empty_type_reads_as_none(miner, marks, card_type, want):
    miner["settings"] = dict(PROFILE, card_type=card_type, card_type_marker_fields=marks)
    assert M.card_type({}, "ja") == want


@pytest.mark.parametrize("note_fields, roles, want", [
    (["Expression", "IsSentenceCard", "IsAudioCard"], None, True),           # Kiku: the run makes the audio card
    (["word", "sentence", "sentenceCard", "audioCard"], None, False),        # Senren under Anki Miner's default map
    (["Expression", "Sentence"], None, False),                               # the learner's own: no marks at all
    (None, None, True),                                                      # Anki closed: the run asks again
    (["Expression", "IsAudioCard"], {"word": "Expression", "audio": "IsAudioCard"}, False),  # a mapped field
])
def test_no_type_is_the_audio_card_only_where_a_run_can_make_it(miner, note_fields, roles, want):
    """Review (CARD-BUILD s2): Anki Miner's default mark map names `IsAudioCard` / `IsSentenceCard` for any note type
    (3.14.0 `config.py`), so "both" holds for nearly every profile; whether a run makes the audio card is the note
    type's (`fields.with_note_fields`). The read asks Anki once, as the run does, and says so in "default" — so
    *front* never lights a card no run will make. A profile with a type of its own never asks."""
    from app import anki_connect
    miner["settings"] = dict(PROFILE, card_type="", card_type_marker_fields=dict(
        BOTH_MARKS, word_and_sentence="IsWordAndSentenceCard", click="IsClickCard"))
    if roles is not None:
        miner["settings"]["anki_fields"] = roles
    miner["note_fields"] = note_fields if note_fields is not None else anki_connect.AnkiError(
        "Could not reach Anki.", kind="offline")
    assert M.card_type({}, "ja") == {"type": "", "both": True, "default": want}
    assert all(params == {"modelName": "Kiku"} for _action, params in miner["asked"])
    miner["settings"] = dict(PROFILE)
    miner["asked"].clear()
    assert M.card_type({}, "ja") == {"type": "audio", "both": True} and miner["asked"] == []


def test_no_anki_miner_or_a_failed_read_is_no_answer_never_a_crash(miner):
    miner["found"] = None
    assert M.card_type({}, "ja") is None
    miner["found"] = MINER
    miner["export_raises"] = anki_miner.AnkiMinerError("busy", "Anki Miner is open.")
    assert M.card_type({}, "zh") is None
    miner["export_raises"] = None
    miner["profiles"] = [{"id": "default", "name": "Default", "active": True}]
    assert M.card_type({"connect_anki_miner_profile": "Mining"}, "ja") is None, "a named profile it lacks: needs-you"


# --- the write ------------------------------------------------------------------------------------------------ #
def test_a_press_writes_only_the_card_type_into_connects_own_profile(miner):
    assert M.set_card_type({}, "ja", "sentence") == (M.CARD_SET, None)
    [wrote] = miner["imports"]
    assert (wrote["values"], wrote["profile"], wrote["name"], wrote["language"]) == (
        {"card_type": "sentence"}, "surasura-1", None, "ja")
    assert miner["saved"] == [] and not os.path.exists(miner["staging"])


def test_the_window_profile_is_never_written_surasura_makes_its_own_and_mines_with_it(miner):
    """Connect mines with the profile Anki Miner's window uses (no "Surasura" profile, Z-1): its settings-import
    would be refused, so the card type goes into Surasura's own copy, saved as the one Connect mines with — said."""
    miner["profiles"] = [{"id": "default", "name": "Default", "active": True}]
    result, said = M.set_card_type({}, "ja", "audio")
    assert result == M.CARD_SET and "“Surasura”" in said
    [wrote] = miner["imports"]
    assert (wrote["values"], wrote["profile"], wrote["name"]) == ({"card_type": "audio"}, None, "Surasura")
    assert miner["saved"] == [], "its name is the setting's default: nothing to save"
    saved = []
    miner["imports"].clear()
    result, said = M.set_card_type({"connect_anki_miner_profile": "Default"}, "ja", "audio", save=saved.append)
    assert result == M.CARD_SET and miner["imports"][0]["name"] == "Surasura"
    assert saved == [{"connect_anki_miner_profile": "Surasura"}]


def test_busy_or_refused_is_said_and_nothing_is_called_set(miner):
    miner["busy"] = True
    assert M.set_card_type({}, "ja", "audio") == (M.BUSY, None) and miner["imports"] == []
    miner["busy"] = False
    miner["import_raises"] = anki_miner.AnkiMinerError("busy", "Anki Miner is open: close it.")
    assert M.set_card_type({}, "ja", "audio") == (M.BUSY, None)
    miner["import_raises"] = anki_miner.AnkiMinerError("refused", "Anki Miner didn't take the card type from Surasura.")
    assert M.set_card_type({}, "ja", "audio") == (M.SETUP_FAILED, "Anki Miner didn't take the card type from Surasura.")
    miner["import_raises"] = None
    miner["found"] = None
    assert M.set_card_type({}, "ja", "audio") == (M.MISSING, None)


def test_a_setup_running_holds_the_press_and_only_the_two_card_types_are_taken(miner):
    assert M._ONE_INSTALL.acquire(blocking=False)
    try:
        assert M.set_card_type({}, "ja", "audio") == (M.BUSY, None) and miner["imports"] == []
    finally:
        M._ONE_INSTALL.release()
    with pytest.raises(ValueError):
        M.set_card_type({}, "ja", "vocab")
    assert M.card_types() == ("audio", "sentence")
