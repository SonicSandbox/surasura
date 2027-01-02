"""What the window derives from the library (W2.2; the window's spec 02 §2.2–2.4): pure functions, Qt-free, so every
rule is tested without a window and the window only paints the answers.

From the store's feed rows (items and works by id, `FEED_ITEM_FIELDS` / `FEED_WORK_FIELDS`) and its options (the Soon
line, the mine line), the plan's numbers per item, each item's cards and the items being mined now, `build` makes one
frozen `View`:
- **Current** = NOW then Soon, in `(ord, id)`; **a row is a piece**: one contiguous run of one work's items in one tier
  (by `piece_id`; a run without one by its work, then its folder: 3.0-dev's stores before L3.1 seeded pieces) — but a
  show the Soon line runs through is one row, above the line (`soon_from`, P-LF-16: the tiers stay per file).
- **The hero** is Current's first row, its *Up next* the first episode not watched (02 §2.2).
- **The top-20 line** follows the store's mine line: the top *n* **available** files of Current mine themselves
  (`_mine_ids`); the line is drawn after the row holding the *n*-th, and not at all with fewer (the mock: none under 20).
  **The Soon line** is drawn where Soon starts (the store keeps the tiers on its line, a count of files) — after a show
  it runs through, never inside it.
- ***% known*** is one number everywhere (QT-E8, G1.2-4): known tokens ÷ counted tokens, summed over the piece (never a
  mean of per-file percents); none before a Generate (an em dash, never 0 %). ***N new*** is the list words the piece is
  first to bring (summed).
- **One status vocabulary** for a row (the hero's head too: its row's, Q33) and an open row's episodes (the mock's
  `stHTML`, in its order): ✓ *N in Anki* · *Mining* · *Waiting* · ✓ *k/n · Mine rest* · *Mine* · *No video* / *Video
  removed* — and the on-disk mark (⌀ N) beside it when something isn't there. *In Anki* only while its cards are there
  (Sonic, 2026-10-07): a file mined whose cards are all gone reads a faint *No cards in Anki* (Sonic's shelf ruling:
  never *Waiting*, never mined again unless asked; an asked-for mining outranks it). Status is a glyph and a label (and
  a tone the painter maps to a colour), never colour alone.
- Goal's strip, Finished by month (newest first; no date → *Earlier*), Needs you's entries (each show with files the top
  20 waits on that aren't on disk), the badges, the header's subline, each row's accessible text, and the section's
  state (full · empty · loading · getting ready · read-only; busy beside any of them).
- **New arrivals' tray** (W3.2 S1): a row per piece of the arrivals tier, newest first by `added_at`, *New* then
  *Already watched*, each with its source chip, its one line and the number slot the arrivals worker's estimates fill
  (*N new / ep*). The badge stays the file count.

Every user-facing word is here or in the window's strings; nothing here imports Qt, Tk or pandas (the import guard).
"""
import calendar
import operator
import os
import re
import time
from collections import Counter, namedtuple
from itertools import chain

from app.connect import feed as connect_feed     # P4.1 L2: Connect's kinds (a light module: no Qt, no Tk)
from app.connect import browser                  # 鵜 Ukai's wait line (standard library only)
from app.episode_names import identity           # LM1a: the one reading of a file name (pure)
from app.path_utils import ONLINE_TYPES, infer_source_type
from app import tracks                            # Michi-ST: a waiting video's tracks (standard library only)
from app import audiobooks                        # an audiobook's own waiting item (standard library only)
from app import manga_pages
from app import no_subs                           # Michi-NS: a waiting video's subtitle, found or made (std library)
from app.services import stone_plan
from app.services import window_idle

CACHE_ROWS = 40                         # the first screen's rows kept in window_cache_<lang>.json
LANGUAGE_NAMES = {"ja": "日本語", "zh": "中文"}
HATO_FOLDER = "HighPriority/Hato/"
LEARNED_AT = 97                         # ≥ → the learned colour (research/09)
HEADS_UP_BELOW = 93                     # < → heads-up
# *Known sentences* (COMPREHENSION-1, Sonic 12-04 Q5: a start he tunes after trying it): ≥ → the learned colour, < →
# heads-up — one place for both
SENTENCE_BANDS = (80, 60)
SCORES = ("words", "sentences")         # `known_score`: which score the rows, Up next and the journey show (words: today's)
CHIPS_SHOWN = 12
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")

# media words and verbs by the work's media type (`library_store.MEDIA_TYPES`; None → video: `media_type()`'s rule)
MEDIA_WORD = {"anime": "video", "drama": "video", "movie": "video", "youtube": "video", "podcast": "audio",
              "audiobook": "audio", "book": "EPUB", "lightnovel": "EPUB", "manga": "EPUB", "game": "file",
              "text": "file", None: "video"}
VERB = {"video": "Watch", "audio": "Listen", "EPUB": "Read", "file": "Open"}
EPISODIC = ("anime", "drama", "movie", None)
AUDIO_MEDIA = ("audiobook", "podcast")          # a title listened to (`MEDIA_WORD` "audio"): an audiobook alone is one

Status = namedtuple("Status", "kind label tip tone")          # tone: ok · accent · dim · ink · faint · warn
# --- R47 (laptop rows 47 + 56): `stop`, the Connect job a *Mining* status's *Stop* stops (`feed.Item.job`, while
# `feed.Item.stoppable`), else None. Never in the first screen's cache (Connect's state isn't known from a cache)
Status = namedtuple("Status", Status._fields + ("stop",), defaults=(None,))
# --- MV-2: `moved`, the folder a *No video* status's video left (`feed.Item.moved`: the status offers *Find its
# folder*), else None
Status = namedtuple("Status", Status._fields + ("moved",), defaults=(None, None))
Mark = namedtuple("Mark", "count tone tip")                    # the on-disk mark (⌀ N)
Episode = namedtuple("Episode", "id label number title watched cards mining missing removed in_top pct n_new "
                                "status mark rel_path play_tip can_play deleted waiting", defaults=(False, False))
#   waiting (SRC K5 / W1b): a video found in a source folder with no subtitle yet — never played, read or mined
Episode = namedtuple("Episode", Episode._fields + ("media_word",), defaults=(False, False, None))
#   media_word (LM11b G1): its own show's (`MEDIA_WORD`) — a group holds several types; None in a cache from before
Episode = namedtuple("Episode", Episode._fields + ("work_id", "show"),
                     defaults=tuple(Episode._field_defaults.values()) + (None, None))
#   work_id, show (LM11b G5): the work it is of, and in a group its show's name as the group labels it (None in a
#   run); both None in a cache from before. What *Move {show} to Finished* takes and names (`drag.show_finished`)
Episode = namedtuple("Episode", Episode._fields + ("show_key",),
                     defaults=tuple(Episode._field_defaults.values()) + (None,))
#   show_key: in a group, which show it is of (`_show_key`: its work, else its folder) — where an opened group's show
#   lines stand (`rows.show_starts`); None in a run and in a cache from before
Episode = namedtuple("Episode", Episode._fields + ("ask",), defaults=tuple(Episode._field_defaults.values()) + (None,))
#   ask (row 55): what ▶'s lookup is asked for it — (rel_path, media) — or None where ▶ can't be anyway (missing,
#   waiting for its subtitle, online, Connect's *No video*); `play.Looks` answers it, `build(playable=)` reads the answer
Episode = namedtuple("Episode", Episode._fields + ("looking",),
                     defaults=tuple(Episode._field_defaults.values()) + (False,))
#   looking (row 55, R55-A): asked and not answered yet — Up Next says *Looking…*, never *No video* before the check
Episode = namedtuple("Episode", Episode._fields + ("moved",),
                     defaults=tuple(Episode._field_defaults.values()) + (None,))
#   moved (MV-2): the folder its video left — Connect's line (`feed.Item.moved`), else ▶'s own look's
#   (`play.MovedAway`): its ⋯ offers *Find its folder…*, Connect on or off, any language, mined or not
#   answered; False with no looker and in a cache from before
Episode = namedtuple("Episode", Episode._fields + ("text",),
                     defaults=tuple(Episode._field_defaults.values()) + (False,))
#   text (alpha 4 M1, A4M1-3): what Anki Miner can't mine yet, this file being one (`connect.library.waits_for`,
#   Connect's one rule) — "books" (a book or a text, by its file's own type) or "audio" (a podcast's or an
#   audiobook's), else False; False in a cache from before
Episode = namedtuple("Episode", Episode._fields + ("added",),
                     defaults=tuple(Episode._field_defaults.values()) + (None,))
#   added (L6.3): when the store took it in (`added_at`), what `still_arriving` reads; None in a cache from before
Episode = namedtuple("Episode", Episode._fields + ("disk",), defaults=tuple(Episode._field_defaults.values()) + (None,))
#   disk (a7): the file's own date in ns (`mtime_ns`: a source's copy keeps its original's), what `still_arriving`
#   reads beside `added`; None for a video waiting for its subtitle and in a cache from before
Episode = namedtuple("Episode", Episode._fields + ("media",), defaults=tuple(Episode._field_defaults.values()) + (None,))
#   media (a8): its own show's type (a group holds several) — the words of the fold it is in (`folds`); None in a cache
#   from before (its row's then)
Episode = namedtuple("Episode", Episode._fields + ("pages_failed",),
                     defaults=tuple(Episode._field_defaults.values()) + (None,))
#   pages_failed (06): on the first part of a manga volume Anki Miner read, how many of its pages it couldn't
#   (`manga_pages.note`); None elsewhere and in a cache from before
Row = namedtuple("Row", "key index tier work_id piece_id media media_word verb title title_ep line source n_files n_watched "
                        "pct pct_tone n_new status mark episodes next_index studying date cover_title accessible "
                        "description chips more_chips play_tip can_play cards_out string", defaults=(False, None))
#   cards_out (W3.2 Q4): a piece with an item out of the learning order (`in_learning_order` 0: Finished's *Leave its
#   new cards out of your order*) — ⋯ shows *Put them back in the order* then; never painted
#   string: a Current row's (stone plan, its need at its tightest — `stone_plan`, fz 1), planned here, on the reader's
#   thread, once per row content (W3.1a B2) — the one exception a row a stone's Done marks ahead of the store
#   (`marked`, on the window's thread: that row alone, a8); None on Finished's rows and on the first screen's cached rows
Chip = namedtuple("Chip", "text watched next mined tip")
Line = namedtuple("Line", "kind after tip split")              # drawn after row `after` (0-based in Current);
#                                                                 `split`: the row's first `split` files are above it
Goal = namedtuple("Goal", "titles files covers line tip works", defaults=((),))     # works: W3.2 Q2 (below)
# --- W3.2 Q2: Goal's sheet — one tile per title in Goal's order (`works`), each with its pieces in order (a piece's
# files and its range): *Move to the top* / *Soon* and a drag take the first piece, the rest stays in Goal (G2). Not in
# the first screen's cache (the first frame shows no sheet)
GoalWork = namedtuple("GoalWork", "key work_id title cover_title media source n_files line pieces item_ids folder "
                                  "tip accessible")       # folder: its first file's, in the data folder (*Open its folder*)
GoalPiece = namedtuple("GoalPiece", "item_ids line piece_id", defaults=(None,))
#   piece_id (LM11b G3, IK-6): the piece its files are — what *Same show as…* joins a Goal show by; None when made
#   without one. Tiles never enter the first screen's cache
GoalPiece = namedtuple("GoalPiece", GoalPiece._fields + ("first",), defaults=(None, None))
#   first (L6.3): its lowest episode number, None when one of its files has none — whether it comes next after a part
#   done in Current (`drag.when_done`); an audiobook's waiting item (`heard_item`) numbers nothing
GoalPiece = namedtuple("GoalPiece", GoalPiece._fields + ("heard",), defaults=(None, None, False))
#   heard (L6.3, H-6): it holds nothing but an audiobook's waiting item — no part of its title (`drag.when_done`)
# --- end W3.2 Q2
Month = namedtuple("Month", "label rows")
Need = namedtuple("Need", "key work_id title line episodes cover_title")
Arrival = namedtuple("Arrival", "key work_id piece_id item_ids rel_paths title media media_word source chip channel "
                                "line cards no_media parts n_files watched group added_at cover_title per_ep tip "
                                "accessible")
#   one New arrivals row (W3.2 S1): a piece of the arrivals tier. `source` the chip's colour key (hato · youtube ·
#   anilist · disk), `chip` its word; `line` *Ep x–y* or a video's channel; `parts` the one line as (text, tone):
#   the line, *N in Anki* (ok), *N files gone* (warn); `group` "new" or "watched" (every file watched); `per_ep` the
#   estimate's *N new* (at the top of Current) over its files, rounded — None until every file has one
ArrivalGroup = namedtuple("ArrivalGroup", "kind label rows keys", defaults=((),))
#   keys: each row's key, in order (made here, on the reader's thread: the tray's rows are keys, and reading 20,000 rows'
#   keys on the window's thread is ~2 ms of memory alone — fix3, the verifier's finding 6)
Counts = namedtuple("Counts", "current_rows current_files goal_titles goal_files finished arrivals arrival_files")
View = namedtuple("View", "language mode reason state busy loading cached rows lines goal finished needs counts "
                          "subline badges worst arrivals arrival_groups", defaults=(None, (), ()))
# --- P4.1 L2: `connect`, the Connect feed the view was built with (`app/connect/feed.Feed`, or None: no Connect) —
# its `on` tells the stones whether they may act (IK S7). Never in the first screen's cache
View = namedtuple("View", View._fields + ("connect",), defaults=tuple(View._field_defaults.values()) + (None,))
# --- end P4.1 L2
# --- LM11b: `epoch`, the store's epoch the view was read at (a library rebuilt or reset has another: the window's picks
# go with it), or None (no store read)
View = namedtuple("View", View._fields + ("epoch",), defaults=tuple(View._field_defaults.values()) + (None,))
# --- W-1: `keep_watched`, the library's *Keep studying watched episodes* as the feed's options gave it (the stones' tip
# line, the first mark's toast, an episode's *Mine now*); False in the first screen's cache
View = namedtuple("View", View._fields + ("keep_watched",), defaults=tuple(View._field_defaults.values()) + (False,))
# --- 3.0.1 item 5: `airing`, AniList's kept answers for Current's titles ({work_id: entry}, `airing.of_rows`), set by
# the reader on its thread — what `drag.when_done` holds a show back by. Never in the first screen's cache ({}: none)
View = namedtuple("View", View._fields + ("airing",), defaults=tuple(View._field_defaults.values()) + ({},))
# --- 3.0.1 item 12: `mine_line`, how many files the top line holds as the rows were built with it (None: Connect off —
# nothing in the top — or the first screen's cache): what the window's own orders read the top by (`topped`)
View = namedtuple("View", View._fields + ("mine_line",), defaults=tuple(View._field_defaults.values()) + (None,))
# --- Kyou-A: `side_by_side`, the library's option as the feed's options gave it (Current's top two mine in turns: the
# window's own orders leave the top to the store's next view, `drag.lines_for` / `drag.topped`); False in the cache
View = namedtuple("View", View._fields + ("side_by_side",), defaults=tuple(View._field_defaults.values()) + (False,))
# --- Kyou-C: `side_cards`, Junban's last count as the feed's options gave it (`library_store.side_cards`: who takes
# turns, `side_pair`) — what a drop's own read of the top follows (`drag.side_read`); None: no count, and in the cache
View = namedtuple("View", View._fields + ("side_cards",), defaults=tuple(View._field_defaults.values()) + (None,))
# --- Kyou-D: `side_line`, the Soon line's count (only titles above it step in: `library_store.side_pair`), and
# `side_seasons`, a show's seasons read as one title (`library_store.season_works`) — what a drop's own read follows;
# `side_on`, the ids of the first file to study of each title side by side has on (the pill's rows: `side_on_rows`)
View = namedtuple("View", View._fields + ("side_line", "side_seasons", "side_on"),
                  defaults=tuple(View._field_defaults.values()) + (None, None, ()))
#   worst: Current's rows below Up Next, the most-needing string per kind of Anki count beside it (`worst_needs`)
#   arrivals: the tray's rows as it shows them (New, then Already watched; each newest first); arrival_groups: the
#   groups that hold any, in that order. Neither is in the first screen's cache (the first frame shows no tray)
# --- W3.2 Q6: each row's, card's, tray row's and Goal cover's record, as the window decodes it (`app/qt/covers.py`)
CoverRef = namedtuple("CoverRef", "work_id source ref path locked")
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("cover",) + Row._fields[Row._fields.index("string"):],
                 defaults=(None,) + tuple(Row._field_defaults.values()))
#   before `string`, which stays last (the first screen's cache writes it None; a cache from before reads cover None)
Need = namedtuple("Need", Need._fields + ("cover",), defaults=(None,))
Arrival = namedtuple("Arrival", Arrival._fields + ("cover", "waiting"), defaults=(None, 0))   # SRC W1b: no subtitles
# --- P4.1 WF (adversary S5): a tray row's files as Current's rows hold them (`Episode`), so *Mine them too* asks by the
# rows' rule (never a file in Anki or whose cards were deleted). Never in the first screen's cache (the tray isn't)
Arrival = namedtuple("Arrival", Arrival._fields + ("episodes",), defaults=((),))
# --- K7 (alpha 4): `folder`, the folder its files are in under their source (`SourceLooks.folders(detail=True)`'s
# `rel`), set by the window once the looks' worker answers; None until then (and for a file from no folder read)
Arrival = namedtuple("Arrival", Arrival._fields + ("folder",), defaults=tuple(Arrival._field_defaults.values()) +
                     (None,))
Goal = namedtuple("Goal", Goal._fields + ("cover_refs",), defaults=tuple(Goal._field_defaults.values()) + ((),))    # beside `covers`, the first nine works'
# --- W3.2 L3: a Goal tile's cover record (the sheet paints its picture)
GoalWork = namedtuple("GoalWork", GoalWork._fields + ("cover",), defaults=(None,))
# --- end W3.2 L3
GoalWork = namedtuple("GoalWork", GoalWork._fields + ("group",), defaults=(None, False))     # LM11b G1: a group's tile
# Kantan-T (Sonic 2026-11-18, PROVISIONAL: the 🎧 in Goal too): `audio`, its 🎧's hover as a row's (`audio_tip` over its
# files; '' for a group's tile, as its row, and for a title with no audiobook) — the tile paints it as every title does
GoalWork = namedtuple("GoalWork", GoalWork._fields + ("audio",), defaults=(None, False, ""))
# --- P-LF-16: `soon_from`, the index of the first Soon file of a show the Soon line runs through (the store's line is a
# count of files, so it can fall inside a show): the window never splits a show at the line (Sonic, 2026-10-21: "it
# should show after the series in the UI and a soon show should be added after that series") — the show is one row
# above the line, its files from `soon_from` on still Soon for the count and Generate (where a drop after it lands:
# `app/qt/drag.tail_tier`). None on every other row; before `string`, which stays last. `soon_piece`: those Soon
# files' own piece (a piece is in one tier), what ✂ *Split here* splits among them (`split_piece`, B2-2)
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("soon_from", "soon_piece") + ("string",),
                 defaults=tuple(Row._field_defaults.values())[:-1] + (None, None, None))
# --- LM11b G1: `group`, a piece of kind 'group' (the learner's own row of several shows: Kura's LM11): its stored name or
# "<first show> + N more", its first episode's show's work, cover and type, each episode read by its own show's type.
# Before `string`, which stays last (a first screen's cache from before reads it falsy)
#   works: the distinct work ids its episodes are of, in episode order — a run's `(work_id,)`, a row of no work `()`
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("group", "works", "string"),
                 defaults=tuple(Row._field_defaults.values())[:-1] + (False, (), None))
# --- end LM11b G1
# --- Hon a5-2 (Sonic 2026-10-28: "put the headphones in front of the title, and with the text next to it on hover"):
# `audio`, the 🎧's hover ('' for a row with no audiobook): the window paints 🎧 before the title and shows these words
# over it — *With its audiobook* (paired) or *Audio only* (alone), its files (how many, the first and last), its length.
# Before `string`, which stays last
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("audio", "string"),
                 defaults=tuple(Row._field_defaults.values())[:-1] + ("", None))
# --- U-1 (Sonic, 2026-10-31): `new_faded`, its *N new* is the last plan's, kept while the plan can't be followed
# (`moves.Kept`) — painted faded, nothing else; False with no figure. Episode's the same. Before `string`
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("new_faded", "string"),
                 defaults=tuple(Row._field_defaults.values())[:-1] + (False, None))
# --- 3.0.1 item 12: `n_top`, how many of its files count toward the top line (`counts_toward_top`), worked out on the
# reader's thread (a mark painted on the row: `marked`) — `topped` walks rows by it, never every file of Current on the
# window's (review ITEM12 #2: a source offline, 20,000 files gone, fewer than 20 counting). None: not known (an older
# first screen's cache) — `topped` counts that row's files. Before `string`
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("n_top", "string"),
                 defaults=tuple(Row._field_defaults.values())[:-1] + (None, None))
# --- Kyou-D (PROVISIONAL, Sonic refines it): `side_with`, the other title's name while this row holds one of the two
# titles side by side has on (`side_on`: the shared rule) — the row's small pill and its tooltip; None on every other
# row (side by side off: every row). Set on the built rows and again on a drop's (`with_side`). Before `string`
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("side_with", "string"),
                 defaults=tuple(Row._field_defaults.values())[:-1] + (None, None))
Episode = namedtuple("Episode", Episode._fields + ("new_faded",), defaults=tuple(Episode._field_defaults.values()) + (False,))
# --- Michi-ST (PROVISIONAL): `tracks`, what a waiting video's own tracks say (`app/tracks.note`): "pictures" — its only
# subtitles are drawn as pictures, not read yet; "no-miner" — no Anki Miner here to read a track inside it; else None
Episode = namedtuple("Episode", Episode._fields + ("tracks",), defaults=tuple(Episode._field_defaults.values()) + (None,))
# --- try a9.1 (Mado-Y): `online`, an online video's `source_type` (`path_utils.ONLINE_TYPES`): ▶ opens its page in the
# browser (`play.online_link`); None for a file on disk and in a cache from before
Episode = namedtuple("Episode", Episode._fields + ("online",), defaults=tuple(Episode._field_defaults.values()) + (None,))
# --- Michi-NS (PROVISIONAL): `subs`, what `no_subs.note` says of its subtitle — a waiting video's "making", "looking",
# "no-speech", "unreadable", ("not-found", "YYYY-MM-DD"); "made" once filled from its audio; else None
Episode = namedtuple("Episode", Episode._fields + ("subs",), defaults=tuple(Episode._field_defaults.values()) + (None,))
# --- Kyou-C: `mined_at`, when Connect mined it (the store's receipt), or None — what side by side's one rule reads of a
# title's next file (`library_store.side_pair`) when a drop reads the top again; None in a cache from before
Episode = namedtuple("Episode", Episode._fields + ("mined_at",),
                     defaults=tuple(Episode._field_defaults.values()) + (None,))
# --- Michi-CK2, CARD-LEFT (Sonic § 113): `elsewhere`, the ✓ chip's answer (`card_chip.Chips`): (left, done) — of its
# words with a card, wherever it was made, how many Surasura doesn't count known yet and how many it does; its ✓ shows
# the cards left (`status_of`); None while not counted (no answer yet, not in Anki): the ✓ its own cards alone, as
# before. A Row's the same over its files' words, each once
Episode = namedtuple("Episode", Episode._fields + ("elsewhere",),
                     defaults=tuple(Episode._field_defaults.values()) + (None,))
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("elsewhere", "string"),
                 defaults=tuple(Row._field_defaults.values())[:-1] + (None, None))
# --- Michi-CK2 (Sonic's lean A, 2026-11-18): `level`, (at your level, below it) — of the cards Connect made from it, the
# words on the list and the i+1 words below it (`card_chip`'s ("level", key) answer); None: not split (a word picked
# before the pick said so, or nothing made). Its hover says both while some are below
Episode = namedtuple("Episode", Episode._fields + ("level",), defaults=tuple(Episode._field_defaults.values()) + (None,))
# --- J-STONES (journey v3 SPEC §2.4): `prestudied`, when it was marked pre-studied (the store's `prestudied_at`, through
# the feed), else None — the add its stone draws (`stone_plan.is_pre`) and its tip's line; None in a cache from before
Episode = namedtuple("Episode", Episode._fields + ("prestudied",),
                     defaults=tuple(Episode._field_defaults.values()) + (None,))
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("level", "string"),
                 defaults=tuple(Row._field_defaults.values())[:-1] + (None, None))
# --- J-STONES: `prestudied`, the labels of the row's pre-studied files in order, made once as the row is (a Finished
# row's cover sparkle and hover read it at each paint: never a walk of its files there); a cache from before lands its
# `string` (None) here: () as it is read (`_row_from`). `string` stays last (what `to_cache` leaves unwritten)
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("prestudied", "string"),
                 defaults=tuple(Row._field_defaults.values())[:-1] + ((), None))
