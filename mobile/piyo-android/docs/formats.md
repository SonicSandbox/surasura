# Piyo's file formats, version 0

Two files move between Surasura on the PC and Piyo on the phone, by hand: a **pack** goes to the phone, a **results**
file comes back. Both are plain data, so any other app (an iPhone one, say) can read and write them the same way.

Version 0 is provisional: Surasura's own pack format, settled after 3.0, replaces it. Fields not listed here are
ignored, so a newer PC can add some without breaking an older phone.

Times are local and written as `YYYY-MM-DDTHH:MM:SS`, as Surasura writes them.

## The pack: `*.piyo`

A zip holding `pack.json` and the audio it names, under `audio/` (mp3). Nothing else in the zip is read. Its sizes
are capped: `pack.json` 2 MB, one audio file 20 MB, the whole pack 300 MB.

```json
{
  "format": "piyo-pack/0",
  "id": "2026-12-20-morning",
  "language": "ja",
  "title": "Sunday morning",
  "made": "2026-12-20T07:30:00",
  "rounds": [ ... ]
}
```

| Field | Meaning |
| --- | --- |
| `format` | Always `piyo-pack/0`. Anything else is refused. |
| `id` | The pack's id: letters, digits, `-` and `_`, 80 at most. |
| `language` | `ja` or `zh`. |
| `title` | Shown on the phone. Optional. |
| `made` | When the PC made it. |
| `date` | Optional: the day the pack is for (`YYYY-MM-DD`), when it was prepared for one (sync.md, Prepare packs). Home shows the pack of Anki's day (it turns at 04:00) and lists the later ones under Days. A date that isn't a day is refused. |
| `learner` | Optional: `{"explain_in": "sv", "level": "N3"}`, the language the online tutor explains in (a language code) and the learner's level in their own Surasura terms. Without it the tutor explains in English and assumes no level. |
| `rounds` | One or more rounds, in the order they are played. |

### A round

```json
{
  "round_id": "r-20261220-073001-1a2b",
  "kind": "quiz",
  "title": "Plans for the weekend",
  "speaker": {"role": "friend", "name": "Mika"},
  "purpose": "Turn down a friend's invitation",
  "items": [ ... ]
}
```

