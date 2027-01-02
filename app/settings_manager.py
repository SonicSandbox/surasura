import json
import os
import shutil
import copy
import importlib
import threading
import time
from collections.abc import Mapping
from typing import Any, Callable, Dict, Optional
from app import locks, plan_rules
from app.path_utils import READ_WAITS, get_settings_path, read_text

# *Length* (logic.context min_chars / preferred_max_chars, the length a learner likes best: the sentence choice's zone,
# its spec § 4.6): its default's one home — every reader's fall-back asks `sentence_length_default()`. 14–30 (Medium,
# the Settings revamp S7) once the sentence table is on (plan_rules.SENTENCE_TABLE >= 1); 10–50 before. A saved file
# may still hold an earlier default unchosen (`OLD_SENTENCE_LENGTHS`: 10–50, and 14–25 until S7): `load_settings`
# reads it as today's; a learner's own pick carries `sentence_length_chosen`.
OLD_SENTENCE_LENGTH = (10, 50)
OLD_SENTENCE_LENGTHS = (OLD_SENTENCE_LENGTH, (14, 25))
SENTENCE_LENGTH = (14, 30)
SENTENCE_LENGTH_CHOSEN = "sentence_length_chosen"


def sentence_length_default():
    """*Length*'s default, (min_chars, preferred_max_chars), at this process's level of the sentence table."""
    return SENTENCE_LENGTH if plan_rules.SENTENCE_TABLE >= 1 else OLD_SENTENCE_LENGTH


