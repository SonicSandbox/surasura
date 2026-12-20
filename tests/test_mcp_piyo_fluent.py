"""Piyo's practice loop after Fluent (PIYO-FLUENT, 2026-12-12; the ideas of github.com/m98/fluent, MIT, in our own
words; no spaced repetition): one feedback format in every kind's brief, the answer-leak check as a tool mode
(`surasura_check_text(mode="prompt", answers=[…])`), a reading's questions, the recognize / cloze drills and the write
task, and every kind's scored results — through the SDK's in-memory client, on real Japanese and Chinese lines
(tests/Test Resources/ja|zh/context_test.txt) and a real library indexed in the sandbox for the cloze lines.

**Why it matters:** the AI must never show a drill's answer in its own question (checked in code, not left to the
prompt); a cloze line must be the learner's own, from what *Spoilers* lets in, with the word hidden as the line writes
it; and every kind's feedback reads the same, so a learner (and the progress view after) can compare rounds.
"""
import os
import re

import pytest

from app import practice_rounds
from app.cli import mcp_server, verbs
from tests.test_anki_words import CardCollection
from tests.test_mcp_piyo_anki import JA_DECK, JA_LINES, ZH_LINES, _call, _deck, _library
from tests.test_mcp_server import ZH_LIST, _data, _run, _set_up, _state, _write_list, _zh_state

pytest.importorskip("mcp")

KINDS = ("chat", "reading", "quiz", "produce", "recognize", "cloze", "write", "workout", "review", "dictation", "passage")


def _start(state, args):
    async def calls(client):
        return await client.call_tool("surasura_practice_start", args)
    return _run(state, calls)


def _said(answer):
    assert answer.is_error
    return answer.content[0].text.split(": ", 1)[1]


# --- one feedback format, every kind ---------------------------------------------------------------------------- #
@pytest.mark.parametrize("kind", ("chat", "reading", "quiz", "produce", "recognize", "write"))
def test_every_kinds_brief_carries_the_one_feedback_format_with_japanese_categories(kind):
    _write_list()
    brief = _data(_start(_state(), {"words": 2, "kind": kind, "source": "soon"}))
    (rule,) = [r for r in brief["rules"] if r.startswith("Whenever you judge the learner's own words")]
    assert rule == mcp_server.feedback_rule("ja")
    for words in ("**Corrections:**", '→ **"the fix"**', "the whole sentence (or text) corrected",
                  "**Score: X/10**", "🔴", "🟡", "🟢", "particles (は, が, を", "reading (the right word, read wrong)",
                  "word_choice", "word_order", "grammar", "politeness", "spelling"):
        assert words in rule, words
    assert "measure_words" not in rule and "aspect" not in rule


def test_a_chinese_brief_names_chinese_categories_measure_words_and_aspect(monkeypatch):
    _write_list(ZH_LIST)
    monkeypatch.setattr(verbs, "_results_language", lambda: "zh")
    brief = _data(_start(_zh_state(keep=False), {"words": 1, "kind": "recognize", "source": "soon"}))
    rule = mcp_server.feedback_rule("zh")
    assert rule in brief["rules"]
    assert "measure_words (个, 张, 本" in rule and "aspect (了, 过, 着)" in rule and "particles" not in rule


def test_the_feedback_formats_categories_are_the_ones_a_result_may_carry():
    for language, categories in practice_rounds.CATEGORIES.items():
        rule = mcp_server.feedback_rule(language)
        assert all(f"{name} (" in rule for name in categories)
        assert set(categories) <= set(mcp_server.CATEGORY_ABOUT)
    assert tuple(name for name, _emoji, _about in mcp_server.SEVERITY) == practice_rounds.SEVERITIES


