"""What is wrong with the rounds written for a pack (app/piyo_phone/check.py). One let through is a round the phone
skips or an answer it can never take; and what was written may be any JSON at all."""
import copy

import pytest

from app.piyo_phone import check

LINES = {"c1": "毎朝コーヒーを飲む。", "d1": "明日は雨が降る。", "t": "駅で友達を待っていた。"}
CLOZE = {"type": "cloze", "word": "飲む", "line": "毎朝コーヒーを{}。", "accepted": ["飲む", "のむ"],
         "parts": [["飲む", "のむ"]], "audio": "audio/c1.mp3"}
DICTATION = {"type": "dictation", "word": "雨", "text": "明日は雨が降る。", "audio": "audio/d1.mp3",
             "parts": [["明日", "あした"], ["は"], ["雨", "あめ"], ["が"], ["降る", "ふる"]]}
CHOICE = {"type": "choice", "word": "Q1", "prompt": "Var?", "choices": ["Station", "Skola", "Hem"], "answer": 0}
FREE = {"type": "free", "word": "Q2", "prompt": "Översätt.", "example": "駅で待つ。"}
PACK = {"rounds": [{"kind": "cloze", "title": "a", "items": [CLOZE]},
                   {"kind": "dictation", "title": "b", "items": [DICTATION]},
                   {"kind": "reading", "title": "c", "text": LINES["t"], "text_audio": "audio/t.mp3",
                    "items": [CHOICE, FREE]},
                   {"kind": "review", "title": "d", "items": [dict(CHOICE, word="R1", review="grammar-たら")]}]}


def test_good_rounds_have_no_problems_and_name_their_lines():
    assert check.problems(PACK, LINES) == []
    assert check.audio_names(PACK["rounds"]) == ["c1", "d1", "t"]


def _with(round_n, item=None, **changes):
    pack = copy.deepcopy(PACK)
    target = pack["rounds"][round_n]
    if item is not None:
        target = target["items"][item]
    target.update(changes)
    return pack


@pytest.mark.parametrize("pack, said", [
    (_with(0, kind="scene"), "kind must be"), (_with(0, title=""), "title"), (_with(0, items=[]), "no items"),
    (_with(2, text=" "), "its text"), (_with(0, items=["x"]), "isn't an object"),
    (_with(0, 0, word="飲" * 31), "over 30"), (_with(0, items=[CLOZE, CLOZE]), "two items"),
    (_with(0, 0, line="毎朝飲む。"), "exactly once"), (_with(0, 0, accepted=[], parts=[]), "accepted or parts"),
    (_with(0, 0, accepted="飲む"), "list of forms"), (_with(0, 0, parts=[[]]), "parts must be"),
    (_with(0, 0, parts=[["毎朝"], ["コーヒー"], ["を"], ["飲む"]]), "blank's own words"),
    (_with(0, 0, hint=3), "hint must be text"), (_with(2, 0, explanation=["a"]), "explanation must be text"),
    (_with(2, 0, parts="x"), "parts must be"), (_with(0, 0, accepted=["。"]), "list of forms"),
    (_with(2, text=["a"]), "text must be text"), (_with(0, 0, audio="audio/_c.mp3"), "audio/<name>.mp3"),
    (_with(0, 0, audio="../c1.wav"), "audio/<name>.mp3"), (_with(0, 0, audio="audio/x9.mp3"), "no line \"x9\""),
    (_with(0, 0, audio=["audio/c1.mp3"]), "audio/<name>.mp3"),
    (_with(1, 0, parts=[["明日"], ["は"]]), "missing or wrong"), (_with(1, 0, audio=None), "needs its audio"),
    (_with(2, 0, answer=3), "index"), (_with(2, 0, answer=True), "index"), (_with(2, 0, choices=["a", "a"]), "different"),
    (_with(2, 0, choices=[1, 2]), "different"), (_with(2, 1, example=""), "example"),
    (_with(3, 0, review=None), "its mistake's id"), (_with(0, 0, type="scene"), "type must be"),
])
def test_each_fault_is_said(pack, said):
    found = check.problems(pack, LINES)
    assert any(said in problem for problem in found), found


