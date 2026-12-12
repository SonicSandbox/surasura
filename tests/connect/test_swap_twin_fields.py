"""RR-FIX (A): a Swap's *A new card* takes only the fields the card layout or Connect's mapping names (Sonic's yes,
2026-12-10, after a 3.0.26 Send report: a tester's own Migaku-era `Notes` field was copied onto every swap's new card).

Two setups, both proved: Sonic's (the overlay layout's Lapis note type, its 25 fields read from the DevTest profile on
2026-12-10, with the fields /anki-clean and /anki-miscinfo fill: Hint, MiscInfo) and the tester's (a Lapis-shaped note
type with an extra `Notes`). What a wrong answer costs: a field the layout shows dropped from the new card (its
definitions, pitch, パターン, ヒント gone), or the learner's own notes copied where they don't belong."""
import pytest

from app.connect import fields, swap

# Sonic's Lapis on DevTest (AnkiConnect modelFieldNames, 2026-12-10), in its order
SONIC = ("Expression", "ExpressionFurigana", "ExpressionReading", "ExpressionAudio", "SelectionText", "MainDefinition",
         "DefinitionPicture", "Sentence", "SentenceFurigana", "SentenceAudio", "Picture", "Glossary", "Hint",
         "IsWordAndSentenceCard", "IsClickCard", "IsSentenceCard", "IsAudioCard", "PitchPosition", "PitchCategories",
         "Frequency", "FreqSort", "MiscInfo", "MigakuCardId", "Patterns", "ExampleSentences")
# the tester's: Lapis as Migaku's users had it (the 2026-09-18 field list), plus a field of their own
TESTER = SONIC[:23] + ("Notes",)

MAPPING = fields.Mapping("日本語::Mining", "Lapis", {
    "word": "Expression", "sentence": "Sentence", "audio": "SentenceAudio", "picture": "Picture",
    "sentence_furigana": "SentenceFurigana", "word_reading": "ExpressionReading", "word_audio": "ExpressionAudio",
    "definition": "MainDefinition", "glossary": "Glossary", "pitch_position": "PitchPosition",
    "pitch_categories": "PitchCategories", "frequency": "Frequency", "frequency_sort": "FreqSort",
    "source": "MiscInfo"}, "Expression", "Sentence", "MiscInfo", "FreqSort")

WORD, OLD, NEW = "降り注ぐ", "光が降り注ぐ森の中で、二人は出会った。", "雨が降り注ぐ夜に、彼は帰ってきた。"
VALUES = {
    "Expression": WORD, "ExpressionFurigana": "降[ふ]り注[そそ]ぐ", "ExpressionReading": "ふりそそぐ",
    "ExpressionAudio": "[sound:furisosogu.mp3]", "SelectionText": "", "MainDefinition": "<ol><li>(雨・光などが)絶え間なく降りかかる。</li></ol>",
    "DefinitionPicture": "", "Sentence": OLD.replace(WORD, f"<b>{WORD}</b>"), "SentenceFurigana": "光[ひかり]が…",
    "SentenceAudio": "[sound:old-line.mp3]", "Picture": '<img src="old-line.webp">',
    "Glossary": '<div data-dictionary="JMdict">to rain down</div>', "Hint": "In the forest where light pours down…",
    "IsWordAndSentenceCard": "", "IsClickCard": "", "IsSentenceCard": "x", "IsAudioCard": "", "PitchPosition": "4",
    "PitchCategories": "nakadaka", "Frequency": "12034", "FreqSort": "12034",
    "MiscInfo": "ふりそそぐ：上から たくさん おちてくること。", "MigakuCardId": "mg-7731", "Patterns": "が〜",
    "ExampleSentences": "日差しが降り注ぐ。", "Notes": "Migaku: seen in Frieren ep 3, ask teacher"}
RENDERED = {"Sentence": NEW.replace(WORD, f"<b>{WORD}</b>"), "SentenceAudio": "[sound:new-line.mp3]",
            "Picture": '<img src="new-line.webp">', "SentenceFurigana": "", "Hint": "",
            "MiscInfo": "Dr.Stone New World - 04 @ 00:12:40"}


def _info(names):
    return {"noteId": 900, "modelName": "Lapis",
            "fields": {n: {"value": VALUES[n], "order": i} for i, n in enumerate(names)}}


def test_the_testers_own_notes_field_is_not_copied_onto_a_swaps_new_card():
    # why: the report — every swap's new card carried the old card's Migaku Notes
    got = swap.twin_fields(_info(TESTER), RENDERED, MAPPING)
    assert got["Notes"] == ""
    assert got["MigakuCardId"] == ""                # an id of the old card's, never a second card's


@pytest.mark.parametrize("names", [SONIC, TESTER], ids=["sonic", "tester"])
def test_no_field_the_layout_names_is_ever_dropped(names):
    # why: the word side the learner studies (definitions, pitch, パターン, 例文, the ヒント band) must come along whole
    got = swap.twin_fields(_info(names), RENDERED, MAPPING)
    new_line = {"Sentence", "SentenceAudio", "Picture", "SentenceFurigana", "Hint", MAPPING.source}
    for name in set(names) & swap.LAYOUT_FIELDS - new_line:
        assert got[name] == VALUES[name], name
    assert got["Sentence"] == RENDERED["Sentence"] and got["SentenceAudio"] == "[sound:new-line.mp3]"
    assert got["MiscInfo"] == VALUES["MiscInfo"]    # the old card's ヒント kept (the MiscInfo guard, below)
    assert got["Hint"] == ""                        # the old line's translation never goes on the new line