# --- SETTINGS TEMPLATE (DEFAULTS) ---
DEFAULT_SETTINGS = {
    "exclude_single": True,
    "open_app_mode": False,
    "theme": "Dark Flow",
    "strategy": "freq",
    # *Choose words by*, one language's own (WHITELIST Q7: "language bound"): {lang: "freq" | "coverage" | "list"}; a
    # language not named reads `strategy` above, which stays every language's default and the only value an older
    # build reads — "list" is never written there. Read through `picks()`. Never in a signature (the args carry it).
    "strategy_by_language": {},
    # Retired (COVERAGE-SENT, 3.0.27): Coverage %'s old target, a share of the WORDS — never written by this build, kept
    # for an older build (the only target it reads) and read once, by the move (`coverage_target`, analyzer's
    # `coverage_move`)
    "target_coverage": 90,
    "target_coverage_by_language": {},
    # Coverage %'s target since 3.0.27 (COVERAGE-SENT, Sonic 12-09): the share of SENTENCES with no new word, 1-100,
    # one language's own ({lang: n}), else `sentence_target` (every language's until it has its own). Read through
    # `sentence_target()`. Never in a signature (the args carry it).
    "sentence_target": 80,
    "sentence_target_by_language": {},
    # State: each language's word target moved over ({lang: [words %, sentences %]}), written once by the move's run
    # (analyzer's `save_coverage_move`): never moved again, and the window's one-time note
    "coverage_moved": {},
    # State: the words made whole that a learner knew by their pieces, marked known once ({lang: [words]};
    # `services.new_words`), and the window's one-time note
    "whole_words_known": {},
    "split_length": 3000,
    # how an EPUB is cut into parts when it is added: "chapters" (its TOC's, else its heading lines') or "even"
    "split_books_by": "chapters",
    # Which score each episode shows (Settings → Content, *Each episode's score*; COMPREHENSION-1, Sonic 12-04): "words"
    # (Known words, the share of its words known) or "sentences" (Known sentences); the other is on the hover. Both are
    # always counted: the window and the journey repaint, never a Generate or a redraw
    "known_score": "words",
    # What ▶ opens a video or an EPUB with (Settings → Content, *Videos open in* / *Books open in*; Sonic 2026-11-05,
    # the mock's rows): "default" — the program Windows opens it with — or "program", the one chosen there
    # (`open_video_program` / `open_book_program`: its path, kept when "default" is picked again). YouTube always opens
    # on YouTube; a book with no EPUB opens in the default program. Read by `app/services/play.program_for` (▶'s open,
    # `screens.Page._play`). Never in a signature.
    "open_video": "default",
    "open_video_program": "",
    "open_book": "default",
    "open_book_program": "",
    # When you finish something (Settings → Content; the mock's *When something is finished*, N7): "keep" — its cards
    # stay, the toast's one button *⏸ Leave its cards out* (FRICTION-WINDOW L5, 54 b: *Ask each time* and *Keep*
    # retired) — or "out" (the toast says so, its Undo takes both back). Read by `finish_cards()`. Never in a signature.
    "finish_cards": "keep",
    "target_language": "ja",
    # Chinese only: read the whole library as "s" (Simplified) or "t" (Traditional); "asis" leaves
    # every file's script as written. Files are never converted on disk (app/zh_script.py).
    "zh_script": "asis",
    "telemetry_enabled": True,
    "words_per_day": 5,
    "show_words_per_day": True,
    "onboarding_completed": False,
    "open_count": 0,
    "only_i_plus_one": False,      # retired (SETTINGS-PASS, 3.0.22): read as off — no run reads it (`run_args`)
    "ensure_audio_example": False,
    "add_graduated_words": True,
    "update_check_enabled": True,  # ask GitHub at start whether a new version is out (off: no request at all)
    "auto_update_enabled": True,   # one-click in-place updates for minor releases
    "update_test_versions": False,  # 🧪 Test versions: pre-releases offered too (BETA-CHANNEL; read with the check on)
    "skipped_version": "",          # a version the user skipped — never offered again
    # Per-sentence source badge in the report: "off" | "icon" | "filename" | "full".
    # Presentation only — it never changes the analysis, just how each example sentence is labelled.
    "source_display": "off",
    # Word lookup button (⌕) on each report card. Presentation only — both re-render, neither
    # re-analyzes (see analyzer.compute_render_signature).
    "word_search_enabled": True,
    "word_search_category": "all",   # all | anime | liveaction | youtube
    # The journey's line player (▶ after a sentence plays that line's own audio). PROVISIONAL: this default and the
    # Settings row's words (`settings_strings.ROWS["line_player"]`) are the two places to change. Off, the journey's
    # draw does none of its work. Presentation only: re-renders, never re-analyses (compute_render_signature).
    "line_player": True,
    # Sentence dictionary export (app/sentence_corpus.py): show a short file name under each
    # sentence. Off keeps the Yomitan popup clean — the file is still in each sentence's hover.
    # Export-only: never in the run signature (analyzer._NON_ANALYSIS_SETTINGS).
    "sentence_dictionary_source": False,
    # The token store's tokenizing pool (token_index.pool_size): None = sized from the CPU count and memory, 0 = one
    # process, N = N worker processes. Speed only: every file's tokens are the same either way (W1.3). Never in the run
    # signature (analyzer._NON_ANALYSIS_SETTINGS).
    "index_pool_workers": None,
    # K5 C4 (alpha 4), Settings' *Use every core*: the indexer's and a library look's pools take every logical CPU instead
    # of half (`token_index.every_core`). Speed only; never in the run signature (analyzer._NON_ANALYSIS_SETTINGS).
    "use_every_core": False,
    # The 3.0 window's look (Settings > App; W2.1, the window's spec 02 §2.1): its theme (app/theme.py THEMES: one in 3.0,
    # "night", the redesign's palette — RS-1, 2026-10-14; Blue, Lighter blue and Sapphire retired, any other name paints
    # the night; themes return in 3.1) and text size ("S" / "M" / "L"). Set on the window before its first paint. Never
    # in the run signature (analyzer._NON_ANALYSIS_SETTINGS): no run or report reads them.
    "app_theme": "night",
    "text_size": "M",
    # The window's motion (Settings > App > Motion; M2.1, the window's spec 05 §5.10): "follow" Windows' own *Show
    # animations* switch, "full" or "reduced" (no slides, short fades). No run or report reads it.
    "app_motion": "follow",
    # The journey's background Generate (E3.2, app/services/journey.py): seconds after the last move, and while on the
    # battery (Sonic, E3.2-1: 3 s, 30 s on a laptop's battery; advanced settings). No run or report reads them.
    "journey_settle_s": 3,
    "journey_settle_battery_s": 30,
    # Journey v3's page settings (SPEC §1.4, J-SET; Settings › App › Journey and the page's ⚙, both through
    # `app/services/journey_settings.py`, which also reads the three existing keys the page shares: `theme`,
    # `source_display`, `logic.context.max_contexts`). Unused until the cut-over (J-CUT). Look settings, applied in the
    # page — never in a signature (analyzer._NON_ANALYSIS_SETTINGS): *Pitch and tones* "shown" · "hidden" (until F);
    # *Word size* / *Sentence size* "s" · "m" · "l"; *Keys* "qwerty" · "dvorak" · the learner's own {action: key};
    # *Where you'll first meet it* (the sentence you first meet the word in, its own line) shown or not. A data
    # setting, the render's (never a run's): *Meanings* "en" (JMdict / CC-CEDICT) · "yours_en" (yours, then English) · "yours"
    # (J-CUT puts it in the render signature with the render that reads it); no default here (None: not chosen), so
    # `journey_settings.meanings_unchosen` reads Yours, then English once Anki Miner's dictionaries are found and a
    # learner's own choice is never changed (JOURNEY-FIX, Sonic 2026-12-01). *In Focus* (`journey_focus_desk`, a look):
    # Focus keeps the meaning column ("keep") or hides it too ("hide"; JOURNEY-FIX, PROVISIONAL).
    "journey_pitch": "shown",
    "journey_meanings": None,
    "journey_word_size": "m",
    "journey_sentence_size": "m",
    "journey_keys": "qwerty",
    "journey_first_meeting": True,
    "journey_focus_desk": "keep",
    # *How often it comes up* (J-WORTH): "ahead" (×N beside a word: this episode and the next two) · "hours" (beside it, every
    # X hours of the library), a look
    "journey_word_worth": "ahead",
    # *Meaning size* (DEF-SIZE, PROVISIONAL): a word's meanings in % of today's size — the journey's Meaning pane and
    # kanji hover, Settings' picture, the Stats page's word card; 90 · 100 · 115 · 130 · 150 · 175 · 200
    # (`journey_settings.MEANING_SIZES`), a look applied where it is drawn (never a run's or a render's)
    "meaning_size": 100,
    # Surasura Connect's preview switch (P2.1; docs/agent instructions/3.0/P1.5-connect/): off until the user turns it
    # on (2.x: an opt-in preview); with it off, `register` writes nothing. `placing_rules` = {source: target}: where a
    # program's drop goes instead of waiting in New arrivals (3.0 only, the store's `arrivals_on`; ✅ Q2-3, RD-S16:
    # empty = every arrival waits). Sources: a record's producer ("hato"), "<producer>:<channel id>", "source" (the
    # folders Surasura reads, "source:<root id>" one of them); targets: wait · top · after-show · soon · goal ·
    # finished (app/connect/rules.py; the store's L2.2 05 §5.12). By default a next episode of a show in Current joins
    # it, from hato and from a folder alike (Decision 1, lean; SRC-2: "if the show exists, it should just pair"); a
    # show never shown still waits. Merged per key, as `logic` is (`placing_rules()`, applied by load_settings): a
    # source the file doesn't name takes its default, so {} or {"hato": "top"} keeps the folders' after-show; only an
    # explicit target ("wait" too) changes one. Read by the command line, Connect and the folders' look (handed to
    # `take_in`): never in a signature (analyzer._NON_ANALYSIS_SETTINGS).
    "connect_enabled": False,
    "placing_rules": {"hato": "after-show", "source": "after-show"},
    # Live Anki -> known words (app/anki_sync.py). Loopback AnkiConnect only. Decks and fields are
    # per language ({"ja": [...], "zh": [...]}); copy these dicts before mutating (load_settings
    # deep-copies the defaults, but a caller holding the loaded dict shares it). Never in the run
    # signature (analyzer._NON_ANALYSIS_SETTINGS).
    "anki_connect_url": "http://127.0.0.1:8765",
    "anki_sync_auto": False,
    "anki_sync_decks": {},
    "anki_sync_fields": {},
    "anki_sync_include_suspended": False,   # retired (Kotoba-WS2): folded into known_from_anki; read once, on load
    # "Label backlogged Anki words" (Settings -> Experience & UI; Junban_Backlog_Spec WP-B8): Generate
    # reads the new-card backlog of those decks, in the background, when Anki is running
    # (anki_sync.sync_backlog -> User Files/<lang>/anki_backlog.json), and the report marks each word
    # a card is waiting for. Needs the decks above; without them it does nothing at all. In the
    # render signature, never the run signature.
    "anki_backlog_on_generate": True,
    # Generate on its own, quietly (the report is written, not opened), when the Anki sync brings
    # in known words. Only then — new episodes are the user's to order first. Never in the run
    # signature.
    "anki_auto_generate": False,
    # The Anki sync rule's S4 (E1.1 04 §3; app/anki_sync_rule.py; shared with Connect, P1.5): with the fast re-plan's
    # preview on, Surasura asks Anki to sync this many minutes after a write that changed tomorrow's cards (0 = right
    # away), or "off": only at a session's first write (and Anki's own sync on close). 順's "Sync AnkiWeb". Never in a
    # signature (analyzer._NON_ANALYSIS_SETTINGS); the dashboard's save keeps it only as written.
    "anki_sync_delay_min": 1,
    # Surasura Connect's mine path (P1.3; docs/agent instructions/3.0/P1.3-mine-path/): which words of an episode
    # become cards (`list`: on your list, not known, no card yet · `unknown`: every word you don't know · `i1`: only
    # words with a line whose other words you know), whether grammar words go too (names follow logic.ignore_names:
    # G1.3), where Anki Miner is ("" = found by its installer's key) and the Anki Miner profile Connect mines with.
    # Read only by
    # `surasura-cli pick` and Connect: never in a signature (analyzer._NON_ANALYSIS_SETTINGS).
    # Retired by the mining model (Kantan-MO, 3.0.18): read only to carry a learner's pick over (`load_settings`) and
    # by 2.x; Connect reads `connect_every_word`
    "connect_mine_words": "list",
    # *Cards for every new word* (Kantan-MO, the mining model, MODEL.md Q1 (b)): off — Connect makes cards for your
    # list (Level is what you learn); on — for every word of the episode you don't know, past your level too, counted
    # toward the cap. `connect_every_word()` reads it; a file without it reads `connect_mine_words` == "unknown".
    "connect_every_word": False,
    # Kantan-SD (the sentence dial; PROVISIONAL default): which sentence a card is cut from — "best" anywhere in the
    # library, or "nearest", the episode's own line (`app/connect/sentences.py`, `dial_of`)
    "connect_sentence_dial": "best",
    # The study order (Kantan-MO; ROLES.md: the list's): "content" — as you'll meet the words in your library;
    # "priority" — by leverage first. Read by Connect (the cap's window), 順 (its order) and the journey (its list)
    # through `study_order()`; a file without it reads 順's old `junban_order`.
    "study_order": "content",
    "connect_send_grammar": True,
    "connect_anki_miner_path": "",
    "connect_anki_miner_profile": "Surasura",
    # Open Anki for me (P2.3; ✅ Q4-16; app/connect/open_anki.py): with Connect's preview on, Surasura starts Anki when a
    # session starts (its window opens), so your phone's reviews come in and your cards get ordered — never after
    # mining, never from Connect, hato or the command line. Off by default. Never in a signature.
    "connect_open_anki": False,
    # Show covers (the setup wizard's *Your shows* page, G1.2-19 / C1): on only by the user's own yes there — each show's
    # name is sent to AniList or TMDB for its cover. Off by default (and *Skip* writes nothing). Never in a signature.
    "covers_download": False,
    # Find them with hato (Michi-NS, NS-2: *Needs you*'s one press, the first time; app/no_subs.py): from then Surasura
    # hands hato its videos with no subtitle (only once hato takes a list: its tools entry lists `find`), and lists
    # `register` for hato with Connect off too (Q3). Off by default. Never in a signature.
    "subs_with_hato": False,
    # The Chinese library's own *Find them with hato* (Zh-H): its waiting videos go to hato once hato finds Chinese
    # subtitles (1.3.0: assrt.net, then OpenSubtitles, on the learner's own keys). Off by default. Never in a signature.
    "subs_with_hato_zh": False,
    # Mado-PZ (2026-11-18, a tester's ask: the work running by itself taxes the PC): the bar's circles the learner
    # paused with one click (`PAUSABLE` names, the phase strip's): what runs by itself there starts nothing new until
    # the learner resumes it — kept across a restart, never resumed by itself. Read through `paused(settings)`. This
    # PC's state, not a choice: never exported (`settings_io`). Never in a signature.
    "paused": [],
    # WL-5: *Best to mine next*'s switch, remembered — "whole" (*Whole show*, the default) or "next" (*Next 2 hours*). The
    # window's look, read only by `app/qt/best_next.py`. Never in a signature.
    "best_next_view": "whole",
    # Keep practice rounds (A6, H9; Settings → Connections; app/practice_rounds.py): the practice server keeps each round
    # in User Files/<lang>/practice/ so the learner can do it again, and what they ask to keep is read back to later
    # rounds. On by default (PROVISIONAL A6P-6): nothing leaves; off, nothing is saved or read back. Never in a signature.
    "practice_keep_rounds": True,
    "piyo_phone": False,            # Piyo on the phone (app/piyo_phone): nothing listens until it is on
    # 鵜 Ukai's options Surasura can decide (UKAI-YT-AUTO; Settings → Connections, Ukai's rows; PROVISIONAL): "ukai" =
    # Ukai's own box decides (hello says null), "on" / "off" = Surasura's say (hello's true / false). *Record by
    # itself* (`auto_record`) and *Add YouTube videos I open* (`youtube_add`, Y6: off by default, Ukai's own box off
    # too). Never in a signature.
    "ukai_auto_record": "ukai",
    "ukai_youtube_add": "ukai",
    # UKAI-SYNC-2WAY: *% on the icon* (Ukai's `badge`, on in Ukai by default) the same way, and each option's last
    # change time (ms since 1970; 0 = not changed since v6), written by its Settings row or Ukai's post: the newer
    # change wins on either side (`modules/ukai/say.py`). Never in a signature.
    "ukai_badge": "ukai",
    "ukai_auto_record_at": 0, "ukai_youtube_add_at": 0, "ukai_badge_at": 0,
    # Y4, the short-watch rule: a YouTube video Ukai added by itself and watched less than this many minutes goes to
    # Removed (`modules/ukai/youtube.py` `short_watch`); 0 = never. On by default (2 minutes). Never in a signature.
    "ukai_short_watch_minutes": 2,
    # UKAI-WATCH-FIRST (Sonic 12-18, on by default — PROVISIONAL): a video he studied with ▶ Study this now and then
    # watched to its end (Ukai's finish rule, `modules/ukai/study.py` FINISH_REACH / FINISH_COVERED) is marked ✓ Done
    # and its cards go first in Anki (the pin), one Undo. Off: it stays as it went in. Never in a signature.
    "ukai_watch_first": True,
    # UKAI-SETUP (3.0.28, the lead's ruling): the learner pressed *Add Ukai to your browser* (Tools › Ukai): only then
    # (or with a pairing on record) does the door listen for Ukai on 127.0.0.1 (`app/door.py`); *Forget Ukai* sets it
    # back. Off by default: nothing listens for a learner who never chose Ukai. Never in a signature.
    "ukai_chosen": False,
    # The version whose setup pages the learner has seen (the setup wizard, WZ-8): "" never — a profile set up in 2.x
    # sees 3.0's wizard once. Never in a signature.
    "setup_seen": "",
    # The pages a profile that never finished setup saved with Next (the wizard shows them as saved when it comes back).
    "setup_passed": [],
    # The window's one-time hints already shown (W-1: the first watched mark's toast), each id with its library's id
    # ("keep_watched:<store id>"): shown once per library. Never in a signature.
    "hints_seen": [],
    # Connect's backlog (P2.4, Sonic 2026-10-07: "keep up to N Surasura cards waiting"; one per language, 2026-10-08:
    # a number is each language's, {"ja": n, "zh": m} each its own): Connect makes cards while fewer
    # than this many new, unsuspended cards of that language wait in Anki (its decks + its own), and tops up as you study; at the cap the least
    # relevant go to the shelf (suspended) only on a big gap (a quarter of it). Your own new cards count too (B3-2 A). Never in a
    # signature.
    "connect_backlog_cap": 300,
    # Card sound's due window (VOICE-SETUP + AUDIO-FILL, 3.0.21; Sonic § 106 1, PROVISIONAL words): the AI voice makes a
    # card's sentence audio only for cards due within this many days (*Made ahead for* 1 · 3 · 7); real sound never
    # waits for it. Never in a signature.
    "card_sound_days": 3,
    # *Mine only episodes I've pre-studied* (PRESTUDIED-MINE, 3.0.20, Sonic § 101 2; PROVISIONAL words): on — an
    # episode Connect would mine on its own waits until the journey marks it pre-studied (the library store's J-STORE
    # mark), a press (*Mine now*) still the yes; off (the default) — as before. One switch for every language, read
    # through `prestudied_only()`. Never in a signature.
    "connect_prestudied_only": False,
    # Where Connect looks for an episode's video when it isn't where its pairing says (P2.5, G1.3-12): these folders and
    # their subfolders, beside the folders your paired videos are in. A list for every language, or {lang: [...]}.
    # Never in a signature.
    "connect_video_folders": [],
    "connect_trust_timing": False,      # P-LF-9: mine an unpaired episode nothing here can check, at its own times
    # Check every episode's audio first (Michi-T1, Sonic 2026-11-17): a timed video's audio heard before each
    # episode's mining, as #498 built it; off, once a release, beside the mining (`runner.Steps._heard`). Never in a
    # signature.
    "connect_spot_every_episode": False,
    # Chinese cards' word audio (Zh-C, 2026-11-12, CLAUDE.md §1): Anki Miner reads a Chinese word aloud with Google's
    # text-to-speech — the word goes to Google — only while this is on; off, every Chinese run file leaves its
    # word-audio field unmapped (`runfile.config`). Japanese word audio is Anki Miner's own. Never in a signature.
    "connect_zh_word_audio": False,
    # *While cards are made* (SETTINGS-PASS, 3.0.22; words PROVISIONAL): how hard Anki Miner works while Connect mines
    # (`connect/power.py`) — "quiet" (one clip at a time, its calls at idle priority), "auto" (this PC's number,
    # `power.clip_cuts`) or "fast" (the most this PC holds, `power.PACE_FAST`). Read through `card_pace()`. Never in a
    # signature.
    "connect_card_pace": "auto",
    # Retired by it (Michi-LP's two, 2026-11-18): *Clips cut at once* ("auto" or 1–6; per PC, never imported) and Beta's
    # *Run Anki Miner at low priority* — read only while `connect_card_pace` is unset (`card_pace`, `load_settings`)
    "connect_clip_cuts": "auto",
    "connect_low_priority": False,
    # Known from Anki (P2.4, Sonic 2026-10-07): which card states mean "I know this word" — every one picked must hold
    # ("and"): "suspended", "marked", "flag:1" … "flag:7"; [] is off. The default is Suspended AND Marked (Kantan-B3,
    # Sonic 2026-11-18: a plain suspend often means "a bad sentence, I still want the word", so it never counts by
    # itself); a file that names the key keeps its own terms, except the old default saved without a pick (below,
    # `known_from_anki_chosen`). Surasura's own suspensions (the shelf, Junban's "later") and Anki's leeches never
    # count. Read by the known-words sync only while Connect's preview is on (2.x). Never in a signature: what it adds
    # is in KnownWord.json.
    "known_from_anki": ["suspended", "marked"],
    # True once the learner picked *Count as known in Anki*'s states (Kantan-B3): a first save with no settings.json
    # yet writes every default (`_read_file_as_is`), so a saved ["suspended"] without it is the old default, never a
    # choice (`load_settings` reads today's). Written beside every pick (the Settings row, the 2.x panel).
    "known_from_anki_chosen": False,
    # True once the learner set *Length* with the sentence table on (E-LENGTH): a saved 10–50 without it is the old
    # default, never a choice (`load_settings` reads today's, at SENTENCE_TABLE >= 1). Written beside the row's change.
    # Never in a signature: what it decides is the pair itself.
    SENTENCE_LENGTH_CHOSEN: False,
    # The review loop's two other moves (Mado-LT, 3.0.18; WL-46 / 46b, ruled 2026-11-20): the flag that, with the card
    # suspended, means Ignore (1, red) and Swap (3, green) — Anki's flag numbers 1 … 7, picked on Settings' move cards.
    # Read only through `review_loop.move_flags` (a bad value, or Swap on Ignore's flag, reads as the default); those
    # two flags never count as known, suspended or not. Never in a signature: what they move is in the word lists.
    "loop_ignore_flag": 1,
    "loop_swap_flag": 3,
    # FS-1 (the full Swap, 3.1; Sonic 2026-11-23, decision 1): what Swap does with a flagged card — True: *Same card,
    # new sentence* (rewritten in place, its reviews kept), False: *A new card*. Read through `swap.in_place_on`, when
    # a swap's job is made. Never in a signature: it decides how a card is written, never what a run counts.
    # On by default since 3.0.18 (decision 1): a learner who never picked *Swap gives* gets *Same card*, an update too
    # (`load_settings` reads an unpicked saved False, a first save's old default, as this default).
    "swap_in_place": True,
    # FS-2: True once the learner picked *Swap gives* (written beside the pick, `settings_catalog.change`) — a file
    # holding `swap_in_place: false` with no pick is a first save's old default, read as today's (`load_settings`), so
    # decision 1's flip reaches every install that never picked. State: no row, no signature.
    "swap_in_place_chosen": False,
    # SWAP-KEEP (Sonic 2026-12-17; PROVISIONAL words): a swap on a card Surasura didn't make — "suspend" (⏸ the
    # default: a new card, theirs suspended, Undo brings it back) or "same" (✎ rewritten in place, its reviews kept, its
    # old values kept for good). SWAP-ASK's saved "new" and "ask" (its *Ask*, retired) read as "suspend"
    # (`load_settings`; nothing rewritten until a pick). Read through `swap.not_ours` when a swap's job is made; never
    # in a signature.
    "swap_not_ours": "suspend",
    "logic": {
        # D29 (3.0): the automation's switch. Off stops exactly three things: the re-order host (Anki re-ordered as
        # you move, with its AnkiWeb sync), the journey keeper's background Generate and AutoJunban's re-order. The
        # 2.x opt-ins keep their own switches and still run while those are on: Backfill's automatic step
        # (`junban_auto_backfill`) and the automatic Generate (`anki_auto_generate`) (Sonic, 2026-10-13: "They get
        # their own switches"). Read through `automation(settings)`. No run and no report reads it:
        # _NON_ANALYSIS_LOGIC, placed "neither".
        "automation": True,
        "inline_completed_files": False,
        # Kana in ( ) right after kanji in a Japanese book (.txt / .md) — 山田太郎(やまだ・たろう), 窮鼠（きゅうそ）:
        # "hiragana" reads a hiragana group as that kanji's reading and drops it, as Aozora's 《ruby》 is dropped;
        # "any" a katakana group too; "off" keeps every group as text (analyzer.strip_text_conventions). It
        # changes what a run counts: in the run signature (never _NON_ANALYSIS_SETTINGS), and in the token
        # store's build signature when it isn't the default.
        "paren_readings": "hiragana",
        # Names are one word, not pieces (app/names.py; Settings -> Language & Parsing), Japanese only. Each
        # changes what a run counts: in the run signature (never _NON_ANALYSIS_SETTINGS). names_katakana: a
        # katakana name no dictionary list spells (トゥー + リ -> トゥーリ); read as a file is tokenized, so it is in
        # the token store's build signature when off. names_recurring: a katakana name the library keeps using
        # (リム + ハイ -> リムハイ); names_kanji: a kanji name (JMnedict) the library holds 3+ times (一 + 護 -> 一護);
        # names_work_terms: a story's own kanji words the library keeps using as one (写 + 輪 + 眼 -> 写輪眼) —
        # auto-generated captions don't count toward them. All three from the library's own tables, applied as the
        # cache is read: flipping one needs only a Generate.
        "names_katakana": True,
        "names_recurring": True,
        "names_kanji": True,
        "names_work_terms": True,
        # A show's own names and terms (Settings -> Language & Parsing), Chinese only (NAMES-ZH-1): a run of single
        # characters the library keeps using together is one word (阿 + 兹 + 克 -> 阿兹克, 魔 + 药 -> 魔药; app/names.py
        # § Chinese) — from the library's own table, applied as the cache is read: flipping it needs only a Generate.
        "names_zh_terms": True,
        # Phrases and titles as one word (Settings -> Language & Parsing), Japanese only: a dictionary compound that
        # is a phrase pattern (予想通り, こと自体), 元 + a noun (元首相) or a title (もののけ姫) is one word; off, it counts
        # as its parts (予想 + 通り). Other dictionary compounds are one word either way. It changes what a run
        # counts: in the run signature (never _NON_ANALYSIS_SETTINGS); read as a file is tokenized
        # (analyzer.join_affixes), so it is in the token store's build signature when off.
        "phrases_and_titles": True,
        # Pronouns with a suffix as one word (Settings -> Language & Parsing), Japanese only: a pronoun + a suffix the
        # lists carry as a word of its own (何様, 俺様, お前さん, それなり) is one word; off, it counts as its parts
        # (何 + 様). It changes what a run counts: in the run signature (never _NON_ANALYSIS_SETTINGS); read as a file
        # is tokenized (analyzer.join_affixes), so it is in the token store's build signature and the known-words
        # cache's key when off.
        "pronoun_bases": True,
        # Idioms and set phrases on your list (Settings -> Language & Parsing), Japanese only, on: JMdict's set phrases
        # the library meets as often as the cut-off asks of a word get rows of their own (気がする, 腑に落ちる,
        # もしかしたら — app/phrases.py); their words keep their rows. It changes what a run lists: in the run signature
        # (never _NON_ANALYSIS_SETTINGS), and in the known-words cache's key (a known phrase is also known as its
        # lemmas joined); not in the token store's build signature — tokenizing doesn't change, so flipping it needs
        # only a Generate. Off, every output is what it was without it.
        "phrase_rows": True,
        # Ignore names (Settings -> Language & Parsing), both languages (Chinese since NAMES-ZH-1), off: a learner
        # learns names too. On, the
        # library's names (app/names.py) are ignored words everywhere — off the list, never an unknown in a sentence
        # (token_index.ignored_names). It changes what a run counts: in the run signature (never
        # _NON_ANALYSIS_SETTINGS). The token store always records which words are names, so flipping it needs only a
        # Generate.
        "ignore_names": False,
        # Count song lyrics (OP / ED) (Settings -> Language & Parsing), both languages, off: a show's opening and ending
        # songs, which its subtitles write again every episode, are out of the counts (app/song_lines.py). It changes
        # what a run counts: in the run signature (never _NON_ANALYSIS_SETTINGS); not in the token store's build
        # signature — the store keeps every sentence's line either way, so flipping it needs only a Generate.
        "count_song_lyrics": False,
        # Sentences from (Settings -> Sentences, More options; SOURCE-PREF), both languages: {kind: "more" | "less"}, the
        # kinds of content a card's sentence leans to (`sentence_score.KINDS`: a title's *What is it?*, "video" for
        # untyped) — only the lines not Normal are saved, so {} is all Normal and every output is what it was without
        # it. It changes which lines a level-2 Generate's journey shows: in the run signature only while it holds a
        # line (`settings_signature`: {} signs as left out), never in the token store's build signature.
        "sentence_sources": {},
        # Spoken words count double (the same place), Japanese only, off: a spoken word's lean (`spoken_words`) counts
        # twice. Signed only while it is on (the page greys it while every line is Normal: it changes nothing then).
        "sentence_sources_spoken": False,
        # Spoilers (Settings -> Sentences; SPOILER-SAFE), both languages: how far past what the learner has watched a
        # chosen sentence may come from — "allowed" (every file: today), "next" (what you've watched and the next
        # episode of each show you've started), "none" (only what you've watched). Read by every chooser through
        # `connect.sentences.spoilers_of`; in the run signature only while it isn't "allowed".
        "spoilers": "allowed",
        "weights": {
            "_comment": "Multipliers for word scores based on folder. Higher = more important.",
            "high": 10,
            "low": 5,
            "goal": 2
        },
        "tiers": {
            "_comment": "Frequency rank thresholds for Tiers 1-4. Rank > last value = Tier 5.",
            "thresholds": [2500, 5000, 7500, 10000]
        },
        "context": {
            "_comment": "min_chars/preferred_max_chars: ideal sentence length range. max_chars: hard cap — sentences longer than this are excluded from candidate examples (a word's own/original sentence is still kept as a fallback). recency_files: tiebreaker only — among sentences that are otherwise equal (same i+1 cost, same length) prefer the one whose other words you met in this file or up to N files earlier; 0 = same file only, -1 = disable.",
            "search_range": 20,
            "min_chars": sentence_length_default()[0],
            "max_extra": 2,
            "preferred_max_chars": sentence_length_default()[1],
            "max_contexts": 3,
            "max_chars": 150,
            "recency_files": 1
        },
        "sentence_boundaries": {
            "_comment": "Characters that trigger a sentence split for each language. Includes the HALFWIDTH ideographic full stop \uff61, which anime subtitles use throughout (alongside halfwidth katakana) \u2014 without it their sentences never end and run together into one huge block \u2014 and, for Japanese, the FULLWIDTH full stop \uff0e of horizontal technical and official writing (a decimal point or an abbreviation's is told apart in code: \uff13\uff0e\uff11\uff14). Chinese ends a sentence at its full stops, ! and ? and a line end, never at \u2026\u2026 or \uff1b (GB/T 15834-2011: an ellipsis is a pause or an omission, a semicolon joins the clauses of one sentence).",
            "ja": "\u3002\uff61\uff0e\uff01\uff1f!?\n",
            "zh": "\u3002\uff61\uff01\uff1f!?\n"
        },
        "gui": {
            "_comment": "tooltip_delay: ms before tooltip appears.",
            "tooltip_delay": 500
        },
        "priority_markers": {
            "_comment": "Star (Priority): (High+Low)/Total >= priority_threshold AND Total >= priority_min. Scale (Lopsided): High/Total >= lopsided_threshold.",
            "priority_threshold": 0.5,
            "priority_min": 3,
            "lopsided_threshold": 0.85
        },
        "selection": {
            "_comment": "Density-band word selection (used when top-level 'strategy' == 'freq'; 'coverage' uses target_coverage instead). bands_ppm: per-band parts-per-million floors — how common a word must be to be included; scale-stable across library sizes; 'native' is a tiny 1ppm floor (~= min_count on typical libraries). band: the chosen tier. min_count: universal floor that drops one-off words from every band. minutes_per_file: the minutes a show's file with no times counts for, in the 'meet each word every N hours' estimate (a subtitle or a video counts its own length). chars_per_minute: your reading speed, characters a minute: a book counts at it in that estimate. auto (Automatic rarity, Settings -> Sentences & Logic): every Generate picks the band itself, the commonest band with auto_max_words words or more (the counts the Rarity slider shows; the rarest band when none has), in place of 'band'; auto_max_words is edited here only. These are the single source of truth (no magic numbers in code).",
            "band": "occasional",
            "auto": False,
            "auto_max_words": 850,
            "min_count": 2,
            "minutes_per_file": 18,
            "chars_per_minute": 300,
            "bands_ppm": {"core": 2000, "common": 150, "occasional": 25, "uncommon": 10, "rare": 4, "very_rare": 2.5, "native": 1}
        },
        "modality": {
            "_comment": "Reading-vs-listening card routing. target_hours: a word counts as 'you'll hear it' if fewer than this many hours of listening pass between encounters — estimated from bundled reference data (app/reference_data.py), then overridden by your OWN subtitle/YouTube files wherever you have enough material. Observation can only ever REMOVE a reading badge, never add one. min_series: distinct works a word must appear in before it counts as general vocabulary rather than one story's jargon; skipped entirely until the library holds min_library_series works, since on a small library that says more about the library than the word. min_lib_count: universal floor, as in selection.",
            "target_hours": 60,
            "min_series": 5,
            "min_lib_count": 3,
            "min_library_series": 10
        },
        "importer": {
            "_comment": "split_overflow: max chars to search past target length for a clean boundary.",
            "split_overflow": 150
        },
        "chunk_size": 50
    }
}

