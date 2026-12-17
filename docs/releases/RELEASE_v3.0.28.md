# Surasura 3.0.28 — a new Settings, finished videos read where they are, auto-captions heard first

<div align="center">

![The journey: each episode's words, one card at a time](https://raw.githubusercontent.com/SonicSandbox/surasura/v3.0.28/docs/assets/images/readme/journey.png)

**Settings is rebuilt around a few questions. Finished reads a folder of videos you've watched where it is. A YouTube
video with only automatic captions waits until Anki Miner has heard its words. The journey opens on your study order,
and *Needs you* gathers many swaps into one card.**

[Download `Surasura-3.0.28-setup.exe`](#download) · [On 3.0.0 to 3.0.27?](#updating) · [Coming from 2.5?](#coming-from-25) · [What's new in 3.0](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.0)

</div>

> ⚠️ **Your library is read again once after the update.** The first Generate reads every file again, so it takes about
> as long as your library's first read did. After that, Generates read your saved words as before.

## What's better

- **A new Settings:** *Your setup* on top: eight stones (Anki, Level, Practicing, Length, Spoilers, Card, Ahead, Shelf),
  each with your answer; a press goes there. Every chapter asks one question at a time, with ⁂ for the rarer options.
  *Card look* shows the card beside its options. **Tools** has its own screen: each tool's panel, and *What’s taking
  space?* on this PC. `/` searches every setting.
- **Finished videos, read where they are:** *Finished › A folder…* reads a folder of videos you've watched in place
  (nothing is copied) and finds their subtitles as Current does. A row says what waits (*Ep 1–3 · No subtitles yet ·
  2*); the toast says *Added 3 to Finished · 2 wait for subtitles*, with **Undo**.
- ***Hear auto-captions*:** a YouTube video whose only captions in your language are YouTube's automatic ones waits
  until Anki Miner hears its words, then comes in with what was heard. A row in *Tools › YouTube*, on by default; it
  needs Anki Miner's speech model already installed, and the YouTube risk tick on.
- **The journey opens on your *Study order*.** Under *By leverage*, ↑ / ↓ walk one list across every episode, as 順
  orders your cards. A word 順 brings forward in Anki for a later word's sentence is marked *⇡ for* that word.
- ***Needs you*:** two or more swaps you haven't answered are one card, *Swapped N words' sentences*: a row per word
  with its own Undo, plus *Undo all* and *Keep all*. *Anki isn't open* goes as soon as Anki answers.
- **Reviewing in Anki stays smooth:** words you learn while reviewing make one Generate per review spell, not one each,
  and it waits while Anki's reviewer is open.
- **Connect makes cards faster:** under *Card sentences: Best*, Anki Miner gets only the lines near each word from the
  other episodes it borrows from, and an Anki Miner that offers it keeps one session between calls.
- **Piyo** practises in more ways: scored feedback (what was right, each mistake and why, a score), recognize, cloze,
  write and a *workout* aimed at your top mistakes, and *how you're doing* over the last 90 days.
- **bilibili.com** titles get their video's thumbnail as their cover while *Download covers* is on.

## Before | Now

| | Before (3.0.27) | Now (3.0.28) |
| :-- | :-- | :-- |
| **Settings** | 3.0's page of sections | *Your setup*'s stones, one question at a time, ⁂ for more |
| **A folder of videos you've watched** | Copied as text, its videos skipped | Read where it is, its subtitles found |
| **A YouTube video with auto-captions only** | Came in with YouTube's captions | Heard by Anki Miner first |
| **The journey's first view** | The page's own last choice | Your *Study order* (Settings) |
| **Several swaps on *Needs you*** | A card each | One card, a row each |
| **The meaning pane, left shown** | *Opening your dictionaries…* until pressed twice | Filled on opening |

## Updating

**On 3.0.0 to 3.0.27?** Surasura offers 3.0.28 by itself: press **Update now**. It updates in place; your library,
words and settings stay as they are. Your library is read again once: the first Generate reads every file again, so it
takes about as long as your library's first read did. Later Generates read your saved words as before.

**Piyo's helper running from 3.0.7 or earlier** still holds this one update: the update window asks you to **Stop it**
once. From 3.0.8 on, it steps aside by itself.

## Coming from 2.5

1. Run **`Surasura-3.0.28-setup.exe`** (no admin needed). Your **known words, word lists and settings** come with you;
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
[3.0.25](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.25) ·
[3.0.26](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.26) ·
[3.0.27](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.27).

<details>
<summary><b>Everything in 3.0.28, in detail</b></summary>

**Settings**
- Every setting has one place: a chapter's row, a tool's panel, or under ⁂. The setup stones show each answer and say
  which come next.

**Finished**
- One show shows as one row; a title is the show's name (a season folder gives *<show> Season N*), never a folder's
  path; a book's title is its file's name without a download site's tag. Titles a library already
  holds are repaired once, with one Undo.
- *Add what you finished before…* takes an EPUB (split into its parts as the library does). A file it can't take is
  named with the reason.
- A folder that overlaps one Surasura already reads is refused with a line; *Stop adding* takes the whole read back.
- *Settings › Your folders* shows such a folder as *✓ Finished · N episodes*.

**Cards and Connect**
- A swap whose card can't be rendered is tried again in place; a second failure fails the job, and the swap stays
  in place. It is never turned into a new card.
- *Card sentences: Best* borrows another episode's line only when that line gives the word's own card (それじゃ is no
  longer cut from a それじゃあ line), under *Spoilers* too.
- One line gives one card: a pick never gives a line another of its cards already holds.
- Phrase cards (必要とする, 距離を置く) get a pitch colour from their first content word, and a phrase card never takes
  a neighbouring word's 例文. A set phrase on the list finds its 例文.
- A book line on two rows counts its row break as one space, as its card shows it, for *Never longer than*.
- While Connect makes cards, the library's helper starts at most once every 5 minutes; on a laptop, New arrivals'
  estimates wait their turn as heavy work.

**The journey**
- The meaning pane, left shown, fills when the journey opens (in 3.0.27 it showed *Opening your dictionaries…* until
  pressed twice).
- A pre-studied mark the library answered *busy* is sent again by itself, so Connect's *Mine only episodes I’ve
  pre-studied* no longer waits on it.
- The menu says *By leverage* (was *Most frequent first*), as Settings does.

**Words (Japanese)**
- Set phrases written with 亡き (亡き父, 亡き者, 亡き後, 完膚なきまで) are found only where the text writes き: no longer in
  じゃない父 or そうじゃない者.

**Library**
- + Add lists *YouTube or bilibili…* after a restart, without opening Settings first.
- A *Video Transcripts* download that made nothing says why (a bilibili.com link without a sign-in points to ⋯ ›
  *bilibili.com sign-in*).
- Marking an episode Done in Current decides its join faster on a big library.

</details>

<details>
<summary><b>Known limits</b></summary>

- **Desktop Anki must be open** for cards to be made, ordered and given sound. Chinese cards need Anki Miner 3.12 or
  later.
- **The AI voice** is a beta and Japanese only; its one-time install is large.
- A **VBR mp3 audiobook** gets no ▶ on its book's lines.
- On a **very large library** (20,000+ files), the list can hitch for a moment as a new episode comes in.
- ***Hear auto-captions*** needs Anki Miner's speech model already installed (Surasura never downloads it); without
  it, such a video comes in with YouTube's captions, as before.
- **bilibili.com** needs your own sign-in (Firefox's, or a cookies.txt file): without it, its links are turned away.
- Windows only. The installer isn't signed: Windows may say *Windows protected your PC* → **More info** →
  **Run anyway**.

</details>

## Download

| Windows 10 or 11 | `Surasura-3.0.28-setup.exe` (below) |
| :-- | :-- |

The installer isn't signed: if Windows says *Windows protected your PC*, choose **More info → Run anyway**.

Surasura 3.0 is free software (GPL-3.0-or-later): its source is on [GitHub](https://github.com/SonicSandbox/surasura).
Every bundled library's licence text ships with it (`_internal\licenses`, listed in *Settings › App › Data credits*).

**Questions, ideas, bugs:** [the Surasura Discord](https://surasura.dev/app/discord) · **Report a problem** in the app ·
[the README](https://github.com/SonicSandbox/surasura#readme)
