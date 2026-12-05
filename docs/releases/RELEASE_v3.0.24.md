# Surasura 3.0.24 — the journey's own dictionaries are back

<div align="center">

![The journey: each episode's words, one card at a time](https://raw.githubusercontent.com/SonicSandbox/surasura/v3.0.0/docs/assets/images/readme/journey.png)

**The journey shows your own dictionaries' definitions again after Anki Miner 3.14. A book lined up with its audiobook
makes its cards much faster. The journey and your level no longer wait for all of Connect's card making.**

[Download `Surasura-3.0.24-setup.exe`](#download) · [On 3.0.0 to 3.0.23?](#updating) · [Coming from 2.5?](#coming-from-25) · [What's new in 3.0](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.0)

</div>

## What's better

- **Your dictionaries on the journey again:** after Anki Miner 3.14 re-imported its dictionaries, the journey's *Yours*
  tab showed no definition for any word. It reads them again; a definition that can't be read is never kept as a miss.
- **A book lined up with its audiobook makes its cards faster:** each part is sent to Anki Miner with only its own
  words' lines, not the whole book's subtitle (a part of 4 words took 11 minutes). The cards and clips are the same.
- **The journey and your level don't wait for card making:** a Generate that is waiting goes in between two episodes,
  instead of after Connect's whole queue. *Mine now* still goes first.
- **A busy Anki is never a missing note type:** card making no longer stops on *Anki has no note type …* when Anki was
  only busy for a moment.
- **Speed:** level with 3.0.23: a warm Generate on 20,000 files 60.7 → 61.8 s; on 2,000 files 12.9 → 12.5 s, side by side.

## Before | Now

| | Before (3.0.23) | Now (3.0.24) |
| :-- | :-- | :-- |
| **The journey's *Yours* tab, Anki Miner 3.14** | No definitions | Your dictionaries' definitions |
| **A lined-up book part's cards** | The whole book's subtitle read for each part | Only the part's own lines |
| **The journey while Connect makes cards** | Waited for the whole queue | Updated between two episodes |
| **Anki busy for a moment** | *Anki has no note type …*, the episode stopped | Asked again; cards made |

## Updating

**On 3.0.0 to 3.0.23?** Surasura offers 3.0.24 by itself: press **Update now**. It updates in place; your library,
words and settings stay as they are. Nothing is read again.

**Piyo's helper running from 3.0.7 or earlier** still holds this one update: the update window asks you to **Stop it**
once. From 3.0.8 on, it steps aside by itself.

## Coming from 2.5

1. Run **`Surasura-3.0.24-setup.exe`** (no admin needed). Your **known words, word lists and settings** come with you;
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
[3.0.22](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.22) ·
[3.0.23](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.23).

<details>
<summary><b>Everything in 3.0.24, in detail</b></summary>

**The journey page**
- Anki Miner 3.14 stores each dictionary's definitions compressed, and its *Reimport All* moves every dictionary to
  that form. The journey's *Yours* tab read them as plain text, so it found no definition for any word, and one kind of
  entry (a word that points to another) emptied the whole tab. It now reads both forms. A definition that can't be
  read counts as not found for that dictionary and is never remembered as a miss; the page reads its definitions once
  again after the update.

**Connect**
- A book lined up with a one-file audiobook: each part goes to Anki Miner with a copy of the subtitle holding only the
  lines its words are on (same lines, same times, so the same cards and clips). Anki Miner reads every line of the
  subtitle it is given before it looks for a word, so each part used to read the whole book. If a line isn't found,
  the subtitle goes whole, as before.
- While Connect makes cards, a Generate the window is waiting to run (the journey's sentences, Automatic's level) goes
  in between two episodes, then card making goes on at once. Connect never stops in the middle of an episode. *Mine
  now* still goes first, and a PC strong enough to do both does both.
- When Anki is busy for a moment (a sync, a collection check), the note-type check asks again for a while instead of
  saying the note type is missing; anything else is left to Anki Miner's own check.

**Speed**
- Timed side by side (one booking, 5 runs each, the fastest): a warm Generate on 2,000 files 3.0.23 12.9 · 3.0.24 12.5 s;
  on 20,000 files 60.7 · 61.8 s; the journey page on 20,000 files 0.78 · 0.77 s.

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

## Known issue

- *Start over completely* can refuse while card making runs after a swap with Anki closed: quit Surasura and open it again. A fix is coming in an update soon.

## Download

| Windows 10 or 11 | `Surasura-3.0.24-setup.exe` (below) |
| :-- | :-- |

The installer isn't signed: if Windows says *Windows protected your PC*, choose **More info → Run anyway**.

Surasura 3.0 is free software (GPL-3.0-or-later): its source is on [GitHub](https://github.com/SonicSandbox/surasura).
Every bundled library's licence text ships with it (`_internal\licenses`, listed in *Settings › App › Data credits*).

**Questions, ideas, bugs:** [the Surasura Discord](https://surasura.dev/app/discord) · **Report a problem** in the app ·
[the README](https://github.com/SonicSandbox/surasura#readme)
