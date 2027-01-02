"""Piyo's hooks for Claude Code (PIYO-FLUENT s3, 2026-12-13; after Fluent's hooks, github.com/m98/fluent, MIT — the
ideas, none of their text; every word PROVISIONAL): `surasura-cli piyo-hook <event>` reads the hook's JSON on stdin
and answers on stdout, as Claude Code's hooks expect. A plugin Surasura writes into its own data folder (`write_plugin`,
the install's local data folder's piyo-plugin/: User Files is the learner's) points Claude Code at it; Settings →
Connections' Claude Code setup gives the commands that add it to Piyo's folder only (`--scope project` there: the
practice/ folder of the language the setup was copied in). Surasura never edits Claude Code's own settings.

Piyo's folder (ADAPT-991): session-start, pre-compact and session-end act only in a session opened in a language's
practice/ folder (or a folder in it), the hook's `cwd` (`in_piyo_folder`): an app whose plugins reach every project
(Codex's) never greets, reports or backs up in another one.

- session-start: one line of the learner's day (streak, minutes against the goal, reviews due), or how to set up Piyo.
- prompt: in a Piyo conversation only, a one-line reminder that an exercise ends at its question.
- stop: in a Piyo conversation only, a message whose last paragraph shows an answer still open (a round word not yet
  answered in a cloze, produce or review round, or the answer of the newest prompt check) is blocked once, with what
  to do: void the item, save no result for it, pose another.
- pre-tool: an edit of a file in a Surasura practice/ folder (Write, Edit, MultiEdit, NotebookEdit), or a shell command
  that writes there, is denied: Piyo's files are written through its tools. A listening round's player
  (surasura_listening_status play=true) is denied until the learner's latest message is "ready": the instructions
  come first, the audio when they say so. So is a voice tool of the AI's own (speak, say, read_aloud, tts,
  open_reader) in the turn that set up a round or checked a reading, the learner's "ready" aside: a reading round
  heard instead of read is described first and voiced when they say so. A `speak` with `play` false (the audio only
  written to a file, as the phone's packs are voiced on the PC) passes: no one hears it.
- pre-compact and session-end: a copy of practice/ (precompact-<time>/, the newest 5 kept; the day's dated one).

Every event is silent outside what it is for, and a failure anywhere is logged and answered with nothing (exit 0):
a hook must never stop the learner's AI. The data lives where the server keeps it (practice_rounds.folder).
`tests/test_piyo_hooks.py`.
"""
import hashlib
import json
import logging
import os
import re
import sys

log = logging.getLogger(__name__)
LANGUAGES = ("ja", "zh")
EVENTS = ("session-start", "prompt", "stop", "pre-tool", "pre-compact", "session-end")
PIYO_TOOLS = ("surasura_practice_start", "surasura_today")
OPEN_KINDS = ("cloze", "produce", "review", "dictation")   # the kinds whose round words stay hidden until answered (a workout shows
                                              # its words on purpose: its warm-up asks what one means)
PRECOMPACT_KEPT = 5
# the tools the pre-tool guard reads: Claude Code's, then Codex's (its patch tool and shell tools; names per its docs,
# untested in Codex itself)
EDIT_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
SHELL_TOOLS = ("Bash", "PowerShell", "shell", "exec_command", "local_shell", "unified_exec")
PATCH_TOOLS = ("apply_patch",)
PLAYER = "surasura_listening_status"             # its play=true opens the round's audio in the learner's player
PLAYER_MATCHER = r"mcp__.*__" + PLAYER            # any name the learner's app gives Surasura's server
# a voice tool of the AI's own (Irodori's speak and reader window, another TTS server's): no Surasura tool
VOICE_TOOLS = ("speak", "say", "read_aloud", "tts", "text_to_speech", "open_reader")
VOICE_MATCHER = r"mcp__.*__(?:" + "|".join(VOICE_TOOLS) + ")"
# the learner's go-ahead for the audio: their whole message, give or take its end (the rules ask for "ready")
_READY = re.compile(r"(?:(?:i'?m|i am) )?ready|redo|klar|レディ|準備(?:ok|オーケー|できた|できました|完了)|"
                    r"(?:准备|準備)?好了", re.I)
