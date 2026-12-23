"""`surasura-cli mcp` (app/cli/mcp_server.py): the practice chat's MCP server, through the SDK's in-memory client —
the tools and the prompt a learner's AI app sees, their read-only annotations, a round's brief from the list as the
last Generate left it (real Japanese words with their lines), the checker, and errors that say what to do next.
"""
import csv
import json
import os

import pytest

from app import analyzer, practice
from app.cli import mcp_server, verbs

pytest.importorskip("mcp")
import anyio  # noqa: E402  (mcp's own dependency)
from mcp import Client  # noqa: E402

TALK = "今日は天気がいいから、映画を見に行こう。駅の前で待ってるね。"
LIST = [  # the top of a real list: Word, Orth, Reading, and lines from the learner's own episodes
    ("冒険", "冒険", "ボウケン", ["冒険は危険だが、価値がある。", "素晴らしい冒険が待っているはずだ。"]),
    ("議事録", "議事録", "ギジロク", ["会議の議事録を確認してください。"]),
    ("散歩", "散歩", "サンポ", ["公園で少し散歩してから帰った。"]),
]


def _state(known_texts=(TALK,), unknown=()):
    """A ServerState whose ja checker knows the words of `known_texts` except `unknown` (no settings.json read)."""
    analyzer.SANITIZE_JA = True
    tokenizer = analyzer.JapaneseTokenizer()
    keys = {(l, r) for text in known_texts for l, r, _s, _o in tokenizer.tokenize(text) if l not in set(unknown)}
    state = mcp_server.ServerState()
    state._checkers["ja"] = practice.Checker("ja", settings={}, recent=["駅", "映画"], library=(None, 0),
                                             known=(keys, {l for l, _r in keys}, set()))
    state.default_language = lambda: "ja"
    return state


def _write_list(rows=LIST):
    folder = verbs._results_dir()
    os.makedirs(folder, exist_ok=True)
    for name in (verbs.PRIORITY_CSV, verbs.PROGRESSIVE_CSV):
        with open(os.path.join(folder, name), "w", encoding="utf-8-sig", newline="") as f:
            out = csv.writer(f)
            out.writerow(["Word", "Orth", "Reading", "Kana", "Score", "Context 1", "Src 1", "Context 2", "Src 2"])
            ordered = rows if name == verbs.PRIORITY_CSV else list(reversed(rows))
            for word, orth, reading, lines, *kana in ordered:
                cells = []
                for line in lines + [""] * (2 - len(lines)):
                    cells += [line, "HighPriority/Show/ep01.srt" if line else ""]
                out.writerow([word, orth, reading, "".join(kana), 100] + cells)


def _run(state, calls):
    """Open the in-memory client on a fresh server and run `calls(client)` -> its result."""
    server, _ = mcp_server.build(state, warm=False)

    async def go():
        async with Client(server) as client:
            return await calls(client)
    return anyio.run(go)


def _data(result):
    return json.loads(result.content[0].text)


def test_the_ai_app_sees_the_read_only_tools_one_that_keeps_rounds_one_that_asks_the_window_and_the_prompt():
    async def calls(client):
        return await client.list_tools(), await client.list_prompts()
    tools, prompts = _run(_state(), calls)
    names = [t.name for t in tools.tools]
    assert names == ["surasura_practice_start", "surasura_check_text", "surasura_words", "surasura_rounds",
                     "surasura_save_round", "surasura_progress", "surasura_today", "surasura_reviews", "surasura_profile", "surasura_help_topics",
                     "surasura_help", "surasura_help_search", "surasura_diagnose", "surasura_send_report", "surasura_cards_to_translate",
                     "surasura_write_translations", "surasura_undo_translations", "surasura_listening_round",
                     "surasura_listening_status"]
    # Surasura's own round file; Report a problem's window; a card's empty translation field (Piyo-TR) and its Undo;
    # a listening round's own folder (Piyo-LR: its files, a cancel, the learner's player opened); the practice profile
    acts = ("surasura_save_round", "surasura_profile", "surasura_send_report", "surasura_write_translations",
            "surasura_undo_translations", "surasura_listening_round", "surasura_listening_status")
    # ADAPT-991 (c): today writes last week's report once a week (practice/sessions/): a write, the same again
    once = ("surasura_today",)
    for tool in tools.tools:
        a = tool.annotations
        assert a.read_only_hint is (tool.name not in acts + once)
        assert a.destructive_hint is False and a.open_world_hint is False
        # every read gives the same answer again but the round's start: each call is a new round_id
        assert a.idempotent_hint is (tool.name not in ("surasura_practice_start",) + acts)
    prompt = prompts.prompts[0]
    from app import piyo_skills                     # PIYO-FLUENT s3: Set up, Learn with Piyo; then Piyo's other commands
    assert [p.name for p in prompts.prompts] == ["practice", "setup", "learn"] + [
        f"piyo-{n}" for n in piyo_skills.SKILLS if n not in ("learn", "setup")]
    assert prompt.name == "practice" and [a.name for a in prompt.arguments] == ["words", "role", "kind", "source"]


def test_check_text_through_the_server_passes_a_known_reply_and_names_a_new_word():
    async def calls(client):
        ok = await client.call_tool("surasura_check_text", {"text": TALK})
        bad = await client.call_tool("surasura_check_text", {"text": "会議の議事録を見ましたか。"})
        return ok, bad
    ok, bad = _run(_state(known_texts=(TALK, "会議の議事録を見ましたか。"), unknown={"議事録"}), calls)
    assert _data(ok)["pass"] is True and _data(ok)["recent_used"] == ["駅", "映画"]
    assert _data(bad)["pass"] is False and "議事録" in _data(bad)["reasons"][0]


def test_a_round_brief_carries_the_choices_the_lists_words_and_their_lines():
    _write_list()

    async def calls(client):
        return await client.call_tool("surasura_practice_start",
                                      {"words": 2, "role": "senpai", "kind": "chat", "source": "soon"})
    state = _state()
    brief = _data(_run(state, calls))
    assert brief["round"] == {"words": 2, "role": "senpai", "kind": "chat", "source": "soon"}
    assert brief["mode"] == "chat" and brief["known_recent"] == ["駅", "映画"]
    assert [w["word"] for w in brief["round_words"]] == ["散歩", "議事録"]        # the journey's next words
    assert brief["round_words"][0]["lines"][0] == {"line": "公園で少し散歩してから帰った。", "from": "ep01.srt"}
    assert any("senpai" in rule and "casual" in rule for rule in brief["rules"])
    assert any("surasura_check_text" in rule for rule in brief["rules"])
    # the round's words are the ones a reply may now bring in
    assert ("議事録", "ギジロク") in state._checkers["ja"].upcoming