# --- COMPREHENSION-1: `ks`, *Known sentences*' (sentences, clear, one word away) summed over the row's or the episode's
# files where the last Generate counted them (`Numbers`' fourth figure), else None — the painter shows it or the words'
# % by `known_score` (`shown`), the other on the hover; a cache from before lands its `string` (None) here
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("ks", "string"),
                 defaults=tuple(Row._field_defaults.values())[:-1] + (None, None))
Episode = namedtuple("Episode", Episode._fields + ("ks",), defaults=tuple(Episode._field_defaults.values()) + (None,))
# --- SPOILER-SAFE (Q4): `seen`, the row's title marked ⋯ *Seen it before* (its sentences count as watched under
# *Spoilers*): the menu's tick; False on a group's row (the entry is a title's) and in a cache from before (its `string`,
# None, lands here: read as False)
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("seen", "string"),
                 defaults=tuple(Row._field_defaults.values())[:-1] + (False, None))
# --- SPOILER-SAFE (B2, mock B2): `counted`, whether *Spoilers* counts the episode as watched without its mark
# (`connect.sentences._safe`'s read rules, as the row holds them: `_counted`) — the label of its show's newest watched
# episode in the row when it lies before it unwatched (B2), "" for every episode of a title marked *Seen it before*
# (Q4), else None. Its stone wears the dashed ✓ while the setting filters (`rows.RowDelegate.spoilers`); None in a
# cache from before
Episode = namedtuple("Episode", Episode._fields + ("counted",), defaults=tuple(Episode._field_defaults.values()) + (None,))
# --- PRESTUDY-NEW (3.0.27): `pn_new`, how many words joined a pre-studied file since its mark and wait for a look (the
# store's waiting rows, `Store.prestudy_counts`, read with the feed: never at a paint), else None — its stone's lit core
# (`stone_plan.is_new`) and its tip's line; None in a cache from before
Episode = namedtuple("Episode", Episode._fields + ("pn_new",),
                     defaults=tuple(Episode._field_defaults.values()) + (None,))
# --- RR-FIX (C; Sonic's yes, 2026-12-10, a 3.0.26 Send report: a word under a ✓ that never got a card, unsaid): `left`,
# ((word, why), …) of its newest pick that got no card and never will by itself (`card_chip`'s ("left", key) answer),
# else None — its ✓'s hover names them (`status_of`); a cache from before lands its `string` (None) here
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("left", "string"),
                 defaults=tuple(Row._field_defaults.values())[:-1] + (None, None))
Episode = namedtuple("Episode", Episode._fields + ("left",), defaults=tuple(Episode._field_defaults.values()) + (None,))
# CARDS-SAY: `new_none`, how many of the words its *N new* counts have no card now (`card_chip`'s ("new", key) answer,
# counted of this very N), else None — its ✓'s hover says it; a cache from before lands its `string` (None) here
Row = namedtuple("Row", Row._fields[:Row._fields.index("string")] + ("new_none", "string"),
                 defaults=tuple(Row._field_defaults.values())[:-1] + (None, None))
Episode = namedtuple("Episode", Episode._fields + ("new_none",),
                     defaults=tuple(Episode._field_defaults.values()) + (None,))
# MINED-BY-PRESS: its every card was made one by one (⇄, *Add now*), it was never mined itself (`stone_plan.not_mined`):
# it reads as not mined everywhere (`stone_plan.in_anki`), its `cards` still their count
Episode = namedtuple("Episode", Episode._fields + ("by_press",),
                     defaults=tuple(Episode._field_defaults.values()) + (False,))
Arrival = namedtuple("Arrival", Arrival._fields + ("audio",), defaults=tuple(Arrival._field_defaults.values()) + ("",))


def cover_of(work):
    """A work's cover record (`CoverRef`), or None for a row without a work: what the window needs to find its picture
    (`app/services/covers.image_path`) — a new record is a new row (the reader's cache keeps a row while its work is
    the same object)."""
    if not work or work.get("id") is None:
        return None
    return CoverRef(work["id"], work.get("cover_source"), work.get("cover_ref"), work.get("cover_path"),
                    bool(work.get("cover_locked")))
# --- end W3.2 Q6

STRINGS = {
    "dash": "—",
    # a status's words (its glyph is painted beside them: check · spinner · hourglass · card-plus · no-video)
    "in_anki": "{n}", "mining_kn": "Mining · {k}/{n}", "mining": "Mining…",
    "mining_pct": "Mining · {pct}%", "tip_mining_doing": "Making its cards now: {doing}",
    "tip_ask_battery": "{tip}\n• Click to mine this one now, on battery",
    "tip_ask_anki": "{tip}\n• Click: it goes first once Anki answers",
    "tip_since": "{tip} · {since}",                 # help cards: a wait's reason and when it began
    "since": "since {time}",
    "waiting": "Waiting", "waiting_kn": "{k}/{n} · Waiting", "mine_rest": "{k}/{n} · Mine rest", "mine": "Mine",
    "no_media": "No {word}", "no_media_n": "No {word} · {n}", "removed": "{Word} removed",
    "deleted": "No cards in Anki", "deleted_n": "No cards in Anki · {n}",
    "tip_deleted": "It was mined, but none of its cards are in Anki now: cards you deleted aren't made again "
                   "unless you ask",
    # Kura-NT (based on Mattias's #454; PROVISIONAL words, his): mined, and no card made — every word it holds already
    # had one in Anki or is one you know (`feed.NOTHING`; the tip's truer words, Kura-PR2 2026-11-15, PROVISIONAL)
    "nothing": "Nothing new to mine", "nothing_n": "Nothing new to mine · {n}",
    # NOTHING-WHY (§ 58 d ⭐ 2026-11-22: *…or couldn't be made: see ⋯*; PROVISIONAL words)
    "tip_nothing": "It was mined, but no card was made: every word in it has a card, is one you know, or couldn't be "
                   "made\n• Why: ⋯ › Words it won't mine again",
    # SPOILER-SAFE (D1, PROVISIONAL words; Settings › Sentences' *Spoilers*): its words with no sentence in anything
    # you've watched — no card yet; Connect makes them after you watch it (`level.unwait`)
    "waits": "{n} words wait", "waits_one": "1 word waits",
    "tip_waits": "{n} words wait for a sentence from what you've watched: their cards are made after you watch it",
    "tip_waits_one": "1 word waits for a sentence from what you've watched: its card is made after you watch it",
    # CARDS-SAY (PROVISIONAL words): the cards left to study not counted yet — the cards made, said as made
    "made": "{n} cards made", "made_one": "1 card made",
    "tip_in_anki": "{made} from this episode", "tip_in_anki_k": "{made} from its {k} episodes",
    # CARD-LEFT (Sonic § 113, 2026-11-27; PROVISIONAL words): the ✓ counts the cards holding its words still left to
    # study (none left: the ✓ alone); the hover keeps the record — left, its words on cards in all, the known ones,
    # the cards made from it
    "in_anki_none": "", "in_anki_words_none": "In Anki, no cards left to study",
    "tip_left": "{n} cards left to study", "tip_left_one": "1 card left to study",
    "tip_left_none": "No cards left to study",
    # CARDS-SAY (PROVISIONAL words): of the words its *N new* counts, the ones with no card now
    "tip_new_none": "\n{n} new words have no card yet", "tip_new_none_one": "\n1 new word has no card yet",
    # RR-FIX (C; PROVISIONAL words): under its ✓, the words its pick made no card for and why (`ledger.LEFT_WHY`)
    "tip_no_card_one": "\n1 word got no card: 「{word}」 — {why}",
    "tip_no_card": "\n{n} words got no card: {words}", "tip_no_card_word": "「{word}」 — {why}",
    "tip_no_card_more": " · and {n} more",
    "tip_in_anki_chip": "{left_line} · {all} of its words have cards, {done} known · {own} made from this episode",
    "tip_in_anki_chip_k": "{left_line} · {all} of its words have cards, {done} known · {own} made from its {k} "
                          "episodes",
    # ... lean A (PROVISIONAL words): its own cards split when some are i+1 words below the list
    "tip_in_anki_chip_lv": "{left_line} · {all} of its words have cards, {done} known · {own} made from this "
                           "episode, {at} at your level and {below} below it",
    "tip_in_anki_chip_k_lv": "{left_line} · {all} of its words have cards, {done} known · {own} made from its {k} "
                             "episodes, {at} at your level and {below} below it",
    # Mattias's field report (3.0.0, #5; PROVISIONAL words): Anki Miner stopped on it twice — a button, its click a
    # new try for the words its cards don't hold yet (`rows`' *Try again*)
    "retry": "Try again", "tip_retry": "{tip}: {k} of its {n} cards made",
    "tip_retry_none": "{tip}: none of its cards made",
    "tip_mining": "Making its cards now",
    # R47 (laptop rows 47 + 56, PROVISIONAL words): Stop's states, and an ask Connect has read (its own status)
    "stopping": "Stopping…", "tip_stopping": "Stopping: the cards made so far are kept",
    # #BS0A1K (PROVISIONAL words): Stop pressed while Anki Miner writes its cards — never ended mid-card
    "tip_stopping_cards": "Adding the cards it has ready to Anki, then it stops: the cards made so far are kept",
    "tip_finishing": "\nFinishing its cards: too far along to stop", "asked": "Asked",
    "tip_asked": "Its cards come next",
    "tip_waiting": "In your top {line}: it mines by itself, in turn",
    "tip_mine_rest": "{k}/{n} mined · the rest isn't in your top {line} yet",
    "tip_mine": "Not in your top {line}: it isn't mined yet",
    # Michi-EO (Sonic 2026-11-17, Q-EO2; PROVISIONAL words): in the top, but Connect holds no job for it and will make
    # none by itself (it was there before Connect was on, or its cards were undone) — the Mine button, never *Waiting*
    "tip_mine_own": "In your top {line}: it isn't mined by itself",
    "tip_mine_rest_own": "{k}/{n} mined · the rest isn't mined by itself",
    # row 13 (laptop fixes): Connect off — no top line, so no "top" in the words either
    "tip_mine_rest_off": "{k}/{n} mined", "tip_mine_off": "It isn't mined yet",
    "tip_no_media": "No {word} on disk{top}\n• Link one for its pictures and audio",
    "tip_no_media_top": " — it's in your top {line}, so it's waiting for one",
    "tip_removed": "Its {word} was removed after it was mined. The cards keep their pictures and audio",
    # --- P4.1 L2: what Connect's feed says of an item (row 4.1.10; the reason lines are the runner's)
    "tip_connect_no_media": "{tip}\n• Link one for its pictures and audio",
    # MV-2 (Sonic: yes): its video left the folder it was in — Connect's line names it; *Find its folder* adds the
    # folder you pick as one Surasura reads, and the show finds its episodes there
    "tip_connect_moved": "{tip}\n• Find its folder or link its video",
    "play_moved": "{tip}\n• Find its folder: in its ⋯ menu, or on its No {word}",
    "waits_for_ukai": "Waits for Ukai",    # a Netflix / Disney+ episode whose lines Ukai records (PROVISIONAL)
    "not_timed": "Not timed", "tip_not_timed": "{words}: its cards wait for you\n• Check it plays in time, then "
                                                "Mine anyway: in Needs you",
    # Michi-AB Stage B (AB-Q3, PROVISIONAL): a book lined up with its audiobook before its cards are made
    "tip_lining_up": "Anki Miner listens to its audiobook and finds each of the book's sentences in it, about 20–30 "
                     "minutes an hour of audio, so its cards come with their sentence audio\n• Stop: its cards "
                     "wait until you press Mine now",
    # T2 (alpha 2's try, Sonic's correction): a refusal whose Needs you entry you dismissed — skipped, no waiting
    "tip_skipped": "Not timed to its video: skipped, as you dismissed it\n• Checked again when its subtitle or video "
                   "changes",
    # --- end P4.1 L2
    # a tooltip's action on a line of its own, as a bullet (G2.3 T1); never a "( … )" a line break can cut
    "mark_missing": "{eps}: {gone}",                  # R55-C (Sonic): Up Next's own words, which episodes first
    "mark_removed": "{Word} deleted after mining: {eps}\nThe cards keep their pictures and audio; only ▶ can't play it",
    "play": "{verb} {name} in your {player}\nThe {word} beside its subtitle file",
    "play_online": "Watch it on {site} in your browser\nIts video's own page, from what the downloader kept",
    # row 55: ▶'s own lookup found nothing to open (PROVISIONAL words)
    "play_not_found": "No {word} found for it on this computer, so there is nothing to {verb_l} from here",
    # R55-A (Sonic): before the check has answered, Up Next says *Looking…*; its tip says only that (A-11)
    "play_looking": "Looking for its {word} on this computer…",
    # --- W3.2 Q5: an item whose content file is gone says so (its *video* is Connect's, S3), never "no video"
    "play_missing": "Its file is gone from your library folder\n• Point it at its file in Needs you",
    "play_missing_plain": "Its file is gone from your library folder, so it can't {verb_l} from here",
    "play_removed": "Its {word} was removed\n• Link it to {verb_l} it from here: Needs you, in a later build",
    # --- SRC W1b: a video found in a source folder, its subtitle not there yet (K5's `waiting`)
    "play_waiting": "No subtitles yet: its {word} is in your folder, its subtitle file isn't\nIt can be watched and "
                    "mined once one arrives there",
    "no_subs": "No subtitles yet", "no_subs_n": "No subtitles yet · {n}",
    # alpha 4 M1: a book or a text, while Anki Miner reads none — quiet, nothing to press (never its window)
    "books_wait": "Waits for Anki Miner",
    # Michi-U (alpha 9.1 try: the tip said "once a later update lets it read books" when 3.11 already did): what's
    # true now (`_wait_tip`) — the update that opens it and where its button is; else the Anki Miner it waits for
    "tip_wait_update": "Needs Anki Miner {version} to make cards from {what}. Surasura makes these cards by itself "
                       "once it's updated\n• Update it in Needs you",
    "tip_books_wait": "Waits for an Anki Miner that reads books and texts, {version} or later. Surasura makes these "
                      "cards by itself once it finds one",
    # M1 (PROVISIONAL): a manga part, until Surasura mines manga (M3) — whatever Anki Miner reads
    "tip_manga_wait": "Surasura doesn't make cards from manga yet: once an update of Surasura does, it makes these "
                      "cards by itself. Nothing to do meanwhile.",
    # A4M1-3 (lean taken, PROVISIONAL): an audiobook's or a podcast's the same way, until Surasura mines audio
    "tip_audio_wait": "This Surasura doesn't make cards from audio yet: once an update of Surasura does, it makes "
                      "these cards by itself. Nothing to do meanwhile.",
    "tip_audio_wait_miner": "Waits for an Anki Miner that mines audiobooks and podcasts, {version} or later. Surasura "
                            "makes these cards by itself once it finds one",
    # Michi-AB (Z-16, PROVISIONAL): an audiobook with no text while Anki Miner mines audio — it waits on its text
    "tip_heard_wait": "Nothing to mine here yet: it holds no words until it has a text — a subtitle file beside its "
                      "audio, or its book.",
    # Michi-NS: never "fills it in by itself" (only a hato you run yourself did): the ways it gets one, said plainly
    "tip_no_subs": "Its {word} is in your folder, its subtitle file isn't yet: nothing to read or mine until one "
                   "arrives. A subtitle file put beside it is read by itself; with Anki Miner, Needs you can make one "
                   "from its audio",
    # Michi-NS (PROVISIONAL words; SPEC §9): a waiting video's subtitle found online (hato) or made from its audio
    "subs_making": "Making its subtitle from the audio…", "subs_making_n": "Making subtitles from the audio…",
    "subs_looking": "Looking for subtitles…", "subs_checking": "Looking for subtitles…",
    "subs_looking_n": "Looking for subtitles… {done}/{n}",                 # SUBS-ASK (PROVISIONAL): hato's progress
    "subs_queued": "Next in line…",                                         # Mado-FU2 (PROVISIONAL): hato waits its turn
    "subs_not_found": "Not on jimaku yet · looks again {date}",
    "subs_not_found_zh": "Not found online yet · looks again {date}",       # Zh-H: assrt.net / OpenSubtitles
    "subs_failed": "hato couldn't look · tries again in an hour",           # SUBS-ASK-2 (PROVISIONAL)
    "subs_looking_some": "Looking for {k} of {n}…",                         # ... only some of a row's are looked for
    "subs_no_speech": "No speech found", "subs_unreadable": "Its audio couldn't be read",
    "tip_subs_making": "Anki Miner is listening to its {word} and writing its subtitle on this computer: it lights up "
                       "when it's done",
    "tip_subs_looking": "hato is looking for its subtitle online, by its show's title",
    "tip_subs_checking": "Looking inside its {word} for a subtitle, then online with hato if you use it",
    "tip_subs_queued": "hato looks for its subtitle once its search before this one ends",
    "tip_subs_not_found": "hato found no subtitle for it on jimaku yet, and looks again on {date}. Needs you can make "
                          "one from its audio meanwhile",
    "tip_subs_not_found_zh": "hato found no subtitle for it on assrt.net or OpenSubtitles yet, and looks again on "
                             "{date}. Needs you can make one from its audio meanwhile",
    "tip_subs_failed": "hato's search for its subtitle stopped before it got an answer: no internet, or the site didn't "
                       "answer. It tries again by itself. Needs you can make one from its audio meanwhile",
    "tip_subs_no_speech": "Anki Miner heard no speech in its {word}, so no subtitle was made. A subtitle file put "
                          "beside it is still read by itself",
    "tip_subs_unreadable": "Anki Miner couldn't open its {word}'s audio, so no subtitle was made. A subtitle file put "
                           "beside it is still read by itself",
    "arr_subs_making": "making subtitles from the audio…", "arr_subs_looking": "looking for subtitles…",
    "arr_subs_checking": "looking for subtitles…", "arr_subs_looking_n": "looking for subtitles… {done}/{n}",
    "arr_subs_queued": "next in line…", "arr_subs_looking_some": "looking for {k} of {n}…",
    "arr_subs_failed": "hato couldn't look · tries again in an hour",
    "arr_subs_not_found": "not on jimaku yet · looks again {date}", "arr_subs_no_speech": "no speech found",
    "arr_subs_not_found_zh": "not found online yet · looks again {date}",
    "arr_subs_unreadable": "its audio couldn't be read",
    "play_made": "Its subtitle was made from its audio on this computer: a misheard word can happen",
    "arr_no_subs": "no subtitles yet",
    # Michi-ST (PROVISIONAL): a waiting video whose only subtitles are pictures inside it (PGS, VobSub): never a silent miss
    "pictures": "Subtitles drawn as pictures: not read yet", "pictures_n": "Subtitles drawn as pictures: not read yet · {n}",
    "tip_pictures": "Its {word}'s subtitles are drawn as pictures inside it, and Surasura can't read pictures yet. A "
                    "subtitle file for it is read as soon as one arrives in its folder",
    "play_pictures": "Subtitles drawn as pictures: not read yet\nIts {word} is in your folder; its subtitles are "
                     "pictures inside it, which Surasura can't read yet",
    "arr_pictures": "subtitles drawn as pictures: not read yet",
    # … and no Anki Miner on this computer: a subtitle track inside the video can't be read
    "pages_failed": "{n} pages couldn't be read", "pages_failed_one": "1 page couldn't be read",      # 06
    "tip_pages_failed": "{said}: Anki Miner found no text in them. The rest of the volume came in",
    "no_miner_tracks": "A subtitle track inside the {word} is read once Anki Miner is installed: Settings → Tools",
    # Hon (H-6, H-7 PROVISIONAL): an audiobook — paired, one row of its book's title; alone, its own waiting item
    "with_audiobook": "🎧 With its audiobook",
    "audiobook": "Audiobook",
    # Hon a5-2 (lead's lean, PROVISIONAL): the 🎧 before a title, its words in its hover; an audiobook alone's quiet line
    "audio_only": "Audio only · waits for Anki Miner",
    "tip_audio_paired": "🎧 With its audiobook 「{title}」\n{files}\nThe book's cards get its audio once Anki Miner mines "
                        "audio: nothing to do meanwhile.",
    "tip_audio_alone": "🎧 Audio only 「{title}」\n{files}\nNothing to study here yet: it counts no words until Anki "
                       "Miner gives its text.",
    "audio_files_one": "1 file ({first})", "audio_files": "{n} files ({first} … {last})",
    # Hon-S a9.1 (PROVISIONAL): a split book's part without the audiobook's own item keeps its 🎧 all the same
    "audio_other_part": "Its files are listed in another part of this book, as its 🎧 file.",
    # Hon a6 (H-12 ✅ Sonic, H-13 PROVISIONAL): an audiobook's transcript — alone, its content; paired, the book's
    "tip_audio_transcript": "🎧 Audiobook 「{title}」 with its transcript\n{files}\nIts transcript is its text: its "
                            "words count as an episode's do. Its cards wait until Anki Miner mines audio.",
    # Michi-AB (Z-16, PROVISIONAL): the same while Anki Miner mines audio
    "tip_audio_transcript_mined": "🎧 Audiobook 「{title}」 with its transcript\n{files}\nIts transcript is its text: "
                                  "its words count as an episode's do, and its cards' sentence audio is cut from it.",
    "tip_audio_transcript_several": "🎧 Audiobook 「{title}」 with its transcript\n{files}\nIts transcript is its "
                                    "text: its words count as an episode's do. Its cards wait: one transcript covers "
                                    "its {n} files, so which file each line is in can't be told. A subtitle file for "
                                    "each audio file, named like it, is mined.",
    "audio_transcript_timing":"Its transcript stays with the audio for timing: the book's words count, never twice.",
    "audio_transcript_other": "The transcript beside it isn't this book's, so it isn't used.",
    "play_audio_wait": "Its audio is in your folder; it holds no words until Anki Miner gives its text",
    "arr_audio_wait": "waits for Anki Miner",
    "eps_more": " and {n} more",
    "player": {"video": "video player", "audio": "audio player", "EPUB": "e-book reader", "file": "default app",
               "manga": "image viewer"},              # (a manga part opens its first page: `play._manga_page`)
    # a book split by its chapters (Hon, alpha 4): its part's name after its number, `extract.part_label`'s
    "chapter": "Chapter {c}", "chapter_part": "Chapter {c} · Part {x}", "titled_part": "{title} · Part {x}",
    "ep": "Ep {n}", "part": "Part {n}", "num": "#{n}", "eps": "Ep {a}–{b}", "parts": "Parts {a}–{b}",
    "nums": "#{a}–{b}", "videos": "{n} videos", "video": "1 video", "watched": "{k} of {n} watched",
    # a watched file set aside (Keep studying watched episodes off): the stone's tooltip and the report's panel (JS-1)
    "watched_leaves": "Watched: its words leave your list.",
    # a6 (Sonic 2026-10-29): a run of watched parts of one show folded into one journey row (`range_text`'s range)
    "fold_watched": "{range} watched", "fold_tip": "Watched (marked in your library): click to show each one",
    "fold_tip_open": "Watched (marked in your library): click to fold them into one line again",       # a8: the window's
    "channel_n": "{n} videos · {title}",
    "top_tip": "Everything above this line mines itself: your top {n} files",
    "side_tip": "Side by side with {other}: new cards come from the two in turns",   # Kyou-D (PROVISIONAL)
    "top_tip_split": "Everything above this line mines itself: your top {n} files — of {title}, its first {k} of {m}",
    "soon_tip": "Soon: what's below this line comes after your first {n} files. It still counts toward your list",
    "soon_tip_nocount": "Soon: what's below this line comes after what's above it. It still counts toward your list",
    "goal_line": "{titles} titles · {files} files", "goal_one": "1 title · {files} files",
    "goal_empty": "Goal is empty",
    "goal_tip": "Someday, in no order: what you'll get to later. It counts toward your list",
    "earlier": "Earlier", "studying": "↑ Studying its cards first",
    "need_title_one": "{title} · {ep} has no {word}", "need_title_n": "{title} · {n} {unit} have no {word}",
    "need_line_one": "In your top {line}, so it's waiting on its {word} — each card's picture and audio come from it.",
    "need_line_n": "In your top {line}, so they're waiting on their {word} — each card's picture and audio come from it.",
    "need_line_one_asked": "You asked for its cards, so it's waiting on its {word} — each card's picture and audio come "
                           "from it.",                       # a Finished title's (PROVISIONAL)
    "need_line_n_asked": "You asked for their cards, so they're waiting on their {word} — each card's picture and "
                         "audio come from it.",
    "need_ep": "no {word}", "unit_eps": "episodes", "unit_parts": "parts", "unit_files": "files",
    "subline": "{lang} · {rows} in Current · {files} files", "subline_empty": "{lang} · nothing added yet",
    "subline_unread": "{lang}",                      # REPAIR-3: a library that can't be read isn't an empty one
    "pct": "{pct}% known", "new": "{n} new",
    "pct_hero": "{pct}% of its words you won't need to learn",     # Kantan-B1: as Up next paints it (strings.py)
    # Kura-GS (PROVISIONAL): the % hover's one growth line — what it was when added (`growth_line`); an item already
    # in the library when the snapshots began says the day they began, never "when you added it"
    "growth_added": "When you added it on {day}: {pct}%", "growth_since": "On {day}: {pct}%",
    # COMPREHENSION-1 (PROVISIONAL words): the % hover's line (`score_tip`), and the spoken rows' sentence figure
    "tip_words": "{pct}% of its words known", "tip_sentences": "{pct}% of its sentences known",
    "tip_away": "{n} one word away", "tip_away_one": "{n} one word away",
    "acc_sentences": "{pct}% of sentences known",
    "acc_row": "{title} · {pct} · {new} · {status}", "acc_pct_none": "not analysed",
    "acc_hero": "Up next: {title} {ep} · {pct} · {new} · all of it: {status}",     # AD-9: the status is its row's
    # New arrivals (W3.2 S1): the tray's groups, its source chips and each row's one line and number
    "arr_new": "New", "arr_watched": "Already watched",
    "chip": {"hato": "hato", "youtube": "YouTube", "anilist": "AniList", "disk": "disk", "netflix": "Netflix",
             "disneyplus": "Disney+"},
    "arr_cards": "{n} in Anki", "arr_no_media": "{n} files gone", "arr_no_media_one": "1 file gone",   # W3.2 Q5
    "per_ep": "{n} new / {unit}", "per_unit": {"eps": "ep", "videos": "video", "parts": "part"},
    "arr_units": {"eps": ("episode", "episodes"), "videos": ("video", "videos"), "parts": ("part", "parts")},
    "arr_each": {"eps": "an episode", "videos": "a video", "parts": "a part"},
    "per_ep_tip": "About {n} new words {each} if you put it at the top of Current\n{files} {units} · an estimate "
                  "until analysed",
    "per_ep_tip_none": "{files} {units} · its new words are counted when it first shows: an estimate until analysed",
    "acc_arrival": "{title} · {line} · {number}", "acc_per_ep_none": "not counted yet",
    "arr_folder_sep": " › ",            # A4: a folder's last two parts, on a row whose title another row shares
    "arr_from": "from {name}",          # A4B-8: an arrival's source folder, said after its line
    # --- W3.2 Q2: Goal's tiles
    "goal_count": "{n} {units}",
    "goal_tile_tip": "{title} · {line}\nDrag it into Current to bring up {first}, or ⋯ to move it",
    "acc_goal_tile": "{title} · {line}",
    # --- end W3.2 Q2
    # --- LM11b G1: a group's row (its name until the learner gives it one; its next episode with its show)
    "group_name": "{first} + {n} more", "group_line": "{n} files · {k} shows", "group_ep": "{show} · {label}",
    "group_line_channels": "{n} videos · {k} channels",       # every show in it a YouTube channel
    "mixed_word": "media",            # a group's status word when its files are of different types (No media · 2)
}

