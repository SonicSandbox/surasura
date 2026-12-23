"""CARD-BUILD (Sonic 2026-12-19, CARD-PICK 2: "audio is the default … but yielding to the setting in anki miner"):
wherever the profile Connect mines with holds no card type, a Connect run makes the audio card; a type set in Anki
Miner's profile always wins and is never written over.

Anki Miner starts every profile on no card type: 3.14.0 `config/config.py` (`card_type: Literal["", …] = ""`, "feature
off (default)"), its setup wizard keeping it (`gui/widgets/dialogs/setup_wizard/pages.py`), its window's first item
*None (disabled)*. So "" is the one state Surasura fills: in the run's own `config` (that run only, as BOOK-CARD's
sentence card is), never in the profile — and only once Anki's note type is known to hold the audio card's mark field
(Anki Miner refuses a run whose mark field is missing).

What a wrong answer would cost: a learner's own sentence (or Click, Word + Sentence) card turned into an audio card
behind their back; Anki Miner's profile written over (every later mine, and Anki Miner's own window, changed); a run
refused whole for a mark field the note type lacks (no card at all); a book's card marked audio with nothing to play.

Real data: the suite's episodes and texts (`ja/library_episode.ass`, `zh/night_market.srt`, `ja/context_test.txt`,
`zh/chinese_text_1.txt`), picked by Connect's own pick; Anki Miner is the suite's fake (`fake_anki_miner.py`).
"""
import json
import os

import pytest

from app import anki_connect, path_utils
from app.cli import verbs
from app.connect import anki_miner, fields, runfile
from app.services import anki_miner_setup
from tests.connect.test_book_card import APP, EPISODE, JPMN_MARKS, SENREN_MARKS, TEXT, _export, _words

# The note types' fields as Anki answers `modelFieldNames` (Lapis; Senren's own marks; one of the learner's own with
# no card-type marks at all)
LAPIS = ["Expression", "ExpressionFurigana", "ExpressionReading", "ExpressionAudio", "SelectionText", "MainDefinition",
         "Sentence", "SentenceFurigana", "SentenceAudio", "Picture", "Glossary", "Hint", "IsWordAndSentenceCard",
         "IsClickCard", "IsSentenceCard", "IsAudioCard", "PitchPosition", "Frequency", "MiscInfo"]
SENREN = ["word", "sentence", "sentenceAudio", "picture", "definition", "miscInfo", "sentenceCard", "audioCard"]
OWN = ["Expression", "Sentence", "SentenceAudio", "Picture", "MainDefinition", "MiscInfo"]


def _mapping(lang, card_type="", marks=JPMN_MARKS, note_fields=LAPIS):
    """The run's mapping as `verbs._check_note_type` hands it on: the export read, then Anki's note type's fields."""
    return fields.with_note_fields(fields.from_export(_export(lang, card_type, marks)), note_fields)


def _mine(fake_miner, tmp_path, lang, mapping, book=False):
    """One `mine_batch` (a video's episode, or a book's reading file: no sound) -> the run file's `config`."""
    fake_miner.plan(app=APP[lang], features=["word-from-line", "reading", "audio-episodes"])
    if book:
        words, video, subtitle, reading = _words(lang, TEXT[lang], True), None, None, TEXT[lang]
    else:
        video = tmp_path / "episode.mkv"
        video.write_bytes(b"\x1aE\xdf\xa3")         # the fake never opens it
        words, video, subtitle, reading = _words(lang, EPISODE[lang], False), str(video), EPISODE[lang], None
    anki_miner.mine_batch(fake_miner.path, lang, "job-1", video, subtitle, words, mapping, "Surasura",
                          str(tmp_path / "runs" / "job-1"), "http://127.0.0.1:9", reading=reading)
    return fake_miner.run_files()[-1]["config"]