| Field | Meaning |
| --- | --- |
| `round_id` | The PC's own round id (`surasura_practice_start`). The results name it as `from_round`. Unique in the pack. |
| `kind` | One of Piyo's kinds the phone plays: `quiz`, `recognize`, `cloze`, `review`, `dictation`, `reading`, `passage`, `produce`, `write`, and `scene` (new: the PC has no such kind yet, see below). A round of another kind is skipped. |
| `title` | Shown on the phone. |
| `speaker` | Who says the lines: `role` (Piyo's roles) and an optional `name`. Optional. |
| `purpose` | Why they say it, one short line. Optional. |
| `text` | Optional: a story or passage shown before the items (a reading round's), and again on request. |
| `text_audio` | Optional: `audio/…mp3`, the text read aloud. Must be in the zip. |
| `items` | One or more items. An item of an unknown `type` is skipped; a round left with none is skipped. |

### Items

Every item has a `type`, a `word` (the round word, or `Q1`…, which names it in the results) and may have:

- `hint`: one cue about the meaning, shown from the start. It never gives the answer away. After a miss the phone
  adds a second hint of its own: the answer's shape (its first character, then ＿ for each other one, and its
  length) for a typed answer, one wrong choice greyed out for a choice.
- `pattern` or `rule`: a mistake worth bringing back (Piyo's review labels). Sent back on every result for the item.
- `review`: a review item's id (a review round's). Sent back on every result for the item.
- `translation`: shown only after the learner has tried.

**`choice`**: pick one.

| Field | Meaning |
| --- | --- |
| `prompt` | The question or the line. |
| `prompt_audio` | Optional: `audio/…mp3`, played with ▶. |
| `choices` | Two to six choices. |
| `answer` | The right choice's index, from 0. |
| `explanation` | Optional: shown after the try. |
| `example_audio` | Optional: played right after the try. |

**`cloze`**: fill the blank.

| Field | Meaning |
| --- | --- |
| `line` | The line with the blank written `{}`, exactly once. |
| `accepted` | Whole forms the PC accepts (kanji, kana, variants). |
| `parts` | Optional: the blank's words in order, each a list of its forms, e.g. `[["歩いて", "あるいて"]]`. |
| `audio` | Optional: the full line, played right after the try. |

**`dictation`**: type what you hear.

| Field | Meaning |
| --- | --- |
| `audio` | The line. Replayed as often as the learner likes. |
| `text` | The line as written, shown after the try. |
| `accepted` | Whole forms the PC accepts. |
| `parts` | Optional: the line's words in order, each a list of its forms (written form and reading), e.g. `[["明日", "あした"], ["は"], ["雨", "あめ"]]`. |

**`scene`**: a character's line, answered out loud. Nothing is recorded or graded, and the app asks for no
microphone. The line is heard first; its text waits behind a **?**. The learner answers out loud and taps
🗣 I said it, then hears the example replies and may ↻ Try again as often as they like.

| Field | Meaning |
| --- | --- |
| `line` | What the character says. |
| `audio` | The line, played when the scene opens and on ↻ Replay. |
| `prompt` | Optional: what to answer, in the learner's language ("Offer to help"). |
| `replies` | 1 to 3 example replies, each `{"text": …, "audio": …}`, shown and played after the try. |

A scene's `hint` shows when it is tried again; its `word` is the word the reply should use.

**`free`**: a typed answer with no one right form (a translation, a sentence with the word, a short text).

| Field | Meaning |
| --- | --- |
| `prompt` | The task, in the learner's language. |
| `example` | A model answer, shown after the try. |
| `audio` | Optional: the example, played after the try. |

A `free` item without its `prompt` or `example` is skipped. The tutor judges the answer (`also_right` counts as
right; `close` and `wrong` as wrong). When no tutor answers (no link, no key), the learner compares with the example
and marks it.

A `cloze` or `dictation` item needs `accepted`, `parts` or both. `parts` holds at most 80 words, each with 1 to 6 forms.

Every audio path is `audio/<name>.mp3` and must be in the zip.

### Grading

The phone has no dictionary. Both sides are normalised first: NFKC, Latin letters lowercased, katakana as hiragana,
and spaces and punctuation dropped. A typed answer is then right when it equals one of `accepted`, or when it is the
`parts` in a row with any one form of each part, so any mix of kanji and kana passes (明日は雨がふるかもしれない
for 明日は雨が降るかもしれない). A choice is right when it is `answer`.

Only the ✓ Check button sends an answer. The keyboard's ⏎ never does, because on a Japanese keyboard it also confirms
a conversion.

Each item gets two tries. A miss shows the hint (when there is one) and asks again. After the second try, or a
right first one, the answer shows and its audio plays.

## The results: `*.piyoresults`

JSON, written by the phone, read by the PC. It holds every round finished on this phone since the app was installed;
the PC imports each round once, by its `id`, and skips the ones it already has, so sharing the same file twice is
harmless.

```json
{
  "format": "piyo-results/0",
  "device_id": "4f6c2c0e-…",
  "written": "2026-12-20T18:02:11",
  "rounds": [
    {
      "id": "phone-0b8e3b1e-…",
      "pack_id": "2026-12-20-morning",
      "from_round": "r-20261220-073001-1a2b",
      "language": "ja",
      "kind": "quiz",
      "started": "2026-12-20T08:10:02",
      "ended": "2026-12-20T08:14:40",
      "results": [
        {"word": "Q1", "ok": false, "attempt": 1, "pattern": "は vs が for a new topic"},
        {"word": "Q1", "ok": true, "attempt": 2, "pattern": "は vs が for a new topic"}
      ]
    }
  ]
}
```

- **One play counts.** A pack round's first finished play is kept. Playing it again is practice only and adds no
  results. A round left before its end waits on the phone and goes on
  where it was, until its day is over; its results come once it is finished.
- **Rounds beside the day's own** (the bonus rounds under the sky, and the words of the last days that come back) are
  made on the phone from the packs already there. They add nothing to this file. What they gave is in `extra.json`,
  only on the phone: `lights` (a word right first time one more way) and `back` (a word asked again after a night,
  and whether it was right).
- **Practice entries.** A replay that used the online tutor, or a round left before its end whose pack was
  then made again or whose day is over, is kept as a round with
  `"practice": true`, no `results` and no `spoken`, holding only `ai` and `chat`. There can be many for one pack
  round. They never count as the round's play; the PC checks what they hold.
- **One result per attempt**: `surasura_save_round`'s own fields `word`, `ok` and `attempt`, `pattern`, `rule` or
  `review` when the item has one, and on a miss `note`: what the learner typed, or the choice they picked (at most
  200 characters). Three more are only the phone's:
  - `at`: when it was answered, in the phone's time like `ended`. Without it the round's `ended` stands for it.
  - `by`, for a result the accepted forms didn't decide: `tutor` (the tutor judged it; a cloze or dictation answer
    it found also right is `ok`, and when both tries were that same answer only the first is kept) or `self` (the
    learner marked a free answer against the example).
  - `answer`, with `by`: what was typed.

  The PC takes `tutor` results as attempts and keeps `self` results as notes: they count for the day's minutes,
  never for accuracy.
- **A scene round has no results**: nothing in it is right or wrong. It has `spoken` instead, one entry per line
  said, with how often: `"spoken": [{"word": "手伝う", "tries": 2}]`. Other rounds leave `spoken` out. On the PC
  (for now, by hand) a scene comes in as a `chat` round with the character's role, its lines as notes, and no
  results, so it counts for the day's minutes and never for accuracy.
- **`ai`**, when the online tutor was asked: one entry per answer,
  `{"word": "Q1", "helper": "judge", "model": "claude-sonnet-5-6", "asked": "…", "reply": "…", "verdict": "close"}`.
  `helper` is `why`, `judge` (was my answer right too?) or `hint`; `verdict`, for `judge` only, is `also_right`,
  `close` or `wrong`. Only `also_right` changes the score on the phone (see `by` above); every entry is kept, and
  the PC can check each one again. `"via": "pc"` marks an answer from the learner's own PC (sync.md, `/v0/tutor`), already checked
  there; it is absent for answers on the learner's key.
- **`chat`**, a scene's typed chat after its last line: `[{"who": "learner", "text": "…", "correction": "…"},
  {"who": "character", "text": "…"}]`. `correction` is the tutor's, under a learner line. The PC checks every line:
  the learner's for mistakes, the character's with its text check. A line with `"via": "pc"` came from the
  learner's own PC and was checked there.
- `practice`, `ai` and `chat` are left out when they are empty.
- The file is written whole to a temporary file and then renamed over the old one, so a crash never leaves half a
  file.