_EXT = re.compile(r"\.[A-Za-z0-9]{1,5}$")
_YT_ID = re.compile(r"\s*\[[0-9A-Za-z_-]{6,11}\]$")
_CHAPTER = re.compile(r".+?_([0-9]{2,}) \(([0-9]+)(?:-([0-9]+))?\)(?: (.+))?")  # `extract.part_name`'s chapter part
_PLAIN_PART = re.compile(r".*_[0-9]{2,}")                                              # `<base>_NN`: a part, no chapter


# --- small pieces ---------------------------------------------------------------------------------------------------- #
def journey_episode(row):
    """The episode a row's way into the journey opens on (its ⋯ *See it in your journey*, Up Next's ↗): its next one;
    a row whose every episode is watched, its first (Sonic 2026-10-24, JO-3). None for a row with none."""
    eps = getattr(row, "episodes", None) or ()
    if not eps:
        return None
    return eps[0] if all(e.watched for e in eps) else eps[row.next_index]


def stem(name):
    """A file's name without its extension or a YouTube id in brackets."""
    return _YT_ID.sub("", _EXT.sub("", name or "")).strip()


def chapter_part(name):
    """A book's part named by its chapter (`<book>_07 (3-2) 第一章 出会い.txt`) -> (its number, its label: *第一章 出会い ·
    Part 2*, *Chapter 3 · Part 2*, *プロローグ*, *Chapter 3*), else None."""
    if not str(name or "").lower().endswith(".txt") or _PLAIN_PART.fullmatch(stem(name)):
        return None                              # a video's or a subtitle's name is never a book's part
    m = _CHAPTER.fullmatch(stem(name))
    if m is None:
        return None
    number, c, x, title = int(m.group(1)), m.group(2), m.group(3), m.group(4)
    if title:
        return number, STRINGS["titled_part"].format(title=title, x=x) if x else title
    return number, STRINGS["chapter_part"].format(c=c, x=x) if x else STRINGS["chapter"].format(c=c)


def episode_number(name):
    """The episode (or part) number a file's name gives, or None: `S01E05`, `第5話`, `ep05`, `Show - 05`, `Show 05 …` —
    LM1a's one rule (`episode_names.identity`), a bare number read too (the window has no folder to ask); a special
    (`OVA 01`, `- 01 (OVA)`) has none here (A4: never *Ep 1*, nor episode 1's video offered for it)."""
    chapter = chapter_part(name)                 # a book's part named by its chapter: its number, never its title's
    if chapter is not None:
        return chapter[0]
    n = identity(name, bare_numbers=True)
    return None if n.special else n.episode


def runs(numbers):
    """[3, 4, 5, 7] -> [(3, 5), (7, 7)]."""
    out = []
    for n in sorted(set(numbers)):
        if out and n == out[-1][1] + 1:
            out[-1] = (out[-1][0], n)
        else:
            out.append((n, n))
    return out


# --- L6.3: may a title whose every file is watched finish by itself? (`app/qt/drag.when_done` asks) ---------------- #
ARRIVING_ALONE_S = 24 * 3600        # its newest file came in this long after the one before it: on its own …
ARRIVING_RECENT_S = 14 * 24 * 3600  # … and within this long: it may still be airing (a weekly show), never finished early