def test_sonics_cards_lose_only_the_migaku_id():
    # why: Sonic's setup differs from the tester's; the change must cost him nothing he sees on a card
    before = {k: v["value"] for k, v in _info(SONIC)["fields"].items()}
    got = swap.twin_fields(_info(SONIC), RENDERED, MAPPING)
    changed = {k for k in SONIC if got[k] != before[k]}
    assert changed - {"MigakuCardId"} == {"Sentence", "SentenceAudio", "Picture", "SentenceFurigana", "Hint"}
    #                                                        the new line's side, as before; MiscInfo's ヒント kept
    assert got["MigakuCardId"] == ""


def test_a_field_only_connects_mapping_names_is_kept():
    # why: a learner's mapping onto a note type of another shape (a field the layout doesn't know) is Connect's to fill
    mapping = MAPPING._replace(fields=dict(MAPPING.fields, word="Vocab"), word="Vocab")
    info = {"noteId": 1, "modelName": "Mine", "fields": {"Vocab": {"value": WORD}, "Notes": {"value": "mine"},
                                                         "Sentence": {"value": OLD}}}
    got = swap.twin_fields(info, RENDERED, mapping)
    assert got["Vocab"] == WORD and got["Notes"] == ""


# --- the MiscInfo guard (Sonic's yes, 2026-12-10) ---------------------------------------------------------------------
# Anki Miner's default mapping puts the source line in MiscInfo, and /anki-miscinfo fills an empty MiscInfo with an easy
# Japanese ヒント. A Swap's new card writes the new line's source only where the old card held Anki Miner's own source
# line (or nothing) — never over a ヒント (the new card keeps it, as every other word-side field).
@pytest.mark.parametrize("old, want", [
    ("ふりそそぐ：上から たくさん おちてくること。", "ふりそそぐ：上から たくさん おちてくること。"),     # a ヒント: kept
    ("Frieren - 03 @ 00:04:11", RENDERED["MiscInfo"]),          # Anki Miner's source line: the new line's
    ("Frieren - 03 @ 00:04:11.250", RENDERED["MiscInfo"]),
    # (review B4) a release group's or a video id's brackets are Anki Miner's own line too (a file's or YouTube's name)
    ("[SubsPlease] Sousou no Frieren - 03 (1080p) @ 00:04:11", RENDERED["MiscInfo"]),
    ("ゆっくり日本語 (playlist) — 第3話 天気の話 [dQw4w9WgXcQ] @ 0:01:02", RENDERED["MiscInfo"]),
    # (review B5) a ヒント of several lines whose last ends like a time is still a ヒント; a sound tag is no source line
    ("ふりそそぐ：上から たくさん おちてくること。\nFrieren - 03 @ 00:04:11",
     "ふりそそぐ：上から たくさん おちてくること。\nFrieren - 03 @ 00:04:11"),
    ("<b>ふりそそぐ</b> @ 00:04:11", "<b>ふりそそぐ</b> @ 00:04:11"),
    ("", RENDERED["MiscInfo"]),                                  # nothing there: the new line's
    ("   ", RENDERED["MiscInfo"]),
])
def test_a_swaps_new_card_never_writes_the_source_over_a_hint(old, want):
    info = _info(SONIC)
    info["fields"]["MiscInfo"]["value"] = old
    assert swap.twin_fields(info, RENDERED, MAPPING)["MiscInfo"] == want


def test_the_guard_reads_the_old_cards_value_never_the_mappings_name():
    # why: a mapping whose source field is another (a learner's own `Source`) follows the same rule there
    mapping = MAPPING._replace(fields=dict(MAPPING.fields, source="Source"), source="Source")
    info = {"noteId": 1, "modelName": "Lapis", "fields": {"Expression": {"value": WORD}, "Source": {
        "value": "上から たくさん おちてくること。"}, "MiscInfo": {"value": "Frieren - 03 @ 00:04:11"}}}
    rendered = dict(RENDERED, Source="Dr.Stone New World - 04 @ 00:12:40")
    got = swap.twin_fields(info, rendered, mapping)
    assert got["Source"] == "上から たくさん おちてくること。"


def test_an_in_place_swap_rewrites_a_bracketed_source_line_too():
    # why (review B4): the same rule reads a card's source line in place (decision 4) — a release group's brackets
    # ([SubsPlease] …) or a YouTube id's ([dQw4w9WgXcQ]) kept the old episode's line on a card swapped to a new one
    info = _info(SONIC)
    info["fields"]["MiscInfo"]["value"] = "[SubsPlease] Sousou no Frieren - 03 (1080p) @ 00:04:11"
    assert swap.new_fields(info, RENDERED, MAPPING)["MiscInfo"] == RENDERED["MiscInfo"]