_PATCH_FILE = re.compile(r"^\*\*\* (?:Add|Update|Delete) File: (.+)$|^\*\*\* Move to: (.+)$", re.M)
PLUGIN = "piyo-plugin"
MARKER = "made-by-surasura.txt"
MARKER_TEXT = ("Surasura made this folder (Piyo's hooks for Claude Code) and writes it again when its install moves. "
               "Delete this file to keep your own changes: Surasura then leaves the folder alone.\n")
REMINDER = ("[Piyo] If your next message poses an exercise, end it at the question: no answer, no hint of it, nothing "
            "after it.")
BLOCK = ("ANSWER SHOWN: the end of your message shows {what} — an answer the learner hasn't given yet. That item is "
         "spent: tell them in a line it doesn't count, save no result for it, and pose a different item, ending at "
         "its question. Keep the answer to yourself.")
NOT_READY = ("Not yet: the learner hasn't typed ready. If you haven't, tell them how the round goes, ask them to type "
             "ready when they are set, and end your message there; open the player once they have.")
VOICE_NOT_READY = ("Not yet: a round's text is voiced only once the learner has typed ready. Tell them in a few lines "
                   "how the round goes (they listen first, the text stays hidden, questions after), ask them to type "
                   "ready, and end your message there; once they have, voice it and say only one short line.")
DENY = ("Piyo's files in {folder} are written only through Surasura's tools (surasura_save_round, surasura_profile): "
        "a direct change could break the learner's rounds, reviews or profile. Use the tools instead.")
# A shell command that writes: one of these verbs in the same part of the command (split at ; && || |) as a
# practice/ path, or a redirect into one. The short PowerShell aliases count only where a part starts.
_WRITES = re.compile(r"(\bsed\s+(-\w*\s+)*-i|\brm\b|\bmv\b|\bcp\b|\btee\b|\btruncate\b|\brmdir\b|\berase\b|"
                     r"\bxcopy\b|\brobocopy\b|\bgit\s+(checkout|restore|clean)\b|\bunzip\b|\btar\s+-?x|"
                     r"Remove-Item|Set-Content|Add-Content|Clear-Content|Out-File|Move-Item|Rename-Item|New-Item|"
                     r"Copy-Item|Expand-Archive|WriteAll|\.write\(|json\.dump\()", re.I)
_ALIASES = re.compile(r"^\s*(?:&\s*)?(del|copy|move|ren|ri|rni|sc|ac|clc|cpi|mi|ni|rm|cp|mv)\b", re.I)
_PARTS = re.compile(r"&&|\|\||[;|\n]")
_REDIRECT = re.compile(r">{1,2}\s*(?:\"([^\"]+)\"|'([^']+)'|([^\s|;&<>]+))")
# Fluent's structure checks, for a message written its way: a bold prompt line, then nothing after it
_TERMINATOR = re.compile(r"^[ \t]*\*\*(?:(?:Type|Write)\b[^*\n]*|Answer[ \t]+\w[^*\n]*)\*\*[^\w\n]*$", re.M)
_ANSWER_KEY = re.compile(r"^[ \t]*\**[ \t]*(?:answer|correct answer|answer key|expected|答案|正确答案|正解|答え)"
                         r"[ \t]*\**[ \t]*[:：]", re.I | re.M)
_KANA = re.compile(r"[぀-ヿ]+\Z")


# --- where Piyo's files are --------------------------------------------------------------------------------- #
def practice_folders():
    """Each language's practice/ folder that is there -> [(language, folder)]."""
    from app import practice_rounds
    out = []
    for language in LANGUAGES:
        try:
            path = practice_rounds.folder(language)
        except Exception:
            continue
        if os.path.isdir(path):
            out.append((language, path))
    return out


def in_piyo_folder(payload):
    """Whether the hook's session runs in Piyo's folder: its `cwd` a language's practice/ folder or one inside it. No
    cwd -> no."""
    cwd = payload.get("cwd")
    return bool(cwd) and isinstance(cwd, str) and _inside(cwd, practice_folders()) is not None