# Optional modules may each expose a SETTINGS_DEFAULTS dict. Their keys are merged into the
# active settings only when the module is importable, keeping optional features fully "tacked
# on": the core defaults (and the shipped settings.json) stay free of their keys, and a build
# without the module never sees or persists them.
_OPTIONAL_MODULE_NAMES = ["modules.youtube_downloader", "modules.koe", "modules.reels", "modules.junban",
                          "modules.irodori"]


def _optional_module_defaults() -> Dict[str, Any]:
    """Collect SETTINGS_DEFAULTS from any present optional modules."""
    merged: Dict[str, Any] = {}
    for name in _OPTIONAL_MODULE_NAMES:
        try:
            module = importlib.import_module(name)
            defaults = getattr(module, "SETTINGS_DEFAULTS", None)
            if isinstance(defaults, dict):
                merged.update(defaults)
        except Exception:
            pass
    return merged


# The Chinese sentence ends before 2.4, when …… and ； / ; ended a sentence too. A saved
# settings.json only ever gains characters (the union in load_settings), so the old default would live on in every
# saved file: naming it lets load_settings read it as the default it was, and leave a hand-edited set alone.
_OLD_ZH_BOUNDARIES = "\u3002\uff01\uff1f!?\n\uff1b;\u2026\u2026"