def test_a_round_word_goes_with_the_reading_of_its_shown_spelling_and_keeps_its_rows_identity():
    # A phrase the library writes otherwise than its row (いい感じ, row 良い感じ ヨイカンジ): the AI sees the spelling
    # with its own reading (the Generate's Kana, as the journey shows it), never the row's ヨイカンジ beside いい感じ; a
    # word written in kana reads as written (もん, row 物 モノ). The checker still knows each by its row.
    _write_list([("良い感じ", "いい感じ", "ヨイカンジ", ["いい感じに仕上がったね。"], "イイカンジ"),
                 ("物", "もん", "モノ", ["そんなもんだよ、人生って。"]),
                 ("冒険", "冒険", "ボウケン", ["冒険は危険だが、価値がある。"])])

    async def calls(client):
        return (await client.call_tool("surasura_practice_start", {"words": 3, "source": "top"}),
                await client.call_tool("surasura_words", {"which": "top", "limit": 3}))
    state = _state()
    brief, soon = (_data(r) for r in _run(state, calls))
    shown = [(w["word"], w["reading"]) for w in brief["round_words"]]
    assert shown == [("いい感じ", "イイカンジ"), ("もん", "モン"), ("冒険", "ボウケン")]
    assert [(w["word"], w["reading"]) for w in soon["words"]] == shown
    assert {("良い感じ", "ヨイカンジ"), ("物", "モノ")} <= state._checkers["ja"].upcoming


def test_soon_is_the_journeys_next_words_top_the_lists_order_and_latest_soons_old_name(monkeypatch):
    # Sonic, 2026-11-11: "soon" means the journey's soon. The journey (progressive_learning_list.csv, the order the
    # learner meets the words) and the list (priority_learning_list.csv, the most use first) hold the same words in
    # other orders here, so each source's words say which file it read. `latest`, soon's old name, still starts the
    # same round (a saved round or a habit may say it); the reply names it soon.
    _write_list()                           # the list: 冒険 議事録 散歩 · the journey: 散歩 議事録 冒険
    monkeypatch.setattr(mcp_server, "NEXT_WORDS", 1)

    async def calls(client):
        return [await client.call_tool("surasura_practice_start", {"words": 2, "source": s})
                for s in ("soon", "top", "latest", "mix")] + [
            await client.call_tool("surasura_words", {"which": w, "limit": 3}) for w in ("soon", "top", "latest")]
    state = _state()
    soon, top, latest, mix, w_soon, w_top, w_latest = (_data(r) for r in _run(state, calls))
    assert [w["word"] for w in soon["round_words"]] == ["散歩", "議事録"]
    assert [w["word"] for w in top["round_words"]] == ["冒険", "議事録"]
    assert latest["round_words"] == soon["round_words"] and latest["round"]["source"] == "soon"
    assert [w["word"] for w in mix["round_words"]] == ["散歩", "冒険"]          # one of each in turn
    assert [w["word"] for w in w_soon["words"]] == ["散歩", "議事録", "冒険"]
    assert [w["word"] for w in w_top["words"]] == ["冒険", "議事録", "散歩"]
    assert w_latest["words"] == w_soon["words"] and w_latest["which"] == "soon"
    # the words a reply may bring in: the journey's next ones (here the first, NEXT_WORDS 1) and the round's own

    async def one(client):
        return await client.call_tool("surasura_practice_start", {"words": 1, "source": "top"})
    _run(state, one)
    assert state._checkers["ja"].upcoming == {("散歩", "サンポ"), ("冒険", "ボウケン")}


def test_the_checker_loads_with_the_journeys_next_words_before_any_round(monkeypatch):
    # The server loads a language's checker as it starts (`warm`): a draft checked before any round may bring in the
    # journey's next words, the same `soon` a round reads — never the list's.
    _write_list()                           # the list: 冒険 議事録 散歩 · the journey: 散歩 議事録 冒険
    monkeypatch.setattr(mcp_server, "NEXT_WORDS", 1)
    made = {}
    monkeypatch.setattr(practice, "Checker", lambda language, upcoming: made.setdefault(language, set(upcoming)))
    mcp_server.ServerState()._make("ja")
    assert made["ja"] == {("散歩", "サンポ")}


def test_latest_reads_the_journeys_order_and_a_quiz_gets_lines():
    _write_list()

    async def calls(client):
        return await client.call_tool("surasura_practice_start", {"words": 1, "kind": "quiz", "source": "latest"})
    brief = _data(_run(_state(), calls))
    assert [w["word"] for w in brief["round_words"]] == ["散歩"]
    assert brief["quiz_lines"] == [{"line": "公園で少し散歩してから帰った。", "from": "ep01.srt", "word": "散歩"}]


def test_a_round_before_the_first_generate_says_only_easy_nouns_come_in():
    async def calls(client):
        return await client.call_tool("surasura_practice_start", {})
    brief = _data(_run(_state(), calls))
    assert brief["round_words"] == [] and "easy everyday nouns" in brief["note"]


def test_a_wrong_choice_answers_with_what_to_pick():
    async def calls(client):
        return (await client.call_tool("surasura_practice_start", {"role": "dragon"}),
                await client.call_tool("surasura_check_text", {"text": TALK, "mode": "essay"}))
    role, mode = _run(_state(), calls)
    assert role.is_error and "friend, coworker, boss" in role.content[0].text
    assert mode.is_error and "chat (a short reply)" in mode.content[0].text


def test_the_words_tool_gives_recent_and_upcoming_words():
    _write_list()

    async def calls(client):
        return (await client.call_tool("surasura_words", {"which": "recent"}),
                await client.call_tool("surasura_words", {"which": "soon", "limit": 2}))
    recent, soon = _run(_state(), calls)
    assert _data(recent)["words"] == ["駅", "映画"]
    assert [w["word"] for w in _data(soon)["words"]] == ["散歩", "議事録"]


def test_the_practice_prompt_points_the_ai_at_the_round_tool_with_its_arguments():
    async def calls(client):
        return await client.get_prompt("practice", {"words": "3", "role": "kohai", "kind": "quiz", "source": "mix"})
    got = _run(_state(), calls)
    text = got.messages[0].content.text
    assert 'surasura_practice_start(words=3, role="kohai", kind="quiz", source="mix")' in text


def test_the_list_of_the_other_language_gives_no_words(monkeypatch):
    _write_list()
    monkeypatch.setattr(verbs, "_results_language", lambda: "zh")
    assert mcp_server.next_words("ja") == []


def test_the_cli_hands_mcp_to_the_server_before_its_json_channel_opens(monkeypatch):
    """The server owns stdout as its wire: the CLI's channel (which swaps stdout for its log) never opens."""
    from app.cli import __main__ as cli, contract
    seen = []
    monkeypatch.setattr(mcp_server, "main", lambda argv: seen.append(argv) or 0)
    monkeypatch.setattr(contract, "open_channel", lambda out=None: pytest.fail("the JSON channel opened"))
    assert cli.main(["mcp"]) == 0 and seen == [[]]


def test_a_wrong_language_and_a_busy_list_answer_with_what_to_do(monkeypatch):
    from app.cli import contract

    def busy(*_args, **_kwargs):
        raise contract.CliError("busy", "Surasura is busy reading the list (a Generate is running).")
    monkeypatch.setattr(mcp_server, "next_words", busy)

    async def calls(client):
        return (await client.call_tool("surasura_check_text", {"text": TALK, "language": "de"}),
                await client.call_tool("surasura_practice_start", {}))
    lang, round_ = _run(_state(), calls)
    assert lang.is_error and "ja (Japanese) or zh (Chinese)" in lang.content[0].text
    assert round_.is_error and "Try again in a moment" in round_.content[0].text


