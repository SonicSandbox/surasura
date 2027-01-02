# Surasura 3.0: a quick guide

> Surasura shows you the exact words worth your time, in the order you'll meet them.

## 1. Setup (once)

| Page | What you do |
| :-- | :-- |
| **What are you learning?** | Japanese or Chinese |
| **Skip the words you already know** | **From Anki** (it stays in sync), **Import a list** (Migaku, Jiten, a file) or **Start fresh** |
| **Bring in what you'll watch and read** | *Choose a folder…* · *Choose a file…* · *YouTube…*. Nothing is moved: Surasura reads them where they are |
| **Where does each one go?** | Every title, one key each: **Soon (S) · Current (→) · Goal (↓) · Finished (↑) · Ignore (←)**. *Put the rest in…* sorts what's left at once, and *Start sorting over* begins again |
| **Your cards, in the order you'll meet the words** | Let Surasura keep Anki's new cards in your order (順) |
| **Cards that make themselves** | Anki Miner makes a card from the episode you're watching: the line, its audio and a picture |
| **Your list** | Your **Level**: fewer, common words, or more, rarer ones. *Automatic* picks it for you |

- Anki needs the free **AnkiConnect** add-on: **Install AnkiConnect for me**, or **Copy code**, then in Anki
  *Tools › Add-ons › Get Add-ons…*, paste, restart Anki.
- Nothing of your own yet? **Try it with samples first**.

## 2. The window

![Current: Up Next with its cover, % known and new words](assets/images/readme/current.png)

| Tab | What it holds |
| :-- | :-- |
| **Current** | Your order: **Up Next** on top, then the Soon line, and **Goal** (someday, in no order) at its foot |
| **Finished** | What you've finished: a record, and still a source of sentences. **Put back** returns it |
| **Stats** | How far you've come: words you know, titles, hours, cards, practice and your next milestone; for Japanese, each JLPT level too. Press a tile to open it |
| **Needs you** | One card for each thing that waits on your decision, each with *Not now* · *Stop asking* in its ⋯ |
| **Settings** | Every setting on one page; each row's **?** says what it does |

