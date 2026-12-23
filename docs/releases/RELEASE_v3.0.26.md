# Surasura 3.0.26 — two fixes: ⇄ onto a book's line, and Connect with two languages

<div align="center">

![The journey: each episode's words, one card at a time](https://raw.githubusercontent.com/SonicSandbox/surasura/v3.0.26/docs/assets/images/readme/journey.png)

**⇄ onto a book's or a text's line rewrites the card instead of stopping with an error, and a swap stuck on that error
finishes by itself. Connect starts again when your other language's word index is from an older Surasura.**

[Download `Surasura-3.0.26-setup.exe`](#download) · [On 3.0.0 to 3.0.25?](#updating) · [Coming from 2.5?](#coming-from-25) · [What's new in 3.0](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.0)

</div>

## What's better

- **⇄ onto a book's or a text's line:** when a card's new sentence comes from a book or a text, ⇄ now rewrites the
  card (*Same card, new sentence*: the same card, its reviews kept) or makes its new card (*A new card*). Before, it
  stopped with an error in *Needs you*.
- **A swap stuck on that error finishes by itself** after the update, and its *Needs you* card goes.
- **Connect with two languages:** if the language you aren't studying had a word index from an older Surasura, Connect
  (and `surasura-cli`) refused to start. Now it starts; only a word index from a *newer* Surasura is refused, with what
  to do.

## Before | Now

| | Before (3.0.25) | Now (3.0.26) |
| :-- | :-- | :-- |
| **⇄ onto a book's or a text's line** | An error in *Needs you*; the swap never finished | The card is rewritten (or its new card made) |
| **Connect, other language's index from an older Surasura** | Refused to start | Starts |

## Updating

**On 3.0.0 to 3.0.25?** Surasura offers 3.0.26 by itself: press **Update now**. It updates in place; your library,
words and settings stay as they are. Nothing is read again: the first Generate takes its usual time.

**Piyo's helper running from 3.0.7 or earlier** still holds this one update: the update window asks you to **Stop it**
once. From 3.0.8 on, it steps aside by itself.

## Coming from 2.5

1. Run **`Surasura-3.0.26-setup.exe`** (no admin needed). Your **known words, word lists and settings** come with you;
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
[3.0.23](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.23) ·
[3.0.24](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.24) ·
[3.0.25](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.25).

<details>
<summary><b>Everything in 3.0.26, in detail</b></summary>

**⇄ onto a book's or a text's line**
- A swap whose new line is a book's or a text's (an episode with no video) stopped before Anki Miner was asked, with an
  error in *Needs you*, in both swap kinds. Anki Miner now renders that line as it mines a book's: *Same card, new
  sentence* rewrites the card in place (the same note, its reviews and review history kept); *A new card* makes the new
  card beside the old one.
- On a plain book's or text's line, the card's sentence sound and picture are left empty: the line has none.
- When the installed Anki Miner can't read books yet, the swap waits, as mining a book does, instead of giving up.
- A swap stuck on this error is read back and finished at the next look after the update; its *Needs you* card closes.

**Connect and `surasura-cli` with two languages**
- Every command checked both languages' word indexes and refused when either came from an older Surasura. After an
  update the window rebuilds the language you have open within seconds, but the other language's stayed old, so Connect
  stayed locked out.
- Now a command checks only the languages it works on (its `--lang`, or the language Surasura is set to; Connect: each
  language you have set up). An older word index is read as not built yet and built again by the next Generate that
  needs it. Only a word index from a newer Surasura is refused: *Your word index was last used by a newer Surasura.
  Update Surasura to use it here.*
- `surasura-cli known` never answers from an older word index's saved known words.

</details>

<details>
<summary><b>Known limits</b></summary>

- **Desktop Anki must be open** for cards to be made, ordered and given sound. Chinese cards need Anki Miner 3.12 or
  later.
- **The AI voice** is a beta and Japanese only; its one-time install is large.
- A **VBR mp3 audiobook** gets no ▶ on its book's lines.
- On a **very large library** (20,000+ files), the list can hitch for a moment as a new episode comes in.
- A **Chinese line said again and again** across many files can join its characters as a show's term: *A show's own
  names and terms* turns that off.
- Windows only. The installer isn't signed: Windows may say *Windows protected your PC* → **More info** →
  **Run anyway**.

</details>

## Download

| Windows 10 or 11 | `Surasura-3.0.26-setup.exe` (below) |
| :-- | :-- |

The installer isn't signed: if Windows says *Windows protected your PC*, choose **More info → Run anyway**.

Surasura 3.0 is free software (GPL-3.0-or-later): its source is on [GitHub](https://github.com/SonicSandbox/surasura).
Every bundled library's licence text ships with it (`_internal\licenses`, listed in *Settings › App › Data credits*).

**Questions, ideas, bugs:** [the Surasura Discord](https://surasura.dev/app/discord) · **Report a problem** in the app ·
[the README](https://github.com/SonicSandbox/surasura#readme)
