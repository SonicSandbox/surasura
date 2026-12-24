# Linking the phone to Surasura: `piyo-sync/0` (provisional)

The phone and Surasura on the PC, on the same Wi-Fi: results go to the PC and the newest pack comes to the phone,
without moving files by hand. Playing never needs the network; Open pack and Share results stay as the way that
always works.

## The link string

Surasura shows it as a QR code, and as text under it for typing:

```
piyo-link:192.168.20.100:47652/K7Q2X6MFAB/QA3CFZD2JE6BT7QW
```

| Part | Meaning |
| --- | --- |
| `192.168.20.100:47652` | The PC's address on the local network, and its port. An IPv4 literal: never a name. |
| `K7Q2X6MFAB` | The pairing code: 10 base32 characters (50 bits), used once, valid for 10 minutes. |
| `QA3CFZD2JE6BT7QW` | The pin: the first 16 base32 characters (80 bits) of the SHA-256 of Surasura's certificate (DER). |

Base32 is RFC 4648's alphabet (`A–Z`, `2–7`), without padding. When the string is read, case, spaces and dashes are
ignored, so `k7q2-x6mf-ab` is the same code.

- **The phone's camera** opens the `piyo-link:` link in Piyo. Piyo never links on its own: it asks first ("Link to
  the PC at 192.168.20.100?"), because any page or app can open a link.
- **Typing it** works the same: the whole string, in Piyo's Link screen.
- **Only local addresses.** Piyo refuses an address outside `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`
  (and loopback, `127.0.0.1`, for testing over USB).

## TLS and the pin

Surasura serves HTTPS with its own self-signed certificate. Piyo trusts that certificate and no other: the leaf's
SHA-256 must start with the pin, or the connection is refused. A certificate on an IP address has no host name to
check, so the pin stands in for the host-name check too. There is no plain HTTP.

The pin travels in the link string, so the typed way is as safe as the QR: nothing is trusted on first use.

## Requests

All JSON in UTF-8 unless said. After pairing, every request carries `Authorization: Bearer <token>`.

**`POST /v0/pair`**: `{"code": "K7Q2X6MFAB", "phone": "Pixel 9"}`
→ `200 {"token": "<random, 32 bytes, base64url>", "pc": "<the PC's name>"}`.
The code works once. A wrong code is `403`; after 5 wrong codes the code is spent and Surasura shows a new one.

**`POST /v0/results`**: the whole results file (`piyo-results/0`, see formats.md) as the body.
→ `200 {"received": ["phone-…", …]}`: the ids of every round the PC now has. Sending the same file again is
harmless: the PC keeps each round once, by its `id`. When it didn't take some of them, the answer also has
`"problems": ["…"]` (at most 5, in words): Piyo shows them, and those rounds go again with the next Sync.

**`GET /v0/packs`** (added in version 0; an older PC answers `404`) → `200 [{"id": "2026-12-22-day", "date":
"2026-12-22", "size": 380928, "sha256": "<hex>"}, …]`: every pack the PC has, `date` when it was prepared for a day.