# --- the answer-leak check through the tool ------------------------------------------------------------------- #
def test_check_text_in_prompt_mode_fails_a_question_that_shows_its_answer_and_says_the_modes():
    async def calls(client):
        hidden = await client.call_tool("surasura_check_text", {"text": "＿＿は危険だが、価値がある。",
                                                               "mode": "prompt", "answers": ["冒険"]})
        shown = await client.call_tool("surasura_check_text", {"text": "冒険は危険だが、価値がある。",
                                                              "mode": "prompt", "answers": ["冒険"]})
        meaning = await client.call_tool("surasura_check_text", {"text": "「冒険」— adventure?", "mode": "prompt",
                                                                "answers": ["adventure"]})
        none = await client.call_tool("surasura_check_text", {"text": "＿＿は危険だ。", "mode": "prompt"})
        wrong = await client.call_tool("surasura_check_text", {"text": "冒険", "mode": "quiz"})
        return hidden, shown, meaning, none, wrong
    hidden, shown, meaning, none, wrong = _run(_state(known_texts=JA_LINES), calls)
    assert _data(hidden)["pass"] is True
    assert _data(shown)["pass"] is False and "shows its own answer 冒険" in _data(shown)["reasons"][0]
    assert _data(meaning)["pass"] is False
    assert "pass answers" in _said(none)
    assert "prompt (a drill's or a quiz's question, with its answers)" in _said(wrong)


@pytest.mark.parametrize("kind, words", [
    ("quiz", 'surasura_check_text(question, mode="prompt", answers=[its answer'),
    ("recognize", 'surasura_check_text(prompt, mode="prompt", answers=[the meanings you will accept'),
    ("cloze", 'surasura_check_text(text, mode="prompt", answers=[the word])'),
])
def test_every_drill_and_quiz_brief_says_to_check_each_prompt_against_its_answer_first(kind, words):
    _write_list()
    brief = _data(_start(_state(), {"words": 2, "kind": kind, "source": "soon"}))
    assert any(words in rule for rule in brief["rules"]), brief["rules"]


# --- a reading ends with questions ---------------------------------------------------------------------------- #
def test_a_reading_ends_with_four_to_six_questions_one_at_a_time_in_known_words_scored_in_the_format():
    _write_list()
    brief = _data(_start(_state(), {"words": 2, "kind": "reading"}))
    (rule,) = [r for r in brief["rules"] if r.startswith("After the reading, ask 4-6 questions")]
    for words in ("one at a time", "the main idea", "a detail", "a word in context", "an inference",
                  "in words the learner knows", 'surasura_check_text(question, mode="chat")',
                  "in the feedback format", "how many they got right"):
        assert words in rule, words
    assert brief["rules"].index(rule) < brief["rules"].index(mcp_server.feedback_rule("ja"))
    chat = _data(_start(_state(), {"words": 2, "kind": "chat"}))
    assert not any(r.startswith("After the reading") for r in chat["rules"])


# --- recognize -------------------------------------------------------------------------------------------------- #
def test_a_recognition_round_shows_each_word_in_its_line_and_asks_its_meaning_never_glossed():
    _write_list()
    state = _state()
    brief = _data(_start(state, {"words": 3, "kind": "recognize"}))
    assert brief["round"]["source"] == "soon" and brief["mode"] == "chat"
    assert [w["word"] for w in brief["round_words"]] == ["散歩", "議事録", "冒険"]
    rules = " ".join(brief["rules"])
    for words in ("One word a reply", "what it means there", "Never a translation, a gloss or a hint of its meaning",
                  "half right", "bring the word back once at the round's end"):
        assert words in rules, words
    assert brief["next"].startswith("Show the first word's line now")
    assert state.readings["ja"]["議事録"] == "ギジロク"            # its answers read with the round's reading


# --- cloze: the learner's own lines, the word hidden where the line writes it, Spoilers respected ------------------- #
def test_a_cloze_round_gives_its_lines_from_the_library_with_the_word_left_out_as_the_line_writes_it():
    _library("ja", JA_LINES, [JA_DECK])
    state = _state(known_texts=JA_LINES)
    brief = _data(_call(_deck(), state, "surasura_practice_start", {"words": 3, "kind": "cloze",
                                                                       "source": "struggling"}))
    assert brief["round"]["kind"] == "cloze"
    lines = {line["word"]: line for line in brief["cloze_lines"]}
    # the round is 危険, 準備, 冒険: 危険's and 準備's only lines say 冒険, still to come — never a later word in an
    # earlier word's line, so the AI writes theirs; 冒険, the last, has its own
    assert brief["no_line"] == ["危険", "準備"]
    assert lines == {"冒険": {"word": "冒険", "line": "＿＿は危険だが、価値がある。", "from": "第01話.txt"}}
    assert any("from cloze_lines in their order" in rule for rule in brief["rules"])
    assert any("ask them to fill in the word" in rule for rule in brief["rules"])      # Anki's: words they know
    assert brief["next"].startswith("Show the first line of cloze_lines now")


