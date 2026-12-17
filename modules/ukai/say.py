# SPDX-License-Identifier: GPL-3.0-or-later
"""鵜 Ukai's three options, kept the same on both sides (UKAI-SYNC-2WAY; Ukai's CONTRACT.md v6 § *Both ways*).

*% on the icon* (`badge`), *Record by itself* (`auto_record`) and *Add YouTube videos I open* (`youtube_add`) each live
in settings.json as "ukai" (Surasura has no say yet), "on" or "off", with the time of its last change beside it
(`<key>_at`, ms since 1970; the Settings row writes it, `settings_catalog.change`). The newer change wins, on either side:

- `hello` carries `settings` (`view`): each option's value (true / false, null = no say yet) and its change time. A
  Ukai whose own change is newer sends it; one whose is older takes Surasura's.
- `POST /v1/settings` (paired, `route`): Ukai's own changes, each with its time. Only a newer one is kept; the answer is
  `settings` as kept, so Ukai ends with exactly Surasura's.

No timer and no request of Surasura's: Ukai's hello, which it already makes, and one post per change of his in Ukai.
A value from before v6 (on / off with no time) counts as changed at 1 ms: older than any change, newer than Ukai's own
box from before v6 (0), so the say Surasura had still holds.
"""
import time

FIELDS = {"badge": "ukai_badge", "auto_record": "ukai_auto_record", "youtube_add": "ukai_youtube_add"}
SAY = {"on": True, "off": False}        # a setting's value -> the say; anything else ("ukai") -> None
KEEP = {True: "on", False: "off"}


def stamp(key):
    """The change-time key beside a setting (`ukai_badge` -> `ukai_badge_at`)."""
    return key + "_at"


def now_ms():
    return int(time.time() * 1000)


def said(held, key):
    """(value, at) for one setting: True / False / None, and its change time (an old on / off with none: 1)."""
    got = held.get(key)
    value = SAY.get(got) if isinstance(got, str) else None
    at = held.get(stamp(key))
    at = at if isinstance(at, int) and not isinstance(at, bool) and at > 0 else 0
    return value, (at or (1 if value is not None else 0))


def view(held):
    """hello's `settings` and the route's answer: {field: {"value", "at"}}."""
    out = {}
    for field, key in FIELDS.items():
        value, at = said(held, key)
        out[field] = {"value": value, "at": at}
    return out


def _wanted(body):
    """The post's body -> {field: (bool, at)}; raises ValueError with why. A field this Surasura doesn't know is let go
    (a newer Ukai's)."""
    got = body.get("settings") if isinstance(body, dict) and body.get("schema") == 1 else None
    if not isinstance(got, dict) or not got:
        raise ValueError('the body must be {"schema": 1, "settings": {"<option>": {"value": true|false, "at": <ms>}}}')
    out = {}
    for field, one in got.items():
        if field not in FIELDS:
            continue
        value = one.get("value") if isinstance(one, dict) else None
        at = one.get("at") if isinstance(one, dict) else None
        if not isinstance(value, bool) or isinstance(at, bool) or not isinstance(at, int) or at <= 0:
            raise ValueError(f"{field}: value must be true or false and at a time in ms")
        out[field] = (value, at)
    return out


def route(change):
    """`POST /v1/settings`. `change(decide)` compares and writes settings.json keys in one step
    (`SettingsService.set_if`: `decide(settings now)` -> the changes, queued before any other change of the window's),
    -> the changes; None: no window to keep them."""
    from app import door

    def take(call):
        try:
            wanted = _wanted(call.json())
        except ValueError as e:
            raise door.RouteError(str(e), "body", 400) from None
        if change is None:
            raise door.RouteError("Surasura can't keep settings now: try again later", "busy", 503)
        seen = {}

        def decide(held):
            seen["held"], now, changes = held, now_ms(), {}
            for field, (value, at) in wanted.items():
                key = FIELDS[field]
                at = min(at, now)               # a clock run ahead never wins for good; Ukai takes the answer's time
                if at > said(held, key)[1]:
                    changes[key], changes[stamp(key)] = KEEP[value], at
            return changes
        changes = change(decide)
        return {"settings": view(dict(seen["held"], **changes))}
    return take