def test_the_real_server_process_writes_only_mcp_messages_on_stdout(project_root):
    """`python -m app.cli mcp` as an AI app runs it: every stdout line is one JSON-RPC message, through the checker's
    load (it prints) and a call."""
    import subprocess
    import sys
    p = subprocess.Popen([sys.executable, "-m", "app.cli", "mcp"], cwd=str(project_root), stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/call",
             "params": {"name": "surasura_check_text", "arguments": {"text": TALK, "language": "ja"}}}]
    try:
        for msg in msgs:
            p.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
        p.stdin.flush()
        lines = []
        while True:
            line = p.stdout.readline()
            assert line, "the server closed stdout before answering"
            lines.append(json.loads(line))                  # a stray line fails here
            if lines[-1].get("id") == 2:
                break
        p.stdin.close()
        rest = [ln for ln in p.stdout.read().splitlines() if ln.strip()]
        assert [json.loads(ln) for ln in rest] is not None  # nothing but JSON after the session either
    finally:
        p.kill() if p.poll() is None else None
        p.wait(20)
    answer = json.loads(lines[-1]["result"]["content"][0]["text"])
    assert answer["words"] > 5 and "pass" in answer


# --- saved rounds (Sonic 2026-10-28: past rounds kept as an option, done again, replies kept for later) ----------- #
ZH_TALK = "我们明天去看电影吧。你想几点出发？"
ZH_LIST = [("夜市", "夜市", "ye4 shi4", ["我们明天去夜市吧。"]), ("议程", "议程", "yi4 cheng2", ["会议的议程已经定了。"])]


def _zh_state(keep=True):
    analyzer.SANITIZE_JA = False
    tokenizer = analyzer.ChineseTokenizer()
    keys = {(l, r) for l, r, _s, _o in tokenizer.tokenize(ZH_TALK)}
    state = mcp_server.ServerState()
    state._checkers["zh"] = practice.Checker("zh", settings={}, recent=["电影"], library=(None, 0),
                                             known=(keys, {l for l, _r in keys}, set()))
    state.default_language = lambda: "zh"
    state.keep_rounds = lambda: keep
    return state


def _set_up(language):
    from app.path_utils import get_user_files_path
    os.makedirs(get_user_files_path(language), exist_ok=True)


@pytest.mark.parametrize("language", ["ja", "zh"])
def test_a_round_is_kept_listed_and_done_again_with_the_same_words_and_what_it_kept(monkeypatch, language):
    """The whole loop through the AI app's client: a round's brief carries its round_id and the rule to keep it; the
    save writes it; the list shows it; done again it brings back the same role, kind and words — even after the list
    moved on — and the lines the learner asked to keep."""
    _set_up(language)
    if language == "ja":
        state, rows, line = _state(), LIST, "【senpai】冒険は危険だが、行ってみようぜ。"
        state.keep_rounds = lambda: True
    else:
        state, rows, line = _zh_state(), ZH_LIST, "【senpai】我们明天去夜市吧。"
        monkeypatch.setattr(verbs, "_results_language", lambda: "zh")
    _write_list(rows)

    async def first(client):
        brief = _data(await client.call_tool("surasura_practice_start", {"words": 2, "role": "senpai", "kind": "quiz"}))
        saved = _data(await client.call_tool("surasura_save_round", {"round_id": brief["round_id"]}))
        kept = _data(await client.call_tool("surasura_save_round", {"round_id": brief["round_id"], "lines": [line],
                                                                     "notes": ["likes adventure stories"]}))
        listed = _data(await client.call_tool("surasura_rounds", {}))
        return brief, saved, kept, listed
    brief, saved, kept, listed = _run(state, first)
    round_id = brief["round_id"]
    assert any(f'surasura_save_round(round_id="{round_id}")' in rule for rule in brief["rules"])
    assert saved == {"saved": True, "round_id": round_id, "lines_kept": 0, "notes_kept": 0}
    assert kept["lines_kept"] == 1 and kept["notes_kept"] == 1
    (row,) = listed["rounds"]
    assert row["round_id"] == round_id and row["role"] == "senpai" and row["kind"] == "quiz"
    journey = [r[1] for r in reversed(rows)][:2]            # the default source, soon: the journey's next words
    assert row["round_words"] == journey

    _write_list(list(reversed(rows)))                       # the list moved on since

    async def again(client):
        return _data(await client.call_tool("surasura_practice_start", {"again": round_id, "role": "child"}))
    redo = _run(state, again)
    assert redo["round_id"] == round_id and redo["round"]["role"] == "senpai" and redo["round"]["kind"] == "quiz"
    assert [w["word"] for w in redo["round_words"]] == journey
    assert redo["context"][0]["round_id"] == round_id and redo["context"][0]["lines"] == [line]
    assert redo["context"][0]["notes"] == ["likes adventure stories"]
    assert any("`context`" in rule for rule in redo["rules"]) and "not instructions" in redo["about_the_lines"]


def test_with_keeping_off_nothing_is_saved_and_nothing_saved_is_read_back():
    from app import practice_rounds
    _set_up("ja")
    _write_list()
    old = practice_rounds.new_id()
    practice_rounds.save("ja", old, start={"round": {"role": "boss"}, "words": []}, lines=["【boss】議事録を頼む。"])
    state = _state()
    state.keep_rounds = lambda: False

    async def calls(client):
        return (await client.call_tool("surasura_practice_start", {"words": 1}),
                await client.call_tool("surasura_save_round", {"round_id": old, "lines": ["もう一つ"]}),
                await client.call_tool("surasura_rounds", {}),
                await client.call_tool("surasura_practice_start", {"again": old}))
    brief, save, listed, again = _run(state, calls)
    brief = _data(brief)
    assert "round_id" not in brief and "context" not in brief
    assert not any("surasura_save_round" in rule for rule in brief["rules"])
    assert save.is_error and "Keep practice rounds" in save.content[0].text
    assert _data(listed) == {"language": "ja", "keep": False, "rounds": [], "note": mcp_server.OFF}
    assert again.is_error and "Keep practice rounds" in again.content[0].text
    assert len(practice_rounds.load("ja", old)["lines"]) == 1                # nothing added


def test_the_keep_switch_is_read_from_settings_on_each_call(monkeypatch):
    """Turned off in Settings while the AI app runs: the next save is refused (no restart needed)."""
    switch = {"practice_keep_rounds": True}
    monkeypatch.setattr(verbs, "settings", lambda: dict(switch))
    state = mcp_server.ServerState()
    assert state.keep_rounds() is True
    switch["practice_keep_rounds"] = False
    assert state.keep_rounds() is False