# --------------------------------------------------------------------------- #
# No type set: the audio card, this run only
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_no_card_type_in_the_profile_makes_the_audio_card_for_this_run_only(fake_miner, tmp_path, lang):
    """Anki Miner's own start (""): a video's run sends `card_type` "audio" — the profile's mark map finds the field
    (Lapis `IsAudioCard`); nothing is written to the profile (no `settings-import`) or to settings.json."""
    settings = path_utils.get_settings_path()
    os.makedirs(os.path.dirname(settings), exist_ok=True)
    with open(settings, "w", encoding="utf-8") as f:
        json.dump({"language": lang, "connect_anki_miner_profile": "Surasura"}, f, ensure_ascii=False)
    before = open(settings, "rb").read()
    mapping = _mapping(lang)
    assert (mapping.card_type, mapping.sound_mark, mapping.quiet_mark) == ("audio", "IsAudioCard", "IsSentenceCard")
    config = _mine(fake_miner, tmp_path, lang, mapping)
    assert config["card_type"] == fields.DEFAULT_CARD == "audio"
    assert "card_type_marker_fields" not in config                    # the profile's own map: none sent
    assert "settings-import" not in fake_miner.commands()
    assert open(settings, "rb").read() == before


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_book_with_no_sound_under_the_default_is_the_sentence_card_as_under_a_chosen_audio_card(fake_miner,
                                                                                                tmp_path, lang):
    """BOOK-CARD holds for the default as for a chosen audio card: a mine with no sound makes the sentence card (Card
    sound makes it the audio card once it has sound: its two marks are there, `fields.marks`)."""
    mapping = _mapping(lang)
    assert _mine(fake_miner, tmp_path, lang, mapping, book=True)["card_type"] == "sentence"
    assert fields.marks(mapping) == ("IsSentenceCard", "IsAudioCard")


def test_senrens_own_marks_take_the_default_too():
    """Senren names its marks its own way (`audioCard`): the default finds them in the profile's map."""
    mapping = _mapping("ja", marks=SENREN_MARKS, note_fields=SENREN)
    assert (mapping.card_type, mapping.sound_mark, mapping.quiet_mark) == ("audio", "audioCard", "sentenceCard")
    assert runfile.config(mapping, "3.11.0")["card_type"] == "audio"


# --------------------------------------------------------------------------- #
# A type set in Anki Miner wins
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
@pytest.mark.parametrize("card_type", ["audio", "sentence", "click", "word_and_sentence"])
def test_a_card_type_set_in_anki_miner_always_wins_and_is_never_sent_over(fake_miner, tmp_path, lang, card_type):
    """Any type the profile holds is the learner's: the run sends none of its own (a video's mine), so Anki Miner
    makes the profile's card — the default never applies, and the profile is never written."""
    mapping = _mapping(lang, card_type)
    assert mapping.default_marks is None and mapping.card_type is None
    config = _mine(fake_miner, tmp_path, lang, mapping)
    assert "card_type" not in config
    assert "settings-import" not in fake_miner.commands()


# --------------------------------------------------------------------------- #
# Where the audio card can't be made: nothing sent, the run never refused
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_note_type_lacking_the_audio_cards_field_gets_no_default(fake_miner, tmp_path, lang):
    """The learner's own note type with no `IsAudioCard` (the mark map still names it: Anki Miner's defaults name all
    four): no card type is sent — Anki Miner would refuse the whole run for the missing field."""
    mapping = _mapping(lang, note_fields=OWN)
    assert mapping.card_type is None and mapping.quiet_mark is None and mapping.sound_mark is None
    assert "card_type" not in _mine(fake_miner, tmp_path, lang, mapping)


@pytest.mark.parametrize("marks", [None, {"sentence": "IsSentenceCard"}, dict(JPMN_MARKS, audio=""),
                                   dict(JPMN_MARKS, audio="   "), dict(JPMN_MARKS, audio="Sentence")])
def test_no_audio_cards_mark_to_write_is_no_default(marks):
    """No mark map, no audio card in it, a blank one, or one the mapping already fills (`Sentence`: written twice is
    refused): no default."""
    mapping = _mapping("ja", marks=marks)
    assert mapping.card_type is None and mapping.default_marks is None
    assert "card_type" not in runfile.config(mapping, "3.11.0")


