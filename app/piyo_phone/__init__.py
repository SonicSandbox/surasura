"""Piyo on the phone, the PC's half (Link & Sync, Prepare packs; every name and number PROVISIONAL). The Piyo Android app
(`mobile/piyo-android`; its `docs/sync.md` and `docs/formats.md` are the contract) plays practice packs offline; here
its results come into the practice rounds and its packs are handed out, over the learner's own network.

- `results`: a results file into the rounds (`app/practice_rounds.py`'s files).
- `packs`: the packs there are, `User Files/<lang>/practice/packs/*.piyo`.
- `prepare`: packs made for the days ahead by the learner's own Claude Code, with `days` (which words and reviews),
  `rules` (what it is asked), `claude_run` (running it), `check` (what it wrote) and `voices` (the lines read aloud).
- `link`: the certificate, the pairing code and the linked phones.
- `qr`: the link as a QR code.
- `server`: the listener the phone calls.
- `service`: the window's side of it: listening while the switch is on.

Off by default (settings.json `piyo_phone`), and hidden until READY: nothing here is imported, and nothing listens,
before the learner turns it on. Making packs has a switch of its own (`piyo_phone_packs`): it spends their plan.
"""
import os

READY = False                       # shown to every learner; until then only with the preview mark below
PREVIEW = "SURASURA_PIYO_PHONE"     # environment: "1" shows it in a build that isn't READY
SETTING = "piyo_phone"
PACKS_SETTING = "piyo_phone_packs"


def available():
    """Whether this Surasura shows the phone at all."""
    return READY or os.environ.get(PREVIEW) == "1"


def wanted(settings):
    """Whether the learner turned it on (and it is there to turn on)."""
    return available() and (settings or {}).get(SETTING) is True


def makes_packs(settings):
    """Whether a linked phone may have packs made here."""
    return wanted(settings) and settings.get(PACKS_SETTING) is True