def _read_length(settings, held):
    """E-LENGTH (spec § 4.6), only once the sentence table is on: *Length* as the file `held` (settings.json's dict)
    says it — a pair it doesn't hold is today's default, and an old default saved unchosen (exactly 10 and 50, or 14
    and 25, with no `sentence_length_chosen`: a first save wrote every default) reads as today's; any other pair is the learner's
    own, kept. Read so, never written (settings criteria 11). At level 0 nothing changes."""
    if plan_rules.SENTENCE_TABLE < 1:
        return
    context = (settings.get("logic") or {}).get("context")
    logic = held.get("logic") if isinstance(held, dict) else None
    own = logic.get("context") if isinstance(logic, dict) else None
    if not isinstance(context, dict):
        return
    own = own if isinstance(own, dict) else {}
    low, high = sentence_length_default()
    unchosen = (own.get("min_chars"), own.get("preferred_max_chars")) in OLD_SENTENCE_LENGTHS
    if unchosen and not held.get(SENTENCE_LENGTH_CHOSEN):
        own = {}
    def number(value):
        return isinstance(value, int) and not isinstance(value, bool)
    # an end the file holds past the default's other end pulls it along (14–30 is narrower than 10–50: a held low end
    # of 30 must not sit above a high end of 25); a held value that isn't a number is left to its readers, as today
    if "min_chars" not in own:
        held_high = own.get("preferred_max_chars")
        context["min_chars"] = min(low, held_high) if number(held_high) else low
    if "preferred_max_chars" not in own:
        held_low = own.get("min_chars")
        context["preferred_max_chars"] = max(high, held_low) if number(held_low) else high