def test_a_cloze_of_words_still_ahead_offers_a_choice_and_a_word_with_no_line_is_written_by_the_ai():
    """The journey's next words are still ahead: each line comes with a choice of 3. 議事録 is never in the library:
    no line, so the AI writes one (in known words, checked with the word as a target)."""
    _library("ja", JA_LINES, [JA_DECK])
    _write_list([("冒険", "冒険", "ボウケン", []), ("議事録", "議事録", "ギジロク", [])])
    brief = _data(_start(_state(known_texts=JA_LINES), {"words": 2, "kind": "cloze", "source": "top"}))
    assert [line["word"] for line in brief["cloze_lines"]] == ["冒険"]
    assert brief["no_line"] == ["議事録"]
    rules = " ".join(brief["rules"])
    assert "give a choice of 3 with each line" in rules
    assert "no line from the learner's content that hides them well: 議事録" in rules
    assert 'surasura_check_text(line, mode="chat", targets=[the word])' in rules


def test_a_cloze_line_is_blanked_where_the_line_writes_its_word():
    """準備 alone: 冒険の準備は… is its line, the blank where the dictionary found the word."""
    _library("ja", JA_LINES, [JA_DECK])
    state = _state(known_texts=JA_LINES)
    lines, none = mcp_server.cloze_lines(state, "ja", [{"orth": "準備"}, {"orth": "危険"}])
    assert lines == [{"word": "準備", "line": "冒険の＿＿はできていますか？", "from": "第01話.txt"},
                     {"word": "危険", "line": "冒険は＿＿だが、価値がある。", "from": "第01話.txt"}] and none == []


def test_a_cloze_line_comes_only_from_what_spoilers_lets_in(monkeypatch):
    """*Spoilers* keeps episode 2 out: 冒険's lines there (素晴らしい冒険が待っているはずだ。…) are never a cloze."""
    from app.connect import sentences
    _library("ja", JA_LINES, [JA_DECK])
    real = sentences.spoiler_filter
    monkeypatch.setattr(sentences, "spoiler_filter", lambda language, files, settings=None: [
        f for f in real(language, files, settings) if not f.endswith("第02話.txt")])
    state = _state(known_texts=JA_LINES)
    brief = _data(_call(_deck(), state, "surasura_practice_start", {"words": 3, "kind": "cloze",
                                                                       "source": "struggling"}))
    assert brief["cloze_lines"] and all(line["from"] == "第01話.txt" for line in brief["cloze_lines"])


def test_a_chinese_cloze_round_hides_its_word_in_a_line_of_its_own():
    """勇敢地 is the card; its line writes 勇敢 (`one_word`'s 地): the blank is where the line has it."""
    _library("zh", ZH_LINES, ["中文"])
    fake = CardCollection()
    fake.card_note("挑战", [{"ivl": 3, "lapses": 2}], deck="中文")
    fake.card_note("勇敢地", [{"ivl": 3, "lapses": 1}], deck="中文")
    brief = _data(_call(fake, _zh_state(keep=False), "surasura_practice_start", {"words": 2, "kind": "cloze",
                                                                                 "source": "struggling"}))
    assert brief["cloze_lines"] == [{"word": "挑战", "line": "冒险总是伴随着巨大的＿＿。", "from": "第01話.txt"},
                                    {"word": "勇敢地", "line": "他在冒险中学会了＿＿和坚强。", "from": "第02話.txt"}]
    assert mcp_server.feedback_rule("zh") in brief["rules"]


# --- write ------------------------------------------------------------------------------------------------------ #
def test_a_writing_task_is_set_in_the_learners_language_checked_as_an_answer_and_corrected_in_the_format():
    _write_list()
    brief = _data(_start(_state(), {"words": 3, "kind": "write", "role": "coworker", "source": "soon"}))
    rules = " ".join(brief["rules"])
    for words in ("One task a reply", "never the target language", "a message to a coworker", "a diary entry",
                  "丁寧語", "2-5 sentences", "suggest 2-3 of the round's words",
                  'surasura_check_text(text, mode="answer", targets=[the words you suggested])',
                  "in the feedback format below", "as close to theirs as you can",
                  'surasura_check_text(message, mode="chat")'):
        assert words in rules, words
    assert brief["next"].startswith("Set the first task now")


