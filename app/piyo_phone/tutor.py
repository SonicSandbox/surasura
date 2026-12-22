"""One question from the phone about an answer (sync.md, `/v0/tutor`), answered by the learner's own Claude Code here:
why it was wrong, whether theirs was right too, a new hint, the next line of a chat. The app writes the question; the run
may only check a text and, to judge an answer, read the learner's words. Nothing is saved.

The phone marks the answer as checked by Piyo, so it must be: every stretch of Japanese or Chinese in it has to stand in
a text that passed Surasura's check in this run, or in the question itself. An answer that doesn't is refused, and the
phone asks another way (the learner's own key).

`tests/test_piyo_phone_tutor.py`.
"""
import json
import logging
import os
import re
import threading

from app import piyo_phone
from app.piyo_phone import Refused, claude_run, packs, rules

HELPERS = ("why", "judge", "hint", "chat")
VERDICTS = ("also_right", "close", "wrong")
LANGUAGES = {"ja": "Japanese", "zh": "Chinese"}
SECONDS = 60                        # the phone waits 65
FIELD_CHARS = 20_000
GO_S = 5                            # what the question before gets to end
BUSY = "Claude Code is answering another question."
SLOW = "Claude Code took too long."
NO_ANSWER = "Claude Code gave no answer."
UNCHECKED = "The answer held Japanese or Chinese that wasn't checked."
_STRETCH = re.compile(r"[\u3040-\u30ff\u3400-\u9fff々]+")

log = logging.getLogger(__name__)


class Tutor:
    """`settings()` the settings now. `program` is the tests' stand-in for Claude Code."""

    def __init__(self, settings, program=None):
        self._settings, self._program = settings, program
        self._one, self._run, self._closed = threading.Lock(), None, False
        self._guard = threading.Lock()          # which run is the one now, and whether any may start

    def ask(self, asked):
        """-> the answer in the helper's shape. Refused when there is none."""
        why = piyo_phone.OFF if not piyo_phone.uses_claude(self._settings()) else \
            claude_run.MISSING if not (self._program or claude_run.find()) else None
        if why:
            raise Refused(503, why)
        asked = asked if isinstance(asked, dict) else {}
        helper, language, model = (asked.get(k) for k in ("helper", "language", "model"))
        parts = [asked.get(k) for k in ("system", "context", "user")]
        if helper not in HELPERS or language not in LANGUAGES or model not in claude_run.MODELS or not all(
                isinstance(p, str) and len(p) <= FIELD_CHARS for p in parts) or not parts[2].strip():
            raise Refused(400, "That isn't a question for the tutor.")
        run = claude_run.Run(program=self._program)
        with self._guard:                       # (the switch looked at again: a stop finds this run, or it never starts)
            if self._closed:
                raise Refused(503, "Surasura is closing.")
            if not piyo_phone.uses_claude(self._settings()):
                raise Refused(503, piyo_phone.OFF)
            before, self._run = self._run, run
        if before is not None:                  # (the phone asks one thing at a time: nobody waits for that one now)
            before.stop()
        if not self._one.acquire(timeout=GO_S):
            raise Refused(503, BUSY)
        try:
            return self._answer(run, helper, language, model, parts)
        finally:
            self._one.release()

    def _answer(self, run, helper, language, model, parts):
        system = "\n\n".join(parts[:2] + [rules.TUTOR.format(language=LANGUAGES[language], code=language)])
        tools = ("check_text", "words") if helper == "judge" else ("check_text",)
        folder = os.path.join(packs.folder("ja"), "making", "tutor")      # (always the same: Claude Code notes each folder)
        try:
            os.makedirs(folder, exist_ok=True)
            answer = run.turn(parts[2], folder, None, SECONDS, claude_run.Profile(
                tools, system=system, kept=False, model=model))
        except OSError as e:
            raise Refused(503, claude_run.MISSING if str(e) == claude_run.MISSING else NO_ANSWER) from None
        finally:
            claude_run.clean(folder)
        if answer.ended:
            raise Refused(504, SLOW)
        if answer.failed:
            raise Refused(503 if answer.limit else 502, answer.text or NO_ANSWER)
        found = shaped(helper, answer.whole)
        if found is None:
            raise Refused(502, NO_ANSWER)
        if not checked(" ".join(found.values()), answer.calls, parts):
            log.info("the tutor's answer wasn't checked: refused")
            raise Refused(502, UNCHECKED)
        return dict(found, checked=True)

    def stop(self):
        """The question under way ended."""
        with self._guard:
            run = self._run
        if run is not None:
            run.stop()

    def close(self):
        with self._guard:
            self._closed = True
        self.stop()


def shaped(helper, text):
    """Claude's reply as the phone reads the helper's answer, or None when it isn't one."""
    text = text.strip()
    if helper in ("why", "chat"):
        return {"text": text} if text else None
    inside = re.search(r"\{.*\}", text, re.DOTALL)      # (a JSON reply may come fenced)
    try:
        data = json.loads(inside.group()) if inside else None
    except ValueError:
        return None
    line = data.get("line" if helper == "judge" else "hint") if isinstance(data, dict) else None
    if not isinstance(line, str) or not line.strip():
        return None
    if helper == "hint":
        return {"hint": line.strip()}
    return {"verdict": data["verdict"], "line": line.strip()} if data.get("verdict") in VERDICTS else None


def checked(answer, calls, question):
    """Whether every stretch of Japanese or Chinese in the answer passed the check, or stands in the question."""
    passed = [str(given.get("text") or "") for name, given, told in calls
              if name == "check_text" and told.get("pass") is True and told.get("mode") in ("chat", "reading")]
    known = "\n".join(passed + list(question))
    return all(stretch in known for stretch in _STRETCH.findall(answer))