@pytest.mark.parametrize("pack, lines", [(None, LINES), ([], LINES), ({"rounds": {}}, LINES), ({"rounds": [3]}, LINES),
                                         (PACK, None), (PACK, {"c1": 7}), (PACK, {"c1": ""})])
def test_files_that_aren_t_a_pack_are_said_not_raised(pack, lines):
    assert len(check.problems(pack, lines)) == 1


def test_a_line_the_voice_can_t_read_is_said():
    assert check.problems(PACK, LINES, usable=lambda line: "too long" if "雨" in line else None) == [
        "voice.json, d1: too long"]


def test_kana_kanji_and_punctuation_pass_as_on_the_phone():
    parts = DICTATION["parts"]
    assert check.passes("あしたは雨がふる", [], parts) and check.passes("明日はアメが降る！", [], parts)
    assert not check.passes("明日は雨", [], parts) and not check.passes("。", [], parts)


def test_only_what_a_pack_holds_is_kept():
    item = dict(DICTATION, text="明日は、雨が降る。", audio="audio/d1.mp3", example_audio="", replies=3, hint=None,
                parts=[["明日"], ["は"], ["、"], ["雨"], ["が"], ["降る"], ["。"]])
    pack = check.tidy({"note": 1, "rounds": [{"kind": "dictation", "title": "b", "speaker": 4, "items": [item, "x"]}, 7]})
    assert set(pack) == {"rounds"} and set(pack["rounds"][0]) == {"kind", "title", "items"} and pack["rounds"][1] == 7
    kept = pack["rounds"][0]["items"][0]
    assert set(kept) == {"type", "word", "text", "audio", "parts"} and len(kept["parts"]) == 5
    assert check.problems({"rounds": [{"kind": "dictation", "title": "b", "items": [kept]}]}, LINES) == []
    assert check.tidy(None) is None and check.tidy({"rounds": 3}) == {"rounds": 3}


@pytest.mark.parametrize("round_n, extra", [(0, {"answer": "飲む"}), (0, {"choices": "none"}), (1, {"answer": [1]}),
                                            (2, {"items": [dict(FREE, choices=[1], answer="x")]})])
def test_what_another_type_of_item_holds_never_reaches_the_phone(round_n, extra):
    """The phone reads the whole file by its types: one `"answer": "飲む"` in a cloze and no round of the pack opens."""
    pack = check.tidy(_with(round_n, None if "items" in extra else 0, **extra))
    assert check.problems(pack, LINES) == []
    assert all("answer" not in item and "choices" not in item for item in pack["rounds"][round_n]["items"])


@pytest.mark.parametrize("pack", [_with(0, 0, audio=False), _with(2, 0, prompt_audio=[]), _with(2, text_audio=0)])
def test_audio_that_is_no_name_is_a_fault_even_when_it_is_nothing(pack):
    assert any("audio/<name>.mp3" in problem for problem in check.problems(check.tidy(pack), LINES))


def test_a_word_or_a_mistake_that_was_asked_for_has_its_item():
    def said(kinds, reviews):
        return check.problems(PACK, LINES, asked=(kinds, reviews))
    assert said({"cloze": ["飲む"], "reading": []}, ["grammar-たら"]) == []
    assert said({"cloze": ["飲む", "食べる"]}, ["grammar-たら"]) == ["the cloze round has no item for 食べる"]
    assert said({"produce": ["飲む"]}, ["grammar-たら"]) == ["there is no produce round"]
    assert said({}, ["grammar-ば"]) == ["the review round has no item for grammar-ば",
                                        "these reviews weren't asked for: grammar-たら"]