@pytest.mark.parametrize("kind", ["write", "cloze", "workout"])
def test_the_kinds_where_the_learner_brings_the_words_out_take_the_words_they_know_well_by_default(kind):
    _library("ja", JA_LINES, [JA_DECK])
    brief = _data(_call(_deck(), _state(known_texts=JA_LINES), "surasura_practice_start", {"words": 2,
                                                                                           "kind": kind}))
    assert brief["round"]["source"] == "known"
    recognize = _data(_call(_deck(), _state(known_texts=JA_LINES), "surasura_practice_start",
                            {"words": 2, "kind": "recognize"}))
    assert recognize["round"]["source"] == "soon"


# --- every kind's results ------------------------------------------------------------------------------------- #
def test_a_kept_drill_round_asks_for_scored_results_and_keeps_them():
    _set_up("ja")
    _write_list()
    state = _state()
    state.keep_rounds = lambda: True

    async def calls(client):
        brief = _data(await client.call_tool("surasura_practice_start", {"words": 2, "kind": "recognize"}))
        await client.call_tool("surasura_save_round", {"round_id": brief["round_id"]})
        saved = _data(await client.call_tool("surasura_save_round", {"round_id": brief["round_id"], "results": [
            {"word": "散歩", "ok": True, "score": 9, "severity": "green"},
            {"word": "議事録", "ok": False, "category": "word_choice", "severity": "yellow", "score": 5}]}))
        bad = await client.call_tool("surasura_save_round", {"round_id": brief["round_id"], "results": [
            {"word": "散歩", "ok": True, "score": 12}]})
        return brief, saved, bad
    brief, saved, bad = _run(state, calls)
    assert any(r.startswith(mcp_server.RESULTS) for r in brief["rules"])
    assert "results=[{word, ok, category, severity, score}]" in mcp_server.RESULTS
    assert saved["results_kept"] == 2
    assert "score is a whole number from 0 to 10" in _said(bad)
    data = practice_rounds.load("ja", brief["round_id"])
    assert [(r["word"], r.get("category"), r["score"]) for r in data["results"]] == [("散歩", None, 9),
                                                                                    ("議事録", "word_choice", 5)]


def test_a_produce_rounds_results_rule_keeps_its_shape_and_offers_the_feedback_keys():
    _set_up("ja")
    _write_list()
    state = _state()
    state.keep_rounds = lambda: True
    brief = _data(_start(state, {"words": 2, "kind": "produce", "source": "soon"}))
    rules = " ".join(brief["rules"])
    assert "results=[{word, error_type, attempt, ok}]" in rules and "category, severity and score" in rules
    assert mcp_server.RESULTS not in brief["rules"]


# --- what the AI is told ---------------------------------------------------------------------------------------- #
def test_the_round_tool_the_prompt_and_the_instructions_name_every_kind():
    async def calls(client):
        return await client.list_tools(), await client.list_prompts()
    tools, prompts = _run(_state(), calls)
    start = next(t for t in tools.tools if t.name == "surasura_practice_start").description
    for kind in KINDS:
        assert kind in start and kind in prompts.prompts[0].description and f"kind {kind}" in mcp_server.INSTRUCTIONS
    assert "known for produce, cloze, write and workout" in start
    check = next(t for t in tools.tools if t.name == "surasura_check_text")
    assert "answers" in check.input_schema["properties"] and "prompt (a drill's or a quiz's question" in \
        check.description
    save = next(t for t in tools.tools if t.name == "surasura_save_round").description
    for words in ("category", "severity (red, yellow, green)", "score (0-10)", "measure_words", "particles"):
        assert words in save, words
    assert len(mcp_server.INSTRUCTIONS) < 4096
    assert set(mcp_server.KINDS) == set(KINDS)


def test_a_wrong_kind_names_the_new_ones():
    async def calls(client):
        return await client.call_tool("surasura_practice_start", {"kind": "flashcards"})
    said = _said(_run(_state(), calls))
    assert all(kind in said for kind in KINDS)