class SettingsError(Exception):
    """settings.json exists but can't be read (`load_settings(strict=True)`)."""


def readable(wait: float = 0.0) -> bool:
    """Whether settings.json can be opened, asked again for `wait` seconds while it is refused (a virus scan holding the
    file just written): False only where it is there and stays refused, when `load_settings` would answer the
    defaults."""
    until = time.monotonic() + wait
    while True:
        try:
            with open(get_settings_path(), "rb"):
                return True
        except FileNotFoundError:
            return True
        except OSError:
            if time.monotonic() >= until:
                return False
            time.sleep(0.05)


def load_settings(strict: bool = False, waits=READ_WAITS) -> Dict[str, Any]:
    """Loads settings from disk and merges with defaults (plus any present optional modules).
    `strict`: a settings.json that exists but can't be read raises `SettingsError` instead of falling back to the
    defaults (the command line's `settings-unreadable`: a fallback a later save would write back, P0.3 05 §1). `waits`: `path_utils.read_text`'s (a
    save on a window's thread: none)."""
    settings_path = get_settings_path()
    settings = copy.deepcopy(DEFAULT_SETTINGS)
    held_length = {}
    # Optional modules contribute their own defaults, but only when importable.
    settings.update(_optional_module_defaults())

    if os.path.exists(settings_path):
        try:
            # Hand-edited too (the reveal gates): read in its own encoding (path_utils.read_text), or a
            # BOM from Notepad loaded the defaults — which the dashboard's next save then wrote over it.
            user_settings = json.loads(read_text(settings_path, waits=waits))
            held_length = user_settings if isinstance(user_settings, dict) else {}
            # Deep merge for 'logic'
            if "logic" in user_settings and isinstance(user_settings["logic"], dict):
                user_logic = user_settings["logic"]
                if not isinstance(settings.get("logic"), dict):
                    settings["logic"] = {}
                    
                for key, value in user_logic.items():
                    if key == "weights" and isinstance(value, dict) and isinstance(settings["logic"].get("weights"), dict):
                        settings["logic"]["weights"].update(value)
                    elif isinstance(value, dict) and isinstance(settings["logic"].get(key), dict):
                        settings["logic"][key].update(value)
                    else:
                        settings["logic"][key] = value
            
            # Update top-level settings (excluding logic which we handled)
            for key, value in user_settings.items():
                if key != "logic":
                    settings[key] = value
            settings["placing_rules"] = placing_rules(settings.get("placing_rules"))     # per key, as `logic`
            # FS-2: *Swap gives* saved off without a pick (a first save wrote every default) reads as today's default
            if user_settings.get("swap_in_place") is False and not user_settings.get("swap_in_place_chosen"):
                settings["swap_in_place"] = DEFAULT_SETTINGS["swap_in_place"]
            # SWAP-KEEP: SWAP-ASK's *A new card* is ⏸ *Suspend it* (the one it always was since SWAP-GREEN c), and its
            # *Ask* (retired) reads as the default, read here
            if user_settings.get("swap_not_ours") in ("new", "ask"):
                settings["swap_not_ours"] = "suspend"
            # Kantan-B3: the old default of *Count as known in Anki*, saved without a pick (a first save wrote every
            # default), reads as today's default; a learner's own pick carries `known_from_anki_chosen`
            if user_settings.get("known_from_anki") == ["suspended"] and not user_settings.get("known_from_anki_chosen"):
                settings["known_from_anki"] = copy.deepcopy(DEFAULT_SETTINGS["known_from_anki"])
            # Kotoba-WS2: *Count suspended cards as known* folded into *Count as known in Anki* (Sonic 2026-11-19) — a
            # learner who turned it on, and never picked the states, picked "a card I suspend counts": read as
            # Suspended alone (their pick kept; nothing written: `anki_sync.counted_suspended` reads it). Only over a
            # default the file holds (none, the old or today's): states picked before Kantan-B3's marker are kept
            if (user_settings.get("anki_sync_include_suspended") is True
                    and not user_settings.get("known_from_anki_chosen")
                    and user_settings.get("known_from_anki", ["suspended"]) in (["suspended"], ["suspended", "marked"])):
                settings["known_from_anki"] = ["suspended"]
                settings["known_from_anki_chosen"] = True
            # Kantan-MO (the mining model): a learner's picks carry over, read here and never written (settings
            # criteria 11) — 順's *Order* is the study order; *Every new word* is *Cards for every new word* (*Your
            # list* and *Only i+1* read as off: your list)
            if "study_order" not in user_settings:
                settings["study_order"] = study_order({"junban_order": user_settings.get("junban_order")})
            if "connect_every_word" not in user_settings:
                settings["connect_every_word"] = user_settings.get("connect_mine_words") == "unknown"
            # SETTINGS-PASS: *Clips cut at once* and Beta's low priority carry over into *While cards are made*, read
            # here and never written (settings criteria 11)
            if "connect_card_pace" not in user_settings:
                settings["connect_card_pace"] = card_pace(user_settings)
        except Exception as e:
            if strict:
                raise SettingsError(f"settings.json can't be read: {e}") from e
            print(f"Warning: Could not load settings, using defaults: {e}")

    _read_length(settings, held_length)

    # Sentence boundaries are user-editable, but a few characters are STRUCTURAL — without them
    # sentences simply never end. A saved settings.json overrides the defaults wholesale, so a user
    # who has ever opened the app carries their old copy forever; that's how the halfwidth '｡'
    # (which anime subtitles use throughout) stayed missing and let example sentences run through a
    # dozen subtitle cues. Union the configured set with the required base: custom additions are
    # kept, the essentials can't be lost.
    try:
        _boundaries = settings.setdefault("logic", {}).setdefault("sentence_boundaries", {})
        # A saved Chinese set that is still the old default — with or without the halfwidth full stop 2.1 added —
        # was never a choice: it reads as today's default. A set the user edited keeps its own characters.
        _zh = _boundaries.get("zh")
        if isinstance(_zh, str) and set(_zh) - {"\uff61"} == set(_OLD_ZH_BOUNDARIES):
            _boundaries["zh"] = DEFAULT_SETTINGS["logic"]["sentence_boundaries"]["zh"]
        for _lang, _required in DEFAULT_SETTINGS["logic"]["sentence_boundaries"].items():
            if _lang.startswith("_"):
                continue
            _current = _boundaries.get(_lang) or ""
            _boundaries[_lang] = _current + "".join(c for c in _required if c not in _current)
    except Exception:
        pass

    # Selection: bands_ppm / min_count / minutes_per_file are user-editable (like 'weights'), but
    # fill any MISSING keys from defaults so a partial or older settings.json can't break the band
    # structure (e.g. a file predating the 'very_rare' band). User-provided values still win.
    try:
        default_sel = DEFAULT_SETTINGS["logic"]["selection"]
        sel = settings.setdefault("logic", {}).setdefault("selection", {})
        ppm = copy.deepcopy(default_sel["bands_ppm"])
        if isinstance(sel.get("bands_ppm"), dict):
            ppm.update(sel["bands_ppm"])      # user floors override; missing bands stay default
        sel["bands_ppm"] = ppm
        sel.setdefault("band", default_sel["band"])
        sel.setdefault("auto", default_sel["auto"])
        sel.setdefault("auto_max_words", default_sel["auto_max_words"])
        sel.setdefault("min_count", default_sel["min_count"])
        sel.setdefault("minutes_per_file", default_sel["minutes_per_file"])
        sel.setdefault("chars_per_minute", default_sel["chars_per_minute"])
    except Exception:
        pass

    return settings


