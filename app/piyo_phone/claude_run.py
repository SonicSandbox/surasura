"""The learner's own Claude Code, run here for a pack (`prepare`), a live round (`live`) or a question to the tutor
(`tutor`): their sign-in and their plan, never an API key.

What a run may do is its `Profile`: which of Surasura's tools, and whether it has file tools at all. `--restricted` keeps
those inside its one work folder, leaves out every tool that runs commands and ignores the learner's own settings. No
other MCP server, no hooks, no skills: each turn reads again all it was given.

`tests/test_piyo_phone_claude_run.py`.
"""
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import namedtuple

from app.connect import power
from app.services import window_idle

MODEL = "claude-sonnet-5-6"
MODELS = ("claude-opus-5-6", MODEL, "claude-haiku-5-5")     # the ones the phone may choose between
SURASURA = "mcp__surasura__surasura_"
# What a run is given: Surasura's tools by their short names, whether it reads and writes files in its folder, words
# added to its system prompt, whether its session is kept to go on in, and the folder it runs in when that isn't its own
# (Claude Code keeps a session with the folder it ran in, and a record of each folder).
Profile = namedtuple("Profile", "tools files system kept model where", defaults=(False, "", True, MODEL, None))
PACK = Profile(("practice_start", "check_text", "words"), files=True)
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
SAID_CHARS = 200
END_S = 5                           # what it gets to end by itself, once it has answered
LIMIT = re.compile(r"\b(hit|reached) your\b.*\blimit\b|\blimit reached\b|\busage limit\b", re.IGNORECASE)
MISSING = "Claude Code isn't installed on the PC."

log = logging.getLogger(__name__)

# What a turn came to: the session to go on in, Claude's last words, whether it was ended (its time was up, or a stop),
# whether the plan's limit was reached, and whether it failed. `text` is one line for a message; `whole` all of it as it
# came. `calls`: the tools it used, [(short name, what it gave, what came back)], a call with no answer left out.
Answer = namedtuple("Answer", "session text ended limit failed whole calls", defaults=("", ()))


def find():
    """Claude Code's program, or None: on the PATH, or where its own installer puts it."""
    own = os.path.join(os.path.expanduser("~"), ".local", "bin", "claude.exe" if sys.platform == "win32" else "claude")
    return shutil.which("claude") or (own if os.path.isfile(own) else None)