def test_a_note_type_not_read_gets_no_default_until_anki_answers():
    """`with_note_fields` with no answer from Anki (None) keeps the profile's own (nothing sent); the export alone never
    makes the audio card."""
    export = fields.from_export(_export("ja", ""))
    assert export.default_marks == ("IsAudioCard", "IsSentenceCard") and export.card_type is None
    assert fields.with_note_fields(export, None) is export
    assert "card_type" not in runfile.config(export, "3.11.0")


# --------------------------------------------------------------------------- #
# The note type's check: Anki busy keeps what it answered last
# --------------------------------------------------------------------------- #
@pytest.fixture
def anki(monkeypatch):
    """Anki up (the probe answers); `anki["answer"]`: modelFieldNames' list, or an AnkiError raised."""
    state = {"answer": LAPIS, "up": True}
    monkeypatch.delenv("SURASURA_NO_ANKI_SYNC", raising=False)
    monkeypatch.setattr(verbs, "_NOTE_FIELDS", {})
    monkeypatch.setattr(anki_connect, "probe", lambda *a, **k: {"ok": state["up"]})
    monkeypatch.setattr(anki_connect, "BUSY_POLL_S", 0.0)

    def invoke(action, url, timeout=30, **params):
        assert action == "modelFieldNames"
        if isinstance(state["answer"], Exception):
            raise state["answer"]
        return state["answer"]
    monkeypatch.setattr(anki_connect, "invoke", invoke)
    return state


def test_a_busy_or_closed_anki_keeps_the_card_type_its_last_answer_gave(anki):
    """Mine again's next episodes while Anki is busy with the last one's cards (2026-12-04): the note type's fields as
    Anki last answered them keep the audio card — never a word card in the middle of a run."""
    raw = fields.from_export(_export("ja", ""))
    assert verbs._check_note_type({}, raw).card_type == "audio"
    anki["answer"] = anki_connect.AnkiError("Could not reach Anki (timed out).", kind="offline")
    assert verbs._check_note_type({}, raw).card_type == "audio"
    anki["up"] = False
    assert verbs._check_note_type({}, raw).card_type == "audio"


def test_a_busy_anki_never_answered_gives_no_default(anki):
    anki["answer"] = anki_connect.AnkiError("Could not reach Anki (timed out).", kind="offline")
    raw = fields.from_export(_export("ja", ""))
    assert verbs._check_note_type({}, raw) is raw and raw.card_type is None


@pytest.mark.parametrize("lang", ["ja", "zh"])
def test_a_check_anki_answers_drops_its_older_answer_so_a_busy_anki_after_a_failed_one_gives_no_default(anki, lang):
    """Review (CARD-BUILD s2): the learner reworks the note type — its word field and the audio card's mark gone —
    and Anki says so (the check stops the run: needs you); Anki busy at the next run must not fall back on the
    answer from before the change, which would ask Anki Miner for a mark field the note type no longer has."""
    raw = fields.from_export(_export(lang, ""))
    assert verbs._check_note_type({}, raw).card_type == "audio"
    anki["answer"] = [f for f in LAPIS if f not in ("Expression", "IsAudioCard")]
    with pytest.raises(verbs.CliError):
        verbs._check_note_type({}, raw)
    anki["answer"] = anki_connect.AnkiError("Could not reach Anki (timed out).", kind="offline")
    assert verbs._check_note_type({}, raw).card_type is None
    anki["up"] = False
    assert verbs._check_note_type({}, raw).card_type is None


# --------------------------------------------------------------------------- #
# Settings › Card shows the same default
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind, shown", [("", "audio"), ("audio", "audio"), ("sentence", "sentence"),
                                         ("click", "click"), ("word_and_sentence", "word_and_sentence")])
def test_settings_lights_the_default_only_where_no_type_is_set(kind, shown):
    assert anki_miner_setup.shown_type(kind) == shown


@pytest.mark.parametrize("kind, shown", [("", ""), ("audio", "audio"), ("sentence", "sentence")])
def test_settings_lights_no_default_where_a_run_cant_make_it(kind, shown):
    """Review (CARD-BUILD s2): no type, and the note type lacks the audio card's field (`card_type`'s "default"
    False): nothing lit, as a run then makes Anki Miner's own card; a type the profile holds is lit as before."""
    assert anki_miner_setup.shown_type(kind, False) == shown