def _forms(path):
    """A folder as a command may write it: its own form, with / for \\, and Git Bash's /c/… form; lowercase."""
    plain = os.path.normcase(os.path.abspath(path)).replace("\\", "/").lower().rstrip("/")
    forms = {plain}
    if re.match(r"[a-z]:/", plain):
        forms.add("/" + plain[0] + plain[2:])
    return forms


def _inside(path, folders):
    path = re.sub(r"^/([a-zA-Z])/", r"\1:/", str(path))       # Git Bash's /c/… is C:/…
    try:
        target = os.path.normcase(os.path.abspath(os.path.expanduser(path)))
    except (TypeError, ValueError):
        return None
    for _language, folder in folders:
        root = os.path.normcase(os.path.abspath(folder))
        if target == root or target.startswith(root + os.sep):
            return folder
    return None


# --- the transcript ----------------------------------------------------------------------------------------- #
def _entries(transcript_path):
    try:
        with open(transcript_path, encoding="utf-8", errors="replace") as f:   # a bad byte spoils one line only
            for line in f:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if isinstance(entry, dict):
                    entry = _from_codex(entry) if entry.get("type") == "response_item" else entry
                    if entry:
                        yield entry
    except (OSError, TypeError):
        return


def _codex_output(output):
    """A Codex tool result's text: a string as it is; an MCP result ({"content": [...]}, or its structuredContent)
    as the text Claude Code's transcript would hold."""
    if isinstance(output, str):
        try:
            parsed = json.loads(output)
        except ValueError:
            return output
        if not isinstance(parsed, dict) or "round" in parsed:
            return output
        output = parsed
    if isinstance(output, dict):
        if isinstance(output.get("structuredContent"), dict):
            return json.dumps(output["structuredContent"], ensure_ascii=False)
        content = output.get("content")
        if isinstance(content, list):
            return "".join(c.get("text", "") for c in content if isinstance(c, dict))
        if isinstance(content, str):
            return _codex_output(content)
        return json.dumps(output, ensure_ascii=False)
    return ""


def _from_codex(entry):
    """A Codex rollout line (its transcript; not a stable format, its docs say) as the entry Claude Code's transcript
    has: an assistant message, a tool call or a tool result -> that entry; anything else -> None (left out)."""
    item = entry.get("payload")
    if not isinstance(item, dict):
        return None
    kind = item.get("type")
    if kind == "message" and item.get("role") in ("assistant", "user"):
        text = "".join(c.get("text", "") for c in item.get("content") or [] if isinstance(c, dict))
        return {"type": item["role"], "message": {"content": [{"type": "text", "text": text}]}}
    if kind in ("function_call", "custom_tool_call"):
        given = item.get("arguments", item.get("input"))
        if isinstance(given, str):
            try:
                given = json.loads(given)
            except ValueError:
                given = {"input": given}
        return {"type": "assistant", "message": {"content": [{
            "type": "tool_use", "id": item.get("call_id"), "name": item.get("name"),
            "input": given if isinstance(given, dict) else {}}]}}
    if kind in ("function_call_output", "custom_tool_call_output"):
        return {"type": "user", "message": {"content": [{
            "type": "tool_result", "tool_use_id": item.get("call_id"), "content": _codex_output(item.get("output"))}]}}
    return None


def _blocks(entry):
    content = (entry.get("message") or {}).get("content")
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


def _tool(name):
    """A tool_use's Surasura tool name (mcp__surasura__surasura_save_round -> surasura_save_round), else ''."""
    last = str(name or "").split("__")[-1]
    return last if last.startswith("surasura_") else ""


def piyo_conversation(transcript_path):
    """Whether this conversation used Piyo: a surasura_practice_start or surasura_today call in it."""
    for entry in _entries(transcript_path):
        if entry.get("type") == "assistant" and any(
                b.get("type") == "tool_use" and _tool(b.get("name")) in PIYO_TOOLS for b in _blocks(entry)):
            return True
    return False