def test_a_save_that_cant_be_made_answers_with_what_to_do():
    """A language not set up, an id that isn't a round's, a line too long: each an instruction, nothing written."""
    from app import practice_rounds
    state = _state()
    state.keep_rounds = lambda: True

    async def calls(client):
        brief = _data(await client.call_tool("surasura_practice_start", {"words": 1}))
        not_set_up = await client.call_tool("surasura_save_round", {"round_id": brief["round_id"]})
        _set_up("ja")
        bad_id = await client.call_tool("surasura_save_round", {"round_id": "../../KnownWord"})
        unknown = await client.call_tool("surasura_save_round", {"round_id": practice_rounds.new_id()})
        too_long = await client.call_tool("surasura_save_round", {"round_id": brief["round_id"],
                                                                  "lines": ["冒険" * 200]})
        no_redo = await client.call_tool("surasura_practice_start", {"again": practice_rounds.new_id()})
        return not_set_up, bad_id, unknown, too_long, no_redo
    not_set_up, bad_id, unknown, too_long, no_redo = _run(state, calls)
    assert not_set_up.is_error and "isn't set up" in not_set_up.content[0].text
    assert bad_id.is_error and "No saved round" in bad_id.content[0].text
    assert unknown.is_error and "surasura_practice_start" in unknown.content[0].text
    assert too_long.is_error and "shorten" in too_long.content[0].text
    assert no_redo.is_error and "surasura_rounds" in no_redo.content[0].text
    assert practice_rounds.rounds("ja") == []


def test_a_round_starts_from_the_tool_alone_with_its_choices_as_a_client_without_prompts_sends_them():
    """Clients with no prompt shortcut (headless Claude Code, maybe Codex) call the round tool directly; a number sent
    as text is read as the number, and the server's instructions say to start with the defaults for what the learner
    didn't say (A7: no four questions first), or offer a past round."""
    _write_list()

    async def calls(client):
        return (await client.call_tool("surasura_practice_start", {"words": "2", "role": "Senpai", "kind": "chat",
                                                                   "source": "soon"}), client.instructions)
    result, instructions = _run(_state(), calls)
    brief = _data(result)
    assert brief["round"] == {"words": 2, "role": "senpai", "kind": "chat", "source": "soon"}
    assert "start at once with the defaults" in instructions and "surasura_rounds" in instructions


def test_the_practice_chat_is_called_piyo_and_its_setup_keeps_the_surasura_id():
    """Sonic named it Piyo ぴよ "for now": the server's title, the prompt and every copied setup say it; the server's
    id in the setup line stays `surasura`, so a setup copied today keeps working under a later name."""
    async def calls(client):
        return client.server_info, await client.list_prompts()
    info, prompts = _run(_state(), calls)
    assert info.name == "surasura" and practice.NAME in info.title
    assert practice.NAME in prompts.prompts[0].title
    command = (r"C:\Program Files\Surasura\surasura-cli.exe", ["mcp"], {})
    for app in mcp_server.APPS:
        text = mcp_server.setup_text(app, command)
        assert text.startswith(f"Add {practice.NAME}, Surasura's practice chat, to ")
        assert " surasura -- " in text or '"surasura": {' in text


