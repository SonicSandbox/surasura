# Surasura 3.0.23 — audiobooks on the journey, *Ready to watch*, a green flag swaps

<div align="center">

![The journey: each episode's words, one card at a time](https://raw.githubusercontent.com/SonicSandbox/surasura/v3.0.0/docs/assets/images/readme/journey.png)

**An audiobook with its own timed subtitle plays on the journey. An episode with no word left to learn says *Ready to
watch*. A green flag alone asks for a new sentence, and swaps no longer wait for a mine press. Automatic says when it
moves your level.**

[Download `Surasura-3.0.23-setup.exe`](#download) · [On 3.0.0 to 3.0.22?](#updating) · [Coming from 2.5?](#coming-from-25) · [What's new in 3.0](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.0)

</div>

> ⚠️ **Your library is read again once after the update.** The first Generate takes longer, once: about
> 1 min 40 s instead of 11 s on a 2,000-file library (about 15 min instead of 1 min on 20,000 files). After that, the usual
> short ones.

## What's better

- **Audiobooks on the journey:** a book whose audiobook has its own timed subtitle (an `.srt` beside the book) gets ▶
  and ⇄ on its lines, as its cards already used it.
- ***Ready to watch*:** once no word in an episode is left to learn, a small green ▶ sits at the foot of its stone and
  its row in the picker says *ready*.
- **A green flag on its own means Swap,** suspended or not (*Settings › Anki & mining*: *Green flag*). Suspend + flag
  still works. Cards already green are asked about once in *Needs you*: *Swap them* · *Leave them*.
- **Swaps don't wait:** a card you flag is swapped at the next sync, without a mine press. *Mine the new words* on an
  episode with nothing new says *Nothing new to mine*.
- **Automatic says when it moves your level:** one card in *Needs you* (*Automatic moved to Rare: 3,900 words on your
  list (was 900).*), with *OK* and *Level…*. Only while Automatic is on.
- **Junban and Connect agree on what you know:** a card known in Junban's preview is never mined as new (a word you
  know only inside a name, an older spelling).
- **Words (Japanese):** 休める, 手を休める and 気を休める are read as their own words; the 一杯 phrases (一杯食う,
  一杯食わせる, 一杯ひっかける) are found in kanji too. A card's front drops a wave dash (ぐぐ～っと) unless the
  stretched spelling is a word of its own, and a 近づける card is sent as 近づける.
- **Cards and Connect:**
  - A card's sentence is its line as your Anki Miner profile's subtitle filter leaves it.
  - A subtitle and a video named differently pair by their S01E02, only within one show.
  - A waiting swap names Anki Miner's reason; a card made with *Add now* gets its own title in *Needs you*.
  - A card reached through another form of its word (认真地 → 认真) shows its own sentence on the journey.
- **Speed:** a warm Generate on 20,000 files 62.7 → 62.6 s; on 2,000 files 11.4 → 11.0 s, side by side with 3.0.22.

## Before | Now

| | Before (3.0.22) | Now (3.0.23) |
| :-- | :-- | :-- |
| **An audiobook with its own `.srt`** | No ▶ or ⇄ on the journey | ▶ and ⇄ on its lines |
| **An episode with every word known or on a card** | Looked like any other | *Ready to watch*: a green ▶ |
| **A green flag alone** | Nothing, until suspended | Swap |
| **A flagged card's new sentence** | After the next mine press | At the next sync |
| **Automatic moves your level** | Silently | A *Needs you* card says so |

## Updating

**On 3.0.0 to 3.0.22?** Surasura offers 3.0.23 by itself: press **Update now**. It updates in place; your library,
words and settings stay as they are. Your library is read again once: the first Generate takes longer, once
(about 1 min 40 s instead of 11 s on 2,000 files).

**Piyo's helper running from 3.0.7 or earlier** still holds this one update: the update window asks you to **Stop it**
once. From 3.0.8 on, it steps aside by itself.

## Coming from 2.5

1. Run **`Surasura-3.0.23-setup.exe`** (no admin needed). Your **known words, word lists and settings** come with you;
   your 2.5 folder is left exactly as it was.
2. Add your shows' and books' folders in setup — a 2.x tier keeps its place (NOW → Current, 6+ Months → Goal).
3. Your library is read while you go through setup's steps. After that, the usual short Generates.

Stop using 2.5 once 3.0 runs (the two could write the same files). Everything new in 3.0:
[the 3.0.0 notes](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.0) · what came since:
[3.0.1](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.1) ·
[3.0.2](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.2) ·
[3.0.3](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.3) ·
[3.0.4](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.4) ·
[3.0.5](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.5) ·
[3.0.6](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.6) ·
[3.0.7](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.7) ·
[3.0.8](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.8) ·
[3.0.9](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.9) ·
[3.0.10](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.10) ·
[3.0.11](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.11) ·
[3.0.12](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.12) ·
[3.0.13](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.13) ·
[3.0.14](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.14) ·
[3.0.15](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.15) ·
[3.0.16](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.16) ·
[3.0.17](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.17) ·
[3.0.18](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.18) ·
[3.0.19](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.19) ·
[3.0.20](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.20) ·
[3.0.21](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.21) ·
[3.0.22](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.22).

<details>
<summary><b>Everything in 3.0.23, in detail</b></summary>

**The journey page**
- An audiobook held as one file beside its book, with its own timed subtitle (`<name>.srt` beside `<name>.epub` and
  the audiobook): ▶ plays the line from the audiobook, and ⇄ finds the word's other lines in it — the same timing
  Connect cuts its cards from. The subtitle is used once its audio was heard in time by the spot-check, or with
  *Trust my subtitles' timing* on, as for the cards. The next Generate draws the ▶; nothing is read again for it.
- *Ready to watch:* an episode is ready when every word in it you don't know yet is known, ignored or on a card. Its
  stone gets a small green ▶ at its foot (on the path, in the picker and on the end card's *Up next*); the tip says
  *Ready to watch: no new words left*; the picker's row says *ready* where its % sat. A watched episode, or one whose
  file is missing, never shows it. It follows the last Generate, as *N new* does.
- A card placed on a row only through another form of its word — a Chinese word with its 地 (认真地 → 认真), a
  dictionary form, a word you confirmed, a name, Connect's own rows — shows its own sentence there (before:
  *Surasura's pick*).

**Swap and Connect**
- A green flag alone, suspended or not, asks for a new sentence (*Green flag* in *Settings › Anki & mining*; its ?:
  *Flag a card, suspended or not: a different sentence, please.*). Suspend + flag still works. The first sync finds
  cards that were already green and asks once in *Needs you*: *Swap them* · *Leave them*.
- With *Same card, new sentence* on, a swap that has to make a new card also takes the old card out of your reviews;
  Undo puts it back.
- A swap is made at the next sync (the window's 5-minute sync, *Sync now*), not only once a mine runs; *Bad card* and
  *Only in this sentence* start it at once too. Swap's writes still wait while you review, on battery, or with Anki
  closed.
- *Mine the new words* on an episode where every word already has a card or is known says *Nothing new to mine* on
  its row (its tip says why), until its next job.
- A waiting swap's reason names what Anki Miner answered: *Anki Miner's dictionary has no entry for it* · *Anki Miner
  couldn't find it in its line*. Its title: *No new card for 「word」 yet.*
- A card made with *Add now* has its own title in *Needs you*: *A new card for 「word」, as you asked.*
- A card's sentence follows your Anki Miner profile's *Remove speaker names, sound effects and music notes* filter: a
  word whose spelling holds a character the filter takes out (～) is sent as the line reads after it. Your word list
  never changes; with the filter off nothing does.
- A subtitle and a video whose names differ (one in Japanese, one in romaji) pair by the same S01E02, only in that
  show's own folders, never across shows. A show with nothing paired yet pairs after one *Find video* / *Link these*;
  every later episode then pairs by itself. *Find video* never offers a video with another S01E02.

**Junban**
- Junban's preview reads a kanji card in its own sentence, as Generate does: a word known only inside a name (王 in a
  name) or under an older spelling (容子 → 様子) is known to both, so Connect never mines what the preview showed as
  known. The preview's first placement after a known-words change is faster (1.25 → 0.60 s on a 3,000-card set).

**Automatic**
- When Automatic moves your level after a Generate, *Needs you* shows one card a move: *Automatic moved to Rare: 3,900
  words on your list (was 900).* Its ? says what changes (*More words per episode* / *Fewer words per episode*, and
  what happens to your waiting cards when Connect is on). *OK* answers it; *Level…* opens *Settings › Level*. Switching
  Automatic on, or a first Generate, says nothing.

**Words (Japanese)**
- A verb's potential that is a verb of its own (休める, 近づける): after を (手を休める, 気を休める, 体を休めない), or said
  alone in its dictionary form, it is read as its own verb, and its card's front says so. 休めよ said alone stays 休む.
- 一杯 in kanji joins as one word (never 十一杯 or 一杯目), so 一杯食う, 一杯食わせる, 一杯食わす and 一杯ひっかける
  are found in kanji too.
- A card's front drops a wave dash between kana (ぐぐ～っと) unless the stretched spelling is a word of its own.
- These rules read every library again once (engine 58, store 35).

**Settings and small things**
- *Check every episode's audio first*'s ? line is one sentence.
- *Settings › App › Data credits* names Piyo's icon with hato's and tsubasa's.

**Speed**
- A warm Generate is back level with the fastest earlier build: each file's sentences are read faster. Timed side by side (one booking, 5 runs each, the fastest): a warm Generate on 2,000 files 3.0.20 10.9 · 3.0.22 11.4 · 3.0.23 11.0 s; on 20,000 files 62.3 · 62.7 · 62.6 s; the journey page on 20,000
  files 3.0.22 0.73 · 3.0.23 0.76 s.

</details>

<details>
<summary><b>Known limits</b></summary>

- **Desktop Anki must be open** for cards to be made, ordered and given sound. Chinese cards need Anki Miner 3.12 or
  later.
- **The AI voice** is a beta and Japanese only; its one-time install is large.
- A **VBR mp3 audiobook** gets no ▶ on its book's lines.
- On a **very large library** (20,000+ files), the list can hitch for a moment as a new episode comes in.
- Windows only. The installer isn't signed: Windows may say *Windows protected your PC* → **More info** →
  **Run anyway**.

</details>

## Download

| Windows 10 or 11 | `Surasura-3.0.23-setup.exe` (below) |
| :-- | :-- |

The installer isn't signed: if Windows says *Windows protected your PC*, choose **More info → Run anyway**.

Surasura 3.0 is free software (GPL-3.0-or-later): its source is on [GitHub](https://github.com/SonicSandbox/surasura).
Every bundled library's licence text ships with it (`_internal\licenses`, listed in *Settings › App › Data credits*).

**Questions, ideas, bugs:** [the Surasura Discord](https://surasura.dev/app/discord) · **Report a problem** in the app ·
[the README](https://github.com/SonicSandbox/surasura#readme)