def _result_text(block):
    content = block.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(c.get("text", "") for c in content if isinstance(c, dict))
    return ""


def open_answers(transcript_path):
    """The answers the learner hasn't given yet: the newest round's words (a cloze, produce, review or workout round) not
    yet in a saved result, and the answers of the newest prompt check since the last saved result."""
    calls, words, answered, prompt, dictating, spoken = {}, [], set(), [], False, []
    for entry in _entries(transcript_path):
        for block in _blocks(entry):
            if block.get("type") == "tool_use":
                name, given = _tool(block.get("name")), block.get("input") or {}
                calls[block.get("id")] = name
                if name == "surasura_check_text" and given.get("mode") == "prompt":
                    prompt = [str(a) for a in given.get("answers") or [] if isinstance(a, str)]
                elif name == "surasura_listening_round" and dictating:      # a dictation's lines are its answers
                    lines = given.get("lines")
                    spoken = [str(x) for x in (lines.splitlines() if isinstance(lines, str) else lines or [])
                              if isinstance(x, str) and x.strip()]
                elif name == "surasura_save_round" and given.get("results"):
                    for result in given["results"] if isinstance(given["results"], list) else []:
                        if isinstance(result, dict):
                            answered.add(str(result.get("word", "")))
                            answered.add(str(result.get("review", "")))
                    prompt = []
            elif block.get("type") == "tool_result" and calls.get(block.get("tool_use_id")) == "surasura_practice_start":
                try:
                    brief = json.loads(_result_text(block))
                except ValueError:
                    continue                    # a refused start: the round before it still holds
                if not isinstance(brief, dict) or "round" not in brief:
                    continue
                kind = (brief.get("round") or {}).get("kind")
                dictating = kind == "dictation"
                words = [w.get("word") for w in brief.get("round_words") or [] if isinstance(w, dict)
                         ] if kind in OPEN_KINDS else []
                answered, prompt, spoken = set(), [], []
    # a dictation's lines are in its round words' order: a line goes once its word has a saved result
    lines = [line for n, line in enumerate(spoken) if n >= len(words) or words[n] not in answered]
    return [w for w in words if w and w not in answered] + prompt + lines


def _last_text(transcript_path):
    text = ""
    for entry in _entries(transcript_path):
        if entry.get("type") == "assistant":
            chunk = "".join(b.get("text", "") for b in _blocks(entry) if b.get("type") == "text")
            if chunk.strip():
                text = chunk
    return text


def _learner_said(transcript_path):
    """The learner's latest message (a tool's result or the app's own note is none), or ''."""
    said = ""
    for entry in _entries(transcript_path):
        if entry.get("type") != "user" or entry.get("isMeta"):
            continue
        content = (entry.get("message") or {}).get("content")
        text = content if isinstance(content, str) else "".join(
            b.get("text", "") for b in _blocks(entry) if b.get("type") == "text")
        if text.strip():
            said = text
    return said


def _set_up_this_turn(transcript_path):
    """Whether this turn (since the learner's latest message) started a round or checked a reading: its text is new."""
    set_up = False
    for entry in _entries(transcript_path):
        if entry.get("type") == "user" and not entry.get("isMeta"):
            content = (entry.get("message") or {}).get("content")
            if (content if isinstance(content, str) else "".join(
                    b.get("text", "") for b in _blocks(entry) if b.get("type") == "text")).strip():
                set_up = False
        elif entry.get("type") == "assistant":
            for block in _blocks(entry):
                if block.get("type") != "tool_use":
                    continue
                name, given = _tool(block.get("name")), block.get("input") or {}
                if name == "surasura_practice_start" or (
                        name == "surasura_check_text" and isinstance(given, dict) and given.get("mode") == "reading"):
                    set_up = True
    return set_up


def _voice(name):
    """Whether a tool is a voice tool of the AI's own (an MCP server's, not Surasura's)."""
    name = str(name or "")
    return name.startswith("mcp__") and not _tool(name) and name.split("__")[-1] in VOICE_TOOLS