def loaded(settings=None) -> Dict[str, Any]:
    """`settings` when it is settings as `load_settings` returns them (a dict whose `logic` is a dict: a run's one read,
    handed down so the run reads settings.json once — ONE-READ), else settings.json read now."""
    if isinstance(settings, dict) and isinstance(settings.get("logic"), dict):
        return settings
    return load_settings()

# settings.json is written under the `settings` lock (`app/locks.py`, P0.3 04 §2), atomically: a temp file, then
# `os.replace`, retried briefly while another program holds the file open (02 §8). A writer waits this long for the lock;
# another program holds it only for one write.
LOCK_WAIT = 2.0
_REPLACE_TRIES = 5
_REPLACE_PAUSE = 0.1         # s between two tries (a worker's)
_REPLACE_PAUSE_WINDOW = 0.005  # ... on a window's own thread, whose change is then queued (`save_keys`)


def _write_atomically(path: str, to_save: Dict[str, Any], pause: float = _REPLACE_PAUSE):
    """Temp file + `os.replace` (tried 5 times, `pause` apart, while a reader holds the file open): old or new, never
    half."""
    temp = f"{path}.{os.getpid()}.{threading.get_ident()}.tmp"
    try:
        with open(temp, "w", encoding="utf-8") as f:
            json.dump(to_save, f, indent=4)
            f.flush()
            os.fsync(f.fileno())                # on disk before it replaces the old file (a power cut: old or new)
        for attempt in range(_REPLACE_TRIES):
            try:
                os.replace(temp, path)
                return
            except PermissionError:
                if attempt == _REPLACE_TRIES - 1:
                    raise
                time.sleep(pause)
    finally:
        if os.path.exists(temp):
            try:
                os.remove(temp)
            except OSError:
                pass


def _settings_lock(wait: float):
    """The `settings` lock (a context manager), or None when this thread holds it already (a write inside
    `save_keys` or the window's writer). Raises `locks.Busy` when another holder keeps it past `wait`."""
    try:
        if locks.held_here("settings"):
            return None
        return locks.take("settings", "saving settings", wait=wait)
    except locks.Busy as e:
        if e.holder is None and locks.unopenable("settings"):
            # The lock file can't be opened (its folder's permissions): today's unlocked write beats losing the
            # setting. Every other program writing settings.json takes the same lock, so it can only race them.
            print("Warning: the settings lock can't be opened; saving without it.")
            return None
        raise
    except Exception as e:
        print(f"Warning: the settings lock can't be used ({e}); saving without it.")
        return None


def save_settings(settings: Dict[str, Any], clean_for_build: bool = False, wait: float = LOCK_WAIT,
                  pause: float = _REPLACE_PAUSE) -> bool:
    """
    Saves settings to disk, atomically, under the `settings` lock (waiting up to `wait` seconds for it; a replace
    refused is tried again `pause` seconds on).
    If clean_for_build is True, or if the module is missing, 'hide_satoru' is stripped.
    Returns True once written; False when it could not be (the reason printed), the file untouched.
    """
    settings_path = get_settings_path()

    # 1. Start with a copy to avoid mutating the app's state
    # Ensure settings is a dict before calling copy
    if not isinstance(settings, dict):
        print(f"Error: save_settings expected dict, got {type(settings)}")
        return False
    to_save = copy.deepcopy(settings)

    # 2. Check for module availability
    module_exists = False
    try:
        import modules.immersion_architect
        module_exists = True
    except (ImportError, ModuleNotFoundError):
        module_exists = False

    # 3. Strip internal/locked variables if necessary. `hide_satoru` left the defaults in 3.0 (the 悟 button left the
    # app in 2.5, RD-A5; nothing reads the key): an old file's copy is stripped for a build and wherever the Immersion
    # Architect module is absent (every build); a source run with the module present writes it back, harmless.
    if clean_for_build or not module_exists:
        to_save.pop("hide_satoru", None)

    # 4. Write to disk
    try:
        held = _settings_lock(wait)
        try:
            _write_atomically(settings_path, to_save, pause)
        finally:
            if held is not None:
                held.release()
        return True
    except Exception as e:
        print(f"Error: Could not save settings: {e}")
        return False


def file_as_is() -> Optional[Dict[str, Any]]:
    """What settings.json holds, for a save to write onto: its dict, or None when a save starts it afresh — no file
    yet, or contents that can't be read as settings, kept beside it first (`settings.json.unreadable`). A file that is
    there and can't be opened (another program holds it closed a moment: a backup, a virus scanner), or one whose copy
    can't be made, raises OSError: it was not read, so nothing may be written over it (SETTINGS-KEEP)."""
    path = get_settings_path()
    try:
        text = read_text(path, waits=())        # a BOM too, as load_settings
    except FileNotFoundError:
        return None
    try:
        settings = json.loads(text)
        if isinstance(settings, dict):
            return settings
    except ValueError:
        pass
    shutil.copy2(path, path + ".unreadable")
    return None


def _read_file_as_is(until: float = 0.0) -> Dict[str, Any]:
    """`file_as_is`, the loaded defaults where it starts afresh. A file that can't be opened is tried again until
    `until` (`time.monotonic`), then raises its OSError."""
    while True:
        try:
            settings = file_as_is()
            return load_settings(waits=()) if settings is None else settings
        except OSError:
            if time.monotonic() >= until:
                raise
        time.sleep(0.05)


def save_keys(changes: Optional[Dict[str, Any]] = None, update: Optional[Callable] = None,
              strict: bool = False, wait: float = 0.0) -> Dict[str, Any]:
    """Saves a window's own keys (`changes`) onto settings.json AS IT IS ON DISK, every other key as the file holds it,
    and returns what was saved. Not onto `load_settings()`: that carries every default and every installed module's,
    so a window saving it put back a retired key the dashboard had dropped (a full Generate after each click) and wrote
    Speech's hidden keys for users who never turned Speech on. No file, or one whose contents can't be read, falls back
    to the loaded settings; one that can't be opened just now is never written over: the change is queued until it can
    be (`strict`: raises OSError, nothing queued). `update(settings)`, when given, changes the file's dict in place
    after `changes` (a window whose keys merge into what the file holds: the Anki window's per-language decks).

    The read and the write hold the `settings` lock together, so no other program's save lands between them. Never
    waits on the caller's thread (every window calls this from its own): the lock free, the file is written now; held
    by another program, the change is queued and written by a worker once it is free — retried, never dropped, in the
    order the windows saved (`flush_keys` waits for them; the process writes them before it ends): while one waits, the
    next joins it, so the newest choice lands last. `strict`: a write that failed raises OSError (a control that must
    not show an unsaved value: Connect's, P3.1); a queued one doesn't.
    `wait` (a worker only, never a window's thread): up to `wait` seconds for the lock; with `strict`, a lock still held
    then raises OSError and nothing is queued — what follows the save reads the file (Connect's switch: its back-fill,
    its session look), so it must hold the keys when this returns."""
    entry = (dict(changes or {}), update)
    until = time.monotonic() + wait
    if _QUEUED and not (wait and flush_keys(wait)):         # an older change still waits: never written before it
        if strict and wait:
            raise OSError("your settings file is being saved by another window or program just now")
        return _queue(entry)
    try:
        held = (locks.take("settings", "saving settings", wait=max(0.0, until - time.monotonic()))
                if not locks.held_here("settings") else None)
    except locks.Busy:
        if strict and wait:
            raise OSError("your settings file is being saved by another window or program just now")
        return _queue(entry)
    except Exception as e:
        print(f"Warning: the settings lock can't be used ({e}); saving without it.")
        held = None
    try:
        try:
            settings = _read_file_as_is(until)
        except OSError as e:
            if strict:
                raise OSError("another program is using your settings file just now") from e
            settings = None
        written = False
        if settings is not None:
            _apply([entry], settings)
            written = save_settings(settings, pause=_REPLACE_PAUSE if strict or wait else _REPLACE_PAUSE_WINDOW)
    finally:
        if held is not None:
            held.release()
    if written:
        return settings
    if strict:
        raise OSError("your settings file couldn't be written just now")
    return _queue(entry)        # not read, or its replace refused (another program has it open): once the lock is let go