**Prepare packs** (added in version 0; an older PC answers `404`, and Piyo says it can't prepare packs yet): one
pack a day for the days ahead, made on the PC from each day's new Anki words and the reviews due, by the learner's
own Claude Code there. Japanese only for now.
- `GET /v0/prepare/preview?days=3&start=2026-12-22` → `200 {"days": [{"date": "2026-12-22", "new": 12, "reviews":
  8}, …], "minutes": 15}`; `400 {"error": "…"}` when Anki's queue can't be read or the days are wrong (1 to 14, from
  Anki's today on).
- `POST /v0/prepare` `{"days": 3, "start": "2026-12-22"}` → `202 {"job": "<hex>"}`; `409` while another job runs.
- `POST /v0/prepare` `{"dates": ["2026-12-24", "2026-12-26"]}` → the same answers: makes the packs of just those days
  again (each from today on, at most 14, once each), from Anki's queue as it is now. A day's old pack stays until its
  new one is whole. Piyo always asks the learner first, and sends the results before it: when the PC didn't take
  every round, nothing is made again.
- `GET /v0/prepare/<job>` → `200 {"days": [{"date", "state": "waiting"|"writing"|"voices"|"done"|"failed", "pack"?,
  "why"?}]}`; `404` for a job the PC doesn't know. Piyo asks every 5 s while it is on
  the screen, and fetches a day's pack as soon as it is done; a state it doesn't know counts as failed.
- `POST /v0/prepare/<job>/retry` `{"date": "2026-12-23"}` → `202`, or `409` when that day isn't failed or a job runs.
- `POST /v0/prepare` `{"now": {"kind": "dictation"|"listening"|"passage"|"reading", "source": "known", "words": 6}}`
  → `202 {"job": "<hex>"}`: one round made right away, as a job of one day. Its pack (`<today>-now-<n>`) has no
  `date`, so the next Sync makes it the current pack. `400` for another kind or a count outside 1 to 20.
A day that fails never stops the others. The packs come with the next Sync (`/v0/packs`).

**`GET /v0/days`** (added in version 0; an older PC answers `404`, and Piyo then only lists the days): how each day from
today on that has a pack stands against Anki's queue of new cards now → `200 {"checked": true, "days": [{"date":
"2026-12-24", "pack": "2026-12-24-day", "stay": ["…"], "moved": ["…"], "new": ["…"]}, …]}`. `stay` and `moved` are the
pack's own new words (those in both its cloze and its dictation rounds): still that day's, or not. `new` are that
day's words the pack doesn't have. The order within a day says nothing. When the queue can't be read: `{"checked":
false, "why": "…", "days": [{"date", "pack"}, …]}`, and no day is called changed.

**`GET /v0/pack`** → `200 {"id": "2026-12-20-2", "size": 380928, "sha256": "<hex>"}`, or `204` when there is no pack.

**`GET /v0/pack/<id>`** → `200` with the `.piyo` file's bytes (`application/zip`).

**`POST /v0/tutor`** (added in version 0; a PC without it answers `404`): one question for the online tutor,
answered by the learner's own Claude Code on the PC and checked there with Surasura's text check. Only when the
learner has turned on "Through my PC when linked".
`{"helper": "why"|"judge"|"hint"|"chat", "language": "ja"|"zh", "model": "claude-sonnet-5-6", "system": "…",
"context": "…", "user": "…"}` (the same prompt the phone would send on its own key)
→ `200 {"text": "…", "checked": true}` for `why` and `chat`, `{"verdict": "also_right"|"close"|"wrong", "line": "…",
"checked": true}` for `judge`, `{"hint": "…", "checked": true}` for `hint`. `503` when the PC can't ask now
or has no Claude Code, `504` past 60 s or when a newer question took its place (a new one ends the one before it), `502` when its answer couldn't be read, `400` for a bad body.
Piyo waits 3 s for the connection and 65 s for the answer; on no connection it uses the learner's key without a
word, on anything else it says "Your PC couldn't answer.", with the answer's `error` when it has one, and then uses the key.

**`POST /v0/live`** (added in version 0; a PC without it answers `404`): a round played live, run by the learner's
own Claude Code on the PC with Piyo's tools, as at the PC. `{"kind": "chat"|"quiz"|"produce"|"recognize"|"cloze"|
"write"|"workout"|"review"|"reading", "source": "known", "words": 5, "role"?: "friend", "model"?:
"claude-opus-5-6"}` (the model chosen under Tutor; without one the PC uses Sonnet) → `200 {"session": "<hex>",
"messages": [{"text": "…", "audio": "<name>"|null}]}`.
- `POST /v0/live/<session>` `{"text": "…", "id"?: "<any>"}` → the same shape, the reply to what the learner typed. The
  same `id` again is the same message sent again (the phone lost the first answer): the PC gives the answer it
  already has, or waits for it, and asks nothing twice. Without an `id` every message is a new one.
- `POST /v0/live/<session>/end` → `200 {"session", "messages": [], "ended": true}`.
- `GET /v0/live/audio/<name>.mp3` → the line's voice (`audio/mpeg`), for a message that has one.
- One session at a time: a new one ends the old. A session ends, and the PC saves its round, on `end`, after 15
  minutes with no message, or after a turn that took longer than 3 minutes (that answer carries `"ended": true`).
  Rounds played live are saved on the PC only, never in the phone's results file.
- `404` for a session the PC doesn't know, `400` for a bad body.

Any other answer, or a token Surasura no longer knows (`401`, the phone was unlinked): Piyo says so and offers to
link again.

## What Piyo does on Sync

1. Sends the results file, if it has any rounds. The rounds the PC answers with count as shared.
2. Asks for every pack (`/v0/packs`) and downloads each one the phone doesn't have with that SHA-256, checking its
   size and SHA-256 and reading it as if picked by hand (a bad pack is passed over and said at the end). Home then shows the
   pack for Anki's day and lists the later ones under Days. Packs over a week old whose rounds are all played are
   removed then (never a result). An older PC without `/v0/packs`: the newest pack (`/v0/pack`), opened as before.
3. Says what happened: results sent, a new pack, or nothing new.

Sync runs only when the learner presses it, never during a round, and never in the background.

## What Piyo keeps

`link.json` in the app's own storage, never in a backup: the address, the port, the pin, the token and the PC's name. Unlinking
deletes it. The pairing code is never kept: only a hash of the last link (`seen_link`, in no backup either), since
Android hands the app the same link again when it starts afresh. One that was used, or is older than its code, isn't asked about.

## Optional, later

- Finding the PC again after its address changes, by mDNS (`_piyo._tcp`). Until then: the last address, and
  scanning the QR again.