def _to_a_file(name, given):
    """A voice tool's `speak` that only writes the audio to a file (`play` false): nothing is heard, so no ready."""
    return (str(name).split("__")[-1] == "speak" and isinstance(given, dict)
            and given.get("play") in (False, "false", "False"))


def ready(text):
    """Whether the learner's message says they're ready for the audio."""
    return _READY.fullmatch(text.strip().rstrip(" !！.。~〜…").strip()) is not None


def _shows(text, answer):
    """Whether `text` shows `answer`: a word of the learner's language as written; a meaning in another language as a
    whole word. Too short to tell (a particle, a 1-2 kana reading, a 1-2 letter word) -> never: the server's prompt
    check (surasura_check_text mode prompt) reads those properly."""
    answer = answer.strip()
    if len(answer) < 2 or (_KANA.match(answer) and len(answer) < 3):
        return False
    if re.match(r"[A-Za-z]", answer):
        return len(answer) >= 3 and re.search(r"\b" + re.escape(answer) + r"\b", text, re.I) is not None
    return answer in text


def find_leak(text, answers):
    """What in the message leaks an answer -> a few words, or None. Fluent's checks on its own prompt line (anything
    after it, two of them, an answer-key line before it), then Piyo's: the last paragraph — where an exercise ends —
    showing an open answer."""
    if not answers:
        return None                         # no exercise open: a summary or feedback is never held back
    terms = list(_TERMINATOR.finditer(text))
    if len(terms) > 1:
        return "two exercise prompts"
    if terms:
        if text[terms[0].end():].strip():
            return "text after the prompt line"
        if _ANSWER_KEY.search(text[:terms[0].start()].split("\n#")[-1]):
            return "an answer line above the prompt"
    paragraphs = [p for p in re.split(r"\n\s*\n", text.strip()) if p.strip()]
    last = paragraphs[-1] if paragraphs else ""
    for answer in answers:
        if _shows(last, answer):
            return f"「{answer.strip()}」"
    return None


# --- the events --------------------------------------------------------------------------------------------- #
def _keeps():
    from app import practice_rounds
    from app.cli import verbs
    return practice_rounds.keeps(verbs.settings())


def _language():
    from app.cli import verbs
    return verbs.language(None, verbs.settings())


def _codex(payload):
    """Whether Codex runs this hook: it sets PLUGIN_ROOT beside Claude Code's CLAUDE_PLUGIN_ROOT, and its transcript
    is a rollout-….jsonl."""
    path = str(payload.get("transcript_path") or "")
    return bool(os.environ.get("PLUGIN_ROOT")) or os.path.basename(path).startswith("rollout-")


def session_start(payload):
    if not in_piyo_folder(payload):
        return ""                               # another project's session: Piyo says nothing, writes nothing
    from app import practice_reviews, practice_rounds
    language = _language()
    try:
        view = practice_rounds.profile(language)
    except ValueError:
        view = {}
    if practice_rounds.missing(view) and not view:
        return "[Piyo] Piyo isn't set up yet: say \"set up Piyo\" (or use the prompt Set up Piyo) to start.\n"
    if not _keeps():
        return "[Piyo] Keeping practice rounds is off in Surasura, so Piyo keeps no progress or reviews.\n"
    seen = practice_rounds.progress(language)            # every round: the streak is never cut short
    try:
        due = practice_reviews.queue(language)["today"]
    except ValueError:
        due = 0
    parts = [f"🔥 {seen['days_in_a_row']} days in a row"]
    minutes = seen.get("minutes") or {}
    if view.get("daily_minutes"):
        parts.append(f"{minutes.get('today', 0)}/{view['daily_minutes']} min today")
    parts.append(f"📅 {due} review{'s' * (due != 1)} due")
    from app import practice_insights
    try:
        pace = practice_insights.pace(language) or {}
    except Exception:
        pace = {}
    if pace.get("status") in ("a_little_behind", "behind"):
        parts.append(f"behind your plan: +{pace.get('add_per_day', 0)} min a day catches up")
    elif pace.get("status") == "on_track":
        parts.append("on track")
    report = practice_insights.weekly_report(language)
    lines = [f"[Piyo] {'Welcome back, ' + view['name'] if view.get('name') else 'Welcome back'}: "
             + " · ".join(parts) + (". Say \"learn with Piyo\" to start today's practice." if _codex(payload) else
                                   ". Type /piyo:learn (or say \"learn with Piyo\") to start today's practice.")]
    if report:
        lines.append(f"[Piyo] Last week's report is in practice/sessions/{os.path.basename(report)}.")
    for other in LANGUAGES:
        if other != language:
            try:
                n = practice_reviews.queue(other)["today"]
            except (ValueError, OSError):
                n = 0
            if n:
                lines.append(f"[Piyo] {other}: {n} review{'s' * (n != 1)} due too.")
    return "\n".join(lines) + "\n"