def _seconds(stamp):
    """The store's `added_at` (`2026-10-28T18:20:01.123456Z`, UTC) -> seconds since the epoch, or None."""
    try:
        return calendar.timegm(time.strptime(str(stamp)[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        return None


def _came_alone(times, now):
    """On one clock: the newest of `times` (seconds) came over `ARRIVING_ALONE_S` after the one before it, within the
    last `ARRIVING_RECENT_S`."""
    before, newest = sorted(times)[-2:]
    return newest - before > ARRIVING_ALONE_S and now - newest < ARRIVING_RECENT_S


def still_arriving(episodes, now=None, airing=None):
    """Whether a title may still be arriving (L6.3 R4, caught up ≠ finished; a7: it never finishes by itself while it
    may still be airing): its newest file came on its own — over `ARRIVING_ALONE_S` after the one before it — within
    the last `ARRIVING_RECENT_S`, by EITHER clock: when the store took each file in (`added`), or the file's own date
    (`disk`: the original's — a setup's first look takes a whole show in at one time, so only the files' dates show a
    weekly show as weekly). Files that came in together by both clocks (a season downloaded at once) never are; nor
    one file alone — but one numbered episode of a show alone is (a premiere's week: A7K-5, PROVISIONAL), never a film
    or a video with no number. A file with no arrival time (a cache from before) can't tell: True (the offer asks).
    `airing`: what an airing source says of the title — True still airing (it may be arriving, whatever the files
    say), False done airing (the files' times no longer hold it back), None nothing known: the files' times decide.
    AniList's status (3.0.1, `app/services/airing.py`) never comes in here: `drag.when_done` asks it only after this
    rule let a title go, so it can hold one back and never release one."""
    if airing is not None:
        return bool(airing)
    stamps = [e.added for e in episodes]
    if None in stamps:
        return True
    if len(stamps) < 2:
        return (len(episodes) == 1 and episodes[0].number is not None
                and getattr(episodes[0], "media_word", None) == "video")
    before, newest = (_seconds(t) for t in sorted(stamps)[-2:])     # the store's stamps sort as text: two parsed
    if before is None or newest is None:
        return True
    now = time.time() if now is None else now
    if _came_alone((before, newest), now):
        return True
    disk = [e.disk / 1e9 for e in episodes if getattr(e, "disk", None) is not None]
    disk = [t for t in disk if t <= now + ARRIVING_ALONE_S]          # a date ahead of the clock tells nothing
    return len(disk) >= 2 and _came_alone(disk, now)


def numbers_gap(episodes):
    """Whether the numbered files leave a hole (*Ep 1–4, 6*: Ep 5 is still to come, L6.3 R5); files with no number (a
    special, a video) don't count."""
    return len(runs([e.number for e in episodes if e.number is not None])) > 1


def episodes_short(episodes, total):
    """Whether the highest numbered file is below `total`, an airing source's episode count (3.0.1 item 5: *a file
    still to come*, R5). No numbered file, or no count: never."""
    numbers = [e.number for e in episodes if e.number is not None]
    return bool(numbers) and bool(total) and max(numbers) < total


def to_finish(episodes):
    """The files a title is finished by (L6.3 with Hon's audiobooks, H-6 / H-7 PROVISIONAL): every one but an
    audiobook's own waiting item (`_heard`) — it holds no words until Anki Miner gives its text, so there is nothing
    to mark Done; beside its book, it goes where the book's row goes (into Finished with it). What `drag.when_done`
    and the Done that asks it read, never a second copy."""
    return [e for e in episodes if not _heard(e)]


def heard_only(episodes):
    """A row (or a piece) holding nothing but an audiobook's waiting item: no part of its title to finish or join."""
    return bool(episodes) and not to_finish(episodes)


def heard_item(item):
    """`_heard`'s item for a feed row (the store's own words: `source_type` 'audio', availability 'waiting') — what
    Goal's pieces are built from (`GoalPiece.first`, `.heard`)."""
    return item.get("source_type") == "audio" and item.get("availability") == "waiting"
# --- end L6.3


def _range_words(media):
    """(one, many, its `arr_units` name): the words a title's kind of file is counted in — *Ep 5*, *#5*, *Part 5*."""
    if media in EPISODIC:
        return STRINGS["ep"], STRINGS["eps"], "eps"
    if media == "podcast":
        return STRINGS["num"], STRINGS["nums"], "eps"
    return STRINGS["part"], STRINGS["parts"], "parts"


def span_text(media, first, last):
    """From `first` to `last`, gaps or not, in the row's own words: *Ep 3–8*, *Parts 3–8*, *Part 3*."""
    one, many, _unit = _range_words(media)
    return one.format(n=first) if first == last else many.format(a=first, b=last)


def range_text(media, numbers, count):
    """The row's range: *Ep 1–8*, *Ep 1–4, 6*, *#28–34, 36*, *Parts 5–12*, *3 videos*; without numbers for every file,
    the count (*8 episodes*, *1 part*)."""
    if media == "youtube":
        return STRINGS["video"] if count == 1 else STRINGS["videos"].format(n=count)
    _one, many, unit = _range_words(media)
    if not numbers or len(numbers) != count:
        return f"{count} {STRINGS['arr_units'][unit][count != 1]}"
    rs = runs(numbers)
    if len(rs) == 1:
        return span_text(media, *rs[0])
    head = many.split("{")[0]
    return head + ", ".join(f"{a}" if a == b else f"{a}–{b}" for a, b in rs)


# --- a8 (Sonic 2026-10-31: "even after opening up, it keeps the ones together … you can still expand those too but only
# after an additional motion"): a run of watched parts folded into one line — an opened row's (`app/qt/rows.py`; the
# old journey page's a6 folds retired with it, J-RETIRE)
Fold = namedtuple("Fold", "id start end label ids")
#   id: ("fold", its first part's id) — never a file's id, so the window holds it where it holds an episode's (the hand's,
#   the keyboard's line); start, end: its first and last part's place in the row; label: *Ep 1–40 watched*; ids: its
#   parts' file ids


def watched_runs(keys):
    """[(start, end)] (`end` its last place): each run of equal keys next to each other, a run of one too; None is never
    in one. A watched run's keys: what may not change inside it (its show, and its tier: the side of the Soon line —
    in the window, of the top-20 line too), None where a part isn't watched."""
    out, last = [], None
    for k, key in enumerate(keys):
        if key is not None and key == last:
            out[-1] = (out[-1][0], k)
        elif key is not None:
            out.append((k, k))
        last = key
    return out


def fold_label(media, numbers, count):
    """A fold's words: its range as a row says it (`range_text`) — *Ep 1–14 watched*, *Parts 1–40 watched*."""
    return STRINGS["fold_watched"].format(range=range_text(media, numbers, count))


def folds(row, breaks=()):
    """An opened row's folds: each run of two or more watched parts of one show and one tier (`watched_runs`, the
    journey's rule: never across the Soon line running through the row, `soon_from`) — never its next part (Up next
    stays a line of its own, so the row opens there: its watched parts before it are one line, or one per show; the
    journey, with no Up next, folds a show watched to its end whole), never an audiobook's waiting item, never across a
    place in `breaks` (the window's: the top-20 line running through the row). -> (Fold, …), first to last."""
    eps, nxt = row.episodes, row.next_index
    soon = getattr(row, "soon_from", None)
    cuts = sorted(set(breaks) | ({soon} if soon is not None else set()))
    keys = [None if not e.watched or k == nxt or _heard(e) else
            (getattr(e, "show_key", None), sum(1 for b in cuts if b <= k)) for k, e in enumerate(eps)]
    out = []
    for a, b in watched_runs(keys):
        if b > a:
            run = eps[a:b + 1]
            numbers = [e.number for e in run if e.number is not None]
            label = fold_label(getattr(run[0], "media", None) or row.media, numbers, len(run))
            out.append(Fold(("fold", run[0].id), a, b, label, tuple(e.id for e in run)))
    return tuple(out)
# --- end a8


def pct_of(known, counted):
    return None if not counted else 100.0 * known / counted


def finished_figure(item_id, table, kept):
    """FRICTION-WINDOW L1 — one source for a Finished file's % known (the window's Finished rows; 鵜 Ukai's episode line
    reads the same, FRICTION-UKAI W1): the plan's own figures while the plan still holds it (`table`: the numbers'
    {item id: (known, counted, N new, ks)}), else what the newest Generate that counted it worked out (`kept`: {item
    id: (known, counted)}, the store's growth snapshots 'last' then 'done', `library_reader.finished_figures`) as
    (known, counted, None, None) — Generate never counts Finished (analyzer change 33), so it is the figure from before
    the finish, its *N new* none; None with neither (a file no Generate counted: an arrival finished straight away)."""
    got = (table or {}).get(item_id)
    if got is not None:
        return got
    snap = (kept or {}).get(item_id)
    return None if snap is None else (snap[0], snap[1], None, None)


class FinishedNumbers:
    """`finished_figure` read as the rows read their numbers' table (`get`, `in`, `[]`): the Finished section's.
    `version`: the figures' own (the reader's), in each Finished row's cache key — a row is never kept across new
    figures (the row cache compares no numbers: a new numbers version empties it, these don't)."""
    __slots__ = ("table", "kept", "version")

    def __init__(self, table, kept, version=None):
        self.table, self.kept, self.version = table, kept, version

    def get(self, item_id, default=None):
        got = finished_figure(item_id, self.table, self.kept)
        return default if got is None else got

    def __contains__(self, item_id):
        return self.get(item_id) is not None

    def __getitem__(self, item_id):
        got = self.get(item_id)
        if got is None:
            raise KeyError(item_id)
        return got


def pct_tone(pct, bands=None):
    """The *% known* colour (status colours, never themed): learned · heads-up · plain. `bands`: (learned at, heads-up
    below) — *Known sentences*' `SENTENCE_BANDS`; None: the words' (`LEARNED_AT`, `HEADS_UP_BELOW`)."""
    if pct is None:
        return "plain"
    learned, heads_up = bands or (LEARNED_AT, HEADS_UP_BELOW)
    r = round(pct)
    if r >= learned:
        return "ok"
    if r < heads_up:
        return "warn"
    return "plain"


def ks_sum(figures):
    """*Known sentences*' (sentences, clear, one word away) summed over `figures` (each such a triple or None); None
    when none is known."""
    out = None
    for ks in figures:
        if ks:
            out = (ks[0], ks[1], ks[2]) if out is None else (out[0] + ks[0], out[1] + ks[1], out[2] + ks[2])
    return out


def ks_pct(ks):
    """*Known sentences* of a (sentences, clear, one word away): the clear ones ÷ the sentences, %; None with none."""
    return None if not ks or not ks[0] else 100.0 * ks[1] / ks[0]


def shown(obj, score="words"):
    """(%, tone) a row or an episode paints for `score` (`known_score`): the words' % and bands, or *Known sentences*'
    — a figure a Generate before COMPREHENSION-1 never counted shows the dash (never the words' % under the other
    name)."""
    if score == "sentences":
        pct = ks_pct(getattr(obj, "ks", None)) if obj.pct is not None else None
        return pct, pct_tone(pct, SENTENCE_BANDS)
    return obj.pct, pct_tone(obj.pct)


def score_tip(obj, score="words"):
    """The % hover's line: the score shown first, then the other and *N one word away* (Sonic 12-04 Q4) — words alone
    when the sentences aren't counted; None with nothing counted."""
    if obj.pct is None:
        return None
    ks = getattr(obj, "ks", None)
    words = STRINGS["tip_words"].format(pct=round(obj.pct))
    if not ks or not ks[0]:
        return words
    sentences = STRINGS["tip_sentences"].format(pct=round(ks_pct(ks)))
    away = STRINGS["tip_away_one" if ks[2] == 1 else "tip_away"].format(n=f"{ks[2]:,}")
    return " · ".join((sentences, away, words) if score == "sentences" else (words, sentences, away))


def pct_text(pct):
    return STRINGS["dash"] if pct is None else f"{round(pct)}%"


def thousands(n):
    return f"{n:,}"


def month_label(stamp):
    """`2026-09-02T…` -> *September 2026*; None -> *Earlier*."""
    if not stamp or len(stamp) < 7:
        return STRINGS["earlier"]
    try:
        y, m = int(stamp[:4]), int(stamp[5:7])
        return f"{MONTHS[m - 1]} {y}"
    except (ValueError, IndexError):
        return STRINGS["earlier"]


def day_label(stamp):
    """`2026-09-02T…` -> *Sep 2*."""
    if not stamp or len(stamp) < 10:
        return ""
    try:
        return f"{MONTHS[int(stamp[5:7]) - 1][:3]} {int(stamp[8:10])}"
    except (ValueError, IndexError):
        return ""


def growth_line(snapshots, added=None):
    """Kura-GS: the % hover's growth line from an item's snapshots (`Store.growth_of`'s {kind: snapshot}) — its
    'added' *% known* (known ÷ counted, as the row's own) and the day its first Generate counted it: *When you added it
    on Nov 3: 81%* when that is the day it came in (`added`, its `added_at`), else *On Nov 21: 81%* — an item already in
    the library when the snapshots began, or one first counted on a later day (it waited in New arrivals): never a
    day it wasn't added. None without one (or nothing counted)."""
    snap = (snapshots or {}).get("added")
    if not snap or not snap.get("counted"):
        return None
    day = day_label(snap.get("at"))
    if not day:
        return None
    then = not snap.get("prior") and (added is None or day_label(added) == day)
    return STRINGS["growth_added" if then else "growth_since"].format(
        day=day, pct=round(pct_of(snap["known"], snap["counted"])))


def media_type_guess(counts, anilist_id=None, tmdb_id=None):
    """A title's type when nobody said — L3.1's `library_store.media_type_guess`, the same rule (computed on read,
    never stored): from its items' source types ({type: count}) and its ids; None → *Video*."""
    if not counts:
        return None
    kind = max(counts, key=lambda k: (counts[k], k or ""))
    if kind in ("youtube", "bilibili"):
        return "youtube"
    if kind == "epub":
        return "book"
    if kind == "manga":
        return "manga"
    if kind == "text":
        return "text"
    if kind == "audio":                                  # an audiobook alone (Hon, H-7): its title is one
        return "audiobook"
    if kind == "subtitle":
        if tmdb_id and str(tmdb_id).startswith("movie:"):
            return "movie"
        if anilist_id:
            return "anime"
        if tmdb_id and str(tmdb_id).startswith("tv:"):
            return "drama"
    return None


def source_of(item, work):
    """hato · youtube · netflix · disneyplus · anilist · None: where an item came from (its chip's word and colour). A
    Netflix or Disney+ episode (鵜 Ukai's) is its site's, never the disk's (Netflix-X's bug: its chip said *disk*).
    "hato" is hato's mix (`drag.is_mix`: it never finishes, joins or groups): a file loose in hato's drop folder itself.
    A show hato drops in its series folder (`Hato/<series>/`, since hato 1.1) is a show like any other — it finishes,
    joins and groups, its chip its show's (HATO-JOIN, a Send report of 2026-11-30: such rows refused every join)."""
    rel = item.get("rel_path") or ""
    if rel.startswith(HATO_FOLDER) and "/" not in rel[len(HATO_FOLDER):]:
        return "hato"
    if item.get("source_type") in ("netflix", "disneyplus"):
        return item["source_type"]
    if item.get("source_type") in ("youtube", "bilibili") or (work or {}).get("media_type") == "youtube":
        return "youtube"
    if (work or {}).get("anilist_id"):
        return "anilist"
    return None


# --- pieces ------------------------------------------------------------------------------------------------------- #
def ordered_tier(items, tier):
    rows = [r for r in items.values() if r.get("tier") == tier]
    rows.sort(key=lambda r: (r.get("ord") or 0.0, r["id"]))
    return rows


def _same_show(a, b):
    """Whether two items are of one show: one work; without one, one folder — whatever their pieces (the NOW and Soon
    runs of a show the Soon line cuts are two pieces, a piece being in one tier: the row keeps the NOW piece's id, its
    Soon files their own, `soon_piece`)."""
    if a.get("work_id") is not None or b.get("work_id") is not None:
        return a.get("work_id") == b.get("work_id")
    return a.get("parent_folder") is not None and a.get("parent_folder") == b.get("parent_folder")


def split_piece(row, k):
    """✂ *Split here* before the row's `k`-th episode (0-based), by that episode's own piece: a show the Soon line runs
    through holds two (`piece_id` up to `soon_from`, `soon_piece` from it) -> (piece_id, the episode's place in that
    piece), or None where the split would change nothing — the first file of a piece (the Soon line already parts the
    show there) or a run with no piece (B2-2). One piece on both sides of the line (a store before L3.1's seeding):
    that piece, the episode's place in the row."""
    cut = getattr(row, "soon_from", None)
    if cut is not None and k >= cut and row.soon_piece != row.piece_id:
        piece, at = row.soon_piece, k - cut
    else:
        piece, at = row.piece_id, k
    return (piece, at) if piece is not None and at > 0 else None


def soon_line_after(rows):
    """The row the Soon line is drawn under, or None — one rule for the reader's view and the drag's (`drag.lines_for`):
    under a show the line runs through (`soon_from`, P-LF-16) — even when that show holds the whole of Soon (B2-9) —
    else under the row before Soon's first; none with nothing above Soon."""
    for i, row in enumerate(rows):
        if getattr(row, "soon_from", None) is not None:
            return i
        if row.tier == "soon":
            return i - 1 if i > 0 else None
    return None


def pieces(rows):
    """Contiguous runs of one piece (`piece_id`; without one: one work, then one folder) -> [[item, …], …]."""
    out = []
    last = run = None
    for r in rows:
        piece = r.get("piece_id")
        key = piece if piece is not None else ("w", r["work_id"]) if r.get("work_id") is not None else \
            ("f", r.get("parent_folder") or r["id"])
        if run is not None and key == last:
            run.append(r)
        else:
            run = [r]
            out.append(run)
            last = key
    return out


_pieces = pieces                        # `build`'s name for it (its `pieces` argument is the feed's, LM11b G1)


# --- statuses ---------------------------------------------------------------------------------------------------- #
def _eps_list(eps):
    labels = [e.label for e in eps[:3]]
    more = len(eps) - 3
    return ", ".join(labels) + (STRINGS["eps_more"].format(n=more) if more > 0 else "")


def _said(line):
    """A row's spoken line with an empty part left out (row 36: no *N new* yet says nothing, never a dash)."""
    return line.replace(" ·  · ", " · ")


def _counted_left(elsewhere):
    """(left, done) of a ✓ chip's answer, or None while not counted (a bare number: a cache from before CARD-LEFT)."""
    if isinstance(elsewhere, (tuple, list)) and len(elsewhere) == 2:
        return tuple(max(0, x) for x in elsewhere)
    return None


def _cards_said(key, n):
    """*20 cards left to study* (`key` "tip_left") or *9 cards made* ("made"), one said as one."""
    return STRINGS[key + "_one"] if str(n) == "1" else STRINGS[key].format(n=n)


def spoken(status, elsewhere=None):
    """A status as a screen reader says it: the pill shows its sign and the number only (G2.3 R2), the words go with it —
    the cards left to study, or (`elsewhere`, its ✓ answer, not counted yet) the cards made (CARDS-SAY)."""
    if status is not None and status.kind == "in_anki":
        if not status.label:
            return STRINGS["in_anki_words_none"]
        return _cards_said("made" if _counted_left(elsewhere) is None else "tip_left", status.label)
    return status.label if status is not None else ""


# Michi-EO (Q-EO2): the rows' own mark on a top-N file Connect holds no job for and has no entry to read for (the
# store's `mine_unread`): nothing will mine it by itself, so its status is *Mine*, never *Waiting* (`status_of`'s
# `own`). Never in Connect's record: `build` adds it to the feed's items its rows read, one shared object
BY_YOU = connect_feed.Item(kind="by_you", words="", tip="", job=None, made=0, total=0)


def _is_by_you(said):
    return said is not None and said.kind == BY_YOU.kind


def _by_you(feed_items, top_ids, items, unread, memo):
    """`feed_items` with BY_YOU on each of `top_ids` not mined that has no Connect item and no unread entry (Michi-EO)
    -> the same dict while nothing is so; the dict made last time while the same feed and the same files are (`memo`,
    the row cache's: its rows are the same objects then, S19)."""
    own = frozenset(i for i in top_ids if i not in unread
                    and (i not in feed_items or feed_items[i].kind == connect_feed.PRESSED)
                    and not (items.get(i) or {}).get("mined_at"))
    if not own:
        return feed_items
    if memo is not None and memo.get("of") is feed_items and memo.get("own") == own:
        return memo["items"]
    out = dict(feed_items)
    out.update((i, feed_items[i]._replace(kind=BY_YOU.kind) if i in feed_items else BY_YOU) for i in own)
    if memo is not None:
        memo.update({"of": feed_items, "own": own, "items": out})
    return out


def status_of(eps, word, line_n, elsewhere=None, level=None, left=None, new_none=None):
    """One status for a set of episodes (a row's, or one episode's), in the mock's order (`stHTML`): every item mined →
    *N in Anki*; any being mined → *Mining*; an unmined one that can be mined in the top → *Waiting*; some mined, the
    rest ready → *Mine rest*; none mined, ready → *Mine*; nothing left that could be mined → *No video*. And the
    on-disk mark beside it when something isn't there. `line_n` None: Connect is off — no top, so no *Waiting* (row 13:
    nothing mines by itself) and no "top" in the tips. An episode in the top that Connect won't mine by itself (`own`,
    Michi-EO's BY_YOU) is *Mine* (*Mine rest*), never *Waiting*. `elsewhere` (Michi-CK2, CARD-LEFT): (left, done) of
    their words with a card — *N in Anki* then counts the cards left to study (none: the ✓ alone), its hover the
    record; None: its own cards alone. `level` (lean A): (at your level, below it) of its own cards — said in the
    hover while some are below and the two make its own count. `new_none` (CARDS-SAY): how many of its new words have no
    card now — a line of the hover."""
    n = len(eps)
    no_card = left                                  # RR-FIX (C): `left` below is CARD-LEFT's count
    mined = [e for e in eps if e.cards or e.mined]
    k = len(mined)
    cards = sum(e.cards for e in eps)
    # mined, then its cards deleted by the learner: never made again unless asked (Sonic, 2026-10-07), so not Waiting
    deleted = [e for e in eps if getattr(e, "deleted", False) and not (e.cards or e.mined)]
    unmined = [e for e in eps if not (e.cards or e.mined or getattr(e, "deleted", False))]
    ready = [e for e in unmined if not e.missing and not getattr(e, "waiting", False)]
    # an audiobook's own item (Hon, H-7) waits for Anki Miner as audio does (A4M1-3), never *No subtitles yet*
    heard = [e for e in unmined if _heard(e)]
    no_subs = [e for e in unmined if getattr(e, "waiting", False) and e not in heard]   # SRC W1b: until one arrives
    missing = [e for e in eps if e.missing and not e.removed and not getattr(e, "deleted", False)]   # waits on nothing
    removed = [e for e in eps if e.removed]
    top_missing = [e for e in missing if e.in_top]
    Word = word[:1].upper() + word[1:]
    n -= len(deleted)                                              # k/n counts what can still be in Anki
    if any(e.mining for e in eps):                                 # an asked-for mining outranks a deletion
        # every episode already in Anki (a level raise mines one again): *Mining…*, no episode count beside its
        # episode's card count (alpha 3 intent keeper #5)
        label = STRINGS["mining"] if n <= 1 or k == n else STRINGS["mining_kn"].format(k=k, n=n)
        st = Status("mining", label, STRINGS["tip_mining"], "accent")
    elif not unmined and deleted and not k:                        # mined, its cards gone: plain, no Anki mark
        st = Status("deleted", STRINGS["deleted"] if len(deleted) == 1 else
                    STRINGS["deleted_n"].format(n=len(deleted)), STRINGS["tip_deleted"], "faint")
    elif not unmined:                                              # every item mined (or its cards deleted)
        label = STRINGS["in_anki"].format(n=cards)      # mined = its cards are there, so cards > 0 (B-13, IK-27)
        tip = STRINGS["tip_in_anki" if n == 1 else "tip_in_anki_k"].format(k=k, made=_cards_said("made", cards))
        counted = _counted_left(elsewhere)
        if counted is not None:                                    # CARD-LEFT: the cards holding its words still left
            left, done = counted                                   # to study
            label = STRINGS["in_anki"].format(n=left) if left else STRINGS["in_anki_none"]
            line = _cards_said("tip_left", left) if left else STRINGS["tip_left_none"]
            split = level is not None and level[1] > 0 and level[0] + level[1] == cards
            lv = "_lv" if split else ""
            at, below = level if split else (0, 0)
            tip = STRINGS[("tip_in_anki_chip" if n == 1 else "tip_in_anki_chip_k") + lv].format(
                left_line=line, all=left + done, done=done, own=cards, k=k, at=at, below=below)
        if new_none:                                               # CARDS-SAY
            tip += STRINGS["tip_new_none_one"] if new_none == 1 else STRINGS["tip_new_none"].format(n=new_none)
        st = Status("in_anki", label, tip + no_card_words(no_card), "ok")
    elif (ready or heard) and all(e in heard or (getattr(e, "text", False) and not _mines(e.text))
                                  for e in ready + heard):
        # alpha 4 M1 / A4M1-3: only books, texts or audio left to mine while Anki Miner mines none of them — nothing to
        # press: Connect sets their jobs aside, and mines them by itself once it can (no *Mine*, no *Waiting*, never
        # Anki Miner's window). An audiobook's own item with no text (Hon, H-7) waits so whatever Anki Miner mines;
        # the rest say what's true (Michi-U, `_wait_tip`)
        if ready:
            tip = _wait_tip({e.text for e in ready}, line_n is not None, looked=True)   # (`_mines` just asked)
        else:                                       # only its own item, no text: an update makes no card of it
            from app.connect import anki_miner
            tip = STRINGS["tip_heard_wait"] if anki_miner.mines("audio") else _wait_tip({"audio"}, line_n is not None)
        lost = pages_said(sum(getattr(e, "pages_failed", None) or 0 for e in ready))          # 06
        st = Status("books", lost, STRINGS["tip_pages_failed"].format(said=lost) + "\n" + tip, "faint") if lost else \
            Status("books", STRINGS["books_wait"], tip, "faint")
    elif any(e.in_top and not getattr(e, "own", False) for e in ready):
        label = STRINGS["waiting"] if not k else STRINGS["waiting_kn"].format(k=k, n=n)
        st = Status("waiting", label, STRINGS["tip_waiting"].format(line=line_n), "dim")
    elif ready and k:
        own = "_own" if any(e.in_top for e in ready) else ""             # Michi-EO: in the top, never by itself
        st = Status("mine_rest", STRINGS["mine_rest"].format(k=k, n=n),
                    STRINGS["tip_mine_rest" + own if line_n is not None else "tip_mine_rest_off"].format(
                        k=k, n=n, line=line_n), "ok")
    elif ready:
        own = "_own" if any(e.in_top for e in ready) else ""
        st = Status("mine", STRINGS["mine"], STRINGS["tip_mine" + own if line_n is not None else "tip_mine_off"].format(
            line=line_n), "ink")
    elif no_subs and len(no_subs) == len(unmined) and subs_said(no_subs) is not None:     # Michi-NS
        kind, date = subs_said(no_subs)
        return Status("no_subs", subs_words(no_subs), STRINGS["tip_" + SUBS_KEYS[kind]].format(word=word, date=date),
                      "dim" if kind in (no_subs_mod.MAKING,) + no_subs_mod.FINDING else "faint"), None
    elif no_subs and len(no_subs) == len(unmined) and all_pictures(no_subs):
        label = STRINGS["pictures"] if len(no_subs) == 1 else STRINGS["pictures_n"].format(n=len(no_subs))
        return Status("no_subs", label, STRINGS["tip_pictures"].format(word=word), "faint"), None   # Michi-ST
    elif no_subs and len(no_subs) == len(unmined):                  # SRC W1b: only videos waiting for subtitles
        label = STRINGS["no_subs"] if len(no_subs) == 1 else STRINGS["no_subs_n"].format(n=len(no_subs))
        tip = STRINGS["tip_no_subs"].format(word=word)
        if any(getattr(e, "tracks", None) == "no-miner" for e in no_subs):                     # Michi-ST
            tip += "\n" + STRINGS["no_miner_tracks"].format(word=word)
        return Status("no_subs", label, tip, "faint"), None
    else:                                                          # nothing left that could be mined
        top = any(e.in_top for e in unmined)
        label = STRINGS["no_media"].format(word=word) if len(unmined) == 1 else \
            STRINGS["no_media_n"].format(word=word, n=len(unmined))
        tip = STRINGS["tip_no_media"].format(word=word, top=STRINGS["tip_no_media_top"].format(line=line_n)
                                             if top else "")
        st = Status("no_media", label, tip, "warn" if top else "faint")
        mark = Mark(len(removed), "faint", STRINGS["mark_removed"].format(Word=Word, eps=_eps_list(removed))) \
            if removed else None
        return st, mark
    mark = None
    if missing:
        mark = Mark(len(missing), "warn" if top_missing else "faint",
                    STRINGS["mark_missing"].format(eps=_eps_list(missing), gone=STRINGS["play_missing"]))
    elif removed:
        mark = Mark(len(removed), "faint", STRINGS["mark_removed"].format(Word=Word, eps=_eps_list(removed)))
    return st, mark


def pages_said(n):
    """06: *3 pages couldn't be read*, or None."""
    return None if not n else STRINGS["pages_failed_one"] if n == 1 else STRINGS["pages_failed"].format(n=n)


def _ep_status(ep, word, line_n, connect, said):
    """An episode's (status, mark): `status_of` over it alone, then what Connect's feed says of it (`said`, its item)
    while there is a feed (`connect`) — `_episode`'s, and `topped`'s for a file that moved in or out of the top."""
    st, mark = status_of([_Shim(ep, stone_plan.in_anki(ep), _is_by_you(said))], word, line_n, getattr(ep, "elsewhere", None),
                         getattr(ep, "level", None), getattr(ep, "left", None), getattr(ep, "new_none", None))
    if connect is not None:                          # --- P4.1 L2: what Connect says of it (row 4.1.10)
        st = _connected(st, said, word, online=getattr(ep, "online", None))
    return st, mark


def _row_status(eps, word, line_n, connect, elsewhere=None, level=None, left=None, new_none=None):
    """A row's (status, mark) from its episodes: `status_of` over them all, then Connect's word (`_row_connected`) —
    `_row`'s, and `topped`'s. `elsewhere`: the row's (Michi-CK2, its words each once)."""
    st, mark = status_of([_Shim(e, stone_plan.in_anki(e), connect is not None and _is_by_you(connect.get(e.id))) for e in eps],
                         word, line_n, elsewhere, level, left, new_none)
    if connect is not None:                          # --- P4.1 L2
        st = _row_connected(st, eps, connect, word)
    return st, mark


def _accessible(title, pct, n_new, st, ks=None, elsewhere=None):
    """A Current row's spoken line (Up Next's is `_as_hero`'s) — both scores where the sentences are counted
    (COMPREHENSION-1: the setting only picks what paints)."""
    acc_pct = STRINGS["acc_pct_none"] if pct is None else STRINGS["pct"].format(pct=round(pct))
    if pct is not None and ks_pct(ks) is not None:
        acc_pct += " · " + STRINGS["acc_sentences"].format(pct=round(ks_pct(ks)))
    acc_new = STRINGS["new"].format(n=n_new) if n_new is not None else ""          # row 36: the number or nothing
    return _said(STRINGS["acc_row"].format(title=title, pct=acc_pct, new=acc_new, status=spoken(st, elsewhere)))


def counts_toward_top(e, tier, keep=False):
    """Does file `e` (an `Episode` of a row in `tier`) count toward the top line — the store's `_mine_ids` read on a
    row's files: there, not a video waiting for its subtitle, and counted by `library_store.counts` (a watched one only
    while `keep`, the library's `keep_watched`, is on). The window's own orders draw the line (`drag.lines_for`) and
    read the top (`topped`) by it."""
    from app.library_store import counts
    return not e.missing and not getattr(e, "waiting", False) and counts(tier, e.watched, keep)


def topped(rows, line_n, keep=False, connect=None, side=False, turned=None, cards=None, line=None, seasons=None):
    """Current's `rows` in an order the window paints ahead of the store (a drop's, a Done's marks: `app/qt/drag`) with
    which files are *in the top* read again by the store's rule (`build`: every file down to the `line_n`-th that
    counts, `counts_toward_top`; with fewer, down to the last) — and what a row reads from that read again by `_row`'s
    own rules: each such file's status and mark, the row's (*Waiting* · *Mine* · *Mine rest*), its stones' plan (a
    stone outside the top is dimmed) and its spoken line (Up Next's as `_as_hero`), on the rows whose files moved in or
    out of the top only (3.0.1 item 12: the *Waiting* a file takes as it moves into the top showed with the store's
    next view, about a second later). `line_n` None (Connect off: no top) or 0: `rows` as they are. `connect`: the
    feed's items the rows were built with (`View.connect.items`), or None. -> (rows, the places of the rows read
    again). A row beyond the top is looked at by its first file only (the top holds a row's first files). `side`
    (Kyou-B): the library's side by side is on — the top read by its turns (`side_top`) while two titles hold files;
    `turned` (Kyou-C): `side_top`'s answer for these rows when the caller read it already (a drop reads it once);
    `cards`: Junban's last count (the view's `side_cards`); `line`, `seasons` (Kyou-D): the view's `side_line`,
    `side_seasons` (`side_top`'s)."""
    if not line_n or not rows:
        return rows, []
    if turned is None:
        turned = side_top(rows, line_n, keep, cards, line, seasons) if side else None
    if turned is not None:                           # Kyou-B: the files the turns mine, whatever row they sit in
        ids = turned[1]
        out, changed = list(rows), []
        for i, r in enumerate(rows):
            if all(e.in_top == (e.id in ids) for e in r.episodes):
                continue
            out[i] = _retopped(r, None, line_n, connect, hero=not i, ids=ids)
            changed.append(i)
        return out, changed
    seen, last = 0, None
    for i, r in enumerate(rows):                     # by the rows' counts: a row's files walked only where the line
        c = r.n_top                                  # falls (or its count isn't known)
        if c is None:
            c = sum(1 for e in r.episodes if counts_toward_top(e, r.tier, keep))
        if not c:
            continue
        if seen + c < line_n:
            seen += c
            last = (i, None)
            continue
        for k, e in enumerate(r.episodes):
            if counts_toward_top(e, r.tier, keep):
                seen += 1
                if seen >= line_n:
                    last = (i, k)
                    break
        break
    if last is not None and last[1] is None:         # fewer than `line_n` count: down to the last of them
        r = rows[last[0]]
        last = (last[0], max(k for k, e in enumerate(r.episodes) if counts_toward_top(e, r.tier, keep)))
    out, changed = list(rows), []
    for i, r in enumerate(rows):
        eps = r.episodes
        if last is None or i > last[0]:
            if not eps or not eps[0].in_top:
                continue
            n = 0
        else:
            n = len(eps) if i < last[0] else last[1] + 1
        if all(e.in_top == (k < n) for k, e in enumerate(eps)):
            continue
        out[i] = _retopped(r, n, line_n, connect, hero=not i)
        changed.append(i)
    return out, changed


def _retopped(row, n, line_n, connect, hero=False, ids=None):
    """`row` with its first `n` files in the top (`ids` given: the files in it), and what it reads from that read
    again (`topped`)."""
    eps = []
    for k, e in enumerate(row.episodes):
        inside = e.id in ids if ids is not None else k < n
        if e.in_top != inside:
            e = e._replace(in_top=inside)
            st, mark = _ep_status(e, e.media_word, line_n, connect, connect.get(e.id) if connect is not None else None)
            moved = getattr(e.status, "moved", None)
            if moved and st.kind == "no_media":      # MV-2: the folder its video left, as `_episode` said it
                st = st._replace(moved=moved, tip=e.status.tip)
            e = e._replace(status=st, mark=mark)
        eps.append(e)
    eps = tuple(eps)
    st, mark = _row_status(eps, _status_word(eps) if getattr(row, "group", False) else row.media_word, line_n,
                           connect, getattr(row, "elsewhere", None), getattr(row, "level", None),
                           getattr(row, "left", None), getattr(row, "new_none", None))
    string = row.string if row.string is None else _string(eps, row.next_index, row.media, row.key,
                                                           row.source == "hato")
    out = row._replace(episodes=eps, status=st, mark=mark, string=string,
                       accessible=_accessible(row.title, row.pct, row.n_new, st, row.ks,
                                              getattr(row, "elsewhere", None)))
    return _as_hero(out) if hero else out


def audio_tip(piece):
    """a5-2: the 🎧's hover for a row holding an audiobook's item, else '' — *With its audiobook 「…」* beside a book's
    parts, *Audio only 「…」* alone; its files and length from the item's own summary (`audio`, the reader's, from
    `Store.audiobook_hovers`), the title alone until it is read. a9.1 (Hon-S): a part of a paired book whose row
    doesn't hold the audiobook's item (a split book's earlier part) says *With its audiobook* all the same, from its
    parts' `book_audio` (the reader's) — every way of splitting keeps the pairing on every part."""
    from app.audiobooks import length_text
    heard = [it for it in piece if it.get("source_type") == "audio"]
    other = None if heard else next((it["book_audio"] for it in piece if it.get("book_audio")), None)
    if not heard and other is None:
        return ""
    said = (heard[0].get("audio") or {}) if heard else other
    title = said.get("title") or (heard[0].get("title") if heard else "") or ""
    use = said.get("transcript")
    n = said.get("n") or 0
    files = STRINGS["audio_files_one"].format(first=said.get("first")) if n == 1 else \
        STRINGS["audio_files"].format(n=n, first=said.get("first"), last=said.get("last")) if n else ""
    length = length_text(said.get("seconds"))
    files = " · ".join(x for x in (files, length) if x)
    if heard and heard[0].get("availability") not in (None, "waiting"):     # a6: its transcript is its content
        # Z-16: its clips are cut from it only when its audiobook is one file (several: its cards wait, review AB-5)
        mined = "tip_audio_transcript_several" if n > 1 else "tip_audio_transcript_mined"
        tip = STRINGS[mined if _mines("audio") else "tip_audio_transcript"].format(title=title, files=files, n=n)
    else:
        alone = len(heard) == len(piece)
        tip = STRINGS["tip_audio_alone" if alone else "tip_audio_paired"].format(title=title, files=files)
        if use in ("timing", "other") and not alone:
            tip += "\n" + STRINGS["audio_transcript_timing" if use == "timing" else "audio_transcript_other"]
        if not heard:
            tip += "\n" + STRINGS["audio_other_part"]
    return tip.replace("\n\n", "\n")


def audio_only(row):
    """a5-2: a row of an audiobook alone (no stones, no word count: nothing to study yet) — `heard_only`'s rule."""
    return heard_only(row.episodes)


def _heard(e):
    """An audiobook's own waiting item (Hon, H-7) — its file an audio file, never a waiting video of an audio title."""
    from app.audiobooks import is_audio
    return bool(getattr(e, "waiting", False) and getattr(e, "text", False) == "audio" and
                is_audio(getattr(e, "rel_path", None) or ""))


def _waits_for(item, media):
    """What Anki Miner can't mine yet, this item being one — Connect's one rule (`connect.library.waits_for`):
    "books", "audio", "manga", else False. Alpha 4 M1 / A4M1-3."""
    from app.connect import library
    return library.waits_for(item, media) or False


def _wait_tip(kinds, connect=True, looked=False):
    """Michi-U: the *Waits for Anki Miner* tip for items waiting on `kinds` ("books", "audio", "manga") — what's true now, by
    Connect's one rule (`am_release.opens`): the approved update that opens them, Update in *Needs you* (its line,
    `services.needs`' MINER_UPDATE, reads the same rule — and shows only while Connect is on: `connect`, the row's
    `line_n` known); else the Anki Miner they wait for; audio or manga before this Surasura mines it, that."""
    from app.connect import am_release, anki_miner
    kinds = [k for k in anki_miner.WAITS if k in kinds] or ["books"]
    opened = [k for k in kinds if am_release.opens(k, looked)] if connect else []
    if opened:
        return STRINGS["tip_wait_update"].format(version=am_release.APPROVED, what=" and ".join(
            am_release.KIND_WORDS[k] for k in opened))
    if kinds == ["audio"]:
        return STRINGS["tip_audio_wait_miner" if anki_miner.mines("audio") else "tip_audio_wait"].format(
            version=am_release.APPROVED)
    if kinds == ["manga"] and not anki_miner.mines("manga"):
        return STRINGS["tip_manga_wait"]
    return STRINGS["tip_books_wait"].format(version=am_release.APPROVED)


def _mines(kind):
    """Can Connect make cards from `kind` now (`anki_miner.mines_now`: this Surasura knows it and the Anki Miner its
    setup record last found names it — Connect's jobs' own answer)? Alpha 4 M1; Z-9 (books and texts) known since
    2026-10-28, Z-16 (audio) since 2026-11-02 (Michi-AB)."""
    from app.connect import anki_miner
    return anki_miner.mines_now(kind if kind in anki_miner.WAITS else "books")     # (manga: its own, M3)


# --- building ------------------------------------------------------------------------------------------------------ #
def _episode(item, work, media, numbers, cards, mining, in_top, line_n, connect=None, show=None, show_key=None,
             playable=None, elsewhere=None, pn=None, said_subs=None):
    name = item.get("title") or (item.get("rel_path") or "").rsplit("/", 1)[-1]
    audio = item.get("source_type") == "audio"               # Hon (H-6, H-7): an audiobook's one item
    chapter = None if audio or media == "youtube" or media in EPISODIC or media == "podcast" else chapter_part(name)
    number = None if audio or media == "youtube" else episode_number(name)
    if audio:                                                # paired: a row of its book's title; alone: its own title
        label = name if media in AUDIO_MEDIA else STRINGS["with_audiobook"]
    elif chapter:
        label = chapter[1]
    elif media == "youtube":
        label = stem(name)
    elif number is None:
        label = stem(name)
    elif media in EPISODIC:
        label = STRINGS["ep"].format(n=number)
    elif media == "podcast":
        label = STRINGS["num"].format(n=number)
    else:
        label = STRINGS["part"].format(n=number)
    got = numbers.get(item["id"]) or (0, 0, None)
    known, counted, n_new = got[0], got[1], got[2]
    ks = got[3] if len(got) > 3 else None             # COMPREHENSION-1: *Known sentences*' figures, where counted
    missing = item.get("availability") == "missing"
    waiting = item.get("availability") == "waiting"          # SRC W1b: a video with no subtitle yet
    tracks_said = tracks.note(item.get("rel_path")) if waiting else None     # Michi-ST: its own tracks, when said
    # Michi-NS: its subtitle found or made — asked only of a waiting row or a subtitle Surasura could have made (a
    # dict look, S19) — by the view's one answer, the same for all its rows (SUBS-CARD-ONE)
    rel = str(item.get("rel_path") or "")
    subs = (said_subs or no_subs).note(rel, waiting=waiting and not audiobooks.is_audio(rel)) if waiting or rel.endswith(".srt") else None
    c = cards.get(item["id"], 0)
    # in Anki only while its cards are there (Sonic, 2026-10-07): the receipt `mined_at` outlives a card the learner
    # deleted, so it never shows ✓, a mined chip or "the cards keep their pictures and audio" on its own
    said = connect.get(item["id"]) if connect is not None else None
    by_press = stone_plan.not_mined(c, getattr(said, "pressed", None), item.get("mined_at"))
    mined = c > 0 and not by_press
    word = MEDIA_WORD.get(media, "video")
    verb = VERB[word]
    # its video is online (try a9.1, Sonic: "the play button for a youtube video should be the video"): ▶ opens its
    # page in the browser (`play.online_link`, on the click's worker) — always shown, never looked for on disk
    online = item.get("source_type") in ONLINE_TYPES       # (Netflix and Disney+: 鵜 Ukai's, #474)
    # row 55 (Sonic: "if it doesn't find the media, there shouldn't be a play button"): ▶ only where ▶'s own lookup
    # (`play.Looks`, its answers `playable`) found the file — never asked where it can't be, nor where Connect says
    # *No video* of what ▶ would open as a video (the two never disagree; Connect's lookup is a video's: IK-3); with
    # no looker (`playable` None) as before. Asked and not answered yet: `looking` (R55-A)
    no_video = said is not None and said.kind == connect_feed.NO_VIDEO and word == "video" and not online
    ask = None if missing or waiting or online or no_video else (item.get("rel_path"), media)
    looking = ask is not None and playable is not None and item["id"] not in playable
    can_play = online or (ask is not None and (playable is None or bool(playable.get(item["id"]))))
    # mining: Connect is making its cards now — an episode already in Anki that a level raise mines again too (alpha 2's
    # try, T3: its row showed only ✓, so no row said where the strip's arc was); a level job that waits keeps ✓
    ep = Episode(id=item["id"], label=label, number=number, title=name if audio else stem(name),
                 watched=bool(item.get("watched")),
                 cards=c, mining=item["id"] in mining, missing=missing, removed=missing and mined,
                 in_top=in_top, pct=pct_of(known, counted), n_new=n_new, status=None, mark=None,
                 new_faded=n_new is not None and getattr(numbers, "kept", False),
                 rel_path=item.get("rel_path"), play_tip="", can_play=can_play, waiting=waiting,
                 media_word=MEDIA_WORD.get(media, "video"), work_id=item.get("work_id"), show=show, show_key=show_key,
                 ask=ask, looking=looking, text=_waits_for(item, media), added=item.get("added_at"),
                 disk=item.get("mtime_ns"), media=media, tracks=tracks_said, subs=subs,
                 online=item.get("source_type") if online else None, mined_at=item.get("mined_at"),
                 elsewhere=elsewhere.get(item["id"]) if elsewhere and mined else None,       # Michi-CK2
                 level=elsewhere.get(("level", item["id"])) if elsewhere and mined else None,
                 left=elsewhere.get(("left", item["id"])) if elsewhere and mined else None,     # RR-FIX (C)
                 new_none=_new_none(elsewhere.get(("new", item["id"])) if elsewhere and mined else None, n_new,
                                    getattr(numbers, "kept", False)),                       # CARDS-SAY
                 prestudied=item.get("prestudied_at"),                                    # J-STONES
                 ks=tuple(ks) if ks else None,                                            # COMPREHENSION-1
                 by_press=by_press,                                                       # MINED-BY-PRESS
                 pages_failed=manga_pages.note(rel) if item.get("source_type") == "manga" else None,      # 06
                 pn_new=pn.get(item["id"]) if pn else None)                               # PRESTUDY-NEW
    asked = item.get("mine_asked")                    # asked again after it was mined: it mines again (Sonic's "unless asked")
    deleted = bool(item.get("mined_at")) and not mined and not (asked and str(asked) > str(item["mined_at"]))
    ep = ep._replace(deleted=deleted)
    st, mark = _ep_status(ep, word, line_n, connect, said)
    # MV-2: the folder its video left — Connect's line, else ▶'s own look's answer (`play.MovedAway`: a str, falsy)
    left = getattr(said, "moved", None) if no_video else None
    answer = playable.get(item["id"]) if playable is not None and not left else None
    left = left or (str(answer) if isinstance(answer, str) else None)     # a plain str: `MovedAway` is falsy
    if left and st.kind == "no_media" and not getattr(st, "moved", None):
        from app.connect.runner import MOVED
        st = st._replace(moved=left, tip=STRINGS["tip_connect_moved"].format(tip=MOVED.format(folder=left)))
    if online:
        from app.services.play import SITES
        tip = STRINGS["play_online"].format(site=SITES[item["source_type"]])
    elif waiting and audio:
        tip = STRINGS["play_audio_wait"]
    elif waiting and tracks_said == tracks.PICTURES:
        tip = STRINGS["play_pictures"].format(word=word)
    elif waiting:
        tip = STRINGS["play_waiting"].format(word=word)
        if tracks_said == tracks.NO_MINER:
            tip += "\n" + STRINGS["no_miner_tracks"].format(word=word)
    elif missing:
        tip = (STRINGS["play_removed"] if mined else STRINGS["play_missing_plain"] if deleted else
               STRINGS["play_missing"]).format(word=word, verb_l=verb.lower())
    elif looking:
        tip = STRINGS["play_looking"].format(word=word)                          # R55-A (A-11): nothing said yet
    elif no_video and getattr(said, "moved", None):
        tip = STRINGS["play_moved"].format(tip=said.tip, word=word)              # MV-2: Connect's line, its way on
    elif left:
        from app.connect.runner import MOVED
        tip = STRINGS["play_moved"].format(tip=MOVED.format(folder=left), word=word)    # MV-2: ▶'s own look's
    elif not can_play:
        tip = STRINGS["play_not_found"].format(word=word, verb_l=verb.lower())    # row 55 (or Connect's *No video*)
    else:
        tip = STRINGS["play"].format(verb=verb, name=label, word=word, player=STRINGS["player"][
            "manga" if item.get("source_type") == "manga" else word])
    if subs == no_subs.MADE and not waiting:
        tip += "\n" + STRINGS["play_made"]           # Michi-NS (Q5): its cards are tagged so, a misheard word can happen
    if ep.pages_failed:
        tip += "\n" + STRINGS["tip_pages_failed"].format(said=pages_said(ep.pages_failed))
    return ep._replace(status=st, mark=mark, play_tip=tip, moved=left)


# --- P4.1 L2: Connect's feed in the statuses (row 4.1.10, W-A1) -------------------------------------------------- #
def _connected(st, item, word, online=None):
    """A status as Connect's feed tells it (`feed.Item`, or None: as it was). An item with its cards in Anki, or with
    no file on disk (the disk's *No video*), keeps its own; *Mining* gives way only to *Mining*. Connect's *Mining*
    counts its cards made of the words picked (*Mining · 3/12*); its *No video* (the subtitle's video not found) is
    the amber warning; *Not timed* waits on *Mine anyway* in Needs you; a job asked for that Connect has read is
    *Asked* (R47: its own status, its reason as its tip); a job waiting (on Anki, on battery, its turn) is *Waiting*
    with the job's own reason as its tip (C7). R47: a *Mining* job that can be stopped carries its job (`stop`: the
    pill's *Stop*), one stopping says *Stopping…*. `online` (Michi-YT): an online title's episode is never *No video*
    — Connect downloads it; a *No video* a Connect from before left is a wait for its next start."""
    if _is_by_you(item) or item is not None and item.kind == connect_feed.PRESSED:      # Michi-EO: no job, none coming — `status_of` said so (*Mine*)
        return st
    if item is not None and item.kind == connect_feed.WAITS:
        return _waits(st, item.waits or 0)
    if item is not None and item.kind == connect_feed.FAILED:
        # Mattias #5: Anki Miner stopped on it twice — over its ✓ (the words it never made aren't on cards) and over
        # *No cards in Anki* (none made: nothing was deleted): *Try again*, whatever it made
        tip = (STRINGS["tip_retry"].format(tip=item.tip, k=item.made, n=item.total) if item.made else
               STRINGS["tip_retry_none"].format(tip=item.tip))
        return Status("retry", STRINGS["retry"], tip, "warn")
    if item is not None and item.kind == connect_feed.NOTHING:
        # Kura-NT: mined, no card ever made of it (`feed.NOTHING`) — said so while it holds no card, never "cards you
        # deleted"; anything else (✓, a new try's) stays its own — but a *Mine the new words* press that made nothing
        # (SWAP-WHEN, `feed.TOPPED`) says so over its ✓ until its next job: the press never ends in silence
        if item.source == connect_feed.TOPPED and st.kind in ("in_anki", "deleted"):
            return _nothing(1)
        return _nothing(1) if st.kind == "deleted" else st
    if item is None or st.kind in ("in_anki", "no_media") or (st.kind == "mining" and item.kind != connect_feed.MINING):
        return st
    if online and item.kind == connect_feed.NO_VIDEO:
        item = item._replace(kind=connect_feed.WAITING, words=connect_feed.WORDS[connect_feed.WAITING],
                             tip=connect_feed.NEXT_START, moved=None)
    if item.kind == connect_feed.MINING:
        # R47 (laptop rows 47 + 56): *Stop* pressed, the job not stopped yet -> *Stopping…*; while it can be stopped
        # its *Stop* (`stop`: the job); past the stop point (naming its clips) its hover says it is finishing
        if item.stopping:
            return Status("mining", STRINGS["stopping"],
                          STRINGS["tip_stopping_cards" if item.writing_cards else "tip_stopping"], "accent")
        stop = item.job if item.stoppable else None
        if getattr(item, "listening", None):
            # RR-FIX (B): tsubasa listening to its audio (minutes, the percent can't move) — the pill says so and the
            # minutes so far, the hover the whole line with a Swap's word (`feed.listening_words`)
            tip = STRINGS["tip_mining_doing"].format(doing=item.listening)
            return Status("mining", item.listening_pill or item.listening,
                          tip if stop is not None or item.job is None else tip + STRINGS["tip_finishing"], "accent",
                          stop)
        if item.progress is not None:       # Anki Miner's run, as it goes (laptop round 5 #23, PROVISIONAL text: lean A)
            tip = STRINGS["tip_mining_doing"].format(doing=item.doing)
            return Status("mining", STRINGS["mining_pct"].format(pct=item.progress),
                          tip if stop is not None or item.job is None else tip + STRINGS["tip_finishing"], "accent",
                          stop)
        label = STRINGS["mining_kn"].format(k=item.made, n=item.total) if item.total else STRINGS["mining"]
        tip = STRINGS["tip_mining"]
        return Status("mining", label, tip if stop is not None or item.job is None else tip + STRINGS["tip_finishing"],
                      "accent", stop)
    if item.kind == getattr(connect_feed, "LINING_UP", None):
        # Michi-AB Stage B (AB-Q3, PROVISIONAL): its audiobook lined up first — the runner's line on the pill (*Lining
        # up its audiobook… file 2 of 6*), its *Stop* while it can be stopped, *Stopping…* from that press
        if item.stopping:
            return Status("mining", STRINGS["stopping"], STRINGS["tip_stopping"], "accent")
        return Status("mining", item.tip, STRINGS["tip_lining_up"], "accent", item.job if item.stoppable else None)
    if item.kind == connect_feed.ASKED:     # R47: asked, and Connect has read the ask — its own status, its reason
        return Status("asked", STRINGS["asked"], STRINGS["tip_asked"] if item.tip == item.words else item.tip, "accent")
    if item.kind == connect_feed.NO_VIDEO:
        moved = getattr(item, "moved", None)                # MV-2: its video left its folder
        return Status("no_media", STRINGS["no_media"].format(word=word),
                      STRINGS["tip_connect_moved" if moved else "tip_connect_no_media"].format(tip=item.tip), "warn",
                      moved=moved)
    if item.kind == connect_feed.WAITING and item.tip == browser.WAIT:      # Netflix / Disney+ (`connect.browser`)
        return Status("waiting", STRINGS["waits_for_ukai"], item.tip, "dim")
    if item.kind == connect_feed.NOT_TIMED:
        return Status("waiting", STRINGS["not_timed"], STRINGS["tip_not_timed"].format(words=item.words), "warn")
    if item.kind == connect_feed.SKIPPED:   # T2: refused, its entry dismissed — quiet, never a *Waiting* to mine
        return Status("waiting", STRINGS["not_timed"], STRINGS["tip_skipped"], "faint")
    # a wait on Anki or on the battery takes *Mine now* as every *Waiting* does (P4.1's C3, "an ask never overrides a
    # wait", as amended by Sonic 2026-10-22, M-3 A): on battery the press is the yes for that one episode; waiting for
    # Anki it goes first once Anki answers — its hover says which. Warn only while it waits on you (Anki closed, a
    # prompt, another profile: `ANKI`; another Needs you entry: `HELD`); a wait on Anki that clears by itself
    # (`ANKI_WAIT`: you reviewing, Anki busy) and on battery are plain ones, as on the strip (alpha 2's try, T1;
    # A3W-5, Sonic 2026-10-24 night; `runner.anki_needs_you`)
    tone = "warn" if item.kind in (connect_feed.ANKI, connect_feed.HELD) else "dim"
    tip = item.tip
    since = since_words(getattr(item, "since", None))
    if since:                               # help cards: the wait's *since 14:02* (the ledger's `reason_at`)
        tip = STRINGS["tip_since"].format(tip=tip, since=since)
    if item.kind in (connect_feed.ANKI, connect_feed.ANKI_WAIT, connect_feed.BATTERY):
        tip = STRINGS["tip_ask_battery" if item.kind == connect_feed.BATTERY else "tip_ask_anki"].format(tip=tip)
    return Status("waiting", st.label if st.kind == "waiting" else STRINGS["waiting"], tip, tone)


def no_card_words(left, shown=3):
    """RR-FIX (C): the ✓ hover's line for the words its pick made no card for ((word, why), …): *1 word got no card:
    「心の声」 — Anki Miner's dictionary has no entry for it*, several each with why (the first `shown`, then *and N
    more*); "" for none."""
    words = [tuple(w) for w in left or () if len(w) == 2 and w[0]]
    if not words:
        return ""
    if len(words) == 1:
        return STRINGS["tip_no_card_one"].format(word=words[0][0], why=words[0][1])
    said = " · ".join(STRINGS["tip_no_card_word"].format(word=w, why=why) for w, why in words[:shown])
    more = STRINGS["tip_no_card_more"].format(n=len(words) - shown) if len(words) > shown else ""
    return STRINGS["tip_no_card"].format(n=len(words), words=said + more)


def _nothing(n):
    """Kura-NT: *Nothing new to mine* (· n for a row of several such parts), its tip why — quiet, as *No cards in
    Anki* is."""
    return Status("nothing", STRINGS["nothing"] if n == 1 else STRINGS["nothing_n"].format(n=n), STRINGS["tip_nothing"],
                  "faint")


def _waits(st, n):
    """SPOILER-SAFE (D1): an episode's (a row's) words waiting for a sentence from what you've watched — one line on
    its ✓'s hover while it has cards; with none made (every word waits), its own quiet status says so: never *Waiting*
    nor *Mine* (Connect makes them by itself once you've watched it), never *Nothing new to mine*. A *Mining* or an ask
    keeps its own."""
    if n <= 0 or st.kind in ("mining", "asked"):
        return st
    line = STRINGS["tip_waits_one"] if n == 1 else STRINGS["tip_waits"].format(n=n)
    if st.kind == "in_anki":
        return st._replace(tip=f"{st.tip}\n{line}" if st.tip else line)
    return Status("waits", STRINGS["waits_one"] if n == 1 else STRINGS["waits"].format(n=n), line, "faint")


def since_words(utc_text, now=None):
    """*since 14:02* for a ledger time (`reason_at`: UTC, "2026-11-06T22:02:00Z"), in the one time rule
    (`causes.when`); "" when there is none or it can't be read."""
    if not utc_text:
        return ""
    try:
        at = calendar.timegm(time.strptime(str(utc_text), "%Y-%m-%dT%H:%M:%SZ"))
    except (TypeError, ValueError, OverflowError):
        return ""
    from app.services import causes
    return STRINGS["since"].format(time=causes.when(at, now))


def names_click(status):
    """Does a *Waiting*'s hover already say what its click does (a wait on Anki or on the battery: `tip_ask_anki` /
    `tip_ask_battery`)? The rows' button adds no second click line then — told by its words, never its colour (alpha 3:
    a battery or reviewing wait is no longer amber)."""
    if status.kind != "waiting" or not status.tip:
        return False
    return any(status.tip.endswith(STRINGS[k].split("{tip}", 1)[1]) for k in ("tip_ask_anki", "tip_ask_battery"))


def _row_connected(st, eps, connect, word):
    """A row's status as Connect tells it: its first episode (in order) whose status Connect's feed changes — never
    one with its cards in Anki or whose cards were deleted (P4.1 WF, adversary S1: a level job on an episode already
    mined is no reason to turn the row's *Mine rest* into *Waiting*, whose *Mine now* asks for its other files)."""
    retry = None        # Mattias #5: the first part Anki Miner failed on — unless one is mining or waits on you
    if st.kind == "deleted":
        # Kura-NT: a row of parts holding no card, every one mined with nothing new to make, says so; one part whose
        # cards were deleted keeps the row's *No cards in Anki* (its words are true of that part)
        gone = [e for e in eps if e.deleted and not e.cards]
        if gone and all(getattr(connect.get(e.id), "kind", None) == connect_feed.NOTHING for e in gone):
            return _nothing(len(gone))
    for e in eps:
        item = connect.get(e.id)
        if (stone_plan.in_anki(e) or e.deleted) and getattr(item, "kind", None) != connect_feed.FAILED:
            continue                        # (a part Anki Miner failed on is no episode in Anki)
        if item is not None:
            new = _connected(st, item, word, online=getattr(e, "online", None))
            if new is st:
                continue
            if retry is None and new.kind != "retry":
                return new
            if retry is None:
                retry = new
            elif new.kind == "mining" or (new.tone == "warn" and new.kind != "retry"):
                return new                  # its progress and *Stop*; or *Not timed*, *No video*, Anki (RM2)
    if retry is None and st.kind in ("in_anki", "deleted"):
        # SWAP-WHEN: its parts with cards are passed by above; one whose *Mine the new words* made nothing says so
        # over the row's ✓ (an episode's or a movie's row is its one part), · n for a show's several
        topped = sum(1 for e in eps if getattr(connect.get(e.id), "source", None) == connect_feed.TOPPED)
        if topped:
            return _nothing(topped)
        # SPOILER-SAFE (D1): its parts' words that wait for a sentence from what you've watched, one line over its ✓
        waits = sum(getattr(connect.get(e.id), "waits", None) or 0 for e in eps
                    if getattr(connect.get(e.id), "kind", None) == connect_feed.WAITS)
        if waits:
            return _waits(st, waits)
    return retry or st
# --- end P4.1 L2


class _Shim:
    """An episode as `status_of` reads it (`mined`: its cards are in Anki — never the receipt alone)."""
    __slots__ = ("label", "cards", "mined", "missing", "removed", "in_top", "mining", "deleted", "waiting", "text",
                 "rel_path", "tracks", "subs", "own", "pages_failed")

    def __init__(self, ep, mined, own=False):
        self.label, self.cards, self.mined, self.deleted = ep.label, ep.cards if mined else 0, mined, ep.deleted
        self.missing, self.removed, self.in_top, self.mining = ep.missing, ep.removed, ep.in_top, ep.mining
        self.waiting = getattr(ep, "waiting", False)
        self.text = getattr(ep, "text", False)          # alpha 4 M1
        self.rel_path = getattr(ep, "rel_path", None)   # Hon: an audiobook's own item (`_heard`)
        self.tracks = getattr(ep, "tracks", None)       # Michi-ST
        self.subs = getattr(ep, "subs", None)           # Michi-NS
        self.pages_failed = getattr(ep, "pages_failed", None)       # 06
        self.own = own                                  # Michi-EO: in the top, never mined by itself (BY_YOU)


def _media(work, files, guessed):
    """A work's media type as its row reads it: typed, else the store's guess from the title's files, else (no title)
    from these files; a YouTube or bilibili first file a video's."""
    media = work.get("media_type")
    if media is None and guessed is not None and work:   # nobody typed it: the store's guess, from the title's files
        media = guessed.of(work)                         # (L3.1's rule; review IK-24)
    elif media is None:                                  # no title: from this piece's files
        counts = {}
        for it in files:
            kind = _kind(it)
            counts[kind] = counts.get(kind, 0) + 1
        media = media_type_guess(counts, work.get("anilist_id"), work.get("tmdb_id"))
    if media is None and files[0].get("source_type") in ("youtube", "bilibili"):
        media = "youtube"
    return media


def _show_key(item):
    """Which show of a group an item is of: its work, else its folder (else itself)."""
    w = item.get("work_id")
    return ("w", w) if w is not None else ("f", item.get("parent_folder") or item["id"])


def _show_name(work, item):
    name = item.get("title") or (item.get("rel_path") or "").rsplit("/", 1)[-1]
    return work.get("title") or work.get("youtube_channel") or item.get("parent_folder") or stem(name)


def _group(meta, piece, works, guessed):
    """A group's shows (LM11b G1), one reading for its row and its Goal tile -> (shows {key: files}, kinds {key: media},
    names {key: name}, title, line): its name the learner's, else "<first show> + N more"; its line *N files · K shows*
    (*N videos · K channels* when every show is a channel)."""
    shows = {}
    for it in piece:
        shows.setdefault(_show_key(it), []).append(it)
    kinds = {k: _media(works.get(fs[0].get("work_id")) or {}, fs, guessed) for k, fs in shows.items()}
    names = {k: _show_name(works.get(fs[0].get("work_id")) or {}, fs[0]) for k, fs in shows.items()}
    lead = names[_show_key(piece[0])]
    title = meta.get("title") or (STRINGS["group_name"].format(first=lead, n=len(shows) - 1) if len(shows) > 1
                                  else lead)
    line = STRINGS["group_line_channels" if all(m == "youtube" for m in kinds.values()) else "group_line"].format(
        n=len(piece), k=len(shows))
    return shows, kinds, names, title, line


def _status_word(eps):
    """A group's status word: the one media word its missing files share (what *No …* and the ⌀ mark speak of), else
    the one all its files share, else the neutral *media* — a group of a video and an EPUB never says "No video" of
    the EPUB."""
    words = {e.media_word for e in eps if e.missing} or {e.media_word for e in eps}
    return next(iter(words)) if len(words) == 1 else STRINGS["mixed_word"]


# --- a8 (Sonic's alpha 7 try: a stone's Done showed a second late while a Generate ran): what a row reads from its
# files' watched marks — one rule for the reader's build (`_row`) and the window's marks painted ahead of the store
# (`marked`, `app/qt/drag`)
def _channel_line(eps):
    """A channel's line: *N videos · next: <the first not watched>*."""
    nxt = next((e for e in eps if not e.watched), eps[-1])
    return STRINGS["channel_n"].format(n=len(eps), title=nxt.title)


def _watched_tail(eps):
    """*· k of n watched* after a row's line while some of the files it finishes are watched, not all; else ''."""
    finish = to_finish(eps)
    k = sum(1 for e in finish if e.watched)
    return " · " + STRINGS["watched"].format(k=k, n=len(finish)) if 0 < k < len(finish) else ""


def _next_index(eps):
    """Up next: the first file not watched (never an audiobook's waiting item), else the last."""
    return next((i for i, e in enumerate(eps) if not e.watched and not _heard(e)),
                max((i for i, e in enumerate(eps) if not _heard(e)), default=len(eps) - 1))


def _title_ep(eps, next_index, media, group):
    nxt = eps[next_index]
    if group:                                            # (each episode carries its show's name: `_episode`'s `show`)
        return STRINGS["group_ep"].format(show=nxt.show, label=nxt.label)
    return nxt.label if (len(eps) > 1 or media in EPISODIC) and media != "youtube" else ""


def _chips(eps, next_index, audio):
    """-> (chips, how many more): a row of several files, its first `CHIPS_SHOWN`."""
    if len(eps) <= 1:
        return (), 0
    return tuple(Chip(text=str(e.number) if e.number is not None else "🎧" if _heard(e)
                      else "•", watched=e.watched, next=(i == next_index), mined=stone_plan.in_anki(e),
                      tip=audio if _heard(e) and audio else
                      e.label + (f" · {e.cards} cards in Anki" if e.cards else ""))
                 for i, e in enumerate(eps[:CHIPS_SHOWN])), max(0, len(eps) - CHIPS_SHOWN)


def _counted(eps, seen):
    """SPOILER-SAFE (B2): `eps` with each one's `counted` (see `Episode`): `seen`, the work ids marked *Seen it before*
    (every episode of them ""); else an unwatched one before its show's newest watched one in the row (by `show_key`:
    a group's shows apart), that episode's label. One pass to find each show's newest watched one, one to mark."""
    newest = {}
    for i, e in enumerate(eps):
        if e.watched:
            newest[e.show_key] = i
    out = []
    for i, e in enumerate(eps):
        top = newest.get(e.show_key)
        c = "" if e.work_id in seen else eps[top].label if top is not None and i < top and not e.watched else None
        out.append(e if e.counted == c else e._replace(counted=c))
    return out


def _string(eps, next_index, media, key, hato):
    """A Current row's string: its stones' plan and their need (`stone_plan`)."""
    plan = stone_plan.plan(eps, next_index, media, key, hato)
    return plan, max(stone_plan.tightest(plan), stone_plan.ahead(plan))


def marked(row, marks, hero=False, keep=False):
    """Current's `row` with its files in `marks` ({file id: watched}) marked so — the window's own marks, painted the
    moment a stone is clicked and kept until the store's views have them (`drag.DragController`) — and everything the
    row reads from its marks read again by `_row`'s own rules, its string too (`hero`: Current's first row, read as Up
    Next; `keep` the library's `keep_watched`, as its count toward the top reads it): the row the store builds next,
    field for field. `row` itself when no mark changes it."""
    if not any(e.id in marks and e.watched != marks[e.id] for e in row.episodes):
        return row
    eps = tuple(e._replace(watched=marks[e.id]) if e.id in marks and e.watched != marks[e.id] else e
                for e in row.episodes)
    eps = tuple(_counted(eps, {e.work_id for e in row.episodes if e.counted == ""}))      # SPOILER-SAFE (B2)
    group = getattr(row, "group", False)
    if row.media == "youtube" and not group and len(eps) > 1:
        line = _channel_line(eps)
    else:
        tail = _watched_tail(row.episodes)
        line = row.line[:-len(tail)] if tail and row.line.endswith(tail) else row.line
    line += _watched_tail(eps)
    next_index = _next_index(eps)
    nxt = eps[next_index]
    chips, more = _chips(eps, next_index, row.audio)
    out = row._replace(episodes=eps, n_top=sum(1 for e in eps if counts_toward_top(e, row.tier, keep)),
                       n_watched=sum(1 for e in to_finish(eps) if e.watched),
                       next_index=next_index,
                       line=line, description=line, title_ep=_title_ep(eps, next_index, row.media, group),
                       chips=chips, more_chips=more, play_tip=nxt.play_tip, can_play=nxt.can_play,
                       string=_string(eps, next_index, row.media, row.key, row.source == "hato"))
    return _as_hero(out) if hero else out


def _row(index, tier, piece, works, numbers, cards, mining, in_top_ids, line_n, finished=False, guessed=None,
         connect=None, meta=None, playable=None, keep=False, elsewhere=None, pn=None, said_subs=None):
    first = piece[0]
    work = works.get(first.get("work_id")) or {}
    group = _is_group(meta, piece)                       # LM11b G1: `meta`, the feed's piece (a group's)
    if group:                                            # each show by its own files and type; the row by the first's
        shows, kinds, names, group_title, group_line = _group(meta, piece, works, guessed)
        media = kinds[_show_key(first)]
        eps = [_episode(it, works.get(it.get("work_id")) or {}, kinds[_show_key(it)], numbers, cards, mining,
                        it["id"] in in_top_ids, line_n, connect, names[_show_key(it)], _show_key(it), playable,
                        elsewhere, pn, said_subs)
               for it in piece]
    else:
        media = _media(work, piece, guessed)
        eps = [_episode(it, work, media, numbers, cards, mining, it["id"] in in_top_ids, line_n, connect,
                        playable=playable, elsewhere=elsewhere, pn=pn, said_subs=said_subs) for it in piece]
    eps = _counted(eps, {it.get("work_id") for it in piece                                  # SPOILER-SAFE (B2, Q4)
                         if (works.get(it.get("work_id")) or {}).get("seen_before")})
    word = MEDIA_WORD.get(media, "video")
    said = _status_word(eps) if group else word      # LM11b G1: never "No video" for a group's EPUB
    away = row_elsewhere(elsewhere, eps)             # Michi-CK2
    level = row_elsewhere(elsewhere, eps, "level")
    left = row_elsewhere(elsewhere, eps, "left")                                    # RR-FIX (C)
    news = [numbers[it["id"]][2] for it in piece if it["id"] in numbers and numbers[it["id"]][2] is not None]
    n_new = sum(news) if news else None
    new_none = _new_none(row_elsewhere(elsewhere, eps, "new"), n_new, getattr(numbers, "kept", False))    # CARDS-SAY
    st, mark = _row_status(eps, said, line_n, connect, away, level, left, new_none)
    n = len(eps)
    finish = to_finish(eps)                              # a5-2 with L6.3: a book's own files (never its audiobook's
    n_watched = sum(1 for e in finish if e.watched)      # waiting item) are what is watched and what is next
    known = sum(numbers.get(it["id"], (0, 0, 0))[0] for it in piece)
    counted = sum(numbers.get(it["id"], (0, 0, 0))[1] for it in piece)
    ks = ks_sum(e.ks for e in eps)                       # COMPREHENSION-1: summed where known and counted are
    pct = pct_of(known, counted)
    channel = work.get("title") or work.get("youtube_channel")
    single_video = media == "youtube" and n == 1 and not group
    if group:                                            # LM11b G1: its name, else "<first show> + N more"
        title, line = group_title, group_line
    elif single_video:
        title = eps[0].title
        line = channel or ""
    elif media == "youtube":
        title = channel or eps[0].title
        line = _channel_line(eps)
    else:
        title = work.get("title") or first.get("parent_folder") or eps[0].title
        nums = [e.number for e in eps if e.number is not None]
        heard = [it for it in piece if it.get("source_type") == "audio"]   # Hon (H-6, H-7): an audiobook's item
        if heard and len(heard) == n and not work.get("title_by_user"):       # a5-2: alone, the 🎧 says it: its title
            from app.audiobooks import AUDIO_MARK                            # folder's mark is never painted
            title = title[:-len(AUDIO_MARK)] if title.endswith(AUDIO_MARK) else title
        # a5-2: alone, its quiet line; paired, the book's own (the 🎧 before its title says the rest, `audio`); a6: one
        # whose transcript is its text is no waiting item (`heard_item`): its line is an episode's
        waits = [it for it in heard if heard_item(it)]
        line = STRINGS["audio_only"] if waits and len(waits) == n else range_text(media, nums, n - len(waits))
    if not finished and not single_video:
        line += _watched_tail(eps)
    next_index = _next_index(eps)
    nxt = eps[next_index]
    title_ep = _title_ep(eps, next_index, media, group)
    audio = "" if group else audio_tip(piece)            # a5-2: the 🎧's hover
    chips, more = _chips(eps, next_index, audio)
    studying = bool(first.get("pinned")) and any(it.get("pinned") for it in piece)
    stamp = max((it.get("graduated_at") or "" for it in piece), default="") or None
    accessible = _accessible(title, pct, n_new, st, ks, away) if not finished \
        else f"{title} · {spoken(st, away) if st.kind in ('in_anki', 'mining') else line}"
    key = f"p{first['piece_id']}" if first.get("piece_id") is not None else f"i{first['id']}"
    # its string planned here, never on the window's thread (B2; a mark painted ahead re-plans its own row: `marked`)
    string = None if finished else _string(eps, next_index, media, key, source_of(first, work) == "hato")
    return Row(key=key, index=index, tier=tier, work_id=first.get("work_id"), piece_id=first.get("piece_id"),
               media=media, media_word=word, verb=VERB[word], title=title, title_ep=title_ep,
               line=line, source=source_of(first, work), n_files=n, n_watched=n_watched, pct=pct,
               pct_tone=pct_tone(pct), n_new=n_new, status=st, mark=mark, episodes=tuple(eps), next_index=next_index,
               ks=ks,
               new_faded=n_new is not None and getattr(numbers, "kept", False),
               studying=studying, date=day_label(stamp) if finished else "",
               cover_title=(names[_show_key(first)] if group else work.get("title") or title),
               accessible=accessible, description=line, chips=chips, more_chips=more, play_tip=nxt.play_tip,
               can_play=nxt.can_play, string=string, cover=cover_of(work), group=group,
               works=tuple(dict.fromkeys(it["work_id"] for it in piece if it.get("work_id") is not None)),
               cards_out=any(it.get("in_learning_order", 1) == 0 for it in piece),     # --- W3.2 Q4
               audio=audio,                                                            # a5-2
               n_top=0 if finished else sum(1 for e in eps if counts_toward_top(e, tier, keep)),   # 3.0.1 item 12
               new_none=new_none,                                                      # CARDS-SAY
               elsewhere=away, level=level, left=left,                                 # Michi-CK2, RR-FIX (C)
               prestudied=tuple(e.label for e in eps if e.prestudied),                 # J-STONES
               seen=not group and bool(work.get("seen_before")))                       # SPOILER-SAFE (Q4)


class RowCache:
    """Rows kept between builds (the reader holds one): a piece whose items and work are the same objects as last time
    (the reader's copy replaces a row's dict only when the feed changed it) and whose cards, mining and place in the top
    are unchanged gives back last time's `Row` — the same object, so the window repaints nothing for it. A new numbers
    version clears it — or, when the numbers say which items they changed (`begin(..., changed=)`: a drop moves *N new*
    on a few rows), only the rows holding one of them."""

    def __init__(self):
        self.rows = {}
        self.version = None
        self.hits = self.misses = 0
        self.same_global = False                      # set by `begin`: nothing global moved since the last build
        self._glob = self._cards = None
        self._connect = None                          # P4.1 L2: the Connect feed's items the last build read
        self._miner = None                            # Michi-U: the Anki Miner Connect knew of (`Feed.miner`)
        self._next = {}
        self.guess_seen, self.guess_counts = {}, {}   # `_Guesses`: each row counted once, kept while it is the same object
        # the ids changed since the counts were last brought up to date, kept until a build counts (a build with no
        # untyped title on the list never does: review 2026-10-08, the Haiku pass, four lenses); None: unknown, all
        self.guess_pending = None
        self.sections = {}                            # "goal" / "finished": what `build` made of them last (`_kept`)
        self.worst = None                             # the last build's `worst_needs` (kept while equal: one object)
        self.by_you = {}                              # Michi-EO: `_by_you`'s last feed items (kept while equal)
        self._subs = None                             # SUBS-CARD-ONE: `no_subs.Answers.state` the last build read

    def note_changed(self, changed):
        """The item ids the feed changed or let go since the last build (None: unknown — every item looked at)."""
        if changed is None or self.guess_pending is None:
            self.guess_pending = None                # a full count is owed: it stays owed until a build counts
        else:
            self.guess_pending |= set(changed)

    def begin(self, version, cards=None, mining=None, in_top=None, line_n=None, changed=None, connect=None,
              miner=None):
        """`changed`: the item ids the numbers changed since the cache's version (None: unknown — every row again).
        `miner` (Michi-U): the Anki Miner Connect knows of (`feed.Feed.miner`) — moved (an update followed), every
        row is built again once: what *Waits for Anki Miner* says, and whether a book can be mined, read it."""
        if miner != self._miner:
            self.rows, self._miner = {}, miner
        if version != self.version:
            changed = None if changed is None else set(changed)
            self.rows = {} if changed is None else \
                {k: v for k, v in self.rows.items() if changed.isdisjoint(it["id"] for it in v[2])}
            self.version = version
        glob = (id(cards), frozenset(mining or ()), frozenset(in_top or ()), line_n)
        self.same_global = glob == self._glob and cards is self._cards and connect is self._connect   # P4.1 L2
        self._glob, self._cards, self._connect = glob, cards, connect
        self._next = {}

    def answered(self, state):
        """SUBS-CARD-ONE: the finders' round opened or ended since the last build (`no_subs.Answers.state`): the kept
        rows with a waiting video are built again in this view, never one by one as the feed comes to them — else the
        missing-subtitles card names a changed show's episodes first and the kept shows' a view later."""
        if state == self._subs:
            return
        self._subs = state

        def waits(row):
            return any(e.waiting for e in row.episodes)
        gone = {k for k, v in self.rows.items() if waits(v[3])}
        self.rows = {k: v for k, v in self.rows.items() if k not in gone}
        tray = self.sections.get("arrivals")
        old = [k for k, v in tray[4][2].items() if waits(v[3])] if tray is not None else ()
        for k in old:
            del tray[4][2][k]
        for name, moved in (("arrivals", old), ("finished", any(k[1] for k in gone))):
            if moved:                                 # its section isn't kept whole (`_kept`: another tier's list)
                self.sections[name] = (None,) + self.sections[name][1:]

    def end(self):
        self.rows = self._next


def _is_group(meta, piece):
    """Whether `piece` reads as a group (LM11b G1): its feed piece is of kind 'group' and holds two shows or more. LM11b
    G5: one holding a single show is that show's run, as the store makes it (`_settle_kinds`) — read so while the
    reader builds in a write the store hasn't made yet (`LibraryReader.expect`). One rule for its row, its Goal tile and
    the Soon line (H-B4)."""
    if meta is None or meta.get("kind") != "group":
        return False
    first = _show_key(piece[0])
    return any(_show_key(it) != first for it in piece)


def _group_meta(metas, piece):
    """The feed's piece (`build(pieces=)`) of a piece of kind 'group', else None — its kind alone (a group the Soon line
    cuts between its shows holds one show each side; Goal reads a group's runs together)."""
    meta = metas.get(piece[0].get("piece_id")) if metas else None
    return meta if meta is not None and meta.get("kind") == "group" else None


def _group_of(metas, piece):
    """The feed's piece of a piece that reads as a group (`_is_group`), else None (LM11b G1)."""
    meta = _group_meta(metas, piece)
    return meta if _is_group(meta, piece) else None


_Sig = namedtuple("_Sig", "n line_n hero cards mining in_top guess connect play keep elsewhere pn")
#   a cached row's signature (`_cached_row`), read by name: read by place, the fast path once took Connect's part
#   (the last, added in P4.1 L2) for the type guess and kept a row whose guess had moved. `play` (row 55): its items'
#   ▶ answers — checked on the fast path too, so new answers rebuild only the rows whose answer moved. `elsewhere`
#   (Michi-CK2): its files' and its own ✓ answers (`card_chip`), so a count that moved rebuilds only its rows. `pn`
#   (PRESTUDY-NEW): its files' waiting counts, None while none has one — a count that moved rebuilds only its row


def _same(a, b):
    """A row's makings beside its items — its work, or a group's (meta, works…) — the same objects as last time."""
    return a is b or (type(a) is tuple and type(b) is tuple and len(a) == len(b) and all(x is y for x, y in zip(a, b)))


def _guess(guessed, work):
    return guessed.of(work) if guessed is not None and work and work.get("media_type") is None else None


def row_elsewhere(elsewhere, eps, kind=None):
    """A row's ✓ answer (Michi-CK2): its one file's, or its files' words each once (the answer keyed by their ids); None
    while not counted. `kind` "level": its split instead (lean A); "left": its words with no card (RR-FIX C); "new": its
    new words, and how many of them have no card (CARDS-SAY)."""
    if not elsewhere or not eps:
        return None
    key = eps[0].id if len(eps) == 1 else tuple(e.id for e in eps)
    return elsewhere.get(key if kind is None else (kind, key))


def _new_none(answer, n_new, kept):
    """CARDS-SAY: how many of the `n_new` words shown beside it have no card, from the ✓ counter's (n, none) — None while
    its n is another (the numbers moved since: its next answer says), or the figure is the last plan's (`kept`)."""
    return answer[1] if answer and not kept and answer[0] == n_new else None


def _elsewhere_sig(elsewhere, piece):
    """What a cached row reads of the ✓ answers: each file's and the row's own — None while none of them has one,
    however many other rows do (the first answers for one row never build every other row again)."""
    if not elsewhere:
        return None
    ids = tuple(it["id"] for it in piece)
    sig = tuple(elsewhere.get(i) for i in ids) + ((elsewhere.get(ids),) if len(ids) > 1 else ()) + \
        tuple(elsewhere.get(("level", i)) for i in ids) + ((elsewhere.get(("level", ids)),) if len(ids) > 1 else ()) + \
        tuple(elsewhere.get(("left", i)) for i in ids) + ((elsewhere.get(("left", ids)),) if len(ids) > 1 else ()) + \
        tuple(elsewhere.get(("new", i)) for i in ids) + ((elsewhere.get(("new", ids)),) if len(ids) > 1 else ())
    return sig if any(v is not None for v in sig) else None


def _pn_sig(pn, piece):
    """What a cached row reads of the waiting counts (PRESTUDY-NEW): its files' — None while none of them has one."""
    if not pn:
        return None
    sig = tuple(pn.get(it["id"]) for it in piece)
    return sig if any(sig) else None


def _fin_waiting(row):
    """FINISHED-VIDEOS E10 (PROVISIONAL): a Finished row whose episodes wait for their subtitle says so on its line in
    Current's words (*Ep 1–3 · No subtitles yet · 2*) — Finished's own status shows only *Mining…* / ✓ N."""
    waits = [e for e in row.episodes if getattr(e, "waiting", False)]
    if not waits:
        return row
    said = subs_words(waits)                         # SUBS-ASK: *Looking for subtitles… 3/12*, as Current's rows
    plain = "pictures" if all_pictures(waits) else "no_subs"
    return row._replace(line=f"{row.line} · " + (said or (STRINGS[plain] if len(waits) == 1 else
                                                          STRINGS[plain + "_n"].format(n=len(waits)))))


def _finished_elsewhere(elsewhere, fin_items):
    """Finished's ✓ answers (Michi-CK2): its files' and its rows' — the section is kept whole while they read the same
    (another tier's answer moving never builds it again)."""
    if not elsewhere:
        return None
    ids = {r["id"] for r in fin_items}
    files = tuple((elsewhere.get(r["id"]), elsewhere.get(("level", r["id"])), elsewhere.get(("left", r["id"])))
                  for r in fin_items)
    rows = tuple(sorted(((k, v) for k, v in elsewhere.items() if type(k) is tuple and
                         (k[0] in ids or (k[0] in ("level", "left") and type(k[1]) is tuple and k[1][0] in ids))),
                        key=repr))
    return (files, rows) if rows or any(v != (None, None, None) for v in files) else None


def _cached_row(cache, index, tier, piece, works, numbers, cards, mining, in_top, line_n, finished, guessed, hero,
                connect=None, soon_from=None, soon_piece=None, meta=None, playable=None, keep=False, elsewhere=None,
                pn=None, said_subs=None):
    """`meta`: a group's piece from the feed (LM11b G1), else None. `playable`: ▶'s answers (row 55), else None.
    `elsewhere`: the ✓ chip's answers (Michi-CK2), else None. `pn`: the waiting counts (PRESTUDY-NEW), else None."""
    if cache is None:
        row = _row(index, tier, piece, works, numbers, cards, mining, in_top, line_n, finished, guessed, connect, meta,
                   playable, keep, elsewhere, pn, said_subs)
        row = _as_hero(row) if hero else row
        return row._replace(soon_from=soon_from, soon_piece=soon_piece) if soon_from is not None else row  # P-LF-16
    first = piece[0]
    work = works.get(first.get("work_id"))
    if meta is None:
        made = work
        # a title nobody typed: its guess is read from all its files, so another piece's new file can move it (reviews
        # 2026-10-08, the Haiku pass: a cached row kept the old type)
        guess = _guess(guessed, work)
    else:                                            # LM11b G1: a group is its piece's meta and every show's work
        group_works = tuple(works.get(w) for w in dict.fromkeys(it.get("work_id") for it in piece))
        made = (meta,) + group_works
        guess = tuple(_guess(guessed, w) for w in group_works)
    key = (tier, finished, first.get("piece_id"), first["id"], getattr(numbers, "version", None))  # L1: Finished's
    hit = cache.rows.get(key)
    same_items = hit is not None and _same(hit[1], made) and len(hit[2]) == len(piece) and \
        all(map(operator.is_, hit[2], piece))       # (a4: C's walk, not a generator's)
    # row 55: as shown — found, not found, and not answered yet (R55-A: Up Next's *Looking…*, its tip) each its own
    play = None if playable is None else tuple(playable.get(it["id"]) for it in piece)
    sig_away = _elsewhere_sig(elsewhere, piece)
    sig_pn = _pn_sig(pn, piece)
    if same_items and cache.same_global and hit[0].hero == hero and hit[0].guess == guess and hit[0].play == play \
            and hit[0].keep == keep and hit[0].elsewhere == sig_away and hit[0].pn == sig_pn:
        sig = hit[0]                                 # nothing global moved: the same objects are the same row
    else:
        sig = _Sig(len(piece), line_n, hero, tuple(cards.get(it["id"], 0) for it in piece),
                   tuple(it["id"] in mining for it in piece), tuple(it["id"] in in_top for it in piece), guess,
                   None if connect is None else tuple(connect.get(it["id"]) for it in piece),     # --- P4.1 L2
                   play, keep, sig_away, sig_pn)
    if same_items and hit[0] == sig and (hit[3].soon_from, hit[3].soon_piece) == (soon_from, soon_piece):  # same cut
        row = hit[3]
        if row.index != index:
            row = row._replace(index=index)
        cache.hits += 1
    else:
        row = _row(index, tier, piece, works, numbers, cards, mining, in_top, line_n, finished, guessed, connect, meta,
                   playable, keep, elsewhere, pn, said_subs)
        if hero:
            row = _as_hero(row)
        if soon_from is not None:                    # P-LF-16
            row = row._replace(soon_from=soon_from, soon_piece=soon_piece)
        cache.misses += 1
    cache._next[key] = (sig, made, tuple(piece), row)
    return row


def _as_hero(h):
    """The hero reads as it's painted: its next episode's numbers with the episode, and its row's own status (Q33: as
    every row) said as the whole's — "all of it", never in one breath with the episode's (AD-9)."""
    nxt = h.episodes[h.next_index]
    return h._replace(accessible=_said(STRINGS["acc_hero"].format(
        title=h.title, ep=h.title_ep, status=spoken(h.status, h.elsewhere),
        pct=STRINGS["acc_pct_none"] if nxt.pct is None else STRINGS["pct_hero"].format(pct=round(nxt.pct)) + (
            "" if ks_pct(nxt.ks) is None else " · " + STRINGS["acc_sentences"].format(pct=round(ks_pct(nxt.ks)))),
        new="" if nxt.n_new is None else STRINGS["new"].format(n=nxt.n_new))).replace("  ", " "))


def _by_tier(items):
    """Each tier's items in `(ord, id)` order — one pass, one sort per tier."""
    out = {t: [] for t in ("arrivals", "now", "soon", "goal", "graduated")}
    for r in items.values():
        out.setdefault(r.get("tier"), []).append(r)
    for rows in out.values():
        rows.sort(key=lambda r: (r.get("ord") or 0.0, r["id"]))
    return out


def _current_items(items):
    return ordered_tier(items, "now") + ordered_tier(items, "soon")


def _kind(item):
    """A file's source type as the store counts it for a guess (`library_store.media_type`): its stamped type, else
    its extension (`infer_source_type`; an unstamped .epub or .txt is text, an .srt a subtitle — review IK-29)."""
    return infer_source_type(item.get("rel_path") or "", declared=item.get("source_type"))


class _Guesses:
    """A title's media type when nobody said (`media_type_guess` over **all** its files, as L3.1's store guesses it):
    the files counted by title, once a build, when a title nobody typed is on the list. A cached row keeps the guess in
    its key, so another piece's new file that moves the title's type rebuilds it. With the reader's RowCache the counts
    are kept between builds and only the rows the feed replaced are counted again (review C-6: ~5 ms a build at 20,000
    files, holding Python's lock against the window's thread)."""

    def __init__(self, items, cache=None):
        self.items = items
        self.cache = cache
        self.counts = None

    def of(self, work):
        if self.counts is None:
            self.counts = self._count()
        return media_type_guess(self.counts.get(work.get("id")), work.get("anilist_id"), work.get("tmdb_id"))

    def _count(self):
        seen, counts = ({}, {}) if self.cache is None else (self.cache.guess_seen, self.cache.guess_counts)

        def add(entry, n):
            c = counts.setdefault(entry[1], {})
            c[entry[2]] = c.get(entry[2], 0) + n
            if c[entry[2]] <= 0:
                del c[entry[2]]
                if not c:
                    del counts[entry[1]]
        pending = None if self.cache is None else self.cache.guess_pending
        if self.cache is not None:
            self.cache.guess_pending = set()             # brought up to date below: from here on, only what changes
        if pending is not None and seen:
            # the reader said which ids changed (speed round 5: a walk of all 20,000 items on every build, on the
            # reader's thread, holding Python's lock against the window's); the rest are the same objects
            for i in pending:
                r, old = self.items.get(i), seen.get(i)
                if old is not None and old[0] is r:
                    continue
                if old is not None:
                    add(seen.pop(i), -1)
                if r is not None:
                    seen[i] = entry = (r, r.get("work_id"), _kind(r))
                    add(entry, 1)
            return counts
        for i, r in self.items.items():
            old = seen.get(i)
            if old is not None and old[0] is r:          # the same row object: the feed didn't change it
                continue
            if old is not None:
                add(old, -1)
            seen[i] = entry = (r, r.get("work_id"), _kind(r))
            add(entry, 1)
        if len(seen) > len(self.items):                  # rows gone from the feed
            for i in [i for i in seen if i not in self.items]:
                add(seen.pop(i), -1)
        return counts


def stat_kind(status):
    """What a row shows at rest right of its string, as far as its width goes: its Anki count ("in_anki", the label),
    mining's icon ("mining"), or nothing (None)."""
    if status is None:
        return None
    if status.kind == "in_anki":
        return ("in_anki", status.label)
    return "mining" if status.kind == "mining" else None


def worst_needs(rows):
    """For the one title width every Current row shares (W3.1a B2): over `rows` (Current's below Up Next, as the window
    reads them), the string that needs the most room for each kind of Anki count shown beside it — {kind: (need, plan)},
    kind None (no count), "mining" or ("in_anki", its label). The window adds each kind's own width (its font's) and
    takes the largest: a few numbers, never a walk over every row on its thread."""
    out = {}
    for row in rows:
        if row.string is None:
            continue
        kind = stat_kind(row.status)
        plan, need = row.string
        hit = out.get(kind)
        if hit is None or need > hit[0]:
            out[kind] = (need, plan)
    return out


def keep_watched(options):
    """W-1: the library's *Keep studying watched episodes* in the feed's `options` (absent: off)."""
    try:
        return bool(int((options or {}).get("keep_watched") or 0))
    except (TypeError, ValueError):
        return False


def side_by_side(options):
    """Kyou-A: the library's *New cards come from: Current's top two, side by side* in the feed's `options` (absent:
    off)."""
    try:
        return bool(int((options or {}).get("side_by_side") or 0))
    except (TypeError, ValueError):
        return False


def side_rows(current, seasons=None):
    """Kyou-C: the feed's rows of Current as the store's one rule reads them (`library_store.side_pair`):
    `(id, tier, work_id, availability, watched, mined_at)` — Kyou-D: a show's seasons one title (`seasons`)."""
    from app.library_store import as_seasons
    return as_seasons([(r["id"], r.get("tier"), r.get("work_id"), r.get("availability"), r.get("watched"),
                        r.get("mined_at")) for r in current], seasons)


def soon_count(options):
    """Kyou-D: the Soon line's count in the feed's `options` (`soon_line`), or None (no line, or unreadable)."""
    try:
        k = (options or {}).get("soon_line")
        return None if k is None else int(k)
    except (TypeError, ValueError):
        return None


def side_on(rows, keep=False, cards=None, line=None):
    """Kyou-D: the titles side by side has on — the first two taking turns (`library_store.side_pair`, the one rule)
    -> the id of each one's first file to study (where its turn stands, the pill's row), or () when there aren't two."""
    from app.library_store import SIDE_TITLES, counts, side_pair, title_key
    pair = side_pair(rows, keep, cards, line)
    if pair is None:
        return ()
    want, out = set(pair[1][:SIDE_TITLES]), []
    for r in rows:
        key = title_key(r[0], r[2])
        if key in want and r[3] == "available" and counts(r[1], r[4], keep):
            want.discard(key)
            out.append(r[0])
            if not want:
                break
    return tuple(out)


def with_side(rows, on_ids):
    """Kyou-D: `rows` (a view's, in order) with `side_with` set on the rows holding the titles side by side has on —
    `on_ids` (`side_on`: each title's first file to study) — each naming the other title (in a group's row, its show;
    else its row's title); every other row's cleared. Only a row whose pill changed is a new Row (the rest keep their
    pictures). The same on the built rows and a drop's, so the pill never changes its words at a drop."""
    at = {}
    if on_ids:
        for k, row in enumerate(rows):
            for e in row.episodes:
                if e.id in on_ids:
                    at[e.id] = (k, getattr(e, "show", None) or row.title)
    names = [at[i] for i in on_ids if i in at]
    want = {}
    if len(names) == 2:
        (k0, n0), (k1, n1) = names
        want = {k0: n1} if k0 == k1 else {k0: n1, k1: n0}
    out = list(rows)
    for k, row in enumerate(rows):
        other = want.get(k)
        if getattr(row, "side_with", None) != other:
            out[k] = row._replace(side_with=other)
    return out


def side_order(rows, keep=False, cards=None, n=None, line=None):
    """Kyou-A: the ids of Current's files that can be mined (available, counting) in the store's side-by-side order
    (`library_store.woven`: the titles taking turns two at a time, those stepping aside after them — Kyou-C,
    `side_pair` by Junban's count `cards`), or None when it holds fewer than two titles to study — the store's
    `_mine_ids` read on `side_rows`' rows. `n`: only the first `n` (the top line's)."""
    from app.library_store import counts, side_pair, title_key, woven
    pair = side_pair(rows, keep, cards, line)
    if pair is None:
        return None
    _every, titles, aside = pair
    title_of = {r[0]: title_key(r[0], r[2]) for r in rows}.get
    ok = [r[0] for r in rows if r[3] == "available" and counts(r[1], r[4], keep)]
    return woven(ok, title_of, titles, aside=aside, n=n)


def _side_in_top(rows, top_ids):
    """Kyou-A: what is *in the top* while side by side is on — the files the turns mine, and each missing file whose
    title's next file to mine is one of them (it waits on the top, as above a line it would: Needs you's). `rows`:
    `side_rows`'."""
    from app.library_store import title_key
    in_top = set(top_ids)
    nxt = {}
    for r in reversed(rows):
        item_id, work_id, availability = r[0], r[2], r[3]
        key = title_key(item_id, work_id)
        if item_id in in_top:
            nxt[key] = True
        elif availability == "missing":
            if nxt.get(key):
                in_top.add(item_id)
        elif availability != "waiting":
            nxt[key] = False
    return in_top


def side_top(rows, line_n, keep=False, cards=None, line=None, seasons=None):
    """Kyou-B (KA-4): the top of Current's `rows` in an order the window paints ahead of the store (a drop's, its marks)
    read by the store's side-by-side rule, as `build` reads it on the feed's rows (`side_order`, `_mine_ids`,
    `_side_in_top`) -> (the ids the turns mine, in their order; what is *in the top*), or None when the rows hold fewer
    than two titles to study (the store's rule is then today's, by prefix). `cards`: Junban's last count (the view's
    `side_cards`, Kyou-C). One pass over the rows' files (Kyou-C: a drop at 1,000 titles / 20k files). Kyou-D: `line`,
    the Soon line's count, and `seasons` (the view's `side_line`, `side_seasons`): only titles above the line step
    in, on the painted order — and the third of the answer, the ids of the titles on (`side_on`: the pills)."""
    from app.library_store import as_seasons
    current = as_seasons([(e.id, r.tier, e.work_id,
                           "missing" if e.missing else "waiting" if getattr(e, "waiting", False) else "available",
                           e.watched, getattr(e, "mined_at", None)) for r in rows for e in r.episodes], seasons)
    top_ids = side_order(current, keep, cards, n=line_n, line=line)   # every id the turns hold can be mined
    if top_ids is None:
        return None
    return top_ids, _side_in_top(current, top_ids), side_on(current, keep, cards, line)


def mark_moves_list(tier, ep, keep):
    """W-1: does marking `ep` (an episode of a row in `tier`) watched, or not, move what the list counts? The store's
    one rule (`library_store.counts`, `keep` the library's `keep_watched`); a video waiting for its subtitle is in no
    list, watched or not (`Store.schedule`). What the stone's tip, the mark's toast and its one-time hint say."""
    from app.library_store import counts
    return not getattr(ep, "waiting", False) and counts(tier, False, keep) != counts(tier, True, keep)


def _mine_ids(current, n, keep=False):
    """The store's `_mine_ids`: the top `n` available files of Current, in order (a video waiting for its subtitle is
    never one: SRC W1b) that count by the store's one rule (`library_store.counts`, W-1: a watched one while `keep`,
    the library's `keep_watched`, is off has nothing left to mine)."""
    from app.library_store import counts
    out = []
    for r in current:
        if len(out) >= n:
            break
        if r.get("availability") not in ("missing", "waiting") and counts(r.get("tier"), r.get("watched"), keep):
            out.append(r["id"])
    return out


def _kept(cache, name, tier_rows, changed, changed_works, more=()):
    """What the last build made of a tier shown whole (Goal, Finished), when nothing in it can have changed: the
    reader's tier list is the same object (it makes a new one when an item moves in or out), none of its items is
    among the ids the feed changed, none of its works among the works it changed, and `more` (anything else it shows)
    is equal. Else None: built again (S19; review IK-36 — at 20,000 files they were walked on every build)."""
    if cache is None or changed is None or changed_works is None:
        return None
    hit = cache.sections.get(name)
    if hit is None or hit[0] is not tier_rows or hit[3] != more:
        return None
    if not hit[1].isdisjoint(changed) or not hit[2].isdisjoint(changed_works):
        return None
    return hit[4]


def _keep(cache, name, tier_rows, work_ids, more, made):
    if cache is not None:
        cache.sections[name] = (tier_rows, frozenset(r["id"] for r in tier_rows), frozenset(work_ids), more, made)


# --- New arrivals (W3.2 S1) --------------------------------------------------------------------------------------- #
def _arrival_unit(media):
    return "videos" if media == "youtube" else "eps" if media in EPISODIC or media == "podcast" else "parts"


def per_episode(item_ids, estimates):
    """*N new / ep*: the estimates' *N new* (each file asked with the earlier ones placed, IK-5) summed over the files
    and divided by them, rounded — None while any file has none (a dash until every answer is in)."""
    if not item_ids or estimates is None:
        return None
    vals = [estimates.get(i) for i in item_ids]
    if any(v is None for v in vals):
        return None
    return int(sum(vals) / len(vals) + 0.5)


no_subs_mod = no_subs          # (`status_of` names its waiting episodes `no_subs`)
NOT_FOUND_ZH = "not-found-zh"  # Zh-H: what `subs_said` calls a Chinese NOT_FOUND (its note's third part), never stored
SUBS_KEYS = {no_subs.MAKING: "subs_making", no_subs.LOOKING: "subs_looking", no_subs.QUEUED: "subs_queued",
             no_subs.CHECKING: "subs_checking", no_subs.NOT_FOUND: "subs_not_found",
             no_subs.FAILED: "subs_failed", no_subs.NO_SPEECH: "subs_no_speech", no_subs.UNREADABLE: "subs_unreadable",
             NOT_FOUND_ZH: "subs_not_found_zh"}


def subs_said(eps):
    """Michi-NS: what waiting videos' subtitle notes say together -> (kind, its date or None), else None: MAKING when
    any is being made; else, while any is looked for (SUBS-ASK), LOOKING — QUEUED or CHECKING when all of those are —;
    else the one kind every one of them shares (NOT_FOUND: the earliest date hato looks again, `3 Nov`); a mix (or
    none said) is the plain *No subtitles yet*."""
    notes = [getattr(e, "subs", None) for e in eps]
    kinds = [n[0] if isinstance(n, tuple) else n for n in notes]
    if not kinds:
        return None
    if no_subs.MAKING in kinds:
        return no_subs.MAKING, None
    finding = {k for k in kinds if k in no_subs.FINDING}         # Mado-FU2: one looked for, the rest next: *Looking*
    if finding:
        return (finding.pop() if len(finding) == 1 else no_subs.LOOKING), None
    if kinds[0] in SUBS_KEYS and all(k == kinds[0] for k in kinds):
        dates = sorted(n[1] for n in notes if isinstance(n, tuple) and isinstance(n[1], str) and n[1])
        zh = kinds[0] == no_subs.NOT_FOUND and any(isinstance(n, tuple) and n[2:3] == ("zh",) for n in notes)
        return NOT_FOUND_ZH if zh else kinds[0], _day(dates[0]) if dates else ""
    return None


def subs_words(eps, arrival=False):
    """What `subs_said` says, in the row's words (`arrival`: the tray's, lower case), or None: while hato answers for
    some of several, how many it is done with (*Looking for subtitles… 3/12*); only some of them looked for
    (SUBS-ASK-2: the card asks about the rest), how many (*Looking for 2 of 4…*)."""
    said = subs_said(eps)
    if said is None:
        return None
    kind, date = said
    name, head = SUBS_KEYS[kind], "arr_" if arrival else ""
    if kind in no_subs.FINDING:
        notes = [n for n in (getattr(e, "subs", None) for e in eps) if (n[0] if isinstance(n, tuple) else n)
                 in no_subs.FINDING]
        if len(notes) < len(eps):
            return STRINGS[head + "subs_looking_some"].format(k=len(notes), n=len(eps))
        done = sum(1 for n in notes if isinstance(n, tuple) and n[1])
        if done and len(notes) > 1:
            return STRINGS[head + "subs_looking_n"].format(done=done, n=len(notes))
    elif kind == no_subs.MAKING and len(eps) > 1 and not arrival:
        name = "subs_making_n"
    return STRINGS[head + name].format(date=date)


def all_pictures(eps):
    """Michi-ST: are the only subtitles of every one of these waiting videos drawn as pictures inside it? Said once
    nothing is said of a search or a make (`subs_said`), the same in Current, New arrivals and Finished (SUBS-ASK-2)."""
    return bool(eps) and all(getattr(e, "tracks", None) == "pictures" for e in eps)


def _day(iso):
    """`2026-11-03` -> `3 Nov` (the row's short date); one that can't be read as it is."""
    try:
        y, m, d = (int(x) for x in iso.split("-")[:3])
        return f"{d} {calendar.month_abbr[m]}"
    except (ValueError, IndexError):
        return iso


def _arrival(piece, works, cards, estimates, guessed, said_subs=None):
    """One tray row from one piece of the arrivals tier: titled as Current's rows are (`_row`), its source from hato's
    folder, its files' type and the work's AniList id (the feed carries no pairing: see `source_of`), else the disk."""
    row = _row(0, "arrivals", piece, works, {}, cards, set(), set(), 20, finished=True, guessed=guessed,
               said_subs=said_subs)
    first = piece[0]
    work = works.get(first.get("work_id")) or {}
    media, eps = row.media, row.episodes
    n = len(eps)
    # the chip says hato for every file hato brought — its mix or a show in its series folder (HATO-JOIN: only the mix
    # is `source_of`'s "hato" in Current)
    source = "hato" if (first.get("rel_path") or "").startswith(HATO_FOLDER) else row.source or "disk"
    channel = (work.get("title") or work.get("youtube_channel")) if media == "youtube" else None
    if media == "youtube" and n == 1:
        line = channel or ""
    else:
        line = row.line if any(_heard(e) for e in eps) else \
            range_text(media, [e.number for e in eps if e.number is not None], n)     # Hon: an audiobook's, `_row`'s
    ids = tuple(it["id"] for it in piece)
    n_cards = sum(cards.get(i, 0) for i in ids)
    no_media = sum(1 for e in eps if e.missing)
    parts = ((line, "dim"),) if line else ()
    if n_cards:
        parts += ((STRINGS["arr_cards"].format(n=n_cards), "ok"),)
    if no_media:
        parts += ((STRINGS["arr_no_media_one" if no_media == 1 else "arr_no_media"].format(n=no_media), "warn"),)
    waiting = sum(1 for e in eps if e.waiting)                      # SRC W1b: K5's videos with no subtitle yet
    heard = sum(1 for e in eps if _heard(e))                        # Hon (H-7): an audiobook waits for Anki Miner
    said = subs_words([e for e in eps if e.waiting and not _heard(e)], True) if waiting > heard else None    # Michi-NS
    if said is not None:
        parts += ((said, "dim"),)
    elif all_pictures([e for e in eps if e.waiting and not _heard(e)]):
        parts += ((STRINGS["arr_pictures"], "dim"),)
    elif waiting > heard:
        parts += ((STRINGS["arr_no_subs"], "dim"),)
    if heard and heard < n:                                         # a5-2: alone, its line says it already
        parts += ((STRINGS["arr_audio_wait"], "dim"),)
    watched = all(e.watched for e in eps)
    unit = _arrival_unit(media)
    one, many = STRINGS["arr_units"][unit]
    per_ep = per_episode(ids, estimates)
    if per_ep is None:
        tip = STRINGS["per_ep_tip_none"].format(files=n, units=one if n == 1 else many)
        number = STRINGS["acc_per_ep_none"]
    else:
        tip = STRINGS["per_ep_tip"].format(n=per_ep, each=STRINGS["arr_each"][unit], files=n,
                                           units=one if n == 1 else many)
        number = STRINGS["per_ep"].format(n=per_ep, unit=STRINGS["per_unit"][unit])
    return Arrival(key=row.key, work_id=row.work_id, piece_id=row.piece_id, item_ids=ids,
                   rel_paths=tuple(it.get("rel_path") for it in piece), title=row.title, media=media,
                   media_word=row.media_word, source=source, chip=STRINGS["chip"][source], channel=channel, line=line,
                   cards=n_cards, no_media=no_media, parts=parts, n_files=n, watched=watched,
                   group="watched" if watched else "new",
                   added_at=max((it.get("added_at") or "" for it in piece), default="") or None,
                   cover_title=row.cover_title, per_ep=per_ep, tip=tip, cover=row.cover, waiting=waiting,  # Q6, W1b
                   episodes=eps,                                                            # P4.1 WF
                   audio=row.audio,                                                         # a5-2
                   accessible=STRINGS["acc_arrival"].format(title=row.title, line=" · ".join(t for t, _ in parts),
                                                            number=number).replace(" ·  · ", " · "))


def arrival_folder(where):
    """(K7, alpha 4) The folder an arrival's row names when another row shares its title, from where its original sits
    (`SourceLooks.folders(detail=True)`: {"root", "folder", "rel"}): the last one or two parts of `rel`
    (`ハリー・ポッター › 2 秘密の部屋`), the source folder's own name for a file at its top; None without an answer. Never
    the library copy's path (that is where Surasura keeps it, not where it came from)."""
    if not isinstance(where, dict):
        return None
    parts = [p for p in (where.get("rel") or "").split("/") if p]
    if not parts:
        root = where.get("root")
        name = os.path.basename(os.path.normpath(root)) if root else ""
        parts = [name] if name else []
    return STRINGS["arr_folder_sep"].join(parts[-2:]) or None


CHIP_MAX = 24                       # SRC W1b: an arrival's folder name on its chip, at most this long


def _named_arrival(a, where, shared, named):
    """`a` with its source folder's name on its chip and, when another row shares its title (`shared`), its own
    folder first on its line (K7) — the same object while neither moved (S19; `named`: key -> (a, where, shared,
    ours), last build's). `where`: the looks' answer for its first item."""
    if not where:
        return a
    kept = named.get(a.key)
    if kept is not None and kept[0] is a and kept[1] is where and kept[2] is shared:
        return kept[3]
    root = where.get("root") if isinstance(where, dict) else where      # (a looks without `detail`: the root)
    if not root:
        return a
    folder = arrival_folder(where) if shared else None
    name = os.path.basename(os.path.normpath(root)) or root
    chip = name if len(name) <= CHIP_MAX else name[:CHIP_MAX - 1] + "…"
    spoken, parts = a.accessible, a.parts
    if folder:
        head = a.title + " · "
        spoken = f"{head}{folder} · {spoken[len(head):]}" if spoken.startswith(head) else f"{spoken} · {folder}"
        parts = ((folder, "dim"),) + tuple(parts)
    ours = a._replace(chip=chip, source="disk", folder=folder, parts=parts,   # a folder's chip in the disk's ink
                      accessible=f"{spoken} · {STRINGS['arr_from'].format(name=name)}")
    named[a.key] = (a, where, shared, ours)
    return ours


def _name_arrivals(cache, rows, where):
    """A4B-8 (was the shell's `_named_arrivals`, on the window's thread: ~15 ms per new view at 20,000): each arrival
    from a source folder names its folder on its chip (`where`: {first item id: the looks' answer}); a row whose title
    another row shares names its own folder first on its line. Here, on the reader's thread; a row named as last time
    is the same object (S19)."""
    if not where:
        return rows
    named = cache.sections.setdefault("arrivals_named", {}) if cache is not None else {}
    titles = [a.title for a in rows]
    counts = Counter(titles)
    twice = {t for t, k in counts.items() if k > 1} if len(counts) < len(titles) else ()
    out = tuple(_named_arrival(a, where.get(a.item_ids[0]) if a.item_ids else None, a.title in twice, named)
                for a in rows)
    if len(named) > 2 * len(out) + 64:                  # rows gone long ago let go
        keys = {a.key for a in out}
        for k in [k for k in named if k not in keys]:
            del named[k]
    return out


def _arrival_group(kind, label, rows):
    return ArrivalGroup(kind, label, rows, tuple(a.key for a in rows))


def _arrivals(cache, tier_rows, works, cards, estimates, guessed, changed, changed_works, folders=None,
              said_subs=None):
    """The tray's rows and groups (RUNBOOK §1 *The tray*): one per piece, newest first by `added_at` (a piece by its
    newest file; equal stamps keep the store's order), *New* then *Already watched*. With the reader's cache an
    unchanged tier gives back last build's objects (`_kept`), and a piece whose items, work, cards, estimates and guess
    are the same gives back its row — the window repaints only the rows that moved (S19). `folders`: (version,
    {first item id: the looks' answer}) — each row named with its folder here (`_name_arrivals`, A4B-8)."""
    ps = pieces(tier_rows)
    estimates = estimates or {}
    folders_version, where = folders if folders else (0, None)

    def sig(p):
        work = works.get(p[0].get("work_id"))
        guess = guessed.of(work) if work and work.get("media_type") is None else None
        return (tuple(cards.get(it["id"], 0) for it in p), tuple(estimates.get(it["id"]) for it in p), guess)
    sigs = tuple(sig(p) for p in ps)
    more = (sigs, folders_version)
    kept = _kept(cache, "arrivals", tier_rows, changed, changed_works, more)
    if kept is not None:
        return kept[0], kept[1]
    hit = cache.sections.get("arrivals") if cache is not None else None
    before = hit[4][2] if hit is not None else {}
    entries, made = {}, []
    for p, s in zip(ps, sigs):
        first = p[0]
        work = works.get(first.get("work_id"))
        # A4 (Mattias #7) / A4A-5: a piece in two runs of the tier (another title came in between its files) is two
        # rows, each keyed by its own smallest file id — never one key for both, and never a key that moves to the
        # next run when one is placed (a pick, a row's widgets follow their own run)
        key = f"p{first['piece_id']}.i{min(it['id'] for it in p)}" if first.get("piece_id") is not None else \
            f"i{first['id']}"
        old = before.get(key)
        if old is not None and old[1] is work and old[2] == s and len(old[0]) == len(p) and \
                all(a is b for a, b in zip(old[0], p)):
            row = old[3]
        else:
            row = _arrival(p, works, cards, estimates, guessed, said_subs)
            if row.key != key:
                row = row._replace(key=key)
        entries[key] = (tuple(p), work, s, row)
        made.append(row)
    made.sort(key=lambda a: a.added_at or "", reverse=True)          # stable: equal stamps keep the store's order
    rows = tuple(a for a in made if a.group == "new") + tuple(a for a in made if a.group == "watched")
    rows = _name_arrivals(cache, rows, where)
    if hit is not None and len(hit[4][0]) == len(rows) and all(a is b for a, b in zip(hit[4][0], rows)):
        rows, groups = hit[4][0], hit[4][1]                         # nothing moved: the same objects
    else:
        groups = tuple(_arrival_group(kind, STRINGS[label], tuple(a for a in rows if a.group == kind))
                       for kind, label in (("new", "arr_new"), ("watched", "arr_watched"))
                       if any(a.group == kind for a in rows))
    _keep(cache, "arrivals", tier_rows, {r.get("work_id") for r in tier_rows}, more, (rows, groups, entries))
    return rows, groups


# --- W3.2 Q2: Goal's sheet ----------------------------------------------------------------------------------------- #
def _goal_group(key, ps, works, guessed, meta):
    """A group in Goal (LM11b G1, IK-7): a tile of its own, named and counted as its row is (`_group`), its cover its
    first episode's show's — never folded into that show's tile. `ps`: every run of the group, in Goal's order (another
    title may stand between them, H-B3) — its files one piece: one GoalPiece, brought up whole."""
    piece = [it for p in ps for it in p]
    first = piece[0]
    work = works.get(first.get("work_id")) or {}
    shows, kinds, names, title, line = _group(meta, piece, works, guessed)
    ids = tuple(it["id"] for it in piece)
    return GoalWork(key=key, work_id=first.get("work_id"), title=title, cover_title=names[_show_key(first)],
                    media=kinds[_show_key(first)], source=source_of(first, work) or "disk", n_files=len(piece),
                    line=line, pieces=(GoalPiece(item_ids=ids, line=line, piece_id=first.get("piece_id")),), item_ids=ids,
                    folder=(first.get("rel_path") or "").rpartition("/")[0],
                    tip=STRINGS["goal_tile_tip"].format(title=title, line=line, first=title),
                    accessible=STRINGS["acc_goal_tile"].format(title=title, line=line), cover=cover_of(work),
                    group=True)


def _goal_work(key, ps, works, guessed):
    """One tile: a title's pieces in Goal (in Goal's order), titled as Current's rows are, *N episodes / videos /
    parts* over all its files, each piece's range (*Ep 1–12*)."""
    first = ps[0][0]
    work = works.get(first.get("work_id")) or {}
    media = work.get("media_type")
    if media is None and work and guessed is not None:
        media = guessed.of(work)
    if media is None and first.get("source_type") in ("youtube", "bilibili"):
        media = "youtube"
    files = [it for p in ps for it in p]
    name = first.get("title") or (first.get("rel_path") or "").rsplit("/", 1)[-1]
    title = (work.get("title") or work.get("youtube_channel")) if media == "youtube" else None
    title = title or work.get("title") or first.get("parent_folder") or stem(name)
    unit = _arrival_unit(media)
    one, many = STRINGS["arr_units"][unit]
    line = STRINGS["goal_count"].format(n=thousands(len(files)), units=one if len(files) == 1 else many)
    pieces_ = []
    for p in ps:
        nums = [] if media == "youtube" else \
            [episode_number(it.get("title") or (it.get("rel_path") or "").rsplit("/", 1)[-1]) for it in p]
        heard = [heard_item(it) for it in p]                 # L6.3 (H-6): an audiobook's waiting item numbers no part
        text = [n for n, h in zip(nums, heard) if not h]
        low = min(text) if text and None not in text else None                       # L6.3: every file numbered
        nums = [n for n in nums if n is not None]
        pieces_.append(GoalPiece(item_ids=tuple(it["id"] for it in p), line=range_text(media, nums, len(p)),
                                 piece_id=p[0].get("piece_id"), first=low, heard=all(heard)))
    return GoalWork(key=key, work_id=first.get("work_id"), title=title, cover_title=work.get("title") or title,
                    media=media, source=source_of(first, work) or "disk", n_files=len(files), line=line,
                    pieces=tuple(pieces_), item_ids=tuple(it["id"] for it in files),
                    folder=(first.get("rel_path") or "").rpartition("/")[0],
                    tip=STRINGS["goal_tile_tip"].format(title=title, line=line, first=pieces_[0].line),
                    accessible=STRINGS["acc_goal_tile"].format(title=title, line=line),
                    cover=cover_of(work),           # --- W3.2 L3
                    audio=audio_tip(files))         # Kantan-T: the 🎧, as its row in Current


def goal_tiles(goal_items, works, guessed=None, before=None, metas=None):
    """Goal's tiles (`Goal.works`), in Goal's order: its pieces grouped by title (a piece with no title: by itself; a
    group, LM11b G1: by itself, `metas` the feed's pieces). `before`: the last build's {key: (items, work, guess,
    tile)} — a title whose items and work are the same objects and whose guess is equal gives back its tile (S19).
    -> (tiles, entries)."""
    groups, order, group_meta = {}, [], {}
    groups_metas = {p["id"] for p in metas.values() if p.get("kind") == "group"} if metas else ()
    pause = window_idle.pause                       # Up next 3: a young window stretch waited out between pieces
    for p in pieces(goal_items):
        pause()
        first = p[0]
        # its runs read together below (`_is_group`, H-B3 / H-B4); a4: the feed's group pieces looked up once
        meta = _group_meta(metas, p) if first.get("piece_id") in groups_metas else None
        key = f"p{first['piece_id']}" if meta is not None else \
            f"w{first['work_id']}" if first.get("work_id") is not None else \
            f"p{first['piece_id']}" if first.get("piece_id") is not None else f"i{first['id']}"
        if meta is not None:
            group_meta[key] = meta
        held = groups.get(key)
        if held is None:
            groups[key] = [p]
            order.append(key)
        else:
            held.append(p)
    before = before or {}
    entries, tiles = {}, []
    is_ = operator.is_
    for key in order:
        pause()
        ps = groups[key]
        items = tuple(chain.from_iterable(ps)) if len(ps) > 1 else tuple(ps[0])
        meta = group_meta.get(key)
        if meta is not None and not _is_group(meta, items):
            meta = None                              # one show (H-B4): that show's run tile, as its row reads
        if meta is None:
            work = works.get(ps[0][0].get("work_id"))
            guess = guessed.of(work) if guessed is not None and work and work.get("media_type") is None else None
        else:                                        # a group: its meta and every show's work, as its row (G1)
            group_works = tuple(works.get(w) for w in dict.fromkeys(it.get("work_id") for it in items))
            work, guess = (meta,) + group_works, tuple(_guess(guessed, w) for w in group_works)
        old = before.get(key)
        if old is not None and _same(old[1], work) and old[2] == guess and len(old[0]) == len(items) and \
                all(map(is_, old[0], items)):        # (a4: C's walk, not a generator's: ~16,000 items a Goal move)
            tile = old[3]
        else:
            tile = _goal_work(key, ps, works, guessed) if meta is None else _goal_group(key, ps, works, guessed, meta)
        entries[key] = (items, work, guess, tile)
        tiles.append(tile)
    return tuple(tiles), entries
# --- end W3.2 Q2


def build(items, works, options, numbers=None, cards=None, mining=(), language="ja", mode="store", reason=None,
          loading=False, busy=False, cache=None, tiers=None, changed=None, changed_works=None, numbers_changed=None,
          estimates=None, connect=None, pieces=None, playable=None, folders=None, elsewhere=None, pn=None,
          fin_figures=None):
    """The window's view of the library (see the module's doc). `items` / `works`: {id: feed row}; `options`: the
    feed's {soon_line, mine_line, arrivals_on}; `numbers`: (version, {item_id: (known, counted, n_new)}) or the dict;
    `cards`: {item_id: count}; `mining`: item ids being mined now; `changed`: with `cache`, the item ids changed or gone
    since the cache's last build (None: unknown, every item looked at); `changed_works`: the same for works;
    `numbers_changed`: with `cache`, the item ids whose numbers changed since the version it last built with (None:
    unknown — on a new version every row is built again); `estimates`: {item_id: *N new* at the top} for New arrivals'
    files, as the arrivals worker answers (W3.2 S1: a missing one leaves its row's number None); `connect`: Connect's
    feed (`app/connect/feed.Feed`, P4.1 L2 row 4.1.10) — its items' statuses on the rows and episodes (`_connected`)
    and its mining set beside `mining`; None: as without Connect; a Feed that is off (or not looked yet: `feed.NOT_LOOKED`)
    — no Connect statuses, and no top line or *Waiting* (row 13: nothing mines by itself); `pieces`: the feed's
    {piece_id: {id, title, kind}} (LM11b G1) — a Current piece of kind 'group' is a group's row (`_row`); `playable`:
    ▶'s answers ({item_id: found}, `play.Looks`, row 55) — Current's ▶ only where found; None: no looker, as before;
    `folders`: (version, {item_id: where its original sits}) for New arrivals' first files, the looks' answers (A4B-8:
    each row names its folder, built here); `elsewhere`: the ✓ chip's answers (`card_chip.Chips`, Michi-CK2:
    {item_id or a row's item ids: how many of its words have a card not made from it}), None: each ✓ its own cards, as
    before; `pn` (PRESTUDY-NEW): {item_id: words waiting for a look} of the pre-studied files (Current and Soon; never
    Finished: watched), None: no lit core; `fin_figures` (FRICTION-WINDOW L1): (version, {item id: (known, counted)}) — the
    figures a Finished row's % reads where the plan holds none (`finished_figure`), None: the plan's alone."""
    numbers_version = None
    if isinstance(numbers, tuple):
        numbers_version, numbers = numbers
    numbers = numbers or {}
    cache_version = numbers_version if numbers_version is not None else id(numbers)
    cards = cards or {}
    mining = set(mining or ())
    # --- P4.1 L2: Connect's feed (row 4.1.10): its items by id; off or none → None (no Connect statuses on the rows;
    # an off Feed also takes the top line and *Waiting* away: row 13, below)
    feed_items = connect.items if connect is not None and connect.on else None
    if feed_items is not None:
        mining |= set(connect.mining)
    # row 13 (laptop fixes): a Feed that is off (Connect's switch, D29's automation, or no look yet: B2-8) — nothing
    # mines by itself, so no top line and no *Waiting* on the rows (no Feed at all, as before: the line and statuses)
    off = connect is not None and not connect.on
    # --- end P4.1 L2
    options = options or {}
    line_n = options.get("mine_line")
    line_n = 20 if line_n is None else int(line_n)
    tiers = tiers if tiers is not None else _by_tier(items)
    current = tiers["now"] + tiers["soon"]
    keep = keep_watched(options)                                  # W-1
    side = side_by_side(options)                                  # Kyou-A
    from app.library_store import side_cards as read_cards
    counted = read_cards(options.get("side_cards"))               # Kyou-C: Junban's last count (who takes turns)
    soon_n = soon_count(options)                                  # Kyou-D: only titles above it step in
    seasons = None
    if side:
        from app.library_store import season_works
        seasons = season_works((w, (works.get(w) or {}).get("folder_key")) for w in works)   # Kyou-D
    turning = side_rows(current, seasons) if side and not off else None
    turned = side_order(turning, keep, counted, n=line_n, line=soon_n) if turning is not None else None
    on_ids = side_on(turning if turning is not None else side_rows(current, seasons), keep, counted, soon_n)         if side else ()                                           # Kyou-D: the pills, Connect on or off
    # row 13: Connect off → nothing in the top
    top_ids = [] if off else turned if turned is not None else _mine_ids(current, line_n, keep)
    # every item above the line's place (missing ones included) is "in the top": the line falls after the n-th available
    in_top = set()
    if turned is not None:              # Kyou-A: the second title's first files are in the top too (`_side_in_top`)
        in_top = _side_in_top(turning, top_ids)
    elif top_ids:
        last = top_ids[-1]
        for r in current:
            in_top.add(r["id"])
            if r["id"] == last:
                break
    if feed_items is not None and line_n and "mine_unread" in options:   # Michi-EO (Q-EO2): the top files nothing
        # will mine by itself — read only from a store that says what Connect hasn't read (else as before)
        feed_items = _by_you(feed_items, top_ids, items, frozenset(options.get("mine_unread") or ()),
                             getattr(cache, "by_you", None) if cache is not None else None)
    if cache is not None:
        cache.begin(cache_version, cards, mining, in_top, line_n, numbers_changed, feed_items,
                    getattr(connect, "miner", None))
    said_subs = no_subs.Answers()                       # SUBS-CARD-ONE: read once, after the feed, for all the rows
    if cache is not None:
        cache.note_changed(changed)
        cache.answered(said_subs.state)
    guessed = _Guesses(items, cache)
    rows = []
    now_pieces, soon_pieces = _pieces(tiers["now"]), _pieces(tiers["soon"])
    soon_from = soon_piece = None
    # LM11b G1: a group the line runs through is one piece in both tiers (Kura's LM11: one row, its key once) — at a
    # show inside it too; a group never takes a run or another group beside it, nor a run a group (the store's
    # `_fix_pieces`): the Soon line stays between them
    straddle = False
    if now_pieces and soon_pieces:
        a, b = now_pieces[-1], soon_pieces[0]
        if _group_meta(pieces, a) is not None or _group_meta(pieces, b) is not None:
            straddle = a[0].get("piece_id") == b[0].get("piece_id")
        else:
            straddle = _same_show(a[-1], b[0])
    if straddle:
        # P-LF-16: the Soon line falls inside this show — one row above the line, the line after it (tiers unchanged)
        soon_from, soon_piece = len(now_pieces[-1]), soon_pieces[0][0].get("piece_id")
        now_pieces[-1] = now_pieces[-1] + soon_pieces.pop(0)
    pause = window_idle.pause                       # Up next 3: a young window stretch waited out between rows
    for tier, tier_pieces in (("now", now_pieces), ("soon", soon_pieces)):
        for n, piece in enumerate(tier_pieces):
            pause()
            cut = soon_from if tier == "now" and n == len(tier_pieces) - 1 else None
            rows.append(_cached_row(cache, len(rows) + 1, tier, piece, works, numbers, cards, mining, in_top,
                                    None if off else line_n, False, guessed, hero=not rows, connect=feed_items,
                                    soon_from=cut, soon_piece=soon_piece if cut is not None else None,
                                    meta=_group_of(pieces, piece), playable=playable, keep=keep, elsewhere=elsewhere,
                                    pn=pn, said_subs=said_subs))
    worst = worst_needs(rows[1:])
    if cache is not None:
        if worst == cache.worst:
            worst = cache.worst                         # the same object while equal: the window works nothing out
        cache.worst = worst
    lines = []
    if len(top_ids) >= line_n and line_n > 0:
        last = top_ids[-1]
        if turned is not None:          # Kyou-A: after the lowest row the turns mine in (the second title's, often)
            place = {r["id"]: k for k, r in enumerate(current)}
            last = max(top_ids, key=place.__getitem__)
        at = next(i for i, row in enumerate(rows) if any(e.id == last for e in row.episodes))
        row = rows[at]
        k = next(j for j, e in enumerate(row.episodes) if e.id == last) + 1
        if k < len(row.episodes):                       # the line runs through this row: only its first k mine
            tip = STRINGS["top_tip_split"].format(n=line_n, title=row.title, k=k, m=len(row.episodes))
            lines.append(Line("top", at, tip, k))
        else:
            lines.append(Line("top", at, STRINGS["top_tip"].format(n=line_n), None))
    if side or any(getattr(r, "side_with", None) for r in rows):     # Kyou-D: the pills (none while off)
        rows = with_side(rows, on_ids if side else ())
    soon_at = soon_line_after(rows)
    if soon_at is not None:
        k = options.get("soon_line")
        tip = STRINGS["soon_tip"].format(n=k) if k else STRINGS["soon_tip_nocount"]
        lines.append(Line("soon", soon_at, tip, None))
    # Goal: titles are works, files all their items
    goal_items = tiers["goal"]
    # --- W3.2 Q2: the tiles read every Goal title (not only the strip's nine) and an untyped title's guess
    g_hit = cache.sections.get("goal") if cache is not None else None
    g_more = tuple((w, guessed.of(works[w])) for w in g_hit[4][2]) if g_hit is not None and \
        all(w in works for w in g_hit[4][2]) else (object(),) if g_hit is not None else ()
    # --- end W3.2 Q2
    kept = _kept(cache, "goal", goal_items, changed, changed_works, g_more)
    if kept is not None:
        goal, n_goal_works = kept[0], kept[1]
    else:
        goal_works = list(dict.fromkeys(r.get("work_id") for r in goal_items))   # in order, one pass (a list's `in`
        # was quadratic: ~90 ms a build at 20,000 files, bench 7)
        # --- W3.2 Q2: the tiles (a title unchanged gives back its tile), every title watched, an untyped one's guess
        tiles, g_entries = goal_tiles(goal_items, works, guessed, g_hit[4][3] if g_hit is not None else None,
                                      pieces)                                        # LM11b G1: a group's tile
        heads = [t.work_id for t in tiles]          # a title is a tile, by its key (H-B2: an untitled piece its own,
        #                                             a group one): its first file's work for the strip's covers
        covers = tuple((works.get(w) or {}).get("title") or "" for w in heads[:9])
        if goal_items:
            g_line = STRINGS["goal_one"].format(files=thousands(len(goal_items))) if len(heads) == 1 else \
                STRINGS["goal_line"].format(titles=len(heads), files=thousands(len(goal_items)))
        else:
            g_line = STRINGS["goal_empty"]
        old_goal = g_hit[4][0] if g_hit is not None else None
        if old_goal is not None and len(old_goal.works) == len(tiles) and \
                all(a is b for a, b in zip(old_goal.works, tiles)):
            tiles = old_goal.works                       # every tile the same: the same tuple
        goal = Goal(titles=len(heads), files=len(goal_items), covers=covers, line=g_line, tip=STRINGS["goal_tip"],
                    works=tiles,
                    cover_refs=tuple(cover_of(works.get(w)) for w in heads[:9]))             # W3.2 Q6
        n_goal_works = len(heads)
        g_untyped = tuple(w for w in goal_works if w in works and works[w].get("media_type") is None)
        _keep(cache, "goal", goal_items, goal_works, tuple((w, guessed.of(works[w])) for w in g_untyped),
              (goal, n_goal_works, g_untyped, g_entries))
        # --- end W3.2 Q2
    # Finished: newest first, by month; no date last (*Earlier*). Its rows read the cards, the mining set, the line and
    # the numbers (`same_global`, the cache's version) and an untyped title's guess (from all its files, any tier)
    fin_items = tiers["graduated"]
    hit = cache.sections.get("finished") if cache is not None else None
    guesses = tuple((w, guessed.of(works[w])) for w in hit[4][2]) if hit is not None and guessed is not None and \
        all(w in works for w in hit[4][2]) else None
    fin_away = _finished_elsewhere(elsewhere, fin_items)            # Michi-CK2: its ✓ answers, as they read
    fin_version, fin_kept = fin_figures if fin_figures is not None else (None, None)     # FRICTION-WINDOW L1
    fin_numbers = FinishedNumbers(numbers, fin_kept, fin_version) if fin_kept else numbers
    kept = _kept(cache, "finished", fin_items, changed, changed_works,
                 (cache.version, guesses, fin_away, fin_version) if cache is not None and cache.same_global
                 else (object(),))
    if kept is not None:
        finished, n_fin, _untyped, rows_kept = kept
        cache._next.update(rows_kept)                # its rows stay in the row cache for the next time it's built
    else:
        fin_pieces = _pieces(fin_items)
        before = set(cache._next) if cache is not None else None
        fin_rows = []
        for p in fin_pieces:
            pause()                                 # (Up next 3: as Current's rows)
            fin_rows.append(_fin_waiting(_cached_row(cache, 0, "graduated", p, works, fin_numbers, cards, mining, (),
                                                     line_n, True, guessed, False, feed_items, elsewhere=elsewhere,
                                                     said_subs=said_subs)))
        stamp_of = {}
        for p in fin_pieces:
            key = f"p{p[0]['piece_id']}" if p[0].get("piece_id") is not None else f"i{p[0]['id']}"
            stamp_of[key] = max((it.get("graduated_at") or "" for it in p), default="")
        fin_rows.sort(key=lambda r: stamp_of.get(r.key, ""), reverse=True)
        months, by_label = [], {}
        for r in fin_rows:
            label = month_label(stamp_of.get(r.key))
            if label not in by_label:
                by_label[label] = []
                months.append(label)
            by_label[label].append(r)
        if STRINGS["earlier"] in months:                 # *Earlier* always last
            months.remove(STRINGS["earlier"])
            months.append(STRINGS["earlier"])
        finished = tuple(Month(m, tuple(by_label[m])) for m in months)
        n_fin = len(fin_rows)
        if cache is not None:
            fin_works = {r.get("work_id") for r in fin_items}
            untyped = tuple(w for w in fin_works if w in works and works[w].get("media_type") is None)
            rows_kept = {k: v for k, v in cache._next.items() if k not in before}
            more = (cache.version, tuple((w, guessed.of(works[w])) for w in untyped), fin_away, fin_version) \
                if cache.same_global else (object(),)
            _keep(cache, "finished", fin_items, fin_works, more, (finished, n_fin, untyped, rows_kept))
    # Needs you: each show whose unmined files in the top wait on a missing file
    needs = []
    by_work, order = {}, []
    for row in rows:
        waiting = [e for e in row.episodes if e.missing and not e.removed and e.in_top and not e.deleted]
        if not waiting:
            continue
        key = row.work_id if row.work_id is not None else row.key
        if key not in by_work:
            by_work[key] = (row, [])
            order.append(key)
        by_work[key][1].extend(waiting)
    for key in order:
        row, waiting = by_work[key]
        word = MEDIA_WORD.get(row.media, "video")
        unit = STRINGS["unit_eps"] if row.media in EPISODIC else STRINGS["unit_files"] \
            if row.media == "youtube" else STRINGS["unit_parts"]
        if len(waiting) == 1:
            title = STRINGS["need_title_one"].format(title=row.title, ep=waiting[0].label, word=word)
            line = STRINGS["need_line_one"].format(line=line_n, word=word)
        else:
            title = STRINGS["need_title_n"].format(title=row.title, n=len(waiting), unit=unit, word=word)
            line = STRINGS["need_line_n"].format(line=line_n, word=word)
        needs.append(Need(key=row.key, work_id=row.work_id, title=title, line=line,
                          episodes=tuple((e.label, STRINGS["need_ep"].format(word=word)) for e in waiting),
                          cover_title=row.cover_title, cover=row.cover))                   # W3.2 Q6
    arrivals = tiers["arrivals"]
    arrival_rows, arrival_groups = _arrivals(cache, arrivals, works, cards, estimates, guessed, changed, changed_works,
                                             folders, said_subs)
    if cache is not None:
        cache.end()
    counts = Counts(current_rows=len(rows), current_files=len(current), goal_titles=n_goal_works,
                    goal_files=len(goal_items), finished=n_fin,
                    arrivals=len(arrival_rows), arrival_files=len(arrivals))
    lang = LANGUAGE_NAMES.get(language, "")
    if rows:
        subline = STRINGS["subline"].format(lang=lang, rows=counts.current_rows, files=counts.current_files)
    elif not items:
        subline = STRINGS["subline_unread" if mode == "read-only" else "subline_empty"].format(lang=lang)
    else:
        subline = STRINGS["subline"].format(lang=lang, rows=0, files=0)
    if mode == "json":                              # the mode's bar first: a library that can't be used says so
        state = "getting-ready"
    elif mode == "read-only":
        state = "read-only"
    elif loading:
        state = "loading"
    else:
        state = "full" if rows else "empty"
    badges = {"needs": len(needs), "arrivals": counts.arrival_files, "finished": counts.finished}
    return View(language=language, mode=mode, reason=reason, state=state, busy=busy, loading=loading, cached=False,
                rows=tuple(rows), lines=tuple(lines), goal=goal, finished=finished, needs=tuple(needs), counts=counts,
                subline=subline, badges=badges, worst=worst, arrivals=arrival_rows, arrival_groups=arrival_groups,
                connect=connect,                    # --- P4.1 L2
                keep_watched=keep,                  # --- W-1
                mine_line=None if off else line_n,  # --- 3.0.1 item 12
                side_by_side=side,                  # --- Kyou-A
                side_cards=counted,                 # --- Kyou-C
                side_line=soon_n, side_seasons=seasons, side_on=on_ids)   # --- Kyou-D


# --- the first screen's cache (02 §2.1) ---------------------------------------------------------------------- #
def to_cache(view, rows=CACHE_ROWS):
    """The first `rows` rows of Current, the lines among them, the counts, the subline and the Goal strip: what the
    first frame shows before the store is read. Its rows, lines and counts stay the namedtuples they are: `json.dumps`
    (the C encoder) writes a tuple as an array, the text a copy into plain lists wrote (KEYMOVE-L2: that copy was a
    Python call per row, episode and status, ~99,000 for 40 rows at 20,000 files, in front of a key move's view)."""
    kept = view.rows[:rows]
    return {"rows": [r._replace(string=None) for r in kept],             # planned again as it's read (`_row_from`)
            "lines": [ln for ln in view.lines if ln.after < len(kept)],
            "goal": view.goal[:5], "counts": view.counts, "subline": view.subline,   # (W3.2 Q2: no tiles)
            "badges": dict(view.badges), "keep_watched": bool(view.keep_watched)}                # W-1


def _cached_left(status, elsewhere):
    """(status, elsewhere) as the first frame shows them (CARD-LEFT, the lead's call on P3): a ✓ is painted from the
    cache only when its answer is the (left, done) pair only this version writes, or none yet (its own cards, the
    same in both versions). A cache from before held the old total there (every word with a card, a bare number): no
    ✓ until the count lands, never that total as cards left."""
    st = Status(*status[:4]) if status else None                  # R47: never a cached Stop
    if elsewhere is None:
        return st, None
    if isinstance(elsewhere, list) and len(elsewhere) == 2:       # (JSON wrote the pair as a list)
        return st, tuple(elsewhere)
    return (None if st is not None and st.kind == "in_anki" else st), None


def _episode_from(ep):
    st, away = _cached_left(ep.status, ep.elsewhere)
    return ep._replace(status=st, elsewhere=away, mark=Mark(*ep.mark) if ep.mark else None,
                       show_key=tuple(ep.show_key) if ep.show_key else None,      # (JSON wrote it as a list)
                       ask=tuple(ep.ask) if ep.ask else None,                     # row 55 (the same)
                       ks=tuple(ep.ks) if isinstance(ep.ks, list) and len(ep.ks) == 3 else None)  # COMPREHENSION-1


def _row_from(data):
    r = Row(*data)
    if not isinstance(r.n_top, int) or isinstance(r.n_top, bool):   # 3.0.1 item 12: an older cache's `string` lands
        r = r._replace(n_top=None)                                  # there — its count unknown
    st, away = _cached_left(r.status, r.elsewhere)
    mk = Mark(*r.mark) if r.mark else None
    eps = tuple(_episode_from(Episode(*e)) for e in r.episodes)
    chips = tuple(Chip(*c) for c in r.chips)
    r = r._replace(ks=tuple(r.ks) if isinstance(r.ks, list) and len(r.ks) == 3 else None)   # COMPREHENSION-1 (JSON)
    r = r._replace(status=st, elsewhere=away, mark=mk, episodes=eps, chips=chips,
                   new_faded=bool(r.new_faded),                    # U-1 (U-A4): a cache from before held None there
                   cover=CoverRef(*r.cover) if r.cover else None,                  # W3.2 Q6
                   works=tuple(r.works or ()),                                     # LM11b G1
                   prestudied=tuple(r.prestudied or ()),                           # J-STONES (JSON: a list)
                   seen=bool(r.seen))                                              # SPOILER-SAFE (a cache from before)
    plan = stone_plan.plan(r.episodes, r.next_index, r.media, r.key, r.source == "hato")     # planned again, not kept
    return r._replace(string=(plan, max(stone_plan.tightest(plan), stone_plan.ahead(plan))))


def from_cache(data, language="ja"):
    """A `View` of the cached first screen (state *loading*, `cached` True), or None when the data isn't ours."""
    try:
        rows = tuple(_row_from(r) for r in data["rows"])
        return View(language=language, mode="store", reason=None, state="loading", busy=False, loading=True,
                    cached=True, rows=rows, lines=tuple(Line(*ln) for ln in data["lines"]), goal=Goal(*data["goal"]),
                    finished=(), needs=(), counts=Counts(*data["counts"]), subline=data["subline"],
                    badges=dict(data.get("badges") or {}), worst=worst_needs(rows[1:]),
                    keep_watched=bool(data.get("keep_watched")))           # W-1: absent (an older cache): off
    except (KeyError, TypeError, ValueError):
        return None
