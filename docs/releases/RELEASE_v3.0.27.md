# Surasura 3.0.27 — spoiler-safe sentences, Coverage % by sentences, a Swap that asks

<div align="center">

![The journey: each episode's words, one card at a time](https://raw.githubusercontent.com/SonicSandbox/surasura/v3.0.27/docs/assets/images/readme/journey.png)

**Card sentences only from what you've watched, if you like. Coverage % counts the sentences you can follow. ⇄ on a
card Surasura didn't make asks before it touches it. bilibili.com links in Video Transcripts, and a book's card waits
for a sentence within your limit.**

[Download `Surasura-3.0.27-setup.exe`](#download) · [On 3.0.0 to 3.0.26?](#updating) · [Coming from 2.5?](#coming-from-25) · [What's new in 3.0](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.0)

</div>

> ⚠️ **Your library is read again once after the update.** The first Generate reads every file again, so it takes about
> as long as your library's first read did (Japanese a little longer than before). After that, Generates read your saved
> words as before.

## What's better

- ***Spoilers*:** *Settings › Sentences › Spoilers* is *Allowed* · *Next episode only* · *None*. Under *None* a card's
  sentence comes only from what you've watched; a word with no such line waits, and the journey says *No sentence yet
  from what you've watched*. While it filters, a title's ⋯ › *Seen it before* counts a title you saw elsewhere as
  watched. Switching it on offers once, on *Needs you*: *Swap them* or *Leave them* for the cards you haven't studied
  yet.
- ***Sentences from*:** *Settings › Sentences › More options* leans card sentences toward kinds of content (▲ More ·
  Normal · ▼ Less): *All normal* · *Real speech* · *Anime* · *Spoken words* (Japanese). A clearer sentence still wins.
- **Coverage % counts sentences:** *Choose words by › Coverage %* is now the share of your sentences with no new word
  (80 % to start). *As I’ll meet it* fills each episode in turn; *By leverage*, the whole library. Already on Coverage %?
  Your target is moved over once: *💬 Coverage % now counts sentences: your N% of words → M% of sentences*.
- ***Best to mine next*:** with *Word list* chosen, the link at the right of Current's heading ranks your titles by new
  words an hour (*Whole show* · *Next 2 hours*); ↑ puts one at the top of Current.
- **⇄ on a card Surasura didn't make asks:** *Same card, new sentence* (it keeps its reviews) or *A new card*. *Use this
  every time* saves it as *Settings › Anki & mining › Cards Surasura didn't make*. A new card no longer copies another
  tool's fields, and a ヒント stays.
- **Words new since you pre-studied an episode** get a ● in the journey and *● N new words since you pre-studied it* on
  its stone. With *Mine only episodes I’ve pre-studied* on, they wait until you step onto them; *Mine* makes them anyway.
- **Book cards and *Never longer than*:** a word never takes a sentence past your limit if it has one within it; if
  all its sentences are past it, *All sentences in this file exceed your limit. This word waits for a shorter
  sentence.* A spoken passage past the limit becomes the book's text card. An audiobook's own subtitle markup (`<i>`,
  `{\an8}`) no longer counts toward the limit.
- **bilibili.com:** *Video Transcripts* takes bilibili.com links, signed in through ⋯ › *bilibili.com sign-in* (Firefox
  or a cookies.txt file, with its own tick); *Preview Against Library* and Connect's cards work from them too. Surasura
  keeps only the browser's name or the file's place, never a password or a cookie.
- ***Needs you*:** OK and Undo react the moment you press. ▶ on a subtitle-timing line opens the video in your player
  (mpv, VLC, MPC, PotPlayer) with that subtitle, just before the spot.
- **The journey:** a sentence's marks are icons in one column at its right — ★ *On your card*, ☆ *Surasura's pick*,
  ⧗ asked — their words on hover. Pressing a line again retries Connect: *蜘蛛の糸: asking Connect again to make its card.*
- **Connect:** an episode shows *Checking* while its audio is listened to, and listens once, not at every job. The ✓
  hover names words that got no card, and why. A part that keeps failing ends with *Try again* instead of retrying
  for ever.
- ***Learn two shows at once*** (順): each show's cards follow your *Study order*.
- **Piyo** practises the cards you struggle with that come up in your next episodes, or in one title.
- **Words (Japanese):** a subtitle line with a space where its row broke is read on each side of the space (焦るな);
  言いたげ, a sound said twice (タタッ) and more set phrases (お待たせしました, 何としてでも) are read right.
- **Words (Chinese):** 十几本书, 十分想念 and 看不到 are read as their words; a line said again and again no longer
  joins as a show's term. **Chinese パターン data, version 5:** in Anki Backfill, *Get data…* then *Download*.

## Before | Now

| | Before (3.0.26) | Now (3.0.27) |
| :-- | :-- | :-- |
| **Sentences from episodes you haven't watched** | Always possible | *Spoilers*: *Allowed* · *Next episode only* · *None* |
| **Coverage %** | The share of words you know | The share of sentences with no new word |
| **⇄ on a card Surasura didn't make** | Always a new card | Asks: *Same card, new sentence* or *A new card* |
| **A book word whose sentences are all too long** | Its card went past *Never longer than* | It waits for a shorter sentence |
| **A Japanese line with a space where its row broke** | Words joined across the space | Read on each side |
| ***Learn two shows at once*** | Each show's highest-Score word first | Each show in your *Study order* |
| ***Needs you*'s OK / Undo** | A lag before the card changed | At the press |

## Updating

**On 3.0.0 to 3.0.26?** Surasura offers 3.0.27 by itself: press **Update now**. It updates in place; your library,
words and settings stay as they are. Your library is read again once: the first Generate reads every file again, so it
takes about as long as your library's first read did. Later Generates read your saved words as before.

**Piyo's helper running from 3.0.7 or earlier** still holds this one update: the update window asks you to **Stop it**
once. From 3.0.8 on, it steps aside by itself.

## Coming from 2.5

1. Run **`Surasura-3.0.27-setup.exe`** (no admin needed). Your **known words, word lists and settings** come with you;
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
[3.0.26](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.26).

<details>
<summary><b>Everything in 3.0.27, in detail</b></summary>

**Spoilers**
- *Allowed* (the default) is as before. *None*: sentences from episodes you've marked watched, finished titles, and the
  earlier episodes of a show you've started. *Next episode only*: also the next episode of each show you've started,
  and the very next one in your order.
- A word with no watched line waits (Connect says *Its words wait for a sentence from what you've watched*); turn on
  *Keep studying watched episodes* for its card right after you watch. *Card sentences* is greyed under *None*.
- *Mine this* / *Mine now* on an unwatched episode still use its own lines (your press).
- The offer when you switch it on leaves alone any card studied since (*· 1 studied since: left as it is*).
- A fallback line that fails, a restart, or a change of the setting never sends a word from an unwatched episode.

**Sentences from**
- One line per kind of content (*What is it?*'s names, then *Video*), each ▲ More · Normal · ▼ Less: a kind set ▲ wins
  a close call for a card's sentence, ▼ loses one; nothing is ever removed.
- *Spoken words count double* (Japanese): kana words, set phrases and sound words pull twice as hard toward the lines
  you set.

**Coverage %**
- The ? reads *💬 Sentences with no new word, in %*. The move rounds down, so a target you had met stays met.
- With the target already met, the journey shows no new words instead of the last Generate's.

**Cards and Connect**
- ⇄ on a card Surasura didn't make: a note type Surasura's cards don't use can only get *A new card* (the ask says so).
  Several swaps stopped for one reason show as one *Needs you* card; ✕ drops them, nothing changes in Anki.
- A part that stops on the same error twice, or on any three in a row, ends with one *Needs you* line and *Try again*.
- A per-language *Keep up to* reads right on *Needs you*, and changing it no longer resets the other language's.
- A kana card marked known from Anki keeps its sentence, so かなう reads as 敵う.
- A deleted Swap's new card whose old card is still in Anki is never asked about.
- *Leave them*'s tip: *Nothing changes: your words stay as they are, and these cards aren't made again*.
- Two presses on one word from two places make one ask.
- ▶ no longer says the library can't be read when Surasura is saving at that moment.
- A word index from another Surasura version is read as not built yet everywhere (Generate, 順), never misread.

**Pre-studied episodes**
- The dot before a word goes once you step onto it (arrow, click, the rail; in List, a press on its card).
- Episodes pre-studied before the update start counting from the first Generate after it.

**Library**
- Undo of *Same show as…* gives the kept title its own subtitles back.

</details>

<details>
<summary><b>Known limits</b></summary>

- **Desktop Anki must be open** for cards to be made, ordered and given sound. Chinese cards need Anki Miner 3.12 or
  later.
- **The AI voice** is a beta and Japanese only; its one-time install is large.
- A **VBR mp3 audiobook** gets no ▶ on its book's lines.
- On a **very large library** (20,000+ files), the list can hitch for a moment as a new episode comes in.
- **bilibili.com** needs your own sign-in (Firefox's, or a cookies.txt file): without it, its links are turned away.
- Windows only. The installer isn't signed: Windows may say *Windows protected your PC* → **More info** →
  **Run anyway**.

</details>

## Download

| Windows 10 or 11 | `Surasura-3.0.27-setup.exe` (below) |
| :-- | :-- |

The installer isn't signed: if Windows says *Windows protected your PC*, choose **More info → Run anyway**.

Surasura 3.0 is free software (GPL-3.0-or-later): its source is on [GitHub](https://github.com/SonicSandbox/surasura).
Every bundled library's licence text ships with it (`_internal\licenses`, listed in *Settings › App › Data credits*).

**Questions, ideas, bugs:** [the Surasura Discord](https://surasura.dev/app/discord) · **Report a problem** in the app ·
[the README](https://github.com/SonicSandbox/surasura#readme)