def _apply(entries, settings):
    for changes, update in entries:
        settings.update(changes)
        if update is not None:
            update(settings)
    return settings


# The other windows' saves that met a held lock, in order; written by one worker (`_build_queued`).
_QUEUED = []
_QUEUED_LOCK = threading.Lock()
_QUEUED_WRITER = None
_WRITTEN_UPTO = [0]


def _queue(entry):
    """A window's save that can't be written now, after those already waiting -> the settings with all of them. Laid
    over the settings first: an `update` that fails raises here, as a save written at once does, and is not queued,
    nor is a value JSON can't hold (the writer would try either for ever, and hold back every save after it)."""
    with _QUEUED_LOCK:
        waiting = list(_QUEUED)                 # (before the read: one that lands meanwhile is in the file, or here)
    try:
        settings = _read_file_as_is()
    except OSError:
        settings = load_settings(waits=())      # (the file closed now: an answer to show, never written)
    settings = _apply([*waiting, entry], settings)
    try:
        json.dumps(settings)
    except (TypeError, ValueError) as e:
        print(f"Error: Could not save settings: {e}")
        return settings
    with _QUEUED_LOCK:
        _QUEUED.append(entry)
    _queued_writer().submit(_build_queued)
    return settings


def _build_queued():
    """The file as it is with every queued save applied in order (inside the lock, on the writer's worker)."""
    with _QUEUED_LOCK:
        entries = list(_QUEUED)
    _WRITTEN_UPTO[0] = len(entries)
    return _apply(entries, _read_file_as_is())


def _queued_written(_settings):
    with _QUEUED_LOCK:
        del _QUEUED[:_WRITTEN_UPTO[0]]


def _queued_writer():
    global _QUEUED_WRITER
    with _QUEUED_LOCK:
        if _QUEUED_WRITER is None:
            _QUEUED_WRITER = SettingsWriter(delay=0.0, on_saved=_queued_written)
            import atexit
            atexit.register(flush_keys, 10.0)
        return _QUEUED_WRITER


def flush_keys(timeout: Optional[float] = None) -> bool:
    """Wait until every queued window save is written (on a worker, or as the process ends). True when none is left."""
    writer = _QUEUED_WRITER
    return True if writer is None else writer.flush(timeout)


class SettingsWriter:
    """The window's settings writes, off its thread (P0.3 04 §2): `submit` hands over what to save and returns at
    once; one worker writes it `delay` seconds after the last submit, under the `settings` lock, atomically. A held
    lock or a refused replace is retried every `RETRY` seconds: queued, never dropped (the newest submit replaces an
    unwritten one, since each holds the window's whole state). Before the process ends, `flush` writes what is left.

    `submit(build)`: `build()` -> the settings dict, called on the worker inside the lock, so it may read the file as it
    is then: a key another window saved meanwhile is carried, never reverted. `on_saved(settings)` / `on_error(error)`
    run on the worker, never Tk: a window passes callbacks that only post to its own queue."""

    RETRY = 0.25

    def __init__(self, delay: float = 0.25, on_saved: Optional[Callable] = None,
                 on_error: Optional[Callable] = None, wait: float = LOCK_WAIT):
        self.delay = delay
        self.wait = wait
        self.on_saved = on_saved
        self.on_error = on_error
        self._cond = threading.Condition()
        self._pending = None            # the newest build not yet written
        self._submitted = 0             # submits so far
        self._written = 0               # the submit count the last write covered
        self._due = 0.0                 # when the pending build may be written (the debounce)
        self._worker = None

    def submit(self, build: Callable[[], Dict[str, Any]]):
        """Hand over the newest state to save. Never waits: safe on a window's thread."""
        with self._cond:
            self._pending = build
            self._submitted += 1
            self._due = time.monotonic() + self.delay
            if self._worker is None:
                self._worker = threading.Thread(target=self._run, name="settings-writer", daemon=True)
                self._worker.start()
            self._cond.notify_all()

    def pending(self) -> bool:
        with self._cond:
            return self._written < self._submitted

    def flush(self, timeout: Optional[float] = None) -> bool:
        """Write what is pending now, and wait (on the caller's thread: never Tk's) until everything submitted so far
        is written. True when it is; False when `timeout` ran out first."""
        deadline = None if timeout is None else time.monotonic() + timeout
        with self._cond:
            target = self._submitted
            self._due = 0.0
            self._cond.notify_all()
            while self._written < target:
                remaining = None if deadline is None else deadline - time.monotonic()
                if remaining is not None and remaining <= 0:
                    return False
                self._cond.wait(remaining)
            return True

    def _run(self):
        while True:
            with self._cond:
                while True:
                    if self._pending is None:
                        self._worker = None
                        return
                    quiet = self._due - time.monotonic()
                    if quiet <= 0:
                        break
                    self._cond.wait(quiet)
                build, upto = self._pending, self._submitted
            try:
                held = _settings_lock(self.wait)
                try:
                    settings = build()
                    if not save_settings(settings):
                        raise OSError("settings.json could not be written")
                finally:
                    if held is not None:
                        held.release()
            except Exception as e:
                if self.on_error is not None:
                    try:
                        self.on_error(e)
                    except Exception:
                        pass
                time.sleep(self.RETRY)                  # queued, never dropped: the same (or a newer) build again
                continue
            with self._cond:
                self._written = max(self._written, upto)
                if upto == self._submitted:
                    self._pending = None
                self._cond.notify_all()
            if self.on_saved is not None:
                try:
                    self.on_saved(settings)
                except Exception:
                    pass


# UKAI-SYNC-2WAY: Ukai's three options are kept the same in Ukai (`modules/ukai/say.py`, the newer change winning), so
# every change of one in Surasura writes its time beside it (`<key>_at`): a Settings row's pick, its Undo, *Reset
# section*, an import.
UKAI_SYNCED = ("ukai_badge", "ukai_auto_record", "ukai_youtube_add")


def ukai_stamped(before, changes):
    """`changes` (a new dict) with the time of the change (ms since 1970) beside each of Ukai's options in it whose
    value differs from `before`'s — never at or below the time `before` holds, so a clock set back still makes the
    newer change. A time already in `changes` for such an option is replaced: an Undo's is the old one."""
    out = dict(changes)
    now = int(time.time() * 1000)
    for key in UKAI_SYNCED:
        if key in out and out[key] != before.get(key):
            held = before.get(key + "_at")
            held = held if isinstance(held, int) and not isinstance(held, bool) else 0
            out[key + "_at"] = max(now, held + 1)
    return out


def automation(settings) -> bool:
    """D29's switch (`logic.automation`): on unless the logic block says False — a missing or malformed block reads
    on. Takes a settings dict or a window's frozen copy of one."""
    logic = settings.get("logic") if hasattr(settings, "get") else None
    return not (hasattr(logic, "get") and logic.get("automation") is False)


# Mado-PZ: the circles a pause can hold, as the phase strip names them (`app/services/phase.CIRCLES`)
PAUSABLE = ("arrivals", "surasura", "miner", "junban", "anki")


def paused(settings, circle=None):
    """Mado-PZ: the circles the learner paused (`paused` in settings.json) -> a frozenset of `PAUSABLE` names, or with
    `circle` whether that one is. One model for what runs by itself: D29's switch (`automation`) is the master — off,
    nothing does; a pause is the quick, temporary hold on one circle's work, over each automation's own switch, which
    it never changes. A missing or malformed value reads as nothing paused. Takes a settings dict or a window's frozen
    copy of one. FRICTION-SETTINGS (C7, 2026-12-18): *Run things by themselves* is not shown — *Pause all* is the one
    switch — so a file whose D29 is off reads as every circle paused (the strip says so; its resume clears both:
    `pause_writes`)."""
    if not automation(settings):
        names = frozenset(PAUSABLE)
        return names if circle is None else circle in names
    held = settings.get("paused") if hasattr(settings, "get") else None
    names = frozenset(c for c in held if c in PAUSABLE) if isinstance(held, (list, tuple)) else frozenset()
    return names if circle is None else circle in names


def pause_writes(settings, circles):
    """C7: what a press at the strip writes for the circles paused now — `paused`, and D29 turned back on when an old
    file held it off (it read as all five paused: any resume is the learner's own, so the master switch goes)."""
    changes = {"paused": sorted(c for c in circles if c in PAUSABLE)}
    if not automation(settings):
        changes["logic.automation"] = True
    return changes


def placing_rules(held=None) -> Dict[str, Any]:
    """`placing_rules` as every reader reads it: the defaults ({"hato": "after-show", "source": "after-show"}) with each
    source `held` names laid over them — a missing source takes its default, the way `logic` deep-merges; only an
    explicit target ("wait" too) changes one. `held` that is no {source: target} mapping (absent, hand-edited) reads as
    the defaults. A new dict each call."""
    rules = copy.deepcopy(DEFAULT_SETTINGS["placing_rules"])
    if isinstance(held, Mapping):
        rules.update(held)
    return rules


