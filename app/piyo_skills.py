"""Piyo's skills for Claude Code (PIYO-FLUENT s4, 2026-12-13; after Fluent's commands, github.com/m98/fluent, MIT — the
idea and the command names, none of its text; every word PROVISIONAL): /piyo:learn, /piyo:writing… in the plugin
Surasura writes (piyo_hooks.plugin_files). Each is thin on purpose: it names the Surasura tool to call and says to
follow what the tool returns, so the rules live in one place (app/cli/mcp_server.py) and Piyo works the same in an
MCP client with no plugins. A skill that starts a session is only ever started by the learner (Fluent's rule: a
20-minute session never begins by itself)."""

import json

# name -> (description, started by the learner only, what to do)
SKILLS = {
    "learn": (
        "Piyo's day screen: a greeting, the learner's status (streak, reviews due, focus, level) and a menu of what "
        "to practise today, then the round they pick. Started only when the learner types /piyo:learn.",
        True,
        "1. Call surasura_today.\n"
        "2. Show its `screen` exactly as it is, character for character, as its `how_to_use` says. Start nothing "
        "until they pick.\n"
        "3. Make the picked number's `call` from `menu` and follow the rules that call returns, on its `screens`, one "
        "exercise at a time.\n"
        "4. At the round's end save it as those rules say (surasura_save_round, done=true) and close on its "
        "`close_screen`."),
    "writing": (
        "A writing round with Piyo: a short task (a message, an email, a diary entry) matched to the learner, then "
        "corrected mistake by mistake. Started only when the learner types /piyo:writing.",
        True,
        "Call surasura_practice_start(kind=\"write\") and follow the rules it returns; a task or topic they named "
        "is the task."),
    "speaking": (
        "A typed conversation with Piyo in a role (friend, coworker, boss, shopkeeper, senpai…), the learner's words "
        "woven in, short feedback after each reply. Started only when the learner types /piyo:speaking.",
        True,
        "Call surasura_practice_start(kind=\"chat\") with the role they named (friend, coworker, boss, customer, "
        "senpai, kohai, shopkeeper, teacher, child); none named: friend, and say in a line they can pick another. "
        "Follow the rules it returns."),
    "vocab": (
        "Word drills with Piyo on the learner's own Anki words: what a word means in their line, the word left out of "
        "a line, or saying the word themselves. Started only when the learner types /piyo:vocab.",
        True,
        "Pick the kind from what they said: what a word means → kind \"recognize\"; fill the gap → \"cloze\"; say the "
        "words themselves → \"produce\". Nothing said: ask in one line which, with cloze as the default. Source: the "
        "one they named (struggling, today, soon, known), else the kind's default. Call surasura_practice_start with "
        "them and follow the rules it returns. Anki keeps the words' schedule: Piyo never changes their cards."),
    "reading": (
        "Reading with Piyo: a short story with the learner's words and questions on it, or a quiz on lines from their "
        "own shows and books. Started only when the learner types /piyo:reading.",
        True,
        "A story (the default) → surasura_practice_start(kind=\"reading\"); a quiz on their own lines → kind=\"quiz\". "
        "Use the source, title or number of words they named. Follow the rules it returns."),
    "review": (
        "Piyo's spaced review: the learner's own past mistakes that are due again, each as a fresh exercise, "
        "rescheduled by how it went. Started only when the learner types /piyo:review.",
        True,
        "Call surasura_practice_start(kind=\"review\") and follow the rules it returns, on its `screens`. If nothing "
        "is due, show the screen its answer gives."),
    "listening": (
        "Listening with Piyo: lines with the learner's words voiced on their PC by Surasura, to type what they hear. "
        "Started only when the learner types /piyo:listening.",
        True,
        "Call surasura_practice_start(kind=\"dictation\") and follow the rules it returns. If Surasura can't voice "
        "lines just now, say why and offer a reading round instead: read aloud with a voice tool of your own if you "
        "have one, its text hidden, it counts as listening (its rules say how)."),
    "progress": (
        "Show how the learner's Japanese or Chinese practice with Piyo is going: streak, levels per skill, accuracy, "
        "focus areas, reviews, achievements and pace. Use when they ask \"how am I doing\", \"my progress\", "
        "\"stats\", \"my streak\", or type /piyo:progress.",
        False,
        "Call surasura_progress and show it on its `dashboard`, as its `how_to_read` says. It only reads: nothing is "
        "changed."),
    "setup": (
        "Set up or update the learner's Piyo profile: name, level, target level and date, minutes a day, goal and a "
        "weekly plan. Started only when the learner types /piyo:setup.",
        True,
        "Call surasura_profile with no fields. Not set up yet: follow its `how_to_set_up`, one question at a time. "
        "Set up: show the profile in a few lines and ask what to change (start_over only when they ask to begin "
        "again: it keeps their rounds). If `claude_code_hooks` is there and Piyo's plugin isn't installed, offer its "
        "commands."),
}

COMMON = ("\n\nTheir words after the command: \"$ARGUMENTS\" — use them for the round's choices.\n\nThese are "
          "Surasura's tools (Piyo): if they aren't available, say Surasura must be running with its MCP connection "
          "on, and stop. Never read or write Piyo's files yourself: the tools do it.")


def skill_text(name):
    """The SKILL.md of `name`."""
    about, learner_only, body = SKILLS[name]
    head = ["---", f"name: {name}", "description: " + json.dumps(about, ensure_ascii=False)]
    if learner_only:
        head.append("disable-model-invocation: true")
    head.append("---")
    return "\n".join(head) + "\n\n# Piyo: " + name + "\n\n" + body + COMMON + "\n"


# Codex reads the same SKILL.md; its own file says a learner-only skill never starts by itself (`$name` still does)
CODEX_LEARNER_ONLY = "policy:\n  allow_implicit_invocation: false\n"


def skill_files():
    """{plugin-relative path: text} of every skill, with Codex's policy file beside each learner-only one."""
    out = {}
    for name, (_about, learner_only, _body) in SKILLS.items():
        out[f"piyo/skills/{name}/SKILL.md"] = skill_text(name)
        if learner_only:
            out[f"piyo/skills/{name}/agents/openai.yaml"] = CODEX_LEARNER_ONLY
    return out


def prompt_text(name, request=""):
    """What an MCP prompt of `name` hands the AI (Claude Desktop, Codex: no plugin's /piyo:<name> there)."""
    _about, _learner_only, body = SKILLS[name]
    said = f"\n\nWhat the learner asked for: \"{request}\" — use it for the round's choices." if request else ""
    return f"Piyo: {name}.\n\n{body}{said}"


def desktop_skill_text():
    """One SKILL.md, "piyo", for Claude Desktop's Customize → Skills (an upload holds one skill): every command as a
    section, started only when the learner asks for it."""
    about = ("Piyo, Surasura's Japanese and Chinese practice partner: today's session, writing, speaking, vocabulary, "
             "reading, review, listening, progress and setup, through Surasura's tools. Use when the learner asks to "
             "learn or practise with Piyo, or names one of these.")
    parts = ["---", "name: piyo", "description: " + json.dumps(about, ensure_ascii=False), "---", "",
             "# Piyo", "", "Do what the section of the learner's request says. These are Surasura's tools: if they "
             "aren't available, say Surasura must be running and added to Claude Desktop as an MCP server, and stop. "
             "Never read or write Piyo's files yourself: the tools do it.", ""]
    for name, (about, _learner_only, body) in SKILLS.items():
        parts += [f"## {name}", "", about, "", body, ""]
    return "\n".join(parts)