- **Move a show:** drag it, or use ↑ ↓. Drop it on **Soon**, **Goal** or **Finished**. One Undo.
- **Pick several:** Ctrl / Shift+click, then drag or ⋯. One Undo moves them all back.
- **Watched an episode?** Check its stone (or Up Next's **✓ Done**): its words leave your list.
- **Search:** `/` or Ctrl+K, by kana, kanji or romaji.
- **+ Add:** files, a folder, an EPUB or Anki deck, a YouTube or bilibili link, or pasted text.
- **The circles in the bottom bar** show what's running. Yellow always means a decision: click it.

## 3. New arrivals

![New arrivals: new shows and episodes, with their covers, waiting to be placed](assets/images/readme/arrivals.png)

- A new episode, book or video in your folders arrives by itself.
- Drag it into your order, or press ↑. *Sort them all…* opens the one-key sort again.

## 4. Your list and your journey

![The journey: each new word in an episode, with the sentences you'll meet it in](assets/images/readme/journey.png)

- **Generate** (top) builds your list from your library and the words you know. It shows ✓ when it's up to date.
- **Journey ↗** opens it: each episode's new words, in the order you'll meet them, each with a sentence from your
  library.
- **Level ▾** changes how rare a word can be and still make your list.
- **Click a sentence** to put it on the word's card. **Add now** makes that card first; for a word with a card, **⇄**
  changes its sentence.
- **Search** (`/`) finds words in your journey, words you know, and sentences. **↩** goes back to where you were.

| Mark | Meaning |
| :-- | :-- |
| ★ | On your card |
| ★ (grey) | On another word's card, so it gives no second one: click another sentence |
| ☆ | The sentence the card will take |
| **!** | No card yet: hover it for why |
| ▶ | Plays the line, a YouTube line too once the downloader's *I understand the risks* is ticked |
| ▷ | Its video isn't found: press it to show Surasura where it is |

## 5. Cards

![Mine: the episode's cards come next](assets/images/readme/mine.png)

- **Mine** makes an episode's cards with Anki Miner. Setup gets Anki Miner's installer for you, and *Finish its setup*
  does the rest: you never open Anki Miner's window.
- **順 Junban** keeps Anki's new cards in your order: move a show, and Anki follows.
- Desktop Anki must be open. Set your deck's *New card sort order* to **Order gathered**.

## 6. Books and audiobooks

![A book opened by chapter: each chapter's % known and new words; 🎧 its audiobook joined to it](assets/images/readme/book-chapters.png)

- An EPUB opens by chapter. 🎧 An audiobook joins its book's title; its transcript is its text.
- **Manga:** a volume with its `.mokuro` text comes in as a book does. Only page images? *Read its pages* in
  **Needs you** has Anki Miner read them. It gives words, no cards yet.

## More

- **Piyo ぴよ** (practise with your own AI): Settings › Tools › *Practice with your AI*. Besides stories, chats and
  quizzes, ask it to "make me say my words" (kind *produce*): one word you know at a time, a short scene,
  a few easy words banned, and the word comes back later if it didn't come.
  - A story ends with a few questions on it. *recognize*: what a word means in a line of yours. *cloze*: a line of
    yours with the word left out. *write*: a short message or diary entry, corrected. *workout*: a warm-up, two
    drills on your most frequent mistakes, then a task.
  - Ask "how am I doing?": your top mistakes, how many right each week, days in a row and a level per skill,
    from your kept rounds. Tell it your level, your interests and the language to explain in: it keeps them.
  - *Set up Piyo* asks your name, your level now and the one you aim at, by when, minutes a day and why you
    learn, then writes a plan with you. *Learn with Piyo* (or just "let's practise") starts your day: your streak,
    reviews due, then a suggested order — reviews, a workout on your mistakes, a story with today's Anki words, a
    listening round of them.
  - *review*: your own mistakes come back. A missed pattern or grammar point ("は vs が", "〜てしまう") is
    scheduled with FSRS-7 and comes back as a fresh exercise when it is due — never a word: Anki has those.
  - A round's end keeps a session file (practice/sessions/) with its mistakes, strengths and what to work on next;
    the next round builds on it. Achievements, minutes against your goal and a trend per skill show in "how am I
    doing?". Piyo backs up its files every day (practice/backups/).
  - *dictation*: Surasura's voices read a short line per word; you type what you hear, and what you mishear
    comes back as a review. "How am I doing?" also says whether you're on track for your own plan (and how many
    minutes a day would catch up), and which words you keep missing — to look at in Anki; Piyo never changes your
    cards. Each Monday last week's report is written to practice/sessions/week-….md.
  - Claude Code: the setup's two extra commands add Piyo's commands and hooks to Piyo's folder (practice/) only:
    open Claude Code there to practise. /piyo:learn opens your day (streak,
    reviews due, focus, level → target, and a menu: writing, conversation, words, reading, listening, review,
    surprise me); /piyo:writing, /piyo:speaking, /piyo:vocab, /piyo:reading, /piyo:review, /piyo:listening,
    /piyo:progress and /piyo:setup go straight to one. The hooks: your day when a session starts, a guard that
    stops a drill showing its own answer, and Piyo's files changed only through its tools.
  - Every answer gets the same feedback: ✅ what was right, each mistake and why, the corrected sentence, a score
    out of 10 and 🔴 / 🟡 / 🟢. After a 🔴 you type the right version once; every few answers the next ones get
    easier or harder. A finished round closes with its minutes, answers right, what went well and next time.
- **Report a problem** (the bug icon, top right): **Send report** shows exactly what goes, your Windows name taken
  out, then sends it to Sonic; **Make a zip instead** keeps it on your PC.
- Questions: [FAQ](Surasura%20FAQ.md) · [How Parsing Works](How%20Parsing%20Works.md) ·
  [Discord](https://surasura.dev/app/discord).