def test_a_cloze_line_that_still_gives_its_word_away_once_blanked_is_passed_for_the_next(monkeypatch):
    """高く跳ぶ彼の跳躍は… blanked is 高く跳ぶ彼の＿＿は…: 跳, the rare kanji of 跳躍, still shows it — the next line is
    taken; with no such line the word has none."""
    lines = [{"line": "高く跳ぶ彼の跳躍は見事だった。", "from": "第01話.txt", "surface": "跳躍"},
             {"line": "彼の跳躍は見事だった。", "from": "第02話.txt", "surface": "跳躍"}]
    monkeypatch.setattr(mcp_server, "_library_lines", lambda state, language, found, limit, files=None,
                        surfaces=False: [{"word": "跳躍", "orth": "跳躍", "reading": "チョウヤク", "kana": "チョウヤク",
                                          "lines": lines if found[0]["word"] == "跳躍" else []}])
    state = _state(known_texts=[line["line"] for line in lines])
    assert mcp_server.cloze_lines(state, "ja", [{"orth": "跳躍"}]) == (
        [{"word": "跳躍", "line": "彼の＿＿は見事だった。", "from": "第02話.txt"}], [])
    lines.pop()
    assert mcp_server.cloze_lines(state, "ja", [{"orth": "跳躍"}]) == ([], ["跳躍"])


# --- session 2: progress, the top mistakes in the brief, workout, the profile --------------------------------- #
def _kept_mistakes(language, counts, kind="cloze"):
    """A kept round of `kind` whose results hold `counts` mistakes per category (each a real word of the round)."""
    round_id = practice_rounds.new_id()
    practice_rounds.save(language, round_id, start={"round": {"words": 1, "role": "friend", "kind": kind,
                                                              "source": "known"}, "words": []})
    word = "冒険" if language == "ja" else "冒险"
    practice_rounds.save(language, round_id, results=[{"word": word, "ok": False, "category": category}
                                                      for category, n in counts for _ in range(n)])
    return round_id


def test_progress_through_the_tool_sums_a_workouts_answers_by_their_steps_with_the_top_mistake_and_today():
    """The loop a learner walks: a workout started and judged through the client, then "how am I doing?" —
    progress reads that round's file alone: its mistake with the example's note, accuracy under each step's kind,
    today as a practice day, a level per skill, and how to say it."""
    _library("ja", JA_LINES, [JA_DECK])
    _write_list()
    state = _state(known_texts=JA_LINES)
    state.keep_rounds = lambda: True
    note = "議事録が確認 → 議事録を確認"

    async def calls(client):
        brief = _data(await client.call_tool("surasura_practice_start", {"words": 2, "kind": "workout",
                                                                         "source": "soon"}))
        await client.call_tool("surasura_save_round", {"round_id": brief["round_id"], "results": [
            {"word": "冒険", "ok": True, "kind": "recognize", "score": 9},
            {"word": "議事録", "ok": False, "kind": "cloze", "category": "particles", "severity": "yellow",
             "score": 5, "note": note},
            {"word": "task 1", "ok": True, "kind": "write", "score": 8}]})
        return brief, _data(await client.call_tool("surasura_progress", {}))
    brief, got = _run(state, calls)
    assert got["keep"] is True and got["language"] == "ja"
    assert got["rounds"] == 1 and got["answers"] == 3 and got["days_in_a_row"] == 1 and got["lately"] == {
        "right": 2, "of": 3}
    assert got["patterns"] == [{"category": "particles", "mistakes": 1,
                                "example": {"word": "議事録", "kind": "cloze", "note": note}}]
    assert set(got["accuracy"]) == {"recognize", "cloze", "write"}
    assert got["accuracy"]["cloze"][0]["right"] == 0 and got["accuracy"]["write"][0]["score"] == 8.0
    assert got["levels"]["recognition"] == 2 and got["levels"]["writing"] == 2 and got["levels"]["reading"] == 0
    assert "it decides nothing for them" in got["how_to_read"] and "90 days" in got["how_to_read"]
    assert "kind is the step" not in " ".join(brief["rules"]) and mcp_server.WORKOUT_RESULTS.strip() in " ".join(
        brief["rules"])


def test_progress_with_rounds_kept_off_says_so_in_one_line_and_reads_no_round(monkeypatch):
    monkeypatch.setattr(practice_rounds, "progress", lambda *_a, **_k: pytest.fail("a round file was read"))
    got = _data(_run(_zh_state(keep=False), lambda client: client.call_tool("surasura_progress", {})))
    assert got == {"language": "zh", "keep": False, "note": mcp_server.NO_PROGRESS}
    assert "\n" not in mcp_server.NO_PROGRESS and mcp_server.NO_PROGRESS.count(". ") == 0


