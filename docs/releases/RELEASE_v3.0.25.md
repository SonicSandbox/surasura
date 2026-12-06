# Surasura 3.0.25 — your own word list, *Known sentences*, a Chinese show's names

<div align="center">

![The journey: each episode's words, one card at a time](https://raw.githubusercontent.com/SonicSandbox/surasura/v3.0.25/docs/assets/images/readme/journey.png)

**Bring a word list and Surasura picks only its words, for your list and for Connect's cards. An episode's score can
count the sentences you can follow, not only the words. A Chinese show's names and terms stay one word, and *Ignore
names* works for Chinese.**

[Download `Surasura-3.0.25-setup.exe`](#download) · [On 3.0.0 to 3.0.24?](#updating) · [Coming from 2.5?](#coming-from-25) · [What's new in 3.0](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.0)

</div>

> ⚠️ **Your library is read again once after the update.** The first Generate takes longer, once: about 1 min 30 s on a
> 2,000-file library (about 15 min on 20,000 files). After that, the usual short ones.

## What's better

- **Your word list:** *Settings › Level › Choose words by* is *Level* · *Coverage %* · *Word list*, each language its
  own. Choose *Word list*, pick a `.txt` or `.csv`, and only its words that are in your library and not known yet are
  picked.
- **Connect mines by your list:** with *Word list* chosen, Connect makes cards only for your list's words, a word added
  since the last Generate too.
- ***Known sentences*:** *Settings › Content › Each episode's score* can be *Known sentences*: the share of an
  episode's sentences where you know every word. Up next then says *N% of its sentences have no new word*; the other
  score is on the hover.
- **A Chinese show's names:** characters a show keeps using together (阿兹克, 魔药) become one word (*A show's own names
  and terms*, on), a name before 先生 or 小姐 stays whole, and *Ignore names* works for Chinese too.
- **Words (Chinese):** 三本书, 这本书, 非常高兴 and 看电视 are read as their own words (本 + 书, 非常 + 高兴, 看 + 电视).
- **Chinese パターン data, version 4:** Anki Backfill offers *Get data…* again: press *Download* once.
- **Many known words at once:** in *Your words*, a mark turns at once, and Ctrl / Shift click picks many: *Still
  learning · N* or *Known · N*, with *Undo*.
- **Known words from a list:** *Migaku or a list…* imports a plain list of words too, and asks to *Add to known words*
  when you have some. A Migaku import counts a word known only when Migaku says *Known*.
- **The journey shows the card you asked for:** a line you press ⇄ on says *⧗ Card asked*, then *Making its card*, then
  *On your card* (or *No card yet*, with why).
- **Cards and Connect:**
  - ⇄ finds a new sentence for a card whose word your list spells another way (塊, やたら); in *Same card, new
    sentence* a known word swaps too.
  - A card made without the sound or picture it should have is made again; short twice, *Needs you* says so.
  - *Ready to watch* means every word is learned: a card made but never studied no longer counts.
- ***Start over completely* and *Move my library* stop card making first,** instead of refusing while Connect waits
  (3.0.24's known issue, fixed).
- **Transcripts with no punctuation** (a YouTube video's captions) are cut into sentences, so their words get example
  sentences. A subtitle line where two speakers each start with a dash is two sentences.
- **Speed:** a warm Generate on 20,000 files 59.4 → 59.9 s; on 2,000 files 10.7 → 10.8 s; the journey page 0.77 → 0.80 s, side by side with
  3.0.24. Each Generate now also counts *Known sentences*: about 0.6 s more on 20,000 files.

## Before | Now

| | Before (3.0.24) | Now (3.0.25) |
| :-- | :-- | :-- |
| **Choosing your words** | *Level* or *Coverage %*, one choice for both languages | *Level* · *Coverage %* · *Word list*, each language its own |
| **An episode's score** | Known words only | *Known words* or *Known sentences* |
| **A Chinese show's names (阿兹克)** | Cut into single characters | One word; *Ignore names* can leave them out |
| ***Start over* / *Move my library* while Connect waits** | Refused: quit and open again | Card making stops first, then it goes on |
| **Marking many known words** | One at a time, each greyed until written | Many at once, with *Undo* |

## Updating

**On 3.0.0 to 3.0.24?** Surasura offers 3.0.25 by itself: press **Update now**. It updates in place; your library,
words and settings stay as they are. Your library is read again once: the first Generate takes longer, once
(about 1 min 30 s on 2,000 files).

**Piyo's helper running from 3.0.7 or earlier** still holds this one update: the update window asks you to **Stop it**
once. From 3.0.8 on, it steps aside by itself.

## Coming from 2.5

1. Run **`Surasura-3.0.25-setup.exe`** (no admin needed). Your **known words, word lists and settings** come with you;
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
[3.0.24](https://github.com/SonicSandbox/surasura/releases/tag/v3.0.24).

<details>
<summary><b>Everything in 3.0.25, in detail</b></summary>

**Your word list**
- *Settings › Level › Choose words by* (its ?: *Your level, a coverage target, or a list you bring*): *Level* ·
  *Coverage %* · *Word list*. The choice and Coverage %'s target are each language's own.
- *Word list* with no list yet opens the picker (`.txt` or `.csv`: one word a line, or the first column); *Cancel* puts
  the choice back. A file that can't be read is said in the bar and nothing changes.
- The row *Your word list* shows the list's name and size, *Change…* · *Remove…*, and four numbers: *to learn here* ·
  *you know* · *not in your library* · *only in longer words* (*Copy* copies the words not in your library; *See ›* shows
  the ones met only inside longer words). The row carries a caution: *⚠ Are you sure? A general list may not match
  what you watch.*
- While the list picks, *Level*, Automatic's floor, *A word must appear at least* and *Cards for every new word* go
  quiet (*Off while your word list picks your words*), values kept. The level's readout says *Your word list picks your
  words: N to learn* · *Change ›*; the bar's chip says *Word list*.
- A list whose file is gone says *Your word list isn't there any more: your level picks your words.* with *Choose a
  list…*. *Remove…* puts the list in the trash, kept, and your level picks again.
- Generate lists only the list's words in your library you don't know yet, each with its sentences; Automatic doesn't
  move your level while the list picks.
- Connect: with *Word list* chosen, it makes cards only for the list's words (a word added to the list since the last
  Generate is found in your library and mined from its line); *Cards for every new word* isn't read meanwhile. Set
  phrases keep their own rule. Anki's waiting-card limit counts the list's words.

**Known sentences**
- *Settings › Content › Each episode's score*: *Known words* · *Known sentences*. Its ?: *Known words: the share of its
  words you know. Known sentences: the share of its sentences where you know every word, a more accurate test of
  comprehension*.
- With *Known sentences*, Current's rows, Up next and the journey show it (its colour bands at 80 % and 60 %). The hover
  says both: *94% of its words known · 61% of its sentences known · 22 one word away*. Up next: *N% of its sentences have
  no new word*. Finished's what-if line: *… · N of its sentences known*.
- An episode last counted by an older Generate shows a dash until the next Generate (never the words' % under the other
  name); Up next shows its words line meanwhile.

**Words (Chinese)**
- A show's own names and terms: characters a show keeps using together (阿兹克, 魔药) become one word once your library
  keeps using them that way; a dictionary word never joins this way (*Settings › Language & Parsing › A show's own
  names and terms*, on).
- Two or more single characters right before 先生 / 小姐 / 女士 / 太太 / 夫人 are one name.
- *Ignore names* works for Chinese (its ?: *On: names (田中, 克莱恩) are ignored, never counted as new. Next Generate.*).
- A measure word after a number or 这 / 那 / 哪 / 几 / 每 / 某 is a word of its own (三本书 → 三 + 本 + 书, the number
  counting nothing); 十分 / 非常 / 特别 / 相当 / 比较 / 有点 before an adjective stand apart (非常高兴 → 非常 + 高兴), as 很
  does; an everyday verb + object (看电视, 喝咖啡, 坐火车) is two words. Words a dictionary lists whole (睡觉, 帮忙) stay
  whole.
- Anki Backfill's shared Chinese パターン data is version 4, built with these rules: the installed version 3 is no
  longer used, and *Get data…* → *Download* puts version 4 in place.

**Transcripts and subtitles (both languages)**
- A transcript with no punctuation (a video's captions) is cut into sentences as it is read: a whole video that read as
  one sentence now reads as hundreds, so its words get example sentences.
- A subtitle line holding two speakers, each after a dash, is two sentences (in Generate and in a card's line alike).
- These rules read every library again once (engine 62, store 38).

**Your words and importing known words**
- *Your words* › Known: a press turns its row at once, never greyed; presses made meanwhile go in the next write. Pick
  many with Ctrl / Shift click or Ctrl+A (the rows your search shows), then *Still learning · N* / *Known · N* or
  Delete: one write. *Undo* puts a write of many words back.
- *Migaku or a list…* takes a Migaku `.db` or a list of words (`.txt`, `.csv`, `.tsv`): lines that are sentences or not
  words are left out and counted. With known words there, it asks *Add to your known words, or replace them?*: *Add to
  known words* keeps every word you know; *Replace my known words instead* replaces them. Your current list is backed up
  first. A word you set back to *Still learning* stays so.
- A Migaku import counts a word known only when Migaku says *Known* (a word with a Migaku card was counted known before):
  *In Migaku: N known · M still learning or on a card (not counted) · D deleted (skipped).* Importing again corrects a
  list an earlier import made.

**The journey page**
- ⇄ on a line: its tag says *⧗ Card asked* at once, *Making its card* while Connect makes it, *No card yet* (its hover
  says why), then *On your card*. A second press on a waiting line does nothing; a word already asked says *Already
  asked: 「…」's card is on its way from the line asked first.*
- *Ready to watch* means learned: every word in the episode, wherever first met, known (studied in Anki at least once)
  or ignored. A card made but never studied no longer counts.

**Swap and Connect**
- ⇄ on a card whose word your list holds in another form (塊, やたら, 就職する) finds its new sentence; before, it waited
  with *can't be read now* after every Generate. *Needs you* names the card's word as written.
- In *Same card, new sentence*, ⇄ swaps a word you know too; *A new card* still leaves it out.
- A card Anki Miner makes without the sound or picture its fields are set for is deleted before you see it and made
  once more; short twice, *Needs you* says *…came out without the sound or picture it should have, twice, so Connect
  didn't keep it. Mine again on the episode tries once more.* A book's card and a swap are never judged.
- *Start over completely* and *Move my library* stop a waiting Connect first (*Stopping card making first…*), then go on
  by themselves. A Connect that doesn't stop in time: *Card making didn't stop in time: try again in a moment. Nothing
  was changed.* A job cut by it goes on from there at the next start.

**Settings and small things**
- *Settings › App › Version*: when the update check fails, *Couldn't check for updates*; its ? says why (GitHub busy,
  offline, an answer that couldn't be read) and when it tried, and *Check again* asks at once. When GitHub turns the
  check away, it reads the release's download link once instead. Every check's outcome is in the app's log.
- *Settings › Connections*: the Anki Miner card shows its new state as soon as its setup or install ends; *HOUSEKI
  TOOLS* is named once with Ukai on.

**Speed**
- Timed side by side (one booking, 5 runs each, the fastest): a warm Generate on 2,000 files 3.0.24 10.70 · 3.0.25 10.79 s;
  on 20,000 files 59.38 · 59.94 s; the journey page on 20,000 files 0.77 · 0.80 s. Each Generate now counts *Known
  sentences* too, about 0.6 s on 20,000 files.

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

| Windows 10 or 11 | `Surasura-3.0.25-setup.exe` (below) |
| :-- | :-- |

The installer isn't signed: if Windows says *Windows protected your PC*, choose **More info → Run anyway**.

Surasura 3.0 is free software (GPL-3.0-or-later): its source is on [GitHub](https://github.com/SonicSandbox/surasura).
Every bundled library's licence text ships with it (`_internal\licenses`, listed in *Settings › App › Data credits*).

**Questions, ideas, bugs:** [the Surasura Discord](https://surasura.dev/app/discord) · **Report a problem** in the app ·
[the README](https://github.com/SonicSandbox/surasura#readme)