def connect_on(settings) -> bool:
    """P4.1 C1 (row 4.1.1; WZ-4, D29): may Connect's unattended work start — Connect's own switch (`connect_enabled`,
    *Make cards for me*) on **and** D29's switch (`automation`) on. Read by every place that *starts* Connect's work by
    itself (`kick`, the runner's look, the Anki session, Anki Miner's daily check, *Open Anki for me*, Known from Anki,
    the verbs' session sync); the places that describe your set-up (hato's `register` / back-fill, `status`'s `connect`
    flag, *Undo this batch*) keep `connect_enabled` alone. Takes a settings dict, a window's frozen copy, or None
    (off)."""
    on = settings.get("connect_enabled") if hasattr(settings, "get") else False
    return bool(on) and automation(settings)


STUDY_ORDERS = ("content", "priority")


def study_order(settings) -> str:
    """The study order (Kantan-MO; ROLES.md: the list's) as every reader takes it — "content" (as you'll meet it) or
    "priority" (by leverage): `study_order`, else 順's old `junban_order` (a settings dict not read by `load_settings`),
    else "content". Takes a settings dict, a window's frozen copy, or None."""
    get = settings.get if hasattr(settings, "get") else (lambda _key: None)
    for key in ("study_order", "junban_order"):
        value = str(get(key) or "").strip().lower()
        if value in STUDY_ORDERS:
            return value
    return "content"


def connect_every_word(settings) -> bool:
    """*Cards for every new word* (Kantan-MO): `connect_every_word` when it is a bool, else the retired *Words to make
    cards from* on *Every new word* (`connect_mine_words` == "unknown"). Takes a settings dict, a frozen copy, or None
    (off)."""
    get = settings.get if hasattr(settings, "get") else (lambda _key: None)
    value = get("connect_every_word")
    return value if isinstance(value, bool) else get("connect_mine_words") == "unknown"


CARD_PACES = ("quiet", "auto", "fast")       # *While cards are made* (SETTINGS-PASS), in the row's order


def card_pace(settings) -> str:
    """*While cards are made* (SETTINGS-PASS): `connect_card_pace` when it is one of CARD_PACES; unset (a file from
    before 3.0.22), the two keys it retired — Beta's *Run Anki Miner at low priority* on, or *Clips cut at once* at 1,
    is Quiet; at 6 (Anki Miner's own most, `power.CLIP_CUTS_MAX`) is Fast; else Automatic. A hand-edited value no
    choice names reads Automatic. Takes a settings dict, a frozen copy, or None (Automatic)."""
    get = settings.get if hasattr(settings, "get") else (lambda _key: None)
    value = get("connect_card_pace")
    if value in CARD_PACES:
        return value
    if value is not None:
        return "auto"
    cuts = get("connect_clip_cuts")
    if isinstance(cuts, bool) or not isinstance(cuts, int):     # (a hand-edited true, 6.0 or "6" is no number:
        cuts = None                                             # Automatic, as `power.clip_cuts` read it)
    if get("connect_low_priority") is True or cuts == 1:
        return "quiet"
    return "fast" if cuts == 6 else "auto"


def prestudied_only(settings) -> bool:
    """*Mine only episodes I've pre-studied* (PRESTUDIED-MINE): `connect_prestudied_only` is True — only a real True
    (a hand-edited "yes" reads off). Takes a settings dict, a frozen copy, or None (off). Read by Connect's gate
    (`runner.Steps.prestudied_only`) and the journey's mark (`services.prestudied`: a mark kicks Connect)."""
    get = settings.get if hasattr(settings, "get") else (lambda _key: None)
    return get("connect_prestudied_only") is True


STRATEGIES = ("freq", "coverage", "list")     # *Choose words by*: Level · Coverage % · Word list (WHITELIST)


def picks(settings, language) -> str:
    """How `language`'s words are chosen (WHITELIST § 2.3, Q7): "freq" (the level), "coverage" or "list" — the
    language's own value in `strategy_by_language`, else the top-level `strategy`. "list" only while the language has
    a list file (`word_list.path`): without one it reads "freq", the level. A value no choice names reads "freq", as a
    run reads it. Every reader of the choice asks this, never `strategy` raw. Takes a settings dict, a frozen copy, or
    None (the level)."""
    get = settings.get if hasattr(settings, "get") else (lambda _key: None)
    own = get("strategy_by_language")
    value = own.get(language) if hasattr(own, "get") else None
    if value not in STRATEGIES:
        value = get("strategy")
    if value == "list":
        from app import word_list
        return "list" if word_list.path(language) else "freq"
    return value if value in STRATEGIES else "freq"


SENTENCE_TARGET = 80        # Coverage %'s default (Sonic 12-09: 80 % of sentences with no new word)


def sentence_target(settings, language):
    """Coverage %'s target for `language` (COVERAGE-SENT): the share of sentences with no new word, 1-100 — the
    language's own number in `sentence_target_by_language`, else the top-level `sentence_target`, each a whole number
    1-100 (a hand-edited 0, 101, "80", 92.5 or true is none), else 80. Takes a settings dict, a frozen copy, or None."""
    get = settings.get if hasattr(settings, "get") else (lambda _key: None)
    own = get("sentence_target_by_language")
    for value in (own.get(language) if hasattr(own, "get") else None, get("sentence_target")):
        if is_target(value):
            return value
    return SENTENCE_TARGET


def is_target(value) -> bool:
    """A Coverage % target as settings.json may hold one: a whole number 1-100 (not a bool, "80" or 92.5)."""
    return value.__class__ is int and 0 < value <= 100


def coverage_move_open(settings, language) -> bool:
    """Whether `language`'s word target may still be moved over (COVERAGE-SENT, once): no sentence target of its own is
    saved (a value that is no target — a hand-edited null, "abc", 0 — is none, as `sentence_target` reads it) and
    `coverage_moved` holds none for it. Takes a settings dict, a frozen copy, or None (True)."""
    get = settings.get if hasattr(settings, "get") else (lambda _key: None)
    own, moved = get("sentence_target_by_language"), get("coverage_moved")
    return not ((hasattr(own, "get") and is_target(own.get(language)))
                or (hasattr(moved, "get") and moved.get(language) is not None))


def coverage_target(settings, language):
    """Retired (COVERAGE-SENT): Coverage %'s old WORD target, read by the move alone (`analyzer.coverage_move`).
    Coverage %'s target for `language` (WHITELIST Q7): the language's own number in `target_coverage_by_language`
    (a whole number 1-100: the run's `--target-coverage` takes an int; a hand-edited "80", 92.5 or true is none), else
    the top-level `target_coverage` held to the same check, else 90 (unset, or hand-edited to 0, 101, "80" …). Takes a
    settings dict, a frozen copy, or None (90)."""
    get = settings.get if hasattr(settings, "get") else (lambda _key: None)
    own = get("target_coverage_by_language")
    for value in (own.get(language) if hasattr(own, "get") else None, get("target_coverage")):
        if value.__class__ is int and 0 < value <= 100:
            return value
    return 90


def mine_mode(settings, language=None) -> str:
    """Connect's pick mode from the settings: "word_list" while *Your word list* chooses `language`'s words (`picks`,
    WHITELIST § 4: the list read live; *Cards for every new word* not read), else "unknown" with *Cards for every new
    word* on, else "list" — the list (Level) decides (Kantan-MO; *Only i+1* retired). No language: the last two."""
    if language is not None and picks(settings, language) == "list":
        return "word_list"
    return "unknown" if connect_every_word(settings) else "list"


FINISH_CARDS = ("keep", "out")


def finish_cards(settings) -> str:
    """*When you finish something* (`finish_cards`) as every finish reads it: "keep" or "out"; absent, a hand-edited
    value no choice names, an older "ask" (54 b retired it: the toast asks no more) or no settings: "keep". Takes a
    settings dict, a window's frozen copy, or None."""
    value = settings.get("finish_cards") if hasattr(settings, "get") else None
    return value if value in FINISH_CARDS else "keep"


def update_check_on(settings) -> bool:
    """*Check for updates* (Settings → App, on by default): may Surasura ask GitHub whether a new version is out —
    its own release and Anki Miner's. Off, no update request is sent at all. Takes a settings dict, a window's frozen
    copy, or None (on). The test switch `SURASURA_NO_UPDATE_CHECK` is each caller's own, as before."""
    value = settings.get("update_check_enabled", True) if hasattr(settings, "get") else True
    return value is not False


def update_test_versions_on(settings) -> bool:
    """🧪 *Test versions* (Settings → App, under *Updates*; off by default): is a pre-release (a beta) offered too — the
    releases' list read in place of the latest release (`update_checker.get_update_info(test_versions=True)`). True
    only while *Check for updates* is on as well; a settings dict, a window's frozen copy or None (off)."""
    if not hasattr(settings, "get") or not update_check_on(settings):
        return False
    return settings.get("update_test_versions", False) is True


def get_default_settings() -> Dict[str, Any]:
    """Returns a fresh copy of default settings."""
    return copy.deepcopy(DEFAULT_SETTINGS)