def test_progress_with_nothing_kept_yet_offers_a_first_round_in_chinese_too():
    got = _data(_run(_zh_state(keep=True), lambda client: client.call_tool("surasura_progress", {})))
    assert got["rounds"] == 0 and got["patterns"] == [] and got["days_in_a_row"] == 0
    assert got["note"].startswith("No practice rounds are kept") and "first round" in got["note"]


def test_a_kept_rounds_brief_aims_at_the_top_three_mistakes_and_a_brief_with_none_carries_no_aim():
    _set_up("ja")
    _write_list()
    state = _state()
    state.keep_rounds = lambda: True
    clean = _data(_start(state, {"words": 2, "kind": "chat", "source": "soon"}))
    assert "aim_at" not in clean and mcp_server.AIM_RULE not in clean["rules"]
    _kept_mistakes("ja", [("particles", 3), ("grammar", 2), ("word_order", 1)])
    _kept_mistakes("ja", [("spelling", 1)], kind="write")
    brief = _data(_start(state, {"words": 2, "kind": "reading", "source": "soon"}))
    # the most first; a tie, the newest mistake first (spelling was kept after word_order)
    assert [(p["category"], p["mistakes"]) for p in brief["aim_at"]] == [("particles", 3), ("grammar", 2),
                                                                         ("spelling", 1)]
    assert mcp_server.AIM_RULE in brief["rules"] and "`aim_at`" in brief["about_the_lines"]
    assert "Never point at a mistake before they answer" in mcp_server.AIM_RULE


def test_a_round_with_rounds_kept_off_reads_no_mistakes_for_its_aim(monkeypatch):
    monkeypatch.setattr(practice_rounds, "progress", lambda *_a, **_k: pytest.fail("a round file was read"))
    _write_list(ZH_LIST)
    brief = _data(_start(_zh_state(keep=False), {"words": 1, "kind": "chat", "source": "soon"}))
    assert "aim_at" not in brief and "round_id" not in brief


def test_a_workout_warms_up_drills_the_top_mistakes_then_sets_a_task_with_its_lines_hidden_in_code():
    """Workout (Japanese, words still ahead): four named steps, the drills on aim_at's first two patterns, the task
    checked as an answer, the 60-70 % aim, every item checked against its answer, the cloze lines made in code as a
    cloze round's are, and where to start from the newest answers kept."""
    _library("ja", JA_LINES, [JA_DECK])
    _write_list()
    state = _state(known_texts=JA_LINES)
    state.keep_rounds = lambda: True
    _kept_mistakes("ja", [("particles", 6), ("grammar", 4)])
    brief = _data(_start(state, {"words": 2, "kind": "workout", "source": "soon"}))
    rules = " ".join(brief["rules"])
    assert brief["mode"] == "chat" and brief["round"]["kind"] == "workout"
    for words in ("Warm-up, Drill 1, Drill 2, Task", "one drill on each of the first two patterns in aim_at",
                  "Aim at 60-70% right", "below 50% so far, make the next item a step easier", "above 70%, a step "
                  "harder", 'mode="prompt", answers=[its answer', 'mode="answer", targets=[the round\'s words]',
                  "still ahead of the learner", mcp_server.feedback_rule("ja"),
                  "Their newest 10 answers kept: 0 right (0%), so start a step easier."):
        assert words in rules, words
    # the list's next words have no line in this library: the AI writes one, checked, as in a cloze round
    assert brief["cloze_lines"] == [] and brief["no_line"] == [w["word"] for w in brief["round_words"]]
    assert any(r.startswith("These round words have no line from the learner's content") for r in brief["rules"])
    assert [p["category"] for p in brief["aim_at"]] == ["particles", "grammar"]
    assert brief["next"].startswith("Start the warm-up now")


def test_a_chinese_workout_from_anki_asks_for_its_words_without_a_choice_and_starts_in_the_middle_with_none_kept():
    _library("zh", ZH_LINES, ["中文"])
    fake = CardCollection()
    fake.card_note("挑战", [{"ivl": 3, "lapses": 2}], deck="中文")
    fake.card_note("勇敢地", [{"ivl": 3, "lapses": 1}], deck="中文")
    brief = _data(_call(fake, _zh_state(keep=False), "surasura_practice_start", {"words": 2, "kind": "workout",
                                                                                 "source": "struggling"}))
    rules = " ".join(brief["rules"])
    assert "still ahead of the learner" not in rules and mcp_server.workout_start({}) in brief["rules"]
    assert mcp_server.feedback_rule("zh") in brief["rules"] and "aim_at" not in brief
    assert [line["word"] for line in brief["cloze_lines"]] == ["挑战", "勇敢地"]


