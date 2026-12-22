"""Piyo on the phone, the PC's half (every name and number PROVISIONAL). The Piyo Android app
(`mobile/piyo-android`; its `docs/sync.md` and `docs/formats.md` are the contract) plays practice packs offline; here
its results come into the practice rounds and its packs are handed out, over the learner's own network.

- `results`: a results file into the rounds (`app/practice_rounds.py`'s files).
- `packs`: the packs there are, `User Files/<lang>/practice/packs/*.piyo`.
- `prepare`: packs made for the days ahead by the learner's own Claude Code, with `days` (which words and reviews),
  `rules` (what it is asked), `claude_run` (running it), `check` (what it wrote) and `voices` (the lines read aloud).
- `live`: a round played turn by turn from the phone, by the same Claude Code. `tutor`: one question about an answer.
- `link`: the certificate, the pairing code and the linked phones.
- `qr`: the link as a QR code.
- `server`: the listener the phone calls.
- `service`: the window's side of it: listening while the switch is on.

Off by default (settings.json `piyo_phone`), and hidden until READY: nothing here is imported, and nothing listens,
before the learner turns it on. Claude Code has a switch of its own (`piyo_phone_claude`): it spends their plan.
"""
import os

READY = False                       # shown to every learner; until then only with the preview mark below
PREVIEW = "SURASURA_PIYO_PHONE"     # environment: "1" shows it in a build that isn't READY
SETTING = "piyo_phone"
CLAUDE_SETTING = "piyo_phone_claude"
OFF = "Turn on Let the phone use Claude Code in Surasura's settings on the PC."


class Refused(Exception):
    """A call that can't be answered: the HTTP status, and why in one sentence for the phone (which shows it only when
    it holds 1 to 200 characters and no quotation mark)."""

    def __init__(self, status, message):
        super().__init__(" ".join(str(message).replace('"', "").split())[:200] or "Surasura couldn't answer.")
        self.status = status


def available():
    """Whether this Surasura shows the phone at all."""
    return READY or os.environ.get(PREVIEW) == "1"


def wanted(settings):
    """Whether the learner turned it on (and it is there to turn on)."""
    return available() and (settings or {}).get(SETTING) is True


def uses_claude(settings):
    """Whether a linked phone may start the learner's Claude Code here (packs, live rounds, the tutor)."""
    return wanted(settings) and settings.get(CLAUDE_SETTING) is True