def prompt_reminder(payload):
    return REMINDER + "\n" if piyo_conversation(payload.get("transcript_path")) else ""


def stop_guard(payload):
    if payload.get("stop_hook_active"):
        return ""                               # asked once already: never a loop
    transcript = payload.get("transcript_path")
    if not transcript or not piyo_conversation(transcript):
        return ""
    last = payload.get("last_assistant_message")         # Codex gives it; Claude Code's is the transcript's last
    last = last if isinstance(last, str) and last.strip() else _last_text(transcript)
    leak = find_leak(last, open_answers(transcript))
    return json.dumps({"decision": "block", "reason": BLOCK.format(what=leak)}, ensure_ascii=False) if leak else ""


def _deny(reason):
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                              "permissionDecisionReason": reason}}, ensure_ascii=False)


def pre_tool_guard(payload):
    name, given = str(payload.get("tool_name") or ""), payload.get("tool_input") or {}
    if _tool(name) == PLAYER:
        if isinstance(given, dict) and given.get("play") in (True, "true", "True", 1):
            return "" if ready(_learner_said(payload.get("transcript_path"))) else _deny(NOT_READY)
        return ""
    if _voice(name):
        if _to_a_file(name, given):                 # heard by no one now: a voice for a phone pack
            return ""
        transcript = payload.get("transcript_path")
        return _deny(VOICE_NOT_READY) if _set_up_this_turn(transcript) and not ready(_learner_said(transcript)) else ""
    folders = practice_folders()
    if not folders:
        return ""
    if not isinstance(given, dict):
        given = {"command": given} if name not in PATCH_TOOLS else {"input": given}
    hit = None
    if name in EDIT_TOOLS:
        hit = _inside(given.get("file_path") or given.get("notebook_path") or "", folders)
    elif name in PATCH_TOOLS:                       # Codex: every file a patch adds, changes, deletes or moves to
        cwd = str(payload.get("cwd") or "")
        for text in _strings(given):
            for found in _PATCH_FILE.findall(text):
                path = (found[0] or found[1]).strip()
                hit = _inside(os.path.join(cwd, path) if cwd and not os.path.isabs(path) else path, folders)
                if hit:
                    break
            if hit:
                break
    elif name in SHELL_TOOLS:
        command = given.get("command") or given.get("cmd") or ""
        if isinstance(command, (list, tuple)):      # Codex gives argv: ["bash", "-lc", "…"]
            command = " ".join(str(c) for c in command)
        command = str(command)
        for part in _PARTS.split(command):
            flat = part.replace("\\", "/").lower()
            for _language, folder in folders:
                if not any(form in flat for form in _forms(folder)):
                    continue
                targets = [t for found in _REDIRECT.findall(part) for t in found if t and _inside(t, folders)]
                if targets or _WRITES.search(part) or _ALIASES.match(part):
                    hit = folder
                    break
            if hit:
                break
    return _deny(DENY.format(folder=os.path.basename(hit) + "/")) if hit else ""   # its name: never the full path