@pytest.mark.parametrize("right,where", [(9, "start a step easier"), (10, "start in the middle"),
                                         (14, "start in the middle"), (15, "start a step harder")])
def test_where_a_workout_starts_goes_by_the_share_right_of_the_newest_answers(right, where):
    said = mcp_server.workout_start({"lately": {"right": right, "of": 20}})
    assert said == f"Their newest 20 answers kept: {right} right ({round(100 * right / 20)}%), so {where}."


@pytest.mark.parametrize("language,level,interests", [("ja", "N3", ["アニメ", "料理"]),
                                                       ("zh", "HSK 4", ["夜市", "冒险小说"])])
def test_the_profile_is_set_through_its_tool_read_back_and_carried_by_every_brief(monkeypatch, language, level,
                                                                                  interests):
    """What the learner tells the AI about themselves goes into practice/profile.json and every round's brief, with
    the rule to explain in that language, pitch at that level and use those interests; a value too long is refused
    with nothing saved. The profile is kept even with rounds kept off (PROVISIONAL: it is no round)."""
    _set_up(language)
    if language == "ja":
        _write_list()
        state = _state()
        state.keep_rounds = lambda: False
    else:
        _write_list(ZH_LIST)
        monkeypatch.setattr(verbs, "_results_language", lambda: "zh")
        state = _zh_state(keep=False)

    async def calls(client):
        empty = _data(await client.call_tool("surasura_profile", {}))
        saved = _data(await client.call_tool("surasura_profile", {"explain_in": "English", "level": level,
                                                                  "interests": interests}))
        bad = await client.call_tool("surasura_profile", {"level": "ずっと前から少しずつ勉強している初心者です" * 2})
        read = _data(await client.call_tool("surasura_profile", {}))
        brief = _data(await client.call_tool("surasura_practice_start", {"words": 1, "kind": "chat",
                                                                         "source": "soon"}))
        return empty, saved, bad, read, brief
    empty, saved, bad, read, brief = _run(state, calls)
    assert empty["profile"] == {} and empty["set_up"] is False and "name" in empty["missing"]
    profile = {"explain_in": "English", "level": level, "interests": interests}
    assert saved["saved"] is True and saved["profile"] == profile and read["profile"] == profile
    assert "Keeping practice rounds is off" in saved["note"]          # PIYO-FLUENT s3: setup says it
    assert "40 characters at most. Nothing was saved." in _said(bad)
    assert brief["profile"] == profile and mcp_server.PROFILE_RULE in brief["rules"]
    assert saved["folder"] == "practice"            # ADAPT-991 (b): its name, never the learner's full path
    from app.path_utils import get_user_files_path
    assert os.path.isfile(os.path.join(get_user_files_path(language), "practice", "profile.json"))


def test_a_profile_that_cant_be_read_never_stops_a_round_and_is_left_as_it_is():
    _set_up("ja")
    _write_list()
    path = os.path.join(practice_rounds.folder("ja"), practice_rounds.PROFILE)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(b"\xff\xfe{broken")
    before = open(path, "rb").read()
    state = _state()
    state.keep_rounds = lambda: True
    brief = _data(_start(state, {"words": 1, "kind": "chat", "source": "soon"}))
    assert "profile" not in brief and brief["round_words"]
    said = _said(_run(state, lambda client: client.call_tool("surasura_profile", {"level": "N3"})))
    assert "left as it is" in said
    assert open(path, "rb").read() == before


def test_the_instructions_and_the_tools_name_progress_and_the_profile_and_say_what_each_writes():
    async def calls(client):
        return await client.list_tools()
    tools = {t.name: t for t in _run(_state(), calls).tools}
    assert "surasura_progress says how their practice is going" in mcp_server.INSTRUCTIONS
    assert "surasura_profile keeps what they tell you" in mcp_server.INSTRUCTIONS
    assert "read only" in tools["surasura_progress"].description
    assert "Writes only Surasura's own profile file" in tools["surasura_profile"].description
    assert set(tools["surasura_profile"].input_schema["properties"]) == {      # PIYO-FLUENT s3: the setup's fields
        "explain_in", "level", "interests", "language", "name", "target_level", "target_date", "daily_minutes", "goal",
        "style", "focus", "plan", "start_over"}
    assert "workout's step: recognize, cloze, produce, write" in tools["surasura_save_round"].description


