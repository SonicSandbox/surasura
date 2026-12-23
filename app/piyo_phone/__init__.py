"""Piyo on the phone, the PC's half (stage 1: Link & Sync; every name and number PROVISIONAL). The Piyo Android app
(`mobile/piyo-android`; its `docs/sync.md` and `docs/formats.md` are the contract) plays practice packs offline; here
its results come into the practice rounds and its packs are handed out, over the learner's own network.

- `results`: a results file into the rounds (`app/practice_rounds.py`'s files).
- `packs`: the packs there are, `User Files/<lang>/practice/packs/*.piyo`.
- `link`: the certificate, the pairing code and the linked phones.
- `qr`: the link as a QR code.
- `server`: the listener the phone calls.
- `service`: the window's side of it: listening while the switch is on.

Off by default (settings.json `piyo_phone`), and hidden until READY: nothing here is imported, and nothing listens,
before the learner turns it on.
"""
import os

READY = False                       # shown to every learner; until then only with the preview mark below
PREVIEW = "SURASURA_PIYO_PHONE"     # environment: "1" shows it in a build that isn't READY
SETTING = "piyo_phone"


def available():
    """Whether this Surasura shows the phone at all."""
    return READY or os.environ.get(PREVIEW) == "1"


def wanted(settings):
    """Whether the learner turned it on (and it is there to turn on)."""
    return available() and (settings or {}).get(SETTING) is True
