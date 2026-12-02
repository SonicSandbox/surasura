# Surasura 3.0.22 — ▶ plays every line again, real hours, the journey's marks on your cards

<div align="center">

![The journey: each episode's words, one card at a time](https://raw.githubusercontent.com/SonicSandbox/surasura/v3.0.0/docs/assets/images/readme/journey.png)

**▶ plays .mp4 and audiobook lines again, and a book lined up with its audiobook gets ▶ and ⇄. The level counts real
hours. New cards carry the journey's ✦ ⚖ 📖 marks, and *Needs you* says why each swap waits.**

[Download `Surasura-3.0.22-setup.exe`](#download) · [On 3.0.0 to 3.0.21?](#updating) · [Coming from 2.5?](#coming-from-25) · [What's new in 3.0](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.0)

</div>

> ⚠️ **Your library is read again once after the update.** The first Generate takes longer, once: about
> 1 min 30 s instead of 11 s on a 2,000-file library (about 15 min instead of 1 min on 20,000
> files). After that, the usual short ones. The first sync with Anki reads all your cards once, and Connect gives
> your cards' tags their new names once, the next time it runs with Anki open.

## What's better

- **▶ plays again** on the lines of .mp4 episodes and of audiobook transcripts on the journey page.
  - **A book lined up with its audiobook** gets ▶ and ⇄ on its lines too: ▶ plays the part of the audiobook that
    says the line.
- **Real hours:** the level's hours count each show and video at its own length, and books at your
  ***Reading speed*** (*Settings › Level*; its ? says how to measure yours in 5 minutes). Each file's length is read
  with the one-time re-read after the update.
- **The journey's ✦ ⚖ 📖 marks on your cards** (*✦ ⚖ 📖 marks on your cards*, on by default): new cards in Junban's
  order carry them. Cards you've already studied are left as they are.
- **Settings › Anki & mining, re-ordered:** *Your cards* · *While you review* · *How mining runs* · *Cards already in
  Anki*. *Card sentences* sits near the top.
  - ***While cards are made*** — *Quiet* · *Automatic* · *Fast* — replaces *Clips cut at once* and the low-priority
    switch; your old choice carries over.
  - *Only i+1* is gone; *More video folders* is now *Videos kept elsewhere*, under *More options*.
- ***Needs you* says why a swap waits:** one line per word, with its reason. A waiting swap is tried again after
  each Generate.
- ***Add now* on a card you edited in Anki** makes a new card and leaves yours untouched; it gets its own line in
  *Needs you*. ⇄ finds a word's lines when your card spells it another way.
- ***Make my new cards again…*** keeps only cards you know or have studied. Its sheet shows a table of what goes,
  and a second tick, *Also flagged cards and ones you asked for*.
- **The journey page:**
  - In the list view, ⇄ and a click act on their own card, and the line you chose stays marked on it.
  - The line your card holds says *On your card*.
  - Meanings show *Yours, then English*.
  - Focus keeps the meaning column (or *Hide it*, in the page's ⚙).
  - The page draws as fast as in 3.0.21 again.
- **Clearer card tags:** where a card was first met, and where its sentence is from now.
- **Words (Japanese):** a compound whose reading doesn't say one of its parts (毒棘) stays one word: knowing it no
  longer marks that part known.
- **A show hato drops into its series folder** joins, groups and lists like any other show.
- **Fixes:**
  - When the window is held for a second or more, the app's log now says what held it, so a *Report a problem*
    shows it.
  - The AI voice's guide scrolls on short screens; mid-install, its *Needs you* card shows the step, and the guide
    opens at it.
- **Speed:** a warm Generate on 20,000 files 62.6 → 62.2 s, on 2,000 files 11.2 → 11.1 s, side by
  side with 3.0.21; the journey page 0.78 → 0.75 s.

## Before | Now

| | Before (3.0.21) | Now (3.0.22) |
| :-- | :-- | :-- |
| **▶ on .mp4 and audiobook-transcript lines** | Didn't play | Plays |
| **A book lined up with its audiobook** | No ▶ or ⇄ on its lines | ▶ and ⇄ |
| **The level's hours** | Every file the same length | Each file's own length, books at *Reading speed* |
| **A swap waiting in *Needs you*** | "No other sentence" | Each word and its reason; tried again after a Generate |
| ***Add now* on a card you edited** | Swapped your card | A new card; yours untouched |

## Updating

**On 3.0.0 to 3.0.21?** Surasura offers 3.0.22 by itself: press **Update now**. It updates in place; your library,
words and settings stay as they are. Your library is read again once: the first Generate takes longer, once
(about 1 min 30 s instead of 11 s on 2,000 files).

**Piyo's helper running from 3.0.7 or earlier** still holds this one update: the update window asks you to **Stop it**
once. From 3.0.8 on, it steps aside by itself.

## Coming from 2.5

1. Run **`Surasura-3.0.22-setup.exe`** (no admin needed). Your **known words, word lists and settings** come with you;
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
[3.0.21](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.21).

<details>
<summary><b>Everything in 3.0.22, in detail</b></summary>

**▶ and ⇄ on the journey page**
- ▶ on a line the page plays from its own file (an .mp4 episode, an audiobook transcript) built a wrong address since
  3.0 (the folder and the file joined without a `/`): it plays now.
- A book lined up with its audiobook: ▶ plays the whole part of the audiobook that holds the line (a line said over
  two parts plays both); ⇄ and *Add now* work on its lines. A VBR mp3 audiobook gets no ▶ on its lines (seeking in it
  is a second or two off).
- In the list view, ⇄, ▶, ⚑ and a click on a line act on the card they're on (before, on the top card), and the line
  you chose is marked on its own card while the page is open.
- The line your card holds says *On your card*; a word whose card sentence isn't among its lines shows
  *Surasura's pick* first. The first known-words sync after the update reads all your cards once to learn their lines.
- *Meanings* shows *Yours, then English* unless you chose otherwise. *In Focus*: *Keep the meaning column* (the
  default) or *Hide it*, in the page's ⚙ and *Settings › Journey*.
- The chosen line is marked apart from the hover; the page's scrollbars are thin and themed.
- The page draws as fast as in 3.0.21 again: your own dictionaries' answers are kept on disk between draws (in the
  local data folder, never in the files *Report a problem* sends; *Start over* moves them with the rest).

**The level's hours**
- The level card's hours count each subtitle and video at its own length and each book at *Reading speed* (characters
  a minute; about 300 is comfortable; its ? says how to measure yours). A book lined up with its audiobook counts at
  reading speed.
- *Episode length when a file has no times* (advanced) counts the files without times.
- Each file's length is read with the one-time re-read after the update. A file it can't open (a drive unplugged)
  counts as before and is tried again the next time your library is read; lengths still missing are read in the
  background, 500 files a step, so a Generate never waits long for them.

**Cards and Connect**
- ✦ ⚖ 📖 marks on your cards (*Settings › Card order*, on by default): new cards in Junban's order get the journey's
  marks as tags (✦ high leverage · ⚖ almost all from one part of your library · 📖 a word you'll read more than hear),
  kept true at each re-order. Cards you've studied keep what they had; cards studied before 3.0.22 get none.
- Clearer tag names: `Surasura::first-met::<show>::s01e02` (where a card was first made), `Surasura::sentence::<show>::s01e02`
  (where its sentence is from now: ⇄ rewrites it, Undo puts it back), `Surasura::up-next::<show>` (Junban's). A book
  has no episode part. Your existing cards are renamed once, the next time Connect runs with Anki open (never while
  you review); `surasura-cli undo --tag-names` puts the old names back.
- *Add now* on a word whose card you changed in Anki to another word makes a new card; your edited card is left as it
  is. *Needs you* says so on its own line. ⇄ on a card you edited the same way makes a new card too.
- ⇄ asks for the word as your list spells it, so a card spelled another way (投げつける for 投げ付ける) finds its lines.
- *Needs you*: a swap waiting for a sentence shows one line per word and why — the only sentence is the card's own,
  the others are in books, their videos weren't found, the word isn't in your list as written, or the next Generate
  reads them again. A waiting swap is tried again after each Generate.
- *Make my new cards again…* keeps only cards you've marked Known or studied. Its sheet shows a table of what goes and
  what stays; the second tick, *Also flagged cards and ones you asked for*, takes flagged cards and the ones you asked
  for with ⇄ or *Add now* as well. *Put back…* brings them back with their flags.
- The AI voice's guide scrolls on short screens; mid-install, its *Needs you* card says *Setting up the AI voice ·
  step N of 6* with *Show it*, and the guide opens at that step. *Try it here* counts the seconds as it works.
- A show hato drops into its series folder joins its show, groups and lists like any other show.

**Settings**
- *Anki & mining* in four groups: *Your cards* (Connection, Cards made for you, New cards a day, Card sentences, Card
  sound) · *While you review* · *How mining runs* (*Learn two shows at once* moved here) · *Cards already in Anki*.
- *While cards are made*: *Quiet* (one clip at a time, only when nothing else needs your PC) · *Automatic* · *Fast*
  (as many as this PC holds). It replaces *Clips cut at once* and the low-priority switch: low priority or one clip →
  *Quiet*, six → *Fast*, the rest → *Automatic*.
- *Only i+1* is retired (your plan reads as Coverage; the first Generate after the update is a full one).
- *More video folders* → *Videos kept elsewhere*, under *More options*.
- *Add sound*'s line says how many cards wait for the AI voice, and when.
- Piyo has its own logo in *Settings*.

**Words and Generate**
- A compound whose reading doesn't say one of its parts (毒棘: 棘 isn't said as とげ in it) is never read through that
  part: knowing the compound doesn't mark that part known, and the part gets no credit from it. Its parts that are
  said keep theirs (毒).
- These rules read every library again once (engine 57, store 34).

**Fixes**
- When the window's thread is held for a second or more, one line in the app's log says for how long, on which page,
  and which jobs ran (no words of yours, only file names). *Report a problem* carries it.

**Timed side by side** (one booking, 5 runs each): a warm Generate on 2,000 files 3.0.20 11.3 · 3.0.21
11.2 · 3.0.22 11.1 s; on 20,000 files 60.5 · 62.6 · 62.2 s; the journey page on 20,000 files
0.78 → 0.75 s.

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

| Windows 10 or 11 | `Surasura-3.0.22-setup.exe` (below) |
| :-- | :-- |

The installer isn't signed: if Windows says *Windows protected your PC*, choose **More info → Run anyway**.

Surasura 3.0 is free software (GPL-3.0-or-later): its source is on [GitHub](https://github.com/SonicSandbox/surasura).
Every bundled library's licence text ships with it (`_internal\licenses`, listed in *Settings › App › Data credits*).

**Questions, ideas, bugs:** [the Surasura Discord](https://surasura.dev/app/discord) · **Report a problem** in the app ·
[the README](https://github.com/SonicSandbox/surasura#readme)