def _strings(value):
    """Every string inside a tool's input, however nested."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, (list, tuple)):
        for v in value:
            yield from _strings(v)


def pre_compact(payload):
    if not in_piyo_folder(payload):
        return ""
    from app import practice_rounds
    import shutil
    from datetime import datetime
    saved = []
    for language, folder in practice_folders():
        if practice_rounds.backup_to(language, "precompact-" + datetime.now().strftime("%Y%m%d-%H%M%S")):
            saved.append(language)
        backups = os.path.join(folder, practice_rounds.BACKUPS)
        if not os.path.isdir(backups):
            continue                                    # nothing kept there yet: the next language still gets its copy
        older = sorted(n for n in os.listdir(backups) if n.startswith("precompact-") and not n.endswith(".part"))
        for name in older[:-PRECOMPACT_KEPT]:           # the newest few kept: one bad state never replaces them all
            shutil.rmtree(os.path.join(backups, name), ignore_errors=True)
    return "[Piyo] Practice files backed up before compacting.\n" if saved else ""


def session_end(payload):
    if not in_piyo_folder(payload):
        return ""
    from app import practice_rounds
    for language, _folder in practice_folders():
        practice_rounds.backup_today(language)
    return ""


HANDLERS = {"session-start": session_start, "prompt": prompt_reminder, "stop": stop_guard,
            "pre-tool": pre_tool_guard, "pre-compact": pre_compact, "session-end": session_end}


def handle(event, payload):
    """One hook event -> (what to print, exit code). Never raises: a failure is logged and answered with nothing."""
    if event not in HANDLERS:
        return "", 2
    try:
        return HANDLERS[event](payload if isinstance(payload, dict) else {}), 0
    except Exception:
        log.exception("piyo-hook %s failed", event)
        return "", 0


def main(argv, stdin=None, stdout=None):
    """`surasura-cli piyo-hook <event>`: the hook's JSON on stdin, the answer on stdout -> the exit code."""
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    if not argv or argv[0] not in HANDLERS:
        sys.stderr.write(f"surasura-cli piyo-hook: one of {', '.join(EVENTS)}\n")
        return 2
    try:
        raw = stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
    except (ValueError, OSError, UnicodeDecodeError):
        payload = {}
    text, code = handle(argv[0], payload)
    if text:
        try:
            stdout.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
        stdout.write(text)
        stdout.flush()
    return code


# --- the plugin Claude Code installs -------------------------------------------------------------------------- #
def hook_command(command=None):
    """The shell line that runs `surasura-cli piyo-hook` for this install (mcp_server.server_command's program):
    the program by its full path with / (Claude Code runs hooks in a POSIX shell on Windows too); a source checkout
    with its PYTHONPATH in front."""
    from app.cli import mcp_server
    exe, args, env = command or mcp_server.server_command()
    head = '"' + exe.replace("\\", "/") + '"'
    if args[:2] == ["-m", "app.cli"]:
        head += " -m app.cli"
    prefix = "".join(f'{k}="{v.replace(chr(92), "/")}" ' for k, v in env.items())
    return prefix + head + " piyo-hook"


def plugin_version(files):
    """Claude Code and Codex keep an installed plugin by its version: a new one only when its files changed (their
    `update`), the CLI command its hooks run among them."""
    return "1.0.0-" + hashlib.sha256(json.dumps(files, sort_keys=True).encode("utf-8")).hexdigest()[:8]