def environment():
    """The learner's own sign-in (an API key in the environment would be billed instead), nothing remembered from
    their other work, and time for Surasura's tools to start."""
    env = {k: v for k, v in os.environ.items()
           if k not in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_BASE_URL",
                        "CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
    env.update(CLAUDE_CODE_DISABLE_AUTO_MEMORY="1", ENABLE_CLAUDEAI_MCP_SERVERS="false", MCP_TIMEOUT="120000")
    return env


def arguments(folder, session=None, profile=PACK):
    """The command's arguments, its settings and Surasura's MCP server written as files beside the work folder (long
    JSON on a command line is broken by a claude.cmd)."""
    from app.cli import mcp_server
    command, args, env = mcp_server.server_command()
    # (PYTHONSAFEPATH: a server run from the source would else look for its code in the work folder first)
    env = {**{k: v for k, v in os.environ.items() if k.startswith("SURASURA_")}, **env, "PYTHONSAFEPATH": "1"}
    servers, settings = f"{folder}.mcp.json", f"{folder}.settings.json"
    for path, value in ((servers, {"mcpServers": {"surasura": {"type": "stdio", "command": command, "args": args,
                                                               "env": env}}}),
                        (settings, {"disableAllHooks": True})):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(value, f)
    if profile.model not in MODELS:                 # (it may come from the phone)
        raise ValueError("That model isn't one Surasura can use.")
    more = []
    if profile.system:                              # (a file: Windows takes 32,767 characters on a command line)
        with open(f"{folder}.system.txt", "w", encoding="utf-8", errors="replace") as f:
            f.write(profile.system)
        more += ["--append-system-prompt-file", f"{folder}.system.txt"]
    if not profile.kept:
        more.append("--no-session-persistence")
    return ["-p", "--output-format", "stream-json", "--verbose", "--model", profile.model, "--restricted",
            "--permission-mode", "acceptEdits", "--tools", "Read,Write,Edit" if profile.files else "",
            "--allowedTools", ",".join(SURASURA + name for name in profile.tools),
            "--strict-mcp-config", "--mcp-config", servers, "--settings", settings, "--disable-slash-commands",
            ] + more + (["--resume", session] if session else [])


def clean(folder):
    for path in (f"{folder}.mcp.json", f"{folder}.settings.json", f"{folder}.system.txt"):
        try:
            os.remove(path)
        except OSError:
            pass


class Run:
    """The turns of one pack or round, one at a time; `stop()` (any thread) ends the one under way and every later one."""

    def __init__(self, program=None):
        self._program = program             # (the tests': a list that starts a stand-in)
        self._stop = threading.Event()

    @property
    def stopped(self):
        return self._stop.is_set()

    def stop(self):
        self._stop.set()

    def turn(self, prompt, folder, session=None, seconds=2700, profile=PACK):
        """One turn in `folder`, ended with all it started after `seconds` -> Answer. FileNotFoundError: no Claude
        Code here. It is over at Claude's result, or when the program ends: something it started may hold its output
        for as long as it likes."""
        program = self._program or [find()]
        if not program[0]:
            raise FileNotFoundError(MISSING)
        if self.stopped:
            return Answer(session, "", True, False, True)
        proc = power.popen_below_normal(program + arguments(folder, session, profile), cwd=profile.where or folder,
                                        env=environment(), stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                        creationflags=NO_WINDOW)
        _bind(proc)
        said, errors, over, used = {"session": session}, [], threading.Event(), _Calls()

        def ask():
            try:
                proc.stdin.write(prompt.encode("utf-8", "replace"))
                proc.stdin.close()
            except OSError:                     # it ended before it read the prompt: its own words say why
                pass

        def listen():
            for line in proc.stdout:
                try:
                    event = json.loads(line.decode("utf-8", "replace"))
                except ValueError:
                    continue
                if isinstance(event, dict):
                    said["session"] = event.get("session_id") or said["session"]
                    used.hear(event)
                    if event.get("type") == "result":
                        said["result"] = event
                        break
            over.set()

        def complain():
            errors.extend(proc.stderr)
        complaints = window_idle.thread(complain, name="piyo-phone-claude", tier=window_idle.T2)
        complaints.start()
        window_idle.thread(ask, name="piyo-phone-claude", tier=window_idle.T2).start()
        window_idle.thread(listen, name="piyo-phone-claude", tier=window_idle.T2).start()
        until, ended = time.monotonic() + seconds, False
        while not over.wait(0.1):
            if self.stopped or time.monotonic() > until:
                ended = True
                break
            if proc.poll() is not None:
                over.wait(END_S)
                break
        try:
            proc.wait(0 if ended else END_S)    # (its own end: it still writes the session down)
        except subprocess.TimeoutExpired:
            _end(proc)
        result = said.get("result")
        if result is None:
            complaints.join(END_S)
            text, failed = b"".join(errors).decode("utf-8", "replace").strip().rpartition("\n")[2], True
        else:
            text, failed = str(result.get("result") or ""), result.get("is_error") is True
        whole, text = text, " ".join(text.split())[:SAID_CHARS]
        return Answer(said["session"], text, ended, failed and bool(LIMIT.search(text)), failed, whole, used.done())


class _Calls:
    """The tools a turn used, put together from its events: each call, and later what came back."""

    def __init__(self):
        self._asked, self._done = {}, []

    def hear(self, event):
        message = event.get("message")
        parts = message.get("content") if isinstance(message, dict) else None
        for part in parts if isinstance(parts, list) else ():
            if not isinstance(part, dict):
                continue
            if part.get("type") == "tool_use":
                self._asked[part.get("id")] = (str(part.get("name") or "").removeprefix(SURASURA), part.get("input"))
            elif part.get("type") == "tool_result" and part.get("tool_use_id") in self._asked:
                name, given = self._asked.pop(part["tool_use_id"])
                self._done.append((name, given if isinstance(given, dict) else {}, _told(part.get("content"))))

    def done(self):
        return tuple(self._done)


def _told(content):
    """What a tool answered: Surasura's are JSON -> the dict; {} for anything else (an error in words)."""
    if isinstance(content, list):
        content = "".join(str(c.get("text") or "") for c in content if isinstance(c, dict))
    try:
        found = json.loads(content)
    except (TypeError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def _end(proc):
    from app.connect import stopping
    stopping.end(proc, collect=False)


def _bind(proc):
    """It ends when this Surasura ends, however that is."""
    try:
        from app.connect import anki_miner
        anki_miner._bind(proc)
    except Exception:
        log.exception("Claude Code runs unbound")