def test_a_workout_with_few_answers_kept_or_none_readable_starts_in_the_middle_and_says_why():
    assert mcp_server.workout_start({"lately": {"right": 9, "of": 9}}).startswith("Only 9 answers are kept so far")
    assert "start in the middle" in mcp_server.workout_start({"lately": {"right": 0, "of": 3}})
    assert mcp_server.workout_start(None).startswith("Their kept answers couldn't be read just now")
    assert mcp_server.workout_start({}).startswith("No answers are kept yet")


def test_a_rounds_brief_reads_only_the_newest_round_files_for_its_aim(monkeypatch):
    """The brief's aim reads AIM_SCAN files at most (a round's start stays quick with months of rounds kept):
    with it at 1, only the newest round's mistake is aimed at."""
    _set_up("ja")
    _write_list()
    state = _state()
    state.keep_rounds = lambda: True
    older = _kept_mistakes("ja", [("particles", 5)])
    stamp = os.path.getmtime(os.path.join(practice_rounds.folder("ja"), older + ".json")) - 60
    os.utime(os.path.join(practice_rounds.folder("ja"), older + ".json"), (stamp, stamp))
    _kept_mistakes("ja", [("spelling", 1)], kind="write")
    monkeypatch.setattr(practice_rounds, "AIM_SCAN", 1)
    brief = _data(_start(state, {"words": 1, "kind": "chat", "source": "soon"}))
    assert [p["category"] for p in brief["aim_at"]] == ["spelling"]
    assert [p["category"] for p in practice_rounds.progress("ja")["patterns"]] == ["particles", "spelling"]


# --- session 3: the round kind is workout; the source mix keeps its name -------------------------------------- #
def test_the_round_kind_mix_is_now_workout_and_the_source_mix_still_takes_the_journey_and_the_list_in_turn():
    """Sonic renamed the kind (the source mix keeps its name): kind "mix" is refused with the kinds named (no round
    file kept with it was ever released), and a workout from the source mix takes soon's and top's words in turn."""
    _write_list()                           # the list: 冒険 議事録 散歩 · the journey: 散歩 議事録 冒険

    async def calls(client):
        return (await client.call_tool("surasura_practice_start", {"words": 2, "kind": "mix"}),
                await client.call_tool("surasura_practice_start", {"words": 2, "kind": "workout", "source": "mix"}))
    old, workout = _run(_state(), calls)
    said = _said(old)
    assert said.startswith("No kind 'mix'") and "workout" in said
    workout = _data(workout)
    assert workout["round"]["kind"] == "workout" and workout["round"]["source"] == "mix"
    assert [w["word"] for w in workout["round_words"]] == ["散歩", "冒険"]          # one of each in turn


def _without_the_source(text):
    """`text` with the source mix's own mentions taken out (soon / top / mix, "mix (the two in turn)", "mix;")."""
    return re.sub(r"\bmix\b(?= \(the two in turn\)|;)|(?<=top / )mix\b", "", text)


def test_no_text_the_ai_or_the_learner_reads_calls_a_round_kind_mix_and_each_names_the_workout():
    """The tool texts, the instructions, the prompt, Settings' Piyo help, the guide and README: every "mix" left is
    the source's; the kind is called a workout."""
    from app.qt import settings_strings

    async def calls(client):
        return await client.list_tools(), await client.list_prompts()
    tools, prompts = _run(_state(), calls)
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    piyo = [line for name in ("README.md", os.path.join("docs", "Tutorial.md"))
            for line in open(os.path.join(root, name), encoding="utf-8").read().splitlines() if "Piyo" in line
            or "*write*" in line or "*workout*" in line or "drills on your most frequent" in line]
    texts = {"instructions": mcp_server.INSTRUCTIONS, "prompt": prompts.prompts[0].description,
             "settings": settings_strings.PRACTICE_THEN, "docs": "\n".join(piyo),
             **{t.name: t.description for t in tools.tools}}
    for name, text in texts.items():
        assert not re.search(r"(?i)\bmix(ed)?\b", _without_the_source(text)), (name, text)
    for name in ("instructions", "prompt", "settings", "docs", "surasura_practice_start", "surasura_save_round"):
        assert "workout" in texts[name], name