def plugin_files(line):
    """{relative path: text} of the plugin for `line` (hook_command's)."""
    from app.practice import NAME
    def run(event, timeout=10):
        return [{"hooks": [{"type": "command", "command": f"{line} {event}", "timeout": timeout}]}]
    hooks = {"hooks": {
        "SessionStart": run("session-start", 15),
        "UserPromptSubmit": run("prompt"),
        "Stop": run("stop"),
        "PreToolUse": [{"matcher": "|".join(EDIT_TOOLS + SHELL_TOOLS + PATCH_TOOLS + (PLAYER_MATCHER, VOICE_MATCHER)),
                        "hooks": [{"type": "command", "command": f"{line} pre-tool", "timeout": 10}]}],
        "PreCompact": run("pre-compact", 15),
        "SessionEnd": run("session-end", 15)}}
    from app import piyo_skills
    about = (f"{NAME}: /piyo:learn and the other practice commands, and the hooks: the day at a session's start, the "
             "answer-leak guard, Piyo's files kept to its tools, backups.")
    files = {"piyo/hooks/hooks.json": json.dumps(hooks, indent=2, ensure_ascii=False), **piyo_skills.skill_files()}
    version = plugin_version(files)
    return {
        ".claude-plugin/marketplace.json": json.dumps({"name": "surasura", "owner": {"name": "Surasura"},
                                                       "plugins": [{"name": "piyo", "source": "./piyo",
                                                                    "description": about}]}, indent=2),
        "piyo/.claude-plugin/plugin.json": json.dumps({"name": "piyo", "version": version, "description": about,
                                                       "author": {"name": "Surasura"}}, indent=2),
        # Codex (developers.openai.com/plugins/build/plugins): the same skills and hooks, its own manifest and
        # marketplace (`codex plugin marketplace add <this folder>`); its hooks are reviewed with /hooks before they run
        ".agents/plugins/marketplace.json": json.dumps({
            "name": "surasura", "interface": {"displayName": "Surasura"},
            "plugins": [{"name": "piyo", "source": {"source": "local", "path": "./piyo"},
                         "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
                         "category": "Education"}]}, indent=2),
        "piyo/.codex-plugin/plugin.json": json.dumps({"name": "piyo", "version": version, "description": about,
                                                      "author": {"name": "Surasura"}, "skills": "./skills/"},
                                                     indent=2),
        **files,
        MARKER: MARKER_TEXT,
    }


def plugin_folder():
    """The plugin's folder: this install's own local data folder (it names this install's program), never User Files
    (the learner's data)."""
    from app.path_utils import get_local_data_path
    return os.path.join(get_local_data_path(), PLUGIN)


def write_plugin(command=None):
    """Write the plugin into Surasura's own folder (`plugin_folder`) -> the folder; None when the folder is
    there without Surasura's marker (the learner's own: left alone). A file is written only when it would change."""
    from app.anki_sync import _atomic_write_bytes
    root = plugin_folder()
    if os.path.isdir(root) and os.listdir(root) and not os.path.isfile(os.path.join(root, MARKER)):
        return None
    for rel, text in plugin_files(hook_command(command)).items():
        path = os.path.join(root, *rel.split("/"))
        data = (text if text.endswith("\n") else text + "\n").encode("utf-8")
        try:
            with open(path, "rb") as f:
                if f.read() == data:
                    continue
        except OSError:
            pass
        os.makedirs(os.path.dirname(path), exist_ok=True)
        _atomic_write_bytes(path, data)
    return root


DESKTOP_ZIP = "piyo-desktop.zip"


def write_desktop_skill():
    """Claude Desktop's skill (`piyo_skills.desktop_skill_text`) as a zip to upload, in Surasura's plugin folder ->
    its path; None when the folder isn't Surasura's. Written atomically, only when it would change."""
    import io
    import zipfile
    from app import piyo_skills
    from app.anki_sync import _atomic_write_bytes
    root = plugin_folder()
    if os.path.isdir(root) and os.listdir(root) and not os.path.isfile(os.path.join(root, MARKER)):
        return None
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        info = zipfile.ZipInfo("piyo/SKILL.md", date_time=(2026, 1, 1, 0, 0, 0))   # fixed: same text, same bytes
        z.writestr(info, piyo_skills.desktop_skill_text().encode("utf-8"), zipfile.ZIP_DEFLATED)
    data = buf.getvalue()
    path = os.path.join(root, DESKTOP_ZIP)
    try:
        with open(path, "rb") as f:
            if f.read() == data:
                return path
    except OSError:
        pass
    os.makedirs(root, exist_ok=True)
    if not os.path.isfile(os.path.join(root, MARKER)):
        _atomic_write_bytes(os.path.join(root, MARKER), MARKER_TEXT.encode("utf-8"))
    _atomic_write_bytes(path, data)
    return path