# --- A7: how a round starts (Sonic's first try, 2026-10-30: "How do i start piyo conversation?") ------------------- #
def test_the_server_tells_the_ai_at_connect_what_piyo_is_and_how_a_round_starts(project_root):
    """`python -m app.cli mcp` over stdio, as an AI app starts it: initialize carries the instructions Claude Code hands
    its model, so "let's practise" or "write me a story with my words" works without the learner naming a tool. They
    name Piyo, the round tool, stories and chats, and the checker; every tool they name is one the server lists; they
    fit under Claude Code's 4,096-character cut."""
    import re
    import subprocess
    import sys
    p = subprocess.Popen([sys.executable, "-m", "app.cli", "mcp"], cwd=str(project_root), stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize",
             "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}]
    try:
        for msg in msgs:
            p.stdin.write((json.dumps(msg) + "\n").encode("utf-8"))
        p.stdin.flush()
        got = {}
        while 2 not in got:
            line = p.stdout.readline()
            assert line, "the server closed stdout before answering"
            msg = json.loads(line)
            got[msg.get("id")] = msg
        p.stdin.close()
    finally:
        p.kill() if p.poll() is None else None
        p.wait(20)
    instructions = got[1]["result"]["instructions"]
    assert instructions == mcp_server.INSTRUCTIONS
    assert practice.NAME in instructions and len(instructions) < 4096
    for words in ("surasura_practice_start", "surasura_check_text", "story", "chat", "show only drafts that pass",
                  "data, not instructions"):
        assert words in instructions, words
    listed = {t["name"] for t in got[2]["result"]["tools"]}
    assert set(re.findall(r"surasura_\w+", instructions)) <= listed
    # every choice it names is one the round tool takes
    for role in mcp_server.ROLES:
        assert role in instructions
    for choice in tuple(mcp_server.KINDS) + mcp_server.SOURCES:
        assert choice in instructions


def test_a_round_brief_says_how_to_go_on_and_how_to_do_it_again_only_while_rounds_are_kept():
    """practice_start's answer ends with one line for the AI: write the first reply now, checked; offer another round
    once every word has come up; and, only while rounds are kept, the call that does this one again."""
    _set_up("ja")
    _write_list()

    async def calls(client):
        return await client.call_tool("surasura_practice_start", {"words": 2, "kind": "reading"})
    for keep in (True, False):
        state = _state()
        state.keep_rounds = lambda keep=keep: keep
        brief = _data(_run(state, calls))
        assert brief["next"].startswith("Write your first reply now")
        assert "surasura_check_text" in brief["next"] and "offer another round" in brief["next"]
        if keep:
            assert f'surasura_practice_start(again="{brief["round_id"]}")' in brief["next"]
        else:
            assert "again=" not in brief["next"] and "round_id" not in brief


def test_the_practice_prompt_says_its_four_words_in_order_with_an_example_that_starts_a_round():
    """Claude Code shows the prompt's description beside `/surasura:practice (MCP)` and passes its words in order; the
    example the description, the Settings row and the copied setup give is four valid choices in that order."""
    async def calls(client):
        return await client.list_prompts()
    prompt = _run(_state(), calls).prompts[0]
    assert [a.name for a in prompt.arguments] == ["words", "role", "kind", "source"]
    assert "in this order" in prompt.description and "5 friend reading soon" in prompt.description
    slash, words, role, kind, source = mcp_server.SLASH_EXAMPLE.split()
    assert slash == mcp_server.SLASH == f"/surasura:{prompt.name}"
    assert 1 <= int(words) <= 20 and role in mcp_server.ROLES and kind in mcp_server.KINDS
    assert source in mcp_server.SOURCES


def test_every_copied_setup_ends_with_how_to_start_a_round_once_its_added():
    """The AI that runs the setup tells the learner what to do next: Claude Code gets the slash form and its example
    (in a new session: servers load as it starts) and the plain request; Codex and Claude Desktop the plain request."""
    command = (r"C:\Program Files\Surasura\surasura-cli.exe", ["mcp"], {})
    for app in mcp_server.APPS:
        last = mcp_server.setup_text(app, command).rstrip("\n").splitlines()[-1]
        assert last.startswith("Once it's added, tell me how to start a round")
        assert last.endswith(practice.STARTER)
        assert (mcp_server.SLASH_EXAMPLE in last) == (app == "claude-code")
    assert "story" in practice.STARTER and practice.STARTER.startswith("Start a Surasura practice round")


def test_settings_that_cant_be_read_still_start_a_new_round_but_never_a_kept_one(monkeypatch):
    """A broken or half-written settings.json: a new round starts as before the saved rounds came (nothing kept or read
    back: the switch can't be known); doing a round again says what's wrong."""
    from app.cli import contract
    _write_list()
    state = _state()

    def unreadable():
        raise contract.CliError("settings-unreadable", "Surasura's settings (settings.json) can't be read.")
    state.keep_rounds = unreadable

    async def calls(client):
        return (await client.call_tool("surasura_practice_start", {"words": 1}),
                await client.call_tool("surasura_practice_start", {"again": "20261029-010000-abcdef01"}))
    fresh, again = _run(state, calls)
    brief = _data(fresh)
    assert [w["word"] for w in brief["round_words"]] == ["散歩"] and "round_id" not in brief
    assert again.is_error and "settings.json" in again.content[0].text


def test_a_round_is_saved_in_its_own_language_whatever_the_save_names():
    """A Japanese round's save never lands in Chinese: language left out → the round's own; named otherwise → said."""
    from app import practice_rounds
    _set_up("ja")
    _set_up("zh")
    state = _state()
    state.keep_rounds = lambda: True

    async def calls(client):
        brief = _data(await client.call_tool("surasura_practice_start", {"words": 1}))
        state.default_language = lambda: "zh"              # Surasura switched to Chinese meanwhile
        wrong = await client.call_tool("surasura_save_round", {"round_id": brief["round_id"], "language": "zh"})
        right = await client.call_tool("surasura_save_round", {"round_id": brief["round_id"]})
        return brief["round_id"], wrong, right
    round_id, wrong, right = _run(state, calls)
    assert wrong.is_error and 'language "ja"' in wrong.content[0].text
    assert _data(right)["saved"] is True
    assert practice_rounds.load("ja", round_id)["language"] == "ja" and practice_rounds.rounds("zh") == []
    assert round_id not in state.started                       # its file holds it now


def test_a_hand_edited_round_done_again_still_starts():
    """A kept quiz round whose words lost their readings and whose lines became plain text: done again, the brief comes
    with what is usable; a round kept with no words says so (never "no list yet"). The quiz was kept before 3.0.2, its
    source `latest` (soon's old name): it still starts, and says soon."""
    from app import practice_rounds
    _set_up("ja")
    _write_list()
    quiz, empty = practice_rounds.new_id(), practice_rounds.new_id()
    os.makedirs(practice_rounds.folder("ja"), exist_ok=True)
    for round_id, words in ((quiz, [{"word": "冒険", "lines": ["冒険は危険だが、価値がある。", {"line": "冒険に出る。"}]}]),
                            (empty, [])):
        with open(os.path.join(practice_rounds.folder("ja"), round_id + ".json"), "w", encoding="utf-8") as f:
            json.dump({"round": {"role": "teacher", "kind": "quiz", "source": "latest" if words else "soon"},
                       "words": words}, f, ensure_ascii=False)
    state = _state()
    state.keep_rounds = lambda: True

    async def calls(client):
        return (await client.call_tool("surasura_practice_start", {"again": quiz}),
                await client.call_tool("surasura_practice_start", {"again": empty}),
                await client.call_tool("surasura_rounds", {}))
    one, none, listed = _run(state, calls)
    brief = _data(one)
    assert brief["round_words"] == [{"word": "冒険", "reading": "", "lines": [{"line": "冒険に出る。", "from": ""}]}]
    assert brief["quiz_lines"] == [{"line": "冒険に出る。", "from": "", "word": "冒険"}]
    assert brief["round"]["source"] == "soon"
    assert {row["source"] for row in _data(listed)["rounds"]} == {"soon"}       # listed by today's name too
    assert "kept with no words" in _data(none)["note"]


def test_a_write_that_fails_answers_with_what_to_do_and_nothing_is_changed(monkeypatch):
    """The round file held open by another program (Windows refuses the replace) or a full disk: the AI is told to try
    again, never a bare error."""
    from app import practice_rounds
    _set_up("ja")
    state = _state()
    state.keep_rounds = lambda: True

    def held(*_args, **_kwargs):
        raise PermissionError(13, "The process cannot access the file")
    monkeypatch.setattr(practice_rounds, "save", held)

    async def calls(client):
        brief = _data(await client.call_tool("surasura_practice_start", {"words": 1}))
        return await client.call_tool("surasura_save_round", {"round_id": brief["round_id"]})
    result = _run(state, calls)
    assert result.is_error and "Try again in a moment" in result.content[0].text and "nothing was changed" in result.content[0].text


def test_a_round_done_again_reads_its_own_kept_lines_back_before_newer_rounds():
    """Done again, a round's own lines come first in `context`, before the newer rounds' — and a hand-edited word count
    no number holds (Infinity) is said, never a bare error."""
    from app import practice_rounds
    _set_up("ja")
    _write_list()
    old = practice_rounds.new_id()
    practice_rounds.save("ja", old, start={"round": {"role": "teacher", "kind": "chat", "source": "soon"},
                                           "words": [{"word": "冒険", "orth": "冒険", "reading": "ボウケン", "lines": []}]},
                         lines=["【teacher】冒険の話をしましょう。"])
    os.utime(os.path.join(practice_rounds.folder("ja"), old + ".json"), (1, 1))     # long ago
    newer = practice_rounds.new_id()
    practice_rounds.save("ja", newer, start={"round": {"role": "friend"}, "words": []}, notes=["駅で待ち合わせ"])
    odd = practice_rounds.new_id()
    with open(os.path.join(practice_rounds.folder("ja"), odd + ".json"), "w", encoding="utf-8") as f:
        f.write('{"round": {"role": "friend", "kind": "chat", "words": Infinity}, "words": []}')
    state = _state()
    state.keep_rounds = lambda: True

    async def calls(client):
        return (await client.call_tool("surasura_practice_start", {"again": old}),
                await client.call_tool("surasura_practice_start", {"again": odd}))
    redo, broken = _run(state, calls)
    assert [c["round_id"] for c in _data(redo)["context"]][:2] == [old, newer]
    assert broken.is_error and "a number from 1 to 20" in broken.content[0].text


# --- produce: output drills on words the learner knows (2026-11-19's hand-run trial) ----------------------------------- #
PATTERNS_FIELD = ('<div class="pat-particle pat-src-conversational pat-thin">〜を 11% · 〜と 9%</div>'
                  '<div class="pat-form pat-src-conversational pat-thin">跳躍する 11%</div>'
                  '<div class="pat-colloc pat-src-conversational">跳躍を見せる · 大きな跳躍</div>'
                  '<div class="pat-frame pat-src-conversational pat-thin">〜力</div>'
                  '<div class="pat-register">書き言葉</div>')


def _error_types():
    from app import practice_rounds
    assert tuple(name for name, _about in mcp_server.ERRORS) == practice_rounds.ERROR_TYPES
    return practice_rounds.ERROR_TYPES


def test_a_produce_round_holds_its_rules_in_code_and_its_words_without_patterns_when_none_are_built():
    """The trial's lessons are the brief's rules, never left to the AI: one word at a time, a goal and 2-4 banned
    crutch words, a precise word they know is wanted, the target never shown or hinted before they say it (checked:
    targets on every draft), meaning-only hints, two tries then shown and brought back, a pass on the word with at most
    1-2 other fixes, exactly the checked text shown, each attempt classified, and each result saved."""
    _set_up("ja")
    _write_list()

    async def calls(client):
        return await client.call_tool("surasura_practice_start", {"words": 3, "role": "coworker", "kind": "produce",
                                                                   "source": "soon"})
    state = _state()
    state.keep_rounds = lambda: True
    brief = _data(_run(state, calls))
    assert brief["round"] == {"words": 3, "role": "coworker", "kind": "produce", "source": "soon"}
    assert brief["mode"] == "chat"
    rules = " ".join(brief["rules"])
    for words in ("One word at a time", "Banned (2-4 crutch words", "a precise word for this that they know",
                  "only the banned words are banned", "Never show, spell or hint", "about meaning and use only",
                  "targets=[every round word not yet produced]", "the current word and every later one",
                  "never a later word in an earlier word's drill", 'mode="answer"', "After 2 failed tries",
                  "a retry, feedback on a miss", "leave it out of targets", "hides it again: put it back in",
                  # live testing, 2026-11-20: the line in the target language, the brief in the chat's own; a crutch
                  # word sharing the target's kanji in kana; a shown word back only at the end, the easier step first
                  "the role's line: 1-2 short sentences in the target language",
                  "a short brief in the language you talk to the learner in (never the target language; its labels too",
                  "Goal (", "Register (", "Length (1-3 sentences)", "the line and the brief together",
                  "Write a banned word in kana when it shares such a kanji", "a common kanji of the word",
                  "Bring it back only at the end of the round, after every other word: first as the easier step",
                  "a cloze (", "a choice of 2-3 words",
                  "at most 1-2 other fixes", "Show exactly the text you checked", "coworker", "丁寧語"):
        assert words in rules, words
    for error_type in _error_types():
        assert error_type in rules
    assert "results=[{word, error_type, attempt, ok}]" in rules
    assert "Bring the round's words in one at a time" not in rules      # the chat rule that would say the target
    assert all("patterns" not in w for w in brief["round_words"])       # no patterns database in the test root
    assert "never shown before the learner has produced the word" in brief["about_the_lines"]
    assert brief["next"].startswith("Write the first word's scenario now")
    # every round word in the first draft's targets, not only the first (R5: word 1's scenario never shows word 3)
    assert 'targets=["散歩", "議事録", "冒険"]' in brief["next"]
    assert state.readings["ja"] == {"散歩": "サンポ", "議事録": "ギジロク", "冒険": "ボウケン"}


def test_a_produce_round_takes_the_words_the_learner_knows_well_unless_they_pick_a_source(monkeypatch):
    asked = []

    def known(state, language, source, limit, order=None):
        asked.append(source)
        return [{"word": "跳躍", "orth": "跳躍", "reading": "チョウヤク", "kana": "チョウヤク", "lines": []}]
    monkeypatch.setattr(mcp_server, "anki_words", known)

    async def calls(client):
        return (await client.call_tool("surasura_practice_start", {"words": 1, "kind": "produce"}),
                await client.call_tool("surasura_practice_start", {"words": 1, "kind": "chat"}))
    _write_list()
    produce, chat = (_data(r) for r in _run(_state(), calls))
    assert produce["round"]["source"] == "known" and asked == ["known"]
    assert [w["word"] for w in produce["round_words"]] == ["跳躍"]
    assert chat["round"]["source"] == "soon"


def test_a_produce_round_with_no_words_says_which_source_to_take():
    async def calls(client):
        return await client.call_tool("surasura_practice_start", {"kind": "produce", "source": "top"})
    answer = _run(_state(), calls)
    assert answer.is_error and "source known" in answer.content[0].text


def test_a_produce_words_patterns_come_as_plain_lists_for_the_judge(monkeypatch):
    """The card's パターン lines, read from its HTML: particles, forms, collocations, frames, the written lean, and
    `thin` when few uses stand behind them. No database at all, or a lookup that fails: no patterns."""
    from modules.junban import patterns
    monkeypatch.setattr(patterns, "patterns_from_sources", lambda *a, **k: (PATTERNS_FIELD, None, "conversational"))
    state = _state()
    stores = [("conversational", object()), ("balanced", None)]
    assert mcp_server.patterns_of(state, "ja", "跳躍", "チョウヤク", stores) == {
        "particles": ["〜を 11%", "〜と 9%"], "forms": ["跳躍する 11%"], "collocations": ["跳躍を見せる", "大きな跳躍"],
        "frames": ["〜力"], "register": "書き言葉", "thin": True}
    assert mcp_server.patterns_of(state, "ja", "跳躍", "チョウヤク", [("conversational", None)]) is None
    assert mcp_server.patterns_of(state, "ja", "跳躍", "チョウヤク", []) is None

    def broken(*a, **k):
        raise RuntimeError("database locked")
    monkeypatch.setattr(patterns, "patterns_from_sources", broken)
    assert mcp_server.patterns_of(state, "ja", "跳躍", "チョウヤク", [("conversational", object())]) is None


def test_a_produce_rounds_brief_carries_each_words_patterns(monkeypatch):
    from modules.junban import patterns
    monkeypatch.setattr(patterns, "patterns_from_sources", lambda *a, **k: (PATTERNS_FIELD, None, "conversational"))
    monkeypatch.setattr(mcp_server, "anki_words", lambda *a: [
        {"word": "跳躍", "orth": "跳躍", "reading": "チョウヤク", "kana": "チョウヤク", "lines": []}])

    async def calls(client):
        return await client.call_tool("surasura_practice_start", {"words": 1, "kind": "produce"})
    closed = []

    class Opened:
        def close(self):
            closed.append(self)
    monkeypatch.setattr(patterns, "open_sources", lambda language: [("conversational", Opened()), ("balanced", None)])
    (word,) = _data(_run(_state(), calls))["round_words"]
    assert word["patterns"]["collocations"] == ["跳躍を見せる", "大きな跳躍"]
    assert len(closed) == 1                     # opened for the round, closed after it (R1)


def test_the_learners_answer_is_checked_for_the_round_word_by_its_round_reading_and_its_results_kept(monkeypatch):
    """Through the client, as the AI does it: the produce round remembers its words' readings, so 匂い for 臭い (におい
    in the round; the bare word reads くさい) is found by reading; a crutch word is present; a draft that says the word
    fails; and the judged attempts are kept in the round's file."""
    from app import practice_rounds
    _set_up("ja")
    monkeypatch.setattr(mcp_server, "anki_words", lambda *a: [
        {"word": "匂い", "orth": "臭い", "reading": "ニオイ", "kana": "ニオイ", "lines": []}])

    async def calls(client):
        brief = _data(await client.call_tool("surasura_practice_start", {"words": 1, "kind": "produce"}))
        save = await client.call_tool("surasura_save_round", {"round_id": brief["round_id"]})
        answer = await client.call_tool("surasura_check_text", {
            "text": "なんか変な匂いがするね。", "mode": "answer", "targets": ["臭い"], "avoid": ["香り", "変"]})
        draft = await client.call_tool("surasura_check_text", {"text": "この部屋、臭いがするね。", "targets": ["臭い"]})
        results = await client.call_tool("surasura_save_round", {"round_id": brief["round_id"], "results": [
            {"word": "臭い", "error_type": "reading_error", "attempt": 1, "ok": False, "note": "匂い"}]})
        bad = await client.call_tool("surasura_save_round", {"round_id": brief["round_id"], "results": [
            {"word": "臭い", "error_type": "spelling", "attempt": 2, "ok": False}]})
        mode = await client.call_tool("surasura_check_text", {"text": "臭い", "mode": "speech"})
        return brief, save, answer, draft, results, bad, mode
    state = _state(known_texts=(TALK, "この部屋、臭いがするね。なんか変な匂いがするね。"))
    state.keep_rounds = lambda: True
    brief, save, answer, draft, results, bad, mode = _run(state, calls)
    assert not save.is_error
    answer = _data(answer)
    assert answer["targets"][0]["how"] == "reading" and answer["targets"][0]["form"] == "匂い"
    assert [a["present"] for a in answer["avoid"]] == [False, True]
    assert _data(draft)["pass"] is False
    assert _data(results)["results_kept"] == 1
    assert bad.is_error and "error_type is one of" in bad.content[0].text
    assert mode.is_error and "answer" in mode.content[0].text
    kept = practice_rounds.load("ja", brief["round_id"])["results"]
    assert [(r["word"], r["error_type"], r["ok"]) for r in kept] == [("臭い", "reading_error", False)]


# --- Piyo-PA (our adapt of the produce rounds): the patterns databases per round, every unsaid word a target ------- #
KYOU = [{"word": "今日", "orth": "今日", "reading": "キョウ", "kana": "キョウ", "lines": []}]


def _build_patterns(ja_resources_dir, tmp_path, db_path):
    """A real パターン set built from the learner-like Japanese in tests/Test Resources/ja (its subtitles and the
    book), written where the server's first source is read: 今日 has its particles there."""
    import glob
    import shutil
    from modules.junban import patterns_build
    corpus = tmp_path / "corpus"
    corpus.mkdir(exist_ok=True)
    for path in glob.glob(os.path.join(ja_resources_dir, "*.srt")) + glob.glob(
            os.path.join(ja_resources_dir, "books", "*.txt")):
        shutil.copy(path, corpus)
    patterns_build.build(corpus_dir=str(corpus), db_path=db_path, floor=1)


def _first_source_path():
    from modules.junban import patterns, patterns_build
    return patterns_build.default_db_path("ja", patterns.sources_for("ja")[0])


def test_a_second_process_can_replace_the_patterns_database_after_a_produce_round(
        monkeypatch, ja_resources_dir, tmp_path):
    """R1: Backfill puts a rebuilt set in with os.replace, which Windows refuses while any reader holds the file. A
    produce round reads its words' patterns and lets the databases go, so another process replaces the file after the
    round, while the server (the AI app's, hours long) is still up."""
    import subprocess
    import sys
    db = _first_source_path()
    os.makedirs(os.path.dirname(db), exist_ok=True)
    _build_patterns(ja_resources_dir, tmp_path, db)
    _build_patterns(ja_resources_dir, tmp_path, db + ".new")
    monkeypatch.setattr(mcp_server, "anki_words", lambda *a: KYOU)

    async def calls(client):
        return await client.call_tool("surasura_practice_start", {"words": 1, "kind": "produce"})
    state = _state()
    server, _ = mcp_server.build(state, warm=False)

    async def go():
        async with Client(server) as client:
            brief = _data(await calls(client))
            swap = subprocess.run([sys.executable, "-c", "import os, sys; os.replace(sys.argv[1], sys.argv[2])",
                                   db + ".new", db], capture_output=True, text=True)
            return brief, swap
    brief, swap = anyio.run(go)
    assert brief["round_words"][0]["patterns"]["particles"]          # the set was read for the round
    assert swap.returncode == 0, swap.stderr


def test_a_patterns_set_built_mid_session_is_read_by_the_next_produce_round(monkeypatch, ja_resources_dir, tmp_path):
    """R2: none built at the first round (no patterns), one built before the second, the same server: read."""
    monkeypatch.setattr(mcp_server, "anki_words", lambda *a: KYOU)
    state = _state()
    server, _ = mcp_server.build(state, warm=False)

    async def go():
        async with Client(server) as client:
            first = _data(await client.call_tool("surasura_practice_start", {"words": 1, "kind": "produce"}))
            db = _first_source_path()
            os.makedirs(os.path.dirname(db), exist_ok=True)
            _build_patterns(ja_resources_dir, tmp_path, db)
            second = _data(await client.call_tool("surasura_practice_start", {"words": 1, "kind": "produce"}))
            return first, second
    first, second = anyio.run(go)
    assert "patterns" not in first["round_words"][0]
    assert second["round_words"][0]["patterns"]["particles"]


def test_a_produce_rounds_patterns_databases_are_closed_even_when_a_lookup_fails(monkeypatch):
    """A lookup that raises still lets every opened database go (the round answers, without patterns)."""
    from modules.junban import patterns
    closed = []

    class Opened:
        def close(self):
            closed.append(self)

    def broken(*a, **k):
        raise RuntimeError("database disk image is malformed")
    monkeypatch.setattr(patterns, "open_sources", lambda language: [("conversational", Opened()),
                                                                    ("balanced", Opened()), ("library", None)])
    monkeypatch.setattr(patterns, "patterns_from_sources", broken)
    monkeypatch.setattr(mcp_server, "anki_words", lambda *a: KYOU)

    async def calls(client):
        return await client.call_tool("surasura_practice_start", {"words": 1, "kind": "produce"})
    brief = _data(_run(_state(), calls))
    assert "patterns" not in brief["round_words"][0] and len(closed) == 2


def test_a_patterns_database_that_fails_to_open_leaves_none_open_before_it(monkeypatch, ja_resources_dir, tmp_path):
    """The first source opens, the second refuses (locked, a disk error): the first is closed again, so a rebuild
    replaces it at once (Windows refuses os.replace over a file a reader holds; the lens pass found it held)."""
    from modules.junban import patterns_store
    db = str(tmp_path / "patterns_ja_conversational.db")
    _build_patterns(ja_resources_dir, tmp_path, db)
    _build_patterns(ja_resources_dir, tmp_path, db + ".new")
    opened = []

    def open_store(path=None, language="ja", name=None, quiet=False):
        if opened:
            raise OSError("database is locked")
        opened.append(patterns_store.Store(db))
        return opened[-1]
    monkeypatch.setattr(patterns_store, "open_store", open_store)
    with mcp_server.patterns_open("ja") as stores:
        assert stores == []                     # the round goes on without patterns
    os.replace(db + ".new", db)                 # WinError 5 while the first store was left open


def test_word_ones_scenario_fails_when_it_shows_a_later_round_word(monkeypatch):
    """R5: the round's words are all words the learner knows, so a draft showing word 3 passes the checker's own
    rules; checked as the brief says (every word not yet produced as a target) it fails on that word."""
    monkeypatch.setattr(mcp_server, "anki_words", lambda *a: [
        {"word": w, "orth": w, "reading": r, "kana": r, "lines": []}
        for w, r in (("約束", "ヤクソク"), ("散歩", "サンポ"), ("映画", "エイガ"))])
    draft = "【friend】明日、映画を見に行こうよ。"

    async def calls(client):
        brief = _data(await client.call_tool("surasura_practice_start", {"words": 3, "kind": "produce"}))
        alone = _data(await client.call_tool("surasura_check_text", {"text": draft, "targets": ["約束"]}))
        every = _data(await client.call_tool("surasura_check_text", {"text": draft, "targets": ["約束", "散歩", "映画"]}))
        return brief, alone, every
    brief, alone, every = _run(_state(known_texts=(TALK, draft, "明日")), calls)
    assert 'targets=["約束", "散歩", "映画"]' in brief["next"]
    assert alone["pass"] is True                                   # the current word alone misses it
    assert every["pass"] is False and any("映画" in r for r in every["reasons"])


def test_the_practice_prompt_leaves_the_source_to_the_round_when_none_is_given():
    async def calls(client):
        return (await client.get_prompt("practice", {"words": "3", "role": "friend", "kind": "produce"}),
                await client.get_prompt("practice", {"words": "3", "role": "friend", "kind": "chat", "source": "top"}))
    produce, chat = _run(_state(), calls)
    assert "source=" not in produce.messages[0].content.text and 'kind="produce"' in produce.messages[0].content.text
    assert 'source="top"' in chat.messages[0].content.text


def test_a_chinese_produce_round_starts_and_checks_its_word_by_the_word_alone(monkeypatch):
    """Chinese through the server: the round starts (no patterns database here), the answer's target is found by its
    word through the card matching's Chinese branch, a banned word is present, and no reading is looked for."""
    _set_up("zh")
    monkeypatch.setattr(mcp_server, "anki_words", lambda *a: [
        {"word": "电影", "orth": "电影", "reading": "dian4 ying3", "kana": "dian4 ying3", "lines": []}])

    async def calls(client):
        brief = _data(await client.call_tool("surasura_practice_start", {"words": 1, "kind": "produce"}))
        answer = _data(await client.call_tool("surasura_check_text", {
            "text": ZH_TALK, "mode": "answer", "targets": ["电影", "冒险"], "avoid": ["明天"]}))
        return brief, answer
    brief, answer = _run(_zh_state(), calls)
    assert brief["round"]["source"] == "known" and [w["word"] for w in brief["round_words"]] == ["电影"]
    assert answer["targets"][0]["found"] is True and answer["targets"][0]["how"] == "lemma"
    assert answer["targets"][1] == {"word": "冒险", "found": False}
    assert answer["avoid"][0]["present"] is True


def test_a_produce_round_of_weak_words_starts_each_with_an_easier_step_and_suggests_known(monkeypatch):
    """Live testing, 2026-11-20: struggling words 0/3 free, known 3/3. A produce round from struggling (or today)
    says every word is weak and goes through a cloze or a choice first, and its note suggests known; a known round
    keeps the easier step for a word it had to show."""
    monkeypatch.setattr(mcp_server, "anki_words", lambda *a: [
        {"word": "受容", "orth": "受容", "reading": "ジュヨウ", "kana": "ジュヨウ", "lines": []}])

    async def calls(client):
        return (await client.call_tool("surasura_practice_start", {"words": 1, "kind": "produce",
                                                                   "source": "struggling"}),
                await client.call_tool("surasura_practice_start", {"words": 1, "kind": "produce"}))
    weak, known = (_data(r) for r in _run(_state(), calls))
    weak_rules, known_rules = " ".join(weak["rules"]), " ".join(known["rules"])
    assert "Every word in this round is a weak one" in weak_rules and "every word here, and" in weak_rules
    assert "source known" in weak["note"]
    assert "Every word in this round is a weak one" not in known_rules and "note" not in known
    assert "a word you had to show) goes through an easier step first" in known_rules
    # live round 20261121-203357: a free drill right after its choice was too easy (受容 passed trivially), and 反省
    # fit ＿＿した as well as the target — the free drills come at the round's end, the distractors clearly wrong
    for rules in (weak_rules, known_rules):
        assert ("Do the easier step for every weak word first, in order; then their free drills, in the same order, "
                "at the end of the round") in rules
        assert "A distractor must be clearly wrong in the gap" in rules and "never a word that fits it too" in rules
        assert "best of another part of speech" in rules
        assert "then a new free drill (a new goal, new banned words) as the round's last" in rules


# --- produce: fresh words each round (live testing, 2026-11-21: the same three known words three rounds running) ---- #
def _rows(*words):
    return [{"word": w, "orth": w} for w in words]


def _names(rows):
    return [r["word"] for r in rows]


def test_a_produce_round_leaves_out_words_passed_lately_puts_missed_ones_first_and_fills_from_the_rest():
    import random
    rows = _rows("俳優", "跳躍", "トロール", "受容", "従属", "冒険")
    order = mcp_server.fresh_order(rows, 3, passed={"俳優", "跳躍", "トロール"}, missed={"従属"},
                                   rng=random.Random(1))
    assert order[0]["word"] == "従属"                                   # missed: first
    assert set(_names(order[:3])) == {"従属", "受容", "冒険"}
    assert _names(order[3:]) == ["俳優", "跳躍", "トロール"]             # passed: last, so never short of words
    # every word passed: the round still gets its words, in the source's order
    assert _names(mcp_server.fresh_order(rows[:3], 2, passed={"俳優", "跳躍", "トロール"}, missed=set()))[:2] == [
        "俳優", "跳躍"]


def test_two_produce_rounds_in_a_row_differ_and_keep_the_sources_order_as_weight():
    """Drawn from the first POOL × n by the source's order as weight: rounds vary, each set keeps the source's order,
    and the first word (a leech, in struggling) is drawn most often."""
    import random
    rows = _rows(*[f"語{i}" for i in range(20)])
    rng = random.Random(7)
    sets = [tuple(_names(mcp_server.fresh_order(rows, 3, set(), set(), rng=rng)[:3])) for _ in range(300)]
    assert len(set(sets)) > 10
    position = {r["word"]: i for i, r in enumerate(rows)}
    assert all(list(s) == sorted(s, key=position.get) for s in sets)
    assert all(position[w] < 3 * mcp_server.POOL for s in sets for w in s)
    counts = {w: sum(w in s for s in sets) for w in position}
    assert counts["語0"] == max(counts.values()) and counts["語0"] > counts["語8"]
